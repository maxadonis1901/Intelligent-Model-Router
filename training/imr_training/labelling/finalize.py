"""The last labelling step: both judges' answers into dataset/labels.jsonl, flat, and the report that
shows it (docs/LABEL-REPORT.md).

    1. The run folder's labels are built: both judges side by side, untouched (combine.py).
    2. Every row both judges answered gets its flat scores (flatten.py). The scale is fixed by the
       grid prompts of the training split, the balanced part of the dataset, so there a fifth of the
       prompts sits in every band. Every other prompt is placed on that scale.
    3. The report says first whether the spread passes, then shows how it was reached.

Every answered row trains complexity. Only rows where both judges named the same type train the
type too: where they differ there is no type to teach, but the order is still known.
"""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Iterable, Mapping
from pathlib import Path

from ..bars import BANDS, band_shares, spread_passes
from ..dataset.clean import find_secret
from ..pages import chart, examples_by_band, share, table
from ..shared import REPO_ROOT, project, type_names
from .flatten import flatten, judged
from .measures import judge_agreement, krippendorff_alpha
from .pipeline import Labeller
from .store import read_jsonl, write_jsonl_atomic, write_text_atomic

LABELS = REPO_ROOT / "dataset" / "labels.jsonl"
REPORT = REPO_ROOT / "docs" / "LABEL-REPORT.md"
EXAMPLES_PER_BAND = 5
BAND_WIDTH = 1 / len(BANDS)
HELD_OUT = ("validation", "test")


class NoScale(ValueError):
    """No prompt that fixes the scale was answered by both judges."""


def fixes_the_scale(row: dict) -> bool:
    """The balanced grid prompts of the training split: the rows the final scale is fitted on."""
    return row.get("pool") == "grid" and row.get("split") == "train"


def held_out(row: dict) -> bool:
    """Grid prompts of validation and test: balanced too, but placed on the scale, not fitting it."""
    return row.get("pool") == "grid" and row.get("split") in HELD_OUT


def flat_rows(rows: Iterable[dict]) -> list[dict]:
    """The label rows with `flat_a`, `flat_b` and `complexity` added to every row both judges
    answered. The judges' own answers are left as they are; the rows given are not changed."""
    rows = list(rows)
    if not any(judged(row) and fixes_the_scale(row) for row in rows):
        raise NoScale(
            "No grid prompt of the training split has answers from both judges, so there is no scale to "
            "place the prompts on. Finish labelling (./start_labeling.sh), then run ./finalize_labeling.sh "
            "again."
        )
    flat = flatten(rows, reference=fixes_the_scale)
    return [row | flat[row["id"]].fields() if row["id"] in flat else dict(row) for row in rows]


def trainable(row: dict) -> bool:
    """A row training uses: both judges answered. It trains the type too when row["type"] is set."""
    return judged(row)


def _scores(rows: Iterable[dict]) -> list[float]:
    return [row["complexity"] for row in rows if "complexity" in row]


def _range(scores: list[float]) -> str:
    shares = band_shares(scores).values()
    return f"{min(shares):.1%} to {max(shares):.1%}"


def spread_verdict(rows: list[dict]) -> tuple[bool, str]:
    """PASS when every band holds its share of the final scores, on the grid prompts that fix the
    scale and, apart, on the grid prompts of validation and test that were only placed on it."""
    mark = project()["spread_pass_mark"]
    parts = [
        (
            _scores(row for row in rows if fixes_the_scale(row)),
            "grid prompts of the training split, which fix the scale",
        ),
        (_scores(row for row in rows if held_out(row)), "of validation and test, placed on it"),
    ]
    parts = [(scores, name) for scores, name in parts if scores]
    passed = all(spread_passes(band_shares(scores)) for scores, _ in parts)
    found = " and ".join(f"{_range(scores)} on the {len(scores):,} {name}" for scores, name in parts)
    return passed, (
        f"**Spread: {'PASS' if passed else 'FAIL'}.** Every band must hold "
        f"{mark['min_band_share']:.0%} to {mark['max_band_share']:.0%} of the final scores. "
        f"The bands hold {found}."
    )


# ------------------------------------------------------------------ the report


def _rows_table(rows: list[dict]) -> str:
    status = Counter(row["status"] for row in rows)
    ok = [row for row in rows if judged(row)]
    typed = sum(row["type_agreed"] for row in ok)
    counts = [
        ("prompts", len(rows)),
        ("both judges answered", len(ok)),
        ("types agree: teach the type too", typed),
        ("types differ: teach complexity only", len(ok) - typed),
        ("a judge failed twice", status["failed"]),
        ("still pending", status["pending"]),
    ]
    body = table(["", "rows", "share"], [(name, f"{n:,}", share(n, len(rows))) for name, n in counts])
    per_split = Counter(row["split"] for row in ok)
    return f"{body}\n\nAnswered rows per split: " + ", ".join(
        f"{split} {n:,}" for split, n in sorted(per_split.items())
    )


def _spread(ok: list[dict], models: Mapping[str, str]) -> list[str]:
    (model_a, model_b) = models.values()
    scores = _scores(ok)
    ties = Counter(scores)
    pools = sorted({row["pool"] for row in ok})
    per_pool = table(
        ["pool", "prompts", *BANDS],
        [
            (pool, f"{len(found):,}", *(f"{s:.1%}" for s in band_shares(found).values()))
            for pool in pools
            for found in [_scores(row for row in ok if row["pool"] == pool)]
        ],
    )
    held = _scores(row for row in ok if held_out(row))
    return [
        "## How the scores spread",
        "The judges' own numbers bunch up; they are used only to put the prompts in order. The final "
        "score is a prompt's place in that order (labelling/flatten.py).",
        f"Judge A (`{model_a}`), raw overall scores:",
        chart(row["complexity_a"] / 100 for row in ok),
        f"Judge B (`{model_b}`), raw overall scores:",
        chart(row["complexity_b"] / 100 for row in ok),
        "Final score, grid prompts of the training split:",
        chart(_scores(row for row in ok if fixes_the_scale(row))),
        *(["Final score, grid prompts of validation and test:", chart(held)] if held else []),
        f"{len(ties):,} distinct final scores among {len(scores):,} prompts; the largest tie holds "
        f"{max(ties.values(), default=0):,}.",
        "Every pool, on the same scale. Only the grid is balanced; a pool of easy asks should sit low.",
        per_pool,
    ]


def _agreement(ok: list[dict]) -> list[str]:
    gaps = [abs(row["flat_a"] - row["flat_b"]) for row in ok]
    mean_gap = sum(gaps) / len(gaps) if gaps else 0.0
    measures = [
        ("rank correlation of the two orders", f"{judge_agreement(ok):.3f}", "1 is the same order"),
        (
            "Krippendorff's alpha, raw overall scores",
            f"{krippendorff_alpha([r['complexity_a'] for r in ok], [r['complexity_b'] for r in ok]):.3f}",
            "1 is the same number, 0 is chance",
        ),
        ("mean gap between the two places", f"{mean_gap:.3f}", "0 is the same place"),
        (
            "places more than one band apart",
            share(sum(gap > BAND_WIDTH for gap in gaps), len(gaps)),
            f"a gap over {BAND_WIDTH:.1f}",
        ),
    ]
    return [
        "## Do the judges agree",
        table(["measure", "value", "reading"], measures),
        "Where the judges place a prompt further apart, training teaches a wider target around its "
        "score. Whether a judge orders a prompt the same way when asked twice is measured by the "
        "bake-off: see docs/BAKEOFF-REPORT.md.",
    ]


def _types(ok: list[dict]) -> list[str]:
    typed = [row for row in ok if row["type_agreed"]]
    by_a, by_b, agreed = (
        Counter(row[field] for row in found)
        for field, found in (("type_a", ok), ("type_b", ok), ("type", typed))
    )
    per_type = table(
        ["type", "judge A", "judge B", "agreed", "agreement", "share of type rows"],
        [
            (
                t,
                f"{by_a[t]:,}",
                f"{by_b[t]:,}",
                f"{agreed[t]:,}",
                share(agreed[t], by_a[t]),
                share(agreed[t], len(typed)),
            )
            for t in type_names()
        ],
    )
    pairs = Counter((row["type_a"], row["type_b"]) for row in ok if not row["type_agreed"])
    return [
        "## Type agreement per type",
        "By the type judge A gave. `agreed` are the rows where judge B gave the same type.",
        per_type,
        f"Share of `other`: judge A {share(by_a['other'], len(ok))}, "
        f"judge B {share(by_b['other'], len(ok))}.",
        "## Most common disagreements",
        table(["judge A", "judge B", "rows"], [(a, b, f"{n:,}") for (a, b), n in pairs.most_common(15)]),
    ]


def _examples(ok: list[dict], texts: Mapping[str, str]) -> list[str]:
    scored = (
        (row["complexity"], texts[row["id"]])
        for row in ok
        if row["id"] in texts and find_secret(texts[row["id"]]) is None
    )
    return [
        "## What the labels call easy and hard",
        f"Up to {EXAMPLES_PER_BAND} prompts from each band, with their final score. Worth reading: does "
        "the order look right? A prompt that looks like it holds a secret is never shown.",
        examples_by_band(scored, EXAMPLES_PER_BAND),
    ]


def report(rows: list[dict], texts: Mapping[str, str], models: Mapping[str, str], version: str) -> str:
    """The label report for flat rows. `texts` maps prompt id to prompt; `models` maps judge A's
    name to its model, then judge B's."""
    ok = [row for row in rows if judged(row)]
    (name_a, model_a), (name_b, model_b) = models.items()
    stamp = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())
    sections = [
        "# Label report",
        spread_verdict(rows)[1],
        f"Written by `python -m imr_training.labelling finalize` at {stamp}, from judge prompt {version}. "
        f"Judge A: `{model_a}` ({name_a}). Judge B: `{model_b}` ({name_b}).",
        "## Rows",
        _rows_table(rows),
        *_spread(ok, models),
        *_agreement(ok),
        *_types(ok),
        *_examples(ok, texts),
    ]
    return "\n\n".join(sections) + "\n"


def summary(rows: list[dict], passed: bool) -> list[str]:
    """A few lines for the person who ran finalize."""
    status = Counter(row["status"] for row in rows)
    answered = status["ok"]
    typed = sum(bool(row.get("type_agreed")) for row in rows if judged(row))
    return [
        f"{len(rows):,} prompts: {status['ok']:,} answered by both judges, {status['failed']:,} failed, "
        f"{status['pending']:,} still pending.",
        f"Training rows: {answered:,} ({typed:,} teach the type too, {answered - typed:,} complexity only).",
        f"Spread: {'PASS' if passed else 'FAIL'}.",
    ]


def finalize(
    lab: Labeller, judge_a: str, judge_b: str, labels: Path = LABELS, report_path: Path = REPORT
) -> dict:
    """Build the run's labels, flatten them into `labels` and write the report. NoScale when no
    grid prompt of the training split was answered by both judges; then neither `labels` nor the
    report is written."""
    counts = lab.build(judge_a, judge_b)
    rows = flat_rows(read_jsonl(lab.root / "labels.jsonl"))
    texts = {pid: prompt.text for pid, prompt in lab.prompts.items()}
    models = {judge_a: lab.judges[judge_a].model, judge_b: lab.judges[judge_b].model}
    passed, _ = spread_verdict(rows)
    write_jsonl_atomic(labels, rows)
    write_text_atomic(report_path, report(rows, texts, models, lab.version))
    return {
        "labels": str(labels),
        "report": str(report_path),
        "rows": counts,
        "training_rows": sum(trainable(row) for row in rows),
        "type_rows": sum(trainable(row) and row["type_agreed"] for row in rows),
        "spread": "PASS" if passed else "FAIL",
        "summary": summary(rows, passed),
    }
