"""The model's complexity, stretched to an even spread (docs/SPEC.md; plan Part 6).

A model trained on flat labels still pulls its answers toward the middle whenever it is unsure. So
after training, the model scores the balanced validation prompts, and a rising map is fitted that
sends those scores to an even spread: the lowest 5% to 0.00-0.05, the next 5% to 0.05-0.10, and so
on. It has 21 points with straight lines between them, ships beside the weights as
`output_map.json`, and is applied to every answer.

The map only rises, so it never changes which of two prompts is harder; it changes where they sit
on the scale. A score of 0.8 then means "harder than about 80% of a balanced mix of prompts".
"""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

FILE = "output_map.json"
POINTS = 21  # 0%, 5%, ... 100% of the fitted prompts
MIN_PROMPTS = 2 * POINTS
NUDGE = 1e-6  # pulls tied points apart so the map strictly rises
FLAT = tuple(float(x) for x in np.linspace(0.0, 1.0, POINTS))


@dataclass(frozen=True)
class OutputMap:
    raw: tuple[float, ...]  # the model's score at 0%, 5%, ... 100% of the fitted prompts
    fitted_on: int

    def __call__(self, score: float) -> float:
        """The evenly spread complexity for a raw score; below the first point 0, above the last 1."""
        return float(np.interp(score, self.raw, FLAT))

    @classmethod
    def identity(cls) -> OutputMap:
        """No stretch: for tests and for fitting the map itself."""
        return cls(FLAT, 0)

    # ------------------------------------------------------------------ file
    def save(self, model_dir: Path) -> None:
        body = {
            "about": "complexity = interpolate(raw score, raw, flat); fitted on the validation grid",
            "fitted_on": self.fitted_on,
            "raw": list(self.raw),
            "flat": list(FLAT),
        }
        (Path(model_dir) / FILE).write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, model_dir: Path) -> OutputMap:
        path = Path(model_dir) / FILE
        if not path.exists():
            raise SystemExit(f"no {FILE} in {model_dir}; it is written at the end of ./start_training.sh")
        body = json.loads(path.read_text(encoding="utf-8"))
        raw = tuple(float(x) for x in body["raw"])
        if len(raw) != POINTS or not all(map(math.isfinite, raw)) or not _rises(raw):
            raise ValueError(f"{path} is broken: it needs {POINTS} finite raw points that strictly rise")
        return cls(raw, int(body["fitted_on"]))


def _rises(xs: Sequence[float]) -> bool:
    return all(a < b for a, b in zip(xs, xs[1:], strict=False))


def fit(scores: Sequence[float]) -> OutputMap:
    """The map that spreads `scores` (the model's raw complexity on the validation grid) evenly."""
    if len(scores) < MIN_PROMPTS:
        raise ValueError(f"fitting the output map needs at least {MIN_PROMPTS} prompts, got {len(scores)}")
    raw = [float(x) for x in np.quantile(np.asarray(scores, dtype=float), FLAT)]
    if raw[-1] == raw[0]:
        raise ValueError("the model gives every validation prompt the same complexity; nothing to spread")
    for i in range(1, POINTS):
        raw[i] = max(raw[i], raw[i - 1] + NUDGE)
    return OutputMap(tuple(raw), len(scores))
