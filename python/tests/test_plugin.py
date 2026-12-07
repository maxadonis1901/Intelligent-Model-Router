"""The Claude Code plugin: its files, `imr plugin`, and the plugin loaded by the real Claude Code.

The last test starts the real `claude` with the plugin, in a temporary project, against a stand-in for the
Anthropic API on 127.0.0.1. The stand-in asks for each of the plugin's tools once and for one subagent,
so no request leaves the machine and nothing is billed. It is skipped when `claude` is not on PATH.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from conftest import IN_REPO, REPO
from test_cli import env, fake_claude, imr  # noqa: F401 - the CLI tests' fixture and helpers

from intelligent_model_router import __version__
from intelligent_model_router.cli.base import FAILED, USAGE
from intelligent_model_router.cli.plugin import MARKETPLACE, PLUGIN
from intelligent_model_router.config import read_file
from intelligent_model_router.mcp import tools

ROOT = REPO / "integrations" / "claude-code"
needs_repo = pytest.mark.skipif(not IN_REPO, reason="the plugin's files are in the repository only")
CLAUDE = shutil.which("claude") or ""


def tool_name(name: str) -> str:
    """The name Claude Code gives a plugin's MCP tool."""
    return f"mcp__plugin_{PLUGIN}_imr__{name}"


def front_matter(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8")
    match = re.match(r"---\n(.*?)\n---\n", text, re.S)
    assert match, f"{path} has no front matter"
    return dict(line.split(": ", 1) for line in match.group(1).splitlines())


# ------------------------------------------------------------------------------------ the files


@needs_repo
def test_the_manifests_agree_with_each_other_and_the_package():
    plugin = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text())
    assert plugin["name"] == PLUGIN
    assert plugin["version"] == __version__  # released together
    assert plugin["repository"].endswith(MARKETPLACE)

    market = json.loads((REPO / ".claude-plugin" / "marketplace.json").read_text())
    (entry,) = market["plugins"]
    assert entry["name"] == PLUGIN
    assert (REPO / entry["source"]).resolve() == ROOT.resolve()

    servers = json.loads((ROOT / ".mcp.json").read_text())["mcpServers"]
    assert servers == {"imr": {"command": "imr", "args": ["mcp"]}}


@needs_repo
def test_the_skill_names_real_tools_and_only_pre_approves_reading():
    skill = ROOT / "skills" / "routing-settings" / "SKILL.md"
    meta = front_matter(skill)
    assert meta["name"] == "routing-settings" and len(meta["description"]) < 1024
    allowed = meta["allowed-tools"].split()
    assert allowed == [tool_name(n) for n in ("get_config", "route_prompt", "score_prompt")]
    text = skill.read_text()
    for name in tools():
        assert f"`{name}`" in text  # every tool is explained
    for profile in ("save-money", "max-savings", "best-quality"):
        assert profile in text
    for agent in ("haiku", "sonnet", "opus"):
        assert f"`{PLUGIN}:{agent}`" in text


@needs_repo
def test_one_subagent_per_model_and_each_says_when_to_use_it():
    agents = {p.stem: front_matter(p) for p in sorted((ROOT / "agents").glob("*.md"))}
    assert set(agents) == {"haiku", "sonnet", "opus"}
    for name, meta in agents.items():
        assert meta["name"] == name and meta["model"] == name
        assert meta["description"].startswith("Runs ") and "Use for" in meta["description"]


@needs_repo
@pytest.mark.skipif(not CLAUDE, reason="Claude Code (claude) is not on PATH")
def test_claude_code_accepts_the_plugin_and_the_marketplace(tmp_path):
    for folder in (ROOT, REPO):
        done = subprocess.run(
            [CLAUDE, "plugin", "validate", str(folder)],
            capture_output=True,
            text=True,
            timeout=60,
            env={**os.environ, "CLAUDE_CONFIG_DIR": str(tmp_path / "claude")},
        )
        assert done.returncode == 0, done.stdout + done.stderr
        assert "Validation passed" in done.stdout


# ------------------------------------------------------------------------------------ imr plugin


@pytest.mark.parametrize(
    ("argv", "command"),
    [
        (["install"], f"claude plugin install {PLUGIN} --marketplace {MARKETPLACE} --scope project"),
        (["install", "--user"], f"claude plugin install {PLUGIN} --marketplace {MARKETPLACE} --scope user"),
        (
            ["install", "--local", "--from", "someone/fork"],
            f"claude plugin install {PLUGIN} --marketplace someone/fork --scope local",
        ),
        (["remove"], f"claude plugin uninstall {PLUGIN} --scope project"),
        (["remove", "--user"], f"claude plugin uninstall {PLUGIN} --scope user"),
    ],
)
def test_plugin_print_shows_the_claude_code_command(env, argv, command):  # noqa: F811
    run = imr(env, "plugin", *argv, "--print")
    assert run.code == 0, run.err
    assert run.out.strip() == command


def test_plugin_install_runs_claude_code_and_says_what_to_try(env, tmp_path):  # noqa: F811
    record = tmp_path / "args"
    fake_claude(env, f'printf "%s\\n" "$@" > "{record}"')
    imr_on_path = Path(env["PATH"]) / "imr"
    imr_on_path.write_text("#!/bin/sh\n")
    imr_on_path.chmod(0o755)

    run = imr(env, "plugin", "install")
    assert run.code == 0, run.err
    assert record.read_text().split() == [
        "plugin",
        "install",
        PLUGIN,
        "--marketplace",
        MARKETPLACE,
        "--scope",
        "project",
    ]
    assert "Restart Claude Code" in run.out and "Commit .claude/settings.json" in run.out
    assert "not on PATH" not in run.err


def test_plugin_install_warns_when_claude_code_cannot_start_imr(env):  # noqa: F811
    fake_claude(env, "exit 0")
    run = imr(env, "plugin", "install")
    assert run.code == 0
    assert "`imr` is not on PATH" in run.err and "pipx install" in run.err


def test_plugin_install_passes_on_a_failure(env):  # noqa: F811
    fake_claude(env, "exit 3")
    run = imr(env, "plugin", "remove")
    assert run.code == FAILED
    assert "exit code 3" in run.err


def test_plugin_install_without_claude_code(env):  # noqa: F811
    run = imr(env, "plugin", "install")
    assert run.code == FAILED and "Claude Code" in run.err


def test_a_local_copy_is_given_as_an_absolute_path(env, tmp_path):  # noqa: F811
    copy = tmp_path / "checkout"
    (copy / ".claude-plugin").mkdir(parents=True)
    (copy / ".claude-plugin" / "marketplace.json").write_text("{}")
    run = imr(env, "plugin", "install", "--from", "checkout", "--print", cwd=tmp_path)
    assert run.code == 0, run.err
    assert f"--marketplace {copy.resolve()} " in run.out

    run = imr(env, "plugin", "install", "--from", str(tmp_path / "home"), "--print")
    assert run.code == USAGE and "marketplace.json" in run.err


def test_plugin_needs_an_action(env):  # noqa: F811
    run = imr(env, "plugin")
    assert run.code == USAGE


# ------------------------------------------------------------------------------------ in Claude Code

# What the stand-in asks Claude Code to do, in order. Each must come back without an error.
SCRIPT = [
    ("get_config", {}),
    ("score_prompt", {"prompt": "fix the typo in the README"}),
    (
        "route_prompt",
        {"prompt": "design a sharded job queue with exactly-once delivery", "context_tokens": 2000},
    ),
    ("set_tiers", {"tiers": "haiku 30%, sonnet 50%, opus 20%"}),
    ("set_type_model", {"type": "security", "model": "opus"}),
    ("use_profile", {"profile": "save-money", "scope": "user"}),
]
SUBAGENT = f"{PLUGIN}:haiku"
HAIKU_AGENT_TEXT = "You have been handed one small, well-defined task."


class StandIn(BaseHTTPRequestHandler):
    """The Anthropic Messages API, as far as Claude Code needs it, scripted."""

    protocol_version = "HTTP/1.1"
    seen: list[dict]
    lock = threading.Lock()

    def log_message(self, *args):
        pass

    def do_HEAD(self):
        self._json({})

    def do_GET(self):
        self._json({"data": [], "has_more": False})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        if "count_tokens" in self.path:
            return self._json({"input_tokens": 10})
        system = json.dumps(body.get("system", ""))
        names = [t.get("name") for t in body.get("tools") or []]
        results = [
            block
            for message in body.get("messages") or []
            if isinstance(message.get("content"), list)
            for block in message["content"]
            if block.get("type") == "tool_result"
        ]
        with self.lock:
            self.seen.append({"model": body.get("model"), "names": names, "results": results, "raw": body})
        if HAIKU_AGENT_TEXT in system:
            block = {"type": "text", "text": "ok"}
        elif tool_name("get_config") in json.dumps(body):  # the main conversation, which has the plugin
            block = self._next(names, {r.get("tool_use_id") for r in results})
        else:
            block = {"type": "text", "text": "ok"}
        self._reply(body, block)

    @staticmethod
    def _next(names: list, answered: set) -> dict:
        """Load the plugin's tools (Claude Code offers MCP tools as deferred), call each, then the agent."""
        if tool_name("get_config") not in names:
            if "toolu_imr_search" in answered:  # searched, yet still not loaded: give up, the test fails
                return {"type": "text", "text": "the tools did not load"}
            query = "select:" + ",".join(tool_name(name) for name, _ in SCRIPT)
            return {
                "type": "tool_use",
                "id": "toolu_imr_search",
                "name": "ToolSearch",
                "input": {"query": query},
            }
        for step, (name, arguments) in enumerate(SCRIPT):
            if f"toolu_imr_{step}" not in answered:
                return {
                    "type": "tool_use",
                    "id": f"toolu_imr_{step}",
                    "name": tool_name(name),
                    "input": arguments,
                }
        if "toolu_imr_agent" not in answered:
            prompt = {"subagent_type": SUBAGENT, "description": "check", "prompt": "Reply with ok."}
            return {"type": "tool_use", "id": "toolu_imr_agent", "name": "Agent", "input": prompt}
        return {"type": "text", "text": "done"}

    def _reply(self, body: dict, block: dict) -> None:
        model = body.get("model", "x")
        stop = "tool_use" if block["type"] == "tool_use" else "end_turn"
        message = {
            "id": "msg_standin",
            "type": "message",
            "role": "assistant",
            "model": model,
            "content": [],
            "stop_reason": None,
            "stop_sequence": None,
            "usage": {"input_tokens": 5, "output_tokens": 1},
        }
        if not body.get("stream"):
            return self._json(message | {"content": [block], "stop_reason": stop})
        if block["type"] == "text":
            start = {"type": "text", "text": ""}
            delta = {"type": "text_delta", "text": block["text"]}
        else:
            start = {**block, "input": {}}
            delta = {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}
        events = [
            {"type": "message_start", "message": message},
            {"type": "content_block_start", "index": 0, "content_block": start},
            {"type": "content_block_delta", "index": 0, "delta": delta},
            {"type": "content_block_stop", "index": 0},
            {
                "type": "message_delta",
                "delta": {"stop_reason": stop, "stop_sequence": None},
                "usage": {"output_tokens": 3},
            },
            {"type": "message_stop"},
        ]
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        for event in events:
            self.wfile.write(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode())
        self.wfile.flush()
        self.close_connection = True

    def _json(self, data: dict) -> None:
        raw = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


def result_text(result: dict) -> str:
    content = result.get("content")
    if isinstance(content, list):
        return "".join(block.get("text", "") for block in content)
    return str(content)


@needs_repo
@pytest.mark.skipif(not CLAUDE, reason="Claude Code (claude) is not on PATH")
def test_claude_code_loads_the_plugin_and_each_tool_works(tmp_path):
    seen: list[dict] = []
    handler = type("Handler", (StandIn,), {"seen": seen})
    api = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=api.serve_forever, daemon=True).start()

    project = tmp_path / "project"
    (project / "src").mkdir(parents=True)
    (project / ".git").mkdir()  # a project root, as Claude Code finds one
    config_home = tmp_path / "imr-config"
    bin_dir = Path(sys.executable).parent  # where this environment's `imr` is
    claude_env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("ANTHROPIC_", "CLAUDE_", "IMR_")) and key != "PATH"
    }
    claude_env |= {
        "PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}",
        "ANTHROPIC_BASE_URL": f"http://127.0.0.1:{api.server_address[1]}",
        "ANTHROPIC_API_KEY": "sk-ant-standin-not-a-key",
        "CLAUDE_CONFIG_DIR": str(tmp_path / "claude"),
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        "DISABLE_AUTOUPDATER": "1",
        "IMR_ENGINE": "fake",
        "IMR_CONFIG_HOME": str(config_home),
        "IMR_STATE_HOME": str(tmp_path / "imr-state"),
    }
    allowed = ",".join([tool_name(name) for name, _ in SCRIPT] + ["Agent"])
    try:
        done = subprocess.run(
            [CLAUDE, "-p", "go", "--plugin-dir", str(ROOT), "--model", "sonnet", f"--allowedTools={allowed}"],
            cwd=project / "src",  # a subfolder: the project file still lands at the project's top
            env=claude_env,
            capture_output=True,
            text=True,
            timeout=240,
        )
    finally:
        api.shutdown()
        api.server_close()
    log = f"stdout:\n{done.stdout}\nstderr:\n{done.stderr[-3000:]}"
    assert done.returncode == 0, log

    first = next((s for s in seen if tool_name("get_config") in json.dumps(s["raw"])), None)
    assert first, f"the plugin's tools were never offered to the model; {log}"
    offered = json.dumps(first["raw"])
    assert all(tool_name(name) in offered for name in tools())
    assert "routing-settings" in offered  # the skill is offered
    main = [s for s in seen if tool_name("get_config") in s["names"]]
    assert main, f"the plugin's tools did not load through ToolSearch; {log}"
    assert {tool_name(name) for name in tools()} <= set(main[-1]["names"])

    results = {r["tool_use_id"]: r for r in max((s["results"] for s in main), key=len)}
    for step, (name, _) in enumerate(SCRIPT):
        result = results.get(f"toolu_imr_{step}")
        assert result is not None, f"{name} was not called; {log}"
        assert not result.get("is_error"), f"{name}: {result_text(result)}"
        assert result_text(result).lstrip().startswith("{"), f"{name}: {result_text(result)}"

    # The changes landed where they should: this project's file, at its top though Claude Code was started
    # in a subfolder, and the person's own settings when asked for.
    assert not (project / "src" / ".intelligent-model-router.json").exists()
    shared = read_file(project / ".intelligent-model-router.json")
    assert [t["model"] for t in shared["tiers"]] == ["haiku", "sonnet", "opus"]
    assert shared["types"] == {"security": {"model": "opus"}}
    assert read_file(config_home / "config.json")["profile"] == "save-money"
    assert "wins over this change" in result_text(results["toolu_imr_5"])  # the project's tiers still win

    # The subagent ran on the model its file names.
    agent_calls = [s for s in seen if HAIKU_AGENT_TEXT in json.dumps(s["raw"].get("system", ""))]
    assert agent_calls, f"the {SUBAGENT} subagent never ran; {log}"
    assert all("haiku" in s["model"] for s in agent_calls), [s["model"] for s in agent_calls]
    assert not results.get("toolu_imr_agent", {}).get("is_error"), result_text(results["toolu_imr_agent"])
