"""Which colours a thing can believably be, so an app knows what it may repaint.

A thing's `usual_colours` (a world fact) say so outright: a coin is gold or silver, and "own" means it keeps whatever
colour it is drawn in (a person's skin). Where nothing is recorded, what nature or a kitchen colours keeps its colour and
anything else, being made, may be any. That is a first pass: a wrong answer is corrected by recording the fact."""

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.contracts import ApiModel

from taxonomy import concepts, world
from taxonomy.models import Concept, ConceptWorld

OWN = "own"
# Catalogue categories whose things come coloured.
KEEPS = frozenset(("animals-nature", "food-drink", "animals", "food", "nature", "plants", "material"))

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


def _of(concept: Concept, recorded: Sequence[str]) -> Colouring:
    if recorded:
        return Colouring(concept_id=concept.id, any_colour=False, usual=[c for c in recorded if c != OWN])
    return Colouring(concept_id=concept.id, any_colour=concept.category not in KEEPS, usual=[])


def colouring(db: Session, concept_ids: Sequence[int]) -> list[Colouring]:
    """One answer for each id, in order (a merged id answers for the concept it became)."""
    out: list[Colouring] = []
    for wanted in concept_ids:
        concept = concepts.get(db, wanted)
        recorded = db.scalar(
            select(ConceptWorld.usual_colours).where(ConceptWorld.concept_id == concept.id, ConceptWorld.variant == "")
        )
        out.append(_of(concept, recorded or []).model_copy(update={"concept_id": wanted}))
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
