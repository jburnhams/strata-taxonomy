"""The browsing tree: WordNet places what it can, a model the rest, and only in nodes the tree has."""

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sample_checkout import write_meanings
from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.clients import models

from taxonomy import categories, checkout, concepts
from taxonomy.models import Concept


@pytest.fixture
def held(db_session: Session, repo: Path) -> Session:
    write_meanings(repo)
    checkout.import_checkout(db_session, repo)
    return db_session


def _nodes(db: Session) -> dict[str, tuple[str, str]]:
    return {c.name: (c.node, c.node_by) for c in db.scalars(select(Concept))}


def _answer(monkeypatch: pytest.MonkeyPatch, pick: str) -> list[str]:
    """A model that puts everything it is shown in `pick`; what it was asked is returned."""
    asked: list[str] = []

    def chat(messages: list[dict[str, Any]], app: str, **options: object) -> dict[str, Any]:
        text = str(messages[0]["content"])
        asked.append(text)
        things = text.split("Things (")[1].splitlines()[1:]
        ids = [line[2:].split(":")[0] for line in things if line.startswith("- ")]
        return {"choices": [{"message": {"content": "```json\n" + json.dumps(dict.fromkeys(ids, pick)) + "\n```"}}]}

    monkeypatch.setattr(models, "chat", chat)
    return asked


def test_a_meaning_is_placed_at_the_deepest_node_it_is_a_kind_of():
    kind_of = {"dog": ["oewn-01864419-n"], "oewn-01864419-n": ["animal"], "animal": ["oewn-00015568-n"]}
    kind_of["oewn-00015568-n"] = ["oewn-00004258-n"]
    assert categories.from_meaning("dog", kind_of) == "mammals"
    assert categories.from_meaning("oewn-00015568-n", kind_of) == "animals"
    assert categories.from_meaning("unheard-of", kind_of) == ""


def test_a_model_places_what_wordnet_cannot_and_keeps_to_the_tree(held: Session, monkeypatch: pytest.MonkeyPatch):
    _answer(monkeypatch, "no-such-node")
    assert categories.place(held).unplaced > 0
    assert set(_nodes(held).values()) == {("", "")}
    asked = _answer(monkeypatch, "animals")
    version = concepts.version(held)
    result = categories.place(held)
    assert (result.unplaced, result.model > 0) == (0, True)
    assert _nodes(held)["milk"] == ("animals", "model")
    assert concepts.version(held) > version
    book = categories.book(held)
    assert set(book.concepts.values()) == {"animals"}
    categories.place(held)
    assert len(asked) == 1  # nothing left to ask about


def test_a_persons_placing_is_left_alone(held: Session, monkeypatch: pytest.MonkeyPatch):
    milk = held.scalars(select(Concept).where(Concept.name == "milk")).one()
    milk.node, milk.node_by = "drinks", "person"
    held.commit()
    _answer(monkeypatch, "food")
    categories.place(held, everything=True)
    assert _nodes(held)["milk"] == ("drinks", "person")


def test_a_model_that_is_down_leaves_concepts_for_next_time(held: Session, monkeypatch: pytest.MonkeyPatch):
    def down(*args: object, **options: object) -> dict[str, Any]:
        raise models.Unavailable("no server")

    monkeypatch.setattr(models, "chat", down)
    assert categories.place(held).unplaced > 0


def test_a_dry_run_keeps_nothing(held: Session):
    assert categories.place(held, apply=False).unplaced > 0
    assert set(_nodes(held).values()) == {("", "")}


def test_the_tree_is_served(client: TestClient):
    body = client.get("/api/v1/categories").json()
    assert body["nodes"][0]["key"] == "living"
    assert body["concepts"] == {}


def test_a_broad_wordnet_placing_is_kept_until_a_model_narrows_it(held: Session, monkeypatch: pytest.MonkeyPatch):
    milk = held.scalars(select(Concept).where(Concept.name == "milk")).one()
    milk.meaning = "oewn-00007846-n"  # people: nothing narrower, so it stands
    pig = held.scalars(select(Concept).where(Concept.name == "pig")).one()
    pig.meaning = "oewn-00015568-n"  # only "animals"
    held.commit()

    def down(*args: object, **options: object) -> dict[str, Any]:
        raise models.Unavailable("no server")

    monkeypatch.setattr(models, "chat", down)
    categories.place(held)
    assert (_nodes(held)["milk"], _nodes(held)["pig"]) == (("people", "wordnet"), ("animals", "broad"))
    _answer(monkeypatch, "mammals")
    categories.place(held)
    assert _nodes(held)["pig"] == ("mammals", "model")


def test_a_flag_and_a_map_need_no_reading(held: Session, monkeypatch: pytest.MonkeyPatch):
    by_name = {c.name: c for c in held.scalars(select(Concept))}
    by_name["milk"].category = "flag"
    by_name["pig"].kind = "map"
    held.commit()
    _answer(monkeypatch, "animals")
    assert categories.place(held).rule == 2
    served = categories.book(held).concepts
    assert (served[by_name["milk"].id], served[by_name["pig"].id]) == ("symbols", "places")


def test_what_changed_while_the_model_thought_is_left_alone(held: Session, monkeypatch: pytest.MonkeyPatch):
    by_name = {c.name: c for c in held.scalars(select(Concept))}
    milk, pig = by_name["milk"].id, by_name["pig"].id

    def chat(messages: list[dict[str, Any]], app: str, **options: object) -> dict[str, Any]:
        person = held.get_one(Concept, milk)
        person.node, person.node_by = "drinks", "person"
        held.get_one(Concept, pig).merged_into = milk
        held.commit()
        reply = f"Using {{id: key}}:\n{json.dumps({str(milk): 'tools', str(pig): 'tools'})}\nHope {{this}} helps."
        return {"choices": [{"message": {"content": reply}}]}

    monkeypatch.setattr(models, "chat", chat)
    assert categories.place(held).model == 0
    assert (_nodes(held)["milk"], _nodes(held)["pig"]) == (("drinks", "person"), ("", ""))


def test_a_model_that_is_down_is_not_asked_again_and_nothing_moves(held: Session, monkeypatch: pytest.MonkeyPatch):
    pig = held.scalars(select(Concept).where(Concept.name == "pig")).one()
    pig.meaning, pig.node, pig.node_by = "oewn-00015568-n", "animals", "broad"
    held.commit()
    calls: list[int] = []

    def down(*args: object, **options: object) -> dict[str, Any]:
        calls.append(1)
        raise models.Unavailable("no server")

    monkeypatch.setattr(categories, "BATCH", 1)
    monkeypatch.setattr(models, "chat", down)
    categories.place(held)  # the others still need WordNet or a model
    version = concepts.version(held)
    calls.clear()
    assert categories.place(held).unplaced > 1
    assert (len(calls), concepts.version(held)) == (1, version)


def test_a_failed_job_and_an_unreadable_reply_leave_concepts_for_next_time(
    held: Session, monkeypatch: pytest.MonkeyPatch
):
    def failed(*args: object, **options: object) -> dict[str, Any]:
        raise models.JobFailed("boom")

    monkeypatch.setattr(models, "chat", failed)
    assert categories.place(held).unplaced > 0
    monkeypatch.setattr(models, "chat", lambda *a, **k: {"choices": [{"message": {"content": "no idea {"}}]})
    assert categories.place(held).model == 0


def test_check_lists_what_the_model_would_put_elsewhere(held: Session, monkeypatch: pytest.MonkeyPatch):
    milk = held.scalars(select(Concept).where(Concept.name == "milk")).one()
    milk.node, milk.node_by = "drinks", "wordnet"
    held.commit()
    _answer(monkeypatch, "food")
    assert categories.agreement(held) == [("milk", "drinks", "food")]


def test_a_tree_listed_out_of_order_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    bad = tmp_path / "categories.toml"
    bad.write_text('[[node]]\nkey = "mammals"\nlabel = "Mammals"\nparent = "animals"\nsynsets = []\n', encoding="utf-8")
    monkeypatch.setattr(categories, "TREE", bad)
    categories.tree.cache_clear()
    with pytest.raises(ValueError, match="before its parent"):
        categories.tree()
    monkeypatch.undo()
    categories.tree.cache_clear()
