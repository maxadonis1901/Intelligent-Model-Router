"""The whole build on fixture records: exact counts, follow-ups outside the grid, identical reruns."""

import json
import random

import pytest

from imr_training.dataset import build
from imr_training.dataset.record import LEVELS, Record

TYPES = ["alpha", "beta", "gamma"]
WORDS = [
    "river",
    "stone",
    "bridge",
    "lamp",
    "cloud",
    "orange",
    "window",
    "garden",
    "pencil",
    "rocket",
    "violin",
    "maple",
    "harbor",
    "candle",
    "silver",
    "forest",
    "desk",
    "planet",
    "ladder",
    "mirror",
    "tiger",
    "engine",
    "copper",
    "basket",
    "meadow",
    "glacier",
    "lantern",
]


def sentence(rng: random.Random) -> str:
    return (
        "How do I explain the " + " and the ".join(rng.sample(WORDS, 6)) + " to a friend who is new to this?"
    )


def fixture_pool() -> list[Record]:
    rng = random.Random(7)
    pool = []
    for t in TYPES:
        for lv in LEVELS:
            for i in range(30 if t != "gamma" else 12):
                pool.append(
                    Record(sentence(rng), t, lv, "src", f"{t}-{lv}-{i}", "https://example.org", "MIT")
                )
            for i in range(10):
                r = Record(sentence(rng), t, lv, "gen", f"g-{t}-{lv}-{i}", "", "MIT", synthetic=True)
                r.extra["llm_written"] = True
                pool.append(r)
    for i in range(40):
        r = Record(
            f"can you make it {rng.choice(WORDS)} and {rng.choice(WORDS)}?",
            "conversation",
            "L1",
            "chat",
            f"f{i}",
            "",
            "MIT",
        )
        r.extra["followup"] = True
        pool.append(r)
    return pool


def run(tmp_path, monkeypatch, name):
    cfg = {
        "seed": 5,
        "per_type": 100,
        "short_followups": 20,
        "total": 320,
        "splits": {"train": 280, "validation": 20, "test": 20},
        "gold_per_type": 3,
        "synthetic_max_share_per_type": 0.3,
    }
    monkeypatch.setattr(build, "dataset_config", lambda: cfg)
    monkeypatch.setattr(build, "grid_types", lambda: TYPES)
    monkeypatch.setattr(build, "load_pool", lambda: (fixture_pool(), []))
    out = tmp_path / name
    return out, build.build(offline=True, out_dir=out, write_docs=False)


def test_build_counts_and_is_deterministic(tmp_path, monkeypatch):
    out, s = run(tmp_path, monkeypatch, "a")
    rows = [json.loads(line) for line in (out / "questions.jsonl").read_text().splitlines()]
    assert len(rows) == 320 and s["total"] == 320
    assert sum(r["followup"] for r in rows) == 20
    per_type = {t: sum(r["type_hint"] == t for r in rows) for t in TYPES}
    assert per_type == dict.fromkeys(TYPES, 100)
    assert {r["split"] for r in rows} == {"train", "validation", "test"}
    gold = [json.loads(line) for line in (out / "gold.jsonl").read_text().splitlines()]
    assert not {g["id"] for g in gold} & {r["id"] for r in rows}
    assert set(rows[0]) == set(build.PUBLIC_FIELDS)
    gamma = next(p for p in s["plans"] if p["type"] == "gamma")
    assert gamma["short_by"] == 0  # 60 human rows: 30 synthetic within the cap, then the cap lifts
    _, s2 = run(tmp_path, monkeypatch, "b")
    assert s["sha256"] == s2["sha256"]


# --- added pools: short asks and prompts from coding-agent sessions ---------------------------------

POOLS = {"short_ask": 32, "coding_agent": 48}
MADE_UP_TOKEN = "ghp_" + "a1B2c3D4e5F6" * 3


def added_pools() -> list[Record]:
    """80 short asks over 4 intents, and 30 agent sessions of 1 to 3 prompts each, plus rows that must go."""
    rng = random.Random(11)
    out = []
    for i in range(80):
        r = Record(sentence(rng), "conversation", "L1", "asks", f"a{i}", "https://asks.example", "MIT")
        r.extra |= {"pool": "short_ask", "stratum": f"intent-{i % 4}"}
        out.append(r)
    for s in range(30):
        for turn in range(1 + s % 3):
            r = Record(sentence(rng), "agent_tool_use", "L3", "agents", f"s{s}-{turn}", "", "MIT")
            r.extra |= {"pool": "coding_agent", "stratum": "short" if turn else "long", "group": f"s{s}"}
            r.extra["scan_secrets"] = True
            out.append(r)
    core = fixture_pool()
    copy = Record(core[0].text, "conversation", "L1", "asks", "copy", "https://asks.example", "MIT")
    copy.extra |= {"pool": "short_ask", "stratum": "intent-0"}
    reused = Record(sentence(rng), "conversation", "L1", "asks", core[1].source_id, core[1].source_url, "MIT")
    reused.extra |= {"pool": "short_ask", "stratum": "intent-1"}
    leak = Record(f"push it with {MADE_UP_TOKEN} please", "agent_tool_use", "L3", "agents", "leak", "", "MIT")
    leak.extra |= {"pool": "coding_agent", "stratum": "short", "group": "leak", "scan_secrets": True}
    return [*out, copy, reused, leak]


def run_with_pools(tmp_path, monkeypatch, name, pools=POOLS, extra=added_pools):
    total = 320 + sum(pools.values())
    cfg = {
        "seed": 5,
        "per_type": 100,
        "short_followups": 20,
        "pools": pools,
        "total": total,
        "splits": {"train": total - 2 * (total // 16), "validation": total // 16, "test": total // 16},
        "gold_per_type": 3,
        "synthetic_max_share_per_type": 0.3,
    }
    monkeypatch.setattr(build, "dataset_config", lambda: cfg)
    monkeypatch.setattr(build, "grid_types", lambda: TYPES)
    monkeypatch.setattr(build, "load_pool", lambda: (fixture_pool() + extra(), []))
    out = tmp_path / name
    return out, build.build(offline=True, out_dir=out, write_docs=False)


def read(out, name="questions.jsonl"):
    return [json.loads(line) for line in (out / name).read_text().splitlines()]


def test_added_pools_leave_every_earlier_row_as_it_was(tmp_path, monkeypatch):
    before, _ = run(tmp_path, monkeypatch, "before")
    after, s = run_with_pools(tmp_path, monkeypatch, "after")
    old = {r["id"]: r for r in read(before)}
    new = {r["id"]: r for r in read(after)}
    assert len(new) == 400 and s["total"] == 400
    assert {i: r for i, r in new.items() if r["pool"] in ("grid", "followup")} == old
    assert read(after, "gold.jsonl") == read(before, "gold.jsonl")
    assert s["pools"] == {"grid": 300, "followup": 20, "short_ask": 32, "coding_agent": 48}
    assert s["splits"] == {"train": 350, "validation": 25, "test": 25}
    _, again = run_with_pools(tmp_path, monkeypatch, "again")
    assert s["sha256"] == again["sha256"]


def test_each_added_pool_is_split_on_its_own_and_spread_over_its_strata(tmp_path, monkeypatch):
    out, _ = run_with_pools(tmp_path, monkeypatch, "a")
    rows = read(out)
    asks = [r for r in rows if r["pool"] == "short_ask"]
    agents = [r for r in rows if r["pool"] == "coding_agent"]
    count = lambda part, split: sum(r["split"] == split for r in part)  # noqa: E731
    assert [count(asks, s) for s in ("train", "validation", "test")] == [28, 2, 2]
    assert [count(agents, s) for s in ("train", "validation", "test")] == [42, 3, 3]
    by_id = {r.source_id: r for r in added_pools()}
    per_intent = {}
    for r in asks:
        intent = by_id[r["source_id"]].extra["stratum"]
        per_intent[intent] = per_intent.get(intent, 0) + 1
    assert sorted(per_intent.values()) == [8, 8, 8, 8]
    splits_of_a_session = {}
    for r in agents:
        splits_of_a_session.setdefault(by_id[r["source_id"]].extra["group"], set()).add(r["split"])
    assert all(len(v) == 1 for v in splits_of_a_session.values())  # a session never straddles splits


def test_added_pool_rows_that_must_go_are_dropped(tmp_path, monkeypatch):
    out, s = run_with_pools(tmp_path, monkeypatch, "a")
    kept = {(r["source"], r["source_id"]) for r in read(out)}
    assert ("asks", "copy") not in kept  # the same text as a grid row: the grid row stays
    core = fixture_pool()
    assert ("asks", core[1].source_id) not in kept  # the upstream row a grid source already uses
    assert s["reused_upstream_rows"] == 1
    assert ("agents", "leak") not in kept
    assert s["dropped_in_cleaning"]["agents"] == {"secret_token": 1}


def test_secrets_are_scanned_only_where_the_source_asks(monkeypatch):
    text = f"push it with {MADE_UP_TOKEN} please, my friend, and tell me how it went afterwards"
    plain = Record(text, "alpha", "L1", "src", "1", "", "MIT")
    scanned = Record(text, "agent_tool_use", "L3", "agents", "2", "", "MIT")
    scanned.extra["scan_secrets"] = True
    kept, dropped = build.clean_pool([plain, scanned])
    assert kept == [plain] and dropped == {"agents": {"secret_token": 1}}


def test_a_pool_that_is_short_stops_the_build_with_its_name(tmp_path, monkeypatch):
    with pytest.raises(RuntimeError, match="only 60 coding_agent prompts"):
        run_with_pools(tmp_path, monkeypatch, "a", pools={"short_ask": 32, "coding_agent": 4800})


def test_a_pool_that_is_fetched_but_not_asked_for_changes_nothing(tmp_path, monkeypatch):
    with_asks, _ = run_with_pools(tmp_path, monkeypatch, "a", pools={"short_ask": 32})
    asks_only = lambda: [r for r in added_pools() if r.extra["pool"] == "short_ask"]  # noqa: E731
    alone, _ = run_with_pools(tmp_path, monkeypatch, "b", pools={"short_ask": 32}, extra=asks_only)
    assert read(with_asks) == read(alone)


def test_reports_count_each_pool_apart_from_the_grid(tmp_path, monkeypatch):
    def asks_hinted_as_a_grid_type():
        rows = added_pools()
        for r in rows:
            if r.extra["pool"] == "short_ask":
                r.type_hint = "alpha"  # a pool's hint is a placeholder and must never count as grid rows
        return rows

    before, _ = run(tmp_path, monkeypatch, "before")
    alpha = next(ln for ln in (before / "README.md").read_text().splitlines() if ln.startswith("| alpha |"))
    out, s = run_with_pools(tmp_path, monkeypatch, "a", extra=asks_hinted_as_a_grid_type)
    readme = (out / "README.md").read_text()
    for line in (
        alpha,
        "| follow-ups | | | | | | 20 |",
        "| short asks | | | | | | 32 |",
        "| coding-agent prompts | | | | | | 48 |",
    ):
        assert line in readme, line
    assert "`pool`" in readme

    rows = [build.Record(**r) for r in map(_as_record, read(out))]
    report = build.report_markdown(rows, [], s, random.Random(1))
    assert alpha + " " in report  # the same counts, followed by the synthetic share
    assert "| (short asks) | 32 | 0 | 0 | 0 | 0 | 32 | 0.0% |" in report
    assert "### (coding-agent prompts)" in report and "### (short asks)" in report
    assert report.index("### (follow-ups)") < report.index("### (short asks)")


def _as_record(row: dict) -> dict:
    """A published row back as Record arguments (the published fields carry the pool, not `extra`)."""
    extra = {"pool": row["pool"]} if row["pool"] not in ("grid", "followup") else {}
    extra |= {"followup": True} if row["followup"] else {}
    keep = ("text", "type_hint", "level_hint", "source", "source_id", "source_url", "licence", "synthetic")
    return {k: row[k] for k in keep} | {"split": row["split"], "id": row["id"], "extra": extra}
