"""Offline raids start on time: native names every unavailable roster member at once, and the planner replans
from the bench within a minute instead of a quarter hour per refusal. Replays of 2026-11-29 and 2026-11-30."""

import asyncio
from dataclasses import replace
from types import SimpleNamespace

from leeroy_mind.guild.offline import BUSY_RETRY_S, CAST_POLL_S, CAST_WAIT_S, HOLD_S, MAX_ATTEMPTS, RETRY_S
from leeroy_mind.guild.protocol import JobSkip, StartOfflineRaid
from leeroy_mind.guild.service import GuildLife
from leeroy_mind.protocol import Ack, AckUnavailable, parse_event
from .test_offline import event, setup  # noqa: F401  (fixture)
from .test_offline_replan import roster
from .test_raid_night import _run_async, advance, setup as raid_setup  # noqa: F401  (fixture)


# A start's tick takes time before its refusal (the binds read, GPU admission, the bridge round trip; 11-29's
# plan-to-refusal alone was 65 ms), and the service lane's sleep(1) overshoots a little each time (Windows timers).
# So a refusal's next_try (refusal + 60 s) lands just past the 60 s search tick: on 11-29 a driver_pending refused
# at 01:32:33.884 was planned at 01:34:33.960. These two make the replays meet that.
ACK_LATENCY_S = 0.5
LANE_SLEEP_S = 1.015


def answer(ports, script):
    """Answer the starts in turn: each entry is a function of the start command returning (ok, error, unavailable)."""
    pending, send = list(script), ports.send
    times = []

    async def answering(cmd):
        if not isinstance(cmd, StartOfflineRaid):
            return await send(cmd)
        times.append(ports.clock.now())
        ack = await send(cmd)
        await ports.clock.advance(ACK_LATENCY_S, step=ACK_LATENCY_S)
        if not pending:
            return ack
        ok, error, unavailable = pending.pop(0)(cmd)
        return Ack(ack.ts, ack.id, ok, error, tuple(AckUnavailable(g, code) for g, code in unavailable))

    ports.send = answering
    return times


async def run_minutes(ports, controller, minutes):
    for _ in range(minutes * 60):
        await advance(ports, 1)
        await controller.tick()


def members_of(cmd, count, avoid=()):
    """Roster members other than the leader and the loot officer."""
    return [g for g in cmd.members if g not in {cmd.leader_guid, cmd.loot_master_guid, *avoid}][:count]


class Gate:
    """The guild service's offline lane: GuildLife.offline_tick itself, with its 60 s search gate, called once a
    second as GuildLife._loop calls it."""

    def __init__(self, ports, offline):
        self.ports, self.offline = ports, offline
        self.app = SimpleNamespace(clock=ports.clock)
        self.raid_night = SimpleNamespace(active=False)
        self._last_offline = float("-inf")

    def _ready(self):
        return True

    def _available(self):
        return True

    async def run(self, seconds):
        end = self.ports.clock.now() + seconds
        while self.ports.clock.now() < end:
            await GuildLife.offline_tick(self)
            await self.ports.clock.advance(LANE_SLEEP_S, step=LANE_SLEEP_S)


def live_cast(ports):
    """get_cast through the port, its snapshot landing at once (the bridge read it, the app stored it)."""
    landed, asked = [0.0], []

    async def refresh():
        asked.append(ports.clock.now())
        landed[0] = ports.clock.now()

    ports.refresh_cast = refresh
    ports.cast_updated = lambda: landed[0]
    return asked


def instance_conflict(order, *, lists):
    """Native's start against bodies inside an instance: the error names the first of `order` it finds in the
    request (the night's order), and a native with the list also names every one of them."""
    def reply(cmd):
        requested = [cmd.leader_guid, *cmd.members]
        found = [g for g in order if g in requested]
        if not found:
            return True, "", []
        return False, f"in_instance:{found[0]}", [(g, "in_instance") for g in found] if lists else []
    return reply


def first_six(cmd):
    """2026-11-29's six inside his ICC copy, in the order native refused them: the leader (3112) and the loot
    master (1349) of the plan, then four more (2534, 363, 251, 1305)."""
    return [cmd.leader_guid, cmd.loot_master_guid, *members_of(cmd, 4)]


@_run_async
async def test_1129_his_icc_group_inside_including_both_leads_is_planned_around_in_two_minutes(setup):
    """2026-11-29: six of his raid-39 group were still inside ICC, the planned leader and loot master first.
    Native refused in_instance:<guid> one at a time and the planner waited a quarter hour after each, then a
    driver_pending: refused 00:02:08, planned 01:34:33, the first pull 92 minutes late. Through the guild
    service's own gate: native now lists all six on the first refusal, the replan a minute later replaces both
    leads from the bench, driver_pending costs another minute, and the raid goes 2 minutes after the first try."""
    ports, _, controller = setup
    asked = live_cast(ports)
    order = []
    refusals = [lambda cmd: order.extend(first_six(cmd)) or instance_conflict(order, lists=True)(cmd),
                lambda cmd: (False, "driver_pending", []), lambda cmd: (True, "", [])]
    times = answer(ports, refusals)
    await Gate(ports, controller).run(180)
    starts = [c for c in ports.sent if isinstance(c, StartOfflineRaid)]
    assert len(times) == 3 and all(RETRY_S < b - a <= RETRY_S + 2 for a, b in zip(times, times[1:]))
    assert times[-1] - times[0] <= 2 * (RETRY_S + 2)  # 92 minutes on the night
    assert controller._owned["phase"] == "accepted" and controller._day_state()["attempts"] == 3
    first, second, third = starts
    assert first.leader_guid == order[0] and first.loot_master_guid == order[1]
    assert second.leader_guid != order[0] and second.loot_master_guid != order[1]
    for later in (second, third):
        assert not set(order) & roster(later) and len(roster(later)) == 24   # 30 cast, 6 held out
    assert len(asked) == 3                       # a fresh cast snapshot before every plan, in the same tick


@_run_async
async def test_1129_an_older_native_naming_one_member_at_a_time_costs_a_minute_each(setup):
    """The same night against a worldserver without the list: one member per refusal, the leader and then the
    loot master first as on the night, but a minute each through the service gate, never a quarter hour: the
    eighth and last attempt of the day starts the raid 7 minutes after the first instead of 92."""
    ports, _, controller = setup
    live_cast(ports)
    order, named = [], []

    def one(cmd):
        if not order:
            order.extend(first_six(cmd))
        reply = instance_conflict(order, lists=False)(cmd)
        if not reply[0]:
            named.append(int(reply[1].rsplit(":", 1)[1]))
        return reply

    times = answer(ports, [one] * 6 + [lambda cmd: (False, "driver_pending", []), lambda cmd: (True, "", [])])
    await Gate(ports, controller).run(8 * 60)
    assert named == order                         # the leader, the loot master, then the other four
    assert len(times) == MAX_ATTEMPTS == 8 and times[-1] - times[0] <= 7 * (RETRY_S + 2)
    assert all(RETRY_S < b - a <= RETRY_S + 2 for a, b in zip(times, times[1:]))
    assert controller._owned["phase"] == "accepted" and not set(order) & roster(ports.sent[-1])


@_run_async
async def test_1130_too_few_with_dead_in_combat_and_pvp_skips_then_a_leader_in_a_bg(setup):
    """2026-11-30: three setup:grouping:too_few (dead, in_combat, in_flight and the reserves in_pvp), each named
    nobody and the same roster was sent 15 minutes later, then leader_unavailable:in_bg: 60 minutes lost. Now every
    skipped member is held out and the bench replans a minute later; the leader in a battleground is replaced by
    another tank a minute after that."""
    ports, _, controller = setup
    controller.cfg = replace(controller.cfg, offline_reserves=2)
    controller._features = frozenset({"offline_raid_reserves"})
    live_cast(ports)

    def in_bg(cmd):
        return False, "leader_unavailable:in_bg", [(cmd.leader_guid, "in_bg")]

    times = answer(ports, [lambda cmd: (True, "", []), in_bg, lambda cmd: (True, "", [])])
    gate = Gate(ports, controller)
    await gate.run(1)
    first = ports.sent[-1]
    reserves = list(first.reserves)
    assert len(reserves) == 2
    others = members_of(first, 6)
    dead, combat, flight = others[:3], others[3:5], others[5:]
    skipped = (*(JobSkip(g, "dead") for g in dead), *(JobSkip(g, "in_combat") for g in combat),
               *(JobSkip(g, "in_flight") for g in flight), *(JobSkip(g, "in_pvp") for g in reserves))
    await controller.on_job(event(controller, state="failed", stage="", reason="setup:grouping:too_few",
                                  guids=(), instance=0, skipped=skipped))
    failed_at = ports.clock.now()
    await gate.run(1)                             # the active run's tick finishes it
    unusable = {*others, *reserves}
    assert {g for g, _ in controller._day_state()["held"]} == unusable
    await gate.run(3 * 60)
    starts = [c for c in ports.sent if isinstance(c, StartOfflineRaid)]
    assert len(starts) == 3
    second, third = starts[1], starts[2]
    assert not unusable & (roster(second) | set(second.reserves))
    assert third.leader_guid != second.leader_guid and second.leader_guid not in roster(third)
    assert not unusable & roster(third)
    assert controller._owned["phase"] == "accepted"
    # Through the service gate, a minute between each try, never the quarter hour: on the night the first
    # too_few came at 00:02:58 and the raid was planned at 01:03:17; now it goes 2 minutes after the first.
    assert RETRY_S <= times[1] - failed_at <= RETRY_S + 2 and RETRY_S < times[2] - times[1] <= RETRY_S + 2


@_run_async
async def test_the_holds_are_not_a_days_exclusion(setup):
    ports, _, controller = setup
    answer(ports, [lambda cmd: (False, "leader_unavailable:dead", [(cmd.leader_guid, "dead")])])
    await controller.tick()
    tank = ports.sent[-1].leader_guid
    assert controller._busy()[0] == {tank}
    await advance(ports, HOLD_S - 1)
    assert controller._busy()[0] == {tank}
    await advance(ports, 1)
    assert controller._busy()[0] == set()     # free again for a later try the same day


async def settle():
    for _ in range(20):
        await asyncio.sleep(0)


@_run_async
async def test_planning_waits_in_the_same_tick_for_a_fresh_cast_snapshot(setup):
    """The stored cast's map is the last hello's: get_cast returns every online member's live map, and the tick
    waits for it to land, polling without blocking the loop (in_dungeon then sees the members still inside)."""
    ports, _, controller = setup
    asked, landed = [], [0.0]

    async def refresh():
        asked.append(ports.clock.now())

    ports.refresh_cast = refresh
    ports.cast_updated = lambda: landed[0]
    tick = asyncio.create_task(controller.tick())
    await settle()
    assert asked and not ports.sent and not tick.done()      # asked, waiting for the snapshot
    await ports.clock.advance(1, step=CAST_POLL_S)
    await settle()
    assert len(asked) == 1 and not ports.sent and not tick.done()
    landed[0] = ports.clock.now()
    ports.dungeon_set = {101}
    await ports.clock.advance(CAST_POLL_S, step=CAST_POLL_S)
    await asyncio.wait_for(tick, 2)
    assert len(ports.sent) == 1 and 101 not in roster(ports.sent[-1])


@_run_async
async def test_a_cast_snapshot_that_never_lands_plans_from_the_stored_one(setup):
    ports, _, controller = setup

    async def refresh():
        pass

    ports.refresh_cast = refresh
    ports.cast_updated = lambda: 0
    tick = asyncio.create_task(controller.tick())
    await settle()
    await ports.clock.advance(CAST_WAIT_S - 1, step=CAST_POLL_S)
    await settle()
    assert not ports.sent and not tick.done()
    await ports.clock.advance(1 + CAST_POLL_S, step=CAST_POLL_S)   # CAST_WAIT_S, to the next poll
    await asyncio.wait_for(tick, 2)
    assert len(ports.sent) == 1


@_run_async
async def test_the_service_gate_wakes_once_when_a_retry_falls_due(setup):
    """GuildLife.offline_tick searches for a new run once a minute, and once more exactly when the day's
    next_try passes, not every second after it."""
    ports, _, _ = setup
    start = ports.clock.now()
    ticks = []

    async def tick():
        ticks.append(ports.clock.now() - start)

    offline = SimpleNamespace(active=False, tick=tick, retry_at=lambda: start + 90)
    gate = Gate(ports, offline)
    for _ in range(200):
        await GuildLife.offline_tick(gate)
        await advance(ports, 1)
    assert ticks == [0, 60, 90, 150]


@_run_async
async def test_a_failed_cast_request_plans_from_the_stored_one(setup):
    ports, _, controller = setup

    async def refresh():
        raise RuntimeError("bridge down")

    ports.refresh_cast = refresh
    ports.cast_updated = lambda: 0
    await controller.tick()
    assert len(ports.sent) == 1


@_run_async
async def test_a_genuinely_too_small_cast_still_waits_the_quarter_hour(setup):
    ports, _, controller = setup
    ports.away_set = set(range(122, 131))       # 21 left: one refusal more and the 25-man minimum of 20 is not met
    answer(ports, [lambda cmd: (False, f"in_instance:{members_of(cmd, 1)[0]}",
                                [(g, "dead") for g in members_of(cmd, 2)])])
    await controller.tick()
    sent_at = ports.clock.now()
    await run_minutes(ports, controller, 14)
    assert len([c for c in ports.sent if isinstance(c, StartOfflineRaid)]) == 1
    # The replan a minute later found 19: it waits BUSY_RETRY_S, by which time the holds have lapsed.
    assert controller._day_state()["next_try"] == sent_at + RETRY_S + BUSY_RETRY_S
    await run_minutes(ports, controller, 2)
    assert len([c for c in ports.sent if isinstance(c, StartOfflineRaid)]) == 2


def test_an_ack_carries_every_unavailable_member_and_an_older_one_none():
    line = ('{"v":1,"type":"ack","ts":1,"id":"m1","ok":false,"error":"in_instance:3112",'
            '"unavailable":[{"guid":3112,"code":"in_instance"},{"guid":1101,"code":"dead"}]}')
    assert parse_event(line) == Ack(1, "m1", False, "in_instance:3112",
                                    (AckUnavailable(3112, "in_instance"), AckUnavailable(1101, "dead")))
    assert parse_event('{"v":1,"type":"ack","ts":1,"id":"m1","ok":true,"error":""}').unavailable == ()
    assert BUSY_RETRY_S == HOLD_S
