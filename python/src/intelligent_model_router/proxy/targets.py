"""What each of imr's levels means at another company's API: a model id, and the effort to send with it."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

ALIAS = "imr"  # the model name that asks the proxy to choose
OWNER = "intelligent-model-router"


class _Keep:
    """The request's own effort stays, moved to the closest one the chosen model takes."""

    def __repr__(self) -> str:
        return "KEEP"


KEEP: Any = _Keep()


@dataclass(frozen=True)
class Target:
    """What one short name means at the upstream: its model id, and the effort to send.

    `effort` is KEEP (send the request's own), None (remove it: the model takes none) or a value.
    """

    id: str
    effort: Any = KEEP


def targets(setting: Mapping[str, Any] | None, effort_key: str = "reasoning_effort") -> dict[str, Target]:
    """A `models` setting read: a short name is mapped to an id, or to {id, <effort_key>}."""
    out: dict[str, Target] = {}
    for name, value in (setting or {}).items():
        if isinstance(value, str) and value:
            out[name] = Target(value)
        elif isinstance(value, Mapping) and isinstance(value.get("id"), str) and value["id"]:
            out[name] = Target(value["id"], value.get(effort_key, KEEP))
    return out


__all__ = ["ALIAS", "KEEP", "OWNER", "Target", "targets"]
