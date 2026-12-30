from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from pathlib import Path

import pytest
from fastapi import FastAPI
from outside_samples import write_sources
from sample_checkout import edit
from strata_python.mcp import McpHttpClient

from taxonomy import cli, outside

Tools = Callable[..., tuple[str, bool]]


def caller(url: str) -> Tools:
    client = McpHttpClient(url)

    def call(tool: str, **args: object) -> tuple[str, bool]:
        answer = client.call_tool(tool, args)
        return str(answer["content"][0]["text"]), bool(answer.get("isError"))

    return call


@pytest.fixture
def base(
    db_env: str,
    repo: Path,
    live_app: Callable[[FastAPI], AbstractContextManager[str]],
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[str]:
    """The real server on a loopback port, holding the sample checkout and the sample outside sources."""
    from taxonomy.server.app import create_app

    edit(repo, "domains/agents/glossary.md", "- **Facet**: `area`", "- **Category**: plan\n- **Facet**: `area`")
    assert cli.main(["import", str(repo)]) == 0
    # The functions' defaults hold the real sources, so the sample ones are passed in their place.
    pinned = write_sources(outside.folder())
    search, read = outside.search, outside.read
    monkeypatch.setattr(outside, "search", lambda words, **kw: search(words, sources=pinned, **kw))
    monkeypatch.setattr(outside, "read", lambda item: read(item, sources=pinned))
    with live_app(create_app()) as url:
        yield url


def test_the_tools_read_only_and_answer_our_terms(base: str):
    tools = McpHttpClient(f"{base}/mcp").list_tools()
    assert [t.name for t in tools] == [
        "search_terms",
        "read_term",
        "find_words",
        "search_outside",
        "read_outside",
        "read_world",
        "list_materials",
        "read_colouring",
        "list_colours",
        "world_gaps",
    ]
    assert all((t.annotations or {}).get("readOnlyHint") for t in tools)

    call = caller(f"{base}/mcp")
    found, _ = call("search_terms", words="nudge")
    assert found.startswith("- steer [agents/glossary/steer]: A steer is a message")
    assert found.endswith("(found by its alias “nudge”)")
    assert call("search_terms", words="zebra")[0].startswith("Nothing found")
    entry, _ = call("read_term", domain="agents", key="eval")
    assert entry.startswith("eval [agents/glossary/eval]\nDefinition: An eval is a repeatable test")
    assert "Linked from: Style (matches), steer (related), Area (values)" in entry
    assert "The same word elsewhere: pictures/glossary/eval" in entry
    # The sample's word list gives no IPA: its words are found, and a sound finds none.
    assert call("find_words")[0].startswith("- ")
    assert call("find_words", sound="ʃ") == ("No word meets all of that.", False)
    assert call("find_words", limit=1)[0].endswith("narrow the search or raise the limit.")
    assert call("find_words", sound="xyz")[1]
    assert call("read_term", domain="agents", key="zebra") == ("There is no zebra in agents/glossary.", True)


def test_the_blind_tools_leave_the_first_readers_answers_out(base: str):
    everything, _ = caller(f"{base}/mcp")("read_term", domain="agents", key="steer")
    blind, _ = caller(f"{base}/mcp/blind")("read_term", domain="agents", key="steer")
    assert "Category: plan" in everything
    assert "History: " in everything
    assert [x for x in everything.splitlines() if x not in blind.splitlines()] == [
        x for x in everything.splitlines() if x.startswith(("Category", "History"))
    ]


def test_the_outside_sources(base: str, monkeypatch: pytest.MonkeyPatch):
    call = caller(f"{base}/mcp/blind")
    assert call("search_outside", words="tool") == (
        "- Tool [ts:Tool]: Something the client can call. Tools are listed first.",
        False,
    )
    assert call("search_outside", words="zebra")[0].startswith("Nothing found")
    assert call("search_outside", words="tool", source="iso")[1]
    assert call("read_outside", id="ts:Tool")[0].startswith("Tool [ts:Tool]\nSomething the client")
    assert call("read_outside", id="owl:Plain") == ("Plain [owl:Plain]\nIt gives no definition.", False)
    assert call("read_outside", id="ts:Hammer") == (
        "There is no ts:Hammer in the outside sources. Search for it first.",
        True,
    )
    item = outside.Item(id="wd:Q7", label="agent", text="x" * 301)
    monkeypatch.setattr(outside, "wikidata_search", lambda words, limit: [item])
    assert call("search_outside", words="agent", source="wd")[0] == f"- agent [wd:Q7]: {'x' * 300}…"


def test_read_world_tool_and_new_world_tools(base: str):
    from taxonomy import concepts, db, materials, world
    from taxonomy.models import ConceptWorld

    call = caller(f"{base}/mcp")
    assert call("read_world")[1]
    assert call("read_world", name="table", concept_id=1)[1]
    assert call("read_world", name="unicorn")[1]
    assert call("list_materials")[0] == "No materials found."
    colours_text, colours_err = call("list_colours")
    assert not colours_err
    assert "grey: #9e9e9e (aliases: gray)" in colours_text
    assert "gold: #f2bc1a [metallic]" in colours_text

    with db.session() as s:
        materials.seed(s)
        table = concepts.ensure(s, concepts.NewConcept(name="table", category="furniture")).concept
        leg = concepts.ensure(s, concepts.NewConcept(name="leg", category="furniture")).concept
        assert "no world facts recorded" in call("read_world", concept_id=table.id)[0]
        # Populate every field of WorldFactsOut and PartOut to guard against silent MCP omissions.
        world.put(
            s,
            table.id,
            world.WorldFactsIn(
                measure="h",
                size_m=0.75,
                mass_kg=18.0,
                shape_hint="compound",
                restitution=0.12,
                friction=0.63,
                material_family="furniture_sentinel",
                density_kg_m3=712.0,
                typical_materials=["wood"],
                usual_colours=["brown"],
                affordances=["support_surface"],
                wear_slot="hands",
                actions=["push"],
                states=["whole", "broken"],
                sound_actions={"impact": "knock"},
                parts=[world.PartIn(part_id=leg.id, role="support", count=4, joint="fixed")],
                basis="measured",
                source="lab_sentinel",
            ),
        )
        s.query(ConceptWorld).update({"origins": {"size_m": "abo:table 751"}})
        s.commit()
    text, is_err = call("read_world", name="table")
    assert not is_err
    expected_tokens = (
        "table [concept",
        "h=0.75 m",
        "mass=18 kg",
        "shape=compound",
        "restitution=0.12",
        "friction=0.63",
        "material_family=furniture_sentinel",
        "density=712 kg/m3",
        "materials=wood",
        "usual_colours=brown",
        "affordances=support_surface",
        "wear_slot=hands",
        "actions=push",
        "states=broken, whole",
        "sounds=impact:knock",
        "basis=measured (lab_sentinel)",
        "filled in from: size_m=abo:table 751",
        "4\u00d7 leg",
        "[joint=fixed]",
    )
    for token in expected_tokens:
        assert token in text, f"missing {token!r} in read_world output: {text}"
    assert set(world.WorldFactsOut.model_fields) - {"variant", "parts"} == {
        "measure",
        "size_m",
        "mass_kg",
        "shape_hint",
        "restitution",
        "friction",
        "material_family",
        "density_kg_m3",
        "typical_materials",
        "usual_colours",
        "affordances",
        "wear_slot",
        "actions",
        "states",
        "sound_actions",
        "basis",
        "source",
        "origins",
    }

    mats_text, mats_err = call("list_materials", family="wood")
    assert not mats_err
    assert "oak" in mats_text
    assert "basis=estimate (rounded handbook values)" in mats_text
    assert "steel" not in mats_text

    col_text, col_err = call("read_colouring", concept_ids=[table.id])
    assert not col_err
    assert "usual=brown" in col_text
    assert call("read_colouring", concept_ids=[999999])[1]

    gaps_text, gaps_err = call("world_gaps", require=["size_m", "states"])
    assert not gaps_err
    assert "Checked " in gaps_text
    assert call("world_gaps", require=["bogus"])[1]
