"""Async reads use a worker-owned connection, never the loop's Store connection."""
import asyncio
from contextlib import closing
import logging
from pathlib import Path
import sqlite3
import threading
import sqlite_vec

from leeroy_mind.logs import log
from .db import error_code
from .store import Store

BUSY_MS = 5000  # as the mind's own connection and server/runtime.py's worker reads wait
# Another connection's lock: asked once more. Never `interrupted`, which is this read's cancel.
RETRY_CODES = frozenset({"busy", "busy_snapshot", "locked"})
RETRY_WAIT_S = 0.25
# A cancel can land while a statement is still being prepared, where SQLite drops an
# interrupt; this handler then ends it within about 10 ms. Every callback takes the GIL: at
# 1000 steps a 21 ms query took 23 s while another thread ran Python, at this many 92 ms.
CANCEL_CHECK_STEPS = 1_000_000


class _Connection(sqlite3.Connection):
    """A read's own connection. A cancel interrupts the statement in flight and refuses every
    later one, so a reader running many short statements also ends at its next."""
    cancelled: threading.Event | None = None

    def execute(self, *args, **kwargs):
        if self.cancelled is not None and self.cancelled.is_set():
            raise sqlite3.OperationalError("interrupted")
        return super().execute(*args, **kwargs)


async def read(store, reader, *args, **kwargs):
    """Run a read-only Store callback in a thread and close its snapshot there.

    Callers pass values, not live caches or callbacks bound to the writer. Writes
    stay in their existing loop-owned units, with their existing revalidation.
    Cancellation interrupts outstanding SQL; it cannot leave a writer running.
    A read that meets another connection's lock (`busy`, `locked`) runs once more.
    """
    if store.in_unit:
        raise RuntimeError("async_read_inside_unit")
    store.conn.commit()
    path = next(row[2] for row in store.conn.execute("PRAGMA database_list") if row[1] == "main")
    if not path:
        raise ValueError("async_read_requires_file_database")
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    for attempt in (1, 2):
        try:
            return await _read_once(uri, store.clock, reader, args, kwargs)
        except sqlite3.Error as error:
            code = error_code(error)
            if code not in RETRY_CODES:
                raise
            if attempt == 2:
                log("storage_read_failed", level=logging.WARNING, code=code, attempts=attempt)
                raise
            log("storage_read_retry", code=code)
        await asyncio.sleep(RETRY_WAIT_S)


async def _read_once(uri, clock, reader, args, kwargs):
    cancelled, lock, running = threading.Event(), threading.Lock(), []

    def work():
        with closing(sqlite3.connect(uri, uri=True, timeout=BUSY_MS / 1000, autocommit=False,
                                     factory=_Connection)) as conn:
            conn.cancelled = cancelled
            with lock:
                if cancelled.is_set():
                    return None
                running.append(conn)
            try:
                conn.row_factory = sqlite3.Row
                conn.enable_load_extension(True)
                try:
                    sqlite_vec.load(conn)
                finally:
                    conn.enable_load_extension(False)
                conn.execute(f"PRAGMA busy_timeout={BUSY_MS}")
                conn.execute("PRAGMA query_only=ON")
                conn.set_progress_handler(cancelled.is_set, CANCEL_CHECK_STEPS)
                worker = Store(conn, clock=clock)
                with worker.transaction():
                    return reader(worker, *args, **kwargs)
            finally:
                with lock:  # never interrupted once closed
                    running.clear()

    try:
        return await asyncio.to_thread(work)
    finally:
        with lock:  # Connection.interrupt may be called from another thread
            cancelled.set()
            for conn in running:
                conn.interrupt()
