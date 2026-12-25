"""Read the vocabularies: which domains there are, which word to use for something, and what one entry says.

Functions take the caller's `Session` (the server's per-request `DbSession`, the CLI's `db.session()`, a test's
`db_session`). The answers are `contracts.ApiModel`s, which the routes declare, so `/api/openapi.json` describes them
and the web app's types are generated from it (`web/src/api.generated.ts`) instead of being written twice."""

import datetime
from typing import Any, Literal, get_args

from sqlalchemy import and_, case, exists, func, literal, or_, select
from sqlalchemy.orm import Session, selectinload
from strata_python.contracts import ApiModel, Page

from taxonomy import pronunciation, senses
from taxonomy.checkout import MEANINGS
from taxonomy.grammar import fold
from taxonomy.models import Domain, Entry, Field, File, Link, Name

Kind = Literal["term", "facet", "picture", "word"]
KINDS: tuple[Kind, ...] = get_args(Kind)
# What describes an entry in one line, whichever file it came from: the first of these fields it has.
DESCRIBED_BY = ("Definition", "Question", "subject_group", "category", "sound")


class FileSummary(ApiModel):
    path: str
    slug: str
    entries: int
    exported: bool
    changed: datetime.datetime


class DomainSummary(ApiModel):
    name: str
    purpose: str
    terms: int
    approved: int
    candidates: int
    facets: int
    pictures: int
    words: int
    files: list[FileSummary]


class EntrySummary(ApiModel):
    """An entry in a list. Its address is domain, file and key; `description` is its definition, or what stands in for
    one."""

    domain: str
    file: str
    key: str
    kind: Kind
    label: str
    status: str | None
    description: str | None


class OtherName(ApiModel):
    kind: str
    text: str


class Hit(EntrySummary):
    """An entry a search found. `found_by` is the other name that matched, when the label itself did not. Its kind
    matters: an alias means "use this entry's label instead", a picture's keyword only that the two go together."""

    id: int
    found_by: OtherName | None


class FieldValue(ApiModel):
    name: str
    value: str


class LinkTo(ApiModel):
    """A link to or from an entry. `label` is None when the target is not in the database."""

    kind: str
    domain: str
    file: str
    key: str
    label: str | None


class EntryDetail(EntrySummary):
    names: list[OtherName]
    fields: list[FieldValue]
    links: list[LinkTo]
    linked_from: list[LinkTo]
    same_word: list[EntrySummary]
    pronunciation: str | None  # British IPA of the label


def _utc(t: datetime.datetime) -> datetime.datetime:
    # Every time stored here is UTC. SQLite keeps no zone, so its times come back naive.
    return t.replace(tzinfo=datetime.UTC) if t.tzinfo is None else t.astimezone(datetime.UTC)


def domains(db: Session) -> list[DomainSummary]:
    """Every domain by name, with how much is in it and which of its files are exported. `meanings` is left out: its rows
    are WordNet's, not a vocabulary of ours (wordlists.py serves them)."""
    counts: dict[tuple[int, str, str | None], int] = {}
    per_file: dict[int, int] = {}
    q = select(Entry.file_id, Entry.kind, Entry.status, func.count()).group_by(Entry.file_id, Entry.kind, Entry.status)
    for file_id, kind, status, n in db.execute(q):
        counts[file_id, kind, status] = n
        per_file[file_id] = per_file.get(file_id, 0) + n
    out: list[DomainSummary] = []
    for d in db.scalars(
        select(Domain).options(selectinload(Domain.files)).where(Domain.name != MEANINGS).order_by(Domain.name)
    ):
        ids = {f.id for f in d.files}

        def count(kind: Kind, status: str | None = None, ids: set[int] = ids) -> int:
            return sum(
                n for (f, k, s), n in counts.items() if f in ids and k == kind and (status is None or s == status)
            )

        out.append(
            DomainSummary(
                name=d.name,
                purpose=d.purpose,
                terms=count("term"),
                approved=count("term", "approved"),
                candidates=count("term", "candidate"),
                facets=count("facet"),
                pictures=count("picture"),
                words=count("word"),
                files=[
                    FileSummary(
                        path=f.path,
                        slug=f.slug,
                        entries=per_file.get(f.id, 0),
                        exported=f.exported,
                        changed=_utc(f.changed),
                    )
                    for f in d.files
                ],
            )
        )
    return out


def count(db: Session) -> int:
    """How many entries there are in all."""
    return db.scalar(select(func.count()).select_from(Entry)) or 0


def _summary(e: Entry) -> dict[str, Any]:
    values = {f.name: f.value for f in e.fields}
    described = next((values[n] for n in DESCRIBED_BY if n in values), None)
    return {
        "domain": e.file.domain.name,
        "file": e.file.slug,
        "key": e.key,
        "kind": e.kind,
        "label": e.label,
        "status": e.status,
        "description": " ".join(described.split()) if described else None,
    }


_WITH_FILE = selectinload(Entry.file).selectinload(File.domain)


def search(
    db: Session,
    q: str = "",
    *,
    domain: str | None = None,
    kind: Kind | None = None,
    status: str | None = None,
    after: int | None = None,
    limit: int = 50,
) -> Page[Hit]:
    """Entries for these words, best first: the label itself, then another name for it, a label that starts with the
    words, one that contains them, another name that contains them, and last a definition that does. With no words,
    everything in alphabetical order. `after` is the id of the last entry the caller holds."""
    words = fold(q)
    named = exists().where(Name.entry_id == Entry.id)
    defined = exists().where(
        Field.entry_id == Entry.id,
        Field.name == "Definition",
        func.lower(func.replace(Field.value, "\n  ", " ")).contains(q.strip().lower(), autoescape=True),
    )
    rank = case(
        (literal(words) == "", 0),
        (Entry.folded == words, 0),
        (named.where(Name.folded == words, Name.kind != "keyword"), 1),
        (Entry.folded.startswith(words, autoescape=True), 2),
        (Entry.folded.contains(words, autoescape=True), 3),
        (named.where(Name.folded.contains(words, autoescape=True)), 4),
        (defined, 5),
        else_=9,
    )
    found = select(Entry.id, Entry.folded, rank.label("rank")).join(File).join(Domain)
    for column, value in ((Domain.name, domain), (Entry.kind, kind), (Entry.status, status)):
        if value is not None:
            found = found.where(column == value)
    f = found.subquery()
    page = select(f.c.id, f.c.rank).where(f.c.rank < 9).order_by(f.c.rank, f.c.folded, f.c.id).limit(limit + 1)
    if after is not None:
        # The last row's place is read again rather than carried in the cursor, which stays one id whatever the order.
        last = db.execute(select(f.c.rank, f.c.folded).where(f.c.id == after)).one_or_none()
        if last is None:
            raise ValueError("The list has changed since that page. Search again.")
        page = page.where(
            or_(
                f.c.rank > last.rank,
                and_(f.c.rank == last.rank, f.c.folded > last.folded),
                and_(f.c.rank == last.rank, f.c.folded == last.folded, f.c.id > after),
            )
        )
    rows = db.execute(page).all()
    ids = [r.id for r in rows[:limit]]
    q_entries = select(Entry).where(Entry.id.in_(ids))
    options = (_WITH_FILE, selectinload(Entry.fields), selectinload(Entry.names))
    entries = {e.id: e for e in db.scalars(q_entries.options(*options))}
    items = [Hit(**_summary(entries[i]), id=i, found_by=_found_by(entries[i], words)) for i in ids]
    return Page[Hit](items=items, next=str(ids[-1]) if len(rows) > limit else None)


def _found_by(e: Entry, words: str) -> OtherName | None:
    if words in e.folded:
        return None
    n = next((n for n in e.names if n.folded == words), None) or next((n for n in e.names if words in n.folded), None)
    return OtherName(kind=n.kind, text=n.text) if n else None


def entry(db: Session, domain: str, file: str, key: str) -> EntryDetail:
    """One entry by its address, with what it points at, what points at it, and where else its word is used."""
    e = db.scalar(
        select(Entry).join(File).join(Domain).where(Domain.name == domain, File.slug == file, Entry.key == key)
    )
    if e is None:
        raise KeyError(f"There is no {key} in {domain}/{file}.")
    targets = {(x.domain, x.slug, x.key) for x in e.links}
    labels: dict[tuple[str, str, str], str] = {}
    if targets:
        q = select(Domain.name, File.slug, Entry.key, Entry.label).join(File, File.id == Entry.file_id).join(Domain)
        q = q.where(Entry.key.in_({k for _, _, k in targets}))
        labels = {(d, s, k): label for d, s, k, label in db.execute(q)}
    from_q = (
        select(Link.kind, Entry)
        .join(Entry, Entry.id == Link.entry_id)
        .where(Link.domain == domain, Link.slug == file, Link.key == key)
        .order_by(Link.kind, Entry.folded, Entry.id)
        .options(_WITH_FILE)
    )
    same_q = (
        select(Entry)
        .where(Entry.folded == e.folded, Entry.id != e.id)
        .order_by(Entry.kind, Entry.id)
        .options(_WITH_FILE, selectinload(Entry.fields))
    )
    return EntryDetail(
        **_summary(e),
        names=[OtherName(kind=n.kind, text=n.text) for n in e.names],
        fields=[FieldValue(name=f.name, value=_unwrapped(f.value)) for f in e.fields],
        links=[
            LinkTo(kind=x.kind, domain=x.domain, file=x.slug, key=x.key, label=labels.get((x.domain, x.slug, x.key)))
            for x in e.links
        ],
        linked_from=[
            LinkTo(kind=k, domain=o.file.domain.name, file=o.file.slug, key=o.key, label=o.label)
            for k, o in db.execute(from_q)
        ],
        same_word=[EntrySummary(**_summary(o)) for o in db.scalars(same_q)],
        pronunciation=pronunciation.sayer()(e.label, senses.main_meaning(e, senses.uses_of(db))),
    )


def _unwrapped(value: str) -> str:
    """Wrapped text on one line; a nested list keeps a line for each item."""
    lines: list[str] = []
    for line in value.split("\n"):
        if not lines or line.lstrip().startswith("- "):
            lines.append(line.strip())
        else:
            lines[-1] = f"{lines[-1]} {line.strip()}".strip()
    return "\n".join(x for x in lines if x)
