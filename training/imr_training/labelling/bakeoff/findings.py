"""What the finished runs show: every number the rule reads, and the verdict the rule gives.

Three steps, from the files the runs left behind:

    1. Each version is read on our own prompts: unreadable replies, how bunched each judge's raw
       scores are, ties after flattening, how alike the two judges order the prompts.
    2. The versions that pass those limits are compared with real difficulty, on the exam questions
       and on the GitHub issues, beside the scorer each has to beat: prompt length alone.
    3. rule.decide names the winner, and says GO or NO-GO.

A version that failed step 1 is left out of step 2, so the versions still standing are compared on
every prompt they all labelled, not only on the ones a broken version happened to answer.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from ..flatten import flatten, judged
from ..measures import fullest_band, judge_agreement, repeatability, tie_share
from ..prompt import VERSIONS
from ..store import read_jsonl
from .rule import LENGTH, Verdict, VersionStats, decide, failed_checks
from .runs import Arena, Run, read_run
from .sample import EXAMS, ISSUES, OURS
from .stats import Check, Gap, beats, gaps

SIDES = ("a", "b")  # the label rows call the first judge A and the second B
CHECKS = {EXAMS: "exam questions", ISSUES: "GitHub issues"}  # part of the sample -> its check


@dataclass(frozen=True)
class Reading:
    """Everything measured about one version."""

    stats: VersionStats  # what the rule reads, on our own prompts
    agreement_all_prompts: float  # the two judges' agreement over the whole sample
    repeatability: dict[str, float]  # judge -> how alike it orders the prompts it was asked twice
    unlabelled: int  # prompts of the sample left without two usable labels
    ours: list[dict]  # the label rows of our own prompts


@dataclass(frozen=True)
class Findings:
    fake: bool  # made with fake judges: a test of the code, not of the judges
    judges: list[str]  # judge A, then judge B
    sample: list[dict]
    readings: dict[str, Reading]  # by version, in VERSIONS order
    checks: list[Check]  # against real difficulty, among the versions that passed step 1
    gaps: list[Gap]
    verdict: Verdict


def _reading(run: Run, ours: set[str], names: list[str]) -> Reading:
    own = [row for row in run.rows if row["id"] in ours]
    stats = VersionStats(
        run.version,
        parse_failures=max(run.unreadable.values()),
        top_band=max(fullest_band(own, side) for side in SIDES),
        ties=tie_share(own),
        agreement=judge_agreement(own),
        usd=run.usd,
    )
    return Reading(
        stats,
        agreement_all_prompts=judge_agreement(run.rows),
        repeatability={
            name: repeatability(run.rows, run.again, side) for name, side in zip(names, SIDES, strict=True)
        },
        unlabelled=sum(not judged(row) for row in run.rows),
        ours=own,
    )


def _by_group(known: list[dict], value_of: Mapping[str, float]) -> dict[str, list[float]]:
    """One value per known prompt, listed per group (benchmark) in the sample's order."""
    grouped: dict[str, list[float]] = {}
    for row in known:
        grouped.setdefault(row["group"], []).append(value_of[row["id"]])
    return grouped


def difficulty_checks(sample: Iterable[dict], labels: Mapping[str, Iterable[dict]]) -> list[Check]:
    """One check per part of the sample whose real difficulty is known, for the versions in `labels`
    (version -> its label rows) and for prompt length.

    Only prompts that every one of those versions labelled are compared, so each scorer is measured
    on the same prompts. A version's score is its final one: both judges, flattened among the
    part's prompts. A part with no such prompt gives no check.
    """
    usable = {version: {row["id"]: row for row in rows if judged(row)} for version, rows in labels.items()}
    if not usable:
        return []
    shared = set.intersection(*(set(rows) for rows in usable.values()))
    sample = list(sample)
    checks = []
    for part, name in CHECKS.items():
        known = [row for row in sample if row["part"] == part and row["id"] in shared]
        if not known:
            continue
        scores = {}
        for version, rows in usable.items():
            flat = flatten(rows[row["id"]] for row in known)
            scores[version] = _by_group(known, {pid: place.complexity for pid, place in flat.items()})
        scores[LENGTH] = _by_group(known, {row["id"]: float(len(row["text"])) for row in known})
        difficulty = _by_group(known, {row["id"]: row["difficulty"] for row in known})
        checks.append(Check(name, difficulty, scores))
    return checks


def measure(arena: Arena, names: list[str]) -> Findings:
    """Read the finished runs and apply the rule. runs.Unfinished while any run has open prompts."""
    runs = {version: read_run(arena, version, names) for version in VERSIONS}
    sample = read_jsonl(arena.sample_file)
    ours = {row["id"] for row in sample if row["part"] == OURS}
    readings = {version: _reading(run, ours, names) for version, run in runs.items()}
    passed = [version for version, reading in readings.items() if not failed_checks(reading.stats)]
    checks = difficulty_checks(sample, {version: runs[version].rows for version in passed})
    found = gaps(checks)
    verdict = decide([reading.stats for reading in readings.values()], beats(found))
    return Findings(arena.fake is not None, list(names), sample, readings, checks, found, verdict)
