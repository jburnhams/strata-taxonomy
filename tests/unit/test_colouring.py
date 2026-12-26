"""Which colours a thing may be repainted."""

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from taxonomy import checkout, colouring, concepts, world
from taxonomy.models import Concept


def _thing(db: Session, name: str, category: str) -> int:
    c = Concept(name=name, category=category)
    db.add(c)
    db.commit()
    return c.id


def test_made_things_may_be_any_colour_and_nature_keeps_its_own(db_session: Session) -> None:
    ids = [_thing(db_session, "bucket", "objects"), _thing(db_session, "frog", "animals-nature")]
    assert [(c.any_colour, c.usual) for c in colouring.colouring(db_session, ids)] == [(True, []), (False, [])]


def test_seeding_records_colours_and_keeps_other_facts(db_session: Session) -> None:
    coin = _thing(db_session, "coin", "objects")
    man = _thing(db_session, "man", "people")
    world.put(db_session, coin, world.WorldFactsIn(typical_materials=["metal"], source="kept"))
    assert colouring.seed(db_session).added == 2
    assert colouring.seed(db_session).added == 0
    assert [(c.any_colour, c.usual) for c in colouring.colouring(db_session, [coin, man])] == [
        (False, ["gold", "silver"]),
        (False, []),
    ]
    facts = world.list_for(db_session, coin)[0]
    assert (facts.typical_materials, facts.source) == (["metal"], "kept")
    assert concepts.get(db_session, coin).id == coin


def test_the_route_answers_in_the_order_asked(client: TestClient) -> None:
    def made(name: str, category: str) -> int:
        response = client.post("/api/v1/concepts", json={"name": name, "category": category})
        assert response.is_success, response.text
        return response.json()["concept"]["id"]

    ids = [made("kettle", "objects"), made("leaf", "nature")]
    response = client.get("/api/v1/colouring", params={"concept": ids})
    assert [(c["concept_id"], c["any_colour"]) for c in response.json()] == [(ids[0], True), (ids[1], False)]


def test_a_merged_id_answers_for_the_thing_it_became(db_session: Session) -> None:
    pail, frog = _thing(db_session, "pail", "objects"), _thing(db_session, "frog", "animals-nature")
    concepts.merge(db_session, frog, pail)
    (found,) = colouring.colouring(db_session, [pail])
    assert (found.concept_id, found.any_colour) == (pail, False)


def test_an_imported_thing_is_read_by_its_catalogue_category(db_session: Session, repo: Path) -> None:
    """An import leaves the concept's category blank, so the row has to say that a pig keeps its colour."""
    pictures = repo / concepts.CATALOGUE
    rows = pictures.read_text(encoding="utf-8").splitlines()
    rows = [rows[0] + ",flashtap_category"] + [
        r + (",animals-nature" if r.startswith("12,") else ",") for r in rows[1:]
    ]
    pictures.write_text("".join(f"{r}\r\n" for r in rows), encoding="utf-8", newline="")
    checkout.import_checkout(db_session, repo)
    ids = [concepts.named(db_session, name)[0].id for name in ("pig", "glass of milk")]
    assert [c.any_colour for c in colouring.colouring(db_session, ids)] == [False, True]


def test_canonical_colours_route_and_seed_consistency(client: TestClient) -> None:
    response = client.get("/api/v1/colours")
    assert response.status_code == 200
    rows = response.json()
    by_name = {r["name"]: r for r in rows}
    assert by_name["grey"]["hex"] == "#9e9e9e"
    assert by_name["grey"]["aliases"] == ["gray"]
    assert by_name["gold"]["basic"] is False
    assert colouring.colour_map()["gray"] == "#9e9e9e"
    assert colouring.canonical_colour("gray") == "grey"
    assert colouring.canonical_colour("own") == colouring.OWN
    assert colouring.canonical_colour("ultraviolet") is None
    for name, entries in colouring.SEED.items():
        for word in entries:
            assert colouring.canonical_colour(word) is not None, f"colouring.SEED[{name!r}] has unknown colour {word!r}"
