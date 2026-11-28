"""The last labelling step: both judges' answers into dataset/labels.jsonl and docs/LABEL-REPORT.md.

complexity = (A + B) / 200; the type is kept only when both judges agree (combine.py). Rows where the
judges disagree on the type stay in the file with type None and are left out of training. The report
shows the complexity spread per judge and averaged, type agreement per type, the share of `other`
and how many rows training keeps.
"""

from __future__ import annotations

import time
from collections import Counter
from pathlib import Path

from ..shared import REPO_ROOT, band_for, type_names
from .pipeline import Labeller
from .store import read_jsonl

LABELS = REPO_ROOT / "dataset" / "labels.jsonl"
REPORT = REPO_ROOT / "docs" / "LABEL-REPORT.md"
BANDS = ("trivial", "simple", "moderate", "hard", "expert")


def trainable(row: dict) -> bool:
    """A row training uses: both judges answered and agreed on the type."""
    return row.get("status") == "ok" and bool(row.get("type_agreed"))


def _pct(n: int, d: int) -> str:
    return f"{100 * n / d:.1f}%" if d else "n/a"


def _bands(scores: list[float]) -> Counter:
    return Counter(band_for(s) for s in scores)


def report(rows: list[dict], judge_a: str, judge_b: str, models: dict[str, str]) -> str:
    ok = [r for r in rows if r["status"] == "ok"]
    keep = [r for r in ok if r["type_agreed"]]
    status = Counter(r["status"] for r in rows)
    skip = len(ok) - len(keep)
    stamp = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())
    lines = [
        "# Label report",
        "",
        f"Written by `python -m imr_training.labelling finalize` at {stamp}.",
        f"Judge A: `{models[judge_a]}` ({judge_a}). Judge B: `{models[judge_b]}` ({judge_b}).",
        "complexity = (A + B) / 200. The type is kept only when both judges give the same one.",
        "",
        "## Rows",
        "",
        "| | rows | share |",
        "|---|---:|---:|",
        f"| prompts | {len(rows):,} | 100% |",
        f"| both judges answered | {len(ok):,} | {_pct(len(ok), len(rows))} |",
        f"| types agree (used in training) | {len(keep):,} | {_pct(len(keep), len(rows))} |",
        f"| types differ (skipped in training) | {skip:,} | {_pct(skip, len(rows))} |",
        f"| a judge failed twice | {status['failed']:,} | {_pct(status['failed'], len(rows))} |",
        f"| still pending | {status['pending']:,} | {_pct(status['pending'], len(rows))} |",
        "",
        "Training rows per split: "
        + ", ".join(f"{s} {n:,}" for s, n in sorted(Counter(r["split"] for r in keep).items())),
        "",
        "## Complexity spread",
        "",
        "| band | " + " | ".join(BANDS) + " |",
        "|---|" + "---:|" * len(BANDS),
    ]
    series = {
        f"judge A ({judge_a})": [r["complexity_a"] / 100 for r in ok],
        f"judge B ({judge_b})": [r["complexity_b"] / 100 for r in ok],
        "averaged, all answered": [r["complexity"] for r in ok],
        "averaged, training rows": [r["complexity"] for r in keep],
    }
    for name, scores in series.items():
        c = _bands(scores)
        lines.append(f"| {name} | " + " | ".join(_pct(c[b], len(scores)) for b in BANDS) + " |")
    lines += ["", "Histogram of the averaged complexity (training rows), in tenths:", "", "```"]
    hist = Counter(min(int(r["complexity"] * 10), 9) for r in keep)
    top = max(hist.values(), default=1)
    for i in range(10):
        bar = "#" * round(40 * hist[i] / top)
        lines.append(f"{i / 10:.1f}-{(i + 1) / 10:.1f} {hist[i]:6,} {bar}")
    lines += ["```", "", "## Type agreement per type", ""]
    lines += [
        "By the type judge A gave. `kept` are rows where judge B gave the same type.",
        "",
        "| type | judge A | judge B | kept | agreement | share of training |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    ca, cb, ck = (
        Counter(r["type_a"] for r in ok),
        Counter(r["type_b"] for r in ok),
        Counter(r["type"] for r in keep),
    )
    for t in type_names():
        lines.append(
            f"| {t} | {ca[t]:,} | {cb[t]:,} | {ck[t]:,} | {_pct(ck[t], ca[t])} | {_pct(ck[t], len(keep))} |"
        )
    other = ca["other"] + cb["other"]
    lines += [
        "",
        f"Share of `other`: judge A {_pct(ca['other'], len(ok))}, judge B {_pct(cb['other'], len(ok))}"
        f" ({other:,} answers in all).",
        "",
        "## Most common disagreements",
        "",
        "| judge A | judge B | rows |",
        "|---|---|---:|",
    ]
    pairs = Counter((r["type_a"], r["type_b"]) for r in ok if not r["type_agreed"])
    lines += [f"| {a} | {b} | {n:,} |" for (a, b), n in pairs.most_common(15)]
    return "\n".join(lines) + "\n"


def finalize(
    lab: Labeller, judge_a: str, judge_b: str, labels: Path = LABELS, report_path: Path = REPORT
) -> dict:
    counts = lab.build(judge_a, judge_b, labels)
    rows = list(read_jsonl(labels))
    models = {judge_a: lab.judges[judge_a].model, judge_b: lab.judges[judge_b].model}
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(report(rows, judge_a, judge_b, models), encoding="utf-8")
    return {
        "labels": str(labels),
        "report": str(report_path),
        "rows": counts,
        "training_rows": sum(trainable(r) for r in rows),
    }
