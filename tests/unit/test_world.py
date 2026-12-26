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
            affordances=["support surface", "immovable"],
            sound_actions={"impact": "knock"},
            parts=[world.PartIn(part_id=leg.id, role="support", count=4)],
            basis="measured",
            source="tape measure",
        ),
    )
    assert saved.variant == ""
    assert saved.typical_materials == ["metal", "wood"]
    assert saved.affordances == ["immovable", "support_surface"]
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
    assert {(p.name, p.role) for p in merged.world.parts} == {("leg", "support"), ("cushion", "seat")}

    # Merge a part referenced by another concept.
    concepts.merge(held, leg.id, dup_leg.id, ["oak"])
    assert concepts.one(held, a.id).world is not None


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
    assert prows == [{"whole": "house", "part": "roof", "role": "cover", "count": "1"}]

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
    assert cli.main(["world", "export", str(repo)]) == 0
    assert "exported 1 physical records and 0 part links" in capsys.readouterr().out
