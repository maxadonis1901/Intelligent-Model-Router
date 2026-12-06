"""What a judge must do, and a fake judge that keeps its "server" on disk for crash tests.

A judge labels one prompt synchronously (smoke test, retries) or many through its provider's batch
API. Network trouble, rate limits and server errors raise TransientError: the command stops, nothing
is recorded for that prompt, and a rerun picks up from the files.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from ..shared import type_names
from .parse import CRITERION_MAX
from .prompt import check_version, reply_limit

# Reply.error values that mean the request never ran: the prompt goes back into a future batch
NOT_RUN = ("expired", "canceled")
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

    @property
    def ran(self) -> bool:
        return not (self.error and self.error.split(":", 1)[0] in NOT_RUN)


# What a provider means by each refusal that a person has to fix
REFUSED = {
    401: "the API key (wrong, revoked or cut off when pasted)",
    403: "this account's access (the key's project or organisation may not use this)",
    404: "the model or a batch (this account cannot see it, or the model's name changed)",
}


class TransientError(RuntimeError):
    """Try again later: connection, rate limit or server error. Never recorded as an attempt."""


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


class AmbiguousBatch(RuntimeError):
    """A batch may have been created before a crash, and it cannot be identified safely."""


class Judge(Protocol):
    name: str
    model: str
    version: str  # the judge prompt version it sends (prompt.VERSIONS)
    output_limit: int
    caches_prefix: bool  # the system prompt is sent as a cached prefix (priced by pipeline.estimate_usd)

    def label_one(self, prompt_id: str, text: str) -> Reply: ...

    def create_batch(self, items: list[tuple[str, str]], local_id: str) -> str: ...

    def batch_state(self, batch_id: str) -> str:
        """'running', 'ended', or 'rejected:<provider reason>' for a batch that never ran."""
        ...

    def batch_results(self, batch_id: str) -> Iterator[Reply]: ...

    def find_batch(self, local_id: str, created_after: float, n_requests: int, known: set[str]) -> str | None:
        """The provider's id of a batch created for local_id, if one exists. AmbiguousBatch if unsure."""
        ...

    def can_batch(self) -> None:
        """Ask the batch API for one batch, so a key without batch access is found before the run."""
        ...

    def count_tokens(self, text: str) -> int: ...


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
    """Behaves like a provider, with its server state in a folder so a new instance sees old batches.

    bad_in_batch: prompt ids that get an unparseable reply inside a batch (the sync retry succeeds).
    bad_always: prompt ids that get an unparseable reply every time.
    polls_to_end: how many status checks a batch needs before it ends.
    expire: batch numbers (1-based, in creation order) that expire without running.
    crash_after_create: raise right after the Nth batch is created on the "server".
    crash_in_results: raise while reading the results of the Nth batch, after half its rows.
    reject: batch numbers the provider rejects as a whole (no replies, a reason instead).
    credits: how many sync calls or batch creations succeed before OutOfCredits (None: unlimited).
    version: the judge prompt version whose reply format it writes.
    signal: how hard each prompt really is (prompt id to a level, 0 to 1); its scores follow it.
    salt: changes the noise around the signal, for a second run of the same prompts.
    """

    caches_prefix = False

    def __init__(
        self,
        name: str,
        model: str,
        server_dir: Path,
        *,
        bad_in_batch: Iterable[str] = (),
        bad_always: Iterable[str] = (),
        polls_to_end: int = 1,
        expire: Iterable[int] = (),
        crash_after_create: int | None = None,
        crash_in_results: int | None = None,
        tokens: Callable[[str], int] | None = None,
        reject: Iterable[int] = (),
        credits: int | None = None,
        version: str = "v3",
        signal: Mapping[str, float] | None = None,
        salt: str = "",
    ):
        self.name, self.model = name, model
        self.version = check_version(version)
        self.output_limit = reply_limit(version)
        self.dir = Path(server_dir) / name
        self.dir.mkdir(parents=True, exist_ok=True)
        self.bad_in_batch, self.bad_always = set(bad_in_batch), set(bad_always)
        self.polls_to_end, self.expire = polls_to_end, set(expire)
        self.crash_after_create, self.crash_in_results = crash_after_create, crash_in_results
        self.tokens = tokens or (lambda text: 600 + len(text) // 4)
        self.reject = set(reject)
        self.credits = credits
        self.signal, self.salt = dict(signal or {}), salt
        self.sync_calls = 0

    # server state -----------------------------------------------------------------------------
    def _batches(self) -> list[dict]:
        return [json.loads(p.read_text()) for p in sorted(self.dir.glob("batch_*.json"))]

    def _save(self, b: dict) -> None:
        (self.dir / f"{b['id']}.json").write_text(json.dumps(b))

    def server_batches(self) -> list[dict]:
        return self._batches()

    # Judge ------------------------------------------------------------------------------------
    def _reply(self, prompt_id: str, text: str, bad: bool) -> Reply:
        good = fake_label(self.name, prompt_id, self.version, self.signal.get(prompt_id), self.salt)
        out = "I think this is about debugging, maybe 60?" if bad else good
        usage = {"input_tokens": self.tokens(text), "output_tokens": _FAKE_OUTPUT_TOKENS[self.version]}
        return Reply(prompt_id, out, usage, None, {"fake": True, "text": out})

    def _spend(self) -> None:
        if self.credits is not None:
            if self.credits <= 0:
                raise OutOfCredits(self.name, "credit balance is too low")
            self.credits -= 1

    def label_one(self, prompt_id: str, text: str) -> Reply:
        self._spend()
        self.sync_calls += 1
        return self._reply(prompt_id, text, prompt_id in self.bad_always)

    def create_batch(self, items: list[tuple[str, str]], local_id: str) -> str:
        self._spend()
        n = len(self._batches()) + 1
        b = {
            "id": f"batch_{n:04d}",
            "number": n,
            "local_id": local_id,
            "items": items,
            "polls": 0,
        }
        self._save(b)
        if self.crash_after_create == n:
            raise KeyboardInterrupt("simulated crash after the batch was created")
        return b["id"]

    def _get(self, batch_id: str) -> dict:
        return json.loads((self.dir / f"{batch_id}.json").read_text())

    def batch_state(self, batch_id: str) -> str:
        b = self._get(batch_id)
        b["polls"] += 1
        self._save(b)
        if b["number"] in self.reject:
            return "rejected:token_limit_exceeded: enqueued token limit reached"
        return "ended" if b["polls"] >= self.polls_to_end else "running"

    def batch_results(self, batch_id: str) -> Iterator[Reply]:
        b = self._get(batch_id)
        items = b["items"]
        for i, (pid, text) in enumerate(items):
            if self.crash_in_results == b["number"] and i == len(items) // 2:
                raise KeyboardInterrupt("simulated crash while downloading results")
            if b["number"] in self.expire:
                yield Reply(pid, None, {}, "expired", {"fake": True})
            else:
                yield self._reply(pid, text, pid in self.bad_in_batch or pid in self.bad_always)

    def find_batch(self, local_id: str, created_after: float, n_requests: int, known: set[str]) -> str | None:
        hits = [b["id"] for b in self._batches() if b["local_id"] == local_id and b["id"] not in known]
        if len(hits) > 1:
            raise AmbiguousBatch(f"{len(hits)} batches carry {local_id}")
        return hits[0] if hits else None

    def can_batch(self) -> None:
        self._batches()

    def count_tokens(self, text: str) -> int:
        return self.tokens(text)


def make_judges(names: list[str], fake: Path | None, version: str, **fake_options) -> dict[str, Judge]:
    """One judge per name, all sending judge prompt `version`.

    With `fake` (a folder for their server state) they are fake judges, `fake_options` going to each
    one; without it they are the real ones, and a missing API key stops the command."""
    if fake:
        models = ("fake-a", "fake-b")
        return {
            name: FakeJudge(name, models[i % 2], fake, version=version, **fake_options)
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
