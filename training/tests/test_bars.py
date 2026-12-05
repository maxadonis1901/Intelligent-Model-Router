"""bars: how scores spread over the five complexity bands."""

from imr_training.bars import BANDS, band_chart, band_shares, spread_passes


def test_the_bands_come_from_project_json_in_order():
    assert BANDS == ("trivial", "simple", "moderate", "hard", "expert")


def test_every_band_is_listed_even_an_empty_one():
    assert band_shares([0.1, 0.1, 0.5, 0.9]) == {
        "trivial": 0.5,
        "simple": 0.0,
        "moderate": 0.25,
        "hard": 0.0,
        "expert": 0.25,
    }
    assert band_shares([]) == dict.fromkeys(BANDS, 0.0)


def test_the_chart_has_one_line_per_band_with_a_bar_as_long_as_its_share():
    lines = band_chart([0.1] * 10 + [0.3] * 20 + [0.5] * 40 + [0.7] * 20 + [0.9] * 10).splitlines()
    assert [line.split()[0] for line in lines] == list(BANDS)
    assert lines[0] == "trivial   0.0-0.2   10.0%  ████"
    assert lines[2] == "moderate  0.4-0.6   40.0%  ████████████████"
    assert not any(line != line.rstrip() for line in lines)  # an empty band leaves no trailing blanks


def test_an_empty_band_still_gets_its_line():
    assert band_chart([0.1, 0.1]).splitlines()[4] == "expert    0.8-1.0    0.0%"


def test_the_pass_mark_is_15_to_25_percent_in_every_band():
    flat = dict.fromkeys(BANDS, 0.2)
    assert spread_passes(flat)
    assert spread_passes({**flat, "trivial": 0.15, "simple": 0.25})
    assert not spread_passes({**flat, "moderate": 0.26, "hard": 0.14})
    assert not spread_passes({**flat, "expert": 0.149})
