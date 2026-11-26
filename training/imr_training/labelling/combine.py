"""Turn two judges' labels into one training label (docs/SPEC.md Step 2, "Complexity label", "Type label")."""

from __future__ import annotations


def combine(type_hint: str, a: tuple[str, int], b: tuple[str, int]) -> dict:
    """a and b are (type, complexity 0-100) from judge A (Claude) and judge B (OpenAI).

    complexity is (a + b) / 200. Type: agreement wins; otherwise the judge that matches type_hint;
    otherwise no single type, both kept, type_agreed false.
    """
    (type_a, cx_a), (type_b, cx_b) = a, b
    if type_a == type_b:
        label, source = type_a, "judges_agree"
    elif type_hint in (type_a, type_b):
        label, source = type_hint, "type_hint"
    else:
        label, source = None, "unresolved"
    return {
        "complexity": (cx_a + cx_b) / 200,
        "complexity_a": cx_a,
        "complexity_b": cx_b,
        "type": label,
        "type_a": type_a,
        "type_b": type_b,
        "type_agreed": label is not None,
        "type_source": source,
    }
