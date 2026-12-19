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


def test_bare_claims_take_the_oldest_slot_he_has_not_claimed(fake):
    async def go():
        session = await opened(fake)
        await session.on_loot_drop(boss(50001, 50002, 50003))
        session.loot.on_human_chat(link(50001))
        session.loot.on_human_chat("need")
        assert [claimed for _, claimed, _ in slots(session)] == [True, True, False]
        session.loot.on_human_chat("50 dkp")
        session.loot.on_human_chat("mine")  # nothing is left to claim
        assert slots(session) == [(50001, True, None), (50002, True, None), (50003, True, 50)]
    asyncio.run(go())


def test_two_of_one_item_are_two_claims_and_a_new_number_replaces_the_old(fake):
    async def go():
        session = await opened(fake)
        await session.on_loot_drop(boss(50001, 50001))
        session.loot.on_human_chat(f"need {link(50001)}")
        assert [claimed for _, claimed, _ in slots(session)] == [True, False]
        session.loot.on_human_chat(f"need {link(50001)}")
        assert [claimed for _, claimed, _ in slots(session)] == [True, True]
        session.loot.on_human_chat(f"20 dkp for {link(50001)}")
        assert slots(session) == [(50001, True, 20), (50001, True, None)]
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
