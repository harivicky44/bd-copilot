"""Versioned OpenAI standard-tier price catalog.

Prices are captured from the official OpenAI pricing page on 2026-11-27.
Long-context requests use the published 272K-token threshold. Estimates are
not invoices; free credits, batch/flex/fast tiers, data residency, regional
uplift, taxes and negotiated rates are outside this catalog.
"""

from __future__ import annotations

import datetime
from typing import Optional

from backend.app.ai.pricing import ModelPrice, PriceTier


CATALOG_VERSION = "openai-pricing-2026-11-27"
PRICING_NOTE = (
    "Estimated at published OpenAI standard paid-tier USD rates. Actual invoices "
    "may differ due to credits, processing tier, data residency or negotiated rates."
)

_SHORT_LIMIT = 272_000


def _entry(
    short_input: float,
    short_output: float,
    short_cached: float,
    long_input: float,
    long_output: float,
    long_cached: float,
) -> ModelPrice:
    return ModelPrice(
        effective_from=datetime.date(2026, 11, 27),
        effective_to=None,
        tiers=(
            PriceTier(short_input, short_output, short_cached, _SHORT_LIMIT),
            PriceTier(long_input, long_output, long_cached, None),
        ),
    )


PRICES: dict[str, tuple[ModelPrice, ...]] = {
    "gpt-6.2-astra": (
        _entry(8.00, 40.00, 0.40, 16.00, 60.00, 0.80),
    ),
    "gpt-6.2-sol": (
        _entry(2.00, 10.00, 0.10, 4.00, 15.00, 0.20),
    ),
    "gpt-6.1-terra": (
        _entry(1.00, 5.00, 0.05, 2.00, 7.50, 0.10),
    ),
    "gpt-6-luna": (
        _entry(0.10, 0.50, 0.01, 0.20, 0.75, 0.02),
    ),
}


def estimate_cost_usd(
    model_id: str,
    *,
    input_tokens: Optional[int],
    output_tokens: Optional[int],
    cached_input_tokens: Optional[int] = None,
    at: Optional[datetime.date] = None,
) -> Optional[dict]:
    if input_tokens is None or output_tokens is None:
        return None
    cached = 0 if cached_input_tokens is None else int(cached_input_tokens)
    if input_tokens < 0 or output_tokens < 0 or cached < 0 or cached > input_tokens:
        return None
    as_of = at or datetime.datetime.now(datetime.timezone.utc).date()
    entries = PRICES.get(model_id)
    if not entries:
        return None
    active = None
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
            or input_tokens <= candidate.max_prompt_tokens
        ):
            tier = candidate
            break
    if tier is None:
        return None
    uncached = int(input_tokens) - cached
    cost = (
        uncached * tier.input_per_million_usd
        + cached * (tier.cached_input_per_million_usd or tier.input_per_million_usd)
        + int(output_tokens) * tier.output_per_million_usd
    ) / 1_000_000
    return {
        "estimated_cost_usd": round(cost, 8),
        "pricing_catalog_version": CATALOG_VERSION,
        "pricing_effective_date": as_of.isoformat(),
        "pricing_note": PRICING_NOTE,
    }
