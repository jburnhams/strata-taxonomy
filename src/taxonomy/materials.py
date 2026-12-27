"""Materials, and which ones are plausible for a thing.

A material is a concept like any other (so it has names and aliases), with a `material_family` in its world facts. What
a thing is plausibly made of is already there: its `typical_materials`, and each of its parts'. A name listed there
means that material, or, when it is a family's ("wood"), every material of the family. What a material looks like
(textures) is an asset, and is Etch's."""

from collections.abc import Iterable

from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.assets.names import clean_name
from strata_python.contracts import ApiModel

from taxonomy import concepts, world
from taxonomy.models import Concept, ConceptName, ConceptWorld

# name, family, density (kg/m3): rounded handbook values, so seeded as estimates. Friction and bounce depend on the
# pair of surfaces, so none are guessed.
SEED: tuple[tuple[str, str, float], ...] = (
    ("oak", "wood", 700),
    ("pine", "wood", 500),
    ("walnut", "wood", 650),
    ("birch", "wood", 650),
    ("plywood", "wood", 600),
    ("steel", "metal", 7850),
    ("iron", "metal", 7870),
    ("aluminium", "metal", 2700),
    ("brass", "metal", 8500),
    ("copper", "metal", 8960),
    ("gold metal", "metal", 19300),
    ("silver metal", "metal", 10490),
    ("cotton", "fabric", 1540),
    ("wool", "fabric", 1300),
    ("leather", "leather", 860),
    ("plastic", "plastic", 950),
    ("rubber", "rubber", 1100),
    ("glass", "glass", 2500),
    ("marble", "stone", 2700),
    ("granite", "stone", 2700),
    ("brick", "stone", 1900),
    ("porcelain", "ceramic", 2400),
    ("cardboard", "paper", 700),
    ("slate", "stone", 2700),
    ("limestone", "stone", 2500),
    ("sandstone", "stone", 2300),
    ("concrete", "stone", 2400),
    ("cobblestone", "stone", 2600),
    ("terracotta", "ceramic", 2000),
    ("plaster", "plaster", 1800),
    ("thatch", "plant", 250),
    ("zinc", "metal", 7140),
    ("cedar", "wood", 450),
    ("timber", "wood", 650),
    ("asphalt", "stone", 2300),
    ("gravel", "stone", 1600),
    ("flagstone", "stone", 2500),
    ("cast iron", "metal", 7200),
    ("bronze", "metal", 8800),
    ("enamel", "ceramic", 2600),
    ("bark", "plant", 550),
    ("soil", "earth", 1400),
)


class Material(ApiModel):
    concept_id: int
    name: str
    family: str
    density_kg_m3: float | None = None
    friction: float | None = None
    restitution: float | None = None
    basis: str = "typical"
    source: str = ""


class Plausible(ApiModel):
    """What a thing can believably be made of: its main material, and each named part's."""

    main: list[Material] = Field(default_factory=list[Material])
    parts: dict[str, list[Material]] = Field(default_factory=dict[str, list[Material]])


class SeedReport(ApiModel):
    created: int
    added: int
    skipped: list[str]


def listed(db: Session, family: str = "") -> list[Material]:
    query = (
        select(ConceptWorld, Concept)
        .join(Concept, ConceptWorld.concept_id == Concept.id)
        .where(ConceptWorld.material_family.is_not(None), ConceptWorld.variant == "", Concept.merged_into.is_(None))
        .order_by(ConceptWorld.material_family, Concept.name)
    )
    if family:
        query = query.where(ConceptWorld.material_family == clean_name(family))
    return [
        Material(
            concept_id=c.id,
            name=c.name,
            family=w.material_family or "",
            density_kg_m3=w.density_kg_m3,
            friction=w.friction,
            restitution=w.restitution,
            basis=w.basis,
            source=w.source,
        )
        for w, c in db.execute(query)
    ]


def _matching(db: Session, words: Iterable[str], materials: list[Material]) -> list[Material]:
    wanted = {clean_name(w) for w in words}
    if not wanted:
        return []
    # A material's other names count too ("aluminum"), as does the plain name of a collision-renamed "<name> material".
    by_alias = set(db.scalars(select(ConceptName.concept_id).where(ConceptName.text.in_(wanted))))
    return [
        m
        for m in materials
        if m.name in wanted
        or m.name.removesuffix(" material") in wanted
        or m.family in wanted
        or m.concept_id in by_alias
    ]


def plausible(db: Session, concept_id: int) -> Plausible:
    c = concepts.get(db, concept_id)
    materials = listed(db)
    facts = world.list_for(db, c.id)
    default = next((f for f in facts if f.variant == ""), None)
    if default is None:
        return Plausible()
    out = Plausible(main=_matching(db, default.typical_materials, materials))
    for part in default.parts:
        of_part = next((f for f in world.list_for(db, part.concept_id) if f.variant == ""), None)
        if of_part is None:
            continue
        found = _matching(db, of_part.typical_materials, materials)
        if found:
            out.parts[part.role or part.name] = found
    return out


def seed(db: Session) -> SeedReport:
    """Add the materials in `SEED` that are not there yet; nothing already recorded is changed."""
    concepts.lock(db)
    have = {m.name for m in listed(db)}
    created = added = 0
    skipped: list[str] = []
    for name, family, density in SEED:
        found = concepts.named(db, name, strict=False)
        concept = found[0] if found else None
        if concept is not None and concept.category != "material":
            # "glass" is already a thing: its material is a concept of its own.
            if concept.name in have or f"{name} material" in have:
                skipped.append(name)
                continue
            name = f"{name} material"
            again = concepts.named(db, name, strict=False)
            concept = again[0] if again else None
        if name in have or (concept is not None and concept.name in have):
            skipped.append(name)
            continue
        if concept is None:
            concept = Concept(name=name, category="material")
            db.add(concept)
            db.flush()
            created += 1
        elif any(f.variant == "" for f in world.list_for(db, concept.id)):
            skipped.append(name)
            continue
        world.put(
            db,
            concept.id,
            world.WorldFactsIn(
                material_family=family, density_kg_m3=density, basis="estimate", source="rounded handbook values"
            ),
        )
        added += 1
    db.commit()
    return SeedReport(created=created, added=added, skipped=skipped)
