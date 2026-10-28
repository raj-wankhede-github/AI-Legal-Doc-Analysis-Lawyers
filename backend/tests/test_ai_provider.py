"""Provider contracts: dataclasses, the error hierarchy, ``get_provider`` selection and the language keyword
arguments (``legal_profile``, ``content_language``) that every provider accepts."""

from __future__ import annotations

import inspect
from collections.abc import Callable
from typing import Any

import anthropic
import pytest
from anthropic.types import Message
from pydantic import Field

from verdictum.ai import get_provider
from verdictum.ai.anthropic_provider import AnthropicProvider
from verdictum.ai.demo import DemoProvider
from verdictum.ai.provider import (
    AIConfigurationError,
    AIError,
    AIRefusalError,
    AIRequestError,
    AIRetryableError,
    AITruncatedError,
    CitedAnswer,
    CitedTextBlock,
    LLMProvider,
    LLMUsage,
    RawCitation,
)
from verdictum.ai.schemas.common import OutputModel
from verdictum.config import Settings


def test_error_codes_are_stable_api_surface() -> None:
    assert AIError.code == "ai_error"
    assert AIRetryableError.code == "ai_unavailable"
    assert AIRefusalError.code == "ai_refused"
    assert AITruncatedError.code == "ai_output_truncated"
    assert AIConfigurationError.code == "ai_misconfigured"
    assert AIRequestError.code == "ai_request_failed"
    for cls in (AIRetryableError, AIRefusalError, AITruncatedError, AIConfigurationError, AIRequestError):
        assert issubclass(cls, AIError)


def test_errors_carry_usage_and_category() -> None:
    usage = LLMUsage.empty("anthropic", "claude-opus-5-5")
    error = AIRefusalError("declined", category="cyber", usage=usage)
    assert error.usage is usage
    assert error.category == "cyber"
    assert str(error) == "declined"
    assert "ai_refused" in repr(error)
    assert AIRetryableError().usage is None


def test_usage_helpers() -> None:
    usage = LLMUsage.empty("demo", "demo-offline", latency_ms=5)
    assert (usage.input_tokens, usage.output_tokens, usage.latency_ms) == (0, 0, 5)
    usage.input_tokens, usage.cache_creation_input_tokens, usage.cache_read_input_tokens = 10, 20, 30
    assert usage.total_input_tokens == 60
    assert usage.iterations == []


def test_cited_answer_text() -> None:
    answer = CitedAnswer(
        blocks=[
            CitedTextBlock("A díj "),
            CitedTextBlock("5 000 000 Ft.", [RawCitation(0, 0, 1, "5 000 000 Ft")]),
        ],
        usage=LLMUsage.empty("demo", "demo-offline"),
    )
    assert answer.text == "A díj 5 000 000 Ft."


def test_get_provider_demo_is_default(settings: Settings) -> None:
    provider = get_provider()  # uses the installed test settings
    assert isinstance(provider, DemoProvider)
    assert isinstance(provider, LLMProvider)
    assert (provider.name, provider.model) == ("demo", "demo-offline")


def test_get_provider_anthropic(make_settings: Callable[..., Settings]) -> None:
    provider = get_provider(
        make_settings(llm_provider="anthropic", anthropic_api_key="sk-test", ai_fallbacks=True)
    )
    assert isinstance(provider, AnthropicProvider)
    assert (provider.name, provider.model) == ("anthropic", "claude-opus-5-5")
    assert provider.fallbacks_enabled is True


def test_get_provider_takes_the_feature_model(make_settings: Callable[..., Settings]) -> None:
    settings = make_settings(llm_provider="anthropic", anthropic_api_key="sk-test", ai_fallbacks=True)
    haiku = get_provider(settings, model="claude-haiku-5-5")
    assert isinstance(haiku, AnthropicProvider)
    assert (haiku.model, haiku.fallbacks_enabled) == ("claude-haiku-5-5", False)  # no server-side fallback
    sonnet = get_provider(settings, model="claude-sonnet-5-5")
    assert isinstance(sonnet, AnthropicProvider)
    assert (sonnet.model, sonnet.fallbacks_enabled) == ("claude-sonnet-5-5", True)
    assert get_provider(make_settings(), model="claude-haiku-5-5").model == "demo-offline"  # demo ignores it


def test_get_provider_bedrock_builds_mantle_client(
    make_settings: Callable[..., Settings], monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict[str, Any] = {}

    class FakeMantle:
        def __init__(self, **kwargs: Any) -> None:
            captured.update(kwargs)

    monkeypatch.setattr(anthropic, "AnthropicBedrockMantle", FakeMantle)
    provider = get_provider(
        make_settings(llm_provider="bedrock", bedrock_region="eu-central-1", ai_fallbacks=True)
    )
    assert isinstance(provider, AnthropicProvider)
    assert (provider.name, provider.model) == ("bedrock", "anthropic.claude-opus-5-5")
    assert provider.fallbacks_enabled is False
    assert captured["aws_region"] == "eu-central-1"
    assert captured["max_retries"] == 3


def test_get_provider_rejects_unknown_provider(make_settings: Callable[..., Settings]) -> None:
    settings = make_settings()
    object.__setattr__(settings, "llm_provider", "openai")
    with pytest.raises(AIConfigurationError):
        get_provider(settings)


# --------------------------------------------------------------------------- language keyword arguments
class _CapturingMessages:
    def __init__(self, text: str) -> None:
        self.text = text
        self.calls: list[dict[str, Any]] = []

    def create(self, **kwargs: Any) -> Message:
        self.calls.append(kwargs)
        return Message.model_validate(
            {
                "id": "msg_lang",
                "type": "message",
                "role": "assistant",
                "model": "claude-opus-5-5",
                "content": [{"type": "text", "text": self.text}],
                "stop_reason": "end_turn",
                "stop_sequence": None,
                "usage": {"input_tokens": 10, "output_tokens": 5},
            }
        )


class _CapturingClient:
    def __init__(self, text: str) -> None:
        self.messages = _CapturingMessages(text)


class _Answer(OutputModel):
    answer: str = Field(description="x")


def _keyword_names(method: Callable[..., Any]) -> dict[str, Any]:
    return {
        name: p.default
        for name, p in inspect.signature(method).parameters.items()
        if p.kind is p.KEYWORD_ONLY
    }


def test_every_provider_declares_the_language_keywords() -> None:
    for cls in (LLMProvider, AnthropicProvider, DemoProvider):
        assert _keyword_names(cls.generate_structured)["legal_profile"] == "hu"
        assert _keyword_names(cls.transcribe_page_image)["content_language"] == "hu"


@pytest.mark.parametrize("legal_profile", ["hu", "in"])
def test_anthropic_structured_request_is_unchanged_by_the_profile(
    make_settings: Callable[..., Settings], legal_profile: str
) -> None:
    requests = []
    for kwargs in ({}, {"legal_profile": legal_profile}):
        client = _CapturingClient('{"answer": "ok"}')
        provider = AnthropicProvider(
            make_settings(llm_provider="anthropic", ai_fallbacks=False), client=client
        )
        result = provider.generate_structured(
            purpose="analysis.facts",
            system="System",
            bundle="<case_documents></case_documents>",
            instruction="Facts.",
            output_model=_Answer,
            effort="high",
            max_tokens=1000,
            **kwargs,
        )
        assert result.output.answer == "ok"
        (request,) = client.messages.calls
        requests.append(request)
    assert requests[0] == requests[1]
    assert requests[0]["output_config"]["format"]["schema"] == anthropic.transform_schema(_Answer)


@pytest.mark.parametrize("content_language", ["hu", "en", "hi", "mr"])
def test_anthropic_transcription_accepts_the_content_language(
    make_settings: Callable[..., Settings], content_language: str
) -> None:
    client = _CapturingClient("पृष्ठ 1 – धनादेश क्रमांक ००४५१२")
    provider = AnthropicProvider(make_settings(llm_provider="anthropic", ai_fallbacks=False), client=client)
    text, usage = provider.transcribe_page_image(
        png_bytes=b"\x89PNG\r\n\x1a\n" + b"\x00" * 32,
        language_hint="hun+eng",
        effort="low",
        content_language=content_language,
    )
    assert text == "पृष्ठ 1 – धनादेश क्रमांक ००४५१२"  # Devanagari digits are kept as written
    assert usage.output_tokens == 5
    (request,) = client.messages.calls
    assert "hun+eng" in request["messages"][0]["content"][1]["text"]
