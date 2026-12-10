"""Questions in the terminal: a menu moved with the arrow keys, a line of text, yes or no.

In a real terminal a menu is driven by the arrow keys (or the number of an option) and Enter. When the
input is not a terminal (a pipe, a test, a screen reader that prefers lines), each question is asked as
numbered lines and the answer read as a line, so every question also works without a terminal.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, TextIO

from intelligent_model_router.cli.output import Style


@dataclass(frozen=True)
class Option:
    value: Any
    label: str
    detail: str = ""


class NoAnswer(Exception):
    """The input ended before a question was answered (say, stdin was empty)."""


class Terminal:
    """Asks questions on `out`, reads answers from `inp`. `keys` turns on the arrow-key menu."""

    def __init__(self, inp: TextIO, out: TextIO, style: Style, *, keys: bool | None = None):
        self.inp, self.out, self.style = inp, out, style
        if keys is None:
            keys = _is_tty(inp) and _is_tty(out) and _raw_keys_available()
        self.keys = keys
        self.key_source: Callable[[], str] | None = None  # keys to read instead of the terminal's (tests)

    # ------------------------------------------------------------------------------- questions

    def choose(self, question: str, options: Sequence[Option], default: int = 0) -> Any:
        """One option's value. `default` is the index chosen by pressing Enter."""
        if not options:
            raise ValueError("a menu needs at least one option")
        default = min(max(default, 0), len(options) - 1)
        if self.keys:
            return options[self._menu(question, options, default)].value
        return options[self._numbered(question, options, default)].value

    def ask(
        self,
        question: str,
        default: str | None = None,
        check: Callable[[str], str | None] | None = None,
    ) -> str:
        """A line of text. `check` returns a problem to show (and ask again) or None when it is fine."""
        hint = f" {self.style.dim(f'[{default}]')}" if default else ""
        while True:
            answer = self._line(f"{self.style.bold('?')} {question}{hint} ")
            if not answer and default is not None:
                answer = default
            problem = check(answer) if check else (None if answer else "please give an answer")
            if problem is None:
                return answer
            self.out.write(f"  {self.style.warn(problem)}\n")

    def confirm(self, question: str, default: bool = True) -> bool:
        hint = "Y/n" if default else "y/N"
        while True:
            answer = self._line(f"{self.style.bold('?')} {question} {self.style.dim(f'({hint})')} ").lower()
            if not answer:
                return default
            if answer in ("y", "yes"):
                return True
            if answer in ("n", "no"):
                return False
            self.out.write(f"  {self.style.warn('please answer y or n')}\n")

    def secret(self, question: str) -> str:
        """A line typed without being shown or echoed back, such as an API key. Empty if only Enter."""
        prompt = f"{self.style.bold('?')} {question} "
        if _is_tty(self.inp) and self.inp is sys.stdin:
            import getpass

            try:
                return getpass.getpass(prompt, stream=self.out).strip()
            except EOFError:
                raise NoAnswer from None
        self.out.write(prompt)
        self.out.flush()
        line = self.inp.readline()
        self.out.write("\n")  # never write the answer back, even to a log of the run
        if not line:
            raise NoAnswer
        return line.strip()

    @contextmanager
    def single_keys(self) -> Iterator[Callable[[], str]]:
        """Read one key at a time ('up', 'left', 'enter', 'esc', 'a', ...) while inside; the terminal is put
        back as it was on the way out."""
        if self.key_source is not None:
            yield self.key_source
            return
        _drop_typed_ahead(self.inp)
        with _raw(self.inp):
            yield lambda: _read_key(self.inp)

    # ------------------------------------------------------------------------------- line mode

    def _line(self, prompt: str) -> str:
        _drop_typed_ahead(self.inp)
        self.out.write(prompt)
        self.out.flush()
        line = self.inp.readline()
        if not line:
            self.out.write("\n")
            raise NoAnswer
        if not _is_tty(self.inp):
            self.out.write(line if line.endswith("\n") else line + "\n")  # so a log of the run reads well
        return line.strip()

    def _numbered(self, question: str, options: Sequence[Option], default: int) -> int:
        self.out.write(f"{self.style.bold('?')} {question}\n")
        for i, opt in enumerate(options, 1):
            mark = self.style.accent("❯") if i - 1 == default else " "
            detail = f"  {self.style.dim(opt.detail)}" if opt.detail else ""
            self.out.write(f"  {mark} {i}. {opt.label}{detail}\n")
        while True:
            answer = self._line(f"  {self.style.dim(f'number [{default + 1}]')} ")
            if not answer:
                return default
            if answer.isascii() and answer.isdigit() and 1 <= int(answer) <= len(options):
                return int(answer) - 1
            matches = [
                i
                for i, o in enumerate(options)
                if str(o.value) == answer or o.label.lower() == answer.lower()
            ]
            if len(matches) == 1:
                return matches[0]
            self.out.write(f"  {self.style.warn(f'please give a number from 1 to {len(options)}')}\n")

    # ------------------------------------------------------------------------------- key mode

    def _menu(self, question: str, options: Sequence[Option], default: int) -> int:
        chosen = default
        _drop_typed_ahead(self.inp)
        hint = self.style.dim("↑↓ to move, Enter to choose")
        self.out.write(f"{self.style.bold('?')} {question}  {hint}\n")
        self.out.write("\x1b[?25l")  # hide the cursor while the menu is drawn
        drawn = 0
        try:
            with self.single_keys() as read_key:
                while True:
                    if drawn:
                        self.out.write(f"\x1b[{drawn}A")
                    drawn = self._draw(options, chosen)
                    key = read_key()
                    if key in ("up", "k"):
                        chosen = (chosen - 1) % len(options)
                    elif key in ("down", "j", "tab"):
                        chosen = (chosen + 1) % len(options)
                    elif key == "enter":
                        break
                    elif key.isascii() and key.isdigit() and 1 <= int(key) <= len(options):
                        chosen = int(key) - 1
                    elif key in ("ctrl-c", "esc", "q"):
                        raise KeyboardInterrupt
                    elif key == "eof":
                        raise NoAnswer
        finally:
            self.out.write("\x1b[?25h")
            self.out.flush()
        # Leave only the answer on screen, as a line-mode question would.
        self.out.write(f"\x1b[{drawn}A\x1b[J")
        self.out.write(f"  {self.style.accent('❯')} {options[chosen].label}\n")
        self.out.flush()
        return chosen

    def _draw(self, options: Sequence[Option], chosen: int) -> int:
        for i, opt in enumerate(options):
            here = i == chosen
            mark = self.style.accent("❯") if here else " "
            label = self.style.bold(opt.label) if here else opt.label
            detail = f"  {self.style.dim(opt.detail)}" if opt.detail else ""
            self.out.write(f"\r\x1b[2K  {mark} {label}{detail}\n")
        self.out.flush()
        return len(options)


def _is_tty(stream: TextIO) -> bool:
    isatty = getattr(stream, "isatty", None)
    try:
        return bool(isatty and isatty())
    except ValueError:  # a closed stream
        return False


def _drop_typed_ahead(stream: TextIO) -> None:
    """Throw away keys typed before a question was shown, so text typed while imr was busy (loading,
    downloading) never answers it. Only in a terminal: piped answers are given in advance on purpose."""
    if not _is_tty(stream):
        return
    try:
        if os.name == "nt":
            import msvcrt

            while msvcrt.kbhit():  # type: ignore[attr-defined]
                msvcrt.getwch()  # type: ignore[attr-defined]
        else:
            import termios

            termios.tcflush(stream.fileno(), termios.TCIFLUSH)
    except (ImportError, OSError, ValueError):
        pass  # nothing to drop, or no way to; the question is still asked


def _raw_keys_available() -> bool:
    if os.name == "nt":
        try:
            import msvcrt  # noqa: F401
        except ImportError:
            return False
        return True
    try:
        import termios  # noqa: F401
        import tty  # noqa: F401
    except ImportError:
        return False
    return True


class _raw:
    """Reads keys one at a time while inside; the terminal is put back as it was on the way out."""

    def __init__(self, stream: TextIO):
        self.stream = stream
        self.saved: Any = None

    def __enter__(self) -> _raw:
        if os.name != "nt" and _is_tty(self.stream):
            import termios
            import tty

            fd = self.stream.fileno()
            self.saved = termios.tcgetattr(fd)
            tty.setcbreak(fd)
        return self

    def __exit__(self, *exc: object) -> None:
        if self.saved is not None:
            import termios

            termios.tcsetattr(self.stream.fileno(), termios.TCSADRAIN, self.saved)


def _read_key(stream: TextIO) -> str:
    if os.name == "nt":
        import msvcrt

        ch = msvcrt.getwch()  # type: ignore[attr-defined]
        if ch in ("\x00", "\xe0"):
            arrows = {"H": "up", "P": "down", "M": "right", "K": "left"}
            return arrows.get(msvcrt.getwch(), "")  # type: ignore[attr-defined]
        return _named(ch)
    fd = stream.fileno()
    return _read_posix_key(lambda: os.read(fd, 1), lambda: _ready(fd))


def _ready(fd: int) -> bool:
    import select

    return bool(select.select([fd], [], [], 0.05)[0])


def _read_posix_key(read: Callable[[], bytes], ready: Callable[[], bool]) -> str:
    """One key from a terminal's bytes: a whole UTF-8 character (é is two bytes), or a whole escape
    sequence (Ctrl+arrow and F5 are up to six), so no part of one is read as a key of its own."""
    first = read()
    if not first:
        return "eof"
    if first == b"\x1b":
        if not ready():
            return "esc"
        kind = read()
        if kind == b"O":
            return _ARROWS.get("O" + (read() if ready() else b"").decode(errors="ignore"), "")
        if kind != b"[":
            return ""  # Alt with a key: nothing here uses it
        seq = b""
        while len(seq) < 16 and ready():
            byte = read()
            if not byte:
                break
            seq += byte
            if 0x40 <= byte[0] <= 0x7E:  # the last byte of a sequence
                break
        return _ARROWS.get("[" + seq[-1:].decode(errors="ignore"), "")  # Shift or Ctrl+arrow too
    lead = first[0]
    more = 1 if 0xC0 <= lead < 0xE0 else 2 if 0xE0 <= lead < 0xF0 else 3 if 0xF0 <= lead < 0xF8 else 0
    raw = first + b"".join(read() for _ in range(more) if ready())
    ch = raw.decode(errors="ignore")
    return _named(ch) if ch else ""  # a byte that is not text is no key, and never the end of input


_ARROWS = {
    "[A": "up",
    "[B": "down",
    "[C": "right",
    "[D": "left",
    "OA": "up",
    "OB": "down",
    "OC": "right",
    "OD": "left",
}


def _named(ch: str) -> str:
    if ch in ("\r", "\n"):
        return "enter"
    if ch in ("\x7f", "\x08"):
        return "backspace"
    if ch == "\t":
        return "tab"
    if ch == "\x03":
        return "ctrl-c"
    if ch == "\x1b":  # Windows gives Esc as this one character
        return "esc"
    if ch in ("", "\x04"):
        return "eof"
    return ch


def stdin_has_text(stream: TextIO | None = None) -> bool:
    """Whether stdin is piped or redirected (so a prompt can be read from it)."""
    stream = stream or sys.stdin
    return stream is not None and not _is_tty(stream)
