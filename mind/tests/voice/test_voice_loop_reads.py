import threading

from conftest import run
from leeroy_mind.personas import tiers
from voice.test_voice_movement import ready, set_persona


def test_voice_tick_reads_tiers_off_loop_without_stale_officers(vapp, monkeypatch):
    async def check():
        await ready(vapp)
        main, seen, officers = threading.get_ident(), [], []
        original = tiers.available
        def checked(conn):
            seen.append(threading.get_ident())
            assert conn is not vapp.app.store.conn
            return original(conn)
        vapp.ext.tickers.append(lambda: officers.append(vapp.ext._officers()))
        with monkeypatch.context() as patch:
            patch.setattr(tiers, 'available', checked)
            await vapp.ext._tick_once()
        assert seen and main not in seen and officers[-1] == {102, 104}
        set_persona(vapp, 103, play={'guild_role': 'officer'})
        with monkeypatch.context() as patch:
            patch.setattr(tiers, 'available', checked)
            await vapp.ext._tick_once()
        assert main not in seen and officers[-1] == {102, 103, 104}
        assert vapp.ext._tick_people is None
    run(check())
