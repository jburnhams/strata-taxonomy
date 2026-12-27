import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from taxonomy import materials, world
from taxonomy.models import Concept


def _concept(db: Session, name: str, category: str = "") -> Concept:
    c = Concept(name=name, category=category)
    db.add(c)
    db.commit()
    return c


def test_materials_are_seeded_once_beside_a_thing_of_the_same_name(db_session: Session) -> None:
    drinking = _concept(db_session, "glass", "kitchen")
    first = materials.seed(db_session)
    assert first.added == len(materials.SEED)
    listed = {m.name: m for m in materials.listed(db_session)}
    assert "glass material" in listed
    assert "glass" not in listed
    assert (listed["oak"].family, listed["oak"].density_kg_m3) == ("wood", 700)
    assert world.list_for(db_session, drinking.id) == []
    again = materials.seed(db_session)
    assert (again.added, again.created) == (0, 0)
    assert [m.name for m in materials.listed(db_session, "Leather")] == ["leather"]


def test_a_thing_is_plausibly_made_of_what_it_and_its_parts_list(db_session: Session) -> None:
    materials.seed(db_session)
    chair, cushion, plain = (_concept(db_session, n) for n in ("chair", "cushion", "thing"))
    world.put(db_session, cushion.id, world.WorldFactsIn(typical_materials=["leather", "cotton"]))
    world.put(
        db_session,
        chair.id,
        world.WorldFactsIn(typical_materials=["wood"], parts=[world.PartIn(part_id=cushion.id, role="seat")]),
    )
    found = materials.plausible(db_session, chair.id)
    assert [m.name for m in found.main] == ["birch", "cedar", "oak", "pine", "plywood", "timber", "walnut"]
    assert [m.name for m in found.parts["seat"]] == ["cotton", "leather"]
    assert materials.plausible(db_session, plain.id) == materials.Plausible()


@pytest.mark.parametrize("bad", [world.WorldFactsIn(density_kg_m3=0), world.WorldFactsIn(material_family="x" * 41)])
def test_a_materials_facts_are_checked(db_session: Session, bad: world.WorldFactsIn) -> None:
    c = _concept(db_session, "stuff")
    with pytest.raises(ValueError, match=r"density_kg_m3|family"):
        world.put(db_session, c.id, bad)


def test_the_materials_routes(client: TestClient) -> None:
    assert client.get("/api/v1/materials").json() == []
    assert client.get("/api/v1/concepts/999/materials").status_code == 404
