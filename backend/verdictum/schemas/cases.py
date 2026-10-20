"""Case and case-membership API schemas (spec §5 "Cases").

``content_language`` is the case language: the default language of new documents and, in India-profile firms,
the language of AI analysis and answers. It must be one of the firm profile's output languages (checked by
:mod:`verdictum.services.cases`; Hungarian firms: ``hu`` only).
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, StringConstraints

from verdictum.languages import ContentLanguage
from verdictum.schemas.common import Paginated, StrictRequest, UserRef, clean_text

CaseStatus = Literal["open", "closed", "archived"]
CaseRole = Literal["owner", "editor", "viewer"]

_MULTILINE_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _required(value: str) -> str:
    if not value:
        raise ValueError("must not be empty")
    return value


def _clean_multiline(value: str) -> str:
    """Description text: keep newlines/tabs, drop other control characters, normalise line endings."""
    return _MULTILINE_CONTROL_RE.sub("", value.replace("\r\n", "\n").replace("\r", "\n")).strip()


def _empty_to_none(value: str | None) -> str | None:
    return value or None


Title = Annotated[
    str, StringConstraints(max_length=300), AfterValidator(clean_text), AfterValidator(_required)
]
OptionalLine = Annotated[str, StringConstraints(max_length=300), AfterValidator(clean_text)]
ReferenceNo = Annotated[str, StringConstraints(max_length=100), AfterValidator(clean_text)]
Description = Annotated[str, StringConstraints(max_length=20_000), AfterValidator(_clean_multiline)]
TaxonomyKey = Annotated[str, StringConstraints(min_length=1, max_length=64, pattern=r"^[a-z0-9][a-z0-9_]*$")]


# --------------------------------------------------------------------------- requests
class CaseCreate(StrictRequest):
    title: Title
    reference_no: Annotated[ReferenceNo | None, AfterValidator(_empty_to_none)] = None
    case_type: TaxonomyKey
    procedural_stage: TaxonomyKey
    client_name: Annotated[OptionalLine | None, AfterValidator(_empty_to_none)] = None
    opposing_party: Annotated[OptionalLine | None, AfterValidator(_empty_to_none)] = None
    description: Annotated[Description | None, AfterValidator(_empty_to_none)] = None
    # Omitted: the firm's default content language (when the profile allows it as an output language).
    content_language: ContentLanguage | None = None


class CaseUpdate(StrictRequest):
    """Partial update: only fields present in the body change; ``null`` clears an optional field."""

    title: Title | None = None
    reference_no: Annotated[ReferenceNo | None, AfterValidator(_empty_to_none)] = None
    case_type: TaxonomyKey | None = None
    procedural_stage: TaxonomyKey | None = None
    client_name: Annotated[OptionalLine | None, AfterValidator(_empty_to_none)] = None
    opposing_party: Annotated[OptionalLine | None, AfterValidator(_empty_to_none)] = None
    description: Annotated[Description | None, AfterValidator(_empty_to_none)] = None
    status: CaseStatus | None = None
    content_language: ContentLanguage | None = None


class MemberCreate(StrictRequest):
    user_id: uuid.UUID
    role: CaseRole


class MemberUpdate(StrictRequest):
    role: CaseRole


# --------------------------------------------------------------------------- responses
class CaseSummary(BaseModel):
    id: uuid.UUID
    title: str
    reference_no: str | None
    case_type: str
    procedural_stage: str
    status: CaseStatus
    client_name: str | None
    content_language: ContentLanguage
    my_role: CaseRole | None
    document_count: int
    created_at: datetime
    updated_at: datetime


class CaseMemberOut(BaseModel):
    user: UserRef
    role: CaseRole


class CaseCounts(BaseModel):
    documents: int
    analyses: int
    drafts: int
    questions: int


class CaseDetail(CaseSummary):
    opposing_party: str | None
    description: str | None
    created_by: UserRef
    members: list[CaseMemberOut]
    counts: CaseCounts


CaseList = Paginated[CaseSummary]

# Fields of CaseUpdate that may not be set to null (the column is NOT NULL).
NON_NULLABLE_UPDATE_FIELDS = frozenset(
    {"title", "case_type", "procedural_stage", "status", "content_language"}
)

__all__ = [
    "NON_NULLABLE_UPDATE_FIELDS",
    "CaseCounts",
    "CaseCreate",
    "CaseDetail",
    "CaseList",
    "CaseMemberOut",
    "CaseRole",
    "CaseStatus",
    "CaseSummary",
    "CaseUpdate",
    "MemberCreate",
    "MemberUpdate",
]
