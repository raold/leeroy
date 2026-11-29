import threading
import asyncio

from conftest import run
from culture.test_bots import make_app, since, announcement, posts
from leeroy_mind.culture import bots


def test_firsts_query_runs_off_loop(h, tmp_path, monkeypatch):
    app, server = make_app(h, tmp_path)
    since(h)
    main, seen = threading.get_ident(), []
    original = bots._firsts
    def checked(conn, context):
        seen.append(threading.get_ident())
        assert conn is not app.store.conn
        yield from original(conn, context)
    monkeypatch.setitem(bots.SOURCES, 'firsts', checked)
    run(server.tick(app.clock.now()))
    assert seen and main not in seen


def test_close_during_read_posts_nothing_and_keeps_work_pending(h, tmp_path, monkeypatch):
    app, server = make_app(h, tmp_path)
    since(h)
    announcement(h)
    entered, release = threading.Event(), threading.Event()
    original = bots.due_posts
    def held(conn, context):
        result = original(conn, context)
        entered.set()
        assert release.wait(2)
        return result
    async def check():
        with monkeypatch.context() as patch:
            patch.setattr(bots, 'due_posts', held)
            task = asyncio.create_task(server.tick(app.clock.now()))
            assert await asyncio.to_thread(entered.wait, 2)
            await server.close()
            release.set()
            await task
        assert posts(h) == []
        reopened = bots.ServerBots(app, server.config)
        await reopened.tick(app.clock.now())
        assert len(posts(h, 'firsts')) == 1
    run(check())
