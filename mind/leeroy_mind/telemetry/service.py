"""The owner movement tap in the running mind (README.md): arm it on a hello that lists it, keep each
owner_move batch in move.db. Logs carry counts and codes only, never a position or a value."""
import asyncio
import logging
import re
import uuid

from leeroy_mind.logs import log
from leeroy_mind.protocol import Hello

from . import movedb
from .config import load_telemetry_config
from .protocol import FEATURE, TYPE, OwnerMove, OwnerMoveArm, problem, register

SUMMARY_S = 600   # owner_move_stored: what was kept in the last ten minutes


def _code(error) -> str:
    """Native's refusal as a [a-z_]+ code: a field the arm parser refused is arm_bad_field (native
    says "bad field: on"), any other words joined by underscores, "other" when none are left."""
    text = str(error or "")
    if text.startswith("bad field:"):
        return "arm_bad_field"
    code = re.sub(r"[^a-z]+", "_", text.lower()).strip("_")[:64].strip("_")
    return code or "other"


class OwnerMoveTap:
    def __init__(self, app):
        self.app = app
        self.path = movedb.path_for(app.data_dir)
        self.conn = None
        self.connected = self.supported = self.failing = self.unsupported_told = False
        self.due = asyncio.Event()
        self.last_seq: tuple[int, int] | None = None   # (guid, seq) of the last batch
        self.invalid_told: set[str] = set()
        self.next_summary: float | None = None
        self.counts = dict.fromkeys(("batches", "samples", "dropped", "gaps", "invalid", "failed"), 0)

    async def connection(self, connected: bool) -> None:
        self.connected = connected
        if not connected:
            self.supported = False   # native drops the arm with the connection
            self.due.clear()

    async def on_event(self, ev) -> None:
        if isinstance(ev, Hello):
            self.supported = FEATURE in ev.features
            if self.supported:
                self.due.set()
            elif not self.unsupported_told:
                self.unsupported_told = True
                log("owner_move_native_unsupported")
        elif isinstance(ev, OwnerMove):
            self.keep(ev)

    async def run(self) -> None:
        while True:
            await self.due.wait()
            self.due.clear()
            await self.arm()

    async def arm(self) -> None:
        if not (self.connected and self.supported) or self.app.stopping:
            return
        try:
            ack = await self.app.bridge.send(OwnerMoveArm(uuid.uuid4().hex, True), preserve_id=True)
        except Exception as exc:
            log("owner_move_arm_failed", level=logging.WARNING, error=type(exc).__name__)  # the next hello arms it
            return
        if ack.ok:
            log("owner_move_armed")
        else:
            log("owner_move_refused", level=logging.WARNING, code=_code(ack.error))

    def keep(self, ev: OwnerMove) -> None:
        if (code := problem(ev)) is not None:
            self.counts["invalid"] += 1
            if code not in self.invalid_told:
                self.invalid_told.add(code)
                log("owner_move_batch_invalid", level=logging.WARNING, code=code)
            return
        if self.last_seq is not None and self.last_seq[0] == ev.guid and ev.seq > self.last_seq[1] + 1:
            self.counts["gaps"] += ev.seq - self.last_seq[1] - 1   # lower: a restarted worldserver
        self.last_seq = (ev.guid, ev.seq)
        try:
            if self.conn is None:
                self.conn = movedb.open_db(self.path)
            kept = movedb.insert(self.conn, ev, received_ms=int(self.app.clock.now() * 1000))
        except Exception as exc:
            self.counts["failed"] += 1
            if not self.failing:
                self.failing = True
                log("owner_move_db_failed", level=logging.WARNING, code=type(exc).__name__)
            self.close_db()
            return
        self.failing = False
        self.counts["batches"] += 1
        self.counts["samples"] += kept
        self.counts["dropped"] += ev.dropped
        now = self.app.clock.now()
        if self.next_summary is None or now >= self.next_summary:
            self.next_summary = now + SUMMARY_S
            log("owner_move_stored", **self.counts)
            self.counts = dict.fromkeys(self.counts, 0)

    def close_db(self) -> None:
        conn, self.conn = self.conn, None
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    async def close(self) -> None:
        self.close_db()


def attach(app):
    """[telemetry] owner_move: off attaches nothing (no handler, no command, no move.db)."""
    if not load_telemetry_config(app.data_dir / "mind.toml").owner_move:
        return None
    register()
    tap = OwnerMoveTap(app)
    app.skip_event_rows.add(TYPE)   # its batches go to move.db, never mind.db's game_event
    for name in ("hello", TYPE):
        app.register_event_handler(name, tap.on_event)
    app.register_connection_hook(tap.connection)
    app.register_background(tap.run)
    app.register_shutdown_drain(tap.close)
    return tap
