"""Scoring through jev or the Decisions API, with a stand-in for the network: nothing is sent anywhere."""

from __future__ import annotations

import json
import os
import stat
import urllib.error

import pytest

from intelligent_model_router import Router
from intelligent_model_router.config import ConfigError, load_config, save
from intelligent_model_router.engine import BAND_NAMES, load_engine
from intelligent_model_router.engine.remote import (
    LEVELS,
    MAX_CHARS,
    SERVICES,
    RemoteEngine,
    ScorerError,
    find_key,
    fit,
    keys_path,
    save_key,
)

KEY = "sk-test-not-a-real-key-123"


class Wire:
    """Answers each request with the next (status, body); keeps what was sent."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.sent: list[dict] = []

    def __call__(self, url, headers, body, timeout):
        self.sent.append({"url": url, "headers": dict(headers), "body": json.loads(body), "timeout": timeout})
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, BaseException):
            raise reply
        status, data = reply
        return status, data if isinstance(data, bytes) else json.dumps(data).encode()


def jev_reply(choice="debugging", p=0.9, levels=(0.0, 0.1, 0.2, 0.6, 0.1)):
    return 200, {
        "answers": {
            "type": {"type": "choice", "choice": choice, "confidence": 0.8, "probabilities": {choice: p}},
            "complexity": {
                "type": "score",
                "score": 2.6,
                "confidence": 0.5,
                "probabilities": {str(i): v for i, v in enumerate(levels)},
            },
        }
    }


def decisions_reply(choice="data_sql", levels=(0.5, 0.5, 0.0, 0.0, 0.0)):
    return 200, {
        "answers": [
            {
                "type": "choice",
                "name": "type",
                "choice": choice,
                "confidence": 0.7,
                "probabilities": [
                    {"value": choice, "probability": 0.75},
                    {"value": "other", "probability": 0.25},
                ],
            },
            {
                "type": "score",
                "name": "complexity",
                "score": 0.5,
                "confidence": 0.5,
                "probabilities": [
                    {"value": i, "label": n, "probability": v}
                    for i, ((n, _), v) in enumerate(zip(LEVELS, levels, strict=True))
                ],
            },
        ]
    }


def engine(scorer, wire):
    return RemoteEngine(scorer, key=KEY, post=wire)


# ---- the requests --------------------------------------------------------------------------------


def test_the_levels_are_the_bands():
    assert tuple(n for n, _ in LEVELS) == BAND_NAMES


def test_jev_request_asks_type_and_complexity_in_one_call():
    wire = Wire(jev_reply())
    engine("jev", wire).score("Why does this loop never end?")
    (sent,) = wire.sent
    assert sent["url"] == SERVICES["jev"].url
    assert sent["headers"]["Authorization"] == f"Bearer {KEY}"
    body = sent["body"]
    assert body["model"] == "jev-latest" and body["state"] == "Why does this loop never end?"
    questions = body["questions"]
    assert questions["type"]["type"] == "choice" and len(questions["type"]["criteria"]) == 24
    assert questions["complexity"]["type"] == "score" and len(questions["complexity"]["criteria"]) == 5


def test_decisions_request_shape():
    wire = Wire(decisions_reply())
    engine("decisions", wire).score("Count rows per day.")
    body = wire.sent[0]["body"]
    assert wire.sent[0]["url"] == SERVICES["decisions"].url
    assert body["model"] == "gpt-6-luna" and body["input"] == "Count rows per day."
    kinds = {q["name"]: q for q in body["questions"]}
    assert len(kinds["type"]["choices"]) == 24 and {"value", "description"} <= set(
        kinds["type"]["choices"][0]
    )
    assert [lv["label"] for lv in kinds["complexity"]["levels"]] == list(BAND_NAMES)


# ---- the answers ---------------------------------------------------------------------------------


def test_jev_answer_becomes_a_score():
    s = engine("jev", Wire(jev_reply())).score("x")
    # expected level 0*0 + 1*.1 + 2*.2 + 3*.6 + 4*.1 = 2.7, over 4 levels of step
    assert s.complexity == pytest.approx(2.7 / 4) and s.complexity_raw == s.complexity
    assert s.band == "hard" and s.type == "debugging" and s.type_confidence == pytest.approx(0.9)
    assert len(s.level_probabilities) == 5 and s.cut is False


def test_decisions_answer_becomes_a_score():
    s = engine("decisions", Wire(decisions_reply())).score("x")
    assert s.complexity == pytest.approx(0.5 / 4) and s.band == "trivial"
    assert s.type == "data_sql" and s.type_confidence == pytest.approx(0.75)


def test_probabilities_that_do_not_sum_to_one_are_normalised():
    s = engine("jev", Wire(jev_reply(levels=(0, 0, 0, 0, 2.0)))).score("x")
    assert s.complexity == 1.0 and s.band == "expert"


def test_the_score_alone_is_used_when_there_are_no_probabilities():
    status, data = jev_reply()
    data["answers"]["complexity"]["probabilities"] = {}
    data["answers"]["complexity"]["score"] = 2.0
    s = engine("jev", Wire((status, data))).score("x")
    assert s.complexity == 0.5 and s.level_probabilities == ()


def test_an_unknown_or_refused_type_is_other_with_no_confidence():
    s = engine("jev", Wire(jev_reply(choice="poetry"))).score("x")
    assert s.type == "other" and s.type_confidence == 0.0
    status, data = decisions_reply()
    data["answers"][0] = {"type": "refusal", "name": "type"}
    s = engine("decisions", Wire((status, data))).score("x")
    assert s.type == "other" and s.complexity == pytest.approx(0.125)


def test_a_refused_complexity_is_an_error():
    status, data = decisions_reply()
    data["answers"][1] = {"type": "refusal", "name": "complexity"}
    with pytest.raises(ScorerError, match="declined"):
        engine("decisions", Wire((status, data))).score("x")
    with pytest.raises(ScorerError, match="cannot read"):
        engine("jev", Wire((200, b"not json"))).score("x")
    with pytest.raises(ScorerError, match="cannot read"):
        engine("jev", Wire((200, {"answers": "?"}))).score("x")


def test_score_many_keeps_the_order():
    wire = Wire(jev_reply())
    texts = [f"prompt {i}" for i in range(12)]
    scores = engine("jev", wire).score_many(texts)
    assert len(scores) == 12 and sorted(s["body"]["state"] for s in wire.sent) == sorted(texts)
    assert engine("jev", wire).score_many([]) == []


def test_a_long_prompt_is_cut_to_its_start_and_end():
    text = "a" * MAX_CHARS + "THE ASK"
    short, cut = fit(text)
    assert cut and len(short) == MAX_CHARS and short.startswith("aaa") and short.endswith("THE ASK")
    assert fit("short") == ("short", False)
    wire = Wire(jev_reply())
    assert engine("jev", wire).score(text).cut is True
    assert len(wire.sent[0]["body"]["state"]) == MAX_CHARS


# ---- what goes wrong -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("reply", "words"),
    [
        ((401, {"error": {"message": f"bad key {KEY}"}}), "refused the API key"),
        ((402, b""), "out of credit"),
        (
            (429, {"error": {"code": "insufficient_quota", "message": "You exceeded your quota"}}),
            "out of credit",
        ),
        ((429, {"detail": "slow down"}), "rate limit"),
        ((529, b""), "not available"),
        ((403, {"detail": "region"}), "refused access"),
        ((422, {"detail": [{"msg": "too long", "input": "SECRET PROMPT"}]}), "too long"),
        (TimeoutError(), "did not answer"),
        (urllib.error.URLError("no route"), "could not reach"),
    ],
)
def test_errors_say_what_happened_and_never_hold_the_key_or_prompt(reply, words):
    with pytest.raises(ScorerError) as err:
        engine("jev", Wire(reply)).score("SECRET PROMPT")
    message = str(err.value)
    assert words in message and KEY not in message and "SECRET PROMPT" not in message


def test_no_key_is_a_clear_error(tmp_path):
    env = {"IMR_CONFIG_HOME": str(tmp_path)}
    with pytest.raises(ScorerError, match="OPENAI_API_KEY") as err:
        RemoteEngine("decisions", env=env)
    assert "platform.openai.com" in str(err.value)
    with pytest.raises(Exception, match="not one imr knows"):
        RemoteEngine("gemini", env=env)


def test_repr_never_shows_the_key():
    assert KEY not in repr(engine("jev", Wire(jev_reply())))


# ---- the key -------------------------------------------------------------------------------------


@pytest.mark.skipif(os.name == "nt", reason="no owner-only file modes on Windows")
def test_save_key_is_private_and_found_after_the_environment(tmp_path):
    env = {"IMR_CONFIG_HOME": str(tmp_path / "cfg")}
    assert find_key("jev", env) is None
    path = save_key("jev", f"  {KEY}\n", env)
    assert path == keys_path(env) and stat.S_IMODE(path.stat().st_mode) == 0o600
    assert find_key("jev", env) == (KEY, str(path))
    save_key("decisions", "sk-other", env)  # the first key stays
    assert find_key("jev", env) == (KEY, str(path)) and find_key("decisions", env) == ("sk-other", str(path))
    assert find_key("jev", {**env, "TYPESAFE_API_KEY": "from-env"}) == ("from-env", "$TYPESAFE_API_KEY")
    path.chmod(0o644)
    save_key("jev", KEY, env)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


@pytest.mark.parametrize("bad", ["", "   ", "two words"])
def test_save_key_refuses_what_cannot_be_a_key(tmp_path, bad):
    with pytest.raises(ValueError):
        save_key("jev", bad, {"IMR_CONFIG_HOME": str(tmp_path)})


# ---- settings, the loader and the router ---------------------------------------------------------


def test_scorer_setting(tmp_path):
    env = {"IMR_CONFIG_HOME": str(tmp_path / "cfg")}
    assert load_config(env=env, use_files=False)["scorer"] == "local"
    assert load_config(env={**env, "IMR_SCORER": "jev"}, use_files=False)["scorer"] == "jev"
    with pytest.raises(ConfigError):
        load_config(env={**env, "IMR_SCORER": "gemini"}, use_files=False)


def test_a_project_may_not_choose_the_scorer(tmp_path):
    env = {"IMR_CONFIG_HOME": str(tmp_path / "cfg")}
    work = tmp_path / "work"
    work.mkdir()
    with pytest.raises(ConfigError, match="scorer"):
        save("project", {"scorer": "jev"}, cwd=work, env=env)


def test_load_engine_gives_the_remote_engine(tmp_path, monkeypatch):
    monkeypatch.delenv("IMR_ENGINE", raising=False)
    env = {"IMR_CONFIG_HOME": str(tmp_path), "TYPESAFE_API_KEY": KEY}
    loaded = load_engine(scorer="jev", env=env)
    assert isinstance(loaded, RemoteEngine) and loaded.device == "TypeSafe API"
    monkeypatch.setenv("IMR_ENGINE", "fake")
    assert not isinstance(load_engine(scorer="jev", env=env), RemoteEngine)


def test_the_router_fails_open_when_the_api_does(tmp_path):
    broken = RemoteEngine("jev", key=KEY, post=Wire((500, b"")))
    rt = Router(
        config=load_config(env={"IMR_CONFIG_HOME": str(tmp_path)}, use_files=False),
        engine=broken,
        fail_open=True,
        log=False,
    )
    route = rt.route("hello")
    assert route.model == rt.config["default_model"] and route.score is None
    rt = Router(config=rt.config, engine=broken, fail_open=False, log=False)
    with pytest.raises(ScorerError):
        rt.route("hello")
