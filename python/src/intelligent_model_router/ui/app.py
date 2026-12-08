"""What the settings page asks for, as plain functions: the page's state, a check of a draft, a prompt
tried under a draft, the recent prompts re-routed under a draft, and a save.

A draft is the whole content of one settings file (your own, or this project's) as the page has edited
it. Nothing is written until `save`; every other call works on the draft in memory, through the same
`load_config` and `Policy` that routing uses, so what the page shows is what routing will do.
"""

from __future__ import annotations

import hashlib
import json
import threading
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from importlib import resources
from pathlib import Path
from typing import Any

from intelligent_model_router.config import (
    SCHEMA_URL,
    ConfigError,
    LoadedConfig,
    Scope,
    builtin_profiles,
    changes_between,
    defaults,
    find_project_config,
    load_config,
    merge,
    model_table,
    profiles,
    read_file,
    scope_path,
    shares,
    validate_file,
    write_file,
)
from intelligent_model_router.engine.score import Score, band_for
from intelligent_model_router.log import DecisionLog
from intelligent_model_router.policy import Policy

SCOPES: tuple[Scope, ...] = ("user", "project")
RECENT = 200
GRID = 100  # complexity points per type in the balanced mix

# The page shows the 24 types in these groups. Every type is in exactly one (a test checks).
TYPE_GROUPS: dict[str, tuple[str, ...]] = {
    "Coding": (
        "frontend_ui",
        "backend_logic",
        "debugging",
        "testing",
        "devops_shell",
        "data_sql",
        "ml_data_science",
        "security",
        "architecture_planning",
        "code_explain_review",
        "agent_tool_use",
    ),
    "Knowledge": (
        "math_quant",
        "reasoning",
        "science_engineering",
        "medical_health",
        "law_finance",
        "general_knowledge",
    ),
    "Writing": ("writing_editing", "summarization", "translation", "extraction_classification", "creative"),
    "Other": ("conversation", "other"),
}

# Validated for colour-blind separation between neighbouring tiers in both themes (light, dark). A model
# keeps its colour wherever it appears; models past these get grey, and always carry their name.
COLOURS = (
    ("#00b894", "#00a888"),
    ("#257de0", "#338ced"),
    ("#f47230", "#e76624"),
    ("#6a4ce2", "#9887ef"),
    ("#ee7fac", "#e24d8b"),
    ("#f2a600", "#d28e05"),
    ("#008a17", "#0aac23"),
    ("#ec4647", "#eb6263"),
)
GREY = ("#8a919c", "#7d8590")


class DraftError(ValueError):
    """A request the page should not have sent (a bad scope, a draft that is not an object)."""


@dataclass
class Settings:
    """The settings page for one folder: which files it edits, and the model it scores prompts with."""

    cwd: Path
    env: Mapping[str, str]
    router: Any  # intelligent_model_router.router.Router; scores prompts, its own settings are not used

    def __post_init__(self) -> None:
        self._lock = threading.Lock()
        self._examples: list[dict] | None = None
        self._scores: dict[str, Score] = {}

    # ------------------------------------------------------------------------------- files

    def path(self, scope: str) -> Path:
        return scope_path(_scope(scope), cwd=self.cwd, env=self.env)

    def read(self, scope: str) -> dict:
        """A file's content, or {} when it does not exist yet. Raises ConfigError if it cannot be read."""
        path = self.path(scope)
        return read_file(path, f"{scope} config ({path})")

    def load(self, scope: str, doc: Mapping | None = None) -> LoadedConfig:
        """Every layer, with `doc` in place of the scope's file when given. Raises ConfigError."""
        replace = {self.path(scope): dict(doc)} if doc is not None else None
        return load_config(cwd=self.cwd, env=self.env, replace=replace)

    # ------------------------------------------------------------------------------- the page

    def state(self, scope: str = "user") -> dict:
        """Everything the page needs to draw itself for one scope."""
        scope = _scope(scope)
        problems: list[str] = []
        try:
            doc = self.read(scope)
        except ConfigError as err:
            doc, problems = {}, err.problems
        files = {}
        for s in SCOPES:
            p = self.path(s)
            files[s] = {"path": str(p), "exists": p.exists()}
        files["project"]["found"] = find_project_config(self.cwd) is not None
        checked = self.check(scope, doc) if not problems else {"ok": False, "problems": problems}
        # A file that cannot be used as it is: the page still draws, from the layers below it.
        start = self.check(scope, {}) if not checked.get("ok") else None
        try:
            table = model_table(self.load(scope, doc).data if not checked.get("problems") else {})
        except ConfigError:
            table = model_table({})
        return {
            "scope": scope,
            "files": files,
            "doc": doc,
            "base": fingerprint(doc),
            "check": checked,
            "start": start,
            "readable": not problems,
            "profiles": profile_cards(self.env),
            "models": models_info(table),
            "types": types_info(),
            "log": self.log_info(),
        }

    def check(self, scope: str, doc: Any) -> dict:
        """A draft checked as routing would load it: its problems, or what it changes and what it does."""
        scope = _scope(scope)
        doc = _doc(doc)
        problems = validate_file(doc, f"{scope} settings")
        if problems:
            return {"ok": False, "problems": problems}
        try:
            loaded = self.load(scope, doc)
        except ConfigError as err:
            return {"ok": False, "problems": err.problems}
        try:
            saved = self.read(scope)
        except ConfigError:
            saved = {}
        try:
            under = self.load(scope, {})
        except ConfigError:
            under = loaded
        below = under.data
        out = {
            "ok": True,
            "problems": [],
            "changes": [c for c in changes_between(saved, doc) if not c.startswith("$schema")],
            "effective": summary(loaded),
            # What each setting would be without this file, so the page can tell "back to what is below"
            # (remove the key) from "remove what is below" (null).
            "inherited": {
                "tiers": [{"model": m, "share": s} for m, s in shares(below["tiers"])],
                "types": below.get("types", {}),
                "type_origin": {name: _type_origin(under, name) for name in below.get("types", {})},
                "rules": below.get("rules", []),
                "fallbacks": below.get("fallbacks") or {},
            },
        }
        recent = self.recent(loaded)
        if recent is not None:
            out["recent"] = recent
        return out

    # ------------------------------------------------------------------------------- prompts

    def score(self, text: str) -> Score:
        with self._lock:
            cached = self._scores.get(text)
        if cached is not None:
            return cached
        score = self.router.score(text)
        with self._lock:
            if len(self._scores) > 500:
                self._scores.clear()
            self._scores[text] = score
        return score

    def try_prompt(self, scope: str, doc: Any, text: Any) -> dict:
        """Where `text` goes under the draft, and under the saved settings."""
        if not isinstance(text, str) or not text.strip():
            raise DraftError("type a prompt to try")
        text = text[:20_000]
        scope = _scope(scope)
        try:
            draft = Policy(self.load(scope, _doc(doc)))
        except ConfigError as err:
            return {"ok": False, "problems": err.problems}
        score = self.score(text)
        decision = draft.decide(score, text)
        try:
            now = Policy(self.load(scope)).decide(score, text).model
        except ConfigError:
            now = None
        return {
            "ok": True,
            "model": decision.model,
            "model_id": decision.model_id,
            "reason": decision.reason,
            "decided_by": decision.decided_by,
            "rule": decision.rule,
            "unsure": decision.unsure,
            "steps": [{"stage": s.stage, "model": s.model, "why": s.why} for s in decision.changed_steps],
            "type": score.type,
            "type_confidence": score.type_confidence,
            "score": score.complexity,
            "level": score.band,
            "complexity_confidence": score.complexity_confidence,
            "cut": score.cut,
            "saved_model": now,
        }

    def examples(self) -> list[dict]:
        """The sample prompts with their scores, easiest first. The model is loaded on the first call."""
        with self._lock:
            if self._examples is not None:
                return self._examples
        texts = example_prompts()
        scores = self.router.score_many(texts)
        pairs = zip(texts, scores, strict=True)
        out = sorted(
            ({"text": t, "score": round(s.complexity, 4), "type": s.type} for t, s in pairs),
            key=lambda e: e["score"],
        )
        with self._lock:
            self._examples = out
        return out

    def match(self, pattern: Any) -> dict:
        """Which sample prompts (and logged prompts, if their text is kept) a rule's pattern finds."""
        import re

        if not isinstance(pattern, str) or not pattern:
            return {"ok": False, "error": "type a word or a pattern"}
        try:
            found = re.compile(pattern, re.IGNORECASE)
        except re.error as err:
            return {"ok": False, "error": f"not a valid pattern: {err}"}
        texts = [e["text"] for e in self._examples] if self._examples is not None else example_prompts()
        texts += [r["prompt"] for r in self._records() if isinstance(r.get("prompt"), str)]
        hits = [t for t in dict.fromkeys(texts) if found.search(t)]
        return {"ok": True, "checked": len(set(texts)), "matches": hits[:12], "count": len(hits)}

    # ------------------------------------------------------------------------------- the log

    def log_info(self) -> dict:
        try:
            config = self.load("user")
        except ConfigError:
            return {"enabled": False, "count": 0}
        log = DecisionLog.from_config(config, self.env)
        return {"enabled": log is not None, "count": len(self._records()) if log else 0}

    def _records(self) -> list[dict]:
        try:
            config = self.load("user")
        except ConfigError:
            return []
        log = DecisionLog.from_config(config, self.env)
        if log is None:
            return []
        records = [r for r in log.records() if r.get("kind", "decision") == "decision"]
        return records[-RECENT:]

    def recent(self, draft: LoadedConfig) -> dict | None:
        """The last 200 logged prompts, each routed on its own, under the draft and as they went."""
        records = self._records()
        if not records:
            return None
        policy = Policy(draft)
        under, went, with_text = Counter(), Counter(), 0
        for r in records:
            text = r.get("prompt") if isinstance(r.get("prompt"), str) else ""
            with_text += bool(text)
            under[policy.decide(_logged_score(r), text).model] += 1
            if isinstance(r.get("model"), str):
                went[r["model"]] += 1
        return {
            "count": len(records),
            "with_text": with_text,
            "draft": dict(under),
            "went": dict(went),
            "cost": relative_cost(policy, under),
            "went_cost": relative_cost(policy, went),
        }

    # ------------------------------------------------------------------------------- saving

    def save(self, scope: str, doc: Any, base: Any) -> dict:
        """Write the draft, if it checks out and the file has not changed since the page read it.

        `base` is the fingerprint the page was given with the file's content. Returns the new state; raises
        Conflict if the file changed underneath, ConfigError if the draft is invalid.
        """
        scope = _scope(scope)
        doc = _doc(doc)
        path = self.path(scope)
        with self._lock:
            current = self.read(scope)
            if base != fingerprint(current):
                raise Conflict(f"{path} was changed outside this page since it was opened")
            problems = validate_file(doc, f"{scope} settings")
            if problems:
                raise ConfigError(problems)
            self.load(scope, doc)  # raises ConfigError with every problem across the layers
            if not path.exists() and "$schema" not in doc:
                doc = {"$schema": SCHEMA_URL, **doc}
            write_file(path, doc)
        return self.state(scope)


class Conflict(Exception):
    """The file changed on disk after the page read it."""


# ----------------------------------------------------------------------------------- helpers


def fingerprint(doc: Mapping) -> str:
    return hashlib.sha256(json.dumps(doc, sort_keys=True).encode()).hexdigest()[:16]


def _scope(scope: Any) -> Scope:
    if scope not in SCOPES:
        raise DraftError("scope must be 'user' or 'project'")
    return scope


def _doc(doc: Any) -> dict:
    if not isinstance(doc, dict):
        raise DraftError("the settings must be a JSON object")
    return doc


@cache
def example_prompts() -> list[str]:
    raw = resources.files("intelligent_model_router").joinpath("ui", "examples.json").read_text("utf-8")
    return list(json.loads(raw)["prompts"])


def types_info() -> list[dict]:
    path = resources.files("intelligent_model_router").joinpath("data", "types.json")
    group = {name: g for g, names in TYPE_GROUPS.items() for name in names}
    return [
        {"name": t["name"], "description": t["description"], "group": group[t["name"]]}
        for t in json.loads(path.read_text("utf-8"))["types"]
    ]


def models_info(table) -> list[dict]:
    out = []
    for i, name in enumerate(table.names()):
        info = table.get(name)
        light, dark = COLOURS[i] if i < len(COLOURS) else GREY
        price = info.price
        out.append(
            {
                "name": name,
                "label": info.label,
                "id": info.id,
                "rank": info.rank,
                "context": info.context,
                "price": {"input": price.input, "output": price.output} if price else None,
                "colour": light,
                "colour_dark": dark,
            }
        )
    return out


def _unit(table, model: str) -> float | None:
    """Dollars for a typical request: 3 input tokens per output token, at list prices."""
    price = table.get(model).price
    return None if price is None else 3 * price.input + price.output


def relative_cost(policy: Policy, counts: Mapping[str, float]) -> float | None:
    """The cost of this spread of prompts against sending them all to Opus (1.0 = the same)."""
    opus = _unit(policy.table, "opus")
    total = sum(counts.values())
    if not opus or not total:
        return None
    cost = 0.0
    for model, n in counts.items():
        unit = _unit(policy.table, model)
        if unit is None:
            return None
        cost += unit * n
    return round(cost / (opus * total), 4)


def balanced_mix(policy: Policy) -> dict[str, float]:
    """Where a balanced mix of prompts goes: every type equally, scores evenly spread, the model sure of
    both. Type settings count; rules do not (they depend on the words of a prompt).
    """
    counts: Counter[str] = Counter()
    for type_name in _all_types():
        for i in range(GRID):
            c = (i + 0.5) / GRID
            counts[policy.decide(Score(type_name, 1.0, c, c, band_for(c)), "").model] += 1
    total = sum(counts.values())
    return {m: round(n / total, 4) for m, n in counts.items()}


@cache
def _all_types() -> tuple[str, ...]:
    return tuple(t["name"] for t in types_info())


def summary(config: LoadedConfig) -> dict:
    """What a loaded config does, for the page: tiers, where a balanced mix goes and what it costs."""
    policy = Policy(config)
    mix = balanced_mix(policy)
    data = config.data
    return {
        "profile": config.profile,
        "custom": {key: _layer(label) for key, label in config.own_changes().items()},
        "tiers": [{"model": m, "share": s} for m, s in shares(data["tiers"])],
        "tier_kind": "upto" if "upto" in data["tiers"][0] else "share",
        "types": data.get("types", {}),
        "rules": data.get("rules", []),
        "fallbacks": {k: v for k, v in (data.get("fallbacks") or {}).items() if v},
        "default_model": data["default_model"],
        "ladder": list(policy.ladder),
        "mix": mix,
        "cost": relative_cost(policy, mix),
        "origin": {k: _layer(config.origin(k)) for k in ("tiers", "types", "rules", "fallbacks", "profile")},
    }


def _layer(label: str) -> str:
    """A layer's name without its file: "user config (/home/me/...)" → "user config"."""
    return label.split(" (", 1)[0]


def _type_origin(config: LoadedConfig, name: str) -> str:
    """The layer that set a type's setting last."""
    for layer in reversed(config.layers):
        if name in (layer.data.get("types") or {}):
            return layer.name
    return "defaults"


def _card(name: str, label: str, summary: str, config: Mapping) -> dict:
    loaded = LoadedConfig(merge(defaults(), config))
    policy = Policy(loaded)
    mix = balanced_mix(policy)
    return {
        "name": name,
        "label": label,
        "summary": summary,
        "tiers": [{"model": m, "share": s} for m, s in shares(loaded["tiers"])],
        "mix": mix,
        "cost": relative_cost(policy, mix),
        "yours": False,
    }


@cache
def _builtin_cards() -> str:
    return json.dumps([_card(n, p.label, p.summary, p.config) for n, p in builtin_profiles().items()])


def profile_cards(env: Mapping[str, str] | None = None) -> list[dict]:
    """A card for each profile: the built-in ones, then yours (read again each time, as they change)."""
    cards = json.loads(_builtin_cards())
    for name, p in profiles(env).items():
        if p.path is None:
            continue
        try:
            cards.append({**_card(name, p.label, p.summary, p.config), "yours": True})
        except Exception:  # noqa: BLE001, S112 - one that cannot be drawn is left out; imr profile list says why
            continue
    return cards


@dataclass(frozen=True)
class _LoggedScore(Score):
    """A score rebuilt from a log line: the log keeps the level's confidence, not its probabilities."""

    logged_confidence: float | None = None

    @property
    def complexity_confidence(self) -> float | None:
        return self.logged_confidence


def _logged_score(record: Mapping[str, Any]) -> Score | None:
    """The score a logged decision was made from; None when the engine had failed (the default model)."""
    try:
        complexity = float(record["score"])
        confidence = record.get("complexity_confidence")
        return _LoggedScore(
            type=str(record.get("type") or "other"),
            type_confidence=float(record.get("type_confidence") or 0.0),
            complexity=complexity,
            complexity_raw=complexity,
            band=str(record.get("level") or band_for(complexity)),
            cut=bool(record.get("cut")),
            logged_confidence=float(confidence) if confidence is not None else None,
        )
    except (KeyError, TypeError, ValueError):
        return None
