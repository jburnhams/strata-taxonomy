"""The things apps have assets of: their names, variants and meaning, held here once.

An app (Etch for pictures, strata-threedee for models) keeps a concept's id beside each asset and nothing else about the
thing, so a word finds the same one everywhere. The picture catalogue's rows come in with every import (`sync`): a row
with `variant_of` is not a concept of its own but other names of the one it belongs to, tagged with its `variant`. What
the catalogue does not have (a flag, a map, a model's "bus stop") an app adds (`ensure`), and it is kept here only.

`book` is the whole set with a version, which an app reads and holds in memory; it asks `version` to know when to read
it again."""

import re
from collections.abc import Iterable, Mapping, Sequence
from typing import Literal

from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload
from strata_python.assets.names import clean_name, parse_tags, parse_variants
from strata_python.contracts import ApiModel

from taxonomy.models import Concept, ConceptName, Domain, Entry, File, Revision, Use

CATALOGUE = "domains/pictures/concepts.csv"
# A `keyword` is a search word ("car" for an aerial tramway): it finds a concept in a search and never answers for it.
NOT_NAMES = ("keyword", "merged-word")
Kind = Literal["illustration", "diagram", "map"]
NAME_LIMIT = 120


class Name(ApiModel):
    text: str
    tags: str = ""
    source: str = "added"


class ConceptOut(ApiModel):
    """A concept as apps read it. `merged` are the ids of concepts found to be this one, each with the tags of the
    assets it meant, so an app holding an old id still finds the thing."""

    id: int
    name: str
    heading: str
    plural: str
    kind: str
    category: str
    subject_group: str
    meaning: str
    description: str
    variants: str
    names: list[Name]
    merged: dict[int, str]


class Book(ApiModel):
    version: int
    concepts: list[ConceptOut]


class Version(ApiModel):
    version: int


class NewConcept(ApiModel):
    """What an app knows of a thing it has an asset of. `strict` matches an existing concept by its own name or heading
    only, for an app handing over concepts it held itself, two of which may share a looser name."""

    name: str
    heading: str = ""
    plural: str = ""
    kind: Kind = "illustration"
    category: str = ""
    subject_group: str = ""
    meaning: str = ""
    description: str = ""
    variants: str = ""
    names: list[Name] = Field(default_factory=list[Name])
    strict: bool = False


class Ensured(ApiModel):
    """`tags` are what the name asked for stands for ("double bed" answers bed, `double`)."""

    concept: ConceptOut
    tags: str
    created: bool


class Change(ApiModel):
    """Only what is given is changed."""

    name: str | None = None
    heading: str | None = None
    plural: str | None = None
    kind: Kind | None = None
    category: str | None = None
    subject_group: str | None = None
    meaning: str | None = None
    description: str | None = None
    variants: str | None = None


class Merge(ApiModel):
    other: int
    tags: list[str] = Field(default_factory=list[str])


TEXT_FIELDS = ("heading", "plural", "category", "subject_group", "meaning", "description", "variants")


def version(db: Session) -> int:
    row = db.get(Revision, 1)
    return row.number if row else 0


def _moved(db: Session) -> None:
    row = db.get(Revision, 1)
    if row is None:
        db.add(Revision(id=1, number=1))
    else:
        row.number += 1


def _text(value: str, limit: int = NAME_LIMIT) -> str:
    clean = clean_name(value)
    if "\x00" in clean or len(clean) > limit:
        raise ValueError(f"A name is at most {limit} characters of text; not {value[:80]!r}.")
    return clean


def _tags(tags: str) -> str:
    return parse_tags(tags.split())


def _add_name(concept: Concept, name: Name, filed: bool = False) -> bool:
    """One row per word on a concept: a name outranks a search word of the same text."""
    text = _text(name.text)
    if not text:
        return False
    held = next((n for n in concept.names if n.text == text), None)
    if held is None:
        concept.names.append(ConceptName(text=text, source=name.source, tags=_tags(name.tags), filed=filed))
        return True
    if held.source in NOT_NAMES and name.source not in NOT_NAMES:
        held.source, held.tags, held.filed = name.source, _tags(name.tags), filed
        return True
    return False


def _all(db: Session) -> list[Concept]:
    return list(db.scalars(select(Concept).options(selectinload(Concept.names)).order_by(Concept.id)))


def _out(c: Concept, merged: dict[int, str]) -> ConceptOut:
    return ConceptOut(
        id=c.id,
        name=c.name,
        heading=c.heading,
        plural=c.plural,
        kind=c.kind,
        category=c.category,
        subject_group=c.subject_group,
        meaning=c.meaning,
        description=c.description,
        variants=c.variants,
        names=[Name(text=n.text, tags=n.tags, source=n.source) for n in c.names],
        merged=merged,
    )


def book(db: Session) -> Book:
    rows = _all(db)
    merged: dict[int, dict[int, str]] = {}
    for c in rows:
        if c.merged_into is not None:
            merged.setdefault(c.merged_into, {})[c.id] = c.merged_tags
    return Book(version=version(db), concepts=[_out(c, merged.get(c.id, {})) for c in rows if c.merged_into is None])


def _get(db: Session, concept_id: int) -> Concept:
    """The concept an id means now, following merges. KeyError (a 404) when there never was one."""
    c = db.get(Concept, concept_id)
    if c is None:
        raise KeyError(f"There is no concept {concept_id}.")
    while c.merged_into is not None:
        c = db.get_one(Concept, c.merged_into)
    return c


def one(db: Session, concept_id: int) -> ConceptOut:
    c = _get(db, concept_id)
    q = select(Concept.id, Concept.merged_tags).where(Concept.merged_into == c.id)
    return _out(c, {r.id: r.merged_tags for r in db.execute(q)})


def _named(db: Session, name: str, strict: bool) -> tuple[Concept, str] | None:
    """As `strata_python.assets` finds by name: a heading, then a name, a plural, another name; the older wins a tie."""
    live = Concept.merged_into.is_(None)
    columns = (Concept.heading, Concept.name) if strict else (Concept.heading, Concept.name, Concept.plural)
    for column in columns:
        if c := db.scalar(select(Concept).where(live, func.lower(column) == name).order_by(Concept.id).limit(1)):
            return c, ""
    if strict:
        return None
    q = (
        select(Concept, ConceptName.tags)
        .join(ConceptName, ConceptName.concept_id == Concept.id)
        .where(live, ConceptName.text == name, ConceptName.source.not_in(NOT_NAMES))
    )
    row = db.execute(q.order_by(Concept.id).limit(1)).first()
    return (row[0], row[1]) if row else None


def ensure(db: Session, new: NewConcept) -> Ensured:
    """The concept of this name, made if there is none. What the concept already says is kept: an app fills blanks and
    adds names, and never overwrites."""
    name = _text(new.name)
    if not name:
        raise ValueError("A concept needs a name.")
    parse_variants(new.variants)
    found = _named(db, name, new.strict)
    if found is None and new.heading:
        found = _named(db, _text(new.heading, 160), strict=True)
    created = found is None
    if found is None:
        # A name merged away and asked for strictly is still that concept's row, which holds the unique name.
        if old := db.scalar(select(Concept).where(Concept.name == name)):
            return Ensured(concept=one(db, old.id), tags=old.merged_tags, created=False)
        c, tags = Concept(name=name, kind=new.kind), ""
        db.add(c)
    else:
        c, tags = found
    changed = created
    for field in TEXT_FIELDS:
        value = getattr(new, field).strip()
        if value and not getattr(c, field):
            setattr(c, field, value)
            changed = True
    for n in new.names:
        if clean_name(n.text) not in (c.name, c.heading.lower()):
            changed = _add_name(c, n) or changed
    if not created and name not in (c.name, c.heading.lower(), c.plural.lower()):
        changed = _add_name(c, Name(text=name, tags=tags)) or changed
    if changed:
        _moved(db)
    db.commit()
    return Ensured(concept=one(db, c.id), tags=tags, created=created)


def change(db: Session, concept_id: int, new: Change) -> ConceptOut:
    c = _get(db, concept_id)
    given = {k: v.strip() for k, v in new.model_dump(exclude_none=True).items()}
    if "variants" in given:
        parse_variants(given["variants"])
    if "name" in given:
        given["name"] = _text(given["name"])
        if not given["name"]:
            raise ValueError("A concept needs a name.")
        if db.scalar(select(Concept.id).where(Concept.name == given["name"], Concept.id != c.id)):
            raise ValueError(f"Another concept is called {given['name']!r}; merge the two instead.")
    for field, value in given.items():
        setattr(c, field, value)
    _moved(db)
    db.commit()
    return one(db, c.id)


def add_name(db: Session, concept_id: int, name: Name) -> ConceptOut:
    c = _get(db, concept_id)
    if _add_name(c, name):
        _moved(db)
        db.commit()
    return one(db, c.id)


def remove_name(db: Session, concept_id: int, text: str) -> ConceptOut:
    c = _get(db, concept_id)
    held = next((n for n in c.names if n.text == clean_name(text)), None)
    if held is None:
        raise KeyError(f"{c.name} has no other name {text!r}.")
    c.names.remove(held)
    _moved(db)
    db.commit()
    return one(db, c.id)


def merge(db: Session, concept_id: int, other_id: int, tags: Sequence[str] = ()) -> ConceptOut:
    """Make `other` the same thing as this concept, its assets being the ones tagged `tags`. Both ids, and every name
    either had, go on working."""
    c, other = _get(db, concept_id), _get(db, other_id)
    if c.id == other.id:
        return one(db, c.id)
    given = parse_tags(tags)

    def with_tags(more: str) -> str:
        return parse_tags([*given.split(), *more.split()])

    moving = [Name(text=t, source="merged", tags=given) for t in (other.name, other.heading, other.plural) if t]
    moving += [
        Name(text=n.text, tags=with_tags(n.tags), source="merged-word" if n.source in NOT_NAMES else "merged")
        for n in other.names
    ]
    for n in moving:
        if clean_name(n.text) not in (c.name, c.heading.lower()):
            _add_name(c, n)
    other.names = []
    for older in db.scalars(select(Concept).where(Concept.merged_into == other.id)):
        older.merged_into, older.merged_tags = c.id, with_tags(older.merged_tags)
    other.merged_into, other.merged_tags = c.id, given
    _moved(db)
    db.commit()
    return one(db, c.id)


# ---------- from the catalogue


def _listed(value: str) -> list[tuple[str, str]]:
    """A picture's `aliases` cell, as (text, source). Words with only spaces between are the search words its emoji came
    with (one with a colon is an exact id, `map:uk-countries`); once a delimiter is there every entry is a name."""
    listed = re.search(r"[|,]", value) is not None
    pieces = re.split(r"[|,]", value) if listed else value.split()
    return [(t, "catalogue" if listed or ":" in t else "keyword") for p in pieces if (t := clean_name(p))]


def _fields(e: Entry) -> dict[str, str]:
    return {f.name: f.value.strip() for f in e.fields}


def _row_names(row: Mapping[str, str], tags: str) -> list[Name]:
    own = [row.get("name", ""), row.get("heading", ""), row.get("plural", "")]
    out = [Name(text=t, tags=tags, source="catalogue") for t in own if t]
    return out + [Name(text=t, tags=tags, source=s) for t, s in _listed(row.get("aliases", "")) if len(t) <= NAME_LIMIT]


def _meanings(db: Session, source: str) -> dict[str, tuple[str, str]]:
    """Each entry's usual meaning and how well it fits."""
    q = select(Use).where(Use.source == source, Use.use == "main", Use.meaning != "").order_by(Use.position)
    out: dict[str, tuple[str, str]] = {}
    for u in db.scalars(q):
        out.setdefault(u.key, (u.meaning, u.relation))
    return out


def _everyday(
    db: Session, names: set[str], by_meaning: Mapping[str, set[int]], picked: Mapping[str, int]
) -> dict[str, int]:
    """Words that name no picture, and the one each should find: the picture a word list chose for it ("sheep": `ewe`),
    else the only picture that means exactly what the word usually means ("torch": `flashlight`). Where several do, none
    is guessed, and an inflected word is left to its own."""
    meant, chosen = dict[str, int](), dict[str, int]()
    uses = _meanings(db, "word")
    q = select(Entry).where(Entry.kind == "word").options(selectinload(Entry.fields)).order_by(Entry.id)
    for w in db.scalars(q):
        word, row = clean_name(w.label), _fields(w)
        if not word or len(word) > NAME_LIMIT or word in names or clean_name(row.get("lemma", w.label)) != word:
            continue
        if (ref := clean_name(row.get("picture_ref", ""))) in picked:
            chosen.setdefault(word, picked[ref])
        same = by_meaning.get(uses.get(w.label, ("", ""))[0], set())
        if len(same) == 1:
            meant.setdefault(word, next(iter(same)))
    return meant | chosen


def sync(db: Session) -> int:
    """Bring the concepts up to the catalogue as it is held now, keeping every id and every name an app added. Answers
    how many concepts the catalogue gives. The caller commits."""
    q = select(Entry).join(File).join(Domain).where(File.path == CATALOGUE).options(selectinload(Entry.fields))
    rows = {e.key: _fields(e) for e in db.scalars(q.order_by(Entry.position))}
    if not rows:
        return 0
    db.flush()
    held = _all(db)
    by_id = {c.id: c for c in held}
    by_key = {c.catalogue: c for c in held if c.catalogue}
    by_name = {c.name: c for c in held}

    def current(c: Concept) -> tuple[Concept, str]:
        tags = c.merged_tags
        while c.merged_into is not None:
            c = by_id[c.merged_into]
        return c, tags

    before = _snapshot(held)
    for c in held:
        c.names = [n for n in c.names if not n.filed]  # what an import gave, it gives again
    db.flush()  # the old names go before the same ones come back
    owners = {k: r for k, r in rows.items() if r.get("variant_of") not in rows}
    meanings = _meanings(db, "picture")
    of: dict[str, tuple[Concept, str]] = {}  # catalogue id: its concept, and the tags it stands for
    for key, row in owners.items():
        name = _text(row["name"])
        c = by_key.get(key) or by_name.get(name)
        if c is None:
            c = Concept(name=name)
            db.add(c)
            by_name[name] = c
        c.catalogue = key
        if c.merged_into is not None:
            of[key] = current(c)
            continue
        meaning, relation = meanings.get(key, ("", ""))
        c.heading = row.get("heading", "") or name
        c.plural = row.get("plural", "") or c.plural
        c.subject_group = row.get("subject_group", "") or c.subject_group
        c.variants = row.get("facets", "") or c.variants
        # Only an exact fit is what it means: a red circle is one kind of circle, not what "circle" means.
        c.meaning = meaning if relation == "exact" else ""
        of[key] = c, ""
    for key, row in rows.items():
        if key in owners:
            concept, tags = of[key]
        else:
            concept, tags = of.get(row["variant_of"], (None, ""))
            if concept is None:
                continue
            tags = parse_tags([*tags.split(), *row.get("variant", "").split()])
            if (was := by_key.get(key)) and was.merged_into is None and was is not concept:
                was.merged_into, was.merged_tags = concept.id, tags
        for n in _row_names(row, tags):
            if clean_name(n.text) not in (concept.name, concept.heading.lower()) or n.tags:
                _add_name(concept, n, filed=True)
    db.flush()
    named = {t for r in rows.values() for k in ("name", "heading", "plural") if (t := clean_name(r.get(k, "")))}
    by_meaning: dict[str, set[int]] = {}
    for c, _ in of.values():
        if c.meaning:
            by_meaning.setdefault(c.meaning, set()).add(c.id)
    picked = {
        t: of[k][0].id
        for k, r in rows.items()
        if k in of
        for t in (clean_name(r["name"]), clean_name(r.get("heading", "")))
        if t
    }
    ids = {c.id: c for c, _ in of.values()}
    for word, concept_id in _everyday(db, named, by_meaning, picked).items():
        _add_name(ids[concept_id], Name(text=word, source="word"), filed=True)
    db.flush()
    if _snapshot(_all(db)) != before:
        _moved(db)
    return len(owners)


def _snapshot(rows: Iterable[Concept]) -> set[tuple[object, ...]]:
    """All the concepts say, to tell whether a sync changed any of it."""
    return {
        (
            c.id,
            c.name,
            c.merged_into,
            c.merged_tags,
            *(getattr(c, f) for f in TEXT_FIELDS),
            tuple(sorted((n.text, n.tags, n.source) for n in c.names)),
        )
        for c in rows
    }
