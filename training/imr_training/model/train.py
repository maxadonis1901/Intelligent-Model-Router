"""Fine-tune Laya with checkpoints and resume (docs/SPEC.md Step 3; docs/VERIFIED.md, Laya).

`laya-train` saves weights after each epoch but cannot resume: it keeps no optimizer, scheduler
or random state. This driver runs Laya's update rule (AdamW over encoder and head groups, gradient
accumulation, the rlcd or soft-ce loss, per-epoch shuffle seeded by `seed + epoch`) with a warm-up
before the cosine decay (schedule.py), and saves the full state every `save_every` optimizer
updates, so a stopped run continues from where it was.

After each epoch the validation split is scored (validation.py). The best epoch is kept in
`<out>/best/` and becomes the final model. Calibration is fitted on the validation split (the
spec's rule), not on a slice of the training items. A run is known by its settings and the hashes
of its files, not their paths, so a moved folder still resumes.

    python -m imr_training.model.train --out artifacts/model/run-1             # start or resume
    python -m imr_training.model.train --out artifacts/model/run-1 --stop-after 50   # stop early

Rerunning the same command resumes from `<out>/resume/state.pt`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path

import torch

from imr_training.model.schedule import warmup_cosine
from imr_training.shared import REPO_ROOT

DATA_DIR = REPO_ROOT / "build" / "laya"
OUT_DIR = REPO_ROOT / "artifacts" / "model"


@dataclass
class RunConfig:
    out: str
    data: str = str(DATA_DIR / "train.jsonl")
    validation: str = str(DATA_DIR / "validation.jsonl")
    base: str = ""  # empty: the pinned base checkpoint (downloaded into data/cache)
    epochs: int = 3
    micro_batch: int = 8
    grad_accum: int = 8
    encoder_lr: float = 2.5e-5
    head_lr: float = 1e-4
    min_lr: float = 1e-6
    weight_decay: float = 0.01
    grad_clip: float = 1.0
    loss: str = "rlcd"
    gradient_checkpointing: bool = True
    freeze_encoder: bool = False
    seed: int = 20261125
    save_every: int = 100  # optimizer updates between resume checkpoints
    limit: int | None = None  # use only the first N training cases (smoke runs)
    validation_limit: int | None = None  # and only the first N validation cases
    # Not part of the run's identity: changing these does not block a resume. The files are known
    # by their contents instead (finetune adds their hashes), so a moved folder still resumes.
    device: str = "auto"
    stop_after: int | None = None  # stop after this many optimizer updates in this process
    extra: dict = field(default_factory=dict)

    def identity(self) -> dict:
        d = asdict(self)
        for k in ("device", "stop_after", "out", "extra", "data", "validation", "base"):
            d.pop(k)
        return d


def file_sha256(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def tree_sha256(root: str | Path) -> str:
    """One hash of every file under `root`, by its path inside `root` and its contents."""
    root, h = Path(root), hashlib.sha256()
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        h.update(path.relative_to(root).as_posix().encode() + b"\0" + file_sha256(path).encode())
    return h.hexdigest()


def updates_per_epoch(n_items: int, micro_batch: int, grad_accum: int) -> int:
    steps = math.ceil(n_items / micro_batch)
    return math.ceil(steps / grad_accum)


def _atomic_save(obj, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    torch.save(obj, tmp)
    os.replace(tmp, path)


def _gpu_rng() -> torch.Tensor | None:
    """The Apple GPU's random state (dropout there draws from it, not from the CPU's)."""
    return torch.mps.get_rng_state() if torch.backends.mps.is_available() else None


def _set_gpu_rng(state: torch.Tensor | None) -> None:
    if state is not None and torch.backends.mps.is_available():
        torch.mps.set_rng_state(state)


class ResumableLoop:
    """Laya's training loop with state saved after optimizer updates.

    `loss_fn(chunk, epoch, order_rng)` returns the loss of one micro-batch. The loop is generic so
    its resume behaviour can be tested on a tiny model.

    After every epoch `validate()` scores the model (higher is better). The check may switch the
    model to eval mode and draw random numbers: the loop puts both back, so a run with checks
    trains exactly as one without. The best epoch's weights go to `best_path`, and the model the
    run ends with is that epoch's, not simply the last.
    """

    def __init__(
        self,
        model: torch.nn.Module,
        groups: list[dict],
        items: Sequence,
        loss_fn: Callable[[list, int, random.Random], torch.Tensor],
        *,
        epochs: int,
        micro_batch: int,
        grad_accum: int,
        seed: int,
        state_path: Path,
        identity: dict,
        save_every: int,
        min_lr: float = 1e-6,
        weight_decay: float = 0.01,
        grad_clip: float = 1.0,
        validate: Callable[[], float] | None = None,
        best_path: Path | None = None,
        log: Callable[[str], None] = print,
        clock: Callable[[], float] = time.monotonic,
        eta_after: int = 20,
    ):
        self.model, self.items, self.loss_fn = model, list(items), loss_fn
        self.epochs, self.micro_batch, self.grad_accum = epochs, micro_batch, grad_accum
        self.seed, self.state_path, self.identity = seed, state_path, identity
        self.save_every, self.grad_clip, self.log = save_every, grad_clip, log
        self.validate, self.best_path = validate, best_path or state_path.parent / "best.pt"
        self.clock, self.eta_after = clock, eta_after
        self.params = [p for g in groups for p in g["params"]]
        self.optimizer = torch.optim.AdamW(groups, weight_decay=weight_decay)
        self.total = updates_per_epoch(len(self.items), micro_batch, grad_accum) * epochs
        self.scheduler = warmup_cosine(self.optimizer, self.total, min_lr)
        self.epoch, self.next_step, self.updates = 0, 0, 0
        self.epoch_total, self.history = 0.0, []
        self.scores: list[float] = []  # the validation score after each finished epoch
        self.best: dict | None = None  # {"epoch": 1-based, "score": ...} of the best so far
        self.seconds_per_update: float | None = None  # measured in this process, checks left out
        self.check_seconds = 0.0
        torch.manual_seed(seed)
        self.order_rng = random.Random(seed)

    # ------------------------------------------------------------------ state
    def state(self) -> dict:
        return {
            "identity": self.identity,
            "model": self.model.state_dict(),
            "optimizer": self.optimizer.state_dict(),
            "scheduler": self.scheduler.state_dict(),
            "epoch": self.epoch,
            "next_step": self.next_step,
            "updates": self.updates,
            "epoch_total": self.epoch_total,
            "history": self.history,
            "scores": self.scores,
            "best": self.best,
            "order_rng": self.order_rng.getstate(),
            "torch_rng": torch.get_rng_state(),
            "gpu_rng": _gpu_rng(),
        }

    def save(self) -> None:
        _atomic_save(self.state(), self.state_path)

    def resume(self) -> bool:
        """Load saved state if there is any. Refuses state from a different run."""
        if not self.state_path.exists():
            return False
        s = torch.load(self.state_path, map_location="cpu", weights_only=True)
        if s["identity"] != self.identity:
            raise SystemExit(
                f"{self.state_path} belongs to a different run (settings, data or base model changed); "
                "use a new --out"
            )
        self.model.load_state_dict(s["model"])
        self.optimizer.load_state_dict(s["optimizer"])
        self.scheduler.load_state_dict(s["scheduler"])
        self.epoch, self.next_step, self.updates = s["epoch"], s["next_step"], s["updates"]
        self.epoch_total, self.history = s["epoch_total"], s["history"]
        self.scores, self.best = s["scores"], s["best"]
        self.order_rng.setstate(s["order_rng"])
        torch.set_rng_state(s["torch_rng"])
        _set_gpu_rng(s.get("gpu_rng"))
        self.log(f"resumed at epoch {self.epoch + 1}, step {self.next_step}, update {self.updates}")
        return True

    # ------------------------------------------------------------------ validation and the best epoch
    def _check(self) -> None:
        """Score the finished epoch without touching anything training depends on."""
        if self.validate is None:
            return
        torch_rng, order_rng = torch.get_rng_state(), self.order_rng.getstate()
        python_rng, gpu_rng = random.getstate(), _gpu_rng()
        started = self.clock()
        try:
            with torch.no_grad():
                score = float(self.validate())
        finally:
            torch.set_rng_state(torch_rng)
            self.order_rng.setstate(order_rng)
            random.setstate(python_rng)
            _set_gpu_rng(gpu_rng)
            self.model.train()
        self.scores.append(score)
        if self.best is None or score > self.best["score"]:
            self.best = {"epoch": self.epoch + 1, "score": score}
            _atomic_save(self.model.state_dict(), self.best_path)
            self.log(f"epoch {self.epoch + 1} is the best so far ({score:.4f}); kept in {self.best_path}")
        took = self.clock() - started
        self.check_seconds += took
        self.log(f"validation took {took:.0f} s")

    def _end_on_the_best(self) -> None:
        if self.best is None or self.best["epoch"] == self.epochs:
            return
        self.model.load_state_dict(torch.load(self.best_path, map_location="cpu", weights_only=True))
        self.log(f"the final model is epoch {self.best['epoch']} (score {self.best['score']:.4f}), the best")

    # ------------------------------------------------------------------ speed
    def _speed(self, started: float, done_here: int) -> None:
        self.seconds_per_update = (self.clock() - started - self.check_seconds) / done_here
        if done_here != self.eta_after:
            return
        left = self.total - self.updates
        seconds = left * self.seconds_per_update
        finish = time.strftime("%a %H:%M", time.localtime(time.time() + seconds))
        self.log(
            f"speed: {self.seconds_per_update:.1f} s per update; {left:,} updates left, about "
            f"{seconds / 3600:.1f} h plus a validation check per epoch; finish around {finish}"
        )

    # ------------------------------------------------------------------ loop
    def run(self, stop_after: int | None = None) -> bool:
        """Train to the end (True) or until `stop_after` updates in this call (False)."""
        self.model.train()
        steps_per_epoch = math.ceil(len(self.items) / self.micro_batch)
        done_here, started, self.check_seconds = 0, self.clock(), 0.0
        while self.epoch < self.epochs:
            order = list(self.items)
            random.Random(self.seed + self.epoch).shuffle(order)
            self.optimizer.zero_grad(set_to_none=True)
            while self.next_step < steps_per_epoch:
                n = self.next_step
                chunk = order[n * self.micro_batch : (n + 1) * self.micro_batch]
                loss = self.loss_fn(chunk, self.epoch, self.order_rng)
                window_start = (n // self.grad_accum) * self.grad_accum
                window = min(self.grad_accum, steps_per_epoch - window_start)
                (loss / window).backward()
                self.epoch_total += float(loss.item())
                self.next_step += 1
                if self.next_step % self.grad_accum == 0 or self.next_step == steps_per_epoch:
                    torch.nn.utils.clip_grad_norm_(self.params, self.grad_clip)
                    self.optimizer.step()
                    self.scheduler.step()
                    self.optimizer.zero_grad(set_to_none=True)
                    self.updates += 1
                    done_here += 1
                    self._speed(started, done_here)
                    if self.updates % self.save_every == 0:
                        self.save()
                        self.log(f"epoch {self.epoch + 1} update {self.updates} saved")
                    if (
                        stop_after is not None
                        and done_here >= stop_after
                        and self.next_step < steps_per_epoch
                    ):
                        self.save()
                        self.log(
                            f"stopped after {done_here} updates (update {self.updates}); rerun to resume"
                        )
                        return False
            mean = self.epoch_total / max(1, steps_per_epoch)
            self.history.append(mean)
            self.log(f"epoch {self.epoch + 1}/{self.epochs} mean loss {mean:.4f}")
            self._check()
            self.epoch, self.next_step, self.epoch_total = self.epoch + 1, 0, 0.0
            self.save()
            if stop_after is not None and done_here >= stop_after and self.epoch < self.epochs:
                self.log(f"stopped after {done_here} updates at an epoch end; rerun to resume")
                return False
        self._end_on_the_best()
        self.model.eval()
        return True


# ---------------------------------------------------------------------------------- the output map


def validation_grid(ids: set[str], questions: Path) -> list[str]:
    """The balanced validation prompts among `ids`: what the output map is fitted on."""
    from imr_training.eval.data import read_jsonl

    rows = read_jsonl(questions)
    return [
        r["text"]
        for r in rows
        if r["id"] in ids and r["split"] == "validation" and r.get("pool", "grid") == "grid"
    ]


def fit_output_map(final: Path, val_ids: set[str], questions: Path | None = None) -> dict:
    """Ask the saved model (loaded as users will) about the validation grid, fit the map that
    spreads its answers evenly and save it beside the weights."""
    from imr_training.bars import band_chart, band_shares
    from imr_training.eval.data import QUESTIONS
    from imr_training.model.output_map import OutputMap, fit
    from imr_training.model.predict import Predictor

    texts = validation_grid(val_ids, questions or QUESTIONS)
    raw = [r["complexity_raw"] for r in Predictor(final, output_map=OutputMap.identity())(texts)]
    stretch = fit(raw)
    stretch.save(final)
    print(f"the model's complexity on {len(raw):,} validation grid prompts, before the output map:")
    print(band_chart(raw))
    return {
        "fitted_on": len(raw),
        "raw_shares": band_shares(raw),
        "flat_shares": band_shares(map(stretch, raw)),
    }


# ---------------------------------------------------------------------------------- Laya


def _laya_loss(model, tok, cfg: RunConfig, device, max_len: int, head_max_len: int, parallel: bool):
    from laya.common import collate_items
    from laya.train import _forward, draw_option_order, encode_item, rlcd_loss, sigma_at, soft_ce_loss

    defaults = {"rl_samples": 4, "sigma_start": 0.4, "sigma_end": 0.1, "w_sph": 0.75, "w_rps": 1.0}

    def loss_fn(chunk, epoch, order_rng):
        enc = [
            encode_item(tok, it, max_len, head_max_len, draw_option_order(it, order_rng, ()), parallel)
            for it in chunk
        ]
        batch = collate_items([enc], tok.pad_token_id)
        logits = _forward(model, batch, device, False, cfg.freeze_encoder)
        mask, target = batch["marker_mask"].to(device), batch["target"].to(device)
        if cfg.loss == "rlcd":
            sigma = sigma_at(epoch, cfg.epochs, defaults["sigma_start"], defaults["sigma_end"])
            q = batch["qtype"].to(device)
            return rlcd_loss(
                logits, target, mask, q, sigma, defaults["rl_samples"], defaults["w_sph"], defaults["w_rps"]
            )
        return soft_ce_loss(logits, target, mask)

    return loss_fn


def finetune(cfg: RunConfig) -> dict:
    from laya.calibrate import fit_abstention_thresholds, fit_temperature_map
    from laya.common import uses_parallel_layout
    from laya.train import (
        calibration_records,
        calibration_report,
        evaluate_records,
        items_from_rows,
        load_checkpoint,
        read_jsonl,
        resolve_device,
        save_checkpoint,
    )

    from imr_training.model.laya_data import base_dir
    from imr_training.model.validation import read_records

    out = Path(cfg.out)
    base = cfg.base or str(base_dir())
    device = resolve_device(cfg.device)
    model, tok, base_cfg = load_checkpoint(base)
    model.to(device)
    max_len, head_max_len = base_cfg.get("max_len", 512), base_cfg.get("head_max_len", 192)
    parallel = uses_parallel_layout(base_cfg)

    rows = read_jsonl(cfg.data)[: cfg.limit] if cfg.limit else read_jsonl(cfg.data)
    items, skipped = items_from_rows(tok, rows, max_len, head_max_len)
    val_rows = read_jsonl(cfg.validation)[: cfg.validation_limit]
    val_items, val_skipped = items_from_rows(tok, val_rows, max_len, head_max_len)
    if not items or not val_items:
        raise SystemExit(f"no items (train skipped {skipped}, validation skipped {val_skipped})")
    identity = cfg.identity() | {
        "data_sha256": file_sha256(cfg.data),
        "validation_sha256": file_sha256(cfg.validation),
        "base_sha256": tree_sha256(base),
    }
    print(f"train items {len(items)}, validation items {len(val_items)}, skipped {skipped}, device {device}")

    # Memory: fp32 weights, gradients and AdamW state of the encoder alone take about 6 GB, so
    # recompute activations in the backward pass (Laya enables this only with CUDA AMP), or train
    # only the head with the encoder frozen, as Laya's --freeze-encoder does.
    if cfg.freeze_encoder:
        for p in model.encoder.parameters():
            p.requires_grad_(False)
    elif cfg.gradient_checkpointing and hasattr(model.encoder, "gradient_checkpointing_enable"):
        model.encoder.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    model.head_checkpointing = cfg.gradient_checkpointing and not cfg.freeze_encoder
    trainable = [(n, p) for n, p in model.named_parameters() if p.requires_grad]
    groups = [{"params": [p for n, p in trainable if not n.startswith("encoder.")], "lr": cfg.head_lr}]
    if not cfg.freeze_encoder:
        encoder = [p for n, p in trainable if n.startswith("encoder.")]
        groups.insert(0, {"params": encoder, "lr": cfg.encoder_lr})

    def validate() -> float:
        records = calibration_records(model, tok, val_items, device, max_len, head_max_len, parallel=parallel)
        found = read_records(records)
        for line in found.lines(loop.epoch + 1, cfg.epochs):
            print(line)
        return found.score

    loop = ResumableLoop(
        model,
        groups,
        items,
        _laya_loss(model, tok, cfg, device, max_len, head_max_len, parallel),
        epochs=cfg.epochs,
        micro_batch=cfg.micro_batch,
        grad_accum=cfg.grad_accum,
        seed=cfg.seed,
        state_path=out / "resume" / "state.pt",
        identity=identity,
        save_every=cfg.save_every,
        min_lr=cfg.min_lr,
        weight_decay=cfg.weight_decay,
        grad_clip=cfg.grad_clip,
        validate=validate,
        best_path=out / "best" / "weights.pt",
    )
    loop.resume()
    t0 = time.time()
    if not loop.run(stop_after=cfg.stop_after):
        return {
            "finished": False,
            "updates": loop.updates,
            "epoch": loop.epoch,
            "seconds": time.time() - t0,
            "seconds_per_update": loop.seconds_per_update,
        }

    # Calibrate on the validation split and save in the layout laya.load reads.
    records = calibration_records(model, tok, val_items, device, max_len, head_max_len, parallel=parallel)
    fitted = fit_temperature_map(records)
    calibration = calibration_report(records, fitted["temperature"])
    try:
        abstain = fit_abstention_thresholds(
            records,
            temperature=fitted["temperature"],
            temperature_by_options=fitted["temperature_by_options"],
        )
    except Exception as e:  # Laya treats this as optional; keep the reason in the report
        abstain = {"error": str(e)}
    after = evaluate_records(records, fitted["temperature"], fitted["temperature_by_options"])
    report = {
        "finished": True,
        "updates": loop.updates,
        "epoch_loss": loop.history,
        "validation_scores": loop.scores,
        "best_epoch": loop.best,
        "seconds_per_update": loop.seconds_per_update,
        "train_items": len(items),
        "validation_items": len(val_items),
        "skipped": skipped,
        "validation_after_calibration": after,
        "calibration": calibration,
        "temperature": fitted["temperature"],
        "temperature_by_options": fitted["temperature_by_options"],
        "config": asdict(cfg),
        "identity": identity,
    }
    out_cfg: dict = {**base_cfg, "max_len": max_len, "head_max_len": head_max_len, "fine_tuned": True}
    out_cfg["temperature"] = fitted["temperature"]
    out_cfg.pop("temperature_by_options", None)
    if fitted["temperature_by_options"]:
        out_cfg["temperature_by_options"] = fitted["temperature_by_options"]
    out_cfg["training"] = {"imr": {"config": asdict(cfg), "abstention_thresholds": abstain}}
    final = out / "final"
    save_checkpoint(model, tok, out_cfg, str(final))
    (final / "questions.json").write_text(json.dumps(rows[0]["questions"], indent=2) + "\n")
    trunc = Path(cfg.data).with_name("truncation.json")
    if trunc.exists():
        (final / "truncation.json").write_text(trunc.read_text())
    report["output_map"] = fit_output_map(final, {r["id"] for r in val_rows})
    (out / "train_report.json").write_text(json.dumps(report, indent=2, default=str) + "\n")
    return report


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True)
    for f in ("data", "validation", "base", "loss", "device"):
        ap.add_argument(f"--{f}", default=getattr(RunConfig, f))
    for f in ("epochs", "micro_batch", "grad_accum", "seed", "save_every"):
        ap.add_argument(f"--{f.replace('_', '-')}", dest=f, type=int, default=getattr(RunConfig, f))
    for f in ("encoder_lr", "head_lr"):
        ap.add_argument(f"--{f.replace('_', '-')}", dest=f, type=float, default=getattr(RunConfig, f))
    ap.add_argument("--limit", type=int)
    ap.add_argument("--validation-limit", dest="validation_limit", type=int)
    ap.add_argument("--stop-after", dest="stop_after", type=int)
    ap.add_argument("--no-gradient-checkpointing", dest="gradient_checkpointing", action="store_false")
    ap.add_argument("--freeze-encoder", dest="freeze_encoder", action="store_true")
    cfg = RunConfig(**vars(ap.parse_args(argv)))
    r = finetune(cfg)
    keep = (
        "finished",
        "updates",
        "epoch",
        "epoch_loss",
        "validation_scores",
        "best_epoch",
        "seconds_per_update",
    )
    print(json.dumps({k: v for k, v in r.items() if k in keep}))


if __name__ == "__main__":
    main()
