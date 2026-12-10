"""The GPU run state machine, driven through a rig: FakeHost, FakeDetector, FakeOllama, a clock that moves only
while the run waits on it, and the real stdlib fake trainer as each phase's process. Nothing here touches the
live Ollama, the bridge, mind-data or the GPU."""
import asyncio
import gc
import hashlib
import heapq
import itertools
import json
import logging
import os
import re
import shutil
import sys
import time
import warnings
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from conftest import run
from leeroy_mind.gputrain import fake_trainer
from leeroy_mind.gputrain.foreign import CLEAR_S, Finding
from leeroy_mind.gputrain.ledger import ACTIVE, DETECTOR_BLIND, LEDGER, RESTORE_FAILED, read_active, record_go
from leeroy_mind.gputrain.plan import Input, Phase, Plan, digest, dump
from leeroy_mind.gputrain.procs import KillError, OllamaError, PhaseProc
from leeroy_mind.gputrain.runner import (BLIND_HOLD_S, DISK_MARGIN_GIB, OLLAMA_BLIND, RAM_MARGIN_GIB, REFUSALS,
                                         RESTORE_WAIT_S, THAW_S, UNLOAD_UNCONFIRMED, VRAM_MARGIN_GIB, WATCH_S,
                                         Refusal, Runner, RunRefused, State, _Run)
from leeroy_mind.selfies.job import pid_alive

from .conftest import write_plan

TRAINER = ""
LIVE = "orion:latest"
EMBED = "nomic-embed-text:latest"
REFUSAL_ORDER = ("run_active", "no_go", "plan_changed", "input_missing", "input_changed", "release_lock",
                 "build_lock", "in_game", "presence_unknown", "owner_active", "offline_raid", "voice_gpu", "disk",
                 "ram", "foreign")
LAB_WORDS = "A Training lab trial holds the GPU. Stop it in the Training tab first."
# Never in a log or a receipt: process image names, his program's model, the trainer's command, stderr text,
# event key names other than the receipt's own fields.
NAME_OR_TEXT = re.compile(r"\.exe|python|fake_trainer|trainer\d|failing|traceback|load_s|child_pid|"
                          r"someone-elses|wow", re.IGNORECASE)
# Not in a log either (the receipt keeps them by design: outputs, metrics, the last checkpoint).
LOG_ONLY = re.compile(r"ckpt|model\.bin|loss", re.IGNORECASE)


@pytest.fixture(scope="session", autouse=True)
def _trainer_copy(tmp_path_factory):
    """The stdlib trainer, run from a copy: the live guard refuses a command line naming leeroy_mind."""
    global TRAINER
    copy = tmp_path_factory.mktemp("trainer") / "fake_trainer.py"
    shutil.copyfile(fake_trainer.__file__, copy)
    TRAINER = str(copy)


# -- the rig -------------------------------------------------------------------------------------------------

class SyncClock:
    """A fake clock whose time moves only while the run waits on it: advance() first lets the run finish
    whatever real work it is doing (a spawn, a kill, a thread) and come back to a clock wait, then jumps to the
    next deadline. Sleeps and deadlines are on one timeline, so a 300 s hold is 300 s exactly."""

    def __init__(self):
        self._t = 1_800_000_000.0
        self._mono = 0.0
        self._sleepers: list[tuple[float, int, asyncio.Future]] = []
        self._seq = itertools.count()
        self.task: asyncio.Task | None = None

    def now(self) -> float:
        return self._t

    def monotonic(self) -> float:
        return self._mono

    def local(self) -> datetime:
        return datetime.fromtimestamp(self._t, timezone.utc)

    async def sleep(self, s: float) -> None:
        if s <= 0:
            await asyncio.sleep(0)
            return
        fut = asyncio.get_running_loop().create_future()
        heapq.heappush(self._sleepers, (self._mono + s, next(self._seq), fut))
        await fut

    def _waiting(self) -> bool:
        return any(not f.done() for _, _, f in self._sleepers)

    async def settle(self, limit: float = 30.0) -> None:
        t0 = time.monotonic()
        while not (self.task is not None and self.task.done()) and not self._waiting():
            if time.monotonic() - t0 > limit:
                raise AssertionError("the run never came back to a clock wait")
            await asyncio.sleep(0.002)

    async def advance(self, seconds: float) -> None:
        target = self._mono + seconds
        while True:
            await self.settle()
            self._sleepers = [s for s in self._sleepers if not s[2].done()]
            heapq.heapify(self._sleepers)
            if not self._sleepers or self._sleepers[0][0] > target + 1e-9:
                break
            when = self._sleepers[0][0]
            self._t += when - self._mono
            self._mono = when
            while self._sleepers and self._sleepers[0][0] <= when + 1e-9:
                _, _, fut = heapq.heappop(self._sleepers)
                if not fut.done():
                    fut.set_result(None)
            await asyncio.sleep(0)
        self._t += target - self._mono
        self._mono = target
        await self.settle()


class FakeHost:
    mode = "mind"

    def __init__(self, rig):
        self.rig = rig
        self.data_dir = rig.data_dir
        self.root = rig.root
        self.live_model = LIVE
        self.embedding_model = EMBED
        self.refusal_code: str | None = None
        self.refusal_words: str | None = None
        self.holder_set: frozenset[str] = frozenset()
        self.lock_list: list[str] = []
        self.paused = False
        self.pause_result = True
        self.on_pause = None
        self.ensure_live_results: list[bool] = []
        self.health_fails = 0
        self.pause_hang = False
        self.pause_raises = False
        self.ensure_live_hang = False
        self.on_ensure_live = None
        self.health_hang = False
        self.health_raises = False
        self.bot_chat_model: str | None = None
        self.calls: list[str] = []
        self.calls_until_clear: list[str] | None = None

    def _call(self, name):
        self.calls.append(name)
        self.rig.order.append(name)

    def set_refusal(self, code, words=None):
        self.refusal_code, self.refusal_words = code, words

    def refusal(self):
        return self.refusal_code, self.refusal_words

    def holders(self):
        return self.holder_set

    def locks(self):
        return list(self.lock_list)

    async def pause(self, run_id):
        self._call("pause")
        if self.on_pause:
            self.on_pause()
        if self.pause_raises:
            raise RuntimeError("pause went wrong")
        if self.pause_hang:
            self.paused = True
            await asyncio.sleep(30)
        if self.pause_result:
            self.paused = True
        return self.pause_result

    async def resume(self):
        self._call("resume")
        self.paused = False

    async def ensure_live(self):
        self._call("ensure_live")
        if self.on_ensure_live:
            await self.on_ensure_live()
        if self.ensure_live_hang:
            await asyncio.sleep(30)
        return self.ensure_live_results.pop(0) if self.ensure_live_results else True

    def waits(self, quiet_min):
        return []

    async def health(self):
        self._call("health")
        if self.health_raises:
            raise RuntimeError("health went wrong")
        if self.health_hang:
            await asyncio.sleep(30)
        return self.health_fails


class FakeDetector:
    """Findings armed for a runner state: from the first sample taken in that state until clear(), or for
    `count` samples. `fail_from` does the same with failed samples (OSError, as PDH does)."""
    FINDING = Finding((4321,), 6000, 55.0, False)

    def __init__(self, rig):
        self.rig = rig
        self.source = SimpleNamespace(bad_rows=0)
        self.baseline_mb = 0
        self.preflight_finding = False
        self.preflight_fails = False
        self.preflight_bad_rows = 0
        self.preflights = 0
        self.samples = 0
        self.sampled_in: list[str] = []
        self.slow_s = 0.0
        self.inside = 0
        self.most_inside = 0
        self._arm: tuple[str, str, int | None] | None = None   # (kind, state, count)
        self._on = False
        self._left: int | None = None
        self._kind = ""

    def finding_from(self, state, count=None):
        self._arm, self._on = ("finding", state, count), False

    def fail_from(self, state, count=None):
        self._arm, self._on = ("fail", state, count), False

    def finding_again(self):
        self._arm, self._on, self._kind, self._left = None, True, "finding", None

    def clear(self):
        was = self._on
        self._arm, self._on = None, False
        if was and self.rig.host.calls_until_clear is None:
            self.rig.host.calls_until_clear = list(self.rig.host.calls)

    async def preflight(self, sleep):
        self.preflights += 1
        self.inside += 1
        self.most_inside = max(self.most_inside, self.inside)
        try:
            if self.slow_s:
                await asyncio.to_thread(time.sleep, self.slow_s)
            if self.preflight_fails:
                raise OSError("pdh")
            return self.FINDING if self.preflight_finding else None
        finally:
            self.inside -= 1

    def observe(self):
        self.inside += 1
        self.most_inside = max(self.most_inside, self.inside)
        try:
            if self.slow_s:
                time.sleep(self.slow_s)
            return self._observe()
        finally:
            self.inside -= 1

    def _observe(self):
        self.samples += 1
        self.sampled_in.append(self.rig.state)
        if self._arm and self.rig.state == self._arm[1]:
            self._kind, _, self._left = self._arm
            self._arm, self._on = None, True
        if not self._on:
            return None
        if self._left is not None:
            self._left -= 1
            if self._left < 0:
                self.clear()
                return None
        if self._kind == "fail":
            raise OSError("pdh")
        return self.FINDING

    def names_of(self, finding):
        return ["wow.exe"]


class FakeOllama:
    url = "http://127.0.0.1:1"

    def __init__(self, rig):
        self.rig = rig
        self.calls: list[str] = []
        self.up = True
        self.models: list[dict] = []
        self.tags = {LIVE, EMBED}
        self.after_stop = None
        self.stop_error: str | None = None
        self.start_errors = 0
        self.foreign_load: str | None = None
        self.load_states: tuple[str, ...] = ("RUNNING",)
        self.unloaded: list[str] = []
        self.started_with_survivors: list[bool] = []
        self.ps_fails_in: tuple[str, ...] = ()     # /api/ps does not answer in these runner states
        self.ps_fails: int | None = None           # ... this many times (None: every time)
        self.on_running = None

    def loads_during_run(self, name, states=("RUNNING",)):
        self.foreign_load, self.load_states = name, tuple(states)

    async def stop(self):
        self.calls.append("stop")
        if self.stop_error:
            raise OllamaError(self.stop_error)
        self.up = False
        self.models = []
        if self.after_stop:
            self.after_stop()
        return 120

    async def start(self):
        self.calls.append("start")
        self.started_with_survivors.append(self.rig.surviving())
        if self.start_errors:
            self.start_errors -= 1
            raise OllamaError("start")
        self.up = True
        return 900

    async def running(self):
        if self.on_running:
            self.on_running()
        return self.up

    async def listed(self):
        if not self.up:
            raise OSError("down")
        return set(self.tags)

    async def loaded(self):
        if not self.up:
            raise OSError("down")
        if self.rig.state in self.ps_fails_in and (self.ps_fails is None or self.ps_fails > 0):
            if self.ps_fails is not None:
                self.ps_fails -= 1
            raise OSError("timed out")
        out = [dict(m) for m in self.models]
        if self.foreign_load and self.rig.state in self.load_states:
            out.append({"name": self.foreign_load, "size": 2 << 30, "size_vram": 2 << 30})
        return out

    async def unload(self, name):
        self.unloaded.append(name)
        self.models = [m for m in self.models if m["name"] != name]


def model(name):
    return {"name": name, "size": 8 << 30, "size_vram": 8 << 30}


class Proc:
    """The real PhaseProc, watched: the rig records its spawn, its end and its suspends, and can fail its kill."""

    def __init__(self, inner: PhaseProc, rig, name: str):
        self.inner, self.rig, self.name = inner, rig, name
        self.suspends = 0
        self.resumes = 0
        rig.procs.append(self)

    def __getattr__(self, item):
        return getattr(self.inner, item)

    async def events(self):
        async for ev in self.inner.events():
            yield ev
        fn = self.rig._after.pop(self.name, None)
        if fn:
            fn()

    async def kill(self):
        self.rig.seen_pids |= self.inner.pids()
        if self.rig.on_kill:
            self.rig.on_kill()
        if self.rig.kill_fails:
            self.rig.kill_fails -= 1
            raise KillError(1)
        return await self.inner.kill()

    def suspend(self):
        self.suspends += 1
        if self.rig.freeze_fails:
            self.rig.freeze_fails -= 1
            return 0                                # froze nothing
        return self.inner.suspend()

    def resume(self):
        self.resumes += 1
        if self.rig.thaw_fails:
            self.rig.thaw_fails -= 1
            return 0                                # thawed nothing
        return self.inner.resume()


class Rig:
    def __init__(self, tmp_path: Path):
        self.data_dir = tmp_path / "data"
        self.root = tmp_path / "root"
        self.root.mkdir(parents=True)
        (self.root / "inputs").mkdir()
        self.input = self.root / "inputs" / "pairs.jsonl"
        self.input.write_bytes(b"0123456789")
        self.clock = SyncClock()
        self.host = FakeHost(self)
        self.detector = FakeDetector(self)
        self.ollama = FakeOllama(self)
        self.states: list[str] = []
        self.state: str | None = None
        self.order: list[str] = []
        self.spawned: list[str] = []
        self.procs: list[Proc] = []
        self.kill_fails = 0
        self.thaw_fails = 0
        self.freeze_fails = 0
        self.spawn_error: Exception | None = None
        self.seen_pids: frozenset[int] = frozenset()
        self.survive_until: float | None = None
        self.created_value = 1
        self.on_kill = None
        self.disk_gib = 2000.0
        self.ram_gib = 64.0
        self.avail_gib = [32.0]
        self.gpu = (1500, 23000)
        self._when: dict[str, object] = {}
        self._after: dict[str, object] = {}
        self.runner = Runner(self.host, detector=self.detector, ollama=self.ollama, clock=self.clock,
                             start_phase=self._start_phase, on_state=self._on_state,
                             disk=lambda path: self.disk_gib, ram=lambda: self.ram_gib,
                             available=self._available, gpu=lambda: self.gpu, alive=self._alive,
                             created=lambda pid: self.created_value)
        self.runner.host_wait_s = 0.5
        self.runner.kill_wait_s = 0.3
        self.runner.unload_wait_s = 0.3
        self.exclusive_plan, self.path = self.make("rehearsal-1", ("hold", "exclusive", 12.0))
        self.plan = self.exclusive_plan
        self.free_plan, self.free_path = self.make("train-1", ("train", "free", 6.0))
        self.cpu_plan, self.cpu_path = self.make("export-1", ("export", "none", 0.0))
        self.lead_cpu_plan, self.lead_path = self.make("photo-1", ("curate", "none", 0.0), ("train", "exclusive", 12.0))
        self.trail_cpu_plan, self.trail_path = self.make("pref-1", ("dpo", "exclusive", 17.0),
                                                         ("export", "none", 0.0))
        self.ollama_plan, self.ollama_path = self.make("bench-1", ("bench", "ollama:<live>", 19.0))

    # -- plans
    def make(self, plan_id, *phases, args=("--steps", "3", "--every-ms", "5", "--checkpoint-every", "2"),
             go=True, inputs=None, est=60.0) -> tuple[Plan, Path]:
        sha = hashlib.sha256(self.input.read_bytes()).hexdigest()
        plan = Plan(id=plan_id, track="rehearsal", purpose="rehearse the run protocol", prepared=1_799_999_000.0,
                    inputs=(Input("inputs/pairs.jsonl", sha),) if inputs is None else inputs,
                    phases=tuple(Phase(name, gpu, est, vram, (sys.executable, TRAINER, *args))
                                 for name, gpu, vram in phases),
                    disk_gib=10.0, ram_gib=16.0, checks=("kill within 5 s on login",))
        path = write_plan(self.data_dir, plan)
        if go:
            record_go(self.data_dir, plan.id, digest(path), by="console", now=1.0)
        return plan, path

    def plan_with(self, *args) -> tuple[Plan, Path]:
        n = next(_ids)
        return self.make(f"fail-{n}", ("hold", "exclusive", 12.0), args=args)

    def path_of(self, plan) -> Path:
        return self.data_dir / "gputrain" / "plans" / f"{plan.id}.toml"

    # -- hooks
    def _on_state(self, state):
        self.state = str(state)
        self.states.append(str(state))
        if str(state) == "RUNNING" and self.procs:
            self.seen_pids |= self.procs[-1].inner.pids()
        fn = self._when.pop(str(state), None)
        if fn:
            fn()

    def when(self, state, fn):
        self._when[state] = fn

    def after_phase(self, name, fn):
        self._after[name] = fn

    def _alive(self, pid):
        if self.survive_until is not None and self.clock.monotonic() < self.survive_until:
            return True
        return pid_alive(pid)

    def surviving(self) -> bool:
        return self.survive_until is not None and self.clock.monotonic() < self.survive_until

    def all_dead(self) -> bool:
        return bool(self.seen_pids) and not any(pid_alive(p) for p in self.seen_pids)

    def _available(self):
        return self.avail_gib.pop(0) if len(self.avail_gib) > 1 else self.avail_gib[0]

    async def _start_phase(self, phase, *, run_dir, base_env):
        if self.spawn_error is not None:
            raise self.spawn_error
        self.spawned.append(phase.name)
        self.order.append(f"phase:{phase.name}")
        return Proc(await PhaseProc.start(phase, run_dir=run_dir, base_env=base_env), self, phase.name)

    # -- running
    def start(self, plan, path=None, by="console"):
        task = self.runner.start(plan, path or self.path_of(plan), by=by)
        self.clock.task = task
        return task

    async def run(self, plan, path=None, by="console", limit=6 * 3600.0):
        """The run to its end, the clock moved WATCH_S at a time; AssertionError past `limit` fake seconds."""
        if isinstance(plan, tuple):
            plan, path = plan
        task = self.start(plan, path, by)
        t0 = self.clock.monotonic()
        while not task.done():
            if self.clock.monotonic() - t0 > limit:
                task.cancel()
                raise AssertionError(f"the run did not end within {limit:g} s")
            await self.clock.advance(WATCH_S)
            if self.state == "RUNNING":
                await asyncio.sleep(0.002)          # a real trainer runs in real time: let it
        return task.result()

    def receipt_text(self) -> str:
        return "\n".join(p.read_text(encoding="utf-8")
                         for p in (self.data_dir / "gputrain" / "runs").rglob("receipt.json"))

    def receipts(self) -> list[dict]:
        return [json.loads(p.read_text(encoding="utf-8"))
                for p in sorted((self.data_dir / "gputrain" / "runs").rglob("receipt.json"))]

    # -- refusals
    def make_refuse(self, code):
        """Reset every condition to passing, then break the one that refuses with `code`."""
        (self.data_dir / ACTIVE).unlink(missing_ok=True)
        self.host.set_refusal(None)
        self.host.holder_set = frozenset()
        self.host.lock_list = []
        self.disk_gib, self.ram_gib = 2000.0, 64.0
        self.detector.preflight_finding = False
        n = next(_ids)
        self.plan, self.path = self.make(f"refuse-{n}", ("hold", "exclusive", 12.0))
        if code == "run_active":
            (self.data_dir / ACTIVE).write_text('{"id": "other-run", "state": "RUNNING"}', encoding="utf-8")
        elif code == "no_go":
            self.plan, self.path = self.make(f"nogo-{n}", ("hold", "exclusive", 12.0), go=False)
        elif code == "plan_changed":
            self.path.write_text(self.path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        elif code == "input_missing":
            self.plan, self.path = self.make(f"missing-{n}", ("hold", "exclusive", 12.0),
                                             inputs=(Input("inputs/gone.jsonl", "ab" * 32),))
        elif code == "input_changed":
            self.plan, self.path = self.make(f"changed-{n}", ("hold", "exclusive", 12.0),
                                             inputs=(Input("inputs/pairs.jsonl", "ab" * 32),))
        elif code in ("release_lock", "build_lock"):
            self.host.lock_list = [code]
        elif code in ("in_game", "presence_unknown", "owner_active", "offline_raid"):
            self.host.set_refusal(code, "GpuControl's own words")
        elif code == "voice_gpu":
            self.host.holder_set = frozenset({"voice_gpu"})
        elif code == "disk":
            self.disk_gib = self.plan.disk_gib + DISK_MARGIN_GIB - 1
        elif code == "ram":
            self.ram_gib = self.plan.ram_gib + RAM_MARGIN_GIB - 1
        elif code == "foreign":
            self.detector.preflight_finding = True


_ids = itertools.count(1)


@pytest.fixture
def rig(tmp_path):
    return Rig(tmp_path)


def go(coro):
    return run(coro)


# -- preflight -----------------------------------------------------------------------------------------------

def test_the_constants():
    assert (DISK_MARGIN_GIB, RAM_MARGIN_GIB, VRAM_MARGIN_GIB, WATCH_S, RESTORE_WAIT_S) == (50.0, 6.0, 1.5, 5.0, 60.0)
    assert [s.value for s in State] == ["PLANNED", "PREFLIGHT", "PAUSING", "PREPARE_GPU", "RUNNING", "RESTORING",
                                        "DONE", "LOGIN_ABORT", "FOREIGN_ABORT", "OWNER_ABORT", "FAILED",
                                        "INTERRUPTED"]
    assert tuple(REFUSALS) == REFUSAL_ORDER
    assert REFUSALS["in_game"] == Refusal("in_game", "Log out of WoW first: a GPU run needs the GPU.")
    assert REFUSALS["plan_changed"].words == "This plan changed after your go: it needs a new go."
    assert REFUSALS["voice_gpu"].words == "Stop the voice service first: its engines hold VRAM outside Free GPU."


def test_each_refusal_changes_nothing(rig):
    async def body():
        for code in REFUSAL_ORDER:
            rig.make_refuse(code)
            r = await rig.runner.preflight(rig.plan, rig.path)
            assert r == REFUSALS[code], code
            assert not rig.host.paused and rig.host.calls == [] and rig.ollama.calls == [] and rig.spawned == []
            assert code == "run_active" or read_active(rig.data_dir) is None
        rig.make_refuse(None)
        assert await rig.runner.preflight(rig.plan, rig.path) is None
    go(body())


def test_cpu_only_plan_needs_no_presence(rig):
    async def body():
        rig.host.refusal_code = "presence_unknown"
        rig.host.holder_set = frozenset({"voice_gpu", "offline_raid"})
        assert await rig.runner.preflight(rig.cpu_plan, rig.cpu_path) is None
    go(body())


def test_a_failed_or_partial_sample_at_preflight_refuses_as_foreign(rig):
    async def body():
        rig.detector.preflight_fails = True
        assert (await rig.runner.preflight(rig.plan, rig.path)).code == "foreign"
        rig.detector.preflight_fails = False
        rig.detector.preflight_bad_rows = 2           # any of the samples, not only the last
        assert (await rig.runner.preflight(rig.plan, rig.path)).code == "foreign"
        rig.detector.preflight_bad_rows = 0
        rig.detector.source.bad_rows = 2
        assert (await rig.runner.preflight(rig.plan, rig.path)).code == "foreign"
    go(body())


def test_another_gpu_holder_is_refused_with_gpucontrols_words(rig):                              # D1
    async def body():
        rig.host.set_refusal("gpu_held", LAB_WORDS)
        assert await rig.runner.preflight(rig.plan, rig.path) == Refusal("gpu_held", LAB_WORDS)
    go(body())


def test_a_refused_pause_is_a_refusal_with_nothing_changed(rig):                                # D1
    async def body():
        rig.host.pause_result = False
        rig.host.on_pause = lambda: rig.host.set_refusal("gpu_held", LAB_WORDS)
        with pytest.raises(RunRefused) as e:
            await rig.run(rig.exclusive_plan)
        assert e.value.refusal == Refusal("gpu_held", LAB_WORDS)
        assert rig.ollama.calls == [] and rig.spawned == [] and "resume" not in rig.host.calls
        assert read_active(rig.data_dir) is None and rig.receipts() == []
    go(body())


def test_a_run_that_fails_its_own_preflight_is_refused_without_a_receipt(rig):
    async def body():
        rig.host.lock_list = ["build_lock"]
        with pytest.raises(RunRefused) as e:
            await rig.run(rig.exclusive_plan)
        assert e.value.refusal.code == "build_lock" and rig.states == ["PREFLIGHT"]
        assert read_active(rig.data_dir) is None and rig.receipts() == [] and rig.host.calls == []
    go(body())


def test_a_plan_object_that_differs_from_its_file_is_plan_changed(rig):
    async def body():
        edited = replace(rig.exclusive_plan, purpose="something else")
        assert (await rig.runner.preflight(edited, rig.path)).code == "plan_changed"
    go(body())


# -- the planned path ----------------------------------------------------------------------------------------

def test_exclusive_run_stops_ollama_and_restores(rig):
    async def body():
        r = await rig.run(rig.exclusive_plan)
        assert rig.states == ["PREFLIGHT", "PAUSING", "PREPARE_GPU", "RUNNING", "RESTORING", "DONE"]
        assert rig.ollama.calls == ["stop", "start"] and rig.host.calls[-3:] == ["resume", "ensure_live", "health"]
        assert r.outcome == "done" and r.live_gpu is True and read_active(rig.data_dir) is None
        assert r.code == "" and r.outputs == {"hold/model.bin": "ab" * 32} and r.metrics["hold/loss"] > 0
        assert r.last_checkpoint == "ckpt-2" and r.vram_peak_mb == 1500 and r.kill_ms is None
        assert [p["name"] for p in r.phases] == ["hold"] and r.phases[0]["end"] == "done"
        assert rig.receipts()[0]["outcome"] == "done" and r.attempt == 1
        assert any('"kind": "receipt"' in line for line in
                   (rig.data_dir / LEDGER).read_text(encoding="utf-8").splitlines())
    go(body())


def test_active_json_follows_the_state_and_names_the_mode(rig):
    async def body():
        seen = {}
        rig.when("RUNNING", lambda: seen.update(read_active(rig.data_dir)))
        await rig.run(rig.exclusive_plan)
        assert seen["state"] == "RUNNING" and seen["id"] == "rehearsal-1" and seen["mode"] == "mind"
        assert seen["paused"] is True and seen["ollama_stopped"] is True and isinstance(seen["owner_pid"], int)
        assert read_active(rig.data_dir) is None
    go(body())


def test_a_second_attempt_gets_the_next_number(rig):
    async def body():
        await rig.run(rig.exclusive_plan)
        assert (await rig.run(rig.exclusive_plan)).attempt == 2
    go(body())


def test_a_cpu_only_plan_runs_without_a_pause(rig):
    async def body():
        r = await rig.run(rig.cpu_plan)
        assert r.outcome == "done" and rig.host.calls == [] and rig.ollama.calls == [] and r.quiet_s == 0
        assert rig.states == ["PREFLIGHT", "RUNNING", "DONE"]
    go(body())


def test_leading_cpu_phase_runs_before_the_pause(rig):
    async def body():
        r = await rig.run(rig.lead_cpu_plan)
        assert r.outcome == "done" and rig.order.index("phase:curate") < rig.order.index("pause")
        assert rig.states == ["PREFLIGHT", "RUNNING", "PAUSING", "PREPARE_GPU", "RUNNING", "RESTORING", "DONE"]
        assert rig.detector.preflights == 2          # checked again before the first GPU phase
    go(body())


def test_trailing_cpu_phase_runs_after_the_restore(rig):
    async def body():
        r = await rig.run(rig.trail_cpu_plan)
        assert rig.order.index("resume") < rig.order.index("phase:export") and r.outcome == "done"
        assert [p["name"] for p in r.phases] == ["dpo", "export"]
    go(body())


def test_free_mode_empties_ollama_first(rig):
    async def body():
        rig.ollama.models = [model(LIVE), model(EMBED)]
        r = await rig.run(rig.free_plan)
        assert r.outcome == "done" and sorted(rig.ollama.unloaded) == sorted([LIVE, EMBED])
        assert "stop" not in rig.ollama.calls
    go(body())


def test_ollama_mode_unloads_every_model_but_its_own(rig):
    async def body():
        rig.ollama.models = [model(LIVE), model(EMBED), model("reflection:27b")]
        r = await rig.run(rig.ollama_plan)
        assert r.outcome == "done" and sorted(rig.ollama.unloaded[:2]) == sorted([EMBED, "reflection:27b"])
        assert "stop" not in rig.ollama.calls
    go(body())


def test_own_pids_are_the_running_trees_for_the_detector(rig):
    async def body():
        seen = []
        rig.when("RUNNING", lambda: seen.append((rig.runner.own_pids(), rig.procs[0].inner.pids())))
        assert rig.runner.own_pids() == frozenset()
        await rig.run(rig.exclusive_plan)
        assert seen[0][0] and seen[0][0] == seen[0][1]
        assert rig.runner.own_pids() == frozenset()
    go(body())


def test_status_while_running(rig):
    async def body():
        seen = {}
        rig.when("RUNNING", lambda: seen.update(rig.runner.status()))
        await rig.run(rig.trail_cpu_plan)
        assert (seen["id"], seen["state"], seen["phase"], seen["index"], seen["phases"]) == \
            ("pref-1", "RUNNING", "dpo", 0, 2)
        assert seen["foreign"] is None and seen["est_left_min"] > 0 and seen["elapsed_s"] >= 0
        assert rig.runner.status()["id"] is None and rig.runner.foreign_names() == []
    go(body())


# -- his login, his post, his stop -------------------------------------------------------------------------

@pytest.mark.parametrize("reason", ["login", "discord"])
def test_login_mid_run_kills_within_five_seconds_and_starts_ollama(rig, reason):
    async def body():
        rig.plan, rig.path = rig.make(f"hang-{reason}", ("hold", "exclusive", 12.0), args=("--hang", "--child"))
        rig.when("RUNNING", lambda: rig.runner.stop(reason))
        r = await rig.run(rig.plan)
        assert (r.outcome, r.code) == ("login_abort", reason) and r.kill_ms <= 5000
        assert rig.ollama.calls[-1] == "start" and "resume" not in rig.host.calls
        assert rig.all_dead() and r.live_gpu is None
    go(body())


def test_login_between_ollama_stop_and_spawn_never_starts_the_tree(rig):                       # Review Focus 1
    async def body():
        rig.ollama.after_stop = lambda: rig.runner.stop("login")
        r = await rig.run(rig.exclusive_plan)
        assert r.outcome == "login_abort" and rig.spawned == [] and rig.ollama.calls == ["stop", "start"]
        assert "resume" not in rig.host.calls
    go(body())


def test_leading_cpu_phase_then_login_aborts_before_any_pause(rig):                            # Review Focus 1
    async def body():
        rig.after_phase("curate", lambda: rig.host.set_refusal("in_game"))
        r = await rig.run(rig.lead_cpu_plan)
        assert r.outcome == "login_abort" and r.code == "in_game" and not rig.host.paused
        assert rig.ollama.calls == [] and rig.spawned == ["curate"]
    go(body())


def test_leading_cpu_phase_then_his_post_refuses_the_gpu_part_before_any_pause(rig):          # PM ruling G5-1
    async def body():
        rig.after_phase("curate", lambda: rig.host.set_refusal("owner_active", "the host's words"))
        r = await rig.run(rig.lead_cpu_plan)
        assert (r.outcome, r.code, r.live_gpu, r.quiet_s) == ("login_abort", "owner_active", None, 0.0)
        assert not rig.host.paused and "pause" not in rig.host.calls and rig.ollama.calls == []
        assert rig.spawned == ["curate"] and read_active(rig.data_dir) is None
        assert REFUSALS["owner_active"].words == ("You're talking with the guild on Discord: a GPU run waits "
                                                  "until they've answered you.")
    go(body())


def test_leading_cpu_phase_then_a_foreign_program_aborts_before_any_pause(rig):
    async def body():
        rig.after_phase("curate", lambda: setattr(rig.detector, "preflight_finding", True))
        r = await rig.run(rig.lead_cpu_plan)
        assert r.outcome == "foreign_abort" and not rig.host.paused and rig.host.calls == []
    go(body())


def test_login_during_the_restore_lets_the_hand_over_win(rig):                                 # Review Focus 1
    async def body():
        rig.when("RESTORING", lambda: rig.runner.stop("login"))
        r = await rig.run(rig.exclusive_plan)
        assert (r.outcome, r.code) == ("login_abort", "login") and "resume" not in rig.host.calls
        assert rig.ollama.calls == ["stop", "start"] and "ensure_live" not in rig.host.calls
    go(body())


def test_login_during_a_trailing_cpu_phase_is_not_a_stop(rig):
    async def body():
        answers = []
        rig.after_phase("dpo", lambda: rig.when("RUNNING", lambda: answers.append(rig.runner.stop("login"))))
        r = await rig.run(rig.trail_cpu_plan)
        assert answers == [False] and r.outcome == "done" and rig.spawned == ["dpo", "export"]
    go(body())


def test_until_back_waits_for_the_dead_tree_and_ollama(rig):
    async def body():
        rig.plan, rig.path = rig.make("hang-back", ("hold", "exclusive", 12.0), args=("--hang",))
        got = []

        def login():
            rig.runner.stop("login")
            got.append(asyncio.ensure_future(rig.runner.until_back(10)))
        rig.when("RUNNING", login)
        await rig.run(rig.plan)
        assert await got[0] is True and rig.all_dead() and rig.ollama.up
        assert await rig.runner.until_back(0.01) is True                   # no run: nothing to wait for
    go(body())


def test_owner_abort_restores_fully(rig):
    async def body():
        rig.plan, rig.path = rig.make("hang-owner", ("hold", "exclusive", 12.0), args=("--hang",))
        rig.when("RUNNING", lambda: rig.runner.stop("owner"))
        r = await rig.run(rig.plan)
        assert (r.outcome, r.code) == ("owner_abort", "owner") and r.kill_ms <= 5000
        assert rig.host.calls[-3:] == ["resume", "ensure_live", "health"] and r.live_gpu is True
        assert rig.ollama.calls == ["stop", "start"]
    go(body())


def test_his_free_gpu_press_stops_the_run_and_keeps_the_gpu_free(rig):                         # GC3
    async def body():
        rig.plan, rig.path = rig.make("hang-free", ("bench", "ollama:<live>", 19.0), args=("--hang",))
        rig.ollama.models = [model(LIVE)]
        rig.when("RUNNING", lambda: rig.runner.stop("owner", code="free_gpu"))
        r = await rig.run(rig.plan)
        assert (r.outcome, r.code) == ("stopped_by_owner", "free_gpu")
        assert "resume" not in rig.host.calls and "ensure_live" not in rig.host.calls and rig.host.paused
        assert LIVE in rig.ollama.unloaded and rig.ollama.models == []          # its model unloaded
    go(body())


def test_the_runs_own_pause_and_resume_are_not_stops(rig):                                       # GC3
    async def body():
        with pytest.raises(ValueError):
            rig.runner.stop("gpu_run")
        rig.host.on_pause = lambda: pytest.raises(ValueError, rig.runner.stop, "pause")
        r = await rig.run(rig.exclusive_plan)
        assert r.outcome == "done" and rig.runner.stop("login") is False      # no run: nothing to stop
    go(body())


@pytest.mark.parametrize("code, expect", [(None, "shutdown"), ("mind_started", "mind_started")])
def test_shutdown_interrupts_kills_and_starts_ollama(rig, code, expect):
    async def body():
        rig.plan, rig.path = rig.make(f"hang-down-{expect.replace('_', '-')}", ("hold", "exclusive", 12.0),
                                      args=("--hang",))
        rig.when("RUNNING", lambda: rig.runner.stop("shutdown", code=code))
        r = await rig.run(rig.plan)
        assert (r.outcome, r.code) == ("interrupted", expect) and r.kill_ms <= 5000
        assert rig.ollama.calls == ["stop", "start"] and "resume" not in rig.host.calls
        assert read_active(rig.data_dir) is None and rig.receipts()[0]["outcome"] == "interrupted"
    go(body())


# -- foreign workloads ---------------------------------------------------------------------------------------

def test_foreign_mid_run_keeps_the_mind_paused_until_clear_for_five_minutes(rig):
    async def body():
        rig.plan, rig.path = rig.make("hang-foreign", ("hold", "exclusive", 12.0), args=("--hang", "--child"))
        rig.detector.finding_from(state="RUNNING")
        task = rig.start(rig.plan)
        await rig.clock.advance(10)
        rig.detector.clear()
        await rig.clock.advance(299)
        assert rig.host.paused and "ensure_live" not in rig.host.calls and not task.done()
        assert rig.ollama.calls == ["stop", "start"] and rig.runner.status()["state"] == "FOREIGN_ABORT"
        assert rig.all_dead()
        await rig.clock.advance(1)
        r = await task
        assert r.outcome == "foreign_abort" and rig.host.calls[-2:] == ["ensure_live", "health"]
        assert r.code == "foreign" and r.kill_ms <= 5000 and r.live_gpu is True
    go(body())


def test_foreign_returning_restarts_the_five_minutes(rig):                                     # Review Focus 2
    async def body():
        rig.plan, rig.path = rig.make("hang-again", ("hold", "exclusive", 12.0), args=("--hang",))
        rig.detector.finding_from(state="RUNNING")
        task = rig.start(rig.plan)
        await rig.clock.advance(10)
        rig.detector.clear()
        await rig.clock.advance(200)
        rig.detector.finding_again()
        await rig.clock.advance(5)
        rig.detector.clear()
        await rig.clock.advance(299)
        assert rig.host.paused and "resume" not in rig.host.calls and not task.done()
        await rig.clock.advance(1)
        assert (await task).outcome == "foreign_abort" and rig.host.calls[-3:] == ["resume", "ensure_live", "health"]
    go(body())


def test_a_failed_sample_in_the_hold_never_counts_as_clear(rig):
    async def body():
        rig.plan, rig.path = rig.make("hang-blind", ("hold", "exclusive", 12.0), args=("--hang",))
        rig.detector.finding_from(state="RUNNING")
        task = rig.start(rig.plan)
        await rig.clock.advance(10)
        rig.detector.clear()
        rig.detector.source.bad_rows = 1            # partial samples: not clear
        await rig.clock.advance(400)
        assert not task.done() and rig.host.paused
        rig.detector.source.bad_rows = 0
        await rig.clock.advance(CLEAR_S)
        assert (await task).outcome == "foreign_abort"
    go(body())


def test_foreign_during_restore_holds_without_preloading(rig):                                 # Review Focus 2
    async def body():
        rig.detector.finding_from(state="RESTORING", count=3)
        r = await rig.run(rig.exclusive_plan)
        assert rig.host.calls_until_clear is not None and "ensure_live" not in rig.host.calls_until_clear
        assert "resume" not in rig.host.calls_until_clear and r.outcome == "foreign_abort"
        assert rig.host.calls[-3:] == ["resume", "ensure_live", "health"]
    go(body())


def test_login_during_a_foreign_hold_ends_it_through_the_minds_path(rig):
    async def body():
        rig.plan, rig.path = rig.make("hang-hold-login", ("hold", "exclusive", 12.0), args=("--hang",))
        rig.detector.finding_from(state="RUNNING")
        task = rig.start(rig.plan)
        await rig.clock.advance(60)
        assert rig.runner.stop("login") is True
        await rig.clock.advance(5)
        r = await task
        assert r.outcome == "foreign_abort" and "resume" not in rig.host.calls and "ensure_live" not in rig.host.calls
    go(body())


@pytest.mark.parametrize("reason, code, outcome, restored", [
    ("owner", None, "foreign_abort", True),            # his Abort (or Resume): the restore, at once
    ("owner", "free_gpu", "foreign_abort", False),     # his Free GPU: the GPU stays free, the mind paused
    ("shutdown", None, "interrupted", False)])
def test_other_stops_during_a_foreign_hold(rig, reason, code, outcome, restored):
    async def body():
        rig.plan, rig.path = rig.make(f"hold-{reason}-{code or 'x'}".replace("_", "-"), ("hold", "exclusive", 12.0),
                                      args=("--hang",))
        rig.detector.finding_from(state="RUNNING")
        task = rig.start(rig.plan)
        await rig.clock.advance(30)
        assert rig.runner.stop(reason, code=code) is True
        await rig.clock.advance(5)
        r = await task
        assert r.outcome == outcome and ("ensure_live" in rig.host.calls) is restored
        assert ("resume" in rig.host.calls) is restored and rig.ollama.calls == ["stop", "start"]
        assert read_active(rig.data_dir) is None
    go(body())


def test_a_cpu_only_run_ignores_his_login(rig):
    async def body():
        answers = []
        rig.when("RUNNING", lambda: answers.append(rig.runner.stop("login")))
        r = await rig.run(rig.cpu_plan)
        assert answers == [False] and r.outcome == "done"
    go(body())


def test_a_model_loaded_in_free_mode_counts_as_foreign(rig):
    async def body():
        rig.plan, rig.path = rig.make("free-hang", ("train", "free", 6.0), args=("--hang",))
        rig.ollama.loads_during_run("someone-elses-model")
        r = await rig.run(rig.plan)
        assert (r.outcome, r.code) == ("foreign_abort", "foreign_model")
        assert "someone-elses-model" not in rig.ollama.unloaded               # his model is not ours to unload
    go(body())


def test_failed_samples_while_running_pause_the_trainer_then_it_goes_on(rig):
    async def body():
        rig.plan, rig.path = rig.make("blind-1", ("hold", "exclusive", 12.0),
                                      args=("--steps", "40", "--every-ms", "5"))
        rig.detector.fail_from(state="RUNNING", count=2)
        r = await rig.run(rig.plan)
        assert r.outcome == "done" and rig.procs[0].suspends == 1 and rig.procs[0].resumes == 1
    go(body())


def test_samples_failing_for_five_minutes_end_the_run_as_foreign(rig):
    async def body():
        rig.plan, rig.path = rig.make("blind-2", ("hold", "exclusive", 12.0), args=("--hang",))
        rig.detector.fail_from(state="RUNNING", count=int(CLEAR_S / WATCH_S) + 2)
        r = await rig.run(rig.plan)
        assert (r.outcome, r.code) == ("foreign_abort", "sample_failed") and rig.procs[0].suspends == 1
    go(body())


def test_vram_short_after_the_ollama_stop(rig):
    async def body():
        rig.gpu = (20000, 4000)
        r = await rig.run(rig.exclusive_plan)
        assert (r.outcome, r.code) == ("failed", "vram_short") and rig.spawned == []
        assert rig.ollama.calls == ["stop", "start"] and "ensure_live" in rig.host.calls
    go(body())


def test_vram_short_with_a_foreign_program_is_foreign(rig):
    async def body():
        rig.gpu = (20000, 4000)
        rig.detector.finding_from(state="PREPARE_GPU", count=2)
        r = await rig.run(rig.exclusive_plan)
        assert r.outcome == "foreign_abort" and rig.spawned == []
    go(body())


# -- failures ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("args, code", [(("--fail", "oom"), "oom"), (("--nan-at", "2"), "nan_loss"),
                                        (("--exit-early",), "no_done")])
def test_trainer_failures_end_failed_and_restore(rig, args, code):
    async def body():
        r = await rig.run(rig.plan_with(*args))
        assert (r.outcome, r.code) == ("failed", code) and "ensure_live" in rig.host.calls
        assert rig.ollama.calls == ["stop", "start"] and rig.all_dead()
    go(body())


def test_a_nonzero_exit_is_failed_with_its_code(rig):
    async def body():
        plan = rig.make("crash-1", ("hold", "exclusive", 12.0), args=("--steps", "1", "--every-ms", "1"))
        plan = (replace(plan[0], phases=(replace(plan[0].phases[0], cmd=(sys.executable, "-c",
                                                                           "import sys; sys.exit(3)")),)), plan[1])
        plan[1].write_text(dump(plan[0]),
                           encoding="utf-8")
        record_go(rig.data_dir, "crash-1", digest(plan[1]), by="console", now=2.0)
        r = await rig.run(plan)
        assert (r.outcome, r.code) == ("failed", "exit_3")
    go(body())


def test_restore_retries_once_then_flags_restore_failed(rig):
    async def body():
        rig.host.ensure_live_results = [False, False]
        r = await rig.run(rig.exclusive_plan)
        assert r.code == "restore_failed" and r.live_gpu is False and (rig.data_dir / RESTORE_FAILED).exists()
        assert r.outcome == "failed" and rig.host.calls.count("ensure_live") == 2
        marker = json.loads((rig.data_dir / RESTORE_FAILED).read_text(encoding="utf-8"))
        assert marker["id"] == "rehearsal-1" and marker["attempt"] == 1
    go(body())


def test_a_good_restore_clears_an_old_restore_failed_marker(rig):
    async def body():
        (rig.data_dir / RESTORE_FAILED).parent.mkdir(parents=True, exist_ok=True)
        (rig.data_dir / RESTORE_FAILED).write_text('{"id": "old"}', encoding="utf-8")
        rig.host.ensure_live_results = [False, True]
        r = await rig.run(rig.exclusive_plan)
        assert (r.outcome, r.live_gpu) == ("done", True) and not (rig.data_dir / RESTORE_FAILED).exists()
    go(body())


def test_ollama_stop_failure_restarts_ollama_and_restores(rig):
    async def body():
        rig.ollama.stop_error = "ollama_runner_alive"
        r = await rig.run(rig.exclusive_plan)
        assert (r.outcome, r.code) == ("failed", "ollama_runner_alive") and rig.spawned == []
        assert rig.ollama.calls == ["stop", "start"] and rig.host.calls[-3:] == ["resume", "ensure_live", "health"]
    go(body())


def test_ollama_that_will_not_start_flags_restore_failed(rig):
    async def body():
        rig.ollama.start_errors = 2
        rig.host.ensure_live_results = [False, False]
        r = await rig.run(rig.exclusive_plan)
        assert (r.outcome, r.code, r.live_gpu) == ("failed", "ollama_start", False)
        assert rig.ollama.calls == ["stop", "start", "start"] and (rig.data_dir / RESTORE_FAILED).exists()
        assert "resume" in rig.host.calls                     # the guild is never left paused by the run
    go(body())


def test_a_live_model_missing_from_the_tags_is_models_dir(rig):
    async def body():
        rig.ollama.tags = {EMBED}
        r = await rig.run(rig.exclusive_plan)
        assert (r.outcome, r.code) == ("failed", "models_dir") and "resume" in rig.host.calls
    go(body())


def test_a_kill_that_fails_twice_closes_the_tree_and_keeps_the_reason(rig):
    async def body():
        rig.plan, rig.path = rig.make("hang-kill", ("hold", "exclusive", 12.0), args=("--hang", "--child"))
        rig.kill_fails = 2
        rig.when("RUNNING", lambda: rig.runner.stop("owner"))
        r = await rig.run(rig.plan)
        assert (r.outcome, r.code, r.kill_ms, r.kill_failed) == ("owner_abort", "owner", None, True)
        assert rig.all_dead() and "ensure_live" in rig.host.calls      # the job's close ended the tree
    go(body())


@pytest.mark.filterwarnings("error::ResourceWarning", "error::pytest.PytestUnraisableExceptionWarning")
def test_a_failed_kill_closes_the_childs_transport_itself(rig):                                     # G6 leak fix
    """A kill that fails twice, then a job close that has not ended the child yet: the runner closes the child's
    asyncio transport and pipes itself (the child goes with it), so nothing of it is left for the garbage collector
    to finalize with a ResourceWarning."""
    caught = []

    async def body():
        plan, path = rig.make("hang-leak", ("hold", "exclusive", 12.0), args=("--hang",))
        run_dir = rig.data_dir / "leak"
        proc = await PhaseProc.start(plan.phases[0], run_dir=run_dir, base_env=os.environ)
        job_close = proc.close

        async def kill_fails():
            raise KillError(1)
        proc.kill, proc.close = kill_fails, lambda: None          # the job's close has not ended it yet
        r = _Run(plan=plan, path=path, by="console", attempt=1, run_dir=run_dir, started=0.0, t0=0.0,
                 gpu_over=False, proc=proc, index=0)
        rig.runner.kill_wait_s = 0.2
        try:
            await rig.runner._kill(r, "owner")
            transport = proc._tree.process._transport
            assert r.kill_failed and transport.is_closing()          # closed by the runner, not left to the GC
        finally:
            job_close()
    hook, sys.unraisablehook = sys.unraisablehook, caught.append
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", ResourceWarning)
            go(body())
            gc.collect()
    finally:
        sys.unraisablehook = hook
    assert [type(u.exc_value).__name__ for u in caught] == []


def test_a_tree_that_outlives_its_kill_keeps_ollama_down_until_it_is_gone(rig):
    async def body():
        rig.plan, rig.path = rig.make("hang-survive", ("hold", "exclusive", 12.0), args=("--hang",))
        rig.kill_fails = 2
        rig.when("RUNNING", lambda: (setattr(rig, "survive_until", rig.clock.monotonic() + 60),
                                     rig.runner.stop("owner")))
        task = rig.start(rig.plan)
        await rig.clock.advance(30)
        assert not task.done() and rig.ollama.calls == ["stop"] and rig.runner.status()["state"] == "FOREIGN_ABORT"
        while not task.done():
            await rig.clock.advance(WATCH_S)
        r = task.result()
        assert rig.ollama.started_with_survivors == [False] and (r.outcome, r.kill_failed) == ("owner_abort", True)
        assert rig.host.calls[-3:] == ["resume", "ensure_live", "health"]
    go(body())


def test_a_phase_that_cannot_start_is_failed_and_restored(rig):
    async def body():
        rig.spawn_error = OSError("no such program")
        r = await rig.run(rig.exclusive_plan)
        assert (r.outcome, r.code) == ("failed", "spawn") and r.phases[0]["end"] == "spawn_failed"
        assert rig.ollama.calls == ["stop", "start"] and rig.host.calls[-3:] == ["resume", "ensure_live", "health"]
    go(body())


def test_a_cancelled_run_task_is_interrupted_and_gives_the_gpu_back(rig):
    async def body():
        rig.plan, rig.path = rig.make("hang-cancel", ("hold", "exclusive", 12.0), args=("--hang", "--child"))
        rig.when("RUNNING", lambda: rig.clock.task.cancel())
        task = rig.start(rig.plan)
        with pytest.raises(asyncio.CancelledError):
            await task
        assert rig.receipts()[0]["outcome"] == "interrupted" and rig.receipts()[0]["code"] == "cancelled"
        assert rig.ollama.calls == ["stop", "start"] and rig.all_dead()
        assert read_active(rig.data_dir) is None and rig.runner.status()["id"] is None
        assert "resume" in rig.host.calls and (rig.data_dir / RESTORE_FAILED).exists()   # the last resort
    go(body())


def test_ram_watch_suspends_a_trailing_export_and_resumes_it(rig):
    async def body():
        plan, path = rig.make("export-ram", ("dpo", "exclusive", 17.0), ("export", "none", 0.0),
                              args=("--steps", "60", "--every-ms", "5"))
        phases = (plan.phases[0], replace(plan.phases[1], ram_watch=True))
        plan = replace(plan, phases=phases)
        path.write_text(dump(plan), encoding="utf-8")
        record_go(rig.data_dir, plan.id, digest(path), by="console", now=2.0)
        rig.avail_gib = [32.0, 5.0, 5.0, 11.0, 32.0]
        rig.after_phase("dpo", lambda: rig.avail_gib.__setitem__(slice(None), [5.0, 5.0, 11.0, 32.0]))
        r = await rig.run(plan, path)
        export = rig.procs[1]
        assert r.outcome == "done" and export.suspends == 1 and export.resumes == 1
    go(body())


# -- one run at a time, and what is written ------------------------------------------------------------------

def test_a_second_go_while_active_is_refused(rig):                                              # Review Focus 5
    async def body():
        task = rig.start(rig.exclusive_plan)
        assert (await rig.runner.preflight(rig.free_plan, rig.free_path)).code == "run_active"
        with pytest.raises(RunRefused) as e:
            rig.runner.start(rig.free_plan, rig.free_path, by="console")
        assert e.value.refusal.code == "run_active"
        while not task.done():
            await rig.clock.advance(WATCH_S)
        assert task.result().outcome == "done"
    go(body())


def test_receipts_and_logs_hold_no_text_or_names(rig, caplog):
    async def body():
        caplog.set_level(logging.DEBUG, logger="leeroy_mind")
        await rig.run(rig.plan_with("--steps", "3", "--every-ms", "5", "--checkpoint-every", "1", "--child"))
        await rig.run(rig.plan_with("--fail", "oom"))
        rig.detector.finding_from(state="RUNNING", count=2)
        await rig.run(rig.plan_with("--hang"))
        logs = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("leeroy_mind"))
        text = logs + rig.receipt_text()
        assert "gpu_run_go" in logs and "gpu_run_phase" in logs and "gpu_run_restored" in logs
        assert "gpu_run_foreign" in logs and "gpu_run_end" in logs
        assert not NAME_OR_TEXT.search(text), NAME_OR_TEXT.search(text)
        assert not LOG_ONLY.search(logs), LOG_ONLY.search(logs)
    go(body())


# -- review fix round 1: the reviewer's probes P1-P5 and the minors -------------------------------------------

def test_his_abort_during_ensure_live_lets_the_restore_finish(rig):                               # probe P1
    async def body():
        async def abort():
            rig.runner.stop("owner")
            await asyncio.sleep(0.05)
        rig.host.on_ensure_live = abort
        r = await rig.run(rig.trail_cpu_plan)
        assert (r.outcome, r.code, r.live_gpu) == ("owner_abort", "owner", True) and r.restore_ms is not None
        assert rig.spawned == ["dpo"] and "health" in rig.host.calls and not (rig.data_dir / RESTORE_FAILED).exists()
    go(body())


def test_his_abort_at_restoring_completes_the_restore_and_skips_trailing_work(rig):               # probe P2
    async def body():
        rig.when("RESTORING", lambda: rig.runner.stop("owner"))
        r = await rig.run(rig.trail_cpu_plan)
        assert (r.outcome, r.code, r.live_gpu) == ("owner_abort", "owner", True) and rig.spawned == ["dpo"]
        assert "RESTORING" in rig.detector.sampled_in and rig.host.calls[-3:] == ["resume", "ensure_live", "health"]
    go(body())


def test_a_second_cancel_cannot_lose_the_receipt_or_the_ollama_start(rig):                       # probe P3
    async def body():
        rig.plan, rig.path = rig.make("hang-dc", ("hold", "exclusive", 12.0), args=("--hang",))
        started = []
        orig_start = rig.ollama.start

        async def slow_start():
            started.append(1)
            await asyncio.sleep(0.3)
            return await orig_start()
        rig.ollama.start = slow_start
        rig.when("RUNNING", lambda: rig.clock.task.cancel())
        task = rig.start(rig.plan)
        while not started and not task.done():
            await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        receipts = rig.receipts()
        assert [(x["outcome"], x["code"]) for x in receipts] == [("interrupted", "cancelled")]
        assert read_active(rig.data_dir) is None and rig.ollama.up and rig.all_dead()
    go(body())


def test_a_detector_error_in_the_restore_is_a_failed_sample_and_the_restore_goes_on(rig):        # probe P4
    async def body():
        orig = rig.detector.observe

        def observe():
            if rig.state in ("RESTORING", "FAILED"):
                raise RuntimeError("boom")
            return orig()
        rig.detector.observe = observe
        r = await rig.run(rig.exclusive_plan)
        assert (r.outcome, r.code, r.live_gpu) == ("foreign_abort", "sample_failed", True)
        assert rig.host.calls[-3:] == ["resume", "ensure_live", "health"] and not rig.host.paused
        assert rig.ollama.calls == ["stop", "start"] and not (rig.data_dir / RESTORE_FAILED).exists()
    go(body())


def test_a_blind_detector_ends_the_hold_after_fifteen_minutes_with_a_marker(rig):                # probe P5
    async def body():
        rig.plan, rig.path = rig.make("hang-blindhold", ("hold", "exclusive", 12.0), args=("--hang",))
        rig.detector.fail_from(state="RUNNING")
        task = rig.start(rig.plan)
        await rig.clock.advance(BLIND_HOLD_S - 5)
        assert not task.done() and rig.host.paused and rig.runner.status()["state"] == "FOREIGN_ABORT"
        await rig.clock.advance(10)
        r = await task
        assert (r.outcome, r.code, r.live_gpu) == ("foreign_abort", "sample_failed", True) and not rig.host.paused
        assert r.metrics["restore/detector_blind"] == 1.0
        marker = json.loads((rig.data_dir / DETECTOR_BLIND).read_text(encoding="utf-8"))
        assert marker["id"] == "hang-blindhold" and marker["code"] == "detector_blind"
        assert rig.host.calls[-3:] == ["resume", "ensure_live", "health"]
    go(body())


def test_a_real_foreign_program_holds_past_fifteen_minutes(rig):
    async def body():
        rig.plan, rig.path = rig.make("hang-gaming", ("hold", "exclusive", 12.0), args=("--hang",))
        rig.detector.finding_from(state="RUNNING")
        task = rig.start(rig.plan)
        await rig.clock.advance(2 * BLIND_HOLD_S)
        assert not task.done() and rig.host.paused and not (rig.data_dir / DETECTOR_BLIND).exists()
        rig.detector.clear()
        await rig.clock.advance(CLEAR_S + WATCH_S)
        assert (await task).outcome == "foreign_abort"
    go(body())


def test_the_bot_chat_model_is_foreign_while_running_but_not_in_the_hold(rig):
    async def body():
        rig.host.bot_chat_model = LIVE                       # mod-ollama-chat's OllamaChat.Model
        rig.plan, rig.path = rig.make("free-bots", ("train", "free", 6.0), args=("--hang",))
        rig.ollama.loads_during_run(LIVE, states=("RUNNING", "FOREIGN_ABORT", "RESTORING"))
        task = rig.start(rig.plan)
        await rig.clock.advance(CLEAR_S + WATCH_S)           # loaded all along, yet the hold clears on time
        r = await task
        assert (r.outcome, r.code, r.live_gpu) == ("foreign_abort", "foreign_model", True)
        assert LIVE not in rig.ollama.unloaded
    go(body())


def test_a_hung_ensure_live_is_bounded_and_flags_restore_failed(rig):
    async def body():
        rig.host.ensure_live_hang = True
        r = await rig.run(rig.exclusive_plan)
        assert (r.outcome, r.code, r.live_gpu) == ("failed", "restore_failed", False)
        assert rig.host.calls.count("ensure_live") == 2 and (rig.data_dir / RESTORE_FAILED).exists()
    go(body())


@pytest.mark.parametrize("how, code", [("pause_hang", "pause_timeout"), ("pause_raises", "pause_error")])
def test_a_pause_that_hangs_or_raises_is_maybe_paused_and_restored(rig, how, code):
    async def body():
        setattr(rig.host, how, True)
        r = await rig.run(rig.exclusive_plan)
        assert (r.outcome, r.code) == ("failed", code) and rig.spawned == [] and rig.ollama.calls == []
        assert rig.host.calls[-3:] == ["resume", "ensure_live", "health"] and r.live_gpu is True
    go(body())


def test_a_phase_past_its_deadline_is_killed_and_restored(rig):
    async def body():
        rig.plan, rig.path = rig.make("hang-late", ("hold", "exclusive", 12.0), args=("--hang",), est=1.0)
        r = await rig.run(rig.plan)
        assert (r.outcome, r.code) == ("failed", "phase_deadline") and r.kill_ms <= 5000 and rig.all_dead()
        assert r.phases[0]["ms"] >= 31 * 60 * 1000 and rig.host.calls[-3:] == ["resume", "ensure_live", "health"]
    go(body())


def test_active_json_records_the_ollama_stop_at_once(rig):
    async def body():
        seen = []
        rig.ollama.after_stop = lambda: seen.append(read_active(rig.data_dir))
        await rig.run(rig.exclusive_plan)
        assert seen[0]["state"] == "PREPARE_GPU" and seen[0]["ollama_stopped"] is True and seen[0]["paused"] is True
    go(body())


def test_detector_use_never_overlaps(rig):
    async def body():
        rig.detector.slow_s = 0.02
        await asyncio.gather(rig.runner.preflight(rig.plan, rig.path), rig.runner.preflight(rig.free_plan,
                                                                                           rig.free_path))
        rig.plan, rig.path = rig.make("hang-overlap", ("hold", "exclusive", 12.0), args=("--hang",))
        rig.detector.finding_from(state="RUNNING")
        task = rig.start(rig.plan)
        await rig.clock.advance(20)
        rig.runner.stop("login")                     # ends the hold while a sample may be in flight
        await rig.clock.advance(5)
        await task
        assert rig.detector.most_inside == 1
    go(body())


@pytest.mark.parametrize("reason, code", [("login", "in_game"), ("shutdown", "shutdown")])
def test_a_stop_during_the_runs_own_preflight_is_a_refusal(rig, caplog, reason, code):
    async def body():
        caplog.set_level(logging.DEBUG, logger="leeroy_mind")
        rig.when("PREFLIGHT", lambda: rig.runner.stop(reason))
        with pytest.raises(RunRefused) as e:
            await rig.run(rig.exclusive_plan)
        assert e.value.refusal.code == code and rig.receipts() == [] and rig.host.calls == []
        assert "gpu_run_go" not in caplog.text and read_active(rig.data_dir) is None
    go(body())


def test_until_back_waits_for_the_live_model_in_a_full_restore(rig):
    async def body():
        rig.plan, rig.path = rig.make("hang-back-owner", ("hold", "exclusive", 12.0), args=("--hang",))
        seen = []

        async def check():
            seen.append(await rig.runner.until_back(0.01))
        rig.host.on_ensure_live = check
        rig.when("RUNNING", lambda: rig.runner.stop("owner"))
        await rig.run(rig.plan)
        assert seen == [False]
    go(body())


def test_a_raising_state_hook_does_not_break_the_run(rig):
    async def body():
        def boom():
            raise RuntimeError("hook")
        rig.when("RUNNING", boom)
        assert (await rig.run(rig.exclusive_plan)).outcome == "done"
    go(body())


# -- review fix round 2: probes P6-P10 and the minors ---------------------------------------------------------

def test_a_flaky_detector_still_ends_the_hold_after_fifteen_minutes_without_a_finding(rig):       # probe P6
    async def body():
        rig.plan, rig.path = rig.make("hang-flaky", ("hold", "exclusive", 12.0), args=("--hang",))
        rig.detector.finding_from(state="RUNNING", count=2)
        orig, n = rig.detector.observe, [0]

        def observe():
            if rig.state == "FOREIGN_ABORT":
                n[0] += 1
                if n[0] % 2:
                    raise OSError("pdh")
                return None
            return orig()
        rig.detector.observe = observe
        task = rig.start(rig.plan)
        await rig.clock.advance(BLIND_HOLD_S - 5)
        assert not task.done() and rig.host.paused
        await rig.clock.advance(10)
        r = await task
        assert (r.outcome, r.code, r.live_gpu) == ("foreign_abort", "foreign", True) and not rig.host.paused
        assert r.metrics["restore/detector_blind"] == 1.0 and (rig.data_dir / DETECTOR_BLIND).exists()
    go(body())


def survivors_rig(rig, name):
    rig.plan, rig.path = rig.make(name, ("hold", "exclusive", 12.0), args=("--hang",))
    rig.kill_fails = 2
    rig.when("RUNNING", lambda: (setattr(rig, "survive_until", rig.clock.monotonic() + 800),
                                 rig.runner.stop("owner")))
    return rig.start(rig.plan)


def test_his_login_ends_the_survivors_wait_at_once(rig):                                          # probe P7
    async def body():
        task = survivors_rig(rig, "hang-surv-login")
        await rig.clock.advance(30)
        assert rig.ollama.calls == ["stop"] and rig.runner.stop("login") is True
        await rig.clock.advance(WATCH_S)
        assert await rig.runner.until_back(0.05) is True and rig.ollama.calls == ["stop", "start"]
        r = await task
        assert (r.outcome, r.code, r.kill_failed) == ("owner_abort", "owner", True) and "resume" not in rig.host.calls
        assert not (rig.data_dir / RESTORE_FAILED).exists()
    go(body())


def test_the_mind_stopping_during_the_survivors_wait_starts_ollama_and_marks(rig):               # probe P8
    async def body():
        task = survivors_rig(rig, "hang-surv-down")
        await rig.clock.advance(30)
        rig.runner.stop("shutdown")
        await rig.clock.advance(WATCH_S)
        r = await task
        assert (r.outcome, r.code, r.kill_failed) == ("interrupted", "shutdown", True)
        assert rig.ollama.up and (rig.data_dir / RESTORE_FAILED).exists() and read_active(rig.data_dir) is None
    go(body())


def test_a_shutdown_whose_kill_leaves_survivors_never_waits_for_them(rig):                        # G6 PM ruling 2
    async def body():
        rig.plan, rig.path = rig.make("hang-surv-mind", ("hold", "exclusive", 12.0), args=("--hang",))
        rig.kill_fails = 2
        rig.when("RUNNING", lambda: (setattr(rig, "survive_until", rig.clock.monotonic() + 800),
                                     rig.runner.stop("shutdown", code="mind_started")))
        task = rig.start(rig.plan)
        await rig.clock.advance(WATCH_S)
        r = await asyncio.wait_for(task, 10)                # the old code waited out the survivors (BLIND_HOLD_S)
        assert (r.outcome, r.code, r.kill_failed) == ("interrupted", "mind_started", True)
        assert rig.ollama.up and (rig.data_dir / RESTORE_FAILED).exists() and read_active(rig.data_dir) is None
        assert rig.clock.monotonic() <= WATCH_S
    go(body())


def test_his_free_gpu_during_ensure_live_is_stopped_by_owner_without_a_marker(rig):              # probe P9
    async def body():
        async def free_gpu():
            rig.runner.stop("owner", code="free_gpu")
            rig.host.paused = True
        rig.host.on_ensure_live = free_gpu
        rig.host.ensure_live_results = [False, False]
        r = await rig.run(rig.exclusive_plan)
        assert (r.outcome, r.code, r.live_gpu) == ("stopped_by_owner", "free_gpu", None)
        assert not (rig.data_dir / RESTORE_FAILED).exists() and rig.host.calls.count("ensure_live") == 1
    go(body())


@pytest.mark.parametrize("how, metric", [("health_hang", "restore/health_timeout"),
                                         ("health_raises", "restore/health_error")])
def test_a_failing_health_check_after_a_confirmed_restore_is_only_a_metric(rig, how, metric):
    async def body():
        setattr(rig.host, how, True)
        r = await rig.run(rig.trail_cpu_plan)
        assert (r.outcome, r.code, r.live_gpu) == ("done", "", True) and r.metrics[metric] == 1.0
        assert rig.spawned == ["dpo", "export"]
    go(body())


def test_a_cancel_during_a_fallback_hold_ends_it_as_shutdown(rig):                                # probe P10
    async def body():
        rig.plan, rig.path = rig.make("hang-fb", ("hold", "exclusive", 12.0), args=("--hang",))

        def bad_gpu():
            raise RuntimeError("nvml")
        rig.detector.finding_from(state="RESTORING")
        rig.when("RUNNING", lambda: setattr(rig.runner, "_gpu", bad_gpu))
        task = rig.start(rig.plan)
        await rig.clock.advance(60)
        assert rig.runner.status()["state"] == "FOREIGN_ABORT"
        task.cancel()
        await rig.clock.advance(WATCH_S)
        assert task.done() and task.cancelled()
        assert [(x["outcome"], x["code"]) for x in rig.receipts()] == [("interrupted", "shutdown")]
        assert read_active(rig.data_dir) is None and rig.ollama.up
    go(body())


def test_a_reused_pid_is_not_a_survivor(rig):
    async def body():
        rig.plan, rig.path = rig.make("hang-reuse", ("hold", "exclusive", 12.0), args=("--hang",))
        rig.kill_fails = 2
        rig.on_kill = lambda: setattr(rig, "created_value", 2)          # the pid now names another process
        rig.when("RUNNING", lambda: (setattr(rig, "survive_until", rig.clock.monotonic() + 800),
                                     rig.runner.stop("owner")))
        r = await rig.run(rig.plan)
        assert r.kill_failed and r.outcome == "owner_abort" and rig.states.count("FOREIGN_ABORT") == 0
        assert rig.host.calls[-3:] == ["resume", "ensure_live", "health"]
    go(body())


# -- review fix round 3: probes N1, N2 and the blind code ---------------------------------------------------

def test_a_long_survivors_wait_then_a_clean_hold_clears_without_a_marker(rig):                    # probe N1
    async def body():
        rig.plan, rig.path = rig.make("surv-hold", ("hold", "exclusive", 12.0), args=("--hang",))
        rig.kill_fails = 2
        rig.detector.finding_from(state="RUNNING", count=1)
        rig.when("RUNNING", lambda: setattr(rig, "survive_until", rig.clock.monotonic() + 1000))
        task = rig.start(rig.plan)
        await rig.clock.advance(BLIND_HOLD_S + 60)
        assert not task.done() and rig.runner.status()["state"] == "FOREIGN_ABORT"   # in the hold's clear
        await rig.clock.advance(CLEAR_S)
        r = await task
        assert (r.outcome, r.code, r.kill_failed) == ("foreign_abort", "foreign", True)
        assert "restore/detector_blind" not in r.metrics and not (rig.data_dir / DETECTOR_BLIND).exists()
        assert rig.host.calls[-3:] == ["resume", "ensure_live", "health"]
    go(body())


def test_his_abort_during_the_survivors_wait_skips_the_foreign_hold(rig):                         # probe N2
    async def body():
        rig.plan, rig.path = rig.make("surv-abort", ("hold", "exclusive", 12.0), args=("--hang",))
        rig.kill_fails = 2
        rig.detector.finding_from(state="RUNNING")                       # his game keeps running
        rig.when("RUNNING", lambda: setattr(rig, "survive_until", rig.clock.monotonic() + 200))
        task = rig.start(rig.plan)
        await rig.clock.advance(30)
        assert rig.runner.status()["state"] == "FOREIGN_ABORT" and rig.runner.stop("owner") is True
        await rig.clock.advance(WATCH_S)
        r = await task
        assert (r.outcome, r.code, r.kill_failed) == ("foreign_abort", "foreign", True)
        assert rig.host.calls == ["pause", "resume", "ensure_live", "health"]
    go(body())


def test_a_blind_hold_keeps_the_runs_first_code(rig):
    async def body():
        rig.detector.fail_from(state="RESTORING")
        r = await rig.run(rig.plan_with("--fail", "oom"))
        assert (r.outcome, r.code) == ("failed", "oom") and r.metrics["restore/detector_blind"] == 1.0
        marker = json.loads((rig.data_dir / DETECTOR_BLIND).read_text(encoding="utf-8"))
        assert marker["code"] == "detector_blind" and r.live_gpu is True
    go(body())


# -- Codex review of #560: the model list unknown, the pause, an early cancel, blindness, earlier models ------

def test_an_unanswered_api_ps_at_prepare_starts_no_gpu_work(rig):                     # PRRT_kwDOVcK35c7A0B-k
    async def body():
        rig.plan, rig.path = rig.make("ps-prepare", ("train", "free", 6.0), args=("--hang",))
        rig.ollama.models = [model("someone-elses-model:latest")]   # still loaded, and /api/ps does not say so
        rig.ollama.ps_fails_in = ("PREPARE_GPU",)
        task = rig.start(rig.plan)
        await rig.clock.advance(60)
        assert rig.spawned == [] and not task.done() and rig.runner.status()["state"] == "FOREIGN_ABORT"
        assert rig.host.paused and "someone-elses-model:latest" not in rig.ollama.unloaded
        rig.ollama.models = []
        await rig.clock.advance(CLEAR_S + WATCH_S)
        r = await task
        assert (r.outcome, r.code, r.live_gpu) == ("foreign_abort", "ps_failed", True)
        assert rig.host.calls[-3:] == ["resume", "ensure_live", "health"]
    go(body())


def test_a_brief_api_ps_failure_at_prepare_is_read_again(rig):                       # PRRT_kwDOVcK35c7A0B-k
    async def body():
        rig.ollama.models = [model(LIVE)]
        rig.ollama.ps_fails_in, rig.ollama.ps_fails = ("PREPARE_GPU",), 2
        r = await rig.run(rig.free_plan, limit=1800)
        assert r.outcome == "done" and rig.spawned == ["train"] and rig.ollama.unloaded == [LIVE]
    go(body())


def test_an_unanswered_api_ps_while_running_is_a_failed_sample(rig):                 # PRRT_kwDOVcK35c7A0B-k
    async def body():
        rig.plan, rig.path = rig.make("ps-running", ("train", "free", 6.0), args=("--hang",), est=1.0)
        rig.ollama.ps_fails_in = ("RUNNING",)
        r = await rig.run(rig.plan)
        assert (r.outcome, r.code) == ("foreign_abort", "sample_failed") and rig.procs[0].suspends == 1
    go(body())


def test_an_unanswered_api_ps_in_the_hold_is_never_clear(rig):                       # PRRT_kwDOVcK35c7A0B-k
    async def body():
        rig.plan, rig.path = rig.make("ps-hold", ("train", "free", 6.0), args=("--hang",))
        rig.detector.finding_from(state="RUNNING", count=1)
        rig.ollama.ps_fails_in = ("FOREIGN_ABORT",)
        task = rig.start(rig.plan)
        await rig.clock.advance(CLEAR_S + 60)
        assert not task.done() and rig.host.paused and "resume" not in rig.host.calls
        rig.ollama.ps_fails_in = ()
        await rig.clock.advance(CLEAR_S + WATCH_S)
        r = await task
        assert (r.outcome, r.code, r.live_gpu) == ("foreign_abort", "foreign", True)
    go(body())


def test_until_back_waits_while_the_pause_is_still_under_way(rig):                   # PRRT_kwDOVcK35c7A0B-q
    async def body():
        seen, pause = [], rig.host.pause

        async def slow_pause(run_id):
            rig.runner.stop("login")                          # his login while the pause still unloads
            seen.append(await rig.runner.until_back(0.05))
            return await pause(run_id)
        rig.host.pause = slow_pause
        r = await rig.run(rig.exclusive_plan)
        assert seen == [False] and (r.outcome, r.code) == ("login_abort", "login")
        assert await rig.runner.until_back(0.01) is True and rig.spawned == [] and rig.ollama.calls == []
        assert "resume" not in rig.host.calls
    go(body())


def test_a_run_task_cancelled_before_it_first_runs_frees_the_runner(rig):            # PRRT_kwDOVcK35c7A0B-u
    async def body():
        task = rig.runner.start(rig.exclusive_plan, rig.path, by="console")
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert rig.runner.status()["id"] is None and await rig.runner.until_back(0.01) is True
        assert rig.host.calls == [] and rig.receipts() == [] and read_active(rig.data_dir) is None
        r = await rig.run(rig.exclusive_plan)                 # the next start is accepted
        assert r.outcome == "done" and r.attempt == 1
    go(body())


def blind_at_the_edge(rig, fails):
    """The first trainer ends while its first sample is pending, and that sample fails; `fails` samples in all
    fail until the second trainer starts."""
    orig, left = rig.detector.observe, [fails]

    def observe():
        if rig.state == "RUNNING" and rig.spawned == ["one"] and left[0] == fails:
            proc, t0 = rig.procs[0].inner, time.monotonic()
            while proc.returncode is None and time.monotonic() - t0 < 10:
                time.sleep(0.01)
        if left[0] and rig.spawned == ["one"]:
            left[0] -= 1
            rig.order.append("sample:failed")
            raise OSError("pdh")
        rig.order.append("sample:ok")
        return orig()
    rig.detector.observe = observe
    return rig.make(f"blind-edge-{fails}", ("one", "exclusive", 12.0), ("two", "exclusive", 12.0),
                    args=("--steps", "2", "--every-ms", "5"))


def test_a_gpu_phase_never_starts_while_the_detector_is_blind(rig):                  # PRRT_kwDOVcK35c7A0B-2
    async def body():
        r = await rig.run(blind_at_the_edge(rig, 3))
        assert r.outcome == "done" and rig.spawned == ["one", "two"]
        before = [e for e in rig.order[:rig.order.index("phase:two")] if e.startswith("sample:")]
        assert before.count("sample:failed") == 3 and before[-1] == "sample:ok"
    go(body())


def test_blindness_past_five_minutes_at_a_phase_boundary_ends_the_run(rig):          # PRRT_kwDOVcK35c7A0B-2
    async def body():
        r = await rig.run(blind_at_the_edge(rig, 10 ** 6))
        assert (r.outcome, r.code) == ("foreign_abort", "sample_failed") and rig.spawned == ["one"]
        assert r.metrics["restore/detector_blind"] == 1.0
    go(body())


@pytest.mark.parametrize("reason, code, outcome", [("login", None, "login_abort"),
                                                   ("owner", "free_gpu", "stopped_by_owner")])
def test_the_phase_befores_models_stay_the_runs_until_they_are_unloaded(rig, reason, code, outcome):
    async def body():                                                                 # PRRT_kwDOVcK35c7A0B-6
        plan, path = rig.make(f"two-models-{reason}", ("bench", "ollama:model-a", 19.0), ("train", "free", 6.0),
                              args=("--steps", "2", "--every-ms", "5"))
        rig.when("RUNNING", lambda: rig.ollama.models.append(model("model-a:latest")))   # its client loads it

        def stop_while_preparing_the_next():
            if rig.state == "PREPARE_GPU" and rig.runner.status()["index"] == 1:
                rig.runner.stop(reason, code=code)
        rig.ollama.on_running = stop_while_preparing_the_next
        r = await rig.run(plan, path)
        assert r.outcome == outcome and rig.spawned == ["bench"] and "resume" not in rig.host.calls
        assert "model-a:latest" in rig.ollama.unloaded and rig.ollama.models == []
    go(body())


def test_a_resume_that_thaws_nothing_keeps_the_phase_frozen_and_is_tried_again(rig, caplog):   # coordinator
    async def body():
        caplog.set_level(logging.DEBUG, logger="leeroy_mind")
        rig.plan, rig.path = rig.make("thaw-again", ("hold", "exclusive", 12.0), args=("--steps", "40", "--every-ms",
                                                                                      "5"), est=1.0)
        rig.detector.fail_from(state="RUNNING", count=2)
        rig.thaw_fails = 1
        r = await rig.run(rig.plan)
        assert r.outcome == "done" and rig.procs[0].suspends == 1 and rig.procs[0].resumes == 2
        resumed = [x.getMessage() for x in caplog.records if "gpu_run_resumed" in x.getMessage()]
        assert len(resumed) == 1 and "gpu_run_resume_failed" in caplog.text
    go(body())


# -- review round 2: only listed models are unloaded, bounded at a hand-back; the minors ----------------------

def unconfirmed_marker(rig):
    path = rig.data_dir / UNLOAD_UNCONFIRMED
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def test_an_unknown_model_list_at_a_hand_back_unloads_nothing_and_marks_it(rig):        # round 2, probe 1
    async def body():
        plan, path = rig.make("blind-unload", ("bench", "ollama:model-a", 19.0), args=("--hang",))
        rig.when("RUNNING", lambda: rig.runner.stop("login"))
        rig.ollama.ps_fails_in = ("LOGIN_ABORT",)          # /api/ps silent during the hand-back
        r = await rig.run(plan, path, limit=600)
        assert (r.outcome, r.code) == ("login_abort", "login") and rig.ollama.unloaded == []
        assert r.metrics["restore/unload_unconfirmed"] == 1.0
        assert unconfirmed_marker(rig)["code"] == "unload_unconfirmed"
    go(body())


def test_the_hold_unloads_the_runs_own_model_once_ollama_lists_it(rig):               # round 2, probe 2
    async def body():
        plan, path = rig.make("hold-own", ("bench", "ollama:model-a", 19.0), args=("--hang",))
        rig.when("RUNNING", lambda: rig.ollama.models.append(model("model-a:latest")))
        rig.detector.finding_from(state="RUNNING", count=1)
        rig.ollama.ps_fails_in, rig.ollama.ps_fails = ("FOREIGN_ABORT",), 1
        r = await rig.run(plan, path, limit=4 * CLEAR_S)
        assert r.outcome == "foreign_abort" and r.live_gpu is True
        assert rig.ollama.unloaded == ["model-a:latest"] and rig.ollama.models == []
        assert unconfirmed_marker(rig) is None
    go(body())


def test_the_hold_retries_an_own_unload_that_failed(rig):                              # round 2, probe 3
    async def body():
        plan, path = rig.make("hold-retry", ("bench", "ollama:model-a", 19.0), args=("--hang",))
        rig.when("RUNNING", lambda: rig.ollama.models.append(model("model-a:latest")))
        rig.detector.finding_from(state="RUNNING", count=1)
        real, left = rig.ollama.unload, [1]

        async def flaky(name):
            if rig.state == "FOREIGN_ABORT" and left[0]:
                left[0] -= 1
                raise OSError("timed out")
            await real(name)
        rig.ollama.unload = flaky
        r = await rig.run(plan, path, limit=4 * CLEAR_S)
        assert r.outcome == "foreign_abort" and r.live_gpu is True and rig.ollama.models == []
    go(body())


def test_ps_failed_at_prepare_never_unloads_the_unstarted_phases_model(rig):           # round 2, probe 4
    async def body():
        plan, path = rig.make("ps-prep-a", ("bench", "ollama:model-a", 19.0), args=("--hang",))
        rig.ollama.ps_fails_in, rig.ollama.ps_fails = ("PREPARE_GPU", "FOREIGN_ABORT"), 4
        r = await rig.run(plan, path, limit=4 * CLEAR_S)
        assert (r.outcome, r.code, r.live_gpu) == ("foreign_abort", "ps_failed", True) and rig.spawned == []
        assert "model-a:latest" not in rig.ollama.unloaded and unconfirmed_marker(rig) is None
    go(body())


def test_his_free_gpu_hand_back_tries_the_own_unload_again_while_it_stands(rig):        # round 2
    async def body():
        plan, path = rig.make("free-retry", ("bench", "ollama:model-a", 19.0), args=("--hang",))
        rig.when("RUNNING", lambda: (rig.ollama.models.append(model("model-a:latest")),
                                     rig.runner.stop("owner", code="free_gpu")))
        real, left = rig.ollama.unload, [2]

        async def flaky(name):
            if left[0]:
                left[0] -= 1
                raise OSError("timed out")
            await real(name)
        rig.ollama.unload = flaky
        r = await rig.run(plan, path, limit=600)
        assert (r.outcome, r.code) == ("stopped_by_owner", "free_gpu") and rig.ollama.models == []
        assert "restore/unload_unconfirmed" not in r.metrics and unconfirmed_marker(rig) is None
    go(body())


def test_a_hung_ollama_at_a_hand_back_sends_no_unload_past_the_bound(rig):              # round 2
    async def body():
        plan, path = rig.make("hung-unload", ("bench", "ollama:model-a,model-b", 19.0), args=("--hang",))
        sent, back = [], []

        async def unload(name):
            sent.append(name)
            if name == "model-a:latest":
                await asyncio.sleep(3)                       # Ollama does not answer
            rig.ollama.models = [m for m in rig.ollama.models if m["name"] != name]
        rig.ollama.unload = unload

        def login():
            rig.runner.stop("login")
            back.append(asyncio.ensure_future(rig.runner.until_back(2)))
        rig.when("RUNNING", lambda: (rig.ollama.models.extend([model("model-a:latest"), model("model-b:latest")]),
                                     login()))
        r = await rig.run(plan, path, limit=600)
        assert await back[0] is True                         # his hand-over was not held up (2 s)
        await asyncio.sleep(3.2)                             # the hung request ends: nothing more is sent
        assert sent == ["model-a:latest"] and r.outcome == "login_abort"
        assert r.metrics["restore/unload_unconfirmed"] == 1.0 and unconfirmed_marker(rig) is not None
    go(body())


def test_a_suspend_that_froze_nothing_is_tried_again_at_the_next_failed_sample(rig):    # round 2
    async def body():
        rig.plan, rig.path = rig.make("freeze-again", ("hold", "exclusive", 12.0),
                                      args=("--steps", "400", "--every-ms", "5"))
        rig.detector.fail_from(state="RUNNING", count=3)
        rig.freeze_fails = 1
        r = await rig.run(rig.plan)
        assert r.outcome == "done" and rig.procs[0].suspends == 2 and rig.procs[0].resumes == 1
    go(body())


def test_a_tree_no_resume_thaws_ends_its_phase_with_the_full_restore(rig):             # round 2
    async def body():
        rig.plan, rig.path = rig.make("never-thaws", ("hold", "exclusive", 12.0),
                                      args=("--steps", "400", "--every-ms", "5"), est=1.0)
        rig.detector.fail_from(state="RUNNING", count=2)
        rig.thaw_fails = 10 ** 6
        r = await rig.run(rig.plan)
        assert (r.outcome, r.code) == ("failed", "thaw_failed") and rig.all_dead()
        assert r.phases[0]["ms"] < (THAW_S + 60) * 1000 and rig.host.calls[-3:] == ["resume", "ensure_live", "health"]
    go(body())


def test_his_login_during_the_vram_checks_sample_ends_the_run_as_his_login(rig):       # round 2
    async def body():
        loop = asyncio.get_running_loop()
        rig.gpu = (20000, 4000)                              # VRAM short: the detector is asked why

        def observe():
            if rig.state == "PREPARE_GPU":
                loop.call_soon_threadsafe(rig.runner.stop, "login")
                time.sleep(0.3)                              # his login lands while this sample runs
            return None
        rig.detector.observe = observe
        r = await rig.run(rig.exclusive_plan)
        assert (r.outcome, r.code) == ("login_abort", "login") and rig.spawned == []
        assert "resume" not in rig.host.calls and rig.ollama.calls == ["stop", "start"]
    go(body())


def test_a_hold_that_cannot_read_api_ps_writes_its_own_marker(rig):                     # round 2
    async def body():
        rig.plan, rig.path = rig.make("ps-blind-hold", ("train", "free", 6.0), args=("--hang",))
        rig.detector.finding_from(state="RUNNING", count=1)
        rig.ollama.ps_fails_in = ("FOREIGN_ABORT",)
        r = await rig.run(rig.plan, limit=2 * BLIND_HOLD_S)
        assert (r.outcome, r.code, r.live_gpu) == ("foreign_abort", "foreign", True)
        assert r.metrics["restore/ollama_blind"] == 1.0 and "restore/detector_blind" not in r.metrics
        marker = json.loads((rig.data_dir / OLLAMA_BLIND).read_text(encoding="utf-8"))
        assert marker["code"] == "ollama_blind" and not (rig.data_dir / DETECTOR_BLIND).exists()
    go(body())


# -- review round 3: his Abort past an unconfirmed unload, one request per model, the marker ending itself ----

@pytest.mark.parametrize("how", ["unload_fails", "ps_silent"])
def test_his_abort_in_the_hold_past_an_unconfirmed_unload_marks_it(rig, how):           # round 3, probe 1
    async def body():
        plan, path = rig.make(f"abort-hold-{how.replace('_', '-')}", ("bench", "ollama:model-a", 19.0),
                              args=("--hang",))
        rig.when("RUNNING", lambda: rig.ollama.models.append(model("model-a:latest")))
        rig.detector.finding_from(state="RUNNING", count=1)
        if how == "ps_silent":
            rig.ollama.ps_fails_in = ("FOREIGN_ABORT", "RESTORING")
        else:
            async def failing(name):
                raise OSError("timed out")
            rig.ollama.unload = failing
        task = rig.start(plan, path)
        await rig.clock.advance(100)
        assert rig.runner.status()["state"] == "FOREIGN_ABORT"
        rig.runner.stop("owner")                            # his Abort: the restore, no hold after it
        await rig.clock.advance(WATCH_S)
        r = await task
        assert r.outcome == "foreign_abort" and r.metrics["restore/unload_unconfirmed"] == 1.0
        assert unconfirmed_marker(rig)["models"] == ["model-a:latest"]
    go(body())


def test_one_unload_request_per_model_even_when_a_stop_cancels_its_caller(rig):         # round 3, probe 3
    async def body():
        loop = asyncio.get_running_loop()
        plan, path = rig.make("dup-unload", ("bench", "ollama:model-a", 19.0), args=("--hang",))
        rig.when("RUNNING", lambda: rig.ollama.models.append(model("model-a:latest")))
        rig.detector.finding_from(state="RUNNING", count=1)
        sent = []

        async def unload(name):
            sent.append(name)
            if len(sent) == 1:
                loop.call_later(0.05, rig.runner.stop, "login")   # his login while the request is in flight
            await asyncio.sleep(0.15)                             # the HTTP request completes later
            rig.ollama.models = [m for m in rig.ollama.models if m["name"] != name]
        rig.ollama.unload = unload
        r = await rig.run(plan, path, limit=600)
        await asyncio.sleep(0.3)
        assert sent == ["model-a:latest"] and rig.ollama.models == [] and r.outcome == "foreign_abort"
        assert unconfirmed_marker(rig) is None and "restore/unload_unconfirmed" not in r.metrics
    go(body())


def test_unload_unconfirmed_ends_once_a_known_list_shows_none_of_its_models(rig):       # round 3, probe 2
    async def body():
        plan, path = rig.make("unconf-1", ("bench", "ollama:model-a", 19.0), args=("--hang",))
        rig.when("RUNNING", lambda: rig.runner.stop("login"))
        rig.ollama.ps_fails_in = ("LOGIN_ABORT",)
        await rig.run(plan, path, limit=600)
        assert unconfirmed_marker(rig)["models"] == ["model-a:latest"]
        rig.ollama.ps_fails_in = ()
        rig.host.pause_result = False                       # the next runs read the list, then stop at the pause
        rig.ollama.models = [model("model-a:latest")]
        with pytest.raises(RunRefused):
            await rig.run(rig.exclusive_plan)
        assert unconfirmed_marker(rig) is not None          # still listed: it stays
        rig.ollama.models = [model(LIVE)]
        with pytest.raises(RunRefused):
            await rig.run(rig.exclusive_plan)
        assert unconfirmed_marker(rig) is None              # gone: it ends
    go(body())


def test_a_foreign_load_named_like_the_unstarted_phases_model_is_not_the_runs(rig):    # round 3
    async def body():
        plan, path = rig.make("same-name", ("bench", "ollama:model-a", 19.0), args=("--hang",))
        rig.ollama.ps_fails_in, rig.ollama.ps_fails = ("PREPARE_GPU",), 3
        rig.ollama.loads_during_run("model-a:latest", states=("FOREIGN_ABORT",))   # someone else's, same name
        task = rig.start(plan, path)
        await rig.clock.advance(CLEAR_S + 60)
        assert not task.done() and rig.runner.status()["state"] == "FOREIGN_ABORT" and rig.spawned == []
        assert "model-a:latest" not in rig.ollama.unloaded   # never the run's: the phase never started
        rig.ollama.foreign_load = None
        await rig.clock.advance(CLEAR_S + WATCH_S)
        r = await task
        assert (r.outcome, r.code) == ("foreign_abort", "ps_failed") and rig.ollama.unloaded == []
    go(body())


# -- Codex review round 2 of #560: a cancel mid-pause, an Abort in the restore's hold -----------------------

def test_a_cancel_while_the_host_pauses_still_resumes_the_mind(rig):                    # PRRT_kwDOVcK35c7A571k
    async def body():
        entered = asyncio.Event()

        async def pause(run_id):
            rig.host._call("pause")
            rig.host.paused = True                          # it took effect...
            entered.set()
            await asyncio.sleep(30)                         # ...and has not answered yet
            return True
        rig.host.pause = pause
        task = rig.start(rig.exclusive_plan)
        await asyncio.wait_for(entered.wait(), 10)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert not rig.host.paused and "resume" in rig.host.calls          # the last resort found the pause
        assert (rig.data_dir / RESTORE_FAILED).exists() and read_active(rig.data_dir) is None
        assert [(x["outcome"], x["code"]) for x in rig.receipts()] == [("interrupted", "cancelled")]
        assert rig.runner.status()["id"] is None
    go(body())


def test_his_abort_in_the_restores_hold_past_an_unconfirmed_unload_marks_it(rig):        # PRRT_kwDOVcK35c7A571p
    async def body():
        plan, path = rig.make("restore-hold", ("bench", "ollama:model-a", 19.0),
                              args=("--steps", "2", "--every-ms", "5"))
        rig.when("RUNNING", lambda: rig.ollama.models.append(model("model-a:latest")))   # its client loads it

        async def failing(name):
            raise OSError("timed out")
        rig.ollama.unload = failing                         # the phase ended; its model will not unload
        rig.when("FOREIGN_ABORT", lambda: rig.runner.stop("owner"))   # his Abort as the restore holds
        r = await rig.run(plan, path, limit=600)
        assert [p["end"] for p in r.phases] == ["done"] and "RESTORING" in rig.states
        assert (r.outcome, r.code) == ("foreign_abort", "foreign")
        assert r.metrics["restore/unload_unconfirmed"] == 1.0
        assert unconfirmed_marker(rig)["models"] == ["model-a:latest"]
        assert r.live_gpu is True and rig.host.calls[-3:] == ["resume", "ensure_live", "health"]
        assert any(m["name"] == "model-a:latest" for m in rig.ollama.models)   # truly still loaded
    go(body())


def test_a_refused_pause_after_cpu_work_restores_nothing(rig):                           # review of Codex round 2
    async def body():
        rig.host.pause_result = False                       # refused after the leading CPU phase: nothing paused
        r = await rig.run(rig.lead_cpu_plan, rig.lead_path)
        assert (r.outcome, r.quiet_s) == ("failed", 0.0) and rig.spawned == ["curate"]
        assert "RESTORING" not in rig.states and "resume" not in rig.host.calls
        assert "ensure_live" not in rig.host.calls and not (rig.data_dir / RESTORE_FAILED).exists()
    go(body())
