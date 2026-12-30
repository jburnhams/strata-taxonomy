"""Words by how they sound, how they are spelt and how hard they are: what a teaching app asks of the word lists.

One answer per written word, put together from every word list that has it. Its sounds are the dictionaries'
(pronunciation.py), or a list's own IPA where they have none or cannot choose. Lists differ in habit (a list's /æ/ is another's /a/), so both are read into one set of sounds before being compared. Levels
are each list's own and are not the same scale, so they are filtered with the list named.

Everything is read and worked out on each request: the lists are a few thousand rows."""
# ruff: noqa: RUF001, RUF003 - IPA letters, such as ɑ and ɡ, are the point here

import re
import threading
from typing import NamedTuple

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload
from strata_python.contracts import ApiModel, Page

from taxonomy import pronunciation, senses
from taxonomy.grammar import fold
from taxonomy.models import Entry, File, Use
from taxonomy.wordlists import PICKED, list_name

# Longest first, so that "tʃ" is one sound and not two.
VOWELS = (
    *("aʊ", "aɪ", "eɪ", "ɔɪ", "əʊ", "ɪə", "eə", "ʊə", "iː", "ɑː", "ɔː", "uː", "ɜː"),
    *("a", "e", "i", "o", "u", "ɪ", "ʊ", "ɒ", "ʌ", "ə"),
)
CONSONANTS = (
    *("tʃ", "dʒ", "p", "b", "t", "d", "k", "ɡ", "f", "v", "θ", "ð", "s", "z", "ʃ", "ʒ", "h"),
    *("m", "n", "ŋ", "l", "r", "w", "j"),
)
_SOUND = re.compile("|".join(sorted(VOWELS + CONSONANTS, key=len, reverse=True)))
# Other ways of writing the same sound: the lists' two habits, and what a keyboard has for some IPA letters.
_SAME = (("æ", "a"), ("ɛə", "eə"), ("ɛ", "e"), ("ɹ", "r"), ("g", "ɡ"))
_TYPED = {"sh": "ʃ", "ch": "tʃ", "zh": "ʒ", "ng": "ŋ"}
AMERICAN = "american-words"  # not words for learners: it says which of the others are American
LEVELLED = {"picture-words": "tier", "key-concepts": "level"}  # the column each list grades its words by
WHERE = ("any", "start", "middle", "end")


class Sounds(NamedTuple):
    """A word's sounds in order, and the index of the vowel its rhyme starts at (None where the list does not say
    which syllable is stressed)."""

    sounds: tuple[str, ...]
    rhyme_from: int | None


def _plain(ipa: str) -> str:
    for old, new in _SAME:
        ipa = ipa.replace(old, new)
    return ipa


def read_sounds(ipa: str, syllables: int | None = None) -> Sounds:
    """The sounds of a word or phrase written in IPA. A rhyme runs from the stressed vowel (the last stress of a phrase);
    a word of one syllable needs no mark."""
    text = _plain(ipa.strip().strip("/"))
    head, mark, tail = text.rpartition("ˈ")
    found: list[str] = []
    stressed: int | None = None
    for part in (head, tail):
        if mark and part is tail:
            stressed = len(found)
        for word in part.split():
            here = _SOUND.findall(word.replace("ˌ", ""))
            # The "happy" vowel, which one list writes i and the other ɪ.
            if here and here[-1] == "i":
                here[-1] = "ɪ"
            found += here
    vowels = [i for i, s in enumerate(found) if s in VOWELS]
    if stressed is not None:
        start = next((i for i in vowels if i >= stressed), None)
    else:
        start = vowels[0] if vowels and (syllables == 1 or len(vowels) == 1) else None
    return Sounds(tuple(found), start)


def asked_sounds(text: str) -> tuple[str, ...]:
    """The sounds a caller asks for, in IPA or with sh, ch, zh and ng typed as letters. Anything else is refused rather
    than answered with nothing."""
    plain = _plain(text.strip().strip("/").lower())
    for typed, ipa in _TYPED.items():
        plain = plain.replace(typed, ipa)
    plain = plain.replace(" ", "").replace("ˈ", "")
    found = tuple(_SOUND.findall(plain))
    if not found or "".join(found) != plain:
        raise ValueError(f"{text!r} is not sounds in IPA. The sounds are: {' '.join(VOWELS + CONSONANTS)}.")
    return found


def _has(sounds: tuple[str, ...], wanted: tuple[str, ...], where: str) -> bool:
    n, last = len(wanted), len(sounds) - len(wanted)
    at = [i for i in range(last + 1) if sounds[i : i + n] == wanted]
    if where == "start":
        return 0 in at
    if where == "end":
        return last in at
    if where == "middle":
        return any(0 < i < last for i in at)
    return bool(at)


class OnList(ApiModel):
    """The word on one list: `fields` is its row there."""

    list: str
    id: str
    fields: dict[str, str]


class Word(ApiModel):
    """`sounds` are IPA, one item a sound. `rhyme` is from the stressed vowel on, and None where no list says which
    syllable is stressed. `spellings` are letters=sound pairs where a list gives them."""

    word: str
    ipa: str | None
    sounds: list[str]
    rhyme: str | None
    syllables: int | None
    spellings: list[str]
    british: str | None  # set where this word is American: the word to show a British learner instead
    pictured: bool
    lists: list[OnList]


def _number(value: str | None) -> float | None:
    try:
        return float(value) if value else None
    except ValueError:
        return None


def _spellings(rows: list[OnList]) -> list[str]:
    found: list[str] = []
    for r in rows:
        found += r.fields.get("correspondences", "").split()
        if r.fields.get("spelling") and r.fields.get("sound"):
            found.append(f"{r.fields['spelling']}={r.fields['sound'].strip('/')}")
    return list(dict.fromkeys(found))


def _all(db: Session) -> list[tuple[Word, Sounds]]:
    """Every word, built once for each state of the files and the dictionaries: building takes seconds. The answers
    are shared between requests, so nothing may change them. Everything `_build` reads from the database (entries and
    their meanings' uses) is written only when a file is read in (`checkout`), so the files' hashes cover it."""
    files = db.execute(select(File.path, File.sha256, File.revision).order_by(File.path))
    key = (str(db.connection().engine.url), pronunciation.stamp(), *(f"{p} {h} {r}" for p, h, r in files))
    with _BUILDING:  # routes run in a thread pool: one builds, the others wait for it
        if (held := _BUILT.get(key)) is None:
            _BUILT.clear()  # only the current state is worth keeping
            held = _BUILT[key] = _build(db)
    return held


_BUILDING = threading.Lock()
_BUILT: dict[tuple[str, ...], list[tuple[Word, Sounds]]] = {}


def _build(db: Session) -> list[tuple[Word, Sounds]]:
    q = select(Entry).where(Entry.kind.in_(("word", "picture")))
    entries = db.scalars(q.options(selectinload(Entry.fields), selectinload(Entry.names), selectinload(Entry.file)))
    held: dict[str, list[tuple[Entry, OnList]]] = {}
    pictures: set[str] = set()
    pictured_keys: set[str] = set()
    british: dict[str, str | None] = {}
    for e in sorted(entries, key=lambda e: (list_name(e.file), e.position)):
        if e.kind == "picture":
            pictured_keys.add(e.key)
            pictures |= {e.folded, *(n.folded for n in e.names if n.kind != "keyword")}
        else:
            row = OnList(list=list_name(e.file), id=e.key, fields={f.name: f.value for f in e.fields})
            if row.list == AMERICAN:
                british[e.folded] = row.fields.get("british")
            else:
                held.setdefault(e.folded, []).append((e, row))
    # A picture by another name has the word's meaning exactly (data/meanings).
    meant: dict[str, set[str]] = {}
    pictured_meanings: set[str] = set()
    for u in db.scalars(select(Use).where(Use.meaning != "", Use.source.in_(("word", "picture")))):
        if u.source == "word" and u.use == "main":
            meant.setdefault(fold(u.key), set()).add(u.meaning)
        elif u.source == "picture" and u.relation == "exact" and u.key in pictured_keys:
            pictured_meanings.add(u.meaning)

    said = pronunciation.sayer()
    uses = senses.uses_of(db)
    out: list[tuple[Word, Sounds]] = []
    for folded, hits in held.items():
        rows = [r for _, r in hits]
        # A list with stress marks knows the rhyme of a longer word, so its spelling of the sounds is preferred.
        ipas = sorted((r.fields["ipa"] for r in rows if r.fields.get("ipa")), key=lambda x: "ˈ" not in x)
        meaning = next((m for e, _ in hits if (m := senses.main_meaning(e, uses))), "")
        if from_dictionary := said(hits[0][0].label, meaning):
            ipas = [from_dictionary, *ipas]
        counts = [int(n) for r in rows if (n := r.fields.get("syllables", "")).isdigit()]
        syllables = counts[0] if counts else None
        sounds = read_sounds(ipas[0], syllables) if ipas else Sounds((), None)
        word = Word(
            word=hits[0][0].label,
            ipa=ipas[0].strip("/") if ipas else None,
            sounds=list(sounds.sounds),
            rhyme=None if sounds.rhyme_from is None else "".join(sounds.sounds[sounds.rhyme_from :]),
            syllables=syllables,
            spellings=_spellings(rows),
            british=british.get(folded),
            pictured=any(r.fields.get(PICKED) for r in rows)
            or folded in pictures
            or bool(meant.get(folded, set()) & pictured_meanings),
            lists=rows,
        )
        out.append((word, sounds))
    return out


def _rank(word: Word) -> tuple[float, str]:
    """Commonest first, by the ranked words' order; then those not ranked, by letter."""
    ranks = [n for r in word.lists if (n := _number(r.fields.get("rank"))) is not None]
    return (min(ranks, default=float("inf")), fold(word.word))


def search(
    db: Session,
    *,
    sound: str = "",
    where: str = "any",
    rhymes_with: str = "",
    starts_like: str = "",
    ends_like: str = "",
    spelling: str = "",
    syllables: int | None = None,
    listed: str | None = None,
    level: int | None = None,
    phase: str | None = None,
    max_age: float | None = None,
    pictured: bool | None = None,
    american: bool = False,
    after: str | None = None,
    limit: int = 50,
) -> Page[Word]:
    """Words that meet every condition given, commonest first. American words are left out unless asked for.
    `after` is the `next` of the page before."""
    if where not in WHERE:
        raise ValueError(f"where is one of {', '.join(WHERE)}, not {where!r}.")
    if level is not None and listed not in LEVELLED:
        raise ValueError(f"Each list grades words its own way: name one with level, of {', '.join(LEVELLED)}.")
    wanted = asked_sounds(sound) if sound.strip() else ()
    letters = spelling.strip().lower()
    everything = _all(db)
    names = sorted({r.list for w, _ in everything for r in w.lists})
    if listed is not None and listed not in names:
        raise KeyError(f"There is no word list called {listed}. There are: {', '.join(names) or 'none'}.")

    def named(text: str) -> Word:
        other = next((w for w, _ in everything if fold(w.word) == fold(text)), None)
        if other is None:
            raise KeyError(f"{text!r} is on no word list here, so its sounds are not known.")
        if not other.sounds:
            raise ValueError(f"No list or dictionary gives the sounds of {other.word!r}.")
        return other

    first = named(starts_like).sounds[0] if starts_like.strip() else None
    last = named(ends_like).sounds[-1] if ends_like.strip() else None
    like = {fold(t) for t in (starts_like, ends_like, rhymes_with) if t.strip()}  # a word is not like itself
    rhyme = None
    if rhymes_with.strip():
        other = named(rhymes_with)
        if other.rhyme is None:
            raise ValueError(f"No list says which syllable of {other.word!r} is stressed, so its rhyme is not known.")
        rhyme = other.rhyme

    def keep(word: Word, sounds: Sounds) -> bool:
        if wanted and not _has(sounds.sounds, wanted, where):
            return False
        if like and fold(word.word) in like:
            return False
        if rhyme is not None and word.rhyme != rhyme:
            return False
        if first is not None and word.sounds[:1] != [first]:
            return False
        if last is not None and word.sounds[-1:] != [last]:
            return False
        if letters and not any(s.split("=")[0] == letters for s in word.spellings):
            return False
        if syllables is not None and word.syllables != syllables:
            return False
        if pictured is not None and word.pictured != pictured:
            return False
        if word.british and not american:
            return False
        rows = [r for r in word.lists if listed is None or r.list == listed]
        if not rows:
            return False
        if level is not None and listed is not None:
            graded = [_number(r.fields.get(LEVELLED[listed])) for r in rows]
            if not any(n is not None and n <= level for n in graded):
                return False
        if phase is not None and not any(r.fields.get("phase") == phase for r in word.lists):
            return False
        if max_age is not None:
            ages = [n for r in word.lists if (n := _number(r.fields.get("aoa_years"))) is not None]
            if not ages or min(ages) > max_age:
                return False
        return True

    found = sorted((w for w, s in everything if keep(w, s)), key=_rank)
    if after is not None and not after.isdigit():
        raise ValueError("after is the `next` of the page before.")
    start = int(after or 0)
    end = start + limit
    return Page(items=found[start:end], next=str(end) if end < len(found) else None, total=len(found))


class Links(ApiModel):
    """The words that sound like one word, commonest first. `rhymes` is empty where its stress is not known."""

    word: str
    sounds: list[str]
    rhymes: list[str]
    same_start: list[str]
    same_end: list[str]


def links(
    db: Session, word: str, *, pictured: bool | None = None, max_age: float | None = None, limit: int = 20
) -> Links:
    """Worked out when asked, from the words' sounds: nothing about them is stored."""

    def like(rhymes_with: str = "", starts_like: str = "", ends_like: str = "") -> list[str]:
        page = search(
            db,
            rhymes_with=rhymes_with,
            starts_like=starts_like,
            ends_like=ends_like,
            pictured=pictured,
            max_age=max_age,
            limit=limit,
        )
        return [w.word for w in page.items]

    this = next((w for w, _ in _all(db) if fold(w.word) == fold(word)), None)
    if this is None:
        raise KeyError(f"{word!r} is on no word list here, so its sounds are not known.")
    return Links(
        word=this.word,
        sounds=this.sounds,
        rhymes=like(rhymes_with=word) if this.rhyme else [],
        same_start=like(starts_like=word) if this.sounds else [],
        same_end=like(ends_like=word) if this.sounds else [],
    )
