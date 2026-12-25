"""Small outside sources in each format outside.py reads, with the shapes the real files have, and a stand-in for
strata-agent. The wording is made up."""

import hashlib
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from fastapi import FastAPI

from taxonomy import outside
from taxonomy.outside import Parser, Source

SCHEMA_TS = """\
/* not a doc comment */
/** @internal */
export const VERSION = "1";

/**
 * Something the client can call.
 * Tools are listed first.
 *
 * @category `tools/list`
 */
export interface Tool extends Base {
  /** A field, not an export. */
  name: string;
}

export interface Undocumented {}
"""
SCHEMA_JSON = """{"$defs": {
  "SessionId": {"description": "Names a\\nsession.", "type": "string"},
  "Level": {"oneOf": [{"const": "deep", "description": "Thinks for longer."}, {"title": "other"}]},
  "SubagentUpdate": {"description": "Says a child was started."}
}}"""
PROTO = """\
// Work the agent
// did.
message Artifact {
  // Its id.
  string id = 1;
}
message Bare {}
"""
REGISTRY = """\
attributes:
  - key: gen_ai.operation.name
    type:
      members:
        - {id: invoke_agent, value: invoke_agent, brief: Invoke an agent}
    brief: The operation.
    note: >
      Listed below.
  - key: gen_ai.agent.id
    type: string
"""
OWL = """\
<?xml version="1.0"?>
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns:rdfs="http://www.w3.org/2000/01/rdf-schema#"
         xmlns:owl="http://www.w3.org/2002/07/owl#" xmlns="http://example.org/o#">
  <owl:Ontology rdf:about="http://example.org/o#"/>
  <owl:Class rdf:about="http://example.org/o#Activity">
    <rdfs:label>activity</rdfs:label>
    <rdfs:comment>A remark.</rdfs:comment>
    <definition>Something that happens over time.</definition>
  </owl:Class>
  <owl:Class rdf:about="http://example.org/o#Plain"/>
  <owl:Class rdf:about="http://elsewhere.example/Thing"><rdfs:label>thing</rdfs:label></owl:Class>
</rdf:RDF>
"""
GUIDE = """\
---
title: Guide
---
## `Task` basics {#basics}

A task joins a dataset
and a scorer.

```bash
# a comment, not a heading
```

### Empty
"""
AUDIOSET = """[
  {"id": "/m/07rpkh9", "name": "Moo", "description": "The classic communication sound made by a cow or bull."},
  {"id": "/t/dd00099", "name": "Generic impact sounds", "description": ""}
]"""

FILES: dict[str, tuple[str, Parser]] = {
    "ts": (SCHEMA_TS, outside.typescript),
    "json": (SCHEMA_JSON, outside.json_schema),
    "proto": (PROTO, outside.protobuf),
    "yaml": (REGISTRY, outside.otel_registry),
    "owl": (OWL, outside.ontology("http://example.org/o#")),
    "md": (GUIDE, outside.markdown),
    "audioset": (AUDIOSET, outside.audioset),
}


def sources(base: str = "http://127.0.0.1:1") -> tuple[Source, ...]:
    return tuple(
        Source(name, f"The {name} source", "1", f"{base}/{name}", hashlib.sha256(text.encode()).hexdigest(), parse)
        for name, (text, parse) in FILES.items()
    )


def write_sources(folder: Path) -> Sequence[Source]:
    """The sources as if they had been fetched."""
    folder.mkdir(parents=True, exist_ok=True)
    for name, (text, _) in FILES.items():
        (folder / name).write_bytes(text.encode())
    return sources()


def fake_agent(answer: Callable[[str], str], *, turns: int = 3) -> tuple[FastAPI, list[dict[str, Any]]]:
    """A strata-agent whose every run is done when it is asked about: `answer(subject)` is the run's summary."""
    app = FastAPI()
    bodies: list[dict[str, Any]] = []

    @app.post("/api/runs")
    def post_run(body: dict[str, Any]) -> dict[str, Any]:
        bodies.append(body)
        return {"id": len(bodies), "status": "queued", "model": body["model"]}

    @app.get("/api/runs/{run_id}")
    def get_run(run_id: int) -> dict[str, Any]:
        said = answer(bodies[run_id - 1]["subject"])
        outcome = {"status": "done", "summary": said}
        return {
            "id": run_id,
            "status": "done",
            "model": "group",
            "resolved_model": "m-1",
            "turns": turns,
            "outcome": outcome,
        }

    return app, bodies
