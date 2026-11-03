"""Message Batches at the provider level (follow-up FU-8): what the real ``anthropic`` SDK sends and how its
answers are read, the demo provider's simulated batches, Amazon Bedrock (no batches) and batch prices.

No paid call is made: ``BatchWire`` is a real ``anthropic.Anthropic`` on an ``httpx2.MockTransport`` that
answers the four batch endpoints (create, retrieve, results as JSON Lines, cancel) and the Messages endpoint
with canned bodies, and records every request, so the tests prove the request shape the SDK puts on the wire.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from decimal import Decimal
from typing import Any

import anthropic
import httpx2
import pytest

from verdictum.ai import batch as ai_batch
from verdictum.ai import pricing
from verdictum.ai.anthropic_provider import FALLBACK_BETA, NON_STREAMING_MAX_TOKENS, AnthropicProvider
from verdictum.ai.demo import DemoProvider
from verdictum.ai.provider import (
    AIBatchCanceledError,
    AIBatchExpiredError,
    AIBatchPollError,
    AIConfigurationError,
    AIRefusalError,
    AIRequestError,
    AIRetryableError,
    AITruncatedError,
    DemoContext,
    LLMUsage,
    Passage,
    UsageIteration,
    batch_provider,
)
from verdictum.ai.schemas.drafting import DraftSectionOutput
from verdictum.config import Settings

API_KEY = "sk-ant-test-BATCH-KEY-456"
BATCH_ID = "msgbatch_01TestBatch"
CUSTOM_ID = "draft-0123456789abcdef0123456789abcdef-2"
SYSTEM = "Rendszer prompt a jogi elemzéshez."
BUNDLE = (
    '<case_documents>\n<document ref="D1" filename="a.pdf" kind="pdf" pages="1">\n'
    "</document>\n</case_documents>"
)
INSTRUCTION = "Írd meg a tényállás szakaszt."
SECTION = {
    "paragraphs": [
        {
            "text": "A felek 2026. február 10-én vállalkozási szerződést kötöttek.",
            "sources": [{"ref": "S1", "quote": "vállalkozási szerződés jött létre"}],
            "needs_review": False,
            "review_note": None,
        }
    ],
    "missing_information": [],
}
USAGE = {
    "input_tokens": 1_000,
    "output_tokens": 2_000,
    "cache_creation_input_tokens": 40_000,
    "cache_read_input_tokens": 10_000,
}
# Claude Opus 5.5 at list prices, the cache written for 1 hour as batch requests ask for (no split in the
# response): 1000*4 + 2000*20 + 40000*8 + 10000*0.20 = 366,000 per million = $0.366; in a batch half of it.
DIRECT_COST = Decimal("0.366000")
BATCH_COST = Decimal("0.183000")
ONE_HOUR = {"type": "ephemeral", "ttl": "1h"}


def batch_json(status: str = "in_progress", **overrides: Any) -> dict[str, Any]:
    ended = status == "ended"
    body: dict[str, Any] = {
        "id": BATCH_ID,
        "type": "message_batch",
        "processing_status": status,
        "request_counts": {
            "processing": 0 if ended else 1,
            "succeeded": 1 if ended else 0,
            "errored": 0,
            "canceled": 0,
            "expired": 0,
        },
        "created_at": "2026-11-03T09:00:00Z",
        "expires_at": "2026-11-04T09:00:00Z",
        "ended_at": "2026-11-03T09:20:00Z" if ended else None,
        "cancel_initiated_at": None,
        "archived_at": None,
        "results_url": f"https://api.anthropic.com/v1/messages/batches/{BATCH_ID}/results" if ended else None,
    }
    body.update(overrides)
    return body


def message_json(
    text: str | None = None,
    *,
    stop_reason: str = "end_turn",
    stop_details: dict[str, Any] | None = None,
    usage: dict[str, Any] | None = None,
    model: str = "claude-opus-5-5",
) -> dict[str, Any]:
    return {
        "id": "msg_batch_1",
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": [
            {"type": "text", "text": json.dumps(SECTION, ensure_ascii=False) if text is None else text}
        ],
        "stop_reason": stop_reason,
        "stop_details": stop_details,
        "stop_sequence": None,
        "usage": usage or dict(USAGE),
    }


def succeeded(message: dict[str, Any], custom_id: str = CUSTOM_ID) -> dict[str, Any]:
    return {"custom_id": custom_id, "result": {"type": "succeeded", "message": message}}


class BatchWire:
    """A real ``anthropic.Anthropic`` whose transport answers the batch endpoints from ``routes``.

    ``routes`` maps ``(method, path suffix)`` to a response factory; unknown requests fail the test.
    """

    def __init__(self) -> None:
        self.requests: list[httpx2.Request] = []
        self.batch_status = "in_progress"
        self.results: list[dict[str, Any]] = []
        self.fail: dict[tuple[str, str], int] = {}  # (method, kind) -> HTTP status to answer instead
        self.raise_connect: set[tuple[str, str]] = set()
        self.message: dict[str, Any] = message_json()

    @staticmethod
    def _kind(request: httpx2.Request) -> str:
        path = request.url.path
        if path == "/v1/messages":
            return "messages"
        if path == "/v1/messages/batches":
            return "create"
        if path.endswith("/results"):
            return "results"
        if path.endswith("/cancel"):
            return "cancel"
        if path.startswith("/v1/messages/batches/"):
            return "retrieve"
        raise AssertionError(f"unexpected request {request.method} {path}")

    def handler(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        key = (request.method, self._kind(request))
        if key in self.raise_connect:
            raise httpx2.ConnectError("connection refused", request=request)
        if key in self.fail:
            status = self.fail[key]
            error_type = {404: "not_found_error", 429: "rate_limit_error", 400: "invalid_request_error"}.get(
                status, "api_error"
            )
            body = {"type": "error", "error": {"type": error_type, "message": "x"}}
            return httpx2.Response(status, json=body, headers={"request-id": "req_batch_err"})
        kind = key[1]
        if kind == "messages":
            return httpx2.Response(200, json=self.message, headers={"request-id": "req_direct"})
        if kind == "create":
            return httpx2.Response(200, json=batch_json("in_progress"))
        if kind == "retrieve":
            return httpx2.Response(200, json=batch_json(self.batch_status))
        if kind == "cancel":
            return httpx2.Response(
                200, json=batch_json("canceling", cancel_initiated_at="2026-11-03T09:05:00Z")
            )
        lines = "\n".join(json.dumps(item, ensure_ascii=False) for item in self.results)
        return httpx2.Response(
            200, content=lines.encode("utf-8"), headers={"content-type": "application/binary"}
        )

    def client(self) -> anthropic.Anthropic:
        return anthropic.Anthropic(
            api_key=API_KEY,
            max_retries=0,
            http_client=httpx2.Client(transport=httpx2.MockTransport(self.handler)),
        )

    def bodies(self, kind: str) -> list[dict[str, Any]]:
        return [json.loads(r.content) for r in self.requests if self._kind(r) == kind and r.content]

    def kinds(self) -> list[str]:
        return [self._kind(r) for r in self.requests]


@pytest.fixture(autouse=True)
def _reset_prices() -> Any:
    pricing.reset_prices()
    yield
    pricing.reset_prices()


@pytest.fixture
def api_settings(make_settings: Callable[..., Settings]) -> Settings:
    return make_settings(llm_provider="anthropic", ai_fallbacks=True, anthropic_api_key=API_KEY)


def provider_on(wire: BatchWire, settings: Settings, **kwargs: Any) -> AnthropicProvider:
    return AnthropicProvider(settings, client=wire.client(), **kwargs)


def submit(provider: Any, *, max_tokens: int = 16_000, effort: str = "high", **kwargs: Any) -> str:
    batch_id: str = provider.submit_structured_batch(
        custom_id=CUSTOM_ID,
        purpose="draft.generate",
        system=SYSTEM,
        bundle=BUNDLE,
        instruction=INSTRUCTION,
        output_model=DraftSectionOutput,
        effort=effort,
        max_tokens=max_tokens,
        **kwargs,
    )
    return batch_id


def collect(provider: Any, custom_id: str = CUSTOM_ID, batch_id: str = BATCH_ID) -> Any:
    return provider.structured_batch_result(
        batch_id=batch_id, custom_id=custom_id, purpose="draft.generate", output_model=DraftSectionOutput
    )


# --------------------------------------------------------------------------- the request on the wire
def test_a_batch_request_is_the_direct_request_without_the_fallback(api_settings: Settings) -> None:
    """The batch carries exactly the parameters of a direct structured call, minus the server-side fallback
    (and its beta), which batches do not have, and with the 1-hour cache on both breakpoints (the sections of
    a batch draft are usually more than 5 minutes apart); nothing is streamed."""
    direct = BatchWire()
    provider_on(direct, api_settings).generate_structured(
        purpose="draft.generate",
        system=SYSTEM,
        bundle=BUNDLE,
        instruction=INSTRUCTION,
        output_model=DraftSectionOutput,
        effort="high",
        max_tokens=16_000,
    )
    [direct_body] = direct.bodies("messages")
    assert direct_body["fallbacks"] == "default"  # the direct call of Opus 5.5 has the fallback
    assert direct.requests[0].headers["anthropic-beta"] == FALLBACK_BETA

    wire = BatchWire()
    assert submit(provider_on(wire, api_settings)) == BATCH_ID
    [body] = wire.bodies("create")
    assert list(body) == ["requests"]
    [request] = body["requests"]
    assert set(request) == {"custom_id", "params"}
    assert request["custom_id"] == CUSTOM_ID
    params = request["params"]
    assert direct_body["system"][0]["cache_control"] == {"type": "ephemeral"}  # direct: 5 minutes
    assert direct_body["messages"][0]["content"][0]["cache_control"] == {"type": "ephemeral"}
    expected = {k: v for k, v in direct_body.items() if k != "fallbacks"}
    expected["system"][0]["cache_control"] = ONE_HOUR
    expected["messages"][0]["content"][0]["cache_control"] = ONE_HOUR
    assert params == expected
    for absent in ("fallbacks", "stream", "betas", "speed", "temperature", "thinking"):
        assert absent not in params
    assert params["output_config"]["effort"] == "high"
    assert params["output_config"]["format"]["type"] == "json_schema"
    assert "anthropic-beta" not in wire.requests[0].headers  # the 1-hour cache needs no beta either
    assert wire.requests[0].url.path == "/v1/messages/batches"


def test_a_large_output_cap_is_not_streamed_in_a_batch(api_settings: Settings) -> None:
    wire = BatchWire()
    submit(provider_on(wire, api_settings), max_tokens=NON_STREAMING_MAX_TOKENS + 10_000)
    [body] = wire.bodies("create")
    assert body["requests"][0]["params"]["max_tokens"] == NON_STREAMING_MAX_TOKENS + 10_000
    assert "stream" not in body["requests"][0]["params"]
    assert wire.kinds() == ["create"]


def test_haiku_batches_are_sent_the_same_way(api_settings: Settings) -> None:
    wire = BatchWire()
    submit(provider_on(wire, api_settings, model="claude-haiku-5-5"), effort="low")
    params = wire.bodies("create")[0]["requests"][0]["params"]
    assert (params["model"], params["output_config"]["effort"]) == ("claude-haiku-5-5", "low")
    assert "fallbacks" not in params


@pytest.mark.parametrize(("status", "expected"), [(429, AIRetryableError), (400, AIRequestError)])
def test_a_refused_submission_is_mapped_like_a_direct_call(
    api_settings: Settings, status: int, expected: type
) -> None:
    wire = BatchWire()
    wire.fail[("POST", "create")] = status
    with pytest.raises(expected):
        submit(provider_on(wire, api_settings))


def test_the_custom_id_is_tied_to_the_draft_and_section() -> None:
    import uuid

    draft_id = uuid.UUID("0123456789abcdef0123456789abcdef")
    assert ai_batch.custom_id(draft_id, 2) == CUSTOM_ID
    assert len(ai_batch.custom_id(draft_id, 999)) <= 64


# --------------------------------------------------------------------------- checking a batch
@pytest.mark.parametrize(
    ("status", "state"), [("in_progress", "in_progress"), ("canceling", "in_progress"), ("ended", "ended")]
)
def test_batch_state(api_settings: Settings, status: str, state: str) -> None:
    wire = BatchWire()
    wire.batch_status = status
    assert provider_on(wire, api_settings).batch_state(BATCH_ID) == state
    assert wire.requests[0].method == "GET"
    assert wire.requests[0].url.path == f"/v1/messages/batches/{BATCH_ID}"


def test_a_batch_that_is_gone_counts_as_expired(api_settings: Settings) -> None:
    wire = BatchWire()
    wire.fail[("GET", "retrieve")] = 404
    with pytest.raises(AIBatchExpiredError):
        provider_on(wire, api_settings).batch_state(BATCH_ID)


@pytest.mark.parametrize("failure", ["status_500", "connection"])
def test_an_unreachable_batch_api_keeps_the_batch_pending(
    api_settings: Settings, failure: str, caplog: pytest.LogCaptureFixture
) -> None:
    wire = BatchWire()
    if failure == "connection":
        wire.raise_connect.add(("GET", "retrieve"))
    else:
        wire.fail[("GET", "retrieve")] = 500
    with pytest.raises(AIBatchPollError) as caught:
        provider_on(wire, api_settings).batch_state(BATCH_ID)
    assert isinstance(caught.value, AIRetryableError)
    assert API_KEY not in caplog.text


# --------------------------------------------------------------------------- results
def test_a_succeeded_result_is_read_like_a_direct_answer_at_half_price(api_settings: Settings) -> None:
    wire = BatchWire()
    wire.batch_status = "ended"
    other = message_json(json.dumps({"paragraphs": [], "missing_information": []}))
    wire.results = [succeeded(other, custom_id="draft-other-1"), succeeded(message_json())]
    result = collect(provider_on(wire, api_settings))
    assert result.output == DraftSectionOutput.model_validate(SECTION)
    usage = result.usage
    assert usage.batch is True
    assert (usage.provider, usage.model, usage.request_id) == ("anthropic", "claude-opus-5-5", BATCH_ID)
    assert (usage.input_tokens, usage.output_tokens) == (1_000, 2_000)
    assert (usage.cache_creation_input_tokens, usage.cache_read_input_tokens) == (40_000, 10_000)
    assert usage.cache_ttl == "1h"
    assert pricing.cost(replace(usage, batch=False)) == DIRECT_COST
    assert pricing.cost(usage) == BATCH_COST == DIRECT_COST / 2
    # results() reads the batch first, then its results_url; nothing is ever sent to /v1/messages
    assert wire.kinds() == ["retrieve", "results"]


def test_a_refusal_in_a_batch_has_no_fallback_and_is_priced_at_half(api_settings: Settings) -> None:
    wire = BatchWire()
    wire.batch_status = "ended"
    usage = {
        "input_tokens": 50_000,
        "output_tokens": 0,
        "cache_creation_input_tokens": 0,
        "cache_read_input_tokens": 0,
    }
    wire.results = [
        succeeded(
            message_json(
                "",
                stop_reason="refusal",
                stop_details={"type": "refusal", "category": "bio", "explanation": None},
                usage=usage,
            )
        )
    ]
    with pytest.raises(AIRefusalError) as caught:
        collect(provider_on(wire, api_settings))
    error = caught.value
    assert error.category == "bio"
    assert "no server-side fallback" in str(error)
    assert error.usage is not None and error.usage.batch is True
    assert pricing.cost(error.usage) == Decimal("0.100000")  # 50,000 x $4 / 2, a billed category


def test_a_truncated_batch_answer_raises_with_its_usage(api_settings: Settings) -> None:
    wire = BatchWire()
    wire.batch_status = "ended"
    wire.results = [succeeded(message_json('{"paragraphs": [', stop_reason="max_tokens"))]
    with pytest.raises(AITruncatedError) as caught:
        collect(provider_on(wire, api_settings))
    assert caught.value.usage is not None and caught.value.usage.batch is True


def test_unusable_batch_output_is_a_request_error_with_usage(api_settings: Settings) -> None:
    wire = BatchWire()
    wire.batch_status = "ended"
    wire.results = [succeeded(message_json("not json"))]
    with pytest.raises(AIRequestError) as caught:
        collect(provider_on(wire, api_settings))
    assert caught.value.usage is not None and caught.value.usage.batch is True


@pytest.mark.parametrize(
    ("error_type", "expected"),
    [
        ("invalid_request_error", AIRequestError),
        ("api_error", AIRetryableError),
        ("overloaded_error", AIRetryableError),
        ("authentication_error", AIConfigurationError),
        ("billing_error", AIConfigurationError),
    ],
)
def test_an_errored_request_is_mapped_by_its_error_type(
    api_settings: Settings, error_type: str, expected: type
) -> None:
    wire = BatchWire()
    wire.batch_status = "ended"
    wire.results = [
        {
            "custom_id": CUSTOM_ID,
            "result": {
                "type": "errored",
                "error": {"type": "error", "error": {"type": error_type, "message": "secret text"}},
            },
        }
    ]
    with pytest.raises(expected) as caught:
        collect(provider_on(wire, api_settings))
    assert type(caught.value) is expected  # never one of the batch-specific subclasses
    assert caught.value.usage is None  # an errored request is not billed
    assert "secret text" not in str(caught.value)


@pytest.mark.parametrize(
    ("kind", "expected"), [("expired", AIBatchExpiredError), ("canceled", AIBatchCanceledError)]
)
def test_expired_and_canceled_requests(api_settings: Settings, kind: str, expected: type) -> None:
    wire = BatchWire()
    wire.batch_status = "ended"
    wire.results = [{"custom_id": CUSTOM_ID, "result": {"type": kind}}]
    with pytest.raises(expected) as caught:
        collect(provider_on(wire, api_settings))
    assert caught.value.code == {"expired": "ai_batch_expired", "canceled": "ai_batch_canceled"}[kind]
    assert isinstance(caught.value, AIRetryableError) is (kind == "expired")  # only an expiry is retried


def test_a_result_without_this_request_is_a_request_error(api_settings: Settings) -> None:
    wire = BatchWire()
    wire.batch_status = "ended"
    wire.results = [succeeded(message_json(), custom_id="draft-someone-else-1")]
    with pytest.raises(AIRequestError):
        collect(provider_on(wire, api_settings))


def test_unreadable_results_keep_the_batch_pending(api_settings: Settings) -> None:
    wire = BatchWire()
    wire.batch_status = "ended"
    wire.fail[("GET", "results")] = 503
    with pytest.raises(AIBatchPollError):
        collect(provider_on(wire, api_settings))


def test_cancel_posts_to_the_cancel_endpoint_and_a_gone_batch_is_fine(api_settings: Settings) -> None:
    wire = BatchWire()
    provider = provider_on(wire, api_settings)
    provider.cancel_batch(BATCH_ID)
    assert (wire.requests[0].method, wire.requests[0].url.path) == (
        "POST",
        f"/v1/messages/batches/{BATCH_ID}/cancel",
    )
    wire.fail[("POST", "cancel")] = 404
    provider.cancel_batch(BATCH_ID)  # no error


# --------------------------------------------------------------------------- Bedrock and the demo provider
def test_bedrock_has_no_batches(make_settings: Callable[..., Settings]) -> None:
    settings = make_settings(llm_provider="bedrock")
    provider = AnthropicProvider(settings, platform="bedrock", client=object())
    assert provider.batch_supported is False
    assert batch_provider(provider) is None
    with pytest.raises(AIConfigurationError):
        submit(provider)
    assert ai_batch.unavailable_reason(settings) == "bedrock"
    assert ai_batch.drafting_in_batch(settings, True) is False


def test_the_deployment_switch_and_the_firm_setting(make_settings: Callable[..., Settings]) -> None:
    on = make_settings(llm_provider="anthropic")
    assert ai_batch.unavailable_reason(on) is None
    assert ai_batch.drafting_in_batch(on, True) is True
    assert ai_batch.drafting_in_batch(on, False) is False
    off = make_settings(llm_provider="anthropic", ai_batch_enabled=False)
    assert ai_batch.unavailable_reason(off) == "disabled_by_deployment"
    assert ai_batch.drafting_in_batch(off, True) is False
    assert ai_batch.unavailable_reason(make_settings()) is None  # the demo provider simulates batches


def _demo_hint() -> DemoContext:
    return DemoContext(
        passages=[
            Passage(
                ref="S1",
                document_ref="D1",
                filename="szerzodes.pdf",
                page_label="1. oldal",
                text=(
                    "Az Építő-Mester Kft. és a Lakóház Beruházó Zrt. között "
                    "vállalkozási szerződés jött létre."
                ),
            )
        ],
        case={"title": "Építő-Mester Kft. kontra Lakóház Zrt."},
        extras={
            "mode": "generate",
            "section": {"key": "tenyallas", "title": "Tényállás", "instructions": "A tényállás."},
            "template": {
                "name": "Fizetési felszólítás",
                "objective": None,
                "language": "hu",
                "is_starter": False,
            },
            "previous_sections": [],
            "analysis": {},
            "lawyer_instructions": "",
            "firm_name": "Kovács & Társai",
            "legal_profile": "hu",
            "output_language": "hu",
        },
    )


def test_the_demo_provider_simulates_a_batch_with_the_direct_output() -> None:
    demo = DemoProvider()
    assert batch_provider(demo) is demo
    direct = demo.generate_structured(
        purpose="draft.generate",
        system=SYSTEM,
        bundle=BUNDLE,
        instruction=INSTRUCTION,
        output_model=DraftSectionOutput,
        effort="high",
        max_tokens=16_000,
        demo_hint=_demo_hint(),
    )
    batch_id = submit(demo, demo_hint=_demo_hint())
    assert batch_id.startswith("demo_batch_")
    assert demo.batch_state(batch_id) == "ended"
    result = collect(demo, batch_id=batch_id)
    assert result.output == direct.output
    assert result.usage.batch is True and result.usage.request_id == batch_id
    assert pricing.cost(result.usage) == Decimal("0")  # the demo provider is free
    with pytest.raises(AIBatchExpiredError):  # collected once; an unknown id counts as expired
        demo.batch_state(batch_id)


def test_the_demo_provider_cancels_and_forgets() -> None:
    demo = DemoProvider()
    batch_id = submit(demo, demo_hint=_demo_hint())
    demo.cancel_batch(batch_id)
    with pytest.raises(AIBatchExpiredError):
        collect(demo, batch_id=batch_id)
    with pytest.raises(AIRequestError):  # a known batch, but not this request
        collect(demo, custom_id="draft-x-1", batch_id=submit(demo, demo_hint=_demo_hint()))


# --------------------------------------------------------------------------- prices
def _usage(**overrides: Any) -> LLMUsage:
    values: dict[str, Any] = {
        "provider": "anthropic",
        "model": "claude-opus-5-5",
        "input_tokens": 1_000,
        "output_tokens": 2_000,
        "cache_creation_input_tokens": 40_000,
        "cache_read_input_tokens": 10_000,
        "latency_ms": 1,
        "request_id": None,
        "stop_reason": "end_turn",
    }
    values.update(overrides)
    return LLMUsage(**values)


@pytest.mark.parametrize(
    "usage",
    [
        _usage(),
        _usage(cache_creation_5m_input_tokens=10_000, cache_creation_1h_input_tokens=30_000),
        _usage(model="claude-sonnet-5-5"),
        _usage(model="claude-haiku-5-5", input_tokens=120_000),  # the long-prompt tier, chosen as usual
        _usage(model="claude-haiku-5-5"),
        _usage(
            iterations=[
                UsageIteration("claude-opus-5-5", 500, 1_000, 20_000, 5_000, stop_reason="refusal"),
                UsageIteration("claude-opus-5", 500, 1_000, 20_000, 5_000, stop_reason="end_turn"),
            ]
        ),
        _usage(model="claude-unknown-9"),
    ],
)
def test_a_batch_call_costs_half_of_the_same_call(usage: LLMUsage) -> None:
    normal = pricing.cost(usage)
    batch = pricing.cost(replace(usage, batch=True))
    assert normal > 0
    assert batch == (normal * pricing.BATCH_PRICE_FACTOR).quantize(pricing.COST_QUANTUM)
    assert Decimal("0.5") == pricing.BATCH_PRICE_FACTOR


def test_opus_batch_list_prices_are_half_of_the_normal_ones() -> None:
    """Anthropic's batch page (2026-11-03): Claude Opus 5.5 batch input $2, batch output $10 per MTok."""
    one_million_in = _usage(
        input_tokens=1_000_000, output_tokens=0, cache_creation_input_tokens=0, cache_read_input_tokens=0
    )
    one_million_out = replace(one_million_in, input_tokens=0, output_tokens=1_000_000)
    assert pricing.cost(replace(one_million_in, batch=True)) == Decimal("2.000000")
    assert pricing.cost(replace(one_million_out, batch=True)) == Decimal("10.000000")


def test_a_batch_result_with_the_cache_split_is_priced_per_lifetime(api_settings: Settings) -> None:
    wire = BatchWire()
    wire.batch_status = "ended"
    split = {**USAGE, "cache_creation": {"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": 40_000}}
    wire.results = [succeeded(message_json(usage=split))]
    usage = collect(provider_on(wire, api_settings)).usage
    assert usage.cache_creation_1h_input_tokens == 40_000
    assert pricing.cost(usage) == BATCH_COST
