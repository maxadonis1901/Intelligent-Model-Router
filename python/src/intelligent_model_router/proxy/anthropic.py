"""Reading and changing Anthropic Messages API requests as Claude Code sends them.

What was checked against Claude Code itself (docs/DECISIONS.md, Phase 0):

- It sends `POST /v1/messages?beta=true` with one body for every model; only `output_config.effort`
  differs (Haiku medium, Sonnet and Opus high, Fable xhigh).
- A prompt the person typed is the last user message holding text and no tool result. Messages with the
  role "system" (tool additions mid-conversation) can follow it.
- `x-claude-code-prompt-id` is one id per typed prompt, shared by that prompt's tool turns and subagents;
  requests that belong to no prompt leave it out. `claude -p` leaves it out too.
- `x-claude-code-compaction` marks the request that summarises a conversation.
- History must never be edited: only `model` (and the effort that goes with it) may change.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

SESSION_HEADER = "x-claude-code-session-id"
PROMPT_HEADER = "x-claude-code-prompt-id"
COMPACTION_HEADER = "x-claude-code-compaction"

# Text Claude Code adds around what was typed. It says nothing about the task, so it is not scored.
_ADDED = re.compile(
    r"<(system-reminder|local-command-caveat|local-command-stdout|local-command-stderr)>.*?</\1>",
    re.S,
)
_IMAGE_TOKENS = 1_600  # what an image costs, roughly; its base64 text would count far more


@dataclass(frozen=True)
class Request:
    """What the proxy needs to know about one Messages request."""

    body: dict
    model: str
    typed: str | None  # the text of a newly typed prompt, without what Claude Code added; else None
    first: str  # a fingerprint of the conversation's first message: changes on /clear and compaction
    tools: str  # a fingerprint of the tool names: tells the main agent from a subagent
    stream: bool
    compaction: bool
    prompt_id: str | None
    session_id: str | None

    @property
    def has_tools(self) -> bool:
        return bool(self.body.get("tools"))


def parse(raw: bytes, headers: Mapping[str, str]) -> Request | None:
    """The request, or None if it is not a Messages request the proxy understands (then it is passed on
    unchanged)."""
    try:
        body = json.loads(raw)
    except (ValueError, UnicodeDecodeError, RecursionError):
        return None
    if not isinstance(body, dict):
        return None
    model, messages = body.get("model"), body.get("messages")
    if not isinstance(model, str) or not model or not isinstance(messages, list) or not messages:
        return None
    lower = {k.lower(): v for k, v in headers.items()}
    return Request(
        body=body,
        model=model,
        typed=typed_text(messages),
        first=fingerprint(messages[0]),
        tools=_tool_names(body.get("tools")),
        stream=body.get("stream") is True,
        compaction=bool(lower.get(COMPACTION_HEADER)),
        prompt_id=lower.get(PROMPT_HEADER) or None,
        session_id=lower.get(SESSION_HEADER) or None,
    )


def typed_text(messages: list) -> str | None:
    """The newly typed prompt's text, or None when the request continues a turn (a tool result) or has
    nothing typed in it."""
    last = next(
        (m for m in reversed(messages) if isinstance(m, dict) and m.get("role") in ("user", "assistant")),
        None,
    )
    if last is None or last.get("role") != "user":
        return None
    content = last.get("content")
    if isinstance(content, str):
        parts = [content]
    elif isinstance(content, list):
        blocks = [b for b in content if isinstance(b, dict)]
        if any(b.get("type") == "tool_result" for b in blocks):
            return None
        parts = [b["text"] for b in blocks if b.get("type") == "text" and isinstance(b.get("text"), str)]
    else:
        return None
    text = "\n\n".join(p for p in (_ADDED.sub("", part).strip() for part in parts) if p)
    return text or None


def fingerprint(message: Any) -> str:
    """A short hash of a message. Cache markers are left out: Claude Code moves them as a chat grows."""
    return hashlib.sha256(_canonical(_without_cache_marks(message)).encode()).hexdigest()[:16]


def _tool_names(tools: Any) -> str:
    if not isinstance(tools, list):
        return ""
    names = sorted(str(t.get("name") or t.get("type")) for t in tools if isinstance(t, dict))
    return hashlib.sha256("\n".join(names).encode()).hexdigest()[:16]


def _without_cache_marks(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _without_cache_marks(v) for k, v in value.items() if k != "cache_control"}
    if isinstance(value, list):
        return [_without_cache_marks(v) for v in value]
    return value


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def estimate_tokens(body: Mapping[str, Any], *, skip_last: bool = False) -> int:
    """A rough size of the request in tokens (about 4 characters each; an image counts 1,600).

    With `skip_last`, the last message is left out: what is already in the conversation before a new
    prompt. Used when no reply has been seen yet to say what is cached.
    """
    messages = list(body.get("messages") or [])
    if skip_last and messages:
        messages = messages[:-1]
    images = 0

    def strip(value: Any) -> Any:
        nonlocal images
        if isinstance(value, dict):
            if value.get("type") in ("image", "document") and isinstance(value.get("source"), dict):
                images += 1
                return None
            return {k: strip(v) for k, v in value.items()}
        if isinstance(value, list):
            return [strip(v) for v in value]
        return value

    parts = [strip(body.get(k)) for k in ("system", "tools")] + [strip(messages)]
    chars = sum(len(_canonical(p)) for p in parts if p)
    return chars // 4 + images * _IMAGE_TOKENS


def with_model(body: Mapping[str, Any], model_id: str, effort: str | None) -> dict:
    """A copy of `body` sent to `model_id`, with that model's effort if the request set one.

    Nothing else changes: the history, the system prompt and the tools must stay exactly as sent.
    """
    out = dict(body)
    out["model"] = model_id
    config = body.get("output_config")
    if effort and isinstance(config, dict) and "effort" in config:
        out["output_config"] = {**config, "effort": effort}
    return out


def encode(body: Mapping[str, Any]) -> bytes:
    # ASCII escapes: the same JSON, and a lone surrogate from a cut emoji (which JSON.stringify sends)
    # is written back as it came instead of failing to encode.
    return json.dumps(body, ensure_ascii=True, separators=(",", ":")).encode()


def error_body(kind: str, message: str) -> bytes:
    """An error in the API's own shape, so Claude Code shows it as it shows the API's errors."""
    return encode({"type": "error", "error": {"type": kind, "message": message}})


__all__ = [
    "COMPACTION_HEADER",
    "PROMPT_HEADER",
    "SESSION_HEADER",
    "Request",
    "encode",
    "error_body",
    "estimate_tokens",
    "fingerprint",
    "parse",
    "typed_text",
    "with_model",
]
