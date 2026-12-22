"""The Python API: score a prompt, pick its model, and keep a conversation on the right one.

    from intelligent_model_router import Router

    router = Router()                         # your settings: files, then environment (see docs/CONFIG.md)
    r = router.route("fix the navbar overlap")
    r.model, r.model_id, r.reason             # 'sonnet', 'claude-sonnet-5-5', 'frontend ui, 0.31 simple: ...'
    r.type, r.type_confidence, r.score, r.level, r.cut

    router.score("what is 2 + 2")             # the type and complexity only, no routing
    router.route_many(["...", "..."])         # many prompts, scored in batches

    with router.session() as s:               # a conversation: follow-ups keep the task's level, and
        s.route("refactor the auth module")   # the model is kept while its cache is worth more
        s.route("continue")

Settings given in code are used on their own, on top of the built-in defaults and the profile they
name: `Router({"profile": "save-money"})` behaves the same on every machine. Pass `use_files=True` to put
them on top of the user's files and environment instead.

The model that reads prompts is loaded on first use (or by `warm_up()`) and stays loaded.
"""

from __future__ import annotations

import secrets
import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from intelligent_model_router.config import LoadedConfig, load_config
from intelligent_model_router.engine import Engine, ModelSource, Score, load_engine
from intelligent_model_router.log import DecisionLog, logger
from intelligent_model_router.models import Price
from intelligent_model_router.policy import Decision, Policy, Step
from intelligent_model_router.session import Session, Workload

# After the engine fails to load, wait this long before trying again (a failed download is slow).
RETRY_ENGINE_SECONDS = 60.0


def new_id() -> str:
    """A short random id for a decision or a session: 12 hex characters."""
    return secrets.token_hex(6)


@dataclass(frozen=True)
class Route:
    """Where one prompt goes and why.

    `score` is the complexity from 0 to 1 and `level` its band (trivial, simple, moderate, hard, expert).
    The score fields are None when the engine could not run; `error` then says why, and the model is
    your default one (only with `fail_open`; otherwise the error is raised).
    """

    id: str
    model: str
    model_id: str
    effort: str | None
    reason: str
    decided_by: str
    type: str | None
    type_confidence: float | None
    score: float | None
    level: str | None
    complexity_confidence: float | None
    cut: bool
    unsure: bool
    followup: bool
    kept: bool
    pinned: bool
    rule: int | None
    fell_back_from: str | None
    session: str | None
    elapsed_ms: float
    error: str | None
    decision: Decision

    @property
    def steps(self) -> tuple[Step, ...]:
        return self.decision.steps

    @property
    def details(self) -> Score | None:
        """Everything the engine said, including the probability of each level."""
        return self.decision.score

    def as_dict(self) -> dict[str, Any]:
        """A JSON-ready dict. `imr route --json` prints this; its keys are a stable contract."""
        return {
            "id": self.id,
            "model": self.model,
            "model_id": self.model_id,
            "effort": self.effort,
            "reason": self.reason,
            "decided_by": self.decided_by,
            "type": self.type,
            "type_confidence": self.type_confidence,
            "score": self.score,
            "level": self.level,
            "complexity_confidence": self.complexity_confidence,
            "cut": self.cut,
            "unsure": self.unsure,
            "followup": self.followup,
            "kept": self.kept,
            "pinned": self.pinned,
            "rule": self.rule,
            "fell_back_from": self.fell_back_from,
            "session": self.session,
            "elapsed_ms": self.elapsed_ms,
            "error": self.error,
            "steps": [
                {"stage": s.stage, "model": s.model, "why": s.why, "changed": s.changed} for s in self.steps
            ],
        }

    def __str__(self) -> str:
        return f"{self.model}: {self.reason}"


class Router:
    """Settings, the engine and the decision log, in one object. Safe to share between threads."""

    def __init__(
        self,
        settings: Mapping[str, Any] | None = None,
        *,
        config: LoadedConfig | None = None,
        engine: Engine | None = None,
        use_files: bool | None = None,
        cwd: str | Path | None = None,
        env: Mapping[str, str] | None = None,
        fail_open: bool = False,
        unavailable: Iterable[str] = (),
        log: DecisionLog | bool | None = None,
    ):
        """
        settings: settings in code, as in a config file (`{"profile": "save-money", "types": {...}}`).
        config: an already loaded config, used as it is.
        engine: the engine to score with; by default the model is loaded (or IMR_ENGINE=fake's stand-in).
        use_files: read the user's and the project's config files and IMR_* variables. Default: only
            when no settings are given.
        fail_open: when the engine cannot run, route to the default model instead of raising.
        unavailable: models this account cannot use (say, Fable when it is not on the plan).
        log: True or False to force the decision log on or off, or a DecisionLog to write to; by default
            the config decides.
        """
        if config is not None and settings is not None:
            raise TypeError("give settings or a loaded config, not both")
        if use_files is None:
            use_files = settings is None and config is None
        self._sources = {"settings": dict(settings or {}), "use_files": use_files, "cwd": cwd, "env": env}
        self._given = config is not None
        self._log_choice = log
        self.fail_open = fail_open
        self._blocked = {*unavailable}
        self._engine = engine
        self._given_engine = engine
        self._engine_error: tuple[float, str] | None = None
        self._lock = threading.Lock()
        self._apply(config or self._load())

    # ------------------------------------------------------------------------------- settings

    def _load(self) -> LoadedConfig:
        src = self._sources
        if src["use_files"]:
            return load_config(cwd=src["cwd"], env=src["env"], flags=src["settings"] or None)
        return load_config(use_files=False, env={}, flags=src["settings"] or None)

    def _apply(self, config: LoadedConfig) -> None:
        old = getattr(self, "config", None)
        policy = Policy(config)
        if old is not None and (
            old["model_source"] != config["model_source"] or old.get("scorer") != config.get("scorer")
        ):
            with self._lock:
                self._engine, self._engine_error = self._given_engine, None
        self.config = config
        self.policy = policy
        self._blocked = {policy.table.get(m).name for m in self._blocked}
        choice = self._log_choice
        if isinstance(choice, DecisionLog):
            self.log: DecisionLog | None = choice
        elif choice is False:
            self.log = None
        elif choice is True or config.get("mode") == "shadow":
            # Shadow mode exists to show what routing would do (`imr report`), so it always keeps the log.
            self.log = DecisionLog.from_config(_log_on(config), self._sources["env"])
        else:
            self.log = DecisionLog.from_config(config, self._sources["env"])

    def reload(self) -> bool:
        """Read the settings again from where they came from. True if anything changed.

        Raises ConfigError, and keeps the current settings, if the new ones are invalid. A loaded config
        given to the constructor is not re-read; use `use(config)` for that.
        """
        if self._given:
            return False
        config = self._load()
        changed = config.data != self.config.data
        if changed:
            self._apply(config)
        return changed

    def use(self, config: LoadedConfig) -> None:
        """Switch to another loaded config from the next prompt on."""
        self._apply(config)

    @property
    def unavailable(self) -> frozenset[str]:
        return frozenset(self._blocked)

    def mark_unavailable(self, model: str) -> None:
        """Route around `model` from now on, through its fallbacks (say, after the API refused it)."""
        self._blocked.add(self.policy.table.get(model).name)

    def mark_available(self, model: str) -> None:
        self._blocked.discard(self.policy.table.get(model).name)

    def _unavailable(self, extra: Iterable[str] = ()) -> set[str]:
        return self._blocked | {self.policy.table.get(m).name for m in extra}

    # ------------------------------------------------------------------------------- the engine

    @property
    def engine(self) -> Engine:
        """The engine, loaded on first use. Raises ModelError if it cannot be loaded."""
        engine = self._engine
        if engine is not None:
            return engine
        with self._lock:
            if self._engine is None:
                source = self.config["model_source"]
                device = source.get("device") or "auto"
                self._engine = load_engine(
                    ModelSource.from_config(source),
                    device=None if device == "auto" else device,
                    progress=False,
                    scorer=self.config.get("scorer") or "local",
                    env=self._sources["env"],
                )
            return self._engine

    @property
    def engine_loaded(self) -> bool:
        return self._engine is not None

    def warm_up(self) -> None:
        """Load the engine now and run it once, so the first real prompt is fast."""
        self.engine.warm_up()

    def unload(self) -> None:
        """Free the engine's memory; it is loaded again on the next prompt. An engine passed in is kept."""
        with self._lock:
            self._engine = self._given_engine

    # ------------------------------------------------------------------------------- scoring

    def score(self, text: str) -> Score:
        """The prompt's type and complexity. Raises if the engine cannot run, even with fail_open."""
        _check_text(text)
        return self.engine.score(text)

    def score_many(self, texts: Sequence[str], batch_size: int = 32) -> list[Score]:
        for t in _check_texts(texts):
            _check_text(t)
        return self.engine.score_many(list(texts), batch_size=batch_size)

    def _score_one(self, text: str) -> tuple[Score | None, str | None]:
        _check_text(text)
        scores, error = self._scores([text])
        return scores[0], error

    def _scores(self, texts: list[str], batch_size: int = 32) -> tuple[list[Score | None], str | None]:
        """Scores for `texts`; with fail_open, Nones and the error when the engine cannot run."""
        if not self.fail_open:
            return list(self.engine.score_many(texts, batch_size=batch_size)), None
        failed = self._engine_error
        if failed is not None and time.monotonic() - failed[0] < RETRY_ENGINE_SECONDS:
            return [None] * len(texts), failed[1]
        try:
            scores = self.engine.score_many(texts, batch_size=batch_size)
        except Exception as err:  # fail open: any engine failure routes to the default model
            message = f"{type(err).__name__}: {err}"
            if failed is None or failed[1] != message:
                logger.warning("the engine cannot run (%s); routing to the default model", message)
            self._engine_error = (time.monotonic(), message)
            return [None] * len(texts), message
        self._engine_error = None
        return list(scores), None

    # ------------------------------------------------------------------------------- routing

    def route(
        self,
        text: str,
        *,
        context_tokens: int | None = None,
        unavailable: Iterable[str] = (),
        pin: str | None = None,
    ) -> Route:
        """The model for one prompt, on its own (see `session()` for a conversation).

        `context_tokens` is the size of the whole request in tokens, to make sure the model can hold it.
        `unavailable` names models to route around for this prompt. `pin` sends it to one model.
        """
        started = time.perf_counter()
        score, error = self._score_one(text)
        decision = self.policy.decide(
            score, text, unavailable=self._unavailable(unavailable), context_tokens=context_tokens, pin=pin
        )
        return self._finish(decision, text, started=started, error=error)

    def route_many(self, texts: Sequence[str], *, batch_size: int = 32) -> list[Route]:
        """Routes for many prompts, scored in batches; each prompt is routed on its own."""
        texts = _check_texts(texts)
        for t in texts:
            _check_text(t)
        started = time.perf_counter()
        scores, error = self._scores(texts, batch_size)
        blocked = self._unavailable()
        routes = []
        for text, score in zip(texts, scores, strict=True):
            decision = self.policy.decide(score, text, unavailable=blocked)
            routes.append(self._finish(decision, text, started=started, error=error))
        return routes

    def session(
        self,
        *,
        id: str | None = None,
        step_down: str | None = None,
        followups: bool | None = None,
        workload: Workload | None = None,
        prices: Callable[[str], Price | None] | None = None,
    ) -> Session:
        """A new conversation. `step_down` and `followups` override the config's `session` settings.

        `prices` gives each level's price when the models are not Claude's (see `Session`)."""
        return Session(
            self, id=id, step_down=step_down, followups=followups, workload=workload, prices=prices
        )

    def _finish(
        self,
        decision: Decision,
        text: str,
        *,
        started: float,
        error: str | None,
        session: str | None = None,
        followup: bool = False,
        kept: bool = False,
    ) -> Route:
        s = decision.score
        info = self.policy.table.get(decision.model)
        route = Route(
            id=new_id(),
            model=decision.model,
            model_id=decision.model_id,
            effort=info.effort,
            reason=decision.reason,
            decided_by=decision.decided_by,
            type=s.type if s else None,
            type_confidence=s.type_confidence if s else None,
            score=s.complexity if s else None,
            level=s.band if s else None,
            complexity_confidence=s.complexity_confidence if s else None,
            cut=s.cut if s else False,
            unsure=decision.unsure,
            followup=followup,
            kept=kept,
            pinned=any(step.stage == "pin" for step in decision.steps),
            rule=decision.rule,
            fell_back_from=decision.fell_back_from,
            session=session,
            elapsed_ms=round((time.perf_counter() - started) * 1000, 1),
            error=error,
            decision=decision,
        )
        if self.log is not None:
            self.log.write(route, text)
        return route

    def __repr__(self) -> str:
        engine = getattr(self._engine, "device", None)
        state = f"engine on {engine}" if engine else "engine not loaded"
        return f"Router(profile {self.config.profile}, {state})"


def _log_on(config: LoadedConfig) -> LoadedConfig:
    data = {**config.data, "log": {**config["log"], "enabled": True}}
    return LoadedConfig(data, config.layers)


def _check_text(text: object) -> None:
    if not isinstance(text, str):
        raise TypeError(f"a prompt must be text (str), got {type(text).__name__}")
    if not text.strip():
        raise ValueError("the prompt is empty")


def _check_texts(texts: object) -> list[str]:
    if isinstance(texts, str):
        raise TypeError("this takes a list of prompts; use route() or score() for one")
    return list(texts)  # type: ignore[call-overload]


__all__ = ["RETRY_ENGINE_SECONDS", "Route", "Router", "new_id"]
