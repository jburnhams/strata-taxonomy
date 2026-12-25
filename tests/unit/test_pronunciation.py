# ruff: noqa: RUF001 - IPA letters are the point here
import csv
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from taxonomy import checkout, concepts, outside, pronunciation
from taxonomy.cli import main

BRITFONE = """LEAD(1), l ˈiː d
LEAD(2), l ˈɛ d
PENCIL, p ˈɛ n s ə l
BATH, b ˈɑː θ
AGO, ə g ˈəʊ
EXTREME, ɪ k s t ɹ ˈiː m
"""
GOLD = {"record": {"DEFAULT": "ɹˈɛkɔːd", "VERB": "ɹɪkˈɔːd"}, "boy": "bˈY", "chip": "ʧˈɪp", "there": {"None": "x"}}
SILVER = {"boy": "no", "boys": "bˈYz"}


@pytest.fixture
def dictionaries() -> None:
    folder = outside.folder()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / pronunciation.BRITFONE.name).write_text(BRITFONE, encoding="utf-8")
    (folder / pronunciation.GOLD.name).write_text(json.dumps(GOLD), encoding="utf-8")
    (folder / pronunciation.SILVER.name).write_text(json.dumps(SILVER), encoding="utf-8")


@pytest.mark.usefixtures("dictionaries")
@pytest.mark.parametrize(
    ("text", "ipa"),
    [
        ("bath", "ˈbɑːθ"),
        ("ago", "əˈɡəʊ"),
        ("extreme", "ɪkˈstriːm"),
        ("boy", "ˈbɔɪ"),
        ("Boys", "ˈbɔɪz"),
        ("chip bath", "ˈtʃɪp ˈbɑːθ"),
    ],
)
def test_one_notation_from_both_dictionaries(text: str, ipa: str):
    assert pronunciation.say(text).ipa == ipa


@pytest.mark.usefixtures("dictionaries")
def test_a_spelling_said_two_ways_needs_something_to_choose_by():
    said = pronunciation.say("lead")
    assert (said.status, said.ipa) == ("ambiguous", None)
    assert [v.ipa for v in said.words[0].variants] == ["ˈliːd", "ˈled"]
    assert pronunciation.say("record", pos="verb").ipa == "rɪˈkɔːd"
    assert pronunciation.say("record", pos="noun").ipa == "ˈrekɔːd"
    # both "drop" and "rip" are nouns, so the part of speech is not enough; the meaning's choice is
    assert pronunciation.say("tear", pos="noun").ipa is None
    assert pronunciation.say("tear", meaning="oewn-13793968-n", pos="noun").ipa == "ˈtɪə"
    assert pronunciation.say("tear-off calendar").words[0].ipa == "ˈteə"


@pytest.mark.usefixtures("dictionaries")
def test_what_cannot_be_said_is_missing_not_left_out():
    assert pronunciation.say("bath zzz").status == "missing"
    assert pronunciation.say("2 baths").ipa is None
    assert pronunciation.say("*").status == "missing"


def test_without_the_dictionaries_only_say_refuses():
    assert pronunciation.sayer()("bath") is None
    with pytest.raises(ValueError, match="pronunciations fetch"):
        pronunciation.say("bath")


def test_every_choice_names_a_known_way():
    ways = pronunciation.heteronyms()
    for (_, word), variant in pronunciation.choices().items():
        # a key of a way of saying it, or a correction written out in IPA
        assert word not in ways or variant in ways[word] or not variant.isascii(), (word, variant)


@pytest.mark.usefixtures("dictionaries")
def test_api_and_commands(client: TestClient, repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    assert client.get("/api/v1/pronunciations", params={"text": "bath"}).json()["ipa"] == "ˈbɑːθ"
    assert main(["import", str(repo)]) == 0
    assert main(["pronunciations", "say", "lead", "pencil"]) == 1
    assert main(["pronunciations", "say", "bath"]) == 0
    assert main(["pronunciations", "check", "--all"]) == 0
    assert "missing:" in capsys.readouterr().out
    assert main(["pronunciations", "export", str(tmp_path)]) == 0
    with (tmp_path / "data" / "pronunciations" / "pronunciations.csv").open(encoding="utf-8") as f:
        assert next(csv.reader(f)) == ["text", "meaning", "ipa"]
    assert "Jose Llarena" in (tmp_path / "data" / "pronunciations" / "NOTICE.md").read_text(encoding="utf-8")


@pytest.mark.usefixtures("dictionaries")
def test_signs_are_not_dropped_and_a_broken_file_stops_only_pronunciations():
    assert pronunciation.say("bath + bath").status == "missing"
    assert pronunciation.say("bath-bath").status == "said"
    (outside.folder() / pronunciation.GOLD.name).write_text("{", encoding="utf-8")
    assert pronunciation.sayer()("bath") is None


def test_an_export_keeps_to_what_the_repository_publishes(db_session: Session, repo: Path):
    checkout.import_checkout(db_session, repo)
    concepts.ensure(db_session, concepts.NewConcept(name="zebra crossing"))
    db_session.commit()
    everything = {t for t, _ in pronunciation.held(db_session)}
    public = {t for t, _ in pronunciation.held(db_session, public=True)}
    assert "zebra crossing" in everything - public
    assert public
