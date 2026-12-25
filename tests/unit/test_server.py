from pathlib import Path

import pytest
import uvicorn
from fastapi.testclient import TestClient
from sample_checkout import ENTRIES
from strata_python.testing import assert_openapi_current

from taxonomy import __version__, checkout, db
from taxonomy.server import app as server_app
from taxonomy.server.app import create_app

OPENAPI = Path(__file__).parents[2] / "web" / "openapi.json"


def test_the_committed_schema_is_what_the_server_answers():
    # The web app's types are generated from this file (web/src/api.generated.ts); a route change without
    # `./taxonomy openapi` (then `npm run api-types` in web/) fails here, before the types drift from the server.
    assert_openapi_current(create_app, OPENAPI)


def test_landing_page_and_built_static_index(tmp_path, monkeypatch: pytest.MonkeyPatch, db_env: str):
    monkeypatch.setattr(server_app, "STATIC", str(tmp_path / "no_static"))
    with TestClient(create_app()) as c:
        assert "Build the web app" in c.get("/").text
        assert c.get("/api/health").json()["ok"] is True

    static = tmp_path / "static"
    (static / "assets").mkdir(parents=True)
    (static / "index.html").write_text("<h1>built react app</h1>", encoding="utf8")
    (static / "assets" / "main.js").write_text("console.log(1)", encoding="utf8")
    monkeypatch.setattr(server_app, "STATIC", str(static))
    with TestClient(create_app()) as c:
        assert c.get("/").text == '<base href="./"><h1>built react app</h1>'
        assert "console.log(1)" in c.get("/assets/main.js").text
        assert '<base href="../">' in c.get("/entries/x").text  # one level down: one step back up
        assert c.get("/api/nope").json() == {"detail": "no such endpoint"}


def test_reading_domains_and_entries(client: TestClient, repo: Path):
    assert client.get("/api/domains").json() == []
    assert client.get("/api/entries").json() == {"items": [], "next": None, "total": None}
    with db.session() as s:
        checkout.import_checkout(s, repo)
    assert [d["name"] for d in client.get("/api/domains").json()] == ["agents", "pictures", "voice"]
    page = client.get("/api/entries", params={"limit": 4}).json()
    rest = client.get("/api/entries", params={"limit": 200, "after": page["next"]}).json()
    assert (len(page["items"]) + len(rest["items"]), rest["next"]) == (ENTRIES, None)
    nudge = client.get("/api/entries", params={"q": "nudge", "domain": "agents", "kind": "term", "status": "approved"})
    assert [(h["label"], h["found_by"]) for h in nudge.json()["items"]] == [
        ("steer", {"kind": "alias", "text": "nudge"})
    ]
    assert client.get("/api/entries", params={"kind": "sense"}).status_code == 422
    gone = client.get("/api/entries", params={"after": 9999})
    assert (gone.status_code, gone.json()["detail"]) == (400, "The list has changed since that page. Search again.")

    steer = client.get("/api/entries/agents/glossary/steer").json()
    assert (steer["label"], steer["links"][0]["label"]) == ("steer", "eval")
    missing = client.get("/api/entries/agents/glossary/gone")
    assert (missing.status_code, missing.json()["detail"]) == (404, "There is no gone in agents/glossary.")


def test_the_system_page_counts_entries(client: TestClient, repo: Path):
    with db.session() as s:
        checkout.import_checkout(s, repo)
    client.put("/api/settings", json={"checkout": str(repo)})
    s = client.get("/api/system").json()
    assert (s["version"], s["entries"]) == (__version__, ENTRIES)
    (home,) = s["folders"]
    assert s["home_bytes"] == (Path(home["path"]) / "settings.json").stat().st_size  # the test database is elsewhere


def test_settings_and_server_main(client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    assert client.get("/api/settings").json() == {"checkout": "", "close_distance": "0.35"}
    refused = client.put("/api/settings", json={"checkout": "code"})
    assert (refused.status_code, refused.json()["detail"]) == (400, "checkout: must be an absolute path")
    assert client.put("/api/settings", json={"checkout": str(tmp_path)}).json() == {
        "checkout": str(tmp_path),
        "close_distance": "0.35",
    }

    runs: list[tuple[str, int, str]] = []
    monkeypatch.setattr(uvicorn, "run", lambda app, host, port, log_level: runs.append((host, port, log_level)))
    server_app.main(["--host", "127.0.0.1", "--port", "8378"])
    assert runs == [("127.0.0.1", 8378, "warning")]
