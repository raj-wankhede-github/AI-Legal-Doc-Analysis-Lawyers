"""Case and case-membership API schemas (spec §5 "Cases").

``content_language`` is the case language: the default language of new documents and, in India-profile firms,
the language of AI analysis and answers. It must be one of the firm profile's output languages (checked by
:mod:`verdictum.services.cases`; Hungarian firms: ``hu`` only).

The court details (``court_name`` to ``opposing_advocate``, ``models.cases.COURT_FIELDS``) belong to firms
whose legal profile keeps a hearing diary (India); elsewhere a value is refused with ``not_available`` and
they stay ``null``. ``next_hearing`` is the case's first hearing from today on (the profile's timezone), else
``null``.
"""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime, time
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, PlainSerializer, StringConstraints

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
TAXONOMY_KEY_PATTERN = r"^[a-z0-9][a-z0-9_]*$"
TaxonomyKey = Annotated[str, StringConstraints(min_length=1, max_length=64, pattern=TAXONOMY_KEY_PATTERN)]
# Sort keys and orders of GET /api/cases (services/cases.CASE_SORTS).
CaseSort = Literal["updated", "title", "reference_no", "client", "case_type", "stage", "next_hearing"]
SortOrder = Literal["asc", "desc"]

# Days the API accepts for court and hearing dates: old Indian cases run for decades.
MIN_DAY = date(1950, 1, 1)
MAX_DAY = date(2999, 12, 31)
_CNR_SEPARATORS_RE = re.compile(r"[\s\-/]")
_CNR_RE = re.compile(r"^[A-Z0-9]{16}$")


def _day_in_range(value: date) -> date:
    if not MIN_DAY <= value <= MAX_DAY:
        raise ValueError("out_of_range")
    return value


def _normalise_cnr(value: str) -> str:
    """The CNR number of eCourts: 16 Latin letters and digits (``MHPU010012342026``). Spaces, hyphens and
    slashes are removed and letters capitalised; anything else is refused."""
    cnr = _CNR_SEPARATORS_RE.sub("", value).upper()
    if cnr and not _CNR_RE.fullmatch(cnr):
        raise ValueError("invalid_cnr")
    return cnr


Day = Annotated[date, AfterValidator(_day_in_range)]
ShortLine = Annotated[str, StringConstraints(max_length=100), AfterValidator(clean_text)]
CnrNumber = Annotated[
    str, StringConstraints(max_length=40), AfterValidator(clean_text), AfterValidator(_normalise_cnr)
]
# A time of day without seconds, written ``HH:MM``.
ClockTime = Annotated[time, PlainSerializer(lambda value: value.strftime("%H:%M"), return_type=str)]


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
    # Court details (India profile).
    court_name: Annotated[OptionalLine | None, AfterValidator(_empty_to_none)] = None
    court_case_number: Annotated[ShortLine | None, AfterValidator(_empty_to_none)] = None
    cnr_number: Annotated[CnrNumber | None, AfterValidator(_empty_to_none)] = None
    judge_name: Annotated[OptionalLine | None, AfterValidator(_empty_to_none)] = None
    court_hall: Annotated[ShortLine | None, AfterValidator(_empty_to_none)] = None
    filing_date: Day | None = None
    opposing_advocate: Annotated[OptionalLine | None, AfterValidator(_empty_to_none)] = None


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
    # Court details (India profile).
    court_name: Annotated[OptionalLine | None, AfterValidator(_empty_to_none)] = None
    court_case_number: Annotated[ShortLine | None, AfterValidator(_empty_to_none)] = None
    cnr_number: Annotated[CnrNumber | None, AfterValidator(_empty_to_none)] = None
    judge_name: Annotated[OptionalLine | None, AfterValidator(_empty_to_none)] = None
    court_hall: Annotated[ShortLine | None, AfterValidator(_empty_to_none)] = None
    filing_date: Day | None = None
    opposing_advocate: Annotated[OptionalLine | None, AfterValidator(_empty_to_none)] = None


class MemberCreate(StrictRequest):
    user_id: uuid.UUID
    role: CaseRole


class MemberUpdate(StrictRequest):
    role: CaseRole


# --------------------------------------------------------------------------- responses
class NextHearing(BaseModel):
    """The first hearing of a case from today on: its day and, when known, its time (``HH:MM``)."""

    id: uuid.UUID
    hearing_date: date
    hearing_time: ClockTime | None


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
    next_hearing: NextHearing | None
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
    court_name: str | None
    court_case_number: str | None
    cnr_number: str | None
    judge_name: str | None
    court_hall: str | None
    filing_date: date | None
    opposing_advocate: str | None
    created_by: UserRef
    members: list[CaseMemberOut]
    counts: CaseCounts


CaseList = Paginated[CaseSummary]

# Fields of CaseUpdate that may not be set to null (the column is NOT NULL).
NON_NULLABLE_UPDATE_FIELDS = frozenset(
    {"title", "case_type", "procedural_stage", "status", "content_language"}
)

__all__ = [
    "MAX_DAY",
    "MIN_DAY",
    "NON_NULLABLE_UPDATE_FIELDS",
    "TAXONOMY_KEY_PATTERN",
    "CaseCounts",
    "CaseCreate",
    "CaseDetail",
    "CaseList",
    "CaseMemberOut",
    "CaseRole",
    "CaseSort",
    "CaseStatus",
    "CaseSummary",
    "CaseUpdate",
    "ClockTime",
    "Day",
    "MemberCreate",
    "MemberUpdate",
    "NextHearing",
    "OptionalLine",
    "SortOrder",
]
