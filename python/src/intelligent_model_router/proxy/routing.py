"""Routing for another company's models: what the proxy's OpenAI and Gemini sides share.

The same router, settings, model and status as Claude Code's side; only the model names differ. Each of
imr's levels (haiku, sonnet, opus, fable) means one of the company's models:

- the ones you name in `proxy.<side>.models`, or, when you name none,
- the ones imr ships (data/providers.json), as long as the upstream is the company's own API. A gateway
  or a local server has names of its own, so there they have to be given.

A level with no model is never chosen: routing picks the nearest one that has a model, a stronger one
first. A model the key may not use is answered by its fallback (`fallbacks`), else by the nearest one
that has a model; a busy one only by its fallback, as on Claude Code's side.
"""

from __future__ import annotations

import logging
import ssl
import threading
from collections import OrderedDict
from collections.abc import Collection, Mapping
from typing import TYPE_CHECKING, Any

from intelligent_model_router.models import Price
from intelligent_model_router.providers import Provider, provider
from intelligent_model_router.proxy.fallback import Reason
from intelligent_model_router.proxy.plan import (
    Conversation,
    Plan,
    Side,
    Unavailable,
    bounded_put,
    forget_idle,
)
from intelligent_model_router.proxy.targets import ALIAS, Target, targets
from intelligent_model_router.proxy.upstream import Target as Address
from intelligent_model_router.proxy.upstream import Upstream

if TYPE_CHECKING:
    from intelligent_model_router.proxy.server import Proxy

logger = logging.getLogger("intelligent_model_router")

MAX_CONVERSATIONS = 256
CONVERSATION_IDLE = 24 * 3600.0


class NoModels(Exception):
    """The model `imr` was asked for, but no level has a model at this upstream yet."""

    def __init__(self, side: ProviderRouting) -> None:
        ids = " ".join(f"{level}={model}" for level, model in side.provider.tiers.items())
        super().__init__(
            f"imr does not know which models {side.target} has. Name one for each level, for example: "
            f"imr {side.name} models {ids} "
            f"(or set proxy.{side.name}.models in your settings). The proxy picks them up at once."
        )


def chosen_targets(
    config: Mapping[str, Any], company: Provider, host: str, ladder: Collection[str], effort_key: str
) -> dict[str, Target]:
    """What each level means at `host`: your own `models` setting, else the shipped models there."""
    settings = config["proxy"].get(company.name) or {}
    own = targets(settings.get("models"), effort_key)
    if own:
        return own
    if not company.owns(host):
        return {}
    return {level: Target(model) for level, model in company.tiers.items() if level in ladder}


class ProviderRouting:
    """One company's side of one proxy. Safe across threads.

    A subclass says how its API's requests and replies are read (`openai_routing.py`,
    `gemini_routing.py`).
    """

    name = ""  # the side: its settings are `proxy.<name>`, and its usage records say `api: <name>`
    client = ""  # what its decisions are shown under in `imr status`
    effort_key = "reasoning_effort"

    def __init__(self, proxy: Proxy, upstream: Address | str, *, ssl_context: ssl.SSLContext | None = None):
        self.proxy = proxy
        self.provider = provider(self.name)
        self.target = upstream if isinstance(upstream, Address) else Address.parse(upstream)
        self.upstream = Upstream(self.target, context=ssl_context)
        self._skip = Unavailable(proxy.remember, proxy.clock)
        self._lock = threading.Lock()
        self._conversations: OrderedDict[tuple, Conversation] = OrderedDict()
        self.side = self._side()

    # ------------------------------------------------------------------------------- the API's own

    def _side(self) -> Side:
        """How this API's replies are read."""
        raise NotImplementedError

    def body(self, request: Any, target: Target) -> dict:
        """The request's body for `target`."""
        raise NotImplementedError

    def encode(self, body: Mapping[str, Any]) -> bytes:
        raise NotImplementedError

    def estimate_tokens(self, request: Any) -> int:
        """A rough size of what comes before the new prompt."""
        raise NotImplementedError

    def _key(self, request: Any) -> tuple:
        """The conversation a request belongs to."""
        return (request.api, request.thread, request.first)

    # ------------------------------------------------------------------------------- the settings

    def targets(self) -> dict[str, Target]:
        """What each level means here, read from the settings in use now (a reload applies at once)."""
        router = self.proxy.router
        return chosen_targets(
            router.config, self.provider, self.target.host, router.policy.ladder, self.effort_key
        )

    def names(self) -> list[str]:
        """The model names a tool may ask for: `imr`, then each short name that has a model."""
        self.proxy.reload_if_changed()
        return [ALIAS, *self.targets()]

    def ids(self) -> list[str]:
        """The model ids that may answer for `imr`, the default model's first; empty when none has one."""
        found = self.targets()
        if not found:
            return []
        first = found[self._default(found)].id
        return [first, *(t.id for t in found.values() if t.id != first)]

    def describe(self) -> dict[str, Any]:
        """For `/_imr/status` and the command line."""
        found = self.targets()
        return {
            "upstream": str(self.target),
            "models": {name: t.id for name, t in found.items()},
            "unmapped": [m for m in self.proxy.router.policy.ladder if m not in found],
            "unavailable": sorted(self.unavailable()),
        }

    def price(self, level: str) -> Price | None:
        """What the model behind `level` costs, for the prompt cache maths; None when not known."""
        target = self.targets().get(level)
        return self.provider.price(target.id) if target is not None else None

    # ------------------------------------------------------------------------------- planning

    def plan(self, request: Any, control: Any) -> Plan:
        """What to send. Raises NoModels for `imr` with nothing mapped; anything else it raises means
        routing failed, and the caller sends the request to the default model (`fail_open`)."""
        # Before anything reads the map: naming models while the proxy runs applies at once, and the
        # first request after it would otherwise be refused as having no models.
        self.proxy.reload_if_changed()
        found = self.targets()
        if request.model != ALIAS:
            target = found.get(request.model)
            if target is None:
                return Plan("pass", "a model the tool named itself")
            why = f"{request.model} is imr's name for {target.id}"
            return Plan("alias", why, request.model, self._changed(request, target), asked=request.model)
        if not found:
            raise NoModels(self)
        default = self._default(found)
        if not control.enabled:
            return self._to_default(request, found, "routing is off (imr off), so the default model answers")
        plan = self._plan(request, control, found)
        plan.asked = default
        if self.proxy.shadow and plan.action in ("route", "follow"):
            # The conversation keeps the model routing would use, so the decisions logged are the ones the
            # proxy would make; the request goes to the default model, as it would without routing.
            return Plan(
                "shadow",
                f"shadow mode, would send to {plan.model}: {plan.why}",
                default,
                self._changed(request, found[default]),
                conversation=plan.conversation,
                route=plan.route,
                asked=default,
                shadowed=plan.action,
            )
        return plan

    def fail_open(self, request: Any) -> Plan:
        """When routing fails: `imr` goes to the default model (the upstream has no model called imr), and
        anything else goes on unchanged."""
        found = self.targets()
        if request.model == ALIAS and found:
            return self._to_default(request, found, "routing failed, so the default model answers")
        return Plan("pass", "routing failed, so the request goes on unchanged")

    def _plan(self, request: Any, control: Any, found: dict[str, Target]) -> Plan:
        key = self._key(request)
        with self._lock:
            forget_idle(self._conversations, self.proxy.clock(), CONVERSATION_IDLE)
            conversation = self._conversations.get(key)
            if conversation is not None:
                conversation.seen = self.proxy.clock()
                self._conversations.move_to_end(key)

        if request.typed is None:
            if conversation is not None and conversation.session.model is not None:
                model = self._usable(conversation.session.model, found)
                body = self._changed(request, found[model])
                why = "the rest of a task keeps its model"
                return Plan("follow", why, model, body, conversation, conversation.route)
            if request.last_typed is None:
                return self._to_default(request, found, "nothing typed to route on")
            # A task the proxy has not seen (it was restarted, say): routed on what was typed last.
        elif conversation is not None and conversation.last_typed == request.turn:
            model = self._usable(conversation.session.model or self._default(found), found)
            body = self._changed(request, found[model])
            return Plan(
                "follow", "the tool sent the same prompt again", model, body, conversation, conversation.route
            )

        proxy = self.proxy
        if conversation is None:
            conversation = Conversation(proxy.router.session(prices=self.price), self.client, proxy.clock())
            with self._lock:
                bounded_put(self._conversations, key, conversation, MAX_CONVERSATIONS)
        session = conversation.session
        if control.pin:
            session.pin(control.pin)
        else:
            session.unpin()
        known = session.context_tokens if session.prompts else 0
        size = None if known else self.estimate_tokens(request)
        blocked = {m for m in proxy.router.policy.ladder if m not in found} | self.unavailable()
        text = request.typed or request.last_typed or ""
        route = session.route(text, context_tokens=size, unavailable=blocked)
        model = self._usable(route.model, found)
        why = route.reason or "routed"
        if model != route.model:
            missing = (
                "may not be used with this key"
                if route.model in found
                else f"has no {self.provider.label} model set"
            )
            why += f"; {route.model} {missing}, so {model}"
        with self._lock:
            conversation.route = route
            conversation.last_typed = request.turn
        proxy.prompted()
        proxy.publish(conversation, route, model=model)
        return Plan("route", why, model, self._changed(request, found[model]), conversation, route)

    def _to_default(self, request: Any, found: dict[str, Target], why: str) -> Plan:
        model = self._usable(self._default(found), found)
        return Plan("default", why, model, self._changed(request, found[model]), asked=model)

    def _default(self, found: Mapping[str, Target]) -> str:
        return self._nearest(self.proxy.router.config["default_model"], found)

    def _nearest(self, model: str, found: Mapping[str, Target], skip: Collection[str] = ()) -> str:
        """`model` if it has an id, else the nearest one that has (stronger first); `found` is not empty."""
        name = self.proxy.router.policy.table.get(model).name
        usable = [m for m in found if m not in skip] or list(found)
        if name in usable:
            return name
        ladder = list(self.proxy.router.policy.ladder)
        if name in ladder:
            i = ladder.index(name)
            order = ladder[i + 1 :] + ladder[:i][::-1]
        else:
            order = ladder[::-1]
        return next((m for m in order if m in usable), usable[0])

    def _usable(self, model: str, found: Mapping[str, Target]) -> str:
        """`model`, or what to use instead if it has no id or is known to be unavailable."""
        skip = self.unavailable()
        if model in skip:
            model = self.next_model(model, [], "unavailable") or model
        return self._nearest(model, found, skip)

    def _changed(self, request: Any, target: Target) -> dict | None:
        """The body for `target`; None when it is the request's own (its bytes are then sent as they came)."""
        body = self.body(request, target)
        return None if body == request.body else body

    def body_for(self, request: Any, model: str) -> bytes | None:
        """The request for `model` (after a fallback), or None if it cannot be written."""
        target = self.targets().get(model)
        if target is None:
            return None
        try:
            return self.encode(self.body(request, target))
        except (ValueError, UnicodeEncodeError):
            logger.warning("the request for %s could not be written, so there is no fallback", model)
            return None

    # ------------------------------------------------------------------------------- availability

    def unavailable(self) -> set[str]:
        return self._skip.current()

    def mark(self, model: str, reason: Reason, sent_id: str | None = None) -> None:
        if reason == "unavailable" and self._skip.add(model):
            self.proxy.note_status(**{f"{self.client}_unavailable": sorted(self.unavailable())})

    def next_model(self, model: str, tried: list[str], reason: Reason | None = None) -> str | None:
        """The model to try after `model` failed: the next in its fallback chain that has an id here and
        is not known to fail. When the chain has none and the key may not use `model` at all, the nearest
        model that has an id (a stronger one first): one the key cannot use would refuse every prompt."""
        found = self.targets()
        skip = {*tried, *self.unavailable(), model}
        unmapped = [m for m in self.proxy.router.policy.ladder if m not in found]
        chained = self.proxy.router.policy.next_fallback(model, [*skip, *unmapped])
        if chained is not None or reason != "unavailable":
            return chained
        left = {name: target for name, target in found.items() if name not in skip}
        return self._nearest(model, left) if left else None

    # ------------------------------------------------------------------------------- after the reply

    def answered(self, plan: Plan, model: str, usage: Any, fallback: str | None) -> None:
        if plan.action in ("route", "follow", "shadow"):
            self.proxy.answered(plan, model, usage, fallback, api=self.name)

    def close(self) -> None:
        self.upstream.close()


__all__ = ["NoModels", "ProviderRouting", "chosen_targets"]
