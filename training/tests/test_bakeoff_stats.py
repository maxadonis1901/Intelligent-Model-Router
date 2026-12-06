"""bakeoff.stats: what is measured about a judge prompt version, and when a gap is real."""

import numpy as np
import pytest

from imr_training.labelling.bakeoff.stats import (
    MIN_GAP,
    Check,
    Gap,
    beats,
    gaps,
    resamples,
)


def check(scores, groups=3, n=60, seed=0):
    """A check with `groups` groups of n prompts; `scores` maps a scorer to (truth, rng) -> its scores."""
    rng = np.random.default_rng(seed)
    truth = {f"g{g}": rng.random(n) for g in range(groups)}
    return Check(
        "exams", truth, {name: {g: make(t, rng) for g, t in truth.items()} for name, make in scores.items()}
    )


def noisy(sd):
    return lambda truth, rng: truth + rng.normal(0, sd, len(truth))


def backwards(truth, rng):
    return -truth


def test_a_check_is_worth_the_middle_of_its_groups():
    truth = {g: np.arange(10.0) for g in "abc"}
    scores = {"s": {"a": np.arange(10.0), "b": np.arange(10.0), "c": -np.arange(10.0)}}
    one = Check("exams", truth, scores)
    assert one.by_group("s") == {"a": 1.0, "b": 1.0, "c": -1.0}
    assert one.value("s") == 1.0  # one odd benchmark does not carry the result


def test_every_scorer_is_resampled_on_the_same_prompts():
    one = check({"x": noisy(0.3), "twin": noisy(0.3)})
    one.scores["twin"] = one.scores["x"]
    drawn = resamples(one, n=200, seed=3)
    assert drawn["x"].shape == (200,) and np.array_equal(drawn["x"], drawn["twin"])
    assert np.array_equal(drawn["x"], resamples(one, n=200, seed=3)["x"])
    assert not np.array_equal(drawn["x"], resamples(one, n=200, seed=4)["x"])


def test_a_gap_is_clear_only_when_resampling_cannot_undo_it():
    one = check({"good": noisy(0.1), "also_good": noisy(0.1), "poor": noisy(2.0)})
    found = {(g.a, g.b): g for g in gaps([one], n=500, seed=0)}
    assert found["good", "poor"].clear and found["good", "poor"].low > 0
    assert not found["poor", "good"].clear
    assert not found["good", "also_good"].clear and not found["also_good", "good"].clear
    gap = found["good", "poor"]
    assert gap.low < gap.gap < gap.high and gap.gap == pytest.approx(one.value("good") - one.value("poor"))


def test_a_steady_gap_too_small_to_matter_is_not_clear():
    """Two scorers that differ by a hair differ the same way in every resample. That is steady, and
    it is still no reason to prefer one."""
    truth = np.arange(60.0)
    hair_off = truth.copy()
    hair_off[0::3], hair_off[1::3] = truth[1::3], truth[0::3]  # every third neighbouring pair swapped
    one = Check("exams", {"g": truth}, {"exact": {"g": truth}, "hair_off": {"g": hair_off}})
    (gap,) = [g for g in gaps([one], n=500, seed=0) if (g.a, g.b) == ("exact", "hair_off")]
    assert gap.low > 0 and gap.gap < MIN_GAP  # every resample agrees, about almost nothing
    assert not gap.clear
    assert beats(gaps([one], n=500, seed=0)) == set()


def test_a_gap_has_to_be_both_steady_and_large_enough():
    assert Gap("exams", "a", "b", gap=0.08, low=0.02, high=0.14).clear
    assert not Gap("exams", "a", "b", gap=0.08, low=-0.01, high=0.17).clear  # resampling can undo it
    assert not Gap("exams", "a", "b", gap=0.02, low=0.01, high=0.03).clear  # too small to matter
    assert Gap("exams", "a", "b", gap=MIN_GAP, low=0.01, high=0.05).clear


def test_one_scorer_beats_another_when_it_is_clearly_better_somewhere_and_clearly_worse_nowhere():
    exams_ = check({"good": noisy(0.1), "poor": noisy(2.0), "mixed": noisy(0.1)}, seed=1)
    issues_ = check({"good": noisy(0.1), "poor": noisy(2.0), "mixed": backwards}, groups=1, n=150, seed=2)
    issues_ = Check("issues", issues_.difficulty, issues_.scores)
    won = beats(gaps([exams_, issues_], n=500, seed=0))
    assert ("good", "poor") in won and ("poor", "good") not in won
    assert ("good", "mixed") in won  # as good on exams, clearly better on issues
    # mixed is clearly better than poor on exams and clearly worse on issues: neither beats the other
    assert ("mixed", "poor") not in won and ("poor", "mixed") not in won
