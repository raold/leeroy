"""The voice tick reads the roster only when a ticker asks, at most once a tick (review I2, M2, M3)."""
import logging
import sqlite3

from conftest import run
from leeroy_mind.personas.io import PersonaCache
from voice.conftest import status
from voice.test_voice_movement import elapse, ready, set_persona


def persona_reads(monkeypatch):
    """Every roster walk ("all") and single persona read ("get"), from any cache."""
    reads = []
    for name in ("all", "get"):
        original = getattr(PersonaCache, name)
        def counted(self, *args, _name=name, _original=original):
            reads.append(_name)
            return _original(self, *args)
        monkeypatch.setattr(PersonaCache, name, counted)
    return reads


def tick(vapp, seconds=1):
    elapse(vapp, seconds)
    vapp.ext._tick_once()


def test_idle_ticks_read_no_personas(vapp, monkeypatch):
    async def check():
        await ready(vapp)
        reads = persona_reads(monkeypatch)
        vapp.app.world.human_online = False          # he is offline: no session on comms
        for _ in range(30):
            tick(vapp)
        vapp.app.world.human_online = True
        vapp.fake.status = status(ok=False)          # online, but the service cannot play
        for _ in range(30):
            tick(vapp)
        assert reads == []
    run(check())


def test_a_session_tick_walks_the_roster_at_most_once_and_only_when_asked(vapp, monkeypatch):
    async def check():
        await ready(vapp)
        reads = persona_reads(monkeypatch)
        asked = []
        def asker():                                 # asks twice in the tick movement asks in
            asked.extend([vapp.ext._officers(), vapp.ext._officers()])
        vapp.ext.tickers.append(asker)
        vapp.ext._tick_once()                        # movement's 10 s pass asks too
        assert reads.count("all") == 1 and asked == [{102, 104}] * 2
        vapp.ext.tickers.remove(asker)
        for _ in range(9):
            tick(vapp)                               # inside movement's 10 s: nobody asks
        assert reads.count("all") == 1
        tick(vapp)                                   # its next pass
        assert reads.count("all") == 2
    run(check())


def test_a_role_change_is_seen_at_the_next_ask(vapp):
    async def check():
        await ready(vapp)
        seen = []
        vapp.ext.tickers.append(lambda: seen.append(vapp.ext._officers()))
        vapp.ext._tick_once()
        assert seen[-1] == {102, 104}
        set_persona(vapp, 104, play={"guild_role": "raider"})
        # an explicit room operation reads current roles at once
        assert vapp.ext._officers() == {102}
        assert vapp.ext.rooms.can_enter(104, "officers") == "locked"
        tick(vapp)
        assert seen[-1] == {102}
        set_persona(vapp, 103, play={"guild_role": "officer"})
        tick(vapp)
        assert seen[-1] == {102, 103} and vapp.ext.rooms.can_enter(103, "officers") is None
    run(check())


def failures(caplog):
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith("voice_tick_failed")]


def test_a_failing_ticker_fails_alone_and_logs_once_a_minute(vapp, caplog):
    async def check():
        await ready(vapp)
        ran = []
        def broken():
            raise KeyError("Belra's whisper")
        vapp.ext.tickers.insert(0, broken)
        vapp.ext.tickers.append(lambda: ran.append(1))
        with caplog.at_level(logging.WARNING, logger="leeroy_mind"):
            for _ in range(120):
                tick(vapp)
        assert len(ran) == 120
        assert failures(caplog) == ["voice_tick_failed: ticker=broken reason=KeyError repeats=0",
                                    "voice_tick_failed: ticker=broken reason=KeyError repeats=59"]
        assert "whisper" not in caplog.text
    run(check())


def test_an_unreadable_roster_fails_only_the_tickers_that_ask(vapp, monkeypatch, caplog):
    async def check():
        await ready(vapp)
        ran = []
        vapp.ext.tickers.append(lambda: ran.append(1))
        def broken(self):
            raise sqlite3.OperationalError("disk I/O error")
        monkeypatch.setattr(PersonaCache, "all", broken)
        with caplog.at_level(logging.WARNING, logger="leeroy_mind"):
            vapp.ext._tick_once()
        assert ran == [1]
        assert failures(caplog) == ["voice_tick_failed: ticker=tick_movement reason=OperationalError repeats=0"]
    run(check())


def test_an_unreadable_persona_is_logged_once_a_session(vapp, caplog):
    async def check():
        await ready(vapp)
        vapp.app.store.conn.execute("UPDATE persona_core SET json='{nope' WHERE guid=103")
        vapp.app.store.conn.commit()
        vapp.app.personas.invalidate()               # as each session start does
        with caplog.at_level(logging.WARNING):
            for _ in range(6):
                tick(vapp, 10)                       # each of movement's passes asks
        warned = [r for r in caplog.records if r.getMessage().startswith("persona_unreadable")]
        assert len(warned) == 1
    run(check())
