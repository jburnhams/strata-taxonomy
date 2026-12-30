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
    GET /api/v1/words                 words by sound, rhyme, spelling, syllables, level, phase, age or picture
    GET /api/v1/meanings/{id}         one meaning: what it is a kind of, its kinds, and what of ours has it
    POST /api/v1/understand           what a request means: the concept and variant, those near in meaning, a place
    GET /api/v1/places                countries, continents and the UK's nations, and what people call them
    GET /api/v1/concepts              every concept apps have assets of, with its names and variants, and a version
    GET /api/v1/concepts/version      that version alone, for an app to ask whether its copy is current
    GET /api/v1/concepts/{id}         one concept
    POST, PATCH, DELETE under /api/v1/concepts   an app adds a concept or a name, corrects one or merges two
    GET              /api/v1/materials?family=      the materials, with their properties
    GET              /api/v1/concepts/{id}/materials  what a thing can believably be made of, by part
    GET              /api/v1/colouring?concept=     which colours each thing may be repainted
    GET              /api/v1/colours                the canonical colour vocabulary (names, hexes, aliases)
    GET              /api/v1/world/gaps             completeness check for concept world facts
    GET, PUT, DELETE /api/v1/concepts/{id}/world    physical and behavioural world facts for a concept (or variant)
    GET /api/v1/game-worlds           the made-up worlds kept here, and the revisions of each (game_worlds.py)
    GET /api/v1/game-worlds/{slug}/document?revision=   one as JSON-LD, the newest revision unless told
    GET /api/v1/game-worlds/{slug}/where?thing=         what a thing is in, on or part of, out to the world
    GET /api/v1/game-worlds/{slug}/contents?thing=      what is inside a thing: known, empty or unknown
    GET /api/v1/game-worlds/{slug}/route?start=&end=&mode=   the way from one place to another, with directions
    /mcp, /mcp/blind                  the same and the outside sources as MCP tools for agents (mcp_tools.py)

The routes under /api/v1 are for other apps (Etch, threedee, Flashtap): a field there is added, never renamed or removed.

    GET /api/lists/{name}/changes                     a word list's edits (made on the command line: master.py)

Vocabularies only change through `taxonomy import`, because the taxonomies repository's files are still where they are
written. The exceptions are concepts, which apps write here (`concepts.py`), and a word list switched to be written
here (`master.py`).

Every other path serves the web app (`src/taxonomy/server/static/index.html` when built with `cd web && npm run build`,
else the plain stand-in `landing.html`), so a reload or a shared link to /settings?tab=appearance opens that screen.
The routes are typed (response models from `vocabulary`), so `./taxonomy openapi` writes `web/openapi.json` and the web app's
types are generated from it."""

import os
from collections.abc import AsyncGenerator, Sequence
from contextlib import asynccontextmanager
from typing import Annotated, Any

from fastapi import FastAPI, Query, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from strata_python import web
from strata_python.contracts import Page
from strata_python.db.web import DbSession, add_database
from strata_python.tasks.ticker import Ticker

from taxonomy import (
    __version__,
    categories,
    colouring,
    concepts,
    db,
    game_worlds,
    master,
    materials,
    pronunciation,
    settings,
    system,
    understanding,
    vocabulary,
    wordlists,
    words,
    world,
)
from taxonomy.server.mcp_tools import add_mcp

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(HERE, "static")
LANDING = os.path.join(HERE, "landing.html")
# A thing in a game world, by id, name or address.
ThingName = Annotated[str, Query(min_length=1, max_length=200)]
Revision = Annotated[int | None, Query(ge=1)]
COMMIT = web.source_commit(__file__)  # None when installed from a wheel


class JsonLd(JSONResponse):
    media_type = "application/ld+json"


PLACE_EVERY_S = 3600.0


def run_placing(app: FastAPI) -> FastAPI:
    """Put new concepts in the browsing tree (`categories.py`) while `app` serves: at start and every hour."""
    inner = app.router.lifespan_context
    placing: Ticker = app.state.placing

    @asynccontextmanager
    async def lifespan(a: Any) -> AsyncGenerator[Any]:
        async with inner(a) as state:
            with placing:
                yield state

    app.router.lifespan_context = lifespan
    return app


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

    @app.get("/api/lists/{name}/changes")
    def get_list_changes(
        name: str, s: DbSession, limit: Annotated[int, Query(ge=1, le=500)] = 50
    ) -> list[master.WordHistory]:
        return master.changes(s, name, limit)

    # The name is a query value, not part of the path, so "9/11" and "fish & chips" arrive as they are.
    @app.get("/api/v1/find")
    def get_find(s: DbSession, name: Annotated[str, Query(min_length=1, max_length=200)]) -> wordlists.Found:
        return wordlists.find(s, name)

    @app.get("/api/v1/words")
    def get_words(
        s: DbSession,
        sound: Annotated[str, Query(max_length=40)] = "",
        where: str = "any",
        rhymes_with: Annotated[str, Query(max_length=200)] = "",
        starts_like: Annotated[str, Query(max_length=200)] = "",
        ends_like: Annotated[str, Query(max_length=200)] = "",
        spelling: Annotated[str, Query(max_length=20)] = "",
        syllables: Annotated[int | None, Query(ge=1)] = None,
        list: str | None = None,
        level: int | None = None,
        phase: str | None = None,
        max_age: float | None = None,
        pictured: bool | None = None,
        american: bool = False,
        after: str | None = None,
        limit: Annotated[int, Query(ge=1, le=500)] = 50,
    ) -> Page[words.Word]:
        return words.search(
            s,
            sound=sound,
            where=where,
            rhymes_with=rhymes_with,
            starts_like=starts_like,
            ends_like=ends_like,
            spelling=spelling,
            syllables=syllables,
            listed=list,
            level=level,
            phase=phase,
            max_age=max_age,
            pictured=pictured,
            american=american,
            after=after,
            limit=limit,
        )

    @app.get("/api/v1/words/links")
    def get_word_links(
        s: DbSession,
        word: Annotated[str, Query(min_length=1, max_length=200)],
        pictured: bool | None = None,
        max_age: float | None = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 20,
    ) -> words.Links:
        return words.links(s, word, pictured=pictured, max_age=max_age, limit=limit)

    @app.get("/api/v1/pronunciations")
    def get_pronunciation(
        text: Annotated[str, Query(min_length=1, max_length=200)],
        meaning: Annotated[str, Query(max_length=40)] = "",
    ) -> pronunciation.Said:
        return pronunciation.say(text, meaning=meaning, pos=pronunciation.part_of_speech(meaning))

    @app.get("/api/v1/meanings/{id}")
    def get_meaning(id: str, s: DbSession) -> wordlists.MeaningDetail:
        return wordlists.meaning(s, id)

    @app.post("/api/v1/understand")
    def post_understand(body: understanding.Ask, s: DbSession) -> understanding.Understood:
        answer = understanding.understand(s, body)
        if body.meaning:  # bring the vectors up to the concepts, without holding this answer or a restart
            understanding.refresh_behind(records.engine())
        return answer

    @app.get("/api/v1/places")
    def get_places() -> tuple[understanding.Place, ...]:
        return understanding.places()

    @app.get("/api/v1/concepts")
    def get_concepts(s: DbSession) -> concepts.Book:
        return concepts.book(s)

    @app.get("/api/v1/categories")
    def get_categories(s: DbSession) -> categories.Categories:
        return categories.book(s)

    # Runs only while `main` serves (`run_placing`), so an app made in a test or by `openapi` asks no model.
    def place_new() -> None:
        with Session(records.engine()) as s:
            categories.place(s)

    app.state.placing = Ticker(PLACE_EVERY_S, place_new, name="categories", immediately=True)

    @app.get("/api/v1/concepts/version")
    def get_concepts_version(s: DbSession) -> concepts.Version:
        return concepts.Version(version=concepts.version(s))

    @app.get("/api/v1/concepts/{id}")
    def get_concept(id: int, s: DbSession) -> concepts.ConceptOut:
        return concepts.one(s, id)

    @app.post("/api/v1/concepts")
    def post_concept(body: concepts.NewConcept, s: DbSession) -> concepts.Ensured:
        return concepts.ensure(s, body)

    @app.patch("/api/v1/concepts/{id}")
    def patch_concept(id: int, body: concepts.Change, s: DbSession) -> concepts.ConceptOut:
        return concepts.change(s, id, body)

    @app.post("/api/v1/concepts/{id}/names")
    def post_concept_name(id: int, body: concepts.Name, s: DbSession) -> concepts.ConceptOut:
        return concepts.add_name(s, id, body)

    @app.delete("/api/v1/concepts/{id}/names")
    def delete_concept_name(
        id: int, s: DbSession, text: Annotated[str, Query(min_length=1, max_length=200)]
    ) -> concepts.ConceptOut:
        return concepts.remove_name(s, id, text)

    @app.post("/api/v1/concepts/{id}/merge")
    def post_concept_merge(id: int, body: concepts.Merge, s: DbSession) -> concepts.ConceptOut:
        return concepts.merge(s, id, body.other, body.tags)

    @app.get("/api/v1/materials")
    def get_materials(s: DbSession, family: str = "") -> list[materials.Material]:
        return materials.listed(s, family)

    @app.get("/api/v1/concepts/{id}/materials")
    def get_concept_materials(id: int, s: DbSession) -> materials.Plausible:
        return materials.plausible(s, id)

    @app.get("/api/v1/colouring")
    def get_colouring(s: DbSession, concept: Annotated[list[int], Query()]) -> list[colouring.Colouring]:
        return colouring.colouring(s, concept)

    @app.get("/api/v1/colours")
    def get_colours() -> list[colouring.ColourEntry]:
        return colouring.list_colours()

    @app.get("/api/v1/world/gaps")
    def get_world_gaps(
        s: DbSession,
        list: Annotated[str | None, Query(max_length=120)] = None,
        require: Annotated[list[str], Query()] = ["size_m", "mass_kg"],  # noqa: B006
    ) -> world.WorldGapsReport:
        return world.gaps(s, word_list=list, require=require)

    @app.get("/api/v1/concepts/{id}/world")
    def get_concept_world(id: int, s: DbSession) -> list[world.WorldFactsOut]:
        return world.list_for(s, id)

    @app.put("/api/v1/concepts/{id}/world")
    def put_concept_world(
        id: int,
        body: world.WorldFactsIn,
        s: DbSession,
        variant: Annotated[str, Query(max_length=world.MAX_VARIANT)] = "",
    ) -> world.WorldFactsOut:
        return world.put(s, id, body, variant=variant)

    @app.delete("/api/v1/concepts/{id}/world", status_code=204)
    def delete_concept_world(
        id: int,
        s: DbSession,
        variant: Annotated[str, Query(max_length=world.MAX_VARIANT)] = "",
    ) -> Response:
        world.delete(s, id, variant=variant)
        return Response(status_code=204)

    @app.get("/api/v1/game-worlds")
    def get_game_worlds(s: DbSession) -> list[game_worlds.GameWorldSummary]:
        return game_worlds.summaries(s)

    # Sent as stored: a revision was checked before it was published, and is the same bytes to everyone.
    @app.get("/api/v1/game-worlds/{slug}/document", response_class=JsonLd)
    def get_game_world(slug: str, s: DbSession, revision: Revision = None) -> Response:
        found = game_worlds.published(s, slug, revision)
        return JsonLd(found.document)

    @app.get("/api/v1/game-worlds/{slug}/where")
    def get_where(slug: str, thing: ThingName, s: DbSession, revision: Revision = None) -> game_worlds.Whereabouts:
        return game_worlds.graph(s, slug, revision).where(thing)

    @app.get("/api/v1/game-worlds/{slug}/contents")
    def get_contents(slug: str, thing: ThingName, s: DbSession, revision: Revision = None) -> game_worlds.ThingContents:
        return game_worlds.graph(s, slug, revision).contents(thing)

    @app.get("/api/v1/game-worlds/{slug}/route")
    def get_route(
        slug: str,
        start: ThingName,
        end: ThingName,
        s: DbSession,
        mode: game_worlds.Mode = "walking",
        revision: Revision = None,
    ) -> game_worlds.Route:
        return game_worlds.graph(s, slug, revision).route(start, end, mode)

    add_mcp(app, lambda: Session(records.engine()))
    web.add_web(app, STATIC, LANDING)  # last: its catch-all serves the web app at every other path
    return app


def main(argv: Sequence[str] | None = None) -> None:
    web.serve(
        run_placing(create_app()), argv, default_port=8378, banner=f"settings and database: {settings.SETTINGS.home()}"
    )
