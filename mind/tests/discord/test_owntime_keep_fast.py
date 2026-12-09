"""KEEP FAST (owner, 2026-12-05; human-likeness round 1 Task 16): a member claims she was away
only when she really was, and no wait moves for it. owntime.LATE_OWN_S went from 45 to 600 s,
past every capped wait ([life] dm_wait_cap_s 75, twice that asleep), so an answer the cap
brought within seconds never says she is only now seeing it; capped_due and due_at never read
the threshold. Invented members only (the test cast)."""
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from conftest import TEST_CAST, make_persona
from discord.test_discord_talk import post, rig_for
from discord.test_own_time import at
from leeroy_mind.discord import owntime
from leeroy_mind.discord.transport import DiscordTarget
from leeroy_mind.life import config as life_config
from leeroy_mind.talk.pipeline import TurnMeta
from leeroy_mind.talk.turns import Turn, TurnKind

NY = ZoneInfo("America/New_York")
T = 1_800_000_000.0
# (her guid, owner-local hour on 2026-11-18, his message id, her own due in seconds after his
# post): 101 at 08:00 idle and 105 dnd (cap 75), 101 at 23:00 offline (150), 101 at 15:00 online
# (no cap)
CASES = [(101, 8, 1181, 30.0), (101, 8, 1182, 74.0), (101, 8, 1183, 76.0), (101, 8, 1184, 140.0),
         (101, 8, 1185, 151.0), (101, 8, 1186, 3600.0), (105, 8, 1185, 30.0), (105, 8, 1186, 74.0),
         (105, 8, 1187, 76.0), (105, 8, 1188, 140.0), (105, 8, 1189, 151.0),
         (105, 8, 1190, 3600.0), (101, 23, 1331, 30.0), (101, 23, 1332, 74.0),
         (101, 23, 1333, 76.0), (101, 23, 1334, 140.0), (101, 23, 1335, 151.0),
         (101, 23, 1336, 3600.0), (101, 15, 1251, 30.0), (101, 15, 1252, 74.0),
         (101, 15, 1253, 76.0), (101, 15, 1254, 140.0), (101, 15, 1255, 151.0),
         (101, 15, 1256, 3600.0)]
# capped_due(...) - post_ts for CASES, rounded to the millisecond: computed on origin/main
# 7f34d0e5, before this change (LATE_OWN_S 45), with the cap pinned to 75
RECORDED = [30.0, 74.0, 65.898, 64.266, 41.583, 46.765, 30.0, 74.0, 58.93, 44.967, 61.699, 65.752,
            30.0, 74.0, 76.0, 140.0, 132.27, 94.648, 30.0, 74.0, 76.0, 140.0, 151.0, 3600.0]
# due_at(...) - post_ts for the same four presences, his message ids 1-5 each (not urgent, not
# talking, not insisting), computed the same way
RECORDED_DUE = [65.827, 40.685, 61.881, 69.673, 65.022, 39.875, 38.632, 63.022, 58.771, 57.888,
                131.654, 81.371, 123.762, 139.346, 130.045, 0.0, 0.0, 0.0, 0.0, 0.0]
PRESENCES = [(101, 8), (105, 8), (101, 23), (101, 15)]


@pytest.fixture
def cap75(monkeypatch):
    """[life] dm_wait_cap_s at its default, 75 s."""
    monkeypatch.setattr(life_config, "_dm_wait_cap", 75)


def _her(guid):
    return make_persona(guid, TEST_CAST[guid][0])


def _local(hour):
    return datetime(2026, 11, 18, hour, tzinfo=NY)


def test_waits_unchanged_by_the_late_threshold(cap75):
    """His DM waits exactly as long as before the threshold moved (KEEP FAST)."""
    assert life_config.dm_wait_cap() == 75
    got = [round(owntime.capped_due(_her(g), T + due, post_ts=T, now=T, local_now=_local(h),
                                    message_id=m) - T, 3) for g, h, m, due in CASES]
    assert got == RECORDED
    got = [round(owntime.due_at(_her(g), post_ts=T, now=T, local_now=_local(h), message_id=m,
                                urgent=False, talking=False, insist=False) - T, 3)
           for g, h in PRESENCES for m in range(1, 6)]
    assert got == RECORDED_DUE


def test_the_late_threshold_is_past_every_capped_wait(cap75):
    assert owntime.LATE_OWN_S == 600.0
    longest = max(owntime.cap_for(s) for s in ("idle", "dnd", "offline"))
    assert longest == 75 * owntime.ASLEEP_CAP < owntime.LATE_OWN_S
    p = _her(101)
    assert owntime.late_note(p, post_ts=T, now=T + longest, local_now=_local(8),
                             forms=("he", "him", "his"), after=owntime.LATE_OWN_S) == ""


def _dm_answer(rig, mid):
    turn = Turn(TurnKind.REPLY_HUMAN, 101, "dm:101", to_guid=1, addressee=1)
    meta = TurnMeta(rig.engine._new_id(), answers_human=True, own_time=True,
                    discord=DiscordTarget(mid, None))
    return turn, meta


def test_own_time_wait_under_cap_never_claims_absence(store, tmp_path):
    """Her answer that waited for her own time within the cap (twice it asleep) never says she
    is only now seeing his DM; a real wait of ten minutes or more still does."""
    rig = rig_for(store, at(2026, 11, 18, 23), tmp_path)
    mid = post(rig, "dm:101", "the kettle finally died this morning")
    posted = rig.clock.now()
    turn, meta = _dm_answer(rig, mid)
    for wait in (45.0, 75.0, 150.0, 599.0):
        assert not rig.engine._waited_own_time(turn, meta, posted + wait)
    assert rig.engine._waited_own_time(turn, meta, posted + 600.0)
