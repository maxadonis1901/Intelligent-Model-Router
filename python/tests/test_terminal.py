"""Questions in the terminal: keys typed while imr was busy never answer the next question."""

from __future__ import annotations

import io
import os

import pytest

from intelligent_model_router.cli.output import Style
from intelligent_model_router.cli.terminal import Terminal

pty = pytest.importorskip("pty", reason="a pseudo-terminal is POSIX only")


class AnswersWhenAsked(io.StringIO):
    """The screen: once a question is shown, the person types `answer` into the terminal."""

    def __init__(self, master: int, answer: str):
        super().__init__()
        self.master, self.answer = master, answer

    def write(self, text: str) -> int:
        n = super().write(text)
        if "?" in text and self.answer:
            os.write(self.master, self.answer.encode())
            self.answer = ""
        return n


@pytest.fixture
def terminal():
    master, slave = pty.openpty()
    inp = os.fdopen(slave, "r", encoding="utf-8")
    yield master, inp
    inp.close()
    os.close(master)


def test_text_typed_before_the_question_is_dropped(terminal):
    master, inp = terminal
    os.write(master, b"what is the capital of india\n")  # typed while setup was busy
    out = AnswersWhenAsked(master, "y\n")
    term = Terminal(inp, out, Style(False), keys=False)
    assert term.confirm("Make `claude` start Claude Code with routing?", default=False) is True
    assert "please answer y or n" not in out.getvalue()


def test_an_answer_typed_after_the_question_is_kept(terminal):
    master, inp = terminal
    out = AnswersWhenAsked(master, "n\n")
    term = Terminal(inp, out, Style(False), keys=False)
    assert term.confirm("Go ahead?", default=True) is False


def test_piped_answers_are_never_dropped():
    # Not a terminal: every line is an answer given in advance (a script, a test).
    term = Terminal(io.StringIO("n\ny\n"), io.StringIO(), Style(False), keys=False)
    assert term.confirm("First?") is False
    assert term.confirm("Second?", default=False) is True
