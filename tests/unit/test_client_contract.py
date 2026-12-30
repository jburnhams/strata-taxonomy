"""Locks `strata_python.clients.taxonomy.TaxonomyClient` to this server's OpenAPI schema and live HTTP routes."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from pathlib import Path

import pytest
from fastapi import FastAPI
from strata_python.client import Rejected
from strata_python.clients.taxonomy import (
    TAXONOMY_SCHEMA_MODELS,
    TAXONOMY_V1_ROUTES,
    PartFact,
    TaxonomyClient,
    WorldFacts,
)
from strata_python.testing import assert_client_covers_openapi

from taxonomy import checkout, concepts, db, materials
from taxonomy.server.app import create_app


def test_taxonomy_client_covers_every_v1_route_and_model() -> None:
    assert_client_covers_openapi(
        create_app(),
        client_routes=TAXONOMY_V1_ROUTES,
        model_fields=TAXONOMY_SCHEMA_MODELS,
        client_cls=TaxonomyClient,
        path_prefix="/api/v1",
        # Where each fact came from is for whoever mends the facts here; no app reads it.
        # A word's sources are read from `raw` until the client names them.
        ignore_fields={"WorldFactsOut": {"origins"}, "ListItem": {"sources", "skills", "phonics"}},
    )


def test_taxonomy_client_live_http_round_trip(
    live_app: Callable[[FastAPI], AbstractContextManager[str]],
    repo: Path,
    db_env: str,
) -> None:
    del db_env
    with db.session() as s:
        checkout.import_checkout(s, repo)
        materials.seed(s)
        door = concepts.ensure(s, concepts.NewConcept(name="door", category="objects")).concept
        handle = concepts.ensure(s, concepts.NewConcept(name="handle", category="objects")).concept
        door_id, handle_id = door.id, handle.id

    with live_app(create_app()) as base:
        client = TaxonomyClient(base)
        book = client.concepts()
        assert any(c.id == door_id for c in book.concepts)
        assert client.concept(door_id).name == "door"

        saved = client.set_world(
            door_id,
            WorldFacts(
                measure="h",
                size_m=2.05,
                mass_kg=0.0,
                shape_hint="box",
                typical_materials=("wood",),
                usual_colours=("brown",),
                affordances=("openable",),
                actions=("open",),
                states=("open", "closed"),
                sound_actions={"use": "creak"},
                basis="typical",
                source="contract test",
            ),
            parts=[(handle_id, "grip", 1, "hinge")],
        )
        assert saved.states == ("closed", "open")
        assert saved.parts == (PartFact(handle_id, "handle", "grip", 1, "hinge"),)
        assert client.world(door_id) == (saved,)

        mats = client.materials("wood")
        assert any(m.name == "oak" for m in mats)
        plausible = client.plausible_materials(door_id)
        assert any(m.name == "oak" for m in plausible.main)

        colours = client.colours()
        assert any(c.name == "grey" and "gray" in c.aliases for c in colours)
        colouring = client.colouring([door_id])
        assert colouring[0].usual == ("brown",)

        gaps = client.world_gaps(require=["size_m", "mass_kg"])
        assert any(g.name == "handle" for g in gaps.gaps)

        # The client does not name these yet, so `raw` is how an app reads them.
        item = client.word_list("picture-words").items[0]
        assert (item.raw["skills"], item.raw["sources"], item.raw["phonics"]) == ([], [], None)

        word_page = client.words(limit=5)
        if word_page.items:
            first = word_page.items[0].word
            assert client.word_links(first).word == first
        else:
            with pytest.raises(Rejected):
                client.word_links("door")
        with pytest.raises(Rejected, match="dictionaries"):
            client.pronunciation("door")

        client.delete_world(door_id)
        assert client.world(door_id) == ()
