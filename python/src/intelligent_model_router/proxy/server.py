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

Other companies' tools use the same proxy, with the model `imr`: the OpenAI API under `/openai/v1`, and
under `/chatgpt/v1` for Codex signed in with ChatGPT (proxy/openai.py); the Gemini API on Google's own
paths, `/v1beta/...` (proxy/gemini.py).
"""

from __future__ import annotations

import contextlib
import http.client
import json
import logging
import os
import ssl
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any, cast
from urllib.parse import unquote, urlsplit

from intelligent_model_router import models
from intelligent_model_router.config import ConfigError, find_project_config, user_config_path
from intelligent_model_router.localserver import LocalServer
from intelligent_model_router.models import ModelInfo
from intelligent_model_router.proxy import anthropic, gemini, gemini_routing, openai
from intelligent_model_router.proxy.fallback import Reason, describe, reason_for
from intelligent_model_router.proxy.gemini_routing import GeminiRouting
from intelligent_model_router.proxy.openai_routing import (
    CHATGPT_UPSTREAM,
    DEFAULT_UPSTREAM,
    ChatGPTRouting,
    OpenAIRouting,
)
from intelligent_model_router.proxy.plan import (
    Conversation,
    Plan,
    Side,
    Unavailable,
    bounded_put,
    forget_idle,
)
from intelligent_model_router.proxy.routing import NoModels, ProviderRouting
from intelligent_model_router.proxy.state import Control, ControlWatcher, Status, control_path
from intelligent_model_router.proxy.stream import EventReader, Usage
from intelligent_model_router.proxy.upstream import Target, Upstream, forward_headers, reply_headers
from intelligent_model_router.router import Route, Router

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
OPENAI_PREFIX = "/openai"
CHATGPT_PREFIX = "/chatgpt"
SERVICE = "imr-proxy"

_Conversation = Conversation  # the name older code and tests use
_bounded_put = bounded_put


# ----------------------------------------------------------------------------------- what to do


@dataclass
class _Client:
    """One Claude Code session: which conversation is the main agent's, which are its subagents'."""

    tools: str | None = None
    owners: OrderedDict[str, tuple] = field(default_factory=OrderedDict)  # prompt id -> conversation
    subagents: OrderedDict[tuple, None] = field(default_factory=OrderedDict)
    compacted: tuple[str | None, tuple] | None = None  # (prompt id, conversation) of the last compaction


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
        openai_upstream: Target | str = DEFAULT_UPSTREAM,
        chatgpt_upstream: Target | str = CHATGPT_UPSTREAM,
        gemini_upstream: Target | str = gemini_routing.DEFAULT_UPSTREAM,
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
        self.clock = self._clock = clock
        self._lock = threading.Lock()
        self._conversations: OrderedDict[tuple, Conversation] = OrderedDict()
        self._clients: OrderedDict[str | None, _Client] = OrderedDict()
        self._skip = Unavailable(self.remember, clock)
        self._answered_ids: set[str] = set()  # model ids seen answering, checked once each
        self._last_prompt = clock()
        self._config_checked = clock()
        self._config_stamp = self._stamp_config()
        self.side = Side(
            upstream=self.upstream,
            target=self.target,
            reason_for=reason_for,
            event_reason=lambda event: reason_for(200, event.json()) if event.name == "error" else None,
            usage=Usage,
            next_model=self.next_model,
            mark=self.mark,
            try_listed=self.try_listed,
        )
        self.openai = OpenAIRouting(self, openai_upstream, ssl_context=ssl_context)
        self.chatgpt = ChatGPTRouting(self, chatgpt_upstream, ssl_context=ssl_context)
        self.gemini = GeminiRouting(self, gemini_upstream, ssl_context=ssl_context)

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
                bounded_put(client.owners, request.prompt_id, key)
        body = self._body_for(request, route.model)
        self._publish(conversation, route)
        return Plan("route", route.reason or "routed", route.model, body, conversation, route)

    def _follow(self, request: anthropic.Request, conversation: Conversation | None, why: str) -> Plan:
        model = conversation.session.model if conversation is not None else None
        if conversation is None or model is None:
            return Plan("pass", "not part of a routed conversation", model=self._name(request.model))
        model = self._usable(model)
        return Plan("follow", why, model, self._body_for(request, model), conversation, conversation.route)

    def _note_compaction(
        self, request: anthropic.Request, key: tuple, conversation: Conversation | None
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

    def _carried_over(self, request: anthropic.Request, key: tuple) -> Conversation | None:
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
                bounded_put(client.owners, request.prompt_id, key)
            return conversation

    def _is_subagent(self, request: anthropic.Request, key: tuple, conversation: Conversation | None) -> bool:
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
                bounded_put(client.subagents, key, None)
            return is_subagent

    def _new_conversation(self, key: tuple, request: anthropic.Request) -> Conversation:
        conversation = Conversation(self.router.session(), request.session_id, self._clock())
        with self._lock:
            self._conversations[key] = conversation
            while len(self._conversations) > MAX_CONVERSATIONS:
                self._conversations.popitem(last=False)
        return conversation

    def _forget_old(self) -> None:
        forget_idle(self._conversations, self._clock(), CONVERSATION_IDLE)

    def _body_for(self, request: anthropic.Request, model: str) -> dict | None:
        info = self.router.policy.table.get(model)
        if info.id == request.model or self._newer_asked(request.model, info):
            return None
        return anthropic.with_model(request.body, info.id, info.effort)

    @staticmethod
    def _newer_asked(asked: str, info: ModelInfo) -> bool:
        """Whether the tool asked for a newer version of the family routing chose (say, Claude Code asks
        for claude-opus-5-6 and the list has claude-opus-5-5): it is sent as asked, and learned once it
        answers (see `saw_answer`). Not when the id is one you set: yours is sent, as `imr models` says."""
        return info.known and not info.own_id and models.is_newer(asked, info.id)

    def _name(self, model: str) -> str:
        table = self.router.policy.table
        info = table.get(model)
        return info.name if info.known else (table.family(model) or info.name)

    def saw_answer(self, model_id: str) -> None:
        """A request for `model_id` was answered: remember it if it is a newer version of a family."""
        with self._lock:
            if model_id in self._answered_ids:
                return
            self._answered_ids.add(model_id)
        try:
            family = models.learn(model_id)  # where the model list is read from (see models.shipped)
        except OSError:
            logger.warning("could not save the newer model version %s", model_id, exc_info=True)
            return
        if family is not None:
            logger.info("%s now means %s, the newest version seen answering", family, model_id)
            self.router.use(self.router.config)

    # ------------------------------------------------------------------------------- availability

    def unavailable(self) -> set[str]:
        """Models the account could not use lately; tried again once `remember_minutes` have passed."""
        return self._skip.current()

    def mark(self, model: str, reason: Reason, sent_id: str | None = None) -> None:
        """Skip `model` for a while. Not when the id that failed is not the one routing sends for it (an
        older or newer version the tool asked for): that says nothing about the version routing uses."""
        name = self._name(model)
        if sent_id is not None and sent_id != self.router.policy.table.get(name).id:
            return
        if reason == "unavailable" and self._skip.add(name):
            self.note_status(unavailable=sorted(self.unavailable()))

    def try_listed(self, model: str, sent_id: str | None) -> bool:
        """`sent_id` was refused as not available: True when the version routing uses for `model` is
        worth trying instead. That is so when the tool asked for a version of its own (say a newer one
        this account does not have), and when the refused version was one learned on this computer
        (another account, or a preview that ended): that one is forgotten first, so the family means
        its listed version again."""
        info = self.router.policy.table.get(self._name(model))
        if not info.known:
            return False
        if sent_id is not None and sent_id != info.id:
            return True
        failed = info.id
        if info.listed_id is None:
            return False
        try:
            if models.forget(failed) is None:
                return False
        except OSError:
            logger.warning("could not forget the model version %s", failed, exc_info=True)
            return False
        with self._lock:
            self._answered_ids.discard(failed)
        logger.info("%s was refused here, so %s means %s again", failed, info.name, info.listed_id)
        self.router.use(self.router.config)
        return True

    def next_model(self, model: str, tried: list[str], reason: Reason | None = None) -> str | None:
        """The model to try after `model`, skipping what was tried and what is known to be unavailable."""
        skip = [*tried, *self.unavailable()]
        return self.router.policy.next_fallback(model, skip)

    def _usable(self, model: str) -> str:
        """`model`, or its fallback if it is known to be unavailable (no need to be refused again)."""
        if model in self.unavailable():
            return self.next_model(model, []) or model
        return model

    # ------------------------------------------------------------------------------- after the reply

    def answered(
        self, plan: Plan, model: str, usage: Any, fallback: str | None, *, api: str | None = None
    ) -> None:
        """Tell the conversation what the reply cost, so the cache maths knows what is cached.

        `api` names an API other than Claude's ("openai", "gemini"): its usage record says so, and
        `imr report` leaves it out of the cost estimate, which knows Claude's prices only.
        """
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
            if api:
                record["api"] = api
            log.add({**record, **usage.counts})
        if fallback and conversation is not None and route is not None:
            self._publish(conversation, route, model=model, fallback=fallback)

    def _publish(
        self,
        conversation: Conversation,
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

    # what the OpenAI side uses
    publish = _publish

    def prompted(self) -> None:
        """A prompt was routed: the model is in use (see `tick`)."""
        with self._lock:
            self._last_prompt = self._clock()

    def reload_if_changed(self) -> None:
        self._maybe_reload()

    def note_status(self, **values: Any) -> None:
        if self.status is not None:
            self.status.note(**values)

    # ------------------------------------------------------------------------------- upkeep

    def _config_files(self) -> list[Path]:
        files = [user_config_path(self._env)]
        explicit = self._env.get("IMR_PROJECT_CONFIG")
        project = Path(explicit) if explicit else find_project_config(self._cwd)
        if project is not None:
            files.append(project)
        # Your own profiles: the one in use may be edited (imr profile edit) while the proxy runs.
        from intelligent_model_router import profile_files

        with contextlib.suppress(OSError):
            files += sorted(profile_files.folder(self._env).glob("*" + profile_files.SUFFIX))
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
        for side in (self.openai, self.chatgpt, self.gemini):
            side.close()


# ----------------------------------------------------------------------------------- HTTP


class _Refused(Exception):
    """The request cannot be read; the proxy answers with an API-shaped error and closes the connection."""

    def __init__(self, status: int, kind: str, message: str):
        super().__init__(message)
        self.status, self.kind = status, kind


class _ClientGone(Exception):
    """Claude Code closed the connection (say, the person pressed Esc)."""


class Handler(BaseHTTPRequestHandler):
    _api = "anthropic"  # whose API the request speaks: "anthropic", "openai" or "gemini"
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
        prefix = next((p for p in (OPENAI_PREFIX, CHATGPT_PREFIX) if f"{path}/".startswith(f"{p}/")), None)
        self._api = "openai" if prefix else "gemini" if gemini.owns(path) else "anthropic"
        try:
            body = self._read_body()  # always read whole, so a kept-alive connection stays in step
            if path.startswith("/_imr/"):
                self._own()
            elif self.headers.get("Origin"):
                # Claude Code never sends one; a web page always does. Pages may not use your sign-in's
                # proxy, load the model or write to its status.
                raise _Refused(403, "permission_error", "the imr proxy does not take requests from web pages")
            elif prefix is not None:
                self._openai(proxy, proxy.openai if prefix == OPENAI_PREFIX else proxy.chatgpt, prefix, body)
            elif self._api == "gemini":
                self._gemini(proxy, path, body)
            elif body is not None and self.command == "POST" and path == MESSAGES_PATH:
                self._messages(proxy, body)
            else:
                self._pass(proxy.side, self.path, body)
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
            for side in ("openai", "chatgpt", "gemini"):
                health[f"{side}_upstream"] = str(getattr(proxy, side).target)
            # One proxy serves every session; it reads the project settings of the folder it started in.
            layers = proxy.router.config.layers
            health["project"] = next((x.source for x in layers if x.name == "project config"), None)
            self._json(200, health)
        elif path == "/_imr/status":
            control = proxy.control.get()
            data = proxy.status.snapshot() if proxy.status else {}
            data |= {
                "enabled": control.enabled,
                "pin": control.pin,
                "unavailable": sorted(proxy.unavailable()),
                "openai": proxy.openai.describe(),
                "chatgpt": proxy.chatgpt.describe(),
                "gemini": proxy.gemini.describe(),
            }
            data |= {"profile": proxy.router.config.profile, "model_loaded": proxy.router.engine_loaded}
            self._json(200, data)
        else:
            self._error(404, "not_found_error", f"the proxy has no page {path}")

    # ------------------------------------------------------------------------------- passing on

    def _pass(self, side: Side, path: str, body: bytes | None) -> None:
        """Send the request on and its reply back, both unchanged."""
        headers = self._headers_for(side, identity=False)
        try:
            conn, reply = side.upstream.request(self.command, path, body, headers)
        except (OSError, http.client.HTTPException) as err:
            self._unreachable(side.target, err)
            return
        self._relay(side.upstream, conn, reply, held=b"", reader=None, usage=None)

    def _headers_for(self, side: Side, *, identity: bool) -> list[tuple[str, str]]:
        return side.headers(forward_headers(self.headers.items(), side.target, identity=identity))

    def _messages(self, proxy: Proxy, raw: bytes) -> None:
        side = proxy.side
        control = proxy.control.get()
        try:
            request = anthropic.parse(raw, dict(self.headers.items())) if control.enabled else None
        except Exception:
            logger.warning("the request could not be read, so it goes on unchanged", exc_info=True)
            request = None
        if request is None:
            self._pass(side, self.path, raw)
            return
        try:
            plan = proxy.plan(request, control)
        except Exception:
            logger.warning("routing failed, so the request goes on unchanged", exc_info=True)
            self._pass(side, self.path, raw)
            return
        _log_plan(plan)
        try:
            body = raw if plan.body is None else anthropic.encode(plan.body)
        except (ValueError, UnicodeEncodeError):
            logger.warning("the routed request could not be written, so it goes on unchanged")
            self._pass(side, self.path, raw)
            return
        sent = (plan.body or request.body).get("model")
        self._send(
            side,
            self.path,
            body,
            plan.model or request.model,
            fall_back=not (plan.action == "shadow" or proxy.shadow),  # shadow changes nothing at all
            body_for=lambda model: self._body_for(proxy, request, model),
            show_model=plan.changes,
            answered=lambda model, usage, fallback: proxy.answered(plan, model, usage, fallback),
            # Shadow mode changes nothing, so it learns nothing either.
            succeeded=(lambda: proxy.saw_answer(sent))
            if isinstance(sent, str) and not proxy.shadow
            else None,
            sent_id=sent if isinstance(sent, str) else None,
        )

    @staticmethod
    def _body_for(proxy: Proxy, request: anthropic.Request, model: str) -> bytes | None:
        """The request for `model`, or None if it cannot be written (the reply in hand is passed back)."""
        try:
            info = proxy.router.policy.table.get(model)
            return anthropic.encode(anthropic.with_model(request.body, info.id, info.effort))
        except Exception:
            logger.warning("the request for %s could not be written, so there is no fallback", model)
            return None

    def _send(
        self,
        side: Side,
        path: str,
        body: bytes,
        model: str,
        *,
        fall_back: bool,
        body_for: Callable[[str], bytes | None],
        show_model: bool,
        answered: Callable[[str, Any, str | None], None],
        succeeded: Callable[[], None] | None = None,
        sent_id: str | None = None,
        path_for: Callable[[str], str | None] | None = None,
        reply_headers_for: Callable[[str, list[tuple[str, str]]], list[tuple[str, str]]] | None = None,
    ) -> None:
        """POST `body` for `model`; on "not available" or "overloaded" before anything was passed back, the
        next model in its fallback chain answers instead.

        `answered(model, usage, fallback)` is told the model that answered, its usage and what happened
        to the one asked for, before the reply's last event reaches the tool: a tool that sends its next
        request the moment a reply ends finds the conversation already knows what this one cost. It is
        not called if the upstream could not be reached (the tool was told). `succeeded()` is called when
        `body` itself, as first sent, was answered without an error. `path_for(model)` is the address for
        another model, where the address names it, and `reply_headers_for(model, headers)` what the tool
        is to see of the reply's headers."""
        headers = self._headers_for(side, identity=True)
        tried: list[str] = []
        fallback: str | None = None
        forgot = False
        while True:
            try:
                conn, reply = side.upstream.request("POST", path, body, headers)
            except (OSError, http.client.HTTPException) as err:
                self._unreachable(side.target, err)
                return
            try:
                reason, held, reader, usage = self._first_look(conn, reply, side)
            except (OSError, http.client.HTTPException, ValueError) as err:
                conn.close()  # nothing has been passed back yet, so the tool gets a clear error
                self._unreachable(side.target, err)
                return
            if reason == "unavailable" and fall_back and not forgot and side.try_listed(model, sent_id):
                retry = body_for(model)  # the version routing uses, which this account may have
                if retry is not None:
                    conn.close()
                    forgot, body, sent_id = True, retry, None
                    continue
            nxt = side.next_model(model, tried, reason) if reason and fall_back else None
            next_body = body_for(nxt) if reason and nxt else None
            if reason and nxt and next_body is not None:
                conn.close()
                side.mark(model, reason, sent_id)
                tried.append(model)
                fallback = describe(model, reason)
                logger.info("%s; %s answers instead", fallback, nxt)
                body, model, sent_id = next_body, nxt, None
                path = (path_for(nxt) if path_for is not None else None) or path
                continue
            if reason:
                side.mark(model, reason, sent_id)
            elif reply.status == 200 and not tried and not forgot and succeeded is not None:
                try:
                    succeeded()
                except Exception:  # noqa: BLE001 - learning a version never stops a reply
                    logger.warning("could not note the model that answered", exc_info=True)
            extra = [("x-imr-model", model)] if show_model else []
            back = reply.getheaders()
            if reply_headers_for is not None:
                back = reply_headers_for(model, back)
            answer = (model, usage, fallback)
            self._relay(
                side.upstream,
                conn,
                reply,
                held=held,
                reader=reader,
                usage=usage,
                headers=[*back, *extra],
                finish=lambda answer=answer: answered(*answer),
            )
            return

    def _first_look(
        self, conn: http.client.HTTPConnection, reply: http.client.HTTPResponse, side: Side
    ) -> tuple[Reason | None, bytes, EventReader | None, Any]:
        """Read just enough of the reply to know whether another model should answer instead.

        An error reply is read whole (it is small). A stream is read up to its first event; what was read
        is held and sent on first if the reply is passed back.
        """
        usage = side.usage()
        if reply.status != 200:
            held = reply.read(MAX_ERROR_BODY)
            return side.reason_for(reply.status, held), held, None, usage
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
                return side.event_reason(events[0]), held, reader, usage

    def _relay(
        self,
        upstream: Upstream,
        conn: http.client.HTTPConnection,
        reply: http.client.HTTPResponse,
        *,
        held: bytes,
        reader: EventReader | None,
        usage: Any,
        headers: list[tuple[str, str]] | None = None,
        finish: Callable[[], None] | None = None,
    ) -> bool:
        """Pass `reply` back, starting with the bytes already `held`. True if it was passed back whole.
        `headers` take the place of the reply's own.

        `finish` runs once, as soon as the reply's usage is known: before a whole reply is written, before
        the chunk that ends a stream, else when the upstream stops sending. Not if the tool went away.
        """
        pending = [finish] if finish is not None else []

        def done() -> None:
            while pending:
                try:
                    pending.pop()()
                except Exception:  # what a reply cost is bookkeeping; it never breaks the reply
                    logger.warning("could not record what the reply cost", exc_info=True)

        headers = reply_headers(reply.getheaders() if headers is None else headers)
        no_body = self.command == "HEAD" or reply.status in (204, 304) or 100 <= reply.status < 200
        length = reply.getheader("Content-Length")
        try:
            if no_body:
                self._start(
                    reply.status, reply.reason, headers, length=None if length is None else int(length)
                )
                reply.read()
                done()
                upstream.give_back(conn, reply)
                return True
            streaming = "text/event-stream" in (reply.getheader("Content-Type") or "")
            if not streaming or reply.status != 200:
                data = held + reply.read()
                if usage is not None and reply.status == 200:
                    usage.see_reply(_json(data))
                done()
                self._start(reply.status, reply.reason, headers, length=len(data))
                self._write(data)
                upstream.give_back(conn, reply)  # only now: a connection in the pool is not ours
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
                    if usage.done:
                        done()
                self._chunk(chunk)
            done()
            self._write(b"0\r\n\r\n")
            upstream.give_back(conn, reply)
            return True
        except _ClientGone:
            conn.close()
            raise
        except (OSError, http.client.HTTPException, ValueError):
            # The upstream broke off mid-reply. Nothing more can be said to the tool than closing the
            # connection; it sees an incomplete reply and retries as it would without the proxy.
            conn.close()
            self.close_connection = True
            done()
            return False

    # ------------------------------------------------------------------------------- other companies

    def _openai(self, proxy: Proxy, routing: OpenAIRouting, prefix: str, body: bytes | None) -> None:
        """`/openai/v1/...` and `/chatgpt/v1/...`: the OpenAI API, with the model `imr` routed."""
        split = urlsplit(self.path)
        rest = split.path[len(prefix) :]
        if rest == "/v1" or rest.startswith("/v1/"):
            rest = rest[len("/v1") :]
        rest = rest or "/"
        path = rest + (f"?{split.query}" if split.query else "")
        api = openai.PATHS.get(rest.rstrip("/"))
        if self.command == "POST" and api is not None and body:
            self._routed(
                proxy,
                routing,
                path,
                body,
                read=lambda: openai.parse(body, api, dict(self.headers.items())),
                reply_headers_for=routing.reply_headers,
            )
        elif self.command in ("GET", "HEAD") and rest.rstrip("/") == "/models":
            self._listed(routing, path, lambda data: openai.with_names(data, routing.names(), routing.ids()))
        elif self.command in ("GET", "HEAD") and (name := _model_named(rest)) in routing.names():
            self._json(200, {"id": name, "object": "model", "created": 0, "owned_by": openai.OWNER})
        else:
            self._pass(routing.side, path, body)

    def _gemini(self, proxy: Proxy, path: str, body: bytes | None) -> None:
        """`/v1beta/...`: the Gemini API, with the model `imr` routed. The address names the model."""
        routing = proxy.gemini
        call = gemini.call(self.path)
        if self.command == "POST" and gemini.is_metrics(path):
            self._json(200, {})
            return
        if call is None:
            if self.command in ("GET", "HEAD") and gemini.is_model_list(path):
                self._listed(routing, self.path, lambda data: gemini.with_alias(data, routing.ids()))
            else:
                self._pass(routing.side, self.path, body)
            return
        if call.model not in routing.names():
            self._pass(routing.side, routing.path(call, call.model), body)
            return
        try:
            default = routing.id_for(call.model)
        except NoModels as err:
            raise _Refused(400, "invalid_request_error", str(err)) from None
        if self.command == "POST" and call.method in gemini.GENERATE and body:
            self._routed(
                proxy,
                routing,
                routing.path(call, default),
                body,
                read=lambda: gemini.parse(body, call.model),
                path_for=lambda level: routing.path_for(call, level),
            )
        elif call.method is None and self.command in ("GET", "HEAD"):
            self._listed(routing, routing.path(call, default), gemini.as_alias)
        else:  # counting tokens, say: the default model's count stands for all of them
            sent = gemini.renamed(body, default) if body else body
            self._pass(routing.side, routing.path(call, default), sent)

    def _routed(
        self,
        proxy: Proxy,
        routing: ProviderRouting,
        path: str,
        raw: bytes,
        *,
        read: Callable[[], Any],
        path_for: Callable[[str], str | None] | None = None,
        reply_headers_for: Callable[..., list[tuple[str, str]]] | None = None,
    ) -> None:
        """Route one request on another company's side. `read()` gives the request, or None for one that
        goes on to `path` unchanged; `path_for(level)` is its address for a level's model."""
        try:
            request = read()
        except Exception:
            logger.warning("the request could not be read, so it goes on unchanged", exc_info=True)
            request = None
        if request is None:
            self._pass(routing.side, path, raw)
            return
        try:
            plan = routing.plan(request, proxy.control.get())
        except NoModels as err:
            raise _Refused(400, "invalid_request_error", str(err)) from None
        except Exception:
            logger.warning("routing failed", exc_info=True)
            plan = routing.fail_open(request)
        if plan.action == "pass":
            self._pass(routing.side, path, raw)
            return
        _log_plan(plan)
        try:
            body = raw if plan.body is None else routing.encode(plan.body)
        except (ValueError, UnicodeEncodeError):
            logger.warning("the routed request could not be written, so it goes on unchanged")
            self._pass(routing.side, path, raw)
            return
        model = plan.model or request.model
        self._send(
            routing.side,
            (path_for(model) if path_for is not None else None) or path,
            body,
            model,
            fall_back=not (plan.action == "shadow" or proxy.shadow),
            body_for=lambda model: routing.body_for(request, model),
            show_model=plan.changes,
            answered=lambda model, usage, fallback: routing.answered(plan, model, usage, fallback),
            path_for=path_for,
            reply_headers_for=None
            if reply_headers_for is None
            else lambda model, headers: reply_headers_for(request.model, model, headers),
        )

    def _listed(self, routing: ProviderRouting, path: str, change: Callable[[bytes], bytes | None]) -> None:
        """The upstream's list of models (or one entry of it) with `change` made to it: the names that
        only this proxy knows are added. A reply `change` cannot read is passed back as it came."""
        side = routing.side
        headers = self._headers_for(side, identity=True)
        try:
            conn, reply = side.upstream.request(self.command, path, None, headers)
        except (OSError, http.client.HTTPException) as err:
            self._unreachable(side.target, err)
            return
        is_json = "json" in (reply.getheader("Content-Type") or "")
        if self.command != "GET" or reply.status != 200 or not is_json:
            self._relay(side.upstream, conn, reply, held=b"", reader=None, usage=None)
            return
        try:
            data = reply.read()
        except (OSError, http.client.HTTPException) as err:
            conn.close()
            self._unreachable(side.target, err)
            return
        listed = change(data) or data
        self._start(200, reply.reason, reply_headers(reply.getheaders()), length=len(listed))
        self._write(listed)
        side.upstream.give_back(conn, reply)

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
        """An error from the proxy itself, in the shape of the API the tool speaks."""
        if self._api == "openai":
            body = openai.error_body(message, _OPENAI_KINDS.get(kind, kind))
        elif self._api == "gemini":
            body = gemini.error_body(status, message)
        else:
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

    def _unreachable(self, target: Target, err: BaseException) -> None:
        logger.warning("could not reach %s: %s", target, type(err).__name__)
        self._error(502, "api_error", f"the imr proxy could not reach {target} ({type(err).__name__})")


_OPENAI_KINDS = {"api_error": "server_error", "not_found_error": "invalid_request_error"}


def _log_plan(plan: Plan) -> None:
    if plan.action == "route":
        logger.info("a prompt goes to %s: %s", plan.model, plan.why)  # never the prompt itself
    elif plan.shadowed == "route":
        logger.info("%s", plan.why)


def _model_named(path: str) -> str | None:
    """The model id in `/models/{id}`, or None."""
    if not path.startswith("/models/"):
        return None
    return unquote(path[len("/models/") :]) or None


def _json(data: bytes) -> Any:
    try:
        return json.loads(data)
    except (ValueError, UnicodeDecodeError):
        return None


class _Stop(Exception):
    """Ends the serving loop."""


class ProxyServer(LocalServer):
    """The HTTP server, on 127.0.0.1 only. `serve_forever()` runs it; `shutdown()` stops it."""

    def __init__(self, proxy: Proxy, port: int, host: str = HOST):
        self.proxy = proxy
        self._ticker = threading.Event()
        self._stopping = False
        super().__init__((host, port), Handler)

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
        except _Stop:
            pass
        finally:
            self._ticker.set()

    def stop_soon(self) -> None:
        """End `serve_forever` within its poll interval. Made for a signal handler, which can run between
        any two steps of the main thread: an exception raised there is dropped when Python is in the
        middle of a clean-up callback, and starting a thread or taking a lock could hang. So it only
        leaves a note, read by the loop itself."""
        self._stopping = True

    def service_actions(self) -> None:
        super().service_actions()
        if self._stopping:
            raise _Stop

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
