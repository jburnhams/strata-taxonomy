"""A small checkout of the taxonomies repository for the tests. The content is made up; the shapes are the ones the real
files have, including the awkward ones: prose between entries, a template in a code fence, a bullet with a note before
its colon, a nested list, wrapped lines, a list with CRLF endings and quoted cells, a link to a renamed domain."""

from pathlib import Path

GLOSSARY = """\
# Agents taxonomy: glossary

**In one line**: one entry per concept.

- **Not a field**: this bullet stands under no entry.

```markdown
### template (`template`)

- **Definition**: Not an entry, because it is inside a fence.
```

### steer (`steer`)

- **Definition**: A steer is a message that a harness adds during a run to redirect the agent.
- **Aliases**: nudge, mid-run message
- **Hidden**: steerring
- **Related**: `eval`, `gone`
- **Facet**: `area`
- **Matches**: Only the word is shared with `voice:style`; see also `eval`.
- **Status**: approved
- **History**: 2026-11-26 added. A long note that goes on
  over a second line.

---

## Checking

### eval (`eval`)

- **Definition**: An eval is a repeatable test that scores what an agent does on
  chosen tasks.
- **Status**: candidate
- **Broader**: `steer`

### A heading with no identifier

Prose, not an entry.
"""

FACETS = """\
# Agents taxonomy: facets

### Area (`area`)

- **Question**: Which part of an agent system is it about?
- **Values**: `steer`, `eval`
- **Value notes** (the one-line descriptions):
  - `steer`: redirecting
    a run
  - `eval`: testing
- **Agreement**: kappa 0.86 (3 raters): good.

This paragraph belongs to no field.
"""

SCOPE = """\
# Agents taxonomy: scope

- **Context**: the agents repository.
- **Purpose**: to name the concepts of agent design once, and sort
  every mechanism by three questions.
- **Owner**: Ada.
"""

STYLE = """\
# Voice taxonomy: glossary

### Style (`style`)

- **Definition**: A style is a way of speaking.
- **Matches**: closeMatch `prompts:eval`
- **Status**: deprecated
"""

PICTURES = """\
# Pictures taxonomy: glossary

### eval (`eval`)

- **Definition**: The same word, for another idea.
- **Status**: approved
"""

CONCEPTS = "\r\n".join(
    [
        "id,name,heading,plural,subject_group,aliases,same_as_ids,variant_of",
        "10,milk,glass of milk,,food,drink dairy,,",
        '11,pig face,pig face,pigs,animal,"bacon ""ham""",,12',
        "12,pig,pig,pigs,animal,farm,11,",
        "",
    ]
)

WORDS = """\
id,word,aliases,category,related_confusables,plural,picture_ref,status
boat,boat,,transport,ship,boats,,candidate
ship,ship,,transport,boat,ships,milk,candidate
pig,pig,"hog, swine",animal,,pigs,,approved
"""

MEANINGS = """\
id,part_of_speech,words,definition,topic,kind_of,wikidata
oewn-1-n,noun,thing,what there is,Tops,,
oewn-2-n,noun,animal|beast,a living thing that moves,Tops,oewn-1-n,Q729
oewn-3-n,noun,pig|hog,a farm animal,animal,oewn-2-n,Q787
oewn-4-n,noun,milk,"a white drink, from a cow",food,oewn-1-n,
oewn-5-v,verb,pig,to eat greedily,consumption,,
"""

LINKS = """\
list,id,label,relation,meaning,use,settled_by
picture,10,milk,exact,oewn-4-n,main,all
picture,12,pig,exact,oewn-3-n,main,all
place,Q21,England,exact,oewn-1-n,main,wikidata
word,pig,pig,exact,oewn-3-n,main,all
word,pig,pig,exact,oewn-5-v,also,majority
word,the,the,none,,,not in WordNet
"""

FILES = {
    "domains/agents/facets.md": FACETS,
    "domains/agents/glossary.md": GLOSSARY,
    "domains/pictures/concepts.csv": CONCEPTS,
    "domains/pictures/glossary.md": PICTURES,
    "domains/voice/glossary.md": STYLE,
    "domains/voice/wordlists/picture-words.csv": WORDS,
}
ENTRIES = 11


def write_checkout(root: Path) -> Path:
    # Files the app does not hold, which must be left alone.
    others = {"domains/agents/scope.md": SCOPE, "domains/agents/items-all.csv": "id\n1\n", "README.md": "# Hello\n"}
    for rel, text in {**FILES, **others}.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf8"))
    return root


def write_meanings(root: Path) -> None:
    """What the words and pictures mean (`data/meanings`), for the tests that are about it."""
    folder = root / "data" / "meanings"
    folder.mkdir(parents=True)
    for name, text in {"meanings.csv": MEANINGS, "links.csv": LINKS, "README.md": "# Meanings\n"}.items():
        (folder / name).write_bytes(text.encode("utf8"))


def edit(root: Path, rel: str, old: str, new: str) -> None:
    """Change one place in a file, as a person editing the checkout would."""
    path = root / rel
    text = path.read_bytes().decode("utf8")
    assert text.count(old) == 1, f"{old!r} is in {rel} {text.count(old)} times"
    path.write_bytes(text.replace(old, new).encode("utf8"))
