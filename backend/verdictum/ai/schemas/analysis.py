"""Output schemas of the guided analysis steps (facts → issues → evidence). Field names are API surface:
the verified results are stored in ``AnalysisRun.result`` and rendered by the frontend."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from verdictum.ai.schemas.common import SOURCES_DESCRIPTION, OutputModel, SourceRef

DatePrecision = Literal["day", "month", "year", "unknown"]
PositionStrength = Literal["strong", "moderate", "weak", "unclear"]
EvidenceStatus = Literal["supported", "partially_supported", "unsupported", "contradicted"]
Priority = Literal["high", "medium", "low"]


# --------------------------------------------------------------------------- step 1: facts
class Party(OutputModel):
    name: str = Field(description="Name of the person or organisation exactly as written in the documents.")
    role: str = Field(
        description=(
            "Role in the matter, in Hungarian, e.g. felperes, alperes, megrendelő, vállalkozó, ügyfél, "
            "ellenérdekű fél, tanú, szakértő, jogi képviselő, bíróság."
        )
    )
    details: str = Field(
        description=(
            "Identifying details found in the documents (seat or address, company registration number, tax "
            "number, representative). Empty string if none."
        )
    )
    sources: list[SourceRef] = Field(description=SOURCES_DESCRIPTION)


class TimelineEvent(OutputModel):
    date: str = Field(
        description=(
            'Date of the event as ISO "YYYY-MM-DD", or "YYYY-MM" / "YYYY" when only that is known; empty '
            "string when the documents give no date."
        )
    )
    date_precision: DatePrecision = Field(description="Precision of `date`; 'unknown' when `date` is empty.")
    description: str = Field(description="What happened, in one or two Hungarian sentences.")
    sources: list[SourceRef] = Field(description=SOURCES_DESCRIPTION)


class Amount(OutputModel):
    amount: str = Field(
        description='The amount exactly as written in the document, e.g. "5 000 000" or "1.250.000,50".'
    )
    currency: str = Field(description='ISO currency code (HUF, EUR, USD, …); "HUF" for Ft/forint.')
    description: str = Field(
        description=(
            "What the amount is (vállalkozási díj, számla, kifizetés, kötbér, késedelmi kamat, követelt "
            "összeg, …) and whether it is net/gross if stated."
        )
    )
    sources: list[SourceRef] = Field(description=SOURCES_DESCRIPTION)


class Claim(OutputModel):
    description: str = Field(
        description="The claim, demand or legal position, attributed to the party that asserts it."
    )
    claimant: str = Field(description="Name of the party asserting the claim.")
    sources: list[SourceRef] = Field(description=SOURCES_DESCRIPTION)


class DocumentOverview(OutputModel):
    document_ref: str = Field(description='Document ref as given in the case documents, e.g. "D1".')
    doc_type: str = Field(
        description=(
            "Document type in Hungarian, e.g. vállalkozási szerződés, számla, fizetési felszólítás, "
            "keresetlevél, ellenkérelem, levelezés, jegyzőkönyv, szakvélemény."
        )
    )
    summary: str = Field(description="One or two Hungarian sentences on what the document contains.")


class FactsOutput(OutputModel):
    """Step 1 — the factual picture (tényállás) of the case."""

    case_summary: str = Field(
        description=(
            "5-10 Hungarian sentences: who is in dispute with whom, about what, and the procedural status. "
            "Only what the documents support; mark uncertainty."
        )
    )
    parties: list[Party] = Field(description="Every person or organisation with a role in the matter.")
    timeline: list[TimelineEvent] = Field(description="Relevant events in chronological order.")
    amounts: list[Amount] = Field(description="Every monetary amount that matters for the dispute.")
    claims: list[Claim] = Field(
        description="Claims and positions of the parties. These are allegations, not established facts."
    )
    documents: list[DocumentOverview] = Field(description="One entry per document ref (D1, D2, …).")
    open_questions: list[str] = Field(
        description=(
            "Facts a lawyer needs that the documents do not answer, and contradictions to clarify "
            "(Hungarian)."
        )
    )


# --------------------------------------------------------------------------- step 2: legal issues
class Point(OutputModel):
    text: str = Field(description="One argument or consideration, in Hungarian.")
    sources: list[SourceRef] = Field(description=SOURCES_DESCRIPTION)


class Issue(OutputModel):
    title: str = Field(description="Short Hungarian title of the legal issue.")
    description: str = Field(description="The question to decide and why it matters for the client.")
    legal_basis: list[str] = Field(
        description=(
            'Applicable provisions, e.g. "Ptk. 6:238. §". Only provisions you are confident exist and apply; '
            'add " (ellenőrizendő)" when unsure. Empty list if none can be named reliably.'
        )
    )
    position_strength: PositionStrength = Field(
        description="Assessment of the client's position on this issue based on the documents."
    )
    supporting_points: list[Point] = Field(description="Arguments supporting the client's position.")
    counter_arguments: list[Point] = Field(description="Arguments the opposing party can raise.")
    evidence_needed: list[str] = Field(
        description="Evidence that would strengthen the position or is still missing (Hungarian)."
    )


class IssuesOutput(OutputModel):
    """Step 2 — legal issues and the strength of the client's position."""

    overall_assessment: str = Field(
        description="Hungarian summary of the legal position, clearly labelled as a preliminary assessment."
    )
    issues: list[Issue] = Field(description="The material legal issues, most important first.")


# --------------------------------------------------------------------------- step 3: evidence review
class EvidenceItem(OutputModel):
    claim: str = Field(
        description="A factual assertion the client's case relies on (or one the other side makes)."
    )
    status: EvidenceStatus = Field(description="How well the documents support the assertion.")
    sources: list[SourceRef] = Field(description=SOURCES_DESCRIPTION)
    gap: str = Field(description="What is missing or weak in the support. Empty string if fully supported.")
    recommended_evidence: str = Field(
        description="Evidence to obtain (document, witness, expert opinion). Empty string if none."
    )


class MissingEvidence(OutputModel):
    description: str = Field(description="The missing evidence, in Hungarian.")
    why_needed: str = Field(description="Which claim or issue it is needed for.")
    priority: Priority = Field(description="How important obtaining it is.")


class Contradiction(OutputModel):
    description: str = Field(description="The contradiction between documents or statements, in Hungarian.")
    sources: list[SourceRef] = Field(description="The passages that contradict each other, with quotes.")


class EvidenceOutput(OutputModel):
    """Step 3 — evidence review: support for each assertion, missing evidence and contradictions."""

    items: list[EvidenceItem] = Field(description="Each material assertion with its support status.")
    missing_evidence: list[MissingEvidence] = Field(description="Evidence that should be obtained.")
    contradictions: list[Contradiction] = Field(description="Contradictions found in the documents.")
