import random
from collections import Counter

import pytest

from imr_training.dataset.record import LEVELS, Record
from imr_training.dataset.sampler import pick_balanced, plan_type, sample_grid


def recs(type_name, level, n, source="s", synthetic=False):
    return [
        Record(
            f"{type_name} {level} {source} {i}",
            type_name,
            level,
            source,
            f"{type_name}-{level}-{i}",
            "",
            "MIT",
            synthetic,
        )
        for i in range(n)
    ]


def test_full_cells_take_even_share():
    plan = plan_type(dict.fromkeys(LEVELS, 1000), {}, 2100, 630)
    assert plan["real"] == dict.fromkeys(LEVELS, 420)
    assert plan["moves"] == [] and plan["short_by"] == 0


def test_empty_cell_moves_to_nearest_neighbour():
    real = {"L1": 1000, "L2": 1000, "L3": 1000, "L4": 1000, "L5": 0}
    plan = plan_type(real, {}, 2100, 0)
    assert plan["real"]["L5"] == 0
    assert plan["real"]["L4"] == 840
    assert plan["total"] == 2100
    assert plan["moves"] == [{"from": "L5", "kind": "real", "to": {"L4": 420}}]


def test_middle_gap_spreads_to_both_sides():
    real = {"L1": 1000, "L2": 1000, "L3": 100, "L4": 1000, "L5": 1000}
    plan = plan_type(real, {}, 2100, 0)
    assert plan["real"]["L3"] == 100
    assert plan["real"]["L2"] == plan["real"]["L4"] == 580
    assert plan["total"] == 2100


def test_cascades_past_a_thin_neighbour():
    real = {"L1": 2000, "L2": 420, "L3": 420, "L4": 10, "L5": 0}
    plan = plan_type(real, {}, 2100, 0)
    assert plan["total"] == 2100
    assert plan["real"]["L1"] == 2100 - 420 - 420 - 10


def test_same_level_synthetic_before_moving():
    real = {lv: 1000 for lv in LEVELS} | {"L5": 100}
    plan = plan_type(real, {"L5": 1000}, 2100, 630)
    assert plan["synthetic"]["L5"] == 320
    assert plan["real"]["L5"] == 100 and plan["moves"] == []


def test_synthetic_cap_is_never_exceeded():
    real = {"L1": 300, "L2": 0, "L3": 0, "L4": 0, "L5": 0}
    synth = dict.fromkeys(LEVELS, 1000)
    plan = plan_type(real, synth, 2100, 630)
    assert sum(plan["synthetic"].values()) == 630
    assert plan["short_by"] == 2100 - 300 - 630


def test_shortfall_reported_not_padded():
    plan = plan_type({"L1": 50}, {}, 2100, 630)
    assert plan["total"] == 50 and plan["short_by"] == 2050


@pytest.mark.parametrize("seed", range(20))
def test_plan_never_takes_more_than_available(seed):
    rng = random.Random(seed)
    real = {lv: rng.choice([0, 30, 200, 420, 900]) for lv in LEVELS}
    synth = {lv: rng.choice([0, 100, 500]) for lv in LEVELS}
    plan = plan_type(real, synth, 2100, 630)
    for lv in LEVELS:
        assert 0 <= plan["real"][lv] <= real[lv]
        assert 0 <= plan["synthetic"][lv] <= synth[lv]
    assert sum(plan["synthetic"].values()) <= 630
    assert plan["total"] == min(2100, sum(real.values()) + min(630, sum(synth.values())))


def test_pick_balanced_mixes_sources():
    pool = recs("t", "L1", 1000, "big") + recs("t", "L1", 50, "small") + recs("t", "L1", 50, "tiny")
    picked = pick_balanced(pool, 150, random.Random(0))
    assert Counter(r.source for r in picked) == {"big": 50, "small": 50, "tiny": 50}
    picked = pick_balanced(pool, 400, random.Random(0))
    assert Counter(r.source for r in picked) == {"big": 300, "small": 50, "tiny": 50}
    assert len({r.id for r in picked}) == 400


def test_sample_grid_counts_and_determinism():
    real = {
        "a": {lv: recs("a", lv, 500) for lv in LEVELS},
        "b": {lv: recs("b", lv, 500) for lv in LEVELS if lv != "L5"},
    }
    synth = {"b": {"L5": recs("b", "L5", 500, "tmpl", synthetic=True)}}
    chosen, plans = sample_grid(real, synth, ["a", "b"], 100, 0.3, random.Random(1))
    again, _ = sample_grid(real, synth, ["a", "b"], 100, 0.3, random.Random(1))
    assert [r.id for r in chosen] == [r.id for r in again]
    assert Counter(r.type_hint for r in chosen) == {"a": 100, "b": 100}
    b_syn = [r for r in chosen if r.type_hint == "b" and r.synthetic]
    assert len(b_syn) == 20
    assert len({r.id for r in chosen}) == 200


def test_cap_lifted_only_when_the_type_would_be_short():
    from imr_training.dataset.sampler import sample_type

    rng = random.Random(1)
    real = {"L1": recs("t", "L1", 100)}
    synth = {lv: recs("t", lv, 200, source="m", synthetic=True) for lv in LEVELS}
    chosen, plan = sample_type("t", real, synth, 500, 0.3, rng)
    assert plan["cap_lifted"] and len(chosen) == 500 and plan["short_by"] == 0
    full = {lv: recs("t", lv, 200) for lv in LEVELS}
    chosen, plan = sample_type("t", full, synth, 500, 0.3, random.Random(1))
    assert not plan["cap_lifted"] and not any(r.synthetic for r in chosen)
