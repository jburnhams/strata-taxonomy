"""Word lists written here: switched once, edited with rules, a record and an undo, and published as a copy."""

import json
from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sample_checkout import write_meanings
from sqlalchemy import event
from sqlalchemy.orm import ORMExecuteState, Session

from taxonomy import checkout, cli, db, master, wordlists, words

LIST = "picture-words"
PATH = "domains/learning/wordlists/picture-words.csv"
ROWS = (
    "id,word,aliases,category,related_confusables,differs,tier,picture_ref,status\n"
    "pig,pig,,animal,,,0,pig,candidate\n"
    "hog,hog,,animal,,,1,pig,candidate\n"
)


@pytest.fixture
def held(db_session: Session, repo: Path) -> Session:
    (repo / "domains" / "voice").rename(repo / "domains" / "learning")
    write_meanings(repo)
    (repo / PATH).write_text(ROWS, encoding="utf8")
    checkout.import_checkout(db_session, repo)
    master.switch(db_session, LIST)
    return db_session


def _edit(s: Session, *words_: master.WordEdit) -> master.Edited:
    version = wordlists.read(s, LIST).version
    return master.edit(s, LIST, master.Edit(version=version, who="A", why="test", words=list(words_)))


def _items(s: Session) -> dict[str, wordlists.ListItem]:
    return {i.id: i for i in wordlists.read(s, LIST).items}


def test_an_edit_is_served_recorded_published_and_kept_by_an_import(held: Session, repo: Path):
    before = wordlists.read(held, LIST).version
    assert [w.word for w in words.search(held, listed=LIST).items] == ["hog", "pig"]
    done = _edit(
        held,
        master.WordEdit(id="boar", fields={"word": "boar", "category": "animal", "tier": "2", "picture_ref": "pig"}),
        master.WordEdit(id="pig", fields={"tier": "1"}, skills=["english.oral.x"], sources=[{"framework": "f"}]),
    )
    assert done.words == ["boar", "pig"]
    assert done.version != before
    assert _items(held)["pig"].fields["tier"] == "1"
    assert _items(held)["pig"].skills == ["english.oral.x"]
    assert "boar" in [w.word for w in words.search(held, listed=LIST).items]
    assert {(c.id, c.before is None) for c in master.changes(held, LIST)} == {("boar", True), ("pig", False)}

    checkout.import_checkout(held, repo)  # the checkout still has the old file
    assert "boar" in _items(held)
    checkout.export_checkout(held, repo, ["learning"])
    assert "boar,boar,,animal,,,2,pig,\n" in (repo / PATH).read_text(encoding="utf8")

    version = wordlists.read(held, LIST).version
    master.undo(held, LIST, done.batch or 0, master.Undo(version=version, who="A", why="no"))
    assert _items(held)["pig"].fields["tier"] == "0"
    assert _items(held)["pig"].skills == []
    assert _items(held)["boar"].status == "deprecated"


def test_a_pair_of_confusable_words_changes_together_and_no_change_is_no_edit(held: Session):
    with pytest.raises(ValueError, match="does not say so back"):
        _edit(held, master.WordEdit(id="pig", fields={"related_confusables": "hog", "differs": "pink"}))
    assert "related_confusables" not in _items(held)["pig"].fields
    done = _edit(
        held,
        master.WordEdit(id="pig", fields={"related_confusables": "hog", "differs": "pink"}),
        master.WordEdit(id="hog", fields={"related_confusables": "pig", "differs": "hairy"}),
    )
    assert done.batch
    assert _edit(held, master.WordEdit(id="pig", fields={"tier": "0"})).batch is None


@pytest.mark.parametrize(
    ("word", "said"),
    [
        (master.WordEdit(id="pig", fields={"tier": "9"}), "tier is 0"),
        (master.WordEdit(id="pig", fields={"word": "hog"}), "names two words"),
        (master.WordEdit(id="pig", fields={"picture_ref": "yak"}), "no picture called"),
        (master.WordEdit(id="pig", fields={"status": "gone"}), "status is one of"),
        (master.WordEdit(id="pig", fields={"word": ""}), "a word is needed"),
        (master.WordEdit(id="pig", fields={"size": "1"}), "no column size"),
        (master.WordEdit(id="pig", fields={"id": "sow"}), "never changes"),
        (master.WordEdit(id="Big Pig"), "is not an id"),
    ],
)
def test_a_wrong_edit_is_refused_whole(held: Session, word: master.WordEdit, said: str):
    with pytest.raises(ValueError, match=said):
        _edit(held, word)
    assert _items(held)["pig"].fields["tier"] == "0"
    assert master.changes(held, LIST) == []


def test_refusals(held: Session, repo: Path):
    stale = master.Edit(version="old", who="A", why="x", words=[master.WordEdit(id="pig")])
    with pytest.raises(ValueError, match="has changed since"):
        master.edit(held, LIST, stale)
    with pytest.raises(KeyError):
        master.switch(held, "nothing")
    with pytest.raises(KeyError):
        master.undo(held, LIST, 99, master.Undo(version="v", who="A", why="x"))
    first = _edit(held, master.WordEdit(id="pig", fields={"tier": "1"}))
    _edit(held, master.WordEdit(id="pig", fields={"tier": "2"}))
    with pytest.raises(ValueError, match="Changed since that edit"):
        master.undo(held, LIST, first.batch or 0, master.Undo(version="v", who="A", why="x"))
    with pytest.raises(ValueError, match="not published"):
        master.switch(held, LIST, False)
    master.switch(held, LIST, False, force=True)
    with pytest.raises(ValueError, match="switch it first"):
        _edit(held, master.WordEdit(id="pig", fields={"tier": "0"}))


def _research(tmp_path: Path, skills: list[str]) -> Path:
    folder = tmp_path / "research" / "curriculum" / "wordlists"
    folder.mkdir(parents=True, exist_ok=True)
    data = {"wordlist": LIST, "words": [{"id": "pig", "sources": [{"framework": "f"}], "skills": skills}]}
    (folder / f"{LIST}-provenance.json").write_text(json.dumps(data), encoding="utf8")
    return tmp_path / "research"


def test_provenance_is_taken_in_once_and_replaced_only_when_asked(held: Session, tmp_path: Path):
    assert master.import_provenance(held, _research(tmp_path, ["a"])) == {LIST: 1}
    assert master.import_provenance(held, _research(tmp_path, ["b"])) == {LIST: 0}
    assert _items(held)["pig"].skills == ["a"]
    assert master.import_provenance(held, _research(tmp_path, ["b"]), replace=True) == {LIST: 1}
    assert _items(held)["pig"].skills == ["b"]
    with pytest.raises(ValueError, match="not a checkout"):
        master.import_provenance(held, tmp_path)


def test_the_history_is_read_over_http(client: TestClient, repo: Path):
    (repo / "domains" / "voice").rename(repo / "domains" / "learning")
    (repo / PATH).write_text(ROWS, encoding="utf8")
    with db.session() as s:
        checkout.import_checkout(s, repo)
        master.switch(s, LIST)
        _edit(s, master.WordEdit(id="pig", fields={"tier": "1"}))
    url = f"/api/lists/{LIST}/changes"
    assert client.get(url).json()[0]["id"] == "pig"
    assert client.post(url, json={}).status_code == 405  # no writing over HTTP: the app has no login


def _just_before_the_claim(s: Session, act: Callable[[Session], object]) -> None:
    """Commit `act` in another session once `s` has passed the version check and is about to claim the revision."""
    done: list[bool] = []

    def hook(state: ORMExecuteState) -> None:
        if state.is_update and not done:
            done.append(True)
            with Session(s.get_bind()) as other:
                act(other)

    event.listen(s, "do_orm_execute", hook)


@pytest.mark.parametrize(
    "first",
    [
        lambda s: _edit(s, master.WordEdit(id="hog", fields={"tier": "2"})),
        lambda s: master.switch(s, LIST, False, force=True),
    ],
    ids=["another edit", "a switch back"],
)
def test_an_edit_that_is_beaten_to_the_claim_is_refused(held: Session, first: Callable[[Session], object]):
    version = wordlists.read(held, LIST).version
    held.commit()
    _just_before_the_claim(held, first)
    stale = master.Edit(version=version, who="A", why="x", words=[master.WordEdit(id="pig", fields={"tier": "3"})])
    with pytest.raises(ValueError, match="read it again"):
        master.edit(held, LIST, stale)
    assert _items(held)["pig"].fields["tier"] == "0"


def test_undo_gives_back_phonics_that_an_edit_cleared(held: Session):
    _edit(held, master.WordEdit(id="pig", phonics={"onset": "p"}))
    cleared = _edit(held, master.WordEdit(id="pig", phonics={}))
    version = cleared.version
    master.undo(held, LIST, cleared.batch or 0, master.Undo(version=version, who="A", why="x"))
    assert _items(held)["pig"].phonics == {"onset": "p"}


def test_an_edit_can_be_undone_once_its_successor_is(held: Session):
    first = _edit(held, master.WordEdit(id="pig", fields={"tier": "1"}))
    second = _edit(held, master.WordEdit(id="pig", fields={"tier": "2"}))
    for batch in (second.batch, first.batch):
        version = wordlists.read(held, LIST).version
        master.undo(held, LIST, batch or 0, master.Undo(version=version, who="A", why="x"))
    assert _items(held)["pig"].fields["tier"] == "0"


def test_other_lists_keep_their_columns_and_start_empty(db_session: Session, repo: Path):
    home = repo / "domains" / "learning" / "wordlists"
    (repo / "domains" / "voice").rename(repo / "domains" / "learning")
    (home / "key-concepts.csv").write_text("id,word,group,level,status\n", encoding="utf8")
    checkout.import_checkout(db_session, repo)
    master.switch(db_session, "key-concepts")
    version = wordlists.read(db_session, "key-concepts").version
    wrong = master.WordEdit(id="head", fields={"word": "head", "level": "4"})
    asked = master.Edit(version=version, who="A", why="x", words=[wrong])
    with pytest.raises(ValueError, match=r"group is needed.*level is 1, 2 or 3"):
        master.edit(db_session, "key-concepts", asked)
    asked.words = [master.WordEdit(id="head", fields={"word": "head", "group": "body", "level": "1"})]
    assert master.edit(db_session, "key-concepts", asked).words == ["head"]


def test_what_cannot_be_switched_or_read(db_session: Session, repo: Path, tmp_path: Path):
    write_meanings(repo)
    checkout.import_checkout(db_session, repo)
    with pytest.raises(KeyError):
        master.switch(db_session, "meanings")
    master.switch(db_session, LIST)
    (repo / "domains" / "voice" / "wordlists" / f"{LIST}.csv").write_bytes(b"\xff")
    checkout.import_checkout(db_session, repo)  # the switched file is not even read
    folder = tmp_path / "research" / "curriculum" / "wordlists"
    folder.mkdir(parents=True)
    bad = {"wordlist": LIST, "words": [{"id": "pig", "skills": "all"}]}
    (folder / f"{LIST}-provenance.json").write_text(json.dumps(bad), encoding="utf8")
    with pytest.raises(ValueError, match="skills"):
        master.import_provenance(db_session, tmp_path / "research")


def test_giving_a_list_back_moves_its_version(held: Session, repo: Path):
    _edit(held, master.WordEdit(id="pig", fields={"tier": "1"}))
    edited = wordlists.read(held, LIST).version
    master.switch(held, LIST, False, force=True)
    checkout.import_checkout(held, repo)
    assert _items(held)["pig"].fields["tier"] == "0"
    assert wordlists.read(held, LIST).version != edited


def test_undo_takes_away_phonics_that_were_not_there(held: Session):
    done = _edit(held, master.WordEdit(id="pig", phonics={"onset": "p"}))
    version = wordlists.read(held, LIST).version
    master.undo(held, LIST, done.batch or 0, master.Undo(version=version, who="A", why="x"))
    assert _items(held)["pig"].phonics is None


def test_a_list_without_status_takes_no_new_words(db_session: Session, repo: Path):
    (repo / "domains" / "voice").rename(repo / "domains" / "learning")
    (repo / PATH).write_text("id,word\npig,pig\n", encoding="utf8")
    checkout.import_checkout(db_session, repo)
    master.switch(db_session, LIST)
    with pytest.raises(ValueError, match="no status column"):
        _edit(db_session, master.WordEdit(id="hog", fields={"word": "hog"}))


def test_the_commands(db_env: str, repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    (repo / "domains" / "voice").rename(repo / "domains" / "learning")
    (repo / PATH).write_text(ROWS, encoding="utf8")
    with db.session() as s:
        checkout.import_checkout(s, repo)
    who = ["--who", "A", "--why", "x"]
    assert cli.main(["switch", LIST]) == 0
    assert cli.main(["import-provenance", str(_research(tmp_path, ["a"]))]) == 0
    assert cli.main(["word", "set", LIST, "pig", "tier=1", *who]) == 0
    assert cli.main(["word", "set", LIST, "pig", "tier=1", *who]) == 0
    with pytest.raises(SystemExit, match="column=value"):
        cli.main(["word", "set", LIST, "pig", "tier", *who])
    assert cli.main(["word", "undo", LIST, "1", *who]) == 0
    assert cli.main(["word", "changes", LIST]) == 0
    assert cli.main(["switch", LIST, "--back", "--force"]) == 0
    out = capsys.readouterr().out
    assert "edit 1: pig" in out
    assert "nothing to change" in out


def test_a_bar_separates_ids_and_aliases_as_the_rules_read_them(held: Session):
    _edit(
        held,
        master.WordEdit(id="pig", fields={"aliases": "swine|porker", "related_confusables": "hog", "differs": "pink"}),
        master.WordEdit(id="hog", fields={"related_confusables": "pig", "differs": "hairy"}),
    )
    pig = next(e for e in master._file(held, LIST).entries if e.key == "pig")
    assert {n.text for n in pig.names} >= {"swine", "porker"}
    with pytest.raises(ValueError, match="names two words"):
        _edit(held, master.WordEdit(id="hog", fields={"aliases": "porker|boar"}))
    with pytest.raises(ValueError, match="does not say so back"):
        _edit(held, master.WordEdit(id="pig", fields={"related_confusables": "hog|nothing"}))


def test_skills_added_later_block_an_earlier_undo_until_they_are_undone(held: Session):
    add = master.WordEdit(id="sow", fields={"word": "sow", "tier": "1", "picture_ref": "pig", "status": "candidate"})
    first = _edit(held, add)
    second = _edit(held, master.WordEdit(id="sow", skills=["phonics"]))
    version = second.version
    with pytest.raises(ValueError, match="Changed since that edit"):
        master.undo(held, LIST, first.batch or 0, master.Undo(version=version, who="A", why="x"))
    version = master.undo(held, LIST, second.batch or 0, master.Undo(version=version, who="A", why="x")).version
    master.undo(held, LIST, first.batch or 0, master.Undo(version=version, who="A", why="x"))
    assert _items(held)["sow"].status == "deprecated"
