"""Commands that run Claude Code through the router and control the proxy.

imr claude [ARGS...]     Claude Code, routed (how depends on the `mode` setting)
imr run PROMPT           route one prompt, then launch Claude Code or your `command` with that model
imr on | off             routing on, or every request passed on unchanged
imr pin MODEL | unpin    send every prompt to one model for now, or route again
imr status               is the proxy running, and where did the last prompts go
imr statusline           the line for Claude Code's status bar
imr proxy start|stop|restart|run|status
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from intelligent_model_router.cli.base import FAILED, PROXY, USAGE, CliError, Ctx
from intelligent_model_router.cli.output import command_line, shorten, table

if TYPE_CHECKING:
    from intelligent_model_router.config import LoadedConfig

SERVICE = "imr-proxy"  # what the proxy's health reply names itself; anything else on the port is not ours
START_WAIT = 15.0  # seconds to wait for a started proxy to answer
STOP_WAIT = 5.0
LOG_FILE = "proxy.log"
LOG_MAX = 5 * 1024 * 1024  # proxy.log is moved aside to proxy.log.1 past this size, at each start

# Claude Code's own subcommands: these never talk to a model, so `imr claude` passes them straight on.
CLAUDE_SUBCOMMANDS = {
    "config",
    "doctor",
    "install",
    "mcp",
    "migrate-installer",
    "plugin",
    "setup-token",
    "update",
    "upgrade",
}
# Flags that make Claude Code print something and stop, so `imr claude` passes them on as they are too.
CLAUDE_INFO_FLAGS = {"--version", "-v", "--help", "-h"}


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser(
        "claude",
        help="start Claude Code with routing (any Claude Code options can follow)",
        description="Start Claude Code with every prompt routed. Options after `claude` go to Claude Code.",
    )
    p.add_argument("claude_args", nargs=argparse.REMAINDER, help="passed to Claude Code as they are")
    p.set_defaults(run=claude)

    p = sub.add_parser("run", help="route one prompt, then launch the tool with that model")
    p.add_argument("prompt", nargs="*", help="the prompt; or -f FILE, or pipe it in")
    p.add_argument("-f", "--file", metavar="FILE", help="read the prompt from a file")
    p.add_argument("--dry-run", action="store_true", help="print the command instead of running it")
    p.set_defaults(run=run_command)

    p = sub.add_parser("on", help="route prompts (the default)")
    p.set_defaults(run=turn_on)
    p = sub.add_parser("off", help="pass every request on unchanged, as if the proxy were not there")
    p.set_defaults(run=turn_off)
    p = sub.add_parser("pin", help="send every prompt to one model until `imr unpin`")
    p.add_argument("model", help="haiku, sonnet, opus, fable, or any model id")
    p.set_defaults(run=pin)
    p = sub.add_parser("unpin", help="route prompts again after `imr pin`")
    p.set_defaults(run=unpin)

    p = sub.add_parser("status", help="is the proxy running, and where did the last prompts go")
    p.add_argument("--json", action="store_true", help="as JSON, for scripts")
    p.set_defaults(run=status)

    p = sub.add_parser("statusline", help="the line for Claude Code's status bar (reads its JSON on stdin)")
    p.add_argument(
        "--wrap",
        metavar="COMMAND",
        help="your own status line command: it is run with the model that answered, and imr's line "
        "is added under its output (imr setup --statusline sets this up)",
    )
    p.set_defaults(run=statusline)

    p = sub.add_parser("proxy", help="start, stop or run the local proxy your tools talk to")
    ps = p.add_subparsers(dest="action", metavar="ACTION")
    for name, fn, text in (
        ("start", proxy_start, "start it in the background (does nothing if it is running)"),
        ("restart", proxy_restart, "stop it and start it again, say after changing proxy settings"),
        ("run", proxy_run, "run it in this terminal until Ctrl+C, saying where each prompt goes"),
    ):
        q = ps.add_parser(name, help=text)
        q.add_argument("--port", type=int, help="the port on 127.0.0.1 (default: proxy.port, 4747)")
        q.add_argument("--upstream", help="where requests go on to (default: proxy.upstream)")
        q.set_defaults(run=fn)
    q = ps.add_parser("stop", help="stop it")
    q.set_defaults(run=proxy_stop)
    q = ps.add_parser("status", help="the same as imr status")
    q.add_argument("--json", action="store_true", help="as JSON, for scripts")
    q.set_defaults(run=status)
    p.set_defaults(run=status, json=False)


# ------------------------------------------------------------------------------- finding the proxy


@dataclass(frozen=True)
class Running:
    url: str
    pid: int | None
    upstream: str | None
    openai_upstream: str | None = None
    project: str | None = None  # the project settings file the proxy reads ("?" from an older proxy)
    # None from a proxy of an imr that did not have these routes yet
    chatgpt_upstream: str | None = None
    gemini_upstream: str | None = None


def health(port: int, timeout: float = 1.0) -> Running | None:
    """Our proxy on `port`, or None if nothing answers or what answers is not the imr proxy."""
    url = f"http://127.0.0.1:{port}"
    try:
        with urllib.request.urlopen(f"{url}/_imr/health", timeout=timeout) as reply:  # noqa: S310
            data = json.loads(reply.read(65536))
    except (urllib.error.URLError, OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("service") != SERVICE:
        return None
    pid = data.get("pid")
    project = data.get("project", "?")
    return Running(
        url,
        pid if isinstance(pid, int) else None,
        data.get("upstream"),
        data.get("openai_upstream"),
        project if isinstance(project, str) or project is None else "?",
        chatgpt_upstream=data.get("chatgpt_upstream"),
        gemini_upstream=data.get("gemini_upstream"),
    )


def _port(ctx: Ctx, given: int | None = None) -> int:
    if given is not None:
        return given
    from intelligent_model_router.config import ConfigError

    try:
        return int(ctx.config()["proxy"]["port"])
    except ConfigError:
        from intelligent_model_router.config import defaults

        return int(ctx.env.get("IMR_PORT") or defaults()["proxy"]["port"])


def alive(pid: int) -> bool:
    """Whether a process is running. Never signals it (on Windows os.kill would end it)."""
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
            return code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        if os.waitpid(pid, os.WNOHANG)[0] == pid:
            return False  # our own child, ended: reaped now, or it would look alive as a zombie
    except ChildProcessError:
        pass  # not our child: the usual case
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _status_file(ctx: Ctx) -> dict | None:
    from intelligent_model_router.proxy.state import read_status, status_path

    data = read_status(status_path(ctx.env))
    if data and data.get("running") and isinstance(data.get("pid"), int) and not alive(data["pid"]):
        data["running"] = False  # it crashed or was killed without writing that it stopped
    return data


# ------------------------------------------------------------------------------- on, off, pin


def _control(ctx: Ctx):
    from intelligent_model_router.proxy.state import control_path, read_control

    path = control_path(ctx.env)
    return path, read_control(path)


def _set_control(ctx: Ctx, **change: Any) -> None:
    from dataclasses import replace

    from intelligent_model_router.proxy.state import write_control

    path, control = _control(ctx)
    write_control(path, replace(control, **change))


def _running_note(ctx: Ctx) -> None:
    data = _status_file(ctx)
    if not (data and data.get("running")):
        ctx.note(
            ctx.estyle.dim(
                "The proxy is not running; this applies when a tool starts it (imr claude, imr codex, …)."
            )
        )


def turn_on(ctx: Ctx, args: argparse.Namespace) -> int:
    _set_control(ctx, enabled=True)
    _, control = _control(ctx)
    ctx.say("Routing is on." + (f" Every prompt goes to {control.pin} (pinned)." if control.pin else ""))
    _running_note(ctx)
    return 0


def turn_off(ctx: Ctx, args: argparse.Namespace) -> int:
    _set_control(ctx, enabled=False)
    ctx.say(
        "Routing is off: Claude Code's requests are passed on unchanged, and other tools get your default "
        "level for every prompt. Turn it back on with: imr on"
    )
    return 0


def pin(ctx: Ctx, args: argparse.Namespace) -> int:
    from intelligent_model_router.config import ConfigError, model_table

    name = args.model
    try:
        table_ = model_table(ctx.config().data)
    except ConfigError:
        table_ = model_table({})
    if name not in table_ and not table_.get(name).known:
        import difflib

        close = difflib.get_close_matches(name, table_.names(), n=1)
        if close or not name.startswith("claude-"):
            hint = f"did you mean {close[0]}? " if close else ""
            raise CliError(
                f"no model named '{name}'", USAGE, hint=hint + "models: " + ", ".join(table_.names())
            )
        ctx.warn(f"'{name}' is not in the model list; it is sent to the API as it is")
    _set_control(ctx, pin=name)
    _, control = _control(ctx)
    ctx.say(f"Pinned: every prompt goes to {name} until: imr unpin")
    if not control.enabled:
        ctx.warn("routing is off (imr off), so the pin does nothing until: imr on")
    _running_note(ctx)
    return 0


def unpin(ctx: Ctx, args: argparse.Namespace) -> int:
    _, control = _control(ctx)
    _set_control(ctx, pin=None)
    ctx.say(f"Unpinned {control.pin}; prompts are routed again." if control.pin else "Nothing was pinned.")
    return 0


# ------------------------------------------------------------------------------- status


def status(ctx: Ctx, args: argparse.Namespace) -> int:
    """Exit 0 when the proxy is running, 5 when it is not, so a script can test it."""
    port = _port(ctx)
    live = health(port)
    data = _status_file(ctx) or {}
    _, control = _control(ctx)
    if live is not None:
        try:
            with urllib.request.urlopen(f"{live.url}/_imr/status", timeout=2) as reply:  # noqa: S310
                data = json.loads(reply.read(4_000_000))
        except (urllib.error.URLError, OSError, ValueError):
            pass
    if args.json:
        out = {"running": live is not None, "port": port, "enabled": control.enabled, "pin": control.pin}
        out.update({k: v for k, v in data.items() if k not in ("running", "sessions")})
        if live is not None:
            out["pid"] = live.pid
        ctx.say(json.dumps(out, ensure_ascii=False))
        return 0 if live else PROXY

    s = ctx.style
    if live is None:
        ctx.say(f"{s.bad('●')} The proxy is not running (port {port}).")
        if data.get("running"):
            ctx.say(
                s.dim(
                    f"Something else answers on port {port}; choose another with: imr config set proxy.port N"
                )
            )
        ctx.say(
            s.dim("Start a tool with routing: imr claude, imr codex or imr antigravity   (they start it)")
        )
        _switches(ctx, control)
        return PROXY
    mode = "shadow: changes nothing, logs what it would do" if data.get("shadow") else "routing"
    rows = [
        ["proxy", f"{s.ok('●')} running on {live.url}  {s.dim(f'pid {live.pid}')}"],
        ["sends to", str(live.upstream)],
        ["mode", mode],
        ["profile", str(data.get("profile", "-"))],
    ]
    if data.get("model_loaded"):
        rows.append(["model", "loaded"])
    elif data.get("model_problem"):
        rows.append(
            ["model", s.warn(f"not loaded: {data['model_problem']}; prompts go to the default model")]
        )
    else:
        rows.append(["model", s.dim("loads at the first prompt")])
    if data.get("unavailable"):
        rows.append(
            ["skipping", ", ".join(data["unavailable"]) + s.dim("  (not on your plan; tried again later)")]
        )
    ctx.say(table(rows))
    _switches(ctx, control)
    recent = data.get("recent") or []
    if recent:
        ctx.say()
        ctx.say(s.bold("Last prompts"))
        rows = [
            [str(r.get("time", ""))[11:19], r.get("line", ""), shorten(str(r.get("reason") or ""), 60)]
            for r in recent
        ]
        ctx.say(table(rows))
    return 0


def _switches(ctx: Ctx, control) -> None:
    if not control.enabled:
        ctx.say(ctx.style.warn("Routing is off (imr on to route again)."))
    elif control.pin:
        ctx.say(ctx.style.warn(f"Pinned to {control.pin} (imr unpin to route again)."))


WRAPPED_TIMEOUT = 5.0  # seconds your own status line may take before only imr's line is shown


def statusline(ctx: Ctx, args: argparse.Namespace) -> int:
    """For Claude Code's statusLine setting. Always prints imr's line and exits 0: a status bar that
    errors would be worse than one that says less.

    With --wrap, your own status line command runs first with Claude Code's JSON, its model's name
    changed to the model that answered (Claude Code only knows the one it asked for), and its output
    is printed above imr's line."""
    raw = ""
    if not ctx.interactive:
        try:
            raw = ctx.inp.read(1_000_000)
        except (OSError, ValueError):
            raw = ""
    try:
        info = json.loads(raw) if raw.strip() else {}
    except ValueError:
        info = {}
    if not isinstance(info, dict):
        info = {}
    try:
        line, entry = _statusline(ctx, info.get("session_id"))
    except Exception:  # noqa: BLE001 - never break Claude Code's status bar
        line, entry = "imr", None
    if args.wrap:
        try:
            yours = _run_your_status_line(ctx, args.wrap, _with_routed_model(raw, info, entry))
        except Exception:  # noqa: BLE001 - same: your line is left out, imr's is still shown
            yours = None
        if yours:
            ctx.say(yours)
    ctx.say(line)
    return 0


def _statusline(ctx: Ctx, session: object) -> tuple[str, dict | None]:
    """imr's line, and this session's last route when routing decided it."""
    data = _status_file(ctx)
    if not data or not data.get("running"):
        return "imr · proxy not running", None
    _, control = _control(ctx)
    if not control.enabled:
        return "imr off", None
    sessions = data.get("sessions") or {}
    entry = sessions.get(session) if isinstance(session, str) else None
    if entry is None and len(sessions) == 1:
        entry = next(iter(sessions.values()))  # one session: it is this one
    if not isinstance(entry, dict):
        return (f"imr · pinned {control.pin}" if control.pin else "imr · waiting for a prompt"), None
    return str(entry.get("line") or "imr"), entry


def _with_routed_model(raw: str, info: dict, entry: dict | None) -> str:
    """Claude Code's JSON for your own status line, naming the model that answered. Unchanged when
    imr did not choose it: the proxy is not running, routing is off, or shadow mode only watched."""
    if not entry or entry.get("shadow"):
        return raw
    model, shown = entry.get("model"), info.get("model")
    if not isinstance(model, str) or not model or not isinstance(shown, dict):
        return raw
    name = model[:1].upper() + model[1:] if model.isalpha() else model
    return json.dumps({**info, "model": {**shown, "display_name": name}})


def _run_your_status_line(ctx: Ctx, command: str, stdin: str) -> str | None:
    """Your own status line's output, or None if it failed, printed nothing or took too long."""
    bash = shutil.which("bash", path=ctx.env.get("PATH")) if os.name != "nt" else None
    try:
        proc = subprocess.Popen(
            [bash, "-c", command] if bash else command,
            shell=not bash,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=dict(ctx.env),
            text=True,
            encoding="utf-8",
            errors="replace",
            start_new_session=os.name != "nt",  # so a timeout stops everything it started
        )
    except OSError:
        return None
    try:
        out, _ = proc.communicate(stdin, timeout=WRAPPED_TIMEOUT)
    except subprocess.TimeoutExpired:
        _stop(proc)
        return None
    out = out.rstrip("\n")
    return out if proc.returncode == 0 and out.strip() else None


def _stop(proc: subprocess.Popen) -> None:
    try:
        if os.name != "nt":
            import signal

            os.killpg(proc.pid, signal.SIGKILL)
        else:
            proc.kill()
        proc.communicate(timeout=1)
    except (OSError, subprocess.TimeoutExpired):
        pass


# ------------------------------------------------------------------------------- start and stop


def _log_path(ctx: Ctx) -> Path:
    from intelligent_model_router.config import state_dir

    return state_dir(ctx.env) / LOG_FILE


def start_proxy(
    ctx: Ctx, port: int | None = None, upstream: str | None = None, quiet: bool = False
) -> Running:
    """The running proxy, started in the background if it is not running. Raises CliError (exit 5)."""
    port = _port(ctx, port)
    live = health(port)
    if live is not None:
        if upstream and live.upstream != upstream:
            ctx.warn(f"the running proxy sends to {live.upstream}; restart it to use {upstream}")
        _warn_other_project(ctx, live)
        if not quiet:
            ctx.say(f"The proxy is already running on {live.url}.")
        return live
    log = _log_path(ctx)
    log.parent.mkdir(parents=True, exist_ok=True)
    if log.exists() and log.stat().st_size > LOG_MAX:
        os.replace(log, log.with_name(LOG_FILE + ".1"))
    command = [sys.executable, "-m", "intelligent_model_router.proxy", "--port", str(port), "-v"]
    if upstream:
        command += ["--upstream", upstream]
    env = dict(ctx.env)
    env.setdefault("PYTHONUNBUFFERED", "1")
    kwargs: dict[str, Any] = {}
    if os.name == "nt":
        kwargs["creationflags"] = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True  # not stopped by Ctrl+C in this terminal, nor when it closes
    if not quiet:
        ctx.note(ctx.estyle.dim(f"Starting the proxy on 127.0.0.1:{port} …"))
    with open(log, "ab") as out:
        child = subprocess.Popen(  # noqa: S603 - our own module, run by this Python
            command,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=subprocess.STDOUT,
            env=env,
            cwd=str(ctx.cwd),
            **kwargs,
        )
    deadline = time.monotonic() + START_WAIT
    while time.monotonic() < deadline:
        code = child.poll()
        if code is not None:
            live = health(port, timeout=0.5)
            if live is not None:  # another imr started its proxy on this port at the same moment: use it
                return live
            raise CliError(
                f"the proxy stopped as it started (exit {code}):\n{_tail(log)}",
                PROXY,
                hint=f"full log: {log}",
            )
        live = health(port, timeout=0.5)
        if live is not None and live.pid == child.pid:
            if not quiet:
                ctx.say(f"The proxy is running on {live.url}.")
            return live
        if live is not None:
            break  # another imr proxy took the port meanwhile; use it
        time.sleep(0.15)
    live = health(port)
    if live is not None:
        return live
    raise CliError(
        f"the proxy did not answer within {START_WAIT:.0f} seconds", PROXY, hint=f"see its log: {log}"
    )


def _warn_other_project(ctx: Ctx, live: Running) -> None:
    """The running proxy reads one project's settings, from the folder it was started in. Say so when
    this folder's differ: they apply once the proxy is restarted from here."""
    from intelligent_model_router.config import find_project_config

    if live.project == "?":
        return
    here = find_project_config(ctx.cwd)
    ours = str(here.resolve()) if here is not None else None
    theirs = str(Path(live.project).resolve()) if live.project else None
    if ours == theirs:
        return
    used = f"the settings in {theirs}" if theirs else "no project's settings"
    ctx.warn(
        f"the running proxy uses {used}, not this folder's ({ours or 'none here'}); "
        "to use this folder's, run here: imr proxy restart"
    )


def _tail(path: Path, lines: int = 12) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return "\n".join("  " + line for line in text.splitlines()[-lines:])


def stop_proxy(ctx: Ctx, quiet: bool = False) -> bool:
    """Stop the proxy; False if it was not running. Raises CliError if it would not stop."""
    import signal

    port = _port(ctx)
    live = health(port)
    if live is None:
        # Only a pid the proxy itself gave over HTTP is stopped. A pid from the status file alone may
        # by now belong to another program, and that must never be killed.
        data = _status_file(ctx)
        if data and data.get("running") and isinstance(data.get("pid"), int):
            raise CliError(
                f"the proxy (pid {data['pid']}) does not answer on port {port}",
                FAILED,
                hint=f"if pid {data['pid']} is still the imr proxy, stop it with: kill {data['pid']}",
            )
        if not quiet:
            ctx.say("The proxy is not running.")
        return False
    pid = live.pid
    if pid is None:
        raise CliError(f"the proxy on port {port} did not say its pid, so it was not stopped", FAILED)
    os.kill(pid, signal.SIGTERM)  # on Windows this ends the process at once
    deadline = time.monotonic() + STOP_WAIT
    while time.monotonic() < deadline:
        if not alive(pid) and health(port, timeout=0.3) is None:
            if not quiet:
                ctx.say("The proxy is stopped.")
            return True
        time.sleep(0.1)
    raise CliError(
        f"the proxy (pid {pid}) did not stop within {STOP_WAIT:.0f} seconds", FAILED, hint=f"kill {pid}"
    )


def proxy_start(ctx: Ctx, args: argparse.Namespace) -> int:
    start_proxy(ctx, args.port, args.upstream)
    return 0


def proxy_stop(ctx: Ctx, args: argparse.Namespace) -> int:
    stop_proxy(ctx)
    return 0


def proxy_restart(ctx: Ctx, args: argparse.Namespace) -> int:
    stop_proxy(ctx, quiet=True)
    start_proxy(ctx, args.port, args.upstream)
    return 0


def proxy_run(ctx: Ctx, args: argparse.Namespace) -> int:
    from intelligent_model_router.proxy.__main__ import leave
    from intelligent_model_router.proxy.__main__ import main as run_proxy

    argv = ["-v"]
    if args.port is not None:
        argv += ["--port", str(args.port)]
    if args.upstream:
        argv += ["--upstream", args.upstream]
    leave(PROXY if run_proxy(argv) else 0)


# ------------------------------------------------------------------------------- launching


def _claude_binary(ctx: Ctx) -> str:
    found = shutil.which("claude", path=ctx.env.get("PATH"))
    if not found:
        raise CliError(
            "Claude Code (the `claude` command) is not installed or not on PATH",
            FAILED,
            hint="install it: https://docs.claude.com/en/docs/claude-code",
        )
    return found


def _exec(ctx: Ctx, argv: list[str], env: dict[str, str]) -> int:
    """Replace this process with `argv` where the system allows; otherwise run it and pass its code on."""
    try:
        if ctx.env.get("IMR_NO_EXEC") or os.name == "nt":
            return subprocess.call(argv, env=env, cwd=str(ctx.cwd))  # noqa: S603
        sys.stdout.flush()
        sys.stderr.flush()
        os.execvpe(argv[0], argv, env)  # noqa: S606
    except FileNotFoundError:
        raise CliError(
            f"'{argv[0]}' was not found", FAILED, hint="check it is installed and on PATH"
        ) from None
    return 0  # not reached


def _check_api_setup(ctx: Ctx, own_url: str | None) -> None:
    """The proxy speaks the Anthropic API. Refuse setups where Claude Code talks to something else."""
    for flag in ("CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY"):
        if ctx.env.get(flag) and ctx.env.get(flag) != "0":
            raise CliError(
                f"{flag} is set: Claude Code talks to the cloud provider, which the proxy cannot route",
                USAGE,
                hint="use `imr route` to pick models by hand, or unset it",
            )
    base = ctx.env.get("ANTHROPIC_BASE_URL")
    if base and base.rstrip("/") != (own_url or "").rstrip("/"):
        try:
            upstream = ctx.config()["proxy"]["upstream"]
        except Exception:  # noqa: BLE001 - the config error is raised by the caller
            upstream = None
        if (upstream or "").rstrip("/") != base.rstrip("/"):
            raise CliError(
                f"ANTHROPIC_BASE_URL is set to {base}; with imr, Claude Code talks to the proxy instead",
                USAGE,
                hint=f"to keep sending to {base}, tell the proxy: imr config set proxy.upstream {base}",
            )


def claude(ctx: Ctx, args: argparse.Namespace) -> int:
    rest = list(args.claude_args)
    if rest and rest[0] == "--":
        rest = rest[1:]
    binary = _claude_binary(ctx)
    env = dict(ctx.env)
    if rest and (rest[0] in CLAUDE_SUBCOMMANDS or rest[0] in CLAUDE_INFO_FLAGS):
        return _exec(ctx, [binary, *rest], env)  # nothing to route

    config = ctx.config()
    mode = config.get("mode", "proxy")
    if mode == "launcher":
        return _launch(ctx, config, binary, rest)
    _check_api_setup(ctx, None)
    from intelligent_model_router.cli.scoring import ensure_model

    ensure_model(ctx, config)
    live = start_proxy(ctx, quiet=True)
    _check_api_setup(ctx, live.url)
    _, control = _control(ctx)
    what = (
        "shadow mode: nothing changes, what it would do is logged"
        if mode == "shadow"
        else "routing every prompt"
    )
    if not control.enabled:
        what = "routing is off (imr on)"
    elif control.pin:
        what = f"pinned to {control.pin} (imr unpin)"
    ctx.note(ctx.estyle.dim(f"imr: {what}, through {live.url}"))
    env["ANTHROPIC_BASE_URL"] = live.url
    return _exec(ctx, [binary, *rest], env)


def _has_model_flag(argv: list[str]) -> bool:
    return any(a == "--model" or a.startswith("--model=") for a in argv)


_VALUE_FLAGS = {
    "--model",
    "--add-dir",
    "--allowedTools",
    "--allowed-tools",
    "--disallowedTools",
    "--disallowed-tools",
    "--append-system-prompt",
    "--system-prompt",
    "--permission-mode",
    "--output-format",
    "--input-format",
    "--mcp-config",
    "--settings",
    "--session-id",
    "-r",
    "--resume",
    "--agents",
    "--fallback-model",
    "--max-turns",
    "--permission-prompt-tool",
    "--setting-sources",
    "--plugin-dir",
    "--effort",
}


def _prompt_in(argv: list[str]) -> str | None:
    """The prompt among Claude Code's arguments: the first one that is not an option or an option's value."""
    skip = False
    for a in argv:
        if skip:
            skip = False
            continue
        if a in _VALUE_FLAGS:
            skip = True
            continue
        if a.startswith("-"):
            continue
        return a
    return None


def _launch(ctx: Ctx, config: LoadedConfig, binary: str, rest: list[str]) -> int:
    """Launcher mode: the first prompt picks the model for the whole session (Claude Code's --model)."""
    env = dict(ctx.env)
    if _has_model_flag(rest) or any(a in ("-c", "--continue", "-r", "--resume") for a in rest):
        return _exec(ctx, [binary, *rest], env)  # a model given, or a session that already has one
    prompt = _prompt_in(rest)
    if prompt is None:
        if not ctx.interactive:
            return _exec(ctx, [binary, *rest], env)
        prompt = ctx.term.ask("What do you want to do?")
        rest = [*rest, prompt]
    route = _route_one(ctx, config, prompt)
    ctx.note(ctx.estyle.dim(f"imr: {route.model} for this session ({route.reason})"))
    return _exec(ctx, [binary, "--model", route.model_id, *rest], env)


def _route_one(ctx: Ctx, config: LoadedConfig, prompt: str):
    from intelligent_model_router.cli.scoring import ensure_model

    ensure_model(ctx, config)
    router = ctx.router(config=config, fail_open=True)
    try:
        return router.route(prompt)
    finally:
        router.unload()


def run_command(ctx: Ctx, args: argparse.Namespace) -> int:
    """Route one prompt, then start Claude Code (target claude-code) or your `command` with its model."""
    from intelligent_model_router.cli.scoring import read_prompt

    prompt = read_prompt(ctx, args)
    config = ctx.config()
    route = _route_one(ctx, config, prompt)
    if config.get("target") == "command":
        argv, stdin_text = command_argv(config["command"], route.model_id, prompt)
    else:
        argv, stdin_text = [_claude_binary(ctx), "--model", route.model_id, prompt], None
    ctx.note(ctx.estyle.dim(f"imr: {route.model} ({route.reason})"))
    if args.dry_run:
        ctx.say(command_line(argv))
        return 0
    try:
        if stdin_text is None:
            return _exec(ctx, argv, dict(ctx.env))
        return subprocess.run(  # noqa: S603
            argv, input=stdin_text, text=True, env=dict(ctx.env), cwd=str(ctx.cwd)
        ).returncode
    except (CliError, FileNotFoundError):
        raise CliError(
            f"the command '{argv[0]}' was not found", FAILED, hint="check `command` in: imr config show"
        ) from None


def command_argv(template: str, model: str, prompt: str) -> tuple[list[str], str | None]:
    """The `command` template as arguments. The template is split first and each part filled in after,
    so a prompt is always one argument and never read by a shell. Without {prompt}, it goes to stdin."""
    try:
        parts = shlex.split(template, posix=os.name != "nt")
    except ValueError as err:
        raise CliError(f"the command template cannot be read: {err}", USAGE) from None
    if not parts:
        raise CliError("the command template is empty", USAGE)
    argv = [p.replace("{model}", model).replace("{prompt}", prompt) for p in parts]
    return argv, None if "{prompt}" in template else prompt
