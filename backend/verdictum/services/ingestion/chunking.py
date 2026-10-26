"""Paragraph-aware, page-local chunking with exact character offsets.

Every chunk satisfies ``chunk.text == page_text[chunk.char_start:chunk.char_end]``. Chunks never cross a page
boundary, never start or end with whitespace, and are at most ``max_chars`` long (default 1200).

Algorithm:

1. Paragraphs are runs of text separated by blank lines. A paragraph that fits ``max_chars`` is an atomic
   unit.
2. A longer paragraph is split at sentence boundaries (:func:`sentence_spans`). A sentence that is still too
   long is split at line breaks, then at whitespace, and only as a last resort at ``max_chars``.
3. Consecutive units are packed greedily into chunks while the chunk stays within ``max_chars``. A chunk
   therefore ends at a paragraph or sentence boundary whenever the text allows it.

Sentence splitting is Hungarian-aware. A period does not end a sentence when:

* it follows an abbreviation (``Kft.``, ``Zrt.``, ``Ptk.``, ``pl.``, ``stb.``, ``dr.``, ``ún.``, …);
* it follows a number or ordinal (``2026. július 14.``, ``3.1. pont``, ``6:155. §``), a Roman numeral or an
  initial;
* the next word starts in lowercase.

Devanagari (Hindi, Marathi):

* the danda and the double danda end a sentence when a letter (of any case), a digit, an opener or a
  currency sign (``₹``) follows (Hindi ends sentences with the danda; older Marathi documents use it too);
* after a period, a caseless letter (Devanagari has no case) counts like an uppercase letter;
* a period after a Devanagari abbreviation (:data:`~verdictum.text.lexicon.DEVA_ABBREVIATIONS`: ``दि.``,
  ``रु.``, ``क्र.``, ``ॲड.``, ``अ.क्र.``, …) or after a single grapheme cluster (an initial, or an unlisted
  one-cluster abbreviation) does not end a sentence, so ``दि. १४.०९.२०२६`` or ``रु. ४,५०,०००/-`` stay
  together. One-cluster Hindi verbs (``है.``, ``था.``, ``दी.``, …;
  :data:`~verdictum.text.lexicon.DEVA_SENTENCE_FINAL_WORDS`) and two-cluster words such as ``आहे.`` do end a
  sentence (Marathi ends sentences with the full stop, and some Hindi text does);
* a hard cut never separates a vowel sign, anusvara, nukta or virama from its letter and never splits a
  conjunct.

Hungarian text has no danda and no caseless letters, so Hungarian splitting is unchanged.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass

from verdictum.text import scripts
from verdictum.text.lexicon import DEVA_ABBREVIATIONS, DEVA_SENTENCE_FINAL_WORDS
from verdictum.text.scripts import VIRAMA, WORD_RE, grapheme_clusters, is_mark

MAX_CHUNK_CHARS = 1200

# Casefolded abbreviations (without the trailing period) that never end a sentence.
ABBREVIATIONS: frozenset[str] = frozenset(
    {
        # company forms
        "kft", "zrt", "nyrt", "bt", "kkt", "rt", "kht", "nonprofit", "ev", "e.v", "inc", "ltd", "co", "corp",
        "gmbh", "ag", "plc", "llc",
        # statutes / legal references
        "ptk", "pp", "btk", "be", "mt", "ket", "ákr", "vht", "inytv", "ctv", "áfa", "tv", "törv", "korm",
        "rend", "r", "sz", "szám", "hrsz", "ssz", "sorsz", "cg", "cgj", "bek", "pont", "alp", "fej", "ek",
        "eh", "kúria", "bh", "bdt", "ebh", "ebd", "gfv", "pfv", "mfv", "kfv", "kgy",
        # addresses
        "u", "krt", "ker", "em", "fszt", "ép", "lph", "pf", "hsz", "fsz", "út",
        # titles and names
        "dr", "prof", "ifj", "id", "özv", "mr", "mrs", "ms", "st",
        # common Hungarian abbreviations
        "pl", "stb", "ún", "ill", "kb", "vö", "ld", "lsd", "ti", "ui", "uo", "ua", "mb", "megb", "vs",
        "szül", "an", "tel", "fax", "db", "max", "min", "ca", "cca", "kül", "ny", "nyilv", "nysz", "iktsz",
        "ügysz", "ikt", "közj", "ügyv", "jogtan", "röv", "ford", "kiad", "évf", "old", "o", "ff", "vál",
        "jan", "febr", "márc", "ápr", "máj", "jún", "júl", "aug", "szept", "okt", "nov", "dec",
        # English
        "no", "nr", "e.g", "i.e", "etc", "vol", "p", "art", "sec", "para", "cf", "al", "approx",
        # Indian English (no Hungarian word ends a sentence with these)
        "nos", "pvt", "adv", "rs", "smt", "shri", "dt",
    }
)  # fmt: skip

_DANDAS = "\N{DEVANAGARI DANDA}\N{DEVANAGARI DOUBLE DANDA}"
_PARAGRAPH_BREAK_RE = re.compile(r"\n[ \t]*\n\s*")
_SENTENCE_END_RE = re.compile(r"[.!?…" + _DANDAS + r"]+[\"”’»)\]]*(?=\s)")
_OPENERS = frozenset("„“\"'«‘([{•–—-*§")
_LEADING_PUNCT = "(\"'„“«‘[{"
_NUMERIC_RE = re.compile(r"\d+(?:[.,:/-]\d+)*")
_ROMAN_RE = re.compile(r"(?=[IVXLCDM])M{0,4}(?:CM|CD|D?C{0,3})(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3})")
_INITIALS_RE = re.compile(r"(?:[^\W\d_]\.)*[^\W\d_]")
_DEVANAGARI_RE = re.compile("[\N{DEVANAGARI SIGN INVERTED CANDRABINDU}-\N{DEVANAGARI LETTER BBA}]")

Span = tuple[int, int]


@dataclass(frozen=True)
class ChunkSpan:
    """A chunk of one page: ``text == page_text[char_start:char_end]``."""

    char_start: int
    char_end: int
    text: str

    @property
    def token_estimate(self) -> int:
        return estimate_tokens(self.text)


def estimate_tokens(text: str) -> int:
    """:func:`verdictum.text.scripts.estimate_tokens`: ``ceil(len / 3)`` for Latin text (Hungarian is
    token-dense, so this is deliberately conservative) plus one token per Devanagari code point."""
    return scripts.estimate_tokens(text)


# --------------------------------------------------------------------------- spans
def _trim(text: str, start: int, end: int) -> Span | None:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return (start, end) if start < end else None


def paragraph_spans(text: str, start: int = 0, end: int | None = None) -> list[Span]:
    """Trimmed spans of the blank-line separated paragraphs of ``text[start:end]``."""
    stop = len(text) if end is None else end
    spans: list[Span] = []
    position = start
    for match in _PARAGRAPH_BREAK_RE.finditer(text, start, stop):
        span = _trim(text, position, match.start())
        if span is not None:
            spans.append(span)
        position = match.end()
    span = _trim(text, position, stop)
    if span is not None:
        spans.append(span)
    return spans


def _token_before(text: str, start: int, position: int) -> str:
    """The whitespace-delimited token that ends right before ``position`` (leading brackets stripped)."""
    index = position
    while index > start and not text[index - 1].isspace():
        index -= 1
    return text[index:position].lstrip(_LEADING_PUNCT)


def _starts_sentence(ch: str) -> bool:
    """Can ``ch`` begin a new sentence after a period? A caseless letter (Devanagari) counts as uppercase."""
    return ch.isupper() or ch.isdigit() or ch in _OPENERS or unicodedata.category(ch) == "Lo"


def _is_devanagari_abbreviation(token: str) -> bool:
    """Does the period after ``token`` belong to a Devanagari abbreviation or initial?

    ``token`` is the whitespace-delimited text that ends at the period. Its last word must end right there.
    Multi-part forms (``अ.क्र``) are compared as a whole, everything else by that last word.
    """
    words = WORD_RE.findall(token)
    if not words or not token.endswith(words[-1]) or not _DEVANAGARI_RE.search(words[-1]):
        return False
    word = words[-1]
    if token in DEVA_ABBREVIATIONS or word in DEVA_ABBREVIATIONS:
        return True
    # "रु.", "दि.", initials: one cluster does not end a sentence, except a one-cluster Hindi verb ("है.")
    return grapheme_clusters(word) == 1 and word not in DEVA_SENTENCE_FINAL_WORDS


def _is_sentence_boundary(text: str, start: int, match: re.Match[str], next_index: int) -> bool:
    following = text[next_index]
    punctuation = match.group().rstrip('"”’»)]')
    if punctuation[-1] in _DANDAS:
        return (
            following.isalpha()
            or following.isdigit()
            or following in _OPENERS
            or unicodedata.category(following) == "Sc"  # a currency sign: "हुआ। ₹ 50,000 …"
        )
    if following.islower():
        return False
    if not _starts_sentence(following):
        return False
    if punctuation[-1] in "!?…":
        return True  # "!" / "?" / "…" end a sentence (unless the next word is lowercase, checked above)
    token = _token_before(text, start, match.start())
    if not token:
        return True
    if _is_devanagari_abbreviation(token):
        return False  # "दि. १४.०९.२०२६", "रु. ४,५०,०००/-", "क्र. ००४५१२", "श्री. रमेश"
    folded = token.casefold()
    if folded in ABBREVIATIONS:
        return False
    if _NUMERIC_RE.fullmatch(token) or _ROMAN_RE.fullmatch(token):
        return False  # "2026. július 14.", "3.1. pont", "XII. kerület"
    return not _INITIALS_RE.fullmatch(token)  # "A.", "s.k.", "e.g."


def sentence_spans(text: str, start: int = 0, end: int | None = None) -> list[Span]:
    """Trimmed sentence spans of ``text[start:end]`` using the Hungarian-aware rules above."""
    stop = len(text) if end is None else end
    spans: list[Span] = []
    sentence_start = start
    for match in _SENTENCE_END_RE.finditer(text, start, stop):
        next_index = match.end()
        while next_index < stop and text[next_index].isspace():
            next_index += 1
        if next_index >= stop:
            break
        if not _is_sentence_boundary(text, start, match, next_index):
            continue
        span = _trim(text, sentence_start, match.end())
        if span is not None:
            spans.append(span)
        sentence_start = next_index
    span = _trim(text, sentence_start, stop)
    if span is not None:
        spans.append(span)
    return spans


def _safe_cut(text: str, start: int, cut: int) -> int:
    """Move a hard cut left so it never separates a base character from its combining marks (accents,
    Devanagari vowel signs, anusvara, nukta, virama) and never splits a conjunct (a letter after a virama)."""
    position = cut
    while position > start + 1 and (is_mark(text[position]) or text[position - 1] == VIRAMA):
        position -= 1
    return position if position > start else cut


def _split_oversized(text: str, start: int, end: int, max_chars: int) -> Iterator[Span]:
    """Split a span without usable sentence boundaries: at line breaks, then whitespace, then hard."""
    position = start
    while end - position > max_chars:
        limit = position + max_chars  # the piece is text[position:cut] with cut <= limit
        cut = text.rfind("\n", position + 1, limit + 1)
        if cut <= position:
            cut = -1
            for index in range(limit, position, -1):
                if index < end and text[index].isspace():
                    cut = index
                    break
        if cut <= position:
            cut = _safe_cut(text, position, limit)
        piece = _trim(text, position, cut)
        if piece is not None:
            yield piece
        position = cut
        while position < end and text[position].isspace():
            position += 1
    tail = _trim(text, position, end)
    if tail is not None:
        yield tail


def atomic_units(text: str, max_chars: int = MAX_CHUNK_CHARS) -> Iterator[Span]:
    """Paragraphs that fit, else sentences, else line/word/hard splits (all within ``max_chars``)."""
    for para_start, para_end in paragraph_spans(text):
        if para_end - para_start <= max_chars:
            yield para_start, para_end
            continue
        for sent_start, sent_end in sentence_spans(text, para_start, para_end):
            if sent_end - sent_start <= max_chars:
                yield sent_start, sent_end
            else:
                yield from _split_oversized(text, sent_start, sent_end, max_chars)


def chunk_page(text: str, *, max_chars: int = MAX_CHUNK_CHARS) -> list[ChunkSpan]:
    """Chunks of one page's (normalised) text, in order. Empty text gives no chunks."""
    if max_chars < 1:
        raise ValueError("max_chars must be positive")
    spans: list[Span] = []
    current: Span | None = None
    for unit_start, unit_end in atomic_units(text, max_chars):
        if current is None:
            current = (unit_start, unit_end)
        elif unit_end - current[0] <= max_chars:
            current = (current[0], unit_end)
        else:
            spans.append(current)
            current = (unit_start, unit_end)
    if current is not None:
        spans.append(current)
    chunks = [ChunkSpan(char_start=s, char_end=e, text=text[s:e]) for s, e in spans]
    for chunk in chunks:  # invariant relied upon by citations and the page viewer
        if chunk.text != text[chunk.char_start : chunk.char_end] or not chunk.text.strip():
            raise AssertionError("chunk offsets do not match the page text")
    return chunks


__all__ = [
    "ABBREVIATIONS",
    "MAX_CHUNK_CHARS",
    "ChunkSpan",
    "atomic_units",
    "chunk_page",
    "estimate_tokens",
    "paragraph_spans",
    "sentence_spans",
]
