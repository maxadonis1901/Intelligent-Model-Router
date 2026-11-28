"""Turn two judges' labels into one training label (owner decision 2026-11-27, docs/DECISIONS.md).

complexity = (a + b) / 200. The type is kept only when both judges give the same one; otherwise it is
None with type_agreed false, and training leaves the row out. There is no tie-break and no manual review.
"""

from __future__ import annotations


def combine(a: tuple[str, int], b: tuple[str, int]) -> dict:
    """a and b are (type, complexity 0-100) from judge A (Claude) and judge B (OpenAI)."""
    (type_a, cx_a), (type_b, cx_b) = a, b
    agreed = type_a == type_b
    return {
        "complexity": (cx_a + cx_b) / 200,
        "complexity_a": cx_a,
        "complexity_b": cx_b,
        "type": type_a if agreed else None,
        "type_a": type_a,
        "type_b": type_b,
        "type_agreed": agreed,
    }
