"""Authentication, account and invitation schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from verdictum.languages import ContentLanguage, LegalProfile
from verdictum.schemas.common import StrictRequest, clean_text, normalize_email

Email = Annotated[str, StringConstraints(max_length=320), AfterValidator(normalize_email)]
# Login/verification inputs accept long values (the policy check produces the precise error), but cap them so
# a huge string can never reach the password hasher.
PasswordInput = Annotated[str, StringConstraints(min_length=1, max_length=1024)]
FullName = Annotated[str, StringConstraints(min_length=1, max_length=200), AfterValidator(clean_text)]
MfaCode = Annotated[str, StringConstraints(min_length=6, max_length=32)]
FirmRole = Literal["admin", "lawyer", "assistant"]
# UI locale (interface language only; never changes AI output). Mirrors verdictum.languages.UI_LOCALES.
Locale = Literal["hu", "en", "hi", "mr"]


def _non_empty(value: str) -> str:
    if not value:
        raise ValueError("must not be empty")
    return value


# --------------------------------------------------------------------------- requests
class LoginRequest(StrictRequest):
    email: Annotated[str, StringConstraints(min_length=1, max_length=320)]
    password: PasswordInput


class MfaVerifyRequest(StrictRequest):
    code: MfaCode


class MfaEnableRequest(StrictRequest):
    code: MfaCode


class MfaDisableRequest(StrictRequest):
    password: PasswordInput
    code: MfaCode


class UpdateMeRequest(StrictRequest):
    full_name: Annotated[FullName, AfterValidator(_non_empty)] | None = None
    locale: Locale | None = None


class PasswordChangeRequest(StrictRequest):
    current_password: PasswordInput
    new_password: PasswordInput


class InvitationAcceptRequest(StrictRequest):
    full_name: Annotated[FullName, AfterValidator(_non_empty)]
    password: PasswordInput
    # UI language the invitee used on the invitation page; omitted -> the default (English).
    locale: Locale | None = None


# --------------------------------------------------------------------------- responses
class FirmBrief(BaseModel):
    """The user's firm, with what its legal profile allows (upload, case and template language choices), and
    whether its AI features may run this month."""

    id: uuid.UUID
    name: str
    mfa_required: bool
    legal_profile: LegalProfile
    default_content_language: ContentLanguage
    document_languages: list[ContentLanguage]
    output_languages: list[ContentLanguage]
    # The firm's own vision-OCR switch (upload hints); the deployment switch is in /api/meta.
    ocr_vision_fallback: bool
    # False once the firm's monthly AI budget is used up (new AI work gets 402 ai_budget_exceeded). A hint for
    # every role, without amounts; the server check stays authoritative.
    ai_available: bool


class Me(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    role: FirmRole
    locale: Locale
    mfa_enabled: bool
    mfa_verified: bool
    mfa_enrollment_required: bool
    firm: FirmBrief


class LoginResponse(BaseModel):
    mfa_required: bool
    user: Me | None


class MeEnvelope(BaseModel):
    user: Me


class MfaSetupResponse(BaseModel):
    secret: str
    otpauth_uri: str


class MfaEnableResponse(BaseModel):
    recovery_codes: list[str] = Field(min_length=1)


class SessionInfo(BaseModel):
    id: uuid.UUID
    created_at: datetime
    last_seen_at: datetime
    ip: str | None
    user_agent: str | None
    current: bool


class InvitationInfo(BaseModel):
    email: str
    firm_name: str
    role: FirmRole
    expires_at: datetime


__all__ = [
    "Email",
    "FirmBrief",
    "FirmRole",
    "InvitationAcceptRequest",
    "InvitationInfo",
    "Locale",
    "LoginRequest",
    "LoginResponse",
    "Me",
    "MeEnvelope",
    "MfaDisableRequest",
    "MfaEnableRequest",
    "MfaSetupResponse",
    "MfaVerifyRequest",
    "PasswordChangeRequest",
    "SessionInfo",
    "UpdateMeRequest",
]
