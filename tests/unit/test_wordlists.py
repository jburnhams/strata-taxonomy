"""The word lists, pictures and meanings other apps read, over a small checkout with every way a word finds a picture."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sample_checkout import edit, write_meanings
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from taxonomy import checkout, cli, db, vocabulary, wordlists
from taxonomy.models import Meaning

LINKS = "data/meanings/links.csv"
MEANINGS = "data/meanings/meanings.csv"
RANKED = "rank,word,lemma,score\n1,pig,pig,0.9\n2,pigs,pig,0.8\n3,the,the,0.7\n"


@pytest.fixture
def held(db_session: Session, repo: Path, tmp_path: Path) -> Session:
    (repo / "domains" / "voice").rename(repo / "domains" / "learning")  # where ranked words go
    write_meanings(repo)
    checkout.import_checkout(db_session, repo)
    ranked = tmp_path / "research" / "design" / "priority-words.csv"
    ranked.parent.mkdir(parents=True)
    ranked.write_text(RANKED, encoding="utf8")
    checkout.import_ranked_words(db_session, tmp_path / "research")
    return db_session


def test_meanings_go_in_and_come_out_byte_for_byte(held: Session, repo: Path, tmp_path: Path):
    held.expire_all()
    fresh = tmp_path / "fresh"
    (fresh / "domains").mkdir(parents=True)
    written = {r.path for r in checkout.export_checkout(held, fresh)}
    assert {LINKS, MEANINGS} <= written
    assert not any("priority-words" in p for p in written)  # another repository's, and private
    for path in (LINKS, MEANINGS):
        assert (fresh / path).read_bytes() == (repo / path).read_bytes()
    assert "meanings" not in [d.name for d in vocabulary.domains(held)]


def test_a_changed_meanings_file_replaces_its_rows(held: Session, repo: Path):
    edit(repo, MEANINGS, "a farm animal", "a farm animal with a snout")
    (repo / LINKS).unlink()
    reports = {r.path: (r.entries, r.added, r.removed) for r in checkout.import_checkout(held, repo, ["meanings"])}
    assert reports == {MEANINGS: (5, 1, 1), LINKS: (0, 0, 6)}
    assert wordlists.meaning(held, "oewn-3-n").definition == "a farm animal with a snout"
    assert held.scalar(select(func.count()).select_from(Meaning)) == 5


@pytest.mark.parametrize(
    ("old", "new", "said"),
    [
        ("id,part_of_speech", "key,part_of_speech", "its columns are key, .* expected id, "),
        ("oewn-2-n,noun,animal", "oewn-1-n,noun,animal", "a meaning is listed twice"),
    ],
)
def test_a_meanings_file_that_is_wrong_is_refused(db_session: Session, repo: Path, old: str, new: str, said: str):
    write_meanings(repo)
    edit(repo, MEANINGS, old, new)
    with pytest.raises(ValueError, match=f"meanings.csv: {said}"):
        checkout.import_checkout(db_session, repo)


def test_a_list_carries_what_its_items_mean(held: Session):
    pictures = wordlists.read(held, "pictures")
    assert [(i.label, i.meaning, i.relation) for i in pictures.items] == [
        ("milk", "oewn-4-n", "exact"),
        ("pig face", "oewn-3-n", "exact"),  # a variant has its concept's meaning
        ("pig", "oewn-3-n", "exact"),
    ]
    assert set(pictures.meanings) == {"oewn-3-n", "oewn-4-n"}
    assert pictures.meanings["oewn-3-n"].words == ["pig", "hog"]
    ranked = {i.label: i for i in wordlists.read(held, "priority-words").items}
    assert ranked["pigs"].meaning == "oewn-3-n"  # by its lemma
    assert (ranked["pigs"].also, ranked["pigs"].fields["rank"]) == (["oewn-5-v"], "2")
    assert (ranked["the"].meaning, ranked["the"].also) == (None, [])  # a reader looked, and WordNet has nothing
    with pytest.raises(KeyError, match=r"no list called nope\. There are: picture-words, pictures, priority-words"):
        wordlists.read(held, "nope")


def test_a_correction_to_a_meaning_is_a_new_version_of_every_list(held: Session, repo: Path):
    before = {x.name: (x.items, x.version) for x in wordlists.lists(held)}
    assert {n: items for n, (items, _) in before.items()} == {"picture-words": 3, "pictures": 3, "priority-words": 3}
    checkout.import_checkout(held, repo)
    assert {x.name: (x.items, x.version) for x in wordlists.lists(held)} == before
    edit(repo, LINKS, "picture,10,milk,exact", "picture,10,milk,close")
    checkout.import_checkout(held, repo)
    assert not {v for _, v in before.values()} & {x.version for x in wordlists.lists(held)}


def test_a_word_finds_its_pictures_surest_first(held: Session):
    def by(name: str) -> list[tuple[str, str]]:
        return [(p.name, p.by) for p in wordlists.find(held, name).pictures]

    assert by("ship") == [("milk", "chosen")]  # whatever the word list says, however odd
    assert by("glass of milk") == [("milk", "name")]  # its heading
    assert by("Pig") == [("pig", "name")]  # its own name; "pig face" is a variant, asked for by its own
    assert by("hog") == [("pig", "meaning")]  # an alias on the word list, and the word's meaning is the picture's
    assert by("dairy") == []  # a search keyword names nothing

    hog = wordlists.find(held, "  hog ")
    assert (hog.name, [(w.list, w.label) for w in hog.words]) == ("hog", [("picture-words", "pig")])
    assert [(m.id, m.use) for m in hog.meanings] == [("oewn-3-n", "main"), ("oewn-5-v", "also")]
    beast = wordlists.find(held, "Beast")  # on no list, but WordNet has it
    assert ([(m.id, m.use) for m in beast.meanings], beast.words) == ([("oewn-2-n", None)], [])


def test_a_word_nobody_settled_means_what_its_picture_shows(held: Session, repo: Path):
    edit(repo, LINKS, "word,pig,pig,exact,oewn-3-n,main,all\nword,pig,pig,exact,oewn-5-v,also,majority\n", "")
    checkout.import_checkout(held, repo)
    assert [(m.id, m.use) for m in wordlists.find(held, "pig").meanings] == [("oewn-3-n", "main"), ("oewn-5-v", None)]


def test_a_meaning_knows_its_place_and_who_has_it(held: Session):
    pig = wordlists.meaning(held, "oewn-3-n")
    assert [m.id for m in pig.above] == ["oewn-2-n", "oewn-1-n"]
    assert ([x.id for x in pig.held_by_words], [x.id for x in pig.held_by_pictures]) == (["pig"], ["12"])
    assert [m.id for m in wordlists.meaning(held, "oewn-1-n").kinds] == ["oewn-2-n", "oewn-4-n"]
    with pytest.raises(KeyError, match="no meaning oewn-9-n"):
        wordlists.meaning(held, "oewn-9-n")


def test_ranked_words_are_refused_when_they_are_not_that_file(db_session: Session, repo: Path, tmp_path: Path):
    with pytest.raises(ValueError, match=r"it has no design/priority-words\.csv"):
        checkout.import_ranked_words(db_session, tmp_path)
    path = tmp_path / "design" / "priority-words.csv"
    path.parent.mkdir()
    path.write_text(RANKED, encoding="utf8")
    with pytest.raises(ValueError, match="Import the taxonomies repository first"):
        checkout.import_ranked_words(db_session, tmp_path)
    voice = repo / "domains" / "voice"
    voice.rename(repo / "domains" / "learning")
    checkout.import_checkout(db_session, repo)
    path.write_text("word,lemma\npig,pig\n", encoding="utf8")
    with pytest.raises(ValueError, match=r"lacks the column\(s\) rank"):
        checkout.import_ranked_words(db_session, tmp_path)
    path.write_text(RANKED + "4,pig,pig,0.1\n", encoding="utf8")
    with pytest.raises(ValueError, match="lists a word twice"):
        checkout.import_ranked_words(db_session, tmp_path)


def test_the_routes_and_the_command(client: TestClient, repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    write_meanings(repo)
    with db.session() as s:
        checkout.import_checkout(s, repo)
    assert [x["name"] for x in client.get("/api/v1/lists").json()] == ["picture-words", "pictures"]
    words = client.get("/api/v1/lists/picture-words").json()
    assert words["items"][0]["fields"]["category"] == "transport"
    assert client.get("/api/v1/find", params={"name": "pig"}).json()["pictures"][0]["name"] == "pig"
    assert client.get("/api/v1/meanings/oewn-1-n").json()["above"] == []
    missing = client.get("/api/v1/lists/nope")
    assert (missing.status_code, missing.json()["detail"][:28]) == (404, "There is no list called nope")

    assert cli.main(["find", "hog"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "  picture: pig  [by meaning]",
        "  on the list picture-words: pig",
        "  noun: a farm animal  [oewn-3-n, main]",
        "  verb: to eat greedily  [oewn-5-v, also]",
    ]
    assert cli.main(["find", "hog", "--json"]) == 0
    assert '"name": "hog"' in capsys.readouterr().out
    assert cli.main(["find", "no such thing"]) == 1
    research = tmp_path / "research" / "design"
    research.mkdir(parents=True)
    (research / "priority-words.csv").write_text(RANKED, encoding="utf8")
    with pytest.raises(SystemExit, match="there is no learning domain"):
        cli.main(["import-words", str(research.parent)])
