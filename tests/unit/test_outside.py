import json
from collections.abc import Callable
from contextlib import AbstractContextManager
from urllib.parse import parse_qs

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse
from outside_samples import FILES, sources, write_sources
from strata_python.http import Http, HttpError

from taxonomy import outside

Live = Callable[[FastAPI], AbstractContextManager[str]]


def test_each_format_gives_its_items_with_their_own_ids():
    write_sources(outside.folder())
    found = {i.id: (i.label, i.text) for s in sources() for i in outside.items(s)}
    assert found == {
        "ts:VERSION": ("VERSION", ""),
        "ts:Tool": ("Tool", "Something the client can call. Tools are listed first."),
        "json:SessionId": ("SessionId", "Names a session."),
        "json:Level": ("Level", ""),
        "json:Level/deep": ("deep", "Thinks for longer."),
        "json:SubagentUpdate": ("SubagentUpdate", "Says a child was started."),
        "proto:Artifact": ("Artifact", "Work the agent did."),
        "yaml:gen_ai.operation.name": ("gen_ai.operation.name", "The operation. Listed below."),
        "yaml:gen_ai.operation.name/invoke_agent": ("invoke_agent", "Invoke an agent"),
        "yaml:gen_ai.agent.id": ("gen_ai.agent.id", ""),
        "owl:Activity": ("activity", "Something that happens over time."),
        "owl:Plain": ("Plain", ""),
        "md:task-basics": (
            "Task basics",
            "A task joins a dataset and a scorer. ```bash # a comment, not a heading ```",
        ),
        "md:empty": ("Empty", ""),
        "audioset:m/07rpkh9": ("Moo", "The classic communication sound made by a cow or bull."),
        "audioset:t/dd00099": ("Generic impact sounds", ""),
    }


def ids(words: str, **options: object) -> list[str]:
    return [i.id for i in outside.search(words, sources=write_sources(outside.folder()), **options)]  # type: ignore[arg-type]


def test_search_puts_a_name_before_a_mention_and_needs_every_word():
    assert ids("agent") == ["yaml:gen_ai.operation.name/invoke_agent", "yaml:gen_ai.agent.id", "proto:Artifact"]
    assert ids("agent invoke") == ["yaml:gen_ai.operation.name/invoke_agent"]
    assert ids("sub-agents") == ["json:SubagentUpdate"]
    assert ids("agent", limit=1) == ["yaml:gen_ai.operation.name/invoke_agent"]
    assert ids("agent", only="proto") == ["proto:Artifact"]
    assert ids("zebra") == []


def test_search_refuses_an_unknown_source_no_words_and_sources_not_fetched():
    with pytest.raises(ValueError, match=r"no source 'iso'\. Use one of: ts, json"):
        ids("agent", only="iso")
    with pytest.raises(ValueError, match="at least one word"):
        ids(" - ")
    (outside.folder() / "ts").unlink()
    with pytest.raises(ValueError, match="run: taxonomy outside fetch"):
        outside.search("agent", sources=sources())


def test_read_gives_one_item_and_catches_an_id_that_does_not_exist():
    pinned = write_sources(outside.folder())
    assert outside.read("ts:Tool", sources=pinned).label == "Tool"
    for made_up in ("ts:Hammer", "iso:Tool", "Tool", "wd:agent"):
        with pytest.raises(KeyError, match=f"There is no {made_up} in the outside sources"):
            outside.read(made_up, sources=pinned)


def test_fetch_downloads_once_and_refuses_a_file_that_changed(live_app: Live):
    app = FastAPI()
    asked: list[str] = []

    @app.get("/{name}", response_class=PlainTextResponse)
    def get_file(name: str) -> str:
        asked.append(name)
        return FILES[name][0] + ("changed" if len(asked) > len(FILES) else "")

    http = Http("test", min_interval=0, attempts=1)
    with live_app(app) as base:
        pinned = sources(base)
        assert [(s.name, n) for s, n in outside.fetch(pinned, http)][:3] == [("ts", 2), ("json", 4), ("proto", 1)]
        outside.fetch(pinned, http)
        assert asked == list(FILES)
        (outside.folder() / "proto").write_text("cut sho", encoding="utf-8")
        with pytest.raises(ValueError, match="proto is no longer the file that was pinned"):
            outside.fetch(pinned, http)
    with pytest.raises(HttpError):
        outside.fetch(pinned, http)
    assert (outside.folder() / "proto").read_text(encoding="utf-8") == "cut sho"


def row(item: str, **values: str) -> dict[str, dict[str, str]]:
    return {k: {"value": v} for k, v in {"item": f"http://www.wikidata.org/entity/{item}", **values}.items()}


@pytest.fixture
def wikidata(live_app: Live, monkeypatch: pytest.MonkeyPatch):
    """A stand-in for the query service that keeps the queries it was sent."""
    app = FastAPI()
    queries: list[str] = []

    @app.get("/sparql")
    def sparql(request: Request) -> dict[str, object]:
        query = parse_qs(request.url.query)["query"][0]
        queries.append(query)
        if "EntitySearch" in query:
            rows = [row("Q7", itemLabel="agent", itemDescription="one who acts"), row("Q8", itemLabel="Q8")]
        elif "wd:Q7 " in query:
            rows = [row("Q7", itemLabel="agent", parentLabel=p) for p in ("role", "cause")]
        else:
            rows = []
        return {"results": {"bindings": rows}}

    with live_app(app) as base:
        monkeypatch.setattr(outside, "SPARQL", f"{base}/sparql")
        yield queries


def test_wikidata_is_searched_read_and_remembered(wikidata: list[str]):
    found = outside.wikidata_search('an "agent"\n', limit=5)
    assert [(i.id, i.label, i.text) for i in found] == [("wd:Q7", "agent", "one who acts")]
    assert json.dumps('an "agent"') in wikidata[0]  # what was asked for stays inside its string
    assert outside.read("wd:Q7").text == " (a kind of: cause, role)"
    outside.read("wd:Q7")
    assert len(wikidata) == 2
    with pytest.raises(KeyError, match="no wd:Q99"):
        outside.read("wd:Q99")


def test_wikidata_not_answering_is_a_sentence(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(outside, "SPARQL", "http://127.0.0.1:1/sparql")
    with pytest.raises(ValueError, match=r"Wikidata did not answer .* go on without it"):
        outside.wikidata_search("agent", http=Http("test", min_interval=0, attempts=1))
