"""Labelling commands. Run from the repo root:

    python -m imr_training.labelling status            what is labelled, in flight, failed; spend so far
    python -m imr_training.labelling estimate          what a submit would cost now (writes estimate.json)
    python -m imr_training.labelling smoke --yes       Gate 2: 115 prompts via the normal API, then a report
    python -m imr_training.labelling submit --yes      submit batches for prompts with no label and no batch
    python -m imr_training.labelling collect           download every finished batch
    python -m imr_training.labelling retry --yes       one synchronous retry for unusable batch replies
    python -m imr_training.labelling build             combine both judges into labels.jsonl in the run folder
    python -m imr_training.labelling run --yes         all of it: submit, wait and collect, retry, build
    python -m imr_training.labelling finalize          flat labels into dataset/labels.jsonl, and
                                                       docs/LABEL-REPORT.md (exit 10: nothing to fit
                                                       the scale on yet)
    python -m imr_training.labelling root              print the run folder and nothing else
    python -m imr_training.labelling ping --yes        is each judge ready: one short prompt and a look at
                                                       its batch API (under a cent; works before a lock)

Every command can be rerun at any time; state comes from the files in the run folder, which is
artifacts/labels/<judge prompt version>/. The version is the one locked in project.json
(labelling.prompt_version); --prompt-version names another for fake runs and free commands only.
Each version keeps its own folder.
Commands that spend money need --yes. Keys come from .env and are never printed.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from ..shared import REPO_ROOT, dataset_config, load_env
from .costs import budget_usd, judge_budgets
from .failures import STOPS, explain
from .finalize import LABELS, REPORT, NoScale, finalize
from .judge import KEYS, make_judges
from .ping import lines, ping
from .pipeline import LABELS_DIR, Labeller, VersionMismatch, load_prompts
from .prompt import VERSIONS, NoVersionChosen, default_version
from .run import run_all
from .smoke import run_smoke, smoke_report
from .store import write_json_atomic

DEFAULT_PROMPTS = [
    REPO_ROOT / "dataset" / "questions.jsonl",
    REPO_ROOT / "dataset" / "gold.jsonl",
]
PAID = {"smoke", "submit", "retry", "run"}
PING_VERSION = "v4"  # what the readiness test sends before the bake-off has locked a version


def estimate_report(lab: Labeller, names: list[str]) -> dict:
    """What a submit would send now, at batch rates from real token counts. Saved as estimate.json."""
    plan = lab.plan(names)
    per_judge = {}
    for name, chunks in plan.items():
        ids = [pid for c in chunks for pid in c]
        tokens = lab.token_counts(name, ids)
        out_tokens, basis = lab.expected_output_tokens(name)
        per_judge[name] = {
            "model": lab.judges[name].model,
            "batches": len(chunks),
            "prompts": len(ids),
            "input_tokens": sum(tokens.values()),
            "output_tokens_per_reply": round(out_tokens, 2),
            "output_basis": basis,
            "system_prompt_tokens": lab.prefix_tokens(name),
            "system_prompt_cost": lab.prefix_factor(name)[1],
            "usd_batch": round(lab.estimate_usd(name, ids, batch=True), 2),
        }
        cap = lab.judge_caps.get(name)
        if cap is not None:
            spent_j = lab.spent(name) + lab.committed(name)
            per_judge[name] |= {"cap_usd": cap, "fits_cap": spent_j + per_judge[name]["usd_batch"] <= cap}
    total = sum(v["usd_batch"] for v in per_judge.values())
    spent = lab.spent_total()
    return {
        "made_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "per_judge": per_judge,
        "total_usd_batch": round(total, 2),
        "spent_usd": round(spent, 4),
        "in_flight_estimate_usd": round(lab.committed(), 4),
        "cap_usd": lab.cap,
        "fits_cap": spent + lab.committed() + total <= lab.cap
        and all(v.get("fits_cap", True) for v in per_judge.values()),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m imr_training.labelling", description=__doc__.split("\n")[0])
    ap.add_argument(
        "command",
        choices=[
            "status",
            "estimate",
            "smoke",
            "submit",
            "collect",
            "retry",
            "build",
            "run",
            "finalize",
            "root",
            "ping",
        ],
    )
    ap.add_argument("--prompts", type=Path, nargs="+", default=DEFAULT_PROMPTS)
    ap.add_argument(
        "--prompt-version",
        choices=VERSIONS,
        help="judge prompt version (default: labelling.prompt_version in project.json)",
    )
    ap.add_argument("--root", type=Path, help="run folder (default: artifacts/labels/<prompt version>)")
    ap.add_argument("--judges", default="claude,openai", help="comma separated; the first is judge A")
    ap.add_argument("--fake", type=Path, help="use fake judges whose server state lives in this folder")
    ap.add_argument("--yes", action="store_true", help="allow commands that spend money")
    ap.add_argument("--n", type=int, default=115, help="smoke test size (115 = one per type and level)")
    ap.add_argument("--max-batches", type=int)
    ap.add_argument("--poll", type=float, default=300, help="seconds between checks in `run`")
    args = ap.parse_args(argv)

    load_env()

    if args.command == "ping":
        if not args.yes and not args.fake:
            ap.error("`ping` sends one paid request per judge (under a cent); add --yes.")
        try:
            version = args.prompt_version or default_version()
        except NoVersionChosen:
            version = PING_VERSION
        names = [n.strip() for n in args.judges.split(",") if n.strip()]
        results = ping(make_judges(names, args.fake, version))
        print("\n".join(lines(results)))
        return next((r["code"] for r in results if not r["ok"]), 0)

    # Which prompt, and so which folder, before anything is created or sent
    try:
        version = args.prompt_version or default_version()
        if args.command in PAID and args.yes and not args.fake and version != default_version():
            raise NoVersionChosen(
                f"--prompt-version {version} is not the version locked in project.json; real labels are "
                "paid for with the locked version only (the flag is for fake runs and free commands)"
            )
    except NoVersionChosen as e:
        print(f"Not started: {e}", file=sys.stderr)
        return 8
    # a fake run keeps to its own folder: fake labels in the real one would later be read as real
    labels_dir = args.fake / "labels" if args.fake else LABELS_DIR
    root = args.root or labels_dir / version
    if args.command == "root":
        print(root)
        return 0

    names = [n.strip() for n in args.judges.split(",") if n.strip()]
    unknown = [n for n in names if n not in KEYS]
    if unknown:
        ap.error(f"unknown judges {unknown}; use claude and/or openai")
    if args.command in PAID and not args.yes and not args.fake:
        ap.error(f"`{args.command}` spends money. Run it only after the gate approval, with --yes.")
    missing = [str(p) for p in args.prompts if not p.exists()]
    if missing:
        ap.error(f"prompt files not found: {missing}. Build the dataset first.")

    judges = make_judges(names, args.fake, version)
    try:
        lab = Labeller(root, judges, load_prompts(args.prompts), cap=budget_usd(), judge_caps=judge_budgets())
    except VersionMismatch as e:
        print(f"Not started: {e}", file=sys.stderr)
        return 9
    seed = dataset_config()["seed"]
    try:
        if args.command == "status":
            out = lab.status()
        elif args.command == "estimate":
            out = estimate_report(lab, names)
            write_json_atomic(root / "estimate.json", out)
        elif args.command == "smoke":
            if len(names) != 2:
                ap.error("the smoke test compares two judges")
            ran = run_smoke(lab, names, args.n, seed)
            out = smoke_report(lab, names[0], names[1], args.n, seed) | {"new_calls": ran}
            write_json_atomic(root / "smoke" / "report.json", out)
        elif args.command == "submit":
            created = lab.submit(names, max_batches=args.max_batches)
            out = {"created": created, "status": lab.status()}
        elif args.command == "collect":
            out = lab.collect(names) | {"status": lab.status()}
        elif args.command == "retry":
            out = lab.retry(names)
        elif args.command == "run":
            if len(names) != 2:
                ap.error("run combines two judges")
            out = run_all(lab, names, args.poll, args.max_batches)
        else:
            if len(names) != 2:
                ap.error(f"{args.command} combines two judges")
            if args.command == "finalize":
                # a fake run's labels and report stay beside it: in dataset/ they would be read as real
                where = (
                    (args.fake / "labels.jsonl", args.fake / "LABEL-REPORT.md")
                    if args.fake
                    else (LABELS, REPORT)
                )
                out = finalize(lab, names[0], names[1], *where)
            else:
                out = lab.build(names[0], names[1])
    except STOPS as e:
        code, message = explain(e)
        print(message, file=sys.stderr)
        return code
    except NoScale as e:
        print(f"Not finalized: {e}", file=sys.stderr)
        return 10
    print(json.dumps(out, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
