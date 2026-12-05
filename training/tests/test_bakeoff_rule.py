"""bakeoff.rule: which judge prompt version wins, decided from numbers alone."""

import pytest

from imr_training.labelling.bakeoff.rule import LENGTH, VersionStats, decide, failed_checks

BETTER_THAN_LENGTH = {(v, LENGTH) for v in ("v3", "v4", "v4r")}


def stat(version, **changed):
    fine = {"parse_failures": 0.0, "top_band": 0.30, "ties": 0.01, "agreement": 0.80, "usd": 3.0}
    return VersionStats(version, **fine | changed)


def test_the_version_the_judges_agree_on_most_wins():
    stats = [stat("v3", agreement=0.70), stat("v4", agreement=0.85), stat("v4r", agreement=0.75)]
    verdict = decide(stats, BETTER_THAN_LENGTH)
    assert (verdict.go, verdict.winner, verdict.dropped) == (True, "v4", {})


@pytest.mark.parametrize(
    ("changed", "word"),
    [
        ({"parse_failures": 0.011}, "could not be read"),
        ({"top_band": 0.46}, "one band"),
        ({"ties": 0.051}, "share one"),
        ({"agreement": 0.59}, "agree"),
    ],
)
def test_a_version_that_fails_a_check_is_dropped(changed, word):
    bad = stat("v4", **changed)
    assert len(failed_checks(bad)) == 1 and word in failed_checks(bad)[0]
    verdict = decide([stat("v3", agreement=0.61), bad], BETTER_THAN_LENGTH)
    assert verdict.winner == "v3" and list(verdict.dropped) == ["v4"]


def test_a_version_exactly_at_a_limit_passes():
    at_the_limits = stat("v4", parse_failures=0.01, top_band=0.45, ties=0.05, agreement=0.60)
    assert failed_checks(at_the_limits) == []


def test_a_version_that_another_clearly_beats_on_real_difficulty_is_dropped():
    stats = [stat("v3", agreement=0.70), stat("v4", agreement=0.90)]
    verdict = decide(stats, BETTER_THAN_LENGTH | {("v3", "v4")})
    assert verdict.winner == "v3" and "v3" in verdict.dropped["v4"][0]


def test_being_beaten_by_a_dropped_version_does_not_count():
    stats = [stat("v3", parse_failures=0.5), stat("v4")]
    verdict = decide(stats, BETTER_THAN_LENGTH | {("v3", "v4")})
    assert verdict.winner == "v4" and list(verdict.dropped) == ["v3"]


def test_when_agreement_is_close_the_cheaper_version_wins():
    stats = [
        stat("v3", agreement=0.70, usd=1.0),  # cheapest, but not close to the best
        stat("v4", agreement=0.80, usd=5.0),
        stat("v4r", agreement=0.83, usd=9.0),
    ]
    assert decide(stats, BETTER_THAN_LENGTH).winner == "v4"
    stats[1] = stat("v4", agreement=0.79, usd=5.0)  # 0.04 behind: no longer close
    assert decide(stats, BETTER_THAN_LENGTH).winner == "v4r"


def test_close_and_equally_cheap_goes_to_the_earlier_version():
    stats = [stat("v4r", agreement=0.81), stat("v4", agreement=0.80), stat("v3", agreement=0.80)]
    assert decide(stats, BETTER_THAN_LENGTH).winner == "v3"


def test_no_go_when_the_winner_is_not_clearly_better_than_prompt_length():
    verdict = decide([stat("v3"), stat("v4", agreement=0.9)], {("v3", LENGTH)})
    assert (verdict.go, verdict.winner) == (False, "v4")
    assert any("prompt length" in note for note in verdict.notes)


def test_no_go_when_every_version_is_dropped():
    verdict = decide([stat("v3", agreement=0.1), stat("v4", ties=0.5)], BETTER_THAN_LENGTH)
    assert (verdict.go, verdict.winner) == (False, None)
    assert set(verdict.dropped) == {"v3", "v4"}
