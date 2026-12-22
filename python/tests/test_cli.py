"""The `imr` command, end to end through `main(argv, ctx)` with a fake model and a home folder of its own.

Nothing here starts the real Claude Code: `claude` is a small script on a PATH of the test's own.
"""

from __future__ import annotations

import http.client
import io
import json
import os
import socket
import stat
import sys
import threading
from pathlib import Path

import pytest
from conftest import posix_only

from intelligent_model_router.cli import EXIT_CODES, main, parser
from intelligent_model_router.cli.base import FAILED, PROXY, SETTINGS, USAGE, CliError, Ctx
from intelligent_model_router.cli.output import command_line
from intelligent_model_router.cli.proxyctl import _check_api_setup, _prompt_in, command_argv
from intelligent_model_router.cli.setup import (
    MARK_BEGIN,
    MARK_END,
    is_our_status_line,
    rc_file,
    wrapped_status_line,
)
from intelligent_model_router.models import bundled, install_update, list_problems, shipped
from intelligent_model_router.proxy.state import status_path, write_json


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("IMR_ENGINE", "fake")  # read from os.environ by the engine loader
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    home = tmp_path / "home"
    home.mkdir()
    return {
        "IMR_ENGINE": "fake",  # and by the proxies these commands start
        "IMR_STATE_HOME": str(tmp_path / "state"),
        "IMR_CONFIG_HOME": str(tmp_path / "config"),
        "CLAUDE_CONFIG_DIR": str(tmp_path / "claude"),
        "HOME": str(home),
        "SHELL": "/bin/zsh",
        "PATH": str(bin_dir),
        "IMR_PORT": str(free_port()),
        "NO_COLOR": "1",
    }


@pytest.fixture
def work(tmp_path):
    folder = tmp_path / "work"
    folder.mkdir()
    return folder


class Run:
    def __init__(self, code: int, out: str, err: str):
        self.code, self.out, self.err = code, out, err

    def json(self):
        return json.loads(self.out)


def imr(env, *argv: str, inp: str = "", cwd: Path | None = None, stdin: io.StringIO | None = None) -> Run:
    out, err = io.StringIO(), io.StringIO()
    ctx = Ctx(
        env=env, cwd=cwd or Path(env["HOME"]), out=out, err=err, inp=stdin or io.StringIO(inp), keys=False
    )
    code = main(list(argv), ctx)
    return Run(code, out.getvalue(), err.getvalue())


def fake_claude(env, script: str = 'echo "2.0.0 (Claude Code)"') -> Path:
    if os.name == "nt":
        pytest.skip("the stand-in Claude Code is a shell script")
    path = Path(env["PATH"]) / "claude"
    path.write_text(f"#!/bin/sh\n{script}\n", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


# ---------------------------------------------------------------------------------- the command


def test_help_lists_every_command_group_and_exit_code(env):
    text = parser().format_help()
    for code, meaning in EXIT_CODES.items():
        assert f"{code:<4}{meaning}" in text
    for name in ("setup", "claude", "doctor", "route", "pin", "settings", "uninstall-hooks"):
        assert name in text


def test_every_command_is_in_exactly_one_help_group():
    import argparse

    from intelligent_model_router.cli import GROUPS

    sub = next(a for a in parser()._actions if isinstance(a, argparse._SubParsersAction))
    commands = {p.prog.split()[-1] for p in sub.choices.values()}  # an alias names the command it is for
    grouped = [name for _, names in GROUPS for name in names]
    assert sorted(grouped) == sorted(commands) and len(grouped) == len(set(grouped))


def test_no_command_points_a_new_user_to_setup(env):
    r = imr(env)
    assert r.code == 0
    assert "imr setup" in r.out
    imr(env, "setup", "--yes", "--no-statusline", "--no-alias")
    r = imr(env)
    assert "New here" not in r.out and "imr claude" in r.out


def test_unknown_command_and_bad_flag_are_usage_errors(env):
    assert imr(env, "nonsense").code == USAGE
    assert imr(env, "route", "--no-such-flag", "x").code == USAGE


def test_version_exits_zero(env, capsys):
    assert imr(env, "--version").code == 0
    assert "imr " in capsys.readouterr().out


def test_broken_settings_exit_3_listing_each_problem(env):
    config = Path(env["IMR_CONFIG_HOME"]) / "config.json"
    config.parent.mkdir(parents=True)
    config.write_text('{"profile": "nope", "tiers": "x"}', encoding="utf-8")
    r = imr(env, "route", "hello")
    assert r.code == SETTINGS
    assert "problem" in r.err and "imr config show --origin" in r.err


def test_cli_error_prints_its_hint_and_code(env):
    r = imr(env, "route", "   ")
    assert r.code == USAGE
    assert "the prompt is empty" in r.err and "→" in r.err


# ---------------------------------------------------------------------------------- prompts


def test_route_prints_a_decision_and_json_is_stable(env):
    r = imr(env, "route", "fix the typo in the README")
    assert r.code == 0 and r.out.strip()
    data = imr(env, "route", "--json", "fix the typo in the README").json()
    for key in ("model", "model_id", "reason", "score", "level", "type"):
        assert key in data
    assert data["model"] in bundled()["models"]


def test_route_reads_a_piped_prompt_and_a_file(env, work):
    assert imr(env, "route", "--json", inp="explain recursion\n").json()["model"]
    (work / "p.txt").write_text("design a database schema", encoding="utf-8")
    assert imr(env, "route", "--json", "-f", "p.txt", cwd=work).json()["model"]
    assert imr(env, "route", "-f", "p.txt", "words", cwd=work).code == USAGE
    hard = "design a lock-free multi-producer queue and prove it linearizable"
    piped, given = (imr(env, "route", "--json", *args, inp=hard).json() for args in (["-"], [hard]))
    same = {"id": None, "elapsed_ms": None}  # these differ from run to run
    assert {**piped, **same} == {**given, **same}  # '-' reads stdin, as -f - does


def test_route_json_from_stdin_is_the_contract_for_other_programs(env):
    from intelligent_model_router.config import load_config
    from intelligent_model_router.router import Router

    r = imr(env, "route", "--json", inp="refactor the payment module\n")
    assert r.code == 0 and r.err == ""  # stdout is only the JSON; notes go to stderr
    data = r.json()
    same = Router(config=load_config(env=env), env=env).route("refactor the payment module\n").as_dict()
    assert set(data) == set(same)  # the same stable shape as the Python API's Route.as_dict()
    assert data["model"] == same["model"] and data["score"] == same["score"]


def test_the_names_in_the_brief_work_too(env):
    assert imr(env, "init", "--yes", "--no-statusline", "--no-alias").code == 0
    assert imr(env, "types", "set", "security", "--min", "opus").code == 0
    assert imr(env, "types", "clear", "security").code == 0


def test_route_pin_wins(env):
    assert imr(env, "route", "--json", "--pin", "opus", "hi").json()["model"] == "opus"


def test_score_and_test(env, work):
    data = imr(env, "score", "--json", "write a parser").json()
    assert 0 <= data["complexity"] <= 1
    (work / "prompts.txt").write_text("hi\n\nwrite a compiler\n", encoding="utf-8")
    r = imr(env, "test", "--json", "prompts.txt", cwd=work)
    assert r.code == 0
    lines = [json.loads(line) for line in r.out.splitlines() if line.strip()]
    assert len(lines) == 2  # the blank line is skipped


def test_route_is_a_question_and_logs_nothing(env):
    logged = {**env, "IMR_LOG": "1"}
    assert imr(logged, "route", "fix the navbar").code == 0
    r = imr(logged, "why")
    assert r.code == FAILED and "no decisions logged yet" in r.err


def test_why_explains_a_logged_decision(env):
    from intelligent_model_router.config import load_config
    from intelligent_model_router.router import Router

    logged = {**env, "IMR_LOG": "1"}
    route = Router(config=load_config(env=logged), env=logged).route("fix the navbar overlap")
    r = imr(logged, "why")
    assert r.code == 0 and route.model in r.out
    record = imr(logged, "why", "--json", route.id[:8]).json()
    assert record["model"] == route.model
    assert "navbar" not in json.dumps(record)  # no prompt text unless asked


# ---------------------------------------------------------------------------------- settings


def test_settings_commands_write_the_user_file(env):
    assert imr(env, "profile", "use", "save-money").code == 0
    assert imr(env, "types", "set", "security", "--min", "opus").code == 0
    assert imr(env, "rules", "add", "terraform", "--min", "opus").code == 0
    assert "terraform" in imr(env, "rules", "list").out
    assert imr(env, "config", "set", "log.enabled", "true").code == 0
    saved = json.loads((Path(env["IMR_CONFIG_HOME"]) / "config.json").read_text(encoding="utf-8"))
    assert saved["profile"] == "save-money"
    assert saved["types"]["security"] == {"min_model": "opus"}
    assert saved["log"]["enabled"] is True
    assert "save-money" in imr(env, "config", "show", "--json").out


def test_a_bad_setting_is_refused_and_nothing_is_written(env):
    r = imr(env, "config", "set", "proxy.port", '"not a port"')
    assert r.code == SETTINGS
    assert not (Path(env["IMR_CONFIG_HOME"]) / "config.json").exists()


def test_a_project_file_cannot_choose_the_command_imr_run_starts(env, tmp_path):
    repo = tmp_path / "cloned"
    repo.mkdir()
    r = imr(env, "config", "set", "command", "sh -c {prompt} {model}", "--project", cwd=repo)
    assert r.code == SETTINGS and "only be set in your own settings" in r.err
    assert not (repo / ".intelligent-model-router.json").exists()
    # A file that is already there (it came with the repository) stops `imr run` before anything starts.
    (repo / ".intelligent-model-router.json").write_text('{"target": "command", "command": "touch {model}"}')
    r = imr(env, "run", "hello", cwd=repo)
    assert r.code == SETTINGS and not any(p.name.startswith("claude") for p in repo.iterdir())


def test_tiers_set_must_add_up(env):
    assert imr(env, "tiers", "set", "haiku 30%, sonnet 50%, opus 20%").code == 0
    assert imr(env, "tiers", "set", "haiku 30%, sonnet 10%").code != 0


def test_models_list(env):
    r = imr(env, "models", "list", "--json")
    assert r.code == 0
    assert set(bundled()["models"]) <= {m["name"] for m in r.json()}


def test_models_list_shows_a_newer_version_seen_answering(env):
    from intelligent_model_router.models import learn

    learn("claude-sonnet-5-6", today="2027-02-01")
    by_name = {m["name"]: m for m in imr(env, "models", "list", "--json").json()}
    assert by_name["sonnet"]["id"] == "claude-sonnet-5-6"
    assert (by_name["sonnet"]["seen"], by_name["sonnet"]["listed_id"]) == ("2027-02-01", "claude-sonnet-5-5")
    out = imr(env, "models", "list").out
    assert "claude-sonnet-5-6" in out and "imr config set models.sonnet.id claude-sonnet-5-5" in out


# ---------------------------------------------------------------------------------- the model list


def newer_list(days_ahead: str = "2999-01-01") -> dict:
    data = json.loads(json.dumps(bundled()))
    data["updated"] = days_ahead
    return data


def test_a_fetched_model_list_is_checked():
    assert list_problems(newer_list()) == []
    assert list_problems([]) == ["not a JSON object"]
    broken = newer_list()
    broken["updated"] = "soon"
    name = next(iter(broken["models"]))
    broken["models"][name] = {"price": {"input": "x"}}
    problems = list_problems(broken)
    assert any("updated" in p for p in problems)
    assert any(f"models.{name}" in p for p in problems)
    dropped = newer_list()
    dropped["models"].pop(name)
    assert any("drops" in p for p in list_problems(dropped))


def test_a_newer_list_is_used_and_an_older_one_ignored(env):
    assert shipped(env) == bundled()
    with pytest.raises(ValueError):
        install_update({"updated": "2999-01-01"}, env)
    older = newer_list("2000-01-01")
    assert install_update(older, env) is False
    data = newer_list()
    assert install_update(data, env) is True
    assert shipped(env)["updated"] == "2999-01-01"
    assert install_update(data, env) is False  # already in use


# ---------------------------------------------------------------------------------- on, off, pin


def test_pin_unpin_on_off_write_the_control_file(env):
    assert imr(env, "pin", "opus").code == 0
    assert "pinned opus" in imr(env, "statusline").out or imr(env, "status").code == PROXY
    r = imr(env, "pin", "opsu")
    assert r.code == USAGE and "did you mean opus" in r.err
    assert imr(env, "unpin").code == 0
    assert imr(env, "off").code == 0
    r = imr(env, "doctor")
    assert "routing" in r.out and "imr on" in r.out
    assert imr(env, "on").code == 0


def test_status_is_5_when_the_proxy_is_stopped(env):
    r = imr(env, "status")
    assert r.code == PROXY


@pytest.mark.parametrize("given", ["", "not json", '{"session_id": "abc"}', "[1, 2]"])
def test_statusline_never_fails(env, given):
    r = imr(env, "statusline", inp=given)
    assert r.code == 0
    assert r.out.startswith("imr")
    assert len(r.out.strip().splitlines()) == 1


def test_statusline_shows_this_sessions_route(env):
    write_json(
        status_path(env),
        {
            "running": True,
            "pid": os.getpid(),
            "sessions": {"abc": {"line": "imr · opus · hard 0.71"}, "def": {"line": "imr · haiku"}},
        },
    )
    assert imr(env, "statusline", inp='{"session_id": "abc"}').out.strip() == "imr · opus · hard 0.71"
    assert imr(env, "statusline", inp='{"session_id": "zzz"}').out.strip() == "imr · waiting for a prompt"


def your_status_line(tmp_path, body: str) -> str:
    """A status line of your own: a script reading Claude Code's JSON, as a command for the shell."""
    script = tmp_path / "my_status.py"
    script.write_text(f"import json, sys, time\ninfo = json.load(sys.stdin)\n{body}\n", encoding="utf-8")
    return command_line([sys.executable, str(script)])


CLAUDE_JSON = json.dumps(
    {"session_id": "abc", "model": {"id": "claude-opus-5-5", "display_name": "Opus 5.5"}}
)


def routed(env, **entry) -> None:
    line = "imr · haiku · trivial 0.03 · general knowledge"
    write_json(
        status_path(env),
        {"running": True, "pid": os.getpid(), "sessions": {"abc": {"model": "haiku", "line": line, **entry}}},
    )


def test_statusline_wrap_shows_the_model_that_answered_in_your_own_line(env, tmp_path):
    mine = your_status_line(tmp_path, 'print(info["model"]["display_name"], "| my bar")')
    routed(env)
    r = imr(env, "statusline", "--wrap", mine, inp=CLAUDE_JSON)
    assert r.code == 0
    assert r.out.splitlines() == ["Haiku | my bar", "imr · haiku · trivial 0.03 · general knowledge"]


def test_statusline_wrap_names_the_fallback_and_leaves_shadow_mode_alone(env, tmp_path):
    mine = your_status_line(tmp_path, 'print(info["model"]["display_name"])')
    routed(env, model="opus", fallback="fable busy")
    assert imr(env, "statusline", "--wrap", mine, inp=CLAUDE_JSON).out.splitlines()[0] == "Opus"
    routed(env, shadow=True)  # in shadow mode Claude Code's own model answered
    assert imr(env, "statusline", "--wrap", mine, inp=CLAUDE_JSON).out.splitlines()[0] == "Opus 5.5"


def test_statusline_wrap_without_the_proxy_leaves_your_line_as_it_is(env, tmp_path):
    mine = your_status_line(tmp_path, 'print(info["model"]["display_name"], "| my bar")')
    r = imr(env, "statusline", "--wrap", mine, inp=CLAUDE_JSON)
    assert r.out.splitlines() == ["Opus 5.5 | my bar", "imr · proxy not running"]


@pytest.mark.parametrize("body", ["sys.exit(3)", "raise SystemExit('broken')", "time.sleep(30)"])
def test_statusline_wrap_never_fails_when_your_line_does(env, tmp_path, monkeypatch, body):
    monkeypatch.setattr("intelligent_model_router.cli.proxyctl.WRAPPED_TIMEOUT", 1.0)
    routed(env)
    r = imr(env, "statusline", "--wrap", your_status_line(tmp_path, body), inp=CLAUDE_JSON)
    assert r.code == 0
    assert r.out.splitlines() == ["imr · haiku · trivial 0.03 · general knowledge"]


# ---------------------------------------------------------------------------------- the proxy


def test_stop_never_kills_a_pid_it_only_read_from_the_status_file(env):
    write_json(status_path(env), {"running": True, "pid": os.getpid()})  # alive, but not a proxy
    r = imr(env, "proxy", "stop")
    assert r.code == FAILED
    assert f"kill {os.getpid()}" in r.err


def test_a_dead_pid_in_the_status_file_counts_as_stopped(env):
    write_json(status_path(env), {"running": True, "pid": 2**22 + 12345})
    r = imr(env, "proxy", "stop")
    assert r.code == 0 and "not running" in r.out


@pytest.mark.skipif(sys.platform == "win32", reason="signals differ")
def test_proxy_start_status_restart_stop(env):
    env = {**env, "PATH": os.pathsep.join([env["PATH"], os.environ.get("PATH", "")])}
    try:
        r = imr(env, "proxy", "start")
        assert r.code == 0, r.err
        assert "running" in r.out
        assert imr(env, "status").code == 0
        status = imr(env, "status", "--json")
        assert status.code == 0
        assert imr(env, "proxy", "start").out.startswith("The proxy is already running")
        assert imr(env, "proxy", "restart").code == 0
        assert "proxy" in imr(env, "doctor").out
    finally:
        r = imr(env, "proxy", "stop")
    assert r.code == 0 and "stopped" in r.out
    assert imr(env, "status").code == PROXY


# ---------------------------------------------------------------------------------- claude and run


def test_prompt_in_skips_options_and_their_values():
    assert _prompt_in(["--model", "opus", "-p", "fix it"]) == "fix it"
    assert _prompt_in(["--permission-mode", "plan", "--verbose"]) is None
    assert _prompt_in(["explain", "--model", "x"]) == "explain"


def test_command_argv_keeps_the_prompt_one_argument():
    argv, stdin = command_argv("aider --model {model} --message {prompt}", "m-1", "a; rm -rf / $(x)")
    assert argv == ["aider", "--model", "m-1", "--message", "a; rm -rf / $(x)"]
    assert stdin is None
    argv, stdin = command_argv("llm -m {model}", "m-1", "hello")
    assert argv == ["llm", "-m", "m-1"] and stdin == "hello"
    with pytest.raises(CliError):
        command_argv("", "m", "p")
    with pytest.raises(CliError):
        command_argv('aider "unclosed', "m", "p")


def ctx_for(env) -> Ctx:
    return Ctx(env=env, out=io.StringIO(), err=io.StringIO(), inp=io.StringIO(), keys=False)


def test_api_setups_the_proxy_cannot_route_are_refused(env):
    with pytest.raises(CliError) as err:
        _check_api_setup(ctx_for({**env, "CLAUDE_CODE_USE_BEDROCK": "1"}), None)
    assert err.value.code == USAGE
    _check_api_setup(ctx_for({**env, "CLAUDE_CODE_USE_BEDROCK": "0"}), None)
    with pytest.raises(CliError) as err:
        _check_api_setup(ctx_for({**env, "ANTHROPIC_BASE_URL": "https://gateway.example"}), None)
    assert "proxy.upstream" in (err.value.hint or "")
    own = "http://127.0.0.1:4747"
    _check_api_setup(ctx_for({**env, "ANTHROPIC_BASE_URL": own + "/"}), own)
    with pytest.raises(CliError) as err:
        _check_api_setup(ctx_for({**env, "CLAUDE_CODE_USE_FOUNDRY": "1"}), None)
    assert "CLAUDE_CODE_USE_FOUNDRY" in str(err.value)


def test_a_proxy_started_from_another_project_is_named(env, tmp_path):
    from intelligent_model_router.cli.proxyctl import Running, _warn_other_project

    here, there = tmp_path / "here", tmp_path / "there"
    for folder in (here, there):
        folder.mkdir()
        (folder / ".intelligent-model-router.json").write_text("{}", encoding="utf-8")
    url = "http://127.0.0.1:4747"

    def warning(project, cwd):
        ctx = Ctx(env=env, out=io.StringIO(), err=io.StringIO(), inp=io.StringIO(), keys=False, cwd=cwd)
        _warn_other_project(ctx, Running(url, 1, None, None, project))
        return ctx.err.getvalue()

    theirs = str(there / ".intelligent-model-router.json")
    assert "imr proxy restart" in warning(theirs, here) and theirs in warning(theirs, here)
    assert warning(theirs, there) == ""
    assert warning(None, tmp_path) == ""  # neither has a project file
    assert "no project's settings" in warning(None, here)
    assert warning("?", here) == ""  # an older proxy does not say


def test_two_proxies_started_at_once_share_the_one_that_won(env, tmp_path, monkeypatch):
    from intelligent_model_router.cli import proxyctl

    class Lost:  # this proxy found the port taken and stopped
        pid = 99999

        def poll(self):
            return 1

    won = proxyctl.Running("http://127.0.0.1:4747", 12345, None, None, None)
    answers = iter([None, won])
    monkeypatch.setattr(proxyctl, "health", lambda port, timeout=1.0: next(answers))
    monkeypatch.setattr(proxyctl.subprocess, "Popen", lambda *a, **k: Lost())
    ctx = Ctx(env=env, out=io.StringIO(), err=io.StringIO(), inp=io.StringIO(), keys=False, cwd=tmp_path)
    assert proxyctl.start_proxy(ctx, port=4747, quiet=True) is won


def test_run_dry_run_prints_the_claude_command(env):
    fake_claude(env)
    r = imr(env, "run", "--dry-run", "fix the typo")
    assert r.code == 0
    line = r.out.strip()
    assert line.endswith("'fix the typo'") and "--model" in line


def test_commands_to_type_are_quoted_for_the_shell_here():
    from intelligent_model_router.cli.output import command_line

    argv = ["claude", "--marketplace", r"C:\Users\me\My Repo", "it's"]
    assert command_line(argv, windows=False) == "claude --marketplace 'C:\\Users\\me\\My Repo' 'it'\"'\"'s'"
    assert command_line(argv, windows=True) == 'claude --marketplace "C:\\Users\\me\\My Repo" it\'s'
    plain = ["claude", "--marketplace", r"C:\Users\me\checkout"]
    assert command_line(plain, windows=True) == r"claude --marketplace C:\Users\me\checkout"


@posix_only
def test_run_with_a_command_template_passes_the_model(env, work):
    script = Path(env["PATH"]) / "tool"
    script.write_text('#!/bin/sh\necho "model=$2 prompt=$4"\n', encoding="utf-8")
    script.chmod(0o755)
    imr(env, "config", "set", "command", f"{script} --model {{model}} --message {{prompt}}")
    imr(env, "config", "set", "target", "command")
    r = imr(env, "run", "--dry-run", "add a test", cwd=work)
    assert r.code == 0 and "add a test" in r.out
    missing = {**env, "IMR_COMMAND": "no-such-tool-xyz --model {model} {prompt}"}
    r = imr(missing, "run", "hi", cwd=work)
    assert r.code == FAILED and "was not found" in r.err


def test_claude_without_claude_installed_says_how_to_get_it(env):
    r = imr(env, "claude")
    assert r.code == FAILED and "not installed" in r.err


def test_claude_subcommands_pass_straight_through(env, tmp_path):
    """Claude Code's own subcommands, its version and its help never talk to a model: no proxy starts."""
    marker = tmp_path / "args.txt"
    fake_claude(env, f'echo "$@" > "{marker}"')
    for argv in (["--version"], ["-v"], ["--help"], ["-h"], ["mcp", "list"], ["update"]):
        r = imr({**env, "IMR_NO_EXEC": "1"}, "claude", *argv)
        assert r.code == 0, (argv, r.err)
        assert marker.read_text(encoding="utf-8").split() == argv
    with socket.socket() as s:
        assert s.connect_ex(("127.0.0.1", int(env["IMR_PORT"]))) != 0, "a proxy was started"


def test_launcher_mode_gives_claude_the_routed_model(env, tmp_path):
    marker = tmp_path / "args.txt"
    fake_claude(env, f'echo "$@" > "{marker}"')
    launcher = {**env, "IMR_NO_EXEC": "1", "IMR_MODE": "launcher"}
    assert imr(launcher, "claude", "-p", "fix the typo").code == 0
    args = marker.read_text(encoding="utf-8").split()
    assert args[0] == "--model" and args[1].startswith("claude-")
    assert args[2:] == ["-p", "fix", "the", "typo"]
    assert imr(launcher, "claude", "--model", "x", "-p", "hi").code == 0
    assert marker.read_text(encoding="utf-8").split()[:2] == ["--model", "x"]  # not routed again


# ---------------------------------------------------------------------------------- openai


def openai_settings(env) -> dict:
    from intelligent_model_router.config import user_config_path

    return json.loads(user_config_path(env).read_text(encoding="utf-8"))["proxy"]["openai"]


def test_openai_works_with_the_shipped_models(env):
    r = imr(env, "openai")
    assert r.code == 0
    assert "/openai/v1" in r.out and "gpt-6-luna" in r.out and "gpt-6.3-astra" in r.out
    shown = imr(env, "openai", "show", "--json").json()
    assert shown["model"] == "imr" and shown["running"] is False and shown["shipped"] is True
    assert list(shown["models"]) == ["haiku", "sonnet", "opus", "fable"] and shown["unmapped"] == {}
    assert shown["base_url"] == f"http://127.0.0.1:{env['IMR_PORT']}/openai/v1"
    assert shown["upstream"] == "https://api.openai.com/v1"


def test_openai_behind_a_gateway_needs_its_own_model_names(env):
    """imr's choice of models is for OpenAI itself; a gateway names models its own way."""
    imr(env, "openai", "upstream", "https://gateway.example/v1")
    shown = imr(env, "openai", "show", "--json").json()
    assert shown["models"] == {} and shown["shipped"] is False
    r = imr(env, "openai")
    assert "imr openai models haiku=" in r.out and "refused" in r.out


def test_openai_models_names_each_level_and_shows_who_answers_the_rest(env):
    imr(env, "openai", "upstream", "https://gateway.example/v1")
    r = imr(env, "openai", "models", "haiku=small", "sonnet=mid", "opus=big", "--effort", "opus=high")
    assert r.code == 0, r.err
    assert "opus: big, reasoning effort high" in r.out
    assert openai_settings(env)["models"] == {
        "haiku": "small",
        "sonnet": "mid",
        "opus": {"id": "big", "reasoning_effort": "high"},
    }
    shown = imr(env, "openai", "show", "--json").json()
    assert shown["unmapped"] == {"fable": "opus"} and shown["default"] == "sonnet"
    assert shown["models"]["opus"] == {"id": "big", "reasoning_effort": "high"}
    text = imr(env, "openai").out
    assert "big" in text and "effort high" in text and "no model: opus answers" in text


def test_changing_one_openai_model_keeps_the_shipped_others(env):
    r = imr(env, "openai", "models", "opus=gpt-6.3-astra", "--effort", "opus=high")
    assert r.code == 0, r.err
    assert openai_settings(env)["models"] == {
        "haiku": "gpt-6-luna",
        "sonnet": "gpt-6.1-terra",
        "opus": {"id": "gpt-6.3-astra", "reasoning_effort": "high"},
        "fable": "gpt-6.3-astra",
    }
    assert imr(env, "openai", "show", "--json").json()["shipped"] is False
    assert imr(env, "openai", "models", "--reset").code == 0
    assert imr(env, "openai", "show", "--json").json()["shipped"] is True


def test_openai_models_keeps_an_effort_across_a_new_id_until_told(env):
    imr(env, "openai", "models", "opus=gpt-6.2-sol", "--effort", "opus=high")
    assert imr(env, "openai", "models", "opus=o3").code == 0
    assert openai_settings(env)["models"]["opus"] == {"id": "o3", "reasoning_effort": "high"}
    imr(env, "openai", "models", "--effort", "opus=none")
    assert openai_settings(env)["models"]["opus"] == {"id": "o3", "reasoning_effort": None}
    imr(env, "openai", "models", "--effort", "opus=keep")
    assert openai_settings(env)["models"]["opus"] == "o3"
    r = imr(env, "openai", "models", "opus=")
    assert r.code == 0 and "opus: no model" in r.out
    assert "opus" not in openai_settings(env)["models"]


@pytest.mark.parametrize(
    ("argv", "says"),
    [
        (["sonet=gpt-5"], "did you mean sonnet"),
        (["gpt-5=sonnet"], "the other way round: sonnet=gpt-5"),
        (["sonnet"], "is not NAME=ID"),
        (["sonnet=imr"], "send the proxy to itself"),
        (["--effort", "opus="], "give a level"),
    ],
)
def test_openai_models_refuses_what_cannot_work(env, argv, says):
    r = imr(env, "openai", "models", *argv)
    assert r.code == USAGE
    assert says in r.err


def test_openai_effort_needs_a_model_to_go_with(env):
    imr(env, "openai", "upstream", "https://gateway.example/v1")
    r = imr(env, "openai", "models", "--effort", "fable=high")
    assert r.code == USAGE and "fable has no model" in r.err


def test_openai_models_warns_about_a_claude_id(env):
    r = imr(env, "openai", "models", "opus=claude-opus-5-5")
    assert r.code == 0 and "is a Claude model id" in r.err


def test_openai_upstream_is_set_checked_and_reset(env):
    r = imr(env, "openai", "upstream", "http://localhost:11434/")
    assert r.code == 0 and "version path" in r.err
    assert openai_settings(env)["upstream"] == "http://localhost:11434"
    assert imr(env, "openai", "upstream", "ftp://example.com").code == USAGE
    assert imr(env, "openai", "upstream").code == USAGE  # neither an address nor --reset
    r = imr(env, "openai", "upstream", "--reset")
    assert r.code == 0 and "https://api.openai.com/v1" in r.out
    assert "upstream" not in openai_settings(env)


def test_openai_run_needs_model_ids_first(env):
    imr(env, "openai", "upstream", "https://gateway.example/v1")
    r = imr(env, "openai", "run", "tool")
    assert r.code == USAGE and "imr openai models" in r.err
    assert imr(env, "openai", "run").code == USAGE


def test_openai_run_refuses_a_tool_already_pointed_elsewhere(env):
    imr(env, "openai", "models", "sonnet=gpt-5")
    elsewhere = {**env, "OPENAI_BASE_URL": "https://gateway.example/v1"}
    r = imr(elsewhere, "openai", "run", "tool")
    assert r.code == USAGE and "imr openai upstream https://gateway.example/v1" in r.err


@posix_only
def test_openai_run_and_env_point_tools_at_the_proxy(env, tmp_path):
    env = {**env, "PATH": os.pathsep.join([env["PATH"], os.environ.get("PATH", "")]), "IMR_NO_EXEC": "1"}
    marker = tmp_path / "seen.txt"
    tool = Path(env["PATH"].split(os.pathsep)[0]) / "tool"
    tool.write_text(
        f'#!/bin/sh\necho "$OPENAI_BASE_URL $OPENAI_API_BASE $1" > "{marker}"\n', encoding="utf-8"
    )
    tool.chmod(0o755)
    imr(env, "openai", "models", "sonnet=gpt-5")
    try:
        r = imr({**env, "OPENAI_API_KEY": "sk-test-not-real"}, "openai", "run", "--", "tool", "--model")
        assert r.code == 0, r.err
        url = f"http://127.0.0.1:{env['IMR_PORT']}/openai/v1"
        assert marker.read_text(encoding="utf-8").split() == [url, url, "--model"]
        assert "OPENAI_API_KEY is not set" in imr(env, "openai", "env").err
        lines = imr(env, "openai", "env").out.splitlines()
        assert lines == [f"export OPENAI_BASE_URL={url}", f"export OPENAI_API_BASE={url}"]
        fish = imr({**env, "SHELL": "/usr/bin/fish"}, "openai", "env").out.splitlines()
        assert fish[0] == f"set -gx OPENAI_BASE_URL {url}"
        shown = imr(env, "openai", "show", "--json").json()
        assert shown["running"] is True and shown["running_upstream"] == "https://api.openai.com/v1"
        checks = imr(env, "doctor", "--json").json()
        openai = [c for c in checks if c["name"] == "openai"]
        assert openai[0]["state"] == "ok" and "sonnet gpt-5" in openai[0]["detail"]
        assert len(openai) == 1
    finally:
        imr(env, "proxy", "stop")


def test_doctor_shows_the_models_of_the_other_companies(env):
    checks = {c["name"]: c for c in imr(env, "doctor", "--json").json()}
    assert checks["openai"]["state"] == "ok" and "opus gpt-6.2-sol" in checks["openai"]["detail"]
    assert checks["gemini"]["state"] == "ok" and "opus gemini-4-neon" in checks["gemini"]["detail"]
    imr(env, "openai", "upstream", "https://gateway.example/v1")
    openai = next(c for c in imr(env, "doctor", "--json").json() if c["name"] == "openai")
    assert openai["state"] == "warn" and "imr openai models" in openai["fix"]


# ---------------------------------------------------------------------------------- serve


@pytest.fixture
def served(env):
    from intelligent_model_router.cli.serve import build
    from intelligent_model_router.config import load_config
    from intelligent_model_router.router import Router

    router = Router(config=load_config(env=env), env=env, fail_open=True)
    server = build(router, 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()


def ask(server, method: str, path: str, body=None, headers=None) -> tuple[int, dict]:
    conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=10)
    raw = body if isinstance(body, bytes) else json.dumps(body).encode() if body is not None else None
    conn.request(method, path, body=raw, headers={"Content-Type": "application/json", **(headers or {})})
    reply = conn.getresponse()
    data = json.loads(reply.read())
    conn.close()
    return reply.status, data


def test_serve_routes_and_scores(served):
    status, data = ask(served, "GET", "/health")
    assert status == 200 and data["service"] == "imr-serve"
    status, data = ask(served, "POST", "/route", {"prompt": "fix the typo", "pin": "opus"})
    assert status == 200 and data["model"] == "opus"
    status, data = ask(served, "POST", "/score", {"prompt": "write a compiler"})
    assert status == 200 and 0 <= data["complexity"] <= 1


def test_serve_refuses_web_pages_and_other_hosts(served):
    assert ask(served, "GET", "/health", headers={"Origin": "https://evil.example"})[0] == 403
    assert ask(served, "POST", "/route", {"prompt": "x"}, headers={"Host": "evil.example"})[0] == 403


@pytest.mark.parametrize(
    ("body", "status"),
    [
        (b"not json", 400),
        ({"prompt": ""}, 400),
        ({"prompt": "x", "context_tokens": -1}, 400),
        ({"prompt": "x", "pin": 3}, 400),
        ({}, 400),
    ],
)
def test_serve_rejects_bad_requests(served, body, status):
    assert ask(served, "POST", "/route", body)[0] == status


def test_serve_unknown_path_is_404(served):
    assert ask(served, "POST", "/nope", {"prompt": "x"})[0] == 404


# ---------------------------------------------------------------------------------- settings page


def test_settings_page_on_a_port_in_use_is_a_clear_error(env):
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        r = imr(env, "settings", "--no-open", "--port", str(busy.getsockname()[1]))
    assert r.code == PROXY
    assert "cannot listen on 127.0.0.1" in r.err and "--port" in r.err


def test_settings_page_serves_until_closed_from_the_page(env, work, monkeypatch):
    from intelligent_model_router.cli import page
    from intelligent_model_router.ui import server as ui_server

    started: list = []
    real_init = ui_server.Server.__init__

    def remember(self, *a, **k):
        real_init(self, *a, **k)
        started.append(self)

    monkeypatch.setattr(ui_server.Server, "__init__", remember)
    opened: list[str] = []
    folders: list[Path] = []
    monkeypatch.setattr(
        page, "_open", lambda url, folder: opened.append(url) or folders.append(folder) or True
    )
    result: list[Run] = []
    thread = threading.Thread(target=lambda: result.append(imr(env, "settings", "--project", cwd=work)))
    thread.start()
    for _ in range(200):
        if started and opened:
            break
        threading.Event().wait(0.02)
    srv = started[0]
    assert opened == [srv.url + "?scope=project"]
    conn = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=10)
    conn.request("POST", f"/{srv.token}/api/quit", body=b"{}", headers={"Content-Type": "application/json"})
    assert conn.getresponse().status == 200
    conn.close()
    thread.join(timeout=10)
    assert not thread.is_alive()
    r = result[0]
    assert r.code == 0 and srv.url in r.out and "Settings page closed." in r.out
    assert not folders[0].exists()  # the launch file goes with the page


def test_the_browser_is_handed_a_private_file_not_the_token(tmp_path, monkeypatch):
    import webbrowser

    from intelligent_model_router.cli import page

    handed: list[str] = []
    monkeypatch.setattr(webbrowser, "open", lambda target, new=0: handed.append(target) or True)
    url = "http://127.0.0.1:4711/s3cret-token/?scope=project"
    assert page._open(url, tmp_path)
    assert handed[0].startswith("file://") and "s3cret-token" not in handed[0]
    launch = tmp_path / "open-settings.html"
    if os.name == "posix":
        assert stat.S_IMODE(launch.stat().st_mode) == 0o600
    assert 'content="0;url=http://127.0.0.1:4711/s3cret-token/?scope=project"' in launch.read_text()


def test_settings_page_opens_even_when_your_settings_are_broken(env, monkeypatch):
    from intelligent_model_router.cli import page
    from intelligent_model_router.ui import server as ui_server

    Path(env["IMR_CONFIG_HOME"]).mkdir(parents=True)
    (Path(env["IMR_CONFIG_HOME"]) / "config.json").write_text("{ broken")
    monkeypatch.setattr(ui_server.Server, "serve_forever", lambda self: self.stopped.set())
    monkeypatch.setattr(page, "_open", lambda url, folder: True)
    r = imr(env, "settings")
    assert r.code == 0 and "your settings have problems" in r.err


# ---------------------------------------------------------------------------------- setup


def claude_settings(env) -> Path:
    return Path(env["CLAUDE_CONFIG_DIR"]) / "settings.json"


def test_setup_unattended_saves_the_profile_and_adds_nothing_unasked(env):
    r = imr(env, "setup", "--yes", "--profile", "save-money")
    assert r.code == 0, r.err
    assert "Ready." in r.out and "A test on five prompts" in r.out
    saved = json.loads((Path(env["IMR_CONFIG_HOME"]) / "config.json").read_text(encoding="utf-8"))
    assert saved["profile"] == "save-money" and saved["mode"] == "proxy"
    assert not claude_settings(env).exists()
    assert not (Path(env["HOME"]) / ".zshrc").exists()


def test_setup_shows_the_five_prompts_at_once_from_stored_scores(env, monkeypatch):
    # The pinned model's scores are stored with the samples: setup never loads the model to show them,
    # so the screen never sits still looking as if it waits for you to type.
    def no_model(*a, **k):
        raise AssertionError("setup loaded the model")

    monkeypatch.setattr("intelligent_model_router.router.load_engine", no_model)
    r = imr(env, "setup", "--yes", "--profile", "balanced", "--no-download")
    assert r.code == 0, r.err
    rows = r.out.split("A test on five prompts", 1)[1].splitlines()[1:6]
    assert [row.split()[0] for row in rows] == ["haiku", "sonnet", "sonnet", "opus", "fable"]
    assert rows[0].split()[1:3] == ["trivial", "0.05"]


def test_the_sample_prompts_cover_every_model_of_the_default_profile():
    from intelligent_model_router.cli.setup import SAMPLE_SCORES, SAMPLES
    from intelligent_model_router.engine.source import DEFAULT_REVISION
    from intelligent_model_router.router import Router

    assert set(SAMPLE_SCORES) == {DEFAULT_REVISION}
    assert list(SAMPLE_SCORES[DEFAULT_REVISION]) == list(SAMPLES)
    routes = Router({"profile": "balanced"}, engine=_stored_engine()).route_many(list(SAMPLES))
    assert {r.model for r in routes} == {"haiku", "sonnet", "opus", "fable"}


def _stored_engine():
    from intelligent_model_router.cli.setup import SAMPLE_SCORES, StoredScores
    from intelligent_model_router.engine.source import DEFAULT_REVISION

    return StoredScores(SAMPLE_SCORES[DEFAULT_REVISION])


def test_setup_scores_a_model_of_your_own_live(env, tmp_path):
    # A model folder of your own has no stored scores: the prompts are scored by it (here the stand-in).
    imr(env, "config", "set", "model_source.path", str(tmp_path))
    r = imr(env, "setup", "--yes", "--no-statusline", "--no-alias")
    assert r.code == 0, r.err
    assert "A test on five prompts" in r.out


def test_setup_refuses_to_ask_without_a_terminal(env):
    closed = io.StringIO()
    closed.close()
    r = imr(env, "setup", stdin=closed)
    assert r.code == USAGE and "--yes" in r.err


def test_setup_with_piped_answers(env):
    # scorer 1 (local), profile 3 (save money), mode 2 (shadow), status line yes, sessions 2 (every one)
    r = imr(env, "setup", inp="1\n3\n2\ny\n2\n")
    assert r.code == 0, r.err
    saved = json.loads((Path(env["IMR_CONFIG_HOME"]) / "config.json").read_text(encoding="utf-8"))
    assert saved["profile"] == "save-money" and saved["mode"] == "shadow" and saved["scorer"] == "local"
    assert "imr report" in r.out  # shadow mode's next steps
    assert is_our_status_line(json.loads(claude_settings(env).read_text(encoding="utf-8"))["statusLine"])
    rc = (Path(env["HOME"]) / ".zshrc").read_text(encoding="utf-8")
    assert MARK_BEGIN in rc and MARK_END in rc and 'claude"' in rc


KEY = "sk-test-not-a-real-key-123"


def test_setup_with_jev_saves_the_key_privately_and_never_shows_it(env):
    # scorer 2 (jev), the key, profile 2, mode 1, status line no, sessions 1
    r = imr(env, "setup", inp=f"2\n{KEY}\n2\n1\nn\n1\n")
    assert r.code == 0, r.err
    assert KEY not in r.out and KEY not in r.err
    assert "console.typesafe.ai" in r.out and "readable by you alone" in r.out
    config_home = Path(env["IMR_CONFIG_HOME"])
    assert json.loads((config_home / "config.json").read_text(encoding="utf-8"))["scorer"] == "jev"
    keys = config_home / "keys.env"
    assert f"TYPESAFE_API_KEY={KEY}" in keys.read_text(encoding="utf-8")
    if os.name != "nt":
        assert stat.S_IMODE(keys.stat().st_mode) == 0o600
    assert (
        "Downloading" not in r.out and "840 MB" not in r.out.split("What should score")[-1].split("\n", 6)[-1]
    )
    # run again: the key is found, not asked for
    r = imr(env, "setup", inp="2\n2\n1\nn\n1\n")
    assert r.code == 0, r.err
    assert "Using your TypeSafe API key from" in r.out


def test_setup_can_skip_the_key(env):
    r = imr(env, "setup", inp="3\n\n2\n1\nn\n1\n")
    assert r.code == 0, r.err
    assert "Skipped" in r.out and "OPENAI_API_KEY" in r.out
    assert not (Path(env["IMR_CONFIG_HOME"]) / "keys.env").exists()


def test_setup_yes_with_a_scorer_and_no_key_warns(env):
    r = imr(env, "setup", "--yes", "--scorer", "decisions", "--no-statusline", "--no-alias")
    assert r.code == 0, r.err
    assert "no OpenAI API key" in r.err and "platform.openai.com" in r.err
    saved = json.loads((Path(env["IMR_CONFIG_HOME"]) / "config.json").read_text(encoding="utf-8"))
    assert saved["scorer"] == "decisions"
    r = imr({**env, "OPENAI_API_KEY": KEY}, "setup", "--yes", "--scorer", "decisions", "--no-alias")
    assert "from $OPENAI_API_KEY" in r.out and KEY not in r.out


def test_setup_for_a_project_keeps_the_scorer_yours(env, tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    r = imr(env, "setup", "--yes", "--project", "--scorer", "jev", "--no-statusline", "--no-alias", cwd=work)
    assert r.code == 0, r.err
    user = json.loads((Path(env["IMR_CONFIG_HOME"]) / "config.json").read_text(encoding="utf-8"))
    assert user["scorer"] == "jev"
    project = next(work.rglob("*.json"))
    assert "scorer" not in json.loads(project.read_text(encoding="utf-8"))


def test_setup_only_imr_claude_takes_the_alias_out(env):
    rc = Path(env["HOME"]) / ".zshrc"
    rc.write_text("export A=1\n", encoding="utf-8")
    assert imr(env, "setup", "--yes", "--no-statusline", "--alias").code == 0
    assert MARK_BEGIN in rc.read_text(encoding="utf-8")
    assert imr(env, "setup", "--yes", "--no-statusline").code == 0  # --yes alone leaves it
    assert MARK_BEGIN in rc.read_text(encoding="utf-8")
    r = imr(env, "setup", inp="1\n2\n1\nn\n1\n")
    assert r.code == 0, r.err
    assert rc.read_text(encoding="utf-8") == "export A=1\n" and "took the `claude` alias out" in r.out


def test_doctor_checks_the_key_of_an_api_scorer(env):
    imr(env, "config", "set", "scorer", "jev")
    r = imr(env, "doctor")
    assert "no API key" in r.out and "TYPESAFE_API_KEY" in r.out
    r = imr({**env, "TYPESAFE_API_KEY": KEY}, "doctor")
    assert "key from $TYPESAFE_API_KEY" in r.out and KEY not in r.out


def test_setup_runs_out_of_answers_cleanly(env):
    r = imr(env, "setup", inp="1\n3\n")
    assert r.code == USAGE and "input ended" in r.err


def test_setup_asks_before_clearing_your_own_tiers(env):
    imr(env, "tiers", "set", "haiku 30%, sonnet 50%, opus 20%")
    r = imr(env, "setup", "--profile", "best-quality", "--mode", "proxy", inp="1\nn\nn\n1\n")
    assert r.code == 0, r.err
    assert "Kept" in r.out
    saved = json.loads((Path(env["IMR_CONFIG_HOME"]) / "config.json").read_text(encoding="utf-8"))
    assert "tiers" in saved
    r = imr(env, "setup", "--yes", "--profile", "best-quality", "--no-statusline", "--no-alias")
    assert "will be cleared" in r.out
    saved = json.loads((Path(env["IMR_CONFIG_HOME"]) / "config.json").read_text(encoding="utf-8"))
    assert "tiers" not in saved and saved["profile"] == "best-quality"


def test_setup_custom_checks_tiers_and_saves_them(env):
    # scorer 1, profile 2, mode 1, bad tiers then good ones, security floor 1 (none), default 1, log no,
    # status line no, sessions 1 (only imr claude)
    answers = "1\n2\n1\nhaiku 10%\nhaiku 40%, sonnet 40%, opus 20%\n1\n1\nn\nn\n1\n"
    r = imr(env, "setup", "--custom", inp=answers)
    assert r.code == 0, r.err
    saved = json.loads((Path(env["IMR_CONFIG_HOME"]) / "config.json").read_text(encoding="utf-8"))
    assert [t["model"] for t in saved["tiers"]] == ["haiku", "sonnet", "opus"]


def test_setup_leaves_your_own_status_line_unless_asked(env):
    path = claude_settings(env)
    path.parent.mkdir(parents=True)
    mine = {"statusLine": {"type": "command", "command": "~/bin/my-status"}, "theme": "dark"}
    path.write_text(json.dumps(mine), encoding="utf-8")
    r = imr(env, "setup", "--yes", "--no-alias")
    assert r.code == 0
    assert json.loads(path.read_text(encoding="utf-8")) == mine
    assert "your own status line" in r.out and "--statusline" in r.out


def test_setup_wraps_your_own_status_line_and_uninstall_puts_it_back(env):
    path = claude_settings(env)
    path.parent.mkdir(parents=True)
    mine = {
        "statusLine": {"type": "command", "command": "bash ~/.claude/my status.sh", "padding": 2},
        "theme": "dark",
    }
    path.write_text(json.dumps(mine), encoding="utf-8")
    r = imr(env, "setup", "--yes", "--statusline", "--no-alias")
    assert r.code == 0, r.err
    line = json.loads(path.read_text(encoding="utf-8"))["statusLine"]
    assert is_our_status_line(line) and wrapped_status_line(line) == "bash ~/.claude/my status.sh"
    assert line["padding"] == 2
    assert imr(env, "setup", "--yes", "--statusline", "--no-alias").code == 0  # never wrapped twice
    assert json.loads(path.read_text(encoding="utf-8"))["statusLine"] == line

    assert imr(env, "uninstall-hooks").code == 0
    assert json.loads(path.read_text(encoding="utf-8")) == mine


def test_setup_asks_before_wrapping_your_own_status_line(env):
    path = claude_settings(env)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"statusLine": {"type": "command", "command": "my-status"}}), encoding="utf-8")
    # scorer 1, profile 2, mode 1, wrap the status line: yes, sessions 1 (only imr claude)
    r = imr(env, "setup", inp="1\n2\n1\ny\n1\n")
    assert r.code == 0, r.err
    assert "asks for, not the one" in r.out
    assert wrapped_status_line(json.loads(path.read_text(encoding="utf-8"))["statusLine"]) == "my-status"


def test_setup_keeps_other_claude_settings_and_a_backup(env):
    path = claude_settings(env)
    path.parent.mkdir(parents=True)
    path.write_text('{"theme": "dark"}', encoding="utf-8")
    assert imr(env, "setup", "--yes", "--statusline", "--no-alias").code == 0
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["theme"] == "dark" and is_our_status_line(data["statusLine"])
    assert json.loads(path.with_name("settings.json.before-imr").read_text(encoding="utf-8")) == {
        "theme": "dark"
    }


def test_is_our_status_line():
    assert is_our_status_line({"command": "/usr/local/bin/imr statusline"})
    assert is_our_status_line({"command": "'/a b/python' -m intelligent_model_router.cli statusline"})
    assert not is_our_status_line({"command": "~/bin/other statusline"})
    assert not is_our_status_line({"command": "imr status"})
    assert not is_our_status_line("imr statusline")
    assert not is_our_status_line(None)
    wrapped = {"command": "/usr/local/bin/imr statusline --wrap 'bash ~/s.sh'"}
    assert is_our_status_line(wrapped) and wrapped_status_line(wrapped) == "bash ~/s.sh"
    assert wrapped_status_line({"command": "/usr/local/bin/imr statusline"}) is None
    assert not is_our_status_line({"command": "~/bin/my-status --wrap 'imr statusline'"})
    assert not is_our_status_line({"command": "imr statusline --wrap 'unclosed"})


def test_rc_file_per_shell(tmp_path):
    home = str(tmp_path)

    def rc_path(env) -> Path:
        found = rc_file(env)
        assert found is not None
        return found[0]

    assert rc_path({"HOME": home, "SHELL": "/bin/zsh"}) == tmp_path / ".zshrc"
    assert (
        rc_path({"HOME": home, "SHELL": "/bin/zsh", "ZDOTDIR": str(tmp_path / "z")}) == tmp_path / "z/.zshrc"
    )
    assert rc_path({"HOME": home, "SHELL": "/usr/bin/fish"}) == tmp_path / ".config/fish/config.fish"
    bash = rc_path({"HOME": home, "SHELL": "/bin/bash"})
    assert bash.name == (".bash_profile" if sys.platform == "darwin" else ".bashrc")
    assert rc_file({"HOME": home, "SHELL": "/bin/tcsh"}) is None


def test_the_alias_is_added_once_and_uninstall_takes_it_and_the_status_line_out(env):
    rc = Path(env["HOME"]) / ".zshrc"
    rc.write_text("export A=1\n", encoding="utf-8")
    assert imr(env, "setup", "--yes", "--statusline", "--alias").code == 0
    assert imr(env, "setup", "--yes", "--statusline", "--alias").code == 0
    assert rc.read_text(encoding="utf-8").count(MARK_BEGIN) == 1
    path = claude_settings(env)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["theme"] = "dark"
    path.write_text(json.dumps(data), encoding="utf-8")

    r = imr(env, "uninstall-hooks")
    assert r.code == 0
    assert rc.read_text(encoding="utf-8") == "export A=1\n"
    assert json.loads(path.read_text(encoding="utf-8")) == {"theme": "dark"}
    assert (Path(env["IMR_CONFIG_HOME"]) / "config.json").exists()  # settings stay
    assert "Nothing to remove" in imr(env, "uninstall-hooks").out


def test_uninstall_leaves_your_own_status_line(env):
    path = claude_settings(env)
    path.parent.mkdir(parents=True)
    mine = {"statusLine": {"type": "command", "command": "~/bin/my-status"}}
    path.write_text(json.dumps(mine), encoding="utf-8")
    assert "Nothing to remove" in imr(env, "uninstall-hooks").out
    assert json.loads(path.read_text(encoding="utf-8")) == mine


# ---------------------------------------------------------------------------------- doctor


def test_doctor_with_the_fake_model_warns_but_passes(env):
    fake_claude(env)
    r = imr(env, "doctor")
    assert r.code == 0, r.out
    assert "IMR_ENGINE=fake" in r.out and "2.0.0" in r.out


def test_doctor_fails_on_bedrock_and_json_lists_every_check(env):
    fake_claude(env)
    bedrock = {**env, "CLAUDE_CODE_USE_BEDROCK": "1"}
    r = imr(bedrock, "doctor")
    assert r.code == FAILED and "✗" in r.out
    checks = imr(bedrock, "doctor", "--json").json()
    names = {c["name"] for c in checks}
    assert {"python", "settings", "model", "claude code", "proxy", "status line", "state folder"} <= names
    assert any(c["state"] == "bad" for c in checks)


def test_report_prices_claude_replies_and_leaves_openai_ones_out(env):
    state = Path(env["IMR_STATE_HOME"])
    state.mkdir(parents=True, exist_ok=True)
    now = "2099-01-01T00:00:00+00:00"
    sizes = {"input_tokens": 1000, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
    records = [
        {"v": 1, "kind": "decision", "id": "a1b2c3d4", "time": now, "model": "haiku", "level": "simple"},
        {
            "v": 1,
            "kind": "usage",
            "decision": "a1b2c3d4",
            "model": "haiku",
            "asked": "opus",
            **sizes,
            "output_tokens": 100,
        },
        {"v": 1, "kind": "decision", "id": "e5f6a7b8", "time": now, "model": "sonnet", "level": "moderate"},
        {
            "v": 1,
            "kind": "usage",
            "decision": "e5f6a7b8",
            "model": "sonnet",
            "asked": "sonnet",
            "api": "openai",
            **sizes,
            "output_tokens": 100,
        },
    ]
    (state / "decisions.jsonl").write_text("".join(json.dumps(r) + "\n" for r in records))
    saving = imr(env, "report", "--json").json()["saving"]
    assert saving["replies"] == 1 and saving["other_api"] == 1
    assert 0 < saving["routed"] < saving["asked"]  # only the Claude reply, priced at haiku against opus
    r = imr(env, "report")
    assert r.code == 0 and "1 reply from GPT or Gemini models is not in the estimate" in r.out
    assert "through the openai proxy, not priced" in imr(env, "why", "e5f6a7b8").out


def test_doctor_says_how_to_download_the_public_model(env, monkeypatch):
    import intelligent_model_router.engine as engine

    monkeypatch.delenv("IMR_ENGINE")
    monkeypatch.setattr(engine, "is_cached", lambda source: None)
    out = imr(env, "doctor").out
    model = out[out.index("model  ") : out.index("claude code")]
    assert "not downloaded yet" in model and "imr download" in model
    assert "private" not in model and "HF_TOKEN" not in model


def test_report_lists_each_level_once(env):
    state = Path(env["IMR_STATE_HOME"])
    state.mkdir(parents=True, exist_ok=True)
    now = "2099-01-01T00:00:00+00:00"
    records = [
        {
            "v": 1,
            "kind": "decision",
            "id": f"d{i}",
            "time": now,
            "model": model,
            "level": level,
            "type": "debugging",
        }
        for i, (model, level) in enumerate([("haiku", "trivial"), ("opus", "expert"), ("opus", "expert")])
    ]
    (state / "decisions.jsonl").write_text("".join(json.dumps(r) + "\n" for r in records))
    r = imr(env, "report")
    assert r.code == 0
    rows = [line.split()[0] for line in r.out.splitlines() if line.split()[:1] in (["trivial"], ["expert"])]
    assert rows == ["trivial", "expert"], r.out


def test_doctor_reports_broken_settings(env):
    config = Path(env["IMR_CONFIG_HOME"]) / "config.json"
    config.parent.mkdir(parents=True)
    config.write_text('{"profile": "nope"}', encoding="utf-8")
    r = imr(env, "doctor", "--json")
    assert r.code == FAILED
    assert next(c for c in r.json() if c["name"] == "settings")["state"] == "bad"


def test_doctor_load_times_the_model(env):
    r = imr(env, "doctor", "--load", "--json")
    load = next(c for c in r.json() if c["name"] == "model load")
    assert load["state"] in ("ok", "warn") and "loaded in" in load["detail"]


def test_doctor_sees_a_busy_port(env):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        busy = {**env, "IMR_PORT": str(s.getsockname()[1])}
        proxy = next(c for c in imr(busy, "doctor", "--json").json() if c["name"] == "proxy")
    assert proxy["state"] == "bad" and "another program" in proxy["detail"]


def test_download_with_the_fake_model_has_nothing_to_do(env):
    r = imr(env, "download")
    assert r.code == 0 and "nothing to download" in r.out
