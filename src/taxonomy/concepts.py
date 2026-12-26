"""The things apps have assets of: their names, variants and meaning, held here once.

An app (Etch for pictures, strata-threedee for models) keeps a concept's id beside each asset and nothing else about the
thing, so a word finds the same one everywhere. The picture catalogue's rows come in with every import (`sync`): a row
with `variant_of` is not a concept of its own but other names of the one it belongs to, tagged with its `variant`. What
the catalogue does not have (a flag, a map, a model's "bus stop") an app adds (`ensure`), and it is kept here only.

`book` is the whole set with a version, which an app reads and holds in memory; it asks `version` to know when to read
it again."""

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Literal

from pydantic import Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, selectinload
from strata_python.assets.names import clean_name, parse_tags, parse_variants
from strata_python.clients.taxonomy import name_table
from strata_python.contracts import ApiModel

from taxonomy import pronunciation
from taxonomy import world as world_facts
from taxonomy.models import Concept, ConceptName, ConceptWorld, Domain, Entry, File, Meaning, Revision, Use

CATALOGUE = "domains/pictures/concepts.csv"
# A `keyword` is a search word ("car" for an aerial tramway): it finds a concept in a search and never answers for it.
NOT_NAMES = ("keyword", "merged-word")
Kind = Literal["illustration", "diagram", "map"]
NAME_LIMIT = 120


class Name(ApiModel):
    text: str
    tags: str = Field("", max_length=400)
    source: str = Field("added", max_length=20)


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
    pronunciation: str | None  # British IPA of the name
    kind_of: list[str] = Field(default_factory=list[str])  # direct WordNet hypernym labels from `meanings`
    world: world_facts.WorldFactsOut | None = None
    world_variants: dict[str, world_facts.WorldFactsOut] = Field(default_factory=dict[str, world_facts.WorldFactsOut])


class Book(ApiModel):
    version: int
    concepts: list[ConceptOut]
    # What each name means, settled here so every app reads a name the same way: name -> (concept id, tags).
    called: dict[str, tuple[int, str]]


class Version(ApiModel):
    version: int


class NewConcept(ApiModel):
    """What an app knows of a thing it has an asset of. `strict` matches an existing concept by its own name or heading
    only, for an app handing over concepts it held itself, two of which may share a looser name."""

    name: str
    heading: str = Field("", max_length=160)
    plural: str = Field("", max_length=120)
    kind: Kind = "illustration"
    category: str = Field("", max_length=60)
    subject_group: str = Field("", max_length=40)
    meaning: str = Field("", max_length=40)
    description: str = Field("", max_length=400)
    variants: str = Field("", max_length=400)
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
    heading: str | None = Field(None, max_length=160)
    plural: str | None = Field(None, max_length=120)
    kind: Kind | None = None
    category: str | None = Field(None, max_length=60)
    subject_group: str | None = Field(None, max_length=40)
    meaning: str | None = Field(None, max_length=40)
    description: str | None = Field(None, max_length=400)
    variants: str | None = Field(None, max_length=400)


class Merge(ApiModel):
    other: int
    tags: list[str] = Field(default_factory=list[str])


TEXT_FIELDS = ("heading", "plural", "category", "subject_group", "meaning", "description", "variants")


def version(db: Session) -> int:
    return db.scalar(select(Revision.number).where(Revision.id == 1)) or 0


def reload(db: Session) -> None:
    """Move the revision on with nothing changed here, so apps read the book again: what it answers with has changed."""
    _moved(db)


def _lock(db: Session) -> None:
    """Take the revision's row before reading anything to be changed, so writers go one at a time: two merges could
    otherwise each pass the other and leave a ring of redirects. The migration makes the row."""
    db.flush()
    db.execute(update(Revision).where(Revision.id == 1).values(number=Revision.number))
    db.expire_all()  # what was read before the lock may have changed while waiting for it


def _moved(db: Session) -> None:
    db.execute(update(Revision).where(Revision.id == 1).values(number=Revision.number + 1))


def lock(db: Session) -> None:
    _lock(db)


def moved(db: Session) -> None:
    _moved(db)


def get(db: Session, concept_id: int) -> Concept:
    return _get(db, concept_id)


def live(db: Session, concept_id: int) -> Concept:
    """An unmerged concept for mutation; rejects merged ids so a delayed write cannot hit the wrong record."""
    raw = db.get(Concept, concept_id)
    if raw is None:
        raise KeyError(f"There is no concept {concept_id}.")
    if raw.merged_into is not None:
        target = _get(db, concept_id)
        tags = f" (variant {raw.merged_tags!r})" if raw.merged_tags else ""
        raise ValueError(
            f"Concept {concept_id} was merged into concept {target.id} ({target.name!r}){tags}; "
            f"update concept {target.id} directly."
        )
    return raw


def named(db: Session, name: str, *, strict: bool = False) -> tuple[Concept, str] | None:
    return _named(db, name, strict)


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
        held.source, held.tags, held.filed = name.source, _tags(name.tags), held.filed and filed
        return True
    if held.filed and not filed:
        held.filed = False  # an app gave it too, so it outlasts the catalogue's
        return True
    return False


def _all(db: Session) -> list[Concept]:
    q = select(Concept).options(selectinload(Concept.names), selectinload(Concept.world_records)).order_by(Concept.id)
    return list(db.scalars(q.execution_options(populate_existing=True)))


def kind_of_snapshot(db: Session) -> dict[str, tuple[str, ...]]:
    """Resolved hypernym labels for all live concepts' meanings, so checkout imports detect hypernym label changes."""
    keys = [
        str(m) for m in db.scalars(select(Concept.meaning).where(Concept.merged_into.is_(None), Concept.meaning != ""))
    ]
    return {k: tuple(v) for k, v in _load_kind_of(db, keys).items()}


def _load_kind_of(db: Session, meaning_keys: Iterable[str]) -> dict[str, list[str]]:
    """Map each concept WordNet meaning id to deduplicated labels of its direct hypernyms."""
    wanted = sorted({k for k in meaning_keys if k})
    if not wanted:
        return {}
    parent_ids_by_key: dict[str, list[str]] = {}
    all_parents: set[str] = set()
    for i in range(0, len(wanted), 500):
        rows = db.execute(select(Meaning.key, Meaning.kind_of).where(Meaning.key.in_(wanted[i : i + 500])))
        for key, raw_kind_of in rows:
            parents = [p for p in str(raw_kind_of).split("|") if p]
            parent_ids_by_key[str(key)] = parents
            all_parents.update(parents)
    if not all_parents:
        return {}
    parent_label: dict[str, str] = {}
    parent_list = sorted(all_parents)
    for i in range(0, len(parent_list), 500):
        rows = db.execute(select(Meaning.key, Meaning.words).where(Meaning.key.in_(parent_list[i : i + 500])))
        for pkey, raw_words in rows:
            first = next((w.strip() for w in str(raw_words).split("|") if w.strip()), "")
            if first:
                parent_label[str(pkey)] = first
    out: dict[str, list[str]] = {}
    for key, parents in parent_ids_by_key.items():
        labels = list(dict.fromkeys(parent_label[p] for p in parents if p in parent_label))
        if labels:
            out[key] = labels
    return out


def _out(
    c: Concept,
    merged: dict[int, str],
    said: Callable[[str, str], str | None],
    parts: Sequence[world_facts.PartOut] = (),
    kind_of: Sequence[str] = (),
) -> ConceptOut:
    default_world: world_facts.WorldFactsOut | None = None
    variants: dict[str, world_facts.WorldFactsOut] = {}
    for row in c.world_records:
        if row.variant == "":
            default_world = world_facts.to_out(row, parts)
        else:
            variants[row.variant] = world_facts.to_out(row)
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
        pronunciation=said(c.name, c.meaning),
        kind_of=list(kind_of),
        world=default_world,
        world_variants=variants,
    )


def book(db: Session) -> Book:
    while True:  # read again if a change landed between the rows and their version
        at = version(db)
        rows = _all(db)
        live_rows = [c for c in rows if c.merged_into is None]
        parts = world_facts.load_parts(db, (c.id for c in live_rows))
        hypernyms = _load_kind_of(db, (c.meaning for c in live_rows))
        if version(db) == at:
            break
    merged: dict[int, dict[int, str]] = {}
    for c in rows:
        if c.merged_into is not None:
            merged.setdefault(c.merged_into, {})[c.id] = c.merged_tags
    said = pronunciation.sayer()
    out = [_out(c, merged.get(c.id, {}), said, parts.get(c.id, ()), hypernyms.get(c.meaning, ())) for c in live_rows]
    return Book(version=at, concepts=out, called=name_table(out))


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
    parts = world_facts.load_parts(db, [c.id]).get(c.id, ())
    hypernyms = _load_kind_of(db, [c.meaning]).get(c.meaning, ())
    return _out(c, {r.id: r.merged_tags for r in db.execute(q)}, pronunciation.sayer(), parts, hypernyms)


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
    _lock(db)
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
        changed = _add_name(c, Name(text=name, tags=tags, source="added")) or changed
    if changed:
        _moved(db)
    db.commit()
    return Ensured(concept=one(db, c.id), tags=tags, created=created)


def change(db: Session, concept_id: int, new: Change) -> ConceptOut:
    _lock(db)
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
    _lock(db)
    c = _get(db, concept_id)
    if _add_name(c, name):
        _moved(db)
        db.commit()
    return one(db, c.id)


def remove_name(db: Session, concept_id: int, text: str) -> ConceptOut:
    _lock(db)
    c = _get(db, concept_id)
    held = next((n for n in c.names if n.text == clean_name(text)), None)
    if held is None:
        raise KeyError(f"{c.name} has no other name {text!r}.")
    c.names.remove(held)
    _moved(db)
    db.commit()
    return one(db, c.id)


def _fold(db: Session, c: Concept, other: Concept, given: str) -> None:
    """`other` becomes `c`, meaning its assets tagged `given`: its names and the ids merged into it go with it."""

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
    world_facts.migrate_on_merge(db, c, other, given)
    other.merged_into, other.merged_tags = c.id, given


def merge(db: Session, concept_id: int, other_id: int, tags: Sequence[str] = ()) -> ConceptOut:
    """Make `other` the same thing as this concept, its assets being the ones tagged `tags`. Both ids, and every name
    either had, go on working."""
    _lock(db)
    c, other = _get(db, concept_id), _get(db, other_id)
    if c.id == other.id:
        return one(db, c.id)
    _fold(db, c, other, parse_tags(tags))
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


def _owner(rows: Mapping[str, Mapping[str, str]], key: str) -> tuple[str, str]:
    """The row a variant row belongs to in the end, and the tags it stands for on the way there."""
    tags: list[str] = []
    seen = {key}
    while (up := rows[key].get("variant_of", "")) in rows:
        if up in seen:
            raise ValueError(f"{CATALOGUE}: row {up} is a variant of itself.")
        seen.add(up)
        tags += rows[key].get("variant", "").split()
        key = up
    return key, parse_tags(tags)


def _take(c: Concept, values: Mapping[str, str]) -> None:
    """Write what the catalogue says, leaving a field an app has changed since the last import."""
    for field, value in values.items():
        if getattr(c, field) in ("", c.given.get(field, "")):
            setattr(c, field, value)
    c.given = dict(values)


def sync(db: Session) -> int:
    """Bring the concepts up to the catalogue as it is held now, keeping every id, name and change an app made. Answers
    how many concepts the catalogue gives. The caller commits."""
    q = select(Entry).join(File).join(Domain).where(File.path == CATALOGUE).options(selectinload(Entry.fields))
    rows = {e.key: _fields(e) for e in db.scalars(q.order_by(Entry.position))}
    _lock(db)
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
    places = {k: _owner(rows, k) for k in rows}
    owners = {k: rows[k] for k, (root, _) in places.items() if root == k}
    meanings = _meanings(db, "picture")
    owned: dict[str, Concept] = {}
    for key, row in owners.items():
        name = _text(row["name"])
        c = by_key.get(key)
        if c is None:
            c = by_name.get(name)
            if c is not None and c.catalogue != key and c.catalogue in rows:
                raise ValueError(f"{CATALOGUE}: rows {c.catalogue} and {key} both claim the concept {name!r}.")
        if c is None:
            c = Concept(name=name)
            db.add(c)
            by_name[name] = c
        c.catalogue = key
        owned[key] = c
    db.flush()  # a variant may be folded into a concept made just now, which needs its id
    by_id.update({c.id: c for c in owned.values()})
    for key, c in owned.items():
        if c.merged_into is not None:
            continue
        row = owners[key]
        meaning, relation = meanings.get(key, ("", ""))
        _take(
            c,
            {
                "heading": row.get("heading", "") or _text(row["name"]),
                "plural": row.get("plural", ""),
                "subject_group": row.get("subject_group", ""),
                "variants": row.get("facets", ""),
                # Only an exact fit is what it means: a red circle is one kind of circle, not what "circle" means.
                "meaning": meaning if relation == "exact" else "",
            },
        )
    for key, row in rows.items():
        root, tags = places[key]
        if key == root or not (was := by_key.get(key)) or was.merged_into is not None:
            continue
        concept, more = current(owned[root])
        if was is not concept:
            _fold(db, concept, was, parse_tags([*more.split(), *tags.split(), *row.get("variant", "").split()]))
    of: dict[str, tuple[Concept, str]] = {}  # catalogue id: its concept, and the tags it stands for
    for key, row in rows.items():
        root, tags = places[key]
        concept, more = current(owned[root])
        below = [] if key == root else [*tags.split(), *row.get("variant", "").split()]
        tags = parse_tags([*more.split(), *below])
        of[key] = concept, tags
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
        t: of[k][0].id for k, r in rows.items() for t in (clean_name(r["name"]), clean_name(r.get("heading", ""))) if t
    }
    ids = {c.id: c for c, _ in of.values()}
    for word, concept_id in _everyday(db, named, by_meaning, picked).items():
        _add_name(ids[concept_id], Name(text=word, tags="", source="word"), filed=True)
    db.flush()
    if _snapshot(_all(db)) != before:
        _moved(db)
    return len(owners)


def _world_key(r: ConceptWorld) -> tuple[object, ...]:
    return (
        r.variant,
        r.measure,
        r.size_m,
        r.mass_kg,
        r.shape_hint,
        r.restitution,
        r.friction,
        r.material_family,
        r.density_kg_m3,
        tuple(r.typical_materials),
        tuple(r.usual_colours or []),
        tuple(r.affordances),
        r.wear_slot,
        tuple(r.actions or []),
        tuple(r.states or []),
        tuple(sorted(r.sound_actions.items())),
        r.basis,
        r.source,
    )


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
            tuple(sorted(_world_key(r) for r in c.world_records)),
        )
        for c in rows
    }
