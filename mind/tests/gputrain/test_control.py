"""GPU runs in the mind (gputrain.control, gputrain.host): GpuRuns and MindHost wired into a real MindApp
(FakeLLM, a fake clock, no bridge), with a fake detector, one fake Ollama seen as the arbiter's admin and as
the runner's lifecycle control, and the stdlib fake trainer as each phase. Nothing here touches the live
Ollama, the bridge, mind-data, the GPU or a live config (the chat conf and the plans are fixture copies)."""
import asyncio
import contextlib
import json
import logging
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from conftest import run
from leeroy_mind import gpucontrol
from leeroy_mind.gpucontrol import KEY
from leeroy_mind.gputrain import control, fake_trainer
from leeroy_mind.gputrain import host as hostmod
from leeroy_mind.gputrain.control import GpuRuns, arguments
from leeroy_mind.gputrain.host import MindHost, chat_model, local_host
from leeroy_mind.gputrain.ledger import (ACTIVE, ATTACH_FAILED, DETECTOR_BLIND, LEDGER, RESTORE_FAILED, STOP,
                                         read_active, read_marker, write_active)
from leeroy_mind.gputrain.foreign import Finding
from leeroy_mind.gputrain.plan import Phase, Plan, digest, dump
from leeroy_mind.gputrain.procs import OllamaError, process_created
from leeroy_mind.gputrain.runner import HOST_WAIT_S, REFUSALS, RunRefused
from leeroy_mind.nightly.gpu import RELEASED_KEEP_ALIVE, norm
from selfies.fakes import known_offline, mind_app

TRAINER = ""
LAB_WORDS = "A Training lab trial holds the GPU. Stop it in the Training tab first."
API_KEY = "sk-invented-never-logged-0123456789"


@pytest.fixture(scope="module", autouse=True)
def _trainer_copy(tmp_path_factory):
    """The stdlib trainer, run from a copy: the live guard refuses a command line naming leeroy_mind."""
    global TRAINER
    copy = tmp_path_factory.mktemp("trainer") / "fake_trainer.py"
    shutil.copyfile(fake_trainer.__file__, copy)
    TRAINER = str(copy)


def whole(name: str) -> dict:
    return {"name": name, "size": 8 << 30, "size_vram": 8 << 30}


class FakeOllamaServer:
    """One Ollama: its model list, up or down, and one log of every call made to it either way."""

    def __init__(self, live: str, embed: str):
        self.live, self.embed = live, embed
        self.up = True
        self.models = [whole(live), whole(embed)]
        self.order: list[str] = []
        self.preloads: list[tuple[str, object]] = []
        self.fail_preload = False
        self.start_fails = 0


class Admin:
    """The arbiter's admin (GpuControl's unload, the hand-over's preload, MindHost's /api/ps)."""

    def __init__(self, o: FakeOllamaServer):
        self.o = o

    async def loaded(self, *, timeout=None):
        if not self.o.up:
            raise OSError("down")
        return [dict(m) for m in self.o.models]

    async def loaded_models(self):
        return [m["name"] for m in await self.loaded()]

    async def unload(self, name):
        self.o.order.append(f"admin-unload:{name}")
        self.o.models = [m for m in self.o.models if m["name"] != name]

    async def preload(self, model, keep_alive, *, options=None):
        self.o.order.append(f"preload:{model}")
        self.o.preloads.append((model, keep_alive))
        if self.o.fail_preload or not self.o.up:
            raise OSError("invented preload failure")
        if all(norm(m["name"]) != norm(model) for m in self.o.models):
            self.o.models.append(whole(model))


class Lifecycle:
    """The runner's Ollama control (procs.Ollama's face)."""
    url = "http://127.0.0.1:1"

    def __init__(self, o: FakeOllamaServer):
        self.o = o
        self.calls: list[str] = []

    async def stop(self):
        self.calls.append("stop")
        self.o.order.append("ollama:stop")
        self.o.up, self.o.models = False, []
        return 100

    async def start(self):
        self.calls.append("start")
        self.o.order.append("ollama:start")
        if self.o.start_fails:
            self.o.start_fails -= 1
            raise OllamaError("start")
        self.o.up = True
        return 100

    async def running(self):
        return self.o.up

    async def listed(self):
        if not self.o.up:
            raise OSError("down")
        return {self.o.live, self.o.embed}

    async def loaded(self):
        if not self.o.up:
            raise OSError("down")
        return [dict(m) for m in self.o.models]

    async def unload(self, name):
        self.o.order.append(f"ollama-unload:{name}")
        self.o.models = [m for m in self.o.models if m["name"] != name]


class Detector:
    """`during[n]` runs inside the n-th preflight's sample (his post landing then); `held` keeps every
    sample open until it is set (his stop pressed meanwhile), `sampling` says one has begun."""

    def __init__(self):
        self.source = SimpleNamespace(bad_rows=0)
        self.preflight_bad_rows = 0
        self.finding: Finding | None = None
        self.fails = False
        self.preflights = 0
        self.during: dict[int, object] = {}
        self.held: asyncio.Event | None = None
        self.sampling = asyncio.Event()

    async def preflight(self, sleep):
        self.preflights += 1
        self.sampling.set()
        if self.held is not None:
            await self.held.wait()
        if (fn := self.during.pop(self.preflights, None)) is not None:
            await asyncio.sleep(0.05)
            fn()
            await asyncio.sleep(0.05)
        if self.fails:
            raise OSError("pdh")
        return self.finding

    def observe(self):
        return None

    def names_of(self, finding):
        return ["invented-game.exe"]


class RealClock:
    def now(self):
        return time.time()

    def monotonic(self):
        return time.monotonic()

    def local(self):
        return datetime.now().astimezone()

    async def sleep(self, s):
        await asyncio.sleep(s)


def write_chat_conf(path: Path, url: str, model: str = "invented-bot-model:latest") -> Path:
    path.write_text(f"# OllamaChat.Url = http://127.0.0.1:9/ignored\nOllamaChat.Url = {url}\n"
                    f'OllamaChat.Model = "{model}"\nOllamaChat.ApiKey = {API_KEY}\n', encoding="utf-8")
    return path


class Rig:
    def __init__(self, tmp_path: Path, *, toml: str = "", prepare=None, active: dict | None = None):
        self.root = tmp_path
        self.data = tmp_path / "mind-data"
        self.data.mkdir(exist_ok=True)
        if active is not None:
            write_active(self.data, active)
        self.app = known_offline(mind_app(self.data, toml=toml, prepare=prepare))
        app = self.app
        self.live, self.embed = app.cfg.models.live, app.cfg.models.embedding
        self.o = FakeOllamaServer(self.live, self.embed)
        app.arbiter.admin = Admin(self.o)
        self.ollama = Lifecycle(self.o)
        self.detector = Detector()
        self.runs: GpuRuns = app.gpu_runs
        self.host: MindHost = self.runs.host
        self.host.lease_wait_s, self.host.poll_s, self.host.live_wait_s = 0.2, 0.01, 1.5
        self.fails: frozenset[str] = frozenset()

        async def fails():
            return self.fails
        self.host._fails = fails
        self.host.chat_conf = write_chat_conf(tmp_path / "mod_ollama_chat.conf", "http://192.0.2.7:11435/api/generate")
        self.states: list[str] = []
        self._at: dict[str, object] = {}
        self.handover: asyncio.Task | None = None
        self.runs.ollama = self.ollama
        self.runs.runner = self.runs.make_runner(
            detector=self.detector, ollama=self.ollama, clock=RealClock(), on_state=self._on_state,
            disk=lambda path: 2000.0, ram=lambda: 64.0, available=lambda: 32.0, gpu=lambda: (1500, 23000))
        self.runs.runner.kill_wait_s = 0.3
        embed = app.llm.embed

        async def warm(model, inputs, **kw):  # Ollama loads the embedding model for an embed call
            out = await embed(model, inputs, **kw)
            if all(norm(m["name"]) != norm(model) for m in self.o.models):
                self.o.models.append(whole(model))
            return out
        app.llm.embed = warm

    # -- plans
    def plan(self, plan_id, *phases, args=("--hang",)) -> Path:
        phases = phases or (("hold", "exclusive", 12.0),)
        plan = Plan(id=plan_id, track="rehearsal", purpose="rehearse the run protocol", prepared=1_799_999_000.0,
                    inputs=(), phases=tuple(Phase(name, gpu, 12.0, vram, (sys.executable, TRAINER, *args))
                                            for name, gpu, vram in phases),
                    disk_gib=10.0, ram_gib=16.0, checks=("kill within 5 s on login",))
        path = self.data / "gputrain" / "plans" / f"{plan_id}.toml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(dump(plan), encoding="utf-8")
        return path

    async def go(self, plan_id="rehearsal-1", *phases, args=("--hang",)) -> asyncio.Task:
        path = self.plan(plan_id, *phases, args=args)
        reply = await self.runs.action({"action": "go", "id": plan_id, "digest": digest(path)})
        assert reply == {"ok": True, "started": True, "id": plan_id}, reply
        return self.runs._task

    # -- states
    def _on_state(self, state):
        self.states.append(str(state))
        fn = self._at.pop(str(state), None)
        if fn:
            fn()

    def at(self, state, fn):
        self._at[state] = fn

    async def until(self, state, timeout=10.0):
        t0 = time.monotonic()
        while state not in self.states:
            assert time.monotonic() - t0 < timeout, (state, self.states)
            await asyncio.sleep(0.01)

    # -- him
    def host_run(self):
        """Host-level tests pause as the run under way (GpuControl refuses a pause for any other run)."""
        self.app.gpu.active_run = lambda: self.host.run_id

    def login(self):
        """What the night scheduler does at his login: the lease inline, the hand-over as a task."""
        if self.app.arbiter.hold("human"):
            self.handover = asyncio.get_running_loop().create_task(self.app.arbiter.hand_over())

    async def handover_done(self):
        if self.handover is not None:
            with contextlib.suppress(Exception):
                await self.handover

    def receipts(self):
        return [(r["id"], r["attempt"], r["outcome"], r["code"]) for r in ledger_rows(self.data)
                if r.get("kind") == "receipt"]


def ledger_rows(data: Path) -> list[dict]:
    path = data / LEDGER
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.is_file() else []


def rig_run(tmp_path, body, **kw):
    async def go():
        rig = Rig(tmp_path, **kw)
        try:
            await asyncio.wait_for(body(rig), 60)
        finally:
            await rig.app.stop()
            await rig.handover_done()
    run(go())


def dead_pid() -> int:
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    return p.pid


def active_state(run_id="rehearsal-1", *, mode="mind", pid: int, attempt=1) -> dict:
    return {"id": run_id, "attempt": attempt, "state": "RUNNING", "index": 0, "phase": "hold", "mode": mode,
            "owner_pid": pid, "started": 1_800_000_000.0, "by": "console", "paused": True, "ollama_stopped": True}


# -- the arguments -------------------------------------------------------------------------------------------

def test_gpu_run_arguments_are_exact():
    for args in ({"action": "plans"}, {"action": "status"}, {"action": "abort"},
                 {"action": "show", "id": "picker-1"}, {"action": "go", "id": "picker-1", "digest": "ab" * 32},
                 {"action": "veto", "guid": 101, "on": True}, {"action": "clear", "marker": "detector_blind"},
                 {"action": "clear", "marker": "restore_failed"}):
        assert arguments(args) == args and GpuRuns.arguments(args) == args
    for bad in (None, {}, [], {"action": "start"}, {"action": "plans", "id": "picker-1"},
                {"action": "show"}, {"action": "show", "id": "Picker 1"}, {"action": "go", "id": "picker-1"},
                {"action": "go", "id": "picker-1", "digest": "AB" * 32}, {"action": "go", "id": "picker-1",
                                                                         "digest": "ab" * 31},
                {"action": "veto", "guid": True, "on": True}, {"action": "veto", "guid": 0, "on": True},
                {"action": "veto", "guid": 101, "on": 1}, {"action": "clear", "marker": "active"},
                {"action": "abort", "now": True}):
        with pytest.raises(ValueError):
            arguments(bad)


# -- his login, his post, his stops (GC3) ------------------------------------------------------------------

def test_login_during_a_run_kills_the_tree_through_the_preempt(tmp_path):
    async def body(rig):
        task = await rig.go("rehearsal-1")
        await rig.until("RUNNING")
        assert rig.app.gpu.paused and rig.app.gpu.run == "rehearsal-1"
        rig.app.arbiter.hold("human")
        await rig.app.arbiter.hand_over()
        r = await task
        assert (r.outcome, r.code) == ("login_abort", "login") and r.kill_ms <= 5000
        assert rig.o.order.index("ollama:start") < rig.o.order.index(f"preload:{rig.live}")
        assert not rig.app.gpu.paused and rig.app.store.get_meta(KEY) is None
        await rig.runs.settled()
        assert not (rig.data / RESTORE_FAILED).exists()
        assert rig.o.preloads == [(rig.live, -1)]  # the hand-over's pin; the check after it loads nothing
    rig_run(tmp_path, body)


def test_login_during_restore_lets_the_hand_over_win(tmp_path):                       # Review Focus 1
    async def body(rig):
        rig.at("RESTORING", rig.login)
        r = await (await rig.go("rehearsal-1", args=("--steps", "2", "--every-ms", "5")))
        await rig.handover_done()
        await rig.runs.settled()
        assert (r.outcome, r.code, r.live_gpu) == ("login_abort", "login", None)
        assert rig.o.preloads == [(rig.live, -1)] and not rig.app.gpu.paused
        assert rig.ollama.calls == ["stop", "start"] and not (rig.data / RESTORE_FAILED).exists()
    rig_run(tmp_path, body)


def test_discord_post_during_a_run_aborts_it(tmp_path):
    async def body(rig):
        task = await rig.go("rehearsal-1")
        await rig.until("RUNNING")
        assert rig.app.gpu.resume_now("discord")
        r = await task
        assert (r.outcome, r.code) == ("login_abort", "discord")
        await rig.runs.settled()
        # nobody took a lease: the mind's own check loads the live model, briefly kept, as a let-go does
        assert rig.o.preloads == [(rig.live, RELEASED_KEEP_ALIVE)]
        assert not (rig.data / RESTORE_FAILED).exists()
    rig_run(tmp_path, body)


def test_the_runs_own_pause_never_stops_it(tmp_path):
    async def body(rig):
        prior, chained = rig.runs._prior, []

        async def counted():
            chained.append(1)
            if prior is not None:
                await prior()
        rig.runs._prior = counted
        r = await (await rig.go("rehearsal-1", args=("--steps", "3", "--every-ms", "5")))
        assert chained, "the run's pause went through the arbiter's preempt and GpuRuns' own"
        assert (r.outcome, r.code, r.live_gpu) == ("done", "", True)
        assert not rig.app.gpu.paused and rig.app.gpu.run is None
        assert rig.o.preloads == [(rig.live, RELEASED_KEEP_ALIVE)]
    rig_run(tmp_path, body)


def test_free_gpu_during_a_run_unloads_nothing(tmp_path):
    async def body(rig):
        task = await rig.go("bench-1", ("bench", "ollama:<live>", 19.0))
        await rig.until("RUNNING")
        rig.o.models.append(whole(rig.live))  # the run's own client loaded the live model
        mark = len(rig.o.order)
        reply = await rig.app.gpu.action({"action": "pause"})
        assert reply["ok"] and reply["unloaded"] == [] and reply["freed_bytes"] == 0
        r = await task
        assert (r.outcome, r.code, r.live_gpu) == ("stopped_by_owner", "free_gpu", None)
        after = rig.o.order[mark:]
        assert not [e for e in after if e.startswith("admin-unload")]  # GpuControl unloaded nothing
        assert f"ollama-unload:{rig.live}" in after  # the run took its own model away
        assert rig.app.gpu.paused and rig.app.gpu.run is None
    rig_run(tmp_path, body)


def test_his_free_gpu_press_ends_the_run_stopped_by_owner_and_keeps_his_pause(tmp_path):
    async def body(rig):
        task = await rig.go("rehearsal-1")
        await rig.until("RUNNING")
        assert (await rig.app.gpu.action({"action": "pause"}))["ok"]
        r = await task
        assert (r.outcome, r.code, r.live_gpu) == ("stopped_by_owner", "free_gpu", None)
        assert rig.ollama.calls == ["stop", "start"] and rig.o.preloads == []
        assert rig.app.gpu.paused and rig.app.gpu.run is None
        assert json.loads(rig.app.store.get_meta(KEY)) == {"at": rig.app.gpu.since}
        await rig.runs.settled()
        assert not (rig.data / RESTORE_FAILED).exists()  # Ollama answers; no live model is owed
        rig.runs.recover()  # a restart keeps it: his own pause carries no run
        assert rig.app.gpu.paused
    rig_run(tmp_path, body)


def test_his_abort_restores_the_guild_and_the_live_model(tmp_path):
    async def body(rig):
        task = await rig.go("rehearsal-1")
        await rig.until("RUNNING")
        assert (await rig.runs.action({"action": "abort"}))["ok"]
        r = await task
        assert (r.outcome, r.code, r.live_gpu) == ("owner_abort", "owner", True)
        assert not rig.app.gpu.paused and rig.o.preloads == [(rig.live, RELEASED_KEEP_ALIVE)]
        reply = await rig.runs.action({"action": "abort"})
        assert reply["ok"] is False and reply["error"] == "no_run"
    rig_run(tmp_path, body)


def test_his_resume_during_a_run_is_his_abort(tmp_path):
    async def body(rig):
        task = await rig.go("rehearsal-1")
        await rig.until("RUNNING")
        assert (await rig.app.gpu.action({"action": "resume"}))["ok"]
        r = await task
        assert (r.outcome, r.code, r.live_gpu) == ("owner_abort", "owner", True)
        assert not rig.app.gpu.paused
    rig_run(tmp_path, body)


def test_his_abort_with_a_lease_waiting_in_the_preempt_restores_without_a_circular_wait(tmp_path):
    """A lease taken as the run resumes the guild (the server's, in its window) hands over through
    GpuRuns.preempt, which waits for this restore's verdict; the restore loads the live model itself."""
    async def body(rig):
        app = rig.app

        def server_lease(reason):
            if reason == "gpu_run" and app.arbiter.hold("server"):
                rig.handover = asyncio.get_running_loop().create_task(app.arbiter.hand_over())
        app.gpu.resume_hooks.append(server_lease)
        task = await rig.go("rehearsal-1")
        await rig.until("RUNNING")
        t0 = time.monotonic()
        assert (await rig.runs.action({"action": "abort"}))["ok"]
        r = await task
        await rig.handover_done()
        assert (r.outcome, r.code, r.live_gpu) == ("owner_abort", "owner", True)
        assert time.monotonic() - t0 < 10  # not the preempt's 25 s
        assert rig.o.preloads[0] == (rig.live, -1)  # pinned, as the lease's own hand-over pins it
        assert not (rig.data / RESTORE_FAILED).exists()
    rig_run(tmp_path, body)


def test_the_night_taking_the_gpu_after_the_resume_owes_no_live_model(tmp_path):
    async def body(rig):
        sched = rig.app.night_scheduler

        def night_starts(reason):
            if reason == "gpu_run":
                sched.running_night = lambda: "2026-10-29"
        rig.app.gpu.resume_hooks.append(night_starts)
        r = await (await rig.go("rehearsal-1", args=("--steps", "2", "--every-ms", "5")))
        assert (r.outcome, r.code, r.live_gpu) == ("done", "", None)
        await rig.runs.settled()
        assert rig.o.preloads == [] and not (rig.data / RESTORE_FAILED).exists()
    rig_run(tmp_path, body)


def test_a_run_on_his_own_free_gpu_never_ends_it(tmp_path):
    async def body(rig):
        assert (await rig.app.gpu.action({"action": "pause"}))["ok"]
        since = rig.app.gpu.since
        r = await (await rig.go("rehearsal-1", args=("--steps", "2", "--every-ms", "5")))
        assert (r.outcome, r.code, r.live_gpu) == ("done", "", None)  # no live model owed
        assert rig.app.gpu.paused and rig.app.gpu.since == since and rig.app.gpu.run is None
        assert rig.o.preloads == []
        await rig.runs.settled()
        assert not (rig.data / RESTORE_FAILED).exists()
    rig_run(tmp_path, body)


def test_a_hand_over_that_cannot_load_the_live_model_marks_restore_failed(tmp_path):
    from leeroy_mind.health import FAIL, _gpu_run
    async def body(rig):
        task = await rig.go("rehearsal-1")
        await rig.until("RUNNING")
        rig.o.fail_preload = True
        rig.login()
        r = await task
        assert (r.outcome, r.live_gpu) == ("login_abort", None)
        await rig.runs.settled()
        marker = json.loads((rig.data / RESTORE_FAILED).read_text(encoding="utf-8"))
        assert (marker["id"], marker["code"]) == ("rehearsal-1", "handover")
        check = _gpu_run(rig.data)
        assert check.status == FAIL and "live model not restored after GPU run rehearsal-1" in check.text
    rig_run(tmp_path, body)


def test_a_refused_pause_refuses_the_run_in_gpu_controls_words(tmp_path):                         # D1
    async def body(rig):
        rig.at("PAUSING", lambda: rig.app.arbiter.hold("training_lab"))
        task = await rig.go("rehearsal-1")
        with pytest.raises(RunRefused) as refused:
            await task
        assert (refused.value.refusal.code, refused.value.refusal.words) == ("gpu_held", LAB_WORDS)
        assert not rig.app.gpu.paused and rig.ollama.calls == [] and rig.receipts() == []
    rig_run(tmp_path, body)


def test_a_login_in_a_leading_cpu_phase_reaches_the_run_through_the_preempt(tmp_path):
    async def body(rig):
        task = await rig.go("photo-1", ("curate", "none", 0.0), ("train", "exclusive", 12.0))
        await rig.until("RUNNING")
        rig.login()  # nothing paused: no resume hook, only the lease the hand-over preempts for
        r = await task
        await rig.handover_done()
        assert (r.outcome, r.code) == ("login_abort", "login") and not rig.app.gpu.paused
        assert rig.ollama.calls == []
    rig_run(tmp_path, body)


def test_his_discord_post_during_a_leading_cpu_phase_refuses_the_gpu_part(tmp_path):        # PM ruling G5-1
    async def body(rig):
        task = await rig.go("photo-1", ("curate", "none", 0.0), ("train", "exclusive", 12.0),
                            args=("--steps", "20", "--every-ms", "50"))
        await rig.until("RUNNING")  # the CPU phase: nothing paused, the guild talks
        reply = await rig.app.discord.handle({"action": "post", "channel": "dm:101",
                                              "text": "Are the spare flasks ready for the next raid?"})
        assert reply["ok"] and "discord" in rig.app.arbiter.holders  # his post's own presence: its lease
        r = await task
        assert (r.outcome, r.code, r.live_gpu, r.quiet_s) == ("login_abort", "owner_active", None, 0.0)
        assert not rig.app.gpu.paused and rig.app.store.get_meta(KEY) is None and rig.ollama.calls == []
        assert "PAUSING" not in rig.states and read_active(rig.data) is None
        assert rig.receipts() == [("photo-1", 1, "login_abort", "owner_active")]
        assert "discord" in rig.app.arbiter.holders  # his conversation keeps its lease and its model
    rig_run(tmp_path, body)


def test_a_go_while_he_is_talking_on_discord_is_refused_and_changes_nothing(tmp_path):     # PM ruling G5-1
    async def body(rig):
        rig.app.discord_talk.take_lease("post")  # what his post takes first (DiscordTalk.on_his_post)
        assert rig.host.refusal() == ("owner_active", REFUSALS["owner_active"].words)
        path = rig.plan("rehearsal-1")
        shown = await rig.runs.action({"action": "show", "id": "rehearsal-1"})
        assert "Discord quiet FAIL (the guild is answering you)" in shown["preview"]
        assert "nothing else holds the GPU ok" in shown["preview"]
        reply = await rig.runs.action({"action": "go", "id": "rehearsal-1", "digest": digest(path)})
        assert reply == {"ok": False, "error": "owner_active", "message": REFUSALS["owner_active"].words}
        assert not rig.app.gpu.paused and not rig.runs.active and rig.ollama.calls == []
        cpu = rig.plan("export-1", ("export", "none", 0.0), args=("--steps", "1", "--every-ms", "5"))
        reply = await rig.runs.action({"action": "go", "id": "export-1", "digest": digest(cpu)})
        assert reply["ok"]  # CPU-only work needs no quiet guild
        assert (await rig.runs._task).outcome == "done"
    rig_run(tmp_path, body)


def test_shutdown_drain_kills_and_starts_ollama(tmp_path):
    async def body(rig):
        task = await rig.go("rehearsal-1")
        await rig.until("RUNNING")
        await rig.app.stop()
        r = task.result()
        assert (r.outcome, r.code) == ("interrupted", "shutdown") and rig.ollama.calls[-1] == "start"
        assert read_active(rig.data) is None
        with contextlib.closing(sqlite3.connect(rig.data / "mind.db")) as db:
            stored = db.execute("SELECT value FROM meta WHERE key=?", (KEY,)).fetchone()[0]
            assert json.loads(stored)["run"] == "rehearsal-1"  # the next start clears it
            assert db.execute("SELECT outcome FROM gpu_run").fetchall() == [("interrupted",)]
    rig_run(tmp_path, body)


# -- the next start ------------------------------------------------------------------------------------------

def test_start_after_a_crash_records_interrupted_and_clears_the_runs_pause(tmp_path):
    async def go():
        rig = Rig(tmp_path, active=active_state(pid=dead_pid()),
                  prepare=lambda s: s.set_meta(KEY, json.dumps({"at": 1.0, "run": "rehearsal-1"})))
        try:
            assert rig.receipts() == [("rehearsal-1", 1, "interrupted", "crashed")]
            assert not rig.app.gpu.paused and rig.app.store.get_meta(KEY) is None
            assert read_active(rig.data) is None and rig.runs.ollama_owed
            assert [tuple(r) for r in rig.app.store.conn.execute("SELECT outcome FROM gpu_run")] == [("interrupted",)]
            rig.o.up = False
            await rig.runs.ensure_ollama()  # the background check run() starts
            assert rig.ollama.calls == ["start"] and rig.o.up and not rig.runs.ollama_owed
        finally:
            await rig.app.stop()
    run(go())


def test_start_does_not_write_a_second_receipt_for_an_attempt(tmp_path):
    async def go():
        first = Rig(tmp_path, active=active_state(pid=dead_pid()))
        await first.app.stop()
        write_active(first.data, active_state(pid=dead_pid()))  # the receipt is written, the clear was not
        rig = Rig(tmp_path)
        try:
            assert rig.receipts() == [("rehearsal-1", 1, "interrupted", "crashed")]
            assert read_active(rig.data) is None
        finally:
            await rig.app.stop()
    run(go())


def test_start_ensures_ollama_and_marks_when_it_will_not_start(tmp_path):
    async def go():
        rig = Rig(tmp_path, active=active_state(pid=dead_pid()))
        try:
            rig.o.up, rig.o.start_fails = False, 2
            await rig.runs.ensure_ollama()
            marker = json.loads((rig.data / RESTORE_FAILED).read_text(encoding="utf-8"))
            assert (marker["id"], marker["code"]) == ("rehearsal-1", "ollama_start")
        finally:
            await rig.app.stop()
    run(go())


def test_start_keeps_his_own_free_gpu(tmp_path):
    async def go():
        rig = Rig(tmp_path, prepare=lambda s: s.set_meta(KEY, json.dumps({"at": 1.0})))
        try:
            assert rig.app.gpu.paused and rig.app.gpu.run is None and not rig.runs.ollama_owed
        finally:
            await rig.app.stop()
    run(go())


def test_start_clears_a_runs_pause_left_without_active_json(tmp_path):
    async def go():
        rig = Rig(tmp_path, prepare=lambda s: s.set_meta(KEY, json.dumps({"at": 1.0, "run": "rehearsal-1"})))
        try:
            assert not rig.app.gpu.paused and rig.app.store.get_meta(KEY) is None
            assert rig.receipts() == []  # a clean shutdown wrote it already
            assert rig.runs.ollama_owed  # its drain started Ollama, or meant to: checked once run() starts
            rig.o.up, rig.o.start_fails = False, 2
            await rig.runs.ensure_ollama()
            marker = json.loads((rig.data / RESTORE_FAILED).read_text(encoding="utf-8"))
            assert (marker["id"], marker["code"]) == ("rehearsal-1", "ollama_start")
        finally:
            await rig.app.stop()
    run(go())


def test_start_asks_a_live_cli_run_to_stop_and_waits(tmp_path):
    cli = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    data = tmp_path / "mind-data"
    data.mkdir()

    def cli_stops():  # the CLI's runner sees the request, ends and clears active.json
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if (data / STOP).exists():
                time.sleep(0.5)
                while True:
                    try:
                        (data / ACTIVE).unlink()
                        return
                    except PermissionError:  # Windows: the start is reading it this instant
                        if time.monotonic() >= deadline:
                            raise
                        time.sleep(0.02)
            time.sleep(0.02)

    async def go():
        stopper = threading.Thread(target=cli_stops)
        stopper.start()
        try:
            rig = Rig(tmp_path, active=active_state(mode="cli", pid=cli.pid),
                      prepare=lambda s: s.set_meta(KEY, json.dumps({"at": 1.0, "run": "rehearsal-1"})))
        finally:
            stopper.join()
        try:
            assert (data / STOP).exists() and read_active(data) is None
            assert rig.receipts() == [] and not rig.app.gpu.paused and rig.runs.ollama_owed
        finally:
            await rig.app.stop()
    try:
        run(go())
    finally:
        cli.kill()
        cli.wait()


def test_a_live_cli_run_that_does_not_stop_is_left_alone(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(control, "CLI_STOP_WAIT_S", 0.3)
    cli = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])

    async def go():
        rig = Rig(tmp_path, active=active_state(mode="cli", pid=cli.pid))
        try:
            assert read_active(rig.data)["owner_pid"] == cli.pid and rig.receipts() == []
            assert not rig.runs.ollama_owed  # its GPU, its Ollama
        finally:
            await rig.app.stop()
    try:
        with caplog.at_level(logging.INFO, logger="leeroy_mind"):
            run(go())
    finally:
        cli.kill()
        cli.wait()
    assert "gpu_run_cli_alive" in caplog.text


def test_a_cli_owner_pid_reused_by_another_process_is_a_gone_owner(tmp_path):                 # G5 review M4
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])  # alive, on the old pid
    try:
        born = process_created(other.pid)
        assert born is not None
        state = dict(active_state(mode="cli", pid=other.pid), owner_created=born + 1)   # the CLI's own was earlier

        async def body(rig):
            assert not (rig.data / STOP).exists()          # never asked, never waited for
            assert rig.receipts() == [("rehearsal-1", 1, "interrupted", "crashed")]
            assert read_active(rig.data) is None and rig.runs.ollama_owed
        t0 = time.monotonic()
        rig_run(tmp_path, body, active=state)
        assert time.monotonic() - t0 < control.CLI_STOP_WAIT_S / 2
    finally:
        other.kill()
        other.wait()


def test_a_live_cli_run_with_its_own_creation_time_is_still_asked_to_stop(tmp_path, monkeypatch):  # G5 review M4
    monkeypatch.setattr(control, "CLI_STOP_WAIT_S", 0.3)
    cli = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        state = dict(active_state(mode="cli", pid=cli.pid), owner_created=process_created(cli.pid))

        async def body(rig):
            assert (rig.data / STOP).exists() and read_active(rig.data)["owner_pid"] == cli.pid
            assert rig.receipts() == []
        rig_run(tmp_path, body, active=state)
    finally:
        cli.kill()
        cli.wait()


def late_cli(tmp_path, monkeypatch):
    """A live CLI-mode run that does not stop within the start's wait (shortened here)."""
    monkeypatch.setattr(control, "CLI_STOP_WAIT_S", 0.3)
    monkeypatch.setattr(control, "CLI_END_POLL_S", 0.02)
    cli = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    return cli, dict(active_state(mode="cli", pid=cli.pid), owner_created=process_created(cli.pid))


def test_a_cli_run_still_stopping_past_the_bound_keeps_the_guild_paused_and_ollama_alone(tmp_path,
                                                                                          monkeypatch):  # PM 2
    from leeroy_mind import health
    cli, state = late_cli(tmp_path, monkeypatch)

    async def body(rig):
        gpu = rig.app.gpu
        assert gpu.paused and gpu.run == "rehearsal-1"                   # started with the run's pause
        assert json.loads(rig.app.store.get_meta(KEY))["run"] == "rehearsal-1"
        assert read_marker(rig.data, RESTORE_FAILED)["code"] == "cli_stop_late"
        check = health._gpu_run(rig.data)
        assert check.status == health.FAIL and "cli_stop_late" in check.text
        assert rig.receipts() == [] and read_active(rig.data)["owner_pid"] == cli.pid
        waiter = asyncio.create_task(rig.runs.after_cli())
        await asyncio.sleep(0.3)
        assert not waiter.done() and gpu.paused                         # its GPU while its active.json stays
        assert rig.ollama.calls == [] and rig.o.preloads == [] and not any(
            step.startswith(("admin-unload", "preload")) for step in rig.o.order)
        (rig.data / ACTIVE).unlink()                                    # the CLI run gave the GPU back
        await asyncio.wait_for(waiter, 10)
        assert not gpu.paused and rig.app.store.get_meta(KEY) is None
        assert not (rig.data / RESTORE_FAILED).exists()                 # the live model confirmed
    try:
        rig_run(tmp_path, body, active=state)
    finally:
        cli.kill()
        cli.wait()


def test_a_late_cli_run_that_dies_without_clearing_is_recorded_and_the_guild_resumes(tmp_path,
                                                                                       monkeypatch):  # PM 2
    cli, state = late_cli(tmp_path, monkeypatch)

    async def body(rig):
        waiter = asyncio.create_task(rig.runs.after_cli())
        await asyncio.sleep(0.1)
        cli.kill()
        cli.wait()
        await asyncio.wait_for(waiter, 10)
        assert rig.receipts() == [("rehearsal-1", 1, "interrupted", "crashed")] and read_active(rig.data) is None
        assert not rig.app.gpu.paused and not (rig.data / RESTORE_FAILED).exists()
    try:
        rig_run(tmp_path, body, active=state)
    finally:
        cli.kill()
        cli.wait()


def ollama_touched(rig, mark: int) -> list[str]:
    """Every Ollama step since `mark`: a preload, an unload, a start or a stop."""
    return [s for s in rig.o.order[mark:] if s.startswith(("preload", "admin-unload", "ollama"))]


async def end_hold(rig, how: str) -> asyncio.Task:
    """His Resume (then the next lease), his post, or his login, while the late CLI run's hold stands: the
    hand-over each brings, as a task."""
    gpu, arbiter = rig.app.gpu, rig.app.arbiter
    if how == "resume":
        await gpu.action({"action": "resume"})
        assert arbiter.hold("server")
        return asyncio.create_task(arbiter.hand_over())
    if how == "post":
        gpu.resume_now("discord")
        rig.app.discord_talk.take_lease("post")
        (task,) = tuple(rig.app.discord_talk._handbacks)
        return task
    rig.login()
    return rig.handover


@pytest.mark.parametrize("how", ["resume", "post", "login"])
def test_nothing_ends_a_late_cli_hold_into_ollama_until_its_active_json_goes(tmp_path, monkeypatch,
                                                                              how):        # fix round 1, item 1
    cli, state = late_cli(tmp_path, monkeypatch)

    async def body(rig):
        assert rig.app.gpu.paused and rig.app.gpu.run == "rehearsal-1"
        rig.o.models = []                                                # the CLI run left Ollama empty
        waiter = asyncio.create_task(rig.runs.after_cli())
        mark = len(rig.o.order)
        hand_over = await end_hold(rig, how)
        await asyncio.sleep(0.4)
        assert ollama_touched(rig, mark) == [] and not hand_over.done()   # it waits for the CLI run
        (rig.data / ACTIVE).unlink()                                     # the CLI run gave the GPU back
        await asyncio.wait_for(asyncio.gather(hand_over, waiter), 10)
        assert f"preload:{rig.live}" in ollama_touched(rig, mark)         # then the live model, as owed
        assert not rig.app.gpu.paused and not (rig.data / RESTORE_FAILED).exists()
    try:
        rig_run(tmp_path, body, active=state)
    finally:
        cli.kill()
        cli.wait()


@pytest.mark.parametrize("how, held", [("resume", True), ("post", True), ("login", False)])
def test_a_late_cli_run_past_the_hand_overs_bound_keeps_ollama_alone(tmp_path, monkeypatch, caplog, how,
                                                                     held):                # fix round 1, item 1
    cli, state = late_cli(tmp_path, monkeypatch)
    monkeypatch.setattr(control, "CLI_HANDOVER_WAIT_S", 0.2, raising=False)

    async def body(rig):
        gpu = rig.app.gpu
        rig.o.models = []                                                # the CLI run left Ollama empty
        waiter = asyncio.create_task(rig.runs.after_cli())
        mark = len(rig.o.order)
        hand_over = await end_hold(rig, how)
        with pytest.raises(control.CliStillStopping):
            await asyncio.wait_for(hand_over, 10)
        assert ollama_touched(rig, mark) == []
        assert read_marker(rig.data, RESTORE_FAILED)["code"] == "cli_stop_late"
        # his Resume or post gets the run's pause back; his login only waits; the gate is held either way
        assert gpu.paused is held and (gpu.run == "rehearsal-1") is held and gpu.gate.paused
        (rig.data / ACTIVE).unlink()
        await asyncio.wait_for(waiter, 10)
        assert not gpu.paused and f"preload:{rig.live}" in ollama_touched(rig, mark)   # the owed hand-over
    try:
        with caplog.at_level(logging.INFO, logger="leeroy_mind"):
            rig_run(tmp_path, body, active=state)
    finally:
        cli.kill()
        cli.wait()
    assert "gpu_run_cli_handover_held" in caplog.text and "code=cli_still_stopping" in caplog.text


def test_his_resume_ends_his_pause_but_not_the_late_cli_runs_block(tmp_path, monkeypatch):   # fix round 2, 1 and 3
    from leeroy_mind import gpucontrol
    from leeroy_mind.nightly.gpu import LiveLeaseHeld
    cli, state = late_cli(tmp_path, monkeypatch)

    async def body(rig):
        gpu, arb = rig.app.gpu, rig.app.arbiter
        reply = await gpu.action({"action": "resume"})
        assert reply["ok"] and not gpu.paused and gpu.gate.paused        # his pause ended; the gate stays held
        assert reply["message"] == gpucontrol.RUN_STOPPING != "GPU use resumed."
        await asyncio.sleep(0.2)
        mark = len(rig.o.order)
        assert arb.reflection_allowed() is False                        # no night while the CLI run stops
        for step in (lambda: arb.ensure_model(rig.app.cfg.models.reflection), arb.make_room):
            with pytest.raises(LiveLeaseHeld) as refused:
                await step()
            assert refused.value.holders == {"gpu_run_cli"}
        with pytest.raises(LiveLeaseHeld) as refused:
            async with arb.borrow("selfie-test"):
                pass
        assert refused.value.holders == {"gpu_run_cli"}
        assert ollama_touched(rig, mark) == []
        waiter = asyncio.create_task(rig.runs.after_cli())
        (rig.data / ACTIVE).unlink()                                    # the CLI run gave the GPU back
        await asyncio.wait_for(waiter, 10)
        assert arb.reflection_allowed() is True and arb.run_hold is None
        await arb.make_room()                                           # normal again: it may unload
        assert any(s.startswith("admin-unload") for s in rig.o.order[mark:])
    try:
        rig_run(tmp_path, body, active=state)
    finally:
        cli.kill()
        cli.wait()


def test_his_free_gpu_during_a_late_cli_run_answers_at_once_and_unloads_nothing(tmp_path,
                                                                               monkeypatch):  # fix round 2, item 2
    cli, state = late_cli(tmp_path, monkeypatch)

    async def body(rig):
        gpu, arb = rig.app.gpu, rig.app.arbiter
        waiter = asyncio.create_task(rig.runs.after_cli())
        rig.login()                                    # his login ends the hold; its hand-over waits for the CLI run
        await asyncio.sleep(0.2)
        assert not rig.handover.done() and not arb._lock.locked()     # waiting, holding nothing of the arbiter's
        arb._holders.discard("human")                  # he logs out again before the CLI run is gone
        mark = len(rig.o.order)
        t0 = time.monotonic()
        reply = await asyncio.wait_for(gpu.action({"action": "pause"}), 5)   # his Free GPU
        assert time.monotonic() - t0 < 2 and reply["ok"] and reply["unloaded"] == []
        assert gpu.paused and gpu.run is None and ollama_touched(rig, mark) == []
        (rig.data / ACTIVE).unlink()
        await asyncio.wait_for(asyncio.gather(waiter, rig.handover), 10)
        assert gpu.paused and gpu.run is None                           # his own pause stands
    try:
        rig_run(tmp_path, body, active=state)
    finally:
        cli.kill()
        cli.wait()


def test_an_offline_raid_due_during_a_late_cli_block_waits_without_ollama(tmp_path, monkeypatch):  # fix round 3, 1
    from leeroy_mind.llm.client import GpuPaused
    cli, state = late_cli(tmp_path, monkeypatch)
    monkeypatch.setattr(control, "CLI_HANDOVER_WAIT_S", 0.2)

    async def body(rig):
        ports = rig.app.guild.ports
        await rig.app.gpu.action({"action": "resume"})                  # his Resume ends his pause, not the block
        assert not rig.app.gpu.paused and ports.gpu_paused()            # a due raid does not even try
        waiter = asyncio.create_task(rig.runs.after_cli())
        mark = len(rig.o.order)
        with pytest.raises(GpuPaused):                                  # one that tries anyway waits, as for a pause
            await ports.acquire_gpu("offline_raid")
        assert ollama_touched(rig, mark) == []
        (rig.data / ACTIVE).unlink()
        await asyncio.wait_for(waiter, 10)
        assert not ports.gpu_paused()
    try:
        rig_run(tmp_path, body, active=state)
    finally:
        cli.kill()
        cli.wait()


def test_a_failure_before_the_waiter_is_registered_leaves_no_block(tmp_path, monkeypatch):     # fix round 3, item 2
    from leeroy_mind.app import MindApp
    cli, state = late_cli(tmp_path, monkeypatch)
    register = MindApp.register_background

    def failing(self, factory):
        if getattr(factory, "__name__", "") == "after_cli":
            raise RuntimeError("invented: the waiter could not be registered")
        return register(self, factory)
    monkeypatch.setattr(MindApp, "register_background", failing)

    async def body(rig):
        assert rig.app.arbiter.run_hold is None and rig.app.arbiter.reflection_allowed()
        assert not rig.app.gpu.paused                                   # the run's pause ended by the recovery
        assert read_marker(rig.data, RESTORE_FAILED)["code"] == "recover_failed"
    try:
        rig_run(tmp_path, body, active=state)
    finally:
        cli.kill()
        cli.wait()


def test_a_late_cli_run_with_an_unreadable_id_is_held_all_the_same(tmp_path, monkeypatch):   # fix round 1, item 3
    cli, state = late_cli(tmp_path, monkeypatch)
    state["id"] = "Not A Plan Id"

    async def body(rig):
        gpu = rig.app.gpu
        assert gpu.paused and gpu.run is None                            # a stored pause naming no run
        assert json.loads(rig.app.store.get_meta(KEY)) == {"at": gpu.since}
        assert read_marker(rig.data, RESTORE_FAILED)["code"] == "cli_stop_late"
        mark = len(rig.o.order)
        waiter = asyncio.create_task(rig.runs.after_cli())
        await asyncio.sleep(0.3)
        assert gpu.paused and ollama_touched(rig, mark) == []
        (rig.data / ACTIVE).unlink()
        await asyncio.wait_for(waiter, 10)
        assert not gpu.paused and rig.app.store.get_meta(KEY) is None   # the hold it took is ended
        assert not (rig.data / RESTORE_FAILED).exists()
    try:
        rig_run(tmp_path, body, active=state)
    finally:
        cli.kill()
        cli.wait()


def test_his_free_gpu_during_a_late_cli_run_stays_his(tmp_path, monkeypatch):                    # PM ruling 2
    cli, state = late_cli(tmp_path, monkeypatch)

    async def body(rig):
        gpu = rig.app.gpu
        waiter = asyncio.create_task(rig.runs.after_cli())
        reply = await gpu.action({"action": "pause"})                    # his Free GPU: the pause becomes his
        assert reply["ok"] and gpu.run is None
        (rig.data / ACTIVE).unlink()
        await asyncio.wait_for(waiter, 10)
        assert gpu.paused and gpu.run is None and json.loads(rig.app.store.get_meta(KEY)) == {"at": gpu.since}
        assert not (rig.data / RESTORE_FAILED).exists()                 # nothing owed while his pause stands
    try:
        rig_run(tmp_path, body, active=state)
    finally:
        cli.kill()
        cli.wait()


async def live_reply(app) -> str:
    """One live request as the talk pipeline makes it: through the LLM scheduler (the gate checks it there and
    again around the job) to /api/chat."""
    from leeroy_mind.llm.presets import LIVE
    from leeroy_mind.llm.scheduler import Priority

    async def job(llm):
        result = await llm.chat(app.cfg.models.live, [{"role": "user", "content": "invented line"}],
                                options=dict(LIVE.options), think=False)
        return result.text
    return await app.scheduler.submit(Priority.REPLY_HUMAN, job)


def test_his_login_during_a_late_cli_hold_reaches_no_model_until_the_run_is_gone(tmp_path, monkeypatch):
    """Owner ruling 2026-12-08 (PRRT_kwDOVcK35c7A0R8w): his login ends the pause, but the model gate stays held
    while the late CLI run holds the GPU, so no reply, embedding or preload reaches Ollama; once after_cli is
    done the gate opens and a held reply goes out."""
    from leeroy_mind.llm.client import GpuPaused
    from leeroy_mind.llm.scheduler import Priority
    cli, state = late_cli(tmp_path, monkeypatch)
    monkeypatch.setattr(control, "CLI_HANDOVER_WAIT_S", 0.2)

    async def body(rig):
        app, gpu = rig.app, rig.app.gpu
        llm = app.llm
        rig.o.models = []                                                # the CLI run left Ollama empty
        waiter = asyncio.create_task(rig.runs.after_cli())
        mark, asked = len(rig.o.order), len(llm.calls)
        rig.login()                                                      # his login: the pause ends
        with pytest.raises(control.CliStillStopping):
            await asyncio.wait_for(rig.handover, 10)                     # its hand-over gives up, as before
        assert not gpu.paused and gpu.gate.paused                        # the pause is over, the gate is held
        for _ in range(3):
            with pytest.raises(GpuPaused):
                await live_reply(app)
            with pytest.raises(GpuPaused):
                await app.scheduler.submit(Priority.EXTRACTION, lambda llm: llm.embed(app.cfg.models.embedding,
                                                                                      ["invented"]))
            await asyncio.sleep(0.05)
        assert len(llm.calls) == asked and ollama_touched(rig, mark) == []   # no /api/chat, embed or preload
        assert app.owed._paused()                                        # his messages are held meanwhile
        (rig.data / ACTIVE).unlink()                                     # the CLI run gave the GPU back
        await asyncio.wait_for(waiter, 10)
        assert not gpu.gate.paused and app.arbiter.run_hold is None and not app.owed._paused()
        assert f"preload:{rig.live}" in ollama_touched(rig, mark)        # after_cli's own live model, after the lift
        assert await live_reply(app) == "(nothing)"                      # the held reply goes out
        assert llm.calls[-1]["model"] == app.cfg.models.live
    try:
        rig_run(tmp_path, body, active=state)
    finally:
        cli.kill()
        cli.wait()


@pytest.mark.parametrize("stored, his", [
    ({"run": "rehearsal-1", "attempt": 1}, False),   # this run's hold, from the mind before the restart: adopted
    ({"run": "rehearsal-1"}, False),                 # one older code stored without the attempt: replaced
    ({"run": "picker-1"}, False),                    # another run's, left by a crash: replaced
    ({}, True),                                      # his own Free GPU: it stays
], ids=["same_run", "no_attempt", "other_run", "his_own"])
def test_a_restart_during_a_late_cli_run_ends_a_run_pause_and_keeps_his(tmp_path, monkeypatch, stored,
                                                                         his):       # PRRT_kwDOVcK35c7BdYFi
    """A mind restarting while a CLI run is still stopping finds a pause restored from mind.db: a run's is this
    run's hold (adopted, or replaced by it), which after_cli ends once the run is gone, the live model back;
    his own stays."""
    cli, state = late_cli(tmp_path, monkeypatch)
    pause = json.dumps({"at": 1.0, **stored})

    async def body(rig):
        gpu, runs = rig.app.gpu, rig.runs
        assert gpu.paused and (gpu.run is None) is his and (runs._cli_late["since"] is None) is his
        if not his:
            assert gpu.run == "rehearsal-1" and json.loads(rig.app.store.get_meta(KEY))["attempt"] == 1
        rig.o.models = []                                                # the CLI run left Ollama empty
        mark = len(rig.o.order)
        waiter = asyncio.create_task(runs.after_cli())
        (rig.data / ACTIVE).unlink()                                     # the CLI run gave the GPU back
        await asyncio.wait_for(waiter, 10)
        assert not (rig.data / RESTORE_FAILED).exists()
        if his:
            assert gpu.paused and gpu.run is None and json.loads(rig.app.store.get_meta(KEY)) == {"at": 1.0}
        else:
            assert not gpu.paused and rig.app.store.get_meta(KEY) is None
            assert f"preload:{rig.live}" in ollama_touched(rig, mark)    # the live model back
    try:
        rig_run(tmp_path, body, active=state, prepare=lambda s: s.set_meta(KEY, pause))
    finally:
        cli.kill()
        cli.wait()


RUN_STOPPING_REPLY = {"ok": False, "error": "run_stopping", "message": gpucontrol.RUN_STOPPING}


@pytest.mark.parametrize("exits", ["at_once", "later"])
def test_a_go_in_the_late_cli_gap_is_refused_and_no_receipt_touches_it(tmp_path, monkeypatch, exits):  # G6 merge
    """His go after the late CLI run removed its active.json but before after_cli saw it gone: refused, so no
    mind run joins the CLI run's hold, and after_cli writes nothing for, and deletes nothing of, another run."""
    cli, state = late_cli(tmp_path, monkeypatch)

    async def body(rig):
        gpu, runs = rig.app.gpu, rig.runs
        assert gpu.paused and gpu.run == "rehearsal-1" and runs._cli_late is not None
        (rig.data / ACTIVE).unlink()                                     # the CLI run cleared its active.json
        if exits == "at_once":
            cli.kill()
            cli.wait()
        mark = len(rig.o.order)
        path = rig.plan("train-9", ("train", "exclusive", 12.0))
        reply = await runs.action({"action": "go", "id": "train-9", "digest": digest(path)})   # his go in the gap
        assert reply == RUN_STOPPING_REPLY
        assert not runs.active and read_active(rig.data) is None and ledger_rows(rig.data) == []
        assert gpu.paused and gpu.run == "rehearsal-1" and ollama_touched(rig, mark) == []
        waiter = asyncio.create_task(runs.after_cli())
        await asyncio.sleep(0.2)
        cli.kill()
        cli.wait()                                                       # the CLI process ends
        await asyncio.wait_for(waiter, 10)
        assert rig.receipts() == [] and read_active(rig.data) is None
        assert not gpu.paused and runs._cli_late is None and rig.app.arbiter.run_hold is None
    try:
        rig_run(tmp_path, body, active=state)
    finally:
        cli.kill()
        cli.wait()


def test_no_go_starts_until_after_cli_is_done_and_one_after_it_is_accepted(tmp_path, monkeypatch):  # G6 merge
    cli, state = late_cli(tmp_path, monkeypatch)

    async def body(rig):
        runs = rig.runs
        confirming, release = asyncio.Event(), asyncio.Event()
        ensure_live = rig.host.ensure_live

        async def slow_confirm():                                       # after_cli's last step, held open
            confirming.set()
            await release.wait()
            return await ensure_live()
        rig.host.ensure_live = slow_confirm
        waiter = asyncio.create_task(runs.after_cli())
        (rig.data / ACTIVE).unlink()                                     # the CLI run gave the GPU back
        await asyncio.wait_for(confirming.wait(), 10)
        path = rig.plan("train-9", ("train", "exclusive", 12.0))
        go = {"action": "go", "id": "train-9", "digest": digest(path)}
        assert await runs.action(go) == RUN_STOPPING_REPLY             # after_cli is not done yet
        assert not runs.active and ledger_rows(rig.data) == []
        release.set()
        await asyncio.wait_for(waiter, 10)
        rig.host.ensure_live = ensure_live
        task = await rig.go("train-9", ("train", "exclusive", 12.0))    # after_cli done: his go is accepted
        await rig.until("RUNNING")
        assert rig.app.gpu.run == "train-9" and read_active(rig.data)["id"] == "train-9" and not task.done()
    try:
        rig_run(tmp_path, body, active=state)
    finally:
        cli.kill()
        cli.wait()


@pytest.mark.parametrize("cli_alive", [True, False])
@pytest.mark.parametrize("other", [{"id": "rehearsal-2"}, {"attempt": 2}, {"mode": "mind"},
                                   {"owner_created": 12345}], ids=["id", "attempt", "mode", "owner_created"])
def test_after_cli_never_takes_another_runs_active_json_for_the_cli_runs(tmp_path, monkeypatch, caplog, other,
                                                                         cli_alive):     # G6 merge review
    cli, state = late_cli(tmp_path, monkeypatch)

    async def body(rig):
        runs = rig.runs
        write_active(rig.data, dict(state, **other))                     # not the late CLI run's file
        before = (rig.data / ACTIVE).read_bytes()
        if not cli_alive:
            cli.kill()
            cli.wait()
        assert runs._cli_gone(runs._cli_late) and rig.app.arbiter.run_hold is None
        await asyncio.wait_for(runs.after_cli(), 10)
        assert (rig.data / ACTIVE).read_bytes() == before                # left alone
        assert rig.receipts() == [] and runs._cli_late is None and not rig.app.gpu.paused
    try:
        with caplog.at_level(logging.INFO, logger="leeroy_mind"):
            rig_run(tmp_path, body, active=state)
    finally:
        cli.kill()
        cli.wait()
    assert "gpu_run_cli_active_other" in caplog.text and "code=stale" in caplog.text


# -- go, plans, show, status, clear -------------------------------------------------------------------------

def test_go_with_a_stale_digest_is_refused_plan_changed(tmp_path):                         # Review Focus 5
    async def body(rig):
        rig.plan("rehearsal-1")
        reply = await rig.runs.action({"action": "go", "id": "rehearsal-1", "digest": "0" * 64})
        assert reply == {"ok": False, "error": "plan_changed", "message": REFUSALS["plan_changed"].words}
        assert not rig.app.gpu.paused and rig.runs._task is None and ledger_rows(rig.data) == []
        reply = await rig.runs.action({"action": "go", "id": "no-such-plan", "digest": "0" * 64})
        assert (reply["ok"], reply["error"]) == (False, "no_plan")
    rig_run(tmp_path, body)


def test_a_go_while_a_run_is_active_is_run_active(tmp_path):                               # Review Focus 5
    async def body(rig):
        await rig.go("rehearsal-1")
        await rig.until("RUNNING")
        path = rig.plan("rehearsal-2")
        reply = await rig.runs.action({"action": "go", "id": "rehearsal-2", "digest": digest(path)})
        assert (reply["ok"], reply["error"]) == (False, "run_active")
        assert rig.app.gpu.run == "rehearsal-1"
    rig_run(tmp_path, body)


def test_a_go_the_preflight_refuses_answers_in_the_runners_words_and_changes_nothing(tmp_path):
    async def body(rig):
        rig.detector.finding = Finding((4321,), 6000, 55.0, False)
        path = rig.plan("rehearsal-1")
        reply = await rig.runs.action({"action": "go", "id": "rehearsal-1", "digest": digest(path)})
        assert reply == {"ok": False, "error": "foreign", "message": REFUSALS["foreign"].words}
        assert "invented-game" not in json.dumps(reply)
        assert not rig.app.gpu.paused and not rig.runs.active and rig.ollama.calls == []
    rig_run(tmp_path, body)


# -- review fix round 1: the go's own preflight, presence at the pause, the minors -----------------------------

async def go_held(rig, plan_id="rehearsal-1", *phases, args=("--steps", "3", "--every-ms", "5")):
    """A go whose preflight sample is held open: the go's future, once its run is under way and sampling."""
    rig.detector.held = asyncio.Event()
    path = rig.plan(plan_id, *phases, args=args)
    go = asyncio.ensure_future(rig.runs.action({"action": "go", "id": plan_id, "digest": digest(path)}))
    await asyncio.wait_for(rig.detector.sampling.wait(), 10)
    assert not go.done() and rig.runs.active and rig.runs.active_id() == plan_id
    return go


def test_his_abort_during_the_gos_own_preflight_refuses_it_and_changes_nothing(tmp_path):    # review I1, probe A
    async def body(rig):
        go = await go_held(rig)
        assert (await rig.runs.action({"action": "abort"}))["ok"]  # the run is under way: his Abort reaches it
        reply = await go
        rig.detector.held.set()
        assert reply == {"ok": False, "error": "owner", "message": "You stopped the run before it began."}
        assert not rig.runs.active and not rig.app.gpu.paused and rig.ollama.calls == [] and rig.receipts() == []
        assert rig.detector.preflights == 1
    rig_run(tmp_path, body)


def test_his_free_gpu_during_the_gos_own_preflight_refuses_it_and_stays_his(tmp_path):       # review I1, probe B
    async def body(rig):
        go = await go_held(rig)
        assert (await rig.app.gpu.action({"action": "pause"}))["ok"]  # his ordinary Free GPU, which tells the run
        reply = await go
        rig.detector.held.set()
        assert (reply["ok"], reply["error"]) == (False, "owner")
        assert rig.app.gpu.paused and rig.app.gpu.run is None and rig.ollama.calls == [] and rig.receipts() == []
        assert json.loads(rig.app.store.get_meta(KEY)) == {"at": rig.app.gpu.since}
    rig_run(tmp_path, body)


def test_one_go_samples_the_detector_once(tmp_path):                                        # review I1
    async def body(rig):
        r = await (await rig.go("rehearsal-1", args=("--steps", "2", "--every-ms", "5")))
        assert r.outcome == "done" and rig.detector.preflights == 1
    rig_run(tmp_path, body)


def test_his_post_during_the_runs_preflight_sample_pauses_nothing(tmp_path):                 # review I2
    async def body(rig):
        rig.detector.during[1] = lambda: rig.app.discord_talk.take_lease("post")  # as DiscordTalk.on_his_post
        task = await rig.go("rehearsal-1", args=("--steps", "3", "--every-ms", "5"))
        with pytest.raises(RunRefused) as refused:
            await task
        assert refused.value.refusal == REFUSALS["owner_active"]  # no phase ran: a refusal, no receipt
        assert not rig.app.gpu.paused and rig.app.store.get_meta(KEY) is None and rig.ollama.calls == []
        assert rig.receipts() == [] and "discord" in rig.app.arbiter.holders
        status = await rig.runs.action({"action": "status"})
        assert status["refused"] == {"code": "owner_active", "message": REFUSALS["owner_active"].words}
    rig_run(tmp_path, body)


def test_his_post_during_the_recheck_sample_pauses_nothing(tmp_path):                        # review I2
    async def body(rig):
        rig.detector.during[2] = lambda: rig.app.discord_talk.take_lease("post")  # the recheck's sample
        r = await (await rig.go("photo-1", ("curate", "none", 0.0), ("train", "exclusive", 12.0),
                                args=("--steps", "3", "--every-ms", "5")))
        assert (r.outcome, r.code, r.live_gpu, r.quiet_s) == ("login_abort", "owner_active", None, 0.0)
        assert not rig.app.gpu.paused and rig.ollama.calls == [] and rig.detector.preflights == 2
    rig_run(tmp_path, body)


def test_the_voice_service_taking_the_gpu_before_the_pause_pauses_nothing(tmp_path):        # review I2
    async def body(rig):
        rig.detector.during[1] = lambda: rig.app.arbiter.hold("voice_gpu")
        task = await rig.go("rehearsal-1", args=("--steps", "3", "--every-ms", "5"))
        with pytest.raises(RunRefused) as refused:
            await task
        assert refused.value.refusal == REFUSALS["voice_gpu"]
        assert not rig.app.gpu.paused and rig.ollama.calls == []
    rig_run(tmp_path, body)


@pytest.mark.parametrize("lease, code", [("discord", "owner_active"), ("voice_gpu", "voice_gpu")])
def test_host_pause_refuses_what_gpu_control_lets_through(tmp_path, lease, code):             # review I2
    async def body(rig):
        if lease == "discord":
            rig.app.discord_talk.take_lease("post")
        else:
            rig.app.arbiter.hold(lease)
        assert await rig.host.pause("rehearsal-1") is False
        assert rig.host.refusal() == (code, REFUSALS[code].words)
        assert not rig.app.gpu.paused and rig.app.store.get_meta(KEY) is None
        assert not [e for e in rig.o.order if e.startswith("admin-unload")]
    rig_run(tmp_path, body)


def test_a_pause_his_login_ended_still_counts_as_taken(tmp_path):                            # review M1
    async def body(rig):
        async def resumed(args, *, run=None):
            return {"ok": False, "error": "gpu_resumed", "message": "GPU use resumed after your login."}
        rig.app.gpu.action = resumed
        rig.host.begin("rehearsal-1")
        assert await rig.host.pause("rehearsal-1") is False
        assert rig.host.took_pause and rig.host.refusal() == (None, None)  # not a refusal: his stop says why
    rig_run(tmp_path, body)


def test_ollama_answering_never_clears_an_earlier_marker(tmp_path):                         # review M2
    async def body(rig):
        marker = rig.data / RESTORE_FAILED
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text('{"id": "older-1", "code": "restore_failed"}', encoding="utf-8")
        task = await rig.go("rehearsal-1")
        await rig.until("RUNNING")
        assert (await rig.app.gpu.action({"action": "pause"}))["ok"]  # his Free GPU: the ollama_down check
        assert (await task).outcome == "stopped_by_owner"
        await rig.runs.settled()
        assert json.loads(marker.read_text(encoding="utf-8"))["id"] == "older-1"
    rig_run(tmp_path, body)


def test_the_worldserver_check_never_dials_on_the_event_loop(tmp_path, monkeypatch):        # review M3
    from leeroy_mind import gpucontrol
    dials = []

    def dial(conf=None):
        dials.append(threading.current_thread() is threading.main_thread())
        time.sleep(0.3)
        return False
    monkeypatch.setattr(gpucontrol, "world_server_listening", dial)

    async def body(rig):
        app = rig.app
        app.gpu.world_listening = watch = gpucontrol.WorldWatch(lambda: tmp_path / "worldserver.conf")
        app.bridge._connected = False
        t0 = time.monotonic()
        assert app.gpu.refusal()[0] == "gpu_presence_unknown"  # no answer yet: never offline by default
        assert time.monotonic() - t0 < 0.1
        await asyncio.wait_for(watch._task, 5)
        assert app.gpu.refusal() == (None, None) and dials == [False]  # the dial ran in a worker thread
        assert app.gpu.refusal() == (None, None) and dials == [False]  # and is reused, not repeated
    rig_run(tmp_path, body)


def test_the_release_lock_is_resolved_off_the_event_loop(tmp_path, monkeypatch):           # review M3
    runs_git = []
    real = hostmod.subprocess.run

    def run(argv, **kw):
        if argv[:1] == ["git"]:
            runs_git.append(threading.current_thread() is threading.main_thread())
        return real(argv, **kw)
    monkeypatch.setattr(hostmod.subprocess, "run", run)

    async def body(rig):
        rig.host._release_lock = None
        r = await (await rig.go("rehearsal-1", args=("--steps", "2", "--every-ms", "5")))
        assert r.outcome == "done" and runs_git == [False]
    rig_run(tmp_path, body)


def world_down(rig, monkeypatch, dial=None):
    """The 11-30 case: the bridge down, the worldserver down (a fake dial says so, off the loop)."""
    from leeroy_mind import gpucontrol
    monkeypatch.setattr(gpucontrol, "world_server_listening", dial or (lambda conf=None: False))
    rig.app.bridge._connected = False
    return rig.app.gpu.world_listening


@pytest.mark.parametrize("phases, age_at", [((("train", "exclusive", 12.0),), 1),
                                            ((("curate", "none", 0.0), ("train", "exclusive", 12.0)), 2)])
def test_a_run_with_the_worldserver_down_reaches_its_gpu_phase(tmp_path, monkeypatch, phases, age_at):  # review 3
    """The reviewer's probe: the watch is primed, then the detector's sample before PAUSING (the run's own, or
    the recheck's) ages it 30 s with no other caller. The decision at the pause dials afresh and goes on."""
    async def body(rig):
        watch = world_down(rig, monkeypatch)
        await rig.app.gpu.world_fresh()
        assert rig.app.gpu.refusal() == (None, None)  # a fresh "down": presence counts as offline

        def age():
            watch._at -= 30
        rig.detector.during[age_at] = age
        r = await (await rig.go("photo-1", *phases, args=("--steps", "3", "--every-ms", "5")))
        assert (r.outcome, r.code) == ("done", "") and "PREPARE_GPU" in rig.states
        assert rig.ollama.calls == ["stop", "start"]
    rig_run(tmp_path, body)


def test_a_hung_worldserver_dial_refuses_as_unknown_within_a_second(tmp_path, monkeypatch, caplog):  # review 3
    release = threading.Event()

    def hung(conf=None):
        release.wait(10)
        return False

    async def body(rig):
        world_down(rig, monkeypatch, hung)
        path = rig.plan("rehearsal-1")
        t0 = time.monotonic()
        reply = await rig.runs.action({"action": "go", "id": "rehearsal-1", "digest": digest(path)})
        took = time.monotonic() - t0
        release.set()
        assert reply == {"ok": False, "error": "presence_unknown", "message": REFUSALS["presence_unknown"].words}
        assert took < 3 and not rig.app.gpu.paused and rig.ollama.calls == []
    try:
        with caplog.at_level(logging.INFO, logger="leeroy_mind"):
            rig_run(tmp_path, body)
    finally:
        release.set()
    assert "gpu_world_check_slow" in caplog.text


def test_show_resolves_the_release_lock_off_the_event_loop(tmp_path, monkeypatch):           # review 2, item 2
    runs_git = []
    real = hostmod.subprocess.run

    def run_(argv, **kw):
        if argv[:1] == ["git"]:
            runs_git.append(threading.current_thread() is threading.main_thread())
        return real(argv, **kw)
    monkeypatch.setattr(hostmod.subprocess, "run", run_)

    async def body(rig):
        rig.host._release_lock = None
        rig.plan("rehearsal-1")
        assert (await rig.runs.action({"action": "show", "id": "rehearsal-1"}))["ok"]
        assert runs_git == [False]
    rig_run(tmp_path, body)


@pytest.mark.parametrize("stored", [{"at": 1.0, "run": "rehearsal-1"}, None])
def test_an_attach_that_fails_says_gpu_runs_could_not_start(tmp_path, monkeypatch, stored):  # review 2-3, item 3
    from leeroy_mind.health import FAIL, _gpu_run

    def broken(self, app, **kw):
        raise RuntimeError("invented attach failure")
    monkeypatch.setattr(GpuRuns, "__init__", broken)

    async def go():
        data = tmp_path / "mind-data"
        data.mkdir()
        app = known_offline(mind_app(data, prepare=None if stored is None else lambda s: s.set_meta(
            KEY, json.dumps(stored))))
        try:
            assert app.gpu_runs is None and not app.gpu.paused  # a run's pause ended all the same
            marker = json.loads((data / ATTACH_FAILED).read_text(encoding="utf-8"))
            run_id = None if stored is None else "rehearsal-1"
            assert (marker["id"], marker["code"]) == (run_id, "attach_failed")
            check = _gpu_run(data)
            attach_line = check.text.split("; ")[0]
            assert check.status == FAIL and attach_line.startswith("GPU runs could not start in this mind")
            assert "restore" not in attach_line and "clear" in attach_line  # the op that would clear it is off
            # a run's pause that ended here leaves its live model unverified: that marker too
            assert (data / RESTORE_FAILED).exists() is (stored is not None)
            if stored is not None:
                restore = json.loads((data / RESTORE_FAILED).read_text(encoding="utf-8"))
                assert (restore["id"], restore["code"]) == ("rehearsal-1", "attach_failed")
                assert "live model not restored after GPU run rehearsal-1" in check.text
        finally:
            await app.stop()
    run(go())


def test_a_start_that_attaches_gpu_runs_ends_an_attach_failed_marker(tmp_path):             # review 2, item 3
    marker = tmp_path / "mind-data" / ATTACH_FAILED
    marker.parent.mkdir(parents=True)
    marker.write_text('{"id": null, "code": "attach_failed"}', encoding="utf-8")

    async def go():
        rig = Rig(tmp_path)
        try:
            assert not marker.exists()
        finally:
            await rig.app.stop()
    run(go())


@pytest.mark.parametrize("stored, paused_after", [({"at": 1.0, "run": "rehearsal-1"}, False), ({"at": 1.0}, True)])
def test_a_recovery_that_breaks_never_leaves_the_guild_paused_for_a_run(tmp_path, monkeypatch, stored,
                                                                        paused_after):        # review M5
    def broken(self):
        raise RuntimeError("invented recovery failure")
    monkeypatch.setattr(GpuRuns, "recover", broken)

    async def go():
        rig = Rig(tmp_path, prepare=lambda s: s.set_meta(KEY, json.dumps(stored)))
        try:
            assert rig.runs is not None and rig.app.gpu.paused is paused_after  # his own Free GPU stays
            marker = json.loads((rig.data / RESTORE_FAILED).read_text(encoding="utf-8"))
            assert marker["code"] == "recover_failed" and marker["id"] == stored.get("run")
        finally:
            await rig.app.stop()
    run(go())


@pytest.mark.parametrize("loads", [True, False])
def test_the_start_after_a_mid_run_shutdown_confirms_the_live_model(tmp_path, loads):       # PM ruling (shutdown)
    async def go():
        rig = Rig(tmp_path, prepare=lambda s: s.set_meta(KEY, json.dumps({"at": 1.0, "run": "rehearsal-1"})))
        try:
            rig.o.models, rig.o.fail_preload = [], not loads  # Ollama up, nothing loaded
            await rig.runs.ensure_ollama()  # the background check run() starts
            marker = rig.data / RESTORE_FAILED
            if loads:
                assert not marker.exists() and rig.o.preloads == [(rig.live, RELEASED_KEEP_ALIVE)]
            else:
                found = json.loads(marker.read_text(encoding="utf-8"))
                assert (found["id"], found["code"]) == ("rehearsal-1", "recovery")
        finally:
            await rig.app.stop()
    run(go())


def test_a_clean_preflight_clears_detector_blind_and_a_failed_one_keeps_it(tmp_path):
    async def body(rig):
        blind = rig.data / DETECTOR_BLIND
        blind.parent.mkdir(parents=True, exist_ok=True)
        blind.write_text('{"id": "older-1", "code": "detector_blind"}', encoding="utf-8")
        rig.detector.fails = True
        path = rig.plan("rehearsal-1", args=("--steps", "2", "--every-ms", "5"))
        reply = await rig.runs.action({"action": "go", "id": "rehearsal-1", "digest": digest(path)})
        assert reply["error"] == "foreign" and blind.exists()
        rig.detector.fails = False
        r = await (await rig.go("rehearsal-1", args=("--steps", "2", "--every-ms", "5")))
        assert r.outcome == "done" and not blind.exists()
    rig_run(tmp_path, body)


def test_the_clear_op_clears_a_marker_he_acknowledged(tmp_path, caplog):
    async def body(rig):
        for rel in (DETECTOR_BLIND, RESTORE_FAILED):
            (rig.data / rel).parent.mkdir(parents=True, exist_ok=True)
            (rig.data / rel).write_text('{"id": "older-1"}', encoding="utf-8")
        assert (await rig.runs.action({"action": "clear", "marker": "detector_blind"}))["ok"]
        assert not (rig.data / DETECTOR_BLIND).exists() and (rig.data / RESTORE_FAILED).exists()
        assert (await rig.runs.action({"action": "clear", "marker": "restore_failed"}))["ok"]
        assert not (rig.data / RESTORE_FAILED).exists()
        assert (await rig.runs.action({"action": "clear", "marker": "restore_failed"}))["ok"]  # gone already
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        rig_run(tmp_path, body)
    assert "gpu_run_marker_cleared" in caplog.text


def test_clear_refuses_a_replay_failed_marker_while_its_active_json_stays(tmp_path, caplog):  # G7 fix round 1, 2
    from leeroy_mind.gputrain.ledger import RECEIPT_UNREADABLE

    async def body(rig):
        marker = rig.data / RECEIPT_UNREADABLE
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(json.dumps({"id": "rehearsal-1", "attempt": 1, "at": 1.0, "code": "replay_failed"}),
                          encoding="utf-8")
        write_active(rig.data, active_state(pid=dead_pid()))           # the receipt is still owed
        refused = await rig.runs.action({"action": "clear", "marker": "receipt_unreadable"})
        assert refused == {"ok": False, "error": "receipt_pending", "message": control.RECEIPT_PENDING}
        assert marker.exists() and "Restart the mind" in refused["message"]
        (rig.data / "gputrain" / "active.json").unlink()                # saved since (or set aside): it may go
        assert await rig.runs.action({"action": "clear", "marker": "receipt_unreadable"}) == {"ok": True,
                                                                                              "cleared": True}
        assert not marker.exists()
        marker.write_text(json.dumps({"id": "rehearsal-1", "attempt": 1, "at": 1.0, "code": "receipt_unreadable"}),
                          encoding="utf-8")
        write_active(rig.data, active_state(pid=dead_pid()))           # a receipt.json he must look at: his clear
        assert (await rig.runs.action({"action": "clear", "marker": "receipt_unreadable"}))["cleared"]
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        rig_run(tmp_path, body)
    assert "gpu_run_marker_kept" in caplog.text and "code=replay_failed" in caplog.text


def test_plans_and_show_log_each_plan_once_per_digest(tmp_path, caplog):
    async def body(rig):
        rig.plan("rehearsal-1")
        (rig.data / "gputrain" / "plans" / "broken-1.toml").write_text("id = [", encoding="utf-8")
        reply = await rig.runs.action({"action": "plans"})
        assert reply["ok"]
        by_id = {p["id"]: p for p in reply["plans"]}
        assert by_id["broken-1"]["error"] == "bad_plan"
        one = by_id["rehearsal-1"]
        assert (one["track"], one["est_min"], one["quiet_min"], one["vram_gib"], one["went"]) == (
            "rehearsal", 12.0, 13.0, 12.0, False)
        await rig.runs.action({"action": "plans"})
        shown = await rig.runs.action({"action": "show", "id": "rehearsal-1"})
        assert shown["ok"] and shown["digest"] == one["digest"]
        assert "GPU run rehearsal-1 (Rehearsal)" in shown["preview"]
        assert "Waits meanwhile: no offline raid due" in shown["preview"]
        assert "Checks now: offline in WoW ok" in shown["preview"]
        rig.plan("rehearsal-1", args=("--steps", "9"))  # a changed plan is a new digest
        await rig.runs.action({"action": "show", "id": "rehearsal-1"})
        missing = await rig.runs.action({"action": "show", "id": "no-such-plan"})
        assert (missing["ok"], missing["error"]) == (False, "no_plan")
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        rig_run(tmp_path, body)
    planned = [r for r in caplog.records if getattr(r, "leeroy_event", "") == "gpu_run_planned"]
    assert len(planned) == 2
    assert "rehearse" not in caplog.text  # never the plan's purpose or anything from the file


def test_status_carries_the_run_and_the_markers(tmp_path):
    async def body(rig):
        idle = await rig.runs.action({"action": "status"})
        assert idle["ok"] and idle["id"] is None and idle["foreign_names"] == []
        assert (idle["restore_failed"], idle["detector_blind"]) == (None, None)
        await rig.go("rehearsal-1")
        await rig.until("RUNNING")
        busy = await rig.runs.action({"action": "status"})
        assert (busy["id"], busy["state"]) == ("rehearsal-1", "RUNNING")
        assert rig.app.gpu.snapshot()["run"] == "rehearsal-1"
        veto = await rig.runs.action({"action": "veto", "guid": 101, "on": True})
        assert (veto["ok"], veto["error"]) == (False, "veto_unavailable")
    rig_run(tmp_path, body)


# -- MindHost ------------------------------------------------------------------------------------------------

def test_host_pause_is_true_when_the_pause_took_effect_even_with_its_unload_unfinished(tmp_path):
    async def body(rig):
        rig.host_run()
        async def failing(name):
            raise OSError("invented unload failure")
        rig.app.arbiter.admin.unload = failing
        assert await rig.host.pause("rehearsal-1") is True
        assert rig.app.gpu.paused and rig.app.gpu.unload_failed and rig.app.gpu.run == "rehearsal-1"
    rig_run(tmp_path, body)


def test_host_refusal_maps_gpu_controls_codes_and_keeps_its_words(tmp_path):
    async def body(rig):
        rig.host_run()
        host = rig.host
        assert host.refusal() == (None, None)
        rig.app.arbiter.hold("offline_raid")
        assert host.refusal()[0] == "offline_raid"
        await rig.app.arbiter.release_live("offline_raid")
        rig.app.bridge._connected = False
        assert host.refusal()[0] == "presence_unknown"
        rig.app.bridge._connected = True
        rig.app.arbiter.hold("training_lab")
        assert await host.pause("rehearsal-1") is False
        assert host.refusal() == ("gpu_held", LAB_WORDS)  # the refused pause's own words
        await rig.app.arbiter.release_live("training_lab")
        assert host.refusal() == (None, None)  # said once; then what holds now
        rig.app.arbiter.hold("human")
        assert host.refusal()[0] == "in_game"
    rig_run(tmp_path, body)


def test_host_resume_is_idempotent_and_never_ends_his_free_gpu(tmp_path):
    async def body(rig):
        rig.host_run()
        host, gpu = rig.host, rig.app.gpu
        host.begin("rehearsal-1")
        assert await host.pause("rehearsal-1")
        await host.resume()
        assert not gpu.paused
        await host.resume()  # again: nothing to end
        assert not gpu.paused
        assert (await gpu.action({"action": "pause"}))["ok"]  # his own
        host.begin("rehearsal-2")
        assert await host.pause("rehearsal-2")  # joins his
        await host.resume()
        assert gpu.paused and gpu.run is None
        assert await host.ensure_live() is None  # nothing owed while his pause stands
    rig_run(tmp_path, body)


def test_host_calls_answer_within_the_runners_bound(tmp_path):
    assert hostmod.PAUSE_WAIT_S < HOST_WAIT_S and hostmod.LIVE_WAIT_S < HOST_WAIT_S
    assert hostmod.HEALTH_WAIT_S < HOST_WAIT_S

    async def body(rig):
        rig.host_run()
        host = rig.host
        host.pause_wait_s = 0.3
        hang = asyncio.Event()

        async def slow_release():
            await hang.wait()
        rig.app.discord_talk._release = slow_release  # the pause's op does not answer
        t0 = time.monotonic()
        with pytest.raises(TimeoutError):  # the gate is closed, but its unload may yet come: maybe paused
            await host.pause("rehearsal-1")
        assert time.monotonic() - t0 < 2 and rig.app.gpu.paused and host.took_pause
        hang.set()

        async def stuck(*, timeout=None):
            await asyncio.sleep(30)
        await host.resume()
        await asyncio.sleep(0.05)
        rig.app.arbiter.admin.loaded = stuck
        t0 = time.monotonic()
        assert await host.ensure_live() is False
        assert time.monotonic() - t0 < 4

        async def stuck_fails():
            await asyncio.sleep(30)
        host._fails = stuck_fails
        host.health_wait_s = 0.2
        with pytest.raises(TimeoutError):
            await host.health()
    rig_run(tmp_path, body)


def test_host_health_counts_only_fails_new_since_the_go(tmp_path):
    async def body(rig):
        rig.fails = frozenset({"voice"})
        rig.host.begin("rehearsal-1")
        assert await rig.host.baselined() == {"voice"}
        rig.fails = frozenset({"voice", "ollama", "mind-log"})
        assert await rig.host.health() == 2
        rig.host._baseline = None  # no baseline: every FAIL counts
        assert await rig.host.health() == 3
    rig_run(tmp_path, body)


def test_host_runs_the_health_command_read_only(tmp_path):
    host = MindHost(SimpleNamespace(data_dir=tmp_path / "mind-data"))
    argv = host.health_argv()
    assert argv[1:5] == ["-m", "leeroy_mind", "health", "--json"]
    assert argv[-2:] == ["--data-dir", str(tmp_path / "mind-data")] and "--toast" not in argv
    assert host.root == (tmp_path / "mind-data").resolve().parent


def test_host_locks_name_the_release_and_build_locks(tmp_path):
    host = MindHost(SimpleNamespace(data_dir=tmp_path / "mind-data"))
    assert host.locks() == []
    (tmp_path / ".git" / "ac-release.lock").mkdir(parents=True)
    (tmp_path / ".superpowers").mkdir()
    (tmp_path / ".superpowers" / "live-build.lock").write_text("build", encoding="utf-8")
    assert sorted(host.locks()) == ["build_lock", "release_lock"]


def test_bot_chat_model_only_when_mod_ollama_chat_talks_to_this_machine(tmp_path, caplog):
    conf = tmp_path / "mod_ollama_chat.conf"
    assert chat_model(write_chat_conf(conf, "http://192.0.2.7:11435/api/generate")) is None
    assert chat_model(write_chat_conf(conf, "http://127.0.0.1:11434/api/generate")) == "invented-bot-model:latest"
    assert chat_model(write_chat_conf(conf, "http://localhost:11434")) == "invented-bot-model:latest"
    assert chat_model(tmp_path / "missing.conf") is None
    assert local_host("127.0.0.1") and local_host("::1") and local_host("localhost")
    assert not local_host("192.0.2.7") and not local_host("") and not local_host("no such host.invalid")

    async def body(rig):
        assert rig.host.bot_chat_model is None  # the rig's conf names another machine
        rig.host.chat_conf = write_chat_conf(tmp_path / "local.conf", "http://127.0.0.1:11434/api/generate")
        assert rig.host.bot_chat_model == "invented-bot-model:latest"
    with caplog.at_level(logging.DEBUG):
        rig_run(tmp_path, body)
    assert API_KEY not in caplog.text


def test_waits_name_the_night_and_raids(tmp_path):
    async def body(rig):
        sched = rig.app.night_scheduler
        sched.running_night = lambda: "2026-11-12"
        assert rig.host.waits(66) == ["tonight's night run (paused 66 min)", "no offline raid due"]
        sched.running_night = lambda: None
        sched.due = lambda **kw: None
        assert rig.host.waits(66) == ["no offline raid due"]
        at = rig.app.clock.now() + 1800
        rig.app.guild = SimpleNamespace(offline=SimpleNamespace(due_within=lambda seconds: at))
        hhmm = datetime.fromtimestamp(at, rig.app.clock.local().tzinfo).strftime("%H:%M")
        assert rig.host.waits(66) == [f"an offline raid due at {hhmm} waits"]
    rig_run(tmp_path, body)


def test_waits_say_when_the_quiet_time_displaces_the_night(tmp_path):
    async def body(rig):
        sched = rig.app.night_scheduler
        assert sched.settings.quiet is not None
        end = sched.settings.quiet[1]
        local = rig.app.clock.local()
        rig.app.clock._t = local.replace(hour=end.hour, minute=end.minute).timestamp() - 1800  # 30 min left
        sched.running_night = lambda: "2026-11-12"
        assert rig.host.waits(20)[0] == "tonight's night run (paused 20 min)"
        assert rig.host.waits(66)[0] == f"tonight's night run is displaced (its window ends {end:%H:%M})"
    rig_run(tmp_path, body, toml="[server]\nenabled = true\n")


def test_production_wiring_builds_the_detector_on_the_runners_own_pids(tmp_path):
    from leeroy_mind.gputrain.foreign import Detector as RealDetector, PdhSource
    from leeroy_mind.gputrain.procs import Ollama
    async def body(rig):
        assert rig.host.live_model == rig.live and rig.host.embedding_model == rig.embed
        assert rig.host.mode == "mind" and rig.host.data_dir == rig.data
        runs = GpuRuns(rig.app)  # built as attach builds it, not wired: nothing here samples or dials
        detector = runs.runner.detector
        assert isinstance(detector, RealDetector) and isinstance(detector.source, PdhSource)
        assert detector._own == runs._own_pids and runs._own_pids() == frozenset()
        runs.runner.own_pids = lambda: frozenset({4242})  # late-bound: whatever runner runs now
        assert detector._own() == frozenset({4242})
        assert isinstance(runs.ollama, Ollama) and runs.ollama.url == rig.app.cfg.ollama.url.rstrip("/")
        assert runs.runner.host is runs.host and runs.runner._conn is rig.app.store.conn
        assert rig.app.arbiter._preempt == rig.runs.preempt  # the attached one wraps every other preempt
    rig_run(tmp_path, body)


# -- Codex review of #561: a pause past its bound, his Resume before the pause, and the waits around a pause ----

def test_a_pause_whose_cleanup_outlives_its_bound_admits_no_gpu_work(tmp_path, monkeypatch):  # PRRT_kwDOVcK35c7A0Bxj
    monkeypatch.setattr(gpucontrol, "PAUSE_WAIT_S", 0.05)

    async def body(rig):
        rig.host.pause_wait_s = 0.3
        lingering = asyncio.get_running_loop().create_future()
        rig.app.gpu.gate.linger(lingering)            # an LLM request still running: the pause's drain waits for it
        rig.host.begin("rehearsal-1")
        rig.host_run()
        with pytest.raises(TimeoutError):             # maybe paused: the runner restores, no GPU work starts
            await rig.host.pause("rehearsal-1")
        assert rig.app.gpu.paused and rig.host.took_pause and rig.host.owns_pause()
        rig.o.models.append(whole("invented-training-model:latest"))   # what a GPU phase would have loaded
        await rig.host.resume()                       # the runner's restore
        lingering.set_result(None)
        await asyncio.wait_for(rig.app.gpu._finishing, 2)
        assert not [e for e in rig.o.order if e.startswith("admin-unload")]   # the late cleanup unloaded nothing
    rig_run(tmp_path, body)


def test_a_run_whose_pause_cleanup_outlives_its_bound_never_starts_its_gpu_phase(tmp_path, monkeypatch):
    monkeypatch.setattr(gpucontrol, "PAUSE_WAIT_S", 0.05)                             # PRRT_kwDOVcK35c7A0Bxj

    async def body(rig):
        rig.host.pause_wait_s = 0.3
        lingering = asyncio.get_running_loop().create_future()
        rig.app.gpu.gate.linger(lingering)
        task = await rig.go("train-1", ("train", "free", 6.0))
        await rig.until("FOREIGN_ABORT")              # the guild's models are still loaded: the restore holds
        assert "PREPARE_GPU" not in rig.states and rig.states.count("RUNNING") == 0 and rig.app.gpu.paused
        assert (await rig.runs.action({"action": "abort"}))["ok"]
        r = await task
        lingering.set_result(None)
        await asyncio.wait_for(rig.app.gpu._finishing, 2)
        assert (r.outcome, r.code, r.live_gpu) == ("failed", "pause_timeout", True) and not rig.app.gpu.paused
        assert not [e for e in rig.o.order if "unload" in e]
    rig_run(tmp_path, body)


def test_his_resume_before_the_runs_pause_is_his_abort(tmp_path):                         # PRRT_kwDOVcK35c7A0Bxr
    async def body(rig):
        heard = []
        rig.app.gpu.resume_hooks.append(heard.append)
        assert (await rig.app.gpu.action({"action": "resume"}))["ok"] and heard == []   # no run: nothing to tell
        task = await rig.go("photo-1", ("curate", "none", 0.0), ("train", "exclusive", 12.0),
                            args=("--steps", "40", "--every-ms", "50"))
        await rig.until("RUNNING")                    # the leading CPU phase: nothing paused yet
        assert not rig.app.gpu.paused
        assert (await rig.app.gpu.action({"action": "resume"}))["ok"]
        r = await task
        assert (r.outcome, r.code) == ("owner_abort", "owner") and heard == ["console_idle"]
        assert "PAUSING" not in rig.states and not rig.app.gpu.paused and rig.ollama.calls == []
    rig_run(tmp_path, body)


def test_his_resume_during_the_gos_own_preflight_refuses_it(tmp_path):                    # PRRT_kwDOVcK35c7A0Bxr
    async def body(rig):
        go = await go_held(rig)
        assert (await rig.app.gpu.action({"action": "resume"}))["ok"]
        reply = await go
        rig.detector.held.set()
        assert reply == {"ok": False, "error": "owner", "message": "You stopped the run before it began."}
        assert not rig.runs.active and not rig.app.gpu.paused and rig.ollama.calls == [] and rig.receipts() == []
    rig_run(tmp_path, body)


def held_cleanup(rig):
    """The run's pause cleanup held at its start (a worker still ending): (reached, release)."""
    reached, release, real = asyncio.Event(), asyncio.Event(), rig.app.arbiter.wait_borrow

    async def wait_borrow():
        reached.set()
        await release.wait()
        await real()
    rig.app.arbiter.wait_borrow = wait_borrow
    return reached, release


def test_his_login_during_the_runs_own_pause_hands_over_without_waiting_out_the_preempt(tmp_path):
    async def body(rig):                                                         # the merge of #560's until_back
        reached, release = held_cleanup(rig)
        task = await rig.go("rehearsal-1")
        await asyncio.wait_for(reached.wait(), 10)
        t0 = time.monotonic()
        rig.login()                                   # the hand-over takes the arbiter's lock, then the preempt
        await asyncio.sleep(0.2)
        release.set()                                 # the cleanup now needs that lock
        r = await task
        await rig.handover_done()
        assert time.monotonic() - t0 < 10             # not the preempt's 25 s
        assert (r.outcome, r.code) == ("login_abort", "login") and "PREPARE_GPU" not in rig.states
        assert rig.o.preloads == [(rig.live, -1)] and not rig.app.gpu.paused
    rig_run(tmp_path, body)


def test_his_abort_during_the_runs_own_pause_never_holds_up_its_cleanup(tmp_path):
    async def body(rig):                                                         # the merge of #560's until_back
        reached, release = held_cleanup(rig)
        task = await rig.go("rehearsal-1")
        await asyncio.wait_for(reached.wait(), 10)
        t0 = time.monotonic()
        assert (await rig.runs.action({"action": "abort"}))["ok"]
        release.set()
        r = await task
        assert time.monotonic() - t0 < 10             # not the preempt's 25 s
        assert (r.outcome, r.code, r.live_gpu) == ("owner_abort", "owner", True) and not rig.app.gpu.paused
        assert "PREPARE_GPU" not in rig.states
    rig_run(tmp_path, body)


# -- review round 2: a pause op stuck before the gate, whose cleanup is exempt, his Resume after the GPU part ---

def test_a_pause_op_stuck_before_the_gate_is_cancelled_as_a_refusal(tmp_path):            # round 2, probe G5
    async def body(rig):
        rig.host.pause_wait_s = 0.3
        gpu = rig.app.gpu
        await gpu._lock.acquire()                          # another GpuControl op holds its lock past the bound
        task = await rig.go("rehearsal-1")
        with pytest.raises(RunRefused) as refused:
            await asyncio.wait_for(task, 20)
        assert refused.value.refusal.code == "gpu_busy" and rig.receipts() == []
        gpu._lock.release()                                # the other op ends: the cancelled pause never goes on
        await asyncio.sleep(0.3)
        assert not gpu.paused and gpu.run is None and gpu._finishing is None and rig.app.store.get_meta(KEY) is None
        assert rig.ollama.calls == [] and not rig.runs.active
    rig_run(tmp_path, body)


def test_a_pause_naming_a_run_no_longer_under_way_is_refused(tmp_path):                  # round 2, probe G5
    async def body(rig):
        reply = await rig.app.gpu.action({"action": "pause"}, run="rehearsal-9")
        assert (reply["ok"], reply["error"]) == (False, "gpu_run_ended")
        assert not rig.app.gpu.paused and rig.app.store.get_meta(KEY) is None
    rig_run(tmp_path, body)


def test_only_the_runs_own_pause_cleanup_skips_the_wait_for_its_hand_back(tmp_path):      # round 2
    async def body(rig):
        gpu, seen = rig.app.gpu, []

        async def preempt():
            seen.append((gpu.in_cleanup("rehearsal-1"), gpu.in_cleanup(None)))
        rig.app.arbiter._preempt = preempt                 # only what each pause's cleanup sees
        gpu.active_run = lambda: "rehearsal-1"
        assert (await gpu.action({"action": "pause"}))["ok"]                     # his own Free GPU
        gpu.resume_now("console")
        assert (await gpu.action({"action": "pause"}, run="rehearsal-1"))["ok"]  # the run's own pause
        assert seen == [(False, False), (True, False)] and not gpu.in_cleanup("rehearsal-1")
    rig_run(tmp_path, body)


@pytest.mark.parametrize("where", ["trailing", "ensure_live"])
def test_his_resume_with_nothing_paused_after_the_gpu_part_is_not_an_abort(tmp_path, where):   # round 2
    async def body(rig):
        resumed = []
        if where == "ensure_live":
            live = rig.host.ensure_live

            async def resume_first():                      # his Resume while the restore checks the live model
                if not resumed:
                    resumed.append(await rig.app.gpu.action({"action": "resume"}))
                return await live()
            rig.host.ensure_live = resume_first
        task = await rig.go("pref-1", ("dpo", "exclusive", 17.0), ("export", "none", 0.0),
                            args=("--steps", "40", "--every-ms", "50"))
        if where == "trailing":
            await rig.until("RESTORING")
            t0 = time.monotonic()
            while rig.states.count("RUNNING") < 2:         # the trailing CPU phase
                assert time.monotonic() - t0 < 10
                await asyncio.sleep(0.01)
            resumed.append(await rig.app.gpu.action({"action": "resume"}))
        r = await task
        assert resumed[0]["ok"] and (r.outcome, r.code, r.live_gpu) == ("done", "", True)
    rig_run(tmp_path, body)


def test_the_new_markers_fail_health_and_clear_from_the_console(tmp_path):                 # round 2
    from leeroy_mind.gputrain.runner import OLLAMA_BLIND, UNLOAD_UNCONFIRMED
    from leeroy_mind.health import FAIL, _gpu_run

    async def body(rig):
        for rel, code in ((OLLAMA_BLIND, "ollama_blind"), (UNLOAD_UNCONFIRMED, "unload_unconfirmed")):
            path = rig.data / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"id": "rehearsal-1", "attempt": 1, "at": 1.0, "code": code}), encoding="utf-8")
            check = _gpu_run(rig.data)
            assert check.status == FAIL and f"({code})" in check.text
            status = await rig.runs.action({"action": "status"})
            assert status[code] == {"id": "rehearsal-1", "attempt": 1, "code": code}
            assert (await rig.runs.action({"action": "clear", "marker": code})) == {"ok": True, "cleared": True}
            assert not path.exists()
        assert _gpu_run(rig.data).status != FAIL
    rig_run(tmp_path, body)


# -- review round 3: his Free GPU before the run's pause closes the gate; a pause his login opened ------------

def test_his_free_gpu_before_the_runs_pause_closes_the_gate_is_answered_at_once(tmp_path):   # round 3, probe
    async def body(rig):
        gpu = rig.app.gpu
        orig, seen, block, reached = gpu.world_fresh, [], asyncio.Event(), asyncio.Event()

        async def world_fresh(timeout=1.0):
            state = rig.states[-1] if rig.states else None
            seen.append(state)
            if state == "PAUSING" and seen.count("PAUSING") == 2:   # the run's op (MindHost asked first)
                reached.set()
                await block.wait()
            await orig(timeout)
        gpu.world_fresh = world_fresh
        task = await rig.go("rehearsal-1")
        await asyncio.wait_for(reached.wait(), 10)
        t0 = time.monotonic()
        free = asyncio.ensure_future(gpu.action({"action": "pause"}))   # his Free GPU, before the run's op
        await asyncio.sleep(0.2)
        block.set()                                                     # the run's op goes on and joins his
        reply = await asyncio.wait_for(free, 40)
        assert reply["ok"] and time.monotonic() - t0 < 10               # not the preempt's 25 s
        r = await asyncio.wait_for(task, 40)
        assert (r.outcome, r.code) == ("stopped_by_owner", "free_gpu") and gpu.paused and gpu.run is None
        assert json.loads(rig.app.store.get_meta(KEY)) == {"at": gpu.since}   # his pause, stored as his
    rig_run(tmp_path, body)


def test_a_pause_his_login_opened_is_his_stop_not_a_busy_refusal(tmp_path):                # round 3
    async def body(rig):
        rig.host_run()
        host, gpu = rig.host, rig.app.gpu
        host.pause_wait_s = 1.0
        hang = asyncio.Event()

        async def slow_release():
            await hang.wait()
        rig.app.discord_talk._release = slow_release      # the op closed the gate, then waits on a lease
        pausing = asyncio.ensure_future(host.pause("rehearsal-1"))
        t0 = time.monotonic()
        while not gpu.paused:
            assert time.monotonic() - t0 < 5
            await asyncio.sleep(0.01)
        assert gpu.resume_now("login")                    # his login opens it again
        assert await pausing is False and host.took_pause  # taken, then ended by him: his stop says why
        assert host.refusal()[0] != "gpu_busy" and all(not w.cancelled() for w in host._pausing)
        hang.set()
        await asyncio.sleep(0.1)
        assert not gpu.paused
    rig_run(tmp_path, body)


# -- Codex round 3 on #561: a receipt written before the crash is replayed, not taken as persisted ------------

def written_receipt_only(data: Path, monkeypatch) -> bytes:
    """receipt.json as the run's write_receipt wrote it, then the crash: no ledger line, no gpu_run row."""
    from leeroy_mind.gputrain import ledger
    receipt = ledger.Receipt(id="rehearsal-1", attempt=1, track="rehearsal", digest="ab" * 32, outcome="owner_abort",
                             code="owner", started=1_800_000_000.0, ended=1_800_000_100.0, phases=[], quiet_s=12.5,
                             vram_peak_mb=1500, last_checkpoint=None, outputs={}, metrics={}, kill_ms=120,
                             restore_ms=900, live_gpu=True, by="console")

    def crash(*args, **kwargs):
        raise OSError("the mind went down here")
    with monkeypatch.context() as m:
        m.setattr(ledger, "_append", crash)
        with pytest.raises(OSError):
            ledger.write_receipt(data, receipt, None)
    return (data / ledger.RUNS / "rehearsal-1" / "1" / "receipt.json").read_bytes()


def gpu_run_rows(rig) -> list[tuple]:
    return [tuple(r) for r in rig.app.store.conn.execute("SELECT run, attempt, outcome FROM gpu_run")]


def test_a_start_completes_a_receipt_written_before_the_crash_exactly_once(tmp_path, monkeypatch):
    from leeroy_mind.gputrain.ledger import RUNS                                         # PRRT_kwDOVcK35c7Bd-M7

    async def go():
        data = tmp_path / "mind-data"
        data.mkdir()
        body = written_receipt_only(data, monkeypatch)
        rig = Rig(tmp_path, active=active_state(pid=dead_pid()))
        try:
            assert rig.receipts() == [("rehearsal-1", 1, "owner_abort", "owner")]   # its own, not `crashed`
            assert gpu_run_rows(rig) == [("rehearsal-1", 1, "owner_abort")] and read_active(rig.data) is None
            assert (data / RUNS / "rehearsal-1" / "1" / "receipt.json").read_bytes() == body
        finally:
            await rig.app.stop()
        write_active(data, active_state(pid=dead_pid()))   # its clear never landed: the next start replays again
        again = Rig(tmp_path)
        try:
            assert again.receipts() == [("rehearsal-1", 1, "owner_abort", "owner")]   # still once each
            assert gpu_run_rows(again) == [("rehearsal-1", 1, "owner_abort")] and read_active(again.data) is None
        finally:
            await again.app.stop()
    run(go())


def test_a_replay_that_fails_keeps_active_json_for_the_next_start(tmp_path, monkeypatch, caplog):
    from leeroy_mind.gputrain.ledger import RECEIPT_UNREADABLE
    from leeroy_mind.health import FAIL, _gpu_run

    async def go():                                                                       # PRRT_kwDOVcK35c7Bd-M7
        data = tmp_path / "mind-data"
        data.mkdir()
        written_receipt_only(data, monkeypatch)

        def locked(*args, **kwargs):
            raise sqlite3.OperationalError("database is locked")
        with monkeypatch.context() as m:
            m.setattr(control, "write_receipt", locked)
            rig = Rig(tmp_path, active=active_state(pid=dead_pid()))
            try:
                assert read_active(rig.data) is not None and rig.receipts() == []
                assert not rig.app.gpu.paused                        # the guild is not held for its bookkeeping
                check = _gpu_run(rig.data)                           # and he sees why every go is refused
                assert check.status == FAIL and "(replay_failed)" in check.text and "run_active" in check.text
            finally:
                await rig.app.stop()
        again = Rig(tmp_path)                                         # the next start tries again
        try:
            assert again.receipts() == [("rehearsal-1", 1, "owner_abort", "owner")] and read_active(again.data) is None
            assert not (data / RECEIPT_UNREADABLE).exists()          # saved in full: the marker ends
        finally:
            await again.app.stop()
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        run(go())
    assert "code=replay_failed" in caplog.text and "code=receipt_completed" in caplog.text


def test_a_receipt_that_cannot_be_read_changes_nothing_and_is_marked(tmp_path):
    from leeroy_mind.gputrain.ledger import RECEIPT_UNREADABLE, RUNS                     # PRRT_kwDOVcK35c7Bd-M7
    from leeroy_mind.health import FAIL, _gpu_run

    async def go():
        data = tmp_path / "mind-data"
        path = data / RUNS / "rehearsal-1" / "1" / "receipt.json"
        path.parent.mkdir(parents=True)
        path.write_text('{"id": "rehearsal-1", "attempt": 1, "outco', encoding="utf-8")   # cut short
        rig = Rig(tmp_path, active=active_state(pid=dead_pid()))
        try:
            assert read_active(rig.data) is not None and rig.receipts() == [] and gpu_run_rows(rig) == []
            assert path.read_text(encoding="utf-8").endswith('"outco')                     # untouched
            marker = json.loads((data / RECEIPT_UNREADABLE).read_text(encoding="utf-8"))
            assert (marker["id"], marker["attempt"], marker["code"]) == ("rehearsal-1", 1, "receipt_unreadable")
            check = _gpu_run(rig.data)
            assert check.status == FAIL and "(receipt_unreadable)" in check.text
            assert (await rig.runs.action({"action": "clear", "marker": "receipt_unreadable"}))["cleared"]
        finally:
            await rig.app.stop()
    run(go())


def test_a_late_cli_run_whose_crashed_receipt_fails_to_write_keeps_its_active_json(tmp_path, monkeypatch,
                                                                                   caplog):     # G5 merge, G6
    """after_cli takes recover's rule: a late CLI run that dies without clearing its active.json keeps it while
    its receipt cannot be persisted (the next start writes it); its process being provably gone, the hold
    lifts, and a go is run_active meanwhile."""
    from leeroy_mind.gputrain.ledger import RECEIPT_UNREADABLE
    cli, state = late_cli(tmp_path, monkeypatch)

    async def go():
        rig = Rig(tmp_path, active=state)
        try:
            def locked(*args, **kwargs):
                raise sqlite3.OperationalError("database is locked")
            with monkeypatch.context() as m:
                m.setattr(control, "write_receipt", locked)
                waiter = asyncio.create_task(rig.runs.after_cli())
                await asyncio.sleep(0.1)
                cli.kill()
                cli.wait()                                          # it ends without clearing its active.json
                await asyncio.wait_for(waiter, 10)
            assert read_active(rig.data)["owner_pid"] == cli.pid and rig.receipts() == []   # kept for the next start
            assert read_marker(rig.data, RECEIPT_UNREADABLE)["code"] == "replay_failed"   # health FAILs meanwhile
            gpu = rig.app.gpu
            assert rig.app.arbiter.run_hold is None and not gpu.gate.paused and not gpu.paused
            path = rig.plan("train-9", ("train", "exclusive", 12.0))
            reply = await rig.runs.action({"action": "go", "id": "train-9", "digest": digest(path)})
            assert (reply["ok"], reply["error"]) == (False, "run_active")
        finally:
            await rig.app.stop()
        again = Rig(tmp_path)                                        # the next start writes it
        try:
            assert again.receipts() == [("rehearsal-1", 1, "interrupted", "crashed")]
            assert read_active(again.data) is None and read_marker(again.data, RECEIPT_UNREADABLE) is None
        finally:
            await again.app.stop()
    try:
        with caplog.at_level(logging.INFO, logger="leeroy_mind"):
            run(go())
    finally:
        cli.kill()
        cli.wait()
    assert "gpu_run_cli_active_kept" in caplog.text and "code=receipt_not_persisted" in caplog.text


def test_a_late_cli_run_that_wrote_its_receipt_before_dying_is_replayed_by_after_cli(tmp_path,
                                                                                     monkeypatch):  # G5 merge
    cli, state = late_cli(tmp_path, monkeypatch)

    async def body(rig):
        body_bytes = written_receipt_only(rig.data, monkeypatch)    # its file, no ledger line, no gpu_run row
        waiter = asyncio.create_task(rig.runs.after_cli())
        await asyncio.sleep(0.1)
        cli.kill()
        cli.wait()
        await asyncio.wait_for(waiter, 10)
        assert rig.receipts() == [("rehearsal-1", 1, "owner_abort", "owner")]      # its own, not `crashed`
        assert gpu_run_rows(rig) == [("rehearsal-1", 1, "owner_abort")] and read_active(rig.data) is None
        assert (rig.data / "gputrain" / "runs" / "rehearsal-1" / "1" / "receipt.json").read_bytes() == body_bytes
    try:
        rig_run(tmp_path, body, active=state)
    finally:
        cli.kill()
        cli.wait()


def test_a_receipt_written_before_a_defaulted_field_existed_is_completed_as_it_is(tmp_path, monkeypatch):
    from dataclasses import asdict                                                        # review of round 3

    from leeroy_mind.gputrain.ledger import RECEIPT_UNREADABLE, RUNS, Receipt

    async def go():
        data = tmp_path / "mind-data"
        path = data / RUNS / "rehearsal-1" / "1" / "receipt.json"
        path.parent.mkdir(parents=True)
        old = asdict(Receipt(id="rehearsal-1", attempt=1, track="rehearsal", digest="ab" * 32, outcome="done", code="",
                             started=1.0, ended=2.0, phases=[], quiet_s=1.0, vram_peak_mb=None, last_checkpoint=None,
                             outputs={}, metrics={}, kill_ms=None, restore_ms=None, live_gpu=True, by="console"))
        del old["kill_failed"]                              # written before that field existed
        path.write_text(json.dumps(old, sort_keys=True, indent=2), encoding="utf-8")
        body = path.read_bytes()
        rig = Rig(tmp_path, active=active_state(pid=dead_pid()))
        try:
            assert rig.receipts() == [("rehearsal-1", 1, "done", "")]
            assert gpu_run_rows(rig) == [("rehearsal-1", 1, "done")]
            assert read_active(rig.data) is None and path.read_bytes() == body      # completed, not rewritten
            assert not (data / RECEIPT_UNREADABLE).exists()
        finally:
            await rig.app.stop()
    run(go())


def test_a_failed_crashed_receipt_write_keeps_active_json(tmp_path, monkeypatch):    # review of round 3
    from leeroy_mind.gputrain.ledger import RECEIPT_UNREADABLE

    async def go():
        data = tmp_path / "mind-data"
        data.mkdir()

        def locked(*args, **kwargs):
            raise sqlite3.OperationalError("database is locked")
        with monkeypatch.context() as m:
            m.setattr(control, "write_receipt", locked)
            rig = Rig(tmp_path, active=active_state(pid=dead_pid()))   # no receipt.json: the crashed one is owed
            try:
                assert read_active(rig.data) is not None and rig.receipts() == []
                marker = json.loads((data / RECEIPT_UNREADABLE).read_text(encoding="utf-8"))
                assert (marker["id"], marker["code"]) == ("rehearsal-1", "replay_failed")
            finally:
                await rig.app.stop()
        again = Rig(tmp_path)
        try:
            assert again.receipts() == [("rehearsal-1", 1, "interrupted", "crashed")]
            assert read_active(again.data) is None and not (data / RECEIPT_UNREADABLE).exists()
        finally:
            await again.app.stop()
    run(go())


# -- Codex round 2b on #562: an active.json that cannot be read never wedges every go ---------------------------

def test_an_empty_active_json_left_by_a_crash_is_set_aside_at_start_and_a_go_runs(tmp_path, caplog):
    """The reviewer's probe (test_probe_g6c2), adopted: an active.json a claimant left empty when it died is
    moved aside and marked by the next start (no CLI-mode go holds cli.lock), health FAILs on the marker, and a
    go is accepted."""
    from leeroy_mind.gputrain.ledger import ACTIVE_UNREADABLE
    from leeroy_mind.health import FAIL, _gpu_run
    data = tmp_path / "mind-data"
    (data / "gputrain").mkdir(parents=True)
    (data / ACTIVE).write_bytes(b"")

    async def body(rig):
        assert not (rig.data / ACTIVE).exists()
        assert [p.name for p in (rig.data / "gputrain").glob("active.json.unreadable-*")]
        assert read_marker(rig.data, ACTIVE_UNREADABLE)["code"] == "active_unreadable"
        check = _gpu_run(rig.data)
        assert check.status == FAIL and "active_unreadable" in check.text
        await rig.go("train-9", ("train", "exclusive", 12.0))            # accepted
        await rig.until("RUNNING")
        assert read_active(rig.data)["id"] == "train-9"
        assert (await rig.runs.action({"action": "clear", "marker": "active_unreadable"}))["cleared"]
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        rig_run(tmp_path, body)
    assert "gpu_run_active_unreadable" in caplog.text and "code=set_aside" in caplog.text


def test_an_unreadable_active_json_found_at_a_go_is_set_aside_unless_a_cli_go_holds_its_lock(tmp_path, caplog):
    from leeroy_mind.app import InstanceLock
    from leeroy_mind.gputrain.ledger import ACTIVE_UNREADABLE, CLI_LOCK
    from leeroy_mind.health import FAIL, _gpu_run

    async def body(rig):
        (rig.data / ACTIVE).parent.mkdir(parents=True, exist_ok=True)
        (rig.data / ACTIVE).write_bytes(b'{"id": "train-8", "atte')     # torn after the start
        check = _gpu_run(rig.data)
        assert check.status == FAIL and "cannot be read" in check.text
        path = rig.plan("train-9", ("train", "exclusive", 12.0))
        go = {"action": "go", "id": "train-9", "digest": digest(path)}
        held = InstanceLock(rig.data / CLI_LOCK).acquire()             # a CLI-mode go may be live and writing
        try:
            reply = await rig.runs.action(go)
            assert (reply["ok"], reply["error"]) == (False, "run_active")
            assert (rig.data / ACTIVE).read_bytes().endswith(b'"atte') and not (rig.data / ACTIVE_UNREADABLE).exists()
        finally:
            held.release()
        assert (await rig.runs.action(go)) == {"ok": True, "started": True, "id": "train-9"}   # its lock free
        assert read_marker(rig.data, ACTIVE_UNREADABLE)["code"] == "active_unreadable"
        assert [p.read_bytes() for p in (rig.data / "gputrain").glob("active.json.unreadable-*")] == [
            b'{"id": "train-8", "atte']
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        rig_run(tmp_path, body)
    assert "code=cli_lock_held" in caplog.text and "code=set_aside" in caplog.text


def test_a_mind_go_that_loses_the_claim_to_another_process_records_no_go_line(tmp_path):
    async def body(rig):
        path = rig.plan("train-9", ("train", "exclusive", 12.0))
        resolve = rig.host.resolve_locks

        async def cli_claims_meanwhile():                              # a CLI-mode go claims in this gap
            write_active(rig.data, active_state("rehearsal-2", mode="cli", pid=dead_pid()))
            await resolve()
        rig.host.resolve_locks = cli_claims_meanwhile
        reply = await rig.runs.action({"action": "go", "id": "train-9", "digest": digest(path)})
        assert (reply["ok"], reply["error"]) == (False, "run_active")
        assert [r for r in ledger_rows(rig.data) if r.get("kind") == "go"] == []   # no orphan go line
        assert read_active(rig.data)["id"] == "rehearsal-2"            # the winner's file, untouched
    rig_run(tmp_path, body)
