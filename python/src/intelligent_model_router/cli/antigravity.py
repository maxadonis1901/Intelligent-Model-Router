"""`imr antigravity`: Google's Antigravity CLI with each prompt sent to the Gemini model it needs.

    imr antigravity                         the Antigravity CLI (agy), routed; `imr agy` is the same
    imr antigravity -p "fix the tests"      any of its options can follow

It uses Antigravity's own gateway setting, which works with a Gemini API key (GEMINI_API_KEY) and is billed
by use. Antigravity cannot use a gateway and a Google sign-in at the same time, so your Google plan's quota
is not used. Your settings files are left as they are. For the Antigravity app: imr connect antigravity.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from intelligent_model_router.cli import sides
from intelligent_model_router.cli.base import FAILED, USAGE, CliError, Ctx
from intelligent_model_router.cli.gemini import SIDE
from intelligent_model_router.proxy.targets import ALIAS

if TYPE_CHECKING:
    from intelligent_model_router.config import LoadedConfig

INSTALL = "https://antigravity.google/docs/install"
KEY_PAGE = "https://aistudio.google.com/apikey"
URL_VARIABLE = "AGY_LLM_GATEWAY_URL"
KEY_VARIABLES = ("AGY_LLM_GATEWAY_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY")  # the first one set is used
PROTOCOL = "genai"  # Google's own API, not the OpenAI-style one a gateway may speak instead

# Antigravity's own commands that never talk to a model: passed on as they are.
PLAIN = {
    "changelog",
    "conversations",
    "help",
    "install",
    "login",
    "logout",
    "mcp",
    "mic-serve",
    "plugin",
    "plugins",
    "update",
    "usage",
}
# Commands that do, but choose the model themselves: they get the gateway and no --model.
NO_MODEL = {"acp", "agent", "agents", "agentview", "models", "remote-control", "server"}
INFO_FLAGS = {"--version", "-v", "--help", "-h"}
VALUE_FLAGS = {
    "--add-dir",
    "--agent",
    "--conversation",
    "--effort",
    "--mode",
    "--model",
    "--output-format",
    "--print",
    "--prompt",
    "--prompt-interactive",
    "--settings",
    "-i",
    "-p",
}


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser(
        "antigravity",
        aliases=["agy"],
        help="start Google's Antigravity CLI with routing (any of its options can follow)",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument(
        "tool_args", nargs=argparse.REMAINDER, metavar="...", help="passed to Antigravity as they are"
    )
    p.set_defaults(run=antigravity)


def antigravity(ctx: Ctx, args: argparse.Namespace) -> int:
    from intelligent_model_router.cli.proxyctl import _exec

    rest = list(args.tool_args)
    if rest[:1] == ["--"]:
        rest = rest[1:]
    binary = find(ctx)
    command = sides.first_word(rest, VALUE_FLAGS)
    if command in PLAIN or (rest and rest[0] in INFO_FLAGS):
        return _exec(ctx, [binary, *rest], dict(ctx.env))  # nothing to route

    config = ctx.config()
    check_gateway(ctx, config)
    _, key = need_key(ctx.env)
    live = sides.start(ctx, config, SIDE)
    if admin := admin_gateway(ctx.env):
        ctx.warn(f"{admin} sets a gateway, and Antigravity puts that file first; routing may not apply")
    environment = sides.direct_to_proxy(ctx.env) | {
        URL_VARIABLE: live.url,
        "AGY_LLM_GATEWAY_API_KEY": key,
        "AGY_LLM_GATEWAY_WIRE_PROTOCOL": PROTOCOL,
        "AGY_LLM_GATEWAY_MODELS": ",".join(model_ids(config)),
    }
    if sides.has_flag(rest, "--model"):
        ctx.note(ctx.estyle.dim(f"imr: you named a model, so it is used as it is; only {ALIAS} is routed"))
        return _exec(ctx, [binary, *rest], environment)
    sides.routing_note(ctx, config, live.url)
    model = [] if command in NO_MODEL else ["--model", ALIAS]
    return _exec(ctx, [binary, *model, *rest], environment)


def find(ctx: Ctx) -> str:
    found = shutil.which("agy", path=ctx.env.get("PATH"))
    if not found:
        raise CliError(
            "the Antigravity CLI (the `agy` command) is not installed or not on PATH",
            FAILED,
            hint=f"install it: {INSTALL}   (only the app? imr connect antigravity)",
        )
    return found


def model_ids(config: LoadedConfig) -> list[str]:
    """What Antigravity's model menu offers: imr, then the models it chooses from."""
    return list(dict.fromkeys([ALIAS, *(t.id for t in SIDE.targets(config).values())]))


def find_key(env: Mapping[str, str]) -> tuple[str, str] | None:
    """The variable that holds the key, and the key."""
    return next(((name, env[name].strip()) for name in KEY_VARIABLES if (env.get(name) or "").strip()), None)


def need_key(env: Mapping[str, str]) -> tuple[str, str]:
    found = find_key(env)
    if found is None:
        raise CliError(
            "no Gemini API key. Antigravity cannot use a gateway like imr together with a Google sign-in, "
            "so routing needs a key",
            USAGE,
            hint=f"export GEMINI_API_KEY=... (get one at {KEY_PAGE}). To keep your Google plan and only be "
            "told which model fits a prompt: agy mcp add imr imr mcp",
        )
    return found


def check_gateway(ctx: Ctx, config: LoadedConfig) -> None:
    """Antigravity already pointed at another gateway: keep it, behind imr, instead of leaving it out."""
    now = (ctx.env.get(URL_VARIABLE) or "").strip().rstrip("/")
    if now and now != SIDE.upstream(config) and not ours(now):
        raise CliError(
            f"{URL_VARIABLE} is set to {now}; with imr, Antigravity talks to the proxy instead",
            USAGE,
            hint=f"to keep using {now}, tell the proxy: imr gemini upstream {now}",
        )


def ours(url: Any) -> bool:
    """Whether a gateway address is imr's proxy: this machine, and no path."""
    parts = urlsplit(url if isinstance(url, str) else "")
    return parts.hostname in ("127.0.0.1", "localhost") and parts.path in ("", "/")


# ---------------------------------------------------------------------------------- its settings files


def settings_path(env: Mapping[str, str]) -> Path:
    return sides.home(env) / ".antigravity" / "settings.json"


def admin_path(env: Mapping[str, str]) -> Path:
    """The file an administrator sets for everyone on the machine. It comes before everything else."""
    if os.name == "nt":
        return Path(env.get("ProgramData") or "C:/ProgramData") / "Antigravity" / "admin_settings.json"
    if sys.platform == "darwin":
        return Path("/Library/Application Support/Antigravity/admin_settings.json")
    return Path("/etc/antigravity/admin_settings.json")


def admin_gateway(env: Mapping[str, str]) -> Path | None:
    """The administrator's file, if it sets a gateway."""
    path = admin_path(env)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return path if isinstance(data, dict) and data.get("gateway") else None


__all__ = [
    "KEY_PAGE",
    "PROTOCOL",
    "admin_gateway",
    "find",
    "find_key",
    "model_ids",
    "need_key",
    "ours",
    "register",
    "settings_path",
]
