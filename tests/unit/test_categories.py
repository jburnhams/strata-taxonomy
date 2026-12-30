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
