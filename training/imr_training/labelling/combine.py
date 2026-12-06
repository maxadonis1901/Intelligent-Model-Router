"""Put two judges' labels for one prompt side by side (owner decision 2026-11-27, docs/DECISIONS.md).

Nothing is resolved here. Both judges' answers are kept in full: type, overall score, the five
criteria (prompt v4) and the reason (v4r). `raw_complexity` is the plain mean of the two overall
scores, 0 to 1, kept for reading; the complexity training uses is set later, on the whole dataset
at once (finalize.py, flatten.py). The type is kept only when both judges give the same one;
otherwise it is None with type_agreed false. There is no tie-break and no manual review.
"""

from __future__ import annotations

from .parse import Label


def one_judge(label: Label | None, side: str) -> dict:
    """What judge `side` ("a" or "b") said, as plain JSON values; None where it gave no usable answer."""
    return {
        f"type_{side}": label.type if label else None,
        f"complexity_{side}": label.overall if label else None,
        f"criteria_{side}": list(label.criteria) if label and label.criteria else None,
        f"reason_{side}": label.reason if label else None,
    }


def combine(a: Label, b: Label) -> dict:
    """a is judge A's label (Claude), b is judge B's (OpenAI)."""
    agreed = a.type == b.type
    return {
        "raw_complexity": (a.overall + b.overall) / 200,
        "type": a.type if agreed else None,
        "type_agreed": agreed,
        **one_judge(a, "a"),
        **one_judge(b, "b"),
    }
