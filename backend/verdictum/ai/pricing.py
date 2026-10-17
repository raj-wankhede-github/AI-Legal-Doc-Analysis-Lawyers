"""Model price table and cost computation (USD).

Prices are USD per million tokens (MTok). ``cache_write`` is the 5-minute ephemeral cache write price (the
only TTL Verdictum uses). Update :data:`DEFAULT_PRICES` when Anthropic changes prices, or override at runtime
with :func:`set_price` (e.g. negotiated rates, Bedrock regional pricing) — see ``docs/operations.md``.

Unknown models are priced at the most expensive known rate and a warning is logged: for budget enforcement
over-counting is the safe failure mode, silently counting $0 is not.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from verdictum.ai.provider import LLMUsage

logger = logging.getLogger("verdictum.ai.pricing")

MTOK = Decimal(1_000_000)
COST_QUANTUM = Decimal("0.000001")  # matches AIUsage.cost_usd Numeric(12, 6)
FREE_PROVIDERS = frozenset({"demo"})


@dataclass(frozen=True)
class ModelPrice:
    """USD per million tokens."""

    input: Decimal
    output: Decimal
    cache_write: Decimal
    cache_read: Decimal


def _price(inp: str, out: str, write: str, read: str) -> ModelPrice:
    return ModelPrice(Decimal(inp), Decimal(out), Decimal(write), Decimal(read))


DEFAULT_PRICES: Mapping[str, ModelPrice] = {
    # Spec §7 (current Anthropic list prices).
    "claude-opus-5-5": _price("4.00", "20.00", "5.00", "0.20"),
    "claude-sonnet-5-5": _price("2.00", "10.00", "2.50", "0.20"),
    "claude-haiku-5-5": _price("0.10", "0.50", "0.125", "0.01"),
    # Refusal-fallback targets of Claude Opus 5.5 ($5 / $25 per MTok list price; cache write 1.25x and
    # cache read 0.1x of input — the standard multipliers).
    "claude-opus-5": _price("5.00", "25.00", "6.25", "0.50"),
    "claude-opus-4-8": _price("5.00", "25.00", "6.25", "0.50"),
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
    if model not in _warned_unknown:
        _warned_unknown.add(model)
        logger.warning("ai.pricing.unknown_model", extra={"model": model[:100]})
    return max(_prices.values(), key=lambda p: (p.output, p.input))


def _tokens_cost(
    price: ModelPrice, *, input_tokens: int, output_tokens: int, cache_write: int, cache_read: int
) -> Decimal:
    total = (
        Decimal(max(input_tokens, 0)) * price.input
        + Decimal(max(output_tokens, 0)) * price.output
        + Decimal(max(cache_write, 0)) * price.cache_write
        + Decimal(max(cache_read, 0)) * price.cache_read
    )
    return total / MTOK


def cost(usage: LLMUsage | None) -> Decimal:
    """USD cost of ``usage`` quantized to 6 decimals. ``None`` and the demo provider cost 0.

    When ``usage.iterations`` is present (server-side refusal fallback) each attempt is priced at the rates of
    the model that ran it.
    """
    if usage is None or usage.provider in FREE_PROVIDERS:
        return Decimal("0").quantize(COST_QUANTUM)
    if usage.iterations:
        total = Decimal(0)
        for item in usage.iterations:
            model = item.model or usage.model
            price = price_for(model) or _fallback_price(model)
            total += _tokens_cost(
                price,
                input_tokens=item.input_tokens,
                output_tokens=item.output_tokens,
                cache_write=item.cache_creation_input_tokens,
                cache_read=item.cache_read_input_tokens,
            )
    else:
        price = price_for(usage.model) or _fallback_price(usage.model)
        total = _tokens_cost(
            price,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cache_write=usage.cache_creation_input_tokens,
            cache_read=usage.cache_read_input_tokens,
        )
    return total.quantize(COST_QUANTUM, rounding=ROUND_HALF_UP)
