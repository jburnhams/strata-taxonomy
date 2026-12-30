# Implementation plan

- [x] **Basics** (2026-12-24): the model, import, export with a chosen subset, lookup, API and web app.
- [x] **MCP tools and a second reader** (2026-12-24): agents search our terms and the outside sources; `check-terms` runs the blind second reading on strata-agent. The 44 agents terms were read this way the same day.
- [x] **Deploy** (2026-12-24): a service on the shared Postgres ([deploying.md](deploying.md)). A restore was tried on 2026-12-25.
- [ ] **The ontology**: see "Left open on purpose" in [overview.md](overview.md). The owner adopted the direction on 2026-12-24 ([master-plan.md](master-plan.md)); tables here are not needed for categories and relations, which stay on 44 agents terms (J45 in taxonomies: they did not help readers).
- [x] **Game worlds** (2026-12-29): Market Town as data (`game_worlds.py`), published as revisions, with where, contents and route questions ([game-worlds.md](game-worlds.md)). Next: strata-game reads it from here and builds OpenUSD from it, and drops its own copy.
- [x] **Concept-level world model** (2026-12-26): `concept_world` and `concept_parts` (`world.py`), included on `/api/v1/concepts` (`world`, `world_variants`), `GET`/`PUT`/`DELETE /api/v1/concepts/{id}/world`, MCP `read_world`, and CLI `taxonomy world seed-sizes|export`. See the four-app split in [master-plan.md](master-plan.md).
- [ ] **The master copy moves here**, and the repository's files become an export only: the steps are in [moving-the-master.md](moving-the-master.md). It no longer waits for the ontology.
