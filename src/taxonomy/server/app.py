"""The application server: `./taxonomy serve` starts the FastAPI backend and serves the built React app.

    ./taxonomy serve [--host 127.0.0.1] [--port 8378]

From strata-python: GET /api/health, GET and PUT /api/settings, GET /api/system, /api/docs, /api/openapi.json, the
error answers ({detail, payload}) and the web app's pages. This app's own routes:

    GET /api/domains                  every domain, what it holds and which files are exported
    GET /api/entries?q=&domain=&kind=&status=&after=&limit=   entries for some words, best first (a Page: items, next)
    GET /api/entries/{domain}/{file}/{key}   one entry with its links both ways
    GET /api/v1/lists                 the word lists and the picture catalogue, each with the version of what it holds
    GET /api/v1/lists/{name}          one of them whole, with every item's meaning: what an app loads and keeps
    GET /api/v1/find?name=            one everyday word: its pictures, meanings and the lists it is on
    GET /api/v1/meanings/{id}         one meaning: what it is a kind of, its kinds, and what of ours has it
    /mcp, /mcp/blind                  the same and the outside sources as MCP tools for agents (mcp_tools.py)

The routes under /api/v1 are for other apps (Etch, threedee, Flashtap): a field there is added, never renamed or removed.

The API only reads. Vocabularies change through `taxonomy import`, because the taxonomies repository's files are still
where they are written.

Every other path serves the web app (`src/taxonomy/server/static/index.html` when built with `cd web && npm run build`,
else the plain stand-in `landing.html`), so a reload or a shared link to /settings?tab=appearance opens that screen.
The routes are typed (response models from `vocabulary`), so `./taxonomy openapi` writes `web/openapi.json` and the web app's
types are generated from it."""

import os
from collections.abc import Sequence
from typing import Annotated

from fastapi import FastAPI, Query
from sqlalchemy.orm import Session
from strata_python import web
from strata_python.contracts import Page
from strata_python.db.web import DbSession, add_database

from taxonomy import __version__, db, settings, system, vocabulary, wordlists
from taxonomy.server.mcp_tools import add_mcp

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(HERE, "static")
LANDING = os.path.join(HERE, "landing.html")
COMMIT = web.source_commit(__file__)  # None when installed from a wheel


def create_app() -> FastAPI:
    app = web.base_app("strata-taxonomy", __version__, settings.SETTINGS, commit=COMMIT)
    # A refused search is a ValueError (400) and a missing entry a KeyError (404): no try/except in the routes.
    web.add_error_handlers(app)
    # Opened and migrated on the first request that needs it, so starting the server alone makes no database.
    records = add_database(app, db.PROJECT, default=db.default_url)

    # Annotated with its model, so the schema's StrataTaxonomySystemInfo lists these fields and the web types have them.
    def numbers() -> system.AppNumbers:
        with Session(records.engine()) as s:
            n = vocabulary.count(s)
        return system.AppNumbers(entries=n, home_bytes=system.folder_bytes(settings.SETTINGS.home()))

    web.add_system(app, __version__, commit=COMMIT, folders={"home": settings.SETTINGS.home}, extra=numbers)

    @app.get("/api/domains")
    def get_domains(s: DbSession) -> list[vocabulary.DomainSummary]:
        return vocabulary.domains(s)

    @app.get("/api/entries")
    def get_entries(
        s: DbSession,
        q: Annotated[str, Query(max_length=200)] = "",
        domain: str | None = None,
        kind: vocabulary.Kind | None = None,
        status: str | None = None,
        after: int | None = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> Page[vocabulary.Hit]:
        return vocabulary.search(s, q, domain=domain, kind=kind, status=status, after=after, limit=limit)

    @app.get("/api/entries/{domain}/{file}/{key}")
    def get_entry(domain: str, file: str, key: str, s: DbSession) -> vocabulary.EntryDetail:
        return vocabulary.entry(s, domain, file, key)

    @app.get("/api/v1/lists")
    def get_lists(s: DbSession) -> list[wordlists.ListSummary]:
        return wordlists.lists(s)

    @app.get("/api/v1/lists/{name}")
    def get_list(name: str, s: DbSession) -> wordlists.WordList:
        return wordlists.read(s, name)

    # The name is a query value, not part of the path, so "9/11" and "fish & chips" arrive as they are.
    @app.get("/api/v1/find")
    def get_find(s: DbSession, name: Annotated[str, Query(min_length=1, max_length=200)]) -> wordlists.Found:
        return wordlists.find(s, name)

    @app.get("/api/v1/meanings/{id}")
    def get_meaning(id: str, s: DbSession) -> wordlists.MeaningDetail:
        return wordlists.meaning(s, id)

    add_mcp(app, lambda: Session(records.engine()))
    web.add_web(app, STATIC, LANDING)  # last: its catch-all serves the web app at every other path
    return app


def main(argv: Sequence[str] | None = None) -> None:
    web.serve(create_app(), argv, default_port=8378, banner=f"settings and database: {settings.SETTINGS.home()}")
