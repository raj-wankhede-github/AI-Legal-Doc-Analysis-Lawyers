"""Provider-neutral contracts of the AI layer (spec §8).

Everything above this module (analysis, Q&A, drafting, OCR services) talks to an :class:`LLMProvider` and
handles the :class:`AIError` hierarchy — never the Anthropic SDK directly. :func:`get_provider` returns the
configured implementation:

* ``demo``      — :class:`verdictum.ai.demo.DemoProvider`: offline, deterministic (development, tests, demos);
* ``anthropic`` — :class:`verdictum.ai.anthropic_provider.AnthropicProvider` on the Claude API;
* ``bedrock``   — the same class on Amazon Bedrock (``AnthropicBedrockMantle``).

Error codes are API surface (stored on analysis runs / jobs and translated by the frontend):

=======================  =======================  =========================================================
class                    ``code``                 meaning
=======================  =======================  =========================================================
AIError                  ``ai_error``             base class
AIRetryableError         ``ai_unavailable``       rate limit, overload, 5xx, timeout, connection — retried
AIRefusalError           ``ai_refused``           the model declined (``stop_reason == "refusal"``)
AITruncatedError         ``ai_output_truncated``  ``max_tokens`` / context window reached before completion
AIConfigurationError     ``ai_misconfigured``     bad API key, missing permission, unknown model, AWS creds
AIRequestError           ``ai_request_failed``    invalid request / unusable output (not retried)
AIBatchExpiredError      ``ai_batch_expired``     batch request expired (24 h) or batch gone — retried
AIBatchPollError         ``ai_unavailable``       the batch could not be checked; it stays pending
AIBatchCanceledError     ``ai_batch_canceled``    batch request canceled outside Verdictum (not retried)
=======================  =======================  =========================================================

Every error carries ``usage`` when the provider answered (so failed calls are still costed) and messages
never contain document text.

Message Batches (follow-up FU-8, draft generation only): a provider that can submit one structured request
as a batch and collect its result later implements :class:`BatchProvider` (:func:`batch_provider` tells).
The Claude API and the demo provider do; Amazon Bedrock does not (its batch inference is a different,
S3-based API). A batch result is handled like the answer of :meth:`LLMProvider.generate_structured` (same
stop-reason checks and validation); its usage has ``batch=True``, which :func:`verdictum.ai.pricing.cost`
prices at half.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, ClassVar, Literal, Protocol, TypeVar, runtime_checkable

from pydantic import BaseModel

if TYPE_CHECKING:
    from verdictum.config import Settings

T = TypeVar("T", bound=BaseModel)

# Prompt-cache lifetime of a request's ``cache_control`` breakpoints ("5m" is the API default).
CacheTTL = Literal["5m", "1h"]


# --------------------------------------------------------------------------- usage
@dataclass(frozen=True)
class UsageIteration:
    """Token usage of one sampling attempt (server-side refusal fallback can run several models per call).

    ``stop_reason`` and ``refusal_category`` say how the attempt ended, as far as the response tells: an
    attempt that declined and was followed by a fallback attempt has ``"refusal"`` and the
    ``trigger.category`` of its ``fallback`` content block; the last attempt has the response's own
    ``stop_reason`` (and ``stop_details.category`` for a refusal). ``None`` means not known; such an attempt
    is priced at its tokens.
    """

    model: str
    input_tokens: int
    output_tokens: int
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0
    cache_creation_5m_input_tokens: int | None = None
    cache_creation_1h_input_tokens: int | None = None
    stop_reason: str | None = None
    refusal_category: str | None = None


@dataclass
class LLMUsage:
    """Token usage and metadata of one provider call.

    Token counts follow the Claude API semantics: ``input_tokens`` excludes cached tokens, which are reported
    in ``cache_creation_input_tokens`` (written to the cache) and ``cache_read_input_tokens`` (read from it).
    When the call ran several attempts (refusal fallback) the counts are the totals over all attempts and
    ``iterations`` holds the per-attempt breakdown that :func:`verdictum.ai.pricing.cost` prices per model.

    ``cache_creation_input_tokens`` counts cache writes of both lifetimes. The API splits them in
    ``usage.cache_creation`` (``ephemeral_5m_input_tokens`` / ``ephemeral_1h_input_tokens``), carried here as
    ``cache_creation_5m_input_tokens`` / ``cache_creation_1h_input_tokens`` (``None`` when the response had no
    split). ``cache_ttl`` is the lifetime the request asked for (``"5m"`` or ``"1h"``); pricing falls back to
    it for writes the split does not cover.

    ``refusal_category`` is ``stop_details.category`` when ``stop_reason`` is ``"refusal"`` (``None``
    otherwise, and for a refusal without a category). :func:`verdictum.ai.pricing.cost` charges a refusal that
    came before any output only when its category is one Anthropic bills
    (:data:`verdictum.ai.pricing.BILLED_REFUSAL_CATEGORIES`).

    ``batch`` is true for a request answered through the Message Batches API (half price).
    """

    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    cache_creation_input_tokens: int
    cache_read_input_tokens: int
    latency_ms: int
    request_id: str | None
    stop_reason: str | None
    iterations: list[UsageIteration] = field(default_factory=list)
    cache_creation_5m_input_tokens: int | None = None
    cache_creation_1h_input_tokens: int | None = None
    cache_ttl: CacheTTL = "5m"
    refusal_category: str | None = None
    # The call ran through the Message Batches API: every token is priced at half (verdictum.ai.pricing).
    batch: bool = False

    @classmethod
    def empty(
        cls, provider: str, model: str, *, latency_ms: int = 0, stop_reason: str | None = None
    ) -> LLMUsage:
        """A usage record with zero tokens (demo provider, or a call that never reached the model)."""
        return cls(
            provider=provider,
            model=model,
            input_tokens=0,
            output_tokens=0,
            cache_creation_input_tokens=0,
            cache_read_input_tokens=0,
            latency_ms=latency_ms,
            request_id=None,
            stop_reason=stop_reason,
        )

    @property
    def total_input_tokens(self) -> int:
        """All prompt tokens (uncached + cache writes + cache reads)."""
        return self.input_tokens + self.cache_creation_input_tokens + self.cache_read_input_tokens


@dataclass
class StructuredResult[OutputT: BaseModel]:
    """A schema-validated model output plus the usage of the call that produced it."""

    output: OutputT
    usage: LLMUsage


# --------------------------------------------------------------------------- citations (Q&A)
@dataclass(frozen=True)
class RawCitation:
    """A ``content_block_location`` citation as returned by the Claude API.

    ``document_index`` is 0-based over the :class:`CitationDocument` list of the request;
    ``start_block_index`` (inclusive) / ``end_block_index`` (exclusive) are 0-based over that document's
    ``passages``. Providers only return citations whose indexes lie inside the request.
    """

    document_index: int
    start_block_index: int
    end_block_index: int
    cited_text: str


@dataclass
class CitedTextBlock:
    text: str
    citations: list[RawCitation] = field(default_factory=list)


@dataclass
class CitedAnswer:
    blocks: list[CitedTextBlock]
    usage: LLMUsage

    @property
    def text(self) -> str:
        return "".join(block.text for block in self.blocks)


@dataclass
class CitationDocument:
    """One case document sent with citations enabled; each passage becomes one citable content block.

    ``passages`` must be non-empty strings (block indexes in citations refer to this list, so nothing may be
    dropped or reordered between building the request and resolving its citations).
    """

    title: str
    context: str
    passages: list[str]


# --------------------------------------------------------------------------- demo hint
@dataclass(frozen=True)
class Passage:
    """A passage as the demo generators see it (the same text the real model gets in the bundle)."""

    ref: str
    document_ref: str
    filename: str
    page_label: str
    text: str


@dataclass
class DemoContext:
    """Structured context for the offline demo provider. Real providers ignore it.

    ``case``: ``title``, ``case_type``, ``procedural_stage``, ``client_name``, ``opposing_party``.
    ``extras``: step-specific data — prior step outputs, template section, feedback, the question.
    """

    passages: list[Passage] = field(default_factory=list)
    case: dict[str, Any] = field(default_factory=dict)
    extras: dict[str, Any] = field(default_factory=dict)


# --------------------------------------------------------------------------- errors
class AIError(Exception):
    """Base class of every AI-layer failure. ``str(exc)`` is safe to log and to store (no document text)."""

    code: ClassVar[str] = "ai_error"

    def __init__(self, message: str = "AI request failed", *, usage: LLMUsage | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.usage = usage

    def __repr__(self) -> str:
        return f"{type(self).__name__}(code={self.code!r}, message={self.message!r})"


class AIRetryableError(AIError):
    """Transient failure (rate limit, overload, server error, timeout, network). Jobs retry with backoff."""

    code: ClassVar[str] = "ai_unavailable"


class AIRefusalError(AIError):
    """The model declined the request (``stop_reason == "refusal"``). ``category`` is informational."""

    code: ClassVar[str] = "ai_refused"

    def __init__(
        self,
        message: str = "The AI model declined the request",
        *,
        category: str | None = None,
        usage: LLMUsage | None = None,
    ) -> None:
        super().__init__(message, usage=usage)
        self.category = category


class AITruncatedError(AIError):
    """The output hit ``max_tokens`` (or the context window) before it was complete."""

    code: ClassVar[str] = "ai_output_truncated"


class AIConfigurationError(AIError):
    """Credentials, permissions, model id or provider setup are wrong. Retrying will not help."""

    code: ClassVar[str] = "ai_misconfigured"


class AIRequestError(AIError):
    """The request was rejected or the response was unusable. Retrying the same request will not help."""

    code: ClassVar[str] = "ai_request_failed"


class AIBatchExpiredError(AIRetryableError):
    """A batch request expired before the model ran it (24 hours), or its batch no longer exists. Nothing is
    billed; the job submits the request again (as a retry, within its attempts)."""

    code: ClassVar[str] = "ai_batch_expired"


class AIBatchPollError(AIRetryableError):
    """The batch API could not be reached while a batch was checked or its result read. The batch itself is
    unaffected: the waiting job checks it again later."""


class AIBatchCanceledError(AIRequestError):
    """A batch request was canceled before the model ran it, by someone other than Verdictum (for example in
    the Claude Console). Not billed and not retried."""

    code: ClassVar[str] = "ai_batch_canceled"


# --------------------------------------------------------------------------- provider protocol
@runtime_checkable
class LLMProvider(Protocol):
    """What every provider implements. All methods are synchronous (called from background jobs)."""

    name: str
    model: str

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
        """Return ``output_model`` generated from ``bundle`` (cached passage block) + ``instruction``.

        ``legal_profile`` names the firm's legal profile (``verdictum.languages.PROFILES``); the schema sent
        for ``hu`` is exactly ``output_model``'s.
        """
        ...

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
        """Answer ``question`` from ``documents`` with API-native citations."""
        ...

    def transcribe_page_image(
        self, *, png_bytes: bytes, language_hint: str, effort: str, content_language: str = "hu"
    ) -> tuple[str, LLMUsage]:
        """Transcribe a rendered page image (vision OCR fallback).

        ``effort`` is the resolved effort of the ``ocr`` feature; ``content_language`` is the document's
        content language (``hu`` keeps today's Hungarian prompt).
        """
        ...


BatchState = Literal["in_progress", "ended"]


@runtime_checkable
class BatchProvider(Protocol):
    """A provider that can run one structured request through the Message Batches API (follow-up FU-8).

    The request is the one :meth:`LLMProvider.generate_structured` would send (same system prompt, bundle,
    instruction, schema, effort and output cap), without the server-side refusal fallback, which batches do
    not have. ``custom_id`` must match ``^[a-zA-Z0-9_-]{1,64}$``.
    """

    name: str
    model: str

    @property
    def batch_supported(self) -> bool:
        """Whether this provider instance can submit batches (the Claude API: yes; Amazon Bedrock: no)."""
        ...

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
        """Submit the request as a batch of one; returns the batch id. Raises like ``generate_structured``."""
        ...

    def batch_state(self, batch_id: str) -> BatchState:
        """``"ended"`` once the batch has a result, else ``"in_progress"``. Raises :class:`AIBatchPollError`
        when the batch API cannot be reached and :class:`AIBatchExpiredError` when the batch is gone."""
        ...

    def structured_batch_result(
        self, *, batch_id: str, custom_id: str, purpose: str, output_model: type[T], legal_profile: str = "hu"
    ) -> StructuredResult[T]:
        """The validated output of an ended batch's request, with ``usage.batch`` true.

        Raises like ``generate_structured`` (refusal, truncation, unusable output, each with usage), and
        :class:`AIBatchExpiredError` / :class:`AIBatchCanceledError` / :class:`AIRetryableError` (a server
        error of that request) / :class:`AIRequestError` for a request the batch did not run, and
        :class:`AIBatchPollError` when the results cannot be read (the batch stays as it is).
        """
        ...

    def cancel_batch(self, batch_id: str) -> None:
        """Ask the provider to cancel the batch (best effort; nothing is billed for requests not yet run)."""
        ...


def batch_provider(provider: LLMProvider) -> BatchProvider | None:
    """``provider`` as a :class:`BatchProvider` when it can submit batches here, else ``None``."""
    if isinstance(provider, BatchProvider) and provider.batch_supported:
        return provider
    return None


def get_provider(settings: Settings | None = None, *, model: str | None = None) -> LLMProvider:
    """The provider selected by ``settings.llm_provider`` (``demo`` | ``anthropic`` | ``bedrock``).

    ``model`` is the Claude model this provider sends every request to (Claude API id; the Bedrock prefix is
    added by the provider), normally the one :func:`verdictum.ai.model_choice.resolve` chose for the feature;
    ``None`` uses ``settings.anthropic_model``. The demo provider ignores it.

    Raises :class:`AIConfigurationError` when the provider cannot be constructed (e.g. missing AWS SDK).
    """
    if settings is None:
        from verdictum.config import get_settings

        settings = get_settings()
    provider = settings.llm_provider
    if provider == "demo":
        from verdictum.ai.demo import DemoProvider

        return DemoProvider()
    if provider in ("anthropic", "bedrock"):
        from verdictum.ai.anthropic_provider import AnthropicProvider

        return AnthropicProvider(settings, platform=provider, model=model)
    raise AIConfigurationError(f"Unknown LLM provider {provider!r}")
