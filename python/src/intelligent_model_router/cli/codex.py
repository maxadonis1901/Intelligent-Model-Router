"""`imr codex`: OpenAI's Codex with each prompt sent to the GPT model it needs.

    imr codex                         Codex, routed
    imr codex exec "fix the tests"    any Codex command and option can follow

It works with the sign-in Codex already has, a ChatGPT plan or an API key. The settings that point Codex at
the proxy are given on its command line for that one run, so your own config.toml is left as it is. To use
routing in the Codex app or the IDE extension as well: imr connect codex.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from intelligent_model_router.cli import sides
from intelligent_model_router.cli.base import FAILED, USAGE, CliError, Ctx
from intelligent_model_router.cli.openai import SIDE
from intelligent_model_router.proxy.targets import ALIAS

if TYPE_CHECKING:
    from intelligent_model_router.config import LoadedConfig

INSTALL = "https://developers.openai.com/codex/cli"
PROVIDER = "imr"  # the name of our provider in Codex's settings

# Codex's own commands that never talk to a model: passed on as they are.
PLAIN = {
    "app",
    "archive",
    "completion",
    "debug",
    "delete",
    "doctor",
    "features",
    "help",
    "login",
    "logout",
    "mcp",
    "migrate-nfs-db",
    "migrate-rollouts",
    "plugin",
    "sandbox",
    "unarchive",
    "update",
}
INFO_FLAGS = {"--version", "-V", "--help", "-h"}
VALUE_FLAGS = {
    "--add-dir",
    "--ask-for-approval",
    "--cd",
    "--config",
    "--disable",
    "--enable",
    "--image",
    "--local-provider",
    "--model",
    "--profile",
    "--remote",
    "--sandbox",
    "-C",
    "-a",
    "-c",
    "-i",
    "-m",
    "-p",
    "-s",
}

CHATGPT, API_KEY = "chatgpt", "api-key"


@dataclass(frozen=True)
class SignIn:
    """How Codex reaches OpenAI: with a ChatGPT plan, or with an API key (its own, or a variable's)."""

    kind: str
    variable: str | None = None

    @property
    def words(self) -> str:
        if self.kind == CHATGPT:
            return "your ChatGPT sign-in"
        return f"the API key in {self.variable}" if self.variable else "the API key Codex has"


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser(
        "codex",
        help="start OpenAI's Codex with routing (any Codex options can follow)",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("tool_args", nargs=argparse.REMAINDER, metavar="...", help="passed to Codex as they are")
    p.set_defaults(run=codex)


def codex(ctx: Ctx, args: argparse.Namespace) -> int:
    from intelligent_model_router.cli.proxyctl import _exec

    rest = list(args.tool_args)
    if rest[:1] == ["--"]:
        rest = rest[1:]
    binary = find(ctx)
    command = sides.first_word(rest, VALUE_FLAGS)
    if command in PLAIN or (rest and rest[0] in INFO_FLAGS) or "--oss" in rest:
        return _exec(ctx, [binary, *rest], dict(ctx.env))  # nothing to route

    config = ctx.config()
    sign_in = need_sign_in(ctx, binary, command)
    url = start(ctx, config, sign_in)
    if sides.has_flag(rest, "--model", "-m"):
        ctx.note(ctx.estyle.dim(f"imr: you named a model, so it is used as it is; only {ALIAS} is routed"))
    else:
        sides.routing_note(ctx, config, url)
    return _exec(ctx, [binary, *overrides(url, sign_in), *rest], sides.direct_to_proxy(ctx.env))


def find(ctx: Ctx) -> str:
    found = shutil.which("codex", path=ctx.env.get("PATH"))
    if not found:
        raise CliError(
            "Codex (the `codex` command) is not installed or not on PATH",
            FAILED,
            hint=f"install it: {INSTALL}   (only the app or the IDE extension? imr connect codex)",
        )
    return found


def start(ctx: Ctx, config: LoadedConfig, sign_in: SignIn) -> str:
    """The base URL for Codex, with the proxy started if needed."""
    from intelligent_model_router.cli.proxyctl import start_proxy
    from intelligent_model_router.cli.scoring import ensure_model
    from intelligent_model_router.proxy import chatgpt_base_url

    if sign_in.kind == API_KEY:
        return SIDE.base_url(sides.start(ctx, config, SIDE), 0)
    ensure_model(ctx, config)
    live = start_proxy(ctx, quiet=True)
    if live.chatgpt_upstream is None:
        raise sides.too_old("Codex with a ChatGPT sign-in")
    return chatgpt_base_url(live.url)


def provider_table(url: str, sign_in: SignIn) -> dict[str, str | bool]:
    """Our provider in Codex's settings. Codex sends its own sign-in to it, or the variable's key."""
    table: dict[str, str | bool] = {"name": PROVIDER, "base_url": url}
    if sign_in.variable:
        return table | {"env_key": sign_in.variable}
    return table | {"requires_openai_auth": True}


def overrides(url: str, sign_in: SignIn) -> list[str]:
    """Codex's settings for this run. They come first, so your own -c and -m still win."""
    inline = ", ".join(f"{key}={toml(value)}" for key, value in provider_table(url, sign_in).items())
    settings = (
        f"model={toml(ALIAS)}",
        f"model_provider={toml(PROVIDER)}",
        f"model_providers.{PROVIDER}={{{inline}}}",
    )
    return [part for setting in settings for part in ("-c", setting)]


def toml(value: str | bool) -> str:
    """A TOML value. Single quotes: nothing inside them is special, and Windows shells leave them alone."""
    return str(value).lower() if isinstance(value, bool) else f"'{value}'"


# ---------------------------------------------------------------------------------- the sign-in


def need_sign_in(ctx: Ctx, binary: str, command: str | None = None) -> SignIn:
    if command in ("exec", "e") and ctx.env.get("CODEX_API_KEY"):
        return SignIn(API_KEY, "CODEX_API_KEY")  # what `codex exec` itself uses first
    said = login_status(ctx.env, binary)
    found = read_sign_in(said)
    if found is not None:
        return found
    if ctx.env.get("OPENAI_API_KEY"):
        return SignIn(API_KEY, "OPENAI_API_KEY")
    if said and "not logged in" not in said.lower():
        raise CliError(
            f"imr cannot route Codex with this sign-in: {said.splitlines()[0]}",
            USAGE,
            hint="it works with a ChatGPT plan or an OpenAI API key: codex login",
        )
    raise CliError("Codex is not signed in", USAGE, hint="codex login   (or set OPENAI_API_KEY)")


def login_status(env: Mapping[str, str], binary: str) -> str:
    """What `codex login status` says, on either stream; empty if it says nothing in time."""
    try:
        done = subprocess.run(  # noqa: S603
            [binary, "login", "status"],
            capture_output=True,
            text=True,
            timeout=15,
            env=dict(env),
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return (done.stdout + done.stderr).strip()


def read_sign_in(said: str) -> SignIn | None:
    """The sign-in in Codex's own words. It may log warnings too, so each line is looked at."""
    for line in said.lower().splitlines():
        if "not logged in" in line:
            return None
        if "logged in using" in line and ("chatgpt" in line or "access token" in line):
            return SignIn(CHATGPT)
        if "api key" in line and ("configured" in line or "logged in using" in line):
            return SignIn(API_KEY)
    return None


def home(env: Mapping[str, str]) -> Path:
    """Codex's own folder, where its config.toml is."""
    return Path(env["CODEX_HOME"]) if env.get("CODEX_HOME") else sides.home(env) / ".codex"


__all__ = [
    "API_KEY",
    "CHATGPT",
    "PROVIDER",
    "SignIn",
    "find",
    "home",
    "login_status",
    "need_sign_in",
    "overrides",
    "provider_table",
    "read_sign_in",
    "register",
    "start",
    "toml",
]
