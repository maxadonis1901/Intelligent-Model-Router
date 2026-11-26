"""Join the dataset splits (data/build) with the combined labels (artifacts/labels/labels.jsonl)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from imr_training.shared import REPO_ROOT

BUILD_DIR = REPO_ROOT / "data" / "build"
LABELS = REPO_ROOT / "artifacts" / "labels" / "labels.jsonl"
SPLITS = ("train", "validation", "test")


@dataclass
class Example:
    id: str
    text: str
    split: str
    complexity: float
    complexity_a: int
    complexity_b: int
    type: str | None  # None when the judges disagreed and neither matched type_hint
    type_a: str
    type_b: str
    type_hint: str


def read_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def load(split: str, build_dir: Path = BUILD_DIR, labels: Path = LABELS) -> list[Example]:
    """Labelled examples of one split, in file order. Rows without an `ok` label are left out."""
    if split not in SPLITS:
        raise ValueError(f"unknown split {split!r}")
    by_id = {r["id"]: r for r in read_jsonl(labels) if r.get("status") == "ok"}
    out = []
    for row in read_jsonl(build_dir / f"{split}.jsonl"):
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
