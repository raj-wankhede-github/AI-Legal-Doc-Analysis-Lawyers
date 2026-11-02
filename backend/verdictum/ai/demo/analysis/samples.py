"""Sample case recognition and the sample-case outputs.

A fixture set is recognised by verbatim signature sentences from its manifest when all its required
documents are among the passages; the other profile's sample case is never recognised. The outputs are
the hand-authored fixtures with every quote located in the request's passages (shortened to a verbatim
prefix or suffix, or dropped, never invented).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from verdictum.ai.demo.analysis.common import DocumentPassages, group_by_document, locate_quote
from verdictum.ai.demo.analysis.fixtures import (
    FIXTURE_SETS,
    FixturePoint,
    FixtureSource,
    SampleFixtures,
    _fixtures_or_none,
)
from verdictum.ai.demo.analysis.guidance import NOTE_TEXTS, _common_notes, rank_by_guidance
from verdictum.ai.demo.analysis.heuristics_hu import _generic_overview
from verdictum.ai.demo.analysis.heuristics_in import _generic_overview_in
from verdictum.ai.provider import DemoContext, Passage
from verdictum.ai.schemas.analysis import (
    Amount,
    Claim,
    Contradiction,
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
    TimelineEvent,
)
from verdictum.ai.schemas.common import SourceRef
from verdictum.ai.verification import normalize_for_match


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
