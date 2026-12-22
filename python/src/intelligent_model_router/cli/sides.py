"""What `imr openai` and `imr gemini` share: showing and changing which of a company's models each of
imr's levels means, and where its requests go on to.

At the company's own API the levels have a model from the start (data/providers.json). A gateway or a local
server has names of its own, so there you name them.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from intelligent_model_router.cli.base import PROXY, USAGE, CliError, Ctx
from intelligent_model_router.cli.output import table
from intelligent_model_router.proxy.targets import ALIAS, KEEP, Target

if TYPE_CHECKING:
    from intelligent_model_router.cli.proxyctl import Running
    from intelligent_model_router.config import LoadedConfig
    from intelligent_model_router.providers import Provider

EFFORT_KEEP, EFFORT_NONE = "keep", "none"


@dataclass(frozen=True)
class Side:
    """One company's side of the proxy, as the command line talks about it."""

    name: str  # the command and the settings: `imr <name>`, `proxy.<name>`
    style: str  # "OpenAI-style": what its requests are called
    effort_key: str
    effort_words: str
    path: str  # what follows the proxy's address in the base URL
    starts: str  # the commands that start the proxy for it
    upstream_example: str
    gateway_example: str

    @property
    def company(self) -> Provider:
        from intelligent_model_router.providers import provider

        return provider(self.name)

    @property
    def example(self) -> str:
        ids = " ".join(f"{level}={model}" for level, model in self.company.tiers.items())
        return f"imr {self.name} models {ids}"

    def settings(self, config: LoadedConfig) -> dict:
        return config["proxy"].get(self.name) or {}

    def upstream(self, config: LoadedConfig) -> str:
        return str(self.settings(config).get("upstream") or "").rstrip("/")

    def own(self, config: LoadedConfig) -> bool:
        """Whether the settings name the models, instead of leaving them to imr."""
        from intelligent_model_router.proxy.targets import targets

        return bool(targets(self.settings(config).get("models"), self.effort_key))

    def targets(self, config: LoadedConfig) -> dict[str, Target]:
        """What each level means here, as the proxy reads it."""
        from intelligent_model_router.proxy.routing import chosen_targets

        host = urlsplit(self.upstream(config)).hostname or ""
        return chosen_targets(config, self.company, host, levels(config), self.effort_key)

    def base_url(self, live: Running | None, port: int) -> str:
        return (live.url if live else f"http://127.0.0.1:{port}") + self.path

    def running_upstream(self, live: Running) -> str | None:
        return getattr(live, f"{self.name}_upstream")


def register(actions: argparse._SubParsersAction, side: Side) -> None:
    """The actions show, models and upstream."""
    label = side.company.label
    q = actions.add_parser("show", help="the address, the model of each level, and whether the proxy runs")
    q.add_argument("--json", action="store_true", help="as JSON, for scripts")
    q.set_defaults(run=show, side=side)

    q = actions.add_parser(
        "models",
        help="which model each level means: imr " + side.name + " models opus=ID",
        description=f"Say which {label} model each of your levels means. A level with no model is never "
        "chosen: the nearest one that has a model answers (a stronger one first). NAME= removes a "
        "level's model, --reset goes back to the ones imr ships.",
    )
    q.add_argument(
        "pairs", nargs="*", metavar="NAME=ID", help=f"e.g. opus={side.company.tiers.get('opus', 'ID')}"
    )
    q.add_argument(
        "--effort",
        action="append",
        default=[],
        metavar="NAME=LEVEL",
        help=f"the {side.effort_words} to send with that level, e.g. opus=high; "
        f"'{EFFORT_NONE}' sends none, '{EFFORT_KEEP}' keeps the tool's own (the default)",
    )
    q.add_argument("--reset", action="store_true", help="forget your choices; use the models imr ships")
    q.set_defaults(run=models, side=side)

    q = actions.add_parser(
        "upstream",
        help=f"where requests go on to (default {side.upstream_example})",
        description=side.gateway_example,
    )
    where = q.add_mutually_exclusive_group(required=True)
    where.add_argument("url", nargs="?", help=f"e.g. {side.upstream_example}")
    where.add_argument("--reset", action="store_true", help="back to the default")
    q.set_defaults(run=upstream, side=side)


# ---------------------------------------------------------------------------------- reading


def levels(config: LoadedConfig) -> list[str]:
    from intelligent_model_router.config import ladder

    return list(ladder(config.data))


def nearest(name: str, ladder: list[str], mapped: Collection[str]) -> str | None:
    """The level that answers for `name`: itself if it has a model, else the nearest that has (stronger
    first), as the proxy chooses (proxy/routing.py)."""
    if name in mapped:
        return name
    if name not in ladder:
        return next((m for m in reversed(ladder) if m in mapped), None)
    i = ladder.index(name)
    return next((m for m in ladder[i + 1 :] + ladder[:i][::-1] if m in mapped), None)


def coverage(config: LoadedConfig, side: Side) -> dict[str, Any]:
    """What `imr openai` or `imr gemini` shows and `imr doctor` checks: each level's model, and who
    answers for a level without one. `shipped` says the models are imr's own choice."""
    targets = side.targets(config)
    ladder = levels(config)
    return {
        "upstream": side.settings(config).get("upstream"),
        "models": {
            name: {"id": t.id} | ({} if t.effort is KEEP else {side.effort_key: t.effort})
            for name, t in targets.items()
        },
        "shipped": bool(targets) and not side.own(config),
        "unmapped": {name: nearest(name, ladder, targets) for name in ladder if name not in targets},
        "default": nearest(config["default_model"], ladder, targets),
    }


# ---------------------------------------------------------------------------------- show


def show(ctx: Ctx, args: argparse.Namespace) -> int:
    """The address to give a tool, what each level means at the API, and whether the proxy runs."""
    from intelligent_model_router.cli.proxyctl import _port, health

    side: Side = args.side
    config = ctx.config()
    port = _port(ctx)
    live = health(port)
    info = coverage(config, side)
    url = side.base_url(live, port)
    unavailable = _unavailable(live, side) if live else []
    if getattr(args, "json", False):
        out = {"base_url": url, "model": ALIAS, "running": live is not None, **info}
        if live is not None:
            out["running_upstream"] = side.running_upstream(live)
            out["unavailable"] = unavailable
        ctx.say(json.dumps(out, ensure_ascii=False))
        return 0
    _render(ctx, side, config, info, live, url, unavailable)
    return 0


def _render(
    ctx: Ctx, side: Side, config: LoadedConfig, info: dict, live: Running | None, url: str, skip: list[str]
) -> None:
    s = ctx.style
    running = (
        f"{s.ok('●')} running" + (f"  {s.dim(f'pid {live.pid}')}" if live.pid else "")
        if live
        else f"{s.dim('○')} not running {s.dim(f'({side.starts} start it)')}"
    )
    rows = [
        ["base URL", url],
        ["model", f"{ALIAS}  {s.dim('(any other name passes through unchanged)')}"],
        ["sends to", str(info["upstream"])],
        ["proxy", running],
    ]
    if live and (elsewhere := other_upstream(side, live, side.upstream(config))):
        rows.append(["", s.warn(f"it sends to {elsewhere}; imr proxy restart to use the setting")])
    ctx.say(table(rows))
    ctx.say()
    if not info["models"]:
        ctx.say(
            s.warn(
                f"imr does not know the models at {info['upstream']}, so the model {ALIAS} is refused. "
                "Name one for each level, for example:"
            )
        )
        ctx.say(f"  {side.example}")
        return
    rows = []
    for name in levels(config):
        if name in info["models"]:
            target = info["models"][name]
            mark = "  not usable with the key lately; skipped for now" if name in skip else ""
            effort = target.get(side.effort_key, EFFORT_KEEP)
            words = "" if effort == EFFORT_KEEP else f"effort {EFFORT_NONE if effort is None else effort}"
            rows.append([name, target["id"], s.dim(_price(side, target["id"])), words + s.warn(mark)])
        else:
            rows.append([name, s.dim(f"no model: {info['unmapped'][name]} answers"), "", ""])
    ctx.say(s.bold("Each level at the API") + s.dim("  (US dollars per million tokens, in / out)"))
    ctx.say(table(rows))
    if info["shipped"]:
        date = side.company.updated
        ctx.say(s.dim(f"These are imr's choice, from {date}. Yours: imr {side.name} models NAME=ID"))
    ctx.say(s.dim(f"With routing off, or when it cannot decide: {info['default']}."))


def _price(side: Side, model_id: str) -> str:
    price = side.company.price(model_id)
    return f"{_dollars(price.input)} / {_dollars(price.output)}" if price else ""


def _dollars(amount: float) -> str:
    """$8, $0.10, $1.50: whole dollars as they are, anything else with its cents."""
    return f"${amount:.0f}" if amount == int(amount) else f"${amount:.2f}"


def other_upstream(side: Side, live: Running, configured: str) -> str | None:
    """Where the running proxy sends this side's requests, when that is not where the settings say."""
    now = side.running_upstream(live)
    return now if now and now.rstrip("/") != configured.rstrip("/") else None


def _unavailable(live: Running, side: Side) -> list[str]:
    import urllib.error
    import urllib.request

    try:
        with urllib.request.urlopen(f"{live.url}/_imr/status", timeout=2) as reply:  # noqa: S310
            data = json.loads(reply.read(4_000_000))
    except (urllib.error.URLError, OSError, ValueError):
        return []
    found = (data.get(side.name) or {}).get("unavailable") if isinstance(data, dict) else None
    return [m for m in found or [] if isinstance(m, str)]


# ---------------------------------------------------------------------------------- changing


def models(ctx: Ctx, args: argparse.Namespace) -> int:
    from intelligent_model_router.cli.settings import save
    from intelligent_model_router.config import UNSET

    side: Side = args.side
    if args.reset:
        if args.pairs or args.effort:
            raise CliError("--reset forgets your models; give it on its own", USAGE)
        _, loaded = save(ctx, "user", {"proxy": {side.name: {"models": UNSET}}})
        _say_models(ctx, side, loaded)
        return 0
    if not args.pairs and not args.effort:
        return show(ctx, args)
    config = ctx.config()
    ladder = levels(config)
    ids: dict[str, str | None] = {}
    for pair in args.pairs:
        name, model_id = _pair(pair, ladder, "NAME=ID", side)
        if model_id == ALIAS:
            raise CliError(f"'{name}={ALIAS}' would send the proxy to itself", USAGE, hint=side.example)
        if model_id.startswith("claude-"):
            ctx.warn(f"'{model_id}' is a Claude model id; these requests go to {side.upstream(config)}")
        ids[name] = model_id or None
    efforts: dict[str, Any] = {}
    for pair in args.effort:
        name, level = _pair(pair, ladder, "NAME=LEVEL", side)
        if not level:
            raise CliError(f"--effort {pair}: give a level", USAGE, hint=f"e.g. --effort {name}=high")
        efforts[name] = None if level == EFFORT_NONE else level

    # The first change starts from the models in use, so the levels you did not name keep theirs.
    current = side.targets(config)
    first = not side.own(config)
    changes: dict[str, Any] = {}
    for name in dict.fromkeys([*(current if first else ()), *ids, *efforts]):
        old = current.get(name)
        model_id = ids.get(name, old.id if old else None)
        if model_id is None:
            if name not in ids:
                raise CliError(
                    f"{name} has no model to send an effort with", USAGE, hint=f"name it first: {name}=ID"
                )
            changes[name] = UNSET
            continue
        effort = efforts.get(name, old.effort if old else KEEP)  # a new id keeps the effort
        keep = effort is KEEP or effort == EFFORT_KEEP
        changes[name] = model_id if keep else {"id": model_id, side.effort_key: effort}
    _, loaded = save(ctx, "user", {"proxy": {side.name: {"models": changes}}})
    _say_models(ctx, side, loaded)
    return 0


def _say_models(ctx: Ctx, side: Side, config: LoadedConfig) -> None:
    from intelligent_model_router.cli.proxyctl import _port, health

    info = coverage(config, side)
    for name in levels(config):
        target = info["models"].get(name)
        if target is not None:
            ctx.say(f"{name}: {target['id']}" + _effort_words(side, target.get(side.effort_key, EFFORT_KEEP)))
        elif info["models"]:
            ctx.say(f"{name}: no model; {info['unmapped'][name]} answers")
    if not info["models"]:
        ctx.say(f"No models named, so the model {ALIAS} is refused at {info['upstream']}.")
    elif info["shipped"]:
        ctx.say(ctx.style.dim("These are the models imr ships."))
    if health(_port(ctx)) is not None:
        ctx.note(ctx.estyle.dim("The running proxy uses this from the next request."))
    else:
        ctx.note(ctx.estyle.dim(f"Use it: {side.starts}"))


def _pair(text: str, ladder: list[str], shape: str, side: Side) -> tuple[str, str]:
    from intelligent_model_router.config import closest

    name, sep, value = text.partition("=")
    name, value = name.strip(), value.strip()
    if not sep or not name:
        raise CliError(f"'{text}' is not {shape}", USAGE, hint=side.example)
    if name in ladder:
        return name, value
    if value in ladder:
        raise CliError(
            f"'{name}' is not one of your levels", USAGE, hint=f"the other way round: {value}={name}"
        )
    close = closest(name, ladder)
    hint = f"did you mean {close}? " if close else ""
    raise CliError(f"'{name}' is not one of your levels", USAGE, hint=hint + "levels: " + ", ".join(ladder))


def _effort_words(side: Side, effort: Any) -> str:
    if effort == EFFORT_KEEP:
        return ""
    return f", no {side.effort_words} sent" if effort is None else f", {side.effort_words} {effort}"


def upstream(ctx: Ctx, args: argparse.Namespace) -> int:
    from intelligent_model_router.cli.proxyctl import _port, health
    from intelligent_model_router.cli.settings import save
    from intelligent_model_router.config import UNSET

    side: Side = args.side
    if args.reset:
        _, loaded = save(ctx, "user", {"proxy": {side.name: {"upstream": UNSET}}})
    else:
        url = args.url.strip().rstrip("/")
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise CliError(
                f"'{args.url}' is not an http(s) address", USAGE, hint=f"e.g. {side.upstream_example}"
            )
        _, loaded = save(ctx, "user", {"proxy": {side.name: {"upstream": url}}})
        if side.name == "openai" and parts.path in ("", "/"):
            ctx.warn("most OpenAI-style APIs want the version path too, e.g. " + url + "/v1")
    ctx.say(f"{side.style} requests go to {side.upstream(loaded)}.")
    if not side.targets(loaded):
        ctx.warn(f"name the models there, one for each level, e.g. {side.example}")
    if health(_port(ctx)) is not None:
        ctx.note(ctx.estyle.dim("The running proxy uses it after: imr proxy restart"))
    return 0


# ---------------------------------------------------------------------------------- using it


def need_models(side: Side, config: LoadedConfig) -> None:
    """Refuse to start a tool that would only get errors back."""
    if not side.targets(config):
        raise CliError(
            f"imr does not know the models at {side.upstream(config)}, so it cannot answer the model {ALIAS}",
            USAGE,
            hint=f"name one for each level, e.g. {side.example}",
        )


def start(ctx: Ctx, config: LoadedConfig, side: Side) -> Running:
    """The proxy, started if needed, able to answer this side's requests for the model imr."""
    from intelligent_model_router.cli.proxyctl import start_proxy
    from intelligent_model_router.cli.scoring import ensure_model

    need_models(side, config)
    ensure_model(ctx, config)
    live = start_proxy(ctx, quiet=True)
    if side.running_upstream(live) is None:
        raise too_old(side.company.label)
    warn_other_upstream(ctx, side, live, side.upstream(config))
    return live


def too_old(what: str) -> CliError:
    return CliError(
        f"the running proxy is from an older imr, which has no route for {what}",
        PROXY,
        hint="imr proxy restart",
    )


def warn_other_upstream(ctx: Ctx, side: Side, live: Running, configured: str) -> None:
    if elsewhere := other_upstream(side, live, configured):
        ctx.warn(f"the running proxy sends to {elsewhere}; imr proxy restart to use {configured}")


def routing_note(ctx: Ctx, config: Mapping[str, Any], url: str) -> None:
    """One line on stderr: what the proxy will do with this tool's prompts."""
    from intelligent_model_router.cli.proxyctl import _control

    _, control = _control(ctx)
    what = "routing every prompt"
    if config.get("mode") == "shadow":
        what = "shadow mode: every prompt goes to your default level, what routing would do is logged"
    if not control.enabled:
        what = "routing is off, every prompt goes to your default level (imr on)"
    elif control.pin:
        what = f"pinned to {control.pin} (imr unpin)"
    ctx.note(ctx.estyle.dim(f"imr: {what}, through {url}"))


def first_word(argv: list[str], value_flags: Collection[str]) -> str | None:
    """The first of a tool's arguments that is not an option or an option's value: its command, if any."""
    skip = False
    for arg in argv:
        if skip:
            skip = False
        elif arg == "--":
            return None
        elif arg in value_flags:
            skip = True
        elif not arg.startswith("-"):
            return arg
    return None


def has_flag(argv: list[str], *names: str) -> bool:
    """Whether the tool's own arguments have one of these options, as `--name X`, `--name=X` or `-nX`."""
    for arg in argv[: argv.index("--")] if "--" in argv else argv:
        for name in names:
            short = len(name) == 2 and arg.startswith(name)
            if arg == name or arg.startswith(f"{name}=") or short:
                return True
    return False


def home(env: Mapping[str, str]) -> Path:
    """The user's home folder, as the tools imr starts see it."""
    found = env.get("USERPROFILE" if os.name == "nt" else "HOME")
    return Path(found) if found else Path.home()


def version_of(env: Mapping[str, str], binary: str) -> str:
    """The first line of `BINARY --version`, or nothing."""
    try:
        done = subprocess.run(  # noqa: S603
            [binary, "--version"],
            capture_output=True,
            text=True,
            timeout=10,
            env=dict(env),
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return (done.stdout.strip().splitlines() or [""])[0]


def direct_to_proxy(env: Mapping[str, str]) -> dict[str, str]:
    """`env` with this machine left out of a company's HTTP proxy, or the tool would look for imr there."""
    out = dict(env)
    names = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy")
    if not any(out.get(name) for name in names):
        return out
    for name in ("NO_PROXY", "no_proxy"):
        listed = [part.strip() for part in out.get(name, "").split(",") if part.strip()]
        if "*" not in listed:
            out[name] = ",".join([*listed, *(h for h in ("127.0.0.1", "localhost") if h not in listed)])
    return out


__all__ = [
    "Side",
    "coverage",
    "direct_to_proxy",
    "first_word",
    "has_flag",
    "home",
    "levels",
    "nearest",
    "need_models",
    "other_upstream",
    "register",
    "routing_note",
    "show",
    "start",
    "too_old",
    "version_of",
    "warn_other_upstream",
]
