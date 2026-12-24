# Master plan

Status: **proposal**, 2026-12-24, written by Claude at Jonathan's request as an alternative to his own master plan (revision 2, the same day). Nothing here is adopted until he says so. [What changed from revision 2](#compared-with-revision-2) is at the end.

## In short

We have two problems that look like one.

1. **Agents and people need to use the same words.** The glossaries in [taxonomies](https://github.com/jburnhams/taxonomies) solve this. They work, and they stay as they are.
2. **The apps need to know what words and pictures mean.** Flashtap has to know that a cow is an animal, that "mice" is the plural of "mouse", and that this drawing shows a *blue* table. Today that knowledge is typed by hand in several places, and nothing joins it up.

The plan is to build the missing piece of the second problem: **one small store of concepts and words**, kept in this app and exported as files. Most of the rest already exists. We already have a way to describe a scene, a way to draw it, a picture library and a skill graph.

**Start with one scene and the questions a child could be asked about it.** Add to the store only what a real question needs.

## What already exists

Read in the code on 2026-12-24. This is the main reason the plan is small.

| Piece | Where | What it does now |
|---|---|---|
| Words for our own work | `taxonomies`, 940 terms in eight domains | Agreed by a tested process, read by agents and validators |
| What pictures show | `taxonomies` `domains/pictures/concepts.csv` | 921 rows; 38 are variants of another row, such as a glass or a carton of milk |
| Words for children | `taxonomies` `domains/learning/wordlists/` | 192 picture words with plural and pronunciation; 278 spelling words with sound and spelling |
| Pictures | strata-etch | Concepts, looks, drawing briefs, tappable regions, variants such as "cut: whole, sliced" |
| **Scenes** | strata-python `scene.py`, drawn by strata-react's `PictureScene` | Things with stable ids, position, colour, state (whole, broken) and an optional Etch picture; a ruler that reads true; replay of what the learner moved |
| **Questions about a scene** | strata-python `maths/_mixed_scene.py` | Picks things by kind, size, colour, facing, action or class, and counts them |
| What a child should learn | learning-research `curriculum/` | Skills with prerequisites, and which words each programme teaches |
| Rounds, attempts, mastery | Flashtap | Templates, answer checking, learner evidence |
| All vocabularies in one database | this app | Import, search, exact export |

### What is missing

- **A word and its meaning are not joined.** The spelling list has "mouse", "key", "bridge" and "kite" as bare words. The picture list has "mouse (animal)" and "key (lock)". Nothing says these are the same, or that "table" in the spelling list means furniture.
- **Kinds of thing are typed by hand.** A question can count "the animals" only because somebody wrote `class: animal` on each object in that picture.
- **The same names are kept in several lists.** Of the 26 kinds of object `scene.py` can draw, 12 have no entry of the same name in the picture list (apple, ball, box and cup among them).
- **A picture does not say what it shows.** When a scene uses an Etch picture, strata-react draws that picture and ignores the scene's own `colour` and `state`. A scene could say "blue, broken" over a drawing of a brown, whole table, and nothing would notice.

## Taxonomy, ontology or graph?

**A glossary for our own words, and a very small ontology for the world.** They are different records with different rules.

| | Term (exists) | Concept (new) |
|---|---|---|
| Example | "steer", "facet", "skill" | table (furniture), milk, blue, walk |
| Answers | Which word do we use, and what counts? | What is it, what is it called, what is it a kind of? |
| Belongs to | One domain, because the same word can mean different things in different work | No domain. A cow is the same cow in a phonics round and a science lesson |
| Agreed by | Rounds with independent raters | A reviewed link to an outside source, plus checks |

So **domain is a real boundary for terms and not one for concepts**. That is why it has felt both necessary and wrong.

It is a graph in the sense that records point at each other. Database tables hold that well at our size. A graph database or a logic reasoner earns its place when there is a question tables cannot answer, and we do not have one yet.

## The new records

Five, and no more until a question needs one.

| Record | Holds | Example |
|---|---|---|
| **Concept** | id, short gloss, whether it is a thing, a substance, a property or an action | milk: substance |
| **Word** | spelling (British), part of speech, forms, sounds | "mouse", plural "mice" |
| **Sense** | a word that means a concept, and whether it is the word we prefer | "table" means the furniture; a second sense means rows and columns |
| **Relation** | one concept to another; only `kind of` to begin with | cow is a kind of animal |
| **Anchor** | the matching record in Wikidata or WordNet, how close the match is, who checked it and when | the furniture is Wikidata Q14748 |

Rules:

1. **A relation needs a user.** `kind of` is in because counting "the animals" needs it, and so does choosing a wrong answer that is fair. `part of`, `made of` and others wait for a question that needs them.
2. **Anchors help; they do not decide.** An outside source suggests names, meanings and parents. A person or a checked process accepts each one. Wikidata, for example, says an MCP server is a kind of web service, which is wrong for one running on your own machine.
3. **Existing ids are kept.** Picture rows and word-list rows keep theirs, so nothing that uses them breaks.
4. **Usually true is not true here.** Most tables have four legs. That may guide a drawing, but may never mark an answer.
5. **Every record says whether it is a candidate or approved**, as terms do now.

### The milk question

"Glass of milk" was never a concept. It is four things that already have homes:

| Part | Record |
|---|---|
| the stuff | concept: milk (a substance) |
| "milk", with no plural in ordinary use, "some milk" and not "a milk" | word |
| shown in a glass, a carton or a bottle | variants of the picture, in Etch |
| *this* glass of milk, half full, on the table | a thing in a scene |

## The rule for questions

**A question may be asked only if the learner can work out the answer from what they are given.** This is the best idea in revision 2, and it should apply to every generated question.

Three lists are kept apart:

- **True**: what the scene says is so.
- **Shown**: what the finished drawing really makes visible.
- **Told**: what the words or the voice said.

The answer is worked out from *shown* and *told* only. If that gives no answer, or more answers than the question allows, the question is not asked.

*Shown* cannot simply be copied from *true*, because of the gap found above. So each Etch picture has to record what it depicts (its concept, colour and state), agreed when the picture is approved.

## The first scene

A child walks past two tables. One is brown and whole. One is blue with a broken leg. In a second picture the blue one is mended, and it is still the same table.

I tried it against today's code (strata-python `e48d05f`):

| Question | Works today? | What it needs |
|---|---|---|
| The scene itself: two tables, brown and blue, whole and broken, and a child | Yes, it is accepted | A drawing of a table: there is none in `scene.py`, and no furniture table in the picture list |
| "Tap the brown table" | Yes, the right one is picked | |
| "Which table is broken?" | No: "a picture cannot show 'state'" | Allow `state` in a question |
| "Which table is made of wood?" | No: a thing has no material | **Must be refused.** Both are wood, and paint may hide it. Add `material` so that it can be refused for the right reason |
| "Which table is broken?" after the repair | No | **Must be refused**, or answered "neither" if the question offers that |
| "Tell me which table you mean" | No | Accept any description that fits only one: "the blue table", "the broken table" |
| "Did they walk past or stop?" | No: there is no drawing of a person walking | **Must be refused** for a single still picture. Later: strata-react's `SceneStage`, which acts out events |
| "Read the word *walked*" | Not from this scene | The word's sounds and ending, and what the learner has been taught |

Measuring a line with a ruler was in revision 2's list. It is already built (`ruler.py` and strata-react's `RulerBoard`), so it is not needed here.

## Who owns what

| Owner | Holds |
|---|---|
| **taxonomies** | The method, the glossaries and the published files. Agents in the cloud can only read files, so this stays |
| **strata-taxonomy** (here) | The concept and word store, search across everything, imports from outside sources, the export |
| **strata-python** and **strata-react** | The scene, how it is drawn, and the check that a question can be answered |
| **strata-etch** | Pictures and what each one shows |
| **learning-research** | What should be learnt, in what order, and which programme teaches which word |
| **Flashtap** | The questions, the learner's attempts and what they show |

A glossary defines words such as "picture region" and then points at the code that implements it. It does not describe the shape of the data a second time.

### What the database is for

- **Outside data stays in it.** We may load thousands of senses to search through. Only the reviewed few hundred are exported. That is the limited export Jonathan asked for.
- **Reviewed concepts are exported as CSV files** to a new `domains/world/` folder in taxonomies, beside today's lists. The app already reads and writes lists like these exactly.
- **Files stay the master copy at first**, as they are today. Editing moves into the app once it can take requests from agents that cannot reach it.
- **Each source keeps its licence with every row.** taxonomies and Flashtap are public. Open English WordNet is CC BY 4.0 (read). Wikidata is CC0 and Wiktionary data, which Kaikki repackages, is CC BY-SA *(unchecked: confirm before any import)*.

## Steps

Each step is useful if we stop after it.

### 1. One scene, end to end

- Add the five records here, with about a dozen concepts: table, chair, child, person, furniture, wood, brown, blue, broken, whole, walk, mouse.
- Get Etch to draw a table in two colours and two states, each recording what it shows.
- Add `state` and `material` to scenes, and the check that a question can be answered.
- Generate the questions in the table above.

**Done when** every question asked has exactly the answers it should, the three that must be refused are refused, and Jonathan agrees that the drawings show what they claim.

**Stop if** the store adds nothing the scene could not have carried by itself. Then we keep the question check and drop the store.

### 2. Join the lists we have

- Link the 192 picture words, 278 spelling words and 883 picture concepts (921 rows without the 38 variants) to concepts. 43 words are in both word lists already.
- Replace the typed `class` with `kind of`, and the 26 drawn kinds with concepts.

**Done when** plurals, categories and names live in one place, and Flashtap's lists are generated from it with no unexplained change.

### 3. Anchor to outside sources

- Suggest a Wikidata match for each picture concept, and review them. A first look found a candidate for 738 of the 883 through their emoji, some of them wrong.
- Record how many are right, wrong and missing before using any parent from them.

**Done when** we know the error rate. If fewer than about 90% of a checked sample are right, every match needs a person or a second independent check.

### 4. Grow by what lessons need

Add concepts in the order that unblocks questions, not in the order a source lists them. Actions and before-and-after stories come here, using `SceneStage`.

## The glossaries, alongside

Small, and none of it waits for the steps above.

1. **Record how repeated words relate.** 21 labels appear in more than one domain. For 10 I found no note saying whether the meanings match: content, direction, estimation, exploration, framing, governance, judgement, operations, request and skill. Add one line for each to the `map.md` files.
2. **Split "our proposal".** It mixes two questions: have we adopted it, and has it been tested? Something can be adopted and untested. This is the best finding of the research ontology pilot.
3. **Use the research ontology only for disputed claims.** When sources disagree about something that decides a design, record the claim, the evidence each way and what would change our mind. Ordinary reading notes stay in Markdown. Try it on the next real dispute, not on papers chosen to test it.

## Not doing

- A graph database, OWL reasoning or a full upper ontology such as DOLCE.
- Importing a whole dictionary into the exported files.
- Rewriting the glossaries, or moving the 940 terms into the new records.
- Encoding five papers twice to test a format.
- Free-text questions. Wording comes from templates until the check has proved itself.

## Decisions for Jonathan

1. **Is a concept separate from a term, with no domain?** I recommend yes. Everything else follows from it.
2. **Does the store live here, exported to `domains/world/`?** I recommend yes. The other choice is to grow Etch's concept table, which would tie words with no picture to a picture service.
3. **Is step 1 the right first test?** It touches four repositories, which is the point: it shows whether the pieces really join.

## Compared with revision 2

| Revision 2 | Here | Why |
|---|---|---|
| Two separate systems | Kept | |
| Five kinds of record with different lifetimes | Kept, but most already have a home | The scene, drawing and learner records are already built |
| Every question must be answerable | Kept, and made the rule for all of them | |
| The next decision is a trial of the research format on five papers | The first step is one scene; the format is only for disputes | It costs a lot, and the pilot's benchmark and eval findings were already in the visual glossary and voice's `map.md` |
| 40-term editorial trial | Dropped; the 10 unexplained repeats are fixed instead | They are known gaps |
| Thirty subjects and ten scenes | One scene, then more | The first scene already shows four gaps |
| No home named for the shared part | Named: this app | |
| A long list of sources for each domain | Wikidata and WordNet first | Each source needs a licence check, a match and a review, so it should answer a real need |

Two corrections to what I told Jonathan earlier the same day. "Item" does have a note, so the unexplained repeats are 10, not 11. And I said that scenes should extend Etch's picture brief. That was before I had read strata-python. The scene model is already there, and Etch's part is to supply the drawings.
