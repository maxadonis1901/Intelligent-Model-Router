"""What the proxy decided for one request, and the small records every API's routing shares."""

from __future__ import annotations

import threading
from collections import OrderedDict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from intelligent_model_router.proxy.fallback import Reason
from intelligent_model_router.proxy.stream import Event
from intelligent_model_router.proxy.upstream import Target, Upstream
from intelligent_model_router.router import Route
from intelligent_model_router.session import Session


@dataclass
class Conversation:
    session: Session
    client: str | None  # the Claude Code session it belongs to, or "openai", "chatgpt" or "gemini"
    seen: float
    route: Route | None = None
    last_typed: str | None = None  # the typed request last routed, to tell a retry from a new prompt


@dataclass
class Plan:
    """What to send for one request.

    `action` is one of:
      route    a typed prompt, sent to the model routing chose
      follow   the rest of its task, kept on the same model
      alias    (OpenAI, Gemini) a short name the tool asked for by name, sent as its mapped id
      default  (OpenAI, Gemini) the model `imr` while routing is off: the default model answers
      shadow   shadow mode: decided and logged, the request goes on as it would without routing
      pass     sent on unchanged
    """

    action: str
    why: str
    model: str | None = None  # the short name the request goes to (the request's own when passed)
    body: dict | None = None  # the body to send; None sends the request's own bytes
    conversation: Conversation | None = None
    route: Route | None = None
    asked: str | None = None  # the short name of the model the tool asked for
    shadowed: str | None = None  # in shadow mode, the action routing would have taken

    @property
    def changes(self) -> bool:
        """Whether the proxy chose the model (a reply then names it in the `x-imr-model` header)."""
        return self.action in ("route", "follow", "alias", "default")


@dataclass(frozen=True)
class Side:
    """One API the proxy sends requests on to, and how to read its replies."""

    upstream: Upstream
    target: Target
    reason_for: Callable[[int, Any], Reason | None]  # (status, error body) -> why another model should answer
    event_reason: Callable[[Event], Reason | None]  # the same for a stream's first event
    usage: Callable[[], Any]  # a fresh token counter for one reply
    next_model: Callable[[str, list[str], Reason], str | None]  # (failed, tried, why) -> the next to try
    mark: Callable[[str, Reason, str | None], None]  # (model, why, the id that failed if not the table's)
    # (model, the id refused) -> True when the version routing uses for the model is worth trying instead
    try_listed: Callable[[str, str | None], bool] = lambda model, sent: False
    # the headers to send on, as this API wants them
    headers: Callable[[Iterable[tuple[str, str]]], list[tuple[str, str]]] = list


class Unavailable:
    """Models an account could not use lately, skipped until `remember` seconds have passed."""

    def __init__(self, remember: float, clock: Callable[[], float]):
        self.remember = remember
        self._clock = clock
        self._until: dict[str, float] = {}
        self._lock = threading.Lock()

    def current(self) -> set[str]:
        now = self._clock()
        with self._lock:
            for name in [n for n, until in self._until.items() if until <= now]:
                del self._until[name]
            return set(self._until)

    def add(self, name: str) -> bool:
        """Remember `name`; False when nothing is remembered (`remember_minutes` is 0)."""
        if self.remember <= 0:
            return False
        with self._lock:
            self._until[name] = self._clock() + self.remember
        return True


def bounded_put(store: OrderedDict, key: Any, value: Any, limit: int = 512) -> None:
    store.pop(key, None)
    store[key] = value
    while len(store) > limit:
        store.popitem(last=False)


def forget_idle(store: OrderedDict[Any, Conversation], now: float, idle: float) -> None:
    """Drop the conversations not seen for `idle` seconds (the oldest are first). Under the caller's lock."""
    while store:
        oldest = next(iter(store.values()))
        if now - oldest.seen < idle:
            break
        store.popitem(last=False)


__all__ = ["Conversation", "Plan", "Side", "Unavailable", "bounded_put", "forget_idle"]
