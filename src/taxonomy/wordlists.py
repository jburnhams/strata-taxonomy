"""Everyday words for the apps that show them: the word lists, the picture catalogue, and what each item means.

`vocabulary` answers "which of our terms should I use?". This module answers what a picture library, a model library or
a teaching app asks: what is on a list, and is "motor car" something we already have a picture or a word for? Items are
joined by meaning (an id in Open English WordNet), so two names for one thing meet and two things with one name do not.

A list is read whole, with a `version` that changes when anything in the answer would. An app keeps the last one it
loaded and goes on working from it, rather than asking on every request."""

import hashlib
from collections.abc import Iterable, Sequence
from typing import Any, Literal

from sqlalchemy import func, literal, or_, select
from sqlalchemy.orm import Session, selectinload
from strata_python.contracts import ApiModel

from taxonomy import pronunciation, senses
from taxonomy.checkout import MEANINGS
from taxonomy.grammar import fold
from taxonomy.models import Domain, Entry, File, Meaning, Name, Use, WordSource
from taxonomy.vocabulary import OtherName

PICTURES = "pictures"  # what the catalogue is called here; its file is domains/pictures/concepts.csv
LISTED = senses.LISTED
PICKED = "picture_ref"  # a word list's column naming the picture chosen for the word


class MeaningText(ApiModel):
    """A meaning in WordNet's words. `kind_of` are the ids of the meanings directly above it."""

    id: str
    part_of_speech: str
    words: list[str]
    definition: str
    topic: str
    kind_of: list[str]
    wikidata: str | None


class ListSummary(ApiModel):
    name: str
    domain: str
    path: str
    items: int
    version: str


class ListItem(ApiModel):
    """`meaning` is the main one and `also` others that are common; `relation` says how well it fits: `exact`, `close`
    or `broad` (the item is one kind of it). `fields` is the item's row as the list has it, blank cells left out."""

    id: str
    label: str
    status: str | None
    names: list[OtherName]
    fields: dict[str, str]
    meaning: str | None
    relation: str | None
    also: list[str]
    pronunciation: str | None  # British IPA of the label (pronunciation.py)
    sources: list[dict[str, Any]]  # the curricula and frequency lists the word is from
    skills: list[str]  # learning-research's skill ids
    phonics: dict[str, Any] | None  # a teaching programme's sounds for it: `segments`, `onset`, `decodable`


class WordList(ApiModel):
    """A whole list. `meanings` holds every meaning its items name, so a reader needs no second request."""

    name: str
    domain: str
    path: str
    version: str
    items: list[ListItem]
    meanings: dict[str, MeaningText]


By = Literal["chosen", "name", "meaning"]


class FoundPicture(ApiModel):
    """A picture concept, by the name Etch knows it by. `by` is how it was found, surest first: `chosen` for this word on
    a word list, called the same `name` (its heading, or its plural), or with the same `meaning`. A variant ("cat face")
    names the concept it belongs to."""

    id: str
    name: str
    heading: str
    by: By
    relation: str | None
    variant_of: str | None
    variant: str | None


class ListedWord(ApiModel):
    list: str
    id: str
    label: str
    fields: dict[str, str]


class FoundMeaning(MeaningText):
    """`use` is `main` or `also` when a reader settled it for this word or its picture, and None when WordNet merely has the word there."""

    use: str | None


class Found(ApiModel):
    name: str
    pictures: list[FoundPicture]
    words: list[ListedWord]
    meanings: list[FoundMeaning]


class Labelled(ApiModel):
    id: str
    label: str


class MeaningDetail(MeaningText):
    """`above` runs from the nearest kind to the most general. `kinds` are the meanings directly below it here: only
    those our lists use or that stand above one, not all of WordNet's."""

    above: list[MeaningText]
    kinds: list[MeaningText]
    held_by_words: list[Labelled]
    held_by_pictures: list[Labelled]
    held_by_places: list[Labelled]


def _parts(cell: str) -> list[str]:
    return [p for p in cell.split("|") if p]


def _text(m: Meaning) -> MeaningText:
    return MeaningText(
        id=m.key,
        part_of_speech=m.part_of_speech,
        words=_parts(m.words),
        definition=m.definition,
        topic=m.topic,
        kind_of=_parts(m.kind_of),
        wikidata=m.wikidata or None,
    )


def _texts(db: Session, keys: Iterable[str]) -> dict[str, MeaningText]:
    wanted = sorted({k for k in keys if k})
    out: dict[str, MeaningText] = {}
    for i in range(0, len(wanted), 500):  # SQLite allows only so many values in one query
        out |= {m.key: _text(m) for m in db.scalars(select(Meaning).where(Meaning.key.in_(wanted[i : i + 500])))}
    return out


def list_name(file: File) -> str:
    return PICTURES if file.slug == "concepts" else file.slug


def _list_files(db: Session) -> list[File]:
    listed = select(Entry.file_id).where(Entry.kind.in_(LISTED))
    # A switched list is one even while it has no words. Where two files share a name, the published one is read, as it
    # is the one edited (master.py).
    q = select(File).where(File.id.in_(listed) | File.mastered).options(selectinload(File.domain))
    return sorted(db.scalars(q), key=lambda f: (list_name(f), not f.path.startswith("domains/"), f.path))


def _version(db: Session, file: File) -> str:
    """Of the list and of the meanings joined to it: a correction to either is a new version."""
    q = select(File.sha256).join(Domain).where(Domain.name == MEANINGS).order_by(File.path)
    parts = [file.sha256, str(file.revision), *db.scalars(q), pronunciation.stamp()]
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()[:12]


def lists(db: Session) -> list[ListSummary]:
    q = select(Entry.file_id, func.count().label("n")).group_by(Entry.file_id)
    counts = {r.file_id: r.n for r in db.execute(q)}
    return [
        ListSummary(
            name=list_name(f), domain=f.domain.name, path=f.path, items=counts.get(f.id, 0), version=_version(db, f)
        )
        for f in _list_files(db)
    ]


def _fields(e: Entry) -> dict[str, str]:
    return {f.name: f.value for f in e.fields}


def read(db: Session, name: str) -> WordList:
    """The list called `name`, whole and in its own order."""
    file = next((f for f in _list_files(db) if list_name(f) == name), None)
    if file is None:
        raise KeyError(f"There is no list called {name}. There are: {', '.join(x.name for x in lists(db)) or 'none'}.")
    q = select(Entry).where(Entry.file_id == file.id).order_by(Entry.position)
    entries = list(db.scalars(q.options(selectinload(Entry.fields), selectinload(Entry.names))))
    uses = senses.uses_of(db)
    items: list[ListItem] = []
    version = _version(db, file)  # before the items: a fetch in between then shows as a later change
    said = pronunciation.sayer()
    held = {s.key: s.data for s in db.scalars(select(WordSource).where(WordSource.list_name == name))}
    for e in entries:
        mine = senses.mine(e, uses)
        main = next((u for u in mine if u.use == "main"), None)
        items.append(
            ListItem(
                id=e.key,
                label=e.label,
                status=e.status,
                names=[OtherName(kind=n.kind, text=n.text) for n in e.names],
                fields=_fields(e),
                meaning=main.meaning if main else None,
                relation=main.relation if main else None,
                also=[u.meaning for u in mine if u.use == "also"],
                pronunciation=said(e.label, main.meaning if main else ""),
                sources=held.get(e.key, {}).get("sources", []),
                skills=held.get(e.key, {}).get("skills", []),
                phonics=held.get(e.key, {}).get("phonics"),
            )
        )
    return WordList(
        name=name,
        domain=file.domain.name,
        path=file.path,
        version=version,
        items=items,
        meanings=_texts(db, (k for i in items for k in (i.meaning, *i.also) if k)),
    )


def _meanings_of(db: Session, text: str, words: Sequence[Entry]) -> list[FoundMeaning]:
    """What `text` can mean, the settled ones first. A word nobody has read yet is still answered from WordNet, whose
    lists of words hold it, but without a `use`: which meaning is the usual one has not been decided."""
    keys = [text.lower(), *(k.lower() for e in words for k in senses.use_keys(e))]
    settled: list[Use] = []
    for k in dict.fromkeys(keys):  # its own meanings, or else its base word's; never a mixture
        q = select(Use).where(Use.source == "word", func.lower(Use.key) == k, Use.meaning != "")
        settled = list(db.scalars(q.order_by(Use.use.desc(), Use.position)))
        if settled:
            break
    held = literal("|").concat(func.lower(Meaning.words)).concat("|")
    q = select(Meaning.key).where(held.contains(f"|{text.lower()}|", autoescape=True)).order_by(Meaning.position)
    use = {u.meaning: u.use for u in settled}
    texts = _texts(db, [*use, *(others := list(db.scalars(q)))])
    return [FoundMeaning(**texts[k].model_dump(), use=use.get(k)) for k in dict.fromkeys([*use, *others]) if k in texts]


def find(db: Session, name: str) -> Found:
    """Everything held about one everyday word or phrase; empty lists where there is nothing. Nothing is guessed: a
    keyword or part of a name does not match (search `/api/entries` for that)."""
    text = " ".join(name.split())
    folded = fold(text)
    # A picture's aliases are search keywords ("gold" for a medal), so they do not name it; its heading and plural do.
    named = select(Name.entry_id).where(Name.folded == folded, Name.kind != "keyword")
    q = select(Entry).where(Entry.kind.in_(LISTED), or_(Entry.folded == folded, Entry.id.in_(named)))
    options = (selectinload(Entry.fields), selectinload(Entry.names), selectinload(Entry.file))
    hits = list(db.scalars(q.order_by(Entry.folded != folded, Entry.position, Entry.id).options(*options)))
    words = [e for e in hits if e.kind == "word"]

    by: dict[int, tuple[Entry, By]] = {}
    of = select(Entry).where(Entry.kind == "picture").order_by(Entry.position).options(*options)
    if chosen := {ref for e in words if (ref := _fields(e).get(PICKED))}:
        heading = select(Name.entry_id).where(Name.text.in_(chosen), Name.kind == "alias")
        by |= {e.id: (e, "chosen") for e in db.scalars(of.where(or_(Entry.label.in_(chosen), Entry.id.in_(heading))))}
    for e in hits:
        if e.kind == "picture":
            by.setdefault(e.id, (e, "name"))

    meanings = _meanings_of(db, text, words)
    if not any(m.use == "main" for m in meanings):
        # Nobody has settled the word, but its picture is settled: a "bench" we have a picture of is the seat.
        shown = [e.key for e, _ in by.values()]
        q = select(Use).where(Use.source == "picture", Use.key.in_(shown), Use.relation == "exact")
        fits = {u.key: u.meaning for u in db.scalars(q)}
        if first := next((fits[k] for k in shown if k in fits), None):
            main = FoundMeaning(**_texts(db, [first])[first].model_dump(), use="main")
            meanings = [main, *(m for m in meanings if m.id != first)]
    same = {m.id for m in meanings if m.use == "main"}
    uses = {u.key: u for u in db.scalars(select(Use).where(Use.source == "picture", Use.meaning.in_(same)))}
    for e in db.scalars(of.where(Entry.key.in_(uses))):
        by.setdefault(e.id, (e, "meaning"))
    concepts = {_fields(e).get("variant_of") for e, _ in by.values()} - {None}
    owners = {e.key: e.label for e in db.scalars(select(Entry).where(Entry.kind == "picture", Entry.key.in_(concepts)))}

    def picture(e: Entry, how: By) -> FoundPicture:
        row = _fields(e)
        relation = uses[e.key].relation if e.key in uses else None
        return FoundPicture(
            id=e.key,
            name=e.label,
            heading=row.get("heading") or e.label,
            by=how,
            relation=relation,
            variant_of=owners.get(row.get("variant_of") or ""),
            variant=row.get("variant"),
        )

    return Found(
        name=text,
        # Among pictures with the same meaning, one that is exactly it comes before one kind of it.
        pictures=sorted(
            (picture(e, how) for e, how in by.values()), key=lambda p: p.by == "meaning" and p.relation != "exact"
        ),
        words=[ListedWord(list=list_name(e.file), id=e.key, label=e.label, fields=_fields(e)) for e in words],
        meanings=meanings,
    )


def meaning(db: Session, key: str) -> MeaningDetail:
    """One meaning with its place in the tree and everything of ours that has it."""
    m = db.scalar(select(Meaning).where(Meaning.key == key))
    if m is None:
        raise KeyError(f"There is no meaning {key} here.")
    above: dict[str, MeaningText] = {}
    level = _parts(m.kind_of)
    while level:
        found = _texts(db, level)
        above |= {k: found[k] for k in level if k in found and k not in above}
        level = [p for k in level if k in found for p in found[k].kind_of if p not in above]
    held = literal("|").concat(Meaning.kind_of).concat("|")
    kinds = db.scalars(select(Meaning).where(held.contains(f"|{key}|")).order_by(Meaning.position))
    uses = list(db.scalars(select(Use).where(Use.meaning == key).order_by(Use.position)))

    def of(source: str) -> list[Labelled]:
        return [Labelled(id=u.key, label=u.label) for u in uses if u.source == source]

    return MeaningDetail(
        **_text(m).model_dump(),
        above=list(above.values()),
        kinds=[_text(k) for k in kinds],
        held_by_words=of("word"),
        held_by_pictures=of("picture"),
        held_by_places=of("place"),
    )
