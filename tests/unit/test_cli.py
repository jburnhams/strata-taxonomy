import importlib
import json
from pathlib import Path

import pytest
from outside_samples import fake_agent, write_sources
from sample_checkout import edit

from taxonomy import cli, outside
from taxonomy.server import app as server_app


def test_doctor_success_and_missing_module(capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch):
    assert cli.main(["doctor"]) == 0
    assert "sqlalchemy" in capsys.readouterr().out

    real_import = importlib.import_module

    def fake_import(name: str):
        if name == "uvicorn":
            raise ImportError("no uvicorn")
        return real_import(name)

    monkeypatch.setattr(importlib, "import_module", fake_import)
    assert cli.main(["doctor"]) == 1
    assert "MISSING  uvicorn" in capsys.readouterr().out


def test_import_look_up_and_export(capsys: pytest.CaptureFixture[str], db_env: str, repo: Path):
    def run(*args: str) -> tuple[int, str]:
        code = cli.main(args)
        return code, capsys.readouterr().out

    assert run("domains") == (0, "  (nothing imported yet: taxonomy import FOLDER)\n")
    with pytest.raises(SystemExit, match="Which checkout of the taxonomies repository"):
        cli.main(["import"])
    assert cli.main(["set", "checkout", str(repo)]) == 0
    capsys.readouterr()
    code, out = run("import")
    assert code == 0
    assert "domains/agents/glossary.md: 2 entries, 2 added, 0 changed, 0 removed" in out
    assert out.endswith("imported 11 entries from 6 files\n")

    code, out = run("lookup", "nudge")
    assert (code, out.splitlines()[0]) == (0, "  steer (for “nudge”)  [agents term, approved]")
    assert "to redirect the agent" in out
    assert run("lookup", "dairy")[1].startswith("  milk (keyword “dairy”)  [pictures picture]")
    assert run("lookup", "eval", "--domain", "pictures")[1].startswith("  eval  [pictures term, approved]")
    assert [h["key"] for h in json.loads(run("lookup", "mid-run", "message", "--json")[1])] == ["steer"]
    assert run("lookup", "zebra") == (1, "  (nothing found)\n")
    assert run("lookup", "zebra", "--json") == (1, "[]\n")

    assert run("export", "--check") == (0, "6 of 6 files match\n")
    assert run("set-exported", "pictures", "no")[1].count("kept in the database only") == 2
    assert run("set-exported", "domains/pictures/glossary.md", "yes")[1].endswith("glossary.md: exported\n")
    assert "    domains/pictures/concepts.csv: 3 entries, not exported" in run("domains")[1]
    assert [d["name"] for d in json.loads(run("domains", "--json")[1])] == ["agents", "pictures", "voice"]

    (repo / "domains/voice/glossary.md").unlink()
    edit(repo, "domains/agents/facets.md", "about?", "for?")
    code, out = run("export", "--check")
    assert code == 1
    assert "domains/agents/facets.md: changed in the checkout since the last import" in out
    assert "domains/voice/glossary.md: differs from the database" in out
    with pytest.raises(SystemExit, match="Nothing was written"):
        cli.main(["export"])
    assert run("export", str(repo), "--domain", "voice")[1] == (
        "  domains/voice/glossary.md: written\n1 of 2 files already matched\n"
    )
    assert "domains/agents/facets.md: written" in run("export", "--force")[1]
    with pytest.raises(SystemExit, match="There is no domain or file nope"):
        cli.main(["set-exported", "nope", "no"])


def test_set_serve_and_openapi_commands(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    assert cli.main(["set", "checkout"]) == 0
    assert "checkout =" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="unknown setting"):
        cli.main(["set", "bad_key", "val"])

    called: list[list[str]] = []
    monkeypatch.setattr(server_app, "main", lambda argv: called.append(argv))
    assert cli.main(["serve", "--host", "0.0.0.0", "--port", "9000"]) == 0
    assert called == [["--host", "0.0.0.0", "--port", "9000"]]

    out = tmp_path / "openapi.json"
    assert cli.main(["openapi", "-o", str(out)]) == 0
    assert '"/api/entries"' in out.read_text(encoding="utf8")


def test_outside_fetches_and_finds(capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch):
    pinned = write_sources(outside.folder())
    monkeypatch.setattr(outside, "fetch", lambda: [(pinned[0], 2)])
    search = outside.search
    monkeypatch.setattr(outside, "search", lambda words, only: search(words, sources=pinned, only=only))
    monkeypatch.setattr(outside, "wikidata_search", lambda words: [outside.Item(id="wd:Q7", label="agent", text="")])
    assert cli.main(["outside", "fetch"]) == 0
    assert capsys.readouterr().out == "  ts: 2 items, The ts source (1)\n"
    assert cli.main(["outside", "find", "tool"]) == 0
    assert capsys.readouterr().out.startswith("  Tool  [ts:Tool]\n      Something the client can call.")
    assert cli.main(["outside", "find", "zebra"]) == 1
    assert capsys.readouterr().out == "  (nothing found)\n"
    assert cli.main(["outside", "find", "agent", "--source", "wd"]) == 0
    assert capsys.readouterr().out == "  agent  [wd:Q7]\n"


def test_check_terms_asks_strata_agent_and_compares(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    db_env: str,
    repo: Path,
    tmp_path: Path,
    live_app,
):
    table = "subject_id\tpredicate_id\tobject_id\nagents:steer\tskos:closeMatch\tts:Tool\nagents:eval\tskos:exactMatch\tsssom:NoTermFound\n"
    (repo / "domains/agents/matches.sssom.tsv").write_text(table, encoding="utf-8")
    cli.main(["import", str(repo)])
    capsys.readouterr()
    monkeypatch.setattr(outside, "fetch", lambda: [])
    said = {
        "check-terms agents/steer": '{"matches": [], "category": "plan"}',
        "check-terms agents/eval": "no idea",
    }
    app, bodies = fake_agent(lambda subject: said[subject])
    readings = str(tmp_path / "readings.json")
    command = ["check-terms", "agents", "--checkout", str(repo), "--model", "other", "--readings", readings]
    with live_app(app) as base:
        monkeypatch.setenv("STRATA_AGENT_URL", base)
        with pytest.raises(SystemExit, match="The match table has no zebra"):
            cli.main([*command, "--term", "zebra"])
        assert cli.main([*command, "--no-wait"]) == 0
        assert capsys.readouterr().out == f"2 runs queued on {base}\n"
        assert cli.main(command) == 1  # one term still has no reading
        out = capsys.readouterr().out
        assert out.startswith(f"0 runs queued on {base}\n  steer: narrow, None | invent, plan\n")
        assert "      first: ts:Tool (close)\n      second: nothing\n" in out
        assert "  eval: no reading (run 2). Run 2 did not answer with a JSON object" in out
        assert "same outcome: 0 of 1, kappa 0.00\n" in out
        said["check-terms agents/eval"] = '{"matches": [], "category": "plan"}'
        assert cli.main([*command, "--term", "eval"]) == 0
    assert len(bodies) == 3
    monkeypatch.setenv("STRATA_AGENT_URL", "http://127.0.0.1:1")
    with pytest.raises(SystemExit, match="is not reachable"):
        cli.main([*command[:-1], str(tmp_path / "new.json")])
