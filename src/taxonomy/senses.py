"""Which meaning an entry has: read by the lists apps take (wordlists.py) and by pronunciation."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from taxonomy.models import Entry, Use

LISTED = ("picture", "word")  # the kinds of entry that make a file a list, and have meanings

Uses = dict[tuple[str, str], list[Use]]


def uses_of(db: Session) -> Uses:
    """The settled meanings of every word and picture, by (kind, id)."""
    uses: Uses = {}
    for u in db.scalars(select(Use).where(Use.source.in_(LISTED), Use.meaning != "").order_by(Use.position)):
        uses.setdefault((u.source, u.key), []).append(u)
    return uses


def use_keys(e: Entry) -> list[str]:
    """The ids an entry's meanings may be filed under, best first. A picture's variant has its concept's meaning, and an
    inflected word ("running") its base word's where it has none of its own."""
    row = {f.name: f.value for f in e.fields}
    fallback = row.get("variant_of") if e.kind == "picture" else row.get("lemma")
    return [e.key if e.kind == "picture" else e.label, *([fallback] if fallback else [])]


def mine(e: Entry, uses: Uses) -> list[Use]:
    return next((found for k in use_keys(e) if (found := uses.get((e.kind, k)))), list[Use]())


def main_meaning(e: Entry, uses: Uses) -> str:
    """The entry's main meaning, or "" where none is settled (a term has none)."""
    return next((u.meaning for u in mine(e, uses) if u.use == "main"), "") if e.kind in LISTED else ""
