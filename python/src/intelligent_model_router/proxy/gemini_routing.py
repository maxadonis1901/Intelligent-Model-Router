"""Routing for tools that speak the Gemini API (proxy/gemini.py says what is routed and what is not).

It is served at the proxy's own address, on the paths Google's API uses (`/v1beta/...`), which are not
Anthropic's: Antigravity takes one gateway address and adds those paths itself.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from intelligent_model_router.proxy import gemini
from intelligent_model_router.proxy.plan import Side
from intelligent_model_router.proxy.routing import NoModels, ProviderRouting
from intelligent_model_router.proxy.targets import ALIAS, Target

DEFAULT_UPSTREAM = "https://generativelanguage.googleapis.com"
EFFORT_KEY = "thinking_level"


class GeminiRouting(ProviderRouting):
    """The Gemini side of one proxy. Safe across threads."""

    name = "gemini"
    client = "gemini"
    effort_key = EFFORT_KEY

    def _side(self) -> Side:
        return Side(
            upstream=self.upstream,
            target=self.target,
            reason_for=gemini.reason_for,
            event_reason=gemini.event_reason,
            usage=gemini.Usage,
            next_model=self.next_model,
            mark=self.mark,
            headers=gemini.with_key if self.provider.owns(self.target.host) else list,
        )

    def body(self, request: gemini.Request, target: Target) -> dict:
        return gemini.with_model(request.body, target, self.provider.fit_effort)

    def encode(self, body: Mapping[str, Any]) -> bytes:
        return gemini.encode(body)

    def estimate_tokens(self, request: gemini.Request) -> int:
        return gemini.estimate_tokens(request)

    def path(self, call: gemini.Call, model: str) -> str:
        """The address of `call` for a model id, in the form the upstream knows."""
        return call.path(model, cloud=not self.provider.owns(self.target.host))

    def id_for(self, name: str) -> str:
        """The model id behind `imr` (the default model's) or a short name. Raises NoModels."""
        self.proxy.reload_if_changed()
        found = self.targets()
        if not found:
            raise NoModels(self)
        level = self._usable(self._default(found) if name == ALIAS else name, found)
        return found[level].id

    def path_for(self, call: gemini.Call, level: str) -> str | None:
        """The address of `call` for the model behind `level`; None when the level has none any more."""
        target = self.targets().get(level)
        return self.path(call, target.id) if target is not None else None


__all__ = ["DEFAULT_UPSTREAM", "EFFORT_KEY", "GeminiRouting", "NoModels"]
