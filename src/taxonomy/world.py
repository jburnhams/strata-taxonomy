"""Concept-level physical and behavioural world facts: typical dimensions, mass, shape and surface hints, typical
materials, affordances, structural parts and canonical sound actions.

Kept strictly at the *concept* level (true of the kind of thing, with `basis` and `source` keeping typical defaults
apart from measurements and `None` preserving unknowns). Asset-specific facts (what a drawing visually shows, a GLB's
actual joints) stay in strata-etch; live scene-instance state stays in runtime apps such as strata-game and Flashtap."""

import math
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Literal, TypedDict, cast

from pydantic import Field
from sqlalchemy import delete as sql_delete
from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.assets.names import clean_name, parse_tags
from strata_python.contracts import ApiModel
from strata_python.files import write_bytes_atomic

from taxonomy import grammar
from taxonomy.models import Concept, ConceptName, ConceptPart, ConceptWorld

Measure = Literal["h", "l", "d"]
ShapeHint = Literal["sphere", "box", "hull", "compound"]
Affordance = Literal[
    "container",
    "support_surface",
    "openable",
    "rollable",
    "rideable",
    "edible",
    "living",
    "wearable",
    "holdable",
    "tool",
    "immovable",
]
WearSlot = Literal["head", "eyes", "neck", "body", "hands", "feet"]
Joint = Literal["fixed", "slide", "hinge", "spin", "detachable"]
WorldState = Literal[
    "whole",
    "broken",
    "open",
    "closed",
    "locked",
    "unlocked",
    "lit",
    "unlit",
    "full",
    "empty",
    "wet",
    "dry",
    "on",
    "off",
]
SoundEvent = Literal["vocal", "impact", "move", "use", "ambient"]
Basis = Literal["measured", "typical", "estimate"]

MEASURES: tuple[str, ...] = ("h", "l", "d")
SHAPES: tuple[str, ...] = ("sphere", "box", "hull", "compound")
AFFORDANCES: tuple[str, ...] = (
    "container",
    "support_surface",
    "openable",
    "rollable",
    "rideable",
    "edible",
    "living",
    "wearable",
    "holdable",
    "tool",
    "immovable",
)
WEAR_SLOTS: tuple[str, ...] = ("head", "eyes", "neck", "body", "hands", "feet")
JOINTS: tuple[str, ...] = ("fixed", "slide", "hinge", "spin", "detachable")
WORLD_STATES: tuple[str, ...] = (
    "whole",
    "broken",
    "open",
    "closed",
    "locked",
    "unlocked",
    "lit",
    "unlit",
    "full",
    "empty",
    "wet",
    "dry",
    "on",
    "off",
)
SOUND_EVENTS: tuple[str, ...] = ("vocal", "impact", "move", "use", "ambient")
BASES: tuple[str, ...] = ("measured", "typical", "estimate")
GAP_FIELDS: tuple[str, ...] = (
    "size_m",
    "mass_kg",
    "measure",
    "typical_materials",
    "affordances",
    "usual_colours",
    "sound_actions",
    "meaning",
    "parts",
    "states",
    "actions",
    "wear_slot",
)
NON_PHYSICAL_GROUPS: frozenset[str] = frozenset({"actions", "describing", "weather"})

MAX_VARIANT = 60
MAX_ROLE = 40
MAX_SOURCE = 200
MAX_ITEM = 60
MAX_FAMILY = 40
MAX_COLOUR = 40


class PartOut(ApiModel):
    """One typical structural part of a concept."""

    concept_id: int
    name: str
    role: str = ""
    count: int | None = None
    joint: Joint | None = None


class PartIn(ApiModel):
    """A part relationship to attach to a concept's default world record."""

    part_id: int
    role: str = Field("", max_length=MAX_ROLE)
    count: int | None = None
    joint: str | None = None


class WorldFactsOut(ApiModel):
    """World facts for one concept (and optional variant)."""

    variant: str = ""
    measure: Measure | None = None
    size_m: float | None = None
    mass_kg: float | None = None
    shape_hint: ShapeHint | None = None
    restitution: float | None = None
    friction: float | None = None
    # Set on a concept that is itself a material ("oak": family "wood"); `typical_materials` names what a thing is made of.
    material_family: str | None = None
    density_kg_m3: float | None = None
    typical_materials: list[str] = Field(default_factory=list[str])
    # What colours it comes in; empty is not recorded (`colouring.py`).
    usual_colours: list[str] = Field(default_factory=list[str])
    affordances: list[Affordance] = Field(default_factory=list[Affordance])
    wear_slot: WearSlot | None = None
    actions: list[str] = Field(default_factory=list[str])
    states: list[WorldState] = Field(default_factory=list[WorldState])
    sound_actions: dict[str, str] = Field(default_factory=dict[str, str])
    parts: list[PartOut] = Field(default_factory=list[PartOut])
    basis: Basis = "typical"
    source: str = ""


class WorldFactsIn(ApiModel):
    """Full replacement of one `(concept_id, variant)` world record. Leave `parts` as None to preserve existing parts."""

    measure: str | None = None
    size_m: float | None = None
    mass_kg: float | None = None
    shape_hint: str | None = None
    restitution: float | None = None
    friction: float | None = None
    # Set on a concept that is itself a material ("oak": family "wood"); `typical_materials` names what a thing is made of.
    material_family: str | None = None
    density_kg_m3: float | None = None
    typical_materials: list[str] = Field(default_factory=list[str])
    # What colours it comes in; empty is not recorded (`colouring.py`).
    usual_colours: list[str] = Field(default_factory=list[str])
    affordances: list[str] = Field(default_factory=list[str])
    wear_slot: str | None = None
    actions: list[str] = Field(default_factory=list[str])
    states: list[str] = Field(default_factory=list[str])
    sound_actions: dict[str, str] = Field(default_factory=dict[str, str])
    parts: list[PartIn] | None = None
    basis: str = "typical"
    source: str = ""


class SeedSizesReport(ApiModel):
    """Summary of seeding concept world dimensions and masses from a `sizes.txt` file."""

    matched: int
    created: int
    updated: int
    skipped: list[str]


class SeedBasicsReport(ApiModel):
    """Summary of non-destructively seeding curated affordances, wear slots, actions, sounds and parts."""

    matched: int
    updated: int
    parts_added: int
    skipped: list[str]


class ImportWorldReport(ApiModel):
    """Summary of importing `data/world/physical.csv` and `data/world/parts.csv` from a taxonomies checkout."""

    physical: int
    parts: int
    created: int
    updated: int
    skipped: list[str]


class WorldGap(ApiModel):
    """One concept or word-list item missing requested world-model fields."""

    concept_id: int
    name: str
    missing: list[str]


class WorldGapsReport(ApiModel):
    """Completeness report returned by `GET /api/v1/world/gaps` and `taxonomy world check`."""

    word_list: str | None = None
    required: list[str]
    checked: int
    complete: int
    with_world: int
    gaps: list[WorldGap]


def _clean_variant(variant: str) -> str:
    clean = clean_name(variant)
    if "\x00" in clean or len(clean) > MAX_VARIANT:
        raise ValueError(f"A variant is at most {MAX_VARIANT} characters of text; not {variant[:60]!r}.")
    return clean


def _check_finite(value: float | None, name: str) -> None:
    if value is not None and not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number.")


def _validate(
    body: WorldFactsIn, variant: str
) -> tuple[list[str], list[str], list[str], str | None, list[str], list[str], dict[str, str], str]:
    from taxonomy import colouring

    if body.measure is not None and body.measure not in MEASURES:
        raise ValueError(f"measure must be one of {', '.join(MEASURES)}, not {body.measure!r}.")
    _check_finite(body.size_m, "size_m")
    if body.size_m is not None and body.size_m <= 0:
        raise ValueError("size_m must be greater than 0.")
    _check_finite(body.mass_kg, "mass_kg")
    if body.mass_kg is not None and body.mass_kg < 0:
        raise ValueError("mass_kg must be 0 or greater (0 means immovable).")
    if body.shape_hint is not None and body.shape_hint not in SHAPES:
        raise ValueError(f"shape_hint must be one of {', '.join(SHAPES)}, not {body.shape_hint!r}.")
    _check_finite(body.restitution, "restitution")
    if body.restitution is not None and not (0.0 <= body.restitution <= 1.0):
        raise ValueError("restitution must be between 0 and 1.")
    _check_finite(body.friction, "friction")
    if body.friction is not None and body.friction < 0.0:
        raise ValueError("friction must be 0 or greater.")
    if body.basis not in BASES:
        raise ValueError(f"basis must be one of {', '.join(BASES)}, not {body.basis!r}.")
    source = body.source.strip()
    if len(source) > MAX_SOURCE:
        raise ValueError(f"source is at most {MAX_SOURCE} characters.")

    materials = sorted({t for m in body.typical_materials if (t := clean_name(m))})
    for m in materials:
        if len(m) > MAX_ITEM:
            raise ValueError(f"Material {m[:40]!r} is at most {MAX_ITEM} characters.")

    colours: list[str] = []
    for raw in body.usual_colours:
        cleaned = clean_name(raw)
        if not cleaned:
            continue
        if len(cleaned) > MAX_COLOUR:
            raise ValueError(f"A colour is at most {MAX_COLOUR} characters.")
        canon = colouring.canonical_colour(cleaned)
        if canon is None:
            valid = ", ".join([*(c.name for c in colouring.COLOURS), colouring.OWN])
            raise ValueError(f"usual_colours entry {raw!r} is not one of {valid}.")
        colours.append(canon)
    colours = list(dict.fromkeys(colours))

    affordances: list[str] = []
    for raw in body.affordances:
        item = clean_name(raw).replace(" ", "_")
        if item not in AFFORDANCES:
            raise ValueError(f"affordance {raw!r} is not one of {', '.join(AFFORDANCES)}.")
        affordances.append(item)
    affordances = sorted(set(affordances))

    wear_slot_raw = clean_name(body.wear_slot or "")
    if wear_slot_raw and wear_slot_raw not in WEAR_SLOTS:
        raise ValueError(f"wear_slot must be one of {', '.join(WEAR_SLOTS)}, not {body.wear_slot!r}.")
    wear_slot = wear_slot_raw or None

    actions = sorted({a for raw in body.actions if (a := clean_name(raw).replace(" ", "_"))})
    for a in actions:
        if len(a) > MAX_ITEM:
            raise ValueError(f"Action {a[:40]!r} is at most {MAX_ITEM} characters.")

    states: list[str] = []
    for raw in body.states:
        item = clean_name(raw).replace(" ", "_")
        if item not in WORLD_STATES:
            raise ValueError(f"state {raw!r} is not one of {', '.join(WORLD_STATES)}.")
        states.append(item)
    states = sorted(set(states))

    sound_actions: dict[str, str] = {}
    for event, action in body.sound_actions.items():
        ev = clean_name(event)
        if ev not in SOUND_EVENTS:
            raise ValueError(f"sound event {event!r} is not one of {', '.join(SOUND_EVENTS)}.")
        act = clean_name(action)
        if not act or len(act) > MAX_ITEM:
            raise ValueError(f"sound action for {ev!r} must be 1 to {MAX_ITEM} characters.")
        sound_actions[ev] = act

    if variant and body.parts is not None:
        raise ValueError("Parts belong on the default concept record (variant=''), not on a variant override.")
    return materials, colours, affordances, wear_slot, actions, states, sound_actions, source


def to_out(row: ConceptWorld, parts: Sequence[PartOut] = ()) -> WorldFactsOut:
    return WorldFactsOut(
        variant=row.variant,
        measure=cast("Measure | None", row.measure),
        size_m=row.size_m,
        mass_kg=row.mass_kg,
        shape_hint=cast("ShapeHint | None", row.shape_hint),
        restitution=row.restitution,
        friction=row.friction,
        material_family=row.material_family,
        density_kg_m3=row.density_kg_m3,
        typical_materials=list(row.typical_materials),
        usual_colours=list(row.usual_colours or []),
        affordances=[cast("Affordance", a) for a in row.affordances],
        wear_slot=cast("WearSlot | None", row.wear_slot),
        actions=list(row.actions or []),
        states=[cast("WorldState", st) for st in (row.states or [])],
        sound_actions=dict(row.sound_actions),
        parts=list(parts) if row.variant == "" else [],
        basis=cast("Basis", row.basis),
        source=row.source,
    )


def load_parts(db: Session, whole_ids: Iterable[int]) -> dict[int, list[PartOut]]:
    ids = sorted(set(whole_ids))
    if not ids:
        return {}
    rows: list[ConceptPart] = []
    for i in range(0, len(ids), 500):
        q = (
            select(ConceptPart)
            .where(ConceptPart.whole_id.in_(ids[i : i + 500]))
            .order_by(ConceptPart.role, ConceptPart.part_id)
        )
        rows.extend(db.scalars(q))
    if not rows:
        return {}
    part_ids = sorted({r.part_id for r in rows})
    names: dict[int, str] = {}
    for i in range(0, len(part_ids), 500):
        for cid, cname in db.execute(select(Concept.id, Concept.name).where(Concept.id.in_(part_ids[i : i + 500]))):
            names[int(cid)] = str(cname)
    out: dict[int, list[PartOut]] = {}
    for r in rows:
        out.setdefault(r.whole_id, []).append(
            PartOut(
                concept_id=r.part_id,
                name=names.get(r.part_id, ""),
                role=r.role,
                count=r.count,
                joint=cast("Joint | None", r.joint),
            )
        )
    return out


def list_for(db: Session, concept_id: int) -> list[WorldFactsOut]:
    from taxonomy import concepts

    c = concepts.get(db, concept_id)
    rows = list(db.scalars(select(ConceptWorld).where(ConceptWorld.concept_id == c.id).order_by(ConceptWorld.variant)))
    parts = load_parts(db, [c.id]).get(c.id, [])
    return [to_out(r, parts if r.variant == "" else ()) for r in rows]


def _clean_joint(joint: str | None) -> str | None:
    if joint is None:
        return None
    clean = clean_name(joint)
    if not clean:
        return None
    if clean not in JOINTS:
        raise ValueError(f"joint must be one of {', '.join(JOINTS)}, not {joint!r}.")
    return clean


def _replace_parts(db: Session, whole_id: int, items: Sequence[PartIn]) -> None:
    from taxonomy import concepts

    resolved: dict[tuple[int, str], tuple[int | None, str | None]] = {}
    for item in items:
        part = concepts.get(db, item.part_id)
        if part.id == whole_id:
            raise ValueError("A concept cannot list itself as a part.")
        if item.count is not None and item.count < 1:
            raise ValueError("Part count must be at least 1.")
        role = clean_name(item.role)
        if len(role) > MAX_ROLE:
            raise ValueError(f"Part role is at most {MAX_ROLE} characters.")
        resolved[(part.id, role)] = (item.count, _clean_joint(item.joint))
    db.execute(sql_delete(ConceptPart).where(ConceptPart.whole_id == whole_id))
    for (part_id, role), (count, joint) in sorted(resolved.items()):
        db.add(ConceptPart(whole_id=whole_id, part_id=part_id, role=role, count=count, joint=joint))


def put(db: Session, concept_id: int, body: WorldFactsIn, *, variant: str = "") -> WorldFactsOut:
    """Create or replace world facts for `(concept_id, variant)` and bump the concept book revision."""
    from taxonomy import concepts

    concepts.lock(db)
    c = concepts.live(db, concept_id)
    clean_variant = _clean_variant(variant)
    materials, colours, affordances, wear_slot, actions, states, sound_actions, source = _validate(body, clean_variant)
    family = clean_name(body.material_family or "") or None
    if family and len(family) > MAX_FAMILY:
        raise ValueError(f"A material family is at most {MAX_FAMILY} characters.")
    _check_finite(body.density_kg_m3, "density_kg_m3")
    if body.density_kg_m3 is not None and body.density_kg_m3 <= 0:
        raise ValueError("density_kg_m3 must be greater than 0.")
    row = db.scalar(select(ConceptWorld).where(ConceptWorld.concept_id == c.id, ConceptWorld.variant == clean_variant))
    if row is None:
        row = ConceptWorld(variant=clean_variant)
        c.world_records.append(row)
    row.measure = body.measure
    row.size_m = body.size_m
    row.mass_kg = body.mass_kg
    row.shape_hint = body.shape_hint
    row.restitution = body.restitution
    row.friction = body.friction
    row.material_family = family
    row.density_kg_m3 = body.density_kg_m3
    row.typical_materials = materials
    row.usual_colours = colours
    row.affordances = affordances
    row.wear_slot = wear_slot
    row.actions = actions
    row.states = states
    row.sound_actions = sound_actions
    row.basis = body.basis
    row.source = source
    if clean_variant == "" and body.parts is not None:
        _replace_parts(db, c.id, body.parts)
    concepts.moved(db)
    db.commit()
    parts = load_parts(db, [c.id]).get(c.id, []) if clean_variant == "" else []
    return to_out(row, parts)


def delete(db: Session, concept_id: int, *, variant: str = "") -> None:
    """Remove world facts for `(concept_id, variant)`. Removing the default variant also drops its outgoing parts."""
    from taxonomy import concepts

    concepts.lock(db)
    c = concepts.live(db, concept_id)
    clean_variant = _clean_variant(variant)
    row = db.scalar(select(ConceptWorld).where(ConceptWorld.concept_id == c.id, ConceptWorld.variant == clean_variant))
    if row is None:
        label = f"{c.name}|{clean_variant}" if clean_variant else c.name
        raise KeyError(f"There are no world facts for {label!r}.")
    c.world_records.remove(row)
    if clean_variant == "":
        db.execute(sql_delete(ConceptPart).where(ConceptPart.whole_id == c.id))
    concepts.moved(db)
    db.commit()


_SCALAR_WORLD_FIELDS = (
    "measure",
    "size_m",
    "mass_kg",
    "shape_hint",
    "restitution",
    "friction",
    "material_family",
    "density_kg_m3",
    "wear_slot",
)


def _fit_suffixed(base: str, suffix: str, limit: int) -> str:
    if not base:
        return suffix[:limit]
    candidate = f"{base} {suffix}"
    if len(candidate) <= limit:
        return candidate
    keep = limit - len(suffix) - 1
    return f"{base[: max(0, keep)].rstrip()} {suffix}".strip()[:limit]


def _unique_label(base: str, other: Concept, taken: set[str], limit: int) -> str:
    base_clean = clean_name(base)
    tag = clean_name(other.name) or f"c{other.id}"
    candidates = (
        (tag[:limit], f"{tag[: max(0, limit - len(str(other.id)) - 1)]}-{other.id}")
        if not base_clean
        else (_fit_suffixed(base_clean, f"({tag})", limit), _fit_suffixed(base_clean, f"({tag}-{other.id})", limit))
    )
    for candidate in candidates:
        if candidate and candidate not in taken:
            return candidate
    n = 2
    while True:
        candidate = _fit_suffixed(base_clean or tag, f"({tag}-{other.id}-{n})", limit)
        if candidate not in taken:
            return candidate
        n += 1


def _can_merge_without_conflict(surviving: ConceptWorld, incoming: ConceptWorld) -> bool:
    for field in _SCALAR_WORLD_FIELDS:
        a, b = getattr(surviving, field), getattr(incoming, field)
        if a is not None and b is not None and a != b:
            return False
    for event, action in incoming.sound_actions.items():
        if event in surviving.sound_actions and surviving.sound_actions[event] != action:
            return False
    return True


def _merge_world_blanks(surviving: ConceptWorld, incoming: ConceptWorld) -> None:
    for field in _SCALAR_WORLD_FIELDS:
        if getattr(surviving, field) is None and getattr(incoming, field) is not None:
            setattr(surviving, field, getattr(incoming, field))
    if incoming.typical_materials:
        surviving.typical_materials = sorted({*surviving.typical_materials, *incoming.typical_materials})
    if incoming.usual_colours and not surviving.usual_colours:
        surviving.usual_colours = list(incoming.usual_colours or [])
    if incoming.affordances:
        surviving.affordances = sorted({*surviving.affordances, *incoming.affordances})
    if incoming.actions:
        merged_actions: list[str] = sorted({*(surviving.actions or []), *incoming.actions})
        surviving.actions = merged_actions
    if incoming.states:
        merged_states: list[str] = sorted({*(surviving.states or []), *incoming.states})
        surviving.states = merged_states
    if incoming.sound_actions:
        merged_sounds = dict(surviving.sound_actions)
        for event, action in incoming.sound_actions.items():
            merged_sounds.setdefault(event, action)
        surviving.sound_actions = merged_sounds
    if not surviving.source and incoming.source:
        surviving.source = incoming.source


def migrate_on_merge(db: Session, target: Concept, other: Concept, given_tags: str) -> None:
    """Move `other`'s world records and part links onto `target` during `concepts.merge` without silently discarding
    distinct facts or conflicting part counts."""
    by_variant = {r.variant: r for r in target.world_records}
    for row in list(other.world_records):
        dest_variant = parse_tags([*given_tags.split(), *row.variant.split()]) if given_tags else row.variant
        other.world_records.remove(row)
        if len(dest_variant) <= MAX_VARIANT and dest_variant not in by_variant:
            row.variant = dest_variant
            target.world_records.append(row)
            by_variant[dest_variant] = row
        elif dest_variant in by_variant and _can_merge_without_conflict(by_variant[dest_variant], row):
            _merge_world_blanks(by_variant[dest_variant], row)
        else:
            preserved = _unique_label(dest_variant, other, set(by_variant), MAX_VARIANT)
            row.variant = preserved
            target.world_records.append(row)
            by_variant[preserved] = row
    db.flush()

    held_by_key = {
        (r.whole_id, r.part_id, r.role): r
        for r in db.scalars(
            select(ConceptPart).where((ConceptPart.whole_id == target.id) | (ConceptPart.part_id == target.id))
        )
    }
    affected = list(
        db.scalars(select(ConceptPart).where((ConceptPart.whole_id == other.id) | (ConceptPart.part_id == other.id)))
    )
    for rel in affected:
        new_whole = target.id if rel.whole_id == other.id else rel.whole_id
        new_part = target.id if rel.part_id == other.id else rel.part_id
        if new_whole == new_part:
            db.delete(rel)
            continue
        key = (new_whole, new_part, rel.role)
        if key not in held_by_key:
            rel.whole_id = new_whole
            rel.part_id = new_part
            held_by_key[key] = rel
            continue
        surviving = held_by_key[key]
        if surviving.count is None and rel.count is not None:
            surviving.count = rel.count
        if surviving.joint is None and rel.joint is not None:
            surviving.joint = rel.joint
        count_ok = rel.count is None or rel.count == surviving.count
        joint_ok = rel.joint is None or rel.joint == surviving.joint
        if count_ok and joint_ok:
            db.delete(rel)
        else:
            taken_roles = {r for w, p, r in held_by_key if w == new_whole and p == new_part}
            new_role = _unique_label(rel.role, other, taken_roles, MAX_ROLE)
            rel.whole_id = new_whole
            rel.part_id = new_part
            rel.role = new_role
            held_by_key[(new_whole, new_part, new_role)] = rel


def parse_sizes_text(text: str) -> list[tuple[str, str, str, float, float]]:
    """Parse Etch's `sizes.txt` format into `(name, variant, measure, size_m, mass_kg)` tuples, skipping wildcards."""
    rows: list[tuple[str, str, str, float, float]] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        head, sep, names = stripped.partition(" = ")
        if not sep or not names.strip():
            raise ValueError(f"sizes.txt: cannot read {line!r}")
        bits = head.split()
        if len(bits) != 3:
            raise ValueError(f"sizes.txt: cannot read {line!r}")
        measure, raw_metres, raw_kg = bits
        size_m, mass_kg = float(raw_metres), float(raw_kg)
        if (
            measure not in MEASURES
            or not math.isfinite(size_m)
            or size_m <= 0
            or not math.isfinite(mass_kg)
            or mass_kg < 0
        ):
            raise ValueError(f"sizes.txt: cannot read {line!r}")
        for entry in names.split(";"):
            item = entry.strip()
            if not item or "*" in item:
                continue
            raw_name, _, raw_variant = item.partition("|")
            name = clean_name(raw_name)
            variant = _clean_variant(raw_variant)
            if name:
                rows.append((name, variant, measure, size_m, mass_kg))
    return rows


def seed_sizes(
    db: Session,
    text: str,
    *,
    source: str = "sizes.txt",
    create_missing: bool = False,
) -> SeedSizesReport:
    """Seed `ConceptWorld` dimensions and masses from `sizes.txt`. Preserves existing `measured` records and never
    discards authored materials, affordances or sound actions."""
    from taxonomy import concepts

    entries = parse_sizes_text(text)
    concepts.lock(db)
    matched = created = updated = 0
    skipped: list[str] = []
    changed = False
    clean_source = source.strip()[:MAX_SOURCE]

    for name, variant, measure, size_m, mass_kg in entries:
        label = f"{name}|{variant}" if variant else name
        found = concepts.named(db, name, strict=False)
        if found is None:
            if not create_missing:
                skipped.append(label)
                continue
            concept = Concept(name=name)
            db.add(concept)
            db.flush()
            resolved_tags = ""
            created += 1
            changed = True
        else:
            concept, resolved_tags = found
        effective_variant = (
            _clean_variant(parse_tags([*resolved_tags.split(), *variant.split()])) if resolved_tags else variant
        )
        matched += 1
        row = db.scalar(
            select(ConceptWorld).where(ConceptWorld.concept_id == concept.id, ConceptWorld.variant == effective_variant)
        )
        if row is not None and row.basis == "measured":
            continue
        is_new = row is None
        if row is None:
            row = ConceptWorld(variant=effective_variant)
            concept.world_records.append(row)
        shape_hint = row.shape_hint or ("sphere" if measure == "d" else None)
        restitution = row.restitution if row.restitution is not None else (0.7 if measure == "d" else None)
        extra: list[str] = ["immovable"] if mass_kg == 0.0 else []
        affordances: list[str] = sorted({*row.affordances, *extra})
        after = (measure, size_m, mass_kg, shape_hint, restitution, affordances, "typical", clean_source)
        before = (
            row.measure,
            row.size_m,
            row.mass_kg,
            row.shape_hint,
            row.restitution,
            list(row.affordances),
            row.basis,
            row.source,
        )
        if is_new or before != after:
            row.measure = measure
            row.size_m = size_m
            row.mass_kg = mass_kg
            row.shape_hint = shape_hint
            row.restitution = restitution
            row.affordances = affordances
            row.basis = "typical"
            row.source = clean_source
            if not is_new:
                updated += 1
            changed = True

    if changed:
        concepts.moved(db)
    db.commit()
    return SeedSizesReport(matched=matched, created=created, updated=updated, skipped=skipped)


_PartSpec = tuple[str, str, int | None, str | None]  # (part concept name, role, count, joint)


class _BasicSpec(TypedDict, total=False):
    measure: str
    size_m: float
    mass_kg: float
    shape_hint: str
    restitution: float
    friction: float
    typical_materials: tuple[str, ...]
    usual_colours: tuple[str, ...]
    affordances: tuple[str, ...]
    wear_slot: str
    actions: tuple[str, ...]
    states: tuple[str, ...]
    sound_actions: dict[str, str]
    parts: tuple[_PartSpec, ...]


# Curated everyday physical defaults, affordances, wear slots, natural actions, states, canonical sound actions and
# structural parts (with joint hints). Superset of concepts previously hardcoded in consumer apps. Non-destructive in
# `seed_basics()`: recorded `measured` rows and existing scalar/list values always win.
BASIC_WORLD_FACTS: Mapping[str, _BasicSpec] = {
    "bear": {
        "measure": "h",
        "size_m": 1.5,
        "mass_kg": 130.0,
        "typical_materials": ("fur",),
        "affordances": ("living",),
        "actions": ("walk", "jump", "dance", "sleep", "sit", "eat", "drop", "wear", "ride"),
        "sound_actions": {"vocal": "growl", "move": "walk"},
        "parts": (
            ("head", "body", 1, None),
            ("eye", "sense", 2, None),
            ("mouth", "face", 1, None),
            ("paw", "limb", 4, None),
            ("foot", "support", 2, None),
        ),
    },
    "frog": {
        "measure": "h",
        "size_m": 0.08,
        "mass_kg": 0.05,
        "restitution": 0.45,
        "affordances": ("living", "holdable"),
        "actions": ("walk", "jump", "swim", "dance", "sleep", "sit", "eat", "drop", "wear"),
        "sound_actions": {"vocal": "croak", "move": "jump"},
        "parts": (
            ("head", "body", 1, None),
            ("eye", "sense", 2, None),
            ("mouth", "face", 1, None),
            ("foot", "support", 2, None),
        ),
    },
    "duck": {
        "measure": "h",
        "size_m": 0.45,
        "mass_kg": 2.5,
        "affordances": ("living", "holdable"),
        "actions": ("walk", "jump", "swim", "fly", "dance", "sleep", "sit", "eat", "drop", "wear"),
        "sound_actions": {"vocal": "quack", "move": "flap"},
        "parts": (
            ("head", "body", 1, None),
            ("eye", "sense", 2, None),
            ("beak", "face", 1, None),
            ("wing", "limb", 2, None),
            ("foot", "support", 2, None),
        ),
    },
    "cat": {
        "measure": "h",
        "size_m": 0.35,
        "mass_kg": 4.5,
        "typical_materials": ("fur",),
        "affordances": ("living", "holdable"),
        "actions": ("walk", "jump", "dance", "sleep", "sit", "eat", "drop", "wear"),
        "sound_actions": {"vocal": "meow", "move": "walk"},
        "parts": (
            ("head", "body", 1, None),
            ("eye", "sense", 2, None),
            ("mouth", "face", 1, None),
            ("paw", "limb", 4, None),
            ("tail", "balance", 1, None),
        ),
    },
    "dog": {
        "measure": "h",
        "size_m": 0.6,
        "mass_kg": 25.0,
        "typical_materials": ("fur",),
        "affordances": ("living",),
        "actions": ("walk", "jump", "swim", "dance", "sleep", "sit", "eat", "drop", "wear"),
        "sound_actions": {"vocal": "bark", "move": "walk"},
        "parts": (
            ("head", "body", 1, None),
            ("eye", "sense", 2, None),
            ("mouth", "face", 1, None),
            ("paw", "limb", 4, None),
            ("tail", "balance", 1, None),
        ),
    },
    "elephant": {
        "measure": "h",
        "size_m": 3.0,
        "mass_kg": 5000.0,
        "affordances": ("living", "rideable"),
        "actions": ("walk", "dance", "sleep", "sit", "eat", "drop", "wear"),
        "sound_actions": {"vocal": "call", "move": "thud"},
        "parts": (
            ("head", "body", 1, None),
            ("eye", "sense", 2, None),
            ("trunk", "limb", 1, None),
            ("leg", "support", 4, None),
            ("ear", "sense", 2, None),
        ),
    },
    "rabbit": {
        "affordances": ("living", "holdable"),
        "actions": ("walk", "jump", "dance", "sleep", "sit", "eat", "drop", "wear"),
        "sound_actions": {"vocal": "squeak", "move": "jump"},
        "parts": (
            ("head", "body", 1, None),
            ("eye", "sense", 2, None),
            ("ear", "sense", 2, None),
            ("paw", "limb", 4, None),
        ),
    },
    "owl": {
        "affordances": ("living",),
        "actions": ("fly", "sleep", "sit", "eat", "sing"),
        "sound_actions": {"vocal": "hoot", "move": "flap"},
        "parts": (
            ("head", "body", 1, None),
            ("eye", "sense", 2, None),
            ("beak", "face", 1, None),
            ("wing", "limb", 2, None),
        ),
    },
    "pig": {
        "measure": "h",
        "size_m": 0.75,
        "mass_kg": 100.0,
        "affordances": ("living",),
        "actions": ("walk", "jump", "dance", "sleep", "sit", "eat"),
        "sound_actions": {"vocal": "oink", "move": "walk"},
        "parts": (
            ("head", "body", 1, None),
            ("eye", "sense", 2, None),
            ("leg", "support", 4, None),
            ("tail", "balance", 1, None),
        ),
    },
    "sheep": {
        "measure": "h",
        "size_m": 1.0,
        "mass_kg": 70.0,
        "typical_materials": ("wool",),
        "affordances": ("living",),
        "actions": ("walk", "jump", "sleep", "sit", "eat"),
        "sound_actions": {"vocal": "bleat", "move": "walk"},
        "parts": (("head", "body", 1, None), ("eye", "sense", 2, None), ("leg", "support", 4, None)),
    },
    "cow": {
        "measure": "h",
        "size_m": 1.5,
        "mass_kg": 600.0,
        "affordances": ("living",),
        "actions": ("walk", "sleep", "sit", "eat"),
        "sound_actions": {"vocal": "moo", "move": "walk"},
        "parts": (
            ("head", "body", 1, None),
            ("eye", "sense", 2, None),
            ("leg", "support", 4, None),
            ("tail", "balance", 1, None),
        ),
    },
    "lion": {
        "measure": "h",
        "size_m": 1.2,
        "mass_kg": 190.0,
        "affordances": ("living",),
        "actions": ("walk", "jump", "sleep", "sit", "eat"),
        "sound_actions": {"vocal": "roar", "move": "walk"},
        "parts": (
            ("head", "body", 1, None),
            ("eye", "sense", 2, None),
            ("paw", "limb", 4, None),
            ("tail", "balance", 1, None),
        ),
    },
    "mouse": {
        "measure": "l",
        "size_m": 0.09,
        "mass_kg": 0.02,
        "typical_materials": ("fur",),
        "affordances": ("living", "holdable"),
        "actions": ("walk", "jump", "sleep", "sit", "eat"),
        "sound_actions": {"vocal": "squeak", "move": "walk"},
        "parts": (
            ("head", "body", 1, None),
            ("eye", "sense", 2, None),
            ("ear", "sense", 2, None),
            ("tail", "balance", 1, None),
        ),
    },
    # Notably omits "eat": a robot has no mouth/digestive system, which games can show literally.
    "robot": {
        "measure": "h",
        "size_m": 1.2,
        "mass_kg": 18.0,
        "typical_materials": ("metal",),
        "affordances": (),
        "actions": ("walk", "jump", "dance", "sleep", "sit", "sing", "drop", "wear", "ride"),
        "sound_actions": {"vocal": "beep", "move": "whir", "impact": "thud"},
        "parts": (
            ("head", "body", 1, None),
            ("eye", "sense", 2, None),
            ("hand", "limb", 2, None),
            ("foot", "support", 2, None),
        ),
    },
    "pirate": {
        "measure": "h",
        "size_m": 1.75,
        "mass_kg": 75.0,
        "affordances": ("living",),
        "actions": ("walk", "jump", "dance", "sleep", "sit", "sing", "eat", "drop", "wear", "ride"),
        "sound_actions": {"vocal": "laugh", "move": "walk"},
        "parts": (
            ("head", "body", 1, None),
            ("eye", "sense", 2, None),
            ("mouth", "face", 1, None),
            ("hand", "limb", 2, None),
            ("foot", "support", 2, None),
        ),
    },
    "queen": {
        "measure": "h",
        "size_m": 1.65,
        "mass_kg": 60.0,
        "affordances": ("living",),
        "actions": ("walk", "jump", "dance", "sleep", "sit", "sing", "eat", "drop", "wear", "ride"),
        "sound_actions": {"vocal": "sing", "move": "walk"},
        "parts": (
            ("head", "body", 1, None),
            ("eye", "sense", 2, None),
            ("mouth", "face", 1, None),
            ("hand", "limb", 2, None),
            ("foot", "support", 2, None),
        ),
    },
    "king": {
        "measure": "h",
        "size_m": 1.75,
        "mass_kg": 75.0,
        "affordances": ("living",),
        "actions": ("walk", "jump", "dance", "sleep", "sit", "sing", "eat", "drop", "wear", "ride"),
        "sound_actions": {"vocal": "laugh", "move": "walk"},
        "parts": (
            ("head", "body", 1, None),
            ("eye", "sense", 2, None),
            ("mouth", "face", 1, None),
            ("hand", "limb", 2, None),
            ("foot", "support", 2, None),
        ),
    },
    "top hat": {
        "measure": "h",
        "size_m": 0.18,
        "mass_kg": 0.15,
        "typical_materials": ("fabric",),
        "affordances": ("wearable", "holdable"),
        "wear_slot": "head",
        "sound_actions": {"impact": "thud"},
    },
    "crown": {
        "measure": "h",
        "size_m": 0.18,
        "mass_kg": 0.5,
        "typical_materials": ("metal",),
        "usual_colours": ("gold", "silver"),
        "affordances": ("wearable", "holdable"),
        "wear_slot": "head",
        "sound_actions": {"impact": "clink"},
    },
    "glasses": {
        "measure": "l",
        "size_m": 0.14,
        "mass_kg": 0.03,
        "typical_materials": ("glass", "plastic"),
        "affordances": ("wearable", "holdable"),
        "wear_slot": "eyes",
        "sound_actions": {"impact": "clink"},
    },
    "scarf": {
        "typical_materials": ("wool",),
        "affordances": ("wearable", "holdable"),
        "wear_slot": "neck",
        "sound_actions": {"move": "rustle"},
    },
    "umbrella": {
        "measure": "h",
        "size_m": 0.9,
        "mass_kg": 0.4,
        "typical_materials": ("fabric", "metal"),
        "affordances": ("holdable", "openable", "tool"),
        "wear_slot": "hands",
        "states": ("open", "closed"),
        "sound_actions": {"use": "open", "impact": "thud"},
    },
    "shortcake": {
        "measure": "h",
        "size_m": 0.15,
        "mass_kg": 0.15,
        "affordances": ("edible", "holdable"),
        "sound_actions": {"impact": "squish", "use": "chew"},
    },
    "apple": {
        "measure": "d",
        "size_m": 0.08,
        "mass_kg": 0.18,
        "shape_hint": "sphere",
        "restitution": 0.35,
        "affordances": ("edible", "holdable", "rollable"),
        "sound_actions": {"impact": "pop", "use": "crunch"},
    },
    "banana": {
        "measure": "l",
        "size_m": 0.18,
        "mass_kg": 0.12,
        "affordances": ("edible", "holdable"),
        "sound_actions": {"impact": "squish", "use": "chew"},
    },
    "watermelon": {
        "measure": "d",
        "size_m": 0.3,
        "mass_kg": 6.0,
        "shape_hint": "sphere",
        "restitution": 0.25,
        "affordances": ("edible", "rollable"),
        "sound_actions": {"impact": "bounce"},
    },
    "balloon": {
        "measure": "d",
        "size_m": 0.3,
        "mass_kg": 0.01,
        "shape_hint": "sphere",
        "restitution": 0.9,
        "typical_materials": ("rubber",),
        "affordances": ("holdable", "rollable"),
        "sound_actions": {"impact": "pop"},
    },
    "feather": {
        "measure": "l",
        "size_m": 0.25,
        "mass_kg": 0.005,
        "restitution": 0.05,
        "friction": 0.8,
        "sound_actions": {"move": "wiggle"},
    },
    "chair": {
        "measure": "h",
        "size_m": 0.9,
        "mass_kg": 6.0,
        "shape_hint": "box",
        "typical_materials": ("wood",),
        "affordances": ("support_surface",),
        "states": ("whole", "broken"),
        "sound_actions": {"impact": "break"},
        "parts": (("leg", "support", 4, "fixed"),),
    },
    "table": {
        "measure": "h",
        "size_m": 0.75,
        "mass_kg": 0.0,
        "shape_hint": "box",
        "friction": 0.7,
        "typical_materials": ("wood",),
        "affordances": ("support_surface", "immovable"),
        "states": ("whole", "broken"),
        "sound_actions": {"impact": "knock"},
        "parts": (("leg", "support", 4, "fixed"),),
    },
    "box": {
        "measure": "l",
        "size_m": 0.5,
        "mass_kg": 1.5,
        "shape_hint": "box",
        "typical_materials": ("cardboard",),
        "affordances": ("container", "openable", "holdable"),
        "states": ("open", "closed"),
        "sound_actions": {"impact": "pop"},
        "parts": (("lid", "cover", 1, "detachable"),),
    },
    "pencil": {
        "measure": "l",
        "size_m": 0.18,
        "mass_kg": 0.02,
        "shape_hint": "box",
        "typical_materials": ("wood", "graphite"),
        "affordances": ("holdable", "tool"),
        "sound_actions": {"impact": "pop"},
    },
    "book": {
        "measure": "l",
        "size_m": 0.25,
        "mass_kg": 0.5,
        "shape_hint": "box",
        "friction": 0.75,
        "typical_materials": ("paper",),
        "affordances": ("holdable", "openable", "support_surface"),
        "states": ("open", "closed"),
        "sound_actions": {"move": "rustle", "impact": "thud"},
    },
    "open book": {
        "typical_materials": ("cardboard",),
        "affordances": ("holdable", "openable", "support_surface"),
        "states": ("open", "closed"),
        "sound_actions": {"move": "rustle", "impact": "thud"},
    },
    "car": {
        "measure": "l",
        "size_m": 4.2,
        "mass_kg": 1400.0,
        "shape_hint": "box",
        "restitution": 0.15,
        "typical_materials": ("metal", "glass"),
        "affordances": ("rideable", "rollable", "container", "openable"),
        "states": ("open", "closed", "locked", "unlocked"),
        "sound_actions": {"use": "beep"},
        "parts": (("wheel", "drive", 4, "spin"), ("door", "entry", 4, "hinge")),
    },
    "bicycle": {
        "measure": "l",
        "size_m": 1.05,
        "mass_kg": 15.0,
        "shape_hint": "box",
        "typical_materials": ("metal", "rubber"),
        "affordances": ("rideable", "rollable"),
        "sound_actions": {"use": "bell"},
        "parts": (("wheel", "drive", 2, "spin"),),
    },
    "drum": {
        "measure": "h",
        "size_m": 0.45,
        "mass_kg": 6.0,
        "typical_materials": ("wood", "leather"),
        "affordances": ("holdable", "tool"),
        "sound_actions": {"use": "drum", "impact": "drum"},
    },
    "ball": {
        "measure": "d",
        "size_m": 0.22,
        "mass_kg": 0.45,
        "shape_hint": "sphere",
        "restitution": 0.82,
        "friction": 0.35,
        "typical_materials": ("rubber",),
        "affordances": ("holdable", "rollable"),
        "sound_actions": {"impact": "bounce"},
    },
    "door": {
        "measure": "h",
        "size_m": 2.05,
        "mass_kg": 0.0,
        "shape_hint": "box",
        "typical_materials": ("wood",),
        "affordances": ("openable", "immovable"),
        "states": ("open", "closed", "locked", "unlocked"),
        "sound_actions": {"use": "creak", "impact": "knock"},
        "parts": (("handle", "grip", 1, "hinge"),),
    },
    "desk": {
        "measure": "h",
        "size_m": 0.75,
        "mass_kg": 0.0,
        "shape_hint": "box",
        "typical_materials": ("wood",),
        "affordances": ("support_surface", "immovable"),
        "sound_actions": {"impact": "knock"},
        "parts": (("drawer", "storage", 1, "slide"),),
    },
    "drawer": {
        "measure": "l",
        "size_m": 0.45,
        "mass_kg": 3.0,
        "shape_hint": "box",
        "typical_materials": ("wood",),
        "affordances": ("container", "openable"),
        "states": ("open", "closed", "locked", "unlocked"),
        "sound_actions": {"move": "slide", "impact": "thud"},
    },
    "chest": {
        "measure": "l",
        "size_m": 0.9,
        "mass_kg": 20.0,
        "shape_hint": "box",
        "typical_materials": ("wood",),
        "affordances": ("container", "openable"),
        "states": ("open", "closed", "locked", "unlocked"),
        "parts": (("lid", "cover", 1, "hinge"),),
    },
    "jar": {
        "measure": "h",
        "size_m": 0.16,
        "mass_kg": 0.4,
        "typical_materials": ("glass",),
        "affordances": ("container", "openable", "holdable"),
        "states": ("open", "closed", "full", "empty"),
        "parts": (("lid", "cover", 1, "spin"),),
    },
    "bucket": {
        "measure": "h",
        "size_m": 0.3,
        "mass_kg": 0.8,
        "typical_materials": ("plastic",),
        "affordances": ("container", "holdable"),
        "states": ("full", "empty"),
    },
    "bag": {
        "measure": "h",
        "size_m": 0.4,
        "mass_kg": 0.5,
        "typical_materials": ("fabric",),
        "affordances": ("container", "openable", "holdable"),
        "states": ("open", "closed", "full", "empty"),
    },
    "cup": {
        "measure": "h",
        "size_m": 0.1,
        "mass_kg": 0.25,
        "typical_materials": ("ceramic",),
        "affordances": ("container", "holdable"),
        "states": ("full", "empty", "whole", "broken"),
    },
    "bed": {
        "measure": "l",
        "size_m": 2.0,
        "mass_kg": 0.0,
        "shape_hint": "box",
        "typical_materials": ("wood",),
        "affordances": ("support_surface", "immovable"),
    },
    "lamp": {
        "measure": "h",
        "size_m": 0.5,
        "mass_kg": 2.0,
        "typical_materials": ("metal",),
        "states": ("lit", "unlit", "on", "off"),
    },
    "candle": {
        "measure": "h",
        "size_m": 0.2,
        "mass_kg": 0.15,
        "affordances": ("holdable",),
        "states": ("lit", "unlit"),
    },
}


def _merge_parts(
    db: Session,
    whole_id: int,
    part_specs: Sequence[_PartSpec],
    *,
    missing: list[str] | None = None,
) -> int:
    from taxonomy import concepts

    existing = {(r.part_id, r.role): r for r in db.scalars(select(ConceptPart).where(ConceptPart.whole_id == whole_id))}
    added = 0
    for part_name, role, count, joint in part_specs:
        found = concepts.named(db, part_name, strict=False)
        if found is None:
            if missing is not None:
                missing.append(part_name)
            continue
        if found[0].id == whole_id:
            continue
        key = (found[0].id, clean_name(role))
        if key in existing:
            cur = existing[key]
            if cur.joint is None and joint is not None:
                cur.joint = joint
                added += 1
            continue
        row = ConceptPart(whole_id=whole_id, part_id=key[0], role=key[1], count=count, joint=joint)
        db.add(row)
        existing[key] = row
        added += 1
    return added


def seed_basics(db: Session, *, source: str = "curated basics", create_missing: bool = False) -> SeedBasicsReport:
    """Non-destructively seed curated physical defaults, affordances, wear slots, actions, states, materials, colours,
    sounds and parts onto existing concepts (or create missing ones when `create_missing=True`). Preserves `measured`
    records and never overwrites existing values."""
    from taxonomy import concepts

    concepts.lock(db)
    matched = updated = parts_added = 0
    skipped: list[str] = []
    changed = False
    clean_source = source.strip()[:MAX_SOURCE]

    for name, spec in BASIC_WORLD_FACTS.items():
        found = concepts.named(db, name, strict=False)
        if found is None:
            if not create_missing:
                skipped.append(name)
                continue
            concept = Concept(name=clean_name(name))
            db.add(concept)
            db.flush()
            changed = True
        else:
            concept = found[0]
        matched += 1
        row = db.scalar(select(ConceptWorld).where(ConceptWorld.concept_id == concept.id, ConceptWorld.variant == ""))
        if row is not None and row.basis == "measured":
            skipped.append(name)
            continue
        is_new = row is None
        if row is None:
            row = ConceptWorld(variant="")
            concept.world_records.append(row)
        new_measure = row.measure if row.measure is not None else spec.get("measure")
        new_size_m = row.size_m if row.size_m is not None else spec.get("size_m")
        new_mass_kg = row.mass_kg if row.mass_kg is not None else spec.get("mass_kg")
        new_shape = row.shape_hint if row.shape_hint is not None else spec.get("shape_hint")
        new_rest = row.restitution if row.restitution is not None else spec.get("restitution")
        new_fric = row.friction if row.friction is not None else spec.get("friction")
        new_materials = sorted({*row.typical_materials, *spec.get("typical_materials", ())})
        new_colours = list(row.usual_colours) if row.usual_colours else list(spec.get("usual_colours", ()))
        new_aff = sorted({*row.affordances, *spec.get("affordances", ())})
        new_actions: list[str] = sorted({*(row.actions or []), *spec.get("actions", ())})
        new_states: list[str] = sorted({*(row.states or []), *spec.get("states", ())})
        new_sounds = dict(row.sound_actions)
        for event, action in spec.get("sound_actions", {}).items():
            new_sounds.setdefault(event, action)
        raw_wear = spec.get("wear_slot")
        new_wear = row.wear_slot if row.wear_slot is not None else raw_wear
        new_source = row.source or clean_source

        before = (
            row.measure,
            row.size_m,
            row.mass_kg,
            row.shape_hint,
            row.restitution,
            row.friction,
            list(row.typical_materials),
            list(row.usual_colours or []),
            list(row.affordances),
            row.wear_slot,
            list(row.actions or []),
            list(row.states or []),
            dict(row.sound_actions),
            row.source,
        )
        after = (
            new_measure,
            new_size_m,
            new_mass_kg,
            new_shape,
            new_rest,
            new_fric,
            new_materials,
            new_colours,
            new_aff,
            new_wear,
            new_actions,
            new_states,
            new_sounds,
            new_source,
        )
        row_changed = is_new or before != after
        if row_changed:
            row.measure = new_measure
            row.size_m = new_size_m
            row.mass_kg = new_mass_kg
            row.shape_hint = new_shape
            row.restitution = new_rest
            row.friction = new_fric
            row.typical_materials = new_materials
            row.usual_colours = new_colours
            row.affordances = new_aff
            row.wear_slot = new_wear
            row.actions = new_actions
            row.states = new_states
            row.sound_actions = new_sounds
            row.source = new_source
            if not is_new:
                updated += 1
            changed = True
        db.flush()
        added_here = _merge_parts(db, concept.id, spec.get("parts", ()))
        if added_here:
            parts_added += added_here
            changed = True

    if changed:
        concepts.moved(db)
    db.commit()
    return SeedBasicsReport(matched=matched, updated=updated, parts_added=parts_added, skipped=skipped)


BUILDING_PART_FACTS: Mapping[str, _BasicSpec] = {
    "wall": {
        "measure": "h",
        "size_m": 3.0,
        "mass_kg": 0.0,
        "shape_hint": "box",
        "typical_materials": ("brick", "limestone", "sandstone", "plaster", "timber", "concrete"),
        "usual_colours": ("white", "grey", "brown", "orange", "yellow"),
        "affordances": ("immovable",),
    },
    "roof": {
        "measure": "l",
        "size_m": 6.0,
        "mass_kg": 0.0,
        "typical_materials": ("slate", "terracotta", "thatch", "zinc", "cedar"),
        "usual_colours": ("grey", "red", "orange", "brown", "black"),
        "affordances": ("immovable",),
    },
    "door": {
        "measure": "h",
        "size_m": 2.1,
        "mass_kg": 0.0,
        "shape_hint": "box",
        "typical_materials": ("oak", "pine", "timber", "iron"),
        "usual_colours": ("brown", "green", "blue", "red", "black"),
        "affordances": ("openable", "immovable"),
        "states": ("open", "closed", "locked", "unlocked"),
    },
    "window": {
        "measure": "h",
        "size_m": 1.3,
        "mass_kg": 0.0,
        "shape_hint": "box",
        "typical_materials": ("glass", "timber", "pine", "steel"),
        "usual_colours": ("white", "grey", "black", "brown"),
        "affordances": ("openable", "immovable"),
        "states": ("open", "closed", "lit", "unlit"),
    },
    "chimney": {
        "measure": "h",
        "size_m": 1.6,
        "mass_kg": 0.0,
        "shape_hint": "box",
        "typical_materials": ("brick", "limestone", "sandstone", "terracotta"),
        "usual_colours": ("red", "orange", "grey", "brown"),
        "affordances": ("immovable",),
    },
    "awning": {
        "measure": "l",
        "size_m": 3.0,
        "mass_kg": 0.0,
        "typical_materials": ("cotton", "iron", "timber"),
        "usual_colours": ("red", "green", "blue", "yellow", "white"),
        "affordances": ("immovable",),
    },
    "signboard": {
        "measure": "l",
        "size_m": 1.2,
        "mass_kg": 0.0,
        "typical_materials": ("oak", "iron", "brass"),
        "usual_colours": ("brown", "green", "blue", "red", "gold"),
        "affordances": ("immovable",),
    },
    "shutter": {
        "measure": "h",
        "size_m": 1.3,
        "mass_kg": 0.0,
        "typical_materials": ("pine", "oak", "timber"),
        "usual_colours": ("green", "blue", "brown", "red", "grey"),
        "affordances": ("openable", "immovable"),
        "states": ("open", "closed"),
    },
    "balcony": {
        "measure": "l",
        "size_m": 2.4,
        "mass_kg": 0.0,
        "typical_materials": ("iron", "limestone", "timber"),
        "usual_colours": ("black", "grey", "white"),
        "affordances": ("support_surface", "immovable"),
    },
    "porch": {
        "measure": "h",
        "size_m": 2.6,
        "mass_kg": 0.0,
        "typical_materials": ("timber", "oak", "limestone", "brick"),
        "usual_colours": ("white", "brown", "grey"),
        "affordances": ("immovable",),
    },
    "dormer": {
        "measure": "h",
        "size_m": 1.5,
        "mass_kg": 0.0,
        "typical_materials": ("slate", "timber", "plaster", "glass"),
        "usual_colours": ("white", "grey", "brown"),
        "affordances": ("immovable",),
    },
    "spire": {
        "measure": "h",
        "size_m": 8.0,
        "mass_kg": 0.0,
        "typical_materials": ("slate", "copper", "zinc", "limestone"),
        "usual_colours": ("grey", "green", "black"),
        "affordances": ("immovable",),
    },
    "clock face": {
        "measure": "d",
        "size_m": 1.8,
        "mass_kg": 0.0,
        "typical_materials": ("brass", "glass", "gold metal"),
        "usual_colours": ("white", "gold", "black"),
        "affordances": ("immovable",),
        "states": ("lit", "unlit"),
    },
    "pillar": {
        "measure": "h",
        "size_m": 3.5,
        "mass_kg": 0.0,
        "typical_materials": ("limestone", "marble", "sandstone", "timber"),
        "usual_colours": ("white", "grey", "brown"),
        "affordances": ("immovable",),
    },
    "steps": {
        "measure": "l",
        "size_m": 2.0,
        "mass_kg": 0.0,
        "typical_materials": ("limestone", "granite", "brick", "cobblestone"),
        "usual_colours": ("grey", "brown"),
        "affordances": ("support_surface", "immovable"),
    },
}


def _bldg(
    size_m: float,
    mats: tuple[str, ...],
    colours: tuple[str, ...],
    parts: tuple[_PartSpec, ...],
) -> _BasicSpec:
    return {
        "measure": "h",
        "size_m": size_m,
        "mass_kg": 0.0,
        "shape_hint": "compound",
        "typical_materials": mats,
        "usual_colours": colours,
        "affordances": ("immovable",),
        "states": ("lit", "unlit"),
        "parts": parts,
    }


_BASE_PARTS: tuple[_PartSpec, ...] = (
    ("wall", "structure", 4, "fixed"),
    ("roof", "cover", 1, "fixed"),
    ("door", "entrance", 1, "hinge"),
    ("window", "opening", 4, "hinge"),
    ("chimney", "vent", 1, "fixed"),
)

_SHOP_PARTS: tuple[_PartSpec, ...] = (
    ("wall", "structure", 4, "fixed"),
    ("roof", "cover", 1, "fixed"),
    ("door", "entrance", 1, "hinge"),
    ("window", "opening", 5, "hinge"),
    ("awning", "canopy", 1, "fixed"),
    ("signboard", "sign", 1, "fixed"),
    ("chimney", "vent", 1, "fixed"),
)

BUILDING_WORLD_FACTS: Mapping[str, _BasicSpec] = {
    "house": _bldg(
        8.0,
        ("brick", "plaster", "limestone", "timber"),
        ("red", "orange", "white", "yellow", "grey"),
        (*_BASE_PARTS, ("steps", "entry", 1, "fixed"), ("shutter", "trim", 4, "hinge")),
    ),
    "cottage": _bldg(
        6.5,
        ("plaster", "limestone", "sandstone", "brick"),
        ("white", "yellow", "orange", "grey"),
        (*_BASE_PARTS, ("porch", "entry", 1, "fixed"), ("dormer", "roof", 2, "fixed"), ("shutter", "trim", 4, "hinge")),
    ),
    "terrace house": _bldg(
        9.0,
        ("brick", "plaster", "limestone"),
        ("red", "orange", "brown", "white", "grey"),
        (*_BASE_PARTS, ("steps", "entry", 1, "fixed"), ("dormer", "roof", 1, "fixed")),
    ),
    "townhouse": _bldg(
        11.0,
        ("brick", "limestone", "plaster"),
        ("red", "white", "grey", "yellow", "orange"),
        (
            *_BASE_PARTS,
            ("steps", "entry", 1, "fixed"),
            ("balcony", "upper", 1, "fixed"),
            ("dormer", "roof", 2, "fixed"),
        ),
    ),
    "bakery": _bldg(8.5, ("brick", "plaster", "sandstone"), ("orange", "red", "yellow", "white"), _SHOP_PARTS),
    "shop": _bldg(8.0, ("brick", "plaster", "timber"), ("red", "blue", "green", "white", "yellow"), _SHOP_PARTS),
    "corner shop": _bldg(8.5, ("brick", "plaster", "limestone"), ("green", "blue", "red", "white"), _SHOP_PARTS),
    "cafe": _bldg(
        7.8,
        ("plaster", "brick", "timber"),
        ("white", "yellow", "green", "orange", "red"),
        (*_SHOP_PARTS, ("balcony", "upper", 1, "fixed")),
    ),
    "potion shop": _bldg(
        9.0,
        ("plaster", "timber", "brick", "sandstone"),
        ("purple", "blue", "brown", "grey"),
        (*_SHOP_PARTS, ("dormer", "roof", 1, "fixed")),
    ),
    "school": _bldg(
        10.0,
        ("brick", "sandstone", "limestone"),
        ("red", "orange", "brown", "grey"),
        (
            *_BASE_PARTS,
            ("pillar", "entry", 2, "fixed"),
            ("steps", "entry", 1, "fixed"),
            ("clock face", "gable", 1, "spin"),
        ),
    ),
    "post office": _bldg(
        9.5,
        ("brick", "limestone", "sandstone"),
        ("red", "orange", "white", "grey"),
        (*_SHOP_PARTS, ("steps", "entry", 1, "fixed"), ("pillar", "entry", 2, "fixed")),
    ),
    "library": _bldg(
        10.5,
        ("limestone", "sandstone", "brick"),
        ("white", "grey", "brown", "orange"),
        (*_BASE_PARTS, ("pillar", "entry", 4, "fixed"), ("steps", "entry", 1, "fixed"), ("dormer", "roof", 2, "fixed")),
    ),
    "clock tower": _bldg(
        18.0,
        ("limestone", "sandstone", "brick"),
        ("grey", "orange", "brown", "white"),
        (
            ("wall", "structure", 4, "fixed"),
            ("roof", "cover", 1, "fixed"),
            ("door", "entrance", 1, "hinge"),
            ("window", "opening", 4, "fixed"),
            ("clock face", "dial", 4, "spin"),
            ("spire", "crown", 1, "fixed"),
        ),
    ),
    "theatre": _bldg(
        12.5,
        ("limestone", "brick", "plaster"),
        ("red", "white", "gold", "grey"),
        (
            *_BASE_PARTS,
            ("pillar", "facade", 4, "fixed"),
            ("awning", "marquee", 1, "fixed"),
            ("signboard", "marquee", 1, "fixed"),
            ("steps", "entry", 1, "fixed"),
        ),
    ),
    "station": _bldg(
        9.5,
        ("brick", "sandstone", "steel"),
        ("red", "brown", "grey", "white"),
        (
            *_BASE_PARTS,
            ("awning", "platform", 2, "fixed"),
            ("clock face", "facade", 1, "spin"),
            ("signboard", "name", 1, "fixed"),
        ),
    ),
    "church": _bldg(
        22.0,
        ("limestone", "sandstone", "granite"),
        ("grey", "white", "brown"),
        (
            ("wall", "structure", 4, "fixed"),
            ("roof", "cover", 1, "fixed"),
            ("door", "entrance", 1, "hinge"),
            ("window", "opening", 6, "fixed"),
            ("spire", "crown", 1, "fixed"),
        ),
    ),
    "barn": _bldg(
        8.5,
        ("timber", "cedar", "brick", "pine"),
        ("red", "brown", "orange"),
        (
            ("wall", "structure", 4, "fixed"),
            ("roof", "cover", 1, "fixed"),
            ("door", "entrance", 2, "hinge"),
            ("window", "opening", 2, "hinge"),
        ),
    ),
    "windmill": _bldg(
        15.0,
        ("brick", "plaster", "limestone", "timber"),
        ("white", "grey", "brown", "red"),
        (
            ("wall", "tower", 1, "fixed"),
            ("roof", "cap", 1, "spin"),
            ("door", "entrance", 1, "hinge"),
            ("window", "opening", 3, "fixed"),
        ),
    ),
    "lighthouse": _bldg(
        20.0,
        ("concrete", "brick", "plaster"),
        ("white", "red"),
        (
            ("wall", "tower", 1, "fixed"),
            ("roof", "dome", 1, "fixed"),
            ("door", "entrance", 1, "hinge"),
            ("window", "opening", 3, "fixed"),
        ),
    ),
    "castle": _bldg(
        18.0,
        ("limestone", "granite", "sandstone"),
        ("grey", "brown", "white"),
        (("wall", "keep", 4, "fixed"), ("door", "gate", 1, "hinge"), ("window", "opening", 8, "fixed")),
    ),
    "town hall": _bldg(
        13.5,
        ("limestone", "sandstone", "brick"),
        ("white", "grey", "orange", "red"),
        (
            *_BASE_PARTS,
            ("pillar", "facade", 4, "fixed"),
            ("steps", "entry", 1, "fixed"),
            ("clock face", "tower", 1, "spin"),
            ("spire", "cupola", 1, "fixed"),
        ),
    ),
    "inn": _bldg(
        9.0,
        ("plaster", "timber", "brick"),
        ("white", "brown", "green", "orange"),
        (*_SHOP_PARTS, ("porch", "entry", 1, "fixed"), ("dormer", "roof", 2, "fixed")),
    ),
    "bank": _bldg(
        11.5,
        ("limestone", "granite", "marble"),
        ("grey", "white"),
        (*_BASE_PARTS, ("pillar", "facade", 4, "fixed"), ("steps", "entry", 1, "fixed")),
    ),
    "hotel": _bldg(
        14.0,
        ("brick", "limestone", "plaster"),
        ("white", "yellow", "red", "grey"),
        (
            *_BASE_PARTS,
            ("balcony", "upper", 4, "fixed"),
            ("awning", "entry", 1, "fixed"),
            ("steps", "entry", 1, "fixed"),
            ("dormer", "roof", 3, "fixed"),
        ),
    ),
    "museum": _bldg(
        12.0,
        ("limestone", "marble", "sandstone"),
        ("white", "grey"),
        (*_BASE_PARTS, ("pillar", "facade", 6, "fixed"), ("steps", "entry", 1, "fixed")),
    ),
    "factory": _bldg(
        12.0,
        ("brick", "concrete", "steel"),
        ("red", "brown", "grey"),
        (
            ("wall", "structure", 4, "fixed"),
            ("roof", "cover", 1, "fixed"),
            ("door", "loading", 2, "slide"),
            ("window", "opening", 8, "fixed"),
            ("chimney", "stack", 1, "fixed"),
        ),
    ),
    "warehouse": _bldg(
        10.0,
        ("brick", "concrete", "timber"),
        ("red", "brown", "grey"),
        (
            ("wall", "structure", 4, "fixed"),
            ("roof", "cover", 1, "fixed"),
            ("door", "loading", 2, "slide"),
            ("window", "opening", 6, "fixed"),
        ),
    ),
    "market stall": _bldg(
        3.4,
        ("timber", "pine", "cotton"),
        ("brown", "red", "green", "blue", "yellow"),
        (("awning", "canopy", 1, "fixed"), ("pillar", "post", 4, "fixed"), ("signboard", "sign", 1, "fixed")),
    ),
    "bandstand": _bldg(
        5.5,
        ("timber", "iron", "limestone", "zinc"),
        ("white", "green", "grey", "gold"),
        (("pillar", "column", 8, "fixed"), ("roof", "canopy", 1, "fixed"), ("steps", "entry", 1, "fixed")),
    ),
    "boathouse": _bldg(
        6.0,
        ("timber", "cedar", "pine"),
        ("brown", "blue", "white", "green"),
        (
            ("wall", "structure", 4, "fixed"),
            ("roof", "cover", 1, "fixed"),
            ("door", "boathouse", 1, "slide"),
            ("window", "opening", 2, "hinge"),
        ),
    ),
    "shed": _bldg(
        3.2,
        ("timber", "pine", "cedar"),
        ("brown", "green", "grey"),
        (
            ("wall", "structure", 4, "fixed"),
            ("roof", "cover", 1, "fixed"),
            ("door", "entrance", 1, "hinge"),
            ("window", "opening", 1, "hinge"),
        ),
    ),
    "cabin": _bldg(
        4.5, ("timber", "cedar", "pine"), ("brown", "orange"), (*_BASE_PARTS, ("porch", "entry", 1, "fixed"))
    ),
    "hut": _bldg(
        3.3,
        ("timber", "plaster", "thatch"),
        ("brown", "yellow", "white"),
        (
            ("wall", "structure", 4, "fixed"),
            ("roof", "cover", 1, "fixed"),
            ("door", "entrance", 1, "hinge"),
            ("window", "opening", 1, "hinge"),
        ),
    ),
    "toll hut": _bldg(
        3.8,
        ("limestone", "brick", "timber"),
        ("grey", "red", "white"),
        (
            ("wall", "structure", 4, "fixed"),
            ("roof", "cover", 1, "fixed"),
            ("door", "entrance", 1, "hinge"),
            ("window", "opening", 2, "slide"),
            ("chimney", "vent", 1, "fixed"),
        ),
    ),
}


def _apply_basic_spec(
    db: Session,
    concept: Concept,
    spec: _BasicSpec,
    *,
    clean_source: str,
    missing_parts: list[str] | None = None,
) -> tuple[bool, bool, int]:
    """Non-destructively apply `_BasicSpec` to `concept`; returns `(was_skipped_measured, row_changed, parts_added)`."""
    row = db.scalar(select(ConceptWorld).where(ConceptWorld.concept_id == concept.id, ConceptWorld.variant == ""))
    if row is not None and row.basis == "measured":
        return True, False, 0
    is_new = row is None
    if row is None:
        row = ConceptWorld(variant="")
        concept.world_records.append(row)
    new_measure = row.measure if row.measure is not None else spec.get("measure")
    # A size only goes with its own axis: a record measured by height must not be given a spec's length.
    same_axis = row.measure is None or row.measure == spec.get("measure")
    new_size_m = row.size_m if row.size_m is not None or not same_axis else spec.get("size_m")
    new_mass_kg = row.mass_kg if row.mass_kg is not None else spec.get("mass_kg")
    new_shape = row.shape_hint if row.shape_hint is not None else spec.get("shape_hint")
    new_rest = row.restitution if row.restitution is not None else spec.get("restitution")
    new_fric = row.friction if row.friction is not None else spec.get("friction")
    new_materials = sorted({*row.typical_materials, *spec.get("typical_materials", ())})
    new_colours = list(row.usual_colours) if row.usual_colours else list(spec.get("usual_colours", ()))
    new_aff = sorted({*row.affordances, *spec.get("affordances", ())})
    new_actions: list[str] = sorted({*(row.actions or []), *spec.get("actions", ())})
    new_states: list[str] = sorted({*(row.states or []), *spec.get("states", ())})
    new_sounds = dict(row.sound_actions)
    for event, action in spec.get("sound_actions", {}).items():
        new_sounds.setdefault(event, action)
    raw_wear = spec.get("wear_slot")
    new_wear = row.wear_slot if row.wear_slot is not None else raw_wear
    new_source = row.source or clean_source
    before = (
        row.measure,
        row.size_m,
        row.mass_kg,
        row.shape_hint,
        row.restitution,
        row.friction,
        list(row.typical_materials),
        list(row.usual_colours or []),
        list(row.affordances),
        row.wear_slot,
        list(row.actions or []),
        list(row.states or []),
        dict(row.sound_actions),
        row.source,
    )
    after = (
        new_measure,
        new_size_m,
        new_mass_kg,
        new_shape,
        new_rest,
        new_fric,
        new_materials,
        new_colours,
        new_aff,
        new_wear,
        new_actions,
        new_states,
        new_sounds,
        new_source,
    )
    row_changed = is_new or before != after
    if row_changed:
        row.measure = new_measure
        row.size_m = new_size_m
        row.mass_kg = new_mass_kg
        row.shape_hint = new_shape
        row.restitution = new_rest
        row.friction = new_fric
        row.typical_materials = new_materials
        row.usual_colours = new_colours
        row.affordances = new_aff
        row.wear_slot = new_wear
        row.actions = new_actions
        row.states = new_states
        row.sound_actions = new_sounds
        row.source = new_source
    db.flush()
    added_here = _merge_parts(db, concept.id, spec.get("parts", ()), missing=missing_parts)
    return False, (row_changed and not is_new) or is_new, added_here


def seed_buildings(
    db: Session,
    *,
    create_missing: bool = True,
    source: str = "curated buildings",
) -> SeedBasicsReport:
    """Non-destructively seed architectural parts and building types with sizes, materials, colours and joints."""
    from taxonomy import concepts

    concepts.lock(db)
    matched = updated = parts_added = 0
    skipped: list[str] = []
    changed = False
    clean_source = source.strip()[:MAX_SOURCE]

    def resolve(name: str, category: str) -> Concept | None:
        found = concepts.named(db, name, strict=False)
        if found is not None:
            return None if found[1] else found[0]
        if not create_missing:
            return None
        made = Concept(name=clean_name(name), category=category)
        db.add(made)
        db.flush()
        return made

    # Seed part concepts first so building `parts` links resolve on the first run.
    for table, cat in ((BUILDING_PART_FACTS, "places"), (BUILDING_WORLD_FACTS, "building")):
        for name, spec in table.items():
            concept = resolve(name, cat)
            if concept is None:
                skipped.append(name)
                continue
            matched += 1
            missing_parts: list[str] = []
            was_measured, row_changed, added_here = _apply_basic_spec(
                db, concept, spec, clean_source=clean_source, missing_parts=missing_parts
            )
            if was_measured:
                skipped.append(name)
                continue
            for part_name in missing_parts:
                skipped.append(f"{name}: {part_name}")
            if row_changed:
                updated += 1
                changed = True
            if added_here:
                parts_added += added_here
                changed = True

    if changed:
        concepts.moved(db)
    db.commit()
    return SeedBasicsReport(matched=matched, updated=updated, parts_added=parts_added, skipped=skipped)


def _prop(
    measure: Literal["l", "h", "w"],
    size_m: float,
    mass_kg: float,
    materials: tuple[str, ...],
    colours: tuple[str, ...],
    *,
    affordances: tuple[str, ...] = ("immovable",),
    states: tuple[str, ...] = (),
    parts: tuple[_PartSpec, ...] = (),
) -> _BasicSpec:
    spec: _BasicSpec = {
        "measure": measure,
        "size_m": size_m,
        "mass_kg": mass_kg,
        "typical_materials": materials,
        "usual_colours": colours,
        "affordances": affordances,
    }
    if states:
        spec["states"] = states
    if parts:
        spec["parts"] = parts
    return spec


STREET_FURNITURE_WORLD_FACTS: Mapping[str, _BasicSpec] = {
    "kerb stone": _prop("l", 0.9, 95.0, ("granite", "concrete", "limestone"), ("grey",)),
    "pavement": _prop("l", 2.4, 0.0, ("flagstone", "concrete", "cobblestone"), ("grey",)),
    "zebra crossing": _prop("l", 5.0, 0.0, ("asphalt", "enamel", "cast iron"), ("black", "white", "yellow")),
    "road drain": _prop("l", 0.52, 22.0, ("cast iron", "granite", "concrete"), ("black", "grey")),
    "manhole cover": _prop("l", 0.68, 42.0, ("cast iron", "steel"), ("black", "grey")),
    "stone bridge": _prop("l", 7.5, 0.0, ("limestone", "sandstone", "asphalt", "granite"), ("grey", "brown")),
    "river jetty": _prop("l", 4.2, 0.0, ("timber", "oak", "brass"), ("brown", "yellow")),
    "fingerpost": _prop("h", 2.75, 65.0, ("cast iron", "timber", "enamel"), ("black", "white")),
    "street sign": _prop("h", 2.2, 28.0, ("cast iron", "enamel", "aluminium"), ("black", "white", "red")),
    "road sign": _prop("h", 2.25, 24.0, ("steel", "enamel", "aluminium"), ("red", "white", "blue")),
    "village sign": _prop("h", 2.5, 58.0, ("oak", "timber", "enamel"), ("brown", "white", "green")),
    "noticeboard": _prop("h", 2.1, 70.0, ("oak", "timber", "glass", "slate"), ("brown", "green")),
    "a frame sign": _prop("h", 0.92, 11.0, ("pine", "oak", "timber"), ("brown", "black"), affordances=("immovable",)),
    "bus shelter": _prop(
        "l",
        3.4,
        420.0,
        ("cast iron", "glass", "timber", "zinc"),
        ("green", "grey", "black"),
        parts=(("window", "glazing", 4, "fixed"), ("park bench", "seating", 1, "fixed")),
    ),
    "postbox": _prop(
        "h",
        1.62,
        110.0,
        ("cast iron", "enamel", "brass"),
        ("red", "black"),
        states=("open", "closed"),
        parts=(("door", "hatch", 1, "hinge"),),
    ),
    "phone box": _prop(
        "h",
        2.66,
        380.0,
        ("cast iron", "enamel", "glass"),
        ("red",),
        states=("open", "closed"),
        parts=(("door", "entrance", 1, "hinge"), ("window", "glazing", 3, "fixed")),
    ),
    "street lamp": _prop("h", 3.4, 48.0, ("cast iron", "glass", "brass"), ("black", "yellow"), states=("lit", "unlit")),
    "bollard": _prop("h", 0.92, 32.0, ("cast iron", "granite", "timber"), ("black", "grey", "brown")),
    "litter bin": _prop("h", 0.98, 24.0, ("cast iron", "timber", "enamel"), ("black", "green", "brown")),
    "park bench": _prop(
        "l", 1.8, 38.0, ("oak", "cast iron", "timber"), ("brown", "black"), affordances=("support_surface", "immovable")
    ),
    "picnic table": _prop(
        "l", 1.8, 58.0, ("pine", "oak", "timber"), ("brown",), affordances=("support_surface", "immovable")
    ),
    "planter box": _prop("l", 1.1, 65.0, ("timber", "limestone", "soil"), ("brown", "grey", "green")),
    "fountain": _prop("l", 3.6, 0.0, ("limestone", "granite", "marble"), ("grey", "white")),
    "bike rack": _prop("l", 2.8, 60.0, ("steel", "concrete", "cast iron"), ("grey", "black")),
    "picket fence": _prop("l", 2.4, 34.0, ("pine", "timber"), ("white", "brown")),
    "iron railing": _prop("l", 2.4, 52.0, ("cast iron", "iron"), ("black",)),
    "stone wall": _prop("l", 2.4, 0.0, ("limestone", "granite", "sandstone"), ("grey", "brown")),
    "garden gate": _prop(
        "h",
        1.15,
        22.0,
        ("pine", "oak", "cast iron"),
        ("white", "brown", "black"),
        states=("open", "closed"),
        parts=(("door", "leaf", 1, "hinge"),),
    ),
    "hedgerow": _prop("l", 2.4, 0.0, ("bark", "soil"), ("green",)),
    "village pump": _prop("h", 1.44, 95.0, ("cast iron", "limestone"), ("black", "grey")),
    "handcart": _prop("l", 1.6, 44.0, ("oak", "timber", "iron"), ("brown", "black"), affordances=("rollable",)),
}


class _Opens(TypedDict):
    affordances: tuple[str, ...]
    states: tuple[str, ...]


_BREAKS = ("whole", "broken")
_SEAT = ("support_surface",)
_HELD = ("holdable",)
_OPENS: _Opens = {"affordances": ("container", "openable"), "states": ("whole", "broken", "open", "closed")}

# What a removal firm carries, and how big and heavy the real ones are. `size_m` is the one dimension `measure` names
# ("h" height, "l" length, "d" depth), so it is not always the longest side; things the pictures already have (sofa, wardrobe, harp, canoe) keep the size and mass they had and gain
# only what they lacked. Each with its category, for a concept that has to be made.
CARGO_WORLD_FACTS: Mapping[str, tuple[str, _BasicSpec]] = {
    # A concert grand: 2.74 m by 1.57 m and about 480 kg.
    "grand piano": (
        "music",
        _prop(
            "l",
            2.74,
            480.0,
            ("cast iron", "timber", "brass", "steel"),
            ("black", "white", "brown"),
            affordances=("openable",),
            states=("whole", "broken", "open", "closed"),
        ),
    ),
    "piano bench": (
        "furniture",
        _prop("l", 1.0, 15.0, ("timber", "leather"), ("black", "red"), affordances=_SEAT, states=_BREAKS),
    ),
    "corner sofa": (
        "furniture",
        _prop("l", 2.2, 85.0, ("timber", "cotton", "wool"), (), affordances=_SEAT, states=_BREAKS),
    ),
    "chaise sofa": (
        "furniture",
        _prop("l", 2.6, 95.0, ("timber", "cotton", "wool"), (), affordances=_SEAT, states=_BREAKS),
    ),
    "conversation seat": (
        "furniture",
        _prop("l", 1.6, 35.0, ("walnut", "cotton", "wool"), (), affordances=_SEAT, states=_BREAKS),
    ),
    "station bench": (
        "furniture",
        _prop("l", 2.7, 70.0, ("oak", "cast iron"), ("brown", "green"), affordances=_SEAT, states=_BREAKS),
    ),
    "corner desk": (
        "furniture",
        _prop("l", 1.6, 55.0, ("oak", "plywood", "steel"), ("brown",), affordances=_SEAT, states=_BREAKS),
    ),
    "corner counter": (
        "furniture",
        _prop(
            "l",
            2.7,
            180.0,
            ("oak", "glass", "brass", "timber"),
            (),
            affordances=("support_surface", "container"),
            states=_BREAKS,
        ),
    ),
    "packing crate": ("container", _prop("l", 0.9, 40.0, ("pine", "timber"), ("brown",), **_OPENS)),
    "tea chest": ("container", _prop("h", 0.61, 50.0, ("plywood", "aluminium"), ("brown",), **_OPENS)),
    "flight case": ("container", _prop("l", 0.8, 25.0, ("plywood", "aluminium"), ("black",), **_OPENS)),
    "cardboard box": ("container", _prop("l", 0.6, 8.0, ("cardboard",), ("brown",), **_OPENS)),
    "bread trolley": (
        "tool",
        _prop(
            "l",
            1.2,
            40.0,
            ("steel", "aluminium", "rubber"),
            ("grey",),
            affordances=("rollable", "support_surface"),
            states=_BREAKS,
        ),
    ),
    "rolled carpet": ("furniture", _prop("l", 2.7, 24.0, ("wool", "cotton"), (), affordances=())),
    # A theatre's: wood and cloth to be flown on wires, so a small part of a real one's weight.
    "stage aeroplane": (
        "theatre",
        _prop("l", 2.7, 35.0, ("pine", "plywood", "cotton"), (), affordances=("rollable",), states=_BREAKS),
    ),
    "sofa": (
        "furniture",
        _prop("h", 0.85, 45.0, ("timber", "cotton", "wool"), (), affordances=_SEAT, states=_BREAKS),
    ),
    "wardrobe": (
        "furniture",
        _prop("h", 1.9, 60.0, ("oak", "pine", "glass"), ("brown", "white"), **_OPENS),
    ),
    "harp": ("music", _prop("h", 1.8, 36.0, ("walnut", "brass", "steel"), (), affordances=(), states=_BREAKS)),
    "canoe": ("transport", _prop("l", 4.0, 40.0, ("cedar", "oak"), (), affordances=("rideable",), states=_BREAKS)),
}


# What the made-up worlds hold (`game-worlds/`) that the pictures and the seeds above do not: an import names each one it
# finds no concept for. Sizes and masses are of an ordinary one, empty unless it is a plant.
TOWN_WORLD_FACTS: Mapping[str, tuple[str, _BasicSpec]] = {
    "book": (
        "stationery",
        _prop("h", 0.2, 0.4, ("paper", "cardboard"), (), affordances=_HELD, states=_OPENS["states"]),
    ),
    "bottle": ("container", _prop("h", 0.3, 0.5, ("glass",), (), affordances=("container", *_HELD), states=_BREAKS)),
    "box": ("container", _prop("l", 0.4, 1.0, ("cardboard", "timber"), ("brown",), **_OPENS)),
    "cake": ("food", _prop("w", 0.2, 1.0, (), (), affordances=("edible",))),
    "counter": (
        "furniture",
        _prop("l", 2.0, 90.0, ("oak", "timber"), ("brown",), affordances=("support_surface",), states=_BREAKS),
    ),
    "fork": ("tool", _prop("l", 0.19, 0.04, ("steel",), ("grey",), affordances=("tool", *_HELD))),
    "ladle": ("tool", _prop("l", 0.3, 0.12, ("steel",), ("grey",), affordances=("tool", *_HELD))),
    "plant": ("nature", _prop("h", 0.5, 2.0, (), ("green",), affordances=("living",))),
    "rack": ("furniture", _prop("h", 1.6, 15.0, ("steel",), ("grey",), affordances=("support_surface",))),
    "sack": ("container", _prop("h", 0.8, 0.3, ("cotton",), ("brown",), affordances=("container",))),
    "terraced house": ("building", _prop("h", 8.0, 100000.0, ("brick material", "slate", "timber"), ())),
}
# A room has no weight or usual size worth asking for, so it is a concept with its meaning and nothing else.
TOWN_ROOMS: Mapping[str, str] = {
    "foyer": "The room inside the entrance of a theatre or other public building.",
    "hallway": "The room or passage inside a home's front door.",
    "living room": "The room of a home where people sit together.",
}


def _seed_props(
    db: Session, facts: Mapping[str, tuple[str, _BasicSpec]], *, create_missing: bool, source: str
) -> SeedBasicsReport:
    """Fill what the records of `facts`, name to category and facts, lack. A measured record is left as it is."""
    from taxonomy import concepts

    concepts.lock(db)
    matched = updated = parts_added = 0
    skipped: list[str] = []
    changed = False
    clean_source = source.strip()[:MAX_SOURCE]

    def resolve(name: str, category: str) -> Concept | None:
        found = concepts.named(db, name, strict=False)
        if found is not None:
            return None if found[1] else found[0]
        if not create_missing:
            return None
        made = Concept(name=clean_name(name), category=category)
        db.add(made)
        db.flush()
        return made

    resolved: list[tuple[str, _BasicSpec, Concept]] = []
    for name, (category, spec) in facts.items():
        concept = resolve(name, category)
        if concept is None:
            skipped.append(name)
            continue
        matched += 1
        resolved.append((name, spec, concept))

    # Apply specs after all the concepts exist so forward part links (e.g. bus shelter -> park bench) resolve in one pass.
    for name, spec, concept in resolved:
        missing_parts: list[str] = []
        was_measured, row_changed, added_here = _apply_basic_spec(
            db, concept, spec, clean_source=clean_source, missing_parts=missing_parts
        )
        if was_measured:
            skipped.append(name)
            continue
        for part_name in missing_parts:
            skipped.append(f"{name}: {part_name}")
        if row_changed:
            updated += 1
            changed = True
        if added_here:
            parts_added += added_here
            changed = True

    if changed:
        concepts.moved(db)
    db.commit()
    return SeedBasicsReport(matched=matched, updated=updated, parts_added=parts_added, skipped=skipped)


def seed_streetscape(
    db: Session,
    *,
    create_missing: bool = True,
    source: str = "curated streetscape",
) -> SeedBasicsReport:
    """Non-destructively seed street furniture, signs, kerbstones, and civic infrastructure world facts."""
    facts = {name: ("streetscape", spec) for name, spec in STREET_FURNITURE_WORLD_FACTS.items()}
    return _seed_props(db, facts, create_missing=create_missing, source=source)


def seed_cargo(
    db: Session,
    *,
    create_missing: bool = True,
    source: str = "curated cargo",
) -> SeedBasicsReport:
    """Non-destructively seed the furniture, cases and instruments a removal firm carries."""
    return _seed_props(db, CARGO_WORLD_FACTS, create_missing=create_missing, source=source)


def seed_town(db: Session, *, create_missing: bool = True, source: str = "curated town") -> SeedBasicsReport:
    """Non-destructively seed the everyday things and rooms that a game world has and the pictures do not."""
    from taxonomy import concepts

    if create_missing:
        for name, meaning in TOWN_ROOMS.items():
            concepts.ensure(
                db, concepts.NewConcept.model_validate({"name": name, "category": "room", "description": meaning})
            )
    return _seed_props(db, TOWN_WORLD_FACTS, create_missing=create_missing, source=source)


def _fmt_num(value: float | None) -> str:
    return "" if value is None else f"{value:g}"


def _fmt_sounds(actions: Mapping[str, str]) -> str:
    return "|".join(f"{k}={actions[k]}" for k in sorted(actions))


def _parse_float(raw: str) -> float | None:
    text = raw.strip()
    return float(text) if text else None


def _parse_pipe(raw: str) -> list[str]:
    return [part for p in raw.split("|") if (part := p.strip())]


def _parse_sounds(raw: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for pair in _parse_pipe(raw):
        event, sep, action = pair.partition("=")
        if not sep:
            raise ValueError(f"sound_actions entry {pair!r} must be event=action.")
        out[event.strip()] = action.strip()
    return out


_PHYSICAL_COLS = [
    "concept",
    "variant",
    "measure",
    "size_m",
    "mass_kg",
    "shape_hint",
    "restitution",
    "friction",
    "material_family",
    "density_kg_m3",
    "typical_materials",
    "usual_colours",
    "affordances",
    "wear_slot",
    "actions",
    "states",
    "sound_actions",
    "basis",
    "source",
]
_PARTS_COLS = ["whole", "part", "role", "count", "joint"]


def export_world(db: Session, checkout_folder: str | Path) -> tuple[int, int]:
    """Write deterministic `data/world/physical.csv` and `data/world/parts.csv` into a taxonomies checkout folder."""
    root = Path(checkout_folder)
    if not (root / "domains").is_dir():
        raise ValueError(f"{root} is not a checkout of the taxonomies repository: it has no domains folder.")
    out_dir = root / "data" / "world"
    out_dir.mkdir(parents=True, exist_ok=True)

    concept_names = {int(cid): str(cname) for cid, cname in db.execute(select(Concept.id, Concept.name))}
    physical_rows = sorted(
        (
            {
                "concept": concept_names[r.concept_id],
                "variant": r.variant,
                "measure": r.measure or "",
                "size_m": _fmt_num(r.size_m),
                "mass_kg": _fmt_num(r.mass_kg),
                "shape_hint": r.shape_hint or "",
                "restitution": _fmt_num(r.restitution),
                "friction": _fmt_num(r.friction),
                "material_family": r.material_family or "",
                "density_kg_m3": _fmt_num(r.density_kg_m3),
                "typical_materials": "|".join(sorted(r.typical_materials)),
                "usual_colours": "|".join(r.usual_colours or []),
                "affordances": "|".join(sorted(r.affordances)),
                "wear_slot": r.wear_slot or "",
                "actions": "|".join(sorted(r.actions or [])),
                "states": "|".join(sorted(r.states or [])),
                "sound_actions": _fmt_sounds(r.sound_actions),
                "basis": r.basis,
                "source": r.source,
            }
            for r in db.scalars(select(ConceptWorld))
            if r.concept_id in concept_names
        ),
        key=lambda r: (r["concept"], r["variant"]),
    )
    parts_rows = sorted(
        (
            {
                "whole": concept_names[p.whole_id],
                "part": concept_names[p.part_id],
                "role": p.role,
                "count": "" if p.count is None else str(p.count),
                "joint": p.joint or "",
            }
            for p in db.scalars(select(ConceptPart))
            if p.whole_id in concept_names and p.part_id in concept_names
        ),
        key=lambda r: (r["whole"], r["role"], r["part"]),
    )
    write_bytes_atomic(
        out_dir / "physical.csv",
        grammar.render_csv(grammar.Table(columns=_PHYSICAL_COLS, newline="\n", rows=physical_rows)).encode("utf8"),
    )
    write_bytes_atomic(
        out_dir / "parts.csv",
        grammar.render_csv(grammar.Table(columns=_PARTS_COLS, newline="\n", rows=parts_rows)).encode("utf8"),
    )
    return len(physical_rows), len(parts_rows)


def _resolve_or_create_concept(
    db: Session, name: str, *, create_missing: bool, category: str = ""
) -> tuple[Concept | None, str, bool]:
    from taxonomy import concepts

    clean = clean_name(name)
    if not clean:
        raise ValueError("CSV concept name cannot be blank.")
    found = concepts.named(db, clean, strict=True)
    if found is None:
        found = concepts.named(db, clean, strict=False)
    if found is not None:
        return found[0], found[1], False
    if not create_missing:
        return None, "", False
    created = Concept(name=clean, category=category)
    db.add(created)
    db.flush()
    return created, "", True


def import_world(
    db: Session,
    checkout_folder: str | Path,
    *,
    create_missing: bool = False,
    overwrite_measured: bool = False,
    commit: bool = True,
) -> ImportWorldReport:
    """Import `data/world/physical.csv` and `data/world/parts.csv` from a taxonomies checkout."""
    from taxonomy import concepts

    root = Path(checkout_folder)
    physical_path = root / "data" / "world" / "physical.csv"
    parts_path = root / "data" / "world" / "parts.csv"
    if not physical_path.is_file() and not parts_path.is_file():
        raise ValueError(f"{root} has no data/world/physical.csv or parts.csv.")

    concepts.lock(db)
    physical_count = parts_count = created = updated = 0
    skipped: list[str] = []
    changed = False

    if physical_path.is_file():
        table = grammar.parse_csv(physical_path.read_bytes().decode("utf8"))
        for r in table.rows:
            name = r.get("concept", "")
            raw_variant = _clean_variant(r.get("variant", ""))
            category = "material" if (r.get("material_family") or "").strip() else ""
            concept, resolved_tags, was_created = _resolve_or_create_concept(
                db, name, create_missing=create_missing, category=category
            )
            if concept is None:
                skipped.append(f"{name}|{raw_variant}" if raw_variant else name)
                continue
            variant = (
                _clean_variant(parse_tags([*resolved_tags.split(), *raw_variant.split()]))
                if resolved_tags
                else raw_variant
            )
            if was_created:
                created += 1
                changed = True
            existing = db.scalar(
                select(ConceptWorld).where(ConceptWorld.concept_id == concept.id, ConceptWorld.variant == variant)
            )
            if existing is not None and existing.basis == "measured" and not overwrite_measured:
                skipped.append(f"{name}|{variant}" if variant else name)
                continue
            body = WorldFactsIn(
                measure=r.get("measure") or None,
                size_m=_parse_float(r.get("size_m", "")),
                mass_kg=_parse_float(r.get("mass_kg", "")),
                shape_hint=r.get("shape_hint") or None,
                restitution=_parse_float(r.get("restitution", "")),
                friction=_parse_float(r.get("friction", "")),
                material_family=r.get("material_family") or None,
                density_kg_m3=_parse_float(r.get("density_kg_m3", "")),
                typical_materials=_parse_pipe(r.get("typical_materials", "")),
                usual_colours=_parse_pipe(r.get("usual_colours", "")),
                affordances=_parse_pipe(r.get("affordances", "")),
                wear_slot=r.get("wear_slot") or None,
                actions=_parse_pipe(r.get("actions", "")),
                states=_parse_pipe(r.get("states", "")),
                sound_actions=_parse_sounds(r.get("sound_actions", "")),
                basis=r.get("basis") or "typical",
                source=r.get("source", ""),
            )
            materials, colours, affordances, wear_slot, actions, states, sound_actions, source = _validate(
                body, variant
            )
            family = clean_name(body.material_family or "") or None
            if family and len(family) > MAX_FAMILY:
                raise ValueError(f"A material family is at most {MAX_FAMILY} characters.")
            _check_finite(body.density_kg_m3, "density_kg_m3")
            if body.density_kg_m3 is not None and body.density_kg_m3 <= 0:
                raise ValueError("density_kg_m3 must be greater than 0.")
            is_new = existing is None
            if existing is None:
                existing = ConceptWorld(variant=variant)
                concept.world_records.append(existing)
            existing.measure = body.measure
            existing.size_m = body.size_m
            existing.mass_kg = body.mass_kg
            existing.shape_hint = body.shape_hint
            existing.restitution = body.restitution
            existing.friction = body.friction
            existing.material_family = family
            existing.density_kg_m3 = body.density_kg_m3
            existing.typical_materials = materials
            existing.usual_colours = colours
            existing.affordances = affordances
            existing.wear_slot = wear_slot
            existing.actions = actions
            existing.states = states
            existing.sound_actions = sound_actions
            existing.basis = body.basis
            existing.source = source
            physical_count += 1
            if not is_new:
                updated += 1
            changed = True

    if parts_path.is_file():
        db.flush()
        table = grammar.parse_csv(parts_path.read_bytes().decode("utf8"))
        grouped: dict[int, list[PartIn]] = {}
        for r in table.rows:
            whole, _, w_created = _resolve_or_create_concept(db, r.get("whole", ""), create_missing=create_missing)
            part, _, p_created = _resolve_or_create_concept(db, r.get("part", ""), create_missing=create_missing)
            if whole is None or part is None:
                skipped.append(f"{r.get('whole', '')}->{r.get('part', '')}")
                continue
            if w_created:
                created += 1
                changed = True
            if p_created:
                created += 1
                changed = True
            raw_count = r.get("count", "").strip()
            count = int(raw_count) if raw_count else None
            joint = _clean_joint(r.get("joint") or None)
            grouped.setdefault(whole.id, []).append(
                PartIn(part_id=part.id, role=r.get("role", ""), count=count, joint=joint)
            )
            parts_count += 1
        for whole_id, items in grouped.items():
            _replace_parts(db, whole_id, items)
            changed = True

    if changed:
        concepts.moved(db)
    if commit:
        db.commit()
    return ImportWorldReport(
        physical=physical_count, parts=parts_count, created=created, updated=updated, skipped=skipped
    )


def _missing_fields(
    c: Concept,
    row: ConceptWorld | None,
    parts: Sequence[PartOut],
    require: Sequence[str],
) -> list[str]:
    missing: list[str] = []
    for field in require:
        if field == "meaning":
            if not c.meaning:
                missing.append(field)
        elif field == "parts":
            if not parts:
                missing.append(field)
        elif row is None:
            missing.append(field)
        else:
            val = getattr(row, field)
            if val is None or val == [] or val == {}:
                missing.append(field)
    return missing


def gaps(
    db: Session,
    *,
    word_list: str | None = None,
    require: Sequence[str] = ("size_m", "mass_kg"),
) -> WorldGapsReport:
    """Report concepts (or physical items on a word list) missing any of the requested world-model fields."""
    from taxonomy import wordlists

    req = list(dict.fromkeys(clean_name(f).replace(" ", "_") for f in require if clean_name(f)))
    if not req:
        raise ValueError("Specify at least one field to require.")
    unknown = [f for f in req if f not in GAP_FIELDS]
    if unknown:
        raise ValueError(f"Unknown world field(s): {', '.join(unknown)}. Expected one of: {', '.join(GAP_FIELDS)}.")

    all_concepts = list(
        db.scalars(select(Concept).where(Concept.merged_into.is_(None)).order_by(Concept.name, Concept.id))
    )
    worlds = {r.concept_id: r for r in db.scalars(select(ConceptWorld).where(ConceptWorld.variant == ""))}
    parts_map = load_parts(db, (c.id for c in all_concepts)) if "parts" in req else {}

    found_gaps: list[WorldGap] = []
    checked = 0
    with_world = 0

    if word_list:
        wl = wordlists.read(db, word_list)
        needs_physical = bool(set(req) & {"size_m", "mass_kg", "measure"})
        by_meaning: dict[str, Concept] = {}
        for c in all_concepts:
            if c.meaning:
                by_meaning.setdefault(c.meaning, c)
        by_name: dict[str, Concept] = {}
        for c in all_concepts:
            for nm in (c.heading, c.name, c.plural):
                key = clean_name(nm)
                if key:
                    by_name.setdefault(key, c)
        by_id = {c.id: c for c in all_concepts}
        for cid, text in db.execute(
            select(ConceptName.concept_id, ConceptName.text).where(
                ConceptName.source.not_in(("keyword", "merged-word"))
            )
        ):
            target = by_id.get(cid)
            if target is not None:
                by_name.setdefault(clean_name(text), target)

        seen_ids: set[int] = set()
        for item in wl.items:
            if needs_physical and item.fields.get("group", "") in NON_PHYSICAL_GROUPS:
                continue
            concept = (by_meaning.get(item.meaning) if item.meaning else None) or by_name.get(clean_name(item.label))
            if concept is None:
                checked += 1
                found_gaps.append(WorldGap(concept_id=0, name=item.label, missing=["concept"]))
                continue
            if concept.id in seen_ids:
                continue
            seen_ids.add(concept.id)
            checked += 1
            row = worlds.get(concept.id)
            if row is not None:
                with_world += 1
            missing = _missing_fields(concept, row, parts_map.get(concept.id, ()), req)
            if missing:
                found_gaps.append(WorldGap(concept_id=concept.id, name=concept.name, missing=missing))
    else:
        for concept in all_concepts:
            row = worlds.get(concept.id)
            if row is not None and row.material_family is not None:
                continue
            checked += 1
            if row is not None:
                with_world += 1
            missing = _missing_fields(concept, row, parts_map.get(concept.id, ()), req)
            if missing:
                found_gaps.append(WorldGap(concept_id=concept.id, name=concept.name, missing=missing))

    return WorldGapsReport(
        word_list=word_list,
        required=req,
        checked=checked,
        complete=checked - len(found_gaps),
        with_world=with_world,
        gaps=found_gaps,
    )
