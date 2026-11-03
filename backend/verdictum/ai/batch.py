"""Batch drafting: draft generation through the Message Batches API at half price (follow-up FU-8).

Only draft generation uses batches, by the product owner's decision of 2026-11-03 (analysis, *Revise with AI*,
Q&A and vision OCR stay on the normal Messages API). A firm administrator switches it on
(``firms.ai_batch_drafting``, ``PATCH /api/admin/ai-settings``); it is off by default.

Facts it is built on (Anthropic, *Batch processing*,
https://platform.claude.com/docs/en/build-with-claude/batch-processing, read 2026-11-03):

* "All usage is charged at 50 percent of the standard API prices", and "The pricing discounts from prompt
  caching and Message Batches can stack" (:data:`verdictum.ai.pricing.BATCH_PRICE_FACTOR`);
* "most batches completing within 1 hour [...] Batches expire if processing does not complete within 24
  hours"; an expired, errored or canceled request is not billed;
* ``fallbacks`` (server-side refusal fallback) is not supported in a batch request;
* the feature is not eligible for zero data retention ("29-day retention");
* ``custom_id`` "Must be 1 to 64 characters and contain only alphanumeric characters, hyphens, and
  underscores".

Available on the Claude API and with the offline demo provider (a simulated batch), not on Amazon Bedrock,
whose batch inference is a different, S3-based API that Verdictum does not use. The deployment can switch it
off with ``VERDICTUM_AI_BATCH_ENABLED=false``.
"""

from __future__ import annotations

import re
import uuid
from datetime import timedelta
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from verdictum.config import Settings

UnavailableReason = Literal["bedrock", "disabled_by_deployment"]
# Why batch drafting cannot be switched on in this deployment (``None``: it can).
UNAVAILABLE_BEDROCK: UnavailableReason = "bedrock"
UNAVAILABLE_DISABLED: UnavailableReason = "disabled_by_deployment"
# A batch ends within 24 hours of its creation; a batch still unanswered this long after submission is given
# up (treated as expired) instead of being polled for ever.
BATCH_EXPIRY = timedelta(hours=24)
BATCH_GIVE_UP_AFTER = BATCH_EXPIRY + timedelta(hours=1)
_CUSTOM_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


def unavailable_reason(settings: Settings) -> UnavailableReason | None:
    """Why this deployment cannot draft in batch mode, or ``None`` when it can."""
    if settings.llm_provider == "bedrock":
        return UNAVAILABLE_BEDROCK
    if not settings.ai_batch_enabled:
        return UNAVAILABLE_DISABLED
    return None


def drafting_in_batch(settings: Settings, firm_setting: bool | None) -> bool:
    """Whether a new draft of a firm whose ``ai_batch_drafting`` is ``firm_setting`` is generated in
    batches."""
    return bool(firm_setting) and unavailable_reason(settings) is None


def custom_id(draft_id: uuid.UUID, section_index: int) -> str:
    """The ``custom_id`` of one draft section's batch request: ``draft-<draft id hex>-<section index>``."""
    value = f"draft-{draft_id.hex}-{section_index}"
    if not _CUSTOM_ID_RE.fullmatch(value):
        raise ValueError("invalid batch custom_id")
    return value


__all__ = [
    "BATCH_EXPIRY",
    "BATCH_GIVE_UP_AFTER",
    "UNAVAILABLE_BEDROCK",
    "UNAVAILABLE_DISABLED",
    "UnavailableReason",
    "custom_id",
    "drafting_in_batch",
    "unavailable_reason",
]
