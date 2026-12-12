"""What the Space shows for one prompt: the library's own answer, on each of the four profiles.

Kept apart from app.py so it can be tested without Gradio (IMR_ENGINE=fake gives a stand-in model).
"""

from __future__ import annotations

import json
import threading
from collections import OrderedDict
from collections.abc import Sequence
from dataclasses import dataclass
from importlib.resources import files

from intelligent_model_router import Router, Score

PROFILES = ("balanced", "save-money", "max-savings", "best-quality")
LEVELS = ("trivial", "simple", "moderate", "hard", "expert")
MAX_CHARS = 20_000


def _data(name: str) -> dict:
    return json.loads(files("intelligent_model_router").joinpath("data", name).read_text())


TYPES = {t["name"]: t["description"] for t in _data("types.json")["types"]}
PROFILE_INFO = {name: _data("profiles.json")[name] for name in PROFILES}


class SharedScores:
    """The model, shared by the four routers: a prompt is scored once, however many profiles read it."""

    def __init__(self, engine, keep: int = 256):
        self._engine = engine
        self._keep = keep
        self._seen: OrderedDict[str, Score] = OrderedDict()
        self._lock = threading.Lock()
        self.device = engine.device

    def score(self, text: str) -> Score:
        with self._lock:
            if text in self._seen:
                self._seen.move_to_end(text)
                return self._seen[text]
        score = self._engine.score(text)
        with self._lock:
            self._seen[text] = score
            while len(self._seen) > self._keep:
                self._seen.popitem(last=False)
        return score

    def score_many(self, texts: Sequence[str], batch_size: int = 32) -> list[Score]:
        return [self.score(t) for t in texts]

    def warm_up(self) -> None:
        self._engine.warm_up()


def routers() -> dict[str, Router]:
    """One router per profile, all reading the same model. Nothing is logged: prompts are not kept."""
    first = Router({"profile": PROFILES[0]}, log=False)
    shared = SharedScores(first.engine)
    return {name: Router({"profile": name}, engine=shared, log=False) for name in PROFILES}


@dataclass(frozen=True)
class Answer:
    summary: str  # Markdown
    levels: dict[str, float]  # level -> probability, for a bar chart
    profiles: list[list[str]]  # rows: profile, model, why


def _words(name: str) -> str:
    return name.replace("_", " ")


def explain(prompt: str, by_profile: dict[str, Router], chosen: str = "balanced") -> Answer:
    text = (prompt or "").strip()
    if not text:
        return Answer("Type a prompt, or pick one of the examples.", {}, [])
    if len(text) > MAX_CHARS:
        return Answer(f"That prompt is {len(text):,} characters; the demo reads up to {MAX_CHARS:,}.", {}, [])
    routes = {name: router.route(text) for name, router in by_profile.items()}
    main = routes[chosen]
    score = main.details
    lines = [
        f"## {main.model.capitalize()}",
        f"On the **{PROFILE_INFO[chosen]['label']}** profile: {main.reason}.",
        "",
        f"- **Kind of work:** {_words(main.type)}, {main.type_confidence:.0%} sure. "
        f"{TYPES.get(main.type, '').capitalize()}.",
        f"- **Complexity:** {main.score:.2f} of 1, **{main.level}**. "
        f"A score of {main.score:.2f} means harder than about {main.score:.0%} of a balanced mix of prompts.",
    ]
    if main.cut:
        lines.append("- The prompt was too long to read whole, so the model read its start and its end.")
    if main.unsure:
        lines.append("- The model was unsure of this one, so the profile's rule for unsure prompts applied.")
    levels = dict(zip(LEVELS, score.level_probabilities, strict=False)) if score else {}
    rows = [[PROFILE_INFO[name]["label"], r.model.capitalize(), r.reason] for name, r in routes.items()]
    return Answer("\n".join(lines), levels, rows)
