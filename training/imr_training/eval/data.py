"""Join the questions (dataset/questions.jsonl) with the final labels (dataset/labels.jsonl).

Both files are tracked in git, so a fresh clone can train and evaluate without the judges' keys.
`complexity` is the flat score finalize writes (labelling/flatten.py): a prompt's place among the
balanced training prompts, 0 to 1. The judges' own numbers stay beside it for reading.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from imr_training.shared import REPO_ROOT

DATASET_DIR = REPO_ROOT / "dataset"
QUESTIONS = DATASET_DIR / "questions.jsonl"
LABELS = DATASET_DIR / "labels.jsonl"
SPLITS = ("train", "validation", "test")
FLAT = ("flat_a", "flat_b", "complexity")  # written by finalize, never by a judge


@dataclass
class Example:
    id: str
    text: str
    split: str
    pool: str  # grid, followup, short_ask or coding_agent
    complexity: float  # the flat score, 0 to 1
    flat_a: float  # where judge A's answer places the prompt on the same scale
    flat_b: float
    complexity_a: int  # the judges' own overall scores, 0 to 100
    complexity_b: int
    type: str | None  # None when the judges gave different types: trains complexity only
    type_a: str
    type_b: str
    type_hint: str


def read_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def agreed(examples: list[Example]) -> list[Example]:
    """The rows a type can be checked on: both judges gave the same one."""
    return [e for e in examples if e.type]


def load(split: str, questions: Path = QUESTIONS, labels: Path = LABELS) -> list[Example]:
    """Labelled examples of one split, in file order. Rows without an `ok` label are left out."""
    if split not in SPLITS:
        raise ValueError(f"unknown split {split!r}")
    by_id = {r["id"]: r for r in read_jsonl(labels) if r.get("status") == "ok"}
    unflat = sum(any(field not in r for field in FLAT) for r in by_id.values())
    if unflat:
        raise ValueError(
            f"{labels} has {unflat:,} answered rows without flat scores: it was not written by "
            "finalize. Run ./start_labeling.sh, then ./finalize_labeling.sh, first."
        )
    out = []
    for row in read_jsonl(questions):
        if row["split"] != split:
            continue
        lab = by_id.get(row["id"])
        if lab is None:
            continue
        out.append(
            Example(
                id=row["id"],
                text=row["text"],
                split=split,
                pool=row.get("pool", "grid"),
                complexity=float(lab["complexity"]),
                flat_a=float(lab["flat_a"]),
                flat_b=float(lab["flat_b"]),
                complexity_a=int(lab["complexity_a"]),
                complexity_b=int(lab["complexity_b"]),
                type=lab["type"],
                type_a=lab["type_a"],
                type_b=lab["type_b"],
                type_hint=row["type_hint"],
            )
        )
    return out
