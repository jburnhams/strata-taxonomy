import json
from collections.abc import Callable
from pathlib import Path

from sample_checkout import edit
from strata_python.testing import CliResult

from taxonomy import settings, world

Cli = Callable[..., CliResult]  # the `cli` fixture (tests/integration/conftest.py)


def test_doctor_reports_the_environment(cli: Cli):
    r = cli("doctor", check=False)
    assert "taxonomy 0.1.0" in r.stdout
    assert "sqlalchemy" in r.stdout
    assert r.code == 0


def test_a_checkout_goes_in_and_comes_out_the_same(cli: Cli, repo: Path):
    before = {p: p.read_bytes() for p in repo.rglob("*") if p.is_file()}
    assert "imported 11 entries from 6 files" in cli("import", str(repo)).stdout
    # no database configured: SQLite in the app's home, migrated on first use
    assert (Path(settings.SETTINGS.home()) / "taxonomy.db").is_file()
    assert "6 of 6 files already matched" in cli("export", str(repo)).stdout
    assert {p: p.read_bytes() for p in repo.rglob("*") if p.is_file()} == before
    assert json.loads(cli("lookup", "nudge", "--json").stdout)[0]["label"] == "steer"


def test_a_refused_export_says_why_and_fails(cli: Cli, repo: Path):
    cli("import", str(repo))
    edit(repo, "domains/agents/facets.md", "about?", "for?")
    r = cli("export", str(repo), check=False)
    assert r.code != 0
    assert "Changed in the checkout since the last import: domains/agents/facets.md." in r.stderr
    assert cli("set", "checkout", "code", check=False).stderr == "checkout: must be an absolute path\n"


def test_the_committed_schema_check_passes(cli: Cli):
    # What CI runs on the Python side, so a stale web/openapi.json fails without Node.
    assert cli("openapi", "--check").code == 0


def test_the_command_line_runs_as_a_real_process(cli_subprocess: Cli, repo: Path):
    assert "taxonomy 0.1.0" in cli_subprocess("doctor").stdout
    assert "imported 11 entries" in cli_subprocess("import", str(repo)).stdout
    assert "steer (for “nudge”)" in cli_subprocess("lookup", "nudge").stdout


def test_world_seed_and_export_cli(cli: Cli, repo: Path, tmp_path: Path):
    cli("import", str(repo))
    sizes = tmp_path / "sizes.txt"
    sizes.write_text("h 0.75 18 = table\n", encoding="utf-8")
    r = cli("world", "seed-sizes", str(sizes), "--create-missing")
    assert "1 created" in r.stdout
    out = cli("world", "export", str(repo))
    assert "1 physical records" in out.stdout
    assert (repo / "data" / "world" / "physical.csv").is_file()


def test_seed_cargo_cli(cli: Cli):
    assert "seeded cargo:" in cli("seed-cargo", "--no-create").out


def test_seed_town_cli(cli: Cli):
    assert f"seeded town: {len(world.TOWN_WORLD_FACTS)} matched" in cli("seed-town").out
