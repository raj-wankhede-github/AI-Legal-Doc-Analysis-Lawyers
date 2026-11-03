"""The Claude model and effort per AI feature (``firms.ai_model_settings``,
:mod:`verdictum.ai.model_choice`), changed by firm administrators only; each feature whose stored
choice changes is audited separately as ``firm.ai_model_settings_changed``.

Batch drafting (``firms.ai_batch_drafting``, :mod:`verdictum.ai.batch`, follow-up FU-8) is set in the same
place: draft generation through the Message Batches API at half price. Only an administrator can switch it;
it can be switched on only where the deployment allows it (not on Amazon Bedrock, not with
``VERDICTUM_AI_BATCH_ENABLED=false``), and a change is audited as ``firm.ai_batch_drafting_changed``.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.requests import Request

from verdictum.ai import batch as ai_batch
from verdictum.ai import model_choice
from verdictum.api.deps import AuthContext
from verdictum.config import Settings
from verdictum.errors import conflict, not_found, validation_failed
from verdictum.models import Firm
from verdictum.schemas.admin import (
    AIChoiceOut,
    AIFeatureSettings,
    AIModelOption,
    AIModelSettings,
    AIModelSettingsUpdate,
    BatchDraftingSettings,
)
from verdictum.services import audit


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
        batch_drafting=batch_drafting_settings(firm, settings),
    )


def batch_drafting_settings(firm: Firm, settings: Settings) -> BatchDraftingSettings:
    """The firm's batch drafting setting and whether this deployment can use it."""
    reason = ai_batch.unavailable_reason(settings)
    return BatchDraftingSettings(
        enabled=bool(firm.ai_batch_drafting),
        available=reason is None,
        unavailable_reason=reason,
        poll_seconds=settings.ai_batch_poll_seconds,
        email_enabled=settings.mail_enabled,
    )


def _ai_settings_errors(body: AIModelSettingsUpdate) -> dict[str, list[str]]:
    errors: dict[str, list[str]] = {}
    for feature, choice in (body.features or {}).items():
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

    ``batch_drafting``: switches batch drafting on or off (``firm.ai_batch_drafting_changed`` with the
    previous and the new value when it changes). Switching it on where the deployment cannot use it is 409
    ``ai_batch_unavailable`` (``reason``: ``bedrock`` or ``disabled_by_deployment``), and nothing is stored;
    switching it off is always possible. New drafts use the new value; drafts already started keep theirs.
    """
    errors = _ai_settings_errors(body)
    if errors:
        raise validation_failed(errors)
    reason = ai_batch.unavailable_reason(settings)
    if body.batch_drafting is True and reason is not None:
        raise conflict(
            "ai_batch_unavailable",
            "Batch drafting is not available in this deployment",
            {"reason": reason},
        )
    firm = db.scalar(
        select(Firm)
        .where(Firm.id == auth.firm_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if firm is None:  # the firm of an authenticated user always exists
        raise not_found()
    stored: dict[str, Any] = dict(firm.ai_model_settings or {})
    for feature, choice in (body.features or {}).items():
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
    if body.batch_drafting is not None and body.batch_drafting != bool(firm.ai_batch_drafting):
        audit.record(
            db,
            action="firm.ai_batch_drafting_changed",
            actor=auth.user,
            firm_id=auth.firm_id,
            target_type="firm",
            target_id=firm.id,
            request=request,
            details={"previous": bool(firm.ai_batch_drafting), "new": body.batch_drafting},
        )
        firm.ai_batch_drafting = body.batch_drafting
    db.commit()
    return firm
