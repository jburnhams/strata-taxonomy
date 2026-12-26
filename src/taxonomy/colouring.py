"""Which colours a thing can believably be, so an app knows what it may repaint.

A thing's `usual_colours` (a world fact) say so outright: a coin is gold or silver, and "own" means it keeps whatever
colour it is drawn in (a person's skin). Where nothing is recorded, what nature or a kitchen colours keeps its colour and
anything else, being made, may be any. That is a first pass: a wrong answer is corrected by recording the fact."""

from collections.abc import Sequence

from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.assets.names import clean_name
from strata_python.contracts import ApiModel

from taxonomy import concepts, world
from taxonomy.models import Concept, ConceptWorld, Entry, File
from taxonomy.models import Field as DbField

OWN = "own"
# Catalogue categories whose things come coloured.
KEEPS = frozenset(("animals-nature", "food-drink", "animals", "food", "nature", "plants", "material"))


class ColourEntry(ApiModel):
    """A canonical colour word, its display hex value, spelling aliases, and whether it is a basic colour term."""

    name: str
    hex: str
    aliases: list[str] = Field(default_factory=list[str])
    basic: bool = True


# Canonical colour vocabulary served by GET /api/v1/colours so apps (Etch, Flashtap, Game) share one list.
COLOURS: tuple[ColourEntry, ...] = (
    ColourEntry(name="red", hex="#d32f2f"),
    ColourEntry(name="orange", hex="#f57c00"),
    ColourEntry(name="yellow", hex="#fbc02d"),
    ColourEntry(name="green", hex="#388e3c"),
    ColourEntry(name="blue", hex="#1565c0"),
    ColourEntry(name="purple", hex="#7b1fa2"),
    ColourEntry(name="pink", hex="#f06292"),
    ColourEntry(name="brown", hex="#6d4c41"),
    ColourEntry(name="black", hex="#212121"),
    ColourEntry(name="white", hex="#fafafa"),
    ColourEntry(name="grey", hex="#9e9e9e", aliases=["gray"]),
    ColourEntry(name="silver", hex="#b8bec6", basic=False),
    ColourEntry(name="gold", hex="#f2bc1a", basic=False),
)

_BY_WORD: dict[str, str] = {word: entry.name for entry in COLOURS for word in (entry.name, *entry.aliases)}


def list_colours() -> list[ColourEntry]:
    """The canonical colour vocabulary in display order."""
    return [entry.model_copy(deep=True) for entry in COLOURS]


def colour_map() -> dict[str, str]:
    """Every canonical colour name and alias mapped to its lower-case `#rrggbb` value."""
    return {word: entry.hex for entry in COLOURS for word in (entry.name, *entry.aliases)}


def canonical_colour(word: str) -> str | None:
    """Normalise a colour name or alias (e.g. `gray` -> `grey`, or `own`), or None if unknown."""
    clean = clean_name(word)
    if clean == OWN:
        return OWN
    return _BY_WORD.get(clean)


SEED: dict[str, tuple[str, ...]] = {
    "sun": ("yellow",),
    "moon": ("yellow", "white", "grey"),
    "crescent moon": ("yellow", "white", "grey"),
    "star": ("yellow", "gold", "white"),
    "cloud": ("white", "grey"),
    "coin": ("gold", "silver"),
    "crown": ("gold", "silver"),
    "bell": ("gold", "silver"),
    "trumpet": ("gold", "silver"),
    "key": ("gold", "silver", "grey"),
    "ring": ("gold", "silver"),
    "tree": ("green",),
    "deciduous tree": ("green",),
    "wood": ("brown",),
    "package": ("brown",),
    "basket": ("brown",),
    "fire engine": ("red",),
    "taxi": ("yellow", "black"),
    "police car": (OWN,),
    "ambulance": (OWN,),
    "man": (OWN,),
    "woman": (OWN,),
    "boy": (OWN,),
    "girl": (OWN,),
    "baby": (OWN,),
    "face": (OWN,),
    "thumbs up": (OWN,),
    "tooth": ("white",),
}


class Colouring(ApiModel):
    """`any_colour`: may be repainted freely. Otherwise only to one of `usual`, which empty means not at all."""

    concept_id: int
    any_colour: bool
    usual: list[str]


class SeedReport(ApiModel):
    added: int
    skipped: list[str]


def _catalogued(db: Session) -> dict[str, str]:
    """The catalogue's category of each of its rows. An import does not copy it onto the concept (`concepts.sync`), so
    it is read from the row, or most of nature would count as made."""
    q = (
        select(Entry.key, DbField.value)
        .join(DbField, DbField.entry_id == Entry.id)
        .join(File, File.id == Entry.file_id)
        .where(File.path == concepts.CATALOGUE, DbField.name == "flashtap_category")
    )
    return {key: value.strip() for key, value in db.execute(q).tuples()}


def _of(concept: Concept, recorded: Sequence[str], category: str) -> Colouring:
    if recorded:
        return Colouring(concept_id=concept.id, any_colour=False, usual=[c for c in recorded if c != OWN])
    return Colouring(concept_id=concept.id, any_colour=category not in KEEPS, usual=[])


def colouring(db: Session, concept_ids: Sequence[int]) -> list[Colouring]:
    """One answer for each id, in order (a merged id answers for the concept it became)."""
    out: list[Colouring] = []
    catalogued = _catalogued(db)
    for wanted in concept_ids:
        concept = concepts.get(db, wanted)
        recorded = db.scalar(
            select(ConceptWorld.usual_colours).where(ConceptWorld.concept_id == concept.id, ConceptWorld.variant == "")
        )
        category = concept.category or catalogued.get(concept.catalogue or "", "")
        out.append(_of(concept, recorded or [], category).model_copy(update={"concept_id": wanted}))
    return out


def seed(db: Session) -> SeedReport:
    """Record the colours in `SEED` on the things there are, keeping every other fact and any colours already there."""
    added = 0
    skipped: list[str] = []
    for name, colours in SEED.items():
        found = concepts.named(db, name, strict=False)
        if not found:
            skipped.append(name)
            continue
        facts = next((f for f in world.list_for(db, found[0].id) if f.variant == ""), None)
        if facts is not None and facts.usual_colours:
            skipped.append(name)
            continue
        kept = facts.model_dump(exclude={"variant", "parts"}) if facts else {"source": "seeded colours"}
        world.put(db, found[0].id, world.WorldFactsIn.model_validate({**kept, "usual_colours": list(colours)}))
        added += 1
    db.commit()
    return SeedReport(added=added, skipped=skipped)
