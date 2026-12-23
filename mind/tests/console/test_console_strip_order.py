"""The status strip's order (#731 item 3): one epoch per console process and a sequence bumped for each pushed
change, so the page can tell a reply that took its strip before a newer push (a Mind-tab health read still out
when the push came) from a restarted console, whose sequence starts again."""
import asyncio
from contextlib import suppress

from conftest import run
from console.rig import events, http, make_app


def test_each_pushed_change_bumps_the_sequence_and_every_strip_carries_the_last_one(tmp_path):
    app = make_app(tmp_path)
    told = []
    app.broadcast = lambda kind, d: told.append((kind, d))
    first = app.strip()
    epoch = first["epoch"]
    assert isinstance(epoch, str) and epoch and first["seq"] == 0
    app._publish_status()
    assert [(kind, d["epoch"], d["seq"]) for kind, d in told] == [("status", epoch, 1)]
    app._publish_status()  # nothing changed: no push and no bump
    assert len(told) == 1 and app.strip()["seq"] == 1
    app.s.voice_enabled = not app.s.voice_enabled
    app._publish_status()
    assert [(kind, d["seq"]) for kind, d in told[1:]] == [("status", 2)]
    assert told[-1][1]["voice"]["enabled"] is app.s.voice_enabled
    # A reply built now (health, the snapshot, /api/state) carries the last push's number.
    assert (app.strip()["epoch"], app.strip()["seq"]) == (epoch, 2)


def test_a_restarted_console_has_a_new_epoch_and_starts_its_sequence_again(tmp_path):
    old, new = make_app(tmp_path), make_app(tmp_path)
    old.broadcast = new.broadcast = lambda kind, d: None
    for _ in range(3):
        old.s.voice_enabled = not old.s.voice_enabled
        old._publish_status()
    assert old.strip()["seq"] == 3
    assert new.strip()["epoch"] != old.strip()["epoch"] and new.strip()["seq"] == 0


def test_the_snapshot_and_the_health_reply_carry_the_epoch_and_sequence(tmp_path):
    async def go():
        app = make_app(tmp_path)
        await app.start()
        try:
            [(kind, snap)] = await events(app, count=1)
            assert kind == "snapshot" and snap["status"]["epoch"] == app.strip()["epoch"]
            assert isinstance(snap["status"]["seq"], int)
            health = (await http(app, "GET", "/api/health")).json()
            assert health["strip"]["epoch"] == app.strip()["epoch"]
            assert 0 <= health["strip"]["seq"] <= app.strip()["seq"]
        finally:
            await app.close()
    run(go())


async def started(tmp_path):
    """A started console whose pushes are recorded, without its status loop, whose refresh would push a change
    itself and hide what a read does: (app, told)."""
    app = make_app(tmp_path)
    told, broadcast = [], app.broadcast
    def record(kind, d):
        told.append((kind, d))
        broadcast(kind, d)
    app.broadcast = record
    await app.start()
    loop = next(t for t in app._tasks if t.get_name() == "console-status")
    loop.cancel()
    with suppress(asyncio.CancelledError):
        await loop
    return app, told


def test_a_health_reply_keeps_the_strip_and_sequence_it_took_before_a_push_during_its_read(tmp_path):
    # The race itself: the voice switch flips and is pushed while the health read waits on the mind. Its reply
    # must carry the older strip with the number before that push, never the push's number with older content.
    async def go():
        app, told = await started(tmp_path)
        old = app.s.voice_enabled
        async def mind_status():
            app.s.voice_enabled = not old
            app._publish_status()
            return {"ok": False, "error": "x"}
        app._mind_status = mind_status
        try:
            health = (await http(app, "GET", "/api/health")).json()
            pushed = next(d for kind, d in told if kind == "status" and d["voice"]["enabled"] is not old)
            assert health["strip"]["epoch"] == pushed["epoch"]
            assert health["strip"]["seq"] == pushed["seq"] - 1
            assert health["strip"]["voice"]["enabled"] is old
            state = (await http(app, "GET", "/api/state")).json()
            assert state["status"]["epoch"] == pushed["epoch"] and state["status"]["seq"] >= pushed["seq"]
        finally:
            await app.close()
    run(go())


def test_a_health_read_pushes_a_change_it_would_show_before_taking_its_strip(tmp_path):
    # A change not yet pushed (a refresh between its reads, say) is pushed by the health read, so its strip is
    # the pushed strip of its number and an equal number means the same content.
    async def go():
        app, told = await started(tmp_path)
        try:
            app._publish_status()
            app.s.voice_enabled = not app.s.voice_enabled
            health = (await http(app, "GET", "/api/health")).json()
            pushed = next((d for kind, d in told
                           if kind == "status" and d["voice"]["enabled"] is app.s.voice_enabled), None)
            assert pushed is not None, "the change was never pushed"
            assert health["strip"]["seq"] == pushed["seq"]
            assert health["strip"]["voice"] == pushed["voice"]
        finally:
            await app.close()
    run(go())
