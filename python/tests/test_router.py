"""The Python API: `Router`, `Route` and how settings, the engine and the log come together."""

from __future__ import annotations

import json
import logging
import threading

import pytest

from intelligent_model_router import ConfigError, DecisionLog, Route, Router
from intelligent_model_router.engine import FakeEngine, Score
from intelligent_model_router.router import new_id

ANSWERS = {
    "design the payment service": ("architecture_planning", 0.95),
    "refactor the auth module": ("backend_logic", 0.75),
    "fix the navbar overlap": ("frontend_ui", 0.31),
    "what does ls do": ("devops_shell", 0.1),
}
ROUTE_KEYS = {
    "id", "model", "model_id", "effort", "reason", "decided_by", "type", "type_confidence", "score", "level",
    "complexity_confidence", "cut", "unsure", "followup", "kept", "pinned", "rule", "fell_back_from",
    "session", "elapsed_ms", "error", "steps",
}  # fmt: skip


def router(settings: dict | None = None, **kw) -> Router:
    return Router(settings or {}, engine=kw.pop("engine", None) or FakeEngine(ANSWERS), **kw)


class Broken:
    """An engine that cannot run, as when the model cannot be downloaded."""

    device = "broken"

    def __init__(self) -> None:
        self.calls = 0

    def score(self, text: str) -> Score:
        return self.score_many([text])[0]

    def score_many(self, texts, batch_size: int = 32) -> list[Score]:
        del texts, batch_size
        self.calls += 1
        raise RuntimeError("no model")

    def warm_up(self) -> None:
        raise RuntimeError("no model")


# ---- route -------------------------------------------------------------------------------------


def test_route():
    r = router().route("fix the navbar overlap")
    assert isinstance(r, Route)
    assert (r.model, r.type, r.level, r.decided_by) == ("sonnet", "frontend_ui", "simple", "tiers")
    assert r.score == pytest.approx(0.31)
    assert r.model_id.startswith("claude-")
    assert r.reason.startswith("frontend ui, 0.31 simple")
    assert str(r) == f"sonnet: {r.reason}"
    assert len(r.id) == 12
    assert r.details is not None and r.details.type == "frontend_ui"
    assert (r.followup, r.kept, r.pinned, r.session, r.error) == (False, False, False, None, None)


def test_the_dict_is_a_stable_contract():
    d = router().route("design the payment service").as_dict()
    assert set(d) == ROUTE_KEYS
    assert json.loads(json.dumps(d)) == d
    assert d["steps"][0] == {"stage": "tiers", "model": "fable", "why": d["steps"][0]["why"], "changed": True}


def test_effort_comes_from_the_model_list():
    r = router({"models": {"sonnet": {"effort": "high"}}}).route("fix the navbar overlap")
    assert r.effort == "high"


@pytest.mark.parametrize("bad", ["", "   \n"])
def test_an_empty_prompt_is_refused(bad):
    with pytest.raises(ValueError, match="empty"):
        router().route(bad)


def test_a_prompt_must_be_text():
    with pytest.raises(TypeError, match="must be text"):
        router().route(None)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="list of prompts"):
        router().route_many("one prompt")


def test_route_many_scores_in_one_batch():
    engine = FakeEngine(ANSWERS)
    routes = router(engine=engine).route_many(list(ANSWERS))
    assert [r.model for r in routes] == ["fable", "opus", "sonnet", "haiku"]
    assert engine.calls == [list(ANSWERS)]
    assert len({r.id for r in routes}) == 4


def test_score_and_score_many():
    r = router()
    assert r.score("what does ls do").complexity == pytest.approx(0.1)
    assert [s.type for s in r.score_many(["fix the navbar overlap", "what does ls do"])] == [
        "frontend_ui",
        "devops_shell",
    ]


def test_pin():
    r = router().route("design the payment service", pin="haiku")
    assert (r.model, r.pinned, r.decided_by) == ("haiku", True, "pin")


def test_settings_in_code_are_used_as_given(monkeypatch):
    monkeypatch.setenv("IMR_PROFILE", "best-quality")
    assert router({"profile": "save-money"}).config.profile == "save-money"
    assert router().config.profile == "balanced"  # the environment is not read


def test_files_and_environment_when_asked(tmp_path):
    env = {"IMR_CONFIG_HOME": str(tmp_path / "home"), "IMR_PROFILE": "save-money"}
    r = Router(engine=FakeEngine(), cwd=tmp_path, env=env)
    assert r.config.profile == "save-money"


def test_settings_and_a_config_are_exclusive():
    r = router()
    with pytest.raises(TypeError, match="not both"):
        Router({}, config=r.config)


def test_an_invalid_setting_is_refused():
    with pytest.raises(ConfigError, match="profile"):
        router({"profile": "cheapest-ever"})


# ---- models that cannot be used ----------------------------------------------------------------


def test_unavailable_models_fall_back():
    r = router(unavailable=["fable"]).route("design the payment service")
    assert (r.model, r.fell_back_from) == ("opus", "fable")


def test_mark_unavailable_and_available():
    rt = router()
    rt.mark_unavailable("claude-fable-5-2")  # an id works as well as a short name
    assert rt.unavailable == {"fable"}
    assert rt.route("design the payment service").model == "opus"
    rt.mark_available("fable")
    assert rt.route("design the payment service").model == "fable"


def test_unavailable_for_one_prompt():
    rt = router()
    assert rt.route("design the payment service", unavailable=["fable"]).model == "opus"
    assert rt.route("design the payment service").model == "fable"


# ---- the engine --------------------------------------------------------------------------------


def test_the_engine_loads_on_first_use(monkeypatch):
    monkeypatch.setenv("IMR_ENGINE", "fake")
    rt = Router({})
    assert not rt.engine_loaded
    assert "engine not loaded" in repr(rt)
    rt.route("hello there")
    assert rt.engine_loaded
    assert "engine on fake" in repr(rt)
    rt.unload()
    assert not rt.engine_loaded


def test_an_engine_passed_in_is_kept():
    engine = FakeEngine()
    rt = router(engine=engine)
    rt.unload()
    assert rt.engine is engine


def test_the_engine_loads_once_across_threads(monkeypatch):
    import intelligent_model_router.router as module

    loads: list[int] = []

    def load(*_a, **_k):
        loads.append(1)
        return FakeEngine()

    monkeypatch.setattr(module, "load_engine", load)
    rt = Router({})
    threads = [threading.Thread(target=rt.route, args=("hello",)) for _ in range(16)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(loads) == 1


def test_the_device_setting_reaches_the_engine(monkeypatch):
    import intelligent_model_router.router as module

    seen: dict = {}

    def load(source, *, device, progress, scorer="local", env=None):
        seen.update(device=device, progress=progress, revision=source.revision)
        return FakeEngine()

    monkeypatch.setattr(module, "load_engine", load)
    Router({}).warm_up()
    assert seen["device"] is None  # "auto": the engine picks, and IMR_DEVICE still works
    Router({"model_source": {"device": "cpu"}}).warm_up()
    assert (seen["device"], seen["progress"]) == ("cpu", False)


def test_an_engine_error_is_raised_by_default():
    with pytest.raises(RuntimeError, match="no model"):
        router(engine=Broken()).route("hello")


def test_fail_open_routes_to_the_default_model(caplog):
    engine = Broken()
    rt = router(engine=engine, fail_open=True)
    with caplog.at_level(logging.WARNING, logger="intelligent_model_router"):
        first = rt.route("hello")
        second = rt.route("hello again")
    assert first.model == rt.config["default_model"]
    assert (first.score, first.type, first.level) == (None, None, None)
    assert first.error == "RuntimeError: no model"
    assert second.error == first.error
    assert engine.calls == 1  # not tried again straight away
    assert len([r for r in caplog.records if "cannot run" in r.message]) == 1


def test_fail_open_still_applies_rules():
    rt = router({"rules": [{"match": "deploy", "model": "opus"}]}, engine=Broken(), fail_open=True)
    assert rt.route("deploy it").model == "opus"


def test_fail_open_route_many():
    routes = router(engine=Broken(), fail_open=True).route_many(["a", "b"])
    assert [r.error for r in routes] == ["RuntimeError: no model"] * 2


def test_score_raises_even_with_fail_open():
    with pytest.raises(RuntimeError):
        router(engine=Broken(), fail_open=True).score("hello")


# ---- reload ------------------------------------------------------------------------------------


def test_reload_picks_up_a_changed_file(tmp_path):
    project = tmp_path / ".intelligent-model-router.json"
    project.write_text('{"profile": "save-money"}')
    env = {"IMR_CONFIG_HOME": str(tmp_path / "home")}
    rt = Router(engine=FakeEngine({"write the importer": ("backend_logic", 0.5)}), cwd=tmp_path, env=env)
    assert rt.config.profile == "save-money"
    assert rt.route("write the importer").model == "sonnet"
    assert rt.reload() is False

    project.write_text('{"profile": "best-quality"}')
    assert rt.reload() is True
    assert rt.config.profile == "best-quality"
    assert rt.route("write the importer").model == "opus"  # the new policy is in use

    project.write_text('{"profile": "nonsense"}')
    with pytest.raises(ConfigError):
        rt.reload()
    assert rt.config.profile == "best-quality"  # the last good settings stay


def test_reload_does_not_reread_a_given_config():
    base = router()
    rt = Router(config=base.config, engine=FakeEngine())
    assert rt.reload() is False


def test_use_switches_the_config():
    rt = router()
    rt.use(router({"profile": "max-savings"}).config)
    assert rt.config.profile == "max-savings"


# ---- the log -----------------------------------------------------------------------------------


def test_the_log_is_off_by_default():
    assert router().log is None


def test_routes_are_logged_without_the_prompt(tmp_path):
    log = DecisionLog(tmp_path / "d.jsonl")
    rt = router(log=log)
    r = rt.route("fix the navbar overlap")
    [record] = list(log.records())
    assert record["id"] == r.id
    assert record["model"] == "sonnet"
    assert record["prompt_chars"] == len("fix the navbar overlap")
    assert "prompt" not in record
    assert "navbar" not in (tmp_path / "d.jsonl").read_text()


def test_the_log_from_settings(tmp_path):
    rt = router({"log": {"enabled": True, "path": str(tmp_path / "x.jsonl")}})
    assert rt.log is not None and rt.log.path == tmp_path / "x.jsonl"
    assert router({"log": {"enabled": True}}, log=False).log is None


def test_log_true_turns_it_on(tmp_path, monkeypatch):
    monkeypatch.setenv("IMR_STATE_HOME", str(tmp_path))
    rt = router(log=True)
    assert rt.log is not None and rt.log.path == tmp_path / "decisions.jsonl"


def test_ids_are_unique():
    assert len({new_id() for _ in range(1000)}) == 1000
