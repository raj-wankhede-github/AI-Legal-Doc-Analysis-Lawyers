"""Provider contracts: dataclasses, the error hierarchy and ``get_provider`` selection."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import anthropic
import pytest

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
