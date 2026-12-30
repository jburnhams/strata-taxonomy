"""The app's records: SQLAlchemy models, migrated by Alembic (`src/taxonomy/migrations/`, declared in
`src/taxonomy/strata-db.toml`).

A domain has files, a file has entries, an entry has fields. An entry is one term, facet, picture or word, whichever
file it came from, so all four are searched, linked and exported the same way. Nothing here says what an entry *is* in
the world (an object, a word, a sense of a word): that is the ontology question, which is still open, and these tables
are meant to outlive its answer. `names` and `links` are read out of the fields on import so they can be queried.

Each model change comes with a reviewed revision: `uv run strata-db revision -m "..."`, and `uv run strata-db check`
(CI) fails when they disagree. Models stay portable (generic types) so the same code runs on the local SQLite fallback
and on the shared Postgres; see strata-python's README, "Database"."""

import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, MappedAsDataclass, mapped_column, relationship
from strata_python.db import NAMING_CONVENTION
from strata_python.db.vectors import Vector


class Base(MappedAsDataclass, DeclarativeBase):
    # Written out rather than `make_base()`: ty refuses a function's result as a base class. The shared naming convention
    # gives every constraint the same name on every app and engine, so migrations never drift on a name.
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class Domain(Base):
    """One vocabulary, such as `agents` or `learning`: a folder of `domains/` in the taxonomies repository."""

    __tablename__ = "domains"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    name: Mapped[str] = mapped_column(String(60), unique=True)
    purpose: Mapped[str] = mapped_column(Text, default="")  # from scope.md, to say what the domain is for
    files: Mapped[list["File"]] = relationship(
        back_populates="domain", cascade="all, delete-orphan", order_by="File.path", default_factory=list
    )


class File(Base):
    """One file the app can write back: a glossary, the facets, or a list (a CSV file). `sha256` is the content last
    imported or exported, so an export can tell a file somebody has edited since from one it may replace."""

    __tablename__ = "files"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    path: Mapped[str] = mapped_column(String(200), unique=True)  # in the repository: domains/agents/glossary.md
    slug: Mapped[str] = mapped_column(String(60))  # its name in an address: glossary, facets, picture-words
    sha256: Mapped[str] = mapped_column(String(64))
    changed: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True))  # when it was last imported or exported
    columns: Mapped[list[str] | None] = mapped_column(
        JSON, default=None
    )  # a list's columns in order; None for Markdown
    newline: Mapped[str] = mapped_column(
        String(2), default="\n"
    )  # a list's line ending: the picture catalogue uses CRLF
    exported: Mapped[bool] = mapped_column(Boolean, default=True)  # part of what `taxonomy export` writes
    # A word list that is written here (master.py): an import leaves it alone, and `revision` counts its edits, since
    # `sha256` stays that of the published copy so that an export can still tell a hand edit there.
    mastered: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    revision: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    domain_id: Mapped[int] = mapped_column(ForeignKey("domains.id", ondelete="CASCADE"), index=True, init=False)
    domain: Mapped[Domain] = relationship(back_populates="files", default=None)
    entries: Mapped[list["Entry"]] = relationship(
        back_populates="file", cascade="all, delete-orphan", order_by="Entry.position", default_factory=list
    )
    prose: Mapped[list["Prose"]] = relationship(
        cascade="all, delete-orphan", order_by="Prose.position", default_factory=list
    )
    # The rows of `data/meanings/`, loaded only when asked for: there are thousands, and few readers want them all.
    meanings: Mapped[list["Meaning"]] = relationship(
        cascade="all, delete-orphan", order_by="Meaning.position", default_factory=list
    )
    uses: Mapped[list["Use"]] = relationship(
        cascade="all, delete-orphan", order_by="Use.position", default_factory=list
    )


class Entry(Base):
    """One term, facet, picture or word. `key` is its identifier in the file, which never changes; `label` is the word
    to use, which can. Entries and prose share one run of positions, which is the order they are written back in."""

    __tablename__ = "entries"
    __table_args__ = (UniqueConstraint("file_id", "key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    kind: Mapped[str] = mapped_column(String(20), index=True)  # term, facet, picture or word (vocabulary.KINDS)
    key: Mapped[str] = mapped_column(String(120))
    label: Mapped[str] = mapped_column(String(300))
    folded: Mapped[str] = mapped_column(String(300), index=True)  # the label as searches compare it (grammar.fold)
    position: Mapped[int] = mapped_column(Integer)
    status: Mapped[str | None] = mapped_column(String(40), default=None)
    file_id: Mapped[int] = mapped_column(ForeignKey("files.id", ondelete="CASCADE"), index=True, init=False)
    file: Mapped[File] = relationship(back_populates="entries", default=None)
    fields: Mapped[list["Field"]] = relationship(
        cascade="all, delete-orphan", order_by="Field.position", default_factory=list
    )
    names: Mapped[list["Name"]] = relationship(cascade="all, delete-orphan", order_by="Name.id", default_factory=list)
    links: Mapped[list["Link"]] = relationship(cascade="all, delete-orphan", order_by="Link.id", default_factory=list)


class Field(Base):
    """One field of an entry, as the file has it: a Markdown bullet, or a non-empty cell of a list. `lead` is what
    stands between a bullet's name and its value (": " but for a few), kept so the line is written back as it was."""

    __tablename__ = "fields"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    position: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(120))
    value: Mapped[str] = mapped_column(Text)
    lead: Mapped[str] = mapped_column(Text, default=": ")
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"), index=True, init=False)


class Prose(Base):
    """Text of a Markdown file that belongs to no entry: the introduction, headings, decisions between entries."""

    __tablename__ = "prose"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    position: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    file_id: Mapped[int] = mapped_column(ForeignKey("files.id", ondelete="CASCADE"), index=True, init=False)


class Name(Base):
    """Another word that finds an entry: an alias, a hidden label, a plural, or a picture's search keyword."""

    __tablename__ = "names"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    kind: Mapped[str] = mapped_column(String(20))  # alias, hidden, plural or keyword
    text: Mapped[str] = mapped_column(Text)
    folded: Mapped[str] = mapped_column(Text, index=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"), index=True, init=False)


class Link(Base):
    """An entry pointing at another, by address rather than by row, so a link to a domain that is not imported yet (or
    to a term that has gone) is kept and starts working when its target arrives. `kind` is the field it was read from:
    the app gives no meaning to it, since which kinds of link there should be is part of the open question."""

    __tablename__ = "links"
    __table_args__ = (Index("ix_links_target", "domain", "slug", "key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    kind: Mapped[str] = mapped_column(String(60))
    domain: Mapped[str] = mapped_column(String(60))
    slug: Mapped[str] = mapped_column(String(60))
    key: Mapped[str] = mapped_column(String(120))
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"), index=True, init=False)


class Meaning(Base):
    """One meaning from Open English WordNet: words that share it, a definition, and what it is a kind of. These are
    outside records with ids of their own, not entries: nobody here writes them, and they must not turn up in a search
    for the word to use. Columns are the file's (`data/meanings/meanings.csv`), kept as written; lists in a cell are
    separated by "|"."""

    __tablename__ = "meanings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    position: Mapped[int] = mapped_column(Integer)
    key: Mapped[str] = mapped_column(String(40), unique=True)  # oewn-02141851-n
    part_of_speech: Mapped[str] = mapped_column(String(20))
    words: Mapped[str] = mapped_column(Text)
    definition: Mapped[str] = mapped_column(Text)
    topic: Mapped[str] = mapped_column(String(40))
    kind_of: Mapped[str] = mapped_column(Text)
    wikidata: Mapped[str] = mapped_column(String(20))
    file_id: Mapped[int] = mapped_column(ForeignKey("files.id", ondelete="CASCADE"), index=True, init=False)


class Use(Base):
    """That a word, picture or place has a meaning (`data/meanings/links.csv`). `source` says which of the three `key`
    is an id of: a word is its own id, a picture's is its id in the catalogue, a place's its Wikidata item. `meaning` is
    blank, and `relation` is "none", where a reader looked and WordNet has nothing that fits."""

    __tablename__ = "uses"
    __table_args__ = (Index("ix_uses_source", "source", "key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    position: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(20))  # word, picture or place: the file's `list`
    key: Mapped[str] = mapped_column(String(120))
    label: Mapped[str] = mapped_column(String(300))
    relation: Mapped[str] = mapped_column(String(20))
    meaning: Mapped[str] = mapped_column(String(40), index=True)
    use: Mapped[str] = mapped_column(String(20))  # main, also or blank
    settled_by: Mapped[str] = mapped_column(String(40))
    file_id: Mapped[int] = mapped_column(ForeignKey("files.id", ondelete="CASCADE"), index=True, init=False)


class Concept(Base):
    """A thing an app has assets of (a picture, a 3D model), and everything said about it. Apps keep only its `id`, so a
    row is never deleted: one found to be another thing is `merged_into` it, and `merged_tags` says which of its assets
    that was ("sliced"). Filled from the picture catalogue on import (`catalogue` is the row's id there) and added to by
    apps, which the catalogue's files do not hold: `concepts.py`."""

    __tablename__ = "concepts"
    __table_args__ = {"sqlite_autoincrement": True}  # noqa: RUF012 - an id an app holds never comes to mean another

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    heading: Mapped[str] = mapped_column(String(160), default="")
    plural: Mapped[str] = mapped_column(String(120), default="")
    kind: Mapped[str] = mapped_column(String(20), default="illustration")  # illustration, diagram or map
    category: Mapped[str] = mapped_column(String(60), default="")
    subject_group: Mapped[str] = mapped_column(String(40), default="")
    meaning: Mapped[str] = mapped_column(String(40), default="", index=True)  # oewn-02141851-n, when it fits exactly
    description: Mapped[str] = mapped_column(String(400), default="")
    variants: Mapped[str] = mapped_column(String(400), default="")  # "cut: whole sliced"
    catalogue: Mapped[str] = mapped_column(String(40), default="", index=True)
    merged_into: Mapped[int | None] = mapped_column(ForeignKey("concepts.id"), default=None, index=True)
    merged_tags: Mapped[str] = mapped_column(String(400), default="")
    # Its place in the browsing tree and who put it there (wordnet, rule, model, person): `categories.py`.
    node: Mapped[str] = mapped_column(String(40), default="", server_default="")
    node_by: Mapped[str] = mapped_column(String(10), default="", server_default="")
    # What the last import wrote, by field: one an app has since changed is left alone by the next.
    given: Mapped[dict[str, str]] = mapped_column(JSON, default_factory=dict[str, str])
    names: Mapped[list["ConceptName"]] = relationship(
        cascade="all, delete-orphan", order_by="ConceptName.id", default_factory=list
    )
    world_records: Mapped[list["ConceptWorld"]] = relationship(
        cascade="all, delete-orphan", order_by="ConceptWorld.variant", default_factory=list
    )


class ConceptWorld(Base):
    """Concept-level physical and behavioural world facts (typical dimensions, mass, materials, affordances and
    canonical sound actions). `variant=""` is the default record for the concept; a non-empty variant (such as `"pug"`)
    overrides it for that variant. `mass_kg=0.0` marks an immovable/static concept; `None` means unknown."""

    __tablename__ = "concept_world"
    __table_args__ = (UniqueConstraint("concept_id", "variant"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    concept_id: Mapped[int] = mapped_column(ForeignKey("concepts.id", ondelete="CASCADE"), index=True, init=False)
    variant: Mapped[str] = mapped_column(String(60), default="", server_default="")
    measure: Mapped[str | None] = mapped_column(String(4), default=None)  # h, l or d
    size_m: Mapped[float | None] = mapped_column(Float, default=None)
    mass_kg: Mapped[float | None] = mapped_column(Float, default=None)
    shape_hint: Mapped[str | None] = mapped_column(String(20), default=None)  # sphere, box, hull or compound
    restitution: Mapped[float | None] = mapped_column(Float, default=None)
    friction: Mapped[float | None] = mapped_column(Float, default=None)
    material_family: Mapped[str | None] = mapped_column(String(40), default=None, index=True)  # when it is a material
    density_kg_m3: Mapped[float | None] = mapped_column(Float, default=None)
    typical_materials: Mapped[list[str]] = mapped_column(JSON, default_factory=list[str])
    # Null is none recorded: Postgres cannot compare a JSON server default, so the column is nullable instead.
    usual_colours: Mapped[list[str] | None] = mapped_column(JSON, default=None)
    affordances: Mapped[list[str]] = mapped_column(JSON, default_factory=list[str])
    wear_slot: Mapped[str | None] = mapped_column(String(20), default=None)  # head, eyes, neck, body, hands or feet
    actions: Mapped[list[str] | None] = mapped_column(JSON, default=None)  # natural movements; None means unrecorded
    states: Mapped[list[str] | None] = mapped_column(JSON, default=None)  # possible states (open, closed, locked...)
    sound_actions: Mapped[dict[str, str]] = mapped_column(JSON, default_factory=dict[str, str])
    basis: Mapped[str] = mapped_column(String(20), default="typical", server_default="typical")
    source: Mapped[str] = mapped_column(String(200), default="", server_default="")
    # Where each fact `fill.py` wrote came from, by field ("size_m": "abo:chair 1532"); null, or a field left out, is
    # one somebody gave by hand, which `source` speaks for.
    origins: Mapped[dict[str, str] | None] = mapped_column(JSON, default=None)


class ConceptPart(Base):
    """Structural part relationship between two concepts (`whole` has typical `part` in `role`, optional `count` and `joint`)."""

    __tablename__ = "concept_parts"
    __table_args__ = (UniqueConstraint("whole_id", "part_id", "role"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    whole_id: Mapped[int] = mapped_column(ForeignKey("concepts.id", ondelete="CASCADE"), index=True)
    part_id: Mapped[int] = mapped_column(ForeignKey("concepts.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(40), default="", server_default="")
    count: Mapped[int | None] = mapped_column(Integer, default=None)
    joint: Mapped[str | None] = mapped_column(String(20), default=None)  # fixed, slide, hinge, spin or detachable


class ConceptName(Base):
    """Another word for a concept. `source` says who gave it. Those an import gave (`filed`) are replaced by the next
    one; every other is kept. `tags` are the assets it means: "double bed" is bed, tagged double."""

    __tablename__ = "concept_names"
    __table_args__ = (UniqueConstraint("concept_id", "text"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    text: Mapped[str] = mapped_column(String(120), index=True)
    source: Mapped[str] = mapped_column(String(20))
    tags: Mapped[str] = mapped_column(String(400), default="")
    filed: Mapped[bool] = mapped_column(Boolean, default=False)
    concept_id: Mapped[int] = mapped_column(ForeignKey("concepts.id", ondelete="CASCADE"), index=True, init=False)


class Revision(Base):
    """One row, counted up with every change to the concepts, so an app can ask whether the copy it holds is current."""

    __tablename__ = "revisions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    number: Mapped[int] = mapped_column(Integer)


class ConceptEmbedding(Base):
    """The vector of a concept's words, for finding it by meaning (`understanding.py`). `text` is what was embedded, so a
    concept whose words changed is found stale without calling the model; `model` made the vector, because vectors of
    two models are not comparable and a request must be embedded by the model of the rows it is compared with."""

    __tablename__ = "concept_embeddings"

    concept_id: Mapped[int] = mapped_column(ForeignKey("concepts.id", ondelete="CASCADE"), primary_key=True)
    model: Mapped[str] = mapped_column(String(120), index=True)
    text: Mapped[str] = mapped_column(Text)
    vector: Mapped[list[float]] = mapped_column(Vector())


class GameWorld(Base):
    """A made-up place (`game_worlds.py`). Its things are the draft being worked on; what games read are its revisions.
    Kept apart from `ConceptWorld`, which says what is usual for a kind of thing in the real world."""

    __tablename__ = "game_worlds"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    slug: Mapped[str] = mapped_column(String(60), unique=True)  # market-town
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    head: Mapped[dict[str, Any]] = mapped_column(JSON, default_factory=dict[str, Any])  # its coordinate frame and size
    things: Mapped[list["IndividualThing"]] = relationship(
        cascade="all, delete-orphan", order_by="IndividualThing.position", default_factory=list
    )


class IndividualThing(Base):
    """One thing in a world's draft, from a town to a fork. `facts` is all that is said of it, as the document has it;
    the columns are read out of it on import so they can be queried."""

    __tablename__ = "individual_things"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    iri: Mapped[str] = mapped_column(String(160), unique=True)  # one thing in every world, so unique in all of them
    kind: Mapped[str] = mapped_column(String(40), index=True)  # a term of the `world` glossary
    name: Mapped[str] = mapped_column(String(200))
    position: Mapped[int] = mapped_column(Integer)
    facts: Mapped[dict[str, Any]] = mapped_column(JSON)
    concept_id: Mapped[int | None] = mapped_column(ForeignKey("concepts.id"), default=None, index=True)
    world_id: Mapped[int] = mapped_column(ForeignKey("game_worlds.id", ondelete="CASCADE"), index=True, init=False)


class WorldRevision(Base):
    """A world as it was published: the whole document, never changed, so a game that names a revision always gets the
    same world. `sha256` is of what it says, to tell whether the draft has moved on."""

    __tablename__ = "world_revisions"
    __table_args__ = (UniqueConstraint("world_id", "number"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    world_id: Mapped[int] = mapped_column(ForeignKey("game_worlds.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    document: Mapped[dict[str, Any]] = mapped_column(JSON)
    published: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), default_factory=lambda: datetime.datetime.now(datetime.UTC)
    )


class PublishedThing(Base):
    """An id some revision has used, and whose world it is. It stays when the thing leaves the draft: a saved game may
    still name it, so no other world may have it."""

    __tablename__ = "published_things"

    iri: Mapped[str] = mapped_column(String(160), primary_key=True)
    world_id: Mapped[int] = mapped_column(ForeignKey("game_worlds.id"), index=True)


class WordSource(Base):
    """Where a word on a list comes from and what it teaches: `data` holds its `sources`, `skills` and, for some,
    `phonics`. Kept beside the list, not in it, so the published CSV stays as it was. By list name and word id."""

    __tablename__ = "word_sources"
    __table_args__ = (UniqueConstraint("list_name", "key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    list_name: Mapped[str] = mapped_column(String(60))
    key: Mapped[str] = mapped_column(String(120))
    data: Mapped[dict[str, Any]] = mapped_column(JSON)


class WordChange(Base):
    """One word as an edit left it, and as it was. The words of one edit share a `batch`, which is what is undone.
    `before` is None for a word the edit added."""

    __tablename__ = "word_changes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, init=False)
    batch: Mapped[int] = mapped_column(Integer, index=True)
    list_name: Mapped[str] = mapped_column(String(60), index=True)
    key: Mapped[str] = mapped_column(String(120))
    who: Mapped[str] = mapped_column(String(120))
    why: Mapped[str] = mapped_column(Text)
    at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True))
    before: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    after: Mapped[dict[str, Any]] = mapped_column(JSON)
