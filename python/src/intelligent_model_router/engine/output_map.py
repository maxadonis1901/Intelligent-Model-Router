"""The model's output map: it stretches the raw complexity to an even spread (`output_map.json`).

After training, a rising map with 21 points was fitted so the model's scores on balanced validation
prompts land evenly from 0 to 1. It only rises, so it never changes which of two prompts is harder.
Applied exactly as in training (`numpy.interp`): straight lines between the points, 0 below the first
point and 1 above the last. Written in plain Python so scoring code that only needs the map does not
import numpy.
"""

from __future__ import annotations

import json
import math
from bisect import bisect_right
from dataclasses import dataclass
from pathlib import Path

FILE = "output_map.json"
POINTS = 21
FLAT: tuple[float, ...] = tuple(i / (POINTS - 1) for i in range(POINTS))


class OutputMapError(ValueError):
    """The model's output map is missing or broken."""


@dataclass(frozen=True)
class OutputMap:
    raw: tuple[float, ...]  # the model's raw score at 0%, 5%, ... 100% of the fitted prompts
    flat: tuple[float, ...] = FLAT

    def __post_init__(self) -> None:
        if len(self.raw) != len(self.flat) or len(self.raw) < 2:
            raise OutputMapError(f"the map needs matching raw and flat points, got {len(self.raw)}")
        for xs, name in ((self.raw, "raw"), (self.flat, "flat")):
            if not all(math.isfinite(x) for x in xs):
                raise OutputMapError(f"the map's {name} points must be finite numbers")
            if not all(a < b for a, b in zip(xs, xs[1:], strict=False)):
                raise OutputMapError(f"the map's {name} points must strictly rise")

    def __call__(self, score: float) -> float:
        xs, ys = self.raw, self.flat
        if score <= xs[0]:
            return ys[0]
        if score >= xs[-1]:
            return ys[-1]
        i = bisect_right(xs, score)
        x0, x1, y0, y1 = xs[i - 1], xs[i], ys[i - 1], ys[i]
        return y0 + (y1 - y0) * (score - x0) / (x1 - x0)

    @classmethod
    def identity(cls) -> OutputMap:
        return cls(FLAT)

    @classmethod
    def load(cls, model_dir: str | Path) -> OutputMap:
        path = Path(model_dir) / FILE
        try:
            body = json.loads(path.read_text(encoding="utf-8"))
            raw = tuple(float(x) for x in body["raw"])
            flat = tuple(float(x) for x in body.get("flat", FLAT))
        except FileNotFoundError:
            raise OutputMapError(f"{path} is missing; this is not a complete model folder") from None
        except (ValueError, KeyError, TypeError) as err:
            raise OutputMapError(f"{path} is not a valid output map ({err})") from None
        if len(raw) != POINTS:
            raise OutputMapError(f"{path} has {len(raw)} points; it needs {POINTS}")
        try:
            return cls(raw, flat)
        except OutputMapError as err:
            raise OutputMapError(f"{path}: {err}") from None
