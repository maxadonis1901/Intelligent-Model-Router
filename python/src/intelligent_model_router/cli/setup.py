"""`imr setup`: a few questions, a test on five prompts, and Claude Code ready to route.

imr setup                  profile, mode, model download, status line, optional `claude` alias
imr setup --custom         the same, then your own tiers, type limits, default model and log
imr setup --yes            take the defaults (or the flags given) without asking
imr uninstall-hooks        take out what setup added outside imr's own files (status line, alias)

Nothing outside imr's own settings is changed without asking first, and nothing already there is
replaced: a status line you have stays yours.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import shutil
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from intelligent_model_router.cli.base import USAGE, CliError, Ctx
from intelligent_model_router.cli.output import bar, percent, table
from intelligent_model_router.cli.terminal import Option

MARK_BEGIN = "# >>> intelligent-model-router >>>"
MARK_END = "# <<< intelligent-model-router <<<"

SAMPLES = (
    "Fix the typo in the README heading.",
    "Add a --verbose flag to the CLI that prints each file as it is processed.",
    "The login test passes locally but fails on CI about one run in five. Find out why and fix it.",
    "Refactor the payment module so refunds and partial captures share one code path, keeping the API.",
    "Design a rate limiter for our API gateway that holds across three regions and survives one going "
    "down, with the data model, the failure cases and a migration plan.",
)

MODES = {
    "proxy": ("Route every prompt", "each prompt you type goes to the model it needs (recommended)"),
    "shadow": ("Try it first, change nothing", "Claude Code works as now; imr logs what it would do"),
    "launcher": ("Route once per session", "your first prompt picks the model for the whole session"),
}


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser(
        "setup",
        aliases=["init"],
        help="set up routing for Claude Code in a minute",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--profile", help="best-quality, balanced, save-money or max-savings")
    p.add_argument("--mode", choices=list(MODES), help="proxy (default), shadow or launcher")
    p.add_argument("--custom", action="store_true", help="also set your own tiers, limits and log")
    p.add_argument(
        "--statusline",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="show the routed model in Claude Code's status bar (asked if not given)",
    )
    p.add_argument(
        "--alias",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="make `claude` mean `imr claude` in your shell (asked if not given)",
    )
    p.add_argument("--no-download", action="store_true", help="do not download the model now")
    p.add_argument(
        "--project",
        dest="scope",
        action="store_const",
        const="project",
        default="user",
        help="save the profile and mode for this folder, not just for you",
    )
    p.add_argument("-y", "--yes", action="store_true", help="do not ask; use the defaults and the flags")
    p.set_defaults(run=setup)

    p = sub.add_parser("uninstall-hooks", help="remove the status line and alias that setup added")
    p.set_defaults(run=uninstall_hooks)


# ---------------------------------------------------------------------------------- setup


def setup(ctx: Ctx, args: argparse.Namespace) -> int:
    from intelligent_model_router.config import ConfigError, profiles

    asking = not args.yes
    if asking and not ctx.interactive and not _piped_answers(ctx):
        raise CliError(
            "setup asks questions, but this is not a terminal",
            USAGE,
            hint="answer with flags and --yes, e.g.: imr setup --yes --profile balanced",
        )
    s = ctx.style
    ctx.say(s.bold("Intelligent Model Router"))
    ctx.say("Sends each prompt to the model it needs: easy ones to a small, cheap model, hard ones to the")
    ctx.say("strongest. It runs on this machine; your prompts go nowhere new.")
    ctx.say()

    try:
        current = ctx.config()
    except ConfigError as err:
        raise CliError(
            "your settings have problems; fix them first:\n" + "\n".join(f"  - {p}" for p in err.problems),
            3,
            hint="see them with: imr config show",
        ) from None

    # 1. the profile ---------------------------------------------------------------------------
    names = list(profiles())
    if args.profile:
        profile = _profile_name(args.profile)
    elif asking:
        options = [Option(n, p.label, p.summary) for n, p in profiles().items()]
        profile = ctx.term.choose(
            "How should prompts be shared between models?", options, names.index(current.profile)
        )
    else:
        profile = current.profile
    _show_profile(ctx, profile)

    # 2. the mode -------------------------------------------------------------------------------
    mode = args.mode or current.get("mode", "proxy")
    if not args.mode and asking:
        options = [Option(k, label, detail) for k, (label, detail) in MODES.items()]
        mode = ctx.term.choose("How should Claude Code be routed?", options, list(MODES).index(mode))

    changes: dict[str, Any] = {"mode": mode}
    from intelligent_model_router.config import PROFILE_KEYS, UNSET, read_file, scope_path

    path = scope_path(args.scope, cwd=ctx.cwd, env=ctx.env)
    mine = read_file(path)
    if profile != current.profile or mine.get("profile") != profile:
        cleared = [k for k in PROFILE_KEYS if k in mine]
        if (
            cleared
            and asking
            and not ctx.term.confirm(
                f"Switching profile clears your own {', '.join(cleared)}. Go ahead?", default=False
            )
        ):
            profile = current.profile
            ctx.say(ctx.style.dim(f"  Kept {profiles()[profile].label} with your own {', '.join(cleared)}."))
        else:
            changes.update({"profile": profile, **dict.fromkeys(PROFILE_KEYS, UNSET)})
            if cleared:
                ctx.say(
                    ctx.style.dim(f"  Your own {', '.join(cleared)} will be cleared (the profile's apply).")
                )

    # 3. your own settings ------------------------------------------------------------------------
    if args.custom:
        changes = custom(ctx, current, profile, changes, asking)

    # 4. the model --------------------------------------------------------------------------------
    ctx.say()
    model_ready = _get_model(ctx, current, asking, args.no_download)

    # 5. save, then try it on five prompts with the new settings ----------------------------------
    from intelligent_model_router.config import save

    saved_path, loaded = save(args.scope, changes, cwd=ctx.cwd, env=ctx.env)  # type: ignore[arg-type]
    ctx.say(f"{s.ok('✓')} Saved to {saved_path}")
    if model_ready:
        _self_test(ctx, loaded)

    # 6. Claude Code: the status line and the alias ------------------------------------------------
    ctx.say()
    _offer_status_line(ctx, args.statusline, asking)
    if mode != "launcher" or args.alias:
        _offer_alias(ctx, args.alias, asking)

    # 7. what next --------------------------------------------------------------------------------
    ctx.say()
    ctx.say(s.bold("Ready."))
    rows = [["imr claude", "start Claude Code with routing"]]
    if mode == "shadow":
        rows.append(["imr report", "what routing would have done and saved, after a few sessions"])
        rows.append(["imr config set mode proxy", "start routing for real"])
    else:
        rows.append(["imr status", "where the last prompts went"])
        rows.append(["imr pin opus · imr unpin", "one model for a while, then routing again"])
    rows.append(['imr route "…"', "where any prompt would go, and why"])
    rows.append(["imr doctor", "check the setup"])
    ctx.say(table([[s.accent(a), b] for a, b in rows]))
    return 0


def _piped_answers(ctx: Ctx) -> bool:
    # Answers piped in (a test, or `yes '' | imr setup`) are fine; a closed stdin is not.
    if getattr(ctx.inp, "closed", False):
        return False
    readable = getattr(ctx.inp, "readable", None)
    try:
        return bool(readable and readable())
    except (OSError, ValueError):
        return False


def _profile_name(text: str) -> str:
    from intelligent_model_router.config import profiles

    name = text.strip().lower().replace(" ", "-").replace("_", "-")
    if name not in profiles():
        raise CliError(f"no profile named '{text}'", USAGE, hint="profiles: " + ", ".join(profiles()))
    return name


def _show_profile(ctx: Ctx, name: str) -> None:
    from intelligent_model_router.config import profiles, shares

    p = profiles()[name]
    ctx.say(f"  {ctx.style.bold(p.label)}: {p.summary}")
    for model, share in shares(p.config["tiers"]):
        ctx.say(f"    {model:<7} {percent(share):>4} {ctx.style.accent(bar(share, 24))}")


def _get_model(ctx: Ctx, config, asking: bool, skip: bool) -> bool:
    from intelligent_model_router.engine import ModelError, ModelSource, engine_kind, is_cached, resolve

    if engine_kind() == "fake":
        return True
    source = ModelSource.from_config(config["model_source"])
    if is_cached(source) is not None:
        ctx.say(f"{ctx.style.ok('✓')} The model is here.")
        return True
    if skip or (asking and not ctx.term.confirm("Download the model now? About 840 MB, once.", default=True)):
        ctx.say(ctx.style.dim("Skipped; it downloads at the first prompt, or now with: imr download"))
        return False
    try:
        resolve(source, progress=True)
    except ModelError as err:
        ctx.warn(f"the model could not be downloaded: {err}")
        ctx.say(ctx.style.dim("Setup goes on; try again later with: imr download"))
        return False
    ctx.say(f"{ctx.style.ok('✓')} Downloaded.")
    return True


def _self_test(ctx: Ctx, config) -> None:
    ctx.say()
    ctx.say(ctx.style.bold("A test on five prompts, with your settings:"))
    try:
        router = ctx.router(config=config, log=False)
        routes = router.route_many(list(SAMPLES))
    except Exception as err:  # noqa: BLE001 - setup still finishes; doctor says more
        ctx.warn(f"the test could not run: {err}")
        return
    from intelligent_model_router.cli.output import shorten

    rows = [
        [
            ctx.style.accent(r.model),
            f"{r.level} {r.score:.2f}" if r.score is not None else "-",
            shorten(p, 64),
        ]
        for p, r in zip(SAMPLES, routes, strict=True)
    ]
    ctx.say(table(rows))
    router.unload()


# ---------------------------------------------------------------------------------- --custom


def custom(ctx: Ctx, current, profile: str, changes: dict, asking: bool) -> dict:
    """Your own tiers, a floor for security prompts, the default model and the log, on top of `profile`."""
    from intelligent_model_router.config import (
        ConfigError,
        changes_between,
        format_tiers,
        model_table,
        parse_tiers,
        profiles,
    )

    if not asking:
        return changes
    base = profiles()[profile].config
    tiers_now = current["tiers"] if profile == current.profile else base["tiers"]
    names = model_table(current.data).names()
    out = dict(changes)
    ctx.say()
    ctx.say(ctx.style.bold("Your own settings") + ctx.style.dim("  (Enter keeps what is shown)"))

    def tiers_ok(text: str) -> str | None:
        try:
            parse_tiers(text)
        except ConfigError as err:
            return "; ".join(err.problems)
        return None

    text = ctx.term.ask(
        "Tiers, easiest prompts first:", default=format_tiers(tiers_now).replace(" · ", ", "), check=tiers_ok
    )
    tiers = parse_tiers(text)
    if tiers != tiers_now:
        out["tiers"] = tiers

    floors = [Option(None, "no floor", "security prompts are routed like any other")]
    floors += [Option(n, f"at least {n}") for n in names]
    security = (base.get("types") or {}).get("security", {}).get("min_model")
    floor = ctx.term.choose(
        "Security prompts never below:", floors, ([None, *names]).index(security) if security in names else 0
    )
    if floor != security:
        out["types"] = {"security": {"min_model": floor} if floor else None}

    default_now = current["default_model"]
    default = ctx.term.choose(
        "If the model cannot run, use:",
        [Option(n, n) for n in names],
        names.index(default_now) if default_now in names else 0,
    )
    if default != default_now:
        out["default_model"] = default

    log_now = bool(current["log"]["enabled"])
    log = ctx.term.confirm(
        "Keep a log of decisions (scores and models, no prompt text) for imr why and imr report?",
        default=log_now,
    )
    if log != log_now:
        out["log"] = {"enabled": log}

    shown = {k: v for k, v in out.items() if not _is_unset(v)}
    review = changes_between({}, shown)
    if review:
        ctx.say(ctx.style.dim("To save: " + "; ".join(review)))
    return out


def _is_unset(value: Any) -> bool:
    from intelligent_model_router.config import UNSET

    return value is UNSET


# ---------------------------------------------------------------------------------- status line


def claude_settings_path(env: Mapping[str, str] | None = None) -> Path:
    """Claude Code's own settings file (its folder can be moved with CLAUDE_CONFIG_DIR)."""
    env = os.environ if env is None else env
    folder = (
        Path(env["CLAUDE_CONFIG_DIR"]).expanduser()
        if env.get("CLAUDE_CONFIG_DIR")
        else Path.home() / ".claude"
    )
    return folder / "settings.json"


def imr_command(ctx: Ctx) -> str:
    """How Claude Code should run imr: by full path, since its shell may not have imr's folder on PATH."""
    found = shutil.which("imr", path=ctx.env.get("PATH"))
    if found:
        return shlex.quote(found)
    script = Path(sys.argv[0])
    if script.name == "imr" and script.exists():
        return shlex.quote(str(script.resolve()))
    return f"{shlex.quote(sys.executable)} -m intelligent_model_router.cli"


def is_our_status_line(line: object) -> bool:
    """Whether Claude Code's status line is the one setup adds (`.../imr statusline`)."""
    command = line.get("command") if isinstance(line, dict) else None
    if not isinstance(command, str):
        return False
    parts = command.split()
    return (
        bool(parts)
        and parts[-1] == "statusline"
        and ("imr" in command or "intelligent_model_router" in command)
    )


def _offer_status_line(ctx: Ctx, wanted: bool | None, asking: bool) -> None:
    path = claude_settings_path(ctx.env)
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (OSError, ValueError) as err:
        ctx.warn(f"{path} cannot be read ({err}); the status line was not added")
        return
    if not isinstance(data, dict):
        ctx.warn(f"{path} is not a JSON object; the status line was not added")
        return
    existing = data.get("statusLine")
    command = f"{imr_command(ctx)} statusline"
    if existing:
        if is_our_status_line(existing):
            ctx.say(f"{ctx.style.ok('✓')} Claude Code's status bar shows where each prompt went.")
        else:
            ctx.say(
                ctx.style.dim(
                    f"You have your own status line, so it was left alone. To show routing, "
                    f"call `{command}` from it."
                )
            )
        return
    if wanted is None:
        wanted = asking and ctx.term.confirm(
            "Show the routed model in Claude Code's status bar? (imr · opus · hard 0.71 · debugging)",
            default=True,
        )
    if not wanted:
        return
    data["statusLine"] = {"type": "command", "command": command, "padding": 0}
    _write_json(path, data)
    ctx.say(f"{ctx.style.ok('✓')} Status line added to {path}")


def _write_json(path: Path, data: dict) -> None:
    from intelligent_model_router.config import write_file

    if path.exists():
        backup = path.with_name(path.name + ".before-imr")
        if not backup.exists():
            shutil.copy2(path, backup)  # the first time only: the file as it was before imr touched it
    write_file(path, data)


# ---------------------------------------------------------------------------------- alias


def rc_file(env: Mapping[str, str], imr: str = "imr") -> tuple[Path, str] | None:
    """The shell's startup file and the alias line for it; None for a shell we do not know.

    `imr` is how to run imr (a quoted full path from `imr_command`), so the alias works even when
    imr's folder is not on the shell's PATH.
    """
    home = Path(env.get("HOME") or Path.home())
    shell = Path(env.get("SHELL", "")).name
    if shell == "zsh":
        return Path(env.get("ZDOTDIR") or home) / ".zshrc", f'alias claude="{imr} claude"'
    if shell == "bash":
        rc = ".bash_profile" if sys.platform == "darwin" else ".bashrc"
        return home / rc, f'alias claude="{imr} claude"'
    if shell == "fish":
        return home / ".config" / "fish" / "config.fish", f'alias claude "{imr} claude"'
    return None


def _offer_alias(ctx: Ctx, wanted: bool | None, asking: bool) -> None:
    found = rc_file(ctx.env, imr_command(ctx))
    if found is None:
        if wanted:
            ctx.warn(
                "your shell is not one setup knows (zsh, bash, fish); add an alias for `imr claude` yourself"
            )
        return
    path, line = found
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    if MARK_BEGIN in text:
        ctx.say(f"{ctx.style.ok('✓')} `claude` already means `imr claude` (in {path}).")
        return
    if wanted is None:
        wanted = asking and ctx.term.confirm(
            "Make `claude` start Claude Code with routing (an alias in your shell)?", default=False
        )
    if not wanted:
        ctx.say(ctx.style.dim("Start it with `imr claude` (plain `claude` stays unrouted)."))
        return
    block = f"\n{MARK_BEGIN}\n{line}\n{MARK_END}\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(block)
    ctx.say(f"{ctx.style.ok('✓')} Alias added to {path}; open a new terminal for it to work.")


# ---------------------------------------------------------------------------------- uninstall


def uninstall_hooks(ctx: Ctx, args: argparse.Namespace) -> int:
    """Take out the status line and the alias setup added. imr's own settings and the model stay."""
    did = False
    path = claude_settings_path(ctx.env)
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (OSError, ValueError):
        data = {}
    line = data.get("statusLine") if isinstance(data, dict) else None
    if is_our_status_line(line):
        from intelligent_model_router.config import write_file

        del data["statusLine"]
        write_file(path, data)
        ctx.say(f"Removed the status line from {path}")
        did = True
    found = rc_file(ctx.env)
    if found:
        rc = found[0]
        text = rc.read_text(encoding="utf-8") if rc.exists() else ""
        if MARK_BEGIN in text and MARK_END in text:
            start = text.index(MARK_BEGIN)
            end = text.index(MARK_END) + len(MARK_END)
            before, after = text[:start].rstrip("\n"), text[end:].lstrip("\n")
            rc.write_text((before + "\n" if before else "") + after, encoding="utf-8")
            ctx.say(f"Removed the `claude` alias from {rc}; open a new terminal for it to go.")
            did = True
    if not did:
        ctx.say("Nothing to remove.")
    from intelligent_model_router.config import state_dir, user_config_path

    ctx.say(
        ctx.style.dim(
            f"Your settings ({user_config_path(ctx.env)}) and state ({state_dir(ctx.env)}) stay; "
            "delete them to remove everything."
        )
    )
    return 0
