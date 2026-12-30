"""Import from, and export to, a checkout of the taxonomies repository.

The repository's files are what every reader uses (agents without access to this app, the validators and the public
site), so an export must give them back exactly: an entry nobody changed is written byte for byte as it was read. Only
files marked as exported are written, which is what lets the database hold more than the repository publishes.

What is read: each domain's `glossary.md` and `facets.md`, and its lists (`concepts.csv`, `wordlists/*.csv`); and
`data/meanings/`, which says what each word, picture and place means, as a domain of its own called `meanings`. A domain's
scope, changelog, requests and rounds stay in the repository only: they are the record of how a vocabulary was agreed,
not the vocabulary."""

import datetime
import hashlib
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.contracts import ApiModel
from strata_python.files import write_bytes_atomic

from taxonomy import concepts, grammar, world
from taxonomy.grammar import Record, fold
from taxonomy.models import Domain, Entry, Field, File, Link, Meaning, Name, Prose, Use

# A domain's old name, still used in some links (taxonomies tools/term.py, RENAMED).
RENAMED = {"prompts": "agents"}
# Fields whose backticked identifiers point at other entries, and which file of the domain they point into.
LINK_FIELDS = {
    "Broader": "glossary",
    "Related": "glossary",
    "Replaced by": "glossary",
    "Values": "glossary",
    "Facet": "facets",
}
# The same for a list's columns: entries of the same list.
LINK_COLUMNS = {"same_as_ids": "Same as", "variant_of": "Variant of", "related_confusables": "Confusable with"}

MEANINGS = "meanings"
# The files of data/meanings that have tables of their own: each column and the attribute it is kept in.
MEANING_COLUMNS = {
    "id": "key",
    **{c: c for c in ("part_of_speech", "words", "definition", "topic", "kind_of", "wikidata")},
}
USE_COLUMNS = {
    "list": "source",
    "id": "key",
    **{c: c for c in ("label", "relation", "meaning", "use", "settled_by")},
}

RANKED_WORDS = "design/priority-words.csv"

ADDRESS = re.compile(r"`(?:([\w-]+):)?([\w-]+)`")


class ImportedFile(ApiModel):
    path: str
    entries: int
    added: int
    changed: int
    removed: int


State = Literal["same", "differs", "edited"]


class ExportedFile(ApiModel):
    """`same`: the checkout already holds this. `differs`: the database is newer, or the file is not there (an export
    writes it). `edited`: the file has been changed in the checkout since it was last imported or exported."""

    path: str
    state: State


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf8")).hexdigest()


def _read(path: Path) -> str:
    return path.read_bytes().decode("utf8")  # bytes, so no line ending is translated on the way


def _root(folder: str | Path) -> Path:
    root = Path(folder)
    if not (root / "domains").is_dir():
        raise ValueError(f"{root} is not a checkout of the taxonomies repository: it has no domains folder.")
    return root


def _sources(folder: Path) -> list[Path]:
    if folder.parent.name == "data":
        return [p for n in ("meanings.csv", "links.csv") if (p := folder / n).is_file()]
    named = [folder / n for n in ("glossary.md", "facets.md", "concepts.csv")]
    return [p for p in named if p.is_file()] + sorted((folder / "wordlists").glob("*.csv"))


def _purpose(folder: Path) -> str:
    scope = folder / "scope.md"
    if not scope.is_file():
        return ""
    # The scope's fields stand under no record heading, so they are read as one.
    m = re.search(r"^- \*\*Purpose\*\*: (.+(?:\n  .+)*)", _read(scope), re.M)
    return " ".join(m[1].split()) if m else ""


# ---------- reading an entry out of a file


def _split(value: str | None, separators: str) -> list[str]:
    return [s for part in re.split(separators, value or "") if (s := part.strip())]


def _names(kind: str, texts: Sequence[str]) -> list[Name]:
    return [Name(kind=kind, text=t, folded=fold(t)) for t in dict.fromkeys(texts)]


def _from_record(rec: Record, domain: str, kind: str) -> Entry:
    links = [
        Link(kind=f, domain=d or domain, slug=slug, key=key)
        for f, slug in LINK_FIELDS.items()
        for d, key in _addresses(rec.value(f))
    ]
    # `Matches` compares entries across domains in a sentence, so only a full address in it is a link.
    links += [
        Link(kind="Matches", domain=d, slug="glossary", key=key) for d, key in _addresses(rec.value("Matches")) if d
    ]
    return Entry(
        kind=kind,
        key=rec.key,
        label=rec.label,
        folded=fold(rec.label),
        position=0,
        status=(rec.value("Status") or "").split(" ")[0] or None,
        fields=[Field(position=i, name=b.name, value=b.value, lead=b.lead) for i, b in enumerate(rec.fields)],
        names=_names("alias", _split(rec.value("Aliases"), ",")) + _names("hidden", _split(rec.value("Hidden"), ",")),
        links=links,
    )


def entry_from_row(row: dict[str, str], columns: Sequence[str], domain: str, slug: str) -> Entry:
    picture = slug == "concepts"
    label = row["name" if picture else "word"]
    # A picture's aliases are the search keywords its emoji came with, one word each; a word's are other words for it.
    names = _names("keyword", _split(row.get("aliases"), r"\s+")) if picture else []
    names = names if picture else _names("alias", _split(row.get("aliases"), "[|,;]"))
    if row.get("heading") not in (None, "", label):
        names += _names("alias", [row["heading"]])
    return Entry(
        kind="picture" if picture else "word",
        key=row["id"],
        label=label,
        folded=fold(label),
        position=0,
        status=row.get("status") or None,
        fields=[Field(position=i, name=c, value=row[c]) for i, c in enumerate(columns) if row[c] != ""],
        names=names + _names("plural", _split(row.get("plural"), "[,;]")),
        links=[
            Link(kind=kind, domain=domain, slug=slug, key=key)
            for column, kind in LINK_COLUMNS.items()
            for key in dict.fromkeys(_split(row.get(column), r"[|\s,;]+"))
        ],
    )


def _addresses(value: str | None) -> list[tuple[str, str]]:
    """The backticked `domain:key` and `key` (no domain) in a field, each once, with a renamed domain's new name."""
    found = [(m[1] or "", m[2]) for m in ADDRESS.finditer(value or "")]
    return list(dict.fromkeys((RENAMED.get(d, d), key) for d, key in found))


# ---------- import


def _content(e: Entry) -> tuple[object, ...]:
    """All an entry says, to tell whether an import changed it."""
    return (
        e.kind,
        e.label,
        [(f.name, f.lead, f.value) for f in e.fields],
        [(n.kind, n.text) for n in e.names],
        [(x.kind, x.domain, x.slug, x.key) for x in e.links],
    )


def _update(file: File, entries: list[Entry]) -> ImportedFile:
    """Put `entries` in place of the file's, keeping the row of each one that was there: whatever comes to point at an
    entry's row later must survive an import."""
    old = {e.key: e for e in file.entries}
    kept: list[Entry] = []
    added = changed = 0
    for new in entries:
        e = old.pop(new.key, None)
        if e is None:
            added += 1
            kept.append(new)
            continue
        if _content(e) != _content(new):
            changed += 1
            e.kind, e.label, e.folded, e.status = new.kind, new.label, new.folded, new.status
            # Copies: moving the new entry's own rows would leave it half owned by the session.
            e.fields = [Field(position=f.position, name=f.name, value=f.value, lead=f.lead) for f in new.fields]
            e.names = [Name(kind=n.kind, text=n.text, folded=n.folded) for n in new.names]
            e.links = [Link(kind=x.kind, domain=x.domain, slug=x.slug, key=x.key) for x in new.links]
        e.position = new.position
        kept.append(e)
    file.entries = kept
    return ImportedFile(path=file.path, entries=len(kept), added=added, changed=changed, removed=len(old))


def _import_rows(db: Session, file: File, text: str) -> ImportedFile:
    """A file of data/meanings. Nothing points at its rows by row, so a changed file's are simply replaced."""
    before = {_row(r) for r in _data_rows(file)}
    report = ImportedFile(path=file.path, entries=len(before), added=0, changed=0, removed=0)
    if file.sha256 == _sha(text):
        return report
    table = grammar.parse_csv(text)
    columns = _data_columns(file.path)
    if table.columns != list(columns):
        raise ValueError(f"its columns are {', '.join(table.columns)}; expected {', '.join(columns)}")
    rows = [{columns[c]: v for c, v in r.items()} for r in table.rows]
    keys = [r["key"] for r in rows]
    if columns is MEANING_COLUMNS and len(set(keys)) < len(keys):
        raise ValueError("a meaning is listed twice")
    file.columns, file.newline, file.meanings, file.uses = table.columns, table.newline, [], []
    db.flush()  # the old rows go before the new ones come, since a meaning's id is unique
    if columns is MEANING_COLUMNS:
        file.meanings = [Meaning(position=i, **r) for i, r in enumerate(rows)]
    else:
        file.uses = [Use(position=i, **r) for i, r in enumerate(rows)]
    file.sha256, file.changed = _sha(text), datetime.datetime.now(datetime.UTC)
    db.flush()
    after = {_row(r) for r in _data_rows(file)}
    # A changed row counts as one gone and one added: a word's rows have no id that would pair them.
    return ImportedFile(
        path=file.path, entries=len(rows), added=len(after - before), changed=0, removed=len(before - after)
    )


def _data_columns(path: str) -> dict[str, str]:
    return MEANING_COLUMNS if path.endswith("/meanings.csv") else USE_COLUMNS


def _data_rows(file: File) -> Sequence[Meaning | Use]:
    return file.meanings if _data_columns(file.path) is MEANING_COLUMNS else file.uses


def _row(r: Meaning | Use) -> tuple[str, ...]:
    return tuple(getattr(r, a) for a in (MEANING_COLUMNS if isinstance(r, Meaning) else USE_COLUMNS).values())


def _import_file(db: Session, domain: Domain, path: Path, rel: str) -> ImportedFile:
    slug = path.stem
    file = next((f for f in domain.files if f.path == rel), None)
    if file is None:
        file = File(path=rel, slug=slug, sha256="", changed=datetime.datetime.now(datetime.UTC))
        domain.files.append(file)
    if file.mastered:  # written here since it was switched: the checkout's copy is only the published one
        return ImportedFile(path=rel, entries=len(file.entries), added=0, changed=0, removed=0)
    text = _read(path)
    if domain.name == MEANINGS:
        return _import_rows(db, file, text)
    prose: list[Prose] = []
    entries: list[Entry] = []
    if path.suffix == ".csv":
        table = grammar.parse_csv(text)
        file.columns, file.newline = table.columns, table.newline
        entries = [entry_from_row(r, table.columns, domain.name, slug) for r in table.rows]
        for i, e in enumerate(entries):
            e.position = i
    else:
        for i, part in enumerate(grammar.parse(text)):
            if isinstance(part, str):
                prose.append(Prose(position=i, text=part))
            else:
                e = _from_record(part, domain.name, "facet" if slug == "facets" else "term")
                e.position = i
                entries.append(e)
    keys = [e.key for e in entries]
    twice = sorted({k for k in keys if keys.count(k) > 1}) if len(set(keys)) < len(keys) else []
    if twice:
        raise ValueError(f"these identifiers are used more than once: {', '.join(twice)}")
    report = _update(file, entries)
    # A list given back after edits can return to the published text, whose hash it already has: its version must move.
    if file.revision and (report.added or report.changed or report.removed):
        file.revision += 1
    file.prose = prose
    if file.sha256 != _sha(text):
        file.sha256, file.changed = _sha(text), datetime.datetime.now(datetime.UTC)
    db.flush()
    return report


def _size(file: File) -> int:
    return len(file.entries) + len(file.meanings) + len(file.uses)


def import_checkout(db: Session, folder: str | Path, domains: Sequence[str] = ()) -> list[ImportedFile]:
    """Read the chosen domains (all of them by default) into the database, replacing what it holds of them. All or
    nothing: one file that cannot be read exactly leaves the database as it was."""
    root = _root(folder)
    there = sorted(p.parent.name for p in (root / "domains").glob("*/glossary.md"))
    if (root / "data" / MEANINGS).is_dir():
        there.append(MEANINGS)
    for name in domains:
        if name not in there:
            raise ValueError(f"There is no domain {name} in {root}. It has: {', '.join(there)}.")
    reports: list[ImportedFile] = []
    try:
        before_kind_of = concepts.kind_of_snapshot(db)
        for name in domains or there:
            home = root / ("data" if name == MEANINGS else "domains") / name
            domain = db.scalar(select(Domain).where(Domain.name == name))
            if domain is None:
                domain = Domain(name=name)
                db.add(domain)
            domain.purpose = _purpose(home)
            sources = {path.relative_to(root).as_posix(): path for path in _sources(home)}
            for file in list(domain.files):
                # Gone from the repository, so gone here too, or the next export would bring it back. A file that has
                # never been in the repository (kept here only, or not exported yet) is not judged by its absence.
                if file.path not in sources and file.exported and file.sha256 and not file.mastered:
                    reports.append(ImportedFile(path=file.path, entries=0, added=0, changed=0, removed=_size(file)))
                    domain.files.remove(file)
            for rel, path in sources.items():
                try:
                    reports.append(_import_file(db, domain, path, rel))
                except ValueError as e:
                    raise ValueError(f"{rel}: {e}") from e
        concepts.sync(db)
        if concepts.kind_of_snapshot(db) != before_kind_of:
            concepts.moved(db)
        if not domains and (root / "data" / "world" / "physical.csv").is_file():
            world.import_world(db, root, create_missing=True, commit=False)
        db.commit()
    except BaseException:
        db.rollback()
        raise
    return reports


# ---------- export


def render(file: File) -> str:
    """The file's text, from the database alone."""
    if file.columns is not None and file.domain.name == MEANINGS:
        rows = [dict(zip(file.columns, _row(r), strict=True)) for r in _data_rows(file)]
        return grammar.render_csv(grammar.Table(columns=file.columns, newline=file.newline, rows=rows))
    if file.columns is not None:
        rows = [{f.name: f.value for f in e.fields} for e in file.entries]
        return grammar.render_csv(grammar.Table(columns=file.columns, newline=file.newline, rows=rows))
    parts: list[tuple[int, Record | str]] = [(p.position, p.text) for p in file.prose]
    for e in file.entries:
        fields = [grammar.Bullet(name=f.name, value=f.value, lead=f.lead) for f in e.fields]
        parts.append((e.position, Record(key=e.key, label=e.label, fields=fields)))
    return grammar.render(p for _, p in sorted(parts, key=lambda x: x[0]))


def export_checkout(
    db: Session, folder: str | Path, domains: Sequence[str] = (), *, check: bool = False, force: bool = False
) -> list[ExportedFile]:
    """Write the exported files of the chosen domains (all by default) into the checkout. With `check`, only say what
    would change. A file edited in the checkout since it was last read is never overwritten without `force`: until the
    files stop being edited by hand, that edit is the newer version, and the answer is to import it. Then nothing at
    all is written, so a checkout is never left half exported."""
    root = _root(folder)
    held = set(db.scalars(select(Domain.name)))
    for name in domains:
        if name not in held:
            raise ValueError(f"There is no domain {name} in the database. It has: {', '.join(sorted(held)) or 'none'}.")
    q = select(File).join(Domain).where(File.exported).order_by(File.path)
    files = list(db.scalars(q.where(Domain.name.in_(domains)) if domains else q))
    if not files:
        raise ValueError("There is nothing to export: no chosen domain has a file marked as exported.")
    reports: list[ExportedFile] = []
    todo: list[tuple[File, str]] = []
    for file in files:
        text, target = render(file), root / file.path
        now = _sha(_read(target)) if target.is_file() else None
        state: State = "same" if now == _sha(text) else "differs" if now in (None, file.sha256) else "edited"
        reports.append(ExportedFile(path=file.path, state=state))
        if state != "same":
            todo.append((file, text))
    edited = [r.path for r in reports if r.state == "edited"]
    if check:
        return reports
    if edited and not force:
        raise ValueError(
            f"Changed in the checkout since the last import: {', '.join(edited)}. "
            "Nothing was written. Import them first, or use --force to replace them with the database's version "
            "(a list switched to be written here is never imported, so only --force will do for it)."
        )
    for file, text in todo:
        target = root / file.path
        target.parent.mkdir(parents=True, exist_ok=True)
        write_bytes_atomic(target, text.encode("utf8"))
        file.sha256, file.changed = _sha(text), datetime.datetime.now(datetime.UTC)
    db.commit()
    return reports


def import_ranked_words(db: Session, folder: str | Path) -> ImportedFile:
    """Read learning-research's ranked words (`design/priority-words.csv`) as a list of the `learning` domain. That
    repository is private and owns them, so they are kept here only and never exported. A word is its own id there."""
    path = Path(folder) / RANKED_WORDS
    if not path.is_file():
        raise ValueError(f"{folder} is not a checkout of learning-research: it has no {RANKED_WORDS}.")
    domain = db.scalar(select(Domain).where(Domain.name == "learning"))
    if domain is None:
        raise ValueError("Import the taxonomies repository first: there is no learning domain to put the words in.")
    text, rel = _read(path), f"learning-research/{RANKED_WORDS}"
    table = grammar.parse_csv(text)
    if missing := {"word", "lemma", "rank"} - set(table.columns):
        raise ValueError(f"{path} lacks the column(s) {', '.join(sorted(missing))}.")
    file = next((f for f in domain.files if f.path == rel), None)
    if file is None:
        file = File(path=rel, slug=path.stem, sha256="", changed=datetime.datetime.now(datetime.UTC), exported=False)
        domain.files.append(file)
    if file.mastered:
        raise ValueError(f"{file.slug} is written here now, so it is not read from a checkout.")
    file.columns, file.newline = table.columns, table.newline
    entries: list[Entry] = []
    for i, r in enumerate(table.rows):
        e = entry_from_row({"id": r["word"], **r}, table.columns, domain.name, file.slug)
        e.position = i
        entries.append(e)
    if len({e.key for e in entries}) < len(entries):
        raise ValueError(f"{path} lists a word twice.")
    report = _update(file, entries)
    if file.sha256 != _sha(text):
        file.sha256, file.changed = _sha(text), datetime.datetime.now(datetime.UTC)
    concepts.sync(db)  # a ranked word can be another word for a picture
    db.commit()
    return report


def set_exported(db: Session, name: str, on: bool) -> list[str]:
    """Mark a domain's files, or one file by its path, as part of the export or not; returns the paths."""
    files = list(db.scalars(select(File).join(Domain).where((Domain.name == name) | (File.path == name))))
    if not files:
        raise KeyError(f"There is no domain or file {name}.")
    for f in files:
        f.exported = on
    db.commit()
    return sorted(f.path for f in files)
