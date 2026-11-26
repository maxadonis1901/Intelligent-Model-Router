"""Prices, the cost of a reply from its real token usage, and the hard spend cap.

Prices per 1M tokens, verified 2026-11-25 (docs/VERIFIED.md, "Judge models"). Batch is half price.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from ..shared import project


@dataclass(frozen=True)
class Price:
    input: float
    output: float
    batch_factor: float = 0.5
    cache_write_factor: float = 1.25  # Anthropic 5-minute cache write, as a multiple of input
    cache_read_factor: float = 0.1


PRICES = {
    "claude-sonnet-5-5": Price(2.00, 10.00),
    "gpt-6.2-sol": Price(2.00, 10.00),
    # the fake judge is priced like the real ones so budget tests mean something
    "fake-a": Price(2.00, 10.00),
    "fake-b": Price(2.00, 10.00),
}


class BudgetExceeded(RuntimeError):
    pass


def price_for(model: str) -> Price:
    if model not in PRICES:
        raise KeyError(f"no verified price for model {model!r}; add it to PRICES with its source")
    return PRICES[model]


def reply_cost(usage: dict | None, model: str, *, batch: bool) -> float:
    """US dollars for one reply from its reported usage.

    OpenAI counts cached tokens inside input_tokens; they are charged at the full rate here, which can
    only overstate the cost. Anthropic reports cache reads and writes separately.
    """
    if not usage:
        return 0.0
    p = price_for(model)
    tokens_in = (
        usage.get("input_tokens", 0)
        + p.cache_write_factor * usage.get("cache_creation_input_tokens", 0)
        + p.cache_read_factor * usage.get("cache_read_input_tokens", 0)
    )
    usd = (tokens_in * p.input + usage.get("output_tokens", 0) * p.output) / 1_000_000
    return usd * (p.batch_factor if batch else 1.0)


def estimate(model: str, input_tokens: int, output_tokens: float, *, batch: bool) -> float:
    return reply_cost({"input_tokens": input_tokens, "output_tokens": output_tokens}, model, batch=batch)


def budget_usd() -> float:
    cfg = project()["labelling"]
    raw = os.environ.get(cfg["budget_env"], "").strip()
    if not raw:
        return float(cfg["budget_default_usd"])
    value = float(raw)
    if value < 0:
        raise ValueError(f"{cfg['budget_env']} must not be negative")
    return value


def check_budget(spent: float, committed: float, new: float, cap: float) -> None:
    """Refuse when what is spent, what is in flight, and the new estimate together pass the cap."""
    total = spent + committed + new
    if total > cap:
        raise BudgetExceeded(
            f"would reach ${total:.2f} (spent ${spent:.2f} + in flight ${committed:.2f} + "
            f"new ${new:.2f}), over the cap of ${cap:.2f}"
        )
