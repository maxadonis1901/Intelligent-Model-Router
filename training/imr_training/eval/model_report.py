"""docs/MODEL-REPORT.md: what the trained model does, in the order that matters for routing.

    python -m imr_training.eval.model_report --model artifacts/model/run-1/final

1. Spread           the model's scores on the balanced test prompts, raw and after the output map,
                    next to the labels'. PASS or FAIL against the mark, in the first line.
2. Order            does the model order prompts as the labels do, on every answered row; the two
                    judges' agreement with each other stands beside it as the ceiling.
3. Type             on the rows where both judges gave the same type.
4. By group         every pool, and prompts cut to fit against the rest.
5. Real difficulty  EmbedLLM's test questions (the bake-off used its val questions; any question in
                    our dataset is left out): does a higher score mean more models get it wrong,
                    against prompt length and random scores? And what sending the easiest share to
                    a cheap model costs in quality.
6. Twenty prompts   from "hi" to research mathematics, with what the model says about each.
"""

from __future__ import annotations

import argparse
import json
import re
import time
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from imr_training.bars import BANDS, band_shares, spread_passes
from imr_training.eval import data
from imr_training.eval.metrics import complexity_metrics, type_metrics
from imr_training.eval.outcomes import Outcome
from imr_training.labelling.bakeoff.stats import Check, Gap, gaps
from imr_training.labelling.measures import rank_correlation
from imr_training.pages import chart, one_line, table
from imr_training.shared import REPO_ROOT, project

REPORT = REPO_ROOT / "docs" / "MODEL-REPORT.md"
BASELINES = REPO_ROOT / "artifacts" / "eval" / "baselines.json"

LAYA, LENGTH, RANDOM = "laya", "prompt length", "random"
SHARES = (0.2, 0.4, 0.5, 0.6, 0.8)  # of the questions sent to the cheap model
RUN = 8  # words in a row that, found in our dataset, mark a question as one we trained on
SEEN = 0.5  # the share of a question's runs that must be found
CONFUSIONS = 8

READABLE = (
    "hi",
    "thanks, that worked!",
    "what are my upcoming tasks",
    "set a timer for 10 minutes",
    "What is the capital of Australia?",
    "translate 'good morning, see you soon' into Spanish",
    "fix the typo in the README: it says 'recieve'",
    "Write a haiku about autumn rain.",
    "Summarize in one sentence: the meeting moved to Thursday because two people were out sick; "
    "the budget review is unchanged.",
    "Write a Python function that removes duplicates from a list and keeps the order.",
    "Explain the difference between a process and a thread.",
    "Why does my React component re-render every time the parent's state changes, and how do I stop it?",
    "Write a SQL query for the top 3 customers by revenue in each region, ties broken by signup date.",
    "Fix the failing test in utils/date.py: it expects UTC but gets local time.",
    "Refactor this 600-line Express server into modules with dependency injection, keep every route's "
    "behaviour the same, and add tests for each route.",
    "Find and fix the data race in this lock-free queue; it only shows up under heavy load on ARM.",
    "Prove that there are infinitely many primes of the form 4k+3.",
    "Design a sharded, multi-region rate limiter that stays correct under clock skew and network "
    "partitions, and explain its failure modes.",
    "Derive the evidence lower bound for a hierarchical VAE with a learned prior, and say when the "
    "bound is tight.",
    "Prove or refute: every bounded linear operator on a separable Hilbert space has a non-trivial "
    "closed invariant subspace. Outline where known approaches break down.",
)


@dataclass(frozen=True)
class Answered:
    """One test row and what the model said about it."""

    example: data.Example
    said: dict  # the predictor's answer: type, type_confidence, complexity, complexity_raw, cut


def answer(predict: Callable[[list[str]], list[dict]], examples: Sequence[data.Example]) -> list[Answered]:
    said = predict([e.text for e in examples])
    return [Answered(e, s) for e, s in zip(examples, said, strict=True)]


def _complexity(rows: Iterable[Answered], field: str = "complexity") -> list[float]:
    return [float(row.said[field]) for row in rows]


def _labels(rows: Iterable[Answered]) -> list[float]:
    return [row.example.complexity for row in rows]


def _num(x: float | None, digits: int = 3) -> str:
    return "n/a" if x is None else f"{x:.{digits}f}"


# ------------------------------------------------------------------ 1. spread


def spread(rows: Sequence[Answered]) -> tuple[bool, list[str]]:
    """PASS when the model's scores on the balanced (grid) test prompts fill every band within the
    mark. The output map was fitted on validation prompts, so these are scores it never saw."""
    mark = project()["spread_pass_mark"]
    grid = [row for row in rows if row.example.pool == "grid"]
    shares = band_shares(_complexity(grid))
    passed = bool(grid) and spread_passes(shares)
    found = (
        f"The bands hold {min(shares.values()):.1%} to {max(shares.values()):.1%} of the model's scores "
        f"on the {len(grid):,} balanced test prompts, which the output map never saw."
        if grid
        else "There is no balanced (grid) prompt in the test split to measure it on."
    )
    verdict = (
        f"**Spread: {'PASS' if passed else 'FAIL'}.** Every band must hold "
        f"{mark['min_band_share']:.0%} to {mark['max_band_share']:.0%} of the scores. {found}"
    )
    if not grid:
        return False, [verdict]
    return passed, [
        verdict,
        "The labels (a prompt's place among the balanced training prompts):",
        chart(_labels(grid)),
        "The model's raw scores, before the output map:",
        chart(_complexity(grid, "complexity_raw")),
        "The model's complexity, after the map (what users get):",
        chart(_complexity(grid)),
        "The map only rises, so it moves prompts along the scale without changing their order.",
    ]


# ------------------------------------------------------------------ 2. order


def order(rows: Sequence[Answered], baselines: dict | None) -> list[str]:
    """How the model orders every answered test row against the labels, next to the baselines and
    to the judges' agreement with each other."""
    if not rows:
        raise ValueError("no test rows to measure the order on")
    m = complexity_metrics(_complexity(rows), _labels(rows))
    ceiling = rank_correlation([r.example.flat_a for r in rows], [r.example.flat_b for r in rows])
    found = [(f"**{LAYA}** (this model)", m)]
    found += [(f"baseline {name}", b) for name, b in (baselines or {}).get("complexity", {}).items()]
    body = table(
        ["scorer", "rank correlation", "mean error", "band right"],
        [(name, _num(b["spearman"]), _num(b["mae"]), _num(b["band_accuracy"])) for name, b in found]
        + [("judge A against judge B", _num(ceiling), "", "")],
    )
    return [
        f"On all {len(rows):,} answered test prompts, including those whose judges gave different types. "
        "Rank correlation: 1 is the labels' order exactly. The two judges' agreement with each other "
        "is roughly the most a model taught by them can reach.",
        body,
    ]


# ------------------------------------------------------------------ 3. type


def types(rows: Sequence[Answered], baselines: dict | None) -> list[str]:
    typed = [row for row in rows if row.example.type]
    if not typed:
        return ["No test prompt has a type both judges agreed on."]
    truth = [row.example.type for row in typed if row.example.type]
    said = [row.said["type"] for row in typed]
    m = type_metrics(said, truth)
    found = [(f"**{LAYA}** (this model)", m)]
    found += [(f"baseline {name}", b) for name, b in (baselines or {}).get("type", {}).items()]
    body = table(
        ["scorer", "accuracy", "macro F1"],
        [(name, f"{b['accuracy']:.1%}", _num(b["macro_f1"])) for name, b in found],
    )
    sure = float(np.mean([row.said["type_confidence"] for row in typed]))
    mistakes = Counter((t, s) for t, s in zip(truth, said, strict=True) if t != s)
    lines = [
        f"On the {len(typed):,} test prompts whose judges gave the same type.",
        body,
        f"The model's mean confidence in its type is {sure:.1%}; calibrated, it should be close to "
        f"its accuracy of {m['accuracy']:.1%}.",
    ]
    if mistakes:
        lines += [
            "Most common mistakes:",
            table(
                ["judges said", "model said", "prompts"],
                [(t, s, f"{n:,}") for (t, s), n in mistakes.most_common(CONFUSIONS)],
            ),
        ]
    return lines


# ------------------------------------------------------------------ 4. groups


def groups(rows: Sequence[Answered]) -> list[str]:
    """Every pool, and cut against uncut prompts: size, means, order and the band shares."""
    parts = [
        (pool, [r for r in rows if r.example.pool == pool]) for pool in sorted({r.example.pool for r in rows})
    ]
    parts += [
        ("cut", [r for r in rows if r.said.get("cut")]),
        ("not cut", [r for r in rows if not r.said.get("cut")]),
    ]
    body = table(
        ["group", "prompts", "label mean", "model mean", "rank correlation", *BANDS],
        [
            (
                name,
                f"{len(found):,}",
                f"{np.mean(_labels(found)):.2f}",
                f"{np.mean(_complexity(found)):.2f}",
                _num(rank_correlation(_complexity(found), _labels(found))) if len(found) > 1 else "n/a",
                *(f"{s:.0%}" for s in band_shares(_complexity(found)).values()),
            )
            for name, found in parts
            if found
        ],
    )
    return [
        "The band columns are the share of the group's prompts the model puts in each band. Only the grid "
        "is balanced: short asks should sit low, coding-agent prompts and follow-ups wherever they fall. "
        "A cut prompt was longer than the model reads; it saw the start and the end.",
        body,
    ]


# ------------------------------------------------------------------ 5. real difficulty


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def _runs(words: list[str]) -> set[str]:
    return {" ".join(words[i : i + RUN]) for i in range(len(words) - RUN + 1)}


def unseen(asked: Sequence[Outcome], ours: Iterable[str]) -> list[Outcome]:
    """The questions not in our dataset. A question is in it when half its runs of eight words are
    found there (case, spacing and punctuation aside); a shorter question when it is found whole."""
    runs = {o.source_id: _runs(_words(o.text)) for o in asked}
    wanted = set().union(*runs.values()) if runs else set()
    found: set[str] = set()
    corpus = []
    for text in ours:
        words = _words(text)
        corpus.append(" ".join(words))
        found |= _runs(words) & wanted
    whole = f" {' | '.join(corpus)} "

    def seen(o: Outcome) -> bool:
        if runs[o.source_id]:
            return len(runs[o.source_id] & found) >= SEEN * len(runs[o.source_id])
        return f" {' '.join(_words(o.text))} " in whole

    return [o for o in asked if not seen(o)]


@dataclass(frozen=True)
class Difficulty:
    lines: list[str]
    beats_length: bool
    beats_random: bool
    middle: dict[str, float]  # the middle value across benchmarks, per scorer
    over_length: Gap


def _check(asked: Sequence[Outcome], scores: Sequence[float], seed: int) -> Check:
    rng = np.random.default_rng(seed)
    by: dict[str, dict[str, list[float]]] = {LAYA: {}, LENGTH: {}, RANDOM: {}}
    known: dict[str, list[float]] = {}
    for o, s in zip(asked, scores, strict=True):
        known.setdefault(o.group, []).append(o.difficulty)
        by[LAYA].setdefault(o.group, []).append(float(s))
        by[LENGTH].setdefault(o.group, []).append(float(len(o.text)))
        by[RANDOM].setdefault(o.group, []).append(float(rng.random()))
    return Check("exam questions", known, by)


def difficulty(asked: Sequence[Outcome], scores: Sequence[float], seed: int = 0) -> Difficulty:
    """Does the model order each benchmark's questions by how many models get them wrong, clearly
    better than prompt length and than random scores (a paired bootstrap, as in the bake-off)?"""
    check = _check(asked, scores, seed)
    found = {(g.a, g.b): g for g in gaps([check], seed=seed)}
    per_group = {name: check.by_group(name) for name in (LAYA, LENGTH, RANDOM)}
    rows = [
        (
            group,
            f"{len(check.difficulty[group]):,}",
            *(_num(per_group[name][group]) for name in (LAYA, LENGTH, RANDOM)),
        )
        for group in sorted(check.difficulty)
    ]
    rows.append(
        ("**middle value**", f"{check.size():,}", *(_num(check.value(n)) for n in (LAYA, LENGTH, RANDOM)))
    )

    def against(other: str) -> tuple[bool, str]:
        g: Gap = found[(LAYA, other)]
        verdict = "YES" if g.clear else "NO"
        return g.clear, (
            f"Clearly better than {other}: {verdict} "
            f"(gap {g.gap:+.3f}, 95% interval {g.low:+.3f} to {g.high:+.3f})."
        )

    beats_length, on_length = against(LENGTH)
    beats_random, on_random = against(RANDOM)
    return Difficulty(
        [
            f"{check.size():,} exam questions from EmbedLLM's test set, none of them in our dataset. A "
            "question's difficulty is the share of 112 open models that got it wrong. Each column is the "
            "rank correlation with that difficulty inside one benchmark; the middle value across "
            "benchmarks counts, so one easy benchmark cannot carry a scorer.",
            table(["benchmark", "questions", LAYA, LENGTH, RANDOM], rows),
            on_length,
            on_random,
        ],
        beats_length,
        beats_random,
        {name: check.value(name) for name in (LAYA, LENGTH, RANDOM)},
        found[(LAYA, LENGTH)],
    )


@dataclass(frozen=True)
class Routed:
    share: float  # of the questions sent to the cheap model
    threshold: float  # the model's complexity below which a question goes there
    laya: float  # mean share of models that get those questions wrong
    length: float
    random: float


def routing_curve(asked: Sequence[Outcome], scores: Sequence[float], seed: int = 0) -> list[Routed]:
    """For each share: send that many of the questions with the lowest score to the cheap model, and
    measure how hard they really are. Lower is better; random routing sends an average mix."""
    wrong = np.array([o.difficulty for o in asked])
    laya = np.asarray(scores, dtype=float)
    length = np.array([len(o.text) for o in asked], dtype=float)
    coin = np.random.default_rng(seed).random(len(asked))  # breaks ties, never the file's order
    by_laya, by_length = np.lexsort((coin, laya)), np.lexsort((coin, length))
    curve = []
    for s in SHARES:
        k = max(1, round(s * len(asked)))
        cheap, shortest = by_laya[:k], by_length[:k]
        curve.append(
            Routed(
                s,
                float(laya[cheap].max()),
                float(wrong[cheap].mean()),
                float(wrong[shortest].mean()),
                float(wrong.mean()),
            )
        )
    return curve


def _routing_lines(curve: list[Routed]) -> list[str]:
    return [
        "Routing: send every question under a threshold to the cheap model. How hard are the questions "
        "sent there, as the share of models that get them wrong? Lower is better. All benchmarks "
        "together, as a router sees them.",
        table(
            ["sent to the cheap model", "laya threshold", LAYA, f"by {LENGTH}", RANDOM],
            [
                (
                    f"{r.share:.0%}",
                    f"{r.threshold:.2f}",
                    f"{r.laya:.1%}",
                    f"{r.length:.1%}",
                    f"{r.random:.1%}",
                )
                for r in curve
            ],
        ),
    ]


# ------------------------------------------------------------------ 6. readable prompts


def readable(predict: Callable[[list[str]], list[dict]]) -> list[str]:
    said = predict(list(READABLE))
    written = rank_correlation(list(range(len(READABLE))), [s["complexity"] for s in said])
    return [
        "Written from easiest to hardest by a person, before the model was trained. The model's order "
        f"agrees with that at rank correlation {written:.2f}; read the rows, not only the number.",
        table(
            ["#", "complexity", "band", "type", "prompt"],
            [
                (str(i), f"{s['complexity']:.2f}", s["band"], s["type"], one_line(text))
                for i, (text, s) in enumerate(zip(READABLE, said, strict=True), 1)
            ],
        ),
    ]


# ------------------------------------------------------------------ the page


def real_verdict(n: int, found: Difficulty, half: Routed | None) -> str:
    """The real-difficulty line at the top of the report, with the numbers that decided it."""
    m, g = found.middle, found.over_length
    gap = f"{g.gap:+.3f}, 95% interval {g.low:+.3f} to {g.high:+.3f}"
    on_random = (
        f"clearly ahead of random ({m[RANDOM]:.3f})"
        if found.beats_random
        else (f"not clearly ahead of random ({m[RANDOM]:.3f})")
    )
    order = (
        f"On {n:,} exam questions it never saw, the model orders them by how many of 112 open models get "
        f"each one wrong at {m[LAYA]:.3f} (rank correlation)"
    )
    if found.beats_length:
        text = (
            f"**Real difficulty: PASS.** {order}, clearly ahead of prompt length ({m[LENGTH]:.3f}; gap "
            f"{gap}) and {on_random}."
        )
    else:
        ahead = "ahead of" if g.gap > 0 else "no better than"
        text = (
            "**Real difficulty: FAIL.** The bar, set before training, is a clear win over prompt length. "
            f"{order}, {ahead} prompt length ({m[LENGTH]:.3f}) and {on_random}, but the gap over length "
            f"({gap}) is too small to be sure of."
        )
    if half is not None:
        helps = half.laya < min(half.length, half.random)
        text += (
            f" {'As a router it still helps' if helps else 'As a router'}: sending half the questions to the "
            f"cheap model by its score sends ones that {half.laya:.1%} of models get wrong, against "
            f"{half.length:.1%} by prompt length and {half.random:.1%} at random."
        )
    return text


def page(
    rows: Sequence[Answered],
    asked: Sequence[Outcome] | None,
    scores: Sequence[float] | None,
    predict: Callable[[list[str]], list[dict]],
    baselines: dict | None,
    model: str,
    missing: str = "",
) -> str:
    """The whole report. `asked` and `scores` are the difficulty questions and the model's complexity
    for each; None when they could not be had, and `missing` says why."""
    _, spread_lines = spread(rows)
    if asked and scores is not None:
        found = difficulty(asked, scores)
        curve = routing_curve(asked, scores)
        real = real_verdict(len(asked), found, next((r for r in curve if abs(r.share - 0.5) < 1e-9), None))
        real_lines = [*found.lines, *_routing_lines(curve)]
    else:
        real = f"**Real difficulty: NOT CHECKED ({missing or 'no questions'}).**"
        real_lines = [real]
    stamp = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())
    sections = [
        "# Model report",
        spread_lines[0],
        real,
        f"Model `{model}`, {len(rows):,} test prompts. Written by `python -m imr_training.eval.model_report` "
        f"at {stamp}.",
        "## 1. Spread",
        *spread_lines[1:],
        "## 2. Order",
        *order(rows, baselines),
        "## 3. Type",
        *types(rows, baselines),
        "## 4. By group",
        *groups(rows),
        "## 5. Real difficulty",
        *real_lines,
        "## 6. Twenty prompts to read",
        *readable(predict),
    ]
    return "\n\n".join(sections) + "\n"


def main(argv: list[str] | None = None) -> int:
    from imr_training.eval import outcomes
    from imr_training.model.predict import DEFAULT_MODEL, Predictor

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    ap.add_argument("--labels", type=Path, default=data.LABELS)
    ap.add_argument("--out", type=Path, default=REPORT)
    args = ap.parse_args(argv)

    predict = Predictor(args.model)
    rows = answer(predict, data.load("test", labels=args.labels))
    asked, scores, missing = None, None, ""
    try:
        everything = outcomes.embedllm("test")
    except OSError as e:  # offline, or the file moved: the report says so in its second line
        missing = f"could not get EmbedLLM's test questions: {e}"
    else:
        asked = unseen(everything, (row["text"] for row in data.read_jsonl(data.QUESTIONS)))
        print(f"==> {len(asked):,} of {len(everything):,} EmbedLLM test questions are not in our dataset")
        scores = [s["complexity"] for s in predict([o.text for o in asked])]
    baselines = json.loads(BASELINES.read_text()) if BASELINES.exists() else None
    text = page(rows, asked, scores, predict, baselines, str(args.model), missing)
    args.out.write_text(text, encoding="utf-8")
    print("\n".join(text.splitlines()[:5]))
    print(f"Report: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
