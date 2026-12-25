import io
import json
import os
from pathlib import Path
from unittest import mock

import pytest

from leeroy_picker import score, serve


def request(ident, drafts, **over) -> bytes:
    return json.dumps({"id": ident, "op": "score", "channel": "whisper", "context": ["an invented line"], "drafts": drafts,
                       **over}).encode()


REQ_3 = request(7, ["draft one", "draft two", "draft three"])


class FakeScorer:
    version, sha256 = "picker-1", "ab" * 32

    def __init__(self):
        self.asked, self.broken = [], False

    def score(self, context, channel, drafts):
        self.asked.append((list(context), channel, list(drafts)))
        if self.broken and len(self.asked) > 1:
            raise RuntimeError("draft one")
        return [{"draft one": 0.1, "draft two": 0.9, "draft three": 0.5}.get(d, 0.0) for d in drafts]


@pytest.fixture
def fake_scorer(monkeypatch):
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "0")
    return FakeScorer()


def serve_lines(scorer, lines) -> list[dict]:
    out = io.BytesIO()
    with mock.patch.object(score, "Scorer", lambda model, threads: scorer):
        serve.main(Path("model"), lines=io.BytesIO(b"".join(line + b"\n" for line in lines)), out=out)
    return [json.loads(line) for line in out.getvalue().splitlines()]


def test_serve_answers_scores_in_order_and_refuses_bad_requests(fake_scorer):
    out = serve_lines(fake_scorer, [REQ_3, b'{"op":"chat"}'])
    assert out[0] == {"ready": True, "version": "picker-1", "sha256": "ab" * 32}
    assert out[1]["scores"] == [0.1, 0.9, 0.5] and out[1]["id"] == 7 and out[1]["ok"] is True and out[1]["ms"] >= 0
    assert out[2] == {"id": None, "ok": False, "error": "bad_request"}
    assert fake_scorer.asked[1] == (["an invented line"], "whisper", ["draft one", "draft two", "draft three"])


@pytest.mark.parametrize("line", [
    b"", b"{", b"\xff", b"[]", b"7", b"[" * 100_000, request(7, []), request(7, "draft one"), request(7, ["draft one", 3]),
    request(7, ["draft one"], context="draft one"), request(7, ["draft one"], context=[None]),
    request(7, ["draft one"], channel="gdm:7"), request(7, ["draft one"], channel=["whisper"]),
    request(7, ["draft one"], op="chat"), request("draft one", ["draft one"]), request(True, ["draft one"])])
def test_a_bad_request_is_answered_and_the_next_one_too(fake_scorer, line):
    _, bad, good = serve_lines(fake_scorer, [line, REQ_3])
    assert bad["ok"] is False and bad["error"] == "bad_request" and bad["id"] in (7, None) and set(bad) == {"id", "ok", "error"}
    assert good["scores"] == [0.1, 0.9, 0.5]


def test_a_request_that_cannot_be_scored_is_answered(fake_scorer, capfd):
    fake_scorer.broken = True
    _, first, second = serve_lines(fake_scorer, [REQ_3, REQ_3])
    assert first == second == {"id": 7, "ok": False, "error": "not_scored"}
    assert "draft" not in "".join(capfd.readouterr())


def test_serve_scores_a_line_before_it_says_it_is_ready(fake_scorer):
    """The first request would else wait for what a first run sets up."""
    assert len(serve_lines(fake_scorer, [])) == 1 and len(fake_scorer.asked) == 1


def test_serve_never_echoes_text(fake_scorer, capfd):
    out = serve_lines(fake_scorer, [REQ_3, request("draft one", ["draft one"]), b"draft one"])
    logged = capfd.readouterr()
    assert "draft one" not in "".join(logged) and "draft one" not in json.dumps(out) and logged.out == ""
    last = json.loads(logged.err.splitlines()[-1])
    assert last["requests"] == 3 and last["refused"] == 2 and all(type(v) in (int, float) for v in last.values())


def test_serve_hides_the_gpu(monkeypatch, fake_scorer):
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "0")
    serve_lines(fake_scorer, [])
    assert os.environ["CUDA_VISIBLE_DEVICES"] == ""
