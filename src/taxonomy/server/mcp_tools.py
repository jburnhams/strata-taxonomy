"""The vocabularies as MCP tools (strata-python's `mcp.McpServer`, Streamable HTTP), so an agent can look a word up, and
see what others mean by it, while it works. They only read, as the API does.

- `search_terms`, `read_term`: our own entries;
- `search_outside`, `read_outside`: the pinned standards, schemas and ontologies, and Wikidata (outside.py).

They are served twice. `/mcp` answers everything. `/mcp/blind` leaves out what a first reader decided about a term
(`HIDDEN`), for the second reader of `taxonomy check-terms`: someone who has seen the answer is not a second reader. An
entry from the match tables cannot leak either way, because the app does not import them."""
# ruff: noqa: RUF001, RUF003 - IPA letters, such as ɑ and ɡ, are the point here

from collections.abc import Callable
from contextlib import AbstractContextManager

from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session
from strata_python.mcp import McpServer

from taxonomy import __version__, colouring, concepts, materials, outside, vocabulary, words, world

# What the reuse work wrote on an entry (taxonomies design/reuse.md): its category, its relations and the notes on both.
HIDDEN = frozenset({"Category", "Relations", "History"})
READS = {"readOnlyHint": True}


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SearchTerms(_Args):
    words: str = Field(min_length=1, max_length=200, description="The word or phrase, or words from a definition.")
    domain: str | None = Field(None, description="Only this domain, for example 'agents'. Omit to search all of them.")
    limit: int = Field(10, ge=1, le=50)


class ReadTerm(_Args):
    domain: str = Field(description="The part of the address before the first slash, for example 'agents'.")
    key: str = Field(description="The last part of the address, for example 'tool-surface'.")
    file: str = Field("glossary", description="The middle part of the address: 'glossary' for terms.")


class FindWords(_Args):
    sound: str = Field("", max_length=40, description="Sounds in IPA, such as 'ʃ' or 'eɪ' (sh, ch, zh, ng also read).")
    where: str = Field("any", description="Where the sound is: any, start, middle or end.")
    rhymes_with: str = Field("", max_length=200, description="A word the answers rhyme with.")
    starts_like: str = Field("", max_length=200, description="a word to start with the same sound as")
    ends_like: str = Field("", max_length=200, description="a word to end with the same sound as")
    spelling: str = Field("", max_length=20, description="Letters that spell one of its sounds, such as 'ai' or 'igh'.")
    syllables: int | None = Field(None, ge=1)
    list: str | None = Field(None, description="Only this list: picture-words, spelling-words, key-concepts, ...")
    level: int | None = Field(None, description="Highest level, with list picture-words (0-3) or key-concepts (1-3).")
    phase: str | None = Field(None, description="Letters and Sounds phase of the ranked words: 2 to 5, or tricky.")
    max_age: float | None = Field(None, description="Highest age in years at which the word is usually learnt.")
    pictured: bool | None = Field(None, description="Only words that have a picture (or only those without).")
    american: bool = Field(False, description="Also American words, which are otherwise left out.")
    limit: int = Field(30, ge=1, le=200)


class SearchOutside(_Args):
    words: str = Field(min_length=1, max_length=200, description="One or two words. Every word must match, so use few.")
    source: str | None = Field(
        None,
        description="Only this source: " + ", ".join(f"{s.name} ({s.title})" for s in outside.SOURCES) + ", or wd "
        "(Wikidata). Omit to search all but Wikidata, which must be asked for by name.",
    )
    limit: int = Field(10, ge=1, le=30)


class ReadOutside(_Args):
    id: str = Field(description="An id from search_outside, such as 'mcp:Tool' or 'wd:Q467707'.")


class ReadWorld(_Args):
    name: str | None = Field(None, min_length=1, max_length=120, description="Concept name, e.g. 'table' or 'cow'.")
    concept_id: int | None = Field(None, ge=1, description="Concept id, when known.")


class ListMaterials(_Args):
    family: str = Field("", max_length=40, description="Optional material family filter, e.g. 'wood' or 'metal'.")


class ReadColouring(_Args):
    concept_ids: list[int] = Field(min_length=1, description="Concept ids to check colouring rules for.")


class ListColours(_Args):
    pass


class WorldGaps(_Args):
    word_list: str | None = Field(None, max_length=120, description="Optional word list name, e.g. 'key-concepts'.")
    require: list[str] = Field(
        default_factory=lambda: ["size_m", "mass_kg"],
        description="World fields to require, e.g. size_m, mass_kg, typical_materials, sound_actions.",
    )


def _line(label: str, address: str, text: str | None) -> str:
    return f"- {label} [{address}]" + (f": {text[:300]}{'…' if len(text) > 300 else ''}" if text else "")


def term_text(e: vocabulary.EntryDetail, hidden: frozenset[str]) -> str:
    """An entry as a reader needs it: its fields, then what links to it."""
    lines = [
        f"{e.label} [{e.domain}/{e.file}/{e.key}]",
        *(f"{f.name}: {f.value}" for f in e.fields if f.name not in hidden),
    ]
    if e.linked_from:
        lines.append("Linked from: " + ", ".join(f"{x.label} ({x.kind.lower()})" for x in e.linked_from))
    if e.same_word:
        lines.append("The same word elsewhere: " + ", ".join(f"{o.domain}/{o.file}/{o.key}" for o in e.same_word))
    return "\n".join(lines)


def _add(
    app: FastAPI, session: Callable[[], AbstractContextManager[Session]], path: str, hidden: frozenset[str]
) -> None:
    server = McpServer(name="strata-taxonomy", version=__version__)

    def text_of(fn: Callable[[], str]) -> str:
        try:
            return fn()
        except KeyError as e:
            # Answered as a sentence, like a refused search. (`str` of a KeyError is its repr, quotes and all.)
            raise ValueError(str(e.args[0])) from e

    @server.tool(input=SearchTerms, annotations=READS)
    def search_terms(a: SearchTerms) -> str:
        """Which word to use for something: search the agreed vocabularies by word, alias or definition, best first.
        Use the label an entry gives, not the alias that found it."""
        with session() as s:
            hits = vocabulary.search(s, a.words, domain=a.domain, limit=a.limit).items
        found = [
            _line(h.label, f"{h.domain}/{h.file}/{h.key}", h.description)
            + (f" (found by its {h.found_by.kind.lower()} “{h.found_by.text}”)" if h.found_by else "")
            for h in hits
        ]
        return "\n".join(found) or "Nothing found. Try one word, or a word its definition would use."

    @server.tool(input=ReadTerm, annotations=READS)
    def read_term(a: ReadTerm) -> str:
        """Everything one of our entries says: definition, scope, aliases, near misses and the entries linked to it."""

        def one() -> str:
            with session() as s:
                return term_text(vocabulary.entry(s, a.domain, a.file, a.key), hidden)

        return text_of(one)

    @server.tool(input=FindWords, annotations=READS)
    def find_words(a: FindWords) -> str:
        """Words for learners by sound, rhyme, spelling, syllables, level or age, commonest first."""

        def some() -> str:
            with session() as s:
                page = words.search(
                    s,
                    sound=a.sound,
                    where=a.where,
                    rhymes_with=a.rhymes_with,
                    starts_like=a.starts_like,
                    ends_like=a.ends_like,
                    spelling=a.spelling,
                    syllables=a.syllables,
                    listed=a.list,
                    level=a.level,
                    phase=a.phase,
                    max_age=a.max_age,
                    pictured=a.pictured,
                    american=a.american,
                    limit=a.limit,
                )
            lines = [f"- {w.word}" + (f" /{w.ipa}/" if w.ipa else "") for w in page.items]
            more = ["More match: narrow the search or raise the limit."] if page.next else []
            return "\n".join(lines + more) or "No word meets all of that."

        return text_of(some)

    @server.tool(input=SearchOutside, annotations=READS)
    def search_outside(a: SearchOutside) -> str:
        """What others call something: search published standards, schemas and ontologies (MCP, ACP, A2A, OpenTelemetry,
        PROV, the AI Ontology and more), or Wikidata. A matching word is not a matching meaning: read the item."""
        if a.source == outside.WIKIDATA:
            found = outside.wikidata_search(a.words, limit=a.limit)
        else:
            found = outside.search(a.words, only=a.source, limit=a.limit)
        return "\n".join(_line(i.label, i.id, i.text) for i in found) or "Nothing found. Try one word, or a synonym."

    @server.tool(input=ReadOutside, annotations=READS)
    def read_outside(a: ReadOutside) -> str:
        """One outside item in full, in its owner's words."""

        def one() -> str:
            i = outside.read(a.id)
            return f"{i.label} [{i.id}]\n{i.text or 'It gives no definition.'}"

        return text_of(one)

    @server.tool(input=ReadWorld, annotations=READS)
    def read_world(a: ReadWorld) -> str:
        """Concept-level physical and behavioural world facts (size, mass, materials, affordances, sound actions, parts)."""

        def one() -> str:
            if (a.name is None) == (a.concept_id is None):
                raise ValueError("Give either name or concept_id.")
            with session() as s:
                if a.concept_id is not None:
                    c = concepts.one(s, a.concept_id)
                else:
                    if a.name is None:
                        raise ValueError("Give either name or concept_id.")
                    found = concepts.named(s, a.name.strip().lower(), strict=False)
                    if found is None:
                        raise KeyError(f"There is no concept called {a.name!r}.")
                    c = concepts.one(s, found[0].id)
                records = world.list_for(s, c.id)
            if not records:
                return f"{c.name} [concept {c.id}]: no world facts recorded."
            lines = [f"{c.name} [concept {c.id}]"]
            for r in records:
                head = f"  [{r.variant}]" if r.variant else "  [default]"
                details = [
                    f"{r.measure}={r.size_m:g} m" if r.measure and r.size_m is not None else "",
                    f"mass={'immovable' if r.mass_kg == 0 else f'{r.mass_kg:g} kg'}" if r.mass_kg is not None else "",
                    f"shape={r.shape_hint}" if r.shape_hint else "",
                    f"restitution={r.restitution:g}" if r.restitution is not None else "",
                    f"friction={r.friction:g}" if r.friction is not None else "",
                    f"material_family={r.material_family}" if r.material_family else "",
                    f"density={r.density_kg_m3:g} kg/m3" if r.density_kg_m3 is not None else "",
                    f"materials={', '.join(r.typical_materials)}" if r.typical_materials else "",
                    f"usual_colours={', '.join(r.usual_colours)}" if r.usual_colours else "",
                    f"affordances={', '.join(r.affordances)}" if r.affordances else "",
                    f"wear_slot={r.wear_slot}" if r.wear_slot else "",
                    f"actions={', '.join(r.actions)}" if r.actions else "",
                    f"states={', '.join(r.states)}" if r.states else "",
                    f"sounds={', '.join(f'{k}:{v}' for k, v in sorted(r.sound_actions.items()))}"
                    if r.sound_actions
                    else "",
                    f"basis={r.basis}" + (f" ({r.source})" if r.source else ""),
                    f"filled in from: {', '.join(f'{k}={v}' for k, v in sorted(r.origins.items()))}"
                    if r.origins
                    else "",
                ]
                lines.append(f"{head} " + "; ".join(d for d in details if d))
                for p in r.parts:
                    qty = f"{p.count}× " if p.count else ""
                    role = f" ({p.role})" if p.role else ""
                    joint = f" [joint={p.joint}]" if p.joint else ""
                    lines.append(f"    part: {qty}{p.name} [concept {p.concept_id}]{role}{joint}")
            return "\n".join(lines)

        return text_of(one)

    @server.tool(input=ListMaterials, annotations=READS)
    def list_materials(a: ListMaterials) -> str:
        """List materials in the world model with family, density, friction, restitution and provenance."""
        with session() as s:
            items = materials.listed(s, a.family)
        if not items:
            return "No materials found."
        return "\n".join(
            f"- {m.name} [concept {m.concept_id}] ({m.family})"
            + (f", density={m.density_kg_m3:g} kg/m3" if m.density_kg_m3 is not None else "")
            + (f", friction={m.friction:g}" if m.friction is not None else "")
            + (f", restitution={m.restitution:g}" if m.restitution is not None else "")
            + f", basis={m.basis}"
            + (f" ({m.source})" if m.source else "")
            for m in items
        )

    @server.tool(input=ReadColouring, annotations=READS)
    def read_colouring(a: ReadColouring) -> str:
        """Check whether each concept may be repainted freely or only to its usual colours."""

        def run() -> str:
            with session() as s:
                items = colouring.colouring(s, a.concept_ids)
            return "\n".join(
                f"- concept {c.concept_id}: "
                + ("any colour" if c.any_colour else f"usual={', '.join(c.usual) if c.usual else 'keep drawn colour'}")
                for c in items
            )

        return text_of(run)

    @server.tool(input=ListColours, annotations=READS)
    def list_colours(_: ListColours) -> str:
        """List the canonical colour vocabulary (names, hex codes, spelling aliases)."""
        return "\n".join(
            f"- {c.name}: {c.hex}"
            + (f" (aliases: {', '.join(c.aliases)})" if c.aliases else "")
            + ("" if c.basic else " [metallic]")
            for c in colouring.list_colours()
        )

    @server.tool(input=WorldGaps, annotations=READS)
    def world_gaps(a: WorldGaps) -> str:
        """Check which concepts or word-list items are missing requested world-model fields."""

        def run() -> str:
            with session() as s:
                report = world.gaps(s, word_list=a.word_list, require=a.require)
            head = (
                f"Checked {report.checked}: {report.complete} complete, "
                f"{len(report.gaps)} gaps (required: {', '.join(report.required)})."
            )
            lines = [head]
            for g in report.gaps[:50]:
                who = f"concept {g.concept_id}" if g.concept_id else "no concept"
                lines.append(f"- {g.name} [{who}]: missing {', '.join(g.missing)}")
            if len(report.gaps) > 50:
                lines.append(f"... and {len(report.gaps) - 50} more.")
            return "\n".join(lines)

        return text_of(run)

    server.mount(app, path=path)


def add_mcp(app: FastAPI, session: Callable[[], AbstractContextManager[Session]]) -> None:
    _add(app, session, "/mcp", frozenset())
    _add(app, session, "/mcp/blind", HIDDEN)
