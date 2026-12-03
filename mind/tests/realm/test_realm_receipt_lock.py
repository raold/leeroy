"""A native receipt the journal's write meets another connection's lock (2026-12-02, invented data).

The live mind lost a rearm's done receipt: its unit read first, so SQLite refused the write
at once ("database is locked") when the signals' writer connection held the lock, and the root
stayed dispatched holding 145 members. These use real WAL files and a real second writer.
"""
import asyncio
import json
import logging
import sqlite3
import threading
import time

import pytest

from leeroy_mind.protocol import Ack
from leeroy_mind.realm import protocol as p
from leeroy_mind.realm import store as realm_store
from leeroy_mind.realm.action_policy import classify
from leeroy_mind.realm.action_store import ActionSpec, ActionStore
from leeroy_mind.realm.actions import HELD_WAIT_S
from realm.test_realm_actions import Harness

CAST = tuple(range(1101, 1246))  # 145 invented members
START = 1_796_219_305_687  # the native process the root was dispatched to (ms)
NEXT_START = START + 3_600_000


@pytest.fixture
def ledger(store):
    return ActionStore(store.conn)


@pytest.fixture
def other(store):
    """A second writer on the same file, like the signals' capture thread."""
    path = store.conn.execute("PRAGMA database_list").fetchone()[2]
    conn = sqlite3.connect(path, isolation_level=None, timeout=5.0, check_same_thread=False)
    yield conn
    if conn.in_transaction:
        conn.execute("ROLLBACK")
    conn.close()


def rearm(ledger, command_id="rearm", guids=CAST, now=100.0):
    cmd = p.Rearm(command_id, guids)
    c = classify(cmd)
    record = ledger.prepare(ActionSpec(cmd.id, None, "root", c.policy, "realm_day", 4, c.kind, c.payload,
                                       c.reserved_manifest, 50, 1), now=now)
    ledger.begin_dispatch(cmd.id, payload=record.payload, process_id="process", connection_epoch=1,
                          now=now + 1, started_ms=START)
    ledger.observe_ack(Ack(0, cmd.id, True, ""), now=now + 2)
    return cmd


def done(command_id="rearm", skipped=CAST[:102]):
    return p.RealmJob(0, command_id, "rearm", "done", "", 0, 0, skipped=tuple(skipped))


def held(ledger):
    return {g for hold in ledger.holds() for g in hold.guids}


def state(ledger, command_id="rearm"):
    row = ledger.get(command_id)
    return row.state, row.result_ok, row.result_reason


# -- the lock: a unit that read first could not wait for it -------------------------------------

def test_terminal_after_another_connections_commit_past_an_open_snapshot(ledger, other):
    rearm(ledger)
    assert held(ledger) == set(CAST)  # this read leaves the canonical connection's snapshot open
    other.execute("INSERT INTO meta(key,value) VALUES ('probe','1')")  # the other writer commits past it
    assert ledger.observe_realm_job(done(), now=110).matched
    assert state(ledger) == ("completed", True, "")
    assert held(ledger) == set()


def test_terminal_waits_its_turn_for_another_writers_lock(ledger, other):
    rearm(ledger)
    ledger.get("rearm")  # a read first, as the live unit did
    other.execute("BEGIN IMMEDIATE")
    release = threading.Timer(0.3, lambda: other.execute("COMMIT"))
    started = time.monotonic()
    release.start()
    try:
        assert ledger.observe_realm_job(done(), now=110).matched
    finally:
        release.join()
    assert time.monotonic() - started >= 0.25  # it waited (busy_timeout) instead of failing at once
    assert state(ledger) == ("completed", True, "")


def test_receipt_row_after_another_connections_commit_past_an_open_snapshot(store, other):
    store.conn.execute("SELECT count(*) FROM realm_receipt").fetchone()
    other.execute("INSERT INTO meta(key,value) VALUES ('probe','1')")
    assert realm_store.record_receipt(store.conn, command_id="rearm", kind="rearm", stage="job", ok=True,
                                      reason="", ts=110.0)


def test_prune_with_nothing_to_delete_takes_no_lock(ledger, other):
    rearm(ledger)
    ledger.observe_realm_job(done(), now=110)
    other.execute("BEGIN IMMEDIATE")
    started = time.monotonic()
    assert ledger.prune(now=120) == 0  # the queue's tick prunes every 50 ms
    assert time.monotonic() - started < 1


# -- durability: a receipt the lock refuses past busy_timeout is kept -------------------------

@pytest.fixture
def locked(ledger, other):
    ledger.conn.execute("PRAGMA busy_timeout=100")  # the live 5 s, shortened
    rearm(ledger)
    rearm(ledger, "rearm2", CAST[:10], now=103.0)
    other.execute("BEGIN IMMEDIATE")
    return other


def test_terminal_refused_by_the_lock_is_kept_and_applied_in_order_once_it_is_free(ledger, locked, caplog):
    caplog.set_level(logging.INFO)
    h = Harness(ledger)
    assert h.queue.on_realm_job(done()) is True
    assert state(ledger) == ("dispatched", None, "")  # nothing written, nothing lost
    assert h.queue.holding  # the service skips its diagnostic receipt row meanwhile
    assert h.queue.on_realm_job(done("rearm2", ())) is True  # behind it, in arrival order
    assert h.queue.on_realm_job(done("someone-else", ())) is False  # not the journal's: routed on
    assert held(ledger) == set(CAST)
    h.clock.value = 0.5
    h.queue.tick()  # before its retry time
    h.clock.value = 1.0
    started = time.monotonic()
    h.queue.tick()  # still locked: one short try
    assert time.monotonic() - started < 1 + HELD_WAIT_S
    assert ledger.conn.execute("PRAGMA busy_timeout").fetchone()[0] == 100
    assert [x.command_id for x in h.queue._held] == ["rearm", "rearm2"]
    locked.execute("COMMIT")
    h.clock.value = 2.0
    h.queue.tick()
    assert state(ledger) == ("completed", True, "")
    assert state(ledger, "rearm2") == ("completed", True, "")
    assert held(ledger) == set() and not h.queue.holding
    assert caplog.text.count("realm_receipt_held id=rearm kind=realm_job code=busy") == 1
    assert "realm_receipt_applied id=rearm kind=realm_job tries=3" in caplog.text
    assert "realm_receipt_applied id=rearm2 kind=realm_job" in caplog.text
    receipts = [m for m in caplog.messages if m.startswith("realm_receipt_")]
    assert all("skipped" not in m and str(CAST[0]) not in m for m in receipts)  # ids and codes only


def test_ack_refused_by_the_lock_is_kept_and_settles_the_transport(ledger, other):
    ledger.conn.execute("PRAGMA busy_timeout=100")
    cmd = p.Rearm("late", CAST[:5])
    c = classify(cmd)
    record = ledger.prepare(ActionSpec(cmd.id, None, "root", c.policy, "realm_day", 4, c.kind, c.payload,
                                       c.reserved_manifest, 50, 1), now=100)
    ledger.begin_dispatch(cmd.id, payload=record.payload, process_id="process", connection_epoch=1, now=101,
                          started_ms=START)
    h = Harness(ledger)
    other.execute("BEGIN IMMEDIATE")
    assert h.queue.on_ack(cmd, Ack(0, "late", True, "")) is True
    assert ledger.get("late").transport_state == "inflight"
    assert h.queue.on_realm_job(done("late", ())) is True  # its terminal waits behind the ack
    other.execute("COMMIT")
    h.clock.value = 1.0
    h.queue.tick()
    row = ledger.get("late")
    assert (row.transport_state, row.state, row.result_ok) == ("settled", "completed", True)
    assert json.loads(row.evidence)["ack"] == {"ok": True, "error": ""}


def test_close_tries_once_more_and_names_what_it_still_could_not_keep(ledger, locked, caplog):
    h = Harness(ledger)
    h.queue.on_realm_job(done())
    h.queue.on_realm_job(done("rearm2", ()))
    asyncio.run(h.queue.close())
    assert "realm_receipt_lost id=rearm kind=realm_job code=closing" in caplog.text
    assert "realm_receipt_lost id=rearm2 kind=realm_job code=closing" in caplog.text
    assert not h.queue._held
    assert state(ledger) == ("dispatched", None, "")  # held until a later native start frees it


def test_close_applies_what_the_lock_no_longer_refuses(ledger, locked):
    h = Harness(ledger)
    h.queue.on_realm_job(done())
    locked.execute("COMMIT")
    asyncio.run(h.queue.close())
    assert state(ledger) == ("completed", True, "")


def test_a_non_transient_fault_is_not_kept(ledger, monkeypatch):
    rearm(ledger)
    h = Harness(ledger)

    def broken(*args, **kwargs):
        raise sqlite3.DatabaseError("database disk image is malformed")
    monkeypatch.setattr(ledger, "observe_realm_job", broken)
    with pytest.raises(sqlite3.DatabaseError):
        h.queue.on_realm_job(done())
    assert not h.queue._held


# -- an already stuck root: no native query, so no guess ----------------------------------------

def test_a_lost_terminal_holds_until_a_later_native_start_and_is_never_called_done(ledger):
    rearm(ledger)  # ack ok, transport settled, no job evidence: the live seq 14748 shape
    h = Harness(ledger)
    for minute in range(0, 121, 5):  # two hours of queue ticks settle nothing
        h.clock.value = 100.0 + minute * 60
        h.queue.tick()
    assert state(ledger) == ("dispatched", None, "")
    assert held(ledger) == set(CAST)
    assert not ledger.restart_release(started_ms=START, guild=50, human=1, now=8000)  # same process
    assert ledger.restart_release(started_ms=NEXT_START, guild=50, human=1, now=8001) == ("rearm",)
    assert state(ledger) == ("completed", False, "restart_released")  # released, never proved done
    assert held(ledger) == set()
