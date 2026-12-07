"""`imr serve`: the router over HTTP on this machine, for tools written in other languages.

    POST /route  {"prompt": "...", "context_tokens": 1200, "pin": null}   → a decision (as `imr route --json`)
    POST /score  {"prompt": "..."}                                       → a score (as `imr score --json`)
    GET  /health                                                         → {"ok": true, ...}

It listens on 127.0.0.1 only. A request with an Origin header (a web page) or a Host that is not this
machine (DNS rebinding) is refused, so no website you visit can use it.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
from typing import TYPE_CHECKING, Any

from intelligent_model_router.cli.base import PROXY, CliError, Ctx
from intelligent_model_router.localserver import LocalServer

if TYPE_CHECKING:
    from intelligent_model_router.router import Router

SERVICE = "imr-serve"
DEFAULT_PORT = 4748
MAX_BODY = 4 * 1024 * 1024
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser(
        "serve",
        help="the router over HTTP on 127.0.0.1, for other programs",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--port", type=int, default=None, help=f"the port on 127.0.0.1 (default {DEFAULT_PORT})")
    p.add_argument("--no-warm-up", action="store_true", help="load the model at the first request")
    p.set_defaults(run=serve)


class Server(LocalServer):
    def __init__(self, router: Router, port: int):
        self.router = router
        super().__init__(("127.0.0.1", port), Handler)

    @property
    def port(self) -> int:
        return self.server_address[1]


class Handler(BaseHTTPRequestHandler):
    server: Server  # type: ignore[assignment]
    protocol_version = "HTTP/1.1"
    server_version = "imr-serve"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - quiet; prompts are never logged
        pass

    def _refuse(self) -> bool:
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
        if host not in LOCAL_HOSTS or self.headers.get("Origin"):
            self._reply(HTTPStatus.FORBIDDEN, {"error": "only programs on this machine may use imr serve"})
            return True
        return False

    def do_GET(self) -> None:
        if self._refuse():
            return
        if self.path.split("?")[0] == "/health":
            router = self.server.router
            self._reply(
                HTTPStatus.OK,
                {"ok": True, "service": SERVICE, "pid": os.getpid(), "model_loaded": router.engine_loaded},
            )
        else:
            self._reply(HTTPStatus.NOT_FOUND, {"error": "use POST /route, POST /score or GET /health"})

    def do_POST(self) -> None:
        if self._refuse():
            return
        path = self.path.split("?")[0]
        if path not in ("/route", "/score"):
            self._reply(HTTPStatus.NOT_FOUND, {"error": "use POST /route, POST /score or GET /health"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0 or length > MAX_BODY:
            self._reply(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": f"the body must be under {MAX_BODY} bytes"}
            )
            return
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            self._reply(HTTPStatus.BAD_REQUEST, {"error": "the body must be JSON"})
            return
        prompt = body.get("prompt") if isinstance(body, dict) else None
        if not isinstance(prompt, str) or not prompt.strip():
            self._reply(HTTPStatus.BAD_REQUEST, {"error": "'prompt' must be a non-empty string"})
            return
        router = self.server.router
        try:
            if path == "/score":
                out = router.score(prompt).as_dict()
            else:
                tokens = body.get("context_tokens")
                pin = body.get("pin")
                if tokens is not None and (not isinstance(tokens, int) or tokens < 0):
                    self._reply(HTTPStatus.BAD_REQUEST, {"error": "'context_tokens' must be a whole number"})
                    return
                if pin is not None and not isinstance(pin, str):
                    self._reply(HTTPStatus.BAD_REQUEST, {"error": "'pin' must be a model name"})
                    return
                out = router.route(prompt, context_tokens=tokens, pin=pin).as_dict()
        except Exception as err:  # noqa: BLE001 - one bad request must not stop the server
            self._reply(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": f"{type(err).__name__}: {err}"})
            return
        self._reply(HTTPStatus.OK, out)

    def _reply(self, status: HTTPStatus, data: dict) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)


def build(router: Router, port: int) -> Server:
    try:
        return Server(router, port)
    except OSError as err:
        raise CliError(
            f"cannot listen on 127.0.0.1:{port}: {err.strerror or err}",
            PROXY,
            hint="choose another port with --port",
        ) from None


def serve(ctx: Ctx, args: argparse.Namespace) -> int:
    from intelligent_model_router.cli.scoring import ensure_model

    config = ctx.config()
    ensure_model(ctx, config)
    router = ctx.router(config=config, fail_open=True)
    server = build(router, args.port if args.port is not None else DEFAULT_PORT)
    if not args.no_warm_up:
        ctx.note(ctx.estyle.dim("Loading the model…"))
        router.warm_up()
    ctx.say(f"imr serve on http://127.0.0.1:{server.port}  (POST /route, POST /score; Ctrl+C to stop)")
    ctx.out.flush()
    previous = signal.signal(signal.SIGTERM, _stop)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        signal.signal(signal.SIGTERM, previous)
        server.server_close()
        router.unload()
    return 0


def _stop(*_: object) -> None:
    raise KeyboardInterrupt
