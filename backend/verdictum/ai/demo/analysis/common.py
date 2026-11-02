"""Building blocks shared by the sample-case outputs and the heuristics of both profiles.

The passages of a request grouped per document, quotes located in them, sentences with their offsets
(:class:`SentenceRef`), the limits of the generic outputs and the issue outline template.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass

from verdictum.ai.demo.text import INDIA_PROFILE, find_verbatim, sentence_spans, window_span
from verdictum.ai.provider import Passage
from verdictum.ai.schemas.common import SourceRef
from verdictum.ai.verification import normalize_for_match
from verdictum.text.scripts import fold_match

MAX_QUOTE_CHARS = 300
MIN_FRAGMENT_CHARS = 25
MIN_FRAGMENT_WORDS = 4
MIN_SENTENCE_CHARS = 15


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


# =========================================================================== limits of the generic outputs
_MAX_TIMELINE = 30
_MAX_AMOUNTS = 20
_MAX_PARTIES = 12
_MAX_CLAIMS = 12
_MAX_EVIDENCE_ITEMS = 8


# =========================================================================== sentences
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


def _matches_name(candidate: str, name: str) -> bool:
    a, b = normalize_for_match(candidate), normalize_for_match(name)
    return bool(a) and bool(b) and (a in b or b in a)


def _sentence_containing(passage: Passage, index: int, *, profile: str = "hu") -> SentenceRef:
    for start, end in sentence_spans(passage.text, profile=profile):
        if start <= index < end:
            return SentenceRef(passage=passage, start=start, end=end)
    return SentenceRef(passage=passage, start=0, end=len(passage.text))


# =========================================================================== issue outlines
@dataclass(frozen=True)
class _IssueTemplate:
    needles: tuple[str, ...]
    title: str
    description: str
    legal_basis: tuple[str, ...]
    evidence_needed: tuple[str, ...]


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


def _in_fold(text: str) -> str:
    """Comparison form of India-profile text for keyword checks (digits ASCII, nukta removed, casefolded)."""
    return fold_match(text).casefold()
