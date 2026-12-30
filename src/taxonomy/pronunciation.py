"""How a word, term or name is said in modern southern British English (RP), in IPA.

    taxonomy pronunciations fetch            download the pinned dictionaries into the app's home
    taxonomy pronunciations say "lead pencil"
    taxonomy pronunciations check            what of ours has no pronunciation, or an undecided one
    taxonomy pronunciations export FOLDER    write data/pronunciations/ of a taxonomies checkout

Nothing is stored per entry. A phrase is put together from its words, each from the first of: our own choice for that
text or meaning, Britfone, misaki's British lexicon. Both are pinned by commit and SHA-256, like the outside sources.

A spelling said two ways by sense ("lead", "tear", "record") is in `pronunciations/heteronyms.csv`, and which way each
use of it means is in `pronunciations/choices.csv`. Where neither a choice nor the meaning's part of speech settles it,
no pronunciation is given: a wrong variant is worse than none."""
# ruff: noqa: RUF001 - IPA letters are the point here

import csv
import hashlib
import io
import json
import logging
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload
from strata_python.contracts import ApiModel
from strata_python.files import write_bytes_atomic
from strata_python.http import Http

from taxonomy import outside, senses
from taxonomy.grammar import fold
from taxonomy.models import Concept, Entry, File

DATA = Path(__file__).parent / "pronunciations"
BRITFONE = outside.Source(
    "britfone-1062be1",
    "Britfone (MIT)",
    "1062be1",
    f"{outside.RAW}/JoseLlarena/Britfone/1062be14adc96c358f2087ac5449d72130c7a6f4/britfone.main.3.0.1.csv",
    "59f197e98520856d1cc88e380beb54e4314d8712efc4d588b6778819c502d920",
    lambda _: (),
)
_MISAKI = f"{outside.RAW}/hexgrad/misaki/fba1236595f2d2bf21d414ba6e57d25256afada3/misaki/data"
GOLD = outside.Source(
    "misaki-gold-fba1236",
    "misaki (Apache 2.0)",
    "fba1236",
    f"{_MISAKI}/gb_gold.json",
    "29e62f4b60261c88f7f3c2c7811ca3825978948090b72d2b27d565b729282f71",
    lambda _: (),
)
SILVER = outside.Source(
    "misaki-silver-fba1236",
    "misaki (Apache 2.0)",
    "fba1236",
    f"{_MISAKI}/gb_silver.json",
    "48131e2d92ccc41655f4543e87e0f938e71463eb5a54be7f0693bb712ebb6bce",
    lambda _: (),
)
SOURCES = (BRITFONE, GOLD, SILVER)

# One notation for every source, the one the word lists and the sound search use (words.py): /a/, /e/, /r/.
_BRITFONE = (("ɛə", "eə"), ("ɛ", "e"), ("æ", "a"), ("ɐ", "ʌ"), ("ɹ", "r"), ("g", "ɡ"))
# misaki writes some diphthongs and affricates as one letter.
_MISAKI_LETTERS = (
    *(("A", "eɪ"), ("I", "aɪ"), ("W", "aʊ"), ("Y", "ɔɪ"), ("Q", "əʊ"), ("ʤ", "dʒ"), ("ʧ", "tʃ"), ("ᵊ", "ə")),
    *(("ɛː", "eə"), ("ɛ", "e"), ("ɹ", "r")),
)
# Consonant clusters that may begin an English syllable: the stress mark goes before the whole onset.
_ONSETS = frozenset(
    [
        "p",
        "b",
        "t",
        "d",
        "k",
        "ɡ",
        "f",
        "v",
        "θ",
        "ð",
        "s",
        "z",
        "ʃ",
        "ʒ",
        "h",
        "m",
        "n",
        "l",
        "r",
        "w",
        "j",
        "tʃ",
        "dʒ",
        "pl",
        "pr",
        "pj",
        "bl",
        "br",
        "bj",
        "tr",
        "tw",
        "tj",
        "dr",
        "dw",
        "dj",
        "kl",
        "kr",
        "kw",
        "kj",
        "ɡl",
        "ɡr",
        "ɡw",
        "fl",
        "fr",
        "fj",
        "vj",
        "θr",
        "θw",
        "ʃr",
        "sp",
        "st",
        "sk",
        "sm",
        "sn",
        "sl",
        "sw",
        "sj",
        "sf",
        "mj",
        "nj",
        "lj",
        "hj",
        "spl",
        "spr",
        "spj",
        "str",
        "stj",
        "skr",
        "skw",
        "skj",
    ]
)
_PHONE = re.compile("tʃ|dʒ|.")
_CONSONANTS = frozenset(
    [
        "p",
        "b",
        "t",
        "d",
        "k",
        "ɡ",
        "f",
        "v",
        "θ",
        "ð",
        "s",
        "z",
        "ʃ",
        "ʒ",
        "h",
        "m",
        "n",
        "ŋ",
        "l",
        "r",
        "w",
        "j",
        "tʃ",
        "dʒ",
    ]
)
_LOG = logging.getLogger(__name__)
# Figures and signs are read aloud, and the words around them do not say them.
_SPOKEN = re.compile(r"[\d+&@#%=*/<>£$€°]")
_WORD = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*['’]?")


def _place_stress(ipa: str) -> str:
    """Both dictionaries mark stress before the vowel; dictionaries for readers mark it before the syllable."""
    phones: list[str] = _PHONE.findall(ipa)
    for i in range(len(phones)):
        if phones[i] in "ˈˌ":
            start = i
            while start and phones[start - 1] in _CONSONANTS and "".join(phones[start - 1 : i]) in _ONSETS:
                start -= 1
            phones.insert(start, phones.pop(i))
    return "".join(phones)


def normalise(ipa: str, *, misaki: bool = False) -> str:
    for old, new in _MISAKI_LETTERS if misaki else _BRITFONE:
        ipa = ipa.replace(old, new)
    return _place_stress(ipa.replace(" ", ""))


@dataclass(frozen=True)
class Variant:
    ipa: str
    pos: frozenset[str]  # of WordNet's noun, verb, adjective, adverb
    gloss: str


def _rows(name: str) -> list[dict[str, str]]:
    with (DATA / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


@lru_cache(maxsize=1)
def heteronyms() -> dict[str, dict[str, Variant]]:
    """word -> variant key -> how it is said."""
    out: dict[str, dict[str, Variant]] = {}
    for r in _rows("heteronyms.csv"):
        out.setdefault(r["word"], {})[r["variant"]] = Variant(r["ipa"], frozenset(r["pos"].split()), r["gloss"])
    return out


@lru_cache(maxsize=1)
def choices() -> dict[tuple[str, str], str]:
    """(folded text or meaning id, word) -> variant key, or the IPA itself for a word we correct."""
    return {(fold(r["for"]), r["word"]): r["variant"] for r in _rows("choices.csv")}


class Dictionaries:
    def __init__(self, folder: Path) -> None:
        paths = [folder / s.name for s in SOURCES]
        if not all(p.exists() for p in paths):
            raise ValueError("The dictionaries are not here yet. On the server, run: taxonomy pronunciations fetch")
        self.britfone: dict[str, str] = {}
        for line in paths[0].read_text(encoding="utf-8").splitlines():
            word, _, ipa = line.partition(",")
            # The first reading of a word is its usual one; WORD(2) and on are weak or less common forms.
            self.britfone.setdefault(re.sub(r"\(\d+\)$", "", word.strip()).lower(), ipa.strip())
        self.misaki: dict[str, str] = {}
        for path in (paths[2], paths[1]):  # gold over silver
            for word, said in json.loads(path.read_text(encoding="utf-8")).items():
                if value := said if isinstance(said, str) else said.get("DEFAULT"):
                    self.misaki[word] = value

    def get(self, word: str) -> tuple[str, str] | None:
        """(IPA, source)."""
        low = word.lower()
        if found := self.britfone.get(low):
            return normalise(found), "britfone"
        if found := self.misaki.get(word) or self.misaki.get(low) or self.misaki.get(low.capitalize()):
            return normalise(found, misaki=True), "misaki"
        return None


@lru_cache(maxsize=1)
def _load(folder: Path, _changed: tuple[int, ...]) -> Dictionaries:
    return Dictionaries(folder)


def dictionaries() -> Dictionaries | None:
    """None where they have not been fetched: a server without them answers everything else as before."""
    folder = outside.folder()
    paths = [folder / s.name for s in SOURCES]
    try:
        # The size too: Windows' clock ticks slowly enough for a file written twice at once to keep its time.
        return _load(folder, tuple(n for s in [p.stat() for p in paths] for n in (s.st_mtime_ns, s.st_size)))
    except (OSError, ValueError) as e:
        # Pronunciations are an extra: a missing or broken file must not stop the records being read or written.
        if not isinstance(e, FileNotFoundError):
            _LOG.warning("The pronunciation dictionaries cannot be read: %s", e)
        return None


def stamp() -> str:
    """Changes when an answer could: our two files, and whether the dictionaries are here."""
    ours = b"".join((DATA / n).read_bytes() for n in ("heteronyms.csv", "choices.csv"))
    pins = " ".join(s.name for s in SOURCES)
    return f"{hashlib.sha256(ours).hexdigest()[:12]} {pins} {dictionaries() is not None}"


def fetch(sources: Sequence[outside.Source] = SOURCES, http: Http | None = None) -> None:
    outside.fetch(sources, http)


Status = Literal["said", "ambiguous", "missing"]


class Variation(ApiModel):
    ipa: str
    gloss: str


class SaidWord(ApiModel):
    """`source` is `ours`, `britfone` or `misaki`. An ambiguous word has no `ipa`, and `variants` says what it can be."""

    word: str
    ipa: str | None
    source: str | None
    variants: list[Variation]


class Said(ApiModel):
    """`ipa` is there only when every word of the text has one."""

    text: str
    status: Status
    ipa: str | None
    words: list[SaidWord]


def _word(word: str, keys: Sequence[str], pos: str | None, d: Dictionaries) -> SaidWord:
    low = word.lower().replace("’", "'")
    ways = heteronyms().get(low)
    meant, text = (choices().get((fold(k), low)) if k else None for k in keys)
    # A choice for the meaning, then the meaning's part of speech where only one way has it, then a choice for the text.
    chosen = meant
    if ways:
        if chosen is None and pos:
            fitting = [k for k, v in ways.items() if pos in v.pos]
            chosen = fitting[0] if len(fitting) == 1 else None
        chosen = chosen or text
        if chosen in ways:
            return SaidWord(word=word, ipa=ways[chosen].ipa, source="ours", variants=[])
        if chosen is None:
            variants = [Variation(ipa=v.ipa, gloss=v.gloss) for v in ways.values()]
            return SaidWord(word=word, ipa=None, source=None, variants=variants)
    if chosen := chosen or text:
        return SaidWord(word=word, ipa=chosen, source="ours", variants=[])
    found = d.get(word.replace("’", "'"))
    return SaidWord(word=word, ipa=found[0] if found else None, source=found[1] if found else None, variants=[])


def say(text: str, *, meaning: str = "", pos: str | None = None, d: Dictionaries | None = None) -> Said:
    """`meaning` is a WordNet id, and `pos` the part of speech of the text where it is one word. A choice made for the
    meaning comes first, then one made for the text."""
    d = d or dictionaries()
    if d is None:
        raise ValueError("The dictionaries are not here yet. On the server, run: taxonomy pronunciations fetch")
    found: list[str] = _WORD.findall(text)
    said = [_word(w, (meaning, text), pos if len(found) == 1 else None, d) for w in found]
    # Figures and symbols have no words to say: they are missing, not silently left out.
    whole = bool(said) and not _SPOKEN.search(text)
    if whole and all(w.ipa for w in said):
        return Said(text=text, status="said", ipa=" ".join(w.ipa or "" for w in said), words=said)
    status: Status = "ambiguous" if any(w.variants for w in said) else "missing"
    return Said(text=text, status=status, ipa=None, words=said)


def part_of_speech(meaning: str) -> str | None:
    """A WordNet id ends in its part of speech."""
    part = meaning.rsplit("-", 1)[-1]
    return {"n": "noun", "v": "verb", "a": "adjective", "s": "adjective", "r": "adverb"}.get(part)


def sayer() -> Callable[[str, str], str | None]:
    """For answers that carry a pronunciation beside each name: (text, meaning id) -> IPA, or None."""
    d = dictionaries()

    def one(text: str, meaning: str = "") -> str | None:
        if d is None:
            return None
        return say(text, meaning=meaning, pos=part_of_speech(meaning), d=d).ipa

    return one


def held(db: Session, *, public: bool = False) -> list[tuple[str, str]]:
    """Every (text, meaning id) of ours to be said: terms, list words, concepts and their other names. The meaning is
    "" where none is settled.

    `public` keeps to what the repository already publishes, for an export into it: exported files, and the concepts
    and names those files gave. Words kept here only, and what apps added, stay out."""
    uses = senses.uses_of(db)
    out: dict[tuple[str, str], None] = {}
    q_entries = select(Entry).where(Entry.kind != "facet").order_by(Entry.id)
    if public:
        q_entries = q_entries.join(File).where(File.exported)
    for e in db.scalars(q_entries.options(selectinload(Entry.fields), selectinload(Entry.names))):
        meaning = senses.main_meaning(e, uses)
        # A search keyword ("gold" for a medal) is not a name of the thing, so it takes no meaning from it.
        for text in (e.label, *(n.text for n in e.names if n.kind != "keyword")):
            out[text, meaning] = None
    q = select(Concept).where(Concept.merged_into.is_(None)).options(selectinload(Concept.names))
    if public:
        q = q.where(Concept.catalogue != "")
    for c in db.scalars(q.order_by(Concept.id)):
        for text in (c.name, *(n.text for n in c.names if n.filed or not public)):
            out[text, c.meaning] = None
    return list(out)


def gaps(db: Session) -> list[Said]:
    """Those of ours with no pronunciation."""
    d = dictionaries()
    all_said = (say(t, meaning=m, pos=part_of_speech(m), d=d) for t, m in held(db))
    return [s for s in all_said if s.status != "said"]


def export(folder: Path, texts: Sequence[tuple[str, str]]) -> int:
    """data/pronunciations/: one row for each (text, meaning) we hold that has a pronunciation, with the notices its
    sources' licences ask for."""
    rows: set[tuple[str, str, str]] = set()
    d = dictionaries()
    for text, meaning in texts:
        if said := say(text, meaning=meaning, pos=part_of_speech(meaning), d=d).ipa:
            rows.add((text, meaning, said))
    lines = [("text", "meaning", "ipa"), *sorted(rows)]
    out = folder / "data" / "pronunciations"
    out.mkdir(parents=True, exist_ok=True)
    table = io.StringIO()
    csv.writer(table, lineterminator="\n").writerows(lines)
    write_bytes_atomic(out / "pronunciations.csv", table.getvalue().encode("utf-8"))
    write_bytes_atomic(out / "NOTICE.md", (DATA / "NOTICE.md").read_bytes())
    return len(rows)
