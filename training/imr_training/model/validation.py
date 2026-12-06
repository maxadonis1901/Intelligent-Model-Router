"""How well the model does on the validation split, read after every epoch.

Two numbers, each 0 to 1 when the model is any good:

    rank           does the model put the prompts in the same order of complexity as the labels
                   (Spearman's rank correlation of the two expected levels)
    type accuracy  on the prompts both judges gave the same type

The epoch's score is their mean, or the rank alone when no prompt has a type. The best score so far
decides which epoch becomes the final model. The model's own complexity scores are kept too, so the
bar chart shows whether its scores spread out or pile up in the middle.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

import numpy as np

from ..bars import band_chart
from ..labelling.measures import rank_correlation

CHOICE, SCORE = 0, 1  # Laya's question kinds (laya.common.QTYPES)

Record = tuple[int, Sequence[float], Sequence[float], int]  # kind, logits, target, options


def _expected_level(weights: np.ndarray) -> float:
    """The mean level of a distribution over levels 0..k-1, as 0 to 1."""
    k = len(weights)
    return float(weights @ np.arange(k) / (k - 1))


def _softmax(logits: Sequence[float]) -> np.ndarray:
    z = np.asarray(logits, dtype=float)
    p = np.exp(z - z.max())
    return p / p.sum()


@dataclass(frozen=True)
class Validation:
    complexity: list[float]  # the model's expected complexity per prompt, 0 to 1
    labels: list[float]  # the label's expected complexity per prompt, 0 to 1
    type_right: int
    type_items: int

    @property
    def rank(self) -> float:
        return rank_correlation(self.complexity, self.labels) if len(self.complexity) > 1 else 0.0

    @property
    def type_accuracy(self) -> float | None:
        return self.type_right / self.type_items if self.type_items else None

    @property
    def score(self) -> float:
        parts = [self.rank] + ([self.type_accuracy] if self.type_accuracy is not None else [])
        return sum(parts) / len(parts)

    def lines(self, epoch: int, of: int) -> list[str]:
        accuracy = "n/a" if self.type_accuracy is None else f"{self.type_accuracy:.3f}"
        return [
            f"validation after epoch {epoch}/{of}: score {self.score:.3f} "
            f"(complexity rank {self.rank:.3f} on {len(self.complexity):,} prompts, "
            f"type accuracy {accuracy} on {self.type_items:,})",
            "the model's complexity scores:",
            band_chart(self.complexity),
        ]


def read_records(records: Iterable[Record]) -> Validation:
    """A Validation from `(kind, logits, target, k)` records, as laya.train.calibration_records
    gives them (options in their written order, no randomness)."""
    complexity, labels, right, typed = [], [], 0, 0
    for kind, logits, target, k in records:
        p, t = _softmax(logits[:k]), np.asarray(target[:k], dtype=float)
        if kind == SCORE:
            complexity.append(_expected_level(p))
            labels.append(_expected_level(t / t.sum()))
        elif kind == CHOICE:
            typed += 1
            right += int(p.argmax() == t.argmax())
    return Validation(complexity, labels, right, typed)
