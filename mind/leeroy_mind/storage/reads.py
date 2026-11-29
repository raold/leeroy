"""Async reads use a worker-owned connection, never the loop's Store connection."""
import asyncio
from contextlib import closing
from pathlib import Path
import sqlite3
import threading
import sqlite_vec

from .store import Store


async def read(store, reader, *args, **kwargs):
    """Run a read-only Store callback in a thread and close its snapshot there.

    Callers pass values, not live caches or callbacks bound to the writer. Writes
    stay in their existing loop-owned units, with their existing revalidation.
    Cancellation interrupts outstanding SQL; it cannot leave a writer running.
    """
    if store.in_unit:
        raise RuntimeError("async_read_inside_unit")
    store.conn.commit()
    path = next(row[2] for row in store.conn.execute("PRAGMA database_list") if row[1] == "main")
    if not path:
        raise ValueError("async_read_requires_file_database")
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    cancelled = threading.Event()
    clock = store.clock

    def work():
        with closing(sqlite3.connect(uri, uri=True, timeout=0.25, autocommit=False)) as conn:
            conn.row_factory = sqlite3.Row
            conn.enable_load_extension(True)
            try:
                sqlite_vec.load(conn)
            finally:
                conn.enable_load_extension(False)
            conn.execute("PRAGMA query_only=ON")
            conn.set_progress_handler(lambda: int(cancelled.is_set()), 1000)
            if cancelled.is_set():
                return None
            worker = Store(conn, clock=clock)
            with worker.transaction():
                return reader(worker, *args, **kwargs)

    try:
        return await asyncio.to_thread(work)
    finally:
        cancelled.set()
