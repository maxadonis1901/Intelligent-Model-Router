"""What a judge must do, and a fake judge for tests and fake runs.

A judge labels one question at a time through its provider's normal API. Network trouble, rate limits
and server errors raise TransientError: nothing is recorded for that question, and it is asked again.
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from ..shared import type_names
from .parse import CRITERION_MAX
from .prompt import check_version, reply_limit

# The environment variable that holds each real judge's API key
KEYS = {"claude": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY"}


@dataclass
class Reply:
    prompt_id: str
    text: str | None
    usage: dict = field(default_factory=dict)
    error: str | None = None
    raw: dict = field(default_factory=dict)

    def to_row(self) -> dict:
        return {
            "prompt_id": self.prompt_id,
            "text": self.text,
            "usage": self.usage,
            "error": self.error,
            "raw": self.raw,
        }


# What a provider means by each refusal that a person has to fix
REFUSED = {
    401: "the API key (wrong, revoked or cut off when pasted)",
    403: "this account's access (the key's project or organisation may not use this)",
    404: "the model (this account cannot see it, or its name changed)",
}


class TransientError(RuntimeError):
    """Try again later: connection, rate limit or server error. Never recorded as a try."""


class OutOfCredits(RuntimeError):
    """The provider refused for billing or quota. Nothing is recorded; top up and rerun."""

    def __init__(self, provider: str, detail: str = ""):
        self.provider, self.detail = provider, detail
        super().__init__(f"{provider}: {detail}" if detail else provider)


class AccessRefused(RuntimeError):
    """The provider refused the key (401), this account's access (403) or the model (404). Nothing
    was sent; a person fixes the key or the account, then reruns."""

    def __init__(self, provider: str, key: str, detail: str, model: str):
        self.provider, self.key, self.detail, self.model = provider, key, detail, model
        super().__init__(f"{provider} refused {detail} (key {key}, model {model})")


class Judge(Protocol):
    name: str
    model: str
    version: str  # the judge prompt version it sends (prompt.VERSIONS)
    output_limit: int

    def label_one(self, prompt_id: str, text: str) -> Reply:
        """One question, one reply. A request the provider refuses as malformed comes back as a
        Reply with an error; every other failure raises one of the errors above."""
        ...


# How far a fake judge that knows a prompt's level may land from it
_OVERALL_NOISE = 8
_CRITERION_NOISE = 1


def _digest(text: str, size: int) -> bytes:
    return hashlib.blake2b(text.encode(), digest_size=size).digest()


def _near(centre: float, byte: int, spread: int, top: int) -> int:
    """`centre` moved by a whole number in [-spread, spread] that `byte` picks, kept inside 0..top."""
    return min(top, max(0, round(centre) + byte % (2 * spread + 1) - spread))


def fake_label(
    judge_name: str, prompt_id: str, version: str = "v3", level: float | None = None, salt: str = ""
) -> str:
    """A deterministic plausible reply in the format of prompt `version`, different for the two fake
    judges. The type and the overall score of a prompt are the same in every version.

    Without a `level` the scores are a hash of the prompt id, so two fake judges are unrelated. With
    one (0 to 1: how hard the prompt really is) they follow it, give or take a few points that differ
    per judge and per `salt`. A salt is how a second fake run of the same prompts comes out a little
    different, the way a real judge asked twice does."""
    check_version(version)
    names = type_names()
    h = _digest(f"{judge_name}:{prompt_id}", 4)
    name = names[h[0] % len(names)]
    if level is None:
        overall = int.from_bytes(h[1:3], "big") % 101
        criteria = [b % (CRITERION_MAX + 1) for b in _digest(f"{judge_name}:{prompt_id}:criteria", 5)]
    elif 0.0 <= level <= 1.0:
        noise = _digest(f"{judge_name}:{prompt_id}:{salt}:noise", 6)
        overall = _near(100 * level, noise[0], _OVERALL_NOISE, 100)
        criteria = [_near(CRITERION_MAX * level, b, _CRITERION_NOISE, CRITERION_MAX) for b in noise[1:]]
    else:
        raise ValueError(f"a level is between 0 and 1, got {level}")
    if version == "v3":
        return f"{name},{overall}"
    line = ",".join([name, *map(str, criteria), str(overall)])
    return line if version == "v4" else f"Fake reason for {prompt_id} from {judge_name}.\n{line}"


# Output tokens a fake reply reports, about what the real formats take
_FAKE_OUTPUT_TOKENS = {"v3": 6, "v4": 16, "v4r": 44}


class FakeJudge:
    """Answers like a provider, instantly and for free, in the format of judge prompt `version`.

    bad_first: question ids whose first reply cannot be read (the second one can).
    bad_always: question ids whose replies can never be read.
    down: how many calls fail with TransientError before it answers again (a network drop).
    credits: how many calls succeed before OutOfCredits (None: unlimited).
    signal: how hard each question really is (id to a level, 0 to 1); its scores follow it.
    salt: changes the noise around the signal, for a second run of the same questions.
    """

    def __init__(
        self,
        name: str,
        model: str,
        *,
        bad_first: Iterable[str] = (),
        bad_always: Iterable[str] = (),
        down: int = 0,
        credits: int | None = None,
        tokens: Callable[[str], int] | None = None,
        version: str = "v3",
        signal: Mapping[str, float] | None = None,
        salt: str = "",
    ):
        self.name, self.model = name, model
        self.version = check_version(version)
        self.output_limit = reply_limit(version)
        self.bad_first, self.bad_always = set(bad_first), set(bad_always)
        self.down, self.credits = down, credits
        self.tokens = tokens or (lambda text: 600 + len(text) // 4)
        self.signal, self.salt = dict(signal or {}), salt
        self.calls: list[str] = []  # the question id of every call that was answered

    def label_one(self, prompt_id: str, text: str) -> Reply:
        if self.down > 0:
            self.down -= 1
            raise TransientError("APIConnectionError: try again later")
        if self.credits is not None:
            if self.credits <= 0:
                raise OutOfCredits(self.name, "credit balance is too low")
            self.credits -= 1
        first = prompt_id not in self.calls
        self.calls.append(prompt_id)
        bad = prompt_id in self.bad_always or (first and prompt_id in self.bad_first)
        good = fake_label(self.name, prompt_id, self.version, self.signal.get(prompt_id), self.salt)
        out = "I think this is about debugging, maybe 60?" if bad else good
        usage = {"input_tokens": self.tokens(text), "output_tokens": _FAKE_OUTPUT_TOKENS[self.version]}
        return Reply(prompt_id, out, usage, None, {"fake": True, "text": out})


def make_judges(names: list[str], fake: Path | None, version: str, **fake_options) -> dict[str, Judge]:
    """One judge per name, all sending judge prompt `version`.

    With `fake` (the folder a fake run keeps its files in) they are fake judges, `fake_options` going
    to each one; without it they are the real ones, and a missing API key stops the command."""
    if fake:
        models = ("fake-a", "fake-b")
        return {
            name: FakeJudge(name, models[i % 2], version=version, **fake_options)
            for i, name in enumerate(names)
        }
    judges: dict[str, Judge] = {}
    for name in names:
        if not os.environ.get(KEYS[name]):
            raise SystemExit(f"{KEYS[name]} is not set. Put it in .env (never in chat, tickets or commits).")
        if name == "claude":
            from .anthropic_judge import AnthropicJudge

            judges[name] = AnthropicJudge(version=version)
        else:
            from .openai_judge import OpenAIJudge

            judges[name] = OpenAIJudge(version=version)
    return judges
