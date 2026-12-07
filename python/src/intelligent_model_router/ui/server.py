"""The settings page's web server, on this machine only.

Every address starts with a random token made when the page is opened (`/<token>/...`), so only the
browser `imr settings` opened can reach it; anything else gets 404. A Host that is not this machine (DNS
rebinding) is refused, and a change (any POST) must come from the page itself: same origin, JSON body.
The page loads nothing from anywhere else, and the replies say so (Content-Security-Policy).

    GET  /<token>/                 the page (index.html, app.css, app.js)
    GET  /<token>/api/state?scope=user|project
    POST /<token>/api/check        {"scope", "doc"}                 → problems, or changes and effects
    POST /<token>/api/try          {"scope", "doc", "prompt"}       → where the prompt goes
    POST /<token>/api/examples     {}                               → sample prompts with their scores
    POST /<token>/api/match        {"pattern"}                      → sample prompts a rule would find
    POST /<token>/api/save         {"scope", "doc", "base"}         → the new state (409 if changed outside)
    POST /<token>/api/quit         {}                               → stops the server
"""

from __future__ import annotations

import json
import secrets
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
from importlib import resources
from typing import Any
from urllib.parse import parse_qs, urlsplit

from intelligent_model_router.config import ConfigError
from intelligent_model_router.engine.source import ModelError
from intelligent_model_router.localserver import LocalServer
from intelligent_model_router.ui.app import Conflict, DraftError, Settings

MAX_BODY = 1024 * 1024
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")
STATIC = {
    "": ("index.html", "text/html; charset=utf-8"),
    "index.html": ("index.html", "text/html; charset=utf-8"),
    "app.css": ("app.css", "text/css; charset=utf-8"),
    "app.js": ("app.js", "text/javascript; charset=utf-8"),
}
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
        "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Cache-Control": "no-store",
}


class Server(LocalServer):
    def __init__(self, settings: Settings, port: int = 0, token: str | None = None):
        self.settings = settings
        self.token = token or secrets.token_urlsafe(24)
        self.stopped = threading.Event()
        super().__init__(("127.0.0.1", port), Handler)

    @property
    def port(self) -> int:
        return self.server_address[1]

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/{self.token}/"

    def stop_soon(self) -> None:
        """Stop serving after the current reply is sent (shutdown() waits for serve_forever to return)."""
        self.stopped.set()
        threading.Thread(target=self.shutdown, daemon=True).start()


class Handler(BaseHTTPRequestHandler):
    server: Server  # type: ignore[assignment]
    protocol_version = "HTTP/1.1"
    server_version = "imr-settings"
    sys_version = ""

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - quiet; prompts are never logged
        pass

    # ------------------------------------------------------------------------------- checks

    def _route(self) -> str | None:
        """The path after the token, or None after replying 403/404."""
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
        if host not in LOCAL_HOSTS:
            self._reply(HTTPStatus.FORBIDDEN, {"error": "this page is only served to this machine"})
            return None
        path = urlsplit(self.path).path
        prefix = f"/{self.server.token}/"
        if path == prefix[:-1]:
            self._redirect(prefix)
            return None
        if not path.startswith(prefix) or not secrets.compare_digest(path[: len(prefix)], prefix):
            self._reply(HTTPStatus.NOT_FOUND, {"error": "not found; open the page with `imr settings`"})
            return None
        return path[len(prefix) :]

    def _same_origin(self) -> bool:
        """A change must come from the page: its own origin, and JSON (which a plain form cannot send)."""
        origin = self.headers.get("Origin")
        host = self.headers.get("Host") or ""
        site = self.headers.get("Sec-Fetch-Site")
        content_type = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if origin is not None and origin != f"http://{host}":
            return False
        if site is not None and site not in ("same-origin", "none"):
            return False
        return content_type == "application/json"

    # ------------------------------------------------------------------------------- GET

    def do_GET(self) -> None:
        rest = self._route()
        if rest is None:
            return
        if rest in STATIC:
            name, content_type = STATIC[rest]
            raw = resources.files("intelligent_model_router").joinpath("ui", "static", name).read_bytes()
            self._send(HTTPStatus.OK, raw, content_type)
        elif rest == "api/state":
            scope = (parse_qs(urlsplit(self.path).query).get("scope") or ["user"])[0]
            self._call(lambda: self.server.settings.state(scope))
        else:
            self._reply(HTTPStatus.NOT_FOUND, {"error": "not found"})

    # ------------------------------------------------------------------------------- POST

    def do_POST(self) -> None:
        rest = self._route()
        if rest is None:
            return
        if not self._same_origin():
            self._reply(HTTPStatus.FORBIDDEN, {"error": "changes are only accepted from the settings page"})
            return
        body = self._body()
        if body is None:
            return
        s = self.server.settings
        actions = {
            "api/check": lambda: s.check(body.get("scope"), body.get("doc")),
            "api/try": lambda: s.try_prompt(body.get("scope"), body.get("doc"), body.get("prompt")),
            "api/examples": lambda: {"examples": s.examples()},
            "api/match": lambda: s.match(body.get("pattern")),
            "api/save": lambda: s.save(body.get("scope"), body.get("doc"), body.get("base")),
        }
        if rest == "api/quit":
            self._reply(HTTPStatus.OK, {"ok": True})
            self.server.stop_soon()
        elif rest in actions:
            self._call(actions[rest])
        else:
            self._reply(HTTPStatus.NOT_FOUND, {"error": "not found"})

    def _body(self) -> dict | None:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0 or length > MAX_BODY:
            self._reply(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "the request is too large"})
            return None
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            self._reply(HTTPStatus.BAD_REQUEST, {"error": "the request must be JSON"})
            return None
        if not isinstance(body, dict):
            self._reply(HTTPStatus.BAD_REQUEST, {"error": "the request must be a JSON object"})
            return None
        return body

    def _call(self, action) -> None:
        try:
            out = action()
        except Conflict as err:
            self._reply(HTTPStatus.CONFLICT, {"error": str(err), "conflict": True})
        except ConfigError as err:
            problems = {"error": "these settings have problems", "problems": err.problems}
            self._reply(HTTPStatus.UNPROCESSABLE_ENTITY, problems)
        except DraftError as err:
            self._reply(HTTPStatus.BAD_REQUEST, {"error": str(err)})
        except ModelError as err:
            self._reply(
                HTTPStatus.SERVICE_UNAVAILABLE,
                {"error": f"the model is not available: {err}", "hint": "run `imr download`, then reload"},
            )
        except Exception as err:  # noqa: BLE001 - one bad request must not stop the page
            self._reply(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": f"{type(err).__name__}: {err}"})
        else:
            self._reply(HTTPStatus.OK, out)

    # ------------------------------------------------------------------------------- replies

    def _reply(self, status: HTTPStatus, data: dict) -> None:
        self._send(status, json.dumps(data, ensure_ascii=False).encode(), "application/json")

    def _redirect(self, to: str) -> None:
        self.send_response(HTTPStatus.SEE_OTHER)
        self.send_header("Location", to)
        self.send_header("Content-Length", "0")
        for k, v in SECURITY_HEADERS.items():
            self.send_header(k, v)
        self.end_headers()

    def _send(self, status: HTTPStatus, raw: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        for k, v in SECURITY_HEADERS.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(raw)
