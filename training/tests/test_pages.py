"""pages: the pieces of Markdown the reports share."""

from imr_training.pages import EXAMPLE_CHARS, evenly, examples_by_band, one_line, share, table


def test_a_table_has_a_header_a_rule_and_one_line_per_row():
    assert table(["", "v3"], [["ties", "2%"], ["agreement", "0.81"]]).splitlines() == [
        "|  | v3 |",
        "|---|---|",
        "| ties | 2% |",
        "| agreement | 0.81 |",
    ]


def test_a_share_of_nothing_is_not_a_division_by_zero():
    assert share(1, 8) == "12.5%"
    assert share(0, 0) == "n/a"


def test_a_prompt_is_shown_on_one_line_and_cut_when_long():
    assert one_line("fix\n  the   tests\n") == "fix the tests"
    long = one_line("word " * 100)
    assert len(long) == EXAMPLE_CHARS and long.endswith("…")


def test_an_even_pick_runs_from_the_first_to_the_last():
    assert evenly(list(range(11)), 3) == [0, 5, 10]
    assert evenly([1, 2], 5) == [1, 2]
    assert evenly(list(range(9)), 1) == [4]
    assert evenly([], 3) == []


def test_examples_are_listed_band_by_band_from_low_to_high():
    scored = [(i / 100, f"prompt {i}") for i in range(100)]
    lines = examples_by_band(scored, per_band=2).splitlines()
    assert lines[0] == "```" and lines[-1] == "```"
    assert lines[1:4] == ["trivial", "  0.00  prompt 0", "  0.20  prompt 20"]  # a band includes its top
    assert lines[-3:-1] == ["  0.81  prompt 81", "  0.99  prompt 99"]


def test_a_band_with_no_prompt_is_still_named():
    lines = examples_by_band([(0.05, "hello")], per_band=3).splitlines()
    assert lines[1:-1] == ["trivial", "  0.05  hello", "simple", "moderate", "hard", "expert"]
