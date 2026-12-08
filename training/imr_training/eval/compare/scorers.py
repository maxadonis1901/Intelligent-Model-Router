"""Every scorer in the comparison. Each turns a prompt into a complexity from 0 to 1.

Free, run on this computer:
    laya          our model
    length        the prompt's length in characters
    random        a fixed random number per prompt
    tfidf         a TF-IDF ridge regression fitted on our labelled training split

Asked over an API, one prompt per request, with the rubric in rubric.py:
    jev           TypeSafe System One (jev-latest), a score question with five levels
    luna          OpenAI's Decisions API (gpt-6-luna), the same score question
    opus          Claude Opus 5.5, asked for a number from 0 to 100 (effort low)
    gpt           GPT-6.2 Sol, asked for a number from 0 to 100 (effort low)
    judge-claude  judge A, Claude Sonnet 5.5 with the full v4 judge prompt (exam questions only:
    judge-openai  judge B, GPT-6.2 Sol with the same prompt      our own prompts already have labels)

A paid scorer raises the labelling errors (TransientError, OutOfCredits, AccessRefused) for anything a
person or a wait must fix, and returns a Scored with an error for an answer that will never come (a
refusal, a reply that cannot be read, a prompt the provider will not take).
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from ...labelling.anthropic_judge import AnthropicJudge
from ...labelling.anthropic_judge import _usage as anthropic_usage
from ...labelling.judge import REFUSED, AccessRefused, OutOfCredits, TransientError
from ...labelling.openai_judge import OpenAIJudge, reply_from_body
from ...labelling.openai_judge import _usage as openai_usage
from ...labelling.parse import CRITERION_MAX, ParseError, parse_label
from . import rubric

FREE, TYPESAFE, OPENAI, ANTHROPIC = "free", "typesafe", "openai", "anthropic"
PROVIDERS = (FREE, TYPESAFE, OPENAI, ANTHROPIC)
EXAMS, OURS = "exams", "ours"
# A provider's name for people, and the key it needs in .env
PROVIDER_NAMES = {TYPESAFE: "TypeSafe", OPENAI: "OpenAI", ANTHROPIC: "Anthropic"}
KEYS = {TYPESAFE: "TYPESAFE_API_KEY", OPENAI: "OPENAI_API_KEY", ANTHROPIC: "ANTHROPIC_API_KEY"}


@dataclass
class Scored:
    score: float | None  # 0 to 1; None when there is no answer
    usage: dict = field(default_factory=dict)
    error: str | None = None
    model: str | None = None  # the exact model that answered, when the provider says


@dataclass(frozen=True)
class Info:
    name: str  # used in --only, --skip and the file name
    title: str  # in the report
    provider: str
    model: str | None = None  # the price key in labelling/costs.py
    sets: tuple[str, ...] = (EXAMS, OURS)
    # A rough token count for the plan's estimate: input beyond the prompt itself, input read from
    # the provider's cache (the judges' system prompt), and output (thinking and reasoning included)
    extra_input: int = 0
    output: int = 0
    cached_input: int = 0


INFO = {
    i.name: i
    for i in (
        Info("laya", "laya (ours)", FREE),
        Info("length", "prompt length", FREE),
        Info("random", "random", FREE),
        Info("tfidf", "TF-IDF ridge on our labels", FREE),
        Info("jev", "jev (TypeSafe System One)", TYPESAFE, "jev-latest", extra_input=150),
        Info("luna", "gpt-6-luna (OpenAI Decisions API)", OPENAI, "gpt-6-luna", extra_input=150),
        Info(
            "judge-claude",
            "judge A: Claude Sonnet 5.5, v4 prompt",
            ANTHROPIC,
            "claude-sonnet-5-5",
            sets=(EXAMS,),
            extra_input=20,
            output=30,
            cached_input=1700,
        ),
        Info(
            "judge-openai",
            "judge B: GPT-6.2 Sol, v4 prompt",
            OPENAI,
            "gpt-6.2-sol",
            sets=(EXAMS,),
            extra_input=20,
            output=300,
            cached_input=1600,
        ),
        Info(
            "opus",
            "Claude Opus 5.5, asked directly",
            ANTHROPIC,
            "claude-opus-5-5",
            extra_input=260,
            output=200,
        ),
        Info("gpt", "GPT-6.2 Sol, asked directly", OPENAI, "gpt-6.2-sol", extra_input=260, output=250),
    )
}
ORDER = tuple(INFO)  # free, then each provider's cheapest first: a cap cuts the dearest


def pick(only: Sequence[str] = (), skip: Sequence[str] = ()) -> list[str]:
    """Scorer names in ORDER. --only and --skip take scorer names or providers (free, typesafe, openai,
    anthropic); anything else is a mistake worth stopping for."""
    known = set(INFO) | set(PROVIDERS)
    unknown = [w for w in [*only, *skip] if w not in known]
    if unknown:
        raise ValueError(f"unknown scorer or provider: {', '.join(unknown)} (use {', '.join(sorted(known))})")

    def hit(name: str, words: Sequence[str]) -> bool:
        return name in words or INFO[name].provider in words

    return [n for n in ORDER if (not only or hit(n, only)) and not hit(n, skip)]


# ---------------------------------------------------------------------------------------- free


def length_scores(texts: Sequence[str]) -> list[float]:
    return [float(len(t)) for t in texts]


def random_scores(ids: Sequence[str]) -> list[float]:
    """The same number for the same prompt id on every run and every computer."""
    return [int.from_bytes(hashlib.blake2b(i.encode(), digest_size=8).digest(), "big") / 2**64 for i in ids]


def tfidf_scorer() -> Callable[[list[str]], list[float]]:
    """A TF-IDF ridge regression on the labelled training split, its strength chosen on validation:
    eval/baselines.py's, so the report's baseline is the one the model report uses."""
    from ..baselines import fit_complexity
    from ..data import load

    fitted = fit_complexity(load("train"), load("validation"))
    return next(fn for name, fn in fitted.items() if name.startswith("tfidf_ridge"))


def laya_scorer(model_dir: str | None) -> Callable[[list[str]], list[float]]:
    """Our model: a local folder when given (a training run's final/), else the library's pinned model
    from Hugging Face. The library reads no settings file here: only the model is used."""
    if model_dir:
        from ...model.predict import Predictor

        predict = Predictor(model_dir)
        return lambda texts: [s["complexity"] for s in predict(texts)]
    from intelligent_model_router import Router

    router = Router(use_files=False, log=False)
    return lambda texts: [s.complexity for s in router.score_many(texts)]


# ---------------------------------------------------------------------------------------- jev

JEV_URL = "https://api.typesafe.ai/v1/systemone"
JEV_MODEL = "jev-latest"
JEV_TIMEOUT = 120


class JevScorer:
    """TypeSafe System One over plain HTTP (docs.typesafe.ai/api/system-one, read 2026-12-07)."""

    info = INFO["jev"]

    def __init__(self, post=None, key: str | None = None):
        if post is None:
            import requests

            post = requests.post
        self.post = post
        self.key = key if key is not None else os.environ.get(KEYS[TYPESAFE], "")

    def body(self, text: str) -> dict:
        return {
            "model": JEV_MODEL,
            "state": text,
            "questions": {
                "complexity": {
                    "type": "score",
                    "instructions": rubric.INSTRUCTIONS,
                    "criteria": [f"{name}: {what}" for name, what in rubric.LEVELS],
                }
            },
        }

    def score_one(self, text: str) -> Scored:
        import requests

        try:
            r = self.post(
                JEV_URL,
                json=self.body(text),
                headers={"Authorization": f"Bearer {self.key}"},
                timeout=JEV_TIMEOUT,
            )
        except (requests.ConnectionError, requests.Timeout) as e:
            raise TransientError(f"{type(e).__name__}: try again later") from e
        detail = (r.text or "")[:300]
        if r.status_code == 200:
            body = r.json()
            usage = body.get("usage") or {}
            answer = (body.get("answers") or {}).get("complexity") or {}
            probs = {int(k): float(v) for k, v in (answer.get("probabilities") or {}).items()}
            score = rubric.expected_level(probs)
            if score is None and isinstance(answer.get("score"), int | float):
                score = float(answer["score"]) / (len(rubric.LEVELS) - 1)
            return Scored(
                score,
                {
                    "input_tokens": usage.get("input_tokens", 0),
                    "output_tokens": usage.get("output_tokens", 0),
                },
                None if score is not None else "errored:no_score",
                body.get("model"),
            )
        # TypeSafe documents no status for an empty account: 402, or a 403 that says so, is taken as one
        lowered = detail.lower()
        if r.status_code == 402 or (
            r.status_code == 403 and any(w in lowered for w in ("credit", "billing", "balance"))
        ):
            raise OutOfCredits("TypeSafe", f"HTTP {r.status_code}: {detail}")
        if r.status_code in (429, 529) or r.status_code >= 500:
            raise TransientError(f"HTTP {r.status_code}: try again later")
        if r.status_code in REFUSED:
            raise AccessRefused(
                "TypeSafe", KEYS[TYPESAFE], f"HTTP {r.status_code}: {REFUSED[r.status_code]}", JEV_MODEL
            )
        # 400 (too long for the context), 413, 415, 422: this prompt will never get an answer
        return Scored(None, {}, f"errored:http_{r.status_code}:{detail[:120]}")


# ---------------------------------------------------------------------------------------- OpenAI


class LunaScorer:
    """OpenAI's Decisions API, which only `gpt-6-luna` serves (openai SDK 3.60: client.decisions)."""

    info = INFO["luna"]
    model = "gpt-6-luna"
    _call = OpenAIJudge._call  # the labelling judge's mapping of every provider failure to a stop

    def __init__(self, client=None):
        if client is None:
            import openai

            client = openai.OpenAI(max_retries=4)
        self.client = client

    def params(self, text: str) -> dict:
        return {
            "model": self.model,
            "input": text,
            "questions": [
                {
                    "type": "score",
                    "name": "complexity",
                    "instructions": rubric.INSTRUCTIONS,
                    "levels": [{"label": name, "description": what} for name, what in rubric.LEVELS],
                }
            ],
        }

    def score_one(self, text: str) -> Scored:
        import openai

        try:
            resp = self._call(self.client.decisions.create, **self.params(text))
        except openai.BadRequestError as e:
            return Scored(None, {}, f"errored:bad_request:{str(e)[:120]}")
        body = resp.model_dump(mode="json")
        usage = openai_usage(body.get("usage"))
        answer = (body.get("answers") or [{}])[0]
        if answer.get("type") != "score":
            return Scored(None, usage, f"errored:{answer.get('type') or 'no_answer'}", body.get("model"))
        probs = {int(p["value"]): float(p["probability"]) for p in answer.get("probabilities") or []}
        score = rubric.expected_level(probs)
        return Scored(score, usage, None if score is not None else "errored:no_score", body.get("model"))


class GptScorer:
    """GPT-6.2 Sol through the Responses API, the judge's settings with the short rubric."""

    info = INFO["gpt"]
    model = "gpt-6.2-sol"
    output_limit = 1024  # reasoning counts against it
    _call = OpenAIJudge._call

    def __init__(self, client=None, effort: str = "low"):
        self.effort = effort
        if client is None:
            import openai

            client = openai.OpenAI(max_retries=4)
        self.client = client

    def body(self, text: str) -> dict:
        return {
            "model": self.model,
            "input": [
                {"role": "developer", "content": [{"type": "input_text", "text": rubric.DIRECT_SYSTEM}]},
                {"role": "user", "content": [{"type": "input_text", "text": rubric.direct_message(text)}]},
            ],
            "reasoning": {"effort": self.effort},
            "text": {"verbosity": "low"},
            "max_output_tokens": self.output_limit,
            "store": False,
        }

    def score_one(self, text: str) -> Scored:
        import openai

        try:
            resp = self._call(self.client.responses.create, **self.body(text))
        except openai.BadRequestError as e:
            return Scored(None, {}, f"errored:bad_request:{str(e)[:120]}")
        raw = resp.model_dump(mode="json")
        reply = reply_from_body("", raw, {})
        score = None if reply.error else rubric.parse_number(reply.text)
        error = reply.error or (None if score is not None else "errored:unreadable")
        return Scored(score, reply.usage, error, raw.get("model"))


# ---------------------------------------------------------------------------------------- Anthropic


class OpusScorer:
    """Claude Opus 5.5. Its thinking cannot be switched off (`disabled` is a 400), so effort `low`
    keeps it short; the thinking is billed as output and must fit in max_tokens."""

    info = INFO["opus"]
    model = "claude-opus-5-5"
    output_limit = 4000
    _call = AnthropicJudge._call

    def __init__(self, client=None, effort: str = "low"):
        self.effort = effort
        if client is None:
            import anthropic

            client = anthropic.Anthropic(max_retries=4)
        self.client = client

    def params(self, text: str) -> dict:
        return {
            "model": self.model,
            "max_tokens": self.output_limit,
            "system": rubric.DIRECT_SYSTEM,
            "messages": [{"role": "user", "content": rubric.direct_message(text)}],
            "output_config": {"effort": self.effort},
        }

    def score_one(self, text: str) -> Scored:
        import anthropic

        try:
            msg = self._call(self.client.messages.create, **self.params(text))
        except anthropic.BadRequestError as e:
            return Scored(None, {}, f"errored:bad_request:{str(e)[:120]}")
        usage = anthropic_usage(msg.usage)
        if msg.stop_reason == "refusal":
            return Scored(None, usage, "errored:refusal", msg.model)
        if msg.stop_reason == "max_tokens":
            return Scored(None, usage, "errored:max_tokens", msg.model)
        reply = "".join(b.text for b in msg.content if b.type == "text")
        score = rubric.parse_number(reply)
        return Scored(score, usage, None if score is not None else "errored:unreadable", msg.model)


# ---------------------------------------------------------------------------------------- judges


def judge_score(raw: str | None) -> float:
    """0 to 1 from a v4 reply: the overall score, with the criteria breaking ties inside one number
    (they move it by less than one point). ParseError when the reply cannot be read."""
    label = parse_label(raw, "v4")
    criteria = sum(label.criteria or ()) / (len(label.criteria or (1,)) * CRITERION_MAX)
    return (label.overall + 0.5 * criteria) / 100.5


class JudgeScorer:
    """A labelling judge with the v4 prompt, the one our labels were made with. A reply that cannot be
    read is asked once more, as in labelling."""

    def __init__(self, judge):
        self.judge = judge
        self.info = INFO["judge-claude" if judge.name == "claude" else "judge-openai"]

    def score_one(self, text: str) -> Scored:
        usage: dict = {}
        for _ in range(2):
            reply = self.judge.label_one("", text)
            for k, v in (reply.usage or {}).items():
                usage[k] = usage.get(k, 0) + v
            if reply.error:
                return Scored(None, usage, reply.error, self.judge.model)
            try:
                return Scored(judge_score(reply.text), usage, None, self.judge.model)
            except ParseError:
                continue
        return Scored(None, usage, "errored:unreadable", self.judge.model)


def paid(name: str):
    """A paid scorer, with its real client."""
    if name == "jev":
        return JevScorer()
    if name == "luna":
        return LunaScorer()
    if name == "gpt":
        return GptScorer()
    if name == "opus":
        return OpusScorer()
    if name == "judge-claude":
        return JudgeScorer(AnthropicJudge(version="v4"))
    if name == "judge-openai":
        return JudgeScorer(OpenAIJudge(version="v4"))
    raise KeyError(name)
