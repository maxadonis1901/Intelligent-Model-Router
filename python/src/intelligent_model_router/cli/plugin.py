"""`imr mcp` (the MCP server) and `imr plugin` (the Claude Code plugin that runs it).

The plugin gives Claude Code the router's tools (score and route a prompt, show and change the
settings), a skill that says when to use them, and three subagents that run a task on Haiku, Sonnet or
Opus. Installing it runs Claude Code's own `claude plugin install`, for this project unless --user is
given: it is written to the project's .claude/settings.json, so everyone working in the project gets the
plugin once that file is committed, and nothing changes in other projects.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
from pathlib import Path

from intelligent_model_router.cli.base import FAILED, OK, USAGE, CliError, Ctx

PLUGIN = "intelligent-model-router"
MARKETPLACE = "sherwinvishesh/Intelligent-Model-Router"


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser(
        "mcp",
        help="run the MCP server on stdin and stdout (Claude Code's plugin starts it)",
        description="Run the router as an MCP server over stdio: tools to score and route prompts and "
        "to read and change the settings. An MCP client starts this; it is not for typing into.",
    )
    p.set_defaults(run=mcp)

    p = sub.add_parser(
        "plugin",
        help="add the Claude Code plugin, or remove it",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    actions = p.add_subparsers(dest="action", metavar="ACTION", required=True)
    for name, text in (("install", "add the plugin to Claude Code"), ("remove", "remove the plugin")):
        a = actions.add_parser(name, help=text, description=text)
        where = a.add_mutually_exclusive_group()
        where.add_argument(
            "--local",
            action="store_true",
            help="for this project, on this machine only (.claude/settings.local.json, not shared)",
        )
        where.add_argument(
            "--user", action="store_true", help="for every project you open (your own Claude Code settings)"
        )
        if name == "install":
            a.add_argument(
                "--from",
                dest="source",
                metavar="SOURCE",
                default=MARKETPLACE,
                help=f"owner/repo, a git URL or a folder holding the plugin (default: {MARKETPLACE})",
            )
        a.add_argument("--print", action="store_true", help="print the Claude Code command; don't run it")
        a.set_defaults(run=plugin)


def mcp(ctx: Ctx, args: argparse.Namespace) -> int:
    from intelligent_model_router.mcp import run_stdio

    return run_stdio(env=ctx.env)


def plugin(ctx: Ctx, args: argparse.Namespace) -> int:
    scope = "user" if args.user else "local" if args.local else "project"
    if args.action == "install":
        source = _source(ctx, args.source)
        command = ["claude", "plugin", "install", PLUGIN, "--marketplace", source, "--scope", scope]
    else:
        command = ["claude", "plugin", "uninstall", PLUGIN, "--scope", scope]
    if args.print:
        ctx.say(" ".join(_quote(c) for c in command))
        return OK

    claude = shutil.which("claude", path=ctx.env.get("PATH"))
    if not claude:
        raise CliError(
            "Claude Code (the `claude` command) is not installed or not on PATH",
            FAILED,
            hint="install it: https://docs.claude.com/en/docs/claude-code",
        )
    if args.action == "install" and not shutil.which("imr", path=ctx.env.get("PATH")):
        ctx.warn(
            "`imr` is not on PATH, so Claude Code cannot start the plugin's tools. Install it where "
            "every shell finds it (pipx install intelligent-model-router), then restart Claude Code."
        )
    ctx.out.flush()
    try:
        done = subprocess.run([claude, *command[1:]], cwd=ctx.cwd, env=dict(ctx.env), check=False)
    except OSError as err:
        raise CliError(f"could not run Claude Code: {err}", FAILED) from None
    if done.returncode != 0:
        raise CliError(f"`{' '.join(command[:4])}` failed (exit code {done.returncode})", FAILED)
    if args.action == "install":
        ctx.say("")
        ctx.say("Restart Claude Code, then ask it things like:")
        ctx.say("  where would 'fix the flaky test in ci.yml' go?")
        ctx.say("  spend less on easy prompts")
        ctx.say("  always use opus for security work in this project")
        if scope == "project":
            ctx.say("")
            ctx.say("Commit .claude/settings.json to share the plugin with everyone working in this project.")
    return OK


def _source(ctx: Ctx, source: str) -> str:
    """A folder becomes an absolute path (Claude Code resolves it from its own folder otherwise)."""
    folder = Path(source).expanduser()
    if source.startswith((".", "/", "~")) or (ctx.cwd / folder).is_dir():
        folder = folder if folder.is_absolute() else ctx.cwd / folder
        if not (folder / ".claude-plugin" / "marketplace.json").is_file():
            raise CliError(
                f"{folder} has no .claude-plugin/marketplace.json",
                USAGE,
                hint="give the top folder of a copy of the Intelligent Model Router repository",
            )
        return str(folder.resolve())
    return source


def _quote(word: str) -> str:
    import shlex

    return shlex.quote(word)
