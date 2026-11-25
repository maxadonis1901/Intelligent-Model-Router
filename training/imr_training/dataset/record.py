"""The dataset record (docs/SPEC.md, Step 1, "Record schema")."""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field

LEVELS = ("L1", "L2", "L3", "L4", "L5")
SPLITS = ("train", "validation", "test", "gold")
REPUBLISH = ("prompts may be republished", "recipe only")


@dataclass
class Record:
    text: str
    type_hint: str
    level_hint: str
    source: str
    source_id: str
    source_url: str
    licence: str
    synthetic: bool = False
    split: str | None = None
    id: str = ""
    # Not part of the published schema: kept for sampling, attribution and reporting.
    extra: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.level_hint not in LEVELS:
            raise ValueError(f"bad level_hint {self.level_hint!r}")
        if not self.id:
            self.id = make_id(self.source, self.source_id)

    def to_row(self, *, with_extra: bool = True) -> dict:
        row = asdict(self)
        if not with_extra:
            row.pop("extra")
        return row


def make_id(source: str, source_id: str) -> str:
    """Stable id from the source and its own id: the same row always gets the same id."""
    return "imr-" + hashlib.blake2b(f"{source}\x00{source_id}".encode(), digest_size=8).hexdigest()
