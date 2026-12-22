"""`imr setup`: a few questions, a test on five prompts, and Claude Code ready to route.

imr setup                  scorer, profile, mode, model download or API key, status line, and which
                           Claude Code sessions to route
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
from typing import TYPE_CHECKING, Any

from intelligent_model_router.cli.base import USAGE, CliError, Ctx
from intelligent_model_router.cli.output import bar, percent, table
from intelligent_model_router.cli.terminal import Option
from intelligent_model_router.engine.score import Score
from intelligent_model_router.engine.source import DEFAULT_REVISION

if TYPE_CHECKING:
    from intelligent_model_router.config import LoadedConfig

MARK_BEGIN = "# >>> intelligent-model-router >>>"
MARK_END = "# <<< intelligent-model-router <<<"

SAMPLES = (
    "Fix the typo in the README heading.",
    "Move the database settings into environment variables and document them in the README.",
    "Write a unit test for the parse_date helper covering empty input and time zones.",
    "The login test passes locally but fails on CI about one run in five. Find out why and fix it.",
    "Design a rate limiter for our API gateway that holds across three regions and survives one going "
    "down, with the data model, the failure cases and a migration plan.",
)


def _stored(type_: str, conf: float, cx: float, raw: float, band: str, probs: tuple[float, ...]) -> Score:
    return Score(type_, conf, cx, raw, band, False, probs)


# What the pinned model says about SAMPLES, by model revision, so setup shows the five at once instead
# of loading the model for a few seconds (a still screen reads as "type something"). Routing them is
# still done live, with your settings. tests/test_engine_vectors.py checks these against the model.
SAMPLE_SCORES: dict[str, dict[str, Score]] = {
    DEFAULT_REVISION: dict(
        zip(
            SAMPLES,
            (
                _stored(
                    "writing_editing",
                    0.5883,
                    0.0472,
                    0.0725,
                    "trivial",
                    (0.7215, 0.2706, 0.0053, 0.0017, 0.0009),
                ),
                _stored(
                    "code_explain_review",
                    0.6588,
                    0.3311,
                    0.3635,
                    "simple",
                    (0.0815, 0.4803, 0.3463, 0.0864, 0.0054),
                ),
                _stored(
                    "testing", 0.9934, 0.4412, 0.4679, "moderate", (0.0151, 0.2716, 0.5487, 0.1557, 0.0089)
                ),
                _stored(
                    "debugging", 0.9939, 0.6476, 0.6474, "hard", (0.0095, 0.0687, 0.3328, 0.5008, 0.0883)
                ),
                _stored(
                    "architecture_planning",
                    0.9395,
                    0.9764,
                    0.9355,
                    "expert",
                    (0.0017, 0.0048, 0.011, 0.2148, 0.7678),
                ),
            ),
            strict=True,
        )
    )
}


class StoredScores:
    """An engine that answers from stored scores only (for SAMPLES), so nothing is loaded."""

    device = "stored"

    def __init__(self, scores: Mapping[str, Score]):
        self.scores = scores

    def score(self, text: str) -> Score:
        return self.scores[text]

    def score_many(self, texts, batch_size: int = 32) -> list[Score]:
        return [self.scores[t] for t in texts]

    def warm_up(self) -> None:
        pass


SCORERS = {
    "local": (
        "IMR-MODEL, on this machine (recommended)",
        "free and private: prompts never leave this computer; a one-time 840 MB download",
    ),
    "jev": (
        "jev, by TypeSafe",
        "no download; each prompt is sent to TypeSafe to be scored, $0.042 per million tokens",
    ),
    "decisions": (
        "OpenAI Decisions API (gpt-6-luna)",
        "no download; each prompt is sent to OpenAI to be scored, $0.10 per million tokens",
    ),
}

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
    p.add_argument(
        "--scorer", choices=list(SCORERS), help="local (default: IMR-MODEL on this machine), jev or decisions"
    )
    p.add_argument("--profile", help="best-quality, balanced, save-money, max-savings, or one of yours")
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
        help="route every Claude Code session in this terminal (`claude` runs `imr claude`); else asked",
    )
    p.add_argument("--no-download", action="store_true", help="do not download the model now (local scorer)")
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
    from intelligent_model_router.config import ConfigError, find_profile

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
    ctx.say("strongest. With IMR-MODEL it all runs on this machine, and your prompts go nowhere new.")
    ctx.say()

    try:
        current = ctx.config()
    except ConfigError as err:
        raise CliError(
            "your settings have problems; fix them first:\n" + "\n".join(f"  - {p}" for p in err.problems),
            3,
            hint="see them with: imr config show",
        ) from None

    # 1. what scores each prompt, and its key ------------------------------------------------------
    from intelligent_model_router.engine.remote import scorer_of

    scorer = args.scorer or scorer_of(current)
    if not args.scorer and asking:
        options = [Option(k, label, detail) for k, (label, detail) in SCORERS.items()]
        scorer = ctx.term.choose("What should score your prompts?", options, list(SCORERS).index(scorer))
    key_ready = scorer == "local" or _get_key(ctx, scorer, asking)
    ctx.say()

    # 2. the profile ---------------------------------------------------------------------------
    if args.profile:
        profile = _profile_name(ctx, args.profile)
    elif asking:
        profile = _pick_profile(ctx, current)
    else:
        profile = current.profile
    _show_profile(ctx, profile)

    # 3. the mode -------------------------------------------------------------------------------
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
            ctx.say(
                ctx.style.dim(
                    f"  Kept {find_profile(profile, ctx.env).label} with your own {', '.join(cleared)}."
                )
            )
        else:
            changes.update({"profile": profile, **dict.fromkeys(PROFILE_KEYS, UNSET)})
            if cleared:
                ctx.say(
                    ctx.style.dim(f"  Your own {', '.join(cleared)} will be cleared (the profile's apply).")
                )

    # 4. your own settings ------------------------------------------------------------------------
    if args.custom:
        changes = custom(ctx, current, profile, changes, asking)

    # 5. the model, when it runs here ---------------------------------------------------------------
    ctx.say()
    model_ready = _get_model(ctx, current, asking, args.no_download) if scorer == "local" else key_ready

    # 6. save, then try it on five prompts with the new settings ----------------------------------
    from intelligent_model_router.config import save

    if args.scope == "user":
        changes["scorer"] = scorer
    elif scorer != scorer_of(current):  # yours alone: a project file may not choose it
        save("user", {"scorer": scorer}, cwd=ctx.cwd, env=ctx.env)
    saved_path, loaded = save(args.scope, changes, cwd=ctx.cwd, env=ctx.env)  # type: ignore[arg-type]
    ctx.say(f"{s.ok('✓')} Saved to {saved_path}")
    _self_test(ctx, loaded, model_ready=model_ready)

    # 7. Claude Code: the status line, then which sessions imr routes -------------------------------
    ctx.say()
    _offer_status_line(ctx, args.statusline, asking)
    everywhere = _offer_alias(ctx, args.alias, asking)

    # 8. what next --------------------------------------------------------------------------------
    ctx.say()
    ctx.say(s.bold("Ready."))
    if everywhere:
        rows = [["claude", "Claude Code with routing (in a new terminal)"]]
    else:
        rows = [["imr claude", "start Claude Code with routing"]]
    for binary, command, name in (("codex", "imr codex", "Codex"), ("agy", "imr antigravity", "Antigravity")):
        if shutil.which(binary, path=ctx.env.get("PATH")):
            rows.append([command, f"start {name} with routing"])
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


def _profile_name(ctx: Ctx, text: str) -> str:
    from intelligent_model_router.cli.profiles import _known

    return _known(ctx, text)


CUSTOM = "\0custom"
IMPORT = "\0import"


def _pick_profile(ctx: Ctx, current: LoadedConfig) -> str:
    """The profile menu: the built-in ones, yours, then make your own or bring one from another computer."""
    from intelligent_model_router.cli.profiles import import_profile, make_profile
    from intelligent_model_router.config import ConfigError, builtin_profiles, profiles

    while True:
        every = profiles(ctx.env)
        options = [Option(n, p.label + (" (yours)" if p.path else ""), p.summary) for n, p in every.items()]
        options.append(
            Option(CUSTOM, "Custom…", "make your own: shape the tiers and watch the cost as you go")
        )
        options.append(
            Option(IMPORT, "Import a shared profile…", "paste a share code, or give a profile file")
        )
        names = list(every)
        at = names.index(current.profile) if current.profile in names else 0
        choice = ctx.term.choose("How should prompts be shared between models?", options, at)
        if choice not in (CUSTOM, IMPORT):
            return choice
        try:
            if choice == CUSTOM:
                start = every.get(current.profile) or builtin_profiles()["balanced"]
                made = make_profile(ctx, current, start)
            else:
                source = ctx.term.ask(
                    "Paste the share code (imr1.…) or the path of a profile file:",
                    check=lambda t: None if t.strip() else "paste the code, or give a file",
                )
                made = import_profile(ctx, source)
        except (CliError, ConfigError) as err:
            hint = f" ({err.hint})" if isinstance(err, CliError) and err.hint else ""
            problems = err.problems if isinstance(err, ConfigError) else [f"{err}{hint}"]
            for problem in problems:
                ctx.warn(problem)
            made = None
        if made is not None:
            return made.name
        ctx.say()


def _show_profile(ctx: Ctx, name: str) -> None:
    from intelligent_model_router.config import find_profile, shares

    p = find_profile(name, ctx.env)
    ctx.say(f"  {ctx.style.bold(p.label)}: {p.summary}")
    for model, share in shares(p.config["tiers"]):
        ctx.say(f"    {model:<7} {percent(share):>4} {ctx.style.accent(bar(share, 24))}")


def _get_key(ctx: Ctx, scorer: str, asking: bool) -> bool:
    """Make sure jev or the Decisions API has a key: from the environment, keys.env, or typed now."""
    from intelligent_model_router.engine.remote import SERVICES, find_key, save_key

    service = SERVICES[scorer]
    s = ctx.style
    found = find_key(scorer, ctx.env)
    if found is not None:
        ctx.say(f"{s.ok('✓')} Using your {service.company} API key from {found[1]}.")
        return True
    later = (
        f"Until there is a key, every prompt goes to your default model. Set {service.key_var}, "
        "or run imr setup again."
    )
    if not asking:
        ctx.warn(f"no {service.company} API key (get one at {service.key_page})")
        ctx.say(s.dim(later))
        return False
    ctx.say(f"  Get a key at {s.accent(service.key_page)}")
    while True:
        key = ctx.term.secret(f"Paste your {service.company} API key (it is not shown; Enter to skip):")
        if not key:
            ctx.say(s.dim(f"Skipped. {later}"))
            return False
        try:
            path = save_key(scorer, key, ctx.env)
        except ValueError as err:
            ctx.warn(str(err))
            continue
        ctx.say(f"{s.ok('✓')} Saved to {path}, readable by you alone.")
        return True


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


def stored_sample_scores(config) -> Mapping[str, Score] | None:
    """SAMPLES' scores when the model in use is one they were stored for (the pinned one), else None."""
    from intelligent_model_router.engine import ModelSource
    from intelligent_model_router.engine.remote import scorer_of

    source = ModelSource.from_config(config["model_source"])
    if scorer_of(config) != "local" or source.path or source.repo != ModelSource().repo:
        return None
    return SAMPLE_SCORES.get(source.revision)


def _self_test(ctx: Ctx, config, *, model_ready: bool) -> None:
    stored = stored_sample_scores(config)
    if stored is None and not model_ready:
        return
    from intelligent_model_router.engine.remote import SERVICES, scorer_of

    scorer = scorer_of(config)
    by = f", scored by {SERVICES[scorer].label}" if scorer in SERVICES else ""
    ctx.say()
    ctx.say(ctx.style.bold(f"A test on five prompts, with your settings{by}:"))
    try:
        if stored is not None:
            router = ctx.router(config=config, log=False, engine=StoredScores(stored))
        else:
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
        find_profile,
        format_tiers,
        model_table,
        parse_tiers,
    )

    if not asking:
        return changes
    base = find_profile(profile, ctx.env).config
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


def _our_status_line_args(line: object) -> list[str] | None:
    """What follows `statusline` in a status line setup added, or None when it is not one of ours.

    Setup adds `<imr> statusline`, or `<imr> statusline --wrap '<your own command>'` when you had one.
    """
    command = line.get("command") if isinstance(line, dict) else None
    if not isinstance(command, str):
        return None
    try:
        parts = shlex.split(command)
    except ValueError:
        return None
    if "statusline" not in parts:
        return None
    at = parts.index("statusline")
    head, rest = parts[:at], parts[at + 1 :]
    if not any("imr" in p or "intelligent_model_router" in p for p in head):
        return None
    if rest and not (len(rest) == 2 and rest[0] == "--wrap" and rest[1].strip()):
        return None
    return rest


def is_our_status_line(line: object) -> bool:
    """Whether Claude Code's status line is one setup added (`.../imr statusline`, maybe wrapping yours)."""
    return _our_status_line_args(line) is not None


def wrapped_status_line(line: object) -> str | None:
    """Your own status line command, when setup wrapped it; None otherwise."""
    rest = _our_status_line_args(line)
    return rest[1] if rest else None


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
    if existing and is_our_status_line(existing):
        ctx.say(f"{ctx.style.ok('✓')} Claude Code's status bar shows where each prompt went.")
        return
    if existing:
        _wrap_your_status_line(ctx, path, data, command, wanted, asking)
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


def _wrap_your_status_line(
    ctx: Ctx, path: Path, data: dict, command: str, wanted: bool | None, asking: bool
) -> None:
    """You have a status line of your own. It shows the model Claude Code asks for, which routing
    changes; with your yes, imr runs your command with the model that answered and adds its line."""
    existing = data["statusLine"]
    yours = existing.get("command") if isinstance(existing, dict) else None
    if not isinstance(yours, str) or not yours.strip() or existing.get("type", "command") != "command":
        ctx.say(ctx.style.dim("You have your own status line, so it was left alone."))
        return
    if wanted is None and asking:
        ctx.say("Your status bar shows the model Claude Code asks for, not the one that answers.")
        wanted = ctx.term.confirm(
            "Show the model that answered in it, with imr's line under it? Your script is not changed.",
            default=True,
        )
    if not wanted:
        ctx.say(
            ctx.style.dim(
                "You have your own status line, so it was left alone. To show routing in it: "
                "imr setup --statusline"
            )
        )
        return
    data["statusLine"] = {**existing, "command": f"{command} --wrap {shlex.quote(yours)}"}
    _write_json(path, data)
    ctx.say(
        f"{ctx.style.ok('✓')} Your status line now shows the model that answered "
        f"(imr uninstall-hooks puts it back as it was)."
    )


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


def _offer_alias(ctx: Ctx, wanted: bool | None, asking: bool) -> bool:
    """The last question: route only `imr claude`, or every Claude Code session started in a terminal
    (an alias makes `claude` mean `imr claude`). True when every session is routed."""
    s = ctx.style
    found = rc_file(ctx.env, imr_command(ctx))
    if found is None:
        if wanted:
            ctx.warn(
                "your shell is not one setup knows (zsh, bash, fish); add an alias for `imr claude` yourself"
            )
        return False
    path, line = found
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    has = MARK_BEGIN in text and MARK_END in text
    if wanted is None and asking:
        options = [
            Option(False, "Only when I start it with `imr claude`", "plain `claude` stays as it is"),
            Option(True, "Every Claude Code session in my terminal", f"adds an alias to {path}"),
        ]
        wanted = ctx.term.choose("Which Claude Code sessions should imr route?", options, 1 if has else 0)
    if wanted is None:  # --yes without --alias or --no-alias: leave it as it is
        wanted = has
    if wanted and has:
        ctx.say(f"{s.ok('✓')} Every session: `claude` already means `imr claude` (in {path}).")
    elif wanted:
        block = f"\n{MARK_BEGIN}\n{line}\n{MARK_END}\n"
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(block)
        ctx.say(f"{s.ok('✓')} Every session: alias added to {path}; open a new terminal for it to work.")
    elif has:
        _remove_alias(path, text)
        ctx.say(f"{s.ok('✓')} Only `imr claude`: took the `claude` alias out of {path}; open a new terminal.")
    else:
        ctx.say(s.dim("Start it with `imr claude` (plain `claude` stays unrouted)."))
    return wanted


def _remove_alias(path: Path, text: str) -> None:
    start = text.index(MARK_BEGIN)
    end = text.index(MARK_END) + len(MARK_END)
    before, after = text[:start].rstrip("\n"), text[end:].lstrip("\n")
    path.write_text((before + "\n" if before else "") + after, encoding="utf-8")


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

        yours = wrapped_status_line(line)
        if yours is not None:
            data["statusLine"] = {**line, "command": yours}
            ctx.say(f"Put your own status line back in {path}")
        else:
            del data["statusLine"]
            ctx.say(f"Removed the status line from {path}")
        write_file(path, data)
        did = True
    found = rc_file(ctx.env)
    if found:
        rc = found[0]
        text = rc.read_text(encoding="utf-8") if rc.exists() else ""
        if MARK_BEGIN in text and MARK_END in text:
            _remove_alias(rc, text)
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
