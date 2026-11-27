"""Versioned Claude API standard-tier price catalog.

Prices are captured from the official Anthropic pricing page on 2026-11-27.
They are estimates only: the application cannot determine organisation
discounts, batch/fast-mode usage, data-residency uplift, taxes or actual
invoice totals. Cache-write estimates assume the 5-minute cache rate because
Nova does not request prompt caching explicitly. A missing price returns
``None``; no cost is invented.
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass
from typing import Optional, Sequence


CATALOG_VERSION = "anthropic-pricing-2026-11-27"
PRICING_NOTE = (
    "Estimated at published Claude API standard USD rates. Actual invoices may "
    "differ due to batch/fast mode, data residency, discounts, taxes or negotiated "
    "rates. Cache writes are estimated at the 5-minute rate."
)


@dataclass(frozen=True)
class PriceTier:
    input_per_million_usd: float
    output_per_million_usd: float
    cache_read_per_million_usd: float
    cache_write_5m_per_million_usd: float
    cache_write_1h_per_million_usd: float
    max_prompt_tokens: Optional[int] = None


@dataclass(frozen=True)
class ModelPrice:
    effective_from: datetime.date
    effective_to: Optional[datetime.date]
    tiers: Sequence[PriceTier]


def _single(
    input_price: float,
    output_price: float,
    cache_read_price: float,
    cache_write_5m_price: float,
    cache_write_1h_price: float,
    *,
    max_prompt_tokens: Optional[int] = None,
    start: str = "2026-11-27",
    end: Optional[str] = None,
) -> ModelPrice:
    return ModelPrice(
        effective_from=datetime.date.fromisoformat(start),
        effective_to=datetime.date.fromisoformat(end) if end else None,
        tiers=(
            PriceTier(
                input_price,
                output_price,
                cache_read_price,
                cache_write_5m_price,
                cache_write_1h_price,
                max_prompt_tokens,
            ),
        ),
    )


PRICES: dict[str, tuple[ModelPrice, ...]] = {
    "claude-fable-5-2": (
        _single(8.00, 40.00, 0.20, 10.00, 16.00),
    ),
    "claude-opus-5-5": (
        _single(4.00, 20.00, 0.20, 5.00, 8.00),
    ),
    "claude-sonnet-5-5": (
        _single(2.00, 10.00, 0.10, 2.50, 4.00),
    ),
    "claude-haiku-5-5": (
        ModelPrice(
            effective_from=datetime.date(2026, 11, 27),
            effective_to=None,
            tiers=(
                PriceTier(
                    0.10,
                    0.50,
                    0.01,
                    0.125,
                    0.20,
                    100_000,
                ),
                PriceTier(
                    0.50,
                    2.50,
                    0.05,
                    0.625,
                    1.00,
                    None,
                ),
            ),
        ),
    ),
}


def estimate_cost_usd(
    model_id: str,
    *,
    input_tokens: Optional[int],
    output_tokens: Optional[int],
    cached_input_tokens: Optional[int] = None,
    cache_creation_input_tokens: Optional[int] = None,
    at: Optional[datetime.date] = None,
) -> Optional[dict]:
    """Return an estimate and provenance, or None when price data is missing."""
    if input_tokens is None or output_tokens is None:
        return None
    cache_read = 0 if cached_input_tokens is None else int(cached_input_tokens)
    cache_write = (
        0
        if cache_creation_input_tokens is None
        else int(cache_creation_input_tokens)
    )
    if (
        input_tokens < 0
        or output_tokens < 0
        or cache_read < 0
        or cache_write < 0
    ):
        return None
    prompt_tokens = int(input_tokens) + cache_read + cache_write
    as_of = at or datetime.datetime.now(datetime.timezone.utc).date()
    entries = PRICES.get(model_id)
    if not entries:
        return None
    active: Optional[ModelPrice] = None
    for entry in entries:
        if entry.effective_from <= as_of and (
            entry.effective_to is None or as_of <= entry.effective_to
        ):
            active = entry
            break
    if active is None:
        return None
    tier: Optional[PriceTier] = None
    for candidate in active.tiers:
        if (
            candidate.max_prompt_tokens is None
            or prompt_tokens <= candidate.max_prompt_tokens
        ):
            tier = candidate
            break
    if tier is None:
        return None
    cost = (
        int(input_tokens) * tier.input_per_million_usd
        + cache_read * tier.cache_read_per_million_usd
        + cache_write * tier.cache_write_5m_per_million_usd
        + int(output_tokens) * tier.output_per_million_usd
    ) / 1_000_000
    return {
        "estimated_cost_usd": round(cost, 8),
        "pricing_catalog_version": CATALOG_VERSION,
        "pricing_effective_date": as_of.isoformat(),
        "pricing_note": PRICING_NOTE,
    }
