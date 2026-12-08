"""The proxy end to end: Claude Code-shaped requests through the real HTTP server to a fake API.

Nothing here reaches Anthropic. The fake upstream answers like the Messages API (a stream of events with
usage, or an error), records what it was sent, and can be told to refuse a model.
"""

from __future__ import annotations

import contextlib
import copy
import http.client
import json
import logging
import os
import socket
import socketserver
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from intelligent_model_router.engine import FakeEngine
from intelligent_model_router.proxy import Control, read_status, start, write_control
from intelligent_model_router.proxy.anthropic import COMPACTION_HEADER
from intelligent_model_router.router import Router

EASY = "fix the typo in the README title"
MEDIUM = "add a retry to the upload function"
HARD = "design a lock-free multi-producer queue and prove it linearizable"
ANSWERS = {
    EASY: ("writing_editing", 0.05),
    MEDIUM: ("backend_logic", 0.5),
    HARD: ("architecture_planning", 0.97),
}
# Later prompts in a test say the same with a word added; they score the same.
ANSWERS |= {
    f"{text} {more}": answer for text, answer in list(ANSWERS.items()) for more in ("again", "now", "still")
}
ANSWERS |= {f"{MEDIUM} {i}": ANSWERS[MEDIUM] for i in range(6)}
TOKEN = "Bearer sk-test-not-a-real-token"
TOOLS = ["Agent", "Bash", "Edit", "Read", "Write"]

# ---------------------------------------------------------------------------------- the fake API


def sse(*events: tuple[str, dict]) -> bytes:
    return b"".join(f"event: {name}\ndata: {json.dumps(data)}\n\n".encode() for name, data in events)


def message_stream(model: str, usage: dict) -> bytes:
    start = {
        "type": "message_start",
        "message": {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": model,
            "content": [],
            "usage": usage,
        },
    }
    return sse(
        ("message_start", start),
        (
            "content_block_start",
            {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        ),
        ("ping", {"type": "ping"}),
        (
            "content_block_delta",
            {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "ok"}},
        ),
        ("content_block_stop", {"type": "content_block_stop", "index": 0}),
        (
            "message_delta",
            {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 7}},
        ),
        ("message_stop", {"type": "message_stop"}),
    )


def api_error(kind: str, message: str) -> dict:
    return {"type": "error", "error": {"type": kind, "message": message}}


def _json_or_none(raw: bytes):
    try:
        return json.loads(raw)
    except (ValueError, RecursionError):
        return None


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self):  # skip HTTPServer's reverse-DNS lookup, which can take 30 s on a Mac
        socketserver.TCPServer.server_bind(self)


class FakeAPI:
    """Records requests. `refuse[model_id]` is (status, error body) or "overloaded-event" / "late-error"."""

    def __init__(self):
        self.requests: list[dict] = []
        self.refuse: dict[str, object] = {}
        self.usage = {
            "input_tokens": 12,
            "cache_read_input_tokens": 3000,
            "cache_creation_input_tokens": 500,
            "output_tokens": 1,
        }
        self.lock = threading.Lock()
        api = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format, *args):
                pass

            def do_HEAD(self):
                api.record(self, b"")
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_GET(self):
                api.record(self, b"")
                body = json.dumps({"data": [{"id": "claude-opus-5-5"}], "path": self.path}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                api.record(self, raw)
                body = _json_or_none(raw)
                if not isinstance(body, dict):
                    return self.reply(400, api_error("invalid_request_error", "not JSON"))
                if self.path.startswith("/v1/messages/count_tokens"):
                    return self.reply(200, {"input_tokens": 10})
                model = body["model"]
                refuse = api.refuse.get(model)
                if isinstance(refuse, tuple):
                    return self.reply(refuse[0], refuse[1])
                if not body.get("stream"):
                    return self.reply(
                        200,
                        {
                            "id": "msg_1",
                            "type": "message",
                            "model": model,
                            "role": "assistant",
                            "content": [{"type": "text", "text": "ok"}],
                            "usage": {**api.usage, "output_tokens": 5},
                        },
                    )
                if refuse == "overloaded-event":
                    data = sse(("error", api_error("overloaded_error", "Overloaded")))
                elif refuse == "late-error":
                    data = message_stream(model, api.usage).split(b"event: content_block_delta")[0]
                    data += sse(("error", api_error("overloaded_error", "Overloaded")))
                else:
                    data = message_stream(model, api.usage)
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                for i in range(0, len(data), 50):  # in small pieces, as a network would
                    part = data[i : i + 50]
                    self.wfile.write(b"%x\r\n%s\r\n" % (len(part), part))
                self.wfile.write(b"0\r\n\r\n")

            def reply(self, status, data):
                body = json.dumps(data).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = _Server(("127.0.0.1", 0), H)
        threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        ).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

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


# ---------------------------------------------------------------------------------- Claude Code's side


def conversation(first: str) -> list[dict]:
    """A new conversation's messages, as Claude Code sends them (reminder blocks, then a system message)."""
    return [
        {
            "role": "user",
            "content": [
                {
                    "type": "text",
                    "text": "<system-reminder>\nAs you answer, CLAUDE.md says ...\n</system-reminder>",
                },
                {"type": "text", "text": first},
            ],
        },
        {
            "role": "system",
            "content": [{"type": "text", "text": "tools were added", "cache_control": {"type": "ephemeral"}}],
        },
    ]


def body(
    messages: list[dict], *, model: str = "claude-opus-5-5", tools: list[str] = TOOLS, stream=True
) -> dict:
    data = {
        "model": model,
        "messages": messages,
        "system": [
            {"type": "text", "text": "You are Claude Code."},
            {"type": "text", "text": "Instructions", "cache_control": {"type": "ephemeral", "ttl": "1h"}},
        ],
        "tools": [{"name": t, "description": t, "input_schema": {"type": "object"}} for t in tools],
        "metadata": {"user_id": "u"},
        "max_tokens": 128000,
        "thinking": {"type": "adaptive", "display": "omitted"},
        "output_config": {"effort": "high"},
        "stream": stream,
    }
    if not tools:
        del data["tools"]
    return data


def then(messages: list[dict], *more: dict) -> list[dict]:
    return copy.deepcopy(messages) + list(more)


def tool_turn(messages: list[dict]) -> list[dict]:
    return then(
        messages,
        {"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "Read", "input": {}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "file text"}]},
    )


def typed(messages: list[dict], text: str) -> list[dict]:
    return then(
        messages,
        {"role": "assistant", "content": [{"type": "text", "text": "done"}]},
        {"role": "user", "content": [{"type": "text", "text": text}]},
    )


class Client:
    """Sends requests to the proxy the way Claude Code does."""

    def __init__(self, url: str, session: str = "s-1"):
        self.host, self.port = url.removeprefix("http://").split(":")
        self.session = session

    def headers(self, prompt: str | None, extra: dict | None = None) -> dict:
        h = {
            "Authorization": TOKEN,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Accept-Encoding": "gzip, deflate, br, zstd",
            "anthropic-version": "2023-06-01",
            "anthropic-beta": "claude-code-20250219,oauth-2025-04-20",
            "x-claude-code-session-id": self.session,
            "Connection": "keep-alive",
        }
        if prompt:
            h["x-claude-code-prompt-id"] = prompt
        return h | (extra or {})

    def send(
        self,
        data: dict | bytes,
        *,
        prompt: str | None = "p-1",
        path="/v1/messages?beta=true",
        extra: dict | None = None,
        method="POST",
    ):
        conn = http.client.HTTPConnection(self.host, int(self.port), timeout=10)
        raw = data if isinstance(data, bytes) else json.dumps(data).encode()
        conn.request(
            method, path, body=raw if method == "POST" else None, headers=self.headers(prompt, extra)
        )
        reply = conn.getresponse()
        content = reply.read()
        conn.close()
        return reply, content


# ---------------------------------------------------------------------------------- fixtures


@pytest.fixture
def api():
    fake = FakeAPI()
    yield fake
    fake.close()


@pytest.fixture
def env(tmp_path):
    return {"IMR_STATE_HOME": str(tmp_path / "state"), "IMR_CONFIG_HOME": str(tmp_path / "config")}


@pytest.fixture
def engine():
    return FakeEngine(ANSWERS)


@pytest.fixture
def proxy(api, env, engine, tmp_path):
    router = Router({}, engine=engine, fail_open=True)
    server = start(port=0, upstream=api.url, router=router, env=env, cwd=tmp_path)
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def client(proxy):
    return Client(proxy.url)


def stripped(data: dict) -> dict:
    return {k: v for k, v in data.items() if k not in ("model", "output_config")}


# ---------------------------------------------------------------------------------- routing


def test_a_typed_prompt_goes_to_the_model_it_needs_and_nothing_else_changes(api, client):
    sent = body(conversation(EASY))
    reply, content = client.send(sent)
    assert reply.status == 200
    got = api.requests[-1]
    assert got["body"]["model"] == "claude-haiku-5-5"
    assert got["body"]["output_config"] == {"effort": "medium"}  # Haiku's effort, as Claude Code would send
    assert stripped(got["body"]) == stripped(sent)  # history, system prompt and tools untouched
    assert got["headers"]["authorization"] == TOKEN  # the sign-in passes through as it came
    assert got["headers"]["anthropic-beta"] == "claude-code-20250219,oauth-2025-04-20"
    assert got["headers"]["accept-encoding"] == "identity"  # so the stream can be read on the way
    assert got["headers"]["host"] == api.url.removeprefix("http://")
    assert reply.getheader("x-imr-model") == "haiku"
    assert content == message_stream("claude-haiku-5-5", api.usage)  # the stream comes back byte for byte


def test_hard_prompt_goes_to_fable_and_its_tool_turns_stay_there(api, client):
    first = conversation(HARD)
    client.send(body(first))
    client.send(body(tool_turn(first)))  # Claude Code still says Opus: its own setting
    client.send(body(tool_turn(tool_turn(first))))
    assert api.models() == ["claude-fable-5-2"] * 3
    assert all(r["body"]["output_config"] == {"effort": "xhigh"} for r in api.requests)


def test_the_conversation_learns_what_the_reply_cost(api, client, proxy):
    client.send(body(conversation(EASY)))
    (conv,) = proxy.proxy._conversations.values()
    u = api.usage
    total = u["input_tokens"] + u["cache_read_input_tokens"] + u["cache_creation_input_tokens"] + 7
    assert conv.session.context_tokens == total
    assert conv.session.cache_warm


def test_a_step_down_waits_while_the_cache_is_worth_more(api, client, proxy):
    api.usage = {
        "input_tokens": 50,
        "cache_read_input_tokens": 150_000,
        "cache_creation_input_tokens": 0,
        "output_tokens": 1,
    }
    first = conversation(HARD)
    client.send(body(first))
    client.send(
        body(
            typed(first, EASY),
        ),
        prompt="p-2",
    )
    assert api.models() == ["claude-fable-5-2", "claude-fable-5-2"]
    status = proxy.proxy.status.snapshot()
    assert status["recent"][-1]["kept"] is True


def test_a_harder_prompt_moves_up_at_once(api, client):
    first = conversation(EASY)
    client.send(body(first))
    client.send(body(typed(first, HARD)), prompt="p-2")
    assert api.models() == ["claude-haiku-5-5", "claude-fable-5-2"]


def test_only_text_typed_is_scored_not_what_claude_code_added(api, client, engine):
    client.send(body(conversation(EASY)))
    assert engine.calls == [[EASY]]


def test_a_prompt_sent_again_is_not_scored_again(api, client, engine):
    sent = body(conversation(HARD))
    client.send(sent)
    client.send(sent, extra={"x-stainless-retry-count": "1"})
    assert engine.calls == [[HARD]]
    assert api.models() == ["claude-fable-5-2"] * 2


def test_a_compaction_keeps_the_conversation_model(api, client, engine):
    first = conversation(HARD)
    client.send(body(first))
    compact = typed(first, "Summarise the conversation so far.")
    client.send(body(compact), extra={COMPACTION_HEADER: "true"})
    assert api.models() == ["claude-fable-5-2"] * 2
    assert engine.calls == [[HARD]]


def test_the_verbose_log_says_where_each_prompt_went_and_never_the_prompt(api, client, caplog):
    caplog.set_level(logging.INFO, logger="intelligent_model_router")
    client.send(body(conversation(HARD)))
    client.send(body(tool_turn(conversation(HARD))))
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("a prompt goes to")]
    assert lines == [lines[0]] and lines[0].startswith("a prompt goes to fable: ")
    assert HARD not in caplog.text


def test_after_a_compaction_the_task_carries_on_with_its_model(api, client, engine):
    first = conversation(HARD)
    client.send(body(first))
    client.send(body(typed(first, "Summarise the conversation so far.")), extra={COMPACTION_HEADER: "true"})
    # Claude Code goes on in a new conversation that starts with the summary, under the same prompt id.
    summary = conversation("This session is being continued from a previous conversation. Summary: ...")
    client.send(body(summary))
    client.send(body(tool_turn(summary)))
    client.send(body(typed(summary, EASY)), prompt="p-2")  # the next typed prompt is routed again
    assert api.models()[:4] == ["claude-fable-5-2"] * 4
    assert len(api.models()) == 5
    assert engine.calls == [[HARD], [EASY]]  # the summary is not scored


def test_a_subagent_started_after_a_compaction_is_still_a_subagent(api, client):
    first = conversation(HARD)
    client.send(body(first))
    client.send(body(typed(first, "Summarise.")), extra={COMPACTION_HEADER: "true"})
    task = body(conversation("Find every caller"), model="claude-haiku-5-5", tools=["Read"])
    client.send(task)
    assert api.models()[-1] == "claude-haiku-5-5"


def test_new_conversation_after_clear_is_routed_even_if_the_tools_changed(api, client):
    client.send(body(conversation(HARD)))
    client.send(body(conversation(EASY), tools=[*TOOLS, "mcp__docs__search"]), prompt="p-2")
    assert api.models() == ["claude-fable-5-2", "claude-haiku-5-5"]


def test_new_conversation_after_clear_is_routed_afresh(api, client):
    client.send(body(conversation(HARD)))
    client.send(body(conversation(EASY)), prompt="p-2")  # /clear: a new first message
    assert api.models() == ["claude-fable-5-2", "claude-haiku-5-5"]


# ---------------------------------------------------------------------------------- left alone


def test_background_calls_pass_unchanged(api, client):
    sent = json.dumps(
        body(
            [{"role": "user", "content": "Write a 3-word title"}],
            model="claude-haiku-5-5",
            tools=[],
            stream=False,
        )
    ).encode()
    reply, content = client.send(sent, prompt=None)
    assert reply.status == 200
    assert api.requests[-1]["raw"] == sent
    assert reply.getheader("x-imr-model") is None
    assert json.loads(content)["model"] == "claude-haiku-5-5"


def test_a_subagent_keeps_the_model_claude_code_gave_it(api, client, engine):
    client.send(body(conversation(HARD)))
    task = body(
        conversation("Find every caller of parse_config"), model="claude-haiku-5-5", tools=["Read", "Bash"]
    )
    sent = json.dumps(task).encode()
    client.send(sent)  # same prompt id as the main conversation
    client.send(body(tool_turn(task["messages"]), model="claude-haiku-5-5", tools=["Read", "Bash"]))
    assert api.requests[1]["raw"] == sent
    assert api.models() == ["claude-fable-5-2", "claude-haiku-5-5", "claude-haiku-5-5"]
    assert engine.calls == [[HARD]]


def test_a_subagent_is_told_apart_by_its_tools_without_prompt_ids(api, client):
    client.send(body(conversation(HARD)), prompt=None)  # `claude -p` sends no prompt id
    task = body(conversation(EASY), model="claude-sonnet-5-5", tools=["Read"])
    client.send(task, prompt=None)
    assert api.models() == ["claude-fable-5-2", "claude-sonnet-5-5"]


def test_tool_turns_of_a_conversation_the_proxy_never_saw_pass_unchanged(api, client):
    sent = json.dumps(body(tool_turn(conversation(HARD)))).encode()
    client.send(sent)
    assert api.requests[-1]["raw"] == sent


def test_other_paths_pass_unchanged(api, client):
    reply, _ = client.send(b"", method="HEAD", path="/api/hello")
    assert reply.status == 200
    reply, content = client.send(b"", method="GET", path="/v1/models?limit=20")
    assert json.loads(content)["path"] == "/v1/models?limit=20"
    count = json.dumps(body(conversation(EASY), stream=False)).encode()
    reply, content = client.send(count, path="/v1/messages/count_tokens?beta=true")
    assert json.loads(content) == {"input_tokens": 10}
    assert api.requests[-1]["raw"] == count
    assert [r["method"] for r in api.requests] == ["HEAD", "GET", "POST"]
    assert api.requests[0]["headers"]["accept-encoding"] == "gzip, deflate, br, zstd"  # not ours to change


def test_off_passes_everything_unchanged(api, client, proxy, env, engine):
    from intelligent_model_router.proxy import control_path

    write_control(control_path(env), Control(enabled=False))
    proxy.proxy.control.every = 0  # it is read at most once a second; the test need not wait
    sent = json.dumps(body(conversation(EASY))).encode()
    client.send(sent)
    assert api.requests[-1]["raw"] == sent
    assert engine.calls == []


def test_pin_holds_every_prompt_on_one_model(api, client, proxy, env):
    from intelligent_model_router.proxy import control_path

    write_control(control_path(env), Control(pin="opus"))
    proxy.proxy.control.every = 0
    client.send(body(conversation(EASY)))
    assert api.models() == ["claude-opus-5-5"]
    assert api.requests[-1]["body"]["output_config"] == {"effort": "high"}


# ---------------------------------------------------------------------------------- fallback


def test_fable_not_on_the_plan_goes_to_opus_and_is_remembered(api, client, proxy):
    api.refuse["claude-fable-5-2"] = (404, api_error("not_found_error", "model: claude-fable-5-2"))
    first = conversation(HARD)
    reply, content = client.send(body(first))
    assert reply.status == 200
    assert reply.getheader("x-imr-model") == "opus"
    assert content == message_stream("claude-opus-5-5", api.usage)
    assert api.models() == ["claude-fable-5-2", "claude-opus-5-5"]
    assert api.requests[-1]["body"]["output_config"] == {"effort": "high"}
    assert stripped(api.requests[-1]["body"]) == stripped(body(first))

    client.send(body(tool_turn(first)))  # the rest of the task stays on Opus
    client.send(body(conversation(HARD + " again")), prompt="p-2")  # remembered: no second refusal
    assert api.models()[2:] == ["claude-opus-5-5", "claude-opus-5-5"]
    status = proxy.proxy.status.snapshot()
    assert status["sessions"]["s-1"]["line"].startswith("imr · opus (fable unavailable)")
    assert status["unavailable"] == ["fable"]


def test_overloaded_fable_goes_to_opus_for_this_prompt_only(api, client, proxy):
    api.refuse["claude-fable-5-2"] = "overloaded-event"
    first = conversation(HARD)
    reply, content = client.send(body(first))
    assert reply.status == 200 and b"overloaded" not in content
    assert api.models() == ["claude-fable-5-2", "claude-opus-5-5"]
    assert proxy.proxy.status.snapshot()["sessions"]["s-1"]["line"].startswith("imr · opus (fable busy)")
    del api.refuse["claude-fable-5-2"]
    client.send(body(conversation(HARD + " again")), prompt="p-2")
    assert api.models()[-1] == "claude-fable-5-2"  # the next prompt tries Fable again


def test_529_falls_back_too(api, client):
    api.refuse["claude-fable-5-2"] = (529, api_error("overloaded_error", "Overloaded"))
    reply, _ = client.send(body(conversation(HARD)))
    assert reply.status == 200
    assert api.models() == ["claude-fable-5-2", "claude-opus-5-5"]


def test_a_spend_cap_is_passed_back_not_hidden(api, client):
    refusal = api_error("rate_limit_error", "You have reached your spend limit")
    api.refuse["claude-fable-5-2"] = (429, refusal)
    reply, content = client.send(body(conversation(HARD)))
    assert reply.status == 429
    assert json.loads(content) == refusal
    assert api.models() == ["claude-fable-5-2"]


def test_no_fallback_left_passes_the_error_back(api, client):
    api.refuse["claude-fable-5-2"] = (529, api_error("overloaded_error", "Overloaded"))
    api.refuse["claude-opus-5-5"] = (529, api_error("overloaded_error", "Overloaded"))
    reply, content = client.send(body(conversation(HARD)))
    assert reply.status == 529
    assert json.loads(content)["error"]["type"] == "overloaded_error"
    assert api.models() == ["claude-fable-5-2", "claude-opus-5-5"]


def test_an_error_after_the_stream_started_is_passed_back(api, client):
    api.refuse["claude-fable-5-2"] = "late-error"
    reply, content = client.send(body(conversation(HARD)))
    assert reply.status == 200
    assert b"message_start" in content and b"overloaded_error" in content
    assert api.models() == ["claude-fable-5-2"]


def test_other_errors_are_passed_back_as_they_are(api, client):
    bad = api_error("invalid_request_error", "messages: bad")
    api.refuse["claude-haiku-5-5"] = (400, bad)
    reply, content = client.send(body(conversation(EASY)))
    assert reply.status == 400 and json.loads(content) == bad
    assert api.models() == ["claude-haiku-5-5"]


# ---------------------------------------------------------------------------------- shadow mode


@pytest.fixture
def shadow(api, env, engine, tmp_path):
    router = Router({"mode": "shadow"}, engine=engine, fail_open=True, env=env)
    server = start(port=0, upstream=api.url, router=router, env=env, cwd=tmp_path)
    yield server
    server.shutdown()
    server.server_close()


def _records(env) -> list[dict]:
    from pathlib import Path

    path = Path(env["IMR_STATE_HOME"]) / "decisions.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_shadow_mode_sends_every_request_unchanged_and_logs_what_it_would_do(api, shadow, env):
    client = Client(shadow.url)
    first = conversation(HARD)
    raw = json.dumps(body(first)).encode()
    reply, _ = client.send(raw)
    client.send(body(tool_turn(first)))
    assert reply.status == 200 and reply.getheader("x-imr-model") is None
    assert api.requests[0]["raw"] == raw  # the very bytes Claude Code sent
    assert api.models() == ["claude-opus-5-5", "claude-opus-5-5"]
    line = shadow.proxy.status.snapshot()["sessions"]["s-1"]["line"]
    assert line.startswith("imr shadow · fable")
    decision, usage, *_ = _records(env)
    assert decision["model"] == "fable"
    assert usage["kind"] == "usage" and usage["decision"] == decision["id"]
    assert usage["shadow"] is True and usage["asked"] == "opus" and usage["model"] == "opus"


def test_shadow_mode_keeps_the_model_routing_would_use_for_the_next_prompt(api, shadow):
    client = Client(shadow.url)
    first = conversation(HARD)
    client.send(body(first))
    client.send(body(typed(first, HARD + " again")), prompt="p-2")
    (conv,) = shadow.proxy._conversations.values()
    assert conv.session.model == "fable"  # not opus, which answered


def test_shadow_mode_never_falls_back(api, shadow):
    api.refuse["claude-opus-5-5"] = (529, api_error("overloaded_error", "Overloaded"))
    reply, _ = Client(shadow.url).send(body(conversation(HARD)))
    assert reply.status == 529
    assert api.models() == ["claude-opus-5-5"]


def test_the_usage_record_names_the_model_claude_code_asked_for(api, env, engine, tmp_path):
    router = Router({"log": {"enabled": True}}, engine=engine, fail_open=True, env=env)
    server = start(port=0, upstream=api.url, router=router, env=env, cwd=tmp_path)
    try:
        Client(server.url).send(body(conversation(EASY)))
    finally:
        server.shutdown()
        server.server_close()
    usage = [r for r in _records(env) if r.get("kind") == "usage"]
    assert usage[0]["asked"] == "opus" and usage[0]["model"] == "haiku" and "shadow" not in usage[0]


# ---------------------------------------------------------------------------------- failing open


def test_routing_trouble_sends_the_request_on_unchanged(api, client, proxy):
    def broken(*_a, **_k):
        raise RuntimeError("boom")

    proxy.proxy.plan = broken
    sent = json.dumps(body(conversation(EASY))).encode()
    reply, _ = client.send(sent)
    assert reply.status == 200
    assert api.requests[-1]["raw"] == sent


def test_an_engine_that_cannot_load_routes_to_the_default_model(api, env, tmp_path):
    class Broken(FakeEngine):
        def score_many(self, texts, batch_size=32):
            raise RuntimeError("no model")

    router = Router({}, engine=Broken(), fail_open=True)
    server = start(port=0, upstream=api.url, router=router, env=env, cwd=tmp_path)
    try:
        reply, _ = Client(server.url).send(body(conversation(EASY)))
        assert reply.status == 200
        assert api.models() == [router.policy.table.get(router.config["default_model"]).id]
    finally:
        server.shutdown()
        server.server_close()


def test_not_json_passes_unchanged(api, client):
    reply, _ = client.send(b"not json")
    assert api.requests[-1]["raw"] == b"not json"


def test_unreachable_upstream_gives_an_api_shaped_error(env, tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        dead = s.getsockname()[1]
    router = Router({}, engine=FakeEngine(ANSWERS), fail_open=True)
    server = start(port=0, upstream=f"http://127.0.0.1:{dead}", router=router, env=env, cwd=tmp_path)
    try:
        reply, content = Client(server.url).send(body(conversation(EASY)))
        assert reply.status == 502
        assert json.loads(content)["error"]["type"] == "api_error"
    finally:
        server.shutdown()
        server.server_close()


def test_a_client_that_hangs_up_does_not_stop_the_proxy(api, client, proxy):
    conn = socket.create_connection(("127.0.0.1", proxy.port))
    raw = json.dumps(body(conversation(HARD))).encode()
    conn.sendall(b"POST /v1/messages HTTP/1.1\r\nHost: x\r\nContent-Length: %d\r\n\r\n%s" % (len(raw), raw))
    conn.close()
    time.sleep(0.2)
    reply, _ = client.send(body(conversation(EASY)), prompt="p-2")
    assert reply.status == 200


# ---------------------------------------------------------------------------------- status


def test_status_file_says_what_was_chosen_and_never_the_prompt(api, client, env):
    from intelligent_model_router.proxy import status_path

    client.send(body(conversation(HARD)))
    data = read_status(status_path(env))
    assert data is not None and data["running"] is True
    assert data["sessions"]["s-1"]["line"] == "imr · fable · expert 0.97 · architecture planning"
    assert len(data["recent"]) == 1
    text = status_path(env).read_text()
    assert HARD not in text and "sk-test" not in text


def test_status_keeps_the_last_five(api, client, proxy):
    first = conversation(EASY)
    msgs = first
    client.send(body(msgs))
    for i in range(6):
        msgs = typed(msgs, f"{MEDIUM} {i}")
        client.send(body(msgs), prompt=f"p-{i + 2}")
    assert len(proxy.proxy.status.snapshot()["recent"]) == 5


def test_status_page_is_for_this_machine_only(api, client, proxy):
    reply, content = client.send(b"", method="GET", path="/_imr/status")
    assert reply.status == 200
    data = json.loads(content)
    assert data["enabled"] is True and data["profile"] == "balanced"
    reply, _ = client.send(b"", method="GET", path="/_imr/status", extra={"Origin": "https://example.com"})
    assert reply.status == 403
    reply, content = client.send(b"", method="GET", path="/_imr/health")
    health = json.loads(content)
    assert health["ok"] is True and health["service"] == "imr-proxy" and health["pid"] == os.getpid()
    assert health["upstream"] == api.url


def test_stopping_marks_the_status_file(api, env, tmp_path):
    from intelligent_model_router.proxy import status_path

    server = start(port=0, upstream=api.url, router=Router({}, engine=FakeEngine()), env=env, cwd=tmp_path)
    server.shutdown()
    server.server_close()
    assert (read_status(status_path(env)) or {}).get("running") is False


def test_port_in_use_says_so(api, env, proxy, tmp_path):
    from intelligent_model_router.proxy import ProxyError, build

    with pytest.raises(ProxyError, match="already in use"):
        build(
            port=proxy.port, upstream=api.url, router=Router({}, engine=FakeEngine()), env=env, cwd=tmp_path
        )


# ---------------------------------------------------------------------------------- upkeep


def test_settings_changes_apply_from_the_next_prompt(api, env, tmp_path):
    from intelligent_model_router.config import user_config_path

    router = Router(engine=FakeEngine(ANSWERS), fail_open=True, env=env, cwd=tmp_path)
    server = start(port=0, upstream=api.url, router=router, env=env, cwd=tmp_path)
    try:
        client = Client(server.url)
        client.send(body(conversation(EASY)))
        path = user_config_path(env)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"types": {"writing_editing": {"model": "sonnet"}}}))
        server.proxy._config_checked -= 10
        client.send(body(conversation(EASY + " now")), prompt="p-2")
        assert api.models() == ["claude-haiku-5-5", "claude-sonnet-5-5"]

        path.write_text("{ broken")
        server.proxy._config_checked -= 10
        client.send(body(conversation(EASY + " still")), prompt="p-3")
        assert api.models()[-1] == "claude-sonnet-5-5"  # bad settings: the last good ones stay
        assert server.proxy.status is not None
        assert "settings_problem" in server.proxy.status.snapshot()
    finally:
        server.shutdown()
        server.server_close()


def test_a_change_to_your_profile_in_use_applies_from_the_next_prompt(api, env, tmp_path):
    from intelligent_model_router import profile_files as pf
    from intelligent_model_router.config import user_config_path

    pf.save(pf.parse("name: mine\ntiers: haiku 100%\n"), env)
    path = user_config_path(env)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"profile": "mine"}))
    router = Router(engine=FakeEngine(ANSWERS), fail_open=True, env=env, cwd=tmp_path)
    server = start(port=0, upstream=api.url, router=router, env=env, cwd=tmp_path)
    try:
        client = Client(server.url)
        client.send(body(conversation(EASY)))
        pf.save(pf.parse("name: mine\ntiers: sonnet 100%\n"), env)  # imr profile edit mine
        server.proxy._config_checked -= 10
        client.send(body(conversation(EASY + " now")), prompt="p-2")
        assert api.models() == ["claude-haiku-5-5", "claude-sonnet-5-5"]
    finally:
        server.shutdown()
        server.server_close()


def test_the_model_is_freed_after_an_idle_spell(api, env, tmp_path):
    now = [0.0]
    router = Router({}, engine=None, fail_open=True)
    router._engine = FakeEngine(ANSWERS)  # loaded, as if by the first prompt
    from intelligent_model_router.proxy.server import Proxy

    p = Proxy(router, api.url, idle_minutes=15, env=env, cwd=tmp_path, clock=lambda: now[0])
    now[0] = 14 * 60
    p.tick()
    assert router.engine_loaded
    now[0] = 15 * 60
    p.tick()
    assert not router.engine_loaded


def test_the_unavailable_memory_expires(api, env, tmp_path):
    now = [0.0]
    from intelligent_model_router.proxy.server import Proxy

    p = Proxy(
        Router({}, engine=FakeEngine()),
        api.url,
        remember_minutes=60,
        env=env,
        cwd=tmp_path,
        clock=lambda: now[0],
    )
    p.mark("claude-fable-5-2", "unavailable")
    p.mark("opus", "busy")  # busy is not remembered
    assert p.unavailable() == {"fable"}
    now[0] = 3600
    assert p.unavailable() == set()


# ---------------------------------------------------------------------------------- found in review


def test_a_lone_surrogate_in_the_history_does_not_stop_routing(api, client):
    # A tool output cut through an emoji: JSON.stringify sends a lone surrogate escape.
    messages = tool_turn(conversation(HARD))
    messages[-1]["content"][0]["content"] = "cut \ud83d"
    raw = json.dumps(body(typed(messages, EASY)), ensure_ascii=True).encode()
    assert b"\\ud83d" in raw
    client.send(raw, prompt="p-2")
    assert api.models() == ["claude-haiku-5-5"]
    assert api.requests[-1]["body"]["messages"][3]["content"][0]["content"] == "cut \ud83d"


def test_a_body_nested_too_deep_to_read_goes_on_unchanged(api, client):
    raw = b'{"model":"claude-opus-5-5","messages":' + b"[" * 100_000 + b"]" * 100_000 + b"}"
    reply, _ = client.send(raw)
    assert reply.status == 400  # the fake API's answer: the request reached it unchanged
    assert api.requests[-1]["raw"] == raw


def test_a_web_page_cannot_use_the_proxy(api, client):
    reply, content = client.send(body(conversation(HARD)), extra={"Origin": "https://example.com"})
    assert reply.status == 403
    assert json.loads(content)["error"]["type"] == "permission_error"
    assert api.requests == []


def test_a_request_cut_short_by_the_client_is_not_sent_on(api, proxy):
    raw = json.dumps(body(conversation(HARD))).encode()
    with socket.create_connection(("127.0.0.1", proxy.port), timeout=5) as sock:
        head = f"POST /v1/messages HTTP/1.1\r\nHost: x\r\nContent-Length: {len(raw)}\r\n\r\n"
        sock.sendall(head.encode() + raw[:50])
        sock.shutdown(socket.SHUT_WR)
        sock.recv(1024)
    time.sleep(0.2)
    assert api.requests == []


def test_the_proxys_own_pages_keep_a_kept_alive_connection_usable(proxy):
    conn = http.client.HTTPConnection("127.0.0.1", proxy.port, timeout=5)
    conn.request("POST", "/_imr/health", body=b"stray body")
    first = conn.getresponse()
    assert first.status == 200 and json.loads(first.read())["ok"] is True
    conn.request("HEAD", "/_imr/health")
    head = conn.getresponse()
    assert head.status == 200 and head.read() == b""
    conn.request("GET", "/_imr/health")
    last = conn.getresponse()
    assert last.status == 200 and json.loads(last.read())["ok"] is True
    conn.close()


def test_a_client_gone_before_a_whole_reply_does_not_break_a_pooled_connection(
    api, proxy, client, monkeypatch
):
    from intelligent_model_router.proxy import server as srv

    real_start = srv.Handler._start
    calls = []

    def flaky_start(self, *args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise srv._ClientGone
        return real_start(self, *args, **kwargs)

    monkeypatch.setattr(srv.Handler, "_start", flaky_start)
    with contextlib.suppress(http.client.HTTPException, OSError):  # the proxy closed: the client "went"
        client.send(body(conversation(HARD), stream=False))
    assert all(conn.sock is not None for conn in proxy.proxy.upstream._idle)
    reply, _ = client.send(body(conversation(EASY), stream=False), prompt="p-2")
    assert reply.status == 200


def test_old_claude_code_sessions_are_forgotten(api, proxy, monkeypatch):
    from intelligent_model_router.proxy import server as srv

    monkeypatch.setattr(srv, "MAX_CLIENTS", 3)
    for i in range(6):
        Client(proxy.url, session=f"s-{i}").send(body(conversation(HARD)))
    assert list(proxy.proxy._clients) == ["s-3", "s-4", "s-5"]


# ---------------------------------------------------------------------------------- newer model versions


def test_a_newer_version_seen_answering_is_used_from_then_on(api, client):
    from intelligent_model_router.models import seen

    # Claude Code's own background call asks for a Haiku newer than the list's; it goes on unchanged.
    client.send(body(conversation(EASY), model="claude-haiku-5-6", tools=[]))
    assert api.models() == ["claude-haiku-5-6"]
    assert seen()["haiku"]["id"] == "claude-haiku-5-6"  # it answered, so the account can use it
    # From now on an easy prompt goes to the newest Haiku seen, whatever model Claude Code asks for.
    client.send(body(conversation(EASY)), prompt="p-2")
    assert api.models()[-1] == "claude-haiku-5-6"


def test_a_newer_version_that_fails_is_not_learned(api, client):
    from intelligent_model_router.models import seen

    api.refuse["claude-haiku-5-7"] = (404, api_error("not_found_error", "model: claude-haiku-5-7"))
    client.send(body(conversation(EASY), model="claude-haiku-5-7", tools=[]))
    assert "haiku" not in seen()


def test_your_own_model_id_is_sent_even_when_a_newer_one_is_asked_for(api, env, engine, tmp_path):
    router = Router({"models": {"haiku": {"id": "claude-haiku-5-5"}}}, engine=engine, fail_open=True)
    server = start(port=0, upstream=api.url, router=router, env=env, cwd=tmp_path)
    try:
        Client(server.url).send(body(conversation(EASY), model="claude-haiku-5-6"))
    finally:
        server.shutdown()
        server.server_close()
    assert api.models() == ["claude-haiku-5-5"]  # as `imr models` says: your id is the one used


def test_a_refused_version_routing_never_chose_does_not_mark_the_family(api, client, proxy):
    # Claude Code asks for a Haiku this account cannot use; routing kept it, and it was refused.
    api.refuse["claude-haiku-5-7"] = (404, api_error("not_found_error", "model: claude-haiku-5-7"))
    reply, _ = client.send(body(conversation(EASY), model="claude-haiku-5-7"))
    assert reply.status == 200 and api.models()[0] == "claude-haiku-5-7"
    assert proxy.proxy.unavailable() == set()  # the listed Haiku is still fine to use
    client.send(body(conversation(EASY + " again")), prompt="p-2")
    assert api.models()[-1] == "claude-haiku-5-5"


def test_a_learned_version_that_is_refused_is_forgotten(api, client, proxy):
    from intelligent_model_router.models import learn, seen

    # Learned on another account, say: this one has no such model.
    learn("claude-haiku-5-6")
    proxy.proxy.router.use(proxy.proxy.router.config)
    api.refuse["claude-haiku-5-6"] = (404, api_error("not_found_error", "model: claude-haiku-5-6"))
    reply, _ = client.send(body(conversation(EASY)))
    assert reply.status == 200
    assert api.models() == ["claude-haiku-5-6", "claude-haiku-5-5"]  # the listed version, not Sonnet
    assert reply.getheader("x-imr-model") == "haiku"
    assert "haiku" not in seen() and proxy.proxy.unavailable() == set()
    client.send(body(conversation(EASY + " again")), prompt="p-2")
    assert api.models()[-1] == "claude-haiku-5-5"


def test_shadow_mode_learns_no_newer_version(api, shadow):
    from intelligent_model_router.models import seen

    Client(shadow.url).send(body(conversation(EASY), model="claude-haiku-5-6", tools=[]))
    assert api.models() == ["claude-haiku-5-6"] and "haiku" not in seen()


def test_health_says_which_project_settings_the_proxy_reads(api, env, engine, tmp_path):
    import json
    import urllib.request

    (tmp_path / ".intelligent-model-router.json").write_text("{}", encoding="utf-8")
    router = Router(engine=engine, fail_open=True, env=env, cwd=tmp_path)
    server = start(port=0, upstream=api.url, router=router, env=env, cwd=tmp_path)
    try:
        with urllib.request.urlopen(f"{server.url}/_imr/health") as reply:
            health = json.loads(reply.read())
    finally:
        server.shutdown()
        server.server_close()
    assert health["project"] == str(tmp_path / ".intelligent-model-router.json")


def test_a_routed_prompt_keeps_a_newer_version_of_the_family_it_goes_to(api, client):
    client.send(body(conversation(EASY), model="claude-haiku-5-6"))
    got = api.requests[-1]["body"]
    assert got["model"] == "claude-haiku-5-6"  # routing chose Haiku; the newer one asked for is kept
