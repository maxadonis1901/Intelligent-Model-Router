"""The proxy's OpenAI side end to end: OpenAI-style requests through the real HTTP server to a fake API.

Nothing here reaches OpenAI. The fake upstream answers like Chat Completions and Responses (a stream of
`data:` events, or one JSON reply), records what it was sent, and can be told to refuse a model.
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
from intelligent_model_router.proxy import Control, control_path, openai_base_url, start, write_control
from intelligent_model_router.proxy import openai as oa
from intelligent_model_router.proxy.stream import Event
from intelligent_model_router.router import Router

EASY = "fix the typo in the README title"
MEDIUM = "add a retry to the upload function"
HARD = "design a lock-free multi-producer queue and prove it linearizable"
ANSWERS = {
    EASY: ("writing_editing", 0.05),
    MEDIUM: ("backend_logic", 0.5),
    HARD: ("architecture_planning", 0.97),
}
ANSWERS |= {f"{text} {more}": answer for text, answer in list(ANSWERS.items()) for more in ("again", "now")}
KEY = "Bearer sk-proj-test-not-a-real-key"
MODELS = {"haiku": "gpt-5-mini", "sonnet": "gpt-5", "opus": {"id": "gpt-5-pro", "reasoning_effort": "high"}}
IDS = {"gpt-5-mini": "haiku", "gpt-5": "sonnet", "gpt-5-pro": "opus"}

# ---------------------------------------------------------------------------------- the fake API


def error(message: str, kind: str = "invalid_request_error", code: str | None = None) -> dict:
    return {"error": {"message": message, "type": kind, "param": None, "code": code}}


def chat_stream(model: str, usage: dict | None) -> bytes:
    def chunk(delta: dict, finish: str | None = None, **more) -> bytes:
        data = {
            "id": "chatcmpl-1",
            "object": "chat.completion.chunk",
            "created": 1,
            "model": model,
            "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
            **more,
        }
        return f"data: {json.dumps(data)}\n\n".encode()

    out = chunk({"role": "assistant", "content": ""}) + chunk({"content": "ok"}) + chunk({}, "stop")
    if usage is not None:
        last = {"id": "chatcmpl-1", "object": "chat.completion.chunk", "created": 1, "model": model}
        out += f"data: {json.dumps({**last, 'choices': [], 'usage': usage})}\n\n".encode()
    return out + b"data: [DONE]\n\n"


def responses_stream(rid: str, model: str, usage: dict) -> bytes:
    def event(name: str, data: dict) -> bytes:
        return f"event: {name}\ndata: {json.dumps({'type': name, **data})}\n\n".encode()

    response = {"id": rid, "object": "response", "model": model, "status": "in_progress", "usage": None}
    done = {**response, "status": "completed", "usage": usage}
    return (
        event("response.created", {"response": response})
        + event("response.output_text.delta", {"delta": "ok"})
        + event("response.completed", {"response": done})
    )


CHAT_USAGE = {
    "prompt_tokens": 1200,
    "completion_tokens": 9,
    "total_tokens": 1209,
    "prompt_tokens_details": {"cached_tokens": 1000},
}
RESPONSES_USAGE = {
    "input_tokens": 800,
    "output_tokens": 5,
    "total_tokens": 805,
    "input_tokens_details": {"cached_tokens": 600},
}


def _json_or_none(raw: bytes):
    try:
        return json.loads(raw)
    except (ValueError, RecursionError):
        return None


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self):  # skip HTTPServer's reverse-DNS lookup, which can take 30 s on a Mac
        socketserver.TCPServer.server_bind(self)


class FakeOpenAI:
    """Records requests. `refuse[model_id]` is (status, error body) or "error-event"."""

    def __init__(self):
        self.requests: list[dict] = []
        self.refuse: dict[str, object] = {}
        self.lock = threading.Lock()
        self.count = 0
        api = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format, *args):
                pass

            def do_GET(self):
                api.record(self, b"")
                if self.path == "/v1/models":
                    return self.reply(200, {"object": "list", "data": [{"id": "gpt-5", "object": "model"}]})
                self.reply(200, {"path": self.path})

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                api.record(self, raw)
                body = _json_or_none(raw)
                if not isinstance(body, dict):
                    return self.reply(400, error("We could not parse the JSON body of your request."))
                if self.path not in ("/v1/chat/completions", "/v1/responses"):
                    return self.reply(200, {"path": self.path})
                model = body.get("model")
                refuse = api.refuse.get(model)
                if isinstance(refuse, tuple):
                    return self.reply(refuse[0], refuse[1])
                if model not in IDS:  # the upstream has no model called imr, or haiku
                    return self.reply(
                        404,
                        error(
                            f"The model `{model}` does not exist or you do not have access to it.",
                            code="model_not_found",
                        ),
                    )
                with api.lock:
                    api.count += 1
                    rid = f"resp_{api.count}"
                chat = self.path.endswith("/chat/completions")
                if not body.get("stream"):
                    if chat:
                        return self.reply(
                            200,
                            {
                                "id": "chatcmpl-1",
                                "object": "chat.completion",
                                "model": model,
                                "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"}}],
                                "usage": CHAT_USAGE,
                            },
                        )
                    return self.reply(
                        200, {"id": rid, "object": "response", "model": model, "usage": RESPONSES_USAGE}
                    )
                if refuse == "error-event":
                    data = (
                        b'data: {"error": {"message": "Overloaded", "type": "server_error", '
                        b'"code": "overloaded"}}\n\n'
                    )
                elif chat:
                    with_usage = (body.get("stream_options") or {}).get("include_usage")
                    data = chat_stream(model, CHAT_USAGE if with_usage else None)
                else:
                    data = responses_stream(rid, model, RESPONSES_USAGE)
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
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/v1"

    def record(self, handler, raw: bytes) -> None:
        with self.lock:
            self.requests.append(
                {
                    "method": handler.command,
                    "path": handler.path,
                    "headers": {k.lower(): v for k, v in handler.headers.items()},
                    "raw": raw,
                    "body": _json_or_none(raw),
                }
            )

    def models(self) -> list[str]:
        return [r["body"]["model"] for r in self.requests if r["body"] and "model" in r["body"]]

    def close(self):
        self.server.shutdown()
        self.server.server_close()


# ---------------------------------------------------------------------------------- the tool's side


def chat(*messages: dict, model: str = "imr", stream: bool = True, **more) -> dict:
    body = {"model": model, "messages": list(messages), "stream": stream, **more}
    if stream:
        body["stream_options"] = {"include_usage": True}
    return body


def system(text="You are a coding agent.") -> dict:
    return {"role": "system", "content": text}


def user(text: str) -> dict:
    return {"role": "user", "content": [{"type": "text", "text": text}]}


def called_a_tool() -> list[dict]:
    return [
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "read", "arguments": "{}"}}],
        },
        {"role": "tool", "tool_call_id": "c1", "content": "file text"},
    ]


def responses(given, *, model: str = "imr", stream: bool = True, **more) -> dict:
    return {"model": model, "input": given, "stream": stream, "instructions": "You are Codex.", **more}


class Client:
    """Sends requests to the proxy the way an OpenAI SDK does."""

    def __init__(self, url: str):
        self.host, self.port = url.removeprefix("http://").split(":")

    def send(
        self,
        data: dict | bytes | None,
        path: str = "/openai/v1/chat/completions",
        *,
        method="POST",
        extra: dict | None = None,
    ):
        conn = http.client.HTTPConnection(self.host, int(self.port), timeout=10)
        raw = data if isinstance(data, bytes | type(None)) else json.dumps(data).encode()
        headers = {"Authorization": KEY, "Content-Type": "application/json", "User-Agent": "OpenAI/Python"}
        conn.request(method, path, body=raw, headers=headers | (extra or {}))
        reply = conn.getresponse()
        content = reply.read()
        conn.close()
        return reply, content


# ---------------------------------------------------------------------------------- fixtures


@pytest.fixture
def api():
    fake = FakeOpenAI()
    yield fake
    fake.close()


@pytest.fixture
def env(tmp_path):
    return {"IMR_STATE_HOME": str(tmp_path / "state"), "IMR_CONFIG_HOME": str(tmp_path / "config")}


@pytest.fixture
def engine():
    return FakeEngine(ANSWERS)


def serve(api, env, engine, tmp_path, settings=None, **router):
    settings = {"proxy": {"openai": {"models": MODELS}}} if settings is None else settings
    router = Router(settings, engine=engine, fail_open=True, env=env, **router)
    return start(
        port=0, upstream="http://127.0.0.1:9", openai_upstream=api.url, router=router, env=env, cwd=tmp_path
    )


FALLBACK = {"fallbacks": {"sonnet": ["opus"]}, "proxy": {"openai": {"models": MODELS}}}


class _Servers:
    """Proxies a test starts with its own settings; each is stopped when the test ends."""

    def __init__(self):
        self.started = []

    def make(self, api, env, engine, tmp_path, settings=None, **router):
        server = serve(api, env, engine, tmp_path, settings, **router)
        self.started.append(server)
        return server

    def stop(self):
        for server in self.started:
            server.shutdown()
            server.server_close()
        self.started.clear()


SERVERS = _Servers()


@pytest.fixture(autouse=True)
def _stop_servers():
    yield
    SERVERS.stop()


@pytest.fixture
def proxy(api, env, engine, tmp_path):
    server = serve(api, env, engine, tmp_path)
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def client(proxy):
    return Client(proxy.url)


def records(env) -> list[dict]:
    path = Path(env["IMR_STATE_HOME"]) / "decisions.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def control(proxy, env, value: Control) -> None:
    write_control(control_path(env), value)
    proxy.proxy.control.every = 0  # it is read at most once a second; the test need not wait


# ---------------------------------------------------------------------------------- Chat Completions


def test_imr_is_routed_and_only_the_model_changes(api, client):
    sent = chat(
        system(), user(EASY), temperature=0.2, tools=[{"type": "function", "function": {"name": "x"}}]
    )
    reply, content = client.send(sent)
    assert reply.status == 200
    got = api.requests[-1]
    assert got["path"] == "/v1/chat/completions"
    assert got["body"] == {**sent, "model": "gpt-5-mini"}  # history, tools and settings untouched
    assert got["headers"]["authorization"] == KEY  # the key passes through as it came
    assert got["headers"]["accept-encoding"] == "identity"  # so the stream can be read on the way
    assert reply.getheader("x-imr-model") == "haiku"
    assert content == chat_stream("gpt-5-mini", CHAT_USAGE)  # the stream comes back byte for byte


def test_each_level_goes_to_its_mapped_id_and_its_reasoning_effort(api, client):
    client.send(chat(user(MEDIUM)))
    client.send(chat(user(HARD), reasoning_effort="low"))
    assert api.models() == ["gpt-5", "gpt-5-pro"]
    assert "reasoning_effort" not in api.requests[0]["body"]  # sonnet's map keeps the request's own
    assert api.requests[1]["body"]["reasoning_effort"] == "high"  # opus's map sets it


def test_a_level_with_no_id_goes_to_the_nearest_that_has_one_stronger_first(api, client, proxy):
    # HARD is a Fable prompt with Claude; no OpenAI id is set for fable, so the strongest mapped one.
    reply, _ = client.send(chat(user(HARD)))
    assert api.models() == ["gpt-5-pro"] and reply.getheader("x-imr-model") == "opus"


def test_tool_turns_keep_the_model_their_prompt_was_given(api, client):
    first = [system(), user(HARD)]
    client.send(chat(*first))
    client.send(chat(*first, *called_a_tool()))
    client.send(chat(*first, *called_a_tool(), *called_a_tool()))
    assert api.models() == ["gpt-5-pro"] * 3


def test_a_new_prompt_in_the_same_conversation_is_routed_again(api, client, engine):
    first = [system(), user(HARD)]
    client.send(chat(*first))
    more = [*first, {"role": "assistant", "content": "done"}, user(EASY)]
    client.send(chat(*more))
    assert len(engine.calls) == 2
    assert api.models()[0] == "gpt-5-pro"


def test_the_same_request_sent_again_is_not_routed_twice(api, client, engine):
    sent = chat(system(), user(MEDIUM))
    client.send(sent)
    client.send(sent)  # a retry after a dropped connection
    assert len(engine.calls) == 1 and api.models() == ["gpt-5", "gpt-5"]


def test_a_json_reply_is_passed_back_and_its_usage_logged(api, env, engine, tmp_path):
    server = serve(api, env, engine, tmp_path, log=True)
    try:
        reply, content = Client(server.url).send(chat(user(EASY), stream=False))
    finally:
        server.shutdown()
        server.server_close()
    assert reply.status == 200 and json.loads(content)["model"] == "gpt-5-mini"
    (usage,) = [r for r in records(env) if r.get("kind") == "usage"]
    assert usage["api"] == "openai"  # so `imr report` does not price it at Claude's prices
    assert usage["model"] == "haiku" and usage["asked"] == "sonnet"
    assert (usage["input_tokens"], usage["cache_read_input_tokens"], usage["output_tokens"]) == (200, 1000, 9)


# ---------------------------------------------------------------------------------- Responses


def test_responses_are_routed_and_previous_response_id_keeps_the_model(api, client, proxy):
    reply, content = client.send(responses(HARD), path="/openai/v1/responses")
    assert reply.status == 200 and b"resp_1" in content
    assert api.requests[-1]["path"] == "/v1/responses"
    assert api.requests[-1]["body"]["reasoning"] == {"effort": "high"}
    # Codex sends only the tool's output next, naming the reply it continues.
    output = [{"type": "function_call_output", "call_id": "c1", "output": "file text"}]
    client.send(responses(output, previous_response_id="resp_1"), path="/openai/v1/responses")
    assert api.models() == ["gpt-5-pro", "gpt-5-pro"]


def test_a_string_input_is_a_typed_prompt(api, client):
    client.send(responses(EASY, stream=False), path="/openai/v1/responses")
    assert api.models() == ["gpt-5-mini"]


def test_the_tools_own_conversation_id_keeps_two_conversations_apart(api, client, engine):
    # The same first message in two conversations: the tool's prompt_cache_key tells them apart.
    client.send(chat(user(HARD), prompt_cache_key="conv-a"))
    client.send(chat(user(HARD), prompt_cache_key="conv-b"))
    assert len(engine.calls) == 2


# ---------------------------------------------------------------------------------- not routed


def test_a_real_model_id_goes_on_byte_for_byte(api, client, engine):
    raw = json.dumps(chat(user(EASY), model="gpt-4.1-nano")).encode()
    reply, content = client.send(raw)
    assert api.requests[-1]["raw"] == raw
    assert engine.calls == [] and reply.getheader("x-imr-model") is None
    assert reply.status == 404 and json.loads(content)["error"]["code"] == "model_not_found"


def test_a_short_name_is_a_name_for_its_id(api, client, engine):
    reply, _ = client.send(chat(user(HARD), model="haiku"))
    assert api.models() == ["gpt-5-mini"] and engine.calls == []
    assert reply.getheader("x-imr-model") == "haiku"


def test_other_paths_pass_through(api, client):
    reply, content = client.send(b'{"input": "x"}', path="/openai/v1/embeddings?x=1")
    assert json.loads(content) == {"path": "/v1/embeddings?x=1"}
    reply, content = client.send(None, path="/openai/files", method="GET")  # without /v1 as well
    assert json.loads(content) == {"path": "/v1/files"}


def test_the_model_list_names_imr_and_the_short_names(api, client):
    reply, content = client.send(None, path="/openai/v1/models", method="GET")
    ids = [m["id"] for m in json.loads(content)["data"]]
    assert ids == ["gpt-5", "imr", "haiku", "sonnet", "opus"]
    reply, content = client.send(None, path="/openai/v1/models/imr", method="GET")
    assert reply.status == 200 and json.loads(content)["owned_by"] == oa.OWNER
    reply, content = client.send(None, path="/openai/v1/models/fable", method="GET")
    assert json.loads(content) == {"path": "/v1/models/fable"}  # not mapped: the upstream answers


# ---------------------------------------------------------------------------------- fallback


def test_a_model_this_key_cannot_use_falls_back_and_is_remembered(api, client, proxy):
    api.refuse["gpt-5-pro"] = (404, error("The model `gpt-5-pro` does not exist", code="model_not_found"))
    reply, content = client.send(chat(user(HARD)))
    assert reply.status == 200 and reply.getheader("x-imr-model") == "sonnet"
    assert api.models() == ["gpt-5-pro", "gpt-5"]
    client.send(chat(user(HARD + " again")))  # not asked again while it is remembered
    assert api.models()[2:] == ["gpt-5"]
    assert "opus" in proxy.proxy.openai.describe()["unavailable"]


def test_a_rate_limit_is_passed_back_unless_a_fallback_is_set(api, env, engine, tmp_path):
    api.refuse["gpt-5"] = (429, error("Rate limit reached", "requests", "rate_limit_exceeded"))
    reply, _ = Client(SERVERS.make(api, env, engine, tmp_path).url).send(chat(user(MEDIUM)))
    assert reply.status == 429 and api.models() == ["gpt-5"]  # the tool retries, as without the proxy
    server = SERVERS.make(api, env, engine, tmp_path, FALLBACK)
    reply, _ = Client(server.url).send(chat(user(MEDIUM + " again")))
    assert reply.status == 200 and api.models()[1:] == ["gpt-5", "gpt-5-pro"]
    assert server.proxy.openai.unavailable() == set()  # busy now is not unavailable later


def test_an_error_as_the_streams_first_event_falls_back(api, env, engine, tmp_path):
    api.refuse["gpt-5"] = "error-event"
    reply, content = Client(SERVERS.make(api, env, engine, tmp_path, FALLBACK).url).send(chat(user(MEDIUM)))
    assert api.models() == ["gpt-5", "gpt-5-pro"]
    assert content == chat_stream("gpt-5-pro", CHAT_USAGE)


def test_running_out_of_credit_is_passed_back_never_retried(api, client):
    api.refuse["gpt-5"] = (
        429,
        error("You exceeded your current quota", "insufficient_quota", "insufficient_quota"),
    )
    reply, content = client.send(chat(user(MEDIUM)))
    assert reply.status == 429 and json.loads(content)["error"]["code"] == "insufficient_quota"
    assert api.models() == ["gpt-5"]


# ---------------------------------------------------------------------------------- the switches


def test_off_sends_imr_to_the_default_model(api, client, proxy, env, engine):
    control(proxy, env, Control(enabled=False))
    reply, _ = client.send(chat(user(HARD)))
    assert api.models() == ["gpt-5"] and engine.calls == []  # balanced's default is sonnet
    assert reply.getheader("x-imr-model") == "sonnet"


def test_pin_holds_every_prompt_on_one_model(api, client, proxy, env):
    control(proxy, env, Control(pin="haiku"))
    client.send(chat(user(HARD)))
    assert api.models() == ["gpt-5-mini"]


def test_shadow_mode_sends_imr_to_the_default_model_and_logs_the_choice(api, env, engine, tmp_path):
    settings = {"mode": "shadow", "proxy": {"openai": {"models": MODELS}}}
    server = serve(api, env, engine, tmp_path, settings)
    api.refuse["gpt-5"] = (429, error("Rate limit reached", "requests", "rate_limit_exceeded"))
    try:
        client = Client(server.url)
        reply, _ = client.send(chat(user(EASY)))
        assert reply.status == 429 and api.models() == ["gpt-5"]  # never a fallback in shadow mode
        api.refuse.clear()
        reply, _ = client.send(chat(user(HARD)))
    finally:
        server.shutdown()
        server.server_close()
    assert reply.status == 200 and reply.getheader("x-imr-model") is None
    assert api.models() == ["gpt-5", "gpt-5"]
    usage = [r for r in records(env) if r.get("kind") == "usage"]
    assert usage[-1]["shadow"] is True and usage[-1]["api"] == "openai"
    decisions = [r for r in records(env) if r.get("kind") != "usage"]
    assert decisions[-1]["model"] == "opus"  # what routing would do here: fable has no OpenAI id


def test_ids_named_while_the_proxy_runs_apply_from_the_next_request(api, env, engine, tmp_path):
    from intelligent_model_router.config import user_config_path

    router = Router(engine=engine, fail_open=True, env=env, cwd=tmp_path)  # reads the settings files
    server = start(port=0, upstream="http://127.0.0.1:9", openai_upstream=api.url, router=router, env=env)
    SERVERS.started.append(server)
    client = Client(server.url)
    reply, _ = client.send(chat(user(EASY)))
    assert reply.status == 400
    path = user_config_path(env)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"proxy": {"openai": {"models": MODELS}}}))
    server.proxy._config_checked -= 10
    reply, _ = client.send(chat(user(EASY)))
    assert reply.status == 200
    assert api.models() == ["gpt-5-mini"]


def test_with_nothing_mapped_imr_gets_an_error_that_says_what_to_do(api, env, engine, tmp_path):
    server = serve(api, env, engine, tmp_path, settings={})
    try:
        reply, content = Client(server.url).send(chat(user(EASY)))
        passed, _ = Client(server.url).send(chat(user(EASY), model="gpt-5"))
    finally:
        server.shutdown()
        server.server_close()
    assert reply.status == 400
    err = json.loads(content)["error"]
    assert err["type"] == "invalid_request_error" and "imr openai models haiku=" in err["message"]
    assert passed.status == 200 and api.models() == ["gpt-5"]  # a real id still works


class BrokenEngine(FakeEngine):
    def score(self, text):
        raise RuntimeError("the model file is missing")

    def score_many(self, texts, batch_size=32):
        raise RuntimeError("the model file is missing")


def test_the_model_failing_sends_imr_to_the_default_model(api, env, tmp_path):
    reply, _ = Client(SERVERS.make(api, env, BrokenEngine(), tmp_path).url).send(chat(user(HARD)))
    assert reply.status == 200 and api.models() == ["gpt-5"]


# ---------------------------------------------------------------------------------- safety


def test_a_web_page_is_refused_in_the_openai_shape(api, client):
    reply, content = client.send(chat(user(EASY)), extra={"Origin": "https://evil.example"})
    assert reply.status == 403
    assert json.loads(content)["error"]["type"] == "permission_error"
    assert api.requests == []


def test_an_unreachable_upstream_is_an_openai_shaped_502(env, engine, tmp_path):
    router = Router({"proxy": {"openai": {"models": MODELS}}}, engine=engine, fail_open=True, env=env)
    server = start(
        port=0,
        upstream="http://127.0.0.1:9",
        openai_upstream="http://127.0.0.1:9/v1",
        router=router,
        env=env,
        cwd=tmp_path,
    )
    try:
        reply, content = Client(server.url).send(chat(user(EASY)))
    finally:
        server.shutdown()
        server.server_close()
    assert reply.status == 502 and json.loads(content)["error"]["type"] == "server_error"


def test_the_key_and_the_prompt_are_never_logged(api, env, engine, tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    server = serve(api, env, engine, tmp_path, log=True)
    try:
        Client(server.url).send(chat(user(HARD)))
        Client(server.url).send(responses(EASY), path="/openai/v1/responses")
    finally:
        server.shutdown()
        server.server_close()
    assert "sk-proj" not in caplog.text and HARD not in caplog.text
    assert "sk-proj" not in (Path(env["IMR_STATE_HOME"]) / "decisions.jsonl").read_text()


def test_status_and_health_describe_the_openai_side(api, client, proxy):
    client.send(chat(user(EASY)))
    host, port = proxy.url.removeprefix("http://").split(":")
    conn = http.client.HTTPConnection(host, int(port), timeout=5)
    conn.request("GET", "/_imr/status")
    status = json.loads(conn.getresponse().read())
    conn.close()
    assert status["openai"]["models"] == {"haiku": "gpt-5-mini", "sonnet": "gpt-5", "opus": "gpt-5-pro"}
    assert status["openai"]["unmapped"] == ["fable"]
    assert status["sessions"]["openai"]["model"] == "haiku"
    assert openai_base_url(proxy.url) == f"{proxy.url}/openai/v1"


# ---------------------------------------------------------------------------------- the parts


def test_parse_finds_what_was_typed():
    req = oa.parse(
        json.dumps(
            chat(
                system(),
                user("a"),
                {"role": "assistant", "content": "b"},
                user("c"),
                {"role": "developer", "content": "note"},
            )
        ).encode(),
        "chat",
    )
    assert req.typed == "c" and req.last_typed == "c" and req.stream
    req = oa.parse(json.dumps(chat(user("a"), *called_a_tool())).encode(), "chat")
    assert req.typed is None and req.last_typed == "a"
    req = oa.parse(
        json.dumps(
            responses(
                [{"role": "user", "content": [{"type": "input_text", "text": "x"}]}],
                previous_response_id="resp_9",
            )
        ).encode(),
        "responses",
    )
    assert req.typed == "x" and req.continues == "resp_9"
    assert oa.parse(b"not json", "chat") is None
    assert oa.parse(b'{"model": "imr", "messages": []}', "chat") is None
    assert oa.parse(b'{"messages": [{"role": "user", "content": "x"}]}', "chat") is None


def test_the_same_first_message_has_the_same_fingerprint():
    a = oa.parse(json.dumps(chat(system(), user("hello"))).encode(), "chat")
    b = oa.parse(json.dumps(chat(system(), user("hello"), *called_a_tool())).encode(), "chat")
    assert a.first == b.first and a.turn != b.turn


def test_targets_and_with_model():
    targets = oa.targets({"haiku": "gpt-5-mini", "opus": {"id": "o3", "reasoning_effort": None}, "x": ""})
    assert targets == {"haiku": oa.Target("gpt-5-mini"), "opus": oa.Target("o3", None)}
    body = {"model": "imr", "reasoning": {"effort": "low", "summary": "auto"}, "input": "x"}
    assert oa.with_model(body, "responses", targets["opus"]) == {
        "model": "o3",
        "reasoning": {"summary": "auto"},
        "input": "x",
    }
    assert oa.with_model({"model": "imr", "reasoning_effort": "low"}, "chat", targets["opus"]) == {
        "model": "o3"
    }
    assert oa.with_model({"model": "imr"}, "chat", oa.Target("gpt-5", "minimal")) == {
        "model": "gpt-5",
        "reasoning_effort": "minimal",
    }


@pytest.mark.parametrize(
    ("status", "body", "reason"),
    [
        (404, error("The model `x` does not exist", code="model_not_found"), "unavailable"),
        (403, error("You do not have access to model o3"), "unavailable"),
        (403, error("Project does not have access", code="unsupported_country_region_territory"), None),
        (404, error("No such file"), None),
        (429, error("Rate limit reached", code="rate_limit_exceeded"), "busy"),
        (429, error("You exceeded your current quota", "insufficient_quota", "insufficient_quota"), None),
        (503, error("The engine is currently overloaded"), "busy"),
        (400, error("Unsupported parameter: 'temperature'"), None),
        (401, error("Incorrect API key provided"), None),
    ],
)
def test_which_errors_mean_another_model_should_answer(status, body, reason):
    assert oa.reason_for(status, json.dumps(body).encode()) == reason


def test_a_streams_first_event_error():
    chat_error = Event(None, b'{"error": {"message": "overloaded", "type": "server_error"}}')
    responses_error = Event("error", b'{"type": "error", "code": "rate_limit_exceeded", "message": "slow"}')
    fine = Event(None, b'{"object": "chat.completion.chunk", "choices": []}')
    assert oa.event_reason(chat_error) == "busy"
    assert oa.event_reason(responses_error) == "busy"
    assert oa.event_reason(fine) is None
    assert oa.event_reason(Event(None, b"[DONE]")) is None


def test_usage_in_the_messages_apis_terms():
    usage = oa.Usage()
    usage.see_reply({"object": "chat.completion", "model": "gpt-5", "usage": CHAT_USAGE})
    assert usage.counts == {
        "input_tokens": 200,
        "cache_read_input_tokens": 1000,
        "cache_creation_input_tokens": 0,
        "output_tokens": 9,
    }
    usage = oa.Usage()
    usage.see(
        Event(
            "response.completed",
            json.dumps(
                {"type": "response.completed", "response": {"id": "resp_7", "usage": RESPONSES_USAGE}}
            ).encode(),
        )
    )
    assert usage.response_id == "resp_7" and usage.counts["input_tokens"] == 200 and usage.done


def test_with_names_adds_only_what_is_missing():
    raw = json.dumps({"object": "list", "data": [{"id": "gpt-5"}, {"id": "haiku"}]}).encode()
    ids = [m["id"] for m in json.loads(oa.with_names(raw, ["imr", "haiku"]))["data"]]
    assert ids == ["gpt-5", "haiku", "imr"]
    assert oa.with_names(b"[]", ["imr"]) is None
