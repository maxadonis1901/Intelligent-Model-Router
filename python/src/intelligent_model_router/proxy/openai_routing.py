"""Routing for tools that speak the OpenAI API (proxy/openai.py says what is routed and what is not).

Two upstreams use it, each with its own prefix on the proxy:

    /openai/v1    `proxy.openai.upstream` (OpenAI's API unless you set another), paid by API key
    /chatgpt/v1   the API behind Codex when you sign in with ChatGPT, paid by your ChatGPT plan

Both send the sign-in on as it came: the proxy has no key of its own and stores none.
"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Mapping
from typing import Any

from intelligent_model_router.proxy import openai
from intelligent_model_router.proxy.plan import Plan, Side, bounded_put
from intelligent_model_router.proxy.routing import NoModels, ProviderRouting
from intelligent_model_router.proxy.targets import Target

DEFAULT_UPSTREAM = "https://api.openai.com/v1"
CHATGPT_UPSTREAM = "https://chatgpt.com/backend-api/codex"
CLIENT = "openai"  # the name its decisions are shown under in `imr status`
MAX_RESPONSES = 4096  # Responses ids remembered, for `previous_response_id`
MODEL_HEADER = "openai-model"  # the reply's header that names the model that answered


class OpenAIRouting(ProviderRouting):
    """The OpenAI side of one proxy. Safe across threads."""

    name = "openai"
    client = CLIENT

    def __init__(self, *args: Any, **kwargs: Any):
        self._responses: OrderedDict[str, tuple] = OrderedDict()  # Responses id -> conversation key
        super().__init__(*args, **kwargs)

    def _side(self) -> Side:
        return Side(
            upstream=self.upstream,
            target=self.target,
            reason_for=openai.reason_for,
            event_reason=openai.event_reason,
            usage=openai.Usage,
            next_model=self.next_model,
            mark=self.mark,
        )

    def body(self, request: openai.Request, target: Target) -> dict:
        return openai.with_model(request.body, request.api, target, self.provider.fit_effort)

    def encode(self, body: Mapping[str, Any]) -> bytes:
        return openai.encode(body)

    def estimate_tokens(self, request: openai.Request) -> int:
        return openai.estimate_tokens(request)

    def _key(self, request: openai.Request) -> tuple:
        """The conversation a request belongs to: the one whose reply it continues (Responses), else its
        tool's conversation id and its first user message."""
        if request.continues:
            with self._lock:
                key = self._responses.get(request.continues)
            if key is not None:
                return key
        return super()._key(request)

    def reply_headers(self, asked: str, model: str, headers: list[tuple[str, str]]) -> list[tuple[str, str]]:
        """The reply's headers for the tool. The one naming the model that answered says the name the tool
        asked for when that is the model imr sent: Codex compares the two, and takes a difference to mean
        OpenAI moved the request to another model. When OpenAI really did, the header is left as it is."""
        target = self.targets().get(model)
        if target is None:
            return headers
        sent = self.provider.find(target.id)

        def same(value: str) -> bool:
            return value == target.id or (sent is not None and self.provider.find(value) is sent)

        return [(k, asked if k.lower() == MODEL_HEADER and same(v) else v) for k, v in headers]

    def answered(self, plan: Plan, model: str, usage: openai.Usage, fallback: str | None) -> None:
        if plan.conversation is not None and usage.response_id:
            with self._lock:
                key = next((k for k, c in self._conversations.items() if c is plan.conversation), None)
                if key is not None:
                    bounded_put(self._responses, usage.response_id, key, MAX_RESPONSES)
        super().answered(plan, model, usage, fallback)


class ChatGPTRouting(OpenAIRouting):
    """Codex signed in with ChatGPT. It uses your `proxy.openai.models` when they are OpenAI's own ids;
    names that belong to another upstream (a gateway, a local server) mean nothing here."""

    client = "chatgpt"

    def targets(self) -> dict[str, Target]:
        found = super().targets()
        if self.provider.owns(self.proxy.openai.target.host):
            return found
        ladder = self.proxy.router.policy.ladder
        return {level: Target(model) for level, model in self.provider.tiers.items() if level in ladder}


__all__ = [
    "CHATGPT_UPSTREAM",
    "CLIENT",
    "DEFAULT_UPSTREAM",
    "ChatGPTRouting",
    "NoModels",
    "OpenAIRouting",
]
