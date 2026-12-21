"""His claims find their slot (2026-12-19: 1126 drops on record and none of them claimed)."""
import asyncio
import logging

import pytest

from leeroy_mind.guild.config import GuildConfig
from leeroy_mind.guild.loot import _put
from leeroy_mind.guild.protocol import GiveLoot
from leeroy_mind.guild.session import RaidSession
from leeroy_mind.guild.upgrades import ItemInfo
from leeroy_mind.protocol import Chat, LootDrop, LootItem

from .test_loot_wire import WINDOW, _setup


def link(item, name="Testblade"):
    return f"|cffa335ee|Hitem:{item}:0:0:0:0:0:0:0:83|h[{name}]|h|r"


async def opened(fake, *, receipts=False):
    armory, plan = _setup(fake)
    for item in (50002, 50003):
        armory._items[item] = ItemInfo(item, f"Testblade {item}", 4, 264, 17, 2, 8, -1, frozenset({4}))
    fake.loot_receipts = receipts
    with fake.conn:
        _put(fake.conn, "guild_id", 21)
    session = await RaidSession.open(fake, GuildConfig(loot_receipts=receipts), armory, plan)
    assert session.bind_instance(77)
    return session


def boss(*items, source=36597, **more):
    return LootDrop(0, 631, 77, source, tuple(LootItem(item, "Testblade", 4, i) for i, item in enumerate(items)), **more)


def slots(session):
    """(item, claimed, the number he named) in the order the drops were called."""
    rows = sorted((row for _, row in session.loot._records()), key=lambda row: row["ordinal"])
    return [(row["item_id"], row["human_claimed"], row.get("human_bid")) for row in rows]


def gives(fake):
    return [cmd for cmd in fake.sent if isinstance(cmd, GiveLoot)]


def test_the_window_is_a_minute_and_the_call_says_how_to_claim(fake, clock):
    async def go():
        session = await opened(fake)
        await session.on_loot_drop(boss(50001))
        assert fake.said[-1] == (104, "raid", "Testblade: bids to me. link it or say need")
        await clock.advance(59, step=59)
        session.loot.on_human_chat("need")
        await session.tick()
        assert gives(fake) == []
        await clock.advance(1, step=1)
        await session.tick()
        assert [cmd.to_guid for cmd in gives(fake)] == [1]
        assert [tuple(r) for r in fake.conn.execute("SELECT guid,delta FROM dkp_ledger WHERE reason='item'")] == [(1, -80.0)]
    assert WINDOW == 60
    asyncio.run(go())


def test_a_linked_item_picks_its_own_slot_of_a_boss_with_several_drops(fake, clock):
    async def go():
        session = await opened(fake)
        await session.on_loot_drop(boss(50001, 50002, 50003))
        session.loot.on_human_chat(f"10 dkp for {link(50003)}")
        assert slots(session) == [(50001, False, None), (50002, False, None), (50003, True, 10)]
        await clock.advance(WINDOW, step=WINDOW)
        await session.tick()
        assert {cmd.item_id: cmd.to_guid for cmd in gives(fake)} == {50001: 105, 50002: 105, 50003: 1}
        # The number is kept for later rules; today he pays the list price
        assert fake.conn.execute("SELECT delta FROM dkp_ledger WHERE reason='item' AND guid=1").fetchall()[0][0] == -80.0
    asyncio.run(go())


def test_bare_claims_take_the_oldest_slot_he_has_not_claimed(fake, clock):
    async def go():
        session = await opened(fake)
        await session.on_loot_drop(boss(50001, 50002, 50003))
        session.loot.on_human_chat(link(50001))
        await clock.advance(6, step=6)
        session.loot.on_human_chat("need")
        assert [claimed for _, claimed, _ in slots(session)] == [True, True, False]
        session.loot.on_human_chat("50 dkp")  # about the drop he claimed last, not a third one
        assert slots(session) == [(50001, True, None), (50002, True, 50), (50003, False, None)]
        await clock.advance(6, step=6)
        session.loot.on_human_chat("mine")
        await clock.advance(6, step=6)
        session.loot.on_human_chat("mine")  # nothing is left to claim
        assert slots(session) == [(50001, True, None), (50002, True, 50), (50003, True, None)]
    asyncio.run(go())


def test_two_of_one_item_are_two_claims_and_a_new_number_goes_on_the_last(fake):
    async def go():
        session = await opened(fake)
        await session.on_loot_drop(boss(50001, 50001))
        session.loot.on_human_chat(f"need {link(50001)}")
        assert [claimed for _, claimed, _ in slots(session)] == [True, False]
        session.loot.on_human_chat(f"need {link(50001)}")
        assert [claimed for _, claimed, _ in slots(session)] == [True, True]
        session.loot.on_human_chat(f"20 dkp for {link(50001)}")
        assert slots(session) == [(50001, True, None), (50001, True, 20)]
    asyncio.run(go())


def test_a_number_on_its_own_line_belongs_to_the_claim_before_it(fake, clock):
    """Review r1, I1 A: "need [A]", then "10 dkp", used to buy him B as well."""
    async def go():
        session = await opened(fake)
        await session.on_loot_drop(boss(50001, 50002, 50003))
        session.loot.on_human_chat(f"need {link(50001)}")
        await clock.advance(1, step=1)
        session.loot.on_human_chat("10 dkp")
        assert slots(session) == [(50001, True, 10), (50002, False, None), (50003, False, None)]
        await clock.advance(WINDOW, step=WINDOW)
        await session.tick()
        assert {cmd.item_id: cmd.to_guid for cmd in gives(fake)} == {50001: 1, 50002: 105, 50003: 105}
    asyncio.run(go())


def test_a_raised_number_never_buys_the_second_copy(fake, clock):
    """Review r1, I1 B: two copies of a token, "10 dkp for [it]", then "20 dkp for [it]"."""
    async def go():
        session = await opened(fake)
        await session.on_loot_drop(boss(50001, 50001))
        session.loot.on_human_chat(f"10 dkp for {link(50001)}")
        await clock.advance(3, step=3)
        session.loot.on_human_chat(f"20 dkp for {link(50001)}")
        assert slots(session) == [(50001, True, 20), (50001, False, None)]
        await clock.advance(1, step=1)
        session.loot.on_human_chat(link(50001))  # its link alone, again: the same claim
        assert slots(session) == [(50001, True, 20), (50001, False, None)]
        await clock.advance(WINDOW, step=WINDOW)
        await session.tick()
        assert [cmd.to_guid for cmd in gives(fake)] == [1, 105]
    asyncio.run(go())


def test_a_number_with_a_link_goes_to_that_item(fake, clock):
    async def go():
        session = await opened(fake)
        await session.on_loot_drop(boss(50001, 50002, 50003))
        session.loot.on_human_chat("10 dkp")  # no open claim of his yet: this is one
        await clock.advance(1, step=1)
        session.loot.on_human_chat(f"bid 30 {link(50002)}")  # an item he has not claimed
        await clock.advance(1, step=1)
        session.loot.on_human_chat(f"20 dkp for {link(50001)}")  # not the one he claimed last
        assert slots(session) == [(50001, True, 20), (50002, True, 30), (50003, False, None)]
    asyncio.run(go())


def test_need_said_twice_is_one_claim_unless_a_drop_came_between(fake, clock):
    async def go():
        session = await opened(fake)
        await session.on_loot_drop(boss(50001, 50002))
        assert session.loot.on_human_chat("need") == ["Testblade"]
        await clock.advance(2, step=2)
        assert session.loot.on_human_chat("need") == []
        assert [claimed for _, claimed, _ in slots(session)] == [True, False]
        await session.on_loot_drop(boss(50003, source=36612))
        await clock.advance(1, step=1)
        session.loot.on_human_chat("mine")  # for the drop just called
        assert [claimed for _, claimed, _ in slots(session)] == [True, False, True]
        await clock.advance(5, step=5)
        session.loot.on_human_chat("need")
        assert [claimed for _, claimed, _ in slots(session)] == [True, True, True]
    asyncio.run(go())


def said_by_him(text, channel="raid", to=0):
    return Chat(0, channel, 1, "Human", to, text, 631, 0)


def noted(fake):
    return [line for line in fake.said if line[2].endswith(": noted")]


def test_the_loot_master_answers_each_claim_once_in_raid_chat(fake, clock):
    async def go():
        session = await opened(fake)
        await session.on_loot_drop(boss(50001, 50002, 50003))
        await session.on_chat(said_by_him(f"need {link(50001)} and {link(50003)}"))
        assert noted(fake) == [(104, "raid", "Testblade: noted"), (104, "raid", "Testblade 50003: noted")]
        assert "Testblade: noted" in fake.exempt  # never held back with the raid's chatter
        for text in ("need", "10 dkp", f"20 dkp for {link(50001)}", "grats", f"need {link(59999)}"):
            await session.on_chat(said_by_him(text))  # said twice, a number, talk, not a drop
        assert len(noted(fake)) == 2
    asyncio.run(go())


@pytest.mark.parametrize("channel", ["raid", "party", "guild"])
def test_a_claim_others_read_is_answered_in_raid_chat(fake, channel):
    async def go():
        session = await opened(fake)
        await session.on_loot_drop(boss(50001))
        await session.on_chat(said_by_him("need", channel))
        assert noted(fake) == [(104, "raid", "Testblade: noted")] and fake.whispered == []
    asyncio.run(go())


def test_a_whispered_claim_is_answered_by_whisper_and_the_raid_hears_only_the_award(fake, clock):
    """His whisper to the loot master is private (Codex P1 on #640)."""
    async def go():
        session = await opened(fake)
        await session.on_loot_drop(boss(50001, 50002))
        before = list(fake.said)
        whispered = said_by_him(f"10 dkp for {link(50001)}", "whisper", 104)
        for line in (whispered, whispered, said_by_him(f"20 dkp for {link(50001)}", "whisper", 104),
                     said_by_him(f"need {link(59999)}", "whisper", 104), said_by_him("grats", "whisper", 104)):
            await session.on_chat(line)  # claimed, handled again, raised, not a drop, talk
        assert fake.said == [*before, (104, "whisper", "Testblade: noted")]
        assert fake.whispered == [(104, 1, "Testblade: noted")]
        assert "Testblade: noted" in fake.exempt and "Testblade: noted" in fake.exact  # typed, as his was
        await session.on_chat(said_by_him("need"))  # said again in raid chat: the same claim, no echo of it
        assert len(noted(fake)) == 1
        await clock.advance(WINDOW, step=WINDOW)
        await session.tick()
        raid = [text for _, channel, text in fake.said[len(before):] if channel == "raid"]
        assert raid[0] == "Testblade -> Testy, 80 dkp" and not any("noted" in text for text in raid)
    asyncio.run(go())


def test_each_claim_is_answered_where_he_made_it(fake, clock):
    async def go():
        session = await opened(fake)
        await session.on_loot_drop(boss(50001, 50002, 50003))
        await session.on_chat(said_by_him(f"need {link(50001)}", "whisper", 104))
        await session.on_chat(said_by_him(f"need {link(50002)}"))
        await session.on_chat(said_by_him(f"need {link(50003)}", "whisper", 104))
        assert noted(fake) == [(104, "whisper", "Testblade: noted"), (104, "raid", "Testblade 50002: noted"),
                               (104, "whisper", "Testblade 50003: noted")]
    asyncio.run(go())


def test_a_claim_line_handled_again_claims_nothing_more(fake, monkeypatch):
    """The raid's queue keeps a line whose handling raised and hands it over again."""
    async def go():
        session = await opened(fake)
        await session.on_loot_drop(boss(50001, 50001))
        say = fake.say

        async def down(*_args, **_kw):
            raise ConnectionError("invented")
        line = said_by_him(f"need {link(50001)}")
        monkeypatch.setattr(fake, "say", down)
        with pytest.raises(ConnectionError):
            await session.on_chat(line)
        monkeypatch.setattr(fake, "say", say)
        await session.on_chat(line)
        assert [claimed for _, claimed, _ in slots(session)] == [True, False]
        await session.on_chat(said_by_him(f"need {link(50001)}"))  # a new line asks for the other copy
        assert [claimed for _, claimed, _ in slots(session)] == [True, True]
    asyncio.run(go())


def test_two_links_claim_both_and_an_item_that_did_not_drop_claims_nothing(fake, caplog):
    async def go():
        session = await opened(fake)
        await session.on_loot_drop(boss(50001, 50002, 50003))
        with caplog.at_level(logging.INFO, logger="leeroy_mind.guild.loot"):
            session.loot.on_human_chat(f"need {link(59999)}")
            assert not any(claimed for _, claimed, _ in slots(session))
            session.loot.on_human_chat(f"need {link(50001)} and {link(50003)}")
        assert [claimed for _, claimed, _ in slots(session)] == [True, False, True]
        session_lines = [r.getMessage() for r in caplog.records if "guild_loot_claim" in r.getMessage()]
        assert session_lines == [f"guild_loot_claim raid={session.raid_id} item=59999 open=3 matched=False",
                                 f"guild_loot_claim raid={session.raid_id} item=50001 open=3 matched=True",
                                 f"guild_loot_claim raid={session.raid_id} item=50003 open=3 matched=True"]
    asyncio.run(go())


@pytest.mark.parametrize("text", ["I need a break", "grats on {}", "need {}?", "\"need {}\"", "i already know {}"])
def test_talk_at_loot_time_claims_nothing(fake, text):
    async def go():
        session = await opened(fake)
        await session.on_loot_drop(boss(50001))
        await session.on_chat(Chat(0, "raid", 1, "Human", 0, text.replace("{}", link(50001)), 631, 0))
        assert slots(session) == [(50001, False, None)]
        await session.on_chat(Chat(0, "raid", 1, "Human", 0, link(50001), 631, 0))
        assert slots(session) == [(50001, True, None)]
    asyncio.run(go())


def test_a_claim_after_the_window_is_too_late(fake, clock):
    async def go():
        session = await opened(fake)
        await session.on_loot_drop(boss(50001))
        await clock.advance(WINDOW, step=WINDOW)
        session.loot.on_human_chat(f"need {link(50001)}")
        assert slots(session) == [(50001, False, None)]
    asyncio.run(go())
