"""The proxy's parts on their own: reading requests, the event stream, fallback reasons, headers, state."""

from __future__ import annotations

import http.client
import json
import os

import pytest

from intelligent_model_router.proxy import anthropic
from intelligent_model_router.proxy.fallback import describe, reason_for
from intelligent_model_router.proxy.state import (
    Control,
    ControlWatcher,
    Status,
    read_control,
    read_status,
    status_line,
    write_control,
)
from intelligent_model_router.proxy.stream import EventReader, Usage
from intelligent_model_router.proxy.upstream import Target, Upstream, forward_headers, reply_headers

# ---------------------------------------------------------------------------------- reading requests


def user(*blocks) -> dict:
    return {"role": "user", "content": list(blocks)}


def text(t: str) -> dict:
    return {"type": "text", "text": t}


def test_typed_text_leaves_out_what_claude_code_added():
    messages = [
        user(
            text("<system-reminder>\nCLAUDE.md says ...\n</system-reminder>"),
            text("<local-command-caveat>Caveat: ...</local-command-caveat>fix the login bug"),
        ),
        {"role": "system", "content": [text("tools were added")]},
    ]
    assert anthropic.typed_text(messages) == "fix the login bug"


def test_typed_text_keeps_several_typed_blocks():
    assert (
        anthropic.typed_text([user(text("first part"), text("second part"))]) == "first part\n\nsecond part"
    )
    assert anthropic.typed_text([{"role": "user", "content": "a plain string"}]) == "a plain string"


@pytest.mark.parametrize(
    "messages",
    [
        [user(text("hi")), {"role": "assistant", "content": [text("hello")]}],  # ends with the reply
        [user({"type": "tool_result", "tool_use_id": "t", "content": "x"}, text("and more"))],  # a tool turn
        [user(text("<system-reminder>only this</system-reminder>"))],  # nothing typed
        [user({"type": "image", "source": {"type": "base64", "data": "..."}})],  # no text at all
        [{"role": "system", "content": [text("x")]}],  # no user message
        [{"role": "user", "content": 3}],  # not a shape the API takes
    ],
)
def test_typed_text_is_none_when_nothing_new_was_typed(messages):
    assert anthropic.typed_text(messages) is None


def test_parse_reads_the_headers_in_any_case():
    raw = json.dumps({"model": "claude-opus-5-5", "messages": [user(text("hi"))], "stream": True}).encode()
    request = anthropic.parse(
        raw,
        {"X-Claude-Code-Session-Id": "s", "X-Claude-Code-Prompt-Id": "p", "X-Claude-Code-Compaction": "1"},
    )
    assert request is not None
    assert (request.session_id, request.prompt_id, request.compaction, request.stream) == (
        "s",
        "p",
        True,
        True,
    )
    assert request.typed == "hi" and not request.has_tools


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"not json",
        b"[1]",
        b'{"messages": []}',
        b'{"model": "m", "messages": []}',
        b'{"model": 1}',
        b"\xff",
    ],
)
def test_parse_gives_up_on_what_it_does_not_understand(raw):
    assert anthropic.parse(raw, {}) is None


def test_the_first_message_fingerprint_ignores_moved_cache_marks():
    plain = user(text("hi"))
    marked = user({"type": "text", "text": "hi", "cache_control": {"type": "ephemeral"}})
    assert anthropic.fingerprint(plain) == anthropic.fingerprint(marked)
    assert anthropic.fingerprint(plain) != anthropic.fingerprint(user(text("hello")))


def test_with_model_changes_only_the_model_and_its_effort():
    body = {"model": "claude-opus-5-5", "messages": [user(text("hi"))], "output_config": {"effort": "high"}}
    out = anthropic.with_model(body, "claude-haiku-5-5", "medium")
    assert out == {**body, "model": "claude-haiku-5-5", "output_config": {"effort": "medium"}}
    assert body["model"] == "claude-opus-5-5"  # the original is untouched
    # A request that set no effort gets none.
    assert "output_config" not in anthropic.with_model({"model": "m", "messages": []}, "x", "high")


def test_estimate_counts_text_and_images_not_base64():
    image = {"type": "image", "source": {"type": "base64", "data": "A" * 400_000}}
    body = {"messages": [user(text("x" * 4000), image)]}
    assert 1_000 + 1_600 <= anthropic.estimate_tokens(body) < 1_000 + 1_600 + 50
    assert anthropic.estimate_tokens(body, skip_last=True) == 0


def test_error_body_has_the_api_shape():
    assert json.loads(anthropic.error_body("api_error", "x")) == {
        "type": "error",
        "error": {"type": "api_error", "message": "x"},
    }


# ---------------------------------------------------------------------------------- the event stream

STREAM = (
    b"event: message_start\n"
    b'data: {"type":"message_start","message":{"model":"claude-opus-5-5","usage":'
    b'{"input_tokens":10,"cache_read_input_tokens":2000,"output_tokens":1}}}\n\n'
    b": a comment\n\n"
    b"event: ping\ndata: {}\n\n"
    b"event: message_delta\n"
    b'data: {"type":"message_delta","usage":{"output_tokens":42}}\n\n'
    b'event: message_stop\ndata: {"type":"message_stop"}\n\n'
)


@pytest.mark.parametrize("size", [1, 2, 7, 64, len(STREAM)])
def test_events_are_found_however_the_bytes_are_split(size):
    reader, usage, names = EventReader(), Usage(), []
    for i in range(0, len(STREAM), size):
        for event in reader.feed(STREAM[i : i + size]):
            names.append(event.name)
            usage.see(event)
    assert names == ["message_start", "ping", "message_delta", "message_stop"]
    assert usage.counts == {"input_tokens": 10, "cache_read_input_tokens": 2000, "output_tokens": 42}
    assert usage.model == "claude-opus-5-5" and usage.done


def test_events_with_crlf_lines_and_multiline_data():
    raw = b'event: error\r\ndata: {"type":\r\ndata: "error"}\r\n\r\n'
    (event,) = EventReader().feed(raw)
    assert event.name == "error" and event.data == '{"type":\n"error"}'


def test_an_oversized_event_is_skipped_and_reading_goes_on():
    reader = EventReader()
    assert reader.feed(b"data: " + b"x" * 1_100_000) == []
    events = reader.feed(b"still the big one\n\nevent: ping\ndata: {}\n\n")
    assert [e.name for e in events] == ["ping"]


def test_usage_from_a_whole_reply():
    usage = Usage()
    usage.see_reply({"type": "message", "model": "m", "usage": {"input_tokens": 3, "output_tokens": 4}})
    assert usage.counts == {"input_tokens": 3, "output_tokens": 4} and usage.done
    empty = Usage()
    empty.see_reply({"type": "error"})
    assert not empty


# ---------------------------------------------------------------------------------- fallback reasons


def err(kind: str, message: str = "") -> bytes:
    return json.dumps({"type": "error", "error": {"type": kind, "message": message}}).encode()


@pytest.mark.parametrize(
    ("status", "body", "reason"),
    [
        (404, err("not_found_error", "model: claude-fable-5-2"), "unavailable"),
        (403, err("permission_error"), "unavailable"),
        (404, b"<html>not found</html>", "unavailable"),
        (529, err("overloaded_error"), "busy"),
        (200, {"type": "error", "error": {"type": "overloaded_error"}}, "busy"),
        (503, err("overloaded_error"), "busy"),
        (429, err("rate_limit_error", "Number of requests has exceeded your rate limit"), "busy"),
        (429, err("rate_limit_error", "You have reached your specified API usage limits. Spend limit"), None),
        (400, err("invalid_request_error", "Your credit balance is too low"), None),
        (200, {"type": "error", "error": {"type": "rate_limit_error", "message": "billing"}}, None),
        (403, err("authentication_error"), None),  # a bad key is not a reason to try another model
        (400, err("invalid_request_error"), None),
        (500, err("api_error"), None),
        (401, err("authentication_error"), None),
    ],
)
def test_reason_for(status, body, reason):
    assert reason_for(status, body) == reason


def test_describe():
    assert describe("fable", "unavailable") == "fable unavailable"
    assert describe("fable", "busy") == "fable busy"


# ---------------------------------------------------------------------------------- headers


def test_target_parse():
    t = Target.parse("https://api.anthropic.com")
    assert (t.scheme, t.host, t.port, t.base, t.netloc) == (
        "https",
        "api.anthropic.com",
        443,
        "",
        "api.anthropic.com",
    )
    t = Target.parse("http://127.0.0.1:9000/gateway/")
    assert (t.port, t.base, t.netloc, str(t)) == (
        9000,
        "/gateway",
        "127.0.0.1:9000",
        "http://127.0.0.1:9000/gateway",
    )
    with pytest.raises(ValueError):
        Target.parse("api.anthropic.com")


def test_forward_headers_keep_the_sign_in_and_drop_the_hop_by_hop_ones():
    incoming = [
        ("Authorization", "Bearer secret"),
        ("x-api-key", "sk-secret"),
        ("Host", "127.0.0.1:4747"),
        ("Connection", "keep-alive, X-Private"),
        ("X-Private", "for this hop only"),
        ("Keep-Alive", "timeout=5"),
        ("Transfer-Encoding", "chunked"),
        ("Content-Length", "10"),
        ("Accept-Encoding", "gzip, br"),
        ("anthropic-beta", "claude-code-20250219"),
    ]
    out = forward_headers(incoming, Target.parse("https://api.anthropic.com"), identity=True)
    assert out == [
        ("Host", "api.anthropic.com"),
        ("Authorization", "Bearer secret"),
        ("x-api-key", "sk-secret"),
        ("anthropic-beta", "claude-code-20250219"),
        ("Accept-Encoding", "identity"),
    ]
    same = forward_headers(incoming, Target.parse("https://api.anthropic.com"), identity=False)
    assert ("Accept-Encoding", "gzip, br") in same


def test_reply_headers_drop_the_hop_by_hop_ones():
    out = reply_headers(
        [
            ("Content-Type", "text/event-stream"),
            ("Transfer-Encoding", "chunked"),
            ("Content-Length", "3"),
            ("Connection", "close"),
            ("request-id", "req_1"),
            ("anthropic-ratelimit-requests-remaining", "9"),
        ]
    )
    assert out == [
        ("Content-Type", "text/event-stream"),
        ("request-id", "req_1"),
        ("anthropic-ratelimit-requests-remaining", "9"),
    ]


# ---------------------------------------------------------------------------------- state


def test_control_file_round_trip_and_private(tmp_path):
    path = tmp_path / "state" / "proxy-control.json"
    write_control(path, Control(enabled=False, pin="opus"))
    assert read_control(path) == Control(enabled=False, pin="opus")
    if os.name == "posix":
        assert path.stat().st_mode & 0o777 == 0o600
        assert path.parent.stat().st_mode & 0o777 == 0o700


@pytest.mark.parametrize("content", ["", "{ broken", "[]", '{"enabled": "no", "pin": 3}'])
def test_a_damaged_control_file_means_on_and_unpinned(tmp_path, content):
    path = tmp_path / "c.json"
    path.write_text(content)
    assert read_control(path) == Control()
    assert read_control(tmp_path / "missing.json") == Control()


def test_control_watcher_reads_again_only_after_a_change(tmp_path):
    now = [0.0]
    path = tmp_path / "c.json"
    watcher = ControlWatcher(path, every=1.0, clock=lambda: now[0])
    assert watcher.get() == Control()
    write_control(path, Control(pin="haiku"))
    assert watcher.get() == Control()  # within the second: not looked at
    now[0] = 1.0
    assert watcher.get() == Control(pin="haiku")
    path.unlink()
    now[0] = 2.0
    assert watcher.get() == Control()  # deleted: back to the defaults


@pytest.mark.parametrize(
    ("route", "enabled", "line"),
    [
        (
            {"model": "opus", "level": "hard", "score": 0.712, "type": "debugging"},
            True,
            "imr · opus · hard 0.71 · debugging",
        ),
        (
            {
                "model": "opus",
                "level": "expert",
                "score": 0.95,
                "type": "architecture_planning",
                "fallback": "fable unavailable",
            },
            True,
            "imr · opus (fable unavailable) · expert 0.95 · architecture planning",
        ),
        (
            {"model": "haiku", "pinned": True, "level": None, "score": None, "type": None},
            True,
            "imr · haiku (pinned)",
        ),
        ({"model": "opus"}, False, "imr off"),
        (None, True, "imr · waiting for a prompt"),
    ],
)
def test_status_line(route, enabled, line):
    assert status_line(route, enabled=enabled) == line


def test_status_keeps_one_line_per_session_and_replaces_a_fallback_in_place(tmp_path):
    path = tmp_path / "status.json"
    status = Status(path, port=4747, upstream="https://api.anthropic.com", clock=lambda: 0.0)
    route = {"route_id": "r1", "model": "fable", "level": "expert", "score": 0.97, "type": "debugging"}
    status.decided("a", route)
    status.decided("a", {**route, "model": "opus", "fallback": "fable busy"})
    status.decided("b", {**route, "route_id": "r2"})
    data = read_status(path)
    assert data is not None
    assert [r["route_id"] for r in data["recent"]] == ["r1", "r2"]
    assert data["recent"][0]["model"] == "opus"
    assert data["sessions"]["a"]["line"].startswith("imr · opus (fable busy)")
    assert status.line("b") == "imr · fable · expert 0.97 · debugging"
    assert status.line("nobody") is None
    status.stopped()
    assert (read_status(path) or {}).get("running") is False


def test_a_status_file_that_cannot_be_written_does_not_stop_routing(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("")
    status = Status(blocker / "status.json", port=1, upstream="x")
    status.decided("a", {"model": "opus"})  # no exception
    assert status.line("a") == "imr · opus"


class _DeadConnection:
    """A kept connection the server closed while it sat in the pool."""

    sock = None

    def __init__(self):
        self.closed = False

    def putrequest(self, *args, **kwargs):
        pass

    def putheader(self, *args):
        pass

    def endheaders(self, *args):
        pass

    def getresponse(self):
        raise http.client.RemoteDisconnected("closed")

    def close(self):
        self.closed = True


def test_a_pool_of_connections_the_server_closed_still_gets_the_request_through():
    pool = Upstream(Target.parse("http://127.0.0.1:9"))
    dead = [_DeadConnection() for _ in range(4)]
    pool._idle.extend(dead)  # type: ignore[arg-type]
    fresh = _DeadConnection()
    fresh.getresponse = lambda: "reply"  # type: ignore[method-assign]
    pool._new = lambda: fresh  # type: ignore[method-assign]
    conn, reply = pool.request("POST", "/v1/messages", b"{}", [])
    assert conn is fresh and reply == "reply"
    assert all(d.closed for d in dead) and pool._idle == []


def test_a_lone_surrogate_is_written_back_as_the_same_json():
    body = json.loads('{"model":"m","messages":[{"role":"user","content":"cut \\ud83d"}]}')
    out = anthropic.encode(anthropic.with_model(body, "claude-haiku-5-5", "medium"))
    assert json.loads(out)["messages"][0]["content"] == "cut \ud83d"


def test_verbose_shows_imr_and_not_what_other_libraries_log():
    """`-v` says where each prompt went; it must not fill the log with every library's HTTP requests."""
    import logging

    from intelligent_model_router.proxy.__main__ import set_up_logging

    ours, theirs, root = (
        logging.getLogger("intelligent_model_router"),
        logging.getLogger("httpx"),
        logging.getLogger(),
    )
    saved = ours.level, theirs.level, root.level
    try:
        root.setLevel(logging.WARNING)
        set_up_logging(verbose=True)
        assert ours.isEnabledFor(logging.INFO)
        assert logging.getLogger("intelligent_model_router.proxy.server").isEnabledFor(logging.INFO)
        assert not theirs.isEnabledFor(logging.INFO)
        assert not logging.getLogger("huggingface_hub").isEnabledFor(logging.INFO)
        set_up_logging(verbose=False)
        assert not ours.isEnabledFor(logging.INFO) and ours.isEnabledFor(logging.WARNING)
    finally:
        ours.setLevel(saved[0]), theirs.setLevel(saved[1]), root.setLevel(saved[2])
