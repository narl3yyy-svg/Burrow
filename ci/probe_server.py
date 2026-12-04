#!/usr/bin/env python3
"""Tiny HTTP server for the Android tunnel tests. It only answers the app's
tunnel address (10.99.0.2): the emulator's own NAT can reach the runner's
addresses too, so an answer proves the request came through the tunnel.

  /ok          "burrow-ok"
  /ip          the client's address as the server sees it
  /bytes?n=N   N bytes of "x" (at most 16 MiB)
"""

import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse


TUNNEL_CLIENT = "10.99.0.2"


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def do_GET(self):
        if self.client_address[0] != TUNNEL_CLIENT:
            self.send_error(403, "not through the tunnel")
            return
        url = urlparse(self.path)
        if url.path == "/ok":
            body = b"burrow-ok"
        elif url.path == "/ip":
            body = self.client_address[0].encode()
        elif url.path == "/bytes":
            n = min(int(parse_qs(url.query).get("n", ["0"])[0]), 16 << 20)
            body = b"x" * n
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        pass


if __name__ == "__main__":
    host, port = sys.argv[1], int(sys.argv[2])
    ThreadingHTTPServer((host, port), Handler).serve_forever()
