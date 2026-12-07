"""What every `imr` command shares: the exit codes, the error a command raises, and its context."""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, TextIO

from intelligent_model_router.cli.output import Style, wants_colour
from intelligent_model_router.cli.terminal import Terminal

if TYPE_CHECKING:
    from intelligent_model_router.config import LoadedConfig
    from intelligent_model_router.router import Router

# Exit codes. Scripts can rely on these; `imr --help` lists them and a test keeps that list in step.
OK = 0
FAILED = 1  # the command ran and something it checks failed (a doctor ✗, a proxy that would not stop)
USAGE = 2  # the command line is wrong (argparse uses 2 as well)
SETTINGS = 3  # the settings are invalid; the message lists each problem
MODEL = 4  # the model cannot be loaded or downloaded
PROXY = 5  # the proxy is not running, or cannot be started
INTERRUPTED = 130  # Ctrl+C

EXIT_CODES = {
    OK: "done",
    FAILED: "a check failed, or the command could not finish",
    USAGE: "the command line is wrong",
    SETTINGS: "your settings have a problem (each one is listed)",
    MODEL: "the model cannot be loaded or downloaded",
    PROXY: "the proxy is not running or cannot start",
    INTERRUPTED: "stopped with Ctrl+C",
}


class CliError(Exception):
    """A command could not do what was asked. `hint` says what to do about it."""

    def __init__(self, message: str, code: int = FAILED, hint: str | None = None):
        super().__init__(message)
        self.code = code
        self.hint = hint


@dataclass
class Ctx:
    """What a command reads and writes. Tests pass their own streams, environment and folder."""

    env: Mapping[str, str] = field(default_factory=lambda: os.environ)
    cwd: Path = field(default_factory=Path.cwd)
    out: TextIO = field(default_factory=lambda: sys.stdout)
    err: TextIO = field(default_factory=lambda: sys.stderr)
    inp: TextIO = field(default_factory=lambda: sys.stdin)
    keys: bool | None = None  # arrow-key menus; None decides from the terminal
    style: Style = field(init=False)
    estyle: Style = field(init=False)
    term: Terminal = field(init=False)

    def __post_init__(self) -> None:
        self.style = Style(wants_colour(self.out, self.env))
        self.estyle = Style(wants_colour(self.err, self.env))
        self.term = Terminal(self.inp, self.out, self.style, keys=self.keys)

    # ------------------------------------------------------------------------------- printing

    def say(self, text: str = "") -> None:
        self.out.write(text + "\n")

    def note(self, text: str) -> None:
        """Progress and side notes go to stderr, so stdout stays clean for a pipe (`--json`)."""
        self.err.write(text + "\n")
        self.err.flush()

    def warn(self, text: str) -> None:
        self.err.write(f"{self.estyle.warn('!')} {text}\n")

    @property
    def interactive(self) -> bool:
        isatty = getattr(self.inp, "isatty", None)
        try:
            return bool(isatty and isatty())
        except (OSError, ValueError):  # a closed stdin
            return False

    # ------------------------------------------------------------------------------- settings

    def config(self, **kw: Any) -> LoadedConfig:
        """The settings as they stand here; raises ConfigError (exit 3) listing every problem."""
        from intelligent_model_router.config import load_config

        return load_config(cwd=self.cwd, env=self.env, **kw)

    def router(self, *, config: LoadedConfig | None = None, **kw: Any) -> Router:
        from intelligent_model_router.router import Router

        return Router(config=config or self.config(), cwd=self.cwd, env=self.env, **kw)
