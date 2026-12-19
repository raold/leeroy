"""The console's GPU runs panel (console/gpurunview.py): his prepared plans with their previews, Go,
Not now and Abort run, the markers a run left and the last receipts; Free GPU while a GPU run started
from the command line holds the GPU. The mind is a contract-checked fake link, Ollama is never
reached and every file lives in the test's own data dir."""
import json
import logging
import os
import sys

import pytest

from conftest import run
from console.rig import FakeMind, http, make_app, running
from console.test_console_library import FakeLink
from leeroy_mind.app import InstanceLock
from leeroy_mind.console import gpurunview, gpuview, mindlink
from leeroy_mind.console.httpd import text
from leeroy_mind.console.mindlink import LinkError
from leeroy_mind.gputrain.ledger import (ABORT, ACTIVE, CLI_LOCK, RECEIPT_UNREADABLE, RESTORE_FAILED, Receipt,
                                         record_go, write_receipt)
from leeroy_mind.gputrain.plan import Phase, Plan, digest, dump

PILOT = Plan(id="photo-pilot", track="photo", purpose="a synthetic pilot of the photo identity track",
             prepared=1_800_000_000.0, inputs=(), disk_gib=1.0, ram_gib=1.0, checks=("sheets look right",),
             phases=(Phase("train", "exclusive", 20.0, 14.0, (sys.executable, "-c", "pass")),))
HEX = "a" * 64
MIND_STOPPED = "The mind is stopped: ask Claude to run it from the CLI."
CLI_UNDER_WAY = "A GPU run started from the command line is under way: press Abort run to stop it first."


def write_plan(data, plan=PILOT):
    path = data / "gputrain" / "plans" / f"{plan.id}.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump(plan), encoding="utf-8")
    return path


def receipt(n, **kw):
    values = dict(id="photo-pilot", attempt=n, track="photo", digest=HEX, outcome="done", code="", started=1.0e9 + n,
                  ended=1.0e9 + n + 60, phases=[], quiet_s=60.0, vram_peak_mb=None, last_checkpoint=None,
                  outputs={}, metrics={}, kill_ms=None, restore_ms=1200, live_gpu=True, by="console")
    values.update(kw)
    return Receipt(**values)


def marker(data, rel, code, run_id="photo-pilot", attempt=1):
    path = data / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"id": run_id, "attempt": attempt, "at": 1.0e9, "code": code}), encoding="utf-8")


class Mind:
    """The mind's gpu_run op as a script: status, plans and show from what the test sets; every other
    action answers `answers[action]`."""

    def __init__(self):
        self.status = {"ok": True, "id": None, "state": None, "phase": None, "index": None, "phases": None,
                       "started": None, "elapsed_s": None, "est_left_min": None, "vram_peak_mb": None,
                       "foreign": None, "foreign_names": [], "refused": None}
        self.plans = []
        self.previews = {}
        self.on_show = None  # called with each show's args (a test's slow mind)
        self.answers = {"go": {"ok": True, "started": True, "id": "photo-pilot"},
                        "abort": {"ok": True, "id": "photo-pilot", "stopping": True},
                        "clear": {"ok": True, "cleared": True},
                        "veto": {"ok": False, "error": "veto_unavailable", "message": "later"}}

    def __call__(self, op, args):
        assert op == "gpu_run"
        action = args["action"]
        if action == "status":
            return self.status
        if action == "plans":
            return {"ok": True, "plans": self.plans}
        if action == "show":
            if self.on_show is not None:
                self.on_show(args)
            plan = next(p for p in self.plans if p.get("id") == args["id"])
            return {"ok": True, **plan, "preview": self.previews.get(args["id"], "")}
        return self.answers[action]


def summary(plan_digest=HEX, plan_id="photo-pilot"):
    return {"id": plan_id, "track": "photo", "purpose": "a synthetic pilot", "digest": plan_digest,
            "est_min": 20.0, "quiet_min": 21.0, "vram_gib": 14.0, "phases": 1, "went": False}


class Rig:
    """One ConsoleApp per call, on the test's data dir, with the scripted mind behind a FakeLink."""

    def __init__(self, tmp_path):
        self.data = tmp_path / "mind-data"
        self.data.mkdir()
        self.mind = Mind()
        self.link = FakeLink(self.mind)
        self.stopped = False
        self.enabled = True
        self.monotonic = None

    def app(self):
        app = make_app(self.data, mind=FakeMind(self.data) if self.stopped else running(self.data), link=self.link,
                       monotonic=self.monotonic)
        app.controls.enabled = self.enabled
        return app

    def mind_stopped(self):
        self.stopped = True

    def fake_status(self, **kw):
        self.mind.status.update(kw)

    async def _call(self, method, path, body=None, *, app=None):
        app = app or self.app()
        await app.start()
        try:
            return await http(app, method, path, body=body, origin=method == "POST")
        finally:
            await app.close()

    def get(self, path):
        return run(self._call("GET", path))

    def post(self, path, body):
        return run(self._call("POST", path, body))

    def routes(self) -> set:
        """The console's routes as its handler builds them (a local dict inside ConsoleApp._handle): read
        from the handler's frame by a route that answers in place of GET /api/guide."""
        seen = {}

        async def grab(req):
            seen.update(sys._getframe(1).f_locals["routes"])
            return text(200, "ok")

        async def go():
            app = self.app()
            app._api_guide = grab
            await app.start()
            try:
                assert (await http(app, "GET", "/api/guide")).status == 200
            finally:
                await app.close()
            return seen
        found = run(go())
        self.handlers = found
        return set(found)


@pytest.fixture
def console_rig(tmp_path):
    return Rig(tmp_path)


@pytest.fixture
def fake_link(console_rig):
    return console_rig.link


def files(root):
    return sorted((p.relative_to(root).as_posix(), p.stat().st_size, p.stat().st_mtime_ns)
                  for p in root.rglob("*") if p.is_file())


# -- the brief's tests ----------------------------------------------------------------------------------

def test_routes_register_get_post_and_sheet(console_rig):
    assert {("GET", "/api/gpurun"), ("POST", "/api/gpurun"), ("GET", "/api/gpurun/sheet")} <= console_rig.routes()
    # Free GPU's POST is the view's own (it checks for a CLI-mode run first, then hands over to the app's)
    assert console_rig.handlers[("POST", "/api/gpu")].__func__ is gpurunview.GpuRunView.free_gpu


def test_go_forwards_id_and_digest_to_the_mind(console_rig, fake_link):
    console_rig.post("/api/gpurun", {"action": "go", "id": "photo-pilot", "digest": "a" * 64})
    assert fake_link.calls[-1][1:] == ("gpu_run", {"action": "go", "id": "photo-pilot", "digest": "a" * 64})


def test_go_is_refused_while_the_mind_is_stopped(console_rig, fake_link):
    console_rig.mind_stopped()
    r = console_rig.post("/api/gpurun", {"action": "go", "id": "x", "digest": "a" * 64})
    assert r.json()["error"] == "mind_stopped"
    assert r.json() == {"ok": False, "error": "mind_stopped", "message": MIND_STOPPED}
    assert not fake_link.calls


def test_sheet_paths_are_built_from_integers_only(console_rig):
    assert console_rig.get("/api/gpurun/sheet?guid=..%2F101&version=1").status == 400


def test_status_never_logs_foreign_names(console_rig, caplog):
    caplog.set_level(logging.DEBUG)
    console_rig.fake_status(id="photo-pilot", state="FOREIGN_ABORT", foreign={"pids": 1, "vram_mb": 900},
                            foreign_names=["somegame.exe"])
    r = console_rig.get("/api/gpurun")
    assert r.json()["foreign_names"] == ["somegame.exe"]  # shown to him only
    assert "somegame" not in caplog.text


# -- the go and the other actions -------------------------------------------------------------------------

def test_a_go_waits_for_the_runs_preflight_and_other_actions_keep_the_normal_timeout(console_rig, fake_link):
    from leeroy_mind.gputrain.__main__ import GO_S
    assert gpurunview.GO_S == GO_S  # the CLI's own wait for the same answer
    assert console_rig.post("/api/gpurun", {"action": "go", "id": "photo-pilot", "digest": HEX}).status == 200
    assert fake_link.timeouts[-1] == GO_S
    for body in ({"action": "abort"}, {"action": "clear", "marker": "detector_blind"},
                 {"action": "veto", "guid": 101, "on": True}):
        console_rig.post("/api/gpurun", body)
        assert fake_link.calls[-1][2] == body and fake_link.timeouts[-1] == mindlink.STATUS_S


def test_a_refused_go_comes_back_in_the_minds_words(console_rig):
    console_rig.mind.answers["go"] = {"ok": False, "error": "in_game",
                                      "message": "Log out of WoW first: a GPU run needs the GPU."}
    r = console_rig.post("/api/gpurun", {"action": "go", "id": "photo-pilot", "digest": HEX})
    assert r.status == 409
    assert r.json()["error"] == "in_game" and r.json()["message"] == "Log out of WoW first: a GPU run needs the GPU."


class SilentLink(FakeLink):
    """A link whose request went out and got no answer (a go may have started)."""

    def call(self, pids, op, args=None, *, timeout=3.0):
        self.calls.append((tuple(pids), op, args))
        self.timeouts.append(timeout)
        raise LinkError("the control endpoint did not answer (TimeoutError)", unanswered=True)


def test_a_go_the_mind_never_answered_says_it_may_have_started(console_rig):
    console_rig.link = SilentLink(console_rig.mind)
    r = console_rig.post("/api/gpurun", {"action": "go", "id": "photo-pilot", "digest": HEX})
    assert r.status == 409 and r.json()["error"] == "mind_unavailable"
    assert "may have started" in r.json()["message"]


def test_a_go_the_console_could_not_send_says_so(console_rig, fake_link):
    fake_link.error = "control.json is not the running mind's (a stopped run left it)"
    r = console_rig.post("/api/gpurun", {"action": "go", "id": "photo-pilot", "digest": HEX})
    assert r.status == 409 and r.json()["message"] == (
        "The console cannot reach the mind (control.json is not the running mind's (a stopped run left it)): "
        "nothing was sent.")


@pytest.mark.parametrize("body", [{"action": "go", "id": "photo-pilot"}, {"action": "go", "id": "../x", "digest": HEX},
                                  {"action": "go", "id": "photo-pilot", "digest": "A" * 64},
                                  {"action": "clear", "marker": "attach_failed"}, {"action": "plans"},
                                  {"action": "status"}, {"action": "nope"}, {"action": "abort", "id": "x1"}])
def test_malformed_actions_never_reach_the_mind(console_rig, fake_link, body):
    assert console_rig.post("/api/gpurun", body).status == 400
    assert not fake_link.calls


def test_control_off_refuses_changes_but_previews_and_status_still_read(console_rig, fake_link):
    console_rig.enabled = False
    console_rig.mind.plans = [summary()]
    console_rig.mind.previews["photo-pilot"] = "GPU run photo-pilot\n[ Go ]  [ Not now ]"
    for body in ({"action": "go", "id": "photo-pilot", "digest": HEX}, {"action": "abort"},
                 {"action": "clear", "marker": "restore_failed"}):
        r = console_rig.post("/api/gpurun", body)
        assert r.status == 403 and r.json()["error"] == "control_disabled"
    assert not fake_link.calls
    assert console_rig.post("/api/gpurun", {"action": "show", "id": "photo-pilot"}).json()["preview"].startswith(
        "GPU run photo-pilot")
    view = console_rig.get("/api/gpurun").json()
    assert view["enabled"] is False and view["plans"][0]["digest"] == HEX


def test_a_busy_console_refuses_every_action(console_rig, fake_link):
    async def go():
        app = console_rig.app()
        await app.start()
        try:
            app.controls.busy = ("mind", "stop")
            r = await http(app, "POST", "/api/gpurun", origin=True,
                           body={"action": "go", "id": "photo-pilot", "digest": HEX})
            assert r.status == 409 and r.json()["error"] == "mind_unavailable"
        finally:
            app.controls.busy = None
            await app.close()
    run(go())
    assert not fake_link.calls


def test_clear_forwards_the_marker_and_shows_the_minds_refusal_in_its_words(console_rig, fake_link):
    from leeroy_mind.gputrain.control import RECEIPT_PENDING
    r = console_rig.post("/api/gpurun", {"action": "clear", "marker": "receipt_unreadable"})
    assert r.status == 200 and r.json()["cleared"] is True
    assert fake_link.calls[-1][2] == {"action": "clear", "marker": "receipt_unreadable"}
    # the mind's own refusal (replay_failed while active.json stays: G7 fix round 1, item 2), word for word
    console_rig.mind.answers["clear"] = {"ok": False, "error": "receipt_pending", "message": RECEIPT_PENDING}
    r = console_rig.post("/api/gpurun", {"action": "clear", "marker": "receipt_unreadable"})
    assert r.status == 409 and r.json() == {"ok": False, "error": "receipt_pending", "message": RECEIPT_PENDING}


# -- the status -------------------------------------------------------------------------------------------

def test_status_with_the_mind_running_asks_plans_status_and_one_preview_per_digest(console_rig, fake_link):
    console_rig.mind.plans = [summary(), {"id": None, "error": "bad_plan"}]
    console_rig.mind.previews["photo-pilot"] = "GPU run photo-pilot (Track 3, persona photo identity)"
    console_rig.fake_status(id="photo-pilot", state="RUNNING", phase="train", index=0, phases=1, elapsed_s=120.0,
                            est_left_min=19.0, foreign_names=["ignored.exe"],
                            refused={"code": "in_game", "message": "Log out of WoW first."})
    marker(console_rig.data, RESTORE_FAILED, "restore_failed")

    async def go():
        app = console_rig.app()
        await app.start()
        try:
            first = (await http(app, "GET", "/api/gpurun")).json()
            shows = sum(1 for c in fake_link.calls if c[2]["action"] == "show")
            second = (await http(app, "GET", "/api/gpurun")).json()
            again = sum(1 for c in fake_link.calls if c[2]["action"] == "show")
            asked = len(fake_link.calls)
            brief = (await http(app, "GET", "/api/gpurun?brief=1")).json()
            assert len(fake_link.calls) == asked  # the closed panel's poll reads the files only
            return first, second, brief, shows, again
        finally:
            await app.close()
    first, second, brief, shows, again = run(go())
    assert shows == 1 and again == 1  # the preview is kept for its digest a while
    assert first["mind"] == "running" and first["error"] is None
    plan = first["plans"][0]
    assert plan["digest"] == HEX and plan["preview"].startswith("GPU run photo-pilot")
    assert first["plans"][1] == {"id": None, "error": "bad_plan"}
    assert first["active"]["id"] == "photo-pilot" and first["active"]["phase"] == "train"
    assert first["foreign_names"] == []  # names only while a hold lasts
    assert first["refused"] == {"code": "in_game", "message": "Log out of WoW first."}
    assert first["restore_failed"] is True and first["markers"]["restore_failed"]["code"] == "restore_failed"
    assert second["plans"][0]["preview"] == plan["preview"]
    assert brief["plans"] == [] and "receipts" not in brief and brief["restore_failed"] is True


def test_previews_share_one_deadline_and_a_late_one_is_not_ready(console_rig, fake_link):  # G7 fix round 1, 3
    clock = [1000.0]
    console_rig.monotonic = lambda: clock[0]
    plans = [summary(plan_id=f"plan-{n}") for n in (1, 2, 3)]
    console_rig.mind.plans = plans
    console_rig.mind.previews.update({p["id"]: "GPU run " + p["id"] for p in plans})

    def slow(args):                     # each preview takes the mind 6 s
        clock[0] += 6.0
    console_rig.mind.on_show = slow
    view = console_rig.get("/api/gpurun").json()
    shows = [(c[2]["id"], t) for c, t in zip(fake_link.calls, fake_link.timeouts) if c[2]["action"] == "show"]
    assert shows == [("plan-1", gpurunview.SHOW_S), ("plan-2", gpurunview.PREVIEWS_S - 6.0)]
    assert [p["preview"] for p in view["plans"]] == ["GPU run plan-1", "GPU run plan-2", None]  # not ready: no Go
    assert gpurunview.PREVIEWS_S + 2 * mindlink.STATUS_S < 30  # plans, status and previews: inside the page's GET
    console_rig.mind.on_show = None
    view = console_rig.get("/api/gpurun").json()                # a later GET brings it
    assert view["plans"][2]["preview"] == "GPU run plan-3"


def test_status_with_the_mind_stopped_reads_plans_receipts_and_markers_without_writing(console_rig, fake_link):
    console_rig.mind_stopped()
    data = console_rig.data
    path = write_plan(data)
    record_go(data, PILOT.id, digest(path), by="cli", now=1.0e9)
    for n in range(1, 8):
        write_receipt(data, receipt(n, outcome="login_abort" if n == 7 else "done", code="login" if n == 7 else ""))
    marker(data, RECEIPT_UNREADABLE, "replay_failed")
    before = files(data / "gputrain")
    view = console_rig.get("/api/gpurun").json()
    assert files(data / "gputrain") == before and not fake_link.calls
    assert view["mind"] == "stopped" and view["why"] == MIND_STOPPED and view["active"] is None
    plan = view["plans"][0]
    assert plan["id"] == "photo-pilot" and plan["digest"] == digest(path) and plan["went"] is True
    assert plan["quiet_min"] == 21.0 and "mind running FAIL (stopped)" in plan["preview"]
    assert [r["attempt"] for r in view["receipts"]] == [3, 4, 5, 6, 7]
    assert view["receipts"][-1]["outcome"] == "login_abort" and view["receipts"][-1]["code"] == "login"
    assert view["markers"]["receipt_unreadable"]["code"] == "replay_failed" and view["restore_failed"] is False


def test_the_closed_panels_poll_counts_plans_and_sees_a_hold_from_the_files(console_rig, fake_link):
    path = write_plan(console_rig.data)
    active = {"id": "photo-pilot", "attempt": 1, "state": "FOREIGN_ABORT", "index": 0, "phase": "train",
              "mode": "mind", "owner_pid": 101, "owner_created": None, "started": 1.0e9, "by": "console"}
    (console_rig.data / ACTIVE).write_text(json.dumps(active), encoding="utf-8")
    view = console_rig.get("/api/gpurun?brief=1").json()
    assert not fake_link.calls and view["mind"] == "running"
    assert view["plans"][0]["digest"] == digest(path) and "preview" not in view["plans"][0]
    assert view["active"]["state"] == "FOREIGN_ABORT" and view["foreign_names"] == []


def test_a_cli_run_shows_with_the_mind_stopped(console_rig, fake_link):
    console_rig.mind_stopped()
    write_plan(console_rig.data)
    active = {"id": "photo-pilot", "attempt": 2, "state": "RUNNING", "index": 0, "phase": "train", "mode": "cli",
              "owner_pid": os.getpid(), "owner_created": None, "started": 1.0e9, "by": "cli"}
    (console_rig.data / ACTIVE).write_text(json.dumps(active), encoding="utf-8")
    lock = InstanceLock(console_rig.data / CLI_LOCK).acquire()
    try:
        view = console_rig.get("/api/gpurun").json()
    finally:
        lock.release()
    assert view["active"]["id"] == "photo-pilot" and view["active"]["mode"] == "cli"
    assert view["active"]["owner"] == "running" and view["active"]["phases"] == 1
    assert view["active"]["elapsed_s"] >= 0
    gone = console_rig.get("/api/gpurun").json()
    assert gone["active"]["owner"] == "gone"


# -- the identity sheet -----------------------------------------------------------------------------------

@pytest.mark.parametrize("query", ["guid=..%2F101&version=1", "guid=101&version=..%2F1", "guid=101",
                                   "version=1", "guid=-1&version=1", "guid=101&version=1.0",
                                   "guid=0&version=1", "guid=101&guid=102&version=1", "guid=%EF%BC%91&version=1",
                                   "guid=4294967296&version=1"])
def test_a_sheet_is_asked_for_by_integers_only(console_rig, query):
    assert console_rig.get("/api/gpurun/sheet?" + query).status == 400


def test_a_sheet_is_served_from_the_selfie_data_or_404(console_rig, tmp_path):
    selfie_data = tmp_path / "selfie-data"
    (console_rig.data / "mind.toml").write_text(f'[selfies]\ndata = "{selfie_data.as_posix()}"\n', encoding="utf-8")
    assert console_rig.get("/api/gpurun/sheet?guid=101&version=3").status == 404
    sheet = selfie_data / "identity" / "101" / "3" / "sheet.jpg"
    sheet.parent.mkdir(parents=True)
    sheet.write_bytes(b"\xff\xd8\xff\xe0synthetic")
    r = console_rig.get("/api/gpurun/sheet?guid=101&version=3")
    assert r.status == 200 and r.header("content-type") == "image/jpeg" and r.body == sheet.read_bytes()
    sheet.write_bytes(b"not a jpeg")
    assert console_rig.get("/api/gpurun/sheet?guid=101&version=3").status == 404


# -- the mind stopped: his Abort and Free GPU during a CLI-mode run ---------------------------------------

def cli_run(data, run_id="photo-pilot"):
    active = {"id": run_id, "attempt": 1, "state": "RUNNING", "index": 0, "phase": "train", "mode": "cli",
              "owner_pid": os.getpid(), "owner_created": None, "started": 1.0e9, "by": "cli"}
    (data / ACTIVE).parent.mkdir(parents=True, exist_ok=True)
    (data / ACTIVE).write_text(json.dumps(active), encoding="utf-8")


@pytest.fixture
def no_ollama(monkeypatch):
    """gpuview.stopped (the stopped mind's direct unload) as a recorder: it must not run while a CLI run
    holds the GPU."""
    calls = []

    async def stopped(url, action, **kw):
        calls.append(action)
        return {"ok": True, "loaded": [], "unloaded": [], "freed_bytes": 0,
                "message": "The mind is stopped; unloaded 0 models."}
    monkeypatch.setattr(gpuview, "stopped", stopped)
    return calls


def test_abort_with_the_mind_stopped_asks_a_cli_run_to_stop(console_rig, fake_link):
    console_rig.mind_stopped()
    r = console_rig.post("/api/gpurun", {"action": "abort"})
    assert r.status == 409 and r.json()["error"] == "mind_stopped"
    cli_run(console_rig.data)
    lock = InstanceLock(console_rig.data / CLI_LOCK).acquire()
    try:
        r = console_rig.post("/api/gpurun", {"action": "abort"})
    finally:
        lock.release()
    assert r.status == 200 and r.json()["ok"] is True and r.json()["id"] == "photo-pilot"
    assert json.loads((console_rig.data / ABORT).read_text(encoding="utf-8"))["by"] == "console"
    assert not fake_link.calls


def test_free_gpu_during_a_cli_run_asks_it_to_stop_and_drives_no_ollama(console_rig, no_ollama):
    console_rig.mind_stopped()
    cli_run(console_rig.data)
    lock = InstanceLock(console_rig.data / CLI_LOCK).acquire()
    try:
        r = console_rig.post("/api/gpu", {"action": "pause"})
    finally:
        lock.release()
    assert r.status == 200 and r.json()["ok"] is True and "command line" in r.json()["message"]
    assert r.json()["mind_down"] is True and r.json()["paused"] is False
    assert (console_rig.data / ABORT).exists()
    assert no_ollama == []


def test_free_gpu_while_a_cli_go_starts_is_refused_in_words(console_rig, no_ollama):
    console_rig.mind_stopped()
    lock = InstanceLock(console_rig.data / CLI_LOCK).acquire()  # its go holds the lock, not yet its claim
    try:
        r = console_rig.post("/api/gpu", {"action": "pause"})
    finally:
        lock.release()
    assert r.status == 409 and r.json()["message"] == CLI_UNDER_WAY
    assert not (console_rig.data / ABORT).exists() and no_ollama == []


def test_free_gpu_with_no_cli_run_unloads_as_before(console_rig, no_ollama):
    console_rig.mind_stopped()
    cli_run(console_rig.data)  # a dead CLI run's active.json: its lock is free
    r = console_rig.post("/api/gpu", {"action": "pause"})
    assert r.status == 200 and no_ollama == ["pause"]
    assert not (console_rig.data / ABORT).exists()


def test_free_gpu_with_the_mind_running_still_goes_to_the_mind(console_rig, fake_link, no_ollama):
    fake_link.reply = lambda op, args: {"ok": True, "paused": True, "since": 1000, "loaded": [], "holders": [],
                                        "refusal": None}
    cli_run(console_rig.data)
    r = console_rig.post("/api/gpu", {"action": "pause"})
    assert r.status == 200 and fake_link.calls[-1][1:] == ("gpu", {"action": "pause"})
    assert not (console_rig.data / ABORT).exists() and no_ollama == []


def test_an_unreadable_cli_lock_is_answered_in_words_and_asks_nothing(console_rig, no_ollama, monkeypatch):
    console_rig.mind_stopped()                                                         # G7 fix round 1, item 4
    cli_run(console_rig.data)                                       # a CLI-mode active.json, its lock unknown
    monkeypatch.setattr(gpurunview, "cli_held", lambda data: None)
    r = console_rig.post("/api/gpu", {"action": "pause"})
    assert r.status == 409 and r.json()["message"] == gpurunview.CLI_UNKNOWN and r.json()["ok"] is False
    r = console_rig.post("/api/gpurun", {"action": "abort"})
    assert r.status == 409 and r.json() == {"ok": False, "error": "mind_stopped",
                                            "message": gpurunview.CLI_UNKNOWN_ABORT}
    assert not (console_rig.data / ABORT).exists() and no_ollama == []   # nothing asked, nothing unloaded


def test_the_cli_lock_probe_never_takes_the_lock_on_windows(tmp_path, monkeypatch):
    data = tmp_path / "data"
    (data / "gputrain").mkdir(parents=True)
    assert gpurunview.cli_held(data) is False  # no lock file: no CLI go ever ran here
    (data / CLI_LOCK).touch()
    if os.name == "nt":
        def taken(self):
            raise AssertionError("the probe took the CLI lock")
        monkeypatch.setattr(InstanceLock, "acquire", taken)
    assert gpurunview.cli_held(data) is False
    monkeypatch.undo()
    lock = InstanceLock(data / CLI_LOCK).acquire()
    try:
        assert gpurunview.cli_held(data) is True
    finally:
        lock.release()
