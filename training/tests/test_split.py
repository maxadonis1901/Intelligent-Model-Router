import csv
import random
from collections import Counter

import pytest

from imr_training.dataset.record import LEVELS, Record
from imr_training.dataset.split import HUMAN_COLUMNS, select_gold, split, write_gold_files

TYPES = ["a", "b", "c"]


def make(n_per_cell=100, short_groups=30, variants=4):
    out = []
    for t in TYPES:
        for lv in LEVELS:
            out += [
                Record(f"{t}{lv}{i}", t, lv, "src", f"{t}-{lv}-{i}", "", "MIT") for i in range(n_per_cell)
            ]
    for g in range(short_groups):
        for v in range(variants):
            out.append(
                Record(
                    f"short {g} {v}",
                    "a",
                    "L2",
                    "short",
                    f"{g}-{v}",
                    "",
                    "MIT",
                    True,
                    extra={"group": f"g{g}"},
                )
            )
    return out


def test_exact_sizes():
    recs = make()  # 1500 + 120 = 1620
    counts = split(recs, {"validation": 81, "test": 81}, random.Random(0))
    assert counts == {"train": 1620 - 162, "validation": 81, "test": 81}
    assert all(r.split for r in recs)


def test_groups_never_cross_splits():
    recs = make()
    split(recs, {"validation": 81, "test": 81}, random.Random(3))
    by_group = {}
    for r in recs:
        g = r.extra.get("group")
        if g:
            by_group.setdefault(g, set()).add(r.split)
    assert all(len(s) == 1 for s in by_group.values())
    assert any(s == {"test"} for s in by_group.values())


def test_stratified_every_cell_in_every_split():
    recs = make()
    split(recs, {"validation": 81, "test": 81}, random.Random(1))
    cells = Counter((r.type_hint, r.level_hint, r.split) for r in recs if not r.extra)
    for t in TYPES:
        for lv in LEVELS:
            assert 4 <= cells[(t, lv, "test")] <= 6
            assert 4 <= cells[(t, lv, "validation")] <= 6


def test_split_is_seeded():
    a, b = make(), make()
    split(a, {"validation": 81, "test": 81}, random.Random(9))
    split(b, {"validation": 81, "test": 81}, random.Random(9))
    assert [r.split for r in a] == [r.split for r in b]


def test_full_size_split():
    recs = []
    for t in [f"t{i}" for i in range(14)]:
        for lv in LEVELS:
            recs += [Record(f"{t}{lv}{i}", t, lv, "s", f"{t}{lv}{i}", "", "MIT") for i in range(420)]
    for g in range(170):
        n = 4 if g < 90 else 3
        recs += [
            Record(f"s{g}{v}", "agent", "L2", "short", f"{g}-{v}", "", "MIT", True, extra={"group": f"g{g}"})
            for v in range(n)
        ]
    assert len(recs) == 30000
    counts = split(recs, {"validation": 1500, "test": 1500}, random.Random(20261125))
    assert counts == {"train": 27000, "validation": 1500, "test": 1500}


def test_a_pool_of_sessions_splits_to_its_exact_sizes_and_keeps_each_session_whole():
    """The coding-agent pool at full size: 2,000 prompts from sessions of one to three prompts."""
    recs, session = [], 0
    while len(recs) < 2000:
        size = min(1 + session % 3, 2000 - len(recs))
        band = ("one-liner", "short", "medium", "long")[session % 4]
        recs += [
            Record(
                f"s{session}-{i}",
                "agent_tool_use",
                "L3",
                "agent-sessions",
                f"{session}:{i}",
                "",
                "MIT",
                extra={"group": f"s{session}", "stratum": band},
            )
            for i in range(size)
        ]
        session += 1
    counts = split(recs, {"validation": 100, "test": 100}, random.Random("20261125:coding_agent:split"))
    assert counts == {"train": 1800, "validation": 100, "test": 100}
    where = {}
    for r in recs:
        assert where.setdefault(r.extra["group"], r.split) == r.split


def test_bad_sizes_rejected():
    with pytest.raises(ValueError):
        split(make(), {"validation": 1000, "test": 1000}, random.Random(0))
    with pytest.raises(ValueError):
        split(make(), {"val": 1, "test": 1}, random.Random(0))


def test_gold_selection_and_files(tmp_path):
    pools = {
        t: {
            lv: [Record(f"{t}{lv}{i}", t, lv, "s", f"g{t}{lv}{i}", "", "MIT") for i in range(10)]
            for lv in LEVELS
        }
        for t in TYPES
    }
    gold, plans = select_gold(pools, {}, TYPES, 30, 0.3, random.Random(0))
    assert len(gold) == 90
    assert Counter(r.type_hint for r in gold) == dict.fromkeys(TYPES, 30)
    assert Counter((r.type_hint, r.level_hint) for r in gold)[("a", "L1")] == 6
    assert all(r.split == "gold" for r in gold)
    write_gold_files(gold, tmp_path)
    rows = list(csv.reader((tmp_path / "human-labels.csv").open()))
    assert rows[0] == HUMAN_COLUMNS
    assert len(rows) == 91 and all(cell == "" for row in rows[1:] for cell in row[2:])
    ids = list(csv.reader((tmp_path / "gold-ids.csv").open()))
    assert "text" not in ids[0] and len(ids) == 91
