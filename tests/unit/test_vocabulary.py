from pathlib import Path

import pytest
from sample_checkout import ENTRIES
from sqlalchemy.orm import Session

from taxonomy import checkout, vocabulary


@pytest.fixture
def db(db_session: Session, repo: Path) -> Session:
    checkout.import_checkout(db_session, repo)
    return db_session


def found(db: Session, q: str, **narrow: str) -> list[str]:
    return [f"{h.domain}/{h.key}" for h in vocabulary.search(db, q, **narrow).items]  # type: ignore[arg-type]


def test_domains_say_what_they_hold(db: Session):
    agents, pictures, voice = vocabulary.domains(db)
    assert agents.purpose == "to name the concepts of agent design once, and sort every mechanism by three questions."
    assert (agents.terms, agents.approved, agents.candidates, agents.facets) == (2, 1, 1, 1)
    assert (pictures.pictures, pictures.words, voice.words, voice.purpose) == (3, 0, 3, "")
    assert [(f.slug, f.entries, f.exported) for f in agents.files] == [("facets", 1, True), ("glossary", 2, True)]
    assert agents.files[0].changed.utcoffset() is not None
    assert vocabulary.count(db) == ENTRIES


def test_the_best_answer_comes_first(db: Session):
    # the label, then another name, then a label that starts with it; a keyword is only a weak match
    assert found(db, "pig") == ["pictures/12", "voice/pig", "pictures/11"]
    assert found(db, "Glass-of-milk") == ["pictures/10"]
    assert found(db, "dairy") == ["pictures/10"]
    assert found(db, "scores what an agent does on chosen") == ["agents/eval"]  # across a wrapped line
    assert found(db, "%") == []
    hit = vocabulary.search(db, "NUDGE").items[0]
    assert (hit.label, hit.found_by) == ("steer", vocabulary.OtherName(kind="alias", text="nudge"))
    assert vocabulary.search(db, "dairy").items[0].found_by == vocabulary.OtherName(kind="keyword", text="dairy")
    assert vocabulary.search(db, "swi").items[0].found_by == vocabulary.OtherName(kind="alias", text="swine")
    assert vocabulary.search(db, "repeatable test").items[0].found_by is None


def test_a_search_can_be_narrowed(db: Session):
    assert found(db, "eval") == ["agents/eval", "pictures/eval"]
    assert found(db, "eval", domain="pictures") == ["pictures/eval"]
    assert found(db, "", kind="facet") == ["agents/area"]
    assert found(db, "", status="deprecated") == ["voice/style"]


def test_pages_join_up_whatever_the_order(db: Session):
    for q in ("", "i"):
        whole = [h.id for h in vocabulary.search(db, q).items]
        assert len(whole) > 4
        paged: list[int] = []
        after: int | None = None
        while True:
            page = vocabulary.search(db, q, after=after, limit=2)
            paged += [h.id for h in page.items]
            if page.next is None:
                break
            after = int(page.next)
        assert paged == whole
    with pytest.raises(ValueError, match="The list has changed"):
        vocabulary.search(db, after=9999)


def test_an_entry_has_its_links_both_ways(db: Session):
    steer = vocabulary.entry(db, "agents", "glossary", "steer")
    links = [(x.kind, x.domain, x.file, x.key, x.label) for x in steer.links]
    assert links == [
        ("Related", "agents", "glossary", "eval", "eval"),
        ("Related", "agents", "glossary", "gone", None),
        ("Facet", "agents", "facets", "area", "Area"),
        ("Matches", "voice", "glossary", "style", "Style"),
    ]
    assert [(x.kind, x.label) for x in steer.linked_from] == [("Broader", "eval"), ("Values", "Area")]
    assert [(n.kind, n.text) for n in steer.names] == [
        ("alias", "nudge"),
        ("alias", "mid-run message"),
        ("hidden", "steerring"),
    ]
    assert steer.fields[-1].value == "2026-11-26 added. A long note that goes on over a second line."
    # a link that uses a domain's old name reaches it by its new one
    assert [x.label for x in vocabulary.entry(db, "voice", "glossary", "style").links] == ["eval"]


def test_pictures_and_words_are_entries_too(db: Session):
    face = vocabulary.entry(db, "pictures", "concepts", "11")
    assert [(x.kind, x.label) for x in face.links] == [("Variant of", "pig")]
    assert [(x.kind, x.label) for x in face.linked_from] == [("Same as", "pig")]
    assert [(n.kind, n.text) for n in face.names] == [("keyword", "bacon"), ("keyword", '"ham"'), ("plural", "pigs")]
    milk = vocabulary.entry(db, "pictures", "concepts", "10")
    assert ("alias", "glass of milk") in [(n.kind, n.text) for n in milk.names]
    pig = vocabulary.entry(db, "voice", "picture-words", "pig")
    assert (pig.kind, pig.status, pig.description) == ("word", "approved", "animal")
    assert [(o.domain, o.file, o.key) for o in pig.same_word] == [("pictures", "concepts", "12")]
    ship = vocabulary.entry(db, "voice", "picture-words", "ship")
    assert [(x.kind, x.label) for x in ship.links] == [("Confusable with", "boat")]


def test_a_nested_list_keeps_its_lines(db: Session):
    area = vocabulary.entry(db, "agents", "facets", "area")
    notes = next(f.value for f in area.fields if f.name == "Value notes")
    assert notes == "- `steer`: redirecting a run\n- `eval`: testing"


def test_an_entry_that_is_not_there(db: Session):
    with pytest.raises(KeyError, match="There is no gone in agents/glossary"):
        vocabulary.entry(db, "agents", "glossary", "gone")
