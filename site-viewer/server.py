#!/usr/bin/env python3
"""Small static server for the Safe Site Viewer.

It adds browser security headers that static hosts ignore for plain files:
no camera, microphone or location permission for the page itself.
"""

from __future__ import annotations

import functools
import http.server
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent


class SafeViewerHandler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self) -> None:
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=(), usb=(), bluetooth=()")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def log_message(self, format: str, *args: object) -> None:
        print("%s - %s" % (self.address_string(), format % args), flush=True)


def main() -> None:
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "3001"))
    handler = functools.partial(SafeViewerHandler, directory=str(ROOT))
    http.server.ThreadingHTTPServer.allow_reuse_address = True
    with http.server.ThreadingHTTPServer((host, port), handler) as server:
        print(f"Safe Site Viewer running at http://{host}:{port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
