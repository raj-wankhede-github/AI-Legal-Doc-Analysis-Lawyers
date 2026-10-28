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

The generators read the firm's legal profile and the output language from ``DemoContext.extras``
(``legal_profile``, ``output_language``; design Appendix C): Hungarian calls, and calls without the keys, get
the Hungarian output; India-profile calls get English, Hindi or Marathi output.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any, TypeVar

from pydantic import BaseModel

from verdictum.ai.provider import (
    AIConfigurationError,
    AIRequestError,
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
    """:class:`verdictum.ai.provider.LLMProvider` that never touches the network."""

    name = DEMO_PROVIDER
    model = DEMO_MODEL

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
        logger.warning("ai.demo.vision_ocr_unavailable", extra={"bytes": len(png_bytes)})
        return "", demo_usage()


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
