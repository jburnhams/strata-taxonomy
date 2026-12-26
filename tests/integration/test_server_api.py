"""The real server: the app under uvicorn on a loopback port (the plugin's `live_app`), answering real HTTP requests,
over the settings file and the SQLite fallback database in the test's home folder, which the CLI shares."""

import json
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from strata_python.mcp import McpHttpClient
from strata_python.testing import CliResult

Cli = Callable[..., CliResult]  # the `cli` fixture (tests/integration/conftest.py)


@pytest.fixture
def server(live_app: Callable[[FastAPI], AbstractContextManager[str]]) -> Iterator[str]:
    from taxonomy.server.app import create_app

    with live_app(create_app()) as base:
        yield base


def call(base: str, method: str, path: str, body: object = None) -> tuple[int, Any]:
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(base + path, data=data, method=method, headers={"Content-Type": "application/json"})  # noqa: S310 - loopback
    try:
        with urllib.request.urlopen(req, timeout=10) as r:  # noqa: S310 - loopback
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_what_the_cli_imports_the_server_answers(server: str, cli: Cli, repo: Path):
    status, health = call(server, "GET", "/api/health")
    assert (status, health["ok"], health["version"]) == (200, True, "0.1.0")
    assert call(server, "GET", "/api/domains") == (200, [])
    cli("import", str(repo))
    assert [d["name"] for d in call(server, "GET", "/api/domains")[1]] == ["agents", "pictures", "voice"]
    assert call(server, "GET", "/api/entries?q=nudge")[1]["items"][0]["label"] == "steer"
    assert call(server, "GET", "/api/system")[1]["entries"] == 11


def test_errors_answer_with_the_sentence(server: str):
    detail = "There is no steer in agents/glossary."
    assert call(server, "GET", "/api/entries/agents/glossary/steer") == (404, {"detail": detail, "payload": None})
    assert call(server, "PUT", "/api/settings", {"checkout": "code"})[0] == 400


def test_a_reload_on_any_screen_gets_the_app(server: str):
    with urllib.request.urlopen(server + "/settings?tab=appearance", timeout=10) as r:  # noqa: S310 - loopback
        assert r.status == 200
        assert '<base href="./">' in r.read().decode()


def test_an_agent_asks_the_same_server_over_mcp(server: str, cli: Cli, repo: Path):
    cli("import", str(repo))
    for path in ("/mcp", "/mcp/blind"):
        answer = McpHttpClient(server + path).call_tool("search_terms", {"words": "nudge"})
        assert answer["content"][0]["text"].startswith("- steer [agents/glossary/steer]")


def test_world_facts_round_trip_over_http(server: str):
    status, ensured = call(server, "POST", "/api/v1/concepts", {"name": "table", "category": "furniture"})
    assert status == 200
    cid = ensured["concept"]["id"]
    status, saved = call(
        server,
        "PUT",
        f"/api/v1/concepts/{cid}/world",
        {"measure": "h", "size_m": 0.75, "mass_kg": 18.0, "affordances": ["support_surface"]},
    )
    assert (status, saved["size_m"]) == (200, 0.75)
    assert call(server, "GET", f"/api/v1/concepts/{cid}/world")[1][0]["mass_kg"] == 18.0
    assert call(server, "GET", "/api/v1/concepts")[1]["concepts"][-1]["world"]["size_m"] == 0.75
    req = urllib.request.Request(f"{server}/api/v1/concepts/{cid}/world", method="DELETE")  # noqa: S310 - loopback
    with urllib.request.urlopen(req, timeout=10) as r:  # noqa: S310 - loopback
        assert r.status == 204
    other_id = call(server, "POST", "/api/v1/concepts", {"name": "bench"})[1]["concept"]["id"]
    assert call(server, "POST", f"/api/v1/concepts/{cid}/merge", {"other": other_id})[0] == 200
    assert call(server, "PUT", f"/api/v1/concepts/{other_id}/world", {"size_m": 1.2})[0] == 400
    assert call(server, "DELETE", f"/api/v1/concepts/{other_id}/world")[0] == 400
