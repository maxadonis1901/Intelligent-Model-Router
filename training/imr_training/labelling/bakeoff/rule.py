"""The bake-off rule: which judge prompt version labels the dataset, decided from numbers alone.

Fixed before any reply was seen:

    1. A version is dropped when its replies often cannot be read, when a judge piles its raw scores
       into one band, when too many prompts end on one exact final score, or when the two judges do
       not agree on the order of the prompts.
    2. A version is dropped when another that passed step 1 matches real difficulty clearly better.
    3. Of those left, the one whose judges agree most wins; when that is close, the cheaper one.
    4. GO only if the winner matches real difficulty clearly better than prompt length alone.

"Clearly better" is settled in stats.py (a resampling test and a smallest gap that counts); this
module only reads its result.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable
from dataclasses import dataclass

from ..prompt import VERSIONS

LENGTH = "length"  # the scorer every version has to beat: the number of characters in the prompt

MAX_PARSE_FAILURES = 0.01
MAX_BAND_SHARE = 0.45  # of a judge's raw scores in one band
MAX_TIES = 0.05
MIN_AGREEMENT = 0.60
CLOSE = 0.03  # agreement this near the best counts as equal, and cost decides
_ROUNDING = 1e-9


@dataclass(frozen=True)
class VersionStats:
    """The numbers step 1 and step 3 read, for one version."""

    version: str
    parse_failures: float  # share of first replies that could not be read; the worse judge
    top_band: float  # share of a judge's raw scores in its fullest band; the worse judge
    ties: float  # largest share of our prompts on one exact final score
    agreement: float  # rank correlation of the two judges on our prompts
    usd: float  # what the version's runs cost


@dataclass(frozen=True)
class Verdict:
    go: bool
    winner: str | None
    dropped: dict[str, list[str]]  # version -> why it was dropped
    notes: list[str]  # how the winner was chosen, in sentences


def failed_checks(stat: VersionStats) -> list[str]:
    """Why step 1 drops this version; empty when it passes."""
    checks = [
        (
            stat.parse_failures > MAX_PARSE_FAILURES,
            f"{stat.parse_failures:.1%} of first replies could not be read (limit {MAX_PARSE_FAILURES:.0%})",
        ),
        (
            stat.top_band > MAX_BAND_SHARE,
            f"a judge put {stat.top_band:.0%} of its raw scores in one band (limit {MAX_BAND_SHARE:.0%})",
        ),
        (
            stat.ties > MAX_TIES,
            f"{stat.ties:.1%} of the prompts share one final score (limit {MAX_TIES:.0%})",
        ),
        (
            stat.agreement < MIN_AGREEMENT,
            f"the judges agree on the order only {stat.agreement:.2f} (limit {MIN_AGREEMENT:.2f})",
        ),
    ]
    return [why for failed, why in checks if failed]


def decide(stats: Iterable[VersionStats], beats: Collection[tuple[str, str]]) -> Verdict:
    """Apply the rule. `beats` holds (better, worse) for each pair of scorers, the versions and
    LENGTH, where one matches real difficulty clearly better than the other."""
    stats = list(stats)
    dropped = {s.version: why for s in stats if (why := failed_checks(s))}
    passed = [s for s in stats if s.version not in dropped]
    for s in passed:
        better = [other.version for other in passed if (other.version, s.version) in beats]
        if better:
            dropped[s.version] = [f"{' and '.join(better)} matched real difficulty clearly better"]
    left = [s for s in passed if s.version not in dropped]
    if not left:
        return Verdict(False, None, dropped, ["No version passed every check, so there is no winner."])

    best = max(left, key=lambda s: s.agreement)
    close = [s for s in left if best.agreement - s.agreement <= CLOSE + _ROUNDING]
    winner = min(close, key=lambda s: (s.usd, VERSIONS.index(s.version)))
    if len(left) == 1:
        notes = [f"{winner.version} is the only version left."]
    elif winner is best:
        notes = [f"{winner.version} wins: its judges agree most on the order ({winner.agreement:.2f})."]
    else:
        notes = [
            f"{winner.version} wins: its judges agree {winner.agreement:.2f}, within {CLOSE} of the best "
            f"({best.version}, {best.agreement:.2f}), and it costs less "
            f"(${winner.usd:.2f} against ${best.usd:.2f})."
        ]
    go = (winner.version, LENGTH) in beats
    notes.append(
        f"{winner.version} matches real difficulty clearly better than prompt length alone."
        if go
        else f"{winner.version} does not match real difficulty clearly better than prompt length alone."
    )
    return Verdict(go, winner.version, dropped, notes)
