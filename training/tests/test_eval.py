"""Metric code and the baselines (docs/SPEC.md Step 3)."""

from __future__ import annotations

import json
import random

import pytest

from imr_training.eval import baselines, data, metrics
from imr_training.shared import grid_types


def test_complexity_metrics_perfect_and_constant():
    t = [0.1, 0.3, 0.5, 0.7, 0.9]
    m = metrics.complexity_metrics(t, t)
    assert m["spearman"] == pytest.approx(1.0)
    assert m["mae"] == 0 and m["band_accuracy"] == 1 and m["calibration_error"] == 0
    flat = metrics.complexity_metrics([0.5] * 5, t)
    assert flat["spearman"] is None  # undefined for a constant prediction, never faked
    assert flat["mae"] == pytest.approx((0.4 + 0.2 + 0 + 0.2 + 0.4) / 5)


def test_complexity_predictions_are_clipped():
    m = metrics.complexity_metrics([-1.0, 2.0], [0.0, 1.0])
    assert m["mae"] == 0


def test_calibration_error_by_bins():
    # both predictions in the 0.8-0.9 bin; mean pred 0.85, mean label 0.45
    assert metrics.calibration_error([0.8, 0.9], [0.4, 0.5]) == pytest.approx(0.4)
    # two bins, each perfectly calibrated on average
    assert metrics.calibration_error([0.15, 0.15, 0.95], [0.1, 0.2, 0.95]) == pytest.approx(0.0)


def test_band_accuracy_uses_rubric_bands():
    # 0.19 and 0.15 are both "trivial"; 0.21 is the next band
    m = metrics.complexity_metrics([0.19, 0.21], [0.15, 0.15])
    assert m["band_accuracy"] == 0.5


def test_type_metrics_confusion_and_macro_f1():
    labels = ["a", "b", "c"]
    m = metrics.type_metrics(["a", "a", "b", "c"], ["a", "b", "b", "c"], labels)
    assert m["accuracy"] == 0.75
    assert m["confusion"] == [[1, 0, 0], [1, 1, 0], [0, 0, 1]]
    # F1: a = 2/3, b = 2/3, c = 1
    assert m["macro_f1"] == pytest.approx((2 / 3 + 2 / 3 + 1) / 3)


def test_type_metrics_skips_absent_labels_in_macro_f1():
    m = metrics.type_metrics(["a", "b"], ["a", "b"], ["a", "b", "c"])
    assert m["macro_f1"] == 1.0


def test_per_type_mae():
    out = metrics.per_type_mae([0.2, 0.4, 0.9], [0.1, 0.4, 0.5], ["x", "x", "y"])
    assert out["x"] == {"n": 2, "mae": pytest.approx(0.05)}
    assert out["y"]["mae"] == pytest.approx(0.4)


def _fake_project(tmp_path, n=600, seed=0):
    """Split files plus labels where complexity grows with length and the type shows in the text."""
    rng = random.Random(seed)
    types = grid_types()[:4]
    build = tmp_path / "questions.jsonl"
    rows, labels = [], []
    for split, k in (("train", n), ("validation", n // 5), ("test", n // 5)):
        for i in range(k):
            ty = rng.choice(types)
            words = rng.randint(3, 60)
            text = f"{ty.replace('_', ' ')} task " + " ".join(
                rng.choice(["alpha", "beta", "gamma"]) for _ in range(words)
            )
            pid = f"{split}-{i}"
            rows.append({"id": pid, "text": text, "type_hint": ty, "split": split, "pool": "grid"})
            cx = min(1.0, words / 60)
            agreed = i % 10 != 0
            labels.append(
                {
                    "id": pid,
                    "status": "ok" if i % 50 else "failed",
                    "complexity": cx,
                    "flat_a": cx,
                    "flat_b": cx,
                    "complexity_a": round(cx * 100),
                    "complexity_b": round(cx * 100),
                    "type": ty if agreed else None,
                    "type_a": ty,
                    "type_b": ty if agreed else types[0],
                }
            )
    build.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    lab = tmp_path / "labels.jsonl"
    lab.write_text("\n".join(json.dumps(r) for r in labels) + "\n")
    return build, lab


def test_load_joins_labels_and_drops_failed(tmp_path):
    build, lab = _fake_project(tmp_path, n=100)
    train = data.load("train", build, lab)
    assert len(train) == 100 - 2  # ids 0 and 50 are "failed"
    assert any(e.type is None for e in train)
    with pytest.raises(ValueError):
        data.load("gold", build, lab)


def test_an_example_carries_the_flat_scores_and_its_pool(tmp_path):
    build, lab = _fake_project(tmp_path, n=100)
    (first, *_) = data.load("train", build, lab)
    assert first.pool == "grid"
    assert first.flat_a == first.flat_b == first.complexity


def test_labels_that_were_never_finalized_are_refused(tmp_path):
    build, lab = _fake_project(tmp_path, n=100)
    rows = [json.loads(line) for line in lab.read_text().splitlines()]
    unflat = [{k: v for k, v in r.items() if k not in ("flat_a", "flat_b", "complexity")} for r in rows]
    lab.write_text("\n".join(json.dumps(r) for r in unflat) + "\n")
    with pytest.raises(ValueError, match="finish_labeling"):
        data.load("train", build, lab)


def test_baselines_run_and_tfidf_beats_trivial(tmp_path):
    build, lab = _fake_project(tmp_path)
    out = tmp_path / "eval" / "baselines.json"
    r = baselines.run(build, lab, out)
    assert json.loads(out.read_text()) == r
    cx = r["complexity"]
    assert cx["training_mean"]["spearman"] is None
    length = cx["length_only"]
    assert length["spearman"] > 0.9  # complexity is a function of length in the fake data
    ty = r["type"]
    logreg = next(v for k, v in ty.items() if k.startswith("tfidf_logreg"))
    assert logreg["accuracy"] > ty["majority"]["accuracy"]
    assert logreg["accuracy"] > 0.95
    assert all(m["ms_per_prompt"] >= 0 for m in list(cx.values()) + list(ty.values()))


def test_baselines_score_complexity_on_every_row_and_type_where_the_judges_agreed(tmp_path):
    build, lab = _fake_project(tmp_path)
    r = baselines.run(build, lab, tmp_path / "b.json")
    test = data.load("test", build, lab)
    assert r["n"]["test"] == len(test)
    assert r["n"]["test_typed"] == len(data.agreed(test)) < len(test)
    assert all(m["n"] == len(test) for m in r["complexity"].values())
    assert all(m["n"] == len(data.agreed(test)) for m in r["type"].values())
    assert r["n"]["train"] == len(data.load("train", build, lab))  # a row whose types differ still teaches


def test_model_eval_scores_complexity_on_every_row_and_type_where_the_judges_agreed(tmp_path):
    from imr_training.eval import model

    build, lab = _fake_project(tmp_path)
    test = data.load("test", build, lab)

    def oracle(texts):
        by_text = {e.text: e for e in test}
        return [{"type": by_text[t].type, "complexity": by_text[t].complexity} for t in texts]

    r = model.evaluate(oracle, test)
    assert r["n"] == r["complexity"]["n"] == len(test)
    assert r["type"]["n"] == len(data.agreed(test)) < len(test)
    assert r["type"]["accuracy"] == 1.0 and r["complexity"]["mae"] == pytest.approx(0.0)
    base = baselines.run(build, lab, tmp_path / "b.json")
    text = model.table(r, base)
    assert "laya (this model)" in text and "baseline length_only" in text
