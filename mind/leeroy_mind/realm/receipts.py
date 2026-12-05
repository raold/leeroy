"""Native receipts the Realm's ledgers could not take yet, kept in arrival order and applied again.

The bridge delivers an ack, a send error or a job terminal once. Each ledger (the action journal,
the direct ledger, announcements, the kick guard) writes it in one unit that takes the write lock
before it reads. When another connection keeps that lock past busy_timeout
(storage.db.TRANSIENT_CODES), the unit rolls back whole and the Realm keeps the receipt here
instead of losing it. Every receipt after it waits behind it, so each command's receipts keep
their order (an ack ahead of its job). A receipt is applied again exactly as it was received, at
its arrival time; the ledgers' reducers take the same evidence twice without change.
"""
from collections import deque
from dataclasses import dataclass
import logging
import re
import sqlite3
import time

from leeroy_mind.storage.db import TRANSIENT_CODES, error_code

log = logging.getLogger(__name__)
CAP = 512  # receipts that may wait; past it one is lost (logged)
RETRY_S = 1.0  # between tries while the lock stays busy
PROBE_S = 0.05  # one try waits this long for the lock, so the event loop is never held long
BUDGET_S = 0.1  # replay work per turn; what is left goes on at the next turn
_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")


@dataclass(slots=True)
class _Held:
    ident: str
    kind: str
    apply: object  # (at) -> result: the receipt through the ledgers, as when it arrived
    at: float
    tries: int = 1


class ReceiptHold:
    def __init__(self, clock, lock_free, *, monotonic=time.monotonic):
        """`lock_free(seconds)`: whether the write lock can be taken within `seconds` (None: the
        connection's own busy_timeout), released at once."""
        self.clock, self.lock_free, self.monotonic = clock, lock_free, monotonic
        self._held = deque()
        self._retry_at = None
        self.closed = False

    @property
    def holding(self) -> bool:
        return bool(self._held)

    def receive(self, ident, kind, apply):
        """apply(at) now, or keep it: what apply returned, or True when it is kept. A fault that
        is not a busy lock raises, as it did before."""
        at = self.clock.now()
        if self._held:
            self.replay()  # a turn of the backlog first, when one is due
        if not self._held:
            try:
                return apply(at)
            except sqlite3.Error as error:
                code = error_code(error)
                if code not in TRANSIENT_CODES or self.closed:
                    raise
        else:
            code = "behind"
        ident = ident if type(ident) is str and _ID.fullmatch(ident) else "-"
        if len(self._held) >= CAP:
            log.warning("realm_receipt_lost id=%s kind=%s code=full held=%d", ident, kind, len(self._held))
            return True
        self._held.append(_Held(ident, kind, apply, at))
        if code != "behind":
            log.warning("realm_receipt_held id=%s kind=%s code=%s held=%d", ident, kind, code, len(self._held))
        if self._retry_at is None:
            self._retry_at = at + RETRY_S
        return True

    def replay(self, *, force=False, wait_s=PROBE_S, budget_s=BUDGET_S):
        """The kept receipts, oldest first, once the lock is free again; stops at the first one the
        lock refuses again, and after `budget_s` of work (the next turn goes on)."""
        if not self._held:
            return
        now = self.clock.now()
        if not force and self._retry_at is not None and now < self._retry_at:
            return
        if not self.lock_free(wait_s):
            self._held[0].tries += 1
            self._retry_at = now + RETRY_S
            return
        started = self.monotonic()
        while self._held:
            if budget_s is not None and self.monotonic() - started >= budget_s:
                self._retry_at = now
                return
            held = self._held[0]
            try:
                held.apply(held.at)
            except sqlite3.Error as error:
                code = error_code(error)
                if code in TRANSIENT_CODES:
                    held.tries += 1
                    self._retry_at = now + RETRY_S
                    return
                self._held.popleft()
                log.warning("realm_receipt_failed id=%s kind=%s code=%s tries=%d", held.ident, held.kind, code,
                            held.tries + 1)
                continue
            except Exception as error:
                self._held.popleft()
                log.warning("realm_receipt_failed id=%s kind=%s code=%s tries=%d", held.ident, held.kind,
                            type(error).__name__, held.tries + 1)
                continue
            self._held.popleft()
            log.info("realm_receipt_applied id=%s kind=%s tries=%d held_s=%.1f", held.ident, held.kind,
                     held.tries + 1, max(0.0, now - held.at))
        self._retry_at = None

    def close(self):
        """A last try, waiting the full busy_timeout; what still waits is lost with the process."""
        self.replay(force=True, wait_s=None, budget_s=None)
        for held in self._held:
            log.warning("realm_receipt_lost id=%s kind=%s code=closing tries=%d", held.ident, held.kind,
                        held.tries)
        self._held.clear()
        self._retry_at = None
        self.closed = True
