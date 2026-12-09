"""GPU runs in the mind: the `gpu_run` control op, the run's place in the arbiter's preempt and in
the GPU pause's hooks, the shutdown drain, and the recovery at the next start. Stdlib only.

attach(app) runs last in MindApp's construction, after every arbiter.set_preempt caller (the
night's, the booth's, his Render selfies run's), so GpuRuns.preempt wraps them all.

A run starts only from his go: `{"action": "go", "id", "digest"}` names the plan and the digest
the console showed him; a plan that changed since is `plan_changed` and nothing is recorded. The
go is recorded (ledger.record_go) and the runner takes the plan as a task at once, so the run is
under way (active_id names it) through its one preflight: his Abort, Free GPU, login or post then
stops it, and the preflight turns that stop into its refusal with nothing changed. The go is
answered when the task leaves its preflight (`started`) or refuses (its code and fixed words); a
refusal later, at the pause, shows in `status`. Nothing here schedules a run.

His stops reach the runner through the mind's own paths:
- his WoW login: GpuControl's resume hook (`login`) when the run holds the pause, and this
  preempt whenever "human" holds the arbiter's lease (a login while nothing was paused); the
  hand-over then waits up to PREEMPT_WAIT_S for the GPU to come back before it preloads;
- his Discord post: the resume hook (`discord`); the Discord lease's hand-over waits the same way;
- his Resume and his Abort: `owner` (outcome owner_abort, the full restore);
- his Free GPU press: GpuControl's free-GPU hook, `owner` with code `free_gpu` (outcome
  stopped_by_owner; the pause becomes his and stays);
- the mind stopping: the shutdown drain, `shutdown` (interrupted).
The run's own pause and resume are never stops: the preempt GpuControl's pause runs passes
straight through, and the resume reason `gpu_run` stops nothing.

When the runner hands the GPU to the mind's own path (his login, post or Free GPU: the receipt's
live_gpu is None after a pause), that path is verified here: the live model whole on the GPU
within MindHost's bound (his hand-over loads it; with no lease, MindHost loads it), or, while his
Free GPU stands, Ollama answering. Either failing writes `gputrain/restore_failed.json` (code
`handover` or `ollama_down`), which the health check FAILs on.

At the next start (recover): an `active.json` of a mind-mode run, or of a CLI run whose owner is
gone (its pid dead, or alive with a creation time other than the `owner_created` the run recorded:
a reused pid is another process), gets an `interrupted` receipt (code `crashed`). When that attempt's
receipt.json exists it is replayed instead: writing the identical receipt again completes a ledger line
or gpu_run row its write left out. active.json is cleared only once the receipt is persisted in full; a
write or replay that fails keeps it for the next start, and a receipt.json that cannot be read as that
attempt's keeps it and writes `receipt_unreadable.json` (health FAIL). An active.json that exists but
cannot be read is first moved aside and marked (`active_unreadable.json`, health FAIL; a go does the same)
unless a CLI-mode go holds cli.lock. Ollama is started in the background if it is not running
(`restore_failed.json`, code `ollama_start`, when it will not). When a stored pause named a run (the
hand-off of a mind that stopped mid-run came to this start), the live model is then confirmed
(MindHost.ensure_live), else `restore_failed.json` code `recovery`. A recovery
that breaks (or a GpuRuns that cannot be built) still ends a stored pause that names a run, never his
own, and writes `restore_failed.json` (code `recover_failed`), or `attach_failed.json` when GPU runs
could not be built at all (the next start that attaches them removes it). A CLI run whose owner is alive
is asked to stop (`gputrain/stop.request`) and waited for, CLI_STOP_WAIT_S at most (the CLI run's own
worst case, clihost.CLI_STOP_S), blocking the start. One that does not stop by then keeps the GPU: this
mind starts paused for it (a stored pause naming the run) with restore_failed.json (code cli_stop_late),
and touches Ollama only once its active.json is gone (after_cli). Its active.json is the file with its
mode (cli), owner pid, owner creation time, run id and attempt exactly; any other file is another run's,
which after_cli never writes a receipt for or removes. When its process ends without clearing it,
after_cli writes or replays its receipt by the same rule and clears it only once that succeeded. Until
after_cli is done a go is refused (run_stopping), so no run of this mind can join the CLI run's hold or
be taken for it. Meanwhile the arbiter's run_hold blocks the night, image stages and borrows whatever
his pause does (his Resume ends his pause, not this), and the model gate stays closed beside any pause
(PauseGate.hold): no live reply, embedding or preload of this mind reaches Ollama, whether his Resume, a
post or his login ended the pause, and his messages are held (talk.owed, `gpu_paused`) and answered once
the run is gone; a hand-over (after his Resume, a post or his login) waits for the run before it takes
the arbiter's lock (before_hand_over), CLI_HANDOVER_WAIT_S at most, and past that makes no Ollama call
(CliStillStopping); his Free GPU pauses at once and unloads nothing beside the run. Otherwise a stored
pause that names a run ends at the start, even while an active.json stays for its receipt (the pause
held for a late CLI run ends in after_cli); his own Free GPU, which names none, stays.

Logs carry ids, codes and counts only, never a plan's text or a process name."""
from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import re
import sqlite3
import time
from datetime import datetime
from pathlib import Path

from leeroy_mind.gpucontrol import KEY, RUN_STOPPING, attempt_value
from leeroy_mind.gputrain.clihost import CLI_STOP_S
from leeroy_mind.gputrain.foreign import Detector, PdhSource
from leeroy_mind.gputrain.host import MindHost
from leeroy_mind.app import AlreadyRunning, InstanceLock
from leeroy_mind.gputrain.ledger import (ACTIVE, ACTIVE_UNREADABLE, ATTACH_FAILED, CLI_LOCK, DETECTOR_BLIND, PLANS,
                                         RECEIPT_UNREADABLE, RESTORE_FAILED, RUNS, STOP, Receipt, clear_active,
                                         go_digest, plans, read_active, read_marker, record_go, set_aside_active,
                                         write_receipt)
from leeroy_mind.gputrain.plan import ID_RE, Check, Plan, PlanError, digest, load, preview, quiet_min
from leeroy_mind.gputrain.procs import Ollama, commit_headroom_gib, free_disk_gib, process_created
from leeroy_mind.gputrain.runner import (DISK_MARGIN_GIB, FREE_GPU, HOST_WAIT_S, OLLAMA_BLIND, PRESENCE,
                                         RAM_MARGIN_GIB, REFUSALS, RESTORE_WAIT_S, UNLOAD_UNCONFIRMED, Refusal,
                                         Runner, RunRefused, State)
from leeroy_mind.llm.client import GpuPaused
from leeroy_mind.logs import log
from leeroy_mind.nightly.gpu import PREEMPT_TIMEOUT
from leeroy_mind.selfies.job import pid_alive

PREEMPT_WAIT_S = 25.0   # a hand-over waits this long for the run to give the GPU back (PREEMPT_TIMEOUT is 30)
CLI_STOP_WAIT_S = CLI_STOP_S  # a start waits this long for a live CLI run to stop: its worst case (clihost)
CLI_END_POLL_S = 1.0    # past that, a started mind looks this often for the CLI run's active.json to go
CLI_LATE = "cli_stop_late"  # restore_failed.json's code while a CLI run outlives CLI_STOP_WAIT_S
# A hand-over that comes while that CLI run is still giving the GPU back waits this long for it, inside the
# arbiter's own PREEMPT_TIMEOUT with room for the preempts it wraps; past it no Ollama call is made.
CLI_HANDOVER_WAIT_S = PREEMPT_TIMEOUT - 10.0
CLI_STILL_STOPPING = "cli_still_stopping"
CLI_HOLDER = "gpu_run_cli"  # the arbiter's run_hold while a late CLI-mode run still holds the GPU
CLI_PENDING = Refusal("run_stopping", RUN_STOPPING)  # a go before after_cli is done
CLI_FILE = ("mode", "owner_pid", "owner_created", "id", "attempt")  # what names the late CLI run's active.json
OLLAMA_TRIES = 2
SHAPES = {"plans": {"action"}, "status": {"action"}, "abort": {"action"}, "show": {"action", "id"},
          "go": {"action", "id", "digest"}, "veto": {"action", "guid", "on"}, "clear": {"action", "marker"}}
MARKERS = {"detector_blind": DETECTOR_BLIND, "restore_failed": RESTORE_FAILED, "ollama_blind": OLLAMA_BLIND,
           "unload_unconfirmed": UNLOAD_UNCONFIRMED, "receipt_unreadable": RECEIPT_UNREADABLE,
           "active_unreadable": ACTIVE_UNREADABLE}
UNAVAILABLE = "The mind is stopping: GPU runs are unavailable."
NO_PLAN = "There is no plan with that id."
BAD_PLAN = "This plan cannot be read: prepare it again."
NO_RUN = "No GPU run is active."
VETO_LATER = "Identity vetoes come with the photo identity track."
# clear of receipt_unreadable (code replay_failed) while that run's active.json stays: only a saved receipt ends it
RECEIPT_PENDING = ("A crashed GPU run's receipt is not saved yet, so its active.json stays and every go and release "
                   "waits. Restart the mind: each start saves it again, and this ends once one does. If it keeps "
                   "failing, ask Claude to look at that run's receipt.")
_ID = re.compile(ID_RE)
_HEX = re.compile(r"[0-9a-f]{64}")


class CliStillStopping(GpuPaused):
    """A hand-over gave up waiting for a late CLI-mode run (CLI_HANDOVER_WAIT_S): it made no Ollama call.
    A GpuPaused, so an offline raid's, Discord's or voice's hand-over is an interruption, as for his pause
    (the raid waits with offline_raid_waiting, spending no attempt), never a failure."""


def arguments(args) -> dict:
    """A gpu_run action's arguments, exactly; ValueError otherwise."""
    if not isinstance(args, dict) or args.get("action") not in SHAPES or set(args) != SHAPES[args["action"]]:
        raise ValueError("gpu_run needs action: plans, status or abort; show {id}; go {id, digest}; "
                         "veto {guid, on}; clear {marker}")
    action = args["action"]
    if "id" in args and not (isinstance(args["id"], str) and _ID.fullmatch(args["id"])):
        raise ValueError("gpu_run: id is a plan's id")
    if action == "go" and not (isinstance(args["digest"], str) and _HEX.fullmatch(args["digest"])):
        raise ValueError("gpu_run go: digest is the plan's sha256, 64 lowercase hex")
    if action == "veto" and (type(args["guid"]) is not int or not 0 < args["guid"] < 1 << 32
                             or type(args["on"]) is not bool):
        raise ValueError("gpu_run veto: guid is a member's guid, on is true or false")
    if action == "clear" and args["marker"] not in MARKERS:
        raise ValueError("gpu_run clear: marker is " + ", ".join(sorted(MARKERS)))
    return dict(args)


def _refused(refusal: Refusal) -> dict:
    return {"ok": False, "error": refusal.code, "message": refusal.words}


def _gib(value: float) -> str:
    return f"{value / 1024:.1f} TB" if value >= 1024 else f"{value:.0f} GB"


def machine_checks(host, plan: Plan) -> list[Check]:
    """The preview's checks of this machine, taken now: no release or build lock, the free disk on the
    host's root and the memory headroom the plan needs (the CLI's preview shows them too)."""
    out = []
    locks = host.locks()
    out.append(Check("no release or build", not locks, ", ".join(locks)))
    root = Path(host.root)
    try:
        free = free_disk_gib(root)
        out.append(Check(f"{root.drive or 'disk'} {_gib(free)} free", free >= plan.disk_gib + DISK_MARGIN_GIB))
    except OSError:
        out.append(Check("disk", False, "unreadable"))
    try:
        ram = commit_headroom_gib()
        out.append(Check(f"memory {_gib(ram)} free", ram >= plan.ram_gib + RAM_MARGIN_GIB))
    except OSError:
        out.append(Check("memory", False, "unreadable"))
    return out


def _write_marker(data_dir: Path, rel: str, run_id: str | None, attempt: int | None, code: str, now: float) -> None:
    marker = Path(data_dir) / rel
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        tmp = marker.with_name(marker.name + ".tmp")
        tmp.write_text(json.dumps({"id": run_id, "attempt": attempt, "at": now, "code": code}), encoding="utf-8")
        os.replace(tmp, marker)
    except OSError as e:
        log("gpu_run_marker_failed", level=logging.WARNING, id=run_id or "-", error=type(e).__name__)


class GpuRuns:
    """The mind's GPU runs: one runner (make_runner builds it on the MindHost), the op, the hooks."""
    arguments = staticmethod(arguments)

    def __init__(self, app, *, host: MindHost | None = None, ollama=None):
        self.app = app
        self.data_dir = Path(app.data_dir)
        self.host = host or MindHost(app)
        self.ollama = ollama or Ollama(app.cfg.ollama.url)
        self.runner = self.make_runner(detector=Detector(PdhSource(), own=self._own_pids), ollama=self.ollama,
                                       clock=app.clock)
        self._prior = None          # the preempt this one wraps
        self._task: asyncio.Task | None = None
        self._task_id: str | None = None
        self._stopped: str | None = None   # the stop this mind asked of the run under way
        self._after: set[asyncio.Task] = set()
        self._planned: set[str] = set()    # plan digests already logged as gpu_run_planned
        self._last_refusal: dict | None = None  # the run's own preflight refused the last go
        self._recovered: dict | None = None
        self._went: asyncio.Event | None = None  # the run under way passed its own preflight
        self._gpu_plan = False
        self._past_gpu = False      # the run under way reached its restore: its GPU part is over
        self._closing = False
        self.ollama_owed = False    # a recovered run may have left Ollama stopped
        self._verify_live = False   # a recovered run's pause was ended: the live model is checked too
        self._created = process_created  # a CLI owner's creation time (recover tells a reused pid apart)
        self._cli_late: dict | None = None  # a CLI run that outlived CLI_STOP_WAIT_S at start (after_cli)

    def make_runner(self, **kw) -> Runner:
        kw.setdefault("conn", self.app.store.conn)
        hook = kw.pop("on_state", None)

        def on_state(state: State) -> None:
            self._state(state)
            if hook is not None:
                hook(state)
        return Runner(self.host, on_state=on_state, **kw)

    def _state(self, state: State) -> None:
        """The run left its own preflight: the go is answered, and a GPU plan's clean detector samples
        end a detector_blind marker. Its restore marks its GPU part over."""
        if state is State.RESTORING:
            self._past_gpu = True
        went = self._went
        if state is State.PREFLIGHT or state is State.PLANNED or went is None or went.is_set():
            return
        went.set()
        if self._gpu_plan and (self.data_dir / DETECTOR_BLIND).exists():
            (self.data_dir / DETECTOR_BLIND).unlink(missing_ok=True)
            log("gpu_run_marker_cleared", marker="detector_blind", existed=1, by="preflight")

    def _own_pids(self) -> frozenset[int]:
        return self.runner.own_pids()

    def wire(self) -> None:
        app = self.app
        self._prior = app.arbiter._preempt
        app.arbiter.set_preempt(self.preempt)
        app.gpu.resume_hooks.append(self.on_resume)
        app.gpu.free_gpu_hooks.append(self.on_free_gpu)
        app.gpu.active_run = self.active_id
        app.arbiter.before_hand_over = self.before_hand_over
        app.register_shutdown_drain(self.close)

    # -- the run under way ---------------------------------------------------------------------------

    @property
    def active(self) -> bool:
        return self._task is not None and not self._task.done()

    def active_id(self) -> str | None:
        return self._task_id if self.active else None

    def _stop(self, reason: str, *, code: str | None = None) -> bool:
        if not self.active:
            return False
        taken = self.runner.stop(reason, code=code)
        if taken and self._stopped is None:
            self._stopped = reason
        log("gpu_run_stop", id=self._task_id, reason=reason, code=code or reason, taken=int(taken))
        return taken

    def on_resume(self, reason: str) -> None:
        """GpuControl's resume hook: his login or post stops the run; his Resume is his Abort, and with
        nothing paused (`console_idle`) only before or during the run's GPU part: in its restore or the
        CPU work after it, a clean run stays clean. The run's own resume (`gpu_run`) stops nothing."""
        if reason in ("login", "discord"):
            self._stop(reason)
        elif reason == "console" or (reason == "console_idle" and self._gpu_plan and not self._past_gpu):
            self._stop("owner")

    def on_free_gpu(self) -> None:
        """GpuControl's free-GPU hook: his Free GPU press while a run is under way."""
        self._stop("owner", code=FREE_GPU)

    async def preempt(self) -> None:
        """The arbiter's preempt, chained over the one before. It stops the run only for his login
        (the "human" lease) or a stop a resume hook already asked for, then waits for the GPU to be
        given back; otherwise (the run's own pause runs this preempt too) it passes straight on.
        The cleanup of the run's own pause never waits here: the run waits for that pause to finish
        before it acts on a stop, so that wait would be circular. His own Free GPU's cleanup waits, except
        while the run is still PAUSING under his pause (_joins_his_pause). While a late CLI-mode run still
        gives the GPU back, a hand-over has already waited for it outside the lock (before_hand_over); one
        that finds it still there under the lock ends here (CliStillStopping), before any Ollama call."""
        late = self._cli_late
        if late is not None and not self.app.gpu.paused and not self._cli_gone(late):
            log("gpu_run_cli_handover_held", level=logging.WARNING, id=late["id"] or "-", code=CLI_STILL_STOPPING,
                held=0, s=0)
            raise CliStillStopping(CLI_STILL_STOPPING)
        if self.active:
            if "human" in self.app.arbiter.holders and self._stopped is None:
                self._stop("login")
            if (self._stopped is not None and not self.app.gpu.in_cleanup(self._task_id)
                    and not self._joins_his_pause() and not await self.runner.until_back(PREEMPT_WAIT_S)):
                log("gpu_run_preempt_timeout", level=logging.WARNING, id=self._task_id, s=int(PREEMPT_WAIT_S))
        if self._prior is not None:
            await self._prior()

    def _joins_his_pause(self) -> bool:
        """The run's pause op has not closed the gate and his own pause is in force: that op joins his
        pause, takes nothing from the GPU, and the run then acts on his stop, so it cannot hand back before
        the op returns, which waits for his cleanup. Waiting for it there would be circular."""
        gpu = self.app.gpu
        return self.runner.status()["state"] == State.PAUSING and gpu.paused and gpu.run != self._task_id

    def _cli_gone(self, late: dict) -> bool:
        """The late CLI run gave the GPU back: after_cli is done, its own active.json is gone (none, or
        another run's: _cli_file), or its process provably ended (pid dead, or a creation time other than the
        one it recorded). The first to see it gone lifts the arbiter's run_hold."""
        gone = (self._cli_late is not late or not self._cli_file(read_active(self.data_dir), late)
                or not self._owner_alive(late["pid"], late["born"]))
        if gone:
            self._lift_run_hold()
        return gone

    @staticmethod
    def _cli_file(active: dict | None, late: dict) -> bool:
        """`active` is the late CLI run's own active.json: CLI mode, and the owner pid, owner creation time,
        run id and attempt it had when the start held for it, exactly. Any other file is another run's."""
        return active is not None and tuple(active.get(k) for k in CLI_FILE) == late["file"]

    def _lift_run_hold(self) -> None:
        if self.app.arbiter.run_hold == CLI_HOLDER:
            self.app.arbiter.run_hold = None
            self.app.gpu.gate.hold(False)  # open again unless a pause stands
            log("gpu_run_cli_block_lifted")

    async def before_hand_over(self) -> None:
        """The arbiter's pre-step, outside its lock: while a late CLI-mode run still gives the GPU back, a
        hand-over (a lease taken after his Resume, a post or his login) waits for it (_cli_hand_over)."""
        late = self._cli_late
        if late is not None and not self.app.gpu.paused and self.app.arbiter.holders:
            await self._cli_hand_over(late)

    async def _cli_hand_over(self, late: dict) -> None:
        """A hand-over (his Resume's or a post's next lease, his login's) while the late CLI run still has
        its active.json: wait for it outside the arbiter's lock, CLI_HANDOVER_WAIT_S at most (so his Free
        GPU, a let-go or the pause's cleanup never queue behind it). Past that, no Ollama call: his Resume or
        post gets the run's hold back, his login only waits (the gate stays held either way, so his replies
        are held, not sent), and the hand-over ends with CliStillStopping before it unloads or loads
        anything; after_cli then confirms the live model once the run is gone. The cli_stop_late marker
        stays meanwhile."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + CLI_HANDOVER_WAIT_S
        while not self._cli_gone(late):
            if loop.time() >= deadline:
                held = False
                if "human" not in self.app.arbiter.holders:
                    try:
                        held = self.app.gpu.hold_for_run(late["id"], late["attempt"])
                    except Exception as e:
                        log("gpu_run_cli_hold_failed", level=logging.WARNING, error=type(e).__name__)
                    if held:
                        late["since"] = self.app.gpu.since
                log("gpu_run_cli_handover_held", level=logging.WARNING, id=late["id"] or "-",
                    code=CLI_STILL_STOPPING, held=int(held), s=int(CLI_HANDOVER_WAIT_S))
                raise CliStillStopping(CLI_STILL_STOPPING)
            await asyncio.sleep(CLI_END_POLL_S)

    def _finished(self, task: asyncio.Task) -> None:
        if task.cancelled():
            return
        error = task.exception()
        if isinstance(error, RunRefused):
            self._last_refusal = {"code": error.refusal.code, "message": error.refusal.words}
            return
        if error is not None:
            log("gpu_run_task_failed", level=logging.WARNING, id=self._task_id, error=type(error).__name__)
            return
        receipt = task.result()
        if (self.app.stopping or self._closing or receipt.outcome == "interrupted" or receipt.live_gpu is not None
                or not self.host.took_pause):
            return
        check = asyncio.get_running_loop().create_task(self._check_hand_over(receipt),
                                                       name=f"gpu-run-handover-{receipt.id}")
        self._after.add(check)
        check.add_done_callback(self._after_done)

    def _after_done(self, task: asyncio.Task) -> None:
        self._after.discard(task)
        if not task.cancelled() and task.exception() is not None:
            log("gpu_run_handover_error", level=logging.WARNING, error=type(task.exception()).__name__)

    async def _ollama_answers(self, deadline: float) -> bool:
        loop = asyncio.get_running_loop()
        while True:
            try:
                if await self.ollama.running():
                    return True
            except Exception:
                pass
            if loop.time() >= deadline:
                return False
            await asyncio.sleep(1.0)

    async def _check_hand_over(self, receipt: Receipt) -> None:
        """The mind's own path after the runner handed the GPU to it: the live model confirmed
        (his hand-over loads it), or, while his Free GPU stands, Ollama answering."""
        loop = asyncio.get_running_loop()
        confirmed = False
        if self.app.gpu.paused:
            ok, code = await self._ollama_answers(loop.time() + RESTORE_WAIT_S), "ollama_down"
        else:
            try:
                live = await asyncio.wait_for(self.host.ensure_live(), HOST_WAIT_S)
            except Exception:
                live = False
            ok, code, confirmed = live is not False, "handover", live is True  # None: nothing owed
        if confirmed:  # only a confirmed live model ends an earlier marker; Ollama answering does not
            (self.data_dir / RESTORE_FAILED).unlink(missing_ok=True)
        if ok:
            log("gpu_run_handover", id=receipt.id, attempt=receipt.attempt, ok=1)
        else:
            _write_marker(self.data_dir, RESTORE_FAILED, receipt.id, receipt.attempt, code, self.app.clock.now())
            log("gpu_run_handover_failed", level=logging.WARNING, id=receipt.id, attempt=receipt.attempt, code=code)

    async def settled(self) -> None:
        """Until the run and the checks after it are over."""
        while True:
            pending = {t for t in (self._task, *self._after) if t is not None and not t.done()}
            if not pending:
                return
            await asyncio.wait(pending)

    async def close(self) -> None:
        """The shutdown drain: the run told the mind is stopping (it kills its tree, starts Ollama
        if it stopped it, writes its receipt) and joined; the checks after it cancelled."""
        self._closing = True
        task = self._task
        if task is not None and not task.done():
            self.runner.stop("shutdown")
            await asyncio.wait({task})
        after = tuple(self._after)
        for t in after:
            t.cancel()
        if after:
            await asyncio.gather(*after, return_exceptions=True)
        await self.host.close()

    # -- the op --------------------------------------------------------------------------------------

    def _path(self, plan_id: str) -> Path:
        return self.data_dir / PLANS / f"{plan_id}.toml"

    def _summary(self, plan: Plan, plan_digest: str) -> dict:
        gpu = [p for p in plan.phases if p.quiet]
        return {"id": plan.id, "track": plan.track, "purpose": plan.purpose, "digest": plan_digest,
                "est_min": round(sum(p.est_min for p in plan.phases), 1), "quiet_min": round(quiet_min(plan), 1),
                "vram_gib": max((p.vram_gib for p in gpu), default=0.0), "phases": len(plan.phases),
                "went": go_digest(self.data_dir, plan.id) == plan_digest}

    def _planned_once(self, plan: Plan, plan_digest: str) -> None:
        if plan_digest in self._planned:
            return
        self._planned.add(plan_digest)
        s = self._summary(plan, plan_digest)
        log("gpu_run_planned", id=plan.id, track=plan.track, est_min=s["est_min"], vram_gib=s["vram_gib"],
            quiet_min=s["quiet_min"])

    def _plans(self) -> dict:
        out = []
        for path, plan in plans(self.data_dir):
            stem = path.stem if _ID.fullmatch(path.stem) else None
            if isinstance(plan, PlanError):
                out.append({"id": stem, "error": plan.code})
                continue
            try:
                plan_digest = digest(path)
            except OSError:
                out.append({"id": stem, "error": "bad_plan"})
                continue
            self._planned_once(plan, plan_digest)
            out.append(self._summary(plan, plan_digest))
        return {"ok": True, "plans": out}

    def _checks(self, plan: Plan) -> list[Check]:
        """What the preview shows as "Checks now": the cheap ones (the go's preflight samples the GPU)."""
        out = []
        if any(p.quiet for p in plan.phases):
            code, _ = self.host.current_refusal()
            out.append(Check("offline in WoW", code not in ("in_game", "presence_unknown"),
                             "in WoW" if code == "in_game" else "presence unknown" if code else ""))
            out.append(Check("Discord quiet", code != "owner_active",
                             "the guild is answering you" if code == "owner_active" else ""))
            out.append(Check("nothing else holds the GPU", code is None or code in PRESENCE,
                             "" if code is None or code in PRESENCE else code))
        return out + machine_checks(self.host, plan)

    def _local(self, ts: float) -> datetime:
        return datetime.fromtimestamp(ts, self.app.clock.local().tzinfo)

    def _load(self, plan_id: str) -> tuple[Plan, Path, str] | dict:
        path = self._path(plan_id)
        if not path.is_file():
            return {"ok": False, "error": "no_plan", "message": NO_PLAN}
        try:
            return load(path), path, digest(path)
        except (PlanError, OSError):
            return {"ok": False, "error": "bad_plan", "message": BAD_PLAN}

    def _show(self, plan_id: str) -> dict:
        found = self._load(plan_id)
        if isinstance(found, dict):
            return found
        plan, _, plan_digest = found
        self._planned_once(plan, plan_digest)
        text = preview(plan, self._checks(plan), self.host.waits(quiet_min(plan)), local=self._local)
        return {"ok": True, **self._summary(plan, plan_digest), "preview": text}

    def _status(self) -> dict:
        return {"ok": True, **self.runner.status(), "foreign_names": self.runner.foreign_names(),
                **{name: read_marker(self.data_dir, rel) for name, rel in MARKERS.items()},
                "refused": self._last_refusal}

    def _clear(self, marker: str) -> dict:
        """His acknowledgement: the marker removed. Not a receipt_unreadable whose code is replay_failed while
        active.json stays: the receipt is still owed (every go and release waits on that active.json), and only a
        start that saves it ends both (recover); clearing would hide why. Refused in RECEIPT_PENDING's words."""
        path = self.data_dir / MARKERS[marker]
        if marker == "receipt_unreadable" and (self.data_dir / ACTIVE).exists():
            found = read_marker(self.data_dir, RECEIPT_UNREADABLE)
            if found is not None and found["code"] == "replay_failed":
                log("gpu_run_marker_kept", marker=marker, code="replay_failed")
                return {"ok": False, "error": "receipt_pending", "message": RECEIPT_PENDING}
        existed = path.exists()
        path.unlink(missing_ok=True)
        log("gpu_run_marker_cleared", marker=marker, existed=int(existed))
        return {"ok": True, "cleared": existed}

    async def _go(self, plan_id: str, given: str, by: str) -> dict:
        if self.app.stopping or self._closing:
            return {"ok": False, "error": "mind_unavailable", "message": UNAVAILABLE}
        found = self._load(plan_id)
        if isinstance(found, dict):
            return found
        plan, path, plan_digest = found
        if plan_digest != given:
            return _refused(REFUSALS["plan_changed"])
        if self._cli_late is not None:  # a late CLI run's hold: no run starts until after_cli is done
            log("gpu_run_refused", id=plan.id, reason=CLI_PENDING.code)
            return _refused(CLI_PENDING)
        if not self.active and read_active(self.data_dir) is None and (self.data_dir / ACTIVE).exists():
            self._set_aside("go")  # one that cannot be read, while no CLI-mode go holds cli.lock
        if self.active or (self.data_dir / ACTIVE).exists():
            return _refused(REFUSALS["run_active"])
        await self.host.resolve_locks()  # git, once, off the event loop
        await self.app.gpu.world_fresh()  # his presence may hang on the worldserver: a fresh answer (bounded)
        if self.app.stopping or self._closing or self.active:
            return _refused(REFUSALS["run_active"]) if self.active else {
                "ok": False, "error": "mind_unavailable", "message": UNAVAILABLE}
        self._last_refusal = None
        try:
            task = self.runner.start(plan, path, by=by)  # claims the runner now: a second go is run_active
        except RunRefused as e:
            return _refused(e.refusal)  # a loser records no go line
        try:  # only a claimed go is recorded, before the task's first step (its preflight) reads it
            record_go(self.data_dir, plan.id, plan_digest, by=by, now=self.app.clock.now())
        except BaseException:
            task.cancel()  # never ran: its claim ends with it (Runner._unclaim)
            raise
        # From here the run is under way (active_id names it): his Abort, Free GPU, login or post during
        # its own preflight stop it, and the preflight turns that stop into its refusal.
        self.host.begin(plan.id)  # before the task first runs
        self._went, self._gpu_plan = asyncio.Event(), any(p.quiet for p in plan.phases)
        self._past_gpu = False
        self._task, self._task_id, self._stopped = task, plan.id, None
        task.add_done_callback(self._finished)
        went = asyncio.ensure_future(self._went.wait())
        try:
            await asyncio.wait({task, went}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            went.cancel()
        if task.done() and not self._went.is_set():  # it ended inside its own preflight
            if task.cancelled():
                return {"ok": False, "error": "mind_unavailable", "message": UNAVAILABLE}
            error = task.exception()
            if isinstance(error, RunRefused):
                return _refused(error.refusal)
            if error is not None:
                return {"ok": False, "error": "run_error", "message": "The run could not start."}
        return {"ok": True, "started": True, "id": plan.id}

    async def action(self, args, *, by: str = "console") -> dict:
        """One gpu_run action (arguments() shapes). `by` is who said go: "console" or "cli"."""
        args = arguments(args)
        action = args["action"]
        if action == "plans":
            return self._plans()
        if action == "show":
            await self.host.resolve_locks()  # its checks read the locks: git, once, off the event loop
            await self.app.gpu.world_fresh()  # and his presence, which may hang on the worldserver
            return self._show(args["id"])
        if action == "status":
            return self._status()
        if action == "abort":
            if not self.active:
                return {"ok": False, "error": "no_run", "message": NO_RUN}
            return {"ok": True, "id": self._task_id, "stopping": self._stop("owner")}
        if action == "veto":  # the photo identity track fills it
            return {"ok": False, "error": "veto_unavailable", "message": VETO_LATER}
        if action == "clear":
            return self._clear(args["marker"])
        return await self._go(args["id"], args["digest"], by)

    # -- the next start ------------------------------------------------------------------------------

    @staticmethod
    def _alive(pid: int) -> bool:
        try:
            return bool(pid_alive(pid))
        except Exception:
            return True  # unknown is not gone

    def _owner_alive(self, pid: int, born) -> bool:
        """The CLI process that wrote active.json still runs: its pid is alive and, when active.json
        recorded its creation time (owner_created), the process on that pid has the same one (a reused
        pid is another process). A creation time that cannot be read now keeps it alive; an active.json
        without one (older code) trusts the pid alone."""
        if not self._alive(pid):
            return False
        if type(born) is not int:
            return True
        try:
            now = self._created(pid)
        except Exception:
            now = None
        return now is None or now == born

    def _ask_cli_to_stop(self, active: dict, pid: int) -> None:
        stop = self.data_dir / STOP
        try:
            stop.parent.mkdir(parents=True, exist_ok=True)
            stop.write_text(json.dumps({"by": "mind", "at": self.app.clock.now()}), encoding="utf-8")
        except OSError as e:
            log("gpu_run_cli_stop_failed", level=logging.WARNING, error=type(e).__name__)
            return
        log("gpu_run_cli_stop", id=active.get("id") if isinstance(active.get("id"), str) and _ID.fullmatch(
            active["id"]) else "-")
        deadline = time.monotonic() + CLI_STOP_WAIT_S
        born = active.get("owner_created")
        while (time.monotonic() < deadline and read_active(self.data_dir) is not None
               and self._owner_alive(pid, born)):
            time.sleep(0.1)

    def _interrupted(self, active: dict) -> bool:
        """The receipt of a run the mind (or a CLI) never ended: interrupted, code `crashed`. A receipt.json
        already written is replayed instead (_replay). True when the receipt is persisted in full (file, ledger
        line, gpu_run row), so active.json may go; False keeps it for the next start."""
        run_id, attempt = active.get("id"), active.get("attempt")
        if not (isinstance(run_id, str) and _ID.fullmatch(run_id) and type(attempt) is int and attempt >= 1):
            log("gpu_run_recovered", level=logging.WARNING, id="-", code="unreadable")
            return True
        self._recovered = {"id": run_id, "attempt": attempt}
        path = self.data_dir / RUNS / run_id / str(attempt) / "receipt.json"
        if path.exists():
            return self._replay(path, run_id, attempt)
        try:
            track = load(self._path(run_id)).track
        except (PlanError, OSError):
            track = "unknown"
        started = active.get("started")
        now = self.app.clock.now()
        started = float(started) if type(started) in (int, float) and math.isfinite(started) else now
        by = active.get("by") if active.get("by") in ("console", "cli") else "console"
        receipt = Receipt(id=run_id, attempt=attempt, track=track, digest=go_digest(self.data_dir, run_id) or "",
                          outcome="interrupted", code="crashed", started=started, ended=now, phases=[], quiet_s=0.0,
                          vram_peak_mb=None, last_checkpoint=None, outputs={}, metrics={}, kill_ms=None,
                          restore_ms=None, live_gpu=None, by=by)
        try:
            write_receipt(self.data_dir, receipt, self.app.store.conn)
        except (OSError, ValueError, sqlite3.Error) as e:
            log("gpu_run_receipt_failed", level=logging.WARNING, id=run_id, error=type(e).__name__)
            # active.json stays: the next start replays what was written, or writes it; meanwhile health FAILs
            _write_marker(self.data_dir, RECEIPT_UNREADABLE, run_id, attempt, "replay_failed", now)
            return False
        log("gpu_run_recovered", id=run_id, attempt=attempt, code="crashed")
        self._receipt_saved(run_id, attempt)
        return True

    def _replay(self, path: Path, run_id: str, attempt: int) -> bool:
        """A receipt.json the run wrote before it crashed, or whose ledger line or gpu_run row did not land:
        the identical receipt written again, which completes what is missing (write_receipt never rewrites the
        file nor repeats a line or row). True once that succeeded. A replay that fails keeps active.json for
        the next start. A file that cannot be read as this attempt's receipt changes nothing either and writes
        receipt_unreadable.json (health FAIL) for him to look at; a replay that fails writes it too, code
        `replay_failed`, since that active.json refuses every go and every release meanwhile. A replay that
        succeeds ends the marker for that attempt."""
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            receipt = Receipt(**raw) if isinstance(raw, dict) else None
            if receipt is None or receipt.id != run_id or receipt.attempt != attempt:
                raise ValueError("not this attempt's receipt")
        except (OSError, ValueError, TypeError) as e:
            log("gpu_run_recovered", level=logging.WARNING, id=run_id, attempt=attempt, code="receipt_unreadable",
                error=type(e).__name__)
            _write_marker(self.data_dir, RECEIPT_UNREADABLE, run_id, attempt, "receipt_unreadable",
                          self.app.clock.now())
            return False
        try:
            write_receipt(self.data_dir, receipt, self.app.store.conn)
        except (OSError, ValueError, sqlite3.Error) as e:
            log("gpu_run_recovered", level=logging.WARNING, id=run_id, attempt=attempt, code="replay_failed",
                error=type(e).__name__)
            _write_marker(self.data_dir, RECEIPT_UNREADABLE, run_id, attempt, "replay_failed", self.app.clock.now())
            return False
        log("gpu_run_recovered", id=run_id, attempt=attempt, code="receipt_completed")
        self._receipt_saved(run_id, attempt)
        return True

    def _receipt_saved(self, run_id: str, attempt: int) -> None:
        """That attempt's receipt is persisted in full: a receipt_unreadable marker naming it ends."""
        marker = read_marker(self.data_dir, RECEIPT_UNREADABLE)
        if marker is not None and marker["id"] == run_id and marker["attempt"] == attempt:
            (self.data_dir / RECEIPT_UNREADABLE).unlink(missing_ok=True)
            log("gpu_run_marker_cleared", marker="receipt_unreadable", existed=1, by="recover")

    def _set_aside(self, by: str) -> None:
        """An active.json that exists but cannot be read is set aside and marked (ledger.set_aside_active) when
        no run of this mind is under way and no CLI-mode go holds cli.lock (probed here: a live CLI run may be
        writing it); while one does, it is left alone and the go stays refused."""
        if self.active:
            return
        try:
            probe = InstanceLock(self.data_dir / CLI_LOCK).acquire()
        except AlreadyRunning:
            log("gpu_run_active_unreadable", level=logging.WARNING, code="cli_lock_held", by=by)
            return
        try:
            moved = set_aside_active(self.data_dir, self.app.clock.now())
        except OSError as e:
            log("gpu_run_active_unreadable", level=logging.WARNING, code="set_aside_failed", by=by,
                error=type(e).__name__)
            return
        finally:
            probe.release()
        if moved is not None:
            log("gpu_run_active_unreadable", level=logging.WARNING, code="set_aside", by=by)

    def recover(self) -> None:
        """At start, before anything serves (see the module docstring)."""
        if read_active(self.data_dir) is None and (self.data_dir / ACTIVE).exists():
            self._set_aside("recover")
        active = read_active(self.data_dir)
        if active is not None and active.get("mode") == "cli":
            pid, born = active.get("owner_pid"), active.get("owner_created")
            if type(pid) is int and pid > 0 and pid != os.getpid() and self._owner_alive(pid, born):
                self._ask_cli_to_stop(active, pid)
                active = read_active(self.data_dir)
                if active is not None and self._owner_alive(pid, born):
                    self._hold_for_cli(active, pid, born)
                    return  # its GPU and its Ollama until its active.json goes (after_cli)
                self.ollama_owed = True
        if active is not None:
            if self._interrupted(active):
                clear_active(self.data_dir)
            # else: active.json stays (its receipt not yet persisted in full); the guild still never stays
            # paused for a run's bookkeeping: the stored pause below ends either way
            self.ollama_owed = True
        run = self.app.gpu.run
        if self.app.gpu.forget_run_pause():  # the mind stopped mid-run: its drain started Ollama, or meant to
            log("gpu_run_pause_cleared", id=run)
            self._recovered = self._recovered or {"id": run, "attempt": None}
            self.ollama_owed = self._verify_live = True
        if self.ollama_owed:
            self.app.register_background(self.ensure_ollama)

    def _hold_for_cli(self, active: dict, pid: int, born) -> None:
        """A CLI-mode run still giving the GPU back after CLI_STOP_WAIT_S: this mind starts paused for it
        (a stored pause naming the run and its attempt) and touches Ollama only after the run's active.json is
        gone (after_cli). A pause restored at this start stays as it is when it is his own (it names no run);
        one naming this run and attempt (the hold a mind before this restart took for it) is adopted as this
        run's, and one naming any other run (left by a crash) is replaced by this run's, so after_cli ends
        either. restore_failed.json (code cli_stop_late) makes health FAIL meanwhile."""
        run_id = active.get("id") if isinstance(active.get("id"), str) and _ID.fullmatch(active["id"]) else None
        attempt = active.get("attempt") if type(active.get("attempt")) is int and active["attempt"] >= 1 else None
        gpu = self.app.gpu
        held = adopted = False
        try:  # an id that cannot be read still holds: a stored pause that names no run
            held = gpu.hold_for_run(run_id, attempt)
            if not held and gpu.paused and gpu.run is not None:
                if gpu.run == run_id and attempt_value(self.app.store.get_meta(KEY)) == attempt:
                    adopted = True       # this run's hold from before the restart: after_cli ends it
                else:                    # another run's, never his: ended, and this run's taken instead
                    log("gpu_run_cli_pause_replaced", id=run_id or "-", code="stale_run_pause")
                    gpu.forget_run_pause()
                    held = gpu.hold_for_run(run_id, attempt)
        except Exception as e:
            log("gpu_run_cli_hold_failed", level=logging.WARNING, error=type(e).__name__)
        _write_marker(self.data_dir, RESTORE_FAILED, run_id, attempt, CLI_LATE, self.app.clock.now())
        log("gpu_run_cli_alive", level=logging.WARNING, id=run_id or "-", held=int(held), adopted=int(adopted),
            s=int(CLI_STOP_WAIT_S))
        late = {"id": run_id, "attempt": attempt, "pid": pid, "born": born,
                "since": gpu.since if held or adopted else None, "file": tuple(active.get(k) for k in CLI_FILE)}
        self.app.register_background(self.after_cli)
        # Only once its waiter is registered (a failure before ends in _recovery_failed, nothing left behind):
        # the hand-over wait and the arbiter's block (no night, image stage or borrow until the run is gone).
        self._cli_late = late
        self.app.arbiter.run_hold = CLI_HOLDER
        self.app.gpu.gate.hold(True)  # no model request of this mind until the run is gone, whatever the pause

    async def after_cli(self) -> None:
        """After _hold_for_cli: wait for the CLI run's own active.json to go (_cli_file: none, or another
        run's, which is left alone) or its process to end without clearing it (its interrupted receipt
        written, or a receipt.json it wrote replayed, as recover does; the file is removed only once that
        succeeded, else it stays for the next start), then end the pause held for it (a pause that became
        his own stays), make sure Ollama is up and confirm the live model (ensure_ollama), and drop the
        cli_stop_late marker when nothing else replaced it. Hand-overs wait for the run meanwhile (preempt),
        and no go starts a run until all of this is done (_go: run_stopping)."""
        late = self._cli_late
        if late is None:
            return
        try:
            try:
                while True:
                    active = read_active(self.data_dir)
                    if not self._cli_file(active, late):
                        if active is not None:  # no run starts meanwhile (_go), so only a stale one
                            other = active.get("id")
                            log("gpu_run_cli_active_other", level=logging.WARNING, id=late["id"] or "-",
                                other=other if isinstance(other, str) and _ID.fullmatch(other) else "-",
                                code="stale")
                        break
                    if not self._owner_alive(late["pid"], late["born"]):  # it ended without clearing it
                        if self._interrupted(active):  # its receipt written, or the one it wrote replayed
                            clear_active(self.data_dir)
                        else:  # recover's rule: the file stays for the next start; its process is provably gone
                            log("gpu_run_cli_active_kept", level=logging.WARNING, id=late["id"] or "-",
                                attempt=late["attempt"] or 0, code="receipt_not_persisted")
                        break
                    await asyncio.sleep(CLI_END_POLL_S)
            finally:
                self._lift_run_hold()
            gpu = self.app.gpu
            if (late["since"] is not None and gpu.paused and gpu.since == late["since"]
                    and gpu.run == late["id"]):  # the hold it took (a pause that became his has no run)
                gpu.resume_now("gpu_run")
            log("gpu_run_cli_ended", id=late["id"] or "-")
            self._recovered = {"id": late["id"], "attempt": late["attempt"]}
            self.ollama_owed = self._verify_live = True
            await self.ensure_ollama()
            marker = read_marker(self.data_dir, RESTORE_FAILED)
            if marker is not None and marker.get("code") == CLI_LATE:  # nothing owed (his own Free GPU stands)
                (self.data_dir / RESTORE_FAILED).unlink(missing_ok=True)
        finally:
            self._cli_late = None

    async def ensure_ollama(self) -> None:
        """After a recovered run: Ollama started if it is not running (OLLAMA_TRIES), else the
        marker restore_failed.json (code ollama_start). When the stored pause named a run (the mind
        stopped mid-run, so the hand-off went to this start), the live model is then confirmed through
        MindHost.ensure_live, else the marker (code `recovery`)."""
        if not self.ollama_owed:
            return
        up = await self._ensure_ollama()
        verify, self._verify_live = self._verify_live, False
        if not verify or not up:
            return  # nothing to confirm, or marked ollama_start already
        try:
            live = await asyncio.wait_for(self.host.ensure_live(), HOST_WAIT_S)
        except Exception:
            live = False
        rec = self._recovered or {}
        if live is True:
            (self.data_dir / RESTORE_FAILED).unlink(missing_ok=True)
            log("gpu_run_recovered_live", id=rec.get("id") or "-", ok=1)
        elif live is False:
            _write_marker(self.data_dir, RESTORE_FAILED, rec.get("id"), rec.get("attempt"), "recovery",
                          self.app.clock.now())
            log("gpu_run_recovered_live", level=logging.WARNING, id=rec.get("id") or "-", ok=0)

    async def _ensure_ollama(self) -> bool:
        try:
            up = await self.ollama.running()
        except Exception:
            up = False
        for _ in range(0 if up else OLLAMA_TRIES):
            try:
                await self.ollama.start()
                up = True
                log("gpu_run_ollama_started", by="recovery")
                break
            except Exception as e:
                log("gpu_run_ollama_start_failed", level=logging.WARNING, code=getattr(e, "code", type(e).__name__))
        self.ollama_owed = False
        if not up:
            rec = self._recovered or {}
            _write_marker(self.data_dir, RESTORE_FAILED, rec.get("id"), rec.get("attempt"), "ollama_start",
                          self.app.clock.now())
        return up


def _recovery_failed(app, code: str, error: BaseException) -> None:
    """Recovery broke (`recover_failed`) or GPU runs could not be built (`attach_failed`): the guild must
    not start paused for a run nobody will end, so a stored pause that names a run ends (his own Free GPU
    stays). `recover_failed` writes restore_failed.json (the live model is not known to be back);
    `attach_failed` writes attach_failed.json (GPU runs could not start in this mind; the next start that
    attaches them ends it, since the op that clears markers is off meanwhile), and restore_failed.json too
    when it ended a run's pause (no GpuRuns will confirm that run's live model)."""
    log("gpu_run_recover_failed", level=logging.WARNING, code=code, error=type(error).__name__)
    run, ended = None, False
    try:
        run = app.gpu.run
        ended = app.gpu.forget_run_pause()
        if ended:
            log("gpu_run_pause_cleared", id=run)
    except Exception as e:
        log("gpu_run_pause_clear_failed", level=logging.WARNING, error=type(e).__name__)
    try:
        now = app.clock.now()
    except Exception:
        now = time.time()
    if code == "attach_failed":
        _write_marker(Path(app.data_dir), ATTACH_FAILED, run, None, code, now)
        if ended:  # a run's pause ended with no GpuRuns to confirm its live model
            _write_marker(Path(app.data_dir), RESTORE_FAILED, run, None, code, now)
    else:
        _write_marker(Path(app.data_dir), RESTORE_FAILED, run, None, code, now)


def attach(app) -> GpuRuns:
    """GPU runs in this mind: built, recovered, then wired last (after every set_preempt caller)."""
    try:
        runs = GpuRuns(app)
    except Exception as e:
        _recovery_failed(app, "attach_failed", e)
        raise  # the feature is off (features.guard), the guild is not left paused
    if (Path(app.data_dir) / ATTACH_FAILED).exists():  # an earlier start's failure: GPU runs start now
        (Path(app.data_dir) / ATTACH_FAILED).unlink(missing_ok=True)
        log("gpu_run_marker_cleared", marker="attach_failed", existed=1, by="attach")
    try:
        runs.recover()
    except Exception as e:
        _recovery_failed(app, "recover_failed", e)
    runs.wire()
    return runs
