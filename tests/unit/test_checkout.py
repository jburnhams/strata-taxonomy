from pathlib import Path

import pytest
from sample_checkout import ENTRIES, FILES, edit
from sqlalchemy import select
from sqlalchemy.orm import Session

from taxonomy import checkout, vocabulary
from taxonomy.models import Domain, Entry, File

GLOSSARY = "domains/agents/glossary.md"
WORDS = "domains/voice/wordlists/picture-words.csv"


def ids(db: Session) -> dict[tuple[str, str], int]:
    return {(e.file.path, e.key): e.id for e in db.scalars(select(Entry))}


def test_every_file_is_written_back_byte_for_byte(db_session: Session, repo: Path, tmp_path: Path):
    reports = checkout.import_checkout(db_session, repo)
    assert {r.path for r in reports} == set(FILES)
    assert sum(r.added for r in reports) == ENTRIES
    db_session.expire_all()  # from the database, not from what the import left in memory

    fresh = tmp_path / "fresh"
    (fresh / "domains").mkdir(parents=True)
    assert {r.state for r in checkout.export_checkout(db_session, fresh)} == {"differs"}
    written = {p.relative_to(fresh).as_posix(): p.read_bytes().decode("utf8") for p in fresh.rglob("*") if p.is_file()}
    assert written == FILES
    assert {r.state for r in checkout.export_checkout(db_session, repo, check=True)} == {"same"}


def test_only_chosen_and_exported_files_are_written(db_session: Session, repo: Path, tmp_path: Path):
    checkout.import_checkout(db_session, repo)
    out = tmp_path / "out"
    (out / "domains").mkdir(parents=True)
    assert checkout.set_exported(db_session, "domains/pictures/concepts.csv", False) == [
        "domains/pictures/concepts.csv"
    ]
    assert checkout.set_exported(db_session, "agents", False) == ["domains/agents/facets.md", GLOSSARY]
    reports = checkout.export_checkout(db_session, out, ["pictures", "agents"])
    assert [r.path for r in reports] == ["domains/pictures/glossary.md"]
    assert [p.name for p in out.rglob("*") if p.is_file()] == ["glossary.md"]
    with pytest.raises(ValueError, match="nothing to export"):
        checkout.export_checkout(db_session, out, ["agents"])
    with pytest.raises(ValueError, match=r"no domain nope in the database\. It has: agents, pictures, voice"):
        checkout.export_checkout(db_session, out, ["nope"])
    with pytest.raises(KeyError, match="no domain or file nope"):
        checkout.set_exported(db_session, "nope", True)


def test_an_import_updates_in_place_and_says_what_changed(db_session: Session, repo: Path):
    checkout.import_checkout(db_session, repo)
    before = ids(db_session)
    edit(repo, GLOSSARY, "nudge, mid-run message", "nudge")
    edit(repo, GLOSSARY, "### eval (`eval`)", "### agent eval (`eval`)")
    edit(repo, WORDS, "boat,boat,,transport,ship,boats,,candidate\n", "duck,duck,,animal,,ducks,,candidate\n")
    reports = {r.path: (r.added, r.changed, r.removed) for r in checkout.import_checkout(db_session, repo)}
    assert reports[GLOSSARY] == (0, 2, 0)
    assert reports[WORDS] == (1, 0, 1)
    assert sum(n for path, r in reports.items() if path not in (GLOSSARY, WORDS) for n in r) == 0
    after = ids(db_session)
    assert {k: after[k] for k in after if k in before} == {k: before[k] for k in before if k in after}  # rows are kept
    steer = vocabulary.entry(db_session, "agents", "glossary", "steer")
    assert [n.text for n in steer.names if n.kind == "alias"] == ["nudge"]
    assert {r.state for r in checkout.export_checkout(db_session, repo, check=True)} == {"same"}


def test_an_edit_in_the_checkout_is_never_overwritten_unasked(db_session: Session, repo: Path):
    checkout.import_checkout(db_session, repo)
    edit(repo, GLOSSARY, "to redirect the agent", "to turn the agent")
    (repo / WORDS).unlink()
    states = {r.path: r.state for r in checkout.export_checkout(db_session, repo, check=True)}
    assert (states[GLOSSARY], states[WORDS]) == ("edited", "differs")
    with pytest.raises(
        ValueError, match=r"Changed in the checkout since the last import: domains/agents/glossary.md\."
    ):
        checkout.export_checkout(db_session, repo)
    assert not (repo / WORDS).exists()  # nothing at all was written
    checkout.export_checkout(db_session, repo, force=True)
    assert (repo / GLOSSARY).read_text(encoding="utf8") == FILES[GLOSSARY]
    assert (repo / WORDS).is_file()


def test_a_change_in_the_database_is_exported_over_an_untouched_file(db_session: Session, repo: Path):
    checkout.import_checkout(db_session, repo)
    e = db_session.scalars(select(Entry).where(Entry.key == "steer")).one()
    e.fields[0].value = "A new definition."
    db_session.commit()
    assert [r.path for r in checkout.export_checkout(db_session, repo) if r.state == "differs"] == [GLOSSARY]
    assert "- **Definition**: A new definition.\n" in (repo / GLOSSARY).read_text(encoding="utf8")
    e.fields[0].value = "A newer one."
    db_session.commit()
    checkout.export_checkout(db_session, repo)  # the last export is the file's known state, so this is no conflict


def test_a_file_gone_from_the_repository_goes_from_the_database(db_session: Session, repo: Path):
    checkout.import_checkout(db_session, repo)
    voice = db_session.scalars(select(Domain).where(Domain.name == "voice")).one()
    voice.files.append(
        File(path="domains/voice/wordlists/mine.csv", slug="mine", sha256="", changed=voice.files[0].changed)
    )
    db_session.commit()
    (repo / WORDS).unlink()
    reports = {r.path: r.removed for r in checkout.import_checkout(db_session, repo, ["voice"])}
    assert reports == {WORDS: 3, "domains/voice/glossary.md": 0}
    kept = [f.path for d in vocabulary.domains(db_session) if d.name == "voice" for f in d.files]
    assert kept == ["domains/voice/glossary.md", "domains/voice/wordlists/mine.csv"]  # one never exported is not judged


def test_a_file_that_cannot_be_read_leaves_the_database_as_it_was(db_session: Session, repo: Path):
    checkout.import_checkout(db_session, repo)
    edit(repo, "domains/agents/facets.md", "about?", "for?")
    with (repo / WORDS).open("a", encoding="utf8", newline="") as f:
        f.write("pig,pig,,animal,,pigs,,approved\n")
    with pytest.raises(ValueError, match=r"picture-words\.csv: these identifiers are used more than once: pig"):
        checkout.import_checkout(db_session, repo)
    area = vocabulary.entry(db_session, "agents", "facets", "area")
    assert area.description == "Which part of an agent system is it about?"


def test_a_folder_that_is_not_the_repository_is_refused(db_session: Session, repo: Path, tmp_path: Path):
    with pytest.raises(ValueError, match="it has no domains folder"):
        checkout.import_checkout(db_session, tmp_path / "nowhere")
    with pytest.raises(ValueError, match=r"There is no domain nope in .* It has: agents, pictures, voice\."):
        checkout.import_checkout(db_session, repo, ["nope"])
