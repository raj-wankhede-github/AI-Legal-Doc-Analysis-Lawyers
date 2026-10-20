"""Pydantic output schemas the model must follow (structured outputs). Field names are API surface."""

from __future__ import annotations

from verdictum.ai.schemas.analysis import (
    Amount,
    Claim,
    Contradiction,
    DocumentOverview,
    EvidenceItem,
    EvidenceOutput,
    FactsOutput,
    Issue,
    IssuesOutput,
    MissingEvidence,
    Party,
    Point,
    TimelineEvent,
)
from verdictum.ai.schemas.common import OutputModel, SourceRef
from verdictum.ai.schemas.drafting import (
    MISSING_MARKER_RE,
    DraftParagraph,
    DraftSectionOutput,
    has_missing_marker,
    missing_marker_prefix,
    missing_markers,
    normalize_missing_markers,
)
from verdictum.ai.schemas.overrides import apply_description_overrides, schema_for

__all__ = [
    "MISSING_MARKER_RE",
    "Amount",
    "Claim",
    "Contradiction",
    "DocumentOverview",
    "DraftParagraph",
    "DraftSectionOutput",
    "EvidenceItem",
    "EvidenceOutput",
    "FactsOutput",
    "Issue",
    "IssuesOutput",
    "MissingEvidence",
    "OutputModel",
    "Party",
    "Point",
    "SourceRef",
    "TimelineEvent",
    "apply_description_overrides",
    "has_missing_marker",
    "missing_marker_prefix",
    "missing_markers",
    "normalize_missing_markers",
    "schema_for",
]
