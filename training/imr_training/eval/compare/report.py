"""docs/COMPARISON-REPORT.md, from the saved answers. Free to write again at any time.

1. Exam questions   EmbedLLM's test questions none of our training saw. Does a higher score mean more
                    of 112 open models get the question wrong? Per benchmark, the middle value counts.
2. Routing          send the half with the lowest scores to the cheap model: how hard are those?
3. Our prompts      200 of our labelled test prompts: does the scorer order them as each judge does?
                    The two judges' agreement with each other is the ceiling.
4. Cost and speed   what was paid, per 1,000 prompts, and how long one answer took.
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from pathlib import Path
from statistics import median

import numpy as np

from ...labelling.bakeoff.stats import Check, gaps
from ...labelling.measures import rank_correlation
from ...pages import table
from ...shared import REPO_ROOT
from .run import FOLDER, answers, row_cost
from .scorers import EXAMS, FREE, INFO, ORDER, OURS

REPORT = REPO_ROOT / "docs" / "COMPARISON-REPORT.md"
SKIPPED = (
    "Not compared here: RouteLLM, NVIDIA's prompt task and complexity classifier, Arch-Router and "
    "semantic-router. Each runs on a local computer for free, so they can be added later without any spend."
)


def _num(x: float | None, digits: int = 3) -> str:
    return "n/a" if x is None or np.isnan(x) else f"{x:.{digits}f}"


def _scored(name: str, folder: Path) -> dict[str, float]:
    return {i: r["score"] for i, r in answers(name, folder).items() if r.get("score") is not None}


def exam_check(rows: Sequence[dict], scores: dict[str, dict[str, float]]) -> Check:
    """One Check over the exam questions every scorer named in `scores` answered."""
    ids = [r for r in rows if all(r["id"] in s for s in scores.values())]
    known: dict[str, list[float]] = {}
    by: dict[str, dict[str, list[float]]] = {name: {} for name in scores}
    for r in ids:
        known.setdefault(r["group"], []).append(r["difficulty"])
        for name, s in scores.items():
            by[name].setdefault(r["group"], []).append(s[r["id"]])
    return Check("exam questions", known, by)


def cheap_half(rows: Sequence[dict], s: dict[str, float], share: float = 0.5, seed: int = 0) -> float | None:
    """The mean share of models that get wrong the `share` of answered questions with the lowest score."""
    kept = [r for r in rows if r["id"] in s]
    if not kept:
        return None
    coin = np.random.default_rng(seed).random(len(kept))
    order = np.lexsort((coin, np.array([s[r["id"]] for r in kept])))
    k = max(1, round(share * len(kept)))
    return float(np.mean([kept[i]["difficulty"] for i in order[:k]]))


def page(sample: Sequence[dict], folder: Path = FOLDER, names: Sequence[str] = ORDER) -> str:
    exams = [r for r in sample if r["set"] == EXAMS]
    ours = [r for r in sample if r["set"] == OURS]
    scores = {n: _scored(n, folder) for n in names}
    present = [n for n in names if scores[n]]
    title = {n: INFO[n].title for n in names}

    # 1. exam questions: each scorer on its own answers, and its gap over length and over laya on the
    # questions both answered
    on_exams = [n for n in present if any(r["id"] in scores[n] for r in exams)]
    groups = sorted({r["group"] for r in exams})
    exam_rows, gap_rows, values = [], [], {}
    for n in on_exams:
        check = exam_check(exams, {n: scores[n]})
        per = check.by_group(n)
        values[n] = check.value(n)
        exam_rows.append(
            (title[n], f"{check.size():,}", *(_num(per.get(g)) for g in groups), f"**{_num(values[n])}**")
        )
        for ref in ("length", "laya"):
            if ref == n or ref not in on_exams:
                continue
            both = exam_check(exams, {n: scores[n], ref: scores[ref]})
            found = gaps([both])
            g = next(x for x in found if x.a == n and x.b == ref)
            back = next(x for x in found if x.a == ref and x.b == n)
            verdict = (
                "clearly better" if g.clear else ("clearly worse" if back.clear else "no clear difference")
            )
            gap_rows.append(
                (title[n], title[ref], f"{g.gap:+.3f}", f"{g.low:+.3f} to {g.high:+.3f}", verdict)
            )

    # 2. routing
    route_rows = []
    for n in on_exams:
        mine = [r["difficulty"] for r in exams if r["id"] in scores[n]]
        route_rows.append(
            (
                title[n],
                *(_num(cheap_half(exams, scores[n], s), 3) for s in (0.2, 0.5, 0.8)),
                _num(float(np.mean(mine))),
            )
        )

    # 3. our prompts
    ours_rows = []
    for n in [n for n in present if any(r["id"] in scores[n] for r in ours)]:
        kept = [r for r in ours if r["id"] in scores[n]]
        mine = [scores[n][r["id"]] for r in kept]
        ours_rows.append(
            (
                title[n],
                f"{len(kept):,}",
                *(
                    _num(rank_correlation(mine, [r[k] for r in kept]))
                    for k in ("flat_a", "flat_b", "complexity")
                ),
            )
        )
    if ours:
        ceiling = rank_correlation([r["flat_a"] for r in ours], [r["flat_b"] for r in ours])
        ours_rows.append(
            ("**judge A against judge B (the ceiling)**", f"{len(ours):,}", "1.000", _num(ceiling), "-")
        )

    # 4. cost and speed
    cost_rows = []
    for n in present:
        rows = list(answers(n, folder).values())
        paid = sum(row_cost(r) for r in rows)
        failed = sum(1 for r in rows if r.get("error"))
        ms = [r["ms"] for r in rows if r.get("ms") is not None and not r.get("error")]
        models = sorted({r["model"] for r in rows if r.get("model")})
        cost_rows.append(
            (
                title[n],
                ", ".join(models) or "-",
                f"{len(rows):,}",
                f"{failed:,}",
                f"${paid:.2f}",
                f"${1000 * paid / len(rows):.2f}" if rows else "-",
                "free" if INFO[n].provider == FREE else (f"{median(ms):,.0f} ms" if ms else "-"),
            )
        )

    stamp = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())
    missing = [title[n] for n in names if not scores[n]]
    head = [
        "# Comparison report",
        "How well does each scorer tell easy prompts from hard ones? Our model (laya) against free "
        "baselines, two hosted scoring models (jev and gpt-6-luna), two large models asked directly with "
        "the same rubric, and the two judges whose labels laya was trained on.",
        f"Written by `./start_comparison.sh report` at {stamp}.",
    ]
    if missing:
        head.append("Not run yet: " + ", ".join(missing) + ".")
    best = sorted(values.items(), key=lambda kv: -kv[1])
    if best:
        head.append(
            "On exam questions, from best to worst: "
            + ", ".join(f"{title[n]} {v:.3f}" for n, v in best)
            + "."
        )
    sections = [
        *head,
        "## 1. Exam questions",
        f"{len(exams):,} questions from EmbedLLM's test set, none of them in our dataset. A question's "
        "difficulty is the share of 112 open models that got it wrong. Each cell is the rank correlation "
        "with that difficulty inside one benchmark (1 is a perfect order, 0 is none). The last column, "
        "the middle value across benchmarks, is the one that counts, so one easy benchmark cannot carry "
        "a scorer.",
        table(["scorer", "answered", *groups, "middle value"], exam_rows) if exam_rows else "No answers yet.",
        "Is the difference real? A paired bootstrap on the questions both scorers answered (2,000 "
        'resamples). "Clearly" means the 95% interval stays on one side of zero and the gap is at '
        "least 0.03.",
        table(["scorer", "against", "gap", "95% interval", "verdict"], gap_rows) if gap_rows else "-",
        "## 2. Routing",
        "Send the questions with the lowest scores to a cheap model. How hard are the ones sent there, "
        "as the share of models that get them wrong? Lower is better. The last column is what random "
        "picks would give on the questions that scorer answered, at every share; compare each row with "
        "its own, since a scorer that has not answered every question is judged on fewer.",
        table(["scorer", "lowest 20%", "lowest 50%", "lowest 80%", "at random"], route_rows)
        if route_rows
        else "-",
        "## 3. Our prompts",
        f"{len(ours):,} of our labelled test prompts, spread over the pools (the grid of types and levels, "
        "coding-agent prompts, short asks, follow-ups) and from the lowest score to the highest. No real "
        "difficulty is known for them, so this asks: does the scorer order them as each judge does? "
        "laya was trained on labels from these two judges (on other prompts), so it has an advantage "
        "here that the exam questions do not give it.",
        table(["scorer", "prompts", "with judge A", "with judge B", "with the final label"], ours_rows)
        if ours_rows
        else "-",
        "## 4. Cost and speed",
        "What was paid, from each answer's real token usage. Time is one request, from this computer, "
        "with up to six in flight; laya's time is per prompt in batches on this computer.",
        table(
            [
                "scorer",
                "model that answered",
                "prompts",
                "no answer",
                "paid",
                "per 1,000 prompts",
                "median time",
            ],
            cost_rows,
        )
        if cost_rows
        else "-",
        "## Left out",
        SKIPPED,
    ]
    return "\n\n".join(sections) + "\n"


def write(sample: Sequence[dict], folder: Path = FOLDER, out: Path = REPORT) -> str:
    text = page(sample, folder)
    out.write_text(text, encoding="utf-8")
    return text
