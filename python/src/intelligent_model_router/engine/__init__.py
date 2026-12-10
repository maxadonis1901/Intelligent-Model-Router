"""The engine: reads a prompt and says its type and complexity, on this machine (or, if you choose,
through jev or OpenAI's Decisions API: see engine/remote.py).

    from intelligent_model_router.engine import load_engine
    engine = load_engine()                  # downloads the model once, then loads it
    engine.score("fix the navbar overlap")  # Score(type='frontend_ui', complexity=0.31, ...)

`load_engine` returns the stand-in `FakeEngine` instead when IMR_ENGINE=fake, so tests and CI never
download the model or need PyTorch.
"""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from typing import Protocol

from intelligent_model_router.engine.fake import FakeEngine
from intelligent_model_router.engine.score import BAND_NAMES, BANDS, Score, band_for
from intelligent_model_router.engine.source import (
    DEFAULT_REPO,
    DEFAULT_REVISION,
    ModelError,
    ModelSource,
    is_cached,
    resolve,
)


class Engine(Protocol):
    device: str

    def score(self, text: str) -> Score: ...
    def score_many(self, texts: Sequence[str], batch_size: int = ...) -> list[Score]: ...
    def warm_up(self) -> None: ...


def engine_kind(env: dict | None = None) -> str:
    kind = ((env if env is not None else os.environ).get("IMR_ENGINE") or "model").strip().lower()
    if kind not in ("model", "fake"):
        raise ModelError(f"IMR_ENGINE is '{kind}'; use 'model' (the default) or 'fake'")
    return kind


def load_engine(
    source: ModelSource | None = None,
    *,
    device: str | None = None,
    progress: bool = True,
    scorer: str = "local",
    env: Mapping[str, str] | None = None,
) -> Engine:
    """The engine to score with: the real model (downloaded if needed), jev or the Decisions API when
    `scorer` says so, or the fake one if asked (IMR_ENGINE=fake wins over everything)."""
    if engine_kind() == "fake":
        return FakeEngine()
    if scorer != "local":
        from intelligent_model_router.engine.remote import RemoteEngine

        return RemoteEngine(scorer, env=env)
    from intelligent_model_router.config import type_names
    from intelligent_model_router.engine.laya_engine import LayaEngine

    folder = resolve(source or ModelSource(), progress=progress)
    return LayaEngine(folder, device, expected_types=type_names())


__all__ = [
    "BANDS",
    "BAND_NAMES",
    "DEFAULT_REPO",
    "DEFAULT_REVISION",
    "Engine",
    "FakeEngine",
    "ModelError",
    "ModelSource",
    "Score",
    "band_for",
    "engine_kind",
    "is_cached",
    "load_engine",
    "resolve",
]
