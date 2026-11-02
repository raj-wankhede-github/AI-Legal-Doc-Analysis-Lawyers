"""Text helpers shared by the demo generators (analysis, Q&A and drafting).

They import nothing from :mod:`verdictum.ai.demo.analysis`, :mod:`~verdictum.ai.demo.qa` or
:mod:`~verdictum.ai.demo.drafting`, so a change to one generator cannot break the others through them:

* :func:`legal_profile`, the firm's legal profile from ``DemoContext.extras``;
* sentence splitting (:func:`sentence_spans`, :func:`split_sentences`): Hungarian-aware, abbreviation and date
  safe; ``profile="in"`` also ends a sentence at the danda and knows English and Devanagari abbreviations;
* verbatim matching and display text (:func:`find_verbatim`, :func:`window_span`, :func:`shorten`);
* India keyword terms (:func:`term_key`, :func:`term_counts`, :func:`term_keys`): English, Hindi and Marathi
  stopwords, Devanagari words stemmed, Devanagari digits read as ASCII digits, a small glossary across the
  three languages.
"""

from __future__ import annotations

import re
from collections import Counter
from functools import lru_cache

from verdictum.ai.provider import DemoContext
from verdictum.ai.verification import normalize_for_match
from verdictum.text.lexicon import (
    DEVA_ABBREVIATIONS,
    DEVA_SENTENCE_FINAL_WORDS,
    DEVA_STOPWORDS,
    deva_stem,
)
from verdictum.text.scripts import WORD_RE, fold_match, grapheme_clusters

INDIA_PROFILE = "in"
SHORT_LINE_CHARS = 50


def legal_profile(ctx: DemoContext) -> str:
    """The firm's legal profile from ``extras`` (design Appendix C); calls without it are Hungarian."""
    return INDIA_PROFILE if ctx.extras.get("legal_profile") == INDIA_PROFILE else "hu"


# =========================================================================== sentences and quotes
_QUOTE_CHARS = "„“”‟«»‹›‚‘’‛′″`´'\""
_DASH_CHARS = "-‐‑‒–—―−⁃"
_QUOTE_CLASS = "[" + re.escape(_QUOTE_CHARS) + "]"
_DASH_CLASS = "[" + re.escape(_DASH_CHARS) + "]"
_SENTENCE_BOUNDARY_RE = re.compile(r"[.!?…][\"'”’»)\]]*\s+")
_TOKEN_BEFORE_RE = re.compile(r"([\w./§-]+)$")
_NUMERIC_TOKEN_RE = re.compile(r"^[\d./§-]+$")
_ABBREVIATIONS = frozenset(
    {
        "dr", "ifj", "id", "özv", "prof", "kb", "ill", "stb", "pl", "vö", "ld", "lásd", "ún", "sz", "szám",
        "u", "krt", "tv", "törv", "korm", "rend", "ptk", "pp", "mt", "btk", "kft", "zrt", "nyrt", "bt",
        "kkt", "rt", "kht", "hrsz", "cg", "cgj", "db", "max", "min", "ca", "vs", "jan", "febr", "márc",
        "ápr", "máj", "jún", "júl", "aug", "szept", "okt", "nov", "dec", "tel", "ker", "em", "fszt", "ny",
        "nyilv", "mell", "pt", "bek", "a", "b", "c", "d",
    }
)  # fmt: skip


def _previous_token(text: str, index: int) -> str:
    """The token ending right before ``text[index]`` (e.g. ``"Ptk"`` for ``"... Ptk."`` at the dot)."""
    match = _TOKEN_BEFORE_RE.search(text, 0, index)
    return match.group(1) if match else ""


def _ends_with_abbreviation_or_number(text: str, dot_index: int) -> bool:
    token = _previous_token(text, dot_index)
    if not token:
        return False
    if _NUMERIC_TOKEN_RE.fullmatch(token):
        return True  # ordinals and dates: "2026.", "3.1.", "14."
    bare = token.rsplit(".", 1)[-1] if "." in token else token
    return bare.casefold() in _ABBREVIATIONS or (len(bare) == 1 and bare.isupper())


def _starts_sentence(char: str) -> bool:
    return char.isupper() or char.isdigit() or char in "„\"'(«[•–-"


# India profile (English, Hindi, Marathi): the danda ends a sentence too, a sentence may start with a
# Devanagari letter (Devanagari has no capitals), and the abbreviations are English and Devanagari ones.
_IN_SENTENCE_BOUNDARY_RE = re.compile(r"[.!?…।॥][\"'”’»)\]]*\s+")
_IN_LINE_END_CHARS = "!?…:।॥"
_WORD_CLASS = WORD_RE.pattern[1:-2]  # the character class of WORD_RE ("[...]+" without the brackets)
_IN_TOKEN_BEFORE_RE = re.compile("([" + _WORD_CLASS + "./§-]+)$")
_DEVA_LETTER_RE = re.compile("[ऄ-हक़-ॡॲ-ॿ]")
DEVA_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
"""Devanagari digits to ASCII digits, one character for one (offsets stay valid)."""
_EN_ABBREVIATIONS = frozenset(
    {
        "mr", "mrs", "ms", "dr", "adv", "advs", "no", "nos", "ltd", "pvt", "co", "s", "ss", "sec", "secs",
        "u", "r", "rs", "smt", "shri", "sh", "st", "rd", "vs", "v", "viz", "e.g", "i.e", "etc", "art", "arts",
        "cl", "o", "ref", "sub", "encl", "dt", "govt", "jr", "sr", "inc", "corp", "bros", "nr", "opp",
        "approx", "ch", "pp", "para", "paras", "hon", "ld", "w.e.f", "a.d", "kg", "mm",
    }
)  # fmt: skip


def is_devanagari_word(token: str) -> bool:
    return _DEVA_LETTER_RE.search(token) is not None


def _in_starts_sentence(char: str) -> bool:
    return _starts_sentence(char) or _DEVA_LETTER_RE.match(char) is not None or char in "“‘"


def _in_ends_with_abbreviation_or_number(text: str, dot_index: int) -> bool:
    """India profile: the period at ``dot_index`` ends no sentence (abbreviation, initial, list number)."""
    match = _IN_TOKEN_BEFORE_RE.search(text, 0, dot_index)
    token = match.group(1) if match else ""
    if not token:
        return False
    if _NUMERIC_TOKEN_RE.fullmatch(token):
        # "1." / "१२." number a list; a date ("17.08.2026.") or a longer number ends the sentence.
        core = token.strip(".")
        return "." not in core and len(core) <= 3
    bare = token.rsplit(".", 1)[-1] if "." in token else token
    if is_devanagari_word(bare):
        return (
            bare in DEVA_ABBREVIATIONS
            or token in DEVA_ABBREVIATIONS
            or (grapheme_clusters(bare) == 1 and bare not in DEVA_SENTENCE_FINAL_WORDS)
        )
    return (
        token.casefold() in _EN_ABBREVIATIONS
        or bare.casefold() in _EN_ABBREVIATIONS
        or (len(bare) == 1 and bare.isupper())
    )


def _line_spans(text: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    start = 0
    for index, char in enumerate(text):
        if char == "\n":
            spans.append((start, index))
            start = index + 1
    spans.append((start, len(text)))
    return spans


def _block_spans(text: str, *, india: bool = False) -> list[tuple[int, int]]:
    """Split ``text`` into blocks at blank lines, headings/short lines and line-final sentence ends.

    A line break is a block boundary only if the next line starts like a sentence (upper case / digit /
    quote; for ``india`` also a Devanagari letter) — wrapped PDF lines that continue in lower case always
    stay together.
    """
    starts_sentence = _in_starts_sentence if india else _starts_sentence
    abbreviated = _in_ends_with_abbreviation_or_number if india else _ends_with_abbreviation_or_number
    line_end_chars = _IN_LINE_END_CHARS if india else "!?…:"
    lines = _line_spans(text)
    blocks: list[tuple[int, int]] = []
    current: tuple[int, int] | None = None
    for position, (start, end) in enumerate(lines):
        content = text[start:end].strip()
        if not content:
            if current is not None:
                blocks.append(current)
                current = None
            continue
        current = (current[0], end) if current is not None else (start, end)
        following = next(
            (text[s:e].strip() for s, e in lines[position + 1 :] if text[s:e].strip()),
            "",
        )
        if not following or not starts_sentence(following[0]):
            continue
        last = content[-1]
        line_ends_sentence = last in line_end_chars or (
            last == "." and not abbreviated(text, start + len(text[start:end].rstrip()) - 1)
        )
        if line_ends_sentence or len(content) < SHORT_LINE_CHARS:
            blocks.append(current)
            current = None
    if current is not None:
        blocks.append(current)
    return blocks


def sentence_spans(text: str, *, profile: str = "hu") -> list[tuple[int, int]]:
    """``(start, end)`` offsets of the sentences of ``text`` (Hungarian-aware, abbreviation/date safe).

    ``profile="in"``: English, Hindi and Marathi text — the danda ends a sentence, a Devanagari letter may
    start one, and English and Devanagari abbreviations (``Mr.``, ``No.``, ``दि.``, ``रु.``) do not end one.
    """
    india = profile == INDIA_PROFILE
    boundary_re = _IN_SENTENCE_BOUNDARY_RE if india else _SENTENCE_BOUNDARY_RE
    starts_sentence = _in_starts_sentence if india else _starts_sentence
    abbreviated = _in_ends_with_abbreviation_or_number if india else _ends_with_abbreviation_or_number
    spans: list[tuple[int, int]] = []
    for block_start, block_end in _block_spans(text, india=india):
        start = block_start
        for match in boundary_re.finditer(text, block_start, block_end):
            punct = match.start()
            next_start = match.end()
            if next_start >= block_end:
                break
            if not starts_sentence(text[next_start]):
                continue
            if text[punct] == "." and abbreviated(text, punct):
                continue
            spans.append((start, punct + len(match.group(0).rstrip())))
            start = next_start
        spans.append((start, block_end))
    result: list[tuple[int, int]] = []
    for start, end in spans:
        while start < end and text[start].isspace():
            start += 1
        while end > start and text[end - 1].isspace():
            end -= 1
        if end > start:
            result.append((start, end))
    return result


def split_sentences(text: str, *, profile: str = "hu") -> list[str]:
    return [text[start:end] for start, end in sentence_spans(text, profile=profile)]


def window_span(
    text: str, start: int, end: int, focus_start: int, focus_end: int, limit: int
) -> tuple[int, int]:
    """A sub-span of ``text[start:end]`` of at most ``limit`` chars around ``[focus_start, focus_end)``,
    cut at word boundaries."""
    if end - start <= limit:
        return start, end
    centre = (focus_start + focus_end) // 2
    lo = max(start, centre - limit // 2)
    hi = min(end, lo + limit)
    lo = max(start, hi - limit)
    if lo > start:
        space = text.find(" ", lo, hi)
        if space != -1:
            lo = space + 1
    if hi < end:
        space = text.rfind(" ", lo, hi)
        if space > lo:
            hi = space
    return lo, hi


def shorten(text: str, limit: int) -> str:
    """Collapse whitespace and cut at a word boundary with an ellipsis (for display text, never quotes)."""
    value = " ".join(text.split())
    if len(value) <= limit:
        return value
    cut = value.rfind(" ", 0, limit - 1)
    return value[: cut if cut > limit // 2 else limit - 1].rstrip(" ,;:") + "…"


def _char_pattern(char: str) -> str:
    if char in _QUOTE_CHARS:
        return _QUOTE_CLASS
    if char in _DASH_CHARS:
        return _DASH_CLASS
    return re.escape(char)


@lru_cache(maxsize=2048)
def _quote_patterns(quote: str) -> tuple[re.Pattern[str], re.Pattern[str]] | None:
    tokens = quote.split()
    if not tokens:
        return None
    body = r"\s+".join("".join(_char_pattern(char) for char in token) for token in tokens)
    return re.compile(body), re.compile(body, re.IGNORECASE)


def find_verbatim(text: str, quote: str) -> str | None:
    """The exact substring of ``text`` that ``quote`` denotes (whitespace, quote and dash characters may
    differ), or ``None``. Falls back to ``quote`` itself when only the normalised forms match (e.g. NFKC)."""
    if not quote.strip():
        return None
    if quote in text:
        return quote
    patterns = _quote_patterns(quote)
    if patterns is not None:
        for pattern in patterns:
            match = pattern.search(text)
            if match:
                return match.group(0)
    if normalize_for_match(quote) in normalize_for_match(text):
        return quote
    return None


# =========================================================================== India keyword terms
# Keyword matching for India-profile text (English, Hindi, Marathi), used by the generic heuristics, the demo
# Q&A and the demo drafting: WORD_RE words (``\w`` alone splits a Devanagari word at every vowel sign),
# stopwords of the three languages, Devanagari digits read as ASCII digits.
IN_STOPWORDS: frozenset[str] = DEVA_STOPWORDS | frozenset(
    {
        "the", "and", "for", "with", "that", "this", "from", "are", "was", "were", "what", "when", "which",
        "who", "whom", "whose", "how", "why", "does", "did", "has", "have", "had", "been", "being", "there",
        "their", "they", "them", "its", "his", "her", "him", "any", "all", "not", "but", "into", "upon",
        "only", "also", "such", "said", "say", "says", "about", "under", "where", "will", "shall", "would",
        "should",
        "may", "can", "could", "our", "your", "you", "per", "than", "then", "other", "after", "before",
        "क्या", "कब", "कहाँ", "कहां", "कौन", "क्यों", "कैसे", "कितना", "कितनी", "किस", "किसने", "गई", "गए",
        "काय", "कधी", "कुठे", "कोठे", "कोण", "कसे", "किती", "कोणी", "कोणते", "कोणत्या", "म्हटले", "आली", "आले",
    }
)  # fmt: skip
"""Words that never count as keywords (English, Hindi and Marathi function and question words)."""
TERM_STEM_LENGTH = 6
DEVA_TERM_CLUSTERS = 3
# A few legal words of the demo case in English, Hindi and Marathi: a question or guidance in one language
# finds a passage in another (the real model reads all three). Every word maps to the first one of its group.
TERM_GLOSSARY: tuple[tuple[str, ...], ...] = (
    ("cheque", "चेक", "धनादेश"),
    ("notice", "नोटिस", "नोटीस", "नोटिशी", "नोटिशीत"),
    ("reply", "उत्तर", "जवाब"),
    ("cash", "रोख", "नकद"),
    ("security", "सुरक्षा"),
    ("receipt", "पावती", "रसीद"),
    ("received", "receive", "मिळाली", "मिळाले", "प्राप्त"),
    ("amount", "रक्कम", "रकमे", "रकमेची", "राशि"),
    ("quality", "गुणवत्ता", "दर्जा"),
    ("payment", "भुगतान"),
    ("bank", "बँक", "बैंक"),
    ("goods", "माल"),
    ("supervisor", "सुपरवाइज़र", "पर्यवेक्षक"),
    ("invoice", "बिल"),
    ("authority", "अधिकार"),
)


def cluster_prefix(token: str, clusters: int) -> str:
    """The first ``clusters`` grapheme clusters of ``token`` (counted like :func:`grapheme_clusters`)."""
    for end in range(1, len(token) + 1):
        if grapheme_clusters(token[:end]) > clusters:
            return token[: end - 1]
    return token


def _raw_term_key(word: str) -> str | None:
    folded = fold_match(word).casefold()
    if folded in IN_STOPWORDS:
        return None
    if folded.isdigit():
        return folded if len(folded) >= 2 else None
    if is_devanagari_word(folded):
        if grapheme_clusters(folded) < 2:
            return None
        return cluster_prefix(deva_stem(folded), DEVA_TERM_CLUSTERS)
    return folded[:TERM_STEM_LENGTH] if len(folded) >= 3 else None


_GLOSSARY_KEYS: dict[str, str] = {
    key: group[0] for group in TERM_GLOSSARY for word in group if (key := _raw_term_key(word)) is not None
}


def term_key(word: str) -> str | None:
    """Comparison key of one word of India-profile text, or ``None`` for a stopword or a word too short to
    carry meaning: Latin words casefolded and cut to 6 characters, Devanagari words stemmed
    (``lexicon.deva_stem``) and cut to 3 grapheme clusters, numbers of two or more digits whole (Devanagari
    digits as ASCII). Words of :data:`TERM_GLOSSARY` give the English word of their group."""
    key = _raw_term_key(word)
    return _GLOSSARY_KEYS.get(key, key) if key is not None else None


def term_counts(text: str) -> Counter[str]:
    """:func:`term_key` of every :data:`WORD_RE` word of ``text``, counted."""
    counts: Counter[str] = Counter()
    for match in WORD_RE.finditer(text):
        key = term_key(match.group())
        if key is not None:
            counts[key] += 1
    return counts


def term_keys(text: str) -> set[str]:
    return set(term_counts(text))


__all__ = [
    "DEVA_DIGITS",
    "INDIA_PROFILE",
    "IN_STOPWORDS",
    "SHORT_LINE_CHARS",
    "TERM_GLOSSARY",
    "cluster_prefix",
    "find_verbatim",
    "is_devanagari_word",
    "legal_profile",
    "sentence_spans",
    "shorten",
    "split_sentences",
    "term_counts",
    "term_key",
    "term_keys",
    "window_span",
]
