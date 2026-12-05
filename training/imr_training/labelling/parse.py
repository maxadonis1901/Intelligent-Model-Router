"""Strict parsing of a judge reply, per prompt version (prompt.py).

    v3   one line   type,complexity
    v4   one line   type,R,S,K,A,M,overall
    v4r  two lines  a short reason, then the v4 line

Nothing is guessed or repaired: a reply that is cut off, has extra text or a number out of range is
a ParseError, and the pipeline retries that prompt once.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..shared import type_names
from .prompt import check_version

CRITERIA = ("reasoning", "scope", "knowledge", "ambiguity", "precision")  # R, S, K, A, M
CRITERION_MAX = 4
REASON_MAX_CHARS = 400  # the prompt asks for 20 words; this only stops an essay

_V3 = re.compile(r"\s*([a-z_]+)\s*,\s*(\d{1,3})\s*")
_V4 = re.compile(r"\s*([a-z_]+)" + r"\s*,\s*(\d)" * len(CRITERIA) + r"\s*,\s*(\d{1,3})\s*")


class ParseError(ValueError):
    pass


@dataclass(frozen=True)
class Label:
    """One judge's answer for one prompt."""

    type: str
    overall: int  # 0-100
    criteria: tuple[int, ...] | None = None  # R, S, K, A, M, each 0-4; None for v3
    reason: str | None = None  # v4r only

    def line(self) -> str:
        """The label as the judge wrote it, without the reason."""
        numbers = (*(self.criteria or ()), self.overall)
        return ",".join([self.type, *map(str, numbers)])


def _one_line(text: str, version: str, types: list[str] | None) -> Label:
    m = (_V3 if version == "v3" else _V4).fullmatch(text)
    if not m:
        shape = "type,complexity" if version == "v3" else "type,R,S,K,A,M,overall"
        raise ParseError(f"not of the form {shape}")
    name, *numbers = m.groups()
    *criteria, overall = map(int, numbers)
    if name not in (types if types is not None else type_names()):
        raise ParseError(f"unknown type {name!r}")
    if any(c > CRITERION_MAX for c in criteria):
        raise ParseError(f"a criterion above {CRITERION_MAX}")
    if not 0 <= overall <= 100:
        raise ParseError(f"complexity {overall} outside 0-100")
    return Label(name, overall, tuple(criteria) if version != "v3" else None)


def parse_label(raw: str | None, version: str, types: list[str] | None = None) -> Label:
    """The Label in a reply to prompt `version`, or ParseError."""
    check_version(version)
    if raw is None:
        raise ParseError("no text in reply")
    text = raw.strip()
    if not text:
        raise ParseError("empty reply")
    if version != "v4r":
        if "\n" in text:
            raise ParseError("more than one line")
        return _one_line(text, version, types)
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    if len(lines) != 2:
        raise ParseError(f"{len(lines)} lines, not a reason and a label")
    reason, last = lines
    if len(reason) > REASON_MAX_CHARS:
        raise ParseError("the reason is longer than one short line")
    label = _one_line(last, "v4", types)
    return Label(label.type, label.overall, label.criteria, reason)


def is_valid(raw: str | None, version: str, types: list[str] | None = None) -> bool:
    try:
        parse_label(raw, version, types)
    except ParseError:
        return False
    return True
