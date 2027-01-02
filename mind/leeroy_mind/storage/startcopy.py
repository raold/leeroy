"""The copy of mind.db that every start makes, snapshots/mind-start-<stamp>.db, beside the app.

The copy takes 10 to 40 s (the database is several GB) and is the database as it was before this
start: its read transaction is open before the app is built, and nothing written after that gets
into it. So the app can connect and answer while it is made. Two starts wait for the whole copy
first: one with a migration pending, which must not begin without its way back (a failed copy then
fails the start), and one on a database that is not in WAL mode, which needs it to itself to
switch.

A failed copy beside the app is logged as an ERROR and kept in meta (META), where the health check
and the doctor show it until a later start makes a whole one. A stop ends the copy: none is made,
and the last result stays. The caller holds the instance lock throughout."""
import asyncio
import json
import logging
import re
import sqlite3
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path

from ..logs import log
from .db import error_code, latest_version, snapshot_off_loop

LABEL = "start"
META = "start_copy"  # {"at": unix seconds, "code": why it failed, or null for a whole copy}
OWN_LABELS = (LABEL, "night")  # made by the running mind alone, under its instance lock
_OWN = rf"(?:{'|'.join(OWN_LABELS)})(?:-\d+)?"  # with a number: a second copy in the same second
_LEFT = re.compile(rf"mind-{_OWN}-\d{{8}}-\d{{6}}\.db\.partial(?:-journal)?")
NOTE_AGAIN_S = 60.0  # between two tries to write the result


def own_label(label: str) -> bool:
    """Would a copy with this label read as one of the running mind's own, here or for its prune?"""
    return re.fullmatch(_OWN, label) is not None


class StartCopy:
    """`async with StartCopy(root) as copy:` around the app's whole life. Entering it returns once
    the app may be built; attach(app) then makes the app's own stop end the copy."""

    def __init__(self, root: Path):
        self.root = root
        self._task: asyncio.Task | None = None  # the copy, then also the note of its result
        self._error: Exception | None = None

    async def __aenter__(self) -> "StartCopy":
        db = self.root / "mind.db"
        if db.exists():
            clear_left_overs(self.root / "snapshots")
            try:
                await self._begin(db)
            except BaseException:
                await self.close()
                raise
        return self

    async def __aexit__(self, *_) -> None:
        await self.close()

    async def _begin(self, db: Path) -> None:
        loop = asyncio.get_running_loop()
        begun = loop.create_future()

        def reading(*_) -> None:
            if not begun.done():
                begun.set_result(None)
        with closing(sqlite3.connect(db)) as conn:
            conn.row_factory = sqlite3.Row
            beside = (conn.execute("PRAGMA user_version").fetchone()[0] >= latest_version()
                      and conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal")
            self._task = loop.create_task(
                self._copy(conn, lambda: loop.call_soon_threadsafe(reading)), name="mind-start-copy")
            self._task.add_done_callback(reading)  # it failed before it read anything
            await begun
        if not beside and await self._task is not None:
            raise self._error

    async def _copy(self, conn: sqlite3.Connection, begun) -> str | None:
        """Make the copy: None, or the code of what failed."""
        try:
            await snapshot_off_loop(conn, self.root / "snapshots", LABEL, begun=begun)
        except Exception as e:
            self._error = e
            log("start_copy_failed", level=logging.ERROR, code=error_code(e))
            return error_code(e)
        return None

    def attach(self, app) -> None:
        if self._task is not None:
            self._task = asyncio.get_running_loop().create_task(
                self._note(self._task, app.store), name="mind-start-copy-result")
            app.register_shutdown_drain(self.close)  # before its checkpoints, which wait for a reader

    @staticmethod
    async def _note(copy: asyncio.Task, store) -> None:
        """Keep the copy's result, however long that takes: until then the last start's is shown."""
        code = await copy
        value, said = json.dumps({"at": time.time(), "code": code}), False
        while True:
            try:
                store.set_meta(META, value)
                return
            except sqlite3.Error as e:
                if not said:
                    log("start_copy_not_noted", level=logging.WARNING, code=error_code(e))
                said = True
            await asyncio.sleep(NOTE_AGAIN_S)

    async def close(self) -> None:
        """End the copy if it still runs; it no longer reads mind.db afterwards."""
        if self._task is not None and not self._task.done():
            self._task.cancel()
            await asyncio.wait({self._task})


def clear_left_overs(folder: Path) -> None:
    """Delete what a killed copy left half written, by exact name and only of own_label()s: under
    the instance lock no such copy can be in the making (`db snapshot` refuses these labels).
    What can't be listed, looked at or deleted stays, and stops neither the start nor its copy."""
    try:
        found = sorted(folder.iterdir()) if folder.is_dir() else []
    except OSError as e:
        log("snapshot_partial_kept", level=logging.WARNING, error=type(e).__name__)
        return
    for p in found:
        if not _LEFT.fullmatch(p.name):
            continue
        size = None
        try:
            if p.is_symlink() or not p.is_file():
                continue
            size = p.stat().st_size
            p.unlink()
        except OSError as e:
            log("snapshot_partial_kept", level=logging.WARNING, file=p.name, bytes=size,
                error=type(e).__name__)
        else:
            log("snapshot_partial_cleared", file=p.name, bytes=size)


def result(conn: sqlite3.Connection) -> tuple[bool | None, str]:
    """The newest finished start copy, for health and doctor: (made, its line); None when nothing
    is recorded yet or the record cannot be read."""
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (META,)).fetchone()
    if row is None:
        return None, "start copy: none recorded yet"
    try:
        kept = json.loads(row[0])
        when, code = f"{datetime.fromtimestamp(kept['at']):%Y-%m-%d %H:%M}", kept["code"]
    except (TypeError, ValueError, KeyError, OSError, OverflowError, RecursionError):
        return None, "start copy: its record cannot be read"
    if code is None:
        return True, f"start copy: made {when}"
    code = code if isinstance(code, str) and re.fullmatch(r"\w{1,40}", code) else "?"
    return False, (f"start copy: failed ({code}) at the start of {when}; snapshots holds no copy of "
                   "mind.db from before it")
