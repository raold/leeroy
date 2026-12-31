import json
import math
import re
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

DIGEST = "ab" * 32


def check_event(event: dict) -> dict:
    """The shapes a GPU run takes from a phase (the mind's gputrain/README.md); any other line ends the run.
    Numbers, digests and codes: nothing in them can hold a text."""
    rest = {k: v for k, v in event.items() if k != "type"}
    number = lambda v: type(v) in (int, float) and math.isfinite(v)
    match event["type"]:
        case "loaded" | "step" | "eval":
            assert all(map(number, rest.values())), event
        case "done":
            assert set(rest) == {"outputs", "metrics"} and all(map(number, rest["metrics"].values())), event
            assert all(re.fullmatch("[0-9a-f]{64}", v) for v in rest["outputs"].values()), event
            assert all(re.fullmatch(r"[A-Za-z0-9_.\-]{1,64}", k) for part in rest.values() for k in part), event
        case "error":
            assert set(rest) == {"code"} and re.fullmatch("[a-z0-9_]{1,40}", rest["code"]), event
        case other:
            raise AssertionError(f"a run knows no event {other}")
    return event


class Server:
    """An HTTP server on loopback; `answer(method, path, body)` gives (status, bytes)."""

    def __init__(self):
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _serve(self):
                size = int(self.headers.get("Content-Length") or 0)
                status, raw = outer.answer(self.command, self.path, self.rfile.read(size))
                self.send_response(status)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            do_GET = do_POST = _serve

            def log_message(self, *args):
                pass

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.http.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.http.server_port}"
        self.lock = threading.Lock()
        threading.Thread(target=self.http.serve_forever, args=(0.02,), daemon=True).start()

    def close(self):
        self.http.shutdown()
        self.http.server_close()


class FakeOllama(Server):
    """/api/tags and /api/chat as Ollama answers them, and as strict about a request's shape."""

    def __init__(self):
        super().__init__()
        self.model, self.digest = "live", DIGEST
        self.requests: list[dict] = []
        self.delay = lambda body: 0.0          # seconds before the answer
        self.broken = lambda body: False       # answers with a 500
        self.reply = lambda body: "Haha yeah, same here!"
        self.serving = self.most = 0           # requests at once, now and at most

    @property
    def context_ids_requested(self) -> list[str]:
        """The invented contexts carry their id in brackets in their last line."""
        return [r["messages"][-1]["content"].rpartition("(")[2].rstrip(")") for r in self.requests]

    def answer(self, method, path, raw):
        if (method, path) == ("GET", "/api/tags"):
            name = f"{self.model}:latest"
            return 200, json.dumps({"models": [{"name": name, "model": name, "digest": self.digest}]}).encode()
        if (method, path) != ("POST", "/api/chat"):
            return 404, b"{}"
        body = json.loads(raw)
        good = (set(body) <= {"model", "messages", "stream", "options", "think"} and body["model"] == self.model
                and body["stream"] is False and isinstance(body["options"], dict)
                and type(body.get("think", False)) is bool and body["messages"]
                and all(set(m) == {"role", "content"} and type(m["content"]) is str for m in body["messages"]))
        if not good:
            return 400, b"{}"
        with self.lock:
            self.requests.append(body)
            self.serving += 1
            self.most = max(self.most, self.serving)
        time.sleep(self.delay(body))
        with self.lock:
            self.serving -= 1
        if self.broken(body):
            return 500, b"{}"
        return 200, json.dumps({"message": {"role": "assistant", "content": self.reply(body)}}).encode()


class FakeFiles(Server):
    """Serves `files`, by their path."""

    def __init__(self):
        super().__init__()
        self.files: dict[str, bytes] = {}
        self.asked: list[str] = []

    def answer(self, method, path, raw):
        self.asked.append(path)
        return (200, self.files[path]) if path in self.files else (404, b"")


@pytest.fixture(autouse=True)
def only_the_fakes(monkeypatch):
    """No test reaches another machine, or the Ollama that may be running on this one."""
    connect = socket.socket.connect

    def guarded(self, address):
        assert address[0] == "127.0.0.1" and address[1] != 11434, "a test left its fakes"
        return connect(self, address)
    monkeypatch.setattr(socket.socket, "connect", guarded)


@pytest.fixture
def fake_ollama():
    server = FakeOllama()
    yield server
    server.close()


@pytest.fixture
def fake_http():
    server = FakeFiles()
    yield server
    server.close()


@pytest.fixture
def events():
    """An `emit` that keeps what it was given."""
    class Events(list):
        def emit(self, event):
            self.append(check_event(event))

        def warnings(self):
            return [k for e in self for k in e if k.startswith(("few", "many"))]
    seen = Events()
    return seen
