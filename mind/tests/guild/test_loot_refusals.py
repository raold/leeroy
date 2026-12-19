"""Native's reason for a refused give is kept, and loot off master loot calls no bids (raids 80
and 81, 2026-12-19: 30 hand-outs refused after the loot method changed, the reason lost)."""
import asyncio
import json
import logging

import pytest

from leeroy_mind.guild.loot import RETRY_AFTER_S, _get, reconcile_receipts
from leeroy_mind.guild.protocol import GetLootReceipt
from leeroy_mind.protocol import parse_event

from .test_loot_claims import boss, gives, opened
from .test_loot_wire import WINDOW

OFF_MASTER = "loot's off master loot, so no dkp bids for now. set it back and i'll take them again"


@pytest.mark.parametrize("answer,stored", [
    ("loot_receipt_rejected:bags_full", "bags_full"),  # a native that says why
    ("loot_receipt_rejected", "loot_receipt_rejected"),  # an older one
])
def test_a_proven_rejection_settles_at_once_with_its_reason(fake, clock, caplog, answer, stored):
    async def go():
        session = await opened(fake, receipts=True)
        await session.on_loot_drop(boss(50001))
        fake.acks["give_loot"].append((False, answer))
        await clock.advance(WINDOW, step=WINDOW)
        with caplog.at_level(logging.INFO, logger="leeroy_mind.guild.loot"):
            await session.tick()
        [(key, record)] = session.loot._records()
        assert (record["state"], record["error"]) == ("failed", stored) and session.loot._held() == {}
        assert fake.said[-1] == (104, "raid", f"Testblade: couldn't hand that out ({stored})")
        assert any(r.getMessage().endswith(f"attempt=0 gone=False code={stored}") for r in caplog.records)
        for _ in range(3):  # nothing is asked or given again
            await clock.advance(RETRY_AFTER_S, step=RETRY_AFTER_S)
            await session.tick()
            await reconcile_receipts(fake)
        assert len(gives(fake)) == 1 and not any(isinstance(cmd, GetLootReceipt) for cmd in fake.sent)
        assert not fake.conn.execute("SELECT 1 FROM dkp_ledger WHERE reason='item'").fetchone()
    asyncio.run(go())


@pytest.mark.parametrize("answer,code", [
    ("loot_receipt_pending", "loot_receipt_pending"), ("loot_receipt_conflict", "loot_receipt_conflict"),
    ("not_eligible", "not_eligible"), ("busy:realm_owner", "busy:realm_owner"),
    ("Some Words, not a code", "receipt_unproven"), ("", "receipt_unproven"),
])
def test_an_unproven_answer_keeps_its_code_and_is_never_given_again(fake, clock, caplog, answer, code):
    async def go():
        session = await opened(fake, receipts=True)
        await session.on_loot_drop(boss(50001))
        fake.acks["give_loot"].append((False, answer))
        await clock.advance(WINDOW, step=WINDOW)
        await session.tick()
        [(key, record)] = session.loot._records()
        assert (record["state"], record["error"]) == ("uncertain", code)
        assert any(r.getMessage().endswith(f"attempt=0 code={code}") for r in caplog.records)
        for _ in range(3):
            await clock.advance(RETRY_AFTER_S, step=RETRY_AFTER_S)
            await session.tick()
        assert len(gives(fake)) == 1
        fake.acks["get_loot_receipt"].append((False, "loot_receipt_rejected"))
        await reconcile_receipts(fake)
        assert _get(fake.conn, key)["state"] == "failed"
    asyncio.run(go())


# --- loot off master loot ---

def test_no_bids_are_called_while_loot_is_off_master_loot_and_he_hears_it_once(fake, clock):
    async def go():
        session = await opened(fake)
        await session.on_loot_drop(boss(50001, 50002, master_loot=False))
        await session.on_loot_drop(boss(50003, source=36612, master_loot=False))
        assert session.loot._records() == []
        assert [text for _, channel, text in fake.said if channel == "raid"] == [OFF_MASTER]
        # He set it back: bids are called again, and a later switch is worth saying again
        await session.on_loot_drop(boss(50001, source=36626, master_loot=True))
        assert [row["state"] for _, row in session.loot._records()] == ["pending"]
        await session.on_loot_drop(boss(50001, source=36627, master_loot=False))
        assert [text for _, _, text in fake.said].count(OFF_MASTER) == 2
    asyncio.run(go())


def test_a_switch_during_the_window_charges_nobody_and_says_it_once(fake, clock):
    async def go():
        session = await opened(fake, receipts=True)
        await session.on_loot_drop(boss(50001, 50002, master_loot=True))
        for _ in range(2):
            fake.acks["give_loot"].append((False, "loot_receipt_rejected:not_master_loot"))
        await clock.advance(WINDOW, step=WINDOW)
        await session.tick()
        assert [row["error"] for _, row in session.loot._records()] == ["not_master_loot"] * 2
        assert [text for _, _, text in fake.said].count(OFF_MASTER) == 1
        assert not any("couldn't hand" in text for _, _, text in fake.said)
        assert not fake.conn.execute("SELECT 1 FROM dkp_ledger WHERE reason='item'").fetchone()
    asyncio.run(go())


def test_an_older_native_that_does_not_say_the_loot_method_still_gets_its_bids(fake):
    line = {"v": 1, "type": "loot_drop", "ts": 0, "map": 631, "instance_id": 77, "source_entry": 36597,
            "items": [{"item_id": 50001, "name": "Testblade", "quality": 4, "index": 0}]}
    assert parse_event(json.dumps(line)).master_loot is None
    assert parse_event(json.dumps(line | {"master_loot": False})).master_loot is False

    async def go():
        session = await opened(fake)
        await session.on_loot_drop(parse_event(json.dumps(line)))
        assert [row["state"] for _, row in session.loot._records()] == ["pending"]
    asyncio.run(go())
