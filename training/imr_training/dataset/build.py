"""One command rebuilds the dataset from the seed (docs/SPEC.md, Step 1).

    python -m imr_training.dataset.build            # fetch what is missing, then build
    python -m imr_training.dataset.build --offline  # build only from data/raw

Steps: fetch (cached per source) -> clean -> dedupe the whole pool -> sample the grid (23 types x
1,280, machine-written public rows within the 30% cap) -> add the 560 real short follow-ups ->
split -> gold from the leftovers -> add the pools named in project.json (`dataset.pools`) -> write
dataset/ (tracked in git) and the Gate 1 report. Every random choice comes from the seed in
project.json, so a second run gives byte-identical files.

An added pool (short asks, prompts from coding-agent sessions) sits outside the grid. It is picked
and split with random numbers of its own and loses every duplicate to an earlier row, so adding a
pool never changes a row that was there before.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from ..labelling.store import write_jsonl_atomic
from ..shared import REPO_ROOT, dataset_config, grid_types
from . import agent_sources as agents
from . import hub
from .clean import clean
from .dedupe import dedupe
from .fetch import RAW_DIR, fetch_all, is_done, load
from .record import LEVELS, REPUBLISH, Record
from .sampler import pick_balanced, sample_grid
from .sources import CARDS_READ_AGAIN, CHECKED, EXCLUDED, SOURCES
from .split import select_gold, split, write_gold_files

DATASET_DIR = REPO_ROOT / "dataset"
SUMMARY = REPO_ROOT / "data" / "build" / "summary.json"
GOLD_DIR = REPO_ROOT / "gold"
SOURCES_MD = REPO_ROOT / "data" / "SOURCES.md"
REPORT_MD = REPO_ROOT / "docs" / "DATASET-REPORT.md"
PUBLIC_FIELDS = (
    "id",
    "text",
    "type_hint",
    "level_hint",
    "source",
    "source_id",
    "source_url",
    "licence",
    "attribution",
    "synthetic",
    "followup",
    "pool",
    "split",
)
CORE = ("grid", "followup")  # what the dataset held before any pool was added
POOL_TITLES = {"followup": "follow-ups", "short_ask": "short asks", "coding_agent": "coding-agent prompts"}


def _republish(flag) -> str:
    if isinstance(flag, str):
        return flag
    return REPUBLISH[0] if flag else REPUBLISH[1]


def load_pool(root: Path = RAW_DIR) -> tuple[list[Record], dict]:
    """Every fetched candidate, in registry order then id order, with registry flags applied."""
    pool, missing = [], {}
    for src in SOURCES:
        if not src.use:
            continue
        if not is_done(src, root):
            missing[src.key] = "not fetched"
            continue
        recs = sorted(load(src, root), key=lambda r: r.id)
        for r in recs:
            r.extra["republish"] = _republish(src.republish)
            if src.llm_written:  # `synthetic` means "machine-written upstream" (owner, 2026-11-27)
                r.extra["llm_written"] = True
                r.synthetic = True
            if src.real_user:
                r.extra["real_user"] = True
            if src.pool != "grid":
                r.extra["pool"] = src.pool
            if src.scan_secrets:
                r.extra["scan_secrets"] = True
        pool += recs
    return pool, missing


def clean_pool(pool: list[Record]) -> tuple[list[Record], dict]:
    kept, dropped = [], defaultdict(Counter)
    for r in pool:
        text, reason = clean(
            r.text,
            real_user=bool(r.extra.get("real_user")),
            any_language=bool(r.extra.get("any_language")),
            secrets=bool(r.extra.get("scan_secrets")),
        )
        if text is None:
            dropped[r.source][reason] += 1
            continue
        r.text = text
        kept.append(r)
    return kept, {k: dict(v) for k, v in sorted(dropped.items())}


def pool_of(r: Record) -> str:
    """The part of the dataset a record belongs to: grid, followup, or the added pool its fetcher named."""
    return r.extra.get("pool") or ("followup" if r.extra.get("followup") else "grid")


def stratum_of(r: Record) -> str:
    """What an added pool is spread evenly over (an intent, a length band); its source when none is named."""
    return r.extra.get("stratum") or r.source


def drop_reused(records: list[Record]) -> tuple[list[Record], int]:
    """Drop an added-pool row whose upstream row a grid source already uses, so one CLINC150 utterance is
    not both a classification exercise and a short ask."""
    used = {(r.source_url, r.source_id) for r in records if pool_of(r) in CORE and r.source_url}
    kept = [r for r in records if pool_of(r) in CORE or (r.source_url, r.source_id) not in used]
    return kept, len(records) - len(kept)


def dedupe_pool(records: list[Record], pools: tuple[str, ...] = ()) -> tuple[list[Record], dict]:
    """Human-written real prompts first, so a duplicate keeps the better-provenance copy. Added pools
    come after everything else, in the order given, so they can only lose a duplicate, never win one."""
    rank = dict.fromkeys(CORE, 0) | {name: n for n, name in enumerate(pools, start=1)}
    order = sorted(
        range(len(records)),
        key=lambda i: (
            rank.get(pool_of(records[i]), len(rank)),
            records[i].synthetic,
            bool(records[i].extra.get("llm_written")),
            i,
        ),
    )
    ordered = [records[i] for i in order]
    keep, stats = dedupe([r.text for r in ordered])
    return [ordered[i] for i in keep], stats


def pools_of(records: list[Record]) -> tuple[dict, dict]:
    real: dict[str, dict[str, list[Record]]] = defaultdict(lambda: defaultdict(list))
    synth: dict[str, dict[str, list[Record]]] = defaultdict(lambda: defaultdict(list))
    for r in records:
        (synth if r.synthetic else real)[r.type_hint][r.level_hint].append(r)
    return real, synth


def attribution(r: Record, names: dict[str, str]) -> str:
    """Who to credit for a row. Stack Exchange (CC BY-SA) names the author and links the question."""
    x = r.extra
    if x.get("site"):
        who = x.get("author") or "anonymous"
        link = f" ({x['author_url']})" if x.get("author_url") else ""
        lic = x.get("content_licence") or "CC BY-SA"
        return f"Question by {who}{link} on {x['site']}, {lic}: {r.source_url}"
    return f"{names.get(r.source, r.source)}, {r.licence}: {r.source_url}"


def public_row(r: Record, names: dict[str, str]) -> dict:
    row = r.to_row(with_extra=False)
    row["attribution"] = attribution(r, names)
    row["followup"] = is_followup(r)
    row["pool"] = pool_of(r)
    return {k: row[k] for k in PUBLIC_FIELDS}


def is_followup(r: Record) -> bool:
    return bool(r.extra.get("followup"))


def in_grid(r: Record) -> bool:
    return pool_of(r) == "grid"


def grid_and_pools(dataset: list[Record], types: list[str]) -> tuple[dict, dict]:
    """The dataset as the reports show it: grid rows per type, then the rows of each pool that has any.
    A pool's type hint is a placeholder, so its rows are never counted under a grid type."""
    by_pool: dict[str, list[Record]] = defaultdict(list)
    for r in dataset:
        by_pool[pool_of(r)].append(r)
    grid = {t: [r for r in by_pool["grid"] if r.type_hint == t] for t in types}
    return grid, {title: by_pool[name] for name, title in POOL_TITLES.items() if by_pool[name]}


def add_pools(unique: list[Record], cfg: dict, holdouts: dict[str, int]) -> tuple[list[Record], dict]:
    """The rows of every pool in `dataset.pools`, each spread over its strata and split on its own."""
    seed, rows, counts = cfg["seed"], [], Counter()
    for name, want in cfg.get("pools", {}).items():
        candidates = sorted((r for r in unique if pool_of(r) == name), key=lambda r: r.id)
        if len(candidates) < want:
            raise RuntimeError(f"only {len(candidates)} {name} prompts survived cleaning, need {want}")
        part = pick_balanced(candidates, want, random.Random(f"{seed}:{name}"), key=stratum_of)
        share = {h: want * n // cfg["total"] for h, n in holdouts.items()}
        counts.update(split(part, share, random.Random(f"{seed}:{name}:split")))
        rows += part
    return rows, dict(counts)


def build(*, offline: bool = False, out_dir: Path = DATASET_DIR, write_docs: bool = True) -> dict:
    cfg = dataset_config()
    seed = cfg["seed"]
    types = grid_types()
    fetch_info = {} if offline else fetch_all()

    pool, missing = load_pool()
    rng = random.Random(seed)
    fetched = Counter(r.source for r in pool)

    cleaned, dropped = clean_pool(pool)
    cleaned, reused = drop_reused(cleaned)
    unique, dup_stats = dedupe_pool(cleaned, tuple(cfg.get("pools", {})))
    followups = sorted((r for r in unique if is_followup(r)), key=lambda r: r.id)
    grid_pool = [r for r in unique if in_grid(r) and r.type_hint in types]

    real, synth = pools_of(grid_pool)
    for t in types:  # deterministic pool order whatever the dict history
        for pools in (real[t], synth[t]):
            for lv in pools:
                pools[lv].sort(key=lambda r: r.id)
    chosen, plans = sample_grid(real, synth, types, cfg["per_type"], cfg["synthetic_max_share_per_type"], rng)
    want_followups = cfg["short_followups"]
    if len(followups) < want_followups:
        raise RuntimeError(f"only {len(followups)} short follow-ups survived cleaning, need {want_followups}")
    dataset = chosen + pick_balanced(followups, want_followups, random.Random(f"{seed}:followups"))
    short = {p["type"]: p["short_by"] for p in plans if p["short_by"]}
    if short:
        raise RuntimeError(f"the grid is short: {short}")

    # every part gives validation and test the same share as the whole dataset does
    holdouts = {h: cfg["splits"][h] for h in ("validation", "test")}
    split_counts = Counter(
        split(dataset, {h: len(dataset) * n // cfg["total"] for h, n in holdouts.items()}, rng)
    )

    used = {r.id for r in dataset}
    left_real, left_synth = pools_of([r for r in grid_pool if r.id not in used])
    gold, gold_plans = select_gold(
        left_real, left_synth, types, cfg["gold_per_type"], cfg["synthetic_max_share_per_type"], rng
    )

    # Added pools come last and draw nothing from `rng`: the rows above are the same with or without them
    added, added_counts = add_pools(unique, cfg, holdouts)
    dataset += added
    split_counts = dict(split_counts + Counter(added_counts))
    if len(dataset) != cfg["total"] or split_counts != cfg["splits"]:
        raise RuntimeError(
            f"dataset has {len(dataset)} rows split {split_counts}; "
            f"project.json asks for {cfg['total']} split {cfg['splits']}"
        )

    dataset.sort(
        key=lambda r: ({"train": 0, "validation": 1, "test": 2}[r.split], r.type_hint, r.level_hint, r.id)
    )
    gold.sort(key=lambda r: (r.type_hint, r.level_hint, r.id))
    names = {src.key: src.name for src in SOURCES}
    out_dir.mkdir(parents=True, exist_ok=True)
    write_jsonl_atomic(out_dir / "questions.jsonl", [public_row(r, names) for r in dataset])
    write_jsonl_atomic(out_dir / "gold.jsonl", [public_row(r, names) for r in gold])
    write_gold_files(gold, GOLD_DIR if write_docs else out_dir / "gold-sheet")

    digest = {
        name: hashlib.sha256((out_dir / name).read_bytes()).hexdigest()
        for name in ("questions.jsonl", "gold.jsonl")
    }
    summary = {
        "seed": seed,
        "total": len(dataset),
        "gold": len(gold),
        "splits": split_counts,
        "pools": {name: n for name, n in Counter(pool_of(r) for r in dataset).most_common()},
        "reused_upstream_rows": reused,
        "fetched": dict(sorted(fetched.items())),
        "fetch_errors": {k: v["error"] for k, v in fetch_info.items() if "error" in v},
        "missing": missing,
        "dropped_in_cleaning": dropped,
        "duplicates": dup_stats,
        "plans": plans,
        "gold_plans": gold_plans,
        "sha256": digest,
    }
    (out_dir / "README.md").write_text(readme_markdown(dataset, gold, summary), encoding="utf-8")
    if write_docs:
        SUMMARY.parent.mkdir(parents=True, exist_ok=True)
        SUMMARY.write_text(json.dumps(summary, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        write_sources_md(Counter(r.source for r in dataset + gold), Counter(r.source_url for r in dataset))
        REPORT_MD.write_text(
            report_markdown(dataset, gold, summary, random.Random(f"{seed}:report")), encoding="utf-8"
        )
    return summary


# ---------------------------------------------------------------- dataset/README.md


def readme_markdown(dataset: list[Record], gold: list[Record], s: dict) -> str:
    grid, pools = grid_and_pools(dataset, grid_types())
    by_key = {src.key: src for src in SOURCES}
    n_syn = sum(r.synthetic for r in dataset)
    out = [
        "# The prompts",
        "",
        "Written by `python -m imr_training.dataset.build` from the seed in `project.json`; "
        "do not edit by hand.",
        "",
        f"- `questions.jsonl`: {s['total']} prompts (train {s['splits'].get('train', 0)}, validation "
        f"{s['splits'].get('validation', 0)}, test {s['splits'].get('test', 0)}), one JSON object per line.",
        f"- `gold.jsonl`: {s['gold']} held-out prompts for human labelling. No model trains on them.",
        "- `labels.jsonl` (after labelling): both judges' raw answers and the final flattened complexity "
        "(`docs/LABEL-REPORT.md`).",
        "",
        "Every prompt was written by a person, except "
        f"{n_syn} ({_pct(n_syn, len(dataset))}) marked `synthetic: true`, which public datasets",
        "generated with a language model. No prompt was written for this project.",
        "`followup: true` marks the real short follow-up messages taken from later turns of chats.",
        "`pool` says which part of the dataset a row belongs to: `grid` (the types below, every level),",
        "`followup`, `short_ask` (one-line asks to an assistant) or `coding_agent` (prompts typed in",
        "coding-agent sessions). Outside the grid, `type_hint` and `level_hint` are placeholders.",
        "",
        "Fields: " + ", ".join(f"`{f}`" for f in PUBLIC_FIELDS) + ".",
        "`type_hint` and `level_hint` come from the source and only steer sampling; the labels",
        "come from two LLM judges.",
        "",
        "## Licences and attribution",
        "",
        "Each row carries its source's licence and an `attribution` line. Stack Exchange rows are",
        "CC BY-SA (version per post) and name the author and the question URL; any copy must keep",
        "that and share alike. Full source list with licences: `data/SOURCES.md`.",
        "",
        "| Licence | Prompts |",
        "|---|---:|",
    ]
    out += [f"| {k} | {v} |" for k, v in Counter(r.licence for r in dataset + gold).most_common()]
    out += ["", "## Prompts per type", "", "| Type | " + " | ".join(LEVELS) + " | Total |"]
    out.append("|---|" + "---:|" * (len(LEVELS) + 1))
    for t, rows in grid.items():
        cells = Counter(r.level_hint for r in rows)
        out.append(f"| {t} | " + " | ".join(str(cells.get(lv, 0)) for lv in LEVELS) + f" | {len(rows)} |")
    out += [f"| {title} | | | | | | {len(rows)} |" for title, rows in pools.items()]
    out += ["", "## Prompts per source", "", "| Source | Prompts | Licence |", "|---|---:|---|"]
    for key, n in Counter(r.source for r in dataset).most_common():
        out.append(f"| {key} | {n} | {by_key[key].licence if key in by_key else ''} |")
    out += ["", f"sha256 of questions.jsonl: `{s['sha256']['questions.jsonl']}`"]
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- data/SOURCES.md


def sources_markdown(used: Counter | None = None, used_by_url: Counter | None = None) -> str:
    """The sources page. After a build it also counts the rows used: `used` per source in dataset and
    gold, `used_by_url` per upstream repo for the sources that read several."""
    lines = [
        "# Data sources",
        "",
        "Generated from the registry in `training/imr_training/dataset/sources.py`",
        f"(`python -m imr_training.dataset.build` rewrites it). Licences checked on {CHECKED} unless a row",
        f"names a later day. Every Hub dataset card was read again on {CARDS_READ_AGAIN}; none had changed.",
        "",
        '"Prompts may be republished" means the prompt text can ship in the published dataset with',
        'attribution. "Recipe only" means the published dataset carries only the row id and the',
        "script that rebuilds the prompt from the original source.",
        "",
        "Stack Exchange rows also carry the question id, its URL and the author's display name and",
        "profile URL, as CC BY-SA requires. Rows written by a language model upstream are marked",
        "`synthetic`. No prompt is written for this project.",
        "",
        "## Sources",
        "",
        "| Source | Types | Licence | Checked | Republish | Rows used | Notes |",
        "|---|---|---|---|---|---:|---|",
    ]
    for s in SOURCES:
        if not s.use:
            continue
        notes = s.notes + (" Written by a language model." if s.llm_written else "")
        notes += " Real user prompts: stricter cleaning." if s.real_user else ""
        n = "-" if used is None else str(used.get(s.key, 0))
        types = ", ".join(s.types) if s.types else "by site"
        lines.append(
            f"| [{s.name}]({s.url}) | {types} | {s.licence} | {s.checked} | {_republish(s.republish)} | {n}"
            f" | {notes.strip()} |"
        )
    lines += _agent_exports(used_by_url)
    lines += ["", "## Excluded sources", "", "| Source | Why |", "|---|---|"]
    lines += [f"| {name} | {why} |" for name, why in EXCLUDED]
    return "\n".join(lines) + "\n"


def _agent_exports(used_by_url: Counter | None) -> list[str]:
    """Where the coding-agent prompts come from: every export at its commit, then the ones left out."""
    lines = [
        "",
        "## Coding-agent session exports",
        "",
        "Each is one person's own sessions, exported with DataClaw and published by them under MIT.",
        f"At most {agents.PER_SESSION} prompts come from one session, {agents.PER_PROJECT} from one project "
        f"and {agents.PER_OWNER} from one owner.",
        "",
        "| Export | Commit | Rows used | Files read |",
        "|---|---|---:|---|",
    ]
    for e in agents.EXPORTS:
        n = "-" if used_by_url is None else str(used_by_url.get(hub.repo_url(e.repo), 0))
        read = [f"`{name}`" for name in e.files]
        read += [f"`{folder}/*.jsonl` (one file in {e.every})" for folder in e.folders]
        link = f"[{e.repo}]({hub.repo_url(e.repo)}/tree/{e.revision})"
        lines.append(f"| {link} | `{e.revision[:12]}` | {n} | {', '.join(read)} |")
    lines += ["", "Left out:", "", "| Export | Why |", "|---|---|"]
    lines += [f"| {repo} | {why} |" for repo, why in agents.NOT_USED.items()]
    return lines


def write_sources_md(used: Counter | None = None, used_by_url: Counter | None = None) -> None:
    SOURCES_MD.write_text(sources_markdown(used, used_by_url), encoding="utf-8")


# ---------------------------------------------------------------- docs/DATASET-REPORT.md (Gate 1)


def _pct(a: int, b: int) -> str:
    return f"{100 * a / b:.1f}%" if b else "-"


def report_markdown(dataset: list[Record], gold: list[Record], s: dict, rng: random.Random) -> str:
    grid, pools = grid_and_pools(dataset, grid_types())
    parts = grid | {f"({title})": rows for title, rows in pools.items()}  # grid types first, then pools
    by_key = {src.key: src for src in SOURCES}
    out = [
        "# Dataset report (Gate 1)",
        "",
        "Generated by `python -m imr_training.dataset.build`. Every number below comes from that run.",
        "",
        f"- Seed: {s['seed']}",
        f"- Prompts: {s['total']} (train {s['splits'].get('train', 0)}, validation "
        f"{s['splits'].get('validation', 0)}, test {s['splits'].get('test', 0)})",
        f"- Gold: {s['gold']}",
        f"- Duplicates removed: {s['duplicates']['exact']} exact, {s['duplicates']['near']} near",
        f"- questions.jsonl sha256: `{s['sha256']['questions.jsonl']}`",
        "",
        "## Grid (prompts per type and level), then the pools beside it",
        "",
        "| Type | " + " | ".join(LEVELS) + " | Total | Synthetic (machine-written upstream) |",
        "|---|" + "---:|" * (len(LEVELS) + 2),
    ]
    for t, rows in parts.items():
        cells = Counter(r.level_hint for r in rows)
        syn = sum(r.synthetic for r in rows)
        out.append(
            f"| {t} | "
            + " | ".join(str(cells.get(lv, 0)) for lv in LEVELS)
            + f" | {len(rows)} | {_pct(syn, len(rows))} |"
        )

    out += ["", "## Redistributed cells", ""]
    moved = False
    for p in s["plans"]:
        for m in p["moves"]:
            moved = True
            to = ", ".join(f"{lv} +{k}" for lv, k in m["to"].items())
            out.append(f"- {p['type']}: {m['from']} was short; filled with {m['kind']} prompts from {to}.")
        if p.get("cap_lifted"):
            moved = True
            out.append(
                f"- {p['type']}: too few human-written prompts, so its 30% cap on synthetic rows was lifted."
            )
        if p["short_by"]:
            out.append(f"- {p['type']}: still short by {p['short_by']} after redistribution.")
    if not moved:
        out.append("- None.")

    out += [
        "",
        "## Counts per source",
        "",
        "| Source | Candidates fetched | In dataset | In gold | Licence | Republish |",
        "|---|---:|---:|---:|---|---|",
    ]
    in_ds, in_gold = Counter(r.source for r in dataset), Counter(r.source for r in gold)
    for key in sorted(set(s["fetched"]) | set(in_ds), key=lambda k: -in_ds.get(k, 0)):
        src = by_key.get(key)
        licence = src.licence if src else "MIT (written for this project)"
        rep = _republish(src.republish) if src else REPUBLISH[0]
        out.append(
            f"| {key} | {s['fetched'].get(key, 0)} | {in_ds.get(key, 0)} | {in_gold.get(key, 0)}"
            f" | {licence} | {rep} |"
        )

    out += ["", "## Licences", "", "| Licence | Prompts |", "|---|---:|"]
    lic = Counter(r.licence for r in dataset)
    out += [f"| {k} | {v} |" for k, v in lic.most_common()]

    out += [
        "",
        "## Prompt length (characters)",
        "",
        "| Type | min | median | p90 | max |",
        "|---|---:|---:|---:|---:|",
    ]
    for t, rows in parts.items():
        lens = sorted(len(r.text) for r in rows)
        if lens:
            p90 = lens[int(0.9 * (len(lens) - 1))]
            out.append(f"| {t} | {lens[0]} | {int(statistics.median(lens))} | {p90} | {lens[-1]} |")

    out += ["", "## Cleaning", ""]
    dropped = Counter()
    for reasons in s["dropped_in_cleaning"].values():
        dropped.update(reasons)
    out += [f"- Dropped for {k}: {v}" for k, v in dropped.most_common()] or ["- Nothing dropped."]
    if s["fetch_errors"] or s["missing"]:
        out += ["", "## Sources that did not load", ""]
        out += [f"- {k}: {v}" for k, v in sorted(s["fetch_errors"].items())]
        out += [f"- {k}: {v}" for k, v in sorted(s["missing"].items()) if k not in s["fetch_errors"]]

    out += [
        "",
        "## Three random samples per type and pool",
        "",
        "Long prompts are cut at 400 characters here.",
    ]
    for t, rows in parts.items():
        out += ["", f"### {t}", ""]
        for r in rng.sample(rows, min(3, len(rows))):
            text = r.text if len(r.text) <= 400 else r.text[:400] + " [...]"
            quoted = "\n".join("> " + ln for ln in text.splitlines())
            out += [f"{r.level_hint}, {r.source}:", "", quoted, ""]
    return "\n".join(out).rstrip() + "\n"


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Rebuild the dataset from the seed.")
    ap.add_argument("--offline", action="store_true", help="do not fetch; build from data/raw only")
    ap.add_argument(
        "--sources-only", action="store_true", help="only rewrite data/SOURCES.md from the registry"
    )
    args = ap.parse_args(argv)
    if args.sources_only:
        write_sources_md()
        return
    s = build(offline=args.offline)
    print(json.dumps({k: s[k] for k in ("total", "gold", "splits", "duplicates", "sha256")}, indent=1))


if __name__ == "__main__":
    main()
