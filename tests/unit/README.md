# Unit tests

Shared commands, layout, hermetic setup and file-ownership rules are in [`tests/README.md`](../README.md); read that first. This file is owned by unit-test work.

Fast and isolated: synthetic data, a migrated SQLite copy per test for the records; no external services, no network. `pytest tests/unit --cov` is what CI gates on (`fail_under` in `pyproject.toml`).

## Where things are tested

| Module | Tests | Coverage | Status | Notes |
| --- | --- | --- | --- | --- |
| `settings.py` | `test_settings.py` | 100% | done | the checkout folder: blank, absolute, environment override |
| `grammar.py` | `test_grammar.py` | 100% | done | records, prose, notes, nested lists, fences, CSV; a hypothesis property that any mix of lines is written back exactly |
| `checkout.py` | `test_checkout.py` | 100% | done | byte-for-byte round trip, exported and chosen files, rows kept across imports, edited files refused, files gone, all or nothing |
| `vocabulary.py` | `test_vocabulary.py` | 100% | done | counts, search order and paging, links both ways, pictures and words |
| `outside.py` | `test_outside.py` | 100% | done | each file format, search order, ids that do not exist, fetch and a changed pin over real HTTP, Wikidata against a stand-in |
| `reading.py` | `test_reading.py` | 100% | done | outcome rule, blind prompt, asked once and again after a problem, unusable answers, comparison and kappa |
| `server/mcp_tools.py` | `test_mcp_tools.py` | 99% | done | the four tools through `McpHttpClient` on a real server; what `/mcp/blind` leaves out |
| `models.py`, `migrations/` | `test_database.py` | 100% | done | strata-python's standard tests: migrations up and down, schema matches the models |
| `system.py` | `test_system.py` | 100% | done | folder sizes (files that vanish mid-walk) |
| `cli.py`, `db.py` | `test_cli.py` | 99% | done | doctor, import, export, set-exported, domains, lookup, set, serve delegation, openapi |
| `server/app.py` | `test_server.py` | 100% | done | the committed `openapi.json`, landing/static index with its relative `<base>`, domains, entries, paging, error bodies, system, settings, `main` |
