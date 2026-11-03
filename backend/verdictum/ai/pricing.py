"""Model price table and cost computation (USD).

Prices are USD per million tokens (MTok). ``cache_write`` is the 5-minute cache write price (analysis,
drafting, revision, and Q&A with ``VERDICTUM_AI_QA_CACHE_TTL=5m``), ``cache_write_1h`` the 1-hour one (Q&A by
default). Update :data:`DEFAULT_PRICES` when Anthropic changes prices, or override at runtime with
:func:`set_price` (e.g. negotiated rates, Bedrock regional pricing) — see ``docs/operations.md``.

Cache writes are split by lifetime from ``usage.cache_creation`` (``ephemeral_5m_input_tokens`` /
``ephemeral_1h_input_tokens``, carried on :class:`~verdictum.ai.provider.LLMUsage`); writes the split does not
cover are priced at the lifetime the request asked for (``LLMUsage.cache_ttl``).

A model priced by prompt length (Claude Haiku 5.5) carries a second :class:`ModelPrice` in ``long_prompt``;
each request picks its tier from its own usage, see :meth:`ModelPrice.for_prompt`.

Unknown models are priced at the most expensive known rate and a warning is logged: for budget enforcement
over-counting is the safe failure mode, silently counting $0 is not.

Refusals (follow-up FU-7): on the Claude API a refusal that came before any output is billed only when its
category is in :data:`BILLED_REFUSAL_CATEGORIES`; any other such refusal is priced at 0
(:func:`unbilled_refusal`). An attempt that declined after producing output, a refusal on Amazon Bedrock and
an attempt whose outcome the response does not tell are priced at their tokens, as before.

Message Batches (follow-up FU-8): a call answered through the Batch API (``LLMUsage.batch``) costs
:data:`BATCH_PRICE_FACTOR` (half) of what the same tokens cost otherwise, cache writes and reads included.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from verdictum.ai.provider import CacheTTL, LLMUsage

logger = logging.getLogger("verdictum.ai.pricing")

MTOK = Decimal(1_000_000)
COST_QUANTUM = Decimal("0.000001")  # matches AIUsage.cost_usd Numeric(12, 6)
FREE_PROVIDERS = frozenset({"demo"})

# The refusal categories Anthropic bills when the refusal arrives before any output. Source: "How refusals are
# billed", https://platform.claude.com/docs/en/build-with-claude/refusals-and-fallback#how-refusals-are-billed
# (read 2026-11-02): "a refusal that arrives before any output is billed when its stop_details.category is
# "bio", "frontier_llm", or "reasoning_extraction". These are the categories where Anthropic measures low
# volumes of false positives, as of September 2026. [...] A refusal before any output in any other category,
# or with a null category, is not billed." Mid-stream refusals bill "the input tokens and the output already
# streamed at normal rates". The page says the billed categories may change: check it when prices are updated.
BILLED_REFUSAL_CATEGORIES: frozenset[str] = frozenset({"bio", "frontier_llm", "reasoning_extraction"})
# Providers whose refusals follow that rule. Amazon Bedrock bills by AWS's own terms, so a refusal there is
# still counted at its tokens (the safe side for the budget).
REFUSAL_RULE_PROVIDERS = frozenset({"anthropic"})
# Share of the normal price that a Message Batches call costs. Source: "Pricing",
# https://platform.claude.com/docs/en/build-with-claude/batch-processing#pricing (read 2026-11-03): "All usage
# is charged at 50 percent of the standard API prices" (Claude Opus 5.5: batch input $2, batch output $10 per
# MTok), and "The pricing discounts from prompt caching and Message Batches can stack". Applied to the whole
# cost of the call, so it covers input, output, both cache-write lifetimes and cache reads, and the tier of
# a model priced by prompt length is still chosen from the call's own prompt.
BATCH_PRICE_FACTOR = Decimal("0.5")


@dataclass(frozen=True)
class ModelPrice:
    """USD per million tokens.

    ``cache_write`` is the 5-minute cache write, ``cache_write_1h`` the 1-hour one; ``None`` means 2x
    ``input``, Anthropic's multiplier for every model ("1-hour cache write: 2x base input price"), so a
    four-value :func:`set_price` override still prices 1-hour writes. ``long_prompt`` holds the prices of a
    request whose prompt is longer than ``long_prompt_threshold`` tokens (``None`` for a model with one flat
    rate).
    """

    input: Decimal
    output: Decimal
    cache_write: Decimal
    cache_read: Decimal
    cache_write_1h: Decimal | None = None
    long_prompt: ModelPrice | None = None
    long_prompt_threshold: int | None = None

    @property
    def cache_write_1h_rate(self) -> Decimal:
        """The 1-hour cache write price (``cache_write_1h``, else 2x ``input``)."""
        return self.cache_write_1h if self.cache_write_1h is not None else self.input * 2

    def for_prompt(self, prompt_tokens: int) -> ModelPrice:
        """The prices that apply to one request with ``prompt_tokens`` prompt tokens.

        ``prompt_tokens`` is the request's whole prompt: uncached input plus cache writes plus cache reads.
        Anthropic's pricing page ("Long context pricing", read 2026-10-28) says for Claude Haiku 5.5:
        "A request's prompt length counts all of its input tokens, including cache reads and cache writes.
        Each request is priced on its own: a request over the threshold pays the higher prices even when part
        of its prompt is a cache hit". The lower tier is for prompts "up to 100,000 tokens", so a prompt of
        exactly the threshold still pays the lower prices, and one token more pays the higher prices for every
        token of that request (output included). Output tokens do not count towards the threshold.
        """
        threshold = self.long_prompt_threshold
        if self.long_prompt is not None and threshold is not None and prompt_tokens > threshold:
            return self.long_prompt
        return self


def _price(inp: str, out: str, write: str, read: str, write_1h: str) -> ModelPrice:
    return ModelPrice(Decimal(inp), Decimal(out), Decimal(write), Decimal(read), Decimal(write_1h))


HAIKU_5_5_LONG_PROMPT_THRESHOLD = 100_000


DEFAULT_PRICES: Mapping[str, ModelPrice] = {
    # Anthropic list prices, https://platform.claude.com/docs/en/about-claude/pricing (read 2026-10-28), as
    # input / output / 5-minute cache write / cache read / 1-hour cache write. Cache write 1.25x input (5
    # minutes) and 2x input (1 hour); cache read 0.05x input on Opus 5.5 and Sonnet 5.5, 0.1x on the others.
    "claude-opus-5-5": _price("4.00", "20.00", "5.00", "0.20", "8.00"),
    "claude-sonnet-5-5": _price("2.00", "10.00", "2.50", "0.10", "4.00"),
    # Two tiers: prompts up to 100,000 tokens, and prompts over 100,000 tokens (5x every price).
    "claude-haiku-5-5": replace(
        _price("0.10", "0.50", "0.125", "0.01", "0.20"),
        long_prompt=_price("0.50", "2.50", "0.625", "0.05", "1.00"),
        long_prompt_threshold=HAIKU_5_5_LONG_PROMPT_THRESHOLD,
    ),
    # Refusal-fallback targets: Claude Opus 5 and Opus 4.8 for Opus 5.5, Claude Sonnet 5 for Sonnet 5.5.
    "claude-opus-5": _price("5.00", "25.00", "6.25", "0.50", "10.00"),
    "claude-opus-4-8": _price("5.00", "25.00", "6.25", "0.50", "10.00"),
    "claude-sonnet-5": _price("2.00", "10.00", "2.50", "0.20", "4.00"),
}

_prices: dict[str, ModelPrice] = dict(DEFAULT_PRICES)
_warned_unknown: set[str] = set()

# "eu.anthropic.claude-opus-5-5-v1:0", "anthropic.claude-opus-5-5", "claude-opus-5-5[1m]" -> "claude-opus-5-5"
_PLATFORM_PREFIX_RE = re.compile(r"^(?:[a-z0-9-]+\.)*anthropic\.")
_SUFFIX_RE = re.compile(r"(?:\[[^\]]*\]|-v\d+(?::\d+)?)$")


def normalize_model_id(model: str) -> str:
    """Strip platform prefixes (Bedrock ``anthropic.``, cross-region ``eu.``) and version suffixes."""
    value = model.strip().lower()
    value = _PLATFORM_PREFIX_RE.sub("", value)
    previous = None
    while previous != value:
        previous = value
        value = _SUFFIX_RE.sub("", value)
    return value


def set_price(model: str, price: ModelPrice) -> None:
    """Override (or add) the price of ``model`` for this process."""
    _prices[normalize_model_id(model)] = price


def reset_prices() -> None:
    """Restore :data:`DEFAULT_PRICES` (tests)."""
    _prices.clear()
    _prices.update(DEFAULT_PRICES)
    _warned_unknown.clear()


def current_prices() -> dict[str, ModelPrice]:
    return dict(_prices)


def price_for(model: str) -> ModelPrice | None:
    """Exact price for ``model``; dated snapshots (``claude-opus-5-5-20261001``) match their base id."""
    key = normalize_model_id(model)
    if key in _prices:
        return _prices[key]
    # Longest known id that prefixes the given one followed by "-" (a dated snapshot of that model).
    candidates = [known for known in _prices if key.startswith(known + "-")]
    if candidates:
        return _prices[max(candidates, key=len)]
    return None


def _fallback_price(model: str) -> ModelPrice:
    """The most expensive known rate (long-prompt tiers included), as one flat rate."""
    if model not in _warned_unknown:
        _warned_unknown.add(model)
        logger.warning("ai.pricing.unknown_model", extra={"model": model[:100]})
    rates = [rate for price in _prices.values() for rate in (price, price.long_prompt) if rate is not None]
    highest = max(rates, key=lambda p: (p.output, p.input))
    return replace(highest, long_prompt=None, long_prompt_threshold=None)


def split_cache_writes(
    total: int, split_5m: int | None, split_1h: int | None, ttl: CacheTTL
) -> tuple[int, int]:
    """``(5-minute, 1-hour)`` cache-write tokens of one request whose writes total ``total``.

    The API's split (``ephemeral_5m_input_tokens`` / ``ephemeral_1h_input_tokens``) wins, capped at ``total``
    (the column stored on the usage row); tokens it does not cover, all of them when it is missing, count at
    the lifetime the request asked for (``ttl``).
    """
    total = max(total, 0)
    one_hour = min(max(split_1h or 0, 0), total)
    five_min = min(max(split_5m or 0, 0), total - one_hour)
    rest = total - one_hour - five_min
    if ttl == "1h":
        return five_min, one_hour + rest
    return five_min + rest, one_hour


def _tokens_cost(
    price: ModelPrice,
    *,
    input_tokens: int,
    output_tokens: int,
    cache_write_5m: int,
    cache_write_1h: int,
    cache_read: int,
) -> Decimal:
    """Cost of one request; the price tier follows from the request's own prompt length."""
    input_tokens, output_tokens = max(input_tokens, 0), max(output_tokens, 0)
    cache_write_5m, cache_write_1h = max(cache_write_5m, 0), max(cache_write_1h, 0)
    cache_read = max(cache_read, 0)
    price = price.for_prompt(input_tokens + cache_write_5m + cache_write_1h + cache_read)
    total = (
        Decimal(input_tokens) * price.input
        + Decimal(output_tokens) * price.output
        + Decimal(cache_write_5m) * price.cache_write
        + Decimal(cache_write_1h) * price.cache_write_1h_rate
        + Decimal(cache_read) * price.cache_read
    )
    return total / MTOK


def unbilled_refusal(
    provider: str, stop_reason: str | None, category: str | None, output_tokens: int
) -> bool:
    """Whether an attempt that ended this way costs nothing: a refusal on the Claude API that produced no
    output and whose category is not in :data:`BILLED_REFUSAL_CATEGORIES` (``None`` included)."""
    return (
        provider in REFUSAL_RULE_PROVIDERS
        and stop_reason == "refusal"
        and output_tokens <= 0
        and category not in BILLED_REFUSAL_CATEGORIES
    )


def cost(usage: LLMUsage | None) -> Decimal:
    """USD cost of ``usage`` quantized to 6 decimals. ``None`` and the demo provider cost 0.

    When ``usage.iterations`` is present (server-side refusal fallback) each attempt is priced at the rates of
    the model that ran it. A model priced by prompt length picks its tier per attempt, as each attempt is one
    request. Cache writes are priced per lifetime (:func:`split_cache_writes`). A refused attempt that
    Anthropic does not bill (:func:`unbilled_refusal`) costs 0; the attempts around it keep their price. A
    batch call (``usage.batch``) costs :data:`BATCH_PRICE_FACTOR` of that.
    """
    zero = Decimal("0").quantize(COST_QUANTUM)
    if usage is None or usage.provider in FREE_PROVIDERS:
        return zero
    if usage.iterations:
        total = Decimal(0)
        for item in usage.iterations:
            if unbilled_refusal(usage.provider, item.stop_reason, item.refusal_category, item.output_tokens):
                continue
            model = item.model or usage.model
            price = price_for(model) or _fallback_price(model)
            write_5m, write_1h = split_cache_writes(
                item.cache_creation_input_tokens,
                item.cache_creation_5m_input_tokens,
                item.cache_creation_1h_input_tokens,
                usage.cache_ttl,
            )
            total += _tokens_cost(
                price,
                input_tokens=item.input_tokens,
                output_tokens=item.output_tokens,
                cache_write_5m=write_5m,
                cache_write_1h=write_1h,
                cache_read=item.cache_read_input_tokens,
            )
    else:
        if unbilled_refusal(usage.provider, usage.stop_reason, usage.refusal_category, usage.output_tokens):
            return zero
        price = price_for(usage.model) or _fallback_price(usage.model)
        write_5m, write_1h = split_cache_writes(
            usage.cache_creation_input_tokens,
            usage.cache_creation_5m_input_tokens,
            usage.cache_creation_1h_input_tokens,
            usage.cache_ttl,
        )
        total = _tokens_cost(
            price,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cache_write_5m=write_5m,
            cache_write_1h=write_1h,
            cache_read=usage.cache_read_input_tokens,
        )
    if usage.batch:
        total *= BATCH_PRICE_FACTOR
    return total.quantize(COST_QUANTUM, rounding=ROUND_HALF_UP)
