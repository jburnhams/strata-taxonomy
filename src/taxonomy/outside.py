"""The outside sources a term is checked against before it is defined here (taxonomies `design/reuse.md`): standards,
schemas and ontologies whose words others already use.

    taxonomy outside fetch             download the pinned files into the app's home
    taxonomy outside find "tool call"  search them, as an agent does through the MCP tools (server/mcp_tools.py)

Each file is pinned to a version and to its SHA-256, so two readers read the same words, and what the parsers are given
is what was looked at when the pin was made. Nothing is kept in the database: these are other people's definitions, read
from their own files. An item's id (`mcp:Tool`, `prov:Activity`) is the one the `matches.sssom.tsv` tables use.

Wikidata is too large to pin or download, so it is asked over its query service and the answers are kept for a week."""

import hashlib
import json
import re
import urllib.parse
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, cast

import yaml
from strata_python.contracts import ApiModel
from strata_python.files import DiskCache, write_bytes_atomic
from strata_python.http import Http

from taxonomy import settings

WIKIDATA = "wd"
SPARQL = "https://query.wikidata.org/sparql"
WEEK_S = 7 * 86400
RAW = "https://raw.githubusercontent.com"


class Item(ApiModel):
    id: str
    label: str
    text: str


Parser = Callable[[str], Iterable[tuple[str, str, str]]]  # key, label, text


@dataclass(frozen=True)
class Source:
    name: str
    title: str
    version: str
    url: str
    sha256: str
    parse: Parser


def _words(text: str) -> str:
    return " ".join(text.split())


def typescript(text: str) -> Iterator[tuple[str, str, str]]:
    """Exported types and constants with their JSDoc, without its `@category` and `@example` tags."""
    for m in re.finditer(r"/\*\*((?:(?!\*/).)*)\*/\s*export (?:interface|type|const) (\w+)", text, re.DOTALL):
        lines = [re.sub(r"^\s*\* ?", "", line) for line in m[1].splitlines()]
        kept = [x for x in lines if not x.lstrip().startswith(("@", "{@"))]
        yield m[2], m[2], _words(" ".join(kept))


def json_schema(text: str) -> Iterator[tuple[str, str, str]]:
    """Every definition, and every named choice of one (`SessionConfigOptionCategory/thought_level`)."""
    defs = cast(dict[str, dict[str, Any]], json.loads(text)["$defs"])
    for name, d in defs.items():
        yield name, name, _words(d.get("description", ""))
        for choice in cast(list[dict[str, Any]], d.get("oneOf") or d.get("anyOf") or []):
            if "const" in choice:
                yield f"{name}/{choice['const']}", str(choice["const"]), _words(choice.get("description", ""))


def protobuf(text: str) -> Iterator[tuple[str, str, str]]:
    for m in re.finditer(r"((?:^[ \t]*//.*\n)+)[ \t]*(?:message|enum|rpc) (\w+)", text, re.MULTILINE):
        yield m[2], m[2], _words(re.sub(r"^[ \t]*//", " ", m[1], flags=re.MULTILINE))


def otel_registry(text: str) -> Iterator[tuple[str, str, str]]:
    """Every attribute, and every value a closed attribute lists (`gen_ai.operation.name/invoke_agent`)."""
    for a in cast(list[dict[str, Any]], yaml.safe_load(text)["attributes"]):
        key = str(a["key"])
        yield key, key, _words(f"{a.get('brief') or ''} {a.get('note') or ''}")
        kind = a.get("type")
        members = cast(dict[str, list[dict[str, Any]]], kind).get("members", []) if isinstance(kind, dict) else []
        for m in members:
            yield f"{key}/{m['id']}", str(m["id"]), _words(f"{m.get('brief') or ''} {m.get('note') or ''}")


_RDF = "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}about"
_LABEL = "{http://www.w3.org/2000/01/rdf-schema#}label"


def ontology(namespace: str) -> Parser:
    """The classes and properties of an OWL file in RDF/XML, with the first definition or comment each one has."""

    def parse(text: str) -> Iterator[tuple[str, str, str]]:
        # The file's SHA-256 was checked when it was fetched, so this is not XML from a stranger.
        for node in ET.fromstring(text):  # noqa: S314
            about = node.get(_RDF, "")
            if not about.startswith(namespace) or about == namespace:
                continue
            said = {c.tag.rsplit("}", 1)[-1]: c.text for c in reversed(node) if c.text and c.text.strip()}
            meaning = next((said[k] for k in ("definition", "IAO_0000115", "comment") if k in said), None)
            key = about.removeprefix(namespace)
            yield key, _words(node.findtext(_LABEL) or key), _words(meaning or "")

    return parse


def audioset(text: str) -> Iterator[tuple[str, str, str]]:
    """Every class of Google AudioSet's `ontology.json`. Leading slashes are stripped so CURIEs stay clean."""
    for entry in cast(list[dict[str, Any]], json.loads(text)):
        key = str(entry["id"]).lstrip("/")
        yield key, _words(str(entry["name"])), _words(str(entry.get("description") or ""))


def markdown(text: str) -> Iterator[tuple[str, str, str]]:
    """A prose specification by section. Its ids are made from the headings: it gives its words none of its own."""
    heading, body, fenced = "", list[str](), False
    for line in [*text.splitlines(), "# "]:
        fenced ^= line.lstrip().startswith("```")
        m = None if fenced else re.match(r"#{1,6}\s+(.*?)\s*(?:\{#.*\})?$|# $", line)
        if m is None:
            body.append(line)
            continue
        if heading:
            yield re.sub(r"[^a-z0-9]+", "-", heading.lower()).strip("-"), heading, _words(" ".join(body))[:2000]
        heading, body = (m[1] or "").replace("`", ""), []


SOURCES: tuple[Source, ...] = (
    Source(
        "mcp",
        "Model Context Protocol, schema",
        "2026-07-28",
        f"{RAW}/modelcontextprotocol/modelcontextprotocol/fb2bcf7ed6be7c262d60b4323690b08d08b8c1ad/schema/2026-07-28/schema.ts",
        "862681b71ee6323250ee47741796e6c7503c1649bfdaa303748fb39323028464",
        typescript,
    ),
    Source(
        "mcpapps",
        "MCP Apps specification",
        "2026-01-26",
        f"{RAW}/modelcontextprotocol/ext-apps/28501ce9f6db6f3adf170915ebdbb2dac6915da3/specification/2026-01-26/apps.mdx",
        "ee452a7d1b9b7fb900acfeb4d6932d3963375b0f3f37d196a4b93eb80312af0e",
        markdown,
    ),
    Source(
        "acp",
        "Agent Client Protocol, schema",
        "v1, 3a76634",
        f"{RAW}/agentclientprotocol/agent-client-protocol/3a7663474fab6b2c595d1b3c9ff31bbcdf963c58/schema/v1/schema.json",
        "9b3ba97760fe8f0815d2cbc10a9da5fe8cbdf6cee2529e776ed57dda199e3d55",
        json_schema,
    ),
    Source(
        "a2a",
        "Agent2Agent protocol",
        "bdd9c9e",
        f"{RAW}/a2aproject/A2A/bdd9c9edfaeb11c33714fee059bd73c65ddda4d9/specification/a2a.proto",
        "945df6e34001b2bfd0fd62d9484b63094dfad9d78705e41e2873441c419ae2d1",
        protobuf,
    ),
    Source(
        "otel",
        "OpenTelemetry conventions for generative AI",
        "984cd33, in development",
        f"{RAW}/open-telemetry/semantic-conventions-genai/984cd33869dc48a0121705af82e74f4a49915ac6/model/gen-ai/registry.yaml",
        "94b6fd7129075de19d53dc9fb38b3e17dd2a089a36d74780b371c2fd160d9bda",
        otel_registry,
    ),
    Source(
        "otelspec",
        "OpenTelemetry specification, overview",
        "0600e6c",
        f"{RAW}/open-telemetry/opentelemetry-specification/0600e6cfbf0b01174c853d478395bc1a099547fa/specification/overview.md",
        "6b0b9825b6c06dc42b2bd26665bc695536e700beed337dde930b940e31b1e79e",
        markdown,
    ),
    Source(
        "agentskills",
        "Agent Skills specification",
        "83021e2",
        f"{RAW}/agentskills/agentskills/83021e2be457a9b6679148719c1f6074f0ad975e/docs/specification.mdx",
        "b9079c0c10b7930e8c6a20ff2bc10cda2a3343c55185120e3f1116a1a529b220",
        markdown,
    ),
    Source(
        "inspect",
        "Inspect, tasks",
        "72a6aa9",
        f"{RAW}/UKGovernmentBEIS/inspect_ai/72a6aa960b56704d096468ef943ddf5fb0e9c6b5/docs/tasks.qmd",
        "5353cb47e130657cb2d39d72967b1e5c286768bbbd77bd87c941252f0440b116",
        markdown,
    ),
    Source(
        "prov",
        "PROV, the W3C provenance ontology",
        "2013-04-30",
        "https://www.w3.org/ns/prov.owl",
        "f3215f125851de00b16ccba68f12f1aee02328969e9e0bc73a00cd60fc0a498c",
        ontology("http://www.w3.org/ns/prov#"),
    ),
    Source(
        "aio",
        "Artificial Intelligence Ontology",
        "2026-07-22",
        f"{RAW}/berkeleybop/artificial-intelligence-ontology/397851c547d1c4d8f06ef184f63c1d40bc86937a/aio.owl",
        "59dd789efadc469d7c992f9e178d3e380e3ddfeecf86793f8d704fc92a5a7607",
        ontology("https://w3id.org/aio/"),
    ),
    Source(
        "audioset",
        "Google AudioSet Ontology",
        "d417d32",
        f"{RAW}/audioset/ontology/d417d32bf59c711abb5910fd2f76a0eb44697991/ontology.json",
        "9c685f4403eecc3ca9be37fd7285cf212feaaea6ff7229d3e7ca89e0d1f2d15d",
        audioset,
    ),
)


def folder() -> Path:
    return Path(settings.SETTINGS.home()) / "outside"


def _http() -> Http:
    # A generic name: these services are told what is asking, not whose app it is.
    return Http("glossary-lookup/1.0", cache=DiskCache(folder() / "wikidata"), attempts=3, max_wait=20)


def fetch(sources: Sequence[Source] = SOURCES, http: Http | None = None) -> list[tuple[Source, int]]:
    """Download what is not here yet, and say how many items each source holds. ValueError when a file is not the one
    that was pinned: someone has to look at it, not a parser."""
    http = http or _http()
    out: list[tuple[Source, int]] = []
    for source in sources:
        path = folder() / source.name
        if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != source.sha256:
            data = http.get(source.url).raise_for_status().body
            if hashlib.sha256(data).hexdigest() != source.sha256:
                raise ValueError(
                    f"{source.url} is no longer the file that was pinned. Read it, then update outside.py."
                )
            path.parent.mkdir(parents=True, exist_ok=True)
            write_bytes_atomic(path, data)
        out.append((source, len(_items(source, path.stat().st_mtime_ns))))
    return out


@lru_cache(maxsize=64)
def _items(source: Source, _changed: int) -> tuple[Item, ...]:
    text = (folder() / source.name).read_text(encoding="utf-8")
    return tuple(Item(id=f"{source.name}:{key}", label=label, text=t) for key, label, t in source.parse(text))


def items(source: Source) -> tuple[Item, ...]:
    path = folder() / source.name
    if not path.exists():
        raise ValueError("The outside sources are not here yet. On the server, run: taxonomy outside fetch")
    return _items(source, path.stat().st_mtime_ns)


def _tokens(text: str) -> list[str]:
    """Lower-case words, with `SubagentUpdate` and `gen_ai.tool.call` taken apart. A plural counts as its singular."""
    words = re.findall(r"[a-z0-9]+", re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", text).lower())
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in words]


def search(words: str, *, sources: Sequence[Source] = SOURCES, only: str | None = None, limit: int = 10) -> list[Item]:
    """Items for these words, best first: more of them in its name, then in its text, then the shorter name. ValueError for a source that is not one of ours."""
    chosen = [s for s in sources if only in (None, s.name)]
    if not chosen:
        raise ValueError(f"There is no source {only!r}. Use one of: {', '.join(s.name for s in sources)}, {WIKIDATA}.")
    # One set of spellings per word asked for: "sub-agent" is met by "sub agent" and by "subagent".
    wanted = [({*t}, {"".join(t)}) for w in words.split() if (t := _tokens(w))]
    if not wanted:
        raise ValueError("Give at least one word to search for.")
    ranked: list[tuple[int, int, Item]] = []
    for item in (i for s in chosen for i in items(s)):
        name, text = set(_tokens(item.label)), set(_tokens(item.text))
        in_name = [any(way <= name for way in ways) for ways in wanted]
        in_text = [any(way <= text for way in ways) for ways in wanted]
        # Every word must be somewhere, or a two-word search returns everything that says "agent".
        if all(n or t for n, t in zip(in_name, in_text, strict=True)):
            ranked.append((-(4 * sum(in_name) + sum(in_text)), len(name), item))
    ranked.sort(key=lambda r: (r[0], r[1], r[2].id))
    return [i for _, _, i in ranked[:limit]]


def _ask(query: str, http: Http) -> list[dict[str, str]]:
    url = f"{SPARQL}?{urllib.parse.urlencode({'query': query, 'format': 'json'})}"
    try:
        found = http.get_json(url, cache_s=WEEK_S)
    except (RuntimeError, OSError) as e:
        raise ValueError(f"Wikidata did not answer ({e}). Try again in a minute, or go on without it.") from e
    return [{k: str(v["value"]) for k, v in row.items()} for row in found["results"]["bindings"]]


def wikidata_search(words: str, *, limit: int = 10, http: Http | None = None) -> list[Item]:
    # The words go into the query inside a JSON string, whose escapes SPARQL's strings share, so they cannot end it.
    query = f"""SELECT ?item ?itemLabel ?itemDescription WHERE {{
  SERVICE wikibase:mwapi {{
    bd:serviceParam wikibase:endpoint "www.wikidata.org"; wikibase:api "EntitySearch";
      mwapi:search {json.dumps(_words(words))}; mwapi:language "en"; mwapi:limit {int(limit)} .
    ?item wikibase:apiOutputItem mwapi:item . ?rank wikibase:apiOrdinal true .
  }}
  SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }}
}} ORDER BY ?rank LIMIT {int(limit)}"""
    found = [_wikidata_item(row) for row in _ask(query, http or _http())]
    # With no English label the service answers the number as the label, which tells a reader nothing.
    return [i for i in found if i.id != f"{WIKIDATA}:{i.label}"]


def _wikidata_item(row: dict[str, str], parents: Iterable[str] = ()) -> Item:
    text = row.get("itemDescription", "")
    kinds = ", ".join(sorted(p for p in parents if p))
    return Item(
        id=f"{WIKIDATA}:{row['item'].rsplit('/', 1)[-1]}",
        label=row.get("itemLabel", ""),
        text=f"{text} (a kind of: {kinds})" if kinds else text,
    )


def _wikidata_read(key: str, http: Http) -> Item | None:
    if not re.fullmatch(r"Q[1-9]\d*", key):
        return None
    rows = _ask(
        f"""SELECT ?item ?itemLabel ?itemDescription ?parentLabel WHERE {{
  VALUES ?item {{ wd:{key} }} ?item wikibase:statements ?n . OPTIONAL {{ ?item wdt:P279 ?parent }}
  SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }}
}}""",
        http,
    )
    return _wikidata_item(rows[0], {r.get("parentLabel", "") for r in rows}) if rows else None


def wikidata_labels(item: str, prop: str, *, http: Http | None = None) -> list[str]:
    """What an item says for a property whose values are items, such as P186, what it is made of: their English labels."""
    if not re.fullmatch(r"Q[1-9]\d*", item) or not re.fullmatch(r"P[1-9]\d*", prop):
        raise ValueError(f"{item} {prop} is not a Wikidata item and property.")
    rows = _ask(
        f"""SELECT ?item ?itemLabel WHERE {{
  wd:{item} wdt:{prop} ?item .
  SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }}
}}""",
        http or _http(),
    )
    # With no English label the service answers the number as the label.
    return sorted({r["itemLabel"] for r in rows if r["itemLabel"] != r["item"].rsplit("/", 1)[-1]})


def read(item_id: str, *, sources: Sequence[Source] = SOURCES, http: Http | None = None) -> Item:
    """One item by its id. KeyError when there is none, which is how an id a model made up is caught."""
    name, _, key = item_id.partition(":")
    if name == WIKIDATA:
        found = _wikidata_read(key, http or _http())
    else:
        found = next((i for s in sources if s.name == name for i in items(s) if i.id == item_id), None)
    if found is None:
        raise KeyError(f"There is no {item_id} in the outside sources. Search for it first.")
    return found
