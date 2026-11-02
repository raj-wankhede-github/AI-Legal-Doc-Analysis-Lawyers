"""The case passages as units (lines and sentences), and the helpers both profiles share.

A :class:`Corpus` cuts the passages into units (footers dropped, wrapped lines joined); :meth:`Corpus.find`
returns the best unit matching some patterns as a :class:`Hit`, whose quote is a verbatim excerpt of the
unit checked with :func:`~verdictum.ai.verification.match_score`. ``profile="in"`` uses the India
footers and the danda-aware sentence split.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date

from verdictum.ai.demo.text import INDIA_PROFILE
from verdictum.ai.demo.text import split_sentences as split_sentences_by_profile
from verdictum.ai.provider import Passage
from verdictum.ai.schemas.common import SourceRef
from verdictum.ai.verification import match_score

MAX_QUOTE = 300
MONTHS = (
    "január",
    "február",
    "március",
    "április",
    "május",
    "június",
    "július",
    "augusztus",
    "szeptember",
    "október",
    "november",
    "december",
)
_MONTH_ALT = "|".join(MONTHS)
DATE_RE = re.compile(rf"(?<!\d)(\d{{4}})\. ?({_MONTH_ALT}) (\d{{1,2}})\.?(?:-[a-záéíóöőúüű]{{1,6}})?(?![\w])")
FOOTER_RE = re.compile(r"Fiktív mintadokumentum|\|\s*\d+\.\s*oldal\s*/\s*\d+")
_HYPHEN_BREAK_RE = re.compile(r"(?<=\w)[-‐‑][^\S\n]*\n\s*(?=\w)")
_WS_RE = re.compile(r"\s+")
_SENTENCE_END_RE = re.compile(r"[.!?…][\"”’)]*(\s+)")
_CLAUSE_NO_RE = re.compile(r"\d{1,2}(?:\.\d{1,2})*\.\s")
_WORD_RE = re.compile(r"\w+")
ABBREVIATIONS = frozenset(
    {
        "kft", "zrt", "bt", "nyrt", "kkt", "ptk", "pp", "mt", "itv", "dr", "pl", "stb", "ún", "u", "sz", "kb",
        "cg", "korm", "tv", "törv", "ill", "vö", "ifj", "id", "özv", "hrsz", "ker", "krt", "em", "db", "tel",
        "jan", "febr", "márc", "ápr", "jún", "júl", "aug", "szept", "okt", "nov", "dec", "s.k", "sk", "ld",
    }
)  # fmt: skip
_STOPWORDS = frozenset(
    {
        "hogy", "egy", "nem", "van", "volt", "mint", "vagy", "csak", "már", "még", "meg", "ami", "aki",
        "amely",
        "ezt", "azt", "itt", "ott", "pedig", "illetve", "valamint", "továbbá", "szerint", "alapján", "között",
        "után", "előtt", "miatt", "kell", "lehet", "kérem", "kérjük", "legyen", "részletesebben", "írd",
        "írja", "szakasz", "szakaszt", "bekezdés", "the", "and", "for", "with", "that", "this", "from", "are",
    }
)  # fmt: skip


# =========================================================================== small helpers
def collapse(text: str) -> str:
    return _WS_RE.sub(" ", text).strip()


def parse_date(match: re.Match[str] | None) -> date | None:
    if match is None:
        return None
    try:
        return date(int(match.group(1)), MONTHS.index(match.group(2)) + 1, int(match.group(3)))
    except (ValueError, IndexError):
        return None


def stems(text: str) -> set[str]:
    result: set[str] = set()
    for word in _WORD_RE.findall(text.casefold()):
        if word in _STOPWORDS or len(word) < 4 or word.isdigit():
            continue
        result.add(word[:6])
    return result


def is_heading(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return (
        6 <= len(text) <= 90 and len(letters) >= 5 and sum(c.isupper() for c in letters) / len(letters) > 0.7
    )


def split_sentences(text: str) -> list[str]:
    """Hungarian-aware sentence split: abbreviations, dates and ``15.)`` style numbers end no sentence."""
    parts: list[str] = []
    start = 0
    for match in _SENTENCE_END_RE.finditer(text):
        nxt = text[match.end() : match.end() + 1]
        if not nxt:
            continue
        rest = text[match.end() :]
        if nxt.isdigit():
            if not _CLAUSE_NO_RE.match(rest):
                continue
        elif not (nxt.isupper() or nxt in '„"('):
            continue
        before = text[start : match.start()]
        token_match = re.search(r"(\S+)$", before)
        token = token_match.group(1).lstrip('(„"').lower() if token_match else ""
        # Abbreviations, roman numerals and anything ending in a digit (dates "2026. július 14.",
        # references "191/2009.", clause numbers "4.4.") do not end a sentence.
        if token in ABBREVIATIONS or re.fullmatch(r"[ivxlc]+", token) or token[-1:].isdigit():
            continue
        parts.append(text[start : match.start(1)])
        start = match.end()
    parts.append(text[start:])
    return [p for p in (collapse(x) for x in parts) if p]


# =========================================================================== corpus
@dataclass(frozen=True)
class Unit:
    order: int
    passage: Passage
    text: str
    kind: str  # "line" | "sentence"
    line_no: int = -1


@dataclass(frozen=True)
class Hit:
    unit: Unit
    spans: tuple[tuple[int, int], ...]
    matches: tuple[re.Match[str], ...]

    @property
    def text(self) -> str:
        return self.unit.text

    def captured(self, index: int = 0, group: int = 1) -> str:
        """Capture ``group`` of the match of the ``index``-th find() pattern."""
        return self.matches[index].group(group)

    def date_near(self, anchor: Pattern) -> date | None:
        """The date in the unit closest to the first match of ``anchor`` (e.g. the date the plans arrived,
        not the contractual deadline mentioned in the same sentence)."""
        anchor_match = _compile(anchor).search(self.unit.text)
        dates = list(DATE_RE.finditer(self.unit.text))
        if not dates:
            return None
        if anchor_match is None:
            return parse_date(dates[0])
        center = (anchor_match.start() + anchor_match.end()) // 2
        best = min(dates, key=lambda m: abs((m.start() + m.end()) // 2 - center))
        return parse_date(best)

    def quote(self) -> str:
        text = self.unit.text
        if len(text) <= MAX_QUOTE:
            return text
        start = min(s for s, _ in self.spans)
        end = max(e for _, e in self.spans)
        if end - start > MAX_QUOTE:
            start, end = self.spans[0]
        slack = MAX_QUOTE - (end - start)
        left = max(0, start - slack // 2)
        right = min(len(text), left + MAX_QUOTE)
        left = max(0, right - MAX_QUOTE)
        if left > 0:
            space = text.find(" ", left)
            left = space + 1 if 0 <= space < start else left
        if right < len(text):
            space = text.rfind(" ", end, right)
            right = space if space > end else right
        return text[left:right].strip()

    def source(self) -> SourceRef | None:
        for candidate in (self.quote(), self.unit.text[:MAX_QUOTE]):
            verified, _ = match_score(candidate, self.unit.passage.text)
            if verified:
                return SourceRef(ref=self.unit.passage.ref, quote=candidate)
        return None


Pattern = re.Pattern[str] | str


def _compile(pattern: Pattern) -> re.Pattern[str]:
    return pattern if isinstance(pattern, re.Pattern) else re.compile(pattern, re.IGNORECASE)


class Corpus:
    """Lines and sentences of the passages, in document order. ``profile="in"``: India-profile documents
    (the danda-aware sentence split and the Indian samples' fictional-notice footers)."""

    def __init__(self, passages: Sequence[Passage], *, profile: str = "hu") -> None:
        self.passages = list(passages)
        self.profile = profile
        self.units: list[Unit] = []
        self.lines_by_passage: dict[str, list[Unit]] = {}
        india = profile == INDIA_PROFILE
        footer = IN_FOOTER_RE if india else FOOTER_RE
        sentences_of = split_sentences_in if india else split_sentences
        seen: set[tuple[str, str]] = set()
        for passage in self.passages:
            lines: list[Unit] = []
            blocks: list[list[str]] = [[]]
            for line_no, raw in enumerate(passage.text.replace("\r\n", "\n").replace("\r", "\n").split("\n")):
                if not raw.strip() or footer.search(raw):
                    blocks.append([])
                    continue
                blocks[-1].append(raw)
                text = collapse(raw)
                if len(text) >= 3 and (passage.ref, text) not in seen:
                    unit = Unit(len(self.units), passage, text, "line", line_no)
                    self.units.append(unit)
                    lines.append(unit)
                    seen.add((passage.ref, text))
            self.lines_by_passage[passage.ref] = lines
            for block in blocks:
                if not block:
                    continue
                joined = _HYPHEN_BREAK_RE.sub("", "\n".join(block))
                for sentence in sentences_of(joined):
                    if len(sentence) >= 3 and (passage.ref, sentence) not in seen:
                        self.units.append(Unit(len(self.units), passage, sentence, "sentence"))
                        seen.add((passage.ref, sentence))
        # Units are appended passage by passage, so ``order`` is document order.

    def find(
        self,
        *patterns: Pattern,
        prefer: Sequence[Pattern] = (),
        exclude: Pattern | None = None,
        units: Iterable[Unit] | None = None,
    ) -> Hit | None:
        """Best unit matching all ``patterns`` (scored by ``prefer`` matches, short units, document order)."""
        compiled = [_compile(p) for p in patterns]
        preferred = [_compile(p) for p in prefer]
        excluded = _compile(exclude) if exclude is not None else None
        best: tuple[tuple[int, int, int], Hit] | None = None
        for unit in units if units is not None else self.units:
            if excluded is not None and excluded.search(unit.text):
                continue
            matches = [p.search(unit.text) for p in compiled]
            if not all(matches):
                continue
            found = tuple(m for m in matches if m is not None)
            score = sum(1 for p in preferred if p.search(unit.text))
            key = (-score, int(len(unit.text) > MAX_QUOTE), unit.order)
            if best is None or key < best[0]:
                best = (key, Hit(unit, tuple((m.start(), m.end()) for m in found), found))
        return best[1] if best is not None else None

    def units_of(self, document_ref: str) -> list[Unit]:
        return [u for u in self.units if u.passage.document_ref == document_ref]

    def document_refs(self) -> list[str]:
        return list(dict.fromkeys(p.document_ref for p in self.passages))

    def relevant(self, terms: set[str], *, exclude: Iterable[str] = (), limit: int = 3) -> list[Hit]:
        """Complete sentences with the largest stem overlap with ``terms`` (ties: document order).

        Wrapped PDF lines, headings and over-long units are skipped, and a sentence that contains (or is
        contained in) an already chosen one or an ``exclude`` text is not repeated.
        """
        scored: list[tuple[int, int, Unit]] = []
        for unit in self.units:
            if unit.kind != "sentence" or not 40 <= len(unit.text) <= 350 or is_heading(unit.text):
                continue
            overlap = len(terms & stems(unit.text))
            if overlap:
                scored.append((-overlap, unit.order, unit))
        scored.sort(key=lambda item: (item[0], item[1]))
        chosen: list[str] = [collapse(x).casefold() for x in exclude if x]
        hits: list[Hit] = []
        for _, _, unit in scored:
            key = unit.text.casefold()
            if any(key in other or other in key for other in chosen):
                continue
            chosen.append(key)
            hits.append(Hit(unit, ((0, min(len(unit.text), MAX_QUOTE)),), ()))
            if len(hits) >= limit:
                break
        return hits


@dataclass(frozen=True)
class Value:
    text: str
    hit: Hit


# India-profile documents: the Indian samples' footers (dropped like FOOTER_RE) and the danda-aware split.
IN_FOOTER_RE = re.compile(
    r"Fictional sample document|काल्पनिक नमूना दस्तावेज़|काल्पनिक नमुना दस्तऐवज|\bPage \d+ of \d+\b"
)


def split_sentences_in(text: str) -> list[str]:
    """India-profile sentence split (``demo.text.sentence_spans(profile="in")``), whitespace collapsed."""
    return [s for s in (collapse(x) for x in split_sentences_by_profile(text, profile=INDIA_PROFILE)) if s]
