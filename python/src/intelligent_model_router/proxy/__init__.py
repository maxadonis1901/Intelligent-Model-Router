"""The local proxy for Claude Code (Anthropic's Messages API), Codex and other tools that speak the
OpenAI API, and Antigravity and other tools that speak the Gemini API.

    python -m intelligent_model_router.proxy            # or `imr proxy`
    ANTHROPIC_BASE_URL=http://127.0.0.1:4747 claude
    OPENAI_BASE_URL=http://127.0.0.1:4747/openai/v1     # and the model `imr`
    AGY_LLM_GATEWAY_URL=http://127.0.0.1:4747           # and the model `imr`

In code, for tests or your own tools:

    from intelligent_model_router.proxy import start
    server = start(port=0)                      # any free port; returns once it is listening
    print(server.url)
    server.shutdown(); server.server_close()
"""

from __future__ import annotations

import errno
import logging
import threading
from collections.abc import Mapping
from pathlib import Path

from intelligent_model_router.config import ConfigError
from intelligent_model_router.proxy import gemini_routing
from intelligent_model_router.proxy.openai_routing import CHATGPT_UPSTREAM, DEFAULT_UPSTREAM
from intelligent_model_router.proxy.server import (
    CHATGPT_PREFIX,
    OPENAI_PREFIX,
    Handler,
    Plan,
    Proxy,
    ProxyServer,
)
from intelligent_model_router.proxy.state import (
    Control,
    ControlWatcher,
    Status,
    control_path,
    read_control,
    read_status,
    status_line,
    status_path,
    write_control,
)
from intelligent_model_router.router import Router

logger = logging.getLogger("intelligent_model_router")


class ProxyError(Exception):
    """The proxy cannot start; the message says why in plain words."""


def build(
    *,
    port: int | None = None,
    upstream: str | None = None,
    openai_upstream: str | None = None,
    chatgpt_upstream: str | None = None,
    gemini_upstream: str | None = None,
    router: Router | None = None,
    env: Mapping[str, str] | None = None,
    cwd: str | Path | None = None,
    status_file: Path | None | bool = True,
) -> ProxyServer:
    """The proxy server, bound and ready to `serve_forever()`; settings not given come from the config.

    `status_file` True writes the status file in the state folder, a path writes it there, and False or
    None keeps the status in memory only.
    """
    try:
        router = router if router is not None else Router(fail_open=True, env=env, cwd=cwd)
    except ConfigError as err:
        raise ProxyError(f"the settings have problems:\n{err}") from err
    settings = router.config["proxy"]
    listen: int = settings["port"] if port is None else port
    target: str = upstream or settings["upstream"]
    openai_target: str = openai_upstream or (settings.get("openai") or {}).get("upstream") or DEFAULT_UPSTREAM
    gemini_target: str = (
        gemini_upstream or (settings.get("gemini") or {}).get("upstream") or gemini_routing.DEFAULT_UPSTREAM
    )
    if status_file is True:
        path: Path | None = status_path(env)
    else:
        path = status_file or None
    status = Status(path, port=listen, upstream=target)
    try:
        proxy = Proxy(
            router,
            target,
            control=ControlWatcher(control_path(env)),
            status=status,
            remember_minutes=settings["remember_minutes"],
            idle_minutes=settings["idle_minutes"],
            env=env,
            cwd=cwd,
            openai_upstream=openai_target,
            chatgpt_upstream=chatgpt_upstream or CHATGPT_UPSTREAM,
            gemini_upstream=gemini_target,
        )
    except ValueError as err:
        raise ProxyError(str(err)) from err
    try:
        server = ProxyServer(proxy, listen)
    except OSError as err:
        proxy.close()
        if err.errno == errno.EADDRINUSE:
            raise ProxyError(
                f"port {listen} is already in use. Is the proxy already running? (`imr status`) "
                f"Or choose another port with IMR_PORT."
            ) from err
        raise ProxyError(f"cannot listen on 127.0.0.1:{listen}: {err.strerror or err}") from err
    status.note(port=server.port)
    status.note(profile=router.config.profile, model_loaded=router.engine_loaded)
    return server


def start(*, warm: bool = False, **kwargs) -> ProxyServer:
    """`build()` and serve in a background thread. Stop with `shutdown()` then `server_close()`."""
    server = build(**kwargs)
    if warm:
        warm_up(server)
    threading.Thread(target=server.serve_forever, name="imr-proxy", daemon=True).start()
    return server


def warm_up(server: ProxyServer) -> None:
    """Load the model in the background, so the first prompt does not wait for it. Failing is fine: the
    proxy then routes to the default model until the model can be loaded."""
    proxy = server.proxy

    def run() -> None:
        try:
            proxy.router.warm_up()
        except Exception as err:
            logger.warning("the model could not be loaded yet (%s); prompts go to the default model", err)
            if proxy.status is not None:
                proxy.status.note(model_problem=str(err))
            return
        if proxy.status is not None:
            proxy.status.note(model_loaded=True, model_problem=None)

    threading.Thread(target=run, name="imr-warm-up", daemon=True).start()


def openai_base_url(server_url: str) -> str:
    """What to set as OPENAI_BASE_URL for a tool to use the proxy at `server_url`."""
    return f"{server_url.rstrip('/')}{OPENAI_PREFIX}/v1"


def chatgpt_base_url(server_url: str) -> str:
    """The base URL for Codex signed in with ChatGPT."""
    return f"{server_url.rstrip('/')}{CHATGPT_PREFIX}/v1"


__all__ = [
    "Control",
    "ControlWatcher",
    "Handler",
    "Plan",
    "Proxy",
    "ProxyError",
    "ProxyServer",
    "Status",
    "build",
    "chatgpt_base_url",
    "control_path",
    "openai_base_url",
    "read_control",
    "read_status",
    "start",
    "status_line",
    "status_path",
    "warm_up",
    "write_control",
]
