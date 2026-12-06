"""model.output_map: the model's complexity scores stretched to an even spread, order unchanged."""

from __future__ import annotations

import json
import random

import pytest

from imr_training.bars import band_shares, spread_passes
from imr_training.model.output_map import FILE, POINTS, OutputMap, fit


def bunched(n: int, seed: int) -> list[float]:
    """What an unsure model gives: nearly every score between 0.42 and 0.58."""
    rng = random.Random(seed)
    return [min(1.0, max(0.0, rng.gauss(0.5, 0.04))) for _ in range(n)]


def test_a_bunched_model_fails_the_mark_and_passes_after_the_map():
    validation, test = bunched(1_500, seed=1), bunched(1_500, seed=2)
    assert not spread_passes(band_shares(test))
    stretch = fit(validation)
    assert spread_passes(band_shares(stretch(x) for x in test))  # never fitted on these


def test_a_map_fitted_on_other_scores_fails_the_mark():
    rng = random.Random(3)
    wrong = fit([rng.random() for _ in range(1_500)])  # fitted on evenly spread scores
    assert not spread_passes(band_shares(wrong(x) for x in bunched(1_500, seed=2)))


def test_the_map_never_changes_the_order():
    stretch = fit(bunched(500, seed=4))
    xs = sorted(bunched(2_000, seed=5) + [0.0, 1.0, 0.3, 0.7])
    ys = [stretch(x) for x in xs]
    assert ys == sorted(ys)
    assert ys[0] == 0.0 and ys[-1] == 1.0


def test_the_map_runs_from_zero_to_one_through_the_fitted_points():
    stretch = fit([i / 999 for i in range(1000)])  # already even: the map is close to no change
    assert len(stretch.raw) == POINTS
    for x in (0.0, 0.1, 0.5, 0.9, 1.0):
        assert stretch(x) == pytest.approx(x, abs=0.01)


def test_ties_in_the_fitted_points_are_pulled_apart():
    stretch = fit([0.5] * 50 + [i / 99 for i in range(100)])  # a third of the scores are 0.5
    assert all(a < b for a, b in zip(stretch.raw, stretch.raw[1:], strict=False))


def test_a_model_that_gives_every_prompt_the_same_score_is_refused():
    with pytest.raises(ValueError, match="same complexity"):
        fit([0.5] * 100)


def test_too_few_prompts_are_refused():
    with pytest.raises(ValueError, match="at least"):
        fit([0.1, 0.2, 0.3])


def test_the_map_saves_and_loads(tmp_path):
    stretch = fit(bunched(300, seed=6))
    stretch.save(tmp_path)
    assert OutputMap.load(tmp_path) == stretch
    assert json.loads((tmp_path / FILE).read_text())["fitted_on"] == 300


@pytest.mark.parametrize(
    "raw",
    [
        [0.1] * POINTS,  # flat
        [i / (POINTS - 1) for i in range(POINTS)][::-1],  # falling
        [i / POINTS for i in range(POINTS - 1)],  # a point short
        [float("nan")] + [i / POINTS for i in range(1, POINTS)],
    ],
)
def test_a_broken_map_file_is_refused(tmp_path, raw):
    (tmp_path / FILE).write_text(json.dumps({"raw": raw, "fitted_on": 100}))
    with pytest.raises(ValueError, match="broken"):
        OutputMap.load(tmp_path)


def test_a_missing_map_file_says_how_to_make_one(tmp_path):
    with pytest.raises(SystemExit, match="start_training"):
        OutputMap.load(tmp_path)
