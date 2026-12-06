"""The labelling loop: one question at a time, both judges at once, saved every SAVE_EVERY questions.

    for each open question:
        ask every judge that still needs it, at the same time (a usable answer, or TRIES calls)
        keep the replies in memory
        every SAVE_EVERY questions: append them to replies/<judge>.jsonl and print where it stands
    on any stop (an error, Ctrl-C): the call in flight finishes, everything received is saved, then
    the error goes up

A provider that does not answer (network down, overloaded) is waited for: `poll` seconds between
tries, PATIENCE tries in a row, before the TransientError stops the run. Out of credits and a refused
key stop at once. A rerun reads the files and asks only what is still open.
"""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor

from .costs import reply_cost
from .judge import TransientError
from .pipeline import TRIES, Labeller, _label
from .store import append_jsonl_rows

NAMES = {"claude": "Claude", "openai": "OpenAI"}
SAVE_EVERY = 25  # questions between saves
PATIENCE = 12  # tries in a row a provider may not answer before the run stops: an hour at 5 minutes


def _stamp() -> str:
    return time.strftime("%H:%M:%S")


def _money(per_judge: Mapping[str, float]) -> str:
    """'spent $X so far (Claude $A, OpenAI $B)'. For information only; nothing stops for money."""
    each = ", ".join(f"{NAMES.get(n, n)} ${usd:.2f}" for n, usd in sorted(per_judge.items()))
    return f"spent ${sum(per_judge.values()):.2f} so far" + (f" ({each})" if each else "")


def _duration(seconds: float) -> str:
    minutes = round(seconds / 60)
    return f"{minutes} min" if minutes < 90 else f"{minutes / 60:.1f} h"


def _worst(errors: list[BaseException]) -> BaseException:
    """The error to stop with when both judges failed: a person's fix before a wait."""
    return min(errors, key=lambda e: isinstance(e, TransientError))


class _Session:
    """One run of the loop over one Labeller: the replies not yet saved, and what has been spent."""

    def __init__(self, lab: Labeller, names: list[str], label: str):
        self.lab, self.names, self.label = lab, names, label
        self.unsaved: dict[str, list[dict]] = {name: [] for name in names}
        self.spent = Counter(dict.fromkeys(names, 0.0))  # every judge shows, even at $0
        self.spent.update(lab.spent_by_judge())  # then kept up to date from each reply, not reread
        self.total = len(lab.order)
        self.done = lab.done()
        self.asked = 0  # questions finished in this session, for the time left
        self.started = time.monotonic()

    def ask(self, name: str, pid: str, tries_so_far: int) -> None:
        """One judge, one question: called until the answer can be read, at most TRIES calls in all."""
        judge = self.lab.judges[name]
        for attempt in range(tries_so_far + 1, TRIES + 1):
            reply = judge.label_one(pid, self.lab.prompts[pid].text)
            row = reply.to_row() | {
                "model": judge.model,
                "prompt_version": self.lab.version,
                "attempt": attempt,
            }
            self.unsaved[name].append(row)
            self.spent[name] += reply_cost(row.get("usage"), judge.model)
            if _label(row, self.lab.version):
                return

    def save(self) -> None:
        """Append everything received since the last save: one write and one fsync per judge."""
        if not any(self.unsaved.values()):
            return
        self.lab.claim()
        for name, rows in self.unsaved.items():
            if rows:
                append_jsonl_rows(self.lab.reply_file(name), rows)
        self.unsaved = {name: [] for name in self.names}

    def line(self) -> str:
        left = ""
        if self.asked and self.done < self.total:
            per_question = (time.monotonic() - self.started) / self.asked
            left = f", about {_duration(per_question * (self.total - self.done))} left"
        prefix = f"{self.label}: " if self.label else ""
        return f"[{_stamp()}] {prefix}{self.done} of {self.total} questions done, {_money(self.spent)}{left}"


def label_all(
    lab: Labeller,
    names: list[str],
    poll: float,
    *,
    label: str = "",
    save_every: int = SAVE_EVERY,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Ask every open question until each judge has a usable answer or TRIES unusable ones.
    `label` starts the progress lines (the bake-off names its runs). Safe to stop and call again."""
    s = _Session(lab, names, label)
    down = 0
    pool = ThreadPoolExecutor(max_workers=len(names), thread_name_prefix="judge")
    try:
        while True:
            todo = lab.open_questions(names)
            if not todo:
                break
            try:
                for i, (pid, tries) in enumerate(todo, 1):
                    calls = [pool.submit(s.ask, name, pid, n) for name, n in tries.items()]
                    errors = [e for e in (c.exception() for c in calls) if e is not None]
                    if errors:
                        raise _worst(errors)
                    s.done += 1
                    s.asked += 1
                    down = 0
                    if i % save_every == 0:
                        s.save()
                        print(s.line(), flush=True)
                s.save()  # the last group, before the files are read again for what is still open
            except TransientError as e:
                s.save()
                down += 1
                if down >= PATIENCE:
                    raise
                print(
                    f"[{_stamp()}] a provider did not answer ({e}); everything so far is saved; "
                    f"trying again in {poll / 60:.0f} min ({down} of {PATIENCE - 1})",
                    flush=True,
                )
                sleep(poll)
    finally:
        # Ctrl-C or any error: let the calls in flight finish (they are paid for), then save them
        pool.shutdown(wait=True, cancel_futures=True)
        s.save()
    s.done = lab.done()
    print(s.line(), flush=True)


def run_all(
    lab: Labeller, names: list[str], poll: float, sleep: Callable[[float], None] = time.sleep
) -> dict:
    """Label every question in one run, then build labels.jsonl. Safe to stop at any point and rerun."""
    label_all(lab, names, poll, sleep=sleep)
    print(f"[{_stamp()}] every question has a final answer from both judges", flush=True)
    counts = lab.build(names[0], names[1])
    return {"labels": counts, "status": lab.status()}


def progress_lines(runs: Mapping[str, Labeller]) -> list[str]:
    """Where runs stand, from their files: a line per run, then what they have spent together."""
    lines, spent = [], Counter()
    for label, lab in runs.items():
        prefix = f"{label}: " if label else ""
        lines.append(f"{prefix}{lab.done()} of {len(lab.order)} questions done")
        spent.update(dict.fromkeys(lab.judges, 0.0) | lab.spent_by_judge())
    return [*lines, _money(spent)]
