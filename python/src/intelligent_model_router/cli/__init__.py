"""The `imr` command.

Start with `imr setup`. Then `imr claude` runs Claude Code with each prompt sent to the model it needs;
`imr codex` and `imr antigravity` do the same for OpenAI's Codex and Google's Antigravity.
Every command takes --help.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from intelligent_model_router.cli.base import (
    EXIT_CODES,
    INTERRUPTED,
    MODEL,
    PROXY,
    SETTINGS,
    USAGE,
    CliError,
    Ctx,
)

GROUPS = (
    ("Start", ("setup", "claude", "codex", "antigravity", "connect", "doctor")),
    ("While you work", ("status", "on", "off", "pin", "unpin", "run")),
    ("Prompts", ("route", "score", "test", "why", "report")),
    ("Settings", ("settings", "config", "profile", "tiers", "types", "rules", "fallback", "models")),
    (
        "Running parts",
        ("proxy", "openai", "gemini", "serve", "mcp", "plugin", "download", "statusline", "uninstall-hooks"),
    ),
)


# Everything after these is the tool's own, options included (`imr claude -p "fix it"`, `imr codex --help`);
# argparse would take those options as its own.
LAUNCHERS = {"claude": "claude_args", "codex": "tool_args", "antigravity": "tool_args", "agy": "tool_args"}


def parser() -> argparse.ArgumentParser:
    from intelligent_model_router import __version__
    from intelligent_model_router.cli import (
        antigravity,
        codex,
        connect,
        doctor,
        gemini,
        openai,
        page,
        plugin,
        profiles,
        proxyctl,
        scoring,
        serve,
        settings,
        setup,
    )

    p = argparse.ArgumentParser(
        prog="imr",
        description="Intelligent Model Router: send each prompt to the model it needs.",
        epilog=_epilog(),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--version", action="version", version=f"imr {__version__}")
    sub = p.add_subparsers(dest="command", metavar="COMMAND")
    tools = (codex, antigravity, connect, openai, gemini)
    for module in (setup, proxyctl, *tools, scoring, page, settings, profiles, serve, plugin, doctor):
        module.register(sub)
    p.usage = "imr COMMAND [options]   (imr COMMAND --help for each)"
    return p


def _epilog() -> str:
    lines = ["commands:"]
    for title, names in GROUPS:
        lines.append(f"  {title + ':':<16}{', '.join(names)}")
    lines += ["", "exit codes:"]
    lines += [f"  {code:<4}{text}" for code, text in EXIT_CODES.items()]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None, ctx: Ctx | None = None) -> int:
    """Run one command and return its exit code (see EXIT_CODES)."""
    ctx = ctx or Ctx()
    argv = list(sys.argv[1:] if argv is None else argv)
    p = parser()
    try:
        if argv and argv[0] in LAUNCHERS:
            args = p.parse_args(argv[:1])
            setattr(args, LAUNCHERS[argv[0]], argv[1:])
        else:
            args = p.parse_args(argv)
    except SystemExit as stop:  # --help, --version, or a wrong command line (argparse says why)
        return int(stop.code or 0) if isinstance(stop.code, int | None) else USAGE
    if not getattr(args, "run", None):
        return _intro(ctx)
    return run(ctx, args)


def run(ctx: Ctx, args: argparse.Namespace) -> int:
    from intelligent_model_router.cli.terminal import NoAnswer
    from intelligent_model_router.config import ConfigError
    from intelligent_model_router.engine import ModelError
    from intelligent_model_router.proxy import ProxyError

    e = ctx.estyle
    try:
        return int(args.run(ctx, args) or 0)
    except CliError as err:
        _error(ctx, str(err), err.hint)
        return err.code
    except ConfigError as err:
        ctx.err.write(f"{e.bad('imr:')} your settings have {_n(len(err.problems), 'problem')}:\n")
        for problem in err.problems:
            ctx.err.write(f"  - {problem}\n")
        ctx.err.write(f"  {e.dim('→ see where each setting comes from: imr config show --origin')}\n")
        return SETTINGS
    except ModelError as err:
        _error(ctx, str(err), "check with: imr doctor")
        return MODEL
    except ProxyError as err:
        _error(ctx, str(err), "check with: imr doctor")
        return PROXY
    except NoAnswer:
        _error(
            ctx,
            "the input ended before the question was answered",
            "use flags (see --help) to run it unattended",
        )
        return USAGE
    except KeyboardInterrupt:
        ctx.err.write("\n")
        return INTERRUPTED
    except BrokenPipeError:
        # The reader went away (`imr report | head`). Point stdout at nothing so the exit does not complain.
        _quiet_stdout()
        return 0


def _error(ctx: Ctx, message: str, hint: str | None) -> None:
    e = ctx.estyle
    ctx.err.write(f"{e.bad('imr:')} {message}\n")
    if hint:
        ctx.err.write(f"  {e.dim('→ ' + hint)}\n")
    ctx.err.flush()


def _n(count: int, word: str) -> str:
    return f"{count} {word}{'s' * (count != 1)}"


def _intro(ctx: Ctx) -> int:
    from intelligent_model_router.config import user_config_path

    s = ctx.style
    ctx.say(f"{s.bold('imr')}: send each prompt to the model it needs.")
    ctx.say()
    if not user_config_path(ctx.env).exists():
        ctx.say(f"  New here? Run {s.accent('imr setup')}; it takes about a minute.")
    else:
        ctx.say(f"  {s.accent('imr claude')}   Claude Code with routing")
        ctx.say(s.dim("               (imr codex and imr antigravity route those the same way)"))
        ctx.say(f"  {s.accent('imr status')}   where the last prompts went")
        ctx.say(f"  {s.accent('imr doctor')}   check the setup")
    ctx.say()
    ctx.say(_epilog())
    return 0


def _quiet_stdout() -> None:
    import os

    try:
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
    except (OSError, ValueError):
        pass


def console() -> None:
    """The `imr` script."""
    sys.exit(main())
