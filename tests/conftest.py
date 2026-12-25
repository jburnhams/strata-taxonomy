"""Fixtures both suites share. Most come from the strata-python pytest plugin, configured in pyproject.toml: a fresh
home and settings folder for every test (`isolated_env`), no outbound network, `http_server` and `live_app` for real
HTTP, the `fake_*` last-resort doubles, the `integration` marker under tests/integration, and, because the app
declares its database (`[tool.strata-db]`), `db_session`, `db_engine`, `db_url` and `db_env` on a freshly migrated
SQLite copy (or a throwaway Postgres with `--pg`)."""

import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sample_checkout import write_checkout


@pytest.fixture
def client(db_env: str) -> Iterator[TestClient]:
    """The HTTP API on a fresh migrated test database. Used as a context manager so the server's lifespan runs, as
    under uvicorn: the engine is disposed when the test ends (a SQLite file left open cannot be removed on Windows)."""
    from taxonomy.server.app import create_app

    with TestClient(create_app()) as c:
        yield c
        for thread in threading.enumerate():  # an index refresh still writing to the database about to be disposed
            if thread.name == "embed-concepts":
                thread.join(5)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A small checkout of the taxonomies repository, with every shape its files take (tests/utils/sample_checkout.py)."""
    return write_checkout(tmp_path / "taxonomies")
