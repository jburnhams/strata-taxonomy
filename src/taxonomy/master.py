"""Writing the word lists here (docs/moving-the-master.md). A list is switched once; from then an import leaves it alone,
this is the only place its words change, and an export publishes it to the taxonomies repository as a copy.

An edit is several words at once, because a rule can need two rows to change together (confusable words name each
other). It is refused if the list changed since it was read, or if it would break a rule the list did not already break.
A word is never deleted, since apps keep its id: it is given the status `deprecated`."""

import datetime
import hashlib
import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from pydantic import Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, selectinload
from strata_python.contracts import ApiModel

from taxonomy import checkout, concepts, wordlists
from taxonomy.models import Entry, File, WordChange, WordSource

PROVENANCE = "curriculum/wordlists"  # in a learning-research checkout
SOURCED = ("sources", "skills", "phonics")
STATUSES = ("candidate", "approved", "deprecated")
SLUG = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")


class WordEdit(ApiModel):
    """What to set on one word; a word whose id the list has not got is added. `fields` are the list's columns, and an
    empty text clears one. `sources`, `skills` and `phonics` replace what is held, and are left alone when None."""

    id: str = Field(min_length=1, max_length=120)
    fields: dict[str, str] = Field(default_factory=dict[str, str])
    sources: list[dict[str, Any]] | None = None
    skills: list[str] | None = None
    phonics: dict[str, Any] | None = None


class Edit(ApiModel):
    """`version` is the list's, as read."""

    version: str
    who: str = Field(min_length=1, max_length=120)
    why: str = Field(min_length=1, max_length=2000)
    words: list[WordEdit] = Field(min_length=1, max_length=2000)


class Undo(ApiModel):
    version: str
    who: str = Field(min_length=1, max_length=120)
    why: str = Field(min_length=1, max_length=2000)


class Edited(ApiModel):
    """`batch` is what to undo; None when nothing differed."""

    batch: int | None
    words: list[str]
    version: str


class WordHistory(ApiModel):
    batch: int
    id: str
    who: str
    why: str
    at: datetime.datetime
    before: dict[str, Any] | None
    after: dict[str, Any]


def _file(db: Session, name: str) -> File:
    q = select(File).options(selectinload(File.domain), selectinload(File.entries).selectinload(Entry.fields))
    found = [
        f
        for f in db.scalars(q.where(File.slug == name))
        if f.columns and name != "concepts" and f.domain.name != checkout.MEANINGS
    ]
    if not found:
        raise KeyError(f"There is no word list called {name}.")
    # Ranked words may still be held from learning-research too; the published list is the one.
    return min(found, key=lambda f: (not f.path.startswith("domains/"), f.path))


def switch(db: Session, name: str, on: bool = True, *, force: bool = False) -> str:
    """Make this app the place a list is written, or give it back to the repository's file."""
    file = _file(db, name)
    if on and "id" not in (file.columns or []):
        raise ValueError(f"{file.path} has no id column: import the published list, then switch that.")
    if not on and not force and hashlib.sha256(checkout.render(file).encode()).hexdigest() != file.sha256:
        raise ValueError(f"{name} has edits that are not published; export first, or use --force to lose them.")
    # Only if no edit has landed since the check above, which it would throw away.
    claim = update(File).where(File.id == file.id, File.revision == file.revision)
    if db.execute(claim.values(mastered=on, revision=file.revision + 1).returning(File.id)).first() is None:
        db.rollback()
        raise ValueError(f"{name} was edited while being switched: try again.")
    db.commit()
    return file.path


# ---------- the rules


# What each list cannot do without, and the values a column is held to (its README, and tools/check_meanings.py).
NEEDED = {
    "spelling-words": ("sound", "spelling"),
    "key-concepts": ("group", "level"),
    "american-words": ("british",),
    "other-names": ("picture_ref",),
    "sound-actions": ("family",),
}
LEVELS = ("1", "2", "3")


def _ids(cell: str) -> list[str]:
    return [i for i in re.split(r"[|,;\s]+", cell) if i]


def _problems(db: Session, rows: Mapping[str, Mapping[str, str]], name: str) -> set[str]:
    """What is wrong with a list, by the rules of its README in taxonomies."""
    out: set[str] = set()
    taken: dict[str, str] = {}
    pictures = name == "picture-words"
    drawn: set[str] = set()
    if pictures:
        q = select(Entry).join(File).where((Entry.kind == "picture") | (File.slug == "key-concepts"))
        for e in db.scalars(q.options(selectinload(Entry.fields))):
            drawn |= {e.label, *(f.value for f in e.fields if f.name == "heading")}
    for key, row in rows.items():
        if not row.get("word"):
            out.add(f"{key}: a word is needed.")
        if row.get("status") not in (None, "", *STATUSES):
            out.add(f"{key}: status is one of {', '.join(STATUSES)}.")
        for column in NEEDED.get(name, ()):
            if not row.get(column):
                out.add(f"{key}: {column} is needed.")
        if name == "key-concepts" and row.get("level") and row["level"] not in LEVELS:
            out.add(f"{key}: level is 1, 2 or 3.")
        if not pictures or row.get("status") == "deprecated":
            continue
        aliases = re.split(r"[|,;]", row.get("aliases", ""))  # the README's "|", and what the import reads
        for text in [row.get("word", ""), *(a.strip() for a in aliases)]:
            if text and taken.setdefault(text.lower(), key) != key:
                out.add(f"{text!r} names two words, {taken[text.lower()]} and {key}.")
        if row.get("tier") not in ("0", "1", "2", "3"):
            out.add(f"{key}: tier is 0, 1, 2 or 3.")
        if row.get("picture_ref") not in drawn:
            out.add(f"{key}: there is no picture called {row.get('picture_ref', '')!r}.")
        confused = _ids(row.get("related_confusables", ""))
        if confused and not row.get("differs"):
            out.add(f"{key}: say in `differs` how it is told from the words it is confused with.")
        for other in confused:
            if key not in _ids(rows.get(other, {}).get("related_confusables", "")):
                out.add(f"{key} is confusable with {other}, which does not say so back.")
    return out


# ---------- editing


def _row(e: Entry) -> dict[str, str]:
    return {f.name: f.value for f in e.fields}


def _state(row: Mapping[str, str], data: Mapping[str, Any]) -> dict[str, Any]:
    return {"fields": dict(row), **{k: data[k] for k in SOURCED if k in data}}


def _said(state: Mapping[str, Any]) -> dict[str, Any]:
    """A state with no difference between nothing held and an empty value, which undoing an edit can leave."""
    return {k: v for k, v in state.items() if v or k == "fields"}


def _apply(db: Session, name: str, asked: Edit) -> Edited:
    file = _file(db, name)
    if not file.mastered:
        raise ValueError(f"{name} is still written in the taxonomies repository; switch it first (taxonomy switch).")
    version = wordlists.read(db, name).version
    if asked.version != version:
        raise ValueError(f"{name} has changed since version {asked.version}: read it again (it is {version}).")
    columns = file.columns or []  # _file only finds lists, which have them
    # Claim the next revision before changing anything: of two edits made from one version, the second finds the
    # revision gone and is refused, where it would otherwise overwrite the first. So is one a switch-back beat. Rolled
    # back if nothing changes.
    claim = update(File).where(File.id == file.id, File.revision == file.revision, File.mastered)
    if db.execute(claim.values(revision=file.revision + 1).returning(File.id)).first() is None:
        raise ValueError(f"{name} has changed since version {asked.version}: read it again.")
    entries = {e.key: e for e in file.entries}
    rows = {k: _row(e) for k, e in entries.items()}
    held = {s.key: s for s in db.scalars(select(WordSource).where(WordSource.list_name == name))}
    before_problems = _problems(db, rows, name)
    batch = (db.scalar(select(func.max(WordChange.batch))) or 0) + 1
    now = datetime.datetime.now(datetime.UTC)
    position = max((e.position for e in file.entries), default=-1)
    changed: list[str] = []
    ids = [w.id for w in asked.words]
    if len(set(ids)) < len(ids):
        raise ValueError("A word is in this edit twice.")
    for word in asked.words:
        if unknown := sorted(set(word.fields) - set(columns)):
            raise ValueError(f"{name} has no column {', '.join(unknown)}; it has {', '.join(columns)}.")
        if word.fields.get("id", word.id) != word.id:
            raise ValueError(f"{word.id}: an id never changes.")
        old = entries.get(word.id)
        if old is None and not SLUG.fullmatch(word.id):
            raise ValueError(f"{word.id!r} is not an id: lower case letters and digits, joined by hyphens.")
        if old is None and "status" not in columns:  # an undo could only deprecate it
            raise ValueError(f"{name} has no status column, so no word can be added to it: it could not be undone.")
        source = held.get(word.id)
        data = dict(source.data) if source else {}
        was = None if old is None else _state(rows[word.id], data)
        merged = {**rows.get(word.id, {}), "id": word.id, **word.fields}
        row = {c: merged[c] for c in columns if merged.get(c)}
        data |= {k: v for k in SOURCED if (v := getattr(word, k)) is not None}
        if data.get("phonics") == {}:  # none, as before an edit that gave some
            del data["phonics"]
        after = _state(row, data)
        if after == was:
            continue
        rows[word.id] = row
        new = checkout.entry_from_row({c: row.get(c, "") for c in columns}, columns, file.domain.name, name)
        if old is None:
            position += 1
            new.position = position
            file.entries.append(new)
        else:
            old.label, old.folded, old.status = new.label, new.folded, new.status
            old.fields, old.names, old.links = list(new.fields), list(new.names), list(new.links)
        if source:
            source.data = data
        elif data:
            db.add(WordSource(list_name=name, key=word.id, data=data))
        db.add(
            WordChange(
                batch=batch,
                list_name=name,
                key=word.id,
                who=asked.who,
                why=asked.why,
                at=now,
                before=was,
                after=after,
            )
        )
        changed.append(word.id)
    if broken := sorted(_problems(db, rows, name) - before_problems):
        raise ValueError(" ".join(broken[:10]))
    if not changed:
        db.rollback()
        return Edited(batch=None, words=[], version=version)
    db.flush()
    concepts.sync(db)  # a word can be another name for a picture
    db.commit()
    return Edited(batch=batch, words=changed, version=wordlists.read(db, name).version)


def edit(db: Session, name: str, asked: Edit) -> Edited:
    """All of the edit or none of it."""
    try:
        return _apply(db, name, asked)
    except BaseException:
        db.rollback()
        raise


def undo(db: Session, name: str, batch: int, asked: Undo) -> Edited:
    """Put back what an edit changed, as a new edit. A word it added cannot be taken out, so it is deprecated."""
    q = select(WordChange).where(WordChange.batch == batch, WordChange.list_name == name)
    made = list(db.scalars(q.order_by(WordChange.id)))
    if not made:
        raise KeyError(f"{name} has no edit {batch}.")
    file = _file(db, name)
    columns = file.columns or []
    rows = {e.key: _row(e) for e in file.entries}
    held = {s.key: s.data for s in db.scalars(select(WordSource).where(WordSource.list_name == name))}
    # By what the word says now, not by later edits: an import while the list was back in the repository leaves no
    # record, and a later edit that has itself been undone is no obstacle.
    again = [c.key for c in made if _said(_state(rows.get(c.key, {}), held.get(c.key, {}))) != _said(c.after)]
    if again:
        raise ValueError(
            f"Changed since that edit: {', '.join(sorted(again))}. Undo the later edit first, or edit the word."
        )
    words: list[WordEdit] = []
    for c in made:
        if c.before is None:
            words.append(WordEdit(id=c.key, fields={"status": "deprecated"} if "status" in columns else {}))
            continue
        fields = dict.fromkeys(c.after["fields"], "") | c.before["fields"]
        empty: dict[str, Any] = {"sources": [], "skills": [], "phonics": {}}
        sourced = {k: c.before.get(k, empty[k]) for k in SOURCED if k in c.after or k in c.before}
        words.append(WordEdit(id=c.key, fields=fields, **sourced))
    return edit(db, name, Edit(version=asked.version, who=asked.who, why=asked.why, words=words))


def changes(db: Session, name: str, limit: int = 50) -> list[WordHistory]:
    """Newest first."""
    _file(db, name)
    q = select(WordChange).where(WordChange.list_name == name).order_by(WordChange.id.desc()).limit(limit)
    return [
        WordHistory(batch=c.batch, id=c.key, who=c.who, why=c.why, at=c.at, before=c.before, after=c.after)
        for c in db.scalars(q)
    ]


# ---------- the one-off move from learning-research


def import_provenance(db: Session, folder: str | Path, *, replace: bool = False) -> dict[str, int]:
    """Take in the sources, skills and phonics learning-research holds for each list's words. Only words with none here
    are filled, since this is where they are written afterwards; `replace` overwrites. Returns the count by list."""
    paths = sorted((Path(folder) / PROVENANCE).glob("*-provenance.json"))
    if not paths:
        raise ValueError(f"{folder} is not a checkout of learning-research: it has no {PROVENANCE}/*-provenance.json.")
    counts: dict[str, int] = {}
    for path in paths:
        given = json.loads(path.read_text(encoding="utf-8"))
        name = given["wordlist"]
        file = _file(db, name)
        held = {s.key: s for s in db.scalars(select(WordSource).where(WordSource.list_name == name))}
        n = 0
        for word in given["words"]:
            # Checked here: a wrong shape once stored would stop the whole list being served.
            checked = WordEdit.model_validate({k: word[k] for k in ("id", *SOURCED) if k in word})
            data = checked.model_dump(include=set(SOURCED), exclude_none=True)
            source = held.get(word["id"])
            if source is None:
                db.add(WordSource(list_name=name, key=word["id"], data=data))
            elif replace and source.data != data:
                source.data = data
            else:
                continue
            n += 1
        if n:
            file.revision += 1
        counts[name] = n
    db.commit()
    return counts
