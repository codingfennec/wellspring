"""Adapter outbound-fetch tests: success path and enforced timeout."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from backend.adapters import AdapterError, AdapterTimeout, fetch_json


class _Handler(BaseHTTPRequestHandler):
    delay = 0.0
    payload = {"ok": True}

    def do_GET(self):  # noqa: N802
        if self.path == "/slow":
            import time

            time.sleep(self.delay)
        body = json.dumps(self.payload).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):  # silence test server logging
        pass


@pytest.fixture()
def server():
    httpd = HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


def test_fetch_json_returns_payload(server):
    assert fetch_json(f"{server}/data") == {"ok": True}


def test_fetch_json_enforces_explicit_timeout(server):
    _Handler.delay = 1.0
    try:
        with pytest.raises(AdapterTimeout):
            fetch_json(f"{server}/slow", timeout=0.2)
    finally:
        _Handler.delay = 0.0


def test_fetch_json_wraps_connection_errors():
    with pytest.raises(AdapterError):
        fetch_json("http://127.0.0.1:1/unreachable", timeout=1.0)