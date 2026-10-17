from __future__ import annotations

import logging
from collections.abc import Iterator
from decimal import Decimal

import pytest

from verdictum.ai import pricing
from verdictum.ai.provider import LLMUsage, UsageIteration


@pytest.fixture(autouse=True)
def _reset_prices() -> Iterator[None]:
    pricing.reset_prices()
    yield
    pricing.reset_prices()


def usage(
    model: str = "claude-opus-5-5",
    *,
    provider: str = "anthropic",
    input_tokens: int = 0,
    output_tokens: int = 0,
    cache_write: int = 0,
    cache_read: int = 0,
    iterations: list[UsageIteration] | None = None,
) -> LLMUsage:
    return LLMUsage(
        provider=provider,
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cache_creation_input_tokens=cache_write,
        cache_read_input_tokens=cache_read,
        latency_ms=1,
        request_id=None,
        stop_reason="end_turn",
        iterations=iterations or [],
    )


@pytest.mark.parametrize(
    ("field", "expected"),
    [
        ("input_tokens", Decimal("4.000000")),
        ("output_tokens", Decimal("20.000000")),
        ("cache_write", Decimal("5.000000")),
        ("cache_read", Decimal("0.200000")),
    ],
)
def test_opus_list_prices_per_million_tokens(field: str, expected: Decimal) -> None:
    assert pricing.cost(usage(**{field: 1_000_000})) == expected


def test_combined_cost_including_cache_tokens_is_quantized() -> None:
    # (1234*4 + 567*20 + 10000*5 + 250000*0.2) / 1e6 = (4936 + 11340 + 50000 + 50000) / 1e6
    value = pricing.cost(usage(input_tokens=1234, output_tokens=567, cache_write=10_000, cache_read=250_000))
    assert value == Decimal("0.116276")
    assert value.as_tuple().exponent == -6


def test_other_models() -> None:
    assert pricing.cost(
        usage("claude-sonnet-5-5", input_tokens=1_000_000, output_tokens=1_000_000)
    ) == Decimal("12")
    assert pricing.cost(usage("claude-haiku-5-5", cache_write=1_000_000, cache_read=1_000_000)) == Decimal(
        "0.135"
    )


def test_demo_and_missing_usage_are_free() -> None:
    assert pricing.cost(None) == Decimal("0")
    assert pricing.cost(usage("demo-offline", provider="demo", input_tokens=10**9)) == Decimal("0")


@pytest.mark.parametrize(
    "model_id",
    [
        "anthropic.claude-opus-5-5",
        "eu.anthropic.claude-opus-5-5-v1:0",
        "claude-opus-5-5[1m]",
        "claude-opus-5-5-20261001",
        " Claude-Opus-5-5 ",
    ],
)
def test_platform_and_snapshot_ids_resolve_to_the_base_price(model_id: str) -> None:
    assert pricing.price_for(model_id) == pricing.DEFAULT_PRICES["claude-opus-5-5"]


def test_prefix_matching_does_not_confuse_models() -> None:
    assert pricing.price_for("claude-opus-5") == pricing.DEFAULT_PRICES["claude-opus-5"]
    assert pricing.price_for("claude-opus-5-5") == pricing.DEFAULT_PRICES["claude-opus-5-5"]
    assert pricing.price_for("claude-unknown-9") is None


def test_unknown_models_are_priced_conservatively(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING, logger="verdictum.ai.pricing"):
        first = pricing.cost(usage("claude-future-9", output_tokens=1_000_000))
        pricing.cost(usage("claude-future-9", output_tokens=1))
    most_expensive_output = max(p.output for p in pricing.DEFAULT_PRICES.values())
    assert first == most_expensive_output.quantize(pricing.COST_QUANTUM)
    assert sum(r.getMessage() == "ai.pricing.unknown_model" for r in caplog.records) == 1


def test_set_price_overrides_and_reset_restores() -> None:
    pricing.set_price(
        "anthropic.claude-opus-5-5", pricing.ModelPrice(Decimal(1), Decimal(2), Decimal(3), Decimal(4))
    )
    assert pricing.cost(usage(input_tokens=1_000_000)) == Decimal("1")
    pricing.reset_prices()
    assert pricing.cost(usage(input_tokens=1_000_000)) == Decimal("4")


def test_iterations_are_priced_per_model() -> None:
    value = pricing.cost(
        usage(
            "claude-opus-4-8",
            input_tokens=2_000_000,
            output_tokens=1_000_000,
            iterations=[
                UsageIteration("claude-opus-5-5", input_tokens=1_000_000, output_tokens=0),
                UsageIteration("claude-opus-4-8", input_tokens=1_000_000, output_tokens=1_000_000),
            ],
        )
    )
    assert value == Decimal("34")  # 4 (declined attempt) + 5 + 25 (fallback)


def test_negative_counts_are_ignored() -> None:
    assert pricing.cost(usage(input_tokens=-5, output_tokens=1_000_000)) == Decimal("20")


def test_normalize_model_id() -> None:
    assert pricing.normalize_model_id("us.anthropic.claude-haiku-5-5-v2:1") == "claude-haiku-5-5"
    assert pricing.normalize_model_id("claude-sonnet-5-5") == "claude-sonnet-5-5"
