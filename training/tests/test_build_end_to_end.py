"""The whole build on fixture records: exact counts, follow-ups outside the grid, identical reruns."""

import json
import random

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
