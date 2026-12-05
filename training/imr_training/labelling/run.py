"""The run loop: collect what finished, send what is unlabelled, retry what could not be read, wait.

One pass (`step`) is safe to repeat and to interrupt, because a run's state lives in its folder.
`wait` repeats it for one run, or for several side by side (the bake-off's six), until every prompt
has a final answer from both judges.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping

from .pipeline import Labeller

NAMES = {"claude": "Claude", "openai": "OpenAI"}
OPEN_STATES = ("in_flight", "needs_retry", "missing")
MAX_IDLE_PASSES = 3  # passes with open prompts and nothing running before the loop gives up


def open_work(status: dict) -> dict[str, dict[str, int]]:
    """Prompts per judge that still need work: in flight, waiting for a retry, or never sent."""
    return {
        judge: {state: counts[state] for state in OPEN_STATES if counts[state]}
        for judge, counts in status["judges"].items()
    }


def batches_line(lab: Labeller) -> str:
    """'Claude 6/16 done, OpenAI 5/16 done' (batches)."""
    return ", ".join(f"{NAMES.get(n, n)} {v['done']}/{v['total']} done" for n, v in lab.progress().items())


def spend_line(lab: Labeller) -> str:
    """'spent $X of $Y (Claude $A of $B)': against the cap on everything, then each judge's own."""
    line = f"spent ${lab.spent_total():.2f} of ${lab.cap:.0f}"
    for name, cap in lab.judge_caps.items():
        line += f" ({NAMES.get(name, name)} ${lab.spent(name):.2f} of ${cap:.0f})"
    return line


def progress_line(lab: Labeller) -> str:
    """A lone run in one line: its batches, then the spend."""
    return f"{batches_line(lab)}, {spend_line(lab)}"


def progress_lines(runs: Mapping[str, Labeller]) -> list[str]:
    """Where the runs stand. Several runs get a line each and one line for the spend, because runs
    waited for together sit in one parent folder and so share one spend cap (pipeline.Ledger)."""
    if set(runs) == {""}:
        return [progress_line(runs[""])]
    any_run = next(iter(runs.values()))
    return [*(f"{label}: {batches_line(lab)}" for label, lab in runs.items()), spend_line(any_run)]


def step(lab: Labeller, names: list[str], max_batches: int | None = None) -> dict[str, dict[str, int]]:
    """One pass over a run. Returns the prompts per judge that are still open after it."""
    lab.collect(names)
    if any(counts["missing"] for counts in lab.status()["judges"].values()):
        lab.submit(names, max_batches=max_batches)
    if any(counts["needs_retry"] for counts in lab.status()["judges"].values()):
        lab.retry(names)
    return open_work(lab.status())


def wait(
    runs: Mapping[str, Labeller],
    names: list[str],
    poll: float,
    max_batches: int | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Step every run until none has open prompts, napping `poll` seconds between passes.

    `runs` maps a label to its run; the label starts that run's progress line (blank for a lone run).
    The runs have to share one parent folder. Safe to stop at any point and to call again."""
    idle = 0
    while True:
        left = {label: step(lab, names, max_batches) for label, lab in runs.items()}
        left = {label: judges for label, judges in left.items() if any(judges.values())}
        if not left:
            return
        running = sum(judge.get("in_flight", 0) for judges in left.values() for judge in judges.values())
        idle = 0 if running else idle + 1
        if idle >= MAX_IDLE_PASSES:
            stuck = left[""] if set(left) == {""} else left
            raise SystemExit(f"nothing in flight but prompts are still open: {stuck}. Check `status`.")
        stamp = time.strftime("%H:%M:%S")
        for line in progress_lines(runs):
            print(f"[{stamp}] {line}", flush=True)
        sleep(poll)


def run_all(
    lab: Labeller,
    names: list[str],
    poll: float,
    max_batches: int | None,
    sleep: Callable[[float], None] = time.sleep,
) -> dict:
    """Label everything in one run, then build labels.jsonl. Safe to stop at any point and rerun."""
    wait({"": lab}, names, poll, max_batches, sleep)
    spent = sum(lab.status()["spent_usd"].values())
    print(
        f"[{time.strftime('%H:%M:%S')}] every prompt has a final answer from both judges; spent ${spent:.2f}",
        flush=True,
    )
    counts = lab.build(names[0], names[1])
    return {"labels": counts, "status": lab.status()}
