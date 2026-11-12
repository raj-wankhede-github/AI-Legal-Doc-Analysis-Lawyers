"""Offline, deterministic demo provider (``VERDICTUM_LLM_PROVIDER=demo``).

Used for development, automated tests and sales demos without an API key; ``/api/meta`` reports
``demo_mode: true`` so the UI labels every result. Output comes from generator functions registered per output
schema; they receive the same passages the real model would see (:class:`DemoContext`) and must produce
**verbatim quotes** from them so server-side verification behaves exactly as in production.

Registering generators (in ``verdictum.ai.demo.analysis`` / ``qa`` / ``drafting``)::

    from verdictum.ai.demo import register_qa, register_structured

    @register_structured(FactsOutput)
    def facts(ctx: DemoContext, instruction: str) -> FactsOutput: ...

    @register_qa
    def answer(ctx: DemoContext, documents: list[CitationDocument], question: str)
            -> list[CitedTextBlock]: ...

Usage reported by the demo provider: provider ``demo``, model ``demo-offline``, zero tokens, zero cost.

Vision OCR (follow-up FU-30) is simulated: :meth:`DemoProvider.transcribe_page_image` returns a fixed text per
content language, marked as demo output (:mod:`verdictum.ai.demo.vision`), for the pages ingestion sends it
behind the same switches as the real provider.

Batches (draft generation in batch mode, follow-up FU-8) are simulated offline so the feature can be shown and
tested without Claude: :meth:`DemoProvider.submit_structured_batch` runs the generator at once and keeps the
result in this process under a ``demo_batch_…`` id; the batch has ended at the first check
(:meth:`DemoProvider.batch_state`) and its result is the output the direct call would have given, with
``usage.batch`` set. A batch id this process does not know (the worker restarted) counts as expired, so the
job submits the section again, as for a real expired batch.

The generators read the firm's legal profile and the output language from ``DemoContext.extras``
(``legal_profile``, ``output_language``; design Appendix C): Hungarian calls, and calls without the keys, get
the Hungarian output; India-profile calls get English, Hindi or Marathi output.
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import replace
from typing import Any, TypeVar

from pydantic import BaseModel

from verdictum.ai.demo.vision import demo_page_transcription
from verdictum.ai.provider import (
    AIBatchExpiredError,
    AIConfigurationError,
    AIRequestError,
    BatchState,
    CitationDocument,
    CitedAnswer,
    CitedTextBlock,
    DemoContext,
    LLMUsage,
    StructuredResult,
)

logger = logging.getLogger("verdictum.ai.demo")

DEMO_PROVIDER = "demo"
DEMO_MODEL = "demo-offline"
# Simulated batches of this process: batch id -> (custom_id, result). Bounded; the oldest are dropped first.
DEMO_BATCH_LIMIT = 1000
_demo_batches: OrderedDict[str, tuple[str, StructuredResult[Any]]] = OrderedDict()
_demo_batches_lock = threading.Lock()

T = TypeVar("T", bound=BaseModel)
StructuredGenerator = Callable[[DemoContext, str], BaseModel]
QAGenerator = Callable[[DemoContext, list[CitationDocument], str], list[CitedTextBlock]]

_structured: dict[type[BaseModel], StructuredGenerator] = {}
_qa: list[QAGenerator] = []


def register_structured[M: BaseModel](
    output_model: type[M],
) -> Callable[[Callable[[DemoContext, str], M]], Callable[[DemoContext, str], M]]:
    """Decorator registering the demo generator for ``output_model`` (a later registration replaces it)."""

    def decorator(fn: Callable[[DemoContext, str], M]) -> Callable[[DemoContext, str], M]:
        _structured[output_model] = fn
        return fn

    return decorator


def register_qa(fn: QAGenerator) -> QAGenerator:
    """Decorator registering the demo question-answering function (a later registration replaces it)."""
    _qa.clear()
    _qa.append(fn)
    return fn


def registered_models() -> list[type[BaseModel]]:
    return list(_structured)


def demo_usage(*, latency_ms: int = 0) -> LLMUsage:
    return LLMUsage.empty(DEMO_PROVIDER, DEMO_MODEL, latency_ms=latency_ms, stop_reason="end_turn")


def _elapsed_ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


class DemoProvider:
    """:class:`verdictum.ai.provider.LLMProvider` (and :class:`~verdictum.ai.provider.BatchProvider`, with
    simulated batches) that never touches the network."""

    name = DEMO_PROVIDER
    model = DEMO_MODEL
    batch_supported = True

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
        # legal_profile: the demo generators read the profile from demo_hint.extras.
        started = time.perf_counter()
        generator = _structured.get(output_model)
        if generator is None:
            raise AIConfigurationError(f"No demo generator registered for {output_model.__name__}")
        ctx = demo_hint if demo_hint is not None else DemoContext()
        produced: Any = generator(ctx, instruction)
        if not isinstance(produced, output_model):
            raise AIRequestError(
                f"Demo generator for {output_model.__name__} returned {type(produced).__name__}"
            )
        # Round-trip through JSON like a real response: demo output is exactly as schema-valid as the API's.
        output = output_model.model_validate_json(produced.model_dump_json())
        return StructuredResult(output=output, usage=demo_usage(latency_ms=_elapsed_ms(started)))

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
        started = time.perf_counter()
        if not _qa:
            raise AIConfigurationError("No demo question-answering function registered")
        ctx = demo_hint if demo_hint is not None else DemoContext()
        blocks = _qa[0](ctx, documents, question)
        for block in blocks:
            for citation in block.citations:
                in_range = 0 <= citation.document_index < len(documents) and (
                    0
                    <= citation.start_block_index
                    < citation.end_block_index
                    <= len(documents[citation.document_index].passages)
                )
                if not in_range:
                    raise AIRequestError("Demo answer cites a passage outside the request")
        return CitedAnswer(blocks=list(blocks), usage=demo_usage(latency_ms=_elapsed_ms(started)))

    def transcribe_page_image(
        self, *, png_bytes: bytes, language_hint: str, effort: str, content_language: str = "hu"
    ) -> tuple[str, LLMUsage]:
        """Simulated vision OCR (FU-30): the demo text of ``content_language``, whatever the image shows
        (:mod:`verdictum.ai.demo.vision`), with zero tokens and zero cost. The image is not looked at."""
        started = time.perf_counter()
        text = demo_page_transcription(content_language)
        logger.info(
            "ai.demo.vision_ocr_simulated",
            extra={"bytes": len(png_bytes), "content_language": content_language},
        )
        return text, demo_usage(latency_ms=_elapsed_ms(started))

    # ------------------------------------------------------------------ simulated batches (FU-8)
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
        result = self.generate_structured(
            purpose=purpose,
            system=system,
            bundle=bundle,
            instruction=instruction,
            output_model=output_model,
            effort=effort,
            max_tokens=max_tokens,
            demo_hint=demo_hint,
            legal_profile=legal_profile,
        )
        batch_id = f"demo_batch_{uuid.uuid4().hex}"
        usage = replace(result.usage, batch=True, request_id=batch_id)
        with _demo_batches_lock:
            _demo_batches[batch_id] = (custom_id, StructuredResult(output=result.output, usage=usage))
            while len(_demo_batches) > DEMO_BATCH_LIMIT:
                _demo_batches.popitem(last=False)
        logger.info("ai.demo.batch_submitted", extra={"purpose": purpose, "batch_id": batch_id})
        return batch_id

    def batch_state(self, batch_id: str) -> BatchState:
        with _demo_batches_lock:
            known = batch_id in _demo_batches
        if not known:
            raise AIBatchExpiredError("The demo batch is not known to this process")
        return "ended"

    def structured_batch_result(
        self,
        *,
        batch_id: str,
        custom_id: str,
        purpose: str,
        output_model: type[T],
        legal_profile: str = "hu",
    ) -> StructuredResult[T]:
        with _demo_batches_lock:
            entry = _demo_batches.pop(batch_id, None)
        if entry is None:
            raise AIBatchExpiredError("The demo batch is not known to this process")
        stored_id, result = entry
        if stored_id != custom_id or not isinstance(result.output, output_model):
            raise AIRequestError("The demo batch has no result for this request")
        return StructuredResult(output=result.output, usage=result.usage)

    def cancel_batch(self, batch_id: str) -> None:
        with _demo_batches_lock:
            _demo_batches.pop(batch_id, None)


# Generators register themselves on import (modules owned by the analysis / Q&A / drafting features).
from verdictum.ai.demo import analysis, drafting, qa  # noqa: E402, F401

__all__ = [
    "DEMO_MODEL",
    "DEMO_PROVIDER",
    "DemoProvider",
    "QAGenerator",
    "StructuredGenerator",
    "demo_usage",
    "register_qa",
    "register_structured",
    "registered_models",
]
