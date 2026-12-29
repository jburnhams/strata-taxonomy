# Design

## Goal

One place that holds every vocabulary (terms, facets, words, pictures), so they can be searched and linked together and grow past what suits hand-edited files, while the [taxonomies](https://github.com/jburnhams/taxonomies) repository goes on holding and publishing a chosen part in the format it has now.

Why the files stay: agents working in the cloud, the validators of other repositories and the public site read them from GitHub, and cannot reach a private app.

## The model

`Domain` → `File` → `Entry` → `Field` (`src/taxonomy/models.py`).

- **One table for all four kinds of entry** (term, facet, picture, word), so one search and one link table cover them. A new list or a new column in one needs no migration.
- **Fields are kept as written.** `names` (other words that find an entry) and `links` are read out of the fields on import, for querying only.
- **A link holds an address** (domain, file, key), not a row, so it survives its target not being there yet. Its kind is the name of the field it came from.
- **An import keeps the row of every entry that is still there**, so anything that later points at an entry survives it.
- **A key is unique in its file, not everywhere**: 29 term identifiers are used in more than one domain, sometimes for different ideas. The entry page lists the same word elsewhere and does not claim it is the same thing.

## Concepts

An app with assets (Etch's pictures, 3D models and sounds) keeps only a concept's id beside each one. The names, variants, meaning, resolved WordNet `kind_of` hypernyms and description are here (`concepts.py`), along with concept-level world facts (`world.py`: typical dimensions, mass, shape/surface hints, typical materials, usual colours, affordances including `holdable`, `wear_slot`, natural `actions`, possible `states`, structural parts with `joint`, and canonical sound actions, keeping `basis` and `source` and leaving unknowns `None`). Canonical colour names, hex values and spelling aliases live in `colouring.py` (`GET /api/v1/colours`), and completeness checks live in `world.gaps()` (`GET /api/v1/world/gaps`, `taxonomy world check --strict`). A concept's variants are asset tags, not concepts of their own. The catalogue's rows come in with each import; the rest (flags, maps, models' things) apps add over `/api/v1/concepts`. `taxonomy world export` and `taxonomy world import` round-trip `data/world/physical.csv` and `parts.csv`, and full `taxonomy import` reads them when present. A material is a concept too, with a `material_family` and density in its world facts (`materials.py`; `taxonomy seed-materials` adds the basic and architectural ones, and `taxonomy seed-buildings` seeds curated building dimensions, materials and structural parts); what a thing can plausibly be made of comes from its `typical_materials` and its parts' (`/api/v1/concepts/{id}/materials`). What a material looks like is an asset, and is Etch's.

## Import and export

`grammar.py` splits a Markdown file into entries and the prose between them, and a list into rows, and refuses a file it could not write back byte for byte. `checkout.py` moves them to and from the database. An import is all or nothing.

Each file has an `exported` mark. An export writes the marked files whose content differs, and compares each file on disk with the hash of what was last imported or exported: if somebody has edited it since, nothing is written until it is imported (or `--force`).

Read: `glossary.md`, `facets.md`, `concepts.csv` and `wordlists/*.csv` of each domain. Not read: scope (but for its purpose), changelog, requests, rounds and samples. They record how a vocabulary was agreed and stay in the repository.

## Outside sources and the second reader

A term is checked against published definitions before it is defined here (taxonomies `design/reuse.md`). `outside.py` holds eleven of them as pinned files in the app's home, not in the database, because they are other people's words and the trial that would give them tables is not judged yet.

That trial needs a second reader for each term who has not seen the first one's answers. `taxonomy check-terms` queues a strata-agent run per term; the run looks things up through this app's MCP tools and answers with matches and a category. The outcome (adopt, narrow, invent) is worked out from the matches by one rule for both readers, and an answer that names an id that does not exist, or used no tools, is not counted.

## Where vocabularies are written

Today in the repository's files. They will be written here, with the files as a published copy, one domain at a time: [moving-the-master.md](moving-the-master.md).

## Left open on purpose

- **What an entry is.** Decided on 2026-12-24: outside sources supply definitions and identifiers first, and links use published relations, tried on 44 agents terms before anything else ([master-plan.md](master-plan.md)). On 2026-12-26 the owner set the four-app split with `strata-taxonomy` owning the concept-level world model (`world.py`), `strata-etch` owning approved 2D/3D/sound assets, `strata-game` owning interactive `ignifx` (Babylon Lite + Havok + Rapier 2D) playgrounds, and `flashtap` reading live from `strata-taxonomy` and `strata-etch` (offline Worker player on hold). Still open: whether a word, its meanings and the things in the world are separate records, and whether a domain is more than a tag. The tables above are meant to be added to, not replaced, by the answer.
- **Game worlds.** Decided on 2026-12-29 that a fictional world's layout and dimensions are kept here, apart from real-world facts ([master-plan.md](master-plan.md#the-four-app-architecture-and-world-model-2026-12-26)). Its tables are still to be designed.
- **The look.** The palette is the template's.
