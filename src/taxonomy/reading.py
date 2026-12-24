"""A second reader for the match tables: strata-agent runs that check our terms against the outside sources, blind.

taxonomies `design/reuse.md` asks for two readers per term. The first wrote `domains/<name>/matches.sssom.tsv`; this
queues one strata-agent run per term in that table, on a model the caller names (another family than the first
reader's, or the two share their mistakes). Each run looks the term up through this app's MCP tools at `/mcp/blind`,
which leave the first reader's answers out, and answers with its own matches. Then the two are compared.

A run is only asked for its evidence. The outcome (adopt, narrow or invent) is worked out from the matches by the same
rule for both readers, and every id it names is looked up here, since a model can name one that does not exist.

The readings are kept in one JSON file, saved after every step: asking again carries on where it stopped."""

import csv
import json
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Literal, cast

from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session
from strata_python.clients import agent
from strata_python.files import write_json_atomic

from taxonomy import outside, vocabulary
from taxonomy.server.mcp_tools import HIDDEN, term_text

Relation = Literal["exact", "close", "broad", "narrow", "related"]
Outcome = Literal["adopt", "narrow", "invent"]
Category = Literal["program", "information", "plan", "parameter", "happening", "role", "quality", "unsorted"]
NO_TERM = "sssom:NoTermFound"
MAX_TURNS = 30
MAX_COST_USD = 0.5

RULES = """\
You check whether a term in our glossary already has a published definition elsewhere, and what sort of thing it names.
Work only from what the tools return, not from memory.

1. Read our term, given below. Say to yourself what it lets in and what it keeps out.
2. Search the outside sources with search_outside: the term's own word, its aliases, and the words others would use for
   the same thing. Search without a source, then ask Wikidata too (source "wd").
3. Read the promising items with read_outside. A matching word is not a match: find an example that one definition lets
   in and the other keeps out. If there is one, the match is not exact.
4. Record every item that is really about the same or a neighbouring concept, with its relation, read from our side:
   exact: you found no such example. A detail that only one definition mentions does not matter when it is true of
   everything the other lets in; when it keeps something out, that thing is your example and the match is not exact.
   close: nearly the same; each lets in something the other does not, or it is the same idea seen from another side.
   broad: the outside item is wider, and our definition could be written as theirs plus what differs. A very general word
   ("ability", "object") is not a match. narrow: every example of the outside item is one of ours, and ours has others.
   related: a link worth knowing, or a false friend. It does not count as a match. A flag, field or message about the
   thing is only related, unless it says what the thing is.
   Finding nothing is a good answer. Do not stretch an item to fit.
5. Choose the category, by what the term's instances are:
   program: software that can run. information: something said, written or recorded. plan: a description of how something
   is done or checked, such as a protocol. parameter: a setting with a value. happening: something that takes place over
   time. role: what something is only while it plays a part. quality: a property of something else.
   unsorted: none of these fits.

Finish by calling Complete with status "done" and, as the summary, one JSON object and nothing else:
{"matches": [{"id": "mcp:Tool", "relation": "narrow", "differs": "what one lets in and the other does not"}],
 "category": "program", "why": "one or two sentences"}
"""


class Match(BaseModel):
    id: str
    relation: Relation
    differs: str = ""


class Reading(BaseModel):
    matches: list[Match]
    category: Category
    why: str = ""


class Asked(BaseModel):
    """One term's run. It ends with a reading or with the problem that stopped one."""

    run: int
    model: str
    reading: Reading | None = None
    problem: str | None = None


class First(BaseModel):
    """What the first reader recorded for a term. `category` comes from the glossary, not the match table."""

    matches: list[Match]
    category: str | None


class Compared(BaseModel):
    term: str
    first: Outcome
    second: Outcome
    first_ids: list[str]
    second_ids: list[str]
    first_category: str | None
    second_category: str


def outcome(matches: Iterable[Match]) -> Outcome:
    """The closest match decides (design/reuse.md §1). A related item never counts."""
    found = {m.relation for m in matches}
    return "adopt" if "exact" in found else "narrow" if found - {"related"} else "invent"


def first_reader(db: Session, checkout: Path, domain: str) -> dict[str, First]:
    path = checkout / "domains" / domain / "matches.sssom.tsv"
    if not path.is_file():
        raise ValueError(f"There is no match table for {domain} ({path}), so there is no first reader to check.")
    with path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader((line for line in f if not line.startswith("#")), delimiter="\t"))
    out: dict[str, First] = {}
    for row in rows:
        key = row["subject_id"].partition(":")[2]
        if key not in out:
            fields = {f.name: f.value for f in vocabulary.entry(db, domain, "glossary", key).fields}
            out[key] = First(matches=[], category=fields.get("Category"))
        if row["object_id"] != NO_TERM:
            relation = row["predicate_id"].partition(":")[2].removesuffix("Match")
            out[key].matches.append(Match(id=row["object_id"], relation=cast(Relation, relation)))
    return out


def load(path: Path) -> dict[str, Asked]:
    if not path.exists():
        return {}
    raw = cast(dict[str, object], json.loads(path.read_text(encoding="utf-8")))
    return {k: Asked.model_validate(v) for k, v in raw.items()}


def _save(path: Path, asked: dict[str, Asked]) -> None:
    write_json_atomic(path, {k: v.model_dump(mode="json") for k, v in asked.items()})


def ask(
    db: Session, client: agent.AgentClient, path: Path, domain: str, terms: Sequence[str], *, model: str, mcp_url: str
) -> int:
    """Queue a run for every term that has none, or whose last one had a problem. Returns how many."""
    asked = load(path)
    new = 0
    for key in terms:
        if key in asked and asked[key].problem is None:
            continue
        entry = vocabulary.entry(db, domain, "glossary", key)
        run = client.submit(
            f"Our term:\n\n{term_text(entry, HIDDEN)}",
            system_prompt=RULES,
            model=model,
            mcp_servers=[mcp_url],
            max_turns=MAX_TURNS,
            max_cost_usd=MAX_COST_USD,
            subject=f"check-terms {domain}/{key}",
        )
        asked[key] = Asked(run=run.id, model=model)
        _save(path, asked)
        new += 1
    return new


def read_answer(run: agent.Run, look_up: Callable[[str], object] = outside.read) -> tuple[Reading | None, str | None]:
    """The reading in a finished run, or why it cannot be used."""
    if run.ok and run.turns < 2:
        # One turn is an answer with no lookups: from memory, or from a strata-agent too old to pass the tools on.
        return None, "It answered without using the tools."
    try:
        reading = Reading.model_validate(agent.json_answer(run))
    except ValidationError as e:
        return None, f"Its answer is not a reading: {e.error_count()} fields are missing or wrong."
    except ValueError as e:
        return None, str(e)
    for m in reading.matches:
        try:
            look_up(m.id)
        except KeyError:
            return None, f"It names {m.id}, which does not exist."
    return reading, None


def collect(
    client: agent.AgentClient, path: Path, *, timeout: float, look_up: Callable[[str], object] = outside.read
) -> None:
    """Wait for every queued run and keep what it answered. TimeoutError leaves the rest to be collected later."""
    asked = load(path)
    for a in asked.values():
        if a.reading is None and a.problem is None:
            run = client.wait(a.run, timeout=timeout)
            a.reading, a.problem = read_answer(run, look_up)
            a.model = run.model or a.model  # the model that answered, when a group was asked
            _save(path, asked)


def compare(first: dict[str, First], asked: dict[str, Asked]) -> list[Compared]:
    """The two readers side by side, for the terms both have read."""
    return [
        Compared(
            term=key,
            first=outcome(f.matches),
            second=outcome(r.matches),
            first_ids=[f"{m.id} ({m.relation})" for m in f.matches],
            second_ids=[f"{m.id} ({m.relation})" for m in r.matches],
            first_category=f.category,
            second_category=r.category,
        )
        for key, f in first.items()
        if key in asked and (r := asked[key].reading) is not None
    ]


def kappa(pairs: Sequence[tuple[str, str]]) -> float | None:
    """Cohen's kappa: agreement beyond what the two readers' own habits would give by chance. None when it has no
    meaning, because both gave every term the same single answer (or there are no terms)."""
    n = len(pairs)
    if not n:
        return None
    left, right = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    chance = sum(left[k] * right[k] for k in left) / n**2
    return None if chance == 1 else (sum(a == b for a, b in pairs) / n - chance) / (1 - chance)
