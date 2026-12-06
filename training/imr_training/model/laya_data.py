"""Labelled splits -> Laya training JSONL (docs/SPEC.md Step 3; mapping in docs/DECISIONS.md).

One case per prompt both judges answered. Two questions, targets through `gold.<qid>.probabilities`:
- type: one-hot on the type both judges gave. Where they gave different types the case has no type
  target and teaches complexity only (docs/DECISIONS.md, 2026-12-05).
- complexity: centred on the flat score c (labelling/flatten.py). Half the mass sits at c - w and
  half at c + w, each split linearly between its two neighbouring levels of [0, K-1], where w is
  half the gap between the places the two judges gave the prompt, kept inside 0 to 1. The expected
  level is always c times K-1; the further apart the judges, the wider the target.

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


def complexity_target(a: float, b: float, k: int | None = None) -> dict[str, float]:
    """Half the mass at a and half at b (both 0 to 100), on the level scale."""
    k = k or score_levels()
    mass: Counter = Counter()
    for v in (a, b):
        for lv, p in level_split(v, k).items():
            mass[lv] += p / 2
    return {str(lv): round(p, 6) for lv, p in sorted(mass.items())}


def flat_target(e: data.Example, k: int | None = None) -> dict[str, float]:
    """The complexity target: centred on the flat score, as wide as the judges are apart."""
    c = e.complexity
    w = min(abs(e.flat_a - e.flat_b) / 2, c, 1 - c)
    low, high = (min(max(100 * v, 0.0), 100.0) for v in (c - w, c + w))
    return complexity_target(low, high, k)


def type_target(e: data.Example) -> dict[str, float]:
    if not e.type:
        raise ValueError(f"{e.id}: the judges gave different types; this row teaches complexity only")
    return {e.type: 1.0}


def trainable(examples: list[data.Example]) -> tuple[list[data.Example], int]:
    """Every row trains (all were answered by both judges), and how many of them teach complexity only."""
    return list(examples), sum(not e.type for e in examples)


def check_options(tok) -> dict:
    """Stop if Laya would cut any option or give two options the same tokens.

    Laya caps the option list at `head_max_len` tokens; past that it trims every option and two
    type names can collapse into one span, which nothing downstream notices.
    """
    from laya.common import build_head
    from laya.train import to_internal

    cfg = model_config()
    out = {}
    for qid, q in questions().items():
        ids, _, stats = build_head(tok, to_internal(qid, q), cfg["head_max_len"])
        if stats["tokens_per_option"] is not None or stats["options_distinct"] < stats["options"]:
            raise SystemExit(
                f"Laya would cut the options of question '{qid}': {stats}. "
                "Shorten the option texts (schema/types.json names) before training."
            )
        out[qid] = {"head_tokens": len(ids), "options": stats["options"]}
    return out


def case(e: data.Example, tok: truncate.Tokenizer, budget: int) -> tuple[dict, bool]:
    """One Laya training row: always a complexity target, and a type target when the judges agreed."""
    text, cut = truncate.fit_text(e.text, tok, budget)
    gold = {COMPLEXITY_Q: {"probabilities": flat_target(e)}}
    if e.type:
        gold = {TYPE_Q: {"probabilities": type_target(e)}} | gold
    return {"id": e.id, "state": text, "questions": questions(), "gold": gold}, cut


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
    heads = check_options(tok)
    budget = state_budget(tok)
    out_dir.mkdir(parents=True, exist_ok=True)
    report = {"budget_tokens": budget, "heads": heads, "splits": {}}
    for split in splits:
        rows, cut = [], 0
        examples, complexity_only = trainable(data.load(split, labels=labels))
        for e in examples:
            row, was_cut = case(e, tok, budget)
            rows.append(row)
            cut += was_cut
        with (out_dir / f"{split}.jsonl").open("w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        report["splits"][split] = {"cases": len(rows), "truncated": cut, "complexity_only": complexity_only}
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
