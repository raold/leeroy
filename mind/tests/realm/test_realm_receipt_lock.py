"""A native receipt whose ledger write meets another connection's lock (2026-12-02, invented data).

The live mind lost a rearm's done receipt: its unit read first, so SQLite refused the write
at once ("database is locked") when the signals' writer connection held the lock, and the root
stayed dispatched holding 145 members. These use real WAL files and a real second writer.
"""
import asyncio
import itertools
import json
import logging
import sqlite3
import threading
import time
import uuid

import pytest

from conftest import run
from leeroy_mind.guild.protocol import Job
from leeroy_mind.protocol import Ack
from leeroy_mind.realm import protocol as p
from leeroy_mind.realm import store as realm_store
from leeroy_mind.realm.action_policy import classify
from leeroy_mind.realm.action_store import ActionSpec, ActionStore
from leeroy_mind.realm.actions import ActionContext
from leeroy_mind.realm.direct import DirectLedger
from leeroy_mind.realm.receipts import BUDGET_S, PROBE_S, ReceiptHold
from leeroy_mind.realm.service import attach_realm
from leeroy_mind.realm.steps import Steps
from realm.fakes import RealmApp
from realm.test_realm_actions import Harness
from test_realm_announce import THU, Herald
from test_realm_direct import LIVE, PROCESS, _dispatched, _job, _post
from test_realm_guard import CONTEXT as GUARD_CONTEXT, Rig, mind_line, raid_lead
from test_realm_live_proof import roster  # noqa: F401 (fixture)
from test_realm_steps import FakeLedger, FakeRealm, approved, rows, tick_after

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


def rearm(ledger, command_id="rearm", guids=CAST, now=100.0, *, ack=True):
    cmd = p.Rearm(command_id, guids)
    c = classify(cmd)
    record = ledger.prepare(ActionSpec(cmd.id, None, "root", c.policy, "realm_day", 4, c.kind, c.payload,
                                       c.reserved_manifest, 50, 1), now=now)
    ledger.begin_dispatch(cmd.id, payload=record.payload, process_id="process", connection_epoch=1,
                          now=now + 1, started_ms=START)
    if ack:
        ledger.observe_ack(Ack(0, cmd.id, True, ""), now=now + 2)
    return cmd


def done(command_id="rearm", skipped=CAST[:102]):
    return p.RealmJob(0, command_id, "rearm", "done", "", 0, 0, skipped=tuple(skipped))


def held(ledger):
    return {g for hold in ledger.holds() for g in hold.guids}


def state(ledger, command_id="rearm"):
    row = ledger.get(command_id)
    return row.state, row.result_ok, row.result_reason


def waits_for(other, act, *, hold_s=0.3):
    """`act()` while `other` holds the write lock for `hold_s`: its result and how long it took.
    Before the fix every unit below failed at once here ("database is locked")."""
    other.execute("BEGIN IMMEDIATE")
    release = threading.Timer(hold_s, lambda: other.execute("COMMIT"))
    started = time.monotonic()
    release.start()
    try:
        result = act()
    finally:
        release.join()
    return result, time.monotonic() - started


# -- the lock first: every realm receipt unit waits its turn ------------------------------------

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
    transition, took = waits_for(other, lambda: ledger.observe_realm_job(done(), now=110))
    assert transition.matched and took >= 0.25  # it waited (busy_timeout) instead of failing at once
    assert state(ledger) == ("completed", True, "")


def test_direct_barrier_waits_its_turn_for_another_writers_lock(roster, other):
    direct = DirectLedger(roster, process_id=PROCESS, clock=roster.clock)
    cmd = _post()
    assert direct.prepare(cmd, owner="calendar", ref="raid:tue", context=LIVE, expects_job=True) == cmd.id
    direct.state("calendar", "raid:tue")
    _, took = waits_for(other, lambda: direct.before_send(cmd, context=LIVE))
    assert took >= 0.25 and direct.state("calendar", "raid:tue")[0] == "dispatched"


def test_direct_job_waits_its_turn_for_another_writers_lock(roster, other):
    direct = DirectLedger(roster, process_id=PROCESS, clock=roster.clock)
    cmd = _dispatched(direct, _post(), "raid:tue", owner="calendar", expects_job=True)
    direct.state("calendar", "raid:tue")
    settled, took = waits_for(other, lambda: direct.on_job(_job(cmd, value=4242)))
    assert settled and took >= 0.25
    assert direct.state("calendar", "raid:tue") == ("acked", None, 4242)


def test_announcement_ack_waits_its_turn_for_another_writers_lock(roster, other):
    h = Herald(roster)
    plan = h.kill(THU, difficulty=1)
    cmd = h.send(plan)
    assert h.row(plan)[2] == "dispatched"
    settled, took = waits_for(other, lambda: h.announcer.on_ack(cmd, Ack(0, cmd.id, True, ""), now=THU + 2))
    assert settled and took >= 0.25
    assert h.row(plan)[2:] == ("sent", "none")


def test_readmission_ack_waits_its_turn_for_another_writers_lock(roster, other):
    raid_lead(roster)
    rig = Rig(roster)
    rig.asked(rank=4)
    cmd = rig.guard.admission_command(rig.answer("yes"))
    rig.guard.before_admission(cmd, context=GUARD_CONTEXT)
    assert rig.states()[2] == "dispatched"
    settled, took = waits_for(other, lambda: rig.guard.on_admission_ack(cmd, Ack(1, cmd.id, True, "")))
    assert settled and took >= 0.25
    assert rig.states()[2] == "admitted"


def test_recorded_kick_question_waits_its_turn_for_another_writers_lock(roster, other):
    raid_lead(roster)
    rig = Rig(roster)
    assert rig.kick()
    intent = rig.ask()
    assert rig.guard.before_transport(intent, context=GUARD_CONTEXT)
    line = mind_line(rig.store, speaker=intent.lead_guid, text=intent.text)
    ack = Ack(int(rig.clock.t * 1000), "m1", True, "")
    recorded, took = waits_for(other, lambda: rig.guard.on_recorded(intent, line, ack))
    assert recorded and took >= 0.25
    assert rig.guard.settle_question(intent) == "delivered"


def test_step_is_marked_applied_after_another_connections_commit(tmp_path, store, clock, other):
    realm = FakeRealm(tmp_path, store, clock, FakeLedger())

    async def apply(plan, progress):
        store.conn.execute("SELECT count(*) FROM realm_step").fetchone()  # a read leaves the snapshot open
        other.execute("INSERT INTO meta(key,value) VALUES ('probe','1')")
        return {"ok": True}
    steps = Steps(realm)
    steps.register("rivals", apply)
    approved(tmp_path, clock, {"names": []})
    tick_after(steps, clock)
    [(_, _, _, applied, result)] = rows(store)
    assert applied == clock.now() and json.loads(result) == {"ok": True}  # applied once, and recorded


@pytest.mark.parametrize("write", ["receipt", "kick", "place"])
def test_realm_store_writes_after_another_connections_commit_past_an_open_snapshot(roster, other, write):
    roster.conn.execute("SELECT count(*) FROM realm_actor").fetchone()
    other.execute("INSERT INTO meta(key,value) VALUES ('probe','1')")
    if write == "receipt":
        assert realm_store.record_receipt(roster.conn, command_id="rearm", kind="rearm", stage="job", ok=True,
                                          reason="", ts=110.0)
    elif write == "kick":
        realm_store.record_kick(roster.conn, 301, 110.0, 4)
        assert realm_store.kicked(roster.conn) == {301}
    else:
        realm_store.set_actor_place(roster.conn, 201, "uc_bank", 110.0)
        assert realm_store.actor_places(roster.conn)[201] == ("uc_bank", 110.0)


def test_prune_with_nothing_to_delete_takes_no_lock(ledger, other):
    rearm(ledger)
    ledger.observe_realm_job(done(), now=110)
    other.execute("BEGIN IMMEDIATE")
    started = time.monotonic()
    assert ledger.prune(now=120) == 0  # the queue's tick prunes every 50 ms
    assert time.monotonic() - started < 1


# -- durability: the Realm keeps a receipt the lock refuses past busy_timeout ---------------------

@pytest.fixture
def realm(tmp_path, roster, clock):
    realm = attach_realm(RealmApp(tmp_path, roster, clock))
    yield realm
    if realm._close_task is None:
        asyncio.run(realm.close())


def calendar_post(realm, ref="raid:tue"):
    direct = realm.parts["direct"]
    context = ActionContext(True, True, True, 3, realm._process_id, 11, 50, 10)
    cmd = p.CalendarPost(uuid.uuid4().hex, 201, "Raid night", event_type="raid", at=1800000000)
    assert direct.prepare(cmd, owner="calendar", ref=ref, context=context, expects_job=True) == cmd.id
    direct.before_send(cmd, context=context)
    return cmd


def turns(realm, clock):
    """The Realm's own turns, a second apart, until no receipt waits. One turn's work is bounded (BUDGET_S),
    so where a write is slow the second of two receipts lands a turn later (issue 916)."""
    for _ in range(10):
        run(clock.advance(1, step=1))
        run(realm.tick())
        if not realm.receipts.holding:
            return
    pytest.fail("a kept receipt was still waiting after ten turns")


def test_realm_keeps_refused_receipts_of_every_ledger_and_applies_them_in_order(realm, roster, other, clock,
                                                                               caplog):
    caplog.set_level(logging.INFO)
    roster.conn.execute("PRAGMA busy_timeout=1000")  # the live 5 s, shortened
    rearm(realm.action_store)
    post = calendar_post(realm)
    arrived = clock.now()
    other.execute("BEGIN IMMEDIATE")
    assert realm.on_job(done()) is True  # waited busy_timeout, then kept
    assert realm.receipts.holding and state(realm.action_store) == ("dispatched", None, "")
    # Kept too: its probe (at most PROBE_S) found the lock still busy, so it waits untried.
    assert realm.on_job(p.RealmJob(1, post.id, "calendar_post", "done", "", 201, 4242)) is True
    foreign = Job(0, "guild-job", "bot_do", "done", "", "", (5,), (), 0, 0, 0, 0, 0, 0)
    assert realm.on_bot_job(foreign) is False  # Guild's or Training's job: not the Realm's to keep
    assert held(realm.action_store) == set(CAST)
    run(clock.advance(0.5, step=0.5))
    realm.receipts.replay()  # before its retry time: no try
    assert realm.receipts._held[0].tries == 2  # its own try, then the second receipt's probe
    run(clock.advance(0.5, step=0.5))
    started = time.monotonic()
    realm.receipts.replay()  # still locked: one short try
    assert time.monotonic() - started < PROBE_S + 0.2  # not the connection's 1 s busy_timeout
    assert roster.conn.execute("PRAGMA busy_timeout").fetchone()[0] == 1000
    assert [h.ident for h in realm.receipts._held] == ["rearm", post.id]
    other.execute("COMMIT")
    turns(realm, clock)  # the Realm's tick applies them
    assert state(realm.action_store) == ("completed", True, "")
    assert realm.action_store.get("rearm").updated == arrived  # stamped when it arrived, not replayed
    assert held(realm.action_store) == set()
    assert realm.parts["direct"].state("calendar", "raid:tue") == ("acked", None, 4242)
    assert {tuple(r) for r in roster.conn.execute("SELECT command_id,stage FROM realm_receipt")} >= {
        ("rearm", "job"), (post.id, "job")}  # the diagnostic rows came with them
    assert caplog.text.count("realm_receipt_held id=rearm kind=realm_job code=busy") == 1
    assert "realm_receipt_applied id=rearm kind=realm_job tries=4" in caplog.text
    assert f"realm_receipt_applied id={post.id} kind=realm_job" in caplog.text
    receipts = [m for m in caplog.messages if m.startswith("realm_receipt_")]
    assert all("skipped" not in m and str(CAST[0]) not in m for m in receipts)  # ids and codes only


def test_a_kept_ack_settles_the_transport_and_its_terminal_waits_behind_it(realm, roster, other, clock):
    roster.conn.execute("PRAGMA busy_timeout=100")
    cmd = rearm(realm.action_store, "late", CAST[:5], ack=False)
    other.execute("BEGIN IMMEDIATE")
    assert realm.on_ack(cmd, Ack(0, "late", True, "")) is True
    assert realm.action_store.get("late").transport_state == "inflight"
    assert realm.on_job(done("late", ())) is True
    other.execute("COMMIT")
    turns(realm, clock)
    row = realm.action_store.get("late")
    assert (row.transport_state, row.state, row.result_ok) == ("settled", "completed", True)
    assert json.loads(row.evidence)["ack"] == {"ok": True, "error": ""}


def one_a_turn(realm):
    """A machine so slow that the first receipt uses up each turn's budget."""
    realm.receipts.monotonic = itertools.count(0, BUDGET_S * 0.6).__next__


@pytest.mark.parametrize("then", ["tick", "close"])
def test_a_terminal_behind_a_slow_ack_keeps_its_hold_and_lands_at_the_next_turn(realm, roster, other, clock, then):
    """In between it looks as if native had not answered yet, which it is for every command for a while."""
    roster.conn.execute("PRAGMA busy_timeout=100")
    cmd = rearm(realm.action_store, "late", CAST[:5], ack=False)
    other.execute("BEGIN IMMEDIATE")
    realm.on_ack(cmd, Ack(0, "late", True, ""))
    run(clock.advance(0.5, step=0.5))
    arrived = clock.now()
    realm.on_job(done("late", ()))
    other.execute("COMMIT")
    one_a_turn(realm)
    run(clock.advance(1, step=1))
    run(realm.tick())
    assert realm.action_store.get("late").transport_state == "settled"
    assert state(realm.action_store, "late") == ("dispatched", None, "") and realm.receipts.holds("late")
    assert held(realm.action_store) == set(CAST[:5])
    run(clock.advance(1, step=1))
    run(realm.tick() if then == "tick" else realm.close())
    assert state(realm.action_store, "late") == ("completed", True, "") and not realm.receipts.holding
    assert realm.action_store.get("late").updated == arrived and held(realm.action_store) == set()


def test_close_applies_all_that_waits_however_slow_the_writes_are(realm, roster, other):
    roster.conn.execute("PRAGMA busy_timeout=100")
    cmd = rearm(realm.action_store, "late", CAST[:5], ack=False)
    other.execute("BEGIN IMMEDIATE")
    realm.on_ack(cmd, Ack(0, "late", True, ""))
    realm.on_job(done("late", ()))
    other.execute("COMMIT")
    one_a_turn(realm)
    asyncio.run(realm.close())  # no later turn comes: it has no budget
    assert state(realm.action_store, "late") == ("completed", True, "")


def test_a_direct_command_whose_job_waits_a_turn_is_never_prepared_again(realm, roster, other, clock):
    roster.conn.execute("PRAGMA busy_timeout=100")
    direct = realm.parts["direct"]
    context = ActionContext(True, True, True, 3, realm._process_id, 11, 50, 10)
    again = p.CalendarPost(uuid.uuid4().hex, 201, "Raid night", event_type="raid", at=1800000000)

    def prepared():
        return direct.prepare(again, owner="calendar", ref="raid:tue", context=context, expects_job=True)
    post = calendar_post(realm)
    other.execute("BEGIN IMMEDIATE")
    realm.on_ack(post, Ack(0, post.id, True, ""))
    realm.on_job(p.RealmJob(1, post.id, "calendar_post", "done", "", 201, 4242))
    other.execute("COMMIT")
    one_a_turn(realm)
    seen = [(direct.state("calendar", "raid:tue"), prepared())]
    for _ in range(2):
        run(clock.advance(1, step=1))
        run(realm.tick())
        seen.append((direct.state("calendar", "raid:tue"), prepared()))
    assert seen == [(("dispatched", None, None), None), (("acked", None, None), None), (("acked", None, 4242), None)]


def test_realm_keeps_refused_announcement_and_readmission_acks(realm, roster, other, clock):
    raid_lead(roster)
    h, rig = Herald(roster), Rig(roster)
    announce = h.send(plan := h.kill(THU, difficulty=1))
    rig.asked(rank=4)
    readmit = rig.guard.admission_command(rig.answer("yes"))
    rig.guard.before_admission(readmit, context=GUARD_CONTEXT)
    roster.conn.execute("PRAGMA busy_timeout=100")
    other.execute("BEGIN IMMEDIATE")
    assert realm.on_ack(announce, Ack(0, announce.id, True, "")) is True
    assert realm.on_ack(readmit, Ack(0, readmit.id, True, "")) is True
    assert h.row(plan)[2] == "dispatched" and rig.states()[2] == "dispatched"
    other.execute("COMMIT")
    turns(realm, clock)
    assert h.row(plan)[2:] == ("sent", "none")
    assert rig.states()[2] == "admitted"


def test_a_kept_terminal_after_a_restart_release_stays_released(realm, roster, other, clock):
    roster.conn.execute("PRAGMA busy_timeout=100")
    rearm(realm.action_store)
    other.execute("BEGIN IMMEDIATE")
    assert realm.on_job(done()) is True
    other.execute("COMMIT")
    assert realm.action_store.restart_release(started_ms=NEXT_START, guild=50, human=1,
                                              now=clock.now()) == ("rearm",)
    run(clock.advance(1, step=1))
    realm.receipts.replay()
    assert state(realm.action_store) == ("completed", False, "restart_released")  # never turned done
    assert "job" in json.loads(realm.action_store.get("rearm").evidence) and held(realm.action_store) == set()


def test_close_tries_once_more_and_names_what_it_still_could_not_keep(realm, roster, other, caplog):
    roster.conn.execute("PRAGMA busy_timeout=100")
    rearm(realm.action_store)
    other.execute("BEGIN IMMEDIATE")
    realm.on_job(done())
    realm.receipts.close()
    assert "realm_receipt_lost id=rearm kind=realm_job code=closing" in caplog.text
    assert not realm.receipts.holding
    assert state(realm.action_store) == ("dispatched", None, "")  # held until a later native start frees it
    other.execute("COMMIT")


def test_realm_close_applies_what_the_lock_no_longer_refuses(realm, roster, other):
    roster.conn.execute("PRAGMA busy_timeout=100")
    rearm(realm.action_store)
    other.execute("BEGIN IMMEDIATE")
    realm.on_job(done())
    other.execute("COMMIT")
    asyncio.run(realm.close())
    assert state(realm.action_store) == ("completed", True, "")


def test_a_fault_that_is_not_a_busy_lock_is_not_kept(realm, monkeypatch):
    def broken(*args, **kwargs):
        raise sqlite3.DatabaseError("database disk image is malformed")
    monkeypatch.setattr(realm.queue, "on_realm_job", broken)
    with pytest.raises(sqlite3.DatabaseError):
        realm.on_job(done())
    assert not realm.receipts.holding


def test_replay_keeps_arrival_times_and_spends_a_bounded_turn():
    clock, tick = type("C", (), {"t": 10.0, "now": lambda self: self.t})(), [0.0]
    applied, free = [], [False]

    def monotonic():
        return tick[0]

    def apply_at(name):
        def apply(at):
            if not free[0]:
                raise sqlite3.OperationalError("database is locked")
            applied.append((name, at))
            tick[0] += 0.04  # each receipt's work
        return apply
    hold = ReceiptHold(clock, lambda seconds: free[0], monotonic=monotonic)
    for n in range(5):
        clock.t = 10.0 + n
        assert hold.receive(f"r{n}", "realm_job", apply_at(f"r{n}")) is True
    free[0] = True
    clock.t = 20.0
    hold.replay()
    assert [name for name, _ in applied] == ["r0", "r1", "r2"]  # 0.1 s of work, then the next turn
    hold.replay()
    assert applied == [(f"r{n}", 10.0 + n) for n in range(5)]  # each at its own arrival time
    assert not hold.holding


def kept_unrelated(realm, roster, other):
    """One unrelated journal receipt kept for the lock, then the lock free again, its retry not due."""
    roster.conn.execute("PRAGMA busy_timeout=100")
    rearm(realm.action_store)
    other.execute("BEGIN IMMEDIATE")
    assert realm.on_job(done()) is True
    other.execute("COMMIT")
    assert realm.receipts.holding


def asked(roster):
    raid_lead(roster)
    rig = Rig(roster)
    assert rig.kick()
    intent = rig.ask()
    return rig, intent


def test_a_question_recorded_while_an_unrelated_receipt_waits_is_delivered(realm, roster, other):
    kept_unrelated(realm, roster, other)
    rig, intent = asked(roster)
    assert rig.guard.before_transport(intent, context=GUARD_CONTEXT)
    line = mind_line(rig.store, speaker=intent.lead_guid, text=intent.text)
    ack = Ack(int(rig.clock.t * 1000), "m1", True, "")
    # What Realm._ask's recorded hook does, then its done callback right after the say returns.
    assert realm.receipts.receive(intent.ask_id, "guard_recorded",
                                  lambda at: realm.guard.on_recorded(intent, line, ack)) is True
    assert realm.guard.settle_question(intent) == "delivered"  # not closed unknown before it landed
    assert not realm.receipts.holding  # the unrelated one went first, the lock being free


def test_a_refused_readmission_while_an_unrelated_receipt_waits_is_read_at_once(realm, roster, other):
    kept_unrelated(realm, roster, other)
    raid_lead(roster)
    rig = Rig(roster)
    rig.asked(rank=4)
    admission = rig.answer("yes")
    cmd = rig.guard.admission_command(admission)
    rig.guard.before_admission(cmd, context=GUARD_CONTEXT)
    realm.on_ack(cmd, Ack(0, cmd.id, False, "guild_full"))
    # What Realm._readmit reads after its send, to whisper the fallback.
    assert realm.guard.admission_state(admission.episode_id) == ("refused", "guild_full")


def test_an_ask_leaves_a_question_whose_recorded_receipt_waits(realm, roster, other, clock, monkeypatch):
    roster.conn.execute("PRAGMA busy_timeout=100")
    rig, intent = asked(roster)
    monkeypatch.setattr(realm, "_valid_ticket", lambda: (lambda: True))

    async def say(guid, channel, text, *, to_guid, kind, before_transport, on_recorded):
        assert rig.guard.before_transport(intent, context=GUARD_CONTEXT)  # its barrier, passed
        line = mind_line(rig.store, speaker=intent.lead_guid, text=intent.text)
        other.execute("BEGIN IMMEDIATE")
        on_recorded(line, Ack(int(rig.clock.t * 1000), "m1", True, ""))  # the lock refuses it: kept
        other.execute("COMMIT")  # free again before the ask's done callback
    monkeypatch.setattr(realm.ports, "say", say)

    async def go():
        realm._ask(intent)
        await asyncio.gather(*tuple(realm._children))
        await asyncio.sleep(0)  # the done callback
    asyncio.run(go())
    assert realm.receipts.holds(intent.ask_id)
    assert rig.row()["ask_state"] == "reserved"  # the ask did not settle it unknown
    run(clock.advance(1, step=1))
    realm.receipts.replay()
    assert rig.guard.settle_question(intent) == "delivered"


def test_a_readmission_reads_its_outcome_once_its_kept_ack_lands(realm, roster, other, clock, monkeypatch):
    roster.conn.execute("PRAGMA busy_timeout=100")
    raid_lead(roster)
    rig = Rig(roster)
    rig.asked(rank=4)
    admission = rig.answer("yes")
    said = []
    monkeypatch.setattr(realm, "_valid_ticket", lambda: (lambda: True))
    monkeypatch.setattr(realm, "_speakable", lambda: True)

    async def send(cmd):
        rig.guard.before_admission(cmd, context=GUARD_CONTEXT)  # its barrier, passed
        ack = Ack(0, cmd.id, False, "guild_full")
        other.execute("BEGIN IMMEDIATE")
        realm.on_ack(cmd, ack)  # the lock refuses it: kept
        other.execute("COMMIT")
        return ack

    async def say(guid, channel, text, *, to_guid, kind, before_transport, **_):
        if before_transport():
            said.append((guid, to_guid))
    monkeypatch.setattr(realm.ports, "send", send)
    monkeypatch.setattr(realm.ports, "say", say)

    async def go():
        realm._readmit(admission)
        await asyncio.sleep(0.01)
        assert realm.receipts.holds(admission.command_id)
        assert rig.states()[2] == "dispatched" and said == []  # not read yet: no fallback on a guess
        for _ in range(80):  # its ack lands at the next try; the fallback then waits its own retries
            if not realm._children:
                break
            await clock.advance(1, step=1)
            realm.receipts.replay()
        assert not realm._children
    asyncio.run(go())
    assert rig.states()[2] == "refused"
    assert said == [(admission.lead, admission.human)]  # the fallback whisper, once


@pytest.mark.parametrize("held", [False, True])
def test_the_sends_duplicate_ack_is_skipped_once_settled_or_while_the_realm_keeps_it(ledger, held):
    h = Harness(ledger)
    calls = []
    applied = h.queue.on_ack

    def on_ack(cmd, ack, now=None):
        calls.append(cmd.id)
        return None if held else applied(cmd, ack, now)  # held: the Realm kept it, still in flight
    h.queue.on_ack = on_ack
    h.queue.receipt_held = lambda command_id: held

    async def scenario():
        h.queue.submit(p.RealmMove("r0", 2, "home"), owner="realm_day")
        await h.cycle(0)
        h.ack("r0")
        await h.cycle(0.5)
        await h.finish()
    run(scenario())
    assert calls == ["r0"]  # the settlement callback's, never the send's duplicate


def test_a_writer_taking_the_lock_after_the_probe_keeps_the_receipt_within_the_turn(realm, roster, other,
                                                                                    clock):
    roster.conn.execute("PRAGMA busy_timeout=100")
    rearm(realm.action_store)
    other.execute("BEGIN IMMEDIATE")
    assert realm.on_job(done()) is True
    other.execute("COMMIT")
    roster.conn.execute("PRAGMA busy_timeout=3000")  # a long configured wait, as the live 5 s
    probe = realm.receipts.lock_free

    def then_taken(seconds):  # the signals writer takes the lock right after the probe released it
        free = probe(seconds)
        other.execute("BEGIN IMMEDIATE")
        return free
    realm.receipts.lock_free = then_taken
    run(clock.advance(1, step=1))
    started = time.monotonic()
    assert realm.receipts.replay() is False
    assert time.monotonic() - started < PROBE_S + BUDGET_S + 0.3  # the turn's budget, not 3 s
    assert realm.receipts.holds("rearm") and state(realm.action_store) == ("dispatched", None, "")
    assert roster.conn.execute("PRAGMA busy_timeout").fetchone()[0] == 3000  # restored
    other.execute("COMMIT")
    realm.receipts.lock_free = probe
    run(clock.advance(1, step=1))
    assert realm.receipts.replay() is True
    assert state(realm.action_store) == ("completed", True, "")


def test_a_bound_is_restored_after_a_fault_and_a_callback_waits_the_configured_lock(ledger):
    configured = ledger.conn.execute("PRAGMA busy_timeout").fetchone()[0]
    with pytest.raises(RuntimeError):
        with ledger.lock_wait(0.05):
            assert ledger.conn.execute("PRAGMA busy_timeout").fetchone()[0] == 50
            with ledger.lock_wait(None):  # what a receipt's owner does next
                assert ledger.conn.execute("PRAGMA busy_timeout").fetchone()[0] == configured
            raise RuntimeError("apply failed")
    assert ledger.conn.execute("PRAGMA busy_timeout").fetchone()[0] == configured
    h, seen = Harness(ledger), []

    async def scenario():
        h.queue.submit(p.RealmMove("r0", 2, "home"), owner="realm_day",
                       on_done=lambda ok, reason, value: seen.append(
                           ledger.conn.execute("PRAGMA busy_timeout").fetchone()[0]))
        await h.cycle(0)
        h.ack("r0")
        await h.cycle(0.5)
        with ledger.lock_wait(0.05):  # a replayed receipt's bound: Recall's next step keeps its wait
            h.queue.on_realm_job(p.RealmJob(0, "r0", "realm_move", "done", "", 2, 0))
        await h.finish()
    run(scenario())
    assert seen == [configured]


def test_a_probe_fault_is_logged_and_never_the_callers(caplog):
    clock = type("C", (), {"now": lambda self: 10.0})()

    def broken(seconds):
        raise sqlite3.OperationalError("disk I/O error")
    hold = ReceiptHold(clock, broken)
    calls = []

    def apply(at):
        calls.append(at)
        raise sqlite3.OperationalError("database is locked")
    assert hold.receive("r0", "realm_job", apply) is True
    assert hold.replay(force=True) is False
    assert "realm_receipt_probe_failed code=other held=1" in caplog.text
    assert hold.holding and calls == [10.0]


def test_the_realm_tick_survives_a_failing_replay(realm, monkeypatch, caplog):
    def broken():
        raise RuntimeError("replay")
    monkeypatch.setattr(realm.receipts, "replay", broken)
    run(realm.tick())
    assert "realm_receipts_failed: RuntimeError" in caplog.text
    monkeypatch.undo()  # the fixture's close replays for real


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
