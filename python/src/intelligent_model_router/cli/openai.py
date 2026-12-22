"""`imr openai`: the same routing for tools that speak the OpenAI API.

    imr openai                                          the model of each level, and the address for tools
    imr openai run aider --model openai/imr             a tool, through the proxy
    eval "$(imr openai env)"                             or this shell, for any tool
    imr openai models opus=gpt-6.3-astra                 another model for a level

The tool asks for the model `imr` and the proxy picks a model for each prompt. Its own key passes through
to the API; imr never stores it. Any other model name passes through unchanged. For Codex: imr codex.
"""

from __future__ import annotations

import argparse
import os
import shlex
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from intelligent_model_router.cli import sides
from intelligent_model_router.cli.base import USAGE, CliError, Ctx
from intelligent_model_router.proxy.targets import ALIAS

if TYPE_CHECKING:
    from intelligent_model_router.config import LoadedConfig

URL_VARIABLES = ("OPENAI_BASE_URL", "OPENAI_API_BASE")  # the SDKs' name, and older tools' (aider, LangChain)

SIDE = sides.Side(
    name="openai",
    style="OpenAI-style",
    effort_key="reasoning_effort",
    effort_words="reasoning effort",
    path="/openai/v1",
    starts="imr codex, imr openai run or imr openai env",
    upstream_example="https://api.openai.com/v1",
    gateway_example="Any API that speaks OpenAI's chat completions or Responses: a gateway, Azure OpenAI's "
    "v1 endpoint, a local server. Give its address with the version path, then name its models with "
    "imr openai models. Codex with a ChatGPT sign-in does not use this: it always goes to ChatGPT.",
)


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser(
        "openai",
        help="route tools that speak the OpenAI API (the model imr)",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    actions = p.add_subparsers(dest="action", metavar="ACTION")
    sides.register(actions, SIDE)

    q = actions.add_parser(
        "run",
        help="run a tool with OPENAI_BASE_URL set to the proxy (it starts the proxy)",
        description="Start the proxy if needed, then run COMMAND with OPENAI_BASE_URL and OPENAI_API_BASE "
        "pointing at it. Tell the tool to use the model imr.",
    )
    q.add_argument(
        "command", nargs=argparse.REMAINDER, metavar="COMMAND ...", help="the tool and its own arguments"
    )
    q.set_defaults(run=run)

    q = actions.add_parser(
        "env",
        help="print the lines that point this shell's tools at the proxy (it starts the proxy)",
        description='Start the proxy if needed and print the variables to set: eval "$(imr openai env)". '
        "fish: imr openai env | source.  PowerShell: imr openai env | Invoke-Expression.",
    )
    q.set_defaults(run=env)
    p.set_defaults(run=sides.show, side=SIDE, json=False)


def ready(ctx: Ctx) -> str:
    """The base URL for tools, with the proxy started if needed. Refuses a setup that cannot work."""
    config = ctx.config()
    sides.need_models(SIDE, config)
    check_base(ctx, config)
    live = sides.start(ctx, config, SIDE)
    if urlsplit(SIDE.upstream(config)).hostname == "api.openai.com" and not ctx.env.get("OPENAI_API_KEY"):
        ctx.warn("OPENAI_API_KEY is not set; the tool's own key is what reaches the API")
    return SIDE.base_url(live, 0)


def check_base(ctx: Ctx, config: LoadedConfig) -> None:
    """A tool already pointed at another API would silently be sent somewhere else; say so instead."""
    configured = SIDE.upstream(config)
    for name in URL_VARIABLES:
        value = (ctx.env.get(name) or "").strip().rstrip("/")
        if not value or value == configured or _is_ours(value):
            continue
        raise CliError(
            f"{name} is set to {value}; with imr, tools talk to the proxy and the proxy to the API",
            USAGE,
            hint=f"to keep using {value}, tell the proxy: imr openai upstream {value}",
        )


def _is_ours(url: str) -> bool:
    parts = urlsplit(url)
    return parts.hostname in ("127.0.0.1", "localhost") and parts.path.rstrip("/").endswith(SIDE.path)


def run(ctx: Ctx, args: argparse.Namespace) -> int:
    from intelligent_model_router.cli.proxyctl import _exec

    command = list(args.command)
    if command[:1] == ["--"]:
        command = command[1:]
    if not command:
        raise CliError("give the command to run", USAGE, hint="e.g. imr openai run aider --model openai/imr")
    url = ready(ctx)
    environment = sides.direct_to_proxy(ctx.env) | dict.fromkeys(URL_VARIABLES, url)
    ctx.note(ctx.estyle.dim(f"imr: OpenAI-style requests through {url}; ask for the model {ALIAS}"))
    return _exec(ctx, command, environment)


def env(ctx: Ctx, args: argparse.Namespace) -> int:
    url = ready(ctx)
    shell = os.path.basename(ctx.env.get("SHELL") or "")
    for name in URL_VARIABLES:
        if os.name == "nt" and not shell:
            ctx.say(f"$env:{name} = '{url}'")
        elif shell == "fish":
            ctx.say(f"set -gx {name} {shlex.quote(url)}")
        else:
            ctx.say(f"export {name}={shlex.quote(url)}")
    ctx.note(ctx.estyle.dim(f"Then ask your tool for the model {ALIAS}."))
    return 0


__all__ = ["SIDE", "check_base", "register"]
