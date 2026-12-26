"""Concept-level physical and behavioural world facts: typical dimensions, mass, shape and surface hints, typical
materials, affordances, structural parts and canonical sound actions.

Kept strictly at the *concept* level (true of the kind of thing, with `basis` and `source` keeping typical defaults
apart from measurements and `None` preserving unknowns). Asset-specific facts (what a drawing visually shows, a GLB's
actual joints) stay in strata-etch; live scene-instance state stays in runtime apps such as strata-game and Flashtap."""

import math
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Literal, TypedDict

from pydantic import Field
from sqlalchemy import delete as sql_delete
from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.assets.names import clean_name, parse_tags
from strata_python.contracts import ApiModel
from strata_python.files import write_bytes_atomic

from taxonomy import grammar
from taxonomy.models import Concept, ConceptPart, ConceptWorld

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
SOUND_EVENTS: tuple[str, ...] = ("vocal", "impact", "move", "use", "ambient")
BASES: tuple[str, ...] = ("measured", "typical", "estimate")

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


class PartIn(ApiModel):
    """A part relationship to attach to a concept's default world record."""

    part_id: int
    role: str = Field("", max_length=MAX_ROLE)
    count: int | None = None


class WorldFactsOut(ApiModel):
    """World facts for one concept (and optional variant)."""

    variant: str = ""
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
    sound_actions: dict[str, str] = Field(default_factory=dict[str, str])
    parts: list[PartOut] = Field(default_factory=list[PartOut])
    basis: str = "typical"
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
) -> tuple[list[str], list[str], str | None, list[str], dict[str, str], str]:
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
    return materials, affordances, wear_slot, actions, sound_actions, source


def to_out(row: ConceptWorld, parts: Sequence[PartOut] = ()) -> WorldFactsOut:
    return WorldFactsOut(
        variant=row.variant,
        measure=row.measure,
        size_m=row.size_m,
        mass_kg=row.mass_kg,
        shape_hint=row.shape_hint,
        restitution=row.restitution,
        friction=row.friction,
        material_family=row.material_family,
        density_kg_m3=row.density_kg_m3,
        typical_materials=list(row.typical_materials),
        usual_colours=list(row.usual_colours or []),
        affordances=list(row.affordances),
        wear_slot=row.wear_slot,
        actions=list(row.actions or []),
        sound_actions=dict(row.sound_actions),
        parts=list(parts) if row.variant == "" else [],
        basis=row.basis,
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
            PartOut(concept_id=r.part_id, name=names.get(r.part_id, ""), role=r.role, count=r.count)
        )
    return out


def list_for(db: Session, concept_id: int) -> list[WorldFactsOut]:
    from taxonomy import concepts

    c = concepts.get(db, concept_id)
    rows = list(db.scalars(select(ConceptWorld).where(ConceptWorld.concept_id == c.id).order_by(ConceptWorld.variant)))
    parts = load_parts(db, [c.id]).get(c.id, [])
    return [to_out(r, parts if r.variant == "" else ()) for r in rows]


def _replace_parts(db: Session, whole_id: int, items: Sequence[PartIn]) -> None:
    from taxonomy import concepts

    resolved: dict[tuple[int, str], int | None] = {}
    for item in items:
        part = concepts.get(db, item.part_id)
        if part.id == whole_id:
            raise ValueError("A concept cannot list itself as a part.")
        if item.count is not None and item.count < 1:
            raise ValueError("Part count must be at least 1.")
        role = clean_name(item.role)
        if len(role) > MAX_ROLE:
            raise ValueError(f"Part role is at most {MAX_ROLE} characters.")
        resolved[(part.id, role)] = item.count
    db.execute(sql_delete(ConceptPart).where(ConceptPart.whole_id == whole_id))
    for (part_id, role), count in sorted(resolved.items()):
        db.add(ConceptPart(whole_id=whole_id, part_id=part_id, role=role, count=count))


def put(db: Session, concept_id: int, body: WorldFactsIn, *, variant: str = "") -> WorldFactsOut:
    """Create or replace world facts for `(concept_id, variant)` and bump the concept book revision."""
    from taxonomy import concepts

    concepts.lock(db)
    c = concepts.live(db, concept_id)
    clean_variant = _clean_variant(variant)
    materials, affordances, wear_slot, actions, sound_actions, source = _validate(body, clean_variant)
    colours = list(dict.fromkeys(t for c in body.usual_colours if (t := clean_name(c))))
    if any(len(c) > MAX_COLOUR for c in colours):
        raise ValueError(f"A colour is at most {MAX_COLOUR} characters.")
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
            db.delete(rel)
        elif rel.count is None or rel.count == surviving.count:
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


_PartSpec = tuple[str, str, int | None]  # (part concept name, role, count)


class _BasicSpec(TypedDict, total=False):
    typical_materials: tuple[str, ...]
    affordances: tuple[str, ...]
    wear_slot: str
    actions: tuple[str, ...]
    sound_actions: dict[str, str]
    parts: tuple[_PartSpec, ...]


# Curated everyday affordances, wear slots, natural actions, canonical sound actions and structural parts
# for common animals, characters and props. Kept strictly non-destructive in `seed_basics()`.
BASIC_WORLD_FACTS: Mapping[str, _BasicSpec] = {
    "bear": {
        "affordances": ("living",),
        "actions": ("walk", "jump", "dance", "sleep", "sit", "eat", "drop", "wear", "ride"),
        "sound_actions": {"vocal": "growl", "move": "walk"},
        "parts": (
            ("head", "body", 1),
            ("eye", "sense", 2),
            ("mouth", "face", 1),
            ("paw", "limb", 4),
            ("foot", "support", 2),
        ),
    },
    "frog": {
        "affordances": ("living", "holdable"),
        "actions": ("walk", "jump", "swim", "dance", "sleep", "sit", "eat", "drop", "wear"),
        "sound_actions": {"vocal": "croak", "move": "jump"},
        "parts": (("head", "body", 1), ("eye", "sense", 2), ("mouth", "face", 1), ("foot", "support", 2)),
    },
    "duck": {
        "affordances": ("living", "holdable"),
        "actions": ("walk", "jump", "swim", "fly", "dance", "sleep", "sit", "eat", "drop", "wear"),
        "sound_actions": {"vocal": "quack", "move": "flap"},
        "parts": (
            ("head", "body", 1),
            ("eye", "sense", 2),
            ("beak", "face", 1),
            ("wing", "limb", 2),
            ("foot", "support", 2),
        ),
    },
    "cat": {
        "affordances": ("living", "holdable"),
        "actions": ("walk", "jump", "dance", "sleep", "sit", "eat", "drop", "wear"),
        "sound_actions": {"vocal": "meow", "move": "walk"},
        "parts": (
            ("head", "body", 1),
            ("eye", "sense", 2),
            ("mouth", "face", 1),
            ("paw", "limb", 4),
            ("tail", "balance", 1),
        ),
    },
    "dog": {
        "affordances": ("living",),
        "actions": ("walk", "jump", "swim", "dance", "sleep", "sit", "eat", "drop", "wear"),
        "sound_actions": {"vocal": "bark", "move": "walk"},
        "parts": (
            ("head", "body", 1),
            ("eye", "sense", 2),
            ("mouth", "face", 1),
            ("paw", "limb", 4),
            ("tail", "balance", 1),
        ),
    },
    "elephant": {
        "affordances": ("living", "rideable"),
        "actions": ("walk", "dance", "sleep", "sit", "eat", "drop", "wear"),
        "sound_actions": {"vocal": "call", "move": "thud"},
        "parts": (
            ("head", "body", 1),
            ("eye", "sense", 2),
            ("trunk", "limb", 1),
            ("leg", "support", 4),
            ("ear", "sense", 2),
        ),
    },
    "rabbit": {
        "affordances": ("living", "holdable"),
        "actions": ("walk", "jump", "dance", "sleep", "sit", "eat", "drop", "wear"),
        "sound_actions": {"vocal": "squeak", "move": "jump"},
        "parts": (("head", "body", 1), ("eye", "sense", 2), ("ear", "sense", 2), ("paw", "limb", 4)),
    },
    "owl": {
        "affordances": ("living",),
        "actions": ("fly", "sleep", "sit", "eat", "sing"),
        "sound_actions": {"vocal": "hoot", "move": "flap"},
        "parts": (("head", "body", 1), ("eye", "sense", 2), ("beak", "face", 1), ("wing", "limb", 2)),
    },
    "pig": {
        "affordances": ("living",),
        "actions": ("walk", "jump", "dance", "sleep", "sit", "eat"),
        "sound_actions": {"vocal": "oink", "move": "walk"},
        "parts": (("head", "body", 1), ("eye", "sense", 2), ("leg", "support", 4), ("tail", "balance", 1)),
    },
    "sheep": {
        "affordances": ("living",),
        "actions": ("walk", "jump", "sleep", "sit", "eat"),
        "sound_actions": {"vocal": "bleat", "move": "walk"},
        "parts": (("head", "body", 1), ("eye", "sense", 2), ("leg", "support", 4)),
    },
    "cow": {
        "affordances": ("living",),
        "actions": ("walk", "sleep", "sit", "eat"),
        "sound_actions": {"vocal": "moo", "move": "walk"},
        "parts": (("head", "body", 1), ("eye", "sense", 2), ("leg", "support", 4), ("tail", "balance", 1)),
    },
    "lion": {
        "affordances": ("living",),
        "actions": ("walk", "jump", "sleep", "sit", "eat"),
        "sound_actions": {"vocal": "roar", "move": "walk"},
        "parts": (("head", "body", 1), ("eye", "sense", 2), ("paw", "limb", 4), ("tail", "balance", 1)),
    },
    "mouse": {
        "affordances": ("living", "holdable"),
        "actions": ("walk", "jump", "sleep", "sit", "eat"),
        "sound_actions": {"vocal": "squeak", "move": "walk"},
        "parts": (("head", "body", 1), ("eye", "sense", 2), ("ear", "sense", 2), ("tail", "balance", 1)),
    },
    # Notably omits "eat": a robot has no mouth/digestive system, which games can show literally.
    "robot": {
        "typical_materials": ("metal",),
        "affordances": (),
        "actions": ("walk", "jump", "dance", "sleep", "sit", "sing", "drop", "wear", "ride"),
        "sound_actions": {"vocal": "beep", "move": "whir", "impact": "thud"},
        "parts": (("head", "body", 1), ("eye", "sense", 2), ("hand", "limb", 2), ("foot", "support", 2)),
    },
    "pirate": {
        "affordances": ("living",),
        "actions": ("walk", "jump", "dance", "sleep", "sit", "sing", "eat", "drop", "wear", "ride"),
        "sound_actions": {"vocal": "laugh", "move": "walk"},
        "parts": (
            ("head", "body", 1),
            ("eye", "sense", 2),
            ("mouth", "face", 1),
            ("hand", "limb", 2),
            ("foot", "support", 2),
        ),
    },
    "queen": {
        "affordances": ("living",),
        "actions": ("walk", "jump", "dance", "sleep", "sit", "sing", "eat", "drop", "wear", "ride"),
        "sound_actions": {"vocal": "sing", "move": "walk"},
        "parts": (
            ("head", "body", 1),
            ("eye", "sense", 2),
            ("mouth", "face", 1),
            ("hand", "limb", 2),
            ("foot", "support", 2),
        ),
    },
    "king": {
        "affordances": ("living",),
        "actions": ("walk", "jump", "dance", "sleep", "sit", "sing", "eat", "drop", "wear", "ride"),
        "sound_actions": {"vocal": "laugh", "move": "walk"},
        "parts": (
            ("head", "body", 1),
            ("eye", "sense", 2),
            ("mouth", "face", 1),
            ("hand", "limb", 2),
            ("foot", "support", 2),
        ),
    },
    "top hat": {
        "typical_materials": ("fabric",),
        "affordances": ("wearable", "holdable"),
        "wear_slot": "head",
        "actions": (),
        "sound_actions": {"impact": "thud"},
    },
    "crown": {
        "typical_materials": ("metal",),
        "affordances": ("wearable", "holdable"),
        "wear_slot": "head",
        "actions": (),
        "sound_actions": {"impact": "clink"},
    },
    "glasses": {
        "typical_materials": ("glass", "plastic"),
        "affordances": ("wearable", "holdable"),
        "wear_slot": "eyes",
        "actions": (),
        "sound_actions": {"impact": "clink"},
    },
    "scarf": {
        "typical_materials": ("wool",),
        "affordances": ("wearable", "holdable"),
        "wear_slot": "neck",
        "actions": (),
        "sound_actions": {"move": "rustle"},
    },
    "umbrella": {
        "typical_materials": ("fabric", "metal"),
        "affordances": ("holdable", "openable", "tool"),
        "wear_slot": "hands",
        "actions": (),
        "sound_actions": {"use": "open", "impact": "thud"},
    },
    "shortcake": {
        "typical_materials": (),
        "affordances": ("edible", "holdable"),
        "actions": (),
        "sound_actions": {"impact": "squish", "use": "chew"},
    },
    "apple": {
        "typical_materials": (),
        "affordances": ("edible", "holdable", "rollable"),
        "actions": (),
        "sound_actions": {"impact": "pop", "use": "crunch"},
    },
    "banana": {
        "typical_materials": (),
        "affordances": ("edible", "holdable"),
        "actions": (),
        "sound_actions": {"impact": "squish", "use": "chew"},
    },
    "balloon": {
        "typical_materials": ("rubber",),
        "affordances": ("holdable", "rollable"),
        "actions": (),
        "sound_actions": {"impact": "pop"},
    },
    "chair": {
        "typical_materials": ("wood",),
        "affordances": ("support_surface",),
        "actions": (),
        "sound_actions": {"impact": "break"},
        "parts": (("leg", "support", 4),),
    },
    "table": {
        "typical_materials": ("wood",),
        "affordances": ("support_surface", "immovable"),
        "actions": (),
        "sound_actions": {"impact": "knock"},
        "parts": (("leg", "support", 4),),
    },
    "bicycle": {
        "typical_materials": ("metal", "rubber"),
        "affordances": ("rideable", "rollable"),
        "actions": (),
        "sound_actions": {"use": "bell"},
    },
    "drum": {
        "typical_materials": ("wood", "leather"),
        "affordances": ("holdable", "tool"),
        "actions": (),
        "sound_actions": {"use": "drum", "impact": "drum"},
    },
    "open book": {
        "typical_materials": ("cardboard",),
        "affordances": ("holdable", "openable", "support_surface"),
        "actions": (),
        "sound_actions": {"move": "rustle", "impact": "thud"},
    },
    "ball": {
        "typical_materials": ("rubber",),
        "affordances": ("holdable", "rollable"),
        "actions": (),
        "sound_actions": {"impact": "bounce"},
    },
}


def _merge_parts(db: Session, whole_id: int, part_specs: Sequence[_PartSpec]) -> int:
    from taxonomy import concepts

    existing = {(r.part_id, r.role) for r in db.scalars(select(ConceptPart).where(ConceptPart.whole_id == whole_id))}
    added = 0
    for part_name, role, count in part_specs:
        found = concepts.named(db, part_name, strict=False)
        if found is None or found[0].id == whole_id:
            continue
        key = (found[0].id, clean_name(role))
        if key in existing:
            continue
        db.add(ConceptPart(whole_id=whole_id, part_id=key[0], role=key[1], count=count))
        existing.add(key)
        added += 1
    return added


def seed_basics(db: Session, *, source: str = "curated basics") -> SeedBasicsReport:
    """Non-destructively seed curated affordances, wear slots, actions, materials, sounds and parts onto existing
    concepts. Preserves `measured` records and never overwrites recorded dimensions, masses or existing sound cues."""
    from taxonomy import concepts

    concepts.lock(db)
    matched = updated = parts_added = 0
    skipped: list[str] = []
    changed = False
    clean_source = source.strip()[:MAX_SOURCE]

    for name, spec in BASIC_WORLD_FACTS.items():
        found = concepts.named(db, name, strict=False)
        if found is None:
            skipped.append(name)
            continue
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
        new_materials = sorted({*row.typical_materials, *spec.get("typical_materials", ())})
        new_aff = sorted({*row.affordances, *spec.get("affordances", ())})
        new_actions: list[str] = sorted({*(row.actions or []), *spec.get("actions", ())})
        new_sounds = dict(row.sound_actions)
        for event, action in spec.get("sound_actions", {}).items():
            new_sounds.setdefault(event, action)
        raw_wear = spec.get("wear_slot")
        new_wear = row.wear_slot if row.wear_slot is not None else raw_wear
        new_source = row.source or clean_source

        before = (
            list(row.typical_materials),
            list(row.affordances),
            row.wear_slot,
            list(row.actions or []),
            dict(row.sound_actions),
            row.source,
        )
        after = (new_materials, new_aff, new_wear, new_actions, new_sounds, new_source)
        row_changed = is_new or before != after
        if row_changed:
            row.typical_materials = new_materials
            row.affordances = new_aff
            row.wear_slot = new_wear
            row.actions = new_actions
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


def _fmt_num(value: float | None) -> str:
    return "" if value is None else f"{value:g}"


def _fmt_sounds(actions: Mapping[str, str]) -> str:
    return "|".join(f"{k}={actions[k]}" for k in sorted(actions))


def export_world(db: Session, checkout_folder: str | Path) -> tuple[int, int]:
    """Write deterministic `data/world/physical.csv` and `data/world/parts.csv` into a taxonomies checkout folder."""
    root = Path(checkout_folder)
    if not (root / "domains").is_dir():
        raise ValueError(f"{root} is not a checkout of the taxonomies repository: it has no domains folder.")
    out_dir = root / "data" / "world"
    out_dir.mkdir(parents=True, exist_ok=True)

    concept_names = {int(cid): str(cname) for cid, cname in db.execute(select(Concept.id, Concept.name))}
    physical_cols = [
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
        "sound_actions",
        "basis",
        "source",
    ]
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
                "sound_actions": _fmt_sounds(r.sound_actions),
                "basis": r.basis,
                "source": r.source,
            }
            for r in db.scalars(select(ConceptWorld))
            if r.concept_id in concept_names
        ),
        key=lambda r: (r["concept"], r["variant"]),
    )
    parts_cols = ["whole", "part", "role", "count"]
    parts_rows = sorted(
        (
            {
                "whole": concept_names[p.whole_id],
                "part": concept_names[p.part_id],
                "role": p.role,
                "count": "" if p.count is None else str(p.count),
            }
            for p in db.scalars(select(ConceptPart))
            if p.whole_id in concept_names and p.part_id in concept_names
        ),
        key=lambda r: (r["whole"], r["role"], r["part"]),
    )
    write_bytes_atomic(
        out_dir / "physical.csv",
        grammar.render_csv(grammar.Table(columns=physical_cols, newline="\n", rows=physical_rows)).encode("utf8"),
    )
    write_bytes_atomic(
        out_dir / "parts.csv",
        grammar.render_csv(grammar.Table(columns=parts_cols, newline="\n", rows=parts_rows)).encode("utf8"),
    )
    return len(physical_rows), len(parts_rows)
