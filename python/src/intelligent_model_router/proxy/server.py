"""The local proxy: Claude Code sends its requests here, each typed prompt goes to the model it needs.

    ANTHROPIC_BASE_URL=http://127.0.0.1:4747 claude

What happens to a request (docs/DECISIONS.md has the reasons):

1. **A prompt you typed** in a conversation is scored once and sent to the model the settings pick, kept
   sticky for the prompt cache by the conversation's `Session`.
2. **The rest of that task** (tool results, a compaction, Claude Code retrying) goes to the same model, so
   the task never changes model half way and its cache stays warm.
3. **Everything else** passes on unchanged: Claude Code's background calls (titles and the like, sent
   without tools), subagents (Claude Code picks their model), token counting, other paths, and every
   request while the proxy is switched off (`imr off`).

Only `model` and the matching `output_config.effort` are ever changed. The sign-in passes through as it
came and is never stored or logged. If anything in the proxy itself goes wrong, the request is sent on
unchanged (fail open). If the model answers "not available" or "overloaded" before anything has been
streamed, the next model in its fallback chain answers instead (Fable to Opus by default).
"""

from __future__ import annotations

import http.client
import json
import logging
import os
import socketserver
import ssl
import threading
import time
from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlsplit

from intelligent_model_router.config import ConfigError, find_project_config, user_config_path
from intelligent_model_router.proxy import anthropic
from intelligent_model_router.proxy.fallback import Reason, describe, reason_for
from intelligent_model_router.proxy.state import Control, ControlWatcher, Status, control_path
from intelligent_model_router.proxy.stream import EventReader, Usage
from intelligent_model_router.proxy.upstream import Target, Upstream, forward_headers, reply_headers
from intelligent_model_router.router import Route, Router
from intelligent_model_router.session import Session

logger = logging.getLogger("intelligent_model_router")

HOST = "127.0.0.1"
MAX_BODY = 100 * 1024 * 1024  # larger requests are refused; Claude Code's are far smaller
MAX_ERROR_BODY = 1024 * 1024
CHUNK = 64 * 1024
MAX_CONVERSATIONS = 256
MAX_CLIENTS = 256  # Claude Code sessions remembered (for telling subagents apart)
CONVERSATION_IDLE = 24 * 3600.0
CONFIG_CHECK_SECONDS = 2.0
MESSAGES_PATH = "/v1/messages"
SERVICE = "imr-proxy"


# ----------------------------------------------------------------------------------- what to do


@dataclass
class _Conversation:
    session: Session
    client: str | None
    seen: float
    route: Route | None = None
    last_typed: str | None = None  # the typed request last routed, to tell a retry from a new prompt


@dataclass
class _Client:
    """One Claude Code session: which conversation is the main agent's, which are its subagents'."""

    tools: str | None = None
    owners: OrderedDict[str, tuple] = field(default_factory=OrderedDict)  # prompt id -> conversation
    subagents: OrderedDict[tuple, None] = field(default_factory=OrderedDict)
    compacted: tuple[str | None, tuple] | None = None  # (prompt id, conversation) of the last compaction


@dataclass
class Plan:
    """What to send for one Messages request."""

    action: str  # "route" (a typed prompt), "follow" (the rest of its task), "pass" or "shadow"
    why: str
    model: str | None = None  # the short name the request goes to (the request's own when passed)
    body: dict | None = None  # the body to send; None sends the request's own bytes
    conversation: _Conversation | None = None
    route: Route | None = None
    asked: str | None = None  # the short name of the model Claude Code asked for
    shadowed: str | None = None  # in shadow mode, the action routing would have taken

    @property
    def changes(self) -> bool:
        """Whether this plan may change the request (routing, or a fallback after an error)."""
        return self.action in ("route", "follow")


def _bounded_put(store: OrderedDict, key: Any, value: Any, limit: int = 512) -> None:
    store.pop(key, None)
    store[key] = value
    while len(store) > limit:
        store.popitem(last=False)


class Proxy:
    """The routing side of the proxy, apart from HTTP. One per server; safe across threads."""

    def __init__(
        self,
        router: Router,
        upstream: Target | str,
        *,
        control: ControlWatcher | None = None,
        status: Status | None = None,
        remember_minutes: float = 60.0,
        idle_minutes: float = 15.0,
        env: Mapping[str, str] | None = None,
        cwd: str | Path | None = None,
        clock=time.monotonic,
        ssl_context: ssl.SSLContext | None = None,
    ):
        self.router = router
        self.target = upstream if isinstance(upstream, Target) else Target.parse(upstream)
        self.upstream = Upstream(self.target, context=ssl_context)
        self.control = control or ControlWatcher(control_path(env))
        self.status = status
        self.remember = remember_minutes * 60.0
        self.idle = idle_minutes * 60.0
        self._env = os.environ if env is None else env
        self._cwd = cwd
        self._clock = clock
        self._lock = threading.Lock()
        self._conversations: OrderedDict[tuple, _Conversation] = OrderedDict()
        self._clients: OrderedDict[str | None, _Client] = OrderedDict()
        self._unavailable: dict[str, float] = {}  # short name -> until (clock)
        self._last_prompt = clock()
        self._config_checked = clock()
        self._config_stamp = self._stamp_config()

    # ------------------------------------------------------------------------------- planning

    @property
    def shadow(self) -> bool:
        """Shadow mode: decide as usual, but send every request on unchanged (`imr report` shows the rest)."""
        return self.router.config.get("mode") == "shadow"

    def plan(self, request: anthropic.Request, control: Control) -> Plan:
        """Decide what to send for one Messages request. May raise; the caller then fails open."""
        plan = self._plan(request, control)
        plan.asked = self._name(request.model)
        if self.shadow and plan.action != "pass":
            # The conversation still keeps the model routing would use, so the decisions logged are the
            # ones the proxy would make; only the request goes on as it came.
            return Plan(
                "shadow",
                f"shadow mode, would send to {plan.model}: {plan.why}",
                model=plan.asked,
                conversation=plan.conversation,
                route=plan.route,
                asked=plan.asked,
                shadowed=plan.action,
            )
        return plan

    def _plan(self, request: anthropic.Request, control: Control) -> Plan:
        key = (request.session_id, request.first)
        with self._lock:
            self._forget_old()
            conversation = self._conversations.get(key)
            if conversation is not None:
                conversation.seen = self._clock()
                self._conversations.move_to_end(key)

        if request.compaction:
            self._note_compaction(request, key, conversation)
            return self._follow(request, conversation, "a compaction keeps the conversation's model")
        if not request.has_tools:
            return Plan("pass", "a background call (no tools)", model=self._name(request.model))
        if conversation is None:
            conversation = self._carried_over(request, key)
            if conversation is not None:
                return self._follow(request, conversation, "the task goes on after a compaction")
        if request.typed is None:
            return self._follow(request, conversation, "the rest of a task keeps its model")
        if self._is_subagent(request, key, conversation):
            return Plan("pass", "a subagent: Claude Code picks its model", model=self._name(request.model))

        typed = anthropic.fingerprint([len(request.body["messages"]), request.body["messages"][-1]])
        if conversation is not None and conversation.last_typed == typed:
            return self._follow(request, conversation, "Claude Code sent the same prompt again")

        self._maybe_reload()
        if conversation is None:
            conversation = self._new_conversation(key, request)
        session = conversation.session
        if control.pin:
            session.pin(control.pin)
        else:
            session.unpin()
        known = session.context_tokens if session.prompts else 0
        size = None if known else anthropic.estimate_tokens(request.body, skip_last=True)
        route = session.route(request.typed, context_tokens=size, unavailable=self.unavailable())
        with self._lock:
            conversation.route = route
            conversation.last_typed = typed
            self._last_prompt = self._clock()
            client = self._client(request.session_id)
            client.tools = request.tools
            if request.prompt_id:
                _bounded_put(client.owners, request.prompt_id, key)
        body = self._body_for(request, route.model)
        self._publish(conversation, route)
        return Plan("route", route.reason or "routed", route.model, body, conversation, route)

    def _follow(self, request: anthropic.Request, conversation: _Conversation | None, why: str) -> Plan:
        model = conversation.session.model if conversation is not None else None
        if conversation is None or model is None:
            return Plan("pass", "not part of a routed conversation", model=self._name(request.model))
        model = self._usable(model)
        return Plan("follow", why, model, self._body_for(request, model), conversation, conversation.route)

    def _note_compaction(
        self, request: anthropic.Request, key: tuple, conversation: _Conversation | None
    ) -> None:
        """Remember a compaction: Claude Code goes on in a new conversation that starts with the summary."""
        if conversation is None or conversation.session.model is None:
            return
        with self._lock:
            self._client(request.session_id).compacted = (request.prompt_id, key)

    def _client(self, session_id: str | None) -> _Client:
        """The Claude Code session's record, made if new; the least recently used are forgotten. Under
        `_lock`."""
        client = self._clients.pop(session_id, None) or _Client()
        self._clients[session_id] = client
        while len(self._clients) > MAX_CLIENTS:
            self._clients.popitem(last=False)
        return client

    def _carried_over(self, request: anthropic.Request, key: tuple) -> _Conversation | None:
        """The conversation a new one continues after a compaction, now kept under the new one's key.

        After a compaction Claude Code sends the rest of the task as a new conversation, starting with
        the summary, under the same prompt id and with the same tools. It keeps the task's model and is
        not scored. A subagent shares the prompt id but has its own tools, so it is not a carry-over.
        """
        with self._lock:
            client = self._clients.get(request.session_id)
            if client is None or client.compacted is None:
                return None
            prompt_id, old_key = client.compacted
            if request.prompt_id != prompt_id or request.tools != client.tools:
                return None
            client.compacted = None
            conversation = self._conversations.pop(old_key, None)
            if conversation is None:
                return None
            self._conversations[key] = conversation
            if request.typed is not None:
                conversation.last_typed = anthropic.fingerprint(
                    [len(request.body["messages"]), request.body["messages"][-1]]
                )
            if request.prompt_id:
                _bounded_put(client.owners, request.prompt_id, key)
            return conversation

    def _is_subagent(
        self, request: anthropic.Request, key: tuple, conversation: _Conversation | None
    ) -> bool:
        """Whether a typed request comes from a subagent rather than the person.

        A subagent's conversation starts with the task the main agent wrote for it, under the prompt id
        of the person's prompt that started it. So, with prompt ids: a new conversation whose prompt id
        belongs to another conversation. (A new prompt id is a prompt the person typed, even if the tools
        changed, say after adding an MCP server and `/clear`.) Without prompt ids (`claude -p`), the
        subagent is told apart by its tools, which differ from the main agent's.
        """
        with self._lock:
            client = self._clients.get(request.session_id)
            if client is None:
                return False
            if key in client.subagents:
                return True
            if request.prompt_id:
                owner = client.owners.get(request.prompt_id)
                is_subagent = owner is not None and owner != key
            else:
                is_subagent = (
                    conversation is None and client.tools is not None and request.tools != client.tools
                )
            if is_subagent:
                _bounded_put(client.subagents, key, None)
            return is_subagent

    def _new_conversation(self, key: tuple, request: anthropic.Request) -> _Conversation:
        conversation = _Conversation(self.router.session(), request.session_id, self._clock())
        with self._lock:
            self._conversations[key] = conversation
            while len(self._conversations) > MAX_CONVERSATIONS:
                self._conversations.popitem(last=False)
        return conversation

    def _forget_old(self) -> None:
        now = self._clock()
        while self._conversations:
            oldest = next(iter(self._conversations.values()))
            if now - oldest.seen < CONVERSATION_IDLE:
                break
            self._conversations.popitem(last=False)

    def _body_for(self, request: anthropic.Request, model: str) -> dict | None:
        info = self.router.policy.table.get(model)
        if info.id == request.model:
            return None
        return anthropic.with_model(request.body, info.id, info.effort)

    def _name(self, model: str) -> str:
        return self.router.policy.table.get(model).name

    # ------------------------------------------------------------------------------- availability

    def unavailable(self) -> set[str]:
        """Models the account could not use lately; tried again once `remember_minutes` have passed."""
        now = self._clock()
        with self._lock:
            for name in [n for n, until in self._unavailable.items() if until <= now]:
                del self._unavailable[name]
            return set(self._unavailable)

    def mark(self, model: str, reason: Reason) -> None:
        if reason == "unavailable" and self.remember > 0:
            with self._lock:
                self._unavailable[self._name(model)] = self._clock() + self.remember
            if self.status is not None:
                self.status.note(unavailable=sorted(self.unavailable()))

    def next_model(self, model: str, tried: list[str]) -> str | None:
        """The model to try after `model`, skipping what was tried and what is known to be unavailable."""
        skip = [*tried, *self.unavailable()]
        return self.router.policy.next_fallback(model, skip)

    def _usable(self, model: str) -> str:
        """`model`, or its fallback if it is known to be unavailable (no need to be refused again)."""
        if model in self.unavailable():
            return self.next_model(model, []) or model
        return model

    # ------------------------------------------------------------------------------- after the reply

    def answered(self, plan: Plan, model: str, usage: Usage, fallback: str | None) -> None:
        """Tell the conversation what the reply cost, so the cache maths knows what is cached."""
        conversation = plan.conversation
        shadow = plan.action == "shadow"
        if conversation is not None and usage:
            # In shadow mode the reply came from Claude Code's own model; the conversation keeps the one
            # routing would use, so its later decisions stay the ones the proxy would make.
            conversation.session.observe(usage.counts, model=None if shadow else model)
        log = self.router.log
        route = plan.route
        if log is not None and route is not None and usage:
            record = {"v": 1, "kind": "usage", "decision": route.id, "model": model, "asked": plan.asked}
            if shadow:
                record["shadow"] = True
            log.add({**record, **usage.counts})
        if fallback and conversation is not None and route is not None:
            self._publish(conversation, route, model=model, fallback=fallback)

    def _publish(
        self,
        conversation: _Conversation,
        route: Route,
        *,
        model: str | None = None,
        fallback: str | None = None,
    ) -> None:
        if self.status is None:
            return
        summary = {
            "route_id": route.id,
            "model": model or route.model,
            "level": route.level,
            "score": route.score,
            "type": route.type,
            "pinned": route.pinned,
            "followup": route.followup,
            "kept": route.kept,
            "decided_by": route.decided_by,
            "reason": route.reason,
            "fallback": fallback or (f"{route.fell_back_from} unavailable" if route.fell_back_from else None),
        }
        if self.shadow:
            summary["shadow"] = True
        self.status.decided(conversation.client, summary)

    # ------------------------------------------------------------------------------- upkeep

    def _config_files(self) -> list[Path]:
        files = [user_config_path(self._env)]
        explicit = self._env.get("IMR_PROJECT_CONFIG")
        project = Path(explicit) if explicit else find_project_config(self._cwd)
        if project is not None:
            files.append(project)
        return files

    def _stamp_config(self) -> tuple:
        stamp = []
        for path in self._config_files():
            try:
                st = path.stat()
                stamp.append((str(path), st.st_mtime_ns, st.st_size))
            except OSError:
                stamp.append((str(path), None, None))
        return tuple(stamp)

    def _maybe_reload(self) -> None:
        """Read the settings again if a settings file changed. Bad settings keep the old ones."""
        now = self._clock()
        if now - self._config_checked < CONFIG_CHECK_SECONDS:
            return
        self._config_checked = now
        stamp = self._stamp_config()
        if stamp == self._config_stamp:
            return
        self._config_stamp = stamp
        try:
            changed = self.router.reload()
        except ConfigError as err:
            logger.warning("the changed settings have problems, so the old ones stay in use: %s", err)
            if self.status is not None:
                self.status.note(settings_problem=str(err))
            return
        if self.status is not None:
            self.status.note(settings_problem=None, profile=self.router.config.profile)
        if changed:
            logger.info("settings reloaded (profile %s)", self.router.config.profile)

    def tick(self) -> None:
        """Free the model's memory after `idle_minutes` without a typed prompt."""
        if self.idle <= 0 or not self.router.engine_loaded:
            return
        if self._clock() - self._last_prompt >= self.idle:
            self.router.unload()
            logger.info("the model was unloaded after %.0f idle minutes", self.idle / 60)
            if self.status is not None:
                self.status.note(model_loaded=False)

    def close(self) -> None:
        self.upstream.close()


# ----------------------------------------------------------------------------------- HTTP


class _Refused(Exception):
    """The request cannot be read; the proxy answers with an API-shaped error and closes the connection."""

    def __init__(self, status: int, kind: str, message: str):
        super().__init__(message)
        self.status, self.kind = status, kind


class _ClientGone(Exception):
    """Claude Code closed the connection (say, the person pressed Esc)."""


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "imr-proxy"

    def do_POST(self) -> None:
        self._handle()

    do_GET = do_HEAD = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = do_POST

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - the stdlib's name
        pass  # the default prints each request to stderr; requests are not logged

    # ------------------------------------------------------------------------------- entry

    @property
    def proxy(self) -> Proxy:
        return cast("ProxyServer", self.server).proxy

    def _handle(self) -> None:
        proxy = self.proxy
        path = urlsplit(self.path).path
        try:
            body = self._read_body()  # always read whole, so a kept-alive connection stays in step
            if path.startswith("/_imr/"):
                self._own()
            elif self.headers.get("Origin"):
                # Claude Code never sends one; a web page always does. Pages may not use your sign-in's
                # proxy, load the model or write to its status.
                raise _Refused(403, "permission_error", "the imr proxy does not take requests from web pages")
            elif body is not None and self.command == "POST" and path == MESSAGES_PATH:
                self._messages(proxy, body)
            else:
                self._pass(proxy, body)
        except _Refused as refused:
            try:
                self._error(refused.status, refused.kind, str(refused))
            except _ClientGone:
                self.close_connection = True
        except _ClientGone:
            self.close_connection = True

    def _read_body(self) -> bytes | None:
        """The request body; None for a request that has none (a GET or HEAD without a length)."""
        if self.headers.get("Transfer-Encoding", "").lower() == "chunked":
            return self._read_chunked()
        length = self.headers.get("Content-Length")
        if length is None:
            return b"" if self.command in ("POST", "PUT", "PATCH") else None
        try:
            size = int(length)
        except ValueError:
            raise _Refused(
                400, "invalid_request_error", "the Content-Length header is not a number"
            ) from None
        if size < 0:
            raise _Refused(400, "invalid_request_error", "the Content-Length header is negative")
        if size > MAX_BODY:
            raise _Refused(413, "request_too_large", "the request is larger than the proxy accepts (100 MB)")
        return self._read_exactly(size)

    def _read_exactly(self, size: int) -> bytes:
        data = self.rfile.read(size)
        if len(data) < size:
            raise _ClientGone  # the client stopped part way; a cut request is never sent on
        return data

    def _read_chunked(self) -> bytes:
        parts, total = [], 0
        while True:
            line = self.rfile.readline(1024)
            try:
                size = int(line.split(b";")[0].strip(), 16)
            except ValueError:
                raise _Refused(
                    400, "invalid_request_error", "the request's chunked body is malformed"
                ) from None
            if size == 0:
                while self.rfile.readline(1024) not in (b"\r\n", b"\n", b""):
                    pass
                return b"".join(parts)
            total += size
            if size < 0 or total > MAX_BODY:
                raise _Refused(
                    413, "request_too_large", "the request is larger than the proxy accepts (100 MB)"
                )
            parts.append(self._read_exactly(size))
            self.rfile.readline(1024)

    # ------------------------------------------------------------------------------- the proxy's own

    def _own(self) -> None:
        """`/_imr/status` and `/_imr/health`, for the command line. Only from this machine, never a page."""
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
        if host not in ("127.0.0.1", "localhost", "::1") or self.headers.get("Origin"):
            self._error(403, "permission_error", "the proxy's own pages are for the command line only")
            return
        path = urlsplit(self.path).path
        proxy = self.proxy
        if path == "/_imr/health":
            # `service` and `pid` let `imr` tell its own proxy from another program on the port.
            health = {"ok": True, "service": SERVICE, "pid": os.getpid(), "upstream": str(proxy.target)}
            self._json(200, health)
        elif path == "/_imr/status":
            control = proxy.control.get()
            data = proxy.status.snapshot() if proxy.status else {}
            data |= {
                "enabled": control.enabled,
                "pin": control.pin,
                "unavailable": sorted(proxy.unavailable()),
            }
            data |= {"profile": proxy.router.config.profile, "model_loaded": proxy.router.engine_loaded}
            self._json(200, data)
        else:
            self._error(404, "not_found_error", f"the proxy has no page {path}")

    # ------------------------------------------------------------------------------- passing on

    def _pass(self, proxy: Proxy, body: bytes | None) -> None:
        """Send the request on and its reply back, both unchanged."""
        headers = forward_headers(self.headers.items(), proxy.target, identity=False)
        try:
            conn, reply = proxy.upstream.request(self.command, self.path, body, headers)
        except (OSError, http.client.HTTPException) as err:
            self._unreachable(proxy, err)
            return
        self._relay(proxy, conn, reply, held=b"", reader=None, usage=None)

    def _messages(self, proxy: Proxy, raw: bytes) -> None:
        control = proxy.control.get()
        try:
            request = anthropic.parse(raw, dict(self.headers.items())) if control.enabled else None
        except Exception:
            logger.warning("the request could not be read, so it goes on unchanged", exc_info=True)
            request = None
        if request is None:
            self._pass(proxy, raw)
            return
        try:
            plan = proxy.plan(request, control)
        except Exception:
            logger.warning("routing failed, so the request goes on unchanged", exc_info=True)
            self._pass(proxy, raw)
            return
        if plan.action == "route":
            logger.info("a prompt goes to %s: %s", plan.model, plan.why)  # never the prompt itself
        elif plan.shadowed == "route":
            logger.info("%s", plan.why)
        try:
            body = raw if plan.body is None else anthropic.encode(plan.body)
        except (ValueError, UnicodeEncodeError):
            logger.warning("the routed request could not be written, so it goes on unchanged")
            self._pass(proxy, raw)
            return

        headers = forward_headers(self.headers.items(), proxy.target, identity=True)
        model = plan.model or request.model
        shadow = plan.action == "shadow" or proxy.shadow  # changes nothing, not even a fallback
        tried: list[str] = []
        fallback: str | None = None
        while True:
            try:
                conn, reply = proxy.upstream.request("POST", self.path, body, headers)
            except (OSError, http.client.HTTPException) as err:
                self._unreachable(proxy, err)
                return
            try:
                reason, held, reader, usage = self._first_look(conn, reply)
            except (OSError, http.client.HTTPException, ValueError) as err:
                conn.close()  # nothing has been sent to Claude Code yet, so it gets a clear error
                self._unreachable(proxy, err)
                return
            nxt = proxy.next_model(model, tried) if reason and not shadow else None
            next_body = self._body_for(proxy, request, nxt) if reason and nxt else None
            if reason and nxt and next_body is not None:
                conn.close()
                proxy.mark(model, reason)
                tried.append(model)
                fallback = describe(model, reason)
                logger.info("%s; %s answers instead", fallback, nxt)
                body, model = next_body, nxt
                continue
            if reason:
                proxy.mark(model, reason)
            extra = [("x-imr-model", model)] if plan.changes else []
            self._relay(proxy, conn, reply, held=held, reader=reader, usage=usage, extra=extra)
            proxy.answered(plan, model, usage, fallback)
            return

    @staticmethod
    def _body_for(proxy: Proxy, request: anthropic.Request, model: str) -> bytes | None:
        """The request for `model`, or None if it cannot be written (the reply in hand is passed back)."""
        try:
            info = proxy.router.policy.table.get(model)
            return anthropic.encode(anthropic.with_model(request.body, info.id, info.effort))
        except Exception:
            logger.warning("the request for %s could not be written, so there is no fallback", model)
            return None

    def _first_look(
        self, conn: http.client.HTTPConnection, reply: http.client.HTTPResponse
    ) -> tuple[Reason | None, bytes, EventReader | None, Usage]:
        """Read just enough of the reply to know whether another model should answer instead.

        An error reply is read whole (it is small). A stream is read up to its first event; what was read
        is held and sent on first if the reply is passed back.
        """
        usage = Usage()
        if reply.status != 200:
            held = reply.read(MAX_ERROR_BODY)
            return reason_for(reply.status, held), held, None, usage
        if "text/event-stream" not in (reply.getheader("Content-Type") or ""):
            return None, b"", None, usage
        reader, held = EventReader(), b""
        while True:
            chunk = reply.read1(CHUNK)
            if not chunk:
                return None, held, reader, usage
            held += chunk
            events = reader.feed(chunk)
            if events:
                for event in events:
                    usage.see(event)
                first = events[0]
                reason = reason_for(200, first.json()) if first.name == "error" else None
                return reason, held, reader, usage

    def _relay(
        self,
        proxy: Proxy,
        conn: http.client.HTTPConnection,
        reply: http.client.HTTPResponse,
        *,
        held: bytes,
        reader: EventReader | None,
        usage: Usage | None,
        extra: list[tuple[str, str]] | None = None,
    ) -> bool:
        """Pass `reply` back, starting with the bytes already `held`. True if it was passed back whole."""
        headers = reply_headers(reply.getheaders()) + (extra or [])
        no_body = self.command == "HEAD" or reply.status in (204, 304) or 100 <= reply.status < 200
        length = reply.getheader("Content-Length")
        try:
            if no_body:
                self._start(
                    reply.status, reply.reason, headers, length=None if length is None else int(length)
                )
                reply.read()
                proxy.upstream.give_back(conn, reply)
                return True
            streaming = "text/event-stream" in (reply.getheader("Content-Type") or "")
            if not streaming or reply.status != 200:
                data = held + reply.read()
                if usage is not None and reply.status == 200:
                    usage.see_reply(_json(data))
                self._start(reply.status, reply.reason, headers, length=len(data))
                self._write(data)
                proxy.upstream.give_back(conn, reply)  # only now: a connection in the pool is not ours
                return True
            self._start(reply.status, reply.reason, headers, length=None)
            if held:
                self._chunk(held)
            while True:
                chunk = reply.read1(CHUNK)
                if not chunk:
                    break
                if reader is not None and usage is not None:
                    for event in reader.feed(chunk):
                        usage.see(event)
                self._chunk(chunk)
            self._write(b"0\r\n\r\n")
            proxy.upstream.give_back(conn, reply)
            return True
        except _ClientGone:
            conn.close()
            raise
        except (OSError, http.client.HTTPException, ValueError):
            # The upstream broke off mid-reply. Nothing more can be said to Claude Code than closing the
            # connection; it sees an incomplete reply and retries as it would without the proxy.
            conn.close()
            self.close_connection = True
            return False

    # ------------------------------------------------------------------------------- writing

    def _start(self, status: int, reason: str, headers: list[tuple[str, str]], *, length: int | None) -> None:
        try:
            self.send_response_only(status, reason)
            for name, value in headers:
                self.send_header(name, value)
            if length is None:
                if self.command != "HEAD" and status not in (204, 304):
                    self.send_header("Transfer-Encoding", "chunked")
            else:
                self.send_header("Content-Length", str(length))
            self.end_headers()
        except OSError as err:
            raise _ClientGone from err

    def _chunk(self, data: bytes) -> None:
        self._write(b"%x\r\n%s\r\n" % (len(data), data))

    def _write(self, data: bytes) -> None:
        try:
            self.wfile.write(data)
            self.wfile.flush()
        except OSError as err:
            raise _ClientGone from err

    def _json(self, status: int, data: Any) -> None:
        body = json.dumps(data, ensure_ascii=False).encode()
        self._start(
            status,
            http.client.responses.get(status, ""),
            [("Content-Type", "application/json")],
            length=len(body),
        )
        if self.command != "HEAD":
            self._write(body)

    def _error(self, status: int, kind: str, message: str) -> None:
        body = anthropic.error_body(kind, message)
        self._start(
            status,
            http.client.responses.get(status, ""),
            [("Content-Type", "application/json")],
            length=len(body),
        )
        self.close_connection = True
        if self.command != "HEAD":
            self._write(body)

    def _unreachable(self, proxy: Proxy, err: BaseException) -> None:
        logger.warning("could not reach %s: %s", proxy.target, type(err).__name__)
        self._error(502, "api_error", f"the imr proxy could not reach {proxy.target} ({type(err).__name__})")


def _json(data: bytes) -> Any:
    try:
        return json.loads(data)
    except (ValueError, UnicodeDecodeError):
        return None


class ProxyServer(ThreadingHTTPServer):
    """The HTTP server, on 127.0.0.1 only. `serve_forever()` runs it; `shutdown()` stops it."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, proxy: Proxy, port: int, host: str = HOST):
        self.proxy = proxy
        self._ticker = threading.Event()
        super().__init__((host, port), Handler)

    def server_bind(self) -> None:
        # HTTPServer.server_bind looks up the host's full name (socket.getfqdn), a reverse-DNS query that
        # can take 30 s or more on a Mac. The name is only used in CGI variables, so it is skipped.
        socketserver.TCPServer.server_bind(self)
        self.server_name = HOST
        self.server_port = self.server_address[1]

    @property
    def port(self) -> int:
        return self.server_address[1]

    @property
    def url(self) -> str:
        return f"http://{HOST}:{self.port}"

    def serve_forever(self, poll_interval: float = 0.5) -> None:
        threading.Thread(target=self._tick, name="imr-idle", daemon=True).start()
        try:
            super().serve_forever(poll_interval)
        finally:
            self._ticker.set()

    def _tick(self) -> None:
        while not self._ticker.wait(30.0):
            try:
                self.proxy.tick()
            except Exception:
                logger.warning("the idle check failed", exc_info=True)

    def server_close(self) -> None:
        super().server_close()
        self._ticker.set()
        self.proxy.close()
        if self.proxy.status is not None:
            self.proxy.status.stopped()


__all__ = ["Handler", "Plan", "Proxy", "ProxyServer"]
