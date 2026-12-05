"""bakeoff.stats: what is measured about a judge prompt version, and when a gap is real."""

import numpy as np
import pytest
from scipy.stats import spearmanr

from imr_training.labelling.bakeoff.stats import (
    MIN_GAP,
    Check,
    Gap,
    beats,
    fullest_band,
    gaps,
    judge_agreement,
    rank_correlation,
    repeatability,
    resamples,
    tie_share,
)


def row(i, a, b, ca=None, cb=None, status="ok"):
    return {
        "id": f"p{i}",
        "status": status,
        "complexity_a": a,
        "complexity_b": b,
        "criteria_a": ca,
        "criteria_b": cb,
    }


def test_rank_correlation_is_spearman_row_by_row():
    rng = np.random.default_rng(1)
    x, y = rng.integers(0, 6, size=(4, 30)), rng.integers(0, 6, size=(4, 30))  # plenty of ties
    expected = [spearmanr(x[i], y[i]).statistic for i in range(4)]
    assert rank_correlation(x, y) == pytest.approx(expected)
    assert rank_correlation(x[0], y[0]) == pytest.approx(expected[0])


def test_a_score_that_never_changes_correlates_with_nothing():
    assert rank_correlation(np.ones(10), np.arange(10)) == 0.0


def test_the_fullest_band_of_a_judges_raw_scores():
    rows = [row(i, 50, 10 * i) for i in range(10)]
    assert fullest_band(rows, "a") == 1.0  # every answer is "50"
    assert fullest_band(rows, "b") == 0.3  # 0, 10 and 20 are in the first band


def test_ties_are_the_largest_share_of_prompts_at_one_final_score():
    assert tie_share([row(i, i, i) for i in range(20)]) == 0.05
    assert tie_share([row(i, 50, 50) for i in range(15)] + [row(i, 60, 70) for i in range(15, 20)]) == 0.75


def test_the_criteria_break_ties():
    same = [row(i, 50, 50, [0, 0, 0, 0, i % 5], [0, 0, 0, 0, i % 5]) for i in range(20)]
    assert tie_share(same) == 0.2
    assert tie_share([row(i, 50, 50) for i in range(20)]) == 1.0


def test_agreement_is_how_alike_the_two_judges_order_the_prompts():
    assert judge_agreement([row(i, i, 2 * i) for i in range(30)]) == pytest.approx(1.0)
    assert judge_agreement([row(i, i, 60 - 2 * i) for i in range(30)]) == pytest.approx(-1.0)
    unanswered = [row(40, 99, None, status="failed")]
    assert judge_agreement([row(i, i, 2 * i) for i in range(30)] + unanswered) == pytest.approx(1.0)


def test_repeatability_compares_a_judge_with_itself_on_the_prompts_asked_twice():
    first = [row(i, i, 30 - i) for i in range(30)]
    again = [row(i, i + 1, i) for i in range(0, 30, 3)]
    assert repeatability(first, again, "a") == pytest.approx(1.0)
    assert repeatability(first, again, "b") == pytest.approx(-1.0)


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
