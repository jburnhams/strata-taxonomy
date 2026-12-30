"""Filling a concept in: real HTTP to a stand-in strata-agent and Wikidata, the real product table and database."""

from __future__ import annotations

import json
from collections.abc import Sequence
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import parse_qs

import pytest
from fastapi import FastAPI, Request
from outside_samples import fake_agent
from sample_checkout import write_meanings
from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.clients import agent

from taxonomy import checkout, cli, concepts, db, fill, game_worlds, outside, world
from taxonomy.models import Meaning

CHAIR = {
    "meaning": "oewn-03005231-n",
    "measure": "h",
    "size_m": 0.9,
    "mass_kg": 9,
    "shape_hint": "compound",
    "materials": ["wood", "steel"],
    "affordances": ["support_surface", "holdable"],
}


class Live(Protocol):
    def __call__(self, app: FastAPI) -> AbstractContextManager[str]: ...


def asked(one: dict[str, Any], two: dict[str, Any]) -> fill.Asked:
    return fill.Asked(
        meanings=[
            fill.Choice(id="oewn-03005231-n", text="chair: a seat for one person", wikidata="Q15026"),
            fill.Choice(id="oewn-10488547-n", text="chair, chairman: the officer who presides"),
        ],
        items=[fill.Choice(id="Q15026", text="chair: piece of furniture")],
        readings={"a": fill.Reading.model_validate(one), "b": fill.Reading.model_validate(two)},
    )


def settle(name: str, a: fill.Asked, *, held: Sequence[str] = ()) -> fill.Found:
    return fill.settle(name, a, ["a", "b"], held=held)


def meaning(db: Session, key: str, words: str, definition: str) -> None:
    row = Meaning(
        position=9999,
        key=key,
        part_of_speech="noun",
        words=words,
        definition=definition,
        topic="artifact",
        kind_of="",
        wikidata="",
    )
    row.file_id = db.scalars(select(Meaning.file_id).limit(1)).one()
    db.add(row)
    db.commit()


def test_a_product_figure_is_used_when_both_readers_would_give_one_like_it() -> None:
    found = settle("chair", asked(CHAIR, CHAIR | {"size_m": 1.0, "mass_kg": 12}), held=["wood", "lumber"])
    chair = fill.products()["chair"]
    assert (found.size_m, found.mass_kg) == (chair.height_m, chair.mass_kg)
    assert found.origins["size_m"] == found.origins["mass_kg"] == f"abo:chair {chair.products}"
    assert found.wikidata == "Q15026"  # the meaning's own link
    assert found.description == "a seat for one person"
    assert found.typical_materials == ["steel", "wood"]
    assert found.origins["typical_materials"] == "wd:Q15026"
    assert found.disputes == []


def test_a_product_sold_by_the_box_is_not_the_size_of_one() -> None:
    fork = {"meaning": "oewn-03005231-n", "measure": "l", "size_m": 0.2, "mass_kg": 0.04}
    found = settle("flatware", asked(fork, fork | {"mass_kg": 0.05}))
    assert fill.products()["flatware"].mass_kg > 1
    assert found.mass_kg == 0.045
    assert found.origins["mass_kg"] == fill.ESTIMATE


def test_what_the_readers_do_not_agree_on_is_not_written() -> None:
    two = {"meaning": "oewn-03005231-n", "measure": "l", "size_m": 2, "mass_kg": 0, "materials": ["wool"]}
    found = settle("throne", asked(CHAIR, two))
    assert found.identified
    assert (found.size_m, found.mass_kg, found.measure, found.typical_materials) == (None, None, None, [])
    assert [d.partition(":")[0] for d in found.disputes] == ["size_m", "mass_kg", "materials"]
    other = settle("throne", asked(CHAIR, CHAIR | {"meaning": "oewn-10488547-n"}))
    assert not other.identified
    assert other.origins == {}


def test_a_product_further_from_a_reader_than_the_other_reader_may_be_is_not_used() -> None:
    bag = {"meaning": "oewn-03005231-n", "measure": "l", "size_m": 0.7, "mass_kg": 3.5}
    found = settle("suitcase", asked(bag, bag | {"size_m": 0.65}))
    assert (found.size_m, found.origins["size_m"]) == (0.67, fill.ESTIMATE)
    assert found.origins["mass_kg"].startswith("abo:suitcase")


def test_a_narrower_name_for_a_material_is_the_same_material() -> None:
    def made(one: list[str], two: list[str]) -> fill.Found:
        return settle("fork", asked(CHAIR | {"materials": one}, CHAIR | {"materials": two}))

    assert made(["stainless steel"], ["steel", ""]).typical_materials == ["steel"]
    assert made(["", " "], [""]).origins.get("typical_materials") is None
    apart = made(["wood"], ["steel"])
    assert apart.typical_materials == []
    assert apart.disputes == ["materials: wood or steel."]


def test_a_third_reader_in_the_file_is_left_out() -> None:
    a = asked(CHAIR, CHAIR)
    a.readings["old"] = fill.Reading(meaning="oewn-10488547-n")
    assert settle("chair", a).identified
    assert "c: still running" in fill.settle("chair", a, ["a", "c"]).disputes[0]


def test_a_record_made_of_estimates_says_when_it_is_measured(db_session: Session) -> None:
    guess = settle("chair", asked(CHAIR, CHAIR))
    guess.origins |= {"size_m": fill.ESTIMATE, "mass_kg": fill.ESTIMATE}
    fill.keep(db_session, guess)
    held = concepts.named(db_session, "chair")
    assert held is not None
    assert world.list_for(db_session, held[0].id)[0].basis == "estimate"
    fill.keep(db_session, settle("chair", asked(CHAIR, CHAIR)))
    assert world.list_for(db_session, held[0].id)[0].basis == "measured"


def test_a_meaning_nobody_was_shown_is_not_taken() -> None:
    made_up = CHAIR | {"meaning": "oewn-99999999-n"}
    assert not settle("chair", asked(made_up, made_up)).identified


def test_only_blanks_are_filled_and_an_estimate_gives_way_to_a_measured_figure(db_session: Session) -> None:
    chair = concepts.ensure(db_session, concepts.NewConcept(**{"name": "chair"})).concept
    world.put(db_session, chair.id, world.WorldFactsIn(mass_kg=6.5, source="sizes.txt"))
    guess = settle("chair", asked(CHAIR, CHAIR))
    guess.size_m, guess.origins["size_m"] = 0.8, fill.ESTIMATE
    assert "mass_kg" not in fill.keep(db_session, guess)
    now = world.list_for(db_session, chair.id)[0]
    assert (now.size_m, now.mass_kg, now.source) == (0.8, 6.5, "sizes.txt")
    assert "mass_kg" not in now.origins
    assert fill.keep(db_session, settle("chair", asked(CHAIR, CHAIR))) == ["size_m"]
    now = world.list_for(db_session, chair.id)[0]
    assert now.size_m == fill.products()["chair"].height_m
    assert now.origins["size_m"].startswith("abo:")
    assert fill.keep(db_session, settle("chair", asked(CHAIR, CHAIR))) == []
    # Changed by hand, it is no longer the figure that was filled in; the rest still is.
    world.put(
        db_session,
        chair.id,
        world.WorldFactsIn(**now.model_dump(exclude={"variant", "parts", "origins"}) | {"size_m": 0.7}),
    )
    now = world.list_for(db_session, chair.id)[0]
    assert "size_m" not in now.origins
    assert now.origins["affordances"] == fill.ESTIMATE


def test_another_word_for_a_concept_joins_it(db_session: Session) -> None:
    new = {"name": "seat for one", "meaning": "oewn-03005231-n"}
    held = concepts.ensure(db_session, concepts.NewConcept.model_validate(new)).concept
    fill.keep(db_session, settle("chair", asked(CHAIR, CHAIR)))
    found = concepts.named(db_session, "chair")
    assert found is not None
    assert found[0].id == held.id


@pytest.fixture
def wikidata(live_app: Live, monkeypatch: pytest.MonkeyPatch):
    app = FastAPI()

    @app.get("/sparql")
    def sparql(request: Request) -> dict[str, object]:
        query = parse_qs(request.url.query)["query"][0]
        at = "http://www.wikidata.org/entity/"
        if "EntitySearch" in query:
            row = {"item": f"{at}Q193358", "itemLabel": "ladle", "itemDescription": "large spoon"}
        elif "wdt:P186" in query:
            row = {"item": f"{at}Q11427", "itemLabel": "steel"}
        else:
            return {"results": {"bindings": []}}
        return {"results": {"bindings": [{k: {"value": v} for k, v in row.items()}]}}

    with live_app(app) as base:
        monkeypatch.setattr(outside, "SPARQL", f"{base}/sparql")
        yield


def test_a_world_gets_the_concepts_it_names(
    db_env: str,
    repo: Path,
    wikidata: None,
    live_app: Live,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    del db_env
    write_meanings(repo)
    with db.session() as s:
        checkout.import_checkout(s, repo)
        town = json.loads((Path(__file__).parents[2] / "game-worlds/market-town.jsonld").read_text(encoding="utf-8"))
        game_worlds.keep(s, town)
        s.commit()
        for name in game_worlds.unnamed(s, "market-town"):
            if name != "ladle":
                concepts.ensure(s, concepts.NewConcept(**{"name": name}))
        game_worlds.relink(s, "market-town")
        meaning(s, "oewn-03637713-n", "ladle", "a spoon-shaped vessel with a long handle")
        s.commit()
        assert list(game_worlds.unnamed(s, "market-town")) == ["ladle"]

    ladle = {
        "meaning": "oewn-03637713-n",
        "wikidata": "Q193358",
        "measure": "l",
        "size_m": 0.3,
        "mass_kg": 0.15,
        "shape_hint": "compound",
        "materials": ["steel"],
        "affordances": ["holdable", "tool"],
    }
    says = ["no idea"]
    app, bodies = fake_agent(lambda _: says[0])
    readings = tmp_path / "fill.json"
    args = ["fill", "--world", "market-town", "--model", "one", "--model", "two", "--readings", str(readings)]
    with live_app(app) as base:
        monkeypatch.setenv("STRATA_AGENT_URL", base)
        assert cli.main(args) == 1
        assert "not identified" in capsys.readouterr().out
        assert "in Market Town" in bodies[0]["initial_user_message"]
        says[0] = json.dumps(ladle)
        assert cli.main([*args, "--dry-run"]) == 0
        assert "l 0.3 m, 0.15 kg, steel" in capsys.readouterr().out
        with db.session() as s:
            assert concepts.named(s, "ladle") is None
        assert cli.main(args) == 0
        assert len(bodies) == 4  # each model again after its problem, and never after its answer
    with db.session() as s:
        found = concepts.named(s, "ladle")
        assert found is not None
        facts = world.list_for(s, found[0].id)[0]
        assert (facts.basis, facts.origins["typical_materials"]) == ("estimate", "wd:Q193358")
        assert facts.affordances == ["holdable", "tool"]
        assert game_worlds.unnamed(s, "market-town") == {}


def test_two_models_are_asked(db_session: Session, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="two different models"):
        fill.ask(db_session, agent.AgentClient("http://x"), tmp_path / "f.json", {"ladle": ""}, ["one", "one"])
