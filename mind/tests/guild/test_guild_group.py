"""His own `.playerbots bot addN` group: a raid it takes into a known raid instance counts like a
called raid night, and a group he built himself is never disbanded by the mind."""

import random

import pytest

from leeroy_mind.guild.config import GuildConfig
from leeroy_mind.guild.loot import _get, _put
from leeroy_mind.guild.store import end_raid, new_raid
from leeroy_mind.guild.protocol import (ClearLockout, FormRaid, GuildGroup, GuildGroupAdd, JobSkip, RaidControl,
                                        SetLootMaster, Summon)
from leeroy_mind.guild.raid_night import FORMED_GROUP_KEY, RaidNight, State
from leeroy_mind.protocol import Boss, Group, Login, Logout, Zone

from .fakes import job, member
from .test_raid_night import _run_async, advance, controls, form, running, setup  # noqa: F401


GROUP = tuple(range(101, 125))  # 24 guild members: tanks, healers and damage, officers among them
# mod-leeroy's HandleSummon: a summon with a member still on the way completes 60 s after the server handled the
# command, on the first world tick past that deadline (RaidAssembly.cpp, TickSummons).
NATIVE_SUMMON_DEADLINE_S = 60.0


def group_event(ports, *, reason="entered", map=631, instance_id=77, difficulty=1, members=GROUP, size=25,
                roles=None):
    roles = roles or {}
    return GuildGroup(ts=int(ports.clock.now() * 1000), reason=reason, size=size, leader_guid=1, raid=True,
                      map=map, instance_id=instance_id, difficulty=difficulty,
                      added=tuple(GuildGroupAdd(g, roles.get(g, "damage")) for g in members) if reason == "built" else (),
                      members=tuple(members))


async def logged_in(setup):
    ports, _, night = setup
    await night.on_login(Login(0, 1, True))
    await night.tick()
    return night


async def adopted(setup, **fields):
    ports, _, night = setup
    await logged_in(setup)
    await night.on_zone(Zone(0, 1, 4812, "Icecrown Citadel"))
    await night.on_guild_group(group_event(ports, **fields))
    await night.tick()
    await night.tick()
    return night


def records(ports, raid_key="icc"):
    return ports.conn.execute("SELECT raid_id,size,heroic,offline,lead_guid,ended,outcome FROM guild_raid "
                              "WHERE raid_key=? ORDER BY raid_id", (raid_key,)).fetchall()


def attendance(ports, raid_id):
    return {g: s for g, s in ports.conn.execute("SELECT guid,status FROM guild_attendance WHERE raid_id=?",
                                                (raid_id,))}


def summoned(*, instance_id=77, missing=()):
    """The server's inside summon: everyone arrives in that instance but the missing."""
    return lambda command: job("summon", "done", guids=tuple(g for g in command.guids if g not in missing),
                               skipped=tuple(JobSkip(g, "timeout") for g in command.guids if g in missing),
                               instance_id=instance_id)


def ledger(ports, raid_id, reason):
    return sorted(g for (g,) in ports.conn.execute("SELECT guid FROM dkp_ledger WHERE raid_id=? AND reason=?",
                                                   (raid_id, reason)))


@_run_async
async def test_his_group_in_a_raid_opens_one_record_like_a_called_raid(setup):
    ports, _, night = setup
    await adopted(setup)
    assert night.state is State.RUNNING and night.run.lead_is_human and night.run.human_in_raid
    # Arrival is proved inside his copy first, then the loot master; nothing is formed, cleared or disbanded.
    assert [type(c) for c in ports.sent] == [Summon, SetLootMaster]
    summon, loot = ports.sent
    assert (summon.where, summon.map_id, set(summon.guids), summon.summon_human) == ("inside", 631, set(GROUP), False)
    assert (loot.member_guid, loot.looter_guid) == (1, 104)
    [(raid_id, size, heroic, offline, lead, ended, _)] = records(ports)
    assert (size, heroic, offline, lead, ended) == (25, 0, 0, 1, None)
    assert attendance(ports, raid_id) == {g: "raided" for g in (*GROUP, 1)}
    assert ledger(ports, raid_id, "attendance") == sorted((*GROUP, 1))
    assert night.session.ctx.instance_id == 77 and night.run.plan.bench == []
    assert ports.leads[-1] == 1

    # Entering again, or another fill of the same group, opens nothing new.
    await night.on_guild_group(group_event(ports))
    await night.on_guild_group(group_event(ports, reason="built"))
    await night.tick()
    assert len(records(ports)) == 1 and [type(c) for c in ports.sent] == [Summon, SetLootMaster]

    # Kills pay DKP as a called raid's do.
    await night.on_boss(Boss(int(ports.clock.now() * 1000), 631, 77, 0, "Lord Marrowgar", "killed", (1, *GROUP)))
    await night.tick()
    assert night.session.kills == 1
    assert ledger(ports, raid_id, "kill") == sorted((*GROUP, 1))


@_run_async
async def test_only_members_who_arrive_inside_count(setup):
    ports, _, night = setup
    # 104 (the DKP officer) and 120 are still outside when the summon's time runs out.
    ports.jobs["summon"].append(summoned(missing=(104, 120)))
    await adopted(setup)
    arrived = set(GROUP) - {104, 120}
    [(raid_id, *_)] = records(ports)
    assert attendance(ports, raid_id) == {g: "raided" for g in (*arrived, 1)}
    assert ledger(ports, raid_id, "attendance") == sorted((*arrived, 1))
    assert set(night.run.plan.members) == arrived
    assert night.run.plan.loot_guid in arrived and night.run.plan.tank_guid in arrived
    assert ports.sent[1].looter_guid == night.run.plan.loot_guid


def native_timing(ports, *, lag_s):
    """The fixture's summon results, delivered as the server times one that someone never finishes. The mind's
    wait starts at the ack, which takes the bridge's control lane and is resolved in the mind's reader; the
    completion leaves after native's deadline in the event lane, behind queued events, and reaches the waiter
    through the mind's serial dispatcher, lag_s later than the ack's own trip took. A wait that has ended by then
    gets nothing: its mailbox entry is gone, so the late completion is dropped."""
    scripted = ports.wait_job

    async def wait_job(cmd_id, timeout_s):
        result = await scripted(cmd_id, timeout_s)
        late = result is not None and any(skip.reason == "timeout" for skip in result.skipped)
        return None if late and timeout_s < NATIVE_SUMMON_DEADLINE_S + lag_s else result
    ports.wait_job = wait_job


@pytest.mark.parametrize("lag_s", [0.05, 2.0])  # one world tick; a busy dispatcher
@_run_async
async def test_a_member_who_never_arrives_does_not_cost_the_others_their_record(setup, lag_s):
    ports, _, night = setup
    native_timing(ports, lag_s=lag_s)
    ports.jobs["summon"].append(summoned(missing=(120,)))
    await adopted(setup)
    arrived = set(GROUP) - {120}
    [(raid_id, *_)] = records(ports)
    assert attendance(ports, raid_id) == {g: "raided" for g in (*arrived, 1)}
    assert set(night.run.plan.members) == arrived


@pytest.mark.parametrize("result", [
    summoned(instance_id=78),                                     # another copy than his
    summoned(missing=GROUP),                                      # nobody got in
    lambda command: job("summon", "failed", guids=(), skipped=tuple(JobSkip(g, "offline") for g in command.guids),
                        instance_id=77),
    lambda command: None,                                         # no completion
])
@_run_async
async def test_no_record_without_proved_arrival_in_his_instance(setup, result):
    ports, _, night = setup
    ports.jobs["summon"].append(result)
    await adopted(setup)
    assert records(ports) == [] and night.run is None
    assert night.state is State.WAITING_CALL and not night.active
    assert [type(c) for c in ports.sent] == [Summon]


@pytest.mark.parametrize(("difficulty", "size", "heroic"), [(0, 10, 0), (1, 25, 0), (2, 10, 1), (3, 25, 1)])
@_run_async
async def test_size_and_heroic_come_from_the_instance_difficulty(setup, difficulty, size, heroic):
    ports, _, night = setup
    await adopted(setup, difficulty=difficulty, members=GROUP[:size - 1])
    [(_, recorded_size, recorded_heroic, *_)] = records(ports)
    assert (recorded_size, recorded_heroic) == (size, heroic)


@pytest.mark.parametrize("fields", [
    {"map": 574, "difficulty": 0},          # Utgarde Keep: a 5-man, no DKP there
    {"map": 571, "instance_id": 0},         # Northrend itself
    {"map": 603, "difficulty": 2},          # Ulduar has no heroic difficulty
    {"difficulty": 7},                      # not a raid difficulty
    {"instance_id": 0},
    {"members": GROUP, "difficulty": 0},    # 24 members do not fit a 10-man
    {"members": (102, 104, 108, 109, 110)},  # no tank among them
])
@_run_async
async def test_no_record_outside_a_known_raid_or_for_a_group_that_cannot_raid_it(setup, fields):
    ports, _, night = setup
    await logged_in(setup)
    await night.on_guild_group(group_event(ports, **fields))
    await night.tick()
    await night.tick()
    assert records(ports) == [] and records(ports, "ulduar") == []
    assert night.state is State.WAITING_CALL and night.run is None and not night.active
    assert ports.sent == []
    # The raid call still goes out later as on any night.
    await advance(ports, 120)
    await night.tick()
    assert night.state is State.CALLED


FERAL_GROUP = (102, 111, 112, 104, 108, 109, 110, 130)  # healers and damage, no protection warrior; 130 is feral


async def feral_group(setup, *fills):
    """His add10 group whose tank slot the server filled with 130, a feral whose persona raid role is melee
    (native counts a feral by bear form or Thick Hide, the mind by the persona): each fill's (members, roles)
    first, then he takes the group into ICC 10."""
    ports, _, night = setup
    ports.members[130] = member(130, "M130", 11, 1)
    await logged_in(setup)
    for members, roles in fills:
        await night.on_guild_group(group_event(ports, reason="built", map=571, instance_id=0, difficulty=0,
                                               members=members, size=10, roles=roles))
    await night.on_zone(Zone(0, 1, 4812, "Icecrown Citadel"))
    await night.on_guild_group(group_event(ports, difficulty=0, members=FERAL_GROUP, size=10))
    await night.tick()
    await night.tick()
    return night


@_run_async
async def test_a_tank_his_add_command_picked_is_his_raids_tank(setup):
    ports, _, night = setup
    await feral_group(setup, (FERAL_GROUP, {130: "tank", 102: "healer", 111: "healer", 112: "healer"}))
    [(raid_id, size, *_)] = records(ports)
    assert size == 10 and night.state is State.RUNNING
    assert night.run.plan.tank_guid == 130
    assert attendance(ports, raid_id) == {g: "raided" for g in (*FERAL_GROUP, 1)}


@pytest.mark.parametrize("fills", [
    [(FERAL_GROUP, {130: "damage"})],                                  # the server picked 130 as damage
    [(FERAL_GROUP, {130: "tank"}), ((102, 111, 112, 104, 108), {})],   # 130 left the group the add command built
])
@_run_async
async def test_only_a_tank_pick_in_his_group_counts_as_a_tank(setup, fills):
    ports, _, night = setup
    await feral_group(setup, *fills)
    assert records(ports) == [] and night.run is None
    assert not any(isinstance(c, Summon) for c in ports.sent)


@_run_async
async def test_a_raid_night_the_mind_forms_keeps_its_own_tank_rule(setup):
    ports, _, night = setup
    ports.members[130] = member(130, "M130", 11, 1)
    for guid in (101, 103, 105, 106, 107):  # every protection warrior is offline
        ports.members[guid] = member(guid, ports.members[guid].name, 1, 2, online=False)
    await logged_in(setup)
    await night.on_guild_group(group_event(ports, reason="built", map=571, instance_id=0, difficulty=0,
                                           members=(130,), size=10, roles={130: "tank"}))
    night.state, night._call_deadline = State.CALLED, ports.clock.now() + 600
    await form(setup)
    assert records(ports) == [] and ports.sent == []
    assert night.state is State.ENDED


@_run_async
async def test_a_called_raid_is_never_doubled(setup):
    ports, _, night = setup
    await running(setup)
    sent = len(ports.sent)
    [(raid_id, *_)] = records(ports)
    await night.on_guild_group(group_event(ports))
    await night.on_guild_group(group_event(ports, instance_id=92))
    await night.tick()
    assert [row[0] for row in records(ports)] == [raid_id] and len(ports.sent) == sent
    assert night.session.raid_id == raid_id


@_run_async
async def test_it_ends_when_his_group_breaks_up_and_his_group_is_never_disbanded(setup):
    ports, _, night = setup
    await adopted(setup)
    [(raid_id, *_)] = records(ports)
    # Members leaving one by one do not end it; the group breaking up does.
    await night.on_group(Group(0, 1, True, (1, *GROUP[:3])))
    assert night.state is State.RUNNING
    await night.on_group(Group(0, 0, False, ()))
    assert night.state is State.ENDED
    await night.tick()
    [(_, _, _, _, _, ended, outcome)] = records(ports)
    assert ended is not None and outcome == "disbanded"
    # Not after the raid, at logout, five minutes on or at his next login.
    await night.on_logout(Logout(0, 1, True))
    await advance(ports, 400)
    await night.tick()
    await night.on_login(Login(0, 1, True))
    await night.tick()
    assert controls(ports, "disband") == []
    # One record per instance: the same copy again is not a new raid; a fresh copy is.
    await night.on_guild_group(group_event(ports))
    await night.tick()
    assert len(records(ports)) == 1 and night.state is State.WAITING_CALL
    ports.jobs["summon"].append(summoned(instance_id=93))
    await night.on_guild_group(group_event(ports, instance_id=93))
    await night.tick()
    assert len(records(ports)) == 2 and night.state is State.ASSEMBLING


@_run_async
async def test_leaving_the_instance_ends_it_as_a_called_raid_ends(setup):
    ports, _, night = setup
    await adopted(setup)
    await night.on_zone(Zone(0, 1, 4395, "Dalaran"))
    await advance(ports, 599)
    await night.tick()
    assert night.state is State.RUNNING
    await advance(ports, 2)
    await night.tick()
    assert night.state is State.ENDED
    [(_, _, _, _, _, ended, outcome)] = records(ports)
    assert ended is not None and outcome == "called"
    assert controls(ports, "disband") == []


@_run_async
async def test_only_a_group_the_mind_formed_is_disbanded_at_login(setup):
    ports, armory, night = setup
    await form(setup)
    assert _get(ports.conn, FORMED_GROUP_KEY) is True
    before = len(controls(ports, "disband"))
    # A restarted mind still knows its raid group stood and clears it at his login.
    restarted = RaidNight(ports, GuildConfig(), armory, random.Random(7))
    await restarted.on_login(Login(0, 1, True))
    await restarted.tick()
    assert len(controls(ports, "disband")) == before + 1 and _get(ports.conn, FORMED_GROUP_KEY) is None
    again = RaidNight(ports, GuildConfig(), armory, random.Random(7))
    await again.on_login(Login(0, 1, True))
    await again.tick()
    assert len(controls(ports, "disband")) == before + 1


@_run_async
async def test_an_offline_no_group_keeps_the_formed_group_for_his_next_login(setup):
    ports, _, night = setup
    await form(setup)
    await night.on_logout(Logout(0, 1, True))
    ports.online = False
    ports.acks["raid_control"].append((False, "no_group"))
    await advance(ports, 301)
    await night.tick()
    assert _get(ports.conn, FORMED_GROUP_KEY) is True
    ports.online = True
    await night.on_login(Login(0, 1, True))
    await night.tick()
    assert controls(ports, "disband")[-1].action == "disband" and _get(ports.conn, FORMED_GROUP_KEY) is None


@_run_async
async def test_building_his_own_group_takes_it_over_from_the_mind(setup):
    ports, _, night = setup
    await logged_in(setup)
    with ports.conn:
        _put(ports.conn, FORMED_GROUP_KEY, True)
    await night.on_guild_group(group_event(ports, reason="built", map=571, instance_id=0, difficulty=0))
    assert _get(ports.conn, FORMED_GROUP_KEY) is None
    await night.on_logout(Logout(0, 1, True))
    await advance(ports, 400)
    await night.tick()
    await night.on_login(Login(0, 1, True))
    await night.tick()
    assert controls(ports, "disband") == []
    assert not any(isinstance(c, (FormRaid, ClearLockout, Summon, RaidControl)) for c in ports.sent)
    assert night.state is State.WAITING_CALL


@_run_async
async def test_someone_elses_or_an_offline_owners_group_is_ignored(setup):
    ports, _, night = setup
    await logged_in(setup)
    other = group_event(ports)
    await night.on_guild_group(GuildGroup(other.ts, other.reason, other.size, 2, other.raid, other.map,
                                          other.instance_id, other.difficulty, other.added, other.members))
    await night.on_logout(Logout(0, 1, True))
    await night.on_guild_group(group_event(ports))
    await night.tick()
    assert records(ports) == [] and ports.sent == []


@_run_async
async def test_a_member_he_named_calls_his_groups_raid_while_he_drives_it(setup):
    """raidlead: the member he named to lead his group is the raid's lead (its record, the talk's
    lead), while he still drives it: no ready check, no countdown, no dungeon-clear."""
    ports, _, night = setup
    ports.designated_lead = lambda: 103
    await adopted(setup)
    run = night.run
    assert night.state is State.RUNNING and run.lead_is_human and run.plan.lead_guid == 103
    [(raid_id, size, heroic, offline, lead, ended, _)] = records(ports)
    assert lead == 103 and ended is None
    assert ports.leads[-1] == 103
    assert [type(c) for c in ports.sent] == [Summon, SetLootMaster]
    for _ in range(3):
        await advance(ports, 60)
        await night.tick()
    assert not any(isinstance(c, RaidControl) for c in ports.sent)
    assert night.console_refusal("start") == "you lead tonight: dungeon-clear runs only under a bot lead"
    # her raid because he named her is no raid night the mind led: the rotation never sees it (P3-9)
    from leeroy_mind.guild.store import NAMED_LEAD_KEY, last_led
    assert _get(ports.conn, NAMED_LEAD_KEY.format(raid_id=raid_id)) == 103
    assert 103 not in last_led(ports.conn)


@_run_async
async def test_a_named_lead_outside_the_raid_leaves_him_its_lead(setup):
    ports, _, night = setup
    ports.designated_lead = lambda: 999
    await adopted(setup)
    assert night.run.lead_is_human and night.run.plan.lead_guid == 1
    [(raid_id, *_)] = records(ports)
    from leeroy_mind.guild.store import NAMED_LEAD_KEY
    assert _get(ports.conn, NAMED_LEAD_KEY.format(raid_id=raid_id)) is None


def not_raided(ports, raid_id):
    return _get(ports.conn, f"guild:raid:{raid_id}:not-raided") is True


@_run_async
async def test_his_group_led_into_a_fresh_copy_takes_its_raid_there(setup):
    """Raid 26, 2026-11-25: his add10 entered Ulduar 618 and the raid was bound there; 15 minutes later he
    unbound, filled to 25 and led the group into 635, where four bosses died. The record stayed on 618, so
    every kill and drop in 635 was dropped (kills 0). His group's raid follows it into the new copy."""
    ports, _, night = setup
    await adopted(setup)
    [(old, *_)] = records(ports)
    await night.on_zone(Zone(0, 1, 4395, "Dalaran"))
    await advance(ports, 300)
    await night.tick()
    assert night.state is State.RUNNING and night.session.raid_id == old
    ports.jobs["summon"].append(summoned(instance_id=92))
    await night.on_zone(Zone(0, 1, 4812, "Icecrown Citadel"))
    await night.on_guild_group(group_event(ports, instance_id=92))
    await night.tick()
    await night.tick()
    [(_, *_, ended, outcome), (new, *_, new_ended, _)] = records(ports)
    # The copy left before any fight was no raid: its attendance is taken back and paid once, in the new copy.
    assert ended is not None and outcome == "new_instance" and not_raided(ports, old)
    assert attendance(ports, old) == {} and ledger(ports, old, "attendance") == []
    assert new_ended is None and night.session.raid_id == new and night.session.ctx.instance_id == 92
    assert attendance(ports, new) == {g: "raided" for g in (*GROUP, 1)}
    assert [type(c) for c in ports.sent] == [Summon, SetLootMaster, Summon, SetLootMaster]
    assert set(ports.sent[2].guids) == set(GROUP) and ports.sent[2].where == "inside"

    # Kills in the new copy count; the old copy's evidence belongs to nobody now.
    now = int(ports.clock.now() * 1000)
    await night.on_boss(Boss(now, 631, 77, 0, "", "killed", (1, *GROUP)))
    await night.on_boss(Boss(now, 631, 92, 1, "", "killed", (1, *GROUP)))
    await night.tick()
    assert night.session.kills == 1
    assert ledger(ports, new, "kill") == sorted((*GROUP, 1)) and ledger(ports, old, "kill") == []


@_run_async
async def test_a_raid_that_fought_keeps_its_record_when_his_group_moves_on(setup):
    ports, _, night = setup
    await adopted(setup)
    [(old, *_)] = records(ports)
    await night.on_boss(Boss(int(ports.clock.now() * 1000), 631, 77, 0, "", "killed", (1, *GROUP)))
    await night.tick()
    ports.jobs["summon"].append(summoned(instance_id=92))
    await night.on_guild_group(group_event(ports, instance_id=92))
    await night.tick()
    await night.tick()
    [(_, *_, ended, outcome), (new, *_)] = records(ports)
    assert ended is not None and outcome == "new_instance" and not not_raided(ports, old)
    assert ledger(ports, old, "attendance") == sorted((*GROUP, 1)) and ledger(ports, old, "kill") == sorted((*GROUP, 1))
    assert night.session.raid_id == new and night.session.ctx.instance_id == 92
    assert ledger(ports, new, "attendance") == sorted((*GROUP, 1))


@_run_async
async def test_a_copy_that_already_has_a_record_takes_nothing_over(setup):
    ports, _, night = setup
    await adopted(setup)
    ports.jobs["summon"].append(summoned(instance_id=92))
    await night.on_guild_group(group_event(ports, instance_id=92))
    await night.tick()
    await night.tick()
    [_, (new, *_)] = records(ports)
    sent = len(ports.sent)
    # Back into 77, which has its (voided) record: no third record, and the raid in 92 goes on.
    await night.on_guild_group(group_event(ports, instance_id=77))
    # Not a raid instance, or a mode the raid has not: nothing moves either.
    await night.on_guild_group(group_event(ports, map=574, instance_id=93, difficulty=0))
    await night.on_guild_group(group_event(ports, instance_id=94, difficulty=7))
    await night.tick()
    assert len(records(ports)) == 2 and len(ports.sent) == sent
    assert night.state is State.RUNNING and night.session.raid_id == new and night.session.ctx.instance_id == 92


def old_record(ports, instance_id, *, ended_ago_s, open_=False, raid_key="icc"):
    """An earlier ICC record bound to `instance_id`, ended `ended_ago_s` ago (or still open)."""
    now = ports.clock.now()
    rid = new_raid(ports.conn, started=now - ended_ago_s - 1000, raid_key=raid_key, size=25, heroic=False,
                   offline=False, lead_guid=1, tank_guid=101, loot_guid=104)
    if not open_:
        end_raid(ports.conn, rid, ended=now - ended_ago_s, kills=0, wipes=0, outcome="disbanded")
    _put(ports.conn, f"guild:raid:{rid}:instance", instance_id)
    return rid


@_run_async
async def test_a_lockout_carried_to_a_new_night_gets_its_own_record(setup):
    ports, _, night = setup
    old_record(ports, 77, ended_ago_s=5 * 86400)
    await adopted(setup)
    assert len(records(ports)) == 2 and night.state is State.RUNNING and night.session.ctx.instance_id == 77


@_run_async
async def test_an_instance_whose_record_is_still_open_is_not_adopted_again(setup):
    ports, _, night = setup
    old_record(ports, 77, ended_ago_s=5 * 86400, open_=True)
    await adopted(setup)
    assert len(records(ports)) == 1 and not ports.sent


@_run_async
async def test_an_instance_whose_record_ended_30_minutes_ago_is_not_adopted_again(setup):
    ports, _, night = setup
    old_record(ports, 77, ended_ago_s=1800)
    await adopted(setup)
    assert len(records(ports)) == 1 and not ports.sent


@_run_async
async def test_a_recent_record_of_another_instance_blocks_nothing(setup):
    ports, _, night = setup
    old_record(ports, 55, ended_ago_s=1800)
    await adopted(setup)
    assert len(records(ports)) == 2 and night.state is State.RUNNING and night.session.ctx.instance_id == 77


@_run_async
async def test_his_raid_moves_into_a_copy_whose_only_record_ended_days_ago(setup):
    ports, _, night = setup
    old_record(ports, 92, ended_ago_s=5 * 86400)
    await adopted(setup)
    [(old, *_)] = [r for r in records(ports) if r[5] is None]
    ports.jobs["summon"].append(summoned(instance_id=92))
    await night.on_guild_group(group_event(ports, instance_id=92))
    await night.tick()
    await night.tick()
    rows = {r[0]: r for r in records(ports)}
    assert rows[old][6] == "new_instance"
    [new] = [r for r in rows.values() if r[5] is None]
    assert new[0] != old and night.session.raid_id == new[0] and night.session.ctx.instance_id == 92


@_run_async
async def test_vault_of_archavon_kills_pay_dkp_like_any_raids(setup):
    """Raid 27, 2026-11-25: Emalon and Koralon died in VoA 25 and the raid kept kills 0. VoA's script keeps no
    boss states; mod-leeroy now reports its kills from the encounter table (boss_id the DungeonEncounter bit,
    the DBC's name), killed only, with no engage before it."""
    ports, _, night = setup
    await logged_in(setup)
    await night.on_zone(Zone(0, 1, 4603, "Vault of Archavon"))
    await night.on_guild_group(group_event(ports, map=624, instance_id=35))
    ports.jobs["summon"].append(summoned(instance_id=35))
    await night.tick()
    await night.tick()
    [(raid_id, size, *_)] = records(ports, "voa")
    assert size == 25 and night.session.ctx.instance_id == 35
    now = int(ports.clock.now() * 1000)
    await night.on_boss(Boss(now, 624, 35, 1, "Emalon the Storm Watcher", "killed", (1, *GROUP)))
    await night.on_boss(Boss(now, 624, 35, 1, "Emalon the Storm Watcher", "killed", (1, *GROUP)))  # never twice
    await night.on_boss(Boss(now + 1000, 624, 35, 2, "Koralon the Flame Watcher", "killed", (1, *GROUP)))
    await night.tick()
    assert night.session.kills == 2
    assert ledger(ports, raid_id, "kill") == sorted([*GROUP, 1] * 2)
    lines = [text for _, channel, text in ports.said if channel == "raid" and " dkp to " in text]
    assert [line.rsplit(" for ", 1)[1] for line in lines] == ["Emalon the Storm Watcher", "Koralon the Flame Watcher"]


async def disbanded(setup):
    """His adopted raid has just ended `disbanded` (a copy swap removed every plan member); the session is on
    `_closing` and nothing has ticked yet."""
    ports, _, night = setup
    await adopted(setup)
    [(old, *_)] = records(ports)
    await night.on_group(Group(int(ports.clock.now() * 1000), 1, True, (1, 900)))
    assert night.state.value == "ended" and night._closing and night.run is None
    return old


@_run_async
async def test_his_group_event_during_the_close_is_held_and_adopted_once_it_drains(setup):
    """2026-12-18: the copy swap removed the plan members, `on_group` ended raid 76 `disbanded`, and the
    "built" and "entered" events that followed in the same tick were dropped while it closed: nothing adopted
    the group in copy 189 and six boss kills went unrecorded."""
    ports, _, night = setup
    old = await disbanded(setup)
    ports.jobs["summon"].append(summoned(instance_id=92))
    await night.on_guild_group(group_event(ports, reason="built", instance_id=92))
    await night.on_guild_group(group_event(ports, instance_id=92))
    assert night.state.value == "ended"
    await night.tick()
    await night.tick()
    [(_, *_, ended, outcome), (new, *_, new_ended, _)] = records(ports)
    assert ended is not None and outcome == "disbanded"
    assert new_ended is None and night.session.raid_id == new != old and night.session.ctx.instance_id == 92
    assert night.state is State.RUNNING
    assert [type(c) for c in ports.sent] == [Summon, SetLootMaster, Summon, SetLootMaster]
    await night.tick()
    assert len(records(ports)) == 2


@_run_async
async def test_only_the_newest_held_event_is_used(setup):
    ports, _, night = setup
    await disbanded(setup)
    ports.jobs["summon"].append(summoned(instance_id=93))
    await night.on_guild_group(group_event(ports, instance_id=92))
    await night.on_guild_group(group_event(ports, instance_id=93))
    await night.tick()
    await night.tick()
    assert len(records(ports)) == 2 and night.session.ctx.instance_id == 93


@_run_async
async def test_a_held_event_dies_with_his_logout(setup):
    ports, _, night = setup
    await disbanded(setup)
    ports.jobs["summon"].append(summoned(instance_id=92))
    await night.on_guild_group(group_event(ports, instance_id=92))
    await night.on_logout(Logout(0, 1, True))
    await night.on_login(Login(0, 1, True))  # no tick between: only the logout clear can drop it
    await night.tick()
    await night.tick()
    assert len(records(ports)) == 1 and night.state is not State.FORMING and night.run is None


@pytest.mark.parametrize("later", ["other_leader", "left_group"])
@_run_async
async def test_a_held_event_dies_when_he_no_longer_leads_that_group(setup, later):
    import dataclasses
    ports, _, night = setup
    await disbanded(setup)
    ports.jobs["summon"].append(summoned(instance_id=92))
    await night.on_guild_group(group_event(ports, instance_id=92))
    if later == "other_leader":
        await night.on_guild_group(dataclasses.replace(group_event(ports, instance_id=92), leader_guid=104))
    else:
        await night.on_group(Group(int(ports.clock.now() * 1000), 0, False, ()))  # what native sends when he leaves
    await night.tick()
    await night.tick()
    assert len(records(ports)) == 1 and night.run is None and night.state is not State.FORMING


@_run_async
async def test_a_newer_skipped_event_supersedes_the_held_one(setup):
    ports, _, night = setup
    await disbanded(setup)
    ports.jobs["summon"].append(summoned(instance_id=92))
    await night.on_guild_group(group_event(ports, instance_id=92))
    await night.on_guild_group(group_event(ports, map=1, instance_id=93))  # not a raid he can lead: skipped
    await night.tick()
    await night.tick()
    assert len(records(ports)) == 1 and night.run is None and night.state is not State.FORMING


@_run_async
async def test_a_held_event_dies_with_a_bridge_reconnect(setup):
    from leeroy_mind.protocol import Hello
    ports, _, night = setup
    await disbanded(setup)
    ports.jobs["summon"].append(summoned(instance_id=92))
    await night.on_guild_group(group_event(ports, instance_id=92))
    await night.on_hello(Hello(0, "test", "1", 1, 1))
    await night.tick()
    await night.tick()
    assert len(records(ports)) == 1 and night.run is None and night.state is not State.FORMING


@_run_async
async def test_calling_it_while_the_raid_closes_drops_the_held_event(setup):
    from .test_raid_night import chat
    ports, _, night = setup
    await disbanded(setup)
    ports.jobs["summon"].append(summoned(instance_id=92))
    await night.on_guild_group(group_event(ports, instance_id=92))
    await night.on_chat(chat(ports, "calling it"))
    await night.tick()
    await night.tick()
    assert len(records(ports)) == 1 and night.run is None and night.state is not State.FORMING


@_run_async
async def test_a_held_event_is_not_adopted_beside_a_running_raid(setup, caplog):
    import logging
    ports, _, night = setup
    await disbanded(setup)
    ports.jobs["summon"].append(summoned(instance_id=92))
    await night.on_guild_group(group_event(ports, instance_id=92))
    night.run = object()  # another raid is running when the closing drains
    with caplog.at_level(logging.INFO):
        await night.tick()
    night.run = None
    await night.tick()
    assert len(records(ports)) == 1 and night.state is not State.FORMING
    assert "guild_group_skipped reason=raid_running" in caplog.text


@_run_async
async def test_a_held_event_for_a_recorded_instance_opens_no_second_record(setup):
    ports, _, night = setup
    await disbanded(setup)
    await night.on_guild_group(group_event(ports, instance_id=77))
    await night.tick()
    await night.tick()
    assert len(records(ports)) == 1 and night.run is None


@_run_async
async def test_a_held_event_is_logged_once_by_code(setup, caplog):
    import logging
    ports, _, night = setup
    await disbanded(setup)
    with caplog.at_level(logging.INFO):
        await night.on_guild_group(group_event(ports, instance_id=92))
        await night.on_guild_group(group_event(ports, instance_id=92))
    assert caplog.text.count("guild_group_held reason=closing") == 1
