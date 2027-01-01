"""His "release and run back" inside an instance: a released member never finds the way back in, so
nobody releases. While he is alive and out of combat the raid lead says playerbots' `summon` for
him, which raises the dead at his side; otherwise she tells him the word. Outside, all as before."""

import asyncio
import itertools
import json

import pytest

from conftest import run
from engine_rig import make_rig, save_member
from leeroy_mind.bridge import AckTimeout, ConnectionLost, NotConnected
from leeroy_mind.guild.protocol import StringDo
from leeroy_mind.protocol import Boss, Chat, Death, Hello, HumanSay, Login, Member, Resurrect
from leeroy_mind.raidlead.protocol import RaidLead
from leeroy_mind.raidlead.service import KEY, attach
from leeroy_mind.storage.prune import KEEP_DAYS
from leeroy_mind.talk.turns import TurnKind

from .rig import CAST, HUMAN, done, drain, make_app, ready

BLACKROCK, JADE_SERPENT, ICECROWN = 645, 960, 631
NORTHREND, ALTERAC_VALLEY, SLAVERY_VALLEY = 571, 30, 801
LINE_IDS = itertools.count(5000)


@pytest.fixture
def app(store, clock, tmp_path):
    return make_app(store, clock, tmp_path)


async def party(app, *, members=tuple(CAST), raid=False, alive=True):
    """His group with a raid lead; `alive`: the mind saw him log in and nothing kill him since."""
    service = await ready(app, raid=raid, members=members)
    if alive:
        await service.event(Login(0, HUMAN, True))
    await drain(service)
    app.bridge.sent.clear()
    return service


async def order(app, service, text="release and run back", *, map=BLACKROCK, channel="party", during=None):
    """His line, and the time the summon takes; `during` runs one second after he gave it."""
    ev = Chat(ts=0, channel=channel, from_guid=HUMAN, from_name="Rowan", to_guid=0, text=text, map=map, zone=0)
    line_id = next(LINE_IDS)
    claimed = service.claims(ev, line_id)
    await service.event(ev)
    task = asyncio.create_task(drain(service))
    await app.clock.advance(1)
    if during is not None:
        await during()
    await app.clock.advance(14)
    await asyncio.wait_for(task, 5)
    return claimed


def told(app):
    """What was said in his name."""
    return [(c.channel, c.text, c.to_name) for c in app.bridge.sent if isinstance(c, HumanSay)]


def switch_and_word(app):
    """The questions for native's switch and what was said, in their order."""
    return [c.action if isinstance(c, RaidLead) else c.to_name or c.channel
            for c in app.bridge.sent if isinstance(c, (RaidLead, HumanSay))]


def asked(app):
    return [c.guid for c in app.bridge.sent if isinstance(c, StringDo)]


def orders(app):
    return [(c.param, set(c.guids)) for c in app.guild.ports.sent]


def answer(app):
    """The one line she owes him, as the model gets it."""
    [(turn, owed, _)] = app.guild.source.marks
    assert owed and app.guild.ports.said == []
    return turn.instruction


def only_the_word(app):
    """Nobody released, nobody summoned: she tells him the word."""
    assert orders(app) == [] and told(app) == []
    text = answer(app)
    assert "`summon`" in text
    return text


# -- the summon ----------------------------------------------------------------------------------

@pytest.mark.parametrize("map_id", [BLACKROCK, JADE_SERPENT, ICECROWN])
def test_in_an_instance_the_dead_are_summoned_and_nobody_releases(app, map_id):
    async def main():
        service = await party(app)
        await service.event(Death(0, 102, map_id, 0))
        assert await order(app, service, map=map_id) == "order"
        assert told(app) == [("party", "summon", "")]
        assert orders(app) == [("follow", set(CAST))]
        [(turn, owed, _)] = app.guild.source.marks
        assert owed  # a pull right after it holds her answer, and does not end it
        assert "back on their feet: Belra." in turn.instruction
        assert "alive and following Rowan: Arkon, Coros, Dunna, Ebbo." in turn.instruction
        assert "Not for" not in turn.instruction and "`summon`" not in turn.instruction
    run(main())


def test_a_raid_hears_the_word_in_raid_chat(app):
    async def main():
        service = await party(app, raid=True)
        await order(app, service, map=ICECROWN, channel="raid")
        assert told(app) == [("raid", "summon", "")]
    run(main())


def test_who_is_not_up_yet_is_asked_once_more_and_named_if_still_down(app):
    async def main():
        service = await party(app)
        app.guild.ports.jobs.append(lambda c: done(c, skip=[(102, "dead"), (104, "elsewhere"), (105, "busy")]))
        app.guild.ports.jobs.append(lambda c: done(c, skip=[(102, "dead")]))
        await order(app, service)
        assert told(app) == [("party", "summon", "")]
        assert orders(app) == [("follow", set(CAST)), ("follow", {102, 104})]
        [(turn, _, _)] = app.guild.source.marks
        confirmed, missed = turn.instruction.split("Not for ")
        assert "alive and following Rowan: Arkon, Coros, Dunna." in confirmed and "on their feet" not in confirmed
        assert "type `summon` in party chat" in missed  # one is still down
        assert "Belra (they're dead)" in missed and "Ebbo (they're busy)" in missed and "Dunna" not in missed
    run(main())


def test_a_summon_ends_the_holds_it_overrides(app):
    async def main():
        service = await party(app)
        service.held = {103: app.clock.now(), 104: app.clock.now()}
        app.guild.ports.jobs.append(lambda c: done(c, skip=[(104, "busy")]))
        await order(app, service)
        assert set(service.held) == {104}
        assert set(json.loads(app.store.get_meta(KEY))["held"]) == {"104"}
    run(main())


def test_without_a_raid_lead_one_of_those_he_ordered_answers(app):
    async def main():
        service = await party(app, members=(102, 104))  # no officer among them, so no lead by default
        assert service.lead() is None
        await service.event(Death(0, HUMAN, BLACKROCK, 0))
        await order(app, service)
        assert "Rowan is dead" in only_the_word(app) and app.guild.source.turns[0].speaker == 102
    run(main())


def test_a_group_that_breaks_meanwhile_gets_no_order(app):
    async def main():
        service = await party(app)

        async def broken():
            service._break("test")
        await order(app, service, during=broken)
        assert told(app) == [("party", "summon", "")] and orders(app) == []
    run(main())


@pytest.mark.parametrize("text,whom", [("Belra, release", {102: "Belra"}),
                                       ("tanks, release", {101: "Arkon", 105: "Ebbo"})])
def test_an_order_for_some_is_whispered_to_them_alone(app, text, whom):
    """The group's channel would bring everybody; playerbots takes a whisper for its one reader."""
    async def main():
        service = await party(app)
        await order(app, service, text)
        assert told(app) == [("whisper", "summon", name) for name in whom.values()]
        assert orders(app) == [("follow", set(whom))]
        assert f"following Rowan: {', '.join(whom.values())}." in app.guild.source.turns[0].instruction
    run(main())


def test_the_whispers_never_come_near_the_flood_limit(app):
    """The core mutes a player at ten lines within a second (ChatFlood.MessageCount)."""
    async def main():
        service, at, send = await party(app), [], app.bridge.send

        async def timed(cmd, **kw):
            if isinstance(cmd, HumanSay):
                at.append(app.clock.now())
            return await send(cmd, **kw)
        app.bridge.send = timed
        await order(app, service, "tanks, release")
        assert len(at) == 2 and at[1] - at[0] >= 0.2
    run(main())


def whisper(text, to=102):
    return Chat(ts=0, channel="whisper", from_guid=HUMAN, from_name="Rowan", to_guid=to, text=text,
                map=BLACKROCK, zone=0)


def test_the_whisper_the_game_reports_back_is_no_talk(app):
    """Typed in the group a bot command is no talk, whispered it is: she would answer her own summon."""
    async def main():
        service = await party(app)

        async def reported():
            assert service.claims(whisper("summon", to=104), 1) is False  # one he typed to another
            assert service.claims(whisper("summon back when?"), 2) is False
            back = whisper("summon")
            assert service.claims(back, 3) == "order"
            await service.event(back)
            assert service.claims(whisper("summon"), 4) is False  # each whisper answers for one line
        await order(app, service, "Belra, release", during=reported)
        assert told(app) == [("whisper", "summon", "Belra")] and orders(app) == [("follow", {102})]
    run(main())


def test_a_whisper_the_game_never_reported_is_forgotten(app):
    async def main():
        service = await party(app)
        await order(app, service, "Belra, release")
        await app.clock.advance(30)
        assert service.claims(whisper("summon"), 5) is False
    run(main())


# -- when she only tells him the word ------------------------------------------------------------

def test_while_he_is_dead_nobody_is_summoned(app):
    async def main():
        service = await party(app)
        await service.event(Death(0, HUMAN, BLACKROCK, 0))
        await order(app, service)
        assert "Rowan is dead" in only_the_word(app) and asked(app) == []
        await service.event(Resurrect(0, HUMAN))
        await order(app, service)
        assert told(app) == [("party", "summon", "")]
    run(main())


def test_a_login_does_not_bring_him_back_to_life(app):
    async def main():
        service = await party(app)
        await service.event(Death(0, HUMAN, BLACKROCK, 0))
        await service.event(Login(0, HUMAN, True))
        await order(app, service)
        assert "Rowan is dead" in only_the_word(app)
    run(main())


def stored(app, *events, days=0):
    for ev in events:
        app.store.insert_game_event(ev, session_id=None, ts=app.clock.now() - days * 86400)


@pytest.mark.parametrize("before,known", [
    ([], True), ([Death(0, HUMAN, BLACKROCK, 0)], False),
    ([Death(0, HUMAN, BLACKROCK, 0), Resurrect(0, HUMAN)], True),
    ([Resurrect(0, HUMAN), Death(0, HUMAN, BLACKROCK, 0), Resurrect(0, 102)], False),
    ([Death(0, 102, BLACKROCK, 0)], True)])
def test_a_login_after_an_unanswered_death_leaves_his_life_unknown(app, before, known):
    """A login tells nothing of his life: the last the mind stored of it does (it saw him die, was
    restarted while he was away, and he comes back as he left)."""
    async def main():
        stored(app, *before)
        service = await party(app)
        await order(app, service)
        if known:
            assert told(app) == [("party", "summon", "")]
            return
        text = only_the_word(app)
        assert "can't tell from here whether Rowan is alive" in text and asked(app) == []
        await service.event(Resurrect(0, HUMAN))
        await order(app, service)
        assert told(app) == [("party", "summon", "")]
    run(main())


def test_a_death_older_than_the_rezzes_kept_counts_for_nothing(app):
    """storage/prune.py keeps a rez for a week and a death on a raid's map for ever."""
    async def main():
        stored(app, Death(0, HUMAN, ICECROWN, 0), days=KEEP_DAYS["resurrect"] + 1)
        service = await party(app)
        await order(app, service)
        assert told(app) == [("party", "summon", "")]
    run(main())


def test_a_member_logging_in_says_nothing_about_him(app):
    async def main():
        service = await party(app, alive=False)
        await service.event(Login(0, 102, False))
        await order(app, service)
        only_the_word(app)
    run(main())


def test_after_a_new_connection_his_life_is_not_known(app):
    async def main():
        service = await party(app)
        await service.event(Hello(0, "mod-leeroy", "1", 21, HUMAN, ("raidlead",)))
        await service._probe()
        await order(app, service)
        text = only_the_word(app)
        assert "Rowan is dead" not in text and "fight" not in text
    run(main())


def test_in_a_trash_fight_nobody_is_summoned(app):
    """The mind sees no trash fight: native says "combat" to a string it would refuse here anyway."""
    async def main():
        service = await party(app)
        app.bridge.strings = lambda c: "combat"
        await order(app, service)
        assert "fight" in only_the_word(app) and len(asked(app)) == 1
    run(main())


def test_in_a_boss_fight_nobody_is_summoned_and_nothing_is_asked(app):
    async def main():
        service = await party(app)
        boss = Boss(0, BLACKROCK, 77, 0, "", "engaged", (HUMAN, 101, 104))
        app.raid.on_boss(boss, app.clock.now())
        await order(app, service)
        assert "fight" in only_the_word(app) and asked(app) == []
    run(main())


def test_the_question_is_a_wave_and_goes_past_the_dead(app):
    async def main():
        service = await party(app)
        await service.event(Death(0, 101, BLACKROCK, 0))
        app.bridge.strings = lambda c: "dead" if c.guid == 102 else "in_instance"  # she died unseen
        await order(app, service)
        assert asked(app) == [102, 103] and told(app) == [("party", "summon", "")]
        assert {(c.kind, c.emote, c.target_guid) for c in app.bridge.sent if isinstance(c, StringDo)} == {
            ("emote", "wave", HUMAN)}
    run(main())


def test_with_his_whole_group_dead_a_member_outside_it_is_asked(app):
    """Her own fight is not his: only "in_instance" says that he is in none."""
    async def main():
        service = await party(app, members=(101, 102))
        for guid in (101, 102):
            await service.event(Death(0, guid, BLACKROCK, 0))
        app.bridge.strings = lambda c: "combat" if c.guid == 103 else "in_instance"
        await order(app, service)
        assert asked(app) == [103, 104] and told(app) == [("party", "summon", "")]
        assert orders(app) == [("follow", {101, 102})]
    run(main())


@pytest.mark.parametrize("code", ["off", "human_offline", "busy:realm_owner", ""])
def test_without_an_answer_about_his_fight_nobody_is_summoned(app, code):
    async def main():
        service = await party(app)
        app.bridge.strings = lambda c: code
        await order(app, service)
        assert "Rowan is dead" not in only_the_word(app)
        assert 1 <= len(asked(app)) <= 8
    run(main())


def test_an_order_for_one_he_cannot_have_now_names_the_whisper(app):
    async def main():
        service = await party(app)
        await service.event(Death(0, HUMAN, BLACKROCK, 0))
        await order(app, service, "Belra, release")
        said = only_the_word(app)
        assert "whisper Belra `summon`" in said
    run(main())


@pytest.mark.parametrize("refused", [(False, "human_offline"), NotConnected("")])
def test_a_summon_the_game_refused_leaves_him_the_word(app, refused):
    async def main():
        service = await party(app)
        app.bridge.says.append(refused)
        await order(app, service)
        assert told(app) == [("party", "summon", "")] and orders(app) == []
        assert "`summon`" in answer(app) and "didn't take" in answer(app)
    run(main())


@pytest.mark.parametrize("job", [None, lambda c: done(c, skip=[(g, "dead") for g in c.guids])])
def test_a_summon_that_raised_nobody_is_never_called_done(app, job):
    async def main():
        service = await party(app)
        app.guild.ports.jobs.extend([job, job])
        await order(app, service)
        text = answer(app)
        assert "`summon`" in text and "confirmed nobody" in text and "Done" not in text
    run(main())


LOST = [AckTimeout(""), ConnectionLost(""), TimeoutError()]


@pytest.mark.parametrize("lost", LOST)
def test_a_summon_nobody_answered_for_may_have_been_heard(app, lost):
    """The ack is lost, the word may not be: who gets up tells, and it is not said again."""
    async def main():
        service = await party(app)
        await service.event(Death(0, 102, BLACKROCK, 0))
        app.bridge.says.append(lost)
        app.guild.ports.jobs.append(lambda c: done(c, skip=[(102, "dead")]))
        await order(app, service)
        assert told(app) == [("party", "summon", "")]
        assert orders(app) == [("follow", set(CAST)), ("follow", {102})]
        assert "back on their feet: Belra." in answer(app) and "didn't take" not in answer(app)
    run(main())


@pytest.mark.parametrize("lost", LOST)
def test_with_nobody_up_it_stays_unclear_whether_the_word_got_through(app, lost):
    async def main():
        service = await party(app)
        app.bridge.says.append(lost)
        app.guild.ports.jobs.extend([lambda c: done(c, skip=[(g, "dead") for g in c.guids])] * 2)
        await order(app, service)
        assert told(app) == [("party", "summon", "")] and len(orders(app)) == 2
        text = answer(app)
        assert "isn't clear whether" in text and "`summon`" in text
        assert "didn't take" not in text and "was said, but" not in text
    run(main())


def test_a_bridge_that_went_and_came_back_is_asked_who_is_up(app):
    """The ack is lost with its connection. The new one knows nothing of the switch, so it is asked first."""
    async def main():
        service = await party(app)
        await service.event(Death(0, 102, BLACKROCK, 0))
        app.bridge.says.append(ConnectionLost(""))

        async def back():
            await service.connection(False)
            await service.connection(True)
            await service.event(Hello(0, "mod-leeroy", "1", 21, HUMAN, ("raidlead",)))
        await order(app, service, during=back)
        assert told(app) == [("party", "summon", "")] and orders(app) == [("follow", set(CAST))]
        assert "back on their feet: Belra." in answer(app)
    run(main())


def test_a_bridge_that_stays_away_leaves_her_the_answer_for_later(app):
    async def main():
        service = await party(app)
        app.bridge.says.append(ConnectionLost(""))
        await order(app, service, during=lambda: service.connection(False))
        assert told(app) == [("party", "summon", "")] and orders(app) == []
        assert "isn't clear whether" in answer(app)
    run(main())


@pytest.mark.parametrize("came", [(AckTimeout(""), (True, "")), ((True, ""), AckTimeout("")),
                                  ((True, ""), (False, "bad_target"))])
def test_one_whisper_that_got_through_counts_for_the_order(app, came):
    async def main():
        service = await party(app)
        app.bridge.says.extend(came)
        app.guild.ports.jobs.extend([lambda c: done(c, skip=[(g, "dead") for g in c.guids])] * 2)
        await order(app, service, "tanks, release")
        assert len(told(app)) == 2 and "was said, but" in answer(app)
    run(main())


def test_a_lost_whisper_reported_back_later_is_no_talk(app):
    """It may have been said: then the game reports it, as it does every whisper of his."""
    async def main():
        service = await party(app)
        app.bridge.says.append(AckTimeout(""))

        async def reported():
            assert service.claims(whisper("summon"), 3) == "order"
        await order(app, service, "Belra, release", during=reported)
    run(main())


# -- native's switch -----------------------------------------------------------------------------

def test_the_switch_is_asked_right_before_the_word(app):
    """human_say knows nothing of Leeroy.RaidLead.Enable, which stops every other order in native."""
    async def main():
        service = await party(app)
        await order(app, service)
        assert switch_and_word(app) == ["probe", "party"]
        app.bridge.sent.clear()
        await order(app, service, "tanks, release")
        assert switch_and_word(app) == ["probe", "Arkon", "probe", "Ebbo"]
    run(main())


@pytest.mark.parametrize("no", [(False, "raidlead_off"), (False, "human_offline"), AckTimeout(""), NotConnected("")])
def test_without_a_yes_from_the_switch_nobody_is_summoned(app, no):
    async def main():
        service = await party(app)
        app.bridge.switch.append(no)
        await order(app, service)
        assert "Rowan is dead" not in only_the_word(app)
        assert service.native is (False if no == (False, "raidlead_off") else True)
    run(main())


@pytest.mark.parametrize("switch,whispered", [
    ([(True, ""), (False, "raidlead_off")], [("whisper", "summon", "Arkon")]),
    ([(False, "raidlead_off"), (True, "")], []), ([AckTimeout(""), (True, "")], [])])
def test_a_switch_that_is_not_on_ends_the_whispers(app, switch, whispered):
    async def main():
        service = await party(app)
        app.bridge.switch.extend(switch)
        await order(app, service, "tanks, release")
        assert told(app) == whispered and orders(app) == []
        assert "whisper `summon` to each of them" in answer(app)
    run(main())


@pytest.mark.parametrize("ends", ["group", "death"])
def test_no_whisper_follows_once_he_died_or_the_group_broke(app, ends):
    async def main():
        service, send = await party(app), app.bridge.send

        async def ended(cmd, **kw):
            if isinstance(cmd, HumanSay):
                if ends == "group":
                    service._break("test")
                else:
                    await service.event(Death(0, HUMAN, BLACKROCK, 0))
            return await send(cmd, **kw)
        app.bridge.send = ended
        await order(app, service, "tanks, release")
        assert told(app) == [("whisper", "summon", "Arkon")]
    run(main())


# -- what a follow proves ------------------------------------------------------------------------

def test_the_living_who_follow_were_not_brought_back(app):
    """Muted, his word is queued and never heard: the living follow all the same, wherever they are."""
    async def main():
        service = await party(app)
        await service.event(Death(0, 102, BLACKROCK, 0))
        app.guild.ports.jobs.extend([lambda c: done(c, skip=[(102, "dead")])] * 2)
        await order(app, service)
        text = answer(app)
        assert "alive and following Rowan: Arkon, Coros, Dunna, Ebbo." in text and "on their feet" not in text
        assert "Belra (they're dead)" in text and "type `summon` in party chat" in text
        assert "don't say that anybody stands at Rowan's side" in text
        [(_, _, said, _)] = await she_said(app, "on our way, but Belra's still down")
        assert said == 'type "summon" in party chat once you\'re alive and out of combat'
    run(main())


def test_one_the_game_called_dead_before_is_back_on_their_feet(app):
    async def main():
        service = await party(app)
        app.guild.ports.jobs.append(lambda c: done(c, skip=[(104, "dead"), (105, "elsewhere")]))
        await order(app, service)
        text = answer(app)
        assert "back on their feet: Dunna." in text and "following Rowan: Arkon, Belra, Coros, Ebbo." in text
    run(main())


def test_a_death_from_before_a_new_connection_proves_nothing(app):
    """The rez may have gone unseen: she follows him, and nobody knows that she was down."""
    async def main():
        service = await party(app)
        await service.event(Death(0, 102, BLACKROCK, 0))
        await service.event(Hello(0, "mod-leeroy", "1", 21, HUMAN, ("raidlead",)))
        await service._probe()
        await service.event(Login(0, HUMAN, True))
        await order(app, service)
        assert "on their feet" not in answer(app) and "Belra" in answer(app)
    run(main())


# -- the word itself -----------------------------------------------------------------------------

async def she_said(app, *lines):
    [then] = app.guild.source.then
    await then(list(lines))
    return app.guild.ports.said


@pytest.mark.parametrize("text,sentence", [
    ("release and run back", 'type "summon" in party chat once you\'re alive and out of combat'),
    ("Belra, release", 'whisper Belra "summon" once you\'re alive and out of combat'),
    ("tanks, release", 'whisper "summon" to each of them once you\'re alive and out of combat')])
def test_a_line_without_the_word_gets_it_in_a_fixed_sentence(app, text, sentence):
    async def main():
        service = await party(app)
        await service.event(Death(0, HUMAN, BLACKROCK, 0))
        await order(app, service, text)
        [(_, channel, said, kind)] = await she_said(app, "you're dead, I can't have them summoned")
        assert (channel, said, kind) == ("party", sentence, TurnKind.CALLOUT)
    run(main())


@pytest.mark.parametrize("lines,fixed", [
    (["get up first, then type summon"], 0), (["up first", 'then "summon", ok?'], 0),
    (["Summon us once you're up"], 1), ([], 1)])
def test_the_word_counts_only_as_he_has_to_type_it(app, lines, fixed):
    """playerbots knows it in small letters alone; a line that never went out has not said it."""
    async def main():
        service = await party(app)
        await service.event(Death(0, HUMAN, BLACKROCK, 0))
        await order(app, service)
        assert len(await she_said(app, *lines)) == fixed
    run(main())


@pytest.mark.parametrize("typing", [False, True])
def test_the_fixed_sentence_is_not_said_to_a_group_that_broke(app, typing):
    """Before it, or while she types it."""
    async def main():
        service, say = await party(app), app.guild.ports.say
        await service.event(Death(0, HUMAN, BLACKROCK, 0))
        await order(app, service)

        async def typed(*args, **kw):
            service._break("test")
            return await say(*args, **kw)
        if typing:
            app.guild.ports.say = typed
        else:
            service._break("test")
        assert await she_said(app, "you're dead") == []
    run(main())


def test_her_typos_never_reach_the_word(app, store, clock, tmp_path):
    """The fixed sentence is there to be typed after her: through the real pipeline, from a member
    who mistypes as often as a persona may, it goes out letter for letter."""
    async def main():
        service = await party(app)
        await service.event(Death(0, HUMAN, BLACKROCK, 0))
        await order(app, service)
        save_member(store, app.guild.source.turns[0].speaker, typo_rate=0.15, split_rate=0.0)
        r = make_rig(store, clock, tmp_path / "engine")

        async def say(guid, channel, text, **kw):
            task = asyncio.create_task(r.engine.say_as(guid, channel, text, **kw))
            await r.advance(61)
            return task.result()
        app.guild.ports.say = say
        for _ in range(12):
            await she_said(app, "get up first")
        lines = [c.text for c in r.sent.says()]
        assert lines == ['type "summon" in party chat once you\'re alive and out of combat'] * 12
    run(main())


def test_with_all_of_them_up_no_word_is_owed(app):
    async def main():
        service = await party(app)
        await order(app, service)
        assert app.guild.source.then == [None]
    run(main())


# -- the place -----------------------------------------------------------------------------------

@pytest.mark.parametrize("map_id", [0, NORTHREND, ALTERAC_VALLEY, SLAVERY_VALLEY])
def test_outside_an_instance_all_is_as_before(app, map_id):
    async def main():
        service = await party(app)
        await order(app, service, map=map_id)
        assert orders(app) == [("release", set(CAST))] and told(app) == [] and asked(app) == []
        [(turn, owed, _)] = app.guild.source.marks
        assert not owed and "the dead release and run back" in turn.instruction
    run(main())


def me(app, map_id):
    app.world.members[HUMAN] = Member(guid=HUMAN, name="Rowan", race=10, class_=8, gender=1, level=80, rank=0,
                                      online=True, map=map_id, zone=0, spec_tab=0)


@pytest.mark.parametrize("map_id,what", [(BLACKROCK, "follow"), (NORTHREND, "release")])
def test_a_spoken_order_goes_by_the_map_he_was_last_seen_on(app, map_id, what):
    async def main():
        service = await party(app)
        me(app, map_id)
        await order(app, service, map=map_id, channel="voice:raid")
        assert orders(app) == [(what, set(CAST))]
        assert told(app) == ([("party", "summon", "")] if what == "follow" else [])
    run(main())


def test_from_a_place_nobody_knows_nobody_releases(app):
    """A spoken line carries map 0 when the mind has never seen him (voice/heard.py), an older
    native's zone event -1."""
    async def main():
        service = await party(app)
        await order(app, service, map=0, channel="voice:raid")
        assert "can't tell" in only_the_word(app) and asked(app) == []
        app.guild.source.marks.clear()
        await order(app, service, map=-1)
        assert "can't tell" in only_the_word(app)
    run(main())


def test_an_order_the_model_read_follows_the_same_rule(app):
    async def main():
        app.llm._script = lambda model, messages: json.dumps(
            {"order": "release", "who": "everyone", "member": "", "confidence": 0.95})
        service = await party(app)
        await order(app, service, "everyone release your spirits and get in here again")
        assert told(app) == [("party", "summon", "")] and orders(app) == [("follow", set(CAST))]
    run(main())


def test_the_raid_lead_hears_his_logins(app, tmp_path):
    (tmp_path / "mind.toml").write_text("[raidlead]\nenabled = true\n", encoding="utf-8")
    kinds = []
    app.register_event_handler = lambda kind, handler: kinds.append(kind)
    app.register_connection_hook = app.register_background = app.register_shutdown_drain = lambda fn: None
    assert attach(app) is not None
    assert {"login", "death", "resurrect"} <= set(kinds)
