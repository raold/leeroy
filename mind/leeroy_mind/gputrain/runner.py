"""The GPU run state machine: one run of a validated plan, from his go to its receipt. Stdlib only.

    PREFLIGHT -> leading CPU phases -> PAUSING -> per GPU phase PREPARE_GPU, RUNNING -> RESTORING
              -> trailing CPU phases -> DONE
    abort states: LOGIN_ABORT, FOREIGN_ABORT, OWNER_ABORT, FAILED, INTERRUPTED

The runner never starts on its own: a caller that recorded his go calls `run` (or `start`, which claims the
runner at once and returns the run's task). `preflight` answers whether a run may start now, with a code and
fixed words, and changes nothing. Everything outside the plan's processes goes through what the constructor is
given: the Host (presence, the pause, the restore checks), the foreign-workload detector, Ollama's lifecycle,
the clock and the phase starter; tests give fakes. Every host call is bounded (`host_wait_s`); every detector
call goes through one lock, one sample at a time, bounded too.

Stops (`stop(reason, code=)`, no await, from any task or hook):
- "login" / "discord": his WoW login or Discord post. LOGIN_ABORT: the tree is killed and Ollama started if the
  run stopped it; the mind's own resume and hand-over bring the live model, so the runner never resumes. Not a
  stop once the GPU part is over (trailing CPU work goes on; returns False).
- "owner": his Abort (or Resume). OWNER_ABORT (outcome `owner_abort`) with the full restore. With code
  "free_gpu" (his Free GPU press during a run) the outcome is `stopped_by_owner`: the run's models are unloaded
  and the mind stays paused, as his Free GPU wants.
- "shutdown": the mind is stopping. INTERRUPTED: kill, Ollama started if stopped, receipt; no resume.
The run's own pause and resume are not stops: only these four reasons exist. His presence is also read from the
host before the GPU part: at the go's preflight (a refusal) and, after leading CPU phases, at the recheck before
PAUSING, where `in_game`, `presence_unknown` or `owner_active` (a post of his on Discord the guild is answering)
ends the run login_abort with that code and nothing paused. A stop that comes during the run's
own preflight is a refusal with nothing changed. During RESTORING a stop never cuts a step short (only the mind
stopping does): his Abort lets the restore finish and then ends the run as owner_abort; his login, post or Free
GPU before the resume hands the GPU to the mind's own path.

A foreign workload (a detector Finding, or any model in /api/ps the mode does not allow) while a GPU phase is
prepared or runs is FOREIGN_ABORT: the tree is killed, Ollama started with nothing of the run's loaded, the mind
kept paused, and the GPU held for him until CLEAR_S pass with no Finding (any Finding restarts the clock; a
failed sample is never clear). In that hold and in the restore's foreign check, mod-ollama-chat's own model
(`host.bot_chat_model`) does not count. His login, post or Free GPU ends that hold through the mind's own path;
his Abort or Resume ends it with the restore. Each pass of the hold first unloads the run's own models Ollama
lists. A hold that sees no Finding for BLIND_HOLD_S while failed samples keep its clear clock from running out ends
with the restore and a marker for what was blind: `gputrain/detector_blind.json` (the detector) and/or
`gputrain/ollama_blind.json` (/api/ps). A failed sample while a GPU phase runs suspends that phase's tree until a
good sample (a suspend that froze nothing is tried again at the next failed one, a resume that thawed nothing at
the next good one; still frozen THAW_S after a resume failed, the phase ends `thaw_failed`; failed samples for
CLEAR_S end it as foreign), and the next GPU phase never starts while the detector is still blind: it waits for a
good sample, on the same clock. A model list /api/ps does not give (no answer, an error) is never "none loaded":
while a phase runs and in the hold it is a failed sample, and before a GPU phase (PS_TRIES reads) it starts no GPU
work (foreign_abort `ps_failed`); only an Ollama the run stopped, and still down, holds nothing. A phase's models
become the run's once it is prepared, and an earlier phase's stay the run's (`leftover`) until Ollama no longer
lists them. Only a model Ollama lists is ever unloaded (a request for one it does not hold could load it). At a
hand-back (his login, post or Free GPU) and in the last resort they are unloaded within UNLOAD_WAIT_S, so his
hand-over is never held up (while his Free GPU stands, tried again within FREE_GPU_UNLOAD_S), and never past that
bound; unconfirmed (there, or in a restore going on after a hold: checked once more), the receipt gets
`restore/unload_unconfirmed` and `gputrain/unload_unconfirmed.json` names the models, until a known /api/ps
lists none of them (the runner reads it before a pause while the marker stands). One unload request per model
is in flight at a time: a stop that cancels its caller leaves it running, and the next caller awaits it. A
phase that outlives max(3 x est_min, est_min + 30) minutes is killed (`phase_deadline`). A tree that outlives its
kill (the same pid with the same creation time) keeps Ollama down until it is gone, his login or post, or the
mind stopping.

Every end writes `gputrain/runs/<id>/<attempt>/receipt.json` (refusals write none); `gputrain/active.json`
follows every state change and is cleared only once the receipt is written (or on a refusal). A restore the run
owed whose live model is not confirmed writes `gputrain/restore_failed.json`; a host whose ensure_live answers
None (no live model owed: his own Free GPU from before the go stands, or the night took the GPU after the resume)
leaves live_gpu None and writes no marker; the runner's own last resort
(an exception or a cancelled task) resumes the mind if the run paused it. Logs carry ids, codes, counts and
timings only: never event keys, paths, process names or anything a trainer prints."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import sqlite3
import time
from collections import deque
from collections.abc import Awaitable, Callable, Mapping
from contextlib import suppress
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Literal, Protocol

from leeroy_mind.gputrain.foreign import CLEAR_S, PREFLIGHT_S, Finding
from leeroy_mind.gputrain.ledger import (DETECTOR_BLIND, RESTORE_FAILED, RUNS, Receipt, claim_active, clear_active,
                                         go_digest, next_attempt, read_active, write_active, write_receipt)
from leeroy_mind.gputrain.plan import LIVE_MODEL, RESTORE_MIN, Phase, Plan, PlanError, digest, load
from leeroy_mind.gputrain.procs import (KILL_S, KillError, OllamaError, PhaseProc, RamWatch, available_ram_gib,
                                        commit_headroom_gib, free_disk_gib, gpu_memory, process_created)
from leeroy_mind.logs import log
from leeroy_mind.nightly.gpu import norm
from leeroy_mind.selfies.job import pid_alive


class State(StrEnum):
    PLANNED = "PLANNED"
    PREFLIGHT = "PREFLIGHT"
    PAUSING = "PAUSING"
    PREPARE_GPU = "PREPARE_GPU"
    RUNNING = "RUNNING"
    RESTORING = "RESTORING"
    DONE = "DONE"
    LOGIN_ABORT = "LOGIN_ABORT"
    FOREIGN_ABORT = "FOREIGN_ABORT"
    OWNER_ABORT = "OWNER_ABORT"
    FAILED = "FAILED"
    INTERRUPTED = "INTERRUPTED"


DISK_MARGIN_GIB = 50.0
RAM_MARGIN_GIB = 6.0
VRAM_MARGIN_GIB = 1.5
WATCH_S = 5.0
RESTORE_WAIT_S = 60.0
BLIND_HOLD_S = 900.0      # a hold whose samples all fail ends after this, with the detector_blind marker
HOST_WAIT_S = RESTORE_WAIT_S + 15.0   # bound on each host call: outside the host's own RESTORE_WAIT_S waits
DETECT_WAIT_S = 30.0      # bound on one detector sample (the preflight gets PREFLIGHT_S x 3)
VRAM_TRIES = 3            # free VRAM is read up to this often after Ollama stops, VRAM_RETRY_S apart
OLLAMA_START_TRIES = 2    # an Ollama start is tried this often (each waits up to procs.OLLAMA_START_S)
VRAM_RETRY_S = 2.0
PS_TRIES = 3              # /api/ps is asked up to this often before a GPU phase, PS_RETRY_S apart
PS_RETRY_S = 2.0
UNLOAD_WAIT_S = 10.0      # real seconds for one listed-only unload of the run's models (his hand-over waits)
FREE_GPU_UNLOAD_S = 30.0  # while his Free GPU stands, that unload is tried again within this, UNLOAD_RETRY_S apart
UNLOAD_RETRY_S = 2.0
THAW_S = 300.0            # a frozen tree no resume thaws for this long ends the phase (`thaw_failed`)
OLLAMA_BLIND = "gputrain/ollama_blind.json"              # a hold /api/ps could not see through (health FAIL)
UNLOAD_UNCONFIRMED = "gputrain/unload_unconfirmed.json"  # a hand-back whose own-model unload is unconfirmed
EXIT_WAIT_S = 5.0         # real seconds a phase whose stdout ended gets to report its exit code
FREE_GPU = "free_gpu"     # stop("owner", code=FREE_GPU): his Free GPU press during a run
REASONS = ("login", "discord", "owner", "shutdown")
PRESENCE = ("in_game", "presence_unknown", "owner_active")  # his presence: a login_abort, never a failure
RESTORE_CODES = frozenset({"ollama_start", "models_dir", "resume_timeout", "resume_error", "restore_failed"})
_NAME = re.compile(r"[A-Za-z0-9_.\-]{1,64}")
_CKPT = re.compile(r"[\w.:/\\\-]{1,260}")
_STOPPED = object()
_FAILED = object()


def deadline_min(ph: Phase) -> float:
    """The minutes a phase may run before it is killed: three times its estimate, at least 30 more."""
    return max(3.0 * ph.est_min, ph.est_min + 30.0)


@dataclass(frozen=True)
class Refusal:
    code: str
    words: str


REFUSALS = {r.code: r for r in (
    Refusal("run_active", "Another GPU run is active."),
    Refusal("no_go", "This plan has no go yet."),
    Refusal("plan_changed", "This plan changed after your go: it needs a new go."),
    Refusal("input_missing", "An input of this plan is missing."),
    Refusal("input_changed", "An input of this plan changed: prepare it again."),
    Refusal("release_lock", "A release is under way."),
    Refusal("build_lock", "A native build is under way."),
    Refusal("in_game", "Log out of WoW first: a GPU run needs the GPU."),
    Refusal("presence_unknown", "Can't tell whether you're in WoW yet; try again in a moment."),
    Refusal("owner_active", "You're talking with the guild on Discord: a GPU run waits until they've answered you."),
    Refusal("offline_raid", "An offline raid holds the GPU. Stop it in the Raid tab first."),
    Refusal("voice_gpu", "Stop the voice service first: its engines hold VRAM outside Free GPU."),
    Refusal("disk", "F: has less free space than this run needs plus 50 GB."),
    Refusal("ram", "Free memory is below this run's need plus 6 GB."),
    Refusal("foreign", "Another program is using the GPU."),
)}
GPU_HELD_WORDS = "Something else holds the GPU. Stop it first."   # when the host names no words of its own
_STOP_WORDS = {"discord": "You posted on Discord: the run did not start.",
               "owner": "You stopped the run before it began.",
               "shutdown": "The mind is stopping: the run did not start."}

_OUTCOME = {State.DONE: "done", State.LOGIN_ABORT: "login_abort", State.FOREIGN_ABORT: "foreign_abort",
            State.OWNER_ABORT: "owner_abort", State.FAILED: "failed", State.INTERRUPTED: "interrupted"}
_STOP_STATE = {"login": State.LOGIN_ABORT, "discord": State.LOGIN_ABORT, "owner": State.OWNER_ABORT,
               "shutdown": State.INTERRUPTED}
STATUS_KEYS = ("id", "state", "phase", "index", "phases", "started", "elapsed_s", "est_left_min", "vram_peak_mb",
               "foreign")


class RunRefused(RuntimeError):
    """run() or start() refused before anything changed: `.refusal` (code and words). No receipt is written."""

    def __init__(self, refusal: Refusal):
        super().__init__(refusal.code)
        self.refusal = refusal


class Host(Protocol):
    """What the runner needs from its surroundings: the mind (MindHost) or the CLI with the mind stopped.
    Optional: `bot_chat_model` (mod-ollama-chat's OllamaChat.Model from the live config, or None), which is never
    counted as a foreign load."""
    mode: Literal["mind", "cli"]
    data_dir: Path
    root: Path                    # the install root: plan inputs are relative to it, and its drive's free space
    live_model: str
    embedding_model: str

    def refusal(self) -> tuple[str | None, str | None]:
        """A runner code (`in_game`, `presence_unknown`, `owner_active` while his Discord conversation holds its
        lease, `offline_raid`, or `gpu_held` with GpuControl's own words for any other lease) and its words, or
        (None, None)."""

    def holders(self) -> frozenset[str]: ...

    def locks(self) -> list[str]:
        """`release_lock` and/or `build_lock` while one is present."""

    async def pause(self, run_id: str) -> bool:
        """Free GPU for the run; False only when it was refused with nothing paused (another lease holds the
        GPU). A pause that took effect, even one whose unload did not finish, is True: the restore resumes it.
        One that raises or does not answer within host_wait_s counts as maybe paused."""

    async def resume(self) -> None: ...

    async def ensure_live(self) -> bool | None:
        """The live model in /api/ps with size_vram == size and the embedding model listed, within
        RESTORE_WAIT_S. None: no live model is owed (his own Free GPU, pressed before the go, stands),
        so the receipt's live_gpu stays None and nothing is marked."""

    def waits(self, quiet_min: float) -> list[str]: ...

    async def health(self) -> int:
        """FAIL lines new since preflight."""


class _End(Exception):
    """Ends the run's body: the state to end in and the receipt's code."""

    def __init__(self, state: State, code: str):
        super().__init__(code)
        self.state, self.code = state, code


class _Feed:
    """A phase's events, pumped from its stdout by a task of their own (an async generator closes when a pending
    read is cancelled). None marks the end of the stream."""

    def __init__(self):
        self.items: deque = deque()
        self.ready = asyncio.Event()

    def put(self, item) -> None:
        self.items.append(item)
        self.ready.set()

    def take(self) -> list:
        out = list(self.items)
        self.items.clear()
        self.ready.clear()
        return out


@dataclass
class _Run:
    plan: Plan
    path: Path
    by: str
    attempt: int
    run_dir: Path
    started: float
    t0: float
    gpu_over: bool                          # no GPU work remains: a CPU-only plan, or the planned restore is done
    owner_created: int | None = None        # this process's creation time: with its pid, it names this process
    digest: str = ""
    state: State = State.PLANNED
    index: int | None = None
    phase_t0: float = 0.0
    pending: tuple[str, str] | None = None  # a stop not yet acted on: (reason, code)
    wake: asyncio.Event = field(default_factory=asyncio.Event)   # any stop
    down: asyncio.Event = field(default_factory=asyncio.Event)   # the mind stopping
    back: asyncio.Event = field(default_factory=asyncio.Event)   # the GPU is not the run's (until_back)
    went: bool = False                      # past its own preflight: a receipt is owed
    ran: bool = False                       # a phase process has started
    paused: bool = False                    # the run paused the mind (or may have: a pause that raised)
    paused_at: float | None = None
    resumed: bool = False                   # the restore called the host's resume
    handed: bool = False                    # the mind's own path (login, post, Free GPU, shutdown) took the GPU
    quiet_end: float | None = None
    ollama_stopped: bool = False            # this run stopped Ollama and has not started it again
    took_ollama: bool = False               # this run stopped Ollama at some point
    allowed: frozenset[str] = frozenset()   # the models the current GPU phase may have loaded
    leftover: frozenset[str] = frozenset()  # an earlier phase's models: the run's until Ollama no longer lists them
    proc: PhaseProc | None = None
    survivors: frozenset[int] = frozenset()  # pids that outlived a failed kill and the job's close
    born: dict[int, int | None] = field(default_factory=dict)   # each killed pid's creation time
    kill_failed: bool = False
    foreign: Finding | None = None
    last_found: float | None = None         # when a real Finding or a foreign model was last seen
    abort_hold: bool = False                # his Abort or Resume came during the survivors wait: no hold
    blind_since: float | None = None
    blind_by: frozenset[str] = frozenset()  # what failed since blind_since: "detector", "ollama" (/api/ps)
    frozen: PhaseProc | None = None         # the phase process a failed sample suspended (or tried to)
    suspended: bool = False                 # that suspend froze it (and no resume has thawed it yet)
    thaw_fails: int = 0                     # resumes of it that thawed nothing
    thaw_since: float | None = None         # when the first of those came
    vram_peak: int | None = None
    phase_peak: int | None = None
    checkpoint: str | None = None
    outputs: dict[str, str] = field(default_factory=dict)
    metrics: dict[str, float] = field(default_factory=dict)
    phases: list[dict] = field(default_factory=list)
    kill_ms: int | None = None
    restore_ms: int | None = None
    live_gpu: bool | None = None
    stop_at: float | None = None
    outcome: State = State.DONE
    code: str = ""
    receipt_written: bool = False
    closing: bool = False


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _exit_code(rc: int) -> str:
    return f"exit_{rc}" if rc >= 0 else f"signal_{-rc}"


def _retrieve(fut: asyncio.Future) -> None:
    """A detector sample nobody waits for any more still has its exception read (no 'never retrieved')."""
    if not fut.cancelled():
        fut.exception()


class Runner:
    """One GPU run at a time. `on_state(state)` is called at every state change (no await; it may call stop; an
    exception from it is logged and ignored). `conn`, when given, receives each receipt's gpu_run row. `disk`,
    `ram`, `available` and `gpu` are the machine readings (free disk GiB of a path, commit headroom GiB, available
    RAM GiB, (used, free) VRAM MB); `alive(pid)` whether a process still runs."""

    def __init__(self, host: Host, *, detector, ollama, clock, start_phase=PhaseProc.start,
                 on_state: Callable[[State], None] | None = None, conn: sqlite3.Connection | None = None,
                 disk: Callable[[Path], float] = free_disk_gib, ram: Callable[[], float] = commit_headroom_gib,
                 available: Callable[[], float] = available_ram_gib,
                 gpu: Callable[[], tuple[int, int] | None] = gpu_memory, base_env: Mapping[str, str] | None = None,
                 alive: Callable[[int], bool] = pid_alive, created: Callable[[int], int | None] = process_created):
        self.host, self.detector, self.ollama, self.clock = host, detector, ollama, clock
        self._start_phase = start_phase
        self._on_state = on_state
        self._conn = conn
        self._disk, self._ram, self._available, self._gpu = disk, ram, available, gpu
        self._base_env = base_env
        self._alive_fn = alive
        self._created_fn = created
        self.host_wait_s = HOST_WAIT_S
        self.kill_wait_s = KILL_S
        self.unload_wait_s = UNLOAD_WAIT_S
        self._dlock = asyncio.Lock()
        self._inflight: asyncio.Future | None = None
        self._unloading: dict[str, asyncio.Task] = {}   # one unload request per model in flight (norm name)
        self._run: _Run | None = None

    # -- the public face -------------------------------------------------------------------------------------

    async def preflight(self, plan: Plan, path: Path) -> Refusal | None:
        """Whether a run of `plan` may start now. Changes nothing (no file, no pause, no Ollama call)."""
        refusal = await self._checks(plan, Path(path), None)
        if refusal is not None:
            log("gpu_run_refused", id=plan.id, reason=refusal.code)
        return refusal

    def start(self, plan: Plan, path: Path, *, by: str) -> asyncio.Task:
        """Claims the runner now (a second go is refused `run_active` at once) and runs the plan as a task. The
        task's result is the Receipt; it raises RunRefused when the run's own preflight refuses. A task cancelled
        before it first runs never enters the run: its claim ends with it."""
        loop = asyncio.get_running_loop()
        r = self._claim(plan, Path(path), by)
        task = loop.create_task(self._go(r), name=f"gpu-run-{plan.id}")
        task.add_done_callback(lambda _: self._unclaim(r))
        return task

    def _unclaim(self, r: _Run) -> None:
        """After the run's task: the claim ends if _go never did (nothing was changed before it but the claim's own
        active.json, which goes with it)."""
        r.closing = True
        r.back.set()
        if self._run is r:
            self._run = None
            with suppress(OSError):
                clear_active(self.host.data_dir)

    async def run(self, plan: Plan, path: Path, *, by: str) -> Receipt:
        """The whole run, its own preflight first. RunRefused when that refuses (nothing changed, no receipt)."""
        return await self._go(self._claim(plan, Path(path), by))

    def stop(self, reason: Literal["login", "discord", "owner", "shutdown"], *, code: str | None = None) -> bool:
        """Asks the run to end (no await; the run acts at its next step, a running phase at once). The receipt's
        code defaults to the reason. False when there is no run, it is already closing, or his login or post
        comes after the GPU part is over."""
        if reason not in REASONS:
            raise ValueError("stop reason must be login, discord, owner or shutdown")
        r = self._run
        if r is None or r.closing:
            return False
        if reason in ("login", "discord") and r.gpu_over:
            return False
        if r.pending is not None and reason != "shutdown":
            return True                       # the first stop stands; only the mind stopping overrides it
        r.pending = (reason, code or reason)
        if r.stop_at is None:
            r.stop_at = self.clock.monotonic()
        r.wake.set()
        if reason == "shutdown":
            r.down.set()
        return True

    async def until_back(self, timeout: float) -> bool:
        """True once the GPU is no longer the run's: handed to the mind's own path (the tree dead and Ollama
        answering, after his login, post or Free GPU, or the mind stopping), or the live model confirmed (or
        marked not restored) by a full restore; at once when no run holds the GPU. From the pause on the GPU is
        the run's: a pause still under way is waited for (a refused one gives it back at once). False after
        `timeout` (real) seconds."""
        r = self._run
        if r is None:
            return True
        try:
            await asyncio.wait_for(r.back.wait(), timeout)
        except TimeoutError:
            return False
        return True

    def status(self) -> dict:
        r = self._run
        if r is None:
            return dict.fromkeys(STATUS_KEYS)
        now = self.clock.monotonic()
        phases = r.plan.phases
        ph = phases[r.index] if r.index is not None else None
        if r.index is None:
            left = sum(p.est_min for p in phases)
        else:
            left = max(ph.est_min - (now - r.phase_t0) / 60.0, 0.0) + sum(p.est_min for p in phases[r.index + 1:])
        gpu = [p for p in phases if p.quiet]
        if gpu and not r.gpu_over:
            left += RESTORE_MIN[gpu[-1].mode]
        f = r.foreign
        return {"id": r.plan.id, "state": str(r.state), "phase": ph.name if ph else None, "index": r.index,
                "phases": len(phases), "started": r.started, "elapsed_s": round(now - r.t0, 1),
                "est_left_min": round(left, 1), "vram_peak_mb": r.vram_peak,
                "foreign": {"pids": len(f.pids), "vram_mb": f.vram_mb} if f else None}

    def own_pids(self) -> frozenset[int]:
        """The running phase's process tree: the detector's `own` (Detector(own=runner.own_pids)), so the
        run's own trainer is never foreign. Empty between phases."""
        r = self._run
        proc = r.proc if r is not None else None
        if proc is None:
            return frozenset()
        try:
            return frozenset(proc.pids())
        except Exception:
            return frozenset()

    def foreign_names(self) -> list[str]:
        """The image names of the current Finding's processes. For the console only: never log them."""
        r = self._run
        if r is None or r.foreign is None or not r.foreign.pids:
            return []
        try:
            return list(self.detector.names_of(r.foreign))
        except Exception:
            return []

    # -- preflight -------------------------------------------------------------------------------------------

    def _claim(self, plan: Plan, path: Path, by: str) -> _Run:
        """The run's claim: this runner's, and active.json created exclusively (claim_active), so of two runners
        on one data dir, in this process or another, one claims and the other is refused `run_active`. An
        active.json already there refuses whatever it holds; one that cannot be created refuses too."""
        data = self.host.data_dir
        if self._run is not None:
            log("gpu_run_refused", id=plan.id, reason="run_active")
            raise RunRefused(REFUSALS["run_active"])
        attempt = next_attempt(data, plan.id)
        r = _Run(plan=plan, path=path, by=by, attempt=attempt, run_dir=Path(data) / RUNS / plan.id / str(attempt),
                 started=self.clock.now(), t0=self.clock.monotonic(), gpu_over=not any(p.quiet for p in plan.phases),
                 owner_created=self._created(os.getpid()))
        try:
            claimed = claim_active(data, self._active_state(r))
        except (OSError, ValueError) as e:
            log("gpu_run_active_failed", level=logging.WARNING, id=plan.id, error=type(e).__name__)
            claimed = False
        if not claimed:
            log("gpu_run_refused", id=plan.id, reason="run_active")
            raise RunRefused(REFUSALS["run_active"])
        r.back.set()
        self._run = r
        return r

    def _input_path(self, raw: str) -> Path:
        p = Path(raw)
        return p if p.is_absolute() or re.match(r"^([A-Za-z]:)?[\\/]", raw) else Path(self.host.root) / p

    def _host_refusal(self) -> tuple[str | None, str | None]:
        try:
            code, words = self.host.refusal()
        except Exception:
            return "presence_unknown", None      # presence that cannot be read is never "offline"
        return code, words

    @staticmethod
    def _stop_refusal(reason: str, code: str) -> Refusal:
        if reason == "login":
            return REFUSALS["in_game"]
        return Refusal(code if reason == "shutdown" else reason, _STOP_WORDS[reason])

    async def _checks(self, plan: Plan, path: Path, r: _Run | None) -> Refusal | None:
        """The table's order: run_active, no_go, plan_changed, input_missing, input_changed, release_lock,
        build_lock, in_game, presence_unknown, offline_raid (and gpu_held), voice_gpu, disk, ram, foreign.
        Presence, leases, voice and the foreign sample apply only to plans with a GPU phase."""
        host = self.host
        if r is None and (self._run is not None or read_active(host.data_dir) is not None):
            return REFUSALS["run_active"]
        go = go_digest(host.data_dir, plan.id)
        if go is None:
            return REFUSALS["no_go"]
        try:
            now_digest, same = digest(path), load(path) == plan
        except (OSError, PlanError):
            now_digest, same = None, False
        if go != now_digest or not same:
            return REFUSALS["plan_changed"]
        if r is not None:
            r.digest = now_digest
        files = [self._input_path(i.path) for i in plan.inputs]
        if not all(f.is_file() for f in files):
            return REFUSALS["input_missing"]
        for f, i in zip(files, plan.inputs, strict=True):
            try:
                if await asyncio.to_thread(_sha256, f) != i.sha256:
                    return REFUSALS["input_changed"]
            except OSError:
                return REFUSALS["input_missing"]
        locks = set(host.locks())
        for code in ("release_lock", "build_lock"):
            if code in locks:
                return REFUSALS[code]
        gpu = any(p.quiet for p in plan.phases)
        if gpu:
            code, words = self._host_refusal()
            if code:
                return REFUSALS.get(code) or Refusal(code, words or GPU_HELD_WORDS)
            if "voice_gpu" in host.holders():
                return REFUSALS["voice_gpu"]
        try:
            disk_ok = self._disk(Path(host.root)) >= plan.disk_gib + DISK_MARGIN_GIB
        except OSError:
            disk_ok = False
        if not disk_ok:
            return REFUSALS["disk"]
        try:
            ram_ok = self._ram() >= plan.ram_gib + RAM_MARGIN_GIB
        except OSError:
            ram_ok = False
        if not ram_ok:
            return REFUSALS["ram"]
        if gpu:
            sample = self._sample_preflight(plan.id, r)
            found = await (self._race(r, sample) if r is not None else sample)
            if found is _STOPPED:
                return None                   # the run turns the stop into its refusal
            if found:
                return REFUSALS["foreign"]
        return None

    # -- the detector: one sample at a time ------------------------------------------------------------------

    async def _detect(self, make: Callable[[], Awaitable], timeout: float):
        """Runs one detector call under the lock, never beside another: a call a cancelled waiter left running is
        waited for first. _FAILED when the detector does not answer within `timeout` (real seconds)."""
        async with self._dlock:
            prev = self._inflight
            if prev is not None and not prev.done():
                await asyncio.wait({prev}, timeout=timeout)
                if not prev.done():
                    return _FAILED
            fut = asyncio.ensure_future(make())
            fut.add_done_callback(_retrieve)
            self._inflight = fut
            await asyncio.wait({fut}, timeout=timeout)
            if not fut.done():
                return _FAILED
            return fut.result()

    async def _observe_once(self) -> tuple[Finding | None, bool]:
        f = await asyncio.to_thread(self.detector.observe)
        return f, self._bad_rows() > 0

    async def _observe(self) -> tuple[Finding | None, bool]:
        """(Finding, failed). Any error, a stuck detector or rows dropped for a bad status is a failed sample:
        never clear."""
        try:
            out = await self._detect(self._observe_once, DETECT_WAIT_S)
        except Exception:
            return None, True
        return (None, True) if out is _FAILED else out

    async def _sample_preflight(self, run_id: str, r: _Run | None) -> str | None:
        """The detector's preflight (PREFLIGHT_S of samples, a fresh baseline): `foreign`, `sample_failed` or
        None. A failed sample, or rows dropped for a bad status in any of its samples, is never clear."""
        try:
            f = await self._detect(lambda: self.detector.preflight(self.clock.sleep), PREFLIGHT_S * 3)
        except Exception:
            return "sample_failed"
        if f is _FAILED:
            return "sample_failed"
        if f is not None:
            self._found(run_id, r, f)
            return "foreign"
        bad = getattr(self.detector, "preflight_bad_rows", 0)
        if (isinstance(bad, int) and bad > 0) or self._bad_rows() > 0:
            return "sample_failed"
        return None

    def _bad_rows(self) -> int:
        n = getattr(getattr(self.detector, "source", None), "bad_rows", 0)
        return n if isinstance(n, int) else 0

    def _found(self, run_id: str, r: _Run | None, f: Finding) -> None:
        if r is None or r.foreign is None or r.foreign.pids != f.pids:
            log("gpu_run_foreign", id=run_id, pids=len(f.pids), vram_mb=f.vram_mb, util=f.util)
        if r is not None:
            r.foreign = f
            r.last_found = self.clock.monotonic()

    # -- the run ---------------------------------------------------------------------------------------------

    async def _go(self, r: _Run) -> Receipt:
        cancelled = False
        try:
            self._set(r, State.PREFLIGHT)
            refusal = await self._checks(r.plan, r.path, r)
            if refusal is None and r.pending is not None:
                refusal = self._stop_refusal(*self._take(r))    # a stop before anything changed
            if refusal is not None:
                log("gpu_run_refused", id=r.plan.id, reason=refusal.code)
                raise RunRefused(refusal)
            r.went = True
            log("gpu_run_go", id=r.plan.id, attempt=r.attempt)
            try:
                try:
                    await self._body(r)
                except _End as end:
                    await self._end(r, end)
            except RunRefused as e:
                r.went = False                 # a refused pause before any phase: nothing changed
                log("gpu_run_refused", id=r.plan.id, reason=e.refusal.code)
                raise
            except asyncio.CancelledError:
                cancelled = True
                r.outcome, r.code = State.INTERRUPTED, "cancelled"
                await self._protected(self._release(r))
            except Exception as e:
                log("gpu_run_error", level=logging.WARNING, id=r.plan.id, error=type(e).__name__)
                cancelled = await self._protected(self._fallback(r))
            receipt = self._close(r)
            if cancelled:
                raise asyncio.CancelledError
            return receipt
        finally:
            r.closing = True
            r.back.set()
            if r.receipt_written or not r.went:
                with suppress(OSError):
                    clear_active(self.host.data_dir)
            else:
                log("gpu_run_active_kept", level=logging.WARNING, id=r.plan.id, attempt=r.attempt)
            if self._run is r:
                self._run = None

    async def _protected(self, work: Awaitable) -> bool:
        """Runs an end's cleanup to its finish: a second cancel cannot cut it short (the receipt and the Ollama
        start must happen). True when a cancel was absorbed."""
        fut = asyncio.ensure_future(work)
        absorbed = False
        while True:
            try:
                await asyncio.shield(fut)
                return absorbed
            except asyncio.CancelledError:
                if fut.done():
                    return True
                absorbed = True
                self.stop("shutdown")          # a hold or a wait inside the cleanup ends as the mind stopping
            except Exception as e:
                log("gpu_run_cleanup_failed", level=logging.WARNING, error=type(e).__name__)
                return absorbed

    async def _fallback(self, r: _Run) -> None:
        try:
            await self._end(r, _End(State.FAILED, "runner_error"))
        except Exception as e:
            log("gpu_run_error", level=logging.WARNING, id=r.plan.id, error=type(e).__name__)
            await self._release(r)

    async def _body(self, r: _Run) -> None:
        phases = r.plan.phases
        gpu_at = [i for i, p in enumerate(phases) if p.quiet]
        for i in range(gpu_at[0] if gpu_at else len(phases)):
            await self._phase(r, i)
        if not gpu_at:
            return
        if gpu_at[0] > 0:
            await self._recheck(r)
        if (Path(self.host.data_dir) / UNLOAD_UNCONFIRMED).exists():
            await self._loaded(r)                         # a known list may end an earlier run's marker
        await self._pause(r)
        for i in gpu_at:
            await self._prepare(r, i)
            await self._phase(r, i)
        await self._restore(r)
        r.gpu_over = True
        if r.outcome is not State.DONE:
            return                                    # anything but a clean restore ends the run here
        for i in range(gpu_at[-1] + 1, len(phases)):
            await self._phase(r, i)

    def _active_state(self, r: _Run) -> dict:
        return {"id": r.plan.id, "attempt": r.attempt, "state": str(r.state), "index": r.index,
                "phase": r.plan.phases[r.index].name if r.index is not None else None, "mode": self.host.mode,
                "owner_pid": os.getpid(), "owner_created": r.owner_created, "started": r.started, "by": r.by,
                "paused": r.paused, "ollama_stopped": r.ollama_stopped}

    def _save(self, r: _Run) -> None:
        try:
            write_active(self.host.data_dir, self._active_state(r))
        except (OSError, ValueError) as e:
            log("gpu_run_active_failed", level=logging.WARNING, id=r.plan.id, error=type(e).__name__)

    def _set(self, r: _Run, state: State, index: int | None = None) -> None:
        changed = state is not r.state
        r.state = state
        if index is not None:
            r.index = index
        self._save(r)
        if changed and self._on_state is not None:
            try:
                self._on_state(state)
            except Exception as e:
                log("gpu_run_hook_failed", level=logging.WARNING, id=r.plan.id, error=type(e).__name__)

    # -- stops -----------------------------------------------------------------------------------------------

    def _take(self, r: _Run) -> tuple[str, str] | None:
        stop, r.pending = r.pending, None
        r.wake.clear()
        return stop

    def _halt(self, r: _Run) -> None:
        """Before every side effect: a pending stop ends the body here."""
        if r.pending is not None:
            reason, code = self._take(r)
            if reason in ("login", "discord"):
                r.quiet_end = self.clock.monotonic()
            raise _End(_STOP_STATE[reason], code)

    async def _race(self, r: _Run, aw: Awaitable, *, down_only: bool = False):
        """Awaits `aw` unless a stop comes first (with down_only, only the mind stopping): then _STOPPED and the
        work is cancelled (a detector sample it started still finishes, alone)."""
        task = asyncio.ensure_future(aw)
        stopped = r.down.is_set() if down_only else r.pending is not None
        try:
            if not stopped:
                waker = asyncio.ensure_future((r.down if down_only else r.wake).wait())
                try:
                    await asyncio.wait({task, waker}, return_when=asyncio.FIRST_COMPLETED)
                finally:
                    waker.cancel()
        except BaseException:
            task.cancel()
            raise
        if task.done():
            return task.result()
        task.cancel()
        await asyncio.wait({task})
        return _STOPPED

    async def _wait(self, r: _Run, seconds: float, feed: _Feed | None = None, *, down_only: bool = False) -> None:
        """Until `seconds` pass on the clock, the feed has events, or a stop arrives (with down_only, only the
        mind stopping)."""
        if (r.down.is_set() if down_only else r.pending is not None) or (feed is not None and feed.items):
            return
        waits = [asyncio.ensure_future(self.clock.sleep(max(seconds, 0.0))),
                 asyncio.ensure_future((r.down if down_only else r.wake).wait())]
        if feed is not None:
            waits.append(asyncio.ensure_future(feed.ready.wait()))
        try:
            await asyncio.wait(waits, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for w in waits:
                w.cancel()

    async def _host_call(self, r: _Run, name: str, call: Callable[[], Awaitable]) -> tuple[bool, object]:
        """A host call bounded by host_wait_s: (True, its value), or (False, `<name>_timeout` / `<name>_error`)."""
        try:
            return True, await asyncio.wait_for(call(), self.host_wait_s)
        except TimeoutError:
            code = f"{name}_timeout"
        except Exception:
            code = f"{name}_error"
        log("gpu_run_host_failed", level=logging.WARNING, id=r.plan.id, call=name, code=code)
        return False, code

    # -- phases ----------------------------------------------------------------------------------------------

    async def _phase(self, r: _Run, i: int) -> None:
        ph = r.plan.phases[i]
        self._halt(r)
        r.phase_t0, r.phase_peak = self.clock.monotonic(), None
        try:
            proc = await self._start_phase(ph, run_dir=r.run_dir, base_env=self._base_env or os.environ)
        except Exception as e:
            log("gpu_run_spawn_failed", level=logging.WARNING, id=r.plan.id, phase=ph.name,
                error=type(e).__name__)
            r.index = i
            self._phase_end(r, "spawn_failed")
            raise _End(State.FAILED, "spawn") from None
        r.proc, r.ran = proc, True
        self._set(r, State.RUNNING, i)
        feed = _Feed()
        pump = asyncio.create_task(self._pump(proc, feed), name=f"gpu-run-events-{r.plan.id}")
        try:
            await self._watch(r, ph, proc, feed)
        finally:
            pump.cancel()
            await asyncio.wait({pump})
        r.proc, r.frozen, r.suspended, r.thaw_fails, r.thaw_since = None, None, False, 0, None
        proc.close()
        self._phase_end(r, "done")

    @staticmethod
    async def _pump(proc: PhaseProc, feed: _Feed) -> None:
        try:
            async for ev in proc.events():
                feed.put(ev)
        except Exception:
            feed.put({"type": "error", "code": "bad_event"})
        feed.put(None)

    async def _watch(self, r: _Run, ph: Phase, proc: PhaseProc, feed: _Feed) -> None:
        """Until the phase exits with `done` (returns) or ends otherwise (raises _End). A GPU phase is sampled
        every WATCH_S; a CPU phase with ram_watch has its RAM watched; past its deadline it is ended."""
        ram = RamWatch(proc) if ph.ram_watch and not ph.quiet else None
        deadline = r.phase_t0 + deadline_min(ph) * 60.0
        tick = self.clock.monotonic()
        done = False
        while True:
            self._halt(r)
            now = self.clock.monotonic()
            if now >= deadline:
                raise _End(State.FAILED, "phase_deadline")
            if now >= tick:
                tick = now + WATCH_S
                if ph.quiet:
                    await self._race(r, self._gpu_sample(r, ph, proc))
                    self._halt(r)
                elif ram is not None:
                    self._ram_tick(r, ph, ram)
            for ev in feed.take():
                if ev is None:
                    rc = await self._exit(proc)
                    if rc is None:
                        raise _End(State.FAILED, "no_exit")
                    if rc != 0:
                        raise _End(State.FAILED, _exit_code(rc))
                    if not done:
                        raise _End(State.FAILED, "no_done")
                    return
                done = self._event(r, ph, ev) or done
            await self._wait(r, min(tick, deadline) - self.clock.monotonic(), feed)

    async def _exit(self, proc: PhaseProc) -> int | None:
        for _ in range(int(EXIT_WAIT_S / 0.05)):
            if proc.returncode is not None:
                return proc.returncode
            await asyncio.sleep(0.05)
        return proc.returncode

    def _event(self, r: _Run, ph: Phase, ev: dict) -> bool:
        kind = ev.get("type")
        if kind == "error":
            raise _End(State.FAILED, ev["code"])
        if kind == "checkpoint":
            path = ev.get("path")
            r.checkpoint = path if isinstance(path, str) and _CKPT.fullmatch(path) else None
        elif kind == "done":
            r.outputs.update({f"{ph.name}/{k}": v for k, v in ev["outputs"].items() if _NAME.fullmatch(k)})
            r.metrics.update({f"{ph.name}/{k}": float(v) for k, v in ev["metrics"].items() if _NAME.fullmatch(k)})
            return True
        return False

    def _ram_tick(self, r: _Run, ph: Phase, ram: RamWatch) -> None:
        try:
            what = ram.tick(self._available())
        except OSError:
            return
        if what:
            log("gpu_run_ram", id=r.plan.id, phase=ph.name, action=what)

    async def _gpu_sample(self, r: _Run, ph: Phase, proc: PhaseProc) -> None:
        """One watch of a running GPU phase: the detector (a Finding ends it as foreign), /api/ps against the mode's
        models (any other load ends it as foreign), and the VRAM peak. A failed sample of either (a model list
        that is not known counts) suspends this phase's tree, once per process, until a good one; CLEAR_S of
        failed samples end the run as foreign."""
        f, failed = await self._observe()
        if f is not None:
            self._found(r.plan.id, r, f)
            raise _End(State.FOREIGN_ABORT, "foreign")
        extra = await self._foreign_models(r, r.allowed)
        if extra:
            self._found(r.plan.id, r, Finding((), sum(m.get("size_vram", 0) for m in extra) >> 20, 0.0, False))
            raise _End(State.FOREIGN_ABORT, "foreign_model")
        blind = frozenset({"detector"} if failed else ()) | frozenset({"ollama"} if extra is None else ())
        now = self.clock.monotonic()
        if blind:
            r.blind_by |= blind
            if r.blind_since is None:
                r.blind_since = now
            elif now - r.blind_since >= CLEAR_S:
                raise _End(State.FOREIGN_ABORT, "sample_failed")
            if r.frozen is not proc or not r.suspended:   # a suspend that froze nothing is tried again
                first = r.frozen is not proc
                if first:
                    r.frozen, r.thaw_fails, r.thaw_since = proc, 0, None
                with suppress(Exception):
                    r.suspended = bool(proc.suspend())
                if first or r.suspended:
                    log("gpu_run_blind", id=r.plan.id, phase=ph.name, suspended=int(r.suspended))
        else:
            r.foreign = None
            if r.blind_since is not None:
                r.blind_since, r.blind_by = None, frozenset()
                log("gpu_run_seen", id=r.plan.id, phase=ph.name)
            if r.frozen is proc:
                self._thaw(r, ph, proc)
        mem = await asyncio.to_thread(self._gpu)
        if mem:
            r.vram_peak = max(r.vram_peak or 0, mem[0])
            r.phase_peak = max(r.phase_peak or 0, mem[0])

    def _thaw(self, r: _Run, ph: Phase, proc: PhaseProc) -> None:
        """The tree a failed sample froze, thawed once the samples are good again. A resume that thaws nothing
        leaves it frozen and is tried again at the next good sample; only a real one is logged as resumed. Still
        frozen THAW_S after the first resume that failed: the phase ends (`thaw_failed`, the full restore)."""
        if r.suspended:
            n = 0
            with suppress(Exception):
                n = proc.resume()
            if not n:
                r.thaw_fails += 1
                now = self.clock.monotonic()
                if r.thaw_since is None:
                    r.thaw_since = now
                    log("gpu_run_resume_failed", level=logging.WARNING, id=r.plan.id, phase=ph.name)
                elif now - r.thaw_since >= THAW_S:
                    raise _End(State.FAILED, "thaw_failed")
                return
            log("gpu_run_resumed", id=r.plan.id, phase=ph.name, tries=r.thaw_fails + 1)
        r.frozen, r.suspended, r.thaw_fails, r.thaw_since = None, False, 0, None

    def _phase_end(self, r: _Run, end: str) -> None:
        ph = r.plan.phases[r.index]
        ms = int((self.clock.monotonic() - r.phase_t0) * 1000)
        r.phases.append({"name": ph.name, "mode": ph.mode, "ms": ms, "end": end, "vram_peak_mb": r.phase_peak})
        log("gpu_run_phase", id=r.plan.id, phase=ph.name, state=end, ms=ms, vram_peak_mb=r.phase_peak)

    # -- the GPU section -------------------------------------------------------------------------------------

    async def _recheck(self, r: _Run) -> None:
        """Before the first GPU phase, after leading CPU work: his presence and the detector again. A change ends
        the run with nothing paused."""
        self._halt(r)
        code, _ = self._host_refusal()
        if code in PRESENCE:
            raise _End(State.LOGIN_ABORT, code)
        if code:
            raise _End(State.FAILED, code)
        if "voice_gpu" in self.host.holders():
            raise _End(State.FAILED, "voice_gpu")
        found = await self._race(r, self._sample_preflight(r.plan.id, r))
        self._halt(r)
        if found:
            raise _End(State.FOREIGN_ABORT, found)

    async def _pause(self, r: _Run) -> None:
        self._set(r, State.PAUSING)
        self._halt(r)
        r.back.clear()                                 # the GPU is the run's from here: until_back waits
        # Maybe paused from here on: a cancel while the host pauses must still find the pause to resume.
        r.paused, r.paused_at = True, self.clock.monotonic()
        self._save(r)
        answered, out = await self._host_call(r, "pause", lambda: self.host.pause(r.plan.id))
        if not answered:                               # raised or no answer: it may have paused
            raise _End(State.FAILED, str(out))
        if out:
            self._halt(r)
            return
        r.paused, r.paused_at = False, None            # refused: nothing paused, nothing to give back
        self._save(r)
        r.back.set()
        self._halt(r)                                  # a stop explains the refusal: it ends the run
        code, words = self._host_refusal()
        refusal = REFUSALS.get(code) or Refusal(code or "gpu_held", words or GPU_HELD_WORDS)
        if not r.ran:
            raise RunRefused(refusal)                  # nothing changed: a refusal, no receipt
        raise _End(State.LOGIN_ABORT if refusal.code in PRESENCE else State.FAILED, refusal.code)

    def _allowed(self, ph: Phase) -> frozenset[str]:
        return frozenset(norm(self.host.live_model if m == LIVE_MODEL else m) for m in ph.models)

    async def _prepare(self, r: _Run, i: int) -> None:
        ph = r.plan.phases[i]
        self._set(r, State.PREPARE_GPU, i)
        r.back.clear()
        self._halt(r)
        await self._sighted(r)
        allowed = self._allowed(ph)
        # The phases before's models stay the run's until Ollama no longer lists them; this phase's become the
        # run's only once it is prepared (nothing of it has run yet).
        r.leftover, r.allowed = r.leftover | r.allowed, frozenset()
        if ph.mode == "exclusive":
            if not r.ollama_stopped:
                r.ollama_stopped = r.took_ollama = True   # first: after ANY stop failure the end starts Ollama
                self._save(r)
                try:
                    await self.ollama.stop()
                except OllamaError as e:
                    raise _End(State.FAILED, e.code) from None
                r.leftover = frozenset()              # Ollama's whole tree is gone, its models with it
                self._halt(r)
            await self._room(r, ph)
            r.allowed = allowed
            return
        if r.ollama_stopped or not await self._ollama_running():
            if not await self._ollama_start(r):
                raise _End(State.FAILED, "ollama_start")
            self._halt(r)
        for m in await self._known_models(r):
            self._halt(r)
            if norm(m["name"]) not in allowed:
                with suppress(Exception):
                    await self._unload_one(m["name"])
        self._halt(r)
        loaded = await self._known_models(r)
        r.leftover &= {norm(m["name"]) for m in loaded}   # no longer listed: unloaded, no longer the run's
        extra = [m for m in loaded if norm(m["name"]) not in allowed]
        if extra:
            self._found(r.plan.id, r, Finding((), sum(m.get("size_vram", 0) for m in extra) >> 20, 0.0, False))
            raise _End(State.FOREIGN_ABORT, "foreign_model")
        r.allowed, r.leftover = allowed, r.leftover - allowed

    async def _known_models(self, r: _Run) -> list[dict]:
        """/api/ps before a GPU phase, asked up to PS_TRIES times: a model list that stays unknown starts no GPU
        work (foreign_abort `ps_failed`: the hold keeps the GPU until Ollama answers with nothing foreign)."""
        for n in range(PS_TRIES):
            loaded = await self._loaded(r)
            if loaded is not None:
                return loaded
            if n < PS_TRIES - 1:
                await self._wait(r, PS_RETRY_S)
                self._halt(r)
        log("gpu_run_ps_failed", level=logging.WARNING, id=r.plan.id, tries=PS_TRIES)
        raise _End(State.FOREIGN_ABORT, "ps_failed")

    async def _sighted(self, r: _Run) -> None:
        """No GPU phase starts while the detector is blind (a failed sample as the phase before ended): a good
        sample first, every WATCH_S. The blind clock runs on: CLEAR_S of failed samples end the run as foreign."""
        while r.blind_since is not None:
            out = await self._race(r, self._observe())
            self._halt(r)
            f, failed = out
            if f is not None:
                self._found(r.plan.id, r, f)
                raise _End(State.FOREIGN_ABORT, "foreign")
            if not failed:
                r.blind_since, r.blind_by, r.foreign = None, frozenset(), None
                log("gpu_run_seen", id=r.plan.id, phase=r.plan.phases[r.index].name)
                return
            r.blind_by |= {"detector"}
            if self.clock.monotonic() - r.blind_since >= CLEAR_S:
                raise _End(State.FOREIGN_ABORT, "sample_failed")
            await self._wait(r, WATCH_S)
            self._halt(r)

    async def _room(self, r: _Run, ph: Phase) -> None:
        """Free VRAM of at least the phase's need plus VRAM_MARGIN_GIB after Ollama stopped; else a foreign program
        (foreign_abort) or failed `vram_short`."""
        need_mb = (ph.vram_gib + VRAM_MARGIN_GIB) * 1024
        mem = None
        for n in range(VRAM_TRIES):
            mem = await asyncio.to_thread(self._gpu)
            if mem is not None and mem[1] >= need_mb:
                return
            if n < VRAM_TRIES - 1:
                await self._wait(r, VRAM_RETRY_S)
                self._halt(r)
        out = await self._race(r, self._observe())
        self._halt(r)
        f, failed = out
        if f is not None:
            self._found(r.plan.id, r, f)
            raise _End(State.FOREIGN_ABORT, "foreign")
        if failed:
            raise _End(State.FOREIGN_ABORT, "sample_failed")
        raise _End(State.FAILED, "vram_short" if mem is not None else "vram_unread")

    # -- Ollama ----------------------------------------------------------------------------------------------

    async def _ollama_running(self) -> bool:
        try:
            return bool(await self.ollama.running())
        except Exception:
            return False

    async def _ollama_start(self, r: _Run) -> bool:
        """Ollama started, one retry; True when it answers."""
        for _ in range(OLLAMA_START_TRIES):
            try:
                await self.ollama.start()
            except Exception as e:
                log("gpu_run_ollama_start_failed", level=logging.WARNING, id=r.plan.id,
                    code=getattr(e, "code", type(e).__name__))
                continue
            r.ollama_stopped = False
            self._save(r)
            return True
        return False

    async def _loaded(self, r: _Run) -> list[dict] | None:
        """The models in /api/ps; None when that is not known (no answer, an error, a reply that is not a list).
        Ollama the run stopped and that is still down holds nothing: an empty list."""
        try:
            got = await self.ollama.loaded()
            loaded = [m for m in got if isinstance(m, dict) and isinstance(m.get("name"), str)]
        except Exception:
            if r.ollama_stopped and not await self._ollama_running():
                return []
            return None
        self._seen_unloaded(loaded)
        return loaded

    def _seen_unloaded(self, loaded: list[dict]) -> None:
        """A known /api/ps that lists none of the models an unload_unconfirmed marker names ends that marker
        (one that names none, or cannot be read, stays for the console's clear)."""
        path = Path(self.host.data_dir) / UNLOAD_UNCONFIRMED
        if not path.exists():
            return
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        models = raw.get("models") if isinstance(raw, dict) else None
        if not isinstance(models, list) or not models or not all(isinstance(m, str) for m in models):
            return
        if {norm(m) for m in models} & {norm(m["name"]) for m in loaded}:
            return
        with suppress(OSError):
            path.unlink()
            log("gpu_run_marker_cleared", marker="unload_unconfirmed", existed=1, by="ps")

    def _not_foreign(self) -> frozenset[str]:
        bot = getattr(self.host, "bot_chat_model", None)
        return frozenset({norm(bot)}) if isinstance(bot, str) and bot else frozenset()

    async def _foreign_models(self, r: _Run, allowed: frozenset[str], *, bot_ok: bool = False) -> list[dict] | None:
        """Loaded models outside `allowed`, or None when the model list is not known (never "none loaded"). While
        a phase is prepared or runs every other load is foreign (the spec: G5 quiets mod-ollama-chat for the run);
        in the hold and the restore's check (`bot_ok`) its model is not."""
        loaded = await self._loaded(r)
        if loaded is None:
            return None
        skip = allowed | (self._not_foreign() if bot_ok else frozenset())
        return [m for m in loaded if norm(m["name"]) not in skip]

    async def _unload_own(self, r: _Run, *, keep_live: bool) -> bool:
        """The run's own models that Ollama lists, unloaded: the current phase's and any an earlier phase left
        (`leftover`). Only a listed model is ever unloaded: a request for one Ollama does not hold could load it.
        True when confirmed (the list known and every unload answered); False ("unconfirmed") otherwise."""
        live = norm(self.host.live_model)
        own = {n for n in r.allowed | r.leftover if not (keep_live and n == live)}
        if not own:
            return True
        loaded = await self._loaded(r)
        if loaded is None:
            return False
        ok = True
        for m in loaded:
            if norm(m["name"]) in own:
                try:
                    await self._unload_one(m["name"])
                except Exception:
                    ok = False
        return ok

    async def _unload_one(self, name: str) -> None:
        """One unload request per model at a time: one still in flight (its caller was cancelled: a stop, a
        bound) is awaited, never sent again beside it, since a second could reach Ollama after the first
        unloaded the model. Cancelling the caller never cancels the request."""
        key = norm(name)
        task = self._unloading.get(key)
        if task is None or task.done():
            task = asyncio.ensure_future(self.ollama.unload(name))
            self._unloading[key] = task
            task.add_done_callback(lambda t, k=key: self._unload_done(k, t))
        await asyncio.shield(task)

    def _unload_done(self, key: str, task: asyncio.Task) -> None:
        if self._unloading.get(key) is task:
            del self._unloading[key]
        _retrieve(task)

    async def _unload_bounded(self, r: _Run, *, keep_live: bool) -> bool:
        """_unload_own within unload_wait_s (real): past it no further unload is sent, and it is unconfirmed."""
        try:
            return await asyncio.wait_for(self._unload_own(r, keep_live=keep_live), self.unload_wait_s)
        except TimeoutError:
            log("gpu_run_unload_timeout", level=logging.WARNING, id=r.plan.id, s=round(self.unload_wait_s, 1))
            return False

    async def _unload_handed(self, r: _Run, *, keep_live: bool) -> None:
        """The run's own models at a hand-back (his login, post or Free GPU) or in the last resort: one bounded
        listed-only unload, so his hand-over is never held up; while his Free GPU stands (keep_live False) it is
        tried again within FREE_GPU_UNLOAD_S until another stop comes. Unconfirmed: the receipt's metric
        `restore/unload_unconfirmed` and the marker `unload_unconfirmed.json` (health FAILs)."""
        deadline = self.clock.monotonic() + FREE_GPU_UNLOAD_S
        while True:
            if await self._unload_bounded(r, keep_live=keep_live):
                return
            if keep_live or r.pending is not None or self.clock.monotonic() >= deadline:
                break
            await self._wait(r, UNLOAD_RETRY_S)
        self._unconfirmed(r, keep_live=keep_live)

    def _unconfirmed(self, r: _Run, *, keep_live: bool) -> None:
        """The run's own models are not known to be unloaded: the receipt's metric and the marker, which names
        them (a later /api/ps that lists none of them ends it)."""
        live = norm(self.host.live_model)
        own = sorted(n for n in r.allowed | r.leftover if not (keep_live and n == live))
        log("gpu_run_unload_unconfirmed", level=logging.WARNING, id=r.plan.id, models=len(own))
        r.metrics["restore/unload_unconfirmed"] = 1.0
        self._write(UNLOAD_UNCONFIRMED, r, "unload_unconfirmed", models=own)

    # -- ends ------------------------------------------------------------------------------------------------

    def _alive(self, pid: int) -> bool:
        try:
            return bool(self._alive_fn(pid))
        except Exception:
            return True                        # unknown is not gone

    def _created(self, pid: int) -> int | None:
        try:
            return self._created_fn(pid)
        except Exception:
            return None

    def _survives(self, r: _Run, pid: int) -> bool:
        """The killed process itself still runs: its pid is alive with the creation time it had when killed (a
        reused pid is another process). A creation time that could not be read keeps it a survivor."""
        if not self._alive(pid):
            return False
        then = r.born.get(pid)
        now = self._created(pid) if then is not None else None
        return then is None or now is None or now == then

    async def _kill(self, r: _Run, end: str) -> None:
        """The tree killed (kill_ms). A kill that fails twice closes the job (which kills on close), keeps the
        stop's outcome and marks kill_failed; pids still alive kill_wait_s later are survivors."""
        proc, r.proc = r.proc, None
        if proc is None:
            return
        pids: frozenset[int] = frozenset()
        with suppress(Exception):
            pids = frozenset(proc.pids())
        r.born = {p: self._created(p) for p in pids}
        failed = False
        try:
            try:
                r.kill_ms = await proc.kill()
            except KillError:
                r.kill_ms = await proc.kill()
        except Exception as e:
            failed = True
            r.kill_ms, r.kill_failed = None, True
            with suppress(Exception):
                more = frozenset(proc.pids()) - pids   # before close(): afterwards the job lists nothing
                r.born.update({p: self._created(p) for p in more})
                pids |= more
            log("gpu_run_kill_failed", level=logging.WARNING, id=r.plan.id, left=getattr(e, "left", -1))
        finally:
            with suppress(Exception):
                proc.close()
            if failed:                         # nobody waits for this child: its transport is closed here,
                with suppress(Exception):      # not left to the garbage collector
                    proc.release()
        if failed and pids:
            t0 = time.monotonic()
            while any(self._survives(r, p) for p in pids) and time.monotonic() - t0 < self.kill_wait_s:
                await asyncio.sleep(0.05)
            r.survivors = frozenset(p for p in pids if self._survives(r, p))
            if r.survivors:
                log("gpu_run_survivors", level=logging.WARNING, id=r.plan.id, pids=len(r.survivors))
        r.frozen, r.suspended, r.thaw_fails, r.thaw_since = None, False, 0, None
        self._phase_end(r, end)

    async def _outlive(self, r: _Run) -> bool:
        """Survivors of a failed kill hold the GPU like a foreign program: Ollama stays down until they are gone
        (True: the end goes on). His Abort or Resume goes on at once (True). His login, post or Free GPU hands the
        GPU to the mind's own path now, Ollama started (False): his presence outweighs the pressure on the GPU.
        The mind stopping (during the wait, or the stop that caused this end) starts Ollama (no model) and marks
        the live model not restored (False): a stopping mind, or a CLI-mode run a starting mind asked to stop,
        never waits for survivors. After BLIND_HOLD_S the end goes on regardless (logged)."""
        self._set(r, State.FOREIGN_ABORT)
        t0 = self.clock.monotonic()
        while True:
            r.survivors = frozenset(p for p in r.survivors if self._survives(r, p))
            if not r.survivors:
                return True
            stop = self._take(r)
            if stop is None and r.down.is_set():   # the mind stopping caused this end: it never waits for them
                stop = ("shutdown", r.code if r.outcome is State.INTERRUPTED and r.code else "shutdown")
            if stop is not None:
                reason, code = stop
                if reason == "shutdown":
                    r.outcome, r.code = State.INTERRUPTED, code
                    if r.ollama_stopped:
                        with suppress(Exception):
                            await self._ollama_start(r)
                    self._mark(r)
                    r.handed = True
                    r.back.set()
                    return False
                if reason == "owner" and code != FREE_GPU:
                    log("gpu_run_survivors_left", level=logging.WARNING, id=r.plan.id, pids=len(r.survivors))
                    r.abort_hold = True        # his Abort wins: a foreign hold that follows goes to the restore
                    return True
                if reason in ("login", "discord"):
                    r.quiet_end = self.clock.monotonic()
                log("gpu_run_survivors_left", level=logging.WARNING, id=r.plan.id, pids=len(r.survivors))
                await self._hand_back(r, keep_live=reason != "owner")
                return False
            if self.clock.monotonic() - t0 >= BLIND_HOLD_S:
                log("gpu_run_survivors_kept", level=logging.WARNING, id=r.plan.id, pids=len(r.survivors))
                return True
            await self._wait(r, WATCH_S)

    async def _hand_back(self, r: _Run, *, keep_live: bool) -> None:
        """The GPU to the mind's own path (his login, post or Free GPU; the mind stopping): Ollama started if the
        run stopped it, else the run's own models unloaded, bounded (_unload_handed). The runner neither resumes
        nor checks the live model."""
        if r.ollama_stopped:
            if not await self._ollama_start(r):
                self._fail(r, "ollama_start")
                self._mark(r)                  # his chat cannot come back until Ollama does
        else:
            await self._unload_handed(r, keep_live=keep_live)
        r.handed = True
        r.back.set()
        if r.stop_at is not None and r.restore_ms is None:
            r.restore_ms = int((self.clock.monotonic() - r.stop_at) * 1000)

    async def _ready_for_hold(self, r: _Run) -> None:
        """Ollama up, the mind still paused (each pass of the hold unloads the run's own models)."""
        if r.ollama_stopped and not await self._ollama_start(r):
            self._fail(r, "ollama_start")

    async def _release(self, r: _Run) -> None:
        """The last resort (an exception or a cancelled task): the tree dead, Ollama up if the run stopped it,
        the mind resumed if the run paused it, and the marker unless the live model is confirmed."""
        with suppress(Exception):
            await self._kill(r, r.code or "interrupted")
        if r.ollama_stopped:
            with suppress(Exception):
                await self._ollama_start(r)
        elif not r.handed:
            with suppress(Exception):
                await self._unload_handed(r, keep_live=True)
        if r.paused and not r.handed and not r.resumed:
            answered, _ = await self._host_call(r, "resume", self.host.resume)
            r.resumed = answered
        if (r.paused or r.took_ollama) and not r.handed and r.live_gpu is not True:
            self._mark(r)
        r.back.set()

    async def _end(self, r: _Run, end: _End) -> None:
        r.outcome, r.code = end.state, end.code
        self._set(r, end.state)
        await self._kill(r, end.code)
        if r.gpu_over or (not r.paused and not r.ollama_stopped):
            r.back.set()                       # nothing of the GPU to give back
            return
        if r.survivors:
            if not await self._outlive(r):
                return
            r.last_found = r.blind_since = None    # the wait broke any streak: the hold starts its own clocks
            r.blind_by = frozenset()
        if end.state in (State.LOGIN_ABORT, State.INTERRUPTED):
            if end.state is State.LOGIN_ABORT:
                r.quiet_end = r.quiet_end or self.clock.monotonic()
            await self._hand_back(r, keep_live=True)
            return
        if end.state is State.OWNER_ABORT and end.code == FREE_GPU:
            await self._hand_back(r, keep_live=False)
            return
        if end.state is State.FOREIGN_ABORT:
            await self._ready_for_hold(r)
            if await self._hold(r):
                await self._restore(r, detector_first=False)
            return
        await self._restore(r)                  # OWNER_ABORT, FAILED: the full restore

    async def _hold(self, r: _Run) -> bool:
        """The GPU kept free and the mind paused until CLEAR_S pass with no Finding, no failed sample and no
        foreign model in Ollama. True: go on with the restore (clear; his Abort or Resume, now or during the
        survivors wait before it; or BLIND_HOLD_S with no real Finding while samples that failed keep the clear
        clock from running out, which writes the detector_blind marker). False: a stop handed the GPU to the mind's
        own path (his login, post or Free GPU) or the mind is stopping. Each pass first unloads the run's own
        models Ollama lists (bounded), so one unload that failed is tried again; an unknown list is never clear."""
        if r.abort_hold:
            r.abort_hold = False
            return True                        # his Abort or Resume during the survivors wait: the restore now
        self._set(r, State.FOREIGN_ABORT)
        last_bad = self.clock.monotonic()
        seen = next((t for t in (r.last_found, r.blind_since) if t is not None), last_bad)
        blind = r.blind_since is not None and r.last_found is None   # failed samples since `seen` already
        by = set(r.blind_by) if blind else set()
        while True:
            stop = self._take(r)
            if stop is not None:
                reason, code = stop
                if reason == "shutdown":
                    r.outcome, r.code = State.INTERRUPTED, code
                elif reason == "owner" and code != FREE_GPU:
                    return True                # his Abort or Resume: the restore now
                elif reason in ("login", "discord"):
                    r.quiet_end = self.clock.monotonic()
                await self._unload_handed(r, keep_live=reason != "owner")
                r.handed = True
                r.back.set()
                return False
            if await self._race(r, self._unload_bounded(r, keep_live=False)) is _STOPPED:
                continue
            out = await self._race(r, self._foreign_now(r))
            if out is _STOPPED:
                continue
            bad, failed = out
            now = self.clock.monotonic()
            if bad:
                seen, blind, by = now, False, set()
            if failed:
                blind = True
                by |= failed
            if bad or failed:
                last_bad = now
            elif now - last_bad >= CLEAR_S:
                return True
            if blind and now - seen >= BLIND_HOLD_S:
                self._blind(r, by)
                return True
            await self._wait(r, WATCH_S)

    def _blind(self, r: _Run, by: set[str]) -> None:
        """No good sample for BLIND_HOLD_S: the hold ends, and a marker for what was blind stays until cleared:
        detector_blind (the detector) and/or ollama_blind (/api/ps). The run's own code stays."""
        for source, rel, code in (("detector", DETECTOR_BLIND, "detector_blind"),
                                  ("ollama", OLLAMA_BLIND, "ollama_blind")):
            if source in by or (source == "detector" and not by):
                log("gpu_run_blind_hold", level=logging.WARNING, id=r.plan.id, code=code, s=int(BLIND_HOLD_S))
                r.metrics[f"restore/{code}"] = 1.0
                self._write(rel, r, code)

    async def _foreign_now(self, r: _Run) -> tuple[bool, frozenset[str]]:
        """(bad, failed): bad while anything but the desktop uses the GPU (a Finding, a foreign model in Ollama);
        failed names what could not see (`detector`: a failed sample; `ollama`: a model list that is not known),
        which is never clear."""
        f, detector_failed = await self._observe()
        failed = frozenset({"detector"} if detector_failed else ())
        if f is not None:
            self._found(r.plan.id, r, f)
            return True, failed
        extra = await self._foreign_models(r, frozenset(), bot_ok=True)
        if extra:
            self._found(r.plan.id, r, Finding((), sum(m.get("size_vram", 0) for m in extra) >> 20, 0.0, False))
            return True, failed
        if extra is None:
            failed |= {"ollama"}
        if not failed:
            r.foreign = None
        return False, failed

    async def _restore_check(self, r: _Run) -> bool:
        """A stop between restore steps. True when the restore ends here. Before the resume, his login, post or
        Free GPU hands the GPU to the mind's own path; after it, the restore finishes and the stop sets the
        outcome. His Abort or Resume never cuts the restore short: the run ends as owner_abort once it is done.
        The mind stopping ends it at once."""
        stop = self._take(r)
        if stop is None:
            return False
        reason, code = stop
        now = self.clock.monotonic()
        if reason == "shutdown":
            r.outcome, r.code = State.INTERRUPTED, code
            if not r.resumed:
                await self._hand_back(r, keep_live=True)
            r.handed = True
            r.back.set()
            return True
        if reason in ("login", "discord"):
            r.quiet_end = r.quiet_end or now
            if r.outcome is State.DONE:
                r.outcome, r.code = State.LOGIN_ABORT, code
            if r.resumed:
                r.back.set()                   # the guild is back: his hand-over may go on
                return False
            await self._hand_back(r, keep_live=True)
            return True
        if code == FREE_GPU:
            if r.outcome in (State.DONE, State.OWNER_ABORT):
                r.outcome, r.code = State.OWNER_ABORT, code
            if r.resumed:
                return False
            await self._hand_back(r, keep_live=False)
            return True
        if r.outcome is State.DONE:
            r.outcome, r.code = State.OWNER_ABORT, code
        return False

    def _fail(self, r: _Run, code: str) -> None:
        """Outcome failed with a restore code; the first restore code stands (it says why)."""
        if not (r.outcome is State.FAILED and r.code in RESTORE_CODES):
            r.outcome, r.code = State.FAILED, code

    def _write(self, rel: str, r: _Run, code: str | None = None, *, models: list[str] | None = None) -> None:
        marker = Path(self.host.data_dir) / rel
        body = {"id": r.plan.id, "attempt": r.attempt, "at": self.clock.now(), "code": code or r.code}
        if models is not None:
            body["models"] = models
        try:
            marker.parent.mkdir(parents=True, exist_ok=True)
            tmp = marker.with_name(marker.name + ".tmp")
            tmp.write_text(json.dumps(body), encoding="utf-8")
            os.replace(tmp, marker)
        except OSError as e:
            log("gpu_run_marker_failed", level=logging.WARNING, id=r.plan.id, error=type(e).__name__)

    def _mark(self, r: _Run) -> None:
        """restore_failed.json: the live model is not known to be back (the health check's FAIL)."""
        r.live_gpu = False
        self._write(RESTORE_FAILED, r)

    async def _restore(self, r: _Run, *, detector_first: bool = True) -> None:
        """The GPU back to the guild: the run's own models unloaded, the foreign check first (a Finding or a failed
        sample holds), Ollama started if stopped, the live model listed, resume, ensure_live with one retry,
        health. Only the mind stopping cuts a step short; other stops act between steps (_restore_check)."""
        self._set(r, State.RESTORING)
        t0 = r.stop_at if r.stop_at is not None else self.clock.monotonic()
        unloaded = await self._unload_bounded(r, keep_live=False)   # unconfirmed: the foreign check below holds
        if not detector_first and not unloaded:
            self._unconfirmed(r, keep_live=False)         # after the hold (his Abort, or blind): no check follows
        if detector_first:
            out = await self._race(r, self._foreign_now(r), down_only=True)
            if await self._restore_check(r):
                return
            if out is not _STOPPED and (out[0] or out[1]):
                if r.outcome is State.DONE:
                    blind = "ps_failed" if out[1] == {"ollama"} else "sample_failed"
                    r.outcome, r.code = State.FOREIGN_ABORT, "foreign" if out[0] else blind
                await self._ready_for_hold(r)
                if not await self._hold(r):
                    return
                if not await self._unload_bounded(r, keep_live=False):
                    self._unconfirmed(r, keep_live=False)   # the hold ended (his Abort, or blind) with them listed
                self._set(r, State.RESTORING)
        if r.ollama_stopped and not await self._ollama_start(r):
            self._fail(r, "ollama_start")
        if await self._restore_check(r):
            return
        try:
            listed = {norm(n) for n in await self.ollama.listed()}
        except Exception:
            listed = set()
        if norm(self.host.live_model) not in listed:
            self._fail(r, "models_dir")            # Ollama's "Model location" is not where the models are
        if await self._restore_check(r):
            return
        answered, out = await self._host_call(r, "resume", self.host.resume)
        if not answered:
            self._fail(r, str(out))
        r.resumed = True
        r.quiet_end = r.quiet_end or self.clock.monotonic()
        ok, owed = False, True
        for _ in range(2):                         # ensure_live, then one retry
            got = await self._race(r, self._host_call(r, "ensure_live", self.host.ensure_live), down_only=True)
            if got is _STOPPED:
                await self._restore_check(r)
                return
            if got[0] and got[1] is None:          # his own Free GPU stands: no live model is owed
                owed = False
                break
            if got[0] and got[1]:
                ok = True
                break
            if r.pending is not None and r.pending[0] == "owner" and r.pending[1] == FREE_GPU:
                await self._restore_check(r)   # his Free GPU took the GPU back: no live model is owed
                r.handed = True
                r.back.set()
                return
        r.restore_ms = int((self.clock.monotonic() - t0) * 1000)
        if ok:
            r.live_gpu = True
            with suppress(OSError):
                (Path(self.host.data_dir) / RESTORE_FAILED).unlink(missing_ok=True)
        elif owed:
            self._fail(r, "restore_failed")
            self._mark(r)
        log("gpu_run_restored", id=r.plan.id, ms=r.restore_ms, live_gpu=int(ok), owed=int(owed))
        r.back.set()
        got = await self._race(r, self._host_call(r, "health", self.host.health), down_only=True)
        if got is not _STOPPED:
            answered, value = got
            if not answered:                   # a health check that fails is noted; the restore stands
                r.metrics["restore/health_timeout" if str(value).endswith("_timeout") else "restore/health_error"] = 1.0
            elif isinstance(value, int) and not isinstance(value, bool):
                r.metrics["restore/health_fail_new"] = float(value)
        await self._restore_check(r)

    # -- the receipt -----------------------------------------------------------------------------------------

    def _close(self, r: _Run) -> Receipt:
        r.closing = True
        self._set(r, r.outcome)
        outcome = _OUTCOME[r.outcome]
        if r.outcome is State.OWNER_ABORT and r.code == FREE_GPU:
            outcome = "stopped_by_owner"
        now = self.clock.monotonic()
        quiet = 0.0 if r.paused_at is None else max((r.quiet_end or now) - r.paused_at, 0.0)
        receipt = Receipt(
            id=r.plan.id, attempt=r.attempt, track=r.plan.track, digest=r.digest, outcome=outcome, code=r.code,
            started=r.started, ended=self.clock.now(), phases=list(r.phases), quiet_s=round(quiet, 3),
            vram_peak_mb=r.vram_peak, last_checkpoint=r.checkpoint, outputs=dict(r.outputs),
            metrics=dict(r.metrics), kill_ms=r.kill_ms, restore_ms=r.restore_ms, live_gpu=r.live_gpu, by=r.by,
            kill_failed=r.kill_failed)
        try:
            write_receipt(self.host.data_dir, receipt, self._conn)
            r.receipt_written = True
        except (OSError, ValueError, sqlite3.Error) as e:
            log("gpu_run_receipt_failed", level=logging.WARNING, id=r.plan.id, error=type(e).__name__)
        log("gpu_run_end", id=r.plan.id, attempt=r.attempt, outcome=outcome, code=r.code or "-",
            kill_failed=int(r.kill_failed))
        return receipt
