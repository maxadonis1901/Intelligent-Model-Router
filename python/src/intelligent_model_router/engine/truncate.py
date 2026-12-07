"""Fit a long prompt into what the model reads, keeping its start and its end.

This is the rule the model was trained with (training/imr_training/model/truncate.py), applied the
same way: if the prompt has more tokens than the budget, keep the first half and the last half of the
room left after the ellipsis, decode both, and join them with the ellipsis. Re-tokenising decoded text
can merge or split a token at the joins, so the result is checked and the room shrunk until it fits.
The budget and the ellipsis come from the model's own `truncation.json`.
"""

from __future__ import annotations

from typing import Protocol


class Tokenizer(Protocol):
    def encode(self, text: str, add_special_tokens: bool = ...) -> list[int]: ...
    def decode(self, ids: list[int], skip_special_tokens: bool = ...) -> str: ...


def _encode(tok: Tokenizer, text: str) -> list[int]:
    return tok.encode(text, add_special_tokens=False)


def fit_text(text: str, tok: Tokenizer, budget: int, ellipsis: str) -> tuple[str, bool]:
    """The text the model reads, and whether it was cut. Its tokenisation is at most `budget` ids."""
    ids = _encode(tok, text)
    if len(ids) <= budget:
        return text, False
    ellipsis_len = len(_encode(tok, ellipsis))
    if budget <= ellipsis_len + 1:
        raise ValueError(f"a budget of {budget} tokens has no room for a start and an end")
    b = budget
    while b > ellipsis_len + 1:
        room = b - ellipsis_len
        head = (room + 1) // 2
        tail = room - head
        out = (
            tok.decode(ids[:head], skip_special_tokens=True).rstrip()
            + ellipsis
            + (tok.decode(ids[-tail:], skip_special_tokens=True).lstrip() if tail else "")
        )
        if len(_encode(tok, out)) <= budget:
            return out, True
        b -= 1
    raise ValueError("could not fit the prompt into the model's budget")  # pragma: no cover
