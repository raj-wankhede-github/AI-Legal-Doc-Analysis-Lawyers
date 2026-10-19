"""Demo generators for the guided analysis steps (FactsOutput / IssuesOutput / EvidenceOutput).

Offline and deterministic: the same passages always produce the same output. Every quote is a verbatim
substring of the passage it cites (so server-side verification behaves exactly as with the real model), and
gaps are flagged honestly instead of being papered over.

Two modes:

1. **Sample case.** When the passages contain the bundled fictional sample documents (``samples/``,
   recognised by verbatim signature sentences from ``samples/manifest.json``, see
   ``fixtures/sample_case_documents.json``), the hand-authored Hungarian outputs in
   ``fixtures/sample_case_{facts,issues,evidence}.json`` are returned. Fixtures store ``{doc, quote}`` pairs;
   the passage ref (``S#``) is resolved at runtime by locating the quote in that document's passages, so the
   output stays correct however the documents were chunked. A quote that no single passage contains (chunk
   boundary, passage not selected) is shortened to the longest verbatim prefix/suffix found in one passage,
   or dropped — never invented.
2. **Generic heuristics** for any other documents: facts are sentences with dates, amounts and party
   markers; issues and evidence are conservative keyword-driven outlines that mark everything as
   preliminary/unverified and list what a lawyer must still examine.

Lawyer guidance is used where a keyword generator honestly can: the issues step moves the issues whose title
or description contains a guidance keyword to the front and says which keywords it used. The other steps say
that the guidance was recorded but not processed.

The text helpers at the top (sentence splitting, verbatim matching) are shared with
:mod:`verdictum.ai.demo.qa`.
"""

from __future__ import annotations

import logging
import re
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

logger = logging.getLogger("verdictum.ai.demo.analysis")

FIXTURE_PACKAGE = "verdictum.ai.demo"
FIXTURE_DIR = "fixtures"
SAMPLE_DOCUMENTS_FIXTURE = "sample_case_documents.json"
SAMPLE_FACTS_FIXTURE = "sample_case_facts.json"
SAMPLE_ISSUES_FIXTURE = "sample_case_issues.json"
SAMPLE_EVIDENCE_FIXTURE = "sample_case_evidence.json"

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


def _line_spans(text: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    start = 0
    for index, char in enumerate(text):
        if char == "\n":
            spans.append((start, index))
            start = index + 1
    spans.append((start, len(text)))
    return spans


def _block_spans(text: str) -> list[tuple[int, int]]:
    """Split ``text`` into blocks at blank lines, headings/short lines and line-final sentence ends.

    A line break is a block boundary only if the next line starts like a sentence (upper case / digit /
    quote) — wrapped PDF lines that continue in lower case always stay together.
    """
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
        if not following or not _starts_sentence(following[0]):
            continue
        last = content[-1]
        line_ends_sentence = last in "!?…:" or (
            last == "."
            and not _ends_with_abbreviation_or_number(text, start + len(text[start:end].rstrip()) - 1)
        )
        if line_ends_sentence or len(content) < SHORT_LINE_CHARS:
            blocks.append(current)
            current = None
    if current is not None:
        blocks.append(current)
    return blocks


def sentence_spans(text: str) -> list[tuple[int, int]]:
    """``(start, end)`` offsets of the sentences of ``text`` (Hungarian-aware, abbreviation/date safe)."""
    spans: list[tuple[int, int]] = []
    for block_start, block_end in _block_spans(text):
        start = block_start
        for match in _SENTENCE_BOUNDARY_RE.finditer(text, block_start, block_end):
            punct = match.start()
            next_start = match.end()
            if next_start >= block_end:
                break
            if not _starts_sentence(text[next_start]):
                continue
            if text[punct] == "." and _ends_with_abbreviation_or_number(text, punct):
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


def split_sentences(text: str) -> list[str]:
    return [text[start:end] for start, end in sentence_spans(text)]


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


@dataclass(frozen=True)
class SampleFixtures:
    documents: SampleDocumentsFixture
    facts: FactsFixture
    issues: IssuesFixture
    evidence: EvidenceFixture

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


@lru_cache(maxsize=1)
def load_sample_fixtures() -> SampleFixtures:
    """Load and schema-check the sample-case fixtures (raises on a missing or malformed file)."""
    return SampleFixtures(
        documents=SampleDocumentsFixture.model_validate_json(_read_fixture(SAMPLE_DOCUMENTS_FIXTURE)),
        facts=FactsFixture.model_validate_json(_read_fixture(SAMPLE_FACTS_FIXTURE)),
        issues=IssuesFixture.model_validate_json(_read_fixture(SAMPLE_ISSUES_FIXTURE)),
        evidence=EvidenceFixture.model_validate_json(_read_fixture(SAMPLE_EVIDENCE_FIXTURE)),
    )


def _fixtures_or_none() -> SampleFixtures | None:
    try:
        return load_sample_fixtures()
    except (OSError, ValidationError, ValueError):
        logger.warning("ai.demo.sample_fixtures_unavailable", exc_info=True)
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


def recognize_sample_case(passages: Sequence[Passage]) -> SampleCaseMatch | None:
    """A :class:`SampleCaseMatch` if every required sample document is among ``passages``, else ``None``."""
    if not passages:
        return None
    fixtures = _fixtures_or_none()
    if fixtures is None:
        return None
    documents = group_by_document(passages)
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


def _common_notes(ctx: DemoContext, *, guidance_note: str | None = DEMO_GUIDANCE_NOTE) -> list[str]:
    notes: list[str] = []
    if ctx.extras.get("truncated") is True:
        notes.append(TRUNCATION_NOTE)
    if _guidance(ctx) and guidance_note:
        notes.append(guidance_note)
    return notes


def guidance_keywords(guidance: str) -> dict[str, str]:
    """``{stem: word as written}`` of the content words of a lawyer's guidance (instruction words dropped)."""
    keywords: dict[str, str] = {}
    for word in re.findall(r"\w+", guidance):
        lowered = word.casefold()
        if len(lowered) < GUIDANCE_MIN_WORD or lowered.isdigit() or lowered in GUIDANCE_STOPWORDS:
            continue
        keywords.setdefault(lowered[:GUIDANCE_STEM_LENGTH], word)
    return keywords


def _stems_of(text: str) -> set[str]:
    return {word.casefold()[:GUIDANCE_STEM_LENGTH] for word in re.findall(r"\w+", text) if len(word) >= 4}


def rank_by_guidance(issues: list[Issue], ctx: DemoContext) -> tuple[list[Issue], str | None]:
    """Issues mentioning the guidance keywords first (a keyword in the title counts double), otherwise in the
    original order; and the note that says truthfully what was done (``None`` without guidance)."""
    guidance = _guidance(ctx)
    if not guidance:
        return issues, None
    keywords = guidance_keywords(guidance)
    used: set[str] = set()
    scores: list[int] = []
    for issue in issues:
        title, description = _stems_of(issue.title), _stems_of(issue.description)
        hits = {stem for stem in keywords if stem in title or stem in description}
        used |= hits
        scores.append(sum(2 if stem in title else 1 for stem in hits))
    if not used:
        return issues, DEMO_GUIDANCE_UNMATCHED_NOTE
    order = sorted(range(len(issues)), key=lambda index: (-scores[index], index))
    words = ", ".join(f"„{keywords[stem]}”" for stem in keywords if stem in used)
    return [issues[index] for index in order], DEMO_GUIDANCE_RANKED_NOTE.format(keywords=words)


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
        else:
            overviews.append(_generic_overview(document))
    return overviews


def sample_facts(match: SampleCaseMatch, ctx: DemoContext) -> FactsOutput:
    fixture = match.fixtures.facts
    open_questions = list(fixture.open_questions)
    if "03_vegszamla_szkennelt.pdf" not in match.by_filename:
        open_questions.append(INVOICE_NOT_PROCESSED_NOTE)
    open_questions.extend(_common_notes(ctx))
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
    )
    notes = _common_notes(ctx, guidance_note=guidance_note)
    assessment = fixture.overall_assessment + ("".join(f" {note}" for note in notes) if notes else "")
    return IssuesOutput(overall_assessment=assessment, issues=issues)


def sample_evidence(match: SampleCaseMatch, ctx: DemoContext) -> EvidenceOutput:
    fixture = match.fixtures.evidence
    items: list[EvidenceItem] = []
    for item in fixture.items:
        sources = match.resolve(item.sources)
        status: EvidenceStatus = item.status
        gap = item.gap
        if item.sources and not sources:
            # The supporting passage is not part of this request: never claim support we cannot show.
            status = "unsupported"
            gap = f"{gap} {MISSING_PASSAGE_GAP}".strip()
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


def iter_sentences(passages: Iterable[Passage]) -> Iterator[SentenceRef]:
    for passage in passages:
        for start, end in sentence_spans(passage.text):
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


def _sentence_containing(passage: Passage, index: int) -> SentenceRef:
    for start, end in sentence_spans(passage.text):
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
    open_questions.extend(_common_notes(ctx))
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


def _sentences_with(passages: Sequence[Passage], needles: Sequence[str], limit: int) -> list[SentenceRef]:
    found: list[SentenceRef] = []
    for sentence in iter_sentences(passages):
        lowered = sentence.text.casefold()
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
    notes = _common_notes(ctx, guidance_note=guidance_note)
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


# =========================================================================== registered generators
def _sample_match(ctx: DemoContext) -> SampleCaseMatch | None:
    match = recognize_sample_case(ctx.passages)
    if match is not None:
        logger.info("ai.demo.sample_case_recognized", extra={"documents": len(match.by_filename)})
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
        return generic_facts(ctx)
    output = sample_facts(match, ctx)
    _log_dropped(match, "facts")
    return output


@register_structured(IssuesOutput)
def generate_issues(ctx: DemoContext, instruction: str) -> IssuesOutput:
    match = _sample_match(ctx)
    if match is None:
        return generic_issues(ctx)
    output = sample_issues(match, ctx)
    _log_dropped(match, "issues")
    return output


@register_structured(EvidenceOutput)
def generate_evidence(ctx: DemoContext, instruction: str) -> EvidenceOutput:
    match = _sample_match(ctx)
    if match is None:
        return generic_evidence(ctx)
    output = sample_evidence(match, ctx)
    _log_dropped(match, "evidence")
    return output


def fixture_sources_by_document() -> dict[str, list[str]]:
    """``{sample filename: [quotes]}`` of every fixture source (documentation and tests)."""
    result: dict[str, list[str]] = {}
    for _, source in load_sample_fixtures().iter_sources():
        result.setdefault(source.doc, []).append(source.quote)
    return result


__all__ = [
    "DocumentPassages",
    "SampleCaseMatch",
    "SampleFixtures",
    "SentenceRef",
    "find_verbatim",
    "fixture_sources_by_document",
    "generate_evidence",
    "generate_facts",
    "generate_issues",
    "generic_evidence",
    "generic_facts",
    "generic_issues",
    "group_by_document",
    "guidance_keywords",
    "iter_sentences",
    "load_sample_fixtures",
    "locate_quote",
    "rank_by_guidance",
    "recognize_sample_case",
    "sample_evidence",
    "sample_facts",
    "sample_issues",
    "sentence_spans",
    "shorten",
    "split_sentences",
    "window_span",
]
