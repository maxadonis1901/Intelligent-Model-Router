"""What the engine says about one prompt, and the complexity bands it is named by."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field

# The rubric bands, by the top of each range (project.json "complexity_bands"; a test keeps them equal).
BANDS: tuple[tuple[str, float], ...] = (
    ("trivial", 0.2),
    ("simple", 0.4),
    ("moderate", 0.6),
    ("hard", 0.8),
    ("expert", 1.0),
)
BAND_NAMES: tuple[str, ...] = tuple(name for name, _ in BANDS)


def band_for(complexity: float) -> str:
    """The band name for a complexity in [0, 1]: trivial up to 0.2, simple up to 0.4, and so on."""
    if not 0.0 <= complexity <= 1.0:
        raise ValueError(f"complexity must be in [0, 1], got {complexity}")
    for name, upto in BANDS:
        if complexity <= upto:
            return name
    raise AssertionError("the last band ends at 1.0")


@dataclass(frozen=True)
class Score:
    """The type and complexity of one prompt.

    `complexity` is evenly spread from 0 to 1 over a balanced mix of prompts: 0.8 means "harder than
    about 80% of them". `complexity_raw` is the model's own answer before that stretch. `cut` is true
    when the prompt was too long to read whole, so the model saw its start and its end only.
    `level_probabilities` is the model's probability for each band, trivial to expert.
    `complexity_confidence` says how sure the model is of the level (see its docstring).
    """

    type: str
    type_confidence: float
    complexity: float
    complexity_raw: float
    band: str
    cut: bool = False
    level_probabilities: tuple[float, ...] = field(default=())

    @property
    def complexity_confidence(self) -> float | None:
        """How sure the model is of the level: 1 minus the normalised entropy of `level_probabilities`.

        1 means all the weight is on one band; 0 means it is spread evenly over all five. On the test
        split, the 5% of prompts below 0.2 had a complexity more than 0.2 off 42% of the time, against
        10% for the rest (docs/DECISIONS.md). None when the engine gives no probabilities.
        """
        probs = [p for p in self.level_probabilities if p > 0]
        if len(self.level_probabilities) < 2 or not probs:
            return None
        total = sum(probs)
        entropy = -sum(p / total * math.log(p / total) for p in probs)
        return round(max(0.0, 1.0 - entropy / math.log(len(self.level_probabilities))), 4)

    def as_dict(self) -> dict:
        d = asdict(self)
        d["level_probabilities"] = list(self.level_probabilities)
        d["complexity_confidence"] = self.complexity_confidence
        return d
