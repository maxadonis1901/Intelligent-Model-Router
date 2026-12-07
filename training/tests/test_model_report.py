"""eval.model_report: docs/MODEL-REPORT.md, spread first, then order, type, groups, real difficulty."""

from __future__ import annotations

import random

import pytest

from imr_training.eval import model_report as mr
from imr_training.eval.data import Example
from imr_training.eval.outcomes import Outcome


def example(i: int, complexity: float, pool: str = "grid", typed: bool = True, text: str = "") -> Example:
    return Example(
        id=f"t{i}",
        text=text or f"prompt number {i}",
        split="test",
        pool=pool,
        complexity=complexity,
        flat_a=complexity,
        flat_b=min(1.0, complexity + 0.05),
        complexity_a=round(100 * complexity),
        complexity_b=round(100 * complexity),
        type="debugging" if typed else None,
        type_a="debugging",
        type_b="debugging" if typed else "code_generation",
        type_hint="debugging",
    )


def answered(scores: list[float], raw: list[float] | None = None, **kw) -> list[mr.Answered]:
    """Test rows whose label is evenly spread, answered with `scores`."""
    raw = raw or scores
    n = len(scores)
    return [
        mr.Answered(
            example(i, i / (n - 1), **kw),
            {
                "type": "debugging",
                "type_confidence": 0.8,
                "complexity": s,
                "complexity_raw": r,
                "cut": i % 4 == 0,
            },
        )
        for i, (s, r) in enumerate(zip(scores, raw, strict=True))
    ]


def even(n: int) -> list[float]:
    return [i / (n - 1) for i in range(n)]


# ------------------------------------------------------------------ 1. spread


def test_an_evenly_spread_model_passes_and_the_verdict_comes_first():
    rows = answered(even(500), raw=[0.4 + 0.2 * x for x in even(500)])  # bunched raw, flat after the map
    passed, lines = mr.spread(rows)
    assert passed and lines[0].startswith("**Spread: PASS.**")
    assert "500" in lines[0]


def test_a_bunched_model_fails():
    rows = answered([0.45 + 0.1 * x for x in even(500)])
    passed, lines = mr.spread(rows)
    assert not passed and lines[0].startswith("**Spread: FAIL.**")


def test_the_spread_is_judged_on_the_balanced_grid_only():
    grid = answered(even(500))
    asks = answered([0.01] * 300, pool="short_ask")  # easy asks sit low, as they should
    passed, _ = mr.spread(grid + asks)
    assert passed


def test_no_grid_prompts_is_a_fail_not_a_pass():
    passed, lines = mr.spread(answered(even(100), pool="short_ask"))
    assert not passed and "FAIL" in lines[0]


# ------------------------------------------------------------------ 2. order and 3. type


def test_the_order_is_measured_on_every_row_with_the_judges_as_the_ceiling():
    rows = answered(even(200), typed=False) + answered(even(200))
    text = "\n".join(mr.order(rows, baselines=None))
    assert "400" in text  # rows whose types differ count for complexity
    assert "judge A against judge B" in text


def test_the_type_is_measured_where_the_judges_agreed():
    rows = answered(even(100), typed=False) + answered(even(50))
    text = "\n".join(mr.types(rows, baselines=None))
    assert "50 test prompts" in text and "100.0%" in text


# ------------------------------------------------------------------ 4. groups


def test_every_pool_and_cut_prompts_get_their_own_row():
    rows = answered(even(100)) + answered([0.05] * 40, pool="short_ask")
    table = mr.groups(rows)
    text = "\n".join(table)
    for name in ("grid", "short_ask", "cut", "not cut"):
        assert f"| {name} |" in text


# ------------------------------------------------------------------ 5. real difficulty


def outcomes(n: int, seed: int = 0) -> list[Outcome]:
    rng = random.Random(seed)
    return [
        Outcome(
            f"q{i}", f"question {i} " + " ".join("word" for _ in range(rng.randint(1, 40))), g, rng.random()
        )
        for g in ("gsm8k", "mmlu", "gpqa")
        for i in range(n)
    ]


def test_questions_we_trained_on_are_left_out():
    seen = "a train ran from the city to the coast at sixty miles an hour for three hours how far did it go"
    ours = [seen.upper() + " (show your work)", "short one"]
    asked = [
        Outcome("a", seen, "gsm8k", 0.2),  # in our data, different case and an extra line
        Outcome("b", "Short one?", "mmlu", 0.3),  # too short for word runs: matched whole
        Outcome("c", "a completely different question about prime numbers and their gaps", "gsm8k", 0.5),
    ]
    kept = mr.unseen(asked, ours)
    assert [o.source_id for o in kept] == ["c"]


def test_a_scorer_that_knows_the_difficulty_clearly_beats_length_and_random():
    asked = outcomes(150)
    knows = {o.source_id + o.group: o.difficulty for o in asked}
    found = mr.difficulty(asked, [knows[o.source_id + o.group] for o in asked])
    assert found.beats_length and found.beats_random
    assert "Clearly better than prompt length: YES" in "\n".join(found.lines)


def test_a_scorer_that_knows_nothing_does_not():
    asked = outcomes(150)
    rng = random.Random(9)
    found = mr.difficulty(asked, [rng.random() for _ in asked])
    assert not found.beats_length and not found.beats_random
    assert "Clearly better than prompt length: NO" in "\n".join(found.lines)


def test_routing_the_easiest_share_cheaply_costs_less_quality_with_a_good_scorer():
    asked = outcomes(150)
    curve = mr.routing_curve(asked, [o.difficulty for o in asked])
    for row in curve:
        assert row.laya <= row.random
    assert curve[0].laya < curve[0].random


# ------------------------------------------------------------------ 6. readable prompts and the page


def test_twenty_readable_prompts_from_easy_to_hard():
    assert len(mr.READABLE) == 20
    assert mr.READABLE[0] != mr.READABLE[-1]
    assert any("upcoming tasks" in p for p in mr.READABLE)


def fake_predict(texts):
    return [
        {"type": "debugging", "type_confidence": 0.9, "complexity": min(1.0, len(t) / 200), "band": "simple"}
        for t in texts
    ]


def test_the_page_puts_the_spread_verdict_first_and_the_sections_in_order():
    rows = answered(even(300))
    asked = outcomes(60)
    page = mr.page(rows, asked, [o.difficulty for o in asked], fake_predict, baselines=None, model="m")
    lines = [line for line in page.splitlines() if line]
    assert lines[0] == "# Model report" and lines[1].startswith("**Spread: PASS.**")
    assert lines[2].startswith("**Real difficulty: ")
    heads = [line for line in lines if line.startswith("## ")]
    assert heads == [
        "## 1. Spread",
        "## 2. Order",
        "## 3. Type",
        "## 4. By group",
        "## 5. Real difficulty",
        "## 6. Twenty prompts to read",
    ]


def test_without_the_difficulty_questions_the_page_says_so():
    page = mr.page(
        answered(even(300)), None, None, fake_predict, baselines=None, model="m", missing="offline"
    )
    assert "Real difficulty: NOT CHECKED (offline)" in page


def test_answer_runs_the_predictor_once_over_every_row():
    calls = []

    def predict(texts):
        calls.append(len(texts))
        return fake_predict(texts)

    rows = [example(i, i / 9) for i in range(10)]
    got = mr.answer(predict, rows)
    assert calls == [10] and [a.example for a in got] == rows


def test_no_rows_for_an_order_is_refused():
    with pytest.raises(ValueError):
        mr.order([], baselines=None)


def run_1(beats_length=False, gap=0.045):
    from imr_training.labelling.bakeoff.stats import Gap

    return mr.Difficulty(
        [], beats_length, True, {mr.LAYA: 0.115, mr.LENGTH: 0.070, mr.RANDOM: -0.044},
        Gap("exam", mr.LAYA, mr.LENGTH, gap, -0.026, 0.177),
    )  # fmt: skip


def test_a_failed_real_difficulty_line_gives_the_bar_the_numbers_and_the_routing_gain():
    half = mr.Routed(0.5, 0.20, 0.454, 0.506, 0.512)
    line = mr.real_verdict(1706, run_1(), half)
    assert line == (
        "**Real difficulty: FAIL.** The bar, set before training, is a clear win over prompt length. "
        "On 1,706 exam questions it never saw, the model orders them by how many of 112 open models get "
        "each one wrong at 0.115 (rank correlation), ahead of prompt length (0.070) and clearly ahead of "
        "random (-0.044), but the gap over length (+0.045, 95% interval -0.026 to +0.177) is too small to "
        "be sure of. As a router it still helps: sending half the questions to the cheap model by its "
        "score sends ones that 45.4% of models get wrong, against 50.6% by prompt length and 51.2% at random."
    )


def test_a_passed_real_difficulty_line_says_clearly_and_needs_no_routing_row():
    line = mr.real_verdict(1706, run_1(beats_length=True), None)
    assert line.startswith("**Real difficulty: PASS.**")
    assert "clearly ahead of prompt length (0.070; gap +0.045" in line and "router" not in line


def test_a_router_no_better_than_length_is_not_called_a_help():
    line = mr.real_verdict(1706, run_1(gap=-0.01), mr.Routed(0.5, 0.2, 0.52, 0.50, 0.51))
    assert "no better than prompt length" in line and "still helps" not in line
