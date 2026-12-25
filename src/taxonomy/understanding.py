"""What a request means: the concept and variant it names, the concepts near it in meaning, and a place it names.

Apps keep the assets; reading the request is here. Near a request is judged two ways and the rankings fused: BM25
over each concept's words, which holds to the exact word ("bus"), rare words and proper names, and works with no model;
and meaning, which finds "puppy" for "young dog". A name is answered from the concepts alone, so it is quick and needs
nothing else running. Meaning is each concept's words embedded by strata-models' `text-embed` role, and the request
compared with them; when that service is down the answer says so and the rest stands.

The vectors follow the concepts by themselves: `refresh` embeds the new and changed ones, after a request that found
some stale, or by `taxonomy embed`."""

import functools
import json
import math
import re
import threading
import weakref
from collections import Counter
from collections.abc import Collection
from pathlib import Path

from pydantic import Field
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from strata_python.assets.names import clean_name, parse_tags, parse_variants
from strata_python.clients import models
from strata_python.contracts import ApiModel
from strata_python.db.vectors import nearest

from taxonomy import concepts, settings
from taxonomy.models import ConceptEmbedding

APP = "taxonomy"  # the app name strata-models books its work under
PLACES = Path(__file__).parent / "places.json"
MAX_REQUEST = 200
STEP = 64  # concepts embedded and kept at a time: one call of the model service
WAIT = 8  # seconds a request waits for its own vector before answering from words alone


class Place(ApiModel):
    """A country, continent or nation. `name` is what it is called first; `common` are the everyday words for it."""

    name: str
    kind: str = "country"
    id: str = ""  # the Wikidata id
    iso2: str = ""
    iso3: str = ""
    type: str = ""
    status: str = ""  # "un member", "un observer", "partly recognised" or "none"
    preferred: list[str] = Field(default_factory=list[str])
    official: list[str] = Field(default_factory=list[str])
    short: list[str] = Field(default_factory=list[str])
    alias: list[str] = Field(default_factory=list[str])
    common: list[str] = Field(default_factory=list[str])


CONTINENTS = ("Africa", "Antarctica", "Asia", "Europe", "North America", "Oceania", "South America")
NATIONS = ("England", "Scotland", "Wales", "Northern Ireland")


@functools.cache
def places() -> tuple[Place, ...]:
    held = json.loads(PLACES.read_text(encoding="utf-8"))["places"]
    out = [Place(name=p["preferred"][0], **p) for p in held if p["preferred"]]
    out += [Place(name=n, kind="continent", preferred=[n]) for n in CONTINENTS]
    out += [Place(name=n, kind="nation", preferred=[n]) for n in NATIONS]
    return tuple(out)


def _fold(text: str) -> str:
    words = "".join(c if c.isalnum() else " " for c in text.casefold()).split()
    return " ".join(words[1:] if words[:1] == ["the"] else words)


@functools.cache
def _place_names() -> dict[str, Place]:
    """Each word for a place, a first name before an everyday one before an official one. Codes and the long tail of
    aliases are left out: "it" and "land of the rising sun" are not how a request names a country."""
    out: dict[str, Place] = {}
    for kinds in (("preferred",), ("common",), ("short", "official")):
        for p in places():
            for kind in kinds:
                for word in getattr(p, kind):
                    out.setdefault(_fold(word), p)
    return out


_ASKS_OF = re.compile(r"^(?:(?:a|an|the) )?(?:(?:map|flag|globe|outline) (?:of )?)?(.*?)(?: (?:map|flag))?$")


# Short words that are a country's only when they are the whole request: "give us a cat".
_ALONE_ONLY = frozenset(["us"])


def place(request: str) -> Place | None:
    """The place a request names: alone, with "map" or "flag", or else the first mentioned in it, the longest name
    there winning ("Northern Ireland" is not "Ireland")."""
    text = clean_name(request)
    names = _place_names()
    whole = _ASKS_OF.match(text)
    if whole and (found := names.get(_fold(whole.group(1)))):
        return found
    words = _fold(text).split()
    for start in range(len(words)):
        for length in range(min(6, len(words) - start), 0, -1):
            chunk = " ".join(words[start : start + length])
            if chunk not in _ALONE_ONLY and (found := names.get(chunk)):
                return found
    return None


class Ask(ApiModel):
    request: str = Field(min_length=1, max_length=MAX_REQUEST)
    among: list[int] | None = None  # keep `nearest` to these concepts: what the app has assets of
    meaning: bool = True  # False reads names only, and asks no model
    limit: int = Field(5, ge=1, le=50)


class Near(ApiModel):
    """A concept near the request, by words and meaning together. `distance` is cosine distance in meaning (0 the same,
    up to 2), None when the model could not be asked; `close` says it is within `close_distance`; `words` that a word of
    the request is among the concept's own."""

    concept_id: int
    name: str
    distance: float | None
    close: bool
    words: bool


class Understood(ApiModel):
    """`how` is "name" when the request is one of the concept's names, "variant" when it is a name with words that say
    which one ("sliced apple"), and "" when no name reads it: `nearest` is then the next best thing."""

    request: str
    concept_id: int | None
    tags: str
    how: str
    nearest: list[Near]
    meaning_available: bool
    place: Place | None


_tables: "weakref.WeakKeyDictionary[Engine, tuple[int, concepts.Book]]" = weakref.WeakKeyDictionary()


def _book(db: Session) -> concepts.Book:
    """The concepts and their name table, read again only when they have changed."""
    engine = db.get_bind().engine
    held = _tables.get(engine)
    if held is None or held[0] != concepts.version(db):
        book = concepts.book(db)
        held = _tables[engine] = book.version, book
    return held[1]


def _variant(book: concepts.Book, text: str) -> tuple[int, str] | None:
    """A name with words before or after it that are variants of that very thing: "sliced apple", "apple sliced". The
    longest name wins."""
    by_id = {c.id: c for c in book.concepts}
    words = text.split()
    for length in range(len(words) - 1, 0, -1):
        for start in (len(words) - length, 0):  # the name last first, as English puts it
            hit = book.called.get(" ".join(words[start : start + length]))
            if hit is None:
                continue
            c = by_id[hit[0]]
            known = {v for values in parse_variants(c.variants).values() for v in values}
            known |= {t for n in c.names for t in n.tags.split()}
            rest = words[:start] + words[start + length :]
            if all(w in known for w in rest):
                return c.id, parse_tags([*hit[1].split(), *rest])
    return None


def understand(db: Session, ask: Ask) -> Understood:
    text = clean_name(ask.request)
    if not text:
        raise ValueError("Say what is wanted.")
    book = _book(db)
    hit, how = book.called.get(text), "name"
    if hit is None:
        hit, how = _variant(book, text), "variant"
    near, available = _nearest(db, book, text, ask) if ask.meaning else ([], True)
    return Understood(
        request=ask.request,
        concept_id=hit[0] if hit else None,
        tags=hit[1] if hit else "",
        how=how if hit else "",
        nearest=near,
        meaning_available=available,
        place=place(text),
    )


# Words that say nothing about which thing is meant.
_SKIP = frozenset(["a", "an", "and", "at", "for", "in", "is", "of", "on", "or", "the", "to", "with"])
K1, B = 1.2, 0.75  # BM25's usual constants: how fast a repeated word stops counting, and how much length counts
RRF = 60  # reciprocal rank fusion's usual constant
POOL = 100  # how deep each ranking is read before they are fused


def _words(text: str) -> list[str]:
    """The words of a text, plurals taken for their singular so "buses" finds "bus"."""
    out: list[str] = []
    for w in re.findall(r"\w+", text.casefold()):
        if w in _SKIP:
            continue
        if len(w) > 3 and w.endswith("es") and w[:-2].endswith(("s", "x", "ch", "sh")):
            w = w[:-2]
        elif len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.append(w)
    return out


def _bm25(request: str, documents: dict[int, list[str]]) -> list[int]:
    """The concepts with a word of the request, best first. A rare word counts for more than a common one, and a short
    description that has it for more than a long one."""
    wanted = set(_words(request))
    if not wanted or not documents:
        return []
    mean = sum(len(d) for d in documents.values()) / len(documents) or 1
    held = {i: Counter(d) for i, d in documents.items()}
    score: dict[int, float] = {}
    for word in wanted:
        with_it = [i for i, counts in held.items() if word in counts]
        rarity = math.log(1 + (len(documents) - len(with_it) + 0.5) / (len(with_it) + 0.5))
        for i in with_it:
            n = held[i][word]
            length = K1 * (1 - B + B * len(documents[i]) / mean)
            score[i] = score.get(i, 0.0) + rarity * n * (K1 + 1) / (n + length)
    return sorted(score, key=lambda i: (-score[i], i))


def _meant(db: Session, text: str, ids: set[int]) -> dict[int, float] | None:
    """Each nearby concept's distance in meaning, or None when it cannot be asked."""
    model = _held_model(db)
    if model is None:
        return None
    try:
        (vector,) = models.embed_text([text], APP, model=model, priority="high", timeout=WAIT).vectors
    except (models.Unavailable, models.JobFailed, TimeoutError):  # down, or busy with other work
        return None
    where = [ConceptEmbedding.model == model, ConceptEmbedding.concept_id.in_(ids)]
    return {r.concept_id: d for r, d in nearest(db, ConceptEmbedding.vector, vector, k=POOL, where=where)}


def _nearest(db: Session, book: concepts.Book, text: str, ask: Ask) -> tuple[list[Near], bool]:
    """The words ranking (BM25) and the meaning ranking, fused by rank: their scores are not comparable."""
    by_id = {c.id: c for c in book.concepts}
    ids = set(by_id)
    if ask.among is not None:
        now = {old: c.id for c in book.concepts for old in c.merged}
        ids &= {now.get(i, i) for i in ask.among}
    by_words = _bm25(text, {i: _words(concept_text(by_id[i])) for i in ids})[:POOL]
    distances = _meant(db, text, ids)
    score: dict[int, float] = {}
    for ranking in (by_words, list(distances or {})):
        for rank, i in enumerate(ranking, start=1):
            score[i] = score.get(i, 0.0) + 1 / (RRF + rank)
    worded = set(by_words)
    limit = settings.SETTINGS.get_float("close_distance")
    out: list[Near] = []
    for i in sorted(score, key=lambda i: (-score[i], (distances or {}).get(i, 2.0), i))[: ask.limit]:
        d = (distances or {}).get(i)
        out.append(
            Near(
                concept_id=i,
                name=by_id[i].name,
                distance=None if d is None else round(d, 4),
                close=d is not None and d <= limit,
                words=i in worded,
            )
        )
    return out, distances is not None


def _held_model(db: Session) -> str | None:
    return db.scalar(select(ConceptEmbedding.model).limit(1))


def concept_text(c: concepts.ConceptOut) -> str:
    """What is embedded for a concept: the words a person would use for it, in a fixed order."""
    also = " ".join(n.text for n in c.names)  # other names and search words
    parts = (c.heading or c.name, c.plural, c.subject_group or c.category, also, c.description)
    return "; ".join(p for p in parts if p)


class Embedded(ApiModel):
    embedded: int
    up_to_date: int
    model: str | None


def stale(db: Session) -> bool:
    held = dict(db.execute(select(ConceptEmbedding.concept_id, ConceptEmbedding.text)).all())
    return any(held.get(c.id) != concept_text(c) for c in _book(db).concepts)


def embed(db: Session, *, everything: bool = False) -> Embedded:
    """Embed the concepts with no vector or changed words (all with `everything`, which adopts a new default model). The
    table never holds two models: if the default has moved, the rest are embedded by the new one in the same call.
    `models.Unavailable` when the service is down."""
    wanted = {c.id: concept_text(c) for c in _book(db).concepts}
    held = {r.concept_id: r for r in db.scalars(select(ConceptEmbedding))}
    for gone in held.keys() - wanted.keys():  # merged into another since
        db.delete(held.pop(gone))
    todo = [i for i, t in wanted.items() if everything or i not in held or held[i].text != t]
    model = None if everything else _held_model(db)
    done = 0
    if todo:
        # The service's default, as the first step answers it; every later step is that model.
        model = _embed(db, held, todo, wanted, None)
        done = len(todo)
        rest = [i for i, r in held.items() if r.model != model]
        if rest:
            _embed(db, held, rest, wanted, model)
            done += len(rest)
    db.commit()
    return Embedded(embedded=done, up_to_date=len(wanted) - done, model=model)


def _embed(
    db: Session,
    held: dict[int, ConceptEmbedding],
    ids: list[int],
    texts: dict[int, str],
    model: str | None,
) -> str:
    """Embed `ids` a step at a time, keeping each as it arrives: the model may be queued behind other work for minutes,
    and a restart or a failure then loses one step, not the lot. Answers the model that made them."""
    for start in range(0, len(ids), STEP):
        part = ids[start : start + STEP]
        db.commit()  # hold no transaction across the wait: the server ends one left idle, and the step is lost
        made = models.embed_text([texts[i] for i in part], APP, model=model, priority="normal")
        model = made.model or ""
        _store(db, held, part, texts, made.vectors, model)
        db.commit()
    return model or ""


def _store(
    db: Session,
    held: dict[int, ConceptEmbedding],
    ids: Collection[int],
    texts: dict[int, str],
    vectors: list[list[float]],
    model: str,
) -> None:
    for i, vector in zip(ids, vectors, strict=True):
        row = held.get(i)
        if row is None:
            row = held[i] = ConceptEmbedding(concept_id=i, model=model, text=texts[i], vector=vector)
            db.add(row)
        else:
            row.model, row.text, row.vector = model, texts[i], vector


_refreshing = threading.Lock()


def refresh(engine: Engine) -> None:
    """Embed what is stale, one caller at a time. A service that is down is tried again by a later request."""
    if not _refreshing.acquire(blocking=False):
        return
    try:
        with Session(engine) as db:
            if stale(db):
                embed(db)
    except (models.Unavailable, models.JobFailed, TimeoutError):
        pass
    finally:
        _refreshing.release()


def refresh_behind(engine: Engine) -> None:
    """`refresh` on a daemon thread: it can wait many minutes for the model, and a stopping server must not."""
    threading.Thread(target=refresh, args=(engine,), name="embed-concepts", daemon=True).start()
