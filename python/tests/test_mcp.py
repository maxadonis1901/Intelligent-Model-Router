"""The MCP server (`imr mcp`): the protocol, each tool, and the server as a separate process.

Everything runs with the fake model and settings folders of the test's own.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from intelligent_model_router import mcp
from intelligent_model_router.config import read_file
from intelligent_model_router.mcp import PROTOCOL_VERSIONS, Server, Tools

READ_TOOLS = {"score_prompt", "route_prompt", "get_config"}
WRITE_TOOLS = {"use_profile", "set_tiers", "set_type_model"}


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("IMR_ENGINE", "fake")
    home = tmp_path / "home"
    home.mkdir()
    return {
        "IMR_ENGINE": "fake",
        "IMR_CONFIG_HOME": str(tmp_path / "config"),
        "IMR_STATE_HOME": str(tmp_path / "state"),
        "HOME": str(home),
    }


@pytest.fixture
def work(tmp_path):
    folder = tmp_path / "work"
    folder.mkdir()
    return folder


@pytest.fixture
def server(env, work):
    tools = Tools(work, env)
    srv = Server(tools, version="9.9.9")
    yield srv
    tools.close()


def user_file(env) -> Path:
    return Path(env["IMR_CONFIG_HOME"]) / "config.json"


def project_file(work: Path) -> Path:
    return work / ".intelligent-model-router.json"


class Client:
    def __init__(self, srv: Server):
        self.srv = srv
        self.next_id = 0

    def request(self, method: str, params: dict | None = None) -> dict:
        self.next_id += 1
        message = {"jsonrpc": "2.0", "id": self.next_id, "method": method}
        if params is not None:
            message["params"] = params
        reply = json.loads(self.srv.handle_line(json.dumps(message)))
        assert reply["id"] == self.next_id
        return reply

    def call(self, name: str, **arguments) -> dict:
        reply = self.request("tools/call", {"name": name, "arguments": arguments})
        return reply["result"]

    def ok(self, name: str, **arguments) -> dict:
        result = self.call(name, **arguments)
        assert not result.get("isError"), result["content"][0]["text"]
        assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
        assert "\n" not in result["content"][0]["text"] and '", "' not in result["content"][0]["text"]
        return result["structuredContent"]

    def error(self, name: str, **arguments) -> str:
        result = self.call(name, **arguments)
        assert result.get("isError") is True, result
        assert "structuredContent" not in result
        return result["content"][0]["text"]


@pytest.fixture
def client(server):
    return Client(server)


# ------------------------------------------------------------------------------------ protocol


def test_initialize_agrees_a_version_and_says_what_the_server_offers(client):
    for version in PROTOCOL_VERSIONS:
        result = client.request("initialize", {"protocolVersion": version, "capabilities": {}})["result"]
        assert result["protocolVersion"] == version
    result = client.request("initialize", {"protocolVersion": "2099-01-01", "capabilities": {}})["result"]
    assert result["protocolVersion"] == PROTOCOL_VERSIONS[0]  # the client decides whether it can go on
    assert result["capabilities"] == {"tools": {"listChanged": False}}
    assert result["serverInfo"] == {
        "name": "intelligent-model-router",
        "title": "Intelligent Model Router",
        "version": "9.9.9",
    }
    assert "get_config" in result["instructions"]


def test_ping_and_methods_the_server_does_not_have(client):
    assert client.request("ping")["result"] == {}
    for method in ("server/discover", "resources/list", "prompts/list", "nope"):
        error = client.request(method)["error"]
        assert error["code"] == mcp.METHOD_NOT_FOUND and method in error["message"]


def test_notifications_and_replies_get_no_answer(server):
    for message in (
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 3}},
        {"jsonrpc": "2.0", "id": 7, "result": {}},  # an answer to a request the server never sends
    ):
        assert server.handle_line(json.dumps(message)) is None


@pytest.mark.parametrize(
    ("line", "code", "mid"),
    [
        ("{not json", mcp.PARSE_ERROR, None),
        ('{"jsonrpc": "1.0", "id": 4, "method": "ping"}', mcp.INVALID_REQUEST, 4),
        ('{"jsonrpc": "2.0", "id": 5}', mcp.INVALID_REQUEST, 5),
        ('"ping"', mcp.INVALID_REQUEST, None),
        ("[]", mcp.INVALID_REQUEST, None),
        ('{"jsonrpc": "2.0", "id": 6, "method": "tools/list", "params": [1]}', mcp.INVALID_PARAMS, 6),
    ],
)
def test_malformed_messages_get_the_standard_errors(server, line, code, mid):
    reply = json.loads(server.handle_line(line))
    assert reply["error"]["code"] == code and reply["id"] == mid


def test_a_batch_is_answered_as_a_batch(server):
    batch = [
        {"jsonrpc": "2.0", "id": "a", "method": "ping"},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": "b", "method": "nope"},
    ]
    replies = json.loads(server.handle_line(json.dumps(batch)))
    assert [r["id"] for r in replies] == ["a", "b"]
    assert "result" in replies[0] and replies[1]["error"]["code"] == mcp.METHOD_NOT_FOUND


def test_the_tool_list_is_complete_and_each_schema_is_valid(client):
    listed = client.request("tools/list")["result"]["tools"]
    assert [t["name"] for t in listed] == [
        "score_prompt",
        "route_prompt",
        "get_config",
        "use_profile",
        "set_tiers",
        "set_type_model",
    ]
    for tool in listed:
        Draft202012Validator.check_schema(tool["inputSchema"])
        assert tool["inputSchema"]["type"] == "object"
        assert tool["inputSchema"]["additionalProperties"] is False
        assert tool["description"] and tool["title"]
        hints = tool["annotations"]
        assert hints["readOnlyHint"] is (tool["name"] in READ_TOOLS)
        assert hints["destructiveHint"] is (tool["name"] in WRITE_TOOLS)
        assert hints["openWorldHint"] is False and hints["idempotentHint"] is True
    by_name = {t["name"]: t for t in listed}
    assert "security" in by_name["set_type_model"]["inputSchema"]["properties"]["type"]["enum"]
    assert by_name["use_profile"]["inputSchema"]["properties"]["profile"]["enum"] == [
        "best-quality",
        "balanced",
        "save-money",
        "max-savings",
    ]


def test_an_unknown_tool_is_a_protocol_error(client):
    error = client.request("tools/call", {"name": "delete_everything", "arguments": {}})["error"]
    assert error["code"] == mcp.INVALID_PARAMS
    assert "delete_everything" in error["message"] and "score_prompt" in error["message"]


@pytest.mark.parametrize(
    ("name", "arguments", "words"),
    [
        ("score_prompt", {}, "'prompt' is a required property"),
        ("score_prompt", {"prompt": ""}, "prompt:"),
        ("score_prompt", {"prompt": "hi", "extra": 1}, "'extra' was unexpected"),
        ("route_prompt", {"prompt": "hi", "context_tokens": -1}, "context_tokens:"),
        ("set_tiers", {"tiers": "haiku 50%, opus 50%", "scope": "team"}, "scope:"),
        ("set_type_model", {"type": "secruity", "model": "opus"}, "type:"),
    ],
)
def test_wrong_arguments_come_back_as_a_tool_error_naming_the_problem(client, env, name, arguments, words):
    result = client.request("tools/call", {"name": name, "arguments": arguments})["result"]
    assert result["isError"] is True
    assert words in result["content"][0]["text"]
    assert not user_file(env).exists()


def test_a_failure_inside_a_tool_does_not_stop_the_server(client, monkeypatch):
    def broken(self, prompt):
        raise RuntimeError("disk on fire")

    monkeypatch.setattr(Tools, "score", broken)
    assert "RuntimeError: disk on fire" in client.error("score_prompt", prompt="hello")
    assert client.request("ping")["result"] == {}


# ------------------------------------------------------------------------------------ reading


def test_score_and_route_use_the_settings_as_they_are_now(client, env):
    score = client.ok("score_prompt", prompt="Why does this test fail only in CI?")
    assert score["type"] and 0 <= score["complexity"] <= 1

    route = client.ok("route_prompt", prompt="Why does this test fail only in CI?")
    assert route["model"] and route["reason"] and route["decided_by"]
    assert set(route["elsewhere"]) == {"openai", "gemini"}

    # A change made in another window applies to the very next call.
    user_file(env).parent.mkdir(parents=True)
    user_file(env).write_text(json.dumps({"rules": [{"match": "flaky", "model": "fable"}]}))
    route = client.ok("route_prompt", prompt="fix the flaky test", context_tokens=1000)
    assert (route["model"], route["decided_by"]) == ("fable", "rule")
    assert route["elsewhere"] == {"openai": "gpt-6.3-astra", "gemini": "gemini-4-carbon"}
    assert not (Path(env["IMR_STATE_HOME"]) / "log").exists()  # nothing is logged


def test_get_config_shows_what_is_in_effect_and_where_it_comes_from(client, env, work):
    (work / ".intelligent-model-router.json").write_text(
        json.dumps({"types": {"security": {"model": "opus"}}})
    )
    config = client.ok("get_config")
    assert config["profile"]["name"] == "balanced" and config["profile"]["custom"] is True
    assert config["types"]["security"] == "always opus"
    assert config["tiers"]["set_by"] == "profile balanced"
    assert {p["name"] for p in config["profiles"]} == {
        "best-quality",
        "balanced",
        "save-money",
        "max-savings",
    }
    assert len(config["type_names"]) == 24
    assert [m["name"] for m in config["models"]][:3] == ["haiku", "sonnet", "opus"]
    assert config["files"]["user"] == {"path": str(user_file(env)), "exists": False}
    assert config["files"]["project"]["exists"] is True and config["files"]["project"]["found"] is True
    assert "imr settings" in config["visual_editor"]


def test_broken_settings_are_listed_with_the_fix(client, env):
    user_file(env).parent.mkdir(parents=True)
    user_file(env).write_text(json.dumps({"default_model": 5, "unsure": "maybe"}))
    for name, arguments in (("get_config", {}), ("route_prompt", {"prompt": "hello"})):
        text = client.error(name, **arguments)
        assert text.startswith("The settings have problems:")
        assert "default_model" in text and "unsure" in text and "imr settings" in text


def test_a_missing_model_says_to_download_it(env, work, monkeypatch):
    from intelligent_model_router import engine

    monkeypatch.setenv("IMR_ENGINE", "model")
    monkeypatch.setattr(engine, "is_cached", lambda source: None)
    tools = Tools(work, {**env, "IMR_ENGINE": "model"})
    client = Client(Server(tools))
    assert "imr download" in client.error("score_prompt", prompt="hello")
    assert client.ok("get_config")["profile"]["name"] == "balanced"  # reading settings needs no model
    tools.close()


def test_a_very_long_prompt_is_refused(client, monkeypatch):
    monkeypatch.setattr(mcp, "MAX_PROMPT_CHARS", 10)
    assert "longer than 10 characters" in client.error("score_prompt", prompt="x" * 11)


# ------------------------------------------------------------------------------------ changing


def test_set_tiers_saves_and_reports_the_change(client, work):
    out = client.ok("set_tiers", tiers="haiku 30%, sonnet 50%, opus 20%")
    assert out["saved_to"] == str(project_file(work)) and out["scope"] == "project"
    assert out["changes"] == ["tiers: (not set) → haiku 30% · sonnet 50% · opus 20%"]
    assert out["now"]["tiers"] == "haiku 30% · sonnet 50% · opus 20%"
    assert out["warnings"] == []
    saved = read_file(project_file(work))
    assert [t["model"] for t in saved["tiers"]] == ["haiku", "sonnet", "opus"]
    assert "$schema" in saved

    again = client.ok("set_tiers", tiers="haiku 30%, sonnet 50%, opus 20%")
    assert again["changes"] == ["nothing changed; the file already had this"]


def test_tiers_for_one_type_replace_its_other_setting(client, work):
    client.ok("set_type_model", type="debugging", model="opus")
    client.ok("set_tiers", tiers="sonnet 50%, opus 50%", type="debugging")
    assert list(read_file(project_file(work))["types"]["debugging"]) == ["tiers"]
    assert client.ok("get_config")["types"]["debugging"] == "own tiers: sonnet 50% · opus 50%"


def test_tiers_that_cannot_be_read_save_nothing(client, work):
    text = client.error("set_tiers", tiers="haiku 30%, sonnet 30%")
    assert text.startswith("These tiers cannot be read:") and "100%" in text
    assert not project_file(work).exists()


def test_set_type_model_each_choice(client, work):
    client.ok("set_type_model", type="security", model="opus")
    assert read_file(project_file(work))["types"]["security"] == {"model": "opus"}

    client.ok("set_type_model", type="security", min_model="sonnet", max_model="opus")
    assert read_file(project_file(work))["types"]["security"] == {"min_model": "sonnet", "max_model": "opus"}
    assert client.ok("get_config")["types"]["security"] == "at least sonnet, at most opus"

    client.ok("set_type_model", type="security", score_only=True)
    assert read_file(project_file(work))["types"]["security"] is None
    assert "security" not in client.ok("get_config")["types"]  # the profile's setting is off too

    out = client.ok("set_type_model", type="security", reset=True)
    assert "security" not in read_file(project_file(work)).get("types", {})
    assert out["changes"]


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"model": "opus", "min_model": "sonnet"},
        {"model": "opus", "reset": True},
        {"reset": True, "score_only": True},
        {"reset": False},
    ],
)
def test_set_type_model_needs_exactly_one_choice(client, work, arguments):
    assert "Give exactly one choice" in client.error("set_type_model", type="testing", **arguments)
    assert not project_file(work).exists()


def test_model_names_are_checked(client, work):
    assert client.error("set_type_model", type="testing", model="sonet") == (
        "No model named 'sonet'. Did you mean 'sonnet'?"
    )
    assert "Did you mean 'opus'" in client.error("set_tiers", tiers="haiku 50%, opsu 50%")
    assert not project_file(work).exists()

    # A name like nothing known is a model of the person's own, sent to the API as it is. Its place
    # among the others comes from the tiers; a type setting alone cannot place it.
    out = client.ok("set_tiers", tiers="haiku 50%, my-finetune-2027 50%")
    assert out["warnings"] == [
        "'my-finetune-2027' is not in the model list, so it is sent to the API as it is."
    ]
    text = client.error("set_type_model", type="testing", model="their-model")
    assert text.startswith("Nothing was saved:") and "has no rank" in text


def test_type_names_are_checked_with_a_suggestion(server):
    with pytest.raises(mcp.ToolError, match="Did you mean 'security'"):
        server.tools.set_type({"type": "securty", "model": "opus"})


def test_use_profile_clears_the_files_own_profile_settings(client, work):
    client.ok("set_tiers", tiers="haiku 30%, sonnet 50%, opus 20%")
    client.ok("set_type_model", type="security", model="fable")
    out = client.ok("use_profile", profile="save-money")
    assert out["now"]["profile"] == "save-money"
    assert any(c.startswith("tiers:") and c.endswith("(removed)") for c in out["changes"])
    assert any(c.startswith("types:") for c in out["changes"])
    assert read_file(project_file(work)) == {
        "$schema": read_file(project_file(work))["$schema"],
        "profile": "save-money",
    }
    assert client.ok("get_config")["profile"]["custom"] is False


def test_changes_go_to_the_project_unless_the_person_asks_for_their_own(client, env, work):
    out = client.ok("set_type_model", type="security", model="opus")
    project = project_file(work)
    assert out["saved_to"] == str(project) and out["scope"] == "project"
    assert read_file(project)["types"] == {"security": {"model": "opus"}}
    assert not user_file(env).exists()

    out = client.ok("set_type_model", type="security", model="haiku", scope="user")
    assert out["saved_to"] == str(user_file(env)) and out["scope"] == "user"
    where = f"project config ({project.resolve()})"
    assert out["warnings"] == [f"'types.security' is also set in the {where}, which wins over this change."]
    # Another type is not decided by the project's file, so nothing is said about it.
    assert client.ok("set_type_model", type="testing", model="haiku", scope="user")["warnings"] == []
    # Tiers for one type are that type's whole setting too.
    assert client.ok("set_tiers", tiers="haiku 50%, opus 50%", type="security", scope="user")["warnings"]
    assert client.ok("set_tiers", tiers="haiku 50%, opus 50%", scope="user")["warnings"] == []


def test_a_project_file_found_in_a_parent_folder_is_the_one_changed(env, tmp_path):
    root = tmp_path / "repo"
    sub = root / "src" / "deep"
    sub.mkdir(parents=True)
    (root / ".intelligent-model-router.json").write_text("{}")
    tools = Tools(sub, env)
    out = Client(Server(tools)).ok("use_profile", profile="max-savings")
    assert out["saved_to"] == str(root / ".intelligent-model-router.json")
    assert read_file(root / ".intelligent-model-router.json")["profile"] == "max-savings"
    tools.close()


# ------------------------------------------------------------------------------------ the model


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_the_model_is_freed_after_the_idle_minutes(env, work):
    clock = Clock()
    tools = Tools(work, env, clock=clock)
    Client(Server(tools)).ok("score_prompt", prompt="hello there")
    assert tools._router.engine_loaded
    assert tools._timer is not None and tools._timer.interval == 15 * 60

    clock.now += 14 * 60
    assert tools.idle_check() is False and tools._router.engine_loaded
    clock.now += 2 * 60
    assert tools.idle_check() is True and not tools._router.engine_loaded
    assert tools.idle_check() is False  # already freed
    tools.close()
    assert tools._timer is None


def test_idle_minutes_0_keeps_the_model(env, work):
    user = Path(env["IMR_CONFIG_HOME"])
    user.mkdir()
    (user / "config.json").write_text(json.dumps({"proxy": {"idle_minutes": 0}}))
    clock = Clock()
    tools = Tools(work, env, clock=clock)
    Client(Server(tools)).ok("route_prompt", prompt="hello there")
    assert tools._timer is None
    clock.now += 10_000 * 60
    assert tools.idle_check() is False and tools._router.engine_loaded
    tools.close()


# ------------------------------------------------------------------------------------ as a process

SERVE = textwrap.dedent(
    """
    import sys
    from intelligent_model_router import mcp

    real_score = mcp.Tools.score

    def noisy(self, prompt):
        print("a stray print that must not reach the client")
        return real_score(self, prompt)

    mcp.Tools.score = noisy
    sys.argv = ["imr", "mcp"]
    from intelligent_model_router.cli import console
    console()
    """
)


def test_imr_mcp_as_a_process_keeps_stdout_for_the_protocol(env, work):
    messages = [
        {"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "score_prompt", "arguments": {"prompt": "hi"}},
        },
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "get_config", "arguments": {}},
        },
    ]
    stdin = "".join(json.dumps(m) + "\n" for m in messages) + "\n"
    run_env = {**os.environ, **env, "CLAUDE_PROJECT_DIR": str(work)}
    done = subprocess.run(
        [sys.executable, "-c", SERVE],
        input=stdin,
        capture_output=True,
        text=True,
        cwd=env["HOME"],  # the project comes from CLAUDE_PROJECT_DIR, as Claude Code sets it
        env=run_env,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    replies = [json.loads(line) for line in done.stdout.splitlines()]
    assert [r["id"] for r in replies] == [0, 1, 2, 3]
    assert replies[0]["result"]["protocolVersion"] == "2025-06-18"
    assert len(replies[1]["result"]["tools"]) == 6
    assert "isError" not in replies[2]["result"]
    assert replies[3]["result"]["structuredContent"]["files"]["project"]["path"] == str(
        work / ".intelligent-model-router.json"
    )
    assert "a stray print" in done.stderr
    assert "hi" not in done.stderr.split()  # the prompt is never logged
