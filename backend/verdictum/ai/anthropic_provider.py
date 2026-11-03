"""Claude API / Amazon Bedrock implementation of :class:`verdictum.ai.provider.LLMProvider`.

Request shape (spec §7, verified against the installed ``anthropic`` 1.x SDK):

* ``system`` is one text block with ``cache_control: ephemeral``; the passage bundle is the first user content
  block, also cached, followed by the step instruction — so the prefix (system + bundle) is reused across the
  analysis steps and drafting sections of a case;
* Q&A (``answer_with_citations``) puts its two breakpoints (system block, last document block) on the
  lifetime ``VERDICTUM_AI_QA_CACHE_TTL``: ``"1h"`` (default) sends ``{"type": "ephemeral", "ttl": "1h"}`` on
  both, so the rule "longer TTL entries before shorter ones" holds; ``"5m"`` sends the bare
  ``{"type": "ephemeral"}`` as before. Direct analysis and drafting calls always send the bare 5-minute form
  (a batch drafting request the 1-hour one, see below). ``ttl`` needs no beta header;
* effort goes in ``output_config.effort``; no ``temperature``/``top_p``/``top_k``, no ``thinking`` (adaptive
  thinking is implicit on Claude Opus 5.5), no assistant prefill, no tools;
* structured output uses ``output_config.format`` with the JSON schema produced by the SDK's own
  :func:`anthropic.transform_schema` — exactly what ``messages.parse(output_format=Model)`` sends. We call
  ``messages.create`` and validate ourselves because ``parse()`` validates inside the SDK before returning: a
  ``max_tokens`` truncation or mid-output refusal then surfaces as a bare pydantic ``ValidationError`` with
  ``stop_reason`` and token usage lost (truncated calls would go unbilled). Here ``stop_reason`` is checked
  first, then the text is validated against the model. For India-profile firms (``legal_profile="in"``) the
  field descriptions of that schema are replaced (:func:`verdictum.ai.schemas.overrides.schema_for`); the
  Hungarian schema is sent unchanged;
* vision OCR uses the ``ocr_transcribe`` prompt for Hungarian documents (unchanged) and
  ``ocr_transcribe_generic`` for every other content language; both "blank page" answers become ``""``;
* the model is fixed per provider instance (``model``, normally the feature's model from
  :mod:`verdictum.ai.model_choice`; default ``VERDICTUM_ANTHROPIC_MODEL``); on Bedrock it gets the
  ``anthropic.`` prefix;
* ``max_tokens`` is the output cap of the feature (:func:`verdictum.ai.model_choice.max_output_tokens`; the
  caller passes it to ``generate_structured``, Q&A and vision OCR resolve their own). A request whose
  ``max_tokens`` is above :data:`NON_STREAMING_MAX_TOKENS` is streamed (``messages.stream(...)``, then
  ``get_final_message()``), on the Claude API and on Bedrock, with or without the fallback beta; the collected
  message is handled exactly like a non-streamed one (usage, stop reason, refusal, fallback attempts). A
  failure that arrives after the stream has started (an ``error`` event on the HTTP 200 response, or a dropped
  connection) is mapped like the same failure before it;
* on the Claude API with ``VERDICTUM_AI_FALLBACKS`` the request goes through ``client.beta.messages`` with
  the ``server-side-fallback-2026-07-01`` beta and ``fallbacks="default"`` (refusals are retried server-side
  on the recommended fallback model), but only for a model that has the server-side fallback
  (:func:`~verdictum.ai.model_choice.supports_server_fallback`; Claude Haiku 5.5 has none, so its requests go
  through ``client.messages`` without beta or ``fallbacks``). Not available on Bedrock;
* Message Batches (draft generation in batch mode, follow-up FU-8;
  :class:`~verdictum.ai.provider.BatchProvider`): ``submit_structured_batch`` sends the exact parameters of
  ``generate_structured`` as a batch of one request (``client.messages.batches.create``), never with
  ``fallbacks`` or the fallback beta (a batch has no server-side fallback), never streamed (whatever
  ``max_tokens``) and with both cache breakpoints on the 1-hour lifetime (:data:`BATCH_CACHE_TTL`: the
  sections of a batch draft are usually more than 5 minutes apart); ``batch_state`` reads
  ``processing_status``; ``structured_batch_result`` reads the request's line of the results and handles a
  ``succeeded`` message exactly like a direct answer (stop reason, then validation), with ``usage.batch`` set
  and the batch id as request id. Claude API only: Amazon Bedrock's batch inference is a different API.

SDK exceptions are mapped to the :class:`~verdictum.ai.provider.AIError` hierarchy; messages never contain
document text and the API key is never logged.
"""

from __future__ import annotations

import base64
import inspect
import logging
import time
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, Literal, TypeVar

import anthropic
import httpx2
from pydantic import BaseModel, ValidationError

from verdictum.ai.model_choice import EFFORT_LEVELS as _EFFORT_LEVELS
from verdictum.ai.model_choice import bedrock_model_id, max_output_tokens, supports_server_fallback
from verdictum.ai.prompts import load_prompt
from verdictum.ai.provider import (
    AIBatchCanceledError,
    AIBatchExpiredError,
    AIBatchPollError,
    AIConfigurationError,
    AIError,
    AIRefusalError,
    AIRequestError,
    AIRetryableError,
    AITruncatedError,
    BatchState,
    CacheTTL,
    CitationDocument,
    CitedAnswer,
    CitedTextBlock,
    DemoContext,
    LLMUsage,
    RawCitation,
    StructuredResult,
    UsageIteration,
)
from verdictum.ai.schemas.overrides import schema_for
from verdictum.languages import VISION_LANGUAGE_HINTS, is_content_language

if TYPE_CHECKING:
    from verdictum.config import Settings

T = TypeVar("T", bound=BaseModel)

logger = logging.getLogger("verdictum.ai.anthropic")

FALLBACK_BETA = "server-side-fallback-2026-07-01"
CLIENT_MAX_RETRIES = 3
CLIENT_TIMEOUT_SECONDS = 600.0
OCR_MAX_IMAGE_BYTES = 5 * 1024 * 1024
OCR_EMPTY_PAGE_MARKER = "[üres oldal]"
# The exact "no text on this page" answers of ocr_transcribe (Hungarian) and ocr_transcribe_generic. Both are
# accepted whichever prompt was sent; nothing else interprets the other transcription markers.
OCR_EMPTY_PAGE_MARKERS = frozenset({OCR_EMPTY_PAGE_MARKER, "[blank page]"})
MAX_TITLE_CHARS = 200
# The largest max_tokens sent without streaming. The anthropic SDK (1.15.0,
# ``_calculate_nonstreaming_timeout`` in ``_base_client.py``) refuses a non-streaming request whose expected
# time, 60 minutes * max_tokens / 128,000, is above its 10-minute default timeout, so from 21,334 tokens on
# ("Streaming is required for operations that may take longer than 10 minutes"). The SDK checks this only with
# its default timeout, and this client sets its own (CLIENT_TIMEOUT_SECONDS), so the rule is applied here: a
# longer request would run into that timeout.
NON_STREAMING_MAX_TOKENS = 21_333
EFFORT_LEVELS = frozenset(_EFFORT_LEVELS)
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_NORMAL_STOP_REASONS = frozenset({"end_turn", "stop_sequence"})
_TRUNCATION_STOP_REASONS = frozenset({"max_tokens", "model_context_window_exceeded"})
# Error types of an ``error`` event on a stream that had started (HTTP 200) that a new attempt can fix.
_RETRYABLE_STREAM_ERRORS = frozenset({"overloaded_error", "api_error", "rate_limit_error", "timeout_error"})
_EPHEMERAL: dict[str, str] = {"type": "ephemeral"}
# Prompt-cache lifetime of batch requests (FU-8). The sections of a batch draft are submitted one after the
# other, each once the previous batch has ended, so they are usually more than 5 minutes apart: with the
# 5-minute cache every section would write the cache again (1.25x input) and read nothing. Anthropic's batch
# page (read 2026-11-03): "Because batches can take longer than 5 minutes to process, consider using the
# 1-hour cache duration with prompt caching for better cache hit rates when processing batches with shared
# context." Direct analysis, drafting and revision calls keep the 5-minute cache.
BATCH_CACHE_TTL: CacheTTL = "1h"


def cache_control(ttl: CacheTTL) -> dict[str, str]:
    """A ``cache_control`` value: the bare API default for ``"5m"``, an explicit ``ttl`` for ``"1h"``."""
    if ttl == "1h":
        return {**_EPHEMERAL, "ttl": "1h"}
    return dict(_EPHEMERAL)


# --------------------------------------------------------------------------- client construction
def make_anthropic_client(settings: Settings) -> Any:
    """``anthropic.Anthropic`` for the Claude API (key from settings, else the SDK's own resolution)."""
    key = settings.anthropic_api_key.get_secret_value() if settings.anthropic_api_key is not None else None
    try:
        return anthropic.Anthropic(
            api_key=key, max_retries=CLIENT_MAX_RETRIES, timeout=CLIENT_TIMEOUT_SECONDS
        )
    except anthropic.AnthropicError as exc:
        raise AIConfigurationError(
            "Claude API client could not be configured (check ANTHROPIC_API_KEY)"
        ) from exc


def make_bedrock_client(settings: Settings) -> Any:
    """``anthropic.AnthropicBedrockMantle`` (imported lazily: AWS dependencies are optional)."""
    try:
        from anthropic import AnthropicBedrockMantle
    except ImportError as exc:  # pragma: no cover - depends on the installed SDK build
        raise AIConfigurationError("Amazon Bedrock support is not installed") from exc
    try:
        return AnthropicBedrockMantle(
            aws_region=settings.bedrock_region, max_retries=CLIENT_MAX_RETRIES, timeout=CLIENT_TIMEOUT_SECONDS
        )
    except (anthropic.AnthropicError, ImportError, ValueError) as exc:
        raise AIConfigurationError(
            "Amazon Bedrock client could not be configured (AWS region/credentials)"
        ) from exc


# --------------------------------------------------------------------------- error mapping
def _status_detail(exc: anthropic.APIStatusError) -> str:
    error_type = exc.type or "error"
    return f"HTTP {exc.status_code} {error_type}"


def map_sdk_error(exc: Exception) -> AIError:
    """Translate an SDK exception into the AI error hierarchy (most specific classes first)."""
    if isinstance(exc, AIError):
        return exc
    if isinstance(exc, anthropic.APITimeoutError):
        return AIRetryableError("Claude API request timed out")
    if isinstance(exc, anthropic.APIConnectionError):
        return AIRetryableError("Could not connect to the Claude API")
    if isinstance(exc, anthropic.RateLimitError):
        return AIRetryableError(f"Claude API rate limit reached ({_status_detail(exc)})")
    if isinstance(exc, anthropic.AuthenticationError | anthropic.PermissionDeniedError):
        return AIConfigurationError(f"Claude API rejected the credentials ({_status_detail(exc)})")
    if isinstance(exc, anthropic.NotFoundError):
        return AIConfigurationError(f"Claude API model or endpoint not found ({_status_detail(exc)})")
    if isinstance(exc, anthropic.ConflictError):
        return AIRetryableError(f"Claude API conflict ({_status_detail(exc)})")
    if isinstance(
        exc, anthropic.BadRequestError | anthropic.RequestTooLargeError | anthropic.UnprocessableEntityError
    ):
        return AIRequestError(f"Claude API rejected the request ({_status_detail(exc)})")
    if isinstance(exc, anthropic.APIStatusError):
        if exc.status_code >= 500:
            return AIRetryableError(f"Claude API unavailable ({_status_detail(exc)})")
        if exc.status_code < 300 and exc.type in _RETRYABLE_STREAM_ERRORS:
            # An ``error`` event on a stream that had already started: the status line said 200.
            return AIRetryableError(f"Claude API unavailable during the stream ({_status_detail(exc)})")
        return AIRequestError(f"Claude API request failed ({_status_detail(exc)})")
    if isinstance(exc, anthropic.APIResponseValidationError):
        return AIRequestError("Claude API returned an unexpected response")
    if isinstance(exc, anthropic.CredentialsError):
        return AIConfigurationError("AI provider credentials could not be loaded")
    if isinstance(exc, anthropic.AnthropicError):
        return AIRequestError(f"Claude API client error ({type(exc).__name__})")
    if isinstance(exc, httpx2.TransportError):
        # The SDK does not wrap network errors raised while a stream is being read.
        return AIRetryableError(f"The Claude API stream was interrupted ({type(exc).__name__})")
    return AIRequestError(f"Unexpected AI client error ({type(exc).__name__})")


# ``error.type`` of an errored batch request (``anthropic.types.shared.ErrorType``). Server-side failures are
# retried (the job submits the request again); a rejected request or a setup problem is not.
_BATCH_CONFIG_ERRORS = frozenset(
    {"authentication_error", "permission_error", "not_found_error", "billing_error"}
)


def _batch_item_error(error_type: str | None) -> AIError:
    """The AI error of a batch request whose result is ``errored`` (no message, nothing billed)."""
    detail = error_type or "error"
    if error_type == "invalid_request_error":
        return AIRequestError(f"The batch request was rejected ({detail})")
    if error_type in _BATCH_CONFIG_ERRORS:
        return AIConfigurationError(f"The batch request was refused by the Claude API ({detail})")
    return AIRetryableError(f"The batch request failed on the Claude API side ({detail})")


def _request_id_of(exc: Exception) -> str | None:
    value = getattr(exc, "request_id", None)
    return value if isinstance(value, str) else None


# --------------------------------------------------------------------------- response helpers
def _int(value: Any) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def _get(obj: Any, name: str) -> Any:
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


def _cache_split(usage: Any) -> dict[str, int | None]:
    """``usage.cache_creation`` (cache writes per lifetime) as ``LLMUsage`` fields; ``None`` when absent."""
    split = _get(usage, "cache_creation")
    if split is None:
        return {"cache_creation_5m_input_tokens": None, "cache_creation_1h_input_tokens": None}
    return {
        "cache_creation_5m_input_tokens": _int(_get(split, "ephemeral_5m_input_tokens")),
        "cache_creation_1h_input_tokens": _int(_get(split, "ephemeral_1h_input_tokens")),
    }


def _supports_kwarg(func: Callable[..., Any], name: str) -> bool:
    try:
        params = inspect.signature(func).parameters
    except (TypeError, ValueError):
        return False
    return name in params or any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())


def _text_of(content: Any) -> str:
    parts = [_get(block, "text") for block in content or [] if _get(block, "type") == "text"]
    return "".join(part for part in parts if isinstance(part, str))


def _refusal_category(response: Any) -> str | None:
    """``stop_details.category`` of a refused response (``None`` when absent: a valid, permanent value)."""
    category = _get(_get(response, "stop_details"), "category")
    return category if isinstance(category, str) else None


def _attempt_outcomes(
    iterations: list[Any], content: Any, stop_reason: str | None, refusal_category: str | None
) -> list[tuple[str | None, str | None]]:
    """``(stop_reason, refusal_category)`` of each entry of ``usage.iterations``.

    With the server-side fallback every attempt but the last declined: it is a ``message`` entry, and each
    hand-over is marked by a ``fallback`` content block whose ``trigger`` names the refusal category of the
    attempt that declined (Anthropic, *Refusals and fallback*, "What the response contains", read
    2026-11-02). The last attempt ended with the response's own stop reason. When the earlier entries and the
    ``fallback`` blocks do not pair up one to one (another feature's iterations, a changed format), their
    outcome is unknown (``(None, None)``), and pricing charges their tokens.
    """
    if not iterations:
        return []
    triggers = [_get(block, "trigger") for block in content or [] if _get(block, "type") == "fallback"]
    earlier = iterations[:-1]
    paired = len(triggers) == len(earlier) and all(_get(item, "type") == "message" for item in earlier)
    outcomes: list[tuple[str | None, str | None]] = []
    for trigger in triggers if paired else [None] * len(earlier):
        if trigger is not None and _get(trigger, "type") == "refusal":
            category = _get(trigger, "category")
            outcomes.append(("refusal", category if isinstance(category, str) else None))
        else:
            outcomes.append((None, None))
    outcomes.append((stop_reason, refusal_category))
    return outcomes


def ocr_prompt(content_language: str, language_hint: str) -> str:
    """The rendered vision OCR prompt for a page of a ``content_language`` document.

    ``hu`` (and an unknown code): ``ocr_transcribe`` with the Tesseract-style hint, exactly as before. Every
    other language: ``ocr_transcribe_generic`` (neutral markers, Devanagari rules) with the hint the pipeline
    passes, which comes from ``languages.VISION_LANGUAGE_HINTS``; an empty hint falls back to that table.
    """
    if content_language == "hu" or not is_content_language(content_language):
        return load_prompt("ocr_transcribe").render(language_hint=language_hint or "hun")
    hint = language_hint or VISION_LANGUAGE_HINTS[content_language] or "English"
    return load_prompt("ocr_transcribe_generic").render(language_hint=hint)


class AnthropicProvider:
    """Claude via the Claude API (``platform="anthropic"``) or Amazon Bedrock (``platform="bedrock"``).

    ``model`` (Claude API id) defaults to ``settings.anthropic_model``. ``client`` may be injected (tests);
    otherwise it is created from ``settings``.
    """

    def __init__(
        self,
        settings: Settings,
        *,
        platform: Literal["anthropic", "bedrock"] = "anthropic",
        client: Any | None = None,
        model: str | None = None,
    ) -> None:
        if platform not in ("anthropic", "bedrock"):
            raise AIConfigurationError(f"Unsupported platform {platform!r}")
        self.settings = settings
        self.name: str = platform
        base_model = model or settings.anthropic_model
        self.model: str = base_model if platform == "anthropic" else bedrock_model_id(base_model)
        self.fallbacks_enabled = (
            platform == "anthropic" and settings.ai_fallbacks and supports_server_fallback(base_model)
        )
        if client is None:
            client = (
                make_anthropic_client(settings) if platform == "anthropic" else make_bedrock_client(settings)
            )
        self._client = client

    # ------------------------------------------------------------------ public API
    def generate_structured(
        self,
        *,
        purpose: str,
        system: str,
        bundle: str,
        instruction: str,
        output_model: type[T],
        effort: str,
        max_tokens: int,
        demo_hint: DemoContext | None = None,
        legal_profile: str = "hu",
    ) -> StructuredResult[T]:
        params = self._structured_params(
            system=system,
            bundle=bundle,
            instruction=instruction,
            output_model=output_model,
            effort=effort,
            max_tokens=max_tokens,
            legal_profile=legal_profile,
        )
        response, usage = self._send(purpose, params)
        return self._structured_output(purpose, response, usage, output_model)

    def answer_with_citations(
        self,
        *,
        purpose: str,
        system: str,
        documents: list[CitationDocument],
        question: str,
        effort: str,
        demo_hint: DemoContext | None = None,
    ) -> CitedAnswer:
        if not question.strip():
            raise ValueError("question is empty")
        content: list[dict[str, Any]] = []
        for index, document in enumerate(documents):
            if not document.passages:
                raise ValueError(f"citation document {index} has no passages")
            blocks = []
            for passage in document.passages:
                if not passage.strip():
                    raise ValueError(f"citation document {index} contains an empty passage")
                blocks.append({"type": "text", "text": passage})
            block: dict[str, Any] = {
                "type": "document",
                "source": {"type": "content", "content": blocks},
                "citations": {"enabled": True},
            }
            title = document.title.strip()[:MAX_TITLE_CHARS]
            if title:
                block["title"] = title
            if document.context.strip():
                block["context"] = document.context
            content.append(block)
        # Both breakpoints share one lifetime, so a 1-hour entry never follows a 5-minute one.
        ttl: CacheTTL = self.settings.ai_qa_cache_ttl
        if content:
            content[-1]["cache_control"] = cache_control(ttl)
        content.append({"type": "text", "text": question})
        params: dict[str, Any] = {
            "model": self.model,
            "max_tokens": max_output_tokens(self.settings, "qa"),
            "system": self._system_blocks(system, ttl),
            "messages": [{"role": "user", "content": content}],
            "output_config": {"effort": self._effort(effort)},
        }
        response, usage = self._send(purpose, params, cache_ttl=ttl)
        self._check_stop(purpose, usage)
        blocks_out = self._cited_blocks(purpose, _get(response, "content"), documents)
        return CitedAnswer(blocks=blocks_out, usage=usage)

    def transcribe_page_image(
        self, *, png_bytes: bytes, language_hint: str, effort: str, content_language: str = "hu"
    ) -> tuple[str, LLMUsage]:
        if not png_bytes.startswith(_PNG_MAGIC):
            raise AIRequestError("Vision OCR expects a PNG image")
        if len(png_bytes) > OCR_MAX_IMAGE_BYTES:
            raise AIRequestError("Page image is too large for vision OCR")
        prompt = ocr_prompt(content_language, language_hint)
        params: dict[str, Any] = {
            "model": self.model,
            "max_tokens": max_output_tokens(self.settings, "ocr"),
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": "image/png",
                                "data": base64.standard_b64encode(png_bytes).decode("ascii"),
                            },
                        },
                        {"type": "text", "text": prompt},
                    ],
                }
            ],
            "output_config": {"effort": self._effort(effort)},
        }
        response, usage = self._send("ocr.vision", params)
        self._check_stop("ocr.vision", usage)
        text = _text_of(_get(response, "content")).strip()
        if text in OCR_EMPTY_PAGE_MARKERS:
            text = ""
        return text, usage

    # ------------------------------------------------------------------ Message Batches (FU-8)
    @property
    def batch_supported(self) -> bool:
        """Batches are a Claude API feature here; Amazon Bedrock's batch inference is not used."""
        return self.name == "anthropic"

    def _batches(self) -> Any:
        if not self.batch_supported:
            raise AIConfigurationError("The Message Batches API is not available on Amazon Bedrock")
        return self._client.messages.batches

    def submit_structured_batch(
        self,
        *,
        custom_id: str,
        purpose: str,
        system: str,
        bundle: str,
        instruction: str,
        output_model: type[BaseModel],
        effort: str,
        max_tokens: int,
        demo_hint: DemoContext | None = None,
        legal_profile: str = "hu",
    ) -> str:
        batches = self._batches()
        params = self._structured_params(
            system=system,
            bundle=bundle,
            instruction=instruction,
            output_model=output_model,
            effort=effort,
            max_tokens=max_tokens,
            legal_profile=legal_profile,
            cache_ttl=BATCH_CACHE_TTL,
        )
        try:
            batch = batches.create(requests=[{"custom_id": custom_id, "params": params}])
        except (anthropic.AnthropicError, httpx2.TransportError) as exc:
            error = map_sdk_error(exc)
            logger.warning(
                "ai.batch.submit_failed",
                extra={
                    "purpose": purpose,
                    "provider": self.name,
                    "model": self.model,
                    "error_code": error.code,
                    "error_class": type(exc).__name__,
                    "request_id": _request_id_of(exc),
                },
            )
            raise error from exc
        batch_id = _get(batch, "id")
        if not isinstance(batch_id, str) or not batch_id:
            raise AIRequestError("The Claude API returned a batch without an id")
        logger.info(
            "ai.batch.submitted",
            extra={
                "purpose": purpose,
                "provider": self.name,
                "model": self.model,
                "batch_id": batch_id,
                "custom_id": custom_id,
                "max_tokens": max_tokens,
            },
        )
        return batch_id

    def batch_state(self, batch_id: str) -> BatchState:
        batches = self._batches()
        try:
            batch = batches.retrieve(batch_id)
        except anthropic.NotFoundError as exc:
            raise AIBatchExpiredError("The batch no longer exists") from exc
        except (anthropic.AnthropicError, httpx2.TransportError) as exc:
            raise self._poll_error("ai.batch.check_failed", batch_id, exc) from exc
        return "ended" if _get(batch, "processing_status") == "ended" else "in_progress"

    def structured_batch_result(
        self,
        *,
        batch_id: str,
        custom_id: str,
        purpose: str,
        output_model: type[T],
        legal_profile: str = "hu",
    ) -> StructuredResult[T]:
        batches = self._batches()
        try:
            entry = next(
                (item for item in batches.results(batch_id) if _get(item, "custom_id") == custom_id), None
            )
        except anthropic.NotFoundError as exc:
            raise AIBatchExpiredError("The batch or its results no longer exist") from exc
        except (anthropic.AnthropicError, httpx2.TransportError) as exc:
            raise self._poll_error("ai.batch.results_failed", batch_id, exc) from exc
        if entry is None:
            raise AIRequestError("The batch has no result for this request")
        result = _get(entry, "result")
        kind = _get(result, "type")
        if kind == "succeeded":
            message = _get(result, "message")
            usage = self._usage(message, 0, BATCH_CACHE_TTL, request_id=batch_id)
            usage.batch = True
            logger.info(
                "ai.batch.result",
                extra={
                    "purpose": purpose,
                    "provider": self.name,
                    "model": usage.model,
                    "batch_id": batch_id,
                    "stop_reason": usage.stop_reason,
                    "refusal_category": usage.refusal_category,
                    "input_tokens": usage.input_tokens,
                    "output_tokens": usage.output_tokens,
                    "cache_creation_input_tokens": usage.cache_creation_input_tokens,
                    "cache_read_input_tokens": usage.cache_read_input_tokens,
                },
            )
            return self._structured_output(purpose, message, usage, output_model, batch=True)
        logger.warning(
            "ai.batch.request_not_run",
            extra={"purpose": purpose, "provider": self.name, "batch_id": batch_id, "result": kind},
        )
        if kind == "expired":
            raise AIBatchExpiredError("The batch request expired before the model ran it (24 hours)")
        if kind == "canceled":
            raise AIBatchCanceledError("The batch request was canceled before the model ran it")
        if kind == "errored":
            error_type = _get(_get(_get(result, "error"), "error"), "type")
            raise _batch_item_error(error_type if isinstance(error_type, str) else None)
        raise AIRequestError("The batch returned an unknown result type")

    def cancel_batch(self, batch_id: str) -> None:
        batches = self._batches()
        try:
            batches.cancel(batch_id)
        except anthropic.NotFoundError:
            return  # gone already
        except (anthropic.AnthropicError, httpx2.TransportError) as exc:
            raise self._poll_error("ai.batch.cancel_failed", batch_id, exc) from exc
        logger.info("ai.batch.canceled", extra={"provider": self.name, "batch_id": batch_id})

    def _poll_error(self, event: str, batch_id: str, exc: Exception) -> AIBatchPollError:
        mapped = map_sdk_error(exc)
        logger.warning(
            event,
            extra={
                "provider": self.name,
                "batch_id": batch_id,
                "error_code": mapped.code,
                "error_class": type(exc).__name__,
                "request_id": _request_id_of(exc),
            },
        )
        return AIBatchPollError(f"The Claude batch API could not be reached ({mapped.code})")

    # ------------------------------------------------------------------ internals
    def _structured_params(
        self,
        *,
        system: str,
        bundle: str,
        instruction: str,
        output_model: type[BaseModel],
        effort: str,
        max_tokens: int,
        legal_profile: str,
        cache_ttl: CacheTTL = "5m",
    ) -> dict[str, Any]:
        """The Messages API parameters of a structured call (direct: the 5-minute cache; one request of a
        batch: :data:`BATCH_CACHE_TTL` on both breakpoints)."""
        content: list[dict[str, Any]] = []
        if bundle.strip():
            content.append({"type": "text", "text": bundle, "cache_control": cache_control(cache_ttl)})
        if instruction.strip():
            content.append({"type": "text", "text": instruction})
        if not content:
            raise ValueError("bundle and instruction are both empty")
        schema = schema_for(output_model, legal_profile)
        return {
            "model": self.model,
            "max_tokens": max_tokens,
            "system": self._system_blocks(system, cache_ttl),
            "messages": [{"role": "user", "content": content}],
            "output_config": {
                "effort": self._effort(effort),
                "format": {"type": "json_schema", "schema": schema},
            },
        }

    def _structured_output(
        self, purpose: str, response: Any, usage: LLMUsage, output_model: type[T], *, batch: bool = False
    ) -> StructuredResult[T]:
        """Stop reason first, then the text validated against ``output_model``."""
        self._check_stop(purpose, usage, batch=batch)
        text = _text_of(_get(response, "content"))
        try:
            output = output_model.model_validate_json(text)
        except ValidationError:
            logger.warning(
                "ai.output.invalid",
                extra={"purpose": purpose, "schema": output_model.__name__, "request_id": usage.request_id},
            )
            raise AIRequestError(
                f"The AI response did not match the expected {output_model.__name__} format", usage=usage
            ) from None
        return StructuredResult(output=output, usage=usage)

    @staticmethod
    def _system_blocks(system: str, ttl: CacheTTL = "5m") -> list[dict[str, Any]]:
        if not system.strip():
            raise ValueError("system prompt is empty")
        return [{"type": "text", "text": system, "cache_control": cache_control(ttl)}]

    @staticmethod
    def _effort(effort: str) -> str:
        if effort not in EFFORT_LEVELS:
            raise ValueError(f"invalid effort {effort!r}")
        return effort

    def _request(self, params: dict[str, Any], *, streamed: bool) -> tuple[Any, str | None]:
        """Send ``params`` (through the fallback beta when it is on); the message and its request id.

        ``streamed``: ``messages.stream(...)`` and the message the SDK collected from the stream
        (``get_final_message``), whose request id is on the stream rather than on the message.
        """
        messages = self._client.beta.messages if self.fallbacks_enabled else self._client.messages
        send: Callable[..., Any] = messages.stream if streamed else messages.create
        extra: dict[str, Any] = {}
        if self.fallbacks_enabled:
            if _supports_kwarg(send, "fallbacks"):
                extra = {"betas": [FALLBACK_BETA], "fallbacks": "default"}
            else:
                extra = {"betas": [FALLBACK_BETA], "extra_body": {"fallbacks": "default"}}
        if not streamed:
            response = send(**params, **extra)
            return response, getattr(response, "_request_id", None)
        with send(**params, **extra) as stream:
            response = stream.get_final_message()
            request_id = getattr(stream, "request_id", None)
        return response, request_id

    def _send(
        self, purpose: str, params: dict[str, Any], *, cache_ttl: CacheTTL = "5m"
    ) -> tuple[Any, LLMUsage]:
        started = time.perf_counter()
        streamed = int(params["max_tokens"]) > NON_STREAMING_MAX_TOKENS
        try:
            response, request_id = self._request(params, streamed=streamed)
        except (anthropic.AnthropicError, httpx2.TransportError) as exc:
            latency_ms = int((time.perf_counter() - started) * 1000)
            error = map_sdk_error(exc)
            logger.warning(
                "ai.request.failed",
                extra={
                    "purpose": purpose,
                    "provider": self.name,
                    "model": self.model,
                    "streamed": streamed,
                    "error_code": error.code,
                    "error_class": type(exc).__name__,
                    "request_id": _request_id_of(exc),
                    "latency_ms": latency_ms,
                },
            )
            raise error from exc
        latency_ms = int((time.perf_counter() - started) * 1000)
        usage = self._usage(response, latency_ms, cache_ttl, request_id=request_id)
        logger.info(
            "ai.request.completed",
            extra={
                "purpose": purpose,
                "provider": self.name,
                "model": usage.model,
                "request_id": usage.request_id,
                "streamed": streamed,
                "max_tokens": params["max_tokens"],
                "stop_reason": usage.stop_reason,
                "refusal_category": usage.refusal_category,
                "latency_ms": usage.latency_ms,
                "input_tokens": usage.input_tokens,
                "output_tokens": usage.output_tokens,
                "cache_creation_input_tokens": usage.cache_creation_input_tokens,
                "cache_creation_1h_input_tokens": usage.cache_creation_1h_input_tokens,
                "cache_read_input_tokens": usage.cache_read_input_tokens,
                "cache_ttl": usage.cache_ttl,
                "iterations": len(usage.iterations),
            },
        )
        return response, usage

    def _usage(
        self,
        response: Any,
        latency_ms: int,
        cache_ttl: CacheTTL = "5m",
        *,
        request_id: str | None = None,
    ) -> LLMUsage:
        raw = _get(response, "usage")
        served_model = _get(response, "model")
        model = served_model if isinstance(served_model, str) and served_model else self.model
        if request_id is None:
            request_id = getattr(response, "_request_id", None)
        raw_stop = _get(response, "stop_reason")
        stop_reason = raw_stop if isinstance(raw_stop, str) else None
        refusal_category = _refusal_category(response) if stop_reason == "refusal" else None
        raw_iterations = list(_get(raw, "iterations") or [])
        outcomes = _attempt_outcomes(raw_iterations, _get(response, "content"), stop_reason, refusal_category)
        iterations: list[UsageIteration] = []
        for item, (item_stop, item_category) in zip(raw_iterations, outcomes, strict=True):
            item_model = _get(item, "model")
            item_split = _cache_split(item)
            iterations.append(
                UsageIteration(
                    model=item_model if isinstance(item_model, str) and item_model else self.model,
                    input_tokens=_int(_get(item, "input_tokens")),
                    output_tokens=_int(_get(item, "output_tokens")),
                    cache_creation_input_tokens=_int(_get(item, "cache_creation_input_tokens")),
                    cache_read_input_tokens=_int(_get(item, "cache_read_input_tokens")),
                    cache_creation_5m_input_tokens=item_split["cache_creation_5m_input_tokens"],
                    cache_creation_1h_input_tokens=item_split["cache_creation_1h_input_tokens"],
                    stop_reason=item_stop,
                    refusal_category=item_category,
                )
            )
        split = _cache_split(raw)
        if iterations:
            totals = (
                sum(i.input_tokens for i in iterations),
                sum(i.output_tokens for i in iterations),
                sum(i.cache_creation_input_tokens for i in iterations),
                sum(i.cache_read_input_tokens for i in iterations),
            )
            if all(i.cache_creation_1h_input_tokens is not None for i in iterations):
                split = {
                    "cache_creation_5m_input_tokens": sum(
                        i.cache_creation_5m_input_tokens or 0 for i in iterations
                    ),
                    "cache_creation_1h_input_tokens": sum(
                        i.cache_creation_1h_input_tokens or 0 for i in iterations
                    ),
                }
        else:
            totals = (
                _int(_get(raw, "input_tokens")),
                _int(_get(raw, "output_tokens")),
                _int(_get(raw, "cache_creation_input_tokens")),
                _int(_get(raw, "cache_read_input_tokens")),
            )
        return LLMUsage(
            provider=self.name,
            model=model,
            input_tokens=totals[0],
            output_tokens=totals[1],
            cache_creation_input_tokens=totals[2],
            cache_read_input_tokens=totals[3],
            latency_ms=latency_ms,
            request_id=request_id if isinstance(request_id, str) else None,
            stop_reason=stop_reason,
            iterations=iterations,
            cache_creation_5m_input_tokens=split["cache_creation_5m_input_tokens"],
            cache_creation_1h_input_tokens=split["cache_creation_1h_input_tokens"],
            cache_ttl=cache_ttl,
            refusal_category=refusal_category,
        )

    def _check_stop(self, purpose: str, usage: LLMUsage, *, batch: bool = False) -> None:
        """Raise for refusals/truncation BEFORE any content is read. ``batch``: a batch result, whose refusal
        was not retried on a fallback model (batches have no server-side fallback)."""
        stop_reason = usage.stop_reason
        if stop_reason == "refusal":
            category = usage.refusal_category
            logger.warning(
                "ai.request.refused",
                extra={
                    "purpose": purpose,
                    "category": category,
                    "request_id": usage.request_id,
                    "batch": batch,
                },
            )
            note = "; a batch request has no server-side fallback" if batch else ""
            raise AIRefusalError(
                f"The AI model declined the request (category: {category or 'unspecified'}){note}",
                category=category,
                usage=usage,
            )
        if stop_reason in _TRUNCATION_STOP_REASONS:
            raise AITruncatedError(
                "The AI response was cut off before it was complete (output token limit reached)", usage=usage
            )
        if stop_reason is not None and stop_reason not in _NORMAL_STOP_REASONS:
            raise AIRequestError(f"Unexpected AI stop reason {stop_reason!r}", usage=usage)

    @staticmethod
    def _cited_blocks(purpose: str, content: Any, documents: list[CitationDocument]) -> list[CitedTextBlock]:
        blocks: list[CitedTextBlock] = []
        dropped = 0
        for block in content or []:
            if _get(block, "type") != "text":
                continue
            text = _get(block, "text")
            if not isinstance(text, str):
                continue
            citations: list[RawCitation] = []
            for citation in _get(block, "citations") or []:
                if _get(citation, "type") != "content_block_location":
                    dropped += 1
                    continue
                doc_index = _get(citation, "document_index")
                start = _get(citation, "start_block_index")
                end = _get(citation, "end_block_index")
                cited_text = _get(citation, "cited_text")
                valid = (
                    isinstance(doc_index, int)
                    and isinstance(start, int)
                    and isinstance(end, int)
                    and 0 <= doc_index < len(documents)
                    and 0 <= start < end <= len(documents[doc_index].passages)
                )
                if not valid:
                    dropped += 1
                    continue
                citations.append(
                    RawCitation(
                        document_index=doc_index,
                        start_block_index=start,
                        end_block_index=end,
                        cited_text=cited_text if isinstance(cited_text, str) else "",
                    )
                )
            blocks.append(CitedTextBlock(text=text, citations=citations))
        if dropped:
            logger.warning("ai.citations.dropped", extra={"purpose": purpose, "count": dropped})
        return blocks
