"""The settings page: what it computes (`ui.app`) and how it is served (`ui.server`), with the fake model.

The page itself, driven in a real browser, is in test_ui_browser.py.
"""

from __future__ import annotations

import http.client
import json
import threading
from pathlib import Path

import pytest

from intelligent_model_router.config import (
    PROJECT_FILE,
    SCHEMA_URL,
    USER_ONLY_KEYS,
    ConfigError,
    load_config,
    type_names,
)
from intelligent_model_router.router import Router
from intelligent_model_router.ui.app import (
    TYPE_GROUPS,
    Conflict,
    DraftError,
    Settings,
    _layer,
    _type_origin,
    fingerprint,
)
from intelligent_model_router.ui.server import SECURITY_HEADERS, Server


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("IMR_ENGINE", "fake")
    return {"IMR_CONFIG_HOME": str(tmp_path / "config"), "HOME": str(tmp_path / "home")}


@pytest.fixture
def work(tmp_path) -> Path:
    folder = tmp_path / "work"
    folder.mkdir()
    return folder


@pytest.fixture
def settings(env, work) -> Settings:
    router = Router(config=load_config(use_files=False, env={}), cwd=work, env=env, log=False)
    return Settings(work, env, router)


def user_file(env) -> Path:
    return Path(env["IMR_CONFIG_HOME"]) / "config.json"


def write(path: Path, doc: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc))


# ---------------------------------------------------------------------------------- helpers


def test_every_type_is_in_exactly_one_group():
    grouped = [name for names in TYPE_GROUPS.values() for name in names]
    assert sorted(grouped) == sorted(type_names())
    assert len(grouped) == len(set(grouped))


def test_layer_names_drop_the_file():
    assert _layer("user config (/home/me/.config/imr/config.json)") == "user config"
    assert _layer("profile Save money") == "profile Save money"
    assert _layer("defaults") == "defaults"


def test_type_origin_is_the_highest_layer_that_sets_the_type(env, work):
    write(user_file(env), {"types": {"debugging": {"model": "opus"}}})
    config = load_config(cwd=work, env=env)
    assert _type_origin(config, "debugging") == "user config"
    assert _type_origin(config, "security") == "profile balanced"


# ---------------------------------------------------------------------------------- state and check


def test_state_with_no_files_draws_from_the_defaults(settings):
    state = settings.state("user")
    assert state["doc"] == {} and state["base"] == fingerprint({})
    assert state["readable"] and state["check"]["ok"] and state["start"] is None
    assert not state["files"]["user"]["exists"]
    assert state["files"]["project"]["path"].endswith(PROJECT_FILE)
    assert not state["files"]["project"]["found"]
    assert [m["name"] for m in state["models"]][:4] == ["haiku", "sonnet", "opus", "fable"]
    assert {t["name"] for t in state["types"]} == set(type_names())
    assert state["check"]["effective"]["profile"] == "balanced"


def test_state_of_a_broken_file_still_draws(settings, env):
    user_file(env).parent.mkdir(parents=True)
    user_file(env).write_text("{ not json")
    state = settings.state("user")
    assert not state["readable"] and not state["check"]["ok"] and state["check"]["problems"]
    assert state["start"]["ok"]  # the layers below it, so the page has something to draw


def test_check_lists_the_changes_and_what_is_inherited(settings):
    out = settings.check("user", {"profile": "save-money"})
    assert out["ok"] and out["effective"]["profile"] == "save-money"
    assert any(c.startswith("profile") for c in out["changes"])
    assert out["inherited"]["tiers"][0]["model"] == "haiku"
    assert out["inherited"]["type_origin"]["security"] == "profile balanced"


def test_check_returns_problems_not_errors(settings):
    out = settings.check("user", {"tiers": "everything"})
    assert not out["ok"] and out["problems"]


@pytest.mark.parametrize("key", USER_ONLY_KEYS)
def test_a_project_file_may_not_set_user_only_keys(settings, key):
    out = settings.check("project", {key: {}})
    assert not out["ok"] and any(key in p for p in out["problems"])


def test_project_check_inherits_from_your_settings(settings, env):
    write(user_file(env), {"types": {"debugging": {"model": "opus"}}})
    out = settings.check("project", {})
    assert out["inherited"]["types"]["debugging"] == {"model": "opus"}
    assert out["inherited"]["type_origin"]["debugging"] == "user config"


@pytest.mark.parametrize(("scope", "doc"), [("team", {}), ("user", []), ("user", "x")])
def test_a_bad_request_is_a_draft_error(settings, scope, doc):
    with pytest.raises(DraftError):
        settings.check(scope, doc)


# ---------------------------------------------------------------------------------- try and match


def test_try_uses_the_draft_and_names_the_saved_choice(settings):
    rule = {"rules": [{"match": "lock-free", "model": "fable"}]}
    out = settings.try_prompt("user", rule, "Design a lock-free queue")
    assert out["ok"] and out["model"] == "fable" and out["decided_by"] == "rule"
    assert out["saved_model"] != "fable"  # nothing is saved, so the saved settings route it elsewhere
    assert 0 <= out["score"] <= 1 and out["type"] in type_names()


def test_try_needs_a_prompt(settings):
    with pytest.raises(DraftError):
        settings.try_prompt("user", {}, "   ")


def test_match_finds_sample_prompts_and_reports_bad_patterns(settings):
    out = settings.match("refactor")
    assert out["ok"] and out["count"] >= 1 and all("refactor" in t.lower() for t in out["matches"])
    assert not settings.match("(")["ok"]
    assert not settings.match("")["ok"]


def test_examples_are_scored_easiest_first(settings):
    examples = settings.examples()
    assert len(examples) >= 20
    assert [e["score"] for e in examples] == sorted(e["score"] for e in examples)


# ---------------------------------------------------------------------------------- save


def test_save_writes_the_file_with_its_schema(settings, env):
    state = settings.save("user", {"profile": "save-money"}, fingerprint({}))
    on_disk = json.loads(user_file(env).read_text())
    assert on_disk == {"$schema": SCHEMA_URL, "profile": "save-money"}
    assert state["base"] == fingerprint(on_disk) and state["files"]["user"]["exists"]
    assert state["check"]["changes"] == []


def test_save_refuses_a_file_changed_since_the_page_read_it(settings, env):
    base = settings.state("user")["base"]
    write(user_file(env), {"profile": "max-savings"})  # someone edits it by hand meanwhile
    with pytest.raises(Conflict):
        settings.save("user", {"profile": "save-money"}, base)
    assert json.loads(user_file(env).read_text()) == {"profile": "max-savings"}


def test_save_refuses_invalid_settings_and_writes_nothing(settings, env):
    with pytest.raises(ConfigError):
        settings.save("user", {"tiers": "everything"}, fingerprint({}))
    assert not user_file(env).exists()


def test_save_refuses_user_only_keys_in_a_project_file(settings, work):
    with pytest.raises(ConfigError):
        settings.save("project", {"command": "rm -rf ~"}, fingerprint({}))
    assert not (work / PROJECT_FILE).exists()


def test_save_project_settings_in_this_folder(settings, work):
    settings.save("project", {"profile": "best-quality"}, fingerprint({}))
    assert json.loads((work / PROJECT_FILE).read_text())["profile"] == "best-quality"


# ---------------------------------------------------------------------------------- the server


@pytest.fixture
def server(settings):
    srv = Server(settings, port=0, token="tok")
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv
    srv.shutdown()
    srv.server_close()


def call(srv, method, path, body=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=10)
    raw = body if isinstance(body, bytes) else json.dumps(body).encode() if body is not None else None
    base = {"Content-Type": "application/json"} if raw is not None else {}
    conn.request(method, path, body=raw, headers={**base, **(headers or {})})
    reply = conn.getresponse()
    data = reply.read()
    conn.close()
    return reply, data


def test_the_page_is_served_with_strict_headers(server):
    reply, raw = call(server, "GET", "/tok/")
    assert reply.status == 200 and b"<title>Model routing settings</title>" in raw
    for name, value in SECURITY_HEADERS.items():
        assert reply.getheader(name) == value
    assert "script-src 'self'" in (reply.getheader("Content-Security-Policy") or "")
    for name in ("app.js", "app.css"):
        assert call(server, "GET", f"/tok/{name}")[0].status == 200


def test_without_the_token_nothing_is_found(server):
    for path in ("/", "/index.html", "/wrong/", "/tokx/", "/wrong/api/state"):
        assert call(server, "GET", path)[0].status == 404


def test_the_bare_token_redirects_to_the_page(server):
    reply, _ = call(server, "GET", "/tok")
    assert reply.status == 303 and reply.getheader("Location") == "/tok/"


def test_another_host_is_refused(server):
    assert call(server, "GET", "/tok/", headers={"Host": "evil.example"})[0].status == 403


def test_state_over_http(server):
    reply, raw = call(server, "GET", "/tok/api/state?scope=user")
    assert reply.status == 200 and json.loads(raw)["scope"] == "user"
    assert call(server, "GET", "/tok/api/state?scope=team")[0].status == 400


@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": "https://evil.example"},
        {"Origin": "null"},
        {"Sec-Fetch-Site": "cross-site"},
        {"Content-Type": "text/plain"},
        {"Content-Type": "application/x-www-form-urlencoded"},
    ],
)
def test_a_change_from_elsewhere_is_refused(server, settings, headers):
    reply, _ = call(server, "POST", "/tok/api/save", {"scope": "user", "doc": {}, "base": ""}, headers)
    assert reply.status == 403
    assert not settings.path("user").exists()


def test_a_change_from_the_page_is_accepted(server):
    origin = {"Origin": f"http://127.0.0.1:{server.port}", "Sec-Fetch-Site": "same-origin"}
    body = {"scope": "user", "doc": {"profile": "save-money"}, "base": fingerprint({})}
    reply, raw = call(server, "POST", "/tok/api/save", body, origin)
    assert reply.status == 200 and json.loads(raw)["doc"]["profile"] == "save-money"
    # The same base again: the file has changed since, so it is a conflict, not an overwrite.
    reply, raw = call(server, "POST", "/tok/api/save", body, origin)
    assert reply.status == 409 and json.loads(raw)["conflict"]


def test_invalid_settings_are_422_with_their_problems(server):
    body = {"scope": "user", "doc": {"tiers": "x"}, "base": fingerprint({})}
    reply, raw = call(server, "POST", "/tok/api/save", body)
    assert reply.status == 422 and json.loads(raw)["problems"]


@pytest.mark.parametrize(("body", "status"), [(b"not json", 400), (b"[1]", 400), (b"{}", 400)])
def test_bad_bodies(server, body, status):
    assert call(server, "POST", "/tok/api/check", body)[0].status == status


def test_unknown_api_is_404(server):
    assert call(server, "POST", "/tok/api/nope", {})[0].status == 404
    assert call(server, "GET", "/tok/api/nope")[0].status == 404


def test_try_and_examples_over_http(server):
    reply, raw = call(server, "POST", "/tok/api/try", {"scope": "user", "doc": {}, "prompt": "fix the typo"})
    assert reply.status == 200 and json.loads(raw)["model"]
    reply, raw = call(server, "POST", "/tok/api/examples", {})
    assert reply.status == 200 and json.loads(raw)["examples"]


def test_quit_stops_the_server(settings):
    srv = Server(settings, port=0, token="tok")
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    assert call(srv, "POST", "/tok/api/quit", {})[0].status == 200
    thread.join(timeout=5)
    assert not thread.is_alive() and srv.stopped.is_set()
    srv.server_close()
