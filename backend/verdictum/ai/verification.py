"""Server-side grounding verification of model output (spec §8).

Every ``{ref, quote}`` the model returns is checked against the text of the passage the ref points to:

1. unknown ref (not part of this request) -> unverified, score 0;
2. normalised quote is a substring of the normalised passage -> verified, score 100;
3. quotes shorter than :data:`MIN_FUZZY_QUOTE_CHARS` normalised characters must match exactly;
4. otherwise a fuzzy match (rapidfuzz ``partial_ratio`` >= :data:`FUZZY_THRESHOLD`) tolerates OCR noise and
   minor transcription slips — but only if the matched region contains exactly the same numbers and the same
   number of negations as the quote, and no Devanagari word of the quote stands in the region with (or
   without) a negating prefix. Without these guards a one-digit change of an amount ("5 000 000" ->
   "8 000 000"), an inserted/dropped "nem" / "नाही", or an antonym that differs by one prefix
   (``वैध``/``अवैध``) scores well above 90 and would be shown as verified.

A quote longer than the passage is compared with the full ``ratio`` (a ``partial_ratio`` would align the
passage *inside* the quote and verify fabricated text appended to a real sentence).

Matching is script-aware without a language parameter: Devanagari spelling variants that look the same to a
reader (Devanagari digits, the nukta, chandrabindu, the nukta letters) are folded on both sides
(``text.scripts.fold_match``), and words are :data:`~verdictum.text.scripts.WORD_RE` tokens, which keep a
Devanagari word whole. Hungarian and English text contains none of the folded characters, so their outcomes
are unchanged.

Verification proves that the quoted text exists in the cited passage. Whether it supports the statement is
for the reviewing lawyer — which is why unverified and unsourced items are flagged in the UI.
"""

from __future__ import annotations

import html
import re
import unicodedata
import uuid
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel
from rapidfuzz import fuzz

from verdictum.ai.context import INVISIBLE_CODEPOINTS, RefMap
from verdictum.text.lexicon import DEVA_NEGATING_PREFIXES, HI_NEGATIONS, MR_NEGATIONS
from verdictum.text.scripts import WORD_RE, fold_match, grapheme_clusters, is_mark, script_counts

FUZZY_THRESHOLD = 90.0
MIN_FUZZY_QUOTE_CHARS = 12
MAX_FUZZY_QUOTE_CHARS = 1000  # longer quotes must match exactly (bounds CPU per source)
MAX_SOURCES_PER_ITEM = 20

Support = Literal["supported", "unverified", "no_source"]

_SOFT_HYPHEN = 0x00AD
_INVISIBLE = dict.fromkeys((_SOFT_HYPHEN, *INVISIBLE_CODEPOINTS), None)
_QUOTES_AND_DASHES = str.maketrans(
    {
        **dict.fromkeys("„“”‟«»‹›‚‘’‛′″`´'\"", '"'),
        **dict.fromkeys("‐‑‒–—―−⁃", "-"),
    }
)
_WORD_CHAR = WORD_RE.pattern.removesuffix("+")  # one word character: \w plus combining and Devanagari signs
_LINE_BREAK_HYPHEN_RE = re.compile("(?<=" + _WORD_CHAR + ")[-‐‑][^\\S\\n]*\\n\\s*(?=" + _WORD_CHAR + ")")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
_WHITESPACE_RE = re.compile(r"\s+")
_DIGIT_GROUP_SEPARATOR_RE = re.compile(r"(?<=\d)[ .](?=\d{3}(?!\d))")
# Indian (4,50,000) and Western (1,250,000) grouping commas; "5,50" and "1.250.000,50" are left alone.
_GROUPING_COMMA_RE = re.compile(r"(?<=\d),(?=(?:\d{2},)*\d{3}(?!\d))")
_NUMBER_RE = re.compile(r"\d+")
NEGATIONS = frozenset(
    {
        "nem", "ne", "sem", "se", "nincs", "nincsen", "nincsenek", "sincs", "sincsenek", "soha", "sosem",
        "semmi", "semmilyen", "sehol", "senki", "nélkül", "hiányában",
        "not", "no", "never", "none", "nor", "without",
    }
    # Hindi and Marathi (lexicon, verify), folded like the text they are compared with. Devanagari words
    # cannot collide with Hungarian or English ones.
    | {fold_match(word) for word in HI_NEGATIONS | MR_NEGATIONS}
)  # fmt: skip
_NEGATING_PREFIXES = tuple(fold_match(prefix) for prefix in DEVA_NEGATING_PREFIXES)


def normalize_for_match(text: str) -> str:
    """Canonical form for quote matching.

    html-unescape (the bundle is XML-escaped), NFKC, drop soft hyphens and invisible characters, fold
    Devanagari spelling variants (``fold_match``: every decimal digit to ASCII, nukta removed, chandrabindu to
    anusvara, the nukta letters to their base letters), re-join words hyphenated across a line break, unify
    quote characters and dashes, collapse whitespace, casefold. Diacritics are preserved: ``ő``/``ű`` never
    match ``o``/``u``.
    """
    value = html.unescape(text)
    value = unicodedata.normalize("NFKC", value)
    value = value.translate(_INVISIBLE)
    value = fold_match(value)
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    value = _LINE_BREAK_HYPHEN_RE.sub("", value)
    value = value.translate(_QUOTES_AND_DASHES)
    value = _CONTROL_RE.sub(" ", value)
    value = _WHITESPACE_RE.sub(" ", value).strip()
    return value.casefold()


@dataclass(frozen=True)
class VerifiedSource:
    ref: str
    quote: str
    verified: bool
    score: float
    chunk_id: str | None = None
    document_id: str | None = None
    filename: str | None = None
    page_no: int | None = None
    label: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "ref": self.ref,
            "quote": self.quote,
            "verified": self.verified,
            "score": self.score,
            "chunk_id": self.chunk_id,
            "document_id": self.document_id,
            "filename": self.filename,
            "page_no": self.page_no,
            "label": self.label,
        }


def _numbers(text: str) -> Counter[str]:
    """Numbers with their grouping removed: ``5 000 000``, ``5.000.000``, ``4,50,000`` and ``450,000`` each
    read as one number (``1,500`` is therefore ``1500``, on both sides of the comparison)."""
    value = _GROUPING_COMMA_RE.sub("", _DIGIT_GROUP_SEPARATOR_RE.sub("", text))
    return Counter(_NUMBER_RE.findall(value))


def _negation_count(text: str) -> int:
    return sum(1 for word in WORD_RE.findall(text) if word in NEGATIONS)


def _devanagari_words(text: str) -> Counter[str]:
    return Counter(word for word in WORD_RE.findall(text) if script_counts(word)[1])


def _has_negating_prefix_swap(quote: str, region: str) -> bool:
    """True when a Devanagari word of the quote stands in the region with a negating prefix (quote ``वैध``,
    region ``अवैध``), or without one (quote ``अस्वीकार``, region ``स्वीकार``).

    Compared are the words that the quote and the region do not share (multisets), so a region that has both
    words, like the quote, passes. The unprefixed word must have at least two grapheme clusters and start
    with a base letter (not inside a cluster), which keeps short words and accidental splits out.
    """
    missing = _devanagari_words(quote) - _devanagari_words(region)
    if not missing:
        return False
    extra = _devanagari_words(region) - _devanagari_words(quote)
    for word in missing:
        for prefix in _NEGATING_PREFIXES:
            if prefix + word in extra and grapheme_clusters(word) >= 2:
                return True
            rest = word.removeprefix(prefix)
            if rest != word and rest in extra and not is_mark(rest[0]) and grapheme_clusters(rest) >= 2:
                return True
    return False


def _expand_to_words(text: str, start: int, end: int) -> str:
    """``text[start:end]`` widened to whole words."""
    while start > 0 and not text[start - 1].isspace():
        start -= 1
    while end < len(text) and not text[end].isspace():
        end += 1
    return text[start:end]


def _guards_pass(quote: str, region: str) -> bool:
    """Numbers and negations must be identical between the quote and the matched region, and no Devanagari
    word may have turned into its negated form (or back)."""
    quote_numbers = _numbers(quote)
    region_numbers = _numbers(region)
    if any(region_numbers[number] < count for number, count in quote_numbers.items()):
        return False
    if _negation_count(quote) != _negation_count(region):
        return False
    return not _has_negating_prefix_swap(quote, region)


def match_score(quote: str, passage: str) -> tuple[bool, float]:
    """``(verified, score)`` for a quote against a passage text (both raw; normalised here)."""
    nq = normalize_for_match(quote)
    nt = normalize_for_match(passage)
    if not nq or not nt:
        return False, 0.0
    if nq in nt:
        return True, 100.0
    if len(nq) > MAX_FUZZY_QUOTE_CHARS:
        return False, 0.0
    if len(nq) <= len(nt):
        alignment = fuzz.partial_ratio_alignment(nq, nt)
        if alignment is None:
            return False, 0.0
        score = float(alignment.score)
        region = _expand_to_words(nt, alignment.dest_start, alignment.dest_end)
    else:
        score = float(fuzz.ratio(nq, nt))
        region = nt
    score = round(score, 1)
    if len(nq) < MIN_FUZZY_QUOTE_CHARS:
        return False, score
    return score >= FUZZY_THRESHOLD and _guards_pass(nq, region), score


def _lookup_text(chunk_texts: Mapping[Any, str], chunk_id: uuid.UUID) -> str | None:
    text = chunk_texts.get(chunk_id)
    if text is None:
        text = chunk_texts.get(str(chunk_id))
    return text


def verify_source(ref: Any, quote: Any, ref_map: RefMap, chunk_texts: Mapping[Any, str]) -> VerifiedSource:
    """Verify one ``{ref, quote}`` against the passage ``ref`` points to (see module docstring)."""
    ref_text = ref if isinstance(ref, str) else ""
    quote_text = quote if isinstance(quote, str) else ""
    entry = ref_map.get(ref_text)
    if entry is None:
        return VerifiedSource(ref=ref_text, quote=quote_text, verified=False, score=0.0)
    passage = _lookup_text(chunk_texts, entry.chunk_id)
    verified, score = match_score(quote_text, passage) if passage is not None else (False, 0.0)
    return VerifiedSource(
        ref=entry.ref,
        quote=quote_text,
        verified=verified,
        score=score,
        chunk_id=str(entry.chunk_id),
        document_id=str(entry.document_id),
        filename=entry.filename,
        page_no=entry.page_no,
        label=entry.label,
    )


def support_of(sources: list[VerifiedSource]) -> Support:
    if not sources:
        return "no_source"
    return "supported" if any(source.verified for source in sources) else "unverified"


def verify_sources(raw_sources: Any, ref_map: RefMap, chunk_texts: Mapping[Any, str]) -> list[VerifiedSource]:
    """Verify a list of ``{ref, quote}`` dicts (or ``SourceRef``); malformed items and duplicates dropped."""
    results: list[VerifiedSource] = []
    seen: set[tuple[str, str]] = set()
    if not isinstance(raw_sources, list):
        return results
    for item in raw_sources:
        if isinstance(item, BaseModel):
            item = item.model_dump()
        if not isinstance(item, Mapping):
            continue
        ref, quote = item.get("ref"), item.get("quote")
        key = (str(ref), str(quote))
        if key in seen:
            continue
        seen.add(key)
        results.append(verify_source(ref, quote, ref_map, chunk_texts))
        if len(results) >= MAX_SOURCES_PER_ITEM:
            break
    return results


def annotate(
    output: Mapping[str, Any] | BaseModel, ref_map: RefMap, chunk_texts: Mapping[Any, str]
) -> dict[str, Any]:
    """Return a copy of ``output`` where every ``sources`` list holds verified sources (dicts) and its owner
    gets ``support``; adds top-level ``review = {items_total, supported, unverified, no_source}``."""
    data: Mapping[str, Any] = output.model_dump(mode="json") if isinstance(output, BaseModel) else output
    counts: Counter[str] = Counter()

    def walk(value: Any) -> Any:
        if isinstance(value, Mapping):
            result: dict[str, Any] = {}
            for key, item in value.items():
                if key == "sources" and isinstance(item, list):
                    verified = verify_sources(item, ref_map, chunk_texts)
                    result["sources"] = [source.to_dict() for source in verified]
                    support = support_of(verified)
                    result["support"] = support
                    counts[support] += 1
                elif key == "support" and "sources" in value:
                    continue  # recomputed above; never trust a model- or client-supplied value
                else:
                    result[key] = walk(item)
            return result
        if isinstance(value, list):
            return [walk(item) for item in value]
        return value

    annotated: dict[str, Any] = walk(dict(data))
    annotated.pop("review", None)
    annotated["review"] = {
        "items_total": sum(counts.values()),
        "supported": counts["supported"],
        "unverified": counts["unverified"],
        "no_source": counts["no_source"],
    }
    return annotated


def prompt_view(annotated: Mapping[str, Any]) -> dict[str, Any]:
    """A verified result reduced to what may be shown to the model in a later step's prompt.

    Database ids, file names, scores and refs are removed (refs belong to the selection they were made for
    and must not leak into another request); each ``sources`` list keeps only the quotes that were verified,
    as ``[{"quote": ...}]``. ``support`` and ``review`` bookkeeping is dropped.
    """

    def walk(value: Any) -> Any:
        if isinstance(value, Mapping):
            result: dict[str, Any] = {}
            for key, item in value.items():
                if key == "sources" and isinstance(item, list):
                    result["sources"] = [
                        {"quote": source["quote"]}
                        for source in item
                        if isinstance(source, Mapping) and source.get("verified") is True
                    ]
                elif key in ("support", "review") and ("sources" in value or key == "review"):
                    continue
                else:
                    result[key] = walk(item)
            return result
        if isinstance(value, list):
            return [walk(item) for item in value]
        return value

    view: dict[str, Any] = walk(dict(annotated))
    return view
