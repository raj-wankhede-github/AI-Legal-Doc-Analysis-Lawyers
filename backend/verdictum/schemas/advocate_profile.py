"""API schemas of the advocate's own details (``/api/auth/me/advocate-profile``, migration 0012).

The values are printed verbatim into court papers by the ``{{advocate.…}}`` placeholders, so they are plain
text: single lines (control characters removed) except the office address, which may span lines. ``None`` or a
blank string clears a field.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field

from verdictum.schemas.common import StrictRequest
from verdictum.schemas.templates import MultiLine, SingleLine

MAX_NAME = 200
MAX_DESIGNATION = 120
MAX_ENROLMENT_NO = 60
MAX_PHONE = 120
MAX_EMAIL = 254
MAX_OFFICE_ADDRESS = 600


class AdvocateProfile(BaseModel):
    """The advocate details of the signed-in user (``None`` = not set)."""

    name: str | None = None
    designation: str | None = None
    enrolment_no: str | None = None
    phone: str | None = None
    email: str | None = None
    office_address: str | None = None


class AdvocateProfileIn(StrictRequest):
    """Body of ``PUT /api/auth/me/advocate-profile``: replaces every field (left out, ``None`` or blank =
    cleared)."""

    name: Annotated[SingleLine, Field(max_length=MAX_NAME)] | None = None
    designation: Annotated[SingleLine, Field(max_length=MAX_DESIGNATION)] | None = None
    enrolment_no: Annotated[SingleLine, Field(max_length=MAX_ENROLMENT_NO)] | None = None
    phone: Annotated[SingleLine, Field(max_length=MAX_PHONE)] | None = None
    email: Annotated[SingleLine, Field(max_length=MAX_EMAIL)] | None = None
    office_address: Annotated[MultiLine, Field(max_length=MAX_OFFICE_ADDRESS)] | None = None


__all__ = ["AdvocateProfile", "AdvocateProfileIn"]
