"""Labelling commands. Run from the repo root:

    python -m imr_training.labelling status            what is labelled, in flight, failed; spend so far
    python -m imr_training.labelling estimate          what a submit would cost now (writes estimate.json)
    python -m imr_training.labelling smoke --yes       Gate 2: 115 prompts via the normal API, then a report
    python -m imr_training.labelling submit --yes      submit batches for prompts with no label and no batch
    python -m imr_training.labelling collect           download every finished batch
    python -m imr_training.labelling retry --yes       one synchronous retry for unusable batch replies
    python -m imr_training.labelling build             combine both judges into labels.jsonl in the run folder
    python -m imr_training.labelling run --yes         all of it: submit, wait and collect, retry, build
    python -m imr_training.labelling finalize          dataset/labels.jsonl and docs/LABEL-REPORT.md
    python -m imr_training.labelling root              print the run folder and nothing else

Every command can be rerun at any time; state comes from the files in the run folder, which is
artifacts/labels/<judge prompt version>/. The version is the one locked in project.json
(labelling.prompt_version) unless --prompt-version names another; each version keeps its own folder.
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
from .costs import BudgetExceeded, budget_usd, judge_budgets
from .finalize import finalize
from .judge import AmbiguousBatch, FakeJudge, OutOfCredits, TransientError
from .pipeline import LABELS_DIR, BatchesRejected, Labeller, VersionMismatch, load_prompts
from .prompt import VERSIONS, NoVersionChosen, default_version
from .smoke import run_smoke, smoke_report
from .store import write_json_atomic

DEFAULT_PROMPTS = [
    REPO_ROOT / "dataset" / "questions.jsonl",
    REPO_ROOT / "dataset" / "gold.jsonl",
]
KEYS = {"claude": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY"}
PAID = {"smoke", "submit", "retry", "run"}


def make_judges(names: list[str], fake: Path | None, version: str) -> dict:
    """The judges, all sending judge prompt `version`."""
    if fake:
        return {
            name: FakeJudge(name, f"fake-{'ab'[i % 2]}", fake, version=version)
            for i, name in enumerate(names)
        }
    judges = {}
    for name in names:
        if not os.environ.get(KEYS[name]):
            raise SystemExit(f"{KEYS[name]} is not set. Put it in .env (never in chat, tickets or commits).")
        if name == "claude":
            from .anthropic_judge import AnthropicJudge

            judges[name] = AnthropicJudge(version=version)
        else:
            from .openai_judge import OpenAIJudge

            judges[name] = OpenAIJudge(version=version)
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


def _open(st: dict) -> dict:
    """Prompts per judge that still need work: in flight, waiting for a retry, or never sent."""
    return {
        j: {k: v[k] for k in ("in_flight", "needs_retry", "missing") if v[k]} for j, v in st["judges"].items()
    }


NAMES = {"claude": "Claude", "openai": "OpenAI"}


def progress_line(lab: Labeller) -> str:
    """'Claude 6/16 done, OpenAI 5/16 done, spent $X of $Y' (batches)."""
    parts = [f"{NAMES.get(n, n)} {v['done']}/{v['total']} done" for n, v in lab.progress().items()]
    line = ", ".join(parts) + f", spent ${lab.spent_total():.2f} of ${lab.cap:.0f}"
    for name, cap in lab.judge_caps.items():
        line += f" ({NAMES.get(name, name)} ${lab.spent(name):.2f} of ${cap:.0f})"
    return line


def run_all(lab: Labeller, names: list[str], poll: float, max_batches: int | None, sleep=time.sleep) -> dict:
    """Submit what is unlabelled, collect finished batches every `poll` seconds, retry unusable
    replies once, and build labels.jsonl. Safe to stop at any point and rerun."""
    stalled = 0
    while True:
        lab.collect(names)
        st = lab.status()
        if any(v["missing"] for v in st["judges"].values()):
            lab.submit(names, max_batches=max_batches)
        st = lab.status()
        if any(v["needs_retry"] for v in st["judges"].values()):
            lab.retry(names)
            st = lab.status()
        left = _open(st)
        spent = sum(st["spent_usd"].values())
        stamp = time.strftime("%H:%M:%S")
        if not any(left.values()):
            print(
                f"[{stamp}] every prompt has a final answer from both judges; spent ${spent:.2f}", flush=True
            )
            break
        in_flight = sum(v.get("in_flight", 0) for v in left.values())
        stalled = 0 if in_flight else stalled + 1
        if stalled >= 3:
            raise SystemExit(f"nothing in flight but prompts are still open: {left}. Check `status`.")
        print(f"[{stamp}] {progress_line(lab)}", flush=True)
        sleep(poll)
    counts = lab.build(names[0], names[1])
    return {"labels": counts, "status": lab.status()}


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

    try:
        from dotenv import load_dotenv

        load_dotenv(REPO_ROOT / ".env", override=False)
    except ImportError:
        pass

    # Which prompt, and so which folder, before anything is created or sent
    try:
        version = args.prompt_version or default_version()
    except NoVersionChosen as e:
        print(f"Not started: {e}", file=sys.stderr)
        return 8
    root = args.root or LABELS_DIR / version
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
                out = finalize(lab, names[0], names[1])
            else:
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
    except OutOfCredits as e:
        print(
            f"Out of credits at {e.provider}. Everything so far is saved. "
            "Top up and run ./start_labeling.sh again.",
            file=sys.stderr,
        )
        return 6
    except BatchesRejected as e:
        print(
            f"{NAMES.get(e.judge, e.judge)} rejected two batches in a row: {e.reason}\n"
            "Nothing was lost; those prompts go out again on the next run. Wait (for a queue limit, "
            "until earlier batches finish) and run ./start_labeling.sh again.",
            file=sys.stderr,
        )
        return 7
    except AmbiguousBatch as e:
        print(f"Needs a person: {e}", file=sys.stderr)
        return 5
    print(json.dumps(out, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
