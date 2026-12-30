# Moving the master copy into this app

**Status**: the goal is the owner's (2026-12-24: "end up with the master in new app and everything reading from there"). The steps are the plan for it. Until a domain has been switched (step 6), its files in [taxonomies](https://github.com/jburnhams/taxonomies) are still where it is written.

## The end state

- **Vocabularies are written here and nowhere else**: terms, facets, words, pictures, meanings, places and matches.
- **What runs beside the app reads the app**, over its API or MCP tools.
- **What cannot reach it reads a published copy.** The app is private, so agents in the cloud, GitHub Actions and the public site cannot call it. After each change the app writes the chosen files to the taxonomies repository, at the same paths and in the same format. That copy is never edited by hand.

So a reader in the cloud changes nothing, and is behind the app only by the time an export takes.

## What reads the files today

Found by searching the repositories on 2026-12-24.

| Reader | Reads | After the move |
|---|---|---|
| Agents in the research repositories (`CLAUDE.md` or `AGENTS.md` in seven of them) | glossaries and facets on GitHub, `tools/term.py` | the published copy; at home, MCP `search_terms` |
| learning-research validators | `facets.md`, `glossary.md`, word lists, from a checkout | the published copy |
| agent-design `sync-glossary.mjs` | the agents glossary at a pinned commit | the published copy |
| Flashtap | pinned copies with hashes of the picture and spelling words, and their curriculum links from learning-research | the published copy: its build is public. The curriculum links stay learning-research's |
| Etch | the picture catalogue, loaded by hand from a file (`etch taxonomy load`); a copy of the places at a pinned commit | the app's API: `lists/pictures`, loaded into its own records, so it works while this app is down |
| strata-threedee | nothing yet: its packs name 112 things by hand | `find`, when a pack is written, so a model and a picture of one thing share a meaning |
| The public site | every domain, rounds included | the published copy |
| Weekly intake of term requests | GitHub issues, and writes the files | GitHub issues, and writes here |

## Steps

**Where it stands (2026-12-25)**: 1 is done: it runs with hourly backups, and a trial restore gave back every table. 2 holds glossaries, facets, lists and meanings; places, picture links, matches, requests and changelogs are missing. 3 to 6 have not started. 7: Etch and threedee keep only a reference to each concept and read the rest from here, and Flashtap reads pinned copies, as planned.

**Word lists (2026-12-30)**: the owner asked for this app to be their master, with learning-research left as a collection of original sources. Built for steps 3, 4 and 6, for word lists only (`master.py`):

- `taxonomy switch LIST` makes a list written here: an import leaves it alone and an export publishes it. `--back` returns it, once its edits are published.
- Edits (`taxonomy word set`; not over HTTP, as the app has no login) record who, when and why, can be undone, are refused if the list changed since it was read, and never delete a word.
- A word's sources, skills and phonics, until now only in learning-research, are held beside it and served in `/api/v1/lists/{name}`; `taxonomy import-provenance` takes them in once.
- The checks are this app's own, after the list's README, not the taxonomies scripts that step 3 names. A new word also needs a row in `data/meanings/`, which cannot be written here yet, so the check there fails on the published copy until the row is added.
- Not built: screens, MCP write tools, and publishing by itself (step 5): `taxonomy export` is still run by hand.
- No list is switched until somebody runs the command on the running app.

**One part is already written here and nowhere else**: the names and concepts that apps add over `/api/v1/concepts`. No published file has them, so the backup is their only other copy until step 2 or 5 covers them.

Each step leaves everything working if the next never happens. **Word lists and pictures go first** (the owner, 2026-12-24), because Etch, threedee and Flashtap all wait on them. Reading them needs only step 1, the lists and meanings of step 2, and step 7, so those apps can switch before anything is edited here.

1. **Run the app** on the shared Postgres, with a nightly backup. *Done when* a restore has been tried.
2. **Hold everything.** Today the app reads glossaries, facets, lists and meanings (`data/meanings/links.csv`, `meanings.csv`). Add places and picture links (`data/` in taxonomies), the match tables, and each domain's requests and changelog. Matches stay hidden from the blind reader. *Done when* an import followed by an export gives back every one of those files byte for byte.
3. **Check before saving.** taxonomies has the rules as scripts (`check_domain.py`, `check_ontology.py`, `check_places.py`, `check_meanings.py`). Run those same scripts on what an export would write, and refuse a change that fails, so there is one set of rules and not two. *Done when* each kind of failure is refused here with the script's own sentence.
4. **Edit here**: API routes, MCP tools for agents, then screens. Every change records who, when, why and which operation (add, redefine, move and so on), can be undone, and is refused if the entry changed since it was read. *Done when* a real weekly intake has been done here on a copy, and its export matches what the old way would have written.
5. **Publish on change.** The app commits the export to taxonomies, and CI there refuses a hand edit to a file that is switched. *Done when* a change made here is on GitHub within minutes and an edit made there is turned back with a sentence saying where to go.
6. **Switch one domain at a time**: pictures and word lists first, then `ux` (53 terms), then the rest, then places and meanings. For a week after each, compare the files with the app daily. *To go back*, take the domain's mark off: the files are complete at every moment.
7. **Move the readers that run at home** to the API, through a client in strata-python so that no app writes its own. Etch first, then threedee. This does not wait for steps 3 to 6.

## What this changes in the earlier plan

- Editing was to wait until the trial of categories and relations on 44 agents terms was judged. Steps 1 to 5 do not depend on it, because entries are stored field by field: whatever the trial decides changes which fields there are, not where they are kept.
- `agents` is switched after that trial, so that it is not measured while it is moving.
- Meanings have tables of their own, and places will in step 2. They come from outside data with ids of their own, and the trial is not about them.

## Risks

- **A private machine becomes the only master.** The published copy covers what is exported; backups cover the rest, including history. Nothing should be left out of both.
- **Cloud agents cannot propose a change directly.** They keep filing term requests as GitHub issues, which the intake brings here.
- **Two writers during the switch.** The mark on each domain decides which side is the master, and the export already refuses to overwrite a file edited since it was last read.
