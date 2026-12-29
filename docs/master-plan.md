# Master plan

Status: **the three decisions below are adopted** (Jonathan, 2026-12-24); the steps are the plan for carrying them out. Written by Claude at Jonathan's request as an alternative to his own master plan (revision 2, the same day). The rule itself now lives with the method, in [taxonomies `design/reuse.md`](https://github.com/jburnhams/taxonomies/blob/main/design/reuse.md), and arrives there with [taxonomies #219](https://github.com/jburnhams/taxonomies/pull/219).

The first version leaned towards the children's side and proposed records of our own. Jonathan's correction: technical concepts need the same rigour, and **the point is to reuse what experts have already built**. This version starts from that.

## In short

1. **Adopt first, narrow second, invent last.** Before we define anything, we look for it in a named list of outside sources. We write our own definition only when none fits, and we record where we looked.
2. **One method, two uses.** Technical terms (agents, UX, voice and so on) and everyday things (table, milk, walk) follow the same rules and use the same kinds of record. They differ in which outside sources they start from.
3. **Our own work is the part nobody else has done**: matching, resolving disagreements, and the few concepts that really are ours.

I tested this on our own words. It holds up better than I expected on both sides, and it shows that today's glossaries are less rigorous than the method behind them.

## The reuse rule

For every concept, in this order:

| | When | What we keep |
|---|---|---|
| **1. Adopt** | An outside source already means the same thing | Its identifier and version, a link, and one plain sentence. No rival definition |
| **2. Narrow** | A source is right but wider or slightly different | Its identifier as the parent, plus only what we add |
| **3. Invent** | Nothing fits | Our definition, a parent from an outside source, and the list of places we looked |

- **Pin the version.** Sources change. The OpenTelemetry conventions for AI, for example, are still marked "development".
- **A matching word is not a match.** Compare an example that one definition lets in and the other keeps out. See "eval" below.
- **An outside source can be wrong.** Wikidata says every MCP server is a web service, but some run on your own machine. We keep the identifier, reject that parent and write down why.
- **Reuse the formats too**, not only the content (below).

## Technical concepts

### Where we stand

Measured on taxonomies `7c31822`: 940 entries, of which 641 are concepts and 299 are facet values.

| What the method asks for | What the records show |
|---|---|
| A definition names the nearest parent, and that parent is recorded | **32 of 641** concepts record a parent; 5 of 82 in agents |
| | A script found **about 50 more** whose definition names another of our terms as the parent, with nothing recorded. "A blocking monitor is a second model that…" is one |
| A thing, a role, a happening and a property are kept apart | "Attendance is a property of a run", but it is filed as a thing. So is "harness richness" |
| A happening is never a kind of thing | "Listening test" is a thing, and its two children are happenings |
| Relations say what they mean | Agents has 105 pairs marked only "Related" |

The rules in the method are sound: they come from OntoClean and the OBO Foundry. **The checks have two gaps.** They compare a definition with its parent only if a parent was recorded, and they stop a thing being filed under a happening but not the reverse.

I also loaded the 34 recorded parent links into a standard OWL reasoner (HermiT), with "thing", "happening" and "property" declared as exclusive. It took under two seconds and found both listening-test contradictions. Adding the parents that the definitions already name raised that to eight, one of which was my script's mistake.

So I was wrong to rule out a reasoner. Nobody has to write OWL by hand: we generate it from our records and let an existing tool look for contradictions.

### How much already exists

I took the 44 core terms of the agents glossary and looked for each one in the MCP schema, the Agent Skills specification, OpenTelemetry's AI conventions, PROV-O, the Artificial Intelligence Ontology and Wikidata. This is a first pass by one reader, so treat the matches as candidates.

**23 of 44 had a candidate** (a fuller search the same day, with the Agent Client Protocol, A2A, MCP Apps and Inspect AI added, raised it to 34: 6 to adopt and 28 to narrow. The [match table](https://github.com/jburnhams/taxonomies/pull/219) replaces the lists below):

| Source | Our terms |
|---|---|
| MCP | tool, tool result, MCP, MCP server |
| Agent Skills | skill |
| OpenTelemetry AI conventions | agent, model provider, session, trace, tool surface, system prompt, prompt, compaction, memory, handoff, pipeline |
| PROV-O (W3C) | run (a kind of activity), artifact revision |
| Artificial Intelligence Ontology | language model |
| Wikidata | harness, plugin, benchmark, code review |

**21 have none that I found:** agent SDK, effort level, model capability, transcript, artifact, artifact starter, MCP App, hook, sub-agent, orchestrator, context window, context file, steer, approval, permission mode, sandbox, trigger, eval, self-verification, attendance and harness richness. Some of these will have a home I did not search: MCP Apps has its own specification, and sandboxes belong to computer security.

Three things this showed:

- **Experts have already drawn lines we drew ourselves.** OpenTelemetry separates "the caller waits and then carries on" from "the target takes control". That is our sub-agent and handoff.
- **The same word can mislead.** An OpenTelemetry evaluation is a score given to one response. Our eval is a whole set of tasks. Linking them would be a mistake.
- **What is left is about control**: approval, steer, permission mode, attendance. That is where our own definitions are worth the effort.

### A backbone from experts

"Thing" covers 480 of the 940 entries, so it says little. Rather than invent finer categories, take them from existing upper ontologies:

| Category | Taken from | Examples |
|---|---|---|
| Program | Software Ontology (SEON), IAO `software` | harness, MCP server |
| Information | DUL `InformationObject` | transcript, context file, skill |
| Plan or description | DUL `Description`, `Plan`; PROV `Plan` | pipeline, eval, MCP |
| Happening | DUL `Event`; PROV `Activity` | run, approval, compaction |
| Role | DUL `Role` | sub-agent, orchestrator |
| Quality | DUL `Quality` | attendance, harness richness |
| Limit or setting | DUL `Parameter` | effort level, permission mode |

This settles real questions. A pipeline is a plan, and one execution of it is a happening. A skill is a set of files, not an ability. An MCP server is a program, and the copy running now is something else.

We borrow the distinctions and link to them. We do not import the ontologies whole, because their finer choices do not always suit us. DUL, for instance, makes `PlanExecution` a situation and not an event, so our run fits its `Action` better.

### Relations that mean something

Replace "Related" with relations that already have published definitions:

| Relation | From | Example |
|---|---|---|
| is a kind of | SKOS / OWL | benchmark → eval |
| has part, has member | DUL | plugin → skill; tool surface → tool |
| has role | DUL | agent → orchestrator |
| was generated by | PROV-O | transcript → run |
| was derived from, was a revision of | PROV-O | compaction summary → transcript |
| acted on behalf of | PROV-O | sub-agent → orchestrator |
| is about, describes | DUL | trace → run |

"Related" stays for links that are only there to help a reader. If a pair needs a relation that is not in the list, look for a published one before naming our own.

### Sources to look in first

This is revision 2's list, which I had wrongly cut down. I have marked what I opened today.

| Domain | Look here first |
|---|---|
| agents | MCP\*, Agent Skills\*, OpenTelemetry AI conventions\*, PROV-O\*, Artificial Intelligence Ontology\* |
| ux | Design Tokens format, WAI-ARIA, WCAG 2.2 |
| voice | SSML, EmotionML, ITU-T P.800, TEI |
| learning | National curriculum and EYFS, CASE, MathML |
| recommending | IFLA LRM, Caliper, ActivityStreams |
| visual | PROV-O\*, Web Annotation, CIDOC CRM, SOSA |
| pictures | Open English WordNet\*, Wikidata\*, SVG, FrameNet |
| taxonomies | SKOS, ISO 704, OntoClean, SSSOM |
| all | DUL\*, IAO\*, Software Ontology\*, Wikidata\* |

\* opened on 2026-12-24.

## Everyday words and things

The first version of this plan had us writing concepts and "kind of" links by hand. **Open English WordNet already has them.** I loaded the 2024 edition and tried our word lists on it.

| Our list | In WordNet |
|---|---|
| 192 picture words | 180 found. The other 12 are "grapes" and 11 coloured shapes such as "red circle" |
| 278 spelling words | 272 found. Five of the other six are little words such as "they" and "how", and the sixth is "towards" |
| 883 picture concepts | 548 found by their exact heading; many of the rest are emoji names |

Then I checked its "kind of" links against the categories we typed by hand. Of 110 words it knows that have a category I could compare, **108 have a meaning under the right category**. A lion is an animal and a van is a vehicle without anyone here typing it.

**Choosing the right meaning still needs care.** For 31 of the 110, the right meaning was there but not listed first: "milk" is first a river in Montana, and "fox" an English statesman. So the work is choosing a meaning, not writing one.

### Wikidata for identity, WordNet for "kind of"

Jonathan asked why not Wikidata, since it has an ontology behind it. I ran the same words through both, using the 108 whose WordNet meaning was in the right category:

| | Wikidata | WordNet |
|---|---|---|
| Right category reached | 93 of the 96 it links to | all 108, by how they were chosen |
| Typical number of ancestors for a word | 128 | 12 |
| Milk is a kind of | dairy product, food, and also beauty, complex emotion and accomplishment | dairy product, food, liquid, substance |
| Lion is an animal | only by also following its separate biology links | directly |

Wikidata's structure is edited by many people and joins several upper ontologies at the top, so nothing keeps its parents consistent. It is still the better identifier: it has pictures, facts, many languages and links to other datasets, and it already stores WordNet's identifiers, which paired 96 of the 108 with no work from us. A few pairs are wrong: "dolphin" led to a fish called mahi-mahi.

**So a concept gets a Wikidata identifier for what it is, and a WordNet one for its meaning and its parents.** A person looks where they disagree.

| Need | Reuse |
|---|---|
| Identity, names, pictures, links to other data | Wikidata |
| Meanings and "kind of" | Open English WordNet (CC BY 4.0) |
| Linking a word, its forms and its meanings | OntoLex-Lemon, the W3C community model |
| British sounds and spelling | Revision 2's list: Britfone, Brooks, the national curriculum appendices |
| How common a word is for children | CYP-LEX, CPB-LEX |
| Drawing a scene and checking an answer | Already ours: strata-python `scene.py`, strata-react `PictureScene` |

"Glass of milk" then needs nothing new. Milk is a concept in both, the glass is a variant of the picture in Etch, and *this* glass is a thing in a scene.

### The rule for questions

**Ask a question only if the learner can work out the answer from what they are shown or told.** The best idea in revision 2 is kept whole. One gap to close first: when a scene uses an Etch picture, strata-react ignores the scene's own colour and state. A scene can say "blue, broken" over a drawing of a brown, whole table. So each Etch picture must record what it shows.

## How it fits together

One set of records serves both sides. **A domain belongs to the use of a word, not to the concept.**

- "Skill" in agents and "skill" in learning: one word, two concepts.
- "Eval" in agents and in voice: two domains, one concept, defined twice today.
- "Cow" in phonics and in science: one concept.

| Record | Format we reuse |
|---|---|
| Concept, preferred word, other words, definition | SKOS (the glossaries already follow it) |
| Word, forms, meanings | OntoLex-Lemon |
| Match to an outside source, with who, when and why | SSSOM |
| Where something came from | PROV-O |
| Contradiction check | Generated OWL and an existing reasoner |

- **This app becomes the master copy** ([moving-the-master.md](moving-the-master.md)). The files in [taxonomies](https://github.com/jburnhams/taxonomies) stay as a published copy, because agents in the cloud can only read files. Matches are exported as an SSSOM table for each domain.
- **This app holds the outside sources**, so an agent can search ours and theirs in one place. Only what we have reviewed is exported.
- **Scenes, pictures and questions stay where they are**, in strata-python, strata-react, Etch and Flashtap.

### Reuse for the tools as well

Before building editing screens here, **spend a day trying what exists**: VocBench (an open-source editor for SKOS, OWL and OntoLex), the Ontology Access Kit (finds matches and writes SSSOM) and `wn` (reads WordNet; I used it for the test above). This app is worth extending only where they fall short. The exact export to our own files is one thing they will not do.

## Steps

### Where it stands (2026-12-25)

| Step | State |
|---|---|
| T1 match, T2 backbone | Done for the 44 agents terms. Two readers agreed on 32 outcomes, and the rest are settled: 5 adopted, 30 narrowed, 9 invented |
| T3 did it help? | **No** ([results](https://github.com/jburnhams/taxonomies/blob/main/domains/agents/rounds/old-vs-new/results.md)). Six models made as many mistakes with categories and relations as without, and the strong ones made none either way. So the two fields stay on the 44 agents terms and are added nowhere else (J45, the owner, 2026-12-25) |
| T4 other domains | Not started. They get parents and outside matches, and not the two fields. The missing parents are already recorded in every domain |
| W1 match the word lists | Done by models: words, pictures and places have meanings, and readers from two other families checked 710 of them. About 3 in 100 of the rest may be wrong. No person has checked them |
| W2 one scene | Built: strata-python's `scene_questions` asks 17 questions of the child and the two tables and refuses the other 49, each with a reason (`tests/unit/test_scene_questions.py`). "Which one is made of wood?" is refused when both are, and when nothing says what the other is made of. Left: no app uses it yet, and Etch does not record what each picture shows, so a picture without that record can be asked nothing about its colour or state |
| W3 replace what was typed by hand | Not started: the catalogue still holds its own categories and plurals |
| Try the existing editors for a day | Not done. It comes before editing screens are built here |

The master copy has its own list in [moving-the-master.md](moving-the-master.md).

### The plan

The two tracks do not wait for each other. I would start with technical concepts: that is where the gap is, and it touches only the glossaries.

### T. Technical concepts

1. **Match the 44 core agents terms.** *Done ([second-reading.md](https://github.com/jburnhams/taxonomies/blob/main/domains/agents/second-reading.md)).* Two independent reviewers decide adopt, narrow or invent for each, with a boundary example. *Done when* every term has a recorded outcome and we know how often the reviewers agree.
2. **Give them the backbone** *(done in the same change, bar 45 "Related" mentions that no published relation fits, and three terms that fit no category)*: a category, a parent where the definition names one, and typed relations in place of "Related". Fix the two gaps in the checks and add the reasoner. *Done when* there are no contradictions and no unexplained "Related".
3. **Test whether it helped.** Give fresh examples to reviewers using the old entries and others using the new ones. *Stop or cut back* if the new entries do not lead to fewer mistakes or disagreements.
4. **Then the other domains**, starting with the 21 labels that more than one domain uses. "Our proposal" is split into two questions on the way: is it adopted, and is it tested?

### W. Everyday concepts

1. **Match the word lists to Wikidata and WordNet**: 192 picture words and 278 spelling words. A program suggests a meaning, and two checks agree it. *Done when* we know the error rate on a reviewed sample.
2. **One scene, end to end**: a child, a brown table, and a blue table with a broken leg that is later mended. Its concepts come from the matched lists. *Done when* the right questions are asked and the impossible ones are refused, such as "which one is made of wood?" when both are.
3. **Replace what we typed by hand** (categories, plurals, "kind of") with what we adopted.

## Not doing

- Importing an ontology whole, or making every term fit one.
- Writing OWL by hand, or running a graph database. Tables hold these links well at our size.
- Publishing outside data in bulk. taxonomies and Flashtap are public, so each source's licence is checked first. WordNet, DUL and the Artificial Intelligence Ontology state CC BY 4.0. The rest are not yet checked.
- A new way to record research. The research ontology pilot stays a tool for disputed claims, and it already builds on SEPIO and PROV.

## Decisions

Jonathan agreed to all three on 2026-12-24.

1. **Is "adopt, narrow, invent" the rule for every new and existing term?** **Yes** (J38 in taxonomies).
2. **May the glossary format gain a category, typed relations and outside matches?** **Yes, tried on the 44 core terms before anything else changes** (J39).
3. **Start with technical concepts?** **Yes** (J40).

## The four-app architecture and world model (2026-12-26)

Adopted by the owner to align `strata-taxonomy`, `strata-etch`, `strata-game`, and `flashtap` (replacing the external Revision 3 proposal's separate `strata-lexicon` / `strata-world` repos and OpenUSD-as-master pipeline):

| App | Owns | Does not own |
|---|---|---|
| **strata-taxonomy** | Technical vocabularies, everyday concepts, British English lexicon and pronunciations, `sound-actions`, and the **concept-level world model** (typical dimensions, mass, shape/surface hints, typical materials, affordances, structural parts, canonical sound actions, with `basis` and `source` preserving unknowns) | Media files, rendering, physics solvers, learner state, curriculum scoring |
| **strata-etch** | Approved assets keyed by `strata-taxonomy` concept id: 2D SVGs (`shows`, `regions`), 3D GLBs (`KHR_physics_rigid_bodies`), and WAV sounds. `modelkit` Python programs compiling to GLB are the 3D authoring path; OpenUSD is an import format | Concept definitions, world-fact truth, gameplay or lesson logic |
| **strata-game** | Interactive 2D and 3D play and physics playgrounds on `ignifx` (Babylon Lite + Havok 3D + Rapier 2D + WebGPU), consuming live Taxonomy world facts and Etch assets | Asset review/storage, canonical word/world definitions, curriculum pathways |
| **flashtap** | Learning pathways, rounds, and learner evidence reading live from `strata-taxonomy` and `strata-etch` (offline Cloudflare Worker player on hold; `served.py` preserves attempt reproducibility) | Asset storage, heavy runtime simulation engines |

**Added 2026-12-29 (the owner): a fictional world's layout is kept here too.** Each game world (Market World first) has its logical layout and exact dimensions in strata-taxonomy, as data that needs no code change to edit, and kept apart from real-world facts: "how many forks are in a drawer?" is never answered from a game. strata-game builds the OpenUSD world from it, asks it logical questions such as driving directions, and holds what changes in play. The words are the `world` domain of [taxonomies](https://github.com/jburnhams/taxonomies/blob/main/domains/world/scope.md). Not built yet; the first step is Market World as JSON-LD.

Track A stays lean: `adopt/narrow/invent` + missing parents + [moving-the-master.md](moving-the-master.md). No separate 5-paper LinkML/OWL research-ontology trial is planned, and the Category/Relations fields rejected in J45 stay off every domain beyond the 44 agents terms.

## Compared with revision 2

| Revision 2 | Here |
|---|---|
| Preferred sources for each domain | Kept, and made a rule with a recorded outcome for each term |
| DUL and OntoUML as references for questions | A short backbone taken from DUL, PROV-O, IAO and SEON, recorded on each entry |
| OWL reasoning only for a named inference | Used now, for one: contradictions between categories and parents |
| 40-term trial across eight domains | 44 core terms of one domain, so that the relations between them can be checked too |
| World model from Wikidata, OntoLex and others | Kept: Wikidata as the identifier, with WordNet for meanings and "kind of" |
| Trial of the research format on five papers | Not a step; used when a real dispute comes up |
