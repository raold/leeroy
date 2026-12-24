"""The installed reply picker, as the mind calls it: `make_scorer` gives a scorer, higher for more
human, for what turing/pickergate.py installed in picker-data/current.json. The baseline
(turing/pickerbase.py) runs in this process. An ONNX picker runs in the picker process
(`leeroy_picker serve`, its own venv, CPU only) behind a `PickClient`: JSON lines over its pipes, so
the mind needs no ONNX runtime. Texts go in masked and normalized (turing/pickertext.py).

Whatever is wrong with the process (missing, loading, slow, dead, talking nonsense), `score` gives
None and never raises: the caller goes on without a picker. A process that fails is started again
after a pause of BACKOFF_S, the longer the more often it failed since it last scored. The log holds
codes and seconds, never a text."""
import asyncio
import hashlib
import itertools
import json
import logging
import math
import os
import time
from contextlib import suppress
from pathlib import Path
from typing import Callable, Sequence

from leeroy_mind.logs import log
from leeroy_mind.selfies.job import ProcessTree, WorkerError
from leeroy_mind.turing import pickerbase

CURRENT = Path("picker-data") / "current.json"
REQUEST_S = 0.25                   # one request, its wait for the ones before it included
START_S = 60.0                     # until the process says its model is loaded
BACKOFF_S = (5.0, 30.0, 300.0)
LATE_MAX = 3                       # late answers in a row that end a process as hung
END_S = 5.0
MAX_LINE = 2 ** 16
_BROKEN = (OSError, WorkerError, EOFError, ValueError, KeyError, TypeError)


def digest(path: Path) -> str:
    """A file's sha256. A folder's is that of the listing of its files, each as "<sha256>  <its path in
    the folder, with />" and a newline, by path: a picker's tokenizer counts as its model does."""
    path = Path(path)
    if not path.is_dir():
        with open(path, "rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest()
    files = sorted((p.relative_to(path).as_posix(), p) for p in path.rglob("*") if p.is_file())
    return hashlib.sha256("".join(f"{digest(p)}  {name}\n" for name, p in files).encode()).hexdigest()


def installed(root: Path) -> dict | None:
    """What pickergate.install wrote below `root`, the folder the data dir is in; None when nothing is
    installed, ValueError when it cannot be read."""
    path = Path(root) / CURRENT
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        float(data["gate"]["cut"])
        if data["kind"] in ("onnx", "baseline") and all(
                isinstance(data[k], str) for k in ("version", "path", "sha256")):
            return data
    except (OSError, ValueError, KeyError, TypeError):
        pass
    raise ValueError("picker-data/current.json is unreadable")


def command(root: Path, model: Path) -> list[str]:
    venv = Path(root) / "picker" / ".venv"
    python = venv / "Scripts" / "python.exe" if os.name == "nt" else venv / "bin" / "python"
    return [str(python), "-m", "leeroy_picker", "serve", "--model", str(model)]


class BaselineScorer:
    kind = "baseline"

    def __init__(self, model: pickerbase.Baseline):
        self.model, self.version = model, model.version

    async def ready(self) -> bool:
        return True

    async def score(self, context: Sequence[str], channel: str, drafts: Sequence[str]) -> list[float] | None:
        return [pickerbase.score(self.model, context, channel, d) for d in drafts]

    async def close(self) -> None:
        pass


class PickClient:
    """One picker process, asked one request at a time. Its first line is {"ready": true, "version"};
    then {"id", "op": "score", "channel", "context", "drafts"} is answered by {"id", "ok": true,
    "scores"}."""
    kind = "onnx"

    def __init__(self, command: Sequence[str], *, version: str, timeout_s: float = REQUEST_S,
                 clock: Callable[[], float] = time.monotonic):
        self.version = version
        self._command, self._timeout, self._clock = command, timeout_s, clock
        self._tree: ProcessTree | None = None       # the process that has said it is ready
        self._coming: ProcessTree | None = None     # one still loading its model
        self._starting: asyncio.Task | None = None
        self._asking = asyncio.Lock()
        self._ids = itertools.count(1)
        self._failures = self._late = 0
        self._not_before = -math.inf
        self._closed = False

    async def ready(self) -> bool:
        """Whether the process is up. Starts it when it is not and its pause is over, and waits until
        its model is loaded: for a caller that has the time."""
        if await self._up():
            return True
        self._begin()
        return self._starting is not None and await asyncio.shield(self._starting)

    async def score(self, context: Sequence[str], channel: str, drafts: Sequence[str]) -> list[float] | None:
        """A score for each draft, or None. Never waits for a process to start."""
        if not await self._up():
            self._begin()
            return None
        rid = next(self._ids)
        try:
            async with asyncio.timeout(self._timeout), self._asking:
                got = await self._ask({"id": rid, "op": "score", "channel": channel, "context": list(context),
                                       "drafts": list(drafts)})
        except TimeoutError:
            self._late += 1
            if self._late >= LATE_MAX:
                await self._drop("hung")
            return None
        except _BROKEN:
            await self._drop("gone")
            return None
        self._late = 0
        scores = got.get("scores")
        if got.get("ok") is not True or not isinstance(scores, list) or len(scores) != len(drafts) or not all(
                type(x) in (int, float) and math.isfinite(x) for x in scores):
            return None
        self._failures = 0
        return [float(x) for x in scores]

    async def close(self) -> None:
        self._closed = True
        if self._coming:
            with suppress(OSError):
                self._coming.kill()
        if self._starting:
            await self._starting
        tree, self._tree = self._tree, None
        if tree:
            await _end(tree)

    async def _ask(self, request: dict) -> dict:
        if self._tree is None:  # it went while this request waited for its turn
            raise EOFError
        pipe = self._tree.process
        pipe.stdin.write(json.dumps(request).encode() + b"\n")
        await pipe.stdin.drain()
        while True:
            line = await pipe.stdout.readline()
            if not line:
                raise EOFError
            got = json.loads(line)
            if got["id"] == request["id"]:  # any other is the answer to a request that gave up on it
                return got

    async def _up(self) -> bool:
        if self._tree and self._tree.process.returncode is not None:
            await self._drop("gone")
        return self._tree is not None

    def _begin(self) -> None:
        if self._starting is None and not self._closed and self._clock() >= self._not_before:
            self._starting = asyncio.create_task(self._start())

    async def _start(self) -> bool:
        tree = None
        try:
            tree = await ProcessTree.spawn(self._command, env={**os.environ, "CUDA_VISIBLE_DEVICES": ""},
                                           limit=MAX_LINE)
            if self._closed:
                raise EOFError
            self._coming = tree
            async with asyncio.timeout(START_S):
                hello = json.loads(await tree.process.stdout.readline())
            if hello["ready"] is not True or hello["version"] != self.version:
                raise ValueError
        except _BROKEN:  # a TimeoutError is an OSError
            self._pause("start")
            if tree:
                await _end(tree)
            return False
        finally:
            self._starting = self._coming = None
        self._tree = tree
        return True

    async def _drop(self, reason: str) -> None:
        tree, self._tree = self._tree, None
        if tree:
            self._pause(reason)
            await _end(tree)

    def _pause(self, reason: str) -> None:
        pause = BACKOFF_S[min(self._failures, len(BACKOFF_S) - 1)]
        self._failures += 1
        self._late = 0
        self._not_before = self._clock() + pause
        if not self._closed:
            log("picker_client_down", level=logging.WARNING, reason=reason, retry_s=int(pause))


async def _end(tree: ProcessTree) -> None:
    loop = asyncio.get_running_loop()
    until = loop.time() + END_S
    try:
        with suppress(OSError):
            tree.kill()
            while tree.left() and loop.time() < until:
                await asyncio.sleep(0.02)
        with suppress(TimeoutError):  # its pipes close once it is gone
            await asyncio.wait_for(tree.process.wait(), max(0.1, until - loop.time()))
    finally:
        tree.close()


def make_scorer(root: Path, *, timeout_s: float = REQUEST_S) -> PickClient | BaselineScorer | None:
    """The installed picker, None when there is none, ValueError when its files are not the ones
    installed. It reads the whole model for that, so call it off the event loop."""
    current = installed(root)
    if current is None:
        return None
    path = Path(current["path"])
    try:
        whole = digest(path) == current["sha256"]
    except OSError:
        whole = False
    if not whole:
        raise ValueError("the installed picker's files are gone or have changed")
    if current["kind"] == "baseline":
        return BaselineScorer(pickerbase.load(path))
    return PickClient(command(root, path), version=current["version"], timeout_s=timeout_s)
