"""Join the questions (dataset/questions.jsonl) with the final labels (dataset/labels.jsonl).

Both files are tracked in git, so a fresh clone can train and evaluate without the judges' keys.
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


@dataclass
class Example:
    id: str
    text: str
    split: str
    complexity: float
    complexity_a: int
    complexity_b: int
    type: str | None  # None when the judges gave different types: left out of type training
    type_a: str
    type_b: str
    type_hint: str


def read_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def agreed(examples: list[Example]) -> list[Example]:
    """The rows training and evaluation use: both judges gave the same type."""
    return [e for e in examples if e.type]


def load(split: str, questions: Path = QUESTIONS, labels: Path = LABELS) -> list[Example]:
    """Labelled examples of one split, in file order. Rows without an `ok` label are left out."""
    if split not in SPLITS:
        raise ValueError(f"unknown split {split!r}")
    by_id = {r["id"]: r for r in read_jsonl(labels) if r.get("status") == "ok"}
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
                complexity=float(lab["complexity"]),
                complexity_a=int(lab["complexity_a"]),
                complexity_b=int(lab["complexity_b"]),
                type=lab["type"],
                type_a=lab["type_a"],
                type_b=lab["type_b"],
                type_hint=row["type_hint"],
            )
        )
    return out
