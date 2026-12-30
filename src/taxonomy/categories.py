"""Where each concept sits in the one tree apps browse by (`categories.toml`).

A concept with a WordNet meaning is placed by following what its meaning is a kind of: no judgement of ours. One without
(most of them: compounds, British words, things WordNet does not list) is placed by a model, which is shown the same tree
and can only answer with one of its nodes. `node_by` says which, so a model's placing can be told from WordNet's and
redone. `category` and `subject_group` were typed by hand, with several spellings of one thing; they stay as hints and
for the apps that still read them."""

import json
import re
import tomllib
from collections.abc import Iterable, Mapping
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple, Self, cast

from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.clients import models
from strata_python.contracts import ApiModel

from taxonomy import concepts
from taxonomy.models import Concept, Meaning

TREE = Path(__file__).with_name("categories.toml")
APP = "taxonomy"
GROUP = "free"
BATCH = 50


class _Thing(NamedTuple):
    """What a model is told of a concept: read before the transaction ends, so none is held open while it thinks."""

    id: int
    name: str
    category: str
    description: str

    @classmethod
    def of(cls, c: Concept) -> Self:
        return cls(c.id, c.heading or c.name, c.category, c.description)


class Node(ApiModel):
    key: str
    label: str
    parent: str = ""
    synsets: list[str]


class Categories(ApiModel):
    version: int
    nodes: list[Node]  # a parent before its children
    concepts: dict[int, str]  # concept id -> node key; one not yet placed is left out


class Placed(ApiModel):
    wordnet: int
    model: int
    rule: int
    unplaced: int


@lru_cache(maxsize=1)
def tree() -> tuple[Node, ...]:
    nodes = tuple(Node.model_validate(n) for n in tomllib.loads(TREE.read_text(encoding="utf-8"))["node"])
    seen: set[str] = set()
    for n in nodes:
        if n.key in seen or (n.parent and n.parent not in seen):
            raise ValueError(f"categories.toml: {n.key!r} is listed twice or before its parent.")
        seen.add(n.key)
    return nodes


def _depth(key: str, by_key: Mapping[str, Node]) -> int:
    return 0 if not by_key[key].parent else 1 + _depth(by_key[key].parent, by_key)


def from_meaning(meaning: str, kind_of: Mapping[str, Iterable[str]]) -> str:
    """The node nearest above `meaning`: what it is, then what that is a kind of, a step at a time, until a node lists
    one. Nearest, because a flute is a musical instrument before it is a device. Among equals the deeper node, then the
    earlier in the file. "" when no node is above it."""
    by_key = {n.key: n for n in tree()}
    seen: set[str] = set()
    level = {meaning}
    while level:
        found = [n.key for n in tree() if level.intersection(n.synsets)]
        if found:
            return max(found, key=lambda k: _depth(k, by_key))
        seen.update(level)
        level = {p for k in level for p in kind_of.get(k, ())} - seen
    return ""


def is_broad(key: str) -> bool:
    """Whether WordNet saying only this much is worth a second look: a node with narrower ones under it ("objects" for a
    ring), or "ideas", where WordNet files a calendar or a musical note."""
    return key == "ideas" or any(n.parent == key for n in tree())


def _kind_of(db: Session) -> dict[str, list[str]]:
    return {str(k): [p for p in str(v).split("|") if p] for k, v in db.execute(select(Meaning.key, Meaning.kind_of))}


def _by_rule(c: Concept) -> str:
    """What needs no reading: WordNet has no meaning for one country's flag or one map."""
    return "symbols" if c.category == "flag" else "places" if c.kind == "map" else ""


def _prompt(batch: list[_Thing]) -> str:
    by_key = {n.key: n for n in tree()}
    listed = "\n".join(
        f"- {n.key}: {n.label}" + (f" (a kind of {by_key[n.parent].label})" if n.parent else "") for n in tree()
    )
    things = "\n".join(
        f"- {c.id}: {c.name}"
        + (f" [{c.category}]" if c.category else "")
        + (f" - {c.description[:100]}" if c.description else "")
        for c in batch
    )
    return (
        "Each thing below is something there is a picture of. Put each in the one category of this tree that fits it "
        "best, the most specific that is true of it.\n\nTree:\n"
        f"{listed}\n\nThings (id: name [an old, rough category] - description):\n{things}\n\n"
        'Reply with only a JSON object from id to category key, e.g. {"12": "tools"}.'
    )


def _object(text: str) -> dict[object, object]:
    """The first JSON object in a reply, whatever is said around it."""
    for found in re.finditer(r"\{", text):
        try:
            data: object = json.JSONDecoder().raw_decode(text, found.start())[0]
        except ValueError:
            continue
        if isinstance(data, dict):
            return cast("dict[object, object]", data)
    return {}


def _ask(batch: list[_Thing], model: str) -> dict[int, str]:
    answer = models.ChatAnswer.from_json(
        models.chat([{"role": "user", "content": _prompt(batch)}], APP, model=model, max_tokens=8000, priority="low")
    )
    keys = {n.key for n in tree()}
    wanted = {str(c.id): c.id for c in batch}
    return {wanted[str(i)]: str(k) for i, k in _object(answer.text).items() if str(i) in wanted and str(k) in keys}


def _live(db: Session) -> list[Concept]:
    return list(db.scalars(select(Concept).where(Concept.merged_into.is_(None)).order_by(Concept.id)))


def _placed(count: Mapping[str, int], unplaced: int) -> Placed:
    return Placed(wordnet=count["wordnet"], model=count["model"], rule=count["rule"], unplaced=unplaced)


def _keep(db: Session, got: Mapping[int, str], everything: bool) -> int:
    """Write what a model said, of the concepts that still want it: while it thought, one may have been placed by a
    person or merged away."""
    if not got:
        return 0
    wanted = Concept.node_by != "person" if everything else Concept.node_by.in_(("", "broad"))
    still = list(db.scalars(select(Concept).where(Concept.id.in_(list(got)), Concept.merged_into.is_(None), wanted)))
    for c in still:
        c.node, c.node_by = got[c.id], "model"
    if still:
        concepts.reload(db)
    db.commit()
    return len(still)


def place(db: Session, *, everything: bool = False, model: str = GROUP, apply: bool = True) -> Placed:
    """Place the concepts that have no node yet (all but a person's with `everything`). A model is asked about those
    WordNet cannot place or places only broadly (`is_broad`); the latter keep WordNet's node meanwhile, marked "broad".
    What a model cannot be asked, or answers badly, is tried again next time. Each batch is kept as it comes."""
    kind_of = _kind_of(db)
    todo = [c for c in _live(db) if c.node_by != "person" and (everything or c.node_by in ("", "broad"))]
    count = {"wordnet": 0, "model": 0, "rule": 0, "broad": 0}
    ask: list[Concept] = []
    for c in todo:
        rule = _by_rule(c)
        node, by = (rule, "rule") if rule else (from_meaning(c.meaning, kind_of), "wordnet") if c.meaning else ("", "")
        if not node:
            ask.append(c)
            continue
        if by == "wordnet" and is_broad(node):
            ask.append(c)
            by = "broad"
        else:
            count[by] += 1
        if (c.node, c.node_by) != (node, by):
            c.node, c.node_by = node, by
    if not apply:
        db.rollback()
        return _placed(count, len(ask))
    if db.dirty:
        concepts.reload(db)
    db.commit()
    things = [_Thing.of(c) for c in ask]
    db.commit()  # a model takes long enough for Postgres to drop a connection idle in a transaction
    unplaced = 0
    for start in range(0, len(things), BATCH):
        batch = things[start : start + BATCH]
        try:
            got = _ask(batch, model)
        except models.JobFailed:
            unplaced += len(batch)
            continue
        except (models.Unavailable, TimeoutError):
            unplaced += len(things) - start  # nothing is answering: the next run tries
            break
        kept = _keep(db, got, everything)
        count["model"] += kept
        unplaced += len(batch) - kept
    return _placed(count, unplaced)


def agreement(db: Session, *, model: str = GROUP, limit: int = 200) -> list[tuple[str, str, str]]:
    """How far the model can be trusted: it is asked about concepts WordNet has placed, and each it places elsewhere is
    returned as (name, WordNet's node, the model's). Nothing is kept."""
    placed = [c for c in _live(db) if c.node_by == "wordnet"]
    step = max(len(placed) // limit, 1)
    sample = [(_Thing.of(c), c.name, c.node) for c in placed[::step][:limit]]
    db.rollback()  # no transaction is held while the model thinks
    out: list[tuple[str, str, str]] = []
    for start in range(0, len(sample), BATCH):
        batch = sample[start : start + BATCH]
        got = _ask([thing for thing, _, _ in batch], model)
        out.extend((name, node, got[t.id]) for t, name, node in batch if t.id in got and got[t.id] != node)
    return out


def book(db: Session) -> Categories:
    rows = db.execute(select(Concept.id, Concept.node).where(Concept.merged_into.is_(None), Concept.node != ""))
    return Categories(version=concepts.version(db), nodes=list(tree()), concepts={int(i): str(n) for i, n in rows})
