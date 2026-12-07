"""The decision: which model a prompt goes to, and why, in one line a person can read.

    policy = Policy(load_config())
    d = policy.decide(engine.score(text), text)
    d.model, d.model_id, d.reason
    # 'opus', 'claude-opus-5-5', 'debugging, 0.71 hard: above your 0.60 line, so opus'

The order, each step working on the result of the one before:

0. A pin (`imr pin opus`, or `pin=` here) decides at once; only context fit and fallback can move it.
1. A rule that says "always" a model decides at once (only context fit and fallback can still move it).
2. With no score (the engine was not available), the default model.
3. A type setting, if the model is sure enough of the type: "always" a model decides at once; its own
   tiers replace the global ones.
4. The tiers: the complexity picks a tier.
5. Unsure: when the model is unsure of the level (or the prompt was cut and `unsure.cut` is on), one
   tier up, or the default model, or nothing, as `unsure.action` says.
6. The type's "at least" and "at most".
7. The rule's "at least" and "at most". A rule is your own explicit word, so it wins over the type.
8. Context fit: a model whose context the request does not fit is swapped for the next one up that fits.
9. Fallback: a model that is not available is swapped for its fallbacks, in order.

Nothing here does I/O: a Policy is built once from the config and `decide` is pure and fast. What
happens across prompts (keeping a model within a conversation, follow-ups) is in `session.py`.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from intelligent_model_router.config import (
    ConfigError,
    LoadedConfig,
    ladder,
    lines,
    load_config,
    model_table,
)
from intelligent_model_router.engine.score import Score
from intelligent_model_router.models import ModelTable

# Every stage a step can come from, in the order they run. "followup" and "sticky" come from a session.
STAGES = (
    "pin",
    "rule",
    "default",
    "type",
    "tiers",
    "unsure",
    "cut",
    "followup",
    "sticky",
    "context",
    "fallback",
)


@dataclass(frozen=True)
class Step:
    """One step of a decision. `changed` is False for a note that did not move the model."""

    stage: str
    model: str
    why: str
    changed: bool = True


@dataclass(frozen=True)
class Decision:
    """Where a prompt goes and why. `model` is the short name, `model_id` what is sent to the API."""

    model: str
    model_id: str
    reason: str
    decided_by: str
    steps: tuple[Step, ...]
    score: Score | None = None
    rule: int | None = None
    fell_back_from: str | None = None
    unsure: bool = False

    @property
    def changed_steps(self) -> tuple[Step, ...]:
        return tuple(s for s in self.steps if s.changed)

    def as_dict(self) -> dict[str, Any]:
        return {
            "model": self.model,
            "model_id": self.model_id,
            "reason": self.reason,
            "decided_by": self.decided_by,
            "rule": self.rule,
            "fell_back_from": self.fell_back_from,
            "unsure": self.unsure,
            "score": self.score.as_dict() if self.score else None,
            "steps": [
                {"stage": s.stage, "model": s.model, "why": s.why, "changed": s.changed} for s in self.steps
            ],
        }


@dataclass(frozen=True)
class _Setting:
    """A type's or a rule's setting: always `model`, or between `low` and `high`, or own tiers."""

    model: str | None = None
    low: str | None = None
    high: str | None = None
    tiers: tuple[tuple[float, str], ...] = ()

    @classmethod
    def read(cls, data: Mapping[str, Any]) -> _Setting:
        return cls(
            model=data.get("model"),
            low=data.get("min_model"),
            high=data.get("max_model"),
            tiers=tuple(lines(data["tiers"])) if data.get("tiers") else (),
        )


@dataclass(frozen=True)
class _Rule:
    index: int
    match: str
    pattern: re.Pattern[str]
    setting: _Setting

    @property
    def label(self) -> str:
        return f"rule {self.index + 1} ('{self.match}')"


@dataclass
class _Draft:
    """A decision being made: the model so far and the steps that got there."""

    model: str
    steps: list[Step] = field(default_factory=list)

    def move(self, stage: str, model: str, why: str) -> None:
        self.steps.append(Step(stage, model, why, changed=model != self.model or not self.steps))
        self.model = model

    def note(self, stage: str, why: str) -> None:
        self.steps.append(Step(stage, self.model, why, changed=False))


class Policy:
    """A config turned into decisions. Build it once; `decide` is cheap and never does I/O."""

    def __init__(self, config: LoadedConfig):
        data = config.data
        self.config = config
        self.table: ModelTable = model_table(data)
        self.ladder: tuple[str, ...] = ladder(data, self.table)
        self.tiers: tuple[tuple[float, str], ...] = tuple(lines(data["tiers"]))
        self.types = {name: _Setting.read(s) for name, s in data.get("types", {}).items()}
        self.type_min_confidence: float = data["type_min_confidence"]
        self.default_model: str = data["default_model"]
        unsure = data["unsure"]
        self.unsure_below: float = unsure["below_confidence"]
        self.unsure_action: str = unsure["action"]
        self.unsure_cut: bool = unsure["cut"]
        self.rules = tuple(
            _Rule(i, r["match"], re.compile(r["match"], re.IGNORECASE), _Setting.read(r))
            for i, r in enumerate(data.get("rules", []))
        )
        self.fallbacks: dict[str, tuple[str, ...]] = {
            self._name(m): tuple(self._name(x) for x in chain or ())
            for m, chain in (data.get("fallbacks") or {}).items()
        }

    @classmethod
    def from_settings(cls, settings: Mapping[str, Any] | None = None) -> Policy:
        """A policy from settings given in code, on top of the defaults and the profile they name.

        No files and no environment variables are read. Raises ConfigError if the settings are invalid.
        """
        return cls(load_config(use_files=False, env={}, flags=dict(settings or {})))

    # ------------------------------------------------------------------------------- deciding

    def decide(
        self,
        score: Score | None,
        text: str = "",
        *,
        unavailable: Iterable[str] = (),
        context_tokens: int | None = None,
        pin: str | None = None,
    ) -> Decision:
        """The model for one prompt.

        `score` is the engine's answer, or None if the engine could not run (the default model is used).
        `text` is the prompt, for rules. `unavailable` names models that cannot be used right now (short
        names or ids). `context_tokens` is the size of the whole request, to check it fits. `pin` holds
        the prompt on one model, ahead of every setting.
        """
        if pin is not None:
            model = self._name(pin)
            draft, rule, unsure = _Draft(model, [Step("pin", model, f"pinned to {model}")]), None, False
        else:
            rule = self.matching_rule(text)
            draft, unsure = self._pick(score, rule)
            if rule is not None and rule.setting.model is None:
                self._clamp(draft, "rule", rule.setting, f"{rule.label} matched")
        return self._finish(draft, score, rule.index if rule else None, unsure, unavailable, context_tokens)

    def redirect(
        self,
        decision: Decision,
        model: str,
        stage: str,
        why: str,
        *,
        unavailable: Iterable[str] = (),
        context_tokens: int | None = None,
    ) -> Decision:
        """`decision` sent to `model` instead, for a reason from outside one prompt (e.g. a session keeping
        its model). The earlier steps are kept; context fit and fallback run again for the new model.
        """
        steps = [s for s in decision.steps if s.stage not in ("context", "fallback")]
        draft = _Draft(steps[-1].model if steps else model, steps)
        draft.move(stage, self._name(model), why)
        return self._finish(
            draft, decision.score, decision.rule, decision.unsure, unavailable, context_tokens
        )

    def _finish(
        self,
        draft: _Draft,
        score: Score | None,
        rule: int | None,
        unsure: bool,
        unavailable: Iterable[str],
        context_tokens: int | None,
    ) -> Decision:
        if context_tokens is not None:
            self._fit(draft, context_tokens)
        fell_back_from = self._fall_back(draft, {self._name(m) for m in unavailable})
        changed = [s for s in draft.steps if s.changed]
        return Decision(
            model=draft.model,
            model_id=self.table.get(draft.model).id,
            reason="; ".join(s.why for s in changed),
            decided_by=changed[-1].stage,
            steps=tuple(draft.steps),
            score=score,
            rule=rule,
            fell_back_from=fell_back_from,
            unsure=unsure,
        )

    def allows(self, model: str, score: Score | None, text: str = "") -> bool:
        """Whether `model` keeps to this prompt's explicit settings: a matching rule's, and its type's if
        the type is sure enough ("always", "at least", "at most"). Tiers and unsure are not limits.
        """
        settings = []
        rule = self.matching_rule(text)
        if rule is not None:
            settings.append(rule.setting)
        if score is not None and score.type_confidence >= self.type_min_confidence:
            setting = self.types.get(score.type)
            if setting is not None:
                settings.append(setting)
        name, at = self._name(model), self.rank(model)
        for s in settings:
            if s.model is not None and self._name(s.model) != name:
                return False
            for limit, above in ((s.low, False), (s.high, True)):
                if limit is None:
                    continue
                bound = self.rank(limit)
                if at is None or bound is None or (at > bound if above else at < bound):
                    return False
        return True

    def rank(self, model: str) -> int | None:
        """Where `model` stands from weakest (0) to strongest, or None if it has no place."""
        name = self._name(model)
        return self.ladder.index(name) if name in self.ladder else None

    def matching_rule(self, text: str) -> _Rule | None:
        """The first rule whose pattern is found in `text`, or None."""
        if not text:
            return None
        return next((r for r in self.rules if r.pattern.search(text)), None)

    def next_fallback(self, model: str, tried: Iterable[str] = ()) -> str | None:
        """The model to try after `model` failed, skipping any in `tried`; None when there is none.

        Follows each fallback's own fallbacks too, depth first, so fable → opus → sonnet works when opus
        has a fallback of its own.
        """
        skip = {self._name(m) for m in tried} | {self._name(model)}
        return next(iter(self._chain(self._name(model), skip, set())), None)

    # ------------------------------------------------------------------------------- the steps

    def _pick(self, score: Score | None, rule: _Rule | None) -> tuple[_Draft, bool]:
        if rule is not None and rule.setting.model is not None:
            model = rule.setting.model
            return _Draft(model, [Step("rule", model, f"{rule.label} matched: always {model}")]), False
        if score is None:
            model = self.default_model
            why = f"no score (the engine did not run), so your default model: {model}"
            return _Draft(model, [Step("default", model, why)]), False

        setting = self.types.get(score.type)
        sure = score.type_confidence >= self.type_min_confidence
        name = _type_name(score.type)
        notes = []
        if setting is not None and not sure:
            notes.append(
                f"{name} is only {score.type_confidence:.2f} sure, "
                f"below your {self.type_min_confidence:.2f}, so its own setting is not used"
            )
            setting = None
        if setting is not None and setting.model is not None:
            model = setting.model
            draft = _Draft(
                model, [Step("type", model, f"{name} ({score.type_confidence:.2f} sure): always {model}")]
            )
            return draft, False

        tiers = setting.tiers if setting is not None and setting.tiers else self.tiers
        own = " (its own tiers)" if tiers is not self.tiers else ""
        index = _tier_index(tiers, score.complexity)
        model = tiers[index][1]
        why = f"{name}, {score.complexity:.2f} {score.band}{own}: {_position(tiers, index)}, so {model}"
        draft = _Draft(model, [Step("tiers", model, why)])
        for note in notes:
            draft.note("type", note)

        unsure = self._unsure(draft, score, tiers, index)
        if setting is not None:
            self._clamp(draft, "type", setting, name)
        return draft, unsure

    def _unsure(self, draft: _Draft, score: Score, tiers, index: int) -> bool:
        confidence = score.complexity_confidence
        if confidence is not None and confidence < self.unsure_below:
            stage, why = (
                "unsure",
                f"unsure of the level ({confidence:.2f}, below your {self.unsure_below:.2f})",
            )
        elif self.unsure_cut and score.cut:
            stage, why = "cut", "too long to read whole"
        else:
            return False
        if self.unsure_action == "escalate":
            if index + 1 < len(tiers):
                up = tiers[index + 1][1]
                draft.move(stage, up, f"{why}, so one tier up: {up}")
            else:
                draft.note(stage, f"{why}, but already in the top tier")
        elif self.unsure_action == "default":
            draft.move(stage, self.default_model, f"{why}, so your default model: {self.default_model}")
        else:
            draft.note(stage, f"{why}; your setting is to keep the tier's model")
        return True

    def _clamp(self, draft: _Draft, stage: str, setting: _Setting, who: str) -> None:
        at = self._rank(draft.model)
        if setting.low is not None and at < self._rank(setting.low):
            draft.move(stage, setting.low, f"{who}: never below {setting.low}, so {setting.low}")
        elif setting.high is not None and at > self._rank(setting.high):
            draft.move(stage, setting.high, f"{who}: never above {setting.high}, so {setting.high}")

    def _fit(self, draft: _Draft, tokens: int) -> None:
        context = self.table.get(draft.model).context
        if context is None or tokens <= context:
            return
        start = self.rank(draft.model)
        if start is None:  # a pinned or unranked model: only models above it in no order; try them all
            order = [m for m in reversed(self.ladder) if m != draft.model]
        else:
            order = list(self.ladder[start + 1 :]) + list(reversed(self.ladder[:start]))
        fits = next((m for m in order if (c := self.table.get(m).context) is None or tokens <= c), None)
        size = f"{tokens:,} tokens do not fit {draft.model}'s {context:,}"
        if fits is None:
            draft.note("context", f"{size}, and no other model is larger; sending it anyway")
        else:
            draft.move("context", fits, f"{size}, so {fits}")

    def _fall_back(self, draft: _Draft, unavailable: set[str]) -> str | None:
        if draft.model not in unavailable:
            return None
        chosen = draft.model
        to = next(iter(self._chain(chosen, unavailable | {chosen}, set())), None)
        if to is None:
            draft.note("fallback", f"{chosen} is not available and has no fallback that is")
            return None
        draft.move("fallback", to, f"{chosen} is not available, so {to}")
        return chosen

    def _chain(self, model: str, skip: set[str], seen: set[str]):
        seen.add(model)
        for nxt in self.fallbacks.get(model, ()):
            if nxt in seen:
                continue
            if nxt not in skip:
                yield nxt
            yield from self._chain(nxt, skip, seen)

    # ------------------------------------------------------------------------------- helpers

    def _rank(self, model: str) -> int:
        """Position on the ladder. The config check guarantees every routed model is on it."""
        try:
            return self.ladder.index(model)
        except ValueError as err:  # a model that came in from outside the config, e.g. a fallback
            raise ConfigError([f"'{model}' has no rank; add it under 'models' with a 'rank'"]) from err

    def _name(self, model: str) -> str:
        return self.table.get(model).name


def _tier_index(tiers, complexity: float) -> int:
    return next((i for i, (upto, _) in enumerate(tiers) if complexity <= upto), len(tiers) - 1)


def _position(tiers, index: int) -> str:
    if len(tiers) == 1:
        return "one tier for every level"
    if index == 0:
        return f"up to your {tiers[0][0]:.2f} line"
    if index == len(tiers) - 1:
        return f"above your {tiers[index - 1][0]:.2f} line"
    return f"between your {tiers[index - 1][0]:.2f} and {tiers[index][0]:.2f} lines"


def _type_name(kind: str) -> str:
    return kind.replace("_", " ")
