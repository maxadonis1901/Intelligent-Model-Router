"""Flat complexity: the judges' numbers only put prompts in order; the score is the place in that order.

A judge's raw scores bunch up (most prompts get "about 50"), and averaging two judges bunches them
further. So the numbers are never used as they are:

    1. Each judge's prompts are ordered by its overall score, with its criteria breaking ties, and a
       prompt gets its place in that order, 0 to 1 (`flat_a`, `flat_b`).
    2. The two places are added, the prompts are ordered once more by that sum, and the place in this
       last order is the complexity. The second ordering is what removes the pull to the middle.

The order is fixed on a reference set (in labelling: the balanced grid rows of the training split).
There the scores run evenly from 0 to 1, a fifth of the prompts in each band, however bunched the
judges were. Every other prompt is placed on the same scale without moving it, so 0.8 always means
"harder than 80% of a balanced mix of prompts" and a pool of easy asks is free to sit low.

Places are counted in whole half-ranks, so two prompts tie exactly or not at all.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass

from .parse import CRITERIA, CRITERION_MAX

KEY_STEP = len(CRITERIA) * CRITERION_MAX + 1  # 21: one overall point outweighs all five criteria together
DECIMALS = 6


def key(overall: int, criteria: Sequence[int] | None = None) -> int:
    """One judge's ordering key: the overall score first, the criteria (none in prompt v3) breaking ties."""
    return overall * KEY_STEP + sum(criteria or ())


@dataclass(frozen=True)
class Scale:
    """A sorted reference. A value's place is the share of the reference below it, ties counting half."""

    values: tuple[int, ...]

    def __post_init__(self) -> None:
        if not self.values:
            raise ValueError("an empty reference has no scale")

    @classmethod
    def of(cls, values: Iterable[int]) -> Scale:
        return cls(tuple(sorted(values)))

    def half_ranks(self, value: int) -> int:
        """Twice the mid-rank of `value`: a whole number, so equal places compare equal."""
        return bisect_left(self.values, value) + bisect_right(self.values, value)

    def position(self, value: int) -> float:
        return self.half_ranks(value) / (2 * len(self.values))


@dataclass(frozen=True)
class Flat:
    """Where one prompt sits: on each judge's own scale, and on the final one."""

    a: float
    b: float
    complexity: float

    def fields(self) -> dict[str, float]:
        """As written to the labels file, beside the judges' untouched answers."""
        return {"flat_a": self.a, "flat_b": self.b, "complexity": self.complexity}


@dataclass(frozen=True)
class Flattener:
    """The three scales a reference set fixes: judge A's, judge B's, and the one over both."""

    a: Scale
    b: Scale
    both: Scale

    @classmethod
    def fit(cls, keys: Iterable[tuple[int, int]]) -> Flattener:
        """`keys` holds one (judge A key, judge B key) per reference prompt."""
        pairs = list(keys)
        a, b = Scale.of(ka for ka, _ in pairs), Scale.of(kb for _, kb in pairs)
        return cls(a, b, Scale.of(a.half_ranks(ka) + b.half_ranks(kb) for ka, kb in pairs))

    def place(self, key_a: int, key_b: int) -> Flat:
        both = self.a.half_ranks(key_a) + self.b.half_ranks(key_b)
        return Flat(
            round(self.a.position(key_a), DECIMALS),
            round(self.b.position(key_b), DECIMALS),
            round(self.both.position(both), DECIMALS),
        )


def judged(row: dict) -> bool:
    """Both judges gave a usable answer for this label row."""
    return row.get("status") == "ok"


def row_keys(row: dict) -> tuple[int, int]:
    return key(row["complexity_a"], row["criteria_a"]), key(row["complexity_b"], row["criteria_b"])


def flatten(rows: Iterable[dict], reference: Callable[[dict], bool] = lambda row: True) -> dict[str, Flat]:
    """The flat scores of every label row both judges answered, by prompt id.

    `reference` picks the rows that fix the scale; the rest are placed on it.
    """
    keys = {row["id"]: (row_keys(row), reference(row)) for row in rows if judged(row)}
    flattener = Flattener.fit(pair for pair, in_reference in keys.values() if in_reference)
    return {pid: flattener.place(*pair) for pid, (pair, _) in keys.items()}
