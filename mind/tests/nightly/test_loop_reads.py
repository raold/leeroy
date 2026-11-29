"""The watchdog's expensive read paths must not execute on the event loop."""
import asyncio
import json
import logging
import sqlite3
import threading
import time

import pytest

from conftest import run
from leeroy_mind.eval.talk import unawareness
from leeroy_mind.nightly import budget, human_world
from leeroy_mind.nightly import reads as night_reads
from leeroy_mind.nightly.reads import read_context
from leeroy_mind.nightly.settings import night_bounds
from leeroy_mind.signals.stage import stage_signals
from leeroy_mind.storage.reads import read
from nightly.conftest import UTC, yes
from nightly.test_night_human_world import fact, reaction, live_night, table

REPLIES = {"followup": [{"question": "how was your sister's visit?"}],
           "lands_profile": [{"profile": "Testy answers Arkon's stories.", "evidence": [1, 2, 3, 4]}]}


def test_reader_owns_connection_and_cannot_write(h):
    main = threading.get_ident()
    def question(store):
        assert threading.get_ident() != main
        assert store.conn is not h.store.conn and store.in_unit
        assert store.conn.execute('PRAGMA query_only').fetchone()[0] == 1
        with pytest.raises(sqlite3.OperationalError) as error:
            store.conn.execute("INSERT INTO meta(key,value) VALUES ('thread-write','no')")
        assert error.value.sqlite_errorcode == sqlite3.SQLITE_READONLY
        return store.get_meta('thread-read')
    h.store.set_meta('thread-read', 'committed')
    assert run(read(h.store, question)) == 'committed'
    assert h.store.get_meta('thread-write') is None
    with h.store.transaction(), pytest.raises(RuntimeError, match='async_read_inside_unit'):
        run(read(h.store, question))


def test_cancellation_interrupts_worker_sql_and_frees_loop(h):
    entered, finished = threading.Event(), threading.Event()
    main = threading.get_ident()
    def question(store):
        assert threading.get_ident() != main
        entered.set()
        try:
            store.conn.execute('WITH RECURSIVE n(x) AS (VALUES(0) UNION ALL '
                               'SELECT x+1 FROM n WHERE x<1000000000) SELECT sum(x) FROM n').fetchone()
        finally:
            finished.set()
    async def check():
        task = asyncio.create_task(read(h.store, question))
        assert await asyncio.to_thread(entered.wait, 2)
        assert not task.done()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert await asyncio.to_thread(finished.wait, 2)
    run(check())


def test_signals_load_facts_off_loop(h, monkeypatch):
    main, seen = threading.get_ident(), []
    original = unawareness.load_facts
    def checked(conn):
        seen.append(threading.get_ident())
        assert conn is not h.store.conn
        return original(conn)
    monkeypatch.setattr(unawareness, 'load_facts', checked)
    run(stage_signals(h.ctx()))
    assert seen and main not in seen


def test_human_input_provenance_uses_owned_read_snapshot(h, monkeypatch):
    live_night(h)
    reaction(h, 0)
    ctx = h.ctx()
    main, seen = threading.get_ident(), []
    original = human_world._input_plan
    def checked(scoped):
        seen.append(threading.get_ident())
        assert scoped.store.conn is not h.store.conn
        plan = original(scoped)
        assert plan['reactions']
        return plan
    monkeypatch.setattr(human_world, '_input_plan', checked)
    run(human_world.stage_human_world(ctx))
    assert seen and main not in seen
    assert ctx.done(human_world.STAGE, 'inputs') and not ctx.failures


def test_night_reader_does_not_share_live_caches_or_writer(h):
    main, seen = threading.get_ident(), []
    ctx = h.ctx()
    ctx._memo['live-only'] = {'sentinel': True}
    def question(scoped):
        seen.append(threading.get_ident())
        assert scoped.store.conn is not h.store.conn
        assert scoped.store.conn.execute('PRAGMA query_only').fetchone()[0] == 1
        assert scoped.writer is None and scoped.personas is not ctx.personas
        assert scoped._memo == {}
        scoped._memo['worker-only'] = True
        return scoped.human
    assert run(read_context(ctx, question)) == ctx.human
    assert seen and main not in seen
    assert ctx._memo == {'live-only': {'sentinel': True}} and ctx.writer is not None


# -- human_world's inputs: the budget counters and the stage (review I1) --------------------------

def busy_night(h):
    """Twelve public bids he laughed at and a life fact a close member heard: both counters 1."""
    live_night(h)
    for n in range(12):
        reaction(h, n, guid=101 if n < 6 else 102)
    fact(h, at=h.T + 13 * 400)
    h.rel(101, h.human, affinity=90)


def watch_input_plan(monkeypatch):
    """The thread of every _input_plan call; the loop's is the test's own (asyncio.run)."""
    seen = []
    original = human_world._input_plan
    def checked(ctx):
        seen.append(threading.get_ident())
        return original(ctx)
    monkeypatch.setattr(human_world, '_input_plan', checked)
    return seen


def plan_and_stage(ctx):
    from leeroy_mind.nightly.pipeline import STAGES
    async def night():
        # planned with the pipeline's stage names, as NightRunner plans
        plan = await budget.plan_night(ctx, stages=frozenset(stage.name for stage in STAGES))
        await human_world.stage_human_world(ctx)
        return plan
    return run(night())


def test_counters_read_their_inputs_once_off_loop_with_unchanged_results(h, monkeypatch):
    busy_night(h)
    # A direct caller outside plan_night still gets the counts, read in place.
    in_place = {stage: budget.COUNTERS[stage](h.ctx()) for stage in ('follow', 'profile')}
    assert in_place == {'follow': 1, 'profile': 1}
    seen = watch_input_plan(monkeypatch)
    ctx = h.ctx()
    plan = run(budget.plan_night(ctx))
    assert {stage: plan['units'].get(stage, 0) for stage in ('follow', 'profile')} == in_place
    assert len(seen) == 1 and threading.get_ident() not in seen
    assert human_world.COUNTS not in ctx._memo  # the plan's reads never outlive it


def test_fresh_night_never_builds_inputs_on_loop(h, monkeypatch):
    busy_night(h)
    seen = watch_input_plan(monkeypatch)
    ctx = h.ctx(REPLIES, default=yes)
    plan = plan_and_stage(ctx)
    assert plan['units']['follow'] == 1 and plan['units']['profile'] == 1
    # once for every counter probe of the plan, once for the stage's frozen inputs
    assert len(seen) == 2 and threading.get_ident() not in seen
    assert ctx.done(human_world.STAGE, 'inputs') and not ctx.failures


def test_resumed_night_with_durable_plan_never_builds_inputs_on_loop(h, monkeypatch):
    busy_night(h)
    first = h.ctx(REPLIES, default=yes)
    run(human_world.stage_human_world(first))
    assert h.store.get_meta('nightly:human-world:inputs:' + first.night) is not None
    seen = watch_input_plan(monkeypatch)
    plan_and_stage(h.ctx(REPLIES, default=yes))          # a resume that plans again
    resumed = h.ctx(REPLIES, default=yes)
    run(human_world.stage_human_world(resumed))          # a resume reusing its stored plan
    assert len(seen) == 3 and threading.get_ident() not in seen
    assert not resumed.failures


def test_night_over_budget_never_builds_inputs_on_loop(h, monkeypatch):
    busy_night(h)
    monkeypatch.setitem(budget.COUNTERS, 'confide', lambda ctx: 100_000)
    h.clock.set(night_bounds(h.night, UTC)[1] - 3600)    # a tight budget: every degrade step probes
    seen = watch_input_plan(monkeypatch)
    ctx = h.ctx(REPLIES, default=yes)
    plan = plan_and_stage(ctx)
    assert 'extras' in plan['steps'] and plan['settings']['profile_per_night'] == 0
    assert plan['units']['follow'] == 1 and 'profile' not in plan['units']
    assert len(seen) == 2 and threading.get_ident() not in seen


def test_a_concurrent_attempts_durable_plan_wins(h, monkeypatch):
    live_night(h)
    reaction(h, 0)
    ctx = h.ctx()
    key = 'nightly:human-world:inputs:' + ctx.night
    durable = {'window': list(ctx.window), 'facts': [], 'reactions': []}
    original = night_reads.read_context
    async def racing(ctx, question):
        preview = await original(ctx, question)
        assert preview['reactions']
        h.store.set_meta(key, json.dumps(durable))       # another attempt froze its inputs first
        return preview
    monkeypatch.setattr(night_reads, 'read_context', racing)
    run(human_world.stage_human_world(ctx))
    assert json.loads(h.store.get_meta(key)) == durable
    assert table(h, 'lands') == [] and not ctx.failures


# -- the worker read itself (review M1, M5) -----------------------------------------------------

def test_cancel_between_short_statements_ends_the_reader_at_its_next(h):
    entered, finished, raised = threading.Event(), threading.Event(), []
    def question(store):
        entered.set()
        deadline = time.monotonic() + 10
        try:
            while time.monotonic() < deadline:     # mostly Python between tiny statements
                store.conn.execute('SELECT 1').fetchone()
        except sqlite3.OperationalError as error:
            raised.append(str(error))
        finally:
            finished.set()
    async def check():
        task = asyncio.create_task(read(h.store, question))
        assert await asyncio.to_thread(entered.wait, 2)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert await asyncio.to_thread(finished.wait, 2)
    run(check())
    assert raised == ['interrupted']


def test_worker_sql_keeps_its_speed_while_the_loop_is_busy(h):
    # The PR's progress handler took the GIL back every 1000 SQLite steps: with the loop thread
    # running Python, this 200k-row query took seconds instead of tens of milliseconds.
    done, took = threading.Event(), []
    def question(store):
        started = time.perf_counter()
        store.conn.execute('WITH RECURSIVE n(x) AS (VALUES(0) UNION ALL '
                           'SELECT x+1 FROM n WHERE x<200000) SELECT sum(x) FROM n').fetchone()
        took.append(time.perf_counter() - started)
        done.set()
    async def check():
        task = asyncio.create_task(read(h.store, question))
        await asyncio.sleep(0)
        spin_until = time.perf_counter() + 5
        while not done.is_set() and time.perf_counter() < spin_until:
            pass                                    # the loop thread busy in Python
        await task
    run(check())
    assert took[0] < 2.0


def test_reader_waits_on_a_busy_database_as_the_worker_reads_do(h):
    timeout = run(read(h.store, lambda store: store.conn.execute('PRAGMA busy_timeout').fetchone()[0]))
    assert timeout == 5000


def test_a_busy_read_is_retried_once_and_logged_as_a_code(h, caplog):
    calls = []
    def question(store):
        calls.append(store.conn)
        if len(calls) == 1:
            raise sqlite3.OperationalError('database is locked')
        return store.get_meta('human_guid')
    with caplog.at_level(logging.INFO, logger='leeroy_mind'):
        assert run(read(h.store, question)) == '1'
    assert len(calls) == 2 and calls[0] is not calls[1]
    assert [r.getMessage() for r in caplog.records
            if r.getMessage().startswith('storage_read')] == ['storage_read_retry: code=busy']


@pytest.mark.parametrize('message, attempts', [('database is locked', 2), ('database table is locked', 2),
                                               ('no such table: nope', 1)])
def test_a_read_fails_after_one_retry_or_at_once_when_not_transient(h, message, attempts, caplog):
    calls = []
    def question(store):
        calls.append(1)
        raise sqlite3.OperationalError(message)
    with caplog.at_level(logging.INFO, logger='leeroy_mind'), pytest.raises(sqlite3.OperationalError):
        run(read(h.store, question))
    assert len(calls) == attempts
    assert sum(r.getMessage().startswith('storage_read_retry') for r in caplog.records) == attempts - 1
