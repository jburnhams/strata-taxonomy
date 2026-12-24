import json
from pathlib import Path

import pytest
from outside_samples import fake_agent
from sqlalchemy.orm import Session
from strata_python.clients import agent

from taxonomy import checkout, reading
from taxonomy.reading import Asked, First, Match, Reading

TABLE = """\
#curie_map:
#  ts: https://example.org/
subject_id\tpredicate_id\tobject_id
agents:steer\tskos:closeMatch\tts:Tool
agents:steer\tskos:relatedMatch\tts:VERSION
agents:eval\tskos:exactMatch\tsssom:NoTermFound
"""


def answer(*matches: tuple[str, str], category: str = "information") -> str:
    rows = [{"id": i, "relation": r, "differs": "wider"} for i, r in matches]
    return json.dumps({"matches": rows, "category": category, "why": "because"})


def done(summary: str, turns: int = 3) -> agent.Run:
    return agent.Run(id=1, status="done", model="m", turns=turns, summary=summary)


def known(item_id: str) -> object:
    if item_id != "ts:Tool":
        raise KeyError(item_id)
    return item_id


@pytest.fixture
def table(repo: Path) -> Path:
    (repo / "domains/agents/matches.sssom.tsv").write_text(TABLE, encoding="utf-8")
    return repo


def test_the_closest_match_decides_the_outcome():
    def of(*relations: reading.Relation) -> str:
        return reading.outcome([Match(id="x", relation=r) for r in relations])

    assert of("broad", "exact") == "adopt"
    assert of("related", "narrow") == "narrow"
    assert of("related") == of() == "invent"


def test_the_first_reader_is_the_match_table(db_session: Session, table: Path):
    checkout.import_checkout(db_session, str(table))
    first = reading.first_reader(db_session, table, "agents")
    assert first == {
        "steer": First(
            matches=[Match(id="ts:Tool", relation="close"), Match(id="ts:VERSION", relation="related")], category=None
        ),
        "eval": First(matches=[], category=None),
    }
    with pytest.raises(ValueError, match="no match table for voice"):
        reading.first_reader(db_session, table, "voice")


def test_runs_are_asked_blind_once_and_again_after_a_problem(
    db_session: Session, table: Path, tmp_path: Path, live_app
):
    glossary = table / "domains/agents/glossary.md"
    text = glossary.read_text(encoding="utf-8")
    glossary.write_text(
        text.replace("- **Facet**: `area`", "- **Category**: plan\n- **Facet**: `area`"), encoding="utf-8"
    )
    checkout.import_checkout(db_session, str(table))
    path = tmp_path / "readings.json"
    said = {"check-terms agents/steer": answer(("ts:Tool", "close")), "check-terms agents/eval": "I think so"}
    app, bodies = fake_agent(lambda subject: said[subject])
    with live_app(app) as base:
        client = agent.AgentClient(base)

        def ask() -> int:
            return reading.ask(
                db_session, client, path, "agents", ["steer", "eval"], model="group", mcp_url="http://x/mcp"
            )

        assert ask() == 2
        assert ask() == 0  # still queued: not asked twice
        assert bodies[0]["mcp_servers"] == ["http://x/mcp"]
        prompt = bodies[0]["initial_user_message"]
        assert "a message that a harness adds during a run" in prompt
        assert "Category" not in prompt
        assert "2026-11-26 added" not in prompt
        reading.collect(client, path, timeout=5, look_up=known)
        asked = reading.load(path)
        assert asked["steer"].model == "m-1"
        assert asked["steer"].reading is not None
        assert asked["eval"].problem is not None
        said["check-terms agents/eval"] = answer()
        assert ask() == 1
        reading.collect(client, path, timeout=5, look_up=known)
    assert reading.load(path)["eval"].problem is None


@pytest.mark.parametrize(
    ("run", "problem"),
    [
        (done(answer(), turns=1), "without using the tools"),
        (done('{"matches": [{"id": "ts:Tool", "relation": "same"}]}'), "2 fields are missing or wrong"),
        (done("nothing to say"), "did not answer with a JSON object"),
        (done(answer(("ts:Hammer", "exact"))), "names ts:Hammer, which does not exist"),
        (agent.Run(id=1, status="failed", model="m", summary="MCP discovery failed"), "ended failed: MCP discovery"),
    ],
)
def test_an_answer_that_cannot_be_used_says_why(run: agent.Run, problem: str):
    got, why = reading.read_answer(run, known)
    assert got is None
    assert problem in str(why)


def test_the_two_readers_are_compared_on_the_terms_both_read():
    first = {k: First(matches=[Match(id="ts:Tool", relation="close")], category="plan") for k in ("a", "b", "c")}
    asked = {
        "a": Asked(run=1, model="m", reading=Reading(matches=[Match(id="ts:Tool", relation="exact")], category="role")),
        "b": Asked(run=2, model="m", problem="no"),
    }
    (row,) = reading.compare(first, asked)
    assert (row.term, row.first, row.second) == ("a", "narrow", "adopt")
    assert (row.first_ids, row.second_ids) == (["ts:Tool (close)"], ["ts:Tool (exact)"])


def test_kappa_takes_off_what_chance_would_give():
    assert reading.kappa([("a", "a"), ("b", "b")]) == 1
    # Worked by hand: 3 of 4 agree; chance is (3*2 + 1*2) / 16 = 0.5; (0.75 - 0.5) / 0.5.
    assert reading.kappa([("a", "a"), ("a", "a"), ("a", "b"), ("b", "b")]) == 0.5
    assert reading.kappa([("a", "a"), ("a", "a")]) is None
    assert reading.kappa([]) is None
