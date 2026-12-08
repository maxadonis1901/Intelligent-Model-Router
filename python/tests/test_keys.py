"""Reading keys: a whole character or escape sequence is one key, and odd keys never stop a menu."""

from __future__ import annotations

import io

import pytest

from intelligent_model_router.cli.output import Style
from intelligent_model_router.cli.terminal import Option, Terminal, _read_posix_key


def keys(data: bytes) -> list[str]:
    """Every key in `data`, as a terminal sends it: all at once, then nothing more."""
    left = list(data)

    def read() -> bytes:
        return bytes([left.pop(0)]) if left else b""

    out = []
    while (key := _read_posix_key(read, lambda: bool(left))) != "eof":
        out.append(key)
    return out


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ("é".encode(), ["é"]),
        ("àb".encode(), ["à", "b"]),
        ("🦉".encode(), ["🦉"]),
        (b"\x1b[A\x1bOB", ["up", "down"]),
        (b"\x1b[1;2C", ["right"]),  # Shift+right
        (b"\x1b[1;5D", ["left"]),  # Ctrl+left
        (b"\x1b[15~x", ["", "x"]),  # F5 is no key at all, and the x after it is still an x
        (b"\x1b", ["esc"]),
        (b"\xffa", ["", "a"]),
        (b"\x1b[1;", [""]),  # cut short
    ],
)
def test_one_key_per_character_or_sequence(data, expected):
    assert keys(data) == expected


def test_nothing_more_to_read_is_eof():
    assert _read_posix_key(lambda: b"", lambda: False) == "eof"


@pytest.mark.parametrize("odd", ["²", "٣", "é", ""])
def test_a_key_that_looks_like_a_digit_but_is_not_does_nothing_in_a_menu(odd):
    pressed = iter([odd, "down", "enter"])
    term = Terminal(io.StringIO(), io.StringIO(), Style(False), keys=True)
    term.key_source = lambda: next(pressed)
    options = [Option("a", "first"), Option("b", "second")]
    assert term.choose("Which?", options) == "b"
