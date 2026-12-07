"""Commands that read and change your settings. Each change is checked whole before it is saved.

imr config    show, set, unset, path
imr profile   list, use
imr tiers     show, set
imr types     list, set, reset, off
imr rules     list, add, remove
imr fallback  list, set, off, reset
imr models    list, update

Changes go to your own settings file unless --project is given (this folder's
.intelligent-model-router.json, shared with everyone working in it).
"""

from __future__ import annotations

import argparse
import json
import re
from typing import TYPE_CHECKING, Any

from intelligent_model_router.cli.base import USAGE, CliError, Ctx
from intelligent_model_router.cli.output import bar, percent, table

if TYPE_CHECKING:
    from pathlib import Path

    from intelligent_model_router.config import LoadedConfig

MODELS_URL = "https://raw.githubusercontent.com/sherwinvishesh/Intelligent-Model-Router/main/python/src/intelligent_model_router/data/models.json"


def register(sub: argparse._SubParsersAction) -> None:
    # config ---------------------------------------------------------------------------------
    p = sub.add_parser("config", help="show or change any setting", description=config_show.__doc__)
    cs = p.add_subparsers(dest="action", metavar="ACTION")
    q = cs.add_parser("show", help="the settings in effect here")
    q.add_argument("--json", action="store_true", help="every setting, as JSON")
    q.add_argument("--origin", action="store_true", help="which file or layer set each one")
    q.set_defaults(run=config_show)
    q = cs.add_parser("set", help="set one setting: imr config set log.enabled true")
    q.add_argument("key", help="a setting, with dots for nested ones (proxy.port)")
    q.add_argument("value", help='read as JSON when it is (true, 3, ["opus"]); otherwise as text')
    _scope(q)
    q.set_defaults(run=config_set)
    q = cs.add_parser("unset", help="remove a setting from a file, so the layer below decides it")
    q.add_argument("key")
    _scope(q)
    q.set_defaults(run=config_unset)
    q = cs.add_parser("path", help="where the settings, the log and the proxy's files are")
    q.set_defaults(run=config_path)
    p.set_defaults(run=config_show, json=False, origin=False)

    # profile --------------------------------------------------------------------------------
    p = sub.add_parser("profile", help="pick a profile: how much goes to each model")
    ps = p.add_subparsers(dest="action", metavar="ACTION")
    q = ps.add_parser("list", help="the profiles, and the one in use")
    q.set_defaults(run=profile_list)
    q = ps.add_parser("use", help="switch profile (your own tiers and type settings are cleared)")
    q.add_argument("name")
    _scope(q)
    q.set_defaults(run=profile_use)
    p.set_defaults(run=profile_list)

    # tiers ----------------------------------------------------------------------------------
    p = sub.add_parser("tiers", help="the share of prompts each model gets")
    ts = p.add_subparsers(dest="action", metavar="ACTION")
    q = ts.add_parser("show", help="the tiers in use")
    q.set_defaults(run=tiers_show)
    q = ts.add_parser("set", help="set them: imr tiers set 'haiku 30%%, sonnet 50%%, opus 20%%'")
    q.add_argument("tiers", nargs="+", help="models and shares, easiest first, adding up to 100%%")
    q.add_argument("--type", metavar="TYPE", help="tiers for one type of prompt only")
    _scope(q)
    q.set_defaults(run=tiers_set)
    p.set_defaults(run=tiers_show)

    # types ----------------------------------------------------------------------------------
    p = sub.add_parser("types", help="per-type settings: security never below opus")
    ys = p.add_subparsers(dest="action", metavar="ACTION")
    q = ys.add_parser("list", help="the 24 types and any setting for each")
    q.set_defaults(run=types_list)
    q = ys.add_parser("set", help="imr types set security --min opus  |  imr types set chit_chat haiku")
    q.add_argument("type")
    q.add_argument("model", nargs="?", help="always this model")
    q.add_argument("--min", metavar="MODEL", help="never below this model")
    q.add_argument("--max", metavar="MODEL", help="never above this model")
    _scope(q)
    q.set_defaults(run=types_set)
    q = ys.add_parser(
        "reset", aliases=["clear"], help="remove your setting for a type; the profile's applies again"
    )
    q.add_argument("type")
    _scope(q)
    q.set_defaults(run=types_reset)
    q = ys.add_parser("off", help="no setting for this type at all, not even the profile's")
    q.add_argument("type")
    _scope(q)
    q.set_defaults(run=types_off)
    p.set_defaults(run=types_list)

    # rules ----------------------------------------------------------------------------------
    p = sub.add_parser("rules", help="send prompts that match a pattern to a model")
    rs = p.add_subparsers(dest="action", metavar="ACTION")
    q = rs.add_parser("list", help="the rules, checked in order")
    q.set_defaults(run=rules_list)
    q = rs.add_parser("add", help="imr rules add 'terraform|kubernetes' --min opus")
    q.add_argument("pattern", help="a regular expression, matched anywhere in the prompt, any case")
    group = q.add_mutually_exclusive_group(required=True)
    group.add_argument("--model", metavar="MODEL", help="always this model")
    group.add_argument("--min", metavar="MODEL", help="never below this model")
    group.add_argument("--max", metavar="MODEL", help="never above this model")
    _scope(q)
    q.set_defaults(run=rules_add)
    q = rs.add_parser("remove", help="remove a rule by its number in imr rules list")
    q.add_argument("number", type=int)
    _scope(q)
    q.set_defaults(run=rules_remove)
    p.set_defaults(run=rules_list)

    # fallback -------------------------------------------------------------------------------
    p = sub.add_parser("fallback", help="which model to use when one is busy or not on your plan")
    fs = p.add_subparsers(dest="action", metavar="ACTION")
    q = fs.add_parser("list", help="the fallbacks in use")
    q.set_defaults(run=fallback_list)
    q = fs.add_parser("set", help="imr fallback set fable opus sonnet")
    q.add_argument("model")
    q.add_argument("chain", nargs="+", help="the models to try instead, in order")
    _scope(q)
    q.set_defaults(run=fallback_set)
    q = fs.add_parser("off", help="never fall back from this model; pass its errors on")
    q.add_argument("model")
    _scope(q)
    q.set_defaults(run=fallback_off)
    q = fs.add_parser("reset", help="remove your fallback for this model; the default applies")
    q.add_argument("model")
    _scope(q)
    q.set_defaults(run=fallback_reset)
    p.set_defaults(run=fallback_list)

    # models ---------------------------------------------------------------------------------
    p = sub.add_parser("models", help="the models imr knows: ids, prices, context sizes")
    ms = p.add_subparsers(dest="action", metavar="ACTION")
    q = ms.add_parser("list", help="the model list in use")
    q.add_argument("--json", action="store_true")
    q.set_defaults(run=models_list)
    q = ms.add_parser("update", help="fetch the newest model list (ids and prices)")
    q.set_defaults(run=models_update)
    p.set_defaults(run=models_list, json=False)


def _scope(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--project",
        dest="scope",
        action="store_const",
        const="project",
        default="user",
        help="change this folder's shared settings, not your own",
    )


# ---------------------------------------------------------------------------------- saving


def save(ctx: Ctx, scope: str, changes: dict) -> tuple[Path, LoadedConfig]:
    """Save `changes` to the file for `scope` after checking the whole config; say where it went."""
    from intelligent_model_router.config import save as save_config

    path, loaded = save_config(scope, changes, cwd=ctx.cwd, env=ctx.env)  # type: ignore[arg-type]
    ctx.note(ctx.estyle.dim(f"saved to {path}"))
    _overridden(ctx, loaded, scope, changes)
    return path, loaded


def _overridden(ctx: Ctx, loaded: LoadedConfig, scope: str, changes: dict) -> None:
    """Warn when a layer above the file just written still decides a key that was changed."""
    order = ["user config", "project config", "environment", "flags"]
    mine = order.index(f"{scope} config")
    for key in changes:
        origin = loaded.origin(key)
        name = origin.split(" (")[0]
        if name in order and order.index(name) > mine:
            ctx.warn(f"'{key}' is also set in the {origin}, which wins over this change")


def _value(text: str) -> Any:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def _nested(key: str, value: Any) -> dict:
    parts = [p for p in key.split(".")]
    if not all(parts):
        raise CliError(f"'{key}' is not a setting name", USAGE)
    out: Any = value
    for part in reversed(parts):
        out = {part: out}
    return out


def _check_model(ctx: Ctx, name: str, config: LoadedConfig) -> str:
    """`name` if the model list knows it; otherwise a warning (any id is allowed, for new models)."""
    from intelligent_model_router.config import model_table

    table_ = model_table(config.data)
    if name not in table_ and not table_.get(name).known:
        import difflib

        close = difflib.get_close_matches(name, table_.names(), n=1)
        if close:
            raise CliError(f"no model named '{name}'", USAGE, hint=f"did you mean {close[0]}?")
        ctx.warn(f"'{name}' is not in the model list, so it is sent to the API as it is")
    return name


def _check_type(name: str) -> str:
    from intelligent_model_router.config import type_names

    names = type_names()
    if name in names:
        return name
    import difflib

    close = difflib.get_close_matches(name, names, n=1)
    hint = f"did you mean {close[0]}?" if close else "see them all with: imr types"
    raise CliError(f"no type named '{name}'", USAGE, hint=hint)


# ---------------------------------------------------------------------------------- config


def config_show(ctx: Ctx, args: argparse.Namespace) -> int:
    """The settings in effect here: your own file, this folder's, IMR_* variables, and the profile."""
    config = ctx.config()
    if args.json:
        ctx.say(json.dumps(config.data, indent=2, ensure_ascii=False))
        return 0
    if args.origin:
        rows = [[key, config.origin(key)] for key in config.data if key != "$schema"]
        ctx.say(table(rows, ["setting", "set by"]))
        return 0
    describe(ctx, config)
    return 0


def describe(ctx: Ctx, config: LoadedConfig) -> None:
    from intelligent_model_router.config import format_tiers, profiles

    s = ctx.style
    own = config.own_changes()
    label = profiles()[config.profile].label
    profile = f"Custom, based on {label}" if own else label
    rows: list[list[str]] = [["profile", s.bold(profile)]]
    rows.append(["mode", str(config.get("mode", "proxy"))])
    rows.append(["tiers", format_tiers(config["tiers"])])
    rows.append(["types", _types_line(config) or s.dim("none")])
    rows.append(["default", str(config["default_model"])])
    unsure = config["unsure"]
    rows.append(["unsure", f"below {unsure['below_confidence']}: {unsure['action']}"])
    rules = config.get("rules") or []
    rows.append(["rules", f"{len(rules)}" if rules else s.dim("none")])
    rows.append(["fallbacks", _fallback_line(config) or s.dim("none")])
    log = config["log"]
    rows.append(["log", ("on" + (", with prompts" if log["prompts"] else "")) if log["enabled"] else "off"])
    proxy = config["proxy"]
    rows.append(["proxy", f"127.0.0.1:{proxy['port']} → {proxy['upstream']}"])
    ctx.say(table(rows))
    if own:
        ctx.say(s.dim("changed from the profile: " + ", ".join(f"{k} ({v})" for k, v in own.items())))


def _types_line(config: LoadedConfig) -> str:
    return "; ".join(
        f"{name.replace('_', ' ')} {_setting(st)}" for name, st in (config.get("types") or {}).items()
    )


def _setting(st: dict) -> str:
    from intelligent_model_router.config import format_tiers

    if "model" in st:
        return f"always {st['model']}"
    if "tiers" in st:
        return f"own tiers: {format_tiers(st['tiers'])}"
    parts = []
    if "min_model" in st:
        parts.append(f"at least {st['min_model']}")
    if "max_model" in st:
        parts.append(f"at most {st['max_model']}")
    return ", ".join(parts)


def _fallback_line(config: LoadedConfig) -> str:
    out = []
    for model, chain in (config.get("fallbacks") or {}).items():
        out.append(f"{model} → {' → '.join(chain)}" if chain else f"{model}: none")
    return "; ".join(out)


def config_set(ctx: Ctx, args: argparse.Namespace) -> int:
    """Set one setting, checked against the whole config before it is saved."""
    value = _value(args.value)
    save(ctx, args.scope, _nested(args.key, value))
    ctx.say(f"{args.key} = {json.dumps(value, ensure_ascii=False)}")
    return 0


def config_unset(ctx: Ctx, args: argparse.Namespace) -> int:
    from intelligent_model_router.config import UNSET

    save(ctx, args.scope, _nested(args.key, UNSET))
    ctx.say(f"{args.key} removed from your {'project' if args.scope == 'project' else 'own'} settings")
    return 0


def config_path(ctx: Ctx, args: argparse.Namespace) -> int:
    from intelligent_model_router.config import (
        find_project_config,
        project_config_path,
        state_dir,
        user_config_path,
    )
    from intelligent_model_router.log import default_path
    from intelligent_model_router.proxy.state import control_path, status_path

    def mark(path: Path | None) -> str:
        if path is None:
            return ctx.style.dim("(none)")
        return str(path) + ("" if path.exists() else ctx.style.dim("  (not created yet)"))

    project = find_project_config(ctx.cwd)
    rows = [
        ["your settings", mark(user_config_path(ctx.env))],
        [
            "this folder's",
            mark(project) if project else ctx.style.dim(f"(none; would be {project_config_path(ctx.cwd)})"),
        ],
        ["state folder", mark(state_dir(ctx.env))],
        ["decision log", mark(default_path(ctx.env))],
        ["proxy status", mark(status_path(ctx.env))],
        ["proxy control", mark(control_path(ctx.env))],
        ["proxy log", mark(state_dir(ctx.env) / "proxy.log")],
    ]
    ctx.say(table(rows))
    return 0


# ---------------------------------------------------------------------------------- profile


def profile_list(ctx: Ctx, args: argparse.Namespace) -> int:
    from intelligent_model_router.config import profiles, shares

    try:
        current = ctx.config().profile
    except Exception:  # settings with a problem still let you see the profiles
        current = None
    s = ctx.style
    for name, p in profiles().items():
        here = name == current
        head = f"{s.accent('❯') if here else ' '} {s.bold(p.label)}  {s.dim(name)}"
        ctx.say(head + (s.dim("  (in use)") if here else ""))
        ctx.say(f"    {p.summary}")
        for model, share in shares(p.config["tiers"]):
            ctx.say(f"    {model:<7} {percent(share):>4} {s.accent(bar(share, 30))}")
        ctx.say()
    ctx.say(s.dim("Switch with: imr profile use NAME"))
    return 0


def profile_use(ctx: Ctx, args: argparse.Namespace) -> int:
    from intelligent_model_router.config import (
        PROFILE_KEYS,
        UNSET,
        ConfigError,
        profiles,
        read_file,
        scope_path,
    )

    name = args.name.strip().lower().replace(" ", "-")
    if name not in profiles():
        import difflib

        close = difflib.get_close_matches(name, list(profiles()), n=1)
        hint = (f"did you mean {close[0]}? " if close else "") + "profiles: " + ", ".join(profiles())
        raise CliError(f"no profile named '{args.name}'", USAGE, hint=hint)
    path = scope_path(args.scope, cwd=ctx.cwd, env=ctx.env)
    try:
        before = read_file(path)
    except ConfigError:
        before = {}
    cleared = [k for k in PROFILE_KEYS if k in before]
    save(ctx, args.scope, {"profile": name, **dict.fromkeys(PROFILE_KEYS, UNSET)})
    ctx.say(f"Profile: {ctx.style.bold(profiles()[name].label)}")
    if cleared:
        ctx.say(ctx.style.dim(f"Your own {', '.join(cleared)} were cleared, so the profile's apply."))
    return 0


# ---------------------------------------------------------------------------------- tiers


def tiers_show(ctx: Ctx, args: argparse.Namespace) -> int:
    from intelligent_model_router.config import lines, shares

    config = ctx.config()
    s = ctx.style
    below = 0.0
    rows = []
    for (model, share), (upto, _) in zip(shares(config["tiers"]), lines(config["tiers"]), strict=True):
        rows.append(
            [model, percent(share), s.accent(bar(share, 30)), s.dim(f"scores {below:.2f}–{upto:.2f}")]
        )
        below = upto
    ctx.say(table(rows, right=[1]))
    ctx.say(s.dim(f"set by {config.origin('tiers')}"))
    for name, st in (config.get("types") or {}).items():
        if "tiers" in st:
            ctx.say(s.dim(f"{name.replace('_', ' ')} has its own: {_setting(st)}"))
    return 0


def tiers_set(ctx: Ctx, args: argparse.Namespace) -> int:
    from intelligent_model_router.config import UNSET, format_tiers, parse_tiers

    tiers = parse_tiers(" ".join(args.tiers))
    config = ctx.config()
    for t in tiers:
        _check_model(ctx, t["model"], config)
    if args.type:
        name = _check_type(args.type)
        save(
            ctx,
            args.scope,
            {"types": {name: {"tiers": tiers, "model": UNSET, "min_model": UNSET, "max_model": UNSET}}},
        )
        ctx.say(f"{name.replace('_', ' ')}: {format_tiers(tiers)}")
    else:
        save(ctx, args.scope, {"tiers": tiers})
        ctx.say(f"tiers: {format_tiers(tiers)}")
    return 0


# ---------------------------------------------------------------------------------- types


def types_list(ctx: Ctx, args: argparse.Namespace) -> int:
    from intelligent_model_router.config import type_names

    config = ctx.config()
    settings = config.get("types") or {}
    rows = [
        [name, _setting(settings[name]) if name in settings else ctx.style.dim("by score")]
        for name in type_names()
    ]
    ctx.say(table(rows, ["type", "setting"]))
    return 0


def types_set(ctx: Ctx, args: argparse.Namespace) -> int:
    from intelligent_model_router.config import UNSET

    name = _check_type(args.type)
    if args.model and (args.min or args.max):
        raise CliError("give a model, or --min/--max, not both", USAGE)
    if not (args.model or args.min or args.max):
        raise CliError("give a model, --min or --max", USAGE, hint=f"imr types set {name} --min opus")
    config = ctx.config()
    setting: dict[str, Any] = {"model": UNSET, "min_model": UNSET, "max_model": UNSET, "tiers": UNSET}
    if args.model:
        setting["model"] = _check_model(ctx, args.model, config)
    if args.min:
        setting["min_model"] = _check_model(ctx, args.min, config)
    if args.max:
        setting["max_model"] = _check_model(ctx, args.max, config)
    save(ctx, args.scope, {"types": {name: setting}})
    shown = {k: v for k, v in setting.items() if v is not UNSET}
    ctx.say(f"{name.replace('_', ' ')}: {_setting(shown)}")
    return 0


def types_reset(ctx: Ctx, args: argparse.Namespace) -> int:
    from intelligent_model_router.config import UNSET

    name = _check_type(args.type)
    _, loaded = save(ctx, args.scope, {"types": {name: UNSET}})
    now = (loaded.get("types") or {}).get(name)
    ctx.say(f"{name.replace('_', ' ')}: {_setting(now) if now else 'by score'}")
    return 0


def types_off(ctx: Ctx, args: argparse.Namespace) -> int:
    name = _check_type(args.type)
    save(ctx, args.scope, {"types": {name: None}})
    ctx.say(f"{name.replace('_', ' ')}: by score, with no setting")
    return 0


# ---------------------------------------------------------------------------------- rules


def rules_list(ctx: Ctx, args: argparse.Namespace) -> int:
    config = ctx.config()
    rules = config.get("rules") or []
    if not rules:
        ctx.say("No rules.")
        ctx.say(ctx.style.dim("Add one with: imr rules add 'terraform|kubernetes' --min opus"))
        return 0
    rows = [[str(i), r["match"], _setting(r)] for i, r in enumerate(rules, 1)]
    ctx.say(table(rows, ["#", "pattern", "then"], right=[0]))
    ctx.say(
        ctx.style.dim(f"checked in order; the first that matches applies. Set by {config.origin('rules')}")
    )
    return 0


def _file_rules(ctx: Ctx, scope: str) -> list[dict]:
    """The rules to edit for `scope`: its file's own list, or, when the file has none, the list it inherits.

    A file's `rules` replaces the whole list below it, so adding a first rule to a file must start from
    the rules the layers under that file already give, or they would silently stop applying.
    """
    from intelligent_model_router.config import read_file, scope_path

    path = scope_path(scope, cwd=ctx.cwd, env=ctx.env)  # type: ignore[arg-type]
    own = read_file(path).get("rules")
    if own is not None:
        return list(own)
    inherited: list[dict] = []
    for layer in ctx.config().layers:
        if layer.name == f"{scope} config":
            break
        inherited = list(layer.data.get("rules", inherited))
    return inherited


def rules_add(ctx: Ctx, args: argparse.Namespace) -> int:
    try:
        re.compile(args.pattern)
    except re.error as err:
        raise CliError(f"'{args.pattern}' is not a valid pattern ({err})", USAGE) from None
    config = ctx.config()
    rule: dict[str, Any] = {"match": args.pattern}
    for key, value in (("model", args.model), ("min_model", args.min), ("max_model", args.max)):
        if value:
            rule[key] = _check_model(ctx, value, config)
    rules = [*_file_rules(ctx, args.scope), rule]
    save(ctx, args.scope, {"rules": rules})
    ctx.say(f"rule {len(rules)}: '{args.pattern}' → {_setting(rule)}")
    return 0


def rules_remove(ctx: Ctx, args: argparse.Namespace) -> int:
    rules = _file_rules(ctx, args.scope)
    if not 1 <= args.number <= len(rules):
        raise CliError(f"there is no rule {args.number}", USAGE, hint="see the numbers with: imr rules")
    gone = rules.pop(args.number - 1)
    save(ctx, args.scope, {"rules": rules})
    ctx.say(f"removed rule {args.number}: '{gone['match']}'")
    return 0


# ---------------------------------------------------------------------------------- fallback


def fallback_list(ctx: Ctx, args: argparse.Namespace) -> int:
    config = ctx.config()
    chains = config.get("fallbacks") or {}
    if not chains:
        ctx.say("No fallbacks: a model's errors are passed back to Claude Code.")
        return 0
    rows = [
        [m, " → ".join(c) if c else ctx.style.dim("none (errors passed back)")] for m, c in chains.items()
    ]
    ctx.say(table(rows, ["when", "use instead"]))
    ctx.say(ctx.style.dim("Used when a model is busy (529) or not on your plan; never for a spend cap."))
    return 0


def fallback_set(ctx: Ctx, args: argparse.Namespace) -> int:
    config = ctx.config()
    chain = [_check_model(ctx, m, config) for m in args.chain]
    save(ctx, args.scope, {"fallbacks": {_check_model(ctx, args.model, config): chain}})
    ctx.say(f"{args.model} → {' → '.join(chain)}")
    return 0


def fallback_off(ctx: Ctx, args: argparse.Namespace) -> int:
    save(ctx, args.scope, {"fallbacks": {args.model: []}})
    ctx.say(f"{args.model}: no fallback; its errors are passed back")
    return 0


def fallback_reset(ctx: Ctx, args: argparse.Namespace) -> int:
    from intelligent_model_router.config import UNSET

    _, loaded = save(ctx, args.scope, {"fallbacks": {args.model: UNSET}})
    chain = (loaded.get("fallbacks") or {}).get(args.model)
    ctx.say(f"{args.model} → {' → '.join(chain)}" if chain else f"{args.model}: no fallback")
    return 0


# ---------------------------------------------------------------------------------- models


def models_list(ctx: Ctx, args: argparse.Namespace) -> int:
    from intelligent_model_router.config import model_table
    from intelligent_model_router.models import shipped

    config = ctx.config()
    table_ = model_table(config.data)
    infos = [table_.get(n) for n in table_.names()]
    if args.json:
        out = [
            {
                "name": m.name,
                "id": m.id,
                "label": m.label,
                "context": m.context,
                "effort": m.effort,
                "price": None if m.price is None else {"input": m.price.input, "output": m.price.output},
            }
            for m in infos
        ]
        ctx.say(json.dumps(out, ensure_ascii=False))
        return 0
    rows = []
    for m in infos:
        price = f"${m.price.input:g} / ${m.price.output:g}" if m.price else "-"
        context = f"{m.context // 1000}k" if m.context else "-"
        rows.append([m.name, m.id, context, m.effort or "-", price])
    ctx.say(table(rows, ["name", "id", "context", "effort", "price in / out per M"]))
    ctx.say(ctx.style.dim(f"list of {shipped(ctx.env)['updated']}; get the newest with: imr models update"))
    return 0


def models_update(ctx: Ctx, args: argparse.Namespace) -> int:
    """Fetch the newest model list. It is used only if it checks out and is newer than the one in use."""
    import urllib.error
    import urllib.request

    from intelligent_model_router.models import install_update, shipped

    url = ctx.env.get("IMR_MODELS_URL") or MODELS_URL
    request = urllib.request.Request(url, headers={"User-Agent": "intelligent-model-router"})
    try:
        with urllib.request.urlopen(request, timeout=20) as reply:  # noqa: S310 - a fixed https address
            data = json.loads(reply.read(1_000_000))
    except urllib.error.HTTPError as err:
        hint = "the list is not published yet" if err.code == 404 else None
        raise CliError(f"could not fetch the model list: HTTP {err.code}", hint=hint) from None
    except (urllib.error.URLError, OSError, ValueError) as err:
        raise CliError(f"could not fetch the model list ({err})", hint="check your connection") from None
    before = shipped(ctx.env)["updated"]
    try:
        changed = install_update(data, ctx.env)
    except ValueError as err:
        raise CliError(f"the fetched list is not usable: {err}") from None
    if changed:
        ctx.say(f"Model list updated: {before} → {data['updated']}")
    else:
        ctx.say(f"The model list is up to date ({before}).")
    return 0
