"""Routing for tools that speak the OpenAI API (proxy/openai.py says what is routed and what is not).

The same router, settings, model and status as Claude Code's side; only the model names differ. The
short names (haiku, sonnet, opus, fable) are mapped to the upstream's model ids in `proxy.openai.models`:

    imr openai models haiku=gpt-5-mini sonnet=gpt-5 opus=gpt-5-pro

A short name with no id is never chosen: routing picks the nearest one that has an id, a stronger one
first. A model the key may not use is answered by its fallback (`fallbacks`), else by the nearest one
that has an id; a busy one only by its fallback, as on Claude Code's side.
"""

from __future__ import annotations

import logging
import ssl
import threading
from collections import OrderedDict
from collections.abc import Collection, Mapping
from typing import TYPE_CHECKING, Any

from intelligent_model_router.proxy import openai
from intelligent_model_router.proxy.fallback import Reason
from intelligent_model_router.proxy.plan import (
    Conversation,
    Plan,
    Side,
    Unavailable,
    bounded_put,
    forget_idle,
)
from intelligent_model_router.proxy.upstream import Target, Upstream

if TYPE_CHECKING:
    from intelligent_model_router.proxy.server import Proxy

logger = logging.getLogger("intelligent_model_router")

DEFAULT_UPSTREAM = "https://api.openai.com/v1"
CLIENT = "openai"  # the name its decisions are shown under in `imr status`
MAX_CONVERSATIONS = 256
MAX_RESPONSES = 4096  # Responses ids remembered, for `previous_response_id`
CONVERSATION_IDLE = 24 * 3600.0


class NoModels(Exception):
    """The model `imr` was asked for, but no short name has an OpenAI model id yet."""

    def __init__(self) -> None:
        super().__init__(
            "imr has no OpenAI models to choose from yet. Name one for each level, for example: "
            "imr openai models haiku=gpt-5-mini sonnet=gpt-5 opus=gpt-5-pro "
            "(or set proxy.openai.models in your settings). The proxy picks them up at once."
        )


class OpenAIRouting:
    """The OpenAI side of one proxy. Safe across threads."""

    def __init__(self, proxy: Proxy, upstream: Target | str, *, ssl_context: ssl.SSLContext | None = None):
        self.proxy = proxy
        self.target = upstream if isinstance(upstream, Target) else Target.parse(upstream)
        self.upstream = Upstream(self.target, context=ssl_context)
        self._skip = Unavailable(proxy.remember, proxy.clock)
        self._lock = threading.Lock()
        self._conversations: OrderedDict[tuple, Conversation] = OrderedDict()
        self._responses: OrderedDict[str, tuple] = OrderedDict()  # Responses id -> conversation key
        self.side = Side(
            upstream=self.upstream,
            target=self.target,
            reason_for=openai.reason_for,
            event_reason=openai.event_reason,
            usage=openai.Usage,
            next_model=self.next_model,
            mark=self.mark,
        )

    # ------------------------------------------------------------------------------- the settings

    def targets(self) -> dict[str, openai.Target]:
        """`proxy.openai.models`, read from the settings in use now (a reload applies at once)."""
        settings = self.proxy.router.config["proxy"].get("openai") or {}
        return openai.targets(settings.get("models"))

    def names(self) -> list[str]:
        """The model names a tool may ask for: `imr`, then each mapped short name."""
        self.proxy.reload_if_changed()
        return [openai.ALIAS, *self.targets()]

    def describe(self) -> dict[str, Any]:
        """For `/_imr/status` and `imr openai`."""
        targets = self.targets()
        ladder = self.proxy.router.policy.ladder
        return {
            "upstream": str(self.target),
            "models": {name: t.id for name, t in targets.items()},
            "unmapped": [m for m in ladder if m not in targets],
            "unavailable": sorted(self.unavailable()),
        }

    # ------------------------------------------------------------------------------- planning

    def plan(self, request: openai.Request, control: Any) -> Plan:
        """What to send. Raises NoModels for `imr` with nothing mapped; anything else it raises means
        routing failed, and the caller sends the request to the default model (`fail_open`)."""
        # Before anything reads the map: `imr openai models` while the proxy runs applies at once, and the
        # first request after it would otherwise be refused as having no models.
        self.proxy.reload_if_changed()
        targets = self.targets()
        if request.model != openai.ALIAS:
            target = targets.get(request.model)
            if target is None:
                return Plan("pass", "a model the tool named itself")
            why = f"{request.model} is imr's name for {target.id}"
            return Plan("alias", why, request.model, self._body(request, target), asked=request.model)
        if not targets:
            raise NoModels
        default = self._default(targets)
        if not control.enabled:
            return self._to_default(
                request, targets, "routing is off (imr off), so the default model answers"
            )
        plan = self._plan(request, control, targets)
        plan.asked = default
        if self.proxy.shadow and plan.action in ("route", "follow"):
            # The conversation keeps the model routing would use, so the decisions logged are the ones the
            # proxy would make; the request goes to the default model, as it would without routing.
            return Plan(
                "shadow",
                f"shadow mode, would send to {plan.model}: {plan.why}",
                default,
                self._body(request, targets[default]),
                conversation=plan.conversation,
                route=plan.route,
                asked=default,
                shadowed=plan.action,
            )
        return plan

    def fail_open(self, request: openai.Request) -> Plan:
        """When routing fails: `imr` goes to the default model (the upstream has no model called imr), and
        anything else goes on unchanged."""
        targets = self.targets()
        if request.model == openai.ALIAS and targets:
            return self._to_default(request, targets, "routing failed, so the default model answers")
        return Plan("pass", "routing failed, so the request goes on unchanged")

    def _plan(self, request: openai.Request, control: Any, targets: dict[str, openai.Target]) -> Plan:
        key = self._key(request)
        with self._lock:
            forget_idle(self._conversations, self.proxy.clock(), CONVERSATION_IDLE)
            conversation = self._conversations.get(key)
            if conversation is not None:
                conversation.seen = self.proxy.clock()
                self._conversations.move_to_end(key)

        if request.typed is None:
            if conversation is not None and conversation.session.model is not None:
                model = self._usable(conversation.session.model, targets)
                body = self._body(request, targets[model])
                why = "the rest of a task keeps its model"
                return Plan("follow", why, model, body, conversation, conversation.route)
            if request.last_typed is None:
                return self._to_default(request, targets, "nothing typed to route on")
            # A task the proxy has not seen (it was restarted, say): routed on what was typed last.
        elif conversation is not None and conversation.last_typed == request.turn:
            model = self._usable(conversation.session.model or self._default(targets), targets)
            body = self._body(request, targets[model])
            return Plan(
                "follow", "the tool sent the same prompt again", model, body, conversation, conversation.route
            )

        proxy = self.proxy
        if conversation is None:
            conversation = Conversation(proxy.router.session(), CLIENT, proxy.clock())
            with self._lock:
                bounded_put(self._conversations, key, conversation, MAX_CONVERSATIONS)
        session = conversation.session
        if control.pin:
            session.pin(control.pin)
        else:
            session.unpin()
        known = session.context_tokens if session.prompts else 0
        size = None if known else openai.estimate_tokens(request)
        ladder = proxy.router.policy.ladder
        blocked = {m for m in ladder if m not in targets} | self.unavailable()
        text = request.typed or request.last_typed or ""
        route = session.route(text, context_tokens=size, unavailable=blocked)
        model = self._usable(route.model, targets)
        why = route.reason or "routed"
        if model != route.model:
            missing = "may not be used with this key" if route.model in targets else "has no OpenAI model set"
            why += f"; {route.model} {missing}, so {model}"
        with self._lock:
            conversation.route = route
            conversation.last_typed = request.turn
        proxy.prompted()
        proxy.publish(conversation, route, model=model)
        return Plan("route", why, model, self._body(request, targets[model]), conversation, route)

    def _key(self, request: openai.Request) -> tuple:
        """The conversation a request belongs to: the one whose reply it continues (Responses), else its
        tool's conversation id and its first user message."""
        if request.continues:
            with self._lock:
                key = self._responses.get(request.continues)
            if key is not None:
                return key
        return (request.api, request.thread, request.first)

    def _to_default(self, request: openai.Request, targets: dict[str, openai.Target], why: str) -> Plan:
        model = self._usable(self._default(targets), targets)
        return Plan("default", why, model, self._body(request, targets[model]), asked=model)

    def _default(self, targets: Mapping[str, openai.Target]) -> str:
        return self._nearest(self.proxy.router.config["default_model"], targets)

    def _nearest(self, model: str, targets: Mapping[str, openai.Target], skip: Collection[str] = ()) -> str:
        """`model` if it has an id, else the nearest one that has (stronger first); `targets` is not empty."""
        name = self.proxy.router.policy.table.get(model).name
        usable = [m for m in targets if m not in skip] or list(targets)
        if name in usable:
            return name
        ladder = list(self.proxy.router.policy.ladder)
        if name in ladder:
            i = ladder.index(name)
            order = ladder[i + 1 :] + ladder[:i][::-1]
        else:
            order = ladder[::-1]
        return next((m for m in order if m in usable), usable[0])

    def _usable(self, model: str, targets: Mapping[str, openai.Target]) -> str:
        """`model`, or what to use instead if it has no id or is known to be unavailable."""
        skip = self.unavailable()
        if model in skip:
            model = self.next_model(model, [], "unavailable") or model
        return self._nearest(model, targets, skip)

    @staticmethod
    def _body(request: openai.Request, target: openai.Target) -> dict | None:
        body = openai.with_model(request.body, request.api, target)
        return None if body == request.body else body

    def body_for(self, request: openai.Request, model: str) -> bytes | None:
        """The request for `model` (after a fallback), or None if it cannot be written."""
        target = self.targets().get(model)
        if target is None:
            return None
        try:
            return openai.encode(openai.with_model(request.body, request.api, target))
        except (ValueError, UnicodeEncodeError):
            logger.warning("the request for %s could not be written, so there is no fallback", model)
            return None

    # ------------------------------------------------------------------------------- availability

    def unavailable(self) -> set[str]:
        return self._skip.current()

    def mark(self, model: str, reason: Reason, sent_id: str | None = None) -> None:
        if reason == "unavailable" and self._skip.add(model):
            self.proxy.note_status(openai_unavailable=sorted(self.unavailable()))

    def next_model(self, model: str, tried: list[str], reason: Reason | None = None) -> str | None:
        """The model to try after `model` failed: the next in its fallback chain that has an id here and
        is not known to fail. When the chain has none and the key may not use `model` at all, the nearest
        model that has an id (a stronger one first): one the key cannot use would refuse every prompt."""
        targets = self.targets()
        skip = {*tried, *self.unavailable(), model}
        unmapped = [m for m in self.proxy.router.policy.ladder if m not in targets]
        chained = self.proxy.router.policy.next_fallback(model, [*skip, *unmapped])
        if chained is not None or reason != "unavailable":
            return chained
        left = {name: target for name, target in targets.items() if name not in skip}
        return self._nearest(model, left) if left else None

    # ------------------------------------------------------------------------------- after the reply

    def answered(self, plan: Plan, model: str, usage: openai.Usage, fallback: str | None) -> None:
        if plan.conversation is not None and usage.response_id:
            with self._lock:
                key = next((k for k, c in self._conversations.items() if c is plan.conversation), None)
                if key is not None:
                    bounded_put(self._responses, usage.response_id, key, MAX_RESPONSES)
        if plan.action in ("route", "follow", "shadow"):
            self.proxy.answered(plan, model, usage, fallback, api="openai")

    def close(self) -> None:
        self.upstream.close()


__all__ = ["CLIENT", "DEFAULT_UPSTREAM", "NoModels", "OpenAIRouting"]
