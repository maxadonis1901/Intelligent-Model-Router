"""Strict parsing of a judge reply: exactly one line `type,complexity`."""

from __future__ import annotations

import re

from ..shared import type_names

_LINE = re.compile(r"\s*([a-z_]+)\s*,\s*(\d{1,3})\s*")


class ParseError(ValueError):
    pass


def parse_label(raw: str | None, types: list[str] | None = None) -> tuple[str, int]:
    """Return (type, complexity 0-100) or raise ParseError. Nothing is guessed or repaired."""
    if raw is None:
        raise ParseError("no text in reply")
    text = raw.strip()
    if not text:
        raise ParseError("empty reply")
    if "\n" in text:
        raise ParseError("more than one line")
    m = _LINE.fullmatch(text)
    if not m:
        raise ParseError("not of the form type,complexity")
    name, score = m.group(1), int(m.group(2))
    if name not in (types if types is not None else type_names()):
        raise ParseError(f"unknown type {name!r}")
    if not 0 <= score <= 100:
        raise ParseError(f"complexity {score} outside 0-100")
    return name, score


def is_valid(raw: str | None, types: list[str] | None = None) -> bool:
    try:
        parse_label(raw, types)
    except ParseError:
        return False
    return True
