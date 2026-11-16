"""Firm administration API schemas (``/api/admin/*``).

Money values are ``Decimal`` internally and serialize as JSON **numbers**: aggregated usage costs with 4
decimals, per-call costs with 6 decimals (as stored), budgets with 2 decimals. Responses never contain
password hashes, MFA secrets, recovery codes, session tokens or invitation tokens (except the one-time
``invite_url``).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    Field,
    PlainSerializer,
    StrictBool,
    StrictInt,
    StringConstraints,
    model_validator,
)

from verdictum.languages import ContentLanguage, LegalProfile
from verdictum.schemas.auth import Email, FirmRole, Locale
from verdictum.schemas.common import APIModel, StrictRequest, UserRef, clean_text

COST_DECIMALS = Decimal("0.0001")
CALL_COST_DECIMALS = Decimal("0.000001")
BUDGET_DECIMALS = Decimal("0.01")
MAX_BUDGET_USD = Decimal("100000")

JobStatus = Literal["queued", "running", "succeeded", "failed"]
TaxonomyKind = Literal["case_type", "procedural_stage", "objective"]
AIUsageStatus = Literal["ok", "error", "refusal", "truncated"]


def _money(quantum: Decimal) -> PlainSerializer:
    def serialize(value: Decimal) -> float:
        return float(Decimal(value).quantize(quantum, rounding=ROUND_HALF_UP))

    return PlainSerializer(serialize, return_type=float, when_used="always")


Cost = Annotated[Decimal, _money(COST_DECIMALS)]
"""Aggregated USD amount, serialized as a number with 4 decimals."""
CallCost = Annotated[Decimal, _money(CALL_COST_DECIMALS)]
"""Cost of a single AI call, serialized as a number with 6 decimals (the stored precision)."""
BudgetAmount = Annotated[Decimal, _money(BUDGET_DECIMALS)]
"""Budget in USD, serialized as a number with 2 decimals."""


def _non_empty(value: str) -> str:
    if not value:
        raise ValueError("must not be empty")
    return value


FirmName = Annotated[
    str,
    StringConstraints(min_length=1, max_length=200),
    AfterValidator(clean_text),
    AfterValidator(_non_empty),
]
BudgetInput = Annotated[Decimal, Field(ge=0, le=MAX_BUDGET_USD, max_digits=8, decimal_places=2)]


# =========================================================================== users
class AdminUser(BaseModel):
    """A firm user as seen by an administrator (no hashes, secrets or tokens)."""

    id: uuid.UUID
    email: str
    full_name: str
    role: FirmRole
    locale: Locale
    is_active: bool
    mfa_enabled: bool
    locked_until: datetime | None = Field(
        description="Set only while a login lockout is in effect (use POST /admin/users/{id}/unlock)."
    )
    failed_login_count: int
    active_sessions: int = Field(description="Sessions that are neither revoked nor expired.")
    last_login_at: datetime | None
    created_at: datetime


class AdminUserUpdate(StrictRequest):
    """Body of ``PATCH /admin/users/{id}``: at least one of ``role``, ``is_active`` and ``email`` (the new
    sign-in address, normalized like an invitation's)."""

    role: FirmRole | None = None
    is_active: bool | None = None
    email: Email | None = None

    @model_validator(mode="after")
    def _at_least_one(self) -> AdminUserUpdate:
        if self.role is None and self.is_active is None and self.email is None:
            raise ValueError("provide role, is_active and/or email")
        return self


# =========================================================================== invitations
class InvitationCreate(StrictRequest):
    email: Email
    role: FirmRole


class InvitationCreated(BaseModel):
    """Returned once by ``POST /admin/invitations``; ``invite_url`` (with the token) is never shown again."""

    id: uuid.UUID
    email: str
    role: FirmRole
    expires_at: datetime
    invite_url: str


class AdminInvitation(BaseModel):
    """A pending invitation (never contains the token)."""

    id: uuid.UUID
    email: str
    role: FirmRole
    expires_at: datetime
    created_at: datetime
    invited_by: UserRef | None


# =========================================================================== settings
class FirmSettings(BaseModel):
    name: str
    mfa_required: bool
    monthly_ai_budget_usd: BudgetAmount | None = Field(
        description="Monthly AI budget in USD; null = unlimited, 0 = AI disabled."
    )
    legal_profile: LegalProfile = Field(
        description="Jurisdiction pack: document and output languages, taxonomy, starter templates, prompts."
    )
    default_content_language: ContentLanguage = Field(
        description="Default language of new cases; one of the profile's output languages (HU: hu only)."
    )
    ocr_vision_fallback: bool = Field(
        description="Firm switch for AI vision re-reading of low-confidence scans (the deployment switch "
        "must be on as well)."
    )


class FirmSettingsUpdate(StrictRequest):
    """Partial update. ``monthly_ai_budget_usd: null`` explicitly removes the budget (unlimited).

    Changing ``legal_profile`` installs the new profile's missing taxonomy items and starter templates, moves
    a ``default_content_language`` the new profile does not allow to the profile default and, for a profile
    whose new firms have vision OCR off (``in``), switches ``ocr_vision_fallback`` off unless the same request
    sets it. Nothing existing is changed or deleted.
    """

    name: FirmName | None = None
    mfa_required: bool | None = None
    monthly_ai_budget_usd: BudgetInput | None = None
    legal_profile: LegalProfile | None = None
    default_content_language: ContentLanguage | None = None
    ocr_vision_fallback: bool | None = None

    @model_validator(mode="after")
    def _check(self) -> FirmSettingsUpdate:
        if not self.model_fields_set:
            raise ValueError("provide at least one setting")
        for name in (
            "name",
            "mfa_required",
            "legal_profile",
            "default_content_language",
            "ocr_vision_fallback",
        ):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} must not be null")
        return self


class InstalledDefaultsOut(BaseModel):
    """What ``POST /admin/settings/install-defaults`` added (empty lists: everything was already there)."""

    taxonomy_keys: list[str] = Field(description="Added taxonomy items as 'kind:key'.")
    template_names: list[str] = Field(description="Names of the added default (starter) templates.")


# =========================================================================== AI model settings
class AIChoiceOut(BaseModel):
    model: str = Field(description="Claude API model id (on Amazon Bedrock the provider adds 'anthropic.').")
    effort: str


class AIFeatureSettings(BaseModel):
    feature: str = Field(description="analysis, draft, revise, qa or ocr.")
    override: AIChoiceOut | None = Field(
        description="The firm's choice; null = the deployment default applies."
    )
    default: AIChoiceOut = Field(description="The deployment default (VERDICTUM_AI_MODEL_* / _EFFORT_*).")
    effective: AIChoiceOut = Field(description="What new AI work of this feature runs with.")
    server_fallback: bool = Field(
        description="Whether a refusal is retried server-side on another model (Claude API; not Haiku 5.5)."
    )
    max_output_tokens: int = Field(
        description=(
            "Output cap of every call of this feature, thinking included (VERDICTUM_AI_MAX_OUTPUT_TOKENS_*, "
            "else VERDICTUM_AI_MAX_OUTPUT_TOKENS); set by the deployment, not by the firm. An answer that "
            "reaches it is cut off (ai_output_truncated) and still charged."
        )
    )


class AIModelOption(BaseModel):
    model: str
    efforts: list[str] = Field(description="Effort levels the model accepts.")
    server_fallback: bool = Field(
        description=(
            "Whether a refusal of this model would be retried server-side on another model in this "
            "deployment: the same check as features[].server_fallback (Claude API with "
            "VERDICTUM_AI_FALLBACKS on, and a model that has the fallback; never Claude Haiku 5.5)."
        )
    )


class BatchDraftingSettings(BaseModel):
    """Draft generation through the Message Batches API at half price (follow-up FU-8)."""

    enabled: bool = Field(
        description="The firm's setting: new drafts are generated in batch mode (half price, usually within "
        "an hour, at most 24 hours; the lawyer gets an e-mail when the draft is ready). Off by default."
    )
    available: bool = Field(description="Whether this deployment can draft in batch mode.")
    unavailable_reason: Literal["bedrock", "disabled_by_deployment"] | None = Field(
        description="Why not: bedrock (Amazon Bedrock has no Message Batches API) or disabled_by_deployment "
        "(VERDICTUM_AI_BATCH_ENABLED=false); null when available."
    )
    poll_seconds: int = Field(
        description="How often a waiting draft checks its batch (VERDICTUM_AI_BATCH_POLL_SECONDS)."
    )
    email_enabled: bool = Field(
        description="Whether this deployment sends e-mail (VERDICTUM_SMTP_HOST); without it none is sent."
    )


class AIModelSettings(BaseModel):
    """``GET/PATCH /api/admin/ai-settings``: model and effort per AI feature, and batch drafting (firm
    administrators only)."""

    llm_provider: str = Field(description="demo, anthropic or bedrock; the demo provider never calls Claude.")
    features: list[AIFeatureSettings]
    models: list[AIModelOption] = Field(description="The models a firm may choose, with their effort levels.")
    batch_drafting: BatchDraftingSettings


class HearingReminderTime(BaseModel):
    """The local hour of one hearing reminder: the firm's own, the deployment default, the hour in use and the
    hours a firm administrator may choose (whole hours, both bounds included)."""

    hour: int = Field(description="The hour in use: the firm's own, else the deployment default (0-23).")
    default_hour: int = Field(
        description="The deployment default (VERDICTUM_HEARING_REMINDER_HOUR or "
        "VERDICTUM_HEARING_MORNING_REMINDER_HOUR)."
    )
    override: int | None = Field(description="The firm's own hour; null = the deployment default.")
    min_hour: int
    max_hour: int


class HearingReminderSettings(BaseModel):
    """``GET/PATCH /api/admin/hearing-reminders``: the firm's hearing reminder times (India profile; firm
    administrators only; follow-up FU-51)."""

    timezone: str = Field(description="The timezone of the hours: the legal profile's (Asia/Kolkata).")
    deployment_enabled: bool = Field(description="VERDICTUM_HEARING_REMINDERS_ENABLED: false sends none.")
    email_enabled: bool = Field(
        description="Whether this deployment sends e-mail at all (VERDICTUM_SMTP_HOST)."
    )
    evening: HearingReminderTime = Field(description="The reminder the evening before a hearing.")
    morning_enabled: bool = Field(
        description="Whether the firm sends the reminder on the morning of a hearing."
    )
    morning: HearingReminderTime = Field(description="The reminder on the morning of a hearing.")


class HearingReminderSettingsUpdate(StrictRequest):
    """Partial update: ``evening_hour`` and ``morning_hour`` take a whole local hour within their bounds, or
    ``null`` (back to the deployment default); ``morning_enabled`` switches the morning reminder on or off. At
    least one of the three."""

    evening_hour: StrictInt | None = None
    morning_enabled: StrictBool | None = None
    morning_hour: StrictInt | None = None

    @model_validator(mode="after")
    def _check(self) -> HearingReminderSettingsUpdate:
        if not self.model_fields_set:
            raise ValueError("provide evening_hour, morning_enabled or morning_hour")
        if "morning_enabled" in self.model_fields_set and self.morning_enabled is None:
            raise ValueError("morning_enabled must not be null")
        return self


class AIChoiceIn(StrictRequest):
    model: str = Field(max_length=100)
    effort: str = Field(max_length=20)


class AIModelSettingsUpdate(StrictRequest):
    """Partial update: each listed feature gets ``{model, effort}`` or ``null`` (back to the deployment
    default); features not listed keep their setting. ``batch_drafting`` switches batch drafting on or off.
    At least one of the two."""

    features: dict[Annotated[str, StringConstraints(max_length=40)], AIChoiceIn | None] | None = Field(
        default=None, min_length=1, max_length=20
    )
    batch_drafting: bool | None = None

    @model_validator(mode="after")
    def _check(self) -> AIModelSettingsUpdate:
        if self.features is None and self.batch_drafting is None:
            raise ValueError("provide features or batch_drafting")
        return self


# =========================================================================== usage
class UsagePeriod(BaseModel):
    from_: date = Field(serialization_alias="from")
    to: date
    days: int


class UsageTotals(BaseModel):
    cost_usd: Cost
    input_tokens: int
    output_tokens: int
    cache_read_input_tokens: int
    cache_creation_input_tokens: int
    runs: int
    errors: int = Field(description="Calls whose status is not ok (error, refusal, truncated).")


class UsageBudget(BaseModel):
    monthly_usd: BudgetAmount | None = Field(description="null = unlimited")
    spent_this_month_usd: Cost = Field(description="Current UTC calendar month, independent of the period.")
    remaining_usd: Cost | None = Field(description="null when unlimited; never negative")
    exceeded: bool = Field(description="True when new AI work is refused (402 ai_budget_exceeded).")


class UsageDay(BaseModel):
    date: date
    cost_usd: Cost
    runs: int


class UsageByUser(BaseModel):
    user: UserRef | None = Field(description="null for calls without a (still existing) user")
    cost_usd: Cost
    runs: int


class CaseRef(BaseModel):
    id: uuid.UUID
    title: str


class UsageByCase(BaseModel):
    case: CaseRef | None = Field(description="null for calls without a (still existing) case")
    cost_usd: Cost
    runs: int


class UsageByPurpose(BaseModel):
    purpose: str
    cost_usd: Cost
    runs: int


class UsageByFeature(BaseModel):
    feature: str = Field(description="analysis, draft, revise, qa or ocr (the AI model settings' features).")
    runs: int
    truncated: int = Field(
        description="Calls cut off at the output cap (status truncated, error ai_output_truncated)."
    )


class UsageCall(BaseModel):
    id: uuid.UUID
    purpose: str
    model: str
    status: AIUsageStatus
    cost_usd: CallCost
    input_tokens: int
    output_tokens: int
    cache_read_input_tokens: int
    latency_ms: int
    created_at: datetime
    user: UserRef | None
    case: CaseRef | None
    error_code: str | None
    batch: bool = Field(
        description="The call ran through the Message Batches API (batch drafting): its cost is half the "
        "normal price, and latency_ms is the time from submission to the result."
    )


class UsageReport(BaseModel):
    period: UsagePeriod
    totals: UsageTotals
    budget: UsageBudget
    by_day: list[UsageDay] = Field(description="Every day of the period (zero-filled), oldest first.")
    by_user: list[UsageByUser]
    by_case: list[UsageByCase] = Field(description="Top cases by cost (max 100).")
    by_purpose: list[UsageByPurpose]
    by_feature: list[UsageByFeature] = Field(
        description="Calls and truncated calls per AI feature, in the order of the features; only features "
        "with calls in the period."
    )
    recent: list[UsageCall] = Field(description="The last 50 AI calls of the period, newest first.")


# =========================================================================== audit
class AuditEntry(BaseModel):
    id: uuid.UUID
    created_at: datetime
    action: str
    actor: UserRef | None
    target_type: str | None
    target_id: str | None
    case_id: uuid.UUID | None
    ip: str | None
    details: dict[str, Any] | None


# =========================================================================== jobs
JobSubjectKind = Literal["document", "draft", "analysis"]


class AdminJobSubject(BaseModel):
    """What a job works on, looked up in the admin's firm: a document (``label`` its file name), a draft (its
    title) or an analysis run (its step: ``facts``, ``issues`` or ``evidence``). ``deleted`` is true, with
    ``label`` null, when the object no longer exists in the firm."""

    kind: JobSubjectKind
    id: uuid.UUID | None
    label: str | None
    deleted: bool


class AdminJob(APIModel):
    id: uuid.UUID
    kind: str
    status: JobStatus
    attempts: int
    max_attempts: int
    last_error: str | None
    case_id: uuid.UUID | None
    run_after: datetime
    created_at: datetime
    finished_at: datetime | None
    # Resolved in the admin's firm (FU-40): the case's title, the job's subject and the user who started the
    # work (null when unknown, e.g. a budget alert, or no longer in the firm).
    case_title: str | None = None
    subject: AdminJobSubject | None = None
    started_by: UserRef | None = None


# =========================================================================== taxonomy
class AdminTaxonomyItem(APIModel):
    id: uuid.UUID
    kind: TaxonomyKind
    key: str
    label_hu: str
    label_en: str
    label_hi: str | None
    label_mr: str | None
    sort_order: int
    is_active: bool


SortOrder = Annotated[int, Field(ge=0, le=100_000)]
# Length caps only bound the input size; the precise rules (key pattern, 1-100 char labels after trimming) are
# checked by the service so the error details carry the codes ``invalid_key`` / ``invalid_label``.
KeyInput = Annotated[str, StringConstraints(max_length=200)]
LabelInput = Annotated[str, StringConstraints(max_length=1000)]


class TaxonomyCreate(StrictRequest):
    """New taxonomy item. Hungarian-profile firms need ``label_hu`` and ``label_en``; other profiles need
    ``label_en`` only (``label_hu`` is ignored and mirrors ``label_en``). ``label_hi``/``label_mr`` are
    optional."""

    kind: TaxonomyKind
    key: KeyInput
    label_hu: LabelInput | None = None
    label_en: LabelInput
    label_hi: LabelInput | None = None
    label_mr: LabelInput | None = None
    sort_order: SortOrder = 0


class TaxonomyUpdate(StrictRequest):
    """Partial update. ``label_hi``/``label_mr``: ``null`` or an empty string removes the label."""

    label_hu: LabelInput | None = None
    label_en: LabelInput | None = None
    label_hi: LabelInput | None = None
    label_mr: LabelInput | None = None
    sort_order: SortOrder | None = None
    is_active: bool | None = None

    @model_validator(mode="after")
    def _at_least_one(self) -> TaxonomyUpdate:
        if not self.model_fields_set:
            raise ValueError("provide at least one field")
        for name in ("label_hu", "label_en", "sort_order", "is_active"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} must not be null")
        return self


__all__ = [
    "AdminInvitation",
    "AdminJob",
    "AdminJobSubject",
    "AdminTaxonomyItem",
    "AdminUser",
    "AdminUserUpdate",
    "AuditEntry",
    "CaseRef",
    "FirmSettings",
    "FirmSettingsUpdate",
    "HearingReminderSettings",
    "HearingReminderSettingsUpdate",
    "HearingReminderTime",
    "InstalledDefaultsOut",
    "InvitationCreate",
    "InvitationCreated",
    "TaxonomyCreate",
    "TaxonomyUpdate",
    "UsageBudget",
    "UsageByCase",
    "UsageByPurpose",
    "UsageByUser",
    "UsageCall",
    "UsageDay",
    "UsagePeriod",
    "UsageReport",
    "UsageTotals",
]
