"""OpenAI judge through the OpenAI Python SDK and the Responses API (docs/VERIFIED.md, "Judge models")."""

from __future__ import annotations

import itertools
import json
import os
from collections.abc import Iterator

from .judge import REFUSED, AccessRefused, OutOfCredits, Reply, TransientError
from .prompt import check_version, default_version, system_prompt, user_message

MODEL = "gpt-6.2-sol"
ENDED = {"completed", "expired", "cancelled", "failed"}


def _usage(u: dict | None) -> dict:
    """OpenAI usage in the shape costs.reply_cost reads: OpenAI's input_tokens include cache reads and
    writes, so they are taken out and kept in their own fields. Reasoning tokens are billed as output."""
    u = u or {}
    details = u.get("input_tokens_details") or {}
    read = details.get("cached_tokens", 0) or 0
    write = details.get("cache_write_tokens", 0) or 0
    out = {
        "input_tokens": max(0, (u.get("input_tokens", 0) or 0) - read - write),
        "cache_read_input_tokens": read,
        "cache_creation_input_tokens": write,
        "output_tokens": u.get("output_tokens", 0) or 0,
    }
    reasoning = (u.get("output_tokens_details") or {}).get("reasoning_tokens")
    if reasoning is not None:
        out["reasoning_tokens"] = reasoning
    return out


def _output_text(body: dict) -> str:
    parts = []
    for item in body.get("output") or []:
        if item.get("type") == "message":
            parts += [c.get("text", "") for c in item.get("content") or [] if c.get("type") == "output_text"]
    return "".join(parts)


def reply_from_body(prompt_id: str, body: dict, raw: dict) -> Reply:
    """A Responses API body to a Reply. Anything but `completed` is an error (no partial labels)."""
    status = body.get("status")
    error = None
    if status != "completed":
        reason = (body.get("incomplete_details") or {}).get("reason") or status
        error = f"errored:{reason}"
    return Reply(prompt_id, _output_text(body), _usage(body.get("usage")), error, raw)


def reply_from_batch_line(obj: dict) -> Reply:
    pid = obj["custom_id"]
    resp, err = obj.get("response"), obj.get("error")
    if resp and resp.get("status_code") == 200:
        return reply_from_body(pid, resp.get("body") or {}, obj)
    code = (err or {}).get("code") or (resp or {}).get("status_code") or "unknown"
    if code == "batch_expired":
        return Reply(pid, None, {}, "expired", obj)
    usage = _usage(((resp or {}).get("body") or {}).get("usage"))
    return Reply(pid, None, usage, f"errored:{code}", obj)


CREDIT_CODES = {"insufficient_quota", "billing_hard_limit_reached", "billing_not_active"}


def is_out_of_credits(e) -> bool:
    """OpenAI sends an empty account a 429 with code insufficient_quota, not a separate status."""
    return getattr(e, "code", None) in CREDIT_CODES or getattr(e, "status_code", None) == 402


def batch_failure(b) -> str | None:
    """Why OpenAI rejected a whole batch (status `failed`: validation, enqueued token limit)."""
    if b.status != "failed":
        return None
    errs = getattr(getattr(b, "errors", None), "data", None) or []
    reasons = [
        f"{getattr(x, 'code', None) or 'error'}: {getattr(x, 'message', '') or ''}".strip() for x in errs
    ]
    return "; ".join(reasons) or "failed with no reason given"


class OpenAIJudge:
    name = "openai"
    model = MODEL
    # Reasoning tokens count against this limit, and a reply that hits it is cut off with no text.
    # The smoke test reports the real output sizes; tokens are billed as used, not as allowed.
    output_limit = 1024
    caches_prefix = True

    def __init__(self, client=None, effort: str | None = None, version: str | None = None):
        """version: the judge prompt to send (prompt.VERSIONS); the one locked in project.json if None."""
        self.version = check_version(version) if version else default_version()
        # The least reasoning gpt-6.2-sol is documented to take: it rejects "none", and OpenAI says to
        # use "low" in place of "none" or "minimal". Reasoning cannot be switched off on this model.
        # OPENAI_REASONING_EFFORT=minimal can be tried; the smoke test shows at once if it is refused.
        self.effort = effort or os.environ.get("OPENAI_REASONING_EFFORT", "").strip() or "low"
        if client is None:
            import openai

            client = openai.OpenAI(max_retries=4)
        self.client = client

    def body(self, text: str) -> dict:
        """The system prompt is the first `developer` message with an explicit cache breakpoint after it:
        GPT-6.2 models put top-level `instructions` after the input and never cache them. Explicit mode
        stops OpenAI writing a cache entry through each (different) prompt. No temperature or top_p:
        unsupported on GPT-6.2 models. store=False: keep nothing at OpenAI."""
        return {
            "model": self.model,
            "input": [
                {
                    "role": "developer",
                    "content": [
                        {
                            "type": "input_text",
                            "text": system_prompt(self.version),
                            "prompt_cache_breakpoint": {"mode": "explicit"},
                        }
                    ],
                },
                {"role": "user", "content": [{"type": "input_text", "text": user_message(text)}]},
            ],
            "prompt_cache_options": {"mode": "explicit"},
            "reasoning": {"effort": self.effort},
            "text": {"verbosity": "low"},
            "max_output_tokens": self.output_limit,
            "store": False,
        }

    def _call(self, fn, *args, **kwargs):
        """Every request goes through here, so every provider failure becomes one of the stops."""
        import httpx2  # what the SDK sends with; a drop while a page or file streams in raises it bare
        import openai

        try:
            return fn(*args, **kwargs)
        except (openai.APIConnectionError, httpx2.TransportError) as e:
            raise TransientError(f"{type(e).__name__}: try again later") from e
        except openai.APIStatusError as e:
            if is_out_of_credits(e):
                raise OutOfCredits("OpenAI", getattr(e, "code", None) or "quota or billing problem") from e
            if isinstance(e, openai.RateLimitError) or e.status_code >= 500:
                raise TransientError(f"HTTP {e.status_code}: try again later") from e
            if e.status_code in REFUSED:
                raise AccessRefused(
                    "OpenAI", "OPENAI_API_KEY", f"HTTP {e.status_code}: {REFUSED[e.status_code]}", self.model
                ) from e
            raise

    def label_one(self, prompt_id: str, text: str) -> Reply:
        import openai

        try:
            resp = self._call(self.client.responses.create, **self.body(text))
        except openai.BadRequestError as e:
            return Reply(prompt_id, None, {}, f"errored:bad_request:{e.status_code}", {"error": str(e)})
        raw = resp.model_dump(mode="json")
        return reply_from_body(prompt_id, raw, raw)

    def batch_file(self, items: list[tuple[str, str]]) -> bytes:
        lines = [
            {"custom_id": pid, "method": "POST", "url": "/v1/responses", "body": self.body(text)}
            for pid, text in items
        ]
        return "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in lines).encode("utf-8")

    def create_batch(self, items: list[tuple[str, str]], local_id: str) -> str:
        data = ("batch.jsonl", self.batch_file(items))
        f = self._call(self.client.files.create, file=data, purpose="batch")
        b = self._call(
            self.client.batches.create,
            input_file_id=f.id,
            endpoint="/v1/responses",
            completion_window="24h",
            metadata={"imr_local_id": local_id},
        )
        return b.id

    def batch_state(self, batch_id: str) -> str:
        b = self._call(self.client.batches.retrieve, batch_id)
        reason = batch_failure(b)
        if reason:
            return f"rejected:{reason}"
        return "ended" if b.status in ENDED else "running"

    def batch_results(self, batch_id: str) -> Iterator[Reply]:
        b = self._call(self.client.batches.retrieve, batch_id)
        for file_id in (b.output_file_id, b.error_file_id):
            if not file_id:
                continue
            content = self._call(self.client.files.content, file_id).text
            for line in content.splitlines():
                if line.strip():
                    yield reply_from_batch_line(json.loads(line))

    def find_batch(self, local_id: str, created_after: float, n_requests: int, known: set[str]) -> str | None:
        # Later pages are fetched while iterating, so the iterating happens inside _call too
        listed = self._call(lambda: list(itertools.islice(self.client.batches.list(limit=100), 500)))
        for b in listed:
            if (b.metadata or {}).get("imr_local_id") == local_id and b.id not in known:
                return b.id
        return None

    def can_batch(self) -> None:
        """One page of one batch: the batch API answers for this key. Creates nothing."""
        self._call(self.client.batches.list, limit=1)

    def count_tokens(self, text: str) -> int:
        body = self.body(text)
        r = self._call(
            self.client.responses.input_tokens.count,
            model=body["model"],
            input=body["input"],
            reasoning=body["reasoning"],
            text=body["text"],
        )
        return r.input_tokens
