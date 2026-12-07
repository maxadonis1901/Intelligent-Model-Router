"""`imr openai`: the same routing for tools that speak the OpenAI API.

    imr openai models haiku=gpt-5-mini sonnet=gpt-5 opus=gpt-5-pro    once: what each level means there
    imr openai run aider --model openai/imr                             a tool, through the proxy
    eval "$(imr openai env)"                                             or this shell, for any tool

The tool asks for the model `imr` and the proxy picks one of yours for each prompt. Its own key passes
through to the API; imr never stores it. Any other model name passes through unchanged.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from intelligent_model_router.cli.base import USAGE, CliError, Ctx
from intelligent_model_router.cli.output import table

if TYPE_CHECKING:
    from intelligent_model_router.cli.proxyctl import Running
    from intelligent_model_router.config import LoadedConfig

ALIAS = "imr"
EXAMPLE = "imr openai models haiku=gpt-5-mini sonnet=gpt-5 opus=gpt-5-pro"
URL_VARIABLES = ("OPENAI_BASE_URL", "OPENAI_API_BASE")  # the SDKs' name, and older tools' (aider, LangChain)
EFFORT_KEEP, EFFORT_NONE = "keep", "none"


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser(
        "openai",
        help="route tools that speak the OpenAI API (the model imr)",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    actions = p.add_subparsers(dest="action", metavar="ACTION")

    q = actions.add_parser("show", help="the address, the model ids, and whether the proxy runs")
    q.add_argument("--json", action="store_true", help="as JSON, for scripts")
    q.set_defaults(run=show)

    q = actions.add_parser(
        "models",
        help="what each level means at the API: imr openai models sonnet=gpt-5",
        description="Name the model id for each of your levels. A level with no id is never chosen: the "
        "nearest one that has an id answers (a stronger one first). NAME= removes a level's id.",
    )
    q.add_argument("pairs", nargs="*", metavar="NAME=ID", help="e.g. haiku=gpt-5-mini opus=gpt-5-pro")
    q.add_argument(
        "--effort",
        action="append",
        default=[],
        metavar="NAME=LEVEL",
        help="the reasoning effort to send with that level, e.g. opus=high; "
        f"'{EFFORT_NONE}' sends none, '{EFFORT_KEEP}' keeps the tool's own (the default)",
    )
    q.set_defaults(run=models)

    q = actions.add_parser(
        "upstream",
        help="where requests go on to (default https://api.openai.com/v1)",
        description="Any API that speaks OpenAI's chat completions or Responses: a gateway, Azure "
        "OpenAI's v1 endpoint, a local server. Give its address with the version path.",
    )
    where = q.add_mutually_exclusive_group(required=True)
    where.add_argument("url", nargs="?", help="e.g. https://api.openai.com/v1 or http://localhost:11434/v1")
    where.add_argument("--reset", action="store_true", help="back to the default")
    q.set_defaults(run=upstream)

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
    p.set_defaults(run=show, json=False)


# ---------------------------------------------------------------------------------- reading


def _settings(config: LoadedConfig) -> dict:
    return config["proxy"].get("openai") or {}


def _targets(config: LoadedConfig) -> dict:
    from intelligent_model_router.proxy.openai import targets

    return targets(_settings(config).get("models"))


def _ladder(config: LoadedConfig) -> list[str]:
    from intelligent_model_router.config import ladder

    return list(ladder(config.data))


def nearest(name: str, ladder: list[str], mapped) -> str | None:
    """The level that answers for `name`: itself if it has an id, else the nearest that has (stronger
    first), as the proxy chooses (proxy/openai_routing.py)."""
    if name in mapped:
        return name
    if name not in ladder:
        return next((m for m in reversed(ladder) if m in mapped), None)
    i = ladder.index(name)
    return next((m for m in ladder[i + 1 :] + ladder[:i][::-1] if m in mapped), None)


def coverage(config: LoadedConfig) -> dict[str, Any]:
    """What `imr openai` shows and `imr doctor` checks: the ids, and who answers for each level."""
    targets = _targets(config)
    ladder = _ladder(config)
    default = nearest(config["default_model"], ladder, targets)
    return {
        "upstream": _settings(config).get("upstream"),
        "models": {
            name: ({"id": t.id} | ({} if _keeps(t) else {"reasoning_effort": t.effort}))
            for name, t in targets.items()
        },
        "unmapped": {name: nearest(name, ladder, targets) for name in ladder if name not in targets},
        "default": default,
    }


def _keeps(target) -> bool:
    from intelligent_model_router.proxy.openai import KEEP

    return target.effort is KEEP


def base_url(live: Running) -> str:
    from intelligent_model_router.proxy import openai_base_url

    return openai_base_url(live.url)


# ---------------------------------------------------------------------------------- show


def show(ctx: Ctx, args: argparse.Namespace) -> int:
    """The address to give a tool, what each level means at the API, and whether the proxy runs."""
    from intelligent_model_router.cli.proxyctl import _port, health

    config = ctx.config()
    port = _port(ctx)
    live = health(port)
    info = coverage(config)
    url = base_url(live) if live else f"http://127.0.0.1:{port}/openai/v1"
    unavailable = _unavailable(live) if live else []
    if getattr(args, "json", False):
        out = {"base_url": url, "model": ALIAS, "running": live is not None, **info}
        if live is not None:
            out["running_upstream"] = live.openai_upstream
            out["unavailable"] = unavailable
        ctx.say(json.dumps(out, ensure_ascii=False))
        return 0
    _render(ctx, config, info, live, url, unavailable)
    return 0


def _render(ctx: Ctx, config: LoadedConfig, info: dict, live: Running | None, url: str, skip) -> None:
    s = ctx.style
    running = (
        f"{s.ok('●')} running" + (f"  {s.dim(f'pid {live.pid}')}" if live.pid else "")
        if live
        else f"{s.dim('○')} not running {s.dim('(imr openai run or imr openai env start it)')}"
    )
    rows = [
        ["base URL", url],
        ["model", f"{ALIAS}  {s.dim('(any other name passes through unchanged)')}"],
        ["sends to", str(info["upstream"])],
        ["proxy", running],
    ]
    if (
        live
        and live.openai_upstream
        and live.openai_upstream.rstrip("/") != str(info["upstream"]).rstrip("/")
    ):
        rows.append(["", s.warn(f"it sends to {live.openai_upstream}; imr proxy restart to use the setting")])
    ctx.say(table(rows))
    ctx.say()
    if not info["models"]:
        ctx.say(s.warn("No model ids yet, so the model imr is refused. Name one for each level:"))
        ctx.say(f"  {EXAMPLE}")
        return
    ladder = _ladder(config)
    rows = []
    for name in ladder:
        if name in info["models"]:
            target = info["models"][name]
            effort = target.get("reasoning_effort", EFFORT_KEEP)
            extra = (
                "" if effort == EFFORT_KEEP else f"  effort {effort if effort is not None else EFFORT_NONE}"
            )
            mark = s.warn("  not usable with the key lately; skipped for now") if name in skip else ""
            rows.append([name, target["id"] + s.dim(extra) + mark])
        else:
            rows.append([name, s.dim(f"no id: {info['unmapped'][name]} answers")])
    ctx.say(s.bold("Each level at the API"))
    ctx.say(table(rows))
    ctx.say(s.dim(f"With routing off, or when it cannot decide: {info['default']}."))


def _unavailable(live: Running) -> list[str]:
    import urllib.error
    import urllib.request

    try:
        with urllib.request.urlopen(f"{live.url}/_imr/status", timeout=2) as reply:  # noqa: S310
            data = json.loads(reply.read(4_000_000))
    except (urllib.error.URLError, OSError, ValueError):
        return []
    found = (data.get("openai") or {}).get("unavailable") if isinstance(data, dict) else None
    return [m for m in found or [] if isinstance(m, str)]


# ---------------------------------------------------------------------------------- changing


def models(ctx: Ctx, args: argparse.Namespace) -> int:
    from intelligent_model_router.cli.settings import save
    from intelligent_model_router.config import UNSET

    if not args.pairs and not args.effort:
        return show(ctx, args)
    config = ctx.config()
    ladder = _ladder(config)
    current = _settings(config).get("models") or {}
    ids: dict[str, Any] = {}
    for pair in args.pairs:
        name, model_id = _pair(pair, ladder, "NAME=ID")
        if model_id == ALIAS:
            raise CliError(f"'{name}={ALIAS}' would send the proxy to itself", USAGE, hint=EXAMPLE)
        if model_id.startswith("claude-"):
            ctx.warn(
                f"'{model_id}' is a Claude model id; these requests go to {_settings(config).get('upstream')}"
            )
        ids[name] = model_id or None
    efforts: dict[str, Any] = {}
    for pair in args.effort:
        name, level = _pair(pair, ladder, "NAME=LEVEL")
        if not level:
            raise CliError(f"--effort {pair}: give a level", USAGE, hint=f"e.g. --effort {name}=high")
        efforts[name] = None if level == EFFORT_NONE else level

    changes: dict[str, Any] = {}
    for name in dict.fromkeys([*ids, *efforts]):
        model_id = ids[name] if name in ids else _id_of(current.get(name))
        if model_id is None:
            if name not in ids:
                raise CliError(
                    f"{name} has no model id to send an effort with", USAGE, hint=f"{name}=ID first"
                )
            changes[name] = UNSET
            continue
        effort = efforts[name] if name in efforts else _effort_of(current.get(name))  # a new id keeps it
        changes[name] = model_id if effort == EFFORT_KEEP else {"id": model_id, "reasoning_effort": effort}
    save(ctx, "user", {"proxy": {"openai": {"models": changes}}})
    for name, value in changes.items():
        if value is UNSET:
            ctx.say(f"{name}: no id now")
        else:
            ctx.say(f"{name}: {_id_of(value)}" + _effort_words(_effort_of(value)))
    _after_change(ctx)
    return 0


def _pair(text: str, ladder: list[str], shape: str) -> tuple[str, str]:
    from intelligent_model_router.config import closest

    name, sep, value = text.partition("=")
    name, value = name.strip(), value.strip()
    if not sep or not name:
        raise CliError(f"'{text}' is not {shape}", USAGE, hint=EXAMPLE)
    if name in ladder:
        return name, value
    if value in ladder:
        raise CliError(
            f"'{name}' is not one of your levels", USAGE, hint=f"the other way round: {value}={name}"
        )
    close = closest(name, ladder)
    hint = f"did you mean {close}? " if close else ""
    raise CliError(f"'{name}' is not one of your levels", USAGE, hint=hint + "levels: " + ", ".join(ladder))


def _id_of(value: Any) -> str | None:
    if isinstance(value, str) and value:
        return value
    if isinstance(value, dict) and isinstance(value.get("id"), str):
        return value["id"]
    return None


def _effort_of(value: Any) -> Any:
    return value.get("reasoning_effort", EFFORT_KEEP) if isinstance(value, dict) else EFFORT_KEEP


def _effort_words(effort: Any) -> str:
    if effort == EFFORT_KEEP:
        return ""
    return ", no reasoning effort sent" if effort is None else f", reasoning effort {effort}"


def upstream(ctx: Ctx, args: argparse.Namespace) -> int:
    from intelligent_model_router.cli.settings import save
    from intelligent_model_router.config import UNSET

    if args.reset:
        _, loaded = save(ctx, "user", {"proxy": {"openai": {"upstream": UNSET}}})
        ctx.say(f"OpenAI-style requests go to {_settings(loaded).get('upstream')}.")
    else:
        url = args.url.strip().rstrip("/")
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise CliError(
                f"'{args.url}' is not an http(s) address", USAGE, hint="e.g. https://api.openai.com/v1"
            )
        save(ctx, "user", {"proxy": {"openai": {"upstream": url}}})
        ctx.say(f"OpenAI-style requests go to {url}.")
        if parts.path in ("", "/"):
            ctx.warn("most OpenAI-style APIs want the version path too, e.g. " + url + "/v1")
    from intelligent_model_router.cli.proxyctl import _port, health

    if health(_port(ctx)) is not None:
        ctx.note(ctx.estyle.dim("The running proxy uses it after: imr proxy restart"))
    return 0


def _after_change(ctx: Ctx) -> None:
    from intelligent_model_router.cli.proxyctl import _port, health

    if health(_port(ctx)) is not None:
        ctx.note(ctx.estyle.dim("The running proxy uses this from the next request."))
    else:
        ctx.note(ctx.estyle.dim('Use it: imr openai run <tool>, or eval "$(imr openai env)"'))


# ---------------------------------------------------------------------------------- using it


def ready(ctx: Ctx) -> tuple[Running, str]:
    """The proxy, started if needed, and the base URL for tools. Refuses a setup that cannot work."""
    from intelligent_model_router.cli.proxyctl import start_proxy
    from intelligent_model_router.cli.scoring import ensure_model

    config = ctx.config()
    if not _targets(config):
        raise CliError(
            "no OpenAI model ids yet, so the proxy cannot answer the model imr", USAGE, hint=EXAMPLE
        )
    configured = str(_settings(config).get("upstream") or "").rstrip("/")
    _check_base(ctx, configured)
    ensure_model(ctx, config)
    live = start_proxy(ctx, quiet=True)
    url = base_url(live)
    if live.openai_upstream and live.openai_upstream.rstrip("/") != configured:
        ctx.warn(f"the running proxy sends to {live.openai_upstream}; imr proxy restart to use {configured}")
    if _is_openai(configured) and not ctx.env.get("OPENAI_API_KEY"):
        ctx.warn("OPENAI_API_KEY is not set; the tool's own key is what reaches the API")
    return live, url


def _check_base(ctx: Ctx, configured: str) -> None:
    """A tool already pointed at another API would silently be sent somewhere else; say so instead."""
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
    return parts.hostname in ("127.0.0.1", "localhost") and parts.path.rstrip("/").endswith("/openai/v1")


def _is_openai(url: str) -> bool:
    return urlsplit(url).hostname == "api.openai.com"


def run(ctx: Ctx, args: argparse.Namespace) -> int:
    from intelligent_model_router.cli.proxyctl import _exec

    command = list(args.command)
    if command[:1] == ["--"]:
        command = command[1:]
    if not command:
        raise CliError("give the command to run", USAGE, hint="e.g. imr openai run aider --model openai/imr")
    live, url = ready(ctx)
    environment = dict(ctx.env) | dict.fromkeys(URL_VARIABLES, url)
    ctx.note(ctx.estyle.dim(f"imr: OpenAI-style requests through {url}; ask for the model {ALIAS}"))
    return _exec(ctx, command, environment)


def env(ctx: Ctx, args: argparse.Namespace) -> int:
    _, url = ready(ctx)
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


__all__ = ["coverage", "nearest", "register"]
