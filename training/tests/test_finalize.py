"""finalize: flat labels by construction, and the label report that proves it."""

import numpy as np
import pytest

from imr_training.bars import BANDS, band_shares, spread_passes
from imr_training.labelling.finalize import NoScale, flat_rows, report, spread_verdict, trainable

JUDGES = {"claude": "fake-a", "openai": "fake-b"}


def row(i, a, b, *, split="train", pool="grid", ca=None, cb=None, ta="debugging", tb="debugging"):
    """A label row as Labeller.build writes it for a prompt both judges answered."""
    return {
        "id": f"p{i}",
        "split": split,
        "type_hint": "debugging",
        "pool": pool,
        "prompt_version": "v4",
        "status": "ok",
        "raw_complexity": (a + b) / 200,
        "type": ta if ta == tb else None,
        "type_agreed": ta == tb,
        "type_a": ta,
        "complexity_a": a,
        "criteria_a": ca,
        "reason_a": None,
        "type_b": tb,
        "complexity_b": b,
        "criteria_b": cb,
        "reason_b": None,
    }


def unanswered(i, status="failed"):
    return {"id": f"p{i}", "split": "train", "type_hint": "debugging", "pool": "grid", "status": status}


def bunched(n=1000, seed=0):
    """Two judges who answer "about 50" nine times in ten, with criteria that tell prompts apart."""
    rng = np.random.default_rng(seed)

    def overall():
        return int(rng.integers(45, 56) if rng.random() < 0.9 else rng.integers(0, 101))

    def criteria():
        return [int(c) for c in rng.integers(0, 5, size=5)]

    return [row(i, overall(), overall(), ca=criteria(), cb=criteria()) for i in range(n)]


def final(rows):
    return [r["complexity"] for r in rows if "complexity" in r]


# ------------------------------------------------------------------ flat by construction


def test_bunched_judges_still_give_every_band_a_fifth_of_the_grid():
    rows = bunched()
    assert max(band_shares(r["raw_complexity"] for r in rows).values()) > 0.8  # the raw scores pile up
    shares = band_shares(final(flat_rows(rows)))
    assert spread_passes(shares)
    assert all(share == pytest.approx(0.2, abs=0.01) for share in shares.values())


def test_the_judges_answers_are_kept_untouched_beside_the_flat_fields():
    rows = bunched(50)
    for before, after in zip(rows, flat_rows(rows), strict=True):
        assert {k: after[k] for k in before} == before
        assert set(after) - set(before) == {"flat_a", "flat_b", "complexity"}
        assert all(0 <= after[k] <= 1 for k in ("flat_a", "flat_b", "complexity"))


def test_flattening_keeps_the_order_the_judges_agree_on():
    rows = flat_rows([row(i, 3 * i % 101, 3 * i % 101) for i in range(34)])
    by_raw = sorted(rows, key=lambda r: r["complexity_a"])
    assert [r["complexity"] for r in by_raw] == sorted(r["complexity"] for r in rows)
    assert len({r["complexity"] for r in rows}) == 34


def test_the_criteria_break_ties_between_equal_overall_scores():
    rows = flat_rows([row(i, 50, 50, ca=[i % 5, 0, 0, 0, 0], cb=[i % 5, 0, 0, 0, 0]) for i in range(10)])
    assert len({r["complexity"] for r in rows}) == 5
    assert min(rows, key=lambda r: r["complexity"])["criteria_a"][0] == 0


def test_other_prompts_are_placed_on_the_scale_without_moving_it():
    grid = [row(i, i, i) for i in range(100)]
    others = [row(100 + i, 2, 3, pool="short_ask") for i in range(40)]
    others += [row(200 + i, 99, 98, split="validation") for i in range(40)]
    alone = {r["id"]: r["complexity"] for r in flat_rows(grid)}
    together = {r["id"]: r["complexity"] for r in flat_rows(grid + others)}
    assert {pid: together[pid] for pid in alone} == alone
    assert all(together[f"p{100 + i}"] < 0.05 for i in range(40))  # a pool of easy asks sits low
    assert all(together[f"p{200 + i}"] > 0.95 for i in range(40))


def test_rows_without_two_answers_get_no_flat_score():
    rows = flat_rows([row(i, i, i) for i in range(10)] + [unanswered(10), unanswered(11, "pending")])
    assert [("complexity" in r) for r in rows] == [True] * 10 + [False, False]


def test_without_a_grid_prompt_of_the_training_split_there_is_no_scale():
    with pytest.raises(NoScale, match="grid"):
        flat_rows([row(i, i, i, split="validation") for i in range(10)] + [unanswered(10)])


def test_every_answered_row_trains_complexity_and_only_agreed_ones_the_type():
    agreed, differ = row(1, 40, 60), row(2, 40, 60, tb="backend_logic")
    assert trainable(agreed) and trainable(differ) and not trainable(unanswered(3))
    assert differ["type"] is None


# ------------------------------------------------------------------ the report


def test_the_spread_passes_when_the_grid_is_flat_in_and_out_of_the_training_split():
    rows = bunched(500) + [
        r | {"id": f"held-{r['id']}", "split": "validation"} for r in bunched(1000, seed=1)
    ]
    passed, sentence = spread_verdict(flat_rows(rows))
    assert passed and sentence.startswith("**Spread: PASS.**")
    assert "500 grid prompts of the training split" in sentence and "1,000 of validation and test" in sentence


def test_the_spread_fails_when_the_judges_cannot_tell_prompts_apart():
    passed, sentence = spread_verdict(flat_rows([row(i, 50, 50) for i in range(100)]))
    assert not passed and sentence.startswith("**Spread: FAIL.**")
    assert "100.0%" in sentence  # every prompt sits on one score, in one band


def page(rows, texts=None):
    texts = texts if texts is not None else {r["id"]: f"prompt text {r['id']}" for r in rows}
    return report(flat_rows(rows), texts, JUDGES, "v4")


def test_the_report_says_pass_or_fail_before_anything_else():
    lines = page(bunched(300)).splitlines()
    assert lines[0] == "# Label report"
    assert lines[2].startswith("**Spread: PASS.**")


def test_the_report_counts_rows_that_teach_complexity_only():
    rows = [row(i, i, i) for i in range(30)] + [row(30 + i, i, i, tb="backend_logic") for i in range(10)]
    text = page(rows + [unanswered(99)])
    assert "| types differ: teach complexity only | 10 | 24.4% |" in text
    assert "| types agree: teach the type too | 30 | 73.2% |" in text
    assert "| a judge failed twice | 1 | 2.4% |" in text


def test_the_report_shows_the_charts_the_agreement_and_the_pools():
    rows = bunched(200) + [row(500 + i, 5, 8, pool="short_ask") for i in range(20)]
    text = page(rows)
    for part in (
        "## How the scores spread",
        "Judge A (`fake-a`), raw overall scores:",
        "Final score, grid prompts of the training split:",
        "distinct final scores",
        "| short_ask | 20 |",
        "## Do the judges agree",
        "Krippendorff's alpha",
        "docs/BAKEOFF-REPORT.md",
        "## Type agreement per type",
        "## What the labels call easy and hard",
    ):
        assert part in text, part
    for band in BANDS:
        assert f"\n{band}\n" in text


def test_the_report_shows_five_prompts_per_band_and_never_one_that_looks_like_a_secret():
    rows = [row(i, i, i) for i in range(100)]
    texts = {r["id"]: f"plain prompt {r['id']}" for r in rows}
    texts["p0"] = "use this key sk-ant-api03-" + "Ab3dE6gH9jK2mN5pQ8rS1tU4vW7xY0zA" * 2
    text = page(rows, texts)
    shown = [line for line in text.splitlines() if line.startswith("  0.") or line.startswith("  1.")]
    assert len(shown) == 5 * len(BANDS)
    assert "sk-ant" not in text
