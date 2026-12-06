"""Claude judge through the Anthropic Python SDK (facts in docs/VERIFIED.md, "Judge models")."""

from __future__ import annotations

import itertools
from collections.abc import Iterator

from .judge import REFUSED, AccessRefused, AmbiguousBatch, OutOfCredits, Reply, TransientError
from .prompt import check_version, default_version, reply_limit, system_prompt, user_message

MODEL = "claude-sonnet-5-5"


def _usage(u) -> dict:
    return {
        "input_tokens": u.input_tokens or 0,
        "output_tokens": u.output_tokens or 0,
        "cache_creation_input_tokens": getattr(u, "cache_creation_input_tokens", 0) or 0,
        "cache_read_input_tokens": getattr(u, "cache_read_input_tokens", 0) or 0,
    }


def _text(message) -> str:
    return "".join(b.text for b in message.content if b.type == "text")


def is_out_of_credits(e) -> bool:
    """402 billing_error, or the 400 "credit balance is too low" the API sends to an empty account."""
    if e.status_code == 402 or getattr(e, "type", None) == "billing_error":
        return True
    return e.status_code == 400 and "credit balance" in str(getattr(e, "message", e)).lower()


class AnthropicJudge:
    name = "claude"
    model = MODEL
    caches_prefix = True

    def __init__(self, client=None, version: str | None = None):
        """version: the judge prompt to send (prompt.VERSIONS); the one locked in project.json if None."""
        self.version = check_version(version) if version else default_version()
        # Claude writes the reply only (no thinking), so the limit is the reply format's own
        self.output_limit = reply_limit(self.version)
        if client is None:
            import anthropic

            client = anthropic.Anthropic(max_retries=4)
        self.client = client

    def params(self, text: str) -> dict:
        """Request parameters. No temperature: Sonnet 5.5 rejects non-default sampling values.
        Thinking `between_tools` gives no thinking for a single tool-free turn; `disabled` is a 400."""
        return {
            "model": self.model,
            "max_tokens": self.output_limit,
            # The system prompt is the same for every request, so it is cached (best effort inside a
            # batch; reads cost a tenth of input). costs.py prices the 5-minute cache write.
            "system": [
                {"type": "text", "text": system_prompt(self.version), "cache_control": {"type": "ephemeral"}}
            ],
            "messages": [{"role": "user", "content": user_message(text)}],
            "thinking": {"type": "between_tools"},
        }

    def _call(self, fn, *args, **kwargs):
        """Every request goes through here, so every provider failure becomes one of the stops."""
        import anthropic
        import httpx2  # what the SDK sends with; a drop while a page or file streams in raises it bare

        try:
            return fn(*args, **kwargs)
        except (anthropic.APIConnectionError, httpx2.TransportError) as e:
            raise TransientError(f"{type(e).__name__}: try again later") from e
        except anthropic.APIStatusError as e:
            if is_out_of_credits(e):
                raise OutOfCredits("Anthropic", "credit balance or billing problem") from e
            if isinstance(e, anthropic.RateLimitError) or e.status_code >= 500:
                raise TransientError(f"HTTP {e.status_code}: try again later") from e
            if e.status_code in REFUSED:
                raise AccessRefused(
                    "Anthropic",
                    "ANTHROPIC_API_KEY",
                    f"HTTP {e.status_code}: {REFUSED[e.status_code]}",
                    self.model,
                ) from e
            raise

    def label_one(self, prompt_id: str, text: str) -> Reply:
        import anthropic

        try:
            msg = self._call(self.client.messages.create, **self.params(text))
        except anthropic.BadRequestError as e:
            return Reply(prompt_id, None, {}, f"errored:bad_request:{e.status_code}", {"error": str(e)})
        return Reply(prompt_id, _text(msg), _usage(msg.usage), None, msg.model_dump(mode="json"))

    def create_batch(self, items: list[tuple[str, str]], local_id: str) -> str:
        from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
        from anthropic.types.messages.batch_create_params import Request

        requests = [
            Request(custom_id=pid, params=MessageCreateParamsNonStreaming(**self.params(text)))
            for pid, text in items
        ]
        return self._call(self.client.messages.batches.create, requests=requests).id

    def batch_state(self, batch_id: str) -> str:
        b = self._call(self.client.messages.batches.retrieve, batch_id)
        return "ended" if b.processing_status == "ended" else "running"

    def batch_results(self, batch_id: str) -> Iterator[Reply]:
        # Read the whole stream inside _call: a drop half way is then a retry, not a crash
        rows = self._call(lambda: list(self.client.messages.batches.results(batch_id)))
        for r in rows:
            raw = r.model_dump(mode="json")
            kind = r.result.type
            if kind == "succeeded":
                m = r.result.message
                yield Reply(r.custom_id, _text(m), _usage(m.usage), None, raw)
            elif kind == "errored":
                err = getattr(getattr(r.result, "error", None), "error", None)
                yield Reply(r.custom_id, None, {}, f"errored:{getattr(err, 'type', 'unknown')}", raw)
            else:  # canceled or expired: the request never ran
                yield Reply(r.custom_id, None, {}, kind, raw)

    def find_batch(self, local_id: str, created_after: float, n_requests: int, known: set[str]) -> str | None:
        """Message batches carry no metadata, so match on creation time and request count."""
        hits = []
        # Later pages are fetched while iterating, so the iterating happens inside _call too
        listed = self._call(lambda: list(itertools.islice(self.client.messages.batches.list(limit=100), 200)))
        for b in listed:
            c = b.request_counts
            total = c.processing + c.succeeded + c.errored + c.canceled + c.expired
            recent = b.created_at.timestamp() >= created_after - 120
            if recent and total == n_requests and b.id not in known:
                hits.append(b.id)
        if len(hits) > 1:
            raise AmbiguousBatch(
                f"{len(hits)} Claude batches of {n_requests} requests were created after the crash: "
                f"{hits}. Check them in the Anthropic console, then record the right one."
            )
        return hits[0] if hits else None

    def can_batch(self) -> None:
        """One page of one batch: the batch API answers for this key. Creates nothing."""
        self._call(self.client.messages.batches.list, limit=1)

    def count_tokens(self, text: str) -> int:
        p = self.params(text)
        r = self._call(
            self.client.messages.count_tokens,
            model=p["model"],
            system=p["system"],
            messages=p["messages"],
            thinking=p["thinking"],
        )
        return r.input_tokens
