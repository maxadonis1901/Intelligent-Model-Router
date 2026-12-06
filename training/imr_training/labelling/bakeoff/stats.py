"""Scores against known difficulty: how well a scorer's order matches the real one (Check), and
whether one scorer matches it clearly better than another (gaps, beats).

"Clearly better" is a paired bootstrap: the prompts are resampled 2,000 times, every scorer is
measured on the same resamples, and a gap is clear when the middle 95% of the differences stay
above zero and the gap itself is at least MIN_GAP.

What is measured on our own prompts, where no difficulty is known, is in labelling/measures.py.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from itertools import permutations

import numpy as np

from ..measures import rank_correlation

RESAMPLES = 2000
INTERVAL = (2.5, 97.5)  # the middle 95% of the resampled differences
MIN_GAP = 0.03  # a smaller gap in rank correlation changes nothing in use, however steady it is


@dataclass(frozen=True)
class Check:
    """One test against real difficulty. Per group (a benchmark), the known difficulty of each
    prompt and every scorer's score for it. Scores are only ever compared inside a group."""

    name: str
    difficulty: Mapping[str, Sequence[float]]  # group -> one value per prompt, higher is harder
    scores: dict[str, Mapping[str, Sequence[float]]]  # scorer -> group -> one score per prompt

    def by_group(self, scorer: str) -> dict[str, float]:
        """How well `scorer` orders each group's prompts by their real difficulty."""
        return {g: rank_correlation(self.scores[scorer][g], known) for g, known in self.difficulty.items()}

    def value(self, scorer: str) -> float:
        """The middle group's result, so that one easy benchmark cannot carry a scorer."""
        return float(np.median(list(self.by_group(scorer).values())))

    def size(self) -> int:
        return sum(len(known) for known in self.difficulty.values())


def resamples(check: Check, n: int = RESAMPLES, seed: int = 0) -> dict[str, np.ndarray]:
    """Every scorer's value on n resamples of the check's prompts, drawn with replacement inside
    each group. All scorers are measured on the same resamples."""
    rng = np.random.default_rng(seed)
    drawn: dict[str, list[np.ndarray]] = {scorer: [] for scorer in check.scores}
    for group in sorted(check.difficulty):
        known = np.asarray(check.difficulty[group], dtype=float)
        picks = rng.integers(len(known), size=(n, len(known)))
        for scorer, scores in check.scores.items():
            drawn[scorer].append(
                rank_correlation(np.asarray(scores[group], dtype=float)[picks], known[picks])
            )
    return {scorer: np.median(np.stack(values), axis=0) for scorer, values in drawn.items()}


@dataclass(frozen=True)
class Gap:
    """How much better scorer `a` matches real difficulty than scorer `b` on one check."""

    check: str
    a: str
    b: str
    gap: float  # a's value minus b's, on the prompts as they are
    low: float  # the 95% interval of that difference over the resamples
    high: float

    @property
    def clear(self) -> bool:
        """`a` is clearly better: resampling the prompts does not undo the gap, and the gap is large
        enough to matter. Two scorers that differ by a hair differ the same way in every resample,
        so being steady is not enough."""
        return self.low > 0 and self.gap >= MIN_GAP


def gaps(checks: Iterable[Check], n: int = RESAMPLES, seed: int = 0) -> list[Gap]:
    """The gap between every two scorers, in both directions, on every check."""
    found = []
    for check in checks:
        drawn = resamples(check, n, seed)
        for a, b in permutations(check.scores, 2):
            low, high = np.percentile(drawn[a] - drawn[b], INTERVAL)
            found.append(Gap(check.name, a, b, check.value(a) - check.value(b), float(low), float(high)))
    return found


def beats(found: Iterable[Gap]) -> set[tuple[str, str]]:
    """(better, worse) for each two scorers where one is clearly better on at least one check and
    the other is clearly better on none."""
    clear = {(g.a, g.b) for g in found if g.clear}
    return {(a, b) for a, b in clear if (b, a) not in clear}
