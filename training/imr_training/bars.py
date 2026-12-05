"""How scores spread over the five complexity bands: the shares, a text bar chart, and the pass mark.

The label report, the bake-off report and the model report all show the same chart, so "flat" is
read the same way everywhere: a fifth of a balanced mix of prompts in every band.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping

from .shared import band_for, project

BANDS: tuple[str, ...] = tuple(band["name"] for band in project()["complexity_bands"])
BLOCKS_AT_100_PERCENT = 40


def band_shares(scores: Iterable[float]) -> dict[str, float]:
    """The share of `scores` (each 0 to 1) in every band, in band order. An empty band is 0.0."""
    counts = Counter(band_for(score) for score in scores)
    total = sum(counts.values())
    return {band: counts[band] / total if total else 0.0 for band in BANDS}


def band_chart(scores: Iterable[float]) -> str:
    """One line per band: its name, its range, its share, and a bar as long as the share."""
    edges = [0.0, *(band["upto"] for band in project()["complexity_bands"])]
    lines = []
    for (band, share), low, high in zip(band_shares(scores).items(), edges, edges[1:], strict=False):
        bar = "█" * round(share * BLOCKS_AT_100_PERCENT)
        lines.append(f"{band:<9} {low:.1f}-{high:.1f}  {share:6.1%}  {bar}".rstrip())
    return "\n".join(lines)


def spread_passes(shares: Mapping[str, float]) -> bool:
    """The pass mark for a balanced mix of prompts: no band too thin and none too full."""
    mark = project()["spread_pass_mark"]
    return all(mark["min_band_share"] <= shares[band] <= mark["max_band_share"] for band in BANDS)
