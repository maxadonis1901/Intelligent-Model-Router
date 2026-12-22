"""A conversation: the model is kept from one prompt to the next unless moving pays.

    with router.session() as s:
        s.route("the checkout page crashes when the cart is empty")   # debugging, hard: opus
        s.route("continue")                                           # a follow-up: still opus
        s.route("what does this regex match?")                        # trivial, but opus is kept
                                                                      # while its cache is worth more

Three things happen here that a single prompt cannot know:

- **Follow-ups** ("continue", "now add tests", "that didn't work") keep the level of the task they
  follow. On their own they would score as trivial and drop to the weakest model mid-task.
- **Moving up** a tier is always allowed at a new prompt: quality first.
- **Moving down** waits until it pays. A conversation's earlier turns are cached for the model in use,
  so the next prompt on that model reads them at a tenth of the price; a weaker model has to read them
  in full. So a step down happens only if answering this prompt on the weaker model, plus writing the
  stronger model's cache again should the conversation step back up, still costs less than staying.
  In practice: early in a conversation, after `clear()`, or after a long pause (the cache has expired).

`session.step_down` in the config turns this off ("always": every prompt on its own) or makes it strict
("never": keep the stronger model until the conversation ends).
"""

from __future__ import annotations

import dataclasses
import re
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

from intelligent_model_router.engine.score import Score
from intelligent_model_router.models import Price
from intelligent_model_router.policy import Decision, Step

if TYPE_CHECKING:
    from intelligent_model_router.router import Route, Router

# Anthropic keeps a prompt cache entry for 5 minutes after it was last read (the default lifetime).
CACHE_TTL_SECONDS = 300.0
MAX_FOLLOWUP_WORDS = 12

_FOLLOWUP_OPENERS = re.compile(
    r"""^(
        continue|go\s+on|keep\s+going|carry\s+on|proceed|go\s+ahead|resume|next|more|again|retry|
        try\s+again|do\s+it|do\s+that|do\s+the\s+same|same|now|then|also|and|but|so|instead|
        ok|okay|k|yes|yeah|yep|yup|sure|no|nope|nah|wait|actually|hmm+|oh|ah|right|
        great|good|nice|cool|perfect|awesome|thanks|thank\s+you|thx|ty|lgtm|looks\s+good|sounds\s+good|
        what\s+about|how\s+about|and\s+what|why\s+not|
        it|its|it's|that|that's|this|this\s+is|these|those|them|they|the\s+same|
        fix\s+(it|that|this|them|those)|please\s+(continue|proceed|go\s+on|do|fix|try|keep)
    )\b""",
    re.IGNORECASE | re.VERBOSE,
)


def is_followup(text: str) -> bool:
    """True for a short message that continues the task before it rather than starting a new one.

    Short (at most 12 words) and either opening with a word that points back ("continue", "now add
    tests", "that didn't work", "what about the API?") or with no words at all ("👍", "?").
    """
    words = text.split()
    if not words or len(words) > MAX_FOLLOWUP_WORDS:
        return False
    if not any(ch.isalpha() for ch in text):
        return True
    return bool(_FOLLOWUP_OPENERS.match(text.strip()))


def approx_tokens(text: str) -> int:
    """A rough token count: about four characters a token for English and code."""
    return (len(text) + 3) // 4


# --------------------------------------------------------------------------------------- the cache


@dataclass(frozen=True)
class Workload:
    """What answering one typed prompt takes, for the cache maths.

    An agent such as Claude Code answers one typed prompt with several requests (one per tool turn).
    Each request adds `new_input` fresh tokens (tool results, the previous reply) and writes `output`.
    The defaults are a typical coding prompt; a session learns its own from `observe()`.
    """

    requests: float = 6.0
    new_input: float = 2_000.0
    output: float = 600.0

    def blend(self, other: Workload, weight: float) -> Workload:
        def mix(a: float, b: float) -> float:
            return a + (b - a) * weight

        return Workload(
            mix(self.requests, other.requests),
            mix(self.new_input, other.new_input),
            mix(self.output, other.output),
        )


def prompt_cost(price: Price, prefix: int, work: Workload, *, warm: bool) -> float:
    """Dollars to answer one typed prompt on a model, with `prefix` tokens of conversation before it.

    The first request reads the prefix from the cache if it is `warm` (used within the last 5 minutes),
    else writes it in full. Every request writes its new tokens to the cache, and the next one reads them.
    """
    total = 0.0
    requests = max(1, round(work.requests))
    new, out = int(work.new_input), int(work.output)
    for i in range(requests):
        if i == 0 and not warm:
            total += price.cost(output_tokens=out, cache_write=prefix + new)
        else:
            total += price.cost(output_tokens=out, cache_read=prefix + i * (new + out), cache_write=new)
    return total


@dataclass(frozen=True)
class StepDownCost:
    """The two sides of a step down, in dollars, for the next prompt."""

    stay: float  # answering on the current model
    move: float  # answering on the weaker one, plus writing the current model's cache again later

    @property
    def pays(self) -> bool:
        return self.move < self.stay


def step_down_cost(current: Price, weaker: Price, prefix: int, work: Workload, *, warm: bool) -> StepDownCost:
    """Whether moving from `current` to `weaker` for the next prompt saves money.

    Stepping back up later means writing the conversation to `current`'s cache again, where staying
    would have kept reading it; that difference is added to the move.
    """
    p = current.for_prompt(prefix)
    write = p.cache_write if p.cache_write is not None else p.input
    read = p.cache_read if p.cache_read is not None else p.input
    back = prefix * (write - read) / 1_000_000
    return StepDownCost(
        stay=prompt_cost(current, prefix, work, warm=warm),
        move=prompt_cost(weaker, prefix, work, warm=False) + back,
    )


# --------------------------------------------------------------------------------------- the session


class Session:
    """One conversation's routing state. Made by `Router.session()`; safe to use from several threads.

    Pass `context_tokens` to `route()` (the conversation's size before the prompt), or call `observe()`
    with each reply's usage, so the cache maths knows what is cached. With neither, the session assumes
    nothing is cached, and stepping down is judged on price alone.

    `prices` gives a level's price when another company's model answers for it (the proxy's OpenAI and
    Gemini sides); Claude's prices are used when it does not know both of the levels compared.
    """

    def __init__(
        self,
        router: Router,
        *,
        id: str | None = None,
        step_down: str | None = None,
        followups: bool | None = None,
        workload: Workload | None = None,
        prices: Callable[[str], Price | None] | None = None,
        clock: Callable[[], float] = time.monotonic,
        cache_ttl: float = CACHE_TTL_SECONDS,
    ):
        from intelligent_model_router.router import new_id

        settings = router.config["session"]
        self.router = router
        self.id = id or new_id()
        self.step_down: str = step_down or settings["step_down"]
        if self.step_down not in ("when_cheaper", "never", "always"):
            raise ValueError(f"step_down is '{self.step_down}'; use when_cheaper, never or always")
        self.followups: bool = settings["followups"] if followups is None else followups
        self.workload = workload or Workload()
        self.cache_ttl = cache_ttl
        self._prices = prices
        self._clock = clock
        self._lock = threading.RLock()
        self.pinned: str | None = None
        self.clear()

    # ------------------------------------------------------------------------------- state

    def clear(self) -> None:
        """Start a new conversation (Claude Code's /clear): nothing cached, no task, no model yet.

        A pin stays until `unpin()`.
        """
        with self._lock:
            self.model: str | None = None
            self.task: Score | None = None
            self.context_tokens = 0
            self.prompts = 0
            self._last_used: float | None = None
            self._turn = _Turn()

    def pin(self, model: str) -> None:
        """Hold every prompt on `model` until `unpin()`, whatever the settings say."""
        with self._lock:
            self.pinned = model

    def unpin(self) -> None:
        with self._lock:
            self.pinned = None

    def observe(self, usage: Mapping[str, int | None], *, model: str | None = None) -> None:
        """Record one API reply's usage (Anthropic's `usage` object), so the session knows the
        conversation's size and what is cached, and learns how much work a prompt takes.

        `model` is the model that answered, when it was not the one routed (e.g. after a fallback).
        """

        def n(key: str) -> int:
            return int(usage.get(key) or 0)

        fresh = n("input_tokens") + n("cache_creation_input_tokens")
        with self._lock:
            self.context_tokens = fresh + n("cache_read_input_tokens") + n("output_tokens")
            self._last_used = self._clock()
            self._turn.add(fresh, n("output_tokens"))
            if model is not None:
                self.model = self.router.policy.table.get(model).name

    @property
    def cache_warm(self) -> bool:
        """Whether the current model's cache of this conversation is still alive."""
        return self._last_used is not None and self._clock() - self._last_used < self.cache_ttl

    # ------------------------------------------------------------------------------- routing

    def route(
        self, text: str, *, context_tokens: int | None = None, unavailable: Iterable[str] = ()
    ) -> Route:
        """The model for the next prompt in this conversation.

        `context_tokens` is the conversation's size before this prompt, in tokens (for example the input
        and output tokens of the last reply); if left out, the size last given or observed is used.
        """
        router = self.router
        started = time.perf_counter()
        score, error = router._score_one(text)
        policy = router.policy
        blocked = router._unavailable(unavailable)
        with self._lock:
            self._learn()
            if context_tokens is not None:
                self.context_tokens = context_tokens
            prefix = self.context_tokens
            request = prefix + approx_tokens(text) if prefix else None

            if self.pinned is not None:
                decision = policy.decide(
                    score, text, unavailable=blocked, context_tokens=request, pin=self.pinned
                )
                return self._done(decision, text, started, error, followup=False, kept=False)

            followup = False
            used = score
            if (
                self.followups
                and self.task is not None
                and score is not None
                and score.complexity < self.task.complexity
                and is_followup(text)
            ):
                followup, used = True, self.task
            decision = policy.decide(used, text, unavailable=blocked, context_tokens=request)
            if followup and score is not None:
                why = (
                    f"a follow-up, so it keeps the task's level "
                    f"(on its own: {score.complexity:.2f} {score.band})"
                )
                decision = _lead(decision, Step("followup", decision.model, why))

            kept = False
            current = self.model
            if (
                current is not None
                and self.step_down != "always"
                and current not in blocked
                and policy.allows(current, used, text)
            ):
                decision, kept = self._keep(decision, current, prefix, blocked, request)
            if not followup and score is not None:
                self.task = score
            return self._done(decision, text, started, error, followup=followup, kept=kept)

    def _keep(
        self, decision: Decision, current: str, prefix: int, unavailable: set[str], request: int | None
    ) -> tuple[Decision, bool]:
        """Stay on `current` if the decision is a step down that does not pay."""
        policy = self.router.policy
        now, new = policy.rank(current), policy.rank(decision.model)
        if now is None or new is None or new >= now:
            return decision, False
        if self.step_down == "never":
            why = f"stays on {current} for this conversation (your setting: never step down)"
            return self._redirect(decision, current, why, unavailable, request), True

        stay, move = self._price_pair(current, decision.model)
        if stay is None or move is None:
            missing = current if stay is None else decision.model
            why = f"stays on {current}: {missing} has no price, so a step down cannot be shown to pay"
            return self._redirect(decision, current, why, unavailable, request), True
        cost = step_down_cost(stay, move, prefix, self.workload, warm=self.cache_warm)
        cached = f"{prefix:,} tokens cached" if self.cache_warm and prefix else "nothing cached"
        if cost.pays:
            why = (
                f"down from {current}, which pays with {cached} "
                f"(${cost.move:.3f} against ${cost.stay:.3f} for this prompt)"
            )
            return _trail(decision, Step("sticky", decision.model, why, changed=False)), False
        why = (
            f"stays on {current}: with {cached}, {decision.model} would cost more "
            f"(${cost.move:.3f} against ${cost.stay:.3f} for this prompt)"
        )
        return self._redirect(decision, current, why, unavailable, request), True

    def _price_pair(self, current: str, weaker: str) -> tuple[Price | None, Price | None]:
        """Both prices from the same list: one company's price against another's would prove nothing."""
        if self._prices is not None:
            stay, move = self._prices(current), self._prices(weaker)
            if stay is not None and move is not None:
                return stay, move
        table = self.router.policy.table
        return table.get(current).price, table.get(weaker).price

    def _redirect(
        self, decision: Decision, model: str, why: str, unavailable: set[str], request: int | None
    ) -> Decision:
        return self.router.policy.redirect(
            decision, model, "sticky", why, unavailable=unavailable, context_tokens=request
        )

    def _done(
        self, decision: Decision, text: str, started: float, error: str | None, *, followup: bool, kept: bool
    ) -> Route:
        self.model = decision.model
        self.prompts += 1
        self._last_used = self._clock()
        return self.router._finish(
            decision, text, started=started, error=error, session=self.id, followup=followup, kept=kept
        )

    def _learn(self) -> None:
        """Fold the last prompt's observed requests into the workload estimate."""
        turn, self._turn = self._turn, _Turn()
        if turn.requests:
            seen = Workload(turn.requests, turn.fresh / turn.requests, turn.output / turn.requests)
            self.workload = self.workload.blend(seen, 0.3)

    # ------------------------------------------------------------------------------- with

    def __enter__(self) -> Session:
        return self

    def __exit__(self, *_exc: object) -> None:
        return None

    def __repr__(self) -> str:
        pin = f", pinned to {self.pinned}" if self.pinned else ""
        return f"Session({self.id}, on {self.model or 'no model yet'}, {self.prompts} prompts{pin})"


@dataclass
class _Turn:
    """The requests seen since the last typed prompt."""

    requests: int = 0
    fresh: int = 0
    output: int = 0

    def add(self, fresh: int, output: int) -> None:
        self.requests += 1
        self.fresh += fresh
        self.output += output


def _lead(decision: Decision, step: Step) -> Decision:
    """`decision` with `step` put first and its reason leading."""
    return dataclasses.replace(
        decision, steps=(step, *decision.steps), reason=f"{step.why}; {decision.reason}"
    )


def _trail(decision: Decision, step: Step) -> Decision:
    """`decision` with a note added at the end, and to its reason."""
    return dataclasses.replace(
        decision, steps=(*decision.steps, step), reason=f"{decision.reason}; {step.why}"
    )
