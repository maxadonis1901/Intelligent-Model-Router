"""labelling.flatten: the judges' numbers only order prompts; the score is the place in that order."""

import random
from collections import Counter

import pytest

from imr_training.labelling.flatten import Flattener, Scale, flatten, key, row_keys
from imr_training.shared import band_for


def row(i, a, b, ca=None, cb=None, status="ok", **more):
    return {
        "id": f"p{i}",
        "status": status,
        "complexity_a": a,
        "complexity_b": b,
        "criteria_a": ca,
        "criteria_b": cb,
        **more,
    }


def band_shares(scores) -> dict[str, float]:
    counts = Counter(band_for(s) for s in scores)
    return {band: n / len(scores) for band, n in counts.items()}


def bunched(n: int, seed: int = 7) -> list[dict]:
    """Two judges who put nine prompts in ten between 45 and 55: the bell shape the owner does not want."""
    rng = random.Random(seed)

    def one_judge(level: float) -> tuple[int, list[int]]:
        middle = rng.random() < 0.9
        overall = round(45 + 10 * level + rng.uniform(-1, 1)) if middle else round(100 * level)
        criteria = [min(4, max(0, round(4 * level + rng.uniform(-1, 1)))) for _ in "RSKAM"]
        return min(max(overall, 0), 100), criteria

    rows = []
    for i in range(n):
        level = rng.random()
        (a, ca), (b, cb) = one_judge(level), one_judge(level)
        rows.append(row(i, a, b, ca, cb))
    return rows


# ------------------------------------------------------------------ the key and the scale


def test_the_overall_score_orders_first_and_the_criteria_break_ties():
    assert key(50, (0, 0, 0, 0, 1)) > key(50, (0, 0, 0, 0, 0))
    assert key(51, (0, 0, 0, 0, 0)) > key(50, (4, 4, 4, 4, 4))  # no criteria can outweigh one overall point
    assert key(50, None) == key(50, (0, 0, 0, 0, 0))  # prompt v3 has no criteria


def test_a_scale_gives_the_share_of_the_reference_below_with_ties_counting_half():
    scale = Scale.of([10, 20, 20, 40])
    assert [scale.position(v) for v in (5, 10, 20, 30, 40, 99)] == [0.0, 0.125, 0.5, 0.75, 0.875, 1.0]


def test_an_empty_reference_has_no_scale():
    with pytest.raises(ValueError, match="empty"):
        Scale.of([])
    with pytest.raises(ValueError, match="empty"):
        flatten([row(1, 50, 50)], reference=lambda r: False)


# ------------------------------------------------------------------ flat by construction


def test_distinct_reference_prompts_sit_evenly_from_0_to_1():
    rows = [row(i, i, i) for i in range(100)]
    flat = flatten(rows)
    assert [flat[f"p{i}"].complexity for i in range(100)] == [round((i + 0.5) / 100, 6) for i in range(100)]
    assert set(band_shares([f.complexity for f in flat.values()]).values()) == {0.2}


def test_bunched_judges_still_give_a_fifth_of_the_prompts_to_every_band():
    rows = bunched(2000)
    raw = band_shares([(r["complexity_a"] + r["complexity_b"]) / 200 for r in rows])
    assert raw["moderate"] > 0.8  # what a plain average of the two judges would have given

    flat = flatten(rows)
    shares = band_shares([f.complexity for f in flat.values()])
    assert len(shares) == 5
    assert all(abs(share - 0.2) <= 0.01 for share in shares.values()), shares
    for side in ("a", "b"):  # each judge's own positions are flat too
        own = band_shares([getattr(f, side) for f in flat.values()])
        assert all(abs(share - 0.2) <= 0.02 for share in own.values()), own


def test_flattening_never_changes_a_judges_order():
    rows = bunched(500)
    flat = flatten(rows)
    for side in ("a", "b"):
        keyed = sorted(
            (key(r[f"complexity_{side}"], r[f"criteria_{side}"]), getattr(flat[r["id"]], side)) for r in rows
        )
        for (k1, p1), (k2, p2) in zip(keyed, keyed[1:], strict=False):
            assert p1 < p2 if k1 < k2 else p1 == p2


def test_a_prompt_both_judges_put_higher_scores_higher():
    rows = bunched(300)
    flat = flatten(rows)
    keys = {r["id"]: row_keys(r) for r in rows}
    ids = sorted(keys)
    for x in ids[:60]:
        for y in ids:
            if keys[x][0] > keys[y][0] and keys[x][1] > keys[y][1]:
                assert flat[x].complexity > flat[y].complexity


def test_the_criteria_separate_prompts_the_overall_score_ties():
    same_overall = [row(i, 50, 50, [0, 0, 0, 0, i % 5], [i % 5, 0, 0, 0, 0]) for i in range(50)]
    with_criteria = flatten(same_overall)
    without = flatten([row(i, 50, 50) for i in range(50)])
    assert len({f.complexity for f in without.values()}) == 1  # one bare number: every prompt in one place
    assert len({f.complexity for f in with_criteria.values()}) == 5
    assert with_criteria["p4"].complexity > with_criteria["p0"].complexity


# ------------------------------------------------------------------ the reference fixes the scale


def test_new_prompts_are_placed_without_moving_the_scale():
    reference = [row(i, 10 + i, 10 + i, split="train") for i in range(80)]
    alone = flatten(reference)
    new = [
        row(900, 0, 0, split="test"),  # easier than everything the scale was built on
        row(901, 100, 100, split="test"),  # harder than everything
        row(902, 30, 30, split="test"),  # the same answers as reference prompt 20
        row(903, 30, 31, split="test"),  # between prompts 20 and 21
    ]
    flat = flatten(reference + new, reference=lambda r: r["split"] == "train")
    assert {i: flat[i] for i in alone} == alone
    assert (flat["p900"].complexity, flat["p901"].complexity) == (0.0, 1.0)
    assert flat["p902"] == alone["p20"]
    assert alone["p20"].complexity < flat["p903"].complexity < alone["p21"].complexity


def test_a_pool_of_easy_prompts_is_free_to_sit_low():
    grid = [row(i, i, i, pool="grid") for i in range(100)]
    asks = [row(1000 + i, 3, 4, pool="short_ask") for i in range(20)]
    flat = flatten(grid + asks, reference=lambda r: r["pool"] == "grid")
    assert all(flat[r["id"]].complexity < 0.06 for r in asks)
    assert set(band_shares([flat[r["id"]].complexity for r in grid]).values()) == {0.2}


def test_a_prompt_without_two_labels_gets_no_flat_score():
    rows = [
        row(1, 20, 30),
        row(2, 40, None, status="failed"),
        row(3, None, None, status="pending"),
        row(4, 60, 70),
    ]
    assert sorted(flatten(rows)) == ["p1", "p4"]


def test_the_fields_written_to_the_labels_file():
    flat = flatten([row(1, 20, 30), row(2, 40, 35), row(3, 60, 70), row(4, 80, 90)])
    assert flat["p2"].fields() == {"flat_a": 0.375, "flat_b": 0.375, "complexity": 0.375}
    assert set(flat["p1"].fields()) == {"flat_a", "flat_b", "complexity"}


def test_two_steps_undo_the_pull_to_the_middle_that_averaging_causes():
    """Averaging two judges who disagree bunches the places in the middle; ordering once more spreads them."""
    rng = random.Random(3)
    rows = [row(i, rng.randrange(101), rng.randrange(101)) for i in range(1000)]
    flat = flatten(rows)
    averaged = band_shares([(f.a + f.b) / 2 for f in flat.values()])
    assert averaged["moderate"] > 0.3 and averaged["trivial"] < 0.12
    final = band_shares([f.complexity for f in flat.values()])
    assert all(abs(share - 0.2) <= 0.01 for share in final.values()), final


def test_a_flattener_is_the_scale_and_nothing_else():
    one = Flattener.fit([(key(a), key(b)) for a, b in [(10, 20), (30, 10), (50, 60)]])
    # the first two prompts swap places between the judges, so they tie: each holds the lower third
    assert one.place(key(30), key(10)).complexity == one.place(key(10), key(20)).complexity
    assert one.place(key(30), key(10)).complexity == pytest.approx(1 / 3, abs=1e-6)
    assert one.place(key(50), key(60)).complexity == pytest.approx(5 / 6, abs=1e-6)
    assert one == Flattener.fit([(key(a), key(b)) for a, b in [(50, 60), (10, 20), (30, 10)]])
