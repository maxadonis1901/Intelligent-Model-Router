"""Score the trained model on the test split, next to the baselines.

    python -m imr_training.eval.model --model artifacts/model/run-1/final

Uses the same rows as training and the baselines: complexity on every row both judges answered,
the type on the rows where they gave the same one.
Writes artifacts/eval/model.json and prints a table against artifacts/eval/baselines.json.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from imr_training.eval import data
from imr_training.eval.metrics import complexity_metrics, per_type_mae, type_metrics
from imr_training.shared import REPO_ROOT

OUT = REPO_ROOT / "artifacts" / "eval" / "model.json"
BASELINES = REPO_ROOT / "artifacts" / "eval" / "baselines.json"


def evaluate(predict, examples: list[data.Example]) -> dict:
    """`predict(texts)` returns dicts with `type` and `complexity`, as model.predict.Predictor does."""
    typed = data.agreed(examples)
    if not typed:
        raise SystemExit("no test rows with an agreed type")
    t0 = time.perf_counter()
    preds = predict([e.text for e in examples])
    ms = 1000 * (time.perf_counter() - t0) / len(examples)
    complexity = complexity_metrics([p["complexity"] for p in preds], [e.complexity for e in examples])
    complexity["ms_per_prompt"] = ms
    complexity["per_type"] = per_type_mae(
        [p["complexity"] for p in preds],
        [e.complexity for e in examples],
        [e.type or e.type_hint for e in examples],  # a row whose judges differ goes by the dataset's type
    )
    said = [p["type"] for p, e in zip(preds, examples, strict=True) if e.type]
    types = type_metrics(said, [e.type for e in typed if e.type])
    types["ms_per_prompt"] = ms
    return {"n": len(examples), "complexity": complexity, "type": types}


def table(model: dict, baselines: dict | None) -> str:
    def f(x):
        return "n/a" if x is None else f"{x:.3f}"

    lines = [f"{'':34} {'spearman':>8} {'mae':>6} {'band':>6}   {'type acc':>8} {'macro-F1':>8}"]
    rows = [("laya (this model)", model["complexity"], model["type"])]
    if baselines:
        for name, m in baselines["complexity"].items():
            rows.append((f"baseline {name}", m, None))
        for name, m in baselines["type"].items():
            rows.append((f"baseline {name}", None, m))
    for name, c, t in rows:
        left = f"{f(c['spearman']):>8} {f(c['mae']):>6} {f(c['band_accuracy']):>6}" if c else " " * 22
        right = f"{f(t['accuracy']):>8} {f(t['macro_f1']):>8}" if t else ""
        lines.append(f"{name[:34]:34} {left}   {right}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    from imr_training.model.predict import DEFAULT_MODEL, Predictor

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    ap.add_argument("--labels", type=Path, default=data.LABELS)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    report = evaluate(Predictor(args.model), data.load("test", labels=args.labels))
    report["model"] = str(args.model)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    base = json.loads(BASELINES.read_text()) if BASELINES.exists() else None
    print(
        f"Test split: complexity on {report['n']:,} prompts, "
        f"type on the {report['type']['n']:,} whose judges agreed"
    )
    print(table(report, base))
    print(f"Report: {args.out}")


if __name__ == "__main__":
    main()
