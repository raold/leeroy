"""The live model, asked over loopback. No proxy setting is read and no other machine is ever asked: a
bench prompt is private chat."""
import http.client
import json
import re
import urllib.parse

from .files import Refused

URL = "http://127.0.0.1:11434"


class OllamaError(Exception):
    """A request without a usable answer; `code` says which kind, never what was asked."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class Ollama:
    def __init__(self, url: str = URL, *, timeout: float = 120.0):
        at = urllib.parse.urlsplit(url)
        if at.scheme != "http" or at.hostname not in ("127.0.0.1", "localhost", "::1"):
            raise Refused("ollama_not_local")
        self._at, self._timeout = (at.hostname, at.port or 11434), timeout

    def _ask(self, method: str, path: str, body: dict | None = None) -> dict:
        conn = http.client.HTTPConnection(*self._at, timeout=self._timeout)
        try:
            conn.request(method, path, None if body is None else json.dumps(body).encode(),
                         {} if body is None else {"Content-Type": "application/json"})
            reply = conn.getresponse()
            raw = reply.read()
        except TimeoutError:
            raise OllamaError("timeout") from None
        except (OSError, http.client.HTTPException):
            raise OllamaError("no_answer") from None
        finally:
            conn.close()
        if reply.status != 200:
            raise OllamaError(f"http_{reply.status}")
        try:
            data = json.loads(raw)
        except ValueError:
            data = None
        if not isinstance(data, dict):
            raise OllamaError("bad_answer")
        return data

    def digest(self, model: str) -> str:
        """The digest of the weights behind the tag, from /api/tags."""
        for entry in self._ask("GET", "/api/tags").get("models", ()):
            if entry.get("name") in (model, f"{model}:latest"):
                digest = str(entry.get("digest")).removeprefix("sha256:")
                if not re.fullmatch("[0-9a-f]{64}", digest):    # it becomes a folder's name
                    raise OllamaError("bad_answer")
                return digest
        raise Refused("no_such_model")

    def chat(self, model: str, messages: list[dict], *, options: dict, think: bool | None) -> str:
        """One reply. `think` None leaves it to the model."""
        body = {"model": model, "messages": messages, "stream": False, "options": options}
        if think is not None:
            body["think"] = think
        message = self._ask("POST", "/api/chat", body).get("message")
        if not isinstance(message, dict) or not isinstance(message.get("content"), str):
            raise OllamaError("bad_answer")
        return message["content"]
