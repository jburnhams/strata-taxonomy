# Game worlds

A game world is a made-up place described in enough detail to be built, visited and asked about: Market Town goes from its streets down to the forks in a drawer. The owner decided on 2026-12-29 that worlds are kept here as data, apart from facts about the real world, that strata-game builds OpenUSD from them, and that what a player changes stays in strata-game.

| Question | Where the answer is |
|---|---|
| Does a drawer usually slide? | A concept's world facts (`world.py`) |
| How many forks are in drawer 4201 of Market Town? | A game world (`game_worlds.py`) |
| Has this player moved one? | strata-game's saved play state |

The words are the headings of the [`world` glossary](https://github.com/jburnhams/taxonomies/blob/main/domains/world/glossary.md) in taxonomies.

## How it is kept

- `individual_things` holds the **draft**, one row a thing. An import replaces the draft and keeps the row of everything still in it.
- `world_revisions` holds each **published** world whole. A revision never changes, so a game that names one always gets the same world. Publishing a draft that has not changed gives the same number again.
- Questions and documents come from the newest revision unless another is asked for; the draft is only seen with `export --draft`.
- An id means one thing in every world, for good: strata-game's saved play refers to it. Once published it stays its world's, even when the thing is taken out.

`game-worlds/market-town.jsonld` is Market World's town as strata-game had it, for the first import and the tests. Once a world is imported the database is where it is edited, and that file is only brought up to date when strata-game has things to hand over, as it did for revision 2. `taxonomy seed-town` adds the concepts the town needs and the pictures do not have.

## The document

One JSON-LD file per world: a head (`id`, `name`, `frame`, `size`, `revision`) and a flat list of `things`. Flat, because a thing has more than one relation to others (a drawer is part of its cabinet; a doorway joins two rooms), and a nested file can show only one. JSON-LD, because it is plain JSON to an app and a graph to a tool: the tests read it with rdflib and ask it questions in SPARQL.

Types and the four links that hold a thing in place are the glossary's terms. The other fields are this app's own, and their addresses point at this page.

**A thing has one holder.** `inside` (a room in a building), `on` (a building on its plot), `partOf` (a drawer of a cabinet, a wall of a building) or `attachedTo`. Following it always ends at the world.

| Field | What it says |
|---|---|
| `id` | `urn:strata:instance:` and the thing's own name |
| `type` | A glossary term, or a list: the first is what the thing is, the others are roles (`["doorway", "entrance"]`) |
| `concept` | The everyday kind of thing, `urn:strata:concept:` and the concept's name with `_` for a space. Its usual size, materials and sounds are that concept's |
| `name`, `address`, `description` | For people |
| `pose` | `of` (the thing whose frame it is measured in; the world's when absent), `x`, `y`, `z` in metres and `yaw` in degrees. Zeros are left out |
| `size` | `width`, `height`, `depth` along the thing's own axes, before it is turned. An area has no height |
| `start`, `end`, `modes`, `oneWay` | A network link: the nodes it joins and who may use it |
| `joins`, `opensOnto` | A doorway: the rooms it is between, and the network node outside an entrance |
| `joint` | How a part moves: `slide` in metres or `hinge` in degrees, its limits, and how far open it starts (0 to 1) |
| `usableVolume`, `shelves` | The space inside a container, and the heights of a fixture's support surfaces |
| `contents` | `known` or `unknown` |
| `surface`, `flow`, `use` | A ground patch's surface and which way water runs; what a plot is for |
| `enterable`, `game` | Whether a visitor can go in, and the game that starts there |
| `colours`, `shape`, `model`, `detail` | How it is drawn: `model` is strata-etch's own reference, carried whole, and `detail` is the lowest level of town detail (1 to 5) that draws it |

**Every pose is of the middle of the base.** strata-game measured buildings from the base and furniture from the centre; one rule means a reader never has to ask which. The frame is right-handed, Y up, +Z to the front, in metres, as OpenUSD can take it.

**Not recorded is not the same as none.** A field left out is not known. A container whose `contents` are `known` and which has nothing in it is empty; one that is `unknown` may have anything in it, and saying an item is inside it is refused.

## What is refused

An import is all or nothing, and names the thing at fault: an id used twice, a type that is not in the glossary, a link to something that is not there, no holder or two, a thing inside itself, a network link that does not run between nodes or says nobody may use it, a joint that cannot move, an item too big for the space it is in, or a field that is not in the table above.

## Questions

- **Where is it?** `fork-7841`: in the drawer, part of Oak Cutlery Cabinet, in Kitchen, in 42 Market Row, on the plot, part of Market Square, part of Market Town. With its place on the world's axes, taking every drawer as shut.
- **What is in it?** Everything inside, however deep, with `known`, `empty` or `unknown`, and `complete` when nothing in there is left unsaid. A container, compartment, room or building whose `contents` are left out counts as not looked in.
- **How do I get there?** The shortest way over the links that a walker or a driver may use, from the nodes outside one's entrances to those outside the other's, with distances and turns.

The answers are about the world as published. strata-game adds what a player has moved.

## What Market Town does not have yet

- **No stopping places**, and no building's entrance is on the road, so nobody can be driven to a door. Driving works from one junction to another.
- **No street names but Main Street**, and no residents or businesses: none are in the game's data, and none were made up.
- **District edges** are not recorded, so a district has no place of its own.
- The Potion Shop's room is 7.0 m wide here, as its building is. strata-game's own copy is still 7.4 m, wider than the building, until strata-game reads the town from here.
- What a rule of the glossary could say but no world needs yet (lanes, turn restrictions, storeys as separate things) has no field.
