"""Labelling commands. Run from the repo root:

    python -m imr_training.labelling status            what is labelled, in flight, failed; spend so far
    python -m imr_training.labelling estimate          what a submit would cost now (writes estimate.json)
    python -m imr_training.labelling smoke --yes       Gate 2: 100 prompts via the normal API, then a report
    python -m imr_training.labelling submit --yes      submit batches for prompts with no label and no batch
    python -m imr_training.labelling collect           download every finished batch
    python -m imr_training.labelling retry --yes       one synchronous retry for unusable batch replies
    python -m imr_training.labelling build             combine both judges into artifacts/labels/labels.jsonl

Every command can be rerun at any time; state comes from the files under artifacts/labels/.
Commands that spend money need --yes. Keys come from .env and are never printed.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

from ..shared import REPO_ROOT, dataset_config
from .costs import BudgetExceeded, budget_usd
from .judge import AmbiguousBatch, FakeJudge, TransientError
from .pipeline import LABELS_DIR, Labeller, load_prompts
from .smoke import run_smoke, smoke_report
from .store import write_json_atomic

DEFAULT_PROMPTS = [
    REPO_ROOT / "data" / "build" / "dataset.jsonl",
    REPO_ROOT / "data" / "build" / "gold.jsonl",
]
KEYS = {"claude": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY"}
PAID = {"smoke", "submit", "retry"}


def make_judges(names: list[str], fake: Path | None) -> dict:
    if fake:
        return {name: FakeJudge(name, f"fake-{'ab'[i % 2]}", fake) for i, name in enumerate(names)}
    judges = {}
    for name in names:
        if not os.environ.get(KEYS[name]):
            raise SystemExit(f"{KEYS[name]} is not set. Put it in .env (never in chat, tickets or commits).")
        if name == "claude":
            from .anthropic_judge import AnthropicJudge

            judges[name] = AnthropicJudge()
        else:
            from .openai_judge import OpenAIJudge

            judges[name] = OpenAIJudge()
    return judges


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
            "usd_batch": round(lab.estimate_usd(name, ids, batch=True), 2),
        }
    total = sum(v["usd_batch"] for v in per_judge.values())
    spent = lab.spent_total()
    return {
        "made_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "per_judge": per_judge,
        "total_usd_batch": round(total, 2),
        "spent_usd": round(spent, 4),
        "in_flight_estimate_usd": round(lab.committed(), 4),
        "cap_usd": lab.cap,
        "fits_cap": spent + lab.committed() + total <= lab.cap,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m imr_training.labelling", description=__doc__.split("\n")[0])
    ap.add_argument("command", choices=["status", "estimate", "smoke", "submit", "collect", "retry", "build"])
    ap.add_argument("--prompts", type=Path, nargs="+", default=DEFAULT_PROMPTS)
    ap.add_argument("--root", type=Path, default=LABELS_DIR)
    ap.add_argument("--judges", default="claude,openai", help="comma separated; the first is judge A")
    ap.add_argument("--fake", type=Path, help="use fake judges whose server state lives in this folder")
    ap.add_argument("--yes", action="store_true", help="allow commands that spend money")
    ap.add_argument("--n", type=int, default=100, help="smoke test size")
    ap.add_argument("--max-batches", type=int)
    args = ap.parse_args(argv)

    try:
        from dotenv import load_dotenv

        load_dotenv(REPO_ROOT / ".env", override=False)
    except ImportError:
        pass

    names = [n.strip() for n in args.judges.split(",") if n.strip()]
    unknown = [n for n in names if n not in KEYS]
    if unknown:
        ap.error(f"unknown judges {unknown}; use claude and/or openai")
    if args.command in PAID and not args.yes and not args.fake:
        ap.error(f"`{args.command}` spends money. Run it only after the gate approval, with --yes.")
    missing = [str(p) for p in args.prompts if not p.exists()]
    if missing:
        ap.error(f"prompt files not found: {missing}. Build the dataset first.")

    judges = make_judges(names, args.fake)
    lab = Labeller(args.root, judges, load_prompts(args.prompts), cap=budget_usd())
    seed = dataset_config()["seed"]
    try:
        if args.command == "status":
            out = lab.status()
        elif args.command == "estimate":
            out = estimate_report(lab, names)
            write_json_atomic(args.root / "estimate.json", out)
        elif args.command == "smoke":
            if len(names) != 2:
                ap.error("the smoke test compares two judges")
            ran = run_smoke(lab, names, args.n, seed)
            out = smoke_report(lab, names[0], names[1], args.n, seed) | {"new_calls": ran}
            write_json_atomic(args.root / "smoke" / "report.json", out)
        elif args.command == "submit":
            created = lab.submit(names, max_batches=args.max_batches)
            out = {"created": created, "status": lab.status()}
        elif args.command == "collect":
            out = lab.collect(names) | {"status": lab.status()}
        elif args.command == "retry":
            out = lab.retry(names)
        else:
            if len(names) != 2:
                ap.error("build combines two judges")
            out = lab.build(names[0], names[1])
    except BudgetExceeded as e:
        print(f"Stopped by the spend cap: {e}", file=sys.stderr)
        return 3
    except TransientError as e:
        print(
            f"Provider unavailable ({e}). Everything so far is saved; rerun the same command later.",
            file=sys.stderr,
        )
        return 4
    except AmbiguousBatch as e:
        print(f"Needs a person: {e}", file=sys.stderr)
        return 5
    print(json.dumps(out, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
