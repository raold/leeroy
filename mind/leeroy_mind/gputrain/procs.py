"""A GPU run's phase processes and the Ollama control a phase needs. Stdlib only.

A phase is one child process (its own tree, on Windows a kill-on-close job: selfies.job.ProcessTree)
whose stdout is a stream of JSON event lines, one per line. `parse_event` accepts only the shapes below,
and every other value is refused: numbers and hex digests, never free text, so nothing a trainer prints
can reach a log or a message. A line that fails to parse is reported once as `error` / `bad_event` and
ends the stream; the caller kills the phase. A `loaded`, `step` or `eval` line carrying NaN or an
infinity (a diverged loss), or a `done` metric that is one, is reported the same way with the code
`nan_loss`. Reasons in EventError and
every log line are codes, never the line itself.

    loaded, step, eval   every value but `type` a finite number
    checkpoint           step (int), path (str)
    done                 outputs {name: 64 lowercase hex}, metrics {name: number}
    error                code, matching ^[a-z0-9_]{1,40}$

A trainer's stderr is never kept: it is read through a pipe and only counted (`<phase>.stderr.json` in the run
dir: bytes, lines, sha256 and the exit code), since a warning or traceback can carry a prompt, a persona line or
a training example. PhaseProc.left() counts the processes of the tree that have not exited (0 once a kill has
finished; from handles to each, not the job's own count). suspend() / resume() freeze and thaw the whole tree: on
Windows each process in its job, elsewhere its process group (SIGSTOP / SIGCONT, as its kill uses SIGKILL). Ollama
control (`Ollama`) stops and starts the tray app
and its server for a phase that needs the GPU to itself, and reads which models are loaded and how big;
all of its commands and its HTTP go through what the constructor is given, so tests use fakes."""
from __future__ import annotations

import asyncio
import csv
import ctypes
import hashlib
import io
import json
import math
import os
import re
import shutil
import signal
import subprocess
import time
import urllib.request
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import suppress
from pathlib import Path
from typing import Literal

from leeroy_mind.gputrain.foreign import parent_map
from leeroy_mind.gputrain.plan import Phase
from leeroy_mind.nightly.gpu import HttpOllamaAdmin
from leeroy_mind.selfies import job

EVENTS = frozenset({"loaded", "step", "checkpoint", "eval", "done", "error"})
RUN_ENV = {"HF_HUB_OFFLINE": "1", "HF_HUB_DISABLE_TELEMETRY": "1", "WANDB_DISABLED": "true",
           "DO_NOT_TRACK": "1", "HF_HOME": "F:/cache/huggingface", "TORCH_HOME": "F:/cache/torch"}
THREAD_VARS = ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS")
KILL_S = 5.0
POLL_S = 0.05
OLLAMA_STOP_S = 15.0   # Ollama.stop()'s wait for its tree to be gone
OLLAMA_START_S = 30.0  # Ollama.start()'s wait for /api/version
STDERR_CHUNK = 1 << 16
_CODE = re.compile(r"[a-z0-9_]{1,40}")
_HEX = re.compile(r"[0-9a-f]{64}")
_BAD = {"type": "error", "code": "bad_event"}


class EventError(ValueError):
    """An event line that is not one of the shapes above. `code` (also the text) is a code, never the line:
    `nan_loss` for a NaN or infinite number, others for every other refusal."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _num(v: object) -> bool:
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        return False
    try:
        return math.isfinite(v)
    except OverflowError:  # an integer too big for a float
        return False


def _need(ok: bool, code: str) -> None:
    if not ok:
        raise EventError(code)


def parse_event(line: bytes) -> dict:
    try:
        obj = json.loads(line.decode("utf-8"))
    except (ValueError, RecursionError):
        raise EventError("not_json") from None
    try:
        return _validate(obj)
    except EventError:
        raise
    except Exception:  # whatever else a hostile value provokes is still just a bad line
        raise EventError("invalid") from None


def _validate(obj: object) -> dict:
    _need(isinstance(obj, dict), "not_object")
    kind = obj.get("type")
    _need(isinstance(kind, str) and kind in EVENTS, "unknown_type")
    rest = {k: v for k, v in obj.items() if k != "type"}
    if kind in ("loaded", "step", "eval"):
        values = rest.values()
        _need(all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in values), "not_numbers")
        _need(not any(isinstance(v, float) and not math.isfinite(v) for v in values), "nan_loss")
        _need(all(_num(v) for v in values), "not_numbers")     # an integer too big for a float
    elif kind == "checkpoint":
        _need(set(rest) == {"step", "path"}, "checkpoint_keys")
        _need(type(rest["step"]) is int and isinstance(rest["path"], str), "checkpoint_types")
    elif kind == "done":
        _need(set(rest) == {"outputs", "metrics"}, "done_keys")
        outputs, metrics = rest["outputs"], rest["metrics"]
        _need(isinstance(outputs, dict) and isinstance(metrics, dict), "done_types")
        _need(all(isinstance(v, str) and _HEX.fullmatch(v) for v in outputs.values()), "done_outputs")
        _need(not any(isinstance(v, float) and not math.isfinite(v) for v in metrics.values()), "nan_loss")
        _need(all(_num(v) for v in metrics.values()), "done_metrics")
    else:
        _need(set(rest) == {"code"} and isinstance(rest["code"], str) and bool(_CODE.fullmatch(rest["code"])),
              "error_code")
    return obj


def phase_env(phase: Phase, base: Mapping[str, str]) -> dict[str, str]:
    env = {**base, **RUN_ENV}
    env.update({v: str(phase.threads) for v in THREAD_VARS})
    return env


class KillError(RuntimeError):
    """kill() could not end the tree within KILL_S; `.left` processes still run."""

    def __init__(self, left: int):
        super().__init__(f"left={left}")
        self.left = left


_DRAINS: set[asyncio.Task] = set()  # stderr readers outlive close() until the pipe ends; keep them referenced


class PhaseProc:
    """One running phase: its process tree and its event stream."""

    def __init__(self, tree: job.ProcessTree, stderr_path: Path | None = None):
        self._tree = tree
        self._err_bytes = self._err_lines = 0
        self._err_last = b""
        self._err_hash = hashlib.sha256()
        self._err_rc: int | None = None
        self._drain: asyncio.Task | None = None
        if (err := getattr(tree.process, "stderr", None)) is not None:
            self._drain = asyncio.ensure_future(self._count_stderr(err, stderr_path))
            _DRAINS.add(self._drain)
            self._drain.add_done_callback(_DRAINS.discard)

    @classmethod
    async def start(cls, phase: Phase, *, run_dir: Path, base_env: Mapping[str, str]) -> PhaseProc:
        """OSError when the program cannot be started; WorkerError("spawn") when it cannot be
        contained. stderr is read through a pipe and never kept: only its counts go to
        `run_dir/<phase name>.stderr.json` (stderr_summary). The tree runs at below-normal priority
        (ProcessTree's rule)."""
        run_dir.mkdir(parents=True, exist_ok=True)
        tree = await job.ProcessTree.spawn(phase.cmd, env=phase_env(phase, base_env), stderr=subprocess.PIPE,
                                           cwd=phase.cwd)
        if tree.process.stdin is not None:
            tree.process.stdin.close()
        return cls(tree, run_dir / f"{phase.name}.stderr.json")

    async def _count_stderr(self, stream: asyncio.StreamReader, path: Path | None) -> None:
        """Reads stderr to its end, keeping bytes, lines and a digest, never the text; then the exit code
        (waiting at most KILL_S) and the summary file."""
        try:
            while chunk := await stream.read(STDERR_CHUNK):
                self._err_bytes += len(chunk)
                self._err_lines += chunk.count(b"\n")
                self._err_hash.update(chunk)
                self._err_last = chunk[-1:]
            with suppress(TimeoutError, ProcessLookupError, OSError):
                await asyncio.wait_for(self._tree.process.wait(), KILL_S)
        except (OSError, ValueError):
            pass
        finally:
            self._err_rc = self._tree.process.returncode
            if path is not None:
                with suppress(OSError, ValueError):
                    path.write_text(json.dumps(self._summary(), sort_keys=True), encoding="utf-8")

    def _summary(self) -> dict:
        partial = 1 if self._err_last not in (b"", b"\n") else 0  # a last line without its newline
        return {"bytes": self._err_bytes, "lines": self._err_lines + partial,
                "sha256": self._err_hash.hexdigest(), "returncode": self._err_rc}

    async def stderr_summary(self) -> dict:
        """bytes, lines, sha256 and returncode of the trainer's stderr, once it has ended (after the tree's
        kill or exit). Counts and a digest only: the text is never kept."""
        if self._drain is not None:
            await asyncio.shield(self._drain)
        return self._summary()

    @property
    def returncode(self) -> int | None:
        return self._tree.process.returncode

    def pids(self) -> frozenset[int]:
        return self._tree.pids()

    def left(self) -> int:
        """How many processes of the tree have not exited; 0 once a kill has finished."""
        return self._tree.left()

    async def events(self) -> AsyncIterator[dict]:
        """The parsed events until the trainer's stdout ends. A bad line (or one longer than the
        stream limit) yields {"type": "error", "code": "bad_event"} once and ends the stream; a non-finite
        number yields code `nan_loss` instead. Cancelling a pending read (asyncio.wait_for) closes the
        generator: pump it in a task and watch the task."""
        out = self._tree.process.stdout
        while True:
            try:
                line = await out.readline()
            except (ValueError, asyncio.LimitOverrunError):
                yield dict(_BAD)
                return
            if not line:
                break
            if not line.strip():
                continue
            try:
                yield parse_event(line)
            except EventError as e:
                yield {"type": "error", "code": "nan_loss"} if e.code == "nan_loss" else dict(_BAD)
                return
        with suppress(ProcessLookupError, OSError):
            await self._tree.process.wait()

    async def kill(self) -> int:
        """Ends the whole tree; the milliseconds until nothing of it is left, waiting at most KILL_S.
        Raises KillError (with `.left`) when processes of the tree still run after KILL_S; the tree stays
        open, so kill() can be tried again."""
        t0 = time.monotonic()
        self._tree.kill()
        while self._tree.left() and time.monotonic() - t0 < KILL_S:
            await asyncio.sleep(POLL_S)
        with suppress(TimeoutError, ProcessLookupError, OSError):
            await asyncio.wait_for(self._tree.process.wait(), max(KILL_S - (time.monotonic() - t0), 0.1))
        if (left := self._tree.left()):
            raise KillError(left)
        return int((time.monotonic() - t0) * 1000)

    def close(self) -> None:
        """Releases the tree's handles; whatever of it is still running is killed (as a job's close does).
        After close(), left() is 0 and pids() is empty."""
        self._tree.close()

    def release(self) -> None:
        """After a kill that failed and close(): the child's asyncio transport and its pipes closed now (the
        child, if still running, is ended with it). Left alone, a child nobody waited for is finalized only by
        the garbage collector, with a ResourceWarning for the transport and its pipes."""
        transport = getattr(self._tree.process, "_transport", None)
        if transport is not None and not transport.is_closing():
            transport.close()

    def _job(self):
        return self._tree._contained.handle if os.name == "nt" else None

    def _group(self) -> int | None:
        """POSIX: the tree's process group (ProcessTree starts the phase in a session of its own), the one its
        kill signals; None once closed."""
        return self._tree._contained.pgid if self.pids() else None

    def suspend(self) -> int:
        """Freezes the tree. How many processes were frozen (POSIX: 1 for its process group); 0 means
        nothing was (none left, or none provably ours)."""
        if os.name != "nt":
            return _signal_group(self._group(), suspend=True)
        return _signal_all(self.pids(), suspend=True, job_handle=self._job())

    def resume(self) -> int:
        """Thaws the tree. How many processes were resumed (POSIX: 1 for its process group); 0 means
        nothing was."""
        if os.name != "nt":
            return _signal_group(self._group(), suspend=False)
        return _signal_all(self.pids(), suspend=False, job_handle=self._job())


def _signal_group(pgid: int | None, *, suspend: bool) -> int:
    """POSIX: SIGSTOP or SIGCONT to the whole process group, so the workers a launcher started are frozen
    with it (a worker that made a session of its own is outside it, as for the tree's kill). 1 when the
    group was signalled, 0 when there is none."""
    if pgid is None:
        return 0
    try:
        os.killpg(pgid, signal.SIGSTOP if suspend else signal.SIGCONT)
    except (ProcessLookupError, PermissionError):
        return 0
    return 1


def _signal_all(pids: frozenset[int], *, suspend: bool, job_handle=None) -> int:
    """Windows: suspends or resumes each pid; how many it did. A pid is touched only when it is in
    our job (a recycled pid is not) and NtSuspendProcess / NtResumeProcess returned success."""
    from ctypes import wintypes
    api = job._win()
    call = api.ntdll.NtSuspendProcess if suspend else api.ntdll.NtResumeProcess
    done = 0
    for pid in pids:
        handle = api.kernel.OpenProcess(job.PROCESS_SUSPEND_RESUME | job.PROCESS_QUERY_LIMITED_INFORMATION,
                                        False, pid)
        if not handle:
            continue
        try:
            inside = wintypes.BOOL(0)
            if job_handle and api.kernel.IsProcessInJob(handle, job_handle, ctypes.byref(inside)) and inside.value:
                done += call(handle) == 0
        finally:
            api.kernel.CloseHandle(handle)
    return done


# -- machine readings ----------------------------------------------------------------------------------

class _MemoryStatus(ctypes.Structure):
    _fields_ = [("dwLength", ctypes.c_uint32), ("dwMemoryLoad", ctypes.c_uint32),
                ("ullTotalPhys", ctypes.c_uint64), ("ullAvailPhys", ctypes.c_uint64),
                ("ullTotalPageFile", ctypes.c_uint64), ("ullAvailPageFile", ctypes.c_uint64),
                ("ullTotalVirtual", ctypes.c_uint64), ("ullAvailVirtual", ctypes.c_uint64),
                ("ullAvailExtendedVirtual", ctypes.c_uint64)]


def _memory_status() -> _MemoryStatus:
    if os.name != "nt":
        raise OSError("memory: Windows only")
    status = _MemoryStatus()
    status.dwLength = ctypes.sizeof(status)
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.GlobalMemoryStatusEx.argtypes = [ctypes.POINTER(_MemoryStatus)]
    if not k.GlobalMemoryStatusEx(ctypes.byref(status)):
        raise OSError("memory")
    return status


def available_ram_gib() -> float:
    return _memory_status().ullAvailPhys / 2 ** 30


def commit_headroom_gib() -> float:
    return _memory_status().ullAvailPageFile / 2 ** 30


def free_disk_gib(path: Path) -> float:
    return shutil.disk_usage(path).free / 2 ** 30


def process_created(pid: int) -> int | None:
    """When the process started (Windows: GetProcessTimes' creation FILETIME; elsewhere /proc's starttime ticks),
    or None when it cannot be read (gone, or no access). With the pid it names one process: a reused pid has
    another creation time."""
    if os.name == "nt":
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenProcess.restype = wintypes.HANDLE
        k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = k.OpenProcess(job.PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return None
        try:
            times = [wintypes.FILETIME() for _ in range(4)]
            if not k.GetProcessTimes(handle, *(ctypes.byref(t) for t in times)):
                return None
            return (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime
        finally:
            k.CloseHandle(handle)
    try:
        with open(f"/proc/{pid}/stat", "rb") as f:
            return int(f.read().rsplit(b")", 1)[1].split()[19])
    except (OSError, ValueError, IndexError):
        return None


def gpu_memory() -> tuple[int, int] | None:
    """(used MB, free MB) from nvidia-smi, a read only; None when it cannot be read."""
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,memory.free", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=10)
        used, free = (int(x) for x in r.stdout.strip().splitlines()[0].split(","))
        return (used, free) if r.returncode == 0 else None
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


class RamWatch:
    """Suspends the phase when available RAM falls below `suspend_gib` and resumes it from `resume_gib` up."""

    def __init__(self, proc: PhaseProc, *, suspend_gib: float = 6.0, resume_gib: float = 10.0):
        self.proc, self.suspend_gib, self.resume_gib = proc, suspend_gib, resume_gib
        self.suspended = False

    def tick(self, available_gib: float) -> Literal["suspended", "resumed"] | None:
        if not self.suspended and available_gib < self.suspend_gib:
            if self.proc.suspend():          # a suspend that froze nothing is not a suspension
                self.suspended = True
                return "suspended"
        elif self.suspended and available_gib > self.resume_gib:
            if self.proc.resume():           # a resume that thawed nothing leaves it suspended: retried next tick
                self.suspended = False
                return "resumed"
        return None


# -- Ollama --------------------------------------------------------------------------------------------

OLLAMA_APP = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama app.exe"
IMAGES = ("ollama app.exe", "ollama.exe")
CREATE_BREAKAWAY_FROM_JOB = 0x01000000  # so a restarted Ollama does not die with the mind's job
RUNNER_IMAGES = frozenset({"ollama app.exe", "ollama.exe", "ollama_llama_server.exe"})
_HIVES = {"machine": (r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment", "HKEY_LOCAL_MACHINE"),
          "user": ("Environment", "HKEY_CURRENT_USER")}


def _read_hive(which: str) -> dict[str, str]:
    try:
        import winreg
    except ImportError:
        return {}
    path, hive = _HIVES[which]
    out: dict[str, str] = {}
    try:
        with winreg.OpenKey(getattr(winreg, hive), path) as key:
            for n in range(winreg.QueryInfoKey(key)[1]):
                name, value, kind = winreg.EnumValue(key, n)
                if isinstance(value, str):
                    out[name] = os.path.expandvars(value) if kind == winreg.REG_EXPAND_SZ else value
    except OSError:
        pass
    return out


def registry_values() -> dict[str, str]:
    """Every OLLAMA_* value of the machine environment, overridden by the user's."""
    merged = {**_read_hive("machine"), **_read_hive("user")}
    return {k: v for k, v in merged.items() if k.upper().startswith("OLLAMA_")}


def ollama_env(read: Callable[[], dict[str, str]] = registry_values) -> dict[str, str]:
    """The current environment with the registry's OLLAMA_* values, which the tray app is started with
    (a process started from here does not otherwise see a value set after the mind began)."""
    return {**os.environ, **read()}


class OllamaError(RuntimeError):
    """`code` is `stop` (an Ollama image still runs, or the process table could not be read while waiting),
    `ollama_runner_alive` (a process of its tree, such as a model runner holding VRAM, outlived the stop),
    `proc_table` (the process table could not be read before the stop, nothing was stopped) or `start`."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class Ollama:
    """Ollama's lifecycle and model lists. `run` and `spawn` stand in for subprocess.run and Popen;
    `stop_s` and `start_s` are the waits (15 s and 30 s)."""

    def __init__(self, url: str, *, app: Path = OLLAMA_APP, env=ollama_env, run=subprocess.run,
                 spawn=subprocess.Popen, parents: Callable[[], dict[int, int]] = parent_map,
                 stop_s: float = OLLAMA_STOP_S, start_s: float = OLLAMA_START_S, poll_s: float = 0.25):
        self.url, self.app, self._env, self._run, self._spawn = url.rstrip("/"), app, env, run, spawn
        self._parents = parents
        self.stop_s, self.start_s, self.poll_s = stop_s, start_s, poll_s
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def _get(self, path: str, timeout: float) -> object:
        with self._opener.open(urllib.request.Request(self.url + path), timeout=timeout) as reply:
            return json.loads(reply.read())

    async def running(self) -> bool:
        """Whether /api/version answers within 2 s."""
        try:
            await asyncio.to_thread(self._get, "/api/version", 2.0)
        except (OSError, ValueError, http_client_error()):
            return False
        return True

    def _tasklist(self, timeout: float = 10.0) -> list[tuple[str, int]]:
        """(image, pid) of every process. Raises OllamaError("proc_table") when the listing fails, times out,
        cannot be decoded or has no rows (a machine always has some): never "nothing runs"."""
        try:
            r = self._run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, timeout=timeout)
            rows = [(row[0], int(row[1])) for row in csv.reader(io.StringIO(r.stdout or ""))
                    if len(row) >= 2 and row[1].isdigit()]
        except (OSError, subprocess.SubprocessError, UnicodeDecodeError):
            raise OllamaError("proc_table") from None
        if r.returncode != 0 or not rows:
            raise OllamaError("proc_table")
        return rows

    def _tree(self, timeout: float = 10.0) -> set[tuple[str, int]]:
        """(image, pid) of every Ollama-named process and every descendant of one (its model runners,
        llama-server.exe under ollama.exe, hold the VRAM). A llama-server.exe whose ancestors are not
        Ollama is not included, and the image name llama-server.exe is never matched on its own.
        OllamaError("proc_table") when the process or parent table cannot be read."""
        procs = self._tasklist(timeout)
        ppid = self._parents()
        if not ppid:
            raise OllamaError("proc_table")
        children: dict[int, list[int]] = {}
        for child, parent in ppid.items():
            children.setdefault(parent, []).append(child)
        names = {pid: name for name, pid in procs}
        tree = {pid for name, pid in procs if name.lower() in RUNNER_IMAGES}
        todo = list(tree)
        while todo:
            for child in children.get(todo.pop(), ()):
                if child not in tree and child in names:
                    tree.add(child)
                    todo.append(child)
        return {(names[pid], pid) for pid in tree}

    def pids(self) -> frozenset[int]:
        """Ollama's whole process tree: its named processes plus every descendant. OllamaError("proc_table")
        when the tables cannot be read."""
        return frozenset(pid for _, pid in self._tree())

    async def stop(self) -> int:
        """Ends the tray app, then the server, with their children, and waits for every process of the tree
        (the model runners hold the VRAM) as well as both images. The milliseconds until all are gone.
        OllamaError codes: `proc_table` (tables unreadable first; nothing was stopped), `stop` (an image
        still runs, or the table could not be read while waiting) or `ollama_runner_alive` (a tree member
        outlived the stop), after `stop_s`. After ANY failure the caller must call start(), so the live
        chat model is never left down."""
        t0 = time.monotonic()

        def left() -> float:
            return max(self.stop_s - (time.monotonic() - t0), 0.5)

        tree = await asyncio.to_thread(self._tree, left())
        for image in IMAGES:
            with suppress(OSError, subprocess.SubprocessError, UnicodeDecodeError):
                await asyncio.to_thread(self._run, ["taskkill", "/IM", image, "/T", "/F"], capture_output=True,
                                        text=True, timeout=left())
        while True:
            try:
                running = await asyncio.to_thread(self._tasklist, left())
            except OllamaError:
                code = "stop"      # an unreadable table is not "gone"
            else:
                if any(name.lower() in IMAGES for name, _ in running):
                    code = "stop"
                elif tree & set(running):
                    code = "ollama_runner_alive"
                else:
                    break
            if time.monotonic() - t0 >= self.stop_s:
                raise OllamaError(code)
            await asyncio.sleep(self.poll_s)
        return int((time.monotonic() - t0) * 1000)
    async def start(self) -> int:
        """Starts the tray app, detached (and outside the mind's job when allowed), with the registry's OLLAMA_* values. The milliseconds until
        /api/version answers; OllamaError("start") after `start_s`."""
        t0 = time.monotonic()
        base = ({"creationflags": subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
                 | subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True})
        attempts = ([{"creationflags": base["creationflags"] | CREATE_BREAKAWAY_FROM_JOB}, base]
                    if os.name == "nt" else [base])  # a job that forbids breakaway refuses the first
        for n, extra in enumerate(attempts):
            try:
                await asyncio.to_thread(self._spawn, [str(self.app)], env=self._env(), stdin=subprocess.DEVNULL,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True,
                                        **extra)
                break
            except OSError:
                if n == len(attempts) - 1:
                    raise OllamaError("start") from None
        while not await self.running():
            if time.monotonic() - t0 >= self.start_s:
                raise OllamaError("start")
            await asyncio.sleep(self.poll_s)
        return int((time.monotonic() - t0) * 1000)

    async def listed(self) -> set[str]:
        """The model names /api/tags lists (pulled, on disk)."""
        out = await asyncio.to_thread(self._get, "/api/tags", 30.0)
        models = out.get("models") if isinstance(out, dict) else None
        return {m["name"] for m in models or () if isinstance(m, dict) and isinstance(m.get("name"), str)}

    async def loaded(self) -> list[dict]:
        """name, size and size_vram of each model in memory (/api/ps)."""
        return await HttpOllamaAdmin(self.url).loaded()

    async def unload(self, model: str) -> None:
        """What `ollama stop <model>` does (keep_alive 0). LLMError when Ollama does not answer."""
        await HttpOllamaAdmin(self.url).unload(model)


def http_client_error():
    import http.client
    return http.client.HTTPException
