"""The real engine: the fine-tuned Laya model, run with PyTorch on this machine.

Each prompt is cut exactly as in training when it is too long, asked the model's two questions (type,
complexity), and the complexity goes through the model's output map. The result matches the training
`Predictor` (checked by the test vectors). One engine is safe to share between threads.
"""

from __future__ import annotations

import logging
import os
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from intelligent_model_router.engine.output_map import OutputMap, OutputMapError
from intelligent_model_router.engine.score import Score, band_for
from intelligent_model_router.engine.source import ModelError, ModelFiles
from intelligent_model_router.engine.truncate import fit_text

DEVICES = ("auto", "cpu", "mps", "cuda")


def pick_device(requested: str | None = None) -> str:
    """`requested`, else IMR_DEVICE, else the best one here: CUDA, then the Mac GPU, then CPU."""
    want = (requested or os.environ.get("IMR_DEVICE") or "auto").strip().lower()
    if want not in DEVICES and not want.startswith("cuda:"):
        raise ModelError(f"unknown device '{want}'; use one of: {', '.join(DEVICES)}")
    import torch

    if want == "auto":
        if torch.cuda.is_available():
            return "cuda"
        if torch.backends.mps.is_available():
            return "mps"
        return "cpu"
    if want.startswith("cuda") and not torch.cuda.is_available():
        raise ModelError(f"device '{want}' was asked for, but PyTorch sees no CUDA GPU; use 'auto' or 'cpu'")
    if want == "mps" and not torch.backends.mps.is_available():
        raise ModelError("device 'mps' was asked for, but this machine has no usable Mac GPU; use 'cpu'")
    return want


class LayaEngine:
    """`LayaEngine(folder).score_many(texts)` gives one Score per text, in order."""

    def __init__(
        self,
        folder: str | Path,
        device: str | None = None,
        *,
        agent: Any = None,
        tokenizer: Any = None,
        expected_types: Sequence[str] | None = None,
    ):
        folder = Path(folder)
        self.files = ModelFiles.read(folder)
        if expected_types is not None and list(expected_types) != self.files.type_names:
            raise ModelError(
                f"{folder}: this model's types are not the ones this library knows; install the library "
                f"version made for this model"
            )
        try:
            self.output_map = OutputMap.load(folder)
        except OutputMapError as err:
            raise ModelError(str(err)) from err
        if agent is None:
            self.device = pick_device(device)
            agent = _load_agent(folder, self.device)
        else:
            self.device = device or "injected"
        if tokenizer is None:
            from transformers import AutoTokenizer

            tokenizer = AutoTokenizer.from_pretrained(str(folder / "tokenizer"))
        self.folder = folder
        self._agent = agent
        self._tok = tokenizer
        self._lock = threading.Lock()

    def score(self, text: str) -> Score:
        return self.score_many([text])[0]

    def score_many(self, texts: Sequence[str], batch_size: int = 32) -> list[Score]:
        if isinstance(texts, str):
            raise TypeError("score_many takes a list of prompts; use score() for one")
        texts = list(texts)
        for t in texts:
            if not isinstance(t, str):
                raise TypeError(f"prompts must be text, got {type(t).__name__}")
        if not texts:
            return []
        f = self.files
        # The tokenizer is not safe to share between threads either, so it runs under the lock too.
        with self._lock:
            fitted = [fit_text(t, self._tok, f.budget, f.ellipsis) for t in texts]
            results = self._agent.predict_batch([s for s, _ in fitted], f.questions, batch_size=batch_size)
        if len(results) != len(fitted):
            raise ModelError(f"the model answered {len(results)} of {len(fitted)} prompts")
        return [self._read(r, cut) for r, (_, cut) in zip(results, fitted, strict=True)]

    def warm_up(self) -> None:
        """Score one short prompt so the first real one is not slowed by start-up work on the GPU."""
        self.score("hello")

    def _read(self, result: dict, cut: bool) -> Score:
        try:
            t = result["answers"]["type"]
            c = result["answers"]["complexity"]
            levels = self.files.levels
            raw = min(max(float(c["score"]) / (levels - 1), 0.0), 1.0)
            probs = c.get("probabilities") or {}
            level_probabilities = tuple(float(probs.get(str(i), 0.0)) for i in range(levels))
            complexity = self.output_map(raw)
            return Score(
                type=str(t["choice"]),
                type_confidence=float(t["answer_confidence"]),
                complexity=round(complexity, 4),
                complexity_raw=round(raw, 4),
                band=band_for(complexity),
                cut=cut,
                level_probabilities=level_probabilities,
            )
        except (KeyError, TypeError, ValueError) as err:
            raise ModelError(f"the model's answer was not in the expected shape ({err!r})") from err


# Loggers whose notes mean nothing to a person routing prompts. On macOS, PyTorch warns on import that
# "Redirects are currently not supported", which would print above every `imr route`. The tokenizer
# warns that a long prompt is longer than the model reads (imr keeps its start and end on purpose) and
# about a cleanup setting that does not apply to it.
QUIET_LOGGERS = (
    "torch.distributed.elastic.multiprocessing.redirects",
    "transformers.tokenization_utils_base",
    "transformers.tokenization_utils_tokenizers",
)


def quiet_library_notes() -> None:
    for name in QUIET_LOGGERS:
        logging.getLogger(name).setLevel(logging.ERROR)


def _load_agent(folder: Path, device: str) -> Any:
    quiet_library_notes()
    try:
        import laya
    except ImportError as err:  # pragma: no cover - laya is a dependency
        raise ModelError(
            f"laya (and PyTorch) could not be imported ({err}). "
            f"Reinstall with: pip install -U intelligent-model-router"
        ) from err
    try:
        return laya.load(str(folder), device=device, vegaml=False)
    except Exception as err:
        raise ModelError(
            f"could not load the model from {folder} on {device} ({type(err).__name__}: {err})"
        ) from err
