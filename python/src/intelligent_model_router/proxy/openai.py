"""Reading and changing OpenAI-style requests, for tools that speak the OpenAI API.

    OPENAI_BASE_URL=http://127.0.0.1:4747/openai/v1   and the model   imr

Two APIs are routed: Chat Completions (`POST /chat/completions`, what most tools send) and Responses
(`POST /responses`, what Codex sends). Every other request passes on to `proxy.openai.upstream` unchanged.

What is routed, and what is not (docs/DECISIONS.md, Phase 8):

- Only a request for the model **`imr`** is routed. A tool's request for a real model id goes on as it
  came, so the cheap calls a tool makes on its own (titles, commit messages, a "weak model") stay where
  the tool sends them. The short names in `proxy.openai.models` (`haiku`, `sonnet`, `opus`) work as
  plain names for their ids.
- A prompt the person typed is the last user message, with nothing after it but system or developer
  messages. A tool result after it means the task goes on: it keeps the model its prompt was given.
- Only `model` changes, and the reasoning effort when `proxy.openai.models` sets one for that model.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

from intelligent_model_router.proxy.fallback import Reason

ALIAS = "imr"  # the model name that asks the proxy to choose
API = Literal["chat", "responses"]
PATHS: dict[str, API] = {"/chat/completions": "chat", "/responses": "responses"}
OWNER = "intelligent-model-router"

_SKIP_ROLES = ("system", "developer")
_TEXT_PARTS = ("text", "input_text")
_MONEY_WORDS = ("quota", "billing", "credit", "balance", "spend")
_IMAGE_TOKENS = 1_600


class _Keep:
    """The request's own reasoning effort stays as it was sent."""

    def __repr__(self) -> str:
        return "KEEP"


KEEP: Any = _Keep()


@dataclass(frozen=True)
class Target:
    """What one short name means at the upstream: its model id, and the reasoning effort to send.

    `effort` is KEEP (send the request's own), None (remove it: the model takes none) or a value.
    """

    id: str
    effort: Any = KEEP


def targets(setting: Mapping[str, Any] | None) -> dict[str, Target]:
    """`proxy.openai.models` read: a short name is mapped to an id, or to {id, reasoning_effort}."""
    out: dict[str, Target] = {}
    for name, value in (setting or {}).items():
        if isinstance(value, str) and value:
            out[name] = Target(value)
        elif isinstance(value, Mapping) and isinstance(value.get("id"), str) and value["id"]:
            out[name] = Target(value["id"], value.get("reasoning_effort", KEEP))
    return out


@dataclass(frozen=True)
class Request:
    """What the proxy needs to know about one Chat Completions or Responses request."""

    body: dict
    api: API
    model: str
    typed: str | None  # the newly typed prompt; None when the request goes on with a task
    last_typed: str | None  # the last thing the person typed anywhere in it (for a task the proxy never saw)
    first: str  # a fingerprint of the conversation's first user message
    turn: str  # a fingerprint of the last message and the count: the same prompt sent again matches
    continues: str | None  # Responses' previous_response_id: the conversation goes on from that reply
    thread: str | None  # the tool's own conversation id (`prompt_cache_key`, else `user`), when sent
    stream: bool


def parse(raw: bytes, api: API) -> Request | None:
    """The request, or None if it is not one the proxy understands (then it goes on unchanged)."""
    try:
        body = json.loads(raw)
    except (ValueError, UnicodeDecodeError, RecursionError):
        return None
    if not isinstance(body, dict) or not isinstance(body.get("model"), str) or not body["model"]:
        return None
    items = _items(body, api)
    if items is None:
        return None
    previous = body.get("previous_response_id") if api == "responses" else None
    first = next((i for i in items if _role(i) == "user"), items[0] if items else "")
    return Request(
        body=body,
        api=api,
        model=body["model"],
        typed=_typed(items),
        last_typed=next((t for i in reversed(items) if _role(i) == "user" and (t := _text(i))), None),
        first=fingerprint(first),
        turn=fingerprint([len(items), items[-1] if items else None]),
        continues=previous if isinstance(previous, str) and previous else None,
        thread=next(
            (v for k in ("prompt_cache_key", "user") if isinstance(v := body.get(k), str) and v), None
        ),
        stream=body.get("stream") is True,
    )


def _items(body: dict, api: API) -> list | None:
    """The conversation as a list: Chat's `messages`, or Responses' `input` (a string is one message)."""
    if api == "chat":
        messages = body.get("messages")
        return messages if isinstance(messages, list) and messages else None
    given = body.get("input")
    if isinstance(given, str):
        return [{"role": "user", "content": given}]
    return given if isinstance(given, list) else None


def _role(item: Any) -> str | None:
    """A message's role; None for anything that is not a message (a tool call, its output, reasoning)."""
    if not isinstance(item, dict):
        return None
    if item.get("type") not in (None, "message"):
        return None
    role = item.get("role")
    return role if isinstance(role, str) else None


def _text(item: Any) -> str | None:
    content = item.get("content") if isinstance(item, dict) else None
    if isinstance(content, str):
        parts = [content]
    elif isinstance(content, list):
        parts = [
            p["text"]
            for p in content
            if isinstance(p, dict) and p.get("type") in _TEXT_PARTS and isinstance(p.get("text"), str)
        ]
    else:
        return None
    text = "\n\n".join(p.strip() for p in parts if p.strip())
    return text or None


def _typed(items: list) -> str | None:
    last = next((i for i in reversed(items) if _role(i) not in _SKIP_ROLES), None)
    if last is None or _role(last) != "user":
        return None  # a tool result, a tool call or the assistant's own turn: the task goes on
    return _text(last)


def fingerprint(value: Any) -> str:
    text = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def estimate_tokens(request: Request) -> int:
    """A rough size in tokens of what comes before the new prompt (about 4 characters each)."""
    items = _items(request.body, request.api) or []
    images = 0

    def strip(value: Any) -> Any:
        nonlocal images
        if isinstance(value, dict):
            if value.get("type") in ("image_url", "input_image", "input_file", "file"):
                images += 1
                return None
            return {k: strip(v) for k, v in value.items()}
        if isinstance(value, list):
            return [strip(v) for v in value]
        return value

    parts = [strip(request.body.get(k)) for k in ("instructions", "tools")] + [strip(items[:-1])]
    chars = sum(len(json.dumps(p, ensure_ascii=False)) for p in parts if p)
    return chars // 4 + images * _IMAGE_TOKENS


def with_model(body: Mapping[str, Any], api: API, target: Target) -> dict:
    """A copy of `body` for `target`. Nothing else changes: the history and the tools stay as sent."""
    out = dict(body)
    out["model"] = target.id
    effort = target.effort
    if effort is KEEP:
        return out
    if api == "chat":
        if effort is None:
            out.pop("reasoning_effort", None)
        else:
            out["reasoning_effort"] = effort
        return out
    reasoning = dict(out["reasoning"]) if isinstance(out.get("reasoning"), dict) else {}
    if effort is None:
        reasoning.pop("effort", None)
    else:
        reasoning["effort"] = effort
    if reasoning:
        out["reasoning"] = reasoning
    else:
        out.pop("reasoning", None)
    return out


def encode(body: Mapping[str, Any]) -> bytes:
    return json.dumps(body, ensure_ascii=True, separators=(",", ":")).encode()


def error_body(message: str, kind: str = "invalid_request_error", code: str | None = None) -> bytes:
    """An error in the OpenAI API's own shape, so the tool shows it as it shows the API's errors."""
    return encode({"error": {"message": message, "type": kind, "param": None, "code": code}})


# ----------------------------------------------------------------------------------- the reply


def reason_for(status: int, body: bytes | Any) -> Reason | None:
    """Why an error means the next model should answer, or None (then it is passed back as it is).

    **unavailable**: the model does not exist or this key may not use it (404 or 403 naming the model).
    **busy**: rate limited (429) or overloaded (503, or an overloaded error as a stream's first event).
    Running out of quota or credit is never a reason: every model would refuse the same way.
    """
    error = _error(body)
    code = str(error.get("code") or "").lower()
    kind = str(error.get("type") or "").lower()
    message = str(error.get("message") or "").lower()
    if "insufficient_quota" in (code, kind) or any(word in message for word in _MONEY_WORDS):
        return None
    if status in (403, 404):
        named = code == "model_not_found" or (not code and "model" in message)
        return "unavailable" if named else None
    if status in (429, 503, 529):
        return "busy"
    if status == 200:
        said = f"{code} {kind} {message}"
        return "busy" if "overloaded" in said or "rate_limit" in said else None
    return None


def event_reason(event: Any) -> Reason | None:
    """Why a stream's first event means another model should answer: an error as the first event.

    Chat Completions sends `data: {"error": {...}}`; Responses sends `event: error` with
    `{"type": "error", ...}`.
    """
    data = event.json()
    if event.name == "error" or (isinstance(data, dict) and (data.get("type") == "error" or "error" in data)):
        return reason_for(200, data)
    return None


def _error(body: bytes | Any) -> dict:
    if isinstance(body, bytes | bytearray):
        try:
            body = json.loads(body)
        except (ValueError, UnicodeDecodeError):
            return {}
    if not isinstance(body, dict):
        return {}
    inner = body.get("error")
    if isinstance(inner, dict):
        return inner
    return body if body.get("type") == "error" else {}  # a Responses stream's error event


class Usage:
    """Token counts of one reply, in the Messages API's terms (so the cache maths can use them), and the
    Responses reply's id (so a later request naming it as `previous_response_id` keeps its model)."""

    def __init__(self) -> None:
        self.counts: dict[str, int] = {}
        self.model: str | None = None
        self.response_id: str | None = None
        self.done = False

    def see(self, event: Any) -> None:
        data = event.json()
        if not isinstance(data, dict):
            return
        if data.get("object") == "chat.completion.chunk":
            self.model = data.get("model") or self.model
            self._chat(data.get("usage"))
            return
        response = data.get("response")
        if isinstance(response, dict):
            self._response(response)
            if data.get("type") == "response.completed":
                self.done = True

    def see_reply(self, reply: Any) -> None:
        if not isinstance(reply, dict):
            return
        if reply.get("object") == "chat.completion":
            self.model = reply.get("model") or self.model
            self._chat(reply.get("usage"))
            self.done = True
        elif reply.get("object") == "response":
            self._response(reply)
            self.done = True

    def _response(self, response: dict) -> None:
        if isinstance(response.get("id"), str):
            self.response_id = response["id"]
        self.model = response.get("model") or self.model
        usage = response.get("usage")
        if isinstance(usage, dict):
            cached = _int((usage.get("input_tokens_details") or {}).get("cached_tokens"))
            self._set(_int(usage.get("input_tokens")), cached, _int(usage.get("output_tokens")))

    def _chat(self, usage: Any) -> None:
        if isinstance(usage, dict):
            cached = _int((usage.get("prompt_tokens_details") or {}).get("cached_tokens"))
            self._set(_int(usage.get("prompt_tokens")), cached, _int(usage.get("completion_tokens")))

    def _set(self, given: int | None, cached: int | None, output: int | None) -> None:
        if given is None:
            return
        cached = min(cached or 0, given)
        self.counts = {
            "input_tokens": given - cached,
            "cache_read_input_tokens": cached,
            "cache_creation_input_tokens": 0,
            "output_tokens": output or 0,
        }

    def __bool__(self) -> bool:
        return bool(self.counts)


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def with_names(raw: bytes, names: list[str]) -> bytes | None:
    """The upstream's model list with `names` added, so tools that pick from the list can choose them.

    None if the reply is not a model list (then it is passed back as it came).
    """
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeDecodeError, RecursionError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("data"), list):
        return None
    listed = {m.get("id") for m in data["data"] if isinstance(m, dict)}
    added = [
        {"id": name, "object": "model", "created": 0, "owned_by": OWNER}
        for name in names
        if name not in listed
    ]
    return json.dumps({**data, "data": [*data["data"], *added]}, ensure_ascii=False).encode()


__all__ = [
    "ALIAS",
    "API",
    "KEEP",
    "PATHS",
    "Request",
    "Target",
    "Usage",
    "encode",
    "error_body",
    "estimate_tokens",
    "event_reason",
    "fingerprint",
    "parse",
    "reason_for",
    "targets",
    "with_model",
    "with_names",
]
