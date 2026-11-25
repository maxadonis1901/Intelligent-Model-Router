"""Stratified split and the gold set (docs/SPEC.md, Step 1, "Split" and "Gold set").

Split: train / validation / test, stratified by (type_hint, level_hint), exact sizes. Records that
share a `group` (the variants of one short agent phrasing) always land in the same split. The
whole candidate pool is deduplicated before sampling, so no near-duplicates cross splits.

Gold: drawn from what the main sample left over, 30 per type spread over levels with the same
grid rules. No model ever trains on it.
"""

from __future__ import annotations

import csv
import math
import random
from collections import defaultdict
from pathlib import Path

from .record import Record
from .sampler import Pools, sample_type

HOLDOUTS = ("validation", "test")


def _largest_remainder(weights: dict, total: int, caps: dict) -> dict:
    """Integer quotas proportional to weights, summing to total, each within its cap."""
    wsum = sum(weights.values())
    if wsum == 0 or total == 0:
        return dict.fromkeys(weights, 0)
    raw = {k: total * w / wsum for k, w in weights.items()}
    out = {k: min(math.floor(v), caps[k]) for k, v in raw.items()}
    order = sorted(weights, key=lambda k: (-(raw[k] - math.floor(raw[k])), str(k)))
    left = total - sum(out.values())
    while left > 0:
        progressed = False
        for k in order:
            if left == 0:
                break
            if out[k] < caps[k]:
                out[k] += 1
                left -= 1
                progressed = True
        if not progressed:
            raise ValueError("not enough records to fill the holdout splits")
    return out


def split(records: list[Record], holdout_sizes: dict[str, int], rng: random.Random) -> dict[str, int]:
    """Set `split` on every record in place. Returns the count per split."""
    if set(holdout_sizes) != set(HOLDOUTS):
        raise ValueError(f"holdout sizes must name {HOLDOUTS}")
    n = len(records)
    if sum(holdout_sizes.values()) >= n:
        raise ValueError("holdouts would leave nothing to train on")
    for r in records:
        r.split = None

    groups: dict[str, list[Record]] = defaultdict(list)
    singles: dict[tuple, list[Record]] = defaultdict(list)
    for r in records:
        g = r.extra.get("group")
        if g:
            groups[g].append(r)
        else:
            singles[(r.type_hint, r.level_hint)].append(r)

    placed = dict.fromkeys(HOLDOUTS, 0)
    # 1. grouped records: whole groups, stratified by type hint, each holdout gets its share
    by_type: dict[str, list[str]] = defaultdict(list)
    for g in sorted(groups):
        by_type[groups[g][0].type_hint].append(g)
    for t in sorted(by_type):
        names = by_type[t]
        rng.shuffle(names)
        size = sum(len(groups[g]) for g in names)
        want = {h: round(size * holdout_sizes[h] / n) for h in HOLDOUTS}
        for g in names:
            dest = next((h for h in HOLDOUTS if want[h] - len(groups[g]) >= 0), "train")
            if dest != "train":
                want[dest] -= len(groups[g])
                placed[dest] += len(groups[g])
            for r in groups[g]:
                r.split = dest

    # 2. single records: exact remaining holdout sizes by largest remainder per stratum
    strata = sorted(singles)
    caps = {s: len(singles[s]) for s in strata}
    quotas = {}
    for h in HOLDOUTS:
        need = holdout_sizes[h] - placed[h]
        quotas[h] = _largest_remainder({s: len(singles[s]) for s in strata}, need, caps)
        caps = {s: caps[s] - quotas[h][s] for s in strata}
    for s in strata:
        items = singles[s]
        rng.shuffle(items)
        i = 0
        for h in HOLDOUTS:
            for r in items[i : i + quotas[h][s]]:
                r.split = h
            i += quotas[h][s]
        for r in items[i:]:
            r.split = "train"

    counts: dict[str, int] = defaultdict(int)
    for r in records:
        counts[r.split] += 1
    return dict(counts)


def select_gold(
    leftovers_real: dict[str, Pools],
    leftovers_synth: dict[str, Pools],
    types: list[str],
    per_type: int,
    max_synth_share: float,
    rng: random.Random,
) -> tuple[list[Record], list[dict]]:
    gold: list[Record] = []
    plans = []
    for t in types:
        recs, plan = sample_type(
            t, leftovers_real.get(t, {}), leftovers_synth.get(t, {}), per_type, max_synth_share, rng
        )
        for r in recs:
            r.split = "gold"
        gold += recs
        plans.append(plan)
    return gold, plans


HUMAN_COLUMNS = [
    "id",
    "text",
    "annotator_1_type",
    "annotator_1_complexity",
    "annotator_2_type",
    "annotator_2_complexity",
    "notes",
]


def write_gold_files(gold: list[Record], folder: Path) -> None:
    """gold-ids.csv (committed: no prompt text) and human-labels.csv (local: has the text)."""
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "gold-ids.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "source", "source_id", "source_url", "type_hint", "level_hint", "synthetic"])
        for r in gold:
            w.writerow([r.id, r.source, r.source_id, r.source_url, r.type_hint, r.level_hint, r.synthetic])
    with (folder / "human-labels.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(HUMAN_COLUMNS)
        for r in gold:
            w.writerow([r.id, r.text, "", "", "", "", ""])
