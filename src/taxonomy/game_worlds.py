"""Game worlds: made-up places described in enough detail to be built, visited and asked about.

A world is held apart from everything else here. `world.py` says what is usual for a kind of thing (a drawer slides);
this says what one thing in one world is (drawer 4201 holds six forks), so no question about the real world is ever
answered from a game. The words are the `world` glossary's of jburnhams/taxonomies, and `docs/game-worlds.md` gives the
form and the reasons for it.

A world is exchanged as one JSON-LD document. In the database it is a draft, one row a thing, and world revisions, each
the whole document as it was published. A revision is never changed: games read one, and keep what a player has changed
themselves. Questions (`Graph`) are answered from a document and never touch the database."""

import hashlib
import heapq
import json
import math
from collections.abc import Iterable, Mapping
from functools import lru_cache
from typing import Annotated, Any, Literal, cast

from pydantic import BeforeValidator, ConfigDict, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from strata_python.contracts import ApiModel

from taxonomy import concepts
from taxonomy.models import Concept, GameWorld, IndividualThing, PublishedThing, WorldRevision

TERMS = "https://jburnhams.github.io/taxonomies/#/d/world/term/"
PROPERTIES = "https://github.com/jburnhams/strata-taxonomy/blob/main/docs/game-worlds.md#"
THING = "urn:strata:instance:"
CONCEPT = "urn:strata:concept:"
WORLD = "urn:strata:world:"

# The glossary's terms that a thing in a world can be, by id. The first type a thing is given is what it is; any other
# is a role it plays or a closer word for it (a doorway that is an entrance, a fixture that is street furniture).
TYPES = [
    "sky",
    "town",
    "district",
    "plot",
    "ground-patch",
    "road",
    "road-segment",
    "network-link",
    "network-node",
    "junction",
    "stopping-place",
    "footpath",
    "pavement",
    "crossing",
    "bridge",
    "building",
    "premises",
    "storey",
    "room",
    "wall",
    "opening",
    "doorway",
    "entrance",
    "stairway",
    "fixture",
    "street-furniture",
    "item",
    "vehicle",
    "part",
    "container",
    "compartment",
    "support-surface",
    "being",
    "resident",
    "business",
    "occupant",
    "named-place",
    "landmark",
]
NODES = {"network-node", "junction", "stopping-place", "crossing"}
LINKS = {"network-link", "road-segment"}
OPENINGS = {"opening", "doorway"}
HOLLOW = {"container", "compartment", "room", "building"}  # what somebody can look inside
MAX_SLUG = 60  # the column's
# What holds a thing up or in, nearest first: the chain that answers "where is it?".
HOLDERS = {"inside": "containment", "on": "support", "partOf": "part", "attachedTo": "attachment"}
Mode = Literal["walking", "driving"]
Contents = Literal["known", "unknown"]


def _listed(value: object) -> object:
    return [value] if isinstance(value, str) else value


class _Part(ApiModel):
    # A misspelt field is refused, not dropped: nobody would find out that a drawer had lost its limits.
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Frame(_Part):
    """How every measurement in the document is to be read. There is one way today; it is written out so that a reader
    who knows nothing of us, such as an OpenUSD exporter, need not guess."""

    up: Literal["Y"] = "Y"
    front: Literal["+Z"] = "+Z"
    handedness: Literal["right"] = "right"
    unit: Literal["metre"] = "metre"


class Pose(_Part):
    """Where the middle of a thing's base is, in the frame of the thing `of` (the world's own when left out), and which
    way it faces: degrees about the upward axis, 0 facing the front."""

    of: str | None = None
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    yaw: float = 0.0


class Size(_Part):
    """Metres along the thing's own x, y and z, before it is turned. An area has no height."""

    width: float = Field(gt=0)
    height: float | None = Field(None, gt=0)
    depth: float = Field(gt=0)


class Vector(_Part):
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0


class Joint(_Part):
    """How a part moves on its whole: metres along `axis` for a slide, degrees about it for a hinge. `openness` is how
    far open it starts, from 0 (at `lower`) to 1 (at `upper`)."""

    kind: Literal["slide", "hinge"]
    axis: Vector
    lower: float
    upper: float
    openness: float = Field(0.0, ge=0, le=1)


class UsableVolume(_Part):
    """The space things can fill, as a box in the container's own frame. (x, y, z) is the middle of its base."""

    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    width: float = Field(gt=0)
    height: float = Field(gt=0)
    depth: float = Field(gt=0)


class Thing(_Part):
    """One individual thing. Every field but `id` and `type` may be left out, and left out means not recorded."""

    id: str = Field(pattern=r"^urn:strata:instance:[a-z0-9][a-z0-9-]*$", max_length=160)
    type: Annotated[list[str], BeforeValidator(_listed)] = Field(min_length=1)
    name: str = Field("", max_length=200)
    address: str = Field("", max_length=200)
    description: str = Field("", max_length=1000)
    concept: str | None = Field(None, pattern=r"^urn:strata:concept:[a-z0-9_]+$", max_length=160)
    # Links to other things, by id.
    inside: str | None = None
    on: str | None = None
    partOf: str | None = None
    attachedTo: str | None = None
    start: str | None = None  # of a network link
    end: str | None = None
    joins: list[str] = Field(default_factory=list[str])  # the rooms a doorway is between; one room, when it leads out
    opensOnto: str | None = None  # the network node outside an entrance
    # Measurements.
    pose: Pose | None = None
    size: Size | None = None
    joint: Joint | None = None
    usableVolume: UsableVolume | None = None
    shelves: list[float] = Field(default_factory=list[float])  # heights of its support surfaces, from its base
    flow: Vector | None = None  # the way water runs
    # What it is like, and what can be done with it.
    surface: str = ""
    use: str = ""  # what a plot is set aside for
    modes: list[Mode] = Field(default_factory=list[Mode])  # who may use a network link
    oneWay: bool = False  # from `start` to `end` only
    contents: Contents | None = None  # known (and then empty when nothing is inside it) or unknown
    enterable: bool | None = None
    game: str = ""  # the game that starts there
    # How it is drawn: the reference to an Etch model or generator, and plain colours where there is none.
    colours: dict[str, str] = Field(default_factory=dict[str, str])
    shape: str = ""
    model: dict[str, Any] = Field(default_factory=dict[str, Any])
    detail: int | None = Field(None, ge=1, le=5)  # drawn from this level of town detail up

    @property
    def kind(self) -> str:
        return self.type[0]


class World(_Part):
    """The whole document. `things` are in the order they were written, which an export keeps."""

    # Any context is taken and ours is written: the fields are ours whatever a sender calls them in RDF.
    context: Any = Field(None, alias="@context", exclude=True)
    id: str = Field(pattern=r"^urn:strata:world:[a-z0-9][a-z0-9-]*$", max_length=len(WORLD) + MAX_SLUG)
    type: Literal["world"] = "world"
    name: str = Field(min_length=1, max_length=120)
    description: str = Field("", max_length=1000)
    revision: int | None = Field(None, ge=1)
    frame: Frame = Field(default_factory=Frame)
    size: Size
    things: list[Thing]

    @property
    def slug(self) -> str:
        return self.id.removeprefix(WORLD)


def context() -> dict[str, Any]:
    """The document's JSON-LD context. Types and the links between things are the glossary's terms; the rest are this
    app's own properties, so that nothing claims to be a glossary term which is not one."""
    ref = "@id"
    out: dict[str, Any] = {
        "@version": 1.1,
        "@vocab": PROPERTIES,
        "id": ref,
        "type": "@type",
        "name": "http://www.w3.org/2000/01/rdf-schema#label",
        "description": "http://www.w3.org/2000/01/rdf-schema#comment",
        "world": f"{TERMS}world",
    }
    out |= {t: TERMS + t for t in TYPES}
    for field, term in HOLDERS.items():
        out[field] = {"@id": TERMS + term, "@type": ref}
    for field in ("joins", "opensOnto", "concept", "start", "end", "of"):
        out[field] = {"@id": PROPERTIES + field, "@type": ref}
    for field, term in {"pose": "pose", "joint": "joint", "openness": "openness", "revision": "world-revision"}.items():
        out[field] = TERMS + term
    out["usableVolume"] = TERMS + "usable-volume"
    out["frame"] = TERMS + "coordinate-frame"
    out["model"] = {"@id": PROPERTIES + "model", "@type": "@json"}  # Etch's words, not ours: carried whole
    out["colours"] = {"@id": PROPERTIES + "colours", "@type": "@json"}
    out["shelves"] = {"@id": PROPERTIES + "shelves", "@container": "@list"}
    return out


def _plain(thing: Thing) -> dict[str, Any]:
    out = thing.model_dump(exclude_defaults=True)
    if len(thing.type) == 1:
        out["type"] = thing.type[0]
    if thing.pose is not None:
        out["pose"] = thing.pose.model_dump(exclude_defaults=True)
    return out


def write(world: World) -> dict[str, Any]:
    """The document as it is sent out and stored."""
    out: dict[str, Any] = {"@context": context(), "id": world.id, "type": "world", "name": world.name}
    if world.description:
        out["description"] = world.description
    if world.revision is not None:
        out["revision"] = world.revision
    out["frame"] = world.frame.model_dump()
    out["size"] = world.size.model_dump(exclude_none=True)
    out["things"] = [_plain(t) for t in world.things]
    return out


def text(world: World) -> str:
    """The document as a file: one thing a line, so a change to one thing is one changed line."""
    doc = write(world)
    things = doc.pop("things")
    head = json.dumps(doc, ensure_ascii=False, indent=1).removesuffix("\n}")
    lines = ",\n".join("  " + json.dumps(t, ensure_ascii=False) for t in things)
    return f'{head},\n "things": [\n{lines}\n ]\n}}\n'


def read(document: Mapping[str, Any]) -> World:
    """A world from its document. Refuses one that is not in our form, or that contradicts itself (`problems`)."""
    try:
        world = World.model_validate(dict(document))
    except ValidationError as e:
        first = e.errors()[0]
        at = list(first["loc"])
        where = ".".join(str(x) for x in at)
        if len(at) > 1 and at[0] == "things" and isinstance(at[1], int):
            thing: object = document["things"][at[1]]
            named = cast("Mapping[str, object]", thing).get("id") if isinstance(thing, Mapping) else None
            where = " ".join([str(named or f"thing {at[1]}"), ".".join(str(x) for x in at[2:])]).strip()
        more = f" (and {e.error_count() - 1} more)" if e.error_count() > 1 else ""
        raise ValueError(f"This is not a game world document: {where}: {first['msg']}{more}") from None
    found = problems(world)
    if found:
        more = f" (and {len(found) - 5} more)" if len(found) > 5 else ""
        raise ValueError("The world contradicts itself: " + " ".join(found[:5]) + more)
    return world


def problems(world: World) -> list[str]:
    """Everything in a world that cannot be so, each as a sentence."""
    out: list[str] = []
    by_id: dict[str, Thing] = {}
    for t in world.things:
        if t.id in by_id:
            out.append(f"{t.id} is there twice.")
        by_id[t.id] = t
        out += [f"{t.id} has the type {x!r}, which the glossary does not have." for x in t.type if x not in TYPES]

    def is_a(id: str | None, kinds: set[str]) -> bool:
        return id in by_id and bool(kinds & set(by_id[id].type))

    for t in world.things:
        held = [(f, v) for f in HOLDERS if (v := getattr(t, f)) is not None]
        if len(held) != 1:
            out.append(f"{t.id} needs one of {', '.join(HOLDERS)} and has {len(held)}.")
        for field, target in [*held, *(("joins", j) for j in t.joins), ("pose.of", t.pose and t.pose.of)]:
            if target is not None and target != world.id and target not in by_id:
                out.append(f"{t.id} {field} {target}, which is not there.")
        if LINKS & set(t.type):
            if not (is_a(t.start, NODES) and is_a(t.end, NODES)):
                out.append(f"{t.id} does not go from one network node to another.")
            if not t.modes:
                out.append(f"{t.id} does not say who may use it.")
        elif t.start is not None or t.end is not None or t.modes or t.oneWay:
            out.append(f"{t.id} is described as a way to travel, but is not a network link.")
        if t.opensOnto is not None and not is_a(t.opensOnto, NODES):
            out.append(f"{t.id} opens onto {t.opensOnto}, which is not a network node.")
        if any(not is_a(j, {"room"}) for j in t.joins):
            out.append(f"{t.id} joins something that is not a room.")
        if t.joint is not None and t.joint.lower >= t.joint.upper:
            out.append(f"{t.id} has a joint that cannot move.")
    if out:
        return out  # the rest follows links, which have to be sound first

    for t in world.things:
        for field in ("holder", "pose.of"):
            seen = {t.id}
            at: str | None = t.id
            while at is not None and at != world.id:
                node = by_id[at]
                at = _holder(node)[1] if field == "holder" else (node.pose.of if node.pose else None)
                if at in seen:
                    out.append(f"{t.id} is {'inside itself' if field == 'holder' else 'placed by its own pose'}.")
                    break
                if at is not None:
                    seen.add(at)
    if out:
        return out  # following a pose that goes round in a circle would never end

    for t in world.things:
        holder = _holder(t)[1]
        if t.inside is not None and holder in by_id:
            box = by_id[holder]
            if box.contents == "unknown" and "item" in t.type:
                out.append(f"{t.id} is inside {holder}, whose contents are said to be unknown.")
            elif (
                (room := box.usableVolume)
                and t.size
                and (place := _within(by_id, t, box))
                and not _fits(t.size, place, room)
            ):
                out.append(f"{t.id} does not fit in the usable volume of {holder}.")
    return out


def _holder(t: Thing) -> tuple[str, str]:
    return next((f, v) for f in HOLDERS if (v := getattr(t, f)) is not None)


type Place = tuple[float, float, float, float]  # x, y, z and yaw in degrees


def _placed(things: Mapping[str, Thing], t: Thing, frame: str | None = None) -> Place | None:
    """Where a thing is in the frame of the thing `frame`, or on the world's axes: its pose turned and moved by each
    frame it is measured in. None when a step has not been measured, or when the way out does not pass `frame`."""
    if t.pose is None:
        return None
    x, y, z, yaw = t.pose.x, t.pose.y, t.pose.z, t.pose.yaw
    of = t.pose.of
    while of is not None and of != frame and of in things:
        pose = things[of].pose
        if pose is None:
            return None
        x, z = _turned(x, z, pose.yaw)
        x, y, z, yaw, of = x + pose.x, y + pose.y, z + pose.z, yaw + pose.yaw, pose.of
    return (x, y, z, yaw) if frame is None or of == frame else None


def _turned(x: float, z: float, degrees: float) -> tuple[float, float]:
    yaw = math.radians(degrees)
    return x * math.cos(yaw) + z * math.sin(yaw), z * math.cos(yaw) - x * math.sin(yaw)


def _within(things: Mapping[str, Thing], t: Thing, box: Thing) -> Place | None:
    """Where a thing is in a container's frame, whichever frame it was measured in."""
    direct = _placed(things, t, box.id)
    if direct is not None:
        return direct
    a, b = _placed(things, t), _placed(things, box)
    if a is None or b is None:
        return None
    x, z = _turned(a[0] - b[0], a[2] - b[2], -b[3])
    return x, a[1] - b[1], z, a[3] - b[3]


def _fits(size: Size, at: Place, box: UsableVolume, slack: float = 0.001) -> bool:
    x, y, z, turn = at
    yaw = math.radians(turn)
    across = abs(size.width * math.cos(yaw)) + abs(size.depth * math.sin(yaw))
    along = abs(size.width * math.sin(yaw)) + abs(size.depth * math.cos(yaw))
    return (
        abs(x - box.x) + across / 2 <= box.width / 2 + slack
        and abs(z - box.z) + along / 2 <= box.depth / 2 + slack
        and y >= box.y - slack
        and y + (size.height or 0) <= box.y + box.height + slack
    )


# Questions


class ThingRef(ApiModel):
    id: str
    kind: str
    name: str


class HolderStep(ApiModel):
    link: str  # inside, on, partOf or attachedTo
    thing: ThingRef


class Whereabouts(ApiModel):
    """Where a thing is: what holds it, what holds that, and so on out to the world, and its place on the world's own
    axes when every step to it has been measured."""

    thing: ThingRef
    chain: list[HolderStep]
    position: Vector | None
    sentence: str


class ThingContents(ApiModel):
    """What is inside a thing. `unknown` and `empty` are different answers: nobody has said, and there is nothing."""

    thing: ThingRef
    status: Literal["unknown", "empty", "known"]
    items: list[ThingRef]
    complete: bool  # nothing else can be in there: every container inside has had its contents said


class RouteLeg(ApiModel):
    link: ThingRef
    to: ThingRef
    metres: float
    turn: Literal["start", "straight", "left", "right", "back"]
    along: str  # the road's name, or what the way is


class Route(ApiModel):
    """The shortest way from one place to another for one travel mode. With no way there, `legs` is empty and `sentence`
    says how much of it was missing."""

    start: ThingRef
    end: ThingRef
    mode: Mode
    found: bool
    metres: float
    legs: list[RouteLeg]
    sentence: str


class Graph:
    """A world ready to be asked about."""

    def __init__(self, world: World):
        self.world = world
        self.things = {t.id: t for t in world.things}
        self.held: dict[str, list[tuple[str, Thing]]] = {}
        self.ways: dict[str, list[tuple[Thing, str]]] = {}  # from a node: each link that leaves it and where to
        for t in world.things:
            field, holder = _holder(t)
            self.held.setdefault(holder, []).append((field, t))
            if t.start is not None and t.end is not None:
                self.ways.setdefault(t.start, []).append((t, t.end))
                if not t.oneWay:
                    self.ways.setdefault(t.end, []).append((t, t.start))

    def find(self, words: str) -> Thing:
        """A thing by its id, the end of its id, its name or its address, as long as that means one thing."""
        whole = self.things.get(words) or self.things.get(THING + words)
        if whole is not None:
            return whole
        asked = words.casefold().strip()
        hits = [t for t in self.world.things if asked in (t.name.casefold(), t.address.casefold())] if asked else []
        if not hits:
            raise KeyError(f"Nothing in {self.world.name} is called {words!r}.")
        if len(hits) > 1:
            some = ", ".join(t.id.removeprefix(THING) for t in hits[:5])
            raise ValueError(f"{len(hits)} things in {self.world.name} are called {words!r}: {some}. Give an id.")
        return hits[0]

    def ref(self, id: str) -> ThingRef:
        if id == self.world.id:
            return ThingRef(id=id, kind="world", name=self.world.name)
        t = self.things[id]
        return ThingRef(id=id, kind=t.kind, name=t.name)

    def called(self, id: str) -> str:
        """What to call a thing in a sentence: its name, or what it is ("the cutlery drawer")."""
        r = self.ref(id)
        if r.name:
            return r.name
        concept = self.things[id].concept
        return "the " + (concept.removeprefix(CONCEPT).replace("_", " ") if concept else r.kind.replace("-", " "))

    def where(self, words: str) -> Whereabouts:
        t = self.find(words)
        chain: list[HolderStep] = []
        at = t.id
        while at != self.world.id:
            field, at = _holder(self.things[at])
            chain.append(HolderStep(link=field, thing=self.ref(at)))
        said = {"inside": "in", "on": "on", "partOf": "part of", "attachedTo": "fixed to"}
        steps = ", ".join(f"{said[s.link]} {self.called(s.thing.id)}" for s in chain[:-1])
        return Whereabouts(
            thing=self.ref(t.id),
            chain=chain,
            position=self.position(t),
            sentence=f"{self.called(t.id)}: {steps or 'in ' + self.world.name}.",
        )

    def position(self, t: Thing) -> Vector | None:
        """A thing's place on the world's axes. A part that slides is taken as shut, since how open it is belongs to a
        playthrough."""
        at = _placed(self.things, t)
        return None if at is None else Vector(x=round(at[0], 4), y=round(at[1], 4), z=round(at[2], 4))

    def contents(self, words: str) -> ThingContents:
        """The items inside a thing, however deep (a kitchen has what is in its drawers), with what stands on things."""
        t = self.find(words)
        items: list[ThingRef] = []
        unknown = t.contents is None or t.contents == "unknown"
        queue = [t.id]
        while queue:
            for _, x in self.held.get(queue.pop(0), []):
                if "item" in x.type:
                    items.append(self.ref(x.id))
                unknown = unknown or x.contents == "unknown" or (x.contents is None and bool(HOLLOW & set(x.type)))
                queue.append(x.id)
        # Something found is an answer even when more may be hidden; nothing found is "empty" only if somebody looked.
        status = "known" if items else "unknown" if unknown else "empty"
        return ThingContents(thing=self.ref(t.id), status=status, items=items, complete=not unknown)

    def _nodes(self, words: str) -> set[str]:
        """The network nodes to go from or to: the thing itself, or the ones outside its entrances."""
        t = self.find(words)
        at = t
        while True:
            if NODES & set(at.type):
                return {at.id}
            doors = [x for _, x in self.held.get(at.id, []) if x.opensOnto is not None]
            doors += [x for _, w in self.held.get(at.id, []) for _, x in self.held.get(w.id, []) if x.opensOnto]
            if doors:
                return {str(d.opensOnto) for d in doors}
            holder = _holder(at)[1]
            if holder == self.world.id:
                raise ValueError(f"No entrance of {self.called(t.id)} opens onto the travel network.")
            at = self.things[holder]

    def route(self, start: str, end: str, mode: Mode = "walking") -> Route:
        starts, ends = self._nodes(start), self._nodes(end)
        best = dict.fromkeys(starts, 0.0)
        came: dict[str, tuple[Thing, str]] = {}
        queue = [(0.0, id) for id in sorted(starts)]  # sorted, which is a heap: all are nought away
        arrived: str | None = None
        while queue:
            far, at = heapq.heappop(queue)
            if at in ends:
                arrived = at
                break
            if far > best[at]:
                continue
            for link, to in self.ways.get(at, []):
                if mode not in link.modes:
                    continue  # before it is measured: a footpath nobody has measured is nothing to a car
                total = far + self._metres(at, to)
                if total < best.get(to, math.inf):
                    best[to], came[to] = total, (link, at)
                    heapq.heappush(queue, (total, to))
        first, last = self.ref(self.find(start).id), self.ref(self.find(end).id)
        names = self.called(first.id), self.called(last.id)
        if arrived is None:
            why = f"There is no way from {names[0]} to {names[1]} by {mode}."
            return Route(start=first, end=last, mode=mode, found=False, metres=0, legs=[], sentence=why)
        nodes, links = [arrived], list[Thing]()
        while nodes[-1] in came:
            link, before = came[nodes[-1]]
            links.append(link)
            nodes.append(before)
        nodes.reverse()
        links.reverse()
        legs = [
            RouteLeg(
                link=self.ref(link.id),
                to=self.ref(nodes[i + 1]),
                metres=round(self._metres(nodes[i], nodes[i + 1]), 1),
                turn="start" if i == 0 else self._turn(nodes[i - 1], nodes[i], nodes[i + 1]),
                along=self._along(link),
            )
            for i, link in enumerate(links)
        ]
        metres = round(best[arrived], 1)
        said = f"{names[0]} to {names[1]} by {mode}: {metres} m. {self._said(legs)}"
        return Route(start=first, end=last, mode=mode, found=True, metres=metres, legs=legs, sentence=said.strip())

    def _at(self, id: str) -> tuple[float, float]:
        p = self.position(self.things[id])
        if p is None:
            raise ValueError(f"{id} has no pose, so how far away it is cannot be said.")
        return p.x, p.z

    def _metres(self, a: str, b: str) -> float:
        return math.dist(self._at(a), self._at(b))

    def _turn(self, a: str, b: str, c: str) -> Literal["straight", "left", "right", "back"]:
        (ax, az), (bx, bz), (cx, cz) = self._at(a), self._at(b), self._at(c)
        # Seen from above with x to the right, +Z (the front) points down the page, so a positive turn is clockwise.
        turned = math.degrees(math.atan2(cz - bz, cx - bx) - math.atan2(bz - az, bx - ax))
        turned = (turned + 180) % 360 - 180
        if abs(turned) < 30:
            return "straight"
        if abs(turned) > 160:
            return "back"
        return "right" if turned > 0 else "left"

    def _along(self, link: Thing) -> str:
        whole = self.things.get(link.partOf or "")
        if link.name or whole is None:
            return link.name or "footpath"
        return whole.name or whole.kind

    def _said(self, legs: list[RouteLeg]) -> str:
        """The legs as directions, with those that carry straight on along the same way run together."""
        runs: list[tuple[str, str, float]] = []
        for leg in legs:
            if runs and leg.turn == "straight" and runs[-1][1] == leg.along:
                runs[-1] = (*runs[-1][:2], runs[-1][2] + leg.metres)
            else:
                runs.append((leg.turn, leg.along, leg.metres))
        start = {"start": "Go", "straight": "Carry straight on", "back": "Turn back"}
        named = {w.name for w in self.world.things if w.name}
        return " ".join(
            f"{start.get(turn, f'Turn {turn}')} along {along if along in named else f'the {along}'} for {round(m)} m."
            for turn, along, m in runs
        )


# The database


class GameWorldSummary(ApiModel):
    slug: str
    id: str
    name: str
    description: str
    things: int  # in the draft
    revision: int | None  # the newest published
    revisions: list[int]
    unpublished: bool  # the draft differs from the newest revision


class Kept(ApiModel):
    """What an import did. `no_concept` are the kinds of thing the world has that are not concepts here yet."""

    slug: str
    added: int
    changed: int
    removed: int
    same: int
    no_concept: list[str]


def _row(db: Session, slug: str) -> GameWorld:
    row = db.scalar(select(GameWorld).where(GameWorld.slug == slug))
    if row is None:
        raise KeyError(f"There is no game world called {slug!r}.")
    return row


def _digest(world: World) -> str:
    whole = write(world.model_copy(update={"revision": None}))
    del whole["@context"]  # ours, and the same for every world: a better context is not a change to a world
    return hashlib.sha256(json.dumps(whole, sort_keys=True).encode()).hexdigest()


def keep(db: Session, document: Mapping[str, Any]) -> Kept:
    """Make a document the draft of its world, keeping the row of each thing that is still in it."""
    world = read(document)
    row = db.scalar(select(GameWorld).where(GameWorld.slug == world.slug))
    if row is None:
        row = GameWorld(slug=world.slug, name=world.name)
        db.add(row)
        db.flush()
    row.name, row.description = world.name, world.description
    row.head = {"frame": world.frame.model_dump(), "size": world.size.model_dump(exclude_none=True)}
    ids = [t.id for t in world.things]
    taken = (
        db.execute(
            select(IndividualThing.iri, GameWorld.name)
            .join(GameWorld, IndividualThing.world_id == GameWorld.id)
            .where(IndividualThing.world_id != row.id, IndividualThing.iri.in_(ids))
        ).first()
        or db.execute(
            select(PublishedThing.iri, GameWorld.name)
            .join(GameWorld, PublishedThing.world_id == GameWorld.id)
            .where(PublishedThing.world_id != row.id, PublishedThing.iri.in_(ids))
        ).first()
    )
    if taken:
        raise ValueError(f"{taken[0]} is already a thing in {taken[1]}: an id means one thing in every world.")
    known = _concepts(db, {t.concept for t in world.things if t.concept})
    old = {t.iri: t for t in row.things}
    added = changed = 0
    for i, t in enumerate(world.things):
        facts = _plain(t)
        concept = known.get(t.concept or "")
        now = old.pop(t.id, None)
        if now is None:
            row.things.append(
                IndividualThing(iri=t.id, kind=t.kind, name=t.name, position=i, facts=facts, concept_id=concept)
            )
            added += 1
            continue
        changed += now.facts != facts
        now.kind, now.name, now.position, now.facts, now.concept_id = t.kind, t.name, i, facts, concept
    for gone in old.values():
        row.things.remove(gone)
    db.flush()
    missing = sorted({t.concept for t in world.things if t.concept and t.concept not in known})
    return Kept(
        slug=world.slug,
        added=added,
        changed=changed,
        removed=len(old),
        same=len(world.things) - added - changed,
        no_concept=[m.removeprefix(CONCEPT) for m in missing],
    )


def _concepts(db: Session, wanted: Iterable[str]) -> dict[str, int]:
    """The id of each concept a world names, following a merge. A concept's name is its slug with the spaces put back;
    one that no concept has as its own name may be another name of one ("plant pot"). The concept's own name comes
    first here, unlike in `concepts.named`, which apps look names up with: a document gives the name itself, not a word
    somebody typed."""
    names = {w.removeprefix(CONCEPT).replace("_", " "): w for w in wanted}
    rows = db.execute(
        select(Concept.name, func.coalesce(Concept.merged_into, Concept.id)).where(Concept.name.in_(names))
    )
    ids = {names[name]: id for name, id in rows}
    for name, wanted_iri in names.items():
        if wanted_iri not in ids and (found := concepts.named(db, name)):
            ids[wanted_iri] = found[0].id
    return ids


def unnamed(db: Session, slug: str) -> dict[str, str]:
    """The names a draft gives its kinds of thing that no concept here has, each with where it was met: what
    `taxonomy fill` needs to tell a shop's counter from a counter in a game."""
    row = _row(db, slug)
    met: dict[str, list[str]] = {}
    for t in row.things:
        if t.concept_id is None and (iri := t.facts.get("concept")):
            kind = t.facts["type"] if isinstance(t.facts["type"], str) else t.facts["type"][0]
            said = f"{t.name or 'one with no name'} ({kind})" + (
                f": {t.facts['description']}" if t.facts.get("description") else ""
            )
            met.setdefault(str(iri).removeprefix(CONCEPT).replace("_", " "), []).append(said)
    return {
        name: f"in {row.name}, a small town in a game, as {'; '.join(list(dict.fromkeys(said))[:4])}"
        for name, said in sorted(met.items())
    }


def relink(db: Session, slug: str) -> list[str]:
    """Join a draft's things to the concepts there are now. Returns the names that still have none."""
    return keep(db, json.loads(text(draft(db, slug)))).no_concept


def draft(db: Session, slug: str) -> World:
    row = _row(db, slug)
    return World.model_validate(
        {
            "id": WORLD + row.slug,
            "name": row.name,
            "description": row.description,
            **row.head,
            "things": [t.facts for t in row.things],
        }
    )


def publish(db: Session, slug: str) -> int:
    """Fix the draft as the next world revision and give its number; the newest one's again when nothing has changed."""
    row = _row(db, slug)
    db.refresh(row, with_for_update=True)  # two at once would both take the same number
    world = draft(db, slug)
    digest = _digest(world)
    newest = _newest(db, row)
    if newest is not None and newest.sha256 == digest:
        return newest.number
    number = newest.number + 1 if newest is not None else 1
    document = write(world.model_copy(update={"revision": number}))
    db.add(WorldRevision(world_id=row.id, number=number, sha256=digest, document=document))
    known = set(db.scalars(select(PublishedThing.iri).where(PublishedThing.world_id == row.id)))
    db.add_all(PublishedThing(iri=t.id, world_id=row.id) for t in world.things if t.id not in known)
    db.flush()
    return number


def _newest(db: Session, row: GameWorld) -> WorldRevision | None:
    return db.scalar(
        select(WorldRevision).where(WorldRevision.world_id == row.id).order_by(WorldRevision.number.desc()).limit(1)
    )


def published(db: Session, slug: str, revision: int | None = None) -> WorldRevision:
    """A revision by its number, or the newest."""
    row = _row(db, slug)
    if revision is None:
        found = _newest(db, row)
        if found is None:
            raise KeyError(f"{row.name} has not been published yet: taxonomy game-world publish {slug}")
        return found
    found = db.scalar(select(WorldRevision).where(WorldRevision.world_id == row.id, WorldRevision.number == revision))
    if found is None:
        raise KeyError(f"{row.name} has no revision {revision}.")
    return found


@lru_cache(maxsize=8)
def _graph(slug: str, revision: int, sha256: str, document: str) -> Graph:
    return Graph(World.model_validate_json(document))


def graph(db: Session, slug: str, revision: int | None = None) -> Graph:
    """A published world, ready for questions: a game must get the answer that is true of the revision it is showing."""
    found = published(db, slug, revision)
    return _graph(slug, found.number, found.sha256, json.dumps(found.document))


def summaries(db: Session) -> list[GameWorldSummary]:
    return [summary(db, slug) for slug in db.scalars(select(GameWorld.slug).order_by(GameWorld.slug))]


def summary(db: Session, slug: str) -> GameWorldSummary:
    row = _row(db, slug)
    numbers = list(
        db.scalars(select(WorldRevision.number).where(WorldRevision.world_id == row.id).order_by(WorldRevision.number))
    )
    newest = _newest(db, row)
    return GameWorldSummary(
        slug=slug,
        id=WORLD + slug,
        name=row.name,
        description=row.description,
        things=len(row.things),
        revision=numbers[-1] if numbers else None,
        revisions=numbers,
        unpublished=newest is None or newest.sha256 != _digest(draft(db, slug)),
    )
