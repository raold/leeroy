"""The "What just happened" block in the live prompt ([talk] episodes, talk/episodes.py) and the
restraint post-pass over sent lines ([talk] restraint, talk/restraint.py), through the talk
pipeline on the engine rig. Invented cast and rows only: the owner is guid 1 ("Testmage", called
Zan), TEST_CAST 101-105."""
import dataclasses

import pytest

from conftest import HUMAN, run
from engine_rig import engine_clock, make_rig
from leeroy_mind.protocol import BgJoin, BgRow, BgScore, BgUpdate, Chat, Group
from leeroy_mind.talk.episodes import HAPPENED_HEAD
from leeroy_mind.talk.pipeline import TurnMeta
from leeroy_mind.talk.turns import Turn, TurnKind
from test_episodes import fight, gate_passed, pull

RAID = (HUMAN, 101, 102, 103, 104, 105)
HEIGAN = "Heigan the Unclean died"


@pytest.fixture
def clock():
    return engine_clock()


@pytest.fixture
def rig(store, clock, tmp_path):
    r = make_rig(store, clock, tmp_path, reply="fair enough", episodes=True)
    r.clock._yields = 0  # the awareness card reads mind.db on worker threads
    r.world.apply(Group(0, HUMAN, True, RAID), clock.now())
    yield r
    r.close()


def switch(r, **talk):
    r.engine.cfg = dataclasses.replace(r.engine.cfg, talk=dataclasses.replace(r.engine.cfg.talk, **talk))


def his_line(r, text, channel="raid", to=0):
    return r.store.insert_chat_line(Chat(0, channel, HUMAN, "Testmage", to, text, 533, 3456), session_id=None,
                                    origin="human")


def answer(r, channel="raid", text="how was that", guid=101):
    to = HUMAN if channel == "whisper" or channel.startswith("dm:") else 0
    line = his_line(r, text, channel if not channel.startswith(("dm:", "discord:", "voice:")) else "guild", to)
    return Turn(TurnKind.REPLY_HUMAN, guid, channel, to_guid=to, addressee=HUMAN, trigger_line=line)


def compose(r, t):
    c = run(r.engine._compose(t, TurnMeta("t"), live=False))
    return "\n\n".join(m["content"] for m in c.messages), c


def heigan(r, ago=60):
    """Heigan killed `ago` seconds before now, 4 s after the pull, with the whole raid."""
    return fight(r.store, r.clock.now() - ago, 4, members=RAID)


def block_of(prompt):
    head = prompt.index(HAPPENED_HEAD)
    return prompt[head:prompt.index("\n\n", head)].split("\n")[1:]


@pytest.mark.parametrize("channel", ["raid", "guild", "party", "whisper"])
def test_pipeline_fills_the_block_and_turn_facts(rig, channel):
    heigan(rig)
    t = answer(rig, channel)
    prompt, c = compose(rig, t)
    assert HAPPENED_HEAD in prompt
    lines = block_of(prompt)
    assert lines and lines[0].startswith("- " + HEIGAN) and "4 s after the pull" in lines[0]
    assert t.facts == tuple(x[2:] for x in lines)
    user = c.messages[1]["content"]
    instruction = user.split("\n\n")[-1]  # what she reads last
    assert HAPPENED_HEAD not in instruction and user.index(HAPPENED_HEAD) < len(user) - len(instruction)
    assert user.index("People here:") < user.index(HAPPENED_HEAD)


@pytest.mark.parametrize("channel", ["discord:general", "dm:101"])
def test_discord_turns_get_no_block(rig, channel):
    heigan(rig)
    t = answer(rig, channel)
    prompt, _ = compose(rig, t)
    assert "What just happened" not in prompt and t.facts == ()


def test_the_switch_off_means_no_block(rig):
    heigan(rig)
    switch(rig, episodes=False)
    t = answer(rig)
    prompt, _ = compose(rig, t)
    assert "What just happened" not in prompt and t.facts == ()


def test_nothing_happened_means_no_block(rig):
    t = answer(rig)
    prompt, _ = compose(rig, t)
    assert "What just happened" not in prompt and t.facts == ()


def test_she_gets_only_her_own_vantage(rig):
    """Her block is hers: a kill whose row does not list her is not in it."""
    fight(rig.store, rig.clock.now() - 60, 4, members=(HUMAN, 102))
    t = answer(rig, guid=101)
    prompt, _ = compose(rig, t)
    assert HEIGAN not in prompt and t.facts == ()


def test_block_facts_are_not_claim_support(rig):
    heigan(rig)
    t = answer(rig)
    _, c = compose(rig, t)
    assert t.facts and not any(f in s for f in t.facts for s in c.support)


def test_card_has_no_recent_events_when_episodes_on(rig):
    switch(rig, aware=True)
    heigan(rig)
    prompt, _ = compose(rig, answer(rig))
    assert "Recent events:" not in prompt and "Boss kill" not in prompt
    assert prompt.count("Heigan the Unclean") == 1 and HEIGAN in prompt
    switch(rig, episodes=False)
    off, _ = compose(rig, answer(rig))
    assert "Recent events:" in off and "Boss kill: Heigan the Unclean" in off
    assert "What just happened" not in off


def test_only_game_cards_leave_their_episodes_to_the_block(rig, monkeypatch):
    """The card leaves its episodes out (CardContext.recent False) exactly where the block is: a
    game channel or a whisper with [talk] episodes on."""
    from leeroy_mind.talk import awareness as live
    seen, real = {}, live.card

    def spy(sources, guid, *, context):
        seen[context.channel] = context.recent
        return real(sources, guid, context=context)
    monkeypatch.setattr(live, "card", spy)
    switch(rig, aware=True)
    for channel in ("raid", "guild", "whisper", "dm:101", "discord:general"):
        compose(rig, answer(rig, channel))
    assert seen == {"raid": False, "guild": False, "whisper": False, "dm:101": True,
                    "discord:general": True}
    switch(rig, episodes=False)
    compose(rig, answer(rig, "raid"))
    assert seen["raid"] is True


def _arathi(r, ago):
    end = r.clock.now() - ago
    for g in (HUMAN, 101):
        r.store.insert_game_event(BgJoin(0, 9, 3, g, "horde"), session_id=None, ts=end - 298)
    rows = tuple(BgRow(g, "horde", 3, 8, 0, 100, 0, 0, (2, 0)) for g in (HUMAN, 101))
    r.store.insert_game_event(BgScore(0, 9, 3, 529, 298_000, "horde", 0, 1600, rows), session_id=None, ts=end)


def test_fresh_match_only_in_the_block_not_twice(rig):
    """A scoreboard 2 min old: the block's, and the card leaves it out (ended_before)."""
    switch(rig, aware=True)
    _arathi(rig, 120)
    prompt, _ = compose(rig, answer(rig, "party"))
    assert prompt.count("Arathi Basin") == 1 and prompt.index("Arathi Basin") > prompt.index("What just happened")


def test_a_live_match_stays_in_the_card_once(rig):
    """C5: a match being played (its scoreboard 30 s old) is the card's match part, never dropped
    by ended_before and never in the block."""
    switch(rig, aware=True)
    now = rig.clock.now()
    for g in (HUMAN, 101):
        rig.store.insert_game_event(BgJoin(0, 12, 2, g, "horde"), session_id=None, ts=now - 400)
    rig.store.insert_game_event(BgUpdate(0, 12, 2, 300_000, 1, 2, (
        BgRow(HUMAN, "horde", 5, 9, 0, 0, 0, 0, (0, 0)), BgRow(101, "horde", 1, 3, 0, 0, 0, 0, (0, 0)))),
        session_id=None, ts=now - 30)
    heigan(rig)
    prompt, _ = compose(rig, answer(rig, "party"))
    assert prompt.count("Warsong Gulch") == 1
    assert prompt.index("In Warsong Gulch") < prompt.index("What just happened")


# -- restraint ([talk] restraint) -----------------------------------------------------------------

def restrained_rig(store, clock, tmp_path, reply, **kw):
    r = make_rig(store, clock, tmp_path, reply=reply, **kw)
    r.world.apply(Group(0, HUMAN, True, RAID), clock.now())
    return r


def say(r, t):
    """The turn through the whole pipeline: the lines she sent."""
    r.speak_turn(t)
    return [s.text for s in r.sent.says() if s.guid == t.speaker]


def test_an_unbacked_record_leaves_the_sent_line(store, clock, tmp_path):
    r = restrained_rig(store, clock, tmp_path, "new record lol, gg", restraint=True)
    try:
        sent = say(r, answer(r, "guild"))
        assert sent and not any("record" in x.casefold() for x in sent) and any("gg" in x for x in sent)
    finally:
        r.close()


def test_restraint_off_sends_the_line_as_written(store, clock, tmp_path):
    r = restrained_rig(store, clock, tmp_path, "new record lol, gg", restraint=False)
    try:
        sent = say(r, answer(r, "guild"))
        assert any("record" in x.casefold() for x in sent)
    finally:
        r.close()


def test_the_turns_facts_back_a_record_and_plain_lines_are_never_restrained(store, clock, tmp_path):
    r = restrained_rig(store, clock, tmp_path, "ok", restraint=True)
    try:
        t = answer(r, "guild")
        p = r.engine.personas.get(101)
        styled = lambda **kw: " ".join(s.line for s in r.engine._style(t, p, "new record lol, gg",
                                                                        close=False, **kw))
        assert "record" not in styled()
        assert "record" in styled(plain=True)  # his brb or back line's typing: never restrained
        t.facts = ("Heigan the Unclean died 60 s ago, 4 s after the pull, the fastest Heigan the Unclean "
                   "kill yet (previous best 21 s).",)
        assert "record" in styled()
        switch(r, restraint=False)
        t.facts = ()
        assert "record" in styled()
    finally:
        r.close()


@pytest.mark.parametrize("record", [True, False])
def test_a_record_kill_in_the_block_backs_her_claim(store, clock, tmp_path, record):
    """The block's facts reach restraint through Turn.facts: a record she saw stays in her line;
    the same kill with no earlier pull to beat is no record, and her claim of one goes."""
    r = restrained_rig(store, clock, tmp_path, "fastest heigan yet lol, gg", restraint=True, episodes=True)
    try:
        gate_passed(store)
        now = clock.now()
        if record:
            pull(store, "old", int((now - 86400) * 1000), 21, {HUMAN: 100})
        end = fight(store, now - 60, 4, members=RAID)
        pull(store, "now", end, 4, {HUMAN: 9900, 101: 100})
        sent = say(r, answer(r, "raid"))
        block = block_of(r.prompts()[-1])
        assert block and block[0].startswith("- " + HEIGAN)
        assert ("previous best 21 s" in block[0]) is record
        assert any("fastest" in x.casefold() for x in sent) is record
        assert any("gg" in x for x in sent)
    finally:
        r.close()



# -- Task 16: absence only when she was away (KEEP FAST) -----------------------------------------

def test_a_false_absence_leaves_the_sent_line(store, clock, tmp_path):
    r = restrained_rig(store, clock, tmp_path, "just saw this, yeah 8 works", restraint=True)
    try:
        sent = say(r, answer(r, "guild"))
        assert sent and not any("saw" in x.casefold() for x in sent)
        assert any("8 works" in x for x in sent)
    finally:
        r.close()


@pytest.mark.parametrize("channel", ["guild", "whisper", "dm:101", "discord:general"])
def test_her_absence_stays_only_when_her_shape_is_late_and_never_in_a_plain_line(
        store, clock, tmp_path, channel):
    """On every channel: a LATE shape or a late note her prompt was given (Turn.late_note: she
    was away) keeps her "just saw this"; her brb or back line (plain) is never restrained;
    anything else loses the claim, never the whole line."""
    from leeroy_mind.talk.shape import Shape, ShapeDraw
    r = restrained_rig(store, clock, tmp_path, "ok", restraint=True)
    try:
        t = answer(r, channel)
        p = r.engine.personas.get(101)
        styled = lambda text="just saw this, yeah 8 works", **kw: " ".join(
            s.line for s in r.engine._style(t, p, text, close=False, **kw))
        assert "saw" not in styled().casefold() and "8 works" in styled()
        assert "saw" in styled(plain=True).casefold()
        assert "saw" in styled("just saw this lol").casefold()  # nothing else to say: kept whole
        t.shape = ShapeDraw(Shape.LATE, 6, 1, None)
        assert "saw" in styled().casefold()
        t.shape = ShapeDraw(Shape.SHORT, 6, 1, None)
        assert "saw" not in styled().casefold()
        t.shape = None  # no shape, but her prompt's late note said she was only now seeing it
        t.late_note = True
        assert "saw" in styled().casefold()
        t.late_note = False
        assert "saw" not in styled().casefold()
        switch(r, restraint=False)
        assert "saw" in styled().casefold()
    finally:
        r.close()


# -- review round 1 -------------------------------------------------------------------------------

DALARAN, ORGRIMMAR = 4395, 1637


def test_the_block_reads_her_group_her_zone_and_his_line(store, clock, tmp_path):
    """The block's inputs as the pipeline wires them: his group (world.group), HER zone
    (world.place_of of the speaker, never his) and his line she answers (the trigger). His death in
    Dalaran: a member in his group elsewhere saw it, one outside it elsewhere did not, one outside
    it in Dalaran did; "how was that" puts the newest fact she shared with him (the wipe) first."""
    from leeroy_mind.protocol import Cast, Death, Member, Zone
    r = make_rig(store, clock, tmp_path, reply="fair enough", episodes=True)
    try:
        now = clock.now()
        where = {101: (ORGRIMMAR, 1), 102: (ORGRIMMAR, 1), 103: (DALARAN, 571), HUMAN: (DALARAN, 571)}
        members = [dataclasses.replace(m, zone=where.get(g, (10, 0))[0], map=where.get(g, (10, 0))[1])
                   for g, m in r.world.members.items()]
        members.append(Member(guid=HUMAN, name="Testmage", race=1, class_=8, gender=0, level=80, rank=0,
                              online=True, map=571, zone=DALARAN, spec_tab=-1))
        r.world.apply(Cast(0, tuple(members)), now)
        r.world.apply(Group(0, HUMAN, False, (HUMAN, 101)), now)
        store.insert_game_event(Zone(0, HUMAN, DALARAN, "Dalaran", map=571), session_id=None, ts=now - 3600)
        store.insert_game_event(Death(0, HUMAN, 571, 0), session_id=None, ts=now - 100)
        fight(store, now - 30, 10, state="wiped", members=(HUMAN, 101))

        def block(guid, text):
            prompt, _ = compose(r, answer(r, "guild", text=text, guid=guid))
            return block_of(prompt) if HAPPENED_HEAD in prompt else []
        mine = block(101, "ok cool")
        assert mine and mine[0].startswith("- Zan died 100 s ago")  # her group, another zone
        assert any(x.startswith("- Your group wiped on Heigan the Unclean") for x in mine)
        lifted = block(101, "how was that")
        assert lifted[0].startswith("- Your group wiped on Heigan the Unclean")  # his line points at it
        assert not any("Zan died" in x for x in block(102, "ok cool"))  # not his group, not his zone
        assert any(x.startswith("- Zan died") for x in block(103, "ok cool"))  # not his group, his zone
    finally:
        r.close()


def test_a_discord_line_keeps_its_record_claim(store, clock, tmp_path):
    """Restraint's record step runs on game turns only: a Discord or DM line has no block to back
    a claim, and her real-life "new pb at the gym" is hers to say."""
    r = restrained_rig(store, clock, tmp_path, "ok", restraint=True)
    try:
        p = r.engine.personas.get(101)
        for channel in ("dm:101", "discord:general"):
            t = Turn(TurnKind.REPLY_HUMAN, 101, channel, to_guid=HUMAN if channel.startswith("dm:") else 0,
                     addressee=HUMAN)
            line = " ".join(s.line for s in r.engine._style(t, p, "new pb at the gym today, so tired",
                                                             close=False))
            assert "new pb at the gym" in line, channel
        t = answer(r, "guild")
        line = " ".join(s.line for s in r.engine._style(t, p, "new pb at the gym today, so tired", close=False))
        assert "pb" not in line and "so tired" in line
    finally:
        r.close()


@pytest.mark.parametrize("case", ["block", "nothing", "off", "discord"])
def test_the_background_head_points_at_the_block_only_where_there_is_one(store, clock, tmp_path, case):
    """With no raid on, the grounding card is background. Where the turn carries the block its
    head says so (CARD_HEAD_EARLIER); a turn without one (nothing happened, [talk] episodes off, a
    Discord WoW channel) reads CARD_HEAD_BACKGROUND, which points at nothing."""
    from leeroy_mind.talk import grounding as g
    r = make_rig(store, clock, tmp_path, reply="fair enough", episodes=case != "off", wow_grounding=True)
    try:
        r.world.apply(Group(0, HUMAN, True, RAID), clock.now())
        if case != "nothing":
            heigan(r)
        prompt, _ = compose(r, answer(r, "discord:strategy" if case == "discord" else "guild"))
        assert g.CARD_HEAD not in prompt
        if case == "block":
            assert HAPPENED_HEAD in prompt and g.CARD_HEAD_EARLIER + "\n- You:" in prompt
            assert prompt.index(g.CARD_HEAD_EARLIER) < prompt.index(HAPPENED_HEAD)
        else:
            assert HAPPENED_HEAD not in prompt and g.CARD_HEAD_EARLIER not in prompt
            assert g.CARD_HEAD_BACKGROUND + "\n- You:" in prompt
    finally:
        r.close()



def test_his_meter_share_reaches_the_block_by_his_character_name(rig, store, clock):
    """Codex round (#571): the rig's human is called Zan and plays Testmage; his addon's rows name
    Testmage. The block reads his share by his character's name and says Zan."""
    rows = ["Details!: Damage Done for Heigan the Unclean [0:04 EF]",
            "1. Testmage .......... 5.13M (327.4k, 91.8%)", "2. Arkon .......... 168.0k (10.5k, 3.0%)"]
    now = clock.now()
    for i, row in enumerate(rows):
        with store.transaction():
            store.conn.execute(
                "INSERT INTO chat_line(ts, channel, from_guid, from_name, to_guid, text, map, zone, origin) "
                "VALUES (?,?,?,?,?,?,?,?,?)", (now - 30 + i, "raid", HUMAN, "Testmage", 0, row, 533, 3456, "human"))
    t = answer(rig, "raid", text="ok")
    prompt, _ = compose(rig, t)
    paste = [x for x in block_of(prompt) if "pasted" in x]
    assert paste and paste[0].startswith("- Zan pasted") and "he did 91.8%" in paste[0]
    assert "you were 2nd" in paste[0] and "Testmage" not in paste[0]


# -- Task 19: no stage directions, fewer vocatives and hedges -------------------------------------

@pytest.fixture
def no_keeps(monkeypatch):
    """Every vocative and hedge goes (the keep draws never keep)."""
    from leeroy_mind.talk import restraint
    monkeypatch.setattr(restraint, "KEEP_VOCATIVE_P", 0.0)
    monkeypatch.setattr(restraint, "KEEP_HEDGE_P", 0.0)


@pytest.mark.parametrize("channel", ["guild", "whisper", "dm:101", "discord:general"])
def test_asides_vocatives_and_hedges_leave_her_line(store, clock, tmp_path, channel, no_keeps):
    """On every channel her stage direction, the epithet and the filler hedge go and her words
    stay; his name (Zan) goes only from a private line. Never from a plain line, nor with the
    switch off."""
    r = restrained_rig(store, clock, tmp_path, "ok", restraint=True)
    try:
        t = answer(r, channel)
        p = r.engine.personas.get(101)
        styled = lambda text, **kw: " ".join(s.line for s in r.engine._style(t, p, text, close=False, **kw))
        line = "Zan, [moans softly] honestly, that was fun, my king"
        out = styled(line)
        assert "moans" not in out and "honest" not in out.casefold() and "king" not in out
        assert "that was fun" in out.casefold()
        assert ("zan" in out.casefold()) is (channel in ("guild", "discord:general"))
        assert "moans" in styled(line, plain=True)
        switch(r, restraint=False)
        assert "moans" in styled(line)
    finally:
        r.close()


def test_an_aside_an_epithet_and_a_hedge_leave_the_sent_line(store, clock, tmp_path, no_keeps):
    r = restrained_rig(store, clock, tmp_path, "[laughs] honestly, that was a clean pull, my king",
                       restraint=True)
    try:
        sent = say(r, answer(r, "guild"))
        assert sent and not any("laughs" in x or "honest" in x.casefold() or "king" in x for x in sent)
        assert any("that was a clean pull" in x for x in sent)
    finally:
        r.close()
