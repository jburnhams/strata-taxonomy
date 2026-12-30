"""Filling in a concept nobody has written: what it is, how big and heavy, what it is made of, what it can do.

    taxonomy fill ladle "living room" --model A --model B --readings fill.json
    taxonomy fill --world market-town --model A --model B --readings fill.json     what a game world names and we lack

Facts come from outside sources before anybody's judgement (the owner, 2026-12-30), and each says where it is from
(`ConceptWorld.origins`):

- **what it is**: a meaning in Open English WordNet, else a Wikidata item. A word has several, so two models choose.
- **size and weight**: the middle product of its kind in Amazon Berkeley Objects (`products.csv`), when there is
  one. Else what the two models say, marked as an estimate.
- **materials**: those that two of the three name: Wikidata, and each model.
- **what it can do**: what both models say.

Of 1,843 Wikidata items our words link to, 29 give a size or a weight (measured 2026-12-30), so it is not asked for one.

The two models answer without seeing each other's answer or the products' figures. That is what catches a product sold
by the box: a case of 500 forks is no size two readers give a fork. A product's figure has to be as near to each
reader's as theirs have to be to each other: the middle suitcase sold is a cabin bag, 0.45 m where both said about
0.7. Where they do not agree nothing is written, and the
disagreement is printed for a person. Only blanks are filled, and an estimate gives way to a measured figure later."""

import csv
import json
import math
from collections.abc import Iterable, Mapping, Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any, NamedTuple

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from strata_python.assets.names import clean_name
from strata_python.clients import agent
from strata_python.contracts import ApiModel
from strata_python.files import write_json_atomic
from strata_python.http import Http

from taxonomy import concepts, outside, world
from taxonomy.models import Concept, Meaning

PRODUCTS = Path(__file__).parent / "products.csv"
ESTIMATE = "estimate"
OURS = "taxonomy fill: "  # how the source of a record made here begins
SIZE_APART, MASS_APART = 1.5, 2.0  # how many times bigger one reader's figure may be than the other's
MAX_COST_USD = 0.2

RULES = f"""\
You say what an everyday word names and what is usual for a thing of that kind. Answer from what you know of the real
world; you have no tools. Another reader answers the same questions, and only what you both say is kept, so give the
most ordinary answer and leave blank what varies too much to say. Where the word was met tells you which sense it has
there, and only that: everything else you say is about the whole kind of thing with that sense, not the one that was met.

- meaning: the id of the WordNet meaning that is this thing, from the list given. "" when none is.
- wikidata: the id of the Wikidata item that is this thing, from the list given. "" when none is. Not a film, a
  company or a family name, and not a wider or narrower kind of thing.
- measure and size_m: the one measurement that best says how big it is, in metres. measure is "h" (height as it
  usually stands), "l" (its longest side lying down) or "d" (diameter of something round). A usual one, for adults.
- mass_kg: what one weighs empty, in kilograms. 0 when it is part of a building or is never moved.
- shape_hint: {", ".join(world.SHAPES)}; how it would be handled as a solid thing.
- materials: what it is usually made of, as plain nouns ("wood", "steel", "glass"), at most three.
- affordances: those of these that are true of it: {", ".join(world.AFFORDANCES)}. "container" holds things inside it,
  "support_surface" is made to put things on, "holdable" is picked up in the hand.

Answer with one JSON object and nothing else:
{{"meaning": "", "wikidata": "", "measure": "h", "size_m": 0.3, "mass_kg": 1.2, "shape_hint": "box",
 "materials": ["wood"], "affordances": ["container"]}}
null for a number, a measure or a shape you cannot say.
"""


class Reading(BaseModel):
    meaning: str = ""
    wikidata: str = ""
    measure: world.Measure | None = None
    size_m: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    mass_kg: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    shape_hint: world.ShapeHint | None = None
    materials: list[str] = Field(default_factory=list[str])
    affordances: list[world.Affordance] = Field(default_factory=list[world.Affordance])


class Choice(BaseModel):
    """One thing the word may name."""

    id: str
    text: str
    wikidata: str = ""


class Asked(BaseModel):
    """One name: what it was given to choose from, and each model's run and reading."""

    seen: str = ""  # where the word was met
    meanings: list[Choice]
    items: list[Choice]
    runs: dict[str, int] = Field(default_factory=dict[str, int])
    readings: dict[str, Reading] = Field(default_factory=dict[str, Reading])
    problems: dict[str, str] = Field(default_factory=dict[str, str])


class Product(NamedTuple):
    kind: str
    products: int
    height_m: float
    length_m: float
    mass_kg: float


class Found(ApiModel):
    """What was settled for one name. `disputes` are what the readers did not agree on, each a sentence."""

    name: str
    meaning: str = ""
    wikidata: str = ""
    description: str = ""
    measure: world.Measure | None = None
    size_m: float | None = None
    mass_kg: float | None = None
    shape_hint: world.ShapeHint | None = None
    typical_materials: list[str] = Field(default_factory=list[str])
    affordances: list[world.Affordance] = Field(default_factory=list[world.Affordance])
    origins: dict[str, str] = Field(default_factory=dict[str, str])
    disputes: list[str] = Field(default_factory=list[str])

    @property
    def identified(self) -> bool:
        return bool(self.meaning or self.wikidata)


FACTS = ("size_m", "mass_kg", "shape_hint", "typical_materials", "affordances")


# --- the sources ------------------------------------------------------------------------------------------------------


@lru_cache(maxsize=1)
def products() -> dict[str, Product]:
    with PRODUCTS.open(newline="", encoding="utf-8") as f:
        return {
            r["product_type"]: Product(
                r["product_type"], int(r["products"]), float(r["height_m"]), float(r["length_m"]), float(r["mass_kg"])
            )
            for r in csv.DictReader(f)
        }


def meanings(db: Session, name: str) -> list[Choice]:
    """The noun meanings that have this word."""
    rows = db.scalars(
        select(Meaning)
        .where(Meaning.part_of_speech == "noun", func.lower(Meaning.words).contains(name, autoescape=True))
        .order_by(Meaning.position)
    )
    return [
        Choice(id=m.key, text=f"{m.words.replace('|', ', ')}: {m.definition}", wikidata=m.wikidata)
        for m in rows
        if name in {clean_name(w) for w in m.words.split("|")}
    ]


def wikidata_materials(item: str, http: Http | None = None) -> list[str]:
    return [clean_name(m) for m in outside.wikidata_labels(item, "P186", http=http)]


# --- asking -----------------------------------------------------------------------------------------------------------


def load(path: Path) -> dict[str, Asked]:
    if not path.exists():
        return {}
    return {k: Asked.model_validate(v) for k, v in json.loads(path.read_text(encoding="utf-8")).items()}


def save(path: Path, asked: Mapping[str, Asked]) -> None:
    write_json_atomic(path, {k: v.model_dump() for k, v in asked.items()})


def prompt(name: str, a: Asked) -> str:
    def listed(choices: Iterable[Choice]) -> str:
        return "\n".join(f"- {c.id}: {c.text}" for c in choices) or "- (none)"

    where = f"\nWhere it was met: {a.seen}\n" if a.seen else ""
    return f"The word: {name}\n{where}\nWordNet meanings:\n{listed(a.meanings)}\n\nWikidata items:\n{listed(a.items)}"


def ask(
    db: Session, client: agent.AgentClient, path: Path, names: Mapping[str, str], models: Sequence[str]
) -> dict[str, Asked]:
    """Queue what has not been asked, or last went wrong. `names` gives where each word was met."""
    if len(set(models)) != 2:
        raise ValueError("Name two different models, of two families: two of one family share their mistakes.")
    asked = load(path)
    for name, seen in names.items():
        a = asked.get(name)
        if a is None:
            items = [
                Choice(id=i.id.removeprefix(f"{outside.WIKIDATA}:"), text=f"{i.label}: {i.text}")
                for i in outside.wikidata_search(name, limit=7)
            ]
            a = asked[name] = Asked(seen=seen, meanings=meanings(db, name), items=items)
        for model in models:
            if model in a.runs and model not in a.problems:
                continue
            a.problems.pop(model, None)
            run = client.submit(
                prompt(name, a),
                system_prompt=RULES,
                model=model,
                max_turns=2,
                max_cost_usd=MAX_COST_USD,
                subject=f"fill {name}",
            )
            a.runs[model] = run.id
            save(path, asked)
    return asked


def collect(client: agent.AgentClient, path: Path, asked: dict[str, Asked], *, timeout: float) -> None:
    for a in asked.values():
        for model, run_id in a.runs.items():
            if model in a.readings or model in a.problems:
                continue
            try:
                answer = agent.json_answer(client.wait(run_id, timeout=timeout))
                a.readings[model] = Reading.model_validate(answer)
            except ValidationError as e:
                a.problems[model] = f"{e.error_count()} fields are missing or wrong"
            except ValueError as e:
                a.problems[model] = str(e)
            save(path, asked)


# --- settling ---------------------------------------------------------------------------------------------------------


def _apart(a: float, b: float) -> float:
    if a == b:
        return 1.0
    return math.inf if min(a, b) == 0 else max(a, b) / min(a, b)


def _middle(a: float, b: float) -> float:
    return float(f"{math.sqrt(a * b):.2g}")


def _figure(
    found: Found, field: str, one: float | None, two: float | None, product: float | None, kind: str, apart: float
) -> float | None:
    """The product's figure when it is one both readers would give, else theirs when they agree."""
    if one is None or two is None:
        if one is not None or two is not None:
            found.disputes.append(f"{field}: only one reader could say ({one if two is None else two}).")
        return None
    if product is not None and max(_apart(product, one), _apart(product, two)) <= apart:
        found.origins[field] = kind
        return product
    if _apart(one, two) <= apart:
        found.origins[field] = ESTIMATE
        return _middle(one, two)
    found.disputes.append(f"{field}: {one} or {two}.")
    return None


def _shared(one: Iterable[str], two: Iterable[str]) -> set[str]:
    """The materials both name. "stainless steel" and "steel" are one, by the wider name: both would say it is steel."""
    return {min(a, b, key=len) for a in one for b in two if a == b or a.endswith(f" {b}") or b.endswith(f" {a}")}


def settle(name: str, a: Asked, models: Sequence[str], *, held: Sequence[str] = ()) -> Found:
    """What the sources and these two readers together say: a readings file may hold others' from another day. `held` is
    what Wikidata's item is made of."""
    found = Found(name=name)
    if missing := [m for m in models if m not in a.readings]:
        found.disputes.append(f"not read: {'; '.join(f'{m}: {a.problems.get(m, "still running")}' for m in missing)}")
        return found
    one, two = (a.readings[m] for m in models)
    by_id = {c.id: c for c in (*a.meanings, *a.items)}
    for field in ("meaning", "wikidata"):
        said = {getattr(one, field), getattr(two, field)}
        if len(said) > 1:
            found.disputes.append(f"{field}: {' or '.join(sorted(s or 'none' for s in said))}.")
        elif (chosen := said.pop()) in by_id:
            setattr(found, field, chosen)
    # The meaning's own link was made by two readers of whole files, so it goes before a search's.
    if found.meaning and by_id[found.meaning].wikidata:
        found.wikidata = by_id[found.meaning].wikidata
    if not found.identified:
        return found
    found.description = by_id[found.meaning or found.wikidata].text.partition(": ")[2][:400]

    product = products().get(name)
    kind = f"abo:{name} {product.products}" if product else ""
    if one.measure != two.measure:
        found.disputes.append(f"size_m: measured as {one.measure} ({one.size_m}) or {two.measure} ({two.size_m}).")
    elif one.measure is not None:
        size = None if product is None else product.height_m if one.measure == "h" else product.length_m
        found.size_m = _figure(found, "size_m", one.size_m, two.size_m, size, kind, SIZE_APART)
        found.measure = one.measure if found.size_m is not None else None
    mass = product.mass_kg if product else None
    found.mass_kg = _figure(found, "mass_kg", one.mass_kg, two.mass_kg, mass, kind, MASS_APART)
    if one.shape_hint and one.shape_hint == two.shape_hint:
        found.shape_hint = one.shape_hint
        found.origins["shape_hint"] = ESTIMATE

    named = [{m for raw in r.materials if (m := clean_name(raw))} for r in (one, two)]
    both = _shared(*named)
    seconded = _shared(held, named[0] | named[1])
    if both | seconded:
        found.typical_materials = sorted(both | seconded)
        found.origins["typical_materials"] = f"wd:{found.wikidata}" if seconded else ESTIMATE
    elif all(named):
        found.disputes.append(f"materials: {' or '.join(', '.join(sorted(n)) for n in named)}.")
    if does := sorted(set(one.affordances) & set(two.affordances)):
        found.affordances = does
        found.origins["affordances"] = ESTIMATE
    return found


# --- keeping ----------------------------------------------------------------------------------------------------------


def _home(db: Session, found: Found) -> Concept:
    """The concept the facts belong to: the one of this name, else the one that has this meaning, else a new one."""
    held = concepts.named(db, found.name)
    if held is None and found.meaning:
        same = select(Concept).where(Concept.meaning == found.meaning, Concept.merged_into.is_(None))
        if other := db.scalar(same.order_by(Concept.id).limit(1)):
            concepts.add_name(db, other.id, concepts.Name.model_validate({"text": found.name, "source": "added"}))
            return other
    new = {"name": found.name, "meaning": found.meaning, "description": found.description}
    return concepts.get(db, concepts.ensure(db, concepts.NewConcept.model_validate(new)).concept.id)


def keep(db: Session, found: Found) -> list[str]:
    """Write what was settled into the blanks, and over an estimate where there is now a measured figure. Returns the
    fields written. A name not identified gets no concept: facts about we know not what are worth nothing."""
    if not found.identified:
        return []
    c = _home(db, found)
    row = next((r for r in c.world_records if r.variant == ""), None)
    now = world.to_out(row) if row else world.WorldFactsOut()
    changed: dict[str, Any] = {}
    for field in FACTS:
        value = getattr(found, field)
        if value is None or value == []:
            continue
        better = now.origins.get(field) == ESTIMATE and found.origins[field] != ESTIMATE
        if getattr(now, field) in (None, []) or better:
            changed[field] = value
    if "size_m" in changed:
        changed["measure"] = found.measure
    if not changed:
        return []
    origins = now.origins | {f: found.origins[f] for f in changed if f != "measure"}
    facts = now.model_dump(exclude={"variant", "parts", "origins"}) | changed
    if row is None or not now.source or now.source.startswith(OURS):
        facts["source"] = f"{OURS}{found.meaning or f'wd:{found.wikidata}'}"
        sized = [origins.get(f, ESTIMATE) for f in ("size_m", "mass_kg")]
        facts["basis"] = ESTIMATE if ESTIMATE in sized else "measured"
    world.put(db, c.id, world.WorldFactsIn.model_validate(facts), origins=origins)
    return [f for f in changed if f != "measure"]
