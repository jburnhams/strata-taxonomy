"""What a request means: by name, with a variant, by meaning, and as a place."""

import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sample_checkout import write_meanings
from sqlalchemy.orm import Session
from strata_python.clients import models

from taxonomy import checkout, cli, concepts, understanding

# What each text is "about", so near is something a test can say: the first word found wins.
AXES = ("milk", "drink", "cat", "torch")


def _embed(texts: Sequence[str], app: str, **kw: Any) -> models.TextEmbeddings:
    vectors = [[1.0 if axis in text else 0.01 for axis in AXES] for text in texts]
    return models.TextEmbeddings(vectors, kw.get("model") or "model-a", len(AXES))


def _down(*args: Any, **kw: Any) -> models.TextEmbeddings:
    raise models.Unavailable("down")


@pytest.fixture(autouse=True)
def embedder(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(models, "embed_text", _embed)


@pytest.fixture
def held(db_session: Session, repo: Path) -> Session:
    write_meanings(repo)
    checkout.import_checkout(db_session, repo)
    concepts.ensure(db_session, concepts.NewConcept(name="apple", variants="cut: whole sliced"))
    return db_session


def _ask(db: Session, request: str, **kw: Any) -> understanding.Understood:
    return understanding.understand(db, understanding.Ask(request=request, **kw))


def _id(db: Session, name: str) -> int:
    return next(c.id for c in concepts.book(db).concepts if c.name == name)


def test_a_name_and_a_variant_are_read_without_a_model(held: Session, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(models, "embed_text", _down)
    milk = _ask(held, "Glass of  Milk", meaning=False)
    assert (milk.concept_id, milk.how, milk.meaning_available) == (_id(held, "milk"), "name", True)
    sliced = _ask(held, "sliced apple", meaning=False)
    assert (sliced.concept_id, sliced.tags, sliced.how) == (_id(held, "apple"), "sliced", "variant")
    assert _ask(held, "enormous apple", meaning=False).concept_id is None
    assert concepts.book(held).called["apple"] == (_id(held, "apple"), "")
    with pytest.raises(ValueError, match="Say what"):
        _ask(held, "  ")


def test_meaning_finds_the_nearest_of_what_the_app_has(held: Session):
    assert not _ask(held, "a drink").meaning_available  # nothing embedded yet
    done = understanding.embed(held)
    assert (done.embedded, done.up_to_date, done.model) == (len(concepts.book(held).concepts), 0, "model-a")
    assert not understanding.stale(held)
    assert understanding.embed(held).embedded == 0
    got = _ask(held, "milk please")
    assert got.meaning_available
    assert got.nearest[0].name == "milk"
    assert got.nearest[0].close
    apple = _id(held, "apple")
    assert [n.concept_id for n in _ask(held, "milk", among=[apple, 9999]).nearest] == [apple]


def test_a_changed_or_merged_concept_is_embedded_again(held: Session):
    understanding.embed(held)
    other = concepts.ensure(held, concepts.NewConcept(name="moo juice")).concept
    assert understanding.stale(held)
    assert understanding.embed(held).embedded == 1
    concepts.merge(held, _id(held, "milk"), other.id, [])
    understanding.embed(held)
    assert other.id not in [n.concept_id for n in _ask(held, "milk", limit=50).nearest]


def test_a_new_default_model_takes_every_vector(held: Session, monkeypatch: pytest.MonkeyPatch):
    understanding.embed(held)

    def newer(texts: Sequence[str], app: str, **kw: Any) -> models.TextEmbeddings:
        made = _embed(texts, app, **kw)
        return models.TextEmbeddings(made.vectors, kw.get("model") or "model-b", made.dim)

    monkeypatch.setattr(models, "embed_text", newer)
    concepts.ensure(held, concepts.NewConcept(name="yak"))
    done = understanding.embed(held)
    assert (done.model, done.up_to_date) == ("model-b", 0)


def test_models_being_down_is_said_and_names_still_answer(held: Session, monkeypatch: pytest.MonkeyPatch):
    understanding.embed(held)
    monkeypatch.setattr(models, "embed_text", _down)
    got = _ask(held, "milk")
    assert (got.how, got.meaning_available) == ("name", False)
    assert [(n.name, n.distance, n.words) for n in got.nearest] == [("milk", None, True)]  # words still rank
    concepts.ensure(held, concepts.NewConcept(name="yak"))
    understanding.refresh(held.get_bind().engine)  # tried again later
    assert understanding.stale(held)


@pytest.mark.parametrize(
    ("request_", "name"),
    [("France", "France"), ("map of the USA", "United States"), ("flag of Britain", "United Kingdom"),
     ("Europe map", "Europe"), ("a map of Wales", "Wales"), ("treasure map", None), ("it", None),
     ("a red bus in France", "France"), ("show me a flag of the United Kingdom please", "United Kingdom"),
     ("the hills of Northern Ireland", "Northern Ireland"), ("give us a cat", None), ("us", "United States")],
)  # fmt: skip
def test_a_place_is_recognised(request_: str, name: str | None):
    found = understanding.place(request_)
    assert (found and found.name) == name


def test_over_http_the_answer_brings_the_vectors_up_to_date(client: TestClient):
    client.post("/api/v1/concepts", json={"name": "cat"}).raise_for_status()
    first = client.post("/api/v1/understand", json={"request": "cat"}).json()
    assert (first["how"], first["meaning_available"]) == ("name", False)
    for thread in threading.enumerate():
        if thread.name == "embed-concepts":
            thread.join(5)
    again = client.post("/api/v1/understand", json={"request": "cat"}).json()
    assert again["meaning_available"]
    assert [n["name"] for n in again["nearest"]] == ["cat"]
    assert any(p["name"] == "France" for p in client.get("/api/v1/places").json())
    assert client.get("/api/v1/concepts").json()["called"]["cat"]


def test_a_waiting_model_holds_neither_the_caller_nor_a_stop(held: Session, monkeypatch: pytest.MonkeyPatch):
    reached, release, on = threading.Event(), threading.Event(), []

    def slow(engine: object) -> None:
        on.append(threading.current_thread().daemon)
        reached.set()
        release.wait(5)

    monkeypatch.setattr(understanding, "refresh", slow)
    understanding.refresh_behind(held.get_bind().engine)  # returns while the other thread still waits
    assert reached.wait(5)
    assert on == [True]
    release.set()


def test_no_transaction_is_held_while_the_model_is_awaited(held: Session, monkeypatch: pytest.MonkeyPatch):
    open_during_the_wait: list[bool] = []

    def waiting(texts: Sequence[str], app: str, **kw: Any) -> models.TextEmbeddings:
        open_during_the_wait.append(held.in_transaction())
        return _embed(texts, app, **kw)

    monkeypatch.setattr(models, "embed_text", waiting)
    monkeypatch.setattr(understanding, "STEP", 2)
    understanding.embed(held)
    assert open_during_the_wait
    assert not any(open_during_the_wait)


def test_a_busy_model_leaves_the_words_answering(held: Session, monkeypatch: pytest.MonkeyPatch):
    understanding.embed(held)

    asked: list[object] = []

    def busy(*args: Any, **kw: Any) -> models.TextEmbeddings:
        asked.append(args[0])
        raise TimeoutError("job 1 is still queued")

    monkeypatch.setattr(models, "embed_text", busy)
    got = _ask(held, "milk")
    assert (got.how, got.meaning_available) == ("name", False)
    concepts.ensure(held, concepts.NewConcept(name="yak"))
    held.commit()
    asked.clear()
    understanding.refresh(held.get_bind().engine)  # gives up quietly, to try again later
    assert len(asked) == 1
    assert understanding.stale(held)


def test_the_command_embeds(client: TestClient, capsys: pytest.CaptureFixture[str]):
    client.post("/api/v1/concepts", json={"name": "cat"}).raise_for_status()
    assert cli.main(["embed"]) == 0
    assert "embedded 1 concepts with model-a" in capsys.readouterr().out


def test_an_exact_word_and_meaning_rank_together(held: Session):
    for name in ("double-decker bus", "red panda", "tram"):
        concepts.ensure(held, concepts.NewConcept(name=name))
    by_words = _ask(held, "red buses", limit=3).nearest
    assert {n.name for n in by_words} >= {"double-decker bus", "red panda"}
    assert all(n.distance is None for n in by_words)
    understanding.embed(held)
    got = _ask(held, "milk in a glass", limit=1).nearest[0]
    assert (got.name, got.words, got.close) == ("milk", True, True)


def test_what_was_embedded_is_kept_when_a_later_step_fails(held: Session, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(understanding, "STEP", 2)
    calls: list[int] = []

    def once(texts: Sequence[str], app: str, **kw: Any) -> models.TextEmbeddings:
        calls.append(1)
        if len(calls) > 1:
            raise models.Unavailable("down")
        return _embed(texts, app, **kw)

    monkeypatch.setattr(models, "embed_text", once)
    with pytest.raises(models.Unavailable):
        understanding.embed(held)
    monkeypatch.setattr(models, "embed_text", _embed)
    done = understanding.embed(held)
    assert done.up_to_date == 2
    assert not understanding.stale(held)
