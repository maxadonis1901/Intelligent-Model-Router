"""`imr codex`, `imr antigravity` and `imr connect`: starting and connecting the tools of other companies.

Nothing here starts the real Codex or Antigravity, or reaches OpenAI or Google: `codex` and `agy` are small
scripts on a PATH of the test's own, and the two full runs at the end talk to a fake API on this machine.
"""

from __future__ import annotations

import contextlib
import http.client
import json
import os
import socket
import stat
import subprocess
import sys
import threading
import time
import tomllib
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from conftest import posix_only
from test_cli import free_port, imr

from intelligent_model_router.cli import codex as codex_cli
from intelligent_model_router.cli import connect
from intelligent_model_router.cli.base import FAILED, USAGE, CliError

pytestmark = posix_only  # the stand-in tools are scripts started by their first line

CHATGPT = 'echo "Logged in using ChatGPT" >&2; exit 0'
SIGNED_OUT = 'echo "Not logged in" >&2; exit 1'
GEMINI_KEY = "test-gemini-key-not-real"


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("IMR_ENGINE", "fake")
    for name in ("bin", "home"):
        (tmp_path / name).mkdir()
    out = {
        "IMR_STATE_HOME": str(tmp_path / "state"),
        "IMR_CONFIG_HOME": str(tmp_path / "config"),
        "CLAUDE_CONFIG_DIR": str(tmp_path / "claude"),
        "HOME": str(tmp_path / "home"),
        "SHELL": "/bin/zsh",
        "PATH": os.pathsep.join([str(tmp_path / "bin"), "/usr/bin", "/bin"]),
        "IMR_PORT": str(free_port()),
        "IMR_ENGINE": "fake",
        "IMR_NO_EXEC": "1",
        "NO_COLOR": "1",
    }
    yield out
    stopped = imr(out, "proxy", "stop")
    assert stopped.code == 0, stopped.err  # a proxy left behind would outlive the tests


def program(env, name: str, text: str) -> None:
    path = Path(env["PATH"].split(os.pathsep)[0]) / name
    path.write_text(text, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def python_program(env, name: str, code: str) -> None:
    """Through a shell: a script's first line cannot hold a path with spaces, as this Python's may have."""
    script = Path(env["HOME"]) / f"{name}.py"
    script.write_text(code, encoding="utf-8")
    program(env, name, f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n')


def fake_codex(env, seen: Path, status: str = CHATGPT) -> None:
    """Answers `codex login status`; anything else writes its arguments down, one per line."""
    program(
        env,
        "codex",
        f'#!/bin/sh\nif [ "$1 $2" = "login status" ]; then {status}; fi\nprintf "%s\\n" "$@" > "{seen}"\n',
    )


def fake_agy(env, seen: Path) -> None:
    program(env, "agy", f'#!/bin/sh\n{{ printf "%s\\n" "$@"; env | grep ^AGY_ | sort; }} > "{seen}"\n')


def lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()


def settings_of(argv: list[str]) -> tuple[dict, list[str]]:
    """What Codex makes of `-c key=value` arguments (each value is TOML), and the arguments after them."""
    settings: dict = {}
    while argv[:1] == ["-c"]:
        key, value = argv[1].split("=", 1)
        settings[key] = tomllib.loads(f"v = {value}")["v"]
        argv = argv[2:]
    return settings, argv


def nothing_listens(env) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", int(env["IMR_PORT"]))) != 0


# ---------------------------------------------------------------------------------- imr codex


def test_codex_with_a_chatgpt_sign_in_goes_through_the_proxy(env, tmp_path):
    fake_codex(env, tmp_path / "seen")
    r = imr(env, "codex", "exec", "fix the typo", "--json")
    assert r.code == 0, r.err
    settings, rest = settings_of(lines(tmp_path / "seen"))
    assert rest == ["exec", "fix the typo", "--json"]
    assert settings == {
        "model": "imr",
        "model_provider": "imr",
        "model_providers.imr": {
            "name": "imr",
            "base_url": f"http://127.0.0.1:{env['IMR_PORT']}/chatgpt/v1",
            "requires_openai_auth": True,
        },
    }


@pytest.mark.parametrize(
    ("status", "extra", "argv", "provider"),
    [
        ('echo "API key configured - sk-…" >&2; exit 0', {}, [], {"requires_openai_auth": True}),
        (SIGNED_OUT, {"OPENAI_API_KEY": "sk-test"}, [], {"env_key": "OPENAI_API_KEY"}),
        (CHATGPT, {"CODEX_API_KEY": "sk-test"}, ["exec", "hi"], {"env_key": "CODEX_API_KEY"}),
    ],
)
def test_codex_with_an_api_key_uses_the_openai_side(env, tmp_path, status, extra, argv, provider):
    """The key itself is never on the command line, where other programs could read it."""
    fake_codex(env, tmp_path / "seen", status)
    r = imr({**env, **extra}, "codex", *argv)
    assert r.code == 0, r.err
    settings, rest = settings_of(lines(tmp_path / "seen"))
    url = f"http://127.0.0.1:{env['IMR_PORT']}/openai/v1"
    assert settings["model_providers.imr"] == {"name": "imr", "base_url": url, **provider}
    assert rest == (argv or [])
    assert "sk-test" not in (tmp_path / "seen").read_text(encoding="utf-8") + r.out + r.err


@pytest.mark.parametrize(
    ("status", "says"),
    [
        (SIGNED_OUT, "codex login"),
        ('echo "Logged in using Amazon Bedrock" >&2; exit 0', "cannot route Codex with this sign-in"),
    ],
)
def test_codex_without_a_usable_sign_in_says_what_to_do(env, tmp_path, status, says):
    fake_codex(env, tmp_path / "seen", status)
    r = imr(env, "codex")
    assert r.code == USAGE and says in r.err
    assert not (tmp_path / "seen").exists() and nothing_listens(env)


def test_codex_commands_that_ask_no_model_pass_straight_through(env, tmp_path):
    fake_codex(env, tmp_path / "seen")
    for argv in (["--version"], ["--help"], ["login"], ["mcp", "list"], ["--oss", "hi"]):
        assert imr(env, "codex", *argv).code == 0
        assert lines(tmp_path / "seen") == argv
    assert nothing_listens(env), "a proxy was started"


def test_codex_with_a_model_you_name_is_not_routed(env, tmp_path):
    fake_codex(env, tmp_path / "seen")
    r = imr(env, "codex", "-m", "gpt-6.2-sol")
    assert r.code == 0 and "used as it is" in r.err
    assert settings_of(lines(tmp_path / "seen"))[1] == ["-m", "gpt-6.2-sol"]  # after ours, so it wins


def test_the_tools_not_installed_says_how_to_get_them(env):
    for command, word in (("codex", "Codex"), ("antigravity", "Antigravity")):
        r = imr(env, command)
        assert r.code == FAILED and word in r.err and "not installed" in r.err
        assert f"imr connect {command}" in r.err  # someone with only the app


# ---------------------------------------------------------------------------------- imr antigravity


def test_antigravity_gets_the_proxy_as_its_gateway(env, tmp_path):
    fake_agy(env, tmp_path / "seen")
    r = imr({**env, "GEMINI_API_KEY": GEMINI_KEY}, "antigravity", "-p", "fix the typo")
    assert r.code == 0, r.err
    seen = lines(tmp_path / "seen")
    assert seen[:4] == ["--model", "imr", "-p", "fix the typo"]
    assert dict(line.split("=", 1) for line in seen[4:]) == {
        "AGY_LLM_GATEWAY_URL": f"http://127.0.0.1:{env['IMR_PORT']}",
        "AGY_LLM_GATEWAY_API_KEY": GEMINI_KEY,
        "AGY_LLM_GATEWAY_WIRE_PROTOCOL": "genai",
        "AGY_LLM_GATEWAY_MODELS": "imr,gemini-3.5-flash-lite,gemini-helium,gemini-4-neon,gemini-4-carbon",
    }
    assert GEMINI_KEY not in r.out + r.err


def test_agy_is_the_same_command(env, tmp_path):
    fake_agy(env, tmp_path / "seen")
    key = {**env, "GEMINI_API_KEY": GEMINI_KEY}
    assert imr(key, "agy", "--model", "gemini-helium").code == 0
    assert lines(tmp_path / "seen")[:2] == ["--model", "gemini-helium"]
    assert imr(key, "agy", "models").code == 0
    assert lines(tmp_path / "seen")[0] == "models"  # it takes no --model
    assert imr(env, "agy", "--version").code == 0  # needs no key


def test_antigravity_without_a_key_says_why_it_needs_one(env, tmp_path):
    fake_agy(env, tmp_path / "seen")
    r = imr(env, "antigravity")
    assert r.code == USAGE and "GEMINI_API_KEY" in r.err and "Google sign-in" in r.err
    assert not (tmp_path / "seen").exists() and nothing_listens(env)


def test_antigravity_behind_another_gateway_is_not_taken_over(env, tmp_path):
    fake_agy(env, tmp_path / "seen")
    other = {**env, "GEMINI_API_KEY": GEMINI_KEY, "AGY_LLM_GATEWAY_URL": "https://gateway.example/"}
    r = imr(other, "antigravity")
    assert r.code == USAGE and "imr gemini upstream https://gateway.example" in r.err


# ---------------------------------------------------------------------------------- imr connect codex

MINE = """\
# my settings
model = "gpt-6.2-sol"   # the good one
approval_policy = "on-request"
notify = [
  "say",
  "done",
]

[model_providers.work]
name = "work"
base_url = "https://work.example/v1"

[projects."/Users/me/app"]
trust_level = "trusted"
"""


def codex_file(env) -> Path:
    return Path(env["HOME"]) / ".codex" / "config.toml"


def test_connect_codex_keeps_every_other_setting_and_undoes_itself(env):
    path = codex_file(env)
    path.parent.mkdir()
    path.write_text(MINE, encoding="utf-8")
    path.chmod(0o600)
    r = imr(env, "connect", "codex", "--sign-in", "chatgpt", "-y")
    assert r.code == 0, r.err
    assert "set aside" in r.out and "gpt-6.2-sol" in r.out
    before, after = tomllib.loads(MINE), tomllib.loads(path.read_text(encoding="utf-8"))
    assert after["model"] == after["model_provider"] == "imr"
    url = f"http://127.0.0.1:{env['IMR_PORT']}/chatgpt/v1"
    ours = {"name": "imr", "base_url": url, "requires_openai_auth": True}
    assert after["model_providers"] == {**before["model_providers"], "imr": ours}
    for name in ("approval_policy", "notify", "projects"):
        assert after[name] == before[name]
    assert "# my settings" in path.read_text(encoding="utf-8")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert path.with_name("config.toml.before-imr").read_text(encoding="utf-8") == MINE

    assert "connected through" in imr(env, "connect").out
    once = path.read_text(encoding="utf-8")
    assert imr(env, "connect", "codex", "--sign-in", "chatgpt", "-y").code == 0
    assert path.read_text(encoding="utf-8") == once  # again changes nothing, the copy of yours included
    assert path.with_name("config.toml.before-imr").read_text(encoding="utf-8") == MINE

    assert imr(env, "connect", "codex", "--remove", "-y").code == 0
    assert path.read_text(encoding="utf-8") == MINE
    assert "not connected" in imr(env, "connect", "codex", "--remove", "-y").out


def test_connect_codex_leaves_what_changed_since_then(env):
    """Codex writes to the same file: a model chosen there, or a project trusted, stays after --remove."""
    path = codex_file(env)
    path.parent.mkdir()
    path.write_text(MINE, encoding="utf-8")
    imr(env, "connect", "codex", "--sign-in", "chatgpt", "-y")
    text = path.read_text(encoding="utf-8").replace("model = 'imr'  # imr connect", 'model = "gpt-6-luna"')
    path.write_text(text + '\n[projects."/new"]\ntrust_level = "trusted"\n', encoding="utf-8")
    assert imr(env, "connect", "codex", "--remove", "-y").code == 0
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    assert data["model"] == "gpt-6-luna" and "model_provider" not in data
    assert "/new" in data["projects"] and list(data["model_providers"]) == ["work"]


@pytest.mark.parametrize(
    "text",
    [
        "",
        'model = "x"\n',
        '[a]\nmodel = "not the top one"\n',
        "notify = [\n[1],\n[2]\n]\n[a]\nb = 1\n",
        'note = """\n[not a table]\n"""\nmodel_provider = "work"\n[model_providers.work]\nname = "w"\n',
        'model_providers = { work = { name = "w" } }\n',
        'note = """\nmodel = "in a string"\n"""\n',
    ],
)
def test_codex_settings_come_through_whole_or_not_at_all(text):
    top, provider = connect.codex_lines("http://127.0.0.1:1/chatgpt/v1", codex_cli.SignIn("chatgpt"))
    before = tomllib.loads(text)
    try:
        after, _ = connect.with_imr(text, top, provider, Path("config.toml"))
    except CliError as err:
        assert "safely" in str(err)  # an inline table cannot be added to, a string must not change
        assert "{" in text or "in a string" in text
        return
    data = tomllib.loads(after)
    assert data.pop("model") == data.pop("model_provider") == "imr"
    assert data["model_providers"].pop("imr")["requires_openai_auth"] is True
    if not data["model_providers"]:
        del data["model_providers"]
    assert data == {k: v for k, v in before.items() if k not in ("model", "model_provider")}
    assert connect.without_imr(after) == text


def test_connect_codex_refuses_a_broken_file_and_a_provider_of_yours(env):
    path = codex_file(env)
    path.parent.mkdir()
    for text, says in (
        ("model = \n", "not valid TOML"),
        ('[model_providers.imr]\nname = "x"\n', "already has"),
    ):
        path.write_text(text, encoding="utf-8")
        r = imr(env, "connect", "codex", "--sign-in", "chatgpt", "-y")
        assert r.code != 0 and says in r.err
        assert path.read_text(encoding="utf-8") == text


def test_connect_codex_asks_first_and_can_only_print(env, tmp_path):
    fake_codex(env, tmp_path / "seen")
    r = imr(env, "connect", "codex", "--print")
    assert r.code == 0 and nothing_listens(env)
    assert tomllib.loads(r.out)["model"] == "imr"
    r = imr(env, "connect", "codex", inp="n\n")
    assert r.code == FAILED and "Nothing was changed" in r.out
    assert not codex_file(env).exists()


# ---------------------------------------------------------------------------------- imr connect antigravity


def test_connect_antigravity_writes_a_private_file_and_undoes_itself(env):
    path = Path(env["HOME"]) / ".antigravity" / "settings.json"
    path.parent.mkdir()
    mine = {"theme": "dark", "models": {"defaultModelId": "gemini-helium"}}
    path.write_text(json.dumps(mine), encoding="utf-8")
    key = {**env, "GEMINI_API_KEY": GEMINI_KEY}
    r = imr(key, "connect", "antigravity", "-y")
    assert r.code == 0, r.err
    assert GEMINI_KEY not in r.out + r.err
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["theme"] == "dark" and data["models"]["defaultModelId"] == "imr"
    assert data["models"]["list"][0] == {"modelId": "imr"} and len(data["models"]["list"]) == 5
    assert data["gateway"] == {
        "enabled": True,
        "url": f"http://127.0.0.1:{env['IMR_PORT']}",
        "apiKey": GEMINI_KEY,
        "wireProtocol": "genai",
    }
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert imr(env, "connect", "antigravity", "-y").code == 0  # again: the key is known by now

    assert imr(env, "connect", "antigravity", "--remove", "-y").code == 0
    assert json.loads(path.read_text(encoding="utf-8")) == mine


def test_connect_antigravity_keeps_a_gateway_of_yours(env):
    path = Path(env["HOME"]) / ".antigravity" / "settings.json"
    path.parent.mkdir()
    text = json.dumps({"gateway": {"enabled": True, "url": "https://gateway.example", "apiKey": "k"}})
    path.write_text(text, encoding="utf-8")
    r = imr({**env, "GEMINI_API_KEY": GEMINI_KEY}, "connect", "antigravity", "-y")
    assert r.code == USAGE and "imr gemini upstream https://gateway.example" in r.err
    assert path.read_text(encoding="utf-8") == text
    assert imr(env, "connect", "antigravity").code == USAGE


def test_connect_antigravity_without_a_key_changes_nothing(env):
    r = imr(env, "connect", "antigravity", "-y")
    assert r.code == USAGE and "GEMINI_API_KEY" in r.err
    assert not (Path(env["HOME"]) / ".antigravity").exists()


# ---------------------------------------------------------------------------------- imr doctor


def test_doctor_knows_the_tools_and_a_connection_without_a_proxy(env, tmp_path):
    def checks(name: str) -> list[tuple[str, str]]:
        found = imr(env, "doctor", "--json").json()
        return [(c["state"], c["detail"] + " " + (c.get("fix") or "")) for c in found if c["name"] == name]

    assert [state for state, _ in checks("codex") + checks("antigravity")] == ["info", "info"]
    fake_codex(env, tmp_path / "seen", SIGNED_OUT)
    fake_agy(env, tmp_path / "seen")
    [(state, text)] = checks("codex")
    assert state == "warn" and "codex login" in text
    [(state, text)] = checks("antigravity")
    assert state == "warn" and "GEMINI_API_KEY" in text

    fake_codex(env, tmp_path / "seen")
    assert imr(env, "connect", "codex", "-y").code == 0
    assert [state for state, _ in checks("codex")] == ["ok", "ok"]
    stopped = imr(env, "proxy", "stop")
    assert stopped.code == 0, stopped.err
    state, text = checks("codex")[1]
    assert state == "bad" and "imr proxy start" in text  # plain `codex` cannot reach a model now


# ---------------------------------------------------------------------------------- a full run each


@pytest.fixture
def api():
    """A stand-in for OpenAI and for Google: says which model it was asked for, and with which key."""
    asked: list[tuple[str, str]] = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if "generateContent" in self.path or "streamGenerateContent" in self.path:
                model = self.path.split("/models/")[1].split(":")[0]
                key = self.headers.get("x-goog-api-key") or self.headers.get("Authorization") or ""
                data = {"candidates": [{"content": {"role": "model", "parts": [{"text": "ok"}]}}]}
            else:
                model, key = body["model"], self.headers.get("Authorization") or ""
                data = {"id": "r", "object": "response", "model": model, "status": "completed", "output": []}
            asked.append((model, key))
            raw = json.dumps(data).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    server.asked = asked
    server.url = f"http://127.0.0.1:{server.server_address[1]}"
    yield server
    server.shutdown()
    server.server_close()


CODEX = """\
import json, os, sys, tomllib, urllib.request
args, settings = sys.argv[1:], {}
if args[:2] == ["login", "status"]:
    sys.exit("Not logged in")
while args[:1] == ["-c"]:
    key, value = args[1].split("=", 1)
    settings[key], args = tomllib.loads("v = " + value)["v"], args[2:]
provider = settings["model_providers." + settings["model_provider"]]
content = [{"type": "input_text", "text": args[-1]}]
body = {"model": settings["model"], "input": [{"type": "message", "role": "user", "content": content}]}
headers = {"Authorization": "Bearer " + os.environ[provider["env_key"]], "Content-Type": "application/json"}
request = urllib.request.Request(provider["base_url"] + "/responses", json.dumps(body).encode(), headers)
urllib.request.urlopen(request).read()
"""

AGY = """\
import json, os, sys, urllib.request
model, prompt = sys.argv[2], sys.argv[-1]
body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}]}
key = "Bearer " + os.environ["AGY_LLM_GATEWAY_API_KEY"]
url = f"{os.environ['AGY_LLM_GATEWAY_URL']}/v1beta/models/{model}:generateContent"
headers = {"Authorization": key, "Content-Type": "application/json"}
urllib.request.urlopen(urllib.request.Request(url, json.dumps(body).encode(), headers)).read()
"""

EASY, HARD = "hi", "design a distributed consensus protocol and prove its safety and liveness formally"


def test_codex_asks_openai_for_the_model_each_prompt_needs(env, api):
    python_program(env, "codex", CODEX)
    env |= {"IMR_OPENAI_UPSTREAM": f"{api.url}/v1", "OPENAI_API_KEY": "sk-test-not-real"}
    imr(env, "openai", "models", "haiku=small", "sonnet=mid", "opus=big", "fable=biggest")
    for prompt in (EASY, HARD):
        r = imr(env, "codex", "exec", prompt)
        assert r.code == 0, r.err
    levels = [imr(env, "route", prompt, "--json").json()["model"] for prompt in (EASY, HARD)]
    ids = {"haiku": "small", "sonnet": "mid", "opus": "big", "fable": "biggest"}
    assert [model for model, _ in api.asked] == [ids[level] for level in levels]
    assert api.asked[0][0] != api.asked[1][0]
    assert {key for _, key in api.asked} == {"Bearer sk-test-not-real"}


def test_antigravity_asks_google_for_the_model_each_prompt_needs(env, api):
    python_program(env, "agy", AGY)
    env |= {"IMR_GEMINI_UPSTREAM": api.url, "GEMINI_API_KEY": GEMINI_KEY}
    imr(env, "gemini", "models", "haiku=small", "sonnet=mid", "opus=big", "fable=biggest")
    for prompt in (EASY, HARD):
        r = imr(env, "antigravity", "-p", prompt)
        assert r.code == 0, r.err
    levels = [imr(env, "route", prompt, "--json").json()["model"] for prompt in (EASY, HARD)]
    ids = {"haiku": "small", "sonnet": "mid", "opus": "big", "fable": "biggest"}
    assert [model for model, _ in api.asked] == [ids[level] for level in levels]
    assert api.asked[0][0] != api.asked[1][0]
    assert all(GEMINI_KEY in key for _, key in api.asked)


# ------------------------------------------------------------------------------- stopping the proxy

STOPPED_WHILE_CLEANING_UP = """
import os, signal, sys, weakref
from intelligent_model_router.proxy import __main__ as program, server

class Thing: pass

def clean_up(_):
    os.kill(os.getpid(), signal.SIGTERM)
    for _ in range(1000): pass

real = server.ProxyServer.process_request

def process_request(self, *args):
    real(self, *args)
    thing = Thing()
    keep = weakref.ref(thing, clean_up)
    del thing  # the signal lands inside the callback, where Python drops an exception

server.ProxyServer.process_request = process_request
sys.exit(program.main(["--port", sys.argv[1], "--no-warm-up"]))
"""


@posix_only  # Windows ends the process at once
def test_a_stop_is_not_lost_when_it_lands_while_python_cleans_up(env, tmp_path):
    """`imr proxy stop` once left the proxy running: the signal's exception was raised in a callback."""
    command = [sys.executable, "-c", STOPPED_WHILE_CLEANING_UP, env["IMR_PORT"]]
    with subprocess.Popen(command, env=env, cwd=tmp_path, stderr=subprocess.DEVNULL) as proxy:
        try:
            deadline = time.monotonic() + 20
            while proxy.poll() is None and time.monotonic() < deadline:
                with contextlib.suppress(OSError, http.client.HTTPException):
                    url = f"http://127.0.0.1:{env['IMR_PORT']}/_imr/health"
                    urllib.request.urlopen(url, timeout=1).read()
                    break
                time.sleep(0.05)
            assert proxy.wait(5) == 0
        finally:
            proxy.kill()


STOPPED_WHILE_DOWNLOADING = """
import runpy, sys, time
from concurrent.futures import ThreadPoolExecutor
import intelligent_model_router.proxy as proxy

def download(server):
    ThreadPoolExecutor(1).submit(time.sleep, 60)  # as huggingface_hub does: Python waits for these at exit

proxy.warm_up = download
sys.argv = ["imr", "--port", sys.argv[1]]
runpy.run_module("intelligent_model_router.proxy", run_name="__main__")
"""


@posix_only
def test_a_stop_does_not_wait_for_the_model_to_download(env, tmp_path):
    """On a first run `imr proxy stop` once hung until the 800 MB had arrived."""
    command = [sys.executable, "-c", STOPPED_WHILE_DOWNLOADING, env["IMR_PORT"]]
    with subprocess.Popen(command, env=env, cwd=tmp_path, stderr=subprocess.DEVNULL) as proxy:
        try:
            deadline = time.monotonic() + 20
            while proxy.poll() is None and time.monotonic() < deadline:
                with contextlib.suppress(OSError, http.client.HTTPException):
                    url = f"http://127.0.0.1:{env['IMR_PORT']}/_imr/health"
                    urllib.request.urlopen(url, timeout=1).read()
                    break
                time.sleep(0.05)
            proxy.terminate()
            assert proxy.wait(5) == 0
        finally:
            proxy.kill()
