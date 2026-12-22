"""Models from other companies: which GPT and which Gemini model stands for each of imr's levels.

The levels are the same everywhere (`haiku`, `sonnet`, `opus`, `fable`, weakest to strongest). On the
proxy's OpenAI and Gemini sides each one means a model of that company (data/providers.json). Your own
choice, in `proxy.openai.models` or `proxy.gemini.models`, takes the place of the shipped one.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from importlib import resources
from typing import Any

from intelligent_model_router.models import Price

NAMES = ("openai", "gemini")

# Reasoning efforts (Gemini calls them thinking levels), from least to most.
EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra", "persistent")
_DATED = re.compile(r"-\d{4}-\d{2}-\d{2}$|-\d{8}$")


@dataclass(frozen=True)
class ProviderModel:
    """One model of another company. `efforts` is empty when the ones it takes are not known."""

    id: str
    label: str
    context: int | None = None
    efforts: tuple[str, ...] = ()
    price: Price | None = None


@dataclass(frozen=True)
class Provider:
    name: str
    label: str
    hosts: tuple[str, ...]  # the company's own API hosts, where the shipped ids are known to exist
    tiers: Mapping[str, str]  # imr's level -> model id
    models: Mapping[str, ProviderModel]
    updated: str

    def find(self, model_id: str) -> ProviderModel | None:
        """The model `model_id` names, also as a dated version (gpt-6-luna-2026-10-01), or None."""
        name = model_id.removeprefix("models/")
        return self.models.get(name) or self.models.get(_DATED.sub("", name))

    def label_of(self, model_id: str) -> str:
        found = self.find(model_id)
        return found.label if found else model_id

    def price(self, model_id: str) -> Price | None:
        found = self.find(model_id)
        return found.price if found else None

    def owns(self, host: str) -> bool:
        """Whether `host` is the company's own API, not a gateway or a local server."""
        return host.lower() in self.hosts

    def fit_effort(self, model_id: str, effort: str) -> str:
        """`effort` if the model takes it, else the closest one it takes (the higher of two as close).

        One effort is set for a whole conversation, but the models differ: `max` is refused by some, `none`
        by others. A model or an effort that is not known is left alone.
        """
        found = self.find(model_id)
        wanted = effort.lower()
        if found is None or not found.efforts or wanted in found.efforts or wanted not in EFFORTS:
            return effort
        at = EFFORTS.index(wanted)
        return min(found.efforts, key=lambda e: (abs(EFFORTS.index(e) - at), -EFFORTS.index(e)))


@cache
def _data() -> dict[str, Any]:
    text = resources.files("intelligent_model_router").joinpath("data", "providers.json").read_text("utf-8")
    return json.loads(text)


@cache
def provider(name: str) -> Provider:
    """`openai` or `gemini`, as shipped."""
    data = _data()
    if name not in NAMES:
        raise ValueError(f"unknown provider '{name}'; use one of {', '.join(NAMES)}")
    entry = data[name]
    models = {
        model_id: ProviderModel(
            id=model_id,
            label=m["label"],
            context=m.get("context"),
            efforts=tuple(m.get("efforts") or ()),
            price=Price.read(m["price"]) if m.get("price") else None,
        )
        for model_id, m in entry["models"].items()
    }
    return Provider(
        name=name,
        label=entry["label"],
        hosts=tuple(entry["hosts"]),
        tiers=dict(entry["tiers"]),
        models=models,
        updated=data["updated"],
    )


__all__ = ["EFFORTS", "NAMES", "Provider", "ProviderModel", "provider"]
