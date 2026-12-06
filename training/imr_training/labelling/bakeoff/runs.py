"""The bake-off's runs: every judge prompt version on the same sample.

Each version gets two ordinary labelling runs, in folders beside the labelling ones:

    bakeoff-<version>         the whole sample
    bakeoff-<version>-again   the prompts asked twice, once more

There is no spend cap: everything is sent, batch by batch, and a stopped bake-off continues where it
stopped. Sitting beside the labelling runs lets a lost Claude batch be told apart from all of theirs
(Labeller.known_batches).
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from ...eval.outcomes import SWEBENCH_RATING
from ...shared import REPO_ROOT, levels
from ..judge import make_judges
from ..pipeline import LABELS_DIR, Labeller, load_prompts, spent_usd
from ..prompt import VERSIONS
from ..run import wait
from ..store import read_jsonl
from .sample import EXAMS, ISSUES, saved_sample

RERUN = "./start_labeling.sh"  # its first step is the bake-off
ASKINGS = (False, True)  # every version is run on the whole sample, then again on the repeats


@dataclass(frozen=True)
class Arena:
    """Where one bake-off keeps its files. A fake one keeps them all, and its made-up judges'
    server, under a folder of its own, so nothing fake is ever read as real."""

    home: Path  # the sample and the report's numbers
    labels: Path  # the parent of its run folders
    report_page: Path
    fake: Path | None = None

    @classmethod
    def real(cls) -> Arena:
        return cls(REPO_ROOT / "artifacts" / "bakeoff", LABELS_DIR, REPO_ROOT / "docs" / "BAKEOFF-REPORT.md")

    @classmethod
    def under(cls, fake: Path) -> Arena:
        home = fake / "bakeoff"
        return cls(home, fake / "labels", home / "BAKEOFF-REPORT.md", fake)

    @property
    def sample_file(self) -> Path:
        return self.home / "sample.jsonl"

    @property
    def report_file(self) -> Path:
        return self.home / "report.json"

    def run_folder(self, version: str, again: bool = False) -> Path:
        return self.labels / f"bakeoff-{version}{'-again' if again else ''}"

    def run_folders(self) -> list[Path]:
        return [self.run_folder(version, again) for version in VERSIONS for again in ASKINGS]


def label_of(version: str, again: bool = False) -> str:
    """What a run is called in progress lines."""
    return f"{version} again" if again else version


def fake_signal(sample: Iterable[dict]) -> dict[str, float]:
    """How hard each prompt is, 0 to 1, for fake judges to follow: what is known about the exam
    questions and the issues, and the level our own prompts were written at."""
    hardest = max(SWEBENCH_RATING.values())
    of_level = {level: (2 * i + 1) / (2 * len(levels())) for i, level in enumerate(levels())}

    def hardness(row: dict) -> float:
        if row["part"] == EXAMS:
            return row["difficulty"]
        if row["part"] == ISSUES:
            return row["difficulty"] / hardest
        return of_level.get(row["level_hint"], 0.5)

    return {row["id"]: hardness(row) for row in sample}


# ------------------------------------------------------------------ the runs


def open_runs(arena: Arena, names: list[str]) -> dict[str, Labeller]:
    """The six runs by label, ready to step. Opening them sends and records nothing."""
    sample = saved_sample(arena.sample_file)
    prompts = load_prompts([arena.sample_file])
    repeats = {row["id"] for row in sample if row["repeat"]}
    asked = {False: prompts, True: [p for p in prompts if p.id in repeats]}
    signal = fake_signal(sample) if arena.fake else None

    def one(version: str, again: bool) -> Labeller:
        root = arena.run_folder(version, again)
        server = arena.fake / "server" / root.name if arena.fake else None
        # the fake judges answer a second asking a little differently, the way real ones do
        judges = make_judges(names, server, version, signal=signal, salt="again" if again else "")
        return Labeller(root, judges, asked[again])

    return {label_of(version, again): one(version, again) for version in VERSIONS for again in ASKINGS}


def run_bakeoff(
    arena: Arena, names: list[str], poll: float, sleep: Callable[[float], None] = time.sleep
) -> dict[str, Labeller]:
    """Label the sample with every version and build each run's labels file. Safe to stop at any
    point and to call again: what was sent is never sent twice."""
    runs = open_runs(arena, names)
    wait(runs, names, poll, sleep=sleep)
    judge_a, judge_b = names
    for lab in runs.values():
        lab.build(judge_a, judge_b)
    return runs


# ------------------------------------------------------------------ what a version's runs left behind


@dataclass(frozen=True)
class Run:
    """One version's results, read from its two run folders."""

    version: str
    rows: list[dict]  # one label row per prompt of the sample
    again: list[dict]  # one per prompt asked twice: its second answers
    unreadable: dict[str, float]  # judge -> share of its first replies that could not be read
    usd: float  # what the two runs cost


class Unfinished(RuntimeError):
    """A run has no complete labels file yet."""


def unreadable_first_replies(root: Path) -> dict[str, int]:
    """Per judge, the prompts of one run whose first reply could not be read. Each such prompt gets
    exactly one retry, so they are the prompts in the judge's retries file."""
    retries = sorted((root / "retries").glob("*.jsonl"))
    return {path.stem: len({row["prompt_id"] for row in read_jsonl(path)}) for path in retries}


def _finished_labels(root: Path, label: str) -> list[dict]:
    path = root / "labels.jsonl"
    if not path.exists():
        raise Unfinished(f"{label} is not finished: it has no labels file yet. Run {RERUN} again.")
    rows = read_jsonl(path)
    waiting = sum(row["status"] == "pending" for row in rows)
    if waiting:
        raise Unfinished(
            f"{label} is not finished: {waiting} prompts are still waiting for a judge. Run {RERUN} again."
        )
    return rows


def read_run(arena: Arena, version: str, names: list[str]) -> Run:
    """A finished version's results. Unfinished while either of its runs still has open prompts."""
    roots = [arena.run_folder(version, again) for again in ASKINGS]
    rows, again = (
        _finished_labels(root, label_of(version, a)) for root, a in zip(roots, ASKINGS, strict=True)
    )
    unread = [unreadable_first_replies(root) for root in roots]
    asked = len(rows) + len(again)
    shares = {name: sum(per_run.get(name, 0) for per_run in unread) / asked for name in names}
    return Run(version, rows, again, shares, sum(sum(spent_usd(root).values()) for root in roots))
