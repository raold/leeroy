"""The GPU run CLI (`python -m leeroy_mind.gputrain`) and its mind-stopped mode (gputrain.clihost).

The CLI's mind-running path is checked against the control endpoint's own parser (testing.control), so a request
the mind would refuse fails here. CLI mode runs the real Runner through a CliHost whose SOAP answer, worldserver
port, Discord post, detector and Ollama are fakes, with the stdlib fake trainer (a copy: the live guard refuses a
command line naming leeroy_mind) as the phase, on a clock that moves only while the run waits on it. Nothing here
touches the live Ollama, the bridge, SOAP, mind-data, the GPU or a live database."""
import asyncio
import heapq
import itertools
import json
import logging
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from leeroy_mind.app import acquire_instance_lock
from leeroy_mind.gputrain import __main__ as cli
from leeroy_mind.gputrain import clihost, fake_trainer
from leeroy_mind.gputrain.clihost import CLI_POLL_S, DISCORD_QUIET_S, POSTED, STOP_POLL_S, CliHost
from leeroy_mind.gputrain.foreign import Finding
from leeroy_mind.gputrain.ledger import ABORT, LEDGER, STOP, go_digest, read_active, record_go, write_active
from leeroy_mind.gputrain.plan import Phase, Plan, digest, dump, load
from leeroy_mind.gputrain.runner import WATCH_S, Runner, RunRefused
from leeroy_mind.testing import control

from .conftest import PICKER_1, write_plan

TRAINER = ""
LIVE = "orion:latest"
EMBED = "nomic-embed-text:latest"


@pytest.fixture(scope="module", autouse=True)
def _trainer_copy(tmp_path_factory):
    """The stdlib trainer, run from a copy: the live guard refuses a command line naming leeroy_mind."""
    global TRAINER
    copy = tmp_path_factory.mktemp("trainer") / "fake_trainer.py"
    shutil.copyfile(fake_trainer.__file__, copy)
    TRAINER = str(copy)


# -- a data dir --------------------------------------------------------------------------------------------

class Data(str):
    """The data dir's path (a str, so it goes straight into argv) with helpers for its files."""

    def __new__(cls, path: Path):
        out = super().__new__(cls, str(path))
        out.dir = Path(path)
        return out

    def plan(self, plan: Plan) -> Path:
        return write_plan(self.dir, plan)

    def bad_plan(self, stem: str, *, code: str) -> Path:
        assert code == "cpu_between_gpu"
        bad = Plan(id="bad-plan", track="rehearsal", purpose="a plan with CPU work between GPU phases",
                   prepared=1.0e9, inputs=(), disk_gib=0.0, ram_gib=0.0, checks=("none",),
                   phases=(Phase("a", "exclusive", 1.0, 0.0, (sys.executable, "-c", "pass")),
                           Phase("b", "none", 1.0, 0.0, (sys.executable, "-c", "pass")),
                           Phase("c", "exclusive", 1.0, 0.0, (sys.executable, "-c", "pass"))))
        path = self.dir / "gputrain" / "plans" / f"{stem}.toml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(dump(bad), encoding="utf-8")
        return path


@pytest.fixture
def tmp_data(tmp_path) -> Data:
    data = Data(tmp_path / "mind-data")
    data.dir.mkdir()
    (data.dir / "mind.toml").write_text("", encoding="utf-8")
    data.plan(PICKER_1)
    return data


def path_of(data, plan_id: str) -> Path:
    return Path(data) / "gputrain" / "plans" / f"{plan_id}.toml"


def full(data, plan_id: str) -> str:
    return digest(path_of(data, plan_id))


def shown(data, plan_id: str) -> str:
    return full(data, plan_id)[:12]


def ledger_rows(data) -> list[dict]:
    path = Path(data) / LEDGER
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()] if path.is_file() else []


# -- the mind running: the control endpoint ----------------------------------------------------------------

class FakeLink:
    """The running mind's gpu_run op as the CLI reaches it (console.mindlink): every request is built and
    parsed by the endpoint's own code (testing.control), so one the mind would refuse is a breach."""

    def __init__(self):
        self.calls: list[tuple[str, dict]] = []
        self.by: list[str | None] = []
        self.timeouts: list[float] = []
        self.replies: dict[str, dict] = {
            "go": {"ok": True, "started": True, "id": "picker-1"},
            "abort": {"ok": True, "id": "picker-1", "stopping": True},
            "status": {"ok": True, "id": "picker-1", "state": "RUNNING", "phase": "bench", "index": 0, "phases": 5,
                       "started": 1.8e9, "elapsed_s": 61.0, "est_left_min": 79.0, "vram_peak_mb": 18000,
                       "foreign": {"pids": 1, "vram_mb": 6000}, "foreign_names": ["somegame.exe"],
                       "restore_failed": None, "detector_blind": None, "refused": None},
            "show": {"ok": True, "id": "picker-1", "preview": "GPU run picker-1 (Track 1, humanness picker)\n"
                     "Checks now: offline in WoW ok | no release or build ok\n[ Go ]  [ Not now ]"}}

    def __call__(self, op, args, *, timeout, by=None):
        self.calls.append((op, args))
        self.by.append(by)
        self.timeouts.append(timeout)
        return control.answer(op, args, lambda o, a: self.replies[a["action"]], by=by)


@pytest.fixture
def fake_link(monkeypatch):
    link = FakeLink()
    monkeypatch.setattr(cli, "mind_running", lambda data: True)
    monkeypatch.setattr(cli, "mind_link", lambda data: link)
    return link


def test_go_needs_the_shown_digest(tmp_data, capsys):
    assert main(["--data-dir", tmp_data, "go", "picker-1", "--digest", "000000000000"]) == 1
    assert "needs a new go" in capsys.readouterr().err
    assert go_digest(tmp_data, "picker-1") is None and read_active(tmp_data) is None


def test_go_with_the_mind_running_uses_the_control_op(tmp_data, fake_link, capsys):
    assert main(["--data-dir", tmp_data, "go", "picker-1", "--digest", shown(tmp_data, "picker-1")]) == 0
    assert fake_link.calls == [("gpu_run", {"action": "go", "id": "picker-1", "digest": full(tmp_data, "picker-1")})]
    assert fake_link.by == ["cli"]                        # the mind records the go as the CLI's
    assert fake_link.timeouts[0] >= 120                   # the go answers after its 25-30 s preflight
    assert go_digest(tmp_data, "picker-1") is None        # the mind records it, not this process
    assert "picker-1" in capsys.readouterr().out


def test_go_the_mind_refuses_prints_its_words_and_exits_1(tmp_data, fake_link, capsys):
    fake_link.replies["go"] = {"ok": False, "error": "in_game",
                               "message": "Log out of WoW first: a GPU run needs the GPU."}
    assert main(["--data-dir", tmp_data, "go", "picker-1", "--digest", shown(tmp_data, "picker-1")]) == 1
    err = capsys.readouterr().err
    assert "in_game" in err and "Log out of WoW first" in err


def test_abort_and_status_with_the_mind_running_use_the_control_op(tmp_data, fake_link, capsys):
    assert main(["--data-dir", tmp_data, "abort"]) == 0
    assert main(["--data-dir", tmp_data, "status"]) == 0
    assert main(["--data-dir", tmp_data, "status", "--json"]) == 0
    assert fake_link.calls == [("gpu_run", {"action": "abort"}), ("gpu_run", {"action": "status"}),
                               ("gpu_run", {"action": "status"})]
    assert fake_link.by == [None, None, None]             # only a go names who said it
    out = capsys.readouterr().out
    assert "RUNNING" in out and "picker-1" in out
    assert "somegame" not in out                          # his program's name stays in the console
    status = json.loads(out.strip().splitlines()[-1])
    assert status["state"] == "RUNNING" and "foreign_names" not in status and status["foreign"]["pids"] == 1


def test_a_mind_link_that_fails_says_why_and_exits_1(tmp_data, monkeypatch, capsys):
    from leeroy_mind.console.mindlink import LinkError

    def broken(op, args, *, timeout, by=None):
        raise LinkError("the mind has no control endpoint")
    monkeypatch.setattr(cli, "mind_running", lambda data: True)
    monkeypatch.setattr(cli, "mind_link", lambda data: broken)
    assert main(["--data-dir", tmp_data, "go", "picker-1", "--digest", shown(tmp_data, "picker-1")]) == 1
    assert "no control endpoint" in capsys.readouterr().err
    assert go_digest(tmp_data, "picker-1") is None


# -- plans, show, ledger, rehearsal, usage -----------------------------------------------------------------

def test_plans_lists_invalid_plans_with_their_code(tmp_data, capsys):
    tmp_data.bad_plan("x", code="cpu_between_gpu")
    assert main(["--data-dir", tmp_data, "plans"]) == 0
    out = capsys.readouterr().out
    assert "x  invalid: cpu_between_gpu" in out
    assert f"picker-1  picker  80 min  quiet 65.5 min  19 GB  digest {shown(tmp_data, 'picker-1')}  no go" in out
    assert main(["--data-dir", tmp_data, "plans", "--json"]) == 0
    listed = json.loads(capsys.readouterr().out)["plans"]
    assert {"id": "x", "error": "cpu_between_gpu"} in listed
    good = next(p for p in listed if p.get("id") == "picker-1")
    assert good["digest"] == full(tmp_data, "picker-1") and good["went"] is False and good["quiet_min"] == 65.5


def test_rehearsal_writes_the_briefed_plan(tmp_data, capsys):
    assert main(["--data-dir", tmp_data, "rehearsal"]) == 0
    plan = load(path_of(tmp_data, "rehearsal-1"))
    root = Path(tmp_data).resolve().parent
    assert plan.id == "rehearsal-1" and plan.track == "rehearsal" and plan.inputs == ()
    assert len(plan.phases) == 1
    hold = plan.phases[0]
    assert (hold.name, hold.gpu, hold.est_min, hold.vram_gib) == ("hold", "exclusive", 15.0, 0.0)
    assert hold.cmd == (str(root / "mind" / ".venv" / "Scripts" / "python.exe"), "-m",
                        "leeroy_mind.gputrain.fake_trainer", "--steps", "900", "--every-ms", "1000")
    assert plan.checks == ("kill within 5 s on login", "first reply within 30 s")
    assert shown(tmp_data, "rehearsal-1") in capsys.readouterr().out
    assert main(["--data-dir", tmp_data, "rehearsal", "--hold-min", "2"]) == 0
    again = load(path_of(tmp_data, "rehearsal-1")).phases[0]
    assert again.est_min == 2.0 and again.cmd[4] == "120"


@pytest.mark.parametrize("argv", [
    ["go", "picker-1", "--digest", "ABC"], ["go", "picker-1"], ["go", "Bad_Id", "--digest", "0" * 12],
    ["ledger", "--last", "0"], ["rehearsal", "--hold-min", "0"], ["nope"], []])
def test_usage_errors_exit_2(tmp_data, argv, capsys):
    assert main(["--data-dir", tmp_data, *argv]) == 2


def test_a_missing_plan_is_refused(tmp_data, capsys):
    assert main(["--data-dir", tmp_data, "go", "nope-1", "--digest", "0" * 12]) == 1
    assert "no plan with that id" in capsys.readouterr().err


def test_ledger_prints_the_last_receipts(tmp_data, capsys):
    from leeroy_mind.gputrain.ledger import Receipt, write_receipt
    for attempt, outcome in ((1, "done"), (2, "login_abort")):
        write_receipt(tmp_data.dir, Receipt(
            id="rehearsal-1", attempt=attempt, track="rehearsal", digest="ab" * 32, outcome=outcome,
            code="" if outcome == "done" else "login", started=1.8e9, ended=1.8e9 + 60, phases=[], quiet_s=55.0,
            vram_peak_mb=None, last_checkpoint=None, outputs={}, metrics={}, kill_ms=180, restore_ms=12000,
            live_gpu=None, by="cli"))
    assert main(["--data-dir", tmp_data, "ledger", "--last", "1"]) == 0
    out = capsys.readouterr().out.strip().splitlines()
    assert len(out) == 1
    assert out[0].startswith("rehearsal-1 #2 login_abort code=login by=cli kill_ms=180 restore_ms=12000 live_gpu=-")


class StubDetector:
    """A detector's preflight, for `show`: a Finding, a failed sample, or nothing."""

    def __init__(self, finding=None, fails=False):
        self.finding, self.fails, self.preflights = finding, fails, 0
        self.source = SimpleNamespace(bad_rows=0)
        self.preflight_bad_rows = 0

    async def preflight(self, sleep):
        self.preflights += 1
        if self.fails:
            raise OSError("pdh")
        return self.finding

    def observe(self):
        return None

    def names_of(self, finding):
        return ["somegame.exe"]


def stopped_cli(monkeypatch, tmp_data, *, players=0, post_age=None, detector=None):
    """make_cli for a stopped mind: a CliHost with a fake SOAP and Discord, a stub detector."""
    soap = (0, f"Connected players: {players} (peak: 1).\r\nServer uptime: 1 minute(s)")
    now = time.time()
    host = CliHost(tmp_data.dir, live_model=LIVE, embedding_model=EMBED, ollama=FakeOllama(), clock=RealClock(),
                   soap=lambda: soap, world_open=lambda: True,
                   newest_post=lambda: None if post_age is None else now - post_age,
                   release_lock=tmp_data.dir / "no-release.lock", chat_conf=tmp_data.dir / "absent.conf")
    host._fails = _no_fails                    # never the real `leeroy_mind health` (the live guard refuses it)
    det = detector or StubDetector()
    made = SimpleNamespace(host=host, detector=det, runner=None, closed=False)
    made.close = lambda: setattr(made, "closed", True)
    monkeypatch.setattr(cli, "mind_running", lambda data: False)
    monkeypatch.setattr(cli, "make_cli", lambda data, **kw: made)
    return made


def test_show_prints_the_preview_with_checks_taken_now_and_the_digests_first_12_hex(tmp_data, monkeypatch, capsys):
    made = stopped_cli(monkeypatch, tmp_data)
    assert main(["--data-dir", tmp_data, "show", "picker-1"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("GPU run picker-1 (Track 1, humanness picker)")
    assert "Checks now: offline in WoW ok | Discord quiet ok | no other GPU program ok | no release or build ok" in out
    assert "Guild quiet: about 66 min" in out and "Waits meanwhile: none" in out
    assert f"Digest: {shown(tmp_data, 'picker-1')}" in out and made.detector.preflights == 1 and made.closed
    assert full(tmp_data, "picker-1") not in out


def test_show_names_what_fails_now(tmp_data, monkeypatch, capsys):
    stopped_cli(monkeypatch, tmp_data, players=1, post_age=60,
                detector=StubDetector(finding=Finding((4321,), 6000, 55.0, False)))
    assert main(["--data-dir", tmp_data, "show", "picker-1"]) == 0
    out = capsys.readouterr().out
    assert "offline in WoW FAIL (in WoW)" in out and "Discord quiet FAIL (you posted in the last 15 minutes)" in out
    assert "no other GPU program FAIL (another program uses the GPU)" in out and "somegame" not in out


def test_show_with_the_mind_running_adds_the_gpu_sample_to_the_minds_preview(tmp_data, fake_link, monkeypatch,
                                                                             capsys):
    det = StubDetector(fails=True)
    monkeypatch.setattr(cli, "sample_detector", lambda: det)
    assert main(["--data-dir", tmp_data, "show", "picker-1"]) == 0
    out = capsys.readouterr().out
    assert fake_link.calls == [("gpu_run", {"action": "show", "id": "picker-1"})] and fake_link.by == [None]
    assert ("Checks now: no other GPU program FAIL (the GPU could not be read) | offline in WoW ok | "
            "no release or build ok") in out
    assert f"Digest: {shown(tmp_data, 'picker-1')}" in out and det.preflights == 1


# -- the mind stopped: CLI mode through main ---------------------------------------------------------------

class RealClock:
    def now(self):
        return time.time()

    def monotonic(self):
        return time.monotonic()

    def local(self):
        return datetime.now().astimezone()

    async def sleep(self, s):
        await asyncio.sleep(s)


def quick_plan(plan_id="rehearsal-1", *, args=("--steps", "3", "--every-ms", "5")) -> Plan:
    return Plan(id=plan_id, track="rehearsal", purpose="rehearse the run protocol", prepared=1_799_999_000.0,
                inputs=(), phases=(Phase("hold", "exclusive", 15.0, 0.0, (sys.executable, TRAINER, *args)),),
                disk_gib=0.0, ram_gib=0.0, checks=("kill within 5 s on login", "first reply within 30 s"))


def test_go_with_the_mind_stopped_runs_in_cli_mode_and_records_by_cli(tmp_data, monkeypatch, capsys):
    tmp_data.plan(quick_plan())
    made = stopped_cli(monkeypatch, tmp_data)
    made.host._fails = _no_fails
    made.runner = Runner(made.host, detector=made.detector, ollama=made.host.ollama, clock=made.host.clock,
                         disk=lambda path: 2000.0, ram=lambda: 64.0, available=lambda: 32.0, gpu=lambda: (1500, 23000))
    (tmp_data.dir / STOP).parent.mkdir(parents=True, exist_ok=True)
    (tmp_data.dir / STOP).write_text("{}", encoding="utf-8")         # an old request: never this run's
    assert main(["--data-dir", tmp_data, "go", "rehearsal-1", "--digest", shown(tmp_data, "rehearsal-1")]) == 0
    out = capsys.readouterr().out
    go, receipt = [r for r in ledger_rows(tmp_data) if r["id"] == "rehearsal-1"]
    assert (go["kind"], go["by"], go["digest"]) == ("go", "cli", full(tmp_data, "rehearsal-1"))
    assert (receipt["kind"], receipt["outcome"], receipt["by"]) == ("receipt", "done", "cli")
    assert "rehearsal-1 #1 done" in out and made.closed
    assert made.host.ollama.calls == ["stop", "start"]
    assert read_active(tmp_data) is None and not (tmp_data.dir / STOP).exists()


def test_a_cli_mode_go_the_preflight_refuses_exits_1_in_the_hosts_words(tmp_data, monkeypatch, capsys):
    tmp_data.plan(quick_plan())
    made = stopped_cli(monkeypatch, tmp_data, post_age=60)
    made.runner = Runner(made.host, detector=made.detector, ollama=made.host.ollama, clock=made.host.clock,
                         disk=lambda path: 2000.0, ram=lambda: 64.0, available=lambda: 32.0, gpu=lambda: (1500, 23000))
    assert main(["--data-dir", tmp_data, "go", "rehearsal-1", "--digest", shown(tmp_data, "rehearsal-1")]) == 1
    err = capsys.readouterr().err
    assert "owner_active" in err and POSTED in err
    assert made.host.ollama.calls == [] and read_active(tmp_data) is None and made.closed


def test_ctrl_c_is_his_abort_and_a_second_one_cancels(monkeypatch):
    async def go():
        loop = asyncio.get_running_loop()
        stops: list[str] = []
        runner = SimpleNamespace(stop=lambda reason, code=None: stops.append(reason) or True)
        task = loop.create_task(asyncio.sleep(30))
        handler = cli.on_interrupt(loop, runner, task)
        handler(signal.SIGINT, None)
        await asyncio.sleep(0.01)
        assert stops == ["owner"] and not task.cancelled()
        handler(signal.SIGINT, None)
        await asyncio.sleep(0.01)
        assert stops == ["owner"] and task.cancelled()
    asyncio.run(go())


def test_abort_with_the_mind_stopped_asks_a_live_cli_run_to_stop(tmp_data, monkeypatch, capsys):
    monkeypatch.setattr(cli, "mind_running", lambda data: False)
    assert main(["--data-dir", tmp_data, "abort"]) == 1
    assert "No GPU run is active." in capsys.readouterr().err
    write_active(tmp_data.dir, {"id": "rehearsal-1", "attempt": 1, "state": "RUNNING", "mode": "cli",
                                "owner_pid": os.getpid(), "owner_created": cli.process_created(os.getpid())})
    assert main(["--data-dir", tmp_data, "abort"]) == 0
    assert (tmp_data.dir / ABORT).exists()
    write_active(tmp_data.dir, {"id": "rehearsal-1", "attempt": 1, "state": "RUNNING", "mode": "mind",
                                "owner_pid": os.getpid()})
    (tmp_data.dir / ABORT).unlink()
    assert main(["--data-dir", tmp_data, "abort"]) == 1   # a mind run, with the mind stopped: the next start's
    assert not (tmp_data.dir / ABORT).exists()


def test_status_with_the_mind_stopped_reads_the_files(tmp_data, monkeypatch, capsys):
    monkeypatch.setattr(cli, "mind_running", lambda data: False)
    assert main(["--data-dir", tmp_data, "status"]) == 0
    assert "No GPU run is active." in capsys.readouterr().out
    write_active(tmp_data.dir, {"id": "rehearsal-1", "attempt": 2, "state": "RUNNING", "phase": "hold", "mode": "cli",
                                "owner_pid": os.getpid(), "owner_created": cli.process_created(os.getpid()),
                                "by": "cli"})
    (tmp_data.dir / "gputrain" / "restore_failed.json").write_text(
        json.dumps({"id": "rehearsal-1", "attempt": 1, "code": "restore_failed"}), encoding="utf-8")
    assert main(["--data-dir", tmp_data, "status", "--json"]) == 0
    status = json.loads(capsys.readouterr().out)
    assert status["active"]["id"] == "rehearsal-1" and status["active"]["owner"] == "running"
    assert status["restore_failed"]["code"] == "restore_failed"


def test_status_with_the_mind_stopped_lists_every_marker(tmp_data, monkeypatch, capsys):       # G6 review, minor
    monkeypatch.setattr(cli, "mind_running", lambda data: False)
    names = ("restore_failed", "detector_blind", "ollama_blind", "unload_unconfirmed", "receipt_unreadable",
             "active_unreadable", "attach_failed")
    for name in names:
        (tmp_data.dir / "gputrain" / f"{name}.json").write_text(
            json.dumps({"id": "rehearsal-1", "attempt": 1, "code": name}), encoding="utf-8")
    assert main(["--data-dir", tmp_data, "status", "--json"]) == 0
    status = json.loads(capsys.readouterr().out)
    assert {name: status[name]["code"] for name in names} == {name: name for name in names}
    assert main(["--data-dir", tmp_data, "status"]) == 0
    text = capsys.readouterr().out
    assert all(f"{name}: {name} (run rehearsal-1)" in text for name in names)


def test_production_wiring_for_cli_mode(tmp_data):
    from leeroy_mind.gputrain.foreign import Detector, PdhSource
    from leeroy_mind.gputrain.procs import Ollama
    made = cli.make_cli(tmp_data.dir)   # built, never run: nothing here samples, dials or launches
    try:
        assert isinstance(made.host, CliHost) and made.host.mode == "cli" and made.runner.host is made.host
        assert isinstance(made.detector, Detector) and isinstance(made.detector.source, PdhSource)
        assert made.runner.detector is made.detector and made.detector._own() == frozenset()
        assert isinstance(made.host.ollama, Ollama) and made.runner.ollama is made.host.ollama
        assert made.host.data_dir == tmp_data.dir and made.host.root == tmp_data.dir.resolve().parent
        assert made.host.live_model and made.host.embedding_model
    finally:
        made.close()


async def _no_fails():
    return frozenset()


def main(argv):
    return cli.main([str(a) for a in argv])


# -- CLI mode, driven: the rig -------------------------------------------------------------------------------

class TwoClock:
    """A fake clock whose time moves only while the run waits on it and the CLI host's polls sleep (their sleeps
    go through `.poll`): advance() first lets the run and every poll finish their real work. A poll's check is
    whole before time moves on, so "the change was seen within CLI_POLL_S" is exact."""

    def __init__(self):
        self._t = 1_800_000_000.0
        self._mono = 0.0
        self._sleepers: list[tuple[float, int, asyncio.Future, asyncio.Task | None]] = []
        self._seq = itertools.count()
        self.task: asyncio.Task | None = None
        self.awake: set[asyncio.Task] = set()   # polls woken by the clock that have not slept again
        self.poll = SimpleNamespace(now=self.now, monotonic=self.monotonic, local=self.local,
                                    sleep=lambda s: self.sleep(s, bg=True))

    def now(self):
        return self._t

    def monotonic(self):
        return self._mono

    def local(self):
        return datetime.fromtimestamp(self._t, timezone.utc)

    async def sleep(self, s, *, bg=False):
        poll = asyncio.current_task() if bg else None
        self.awake.discard(poll)
        if s <= 0:
            await asyncio.sleep(0)
            return
        fut = asyncio.get_running_loop().create_future()
        heapq.heappush(self._sleepers, (self._mono + s, next(self._seq), fut, poll))
        await fut

    def _waiting(self) -> bool:
        self.awake = {t for t in self.awake if not t.done()}
        return not self.awake and any(not f.done() and poll is None for _, _, f, poll in self._sleepers)

    async def settle(self, limit=30.0):
        t0 = time.monotonic()
        while not (self.task is not None and self.task.done()) and not self._waiting():
            if time.monotonic() - t0 > limit:
                raise AssertionError("the run never came back to a clock wait")
            await asyncio.sleep(0.002)

    async def advance(self, seconds):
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
                _, _, fut, poll = heapq.heappop(self._sleepers)
                if not fut.done():
                    if poll is not None:
                        self.awake.add(poll)
                    fut.set_result(None)
            await asyncio.sleep(0)
        self._t += target - self._mono
        self._mono = target
        await self.settle()


class Soap:
    """`scripts/ac-soap.py server info` as the host runs it: `players` is consumed one per read (the last one
    stays), `exit` replaces the answer with that exit code."""

    def __init__(self, rig):
        self.rig = rig
        self.players = [0]
        self.exit = 0
        self.garbled = False
        self.reads: list[tuple[float, int | None]] = []

    def __call__(self):
        n = self.players.pop(0) if len(self.players) > 1 else self.players[0]
        if self.exit or self.garbled:
            self.reads.append((self.rig.clock.monotonic(), None))
            return (self.exit, "") if self.exit else (0, "AzerothCore rev. 0000000\r\n")
        self.reads.append((self.rig.clock.monotonic(), n))
        return 0, f"AzerothCore rev. 0000000\r\nConnected players: {n} (peak: {n}).\r\nServer uptime: 1 minute(s)\r\n"


class FakeOllama:
    url = "http://127.0.0.1:1"

    def __init__(self):
        self.calls: list[str] = []
        self.up = True
        self.tags = {LIVE, EMBED}

    async def stop(self):
        self.calls.append("stop")
        self.up = False
        return 100

    async def start(self):
        self.calls.append("start")
        self.up = True
        return 100

    async def running(self):
        return self.up

    async def listed(self):
        if not self.up:
            raise OSError("down")
        return set(self.tags)

    async def loaded(self):
        if not self.up:
            raise OSError("down")
        return []

    async def unload(self, name):
        self.calls.append(f"unload:{name}")


class Rig:
    def __init__(self, tmp_path: Path):
        self.root = tmp_path
        self.data = tmp_path / "mind-data"
        self.data.mkdir()
        self.clock = TwoClock()
        self.soap = Soap(self)
        self.world_open = False
        self.post_ts: float | None = None
        self.detector = StubDetector()
        self.ollama = FakeOllama()
        self.states: list[str] = []
        self.state: str | None = None
        self._when: dict[str, object] = {}
        self.stops: list[tuple[str, str | None, float]] = []
        self.host = CliHost(self.data, root=self.root, live_model=LIVE, embedding_model=EMBED, ollama=self.ollama,
                            clock=self.clock.poll, soap=self.soap, world_open=self._world,
                            newest_post=lambda: self.post_ts, release_lock=self.root / "no-release.lock",
                            chat_conf=self.root / "absent.conf")
        self.host._fails = _no_fails
        self.runner = Runner(self.host, detector=self.detector, ollama=self.ollama, clock=self.clock,
                             on_state=self._on_state, disk=lambda path: 2000.0, ram=lambda: 64.0,
                             available=lambda: 32.0, gpu=lambda: (1500, 23000))
        stop = self.runner.stop

        def recorded(reason, *, code=None):
            self.stops.append((reason, code, self.clock.monotonic()))
            return stop(reason, code=code)
        self.runner.stop = recorded

    def _world(self) -> bool:
        if self.world_open == "dial_fails":
            raise OSError("the dial failed")
        return self.world_open

    @property
    def his_post_age_s(self):
        return None if self.post_ts is None else self.clock.now() - self.post_ts

    @his_post_age_s.setter
    def his_post_age_s(self, age):
        self.post_ts = None if age is None else self.clock.now() - age

    @property
    def elapsed_after_change_s(self) -> float:
        """From the last SOAP read that saw nobody to the stop the change brought."""
        last_zero = max(t for t, n in self.soap.reads if n == 0)
        return self.stops[0][2] - last_zero

    def _on_state(self, state):
        self.state = str(state)
        self.states.append(str(state))
        fn = self._when.pop(str(state), None)
        if fn:
            fn()

    def when(self, state, fn):
        self._when[state] = fn

    def write_stop(self):
        (self.data / STOP).write_text(json.dumps({"by": "mind", "at": 1.0}), encoding="utf-8")

    def write_abort(self):
        (self.data / ABORT).write_text(json.dumps({"by": "cli", "at": 1.0}), encoding="utf-8")

    def plan(self, plan_id="rehearsal-1", args=("--hang",)) -> tuple[Plan, Path]:
        plan = quick_plan(plan_id, args=args)
        path = write_plan(self.data, plan)
        record_go(self.data, plan.id, digest(path), by="cli", now=self.clock.now())
        return plan, path

    async def preflight(self, plan_id="rehearsal-1"):
        plan, path = self.plan(plan_id)
        await self.host.refresh()
        return await self.runner.preflight(plan, path)

    async def run(self, plan_id="rehearsal-1", args=("--hang",), limit_s=3600.0):
        plan, path = self.plan(plan_id, args)
        task = asyncio.ensure_future(clihost.go(self.host, self.runner, plan, path))
        self.clock.task = task
        while not task.done():
            assert self.clock.monotonic() < limit_s, (self.states, self.stops)
            await self.clock.advance(WATCH_S)
            if self.state == "RUNNING":         # a real trainer runs in real time: 5 fake s per 50 ms at most,
                await asyncio.sleep(0.05)       # so a slow spawn (python -X dev) never meets a fake deadline
        return task.result()

    def receipts(self) -> list[dict]:
        return [json.loads(p.read_text(encoding="utf-8"))
                for p in sorted((self.data / "gputrain" / "runs").rglob("receipt.json"))]


@pytest.fixture
def cli_rig(tmp_path):
    return Rig(tmp_path)


def arun(coro):
    return asyncio.run(asyncio.wait_for(coro, 120))


def test_cli_mode_aborts_when_soap_reports_a_player(cli_rig, caplog):
    cli_rig.soap.players = [0, 0, 1]
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        r = arun(cli_rig.run("rehearsal-1"))
    assert r.outcome == "login_abort" and r.code == "login" and cli_rig.elapsed_after_change_s <= CLI_POLL_S
    assert r.by == "cli" and r.kill_ms is not None and r.kill_ms <= 5000
    assert cli_rig.ollama.calls == ["stop", "start"] and read_active(cli_rig.data) is None
    assert cli_rig.stops[0][:2] == ("login", None)
    for words in ("fake_trainer", ".exe", "Connected players", "python"):
        assert words not in caplog.text


def test_cli_mode_active_json_names_this_process_and_its_creation_time(cli_rig):           # G5 review M4
    seen = {}
    cli_rig.when("RUNNING", lambda: seen.update(read_active(cli_rig.data)))
    r = arun(cli_rig.run("rehearsal-1", args=("--steps", "3", "--every-ms", "5")))
    assert r.outcome == "done" and seen["mode"] == "cli" and seen["by"] == "cli"
    assert seen["owner_pid"] == os.getpid() and seen["owner_created"] == cli.process_created(os.getpid())


def test_cli_mode_refuses_unknown_presence_with_the_world_port_open(cli_rig):
    cli_rig.soap.exit = 2
    cli_rig.world_open = True
    assert arun(cli_rig.preflight()).code == "presence_unknown"


@pytest.mark.parametrize("exit_code, garbled, world_open, presence", [
    (0, False, True, "offline"), (0, False, False, "offline"),          # players read: the port does not matter
    (1, False, False, "offline"), (1, False, True, "unknown"),          # no answer
    (2, False, False, "offline"), (2, False, True, "unknown"),          # not set up (PM ruling 4: the 11-30 rule)
    (0, True, False, "offline"), (0, True, True, "unknown"),            # an answer with no players line
    (7, False, False, "offline"), (7, False, True, "unknown"),
    (2, False, "dial_fails", "unknown"), (1, False, "dial_fails", "unknown")])   # a dial that fails is unknown
def test_cli_host_reads_presence_from_soap_and_the_world_port(cli_rig, exit_code, garbled, world_open, presence):
    cli_rig.soap.exit = exit_code
    cli_rig.soap.garbled = garbled
    cli_rig.world_open = world_open
    arun(cli_rig.host.refresh())
    assert cli_rig.host.reading.presence == presence
    code, _ = cli_rig.host.refusal()
    assert code == (None if presence == "offline" else "presence_unknown")


def test_cli_mode_counts_soap_not_set_up_with_the_world_port_closed_as_offline(cli_rig):        # PM ruling 4
    cli_rig.soap.exit = 2
    cli_rig.world_open = False
    assert arun(cli_rig.preflight()) is None
    cli_rig.world_open = "dial_fails"
    assert arun(cli_rig.preflight("rehearsal-2")).code == "presence_unknown"


def test_a_soap_answer_naming_players_is_in_game(cli_rig):
    cli_rig.soap.players = [2]
    arun(cli_rig.host.refresh())
    assert cli_rig.host.refusal()[0] == "in_game"


def test_cli_mode_refuses_a_recent_discord_post(cli_rig):
    cli_rig.his_post_age_s = 600
    assert arun(cli_rig.preflight()).code == "owner_active"           # MindHost's code (PM ruling 3)
    assert cli_rig.host.refusal() == ("owner_active", "You posted on Discord in the last 15 minutes.")
    cli_rig.his_post_age_s = DISCORD_QUIET_S
    arun(cli_rig.host.refresh())
    assert cli_rig.host.refusal() == (None, None)


def test_an_unreadable_discord_post_is_unknown_presence(cli_rig):
    def broken():
        raise sqlite3.OperationalError("disk I/O error")
    cli_rig.host._newest_post = broken
    arun(cli_rig.host.refresh())
    assert cli_rig.host.refusal()[0] == "presence_unknown"


def test_an_old_reading_is_unknown_presence(cli_rig):
    arun(cli_rig.host.refresh())
    assert cli_rig.host.refusal() == (None, None)
    cli_rig.clock._mono += clihost.STALE_S + 1
    assert cli_rig.host.refusal()[0] == "presence_unknown"


def test_cli_mode_stops_on_the_minds_stop_request(cli_rig):
    written = []
    cli_rig.when("RUNNING", lambda: (written.append(cli_rig.clock.monotonic()), cli_rig.write_stop()))
    r = arun(cli_rig.run("rehearsal-1"))
    assert r.code == "mind_started" and r.outcome == "interrupted"
    assert cli_rig.stops[0][:2] == ("shutdown", "mind_started") and cli_rig.stops[0][2] - written[0] <= STOP_POLL_S
    assert cli_rig.ollama.calls == ["stop", "start"] and read_active(cli_rig.data) is None
    assert not (cli_rig.data / STOP).exists()              # the CLI removes the request when it ends


def test_cli_mode_stops_when_the_mind_takes_its_instance_lock(cli_rig):
    held = []
    cli_rig.when("RUNNING", lambda: held.append(acquire_instance_lock(cli_rig.data)))
    try:
        r = arun(cli_rig.run("rehearsal-1"))
    finally:
        for lock in held:
            lock.release()
    assert (r.outcome, r.code) == ("interrupted", "mind_started") and cli_rig.ollama.calls == ["stop", "start"]


def unreadable_lock(data):
    raise PermissionError("invented: the lock file cannot be opened")


def test_an_unreadable_instance_lock_is_the_mind_starting(cli_rig, caplog):                  # fix round 1, item 2
    cli_rig.when("RUNNING", lambda: setattr(cli_rig.host, "_lock_held", unreadable_lock))
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        r = arun(cli_rig.run("rehearsal-1"))
    assert (r.outcome, r.code) == ("interrupted", "mind_started")
    assert cli_rig.ollama.calls == ["stop", "start"]                    # only the run's own stop and its restore
    assert "gpu_run_cli_lock_unread" in caplog.text and "code=lock_unreadable" in caplog.text


def test_an_unreadable_instance_lock_during_the_preflight_refuses_the_run(cli_rig):           # fix round 1, item 2
    async def slow_preflight(sleep):          # the detector's 30 s sample, as the live one takes it
        await sleep(30.0)
        return None
    cli_rig.detector.preflight = slow_preflight
    cli_rig.host._lock_held = unreadable_lock
    with pytest.raises(RunRefused) as refused:
        arun(cli_rig.run("rehearsal-1"))
    assert refused.value.refusal.code == "mind_started" and cli_rig.ollama.calls == []


def test_cli_mode_stops_on_his_discord_post_mid_run(cli_rig):
    cli_rig.when("RUNNING", lambda: setattr(cli_rig, "his_post_age_s", 0))
    r = arun(cli_rig.run("rehearsal-1"))
    assert (r.outcome, r.code) == ("login_abort", "owner_active")       # PM ruling 3
    assert cli_rig.stops[0][:2] == ("discord", "owner_active")


def test_cli_mode_presence_turning_unknown_mid_run_stops_it(cli_rig):
    cli_rig.world_open = True

    def soap_fails():
        cli_rig.soap.exit = 1
    cli_rig.when("RUNNING", soap_fails)
    r = arun(cli_rig.run("rehearsal-1"))
    assert (r.outcome, r.code) == ("login_abort", "presence_unknown")


def test_cli_mode_abort_request_is_his_abort_with_the_full_restore(cli_rig):
    written = []
    cli_rig.when("RUNNING", lambda: (written.append(cli_rig.clock.monotonic()), cli_rig.write_abort()))
    r = arun(cli_rig.run("rehearsal-1"))
    assert cli_rig.stops[0][:2] == ("owner", None) and cli_rig.stops[0][2] - written[0] <= STOP_POLL_S
    assert (r.outcome, r.code, r.live_gpu) == ("owner_abort", "owner", True)
    assert cli_rig.ollama.calls == ["stop", "start"] and not (cli_rig.data / ABORT).exists()


def test_a_second_go_during_a_cli_run_leaves_its_abort_request_alone(cli_rig):      # PRRT_kwDOVcK35c7A0R8Z
    """Another CLI process's go while this run is active: refused run_active at its claim, before it touches a
    request file, so the Abort he sent this run still reaches it."""
    rig = cli_rig
    other = CliHost(rig.data, root=rig.root, live_model=LIVE, embedding_model=EMBED, ollama=FakeOllama(),
                    clock=rig.clock.poll, soap=rig.soap, world_open=rig._world, newest_post=lambda: rig.post_ts,
                    release_lock=rig.root / "no-release.lock", chat_conf=rig.root / "absent.conf")
    other._fails = _no_fails

    async def fresh():                                              # in its first step: before this run acts
        other.reading = other._read()
        return other.reading
    other.refresh = fresh
    second = Runner(other, detector=StubDetector(), ollama=FakeOllama(), clock=rig.clock, disk=lambda path: 2000.0,
                    ram=lambda: 64.0, available=lambda: 32.0, gpu=lambda: (1500, 23000))
    seen: dict = {}

    async def second_go():
        plan, path = rig.plan("rehearsal-2")
        with pytest.raises(RunRefused) as refused:
            await clihost.go(other, second, plan, path)
        seen["code"] = refused.value.refusal.code
        seen["abort_left"] = (rig.data / ABORT).exists()

    def at_running():
        rig.write_abort()                                           # his Abort, for the run under way
        seen["task"] = asyncio.ensure_future(second_go())           # and a second go from another terminal
    rig.when("RUNNING", at_running)

    async def go():
        r = await rig.run("rehearsal-1")
        await seen["task"]
        return r
    r = arun(go())
    assert seen["code"] == "run_active" and seen["abort_left"]     # refused, the request left for its run
    assert rig.stops[0][:2] == ("owner", None)
    assert (r.id, r.outcome, r.code, r.live_gpu) == ("rehearsal-1", "owner_abort", "owner", True)
    assert not (rig.data / ABORT).exists()                          # its own run removed it at its end


def test_a_go_refused_at_its_claim_never_removes_a_request_file(cli_rig):            # PRRT_kwDOVcK35c7A0R8Z
    write_active(cli_rig.data, {"id": "rehearsal-1", "attempt": 1, "state": "RUNNING", "mode": "cli",
                                "owner_pid": os.getpid(), "owner_created": cli.process_created(os.getpid())})
    cli_rig.write_abort()
    cli_rig.write_stop()
    plan, path = cli_rig.plan("rehearsal-2")
    with pytest.raises(RunRefused) as refused:
        arun(clihost.go(cli_rig.host, cli_rig.runner, plan, path))
    assert refused.value.refusal.code == "run_active"
    assert (cli_rig.data / ABORT).exists() and (cli_rig.data / STOP).exists()


def test_a_go_refused_at_the_cli_lock_never_removes_a_request_file(cli_rig):        # G7 fix round 1
    """A CLI-mode run under way holds the CLI lock for its whole run, so a second go is refused at that lock and
    touches nothing: his Abort, or a starting mind's stop, still reaches the run."""
    write_active(cli_rig.data, {"id": "rehearsal-1", "attempt": 1, "state": "RUNNING", "mode": "cli",
                                "owner_pid": os.getpid(), "owner_created": cli.process_created(os.getpid())})
    cli_rig.write_abort()
    cli_rig.write_stop()
    plan, path = cli_rig.plan("rehearsal-2")
    held = clihost.cli_lock(cli_rig.data, "rehearsal-1")         # the run under way's own lock
    try:
        with pytest.raises(RunRefused) as refused:
            arun(clihost.go(cli_rig.host, cli_rig.runner, plan, path))
    finally:
        held.release()
    assert refused.value.refusal.code == "run_active"
    assert (cli_rig.data / ABORT).exists() and (cli_rig.data / STOP).exists()


def go_with_record(rig, plan, path, record):
    """clihost.go with a `record` step (the go's ledger line, right after the claim), driven on the rig's clock."""
    async def go():
        task = asyncio.ensure_future(clihost.go(rig.host, rig.runner, plan, path, record=record))
        rig.clock.task = task
        while not task.done():
            await rig.clock.advance(WATCH_S)
            if rig.state == "RUNNING":
                await asyncio.sleep(0.05)
        return task
    return arun(go())


def stopped_by_his_abort(rig, task) -> None:
    assert rig.stops and rig.stops[0][:2] == ("owner", None)     # his stop won
    if task.exception() is not None:                             # inside the run's own preflight: a refusal
        assert isinstance(task.exception(), RunRefused) and task.exception().refusal.code == "owner"
    else:
        assert (task.result().outcome, task.result().code) == ("owner_abort", "owner")
    assert not (rig.data / ABORT).exists() and read_active(rig.data) is None   # removed once the run ended


def test_an_abort_written_right_after_the_claim_reaches_the_run(cli_rig):           # G7 fix round 1, item 1
    """His Abort (the console's, or `abort` from another terminal) lands as soon as the run is claimed, while the
    go still records its ledger line: it was not there when the go took its lock, so it is never taken for an
    earlier run's, and it stops this run."""
    rig = cli_rig
    plan, path = rig.plan("rehearsal-1")
    seen = {}

    def record():                                       # the go's ledger line: the run is claimed by now
        seen["claimed"] = read_active(rig.data)["id"]
        (rig.data / ABORT).write_text(json.dumps({"by": "console", "at": rig.clock.now()}), encoding="utf-8")
    task = go_with_record(rig, plan, path, record)
    assert seen["claimed"] == "rehearsal-1"
    stopped_by_his_abort(rig, task)


def test_an_abort_that_replaces_an_earlier_one_after_the_claim_reaches_the_run(cli_rig):  # Codex round (PR 570)
    """An earlier run's abort.request is there when the go takes its lock, and his Abort for this run rewrites it
    right after the claim: it no longer matches what the go noted, so it stays and stops this run."""
    rig = cli_rig
    plan, path = rig.plan("rehearsal-1")
    rig.write_abort()                                   # an earlier run's, noted at the lock
    time.sleep(0.01)                                    # a later write: its mtime differs at any clock resolution

    def record():                                       # the run is claimed: his Abort, through the same file
        (rig.data / ABORT).write_text(json.dumps({"by": "console", "at": rig.clock.now(), "run": "rehearsal-1"}),
                                      encoding="utf-8")
    stopped_by_his_abort(rig, go_with_record(rig, plan, path, record))


def test_an_earlier_runs_requests_are_removed_once_claimed_and_never_stop_the_run(cli_rig):  # Codex round
    """Request files an earlier run left, unchanged since the go took its lock, are removed once the run is
    claimed, before it looks for requests: the run is never stopped by them."""
    plan, path = cli_rig.plan("rehearsal-1", args=("--steps", "3", "--every-ms", "5"))
    cli_rig.write_abort()
    cli_rig.write_stop()
    seen = {}

    def record():                                       # claimed, not yet cleaned: both still there
        seen["before"] = ((cli_rig.data / ABORT).exists(), (cli_rig.data / STOP).exists())
    task = go_with_record(cli_rig, plan, path, record)
    r = task.result()
    assert seen["before"] == (True, True)
    assert r.outcome == "done" and cli_rig.stops == []
    assert not (cli_rig.data / ABORT).exists() and not (cli_rig.data / STOP).exists()


def second_cli(rig):
    """Another CLI process's host and runner on the same data dir (its reading taken in its first step)."""
    other = CliHost(rig.data, root=rig.root, live_model=LIVE, embedding_model=EMBED, ollama=FakeOllama(),
                    clock=rig.clock.poll, soap=rig.soap, world_open=rig._world, newest_post=lambda: rig.post_ts,
                    release_lock=rig.root / "no-release.lock", chat_conf=rig.root / "absent.conf")
    other._fails = _no_fails

    async def fresh():
        other.reading = other._read()
        return other.reading
    other.refresh = fresh
    runner = Runner(other, detector=StubDetector(), ollama=FakeOllama(), clock=rig.clock, on_state=rig._on_state,
                    disk=lambda path: 2000.0, ram=lambda: 64.0, available=lambda: 32.0, gpu=lambda: (1500, 23000))
    return other, runner


def test_two_concurrent_cli_gos_claim_once_and_the_other_touches_nothing(cli_rig):   # PRRT_kwDOVcK35c7BdYFb
    rig = cli_rig
    other, second = second_cli(rig)
    plans = [quick_plan("rehearsal-1"), quick_plan("rehearsal-2")]
    paths = [write_plan(rig.data, p) for p in plans]
    rig.write_stop()                                       # an older request, as the winner finds it
    recorded: list[str] = []

    def record(plan, path):
        def go():
            recorded.append(plan.id)
            record_go(rig.data, plan.id, digest(path), by="cli", now=rig.clock.now())
        return go

    async def go():
        both = [asyncio.ensure_future(clihost.go(h, r, p, path, record=record(p, path)))
                for h, r, p, path in ((rig.host, rig.runner, plans[0], paths[0]), (other, second, plans[1], paths[1]))]
        rig.clock.task = together = asyncio.gather(*both, return_exceptions=True)
        while not together.done():
            await rig.clock.advance(WATCH_S)
            if rig.state == "RUNNING":
                await asyncio.sleep(0.05)
        return together.result()
    results = arun(go())
    won = [r for r in results if not isinstance(r, BaseException)]
    lost = [r for r in results if isinstance(r, RunRefused)]
    assert len(won) == 1 and len(lost) == 1 and lost[0].refusal.code == "run_active"
    assert won[0].outcome == "done" and recorded == [won[0].id]            # the loser recorded nothing
    assert [r["id"] for r in ledger_rows(rig.data) if r["kind"] == "go"] == [won[0].id]
    assert [r["id"] for r in rig.receipts()] == [won[0].id] and read_active(rig.data) is None


def test_two_runners_on_one_data_dir_claim_active_json_once(cli_rig):                # PRRT_kwDOVcK35c7BdYFb
    rig = cli_rig
    _, second = second_cli(rig)
    plans = [quick_plan("rehearsal-1"), quick_plan("rehearsal-2")]
    paths = [write_plan(rig.data, p) for p in plans]

    async def go():
        first = rig.runner.start(plans[0], paths[0], by="cli")           # its claim creates active.json
        assert read_active(rig.data)["id"] == "rehearsal-1"
        with pytest.raises(RunRefused) as refused:
            second.start(plans[1], paths[1], by="cli")                      # before the first task ever ran
        first.cancel()                                                      # never entered: its claim ends with it
        await asyncio.gather(first, return_exceptions=True)
        return refused.value.refusal.code
    assert arun(go()) == "run_active" and read_active(rig.data) is None


def test_a_cli_go_losing_the_claim_to_a_mind_run_records_nothing(cli_rig):            # Codex round 2b
    rig = cli_rig
    plan = quick_plan("rehearsal-2")
    path = write_plan(rig.data, plan)
    write_active(rig.data, {"id": "rehearsal-1", "attempt": 1, "state": "RUNNING", "mode": "mind",
                            "owner_pid": os.getpid()})
    recorded: list[str] = []
    with pytest.raises(RunRefused) as refused:
        arun(clihost.go(rig.host, rig.runner, plan, path, record=lambda: recorded.append(plan.id)))
    assert refused.value.refusal.code == "run_active" and recorded == [] and ledger_rows(rig.data) == []
    assert read_active(rig.data)["id"] == "rehearsal-1"


def test_a_cli_go_sets_an_empty_active_json_aside_and_runs(cli_rig):                     # Codex round 2b
    from leeroy_mind.gputrain.ledger import ACTIVE, ACTIVE_UNREADABLE, read_marker
    (cli_rig.data / ACTIVE).parent.mkdir(parents=True, exist_ok=True)
    (cli_rig.data / ACTIVE).write_bytes(b"")              # a claimant died mid-write (older code, a torn disk)
    r = arun(cli_rig.run("rehearsal-1", args=("--steps", "3", "--every-ms", "5")))
    assert r.outcome == "done" and read_active(cli_rig.data) is None
    assert read_marker(cli_rig.data, ACTIVE_UNREADABLE)["code"] == "active_unreadable"
    assert [p.read_bytes() for p in (cli_rig.data / "gputrain").glob("active.json.unreadable-*")] == [b""]


LOCK_HOLDER = """
import sys, time
sys.path.insert(0, sys.argv[2])
from leeroy_mind.gputrain.clihost import cli_lock
lock = cli_lock(sys.argv[1])
print("held", flush=True)
time.sleep(120)
"""


def test_a_cli_go_while_another_process_holds_the_cli_lock_is_refused_until_it_dies(tmp_data, monkeypatch, capsys,
                                                                                     tmp_path):  # PRRT_..BdYFb
    """A go while another CLI process holds gputrain/cli.lock is refused run_active before it records, removes
    or writes anything; once that process dies (a crash), the OS releases the lock and the next go runs."""
    tmp_data.plan(quick_plan())
    made = stopped_cli(monkeypatch, tmp_data)
    made.runner = Runner(made.host, detector=made.detector, ollama=made.host.ollama, clock=made.host.clock,
                         disk=lambda path: 2000.0, ram=lambda: 64.0, available=lambda: 32.0, gpu=lambda: (1500, 23000))
    for rel in (STOP, ABORT):
        (tmp_data.dir / rel).write_text("{}", encoding="utf-8")
    script = tmp_path / "hold_lock.py"
    script.write_text(LOCK_HOLDER, encoding="utf-8")
    holder = subprocess.Popen([sys.executable, str(script), str(tmp_data.dir), str(Path(cli.__file__).parents[2])],
                              stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "held"
        before = ledger_rows(tmp_data)
        assert main(["--data-dir", tmp_data, "go", "rehearsal-1", "--digest", shown(tmp_data, "rehearsal-1")]) == 1
        assert "run_active" in capsys.readouterr().err
        assert ledger_rows(tmp_data) == before and read_active(tmp_data) is None    # no go line, no active.json
        assert (tmp_data.dir / STOP).exists() and (tmp_data.dir / ABORT).exists()  # no request removed
        assert made.host.ollama.calls == []
    finally:
        holder.kill()
        holder.wait()
        holder.stdout.close()
    assert main(["--data-dir", tmp_data, "go", "rehearsal-1", "--digest", shown(tmp_data, "rehearsal-1")]) == 0
    assert "rehearsal-1 #1 done" in capsys.readouterr().out


def test_a_stop_during_the_runs_own_preflight_is_a_refusal(cli_rig):
    cli_rig.soap.players = [0, 1]

    async def slow_preflight(sleep):          # his login lands while the 30 s sample runs
        await sleep(25.0)
        return None
    cli_rig.detector.preflight = slow_preflight
    with pytest.raises(RunRefused) as refused:
        arun(cli_rig.run("rehearsal-1"))
    assert refused.value.refusal.code == "in_game" and cli_rig.ollama.calls == []
    assert read_active(cli_rig.data) is None and cli_rig.receipts() == []


def test_a_clean_run_never_polls_a_stop(cli_rig):
    r = arun(cli_rig.run("rehearsal-1", args=("--steps", "3", "--every-ms", "5")))
    assert (r.outcome, r.live_gpu) == ("done", True) and cli_rig.stops == []


def test_cli_host_ensure_live_is_ollama_answering_with_the_live_model_listed(cli_rig):
    assert arun(cli_rig.host.ensure_live()) is True
    cli_rig.ollama.tags = {EMBED}
    assert arun(cli_rig.host.ensure_live()) is False
    cli_rig.ollama.up = False
    assert arun(cli_rig.host.ensure_live()) is False


def test_cli_host_pause_and_resume_change_nothing(cli_rig):
    assert arun(cli_rig.host.pause("rehearsal-1")) is True
    assert arun(cli_rig.host.resume()) is None
    assert cli_rig.host.holders() == frozenset() and cli_rig.host.waits(16) == []
    assert cli_rig.host.locks() == []
    (cli_rig.root / "no-release.lock").write_text("x", encoding="utf-8")
    assert cli_rig.host.locks() == ["release_lock"]


def test_newest_post_reads_his_rows_read_only(tmp_path):
    from dbtemplate import open_migrated
    db = tmp_path / "mind.db"
    conn = open_migrated(db)
    try:
        for author, origin, ts in ((1, "human", 100.0), (101, "mind", 300.0), (1, "human", 200.0), (7, "human", 400.0)):
            conn.execute("INSERT INTO discord_message(channel, author, origin, text, ts) "
                         "VALUES('general', ?, ?, 'x', ?)", (author, origin, ts))
        conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('human_guid', '1')")
        conn.commit()
    finally:
        conn.close()
    assert clihost.newest_post(db) == 200.0             # his rows only, once his guid is stored
    con2 = sqlite3.connect(db)
    con2.execute("DELETE FROM meta WHERE key = 'human_guid'")
    con2.commit()
    con2.close()
    assert clihost.newest_post(db) == 400.0             # any human row before the mind knows him
    empty = tmp_path / "empty.db"
    sqlite3.connect(empty).close()
    assert clihost.newest_post(empty) is None           # no Discord table: no post
    with pytest.raises(sqlite3.Error):
        clihost.newest_post(tmp_path / "absent.db")      # read-only never creates one
    assert not (tmp_path / "absent.db").exists()


def test_soap_reader_runs_the_scripts_command(tmp_path, monkeypatch):
    seen = {}

    def fake_run(argv, **kw):
        seen["argv"], seen["kw"] = argv, kw
        return SimpleNamespace(returncode=0, stdout="Connected players: 0 (peak: 0).")
    monkeypatch.setattr(clihost.subprocess, "run", fake_run)
    assert clihost.soap_server_info(tmp_path) == (0, "Connected players: 0 (peak: 0).")
    assert seen["argv"][1:] == ["-I", str(tmp_path / "scripts" / "ac-soap.py"), "--timeout",
                                str(clihost.SOAP_S), "server", "info"]
    assert seen["kw"]["timeout"] > clihost.SOAP_S

    def times_out(argv, **kw):
        raise subprocess.TimeoutExpired(argv, 1)
    monkeypatch.setattr(clihost.subprocess, "run", times_out)
    assert clihost.soap_server_info(tmp_path) == (1, "")


# -- PM rulings (G6): exit codes, the mind's wait ---------------------------------------------------------------

@pytest.mark.parametrize("receipt, code", [
    ({"outcome": "done", "live_gpu": True}, 0), ({"outcome": "owner_abort", "live_gpu": True}, 0),
    ({"outcome": "stopped_by_owner", "live_gpu": None}, 0), ({"outcome": "login_abort", "live_gpu": None}, 0),
    ({"outcome": "foreign_abort", "live_gpu": True}, 0), ({"outcome": "failed", "live_gpu": True}, 3),
    ({"outcome": "login_abort", "live_gpu": False}, 4), ({"outcome": "failed", "live_gpu": False}, 4),
    ({"outcome": "interrupted", "live_gpu": None}, 5)])
def test_a_cli_mode_go_exits_by_how_the_run_ended(receipt, code):
    assert cli.run_exit(receipt) == code


@pytest.mark.parametrize("args, tags, code, outcome", [
    (("--steps", "2", "--every-ms", "5", "--fail", "oom"), {LIVE, EMBED}, 3, "failed"),
    (("--steps", "2", "--every-ms", "5"), {EMBED}, 4, "failed"),           # the live model is not listed
])
def test_cli_mode_go_exit_codes_through_main(tmp_data, monkeypatch, capsys, args, tags, code, outcome):
    tmp_data.plan(quick_plan(args=args))
    made = stopped_cli(monkeypatch, tmp_data)
    made.host.ollama.tags = set(tags)
    made.runner = Runner(made.host, detector=made.detector, ollama=made.host.ollama, clock=made.host.clock,
                         disk=lambda path: 2000.0, ram=lambda: 64.0, available=lambda: 32.0, gpu=lambda: (1500, 23000))
    assert main(["--data-dir", tmp_data, "go", "rehearsal-1", "--digest", shown(tmp_data, "rehearsal-1")]) == code
    receipt = [r for r in ledger_rows(tmp_data) if r["kind"] == "receipt"][-1]
    assert receipt["outcome"] == outcome


def test_help_documents_the_exit_codes(capsys):
    assert cli.main(["--help"]) == 0
    out = capsys.readouterr().out
    assert "exit codes:" in out and "3    the run failed" in out
    assert "4    the live model is not known to be back" in out


def test_the_minds_wait_is_the_cli_runs_worst_case_stop():                                        # PM ruling 2
    from leeroy_mind.gputrain import control
    from leeroy_mind.gputrain.procs import KILL_S, OLLAMA_START_S, Ollama
    from leeroy_mind.gputrain.runner import OLLAMA_START_TRIES
    assert Ollama("http://127.0.0.1:1").start_s == OLLAMA_START_S
    assert control.CLI_STOP_WAIT_S == clihost.CLI_STOP_S == (
        STOP_POLL_S + 2 * OLLAMA_START_TRIES * OLLAMA_START_S + 3 * KILL_S + clihost.RECEIPT_DB_S)
