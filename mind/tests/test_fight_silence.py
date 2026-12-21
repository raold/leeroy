"""[talk] fight_silence (talk/fight.py): nothing the mind sends goes to party, raid or raid warning
while his group is in a boss fight, a dungeon's too; pre-pull and post-fight lines stay; an answer
he is owed waits for the fight's end; group callouts carry native's combat fence for trash."""
import asyncio
import contextlib
import json
import logging
from dataclasses import replace
from types import SimpleNamespace

import pytest

from conftest import HUMAN, OFFICERS, make_persona, mem, run
from engine_rig import RAID, engine_clock, make_rig, numbered
from leeroy_mind.config import load_config
from leeroy_mind.console.switches import SWITCHES
from leeroy_mind.llm.scheduler import Priority
from leeroy_mind.protocol import Ack, Boss, Cast, Chat, Group, Hello, encode_command
from leeroy_mind.raidlead.service import SPEECH_S
from leeroy_mind.talk import fight
from leeroy_mind.talk.pipeline import TurnMeta
from leeroy_mind.talk.raid import MAX_FIGHT_S, WIPE_DEBRIEF_S, WIPE_SILENCE_S, RaidPhase, RaidState
from leeroy_mind.talk.turns import Turn, TurnKind
from leeroy_mind.talk.world import WorldView

ICC, UK = 631, 574  # a raid; a dungeon (Utgarde Keep), which the raid rules never see
PARTY = (HUMAN, 101, 102, 103)


def boss(state, *, map=ICC, members=RAID, instance=5, boss_id=0):
    return Boss(ts=0, map=map, instance_id=instance, boss_id=boss_id, boss_name="", state=state,
                members=members)


def quiet(r, on=True):
    r.engine.cfg = replace(r.engine.cfg, talk=replace(r.engine.cfg.talk, fight_silence=on))
    return r


async def say(r, guid, channel, text, kind, seconds=30, **kw):
    task = asyncio.create_task(r.engine.say_as(guid, channel, text, kind=kind, **kw))
    await r.advance(seconds)
    assert task.done()
    return task.result()


def said_texts(r, guid=None):
    return [s.text for s in r.sent.says() if guid is None or s.guid == guid]


def dropped(r, reason=fight.FIGHT_SILENCE):
    return [(u["guid"], u["channel"], u["kind"]) for u in r.utterances() if u["dropped"] == reason]


# -- the fight: RaidState.fighting ---------------------------------------------------------------


def state(clock, *, raid=True, members=PARTY):
    w = WorldView(is_officer=lambda g: g in OFFICERS)
    w.apply(Hello(ts=0, server="s", version="1", guild_id=1, human_guid=HUMAN), 0.0)
    w.apply(Cast(ts=0, members=tuple(mem(g) for g in (101, 102, 103, 104, 105))), 0.0)
    r = RaidState(world=w, clock=clock, personas=lambda g: make_persona(g, f"P{g}"))
    r.on_group(Group(ts=0, leader_guid=HUMAN, raid=raid, members=members))
    return r


def test_his_raid_fights_from_the_pull_to_the_kill_or_wipe(clock):
    t = clock.now()
    r = state(clock)
    assert not r.fighting(t)
    r.on_boss(boss("engaged", members=PARTY), t)
    assert r.fighting(t + 30) and r.phase(t + 30) is RaidPhase.COMBAT
    r.on_boss(boss("wiped", members=PARTY), t + 60)
    assert not r.fighting(t + 61)  # the wipe silence is the raid rules', not the fight
    r.on_boss(boss("engaged", members=PARTY), t + 200)
    r.on_boss(boss("killed", members=PARTY), t + 300)
    assert not r.fighting(t + 301)


def test_his_party_fights_a_dungeon_boss_the_raid_rules_never_see(clock):
    t = clock.now()
    r = state(clock, raid=False)
    r.on_boss(boss("engaged", map=UK, members=(101, 102, 103, HUMAN)), t)
    assert r.phase(t + 1) is RaidPhase.NONE and r.fighting(t + 1)
    r.on_boss(boss("killed", map=UK, members=(101, 102, 103, HUMAN)), t + 90)
    assert not r.fighting(t + 91)


def test_other_groups_fights_lost_ends_and_non_fights_do_not_count(clock):
    t = clock.now()
    r = state(clock, raid=False)
    r.on_boss(boss("engaged", map=UK, members=(104, 105), instance=9), t)  # members' own heroic
    assert not r.fighting(t + 1)
    r.on_boss(boss("engaged", boss_id=13, members=PARTY), t)  # the Sindragosa gauntlet: no fight
    assert not r.fighting(t + 1)
    r.on_boss(boss("engaged", map=UK, members=PARTY), t)
    assert r.fighting(t + MAX_FIGHT_S - 1) and not r.fighting(t + MAX_FIGHT_S + 1)  # end lost
    r.on_group(Group(ts=0, leader_guid=0, raid=False, members=()))
    assert not r.fighting(t + 1)


def test_old_unended_encounters_are_pruned(clock):
    t = clock.now()
    r = state(clock, raid=False)
    for i in range(50):
        r.on_boss(boss("engaged", map=UK, members=(104,), instance=100 + i), t + i * MAX_FIGHT_S)
    assert len(r._encounters) == 1


# -- the gate: every source, on his group's channels only ----------------------------------------


@pytest.mark.parametrize("kind", [TurnKind.CALLOUT, TurnKind.URGENT])
def test_raid_calls_stop_for_the_fight_and_come_back_after_it(store, tmp_path, caplog, kind):
    """The raid lead's and an officer's calls, which the raid rules allow in a fight: said
    before the pull, ended in it, said again after the kill, with the kill's own lines."""
    caplog.set_level(logging.INFO)
    clock = engine_clock()

    async def main():
        r = quiet(make_rig(store, clock, tmp_path, script=numbered("we got it {n}")))
        await r.event(Group(ts=0, leader_guid=102, raid=True, members=RAID))
        assert await say(r, 102, "raid", "pull in five, everyone ready", kind) is True
        await r.event(boss("engaged"))
        assert await say(r, 102, "raid", "spread out now", kind) is False
        assert await say(r, 104, "raid", "heal the tank", kind) is False
        assert dropped(r) == [(102, "raid", kind.value), (104, "raid", kind.value)]
        await r.event(boss("killed"))
        await r.advance(60)
        assert await say(r, 102, "raid", "loot is up", kind) is True
        texts = said_texts(r)
        assert "pull in five, everyone ready" in texts and "loot is up" in texts
        assert "spread out now" not in texts and "heal the tank" not in texts
        kinds = {k for _, k in r.sent_kinds()}
        assert "kill" in kinds and "gz" in kinds  # the kill's lines stay
        lines = [m for m in caplog.messages if m.startswith("say_dropped_fight")]
        assert len(lines) == 2 and all("layer=encounter" in m and "source=say_as" in m for m in lines)
        assert all("spread" not in m and "heal" not in m for m in lines)  # never a text
    run(main())


def test_a_dungeon_fight_silences_his_party_not_guild_or_whispers(store, tmp_path):
    clock = engine_clock()

    async def main():
        r = quiet(make_rig(store, clock, tmp_path))
        await r.event(Group(ts=0, leader_guid=HUMAN, raid=False, members=PARTY))
        await r.event(boss("engaged", map=UK, members=PARTY))
        for kind in (TurnKind.OPEN, TurnKind.BIT, TurnKind.CALLOUT, TurnKind.URGENT):
            assert await say(r, 101, "party", f"party {kind.value} line", kind) is False
        assert await say(r, 102, "guild", "anyone around tonight", TurnKind.OPEN) is True
        assert await say(r, 103, "whisper", "you doing okay", TurnKind.WHISPER,
                         to_guid=HUMAN) is True
        assert {c for _, c, _ in dropped(r)} == {"party"}
        await r.event(boss("killed", map=UK, members=PARTY))
        assert await say(r, 101, "party", "gg that was clean", TurnKind.GZ) is True
    run(main())


def test_a_model_turn_in_a_fight_ends_before_the_model_is_asked(store, tmp_path):
    """The raid lead's orders and guild life's proposals are model turns (GuildTurnSource):
    ended before they are composed, so a fight costs the GPU nothing."""
    clock = engine_clock()

    async def main():
        r = quiet(make_rig(store, clock, tmp_path))
        await r.event(Group(ts=0, leader_guid=102, raid=True, members=RAID))
        await r.event(boss("engaged"))
        task = asyncio.create_task(r.engine.speak(Turn(
            kind=TurnKind.CALLOUT, speaker=102, channel="raid",
            instruction="Tell the damage dealers to hold until the tank has threat.")))
        await r.advance(30)
        assert task.result() == [] and r.chat_calls() == []
        assert dropped(r) == [(102, "raid", "callout")]
    run(main())


def test_a_pull_mid_line_ends_the_line_before_it_is_sent(store, tmp_path):
    clock = engine_clock()

    async def main():
        r = quiet(make_rig(store, clock, tmp_path))
        await r.event(Group(ts=0, leader_guid=102, raid=True, members=RAID))
        text = "drink up and buff, we pull the next one as soon as everyone is at full mana"
        task = asyncio.create_task(r.engine.say_as(102, "raid", text, kind=TurnKind.CALLOUT))
        await r.advance(0.5, step=0.1)
        await r.event(boss("engaged"))
        await r.advance(60)
        assert task.result() is False and text not in said_texts(r)
        assert dropped(r) == [(102, "raid", "callout")]
    run(main())


def test_switch_off_keeps_the_raid_rules_as_they_were(store, tmp_path):
    clock = engine_clock()

    async def main():
        r = quiet(make_rig(store, clock, tmp_path), on=False)
        await r.event(Group(ts=0, leader_guid=102, raid=True, members=RAID))
        await r.event(boss("engaged"))
        assert await say(r, 102, "raid", "spread out now", TurnKind.URGENT) is True
        assert dropped(r) == []
    run(main())


# -- his answer waits ----------------------------------------------------------------------------


def test_his_question_in_a_dungeon_fight_is_answered_after_the_kill(store, tmp_path, caplog):
    caplog.set_level(logging.INFO)
    clock = engine_clock()

    async def main():
        r = quiet(make_rig(store, clock, tmp_path, script=numbered("adds first, then the boss {n}")))
        await r.event(Group(ts=0, leader_guid=HUMAN, raid=False, members=PARTY))
        await r.event(boss("engaged", map=UK, members=PARTY))
        await r.human("arkon what do we do on this one?", channel="party")
        await r.advance(180)
        assert [s for s in r.sent.says() if s.channel == "party"] == []
        assert r.chat_calls() == []  # held before it is composed
        assert r.engine.pending_turns()  # held, not dropped
        await r.event(boss("killed", map=UK, members=PARTY))
        killed_at = clock.now()
        await r.advance(60)
        answers = [(t, s) for t, s in r.sent.timed_says() if s.channel == "party"]
        assert answers and answers[0][0] >= killed_at and answers[0][1].guid == 101
        rows = r.store.conn.execute("SELECT kind, dropped FROM utterance WHERE guid = 101").fetchall()
        assert ("reply_human", None) in [tuple(x) for x in rows]
        assert not any(d in ("expired", fight.FIGHT_SILENCE) for _, d in rows)
        held = [m for m in caplog.messages if m.startswith("say_held_fight")]
        assert len(held) == 1 and "guid=101" in held[0] and "channel=party" in held[0]
        assert "waited_s=" in held[0] and int(held[0].rsplit("waited_s=", 1)[1]) >= 150  # after its own delay
    run(main())


def test_his_question_in_a_raid_fight_waits_out_the_wipe_silence(store, tmp_path):
    """The raid rules let an officer answer him mid-fight; with the switch she waits for the
    fight and the wipe silence after it, then answers in the debrief."""
    clock = engine_clock()

    async def main():
        r = quiet(make_rig(store, clock, tmp_path, script=numbered("we reset and go again {n}")))
        await r.event(Group(ts=0, leader_guid=102, raid=True, members=RAID))
        await r.event(boss("engaged"))
        await r.human("belra how are we looking?", channel="raid")
        await r.advance(90)
        assert r.sent.says() == []
        await r.event(boss("wiped"))
        wiped_at = clock.now()
        await r.advance(90)
        answers = {u["text"] for u in r.utterances()
                   if u["kind"] == "reply_human" and u["dropped"] is None and u["guid"] == 102}
        at = [t for t, s in r.sent.timed_says() if s.guid == 102 and s.text in answers]
        assert at and at[0] >= wiped_at + WIPE_SILENCE_S
    run(main())


def test_an_answer_typed_before_the_pull_is_sent_after_the_fight(store, tmp_path):
    clock = engine_clock()

    async def main():
        r = quiet(make_rig(store, clock, tmp_path,
                           script=lambda m, msgs: "yeah we can do that one after this pull is down"))
        await r.event(Group(ts=0, leader_guid=HUMAN, raid=False, members=PARTY))
        await r.human("arkon you up for another after this?", channel="party")
        for _ in range(40):  # until it is composed and typing
            await r.advance(0.5, step=0.1)
            if r.chat_calls():
                break
        assert r.chat_calls() and r.sent.says() == []
        await r.event(boss("engaged", map=UK, members=PARTY))
        await r.advance(120)
        assert [s for s in r.sent.says() if s.channel == "party"] == []
        await r.event(boss("killed", map=UK, members=PARTY))
        await r.advance(30)
        assert [s.guid for s in r.sent.says() if s.channel == "party"][:1] == [101]
        assert len(r.chat_calls()) == 1  # composed once, before the pull
    run(main())


# -- the raid lead's answers, the send lock and the raid rules after a fight (review r1) ----------


def his_line(r, text, channel):
    """His line as the app stores it when the raid lead claims it: never handed to talk."""
    ev = Chat(ts=0, channel=channel, from_guid=HUMAN, from_name="Rowan", to_guid=0, text=text,
              map=0, zone=10)
    return r.store.insert_chat_line(ev, session_id=None, origin="human")


def lead_answer(clock, speaker, channel, line_id):
    """A turn as RaidLeadService._propose makes it for his plan question."""
    return Turn(kind=TurnKind.REPLY_HUMAN, speaker=speaker, channel=channel, addressee=HUMAN,
                instruction="He asked for the plan. Kill the adds first, then the boss.",
                priority=Priority.REPLY_HUMAN, deadline=clock.now() + SPEECH_S, max_lines=1,
                trigger_line=line_id)


def fights(r, ev):
    """The fight's signal alone (the world and the raid state), no reactions to it."""
    r.world.apply(ev, r.clock.now())
    r.raid.on_boss(ev, r.clock.now())


@pytest.mark.parametrize("owed", [True, False])
def test_the_raid_leads_answer_to_his_question_waits_out_a_dungeon_fight(store, tmp_path, owed):
    """His plan question is the raid lead's (it never reaches talk or the owed watch), so her
    answer is its only reply: marked owed (raidlead/service.py), it waits for the kill and is
    said; an unmarked turn (an order's ack) ends with the fight."""
    clock = engine_clock()

    async def main():
        r = quiet(make_rig(store, clock, tmp_path, script=numbered("adds first, then the boss {n}")))
        await r.event(Group(ts=0, leader_guid=HUMAN, raid=False, members=PARTY))
        fights(r, boss("engaged", map=UK, members=PARTY))
        line_id = his_line(r, "what's the plan?", "party")
        task = asyncio.create_task(r.engine.speak(lead_answer(clock, 101, "party", line_id),
                                                  why="source:GuildTurnSource", owed=owed))
        await r.advance(120)
        assert r.sent.says() == []
        fights(r, boss("killed", map=UK, members=PARTY))
        killed_at = clock.now()
        await r.advance(60)
        said = task.result()
        if owed:
            at = [t for t, s in r.sent.timed_says() if s.text in said]
            assert said and at[0] >= killed_at and dropped(r) == []
        else:
            assert said == [] and dropped(r) == [(101, "party", "reply_human")]
    run(main())


def test_a_members_answer_waits_out_the_wipe_silence_and_debrief(store, tmp_path):
    """The raid rules give the debrief after a wipe to its leaders: a member's answer to him (not
    the lead, not an officer) waits for it too, rather than leaving the hold to end "raid"."""
    clock = engine_clock()

    async def main():
        r = quiet(make_rig(store, clock, tmp_path, script=numbered("we go again {n}")))
        await r.event(Group(ts=0, leader_guid=102, raid=True, members=RAID))
        fights(r, boss("engaged"))
        line_id = his_line(r, "coros you ok?", "raid")
        task = asyncio.create_task(r.engine.speak(lead_answer(clock, 103, "raid", line_id),
                                                  why="source:GuildTurnSource", owed=True))
        await r.advance(60)
        fights(r, boss("wiped"))
        wiped_at = clock.now()
        await r.advance(WIPE_DEBRIEF_S + 30)
        said = task.result()
        at = [t for t, s in r.sent.timed_says() if s.text in said]
        assert said and at[0] >= wiped_at + WIPE_DEBRIEF_S  # the debrief counts from the wipe
        assert dropped(r) == [] and dropped(r, "raid") == [] and len(r.chat_calls()) == 1
    run(main())


def test_a_pull_at_the_send_lock_holds_his_answer_instead_of_ending_it(store, tmp_path, caplog):
    """The pull lands after the line's last check before the lock (its review, the lock's own
    wait): the lock's check sends it back to wait, and it is said after the kill, composed once."""
    caplog.set_level(logging.INFO)
    clock = engine_clock()

    async def main():
        r = quiet(make_rig(store, clock, tmp_path, script=numbered("adds first, then the boss {n}")))
        await r.event(Group(ts=0, leader_guid=HUMAN, raid=False, members=PARTY))
        real, pulled = r.engine._timed_send_lock, []

        @contextlib.asynccontextmanager
        async def lock(meta):
            if not pulled:
                pulled.append(clock.now())
                fights(r, boss("engaged", map=UK, members=PARTY))
            async with real(meta):
                yield
        r.engine._timed_send_lock = lock
        line_id = his_line(r, "what's the plan?", "party")
        task = asyncio.create_task(r.engine.speak(lead_answer(clock, 101, "party", line_id),
                                                  why="source:GuildTurnSource", owed=True))
        for _ in range(120):
            await r.advance(1)
            if pulled:
                break
        await r.advance(90)
        assert pulled and r.sent.says() == [] and not task.done()
        fights(r, boss("killed", map=UK, members=PARTY))
        killed_at = clock.now()
        await r.advance(30)
        said = task.result()
        at = [t for t, s in r.sent.timed_says() if s.text in said]
        assert said and at[0] >= killed_at and dropped(r) == [] and len(r.chat_calls()) == 1
        held = [m for m in caplog.messages if m.startswith("say_held_fight")]
        assert len(held) == 1 and "guid=101" in held[0]
    run(main())


def test_two_raid_lead_answers_in_one_fight_are_both_said_after_it_in_order(store, tmp_path, caplog):
    """Guild life's speech lane is one task (GuildLife.speech_tick: take a row, speak it): while
    her answer to his first question waits out the fight, her answer to his second waits behind
    it in GuildTurnSource. Its queue wait is not its own time, so both are said after the kill, in
    order, and nothing ends."""
    from leeroy_mind.guild.service import GuildTurnSource
    caplog.set_level(logging.INFO)
    clock = engine_clock()

    async def main():
        r = quiet(make_rig(store, clock, tmp_path, script=numbered("adds first, then the boss {n}")))
        await r.event(Group(ts=0, leader_guid=HUMAN, raid=False, members=PARTY))
        fights(r, boss("engaged", map=UK, members=PARTY))
        source = GuildTurnSource(SimpleNamespace(human_guid=HUMAN, clock=clock))

        async def lane():
            while True:
                row = source.take_scoped(clock.now())
                if row is None:
                    await clock.sleep(1)
                    continue
                _, turn, _, marks = row
                await r.engine.speak(turn, why="source:GuildTurnSource", **marks)

        task = asyncio.create_task(lane())
        source.add(lead_answer(clock, 101, "party", his_line(r, "what's the plan?", "party")), owed=True)
        await r.advance(60)
        source.add(lead_answer(clock, 102, "party", his_line(r, "and the adds?", "party")), owed=True)
        await r.advance(240)  # far past the second answer's 30 s
        assert r.sent.says() == []
        fights(r, boss("killed", map=UK, members=PARTY))
        killed_at = clock.now()
        await r.advance(120)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        said = r.sent.timed_says()
        assert [s.guid for _, s in said] == [101, 102] and said[0][0] >= killed_at
        assert dropped(r) == [] and not [m for m in caplog.messages if m.startswith("guild_speech_expired")]
    run(main())


# -- the pull's cancel (review of #638) -----------------------------------------------------------


def test_a_members_answer_in_flight_at_a_raid_pull_is_held_not_cancelled(store, tmp_path, caplog):
    """The pull's cancel (Reactions._on_boss -> Pipeline._cancel_refused) ended a member's answer
    to him that was already composed and typing, since the raid rules refuse a member's reply in
    a fight. With the switch it is spared, waits out the fight and is said after the kill, composed
    once."""
    caplog.set_level(logging.INFO)
    clock = engine_clock()

    async def main():
        r = quiet(make_rig(store, clock, tmp_path, script=lambda m, msgs: "ready when you are"))
        await r.event(Group(ts=0, leader_guid=102, raid=True, members=RAID))
        await r.human("coros you ready?", channel="raid")
        for _ in range(40):  # until it is composed and typing
            await r.advance(0.5, step=0.1)
            if r.chat_calls():
                break
        assert r.chat_calls() and r.sent.says() == []
        assert [t.speaker for t in r.engine.pending_turns()] == [103]  # Coros: no officer, no lead
        composed = len(r.chat_calls())
        await r.event(boss("engaged"))
        await r.advance(120)
        assert r.sent.says() == [] and len(r.chat_calls()) == composed
        await r.event(boss("killed"))
        killed_at = clock.now()
        await r.advance(60)
        rows = [u for u in r.utterances() if u["guid"] == 103 and u["kind"] == "reply_human"]
        assert [u["dropped"] for u in rows] == [None]
        at = [t for t, s in r.sent.timed_says() if s.guid == 103 and s.text == rows[0]["text"]]
        assert at and at[0] >= killed_at
        spared = [m for m in caplog.messages if m.startswith("say_spared_pull")]
        held = [m for m in caplog.messages if m.startswith("say_held_fight")]
        assert len(spared) == 1 and "guid=103" in spared[0]
        assert len(held) == 1 and "guid=103" in held[0]
    run(main())


def test_a_pull_still_cancels_a_line_he_is_not_owed(store, tmp_path, caplog):
    """Only an answer he is owed is spared: the raid's own planned chatter ends at the pull as
    before."""
    caplog.set_level(logging.INFO)
    clock = engine_clock()

    async def main():
        r = quiet(make_rig(store, clock, tmp_path))
        await r.event(Group(ts=0, leader_guid=102, raid=True, members=RAID))
        for _ in range(200):  # trash: the budget plans a raid-channel line within 150 s
            await r.advance(1)
            await r.engine.tick(clock.now())
            if r.engine.pending_turns():
                break
        assert r.engine.pending_turns() and r.sent.says() == []
        await r.event(boss("engaged"))
        assert r.engine.pending_turns() == []
        await r.advance(5)
        assert not [m for m in caplog.messages if m.startswith("say_spared_pull")]
    run(main())


@pytest.mark.parametrize("pre_pull", [True, False])
def test_a_pre_pull_line_goes_out_while_a_combat_flag_says_in_combat(store, tmp_path, pre_pull):
    """A bot's combat flag sticks in dungeons, and native's fence reads it: a line marked pre-pull
    (the ready check, the countdown and its go, briefs, marks, the soulstone, the pre-pull call)
    never carries the fence and goes out; an unmarked group callout is refused."""
    clock = engine_clock()

    async def main():
        r = quiet(make_rig(store, clock, tmp_path))
        r.engine.native_combat_quiet = True
        r.sent.ack = lambda cmd: (False, "combat_quiet") if cmd.quiet_in_combat else (True, "")
        await r.event(Group(ts=0, leader_guid=102, raid=True, members=RAID))
        assert await say(r, 102, "raid", "pulling in 5", TurnKind.CALLOUT, pre_pull=pre_pull) is pre_pull
        [cmd] = r.sent.says()
        assert cmd.quiet_in_combat is not pre_pull
        assert dropped(r, "combat_quiet") == ([] if pre_pull else [(102, "raid", "callout")])
    run(main())


# -- trash: the native fence at the send ----------------------------------------------------------


@pytest.fixture
def rig(store, tmp_path):
    r = quiet(make_rig(store, engine_clock(), tmp_path))
    r.engine.native_combat_quiet = True
    yield r
    r.close()


def deliver(rig, kind, channel, **meta_fields):
    turn = Turn(kind, 101, channel, to_guid=HUMAN if channel == "whisper" else 0)
    meta = TurnMeta("test")
    for k, v in meta_fields.items():
        setattr(meta, k, v)
    return rig.sync(rig.engine._deliver(turn, meta, rig.engine.personas.get(101), "Kick the cast.", []))


@pytest.mark.parametrize("kind,channel,meta_fields,fenced", [
    (TurnKind.CALLOUT, "raid", {}, True),
    (TurnKind.URGENT, "party", {}, True),
    (TurnKind.CALLOUT, "guild", {}, False),
    (TurnKind.URGENT, "whisper", {}, False),
    (TurnKind.REPLY_HUMAN, "raid", {}, False),  # a native refusal is final: never his answer
    (TurnKind.CALLOUT, "raid", {"window_exempt": True}, False),  # the loot master's auction
    (TurnKind.CALLOUT, "raid", {"fight_end_ms": 1}, False),  # the wipe debrief
])
def test_group_calls_carry_the_native_combat_fence(rig, kind, channel, meta_fields, fenced):
    commands = []

    async def send(cmd):
        commands.append(cmd)
        return Ack(ts=0, id=cmd.id, ok=True, error="")

    rig.engine.send = send
    rig.engine._record = lambda *a, **k: None
    assert deliver(rig, kind, channel, **meta_fields) is None
    assert commands[0].quiet_in_combat is fenced


@pytest.mark.parametrize("switch,native", [(False, True), (True, False)])
def test_no_fence_without_the_switch_or_the_native_feature(rig, switch, native):
    quiet(rig, on=switch)
    rig.engine.native_combat_quiet = native
    commands = []

    async def send(cmd):
        commands.append(cmd)
        return Ack(ts=0, id=cmd.id, ok=True, error="")

    rig.engine.send = send
    rig.engine._record = lambda *a, **k: None
    assert deliver(rig, TurnKind.CALLOUT, "raid") is None  # an older native: never refused
    assert "quiet_in_combat" not in json.loads(encode_command(commands[0], 0))


def test_a_fenced_call_refused_in_trash_is_logged_and_never_recorded(rig, caplog):
    caplog.set_level(logging.INFO)
    recorded = []

    async def send(cmd):
        return Ack(ts=0, id=cmd.id, ok=False, error="combat_quiet")

    rig.engine.send = send
    rig.engine._record = lambda *a, **k: recorded.append(a)
    assert deliver(rig, TurnKind.URGENT, "raid") == "combat_quiet"
    assert not recorded and not rig.engine._unacked
    lines = [m for m in caplog.messages if m.startswith("say_dropped_fight")]
    assert len(lines) == 1 and "layer=combat" in lines[0] and "Kick" not in lines[0]


# -- where: his group's channels and the raid voice rooms ----------------------------------------


@pytest.mark.parametrize("channel,typed_on,silenced", [
    ("raid", None, True), ("party", None, True), ("raid_warning", None, True),
    ("voice:raid", None, True), ("voice:raid2", None, True),
    ("voice:guild_hall", ("raid", 0), True),  # his raid's line moved into the room he is in
    ("voice:guild_hall", ("guild", 0), False),
    ("guild", None, False), ("officer", None, False), ("whisper", None, False),
    ("say", None, False), ("dm:101", None, False), ("discord:123", None, False),
])
def test_only_his_groups_places_are_silenced(channel, typed_on, silenced):
    pipe = SimpleNamespace(cfg=SimpleNamespace(talk=SimpleNamespace(fight_silence=True)),
                           raid=SimpleNamespace(fighting=lambda now: True))
    turn = Turn(TurnKind.CALLOUT, 101, channel)
    meta = TurnMeta("t")
    meta.typed_on = typed_on
    assert fight.silenced(pipe, turn, meta, 0.0) is silenced
    pipe.raid.fighting = lambda now: False
    assert fight.silenced(pipe, turn, meta, 0.0) is False


# -- the switch ------------------------------------------------------------------------------------


@pytest.mark.parametrize("value,expected", [("true", True), ("false", False), ('"true"', False),
                                            ("1", False)])
def test_switch_is_on_by_default_and_malformed_values_are_off(tmp_path, caplog, value, expected):
    path = tmp_path / "mind.toml"
    assert load_config(path).talk.fight_silence is True
    path.write_text(f"[talk]\nfight_silence = {value}\n", encoding="utf-8")
    assert load_config(path).talk.fight_silence is expected


def test_the_switch_is_on_the_ops_board():
    rows = [row for row in SWITCHES if row[:2] == ("talk", "fight_silence")]
    assert len(rows) == 1 and rows[0][4] is True
