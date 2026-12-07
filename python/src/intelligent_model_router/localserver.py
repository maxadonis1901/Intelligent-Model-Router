"""The HTTP server under the proxy, `imr serve` and the settings page: on this machine only, a port no
other program shares, and quick to start."""

from __future__ import annotations

import os
import socket
import socketserver
from http.server import ThreadingHTTPServer


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True
    # On Linux and macOS this only lets a restart reuse a port still closing down. On Windows it would
    # let a second server bind a port that is in use and quietly share it, so there the port is taken
    # exclusively instead and a second `imr proxy run` is told the port is busy.
    allow_reuse_address = os.name != "nt"

    def server_bind(self) -> None:
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        # HTTPServer.server_bind also looks up the host's full name (socket.getfqdn), a reverse-DNS
        # query that can take 30 s or more on a Mac. The name is only used in CGI variables.
        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name = str(host)
        self.server_port = port
