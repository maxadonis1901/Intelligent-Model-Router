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
  What Codex itself writes as a user message is not a prompt (proxy/codex.py).
- Only `model` changes, and the reasoning effort: to the one `proxy.openai.models` sets for that model,
  or, when the request's own is one the model does not take, to the closest it does.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from typing import Any, Literal

from intelligent_model_router.proxy import codex
from intelligent_model_router.proxy.fallback import Reason
from intelligent_model_router.proxy.targets import ALIAS, KEEP, OWNER, Target, targets

API = Literal["chat", "responses"]
PATHS: dict[str, API] = {"/chat/completions": "chat", "/responses": "responses"}

_SKIP_ROLES = ("system", "developer")
_TEXT_PARTS = ("text", "input_text")
_MONEY_WORDS = ("quota", "billing", "credit", "balance", "spend")
# Out of credit, or a plan's limit reached: every model would refuse the same way.
_SPENT = (
    "insufficient_quota",
    "usage_limit_reached",
    "usage_not_included",
    "spend_limit_reached",
    "credit_balance_exhausted",
    "organization_usage_limit_exceeded",
)
_BUSY = ("overloaded", "rate_limit", "slow_down")
_IMAGE_TOKENS = 1_600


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
    thread: str | None  # the tool's own conversation id (Codex's `thread-id` header, `prompt_cache_key`
    #                     or `user`), when sent
    stream: bool


def parse(raw: bytes, api: API, headers: Mapping[str, str] | None = None) -> Request | None:
    """The request, or None if it is not one the proxy understands (then it goes on unchanged).

    Codex names the conversation and its own helpers in `headers`: with them a conversation stays the
    same one after a compaction has replaced its messages.
    """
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
    sent = {k.lower(): v for k, v in (headers or {}).items()}
    thread, helper = sent.get("thread-id"), sent.get("x-openai-subagent", "")
    compacting = helper == "compact"
    if thread:
        first = "" if compacting else helper
    else:
        first = fingerprint(next((i for i in items if _role(i) == "user"), items[0] if items else ""))
    return Request(
        body=body,
        api=api,
        model=body["model"],
        typed=None if compacting else _typed(items),
        last_typed=next((t for i in reversed(items) if _role(i) == "user" and (t := _read(i)[1])), None),
        first=first,
        turn=fingerprint([len(items), items[-1] if items else None]),
        continues=previous if isinstance(previous, str) and previous else None,
        thread=thread
        or next((v for k in ("prompt_cache_key", "user") if isinstance(v := body.get(k), str) and v), None),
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


def _read(item: dict) -> tuple[codex.Kind, str | None]:
    """What a user message is (a prompt, a note of Codex's, a compaction), and the text typed in it."""
    content = item.get("content")
    if isinstance(content, str):
        parts = [content]
    elif isinstance(content, list):
        parts = [
            p["text"]
            for p in content
            if isinstance(p, dict) and p.get("type") in _TEXT_PARTS and isinstance(p.get("text"), str)
        ]
    else:
        parts = []
    return codex.read([p for p in parts if p.strip()])


def _typed(items: list) -> str | None:
    for item in reversed(items):
        role = _role(item)
        if role in _SKIP_ROLES:
            continue
        if role != "user":
            return None  # a tool result, a tool call or the assistant's own turn: the task goes on
        kind, text = _read(item)
        if kind != "note":
            return text
    return None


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


def with_model(
    body: Mapping[str, Any], api: API, target: Target, fit: Callable[[str, str], str] | None = None
) -> dict:
    """A copy of `body` for `target`. Nothing else changes: the history and the tools stay as sent.

    `fit(model id, effort)` gives the closest effort the model takes to the one the request asks for.
    """
    out = dict(body)
    out["model"] = target.id
    effort = target.effort
    if effort is KEEP:
        own = _effort(body, api)
        if own is None or fit is None:
            return out
        effort = fit(target.id, own)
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


def _effort(body: Mapping[str, Any], api: API) -> str | None:
    """The reasoning effort the request itself asks for."""
    reasoning = body.get("reasoning")
    if api == "chat":
        value = body.get("reasoning_effort")
    else:
        value = reasoning.get("effort") if isinstance(reasoning, Mapping) else None
    return value if isinstance(value, str) and value else None


def encode(body: Mapping[str, Any]) -> bytes:
    return json.dumps(body, ensure_ascii=True, separators=(",", ":")).encode()


def error_body(message: str, kind: str = "invalid_request_error", code: str | None = None) -> bytes:
    """An error in the OpenAI API's own shape, so the tool shows it as it shows the API's errors."""
    return encode({"error": {"message": message, "type": kind, "param": None, "code": code}})


# ----------------------------------------------------------------------------------- the reply


def reason_for(status: int, body: bytes | Any) -> Reason | None:
    """Why an error means the next model should answer, or None (then it is passed back as it is).

    **unavailable**: the model does not exist or this account may not use it (an error naming the model).
    **busy**: rate limited (429) or overloaded (503, or an overloaded error as a stream's first event).
    Running out of quota, credit or a plan's limit is never a reason: every model would refuse the same way.
    """
    error = _error(body)
    code = str(error.get("code") or "").lower()
    kind = str(error.get("type") or "").lower()
    message = str(error.get("message") or "").lower()
    if code in _SPENT or kind in _SPENT or any(word in message for word in _MONEY_WORDS):
        return None
    if status == 400:
        # "The '...' model is not supported when using Codex with a ChatGPT account."
        refused = not code and not kind and "model is not supported" in message
        return "unavailable" if code == "model_not_found" or refused else None
    if status in (403, 404):
        named = code == "model_not_found" or (not code and "model" in message)
        return "unavailable" if named else None
    if status in (429, 503, 529):
        return "busy"
    if status == 200:
        if code == "model_not_found":
            return "unavailable"
        said = f"{code} {kind} {message}"
        return "busy" if any(word in said for word in _BUSY) else None
    return None


def event_reason(event: Any) -> Reason | None:
    """Why a stream's first event means another model should answer: an error as the first event.

    Chat Completions sends `data: {"error": {...}}`; Responses sends `event: error` with
    `{"type": "error", ...}`, or `response.failed` with the error in its response.
    """
    data = event.json()
    if isinstance(data, dict) and data.get("type") == "response.failed":
        return reason_for(200, data.get("response"))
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
    if isinstance(body.get("detail"), str):  # the API behind Codex with a ChatGPT sign-in
        return {"message": body["detail"]}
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


def with_names(raw: bytes, names: list[str], ids: Collection[str] = ()) -> bytes | None:
    """The upstream's model list with `names` added, so tools that pick from the list can choose them.

    Codex's own list (`{"models": [...]}`) says how to use each model, so `imr` is added there as a copy
    of the first of `ids` that it lists (the model imr falls back on), with the smallest context window
    of them all: any of them may answer.

    None if the reply is not a model list (then it is passed back as it came).
    """
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeDecodeError, RecursionError):
        return None
    if not isinstance(data, dict):
        return None
    if isinstance(data.get("models"), list):
        added = _codex_model(data["models"], ids)
        return _dump({**data, "models": [*data["models"], added]}) if added else None
    if not isinstance(data.get("data"), list):
        return None
    listed = {m.get("id") for m in data["data"] if isinstance(m, dict)}
    more = [
        {"id": name, "object": "model", "created": 0, "owned_by": OWNER}
        for name in names
        if name not in listed
    ]
    return _dump({**data, "data": [*data["data"], *more]})


def _codex_model(listed: list, ids: Collection[str]) -> dict | None:
    """`imr` as an entry of Codex's model list, or None if it is there or none of `ids` is."""
    by_slug = {m["slug"]: m for m in listed if isinstance(m, dict) and isinstance(m.get("slug"), str)}
    found = [by_slug[i] for i in ids if i in by_slug]
    if ALIAS in by_slug or not found:
        return None
    entry = {**found[0], "slug": ALIAS, "display_name": ALIAS}
    entry["description"] = "Picks the model for each prompt."
    for key in ("context_window", "max_context_window"):
        sizes = [size for m in found if (size := _int(m.get(key))) is not None]
        if key in entry and sizes:
            entry[key] = min(sizes)
    return entry


def _dump(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False).encode()


__all__ = [
    "ALIAS",
    "API",
    "KEEP",
    "OWNER",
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
