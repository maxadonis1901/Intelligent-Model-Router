"""The real model, scored by the library, against what the training Predictor said (vectors/).

Runs only where the pinned model is already downloaded (it never downloads). Same type and a complexity
within 0.01 for every prompt. A different type is accepted only on a true tie: when the model, on this
machine, gives the expected type a probability within 0.01 of its top choice (CPU and GPU arithmetic
differ in the last digits, which can swap two types the model rates equally). Skip with
IMR_SKIP_MODEL_TESTS=1.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from intelligent_model_router.config import type_names
from intelligent_model_router.engine import ModelSource, is_cached
from intelligent_model_router.engine.source import DEFAULT_REVISION

VECTORS = json.loads((Path(__file__).parent / "vectors" / "engine-vectors.json").read_text(encoding="utf-8"))
TOLERANCE = 0.01

folder = None if os.environ.get("IMR_SKIP_MODEL_TESTS") else is_cached(ModelSource(offline=True))
needs_model = pytest.mark.skipif(folder is None, reason="the pinned model is not downloaded here")


def test_vectors_were_made_for_the_pinned_model():
    assert VECTORS["model_revision"] == DEFAULT_REVISION
    assert len(VECTORS["vectors"]) == 200
    assert {v["pool"] for v in VECTORS["vectors"]} == {
        "grid",
        "coding_agent",
        "short_ask",
        "followup",
        "edge",
    }
    assert sum(v["expected"]["cut"] for v in VECTORS["vectors"]) >= 20


@pytest.fixture(scope="module")
def engine():
    from intelligent_model_router.engine.laya_engine import LayaEngine

    return LayaEngine(folder, expected_types=type_names())


@pytest.fixture(scope="module")
def scored(engine):
    return engine.score_many([v["text"] for v in VECTORS["vectors"]])


def _is_tie(engine, text: str, expected: str) -> bool:
    from intelligent_model_router.engine.truncate import fit_text

    f = engine.files
    fitted, _ = fit_text(text, engine._tok, f.budget, f.ellipsis)
    probs = engine._agent.predict_batch([fitted], f.questions)[0]["answers"]["type"]["probabilities"]
    return max(probs.values()) - probs[expected] <= TOLERANCE


@needs_model
def test_library_matches_training_on_every_vector(engine, scored):
    wrong = []
    for v, s in zip(VECTORS["vectors"], scored, strict=True):
        e = v["expected"]
        if (
            (s.type != e["type"] and not _is_tie(engine, v["text"], e["type"]))
            or abs(s.complexity - e["complexity"]) > TOLERANCE
            or abs(s.complexity_raw - e["complexity_raw"]) > TOLERANCE
            or s.cut != e["cut"]
        ):
            wrong.append((v["id"], e, s.as_dict()))
    assert not wrong, f"{len(wrong)} of {len(scored)} differ; first: {wrong[0]}"


@needs_model
def test_bands_and_confidence_match_where_not_on_an_edge(scored):
    for v, s in zip(VECTORS["vectors"], scored, strict=True):
        e = v["expected"]
        assert abs(s.type_confidence - e["type_confidence"]) <= TOLERANCE
        near_edge = any(abs(e["complexity"] - edge) <= TOLERANCE for edge in (0.2, 0.4, 0.6, 0.8))
        if not near_edge:
            assert s.band == e["band"], v["id"]


@needs_model
def test_level_probabilities_are_a_distribution(scored):
    for s in scored:
        assert len(s.level_probabilities) == 5
        assert sum(s.level_probabilities) == pytest.approx(1.0, abs=1e-3)


@needs_model
def test_setup_shows_the_scores_this_model_gives(engine):
    # `imr setup` shows its five prompts from stored scores; they must be the pinned model's own.
    from intelligent_model_router.cli.setup import SAMPLE_SCORES

    stored = SAMPLE_SCORES[DEFAULT_REVISION]
    for text, score in zip(stored, engine.score_many(list(stored)), strict=True):
        assert score.type == stored[text].type, text
        assert abs(score.complexity - stored[text].complexity) <= TOLERANCE, text
        assert score.band == stored[text].band, text
