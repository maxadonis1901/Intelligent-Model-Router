"""Bake-off commands. Run from the repo root:

    python -m imr_training.labelling.bakeoff sample       draw the 600 prompts once and save them
    python -m imr_training.labelling.bakeoff run --yes    label the sample with every version, then report
    python -m imr_training.labelling.bakeoff status       where each run stands and what it has spent
    python -m imr_training.labelling.bakeoff report       write the report again from the finished runs
    python -m imr_training.labelling.bakeoff winner       print the winning version and nothing else
    python -m imr_training.labelling.bakeoff lock         write the winner into project.json

Only `run` spends money, and it needs --yes; there is no spend cap. Every command can be rerun at any
time: the sample and the replies live in files, so nothing is drawn, sent or paid for twice. Ctrl-C
stops cleanly (exit 130) and `run` continues where it stopped. A NO-GO is a result,
not a failure, so `run` and `report` end with 0 for it; `winner` and `lock` are the ones that refuse.

Exit codes: 0 done, 1 refused (another version already locked) or a crash, 2 bad arguments, 4, 6
and 12 the clean stops of labelling.failures, 10 no report yet, 11 NO-GO (no version won, or fake
judges), 130 Ctrl-C.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ...shared import load_env
from ..failures import INTERRUPTED, STOPS, explain, interrupted
from ..judge import KEYS
from ..prompt import AlreadyLocked
from ..run import progress_lines
from . import runs
from .findings import measure
from .report import NoLock, NoReport, lock_winner, opening, read_summary, write
from .runs import RERUN, Arena, Unfinished
from .sample import counts, saved_sample

COMMANDS = ("sample", "run", "status", "report", "winner", "lock")
NOT_READY = 10  # there is no report to read yet
NO_GO = 11  # the bake-off finished and no version won


def report(arena: Arena, names: list[str]) -> str:
    """Measure the finished runs, write both report files, and return what to show in the terminal."""
    found = measure(arena, names)
    write(arena, found)
    return f"{opening(found)}\n\nThe whole report: {arena.report_page}"


def winner(arena: Arena) -> str:
    """The version a finished bake-off chose. NoLock for a NO-GO."""
    numbers = read_summary(arena)
    if not (numbers["go"] and numbers["winner"]):
        raise NoLock(f"the bake-off ended in NO-GO: no version won. Read {arena.report_page}.")
    return numbers["winner"]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m imr_training.labelling.bakeoff", description=__doc__.split("\n")[0]
    )
    ap.add_argument("command", choices=COMMANDS)
    ap.add_argument("--judges", default="claude,openai", help="comma separated; the first is judge A")
    ap.add_argument("--fake", type=Path, help="use fake judges and keep every file under this folder")
    ap.add_argument("--yes", action="store_true", help="allow `run`, which spends money")
    ap.add_argument("--poll", type=float, default=300, help="seconds to wait for a provider that is down")
    args = ap.parse_args(argv)

    names = [name.strip() for name in args.judges.split(",") if name.strip()]
    unknown = [name for name in names if name not in KEYS]
    if unknown or len(names) != 2:
        ap.error("the bake-off compares two judges: claude and openai")
    if args.command == "run" and not (args.yes or args.fake):
        ap.error("`run` spends money. Start it through ./start_bakeoff.sh, or add --yes.")

    load_env()
    arena = Arena.under(args.fake) if args.fake else Arena.real()
    try:
        if args.command == "sample":
            sample = saved_sample(arena.sample_file)
            out = json.dumps(counts(sample) | {"file": str(arena.sample_file)}, indent=1)
        elif args.command == "run":
            runs.run_bakeoff(arena, names, args.poll)
            out = report(arena, names)
        elif args.command == "status":
            out = "\n".join(progress_lines(runs.open_runs(arena, names)))
        elif args.command == "report":
            out = report(arena, names)
        elif args.command == "winner":
            out = winner(arena)
        else:
            out = f"Locked: project.json now names judge prompt {lock_winner(arena)}."
    except STOPS as error:
        code, message = explain(error, RERUN)
        print(message, file=sys.stderr)
        return code
    except (NoReport, Unfinished) as error:
        print(f"Not ready: {error}", file=sys.stderr)
        return NOT_READY
    except NoLock as error:
        print(f"Refused: {error}", file=sys.stderr)
        return NO_GO
    except AlreadyLocked as error:
        print(f"Refused: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print(f"\n{interrupted(RERUN)}", file=sys.stderr)
        return INTERRUPTED
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
