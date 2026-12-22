"""Reading and changing Gemini API requests, for Antigravity and other tools that speak it.

    AGY_LLM_GATEWAY_URL=http://127.0.0.1:4747   and the model   imr

The model is named in the address, not in the body:

    POST /v1beta/models/imr:streamGenerateContent?alt=sse
    POST /v1beta1/projects/P/locations/L/publishers/google/models/imr:generateContent

Both forms are served (Antigravity's gateway mode uses both); the second is written as the first when the
upstream is the Gemini API, which knows only that one. As on the OpenAI side, only the model `imr` is
routed: a prompt the person typed is the last message, with text in it and no tool result; anything else
goes on with its task and keeps the task's model. Only the model changes, and the thinking level when
`proxy.gemini.models` sets one or the chosen model does not take the request's own.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote, unquote, urlsplit

from intelligent_model_router.proxy.fallback import Reason
from intelligent_model_router.proxy.openai import fingerprint
from intelligent_model_router.proxy.targets import ALIAS, KEEP, Target

GENERATE = ("generateContent", "streamGenerateContent")

_CALL = re.compile(
    r"^/(?P<version>v1|v1alpha|v1beta|v1beta1)"
    r"(?P<cloud>/projects/[^/]+/locations/[^/]+/publishers/google)?"
    r"/models/(?P<model>[^/:]+)(?::(?P<method>\w+))?$"
)
_OURS = re.compile(r"^(/upload|/download)?/(v1alpha|v1beta1?)([/:]|$)")
_METRICS = re.compile(r"^/v1beta1?:\w+$")
_TYPED = re.compile(r"<USER_REQUEST>(.*?)</USER_REQUEST>", re.DOTALL)
# "Quota" and "billing" are not here: Gemini's rate limits are per model and their message names both.
_SPENT = ("credit", "prepay", "spending", "spend cap", "spend limit")
_NO_ACCESS = re.compile(r"\blimit: 0\b")  # a key whose plan has none of this model's quota
_IMAGE_TOKENS = 1_600
_STATUSES = {
    400: "INVALID_ARGUMENT",
    403: "PERMISSION_DENIED",
    404: "NOT_FOUND",
    413: "INVALID_ARGUMENT",
    502: "UNAVAILABLE",
}


@dataclass(frozen=True)
class Call:
    """One address that names a model."""

    version: str
    cloud: str  # "/projects/.../publishers/google" for the Google Cloud form, else ""
    model: str
    method: str | None  # generateContent, countTokens, ...; None for the model's own entry
    query: str

    def path(self, model: str, *, cloud: bool) -> str:
        """The address for `model`. `cloud` False writes the Google Cloud form as the Gemini API's."""
        version, prefix = self.version, self.cloud
        if prefix and not cloud:
            version, prefix = "v1beta", ""
        method = f":{self.method}" if self.method else ""
        query = f"?{self.query}" if self.query else ""
        return f"/{version}{prefix}/models/{quote(model, safe='-._~@')}{method}{query}"


def call(url: str) -> Call | None:
    """The model call `url` is, or None for any other address."""
    split = urlsplit(url)
    found = _CALL.match(split.path)
    if found is None:
        return None
    return Call(
        version=found["version"],
        cloud=found["cloud"] or "",
        model=unquote(found["model"]),
        method=found["method"],
        query=split.query,
    )


def owns(path: str) -> bool:
    """Whether `path` is the Gemini API's. Anthropic's API is all under /v1, where only a call with a
    `:method` is Gemini's."""
    if _OURS.match(path):
        return True
    found = _CALL.match(path)
    return found is not None and (found["method"] is not None or bool(found["cloud"]))


def is_metrics(path: str) -> bool:
    """Antigravity's background calls to its gateway, which only want `200 {}` back."""
    return _METRICS.match(path) is not None


def is_model_list(path: str) -> bool:
    return path.rstrip("/") in ("/v1beta/models", "/v1alpha/models")


# ----------------------------------------------------------------------------------- the request


@dataclass(frozen=True)
class Request:
    """What the proxy needs to know about one generateContent request."""

    body: dict
    model: str
    typed: str | None  # the newly typed prompt; None when the request goes on with a task
    last_typed: str | None  # the last thing the person typed anywhere in it
    first: str  # a fingerprint of the conversation's first message
    turn: str  # a fingerprint of the last message and the count: the same prompt sent again matches
    api: str = "gemini"
    thread: str | None = None  # the Gemini API has no conversation id


def parse(raw: bytes, model: str) -> Request | None:
    """The request, or None if it is not one the proxy understands (then it goes to the default model)."""
    try:
        body = json.loads(raw)
    except (ValueError, UnicodeDecodeError, RecursionError):
        return None
    contents = body.get("contents") if isinstance(body, dict) else None
    if isinstance(contents, dict):
        contents = [contents]
    if not isinstance(contents, list) or not contents:
        return None
    return Request(
        body=body,
        model=model,
        typed=_text(contents[-1]),
        last_typed=next((t for c in reversed(contents) if (t := _text(c))), None),
        first=fingerprint(next((c for c in contents if _text(c)), contents[0])),
        turn=fingerprint([len(contents), contents[-1]]),
    )


def _get(value: Any, name: str) -> Any:
    """A field by its JSON name or its original one; the API takes both (functionCall, function_call)."""
    if not isinstance(value, Mapping):
        return None
    return value.get(name, value.get(_snake(name)))


def _snake(name: str) -> str:
    return re.sub(r"([A-Z])", lambda m: "_" + m[1].lower(), name)


def _text(content: Any) -> str | None:
    """What the person typed in one message; None for the model's own, and for one with a tool result."""
    if not isinstance(content, Mapping) or content.get("role") not in (None, "", "user"):
        return None
    parts = content.get("parts")
    parts = [parts] if isinstance(parts, Mapping) else parts
    if not isinstance(parts, list) or any(_get(p, "functionResponse") is not None for p in parts):
        return None
    texts = [p["text"].strip() for p in parts if isinstance(p, Mapping) and isinstance(p.get("text"), str)]
    text = "\n\n".join(t for t in texts if t)
    marked = "\n\n".join(t for m in _TYPED.findall(text) if (t := m.strip()))
    return marked or text or None


def estimate_tokens(request: Request) -> int:
    """A rough size in tokens of what comes before the new prompt (about 4 characters each)."""
    files = 0

    def strip(value: Any) -> Any:
        nonlocal files
        if isinstance(value, Mapping):
            if any(_get(value, k) is not None for k in ("inlineData", "fileData")):
                files += 1
                return None
            return {k: strip(v) for k, v in value.items()}
        if isinstance(value, list):
            return [strip(v) for v in value]
        return value

    contents = request.body["contents"]
    before = contents[:-1] if isinstance(contents, list) else []
    parts = [strip(_get(request.body, k)) for k in ("systemInstruction", "tools")] + [strip(before)]
    chars = sum(len(json.dumps(p, ensure_ascii=False)) for p in parts if p)
    return chars // 4 + files * _IMAGE_TOKENS


def with_model(body: Mapping[str, Any], target: Target, fit: Callable[[str, str], str] | None = None) -> dict:
    """A copy of `body` for `target`. The history, the tools and the thought signatures stay as sent."""
    out = _renamed(dict(body), target.id)
    config_key = "generation_config" if "generation_config" in out else "generationConfig"
    config = dict(out[config_key]) if isinstance(out.get(config_key), Mapping) else {}
    thinking_key = "thinking_config" if "thinking_config" in config else "thinkingConfig"
    thinking = dict(config[thinking_key]) if isinstance(config.get(thinking_key), Mapping) else {}
    level_key = "thinking_level" if "thinking_level" in thinking else "thinkingLevel"
    own = thinking.get(level_key)

    level = target.effort
    if level is KEEP:
        if not isinstance(own, str) or fit is None:
            return out
        level = fit(target.id, own)
    if level is None:
        if level_key not in thinking:
            return out
        thinking.pop(level_key)
    else:
        thinking[level_key] = level.upper() if isinstance(own, str) and own.isupper() else level
        # A request may set a level or a budget, not both.
        thinking.pop("thinkingBudget", None)
        thinking.pop("thinking_budget", None)
    if thinking:
        config[thinking_key] = thinking
    else:
        config.pop(thinking_key, None)
    out[config_key] = config
    if not config:
        out.pop(config_key)
    return out


def _renamed(body: dict, model: str) -> dict:
    """`body` with the model it names itself, where it does (countTokens wraps a whole request)."""
    if isinstance(body.get("model"), str):
        prefix, slash, _ = body["model"].rpartition("/")
        body["model"] = f"{prefix}{slash}{model}"
    for key in ("generateContentRequest", "generate_content_request"):
        if isinstance(body.get(key), Mapping):
            body[key] = _renamed(dict(body[key]), model)
    return body


def renamed(raw: bytes, model: str) -> bytes:
    """`raw` with the model it names itself changed to `model`; as it came if it names none."""
    try:
        body = json.loads(raw)
    except (ValueError, UnicodeDecodeError, RecursionError):
        return raw
    if not isinstance(body, dict):
        return raw
    changed = _renamed(dict(body), model)
    return raw if changed == body else encode(changed)


def encode(body: Mapping[str, Any]) -> bytes:
    return json.dumps(body, ensure_ascii=True, separators=(",", ":")).encode()


def with_key(headers: Iterable[tuple[str, str]]) -> list[tuple[str, str]]:
    """`headers` for the Gemini API itself. Antigravity sends its gateway key as `Authorization: Bearer`,
    and the API takes a key in `x-goog-api-key`. A Google sign-in's token (`ya29.`) stays where it is."""
    pairs = list(headers)
    if any(name.lower() == "x-goog-api-key" for name, _ in pairs):
        return [(n, v) for n, v in pairs if n.lower() != "authorization" or _is_token(v)]
    out = []
    for name, value in pairs:
        kind, _, key = value.partition(" ")
        if name.lower() == "authorization" and kind.lower() == "bearer" and not _is_token(value):
            out.append(("x-goog-api-key", key.strip()))
        else:
            out.append((name, value))
    return out


def _is_token(value: str) -> bool:
    return value.partition(" ")[2].strip().startswith("ya29.")


# ----------------------------------------------------------------------------------- the reply


def error_body(status: int, message: str) -> bytes:
    """An error in the Gemini API's own shape, so the tool shows it as it shows the API's errors."""
    return encode(
        {"error": {"code": status, "message": message, "status": _STATUSES.get(status, "INTERNAL")}}
    )


def reason_for(status: int, body: bytes | Any) -> Reason | None:
    """Why an error means the next model should answer, or None (then it is passed back as it is).

    **unavailable**: the model does not exist, or this key may not use it.
    **busy**: over this model's rate limit (429) or overloaded (503). Gemini's limits are per model, so
    another one may still answer. Running out of credit is no reason: every model would refuse.
    """
    error = _error(body)
    message = str(error.get("message") or "").lower()
    if any(word in message for word in _SPENT):
        return None
    if status in (403, 404):
        return "unavailable" if "model" in message else None
    if status == 429:
        return "unavailable" if _NO_ACCESS.search(message) else "busy"
    return "busy" if status == 503 else None


def event_reason(event: Any) -> Reason | None:
    """The same for a stream whose first event is an error."""
    error = _error(event.json())
    if not error:
        return None
    named = f"{error.get('code')} {error.get('status')}".lower()
    for status, words in (
        (404, ("404", "not_found")),
        (403, ("403", "permission_denied")),
        (429, ("429", "resource_exhausted", "rate_limit_exceeded", "quota_exceeded")),
        (503, ("503", "unavailable")),
    ):
        if any(word in named for word in words):
            return reason_for(status, {"error": error})
    return None


def _error(body: bytes | Any) -> dict:
    if isinstance(body, bytes | bytearray):
        try:
            body = json.loads(body)
        except (ValueError, UnicodeDecodeError):
            return {}
    if isinstance(body, list) and body:  # a stream asked for without alt=sse is one JSON list
        body = body[0]
    inner = body.get("error") if isinstance(body, Mapping) else None
    return dict(inner) if isinstance(inner, Mapping) else {}


class Usage:
    """Token counts of one reply, in the Messages API's terms, so the cache maths can use them. Each event
    of a stream carries the counts so far, and the last ones stand."""

    def __init__(self) -> None:
        self.counts: dict[str, int] = {}
        self.model: str | None = None
        self.done = False  # nothing in a stream says that no more counts follow

    def see(self, event: Any) -> None:
        self._read(event.json())

    def see_reply(self, reply: Any) -> None:
        for part in reply if isinstance(reply, list) else [reply]:
            self._read(part)
        self.done = True

    def _read(self, data: Any) -> None:
        if not isinstance(data, Mapping):
            return
        if isinstance(data.get("modelVersion"), str):
            self.model = data["modelVersion"]
        usage = data.get("usageMetadata")
        if not isinstance(usage, Mapping) or not isinstance(usage.get("promptTokenCount"), int):
            return

        def count(name: str) -> int:
            value = usage.get(name)
            return value if isinstance(value, int) and not isinstance(value, bool) else 0

        given = count("promptTokenCount") + count("toolUsePromptTokenCount")
        cached = min(count("cachedContentTokenCount"), given)
        self.counts = {
            "input_tokens": given - cached,
            "cache_read_input_tokens": cached,
            "cache_creation_input_tokens": 0,
            "output_tokens": count("candidatesTokenCount") + count("thoughtsTokenCount"),
        }

    def __bool__(self) -> bool:
        return bool(self.counts)


# ----------------------------------------------------------------------------------- the model list


def with_alias(raw: bytes, ids: Collection[str]) -> bytes | None:
    """The API's model list with `imr` first: a copy of the entry of the model it falls back on, with the
    smallest limits of all the models that may answer. None if the reply is not a list with one of them."""
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeDecodeError, RecursionError):
        return None
    listed = data.get("models") if isinstance(data, dict) else None
    if not isinstance(listed, list):
        return None
    by_id = {_id(m): m for m in listed if _id(m)}
    found = [by_id[i] for i in ids if i in by_id]
    if ALIAS in by_id or not found:
        return None
    entry = _alias(found[0])
    for key in ("inputTokenLimit", "outputTokenLimit"):
        sizes = [m[key] for m in found if isinstance(m.get(key), int)]
        if key in entry and sizes:
            entry[key] = min(sizes)
    return json.dumps({**data, "models": [entry, *listed]}, ensure_ascii=False).encode()


def as_alias(raw: bytes) -> bytes | None:
    """One model's entry, named `imr`."""
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeDecodeError, RecursionError):
        return None
    return json.dumps(_alias(data), ensure_ascii=False).encode() if _id(data) else None


def _id(model: Any) -> str | None:
    name = model.get("name") if isinstance(model, Mapping) else None
    return name.rpartition("/")[2] if isinstance(name, str) else None


def _alias(model: Mapping[str, Any]) -> dict:
    prefix, slash, _ = model["name"].rpartition("/")
    entry = {**model, "name": f"{prefix}{slash}{ALIAS}", "displayName": ALIAS}
    entry["description"] = "Picks the model for each prompt."
    if "baseModelId" in entry:
        entry["baseModelId"] = ALIAS
    return entry


__all__ = [
    "GENERATE",
    "Call",
    "Request",
    "Usage",
    "as_alias",
    "call",
    "encode",
    "error_body",
    "estimate_tokens",
    "event_reason",
    "is_metrics",
    "is_model_list",
    "owns",
    "parse",
    "reason_for",
    "renamed",
    "with_alias",
    "with_key",
    "with_model",
]
