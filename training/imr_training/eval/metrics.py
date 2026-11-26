"""Metrics for the test-split report (docs/SPEC.md Step 3, "Evaluate").

Complexity: Spearman correlation, mean absolute error, band accuracy and calibration error.
Type: accuracy, macro F1 and a confusion matrix over the 15 type names.

Calibration error for a point prediction is the reliability-diagram error used for regression:
bin the predictions into ten equal-width bins on [0, 1] and take the count-weighted mean of
|mean prediction - mean label| per bin. 0 means the predictions are, on average, what they claim.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence

import numpy as np
from scipy.stats import spearmanr

from imr_training.shared import band_for, type_names

CAL_BINS = 10


def calibration_error(pred: Sequence[float], true: Sequence[float], bins: int = CAL_BINS) -> float:
    p, t = np.asarray(pred, float), np.asarray(true, float)
    idx = np.minimum((p * bins).astype(int), bins - 1)
    err = 0.0
    for b in range(bins):
        m = idx == b
        if m.any():
            err += m.sum() * abs(p[m].mean() - t[m].mean())
    return float(err / len(p))


def complexity_metrics(pred: Sequence[float], true: Sequence[float]) -> dict:
    p = np.clip(np.asarray(pred, float), 0.0, 1.0)
    t = np.asarray(true, float)
    if len(p) != len(t) or not len(p):
        raise ValueError("pred and true must be non-empty and the same length")
    rho = spearmanr(p, t).statistic if np.ptp(p) > 0 and np.ptp(t) > 0 else float("nan")
    bands = [band_for(float(a)) == band_for(float(b)) for a, b in zip(p, t, strict=True)]
    return {
        "n": int(len(p)),
        "spearman": None if np.isnan(rho) else float(rho),
        "mae": float(np.abs(p - t).mean()),
        "band_accuracy": float(np.mean(bands)),
        "calibration_error": calibration_error(p, t),
    }


def type_metrics(pred: Sequence[str], true: Sequence[str], labels: list[str] | None = None) -> dict:
    labels = labels or type_names()
    if len(pred) != len(true) or not len(pred):
        raise ValueError("pred and true must be non-empty and the same length")
    pos = {name: i for i, name in enumerate(labels)}
    cm = np.zeros((len(labels), len(labels)), int)
    for p, t in zip(pred, true, strict=True):
        cm[pos[t], pos[p]] += 1
    f1s = []
    for i in range(len(labels)):
        tp, support, predicted = cm[i, i], cm[i].sum(), cm[:, i].sum()
        if support == 0 and predicted == 0:
            continue  # absent from both: not part of the macro average
        prec = tp / predicted if predicted else 0.0
        rec = tp / support if support else 0.0
        f1s.append(2 * prec * rec / (prec + rec) if prec + rec else 0.0)
    return {
        "n": int(len(pred)),
        "accuracy": float(np.trace(cm) / cm.sum()),
        "macro_f1": float(np.mean(f1s)),
        "labels": labels,
        "confusion": cm.tolist(),  # rows are the true type, columns the predicted type
    }


def per_type_mae(pred: Sequence[float], true: Sequence[float], types: Sequence[str]) -> dict[str, dict]:
    """Complexity error broken down by the (true) type of the prompt."""
    groups: dict[str, list[float]] = defaultdict(list)
    for p, t, ty in zip(pred, true, types, strict=True):
        groups[ty].append(abs(min(max(p, 0.0), 1.0) - t))
    return {ty: {"n": len(v), "mae": float(np.mean(v))} for ty, v in sorted(groups.items())}
