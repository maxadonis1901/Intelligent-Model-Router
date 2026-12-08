"""Comparison commands. Run from the repo root (./start_comparison.sh runs them for you):

    python -m imr_training.eval.compare ping --yes is every scorer ready: an easy and a hard prompt each
                                                  (a few cents; ./test_comparison.sh runs it)
    python -m imr_training.eval.compare sample    draw the prompts once and save them
    python -m imr_training.eval.compare plan      what is left to ask, its rough cost, and the caps
    python -m imr_training.eval.compare run --yes ask every scorer what it has not answered yet
    python -m imr_training.eval.compare status    answers saved and dollars spent so far
    python -m imr_training.eval.compare report    write docs/COMPARISON-REPORT.md from the answers

--only and --skip take scorer names (laya, length, random, tfidf, jev, luna, opus, gpt, judge-claude,
judge-openai) or providers (free, typesafe, openai, anthropic), comma separated: --skip openai.

Only `run` and `ping` spend money, and they need --yes. Every command can be rerun: answers are saved
every 25 prompts, and nothing is asked or paid for twice.

Exit codes: 0 done, 1 a crash, 2 bad arguments, 4 a provider down for an hour, 6 out of credits,
7 a spend cap reached, 12 access refused (a key or a model), 130 Ctrl-C.
"""

from __future__ import annotations

import argparse
import os
import sys

from ...labelling.failures import INTERRUPTED, explain, interrupted
from ...labelling.judge import AccessRefused, OutOfCredits, TransientError
from ...shared import load_env
from . import report as report_page
from . import run
from .scorers import FREE, INFO, KEYS, PROVIDER_NAMES, Scored, pick

RERUN = "./start_comparison.sh"
COMMANDS = ("ping", "sample", "plan", "run", "status", "report")


def _words(raw: str | None) -> list[str]:
    return [w.strip() for w in (raw or "").split(",") if w.strip()]


def plan_lines(names: list[str], sample: list[dict], limit: int | None) -> list[str]:
    caps, spent = run.caps(), run.spent()
    rows = run.counts(names, sample, limit=limit)
    lines = ["scorer         saved / wanted   rough cost of the rest"]
    left: dict[str, float] = {}
    for name in names:
        have, want, dollars, measured = rows[name]
        provider = INFO[name].provider
        cost = (
            "free"
            if provider == FREE
            else f"${dollars:.2f}" + (" (from the answers so far)" if measured else "")
        )
        lines.append(f"{name:<14} {have:>5} / {want:<7}  {cost}")
        if provider != FREE:
            left[provider] = left.get(provider, 0.0) + dollars
    lines.append("")
    for provider, dollars in left.items():
        lines.append(
            f"{PROVIDER_NAMES[provider]:<10} spent ${spent.get(provider, 0.0):.2f}, "
            f"about ${dollars:.2f} to go, cap ${caps[provider]:.2f}"
        )
    if left:
        lines.append(
            "Before any answers, the estimate guesses the token counts; a trial with --limit 5 makes it "
            "real. A scorer stops before a batch that could pass its provider's cap."
        )
    return lines


def status_lines(names: list[str], sample: list[dict]) -> list[str]:
    spent = run.spent()
    rows = run.counts(names, sample)
    lines = []
    for name in names:
        have, want, _, _ = rows[name]
        failed = sum(1 for r in run.answers(name).values() if r.get("error"))
        extra = f", {failed} with no answer" if failed else ""
        lines.append(f"{name:<14} {have:>5} of {want}{extra}")
    lines.append("Spent: " + ", ".join(f"{PROVIDER_NAMES[p]} ${d:.2f}" for p, d in sorted(spent.items())))
    return lines


def missing_keys(names: list[str]) -> list[str]:
    needed = {KEYS[INFO[n].provider] for n in names if INFO[n].provider != FREE}
    return sorted(k for k in needed if not os.environ.get(k))


def run_all(
    names: list[str],
    sample: list[dict],
    limit: int | None,
    model_dir: str | None,
) -> tuple[list[str], list[run.CapReached]]:
    """Every scorer in turn. A cap stops its provider's remaining scorers and no others."""
    from .scorers import paid

    out: list[str] = []
    capped: list[run.CapReached] = []
    caps = run.caps()
    workers = int(os.environ.get("IMR_COMPARE_WORKERS") or run.WORKERS)
    for name in names:
        if INFO[name].provider == FREE:
            print(f"{name}: scoring on this computer...", flush=True)
            try:
                score = run.free_scorer(name, model_dir)
            except Exception as e:  # noqa: BLE001  the model download or the library is missing
                if name != "laya":
                    raise
                raise SystemExit(
                    f"laya could not be loaded ({type(e).__name__}: {e}).\n"
                    "Run ./setup.sh --dev, or pass --model with a trained model folder, or add --skip laya."
                ) from e
            done = run.run_free(name, score, sample, limit=limit)
            out.append(f"{name}: {done} scored")
            continue
        if any(c.provider == INFO[name].provider for c in capped):
            out.append(f"{name}: not run, {PROVIDER_NAMES[INFO[name].provider]}'s cap was reached")
            continue
        scorer = paid(name)
        print(f"{name}: asking {INFO[name].title}...", flush=True)

        def say(p: run.Progress, name: str = name) -> None:
            print(
                f"  {name}: {p.done} of {p.total}, "
                f"{PROVIDER_NAMES[INFO[name].provider]} spent ${p.spent:.2f}",
                flush=True,
            )

        try:
            got = run.run_paid(
                scorer, sample, caps[INFO[name].provider], limit=limit, workers=workers, say=say
            )
        except run.CapReached as e:
            capped.append(e)
            out.append(f"{name}: stopped at the cap. {e}")
            continue
        out.append(f"{name}: {got.done} of {got.total}")
    return out, capped


def ping_all(names: list[str], model_dir: str | None) -> int:
    """laya and each paid scorer, two prompts each. A missing key is a FAIL line, not a stop, so one
    run lists everything there is to fix."""
    from .ping import lines, ping
    from .scorers import laya_scorer, paid

    checks: dict = {}
    missing: list[str] = []
    for name in names:
        provider = INFO[name].provider
        if provider == FREE:
            if name == "laya":
                try:
                    fn = laya_scorer(model_dir)
                except Exception as e:  # noqa: BLE001  the model download or the library is missing
                    print(f"FAIL laya          local     could not load ({type(e).__name__}: {e})")
                    missing.append("laya")
                    continue
                checks[name] = lambda text, fn=fn: Scored(fn([text])[0])
            continue  # length, random and tfidf need no check
        if not os.environ.get(KEYS[provider]):
            print(f"FAIL {name:<13} {PROVIDER_NAMES[provider]:<9} {KEYS[provider]} is not in .env")
            missing.append(name)
            continue
        checks[name] = paid(name).score_one
    try:
        results = ping(checks)
    except KeyboardInterrupt:
        print(f"\n{interrupted('./test_comparison.sh')}", file=sys.stderr)
        return INTERRUPTED
    print("\n".join(lines(results)))
    if missing:
        return 12 if any(n != "laya" for n in missing) else 1
    return next((r["code"] for r in results if not r["ok"]), 0)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m imr_training.eval.compare", description=(__doc__ or "").split("\n")[0]
    )
    ap.add_argument("command", choices=COMMANDS)
    ap.add_argument("--only", help="comma separated scorers or providers to run")
    ap.add_argument("--skip", help="comma separated scorers or providers to leave out")
    ap.add_argument("--limit", type=int, help="the first N prompts of each set only (a cheap trial)")
    ap.add_argument("--model", help="a trained model folder for laya instead of the published model")
    ap.add_argument("--yes", action="store_true", help="allow `run`, which spends money")
    args = ap.parse_args(argv)
    try:
        names = pick(_words(args.only), _words(args.skip))
    except ValueError as e:
        ap.error(str(e))
    if args.limit is not None and args.limit < 1:
        ap.error("--limit must be 1 or more")
    if args.command == "run" and not args.yes:
        ap.error(f"`run` spends money. Start it through {RERUN}, or add --yes.")
    if args.command == "ping" and not args.yes:
        ap.error("`ping` sends two short paid requests per scorer (a few cents in all); add --yes.")

    load_env()
    if args.command == "ping":
        return ping_all(names, args.model)
    try:
        sample = run.load_sample()
        if args.command == "sample":
            sets = {}
            for r in sample:
                sets[r["set"]] = sets.get(r["set"], 0) + 1
            out = "\n".join(f"{s}: {n} prompts" for s, n in sets.items()) + f"\nSaved in {run.SAMPLE}"
        elif args.command == "plan":
            out = "\n".join(plan_lines(names, sample, args.limit))
        elif args.command == "status":
            out = "\n".join(status_lines(names, sample))
        elif args.command == "report":
            report_page.write(sample)
            out = f"Written: {report_page.REPORT}"
        else:
            if missing := missing_keys(names):
                print(
                    f"Not in .env: {', '.join(missing)}. Add it, or leave that provider out with --skip.",
                    file=sys.stderr,
                )
                return 12
            lines, capped = run_all(names, sample, args.limit, args.model)
            report_page.write(sample)
            out = "\n".join([*lines, f"Written: {report_page.REPORT}"])
            if capped:
                print(out)
                print(
                    "A spend cap was reached; everything so far is saved and in the report.", file=sys.stderr
                )
                return run.EXIT_CAP
    except AccessRefused as e:
        print(
            f"{e.provider} refused {e.detail}; model {e.model}.\nEverything so far is saved. Check {e.key} "
            f"in .env and the account on the provider's site, then run {RERUN} again.",
            file=sys.stderr,
        )
        return run.EXIT_REFUSED
    except (TransientError, OutOfCredits) as e:
        code, message = explain(e, RERUN)
        print(message, file=sys.stderr)
        return code
    except KeyboardInterrupt:
        print(f"\n{interrupted(RERUN)}", file=sys.stderr)
        return INTERRUPTED
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
