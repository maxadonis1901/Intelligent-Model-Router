"""`imr doctor`: check everything the router needs, and say what to do about each problem.
`imr download`: fetch the model now (it is about 840 MB, once).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from intelligent_model_router.cli.base import FAILED, MODEL, CliError, Ctx

if TYPE_CHECKING:
    from intelligent_model_router.cli.sides import Side

OK, WARN, BAD, INFO = "ok", "warn", "bad", "info"


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("doctor", help="check the setup and say how to fix each problem")
    p.add_argument("--load", action="store_true", help="also load the model and time one prompt")
    p.add_argument("--json", action="store_true", help="the checks as JSON")
    p.set_defaults(run=doctor)
    p = sub.add_parser("download", help="download the model now, so the first prompt does not wait")
    p.set_defaults(run=download)


@dataclass
class Check:
    name: str
    state: str
    detail: str
    fix: str | None = None


def doctor(ctx: Ctx, args: argparse.Namespace) -> int:
    """Exit 1 when any check fails (✗); warnings (!) do not fail it."""
    checks: list[Check] = []
    for step in _steps(args.load):
        try:
            found = step(ctx)
        except Exception as err:  # noqa: BLE001 - one broken check must not hide the others
            found = [Check(step.__name__.strip("_").replace("_", " "), BAD, f"{type(err).__name__}: {err}")]
        checks += found
        if not args.json:
            for c in found:
                _show(ctx, c)
    if args.json:
        ctx.say(json.dumps([c.__dict__ for c in checks], ensure_ascii=False))
    failed = [c for c in checks if c.state == BAD]
    warned = [c for c in checks if c.state == WARN]
    if not args.json:
        ctx.say()
        if failed:
            ctx.say(
                ctx.style.bad(f"{len(failed)} problem{'s' * (len(failed) != 1)} to fix")
                + (f", {len(warned)} warning{'s' * (len(warned) != 1)}" if warned else "")
            )
        elif warned:
            ctx.say(ctx.style.warn(f"Ready, with {len(warned)} warning{'s' * (len(warned) != 1)}."))
        else:
            ctx.say(ctx.style.ok("All good."))
    return FAILED if failed else 0


def _show(ctx: Ctx, c: Check) -> None:
    s = ctx.style
    mark = {OK: s.ok("✓"), WARN: s.warn("!"), BAD: s.bad("✗"), INFO: s.dim("·")}[c.state]
    ctx.say(f"{mark} {s.bold(c.name)}  {c.detail}")
    if c.fix:
        ctx.say(f"    {s.dim('→')} {c.fix}")


def _steps(load: bool) -> list[Callable[[Ctx], list[Check]]]:
    steps = [
        _python,
        _settings,
        _model,
        _claude_code,
        _codex,
        _antigravity,
        _proxy,
        _openai,
        _gemini,
        _status_line,
        _storage,
    ]
    if load:
        steps.insert(3, _load)
    return steps


# ---------------------------------------------------------------------------------- the checks


def _python(ctx: Ctx) -> list[Check]:
    from intelligent_model_router import __version__

    v = sys.version_info
    text = f"{v.major}.{v.minor}.{v.micro}, intelligent-model-router {__version__}"
    if v < (3, 11):
        return [Check("python", BAD, text, "Python 3.11 or newer is needed")]
    return [Check("python", OK, text)]


def _settings(ctx: Ctx) -> list[Check]:
    from intelligent_model_router.config import ConfigError, find_project_config, user_config_path

    user = user_config_path(ctx.env)
    project = find_project_config(ctx.cwd)
    try:
        config = ctx.config()
    except ConfigError as err:
        listed = "; ".join(err.problems[:3]) + (" …" if len(err.problems) > 3 else "")
        return [Check("settings", BAD, listed, "fix them, or see each with: imr config show")]
    from intelligent_model_router.config import find_profile

    files = [str(p) for p in (user if user.exists() else None, project) if p]
    where = ", ".join(files) if files else "no settings files yet (the defaults apply)"
    own = " (changed)" if config.own_changes() else ""
    out = [
        Check(
            "settings",
            OK,
            f"profile {find_profile(config.profile, ctx.env).label}{own}, mode {config.get('mode')}; {where}",
        )
    ]
    if config.get("mode") == "shadow":
        out.append(
            Check("mode", INFO, "shadow: nothing is changed; see what routing would do with: imr report")
        )
    return out


def _model(ctx: Ctx) -> list[Check]:
    from intelligent_model_router.config import ConfigError
    from intelligent_model_router.engine import ModelSource, engine_kind, is_cached

    try:
        config = ctx.config()
    except ConfigError:
        config = None
    scorer = config.get("scorer", "local") if config is not None else "local"
    if engine_kind() == "fake":
        fake = Check(
            "model",
            WARN,
            "IMR_ENGINE=fake: a stand-in that guesses from words, for tests only",
            "unset IMR_ENGINE to use the real model"
            if scorer == "local"
            else f"unset IMR_ENGINE to use {scorer}",
        )
        return [fake] + (_scorer(ctx, scorer) if scorer != "local" else [])
    if scorer != "local":
        return _scorer(ctx, scorer)
    source = ModelSource.from_config(config["model_source"]) if config is not None else ModelSource()
    folder = is_cached(source)
    if folder is None:
        fix = "download it now: imr download" + ("" if source.path else " (about 800 MB, once)")
        return [Check("model", WARN, f"not downloaded yet ({source.label})", fix)]
    return [Check("model", OK, f"{source.label} in {folder}")]


def _scorer(ctx: Ctx, scorer: str) -> list[Check]:
    from intelligent_model_router.engine.remote import SERVICES, find_key

    service = SERVICES[scorer]
    found = find_key(scorer, ctx.env)
    if found is None:
        return [
            Check(
                "scorer",
                BAD,
                f"{service.label}, but no API key; until there is one, every prompt goes to default_model",
                f"run imr setup, or set {service.key_var} (get a key at {service.key_page})",
            )
        ]
    return [
        Check(
            "scorer",
            OK,
            f"{service.label}, key from {found[1]}; each prompt is sent to {service.company} "
            f"({service.price} per million tokens)",
        )
    ]


def _load(ctx: Ctx) -> list[Check]:
    from intelligent_model_router.engine import ModelError

    try:
        router = ctx.router(fail_open=False, log=False)
    except Exception as err:  # noqa: BLE001
        return [Check("model load", BAD, str(err))]
    try:
        start = time.perf_counter()
        router.warm_up()
        loaded = time.perf_counter() - start
        start = time.perf_counter()
        route = router.route("Fix the typo in the README heading.")
        first = (time.perf_counter() - start) * 1000
        start = time.perf_counter()
        router.route("Design a lock-free queue for many producers and one consumer, and prove it correct.")
        second = (time.perf_counter() - start) * 1000
        device = router.engine.device
    except ModelError as err:
        remote = router.config.get("scorer", "local") != "local"
        return [Check("model load", BAD, str(err), "see: imr doctor" if remote else "see: imr download")]
    finally:
        router.unload()
    where = f" on {device}" if device else ""
    detail = f"loaded in {loaded:.1f}s{where}; a prompt takes {second:.0f} ms (first {first:.0f} ms)"
    remote = str(device or "").endswith(" API")
    state = OK if second < (3000 if remote else 500) else WARN
    slow = "slow to answer" if remote else "slow here; IMR_DEVICE=cpu or a GPU may help"
    fix = None if state == OK else slow
    return [Check("model load", state, detail + f"; an easy prompt went to {route.model}", fix)]


def _claude_code(ctx: Ctx) -> list[Check]:
    found = shutil.which("claude", path=ctx.env.get("PATH"))
    if not found:
        return [
            Check(
                "claude code",
                WARN,
                "not on PATH; `imr claude` needs it",
                "install it: https://docs.claude.com/en/docs/claude-code",
            )
        ]
    try:
        version = subprocess.run(  # noqa: S603
            [found, "--version"], capture_output=True, text=True, timeout=10, env=dict(ctx.env)
        ).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        version = ""
    out = [Check("claude code", OK, f"{version or 'found'} ({found})")]
    for flag in ("CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY"):
        if ctx.env.get(flag) and ctx.env.get(flag) != "0":
            out.append(
                Check(
                    "api",
                    BAD,
                    f"{flag} is set; the proxy only routes the Anthropic API",
                    "use `imr route` to choose models by hand, or unset it",
                )
            )
    base = ctx.env.get("ANTHROPIC_BASE_URL")
    if base:
        out.append(
            Check(
                "api",
                WARN,
                f"ANTHROPIC_BASE_URL is set to {base}",
                f"if that is a gateway you use: imr config set proxy.upstream {base}",
            )
        )
    return out


def _proxy(ctx: Ctx) -> list[Check]:
    from intelligent_model_router.cli.proxyctl import _control, _port, health

    port = _port(ctx)
    live = health(port)
    _, control = _control(ctx)
    out = []
    if live is not None:
        out.append(Check("proxy", OK, f"running on {live.url} (pid {live.pid}), sending to {live.upstream}"))
    else:
        import socket

        with socket.socket() as s:
            busy = s.connect_ex(("127.0.0.1", port)) == 0
        if busy:
            out.append(
                Check(
                    "proxy",
                    BAD,
                    f"port {port} is used by another program",
                    "choose a free one: imr config set proxy.port 4750",
                )
            )
        else:
            out.append(
                Check("proxy", INFO, f"not running; `imr claude` or `imr codex` starts it on port {port}")
            )
    if not control.enabled:
        out.append(Check("routing", WARN, "off: requests pass through unchanged", "imr on"))
    elif control.pin:
        out.append(Check("routing", WARN, f"pinned to {control.pin}", "imr unpin"))
    return out


def _codex(ctx: Ctx) -> list[Check]:
    from intelligent_model_router.cli import codex, connect
    from intelligent_model_router.cli.sides import version_of

    url = connect.codex_url(ctx.env)
    out = []
    if found := shutil.which("codex", path=ctx.env.get("PATH")):
        name = version_of(ctx.env, found) or "found"
        sign_in = codex.read_sign_in(codex.login_status(ctx.env, found))
        if sign_in is None and not ctx.env.get("OPENAI_API_KEY"):
            out.append(Check("codex", WARN, f"{name} ({found}), not signed in", "codex login"))
        else:
            words = sign_in.words if sign_in else "the API key in OPENAI_API_KEY"
            out.append(Check("codex", OK, f"{name} ({found}), with {words}; start it with: imr codex"))
    elif not url:
        return [Check("codex", INFO, "not on PATH; only needed for `imr codex`")]
    return out + _connected(ctx, "codex", url)


def _antigravity(ctx: Ctx) -> list[Check]:
    from intelligent_model_router.cli import antigravity, connect
    from intelligent_model_router.cli.sides import version_of

    url = connect.antigravity_url(ctx.env)
    out = []
    if found := shutil.which("agy", path=ctx.env.get("PATH")):
        name = version_of(ctx.env, found) or "found"
        key = antigravity.find_key(ctx.env)
        if key is None:
            fix = f"export GEMINI_API_KEY=... (get one at {antigravity.KEY_PAGE})"
            detail = f"{name} ({found}), but no Gemini API key, which routing needs"
            out.append(Check("antigravity", INFO if url else WARN, detail, fix))
        else:
            detail = f"{name} ({found}), with the key in {key[0]}; start it with: imr antigravity"
            out.append(Check("antigravity", OK, detail))
    elif not url:
        return [Check("antigravity", INFO, "`agy` is not on PATH; only needed for `imr antigravity`")]
    return out + _connected(ctx, "antigravity", url)


def _connected(ctx: Ctx, tool: str, url: str | None) -> list[Check]:
    """A tool whose own settings send it to the proxy stops working when the proxy is not there."""
    from urllib.parse import urlsplit

    from intelligent_model_router.cli.proxyctl import _port, health

    if url is None:
        return []
    port = _port(ctx)
    if urlsplit(url).port != port:
        detail = f"its settings point at {url}, but the proxy uses port {port}"
        return [Check(tool, BAD, detail, f"imr connect {tool}")]
    if health(port) is None:
        detail = "its settings point at the proxy, which is not running, so it cannot reach a model"
        return [Check(tool, BAD, detail, f"imr proxy start   (or undo it: imr connect {tool} --remove)")]
    return [Check(tool, OK, f"connected for every session, through {url}")]


def _openai(ctx: Ctx) -> list[Check]:
    from intelligent_model_router.cli.openai import SIDE

    return _side(ctx, SIDE)


def _gemini(ctx: Ctx) -> list[Check]:
    from intelligent_model_router.cli.gemini import SIDE

    return _side(ctx, SIDE)


def _side(ctx: Ctx, side: Side) -> list[Check]:
    """For the tools of another company: which model each level is there, and who answers the rest."""
    from intelligent_model_router.cli import sides
    from intelligent_model_router.cli.proxyctl import _port, health
    from intelligent_model_router.config import ConfigError

    try:
        config = ctx.config()
    except ConfigError:
        return []  # the settings check above already says what is wrong
    info = sides.coverage(config, side)
    if not info["models"]:
        detail = f"no models named for {info['upstream']}, so the model imr is refused there"
        return [Check(side.name, WARN, detail, side.example)]
    mapped = ", ".join(f"{name} {target['id']}" for name, target in info["models"].items())
    lent = "; ".join(f"{name} answered by {by}" for name, by in info["unmapped"].items())
    out = [Check(side.name, OK, f"{mapped}{'; ' + lent if lent else ''}; sends to {info['upstream']}")]
    live = health(_port(ctx))
    if live is not None and (elsewhere := sides.other_upstream(side, live, side.upstream(config))):
        detail = f"the running proxy sends {side.style} requests to {elsewhere}, not {info['upstream']}"
        out.append(Check(side.name, WARN, detail, "imr proxy restart"))
    return out


def _status_line(ctx: Ctx) -> list[Check]:
    from intelligent_model_router.cli.setup import claude_settings_path, is_our_status_line

    path = claude_settings_path(ctx.env)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        data = {}
    except (OSError, ValueError):
        return [Check("status line", WARN, f"{path} cannot be read")]
    line = data.get("statusLine") if isinstance(data, dict) else None
    if is_our_status_line(line):
        return [Check("status line", OK, "Claude Code shows the model each prompt went to")]
    if line:
        return [Check("status line", INFO, "you have your own; add `imr statusline` to it to see routing")]
    return [Check("status line", INFO, "not set; `imr setup` can add one showing where each prompt went")]


def _storage(ctx: Ctx) -> list[Check]:
    from intelligent_model_router.config import state_dir

    folder = state_dir(ctx.env)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        probe = folder / f".write-test-{os.getpid()}"
        probe.write_text("", encoding="utf-8")
        probe.unlink()
    except OSError as err:
        return [
            Check(
                "state folder",
                BAD,
                f"{folder} cannot be written ({err.strerror or err})",
                "set IMR_STATE_HOME to a folder you can write",
            )
        ]
    return [Check("state folder", OK, str(folder))]


# ---------------------------------------------------------------------------------- download


def download(ctx: Ctx, args: argparse.Namespace) -> int:
    from intelligent_model_router.engine import ModelSource, engine_kind, is_cached, resolve

    if engine_kind() == "fake":
        ctx.say("IMR_ENGINE=fake: there is nothing to download.")
        return 0
    config = ctx.config()
    if config.get("scorer", "local") != "local":
        ctx.note(
            f"Your scorer is {config['scorer']}; the model is only used with: imr config set scorer local"
        )
    source = ModelSource.from_config(config["model_source"])
    folder = is_cached(source)
    if folder is not None:
        ctx.say(f"The model is already here: {folder}")
        return 0
    if source.offline:
        raise CliError(
            "model_source.offline is on, so nothing can be downloaded",
            MODEL,
            hint="turn it off: imr config set model_source.offline false",
        )
    ctx.note(f"Downloading {source.label} (about 840 MB, once; it then works offline)…")
    folder = resolve(source, progress=True)
    ctx.say(f"Downloaded: {folder}")
    return 0
