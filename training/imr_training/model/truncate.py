"""Fit a prompt into the model's state budget by keeping its start and its end.

The rule, defined on token ids so both libraries can apply it exactly:

    if len(ids) <= budget: keep every id
    else: keep ids[:head] + ELLIPSIS + ids[-tail:], where
          room = budget - len(ELLIPSIS ids), head = ceil(room / 2), tail = room - head

`budget` is the smallest state room Laya leaves across our two questions (it depends on the
question head), minus a small safety margin, so Laya's own start-only cut never fires. The
budget is written next to the model (truncation.json) and read by the inference libraries.

Laya trains on text, so for training the kept ids are decoded back to text
(`fit_text`). Re-tokenising decoded text can merge or split a token at the two joins, which
the margin absorbs; `fit_text` checks the result and shrinks until it fits.
"""

from __future__ import annotations

from typing import Protocol

ELLIPSIS = " … "


class Tokenizer(Protocol):
    def encode(self, text: str, add_special_tokens: bool = ...) -> list[int]: ...
    def decode(self, ids: list[int], skip_special_tokens: bool = ...) -> str: ...


def keep_ends(ids: list[int], budget: int, ellipsis: list[int]) -> list[int]:
    if budget <= len(ellipsis) + 1:
        raise ValueError("budget too small for a start and an end")
    if len(ids) <= budget:
        return list(ids)
    room = budget - len(ellipsis)
    head = (room + 1) // 2
    tail = room - head
    return list(ids[:head]) + list(ellipsis) + (list(ids[-tail:]) if tail else [])


def _encode(tok: Tokenizer, text: str) -> list[int]:
    return tok.encode(text, add_special_tokens=False)


def fit_text(text: str, tok: Tokenizer, budget: int) -> tuple[str, bool]:
    """The text to train on, and whether it was cut. Its tokenisation is at most `budget` ids."""
    ids = _encode(tok, text)
    if len(ids) <= budget:
        return text, False
    b = budget
    while True:
        room = b - len(_encode(tok, ELLIPSIS))
        head = (room + 1) // 2
        tail = room - head
        out = (
            tok.decode(ids[:head], skip_special_tokens=True).rstrip()
            + ELLIPSIS
            + tok.decode(ids[-tail:], skip_special_tokens=True).lstrip()
        )
        if len(_encode(tok, out)) <= budget:
            return out, True
        b -= 1
