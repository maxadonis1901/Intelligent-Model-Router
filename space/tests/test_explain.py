import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture
def by_profile(monkeypatch):
    monkeypatch.setenv("IMR_ENGINE", "fake")
    import explain

    return explain.routers()


def test_every_profile_answers_and_the_model_is_scored_once(by_profile, monkeypatch):
    import explain

    shared = by_profile["balanced"].engine
    calls = []
    real = shared._engine.score
    monkeypatch.setattr(shared._engine, "score", lambda t: calls.append(t) or real(t))
    answer = explain.explain("design a rate limiter that holds across three regions", by_profile)
    assert [row[0] for row in answer.profiles] == ["Balanced", "Save money", "Max savings", "Best quality"]
    assert calls == ["design a rate limiter that holds across three regions"]
    assert "Kind of work" in answer.summary and "Complexity" in answer.summary
    assert set(answer.levels) == set(explain.LEVELS)
    assert abs(sum(answer.levels.values()) - 1) < 1e-3


def test_the_chosen_profile_heads_the_answer(by_profile):
    import explain

    answer = explain.explain("thanks", by_profile, chosen="best-quality")
    assert "**Best quality** profile" in answer.summary


def test_empty_and_huge_prompts_get_a_plain_message(by_profile):
    import explain

    assert explain.explain("   ", by_profile).profiles == []
    huge = explain.explain("x" * (explain.MAX_CHARS + 1), by_profile)
    assert huge.profiles == [] and "reads up to" in huge.summary


def test_nothing_is_logged(by_profile):
    assert all(router.log is None for router in by_profile.values())
