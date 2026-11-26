"""Labelled splits -> Laya training JSONL (docs/SPEC.md Step 3; mapping in docs/DECISIONS.md).

One case per prompt, two questions, soft targets through `gold.<qid>.probabilities`:
- type: one-hot on the resolved type, or 50/50 over the two judges' types when they disagreed
  and neither matched type_hint;
- complexity: each judge's 0-100 value placed on the level scale [0, K-1] and split linearly
  between its two neighbouring levels, each judge carrying half the mass. The expected level of
  this target equals the averaged label times K-1.

Run: python -m imr_training.model.laya_data  (writes build/laya/{train,validation}.jsonl).
"""

from __future__ import annotations

import argparse
import json
import math
from collections import Counter
from pathlib import Path

from imr_training.eval import data
from imr_training.model import truncate
from imr_training.model.questions import COMPLEXITY_Q, TYPE_Q, model_config, questions, score_levels
from imr_training.shared import REPO_ROOT

OUT_DIR = REPO_ROOT / "build" / "laya"
BASE_DIR = REPO_ROOT / "data" / "cache" / "laya-base"


def level_split(value: float, k: int) -> dict[int, float]:
    """A 0-100 value as mass on the level scale [0, k-1], split between neighbouring levels."""
    if not 0 <= value <= 100:
        raise ValueError(f"complexity out of range: {value}")
    x = value / 100 * (k - 1)
    low = min(math.floor(x), k - 2)
    frac = x - low
    out = {low: 1.0 - frac, low + 1: frac}
    return {lv: p for lv, p in out.items() if p > 0}


def complexity_target(a: int, b: int, k: int | None = None) -> dict[str, float]:
    k = k or score_levels()
    mass: Counter = Counter()
    for v in (a, b):
        for lv, p in level_split(v, k).items():
            mass[lv] += p / 2
    return {str(lv): round(p, 6) for lv, p in sorted(mass.items())}


def type_target(e: data.Example) -> dict[str, float]:
    if e.type:
        return {e.type: 1.0}
    if e.type_a == e.type_b:  # cannot happen for a resolved row, but never emit a broken target
        return {e.type_a: 1.0}
    return {e.type_a: 0.5, e.type_b: 0.5}


def case(e: data.Example, tok: truncate.Tokenizer, budget: int) -> tuple[dict, bool]:
    text, cut = truncate.fit_text(e.text, tok, budget)
    row = {
        "id": e.id,
        "state": text,
        "questions": questions(),
        "gold": {
            TYPE_Q: {"probabilities": type_target(e)},
            COMPLEXITY_Q: {"probabilities": complexity_target(e.complexity_a, e.complexity_b)},
        },
    }
    return row, cut


def state_budget(tok) -> int:
    """The smallest state room Laya leaves across our questions, minus the safety margin."""
    from laya.common import state_room
    from laya.train import to_internal

    cfg = model_config()
    rooms = [
        state_room(tok, to_internal(qid, q), cfg["max_len"], cfg["head_max_len"])
        for qid, q in questions().items()
    ]
    return min(rooms) - cfg["truncation_margin"]


def base_dir() -> Path:
    """The pinned base checkpoint, downloaded once into the cache (no code files are fetched)."""
    from huggingface_hub import snapshot_download

    cfg = model_config()
    return Path(
        snapshot_download(
            cfg["base"],
            revision=cfg["base_revision"],
            local_dir=BASE_DIR,
            allow_patterns=["model.safetensors", "rl_agent_config.json", "encoder/*", "tokenizer/*"],
        )
    )


def load_tokenizer(model_dir: Path):
    from transformers import AutoTokenizer

    return AutoTokenizer.from_pretrained(str(model_dir / "tokenizer"))


def write(splits=("train", "validation"), out_dir: Path = OUT_DIR, labels: Path = data.LABELS) -> dict:
    tok = load_tokenizer(base_dir())
    budget = state_budget(tok)
    out_dir.mkdir(parents=True, exist_ok=True)
    report = {"budget_tokens": budget, "splits": {}}
    for split in splits:
        rows, cut = [], 0
        for e in data.load(split, labels=labels):
            row, was_cut = case(e, tok, budget)
            rows.append(row)
            cut += was_cut
        with (out_dir / f"{split}.jsonl").open("w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        report["splits"][split] = {"cases": len(rows), "truncated": cut}
    (out_dir / "truncation.json").write_text(
        json.dumps({"rule": "keep_ends", "ellipsis": truncate.ELLIPSIS, "budget_tokens": budget}, indent=2)
        + "\n"
    )
    return report


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--labels", type=Path, default=data.LABELS)
    args = ap.parse_args(argv)
    print(json.dumps(write(labels=args.labels), indent=2))


if __name__ == "__main__":
    main()
