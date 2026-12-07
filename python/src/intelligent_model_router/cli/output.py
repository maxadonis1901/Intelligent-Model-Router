"""How `imr` prints: colour only for a terminal that wants it, share bars, aligned tables."""

from __future__ import annotations

import os
import re
import shlex
import subprocess
import unicodedata
from collections.abc import Mapping, Sequence
from typing import TextIO

_CODES = {
    "bold": "1",
    "dim": "2",
    "red": "31",
    "green": "32",
    "yellow": "33",
    "blue": "34",
    "magenta": "35",
    "cyan": "36",
}
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def wants_colour(stream: TextIO, env: Mapping[str, str] | None = None) -> bool:
    """Colour when the stream is a terminal, unless NO_COLOR is set (no-color.org) or TERM is dumb.

    FORCE_COLOR turns it on even when the output is piped.
    """
    env = os.environ if env is None else env
    if env.get("NO_COLOR"):
        return False
    if env.get("FORCE_COLOR"):
        return True
    if env.get("TERM") == "dumb":
        return False
    isatty = getattr(stream, "isatty", None)
    return bool(isatty and isatty())


def command_line(argv: Sequence[str], *, windows: bool | None = None) -> str:
    """A command as a person types it here: Windows quoting on Windows (cmd and PowerShell take it),
    POSIX shell quoting elsewhere."""
    if os.name == "nt" if windows is None else windows:
        return subprocess.list2cmdline(list(argv))
    return shlex.join(argv)


class Style:
    """Wraps text in colour codes, or leaves it alone when colour is off."""

    def __init__(self, enabled: bool):
        self.enabled = enabled

    def __call__(self, text: str, *styles: str) -> str:
        if not self.enabled or not styles:
            return text
        codes = ";".join(_CODES[s] for s in styles)
        return f"\x1b[{codes}m{text}\x1b[0m"

    def bold(self, text: str) -> str:
        return self(text, "bold")

    def dim(self, text: str) -> str:
        return self(text, "dim")

    def ok(self, text: str) -> str:
        return self(text, "green")

    def warn(self, text: str) -> str:
        return self(text, "yellow")

    def bad(self, text: str) -> str:
        return self(text, "red")

    def accent(self, text: str) -> str:
        return self(text, "cyan")


def plain(text: str) -> str:
    """`text` without colour codes."""
    return _ANSI.sub("", text)


def width(text: str) -> int:
    """How many columns `text` takes in a terminal (wide characters count twice, codes not at all)."""
    total = 0
    for ch in plain(text):
        if unicodedata.combining(ch):
            continue
        total += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return total


def bar(share: float, size: int = 20) -> str:
    """A bar for a share from 0 to 1, in eighths of a block: `█████▍` ."""
    share = min(max(share, 0.0), 1.0)
    eighths = round(share * size * 8)
    full, part = divmod(eighths, 8)
    out = "█" * full + (" ▏▎▍▌▋▊▉"[part] if part else "")
    return out + " " * (size - width(out))


def percent(share: float | None, digits: int = 0) -> str:
    if share is None:
        return "-"
    return f"{share * 100:.{digits}f}%"


def money(dollars: float) -> str:
    if abs(dollars) >= 100:
        return f"${dollars:,.0f}"
    if abs(dollars) >= 1:
        return f"${dollars:,.2f}"
    return f"${dollars:.4f}".rstrip("0").rstrip(".") if dollars else "$0"


def table(
    rows: Sequence[Sequence[object]], headers: Sequence[str] | None = None, right: Sequence[int] = ()
) -> str:
    """Rows as aligned columns, two spaces apart; `right` lists the columns to align right."""
    cells = [[str(c) for c in row] for row in ([headers] if headers else []) + list(rows)]
    if not cells:
        return ""
    count = max(len(r) for r in cells)
    for r in cells:
        r += [""] * (count - len(r))
    widths = [max(width(r[i]) for r in cells) for i in range(count)]
    lines = []
    for n, r in enumerate(cells):
        parts = []
        for i, cell in enumerate(r):
            pad = " " * (widths[i] - width(cell))
            parts.append(pad + cell if i in right else cell + pad)
        line = "  ".join(parts).rstrip()
        lines.append(line)
        if headers and n == 0:
            lines.append("  ".join("─" * w for w in widths))
    return "\n".join(lines)


def shorten(text: str, size: int) -> str:
    """`text` on one line, cut to `size` columns with an ellipsis."""
    one = " ".join(text.split())
    if width(one) <= size:
        return one
    out = ""
    for ch in one:
        if width(out + ch) > size - 1:
            break
        out += ch
    return out + "…"
