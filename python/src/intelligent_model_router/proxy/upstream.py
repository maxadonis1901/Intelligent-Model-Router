"""Talking to the real API: kept-alive connections, and the headers that must not be passed along."""

from __future__ import annotations

import http.client
import ssl
import threading
from collections.abc import Iterable
from dataclasses import dataclass
from urllib.parse import urlsplit

CONNECT_TIMEOUT = 30.0
READ_TIMEOUT = 600.0  # Claude Code itself waits 600 s for a reply (x-stainless-timeout)
POOL_SIZE = 8

# Headers about one connection, not the request (RFC 9110 7.6.1), and those the proxy sets itself.
HOP_BY_HOP = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "proxy-connection",
        "te",
        "trailer",
        "transfer-encoding",
        "upgrade",
    }
)
_SET_HERE = frozenset({"host", "content-length"})
_STALE = (
    http.client.RemoteDisconnected,
    ConnectionResetError,
    BrokenPipeError,
    ConnectionAbortedError,
    ssl.SSLEOFError,
)


@dataclass(frozen=True)
class Target:
    """Where requests go on to: https://api.anthropic.com, or another address."""

    scheme: str
    host: str
    port: int
    base: str  # a path prefix, without the trailing slash ("" for none)

    @classmethod
    def parse(cls, url: str) -> Target:
        parts = urlsplit(url.strip())
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError(f"the upstream '{url}' is not an http:// or https:// address")
        port = parts.port or (443 if parts.scheme == "https" else 80)
        return cls(parts.scheme, parts.hostname, port, parts.path.rstrip("/"))

    @property
    def netloc(self) -> str:
        default = 443 if self.scheme == "https" else 80
        host = f"[{self.host}]" if ":" in self.host else self.host
        return host if self.port == default else f"{host}:{self.port}"

    def __str__(self) -> str:
        return f"{self.scheme}://{self.netloc}{self.base}"


def forward_headers(
    headers: Iterable[tuple[str, str]], target: Target, *, identity: bool
) -> list[tuple[str, str]]:
    """The request headers to send on: unchanged, less the hop-by-hop ones, with the upstream's host.

    `identity` asks for an uncompressed reply, so the proxy can read the stream it passes on.
    """
    named_in_connection = set()
    pairs = list(headers)
    for name, value in pairs:
        if name.lower() == "connection":
            named_in_connection |= {v.strip().lower() for v in value.split(",")}
    out = [("Host", target.netloc)]
    for name, value in pairs:
        low = name.lower()
        if low in HOP_BY_HOP or low in _SET_HERE or low in named_in_connection:
            continue
        if identity and low == "accept-encoding":
            continue
        out.append((name, value))
    if identity:
        out.append(("Accept-Encoding", "identity"))
    return out


def reply_headers(headers: Iterable[tuple[str, str]]) -> list[tuple[str, str]]:
    """The reply headers to pass back, less the hop-by-hop ones and the length (set by the proxy)."""
    pairs = list(headers)
    named = set()
    for name, value in pairs:
        if name.lower() == "connection":
            named |= {v.strip().lower() for v in value.split(",")}
    return [
        (n, v)
        for n, v in pairs
        if n.lower() not in HOP_BY_HOP and n.lower() not in _SET_HERE and n.lower() not in named
    ]


class Upstream:
    """A small pool of kept-alive connections to one target. Safe to use from several threads."""

    def __init__(self, target: Target, *, context: ssl.SSLContext | None = None, size: int = POOL_SIZE):
        self.target = target
        self._context = context
        self._size = size
        self._idle: list[http.client.HTTPConnection] = []
        self._lock = threading.Lock()

    def _new(self) -> http.client.HTTPConnection:
        t = self.target
        if t.scheme == "https":
            context = self._context or ssl.create_default_context()
            return http.client.HTTPSConnection(t.host, t.port, timeout=CONNECT_TIMEOUT, context=context)
        return http.client.HTTPConnection(t.host, t.port, timeout=CONNECT_TIMEOUT)

    def _take(self) -> tuple[http.client.HTTPConnection, bool]:
        with self._lock:
            if self._idle:
                return self._idle.pop(), True
        return self._new(), False

    def give_back(self, conn: http.client.HTTPConnection, response: http.client.HTTPResponse) -> None:
        """Keep `conn` for the next request if its reply was read to the end and it may stay open."""
        if response.isclosed() and not response.will_close and conn.sock is not None:
            with self._lock:
                if len(self._idle) < self._size:
                    self._idle.append(conn)
                    return
        conn.close()

    def request(
        self, method: str, path: str, body: bytes | None, headers: list[tuple[str, str]]
    ) -> tuple[http.client.HTTPConnection, http.client.HTTPResponse]:
        """Send one request; returns the connection (to give back or close) and the reply, unread.

        A kept connection the server has closed in the meantime is retried once on a new one; the other
        kept connections idled as long, so they are dropped too. Anything else (cannot connect, timed out)
        raises OSError or http.client.HTTPException.
        """
        full = f"{self.target.base}{path}"
        for attempt in (1, 2):
            conn, reused = self._take() if attempt == 1 else (self._new(), False)
            try:
                conn.putrequest(method, full, skip_host=True, skip_accept_encoding=True)
                for name, value in headers:
                    conn.putheader(name, value)
                if body is not None or method in ("POST", "PUT", "PATCH"):
                    conn.putheader("Content-Length", str(len(body or b"")))
                conn.endheaders(body or None)
                if conn.sock is not None:
                    conn.sock.settimeout(READ_TIMEOUT)
                return conn, conn.getresponse()
            except _STALE:
                conn.close()
                if not reused or attempt == 2:
                    raise
                self.close()
            except BaseException:
                conn.close()
                raise
        raise AssertionError("unreachable")

    def close(self) -> None:
        with self._lock:
            idle, self._idle = self._idle, []
        for conn in idle:
            conn.close()


__all__ = ["HOP_BY_HOP", "Target", "Upstream", "forward_headers", "reply_headers"]
