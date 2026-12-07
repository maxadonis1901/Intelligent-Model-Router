"""The engine with a scripted model in place of the real one, the fake engine, and load_engine."""

from __future__ import annotations

import threading

import pytest
from conftest import RAW_POINTS, ScriptedAgent, WordTokenizer, write_model_folder

from intelligent_model_router.config import type_names
from intelligent_model_router.engine import FakeEngine, ModelError, Score, engine_kind, load_engine
from intelligent_model_router.engine.laya_engine import (
    QUIET_LOGGERS,
    LayaEngine,
    pick_device,
    quiet_library_notes,
)
from intelligent_model_router.engine.output_map import OutputMap


@pytest.fixture
def engine(model_folder):
    return LayaEngine(model_folder, agent=ScriptedAgent(), tokenizer=WordTokenizer())


def test_scores_one_prompt(engine):
    s = engine.score("fix this L2")
    assert isinstance(s, Score)
    assert s.type == "debugging"
    assert s.type_confidence == 0.87
    assert s.complexity_raw == 0.5
    assert s.complexity == round(OutputMap(tuple(RAW_POINTS))(0.5), 4)
    assert s.band == "moderate"
    assert not s.cut
    assert s.level_probabilities == (0.0, 0.0, 1.0, 0.0, 0.0)


def test_raw_score_goes_through_the_output_map(engine):
    low, high = engine.score_many(["L1.4", "L2.6"])
    # raw 0.35 and 0.65 sit inside the bunched middle; the map spreads them apart.
    assert low.complexity_raw == 0.35 and high.complexity_raw == 0.65
    assert low.complexity < 0.35 and high.complexity > 0.65


def test_raw_score_is_clamped_to_the_scale(engine):
    s = engine.score("L4.0")
    assert s.complexity_raw == 1.0 and s.complexity == 1.0 and s.band == "expert"


def test_many_prompts_keep_their_order(engine):
    texts = [f"L{lvl}" for lvl in (0, 4, 2, 1, 3)]
    assert [s.complexity_raw for s in engine.score_many(texts)] == [0.0, 1.0, 0.5, 0.25, 0.75]


def test_long_prompt_is_cut_before_the_model_reads_it(model_folder):
    agent = ScriptedAgent()
    eng = LayaEngine(model_folder, agent=agent, tokenizer=WordTokenizer())
    long = "L3 " + " ".join(f"w{i}" for i in range(300))
    s = eng.score(long)
    assert s.cut
    read = agent.seen[-1][0]
    assert read.startswith("L3 w0") and " … " in read and read.endswith("w299")
    assert len(WordTokenizer().encode(read)) <= 40


def test_empty_list_gives_empty_answer_without_asking_the_model(model_folder):
    agent = ScriptedAgent()
    eng = LayaEngine(model_folder, agent=agent, tokenizer=WordTokenizer())
    assert eng.score_many([]) == []
    assert agent.seen == []


def test_a_bare_string_is_refused(engine):
    with pytest.raises(TypeError, match="list of prompts"):
        engine.score_many("hello")


def test_prompts_that_are_not_text_are_refused(engine):
    with pytest.raises(TypeError, match="must be text, got NoneType"):
        engine.score_many(["ok", None])


def test_any_sequence_of_prompts_works(engine):
    assert [s.complexity_raw for s in engine.score_many(("L0", "L4"))] == [0.0, 1.0]


def test_model_answering_too_few_is_an_error(model_folder):
    class Short(ScriptedAgent):
        def predict_batch(self, states, questions, batch_size=None):
            return super().predict_batch(states, questions)[:-1]

    eng = LayaEngine(model_folder, agent=Short(), tokenizer=WordTokenizer())
    with pytest.raises(ModelError, match="answered 1 of 2"):
        eng.score_many(["a", "b"])


def test_model_answer_in_the_wrong_shape_is_an_error(model_folder):
    class Odd(ScriptedAgent):
        def predict_batch(self, states, questions, batch_size=None):
            return [{"answers": {"type": {}}} for _ in states]

    eng = LayaEngine(model_folder, agent=Odd(), tokenizer=WordTokenizer())
    with pytest.raises(ModelError, match="expected shape"):
        eng.score("a")


def test_a_model_with_other_types_is_refused(tmp_path):
    folder = write_model_folder(tmp_path / "m", types=["a", "b"])
    with pytest.raises(ModelError, match="types are not the ones"):
        LayaEngine(folder, agent=ScriptedAgent(), tokenizer=WordTokenizer(), expected_types=type_names())


def test_one_engine_can_be_shared_between_threads(model_folder):
    class Watcher(ScriptedAgent):
        inside = 0
        most = 0

        def predict_batch(self, states, questions, batch_size=None):
            Watcher.inside += 1
            Watcher.most = max(Watcher.most, Watcher.inside)
            try:
                threading.Event().wait(0.002)
                return super().predict_batch(states, questions)
            finally:
                Watcher.inside -= 1

    eng = LayaEngine(model_folder, agent=Watcher(), tokenizer=WordTokenizer())
    results: list[Score] = []
    threads = [threading.Thread(target=lambda: results.append(eng.score("L1"))) for _ in range(16)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(results) == 16 and Watcher.most == 1


# ---- devices ------------------------------------------------------------------------------------


def test_unknown_device_is_refused():
    with pytest.raises(ModelError, match="unknown device"):
        pick_device("tpu")


def test_cpu_is_always_available():
    assert pick_device("cpu") == "cpu"


def test_device_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("IMR_DEVICE", "CPU")
    assert pick_device() == "cpu"


def test_auto_picks_a_real_device():
    assert pick_device("auto") in ("cuda", "mps", "cpu")


# ---- the fake engine ----------------------------------------------------------------------------


def test_fake_engine_is_repeatable_and_records_calls():
    eng = FakeEngine()
    prompts = ["hi", "design a distributed lock-free queue across the entire service"]
    a = eng.score_many(prompts)
    b = eng.score_many(prompts)
    assert a == b
    assert a[0].complexity < a[1].complexity
    assert a[1].type == "architecture_planning"
    assert eng.calls == [prompts, prompts]


def test_fake_engine_types_are_real_types():
    eng = FakeEngine()
    prompts = ["fix this crash", "write a pytest", "add css", "translate to French", "hello there"]
    assert {s.type for s in eng.score_many(prompts)} <= set(type_names())


def test_fake_engine_gives_the_answers_it_was_told():
    fixed = Score("security", 0.4, 0.95, 0.9, "expert")
    eng = FakeEngine({"hi": 0.05, "plan it": ("architecture_planning", 0.9), "audit": fixed})
    hi, plan, audit = eng.score_many(["hi", "plan it", "audit"])
    assert (hi.complexity, hi.band) == (0.05, "trivial")
    assert (plan.type, plan.complexity, plan.band) == ("architecture_planning", 0.9, "expert")
    assert audit is fixed


def test_fake_engine_default_type():
    eng = FakeEngine(default_type="data_sql")
    assert {s.type for s in eng.score_many(["fix this crash", "hi"])} == {"data_sql"}


def test_fake_engine_refuses_a_bare_string():
    with pytest.raises(TypeError):
        FakeEngine().score_many("hi")


# ---- load_engine --------------------------------------------------------------------------------


def test_load_engine_gives_the_fake_one_when_asked(monkeypatch):
    monkeypatch.setenv("IMR_ENGINE", "fake")
    assert isinstance(load_engine(), FakeEngine)


def test_engine_kind_refuses_unknown_values():
    assert engine_kind({}) == "model"
    assert engine_kind({"IMR_ENGINE": " Fake "}) == "fake"
    with pytest.raises(ModelError, match="IMR_ENGINE"):
        engine_kind({"IMR_ENGINE": "onnx"})


def test_fake_engine_refuses_prompts_that_are_not_text():
    with pytest.raises(TypeError, match="got NoneType"):
        FakeEngine().score_many([None])


def test_library_notes_are_quiet_before_the_model_loads():
    """PyTorch's "Redirects are currently not supported in MacOs" would print above every route."""
    import logging

    name = QUIET_LOGGERS[0]
    logging.getLogger(name).setLevel(logging.NOTSET)
    quiet_library_notes()
    assert not logging.getLogger(name).isEnabledFor(logging.WARNING)
