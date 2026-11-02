from __future__ import annotations

import logging
from collections.abc import Iterator
from decimal import Decimal

import pytest

from verdictum.ai import pricing
from verdictum.ai.provider import CacheTTL, LLMUsage, UsageIteration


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
    cache_ttl: CacheTTL = "5m",
    split_5m: int | None = None,
    split_1h: int | None = None,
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
        cache_creation_5m_input_tokens=split_5m,
        cache_creation_1h_input_tokens=split_1h,
        cache_ttl=cache_ttl,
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


# Anthropic list prices in US$ per MTok (input, output, 5-minute cache write, cache read, 1-hour cache write),
# read on 2026-10-28 from https://platform.claude.com/docs/en/about-claude/pricing. Haiku 5.5: the tier for
# prompts up to 100,000 tokens.
LIST_PRICES = {
    "claude-opus-5-5": ("4", "20", "5", "0.20", "8"),
    "claude-sonnet-5-5": ("2", "10", "2.50", "0.10", "4"),
    "claude-haiku-5-5": ("0.10", "0.50", "0.125", "0.01", "0.20"),
    "claude-opus-5": ("5", "25", "6.25", "0.50", "10"),
    "claude-opus-4-8": ("5", "25", "6.25", "0.50", "10"),
    "claude-sonnet-5": ("2", "10", "2.50", "0.20", "4"),
}
FIELDS = ("input_tokens", "output_tokens", "cache_write", "cache_read")


def test_the_table_lists_exactly_the_known_models() -> None:
    assert set(pricing.DEFAULT_PRICES) == set(LIST_PRICES)


@pytest.mark.parametrize(
    ("model", "field", "per_mtok"),
    [
        (model, field, price)
        for model, prices in LIST_PRICES.items()
        for field, price in zip(FIELDS, prices[:4], strict=True)
    ],
)
def test_every_row_matches_the_list_price(model: str, field: str, per_mtok: str) -> None:
    # 10,000 tokens keep Haiku 5.5 in its lower tier; 10,000 tokens cost per_mtok / 100.
    assert pricing.cost(usage(model, **{field: 10_000})) == (Decimal(per_mtok) / 100).quantize(
        pricing.COST_QUANTUM
    )


@pytest.mark.parametrize(("model", "per_mtok"), [(model, prices[4]) for model, prices in LIST_PRICES.items()])
def test_every_row_matches_the_one_hour_cache_write_list_price(model: str, per_mtok: str) -> None:
    expected = (Decimal(per_mtok) / 100).quantize(pricing.COST_QUANTUM)
    # With the API's split, and without it on a request that asked for the 1-hour TTL.
    assert pricing.cost(usage(model, cache_write=10_000, split_5m=0, split_1h=10_000)) == expected
    assert pricing.cost(usage(model, cache_write=10_000, cache_ttl="1h")) == expected
    # Anthropic: "1-hour cache write: 2x base input price".
    assert Decimal(per_mtok) == 2 * Decimal(LIST_PRICES[model][0])


def test_sonnet_5_5_cache_reads_cost_a_twentieth_of_input() -> None:
    assert pricing.cost(usage("claude-sonnet-5-5", cache_read=1_000_000)) == Decimal("0.10")
    one_million_each = usage("claude-sonnet-5-5", input_tokens=1_000_000, output_tokens=1_000_000)
    assert pricing.cost(one_million_each) == Decimal("12")


# ----------------------------------------------------------------------------- Haiku 5.5 long-prompt tier
def haiku(
    *, input_tokens: int = 0, output_tokens: int = 0, cache_write: int = 0, cache_read: int = 0
) -> Decimal:
    return pricing.cost(
        usage(
            "claude-haiku-5-5",
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cache_write=cache_write,
            cache_read=cache_read,
        )
    )


def test_haiku_long_prompt_tier_prices() -> None:
    long_prompt = pricing.DEFAULT_PRICES["claude-haiku-5-5"].long_prompt
    over_100k = (Decimal("0.50"), Decimal("2.50"), Decimal("0.625"), Decimal("0.05"), Decimal("1"))
    assert long_prompt == pricing.ModelPrice(*over_100k)
    assert pricing.DEFAULT_PRICES["claude-haiku-5-5"].long_prompt_threshold == 100_000


def test_haiku_tier_boundary_on_uncached_input() -> None:
    # Up to 100,000 prompt tokens: $0.10 / $0.50. One token more: $0.50 / $2.50 for the whole request.
    assert haiku(input_tokens=100_000, output_tokens=1_000) == Decimal("0.010500")  # 10000 + 500
    assert haiku(input_tokens=100_001, output_tokens=1_000) == Decimal("0.052501")  # 50000.5 + 2500


def test_haiku_tier_boundary_counts_cache_writes_and_reads() -> None:
    # 40,000 + 30,000 + 30,000 = 100,000 prompt tokens: lower tier.
    # (40000*0.10 + 30000*0.125 + 30000*0.01 + 1000*0.50) = 4000 + 3750 + 300 + 500 = 8550
    assert haiku(input_tokens=40_000, cache_write=30_000, cache_read=30_000, output_tokens=1_000) == Decimal(
        "0.008550"
    )
    # One more cache-read token makes 100,001: every token pays the higher tier, the cache hit too.
    # (40000*0.50 + 30000*0.625 + 30001*0.05 + 1000*2.50) = 20000 + 18750 + 1500.05 + 2500 = 42750.05
    assert haiku(input_tokens=40_000, cache_write=30_000, cache_read=30_001, output_tokens=1_000) == Decimal(
        "0.042750"
    )


def test_haiku_prompt_made_only_of_cache_reads_still_pays_the_higher_tier() -> None:
    assert haiku(input_tokens=1, cache_read=100_000) == Decimal("0.005001")  # 0.5 + 5000
    assert haiku(cache_read=100_000) == Decimal("0.001000")


def test_haiku_output_tokens_do_not_count_towards_the_threshold() -> None:
    assert haiku(input_tokens=60_000, output_tokens=60_000) == Decimal("0.036000")  # 6000 + 30000


def test_haiku_tier_is_chosen_per_attempt() -> None:
    # Two attempts of 60,000 prompt tokens each: 120,000 in total, but each request stays in the lower tier.
    value = pricing.cost(
        usage(
            "claude-haiku-5-5",
            input_tokens=120_000,
            iterations=[
                UsageIteration("claude-haiku-5-5", input_tokens=60_000, output_tokens=0),
                UsageIteration("claude-haiku-5-5", input_tokens=60_000, output_tokens=0),
            ],
        )
    )
    assert value == Decimal("0.012000")


def test_for_prompt_on_a_flat_rate_model_returns_itself() -> None:
    opus = pricing.DEFAULT_PRICES["claude-opus-5-5"]
    assert opus.long_prompt is None
    assert opus.for_prompt(900_000) is opus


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


def test_sonnet_5_fallback_iteration_is_priced_as_sonnet_5(caplog: pytest.LogCaptureFixture) -> None:
    # Sonnet 5.5 declines, the server-side fallback answers on Claude Sonnet 5 within the same call.
    with caplog.at_level(logging.WARNING, logger="verdictum.ai.pricing"):
        value = pricing.cost(
            usage(
                "claude-sonnet-5",
                input_tokens=20_000,
                output_tokens=5_000,
                cache_read=200_000,
                iterations=[
                    UsageIteration("claude-sonnet-5-5", 10_000, 0, cache_read_input_tokens=100_000),
                    UsageIteration("claude-sonnet-5", 10_000, 5_000, cache_read_input_tokens=100_000),
                ],
            )
        )
    # Sonnet 5.5: 10000*2 + 100000*0.10 = 30000; Sonnet 5: 10000*2 + 100000*0.20 + 5000*10 = 90000
    assert value == Decimal("0.120000")
    assert not [r for r in caplog.records if r.getMessage() == "ai.pricing.unknown_model"]


def test_unknown_models_use_the_most_expensive_tier_as_a_flat_rate() -> None:
    expensive_tier = pricing.ModelPrice(Decimal(90), Decimal(99), Decimal(1), Decimal(1))
    one = Decimal(1)
    tiered = pricing.ModelPrice(one, one, one, one, long_prompt=expensive_tier, long_prompt_threshold=10)
    pricing.set_price("claude-tiered-test", tiered)
    # A short prompt of an unknown model still pays the highest known rate: 1*90 + 1000000*99.
    value = pricing.cost(usage("claude-future-9", input_tokens=1, output_tokens=1_000_000))
    assert value == Decimal("99.000090")


def test_negative_counts_are_ignored() -> None:
    assert pricing.cost(usage(input_tokens=-5, output_tokens=1_000_000)) == Decimal("20")


def test_normalize_model_id() -> None:
    assert pricing.normalize_model_id("us.anthropic.claude-haiku-5-5-v2:1") == "claude-haiku-5-5"
    assert pricing.normalize_model_id("claude-sonnet-5-5") == "claude-sonnet-5-5"


# ------------------------------------------------------------------------- 5-minute and 1-hour cache writes
def test_mixed_five_minute_and_one_hour_writes_use_the_split() -> None:
    # Opus 5.5: 148 tokens at $5 (5 minutes) and 100 at $8 (1 hour), the API's documented example split.
    value = pricing.cost(usage(cache_write=248, split_5m=148, split_1h=100, cache_ttl="1h"))
    assert value == Decimal("0.001540")  # (148*5 + 100*8) / 1e6 = (740 + 800) / 1e6
    one_million_each = usage(cache_write=2_000_000, split_5m=1_000_000, split_1h=1_000_000)
    assert pricing.cost(one_million_each) == Decimal("13")  # 5 + 8


def test_the_split_wins_over_the_requested_ttl() -> None:
    assert pricing.cost(
        usage(cache_write=1_000_000, split_5m=1_000_000, split_1h=0, cache_ttl="1h")
    ) == Decimal("5")
    assert pricing.cost(
        usage(cache_write=1_000_000, split_5m=0, split_1h=1_000_000, cache_ttl="5m")
    ) == Decimal("8")


def test_missing_split_falls_back_to_the_requested_ttl() -> None:
    assert pricing.cost(usage(cache_write=1_000_000, cache_ttl="5m")) == Decimal("5")
    assert pricing.cost(usage(cache_write=1_000_000, cache_ttl="1h")) == Decimal("8")
    assert pricing.cost(usage(cache_write=1_000_000)) == Decimal("5")  # LLMUsage defaults to "5m"


def test_split_cache_writes() -> None:
    split = pricing.split_cache_writes
    assert split(248, 148, 100, "5m") == (148, 100)
    assert split(248, None, None, "1h") == (0, 248)
    assert split(248, None, None, "5m") == (248, 0)
    # Tokens the split does not cover count at the requested TTL; the split never exceeds the stored total.
    assert split(300, 100, 100, "1h") == (100, 200)
    assert split(300, 100, 100, "5m") == (200, 100)
    assert split(100, 500, 500, "5m") == (0, 100)
    assert split(-5, None, None, "1h") == (0, 0)


def test_one_hour_writes_count_towards_the_haiku_threshold() -> None:
    # 50,000 + 50,001 one-hour writes = 100,001 prompt tokens: every token pays the higher tier ($0.50 / $1).
    value = pricing.cost(usage("claude-haiku-5-5", input_tokens=50_000, cache_write=50_001, cache_ttl="1h"))
    assert value == Decimal("0.075001")  # 50000*0.50 + 50001*1 = 25000 + 50001
    lower = pricing.cost(usage("claude-haiku-5-5", input_tokens=50_000, cache_write=50_000, cache_ttl="1h"))
    assert lower == Decimal("0.015000")  # 50000*0.10 + 50000*0.20


def test_fallback_attempts_price_one_hour_writes_at_their_own_model() -> None:
    value = pricing.cost(
        usage(
            "claude-sonnet-5",
            cache_write=2_000_000,
            cache_ttl="1h",
            iterations=[
                # The split of the declined attempt is missing: the request's TTL applies.
                UsageIteration("claude-sonnet-5-5", 0, 0, cache_creation_input_tokens=1_000_000),
                UsageIteration(
                    "claude-sonnet-5",
                    0,
                    0,
                    cache_creation_input_tokens=1_000_000,
                    cache_creation_5m_input_tokens=1_000_000,
                    cache_creation_1h_input_tokens=0,
                ),
            ],
        )
    )
    assert value == Decimal("6.500000")  # Sonnet 5.5 1-hour $4 + Sonnet 5 5-minute $2.50


def test_a_four_value_price_override_derives_the_one_hour_write() -> None:
    pricing.set_price("claude-opus-5-5", pricing.ModelPrice(Decimal(1), Decimal(2), Decimal(3), Decimal(4)))
    assert pricing.cost(usage(cache_write=1_000_000, cache_ttl="1h")) == Decimal("2")  # 2x input
    pricing.set_price(
        "claude-opus-5-5",
        pricing.ModelPrice(Decimal(1), Decimal(2), Decimal(3), Decimal(4), cache_write_1h=Decimal(7)),
    )
    assert pricing.cost(usage(cache_write=1_000_000, cache_ttl="1h")) == Decimal("7")


def test_demo_provider_stays_free_with_one_hour_writes() -> None:
    demo = usage("demo-offline", provider="demo", cache_write=10**9, split_1h=10**9, cache_ttl="1h")
    assert pricing.cost(demo) == Decimal("0")


# --------------------------------------------------------------------------- refusals (FU-7)
def refusal(
    category: str | None,
    *,
    provider: str = "anthropic",
    output_tokens: int = 0,
    iterations: list[UsageIteration] | None = None,
    model: str = "claude-opus-5-5",
) -> LLMUsage:
    value = usage(
        model, provider=provider, input_tokens=1_000_000, output_tokens=output_tokens, iterations=iterations
    )
    value.stop_reason = "refusal"
    value.refusal_category = category
    return value


def test_the_billed_refusal_categories_are_anthropics() -> None:
    # "How refusals are billed", read 2026-11-02 (as of September 2026).
    assert frozenset({"bio", "frontier_llm", "reasoning_extraction"}) == pricing.BILLED_REFUSAL_CATEGORIES


@pytest.mark.parametrize(
    ("category", "expected"),
    [
        ("bio", Decimal("4")),
        ("frontier_llm", Decimal("4")),
        ("reasoning_extraction", Decimal("4")),
        ("cyber", Decimal("0")),
        ("general_harms", Decimal("0")),
        (None, Decimal("0")),  # a refusal without a category is not billed either
        ("a_future_category", Decimal("0")),
    ],
)
def test_a_refusal_before_any_output_costs_only_in_a_billed_category(
    category: str | None, expected: Decimal
) -> None:
    assert pricing.cost(refusal(category)) == expected


@pytest.mark.parametrize("category", ["cyber", "general_harms", None, "bio"])
def test_a_refusal_after_some_output_is_charged_at_its_tokens(category: str | None) -> None:
    # A refusal that arrives after output (mid-stream) bills the input and the output already produced.
    assert pricing.cost(refusal(category, output_tokens=1_000_000)) == Decimal("24")


def test_bedrock_refusals_are_still_charged_at_their_tokens() -> None:
    # AWS bills Bedrock by its own terms: the budget keeps counting a refusal there (the safe side).
    assert pricing.cost(refusal("general_harms", provider="bedrock", model="anthropic.claude-opus-5-5")) == 4
    assert pricing.cost(refusal("cyber", provider="demo")) == 0


@pytest.mark.parametrize(
    ("category", "declined_cost"),
    [
        ("bio", Decimal("4")),
        ("frontier_llm", Decimal("4")),
        ("reasoning_extraction", Decimal("4")),
        ("cyber", Decimal("0")),
        ("general_harms", Decimal("0")),
        (None, Decimal("0")),
    ],
)
def test_with_the_server_side_fallback_the_declined_attempt_follows_its_category(
    category: str | None, declined_cost: Decimal
) -> None:
    value = usage(
        "claude-opus-4-8",
        input_tokens=2_000_000,
        output_tokens=1_000_000,
        iterations=[
            UsageIteration("claude-opus-5-5", 1_000_000, 0, stop_reason="refusal", refusal_category=category),
            UsageIteration("claude-opus-4-8", 1_000_000, 1_000_000, stop_reason="end_turn"),
        ],
    )
    # The fallback attempt always costs its own model's price: Opus 4.8, 5 + 25.
    assert pricing.cost(value) == declined_cost + Decimal("30")


def test_a_declined_attempt_with_output_or_an_unknown_outcome_is_charged() -> None:
    fallback = UsageIteration("claude-opus-4-8", 1_000_000, 1_000_000, stop_reason="end_turn")
    with_output = UsageIteration("claude-opus-5-5", 1_000_000, 1_000_000, stop_reason="refusal")
    unknown = UsageIteration("claude-opus-5-5", 1_000_000, 0)  # the response did not say how it ended
    assert pricing.cost(usage("claude-opus-4-8", iterations=[with_output, fallback])) == Decimal("54")
    assert pricing.cost(usage("claude-opus-4-8", iterations=[unknown, fallback])) == Decimal("34")


def test_when_every_attempt_declines_each_follows_its_own_category() -> None:
    value = refusal(
        "bio",
        model="claude-opus-4-8",
        iterations=[
            UsageIteration("claude-opus-5-5", 1_000_000, 0, stop_reason="refusal", refusal_category="cyber"),
            UsageIteration("claude-opus-4-8", 1_000_000, 0, stop_reason="refusal", refusal_category="bio"),
        ],
    )
    assert pricing.cost(value) == Decimal("5")  # only the Opus 4.8 attempt (bio) is billed
    assert pricing.unbilled_refusal("anthropic", "refusal", "cyber", 0)
    assert not pricing.unbilled_refusal("anthropic", "end_turn", None, 0)
