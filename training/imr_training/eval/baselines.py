"""Baselines on the frozen test split, before any training (docs/SPEC.md Step 3, "Baselines first").

Complexity: the training mean; prompt length only; TF-IDF with ridge regression.
Type: the most common training type; TF-IDF with logistic regression.
Hyperparameters are chosen on the validation split only. Run: python -m imr_training.eval.baselines
"""

from __future__ import annotations

import argparse
import json
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LinearRegression, LogisticRegression, Ridge

from imr_training.eval import data
from imr_training.eval.metrics import complexity_metrics, per_type_mae, type_metrics
from imr_training.shared import REPO_ROOT

OUT = REPO_ROOT / "artifacts" / "eval" / "baselines.json"
RIDGE_ALPHAS = (0.3, 1.0, 3.0, 10.0)
LOGREG_CS = (1.0, 4.0, 16.0)


def _tfidf() -> TfidfVectorizer:
    return TfidfVectorizer(ngram_range=(1, 2), min_df=2, max_features=200_000, sublinear_tf=True)


def _length_feature(texts: list[str]) -> np.ndarray:
    return np.log1p([len(t) for t in texts]).reshape(-1, 1)


def _timed(fn: Callable[[list[str]], list], texts: list[str]) -> tuple[list, float]:
    t0 = time.perf_counter()
    out = fn(texts)
    return out, 1000 * (time.perf_counter() - t0) / max(len(texts), 1)


def fit_complexity(train: list[data.Example], val: list[data.Example]) -> dict[str, Callable]:
    """Each baseline as a function texts -> predictions."""
    y = np.array([e.complexity for e in train])
    xt = [e.text for e in train]
    mean = float(y.mean())
    length = LinearRegression().fit(_length_feature(xt), y)
    vec = _tfidf().fit(xt)
    xtr = vec.transform(xt)
    xv, yv = vec.transform([e.text for e in val]), np.array([e.complexity for e in val])
    best = min(RIDGE_ALPHAS, key=lambda a: np.abs(Ridge(alpha=a).fit(xtr, y).predict(xv) - yv).mean())
    ridge = Ridge(alpha=best).fit(xtr, y)
    return {
        "training_mean": lambda texts: [mean] * len(texts),
        "length_only": lambda texts: np.clip(length.predict(_length_feature(texts)), 0, 1).tolist(),
        f"tfidf_ridge(alpha={best})": lambda texts: np.clip(
            ridge.predict(vec.transform(texts)), 0, 1
        ).tolist(),
    }


def fit_type(train: list[data.Example], val: list[data.Example]) -> dict[str, Callable]:
    """Type baselines train only on rows with one agreed type (no soft targets here)."""
    tr = [e for e in train if e.type]
    va = [e for e in val if e.type]
    majority = Counter(e.type for e in tr).most_common(1)[0][0]
    vec = _tfidf().fit([e.text for e in tr])
    xtr, ytr = vec.transform([e.text for e in tr]), [e.type for e in tr]
    xv, yv = vec.transform([e.text for e in va]), [e.type for e in va]

    def val_acc(c: float) -> float:
        m = LogisticRegression(C=c, max_iter=2000).fit(xtr, ytr)
        return float(np.mean(m.predict(xv) == np.array(yv)))

    best = max(LOGREG_CS, key=val_acc)
    logreg = LogisticRegression(C=best, max_iter=2000).fit(xtr, ytr)
    return {
        "majority": lambda texts: [majority] * len(texts),
        f"tfidf_logreg(C={best})": lambda texts: logreg.predict(vec.transform(texts)).tolist(),
    }


def run(questions: Path = data.QUESTIONS, labels: Path = data.LABELS, out: Path = OUT) -> dict:
    # The same rows the model trains and is tested on: every answered row for complexity, and for the
    # type only the rows where both judges gave the same one.
    train, val, test = (data.load(s, questions, labels) for s in data.SPLITS)
    if not (train and val and test):
        raise SystemExit("no labelled rows: build the dataset and labels first")
    texts = [e.text for e in test]
    truth = [e.complexity for e in test]
    typed = data.agreed(test)
    report: dict = {
        "n": {"train": len(train), "validation": len(val), "test": len(test), "test_typed": len(typed)}
    }
    report["complexity"] = {}
    for name, fn in fit_complexity(train, val).items():
        pred, ms = _timed(fn, texts)
        m = complexity_metrics(pred, truth)
        m["ms_per_prompt"] = ms
        m["per_type"] = per_type_mae(pred, truth, [e.type or e.type_hint for e in test])
        report["complexity"][name] = m
    report["type"] = {}
    for name, fn in fit_type(train, val).items():
        pred, ms = _timed(fn, [e.text for e in typed])
        m = type_metrics(pred, [e.type for e in typed])
        m["ms_per_prompt"] = ms
        report["type"][name] = m
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--labels", type=Path, default=data.LABELS)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    r = run(labels=args.labels, out=args.out)
    for name, m in r["complexity"].items():
        rho, mae, band = m["spearman"], m["mae"], m["band_accuracy"]
        print(f"complexity {name:28} spearman {rho}  mae {mae:.3f}  band {band:.3f}")
    for name, m in r["type"].items():
        print(f"type       {name:28} acc {m['accuracy']:.3f}  macro-F1 {m['macro_f1']:.3f}")


if __name__ == "__main__":
    main()
