"""Market World's own document is the main fixture: it is the first world kept here, so what must hold for it is what
must hold. Small changes to it make the worlds that must be refused."""

import copy
import json
import re
from collections.abc import Callable
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any

import pytest
import rdflib
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from strata_python.clients.taxonomy import TaxonomyClient

from taxonomy import cli, db, game_worlds
from taxonomy import world as world_facts
from taxonomy.game_worlds import THING, Graph, UsableVolume, World
from taxonomy.models import Concept, ConceptName, GameWorld
from taxonomy.server.app import create_app

FILE = Path(__file__).parents[2] / "game-worlds" / "market-town.jsonld"
type Doc = dict[str, Any]


@pytest.fixture
def doc() -> Doc:
    return json.loads(FILE.read_text(encoding="utf-8"))


@pytest.fixture
def town(doc: Doc) -> Graph:
    return Graph(game_worlds.read(doc))


def thing(doc: Doc, id: str) -> Doc:
    return next(t for t in doc["things"] if t["id"] == THING + id)


def test_the_file_is_what_an_export_writes(doc: Doc) -> None:
    assert game_worlds.text(game_worlds.read(doc)) == FILE.read_text(encoding="utf-8")


def test_another_json_ld_reader_finds_the_same_things(doc: Doc) -> None:
    """rdflib knows nothing of this app, so what it reads is what the document really says."""
    g = rdflib.Graph().parse(data=json.dumps(doc), format="json-ld")
    t = game_worlds.TERMS
    assert len(set(g.subjects(rdflib.RDF.type))) == len(doc["things"]) + 1
    forks = f"""SELECT ?fork ?room WHERE {{
        ?fork a <{t}item> ; <{t}containment> ?drawer . ?drawer <{t}part> ?cabinet .
        ?cabinet <{t}containment> ?room . FILTER(CONTAINS(STR(?fork), "fork")) }}"""
    found = [(str(row[0]), str(row[1])) for row in g.query(forks)]  # type: ignore[index]
    assert len(found) == 6
    assert {room for _, room in found} == {f"{THING}room-house-42-kitchen"}


def test_every_term_in_the_context_is_in_the_glossary_or_ours() -> None:
    whole = json.dumps(game_worlds.context())
    terms = set(re.findall(re.escape(game_worlds.TERMS) + r"([a-z-]+)", whole))
    expected = {*game_worlds.TYPES, *game_worlds.HOLDERS.values()}
    assert terms - expected == {
        "world",
        "world-revision",
        "pose",
        "joint",
        "openness",
        "usable-volume",
        "coordinate-frame",
    }


def test_where_a_fork_is(town: Graph) -> None:
    where = town.where("fork-7841")
    assert [s.thing.kind for s in where.chain] == [
        "part",
        "fixture",
        "room",
        "building",
        "plot",
        "district",
        "town",
        "world",
    ]
    assert where.sentence == (
        "Stainless Fork #1: in the drawer, part of Oak Cutlery Cabinet, in Kitchen, in 42 Market Row, on the plot, "
        "part of Market Square, part of Market Town."
    )


def test_rooms_fit_their_buildings_and_fixtures_their_rooms(town: Graph) -> None:
    checked = 0
    for t in town.things.values():
        holder = town.things.get(t.inside or "")
        if holder is None or not {"room", "fixture"} & set(t.type) or not {"building", "room"} & set(holder.type):
            continue
        assert t.size, t.id
        assert holder.size, holder.id
        whole = UsableVolume.model_validate(holder.size.model_dump())
        place = game_worlds._within(town.things, t, holder)
        assert place, t.id
        assert game_worlds._fits(t.size, place, whole), t.id
        checked += 1
    assert checked > 10


def test_a_position_is_turned_with_what_it_is_measured_in(town: Graph) -> None:
    # The bakery is turned a quarter, so its front door (its own +z) is on the east of it, as the exterior has it.
    door = town.where("opening-bakery-south-front-door").position
    assert door is not None
    assert (door.x, door.y, door.z) == (-15.6, 0, 0)
    assert town.where("market-square").position is None  # a district's edges have not been recorded


def test_known_empty_and_unknown_are_different(town: Graph) -> None:
    assert town.contents("drawer-4201").status == "known"
    assert len(town.contents("room-house-42-kitchen").items) >= 6
    assert town.contents("drawer-4301").status == "empty"
    assert town.contents("Meadow Cottage").status == "unknown"
    assert not town.contents("Meadow Cottage").complete


def test_a_walk_is_given_as_directions(town: Graph) -> None:
    route = town.route("Corner Bakery", "bldg-boathouse")
    assert route.found
    assert route.metres == pytest.approx(sum(leg.metres for leg in route.legs), abs=0.5)
    assert route.sentence == (
        "Corner Bakery to River Boathouse by walking: 64.8 m. Go along the footpath for 7 m. "
        "Turn left along Main Street for 12 m. Turn right along the footpath for 8 m. "
        "Carry straight on along the bridge for 7 m. Turn left along the footpath for 30 m."
    )
    assert town.route("fork-7841", "42 Market Row").metres == 0  # the way starts at the front door


def test_a_car_keeps_to_the_road(town: Graph) -> None:
    assert town.route("node-sq-west", "node-east-end", "driving").found
    assert town.route("Corner Bakery", "Post Office").found
    none = town.route("Corner Bakery", "Post Office", "driving")
    assert (none.found, none.legs) == (False, [])
    assert none.sentence == "There is no way from Corner Bakery to Post Office by driving."


def test_a_one_way_road_is_followed_one_way(doc: Doc) -> None:
    for t in doc["things"]:
        if t["type"] == "road-segment":
            t["oneWay"] = True
    town = Graph(game_worlds.read(doc))
    ends = ("node-sq-west", "node-east-end")
    assert town.route(*ends, "driving").found != town.route(*reversed(ends), "driving").found


def node(id: str, x: float, z: float) -> Doc:
    return {"id": THING + id, "type": "network-node", "inside": "urn:strata:world:t", "pose": {"x": x, "z": z}}


def link(a: str, b: str, *modes: str) -> Doc:
    ends = {"start": THING + a, "end": THING + b, "modes": modes or ["walking"]}
    return {"id": f"{THING}{a}-{b}", "type": "network-link", "inside": "urn:strata:world:t", **ends}


def small(*things: Doc) -> Graph:
    size = {"width": 50, "depth": 50}
    return Graph(game_worlds.read({"id": "urn:strata:world:t", "name": "T", "size": size, "things": things}))


def test_a_turn_back_and_a_turn_right() -> None:
    nodes = [node("a", 0, 0), node("b", 10, 0), node("c", 10, 10), node("d", 2, 0.5)]
    town = small(*nodes, link("a", "b"), link("b", "c"), link("b", "d"))
    assert [leg.turn for leg in town.route("a", "c").legs] == ["start", "right"]
    assert [leg.turn for leg in town.route("a", "d").legs] == ["start", "back"]
    assert "Turn back along the footpath" in town.route("a", "d").sentence


def test_the_nearest_of_several_entrances_is_used_in_any_order() -> None:
    def door(at: str) -> Doc:
        return {"id": f"{THING}door-{at}", "type": "doorway", "partOf": THING + "hall", "opensOnto": THING + at}

    hall = {"id": THING + "hall", "type": "building", "inside": "urn:strata:world:t"}
    ways = [node("alone", 0, 0), node("far", 0, 9), node("near", 0, 5), node("shop", 0, 1)]
    ways += [link("far", "near"), link("near", "shop")]
    doors = [door("alone"), door("far"), door("near")]
    for order in (doors, doors[::-1]):
        town = small(hall, *order, *ways)
        assert town.route("hall", "shop").metres == 4
        assert town.route("shop", "hall").metres == 4


def test_a_link_for_others_need_not_be_measured() -> None:
    unmeasured = {**node("c", 0, 0), "pose": None}
    town = small(node("a", 0, 0), node("b", 3, 0), unmeasured, link("a", "c"), link("a", "b", "driving"))
    assert town.route("a", "b", "driving").metres == 3
    with pytest.raises(ValueError, match="has no pose"):
        town.route("a", "c")


def test_a_box_nobody_has_looked_in_leaves_a_room_unknown() -> None:
    room = {"id": THING + "room", "type": "room", "inside": "urn:strata:world:t", "contents": "known"}
    box = {"id": THING + "box", "type": "container", "inside": THING + "room"}
    wall = {"id": THING + "wall", "type": "part", "partOf": THING + "room"}
    assert small(room, wall).contents("room").status == "empty"
    looked = small(room, wall, box).contents("room")
    assert (looked.status, looked.complete) == ("unknown", False)


def test_an_item_fits_or_not_whichever_frame_it_is_measured_in() -> None:
    chest = {"id": THING + "chest", "type": "container", "inside": "urn:strata:world:t"}
    chest |= {"pose": {"x": 10, "y": 1, "z": 5, "yaw": 90}, "usableVolume": {"width": 2, "height": 1, "depth": 0.5}}
    # Along the chest's own x, which its quarter turn points along the world's -z.
    rod = {"id": THING + "rod", "type": "item", "inside": THING + "chest", "size": {"width": 1.8, "depth": 0.1}}
    small(chest, {**rod, "pose": {"of": THING + "chest"}})
    small(chest, {**rod, "pose": {"x": 10, "y": 1, "z": 5, "yaw": 90}})
    for pose in ({"of": THING + "chest", "yaw": 90}, {"x": 10, "y": 1, "z": 5}, {"x": 10, "y": 1, "z": 5.3, "yaw": 90}):
        with pytest.raises(ValueError, match="does not fit"):
            small(chest, {**rod, "pose": pose})
    del chest["pose"]
    small(chest, {**rod, "pose": {"x": 10}})  # nobody has said where the chest is


def test_a_name_must_mean_one_thing(town: Graph) -> None:
    with pytest.raises(ValueError, match=r"things in Market Town are called 'kitchen'.*Give an id"):
        town.find("kitchen")
    with pytest.raises(KeyError, match="Nothing in Market Town is called 'spaceport'"):
        town.find("spaceport")
    with pytest.raises(KeyError):
        town.find(" ")
    with pytest.raises(ValueError, match="No entrance of Lamp"):
        town.route("lamp-corner-nw", "Corner Bakery")


def drop(id: str) -> Callable[[Doc], None]:
    return lambda d: d["things"].remove(thing(d, id))


def put(id: str, /, **facts: object) -> Callable[[Doc], None]:
    return lambda d: thing(d, id).update(facts)


FORK, DRAWER, LINK = "fork-7841", "drawer-4201", "link-road-1"


@pytest.mark.parametrize(
    ("change", "says"),
    [
        (put(FORK, id=f"{THING}fork-7842"), "fork-7842 is there twice"),
        (put(FORK, type="spoon"), "'spoon', which the glossary does not have"),
        (put(FORK, on=THING + "table-4201"), "needs one of .* and has 2"),
        (drop(DRAWER), "drawer-4201, which is not there"),
        (put(FORK, pose={"of": THING + DRAWER, "x": 2, "y": 0.6}), "does not fit in the usable volume"),
        (put(FORK, pose={"x": 2, "y": 0.6}), "does not fit in the usable volume"),  # the same, on the world's axes
        (put(FORK, modes=["walking"]), "described as a way to travel, but is not a network link"),
        (put(FORK, start=THING + "nowhere"), "described as a way to travel, but is not a network link"),
        (lambda d: d["things"].__setitem__(3, None), "document: thing 3: Input should be"),
        (lambda d: d.update(id="urn:strata:world:" + "a" * 61), "id: String should have at most 77 characters"),
        (put(DRAWER, contents="unknown"), "whose contents are said to be unknown"),
        (put("cabinet-4201", inside=THING + FORK), "is inside itself"),
        (put("bldg-bakery", pose={"of": THING + "room-bakery-bakery-floor"}), "is placed by its own pose"),
        (put("opening-bakery-south-front-door", opensOnto=THING + FORK), "which is not a network node"),
        (put("opening-bakery-south-front-door", joins=[THING + FORK]), "joins something that is not a room"),
        (put("fork-7842", size={"width": 0, "depth": 1}), "fork-7842 size.width: Input should be greater than 0"),
        (put(FORK, colour="red"), r"fork-7841 colour: Extra inputs"),
    ],
)
def test_a_world_that_cannot_be_is_refused(doc: Doc, change: Callable[[Doc], None], says: str) -> None:
    change(doc)
    with pytest.raises(ValueError, match=says):
        game_worlds.read(doc)


def test_a_link_and_a_joint_must_work(doc: Doc) -> None:
    link = next(t for t in doc["things"] if t["type"] == "network-link")
    link |= {"end": THING + FORK, "modes": []}
    joint = thing(doc, DRAWER)["joint"]
    joint["upper"] = joint["lower"]
    with pytest.raises(ValueError, match="contradicts itself") as e:
        game_worlds.read(doc)
    for says in ("does not go from one network node to another", "who may use it", "a joint that cannot move"):
        assert says in str(e.value)


def test_many_faults_are_counted(doc: Doc) -> None:
    for t in doc["things"]:
        t["type"] = "thingummy"
    with pytest.raises(ValueError, match=r"\(and \d+ more\)"):
        game_worlds.read(doc)
    with pytest.raises(ValueError, match=r"not a game world document.*\(and \d+ more\)"):
        game_worlds.read({"things": []})


def test_seeding_the_town_gives_its_things_a_concept(db_session: Session, doc: Doc) -> None:
    chime = Concept(name="hand bell")
    chime.names.append(ConceptName(text="bell", source="added"))
    db_session.add(chime)
    db_session.commit()
    before = set(game_worlds.keep(db_session, doc).no_concept)
    assert "bell" not in before  # found by its other name
    report = world_facts.seed_town(db_session)
    assert report.skipped == []
    seeded = {n.replace(" ", "_") for n in (*world_facts.TOWN_WORLD_FACTS, *world_facts.TOWN_ROOMS)}
    assert seeded <= before  # each is there because the town has one
    assert set(game_worlds.keep(db_session, doc).no_concept) == before - seeded
    assert world_facts.seed_town(db_session).updated == 0


def test_an_import_keeps_the_rows_still_there(db_session: Session, doc: Doc) -> None:
    tree = Concept(name="tree")
    db_session.add(tree)
    first = game_worlds.keep(db_session, doc)
    assert (first.added, first.changed, first.removed) == (len(doc["things"]), 0, 0)
    assert "tree" not in first.no_concept
    assert "terraced_house" in first.no_concept
    row = db_session.query(GameWorld).one()
    before = {t.iri: t.id for t in row.things}
    assert {t.concept_id for t in row.things if t.name == "Tree"} == {tree.id}

    changed = copy.deepcopy(doc)
    changed["things"].remove(thing(changed, "fork-7842"))
    thing(changed, FORK)["name"] = "Bent fork"
    again = game_worlds.keep(db_session, changed)
    assert (again.added, again.changed, again.removed, again.same) == (0, 1, 1, len(doc["things"]) - 2)
    db_session.refresh(row)
    assert all(before[t.iri] == t.id for t in row.things)
    assert game_worlds.text(game_worlds.draft(db_session, "market-town")) == game_worlds.text(World(**changed))


def test_a_revision_never_changes(db_session: Session, doc: Doc) -> None:
    game_worlds.keep(db_session, doc)
    with pytest.raises(KeyError, match="has not been published yet"):
        game_worlds.graph(db_session, "market-town")
    assert game_worlds.publish(db_session, "market-town") == 1
    assert game_worlds.publish(db_session, "market-town") == 1  # nothing had changed
    assert not game_worlds.summary(db_session, "market-town").unpublished

    thing(doc, FORK)["name"] = "Bent fork"
    game_worlds.keep(db_session, doc)
    assert game_worlds.summary(db_session, "market-town").unpublished
    assert game_worlds.graph(db_session, "market-town").called(THING + FORK) == "Stainless Fork #1"
    assert game_worlds.publish(db_session, "market-town") == 2
    assert game_worlds.graph(db_session, "market-town").called(THING + FORK) == "Bent fork"
    assert game_worlds.graph(db_session, "market-town", 1).called(THING + FORK) == "Stainless Fork #1"
    assert game_worlds.published(db_session, "market-town").document["revision"] == 2
    assert game_worlds.summary(db_session, "market-town").revisions == [1, 2]
    with pytest.raises(KeyError, match="no revision 9"):
        game_worlds.published(db_session, "market-town", 9)


def test_an_id_is_one_thing_in_every_world(db_session: Session, doc: Doc) -> None:
    game_worlds.keep(db_session, doc)
    with pytest.raises(ValueError, match="is already a thing in Market Town"):
        game_worlds.keep(
            db_session, json.loads(json.dumps(doc).replace("urn:strata:world:market-town", "urn:strata:world:b"))
        )


def test_a_published_id_stays_its_worlds_when_the_thing_goes(db_session: Session, doc: Doc) -> None:
    game_worlds.keep(db_session, doc)
    game_worlds.publish(db_session, "market-town")
    fork = thing(doc, "fork-7842")
    game_worlds.keep(db_session, {**doc, "things": [t for t in doc["things"] if t is not fork]})
    other = {"id": "urn:strata:world:b", "name": "B", "size": {"width": 1, "depth": 1}}
    with pytest.raises(ValueError, match="fork-7842 is already a thing in Market Town"):
        game_worlds.keep(db_session, {**other, "things": [{**fork, "inside": other["id"], "pose": None}]})
    assert game_worlds.keep(db_session, doc).added == 1
    assert game_worlds.publish(db_session, "market-town") == 1


def run(capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, str]:
    code = cli.main(["game-world", *args])
    return code, capsys.readouterr().out


def test_from_the_command_line_to_the_api(client: TestClient, capsys: pytest.CaptureFixture[str], doc: Doc) -> None:
    n = len(doc["things"])
    code, out = run(capsys, "import", str(FILE))
    assert code == 0
    assert out.startswith(f"market-town: {n} added, 0 changed, 0 removed, 0 the same\n  not concepts here yet: ")
    assert run(capsys, "list")[1] == f"market-town: Market Town, {n} things, never published\n"
    assert run(capsys, "publish", "market-town") == (0, "market-town: revision 1\n")
    assert run(capsys, "list")[1] == f"market-town: Market Town, {n} things, revision 1\n"
    assert run(capsys, "export", "market-town", "--draft")[1] == FILE.read_text(encoding="utf-8")
    assert json.loads(run(capsys, "export", "market-town")[1])["revision"] == 1
    assert "in the drawer, part of Oak Cutlery Cabinet" in run(capsys, "where", "market-town", FORK)[1]
    assert run(capsys, "contents", "market-town", "drawer-4301")[1].endswith(": empty\n")
    assert "  Stainless Fork #1\n" in run(capsys, "contents", "market-town", DRAWER)[1]
    assert run(capsys, "route", "market-town", "Corner Bakery", "Post Office")[0] == 0
    assert run(capsys, "route", "market-town", "Corner Bakery", "Post Office", "--mode", "driving")[0] == 1

    base = "/api/v1/game-worlds"
    assert client.get(base).json()[0]["revision"] == 1
    got = client.get(f"{base}/market-town/document")
    assert got.headers["content-type"] == "application/ld+json"
    assert got.json() == {**doc, "revision": 1}
    where = client.get(f"{base}/market-town/where", params={"thing": FORK}).json()
    assert where["chain"][0]["link"] == "inside"
    assert client.get(f"{base}/market-town/contents", params={"thing": DRAWER}).json()["status"] == "known"
    asked = {"start": "42 Market Row", "end": "Corner Bakery", "revision": 1}
    assert client.get(f"{base}/market-town/route", params=asked).json()["metres"] == 8.9
    assert client.get(f"{base}/atlantis/document").status_code == 404
    assert client.get(f"{base}/market-town/where", params={"thing": "Kitchen"}).status_code == 400


def test_the_shared_client_reads_and_asks(
    live_app: Callable[[FastAPI], AbstractContextManager[str]], db_env: str, doc: Doc
) -> None:
    """The client every app uses, over real HTTP."""
    del db_env
    with db.session() as s:
        game_worlds.keep(s, doc)
        game_worlds.publish(s, "market-town")
        s.commit()
    with live_app(create_app()) as base:
        client = TaxonomyClient(base)
        assert client.game_worlds()[0].revisions == (1,)
        assert client.game_world("market-town", revision=1) == {**doc, "revision": 1}
        assert client.where_in_world("market-town", FORK).position == (-16.25, 0.66, -15.25)
        assert client.contents_in_world("market-town", "drawer-4301").status == "empty"
        walk = client.route_in_world("market-town", "Corner Bakery", "bldg-boathouse")
        assert walk.metres == 64.8
        assert "right" in [leg.turn for leg in walk.legs]
        assert not client.route_in_world("market-town", "Corner Bakery", "Post Office", mode="driving").found
