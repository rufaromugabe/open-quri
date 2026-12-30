"""Keep speech that is already English as the speaker's original audio in every dub.

The check uses only the transcript text, no extra model. Speech recognition is told the
source language, so English speech in a Japanese lecture comes out in Latin letters, usually
without spaces ("helloagain") and sometimes with Japanese fillers (あの, えっと, うん) mixed in.

* A line is English when most of its letters are Latin and those letters split into English
  words, with English function words (the, you, and, ...) among them.
* A Japanese sentence that only contains English terms or names stays Japanese, because most
  of its characters are Japanese.
* Short fragments next to English lines of the same speaker follow that stretch; an isolated
  short line never starts one. A kept stretch must be long enough to be a real English passage.
* When the source language itself uses Latin letters, other languages (Spanish, French, ...)
  must not be taken for English, so the line also needs clearly English words and no sign of
  another language. When the text cannot decide, the line is dubbed as usual.
"""

from __future__ import annotations

import gzip
import json
import math
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

WORD_PENALTY = 14.0
KEEP_FIELD = "keepOriginalAudio"

# Japanese fillers and short acknowledgements that ASR writes inside English speech.
_FILLERS = (
    "えーっと",
    "えーと",
    "えっと",
    "ええと",
    "あのー",
    "あの",
    "うん",
    "えー",
    "ええ",
    "あー",
    "まあ",
    "まぁ",
    "はい",
    "そう",
)
_FILLER_RE = re.compile("|".join(sorted(_FILLERS, key=len, reverse=True)))
_JAPANESE_RE = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uff66-\uff9f]")
_LATIN_RE = re.compile(r"[A-Za-z]")
_LATIN_RUN_RE = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")

# Contractions as ASR writes them without the apostrophe, plus lecture terms.
_EXTRA_WORDS = {
    "youll": 520,
    "youre": 480,
    "thats": 470,
    "dont": 450,
    "cant": 460,
    "wont": 480,
    "im": 450,
    "ive": 470,
    "ill": 470,
    "id": 500,
    "theres": 480,
    "whats": 470,
    "lets": 470,
    "didnt": 470,
    "doesnt": 480,
    "isnt": 490,
    "wasnt": 500,
    "theyre": 480,
    "weve": 500,
    "theyve": 520,
    "youve": 500,
    "couldnt": 510,
    "shouldnt": 520,
    "wouldnt": 520,
    "ok": 430,
    "feedbacks": 560,
}

ENGLISH_FUNCTION_WORDS = frozenset(
    """the a an and or but so if of to in on at for with from by is are was were be been am
    i you he she it we they me him her us them my your his its our their this that these those
    there here what which who how when where why not do does did have has had can could will
    would shall should may might must please thank thanks hello hi yes okay ok um uh yeah""".split()
)
# Function words that point to another Latin-script language.
OTHER_LANGUAGE_WORDS = frozenset(
    """el la los las del una uno unos unas y es son pero porque como muy también tambien hay
    esto esta este estos estas para por con sin sus nuestro nuestra ustedes nosotros hola gracias
    le les une des du et est sont dans pour avec vous nous je il elle ils elles ce cette qui que
    quoi mais ou très tres bien bonjour merci être etre aussi leur ses au aux
    der die das und ist sind nicht ein eine einen dem den zu mit auf für fur auch wir sie ich
    aber oder wie wird werden haben hat
    il lo gli della di che sono anche questo questa noi voi ciao grazie
    o os uma não nao são sao obrigado obrigada você voce""".split()
)
LATIN_SCRIPT_LOCALES = frozenset(
    "en es fr de it pt nl sv da nb no fi pl cs sk sl hr ro hu tr id ms vi tl ca et lv lt".split()
)

ENGLISH = "english"
FRAGMENT = "fragment"
OTHER = "other"


@lru_cache(maxsize=1)
def _words() -> dict[str, int]:
    path = Path(__file__).with_name("english_words.txt.gz")
    words: dict[str, int] = {}
    for row in gzip.decompress(path.read_bytes()).decode("utf-8").splitlines():
        word, _, rank = row.partition(" ")
        if word:
            words[word] = int(rank)
    for word, rank in _EXTRA_WORDS.items():
        words.setdefault(word, rank)
    return words


@lru_cache(maxsize=1)
def _max_word_len() -> int:
    return max(len(w) for w in _words())


def _log_prob(word: str) -> float:
    # wordfreq stores cB: 600 is about one in a billion, each 100 is a factor of ten.
    return math.log(10 ** ((800 - _words()[word]) / 100.0))


def segment_letters(letters: str) -> list[tuple[str, bool]]:
    """Split lowercase Latin letters into English words; unknown pieces are marked False."""
    s = letters.lower()
    n = len(s)
    if not n:
        return []
    words = _words()
    best: list[tuple[float, int, str, bool]] = [(-1e18, 0, "", False)] * (n + 1)
    best[0] = (0.0, 0, "", False)
    for i in range(n):
        base = best[i][0]
        if base <= -1e17:
            continue
        for j in range(i + 1, min(n, i + _max_word_len()) + 1):
            w = s[i:j]
            if w in words and not (len(w) == 1 and w not in ("a", "i")):
                sc = base + _log_prob(w) - WORD_PENALTY
                if sc > best[j][0]:
                    best[j] = (sc, i, w, True)
        sc = base - 14.0
        if sc > best[i + 1][0]:
            best[i + 1] = (sc, i, s[i], False)
    out: list[tuple[str, bool]] = []
    k = n
    while k > 0:
        _, i, w, known = best[k]
        if not known and out and not out[-1][1]:
            out[-1] = (w + out[-1][0], False)
        else:
            out.append((w, known))
        k = i
    out.reverse()
    return out


@dataclass
class LineFeatures:
    latin: int = 0
    japanese: int = 0
    words: list[tuple[str, bool]] = field(default_factory=list)

    @property
    def latin_share(self) -> float:
        total = self.latin + self.japanese
        return self.latin / total if total else 0.0

    @property
    def coverage(self) -> float:
        known = sum(len(w) for w, ok in self.words if ok)
        total = sum(len(w) for w, _ in self.words)
        return known / total if total else 0.0

    @property
    def english_words(self) -> list[str]:
        return [w for w, ok in self.words if ok and (len(w) > 1 or w in ("a", "i"))]

    @property
    def function_words(self) -> int:
        return sum(1 for w in self.english_words if w in ENGLISH_FUNCTION_WORDS)

    @property
    def other_words(self) -> int:
        return sum(1 for w, _ in self.words if w in OTHER_LANGUAGE_WORDS)


def line_features(text: str) -> LineFeatures:
    cleaned = _FILLER_RE.sub(" ", text or "")
    latin = len(_LATIN_RE.findall(cleaned))
    japanese = len(_JAPANESE_RE.findall(cleaned))
    runs = _LATIN_RUN_RE.findall(cleaned)
    # Real spaces split text into word-sized runs; filler gaps alone do not.
    spaced = len(runs) >= 3 and max(len(r) for r in runs) <= 14 and latin / len(runs) <= 9
    words: list[tuple[str, bool]] = []
    known = _words()
    for run in runs:
        low = run.lower().replace("'", "")
        if spaced:
            words.append((low, low in known))
        else:
            words.extend(segment_letters(low))
    return LineFeatures(latin=latin, japanese=japanese, words=words)


def classify_line(text: str, source_locale: str = "ja") -> str:
    """ENGLISH, FRAGMENT (short, may follow an English stretch) or OTHER."""
    f = line_features(text)
    source = (source_locale or "ja").split("-")[0].lower()
    if source == "en":
        return ENGLISH if f.latin else FRAGMENT
    latin_source = source in LATIN_SCRIPT_LOCALES
    if f.latin == 0:
        # Only Japanese or nothing: a tiny leftover can sit inside an English stretch.
        return FRAGMENT if f.japanese <= 3 else OTHER
    if f.latin_share < 0.7:
        return OTHER
    english_like = f.coverage >= 0.75
    if latin_source:
        toks = [w for w, _ in f.words]
        english_hits = sum(1 for w in toks if w in ENGLISH_FUNCTION_WORDS)
        if f.other_words >= max(1, english_hits) or english_hits < 2:
            return OTHER
    strong = (
        english_like
        and f.latin >= 12
        and len(f.english_words) >= 2
        and (f.function_words >= 1 or len(f.english_words) >= 4)
    )
    if strong:
        return ENGLISH
    if f.latin <= 24 and (english_like or f.latin <= 8):
        return FRAGMENT
    return OTHER


@dataclass
class KeptStretch:
    first: int
    last: int
    start: float
    end: float
    speaker: str

    @property
    def lines(self) -> range:
        return range(self.first, self.last + 1)


def _get(line, name):
    return line[name] if isinstance(line, dict) else getattr(line, name)


def find_kept_lines(
    lines: list,
    source_locale: str = "ja",
    *,
    min_stretch_seconds: float = 8.0,
    max_gap_seconds: float = 6.0,
) -> tuple[list[bool], list[KeptStretch]]:
    """Decide for each line whether the original English audio is kept.

    lines: objects or dicts with start, end, speaker and text (str, or dict keyed by locale).
    Returns (kept flag per line, kept stretches).
    """
    n = len(lines)
    texts = []
    for ln in lines:
        text = _get(ln, "text")
        if isinstance(text, dict):
            text = text.get(source_locale, "")
        texts.append(str(text or ""))
    labels = [classify_line(t, source_locale) for t in texts]
    speakers = [str(_get(ln, "speaker") or "") for ln in lines]
    starts = [float(_get(ln, "start")) for ln in lines]
    ends = [float(_get(ln, "end")) for ln in lines]

    def near(a: int, b: int) -> bool:
        lo, hi = min(a, b), max(a, b)
        return starts[hi] - ends[lo] <= max_gap_seconds

    kept = [lab == ENGLISH for lab in labels]
    changed = True
    while changed:
        changed = False
        for i in range(n):
            if kept[i] or labels[i] != FRAGMENT:
                continue
            prev_ok = i > 0 and kept[i - 1] and speakers[i - 1] == speakers[i] and near(i - 1, i)
            next_ok = (
                i + 1 < n and kept[i + 1] and speakers[i + 1] == speakers[i] and near(i, i + 1)
            )
            english_fragment = line_features(texts[i]).latin > 0
            # A short English bit may start or end a stretch; other fragments need English on
            # both sides, so a stray Japanese word at the edge is not pulled in.
            if (prev_ok and next_ok) or (english_fragment and (prev_ok or next_ok)):
                kept[i] = True
                changed = True

    stretches: list[KeptStretch] = []
    i = 0
    while i < n:
        if not kept[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and speakers[j + 1] == speakers[i] and kept[j + 1]:
            j += 1
        stretches.append(KeptStretch(i, j, starts[i], ends[j], speakers[i]))
        i = j + 1

    final: list[KeptStretch] = []
    for st in stretches:
        letters = sum(line_features(texts[k]).latin for k in st.lines)
        if st.end - st.start < min_stretch_seconds or letters < 40:
            for k in st.lines:
                kept[k] = False
            continue
        final.append(st)
    return kept, final


def clock(seconds: float) -> str:
    seconds = max(0, int(round(seconds)))
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def describe_stretches(stretches: list[KeptStretch]) -> str:
    if not stretches:
        return "Original English audio: no English speech found; every line is dubbed."
    rows = [
        f"Original English audio kept in every dub: {len(stretches)} stretch(es). "
        "Please check them:"
    ]
    for st in stretches:
        rows.append(
            f"  {clock(st.start)} - {clock(st.end)}  lines {st.first}-{st.last}  {st.speaker}"
        )
    return "\n".join(rows)


def restore_spacing(text: str) -> str:
    """Put spaces back into English that ASR wrote without spaces; keep every character."""

    def split(m: re.Match) -> str:
        token = m.group(0)
        if len(token) >= 6 and "'" not in token:
            parts = segment_letters(token.lower())
            known = sum(len(w) for w, ok in parts if ok)
            if known >= 0.8 * len(token):
                return " ".join(_restore_case(token, parts))
        return token

    out = re.sub(r"[A-Za-z]+(?:'[A-Za-z]+)?", split, text or "")
    out = re.sub(
        r"(?<=[぀-ヿ㐀-鿿ｦ-ﾟ])(?=[A-Za-z0-9])|(?<=[A-Za-z0-9,.?!])(?=[぀-ヿ㐀-鿿ｦ-ﾟ])", " ", out
    )
    return re.sub(r"\s+", " ", out).strip()


_NON_ENGLISH_SCRIPT_RE = re.compile(r"[぀-ヿ㐀-鿿ｦ-ﾟ　-〿＀-￯]")
_ENGLISH_FILLER_RE = re.compile(r"(?<![A-Za-z0-9'])(?:u+m+|u+h+|hmm+)(?![A-Za-z0-9'])", re.I)


def english_caption(text: str) -> str:
    """English caption of a kept line: the words as spoken, without fillers or Japanese."""
    out = _NON_ENGLISH_SCRIPT_RE.sub(" ", text or "")
    out = _ENGLISH_FILLER_RE.sub(" ", out)
    out = re.sub(r"\s+", " ", out).strip()
    out = re.sub(r"\s+([,.!?;:])", r"\1", out)
    out = re.sub(r",+([,.!?;:])", r"\1", out)
    out = re.sub(r"([.!?])[.,]+", r"\1", out)
    out = re.sub(r"([.!?])(?=[A-Za-z])", r"\1 ", out)
    out = out.strip(" ,;:-")
    if not re.search(r"[A-Za-z0-9]", out):
        return ""
    out = out[0].upper() + out[1:]
    out = re.sub(r"([.!?]\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), out)
    out = re.sub(r"(?<![A-Za-z])i(?![A-Za-z])", "I", out)
    if out[-1] in ",;:":
        out = out[:-1]
    if out[-1] not in ".!?":
        out += "."
    return out


def _restore_case(original: str, parts: list[tuple[str, bool]]) -> list[str]:
    result = []
    k = 0
    for w, _ in parts:
        result.append(original[k : k + len(w)])
        k += len(w)
    return result


def letters_only(text: str) -> str:
    """Letters of a text, for checking that spacing restored the same words."""
    return "".join(ch.lower() for ch in text or "" if ch.isalpha())


def mark_kept_lines(recording_path: Path, kept_indices: list[int] | None) -> None:
    """Mark kept lines in recording.json with keepOriginalAudio: true."""
    if not kept_indices:
        return
    data = json.loads(recording_path.read_text(encoding="utf-8"))
    wanted = set(kept_indices)
    for line in data.get("lines", []):
        if line.get("idx") in wanted:
            line[KEEP_FIELD] = True
    recording_path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
