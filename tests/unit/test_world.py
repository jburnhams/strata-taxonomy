"""Tests for concept-level world facts (`world.py`), API routes, CLI seeding/export and merge migration."""

import csv
import math
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sample_checkout import write_meanings
from sqlalchemy.orm import Session

from taxonomy import checkout, cli, concepts, world


@pytest.fixture
def held(db_session: Session, repo: Path) -> Session:
    write_meanings(repo)
    checkout.import_checkout(db_session, repo)
    return db_session


def test_put_list_delete_and_book_inclusion(held: Session):
    table = concepts.ensure(held, concepts.NewConcept(name="table", category="furniture")).concept
    leg = concepts.ensure(held, concepts.NewConcept(name="leg", category="furniture")).concept
    before = concepts.version(held)

    saved = world.put(
        held,
        table.id,
        world.WorldFactsIn(
            measure="h",
            size_m=0.75,
            mass_kg=18.0,
            shape_hint="compound",
            restitution=0.1,
            friction=0.6,
            typical_materials=["Wood", "wood", " metal "],
            affordances=["support surface", "holdable", "immovable"],
            wear_slot="hands",
            actions=["Walk", "jump", "jump"],
            sound_actions={"impact": "knock"},
            parts=[world.PartIn(part_id=leg.id, role="support", count=4)],
            basis="measured",
            source="tape measure",
        ),
    )
    assert saved.variant == ""
    assert saved.typical_materials == ["metal", "wood"]
    assert saved.affordances == ["holdable", "immovable", "support_surface"]
    assert saved.wear_slot == "hands"
    assert saved.actions == ["jump", "walk"]
    assert saved.sound_actions == {"impact": "knock"}
    assert [(p.concept_id, p.name, p.role, p.count) for p in saved.parts] == [(leg.id, "leg", "support", 4)]
    assert concepts.version(held) > before

    override = world.put(
        held,
        table.id,
        world.WorldFactsIn(measure="h", size_m=0.45, mass_kg=6.0, basis="typical", source="coffee variant"),
        variant="coffee",
    )
    assert override.variant == "coffee"
    assert override.parts == []

    # Preserving existing parts when `parts=None`
    updated = world.put(
        held,
        table.id,
        world.WorldFactsIn(measure="h", size_m=0.76, mass_kg=18.0, basis="measured", source="tape measure"),
    )
    assert len(updated.parts) == 1
    assert [r.variant for r in world.list_for(held, table.id)] == ["", "coffee"]

    detail = concepts.one(held, table.id)
    assert detail.world is not None
    assert detail.world.size_m == 0.76
    assert detail.world_variants["coffee"].size_m == 0.45

    book_map = {c.id: c for c in concepts.book(held).concepts}
    assert book_map[table.id].world is not None
    assert book_map[table.id].world.parts[0].name == "leg"
    assert book_map[table.id].world_variants["coffee"].size_m == 0.45

    world.delete(held, table.id, variant="coffee")
    assert [r.variant for r in world.list_for(held, table.id)] == [""]

    world.delete(held, table.id)
    assert world.list_for(held, table.id) == []
    with pytest.raises(KeyError, match="no world facts"):
        world.delete(held, table.id)


@pytest.mark.parametrize(
    ("body", "variant", "match"),
    [
        (world.WorldFactsIn(measure="w"), "", "measure"),
        (world.WorldFactsIn(size_m=0.0), "", "size_m"),
        (world.WorldFactsIn(size_m=math.nan), "", "finite"),
        (world.WorldFactsIn(mass_kg=-1.0), "", "mass_kg"),
        (world.WorldFactsIn(shape_hint="pyramid"), "", "shape_hint"),
        (world.WorldFactsIn(restitution=1.5), "", "restitution"),
        (world.WorldFactsIn(friction=-0.1), "", "friction"),
        (world.WorldFactsIn(basis="guess"), "", "basis"),
        (world.WorldFactsIn(source="x" * 201), "", "source"),
        (world.WorldFactsIn(typical_materials=["x" * 61]), "", "Material"),
        (world.WorldFactsIn(affordances=["fly"]), "", "affordance"),
        (world.WorldFactsIn(wear_slot="nose"), "", "wear_slot"),
        (world.WorldFactsIn(actions=["x" * 61]), "", "Action"),
        (world.WorldFactsIn(states=["melting"]), "", "state"),
        (world.WorldFactsIn(usual_colours=["ultraviolet"]), "", "usual_colours"),
        (world.WorldFactsIn(sound_actions={"bark": "woof"}), "", "sound event"),
        (world.WorldFactsIn(sound_actions={"vocal": ""}), "", "sound action"),
        (world.WorldFactsIn(parts=[]), "small", "default concept record"),
    ],
)
def test_validation_refuses_bad_world_facts(held: Session, body: world.WorldFactsIn, variant: str, match: str):
    box = concepts.ensure(held, concepts.NewConcept(name="box")).concept
    with pytest.raises(ValueError, match=match):
        world.put(held, box.id, body, variant=variant)


def test_part_validation_and_long_variant(held: Session):
    box = concepts.ensure(held, concepts.NewConcept(name="box")).concept
    lid = concepts.ensure(held, concepts.NewConcept(name="lid")).concept
    with pytest.raises(ValueError, match="itself"):
        world.put(held, box.id, world.WorldFactsIn(parts=[world.PartIn(part_id=box.id)]))
    with pytest.raises(ValueError, match="at least 1"):
        world.put(held, box.id, world.WorldFactsIn(parts=[world.PartIn(part_id=lid.id, count=0)]))
    with pytest.raises(ValueError, match="variant"):
        world.put(held, box.id, world.WorldFactsIn(), variant="v" * 61)
    with pytest.raises(ValueError, match="role"):
        world.put(held, box.id, world.WorldFactsIn(parts=[world.PartIn(part_id=lid.id, role="r" * 41)]))
    with pytest.raises(ValueError, match="joint"):
        world.put(held, box.id, world.WorldFactsIn(parts=[world.PartIn(part_id=lid.id, joint="weld")]))


def test_merge_migrates_world_records_and_parts(held: Session):
    a = concepts.ensure(held, concepts.NewConcept(name="sofa")).concept
    b = concepts.ensure(held, concepts.NewConcept(name="couch")).concept
    leg = concepts.ensure(held, concepts.NewConcept(name="leg")).concept
    cushion = concepts.ensure(held, concepts.NewConcept(name="cushion")).concept
    dup_leg = concepts.ensure(held, concepts.NewConcept(name="table leg")).concept

    world.put(
        held,
        a.id,
        world.WorldFactsIn(
            measure="l",
            size_m=2.0,
            mass_kg=60.0,
            parts=[world.PartIn(part_id=leg.id, role="support", count=4)],
        ),
    )
    world.put(
        held,
        b.id,
        world.WorldFactsIn(
            measure="l",
            size_m=1.8,
            mass_kg=50.0,
            parts=[
                world.PartIn(part_id=leg.id, role="support", count=4),
                world.PartIn(part_id=cushion.id, role="seat", count=3),
                world.PartIn(part_id=a.id, role="loop"),  # becomes a self-loop after merge and is dropped
            ],
        ),
    )
    world.put(held, dup_leg.id, world.WorldFactsIn(measure="h", size_m=0.7, mass_kg=2.0))
    # Merging b into a moves b's default world record onto variant "two-seater" and keeps non-duplicate parts.
    world.put(held, b.id, world.WorldFactsIn(measure="l", size_m=1.6, mass_kg=45.0), variant="small")
    world.put(held, a.id, world.WorldFactsIn(measure="l", size_m=1.5, mass_kg=40.0), variant="small")

    merged = concepts.merge(held, a.id, b.id, ["two-seater"])
    assert merged.world is not None
    assert merged.world.size_m == 2.0
    assert merged.world_variants["two-seater"].size_m == 1.8
    assert merged.world_variants["small"].size_m == 1.5
    assert merged.world_variants["small two-seater"].size_m == 1.6
    assert {(p.name, p.role) for p in merged.world.parts} == {("leg", "support"), ("cushion", "seat")}

    # Delayed PUT/DELETE on a merged concept ID is rejected; GET still follows the merge.
    with pytest.raises(ValueError, match="was merged into"):
        world.put(held, b.id, world.WorldFactsIn(measure="l", size_m=9.0))
    with pytest.raises(ValueError, match="was merged into"):
        world.delete(held, b.id)
    assert world.list_for(held, b.id)[0].size_m == 2.0

    # Merge a part referenced by another concept.
    concepts.merge(held, leg.id, dup_leg.id, ["oak"])
    assert concepts.one(held, a.id).world is not None


def test_merge_scopes_tagged_default_and_preserves_conflicts(held: Session):
    # Tagged merge into a target with no default scopes source default onto the tag variant.
    dog = concepts.ensure(held, concepts.NewConcept(name="dog")).concept
    pug = concepts.ensure(held, concepts.NewConcept(name="pug")).concept
    world.put(held, pug.id, world.WorldFactsIn(measure="h", size_m=0.35, mass_kg=8.0))
    dog_merged = concepts.merge(held, dog.id, pug.id, ["pug"])
    assert dog_merged.world is None
    assert dog_merged.world_variants["pug"].size_m == 0.35

    # Untagged merge with non-conflicting blanks fills missing fields and unions lists.
    wheel = concepts.ensure(held, concepts.NewConcept(name="wheel")).concept
    keep = concepts.ensure(held, concepts.NewConcept(name="wagon")).concept
    fill = concepts.ensure(held, concepts.NewConcept(name="cart")).concept
    world.put(
        held,
        keep.id,
        world.WorldFactsIn(
            measure="l",
            size_m=1.2,
            typical_materials=["wood"],
            sound_actions={"move": "creak"},
            parts=[world.PartIn(part_id=wheel.id, role="rim", count=None)],
        ),
    )
    world.put(
        held,
        fill.id,
        world.WorldFactsIn(
            mass_kg=25.0,
            typical_materials=["iron"],
            affordances=["rollable"],
            wear_slot="body",
            actions=["roll"],
            sound_actions={"impact": "thud"},
            source="catalogue",
            parts=[world.PartIn(part_id=wheel.id, role="rim", count=4)],
        ),
    )
    after_fill = concepts.merge(held, keep.id, fill.id)
    assert after_fill.world is not None
    assert after_fill.world.size_m == 1.2
    assert after_fill.world.mass_kg == 25.0
    assert after_fill.world.typical_materials == ["iron", "wood"]
    assert after_fill.world.affordances == ["rollable"]
    assert after_fill.world.wear_slot == "body"
    assert after_fill.world.actions == ["roll"]
    assert after_fill.world.sound_actions == {"move": "creak", "impact": "thud"}
    assert after_fill.world.source == "catalogue"
    assert [(p.name, p.role, p.count) for p in after_fill.world.parts] == [("wheel", "rim", 4)]

    # Untagged merge with conflicting facts and conflicting part counts preserves both records.
    other = concepts.ensure(held, concepts.NewConcept(name="barrow")).concept
    long_var = "v" * 58
    world.put(held, keep.id, world.WorldFactsIn(measure="l", size_m=1.5), variant=long_var)
    world.put(
        held,
        other.id,
        world.WorldFactsIn(
            measure="l",
            size_m=2.1,
            sound_actions={"move": "rattle"},
            parts=[world.PartIn(part_id=wheel.id, role="rim", count=2)],
        ),
    )
    world.put(held, other.id, world.WorldFactsIn(measure="l", size_m=0.9), variant=long_var)
    after_conflict = concepts.merge(held, keep.id, other.id)
    assert after_conflict.world is not None
    assert after_conflict.world.size_m == 1.2
    assert after_conflict.world_variants["barrow"].size_m == 2.1
    assert any(v.size_m == 0.9 for v in after_conflict.world_variants.values())
    assert sorted(p.count for p in after_conflict.world.parts if p.count is not None) == [2, 4]


def test_parse_sizes_validates_variant_and_preserves_resolved_tags(held: Session):
    with pytest.raises(ValueError, match="at most 60"):
        world.parse_sizes_text(f"h 0.5 1 = dog|{'a' * 61}")

    fox = concepts.ensure(held, concepts.NewConcept(name="fox")).concept
    concepts.add_name(held, fox.id, concepts.Name(text="fox head", tags="head"))
    world.put(held, fox.id, world.WorldFactsIn(measure="h", size_m=0.5, mass_kg=7.0))
    report = world.seed_sizes(held, "h 0.25 1 = fox head\n", source="etch-sizes")
    assert report.matched == 1
    refreshed = concepts.one(held, fox.id)
    assert refreshed.world is not None
    assert refreshed.world.size_m == 0.5
    assert refreshed.world_variants["head"].size_m == 0.25


def test_parse_and_seed_sizes_and_export(held: Session, repo: Path):
    sample = """
# comment
l 1.5 0.5 = flag:*
h 0.6 25 = dog; guide dog
h 0.35 8 = dog|pug
d 0.22 0.45 = ball
h 5.0 0 = house
"""
    parsed = world.parse_sizes_text(sample)
    assert ("dog", "", "h", 0.6, 25.0) in parsed
    assert ("dog", "pug", "h", 0.35, 8.0) in parsed
    assert all("*" not in row[0] for row in parsed)

    with pytest.raises(ValueError, match=r"sizes\.txt"):
        world.parse_sizes_text("bad line")
    with pytest.raises(ValueError, match=r"sizes\.txt"):
        world.parse_sizes_text("h 1 = dog")
    with pytest.raises(ValueError, match=r"sizes\.txt"):
        world.parse_sizes_text("w 1 1 = dog")

    concepts.ensure(held, concepts.NewConcept(name="dog"))
    concepts.ensure(held, concepts.NewConcept(name="ball"))
    ball = concepts.ensure(held, concepts.NewConcept(name="ball")).concept
    world.put(held, ball.id, world.WorldFactsIn(measure="d", size_m=0.24, mass_kg=0.41, basis="measured", source="lab"))

    first = world.seed_sizes(held, sample, source="etch-sizes", create_missing=False)
    assert (first.matched, first.created, first.updated) == (3, 0, 0)
    assert "house" in first.skipped

    second = world.seed_sizes(held, sample, source="etch-sizes", create_missing=True)
    assert second.created == 2  # guide dog, house
    assert second.skipped == []

    dog = concepts.ensure(held, concepts.NewConcept(name="dog")).concept
    assert dog.world is not None
    assert (dog.world.size_m, dog.world.mass_kg) == (0.6, 25.0)
    assert dog.world_variants["pug"].size_m == 0.35
    house = concepts.ensure(held, concepts.NewConcept(name="house")).concept
    assert house.world is not None
    assert "immovable" in house.world.affordances
    # Measured record is preserved.
    assert concepts.one(held, ball.id).world is not None
    assert concepts.one(held, ball.id).world.size_m == 0.24  # type: ignore[union-attr]
    # Fresh spherical object gets sphere hint & bouncy restitution.
    marble_text = "d 0.02 0.01 = marble\n"
    world.seed_sizes(held, marble_text, source="etch-sizes", create_missing=True)
    marble = concepts.ensure(held, concepts.NewConcept(name="marble")).concept
    assert marble.world is not None
    assert marble.world.shape_hint == "sphere"
    assert marble.world.restitution == 0.7

    # Attach a part and verify deterministic export.
    roof = concepts.ensure(held, concepts.NewConcept(name="roof")).concept
    world.put(
        held,
        house.id,
        world.WorldFactsIn(
            measure="h",
            size_m=5.0,
            mass_kg=0.0,
            typical_materials=["brick"],
            affordances=["immovable"],
            sound_actions={"ambient": "creak"},
            parts=[world.PartIn(part_id=roof.id, role="cover", count=1)],
        ),
    )
    physical_n, parts_n = world.export_world(held, repo)
    assert physical_n >= 4
    assert parts_n == 1
    with (repo / "data" / "world" / "physical.csv").open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    house_row = next(r for r in rows if r["concept"] == "house")
    assert house_row["sound_actions"] == "ambient=creak"
    assert house_row["typical_materials"] == "brick"
    with (repo / "data" / "world" / "parts.csv").open(encoding="utf-8", newline="") as f:
        prows = list(csv.DictReader(f))
    assert prows == [{"whole": "house", "part": "roof", "role": "cover", "count": "1", "joint": ""}]

    with pytest.raises(ValueError, match="no domains folder"):
        world.export_world(held, repo / "nonexistent")


def test_http_routes_and_cli(
    client: TestClient, repo: Path, tmp_path: Path, db_env: str, capsys: pytest.CaptureFixture[str]
):
    cid = client.post("/api/v1/concepts", json={"name": "chair", "category": "furniture"}).json()["concept"]["id"]
    assert client.get(f"/api/v1/concepts/{cid}/world").json() == []
    put = client.put(
        f"/api/v1/concepts/{cid}/world",
        json={"measure": "h", "size_m": 0.9, "mass_kg": 5.0, "affordances": ["support_surface"]},
    )
    assert put.status_code == 200
    assert put.json()["size_m"] == 0.9
    assert client.get(f"/api/v1/concepts/{cid}").json()["world"]["mass_kg"] == 5.0
    assert client.get(f"/api/v1/concepts/{cid}/world").json()[0]["affordances"] == ["support_surface"]
    assert client.put(f"/api/v1/concepts/{cid}/world", json={"size_m": -1}).status_code == 400
    assert client.delete(f"/api/v1/concepts/{cid}/world").status_code == 204
    assert client.delete(f"/api/v1/concepts/{cid}/world").status_code == 404

    sizes_file = tmp_path / "sizes.txt"
    sizes_file.write_text("h 0.9 5 = chair\n", encoding="utf-8")
    assert cli.main(["world", "seed-sizes", str(sizes_file), "--source", "test"]) == 0
    assert "seeded sizes: 1 matched" in capsys.readouterr().out
    assert cli.main(["world", "seed-basics", "--source", "test-basics"]) == 0
    assert "seeded basics: 1 matched" in capsys.readouterr().out
    assert cli.main(["world", "export", str(repo)]) == 0
    assert "exported 1 physical records and 0 part links" in capsys.readouterr().out


def test_seed_basics_merges_and_preserves_measured_and_idempotent(held: Session):
    bear = concepts.ensure(held, concepts.NewConcept(name="bear", category="animals")).concept
    head = concepts.ensure(held, concepts.NewConcept(name="head", category="body")).concept
    hat = concepts.ensure(held, concepts.NewConcept(name="top hat", category="clothing")).concept
    robot = concepts.ensure(held, concepts.NewConcept(name="robot", category="toys")).concept
    frog = concepts.ensure(held, concepts.NewConcept(name="frog", category="animals")).concept

    world.put(held, bear.id, world.WorldFactsIn(measure="h", size_m=1.5, mass_kg=130.0, source="etch sizes.txt"))
    world.put(held, frog.id, world.WorldFactsIn(measure="h", size_m=0.08, mass_kg=0.05, basis="measured", source="lab"))

    first = world.seed_basics(held, source="curated basics")
    assert first.matched >= 4
    assert "frog" in first.skipped  # measured record left untouched
    assert first.parts_added >= 1

    bear_w = concepts.one(held, bear.id).world
    assert bear_w is not None
    assert (bear_w.size_m, bear_w.mass_kg) == (1.5, 130.0)
    assert "living" in bear_w.affordances
    assert "eat" in bear_w.actions
    assert bear_w.sound_actions["vocal"] == "growl"
    assert [(p.concept_id, p.name, p.role) for p in bear_w.parts] == [(head.id, "head", "body")]

    hat_w = concepts.one(held, hat.id).world
    assert hat_w is not None
    assert hat_w.wear_slot == "head"
    assert "wearable" in hat_w.affordances
    assert "holdable" in hat_w.affordances

    robot_w = concepts.one(held, robot.id).world
    assert robot_w is not None
    assert "eat" not in robot_w.actions

    # Second run is a clean no-op.
    second = world.seed_basics(held, source="curated basics")
    assert (second.updated, second.parts_added) == (0, 0)


def test_seeds_are_self_consistent():
    from taxonomy import materials

    for name, spec in world.BASIC_WORLD_FACTS.items():
        body = world.WorldFactsIn(
            measure=spec.get("measure"),
            size_m=spec.get("size_m"),
            mass_kg=spec.get("mass_kg"),
            shape_hint=spec.get("shape_hint"),
            restitution=spec.get("restitution"),
            friction=spec.get("friction"),
            typical_materials=list(spec.get("typical_materials", ())),
            usual_colours=list(spec.get("usual_colours", ())),
            affordances=list(spec.get("affordances", ())),
            wear_slot=spec.get("wear_slot"),
            actions=list(spec.get("actions", ())),
            states=list(spec.get("states", ())),
            sound_actions=dict(spec.get("sound_actions", {})),
        )
        world._validate(body, "")
        for _part_name, role, count, joint in spec.get("parts", ()):
            assert len(role) <= world.MAX_ROLE, name
            assert count is None or count >= 1, name
            assert joint is None or joint in world.JOINTS, (name, joint)

    for mat_name, family, density in materials.SEED:
        assert mat_name.strip()
        assert family.strip()
        assert density > 0


def test_world_export_import_round_trip_and_gaps(
    held: Session,
    repo: Path,
    client: TestClient,
    capsys: pytest.CaptureFixture[str],
):
    door = concepts.ensure(held, concepts.NewConcept(name="door", category="buildings")).concept
    handle = concepts.ensure(held, concepts.NewConcept(name="handle", category="buildings")).concept
    concepts.ensure(held, concepts.NewConcept(name="mystery", category="objects"))
    world.put(
        held,
        door.id,
        world.WorldFactsIn(
            measure="h",
            size_m=2.05,
            mass_kg=0.0,
            shape_hint="box",
            typical_materials=["wood"],
            usual_colours=["gray"],  # alias normalises to grey
            affordances=["openable", "immovable"],
            states=["open", "closed", "locked", "unlocked"],
            sound_actions={"use": "creak"},
            parts=[world.PartIn(part_id=handle.id, role="grip", count=1, joint="hinge")],
            basis="typical",
            source="seed",
        ),
    )
    door_out = concepts.one(held, door.id)
    assert door_out.world is not None
    assert door_out.world.usual_colours == ["grey"]
    assert door_out.world.states == ["closed", "locked", "open", "unlocked"]
    assert door_out.world.parts[0].joint == "hinge"

    world.export_world(held, repo)
    first_phys = (repo / "data" / "world" / "physical.csv").read_bytes()
    first_parts = (repo / "data" / "world" / "parts.csv").read_bytes()

    # Round-trip import + export is byte-identical.
    world.import_world(held, repo)
    world.export_world(held, repo)
    assert (repo / "data" / "world" / "physical.csv").read_bytes() == first_phys
    assert (repo / "data" / "world" / "parts.csv").read_bytes() == first_parts

    # Gap checker finds incomplete concepts.
    gap_data = world.gaps(held, require=["size_m", "mass_kg"])
    gap_names = {g.name for g in gap_data.gaps}
    assert "mystery" in gap_names
    assert "door" not in gap_names

    # HTTP route and CLI --strict operate on db_env.
    api_cid = client.post("/api/v1/concepts", json={"name": "mystery", "category": "objects"}).json()["concept"]["id"]
    gap_resp = client.get("/api/v1/world/gaps", params=[("require", "size_m"), ("require", "mass_kg")])
    assert gap_resp.status_code == 200
    assert {g["concept_id"] for g in gap_resp.json()["gaps"]} == {api_cid}
    assert cli.main(["world", "check", "--strict", "--require", "size_m"]) == 1
    assert "missing size_m" in capsys.readouterr().out

    # Complete the remaining records so --strict passes 0.
    client.put(f"/api/v1/concepts/{api_cid}/world", json={"measure": "h", "size_m": 0.5, "mass_kg": 1.0})
    assert cli.main(["world", "check", "--strict", "--json"]) == 0
    assert '"gaps": []' in capsys.readouterr().out

    # Word list check, round-trip import, and error handling.
    assert cli.main(["world", "import", str(repo), "--create-missing"]) == 0
    capsys.readouterr()
    # Non-default world_list check covers word-list resolution, missing concept, and deduplication.
    wl_report = world.gaps(held, word_list="picture-words", require=["size_m", "parts", "meaning"])
    assert wl_report.word_list == "picture-words"
    assert wl_report.checked >= 1
    assert any("concept" in g.missing or "parts" in g.missing for g in wl_report.gaps)
    # Missing files / invalid arguments are rejected clearly.
    with pytest.raises(ValueError, match="no data/world"):
        world.import_world(held, repo / "nonexistent")
    with pytest.raises(ValueError, match="Unknown world field"):
        world.gaps(held, require=["bogus"])
    with pytest.raises(ValueError, match="at least one field"):
        world.gaps(held, require=[])

    # import_world handles missing concepts, measured protection, checkout auto-import and invalid rows.
    fresh = repo / "fresh_world"
    (fresh / "domains").mkdir(parents=True)
    world_dir = fresh / "data" / "world"
    world_dir.mkdir(parents=True)
    (world_dir / "physical.csv").write_text(
        "concept,variant,measure,size_m,mass_kg,shape_hint,restitution,friction,material_family,density_kg_m3,"
        "typical_materials,usual_colours,affordances,wear_slot,actions,states,sound_actions,basis,source\n"
        "ghost,,h,1.2,5.0,,,,,,,,,,,open,use=creak,typical,csv\n"
        "door,,h,3.0,0.0,,,,,,,,,,,open,use=creak,typical,csv\n",
        encoding="utf-8",
    )
    (world_dir / "parts.csv").write_text(
        "whole,part,role,count,joint\nghost,knob,grip,1,hinge\n",
        encoding="utf-8",
    )
    world.put(held, door.id, world.WorldFactsIn(measure="h", size_m=2.05, mass_kg=0.0, basis="measured", source="lab"))
    skipped_rep = world.import_world(held, fresh, create_missing=False, overwrite_measured=False)
    assert "ghost" in skipped_rep.skipped
    assert "door" in skipped_rep.skipped
    assert "ghost->knob" in skipped_rep.skipped
    # Overwrite measured + create missing concepts and parts.
    created_rep = world.import_world(held, fresh, create_missing=True, overwrite_measured=True)
    assert created_rep.created == 2
    assert concepts.one(held, door.id).world is not None
    assert concepts.one(held, door.id).world.size_m == 3.0  # type: ignore[union-attr]
    # Full checkout import picks up data/world automatically.
    checkout.import_checkout(held, repo)
    # Bad CSV entries raise clear ValueErrors.
    (world_dir / "physical.csv").write_text("concept,variant,sound_actions\ndoor,,badpair\n", encoding="utf-8")
    with pytest.raises(ValueError, match="event=action"):
        world.import_world(held, fresh, overwrite_measured=True)
    (world_dir / "physical.csv").write_text("concept,variant,density_kg_m3\ndoor,,0\n", encoding="utf-8")
    with pytest.raises(ValueError, match="density_kg_m3"):
        world.import_world(held, fresh, overwrite_measured=True)
    (world_dir / "physical.csv").write_text(f"concept,variant,material_family\ndoor,,{'f' * 41}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="material family"):
        world.import_world(held, fresh, overwrite_measured=True)
    (world_dir / "physical.csv").write_text("concept,size_m\n,9\n", encoding="utf-8")
    with pytest.raises(ValueError, match="cannot be blank"):
        world.import_world(held, fresh, overwrite_measured=True)
    # Alias resolution preserves tags as the world variant rather than overwriting the default record.
    fox = concepts.ensure(held, concepts.NewConcept(name="fox")).concept
    concepts.add_name(held, fox.id, concepts.Name(text="fox head", tags="head"))
    world.put(held, fox.id, world.WorldFactsIn(measure="h", size_m=0.5, mass_kg=7.0))
    (world_dir / "physical.csv").write_text("concept,size_m\nfox head,0.25\n", encoding="utf-8")
    (world_dir / "parts.csv").write_text("whole,part,role,count,joint\n", encoding="utf-8")
    world.import_world(held, fresh)
    fox_out = concepts.one(held, fox.id)
    assert fox_out.world is not None
    assert fox_out.world.size_m == 0.5
    assert fox_out.world_variants["head"].size_m == 0.25

    # WordNet kind_of hypernym resolution on ConceptOut.
    from taxonomy.models import File, Meaning

    meanings_file = held.query(File).filter(File.path == "data/meanings/meanings.csv").one()
    meanings_file.meanings.append(
        Meaning(
            position=900,
            key="oewn-99900001-n",
            part_of_speech="noun",
            words="doorway|portal",
            definition="an entrance",
            topic="noun.artifact",
            kind_of="",
            wikidata="",
        )
    )
    meanings_file.meanings.append(
        Meaning(
            position=901,
            key="oewn-99900002-n",
            part_of_speech="noun",
            words="door",
            definition="a swinging barrier",
            topic="noun.artifact",
            kind_of="oewn-99900001-n",
            wikidata="",
        )
    )
    held.commit()
    concepts.change(held, door.id, concepts.Change(meaning="oewn-99900002-n"))
    assert concepts.one(held, door.id).kind_of == ["doorway"]
    book_door = next(c for c in concepts.book(held).concepts if c.id == door.id)
    assert book_door.kind_of == ["doorway"]
    # Changing only a parent meaning's words on import invalidates concepts/version.
    before_ver = concepts.version(held)
    m_csv = repo / "data" / "meanings" / "meanings.csv"
    m_rows = m_csv.read_text(encoding="utf-8")
    m_csv.write_text(
        m_rows + "oewn-99900001-n,noun,entranceway|portal,an entrance,noun.artifact,,\n"
        "oewn-99900002-n,noun,door,a swinging barrier,noun.artifact,oewn-99900001-n,\n",
        encoding="utf-8",
    )
    checkout.import_checkout(held, repo)
    assert concepts.version(held) > before_ver
    assert concepts.one(held, door.id).kind_of == ["entranceway"]


def test_import_checkout_creates_material_and_world_only_concepts_and_round_trips(
    db_session: Session, repo: Path, tmp_path: Path
):
    write_meanings(repo)
    world_dir = repo / "data" / "world"
    world_dir.mkdir(parents=True, exist_ok=True)
    physical_csv = (
        "concept,variant,measure,size_m,mass_kg,shape_hint,restitution,friction,material_family,density_kg_m3,"
        "typical_materials,usual_colours,affordances,wear_slot,actions,states,sound_actions,basis,source\n"
        "chest,,h,0.5,12,box,,,,,,brown,container|openable,,open,closed|open,use=creak,typical,csv\n"
        "oak,,,,,,,,wood,700,,,,,,,,estimate,handbook\n"
    )
    parts_csv = "whole,part,role,count,joint\n"
    (world_dir / "physical.csv").write_text(physical_csv, encoding="utf-8")
    (world_dir / "parts.csv").write_text(parts_csv, encoding="utf-8")

    checkout.import_checkout(db_session, repo)
    chest = concepts.named(db_session, "chest")
    oak = concepts.named(db_session, "oak")
    assert chest is not None
    assert chest[0].category == ""
    assert oak is not None
    assert oak[0].category == "material"
    assert concepts.one(db_session, chest[0].id).world is not None

    out = tmp_path / "rt"
    (out / "domains").mkdir(parents=True)
    world.export_world(db_session, out)
    assert (out / "data" / "world" / "physical.csv").read_text(encoding="utf-8") == physical_csv
    assert (out / "data" / "world" / "parts.csv").read_text(encoding="utf-8") == parts_csv


def test_seed_basics_create_missing(held: Session):
    assert concepts.named(held, "chest") is None
    report = world.seed_basics(held, source="curated basics", create_missing=True)
    assert report.matched >= 1
    chest = concepts.named(held, "chest")
    assert chest is not None
    chest_out = concepts.one(held, chest[0].id)
    assert chest_out.world is not None
    assert "container" in chest_out.world.affordances


def test_seed_buildings_is_idempotent_preserves_measured_and_links_materials(
    held: Session, db_env: str, capsys: pytest.CaptureFixture[str]
) -> None:
    from taxonomy import cli, materials

    materials.seed(held)
    house = concepts.ensure(held, concepts.NewConcept(name="house", category="building")).concept
    bakery_concept = concepts.ensure(held, concepts.NewConcept(name="bakery", category="building")).concept
    world.put(
        held,
        house.id,
        world.WorldFactsIn(measure="h", size_m=7.4, mass_kg=0.0, basis="measured", source="survey"),
    )

    # Without creating missing concepts, only existing ones match and missing part links are reported.
    only_existing = world.seed_buildings(held, create_missing=False)
    assert "castle" in only_existing.skipped
    assert "house" in only_existing.skipped
    assert "bakery: door" in only_existing.skipped
    assert concepts.named(held, "castle", strict=False) is None

    assert cli.main(["seed-buildings", "--no-create"]) == 0
    out_text = capsys.readouterr().out
    assert "seeded buildings:" in out_text
    held.expire_all()
    assert concepts.named(held, "castle", strict=False) is None
    assert concepts.one(held, bakery_concept.id).world is not None

    first = world.seed_buildings(held, create_missing=True)
    assert first.matched == len(world.BUILDING_PART_FACTS) + len(world.BUILDING_WORLD_FACTS)
    assert first.parts_added > 0
    assert "house" in first.skipped
    assert concepts.one(held, house.id).world is not None
    assert concepts.one(held, house.id).world.size_m == 7.4  # type: ignore[union-attr]

    # Running a second time is a no-op.
    second = world.seed_buildings(held, create_missing=True)
    assert second.updated == 0
    assert second.parts_added == 0

    for name, expected_h in (("bakery", 8.5), ("cottage", 6.5), ("clock tower", 18.0), ("church", 22.0)):
        found = concepts.named(held, name, strict=False)
        assert found is not None
        out = concepts.one(held, found[0].id)
        assert out.world is not None
        assert out.world.size_m == expected_h
        plausible = materials.plausible(held, found[0].id)
        assert len(plausible.main) >= 1
        assert len(plausible.parts) >= 1

    bakery = concepts.named(held, "bakery", strict=False)
    assert bakery is not None
    bakery_parts = {p.name: p.joint for p in (concepts.one(held, bakery[0].id).world.parts)}  # type: ignore[union-attr]
    assert bakery_parts["door"] == "hinge"
    assert bakery_parts["roof"] == "fixed"

    clock_tower = concepts.named(held, "clock tower", strict=False)
    assert clock_tower is not None
    ct_parts = {p.name: p.joint for p in (concepts.one(held, clock_tower[0].id).world.parts)}  # type: ignore[union-attr]
    assert ct_parts["clock face"] == "spin"


def test_seed_streetscape_is_idempotent_preserves_measured_and_links_parts(
    held: Session, db_env: str, capsys: pytest.CaptureFixture[str]
) -> None:
    from taxonomy import cli, materials

    materials.seed(held)
    bollard = concepts.ensure(held, concepts.NewConcept(name="bollard", category="streetscape")).concept
    concepts.ensure(held, concepts.NewConcept(name="postbox", category="streetscape"))
    world.put(
        held,
        bollard.id,
        world.WorldFactsIn(measure="h", size_m=0.88, mass_kg=30.0, basis="measured", source="survey"),
    )

    # Without creating missing concepts, absent concepts and unresolved part links are reported.
    partial = world.seed_streetscape(held, create_missing=False)
    assert "phone box" in partial.skipped
    assert "bollard" in partial.skipped
    assert "postbox: door" in partial.skipped
    assert concepts.named(held, "phone box", strict=False) is None

    assert cli.main(["seed-streetscape", "--no-create"]) == 0
    assert "seeded streetscape:" in capsys.readouterr().out
    held.expire_all()
    assert concepts.named(held, "phone box", strict=False) is None

    world.seed_buildings(held, create_missing=True)
    first = world.seed_streetscape(held, create_missing=True)
    assert first.matched == len(world.STREET_FURNITURE_WORLD_FACTS)
    assert first.parts_added > 0
    assert "bollard" in first.skipped
    assert concepts.one(held, bollard.id).world.size_m == 0.88  # type: ignore[union-attr]

    second = world.seed_streetscape(held, create_missing=True)
    assert second.updated == 0
    assert second.parts_added == 0

    postbox = concepts.named(held, "postbox", strict=False)
    assert postbox is not None
    pb_parts = {p.name: p.joint for p in concepts.one(held, postbox[0].id).world.parts}  # type: ignore[union-attr]
    assert pb_parts["door"] == "hinge"
    assert len(materials.plausible(held, postbox[0].id).main) >= 1

    # Every streetscape spec uses supported affordances/states and round-trips through WorldFactsIn.
    for name, spec in world.STREET_FURNITURE_WORLD_FACTS.items():
        facts = world.WorldFactsIn(
            measure=spec.get("measure"),
            size_m=spec.get("size_m"),
            mass_kg=spec.get("mass_kg"),
            typical_materials=list(spec.get("typical_materials", ())),
            usual_colours=list(spec.get("usual_colours", ())),
            affordances=list(spec.get("affordances", ())),
            states=list(spec.get("states", ())),
        )
        world._validate(facts, "")
        assert set(facts.affordances) <= set(world.AFFORDANCES), f"unsupported affordance in {name}"
    # Bus shelter seating part resolves cleanly to `park bench`.
    shelter = concepts.named(held, "bus shelter", strict=False)
    assert shelter is not None
    assert "park bench" in {p.name for p in concepts.one(held, shelter[0].id).world.parts}  # type: ignore[union-attr]
    # Collision-renamed "<name> material" still matches plain material names in plausible().
    soil_nonmat = concepts.ensure(held, concepts.NewConcept(name="soil", category="nature")).concept
    soil_mat = concepts.ensure(held, concepts.NewConcept(name="soil material", category="material")).concept
    world.put(held, soil_mat.id, world.WorldFactsIn(material_family="earth", density_kg_m3=1400.0))
    assert soil_nonmat.id != soil_mat.id
    assert any(m.name == "soil material" for m in materials._matching(held, ("soil",), materials.listed(held)))


def test_seed_cargo_fills_only_what_is_missing(held: Session, db_env: str) -> None:
    from taxonomy import materials

    materials.seed(held)
    known = {m.name for m in materials.listed(held)}
    sofa = concepts.ensure(held, concepts.NewConcept(name="sofa", category="furniture")).concept
    world.put(held, sofa.id, world.WorldFactsIn(measure="h", size_m=0.8, mass_kg=50.0, source="sizes.txt"))

    partial = world.seed_cargo(held, create_missing=False)
    assert (partial.matched, partial.updated) == (1, 1)
    held.expire_all()
    assert concepts.named(held, "grand piano", strict=False) is None
    facts = concepts.one(held, sofa.id).world
    assert facts is not None
    assert (facts.size_m, facts.mass_kg, facts.source) == (0.8, 50.0, "sizes.txt")  # what it had is kept
    assert "cotton" in facts.typical_materials
    assert set(facts.states) == {"whole", "broken"}

    first = world.seed_cargo(held)
    assert first.matched == len(world.CARGO_WORLD_FACTS)
    assert first.skipped == []
    again = world.seed_cargo(held)
    assert (again.updated, again.parts_added) == (0, 0)

    piano = concepts.named(held, "grand piano", strict=False)
    assert piano is not None
    grand = concepts.one(held, piano[0].id).world
    assert grand is not None
    assert (grand.measure, grand.size_m, grand.mass_kg) == ("l", 2.74, 480.0)
    for name, (_, spec) in world.CARGO_WORLD_FACTS.items():
        facts_in = world.WorldFactsIn(
            measure=spec.get("measure"),
            size_m=spec.get("size_m"),
            mass_kg=spec.get("mass_kg"),
            typical_materials=list(spec.get("typical_materials", ())),
            usual_colours=list(spec.get("usual_colours", ())),
            affordances=list(spec.get("affordances", ())),
            states=list(spec.get("states", ())),
        )
        world._validate(facts_in, "")
        assert set(spec.get("typical_materials", ())) <= known, name  # so an app can ask how heavy a bit of it is

    # Measured by height already, with no size: the spec's length must not be written down as a height.
    canoe = concepts.named(held, "canoe", strict=False)
    assert canoe is not None
    world.put(held, canoe[0].id, world.WorldFactsIn(measure="d", source="sizes.txt"))
    world.seed_cargo(held)
    kept = concepts.one(held, canoe[0].id).world
    assert kept is not None
    assert (kept.measure, kept.size_m) == ("d", None)


def test_materials_seed_preserves_existing_measured_default_and_skips_tagged_alias(held: Session) -> None:
    from taxonomy import materials

    gravel = concepts.ensure(held, concepts.NewConcept(name="gravel", category="material")).concept
    world.put(
        held, gravel.id, world.WorldFactsIn(measure="l", size_m=0.1, mass_kg=0.05, basis="measured", source="lab")
    )
    report = materials.seed(held)
    assert "gravel" in report.skipped
    got = [f for f in world.list_for(held, gravel.id) if f.variant == ""]
    assert got[0].basis == "measured"
    assert got[0].size_m == 0.1
    assert got[0].material_family is None

    # A tagged alias match must not overwrite the parent concept's default world record.
    parent = concepts.ensure(held, concepts.NewConcept(name="street lamp parent", category="streetscape")).concept
    concepts.add_name(held, parent.id, concepts.Name(text="fingerpost", tags="vintage", source="alias"))
    res = world.seed_streetscape(held, create_missing=False)
    assert "fingerpost" in res.skipped
    assert not world.list_for(held, parent.id)
