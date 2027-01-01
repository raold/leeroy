import asyncio
import http.server
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from conftest import run
from leeroy_mind.gputrain import fake_trainer, procs
from leeroy_mind.gputrain.plan import Phase
from leeroy_mind.gputrain.procs import (EVENTS, KILL_S, RUN_ENV, THREAD_VARS, EventError, Ollama, OllamaError,
                                        PhaseProc, RamWatch, free_disk_gib, gpu_memory, ollama_env, parse_event,
                                        phase_env, process_created)
from leeroy_mind.selfies.job import pid_alive

TRAINER = ""
HEX = "ab" * 32


@pytest.fixture(scope="session", autouse=True)
def _trainer_copy(tmp_path_factory):
    """The stdlib-only trainer, run from a copy: the live guard refuses any launch whose command line
    names leeroy_mind (the mind service), and the copy is the same file."""
    global TRAINER
    copy = tmp_path_factory.mktemp("trainer") / "fake_trainer.py"
    shutil.copyfile(fake_trainer.__file__, copy)
    TRAINER = str(copy)


def phase(threads=8, name="fake", cmd=("x",)):
    return Phase(name, "none", 1.0, 0.0, cmd, threads=threads)


def fake_phase(*args, name="fake"):
    return phase(name=name, cmd=(sys.executable, TRAINER, *args))


async def collect(p):
    return [e async for e in p.events()]


async def run_to_end(ph, tmp_path):
    p = await PhaseProc.start(ph, run_dir=tmp_path, base_env=os.environ)
    try:
        return p, await collect(p)
    finally:
        await p.kill()
        p.close()


# -- events ----------------------------------------------------------------------------------------

def test_events_are_numbers_only():
    assert parse_event(b'{"type":"step","step":3,"loss":0.5}') == {"type": "step", "step": 3, "loss": 0.5}
    for bad in (b'{"type":"step","note":"hi"}', b'{"type":"error","code":"Out Of Memory"}', b'[1]',
                b'{"type":"talk"}'):
        with pytest.raises(EventError):
            parse_event(bad)


def test_the_event_names():
    assert EVENTS == {"loaded", "step", "checkpoint", "eval", "done", "error"}


@pytest.mark.parametrize("line", [
    b'{"type":"loaded","load_s":1.5}', b'{"type":"eval","auc":0.8,"n":12}',
    b'{"type":"checkpoint","step":4,"path":"ckpt/4"}',
    b'{"type":"done","outputs":{"m.bin":"' + HEX.encode() + b'"},"metrics":{"loss":0.1}}',
    b'{"type":"done","outputs":{},"metrics":{}}', b'{"type":"error","code":"oom"}', b'  {"type":"step"}\r\n'])
def test_good_events_parse(line):
    assert parse_event(line)["type"] in EVENTS


@pytest.mark.parametrize("line", [
    b'', b'not json', b'{"type":"step","loss":NaN}', b'{"type":"step","loss":Infinity}', b'{"type":"step","a":true}',
    b'{"type":"step","a":"1"}', b'\xff\xfe', b'{"type":"checkpoint","step":1.5,"path":"p"}',
    b'{"type":"checkpoint","step":true,"path":"p"}', b'{"type":"checkpoint","step":1}',
    b'{"type":"checkpoint","step":1,"path":3}', b'{"type":"checkpoint","step":1,"path":"p","x":1}',
    b'{"type":"done","outputs":{"m":"zz"},"metrics":{}}', b'{"type":"done","outputs":{"m":"' + HEX.upper().encode()
    + b'"},"metrics":{}}', b'{"type":"done","outputs":{},"metrics":{"a":"b"}}', b'{"type":"done","outputs":{}}',
    b'{"type":"done","outputs":[],"metrics":{}}', b'{"type":"error"}', b'{"type":"error","code":""}',
    b'{"type":"error","code":"' + b"a" * 41 + b'"}', b'{"type":"error","code":"oom","why":"x"}',
    b'{"type":["step"]}', b'{"step":1}', b'[' * 100000,
    b'{"type":"step","x":' + b"9" * 400 + b"}",
    b'{"type":"done","outputs":{},"metrics":{"m":' + b"9" * 400 + b"}}",
    b'{"type":"error","code":"oom\\n"}',
    b'{"type":"done","outputs":{"m":"' + HEX.encode() + b'\\n"},"metrics":{}}'])
def test_bad_events_are_refused(line):
    with pytest.raises(EventError) as e:
        parse_event(line)
    assert line[:20] not in str(e.value).encode() or line == b''     # reasons are codes, never the line


# -- the fake trainer as a real child ----------------------------------------------------------------

def test_fake_trainer_runs_to_done_in_its_own_tree(tmp_path):
    async def go():
        p, events = await run_to_end(fake_phase("--steps", "2", "--every-ms", "10", "--checkpoint-every", "2"),
                                     tmp_path)
        assert [e["type"] for e in events] == ["loaded", "step", "step", "checkpoint", "done"]
        assert events[-1]["metrics"] and all(len(v) == 64 for v in events[-1]["outputs"].values())
        assert p.returncode == 0
    run(go())


def test_exit_early_ends_after_loaded_without_done(tmp_path):
    async def go():
        p, events = await run_to_end(fake_phase("--exit-early", "--steps", "5", "--every-ms", "1"), tmp_path)
        assert [e["type"] for e in events] == ["loaded"] and p.returncode == 0
    run(go())


def test_a_failing_trainer_ends_with_its_error_code(tmp_path):
    async def go():
        p, events = await run_to_end(fake_phase("--steps", "3", "--every-ms", "1", "--fail", "oom"), tmp_path)
        assert [e["type"] for e in events] == ["loaded", "step", "step", "step", "error"]
        assert events[-1]["code"] == "oom" and p.returncode == 1
    run(go())


SENTINEL = b"persona-sentinel-4f1c prompt text"
STDERR_TEXT = SENTINEL + b"\nsecond line\n"
SPEAKER = f"import sys; sys.stderr.buffer.write({STDERR_TEXT!r}); sys.stderr.flush(); sys.exit(3)"


def test_stderr_text_is_never_kept_only_its_counts(tmp_path):
    """A trainer that prints a prompt or persona line on stderr (and no event at all): nothing under the run dir
    holds the text; the phase keeps bytes, lines, a digest and the exit code."""
    async def go():
        p, events = await run_to_end(phase(cmd=(sys.executable, "-c", SPEAKER)), tmp_path)
        assert events == []
        files = [f for f in tmp_path.rglob("*") if f.is_file()]
        assert not any(SENTINEL in f.read_bytes() for f in files)
        summary = await asyncio.wait_for(p.stderr_summary(), 10)
        assert not any(SENTINEL in f.read_bytes() for f in tmp_path.rglob("*") if f.is_file())
        assert summary == json.loads((tmp_path / "fake.stderr.json").read_text(encoding="utf-8"))
        assert summary["bytes"] == len(STDERR_TEXT) and summary["lines"] == 2
        assert summary["returncode"] == 3 and len(summary["sha256"]) == 64
        assert not (tmp_path / "fake.stderr.log").exists()
    run(go())


def test_a_quiet_trainer_has_empty_stderr_counts(tmp_path):
    async def go():
        p, _ = await run_to_end(fake_phase("--steps", "1", "--every-ms", "1"), tmp_path)
        summary = await asyncio.wait_for(p.stderr_summary(), 10)
        assert (summary["bytes"], summary["lines"], summary["returncode"]) == (0, 0, 0)
    run(go())


def test_a_nan_loss_is_one_nan_loss_error_then_the_stream_ends(tmp_path):
    async def go():
        p, events = await run_to_end(fake_phase("--steps", "5", "--every-ms", "1", "--nan-at", "2"), tmp_path)
        assert [e["type"] for e in events] == ["loaded", "step", "error"]
        assert events[-1] == {"type": "error", "code": "nan_loss"}
    run(go())


@pytest.mark.parametrize("line", [b'{"type":"step","step":2,"loss":NaN}', b'{"type":"eval","auc":-Infinity}',
                                  b'{"type":"loaded","load_s":Infinity}',
                                  b'{"type":"done","outputs":{},"metrics":{"m":NaN}}'])
def test_a_non_finite_number_is_refused_as_nan_loss(line):
    with pytest.raises(EventError) as e:
        parse_event(line)
    assert e.value.code == "nan_loss"


@pytest.mark.parametrize("line", [b'{"type":"step","loss":"NaN"}', b'{"type":"step","x":' + b"9" * 400 + b"}",
                                  b'{"type":"done","outputs":{},"metrics":{"m":"NaN"}}', b'not json'])
def test_other_bad_numbers_are_not_nan_loss(line):
    with pytest.raises(EventError) as e:
        parse_event(line)
    assert e.value.code != "nan_loss" and e.value.code


def test_kill_ends_the_whole_tree_within_five_seconds(tmp_path):
    async def go():
        p = await PhaseProc.start(fake_phase("--hang", "--child"), run_dir=tmp_path, base_env=os.environ)
        try:
            events = p.events()
            loaded = await events.__anext__()               # the grandchild started before `loaded`
            assert loaded["type"] == "loaded"
            grandchild = int(loaded["child_pid"])
            pids = p.pids()
            assert len(pids) >= (2 if os.name == "nt" else 1) and p.left() >= 1
            if os.name == "nt":
                assert grandchild in pids and pid_alive(grandchild)
            ms = await p.kill()
            assert ms <= KILL_S * 1000 and p.left() == 0
            assert not any(pid_alive(pid) for pid in pids) and not pid_alive(grandchild)
            assert p.returncode is not None
        finally:
            p.close()
    run(go())


def test_kill_is_harmless_twice_on_a_live_tree_and_after_the_trainer_ended(tmp_path):
    async def go():
        p = await PhaseProc.start(fake_phase("--hang", "--child"), run_dir=tmp_path, base_env=os.environ)
        try:
            await p.events().__anext__()
            assert p.left() >= 1
            assert await p.kill() >= 0 and p.left() == 0
            assert await p.kill() >= 0 and p.left() == 0
        finally:
            p.close()
        p, _ = await run_to_end(fake_phase("--steps", "1", "--every-ms", "1"), tmp_path)
        assert await p.kill() >= 0 and p.left() == 0
    run(go())


def test_kill_reports_a_tree_that_would_not_die(tmp_path, monkeypatch):
    async def go():
        p = await PhaseProc.start(fake_phase("--hang"), run_dir=tmp_path, base_env=os.environ)
        try:
            real_left = p._tree.left
            monkeypatch.setattr(procs, "KILL_S", 0.3)
            monkeypatch.setattr(p._tree, "left", lambda: 2)
            with pytest.raises(procs.KillError) as e:
                await p.kill()
            assert e.value.left == 2
            monkeypatch.setattr(p._tree, "left", real_left)
            await p.kill()
            assert p.left() == 0
        finally:
            p.close()
    run(go())


@pytest.mark.skipif(os.name != "nt", reason="job membership")
def test_suspend_touches_only_processes_in_our_job(tmp_path):
    async def go():
        p = await PhaseProc.start(fake_phase("--hang"), run_dir=tmp_path, base_env=os.environ)
        try:
            await p.events().__anext__()
            assert procs._signal_all(frozenset({os.getpid()}), suspend=True, job_handle=p._job()) == 0
            assert p.suspend() >= 1 and p.resume() >= 1
        finally:
            await p.kill()
            p.close()
    run(go())


@pytest.mark.skipif(os.name != "nt", reason="NtSuspendProcess")
def test_suspend_stops_the_trainer_and_resume_lets_it_go_on(tmp_path):
    async def go():
        p = await PhaseProc.start(fake_phase("--steps", "40", "--every-ms", "50"), run_dir=tmp_path,
                                  base_env=os.environ)
        seen = []

        async def pump():
            async for e in p.events():
                seen.append(e["type"])
        reader = asyncio.ensure_future(pump())
        try:
            while not seen:
                await asyncio.sleep(0.02)
            p.suspend()
            await asyncio.sleep(0.3)                       # lines already in the pipe drain
            frozen = len(seen)
            await asyncio.sleep(0.6)
            assert len(seen) == frozen and not reader.done()   # nothing more while suspended
            p.resume()
            await asyncio.wait_for(reader, 10)
            assert len(seen) > frozen and seen[-1] == "done"
        finally:
            await p.kill()
            p.close()
    run(go())


def test_phase_env_sets_the_offline_hub_and_thread_caps():
    env = phase_env(phase(threads=8), {"KEEP": "1", "HF_HUB_OFFLINE": "0"})
    assert env["HF_HUB_OFFLINE"] == "1" and env["DO_NOT_TRACK"] == "1" and env["OMP_NUM_THREADS"] == "8"
    assert env["KEEP"] == "1" and all(env[v] == "8" for v in THREAD_VARS)
    assert all(env[k] == v for k, v in RUN_ENV.items())
    assert RUN_ENV["HF_HOME"] == "F:/cache/huggingface" and RUN_ENV["TORCH_HOME"] == "F:/cache/torch"


# -- watches -----------------------------------------------------------------------------------------

class FakeProc:
    def __init__(self, froze=1, thawed=1):
        self.calls, self.froze, self.thawed = [], froze, thawed

    def suspend(self):
        self.calls.append("suspend")
        return self.froze

    def resume(self):
        self.calls.append("resume")
        return self.thawed


def test_ram_watch_suspends_below_6_and_resumes_above_10():
    proc = FakeProc()
    w = RamWatch(proc)
    assert (w.tick(5.9), w.tick(8.0), w.tick(5.0), w.tick(10.1), w.tick(12.0)) == ("suspended", None, None,
                                                                                   "resumed", None)
    assert proc.calls == ["suspend", "resume"]
    assert w.tick(7.0) is None and w.tick(5.5) == "suspended"


def test_a_suspend_that_froze_nothing_is_not_reported_as_suspended():
    proc = FakeProc(froze=0)
    w = RamWatch(proc)
    assert w.tick(5.0) is None and w.tick(12.0) is None and proc.calls == ["suspend"]
    proc.froze = 2
    assert w.tick(5.0) == "suspended"


def test_a_resume_that_thawed_nothing_keeps_the_suspension_and_is_retried():
    proc = FakeProc(thawed=0)
    w = RamWatch(proc)
    assert w.tick(5.0) == "suspended"
    assert w.tick(12.0) is None and w.suspended
    assert w.tick(12.0) is None and w.suspended
    proc.thawed = 2
    assert w.tick(12.0) == "resumed" and not w.suspended
    assert proc.calls == ["suspend", "resume", "resume", "resume"]


COUNTER = """import sys, time
n = 0
while True:
    n += 1
    with open(sys.argv[1] + '.tmp', 'w') as f:
        f.write(str(n))
    import os; os.replace(sys.argv[1] + '.tmp', sys.argv[1])
    time.sleep(0.02)
"""
LAUNCHER = """import json, subprocess, sys, time
child = subprocess.Popen([sys.executable, '-c', sys.argv[1], sys.argv[2]], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
print(json.dumps({'type': 'loaded', 'child_pid': child.pid}), flush=True)
time.sleep(600)
"""


def _count(path: Path) -> int:
    for _ in range(200):
        try:
            return int(path.read_text())
        except (OSError, ValueError):
            time.sleep(0.01)
    raise AssertionError("no counter")


@pytest.mark.skipif(os.name == "nt", reason="POSIX process groups; Windows freezes the job's processes")
def test_posix_suspend_freezes_the_workers_the_phase_started(tmp_path):
    """The launcher's child keeps a counter: suspend() must stop it too (SIGSTOP to the process group, as the
    tree's kill uses SIGKILL), and resume() must let it go on."""
    counter = tmp_path / "counter"

    async def go():
        p = await PhaseProc.start(phase(cmd=(sys.executable, "-c", LAUNCHER, COUNTER, str(counter))),
                                  run_dir=tmp_path, base_env=os.environ)
        try:
            await asyncio.wait_for(p.events().__anext__(), 10)
            deadline = time.monotonic() + 10
            while not counter.exists():
                assert time.monotonic() < deadline, "the counting child wrote nothing within 10 s"
                await asyncio.sleep(0.02)
            assert p.suspend() >= 1
            await asyncio.sleep(0.2)
            frozen = _count(counter)
            await asyncio.sleep(0.5)
            assert _count(counter) == frozen
            assert p.resume() >= 1
            await asyncio.sleep(0.5)
            assert _count(counter) > frozen
        finally:
            await p.kill()
            p.close()
        assert p.suspend() == 0 and p.resume() == 0     # a closed tree signals nothing
    run(go())


def test_free_disk_and_memory_readings(tmp_path):
    assert free_disk_gib(tmp_path) > 0
    if os.name == "nt":
        assert procs.available_ram_gib() > 0 and procs.commit_headroom_gib() > 0


def test_gpu_memory_reads_nvidia_smi(monkeypatch):
    def fake(cmd, **kw):
        assert cmd[0] == "nvidia-smi"
        return subprocess.CompletedProcess(cmd, 0, stdout="1234, 22000\n", stderr="")
    monkeypatch.setattr(procs.subprocess, "run", fake)
    assert gpu_memory() == (1234, 22000)
    monkeypatch.setattr(procs.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 9, stdout="", stderr=""))
    assert gpu_memory() is None

    def boom(*a, **k):
        raise FileNotFoundError
    monkeypatch.setattr(procs.subprocess, "run", boom)
    assert gpu_memory() is None


# -- Ollama control, against fakes and a throwaway local server ----------------------------------------

def test_ollama_env_takes_registry_values(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODELS", "C:/old")
    monkeypatch.setenv("PATH_X", "keep")
    env = ollama_env(read=lambda: {"OLLAMA_MODELS": r"F:\OllamaModels"})
    assert env["OLLAMA_MODELS"] == r"F:\OllamaModels" and env["PATH_X"] == "keep"


def test_registry_values_prefer_the_user_hive_and_only_ollama_keys(monkeypatch):
    seen = {"machine": {"OLLAMA_A": "m", "OLLAMA_B": "m", "PATH": "x"}, "user": {"OLLAMA_B": "u", "TEMP": "t"}}
    monkeypatch.setattr(procs, "_read_hive", lambda which: seen[which])
    assert procs.registry_values() == {"OLLAMA_A": "m", "OLLAMA_B": "u"}


class FakeOllamaServer:
    """A local HTTP server standing in for Ollama on a free port (never 11434). The port is its own from the
    start, so no test beside this one can take it: bound but not listening, it refuses like a stopped server.
    It comes up once; after down() take a new one."""

    def __init__(self, ps=None, tags=None):
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self.ps, self.tags, self.server = ps or [], tags or [], None
        self.timer = None
        self.posts = []

    def up(self):
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                body = {"/api/version": {"version": "0.0"}, "/api/ps": {"models": outer.ps},
                        "/api/tags": {"models": outer.tags}}.get(self.path)
                self.send_response(200 if body is not None else 404)
                self.end_headers()
                self.wfile.write(json.dumps(body or {}).encode())

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                outer.posts.append((self.path, json.loads(body)))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"{}")

            def log_message(self, *a):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", self.port), H, bind_and_activate=False)
        server.socket.close()
        server.socket = self.sock
        server.server_activate()
        self.server = server
        threading.Thread(target=server.serve_forever, daemon=True).start()

    def down(self):
        if self.timer:
            self.timer.cancel()
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server = None
        self.sock.close()


class FakeSpawn:
    def __init__(self, server, up_after_s):
        self.server, self.up_after_s, self.calls = server, up_after_s, []

    def __call__(self, args, **kw):
        self.calls.append((args, kw))
        self.server.timer = threading.Timer(self.up_after_s, self.server.up)
        self.server.timer.daemon = True
        self.server.timer.start()


class FakeRun:
    """taskkill and tasklist over a process table {pid: (image, parent pid)}. taskkill /IM ends the image
    and, with /T, its descendants, except the pids in `linger` (a runner that outlives the stop)."""

    def __init__(self, alive=("ollama app.exe", "ollama.exe"), table=None, stubborn=False, linger=()):
        self.table = dict(table) if table is not None else {100 + i: (n, 1) for i, n in enumerate(sorted(alive))}
        self.table.setdefault(1, ("explorer.exe", 0))      # a machine always lists something
        self.cmds, self.stubborn, self.linger, self.kws = [], stubborn, set(linger), []
        self.list_rc, self.list_empty = 0, False

    def parents(self):
        return {pid: ppid for pid, (_, ppid) in self.table.items()}

    def __call__(self, cmd, **kw):
        self.cmds.append(list(cmd))
        self.kws.append(kw)
        if cmd[0] == "taskkill":
            image = cmd[cmd.index("/IM") + 1]
            roots = {p for p, (n, _) in self.table.items() if n == image}
            if not self.stubborn:
                for pid in self._with_descendants(roots):
                    if pid not in self.linger:
                        self.table.pop(pid, None)
            return subprocess.CompletedProcess(cmd, 0 if roots else 128, stdout="", stderr="")
        assert cmd[0] == "tasklist"
        if self.list_rc:
            return subprocess.CompletedProcess(cmd, self.list_rc, stdout="", stderr="denied")
        if self.list_empty:
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        rows = "".join(f'"{n}","{pid}","Console","1","1 K"\n' for pid, (n, _) in sorted(self.table.items()))
        return subprocess.CompletedProcess(cmd, 0, stdout=rows, stderr="")

    def _with_descendants(self, roots):
        out, todo = set(roots), list(roots)
        while todo:
            parent = todo.pop()
            for pid, (_, ppid) in self.table.items():
                if ppid == parent and pid not in out:
                    out.add(pid)
                    todo.append(pid)
        return out


def make_ollama(server, *, run=None, up_after_s=3, **kw):
    spawn = FakeSpawn(server, up_after_s)
    run = run or FakeRun()
    return Ollama(server.url, run=run, spawn=spawn, parents=run.parents, env=lambda: {"OLLAMA_MODELS": "F:/m"}, **kw), spawn


def test_the_fake_server_keeps_its_port_while_it_is_down():
    """Tests run side by side: a port that is let go and bound again later may be another one's by then."""
    server = FakeOllamaServer()
    try:
        o, _ = make_ollama(server)
        with pytest.raises(OSError):
            socket.create_server(("127.0.0.1", server.port)).close()
        assert run(o.running()) is False
        server.up()
        assert run(o.running()) is True
    finally:
        server.down()


def test_ollama_stop_then_start_with_fakes():
    server = FakeOllamaServer()
    try:
        fake_run = FakeRun()
        o, spawn = make_ollama(server, run=fake_run, up_after_s=1)
        assert run(o.running()) is False
        assert run(o.stop()) >= 0 and set(fake_run.table) == {1}
        assert ["taskkill", "/IM", "ollama app.exe", "/T", "/F"] in fake_run.cmds
        assert fake_run.cmds.index(["taskkill", "/IM", "ollama app.exe", "/T", "/F"]) < \
            fake_run.cmds.index(["taskkill", "/IM", "ollama.exe", "/T", "/F"])
        assert run(o.start()) >= 1000 and run(o.running()) is True
        args, kw = spawn.calls[0]
        assert Path(str(args[0] if isinstance(args, (list, tuple)) else args)).name == "ollama app.exe"
        assert kw["env"]["OLLAMA_MODELS"] == "F:/m"
    finally:
        server.down()


def test_ollama_unload_asks_for_keep_alive_zero():
    server = FakeOllamaServer()
    server.up()
    try:
        o, _ = make_ollama(server)
        run(o.unload("reflection:27b"))
        assert server.posts == [("/api/generate", {"model": "reflection:27b", "keep_alive": 0})]
    finally:
        server.down()


def test_ollama_start_timeout_raises_start():
    server = FakeOllamaServer()
    try:
        o, _ = make_ollama(server, up_after_s=99, start_s=0.6)
        with pytest.raises(OllamaError) as e:
            run(o.start())
        assert e.value.code == "start"
    finally:
        server.down()


def test_ollama_stop_that_leaves_a_process_raises_stop():
    server = FakeOllamaServer()
    try:
        o, _ = make_ollama(server, run=FakeRun(stubborn=True), stop_s=0.6)
        with pytest.raises(OllamaError) as e:
            run(o.stop())
        assert e.value.code == "stop"
    finally:
        server.down()


def test_listed_and_loaded():
    server = FakeOllamaServer(ps=[{"name": "m:1", "size": 19_000_000_000, "size_vram": 18_000_000_000}],
                              tags=[{"name": "a:1"}, {"name": "b:2"}, {"bad": 1}])
    server.up()
    try:
        o, _ = make_ollama(server)
        assert run(o.running()) is True
        assert run(o.listed()) == {"a:1", "b:2"}
        assert run(o.loaded()) == [{"name": "m:1", "size": 19_000_000_000, "size_vram": 18_000_000_000}]
    finally:
        server.down()


RUNNER_TABLE = {10: ("ollama app.exe", 1), 11: ("ollama.exe", 10), 12: ("llama-server.exe", 11),
                13: ("conhost.exe", 12), 20: ("llama-server.exe", 5), 21: ("chrome.exe", 1)}


def test_pids_are_ollamas_whole_tree_and_not_a_foreign_llama_server():
    fake = FakeRun(table=RUNNER_TABLE)
    o = Ollama("http://127.0.0.1:1", run=fake, parents=fake.parents)
    assert o.pids() == frozenset({10, 11, 12, 13})        # runners under ollama.exe in; pid 20 (his) out


def test_a_runner_that_lingers_past_stop_fails_with_its_code():
    fake = FakeRun(table=RUNNER_TABLE, linger={12})
    o = Ollama("http://127.0.0.1:1", run=fake, parents=fake.parents, stop_s=0.6)
    with pytest.raises(OllamaError) as e:
        run(o.stop())
    assert e.value.code == "ollama_runner_alive"
    assert 20 in fake.table                                # his llama-server was never touched


def test_stop_waits_for_runners_and_leaves_a_foreign_llama_server_alone():
    fake = FakeRun(table=RUNNER_TABLE)
    o = Ollama("http://127.0.0.1:1", run=fake, parents=fake.parents)
    assert run(o.stop()) >= 0
    assert set(fake.table) == {1, 20, 21}


def test_every_command_gets_a_timeout_within_stop_s():
    fake = FakeRun(table=RUNNER_TABLE)
    o = Ollama("http://127.0.0.1:1", run=fake, parents=fake.parents, stop_s=7.0)
    run(o.stop())
    assert fake.kws and all(0 < kw["timeout"] <= 7.0 for kw in fake.kws)


def test_a_failed_listing_is_not_nothing_running():
    for edit in (lambda f: setattr(f, "list_rc", 1), lambda f: setattr(f, "list_empty", True)):
        fake = FakeRun(table=RUNNER_TABLE)
        edit(fake)
        o = Ollama("http://127.0.0.1:1", run=fake, parents=fake.parents, stop_s=0.6)
        with pytest.raises(OllamaError) as e:
            run(o.stop())
        assert e.value.code == "proc_table" and not any(c[0] == "taskkill" for c in fake.cmds)
        with pytest.raises(OllamaError) as e:
            o.pids()
        assert e.value.code == "proc_table"


def test_a_listing_that_fails_while_waiting_is_code_stop():
    fake = FakeRun(table=RUNNER_TABLE)
    real = fake.__call__
    calls = {"n": 0}

    def flaky(cmd, **kw):
        if cmd[0] == "tasklist":
            calls["n"] += 1
            if calls["n"] > 1:
                return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="")
        return real(cmd, **kw)
    o = Ollama("http://127.0.0.1:1", run=flaky, parents=fake.parents, stop_s=0.6)
    with pytest.raises(OllamaError) as e:
        run(o.stop())
    assert e.value.code == "stop"


def test_an_empty_parent_map_is_a_failure_before_anything_is_stopped():
    fake = FakeRun(table=RUNNER_TABLE)
    o = Ollama("http://127.0.0.1:1", run=fake, parents=lambda: {}, stop_s=0.6)
    with pytest.raises(OllamaError) as e:
        run(o.stop())
    assert e.value.code == "proc_table" and not any(c[0] == "taskkill" for c in fake.cmds)


def test_tool_errors_and_timeouts_become_ollama_errors():
    for exc in (OSError("x"), subprocess.TimeoutExpired("tasklist", 1), UnicodeDecodeError("utf-8", b"\xff", 0, 1, "x")):
        def boom(cmd, **kw):
            raise exc
        o = Ollama("http://127.0.0.1:1", run=boom, parents=lambda: {1: 0}, stop_s=0.6)
        with pytest.raises(OllamaError) as e:
            o.pids()
        assert e.value.code == "proc_table"
        with pytest.raises(OllamaError):
            run(o.stop())


@pytest.mark.skipif(os.name != "nt", reason="job breakaway")
def test_start_breaks_away_from_the_job_and_falls_back_when_refused():
    server = FakeOllamaServer()
    try:
        o, spawn = make_ollama(server, up_after_s=0)
        run(o.start())
        assert spawn.calls[0][1]["creationflags"] & procs.CREATE_BREAKAWAY_FROM_JOB
        server.down()
        server = FakeOllamaServer()
        refusing = FakeSpawn(server, 0)
        inner = refusing.__call__

        def spawn2(args, **kw):
            if kw["creationflags"] & procs.CREATE_BREAKAWAY_FROM_JOB:
                refusing.calls.append((args, kw))
                raise PermissionError(5, "denied")
            return inner(args, **kw)
        o2 = Ollama(server.url, run=FakeRun(), spawn=spawn2, env=lambda: {}, parents=lambda: {1: 0})
        run(o2.start())
        flags = [kw["creationflags"] for _, kw in refusing.calls]
        assert flags[0] & procs.CREATE_BREAKAWAY_FROM_JOB and not flags[-1] & procs.CREATE_BREAKAWAY_FROM_JOB
        assert flags[-1] & subprocess.DETACHED_PROCESS
    finally:
        server.down()


def test_process_created_tells_a_reused_pid_apart():
    me = process_created(os.getpid())
    assert isinstance(me, int) and me > 0 and process_created(os.getpid()) == me
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    born = process_created(child.pid)
    child.wait()
    assert born is None or born != me                  # a different process, a different birth
    assert process_created(child.pid) in (None, born)   # gone (or, rarely, not yet reaped): never another birth
    assert process_created(2 ** 31 - 1) is None
