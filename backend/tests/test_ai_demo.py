"""The offline demo provider and its generator registry."""

from __future__ import annotations

import logging
import sys
from collections.abc import Iterator
from decimal import Decimal

import pytest
from pydantic import Field

import verdictum.ai.demo as demo
from verdictum.ai import pricing
from verdictum.ai.demo import DEMO_MODEL, DEMO_PROVIDER, DemoProvider, register_qa, register_structured
from verdictum.ai.provider import (
    AIConfigurationError,
    AIRequestError,
    CitationDocument,
    CitedTextBlock,
    DemoContext,
    LLMProvider,
    Passage,
    RawCitation,
)
from verdictum.ai.schemas.analysis import FactsOutput
from verdictum.ai.schemas.common import OutputModel, SourceRef


class EchoOutput(OutputModel):
    summary: str = Field(description="x")
    sources: list[SourceRef] = Field(description="x")


class UnregisteredOutput(OutputModel):
    value: str = Field(description="x")


@pytest.fixture(autouse=True)
def _restore_registry() -> Iterator[None]:
    structured = dict(demo._structured)
    qa = list(demo._qa)
    yield
    demo._structured.clear()
    demo._structured.update(structured)
    demo._qa[:] = qa


CTX = DemoContext(
    passages=[
        Passage(ref="S1", document_ref="D1", filename="a.pdf", page_label="1. oldal", text="A díj 5 000 Ft.")
    ],
    case={"title": "Teszt ügy"},
)


def generate(provider: DemoProvider, model: type, ctx: DemoContext | None = CTX) -> object:
    return provider.generate_structured(
        purpose="analysis.facts",
        system="s",
        bundle="b",
        instruction="feladat",
        output_model=model,
        effort="high",
        max_tokens=100,
        demo_hint=ctx,
    )


def test_submodules_are_imported_for_registration() -> None:
    for name in ("analysis", "qa", "drafting"):
        assert f"verdictum.ai.demo.{name}" in sys.modules


def test_structured_generation_uses_the_registered_generator() -> None:
    seen: dict[str, object] = {}

    @register_structured(EchoOutput)
    def echo(ctx: DemoContext, instruction: str) -> EchoOutput:
        seen["ctx"], seen["instruction"] = ctx, instruction
        passage = ctx.passages[0]
        return EchoOutput(summary=ctx.case["title"], sources=[SourceRef(ref=passage.ref, quote=passage.text)])

    provider = DemoProvider()
    assert isinstance(provider, LLMProvider)
    result = generate(provider, EchoOutput)

    assert seen == {"ctx": CTX, "instruction": "feladat"}
    assert isinstance(result.output, EchoOutput)
    assert result.output.sources[0].quote == "A díj 5 000 Ft."
    usage = result.usage
    assert (usage.provider, usage.model) == (DEMO_PROVIDER, DEMO_MODEL) == ("demo", "demo-offline")
    assert (usage.input_tokens, usage.output_tokens) == (0, 0)
    assert (usage.cache_creation_input_tokens, usage.cache_read_input_tokens) == (0, 0)
    assert pricing.cost(usage) == Decimal("0")
    assert EchoOutput in demo.registered_models()


def test_missing_hint_gives_an_empty_context() -> None:
    @register_structured(EchoOutput)
    def echo(ctx: DemoContext, instruction: str) -> EchoOutput:
        assert ctx.passages == [] and ctx.case == {}
        return EchoOutput(summary="", sources=[])

    assert generate(DemoProvider(), EchoOutput, ctx=None).output.summary == ""


def test_unregistered_schema_is_a_configuration_error() -> None:
    with pytest.raises(AIConfigurationError):
        generate(DemoProvider(), UnregisteredOutput)


def test_generator_returning_the_wrong_type_is_rejected() -> None:
    @register_structured(EchoOutput)
    def wrong(ctx: DemoContext, instruction: str) -> EchoOutput:
        return UnregisteredOutput(value="x")  # type: ignore[return-value]

    with pytest.raises(AIRequestError):
        generate(DemoProvider(), EchoOutput)


def test_qa_delegates_to_the_registered_function() -> None:
    documents = [CitationDocument(title="a.pdf", context="", passages=["A díj 5 000 Ft."])]

    @register_qa
    def answer(ctx: DemoContext, docs: list[CitationDocument], question: str) -> list[CitedTextBlock]:
        assert docs is documents and question == "Mennyi a díj?"
        return [CitedTextBlock("A díj 5 000 Ft.", [RawCitation(0, 0, 1, "A díj 5 000 Ft.")])]

    result = DemoProvider().answer_with_citations(
        purpose="qa",
        system="s",
        documents=documents,
        question="Mennyi a díj?",
        effort="medium",
        demo_hint=CTX,
    )
    assert result.text == "A díj 5 000 Ft."
    assert result.usage.model == "demo-offline"


def test_qa_citations_outside_the_request_are_rejected() -> None:
    documents = [CitationDocument(title="a.pdf", context="", passages=["x"])]

    @register_qa
    def answer(ctx: DemoContext, docs: list[CitationDocument], question: str) -> list[CitedTextBlock]:
        return [CitedTextBlock("x", [RawCitation(0, 0, 2, "x")])]

    with pytest.raises(AIRequestError):
        DemoProvider().answer_with_citations(
            purpose="qa", system="s", documents=documents, question="?", effort="medium"
        )


def test_qa_without_registration_is_a_configuration_error() -> None:
    demo._qa.clear()
    with pytest.raises(AIConfigurationError):
        DemoProvider().answer_with_citations(
            purpose="qa", system="s", documents=[], question="?", effort="medium"
        )


def test_vision_ocr_is_unavailable_in_demo_mode(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING, logger="verdictum.ai.demo"):
        text, usage = DemoProvider().transcribe_page_image(
            png_bytes=b"\x89PNG", language_hint="hun", effort="low"
        )
    assert text == ""
    assert usage.provider == "demo" and usage.output_tokens == 0
    assert any(r.getMessage() == "ai.demo.vision_ocr_unavailable" for r in caplog.records)


@pytest.mark.parametrize("legal_profile", ["hu", "in"])
def test_structured_generation_accepts_the_legal_profile(legal_profile: str) -> None:
    seen: list[DemoContext] = []

    @register_structured(EchoOutput)
    def echo(ctx: DemoContext, instruction: str) -> EchoOutput:
        seen.append(ctx)
        return EchoOutput(summary=ctx.case["title"], sources=[])

    result = DemoProvider().generate_structured(
        purpose="analysis.facts",
        system="s",
        bundle="b",
        instruction="facts",
        output_model=EchoOutput,
        effort="high",
        max_tokens=100,
        demo_hint=CTX,
        legal_profile=legal_profile,
    )
    assert result.output.summary == "Teszt ügy"
    assert seen == [CTX]  # the generators get the profile through demo_hint.extras, not from the keyword


@pytest.mark.parametrize("content_language", ["hu", "en", "hi", "mr"])
def test_vision_ocr_is_unavailable_in_demo_mode_for_every_language(content_language: str) -> None:
    text, usage = DemoProvider().transcribe_page_image(
        png_bytes=b"\x89PNG", language_hint="mar+eng", effort="low", content_language=content_language
    )
    assert (text, usage.output_tokens) == ("", 0)


@pytest.mark.parametrize(
    ("extras", "summary_start", "intro"),
    [
        ({}, "Demó mód", "A kérdéshez"),
        ({"legal_profile": "hu", "output_language": "hu"}, "Demó mód", "A kérdéshez"),
        ({"legal_profile": "in", "output_language": "en"}, "Demo mode", "The following passages"),
        ({"legal_profile": "in", "output_language": "mr"}, "Demo mode", "प्रश्नाशी संबंधित"),
    ],
)
def test_the_language_extras_select_the_profile_generators(
    extras: dict[str, str], summary_start: str, intro: str
) -> None:
    """Design Appendix C: every call carries legal_profile and output_language; Hungarian calls (and calls
    without the keys) get the Hungarian generators, India-profile calls the India ones."""
    text = "The cheque No. 004512 for Rs. 2,75,000/- was returned unpaid on 14.08.2026."
    passages = [Passage(ref="S1", document_ref="D1", filename="memo.pdf", page_label="Page 1", text=text)]
    ctx = DemoContext(
        passages=passages, case={"title": "Demo"}, extras={**extras, "question": "cheque returned"}
    )
    facts = generate(DemoProvider(), FactsOutput, ctx)
    assert facts.output.case_summary.startswith(summary_start)
    answer = DemoProvider().answer_with_citations(
        purpose="qa",
        system="s",
        documents=[CitationDocument(title="memo.pdf", context="", passages=[text])],
        question="x",
        effort="medium",
        demo_hint=ctx,
    )
    assert answer.blocks[0].text.startswith(intro)
