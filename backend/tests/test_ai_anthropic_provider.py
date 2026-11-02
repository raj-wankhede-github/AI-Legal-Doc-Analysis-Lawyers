"""AnthropicProvider: request shape, stop-reason handling, error mapping, usage/cost and citations, and the
per-language behaviour (India schema descriptions, the generic vision OCR prompt).

Two kinds of doubles are used, neither touches the network:

* ``FakeClient`` captures the keyword arguments passed to ``messages.create`` / ``beta.messages.create`` and
  returns real ``anthropic.types.Message`` objects;
* ``wire_client`` is a real ``anthropic.Anthropic`` on an ``httpx2.MockTransport`` — it proves what the SDK
  actually puts on the wire (JSON body, beta header) and how it parses real responses.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import logging
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import anthropic
import httpx2
import pytest
from anthropic.types import Message
from anthropic.types.beta import BetaMessage

from verdictum.ai import pricing
from verdictum.ai.anthropic_provider import (
    FALLBACK_BETA,
    NON_STREAMING_MAX_TOKENS,
    OCR_EMPTY_PAGE_MARKER,
    OCR_EMPTY_PAGE_MARKERS,
    AnthropicProvider,
    map_sdk_error,
    ocr_prompt,
)
from verdictum.ai.prompts import load_prompt
from verdictum.ai.provider import (
    AIConfigurationError,
    AIRefusalError,
    AIRequestError,
    AIRetryableError,
    AITruncatedError,
    CitationDocument,
    LLMProvider,
)
from verdictum.ai.schemas import (
    DraftSectionOutput,
    EvidenceOutput,
    FactsOutput,
    IssuesOutput,
    apply_description_overrides,
)
from verdictum.ai.schemas.descriptions_in import IN_DESCRIPTION_OVERRIDES, OBJECT_DESCRIPTION
from verdictum.config import Settings
from verdictum.languages import VISION_LANGUAGE_HINTS

SYSTEM = "Rendszer prompt a jogi elemzéshez."
BUNDLE = (
    '<case_documents>\n<document ref="D1" filename="a.pdf" kind="pdf" pages="1">\n'
    "</document>\n</case_documents>"
)
INSTRUCTION = "Állítsd össze a tényállást."
API_KEY = "sk-ant-test-SECRET-KEY-123"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64

FACTS_JSON = {
    "case_summary": "Az Építő-Mester Kft. vállalkozási díjat követel.",
    "parties": [
        {
            "name": "Építő-Mester Kft.",
            "role": "felperes",
            "details": "",
            "sources": [{"ref": "S1", "quote": "Építő-Mester Kft."}],
        }
    ],
    "timeline": [],
    "amounts": [],
    "claims": [],
    "documents": [{"document_ref": "D1", "doc_type": "szerződés", "summary": "Vállalkozási szerződés."}],
    "open_questions": ["Mikor teljesített a vállalkozó?"],
}


# --------------------------------------------------------------------------- doubles
def make_message(
    *,
    text: str | None = None,
    content: list[dict[str, Any]] | None = None,
    stop_reason: str = "end_turn",
    stop_details: dict[str, Any] | None = None,
    model: str = "claude-opus-5-5",
    usage: dict[str, Any] | None = None,
    request_id: str | None = "req_test_1",
    beta: bool = False,
) -> Message:
    """An SDK message; ``beta`` builds a ``BetaMessage`` (fallback blocks, per-attempt ``iterations``)."""
    blocks = content if content is not None else [{"type": "text", "text": text if text is not None else ""}]
    message_type: Any = BetaMessage if beta else Message
    message = message_type.model_validate(
        {
            "id": "msg_test",
            "type": "message",
            "role": "assistant",
            "model": model,
            "content": blocks,
            "stop_reason": stop_reason,
            "stop_details": stop_details,
            "stop_sequence": None,
            "usage": usage
            or {
                "input_tokens": 1200,
                "output_tokens": 800,
                "cache_creation_input_tokens": 50_000,
                "cache_read_input_tokens": 0,
            },
        }
    )
    message._request_id = request_id
    return message


class FakeStream:
    """What ``messages.stream(...)`` returns: a context manager whose ``get_final_message`` gives (or raises)
    the scripted response. As in the SDK, the request id is on the stream, not on the collected message."""

    def __init__(self, response: Any) -> None:
        self.response = response
        self.request_id = "req_stream_1"
        self.closed = False

    def __enter__(self) -> FakeStream:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.closed = True

    def get_final_message(self) -> Any:
        if isinstance(self.response, BaseException):
            raise self.response
        self.response._request_id = None
        return self.response


class FakeMessages:
    def __init__(self, responses: list[Any]) -> None:
        self.responses = list(responses)
        self.calls: list[dict[str, Any]] = []
        self.stream_calls: list[dict[str, Any]] = []
        self.last_stream: FakeStream | None = None

    def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        response = self.responses.pop(0)
        if isinstance(response, BaseException):
            raise response
        return response

    def stream(self, **kwargs: Any) -> FakeStream:
        self.stream_calls.append(kwargs)
        self.last_stream = FakeStream(self.responses.pop(0))
        return self.last_stream


class FakeBeta:
    def __init__(self, messages: Any) -> None:
        self.messages = messages


class FakeClient:
    def __init__(self, responses: list[Any] | None = None, *, beta_messages: Any = None) -> None:
        self.messages = FakeMessages(responses or [])
        self.beta = FakeBeta(beta_messages if beta_messages is not None else FakeMessages(responses or []))

    @property
    def last_stream(self) -> FakeStream | None:
        return self.messages.last_stream


@pytest.fixture
def no_fallback_settings(make_settings: Callable[..., Settings]) -> Settings:
    return make_settings(llm_provider="anthropic", ai_fallbacks=False, anthropic_api_key=API_KEY)


@pytest.fixture
def fallback_settings(make_settings: Callable[..., Settings]) -> Settings:
    return make_settings(llm_provider="anthropic", ai_fallbacks=True, anthropic_api_key=API_KEY)


@pytest.fixture(autouse=True)
def _reset_prices() -> Any:
    pricing.reset_prices()
    yield
    pricing.reset_prices()


def structured(
    provider: AnthropicProvider,
    output_model: type = FactsOutput,
    effort: str = "high",
    *,
    max_tokens: int = 16000,
) -> Any:
    return provider.generate_structured(
        purpose="analysis.facts",
        system=SYSTEM,
        bundle=BUNDLE,
        instruction=INSTRUCTION,
        output_model=output_model,
        effort=effort,
        max_tokens=max_tokens,
    )


def stream_error_event(error_type: str) -> anthropic.APIStatusError:
    """What the SDK raises for an ``error`` event on a stream that had started (its HTTP status was 200)."""
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    response = httpx2.Response(200, request=request, headers={"request-id": "req_stream_err"})
    body = {"type": "error", "error": {"type": error_type, "message": "x"}}
    return anthropic.APIStatusError(str(body), response=response, body=body)


def status_error(
    cls: type[anthropic.APIStatusError], status: int, body: Any = None
) -> anthropic.APIStatusError:
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    response = httpx2.Response(status, request=request, headers={"request-id": "req_err_1"})
    return cls("error", response=response, body=body)


# --------------------------------------------------------------------------- request shape
def test_structured_request_shape(no_fallback_settings: Settings) -> None:
    client = FakeClient([make_message(text=json.dumps(FACTS_JSON))])
    provider = AnthropicProvider(no_fallback_settings, client=client)
    assert isinstance(provider, LLMProvider)

    structured(provider)

    assert client.beta.messages.calls == []
    (kwargs,) = client.messages.calls
    assert kwargs["model"] == "claude-opus-5-5"
    assert kwargs["max_tokens"] == 16000
    assert kwargs["system"] == [{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}]
    (message,) = kwargs["messages"]
    assert message["role"] == "user"  # no assistant prefill
    bundle_block, instruction_block = message["content"]
    assert bundle_block == {"type": "text", "text": BUNDLE, "cache_control": {"type": "ephemeral"}}
    assert instruction_block == {"type": "text", "text": INSTRUCTION}  # after the cached prefix, uncached
    assert kwargs["output_config"]["effort"] == "high"
    assert kwargs["output_config"]["format"] == {
        "type": "json_schema",
        "schema": anthropic.transform_schema(FactsOutput),
    }
    for forbidden in (
        "temperature",
        "top_p",
        "top_k",
        "thinking",
        "tools",
        "tool_choice",
        "betas",
        "fallbacks",
    ):
        assert forbidden not in kwargs


def test_effort_is_passed_through_and_validated(no_fallback_settings: Settings) -> None:
    client = FakeClient([make_message(text=json.dumps(FACTS_JSON))])
    provider = AnthropicProvider(no_fallback_settings, client=client)
    structured(provider, effort="xhigh")
    assert client.messages.calls[0]["output_config"]["effort"] == "xhigh"
    with pytest.raises(ValueError, match="effort"):
        structured(provider, effort="extreme")


def test_fallbacks_use_beta_endpoint_with_typed_kwarg(fallback_settings: Settings) -> None:
    beta = FakeMessages([make_message(text=json.dumps(FACTS_JSON))])
    client = FakeClient(beta_messages=beta)
    provider = AnthropicProvider(fallback_settings, client=client)

    structured(provider)

    assert client.messages.calls == []
    (kwargs,) = beta.calls
    assert kwargs["betas"] == [FALLBACK_BETA] == ["server-side-fallback-2026-07-01"]
    assert kwargs["fallbacks"] == "default"
    assert "extra_body" not in kwargs
    assert kwargs["output_config"]["effort"] == "high"


def test_fallbacks_fall_back_to_extra_body_when_sdk_lacks_the_kwarg(fallback_settings: Settings) -> None:
    calls: list[dict[str, Any]] = []
    response = make_message(text=json.dumps(FACTS_JSON))

    class OldBetaMessages:
        def create(
            self,
            *,
            model: str,
            max_tokens: int,
            system: Any,
            messages: Any,
            output_config: Any,
            betas: list[str],
            extra_body: dict[str, Any] | None = None,
        ) -> Message:
            calls.append({"betas": betas, "extra_body": extra_body})
            return response

    provider = AnthropicProvider(fallback_settings, client=FakeClient(beta_messages=OldBetaMessages()))
    structured(provider)
    assert calls == [{"betas": [FALLBACK_BETA], "extra_body": {"fallbacks": "default"}}]


@pytest.mark.parametrize("model", ["claude-opus-5-5", "claude-sonnet-5-5"])
def test_opus_and_sonnet_keep_the_server_side_fallback(fallback_settings: Settings, model: str) -> None:
    beta = FakeMessages([make_message(text=json.dumps(FACTS_JSON), model=model)])
    client = FakeClient(beta_messages=beta)
    provider = AnthropicProvider(fallback_settings, client=client, model=model)
    assert provider.model == model and provider.fallbacks_enabled is True

    structured(provider, effort="medium")

    assert client.messages.calls == []
    (kwargs,) = beta.calls
    assert kwargs["model"] == model
    assert kwargs["betas"] == [FALLBACK_BETA] and kwargs["fallbacks"] == "default"
    assert kwargs["output_config"]["effort"] == "medium"


def test_haiku_requests_never_carry_fallbacks_or_the_beta(fallback_settings: Settings) -> None:
    """Plain Messages API for Claude Haiku 5.5. Anthropic, *Refusals and fallback*: "Claude Haiku 5.5 has
    neither server-side fallback nor fallback credit"."""
    client = FakeClient([make_message(text=json.dumps(FACTS_JSON), model="claude-haiku-5-5")] * 2)
    provider = AnthropicProvider(fallback_settings, client=client, model="claude-haiku-5-5")
    assert provider.fallbacks_enabled is False

    result = structured(provider, effort="max")
    provider.transcribe_page_image(png_bytes=PNG, language_hint="hun+eng", effort="low")

    assert client.beta.messages.calls == []
    for kwargs in client.messages.calls:
        assert kwargs["model"] == "claude-haiku-5-5"
        assert "fallbacks" not in kwargs and "betas" not in kwargs and "extra_body" not in kwargs
    assert [kwargs["output_config"]["effort"] for kwargs in client.messages.calls] == ["max", "low"]
    assert result.usage.model == "claude-haiku-5-5"


def test_bedrock_prefixes_a_per_feature_model(make_settings: Callable[..., Settings]) -> None:
    settings = make_settings(llm_provider="bedrock", ai_fallbacks=True)
    client = FakeClient([make_message(text=json.dumps(FACTS_JSON), model="anthropic.claude-sonnet-5-5")])
    provider = AnthropicProvider(settings, platform="bedrock", client=client, model="claude-sonnet-5-5")
    structured(provider)
    assert provider.model == client.messages.calls[0]["model"] == "anthropic.claude-sonnet-5-5"
    assert provider.fallbacks_enabled is False


def test_bedrock_uses_prefixed_model_and_never_fallbacks(make_settings: Callable[..., Settings]) -> None:
    settings = make_settings(llm_provider="bedrock", ai_fallbacks=True)
    client = FakeClient([make_message(text=json.dumps(FACTS_JSON), model="anthropic.claude-opus-5-5")])
    provider = AnthropicProvider(settings, platform="bedrock", client=client)

    result = structured(provider)

    assert provider.name == "bedrock"
    assert provider.model == "anthropic.claude-opus-5-5"
    assert client.beta.messages.calls == []
    (kwargs,) = client.messages.calls
    assert kwargs["model"] == "anthropic.claude-opus-5-5"
    assert "fallbacks" not in kwargs and "betas" not in kwargs
    assert result.usage.provider == "bedrock"
    # Bedrock model ids are priced like the Claude API model.
    assert pricing.cost(result.usage) == pricing.cost(
        type(result.usage)(**{**result.usage.__dict__, "provider": "anthropic", "model": "claude-opus-5-5"})
    )


def test_empty_bundle_block_is_omitted(no_fallback_settings: Settings) -> None:
    client = FakeClient([make_message(text=json.dumps(FACTS_JSON))])
    provider = AnthropicProvider(no_fallback_settings, client=client)
    provider.generate_structured(
        purpose="analysis.facts",
        system=SYSTEM,
        bundle="   ",
        instruction=INSTRUCTION,
        output_model=FactsOutput,
        effort="high",
        max_tokens=1000,
    )
    assert client.messages.calls[0]["messages"][0]["content"] == [{"type": "text", "text": INSTRUCTION}]
    with pytest.raises(ValueError):
        provider.generate_structured(
            purpose="analysis.facts",
            system=SYSTEM,
            bundle="",
            instruction="",
            output_model=FactsOutput,
            effort="high",
            max_tokens=1000,
        )


# --------------------------------------------------------------------------- output, usage, stop reasons
def test_parsed_output_usage_and_cost(no_fallback_settings: Settings) -> None:
    client = FakeClient(
        [
            make_message(
                text=json.dumps(FACTS_JSON),
                usage={
                    "input_tokens": 1000,
                    "output_tokens": 2000,
                    "cache_creation_input_tokens": 100_000,
                    "cache_read_input_tokens": 400_000,
                },
                request_id="req_abc",
            )
        ]
    )
    result = structured(AnthropicProvider(no_fallback_settings, client=client))

    assert isinstance(result.output, FactsOutput)
    assert result.output.parties[0].sources[0].ref == "S1"
    usage = result.usage
    assert (usage.provider, usage.model, usage.request_id, usage.stop_reason) == (
        "anthropic",
        "claude-opus-5-5",
        "req_abc",
        "end_turn",
    )
    assert (usage.input_tokens, usage.output_tokens) == (1000, 2000)
    assert (usage.cache_creation_input_tokens, usage.cache_read_input_tokens) == (100_000, 400_000)
    assert usage.latency_ms >= 0
    # 1000*4 + 2000*20 + 100000*5 + 400000*0.2 = 4000 + 40000 + 500000 + 80000 = 624000 / 1e6
    assert pricing.cost(usage) == Decimal("0.624000")


def test_none_cache_fields_count_as_zero(no_fallback_settings: Settings) -> None:
    response = make_message(
        text=json.dumps(FACTS_JSON),
        usage={
            "input_tokens": 10,
            "output_tokens": 5,
            "cache_creation_input_tokens": None,
            "cache_read_input_tokens": None,
        },
    )
    result = structured(AnthropicProvider(no_fallback_settings, client=FakeClient([response])))
    assert (result.usage.cache_creation_input_tokens, result.usage.cache_read_input_tokens) == (0, 0)


def test_refusal_is_detected_before_content_is_parsed(no_fallback_settings: Settings) -> None:
    response = make_message(
        text='{"case_summary": "partial',  # not valid JSON: must never be parsed
        stop_reason="refusal",
        stop_details={"type": "refusal", "category": "cyber", "explanation": "x"},
    )
    provider = AnthropicProvider(no_fallback_settings, client=FakeClient([response]))
    with pytest.raises(AIRefusalError) as excinfo:
        structured(provider)
    error = excinfo.value
    assert error.code == "ai_refused"
    assert error.category == "cyber"
    assert error.usage is not None and error.usage.output_tokens == 800  # refused calls are still costed


def test_refusal_without_details(no_fallback_settings: Settings) -> None:
    response = make_message(content=[], stop_reason="refusal", stop_details=None)
    with pytest.raises(AIRefusalError) as excinfo:
        structured(AnthropicProvider(no_fallback_settings, client=FakeClient([response])))
    assert excinfo.value.category is None


@pytest.mark.parametrize("stop_reason", ["max_tokens", "model_context_window_exceeded"])
def test_truncation_raises_with_usage(no_fallback_settings: Settings, stop_reason: str) -> None:
    response = make_message(text='{"case_summary": "cut', stop_reason=stop_reason)
    with pytest.raises(AITruncatedError) as excinfo:
        structured(AnthropicProvider(no_fallback_settings, client=FakeClient([response])))
    assert excinfo.value.code == "ai_output_truncated"
    assert excinfo.value.usage is not None and excinfo.value.usage.stop_reason == stop_reason


def test_invalid_json_is_a_request_error_with_usage(no_fallback_settings: Settings) -> None:
    response = make_message(text='{"unexpected": true}')
    with pytest.raises(AIRequestError) as excinfo:
        structured(AnthropicProvider(no_fallback_settings, client=FakeClient([response])))
    assert excinfo.value.usage is not None
    assert "FactsOutput" in str(excinfo.value)


def test_unexpected_stop_reason(no_fallback_settings: Settings) -> None:
    response = make_message(text=json.dumps(FACTS_JSON), stop_reason="pause_turn")
    with pytest.raises(AIRequestError, match="pause_turn"):
        structured(AnthropicProvider(no_fallback_settings, client=FakeClient([response])))


def test_draft_placeholder_flagged_after_parsing(no_fallback_settings: Settings) -> None:
    payload = {
        "paragraphs": [
            {
                "text": "Székhely: [[HIÁNYZÓ: alperes székhelye]]",
                "sources": [],
                "needs_review": False,
                "review_note": None,
            }
        ],
        "missing_information": ["alperes székhelye"],
    }
    client = FakeClient([make_message(text=json.dumps(payload, ensure_ascii=False))])
    result = structured(
        AnthropicProvider(no_fallback_settings, client=client), output_model=DraftSectionOutput
    )
    assert result.output.paragraphs[0].needs_review is True


# --------------------------------------------------------------------------- error mapping
@pytest.mark.parametrize(
    ("exc", "expected"),
    [
        (status_error(anthropic.RateLimitError, 429), AIRetryableError),
        (status_error(anthropic.InternalServerError, 500), AIRetryableError),
        (status_error(anthropic.ServiceUnavailableError, 503), AIRetryableError),
        (status_error(anthropic.OverloadedError, 529), AIRetryableError),
        (status_error(anthropic.DeadlineExceededError, 504), AIRetryableError),
        (status_error(anthropic.APIStatusError, 502), AIRetryableError),
        (status_error(anthropic.ConflictError, 409), AIRetryableError),
        (anthropic.APIConnectionError(request=httpx2.Request("POST", "https://x")), AIRetryableError),
        (anthropic.APITimeoutError(request=httpx2.Request("POST", "https://x")), AIRetryableError),
        (status_error(anthropic.AuthenticationError, 401), AIConfigurationError),
        (status_error(anthropic.PermissionDeniedError, 403), AIConfigurationError),
        (status_error(anthropic.NotFoundError, 404), AIConfigurationError),
        (anthropic.CredentialsError("no aws creds"), AIConfigurationError),
        (status_error(anthropic.BadRequestError, 400), AIRequestError),
        (status_error(anthropic.RequestTooLargeError, 413), AIRequestError),
        (status_error(anthropic.UnprocessableEntityError, 422), AIRequestError),
        (status_error(anthropic.APIStatusError, 418), AIRequestError),
    ],
)
def test_sdk_errors_are_mapped(no_fallback_settings: Settings, exc: Exception, expected: type) -> None:
    provider = AnthropicProvider(no_fallback_settings, client=FakeClient([exc]))
    with pytest.raises(expected) as excinfo:
        structured(provider)
    assert type(excinfo.value) is expected
    assert excinfo.value.__cause__ is exc


def test_error_messages_do_not_echo_provider_bodies() -> None:
    body = {"error": {"type": "invalid_request_error", "message": "VERTRAULICH dokumentum szöveg"}}
    error = map_sdk_error(status_error(anthropic.BadRequestError, 400, body))
    assert isinstance(error, AIRequestError)
    assert "VERTRAULICH" not in str(error)
    assert "invalid_request_error" in str(error)


def test_retryable_errors_are_retried_by_the_job_runner() -> None:
    from verdictum import jobs

    error = map_sdk_error(status_error(anthropic.RateLimitError, 429))
    assert jobs._is_retryable(error)
    assert jobs.error_code(error) == "ai_unavailable"
    assert not jobs._is_retryable(map_sdk_error(status_error(anthropic.BadRequestError, 400)))


def test_programming_errors_are_not_masked(no_fallback_settings: Settings) -> None:
    provider = AnthropicProvider(no_fallback_settings, client=FakeClient([TypeError("bad kwarg")]))
    with pytest.raises(TypeError):
        structured(provider)


def test_failures_are_logged_with_request_id_but_never_the_key(
    no_fallback_settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    provider = AnthropicProvider(
        no_fallback_settings, client=FakeClient([status_error(anthropic.RateLimitError, 429)])
    )
    with caplog.at_level(logging.INFO, logger="verdictum.ai"), pytest.raises(AIRetryableError):
        structured(provider)
    record = next(r for r in caplog.records if r.getMessage() == "ai.request.failed")
    assert record.request_id == "req_err_1"
    assert record.error_code == "ai_unavailable"
    assert API_KEY not in caplog.text
    assert BUNDLE not in caplog.text


# --------------------------------------------------------------------------- citations
def citation(
    doc: int, start: int, end: int, text: str = "idézet", kind: str = "content_block_location"
) -> dict:
    if kind != "content_block_location":
        return {
            "type": "char_location",
            "cited_text": text,
            "document_index": doc,
            "document_title": "x",
            "start_char_index": 0,
            "end_char_index": 3,
        }
    return {
        "type": kind,
        "cited_text": text,
        "document_index": doc,
        "document_title": "x",
        "start_block_index": start,
        "end_block_index": end,
    }


DOCUMENTS = [
    CitationDocument(
        title="szerzodes.pdf" + "x" * 300, context="Az ügy D1 jelű dokumentuma.", passages=["A", "B"]
    ),
    CitationDocument(title="szamla.pdf", context="", passages=["C"]),
]


def test_citation_request_shape(fallback_settings: Settings) -> None:
    beta = FakeMessages([make_message(text="Válasz.")])
    provider = AnthropicProvider(fallback_settings, client=FakeClient(beta_messages=beta))

    provider.answer_with_citations(
        purpose="qa", system=SYSTEM, documents=DOCUMENTS, question="Mennyi a díj?", effort="medium"
    )

    (kwargs,) = beta.calls
    assert kwargs["system"][0]["cache_control"] == ONE_HOUR  # VERDICTUM_AI_QA_CACHE_TTL defaults to "1h"
    assert kwargs["output_config"] == {"effort": "medium"}  # no output format: incompatible with citations
    assert kwargs["max_tokens"] == fallback_settings.ai_max_output_tokens
    assert kwargs["fallbacks"] == "default"
    first, second, question = kwargs["messages"][0]["content"]
    assert first["type"] == "document"
    assert first["source"] == {
        "type": "content",
        "content": [{"type": "text", "text": "A"}, {"type": "text", "text": "B"}],
    }
    assert first["citations"] == {"enabled": True}
    assert len(first["title"]) == 200
    assert first["context"] == "Az ügy D1 jelű dokumentuma."
    assert "cache_control" not in first
    assert second["cache_control"] == ONE_HOUR  # only the last document block
    assert "context" not in second  # empty context omitted
    assert question == {"type": "text", "text": "Mennyi a díj?"}
    for forbidden in ("temperature", "thinking", "tools"):
        assert forbidden not in kwargs


def test_citation_response_parsing_drops_out_of_range_citations(no_fallback_settings: Settings) -> None:
    response = make_message(
        content=[
            {"type": "text", "text": "A díj ", "citations": None},
            {
                "type": "text",
                "text": "5 000 000 Ft.",
                "citations": [
                    citation(0, 0, 2, "AB"),
                    citation(1, 0, 1, "C"),
                    citation(2, 0, 1),  # no third document
                    citation(0, 1, 3),  # beyond the document's blocks
                    citation(1, 0, 0),  # empty range
                    citation(0, 0, 1, kind="char_location"),
                ],
            },
        ]
    )
    provider = AnthropicProvider(no_fallback_settings, client=FakeClient([response]))

    answer = provider.answer_with_citations(
        purpose="qa", system=SYSTEM, documents=DOCUMENTS, question="Mennyi?", effort="medium"
    )

    assert answer.text == "A díj 5 000 000 Ft."
    assert answer.blocks[0].citations == []
    cited = answer.blocks[1].citations
    assert [(c.document_index, c.start_block_index, c.end_block_index, c.cited_text) for c in cited] == [
        (0, 0, 2, "AB"),
        (1, 0, 1, "C"),
    ]


def test_citations_reject_empty_passages(no_fallback_settings: Settings) -> None:
    provider = AnthropicProvider(no_fallback_settings, client=FakeClient([]))
    with pytest.raises(ValueError):
        provider.answer_with_citations(
            purpose="qa",
            system=SYSTEM,
            documents=[CitationDocument(title="a", context="", passages=["  "])],
            question="?",
            effort="medium",
        )
    with pytest.raises(ValueError):
        provider.answer_with_citations(
            purpose="qa",
            system=SYSTEM,
            documents=[CitationDocument(title="a", context="", passages=[])],
            question="?",
            effort="medium",
        )


ONE_HOUR = {"type": "ephemeral", "ttl": "1h"}
FIVE_MINUTES = {"type": "ephemeral"}
_TTL_RANK = {"1h": 2, "5m": 1}


def cache_ttls(request: dict[str, Any]) -> list[str]:
    """The TTL of every ``cache_control`` in render order (system, then messages); a bare one is ``5m``."""
    blocks = list(request.get("system") or [])
    for message in request["messages"]:
        blocks.extend(message["content"])
    return [block["cache_control"].get("ttl", "5m") for block in blocks if "cache_control" in block]


def assert_valid_ttl_order(request: dict[str, Any]) -> None:
    # "Cache entries with longer TTL must appear before shorter TTLs" (Anthropic, prompt caching).
    ranks = [_TTL_RANK[ttl] for ttl in cache_ttls(request)]
    assert ranks == sorted(ranks, reverse=True)


def ask(provider: AnthropicProvider) -> Any:
    return provider.answer_with_citations(
        purpose="qa", system=SYSTEM, documents=DOCUMENTS, question="Mennyi a díj?", effort="medium"
    )


def test_qa_uses_the_one_hour_cache_on_both_breakpoints(no_fallback_settings: Settings) -> None:
    assert no_fallback_settings.ai_qa_cache_ttl == "1h"
    client = FakeClient([make_message(text="Válasz.")])
    answer = ask(AnthropicProvider(no_fallback_settings, client=client))

    (kwargs,) = client.messages.calls
    assert cache_ttls(kwargs) == ["1h", "1h"]  # system block, last document block
    assert kwargs["system"][0]["cache_control"] == ONE_HOUR
    assert kwargs["messages"][0]["content"][-2]["cache_control"] == ONE_HOUR
    assert "cache_control" not in kwargs["messages"][0]["content"][-1]  # the question is not cached
    assert_valid_ttl_order(kwargs)
    assert answer.usage.cache_ttl == "1h"


def test_qa_cache_ttl_5m_restores_the_previous_request_shape(make_settings: Callable[..., Settings]) -> None:
    settings = make_settings(
        llm_provider="anthropic", ai_fallbacks=False, anthropic_api_key=API_KEY, ai_qa_cache_ttl="5m"
    )
    client = FakeClient([make_message(text="Válasz.")])
    answer = ask(AnthropicProvider(settings, client=client))

    (kwargs,) = client.messages.calls
    assert kwargs["system"][0]["cache_control"] == FIVE_MINUTES  # no "ttl" key at all
    assert kwargs["messages"][0]["content"][-2]["cache_control"] == FIVE_MINUTES
    assert cache_ttls(kwargs) == ["5m", "5m"]
    assert answer.usage.cache_ttl == "5m"


def test_qa_cache_ttl_setting_is_validated(make_settings: Callable[..., Settings]) -> None:
    with pytest.raises(ValueError, match="ai_qa_cache_ttl"):
        make_settings(ai_qa_cache_ttl="24h")


@pytest.mark.parametrize("purpose", ["analysis.facts", "draft.generate", "draft.revise"])
def test_analysis_and_drafting_keep_the_five_minute_cache(
    no_fallback_settings: Settings, purpose: str
) -> None:
    assert no_fallback_settings.ai_qa_cache_ttl == "1h"  # the Q&A setting does not reach these calls
    client = FakeClient([make_message(text=json.dumps(FACTS_JSON))])
    provider = AnthropicProvider(no_fallback_settings, client=client)
    result = provider.generate_structured(
        purpose=purpose,
        system=SYSTEM,
        bundle=BUNDLE,
        instruction=INSTRUCTION,
        output_model=FactsOutput,
        effort="high",
        max_tokens=16000,
    )

    (kwargs,) = client.messages.calls
    assert kwargs["system"][0]["cache_control"] == FIVE_MINUTES
    assert kwargs["messages"][0]["content"][0]["cache_control"] == FIVE_MINUTES
    assert result.usage.cache_ttl == "5m"


def test_qa_usage_carries_the_cache_write_split_and_is_priced_per_ttl(no_fallback_settings: Settings) -> None:
    usage = {
        "input_tokens": 500,
        "output_tokens": 1000,
        "cache_creation_input_tokens": 12_000,
        "cache_read_input_tokens": 0,
        "cache_creation": {"ephemeral_5m_input_tokens": 2_000, "ephemeral_1h_input_tokens": 10_000},
    }
    client = FakeClient([make_message(text="Válasz.", usage=usage)])
    answer = ask(AnthropicProvider(no_fallback_settings, client=client))

    assert answer.usage.cache_creation_input_tokens == 12_000
    assert answer.usage.cache_creation_5m_input_tokens == 2_000
    assert answer.usage.cache_creation_1h_input_tokens == 10_000
    # Opus 5.5: 500*4 + 1000*20 + 2000*5 + 10000*8 = 2000 + 20000 + 10000 + 80000
    assert pricing.cost(answer.usage) == Decimal("0.112000")


def test_qa_usage_without_split_is_priced_at_the_requested_ttl(no_fallback_settings: Settings) -> None:
    usage = {
        "input_tokens": 0,
        "output_tokens": 0,
        "cache_creation_input_tokens": 1_000_000,
        "cache_read_input_tokens": 0,
    }
    client = FakeClient([make_message(text="Válasz.", usage=usage)])
    answer = ask(AnthropicProvider(no_fallback_settings, client=client))

    assert answer.usage.cache_creation_5m_input_tokens is None
    assert answer.usage.cache_creation_1h_input_tokens is None
    assert pricing.cost(answer.usage) == Decimal("8.000000")  # the 1-hour write price of Opus 5.5


def test_wire_format_of_the_one_hour_qa_cache(fallback_settings: Settings) -> None:
    body = wire_body(
        [{"type": "text", "text": "Válasz."}],
        {
            "input_tokens": 600,
            "output_tokens": 300,
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 0,
            "iterations": [
                {
                    "type": "message",
                    "model": "claude-opus-5-5",
                    "input_tokens": 300,
                    "output_tokens": 0,
                    "cache_creation_input_tokens": 20_000,
                    "cache_read_input_tokens": 0,
                    "cache_creation": {"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": 20_000},
                },
                {
                    "type": "fallback_message",
                    "model": "claude-opus-4-8",
                    "input_tokens": 300,
                    "output_tokens": 300,
                    "cache_creation_input_tokens": 20_000,
                    "cache_read_input_tokens": 0,
                    "cache_creation": {"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": 20_000},
                },
            ],
        },
        model="claude-opus-4-8",
    )
    wire = Wire(body)
    answer = ask(AnthropicProvider(fallback_settings, client=wire.client()))

    sent = wire.last_json()
    assert sent["system"][0]["cache_control"] == ONE_HOUR
    assert sent["messages"][0]["content"][-2]["cache_control"] == ONE_HOUR
    assert_valid_ttl_order(sent)
    # The 1-hour TTL needs no beta of its own: only the fallback beta is sent.
    assert wire.requests[0].headers["anthropic-beta"] == FALLBACK_BETA
    usage = answer.usage
    assert usage.cache_creation_input_tokens == 40_000  # both attempts
    assert usage.cache_creation_1h_input_tokens == 40_000
    assert [i.cache_creation_1h_input_tokens for i in usage.iterations] == [20_000, 20_000]
    # No fallback block names the declined attempt's category: its outcome stays unknown and it is charged.
    assert [i.stop_reason for i in usage.iterations] == [None, "end_turn"]
    # Opus 5.5: 300*4 + 20000*8 = 161200; Opus 4.8: 300*5 + 300*25 + 20000*10 = 209000
    assert pricing.cost(usage) == Decimal("0.370200")


def test_wire_format_of_qa_without_fallback_sends_no_beta_header(no_fallback_settings: Settings) -> None:
    wire = Wire(
        wire_body(
            [{"type": "text", "text": "Válasz."}],
            {
                "input_tokens": 1,
                "output_tokens": 1,
                "cache_creation_input_tokens": 0,
                "cache_read_input_tokens": 0,
            },
        )
    )
    ask(AnthropicProvider(no_fallback_settings, client=wire.client()))
    assert "anthropic-beta" not in wire.requests[0].headers
    assert cache_ttls(wire.last_json()) == ["1h", "1h"]


def test_citation_refusal(no_fallback_settings: Settings) -> None:
    response = make_message(
        content=[], stop_reason="refusal", stop_details={"type": "refusal", "category": "bio"}
    )
    provider = AnthropicProvider(no_fallback_settings, client=FakeClient([response]))
    with pytest.raises(AIRefusalError):
        provider.answer_with_citations(
            purpose="qa", system=SYSTEM, documents=DOCUMENTS, question="?", effort="medium"
        )


# --------------------------------------------------------------------------- vision OCR
def test_transcribe_page_image(no_fallback_settings: Settings) -> None:
    client = FakeClient([make_message(text="  1. oldal szövege  ")])
    provider = AnthropicProvider(no_fallback_settings, client=client)

    text, usage = provider.transcribe_page_image(png_bytes=PNG, language_hint="hun+eng", effort="low")

    assert text == "1. oldal szövege"
    assert usage.output_tokens == 800
    (kwargs,) = client.messages.calls
    image, prompt = kwargs["messages"][0]["content"]
    assert image["type"] == "image"
    assert image["source"]["media_type"] == "image/png"
    assert base64.standard_b64decode(image["source"]["data"]) == PNG
    assert prompt == {"type": "text", "text": load_prompt("ocr_transcribe").render(language_hint="hun+eng")}
    assert "hun+eng" in prompt["text"]
    assert kwargs["output_config"] == {"effort": "low"}
    assert "system" not in kwargs and "temperature" not in kwargs


def test_transcribe_empty_page_marker(no_fallback_settings: Settings) -> None:
    provider = AnthropicProvider(
        no_fallback_settings, client=FakeClient([make_message(text=OCR_EMPTY_PAGE_MARKER)])
    )
    assert provider.transcribe_page_image(png_bytes=PNG, language_hint="hun", effort="low")[0] == ""


def test_transcribe_rejects_non_png_and_oversized_images(no_fallback_settings: Settings) -> None:
    provider = AnthropicProvider(no_fallback_settings, client=FakeClient([]))
    with pytest.raises(AIRequestError):
        provider.transcribe_page_image(png_bytes=b"%PDF-1.7", language_hint="hun", effort="low")
    with pytest.raises(AIRequestError):
        provider.transcribe_page_image(
            png_bytes=PNG + b"\x00" * (6 * 1024 * 1024), language_hint="hun", effort="low"
        )


def test_transcribe_truncation(no_fallback_settings: Settings) -> None:
    provider = AnthropicProvider(
        no_fallback_settings, client=FakeClient([make_message(text="félbe", stop_reason="max_tokens")])
    )
    with pytest.raises(AITruncatedError):
        provider.transcribe_page_image(png_bytes=PNG, language_hint="hun", effort="low")


def test_transcribe_effort_is_passed_through_and_validated(no_fallback_settings: Settings) -> None:
    client = FakeClient([make_message(text="1. oldal")])
    provider = AnthropicProvider(no_fallback_settings, client=client)
    provider.transcribe_page_image(png_bytes=PNG, language_hint="hun+eng", effort="medium")
    assert client.messages.calls[0]["output_config"] == {"effort": "medium"}
    with pytest.raises(ValueError, match="effort"):
        provider.transcribe_page_image(png_bytes=PNG, language_hint="hun+eng", effort="extreme")


# --------------------------------------------------------------------------- real SDK on a mock transport
class Wire:
    """Captures requests made by a real ``anthropic.Anthropic`` client and replays canned responses."""

    def __init__(self, body: dict[str, Any], status: int = 200) -> None:
        self.body = body
        self.status = status
        self.requests: list[httpx2.Request] = []

    def handler(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        return httpx2.Response(self.status, json=self.body, headers={"request-id": "req_wire_1"})

    def client(self) -> anthropic.Anthropic:
        return anthropic.Anthropic(
            api_key=API_KEY,
            max_retries=0,
            http_client=httpx2.Client(transport=httpx2.MockTransport(self.handler)),
        )

    def last_json(self) -> dict[str, Any]:
        return json.loads(self.requests[-1].content)


def wire_body(
    content: list[dict[str, Any]], usage: dict[str, Any], *, model: str = "claude-opus-5-5"
) -> dict:
    return {
        "id": "msg_wire",
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": content,
        "stop_reason": "end_turn",
        "stop_sequence": None,
        "usage": usage,
    }


def test_wire_format_with_server_side_fallback(fallback_settings: Settings) -> None:
    body = wire_body(
        [
            {
                "type": "fallback",
                "from": {"model": "claude-opus-5-5"},
                "to": {"model": "claude-opus-4-8"},
                "trigger": {"type": "refusal", "category": "cyber"},
            },
            {"type": "text", "text": json.dumps(FACTS_JSON, ensure_ascii=False)},
        ],
        {
            "input_tokens": 3000,
            "output_tokens": 900,
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 0,
            "iterations": [
                {
                    "type": "message",
                    "model": "claude-opus-5-5",
                    "input_tokens": 3000,
                    "output_tokens": 0,
                    "cache_creation_input_tokens": 0,
                    "cache_read_input_tokens": 0,
                },
                {
                    "type": "fallback_message",
                    "model": "claude-opus-4-8",
                    "input_tokens": 3000,
                    "output_tokens": 900,
                    "cache_creation_input_tokens": 0,
                    "cache_read_input_tokens": 0,
                },
            ],
        },
        model="claude-opus-4-8",
    )
    wire = Wire(body)
    provider = AnthropicProvider(fallback_settings, client=wire.client())

    result = structured(provider)

    request = wire.requests[0]
    assert request.url.path == "/v1/messages"
    assert "server-side-fallback-2026-07-01" in request.headers["anthropic-beta"]
    sent = wire.last_json()
    assert sent["fallbacks"] == "default"
    assert sent["output_config"]["effort"] == "high"
    assert sent["output_config"]["format"]["type"] == "json_schema"
    assert sent["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert sent["messages"][0]["content"][0]["cache_control"] == {"type": "ephemeral"}
    for forbidden in ("temperature", "top_p", "top_k", "thinking", "tools"):
        assert forbidden not in sent

    assert result.output.case_summary == FACTS_JSON["case_summary"]
    usage = result.usage
    assert usage.request_id == "req_wire_1"
    assert usage.model == "claude-opus-4-8"
    assert (usage.input_tokens, usage.output_tokens) == (6000, 900)  # both attempts
    assert [i.model for i in usage.iterations] == ["claude-opus-5-5", "claude-opus-4-8"]
    assert [(i.stop_reason, i.refusal_category) for i in usage.iterations] == [
        ("refusal", "cyber"),
        ("end_turn", None),
    ]
    # FU-7: the declined Opus 5.5 attempt (category cyber, no output) is not billed by Anthropic, so it costs
    # 0 (before FU-7 it was counted at 3000*4 = 12000); Opus 4.8: 3000*5 + 900*25 = 15000 + 22500
    assert pricing.cost(usage) == Decimal("0.037500")


def test_wire_format_without_fallback(no_fallback_settings: Settings) -> None:
    wire = Wire(
        wire_body(
            [{"type": "text", "text": json.dumps(FACTS_JSON)}],
            {
                "input_tokens": 10,
                "output_tokens": 20,
                "cache_creation_input_tokens": 0,
                "cache_read_input_tokens": 30,
            },
        )
    )
    provider = AnthropicProvider(no_fallback_settings, client=wire.client())
    result = structured(provider)
    request = wire.requests[0]
    assert "server-side-fallback" not in request.headers.get("anthropic-beta", "")
    assert request.headers["x-api-key"] == API_KEY
    assert "fallbacks" not in wire.last_json()
    assert result.usage.cache_read_input_tokens == 30
    assert result.usage.iterations == []


def test_wire_http_error_is_mapped_with_request_id(
    no_fallback_settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    wire = Wire({"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}}, status=529)
    provider = AnthropicProvider(no_fallback_settings, client=wire.client())
    with caplog.at_level(logging.WARNING, logger="verdictum.ai"), pytest.raises(AIRetryableError) as excinfo:
        structured(provider)
    assert "529" in str(excinfo.value)
    assert any(getattr(r, "request_id", None) == "req_wire_1" for r in caplog.records)
    assert API_KEY not in caplog.text


# --------------------------------------------------------------------------- construction
def test_real_clients_are_configured_from_settings(make_settings: Callable[..., Settings]) -> None:
    provider = AnthropicProvider(make_settings(llm_provider="anthropic", anthropic_api_key=API_KEY))
    client = provider._client
    assert isinstance(client, anthropic.Anthropic)
    assert client.api_key == API_KEY
    assert client.max_retries == 3
    assert client.timeout == 600

    bedrock = AnthropicProvider(
        make_settings(llm_provider="bedrock", bedrock_region="eu-west-1"), platform="bedrock"
    )
    assert isinstance(bedrock._client, anthropic.AnthropicBedrockMantle)
    assert bedrock.fallbacks_enabled is False


def test_bedrock_client_errors_become_configuration_errors(
    make_settings: Callable[..., Settings], monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(**_: Any) -> None:
        raise ValueError("no region")

    monkeypatch.setattr(anthropic, "AnthropicBedrockMantle", broken)
    with pytest.raises(AIConfigurationError):
        AnthropicProvider(make_settings(llm_provider="bedrock"), platform="bedrock")


def test_unknown_platform_rejected(no_fallback_settings: Settings) -> None:
    with pytest.raises(AIConfigurationError):
        AnthropicProvider(no_fallback_settings, platform="vertex", client=FakeClient())  # type: ignore[arg-type]


def test_empty_system_or_question_is_rejected(no_fallback_settings: Settings) -> None:
    provider = AnthropicProvider(no_fallback_settings, client=FakeClient([]))
    with pytest.raises(ValueError, match="system"):
        provider.generate_structured(
            purpose="analysis.facts",
            system=" ",
            bundle=BUNDLE,
            instruction=INSTRUCTION,
            output_model=FactsOutput,
            effort="high",
            max_tokens=100,
        )
    with pytest.raises(ValueError, match="question"):
        provider.answer_with_citations(
            purpose="qa", system=SYSTEM, documents=DOCUMENTS, question="", effort="low"
        )
    assert client_calls(provider) == 0


def client_calls(provider: AnthropicProvider) -> int:
    client = provider._client
    return len(client.messages.calls) + len(client.beta.messages.calls)


def test_map_sdk_error_edge_cases() -> None:
    already = AIRetryableError("x")
    assert map_sdk_error(already) is already
    response = httpx2.Response(200, request=httpx2.Request("POST", "https://x"))
    assert isinstance(map_sdk_error(anthropic.APIResponseValidationError(response, None)), AIRequestError)
    assert isinstance(map_sdk_error(anthropic.AnthropicError("generic")), AIRequestError)
    assert isinstance(map_sdk_error(RuntimeError("other")), AIRequestError)


# --------------------------------------------------------------------------- legal profiles (design D6, D14)
def _schema_hash(schema: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(schema, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def _descriptions(node: Any) -> list[str]:
    if isinstance(node, dict):
        found = [node["description"]] if isinstance(node.get("description"), str) else []
        return found + [
            d for key, value in node.items() if key != "description" for d in _descriptions(value)
        ]
    if isinstance(node, list):
        return [d for value in node for d in _descriptions(value)]
    return []


@pytest.mark.parametrize("output_model", [FactsOutput, IssuesOutput, EvidenceOutput, DraftSectionOutput])
def test_hungarian_profile_sends_the_unchanged_schema(
    no_fallback_settings: Settings, output_model: type
) -> None:
    payload = json.dumps(FACTS_JSON if output_model is FactsOutput else {})
    client = FakeClient([make_message(text=payload), make_message(text=payload)])
    provider = AnthropicProvider(no_fallback_settings, client=client)
    for kwargs in ({}, {"legal_profile": "hu"}):
        with contextlib.suppress(AIRequestError):  # only FACTS_JSON validates; the request matters here
            provider.generate_structured(
                purpose="analysis.facts",
                system=SYSTEM,
                bundle=BUNDLE,
                instruction=INSTRUCTION,
                output_model=output_model,
                effort="high",
                max_tokens=16000,
                **kwargs,
            )
    expected = _schema_hash(anthropic.transform_schema(output_model))
    assert [_schema_hash(c["output_config"]["format"]["schema"]) for c in client.messages.calls] == [
        expected
    ] * 2


def test_india_profile_sends_the_india_descriptions(no_fallback_settings: Settings) -> None:
    client = FakeClient([make_message(text=json.dumps(FACTS_JSON))])
    provider = AnthropicProvider(no_fallback_settings, client=client)
    result = provider.generate_structured(
        purpose="analysis.facts",
        system=load_prompt("system_legal_analyst_in").text,
        bundle=BUNDLE,
        instruction="Task: establish the factual picture of this case.",
        output_model=FactsOutput,
        effort="high",
        max_tokens=16000,
        legal_profile="in",
    )
    assert result.output.case_summary == FACTS_JSON["case_summary"]  # validation is the same single model
    schema = client.messages.calls[0]["output_config"]["format"]["schema"]
    expected = apply_description_overrides(anthropic.transform_schema(FactsOutput), IN_DESCRIPTION_OVERRIDES)
    assert schema == expected and schema != anthropic.transform_schema(FactsOutput)
    assert schema["description"] == IN_DESCRIPTION_OVERRIDES["FactsOutput"][OBJECT_DESCRIPTION]
    assert schema["$defs"]["Amount"]["properties"]["currency"]["description"].startswith("ISO currency code")
    for description in _descriptions(schema):
        assert "Hungarian" not in description and "HUF" not in description and "tényállás" not in description


def test_india_draft_schema_asks_for_missing_markers(no_fallback_settings: Settings) -> None:
    output = {
        "paragraphs": [
            {
                "text": "पत्ता: [[अनुपलब्ध: पत्ता]]",
                "sources": [],
                "needs_review": False,
                "review_note": None,
            }
        ],
        "missing_information": ["पत्ता"],
    }
    client = FakeClient([make_message(text=json.dumps(output, ensure_ascii=False))])
    provider = AnthropicProvider(no_fallback_settings, client=client)
    result = provider.generate_structured(
        purpose="draft.generate",
        system=SYSTEM,
        bundle=BUNDLE,
        instruction=INSTRUCTION,
        output_model=DraftSectionOutput,
        effort="high",
        max_tokens=16000,
        legal_profile="in",
    )
    assert result.output.paragraphs[0].needs_review is True  # a Devanagari keyword is a marker too
    schema = client.messages.calls[0]["output_config"]["format"]["schema"]
    text = schema["$defs"]["DraftParagraph"]["properties"]["text"]["description"]
    assert "[[MISSING: short description]]" in text and "HIÁNYZÓ" not in text


@pytest.mark.parametrize("content_language", ["hi", "mr", "en"])
def test_transcribe_uses_the_generic_prompt_for_other_languages(
    no_fallback_settings: Settings, content_language: str
) -> None:
    hint = VISION_LANGUAGE_HINTS[content_language]
    assert hint is not None
    page = "चेक संख्या ००४५१२ दिनांक १४.०८.२०२६ को वापस आया।"
    client = FakeClient([make_message(text=f"  {page}  ")])
    provider = AnthropicProvider(no_fallback_settings, client=client)
    text, _ = provider.transcribe_page_image(
        png_bytes=PNG, language_hint=hint, effort="low", content_language=content_language
    )
    assert text == page  # Devanagari digits and the danda come back exactly as the model wrote them
    prompt = client.messages.calls[0]["messages"][0]["content"][1]["text"]
    assert prompt == load_prompt("ocr_transcribe_generic").render(language_hint=hint)
    assert hint in prompt and "[blank page]" in prompt and "Devanagari" in prompt
    assert "[olvashatatlan]" not in prompt and "[üres oldal]" not in prompt


def test_transcribe_generic_prompt_falls_back_to_the_language_table(no_fallback_settings: Settings) -> None:
    client = FakeClient([make_message(text="x")])
    provider = AnthropicProvider(no_fallback_settings, client=client)
    provider.transcribe_page_image(png_bytes=PNG, language_hint="", effort="low", content_language="mr")
    prompt = client.messages.calls[0]["messages"][0]["content"][1]["text"]
    assert "Marathi (Devanagari script), possibly with Hindi and English" in prompt


@pytest.mark.parametrize("content_language", ["hu", "xx"])
def test_hungarian_transcription_is_unchanged(no_fallback_settings: Settings, content_language: str) -> None:
    client = FakeClient([make_message(text="1. oldal")])
    provider = AnthropicProvider(no_fallback_settings, client=client)
    provider.transcribe_page_image(
        png_bytes=PNG, language_hint="hun+eng", effort="low", content_language=content_language
    )
    prompt = client.messages.calls[0]["messages"][0]["content"][1]["text"]
    assert prompt == load_prompt("ocr_transcribe").render(language_hint="hun+eng")


@pytest.mark.parametrize("content_language", ["hu", "en", "hi", "mr"])
@pytest.mark.parametrize("marker", sorted(OCR_EMPTY_PAGE_MARKERS))
def test_both_blank_page_markers_become_empty_text(
    no_fallback_settings: Settings, content_language: str, marker: str
) -> None:
    assert {OCR_EMPTY_PAGE_MARKER, "[blank page]"} == OCR_EMPTY_PAGE_MARKERS
    provider = AnthropicProvider(no_fallback_settings, client=FakeClient([make_message(text=f" {marker} ")]))
    text, _ = provider.transcribe_page_image(
        png_bytes=PNG, language_hint="hun+eng", effort="low", content_language=content_language
    )
    assert text == ""


def test_only_the_exact_blank_page_answer_is_dropped(no_fallback_settings: Settings) -> None:
    provider = AnthropicProvider(
        no_fallback_settings, client=FakeClient([make_message(text="पृष्ठ 2 [blank page] [illegible]")])
    )
    text, _ = provider.transcribe_page_image(
        png_bytes=PNG, language_hint="Hindi", effort="low", content_language="hi"
    )
    assert text == "पृष्ठ 2 [blank page] [illegible]"


def test_ocr_prompt_helper() -> None:
    assert ocr_prompt("hu", "") == load_prompt("ocr_transcribe").render(language_hint="hun")
    assert ocr_prompt("hi", "") == load_prompt("ocr_transcribe_generic").render(
        language_hint="Hindi (Devanagari script), with some English"
    )


# --------------------------------------------------------------------------- streaming (FU-4)
def test_the_streaming_threshold_is_the_sdks_own_rule() -> None:
    # A client with the SDK's default timeout runs the SDK's own check; Verdictum's client sets its timeout,
    # so the provider applies the same rule itself.
    client = anthropic.Anthropic(api_key=API_KEY)
    client._calculate_nonstreaming_timeout(NON_STREAMING_MAX_TOKENS, None)
    with pytest.raises(ValueError, match="Streaming is required"):
        client._calculate_nonstreaming_timeout(NON_STREAMING_MAX_TOKENS + 1, None)


@pytest.mark.parametrize(
    ("max_tokens", "streamed"), [(16_000, False), (21_333, False), (21_334, True), (32_000, True)]
)
def test_requests_above_the_limit_are_streamed(
    no_fallback_settings: Settings, max_tokens: int, streamed: bool
) -> None:
    client = FakeClient([make_message(text=json.dumps(FACTS_JSON))])
    result = structured(AnthropicProvider(no_fallback_settings, client=client), max_tokens=max_tokens)
    assert (len(client.messages.stream_calls), len(client.messages.calls)) == (
        int(streamed),
        int(not streamed),
    )
    (kwargs,) = client.messages.stream_calls or client.messages.calls
    assert kwargs["max_tokens"] == max_tokens
    assert result.output.case_summary == FACTS_JSON["case_summary"]
    assert client.beta.messages.calls == client.beta.messages.stream_calls == []


def test_a_streamed_request_is_the_same_request_with_the_same_usage(no_fallback_settings: Settings) -> None:
    plain_client = FakeClient([make_message(text=json.dumps(FACTS_JSON), request_id="req_plain")])
    stream_client = FakeClient([make_message(text=json.dumps(FACTS_JSON), request_id=None)])
    plain = structured(AnthropicProvider(no_fallback_settings, client=plain_client), max_tokens=21_333)
    streamed = structured(AnthropicProvider(no_fallback_settings, client=stream_client), max_tokens=21_334)

    sent_plain, sent_streamed = plain_client.messages.calls[0], stream_client.messages.stream_calls[0]
    assert {**sent_plain, "max_tokens": 0} == {**sent_streamed, "max_tokens": 0}
    assert stream_client.last_stream is not None and stream_client.last_stream.closed
    assert streamed.usage.request_id == "req_stream_1"  # from the stream, as the SDK reports it
    for field in ("model", "input_tokens", "output_tokens", "cache_creation_input_tokens", "stop_reason"):
        assert getattr(streamed.usage, field) == getattr(plain.usage, field)
    assert pricing.cost(streamed.usage) == pricing.cost(plain.usage)


def test_streamed_requests_keep_the_fallback_beta(fallback_settings: Settings) -> None:
    beta = FakeMessages([make_message(text=json.dumps(FACTS_JSON))])
    client = FakeClient(beta_messages=beta)
    structured(AnthropicProvider(fallback_settings, client=client), max_tokens=32_000)
    assert client.messages.calls == client.messages.stream_calls == beta.calls == []
    (kwargs,) = beta.stream_calls
    assert kwargs["betas"] == [FALLBACK_BETA] and kwargs["fallbacks"] == "default"
    assert kwargs["max_tokens"] == 32_000


def test_streamed_requests_on_bedrock_and_for_haiku_have_no_fallback(
    make_settings: Callable[..., Settings], fallback_settings: Settings
) -> None:
    bedrock = make_settings(llm_provider="bedrock", ai_fallbacks=True)
    client = FakeClient([make_message(text=json.dumps(FACTS_JSON), model="anthropic.claude-opus-5-5")])
    structured(AnthropicProvider(bedrock, platform="bedrock", client=client), max_tokens=32_000)
    (kwargs,) = client.messages.stream_calls
    assert kwargs["model"] == "anthropic.claude-opus-5-5"
    assert "fallbacks" not in kwargs and "betas" not in kwargs

    haiku = FakeClient([make_message(text=json.dumps(FACTS_JSON), model="claude-haiku-5-5")])
    structured(
        AnthropicProvider(fallback_settings, client=haiku, model="claude-haiku-5-5"), max_tokens=32_000
    )
    (kwargs,) = haiku.messages.stream_calls
    assert "fallbacks" not in kwargs and "betas" not in kwargs and haiku.beta.messages.stream_calls == []


def test_streamed_refusal_and_truncation_are_detected_before_the_content(
    no_fallback_settings: Settings,
) -> None:
    refused = make_message(
        text='{"case_summary": "partial',
        stop_reason="refusal",
        stop_details={"type": "refusal", "category": "bio", "explanation": None},
    )
    truncated = make_message(text='{"case_summary": "cut', stop_reason="max_tokens")
    provider = AnthropicProvider(no_fallback_settings, client=FakeClient([refused, truncated]))
    with pytest.raises(AIRefusalError) as refusal:
        structured(provider, max_tokens=32_000)
    assert refusal.value.category == "bio"
    assert refusal.value.usage is not None and refusal.value.usage.refusal_category == "bio"
    with pytest.raises(AITruncatedError) as cut:
        structured(provider, max_tokens=32_000)
    assert cut.value.usage is not None and cut.value.usage.output_tokens == 800  # still costed


def test_qa_and_vision_ocr_use_their_own_output_cap(make_settings: Callable[..., Settings]) -> None:
    settings = make_settings(
        llm_provider="anthropic",
        ai_fallbacks=False,
        anthropic_api_key=API_KEY,
        ai_max_output_tokens=4_000,
        ai_max_output_tokens_qa=30_000,
    )
    client = FakeClient([make_message(text="Válasz."), make_message(text="1. oldal")])
    provider = AnthropicProvider(settings, client=client)
    ask(provider)
    provider.transcribe_page_image(png_bytes=PNG, language_hint="hun+eng", effort="low")
    (qa_call,) = client.messages.stream_calls  # 30,000 is above the limit: streamed
    (ocr_call,) = client.messages.calls  # no OCR cap of its own: the global 4,000
    assert (qa_call["max_tokens"], ocr_call["max_tokens"]) == (30_000, 4_000)


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (lambda: stream_error_event("overloaded_error"), AIRetryableError),
        (lambda: stream_error_event("api_error"), AIRetryableError),
        (lambda: stream_error_event("invalid_request_error"), AIRequestError),
        (lambda: httpx2.RemoteProtocolError("peer closed connection"), AIRetryableError),
        (lambda: httpx2.ReadTimeout("timed out"), AIRetryableError),
    ],
)
def test_failures_during_a_stream_are_mapped(
    no_fallback_settings: Settings, error: Callable[[], Exception], expected: type
) -> None:
    provider = AnthropicProvider(no_fallback_settings, client=FakeClient([error()]))
    with pytest.raises(expected) as excinfo:
        structured(provider, max_tokens=32_000)
    assert excinfo.value.usage is None  # no answer came back: nothing is charged


# --------------------------------------------------------------------------- refusal outcomes (FU-7)
def fallback_block(category: str | None, to_model: str = "claude-opus-4-8") -> dict[str, Any]:
    return {
        "type": "fallback",
        "from": {"model": "claude-opus-5-5"},
        "to": {"model": to_model},
        "trigger": {"type": "refusal", "category": category},
    }


def iteration(kind: str, model: str, output_tokens: int) -> dict[str, Any]:
    return {
        "type": kind,
        "model": model,
        "input_tokens": 1_000_000,
        "output_tokens": output_tokens,
        "cache_creation_input_tokens": 0,
        "cache_read_input_tokens": 0,
    }


@pytest.mark.parametrize(
    ("category", "expected_cost"),
    [
        ("bio", Decimal("34")),
        ("frontier_llm", Decimal("34")),
        ("reasoning_extraction", Decimal("34")),
        ("cyber", Decimal("30")),
        ("general_harms", Decimal("30")),
        (None, Decimal("30")),
    ],
)
def test_a_declined_attempt_before_a_fallback_is_charged_by_its_category(
    fallback_settings: Settings, category: str | None, expected_cost: Decimal
) -> None:
    response = make_message(
        content=[fallback_block(category), {"type": "text", "text": json.dumps(FACTS_JSON)}],
        model="claude-opus-4-8",
        beta=True,
        usage={
            "input_tokens": 1_000_000,
            "output_tokens": 1_000_000,
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 0,
            "iterations": [
                iteration("message", "claude-opus-5-5", 0),
                iteration("fallback_message", "claude-opus-4-8", 1_000_000),
            ],
        },
    )
    beta = FakeMessages([response])
    result = structured(AnthropicProvider(fallback_settings, client=FakeClient(beta_messages=beta)))
    first, second = result.usage.iterations
    assert (first.stop_reason, first.refusal_category) == ("refusal", category)
    assert (second.stop_reason, second.refusal_category) == ("end_turn", None)
    # Opus 5.5 declined (4 when billed); the fallback attempt costs Opus 4.8's own price, 5 + 25.
    assert pricing.cost(result.usage) == expected_cost


def test_when_every_attempt_declines_the_last_one_has_the_responses_category(
    fallback_settings: Settings,
) -> None:
    response = make_message(
        content=[fallback_block("cyber")],
        model="claude-opus-4-8",
        beta=True,
        stop_reason="refusal",
        stop_details={"type": "refusal", "category": "general_harms", "explanation": None},
        usage={
            "input_tokens": 1_000_000,
            "output_tokens": 0,
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 0,
            "iterations": [
                iteration("message", "claude-opus-5-5", 0),
                iteration("fallback_message", "claude-opus-4-8", 0),
            ],
        },
    )
    provider = AnthropicProvider(fallback_settings, client=FakeClient(beta_messages=FakeMessages([response])))
    with pytest.raises(AIRefusalError) as excinfo:
        structured(provider)
    usage = excinfo.value.usage
    assert usage is not None and excinfo.value.category == usage.refusal_category == "general_harms"
    assert [(i.stop_reason, i.refusal_category) for i in usage.iterations] == [
        ("refusal", "cyber"),
        ("refusal", "general_harms"),
    ]
    assert pricing.cost(usage) == 0  # neither category is billed before output


def test_attempts_without_matching_fallback_blocks_keep_an_unknown_outcome(
    fallback_settings: Settings,
) -> None:
    response = make_message(
        text=json.dumps(FACTS_JSON),  # no fallback block: the declined attempt cannot be matched
        model="claude-opus-4-8",
        beta=True,
        usage={
            "input_tokens": 1_000_000,
            "output_tokens": 1_000_000,
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 0,
            "iterations": [
                iteration("message", "claude-opus-5-5", 0),
                iteration("fallback_message", "claude-opus-4-8", 1_000_000),
            ],
        },
    )
    beta = FakeMessages([response])
    result = structured(AnthropicProvider(fallback_settings, client=FakeClient(beta_messages=beta)))
    assert [i.stop_reason for i in result.usage.iterations] == [None, "end_turn"]
    assert pricing.cost(result.usage) == Decimal("34")  # charged at its tokens: the safe side


@pytest.mark.parametrize(("category", "expected_cost"), [("cyber", Decimal("0")), ("bio", Decimal("4"))])
def test_a_refusal_without_fallback_is_charged_by_its_category(
    no_fallback_settings: Settings, category: str, expected_cost: Decimal
) -> None:
    response = make_message(
        content=[],
        stop_reason="refusal",
        stop_details={"type": "refusal", "category": category, "explanation": None},
        usage={
            "input_tokens": 1_000_000,
            "output_tokens": 0,
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 0,
        },
    )
    provider = AnthropicProvider(no_fallback_settings, client=FakeClient([response]))
    with pytest.raises(AIRefusalError) as excinfo:
        structured(provider)
    assert excinfo.value.usage is not None
    assert pricing.cost(excinfo.value.usage) == expected_cost


# --------------------------------------------------------------------------- real SDK streaming (FU-4)
class StreamWire:
    """A real ``anthropic.Anthropic`` whose requests get a canned server-sent event stream."""

    def __init__(self, events: list[dict[str, Any]]) -> None:
        self.events = events
        self.requests: list[httpx2.Request] = []

    def handler(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        body = "".join(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n" for event in self.events)
        return httpx2.Response(
            200,
            content=body.encode("utf-8"),
            headers={"request-id": "req_stream_wire", "content-type": "text/event-stream"},
        )

    def client(self) -> anthropic.Anthropic:
        return anthropic.Anthropic(
            api_key=API_KEY,
            max_retries=0,
            http_client=httpx2.Client(transport=httpx2.MockTransport(self.handler)),
        )

    def last_json(self) -> dict[str, Any]:
        return json.loads(self.requests[-1].content)


def sse_message(
    blocks: list[dict[str, Any]],
    *,
    model: str = "claude-opus-5-5",
    stop_reason: str = "end_turn",
    stop_details: dict[str, Any] | None = None,
    usage: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = [
        {
            "type": "message_start",
            "message": {
                "id": "msg_stream",
                "type": "message",
                "role": "assistant",
                "model": model,
                "content": [],
                "stop_reason": None,
                "stop_sequence": None,
                "usage": {
                    "input_tokens": 3000,
                    "output_tokens": 1,
                    "cache_creation_input_tokens": 0,
                    "cache_read_input_tokens": 0,
                },
            },
        }
    ]
    for index, block in enumerate(blocks):
        text = block.get("text")
        start = {**block, "text": ""} if text is not None else block
        events.append({"type": "content_block_start", "index": index, "content_block": start})
        if text is not None:
            half = len(text) // 2
            for part in (text[:half], text[half:]):
                events.append(
                    {
                        "type": "content_block_delta",
                        "index": index,
                        "delta": {"type": "text_delta", "text": part},
                    }
                )
        events.append({"type": "content_block_stop", "index": index})
    events.append(
        {
            "type": "message_delta",
            "delta": {"stop_reason": stop_reason, "stop_sequence": None, "stop_details": stop_details},
            "usage": usage or {"output_tokens": 25_000},
        }
    )
    events.append({"type": "message_stop"})
    return events


def test_wire_streamed_request_without_fallback(no_fallback_settings: Settings) -> None:
    wire = StreamWire(sse_message([{"type": "text", "text": json.dumps(FACTS_JSON, ensure_ascii=False)}]))
    result = structured(AnthropicProvider(no_fallback_settings, client=wire.client()), max_tokens=32_000)

    sent = wire.last_json()
    assert sent["stream"] is True and sent["max_tokens"] == 32_000
    assert "fallbacks" not in sent and "server-side-fallback" not in wire.requests[0].headers.get(
        "anthropic-beta", ""
    )
    assert sent["output_config"]["format"]["type"] == "json_schema"
    assert result.output.case_summary == FACTS_JSON["case_summary"]
    usage = result.usage
    assert (usage.request_id, usage.stop_reason, usage.model) == (
        "req_stream_wire",
        "end_turn",
        "claude-opus-5-5",
    )
    assert (usage.input_tokens, usage.output_tokens) == (3000, 25_000)
    assert pricing.cost(usage) == Decimal("0.512000")  # 3000*4 + 25000*20


def test_wire_streamed_request_with_server_side_fallback(fallback_settings: Settings) -> None:
    events = sse_message(
        [fallback_block("cyber"), {"type": "text", "text": json.dumps(FACTS_JSON, ensure_ascii=False)}],
        model="claude-opus-4-8",  # a decline before any output: message_start names the fallback model
        usage={
            "input_tokens": 3000,
            "output_tokens": 900,
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 0,
            "iterations": [
                {**iteration("message", "claude-opus-5-5", 0), "input_tokens": 3000},
                {**iteration("fallback_message", "claude-opus-4-8", 900), "input_tokens": 3000},
            ],
        },
    )
    wire = StreamWire(events)
    result = structured(AnthropicProvider(fallback_settings, client=wire.client()), max_tokens=32_000)

    assert "server-side-fallback-2026-07-01" in wire.requests[0].headers["anthropic-beta"]
    sent = wire.last_json()
    assert sent["stream"] is True and sent["fallbacks"] == "default"
    assert result.output.case_summary == FACTS_JSON["case_summary"]
    usage = result.usage
    assert usage.model == "claude-opus-4-8" and usage.request_id == "req_stream_wire"
    assert [(i.model, i.stop_reason, i.refusal_category) for i in usage.iterations] == [
        ("claude-opus-5-5", "refusal", "cyber"),
        ("claude-opus-4-8", "end_turn", None),
    ]
    assert pricing.cost(usage) == Decimal("0.037500")  # as the non-streamed wire test: 3000*5 + 900*25


def test_wire_streamed_refusal(no_fallback_settings: Settings) -> None:
    wire = StreamWire(
        sse_message(
            [],
            stop_reason="refusal",
            stop_details={"type": "refusal", "category": "reasoning_extraction", "explanation": None},
            usage={"output_tokens": 0},
        )
    )
    with pytest.raises(AIRefusalError) as excinfo:
        structured(AnthropicProvider(no_fallback_settings, client=wire.client()), max_tokens=32_000)
    assert excinfo.value.category == "reasoning_extraction"
    assert excinfo.value.usage is not None
    assert pricing.cost(excinfo.value.usage) == Decimal("0.012000")  # a billed category: 3000*4


def test_wire_error_event_during_a_stream_is_retryable(
    no_fallback_settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    events = sse_message([{"type": "text", "text": '{"case_summary": "'}])[:3]
    events.append({"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}})
    wire = StreamWire(events)
    provider = AnthropicProvider(no_fallback_settings, client=wire.client())
    with caplog.at_level(logging.WARNING, logger="verdictum.ai"), pytest.raises(AIRetryableError) as excinfo:
        structured(provider, max_tokens=32_000)
    assert "overloaded_error" in str(excinfo.value)
    assert any(getattr(r, "streamed", None) is True for r in caplog.records)
    assert API_KEY not in caplog.text
