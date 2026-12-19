"""His DMs are answered promptly whatever the dial ([life] dm_wait_cap_s; discord/owntime.py,
owner 2026-11-17): the wait for her own time is capped for idle and dnd members, twice that for
one asleep, she still says where she was, and a group DM line that names her is capped too.
Invented members only; the test cast lives in the US."""
from dataclasses import replace
from datetime import datetime

import pytest

from discord.test_discord_talk import answers, post, rig_for, talk_for
from discord.test_own_time import at, hand, life, own_time, run_for
from leeroy_mind.discord import owntime
from leeroy_mind.discord.talk import DEFERRED_KEY, OWED_TICK_S
from leeroy_mind.life import config as life_config


def capped(rig, cap=75, availability=6):
    cfg = rig.engine.cfg
    rig.engine.apply_config(replace(cfg, life=replace(cfg.life, availability=availability,
                                                      dm_wait_cap_s=cap)))


def test_the_default_is_75_seconds_and_the_engine_pins_it(store, tmp_path):
    rig = rig_for(store, at(2026, 11, 18, 12), tmp_path)
    assert rig.engine.cfg.life.dm_wait_cap_s == 75
    assert life_config.dm_wait_cap() == 75  # pinned at engine start, before any reload
    assert life_config.stored_cap(store.conn) == 75  # and written for health
    capped(rig, cap=0)
    assert life_config.dm_wait_cap() == 0 and life_config.stored_cap(store.conn) == 0


@pytest.mark.parametrize("hour,asleep", [(11, False), (3, True)])
def test_due_at_is_capped_for_idle_dnd_and_asleep(store, tmp_path, hour, asleep):
    rig = rig_for(store, at(2026, 10, 30, hour), tmp_path)
    p = rig.engine.personas.get(101)
    now, local = rig.clock.now(), rig.clock.local()
    state = owntime.state_at(p, local)
    assert (state == "offline") if asleep else state in owntime.PHONE_S
    args = dict(post_ts=now, now=now, local_now=local, urgent=False, talking=False,
                insist=False)
    life_config.pin(0, False, 0)
    free = [owntime.due_at(p, message_id=m, **args) - now for m in range(40)]
    assert max(free) > 300  # without the cap she takes her time
    life_config.pin(0, False, 75)
    cap = 150.0 if asleep else 75.0
    waits = [owntime.due_at(p, message_id=m, **args) - now for m in range(40)]
    assert all(w <= cap for w in waits)
    assert all(w >= cap * owntime.CAP_SPAN[0] or w == f for w, f in zip(waits, free))
    assert len({round(w) for w in waits}) > 5  # drawn, never one fixed second
    # the same post is due at the same moment after a restart, and a wait already under the
    # cap is her own
    assert waits == [owntime.due_at(p, message_id=m, **args) - now for m in range(40)]
    assert all(w == f for w, f in zip(waits, free) if f <= cap)
    assert owntime.due_at(p, message_id=1, capped=False, **args) - now == free[1]


def test_online_she_still_answers_at_once(store, tmp_path):
    rig = rig_for(store, at(2026, 10, 29, 20), tmp_path)
    life_config.pin(0, False, 75)
    p, now = rig.engine.personas.get(101), rig.clock.now()
    assert owntime.cap_for("online") == 0.0
    assert owntime.due_at(p, post_ts=now, now=now, local_now=rig.clock.local(), message_id=3,
                          urgent=False, talking=False, insist=False) == now


@pytest.mark.parametrize("hour,limit,where", [(12, 75, "at work"), (3, 150, "asleep")])
def test_his_dm_is_answered_within_the_cap_and_she_claims_no_absence(store, tmp_path, caplog,
                                                                     hour, limit, where):
    """Within the cap she answers in a minute or two: no note says she is only now seeing it
    (KEEP FAST, round 1 Task 16: owntime.LATE_OWN_S is past every capped wait)."""
    rig = rig_for(store, at(2026, 11, 18, hour), tmp_path)  # a Wednesday, her own clock (US)
    capped(rig)
    talk = talk_for(rig)
    caplog.set_level("INFO", logger="leeroy_mind.discord")
    mid = post(rig, "dm:101", "the kettle finally died this morning")
    hand(rig, talk, mid)
    posted = rig.clock.now()
    if store.get_meta(DEFERRED_KEY.format(guid=101)) is not None:
        assert "discord_dm_later: guid=101" in caplog.text
    run_for(rig, talk, limit + OWED_TICK_S + 30)  # the tick's step and her typing
    got = answers(rig, "dm:101", mid)
    assert len(got) == 1
    assert got[0]["ts"] - posted <= limit + OWED_TICK_S + 30
    if "discord_dm_answered_later" in caplog.text:  # it waited for her, within the cap
        row = store.conn.execute("SELECT ts FROM discord_message WHERE id = ?", (mid,)).fetchone()
        note = owntime.late_note(rig.engine.personas.get(101), post_ts=row[0],
                                 now=got[0]["ts"], local_now=rig.clock.local(),
                                 forms=rig.engine.human.forms, after=owntime.LATE_OWN_S)
        assert note == ""
        assert "only now" not in talk.instruction(101, "dm:101", mid, None, waited=True)
    assert "the kettle finally died" not in caplog.text


def test_with_no_cap_her_day_decides_as_before(store, tmp_path):
    rig = rig_for(store, at(2026, 11, 18, 12), tmp_path)
    capped(rig, cap=0)
    talk = talk_for(rig)
    mids = [post(rig, "dm:101", f"kettle update {n}") for n in range(1)]
    hand(rig, talk, mids[0])
    p, now = rig.engine.personas.get(101), rig.clock.now()
    due = talk._due_of(101, mids[0], now)
    assert due == owntime.due_at(p, post_ts=now, now=now, local_now=rig.clock.local(),
                                 message_id=mids[0], urgent=False, talking=False, insist=False,
                                 capped=False)


def test_the_late_note_starts_at_ten_minutes_for_an_answer_that_waited(store, tmp_path):
    """owntime.LATE_OWN_S (45 s until round 1 Task 16): a wait the cap allows says nothing; one
    of ten minutes (no cap, or a group DM line that does not name her) says where she was."""
    rig = rig_for(store, at(2026, 11, 18, 12), tmp_path)
    capped(rig)
    talk = talk_for(rig)
    mid = post(rig, "dm:101", "the kettle finally died this morning")

    async def go(seconds):
        await rig.advance(seconds)
    rig.sync(go(150))
    assert "only now" not in talk.instruction(101, "dm:101", mid, None)  # answered at once: none
    assert "only now" not in talk.instruction(101, "dm:101", mid, None, waited=True)
    rig.sync(go(owntime.LATE_OWN_S - 150))
    waited = talk.instruction(101, "dm:101", mid, None, waited=True)
    assert "wrote this 10 minutes ago while you were at work" in waited
    assert "only now seeing it" in waited and waited.count("only now") == 1
    assert "only now" not in talk.instruction(101, "dm:101", mid, None, away="shape",
                                              waited=True)  # the LATE shape says it instead


def test_stepped_away_she_is_back_within_the_cap(store, tmp_path):
    """His DM while she stepped away mid-conversation (a brb of up to 45 minutes): due within
    the cap, not when her away ends."""
    from leeroy_mind.life.interrupt import Away
    rig = rig_for(store, at(2026, 11, 18, 20), tmp_path)  # evening: online, in a conversation
    capped(rig)
    talk = talk_for(rig)
    now = rig.clock.now()
    rig.engine.life._away[101] = Away(since=now - 5, until=now + 1800, channel="dm:101",
                                      reason="work", night="n", minute=0)
    mid = post(rig, "dm:101", "so what happened with the vendor")
    due = talk._due_of(101, mid, now)
    assert now < due <= now + 150
    life_config.pin(6, False, 0)
    talk._due.clear()
    assert talk._due_of(101, mid, now) >= now + 1800  # without the cap: when she is back


def test_health_bound_follows_the_cap(store, tmp_path):
    from leeroy_mind.health import OWNER_LATE_MARGIN_S, _own_time_due
    rig = rig_for(store, at(2026, 11, 18, 3), tmp_path)  # asleep
    capped(rig)
    mid = post(rig, "dm:101", "the kettle finally died this morning")
    ts = store.conn.execute("SELECT ts FROM discord_message WHERE id = ?", (mid,)).fetchone()[0]
    due = _own_time_due(store.conn, 1, rig.clock.now(), 6)
    assert due("dm:101", mid, ts) <= ts + 150 + OWNER_LATE_MARGIN_S
    capped(rig, cap=0)
    assert _own_time_due(store.conn, 1, rig.clock.now(), 6)("dm:101", mid, ts) > ts + 3600
    assert life_config.dm_wait_cap() == 0  # health puts the mind's pin back


def test_health_keeps_her_own_time_for_a_group_line_that_names_nobody(store, tmp_path):
    """Review of #368, P2-2: the cap is for the members a group DM line names; an unnamed
    member keeps her own time, and health's bound must too (no false owner-replies miss)."""
    import json
    from leeroy_mind.health import OWNER_LATE_MARGIN_S, _own_time_due
    rig = rig_for(store, at(2026, 11, 18, 3), tmp_path)  # asleep
    capped(rig)
    store.conn.execute("INSERT INTO discord_message (channel, author, origin, text, ts) "
                       "VALUES ('gdm:1', 1, 'human', 'anyone about', ?)", (rig.clock.now(),))
    mid = store.conn.execute("SELECT max(id) FROM discord_message").fetchone()[0]
    ts = rig.clock.now()
    import leeroy_mind.health as health
    members = {"gdm:1": [101, 102]}
    real = health.__dict__.get("readers")
    due = None
    try:
        from leeroy_mind.groups import store as gstore
        orig = gstore.readers
        gstore.readers = lambda conn, channel, include_closed=False: [1, *members[channel]]
        store.set_meta(f"groups:owed:{mid}", json.dumps({
            "101": {"due": ts, "urgent": False, "named": True},
            "102": {"due": ts, "urgent": False, "named": False}}))
        due = _own_time_due(store.conn, 1, rig.clock.now(), 6)("gdm:1", mid, ts)
        assert due > ts + 3600  # 102 was not named: her morning, not the cap
        store.set_meta(f"groups:owed:{mid}", json.dumps({
            "101": {"due": ts, "urgent": False, "named": True},
            "102": {"due": ts, "urgent": False, "named": True}}))
        named = _own_time_due(store.conn, 1, rig.clock.now(), 6)("gdm:1", mid, ts)
        assert named <= ts + 150 + OWNER_LATE_MARGIN_S
    finally:
        gstore.readers = orig
    rig.close()


def test_the_late_note_is_said_only_when_she_was_away(store, tmp_path):
    """Task 16 pre-review: the note her prompt is given, and whether it was given
    (instruction_noted, the truth Turn.late_note keeps): a wait while she was there
    (`present`, Pipeline._present_recently) gets none; a step-away keeps its note; the LATE
    shape's turn ("shape") carries none. A step-away's note comes from owntime.AWAY_LATE_S
    (45 s, as before Task 16), so an answer the cap brings within a minute still says she was
    away (fix round 1: at LATE_OWN_S it was never said)."""
    rig = rig_for(store, at(2026, 11, 18, 12), tmp_path)
    capped(rig)
    talk = talk_for(rig)
    mid = post(rig, "dm:101", "the kettle finally died this morning")

    async def go(seconds):
        await rig.advance(seconds)
    rig.sync(go(30))
    text, noted = talk.instruction_noted(101, "dm:101", mid, None, away="note")
    assert owntime.AWAY_LATE_S == 45.0 and not noted and "only now" not in text
    rig.sync(go(30))  # 60 s after his post, within the cap
    text, noted = talk.instruction_noted(101, "dm:101", mid, None, away="note")
    assert noted and "while you were away" in text
    text, noted = talk.instruction_noted(101, "dm:101", mid, None, away="note", present=True)
    assert noted and "while you were away" in text  # her brb is her own line: still away
    text, noted = talk.instruction_noted(101, "dm:101", mid, None, waited=True)
    assert not noted and "only now" not in text  # her own time, within the cap: none
    rig.sync(go(owntime.LATE_OWN_S - 50))
    text, noted = talk.instruction_noted(101, "dm:101", mid, None, waited=True)
    assert noted and "you are only now seeing it" in text
    assert text == talk.instruction(101, "dm:101", mid, None, waited=True)
    text, noted = talk.instruction_noted(101, "dm:101", mid, None, waited=True, present=True)
    assert not noted and "only now" not in text
    text, noted = talk.instruction_noted(101, "dm:101", mid, None, away="note", present=True)
    assert noted and "while you were away" in text
    text, noted = talk.instruction_noted(101, "dm:101", mid, None, away="shape", waited=True)
    assert not noted and "only now" not in text


@pytest.mark.parametrize("place,availability,reads", [("dm:101", 6, True), ("general", 6, False),
                                                      ("dm:101", 0, False)])
def test_the_answer_hook_reads_presence_only_where_a_late_note_can_be(store, tmp_path,
                                                                      place, availability, reads):
    """Fix round 1: _present_recently is read for a DM or group DM answer with her own time on,
    the only answers a late note is ever given; never for a server channel's."""
    from leeroy_mind.discord.talk import WHY
    from leeroy_mind.discord.transport import DiscordTarget
    from leeroy_mind.talk.pipeline import TurnMeta
    from leeroy_mind.talk.turns import Turn, TurnKind
    rig = rig_for(store, at(2026, 11, 18, 12), tmp_path)
    capped(rig, availability=availability)
    talk = talk_for(rig)
    mid = post(rig, place, "the kettle finally died this morning")
    calls = []
    engine = rig.engine
    engine._present_recently = lambda turn, meta, now: calls.append(turn.channel) or False
    channel = place if place.startswith("dm:") else "discord:" + place
    turn = Turn(TurnKind.REPLY_HUMAN, 101, channel, to_guid=1 if place.startswith("dm:") else 0,
                addressee=1)
    meta = TurnMeta(engine._new_id(), answers_human=True, why=WHY,
                    discord=DiscordTarget(reply_to=mid, thread=None))
    try:
        talk._instruction_hook(turn, meta, "")
    except Exception:
        pass  # a channel answer may be withdrawn here: only the read is under test
    assert bool(calls) is reads
