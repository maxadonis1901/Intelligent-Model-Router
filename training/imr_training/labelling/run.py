"""The run loop: collect what finished, send what is unlabelled, retry what could not be read, wait.

One pass (`step`) is safe to repeat and to interrupt, because a run's state lives in its folder.
`wait` repeats it for one run, or for several side by side (the bake-off's six), until every prompt
has a final answer from both judges.
"""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Callable, Mapping

from .judge import TransientError
from .pipeline import Labeller

NAMES = {"claude": "Claude", "openai": "OpenAI"}
OPEN_STATES = ("in_flight", "needs_retry", "missing")
MAX_IDLE_PASSES = 3  # passes with open prompts and nothing running before the loop gives up
PATIENCE = 12  # passes in a row a provider may not answer before the run stops: an hour at 5 minutes


def open_work(status: dict) -> dict[str, dict[str, int]]:
    """Prompts per judge that still need work: in flight, waiting for a retry, or never sent."""
    return {
        judge: {state: counts[state] for state in OPEN_STATES if counts[state]}
        for judge, counts in status["judges"].items()
    }


def batches_line(lab: Labeller) -> str:
    """'Claude 6/16 done, OpenAI 5/16 done' (batches)."""
    return ", ".join(f"{NAMES.get(n, n)} {v['done']}/{v['total']} done" for n, v in lab.progress().items())


def spend_line(*labs: Labeller) -> str:
    """'spent $X so far (Claude $A, OpenAI $B)': what the runs have paid, from reported usage.
    For information only; nothing stops for money."""
    per_judge = Counter()
    for lab in labs:
        per_judge.update(dict.fromkeys(getattr(lab, "judges", ()), 0.0) | lab.spent_by_judge())
    each = ", ".join(f"{NAMES.get(n, n)} ${usd:.2f}" for n, usd in sorted(per_judge.items()))
    return f"spent ${sum(per_judge.values()):.2f} so far" + (f" ({each})" if each else "")


def progress_line(lab: Labeller) -> str:
    """A lone run in one line: its batches, then the spend."""
    return f"{batches_line(lab)}, {spend_line(lab)}"


def progress_lines(runs: Mapping[str, Labeller]) -> list[str]:
    """Where the runs stand: a lone run in one line; several runs a line each, then their spend."""
    if set(runs) == {""}:
        return [progress_line(runs[""])]
    return [*(f"{label}: {batches_line(lab)}" for label, lab in runs.items()), spend_line(*runs.values())]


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
    Safe to stop at any point and to call again.

    A provider that does not answer (network down, overloaded) is tried again every `poll` seconds,
    PATIENCE passes in a row, before the TransientError stops the run. A pass that fails half way is
    safe to repeat: a batch whose creation was cut off is looked up at the provider first."""
    idle = down = 0
    while True:
        try:
            left = {label: step(lab, names, max_batches) for label, lab in runs.items()}
        except TransientError as e:
            down += 1
            if down >= PATIENCE:
                raise
            print(
                f"[{time.strftime('%H:%M:%S')}] a provider did not answer ({e}); trying again in "
                f"{poll / 60:.0f} min ({down} of {PATIENCE - 1})",
                flush=True,
            )
            sleep(poll)
            continue
        down = 0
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
    spent = lab.spent()
    print(
        f"[{time.strftime('%H:%M:%S')}] every prompt has a final answer from both judges; spent ${spent:.2f}",
        flush=True,
    )
    counts = lab.build(names[0], names[1])
    return {"labels": counts, "status": lab.status()}
