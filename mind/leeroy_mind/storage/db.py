import asyncio
import importlib
import logging
import os
import re
import sqlite3
import threading
import time
from contextlib import closing, suppress
from datetime import datetime
from pathlib import Path
from typing import Callable

import sqlite_vec

from leeroy_mind.logs import log

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
_MIGRATION_RE = re.compile(r"^(\d{4})_.*\.sql$")
VEC_DIM = 512
_LABEL_BAD = re.compile(r"[^A-Za-z0-9_-]+")
# A migration's Python data step, keyed by the name after the file's NNNN_: "module:function",
# called with the connection after the file's script and before its user_version bump, in the
# same transaction. It must not commit.
DATA_STEPS = {"nightly": "leeroy_mind.memory.privacy:backfill_scopes",
              "romance_arc": "leeroy_mind.arc.ladder:map_stored_stages",
              "officer_scope": "leeroy_mind.memory.privacy:backfill_officer_scopes",
              "scope_evidence": "leeroy_mind.memory.scopes:backfill"}


SNAPSHOT_PAGES = 2000  # a step of the copy (8 MB, about 16 ms): how soon a stop ends it


class EmbeddingMismatch(RuntimeError):
    pass


class SnapshotStopped(RuntimeError):
    """The copy was told to stop: there is no snapshot."""


# SQLite's own error name to a code that is safe to log: never the message, which can quote a
# table, a column or a value.
_ERROR_CODES = (("SQLITE_INTERRUPT", "interrupted"), ("SQLITE_BUSY_SNAPSHOT", "busy_snapshot"),
                ("SQLITE_BUSY", "busy"), ("SQLITE_LOCKED", "locked"), ("SQLITE_READONLY", "readonly"),
                ("SQLITE_CANTOPEN", "cantopen"), ("SQLITE_IOERR", "io"), ("SQLITE_FULL", "full"),
                ("SQLITE_CORRUPT", "corrupt"), ("SQLITE_NOTADB", "corrupt"), ("SQLITE_SCHEMA", "schema"),
                ("SQLITE_PROTOCOL", "protocol"), ("SQLITE_NOMEM", "nomem"))
# A read or write that met another connection or its own time budget: the same work can succeed
# when asked again. Everything else is a fault a retry would only repeat.
TRANSIENT_CODES = frozenset({"interrupted", "busy", "busy_snapshot", "locked", "protocol"})


def error_code(error: BaseException) -> str:
    """A fixed code for what failed: SQLite's error class for a database error (`interrupted`,
    `busy`, `busy_snapshot`, `locked`, `readonly`, `io`, `full`, ..., else `other`), the exception's
    type name for anything else. Never the message."""
    if not isinstance(error, sqlite3.Error):
        return type(error).__name__
    name = getattr(error, "sqlite_errorname", None) or ""
    for prefix, code in _ERROR_CODES:
        if name.startswith(prefix):
            return code
    if not name:  # raised by the sqlite3 module itself, or by an older Python
        text = str(error)
        for needle, code in (("interrupted", "interrupted"), ("database is locked", "busy"),
                             ("is locked", "locked"), ("readonly", "readonly")):
            if needle in text:
                return code
    return "other"


def open_db(path: Path) -> sqlite3.Connection:
    """Open mind.db: WAL, FK on, sqlite-vec loaded, migrated. The connection has
    autocommit=False, so a transaction is always open; commit through Store.transaction()."""
    conn = sqlite3.connect(path, autocommit=True, timeout=5.0)
    try:
        conn.row_factory = sqlite3.Row
        # Pragmas such as journal_mode and foreign_keys are no-ops inside a transaction, so set
        # them while autocommit is still on.
        conn.enable_load_extension(True)
        sqlite_vec.load(conn)
        conn.enable_load_extension(False)
        if conn.execute("PRAGMA journal_mode=WAL").fetchone()[0].lower() != "wal":
            raise RuntimeError(f"could not enable WAL on {path}")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=5000")
        conn.autocommit = False
        migrate(conn)
    except BaseException:
        conn.close()
        raise
    return conn


def _migration_files() -> list[tuple[int, Path]]:
    found = []
    for p in MIGRATIONS_DIR.iterdir():
        m = _MIGRATION_RE.match(p.name)
        if m:
            found.append((int(m.group(1)), p))
    return sorted(found)


def latest_version() -> int:
    return max((v for v, _ in _migration_files()), default=0)


def migrate(conn: sqlite3.Connection) -> int:
    """Apply every migrations/NNNN_*.sql above PRAGMA user_version, each in its own transaction
    with its DATA_STEPS step, if it has one (DDL is transactional in SQLite, so a failing file
    or step leaves no partial schema). Idempotent.

    The numbering must run from 0001 to the latest without a hole, or nothing is migrated or
    opened. user_version keeps only the highest number applied, so a database can never say
    which lower one it skipped: a build missing NNNN (another branch's, not merged yet) would
    record the number past it, and every later build would take NNNN as applied and never
    run it. Refusing the hole itself, before the database is touched, means that such a
    version is never recorded; refusing only the step over it would still have let a build
    that never had NNNN open, and write to, a database already past it."""
    conn.commit()
    current = conn.execute("PRAGMA user_version").fetchone()[0]
    files = _migration_files()
    numbers = [v for v, _ in files]
    if len(numbers) != len(set(numbers)):
        raise RuntimeError(f"duplicate migration numbers in {MIGRATIONS_DIR}")
    missing = sorted(set(range(1, max(numbers, default=0) + 1)) - set(numbers))
    if missing:
        raise RuntimeError(
            f"migration numbering in {MIGRATIONS_DIR} skips "
            f"{', '.join(f'{n:04d}' for n in missing)}: a database migrated past it would never "
            "run it; refusing to migrate or open one")
    if current > latest_version():
        raise RuntimeError(
            f"mind.db is schema v{current}, newer than this code (v{latest_version()}); "
            "refusing to open it")
    for version, path in files:
        if version <= current:
            continue
        try:
            # executescript does not commit when autocommit=False, so the script, its data step
            # and the user_version bump commit together below.
            conn.executescript(path.read_text(encoding="utf-8"))
            step = DATA_STEPS.get(path.stem.split("_", 1)[1])
            if step is not None:
                module, func = step.split(":")
                getattr(importlib.import_module(module), func)(conn)
            conn.execute(f"PRAGMA user_version = {int(version)}")
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        current = version
    return current


def checkpoint(conn: sqlite3.Connection) -> None:
    """Fold the WAL into the main file and truncate it. Commits first: call it between units."""
    conn.commit()
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
    conn.commit()


def snapshot(conn: sqlite3.Connection, dir: Path, label: str, keep: int = 10,
             now: float | None = None) -> Path:
    """Copy the committed database to dir/mind-<label>-<YYYYmmdd-HHMMSS>.db (local time of
    `now`, unix seconds, default the wall clock), then prune that label's snapshots to the
    newest `keep`: each label keeps its own, so a night of `start` snapshots never rotates out
    a `pre-golive` one. Other files in dir are never touched. Only committed data is copied,
    so it is safe while a unit of work is open on `conn` or another writer is busy. A copy that
    fails leaves nothing behind and prunes nothing."""
    return _copy(_main_file(conn), dir, label, keep, now)


async def snapshot_off_loop(conn: sqlite3.Connection, dir: Path, label: str, keep: int = 10,
                            now: float | None = None, *, begun: Callable[[], None] | None = None) -> Path:
    """snapshot() in a thread, so the loop goes on meanwhile. `begun` is called there once the
    copy reads: nothing written later gets into it. A cancel ends the copy at its next
    step and is passed on once the thread is over: whoever cancelled may checkpoint or close the
    database next, and a checkpoint waits for a copy that still reads."""
    stop = threading.Event()
    # Not a task (as to_thread would need here): a closing loop cancels every task, and this one
    # would then count as done while its thread still copies.
    work = asyncio.get_running_loop().run_in_executor(
        None, _copy, _main_file(conn), dir, label, keep, now, stop, begun)
    try:
        await asyncio.wait({work})
    except asyncio.CancelledError:
        stop.set()
        while not work.done():
            with suppress(asyncio.CancelledError):  # told again: the first is passed on below
                await asyncio.wait({work})
        error = work.exception()
        if error is not None and not isinstance(error, SnapshotStopped):  # the caller only hears of the stop
            log("snapshot_failed_while_stopped", level=logging.WARNING, label=label, code=error_code(error))
        raise
    return work.result()


def _main_file(conn: sqlite3.Connection) -> Path:
    return Path(conn.execute("PRAGMA database_list").fetchone()["file"])


def _copy(main: Path, dir: Path, label: str, keep: int, now: float | None,
          stop: threading.Event | None = None, begun: Callable[[], None] | None = None) -> Path:
    began = last_step = time.monotonic()

    def step(status: int, *_) -> None:
        nonlocal last_step
        if stop is not None and stop.is_set():
            raise SnapshotStopped(label)
        if status != sqlite3.SQLITE_DONE:
            last_step = time.monotonic()  # the next one's beginning

    dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.fromtimestamp(time.time() if now is None else now).strftime("%Y%m%d-%H%M%S")
    label = _LABEL_BAD.sub("_", label) or "snap"
    dest = dir / f"mind-{label}-{stamp}.db"
    n = 1
    while dest.exists():  # same label in the same second: never overwrite the earlier snapshot
        n += 1
        dest = dir / f"mind-{label}-{n}-{stamp}.db"
    tmp = dir / f"{dest.name}.partial"
    # Back up through a separate read-only connection. Backing up the store's own deadlocks (the
    # backup retries on SQLITE_BUSY forever) when a unit of work has uncommitted writes on it.
    try:
        with (closing(sqlite3.connect(f"{main.as_uri()}?mode=ro", uri=True, timeout=5.0,
                                      autocommit=True)) as src,
              closing(sqlite3.connect(tmp)) as out):
            # One read transaction for all the steps. Without it a write between two of them
            # starts the copy over, and a steady writer would keep it from ever ending.
            src.execute("BEGIN")
            src.execute("SELECT count(*) FROM sqlite_master").fetchone()
            if begun is not None:
                begun()
            src.backup(out, pages=SNAPSHOT_PAGES, progress=step)
            ended = time.monotonic()
        os.replace(tmp, dest)
    except BaseException:
        for left in (tmp, Path(f"{tmp}-journal")):
            with suppress(OSError):  # never in the way of why it failed
                left.unlink(missing_ok=True)
        raise
    # The last step writes the whole copy out and cannot be stopped: a shutdown may wait for it.
    # Without the label, which can be what somebody typed in the console.
    log("snapshot_made", bytes=dest.stat().st_size, seconds=round(ended - began, 1),
        last_step=round(ended - last_step, 1))
    _prune(dir, keep, label)
    return dest


def _prune(dir: Path, keep: int, label: str) -> None:
    """Delete the label's own snapshots (a same-second twin is mind-<label>-<n>-<stamp>.db) beyond
    the newest `keep`. One that cannot go, such as one open in another program, is logged and
    left to the next prune: the new snapshot is whole either way."""
    own = re.compile(rf"^mind-{re.escape(label)}(?:-\d+)?-(\d{{8}}-\d{{6}})\.db$")
    snaps = []
    for p in dir.glob(f"mind-{label}-*.db"):
        m = own.match(p.name)
        if m:
            snaps.append((m.group(1), p.name, p))
    snaps.sort()
    for _, _, p in snaps[:max(0, len(snaps) - keep)]:
        try:
            p.unlink(missing_ok=True)
        except OSError as e:
            log("snapshot_not_pruned", level=logging.WARNING, code=error_code(e))
            continue
        # what a later reader of the snapshot left beside it goes with it
        for suffix in ("-wal", "-shm", "-journal"):
            try:
                Path(str(p) + suffix).unlink(missing_ok=True)
            except OSError:
                pass


def check_embedding_meta(store, model: str, dim: int) -> None:
    """Record the embedding model and dimension on first use; raise EmbeddingMismatch if a
    later call differs (the stored vectors would be meaningless) or dim is not the 512 the
    memory_vec table is built for."""
    if dim != VEC_DIM:
        raise EmbeddingMismatch(f"memory_vec is {VEC_DIM}-dimensional, configured {model} is {dim}d")
    with store.transaction():
        have_model = store.get_meta("embed_model")
        have_dim = store.get_meta("embed_dim")
        if have_model is None and have_dim is None:
            store.set_meta("embed_model", model)
            store.set_meta("embed_dim", str(dim))
            return
        if have_model != model or have_dim != str(dim):
            raise EmbeddingMismatch(
                f"mind.db was built with {have_model} ({have_dim}d), configured {model} ({dim}d)")
