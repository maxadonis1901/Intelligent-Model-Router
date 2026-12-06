"""Claude judge through the Anthropic Python SDK (facts in docs/VERIFIED.md, "Judge models")."""

from __future__ import annotations

from .judge import REFUSED, AccessRefused, OutOfCredits, Reply, TransientError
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
            # The system prompt is the same for every request, so it is cached (reads cost a tenth of
            # input). costs.py prices the 5-minute cache write.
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
