"""The copy of mind.db a start makes (storage/startcopy.py): the app runs beside it unless a migration waits for it, a
stop ends it, a failure is logged and shown, and what a killed copy left is cleared. The whole service runs with fakes
only: a scratch database, a FakeBridge and a FakeLLM."""
import asyncio
import json
import logging
import shutil
import sqlite3
import threading
from contextlib import asynccontextmanager, closing
from pathlib import Path

import pytest

import leeroy_mind.__main__ as cli
import leeroy_mind.app as app_module
import leeroy_mind.storage.db as db_module
from conftest import run
from leeroy_mind import health
from leeroy_mind.storage import startcopy
from leeroy_mind.storage.db import latest_version, snapshot_off_loop
from leeroy_mind.storage.store import Store
from leeroy_mind.testing.fake_bridge import FakeBridge
from leeroy_mind.testing.fake_clock import FakeClock
from leeroy_mind.testing.fake_llm import FakeLLM
from nightly.conftest import HeldCopy
from shipped_off import off
from test_app import CAST, START, hello, seed_db, toml

FULL = OSError(28, "No space left on device")


@pytest.fixture
def data(tmp_path):
    seed_db(tmp_path / "mind.db", FakeClock(START))
    return tmp_path


def sql(path: Path, *statements: str) -> list:
    with closing(sqlite3.connect(path, autocommit=True)) as conn:
        return [conn.execute(s).fetchall() for s in statements][-1]


def copies(data: Path) -> list[str]:
    folder = data / "snapshots"
    return sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []


def last_copy(data: Path):
    rows = sql(data / "mind.db", "SELECT value FROM meta WHERE key = 'start_copy'")
    return json.loads(rows[0][0]) if rows else None


async def until(cond, seconds: float = 5.0) -> None:
    async with asyncio.timeout(seconds):
        while not cond():
            await asyncio.sleep(0.01)


@asynccontextmanager
async def service(data: Path, before=lambda: None):
    """serve() on the scratch data dir: (its task, the apps it built). `before` runs just before the app is built."""
    bridge = FakeBridge([hello(0), CAST])
    (data / "mind.toml").write_text(off(toml(await bridge.start())), encoding="utf-8")

    def make_llm(cfg):
        before()
        return FakeLLM()
    apps = []
    task = asyncio.create_task(cli.serve(data, make_llm=make_llm, ready=apps.append))
    try:
        yield task, apps
    finally:
        if apps:
            await apps[0].stop()
        else:
            task.cancel()
        await asyncio.wait({task}, timeout=10)
        await bridge.stop()


def add_migration(monkeypatch, tmp_path) -> int:
    """This code has one migration more than the database: its number."""
    number, folder = latest_version() + 1, tmp_path / "migrations"
    shutil.copytree(db_module.MIGRATIONS_DIR, folder)
    (folder / f"{number:04d}_start_copy_test.sql").write_text("CREATE TABLE later (x);\n", encoding="utf-8")
    monkeypatch.setattr(db_module, "MIGRATIONS_DIR", folder)
    return number


def note_opening(monkeypatch, order: list) -> None:
    real = app_module.open_db
    monkeypatch.setattr(app_module, "open_db", lambda path: (order.append("opened"), real(path))[1])


# -- beside the app, or before it ----------------------------------------------------------------

def test_the_app_runs_beside_the_copy_which_is_the_database_before_the_start(data, monkeypatch):
    copy = HeldCopy(monkeypatch)
    note_opening(monkeypatch, copy.order)

    async def go():
        async with service(data, lambda: sql(data / "mind.db", "INSERT INTO meta VALUES ('first write', '1')")) as (_, apps):
            await until(lambda: apps and apps[0].world.online)  # connected, and the copy is still held
            assert copy.order == ["opened"]
            copy.go.set()
            await until(lambda: last_copy(data))
    run(go())
    (name,) = copies(data)
    assert name.startswith("mind-start-") and name.endswith(".db")
    assert sql(data / "snapshots" / name, "SELECT 1 FROM meta WHERE key = 'first write'") == []
    assert sql(data / "mind.db", "SELECT 1 FROM meta WHERE key = 'first write'") == [(1,)]
    assert last_copy(data)["code"] is None


def test_the_copy_lacks_what_is_written_once_it_says_that_it_has_begun(data):
    """The app may write from that moment on, so it must not come before the copy's first read."""
    def begun():
        sql(data / "mind.db", "INSERT INTO meta VALUES ('first write', '1')")
    with closing(sqlite3.connect(data / "mind.db")) as conn:
        conn.row_factory = sqlite3.Row
        path = run(snapshot_off_loop(conn, data / "snapshots", "start", begun=begun))
    assert sql(path, "SELECT 1 FROM meta WHERE key = 'first write'") == []
    assert sql(data / "mind.db", "SELECT 1 FROM meta WHERE key = 'first write'") == [(1,)]


@pytest.mark.parametrize("why", ["migration", "not in WAL mode"])
def test_the_copy_is_whole_before_a_start_that_must_wait_for_it(data, tmp_path, monkeypatch, why):
    """A migration needs its way back first; and the switch to WAL needs the database to itself."""
    had = latest_version()
    if why == "migration":
        add_migration(monkeypatch, tmp_path)
    else:
        sql(data / "mind.db", "PRAGMA journal_mode = DELETE")
    copy = HeldCopy(monkeypatch)
    note_opening(monkeypatch, copy.order)

    async def go():
        async with service(data) as (_, apps):
            await copy.begun()
            await asyncio.sleep(0.1)
            assert copy.order == [] and not apps
            copy.go.set()
            await until(lambda: apps and apps[0].running)
    run(go())
    assert copy.order[:2] == ["copy over", "opened"]
    (name,) = copies(data)
    assert sql(data / "snapshots" / name, "PRAGMA user_version") == [(had,)]
    assert sql(data / "mind.db", "PRAGMA user_version") == [(latest_version(),)]


# -- a failed copy -------------------------------------------------------------------------------

@pytest.mark.parametrize("when", ["before it reads", "in its steps"])
def test_a_failed_copy_is_logged_and_shown_and_the_mind_runs(data, monkeypatch, caplog, when):
    if when == "before it reads":
        (data / "snapshots").write_bytes(b"")  # no folder to copy to
    else:
        HeldCopy(monkeypatch, error=FULL).go.set()
    code = "FileExistsError" if when == "before it reads" else "OSError"

    async def go():
        async with service(data) as (task, apps):
            await until(lambda: apps and apps[0].world.online and last_copy(data))
            assert not task.done()
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        run(go())
    (line,) = [r for r in caplog.records if r.getMessage().startswith("start_copy_failed")]
    assert line.levelno == logging.ERROR and line.getMessage() == f"start_copy_failed: code={code}"
    assert copies(data) == [] and last_copy(data)["code"] == code


@pytest.mark.parametrize("error", [FULL, None])
def test_a_result_that_cannot_be_written_is_tried_again_until_it_is(data, monkeypatch, caplog, error):
    """Health would go on showing the start before: "made" over a failed copy, or a failure over a whole one."""
    before = {"at": START.timestamp(), "code": "OSError" if error is None else None}
    sql(data / "mind.db", f"INSERT INTO meta VALUES ('start_copy', '{json.dumps(before)}')")
    HeldCopy(monkeypatch, error=error).go.set()
    monkeypatch.setattr(startcopy, "NOTE_AGAIN_S", 0.01)
    real, tries = Store.set_meta, []

    def set_meta(self, key, value):
        if key == "start_copy":
            tries.append(value)
            if len(tries) < 4:
                raise sqlite3.OperationalError("database or disk is full")
        return real(self, key, value)
    monkeypatch.setattr(Store, "set_meta", set_meta)

    async def go():
        async with service(data):
            await until(lambda: last_copy(data) != before)
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        run(go())
    assert last_copy(data)["code"] == (None if error is None else "OSError")
    assert len(tries) == 4 and len(set(tries)) == 1  # the time of the copy, not of the try that went through
    assert caplog.text.count("start_copy_not_noted") == 1


def test_a_failed_copy_stops_a_start_with_a_migration_pending(data, tmp_path, monkeypatch, caplog):
    had = latest_version()
    add_migration(monkeypatch, tmp_path)
    copy = HeldCopy(monkeypatch, error=FULL)
    copy.go.set()
    note_opening(monkeypatch, copy.order)

    async def go():
        async with service(data) as (task, apps):
            with pytest.raises(OSError):
                await asyncio.wait_for(asyncio.shield(task), 5)
            assert not apps
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        run(go())
    assert copy.order == ["copy over"] and "start_copy_failed: code=OSError" in caplog.text
    assert sql(data / "mind.db", "PRAGMA user_version") == [(had,)] and copies(data) == []


def readonly(data: Path, function, *args):
    with closing(sqlite3.connect((data / "mind.db").as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        return function(conn, *args)


def test_health_and_doctor_show_a_failed_copy_until_one_is_whole(data):
    def last(code):
        sql(data / "mind.db", "INSERT OR REPLACE INTO meta VALUES ('start_copy', '%s')" % (
            json.dumps({"at": START.timestamp(), "code": code})))
    assert readonly(data, health._start_copy).as_dict() == {
        "name": "start-copy", "status": "ok", "text": "start copy: none recorded yet"}
    last("full")
    check = readonly(data, health._start_copy)
    assert check.status == "fail" and "failed (full)" in check.text and "snapshots" in check.text
    doctor = [line for line in cli._doctor_db(data, latest_version()) if "start copy" in line[1]]
    assert doctor == [(False, check.text)]
    last(None)
    check = readonly(data, health._start_copy)
    assert check.status == "ok" and check.text.startswith("start copy: made ")
    assert not [line for line in cli._doctor_db(data, latest_version()) if "start copy" in line[1]]
    sql(data / "mind.db", "INSERT OR REPLACE INTO meta VALUES ('start_copy', 'not json')")
    assert readonly(data, health._start_copy).status == "note"


# -- the stop ------------------------------------------------------------------------------------

def test_a_stop_ends_the_copy_before_the_checkpoints_and_is_no_failure(data, monkeypatch, caplog):
    copy = HeldCopy(monkeypatch)
    for module in (app_module, db_module):  # the shutdown's own, then the store's as it closes
        monkeypatch.setattr(module, "checkpoint", lambda conn, real=module.checkpoint: (
            copy.order.append("checkpoint"), real(conn)))

    async def go():
        async with service(data) as (task, apps):
            await until(lambda: apps and apps[0].running)
            asyncio.get_running_loop().call_later(0.1, copy.go.set)
            await apps[0].stop()
            assert await asyncio.wait_for(task, 5) == 0
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        run(go())
    assert copy.order == ["copy over", "checkpoint", "checkpoint"]
    assert copies(data) == [] and last_copy(data) is None and "start_copy_failed" not in caplog.text


@pytest.mark.parametrize("when", ["the copy is waited for", "the app cannot be built"])
def test_a_start_that_ends_early_takes_its_copy_with_it(data, tmp_path, monkeypatch, when):
    waits = when == "the copy is waited for"
    if waits:
        add_migration(monkeypatch, tmp_path)
    else:
        sql(data / "mind.db", f"PRAGMA user_version = {latest_version() + 1}")  # a newer build's
    copy = HeldCopy(monkeypatch)

    async def go():
        async with service(data) as (task, apps):
            await copy.begun()
            asyncio.get_running_loop().call_later(0.1, copy.go.set)
            if waits:
                task.cancel()  # Ctrl+C
            with pytest.raises(asyncio.CancelledError if waits else RuntimeError):
                await asyncio.wait_for(asyncio.shield(task), 5)
            assert copy.order == ["copy over"] and not apps
    run(go())
    assert copies(data) == []


def test_a_start_stopped_before_its_copy_reads_waits_for_the_copy_too(data, monkeypatch):
    real, begun, go_on, order = db_module._copy, threading.Event(), threading.Event(), []

    def late(*a):
        begun.set()
        go_on.wait(3)
        try:
            return real(*a)
        finally:
            order.append("copy over")
    monkeypatch.setattr(db_module, "_copy", late)

    async def go():
        async with service(data) as (task, apps):
            await until(begun.is_set)
            asyncio.get_running_loop().call_later(0.1, go_on.set)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await asyncio.wait_for(asyncio.shield(task), 5)
            assert order == ["copy over"] and not apps
    run(go())
    assert copies(data) == []


def test_a_mind_toml_that_cannot_be_read_makes_no_copy(data):
    (data / "mind.toml").write_text("not toml =", encoding="utf-8")
    assert run(cli.serve(data, make_llm=lambda cfg: FakeLLM())) == 1
    assert copies(data) == []


# -- what a killed copy left ---------------------------------------------------------------------

OURS = ("mind-start-20261231-144140.db.partial", "mind-start-20261231-144140.db.partial-journal",
        "mind-start-2-20261231-144140.db.partial", "mind-night-20261221-030053.db.partial")
OTHERS = ("mind-start-20261230-131933.db", "mind-pre-release-20261231-144140.db.partial",
          "mind-start-20261231-144140.db.partial.bak", "mind-start-copy-20261231-144140.db.partial",
          "pre-release-20261231-194039-255303.db.partial", "mind-start-20261231.db.partial", "owner.partial")


def test_a_start_clears_what_its_own_killed_copies_left_and_nothing_else(data, caplog):
    folder = data / "snapshots"
    folder.mkdir()
    for n, name in enumerate(OURS + OTHERS, 1):
        (folder / name).write_bytes(b"x" * n)
    (folder / "mind-start-20261229-101010.db.partial").mkdir()  # not a file: not one of ours

    async def go():
        async with service(data):
            await until(lambda: last_copy(data))
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        run(go())
    left = [n for n in copies(data) if n in OURS + OTHERS or n.startswith("mind-start-20261229")]
    assert left == sorted([*OTHERS, "mind-start-20261229-101010.db.partial"])
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("snapshot_partial_")]
    assert sorted(lines) == sorted(f"snapshot_partial_cleared: file={name} bytes={n}" for n, name in enumerate(OURS, 1))


def test_a_left_over_that_cannot_go_is_named_and_the_start_goes_on(data, monkeypatch, caplog):
    folder = data / "snapshots"
    folder.mkdir()
    (folder / OURS[0]).write_bytes(b"xyz")
    real = Path.unlink

    def unlink(self, *a, **kw):
        if self.name == OURS[0]:
            raise PermissionError(13, "in use")
        return real(self, *a, **kw)
    monkeypatch.setattr(Path, "unlink", unlink)

    async def go():
        async with service(data) as (_, apps):
            await until(lambda: apps and apps[0].running and last_copy(data))
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        run(go())
    assert (folder / OURS[0]).exists()
    assert f"snapshot_partial_kept: file={OURS[0]} bytes=3 error=PermissionError" in caplog.text


def test_a_snapshots_folder_that_cannot_be_listed_does_not_stop_the_start(data, monkeypatch, caplog):
    """Only old left-overs stay then: the copy is still made, and says by itself when it can't be."""
    folder = data / "snapshots"
    folder.mkdir()
    (folder / OURS[0]).write_bytes(b"xyz")
    real, asked = Path.iterdir, []

    def iterdir(self):
        if self == folder and not asked:
            asked.append(self)
            raise PermissionError(13, "no right to list it", str(folder))
        return real(self)
    monkeypatch.setattr(Path, "iterdir", iterdir)

    async def go():
        async with service(data) as (_, apps):
            await until(lambda: apps and apps[0].running and last_copy(data))
    with caplog.at_level(logging.INFO, logger="leeroy_mind"):
        run(go())
    assert asked and last_copy(data)["code"] is None
    assert [n for n in copies(data) if n.endswith(".db")]
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("snapshot_partial_")]
    assert lines == ["snapshot_partial_kept: error=PermissionError"]


@pytest.mark.parametrize("look", ["is_symlink", "is_file", "stat"])
def test_a_left_over_that_cannot_be_looked_at_keeps_no_other_one(data, monkeypatch, caplog, look):
    folder = data / "snapshots"
    folder.mkdir()
    for name in OURS:
        (folder / name).write_bytes(b"xyz")
    real = getattr(Path, look)

    def fails(self, *a, **kw):
        if self.name == OURS[0]:
            raise OSError(5, "the disk can't read it")
        return real(self, *a, **kw)
    with monkeypatch.context() as patched, caplog.at_level(logging.INFO, logger="leeroy_mind"):
        patched.setattr(Path, look, fails)
        startcopy.clear_left_overs(folder)
    assert copies(data) == [OURS[0]]
    lines = [r.getMessage() for r in caplog.records]
    assert f"snapshot_partial_kept: file={OURS[0]} bytes=null error=OSError" in lines
    assert len([line for line in lines if line.startswith("snapshot_partial_cleared")]) == len(OURS) - 1


def test_a_left_over_that_vanishes_by_itself_does_not_stop_the_start(data, monkeypatch):
    folder = data / "snapshots"
    folder.mkdir()
    for name in OURS[:2]:
        (folder / name).write_bytes(b"xyz")
    real = Path.is_file

    def is_file(self, *a, **kw):
        found = real(self, *a, **kw)
        if self.name == OURS[0]:
            self.unlink(missing_ok=True)  # right after it was seen
        return found
    monkeypatch.setattr(Path, "is_file", is_file)

    async def go():
        async with service(data) as (_, apps):
            await until(lambda: apps and apps[0].running and last_copy(data))
    run(go())
    assert not [name for name in copies(data) if name in OURS]


@pytest.mark.parametrize("label", ["start", "night", "start-2", "night-20261224"])
def test_a_snapshot_by_hand_never_takes_a_label_whose_left_overs_are_cleared(data, capsys, label):
    """A start clears those without asking who writes them, and the prune of the mind's own counts them in: a number
    after the label is how a second copy in the same second is called."""
    assert cli.main(["db", "--data-dir", str(data), "snapshot", "--label", label]) == 1
    assert copies(data) == [] and "label" in capsys.readouterr().err
    assert cli.main(["db", "--data-dir", str(data), "snapshot", "--label", f"{label}-by-hand"]) == 0
    assert len(copies(data)) == 1
