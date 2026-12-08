"""Prices, and what a reply cost from its real token usage. There is no spend cap: the run sends
everything, and this only reports what was paid.

Prices per 1M tokens for the normal API, verified 2026-11-25 (docs/VERIFIED.md, "Judge models").
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Price:
    input: float
    output: float
    cache_write_factor: float = 1.25  # 5-minute (Anthropic) or 30-minute (OpenAI) write, x input
    cache_read_factor: float = 0.1


PRICES = {
    "claude-sonnet-5-5": Price(2.00, 10.00),
    # OpenAI: cached input $0.10 (0.05x), 30-minute cache write $2.50 (1.25x), verified 2026-11-28
    "gpt-6.2-sol": Price(2.00, 10.00, cache_read_factor=0.05),
    # Only the comparison (eval/compare) uses these three. Opus 5.5: $4 / $20, cache reads $0.20
    # (claude-api model notes, read 2026-12-07); thinking is billed as output.
    "claude-opus-5-5": Price(4.00, 20.00, cache_read_factor=0.05),
    # The Decisions API's model: input only, output free (OpenAI pricing, read 2026-12-07)
    "gpt-6-luna": Price(0.10, 0.0),
    # TypeSafe System One: input only, output free (typesafe.ai pricing, read 2026-12-07)
    "jev-latest": Price(0.042, 0.0),
    # the fake judges are priced like the real ones so the spend lines in tests mean something
    "fake-a": Price(2.00, 10.00),
    "fake-b": Price(2.00, 10.00),
}


def price_for(model: str) -> Price:
    if model not in PRICES:
        raise KeyError(f"no verified price for model {model!r}; add it to PRICES with its source")
    return PRICES[model]


def reply_cost(usage: dict | None, model: str) -> float:
    """US dollars for one reply from its reported usage.

    `input_tokens` are the uncached ones; cache reads and writes are separate fields. That is how
    Anthropic reports usage; the OpenAI judge converts its usage to the same shape.
    """
    if not usage:
        return 0.0
    p = price_for(model)
    tokens_in = (
        usage.get("input_tokens", 0)
        + p.cache_write_factor * usage.get("cache_creation_input_tokens", 0)
        + p.cache_read_factor * usage.get("cache_read_input_tokens", 0)
    )
    return (tokens_in * p.input + usage.get("output_tokens", 0) * p.output) / 1_000_000
