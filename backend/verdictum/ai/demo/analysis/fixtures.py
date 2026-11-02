"""The hand-authored outputs of the bundled fictional sample cases (``ai/demo/fixtures/*.json``).

One fixture set per legal profile (:data:`FIXTURE_SETS`): the Hungarian case (``sample_case_*.json``,
Hungarian prose) and the Indian case (``in_sample_case_*.json``, English prose). The files are
schema-checked when they are loaded; they store ``{doc, quote}`` pairs that
:mod:`~verdictum.ai.demo.analysis.samples` locates in the passages of a request.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources

from pydantic import BaseModel, ConfigDict, ValidationError

from verdictum.ai.schemas.analysis import DatePrecision, EvidenceStatus, PositionStrength, Priority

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
INVOICE_NOT_PROCESSED_NOTE = (
    "A szkennelt végszámla (EM-2026/0147) szövege nem szerepel az elemzett szakaszok között (például mert a "
    "szövegfelismerés nem futott le); a számla adatait az eredeti példányon kell ellenőrizni."
)
"""The Hungarian sample set's ``missing_optional_notes`` entry for the scanned invoice (in the fixture)."""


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


def fixture_sources_by_document(fixture_set: str = "hu") -> dict[str, list[str]]:
    """``{sample filename: [quotes]}`` of every fixture source of one set (documentation and tests)."""
    result: dict[str, list[str]] = {}
    for _, source in load_sample_fixtures(fixture_set).iter_sources():
        result.setdefault(source.doc, []).append(source.quote)
    return result
