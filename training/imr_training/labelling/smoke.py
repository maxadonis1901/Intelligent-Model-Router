"""Gate 2 smoke test: label a small sample with the normal API and measure the judges.

Reports the model ids, both complexity distributions, Spearman correlation and mean absolute gap,
type agreement, ten examples (the biggest disagreements first) and the full-run cost estimate at
batch prices from real token counts and the measured output sizes.
"""

from __future__ import annotations

import random
from collections import Counter, defaultdict
from statistics import mean, median

import numpy as np

from ..shared import band_for
from .costs import reply_cost
from .parse import Label, ParseError, parse_label
from .pipeline import Labeller, Prompt
from .store import append_jsonl, read_jsonl


def _interleave_levels(items: list[Prompt], rng: random.Random) -> list[Prompt]:
    """Shuffle within each level, then take one per level in turn, so a type's first picks span L1-L5."""
    by_level: dict[str, list[Prompt]] = defaultdict(list)
    for p in sorted(items, key=lambda p: p.id):
        by_level[p.level_hint].append(p)
    lanes = []
    for lv in sorted(by_level):
        lane = by_level[lv]
        rng.shuffle(lane)
        lanes.append(lane)
    out = []
    while any(lanes):
        for lane in lanes:
            if lane:
                out.append(lane.pop())
    return out


def pick_smoke(prompts: list[Prompt], n: int, seed: int) -> list[Prompt]:
    """n training prompts spread evenly over types, and within each type over levels. Grid prompts only
    when there are any: outside the grid the type and level hints are placeholders."""
    pool = [p for p in prompts if p.split == "train"] or list(prompts)
    pool = [p for p in pool if p.pool == "grid"] or pool
    by_type: dict[str, list[Prompt]] = defaultdict(list)
    for p in pool:
        by_type[p.type_hint].append(p)
    rng = random.Random(seed)
    # queues are popped from the end, so reverse each interleaved list
    queues = [_interleave_levels(by_type[t], rng)[::-1] for t in sorted(by_type)]
    out: list[Prompt] = []
    while len(out) < n and any(queues):
        for q in queues:
            if q and len(out) < n:
                out.append(q.pop())
    return out


def _rank(x: np.ndarray) -> np.ndarray:
    """Ranks starting at 1, ties get their average rank."""
    order = np.argsort(x, kind="mergesort")
    ranks = np.empty(len(x), dtype=float)
    sx = x[order]
    i = 0
    while i < len(x):
        j = i
        while j + 1 < len(x) and sx[j + 1] == sx[i]:
            j += 1
        ranks[order[i : j + 1]] = (i + j) / 2 + 1
        i = j + 1
    return ranks


def spearman(a: list[float], b: list[float]) -> float:
    if len(a) != len(b) or len(a) < 2:
        return float("nan")
    ra, rb = _rank(np.asarray(a, float)), _rank(np.asarray(b, float))
    if ra.std() == 0 or rb.std() == 0:
        return float("nan")
    return float(np.corrcoef(ra, rb)[0, 1])


def run_smoke(lab: Labeller, judge_names: list[str], n: int, seed: int) -> dict:
    """Label the sample with every judge, skipping replies already saved. Returns counts per judge."""
    chosen = pick_smoke(list(lab.prompts.values()), n, seed)
    todo = {}
    for name in judge_names:
        judge = lab.judges[name]
        done = {r["prompt_id"] for r in read_jsonl(lab.smoke_file(name)) if r.get("model") == judge.model}
        todo[name] = [p.id for p in chosen if p.id not in done]
    lab.check({name: lab.estimate_usd(name, ids, batch=False) for name, ids in todo.items() if ids})
    for name, ids in todo.items():
        judge = lab.judges[name]
        for pid in ids:
            reply = judge.label_one(pid, lab.prompts[pid].text)
            lab.claim()  # the folder is this prompt version's from the first saved reply on
            row = reply.to_row() | {"model": judge.model, "prompt_version": lab.version}
            append_jsonl(lab.smoke_file(name), row)
    return {name: len(ids) for name, ids in todo.items()}


def _parsed(row: dict, version: str) -> Label | None:
    if row.get("error"):
        return None
    try:
        return parse_label(row.get("text"), version)
    except ParseError:
        return None


def _distribution(scores: list[int]) -> dict:
    bands = Counter(band_for(s / 100) for s in scores)
    return {
        "mean": round(mean(scores), 2) if scores else None,
        "median": median(scores) if scores else None,
        "bands": {b: bands.get(b, 0) for b in ("trivial", "simple", "moderate", "hard", "expert")},
        "histogram_10": [
            sum(1 for s in scores if lo <= s < lo + 10 or (lo == 90 and s == 100)) for lo in range(0, 100, 10)
        ],
    }


MAX_BAND_SHARE = 0.45
MIN_BANDS = 4


def spread_warnings(name: str, scores: list[int]) -> list[str]:
    """Signs the judge prompt squeezes complexity: one band holding too much, or too few bands used."""
    if not scores:
        return []
    bands = Counter(band_for(s / 100) for s in scores)
    out = []
    band, n = bands.most_common(1)[0]
    if n / len(scores) > MAX_BAND_SHARE:
        out.append(f"{name}: {100 * n / len(scores):.0f}% of scores are '{band}' (over {MAX_BAND_SHARE:.0%})")
    used = sum(1 for v in bands.values() if v)
    if used < MIN_BANDS:
        out.append(f"{name}: only {used} of 5 bands used (want {MIN_BANDS} or more)")
    return out


def smoke_report(
    lab: Labeller, judge_a: str, judge_b: str, n: int, seed: int, *, full_estimate: bool = True
) -> dict:
    chosen = pick_smoke(list(lab.prompts.values()), n, seed)
    ja, jb = lab.judges[judge_a], lab.judges[judge_b]
    rows = {
        name: {r["prompt_id"]: r for r in read_jsonl(lab.smoke_file(name)) if r.get("model") == j.model}
        for name, j in ((judge_a, ja), (judge_b, jb))
    }
    pairs, failures = [], Counter()
    for p in chosen:
        ra, rb = rows[judge_a].get(p.id), rows[judge_b].get(p.id)
        la = _parsed(ra, lab.version) if ra else None
        lb = _parsed(rb, lab.version) if rb else None
        failures[judge_a] += ra is not None and la is None
        failures[judge_b] += rb is not None and lb is None
        if la and lb:
            pairs.append((p, la, lb))
    ca, cb = [a.overall for _, a, _ in pairs], [b.overall for _, _, b in pairs]
    gaps = [a - b for a, b in zip(ca, cb, strict=True)]

    ranked = sorted(pairs, key=lambda t: (-abs(t[1].overall - t[2].overall), t[0].id))
    examples = ranked[:5]
    examples += [t for t in ranked if t[1].type != t[2].type and t not in examples][:2]
    rest = [t for t in pairs if t not in examples]
    random.Random(seed).shuffle(rest)
    examples += rest[: 10 - len(examples)]

    def tokens(name):
        u = [r["usage"].get("output_tokens", 0) for r in rows[name].values() if r.get("usage")]
        return {"mean": round(mean(u), 2) if u else None, "max": max(u) if u else None}

    def cache(name):
        """How many replies read the system prompt from the cache, and mean hidden reasoning tokens."""
        u = [r["usage"] for r in rows[name].values() if r.get("usage")]
        reads = sum(bool(x.get("cache_read_input_tokens")) for x in u)
        r = [x["reasoning_tokens"] for x in u if "reasoning_tokens" in x]
        return {
            "replies_reading_cache": reads,
            "replies": len(u),
            "reasoning_tokens_mean": round(mean(r), 2) if r else None,
        }

    caching = {judge_a: cache(judge_a), judge_b: cache(judge_b)}
    cache_warnings = [
        f"{name}: no reply read the system prompt from the cache; check the request shape"
        for name, c in caching.items()
        if getattr(lab.judges[name], "caches_prefix", False)
        and c["replies"] >= 20
        and not c["replies_reading_cache"]
    ]
    report = {
        "prompt_version": lab.version,
        "models": {judge_a: ja.model, judge_b: jb.model},
        "sample": len(chosen),
        "replies": {judge_a: len(rows[judge_a]), judge_b: len(rows[judge_b])},
        "parse_failures": dict(failures),
        "both_valid": len(pairs),
        "distribution": {judge_a: _distribution(ca), judge_b: _distribution(cb)},
        "spearman": round(spearman(ca, cb), 4) if pairs else None,
        "mean_abs_gap": round(mean(abs(g) for g in gaps), 2) if gaps else None,
        "mean_gap_a_minus_b": round(mean(gaps), 2) if gaps else None,
        "type_agreement_percent": round(100 * sum(a.type == b.type for _, a, b in pairs) / len(pairs), 2)
        if pairs
        else None,
        "type_hint_match_percent": {
            judge_a: round(100 * sum(a.type == p.type_hint for p, a, _ in pairs) / len(pairs), 2)
            if pairs
            else None,
            judge_b: round(100 * sum(b.type == p.type_hint for p, _, b in pairs) / len(pairs), 2)
            if pairs
            else None,
        },
        "other_percent": {
            judge_a: round(100 * sum(a.type == "other" for _, a, _ in pairs) / len(pairs), 2)
            if pairs
            else None,
            judge_b: round(100 * sum(b.type == "other" for _, _, b in pairs) / len(pairs), 2)
            if pairs
            else None,
        },
        "spread_warnings": spread_warnings(judge_a, ca) + spread_warnings(judge_b, cb),
        "output_tokens": {judge_a: tokens(judge_a), judge_b: tokens(judge_b)},
        "caching": caching,
        "cache_warnings": cache_warnings,
        "smoke_cost_usd": {
            name: round(
                sum(reply_cost(r.get("usage"), r["model"], batch=False) for r in rows[name].values()), 4
            )
            for name in (judge_a, judge_b)
        },
        "examples": [
            {
                "id": p.id,
                "type_hint": p.type_hint,
                "text": p.text if len(p.text) <= 400 else p.text[:400] + " [...]",
                judge_a: a.line(),
                judge_b: b.line(),
                "gap": a.overall - b.overall,
            }
            | ({"reasons": {judge_a: a.reason, judge_b: b.reason}} if a.reason or b.reason else {})
            for p, a, b in examples
        ],
    }
    if full_estimate:
        ids = list(lab.order)
        per_judge = {}
        for name in (judge_a, judge_b):
            counts = lab.token_counts(name, ids)
            out, how = lab.expected_output_tokens(name)
            per_judge[name] = {
                "prompts": len(ids),
                "input_tokens": sum(counts.values()),
                "output_tokens_per_reply": round(out, 2),
                "output_basis": how,
                "usd_batch": round(lab.estimate_usd(name, ids, batch=True), 2),
            }
            if name in lab.judge_caps:
                cap = lab.judge_caps[name]
                per_judge[name] |= {
                    "cap_usd": cap,
                    "fits_cap": lab.spent(name) + per_judge[name]["usd_batch"] <= cap,
                }
        total = sum(v["usd_batch"] for v in per_judge.values())
        report["full_run_estimate"] = {
            "per_judge": per_judge,
            "total_usd_batch": round(total, 2),
            "already_spent_usd": round(lab.spent_total(), 4),
            "cap_usd": lab.cap,
            "fits_cap": lab.spent_total() + total <= lab.cap
            and all(v.get("fits_cap", True) for v in per_judge.values()),
        }
    return report
