"""A stand-in engine for tests and CI: no download, no PyTorch, instant, and always the same answer.

It is not a model. It guesses the type from a few keywords and the complexity from length and a few
words that usually mean a bigger job, so routing code can be tested end to end. Set `IMR_ENGINE=fake`
to make the command line and the proxy use it, e.g. in your own integration tests. Exact answers for
chosen prompts can be given with `FakeEngine({"hi": 0.05, "design a database": ("architecture_planning",
0.9)})`.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence

from intelligent_model_router.engine.score import BANDS, Score, band_for

_TYPE_WORDS: tuple[tuple[str, str], ...] = (
    ("debugging", r"\b(bug|error|crash|traceback|exception|fails?|failing|broken|fix)\b"),
    ("testing", r"\b(tests?|pytest|unit test|mock)\b"),
    ("security", r"\b(security|vulnerab\w*|xss|csrf|injection|auth\w*|secret)\b"),
    ("architecture_planning", r"\b(architecture|design|plan|migrat\w*|scal\w*)\b"),
    ("frontend_ui", r"\b(css|html|react|button|layout|navbar|ui)\b"),
    ("devops_shell", r"\b(docker|kubernetes|deploy\w*|bash|shell|ci)\b"),
    ("data_sql", r"\b(sql|query|database|table|postgres)\b"),
    ("math_quant", r"\b(prove|integral|equation|probability|\d+\s*[-+*/]\s*\d+)\b"),
    ("writing_editing", r"\b(rewrite|essay|email|proofread|edit this)\b"),
    ("translation", r"\b(translate|translation)\b"),
    ("summarization", r"\b(summari[sz]e|tl;?dr)\b"),
    ("backend_logic", r"\b(api|endpoint|function|class|implement)\b"),
)
_HARD_WORDS = re.compile(
    r"\b(design|architecture|concurren\w*|distributed|prove|optimi[sz]e|refactor|migrat\w*|lock-free|"
    r"race condition|across|entire|security)\b",
    re.I,
)

Answer = float | tuple[str, float] | Score


def _guess(text: str) -> Score:
    lower = text.lower()
    kind = next((name for name, pattern in _TYPE_WORDS if re.search(pattern, lower)), "conversation")
    words = len(text.split())
    raw = min(1.0, math.log1p(words) / math.log1p(400))
    raw = min(1.0, raw + 0.12 * len(_HARD_WORDS.findall(text)))
    return _make(kind, raw)


def _make(kind: str, complexity: float, confidence: float = 0.9) -> Score:
    complexity = round(min(max(float(complexity), 0.0), 1.0), 4)
    band = band_for(complexity)
    probs = tuple(0.8 if name == band else 0.2 / (len(BANDS) - 1) for name, _ in BANDS)
    return Score(kind, confidence, complexity, complexity, band, False, probs)


class FakeEngine:
    """Same interface as the real engine. `calls` records every batch it was asked to score."""

    device = "fake"

    def __init__(self, answers: Mapping[str, Answer] | None = None, default_type: str | None = None):
        self.answers = dict(answers or {})
        self.default_type = default_type
        self.calls: list[list[str]] = []

    def score(self, text: str) -> Score:
        return self.score_many([text])[0]

    def score_many(self, texts: Sequence[str], batch_size: int = 32) -> list[Score]:
        if isinstance(texts, str):
            raise TypeError("score_many takes a list of prompts; use score() for one")
        texts = list(texts)
        for t in texts:
            if not isinstance(t, str):
                raise TypeError(f"prompts must be text, got {type(t).__name__}")
        self.calls.append(texts)
        return [self._one(t) for t in texts]

    def warm_up(self) -> None:
        pass

    def _one(self, text: str) -> Score:
        given = self.answers.get(text)
        if isinstance(given, Score):
            return given
        guess = _guess(text)
        kind = self.default_type or guess.type
        if isinstance(given, tuple):
            return _make(given[0], given[1])
        if given is not None:
            return _make(kind, float(given))
        return _make(kind, guess.complexity) if self.default_type else guess
