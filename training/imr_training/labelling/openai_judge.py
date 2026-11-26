"""OpenAI judge through the OpenAI Python SDK and the Responses API (docs/VERIFIED.md, "Judge models")."""

from __future__ import annotations

import itertools
import json
from collections.abc import Iterator

from .judge import Reply, TransientError
from .prompt import system_prompt, user_message

MODEL = "gpt-6.2-sol"
ENDED = {"completed", "expired", "cancelled", "failed"}


def _usage(u: dict | None) -> dict:
    u = u or {}
    return {"input_tokens": u.get("input_tokens", 0) or 0, "output_tokens": u.get("output_tokens", 0) or 0}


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


class OpenAIJudge:
    name = "openai"
    model = MODEL
    # Reasoning tokens count against this limit, and a reply that hits it is cut off with no text.
    # The smoke test reports the real output sizes; tokens are billed as used, not as allowed.
    output_limit = 1024
    effort = "low"  # gpt-6.2-sol rejects "none"; OpenAI says use "low" in place of "none"/"minimal"

    def __init__(self, client=None):
        if client is None:
            import openai

            client = openai.OpenAI(max_retries=4)
        self.client = client

    def body(self, text: str) -> dict:
        """No temperature or top_p: unsupported on GPT-6.2 models. store=False: keep nothing at OpenAI."""
        return {
            "model": self.model,
            "instructions": system_prompt(),
            "input": user_message(text),
            "reasoning": {"effort": self.effort},
            "max_output_tokens": self.output_limit,
            "store": False,
        }

    def _call(self, fn, *args, **kwargs):
        import openai

        try:
            return fn(*args, **kwargs)
        except (openai.RateLimitError, openai.APIConnectionError, openai.InternalServerError) as e:
            raise TransientError(f"{type(e).__name__}: try again later") from e
        except openai.APIStatusError as e:
            if e.status_code >= 500:
                raise TransientError(f"HTTP {e.status_code}: try again later") from e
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
        return "ended" if self._call(self.client.batches.retrieve, batch_id).status in ENDED else "running"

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
        for b in itertools.islice(self._call(self.client.batches.list, limit=100), 500):
            if (b.metadata or {}).get("imr_local_id") == local_id and b.id not in known:
                return b.id
        return None

    def count_tokens(self, text: str) -> int:
        body = self.body(text)
        r = self._call(
            self.client.responses.input_tokens.count,
            model=body["model"],
            instructions=body["instructions"],
            input=body["input"],
            reasoning=body["reasoning"],
        )
        return r.input_tokens
