"""His "release and run back" inside an instance: a released member never finds the way back in, so
nobody releases. While he is alive and out of combat the raid lead says playerbots' `summon` for
him, which raises the dead at his side; otherwise she tells him the word. Outside, all as before."""

import asyncio
import itertools
import json

import pytest

from conftest import run
from leeroy_mind.guild.protocol import StringDo
from leeroy_mind.protocol import Boss, Chat, Death, Hello, HumanSay, Login, Member, Resurrect
from leeroy_mind.raidlead.service import KEY, attach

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
        assert "Done, confirmed by the game" in turn.instruction and "Belra" in turn.instruction
        assert "Not for" not in turn.instruction and "release" not in turn.instruction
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
        assert "Dunna" in confirmed and "Belra" not in confirmed and "Ebbo" not in confirmed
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
        assert "Done, confirmed by the game" in app.guild.source.turns[0].instruction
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


def test_a_summon_the_game_refused_leaves_him_the_word(app):
    async def main():
        service = await party(app)
        app.bridge.acks.append((False, "human_offline"))
        await order(app, service)
        assert told(app) == [("party", "summon", "")] and orders(app) == []
        assert "`summon`" in answer(app)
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
