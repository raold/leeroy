"""The watchdog's expensive read paths must not execute on the event loop."""
import asyncio
import sqlite3
import threading

import pytest

from conftest import run
from leeroy_mind.eval.talk import unawareness
from leeroy_mind.nightly import human_world
from leeroy_mind.nightly.reads import read_context
from leeroy_mind.signals.stage import stage_signals
from leeroy_mind.storage.reads import read
from nightly.test_night_human_world import reaction, live_night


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
