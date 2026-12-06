"""labelling.measures: what the label rows say about the judges, before any difficulty is known."""

import numpy as np
import pytest
from scipy.stats import spearmanr

from imr_training.labelling.measures import (
    fullest_band,
    judge_agreement,
    krippendorff_alpha,
    rank_correlation,
    repeatability,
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


def test_alpha_is_one_for_identical_judges_and_about_zero_for_unrelated_ones():
    rng = np.random.default_rng(0)
    a = rng.integers(0, 101, size=4000)
    assert krippendorff_alpha(a, a) == pytest.approx(1.0)
    assert abs(krippendorff_alpha(a, rng.integers(0, 101, size=4000))) < 0.05


def test_alpha_on_a_case_small_enough_to_work_out_by_hand():
    # six values 1 2 3 3 5 4 around a mean of 3: expected disagreement 2 * 10 / 5 = 4;
    # observed (1 + 0 + 1) / 3; alpha = 1 - (2/3) / 4
    assert krippendorff_alpha([1, 3, 5], [2, 3, 4]) == pytest.approx(1 - (2 / 3) / 4)


def test_alpha_punishes_a_judge_who_is_always_higher_and_rank_correlation_does_not():
    a = np.arange(0, 60)
    assert rank_correlation(a, a + 40) == pytest.approx(1.0)
    assert krippendorff_alpha(a, a + 40) < 0.5


def test_alpha_of_scores_that_never_change_is_zero_not_a_crash():
    assert krippendorff_alpha([50, 50, 50], [50, 50, 50]) == 0.0
    assert krippendorff_alpha([], []) == 0.0
