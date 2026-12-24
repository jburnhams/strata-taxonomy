"""The concepts apps hold assets of: what an import makes of the catalogue, and what an app adds to it."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sample_checkout import edit, write_meanings
from sqlalchemy.orm import Session

from taxonomy import checkout, concepts

CONCEPTS = "domains/pictures/concepts.csv"


@pytest.fixture
def held(db_session: Session, repo: Path) -> Session:
    write_meanings(repo)
    checkout.import_checkout(db_session, repo)
    return db_session


def _book(db: Session) -> dict[str, concepts.ConceptOut]:
    return {c.name: c for c in concepts.book(db).concepts}


def test_a_catalogue_row_is_a_concept_with_its_names_and_meaning(held: Session):
    milk = _book(held)["milk"]
    assert (milk.heading, milk.meaning, milk.subject_group) == ("glass of milk", "oewn-4-n", "food")
    assert {(n.text, n.source) for n in milk.names} == {("drink", "keyword"), ("dairy", "keyword"), ("ship", "word")}


def test_an_everyday_word_finds_the_picture_a_list_chose(held: Session):
    assert concepts.ensure(held, concepts.NewConcept(name="ship")).concept.name == "milk"


def test_a_variant_row_is_names_of_its_owner(held: Session, repo: Path):
    edit(
        repo,
        CONCEPTS,
        "id,name,heading,plural,subject_group,aliases,same_as_ids,variant_of",
        "id,name,heading,plural,subject_group,aliases,same_as_ids,variant_of,variant",
    )
    for old in ("dairy,,", '""",,12', "farm,11,"):
        edit(repo, CONCEPTS, old, old + ("," if old != '""",,12' else ",face"))
    checkout.import_checkout(held, repo)
    pig = _book(held)["pig"]
    assert ("pig face", "face") in {(n.text, n.tags) for n in pig.names}
    assert "pig face" not in _book(held)
    assert concepts.ensure(held, concepts.NewConcept(name="Pig Face")).tags == "face"


def test_an_import_keeps_ids_and_what_apps_added(held: Session, repo: Path):
    milk = _book(held)["milk"]
    concepts.add_name(held, milk.id, concepts.Name(text="moo juice"))
    concepts.add_name(held, milk.id, concepts.Name(text="calcium", source="keyword"))  # an app's own search word
    flag = concepts.ensure(held, concepts.NewConcept(name="flag of wales", kind="illustration", category="flag"))
    assert flag.created
    before = concepts.version(held)
    checkout.import_checkout(held, repo)
    assert concepts.version(held) == before  # nothing changed, so no app need read again
    edit(repo, CONCEPTS, "drink dairy", "drink")
    checkout.import_checkout(held, repo)
    now = _book(held)
    assert now["milk"].id == milk.id
    assert {n.text for n in now["milk"].names} == {"drink", "moo juice", "calcium", "ship"}
    assert now["flag of wales"].id == flag.concept.id
    assert concepts.version(held) > before


def test_ensure_fills_blanks_and_never_overwrites(held: Session):
    got = concepts.ensure(
        held,
        concepts.NewConcept(
            name="milk", heading="other", description="A white drink.", names=[concepts.Name(text="milks")]
        ),
    )
    assert not got.created
    assert (got.concept.heading, got.concept.description) == ("glass of milk", "A white drink.")
    assert "milks" in {n.text for n in got.concept.names}


def test_merging_keeps_both_ids_and_names(held: Session, repo: Path):
    a = concepts.ensure(held, concepts.NewConcept(name="aeroplane")).concept
    b = concepts.ensure(
        held, concepts.NewConcept(name="airplane", names=[concepts.Name(text="jet", source="keyword")])
    ).concept
    merged = concepts.merge(held, a.id, b.id, ["side-view"])
    assert merged.merged == {b.id: "side-view"}
    assert {(n.text, n.tags, n.source) for n in merged.names} == {
        ("airplane", "side-view", "merged"),
        ("jet", "side-view", "merged-word"),
    }
    assert concepts.one(held, b.id).id == a.id
    again = concepts.ensure(held, concepts.NewConcept(name="airplane", strict=True))
    assert (again.concept.id, again.created) == (a.id, False)
    pig, milk = _book(held)["pig"], _book(held)["milk"]
    concepts.merge(held, milk.id, pig.id)
    checkout.import_checkout(held, repo)  # the catalogue still lists both: the merge holds
    assert "pig" not in _book(held)
    assert "farm" in {n.text for n in _book(held)["milk"].names}


def test_a_change_is_only_what_is_given_and_bad_ones_are_refused(held: Session):
    milk = _book(held)["milk"]
    got = concepts.change(held, milk.id, concepts.Change(variants="container: glass carton"))
    assert (got.variants, got.heading) == ("container: glass carton", "glass of milk")
    with pytest.raises(ValueError, match="merge the two"):
        concepts.change(held, milk.id, concepts.Change(name="pig"))
    with pytest.raises(ValueError, match="needs a name"):
        concepts.ensure(held, concepts.NewConcept(name=" "))
    with pytest.raises(KeyError):
        concepts.one(held, 9999)
    concepts.remove_name(held, milk.id, "dairy")
    with pytest.raises(KeyError):
        concepts.remove_name(held, milk.id, "dairy")


def test_the_api_reads_and_writes_concepts(client: TestClient):
    made = client.post("/api/v1/concepts", json={"name": "Bench", "names": [{"text": "park bench"}]}).json()
    i = made["concept"]["id"]
    version = client.get("/api/v1/concepts/version").json()["version"]
    assert client.get("/api/v1/concepts").json()["concepts"][0]["name"] == "bench"
    assert client.patch(f"/api/v1/concepts/{i}", json={"category": "street"}).json()["category"] == "street"
    assert len(client.post(f"/api/v1/concepts/{i}/names", json={"text": "seat"}).json()["names"]) == 2
    assert len(client.delete(f"/api/v1/concepts/{i}/names", params={"text": "seat"}).json()["names"]) == 1
    other = client.post("/api/v1/concepts", json={"name": "pew"}).json()["concept"]["id"]
    assert client.post(f"/api/v1/concepts/{i}/merge", json={"other": other}).json()["merged"] == {str(other): ""}
    assert client.get(f"/api/v1/concepts/{other}").json()["id"] == i
    assert client.get("/api/v1/concepts/version").json()["version"] > version


def test_a_concept_the_catalogue_turns_into_a_variant_is_merged(held: Session, repo: Path):
    edit(repo, CONCEPTS, "drink dairy,,", "drink dairy,,12")
    milk = _book(held)["milk"]
    checkout.import_checkout(held, repo)
    assert milk.id in _book(held)["pig"].merged
