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
    cache_write_factor: float = 1.25  # 5-minute (Anthropic) or 30-minute (OpenAI) write, x input
    cache_read_factor: float = 0.1

    def prefix_factor(self, hit_rate: float) -> float:
        """Cost of a cached prefix token as a multiple of input, when `hit_rate` of requests read it
        from the cache and the rest write it."""
        return hit_rate * self.cache_read_factor + (1 - hit_rate) * self.cache_write_factor


PRICES = {
    "claude-sonnet-5-5": Price(2.00, 10.00),
    # OpenAI: cached input $0.10 (0.05x), 30-minute cache write $2.50 (1.25x), verified 2026-11-28
    "gpt-6.2-sol": Price(2.00, 10.00, cache_read_factor=0.05),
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
    usd = (tokens_in * p.input + usage.get("output_tokens", 0) * p.output) / 1_000_000
    return usd * (p.batch_factor if batch else 1.0)


def estimate(
    model: str,
    input_tokens: int,
    output_tokens: float,
    *,
    batch: bool,
    prefix_tokens: int = 0,
    prefix_factor: float = 1.0,
) -> float:
    """Dollars for one request of `input_tokens`, of which the first `prefix_tokens` are the cached
    system prompt, costing `prefix_factor` x input (see Price.prefix_factor)."""
    p = price_for(model)
    tokens_in = (input_tokens - prefix_tokens) + prefix_tokens * prefix_factor
    usd = (tokens_in * p.input + output_tokens * p.output) / 1_000_000
    return usd * (p.batch_factor if batch else 1.0)


def _cap(env: str, default: float | None) -> float | None:
    """The dollars set in environment variable `env`, else `default`."""
    raw = os.environ.get(env, "").strip()
    if not raw:
        return None if default is None else float(default)
    value = float(raw)
    if value < 0:
        raise ValueError(f"{env} must not be negative")
    return value


def budget_usd() -> float:
    """The cap on everything the labelling runs and the bake-off spend together."""
    cfg = project()["labelling"]
    return _cap(cfg["budget_env"], cfg["budget_default_usd"])


def bakeoff_budget_usd() -> float:
    """The most the bake-off may spend, inside the cap on everything."""
    cfg = project()["labelling"]
    return _cap(cfg["bakeoff_budget_env"], cfg["bakeoff_budget_default_usd"])


def judge_budgets() -> dict[str, float]:
    """Per-judge caps, e.g. OPENAI_BUDGET_USD for what that account holds. Unset and no default: none."""
    cfg = project()["labelling"]
    defaults = cfg.get("judge_budget_default_usd", {})
    caps = {judge: _cap(env, defaults.get(judge)) for judge, env in cfg.get("judge_budget_env", {}).items()}
    return {judge: cap for judge, cap in caps.items() if cap is not None}


def check_budget(
    spent: float, committed: float, new: float, cap: float, what: str = "LABEL_BUDGET_USD"
) -> None:
    """Refuse when what is spent, what is in flight, and the new estimate together pass the cap."""
    total = spent + committed + new
    if total > cap:
        raise BudgetExceeded(
            f"would reach ${total:.2f} (spent ${spent:.2f} + in flight ${committed:.2f} + "
            f"new ${new:.2f}), over the cap of ${cap:.2f} ({what})"
        )
