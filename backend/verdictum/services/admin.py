"""Firm administration: users, invitations, firm settings, AI usage reporting, audit log, jobs and taxonomy.

Every function is scoped to one firm (the administrator's): objects of other firms behave exactly like missing
ones (404 ``not_found``). Mutations write an audit event in the same transaction and commit.

Notable rules:

* A firm always keeps at least one active administrator (409 ``last_admin``); concurrent admin changes are
  serialized with a row lock on the firm (PostgreSQL).
* Administrators cannot deactivate themselves or reset their own MFA (409 ``cannot_modify_self``); the latter
  would bypass the password + code check of ``/api/auth/mfa/disable``.
* Invitation tokens are 256-bit random values; only their SHA-256 is stored and the link is returned once.
* Usage totals are summed as integer micro-dollars in SQL, so they are exact ``Decimal`` values on SQLite and
  PostgreSQL alike.
* The audit CSV export pages through the log with keyset pagination, one short transaction per batch, so a
  slow download never holds a database transaction open.
* Switching the firm's legal profile is non-destructive: it installs the new profile's missing taxonomy and
  starter templates, moves a default language the new profile does not allow to the profile default, and for
  a profile whose new firms have vision OCR off (``in``) switches the firm's vision fallback off unless the
  same request sets it. A switch never turns vision on (``firm.legal_profile_changed``).
* The Claude model and effort per AI feature (``firms.ai_model_settings``, :mod:`verdictum.ai.model_choice`)
  are changed by firm administrators only; each feature whose stored choice changes is audited separately as
  ``firm.ai_model_settings_changed`` with the previous and the new model and effort.
* Taxonomy labels: Hungarian-profile firms need ``label_hu`` and ``label_en``; other profiles need
  ``label_en``, and ``label_hu`` mirrors it. ``label_hi``/``label_mr`` are optional everywhere.
"""

from __future__ import annotations

import csv
import io
import json
import logging
import re
import uuid
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import BigInteger, ColumnElement, Date, and_, case, cast, func, or_, select, update
from sqlalchemy.orm import InstrumentedAttribute, Session, sessionmaker
from starlette.requests import Request

from verdictum import timeutils
from verdictum.ai import model_choice
from verdictum.api.deps import AuthContext, Pagination
from verdictum.config import Settings
from verdictum.db import set_tenant
from verdictum.errors import AppError, conflict, not_found, validation_failed
from verdictum.languages import ProfileSpec, profile_spec
from verdictum.models import (
    AIUsage,
    AnalysisRun,
    AuditEvent,
    AuthSession,
    Case,
    Document,
    Draft,
    Firm,
    Invitation,
    Job,
    TaxonomyItem,
    User,
)
from verdictum.schemas.admin import (
    AdminInvitation,
    AdminUser,
    AIChoiceOut,
    AIFeatureSettings,
    AIModelOption,
    AIModelSettings,
    AIModelSettingsUpdate,
    AuditEntry,
    CaseRef,
    FirmSettings,
    FirmSettingsUpdate,
    TaxonomyCreate,
    TaxonomyUpdate,
    UsageBudget,
    UsageByCase,
    UsageByFeature,
    UsageByPurpose,
    UsageByUser,
    UsageCall,
    UsageDay,
    UsagePeriod,
    UsageReport,
    UsageTotals,
)
from verdictum.schemas.common import UserRef, clean_text
from verdictum.security.sessions import generate_token, hash_token, revoke_user_sessions
from verdictum.services import audit, drafting, taxonomy, usage
from verdictum.timeutils import utcnow

if TYPE_CHECKING:
    from verdictum.services.legal_profiles import InstalledDefaults

logger = logging.getLogger("verdictum.admin")

INVITATION_TTL = timedelta(hours=72)
INVITE_CREATE_LIMIT = 30
INVITE_CREATE_WINDOW_S = 3600
AUDIT_EXPORT_LIMIT = 30
AUDIT_EXPORT_WINDOW_S = 3600

MAX_PERIOD_DAYS = 366
MIN_REPORT_DATE = date(2000, 1, 1)
MAX_REPORT_DATE = date(2999, 12, 31)
RECENT_CALLS = 50
TOP_CASES = 100
_MICRO = 1_000_000
_MICRO_QUANTUM = Decimal("0.000001")

EXPORT_MAX_ROWS = 100_000
EXPORT_BATCH_SIZE = 500
UTF8_BOM = chr(0xFEFF)  # byte order mark: lets Excel detect UTF-8 (Hungarian accents)
CSV_COLUMNS = (
    "created_at",
    "action",
    "actor_email",
    "target_type",
    "target_id",
    "case_id",
    "ip",
    "details_json",
)
# Spreadsheet applications evaluate cells starting with these characters as formulas (CSV injection).
CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")

TAXONOMY_KEY_RE = re.compile(r"^[a-z0-9_]{2,40}$")
TAXONOMY_LABEL_MAX = 100
_DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")  # ASCII digits only
_ACTION_RE = re.compile(r"^[a-z0-9_.]{1,100}$")
_JOB_KIND_RE = re.compile(r"^[a-z][a-z0-9_.]{0,63}$")
ACTIVE_JOB_STATUSES = ("queued", "running")


# =========================================================================== helpers
def _day_start(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=UTC)


def _user_ref(user: User | None) -> UserRef | None:
    return UserRef(id=user.id, full_name=user.full_name, email=user.email) if user is not None else None


def _users_by_id(db: Session, firm_id: uuid.UUID, ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, User]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = db.scalars(select(User).where(User.firm_id == firm_id, User.id.in_(sorted(wanted))))
    return {u.id: u for u in rows}


def _cases_by_id(db: Session, firm_id: uuid.UUID, ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, Case]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = db.scalars(select(Case).where(Case.firm_id == firm_id, Case.id.in_(sorted(wanted))))
    return {c.id: c for c in rows}


def _rowcount(result: object) -> int:
    return int(getattr(result, "rowcount", 0) or 0)


def _lock_firm(db: Session, firm_id: uuid.UUID) -> None:
    """Serialize administrative changes of one firm (``SELECT … FOR UPDATE``; a no-op on SQLite)."""
    db.execute(select(Firm.id).where(Firm.id == firm_id).with_for_update())


# =========================================================================== users
def active_session_counts(db: Session, firm_id: uuid.UUID, settings: Settings) -> dict[uuid.UUID, int]:
    now = utcnow()
    idle_cutoff = now - timedelta(minutes=settings.session_idle_minutes)
    rows = db.execute(
        select(AuthSession.user_id, func.count(AuthSession.id))
        .where(
            AuthSession.firm_id == firm_id,
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > now,
            AuthSession.last_seen_at >= idle_cutoff,
        )
        .group_by(AuthSession.user_id)
    )
    return {user_id: int(count) for user_id, count in rows}


def admin_user_view(user: User, *, active_sessions: int, now: datetime | None = None) -> AdminUser:
    current = now or utcnow()
    locked = user.locked_until if user.locked_until is not None and user.locked_until > current else None
    return AdminUser(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        locale=user.locale,
        is_active=user.is_active,
        mfa_enabled=user.mfa_enabled,
        locked_until=locked,
        failed_login_count=user.failed_login_count or 0,
        active_sessions=active_sessions,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
    )


def list_users(db: Session, firm_id: uuid.UUID, settings: Settings) -> list[AdminUser]:
    """All users of the firm (active and inactive), sorted by name."""
    counts = active_session_counts(db, firm_id, settings)
    users = db.scalars(select(User).where(User.firm_id == firm_id).order_by(User.full_name, User.email))
    now = utcnow()
    return [admin_user_view(u, active_sessions=counts.get(u.id, 0), now=now) for u in users]


def user_view(db: Session, user: User, settings: Settings) -> AdminUser:
    counts = active_session_counts(db, user.firm_id, settings)
    return admin_user_view(user, active_sessions=counts.get(user.id, 0))


def get_firm_user(db: Session, firm_id: uuid.UUID, user_id: uuid.UUID, *, fresh: bool = False) -> User:
    """A user of ``firm_id`` or 404. ``fresh`` re-reads the row even if the session already holds it."""
    stmt = select(User).where(User.id == user_id, User.firm_id == firm_id)
    if fresh:
        stmt = stmt.execution_options(populate_existing=True)
    user = db.scalar(stmt)
    if user is None:
        raise not_found()
    return user


def _other_active_admins(db: Session, firm_id: uuid.UUID, user_id: uuid.UUID) -> int:
    return int(
        db.scalar(
            select(func.count(User.id)).where(
                User.firm_id == firm_id,
                User.role == "admin",
                User.is_active.is_(True),
                User.id != user_id,
            )
        )
        or 0
    )


def update_user(
    db: Session,
    auth: AuthContext,
    user_id: uuid.UUID,
    *,
    role: str | None,
    is_active: bool | None,
    request: Request | None = None,
) -> User:
    """Change a user's firm role and/or active flag (deactivation revokes every session). Commits."""
    _lock_firm(db, auth.firm_id)
    user = get_firm_user(db, auth.firm_id, user_id, fresh=True)
    if is_active is False and user.id == auth.user_id:
        raise conflict("cannot_modify_self", "You cannot deactivate your own account")
    new_role = role if role is not None else user.role
    new_active = is_active if is_active is not None else user.is_active
    loses_admin = user.role == "admin" and user.is_active and (new_role != "admin" or not new_active)
    if loses_admin and _other_active_admins(db, auth.firm_id, user.id) == 0:
        raise conflict("last_admin", "The firm must keep at least one active administrator")

    if role is not None and role != user.role:
        previous = user.role
        user.role = role
        audit.record(
            db,
            action="user.updated",
            actor=auth.user,
            firm_id=auth.firm_id,
            target_type="user",
            target_id=user.id,
            request=request,
            details={"field": "role", "from": previous, "to": role},
        )
    if is_active is not None and is_active != user.is_active:
        user.is_active = is_active
        if is_active:
            audit.record(
                db,
                action="user.reactivated",
                actor=auth.user,
                firm_id=auth.firm_id,
                target_type="user",
                target_id=user.id,
                request=request,
            )
        else:
            revoked = revoke_user_sessions(db, user.id)
            audit.record(
                db,
                action="user.deactivated",
                actor=auth.user,
                firm_id=auth.firm_id,
                target_type="user",
                target_id=user.id,
                request=request,
                details={"revoked_sessions": revoked},
            )
    db.commit()
    return user


def reset_mfa(db: Session, auth: AuthContext, user_id: uuid.UUID, *, request: Request | None = None) -> User:
    """Remove a user's MFA enrolment (secret, pending secret, recovery codes) and revoke their sessions."""
    user = get_firm_user(db, auth.firm_id, user_id)
    if user.id == auth.user_id:
        raise conflict(
            "cannot_modify_self", "Use your account security settings to change your own multi-factor setup"
        )
    was_enabled = bool(user.mfa_enabled)
    user.mfa_enabled = False
    user.mfa_secret_enc = None
    user.mfa_pending_secret_enc = None
    user.mfa_recovery_hashes = None
    user.mfa_last_step = None
    revoked = revoke_user_sessions(db, user.id)
    audit.record(
        db,
        action="user.mfa_reset",
        actor=auth.user,
        firm_id=auth.firm_id,
        target_type="user",
        target_id=user.id,
        request=request,
        details={"mfa_was_enabled": was_enabled, "revoked_sessions": revoked},
    )
    db.commit()
    return user


def revoke_sessions(
    db: Session, auth: AuthContext, user_id: uuid.UUID, *, request: Request | None = None
) -> User:
    """Revoke every session of a user. For the caller's own account the current session is kept."""
    user = get_firm_user(db, auth.firm_id, user_id)
    keep = auth.session.id if user.id == auth.user_id else None
    revoked = revoke_user_sessions(db, user.id, except_session_id=keep)
    audit.record(
        db,
        action="auth.session.revoked",
        actor=auth.user,
        firm_id=auth.firm_id,
        target_type="user",
        target_id=user.id,
        request=request,
        details={"scope": "all", "revoked": revoked, "kept_current": keep is not None, "by_admin": True},
    )
    db.commit()
    return user


def unlock_user(
    db: Session, auth: AuthContext, user_id: uuid.UUID, *, request: Request | None = None
) -> User:
    """Clear a login lockout (``locked_until``) and the consecutive-failure counter."""
    user = get_firm_user(db, auth.firm_id, user_id)
    was_locked = user.locked_until is not None and user.locked_until > utcnow()
    user.locked_until = None
    user.failed_login_count = 0
    audit.record(
        db,
        action="user.unlocked",
        actor=auth.user,
        firm_id=auth.firm_id,
        target_type="user",
        target_id=user.id,
        request=request,
        details={"was_locked": was_locked},
    )
    db.commit()
    return user


# =========================================================================== invitations
def create_invitation(
    db: Session,
    auth: AuthContext,
    *,
    email: str,
    role: str,
    public_url: str,
    request: Request | None = None,
) -> tuple[Invitation, str]:
    """Create an invitation; returns ``(invitation, invite_url)``. The URL (with the token) exists only here.

    ``email`` must already be normalized (``schemas.auth.Email``). An address that belongs to an account in
    ANY firm is refused with 409 ``email_in_use`` (without saying which firm). Earlier pending invitations of
    the same firm for the same address are revoked.
    """
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise conflict("email_in_use", "This e-mail address cannot be invited")
    now = utcnow()
    replaced = _rowcount(
        db.execute(
            update(Invitation)
            .where(
                Invitation.firm_id == auth.firm_id,
                Invitation.email == email,
                Invitation.accepted_at.is_(None),
                Invitation.revoked_at.is_(None),
            )
            .values(revoked_at=now)
            .execution_options(synchronize_session=False)
        )
    )
    token = generate_token()
    invitation = Invitation(
        id=uuid.uuid4(),
        firm_id=auth.firm_id,
        email=email,
        role=role,
        token_hash=hash_token(token),
        invited_by_id=auth.user_id,
        expires_at=now + INVITATION_TTL,
        created_at=now,
    )
    db.add(invitation)
    audit.record(
        db,
        action="user.invited",
        actor=auth.user,
        firm_id=auth.firm_id,
        target_type="invitation",
        target_id=invitation.id,
        request=request,
        details={"email": email, "role": role, "replaced_invitations": replaced},
    )
    db.commit()
    logger.info(
        "invitation created", extra={"invitation_id": str(invitation.id), "firm_id": str(auth.firm_id)}
    )
    return invitation, f"{public_url.rstrip('/')}/invite/{token}"


def list_pending_invitations(db: Session, firm_id: uuid.UUID) -> list[AdminInvitation]:
    """Invitations that can still be accepted (not accepted, revoked or expired), newest first."""
    rows = list(
        db.scalars(
            select(Invitation)
            .where(
                Invitation.firm_id == firm_id,
                Invitation.accepted_at.is_(None),
                Invitation.revoked_at.is_(None),
                Invitation.expires_at > utcnow(),
            )
            .order_by(Invitation.created_at.desc(), Invitation.id.desc())
        )
    )
    inviters = _users_by_id(db, firm_id, (r.invited_by_id for r in rows))
    return [
        AdminInvitation(
            id=r.id,
            email=r.email,
            role=r.role,
            expires_at=r.expires_at,
            created_at=r.created_at,
            invited_by=_user_ref(inviters.get(r.invited_by_id)) if r.invited_by_id else None,
        )
        for r in rows
    ]


def revoke_invitation(
    db: Session, auth: AuthContext, invitation_id: uuid.UUID, *, request: Request | None = None
) -> None:
    """Revoke an invitation (idempotent for revoked/expired ones; 409 ``invitation_invalid`` if accepted)."""
    invitation = db.scalar(
        select(Invitation).where(Invitation.id == invitation_id, Invitation.firm_id == auth.firm_id)
    )
    if invitation is None:
        raise not_found()
    if invitation.accepted_at is not None:
        raise conflict("invitation_invalid", "This invitation has already been accepted")
    if invitation.revoked_at is not None:
        return
    invitation.revoked_at = utcnow()
    audit.record(
        db,
        action="invitation.revoked",
        actor=auth.user,
        firm_id=auth.firm_id,
        target_type="invitation",
        target_id=invitation.id,
        request=request,
        details={"email": invitation.email, "role": invitation.role},
    )
    db.commit()


# =========================================================================== settings
def firm_settings(firm: Firm) -> FirmSettings:
    budget = firm.monthly_ai_budget_usd
    return FirmSettings(
        name=firm.name,
        mfa_required=bool(firm.mfa_required),
        monthly_ai_budget_usd=Decimal(budget) if budget is not None else None,
        legal_profile=profile_spec(firm.legal_profile).code,
        default_content_language=firm.default_content_language,
        ocr_vision_fallback=bool(firm.ocr_vision_fallback),
    )


def _check_default_language(firm: Firm, body: FirmSettingsUpdate, spec: ProfileSpec) -> None:
    """422 unless a requested default language is an output language of the (new) profile.

    The stored value is accepted unchanged as long as the profile does not change.
    """
    language = body.default_content_language
    if "default_content_language" not in body.model_fields_set or language is None:
        return
    unchanged = language == firm.default_content_language and spec.code == firm.legal_profile
    if not unchanged and language not in spec.output_languages:
        raise validation_failed({"default_content_language": ["invalid_language"]})


def _switch_profile(
    db: Session,
    auth: AuthContext,
    firm: Firm,
    body: FirmSettingsUpdate,
    spec: ProfileSpec,
    *,
    request: Request | None,
) -> None:
    """Apply a legal profile switch to the locked ``firm`` and record ``firm.legal_profile_changed``.

    Side effects of the switch (not requested in the same PATCH) are reported in the audit details: a default
    language the new profile does not allow becomes the profile default, and vision OCR is switched off when
    new firms of the profile have it off. Then the profile's missing defaults are installed.
    """
    from verdictum.services import legal_profiles  # it imports _lock_firm from this module

    fields = body.model_fields_set
    details: dict[str, Any] = {"from": firm.legal_profile, "to": spec.code}
    firm.legal_profile = spec.code
    if (
        "default_content_language" not in fields
        and firm.default_content_language not in spec.output_languages
    ):
        details["default_content_language"] = {
            "from": firm.default_content_language,
            "to": spec.default_content_language,
        }
        firm.default_content_language = spec.default_content_language
    if "ocr_vision_fallback" not in fields and not spec.vision_fallback_default and firm.ocr_vision_fallback:
        details["ocr_vision_fallback"] = {"from": True, "to": False}
        firm.ocr_vision_fallback = False
    installed = legal_profiles.install_missing_defaults(db, firm, created_by_id=auth.user_id)
    details["taxonomy_keys"] = installed.taxonomy_keys
    details["template_names"] = installed.template_names
    audit.record(
        db,
        action="firm.legal_profile_changed",
        actor=auth.user,
        firm_id=auth.firm_id,
        target_type="firm",
        target_id=firm.id,
        request=request,
        details=details,
    )


def update_settings(
    db: Session, auth: AuthContext, body: FirmSettingsUpdate, *, request: Request | None = None
) -> Firm:
    """Apply a partial settings update (audited as ``settings.updated`` with before/after values). Commits.

    Enabling ``mfa_required`` does not end anybody's session: users without MFA (including the calling
    administrator) are limited to MFA enrolment by the regular authentication gate from their next request on.

    A ``legal_profile`` change is audited separately as ``firm.legal_profile_changed`` (see the module
    docstring); the other fields of the same request still go into ``settings.updated``. 422
    ``{fields: {default_content_language: ["invalid_language"]}}`` when the default language is not an output
    language of the (new) profile.
    """
    # lock + re-read (the request already loaded the firm; another admin may have changed it since)
    firm = db.scalar(
        select(Firm)
        .where(Firm.id == auth.firm_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if firm is None:  # the firm of an authenticated user always exists
        raise not_found()
    fields = body.model_fields_set
    spec = profile_spec(body.legal_profile if body.legal_profile is not None else firm.legal_profile)
    _check_default_language(firm, body, spec)
    if spec.code != firm.legal_profile:
        _switch_profile(db, auth, firm, body, spec, request=request)
    changes: dict[str, dict[str, Any]] = {}
    if "name" in fields and body.name is not None and body.name != firm.name:
        changes["name"] = {"from": firm.name, "to": body.name}
        firm.name = body.name
    if "mfa_required" in fields and body.mfa_required is not None and body.mfa_required != firm.mfa_required:
        changes["mfa_required"] = {"from": bool(firm.mfa_required), "to": body.mfa_required}
        firm.mfa_required = body.mfa_required
    if "monthly_ai_budget_usd" in fields:
        new_budget = (
            body.monthly_ai_budget_usd.quantize(Decimal("0.01"))
            if body.monthly_ai_budget_usd is not None
            else None
        )
        old = firm.monthly_ai_budget_usd
        old_budget = Decimal(old).quantize(Decimal("0.01")) if old is not None else None
        if new_budget != old_budget:
            changes["monthly_ai_budget_usd"] = {
                "from": str(old_budget) if old_budget is not None else None,
                "to": str(new_budget) if new_budget is not None else None,
            }
            firm.monthly_ai_budget_usd = new_budget
    language = body.default_content_language
    if language is not None and language != firm.default_content_language:
        changes["default_content_language"] = {"from": firm.default_content_language, "to": language}
        firm.default_content_language = language
    vision = body.ocr_vision_fallback
    if vision is not None and vision != bool(firm.ocr_vision_fallback):
        changes["ocr_vision_fallback"] = {"from": bool(firm.ocr_vision_fallback), "to": vision}
        firm.ocr_vision_fallback = vision
    if changes:
        audit.record(
            db,
            action="settings.updated",
            actor=auth.user,
            firm_id=auth.firm_id,
            target_type="firm",
            target_id=firm.id,
            request=request,
            details={"changes": changes},
        )
    db.commit()
    return firm


def install_defaults(db: Session, auth: AuthContext, *, request: Request | None = None) -> InstalledDefaults:
    """Install the current legal profile's missing defaults (audited ``firm.defaults_installed``). Commits."""
    from verdictum.services import legal_profiles  # it imports _lock_firm from this module

    installed = legal_profiles.install_profile_defaults(db, auth.firm, actor=auth.user, request=request)
    db.commit()
    return installed


# =========================================================================== AI model settings
def _choice_out(choice: model_choice.AIChoice) -> AIChoiceOut:
    return AIChoiceOut(model=choice.model, effort=choice.effort)


def ai_model_settings(firm: Firm, settings: Settings) -> AIModelSettings:
    """Per AI feature: the firm's override, the deployment default, the effective model and effort, whether a
    refusal falls back server-side and the output cap. ``server_fallback`` takes the deployment into account,
    for the features and for the models alike (Claude API with ``VERDICTUM_AI_FALLBACKS`` on)."""
    on_claude_api = settings.llm_provider == "anthropic" and settings.ai_fallbacks
    features: list[AIFeatureSettings] = []
    for feature in model_choice.AI_FEATURES:
        override = model_choice.firm_override(firm.ai_model_settings, feature)
        default = model_choice.deployment_default(settings, feature)
        effective = override or default
        features.append(
            AIFeatureSettings(
                feature=feature,
                override=_choice_out(override) if override else None,
                default=_choice_out(default),
                effective=_choice_out(effective),
                server_fallback=on_claude_api and model_choice.supports_server_fallback(effective.model),
                max_output_tokens=model_choice.max_output_tokens(settings, feature),
            )
        )
    return AIModelSettings(
        llm_provider=settings.llm_provider,
        features=features,
        models=[
            AIModelOption(
                model=model,
                efforts=list(model_choice.MODEL_EFFORTS[model]),
                server_fallback=on_claude_api and model_choice.supports_server_fallback(model),
            )
            for model in model_choice.FIRM_MODELS
        ],
    )


def _ai_settings_errors(body: AIModelSettingsUpdate) -> dict[str, list[str]]:
    errors: dict[str, list[str]] = {}
    for feature, choice in body.features.items():
        if not model_choice.is_feature(feature):
            errors[f"features.{feature}"] = [model_choice.UNKNOWN_FEATURE]
        elif choice is not None:
            for field, codes in model_choice.choice_errors(choice.model, choice.effort).items():
                errors[f"features.{feature}.{field}"] = codes
    return errors


def update_ai_settings(
    db: Session,
    auth: AuthContext,
    body: AIModelSettingsUpdate,
    settings: Settings,
    *,
    request: Request | None = None,
) -> Firm:
    """Set (``{model, effort}``) or clear (``null``) the model and effort of the listed AI features. Commits.

    422 ``validation_error`` with ``fields`` ``features.<feature>`` (``unknown_feature``),
    ``features.<feature>.model`` (``unknown_model``: not one of ``model_choice.FIRM_MODELS``) or
    ``features.<feature>.effort`` (``unsupported_effort``: not accepted by that model); then nothing is
    stored.
    Every feature whose stored choice changes gets one ``firm.ai_model_settings_changed`` event with the
    previous and the new model and effort and whether each side is the deployment default; an unchanged
    feature gets none. New AI work of every user of the firm uses the new values; running jobs keep theirs.
    """
    errors = _ai_settings_errors(body)
    if errors:
        raise validation_failed(errors)
    firm = db.scalar(
        select(Firm)
        .where(Firm.id == auth.firm_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if firm is None:  # the firm of an authenticated user always exists
        raise not_found()
    stored: dict[str, Any] = dict(firm.ai_model_settings or {})
    for feature, choice in body.features.items():
        if not model_choice.is_feature(feature):  # rejected above; narrows the type
            continue
        previous = model_choice.firm_override(stored, feature)
        new = model_choice.AIChoice(model=choice.model, effort=choice.effort) if choice is not None else None
        if new is None:
            stored.pop(feature, None)
        else:
            stored[feature] = {"model": new.model, "effort": new.effort}
        if previous == new:
            continue
        default = model_choice.deployment_default(settings, feature)
        before, after = previous or default, new or default
        audit.record(
            db,
            action="firm.ai_model_settings_changed",
            actor=auth.user,
            firm_id=auth.firm_id,
            target_type="firm",
            target_id=firm.id,
            request=request,
            details={
                "feature": feature,
                "previous_model": before.model,
                "previous_effort": before.effort,
                "previous_is_default": previous is None,
                "new_model": after.model,
                "new_effort": after.effort,
                "new_is_default": new is None,
            },
        )
    firm.ai_model_settings = stored or None
    db.commit()
    return firm


# =========================================================================== usage
def _invalid_period(message: str, fields: dict[str, list[str]], **extra: Any) -> AppError:
    return AppError("invalid_period", 422, message, {"fields": fields, **extra})


def parse_date_param(name: str, raw: str | None) -> date | None:
    """Strict ``YYYY-MM-DD`` (UTC calendar day); empty/missing → ``None``; else 422 ``invalid_period``."""
    if raw is None or not raw.strip():
        return None
    value = raw.strip()
    if not _DATE_RE.fullmatch(value):
        raise _invalid_period("Dates must use the format YYYY-MM-DD", {name: ["invalid_date"]})
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise _invalid_period("Invalid calendar date", {name: ["invalid_date"]}) from exc
    if not MIN_REPORT_DATE <= parsed <= MAX_REPORT_DATE:
        raise _invalid_period("Date out of range", {name: ["out_of_range"]})
    return parsed


def _month_end(day: date) -> date:
    first_next = date(day.year + 1, 1, 1) if day.month == 12 else date(day.year, day.month + 1, 1)
    return first_next - timedelta(days=1)


def resolve_usage_period(raw_from: str | None, raw_to: str | None, *, today: date) -> tuple[date, date]:
    """Inclusive ``(from, to)``. Default: the current UTC month; a missing bound extends to its month edge.

    Raises 422 ``invalid_period`` for malformed dates, ``from > to`` or more than 366 days.
    """
    start = parse_date_param("from", raw_from)
    end = parse_date_param("to", raw_to)
    if start is None:
        start = end.replace(day=1) if end is not None else today.replace(day=1)
    if end is None:
        end = _month_end(start)
    if start > end:
        raise _invalid_period("'from' must not be after 'to'", {"from": ["after_to"]})
    if (end - start).days + 1 > MAX_PERIOD_DAYS:
        raise _invalid_period(
            f"The period may span at most {MAX_PERIOD_DAYS} days",
            {"to": ["period_too_long"]},
            max_days=MAX_PERIOD_DAYS,
        )
    return start, end


def _micro_sum() -> ColumnElement[Any]:
    """Exact cost sum in integer micro-dollars (``Numeric(12, 6)`` → integer; no float drift on SQLite)."""
    return func.coalesce(func.sum(cast(func.round(AIUsage.cost_usd * _MICRO), BigInteger)), 0)


def _usd(micro: object) -> Decimal:
    return (Decimal(int(Decimal(str(micro or 0)))) / _MICRO).quantize(_MICRO_QUANTUM)


def _utc_day(dialect: str) -> ColumnElement[Any]:
    """UTC calendar day of ``AIUsage.created_at`` (SQLite stores naive UTC text; PostgreSQL converts).

    On SQLite the day is the ``YYYY-MM-DD`` prefix of the stored text: older SQLite versions (e.g. 3.46)
    round fractional seconds inside ``date()``, so ``23:59:59.999999`` would land on the next day.
    """
    if dialect == "postgresql":
        return cast(func.timezone("UTC", AIUsage.created_at), Date)
    return func.substr(AIUsage.created_at, 1, 10)


def _as_date(value: object) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def usage_report(db: Session, firm: Firm, *, start: date, end: date) -> UsageReport:
    """Aggregate the firm's AI usage for the inclusive UTC day range ``[start, end]``."""
    lo, hi = _day_start(start), _day_start(end + timedelta(days=1))
    scope = (AIUsage.firm_id == firm.id, AIUsage.created_at >= lo, AIUsage.created_at < hi)
    runs = func.count(AIUsage.id)

    def tokens(column: InstrumentedAttribute[int]) -> ColumnElement[Any]:
        return func.coalesce(func.sum(column), 0)

    total_row = db.execute(
        select(
            _micro_sum(),
            tokens(AIUsage.input_tokens),
            tokens(AIUsage.output_tokens),
            tokens(AIUsage.cache_read_input_tokens),
            tokens(AIUsage.cache_creation_input_tokens),
            runs,
            func.coalesce(func.sum(case((AIUsage.status != "ok", 1), else_=0)), 0),
        ).where(*scope)
    ).one()
    totals = UsageTotals(
        cost_usd=_usd(total_row[0]),
        input_tokens=int(total_row[1]),
        output_tokens=int(total_row[2]),
        cache_read_input_tokens=int(total_row[3]),
        cache_creation_input_tokens=int(total_row[4]),
        runs=int(total_row[5]),
        errors=int(total_row[6]),
    )

    # by day — the day expression is computed once in a subquery so GROUP BY works on every dialect
    day_sub = (
        select(_utc_day(db.get_bind().dialect.name).label("day"), AIUsage.cost_usd, AIUsage.id)
        .where(*scope)
        .subquery()
    )
    day_rows = db.execute(
        select(
            day_sub.c.day,
            func.coalesce(func.sum(cast(func.round(day_sub.c.cost_usd * _MICRO), BigInteger)), 0),
            func.count(day_sub.c.id),
        ).group_by(day_sub.c.day)
    )
    per_day: dict[date, tuple[Decimal, int]] = {}
    for day_value, micro, count in day_rows:
        per_day[_as_date(day_value)] = (_usd(micro), int(count))
    by_day: list[UsageDay] = []
    day = start
    while day <= end:
        cost_value, count = per_day.get(day, (Decimal(0), 0))
        by_day.append(UsageDay(date=day, cost_usd=cost_value, runs=count))
        day += timedelta(days=1)

    # by user
    user_rows = list(
        db.execute(select(AIUsage.user_id, _micro_sum(), runs).where(*scope).group_by(AIUsage.user_id))
    )
    users = _users_by_id(db, firm.id, (r[0] for r in user_rows))
    user_buckets: dict[uuid.UUID | None, list[int]] = {}
    for user_id, micro, count in user_rows:
        key = user_id if user_id in users else None
        bucket = user_buckets.setdefault(key, [0, 0])
        bucket[0] += int(Decimal(str(micro or 0)))
        bucket[1] += int(count)
    by_user = sorted(
        (
            UsageByUser(user=_user_ref(users[k]) if k is not None else None, cost_usd=_usd(v[0]), runs=v[1])
            for k, v in user_buckets.items()
        ),
        key=lambda item: (-item.cost_usd, -item.runs, item.user.full_name.casefold() if item.user else "~"),
    )

    # by case (top N by cost)
    case_rows = list(
        db.execute(select(AIUsage.case_id, _micro_sum(), runs).where(*scope).group_by(AIUsage.case_id))
    )
    cases = _cases_by_id(db, firm.id, (r[0] for r in case_rows))
    case_buckets: dict[uuid.UUID | None, list[int]] = {}
    for case_id, micro, count in case_rows:
        key = case_id if case_id in cases else None
        bucket = case_buckets.setdefault(key, [0, 0])
        bucket[0] += int(Decimal(str(micro or 0)))
        bucket[1] += int(count)
    by_case = sorted(
        (
            UsageByCase(
                case=CaseRef(id=cases[k].id, title=cases[k].title) if k is not None else None,
                cost_usd=_usd(v[0]),
                runs=v[1],
            )
            for k, v in case_buckets.items()
        ),
        key=lambda item: (-item.cost_usd, -item.runs, item.case.title.casefold() if item.case else "~"),
    )[:TOP_CASES]

    # by purpose
    by_purpose = sorted(
        (
            UsageByPurpose(purpose=purpose, cost_usd=_usd(micro), runs=int(count))
            for purpose, micro, count in db.execute(
                select(AIUsage.purpose, _micro_sum(), runs).where(*scope).group_by(AIUsage.purpose)
            )
        ),
        key=lambda item: (-item.cost_usd, -item.runs, item.purpose),
    )

    # by AI feature: how many calls were cut off at the output cap (FU-4)
    feature_counts: dict[str, list[int]] = {}
    for purpose, count, truncated in db.execute(
        select(
            AIUsage.purpose,
            runs,
            func.coalesce(func.sum(case((AIUsage.status == "truncated", 1), else_=0)), 0),
        )
        .where(*scope)
        .group_by(AIUsage.purpose)
    ):
        feature = usage.feature_of_purpose(purpose)
        if feature is None:
            continue
        bucket = feature_counts.setdefault(feature, [0, 0])
        bucket[0] += int(count)
        bucket[1] += int(truncated)
    by_feature = [
        UsageByFeature(feature=feature, runs=feature_counts[feature][0], truncated=feature_counts[feature][1])
        for feature in model_choice.AI_FEATURES
        if feature in feature_counts
    ]

    # recent calls
    recent_rows = list(
        db.scalars(
            select(AIUsage)
            .where(*scope)
            .order_by(AIUsage.created_at.desc(), AIUsage.id.desc())
            .limit(RECENT_CALLS)
        )
    )
    recent_users = _users_by_id(db, firm.id, (r.user_id for r in recent_rows))
    recent_cases = _cases_by_id(db, firm.id, (r.case_id for r in recent_rows))
    recent: list[UsageCall] = []
    for row in recent_rows:
        case_obj = recent_cases.get(row.case_id) if row.case_id else None
        recent.append(
            UsageCall(
                id=row.id,
                purpose=row.purpose,
                model=row.model,
                status=row.status,
                cost_usd=Decimal(str(row.cost_usd or 0)).quantize(_MICRO_QUANTUM),
                input_tokens=row.input_tokens,
                output_tokens=row.output_tokens,
                cache_read_input_tokens=row.cache_read_input_tokens,
                latency_ms=row.latency_ms,
                created_at=row.created_at,
                user=_user_ref(recent_users.get(row.user_id)) if row.user_id else None,
                case=CaseRef(id=case_obj.id, title=case_obj.title) if case_obj else None,
                error_code=row.error_code,
            )
        )

    return UsageReport(
        period=UsagePeriod(from_=start, to=end, days=(end - start).days + 1),
        totals=totals,
        budget=budget_status(db, firm),
        by_day=by_day,
        by_user=by_user,
        by_case=by_case,
        by_purpose=by_purpose,
        by_feature=by_feature,
        recent=recent,
    )


def budget_status(db: Session, firm: Firm) -> UsageBudget:
    """Month-to-date spend against the monthly budget; ``exceeded`` is the rule of ``usage.check_budget``."""
    spent = usage.month_to_date_spend(db, firm.id)
    raw = firm.monthly_ai_budget_usd
    if raw is None:
        return UsageBudget(monthly_usd=None, spent_this_month_usd=spent, remaining_usd=None, exceeded=False)
    budget = Decimal(raw)
    return UsageBudget(
        monthly_usd=budget,
        spent_this_month_usd=spent,
        remaining_usd=max(budget - spent, Decimal(0)),
        exceeded=usage.over_budget(spent, budget),
    )


# =========================================================================== audit log
@dataclass(frozen=True)
class AuditFilters:
    action: str | None = None
    actor_id: uuid.UUID | None = None
    start: date | None = None
    end: date | None = None

    def as_details(self) -> dict[str, str | None]:
        return {
            "action": self.action,
            "actor_id": str(self.actor_id) if self.actor_id else None,
            "from": self.start.isoformat() if self.start else None,
            "to": self.end.isoformat() if self.end else None,
        }


def parse_audit_filters(
    *, action: str | None, actor_id: uuid.UUID | None, raw_from: str | None, raw_to: str | None
) -> AuditFilters:
    """Validate audit filters: ``action`` is a prefix of dotted lowercase names; dates are inclusive UTC
    days."""
    prefix = (action or "").strip().lower() or None
    if prefix is not None and not _ACTION_RE.fullmatch(prefix):
        raise validation_failed({"action": ["invalid_action"]})
    start = parse_date_param("from", raw_from)
    end = parse_date_param("to", raw_to)
    if start is not None and end is not None and start > end:
        raise _invalid_period("'from' must not be after 'to'", {"from": ["after_to"]})
    return AuditFilters(action=prefix, actor_id=actor_id, start=start, end=end)


def _audit_conditions(
    firm_id: uuid.UUID,
    filters: AuditFilters,
    *,
    until: datetime | None = None,
    exclude_id: uuid.UUID | None = None,
) -> list[ColumnElement[bool]]:
    conditions: list[ColumnElement[bool]] = [AuditEvent.firm_id == firm_id]
    if filters.action:
        conditions.append(AuditEvent.action.startswith(filters.action, autoescape=True))
    if filters.actor_id is not None:
        conditions.append(AuditEvent.actor_user_id == filters.actor_id)
    if filters.start is not None:
        conditions.append(AuditEvent.created_at >= _day_start(filters.start))
    if filters.end is not None:
        conditions.append(AuditEvent.created_at < _day_start(filters.end + timedelta(days=1)))
    if until is not None:
        conditions.append(AuditEvent.created_at <= until)
    if exclude_id is not None:
        conditions.append(AuditEvent.id != exclude_id)
    return conditions


def count_audit(
    db: Session, firm_id: uuid.UUID, filters: AuditFilters, *, until: datetime | None = None
) -> int:
    conditions = _audit_conditions(firm_id, filters, until=until)
    return int(db.scalar(select(func.count(AuditEvent.id)).where(*conditions)) or 0)


def list_audit(
    db: Session, firm_id: uuid.UUID, filters: AuditFilters, page: Pagination
) -> tuple[list[AuditEntry], int]:
    """A page of the firm's audit log, newest first, plus the total number of matches."""
    conditions = _audit_conditions(firm_id, filters)
    total = count_audit(db, firm_id, filters)
    rows = list(
        db.scalars(
            select(AuditEvent)
            .where(*conditions)
            .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
            .limit(page.limit)
            .offset(page.offset)
        )
    )
    actors = _users_by_id(db, firm_id, (r.actor_user_id for r in rows))
    items = [
        AuditEntry(
            id=r.id,
            created_at=r.created_at,
            action=r.action,
            actor=_user_ref(actors.get(r.actor_user_id)) if r.actor_user_id else None,
            target_type=r.target_type,
            target_id=r.target_id,
            case_id=r.case_id,
            ip=r.ip,
            details=r.details,
        )
        for r in rows
    ]
    return items, total


def record_audit_export(
    db: Session, auth: AuthContext, filters: AuditFilters, *, rows: int, request: Request | None = None
) -> uuid.UUID:
    """Audit an export (``audit.exported`` with the filters and row count). Commits; returns the event id."""
    event = audit.record(
        db,
        action="audit.exported",
        actor=auth.user,
        firm_id=auth.firm_id,
        target_type="audit_log",
        request=request,
        details={"filters": filters.as_details(), "rows": rows},
    )
    db.commit()
    return event.id


def csv_safe(value: str) -> str:
    """Neutralize spreadsheet formulas: prefix ``'`` to cells starting with ``= + - @`` TAB or CR."""
    return "'" + value if value.startswith(CSV_FORMULA_PREFIXES) else value


def _csv_cells(event: AuditEvent, actor_email: str | None) -> list[str]:
    details = (
        json.dumps(event.details, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
        if event.details
        else ""
    )
    return [
        timeutils.isoformat(event.created_at) or "",
        event.action,
        actor_email or "",
        event.target_type or "",
        event.target_id or "",
        str(event.case_id) if event.case_id else "",
        event.ip or "",
        details,
    ]


def iter_audit_csv(
    session_factory: sessionmaker[Session],
    firm_id: uuid.UUID,
    filters: AuditFilters,
    *,
    until: datetime | None = None,
    exclude_id: uuid.UUID | None = None,
    max_rows: int | None = None,
    batch_size: int | None = None,
) -> Iterator[str]:
    """Yield the CSV export (UTF-8 BOM first, CRLF rows, newest first) in batches read with keyset pagination.

    ``until`` snapshots the log at request time and ``exclude_id`` leaves out the export's own audit event.
    Each batch uses its own short-lived session, so the database is never held while the client downloads.
    """
    max_rows = EXPORT_MAX_ROWS if max_rows is None else max_rows
    batch_size = EXPORT_BATCH_SIZE if batch_size is None else batch_size
    if max_rows < 0 or batch_size < 1:
        raise ValueError("max_rows must be >= 0 and batch_size >= 1")
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")

    def drain() -> str:
        text = buffer.getvalue()
        buffer.seek(0)
        buffer.truncate(0)
        return text

    writer.writerow(CSV_COLUMNS)
    yield UTF8_BOM + drain()

    conditions = _audit_conditions(firm_id, filters, until=until, exclude_id=exclude_id)
    emails: dict[uuid.UUID, str | None] = {}
    cursor: tuple[datetime, uuid.UUID] | None = None
    emitted = 0
    while emitted < max_rows:
        limit = min(batch_size, max_rows - emitted)
        with session_factory() as db:
            set_tenant(db, firm_id)
            stmt = select(AuditEvent).where(*conditions)
            if cursor is not None:
                created, event_id = cursor
                stmt = stmt.where(
                    or_(
                        AuditEvent.created_at < created,
                        and_(AuditEvent.created_at == created, AuditEvent.id < event_id),
                    )
                )
            rows = list(
                db.scalars(stmt.order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc()).limit(limit))
            )
            missing = {r.actor_user_id for r in rows if r.actor_user_id and r.actor_user_id not in emails}
            if missing:
                found = _users_by_id(db, firm_id, missing)
                for user_id in missing:
                    user = found.get(user_id)
                    emails[user_id] = user.email if user is not None else None
        if not rows:
            break
        for event in rows:
            email = emails.get(event.actor_user_id) if event.actor_user_id else None
            writer.writerow([csv_safe(cell) for cell in _csv_cells(event, email)])
        emitted += len(rows)
        cursor = (rows[-1].created_at, rows[-1].id)
        yield drain()
        if len(rows) < limit:
            break


# =========================================================================== jobs
def list_jobs(
    db: Session, firm_id: uuid.UUID, *, status: str | None, kind: str | None, page: Pagination
) -> tuple[list[Job], int]:
    """The firm's background jobs, newest first (``jobs`` has no RLS: the firm filter is mandatory)."""
    conditions: list[ColumnElement[bool]] = [Job.firm_id == firm_id]
    if status is not None:
        conditions.append(Job.status == status)
    if kind is not None:
        if not _JOB_KIND_RE.fullmatch(kind):
            raise validation_failed({"kind": ["invalid_kind"]})
        conditions.append(Job.kind == kind)
    total = int(db.scalar(select(func.count(Job.id)).where(*conditions)) or 0)
    rows = list(
        db.scalars(
            select(Job)
            .where(*conditions)
            .order_by(Job.created_at.desc(), Job.id.desc())
            .limit(page.limit)
            .offset(page.offset)
        )
    )
    return rows, total


@dataclass(frozen=True)
class _DomainTarget:
    kinds: tuple[str, ...]
    payload_key: str
    target_type: str


_DOMAIN_TARGETS: dict[str, _DomainTarget] = {
    "document.ingest": _DomainTarget(("document.ingest",), "document_id", "document"),
    "analysis.run": _DomainTarget(("analysis.run",), "analysis_id", "analysis"),
    "draft.generate": _DomainTarget(("draft.generate", "draft.revise"), "draft_id", "draft"),
    "draft.revise": _DomainTarget(("draft.generate", "draft.revise"), "draft_id", "draft"),
}


@dataclass(frozen=True)
class _DomainReset:
    target_type: str
    target_id: uuid.UUID
    apply: Callable[[], None]


def _not_retryable(reason: str, message: str) -> AppError:
    return conflict("job_not_retryable", message, {"reason": reason})


def _payload_uuid(job: Job, key: str) -> uuid.UUID | None:
    payload = job.payload if isinstance(job.payload, dict) else {}
    raw = payload.get(key)
    if not isinstance(raw, str):
        return None
    try:
        return uuid.UUID(raw)
    except ValueError:
        return None


def _has_active_sibling(db: Session, job: Job, target: _DomainTarget, target_id: uuid.UUID) -> bool:
    """Another queued/running job already works on the same domain object."""
    conditions: list[ColumnElement[bool]] = [
        Job.firm_id == job.firm_id,
        Job.id != job.id,
        Job.status.in_(ACTIVE_JOB_STATUSES),
        Job.kind.in_(target.kinds),
    ]
    if job.case_id is not None:
        conditions.append(Job.case_id == job.case_id)
    return any(
        _payload_uuid(other, target.payload_key) == target_id
        for other in db.scalars(select(Job).where(*conditions))
    )


def _plan_domain_reset(db: Session, job: Job) -> _DomainReset | None:
    """Validate that the job's domain object can be re-processed and return how to reset its status.

    Unknown job kinds are re-queued without touching any domain row. Raises 409 ``job_not_retryable`` when the
    object is gone (``target_missing``), already completed (``already_completed``), busy with another job
    (``busy``) or when a draft request was superseded / a revision's base version is outdated (``stale``).
    """
    target = _DOMAIN_TARGETS.get(job.kind)
    if target is None:
        return None
    target_id = _payload_uuid(job, target.payload_key)
    if target_id is None:
        raise _not_retryable("target_missing", "The job does not reference a valid object")
    if _has_active_sibling(db, job, target, target_id):
        raise _not_retryable("busy", "Another job is already processing this object")

    if target.target_type == "document":
        document = db.scalar(
            select(Document).where(Document.id == target_id, Document.firm_id == job.firm_id)
        )
        if document is None:
            raise _not_retryable("target_missing", "The document no longer exists")
        if document.status == "ready":
            raise _not_retryable("already_completed", "The document has already been processed")

        def reset_document() -> None:
            document.status = "processing"
            document.error_code = None
            document.processed_at = None

        return _DomainReset("document", target_id, reset_document)

    if target.target_type == "analysis":
        run = db.scalar(
            select(AnalysisRun).where(AnalysisRun.id == target_id, AnalysisRun.firm_id == job.firm_id)
        )
        if run is None:
            raise _not_retryable("target_missing", "The analysis no longer exists")
        if run.status == "succeeded":
            raise _not_retryable("already_completed", "The analysis has already completed")

        def reset_analysis() -> None:
            run.status = "queued"
            run.error_code = None
            run.error_message = None
            run.started_at = None
            run.completed_at = None

        return _DomainReset("analysis", target_id, reset_analysis)

    draft = db.scalar(select(Draft).where(Draft.id == target_id, Draft.firm_id == job.firm_id))
    if draft is None:
        raise _not_retryable("target_missing", "The draft no longer exists")
    if job.kind == "draft.generate" and draft.current_version_no > 0:
        raise _not_retryable("already_completed", "The draft has already been generated")
    # The drafting service keeps the pending request (id, kind, base version, feedback, partial results) in
    # ``Draft.generation_progress``; a job whose request was superseded would be skipped by its handler, so
    # flipping the draft to "running" for it would leave the draft stuck.
    pending = drafting.pending_request(draft)
    payload = job.payload if isinstance(job.payload, dict) else {}
    if pending is None or pending.get("id") != payload.get("request_id"):
        raise _not_retryable("stale", "The draft request of this job has been superseded or completed")
    base = pending.get("base_version_no")
    if job.kind == "draft.revise" and (not isinstance(base, int) or base != draft.current_version_no):
        raise _not_retryable("stale", "The draft has changed since this revision was requested")

    def reset_draft() -> None:
        # ``generation_progress`` (pending request, partial results) stays untouched: the handler resumes.
        draft.generation_state = "running"
        draft.generation_error_code = None

    return _DomainReset("draft", target_id, reset_draft)


def retry_job(db: Session, auth: AuthContext, job_id: uuid.UUID, *, request: Request | None = None) -> Job:
    """Re-queue a failed job (attempts reset, due now) and put its domain object back into a pending state.

    Domain resets: document → ``processing`` (error cleared); analysis → ``queued`` (errors and timestamps
    cleared); draft → ``generation_state = running`` (error cleared; the pending request and partial results
    are kept, so generation resumes after the last finished section). Commits; audited as ``job.retried``.
    """
    job = db.scalar(select(Job).where(Job.id == job_id, Job.firm_id == auth.firm_id))
    if job is None:
        raise not_found()
    if job.status != "failed":
        raise _not_retryable("not_failed", "Only failed jobs can be retried")
    reset = _plan_domain_reset(db, job)
    previous_error = (job.last_error or "").split(":", 1)[0].strip() or None
    claimed = db.execute(
        update(Job)
        .where(Job.id == job.id, Job.firm_id == auth.firm_id, Job.status == "failed")
        .values(
            status="queued",
            attempts=0,
            run_after=utcnow(),
            locked_at=None,
            locked_by=None,
            finished_at=None,
            last_error=None,
        )
        .execution_options(synchronize_session=False)
    )
    if _rowcount(claimed) != 1:  # a concurrent retry won
        db.rollback()
        raise _not_retryable("not_failed", "Only failed jobs can be retried")
    if reset is not None:
        reset.apply()
    audit.record(
        db,
        action="job.retried",
        actor=auth.user,
        firm_id=auth.firm_id,
        target_type="job",
        target_id=job.id,
        case_id=job.case_id,
        request=request,
        details={
            "kind": job.kind,
            "previous_error_code": previous_error,
            "reset_target_type": reset.target_type if reset else None,
            "reset_target_id": str(reset.target_id) if reset else None,
        },
    )
    db.commit()
    db.refresh(job)
    return job


# =========================================================================== taxonomy
def _taxonomy_label(field: str, value: str) -> str:
    cleaned = clean_text(value)
    if not cleaned or len(cleaned) > TAXONOMY_LABEL_MAX:
        raise validation_failed({field: ["invalid_label"]})
    return cleaned


def _optional_taxonomy_label(field: str, value: str | None) -> str | None:
    """``label_hi``/``label_mr``: ``None`` or blank means no label, otherwise 1-100 characters."""
    cleaned = clean_text(value) if value is not None else ""
    if not cleaned:
        return None
    if len(cleaned) > TAXONOMY_LABEL_MAX:
        raise validation_failed({field: ["invalid_label"]})
    return cleaned


def _mirrors_label_hu(firm: Firm) -> bool:
    """Firms of non-Hungarian profiles do not maintain ``label_hu``: it mirrors ``label_en``."""
    return profile_spec(firm.legal_profile).code != "hu"


_TAXONOMY_AUDIT_FIELDS = ("label_hu", "label_en", "label_hi", "label_mr", "sort_order", "is_active")


def list_taxonomy(db: Session, firm_id: uuid.UUID, *, kind: str | None = None) -> list[TaxonomyItem]:
    """Every taxonomy item of the firm, including inactive ones."""
    return taxonomy.list_items(db, firm_id, kind=kind, include_inactive=True)


def create_taxonomy_item(
    db: Session, auth: AuthContext, body: TaxonomyCreate, *, request: Request | None = None
) -> TaxonomyItem:
    """Create a taxonomy item: key ``^[a-z0-9_]{2,40}$`` starting with a letter or digit; labels 1-100 chars.

    The key rule is checked here and again (more loosely) by :mod:`verdictum.services.taxonomy`. Hungarian
    firms need ``label_hu`` and ``label_en``; other profiles need ``label_en`` (``label_hu`` is ignored and
    mirrors it). ``label_hi`` and ``label_mr`` are optional.
    """
    if not TAXONOMY_KEY_RE.fullmatch(body.key):
        raise validation_failed({"key": ["invalid_key"]})
    if _mirrors_label_hu(auth.firm):
        label_en = _taxonomy_label("label_en", body.label_en)
        label_hu = label_en
    else:
        label_hu = _taxonomy_label("label_hu", body.label_hu or "")
        label_en = _taxonomy_label("label_en", body.label_en)
    label_hi = _optional_taxonomy_label("label_hi", body.label_hi)
    label_mr = _optional_taxonomy_label("label_mr", body.label_mr)
    item = taxonomy.create_item(
        db,
        auth.firm_id,
        kind=body.kind,
        key=body.key,
        label_hu=label_hu,
        label_en=label_en,
        label_hi=label_hi,
        label_mr=label_mr,
        sort_order=body.sort_order,
    )
    audit.record(
        db,
        action="taxonomy.created",
        actor=auth.user,
        firm_id=auth.firm_id,
        target_type="taxonomy_item",
        target_id=item.id,
        request=request,
        details={
            "kind": item.kind,
            "key": item.key,
            **({"label_hi": item.label_hi} if item.label_hi else {}),
            **({"label_mr": item.label_mr} if item.label_mr else {}),
        },
    )
    db.commit()
    return item


def update_taxonomy_item(
    db: Session,
    auth: AuthContext,
    item_id: uuid.UUID,
    body: TaxonomyUpdate,
    *,
    request: Request | None = None,
) -> TaxonomyItem:
    """Partial update of labels, order and the active flag (kind and key are immutable).

    ``label_hi``/``label_mr`` set to ``null`` or blank remove the label. In firms of non-Hungarian profiles
    ``label_hu`` is ignored. There it follows ``label_en`` for items whose ``label_hu`` already mirrors it; a
    Hungarian item kept from an earlier ``hu`` profile keeps its Hungarian label (for a switch back).
    """
    item = taxonomy.get_item(db, auth.firm_id, item_id)
    before = {name: getattr(item, name) for name in _TAXONOMY_AUDIT_FIELDS}
    label_en = _taxonomy_label("label_en", body.label_en) if body.label_en is not None else None
    if _mirrors_label_hu(auth.firm):
        label_hu = label_en if item.label_hu == item.label_en else None
    else:
        label_hu = _taxonomy_label("label_hu", body.label_hu) if body.label_hu is not None else None
    optional: dict[str, str | None] = {}
    for name in ("label_hi", "label_mr"):
        if name in body.model_fields_set:
            # "" tells the taxonomy service to remove the label
            optional[name] = _optional_taxonomy_label(name, getattr(body, name)) or ""
    taxonomy.update_item(
        db,
        auth.firm_id,
        item_id,
        label_hu=label_hu,
        label_en=label_en,
        label_hi=optional.get("label_hi"),
        label_mr=optional.get("label_mr"),
        sort_order=body.sort_order,
        is_active=body.is_active,
    )
    after = {name: getattr(item, name) for name in _TAXONOMY_AUDIT_FIELDS}
    changes = {k: {"from": before[k], "to": after[k]} for k in before if before[k] != after[k]}
    if changes:
        audit.record(
            db,
            action="taxonomy.updated",
            actor=auth.user,
            firm_id=auth.firm_id,
            target_type="taxonomy_item",
            target_id=item.id,
            request=request,
            details={"kind": item.kind, "key": item.key, "changes": changes},
        )
    db.commit()
    return item
