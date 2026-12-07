"""The models a config can name: short names, API ids, ranks, context sizes, prices.

The shipped list (data/models.json) knows `haiku`, `sonnet`, `opus` and `fable`. A config's `models`
setting adds entries or changes fields of shipped ones. Any other name is passed to the API as it is,
so a new model works the day it ships, before the list knows it.

Ranks order models for "at least" and "at most". A model in your tiers is ranked by its place there; a
model that is not is placed among them by its rank in the list. A model with neither has no rank.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import cache
from importlib import resources
from typing import Any

PRICE_FIELDS = ("input", "output", "cache_read", "cache_write")


@cache
def shipped() -> dict[str, Any]:
    """The shipped model list file, parsed once."""
    text = resources.files("intelligent_model_router").joinpath("data", "models.json").read_text("utf-8")
    return json.loads(text)


@dataclass(frozen=True)
class Price:
    """US dollars per million tokens. `long` holds the prices for prompts above `long_above` tokens."""

    input: float
    output: float
    cache_read: float | None = None
    cache_write: float | None = None
    long_above: int | None = None
    long: Price | None = None

    @classmethod
    def read(cls, data: Mapping[str, Any]) -> Price:
        long = data.get("long")
        long_price = None
        if long:
            long_price = cls(
                input=float(long.get("input", data["input"])),
                output=float(long.get("output", data["output"])),
                cache_read=_num(long.get("cache_read", data.get("cache_read"))),
                cache_write=_num(long.get("cache_write", data.get("cache_write"))),
            )
        return cls(
            input=float(data["input"]),
            output=float(data["output"]),
            cache_read=_num(data.get("cache_read")),
            cache_write=_num(data.get("cache_write")),
            long_above=int(long["above"]) if long else None,
            long=long_price,
        )

    def for_prompt(self, prompt_tokens: int) -> Price:
        """The prices that apply to a prompt of this many tokens."""
        if self.long is not None and self.long_above is not None and prompt_tokens > self.long_above:
            return self.long
        return self

    def cost(
        self, input_tokens: int = 0, output_tokens: int = 0, cache_read: int = 0, cache_write: int = 0
    ) -> float:
        """Dollars for one request. Input tokens here are the uncached ones only."""
        p = self.for_prompt(input_tokens + cache_read + cache_write)
        read = p.cache_read if p.cache_read is not None else p.input
        write = p.cache_write if p.cache_write is not None else p.input
        total = input_tokens * p.input + output_tokens * p.output + cache_read * read + cache_write * write
        return total / 1_000_000


def _num(value: Any) -> float | None:
    return None if value is None else float(value)


@dataclass(frozen=True)
class ModelInfo:
    """One model. `known` is False for a name that is in no list: its id is the name itself."""

    name: str
    id: str
    label: str
    rank: float | None = None
    context: int | None = None
    effort: str | None = None
    price: Price | None = None
    known: bool = True


class ModelTable:
    """The shipped list with a config's `models` setting on top. `get` never fails."""

    def __init__(self, entries: Mapping[str, ModelInfo]):
        self._entries = dict(entries)

    @classmethod
    def build(cls, overrides: Mapping[str, Any] | None = None) -> ModelTable:
        """The table for a config's `models` setting. Raises ValueError listing what is incomplete."""
        table, problems = cls.build_checked(overrides)
        if problems:
            raise ValueError("; ".join(problems))
        return table

    @classmethod
    def build_checked(cls, overrides: Mapping[str, Any] | None = None) -> tuple[ModelTable, list[str]]:
        raw: dict[str, dict] = {k: dict(v) for k, v in shipped()["models"].items()}
        for name, change in (overrides or {}).items():
            if change is None:
                raw.pop(name, None)
            else:
                merged = dict(raw.get(name, {}))
                merged.update(change)
                raw[name] = merged
        entries, problems = {}, []
        for name, data in raw.items():
            if not data.get("id"):
                problems.append(f"models.{name}: needs an 'id', the model id sent to the API")
                continue
            price = data.get("price")
            if price is not None and not {"input", "output"} <= set(price):
                problems.append(f"models.{name}.price: needs both 'input' and 'output'")
                price = None
            entries[name] = ModelInfo(
                name=name,
                id=data["id"],
                label=data.get("label") or data["id"],
                rank=_num(data.get("rank")),
                context=int(data["context"]) if data.get("context") is not None else None,
                effort=data.get("effort"),
                price=Price.read(price) if price is not None else None,
            )
        return cls(entries), problems

    def get(self, name: str) -> ModelInfo:
        if name in self._entries:
            return self._entries[name]
        by_id = next((m for m in self._entries.values() if m.id == name), None)
        if by_id is not None:
            return by_id
        return ModelInfo(name=name, id=name, label=name, known=False)

    def __contains__(self, name: object) -> bool:
        return name in self._entries

    def names(self) -> list[str]:
        """Short names, weakest first; entries without a rank last, in list order."""
        ranked = sorted((m for m in self._entries.values() if m.rank is not None), key=_rank)
        return [m.name for m in ranked] + [m.name for m in self._entries.values() if m.rank is None]

    def ladder(self, tier_models: Iterable[str], others: Iterable[str] = ()) -> tuple[str, ...]:
        """Models from weakest to strongest: the tiers' order, with ranked `others` placed among them.

        A model in `others` that the tiers do not hold goes just below the first model ranked above it
        (or last, if none is). So a tier model with no rank, such as a local model, counts as weaker than
        a ranked model placed after it: "security at least sonnet" then never lets it take security
        prompts. A model with no rank that is not in the tiers is left out.
        """
        out: list[str] = []
        for m in tier_models:
            if m not in out:
                out.append(m)
        extra = sorted(
            {self.get(m) for m in others if m not in out and self.get(m).rank is not None}, key=_rank
        )
        for info in extra:
            rank = _rank(info)
            above = [i for i, name in enumerate(out) if (r := self.get(name).rank) is not None and r > rank]
            out.insert(above[0] if above else len(out), info.name)
        return tuple(out)


def _rank(info: ModelInfo) -> float:
    return info.rank if info.rank is not None else float("-inf")
