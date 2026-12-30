# strata-taxonomy

The vocabularies agreed in [taxonomies](https://github.com/jburnhams/taxonomies), in a database: terms and facets from every domain, the word lists and the picture catalogue, searched together. A chosen part is written back as the same files that repository holds and publishes, so everything that reads those files keeps working.

What it does today: imports a taxonomies checkout, exports it again byte for byte (all of it, some domains, or without the files marked as kept here only), and answers "which word do I use for this?" on the command line, over HTTP and in a web app. Vocabularies are still written in the repository's files, except word lists switched to be written here (`taxonomy switch`), whose files there are published copies. What an entry *is* (a word, a sense, a thing in the world) and how entries relate is left open; see [docs/overview.md](docs/overview.md).

## Quick start

```bash
uv sync                                          # creates .venv from uv.lock (install uv: https://docs.astral.sh/uv/)
uv run taxonomy doctor                           # check the environment
uv run taxonomy import ../taxonomies             # read a checkout into the database (~/.taxonomy/taxonomy.db); again to update
uv run taxonomy lookup nudge                     # which word to use: steer
uv run taxonomy import-words ../learning-research # 5,000 ranked words, kept here only
uv run taxonomy switch picture-words              # write this word list here from now on
uv run taxonomy import-provenance ../learning-research  # its words' sources and skills, once
uv run taxonomy word set picture-words pig tier=1 --who NAME --why REASON   # also: word undo, word changes
uv run taxonomy find torch                       # an everyday word: its pictures, meanings and lists
uv run taxonomy domains                          # what is held, and which files are exported
uv run taxonomy export ../taxonomies --check     # would an export change anything? exit 1 if so
uv run taxonomy export ../taxonomies             # write the exported files; --domain agents for one domain
uv run taxonomy set-exported domains/pictures/concepts.csv no   # keep a file (or a domain) out of the export
uv run taxonomy set checkout /home/ada/taxonomies               # then import and export need no folder
uv run taxonomy outside fetch                    # download the published sources our terms are checked against
uv run taxonomy outside find sub-agent           # what others call it; --source wd asks Wikidata
uv run taxonomy serve                            # the web app and API on http://127.0.0.1:8378/
```

An export never replaces a file edited in the checkout since the last import: it says which, writes nothing, and asks for an import first (`--force` overrides). It writes files only; committing them, and so publishing the site, stays with the person or agent running it.

The server code comes from [strata-python](https://github.com/jburnhams/strata-python) (`strata-python[db]`). Records are in a SQLite file in the app's home unless `STRATA_DB_URL` or `TAXONOMY_DATABASE_URL` names a database (the shared Postgres in a deployment). The API is typed end to end: `uv run taxonomy openapi` writes `web/openapi.json` and `cd web && npm run api-types` turns it into `web/src/api.generated.ts`.

The API (see `/api/docs` on a running server): `GET /api/domains`, `GET /api/entries?q=&domain=&kind=&status=` (paged, best first), `GET /api/entries/{domain}/{file}/{key}`. For other apps, through `strata_python.clients.taxonomy`: `GET /api/v1/lists/{name}` (a word list or the picture catalogue whole, with what each item means and a version to keep), `GET /api/v1/find?name=` (what there is for one everyday word) and `GET /api/v1/meanings/{id}`.

`POST /api/v1/understand` is how an app reads a request: `{"request": "sliced apple"}` answers the concept and the variant, the concepts nearest by words (BM25) and meaning together (of those the app names in `among`) and any country it mentions. Names need nothing else running; meaning asks strata-models, and says so when it cannot. The vectors follow the concepts by themselves, or by `taxonomy embed`. `GET /api/v1/places` is every country with what it is called.

`GET /api/v1/categories` is one tree to browse concepts by (`categories.toml`) and the node of each: from WordNet where a concept's meaning says, else from a model. New concepts are placed hourly, or by `taxonomy categorise`.

`GET /api/v1/lists/key-concepts` is what a picture or model library should be able to show, each with its meaning, a `group` to filter by and a `level` (1 is the commonest). An app reads it and compares it with what it has. It is written in taxonomies, `domains/pictures/wordlists/key-concepts.csv`; a new list there is served here once imported, with no change to the code.

`GET /api/v1/words` answers what a teaching app asks: `?sound=ʃ&where=start` (also `end`, `middle`), `?rhymes_with=cat`, `?spelling=ai`, `?syllables=2`, `?list=picture-words&level=1` (each list grades its own way), `?phase=3`, `?max_age=5`, `?pictured=true`, in any mix, commonest first and paged with `after`. Words on the `american-words` list are left out unless `?american=true`, and then carry the British word. The same on the command line is `uv run taxonomy words --rhymes-with cat`. A rhyme of a longer word is known only where a list marks its stress.

Agents use the same server over MCP (`http://127.0.0.1:8378/mcp`): `search_terms` and `read_term` for our entries, `find_words` for words by sound or level, `read_world`, `list_materials`, `read_colouring`, `list_colours` and `world_gaps` for the world model, `search_outside` and `read_outside` for the published sources and Wikidata. They only read.

Game worlds (made-up towns, each with its layout and exact sizes) are kept apart from facts about the real world. `uv run taxonomy game-world import game-worlds/market-town.jsonld` loads Market Town and `game-world publish market-town` fixes it as a revision; then ask it things:

```bash
uv run taxonomy game-world where market-town fork-7841
uv run taxonomy game-world route market-town "42 Market Row" "Corner Bakery"
```

The same is at `/api/v1/game-worlds/{slug}/document|where|contents|route`. The form and its reasons: [docs/game-worlds.md](docs/game-worlds.md).

Concept-level physical and behavioural world facts (typical dimensions, mass, shape/surface hints, typical materials, usual colours, affordances including `holdable`, `wear_slot`, natural `actions`, `states`, structural parts with `joint`, and canonical sound actions) are served on `/api/v1/concepts` (`kind_of`, `world`, `world_variants`) and managed via `GET`/`PUT`/`DELETE /api/v1/concepts/{id}/world`. Canonical colour names, hex codes and aliases are served at `GET /api/v1/colours`, and completeness checks at `GET /api/v1/world/gaps`. Browse and edit them in the web app at `/world`. Seed from Etch's `sizes.txt` with `uv run taxonomy world seed-sizes path/to/sizes.txt`, seed curated everyday facts with `uv run taxonomy world seed-basics`, seed the 34 building types and architectural parts with `uv run taxonomy seed-buildings`, seed the 31 streetscape props, signs, and kerbstones with `uv run taxonomy seed-streetscape`, and the 19 things a removal firm carries (for the game Freight Shift) with `uv run taxonomy seed-cargo` (all after `uv run taxonomy seed-materials` adds all 42 materials including architectural and streetscape ones), export/import `data/world/physical.csv` and `parts.csv` with `uv run taxonomy world export ../taxonomies` and `uv run taxonomy world import ../taxonomies`, and check completeness with `uv run taxonomy world check --list key-concepts --strict`.

`uv run taxonomy fill ladle --model <one> --model <another> --readings fill.json` makes a concept that is missing and fills in what is blank, from WordNet, Wikidata and Amazon Berkeley Objects ([NOTICE](NOTICE)), with two models of different families for what no source says; `--world market-town` does it for everything a game world names. Each fact says where it is from (`origins`), what the two disagree on is printed and not written, and `--dry-run` writes nothing.

`uv run taxonomy check-terms agents --checkout ../taxonomies --model <model> --readings readings.json` has [strata-agent](https://github.com/jburnhams/strata-agent) (`STRATA_AGENT_URL`) read every term of that domain's match table again, one run each, without seeing the first reader's answers, and prints where the two differ. Name a model of another family than the first reader's. It needs `taxonomy serve` and a strata-agent worker running; the readings file is saved after each step, so the same command carries on, and asks again for any term with no usable answer.

For hot-reload frontend development, run `./taxonomy serve` in one terminal and `cd web && npm run dev` in another. The web app is built into the Python package with `cd web && npm ci && npm run build`.

## Documentation

| Document | What it is |
|---|---|
| [docs/overview.md](docs/overview.md) | The design: the model, import and export, what is left open. |
| [docs/master-plan.md](docs/master-plan.md) | How to reuse outside ontologies and datasets for technical terms and everyday words, and what to do next. |
| [docs/implementation-plan.md](docs/implementation-plan.md) | What is built and what waits on a decision. |
| [docs/pronunciations.md](docs/pronunciations.md) | British pronunciations: the sources, and how the right variant is chosen. |
| [docs/deploying.md](docs/deploying.md) | Running it as a service. |
| [AGENTS.md](AGENTS.md) | Repository conventions and commands (for people and coding agents). |
| [CHANGELOG.md](CHANGELOG.md) | Every change, newest first. |

## Tests

```bash
scripts/check                                    # the gate: lockfile, ruff, pyright strict, ty, unit tests + coverage
uv run pytest tests/integration -n auto          # CLI and HTTP API end-to-end
uv run pytest tests/unit --pg                    # the unit suite on a throwaway Postgres (needs Postgres installed, and not root)
uv run strata-db check                           # the migrations match the models
cd web && npm run lint && npm run typecheck && npm run api-types:check
cd web && npm run test:coverage:gate             # web unit + jsdom tests against coverage-floor.json
cd web && npm run test:visual                    # screenshots, light and dark, against tests/visual/baselines/
```

The web app needs Node 26 (`.nvmrc`). See [tests/README.md](tests/README.md) and [web/tests/README.md](web/tests/README.md).
