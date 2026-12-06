"""Small pieces of Markdown the reports share: a table, a chart block, prompts cut to one line.

The bake-off report, the label report and the model report are all read by a person, so they are
built from the same pieces and "flat", "trivial" and "expert" look the same in each.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import TypeVar

from .bars import BANDS, band_chart
from .shared import band_for

EXAMPLE_CHARS = 110

Item = TypeVar("Item")


def table(header: Sequence[str], rows: Iterable[Sequence[str]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join(lines)


def code_block(text: str) -> str:
    return f"```\n{text}\n```"


def chart(scores: Iterable[float]) -> str:
    """The share of `scores` in each band, as bars in a code block."""
    return code_block(band_chart(scores))


def share(part: int, whole: int) -> str:
    """'12.5%', or 'n/a' of nothing."""
    return f"{part / whole:.1%}" if whole else "n/a"


def one_line(text: str) -> str:
    """`text` on one line, cut to a length a person reads at a glance."""
    line = " ".join(text.split())
    return line if len(line) <= EXAMPLE_CHARS else line[: EXAMPLE_CHARS - 1] + "…"


def evenly(items: Sequence[Item], n: int) -> list[Item]:
    """n of `items`, spread from the first to the last; all of them when there are no more than n."""
    if len(items) <= n:
        return list(items)
    if n == 1:
        return [items[len(items) // 2]]
    return [items[round(i * (len(items) - 1) / (n - 1))] for i in range(n)]


def examples_by_band(scored: Iterable[tuple[float, str]], per_band: int) -> str:
    """Up to `per_band` (score, prompt) examples from every band, spread from the band's lowest
    score to its highest, as a code block. A band nobody landed in is listed empty."""
    in_band: dict[str, list[tuple[float, str]]] = {band: [] for band in BANDS}
    for score, text in scored:
        in_band[band_for(score)].append((score, text))
    listing = []
    for band, found in in_band.items():
        listing += [
            band,
            *(f"  {score:.2f}  {one_line(text)}" for score, text in evenly(sorted(found), per_band)),
        ]
    return code_block("\n".join(listing))
