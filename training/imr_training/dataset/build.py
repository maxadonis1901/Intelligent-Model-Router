"""One command rebuilds the dataset from the seed (docs/SPEC.md, Step 1).

    python -m imr_training.dataset.build            # fetch what is missing, then build
    python -m imr_training.dataset.build --offline  # build only from data/raw

Steps: fetch (cached per source) -> clean -> dedupe the whole pool -> sample the grid (14 types x
2100, templates for frontend within the 30% cap) -> add the 600 short agent prompts -> split ->
gold from the leftovers -> write files and the Gate 1 report. Every random choice comes from the
seed in project.json, so a second run gives byte-identical files.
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
from . import short_agent, templates
from .clean import clean
from .dedupe import dedupe
from .fetch import RAW_DIR, fetch_all, is_done, load
from .record import LEVELS, REPUBLISH, Record
from .sampler import sample_grid
from .sources import CHECKED, EXCLUDED, GENERATED, SOURCES
from .split import select_gold, split, write_gold_files

BUILD_DIR = REPO_ROOT / "data" / "build"
GOLD_DIR = REPO_ROOT / "gold"
SOURCES_MD = REPO_ROOT / "data" / "SOURCES.md"
REPORT_MD = REPO_ROOT / "docs" / "DATASET-REPORT.md"
TEMPLATE_POOL = 450  # template candidates per frontend level; the cap (630 per type) limits use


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
            if src.llm_written:
                r.extra["llm_written"] = True
            if src.real_user:
                r.extra["real_user"] = True
        pool += recs
    return pool, missing


def clean_pool(pool: list[Record]) -> tuple[list[Record], dict]:
    kept, dropped = [], defaultdict(Counter)
    for r in pool:
        text, reason = clean(r.text, real_user=bool(r.extra.get("real_user")))
        if text is None:
            dropped[r.source][reason] += 1
            continue
        r.text = text
        kept.append(r)
    return kept, {k: dict(v) for k, v in sorted(dropped.items())}


def dedupe_pool(records: list[Record]) -> tuple[list[Record], dict]:
    """Human-written real prompts first, so a duplicate keeps the better-provenance copy."""
    order = sorted(
        range(len(records)),
        key=lambda i: (records[i].synthetic, bool(records[i].extra.get("llm_written")), i),
    )
    ordered = [records[i] for i in order]
    exempt = [i for i, r in enumerate(ordered) if r.source == short_agent.SOURCE]
    keep, stats = dedupe([r.text for r in ordered], exempt=exempt)
    return [ordered[i] for i in keep], stats


def pools_of(records: list[Record]) -> tuple[dict, dict]:
    real: dict[str, dict[str, list[Record]]] = defaultdict(lambda: defaultdict(list))
    synth: dict[str, dict[str, list[Record]]] = defaultdict(lambda: defaultdict(list))
    for r in records:
        (synth if r.synthetic else real)[r.type_hint][r.level_hint].append(r)
    return real, synth


def build(*, offline: bool = False, out_dir: Path = BUILD_DIR, write_docs: bool = True) -> dict:
    cfg = dataset_config()
    seed = cfg["seed"]
    types = grid_types()
    fetch_info = {} if offline else fetch_all()

    pool, missing = load_pool()
    rng = random.Random(seed)
    generated = []
    for lv in LEVELS:
        generated += templates.generate(
            "frontend_ui", lv, TEMPLATE_POOL, random.Random(f"{seed}:templates:{lv}")
        )
    shorts = short_agent.generate(cfg["short_agent_prompts"], random.Random(f"{seed}:short-agent"))
    candidates = pool + generated + shorts
    fetched = Counter(r.source for r in candidates)

    cleaned, dropped = clean_pool(candidates)
    unique, dup_stats = dedupe_pool(cleaned)
    shorts_kept = [r for r in unique if r.source == short_agent.SOURCE]
    grid_pool = [r for r in unique if r.source != short_agent.SOURCE and r.type_hint in types]

    real, synth = pools_of(grid_pool)
    for t in types:  # deterministic pool order whatever the dict history
        for pools in (real[t], synth[t]):
            for lv in pools:
                pools[lv].sort(key=lambda r: r.id)
    chosen, plans = sample_grid(real, synth, types, cfg["per_type"], cfg["synthetic_max_share_per_type"], rng)
    if len(shorts_kept) < cfg["short_agent_prompts"]:
        raise RuntimeError(f"only {len(shorts_kept)} short agent prompts survived cleaning")
    dataset = chosen + shorts_kept[: cfg["short_agent_prompts"]]

    sizes = cfg["splits"]
    split_counts = split(dataset, {"validation": sizes["validation"], "test": sizes["test"]}, rng)

    used = {r.id for r in dataset}
    left_real, left_synth = pools_of([r for r in grid_pool if r.id not in used])
    gold, gold_plans = select_gold(
        left_real, left_synth, types, cfg["gold_per_type"], cfg["synthetic_max_share_per_type"], rng
    )

    dataset.sort(
        key=lambda r: ({"train": 0, "validation": 1, "test": 2}[r.split], r.type_hint, r.level_hint, r.id)
    )
    gold.sort(key=lambda r: (r.type_hint, r.level_hint, r.id))
    out_dir.mkdir(parents=True, exist_ok=True)
    write_jsonl_atomic(out_dir / "dataset.jsonl", [r.to_row() for r in dataset])
    write_jsonl_atomic(out_dir / "gold.jsonl", [r.to_row() for r in gold])
    for name in ("train", "validation", "test"):
        write_jsonl_atomic(
            out_dir / f"{name}.jsonl", [r.to_row(with_extra=False) for r in dataset if r.split == name]
        )
    write_gold_files(gold, GOLD_DIR if write_docs else out_dir / "gold")

    digest = {
        name: hashlib.sha256((out_dir / name).read_bytes()).hexdigest()
        for name in ("dataset.jsonl", "gold.jsonl", "train.jsonl", "validation.jsonl", "test.jsonl")
    }
    summary = {
        "seed": seed,
        "total": len(dataset),
        "gold": len(gold),
        "splits": split_counts,
        "fetched": dict(sorted(fetched.items())),
        "fetch_errors": {k: v["error"] for k, v in fetch_info.items() if "error" in v},
        "missing": missing,
        "dropped_in_cleaning": dropped,
        "duplicates": dup_stats,
        "plans": plans,
        "gold_plans": gold_plans,
        "sha256": digest,
    }
    (out_dir / "summary.json").write_text(
        json.dumps(summary, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    if write_docs:
        write_sources_md(Counter(r.source for r in dataset + gold))
        REPORT_MD.write_text(
            report_markdown(dataset, gold, summary, random.Random(f"{seed}:report")), encoding="utf-8"
        )
    return summary


# ---------------------------------------------------------------- data/SOURCES.md


def sources_markdown(used: Counter | None = None) -> str:
    """The sources page. `used` (rows per source in dataset and gold) adds a count column after a build."""
    lines = [
        "# Data sources",
        "",
        "Generated from the registry in `training/imr_training/dataset/sources.py`",
        f"(`python -m imr_training.dataset.build` rewrites it). Licences checked on {CHECKED}.",
        "",
        '"Prompts may be republished" means the prompt text can ship in the published dataset with',
        'attribution. "Recipe only" means the published dataset carries only the row id and the',
        "script that rebuilds the prompt from the original source.",
        "",
        "Stack Exchange rows also carry the question id, its URL and the author's display name and",
        "profile URL, as CC BY-SA requires. Rows written by a language model are marked `llm_written`.",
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
            f"| [{s.name}]({s.url}) | {types} | {s.licence} | {CHECKED} | {_republish(s.republish)} | {n}"
            f" | {notes.strip()} |"
        )
    for key, name, licence, notes in GENERATED:
        n = "-" if used is None else str(used.get(key, 0))
        lines.append(
            f"| {name} (`{key}`) | generated | {licence} | {CHECKED} | {REPUBLISH[0]} | {n} | {notes} |"
        )
    lines += ["", "## Excluded sources", "", "| Source | Why |", "|---|---|"]
    lines += [f"| {name} | {why} |" for name, why in EXCLUDED]
    return "\n".join(lines) + "\n"


def write_sources_md(used: Counter | None = None) -> None:
    SOURCES_MD.write_text(sources_markdown(used), encoding="utf-8")


# ---------------------------------------------------------------- docs/DATASET-REPORT.md (Gate 1)


def _pct(a: int, b: int) -> str:
    return f"{100 * a / b:.1f}%" if b else "-"


def report_markdown(dataset: list[Record], gold: list[Record], s: dict, rng: random.Random) -> str:
    types = grid_types()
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
        f"- dataset.jsonl sha256: `{s['sha256']['dataset.jsonl']}`",
        "",
        "## Grid (prompts per type and level)",
        "",
        "| Type | " + " | ".join(LEVELS) + " | Total | Synthetic | LLM-written | Recipe only |",
        "|---|" + "---:|" * (len(LEVELS) + 4),
    ]
    for t in types + ["(short agent)"]:
        if t == "(short agent)":
            rows = [r for r in dataset if r.source == short_agent.SOURCE]
        else:
            rows = [r for r in dataset if r.type_hint == t and r.source != short_agent.SOURCE]
        cells = Counter(r.level_hint for r in rows)
        syn = sum(r.synthetic for r in rows)
        llm = sum(bool(r.extra.get("llm_written")) for r in rows)
        recipe = sum(r.extra.get("republish") == REPUBLISH[1] for r in rows)
        out.append(
            f"| {t} | "
            + " | ".join(str(cells.get(lv, 0)) for lv in LEVELS)
            + f" | {len(rows)} | {_pct(syn, len(rows))} | {_pct(llm, len(rows))}"
            + f" | {_pct(recipe, len(rows))} |"
        )

    out += ["", "## Redistributed cells", ""]
    moved = False
    for p in s["plans"]:
        for m in p["moves"]:
            moved = True
            to = ", ".join(f"{lv} +{k}" for lv, k in m["to"].items())
            out.append(f"- {p['type']}: {m['from']} was short; filled with {m['kind']} prompts from {to}.")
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
    for t in types:
        lens = sorted(len(r.text) for r in dataset if r.type_hint == t)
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
        "## Three random samples per type",
        "",
        "Drawn only from rows whose prompts may be republished. Long prompts are cut at 400 characters here.",
    ]
    for t in types + ["agent_tool_use (short agent)"]:
        rows = [r for r in dataset if r.extra.get("republish") == REPUBLISH[0]]
        rows = (
            [r for r in rows if r.source == short_agent.SOURCE]
            if t.endswith("(short agent)")
            else [r for r in rows if r.type_hint == t and r.source != short_agent.SOURCE]
        )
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
    short = {p["type"]: p["short_by"] for p in s["plans"] if p["short_by"]}
    if short or s["total"] != dataset_config()["total"]:
        print("SHORT:", short)


if __name__ == "__main__":
    main()
