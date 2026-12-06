"""What the label rows say about the judges, before anything is known about real difficulty.

    how bunched    the fullest band of a judge's raw scores
    how tied       the largest share of prompts on one exact final score
    how alike      the two judges' orders (rank correlation), their numbers (Krippendorff's alpha),
                   and one judge's two answers to the same prompt (repeatability)

The bake-off reads these to choose a judge prompt, and the label report prints them for the dataset.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence

import numpy as np
from scipy.stats import rankdata

from ..bars import band_shares
from .flatten import Flattener, judged, key, row_keys


def rank_correlation(x, y):
    """Spearman's rank correlation of x and y along the last axis: a float for two series, an array
    for two tables of series. Where one side never changes there is no order to compare: 0.0."""
    rx, ry = (rankdata(np.asarray(v, dtype=float), axis=-1) for v in (x, y))
    rx = rx - rx.mean(axis=-1, keepdims=True)
    ry = ry - ry.mean(axis=-1, keepdims=True)
    together = np.atleast_1d((rx * ry).sum(axis=-1))
    spread = np.atleast_1d(np.sqrt((rx**2).sum(axis=-1) * (ry**2).sum(axis=-1)))
    out = np.divide(together, spread, out=np.zeros_like(spread), where=spread > 0)
    return out if np.ndim(x) > 1 else float(out[0])


def raw_scores(rows: Iterable[dict], side: str) -> list[float]:
    """Judge `side`'s overall scores as given, 0 to 1, for the prompts it answered."""
    return [r[f"complexity_{side}"] / 100 for r in rows if r.get(f"complexity_{side}") is not None]


def fullest_band(rows: Iterable[dict], side: str) -> float:
    """The share of judge `side`'s raw scores that sit in its fullest band."""
    return max(band_shares(raw_scores(rows, side)).values())


def flat_scores(rows: Iterable[dict]) -> list[float]:
    """The final scores of the prompts both judges answered, flattened among themselves."""
    pairs = [row_keys(r) for r in rows if judged(r)]
    if not pairs:
        return []
    flattener = Flattener.fit(pairs)
    return [flattener.place(*pair).complexity for pair in pairs]


def tie_share(rows: Iterable[dict]) -> float:
    """The largest share of prompts on one exact final score. With no prompt answered by both
    judges nothing is told apart: 1.0."""
    scores = flat_scores(rows)
    return max(Counter(scores).values()) / len(scores) if scores else 1.0


def judge_agreement(rows: Iterable[dict]) -> float:
    """How alike the two judges order the prompts both answered (rank correlation of their keys)."""
    pairs = [row_keys(r) for r in rows if judged(r)]
    return rank_correlation([a for a, _ in pairs], [b for _, b in pairs]) if pairs else 0.0


def _keys(rows: Iterable[dict], side: str) -> dict[str, int]:
    return {
        r["id"]: key(r[f"complexity_{side}"], r.get(f"criteria_{side}"))
        for r in rows
        if r.get(f"complexity_{side}") is not None
    }


def repeatability(first: Iterable[dict], again: Iterable[dict], side: str) -> float:
    """How alike judge `side` orders the prompts it was asked twice."""
    one, two = _keys(first, side), _keys(again, side)
    both = sorted(one.keys() & two.keys())
    return rank_correlation([one[i] for i in both], [two[i] for i in both]) if both else 0.0


def krippendorff_alpha(a: Sequence[float], b: Sequence[float]) -> float:
    """Krippendorff's alpha for two judges who both scored every prompt, on an interval scale.

    1.0 is the same number every time, 0.0 is what chance gives. Unlike a rank correlation it also
    counts a judge who orders the prompts the same way but is always higher. With no spread in the
    scores there is nothing to agree on: 0.0.
    """
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    values = np.concatenate([a, b])
    if values.size < 2:
        return 0.0
    observed = np.mean((a - b) ** 2)
    expected = 2 * np.sum((values - values.mean()) ** 2) / (values.size - 1)
    return float(1 - observed / expected) if expected > 0 else 0.0
