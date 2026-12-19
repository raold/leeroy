"""When the day's offline raid would fall due within a stretch of time ahead (OfflineRaids.due_within): the
same decision as `_due`, which logs offline_raid_waiting reason=gpu_paused while the GPU is paused, asked
ahead for a GPU run's "waits meanwhile" line. It reads only."""
from leeroy_mind.guild.offline import DAY_PREFIX
from leeroy_mind.guild.loot import _put
from leeroy_mind.protocol import Login, Logout
from .test_offline import setup  # noqa: F401  (fixture)
from .test_raid_night import _run_async, advance, setup as raid_setup  # noqa: F401  (fixture)


@_run_async
async def test_a_raid_due_now_is_due_at_once(setup):
    ports, _, controller = setup
    now = ports.clock.now()  # 14:00, inside the 13:00-18:00 window, and he was never seen
    assert controller.due_within(600) == now
    assert controller.due_within(0) == now


@_run_async
async def test_his_away_hour_puts_it_later_or_past_the_stretch(setup):
    ports, _, controller = setup
    ports.online = True
    await controller.on_login(Login(0, 1, True))
    await advance(ports, 60)
    ports.online = False
    await controller.on_logout(Logout(0, 1, True))
    left = ports.clock.now()
    assert controller.due_within(30 * 60) is None
    assert controller.due_within(61 * 60) == left + 3600
    ports.online = True
    assert controller.due_within(61 * 60) is None  # he is in game: nothing falls due


@_run_async
async def test_a_blocked_day_or_a_spent_quota_has_none_due(setup):
    ports, _, controller = setup
    day = ports.clock.local().date().isoformat()
    with ports.conn:
        _put(ports.conn, DAY_PREFIX + day, {"attempts": 0, "next_try": 0, "blocked": True})
    assert controller.due_within(3600) is None
    with ports.conn:
        _put(ports.conn, DAY_PREFIX + day, {"attempts": 0, "next_try": ports.clock.now() + 900,
                                            "blocked": False})
    assert controller.due_within(600) is None
    assert controller.due_within(901) == ports.clock.now() + 900


@_run_async
async def test_outside_the_window_it_waits_for_the_window(setup):
    ports, _, controller = setup
    await advance(ports, 4 * 3600 + 30 * 60)  # 18:30, past the window's end
    assert controller.due_within(6 * 3600) is None
    await advance(ports, 18 * 3600)  # 12:30 the next day
    start = ports.clock.now() + 30 * 60
    assert controller.due_within(3600) == start
