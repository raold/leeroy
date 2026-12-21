"""A GPU pause never ends one of the mind's supervised loops, and costs no queued thread.

Synthetic apps, a fake model and a fake bridge; no installed service or model is contacted.
"""
import asyncio
import json

import pytest

from conftest import run
from leeroy_mind.gpucontrol import KEY
from leeroy_mind.memory.threads import ClosedThread
from leeroy_mind.nightly.wiring import enable_borrow
from leeroy_mind.testing.fake_llm import script_from
from test_extract import SPEC, mk_lines
from test_gpu_pause import app_at

NOTHING = '{"memories":[],"overheard":null}'
RUN = 'rehearsal-1'


async def settle(turns=60):
    for _ in range(turns):
        await asyncio.sleep(0)


async def end(*tasks):
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


def ready(tmp_path, *, replies=(NOTHING,), **kw):
    app = app_at(tmp_path, **kw)
    enable_borrow(app)
    app.llm._script = script_from(replies)
    app.extract_budget_s = app.activity_budget_s = 0.05
    return app


def closed_thread(app):
    """A finished conversation of invented lines, pending as the tracker leaves it."""
    ids, _ = mk_lines(app.store, SPEC)
    tid = app.store.open_thread('guild', 0.0)
    app.store.close_thread(tid, app.clock.now(), 'pending')
    return ClosedThread(tid, 'guild', tuple(ids), 'silence')


async def photo(app):
    """An unsolicited photo under way: it holds the GPU, and live chat waits for it."""
    entered = asyncio.Event()

    async def render():
        async with app.arbiter.borrow('selfie_unsolicited:101'):
            entered.set()
            await asyncio.Event().wait()
    task = asyncio.create_task(render())
    await asyncio.wait_for(entered.wait(), 2)
    return task


async def pause(app, run_id=None):
    if run_id is None:
        reply = await app.gpu.action({'action': 'pause'})
    else:
        app.gpu.active_run = lambda: run_id
        reply = await app.gpu.action({'action': 'pause'}, run=run_id)
    assert reply['ok'] and app.gpu.paused
    app.arbiter.admin.calls.clear()


def quiet(app):
    """Nothing was asked of Ollama: no model request, and no load."""
    return not app.llm.calls and not app.arbiter.admin.calls


@pytest.mark.parametrize('run_id', [None, RUN])
@pytest.mark.parametrize('how', ['console', 'login', 'discord'])
def test_a_pause_while_extraction_waits_out_a_photo_is_waited_out(tmp_path, run_id, how):
    """2026-12-19: Free GPU, pressed while a photo held the GPU and a thread waited behind it, ended
    the extraction loop and the mind with it."""
    async def go():
        app = ready(tmp_path)
        rendering = await photo(app)
        thread = closed_thread(app)
        app._extract_queue.put_nowait(thread)
        worker = asyncio.create_task(app._extract_worker())
        try:
            await settle()
            await pause(app, run_id)
            await settle()
            assert not worker.done()
            assert quiet(app) and app._extract_queue._unfinished_tasks == 1
            assert app.store.thread_status(thread.thread_id) == 'pending'
            if how == 'login':
                await app.arbiter.acquire_live('human')
            elif how == 'console':
                await app.gpu.action({'action': 'resume'})
            else:
                app.gpu.resume_now(how)
            await asyncio.wait_for(app._extract_queue.join(), 2)
            assert app.store.thread_status(thread.thread_id) == 'extracted'
            assert len(app.llm.calls) == 1 and not worker.done()
        finally:
            await end(worker, rendering)
            await app.stop()
    run(go())


def test_a_pause_meeting_an_extraction_already_asking_costs_no_thread(tmp_path, caplog):
    """The photo came between the thread's admission and its model request, so the request itself
    waits for the GPU when the pause comes. The thread is kept for after the pause, not failed."""
    async def go():
        app = ready(tmp_path)
        admission, photos = app.engine.live_admission, []

        async def then_a_photo():
            await admission()
            if not photos:
                photos.append(await photo(app))
        app.engine.live_admission = then_a_photo
        thread = closed_thread(app)
        app._extract_queue.put_nowait(thread)
        worker = asyncio.create_task(app._extract_worker())
        try:
            await settle()
            assert photos and not app.llm.calls  # the request is parked behind the photo
            await pause(app)
            await settle()
            assert not worker.done() and quiet(app)
            assert app.store.thread_status(thread.thread_id) == 'pending'
            await app.gpu.action({'action': 'resume'})
            await asyncio.wait_for(app._extract_queue.join(), 2)
            assert app.store.thread_status(thread.thread_id) == 'extracted'
            assert len(app.llm.calls) == 1
            assert 'failed' not in caplog.text and 'crashed' not in caplog.text
        finally:
            await end(worker, *photos)
            await app.stop()
    run(go())


def test_everyone_waiting_on_the_photo_hears_the_pause_as_a_pause(tmp_path):
    """Two requests wait out one photo. Neither may read the pause as a model that failed to load."""
    from leeroy_mind.llm.client import GpuPaused

    async def go():
        app = ready(tmp_path)
        rendering = await photo(app)
        waits = [asyncio.create_task(app.live_borrow.wait()),
                 asyncio.create_task(app.engine.live_admission())]
        try:
            await settle()
            await pause(app)
            found = await asyncio.wait_for(asyncio.gather(*waits, return_exceptions=True), 2)
            assert [type(e) for e in found] == [GpuPaused, GpuPaused]
        finally:
            await end(rendering, *waits)
            await app.stop()
    run(go())


def test_a_live_model_that_fails_to_reload_never_ends_extraction(tmp_path, caplog):
    """The same exit without a pause: the photo is over, but the live model does not load."""
    async def go():
        app = ready(tmp_path)
        preload, failing = app.arbiter.admin.preload, True

        async def flaky(*args, **kw):
            if failing:
                raise OSError('invented failure')
            await preload(*args, **kw)
        app.arbiter.admin.preload = flaky
        rendering = await photo(app)
        thread = closed_thread(app)
        app._extract_queue.put_nowait(thread)
        worker = asyncio.create_task(app._extract_worker())
        try:
            await settle()
            app.arbiter.cancel_borrow('invented')
            await asyncio.gather(rendering, return_exceptions=True)
            await settle()
            await app.clock.advance(30)
            assert not worker.done() and not app.llm.calls
            assert app.store.thread_status(thread.thread_id) == 'pending'
            assert caplog.text.count('extraction_admission_failed') == 1  # said once, not each try
            failing = False
            await app.clock.advance(30)
            await asyncio.wait_for(app._extract_queue.join(), 2)
            assert app.store.thread_status(thread.thread_id) == 'extracted'
        finally:
            await end(worker, rendering)
            await app.stop()
    run(go())


def test_after_a_pause_extraction_waits_for_the_night_again(tmp_path):
    """The pause interrupted its request; by the time it ends a night may own the GPU, and a retry
    would load the live model beside the night's."""
    async def go():
        app = ready(tmp_path, replies=[NOTHING, NOTHING])
        app.llm._gate = asyncio.Event()
        thread = closed_thread(app)
        app._extract_queue.put_nowait(thread)
        worker = asyncio.create_task(app._extract_worker())
        over = asyncio.Event()
        try:
            await settle()
            assert app.llm.inflight == 1
            await pause(app)
            app.llm._gate = None
            app.nightly._task = asyncio.create_task(over.wait())  # the night's run
            await app.gpu.action({'action': 'resume'})
            await settle()
            assert len(app.llm.calls) == 1
            over.set()
            await asyncio.wait_for(app._extract_queue.join(), 2)
            assert len(app.llm.calls) == 2
            assert app.store.thread_status(thread.thread_id) == 'extracted'
        finally:
            over.set()
            await end(worker)
            await app.stop()
    run(go())


def test_stopping_while_paused_leaves_the_waiting_thread_for_the_next_start(tmp_path):
    async def go():
        app = ready(tmp_path)
        rendering = await photo(app)
        thread = closed_thread(app)
        app._extract_queue.put_nowait(thread)
        app._loops = {'extraction': asyncio.create_task(app._extract_worker())}
        status = app.store.thread_status
        seen = []
        close = app.store.close
        app.store.close = lambda: (seen.append(status(thread.thread_id)), close())
        await settle()
        await pause(app)
        await end(rendering)
        await asyncio.wait_for(app.stop(), 10)
        assert app._loops['extraction'].cancelled() and seen == ['pending'] and quiet(app)
    run(go())


async def never():
    await asyncio.Event().wait()


@pytest.mark.parametrize('held', [False, True])
def test_a_start_under_a_pause_keeps_every_loop_until_his_login(tmp_path, held):
    """No hello yet, so whether he is online is unknown. Paused since before the mind stopped, or
    (`held`) for another process's GPU run, whose hold outlasts his login."""
    from selfies.fakes import mind_app
    from test_gpu_pause import Admin

    async def go():
        app = mind_app(tmp_path, prepare=None if held else
                       lambda s: s.set_meta(KEY, json.dumps({'at': 1000.0})))
        app.arbiter.admin = Admin()
        enable_borrow(app)
        app.llm._script = script_from([NOTHING])
        app.extract_budget_s = app.activity_budget_s = 0.05
        app.bridge.run = never  # no bridge, so no hello
        if held:
            assert app.gpu.hold_for_run(RUN)
            app.gpu.gate.hold(True)
        thread = closed_thread(app)
        assert app.gpu.paused and app.hello is None
        app._extract_queue.put_nowait(thread)
        app._start_loops()
        try:
            await app.clock.advance(150)  # past the ticker, the embedder and two health checks
            assert [name for name, task in app._loops.items() if task.done()] == []
            assert quiet(app) and app.store.thread_status(thread.thread_id) == 'pending'
            await app.arbiter.acquire_live('human')
            if held:
                await settle()
                assert not app.gpu.paused and not app.llm.calls
                app.gpu.gate.hold(False)
            await asyncio.wait_for(app._extract_queue.join(), 2)
            assert app.store.thread_status(thread.thread_id) == 'extracted'
            assert [name for name, task in app._loops.items() if task.done()] == []
        finally:
            await app.stop()
    run(go())


def test_a_pause_behind_a_photo_keeps_every_loop(tmp_path):
    """All six supervised loops, each with work of its own, through a photo, a pause and a resume."""
    async def go():
        app = ready(tmp_path)
        app.bridge.run = never
        rendering = await photo(app)
        thread = closed_thread(app)
        app._extract_queue.put_nowait(thread)
        app._start_loops()
        try:
            await settle()
            await pause(app)
            await app.clock.advance(1000)  # past a stats line and many health checks
            assert [name for name, task in app._loops.items() if task.done()] == []
            assert quiet(app)
            await app.gpu.action({'action': 'resume'})
            await asyncio.wait_for(app._extract_queue.join(), 2)
            assert app.store.thread_status(thread.thread_id) == 'extracted'
            assert [name for name, task in app._loops.items() if task.done()] == []
        finally:
            await end(rendering)
            await app.stop()
    run(go())
