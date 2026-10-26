"""Demo generators for the guided analysis steps (FactsOutput / IssuesOutput / EvidenceOutput).

Offline and deterministic: the same passages always produce the same output. Every quote is a verbatim
substring of the passage it cites (so server-side verification behaves exactly as with the real model), and
gaps are flagged honestly instead of being papered over.

Two modes:

1. **Sample case.** When the passages contain the bundled fictional sample case of the firm's legal profile,
   the hand-authored outputs of that case are returned. There are two fixture sets (:data:`FIXTURE_SETS`),
   one per profile: the Hungarian case (``samples/``, ``fixtures/sample_case_*.json``, Hungarian prose) for
   Hungarian-profile firms and the Indian case (``samples/in``, ``fixtures/in_sample_case_*.json``, English
   prose) for India-profile firms; the other profile's sample documents get the generic heuristics. A set is
   recognised by verbatim signature sentences from its manifest (``*_documents.json``) when all its required
   documents are present. Fixtures store ``{doc, quote}`` pairs; the passage ref (``S#``) is resolved at
   runtime by locating the quote in that document's passages, so the output stays correct however the
   documents were chunked. A quote that no single passage contains (chunk boundary, passage not selected) is
   shortened to the longest verbatim prefix/suffix found in one passage, or dropped — never invented. An
   optional document that is missing (a scan without OCR) gets the open question of
   ``missing_optional_notes``.
2. **Generic heuristics** for any other documents: facts are sentences with dates, amounts and party
   markers; issues and evidence are conservative keyword-driven outlines that mark everything as
   preliminary/unverified and list what a lawyer must still examine. Hungarian-profile firms get the
   Hungarian heuristics (``generic_*``); India-profile firms (``extras["legal_profile"] == "in"``) get
   ``generic_*_in``: English prose, ``dd.mm.yyyy`` / English / Hindi / Marathi dates, rupee amounts with
   lakh grouping, Indian party roles and issue outlines whose legal bases are all "(to be verified)".

Lawyer guidance is used where a keyword generator honestly can: the issues step moves the issues whose title
or description contains a guidance keyword to the front and says which keywords it used. The other steps say
that the guidance was recorded but not processed.

The text helpers at the top (sentence splitting, verbatim matching) are shared with
:mod:`verdictum.ai.demo.qa` and :mod:`verdictum.ai.demo.drafting`. ``sentence_spans(text, profile="in")``
also ends a sentence at the danda and knows English and Devanagari abbreviations; the Hungarian split is
unchanged.
"""

from __future__ import annotations

import logging
import re
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from importlib import resources

from pydantic import BaseModel, ConfigDict, ValidationError

from verdictum.ai.demo import register_structured
from verdictum.ai.provider import DemoContext, Passage
from verdictum.ai.schemas.analysis import (
    Amount,
    Claim,
    Contradiction,
    DatePrecision,
    DocumentOverview,
    EvidenceItem,
    EvidenceOutput,
    EvidenceStatus,
    FactsOutput,
    Issue,
    IssuesOutput,
    MissingEvidence,
    Party,
    Point,
    PositionStrength,
    Priority,
    TimelineEvent,
)
from verdictum.ai.schemas.common import SourceRef
from verdictum.ai.verification import normalize_for_match
from verdictum.languages import MONTH_NAMES
from verdictum.text.lexicon import (
    DEVA_ABBREVIATIONS,
    DEVA_SENTENCE_FINAL_WORDS,
    DEVA_STOPWORDS,
    deva_stem,
)
from verdictum.text.scripts import WORD_RE, fold_match, grapheme_clusters

logger = logging.getLogger("verdictum.ai.demo.analysis")

FIXTURE_PACKAGE = "verdictum.ai.demo"
FIXTURE_DIR = "fixtures"
SAMPLE_DOCUMENTS_FIXTURE = "sample_case_documents.json"
SAMPLE_FACTS_FIXTURE = "sample_case_facts.json"
SAMPLE_ISSUES_FIXTURE = "sample_case_issues.json"
SAMPLE_EVIDENCE_FIXTURE = "sample_case_evidence.json"
# Sample-case fixture sets (name, file prefix, language of the hand-authored prose). The name is the legal
# profile the set serves: a firm's sample case is recognised only in its own profile's set, so a Hungarian
# firm is recognised exactly as before the Indian set existed (and gets the Hungarian heuristics for the
# Indian samples, as it did then).
FIXTURE_SETS: tuple[tuple[str, str, str], ...] = (
    ("hu", "sample_case", "hu"),
    ("in", "in_sample_case", "en"),
)
INDIA_PROFILE = "in"

MAX_QUOTE_CHARS = 300
MIN_FRAGMENT_CHARS = 25
MIN_FRAGMENT_WORDS = 4
MIN_SENTENCE_CHARS = 15
SHORT_LINE_CHARS = 50

DEMO_GUIDANCE_NOTE = (
    "Demó mód: az ügyvédi iránymutatás rögzítésre került, de a szabályalapú demó generátor nem dolgozza fel; "
    "valódi elemzésnél a modell ennek megfelelően súlyozna."
)
DEMO_GUIDANCE_RANKED_NOTE = (
    "Demó mód: az ügyvédi iránymutatás kulcsszavai ({keywords}) alapján az ezekhez kapcsolódó jogi kérdések "
    "kerültek előre; az iránymutatást a szabályalapú demó generátor ezen túl nem értelmezi."
)
DEMO_GUIDANCE_UNMATCHED_NOTE = (
    "Demó mód: az ügyvédi iránymutatás rögzítésre került, de egyik kulcsszava sem szerepel a jogi kérdések "
    "között, ezért a sorrend változatlan; valódi elemzésnél a modell ennek megfelelően súlyozna."
)
GUIDANCE_STEM_LENGTH = 6
GUIDANCE_MIN_WORD = 5
# Instruction words and fillers of a guidance sentence; they say how to look, not what to look at.
GUIDANCE_STOPWORDS = frozenset(
    {
        "különösen", "kiemelten", "elsősorban", "főleg", "főként", "leginkább", "vizsgáld", "vizsgálja",
        "vizsgálni", "vizsgáljuk", "elemezd", "elemezze", "elemezni", "nézd", "nézze", "nézzük", "figyelj",
        "figyeljen", "figyelembe", "tekintettel", "kérem", "kérlek", "továbbá", "valamint", "illetve",
        "mellett", "alapján", "szerint", "részletesen", "alaposan", "értékeld", "értékelje", "térj", "térjen",
        "hangsúlyt", "fektess", "fektessen", "különös", "figyelmet", "fordíts", "fordítson",
    }
)  # fmt: skip
TRUNCATION_NOTE = (
    "Az elemzés a szövegkeret korlátja miatt csak a dokumentumok egy részét tartalmazta, ezért egyes "
    "megállapítások hiányosak lehetnek."
)
MISSING_PASSAGE_GAP = "A hivatkozott szöveghely nem szerepel az elemzett szövegrészek között."
INVOICE_NOT_PROCESSED_NOTE = (
    "A szkennelt végszámla (EM-2026/0147) szövege nem szerepel az elemzett szakaszok között (például mert a "
    "szövegfelismerés nem futott le); a számla adatait az eredeti példányon kell ellenőrizni."
)
"""The Hungarian sample set's ``missing_optional_notes`` entry for the scanned invoice (in the fixture)."""


@dataclass(frozen=True)
class NoteTexts:
    """The notes the analysis generators add, in one language of the demo prose."""

    guidance: str
    guidance_ranked: str  # {keywords}
    guidance_unmatched: str
    truncation: str
    missing_passage_gap: str
    open_quote: str
    close_quote: str


NOTE_TEXTS: dict[str, NoteTexts] = {
    "hu": NoteTexts(
        guidance=DEMO_GUIDANCE_NOTE,
        guidance_ranked=DEMO_GUIDANCE_RANKED_NOTE,
        guidance_unmatched=DEMO_GUIDANCE_UNMATCHED_NOTE,
        truncation=TRUNCATION_NOTE,
        missing_passage_gap=MISSING_PASSAGE_GAP,
        open_quote="„",
        close_quote="”",
    ),
    # India profile: the demo analysis prose is English whatever the case language (design D15).
    "en": NoteTexts(
        guidance=(
            "Demo mode: the advocate's guidance was recorded, but the rule-based demo generator does not "
            "process it; a real analysis would weigh the material accordingly."
        ),
        guidance_ranked=(
            "Demo mode: the issues related to the keywords of the advocate's guidance ({keywords}) were "
            "moved to the front; beyond that the rule-based demo generator does not interpret the guidance."
        ),
        guidance_unmatched=(
            "Demo mode: the advocate's guidance was recorded, but none of its keywords occurs among the "
            "issues, so the order is unchanged; a real analysis would weigh the material accordingly."
        ),
        truncation=(
            "Only part of the documents fitted into the analysis context, so some findings may be incomplete."
        ),
        missing_passage_gap="The cited passage is not among the analysed passages.",
        open_quote="“",
        close_quote="”",
    ),
}


# =========================================================================== text helpers (shared with qa)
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


def _is_devanagari_word(token: str) -> bool:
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
    if _is_devanagari_word(bare):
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


# =========================================================================== India keyword terms (shared)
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
GUIDANCE_STOPWORDS_IN: frozenset[str] = IN_STOPWORDS | frozenset(
    {
        "focus", "focusing", "especially", "particularly", "particular", "mainly", "mostly", "primarily",
        "examine", "consider", "analyse", "analyze", "review", "check", "look", "please", "attention",
        "emphasis", "detail", "detailed", "carefully", "regard", "regarding", "विशेष", "ध्यान", "विशेषतः",
        "लक्ष", "तपासा", "देखें", "कृपया", "कृपा",
    }
)  # fmt: skip
"""Instruction words of an India-profile guidance sentence: they say how to look, not what to look at."""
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
    if _is_devanagari_word(folded):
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


# =========================================================================== passages per document
@dataclass(frozen=True)
class DocumentPassages:
    """Passages of one document of the request, in order."""

    ref: str
    filename: str
    passages: tuple[Passage, ...]
    normalized: tuple[str, ...]

    @property
    def normalized_text(self) -> str:
        return " ".join(self.normalized)


def group_by_document(passages: Sequence[Passage]) -> list[DocumentPassages]:
    order: list[str] = []
    grouped: dict[str, list[Passage]] = {}
    for passage in passages:
        if passage.document_ref not in grouped:
            order.append(passage.document_ref)
            grouped[passage.document_ref] = []
        grouped[passage.document_ref].append(passage)
    return [
        DocumentPassages(
            ref=ref,
            filename=grouped[ref][0].filename,
            passages=tuple(grouped[ref]),
            normalized=tuple(normalize_for_match(p.text) for p in grouped[ref]),
        )
        for ref in order
    ]


def locate_quote(document: DocumentPassages, quote: str) -> SourceRef | None:
    """``SourceRef`` for ``quote`` in one passage of ``document``: the whole quote if a passage contains it,
    else the longest verbatim prefix/suffix (>= MIN_FRAGMENT_CHARS) contained in a single passage."""
    wanted = normalize_for_match(quote)
    if not wanted:
        return None
    for passage, normalized in zip(document.passages, document.normalized, strict=True):
        if wanted in normalized:
            found = find_verbatim(passage.text, quote)
            if found is not None:
                return SourceRef(ref=passage.ref, quote=found)
    words = quote.split()
    for size in range(len(words) - 1, MIN_FRAGMENT_WORDS - 1, -1):
        for fragment in (" ".join(words[:size]), " ".join(words[-size:])):
            if len(fragment) < MIN_FRAGMENT_CHARS:
                continue
            wanted_fragment = normalize_for_match(fragment)
            for passage, normalized in zip(document.passages, document.normalized, strict=True):
                if wanted_fragment in normalized:
                    found = find_verbatim(passage.text, fragment)
                    if found is not None:
                        return SourceRef(ref=passage.ref, quote=found)
    return None


# =========================================================================== fixtures
class _Fixture(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class FixtureSource(_Fixture):
    doc: str
    quote: str


class FixtureParty(_Fixture):
    name: str
    role: str
    details: str
    sources: list[FixtureSource]


class FixtureEvent(_Fixture):
    date: str
    date_precision: DatePrecision
    description: str
    sources: list[FixtureSource]


class FixtureAmount(_Fixture):
    amount: str
    currency: str
    description: str
    sources: list[FixtureSource]


class FixtureClaim(_Fixture):
    description: str
    claimant: str
    sources: list[FixtureSource]


class FixtureDocument(_Fixture):
    doc_type: str
    summary: str


class FactsFixture(_Fixture):
    schema_version: int
    case_summary: str
    parties: list[FixtureParty]
    timeline: list[FixtureEvent]
    amounts: list[FixtureAmount]
    claims: list[FixtureClaim]
    documents: dict[str, FixtureDocument]
    open_questions: list[str]


class FixturePoint(_Fixture):
    text: str
    sources: list[FixtureSource]


class FixtureIssue(_Fixture):
    title: str
    description: str
    legal_basis: list[str]
    position_strength: PositionStrength
    supporting_points: list[FixturePoint]
    counter_arguments: list[FixturePoint]
    evidence_needed: list[str]


class IssuesFixture(_Fixture):
    schema_version: int
    overall_assessment: str
    issues: list[FixtureIssue]


class FixtureEvidenceItem(_Fixture):
    claim: str
    status: EvidenceStatus
    sources: list[FixtureSource]
    gap: str
    recommended_evidence: str


class FixtureMissingEvidence(_Fixture):
    description: str
    why_needed: str
    priority: Priority


class FixtureContradiction(_Fixture):
    description: str
    sources: list[FixtureSource]


class EvidenceFixture(_Fixture):
    schema_version: int
    items: list[FixtureEvidenceItem]
    missing_evidence: list[FixtureMissingEvidence]
    contradictions: list[FixtureContradiction]


class SampleDocumentSpec(_Fixture):
    filename: str
    signatures: list[str] = []
    optional: bool = False
    ocr_markers_all: list[str] = []
    ocr_markers_any: list[str] = []


class SampleDocumentsFixture(_Fixture):
    schema_version: int
    description: str
    required: list[str]
    documents: list[SampleDocumentSpec]
    missing_optional_notes: dict[str, str] = {}
    """``{optional filename: open question}`` added to the facts when that document is not recognised."""


@dataclass(frozen=True)
class SampleFixtures:
    documents: SampleDocumentsFixture
    facts: FactsFixture
    issues: IssuesFixture
    evidence: EvidenceFixture
    fixture_set: str = "hu"
    language: str = "hu"
    """Language of the hand-authored prose (``hu`` or ``en``): the notes the generators add use it too."""

    def iter_sources(self) -> Iterator[tuple[str, FixtureSource]]:
        """Every ``(location, source)`` of the three output fixtures (used by tests and docs)."""
        yield from _walk_sources("facts", self.facts)
        yield from _walk_sources("issues", self.issues)
        yield from _walk_sources("evidence", self.evidence)


def _walk_sources(path: str, value: object) -> Iterator[tuple[str, FixtureSource]]:
    if isinstance(value, FixtureSource):
        yield path, value
    elif isinstance(value, BaseModel):
        for name in type(value).model_fields:
            yield from _walk_sources(f"{path}.{name}", getattr(value, name))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _walk_sources(f"{path}[{index}]", item)
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from _walk_sources(f"{path}[{key}]", item)


def _read_fixture(name: str) -> str:
    resource = resources.files(FIXTURE_PACKAGE).joinpath(FIXTURE_DIR).joinpath(name)
    return resource.read_text(encoding="utf-8")


@lru_cache(maxsize=len(FIXTURE_SETS))
def load_sample_fixtures(fixture_set: str = "hu") -> SampleFixtures:
    """Load and schema-check the fixtures of one sample case (:data:`FIXTURE_SETS`; raises on an unknown set
    or a missing or malformed file)."""
    try:
        name, prefix, language = next(entry for entry in FIXTURE_SETS if entry[0] == fixture_set)
    except StopIteration:
        raise ValueError(f"unknown sample fixture set {fixture_set!r}") from None
    return SampleFixtures(
        documents=SampleDocumentsFixture.model_validate_json(_read_fixture(f"{prefix}_documents.json")),
        facts=FactsFixture.model_validate_json(_read_fixture(f"{prefix}_facts.json")),
        issues=IssuesFixture.model_validate_json(_read_fixture(f"{prefix}_issues.json")),
        evidence=EvidenceFixture.model_validate_json(_read_fixture(f"{prefix}_evidence.json")),
        fixture_set=name,
        language=language,
    )


def _fixtures_or_none(fixture_set: str = "hu") -> SampleFixtures | None:
    try:
        return load_sample_fixtures(fixture_set)
    except (OSError, ValidationError, ValueError):
        logger.warning("ai.demo.sample_fixtures_unavailable", extra={"set": fixture_set}, exc_info=True)
        return None


# =========================================================================== sample case recognition
@dataclass
class SampleCaseMatch:
    """The sample documents found in a request: sample filename -> the request's document."""

    fixtures: SampleFixtures
    documents: list[DocumentPassages]
    by_filename: dict[str, DocumentPassages]
    dropped_sources: int = field(default=0)

    def document_for_ref(self, ref: str) -> str | None:
        for filename, document in self.by_filename.items():
            if document.ref == ref:
                return filename
        return None

    def resolve(self, sources: Iterable[FixtureSource]) -> list[SourceRef]:
        resolved: list[SourceRef] = []
        seen: set[tuple[str, str]] = set()
        for source in sources:
            document = self.by_filename.get(source.doc)
            located = locate_quote(document, source.quote) if document is not None else None
            if located is None:
                self.dropped_sources += 1
                continue
            key = (located.ref, located.quote)
            if key not in seen:
                seen.add(key)
                resolved.append(located)
        return resolved


def _contains_any(text: str, needles: Iterable[str]) -> bool:
    return any(normalize_for_match(needle) in text for needle in needles)


def recognize_sample_case(passages: Sequence[Passage], profile: str = "hu") -> SampleCaseMatch | None:
    """A :class:`SampleCaseMatch` when the required sample documents of the fixture set of ``profile`` (the
    firm's legal profile, :func:`legal_profile`; :data:`FIXTURE_SETS`) are all among ``passages``, else
    ``None``. The other profile's sample case is never recognised."""
    if not passages or all(name != profile for name, _, _ in FIXTURE_SETS):
        return None
    fixtures = _fixtures_or_none(profile)
    if fixtures is None:
        return None
    return _match_fixture_set(fixtures, group_by_document(passages))


def _match_fixture_set(fixtures: SampleFixtures, documents: list[DocumentPassages]) -> SampleCaseMatch | None:
    by_filename: dict[str, DocumentPassages] = {}
    claimed: set[str] = set()
    for spec in fixtures.documents.documents:
        if not spec.signatures:
            continue
        for document in documents:
            if document.ref in claimed:
                continue
            if _contains_any(document.normalized_text, spec.signatures):
                by_filename[spec.filename] = document
                claimed.add(document.ref)
                break
    if any(name not in by_filename for name in fixtures.documents.required):
        return None
    for spec in fixtures.documents.documents:
        if spec.signatures or not spec.optional:
            continue
        for document in documents:
            if document.ref in claimed:
                continue
            text = document.normalized_text
            named = document.filename.casefold() == spec.filename.casefold()
            marked = bool(spec.ocr_markers_all) and all(
                normalize_for_match(marker) in text for marker in spec.ocr_markers_all
            )
            if named or (marked and _contains_any(text, spec.ocr_markers_any)):
                by_filename[spec.filename] = document
                claimed.add(document.ref)
                break
    return SampleCaseMatch(fixtures=fixtures, documents=documents, by_filename=by_filename)


def _guidance(ctx: DemoContext) -> str:
    guidance = ctx.extras.get("lawyer_guidance")
    return guidance.strip() if isinstance(guidance, str) else ""


def _common_notes(ctx: DemoContext, texts: NoteTexts, *, guidance_note: str | None) -> list[str]:
    notes: list[str] = []
    if ctx.extras.get("truncated") is True:
        notes.append(texts.truncation)
    if _guidance(ctx) and guidance_note:
        notes.append(guidance_note)
    return notes


def guidance_keywords(guidance: str, *, language: str = "hu") -> dict[str, str]:
    """``{stem: word as written}`` of the content words of a lawyer's guidance (instruction words dropped).

    ``language="en"`` (India profile): :data:`WORD_RE` words, English and Devanagari instruction words
    dropped, keys from :func:`term_key` (so a Hindi or Marathi word matches its English glossary term).
    """
    keywords: dict[str, str] = {}
    if language != "hu":
        for match in WORD_RE.finditer(guidance):
            word = match.group()
            if word.casefold() in GUIDANCE_STOPWORDS_IN or (not _is_devanagari_word(word) and len(word) < 4):
                continue
            key = term_key(word)
            if key is not None and not key.isdigit():
                keywords.setdefault(key, word)
        return keywords
    for word in re.findall(r"\w+", guidance):
        lowered = word.casefold()
        if len(lowered) < GUIDANCE_MIN_WORD or lowered.isdigit() or lowered in GUIDANCE_STOPWORDS:
            continue
        keywords.setdefault(lowered[:GUIDANCE_STEM_LENGTH], word)
    return keywords


def _stems_of(text: str, *, language: str = "hu") -> set[str]:
    if language != "hu":
        return term_keys(text)
    return {word.casefold()[:GUIDANCE_STEM_LENGTH] for word in re.findall(r"\w+", text) if len(word) >= 4}


def rank_by_guidance(
    issues: list[Issue], ctx: DemoContext, *, language: str = "hu"
) -> tuple[list[Issue], str | None]:
    """Issues mentioning the guidance keywords first (a keyword in the title counts double), otherwise in the
    original order; and the note that says truthfully what was done (``None`` without guidance). ``language``
    is the language of the issues and of the note (``hu``, or ``en`` for the India profile)."""
    guidance = _guidance(ctx)
    if not guidance:
        return issues, None
    texts = NOTE_TEXTS[language]
    keywords = guidance_keywords(guidance, language=language)
    used: set[str] = set()
    scores: list[int] = []
    for issue in issues:
        title = _stems_of(issue.title, language=language)
        description = _stems_of(issue.description, language=language)
        hits = {stem for stem in keywords if stem in title or stem in description}
        used |= hits
        scores.append(sum(2 if stem in title else 1 for stem in hits))
    if not used:
        return issues, texts.guidance_unmatched
    order = sorted(range(len(issues)), key=lambda index: (-scores[index], index))
    words = ", ".join(
        f"{texts.open_quote}{keywords[stem]}{texts.close_quote}" for stem in keywords if stem in used
    )
    return [issues[index] for index in order], texts.guidance_ranked.format(keywords=words)


# =========================================================================== sample case outputs
def _sample_document_overviews(match: SampleCaseMatch) -> list[DocumentOverview]:
    overviews: list[DocumentOverview] = []
    for document in match.documents:
        filename = match.document_for_ref(document.ref)
        fixture = match.fixtures.facts.documents.get(filename) if filename else None
        if fixture is not None:
            overviews.append(
                DocumentOverview(
                    document_ref=document.ref, doc_type=fixture.doc_type, summary=fixture.summary
                )
            )
        elif match.fixtures.language == "hu":
            overviews.append(_generic_overview(document))
        else:
            overviews.append(_generic_overview_in(document))
    return overviews


def missing_optional_notes(match: SampleCaseMatch) -> list[str]:
    """The open questions for the optional sample documents (scans) that are not among the passages."""
    notes = match.fixtures.documents.missing_optional_notes
    return [note for filename, note in notes.items() if filename not in match.by_filename]


def sample_facts(match: SampleCaseMatch, ctx: DemoContext) -> FactsOutput:
    fixture = match.fixtures.facts
    texts = NOTE_TEXTS[match.fixtures.language]
    open_questions = list(fixture.open_questions)
    open_questions.extend(missing_optional_notes(match))
    open_questions.extend(_common_notes(ctx, texts, guidance_note=texts.guidance))
    return FactsOutput(
        case_summary=fixture.case_summary,
        parties=[
            Party(name=p.name, role=p.role, details=p.details, sources=match.resolve(p.sources))
            for p in fixture.parties
        ],
        timeline=[
            TimelineEvent(
                date=e.date,
                date_precision=e.date_precision,
                description=e.description,
                sources=match.resolve(e.sources),
            )
            for e in fixture.timeline
        ],
        amounts=[
            Amount(
                amount=a.amount,
                currency=a.currency,
                description=a.description,
                sources=match.resolve(a.sources),
            )
            for a in fixture.amounts
        ],
        claims=[
            Claim(description=c.description, claimant=c.claimant, sources=match.resolve(c.sources))
            for c in fixture.claims
        ],
        documents=_sample_document_overviews(match),
        open_questions=open_questions,
    )


def _points(match: SampleCaseMatch, points: Iterable[FixturePoint]) -> list[Point]:
    return [Point(text=p.text, sources=match.resolve(p.sources)) for p in points]


def sample_issues(match: SampleCaseMatch, ctx: DemoContext) -> IssuesOutput:
    fixture = match.fixtures.issues
    issues, guidance_note = rank_by_guidance(
        [
            Issue(
                title=i.title,
                description=i.description,
                legal_basis=list(i.legal_basis),
                position_strength=i.position_strength,
                supporting_points=_points(match, i.supporting_points),
                counter_arguments=_points(match, i.counter_arguments),
                evidence_needed=list(i.evidence_needed),
            )
            for i in fixture.issues
        ],
        ctx,
        language=match.fixtures.language,
    )
    notes = _common_notes(ctx, NOTE_TEXTS[match.fixtures.language], guidance_note=guidance_note)
    assessment = fixture.overall_assessment + ("".join(f" {note}" for note in notes) if notes else "")
    return IssuesOutput(overall_assessment=assessment, issues=issues)


def sample_evidence(match: SampleCaseMatch, ctx: DemoContext) -> EvidenceOutput:
    fixture = match.fixtures.evidence
    gap_note = NOTE_TEXTS[match.fixtures.language].missing_passage_gap
    items: list[EvidenceItem] = []
    for item in fixture.items:
        sources = match.resolve(item.sources)
        status: EvidenceStatus = item.status
        gap = item.gap
        if item.sources and not sources:
            # The supporting passage is not part of this request: never claim support we cannot show.
            status = "unsupported"
            gap = f"{gap} {gap_note}".strip()
        items.append(
            EvidenceItem(
                claim=item.claim,
                status=status,
                sources=sources,
                gap=gap,
                recommended_evidence=item.recommended_evidence,
            )
        )
    contradictions: list[Contradiction] = []
    for contradiction in fixture.contradictions:
        sources = match.resolve(contradiction.sources)
        if sources:
            contradictions.append(Contradiction(description=contradiction.description, sources=sources))
    return EvidenceOutput(
        items=items,
        missing_evidence=[
            MissingEvidence(description=m.description, why_needed=m.why_needed, priority=m.priority)
            for m in fixture.missing_evidence
        ],
        contradictions=contradictions,
    )


# =========================================================================== generic heuristics
_MONTHS: dict[str, int] = {
    "január": 1, "február": 2, "március": 3, "április": 4, "május": 5, "június": 6, "július": 7,
    "augusztus": 8, "szeptember": 9, "október": 10, "november": 11, "december": 12,
}  # fmt: skip
_MONTH_ALTERNATION = "|".join(_MONTHS)
_DATE_TEXT_RE = re.compile(
    rf"(?<!\d)(?P<y>(?:19|20)\d{{2}})\.\s*(?P<m>{_MONTH_ALTERNATION})(?:\s+(?P<d>[0-3]?\d)(?=[.\-\s,;:)]|$))?",
    re.IGNORECASE,
)
_DATE_NUMERIC_RE = re.compile(
    r"(?<![\d.])(?P<y>(?:19|20)\d{2})\.\s?(?P<m>[01]?\d)\.\s?(?P<d>[0-3]?\d)\.?(?![\d])"
)
_DATE_ISO_RE = re.compile(r"(?<!\d)(?P<y>(?:19|20)\d{2})-(?P<m>[01]\d)-(?P<d>[0-3]\d)(?!\d)")
_NUMBER = r"\d{1,3}(?:[   .]\d{3})+(?:,\d+)?|\d+(?:,\d+)?"
_AMOUNT_SUFFIX_RE = re.compile(
    rf"(?<![\w.,])(?P<num>{_NUMBER})\s?(?P<cur>Ft\b|HUF\b|forint\w*|EUR\b|€|eur[oó]\w*|USD\b|\$)",
    re.IGNORECASE,
)
_AMOUNT_PREFIX_RE = re.compile(rf"(?P<cur>EUR|HUF|USD|€|\$)\s?(?P<num>{_NUMBER})(?![\d])")
_COMPANY_RE = re.compile(
    r"(?:[A-ZÁÉÍÓÖŐÚÜŰ][\w&'’-]*\.?\s+){0,5}[A-ZÁÉÍÓÖŐÚÜŰ][\w&'’-]*\s+(?:Nonprofit\s+)?(?:Kft|Zrt|Nyrt|Bt|Kkt|Rt)\."
)
_LEADING_ARTICLE_RE = re.compile(r"^(?:A|Az|Egy)\s+")
_ROLE_WORDS: tuple[str, ...] = (
    "megrendelő", "vállalkozó", "felperes", "alperes", "eladó", "vevő", "bérbeadó", "bérlő", "megbízó",
    "megbízott", "munkáltató", "munkavállaló", "kölcsönadó", "kölcsönvevő", "hitelező", "adós",
)  # fmt: skip
_ROLE_RE = re.compile(r"\b(" + "|".join(_ROLE_WORDS) + r")", re.IGNORECASE)
_PARTY_MARKER_RE = re.compile(
    r"\b(?:Megrendelő|Vállalkozó|Felperes|Alperes|Eladó|Vevő|Bérbeadó|Bérlő|Megbízó|Munkáltató|Munkavállaló)\w*"
    r"|\b(?:Kft|Zrt|Nyrt|Bt|Kkt)\.",
)
_CLAIM_RE = re.compile(
    r"követel|igény|felszólít|fizesse\s+meg|megfizetés|kérjük|kérem|kéri|beszámít|vitat|nem\s+ismer|"
    r"elutasít|visszatart|megtagad|kötbér|kártérítés|elál|felmond",
    re.IGNORECASE,
)
_AMOUNT_KINDS: tuple[tuple[str, str], ...] = (
    ("kötbér", "kötbér"),
    ("kamat", "kamat"),
    ("előleg", "előleg"),
    ("pótmunk", "pótmunka ellenértéke"),
    ("kártérítés", "kártérítés"),
    ("végszámla", "végszámla összege"),
    ("számla", "számla szerinti összeg"),
    ("díj", "díj"),
    ("munkabér", "munkabér"),
    ("kölcsön", "kölcsönösszeg"),
    ("tartozás", "tartozás"),
    ("követel", "követelés"),
)
_DOC_TYPES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("keresetlevél", "keresetlevel"), "keresetlevél"),
    (("ellenkérelem", "ellenkerelem"), "ellenkérelem"),
    (("fellebbezés", "fellebbezes"), "fellebbezés"),
    (("ítélet", "itelet", "végzés", "vegzes"), "bírósági határozat"),
    (("fizetési felszólítás", "fizetesi_felszolitas", "felszólítás", "felszolitas"), "fizetési felszólítás"),
    (("jegyzőkönyv", "jegyzokonyv"), "jegyzőkönyv"),
    (("szakvélemény", "szakvelemeny"), "szakvélemény"),
    (("számla", "szamla"), "számla"),
    (("szerződés", "szerzodes"), "szerződés"),
    (("levelezés", "levelezes", "e-mail", "feladó:", "tárgy:"), "levelezés"),
    (("meghatalmazás", "meghatalmazas"), "meghatalmazás"),
)
_MAX_TIMELINE = 30
_MAX_AMOUNTS = 20
_MAX_PARTIES = 12
_MAX_CLAIMS = 12
_MAX_EVIDENCE_ITEMS = 8


@dataclass(frozen=True)
class SentenceRef:
    """A sentence of a passage: its verbatim text, offsets and the passage it belongs to."""

    passage: Passage
    start: int
    end: int

    @property
    def text(self) -> str:
        return self.passage.text[self.start : self.end]

    def quote(self, focus: tuple[int, int] | None = None) -> SourceRef:
        """Verbatim quote (at most MAX_QUOTE_CHARS, cut around ``focus`` offsets within the passage)."""
        focus_start, focus_end = focus if focus is not None else (self.start, self.start)
        start, end = window_span(
            self.passage.text, self.start, self.end, focus_start, focus_end, MAX_QUOTE_CHARS
        )
        return SourceRef(ref=self.passage.ref, quote=self.passage.text[start:end])


def iter_sentences(passages: Iterable[Passage], *, profile: str = "hu") -> Iterator[SentenceRef]:
    for passage in passages:
        for start, end in sentence_spans(passage.text, profile=profile):
            if end - start >= MIN_SENTENCE_CHARS:
                yield SentenceRef(passage=passage, start=start, end=end)


def _parse_date(match: re.Match[str], *, textual: bool) -> tuple[str, DatePrecision] | None:
    year = int(match.group("y"))
    month = _MONTHS[match.group("m").casefold()] if textual else int(match.group("m"))
    day_text = match.group("d")
    try:
        if day_text:
            return date(year, month, int(day_text)).isoformat(), "day"
        date(year, month, 1)
    except ValueError:
        return None
    return f"{year:04d}-{month:02d}", "month"


def _dates_in(text: str, offset: int) -> list[tuple[str, DatePrecision, int, int]]:
    found: list[tuple[str, DatePrecision, int, int]] = []
    taken: list[tuple[int, int]] = []
    for regex, textual in ((_DATE_TEXT_RE, True), (_DATE_NUMERIC_RE, False), (_DATE_ISO_RE, False)):
        for match in regex.finditer(text):
            if any(match.start() < end and start < match.end() for start, end in taken):
                continue
            parsed = _parse_date(match, textual=textual)
            if parsed is None:
                continue
            taken.append((match.start(), match.end()))
            found.append((parsed[0], parsed[1], offset + match.start(), offset + match.end()))
    return sorted(found, key=lambda item: item[2])


def _currency(raw: str) -> str:
    value = raw.casefold()
    if value.startswith(("ft", "huf", "forint")):
        return "HUF"
    if value.startswith(("eur", "€")):
        return "EUR"
    return "USD"


def _amounts_in(text: str, offset: int) -> list[tuple[str, str, int, int]]:
    found: list[tuple[str, str, int, int]] = []
    for regex in (_AMOUNT_SUFFIX_RE, _AMOUNT_PREFIX_RE):
        for match in regex.finditer(text):
            if any(
                match.start() < end - offset and start - offset < match.end() for _, _, start, end in found
            ):
                continue
            found.append(
                (
                    match.group("num").strip(),
                    _currency(match.group("cur")),
                    offset + match.start(),
                    offset + match.end(),
                )
            )
    return sorted(found, key=lambda item: item[2])


def _amount_description(sentence: SentenceRef, start: int) -> str:
    lowered = sentence.text.casefold()
    kind = next((label for needle, label in _AMOUNT_KINDS if needle in lowered), "pénzösszeg")
    before = sentence.passage.text[max(sentence.start, start - 30) : start].casefold()
    qualifier = " (nettó)" if "nettó" in before else " (bruttó)" if "bruttó" in before else ""
    return (
        f"{kind.capitalize()}{qualifier} a(z) {sentence.passage.document_ref} jelű dokumentumban "
        f"({sentence.passage.page_label}); a jellegét a szövegkörnyezet alapján ellenőrizni kell."
    )


def _clean_company(raw: str) -> str:
    name = " ".join(raw.split())
    previous = None
    while previous != name:
        previous = name
        name = _LEADING_ARTICLE_RE.sub("", name)
    return name


def _role_near(text: str, start: int, end: int) -> str | None:
    """Role word right after the name ("… Kft. mint vállalkozó (a továbbiakban: Vállalkozó)"), else the
    closest one shortly before it ("Megrendelő: … Kft.")."""
    after = _ROLE_RE.search(text, end, min(len(text), end + 120))
    if after:
        return after.group(1).casefold()
    before = list(_ROLE_RE.finditer(text, max(0, start - 40), start))
    return before[-1].group(1).casefold() if before else None


def _matches_name(candidate: str, name: str) -> bool:
    a, b = normalize_for_match(candidate), normalize_for_match(name)
    return bool(a) and bool(b) and (a in b or b in a)


def _generic_parties(ctx: DemoContext) -> list[Party]:
    client = str(ctx.case.get("client_name") or "").strip()
    opposing = str(ctx.case.get("opposing_party") or "").strip()
    parties: dict[str, Party] = {}
    for passage in ctx.passages:
        for match in _COMPANY_RE.finditer(passage.text):
            name = _clean_company(match.group(0))
            key = normalize_for_match(name)
            if len(key) < 4 or any(
                key == known or key.endswith(" " + known) or known.endswith(" " + key) for known in parties
            ):
                continue  # duplicates, and "Ügyfelem Minta Bank Zrt." style captures of a known name
            role = _role_near(passage.text, match.start(), match.end())
            notes: list[str] = []
            if client and _matches_name(name, client):
                notes.append("Az ügy adatlapja szerint az iroda ügyfele.")
                role = role or "ügyfél"
            elif opposing and _matches_name(name, opposing):
                notes.append("Az ügy adatlapja szerint ellenérdekű fél.")
                role = role or "ellenérdekű fél"
            notes.append("A nevet és a szerepet a rendszer kulcsszavak alapján emelte ki; ellenőrizendő.")
            sentence = _sentence_containing(passage, match.start())
            parties[key] = Party(
                name=name,
                role=role or "érintett fél (szerepe nem állapítható meg)",
                details=" ".join(notes),
                sources=[sentence.quote((match.start(), match.end()))],
            )
            if len(parties) >= _MAX_PARTIES:
                break
        if len(parties) >= _MAX_PARTIES:
            break
    result = list(parties.values())
    for name, label in ((client, "ügyfél"), (opposing, "ellenérdekű fél")):
        if name and not any(_matches_name(party.name, name) for party in result):
            result.append(
                Party(
                    name=name,
                    role=label,
                    details="Az ügy adatlapján szerepel, a feldolgozott szövegrészekben nem található.",
                    sources=[],
                )
            )
    return result


def _sentence_containing(passage: Passage, index: int, *, profile: str = "hu") -> SentenceRef:
    for start, end in sentence_spans(passage.text, profile=profile):
        if start <= index < end:
            return SentenceRef(passage=passage, start=start, end=end)
    return SentenceRef(passage=passage, start=0, end=len(passage.text))


def _generic_timeline(ctx: DemoContext) -> list[TimelineEvent]:
    events: list[tuple[str, int, TimelineEvent]] = []
    seen: set[tuple[str, str]] = set()
    for order, sentence in enumerate(iter_sentences(ctx.passages)):
        for iso, precision, start, end in _dates_in(sentence.text, sentence.start):
            source = sentence.quote((start, end))
            key = (iso, normalize_for_match(source.quote))
            if key in seen:
                continue
            seen.add(key)
            events.append(
                (
                    iso,
                    order,
                    TimelineEvent(
                        date=iso,
                        date_precision=precision,
                        description=f"{sentence.passage.document_ref} ({sentence.passage.page_label}): "
                        f"{shorten(sentence.text, 240)}",
                        sources=[source],
                    ),
                )
            )
    events.sort(key=lambda item: (item[0], item[1]))
    return [event for _, _, event in events[:_MAX_TIMELINE]]


def _generic_amounts(ctx: DemoContext) -> list[Amount]:
    amounts: list[Amount] = []
    seen: set[tuple[str, str, str]] = set()
    for sentence in iter_sentences(ctx.passages):
        for number, currency, start, end in _amounts_in(sentence.text, sentence.start):
            source = sentence.quote((start, end))
            key = (number, currency, normalize_for_match(source.quote))
            if key in seen:
                continue
            seen.add(key)
            amounts.append(
                Amount(
                    amount=number,
                    currency=currency,
                    description=_amount_description(sentence, start),
                    sources=[source],
                )
            )
            if len(amounts) >= _MAX_AMOUNTS:
                return amounts
    return amounts


def _claimant(sentence: SentenceRef, parties: Sequence[Party]) -> str:
    text = sentence.text
    for party in parties:
        if party.name and party.name in text:
            return party.name
    role = _PARTY_MARKER_RE.search(text)
    if role and not role.group(0).endswith("."):
        return role.group(0)
    return "nem állapítható meg (ellenőrizendő)"


def _claim_sentences(passages: Iterable[Passage]) -> Iterator[SentenceRef]:
    for sentence in iter_sentences(passages):
        text = sentence.text
        if _CLAIM_RE.search(text) and (_PARTY_MARKER_RE.search(text) or _amounts_in(text, 0)):
            yield sentence


def _generic_claims(ctx: DemoContext, parties: Sequence[Party]) -> list[Claim]:
    claims: list[Claim] = []
    seen: set[str] = set()
    for sentence in _claim_sentences(ctx.passages):
        source = sentence.quote()
        key = normalize_for_match(source.quote)
        if key in seen:
            continue
        seen.add(key)
        claims.append(
            Claim(
                description=f"Igényre vagy álláspontra utaló szöveghely: „{shorten(sentence.text, 220)}” – "
                "a fél állítása, nem megállapított tény; ügyvédi értékelést igényel.",
                claimant=_claimant(sentence, parties),
                sources=[source],
            )
        )
        if len(claims) >= _MAX_CLAIMS:
            break
    return claims


def _doc_type(document: DocumentPassages) -> str:
    haystack = (document.filename + " " + " ".join(p.text[:400] for p in document.passages[:2])).casefold()
    for needles, label in _DOC_TYPES:
        if any(needle in haystack for needle in needles):
            return label
    return "egyéb irat"


def _generic_overview(document: DocumentPassages) -> DocumentOverview:
    first = document.passages[0].text if document.passages else ""
    return DocumentOverview(
        document_ref=document.ref,
        doc_type=_doc_type(document),
        summary=(
            f"{document.filename}: {len(document.passages)} szövegrész került az elemzésbe. "
            f"A dokumentum eleje: „{shorten(first, 160)}” (automatikus kivonat, nem tartalmi összefoglaló)."
        ),
    )


def generic_facts(ctx: DemoContext) -> FactsOutput:
    documents = group_by_document(ctx.passages)
    parties = _generic_parties(ctx)
    timeline = _generic_timeline(ctx)
    amounts = _generic_amounts(ctx)
    claims = _generic_claims(ctx, parties)
    title = str(ctx.case.get("title") or "").strip() or "az ügy"
    summary = (
        "Demó mód – szabályalapú kivonat, nem nyelvi modell által készített tényállás. "
        f"A(z) „{shorten(title, 120)}” ügy {len(documents)} dokumentumából {len(ctx.passages)} "
        f"szövegrész került feldolgozásra. A rendszer {len(timeline)} dátumot tartalmazó eseményt, "
        f"{len(amounts)} pénzösszeget, {len(parties)} felet és {len(claims)} igényre utaló szöveghelyet "
        "emelt ki; mindegyik hivatkozása ellenőrizhető. Az események jogi jelentőségét és összefüggéseit a "
        "demó generátor nem értékeli, ezért a tényállást ügyvédnek kell összeállítania."
    )
    open_questions = [
        "A felek közötti jogviszony pontos tartalma és a vitás kérdések köre a kiemelt szöveghelyekből "
        "automatikusan nem állapítható meg – ügyvédi áttekintés szükséges."
    ]
    if not ctx.passages:
        open_questions.append("Az ügyben nincs feldolgozott dokumentum, ezért tényállás nem készíthető.")
    if ctx.passages and not timeline:
        open_questions.append(
            "A dokumentumokban nincs felismerhető dátum; az események időrendje nem állapítható meg."
        )
    if ctx.passages and not amounts:
        open_questions.append("A dokumentumokban nincs felismerhető pénzösszeg.")
    if ctx.passages and not [p for p in parties if p.sources]:
        open_questions.append("A dokumentumokból a felek automatikusan nem azonosíthatók.")
    open_questions.extend(_common_notes(ctx, NOTE_TEXTS["hu"], guidance_note=DEMO_GUIDANCE_NOTE))
    return FactsOutput(
        case_summary=summary,
        parties=parties,
        timeline=timeline,
        amounts=amounts,
        claims=claims,
        documents=[_generic_overview(document) for document in documents],
        open_questions=open_questions,
    )


@dataclass(frozen=True)
class _IssueTemplate:
    needles: tuple[str, ...]
    title: str
    description: str
    legal_basis: tuple[str, ...]
    evidence_needed: tuple[str, ...]


_ISSUE_TEMPLATES: tuple[_IssueTemplate, ...] = (
    _IssueTemplate(
        ("díj", "számla", "megfizet", "fizetési", "tartozás", "ellenérték"),
        "Fizetési kötelezettség fennállása és esedékessége",
        "A dokumentumok fizetési kötelezettségre vagy követelésre utalnak. Vizsgálandó, hogy a követelés "
        "fennáll-e, mikor vált esedékessé, és milyen összegben érvényesíthető.",
        ("Ptk. 6:130. § (ellenőrizendő)",),
        (
            "A teljesítést igazoló okiratok (teljesítésigazolás, átadás-átvételi jegyzőkönyv).",
            "A számlák és kézbesítésük igazolása, fizetési előzmények (bankszámlakivonat).",
        ),
    ),
    _IssueTemplate(
        ("késedelem", "késedelm", "határidő"),
        "Késedelem és a teljesítési határidő",
        "A dokumentumok határidőket vagy késedelmet említenek. Vizsgálandó, melyik fél esett késedelembe, "
        "és felelős-e érte.",
        ("Ptk. 6:153. § (ellenőrizendő)",),
        ("A határidők módosítására és a teljesítés időpontjára vonatkozó iratok.",),
    ),
    _IssueTemplate(
        ("kötbér",),
        "Kötbér",
        "A dokumentumok kötbérre utalnak. Vizsgálandó a kötbérkikötés érvényessége, a felróhatóság és az "
        "összeg számítása.",
        ("Ptk. 6:186. § (ellenőrizendő)",),
        ("A kötbérkikötést tartalmazó szerződéses rendelkezés és a kötbérigény közlése.",),
    ),
    _IssueTemplate(
        ("beszámít",),
        "Beszámítás",
        "A dokumentumok beszámításra utalnak. Vizsgálandó, hogy a beszámított ellenkövetelés fennáll-e és "
        "lejárt-e.",
        ("Ptk. 6:49. § (ellenőrizendő)",),
        ("A beszámító nyilatkozat és az ellenkövetelés alapjául szolgáló iratok.",),
    ),
    _IssueTemplate(
        ("hibás", "hiány", "hiba", "jótállás", "szavatoss"),
        "Hibás teljesítés és jogkövetkezményei",
        "A dokumentumok hibára, hiányra vagy jótállásra utalnak. Vizsgálandó a hiba jellege, közlése és a "
        "jogkövetkezmények.",
        ("Ptk. 6:157. § (ellenőrizendő)",),
        ("A hibák közlését és kijavítását igazoló iratok, szükség esetén szakértői vélemény.",),
    ),
    _IssueTemplate(
        ("kamat",),
        "Késedelmi kamat",
        "A dokumentumok kamatkövetelésre utalnak. Vizsgálandó a kamat jogalapja, mértéke és kezdőnapja.",
        ("Ptk. 6:48. § vagy 6:155. § (ellenőrizendő)",),
        ("A késedelembe esés időpontját igazoló iratok.",),
    ),
    _IssueTemplate(
        ("felmond", "elállás", "elállt", "megszüntet"),
        "A szerződés megszüntetése",
        "A dokumentumok a jogviszony megszüntetésére utalnak. Vizsgálandó a megszüntetés jogszerűsége és "
        "joghatásai.",
        (),
        ("A megszüntető nyilatkozat és kézbesítésének igazolása.",),
    ),
    _IssueTemplate(
        ("munkaviszony", "munkáltató", "munkavállaló", "munkabér"),
        "Munkajogi igények",
        "A dokumentumok munkaviszonyra utalnak. Vizsgálandók a munkajogi igények és határidők.",
        (),
        ("Munkaszerződés, munkaköri leírás, bérjegyzékek, a munkáltatói intézkedések iratai.",),
    ),
    _IssueTemplate(
        ("kártérítés", "kárigény", "kárát", "kárt "),
        "Kártérítési felelősség",
        "A dokumentumok kárra vagy kártérítésre utalnak. Vizsgálandó a felelősség jogalapja, a kár és az "
        "okozati összefüggés.",
        ("Ptk. 6:142. § (ellenőrizendő)",),
        ("A kár összegét és az okozati összefüggést igazoló iratok, szükség esetén szakértői vélemény.",),
    ),
)
_COUNTER_ARGUMENT_TEXT = (
    "Az ellenérdekű fél lehetséges érveit a demó generátor nem azonosítja; ezeket ügyvédnek kell feltárnia."
)


def _sentences_with(
    passages: Sequence[Passage], needles: Sequence[str], limit: int, *, profile: str = "hu"
) -> list[SentenceRef]:
    found: list[SentenceRef] = []
    for sentence in iter_sentences(passages, profile=profile):
        lowered = _in_fold(sentence.text) if profile == INDIA_PROFILE else sentence.text.casefold()
        if any(needle in lowered for needle in needles):
            found.append(sentence)
            if len(found) >= limit:
                break
    return found


def generic_issues(ctx: DemoContext) -> IssuesOutput:
    issues: list[Issue] = []
    for template in _ISSUE_TEMPLATES:
        hits = _sentences_with(ctx.passages, template.needles, 2)
        if not hits:
            continue
        issues.append(
            Issue(
                title=template.title,
                description=template.description,
                legal_basis=list(template.legal_basis),
                position_strength="unclear",
                supporting_points=[
                    Point(
                        text=f"Releváns szöveghely: {hit.passage.document_ref}, {hit.passage.page_label}. "
                        "A tartalmát ügyvédnek kell értékelnie.",
                        sources=[hit.quote()],
                    )
                    for hit in hits
                ],
                counter_arguments=[Point(text=_COUNTER_ARGUMENT_TEXT, sources=[])],
                evidence_needed=list(template.evidence_needed),
            )
        )
    if not issues:
        first = next(iter_sentences(ctx.passages), None)
        issues.append(
            Issue(
                title="A jogvita tárgyának meghatározása",
                description=(
                    "A dokumentumokban a rendszer nem talált ismert jogi kérdésre utaló kulcsszót; a vita "
                    "tárgyát ügyvédnek kell meghatároznia."
                ),
                legal_basis=[],
                position_strength="unclear",
                supporting_points=(
                    [Point(text="A dokumentumok kezdő szöveghelye.", sources=[first.quote()])]
                    if first
                    else []
                ),
                counter_arguments=[Point(text=_COUNTER_ARGUMENT_TEXT, sources=[])],
                evidence_needed=["Az ügy teljes iratanyaga és az ügyfél tényelőadása."],
            )
        )
    issues, guidance_note = rank_by_guidance(issues, ctx)
    notes = _common_notes(ctx, NOTE_TEXTS["hu"], guidance_note=guidance_note)
    assessment = (
        "Demó mód – előzetes, automatikusan generált vázlat, nem jogi vélemény. A szabályalapú generátor "
        "nem végez jogi minősítést: az alábbi kérdéseket a dokumentumokban talált kulcsszavak jelölik ki, a "
        "jogszabályhelyek csak kiindulópontok (ellenőrizendők), az álláspont erőssége ezért mindenhol „nem "
        "megítélhető”. A kérdések érdemi értékelése ügyvédi feladat."
    )
    if notes:
        assessment += "".join(f" {note}" for note in notes)
    return IssuesOutput(overall_assessment=assessment, issues=issues)


def generic_evidence(ctx: DemoContext) -> EvidenceOutput:
    items: list[EvidenceItem] = []
    seen: set[str] = set()
    for sentence in _claim_sentences(ctx.passages):
        source = sentence.quote()
        key = normalize_for_match(source.quote)
        if key in seen:
            continue
        seen.add(key)
        items.append(
            EvidenceItem(
                claim=f"„{shorten(sentence.text, 240)}”",
                status="partially_supported",
                sources=[source],
                gap=(
                    "A szöveghely csak azt igazolja, hogy az állítás elhangzott (lehet a fél saját "
                    "nyilatkozata); valóságát független bizonyíték automatikusan nem támasztja alá."
                ),
                recommended_evidence="Az állítást alátámasztó okirat, tanúvallomás vagy szakértői vélemény.",
            )
        )
        if len(items) >= _MAX_EVIDENCE_ITEMS:
            break
    if not items:
        items.append(
            EvidenceItem(
                claim="A feltöltött dokumentumokból nem emelhető ki automatikusan bizonyítandó állítás.",
                status="unsupported",
                sources=[],
                gap="A demó generátor nem talált igényre vagy álláspontra utaló szöveghelyet.",
                recommended_evidence="Az ügyfél tényelőadása és az állításait alátámasztó iratok.",
            )
        )
    text = " ".join(passage.text for passage in ctx.passages).casefold()
    missing: list[MissingEvidence] = []
    if any(needle in text for needle in ("díj", "számla", "megfizet", "tartozás")):
        missing.append(
            MissingEvidence(
                description=(
                    "A teljesítést igazoló okiratok (teljesítésigazolás, átadás-átvételi jegyzőkönyv)."
                ),
                why_needed="A fizetési követelés esedékességének bizonyításához.",
                priority="high",
            )
        )
        missing.append(
            MissingEvidence(
                description="A számlák és a fizetési felszólítások kézbesítésének igazolása.",
                why_needed="A fizetési határidő és a késedelem kezdetének megállapításához.",
                priority="high",
            )
        )
    missing.append(
        MissingEvidence(
            description="A felek teljes levelezése és a szerződés valamennyi melléklete.",
            why_needed="A felek álláspontjainak és a szerződéses feltételeknek a teljes körű áttekintéséhez.",
            priority="medium",
        )
    )
    missing.append(
        MissingEvidence(
            description="Az iratok tartalmi összevetése (ellentmondás-vizsgálat).",
            why_needed=(
                "A demó generátor nem végez ellentmondás-vizsgálatot; az ellentmondásokat ügyvédnek "
                "kell feltárnia."
            ),
            priority="low",
        )
    )
    return EvidenceOutput(items=items, missing_evidence=missing, contradictions=[])


# =========================================================================== generic heuristics (India)
# India-profile documents in English, Hindi and Marathi. The prose is English (design D15) whatever the case
# language; dates and amounts are read in the forms Indian documents use, with ASCII or Devanagari digits.
_DIGIT = "[0-9०-९]"
_NOT_DIGIT_BEFORE = "(?<![0-9०-९.])"
_YEAR = f"(?P<y>(?:19|20|१९|२०){_DIGIT}{{2}})(?![0-9०-९])"
_IN_DATE_NUMERIC_RE = re.compile(
    rf"{_NOT_DIGIT_BEFORE}(?P<d>{_DIGIT}{{1,2}})[./-](?P<m>{_DIGIT}{{1,2}})[./-]{_YEAR}"
)
_EN_MONTHS: dict[str, int] = {
    **{name.casefold(): number for number, name in enumerate(MONTH_NAMES["en"], start=1)},
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10,
    "nov": 11, "dec": 12,
}  # fmt: skip
_EN_MONTH_ALT = "|".join(sorted(_EN_MONTHS, key=len, reverse=True))
_IN_DATE_EN_DMY_RE = re.compile(
    rf"(?<![\w.])(?P<d>[0-3]?\d)(?:st|nd|rd|th)?\s+(?:of\s+)?(?P<m>{_EN_MONTH_ALT})\.?,?\s+{_YEAR}",
    re.IGNORECASE,
)
_IN_DATE_EN_MDY_RE = re.compile(
    rf"(?<![\w.])(?P<m>{_EN_MONTH_ALT})\.?\s+(?P<d>[0-3]?\d)(?:st|nd|rd|th)?,\s+{_YEAR}", re.IGNORECASE
)
_IN_DATE_EN_MONTH_RE = re.compile(rf"(?<![\w.])(?P<m>{_EN_MONTH_ALT})\.?,?\s+{_YEAR}", re.IGNORECASE)
_DEVA_MONTHS: dict[str, int] = {
    **{name: number for number, name in enumerate(MONTH_NAMES["hi"], start=1)},
    **{name: number for number, name in enumerate(MONTH_NAMES["mr"], start=1)},
    "फरवरी": 2, "सितम्बर": 9, "अक्तूबर": 10, "नवम्बर": 11, "दिसम्बर": 12, "आगस्ट": 8,
}  # fmt: skip
_DEVA_WORD_CHARS = "ऀ-ॣ०-ॿ"
_IN_DATE_DEVA_RE = re.compile(
    rf"(?<![{_DEVA_WORD_CHARS}\w])(?:(?P<d>{_DIGIT}{{1,2}})\s+)?"
    rf"(?P<m>{'|'.join(sorted(_DEVA_MONTHS, key=len, reverse=True))})(?![{_DEVA_WORD_CHARS}])\s*,?\s*{_YEAR}"
)
_IN_NUMBER = r"[0-9०-९]+(?:,[0-9०-९]{2,3})*(?:\.[0-9०-९]{1,2})?"
_IN_AMOUNT_PREFIX_RE = re.compile(
    rf"(?P<cur>₹|(?<![\w{_DEVA_WORD_CHARS}])(?:Rs\.?|INR|रु\.|रू\.))\s?(?P<num>{_IN_NUMBER})(?:/-)?",
    re.IGNORECASE,
)
_IN_AMOUNT_SUFFIX_RE = re.compile(
    rf"(?<![0-9०-९,.])(?P<num>{_IN_NUMBER})(?:/-)?\s?(?P<cur>रुपये|रुपए|रुपया|rupees)", re.IGNORECASE
)
# The currency word before the number ("रक्कम रुपये ४,५०,०००/-", "Rupees 1,25,000/-"), the usual drafting form.
# Tried after the suffix pattern, so in "५०,००० रुपये २० जुलै" the word stays with the amount before it.
_IN_AMOUNT_WORD_PREFIX_RE = re.compile(
    rf"(?<![\w{_DEVA_WORD_CHARS}])(?P<cur>रुपये|रुपए|रुपया|rupees)\s?(?P<num>{_IN_NUMBER})(?:/-)?", re.IGNORECASE
)
_IN_COMPANY_RE = re.compile(
    r"(?:[A-Z][\w&'’.-]*\s+){0,5}?[A-Z][\w&'’-]*\s+(?:Pvt\.\s+Ltd\.|Private\s+Limited|Ltd\.|Limited|LLP)"
)
_IN_PERSON_RE = re.compile(
    r"(?<![\w.])(?:Mr|Ms|Mrs|Shri|Smt)\.?\s+(?P<name>[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})"
)
_IN_LEADING_WORDS_RE = re.compile(r"^(?:(?:For|To|By|With|Of|The|And|From|M/s\.?|Messrs\.?)\s+)+")
_IN_ROLE_WORDS: tuple[str, ...] = (
    "complainant", "accused", "plaintiff", "defendant", "petitioner", "respondent", "applicant",
    "opposite party", "payee", "drawer", "drawee", "holder", "supplier", "customer", "proprietor",
    "director", "landlord", "tenant", "employer", "employee", "site supervisor", "supervisor",
    "accounts manager", "banker",
)  # fmt: skip
_IN_ROLE_RE = re.compile(r"\b(" + "|".join(_IN_ROLE_WORDS) + r")\b", re.IGNORECASE)
_IN_PARTY_MARKER_RE = re.compile(
    r"\b(?:complainant|accused|plaintiff|defendant|petitioner|respondent|applicant|payee|drawer|"
    r"our client|your client|my client)\b|\b(?:Pvt\. Ltd|Ltd|LLP)\.|अशील|अशिल|मुवक्किल|आरोपी|फिर्यादी|"
    r"परिवादी|वादी|प्रतिवादी",
    re.IGNORECASE,
)
_IN_CLAIM_RE = re.compile(
    r"call upon|demand|liable|liabilit|den(?:y|ies|ied)|disput|claim|\bowe|payable|refund|compensation|"
    r"damages|withdraw|reject|मागणी|नाकार|मान्य नाही|मांग|दावा|इनकार|अस्वीकार|जबाबदार|देणे लागत",
    re.IGNORECASE,
)
_IN_AMOUNT_KINDS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("cheque", "चेक", "धनादेश"), "Cheque amount"),
    (("balance",), "Balance due"),
    (("cash", "रोख", "नकद"), "Cash amount"),
    (("invoice", "बिल"), "Invoice amount"),
    (("total", "कुल", "एकूण"), "Total amount"),
    (("interest", "ब्याज", "व्याज"), "Interest"),
    (("compensation", "मुआवज", "भरपाई"), "Compensation"),
    (("fee",), "Fee"),
    (("salary", "wages", "वेतन", "पगार"), "Salary"),
    (("loan", "ऋण", "कर्ज"), "Loan amount"),
    (("debit", "credit"), "Account entry"),
)
_IN_DOC_TYPES: tuple[tuple[tuple[str, ...], str], ...] = (
    (
        ("legal notice", "legal_notice", "notice under section", "कानूनी नोटिस", "कायदेशीर नोटीस"),
        "legal notice",
    ),
    (("reply", "उत्तर", "जवाब"), "reply"),
    (("return memo", "return_memo", "परत ज्ञापन"), "cheque return memo"),
    (("statement of account", "statement_of_account", "ledger", "खाते उतारा"), "statement of account"),
    (("receipt", "पावती", "रसीद"), "receipt"),
    (("invoice", "बिल"), "invoice"),
    (("complaint", "फिर्याद", "परिवाद", "शिकायत"), "complaint"),
    (("plaint", "वादपत्र"), "plaint"),
    (("written statement", "लिखित कथन", "लेखी कैफियत"), "written statement"),
    (("affidavit", "शपथपत्र", "प्रतिज्ञापत्र"), "affidavit"),
    (("bail", "जमानत", "जामीन"), "bail application"),
    (("agreement", "contract", "करार", "अनुबंध"), "agreement"),
    (("judgment", "judgement", "order", "निर्णय", "आदेश", "निकाल"), "court order or judgment"),
    (("e-mail", "from:", "subject:"), "correspondence"),
)
_IN_UNKNOWN = "not determined (to be verified)"


def _in_fold(text: str) -> str:
    """Comparison form of India-profile text for keyword checks (digits ASCII, nukta removed, casefolded)."""
    return fold_match(text).casefold()


def _parse_in_date(match: re.Match[str], months: dict[str, int] | None) -> tuple[str, DatePrecision] | None:
    month_text = match.group("m")
    if months is _EN_MONTHS and month_text == "may":
        return None  # the modal verb, not the month
    try:
        year = int(match.group("y"))
        month = months[month_text.casefold().rstrip(".")] if months is not None else int(month_text)
        day_text = match.group("d")
        if day_text:
            return date(year, month, int(day_text)).isoformat(), "day"
        date(year, month, 1)
    except (KeyError, ValueError):
        return None
    return f"{year:04d}-{month:02d}", "month"


def _in_dates_in(text: str, offset: int) -> list[tuple[str, DatePrecision, int, int]]:
    """``(iso date, precision, start, end)`` of the dates in ``text`` (offsets shifted by ``offset``)."""
    found: list[tuple[str, DatePrecision, int, int]] = []
    taken: list[tuple[int, int]] = []
    patterns: tuple[tuple[re.Pattern[str], dict[str, int] | None], ...] = (
        (_IN_DATE_NUMERIC_RE, None),
        (_IN_DATE_EN_DMY_RE, _EN_MONTHS),
        (_IN_DATE_EN_MDY_RE, _EN_MONTHS),
        (_IN_DATE_DEVA_RE, _DEVA_MONTHS),
        (_IN_DATE_EN_MONTH_RE, _EN_MONTHS),
    )
    for regex, months in patterns:
        for match in regex.finditer(text):
            if any(match.start() < end and start < match.end() for start, end in taken):
                continue
            parsed = _parse_in_date(match, months)
            if parsed is None:
                continue
            taken.append((match.start(), match.end()))
            found.append((parsed[0], parsed[1], offset + match.start(), offset + match.end()))
    return sorted(found, key=lambda item: item[2])


def _in_amounts_in(text: str, offset: int) -> list[tuple[str, int, int]]:
    """``(amount with ASCII digits, start, end)`` of the rupee amounts in ``text`` (a currency sign or word
    is required: a bare number in a table is not taken for an amount)."""
    found: list[tuple[str, int, int]] = []
    for regex in (_IN_AMOUNT_PREFIX_RE, _IN_AMOUNT_SUFFIX_RE, _IN_AMOUNT_WORD_PREFIX_RE):
        for match in regex.finditer(text):
            if any(match.start() < end - offset and start - offset < match.end() for _, start, end in found):
                continue
            number = match.group("num").translate(DEVA_DIGITS).rstrip(".,")
            if not any(ch.isdigit() for ch in number):
                continue
            found.append((number, offset + match.start(), offset + match.end()))
    return sorted(found, key=lambda item: item[1])


def _in_amount_description(sentence: SentenceRef) -> str:
    lowered = _in_fold(sentence.text)
    kind = next(
        (label for needles, label in _IN_AMOUNT_KINDS if any(n in lowered for n in needles)), "Amount"
    )
    passage = sentence.passage
    return (
        f"{kind} in document {passage.document_ref} ({passage.page_label}); its nature must be checked in "
        "the context."
    )


def _in_role_near(text: str, start: int, end: int) -> str | None:
    after = _IN_ROLE_RE.search(text, end, min(len(text), end + 60))
    if after:
        return after.group(1).casefold()
    before = list(_IN_ROLE_RE.finditer(text, max(0, start - 40), start))
    return before[-1].group(1).casefold() if before else None


def _in_party_names(text: str) -> Iterator[tuple[str, int, int]]:
    """Companies (``… Pvt. Ltd.``, ``Ltd.``, ``LLP``) and persons with a title (``Mr.``, ``Shri`` …)."""
    for match in _IN_COMPANY_RE.finditer(text):
        yield _IN_LEADING_WORDS_RE.sub("", " ".join(match.group(0).split())), match.start(), match.end()
    for match in _IN_PERSON_RE.finditer(text):
        yield match.group("name"), match.start(), match.end()


def _generic_parties_in(ctx: DemoContext) -> list[Party]:
    client = str(ctx.case.get("client_name") or "").strip()
    opposing = str(ctx.case.get("opposing_party") or "").strip()
    parties: dict[str, Party] = {}
    for passage in ctx.passages:
        for name, start, end in _in_party_names(passage.text):
            key = normalize_for_match(name)
            if len(key) < 4 or any(key == known or key in known or known in key for known in parties):
                continue
            notes: list[str] = []
            if client and _matches_name(name, client):
                role = "client of the firm"
                notes.append("The firm's client according to the case record.")
            elif opposing and _matches_name(name, opposing):
                role = "opposing party"
                notes.append("The opposing party according to the case record.")
            else:
                role = _in_role_near(passage.text, start, end) or "party (role not determined)"
            notes.append("Name and role were picked out by keywords; to be verified.")
            sentence = _sentence_containing(passage, start, profile=INDIA_PROFILE)
            parties[key] = Party(
                name=name, role=role, details=" ".join(notes), sources=[sentence.quote((start, end))]
            )
            if len(parties) >= _MAX_PARTIES:
                break
        if len(parties) >= _MAX_PARTIES:
            break
    result = list(parties.values())
    for name, label in ((client, "client of the firm"), (opposing, "opposing party")):
        if name and not any(_matches_name(party.name, name) for party in result):
            result.append(
                Party(
                    name=name,
                    role=label,
                    details="Named in the case record; not found in the processed passages.",
                    sources=[],
                )
            )
    return result


def _generic_timeline_in(ctx: DemoContext) -> list[TimelineEvent]:
    events: list[tuple[str, int, TimelineEvent]] = []
    seen: set[tuple[str, str]] = set()
    for order, sentence in enumerate(iter_sentences(ctx.passages, profile=INDIA_PROFILE)):
        for iso, precision, start, end in _in_dates_in(sentence.text, sentence.start):
            source = sentence.quote((start, end))
            key = (iso, normalize_for_match(source.quote))
            if key in seen:
                continue
            seen.add(key)
            passage = sentence.passage
            description = f"{passage.document_ref} ({passage.page_label}): {shorten(sentence.text, 240)}"
            events.append(
                (
                    iso,
                    order,
                    TimelineEvent(
                        date=iso, date_precision=precision, description=description, sources=[source]
                    ),
                )
            )
    events.sort(key=lambda item: (item[0], item[1]))
    return [event for _, _, event in events[:_MAX_TIMELINE]]


def _generic_amounts_in(ctx: DemoContext) -> list[Amount]:
    amounts: list[Amount] = []
    seen: set[tuple[str, str]] = set()
    for sentence in iter_sentences(ctx.passages, profile=INDIA_PROFILE):
        for number, start, end in _in_amounts_in(sentence.text, sentence.start):
            source = sentence.quote((start, end))
            key = (number, normalize_for_match(source.quote))
            if key in seen:
                continue
            seen.add(key)
            amounts.append(
                Amount(
                    amount=number,
                    currency="INR",
                    description=_in_amount_description(sentence),
                    sources=[source],
                )
            )
            if len(amounts) >= _MAX_AMOUNTS:
                return amounts
    return amounts


def _claim_sentences_in(passages: Iterable[Passage]) -> Iterator[SentenceRef]:
    for sentence in iter_sentences(passages, profile=INDIA_PROFILE):
        text = sentence.text
        if _IN_CLAIM_RE.search(text) and (_IN_PARTY_MARKER_RE.search(text) or _in_amounts_in(text, 0)):
            yield sentence


def _claimant_in(sentence: SentenceRef, parties: Sequence[Party]) -> str:
    """The client or the opposing party named in the sentence, else a role word, else "not determined"."""
    for party in parties:
        if (
            party.role in ("client of the firm", "opposing party")
            and party.name
            and party.name in sentence.text
        ):
            return party.name
    role = _IN_ROLE_RE.search(sentence.text)
    return role.group(1) if role else _IN_UNKNOWN


def _generic_claims_in(ctx: DemoContext, parties: Sequence[Party]) -> list[Claim]:
    claims: list[Claim] = []
    seen: set[str] = set()
    for sentence in _claim_sentences_in(ctx.passages):
        source = sentence.quote()
        key = normalize_for_match(source.quote)
        if key in seen:
            continue
        seen.add(key)
        claims.append(
            Claim(
                description=f"Passage indicating a claim or position: “{shorten(sentence.text, 220)}” – a "
                "party's assertion, not an established fact; it needs the advocate's assessment.",
                claimant=_claimant_in(sentence, parties),
                sources=[source],
            )
        )
        if len(claims) >= _MAX_CLAIMS:
            break
    return claims


def _doc_type_in(document: DocumentPassages) -> str:
    haystack = _in_fold(document.filename + " " + " ".join(p.text[:400] for p in document.passages[:2]))
    for needles, label in _IN_DOC_TYPES:
        if any(needle in haystack for needle in needles):
            return label
    return "other document"


def _generic_overview_in(document: DocumentPassages) -> DocumentOverview:
    first = document.passages[0].text if document.passages else ""
    count = len(document.passages)
    return DocumentOverview(
        document_ref=document.ref,
        doc_type=_doc_type_in(document),
        summary=(
            f"{document.filename}: {count} {'passage was' if count == 1 else 'passages were'} analysed. "
            f"Beginning of the document: “{shorten(first, 160)}” (automatic excerpt, not a summary of its "
            "content)."
        ),
    )


def generic_facts_in(ctx: DemoContext) -> FactsOutput:
    """India profile: dates, rupee amounts, parties and claim passages, with English prose."""
    documents = group_by_document(ctx.passages)
    parties = _generic_parties_in(ctx)
    timeline = _generic_timeline_in(ctx)
    amounts = _generic_amounts_in(ctx)
    claims = _generic_claims_in(ctx, parties)
    title = str(ctx.case.get("title") or "").strip() or "the case"
    summary = (
        "Demo mode – a rule-based extract, not a statement of facts prepared by a language model. From "
        f"{len(documents)} document(s) of “{shorten(title, 120)}”, {len(ctx.passages)} passage(s) were "
        f"processed. The system picked out {len(timeline)} event(s) with a date, {len(amounts)} amount(s), "
        f"{len(parties)} party/parties and {len(claims)} passage(s) indicating a claim or position; every "
        "one has a verifiable source. The demo generator does not assess the legal significance of the "
        "events or how they relate, so the statement of facts must be prepared by the advocate."
    )
    open_questions = [
        "The legal relationship between the parties and the points in dispute cannot be determined "
        "automatically from the extracted passages – the advocate must review them."
    ]
    if not ctx.passages:
        open_questions.append("The case has no processed document, so no statement of facts can be prepared.")
    if ctx.passages and not timeline:
        open_questions.append("The documents contain no recognisable date; the order of events is unknown.")
    if ctx.passages and not amounts:
        open_questions.append("The documents contain no recognisable amount in rupees.")
    if ctx.passages and not [p for p in parties if p.sources]:
        open_questions.append("The parties cannot be identified automatically from the documents.")
    texts = NOTE_TEXTS["en"]
    open_questions.extend(_common_notes(ctx, texts, guidance_note=texts.guidance))
    return FactsOutput(
        case_summary=summary,
        parties=parties,
        timeline=timeline,
        amounts=amounts,
        claims=claims,
        documents=[_generic_overview_in(document) for document in documents],
        open_questions=open_questions,
    )


# Issue outlines keyed by words in the documents (English, and folded Hindi/Marathi). Every legal basis is a
# starting point only and carries "(to be verified)" (an Indian advocate must confirm it).
_IN_ISSUE_TEMPLATES: tuple[_IssueTemplate, ...] = (
    _IssueTemplate(
        ("cheque", "चेक", "धनादेश", "dishonour", "funds insufficient"),
        "Dishonour of a cheque",
        "The documents refer to a cheque and its dishonour. Whether the cheque was issued for a legally "
        "enforceable debt and whether the statutory conditions of a complaint are met must be examined.",
        (
            "Negotiable Instruments Act, 1881 s.138 (to be verified)",
            "Negotiable Instruments Act, 1881 s.139 presumption (to be verified)",
        ),
        (
            "The original cheque and the bank's return memo.",
            "Proof that the cheque was issued for a debt or liability (invoices, ledger, acknowledgments).",
        ),
    ),
    _IssueTemplate(
        ("notice", "नोटिस", "नोटीस", "नोटिशी"),
        "Statutory notice, its service and limitation",
        "The documents refer to a notice. When it was sent and served, and which time limits run from that "
        "date, must be examined.",
        (
            "Negotiable Instruments Act, 1881 s.138 provisos (b) and (c) (to be verified)",
            "Negotiable Instruments Act, 1881 s.142(1)(b) (to be verified)",
        ),
        ("Postal receipts and the tracking report or acknowledgment card of the notice.",),
    ),
    _IssueTemplate(
        ("invoice", "बिल", "balance due", "outstanding", "recovery", "भुगतान", "देणे", "बकाया"),
        "Recovery of the amount due",
        "The documents refer to invoices, payments or a balance due. Whether the amount is due, from when, "
        "and in which amount it can be recovered must be examined.",
        (
            "Indian Contract Act, 1872 s.73 (to be verified)",
            "CPC Order XXXVII summary suit (to be verified)",
            "Limitation Act, 1963 (to be verified)",
        ),
        ("Invoices, delivery receipts and the statement of account.",),
    ),
    _IssueTemplate(
        ("security", "सुरक्षा"),
        "Cheque given as security",
        "The documents say that a cheque was given as security. Whether a liability existed on the date of "
        "presentation must be examined.",
        ("Negotiable Instruments Act, 1881 s.139 presumption (to be verified)",),
        ("Documents showing when the liability arose and when the cheque was handed over.",),
    ),
    _IssueTemplate(
        ("cash", "रोख", "नकद", "part payment", "part-payment"),
        "Alleged payment",
        "The documents mention a payment, possibly in cash. Whether it was made, and how it affects the "
        "amount due and the amount demanded, must be examined.",
        ("Negotiable Instruments Act, 1881 s.56 endorsement of part payment (to be verified)",),
        ("The payee's cash book and bank statements; any receipt for the alleged payment.",),
    ),
    _IssueTemplate(
        ("quality", "defect", "inferior", "निकृष्ट", "खराबी", "दर्जा", "गुणवत्ता"),
        "Quality of the goods or services",
        "The documents refer to the quality of goods or services. Whether the goods were accepted and "
        "whether a complaint was made in time must be examined.",
        ("Sale of Goods Act, 1930 ss.41-42 acceptance (to be verified)",),
        ("Delivery receipts, inspection records and any written complaint about quality.",),
    ),
    _IssueTemplate(
        ("consumer", "ग्राहक", "उपभोक्ता", "deficiency in service"),
        "Consumer dispute",
        "The documents refer to a consumer relationship. The forum, the pecuniary jurisdiction and the "
        "remedies must be examined.",
        ("Consumer Protection Act, 2019 (to be verified)",),
        ("Proof of purchase, the complaint to the seller and its response.",),
    ),
    _IssueTemplate(
        ("bail", "जमानत", "जामीन", "arrest", "custody"),
        "Bail",
        "The documents refer to an arrest or bail. The applicable provisions and conditions must be "
        "examined.",
        ("Bharatiya Nagarik Suraksha Sanhita, 2023 s.480 (to be verified)",),
        ("The FIR, the arrest memo and the record of custody.",),
    ),
    _IssueTemplate(
        ("jurisdiction", "competent court", "court at", "न्यायालय"),
        "Jurisdiction of the court",
        "The documents name a court or a place. Territorial and pecuniary jurisdiction must be examined.",
        (
            "Negotiable Instruments Act, 1881 s.142(2) for cheque cases (to be verified)",
            "CPC ss.15-20 for civil suits (to be verified)",
        ),
        ("Documents showing where the payee's bank account is kept or where the cause of action arose.",),
    ),
    _IssueTemplate(
        ("interest", "ब्याज", "व्याज"),
        "Interest",
        "The documents refer to interest. Its basis, rate and starting date must be examined.",
        ("CPC s.34 (to be verified)",),
        ("The agreement or invoices that state the interest terms.",),
    ),
    _IssueTemplate(
        ("salary", "wages", "termination", "employment", "वेतन", "पगार"),
        "Employment claims",
        "The documents refer to employment. The claims and their time limits must be examined.",
        (),
        ("The appointment letter, salary slips and the termination letter.",),
    ),
)
_IN_COUNTER_ARGUMENT_TEXT = (
    "The demo generator does not identify the opposing party's possible arguments; the advocate must work "
    "them out."
)


def generic_issues_in(ctx: DemoContext) -> IssuesOutput:
    """India profile: keyword-driven issue outlines, English prose, every legal basis "(to be verified)"."""
    issues: list[Issue] = []
    for template in _IN_ISSUE_TEMPLATES:
        hits = _sentences_with(ctx.passages, template.needles, 2, profile=INDIA_PROFILE)
        if not hits:
            continue
        issues.append(
            Issue(
                title=template.title,
                description=template.description,
                legal_basis=list(template.legal_basis),
                position_strength="unclear",
                supporting_points=[
                    Point(
                        text=f"Relevant passage: {hit.passage.document_ref}, {hit.passage.page_label}. Its "
                        "content must be assessed by the advocate.",
                        sources=[hit.quote()],
                    )
                    for hit in hits
                ],
                counter_arguments=[Point(text=_IN_COUNTER_ARGUMENT_TEXT, sources=[])],
                evidence_needed=list(template.evidence_needed),
            )
        )
    if not issues:
        first = next(iter_sentences(ctx.passages, profile=INDIA_PROFILE), None)
        issues.append(
            Issue(
                title="Subject matter of the dispute",
                description=(
                    "The system found no keyword of a known legal issue in the documents; the advocate must "
                    "determine what the dispute is about."
                ),
                legal_basis=[],
                position_strength="unclear",
                supporting_points=(
                    [Point(text="The opening passage of the documents.", sources=[first.quote()])]
                    if first
                    else []
                ),
                counter_arguments=[Point(text=_IN_COUNTER_ARGUMENT_TEXT, sources=[])],
                evidence_needed=["The complete case file and the client's account of the facts."],
            )
        )
    issues, guidance_note = rank_by_guidance(issues, ctx, language="en")
    notes = _common_notes(ctx, NOTE_TEXTS["en"], guidance_note=guidance_note)
    assessment = (
        "Demo mode – a preliminary, automatically generated outline, not a legal opinion. The rule-based "
        "generator does not classify anything legally: the issues below are selected by keywords found in "
        "the documents, the statutory references are only starting points (to be verified), and the strength "
        "of each position is therefore “unclear”. Assessing the issues is the advocate's task."
    )
    if notes:
        assessment += "".join(f" {note}" for note in notes)
    return IssuesOutput(overall_assessment=assessment, issues=issues)


def generic_evidence_in(ctx: DemoContext) -> EvidenceOutput:
    """India profile: claim passages as partly supported items, and the usual missing evidence."""
    items: list[EvidenceItem] = []
    seen: set[str] = set()
    for sentence in _claim_sentences_in(ctx.passages):
        source = sentence.quote()
        key = normalize_for_match(source.quote)
        if key in seen:
            continue
        seen.add(key)
        items.append(
            EvidenceItem(
                claim=f"“{shorten(sentence.text, 240)}”",
                status="partially_supported",
                sources=[source],
                gap=(
                    "The passage only shows that the statement was made (it may be the party's own "
                    "statement); no independent evidence supports it automatically."
                ),
                recommended_evidence="Documents, witness statements or an expert report supporting it.",
            )
        )
        if len(items) >= _MAX_EVIDENCE_ITEMS:
            break
    if not items:
        items.append(
            EvidenceItem(
                claim="No statement to be proved could be picked out of the documents automatically.",
                status="unsupported",
                sources=[],
                gap="The demo generator found no passage indicating a claim or position.",
                recommended_evidence="The client's account of the facts and the documents supporting it.",
            )
        )
    text = _in_fold(" ".join(passage.text for passage in ctx.passages))
    missing: list[MissingEvidence] = []
    if any(needle in text for needle in ("cheque", "चेक", "धनादेश")):
        missing.append(
            MissingEvidence(
                description="The original cheque and the bank's cheque return memo.",
                why_needed="A complaint about a dishonoured cheque is filed with the originals.",
                priority="high",
            )
        )
        missing.append(
            MissingEvidence(
                description=(
                    "Proof of delivery of the statutory notice (postal tracking report or acknowledgment "
                    "card)."
                ),
                why_needed="The time for payment and the cause of action run from the date of service.",
                priority="high",
            )
        )
    if any(needle in text for needle in ("invoice", "बिल", "payment", "भुगतान", "देणे")):
        missing.append(
            MissingEvidence(
                description="The invoices, delivery receipts and the statement of account.",
                why_needed="To prove the debt or liability and the amount due.",
                priority="high",
            )
        )
    missing.append(
        MissingEvidence(
            description="The complete correspondence between the parties and all annexures.",
            why_needed="To review the parties' positions and the terms they agreed in full.",
            priority="medium",
        )
    )
    missing.append(
        MissingEvidence(
            description="A comparison of the documents for contradictions.",
            why_needed=(
                "The demo generator does not compare documents; the advocate must look for contradictions."
            ),
            priority="low",
        )
    )
    return EvidenceOutput(items=items, missing_evidence=missing, contradictions=[])


# =========================================================================== registered generators
def legal_profile(ctx: DemoContext) -> str:
    """The firm's legal profile from ``extras`` (design Appendix C); calls without it are Hungarian."""
    return INDIA_PROFILE if ctx.extras.get("legal_profile") == INDIA_PROFILE else "hu"


def _sample_match(ctx: DemoContext) -> SampleCaseMatch | None:
    match = recognize_sample_case(ctx.passages, legal_profile(ctx))
    if match is not None:
        logger.info(
            "ai.demo.sample_case_recognized",
            extra={"documents": len(match.by_filename), "set": match.fixtures.fixture_set},
        )
    return match


def _log_dropped(match: SampleCaseMatch, step: str) -> None:
    if match.dropped_sources:
        logger.info(
            "ai.demo.sample_sources_unresolved", extra={"step": step, "dropped": match.dropped_sources}
        )


@register_structured(FactsOutput)
def generate_facts(ctx: DemoContext, instruction: str) -> FactsOutput:
    match = _sample_match(ctx)
    if match is None:
        return generic_facts_in(ctx) if legal_profile(ctx) == INDIA_PROFILE else generic_facts(ctx)
    output = sample_facts(match, ctx)
    _log_dropped(match, "facts")
    return output


@register_structured(IssuesOutput)
def generate_issues(ctx: DemoContext, instruction: str) -> IssuesOutput:
    match = _sample_match(ctx)
    if match is None:
        return generic_issues_in(ctx) if legal_profile(ctx) == INDIA_PROFILE else generic_issues(ctx)
    output = sample_issues(match, ctx)
    _log_dropped(match, "issues")
    return output


@register_structured(EvidenceOutput)
def generate_evidence(ctx: DemoContext, instruction: str) -> EvidenceOutput:
    match = _sample_match(ctx)
    if match is None:
        return generic_evidence_in(ctx) if legal_profile(ctx) == INDIA_PROFILE else generic_evidence(ctx)
    output = sample_evidence(match, ctx)
    _log_dropped(match, "evidence")
    return output


def fixture_sources_by_document(fixture_set: str = "hu") -> dict[str, list[str]]:
    """``{sample filename: [quotes]}`` of every fixture source of one set (documentation and tests)."""
    result: dict[str, list[str]] = {}
    for _, source in load_sample_fixtures(fixture_set).iter_sources():
        result.setdefault(source.doc, []).append(source.quote)
    return result


__all__ = [
    "DEVA_DIGITS",
    "FIXTURE_SETS",
    "INDIA_PROFILE",
    "IN_STOPWORDS",
    "NOTE_TEXTS",
    "TERM_GLOSSARY",
    "DocumentPassages",
    "NoteTexts",
    "SampleCaseMatch",
    "SampleFixtures",
    "SentenceRef",
    "cluster_prefix",
    "find_verbatim",
    "fixture_sources_by_document",
    "generate_evidence",
    "generate_facts",
    "generate_issues",
    "generic_evidence",
    "generic_evidence_in",
    "generic_facts",
    "generic_facts_in",
    "generic_issues",
    "generic_issues_in",
    "group_by_document",
    "guidance_keywords",
    "iter_sentences",
    "legal_profile",
    "load_sample_fixtures",
    "locate_quote",
    "missing_optional_notes",
    "rank_by_guidance",
    "recognize_sample_case",
    "sample_evidence",
    "sample_facts",
    "sample_issues",
    "sentence_spans",
    "shorten",
    "split_sentences",
    "term_counts",
    "term_key",
    "term_keys",
    "window_span",
]
