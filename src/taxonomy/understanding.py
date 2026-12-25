"""What a request means: the concept and variant it names, the concepts near it in meaning, and a place it names.

Apps keep the assets; reading the request is here. A name is answered from the concepts alone, so it is quick and needs
nothing else running. Meaning is each concept's words embedded by strata-models' `text-embed` role, and the request
compared with them; when that service is down the answer says so and the rest stands.

The vectors follow the concepts by themselves: `refresh` embeds the new and changed ones, after a request that found
some stale, or by `taxonomy embed`."""

import functools
import json
import re
import threading
import weakref
from collections.abc import Collection
from pathlib import Path

from pydantic import Field
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from strata_python.assets.names import clean_name, parse_tags, parse_variants
from strata_python.clients import models
from strata_python.contracts import ApiModel
from strata_python.db.vectors import nearest

from taxonomy import concepts, settings
from taxonomy.models import ConceptEmbedding

APP = "taxonomy"  # the app name strata-models books its work under
PLACES = Path(__file__).parent / "places.json"
MAX_REQUEST = 200


class Place(ApiModel):
    """A country, continent or nation. `name` is what it is called first; `common` are the everyday words for it."""

    name: str
    kind: str = "country"
    id: str = ""  # the Wikidata id
    iso2: str = ""
    iso3: str = ""
    type: str = ""
    status: str = ""  # "un member", "un observer", "partly recognised" or "none"
    preferred: list[str] = Field(default_factory=list[str])
    official: list[str] = Field(default_factory=list[str])
    short: list[str] = Field(default_factory=list[str])
    alias: list[str] = Field(default_factory=list[str])
    common: list[str] = Field(default_factory=list[str])


CONTINENTS = ("Africa", "Antarctica", "Asia", "Europe", "North America", "Oceania", "South America")
NATIONS = ("England", "Scotland", "Wales", "Northern Ireland")


@functools.cache
def places() -> tuple[Place, ...]:
    held = json.loads(PLACES.read_text(encoding="utf-8"))["places"]
    out = [Place(name=p["preferred"][0], **p) for p in held if p["preferred"]]
    out += [Place(name=n, kind="continent", preferred=[n]) for n in CONTINENTS]
    out += [Place(name=n, kind="nation", preferred=[n]) for n in NATIONS]
    return tuple(out)


def _fold(text: str) -> str:
    words = "".join(c if c.isalnum() else " " for c in text.casefold()).split()
    return " ".join(words[1:] if words[:1] == ["the"] else words)


@functools.cache
def _place_names() -> dict[str, Place]:
    """Each word for a place, a first name before an everyday one before an official one. Codes and the long tail of
    aliases are left out: "it" and "land of the rising sun" are not how a request names a country."""
    out: dict[str, Place] = {}
    for kinds in (("preferred",), ("common",), ("short", "official")):
        for p in places():
            for kind in kinds:
                for word in getattr(p, kind):
                    out.setdefault(_fold(word), p)
    return out


_ASKS_OF = re.compile(r"^(?:(?:a|an|the) )?(?:(?:map|flag|globe|outline) (?:of )?)?(.*?)(?: (?:map|flag))?$")


def place(request: str) -> Place | None:
    """The place a request is about: its name alone, or with "map" or "flag"."""
    found = _ASKS_OF.match(clean_name(request))
    return _place_names().get(_fold(found.group(1))) if found else None


class Ask(ApiModel):
    request: str = Field(min_length=1, max_length=MAX_REQUEST)
    among: list[int] | None = None  # keep `nearest` to these concepts: what the app has assets of
    meaning: bool = True  # False reads names only, and asks no model
    limit: int = Field(5, ge=1, le=50)


class Near(ApiModel):
    """`distance` is cosine distance (0 the same, up to 2); `close` says it is within `close_distance`."""

    concept_id: int
    name: str
    distance: float
    close: bool


class Understood(ApiModel):
    """`how` is "name" when the request is one of the concept's names, "variant" when it is a name with words that say
    which one ("sliced apple"), and "" when no name reads it: `nearest` is then the next best thing."""

    request: str
    concept_id: int | None
    tags: str
    how: str
    nearest: list[Near]
    meaning_available: bool
    place: Place | None


_tables: "weakref.WeakKeyDictionary[Engine, tuple[int, concepts.Book]]" = weakref.WeakKeyDictionary()


def _book(db: Session) -> concepts.Book:
    """The concepts and their name table, read again only when they have changed."""
    engine = db.get_bind().engine
    held = _tables.get(engine)
    if held is None or held[0] != concepts.version(db):
        book = concepts.book(db)
        held = _tables[engine] = book.version, book
    return held[1]


def _variant(book: concepts.Book, text: str) -> tuple[int, str] | None:
    """A name with words before or after it that are variants of that very thing: "sliced apple", "apple sliced". The
    longest name wins."""
    by_id = {c.id: c for c in book.concepts}
    words = text.split()
    for length in range(len(words) - 1, 0, -1):
        for start in (len(words) - length, 0):  # the name last first, as English puts it
            hit = book.called.get(" ".join(words[start : start + length]))
            if hit is None:
                continue
            c = by_id[hit[0]]
            known = {v for values in parse_variants(c.variants).values() for v in values}
            known |= {t for n in c.names for t in n.tags.split()}
            rest = words[:start] + words[start + length :]
            if all(w in known for w in rest):
                return c.id, parse_tags([*hit[1].split(), *rest])
    return None


def understand(db: Session, ask: Ask) -> Understood:
    text = clean_name(ask.request)
    if not text:
        raise ValueError("Say what is wanted.")
    book = _book(db)
    hit, how = book.called.get(text), "name"
    if hit is None:
        hit, how = _variant(book, text), "variant"
    near, available = _nearest(db, book, text, ask) if ask.meaning else ([], True)
    return Understood(
        request=ask.request,
        concept_id=hit[0] if hit else None,
        tags=hit[1] if hit else "",
        how=how if hit else "",
        nearest=near,
        meaning_available=available,
        place=place(text),
    )


def _nearest(db: Session, book: concepts.Book, text: str, ask: Ask) -> tuple[list[Near], bool]:
    model = _held_model(db)
    if model is None:
        return [], False
    by_id = {c.id: c for c in book.concepts}
    ids = set(by_id)
    if ask.among is not None:
        now = {old: c.id for c in book.concepts for old in c.merged}
        ids &= {now.get(i, i) for i in ask.among}
    try:
        (vector,) = models.embed_text([text], APP, model=model, priority="high", timeout=20).vectors
    except (models.Unavailable, models.JobFailed):
        return [], False
    where = [ConceptEmbedding.model == model, ConceptEmbedding.concept_id.in_(ids)]
    limit = settings.SETTINGS.get_float("close_distance")
    return [
        Near(concept_id=r.concept_id, name=by_id[r.concept_id].name, distance=round(d, 4), close=d <= limit)
        for r, d in nearest(db, ConceptEmbedding.vector, vector, k=ask.limit, where=where)
    ], True


def _held_model(db: Session) -> str | None:
    return db.scalar(select(ConceptEmbedding.model).limit(1))


def concept_text(c: concepts.ConceptOut) -> str:
    """What is embedded for a concept: the words a person would use for it, in a fixed order."""
    searched = " ".join(n.text for n in c.names if n.source in concepts.NOT_NAMES)
    parts = (c.heading or c.name, c.plural, c.subject_group or c.category, searched, c.description)
    return "; ".join(p for p in parts if p)


class Embedded(ApiModel):
    embedded: int
    up_to_date: int
    model: str | None


def stale(db: Session) -> bool:
    held = dict(db.execute(select(ConceptEmbedding.concept_id, ConceptEmbedding.text)).all())
    return any(held.get(c.id) != concept_text(c) for c in _book(db).concepts)


def embed(db: Session, *, everything: bool = False) -> Embedded:
    """Embed the concepts with no vector or changed words (all with `everything`, which adopts a new default model). The
    table never holds two models: if the default has moved, the rest are embedded by the new one in the same call.
    `models.Unavailable` when the service is down."""
    wanted = {c.id: concept_text(c) for c in _book(db).concepts}
    held = {r.concept_id: r for r in db.scalars(select(ConceptEmbedding))}
    for gone in held.keys() - wanted.keys():  # merged into another since
        db.delete(held.pop(gone))
    todo = [i for i, t in wanted.items() if everything or i not in held or held[i].text != t]
    model = None if everything else _held_model(db)
    done = 0
    if todo:
        made = models.embed_text([wanted[i] for i in todo], APP, model=None, priority="low")
        model = made.model or ""
        _store(db, held, todo, wanted, made.vectors, model)
        done = len(todo)
        rest = [i for i, r in held.items() if r.model != model]
        if rest:
            again = models.embed_text([wanted[i] for i in rest], APP, model=model, priority="low")
            _store(db, held, rest, wanted, again.vectors, model)
            done += len(rest)
    db.commit()
    return Embedded(embedded=done, up_to_date=len(wanted) - done, model=model)


def _store(
    db: Session,
    held: dict[int, ConceptEmbedding],
    ids: Collection[int],
    texts: dict[int, str],
    vectors: list[list[float]],
    model: str,
) -> None:
    for i, vector in zip(ids, vectors, strict=True):
        row = held.get(i)
        if row is None:
            row = held[i] = ConceptEmbedding(concept_id=i, model=model, text=texts[i], vector=vector)
            db.add(row)
        else:
            row.model, row.text, row.vector = model, texts[i], vector


_refreshing = threading.Lock()


def refresh(engine: Engine) -> None:
    """Embed what is stale, one caller at a time. A service that is down is tried again by a later request."""
    if not _refreshing.acquire(blocking=False):
        return
    try:
        with Session(engine) as db:
            if stale(db):
                embed(db)
    except (models.Unavailable, models.JobFailed):
        pass
    finally:
        _refreshing.release()
