"""Offline raids start on time: native names every unavailable roster member at once, and the planner replans
from the bench within a minute instead of a quarter hour per refusal. Replays of 2026-11-29 and 2026-11-30."""

from dataclasses import replace

from leeroy_mind.guild.offline import BUSY_RETRY_S, CAST_WAIT_S, HOLD_S, RETRY_S
from leeroy_mind.guild.protocol import JobSkip, StartOfflineRaid
from leeroy_mind.protocol import Ack, AckUnavailable, parse_event
from .test_offline import event, setup  # noqa: F401  (fixture)
from .test_offline_replan import roster
from .test_raid_night import _run_async, advance, setup as raid_setup  # noqa: F401  (fixture)


def answer(ports, script):
    """Answer the starts in turn: each entry is a function of the start command returning (ok, error, unavailable)."""
    pending, send = list(script), ports.send
    times = []

    async def answering(cmd):
        if not isinstance(cmd, StartOfflineRaid):
            return await send(cmd)
        times.append(ports.clock.now())
        ack = await send(cmd)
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


@_run_async
async def test_1129_six_members_inside_his_icc_copy_are_replanned_around_in_one_minute(setup):
    """2026-11-29: six of his raid-39 group were still inside ICC; native refused in_instance:<guid> one at a time
    and each refusal waited 15 minutes: 00:02 to 01:17, the first pull 92 minutes late. Native now lists all six
    on the first refusal; the next plan, 60 s later, leaves every one of them out."""
    ports, _, controller = setup
    inside = []

    def refused(cmd):
        inside.extend(members_of(cmd, 6))
        return False, f"in_instance:{inside[0]}", [(g, "in_instance") for g in inside]

    times = answer(ports, [refused, lambda cmd: (True, "", [])])
    await controller.tick()
    assert len(ports.sent) == 1 and controller._owned["phase"] == "rejected"
    day = controller._day_state()
    assert sorted(g for g, _ in day["held"]) == sorted(inside) and "excluded" not in day
    await run_minutes(ports, controller, 2)
    assert len(times) == 2 and times[1] - times[0] == RETRY_S       # one replan, a minute later
    second = ports.sent[-1]
    assert not set(inside) & roster(second) and len(roster(second)) == 24  # 30 cast, 6 held out
    assert controller._owned["phase"] == "accepted"
    assert controller._day_state()["attempts"] == 2


@_run_async
async def test_1129_an_older_native_naming_one_member_at_a_time_costs_a_minute_each(setup):
    """The same night against a worldserver without the list: still one member per refusal, but a minute each,
    never a quarter hour."""
    ports, _, controller = setup
    named = []

    def one(cmd):
        guid = members_of(cmd, 1, named)[0]
        named.append(guid)
        return False, f"in_instance:{guid}", []

    times = answer(ports, [one] * 6 + [lambda cmd: (True, "", [])])
    await controller.tick()
    await run_minutes(ports, controller, 8)
    assert len(times) == 7 and all(b - a == RETRY_S for a, b in zip(times, times[1:]))
    assert controller._owned["phase"] == "accepted" and not set(named) & roster(ports.sent[-1])


@_run_async
async def test_1130_too_few_with_dead_in_combat_and_pvp_skips_then_a_leader_in_a_bg(setup):
    """2026-11-30: three setup:grouping:too_few (dead, in_combat, in_flight and the reserves in_pvp), each named
    nobody and the same roster was sent 15 minutes later, then leader_unavailable:in_bg: 60 minutes lost. Now every
    skipped member is held out and the bench replans a minute later; the leader in a battleground is replaced by
    another tank a minute after that."""
    ports, _, controller = setup
    controller.cfg = replace(controller.cfg, offline_reserves=2)
    controller._features = frozenset({"offline_raid_reserves"})

    def in_bg(cmd):
        return False, "leader_unavailable:in_bg", [(cmd.leader_guid, "in_bg")]

    times = answer(ports, [lambda cmd: (True, "", []), in_bg, lambda cmd: (True, "", [])])
    await controller.tick()
    first = ports.sent[-1]
    reserves = list(first.reserves)
    assert len(reserves) == 2
    others = members_of(first, 6)
    dead, combat, flight = others[:3], others[3:5], others[5:]
    skipped = (*(JobSkip(g, "dead") for g in dead), *(JobSkip(g, "in_combat") for g in combat),
               *(JobSkip(g, "in_flight") for g in flight), *(JobSkip(g, "in_pvp") for g in reserves))
    await controller.on_job(event(controller, state="failed", stage="", reason="setup:grouping:too_few",
                                  guids=(), instance=0, skipped=skipped))
    await controller.tick()
    failed_at = ports.clock.now()
    unusable = {*others, *reserves}
    assert {g for g, _ in controller._day_state()["held"]} == unusable
    await run_minutes(ports, controller, 3)
    starts = [c for c in ports.sent if isinstance(c, StartOfflineRaid)]
    assert len(starts) == 3
    second, third = starts[1], starts[2]
    assert not unusable & (roster(second) | set(second.reserves))
    assert third.leader_guid != second.leader_guid and second.leader_guid not in roster(third)
    assert not unusable & roster(third)
    assert controller._owned["phase"] == "accepted"
    # A minute between each try, never the quarter hour: the raid is sent 2 minutes after the failed setup.
    assert times[1] - failed_at == RETRY_S and times[2] - times[1] == RETRY_S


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


@_run_async
async def test_planning_waits_a_tick_for_a_fresh_cast_snapshot(setup):
    """The stored cast's map is the last hello's: get_cast returns every online member's live map, and the plan
    waits for it to land (in_dungeon then sees the members still inside an instance)."""
    ports, _, controller = setup
    asked, landed = [], [0.0]

    async def refresh():
        asked.append(ports.clock.now())

    ports.refresh_cast = refresh
    ports.cast_updated = lambda: landed[0]
    await controller.tick()
    assert asked and not ports.sent                     # asked, nothing planned yet
    await advance(ports, 1)
    await controller.tick()
    assert len(asked) == 1 and not ports.sent           # not landed yet: still waiting
    landed[0] = ports.clock.now()
    ports.dungeon_set = {101}
    await advance(ports, 1)
    await controller.tick()
    assert len(ports.sent) == 1 and 101 not in roster(ports.sent[-1])


@_run_async
async def test_a_cast_snapshot_that_never_lands_plans_from_the_stored_one(setup):
    ports, _, controller = setup

    async def refresh():
        pass

    ports.refresh_cast = refresh
    ports.cast_updated = lambda: 0
    await controller.tick()
    await advance(ports, CAST_WAIT_S - 1)
    await controller.tick()
    assert not ports.sent
    await advance(ports, 1)
    await controller.tick()
    assert len(ports.sent) == 1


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
