# Changelog

Newest first, grouped by day. One entry per change, in the same commit or PR as the change.

## 2026-12-30: word lists can be written here

The owner asked for this app to be the master of the word lists, with learning-research a collection of original sources
rather than the working copy.

- **new** `src/taxonomy/master.py`: a list is switched to be written here; edits have rules, a record, an undo and a
  version check; learning-research's sources, skills and phonics are taken in once.
- `src/taxonomy/models.py`, **new** `migrations/*_word_lists_written_here.py`: `files.mastered` and `revision`,
  `word_sources`, `word_changes`. `checkout.py` leaves a switched list alone on import.
- `wordlists.py`: each item of `/api/v1/lists/{name}` also has `sources`, `skills` and `phonics`. `words.py` notices an
  edit. `server/app.py`: `GET /api/lists/{name}/changes` (no writing over HTTP: the app has no login). `cli.py`: `switch`, `import-provenance`, `word`.
- **new** `tests/unit/test_master.py`; `test_client_contract.py` (the client reads the new fields from `raw`),
  `web/openapi.json`, `web/src/api.generated.ts`, `README.md`, `AGENTS.md`, `docs/moving-the-master.md`.
- Correction: moving-the-master said steps 3 to 6 had not started.

## 2026-12-30: one tree to browse concepts by

**Every concept has a place in one tree apps can browse by.** The owner asked for the library to be categorised by a
hierarchy instead of the typed `category` and `subject_group`, which spell one thing several ways and are often blank.

- **new** `src/taxonomy/categories.toml`: the tree (living things, things people make, places and so on), each node
  listing the WordNet meanings under it. The nodes are our own grouping; which node a concept is in comes from WordNet
  where it can. These are not the vocabulary's categories of J45.
- **new** `src/taxonomy/categories.py`: a concept goes to the node nearest above its meaning. A model (strata-models,
  free group) is asked where WordNet has no meaning or only a broad node, and can only answer with a node of the tree.
  A person's placing is never changed.
- `src/taxonomy/server/app.py`: `GET /api/v1/categories`, and new concepts are placed at start and every hour.
- `src/taxonomy/cli.py`: `taxonomy categorise [--all] [--dry-run] [--check]`.
- `src/taxonomy/models.py`, **new** `migrations/20261230_57f3d935a05c_concept_category_nodes.py`: `node`, `node_by`.
- `pyproject.toml`, `uv.lock`: strata-python 1.16.1, whose client reads the tree.
- **new** `tests/unit/test_categories.py`; `README.md`, `web/openapi.json`, `web/src/api.generated.ts` follow.

## 2026-12-30: concepts filled in from outside sources

**A name with no concept can be looked up and filled in, instead of somebody writing its facts by hand.** The owner asked
for it when Market Town named things there were no concepts for. The outside sources were measured first, on our own
words: of 1,843 Wikidata items our meanings link to, 29 give a size or a weight and 151 a material; Amazon Berkeley
Objects has the size and weight of real furniture and household goods, but measures what is sold, so its forks are a case
of 500. So no one source is enough, and a fact says which it is from.

- **new** `src/taxonomy/fill.py`, `src/taxonomy/cli.py`: `taxonomy fill ladle --model A --model B --readings FILE`, and
  `--world market-town` for what a game world names. What a thing is comes from WordNet and Wikidata, chosen between by two
  models that do not see each other's answer. A product's size and weight are used when both would give one like them, else
  what the two agree on, marked an estimate. Materials need two of three to name them. What they disagree on is printed and
  not written; only blanks are filled, and an estimate gives way to a measured figure.
- Tried on 17 words with two real models: all were identified, 15 with a weight and 13 with a size. That trial is why a
  product's figure must be as near each reader's as theirs to each other (the middle suitcase sold is a cabin bag), why
  "stainless steel" and "steel" count as one, and why the readers are told that where a word was met gives only its sense.
- **new** `src/taxonomy/products.csv` (197 kinds of product, middle values) and `tools/build_products.py`, from Amazon
  Berkeley Objects (CC BY 4.0, credited in `NOTICE`).
- `src/taxonomy/models.py`, **new** `migrations/20261230_4c9f157f2055_concept_world_origins.py`, `src/taxonomy/world.py`:
  `origins`, where each filled fact came from. One changed by hand loses its origin. Added to `WorldFactsOut`; read by
  `read_world` too (`server/mcp_tools.py`).
- `src/taxonomy/outside.py`: `wikidata_labels`, an item's values for one property. `src/taxonomy/game_worlds.py`:
  `unnamed` and `relink`.
- **new** `tests/unit/test_fill.py`; `tests/unit/test_{mcp_tools,client_contract}.py`, `web/openapi.json`,
  `web/src/api.generated.ts` and `web/src/mocks/` follow.
- Not done: a thing's parts and uses, which Wikidata gives for 423 and 315 of those items, and which have no place to go
  yet without a concept for each part.

## 2026-12-30: Market Town's shops as they are now

**The next revision of Market Town.** strata-game is about to read the town from here, and its shops gained eight things
after the town was first published.

- `game-worlds/market-town.jsonld`: 290 things. A loaf, two cakes, a bell, a flour sack and a cooling rack in the bakery, a
  jar and a ladle in the Potion Shop, the bread shelf's model and its three shelves, and two loaves in their own colours.
- `src/taxonomy/game_worlds.py`: an import also finds a concept by its other names, as any app asking for it does.
- `tests/unit/test_game_worlds.py`: that. `docs/game-worlds.md` follows.

## 2026-12-30: the Potion Shop's room fits its building

**The room was 7.4 m wide in a building of 7.0 m.** The owner chose to correct it before the town is first published, since a published world revision never changes.

- `game-worlds/market-town.jsonld`: the room and its front and back walls are 7.0 m wide, and the side walls and their windows moved in to match. The counter and shelves are where they were, and still fit.
- `tests/unit/test_game_worlds.py`: every room fits its building, and every fixture in a room fits the room. `docs/game-worlds.md`: what strata-game still has.

## 2026-12-30: Market Town is data

**A game world can be kept, published and asked about here, and Market World's town is the first.** Asked by the owner:
"start on json-ld".

- `src/taxonomy/game_worlds.py`: **new**. A world as a JSON-LD document in the `world` glossary's words, the checks it must
  pass, a draft and unchanging world revisions, and three questions: where a thing is, what is inside it (known, empty or
  unknown) and the way from one place to another on foot or by road, with turns.
- `src/taxonomy/models.py`, `migrations/20261229_5ad1cb9a647b_game_worlds.py`: **new** `game_worlds`, `individual_things`,
  `world_revisions` and `published_things` (whose world an id is, for good).
- `src/taxonomy/server/app.py`: **new** `GET /api/v1/game-worlds` and `/{slug}/document`, `/where`, `/contents`, `/route`;
  `web/openapi.json` and `web/src/api.generated.ts` follow. `src/taxonomy/cli.py`: **new** `taxonomy game-world`.
- `game-worlds/market-town.jsonld`: **new**. 282 things, converted from strata-game's data, for the first import.
- `docs/game-worlds.md`: **new**, the form and the reasons. `README.md`, `AGENTS.md`, `docs/overview.md`,
  `docs/implementation-plan.md`: follow, and `AGENTS.md` says what no output from the word lookup means.
- `src/taxonomy/pronunciation.py`: a dictionary file is read again when its size changes, not only its time (a test failed
  now and then on Windows, where two writes can share a time).
- `pyproject.toml`, `uv.lock`: strata-python 1.11.3, the first release whose taxonomy client asks about game worlds.
- `tests/unit/test_game_worlds.py`: **new**. rdflib (a new development dependency) reads the document as a program that knows
  nothing of this app, and finds the six forks.

## 2026-12-29: game worlds will be kept here

**The plan now says that a fictional world's layout is data here, apart from real-world facts.** Asked by the owner, who wanted the words agreed first. No code changes.

- `docs/master-plan.md`: the decision. `docs/overview.md`: a pointer to it. `AGENTS.md`: use the `world` glossary's words, with the lookup script pinned to a reviewed revision.

## 2026-12-29: browser faults are logged

- Takes strata-react 3.24.6 and starts its client log in the web app's `main.tsx`, so errors and slow or failed requests reach the site's collector.

## 2026-12-29 (cargo in the world model)

**The size, weight and materials of what a removal firm carries.** Asked: Freight Shift's cargo should take its weights and
dimensions from here.

- After review: a spec's size is written only against its own axis (`_apply_basic_spec`), so a record measured by height is not given a length; the comment on `size_m` is corrected; the `seed-cargo` command is tested in `tests/integration/test_cli.py`.
- `src/taxonomy/world.py`: **new** `CARGO_WORLD_FACTS` (19 things, from a grand piano to a cardboard box) and `seed_cargo()`,
  which fills only what a record lacks. `seed_streetscape()` now shares its code, with the same result.
- `src/taxonomy/cli.py`: **new** `taxonomy seed-cargo [--no-create] [--source]`.
- `tests/unit/test_world.py`: a size that was there is kept, a second run changes nothing, and every material is one we list.
- `README.md`, `AGENTS.md`: the command.

## 2026-12-27 (streetscape materials and street furniture world model)

- `src/taxonomy/materials.py`: added 8 streetscape materials (34 → 42): `asphalt`, `gravel`, `flagstone`, `cast iron`, `bronze`, `enamel`, `bark`, `soil`.
- `src/taxonomy/world.py`: added `STREET_FURNITURE_WORLD_FACTS` (31 town streetscape concepts with sizes, masses, materials, colours, affordances, states, and hinged/fixed part links) and non-destructive `seed_streetscape()`.
- `src/taxonomy/cli.py`: added `taxonomy seed-streetscape [--no-create] [--source]`.
- `tests/unit/test_world.py`: added idempotency, measured-record preservation, `materials.plausible`, joint, `--no-create`, and missing-part tests for `seed_streetscape`.

## 2026-12-27 (architectural materials and building world model)

Added architectural materials, part concepts, and 34 building concepts so procedural building and town generators read sizes, material densities, plausible per-part materials, colours, and joints straight from Taxonomy.

- `src/taxonomy/materials.py`: added 11 architectural materials (`slate`, `limestone`, `sandstone`, `concrete`, `cobblestone`, `terracotta`, `plaster`, `thatch`, `zinc`, `cedar`, `timber`).
- `src/taxonomy/world.py`: added `BUILDING_PART_FACTS` (15 architectural parts), `BUILDING_WORLD_FACTS` (34 building types with `size_m`, `typical_materials`, `usual_colours`, `parts` and joint hints), `_apply_basic_spec`, and non-destructive `seed_buildings()`.
- `src/taxonomy/cli.py`: added `taxonomy seed-buildings [--no-create] [--source]`.
- `tests/unit/test_materials.py`, `tests/unit/test_world.py`: updated wood-family material list and added idempotency, measured-record preservation, `materials.plausible`, joint, and CLI tests for `seed_buildings`.

## 2026-12-27 (client contract test and world CSV round-trip fixes)

- `pyproject.toml`, `uv.lock`: bumped `strata-python[db]` to `>=1.7.0,<2`.
- `src/taxonomy/world.py`, `src/taxonomy/checkout.py`, `src/taxonomy/cli.py`: preserved `category="material"` when creating material concepts from `data/world/physical.csv`, enabled `create_missing=True` in full checkout import so a fresh `taxonomy import` restores materials and world-only concepts without manual seeding, and added `--create-missing` on `taxonomy world seed-basics`.
- `tests/unit/test_client_contract.py`: locked `TaxonomyClient` against `create_app()`'s OpenAPI `/api/v1` routes and models via `assert_client_covers_openapi` and added a live HTTP round-trip test covering concepts, world facts, materials, colours, gaps, words, and pronunciation.
- `tests/unit/test_world.py`: added tests for `import_checkout` creating material/world-only concepts with byte-identical export round-trip and `seed_basics(..., create_missing=True)`.

## 2026-12-26 (world states, joints, canonical colours, round-trip import, gaps and World UI)

Completed the taxonomy/world-model foundation so every consumer app shares one source of truth for world facts, canonical colour names, completeness checks and generated API types.

- `src/taxonomy/models.py`, **new** migration `79666499365d_world_states_and_part_joints.py`: added nullable `states` on `concept_world` and `joint` on `concept_parts`.
- `src/taxonomy/colouring.py`: added canonical colour vocabulary (`COLOURS`, `ColourEntry`, `list_colours`, `colour_map`, `canonical_colour`) and `GET /api/v1/colours`.
- `src/taxonomy/world.py`: added `Joint`/`WorldState` strict OpenAPI enums on `WorldFactsOut`/`PartOut`, colour and state/joint validation, `import_world()`, `gaps()` (`GET /api/v1/world/gaps`), `states`/`joint` columns in `data/world/*.csv`, and expanded `BASIC_WORLD_FACTS` (superset of `strata-game` concepts plus articulated/container/stateful items).
- `src/taxonomy/concepts.py`: added resolved WordNet `kind_of` hypernym labels on `ConceptOut` and tracked `states` in `_world_key()`.
- `src/taxonomy/checkout.py`: full checkout import now imports `data/world/physical.csv` and `parts.csv` when present.
- `src/taxonomy/cli.py`: added `taxonomy world import` and `taxonomy world check [--list] [--require] [--strict] [--json]`.
- `src/taxonomy/server/mcp_tools.py`: updated `read_world` to render every `WorldFactsOut` field and `PartOut.joint`; added `list_materials`, `read_colouring`, `list_colours` and `world_gaps`.
- `web/`: added `/world` screen (`WorldScreen.tsx`), regenerated `openapi.json` and `api.generated.ts`, updated nav, mocks, stories, unit/integration tests and visual config.
- `tests/unit/`: expanded `test_world.py`, `test_colouring.py`, and `test_mcp_tools.py` with seed self-consistency, round-trip CSV, gap check, `kind_of`, and MCP field-coverage assertions.

## 2026-12-26 (world model wear slots, actions, holdable and seed-basics)

Asked to finish seeding and extend the concept-level world model so interactive games such as The Silly Theatre can read what can be held, where wearables go, which movements suit each actor, and typical sounds/parts directly from Taxonomy.

- `src/taxonomy/models.py`, **new** migration `world_wear_slot_and_actions`: added nullable `wear_slot` and `actions` columns to `concept_world`.
- `src/taxonomy/world.py`: added `"holdable"` affordance, `WEAR_SLOTS`/`WearSlot`, `wear_slot` and `actions` fields with validation, merge migration, `physical.csv` export columns, `BASIC_WORLD_FACTS`, and non-destructive `seed_basics()`.
- `src/taxonomy/concepts.py`: included `wear_slot` and `actions` in `_world_key()`.
- `src/taxonomy/cli.py`: added `taxonomy world seed-basics`.
- `src/taxonomy/server/mcp_tools.py`: exposed `wear_slot` and `actions` in `read_world`.
- `web/openapi.json`, `web/src/api.generated.ts`: regenerated for the new world fields.
- `tests/unit/test_world.py`, `README.md`, `AGENTS.md`, `docs/overview.md`: updated tests and documentation.

## 2026-12-26 (imported things keep their colour)

The live proposals offered to paint animals and plants any colour.

- `src/taxonomy/colouring.py`: a concept with no category is read by its catalogue row's `flashtap_category`, which an import never copied onto the concept. Corrects the colouring entry: nature from the catalogue did not keep its colour.
- `tests/unit/test_colouring.py`.

## 2026-12-26 (concept-level world model)

**What colours a thing may be.** So apps know what they may repaint without keeping such facts themselves.
- **new** `colouring.py`, `GET /api/v1/colouring?concept=`: nature and food keep their colour, made things may be any, and a recorded `usual_colours` says otherwise. `taxonomy seed-colours` records the obvious ones.
- `models.py`, `world.py`, `concepts.py`, **new** migration `b90ec269142c`: the `usual_colours` world fact.
- `server/app.py`, `cli.py`, `web/openapi.json`, `api.generated.ts`, **new** `tests/unit/test_colouring.py`.

**Materials, with properties, and which are plausible for a thing.** Asked: a materials library whose properties link to taxonomy, so it can say which materials suit an asset.

- **new** `src/taxonomy/materials.py`: the materials list, what a concept and its parts can be made of, and a seed of 23 basic materials with estimated densities.
- `src/taxonomy/world.py`, `models.py`, `concepts.py`, **new** migration `material_family_and_density`: `material_family` and `density_kg_m3` in world facts.
- `src/taxonomy/server/app.py`: `GET /api/v1/materials`, `GET /api/v1/concepts/{id}/materials`; `cli.py`: `taxonomy seed-materials`.
- **new** `tests/unit/test_materials.py`; `docs/overview.md`, `web/openapi.json` and types follow.

**Concept-level world model and four-app architecture (branch `feat/world-model`).**
Asked for so `strata-taxonomy` owns concept-level world facts (dimensions, mass, shape/surface hints, typical materials, affordances, structural parts and canonical sound actions) for `strata-etch`, `strata-game` and live `flashtap`.

- **new** `src/taxonomy/world.py`: controlled vocabularies (`MEASURES`, `SHAPES`, `AFFORDANCES`, `SOUND_EVENTS`, `BASES`), validation, `list_for`, `put`, `delete`, `migrate_on_merge`, `parse_sizes_text`, `seed_sizes` and `export_world`.
- `src/taxonomy/models.py`: added `ConceptWorld` (`concept_world`) and `ConceptPart` (`concept_parts`), plus `Concept.world_records`.
- **new** `src/taxonomy/migrations/20261226_62047352f9b1_concept_world_facts_and_parts.py`: migration for `concept_world` and `concept_parts`.
- `src/taxonomy/concepts.py`: added additive `world` and `world_variants` fields to `ConceptOut`, batched world/part loading in `book()` and `one()`, world-snapshot tracking in `_snapshot()`, and merge migration in `_fold()`.
- `src/taxonomy/server/app.py`: added `GET`/`PUT`/`DELETE /api/v1/concepts/{id}/world`.
- `src/taxonomy/server/mcp_tools.py`: added read-only `read_world` MCP tool.
- `src/taxonomy/cli.py`: added `taxonomy world seed-sizes` and `taxonomy world export`.
- `web/openapi.json`, `web/src/api.generated.ts`: regenerated for the new routes and models.
- `docs/master-plan.md`, `docs/overview.md`, `docs/implementation-plan.md`, `AGENTS.md`, `README.md`: documented the four-app architecture and world-model layer.
- **new** `tests/unit/test_world.py`; updated `tests/integration/test_server_api.py` and `tests/integration/test_cli.py`.

## 2026-12-25 (pin Google AudioSet Ontology)

**Google AudioSet Ontology added as a pinned outside source (branch `feat/audioset-outside`).**
Asked for to govern sound actions and families across `taxonomies`, `strata-etch`, and `strata-game`.

- `src/taxonomy/outside.py`: added `audioset()` parser (strips leading `/` so CURIEs read `audioset:m/07rpkh9`) and pinned `audioset/ontology` commit `d417d32` (`ontology.json`, SHA-256 `9c685f44...`) in `SOURCES`.
- `tests/utils/outside_samples.py`, `tests/unit/test_outside.py`: added sample fixture and parser assertion.
- `docs/overview.md`: updated pinned outside source count from ten to eleven.

## 2026-12-25 (a busy GPU does not fail a request)

- `POST /api/v1/understand` answered 500 when its query vector was still queued: the wait's `TimeoutError` was not
  caught. It now answers from the words (`meaning_available: false`), after 8 seconds rather than 20.

## 2026-12-25 (the meaning index survives a long wait for the model)

- `taxonomy embed` and the background refresh commit before each model call. A queued job can take many minutes, and
  Postgres ends a transaction left idle that long, which failed the first build.

## 2026-12-25 (a restart does not wait for the meaning index)

- `POST /api/v1/understand` brings the vectors up to date on a daemon thread, not a background task: a stop waited for
  a model job queued behind other work, until systemd killed the service.

## 2026-12-25 (errors stay where they happen)

**strata-react 3.11.2 (branch `claude/project-thread-738ib8`)**
Jonathan: apps should not die on one error.

- `web/package.json`, `package-lock.json`: strata-react 3.11.2, which contains a render error to its own section and shows a notice with details.
- `web/src/routes.tsx`: `RouteError` as the root `errorElement`.

## 2026-12-25

**Words link by sound.** Asked by the owner, so Flashtap can pick words by level and sound.

- `words.py`: sound search reads the pronunciations; `starts_like`, `ends_like`; `links`.
- `server/app.py`: `GET /api/v1/words/links`. `server/mcp_tools.py`, `cli.py`: the two new filters.

**Pronunciation choices for the glossary terms still undecided after the live load.**

- `pronunciations/choices.csv`: 32 phrases and words such as "lead agent", "content strand" and "progress reward".

**British pronunciations for every term we hold, with the right variant by sense.** Asked for by the owner.

- **new** `src/taxonomy/pronunciation.py`: pinned Britfone and misaki dictionaries, one IPA notation, phrases word by word.
- **new** `src/taxonomy/pronunciations/`: `heteronyms.csv` (spellings said two ways), `choices.csv` (which each use means), `NOTICE.md`.
- `cli.py`: `taxonomy pronunciations fetch|say|check|export`. `server/app.py`: `GET /api/v1/pronunciations`.
- `wordlists.py`, `concepts.py`, `vocabulary.py`: a `pronunciation` field on list items, concepts and entries; `web/openapi.json` and types regenerated.
- **new** `tests/unit/test_pronunciation.py`, `docs/pronunciations.md`; README, AGENTS.md and NOTICE updated.

**strata-taxonomy reads requests, so every app reads them the same way.** Asked: it should own the understanding of a request, each app the asset.

- `understanding.embed` keeps each step of 64 as it arrives, at normal priority: the first build waited behind other work and lost everything when stopped.
- **new** `src/taxonomy/understanding.py`: `POST /api/v1/understand` (concept and variant by name, the nearest by words (BM25) and meaning, fused, through strata-models' `text-embed`, a place named) and `GET /api/v1/places`.
- **new** `src/taxonomy/places.json`: countries and their names, moved from strata-etch.
- `models.py`, **new** migration: `concept_embeddings`. `cli.py`: `taxonomy embed`. `settings.py`: `close_distance`.
- `concepts.py`: the concepts book carries `called`, what each name means.


**American words are marked and left out (branch `claude/british-words`)**
Jonathan: handle American terms through more metadata.

- `src/taxonomy/words.py`, `server/app.py`: the `american-words` list marks words; `/api/v1/words` leaves them out unless `american=true`, and gives `british`.
- `web/openapi.json`, `web/src/api.generated.ts`, `README.md`, `tests/unit/test_words.py`.

**Words by sound, rhyme, spelling and level (branch `claude/word-search`)**
Jonathan: use Flashtap's need for words to drive features such as getting them by sound, rhyme or level.

- **new** `src/taxonomy/words.py`: one answer per word, put together from every word list, filtered by sound and its place, rhyme, spelling, syllables, level, phase, age learnt and picture.
- `server/app.py`: `GET /api/v1/words`. `server/mcp_tools.py`: the `find_words` tool. `cli.py`: `taxonomy words`. `wordlists.py`: `list_name` is now used by both.
- `web/openapi.json`, `web/src/api.generated.ts`: regenerated. No screen yet.
- **new** `tests/unit/test_words.py`; `test_mcp_tools.py` covers the new tool.

**The test scene is built, and the ontology rule is up to date (branch `claude/project-thread-iesqfr`)**
Jonathan: categories and relations go no further than the 44 agents terms; next, the test scene.

- `docs/master-plan.md`: step W2 is built in strata-python (`scene_questions`), with what is left.
- `AGENTS.md`: **corrects** the line that still called the ontology a trial.

**The plans say what is done and what is left (branch `claude/project-thread-iesqfr`)**
Jonathan: "Go back to master plan and see what is still needed". Each step was checked against what is merged and running.

- `docs/master-plan.md`, `docs/moving-the-master.md`: a "Where it stands" for each. **Corrects** the plan saying the second reading was still to do, and that two terms fit no category (three).
- The same day: step T3 ran and found no help, W1 has an error rate, a restore was tried, and Etch and threedee now read their words from here.
- `docs/implementation-plan.md`: **corrects** deploying and the first real second reading, both done on 2026-12-24.

## 2026-12-24: one CI job per PR

- A PR waits for one Linux job (`ci.yml`). Python 3.13 or later.

## 2026-12-24

**Review fixes for the concepts: one writer at a time, and an import that keeps what apps changed**
Asked: the automated review of PR 5.

- `src/taxonomy/concepts.py`: writers lock the revision's row before reading, so two merges cannot make a ring and the version never stalls; the book is read again if it moved while being read. An import leaves a field or name an app has since changed, takes back its own when the catalogue empties, follows a variant of a variant, folds a concept that became a variant with its names and older ids, and refuses two rows claiming one concept. Fields too long for their column answer 422.
- `src/taxonomy/models.py`, the concepts migration (not yet deployed, so edited): `concepts.given`, what the last import wrote; the revision row is made by the migration.
- `tests/unit/test_concepts.py`, `web/openapi.json`, `web/src/api.generated.ts`.

**Concepts the apps hold assets of (branch `claude/concepts`)**
Jonathan: Etch and threedee should not keep their own words and concepts; each asset holds a reference to the entry here, with its variants.

- **new** `src/taxonomy/concepts.py`, `models.py`, migration: `concepts`, `concept_names` and a revision number. An import fills them from the picture catalogue (a `variant_of` row becomes tagged names of its concept) and keeps ids and whatever apps added.
- `server/app.py`: `/api/v1/concepts`, read and write. The first routes here that write; vocabularies still change only by import.
- **new** `tests/unit/test_concepts.py`. strata-python 1.0.36 (`assets.names`).

**A list of key concepts other apps check themselves against (branch `claude/project-thread-iesqfr`)**
Jonathan: "strata-taxonomy should expose a list of key nouns / concepts for pictures and then each app can read to check it has them". The list routes already serve any word list, so there is no code change.

- `README.md`: `GET /api/v1/lists/key-concepts`, and where the list is written.

**The second reader is told what counts as the same (branch `claude/project-thread-iesqfr`)**
Jonathan adopted taxonomies' J44 after the first blind reading, where 12 of 44 outcomes differed and most came from this not being said.

- `src/taxonomy/reading.py`: `exact` is now "no example fits one but not the other". It said "either definition could replace the other", which marked down a source for leaving out a detail. A very general word is not a wider match, and a flag about a thing is only related.
- The first reading was made with the old words, so a new one is not comparable with it term by term.

**Word lists and pictures other apps can read, joined by meaning (branch `claude/project-thread-iesqfr`)**
Jonathan: "prioritise getting the word lists in so etch and new app threedee can switch. plus flashtap". Word lists and pictures now move before the glossaries.

- **new** `src/taxonomy/wordlists.py`, `server/app.py`: `GET /api/v1/lists`, `/lists/{name}` (a whole list with every item's meaning, and a version that changes when either does), `/find?name=` (the pictures, meanings and lists for one everyday word) and `/meanings/{id}`.
- `src/taxonomy/models.py`, **new** migration: `meanings` and `uses`, tables of their own for taxonomies' `data/meanings/`. They are WordNet's records, so they stay out of the search for which term to use.
- `src/taxonomy/checkout.py`, `cli.py`: `import` and `export` cover `data/meanings/`; **new** commands `import-words` (learning-research's 5,000 ranked words, never exported, since that repository is private) and `find`.
- **new** `tests/unit/test_wordlists.py`; `tests/utils/sample_checkout.py`, `test_checkout.py`: the sample word list names a picture. `web/openapi.json`, `web/src/api.generated.ts`: regenerated.
- A word no reader has settled means what its picture shows ("bench" is the seat, not the judges). Of the 112 things strata-threedee's first models show, 111 are found.
- `docs/moving-the-master.md`: the new order, and what Etch, threedee and Flashtap each read (**corrects** the row that said Etch keeps its own country names: it has a copy of taxonomies' places). `README.md`, `AGENTS.md`, `docs/deploying.md`: the commands.

**The plan for making this app the master copy (branch `claude/project-thread-iesqfr`)**
Jonathan: "end up with the master in new app and everything reading from there".

- **new** `docs/moving-the-master.md`: who reads the files today, the end state, and seven steps, switching one domain at a time.
- `docs/master-plan.md`, `docs/overview.md`, `docs/implementation-plan.md`, `AGENTS.md`: they said the files stay the master, or that editing here waits for the ontology. Both are corrected.

**Agents can ask over MCP, and strata-agent can be the second reader of the match tables (branch `claude/project-thread-iesqfr`)**
Jonathan suggested exposing MCP tools here and running strata-agent jobs against them to check terms, on shared code from strata-python, adding a strata-agent client there if it had none (it had none).

- **new** `src/taxonomy/outside.py`: ten published sources (MCP, MCP Apps, ACP, A2A, OpenTelemetry's AI conventions and overview, Agent Skills, Inspect, PROV, AIO), each pinned to a version and a SHA-256, downloaded to the app's home and searched there; Wikidata is asked over its query service and remembered for a week. No tables: the ontology trial is not judged yet.
- **new** `src/taxonomy/server/mcp_tools.py`, `server/app.py`: `search_terms`, `read_term`, `search_outside` and `read_outside` at `/mcp`, read-only; `/mcp/blind` leaves out what the first reader decided.
- **new** `src/taxonomy/reading.py`: a strata-agent run per term in a match table, the answers checked (every id must exist) and compared with the first reader's.
- `src/taxonomy/cli.py`: `outside fetch`, `outside find`, `check-terms`.
- `pyproject.toml`, `uv.lock`: PyYAML (OpenTelemetry publishes YAML); strata-python 1.0.35, the first release with `clients.agent`.
- **new** `tests/unit/test_outside.py`, `test_mcp_tools.py`, `test_reading.py`, `tests/utils/outside_samples.py`; `test_cli.py`, `tests/integration/test_server_api.py`. `web/openapi.json`, `web/src/api.generated.ts`: regenerated.
- `README.md`, `AGENTS.md`, `docs/overview.md`, `docs/implementation-plan.md`, `docs/deploying.md`: how to use it and what it needs.

**The master plan's three decisions are adopted, and Wikidata becomes the identifier for everyday words (branch `claude/project-thread-iesqfr`)**
Jonathan agreed to all three and asked why everyday words should not come from Wikidata, "as then has ontology behind it". A test on 108 words changed the plan. No code changes.

- `docs/master-plan.md`: status, decisions and progress; Wikidata for identity with WordNet for meanings and "kind of" (**corrects** the earlier choice of WordNet first); the count of technical terms with an outside match goes from 23 to 34 of 44; skill and permission mode moved to the category they were given.
- `AGENTS.md`, `README.md`, `docs/overview.md`, `docs/implementation-plan.md`: the direction is decided; tables for it here wait for the trial in taxonomies.

**A master plan, as a proposal (branch `claude/project-thread-iesqfr`)**
Jonathan shared his master plan for the glossaries and an educational world model, and asked for Claude's own version of it here. No code changes; the ontology stays undecided until he adopts something.

- **new** `docs/master-plan.md`: adopt outside definitions first, narrow second, invent last, for technical terms and everyday words alike; what a first test of outside sources on our own terms found, the steps and what would stop them. Rewritten the same day: the first version leaned to the children's side, proposed records of our own and ruled out a reasoner, which Jonathan's correction and the tests overturned.
- `docs/implementation-plan.md`, `README.md`, `AGENTS.md`: point to it.

**The basics: import, search and export the taxonomies vocabularies (branch `claude/project-thread-iesqfr`)**
Jonathan asked for a database app for the taxonomies, made from python-app-template, with a command to export a limited subset that lives in the repository and is published as now. He is still looking into the ontology question, so the model takes no position on it.

- **new** `src/taxonomy/models.py`, `migrations/`: domains, files, entries, fields, prose, names, links; replaces the template's greetings.
- **new** `src/taxonomy/grammar.py`: reads and writes the repository's Markdown records and CSV lists, refusing what it could not write back exactly.
- **new** `src/taxonomy/checkout.py`: import and export of a checkout, with a mark for what is exported and a refusal to overwrite files edited since.
- **new** `src/taxonomy/vocabulary.py`: domains, ranked and paged search, an entry with its links both ways.
- `src/taxonomy/{cli,settings,system}.py`, `server/app.py`, `server/landing.html`: the commands, one setting (`checkout`), the read-only API.
- `web/`: **new** Domains, Search and Entry screens, their mocks, stories, tests and screenshots; the template's Greetings and Log screens are gone. The palette is still the template's.
- `pyproject.toml`, `web/.npmrc`, `.github/dependabot.yml`: third-party releases are held for 48 hours.
- `.github/workflows/integration.yml`: **new** job that imports the real taxonomies repository and checks an export would change nothing.
- `README.md`, `AGENTS.md`, `docs/`: rewritten for this app; the template's progress log is gone.
