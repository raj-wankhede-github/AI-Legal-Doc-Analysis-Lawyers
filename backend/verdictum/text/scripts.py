"""Script-aware text helpers for Latin (Hungarian, English) and Devanagari (Hindi, Marathi) text.

* :data:`WORD_RE` is the one word pattern for tokenising, everywhere. ``\\w`` alone splits a Devanagari word
  at every vowel sign and virama, because those are combining marks, not word characters. On Hungarian and
  English text (NFC) both patterns give the same tokens.
* :func:`normalize_query` applies the query-relevant steps of ingestion's ``normalize_text`` (NFC, invisible
  code points removed), so a typed or pasted query compares like the stored text.
* :func:`fold_search` (search keys, also as SQL ``translate()`` arguments) and :func:`fold_match` (quote
  verification, highlights) fold spelling variants that look the same to a reader: Devanagari digits, the
  nukta, chandrabindu and the three NFC-composed nukta letters. Stored text is never folded.
* :func:`grapheme_clusters`, :func:`deva_fragmentation`, :func:`script_counts`, :func:`dominant_script` and
  :func:`devanagari_share` measure text for language detection and for broken PDF text layers.
* :func:`estimate_tokens` is the conservative token estimate used by chunking and the AI context.

The module source is kept ASCII-only (combining and invisible characters would not be visible in an editor):
special characters are built with :func:`chr` or written as ``\\N{...}``.
"""

from __future__ import annotations

import math
import re
import unicodedata
from typing import Final, Literal


def _span(first: int, last: int) -> str:
    """A regex character-class range ``first-last`` (code points)."""
    return chr(first) + "-" + chr(last)


def _chars(*codepoints: int) -> str:
    return "".join(chr(cp) for cp in codepoints)


# Word characters: \w plus combining diacritics (U+0300-U+036F), the Devanagari block without the danda and
# the double danda (U+0964/U+0965, sentence punctuation), Devanagari Extended (U+A8E0-U+A8FF) and the Vedic
# Extensions (U+1CD0-U+1CFF).
WORD_RE: Final[re.Pattern[str]] = re.compile(
    "[\\w"
    + _span(0x0300, 0x036F)
    + _span(0x0900, 0x0963)
    + _span(0x0966, 0x097F)
    + _span(0xA8E0, 0xA8FF)
    + _span(0x1CD0, 0x1CFF)
    + "]+"
)
# Zero-width characters, BOM, LRM/RLM/ALM and bidi embeddings, overrides and isolates (written as code points
# on purpose). Ingestion removes them from page text, and queries lose them too (anti-spoofing).
INVISIBLE_CODEPOINTS: Final[tuple[int, ...]] = (
    0x200B, 0x200C, 0x200D, 0x200E, 0x200F, 0x2060, 0xFEFF, 0x061C,  # zero-width, LRM/RLM, BOM, ALM
    0x202A, 0x202B, 0x202C, 0x202D, 0x202E,  # bidi embeddings / overrides
    0x2066, 0x2067, 0x2068, 0x2069,  # bidi isolates
)  # fmt: skip
_INVISIBLE: Final = dict.fromkeys(INVISIBLE_CODEPOINTS, None)

VIRAMA: Final = "\N{DEVANAGARI SIGN VIRAMA}"  # halant: joins the next consonant into a conjunct
NUKTA: Final = "\N{DEVANAGARI SIGN NUKTA}"
# ZWNJ / ZWJ: normally removed before this point (normalize_text, normalize_query).
_JOINERS: Final = frozenset({"\N{ZERO WIDTH NON-JOINER}", "\N{ZERO WIDTH JOINER}"})
_MARK_CATEGORIES: Final = frozenset({"Mn", "Mc", "Me"})
# Devanagari letters and signs (no digits, no danda, no abbreviation sign U+0970).
_DEVA_LETTER_RE: Final = re.compile(
    "[" + _span(0x0900, 0x0963) + _span(0x0971, 0x097F) + _span(0xA8E0, 0xA8FF) + "]"
)

# Fragmented text layer (D10): share of one-cluster "words" above which a page counts as broken.
DEVA_FRAGMENTATION_THRESHOLD: Final[float] = 0.2
DEVA_FRAGMENTATION_MIN_TOKENS: Final[int] = 20

# Search folding as SQL translate() arguments: Devanagari digits -> ASCII digits, danda and double danda ->
# space, chandrabindu -> anusvara, the NFC-composed nukta letters U+0929/U+0931/U+0934 -> their base letters.
# The nukta (U+093C) is last and has no counterpart in SEARCH_FOLD_TO, so translate() deletes it. NFC
# decomposes the other nukta letters (U+0958-U+095F are composition exclusions), so deleting the nukta folds
# them as well.
SEARCH_FOLD_FROM: Final[str] = _chars(
    *range(0x0966, 0x0970), 0x0964, 0x0965, 0x0901, 0x0929, 0x0931, 0x0934, 0x093C
)
SEARCH_FOLD_TO: Final[str] = "0123456789  " + _chars(0x0902, 0x0928, 0x0930, 0x0933)
_SEARCH_FOLD: Final = str.maketrans(
    SEARCH_FOLD_FROM[: len(SEARCH_FOLD_TO)], SEARCH_FOLD_TO, SEARCH_FOLD_FROM[len(SEARCH_FOLD_TO) :]
)


def _is_devanagari(ch: str) -> bool:
    cp = ord(ch)
    return 0x0900 <= cp <= 0x097F or 0xA8E0 <= cp <= 0xA8FF or 0x1CD0 <= cp <= 0x1CFF


def _is_latin_letter(ch: str) -> bool:
    cp = ord(ch)
    return ch.isalpha() and (cp < 0x0250 or 0x1E00 <= cp <= 0x1EFF)


def is_mark(ch: str) -> bool:
    """True for combining marks (``Mn``/``Mc``/``Me``): matras, anusvara, virama, nukta, accents."""
    return unicodedata.category(ch) in _MARK_CATEGORIES


def normalize_query(text: str) -> str:
    """NFC plus removal of :data:`INVISIBLE_CODEPOINTS` (the order ``normalize_text`` uses for page text)."""
    return unicodedata.normalize("NFC", text).translate(_INVISIBLE)


def tokens(text: str) -> list[tuple[str, int, int]]:
    """Raw :data:`WORD_RE` tokens with ``[start, end)`` offsets into ``text`` (no casefolding, no folding)."""
    return [(match.group(), match.start(), match.end()) for match in WORD_RE.finditer(text)]


def grapheme_clusters(token: str) -> int:
    """Number of grapheme clusters (akshara) in ``token``.

    A cluster is a base character followed by combining marks; a virama (optionally followed by ZWJ/ZWNJ)
    joins the next letter into the same cluster, so a conjunct (KA + VIRAMA + SSA, U+0915 U+094D U+0937)
    counts once.
    """
    count = 0
    after_virama = False
    for ch in token:
        if count and (is_mark(ch) or ch in _JOINERS):
            if ch == VIRAMA:
                after_virama = True
            elif ch not in _JOINERS:
                after_virama = False
            continue
        if count and after_virama and ch.isalpha():
            after_virama = False
            continue
        count += 1
        after_virama = False
    return count


def _letter_counts(text: str) -> tuple[int, int, int]:
    """(Latin letters, Devanagari letters, all letters). Marks are not letters."""
    latin = deva = total = 0
    for ch in text:
        if not ch.isalpha():
            continue
        total += 1
        if _is_latin_letter(ch):
            latin += 1
        elif _is_devanagari(ch):
            deva += 1
    return latin, deva, total


def script_counts(text: str) -> tuple[int, int]:
    """(Latin letters, Devanagari letters) in ``text``."""
    latin, deva, _ = _letter_counts(text)
    return latin, deva


def dominant_script(text: str, *, min_letters: int = 200) -> Literal["latin", "deva"] | None:
    """The script with more letters, or ``None`` when Latin and Devanagari letters together are too few."""
    latin, deva = script_counts(text)
    if latin + deva < min_letters:
        return None
    return "deva" if deva > latin else "latin"


def devanagari_share(text: str) -> float:
    """Devanagari letters / all letters (0.0 when the text has no letters)."""
    _, deva, total = _letter_counts(text)
    return deva / total if total else 0.0


def deva_fragmentation(text: str) -> float | None:
    """Share of broken Devanagari "words" in ``text``, or ``None`` below 20 Devanagari tokens.

    A token (a :data:`WORD_RE` token with a Devanagari letter or sign) is a fragment when it starts with a
    combining mark (a vowel sign, virama or nukta cannot begin a word), or when it is a single grapheme
    cluster that is not a real one-cluster word (:data:`verdictum.text.lexicon.DEVA_SHORT_WORDS`). PDFium
    returns such fragments for Devanagari PDFs printed from Chrome (spaces inside words).
    """
    from verdictum.text.lexicon import DEVA_SHORT_WORDS  # lexicon imports this module

    words = [match.group() for match in WORD_RE.finditer(text) if _DEVA_LETTER_RE.search(match.group())]
    if len(words) < DEVA_FRAGMENTATION_MIN_TOKENS:
        return None
    fragments = sum(
        1
        for word in words
        if is_mark(word[0]) or (word not in DEVA_SHORT_WORDS and grapheme_clusters(word) == 1)
    )
    return fragments / len(words)


def fold_search(text: str) -> str:
    """Search key folding: exactly SQL ``translate(text, FROM, TO)`` with the two constants above."""
    return text.translate(_SEARCH_FOLD)


# fold_match: the nukta is removed, chandrabindu becomes anusvara, the nukta letters their base letters, and
# every decimal digit except ASCII 0-9 its ASCII value (for str patterns ``\d`` is exactly the Unicode ``Nd``
# category). A fixed pattern and a fixed table: fold_match keeps no per-character state, whatever text (for
# example a model-written quote) it is given.
_MATCH_VARIANTS: Final[dict[str, str]] = {
    NUKTA: "",
    chr(0x0901): chr(0x0902),
    chr(0x0929): chr(0x0928),
    chr(0x0931): chr(0x0930),
    chr(0x0934): chr(0x0933),
}
_MATCH_FOLD_RE: Final = re.compile("[^\\D0-9]|[" + "".join(_MATCH_VARIANTS) + "]")


def _fold_match_char(match: re.Match[str]) -> str:
    char = match.group()
    variant = _MATCH_VARIANTS.get(char)
    return variant if variant is not None else str(unicodedata.decimal(char))


def fold_match(text: str) -> str:
    """Verification key folding: every ``Nd`` digit to ASCII, nukta removed, chandrabindu to anusvara and the
    nukta letters U+0929/U+0931/U+0934 to U+0928/U+0930/U+0933. Hungarian text is returned unchanged."""
    return _MATCH_FOLD_RE.sub(_fold_match_char, text)


def sql_unicode_literal(value: str) -> str:
    """A PostgreSQL ``U&'...'`` literal for ``value``: ASCII letters, digits and spaces as they are, every
    other character as a ``\\XXXX`` escape (the literal never contains a quote or a backslash of its own)."""
    parts: list[str] = []
    for ch in value:
        if ch.isascii() and (ch.isalnum() or ch == " "):
            parts.append(ch)
        elif ord(ch) <= 0xFFFF:
            parts.append(f"\\{ord(ch):04X}")
        else:
            parts.append(f"\\+{ord(ch):06X}")
    return "U&'" + "".join(parts) + "'"


def estimate_tokens(text: str) -> int:
    """``ceil(non-Devanagari characters / 3) + Devanagari code points``.

    For text without Devanagari this is today's ``ceil(len / 3)``. One token per Devanagari code point is
    deliberately conservative until it is calibrated with the token-counting API.
    """
    if not text:
        return 0
    deva = sum(1 for ch in text if _is_devanagari(ch))
    return math.ceil((len(text) - deva) / 3) + deva


__all__ = [
    "DEVA_FRAGMENTATION_MIN_TOKENS",
    "DEVA_FRAGMENTATION_THRESHOLD",
    "INVISIBLE_CODEPOINTS",
    "NUKTA",
    "SEARCH_FOLD_FROM",
    "SEARCH_FOLD_TO",
    "VIRAMA",
    "WORD_RE",
    "deva_fragmentation",
    "devanagari_share",
    "dominant_script",
    "estimate_tokens",
    "fold_match",
    "fold_search",
    "grapheme_clusters",
    "is_mark",
    "normalize_query",
    "script_counts",
    "sql_unicode_literal",
    "tokens",
]
