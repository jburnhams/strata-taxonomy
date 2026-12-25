# British pronunciations

Every term, list word, concept and name has a modern southern British (RP) pronunciation in IPA, or is said to have none. Nothing is stored per entry: `pronunciation.py` puts it together when asked, word by word, from two published dictionaries pinned by commit and SHA-256 ([sources and licences](../src/taxonomy/pronunciations/NOTICE.md)). Britfone comes first, then misaki's British lexicon.

## The right variant

A spelling said two ways by sense ("lead", "tear", "record") is listed in `src/taxonomy/pronunciations/heteronyms.csv`. For each use of one, in this order:

1. a choice in `choices.csv` for the meaning (a WordNet id);
2. the meaning's part of speech, where only one way has it (single words only);
3. a choice in `choices.csv` for the whole text.

Otherwise none is given, and the answer lists the ways with what each means. A bare ranked word such as "lead" stays like this: it is two words.

Add a row to `choices.csv` to settle a new use, or to correct any word (put the IPA in `variant`).

## Using it

`taxonomy pronunciations fetch` once (again when a pin moves), then `say`, `check --all` and `export FOLDER` (writes `data/pronunciations/` of a taxonomies checkout, only for what that repository already publishes). Apps read the `pronunciation` field on lists, concepts and entries, or `GET /api/v1/pronunciations?text=&meaning=`. Without the fetched files, or with a broken one, the field is null. `fetch` moves the concepts revision on, so apps reload their concept book.

## Not done

Drafts for words neither dictionary has (figures and symbols among them), names of people and places, audio, and replacing the eSpeak IPA in learning-research's ranked words, which sound search still reads.

## Sound search

`/api/v1/words` reads these sounds (falling back to a list's IPA): `sound` and `where`, `rhymes_with`, `starts_like`, `ends_like`; `/api/v1/words/links?word=` gives a word's rhymes and words with the same first or last sound.
