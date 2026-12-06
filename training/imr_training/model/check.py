"""`./start_training.sh check`: a short run that proves the long one will work on this machine.

    1. Train on 200 prompts for 4 epochs (about 30 updates) and stop halfway.
    2. Resume in a fresh process and finish: a validation check each epoch, the best copy,
       calibration and the saved model.
    3. Load the saved model the way users will (laya.load) and ask it about three prompts.
    4. Score it on the first 100 test prompts.
    5. From the measured speed, say how long the real run will take.

Passing writes a stamp for this machine and these batch settings. The long run refuses to start
without one: `python -m imr_training.model.check --require ...` exits 1 and says why.

    python -m imr_training.model.check --micro-batch 8 --grad-accum 8 --epochs 3
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

from imr_training.model.train import DATA_DIR, OUT_DIR, updates_per_epoch

CHECK_DIR = OUT_DIR / "check"
STAMP = OUT_DIR / "check-passed.json"
ROWS, EPOCHS, TEST_ROWS = 200, 4, 100
PROMPTS = (
    "what are my upcoming tasks",
    "Fix the failing test in utils/date.py: it expects UTC but gets local time.",
    "Design a sharded, multi-region rate limiter that stays correct under clock skew and partitions.",
)


class CheckFailed(RuntimeError):
    """A step of the check did not do what it must."""


@dataclass(frozen=True)
class Settings:
    """The batch settings the long run will use; a check counts only for the same ones."""

    micro_batch: int
    grad_accum: int
    checkpointing: bool

    def flags(self) -> list[str]:
        flags = ["--micro-batch", str(self.micro_batch), "--grad-accum", str(self.grad_accum)]
        return flags + ([] if self.checkpointing else ["--no-gradient-checkpointing"])


def machine_id() -> str:
    """This computer, as a short hash: its name never goes into a file."""
    memory = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    seen = f"{platform.node()}|{platform.machine()}|{memory}"
    return hashlib.sha256(seen.encode()).hexdigest()[:16]


# ------------------------------------------------------------------ the stamp


def write_stamp(settings: Settings, measured: dict, stamp: Path = STAMP) -> None:
    stamp.parent.mkdir(parents=True, exist_ok=True)
    body = {"machine": machine_id(), "settings": asdict(settings), "at": time.strftime("%Y-%m-%d %H:%M")}
    stamp.write_text(json.dumps(body | measured, indent=2) + "\n", encoding="utf-8")


def require(settings: Settings, stamp: Path = STAMP) -> None:
    """SystemExit unless the check passed on this machine with these settings."""
    again = "Run ./start_training.sh check first (about ten minutes)."
    if not stamp.exists():
        raise SystemExit(f"start_training: the check has not passed on this machine. {again}")
    found = json.loads(stamp.read_text(encoding="utf-8"))
    if found["machine"] != machine_id():
        raise SystemExit(f"start_training: the check passed on another machine, not this one. {again}")
    if found["settings"] != asdict(settings):
        raise SystemExit(
            f"start_training: the check passed with different settings ({found['settings']}), "
            f"not {asdict(settings)}. {again}"
        )


# ------------------------------------------------------------------ the steps


def train_step(argv: list[str], python: str = sys.executable, echo: Callable[[str], None] = print) -> dict:
    """Run one training process, show its lines as they come and return its last line (JSON)."""
    last = ""
    unbuffered = os.environ | {"PYTHONUNBUFFERED": "1"}  # or a pipe holds the lines back until exit
    with subprocess.Popen(
        [python, *argv], stdout=subprocess.PIPE, text=True, bufsize=1, env=unbuffered
    ) as proc:
        assert proc.stdout is not None
        for line in proc.stdout:
            last = line.rstrip("\n")
            echo(last)
    if proc.returncode:
        raise CheckFailed(f"training stopped with exit {proc.returncode}")
    return json.loads(last)


def training_items(path: Path) -> int:
    """Question-answer pairs in a Laya training file: what an update counts."""
    with open(path, encoding="utf-8") as f:
        return sum(len(json.loads(line)["gold"]) for line in f if line.strip())


def expected_hours(seconds_per_update: float, items: int, settings: Settings, epochs: int) -> float:
    updates = updates_per_epoch(items, settings.micro_batch, settings.grad_accum) * epochs
    return updates * seconds_per_update / 3600


def _must(condition: bool, what: str) -> None:
    if not condition:
        raise CheckFailed(what)


def run_check(settings: Settings, epochs: int, labels: Path, out: Path = CHECK_DIR) -> dict:
    """The five steps. CheckFailed names the first that went wrong."""
    STAMP.unlink(missing_ok=True)  # a check that fails leaves no pass behind
    shutil.rmtree(out, ignore_errors=True)
    train = ["-m", "imr_training.model.train", "--out", str(out), "--epochs", str(EPOCHS)]
    train += ["--limit", str(ROWS), "--validation-limit", str(ROWS), "--save-every", "5", *settings.flags()]

    print(f"==> 1/5 Train on {ROWS} prompts, stop halfway")
    first = train_step([*train, "--stop-after", "14"])
    _must(not first["finished"] and (out / "resume" / "state.pt").exists(), "the run did not stop and save")

    print("==> 2/5 Resume in a fresh process and finish")
    done = train_step(train)
    _must(done["finished"], "the resumed run did not finish")
    _must(len(done["validation_scores"]) == EPOCHS, "a validation check is missing")
    _must((out / "best" / "weights.pt").exists(), "no best copy was kept")
    _must((out / "final" / "model.safetensors").exists(), "no model was saved")

    print("==> 3/5 Load the saved model and ask it")
    from imr_training.model.predict import Predictor
    from imr_training.shared import type_names

    predictor = Predictor(out / "final")
    for prompt, answer in zip(PROMPTS, predictor(list(PROMPTS)), strict=True):
        print(f"    {answer['complexity']:.2f} {answer['type']:<22} {prompt}")
        _must(answer["type"] in type_names() and 0 <= answer["complexity"] <= 1, f"a bad answer: {answer}")

    print(f"==> 4/5 Score the first {TEST_ROWS} test prompts")
    from imr_training.eval import data
    from imr_training.eval.model import evaluate

    scored = evaluate(predictor, data.load("test", labels=labels)[:TEST_ROWS])
    rank, accuracy = scored["complexity"]["spearman"], scored["type"]["accuracy"]
    print(f"    complexity rank {rank:.3f}, type accuracy {accuracy:.3f}")

    print("==> 5/5 Time of the real run")
    speed = done["seconds_per_update"]
    hours = expected_hours(speed, training_items(DATA_DIR / "train.jsonl"), settings, epochs)
    print(f"    {speed:.1f} s per update: {epochs} epochs take about {hours:.1f} h, plus the checks")
    return {"seconds_per_update": speed, "expected_hours": round(hours, 2), "epochs": epochs}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--micro-batch", type=int, required=True)
    ap.add_argument("--grad-accum", type=int, required=True)
    ap.add_argument("--checkpointing", action="store_true")
    ap.add_argument("--epochs", type=int, default=3, help="of the real run, for its expected time")
    ap.add_argument("--labels", type=Path, default=None)
    ap.add_argument("--require", action="store_true", help="only check that the check passed here")
    args = ap.parse_args(argv)
    settings = Settings(args.micro_batch, args.grad_accum, args.checkpointing)
    if args.require:
        require(settings)
        return 0
    from imr_training.eval import data

    try:
        measured = run_check(settings, args.epochs, args.labels or data.LABELS)
    except CheckFailed as e:
        print(f"CHECK FAILED: {e}. The long run stays locked.", file=sys.stderr)
        return 1
    write_stamp(settings, measured)
    print(f"CHECK PASSED on this machine with {asdict(settings)}. Start the real run: ./start_training.sh")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
