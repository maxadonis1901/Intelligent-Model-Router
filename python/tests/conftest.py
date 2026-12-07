"""Shared test helpers: a tiny tokenizer, a model folder with no weights, and a scripted model."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pytest

from intelligent_model_router.config import type_names

REPO = Path(__file__).resolve().parents[2]
IN_REPO = (REPO / "project.json").is_file()
# The fake programs some tests start are shell scripts, and Windows has no owner-only file modes.
posix_only = pytest.mark.skipif(os.name == "nt", reason="needs a POSIX shell and file modes")


class WordTokenizer:
    """Each word, and each run of spaces, is one token. Decoding joins them back exactly."""

    def __init__(self):
        self.vocab: dict[str, int] = {}
        self.words: list[str] = []

    def encode(self, text: str, add_special_tokens: bool = True) -> list[int]:
        ids = []
        for piece in re.findall(r"\s+|\S+", text):
            if piece not in self.vocab:
                self.vocab[piece] = len(self.words)
                self.words.append(piece)
            ids.append(self.vocab[piece])
        return ids

    def decode(self, ids: list[int], skip_special_tokens: bool = False) -> str:
        return "".join(self.words[i] for i in ids)


LEVELS = [
    "trivial: greetings",
    "simple: short explanations",
    "moderate: several steps",
    "hard: many parts",
    "expert: research level",
]
# A bunched raw spread, as a real model gives: most raw scores fall between 0.3 and 0.7.
RAW_POINTS = [0.0, *[0.3 + 0.4 * i / 18 for i in range(19)], 1.0]


def write_model_folder(folder: Path, *, types: list[str] | None = None, budget: int = 40) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    questions = {
        "type": {"type": "choice", "instructions": "What type?", "criteria": types or type_names()},
        "complexity": {"type": "score", "instructions": "How complex?", "criteria": LEVELS},
    }
    (folder / "questions.json").write_text(json.dumps(questions))
    (folder / "truncation.json").write_text(
        json.dumps({"rule": "keep_ends", "ellipsis": " … ", "budget_tokens": budget})
    )
    (folder / "output_map.json").write_text(json.dumps({"raw": RAW_POINTS}))
    (folder / "rl_agent_config.json").write_text("{}")
    (folder / "model.safetensors").write_bytes(b"")
    for sub, name in (("tokenizer", "tokenizer.json"), ("encoder", "config.json")):
        (folder / sub).mkdir(exist_ok=True)
        (folder / sub / name).write_text("{}")
    return folder


class ScriptedAgent:
    """Answers like laya's Agent.predict_batch: the expected level is read from the text, e.g. 'L2.5'."""

    def __init__(self):
        self.seen: list[list[str]] = []

    def predict_batch(self, states, questions, batch_size=None):
        self.seen.append(list(states))
        out = []
        for s in states:
            m = re.search(r"L(\d(?:\.\d+)?)", s)
            level = float(m.group(1)) if m else 0.0
            probs = {str(i): (1.0 if i == round(level) else 0.0) for i in range(5)}
            out.append(
                {
                    "answers": {
                        "type": {"choice": "debugging", "answer_confidence": 0.87, "confidence": 0.5},
                        "complexity": {"score": level, "probabilities": probs, "confidence": 0.6},
                    },
                    "usage": {},
                }
            )
        return out


@pytest.fixture
def model_folder(tmp_path: Path) -> Path:
    return write_model_folder(tmp_path / "model")


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory) -> None:
    """No test reads or writes the settings, log or state of the person running the tests."""
    for name in [n for n in os.environ if n.startswith("IMR_") and n != "IMR_SKIP_MODEL_TESTS"]:
        monkeypatch.delenv(name)
    home = tmp_path_factory.mktemp("imr-home")
    monkeypatch.setenv("IMR_CONFIG_HOME", str(home / "config"))
    monkeypatch.setenv("IMR_STATE_HOME", str(home / "state"))
