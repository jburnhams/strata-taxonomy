"""Read and write the files of the taxonomies repository: Markdown records and CSV lists, with nothing lost.

A Markdown record is a level-3 heading with its identifier and one bullet per field (the repository's `design/spec.md`,
"Field grammar"):

    ### sub-agent (`sub-agent`)

    - **Definition**: A sub-agent is an agent that another agent starts.

`parse` splits a file into records and the prose around them, and `render` joins them again. Every byte lands in one or
the other, and `parse` checks that by rendering what it read, so a file it would change is refused on the way in rather
than discovered on the way out. Pure functions: no files, no database."""

import csv
import io
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

HEADING = re.compile(r"### (.+?) \(`([\w-]+)`\)")
# The name, then what stands before the value: ": " almost always, but also " (a note):" with the value on the next lines.
BULLET = re.compile(r"- \*\*([^*]+)\*\*((?: \(.*\))?:[ ]?)(.*)")
FENCE = re.compile(r"\s*(```|~~~)")


@dataclass
class Bullet:
    name: str
    value: str
    lead: str = ": "


@dataclass
class Record:
    key: str
    label: str
    fields: list[Bullet] = field(default_factory=list[Bullet])

    def value(self, name: str) -> str | None:
        """The field's text on one line (long values are wrapped in the files), or None when there is no such field."""
        return next((" ".join(b.value.split()) for b in self.fields if b.name == name), None)


def fold(text: str) -> str:
    """A label as searches compare it: lower case, with hyphens and underscores read as spaces."""
    return re.sub(r"[-_\s]+", " ", text.lower()).strip(" `\"'")


def _record(lines: Sequence[str], at: int) -> tuple[Record, int] | None:
    """The record whose heading is `lines[at]` and the line after it; None when it is only a heading."""
    m = HEADING.fullmatch(lines[at])
    if m is None or at + 2 >= len(lines) or lines[at + 1] != "":
        return None
    rec, i = Record(key=m[2], label=m[1]), at + 2
    while i < len(lines):
        b = BULLET.fullmatch(lines[i])
        if b is not None:
            rec.fields.append(Bullet(name=b[1], lead=b[2], value=b[3]))
        elif rec.fields and lines[i].startswith("  "):
            rec.fields[-1].value += "\n" + lines[i]  # wrapped text or a nested list, kept with its indent
        else:
            break
        i += 1
    return (rec, i) if rec.fields else None


def parse(text: str) -> list[Record | str]:
    """The file as records and the prose between them, in order. Headings inside a code fence are prose (templates)."""
    lines = text.split("\n")
    parts: list[Record | str] = []
    prose: list[str] = []
    fenced, i = False, 0
    while i < len(lines):
        if FENCE.match(lines[i]):
            fenced = not fenced
        found = None if fenced else _record(lines, i)
        if found is None:
            prose.append(lines[i])
            i += 1
            continue
        if prose:
            parts.append("\n".join(prose) + "\n")
            prose = []
        rec, i = found
        parts.append(rec)
    if prose and prose != [""]:  # [""] is only the newline that ends the last record
        parts.append("\n".join(prose))
    if render(parts) != text:
        raise ValueError("this file cannot be written back exactly as it is: does it end with a newline?")
    return parts


def render(parts: Iterable[Record | str]) -> str:
    out: list[str] = []
    for p in parts:
        if isinstance(p, str):
            out.append(p)
        else:
            out.append(f"### {p.label} (`{p.key}`)\n\n")
            out.extend(f"- **{b.name}**{b.lead}{b.value}\n" for b in p.fields)
    return "".join(out)


@dataclass
class Table:
    """A list: its columns in order, its line ending, and one mapping of column to text per row."""

    columns: list[str]
    newline: str
    rows: list[dict[str, str]]


def parse_csv(text: str) -> Table:
    newline = "\r\n" if "\r\n" in text else "\n"
    reader = csv.DictReader(io.StringIO(text, newline=""), strict=True)
    table = Table(columns=list(reader.fieldnames or []), newline=newline, rows=list(reader))
    if render_csv(table) != text:
        raise ValueError("this list cannot be written back exactly as it is: are its quoting and line endings regular?")
    return table


def render_csv(table: Table) -> str:
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, table.columns, restval="", extrasaction="ignore", lineterminator=table.newline)
    writer.writeheader()
    writer.writerows(table.rows)
    return out.getvalue()
