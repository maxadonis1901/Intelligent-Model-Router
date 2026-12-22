"""The proxy's Gemini side end to end: Antigravity-style requests through the real HTTP server to a fake API.

Nothing here reaches Google. The fake upstream answers like generateContent and streamGenerateContent,
records what it was sent, and can be told to refuse a model.
"""

from __future__ import annotations

import http.client
import json
import logging
import socketserver
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from intelligent_model_router.engine import FakeEngine
from intelligent_model_router.proxy import Control, control_path, gemini, start, write_control
from intelligent_model_router.proxy.gemini_routing import GeminiRouting
from intelligent_model_router.proxy.stream import Event
from intelligent_model_router.proxy.targets import KEEP, Target
from intelligent_model_router.router import Router

EASY = "fix the typo in the README title"
MEDIUM = "add a retry to the upload function"
HARD = "design a lock-free multi-producer queue and prove it linearizable"
ANSWERS = {
    EASY: ("writing_editing", 0.05),
    MEDIUM: ("backend_logic", 0.5),
    HARD: ("architecture_planning", 0.97),
}
KEY = "test-gemini-key-not-real"
MODELS = {
    "haiku": "g-lite",
    "sonnet": "g-flash",
    "opus": {"id": "g-pro", "thinking_level": "high"},
}
IDS = ("g-lite", "g-flash", "g-pro")
USAGE = {
    "promptTokenCount": 1200,
    "cachedContentTokenCount": 1000,
    "candidatesTokenCount": 7,
    "thoughtsTokenCount": 2,
    "totalTokenCount": 1209,
}
STREAM = "/v1beta/models/imr:streamGenerateContent?alt=sse"
CLOUD = "/v1beta1/projects/p1/locations/global/publishers/google/models"

# ---------------------------------------------------------------------------------- the fake API


def error(code: int, message: str, status: str) -> tuple[int, dict]:
    return code, {"error": {"code": code, "message": message, "status": status}}


def answer(model: str, *, last: bool = True) -> dict:
    data = {
        "candidates": [{"content": {"role": "model", "parts": [{"text": "ok"}]}}],
        "modelVersion": model,
    }
    return {**data, "usageMetadata": USAGE} if last else data


def sse(model: str) -> bytes:
    events = (answer(model, last=False), answer(model))
    return b"".join(f"data: {json.dumps(e)}\r\n\r\n".encode() for e in events)


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self):  # skip HTTPServer's reverse-DNS lookup, which can take 30 s on a Mac
        socketserver.TCPServer.server_bind(self)


class FakeGemini:
    """Records requests. `refuse[model_id]` is (status, error body) or "error-event"."""

    def __init__(self):
        self.requests: list[dict] = []
        self.refuse: dict[str, object] = {}
        api = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format, *args):
                pass

            def do_GET(self):
                api.record(self, b"")
                if self.path.startswith("/v1beta/models?") or self.path == "/v1beta/models":
                    listed = [
                        {"name": f"models/{i}", "inputTokenLimit": 1000 * (n + 1), "displayName": i}
                        for n, i in enumerate(IDS)
                    ]
                    return self.reply(200, {"models": listed, "nextPageToken": "t"})
                if self.path == "/v1beta/models/g-flash":
                    return self.reply(200, {"name": "models/g-flash", "displayName": "Flash"})
                self.reply(200, {"path": self.path})

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                api.record(self, raw)
                call = gemini.call(self.path)
                if call is None or call.method not in gemini.GENERATE:
                    return self.reply(200, {"path": self.path})
                refuse = api.refuse.get(call.model)
                if isinstance(refuse, tuple):
                    return self.reply(*refuse)
                if call.model not in IDS:
                    text = f"models/{call.model} is not found for API version v1beta"
                    return self.reply(*error(404, text, "NOT_FOUND"))
                if call.method == "generateContent":
                    return self.reply(200, answer(call.model))
                if refuse == "error-event":
                    data = b"data: " + json.dumps(error(503, "Overloaded", "UNAVAILABLE")[1]).encode()
                    data += b"\r\n\r\n"
                else:
                    data = sse(call.model)
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                for i in range(0, len(data), 40):  # in small pieces, as a network would
                    part = data[i : i + 40]
                    self.wfile.write(b"%x\r\n%s\r\n" % (len(part), part))
                self.wfile.write(b"0\r\n\r\n")

            def reply(self, status, data):
                raw = json.dumps(data).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        self.server = _Server(("127.0.0.1", 0), H)
        threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        ).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def record(self, handler, raw: bytes) -> None:
        self.requests.append(
            {
                "method": handler.command,
                "path": handler.path,
                "headers": {k.lower(): v for k, v in handler.headers.items()},
                "raw": raw,
                "body": json.loads(raw) if raw else None,
            }
        )

    def models(self) -> list[str]:
        return [c.model for r in self.requests if (c := gemini.call(r["path"])) is not None]

    def close(self):
        self.server.shutdown()
        self.server.server_close()


# ---------------------------------------------------------------------------------- the tool's side


def user(text: str) -> dict:
    return {"role": "user", "parts": [{"text": text}]}


def said(text: str = "done") -> dict:
    return {"role": "model", "parts": [{"text": text}]}


def called_a_tool() -> list[dict]:
    call = {"functionCall": {"name": "read", "args": {}}, "thoughtSignature": "c2ln"}
    result = {"functionResponse": {"name": "read", "response": {"text": "file text"}}}
    return [{"role": "model", "parts": [call]}, {"role": "user", "parts": [result]}]


def ask(*contents: dict, **more) -> dict:
    return {
        "systemInstruction": {"parts": [{"text": "You are Antigravity."}]},
        "contents": list(contents),
        **more,
    }


class Client:
    """Sends requests to the proxy the way Antigravity's gateway mode is documented to."""

    def __init__(self, url: str):
        self.host, self.port = url.removeprefix("http://").split(":")

    def send(self, data, path: str = STREAM, *, method="POST", extra: dict | None = None):
        conn = http.client.HTTPConnection(self.host, int(self.port), timeout=10)
        raw = data if isinstance(data, bytes | type(None)) else json.dumps(data).encode()
        headers = {"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"}
        conn.request(method, path, body=raw, headers=headers | (extra or {}))
        reply = conn.getresponse()
        content = reply.read()
        conn.close()
        return reply, content


@pytest.fixture
def api():
    fake = FakeGemini()
    yield fake
    fake.close()


@pytest.fixture
def env(tmp_path):
    return {"IMR_STATE_HOME": str(tmp_path / "state"), "IMR_CONFIG_HOME": str(tmp_path / "config")}


@pytest.fixture
def engine():
    return FakeEngine(ANSWERS)


@pytest.fixture
def make(api, env, engine, tmp_path):
    """Starts a proxy with its own settings; each is stopped when the test ends."""
    started = []

    def serve(settings=None, *, upstream=None, **router):
        settings = {"proxy": {"gemini": {"models": MODELS}}} if settings is None else settings
        server = start(
            port=0,
            upstream="http://127.0.0.1:9",
            openai_upstream="http://127.0.0.1:9/v1",
            gemini_upstream=upstream or api.url,
            router=Router(settings, engine=engine, fail_open=True, env=env, **router),
            env=env,
            cwd=tmp_path,
        )
        started.append(server)
        return server

    yield serve
    for server in started:
        server.shutdown()
        server.server_close()


@pytest.fixture
def proxy(make):
    return make()


@pytest.fixture
def client(proxy):
    return Client(proxy.url)


def as_googles_own(server) -> GeminiRouting:
    """Makes the proxy take the fake API for Google's own, so what it does only there can be tested."""
    routing = server.proxy.gemini
    host = routing.target.host
    routing.provider = type(routing.provider)(**{**vars(routing.provider), "hosts": (host,)})
    routing.side = routing._side()
    return routing


# ---------------------------------------------------------------------------------- routing


def test_imr_is_routed_and_only_the_model_in_the_address_changes(api, client):
    raw = json.dumps(ask(user(EASY), generationConfig={"temperature": 0.2})).encode()
    reply, content = client.send(raw)
    assert reply.status == 200
    got = api.requests[-1]
    assert got["path"] == "/v1beta/models/g-lite:streamGenerateContent?alt=sse"
    assert got["raw"] == raw  # nothing in the body names the model, so it goes on byte for byte
    assert got["headers"]["authorization"] == f"Bearer {KEY}"  # a gateway of your own: as it came
    assert reply.getheader("x-imr-model") == "haiku"
    assert content == sse("g-lite")  # the stream comes back byte for byte


def test_each_level_goes_to_its_model_and_its_thinking_level(api, client):
    low = {"thinkingConfig": {"thinkingLevel": "LOW", "includeThoughts": True}}
    client.send(ask(user(MEDIUM), generationConfig=low))
    client.send(ask(user(HARD), generationConfig=low))
    assert api.models() == ["g-flash", "g-pro"]  # no model is set for fable: the strongest that has one
    assert api.requests[0]["body"]["generationConfig"] == low  # sonnet's map keeps the request's own
    assert api.requests[1]["body"]["generationConfig"] == {
        "thinkingConfig": {"thinkingLevel": "HIGH", "includeThoughts": True}  # opus's map sets it
    }


def test_tool_turns_keep_the_model_and_the_thought_signatures(api, client, engine):
    first = [user(HARD)]
    client.send(ask(*first))
    client.send(ask(*first, *called_a_tool()))
    client.send(ask(*first, *called_a_tool(), *called_a_tool()))
    assert api.models() == ["g-pro"] * 3 and len(engine.calls) == 1
    assert api.requests[-1]["body"]["contents"][1]["parts"][0]["thoughtSignature"] == "c2ln"


def test_a_new_prompt_in_the_same_conversation_is_routed_again(api, client, engine):
    client.send(ask(user(HARD)))
    client.send(ask(user(HARD), said(), user(EASY)))
    assert len(engine.calls) == 2


def test_the_same_request_sent_again_is_not_routed_twice(api, client, engine):
    client.send(ask(user(MEDIUM)))
    client.send(ask(user(MEDIUM)))
    assert len(engine.calls) == 1 and api.models() == ["g-flash", "g-flash"]


def test_only_what_the_person_typed_is_scored(client, engine):
    wrapped = f"<USER_REQUEST>\n{EASY}\n</USER_REQUEST>\n<ADDITIONAL_METADATA>\nopen: a.py\n"
    client.send(ask(user(wrapped)))
    assert engine.calls == [[EASY]]


def test_a_json_reply_is_passed_back_and_its_usage_logged(env, make):
    server = make(log=True)
    reply, content = Client(server.url).send(ask(user(EASY)), "/v1beta/models/imr:generateContent")
    assert reply.status == 200 and json.loads(content) == answer("g-lite")
    text = (Path(env["IMR_STATE_HOME"]) / "decisions.jsonl").read_text()
    (usage,) = [r for r in map(json.loads, text.splitlines()) if r.get("kind") == "usage"]
    assert usage["api"] == "gemini" and usage["model"] == "haiku"
    assert (usage["input_tokens"], usage["cache_read_input_tokens"], usage["output_tokens"]) == (200, 1000, 9)


def test_a_short_name_is_a_name_for_its_model(api, client, engine):
    reply, _ = client.send(ask(user(HARD)), "/v1beta/models/haiku:generateContent")
    assert api.models() == ["g-lite"] and engine.calls == []
    assert reply.getheader("x-imr-model") == "haiku"


def test_a_real_model_id_goes_on_byte_for_byte(api, client, engine):
    raw = json.dumps(ask(user(EASY)), indent=1).encode()
    reply, _ = client.send(raw, "/v1beta/models/g-pro:streamGenerateContent?alt=sse")
    assert api.requests[-1]["raw"] == raw and api.models() == ["g-pro"]
    assert engine.calls == [] and reply.getheader("x-imr-model") is None


# ---------------------------------------------------------------------------------- the addresses


def test_the_google_cloud_form_is_kept_for_a_gateway_and_rewritten_for_googles_api(api, make):
    server = make()
    client = Client(server.url)
    client.send(ask(user(EASY)), f"{CLOUD}/imr:streamGenerateContent?alt=sse")
    assert api.requests[-1]["path"] == f"{CLOUD}/g-lite:streamGenerateContent?alt=sse"
    as_googles_own(server)
    client.send(ask(user(EASY + " ")), f"{CLOUD}/imr:streamGenerateContent?alt=sse")
    assert api.requests[-1]["path"] == "/v1beta/models/g-lite:streamGenerateContent?alt=sse"
    client.send(ask(user(EASY)), f"{CLOUD}/g-pro:generateContent")
    assert api.requests[-1]["path"] == "/v1beta/models/g-pro:generateContent"


def test_googles_own_api_gets_the_key_in_its_own_header(api, make):
    server = make()
    as_googles_own(server)
    Client(server.url).send(ask(user(EASY)))
    headers = api.requests[-1]["headers"]
    assert headers["x-goog-api-key"] == KEY and "authorization" not in headers


def test_the_metrics_calls_are_answered_here(api, client):
    reply, content = client.send({"events": []}, "/v1beta:recordCodeAssistMetrics")
    assert reply.status == 200 and json.loads(content) == {}
    assert api.requests == []


def test_the_model_list_names_imr_first_with_the_smallest_limit(client):
    reply, content = client.send(None, "/v1beta/models?pageSize=50", method="GET")
    data = json.loads(content)
    assert [m["name"] for m in data["models"]] == ["models/imr", *(f"models/{i}" for i in IDS)]
    assert data["models"][0]["inputTokenLimit"] == 1000 and data["nextPageToken"] == "t"
    reply, content = client.send(None, "/v1beta/models/imr", method="GET")
    assert json.loads(content)["name"] == "models/imr"


def test_counting_tokens_uses_the_default_model(api, client, engine):
    body = {"generateContentRequest": {"model": "models/imr", **ask(user(HARD))}}
    client.send(body, "/v1beta/models/imr:countTokens")
    assert api.requests[-1]["path"] == "/v1beta/models/g-flash:countTokens"
    assert api.requests[-1]["body"]["generateContentRequest"]["model"] == "models/g-flash"
    assert engine.calls == []


def test_other_gemini_paths_pass_and_claude_paths_do_not_come_here(api, client):
    client.send(None, "/v1beta/cachedContents?pageSize=1", method="GET")
    assert api.requests[-1]["path"] == "/v1beta/cachedContents?pageSize=1"
    seen = len(api.requests)
    reply, _ = client.send(None, "/v1/models", method="GET")  # Anthropic's list, whose upstream is down
    assert reply.status == 502 and len(api.requests) == seen


# ---------------------------------------------------------------------------------- fallback


def test_a_model_this_key_cannot_use_falls_back_and_is_remembered(api, client, proxy):
    api.refuse["g-pro"] = error(404, "models/g-pro is not found for API version v1beta", "NOT_FOUND")
    reply, _ = client.send(ask(user(HARD)))
    assert reply.status == 200 and reply.getheader("x-imr-model") == "sonnet"
    client.send(ask(user(HARD), said(), user(HARD)))
    assert api.models() == ["g-pro", "g-flash", "g-flash"]  # not asked again while it is remembered
    assert proxy.proxy.gemini.describe()["unavailable"] == ["opus"]


def test_a_rate_limit_is_passed_back_unless_a_fallback_is_set(api, make):
    api.refuse["g-flash"] = error(429, "You exceeded your current quota", "RESOURCE_EXHAUSTED")
    reply, content = Client(make().url).send(ask(user(MEDIUM)))
    assert reply.status == 429 and json.loads(content)["error"]["status"] == "RESOURCE_EXHAUSTED"
    settings = {"fallbacks": {"sonnet": ["opus"]}, "proxy": {"gemini": {"models": MODELS}}}
    reply, _ = Client(make(settings).url).send(ask(user(MEDIUM)))
    assert reply.status == 200 and api.models() == ["g-flash", "g-flash", "g-pro"]
    assert api.requests[-1]["body"]["generationConfig"]["thinkingConfig"]["thinkingLevel"] == "high"


def test_an_error_as_the_streams_first_event_falls_back(api, make):
    api.refuse["g-flash"] = "error-event"
    settings = {"fallbacks": {"sonnet": ["opus"]}, "proxy": {"gemini": {"models": MODELS}}}
    reply, content = Client(make(settings).url).send(ask(user(MEDIUM)))
    assert api.models() == ["g-flash", "g-pro"] and content == sse("g-pro")


# ---------------------------------------------------------------------------------- settings and switches


def test_googles_own_api_needs_no_models_set(api, make):
    server = make({})
    assert server.proxy.gemini.targets() == {}  # a gateway has names of its own
    as_googles_own(server)
    Client(server.url).send(ask(user(EASY)))
    assert api.models()[0] == "gemini-3.5-flash-lite"


def test_with_nothing_mapped_imr_gets_an_error_that_says_what_to_do(api, make):
    reply, content = Client(make({}).url).send(ask(user(EASY)))
    err = json.loads(content)["error"]
    assert reply.status == 400 and err["status"] == "INVALID_ARGUMENT"
    assert "imr gemini models haiku=" in err["message"] and api.requests == []


def test_off_and_pin(api, client, proxy, env, engine):
    write_control(control_path(env), Control(enabled=False))
    proxy.proxy.control.every = 0
    client.send(ask(user(HARD)))
    write_control(control_path(env), Control(pin="haiku"))
    client.send(ask(user(HARD), said(), user(HARD)))
    assert api.models() == ["g-flash", "g-lite"]


def test_status_describes_each_side_on_its_own(client):
    client.send(ask(user(EASY)))
    _, content = client.send(None, "/_imr/status", method="GET")
    status = json.loads(content)
    assert status["gemini"]["models"] == {"haiku": "g-lite", "sonnet": "g-flash", "opus": "g-pro"}
    assert status["gemini"]["unmapped"] == ["fable"]
    assert status["sessions"]["gemini"]["model"] == "haiku"
    assert status["openai"]["models"] == {}  # a gateway, with nothing set for it
    assert status["chatgpt"]["models"]["haiku"] == "gpt-6-luna"


# ---------------------------------------------------------------------------------- safety


def test_a_web_page_is_refused_in_the_gemini_shape(api, client):
    reply, content = client.send(ask(user(EASY)), extra={"Origin": "https://evil.example"})
    assert reply.status == 403 and json.loads(content)["error"]["status"] == "PERMISSION_DENIED"
    assert api.requests == []


def test_an_unreachable_upstream_is_a_gemini_shaped_502(make):
    reply, content = Client(make(upstream="http://127.0.0.1:9").url).send(ask(user(EASY)))
    assert reply.status == 502 and json.loads(content)["error"]["code"] == 502


def test_the_key_and_the_prompt_are_never_logged(env, make, caplog):
    caplog.set_level(logging.DEBUG)
    client = Client(make(log=True).url)
    client.send(ask(user(HARD)))
    client.send(ask(user(EASY)), f"/v1beta/models/imr:generateContent?key={KEY}")
    logged = (Path(env["IMR_STATE_HOME"]) / "decisions.jsonl").read_text()
    for text in (caplog.text, logged):
        assert KEY not in text and HARD not in text


# ---------------------------------------------------------------------------------- the parts


def read(*contents: dict, **more) -> gemini.Request | None:
    return gemini.parse(json.dumps(ask(*contents, **more)).encode(), "imr")


def test_parse_finds_what_was_typed():
    assert read(user("a"), said("b"), user("c")).typed == "c"
    follow = read(user("a"), *called_a_tool())
    assert follow.typed is None and follow.last_typed == "a"
    snake = {"role": "user", "parts": [{"function_response": {"name": "x"}}, {"text": "note"}]}
    assert read(user("a"), snake).typed is None
    assert gemini.parse(b'{"contents": {"parts": [{"text": "x"}]}}', "imr").typed == "x"
    for bad in (b"not json", b"[]", b"{}", b'{"contents": []}'):
        assert gemini.parse(bad, "imr") is None


def test_the_same_first_message_has_the_same_fingerprint():
    a, b = read(user("hello")), read(user("hello"), *called_a_tool())
    assert a.first == b.first and a.turn != b.turn


def test_with_model_sets_fits_or_removes_the_thinking_level():
    from intelligent_model_router.providers import provider

    fit = provider("gemini").fit_effort
    body = {"contents": [], "generationConfig": {"thinkingConfig": {"thinkingLevel": "xhigh"}}}

    def level(target, sent=body):
        config = gemini.with_model(sent, target, fit).get("generationConfig", {})
        return config.get("thinkingConfig")

    assert level(Target("gemini-4-neon", KEEP)) == {"thinkingLevel": "xhigh"}
    assert level(Target("gemini-4-carbon", KEEP)) == {"thinkingLevel": "high"}  # carbon stops at high
    assert level(Target("gemini-4-neon", None)) is None
    budget = {"contents": [], "generationConfig": {"thinkingConfig": {"thinkingBudget": 1024}}}
    assert level(Target("gemini-4-neon", "low"), budget) == {"thinkingLevel": "low"}  # not both
    assert level(Target("gemini-4-neon", KEEP), budget) == {"thinkingBudget": 1024}
    assert body["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "xhigh"}  # the original stays


@pytest.mark.parametrize(
    ("path", "ours"),
    [
        ("/v1beta/models/x:generateContent", True),
        ("/v1beta1/projects/p/locations/l/publishers/google/models/x:streamGenerateContent", True),
        ("/v1/models/x:generateContent", True),
        ("/v1beta:recordMetrics", True),
        ("/upload/v1beta/files", True),
        ("/v1/models/claude-opus-5-5", False),
        ("/v1/messages", False),
        ("/v1/messages/count_tokens", False),
        ("/openai/v1/responses", False),
    ],
)
def test_which_paths_are_geminis(path, ours):
    assert gemini.owns(path) is ours


@pytest.mark.parametrize(
    ("failure", "reason"),
    [
        (error(404, "models/x is not found for API version v1beta", "NOT_FOUND"), "unavailable"),
        (error(403, "This model is not available in your country", "PERMISSION_DENIED"), "unavailable"),
        (error(403, "API key not valid", "PERMISSION_DENIED"), None),
        (error(429, "Quota exceeded for metric x, limit: 0, model: g", "RESOURCE_EXHAUSTED"), "unavailable"),
        (error(429, "Quota exceeded for metric x, limit: 10, model: g", "RESOURCE_EXHAUSTED"), "busy"),
        (error(429, "Your prepayment credits are depleted", "RESOURCE_EXHAUSTED"), None),
        (error(503, "The model is overloaded", "UNAVAILABLE"), "busy"),
        (error(400, "Invalid value at 'contents'", "INVALID_ARGUMENT"), None),
        (error(500, "Internal error", "INTERNAL"), None),
    ],
)
def test_which_errors_mean_another_model_should_answer(failure, reason):
    status, body = failure
    assert gemini.reason_for(status, json.dumps(body).encode()) == reason


def test_a_streams_first_event_error():
    busy = Event(None, json.dumps(error(503, "Overloaded", "UNAVAILABLE")[1]).encode())
    assert gemini.event_reason(busy) == "busy"
    assert gemini.event_reason(Event(None, json.dumps(answer("g")).encode())) is None


def test_the_key_header():
    pairs = [("Authorization", "Bearer AIza-x"), ("Accept", "*/*")]
    assert gemini.with_key(pairs) == [("x-goog-api-key", "AIza-x"), ("Accept", "*/*")]
    signed_in = [("Authorization", "Bearer ya29.token")]
    assert gemini.with_key(signed_in) == signed_in
    both = [("Authorization", "Bearer gateway"), ("X-Goog-Api-Key", "AIza-x")]
    assert gemini.with_key(both) == [("X-Goog-Api-Key", "AIza-x")]
