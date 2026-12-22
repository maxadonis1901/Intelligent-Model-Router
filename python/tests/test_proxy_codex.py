"""Codex through the proxy: the ChatGPT sign-in's own address, and telling Codex's texts from the person's.

Nothing here reaches OpenAI. The fake upstream records what it was sent and answers a Responses request
with the headers and events Codex reads. The shapes come from openai/codex (read 2026-12-22).
"""

from __future__ import annotations

import http.client
import json
import socketserver
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from intelligent_model_router.engine import FakeEngine
from intelligent_model_router.proxy import chatgpt_base_url, codex, start
from intelligent_model_router.proxy import openai as oa
from intelligent_model_router.router import Router

EASY = "fix the typo in the README title"
HARD = "design a lock-free multi-producer queue and prove it linearizable"
ANSWERS = {EASY: ("writing_editing", 0.05), HARD: ("architecture_planning", 0.97)}
TOKEN = "Bearer chatgpt-test-token-not-real"
AGENTS = "# AGENTS.md instructions for /repo\n\n<INSTRUCTIONS>\nUse tabs.\n</INSTRUCTIONS>"
FOLDER = "<environment_context>\n  <cwd>/repo</cwd>\n</environment_context>"
COMPACT = "You are performing a CONTEXT CHECKPOINT COMPACTION. Create a handoff summary."


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self):  # skip HTTPServer's reverse-DNS lookup, which can take 30 s on a Mac
        socketserver.TCPServer.server_bind(self)


class FakeChatGPT:
    def __init__(self):
        self.requests: list[dict] = []
        self.answered_by: dict[str, str] = {}  # model asked for -> the one the reply names
        self.refuse: dict[str, tuple[int, dict]] = {}
        api = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format, *args):
                pass

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                body = json.loads(raw)
                headers = {k.lower(): v for k, v in self.headers.items()}
                api.requests.append({"path": self.path, "headers": headers, "body": body})
                model = body["model"]
                if model in api.refuse:
                    return self.reply(api.refuse[model][0], json.dumps(api.refuse[model][1]).encode())
                named = api.answered_by.get(model, model)
                done = {"type": "response.completed", "response": {"id": "resp_1", "model": named}}
                data = f"event: response.completed\ndata: {json.dumps(done)}\n\n".encode()
                self.reply(200, data, "text/event-stream", named)

            def reply(self, status, raw, kind="application/json", model=None):
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(raw)))
                if model:
                    self.send_header("OpenAI-Model", model)
                self.end_headers()
                self.wfile.write(raw)

        self.server = _Server(("127.0.0.1", 0), H)
        threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        ).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/backend-api/codex"

    def models(self) -> list[str]:
        return [r["body"]["model"] for r in self.requests]

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def message(*texts: str, role: str = "user") -> dict:
    kind = "output_text" if role == "assistant" else "input_text"
    return {"type": "message", "role": role, "content": [{"type": kind, "text": t} for t in texts]}


def turn(*items: dict, model: str = "imr", **more) -> dict:
    return {"model": model, "instructions": "You are Codex.", "input": list(items), "stream": True, **more}


@pytest.fixture
def api():
    fake = FakeChatGPT()
    yield fake
    fake.close()


@pytest.fixture
def engine():
    return FakeEngine(ANSWERS)


@pytest.fixture
def make(api, engine, tmp_path):
    env = {"IMR_STATE_HOME": str(tmp_path / "state"), "IMR_CONFIG_HOME": str(tmp_path / "config")}
    started = []

    def serve(settings=None, openai_upstream="http://127.0.0.1:9/v1"):
        server = start(
            port=0,
            upstream="http://127.0.0.1:9",
            openai_upstream=openai_upstream,
            chatgpt_upstream=api.url,
            router=Router(settings or {}, engine=engine, fail_open=True, env=env),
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
def send(make):
    return sender(make())


def sender(server):
    host, port = server.url.removeprefix("http://").split(":")

    def post(body: dict, thread: str | None = "t1", **extra):
        conn = http.client.HTTPConnection(host, int(port), timeout=10)
        headers = {
            "Authorization": TOKEN,
            "ChatGPT-Account-ID": "acct",
            "Content-Type": "application/json",
            **({"thread-id": thread, "session-id": thread} if thread else {}),
            **{k.replace("_", "-"): v for k, v in extra.items()},
        }
        conn.request("POST", "/chatgpt/v1/responses", body=json.dumps(body).encode(), headers=headers)
        reply = conn.getresponse()
        content = reply.read()
        conn.close()
        return reply, content

    return post


# ---------------------------------------------------------------------------------- the sign-in's address


def test_codex_signed_in_with_chatgpt_is_routed_with_its_own_sign_in(api, send):
    reply, _ = send(turn(message(AGENTS, FOLDER), message(EASY)))
    assert reply.status == 200 and reply.getheader("x-imr-model") == "haiku"
    got = api.requests[-1]
    assert got["path"] == "/backend-api/codex/responses" and got["body"]["model"] == "gpt-6-luna"
    assert got["headers"]["authorization"] == TOKEN and got["headers"]["chatgpt-account-id"] == "acct"


def test_each_level_has_a_gpt_model_with_nothing_set(api, send):
    send(turn(message(EASY)), "a")
    send(turn(message(HARD)), "b")
    assert api.models() == ["gpt-6-luna", "gpt-6.3-astra"]


def test_ids_of_another_upstream_are_not_sent_to_chatgpt(api, make):
    models = {"proxy": {"openai": {"models": {"haiku": "local-small", "fable": "local-big"}}}}
    sender(make(models))(turn(message(EASY)))
    assert api.models() == ["gpt-6-luna"]
    api.requests.clear()
    own = {"proxy": {"openai": {"models": {"haiku": "gpt-6.1-terra"}}}}
    sender(make(own, "https://api.openai.com/v1"))(turn(message(EASY)))  # OpenAI's ids are the same there
    assert api.models() == ["gpt-6.1-terra"]


def test_an_effort_the_chosen_model_does_not_take_is_moved_to_the_closest(api, send):
    send(turn(message(HARD), reasoning={"effort": "none", "summary": "auto"}))
    assert api.requests[-1]["body"]["reasoning"] == {"effort": "low", "summary": "auto"}


def test_a_model_the_plan_does_not_include_falls_back(api, send):
    detail = "The 'gpt-6.3-astra' model is not supported when using Codex with a ChatGPT account."
    api.refuse["gpt-6.3-astra"] = (400, {"detail": detail})
    reply, _ = send(turn(message(HARD)))
    assert reply.status == 200 and api.models() == ["gpt-6.3-astra", "gpt-6.2-sol"]


def test_the_reply_names_the_model_codex_asked_for_unless_openai_changed_it(api, send):
    reply, _ = send(turn(message(EASY)))
    assert reply.getheader("OpenAI-Model") == "imr"
    api.answered_by["gpt-6.3-astra"] = "gpt-6.2-sol"  # OpenAI moved it: Codex should say so
    reply, _ = send(turn(message(HARD)), "t2")
    assert reply.getheader("OpenAI-Model") == "gpt-6.2-sol"


def test_the_address_for_codex(make):
    server = make()
    assert chatgpt_base_url(server.url) == f"{server.url}/chatgpt/v1"


# ---------------------------------------------------------------------------------- one conversation


def test_a_conversation_keeps_its_model_through_tools_and_a_compaction(api, send, engine):
    call = {"type": "function_call", "call_id": "c", "name": "shell", "arguments": "{}"}
    output = {"type": "function_call_output", "call_id": "c", "output": "ok"}
    history = [message(AGENTS, FOLDER), message(HARD)]
    send(turn(*history))
    send(turn(*history, call, output))
    send(turn(*history, call, output, message(COMPACT)), x_openai_subagent="compact")
    # Afterwards the conversation starts over from the summary; only the thread id says it is the same.
    summary = (
        "Another language model started to solve this problem and produced a summary of its thinking process."
    )
    send(turn(message(AGENTS), message(summary + " It is half done."), call, output))
    assert api.models() == ["gpt-6.3-astra"] * 4 and len(engine.calls) == 1


def test_a_helper_agent_does_not_change_the_main_conversation(api, send):
    send(turn(message(HARD)))
    send(turn(message(EASY)), x_openai_subagent="review")
    call = {"type": "function_call_output", "call_id": "c", "output": "ok"}
    send(turn(message(HARD), call))
    assert api.models() == ["gpt-6.3-astra", "gpt-6-luna", "gpt-6.3-astra"]


def test_a_note_after_the_prompt_is_not_the_prompt(api, send, engine):
    send(turn(message(HARD), message(FOLDER)))
    assert engine.calls == [[HARD]] and api.models() == ["gpt-6.3-astra"]


# ---------------------------------------------------------------------------------- Codex's own texts


@pytest.mark.parametrize(
    ("parts", "kind", "text"),
    [
        (["fix it"], "typed", "fix it"),
        ([AGENTS], "note", None),
        ([AGENTS, FOLDER], "note", None),
        ([AGENTS, "fix it"], "typed", "fix it"),
        (["<turn_aborted>\nThe user interrupted.\n</turn_aborted>"], "note", None),
        ([COMPACT], "compaction", None),
        (["# Context from my IDE setup:\n\n## My request for Codex:\nfix it"], "typed", "fix it"),
        (["what does <environment_context> mean?"], "typed", "what does <environment_context> mean?"),
        ([], "typed", None),
    ],
)
def test_reading_a_user_message(parts, kind, text):
    assert codex.read(parts) == (kind, text)


def test_the_thread_id_names_the_conversation():
    raw = json.dumps(turn(message("a"))).encode()
    other = json.dumps(turn(message("b"))).encode()
    headers = {"Thread-Id": "t1"}
    a, b = oa.parse(raw, "responses", headers), oa.parse(other, "responses", headers)
    assert (a.thread, a.first) == (b.thread, b.first) == ("t1", "")
    helper = oa.parse(raw, "responses", {**headers, "X-OpenAI-Subagent": "review"})
    assert helper.first == "review"
