"""The loopback stand-in for a Charter service that the charter_service tests share."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest


class _Stub:
    """A loopback server; ``answer`` maps (method, path) to (status, body), or to None for "never answer"."""

    def __init__(self) -> None:
        self.answer: dict[tuple[str, str], tuple[int, dict[str, object]] | None] = {}
        self.received: list[tuple[str, str]] = []
        self.release = threading.Event()
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def _handle(self) -> None:
                key = (self.command, self.path.split("?", 1)[0])
                stub.received.append(key)
                length = int(self.headers.get("Content-Length") or 0)
                if length:
                    self.rfile.read(length)
                reply = stub.answer.get(key, (404, {"title": "Not Found", "status": 404}))
                if reply is None:
                    stub.release.wait(5)
                    return
                status, body = reply
                data = json.dumps(body).encode()
                kind = "application/problem+json" if status >= 400 else "application/json"
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_PUT = do_POST = do_DELETE = _handle

            def log_message(self, *args: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.release.set()
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def stub() -> Iterator[_Stub]:
    server = _Stub()
    yield server
    server.close()
