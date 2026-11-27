"""Versioned Gemini standard paid-tier price catalog.

Prices are captured from the official Gemini API pricing page on 2026-11-27.
They are estimates only: the application cannot determine a project's Google
billing tier, free-tier eligibility, discounts, or actual invoice. A missing
price entry returns ``None``; no cost is invented.
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass
from typing import Optional, Sequence


CATALOG_VERSION = "gemini-api-pricing-2026-11-27"
PRICING_NOTE = (
    "Estimated at published standard paid-tier USD rates. Free-tier or "
    "promotional pricing and actual Google billing may differ."
)


@dataclass(frozen=True)
class PriceTier:
    input_per_million_usd: float
    output_per_million_usd: float
    cached_input_per_million_usd: Optional[float] = None
    max_prompt_tokens: Optional[int] = None


@dataclass(frozen=True)
class ModelPrice:
    effective_from: datetime.date
    effective_to: Optional[datetime.date]
    tiers: Sequence[PriceTier]


def _single(
    input_price: float,
    output_price: float,
    cached_price: Optional[float],
    start: str,
    end: Optional[str] = None,
    max_prompt_tokens: Optional[int] = None,
) -> ModelPrice:
    return ModelPrice(
        effective_from=datetime.date.fromisoformat(start),
        effective_to=datetime.date.fromisoformat(end) if end else None,
        tiers=(PriceTier(input_price, output_price, cached_price, max_prompt_tokens),),
    )


PRICES: dict[str, tuple[ModelPrice, ...]] = {
    "gemini-4-carbon": (
        _single(2.00, 10.00, 0.10, "2026-11-27", "2026-11-30"),
        _single(4.00, 20.00, 0.20, "2026-12-01"),
    ),
    "gemini-4-argon": (
        _single(2.00, 10.00, 0.10, "2026-11-27", "2026-11-30"),
        _single(4.00, 20.00, 0.20, "2026-12-01"),
    ),
    "gemini-4-neon": (_single(3.00, 15.00, 0.15, "2026-11-27"),),
    "gemini-4-hydrogen": (_single(1.50, 7.50, 0.075, "2026-11-27"),),
    "gemini-3.8-flash": (
        _single(0.75, 3.75, 0.075, "2026-11-27", "2026-12-31"),
        _single(1.50, 7.50, 0.15, "2027-01-01"),
    ),
    "gemini-3.6-flash": (
        _single(0.75, 3.75, 0.075, "2026-11-27", "2026-12-31"),
        _single(1.50, 7.50, 0.15, "2027-01-01"),
    ),
    "gemini-3.5-flash-lite": (_single(0.30, 2.50, 0.03, "2026-11-27"),),
    "gemini-3.1-flash-lite": (_single(0.25, 1.50, 0.025, "2026-11-27"),),
    "gemini-3.1-pro-preview": (
        ModelPrice(
            effective_from=datetime.date(2026, 11, 27),
            effective_to=None,
            tiers=(
                PriceTier(2.00, 12.00, 0.20, 200_000),
                PriceTier(4.00, 18.00, 0.40, None),
            ),
        ),
    ),
    "gemini-3-flash-preview": (_single(0.50, 3.00, 0.05, "2026-11-27"),),
}


def estimate_cost_usd(
    model_id: str,
    *,
    input_tokens: Optional[int],
    output_tokens: Optional[int],
    cached_input_tokens: Optional[int] = None,
    at: Optional[datetime.date] = None,
) -> Optional[dict]:
    """Return an estimate and provenance, or None when price data is missing."""
    if input_tokens is None or output_tokens is None:
        return None
    cached = 0 if cached_input_tokens is None else int(cached_input_tokens)
    if input_tokens < 0 or output_tokens < 0 or cached < 0 or cached > input_tokens:
        return None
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
