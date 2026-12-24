# Changelog

Newest first, grouped by day. One entry per change, in the same commit or PR as the change.

## 2026-12-24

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
