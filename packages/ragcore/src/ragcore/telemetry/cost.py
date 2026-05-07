"""Token-cost accounting. Prices in USD per 1M tokens; update as Anthropic adjusts."""

from __future__ import annotations

from decimal import Decimal

# Per-1M-token pricing (input, output). Cache reads/writes priced separately.
COST_TABLE: dict[str, tuple[float, float]] = {
    # Anthropic Claude — illustrative; refresh from pricing page.
    "claude-opus-4-7": (15.00, 75.00),
    "claude-sonnet-4-6": (3.00, 15.00),
    "claude-haiku-4-5-20251001": (0.80, 4.00),
}


def estimate_cost(
    model: str,
    *,
    input_tokens: int,
    output_tokens: int,
    cached_tokens: int = 0,
) -> Decimal:
    """Return the USD cost as a ``Decimal`` (6dp). Cached tokens are billed at 10% read cost."""
    if model not in COST_TABLE:
        return Decimal("0")
    in_price, out_price = COST_TABLE[model]
    billable_input = max(input_tokens - cached_tokens, 0)
    cost = (
        billable_input * in_price / 1_000_000
        + cached_tokens * (in_price * 0.1) / 1_000_000
        + output_tokens * out_price / 1_000_000
    )
    return Decimal(f"{cost:.6f}")
