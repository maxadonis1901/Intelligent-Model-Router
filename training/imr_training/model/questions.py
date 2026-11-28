"""The two questions every prompt is asked (docs/SPEC.md Step 3, "Fine-tune Laya").

Type is a `choice` over the 24 type names (names only: descriptions would overflow Laya's
192-token head budget; the 24 names alone take 104 tokens and none is cut).
Complexity is a `score` with one level per rubric band; Laya's score is the expected level, so `score / (K - 1)` is the 0-1 complexity.
"""

from __future__ import annotations

from imr_training.shared import project, type_names

TYPE_Q = "type"
COMPLEXITY_Q = "complexity"

LEVEL_TEXT = {
    "trivial": "trivial: greetings, one fact, simple rewording, one-step arithmetic",
    "simple": "simple: short explanations, routine edits, a basic function",
    "moderate": "moderate: several steps with standard methods, a typical feature or script",
    "hard": "hard: non-obvious debugging, multi-file changes, proofs, expert analysis",
    "expert": "expert: novel algorithms or architecture, research-level problems",
}


def model_config() -> dict:
    return project()["model"]


def score_levels() -> int:
    k = model_config()["score_levels"]
    bands = [b["name"] for b in project()["complexity_bands"]]
    if k != len(bands):
        raise AssertionError("one score level per rubric band")
    return k


def questions() -> dict:
    """Laya question definitions keyed by question id."""
    bands = [b["name"] for b in project()["complexity_bands"]]
    return {
        TYPE_Q: {
            "type": "choice",
            "instructions": "What type of request is this?",
            "criteria": type_names(),
        },
        COMPLEXITY_Q: {
            "type": "score",
            "instructions": "How complex is this request?",
            "criteria": [LEVEL_TEXT[b] for b in bands],
        },
    }
