"""Firm settings, the legal profile switch and installing the profile's missing defaults.

A switch is non-destructive: it installs the new profile's missing taxonomy and starter templates,
moves a default language the new profile does not allow to the profile default, and for a profile
whose new firms have vision OCR off (``in``) switches the firm's vision fallback off unless the same
request sets it. A switch never turns vision on (``firm.legal_profile_changed``).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.requests import Request

from verdictum.api.deps import AuthContext
from verdictum.errors import not_found, validation_failed
from verdictum.languages import ProfileSpec, profile_spec
from verdictum.models import Firm
from verdictum.schemas.admin import FirmSettings, FirmSettingsUpdate
from verdictum.services import audit, legal_profiles
from verdictum.services.legal_profiles import InstalledDefaults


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
    installed = legal_profiles.install_profile_defaults(db, auth.firm, actor=auth.user, request=request)
    db.commit()
    return installed
