"""The process the mind starts and asks (its talk/pickclient.py): one JSON object per line on stdin and
stdout, on the CPU.

    -> (nothing)                                          <- {"ready": true, "version", "sha256"}
    -> {"id", "op": "score", "channel", "context", "drafts"}  <- {"id", "ok": true, "scores": [...], "ms"}
    -> anything else                                      <- {"id", "ok": false, "error": "bad_request"}

It ends when stdin does. Texts come masked and normalized. An answer holds no text: an id that is not a
number is answered as null. On stderr it counts, in numbers."""
import json
import os
import sys
import time
from collections.abc import Iterable
from pathlib import Path
from typing import BinaryIO

from . import score
from .text import CHANNEL_TAGS

COUNT_EVERY = 100


def _request(line: bytes) -> tuple[int | None, tuple | None]:
    """A request's id, and what to score; None for what is no request."""
    try:
        got = json.loads(line)
    except (ValueError, RecursionError):
        return None, None
    if not isinstance(got, dict):
        return None, None
    ident = got.get("id") if type(got.get("id")) is int else None
    context, channel, drafts = got.get("context"), got.get("channel"), got.get("drafts")
    texts = lambda x: isinstance(x, list) and all(type(t) is str for t in x)
    good = (ident is not None and got.get("op") == "score" and type(channel) is str and channel in CHANNEL_TAGS
            and texts(context) and texts(drafts) and drafts)
    return ident, (context, channel, drafts) if good else None


def main(model: Path, threads: int = 2, *, lines: Iterable[bytes] | None = None, out: BinaryIO | None = None) -> None:
    os.environ["CUDA_VISIBLE_DEVICES"] = ""
    lines, out = sys.stdin.buffer if lines is None else lines, out or sys.__stdout__.buffer

    def say(**answer) -> None:
        out.write(json.dumps(answer).encode() + b"\n")
        out.flush()

    def count(**numbers) -> None:
        print(json.dumps(numbers), file=sys.stderr, flush=True)
    since = lambda began: round((time.perf_counter() - began) * 1000, 1)
    began, requests, refused, failed, longest = time.perf_counter(), 0, 0, 0, 0.0
    scorer = score.Scorer(model, threads=threads)
    context, channel, reply = score.WARM_UP
    scorer.score(context, channel, [reply])     # the first run sets things up: not in a request's time
    count(threads=threads, loaded_ms=since(began))
    say(ready=True, version=scorer.version, sha256=scorer.sha256)
    for line in lines:
        began, requests = time.perf_counter(), requests + 1
        ident, asked = _request(line)
        if asked is None:
            refused += 1
            say(id=ident, ok=False, error="bad_request")
            continue
        try:
            scores = scorer.score(*asked)
        except Exception:   # its message may quote the line
            failed += 1
            say(id=ident, ok=False, error="not_scored")
            continue
        took = since(began)
        say(id=ident, ok=True, scores=scores, ms=took)
        longest = max(longest, took)
        if requests % COUNT_EVERY == 0:
            count(requests=requests, refused=refused, failed=failed, longest_ms=longest)
    count(requests=requests, refused=refused, failed=failed, longest_ms=longest)
