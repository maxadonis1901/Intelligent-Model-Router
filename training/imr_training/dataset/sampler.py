"""Grid sampling with redistribution (docs/SPEC.md, Step 1, "The grid").

For each type, aim for an even share per level. Human-written prompts come first. A cell they
cannot fill is topped up, in this order, and every move is recorded:

1. machine-written public prompts ("synthetic") of the same level, while the type stays within its
   synthetic cap (30%);
2. human-written prompts from the neighbouring levels of the same type, nearest first, both sides;
3. synthetic prompts from neighbouring levels, still within the cap;
4. only if the type is still short: the same plan again with the cap lifted (`cap_lifted`).

Nothing is padded with junk: if a type still falls short, the shortfall is reported.
Inside a cell, prompts are taken round-robin across sources so no single source dominates.
"""

from __future__ import annotations

import math
import random
from collections import defaultdict
from collections.abc import Callable

from .record import LEVELS, Record

Pools = dict[str, list[Record]]  # level -> candidate records for one type


def pick_balanced(
    pool: list[Record], k: int, rng: random.Random, key: Callable[[Record], str] = lambda r: r.source
) -> list[Record]:
    """k records, round-robin across the values of `key` (the source unless told otherwise), each value's
    records shuffled. Deterministic for a seed."""
    by_key: dict[str, list[Record]] = defaultdict(list)
    for r in pool:
        by_key[key(r)].append(r)
    queues = []
    for value in sorted(by_key):
        items = list(by_key[value])
        rng.shuffle(items)
        queues.append(items)
    rng.shuffle(queues)
    out: list[Record] = []
    while len(out) < k and any(queues):
        for q in queues:
            if q and len(out) < k:
                out.append(q.pop())
    return out


def _neighbours(level_index: int) -> list[list[int]]:
    """Levels at distance 1, 2, ... from level_index, each distance as one group."""
    out = []
    for d in range(1, len(LEVELS)):
        group = [j for j in (level_index - d, level_index + d) if 0 <= j < len(LEVELS)]
        if group:
            out.append(group)
    return out


def _spread(amount: int, spare: dict[int, int], group: list[int]) -> dict[int, int]:
    """Spread amount over the levels in group as evenly as their spare allows."""
    given = {j: 0 for j in group}
    left = amount
    while left > 0:
        open_ = [j for j in group if spare[j] - given[j] > 0]
        if not open_:
            break
        share = max(1, left // len(open_))
        for j in open_:
            take = min(share, spare[j] - given[j], left)
            given[j] += take
            left -= take
            if left == 0:
                break
    return {j: n for j, n in given.items() if n}


def plan_type(real: dict[str, int], synth: dict[str, int], per_type: int, max_synth: int) -> dict:
    """Decide how many real and synthetic prompts to take per level. Pure counting, no records."""
    n = len(LEVELS)
    target = [per_type // n + (1 if i < per_type % n else 0) for i in range(n)]
    real_av = [real.get(lv, 0) for lv in LEVELS]
    syn_av = [synth.get(lv, 0) for lv in LEVELS]
    take_real = [min(t, a) for t, a in zip(target, real_av, strict=True)]
    take_syn = [0] * n
    syn_left = max_synth
    moves = []

    # 1. same-level synthetic
    for i in range(n):
        need = target[i] - take_real[i]
        add = min(need, syn_av[i], syn_left)
        take_syn[i] += add
        syn_left -= add

    # 2 and 3. neighbours: real first, then synthetic
    for kind in ("real", "synthetic"):
        for i in range(n):
            need = target[i] - take_real[i] - take_syn[i]
            if need <= 0:
                continue
            moved: dict[int, int] = {}
            for group in _neighbours(i):
                if need <= 0:
                    break
                if kind == "real":
                    spare = {j: real_av[j] - take_real[j] for j in group}
                else:
                    spare = {j: min(syn_av[j] - take_syn[j], syn_left) for j in group}
                budget = need if kind == "real" else min(need, syn_left)
                given = _spread(budget, spare, group)
                for j, k in given.items():
                    if kind == "real":
                        take_real[j] += k
                    else:
                        take_syn[j] += k
                        syn_left -= k
                    moved[j] = moved.get(j, 0) + k
                    need -= k
                    # a later level's own target counts what it now holds, so track it there too
                    target[j] += k
                target[i] -= sum(given.values())
            if moved:
                moves.append(
                    {"from": LEVELS[i], "kind": kind, "to": {LEVELS[j]: k for j, k in sorted(moved.items())}}
                )

    total = sum(take_real) + sum(take_syn)
    return {
        "real": dict(zip(LEVELS, take_real, strict=True)),
        "synthetic": dict(zip(LEVELS, take_syn, strict=True)),
        "moves": moves,
        "total": total,
        "short_by": per_type - total,
    }


def sample_type(
    type_name: str,
    real_pools: Pools,
    synth_pools: Pools,
    per_type: int,
    max_synth_share: float,
    rng: random.Random,
) -> tuple[list[Record], dict]:
    """Sample one type's prompts and return them with the plan that produced them."""
    real_n = {lv: len(real_pools.get(lv, [])) for lv in LEVELS}
    synth_n = {lv: len(synth_pools.get(lv, [])) for lv in LEVELS}
    plan = plan_type(real_n, synth_n, per_type, math.floor(per_type * max_synth_share))
    plan["cap_lifted"] = False
    if plan["short_by"] > 0 and max_synth_share < 1:
        plan = plan_type(real_n, synth_n, per_type, per_type) | {"cap_lifted": True}
    chosen: list[Record] = []
    for lv in LEVELS:
        chosen += pick_balanced(real_pools.get(lv, []), plan["real"][lv], rng)
        chosen += pick_balanced(synth_pools.get(lv, []), plan["synthetic"][lv], rng)
    plan["type"] = type_name
    return chosen, plan


def sample_grid(
    real: dict[str, Pools],
    synth: dict[str, Pools],
    types: list[str],
    per_type: int,
    max_synth_share: float,
    rng: random.Random,
) -> tuple[list[Record], list[dict]]:
    """Sample every type. Returns all chosen records and one plan per type for the report."""
    chosen: list[Record] = []
    plans = []
    for t in types:
        recs, plan = sample_type(t, real.get(t, {}), synth.get(t, {}), per_type, max_synth_share, rng)
        chosen += recs
        plans.append(plan)
    return chosen, plans
