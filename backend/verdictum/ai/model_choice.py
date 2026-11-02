"""The Claude model and effort of each AI feature: the firm's override, else the deployment default.

Features (:data:`AI_FEATURES`): ``analysis`` (the guided analysis steps), ``draft`` (draft generation),
``revise`` (*Revise with AI*), ``qa`` (questions with cited answers) and ``ocr`` (vision OCR of low-confidence
scanned pages).

* **Deployment default** (:func:`deployment_default`): the model from ``VERDICTUM_AI_MODEL_<FEATURE>``, else
  ``VERDICTUM_ANTHROPIC_MODEL``; the effort from ``VERDICTUM_AI_EFFORT_<FEATURE>``. It is the same for every
  firm of the deployment and is not limited to :data:`FIRM_MODELS`.
* **Firm override** (``firms.ai_model_settings``, set by a firm administrator through
  ``PATCH /api/admin/ai-settings``): per feature either nothing or ``{"model", "effort"}``, where the model
  is one of :data:`FIRM_MODELS` and the effort one that model accepts (:data:`MODEL_EFFORTS`). A stored entry
  that no longer passes that check (an allow-list shrank) is ignored: the feature runs on the deployment
  default.

:func:`resolve` is the one place that decides; every AI call site (analysis, Q&A, draft generation, revision,
vision OCR) resolves once per job or request and keeps that model and effort for all of its calls. A draft
generation or revision job also stores its choice (:func:`as_record`) and takes it up again on an automatic
retry (:func:`pinned`), so all sections of one draft come from one model.

Two limits per call are decided here as well, from the deployment only (a firm cannot change them):

* :func:`max_output_tokens`: the ``max_tokens`` of a call of the feature,
  ``VERDICTUM_AI_MAX_OUTPUT_TOKENS_<FEATURE>`` or, when that is empty, ``VERDICTUM_AI_MAX_OUTPUT_TOKENS``
  (follow-up FU-4). Analysis defaults to 32,000 (its facts and issues steps can need more than 16,000 output
  tokens on a large case); the other features use the global 16,000. Above
  :data:`verdictum.ai.anthropic_provider.NON_STREAMING_MAX_TOKENS` the provider streams the request.
* :func:`context_token_budget`: the estimated tokens of case passages per call,
  ``VERDICTUM_AI_CONTEXT_TOKEN_BUDGET``, but at most :data:`HAIKU_CONTEXT_TOKEN_BUDGET` (80,000) on Claude
  Haiku 5.5, whose prompts above 100,000 tokens cost five times as much (follow-up FU-5).

Sources, read 2026-10-28: https://platform.claude.com/docs/en/build-with-claude/effort (Claude Opus 5.5,
Sonnet 5.5 and Haiku 5.5 each accept ``low``, ``medium``, ``high``, ``xhigh`` and ``max``) and
https://platform.claude.com/docs/en/build-with-claude/refusals-and-fallback (server-side fallback is a beta
of the Claude API; "Claude Haiku 5.5 has neither server-side fallback nor fallback credit": with
``fallbacks: "default"`` its refusal stays a refusal, so the provider does not send the parameter for it).
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal, TypeGuard, get_args

from verdictum.ai.pricing import normalize_model_id
from verdictum.config import Effort

if TYPE_CHECKING:
    from verdictum.config import Settings

logger = logging.getLogger("verdictum.ai.model_choice")

AIFeature = Literal["analysis", "draft", "revise", "qa", "ocr"]
AI_FEATURES: tuple[AIFeature, ...] = get_args(AIFeature)
EFFORT_LEVELS: tuple[str, ...] = get_args(Effort)

# The models a firm administrator may choose, cheapest last. Each accepts every effort level (effort doc).
FIRM_MODELS: tuple[str, ...] = ("claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5")
MODEL_EFFORTS: dict[str, tuple[str, ...]] = {model: EFFORT_LEVELS for model in FIRM_MODELS}
# Models with the server-side refusal fallback on the Claude API (refusals-and-fallback doc). Claude Haiku 5.5
# is deliberately absent; other models have no safety-classifier refusals to fall back from.
SERVER_FALLBACK_MODELS: frozenset[str] = frozenset(
    {"claude-fable-5-1", "claude-fable-5", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5"}
)
BEDROCK_MODEL_PREFIX = "anthropic."
# Passage budget of a call on Claude Haiku 5.5 (estimated tokens): with the system prompt, the instructions
# and earlier results it keeps a prompt below the 100,000 tokens above which every price of the call is five
# times higher (pricing.HAIKU_5_5_LONG_PROMPT_THRESHOLD). The estimate (``ai.context.estimate_tokens``) counts
# more tokens than the model's tokenizer does, which adds headroom.
HAIKU_CONTEXT_TOKEN_BUDGET = 80_000
_SMALL_BUDGET_MODELS: frozenset[str] = frozenset({"claude-haiku-5-5"})

# Error codes of an invalid override (422 ``validation_error``, per field).
UNKNOWN_FEATURE = "unknown_feature"
UNKNOWN_MODEL = "unknown_model"
UNSUPPORTED_EFFORT = "unsupported_effort"

_SETTING_NAMES: dict[AIFeature, tuple[str, str]] = {
    feature: (f"ai_model_{feature}", f"ai_effort_{feature}") for feature in AI_FEATURES
}
_MAX_OUTPUT_SETTING: dict[AIFeature, str] = {
    feature: f"ai_max_output_tokens_{feature}" for feature in AI_FEATURES
}


@dataclass(frozen=True)
class AIChoice:
    """The model id (Claude API form, without the Bedrock prefix) and effort one AI feature runs with."""

    model: str
    effort: str


def is_feature(value: object) -> TypeGuard[AIFeature]:
    return isinstance(value, str) and value in AI_FEATURES


def supports_server_fallback(model: str) -> bool:
    """Whether the Claude API offers the server-side refusal fallback for ``model`` (not Claude Haiku 5.5)."""
    return model.removeprefix(BEDROCK_MODEL_PREFIX) in SERVER_FALLBACK_MODELS


def bedrock_model_id(model: str) -> str:
    """The Amazon Bedrock id of a Claude API model id (``anthropic.`` prefix, as for the deployment model)."""
    return model if model.startswith(BEDROCK_MODEL_PREFIX) else f"{BEDROCK_MODEL_PREFIX}{model}"


def choice_errors(model: object, effort: object) -> dict[str, list[str]]:
    """Field errors of a requested override (``{}`` when it is allowed): ``model`` and/or ``effort``."""
    errors: dict[str, list[str]] = {}
    if not isinstance(model, str) or model not in MODEL_EFFORTS:
        errors["model"] = [UNKNOWN_MODEL]
        if not isinstance(effort, str) or effort not in EFFORT_LEVELS:
            errors["effort"] = [UNSUPPORTED_EFFORT]
    elif not isinstance(effort, str) or effort not in MODEL_EFFORTS[model]:
        errors["effort"] = [UNSUPPORTED_EFFORT]
    return errors


def deployment_default(settings: Settings, feature: AIFeature) -> AIChoice:
    """The model and effort ``feature`` runs with when the firm has no override."""
    model_field, effort_field = _SETTING_NAMES[feature]
    model: str | None = getattr(settings, model_field)
    effort: str = getattr(settings, effort_field)
    return AIChoice(model=model or settings.anthropic_model, effort=effort)


def firm_override(stored: Mapping[str, Any] | None, feature: AIFeature) -> AIChoice | None:
    """The firm's override of ``feature`` from ``firms.ai_model_settings``; ``None`` when unset or invalid."""
    if not isinstance(stored, Mapping):
        return None
    entry = stored.get(feature)
    if entry is None:
        return None
    model = entry.get("model") if isinstance(entry, Mapping) else None
    effort = entry.get("effort") if isinstance(entry, Mapping) else None
    if not isinstance(model, str) or not isinstance(effort, str) or choice_errors(model, effort):
        logger.warning("ai.model_choice.ignored", extra={"feature": feature})
        return None
    return AIChoice(model=model, effort=effort)


def resolve(settings: Settings, stored: Mapping[str, Any] | None, feature: AIFeature) -> AIChoice:
    """The model and effort of ``feature`` for a firm whose ``ai_model_settings`` are ``stored``."""
    return firm_override(stored, feature) or deployment_default(settings, feature)


def max_output_tokens(settings: Settings, feature: AIFeature) -> int:
    """``max_tokens`` of every call of ``feature``: ``VERDICTUM_AI_MAX_OUTPUT_TOKENS_<FEATURE>``, else the
    global ``VERDICTUM_AI_MAX_OUTPUT_TOKENS``. Thinking tokens count towards it."""
    value: int | None = getattr(settings, _MAX_OUTPUT_SETTING[feature])
    return value if value is not None else settings.ai_max_output_tokens


def context_token_budget(settings: Settings, model: str) -> int:
    """Estimated tokens of case passages per call on ``model`` (the feature's effective model).

    ``VERDICTUM_AI_CONTEXT_TOKEN_BUDGET`` for every model, except Claude Haiku 5.5 (also a dated snapshot or
    the Bedrock id): at most :data:`HAIKU_CONTEXT_TOKEN_BUDGET`, so its calls stay on the lower price tier.
    """
    budget = settings.ai_context_token_budget
    base = normalize_model_id(model)  # without platform prefix and version suffix
    if any(base == small or base.startswith(f"{small}-") for small in _SMALL_BUDGET_MODELS):
        return min(budget, HAIKU_CONTEXT_TOKEN_BUDGET)
    return budget


def as_record(choice: AIChoice) -> dict[str, str]:
    """``choice`` as the JSON a job stores to keep it across its retries (see :func:`pinned`)."""
    return {"model": choice.model, "effort": choice.effort}


def pinned(settings: Settings, record: object, feature: AIFeature) -> AIChoice | None:
    """The choice a job stored when it started (:func:`as_record`), if the job may still run with it.

    Allowed are a firm model with an effort it accepts, and the deployment default model of ``feature`` with
    any effort level. Anything else (missing, malformed, or a model no longer allowed) is ``None``, and the
    caller resolves the choice anew.
    """
    if not isinstance(record, Mapping):
        return None
    model, effort = record.get("model"), record.get("effort")
    if not isinstance(model, str) or not isinstance(effort, str):
        return None
    if not choice_errors(model, effort):
        return AIChoice(model=model, effort=effort)
    if model == deployment_default(settings, feature).model and effort in EFFORT_LEVELS:
        return AIChoice(model=model, effort=effort)
    return None
