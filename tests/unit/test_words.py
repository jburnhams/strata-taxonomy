"""Words by sound, rhyme, spelling and level, over small word lists in both lists' habits of writing IPA."""
# ruff: noqa: RUF001, RUF003 - IPA letters, such as ɑ and ɡ, are the point here

import contextlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sample_checkout import write_meanings
from sqlalchemy import update
from sqlalchemy.orm import Session
from strata_python.db.web import db_session

from taxonomy import checkout, cli, db, pronunciation, words
from taxonomy.models import File

# The picture words mark stress and write /æ/; the ranked words do neither.
PICTURES = (
    "id,word,ipa,syllables,tier,picture_ref\n"
    "cat,cat,/kæt/,1,0,cat face\n"
    "monkey,monkey,/ˈmʌŋki/,2,1,monkey\n"
    "donkey,donkey,/ˈdɒŋki/,2,2,\n"
    "banana,banana,/bəˈnɑːnə/,3,1,banana\n"
)
RANKED = (
    "rank,word,lemma,ipa,syllables,correspondences,phase,aoa_years\n"
    "1,the,the,ðə,1,th=ð e=ə,tricky,3.1\n"
    "2,hat,hat,hat,1,h=h a=a t=t,2,3.9\n"
    "3,cat,cat,kat,1,c=k a=a t=t,2,3.0\n"
    "4,ship,ship,ʃɪp,1,sh=ʃ i=ɪ p=p,3,5.5\n"
    "5,fish,fish,fɪʃ,1,f=f i=ɪ sh=ʃ,3,\n"
    "6,happy,happy,hapɪ,2,h=h a=a pp=p y=ɪ,5,3.5\n"
)


@pytest.fixture
def held(db_session: Session, repo: Path, tmp_path: Path) -> Session:
    (repo / "domains" / "voice").rename(repo / "domains" / "learning")
    (repo / "domains" / "learning" / "wordlists" / "picture-words.csv").write_text(PICTURES, encoding="utf8")
    write_meanings(repo)
    checkout.import_checkout(db_session, repo)
    ranked = tmp_path / "research" / "design" / "priority-words.csv"
    ranked.parent.mkdir(parents=True)
    ranked.write_text(RANKED, encoding="utf8")
    checkout.import_ranked_words(db_session, tmp_path / "research")
    return db_session


def found(db: Session, **asked: object) -> list[str]:
    return [w.word for w in words.search(db, **asked).items]  # pyright: ignore[reportArgumentType]


@pytest.mark.parametrize(
    ("ipa", "syllables", "rhyme"),
    [
        ("/kæt/", 1, "at"),
        ("kat", 1, "at"),
        ("/bəˈnɑːnə/", 3, "ɑːnə"),
        ("/ˈfaɪər ˈendʒɪn/", 4, "endʒɪn"),
        ("hapɪ", 2, None),
    ],
)
def test_a_rhyme_starts_at_the_stressed_vowel(ipa: str, syllables: int, rhyme: str | None):
    read = words.read_sounds(ipa, syllables)
    assert (None if read.rhyme_from is None else "".join(read.sounds[read.rhyme_from :])) == rhyme


def test_one_word_is_put_together_from_its_lists(held: Session):
    cat = next(w for w in words.search(held).items if w.word == "cat")
    assert sorted(r.list for r in cat.lists) == ["picture-words", "priority-words"]
    assert (cat.sounds, cat.rhyme, cat.pictured) == (["k", "a", "t"], "at", True)
    assert cat.spellings == ["c=k", "a=a", "t=t"]


def test_search_by_sound_and_where_it_is(held: Session):
    assert found(held, sound="sh") == ["ship", "fish"]
    assert found(held, sound="ʃ", where="start") == ["ship"]
    assert found(held, sound="/ʃ/", where="end") == ["fish"]
    assert found(held, sound="ŋ", where="middle") == ["donkey", "monkey"]
    assert found(held, sound="æt") == ["hat", "cat"]


def test_search_by_rhyme_spelling_and_syllables(held: Session):
    assert found(held, rhymes_with="Cat") == ["hat"]
    assert found(held, rhymes_with="monkey") == []  # donkey's is another vowel
    assert found(held, spelling="sh") == ["ship", "fish"]
    assert found(held, syllables=3) == ["banana"]


def test_search_by_level_phase_age_and_picture(held: Session):
    assert sorted(found(held, listed="picture-words", level=1)) == ["banana", "cat", "monkey"]
    assert found(held, phase="3") == ["ship", "fish"]
    assert found(held, max_age=3.5) == ["the", "cat", "happy"]
    assert "donkey" not in found(held, pictured=True)
    assert "donkey" in found(held, pictured=False)


def test_american_words_are_left_out_unless_asked_for(held: Session, repo: Path):
    lists = repo / "domains" / "learning" / "wordlists"
    (lists / "american-words.csv").write_text("id,word,british,status\nship,ship,boat,candidate\n", encoding="utf8")
    checkout.import_checkout(held, repo)
    assert "ship" not in found(held)
    ship = next(w for w in words.search(held, american=True).items if w.word == "ship")
    assert (ship.british, [r.list for r in ship.lists]) == ("boat", ["priority-words"])


def test_american_words_over_http_and_on_the_command_line(client: TestClient, capsys: pytest.CaptureFixture[str]):
    assert client.get("/api/v1/words", params={"american": "true"}).status_code == 200
    assert cli.main(["words", "--american"]) == 1
    assert "nothing found" in capsys.readouterr().err


def test_pages_follow_on(held: Session):
    first = words.search(held, limit=2)
    assert [w.word for w in first.items] == ["the", "hat"]
    second = words.search(held, limit=2, after=first.next)
    assert [w.word for w in second.items] == ["cat", "ship"]


@pytest.mark.parametrize(
    ("asked", "error", "said"),
    [
        ({"sound": "xyz"}, ValueError, "is not sounds in IPA"),
        ({"after": "x"}, ValueError, "page before"),
        ({"level": 1}, ValueError, "name one with level"),
        ({"where": "top"}, ValueError, "where is one of"),
        ({"listed": "none-such"}, KeyError, "no word list called none-such"),
        ({"rhymes_with": "zebra"}, KeyError, "on no word list"),
        ({"rhymes_with": "happy"}, ValueError, "stressed"),
    ],
)
def test_what_cannot_be_answered_is_refused(held: Session, asked: dict[str, object], error: type[Exception], said: str):
    with pytest.raises(error, match=said):
        words.search(held, **asked)  # pyright: ignore[reportArgumentType]


def test_over_http(client: TestClient):
    assert client.get("/api/v1/words").json() == {"items": [], "next": None, "total": 0}
    assert client.get("/api/v1/words", params={"sound": "xyz"}).status_code == 400
    assert client.get("/api/v1/words", params={"list": "x"}).status_code == 404


def test_on_the_command_line(capsys: pytest.CaptureFixture[str], db_env: str):
    assert cli.main(["words", "--sound", "sh"]) == 1
    assert "nothing found" in capsys.readouterr().err


def test_the_command_lists_what_it_finds(
    held: Session, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(db, "session", lambda: contextlib.nullcontext(held))
    assert cli.main(["words", "--rhymes-with", "cat"]) == 0
    assert capsys.readouterr().out == "  hat  /hat/\n"
    assert cli.main(["words", "--sound", "sh", "--json"]) == 0
    assert '"total": 2' in capsys.readouterr().out


def test_words_that_start_or_end_like_another_and_their_links(held: Session, client: TestClient):
    assert "cat" not in found(held, starts_like="cat")
    assert found(held, ends_like="cat") == ["hat"]
    got = words.links(held, "cat")
    assert (got.rhymes, got.same_end) == (["hat"], ["hat"])
    held.commit()
    with pytest.raises(KeyError):
        words.links(held, "zzz")
    assert client.get("/api/v1/words/links", params={"word": "ship"}).status_code == 404  # the server's own, empty one


def test_links_over_http(held: Session, client: TestClient):
    client.app.dependency_overrides[db_session] = lambda: held  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]
    got = client.get("/api/v1/words/links", params={"word": "cat"}).json()
    assert (got["word"], got["rhymes"], got["same_end"]) == ("cat", ["hat"], ["hat"])


def test_the_table_follows_the_dictionaries_and_the_files(held: Session, monkeypatch: pytest.MonkeyPatch):
    def sounds() -> list[str]:
        return next(w.sounds for w in words.search(held, limit=100).items if w.word == "cat")

    listed = sounds()
    monkeypatch.setattr(pronunciation, "stamp", lambda: "other dictionaries")
    monkeypatch.setattr(pronunciation, "sayer", lambda: lambda text, meaning="": "ˈdɒg" if text == "cat" else None)
    assert sounds() == ["d", "ɒ", "ɡ"] != listed

    monkeypatch.setattr(pronunciation, "sayer", lambda: lambda text, meaning="": None)
    assert sounds() == ["d", "ɒ", "ɡ"]  # held: nothing it is built from has changed
    held.execute(update(File).values(sha256="changed"))
    assert sounds() == listed
