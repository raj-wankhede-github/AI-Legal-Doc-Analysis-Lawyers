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
    # Sign in to one more account and keep the current one signed in in the background ("Switch account").
    add_account: bool = False


class SwitchAccountRequest(StrictRequest):
    # The session id of one of the browser's background accounts (``GET /api/auth/accounts``).
    session_id: uuid.UUID


class MfaVerifyRequest(StrictRequest):
    code: MfaCode


class MfaEnableRequest(StrictRequest):
    code: MfaCode


class MfaDisableRequest(StrictRequest):
    password: PasswordInput
    code: MfaCode


class MfaRecoveryCodesRequest(StrictRequest):
    """A new set of recovery codes: the current password and a second-factor code (TOTP or recovery code)."""

    password: PasswordInput
    code: MfaCode


class UpdateMeRequest(StrictRequest):
    full_name: Annotated[FullName, AfterValidator(_non_empty)] | None = None
    locale: Locale | None = None
    # The hearing reminder e-mails of the evening before (FU-46) and of the morning of the day (FU-51); India
    # profile only: 422 ``not_available`` in a firm without a hearing diary.
    hearing_reminders: bool | None = None
    hearing_reminders_morning: bool | None = None


class PasswordChangeRequest(StrictRequest):
    current_password: PasswordInput
    new_password: PasswordInput


class InvitationAcceptRequest(StrictRequest):
    full_name: Annotated[FullName, AfterValidator(_non_empty)]
    password: PasswordInput
    # UI language the invitee used on the invitation page; omitted -> the default (English).
    locale: Locale | None = None


# --------------------------------------------------------------------------- responses
class HearingReminderTimes(BaseModel):
    """When the firm's hearing reminders are sent: whole local hours in ``timezone`` (the firm's own or the
    deployment defaults), and whether the morning one is sent at all."""

    timezone: str
    evening_hour: int
    morning_enabled: bool
    morning_hour: int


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
    # When the firm's hearing reminders are sent (FU-51); ``None`` in a firm without a hearing diary
    # (Hungary).
    hearing_reminder_times: HearingReminderTimes | None = None


class Me(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    role: FirmRole
    locale: Locale
    mfa_enabled: bool
    mfa_verified: bool
    mfa_enrollment_required: bool
    # Whether the user gets the hearing reminder e-mails of the evening before (FU-46) and of the morning of
    # the day (FU-51); ``None`` in a firm whose legal profile keeps no hearing diary (Hungary), where there is
    # nothing to remind.
    hearing_reminders: bool | None = None
    hearing_reminders_morning: bool | None = None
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


class MfaRecoveryCodesResponse(BaseModel):
    """The new recovery codes, shown once; every earlier code no longer works."""

    recovery_codes: list[str] = Field(min_length=1)


class SessionInfo(BaseModel):
    id: uuid.UUID
    created_at: datetime
    last_seen_at: datetime
    ip: str | None
    user_agent: str | None
    current: bool


class AccountFirm(BaseModel):
    id: uuid.UUID
    name: str
    legal_profile: LegalProfile


class BrowserAccount(BaseModel):
    """One account signed in in this browser (the switcher of the profile menu)."""

    session_id: uuid.UUID
    user_id: uuid.UUID
    full_name: str
    email: str
    role: FirmRole
    firm: AccountFirm
    # The browser's active account (``vd_session``); the others wait in the background.
    active: bool
    # Only the active account can be MFA-pending (the password step of a sign-in).
    mfa_pending: bool


class BrowserAccounts(BaseModel):
    """The active account first, then the background ones, most recently active first."""

    accounts: list[BrowserAccount]
    max_accounts: int


class InvitationInfo(BaseModel):
    email: str
    firm_name: str
    role: FirmRole
    expires_at: datetime


__all__ = [
    "AccountFirm",
    "BrowserAccount",
    "BrowserAccounts",
    "Email",
    "FirmBrief",
    "FirmRole",
    "HearingReminderTimes",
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
    "SwitchAccountRequest",
    "UpdateMeRequest",
]
