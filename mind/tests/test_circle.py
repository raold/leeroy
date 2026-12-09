"""His close circle (talk/circle.py): the cast members he talks to privately the most, and the
only ones who open private talk with him (owner ruling 2026-12-05, "a few close ones"). Invented
data: TEST_CAST 101-105, his guid 1."""
import logging
import sqlite3
from dataclasses import replace

from conftest import run, seed_test_cast
from leeroy_mind.protocol import Chat
from leeroy_mind.talk import circle
from leeroy_mind.talk.circle import CIRCLE_N, close_circle

HUMAN = 1
T = 1_800_000_000.0
DAY = 86400.0


def whisper(store, ts, sender, to, text="hey"):
    origin = "human" if sender == HUMAN else "mind"
    store.insert_chat_line(Chat(0, "whisper", sender, f"M{sender}", to, text, 0, 0),
                           session_id=None, origin=origin, ts=ts)


def dm(store, ts, channel, author, *, deleted=None):
    with store.transaction():
        store.conn.execute("INSERT INTO discord_message(channel, author, origin, text, ts, deleted) "
                           "VALUES (?,?,?,?,?,?)", (channel, author,
                                                    "human" if author == HUMAN else "mind",
                                                    "hello", ts, deleted))


def affinity(store, member, value):
    with store.transaction():
        store.conn.execute("INSERT INTO relationship(a, b, affinity) VALUES (?,?,?)",
                           (member, HUMAN, value))


def test_circle_n_is_eight():
    assert CIRCLE_N == 8


def test_close_circle_ranks_by_his_private_lines_then_affinity(store):
    seed_test_cast(store)
    whisper(store, T - 3600, HUMAN, 103)
    whisper(store, T - 1800, HUMAN, 103)
    dm(store, T - 600, "dm:103", HUMAN)
    whisper(store, T - 600, 102, HUMAN)            # her line to him is not his
    for _ in range(3):
        whisper(store, T - 20 * DAY, HUMAN, 102)   # older than 14 days
    dm(store, T - 300, "dm:102", HUMAN, deleted=T - 200)
    whisper(store, T - 100, HUMAN, 999)            # not a cast member
    affinity(store, 101, 0.6)
    affinity(store, 104, 0.4)
    affinity(store, 103, 0.2)
    assert close_circle(store.conn, human=HUMAN, n=2, now=T) == (103, 101)
    assert close_circle(store.conn, human=HUMAN, n=8, now=T) == (103, 101, 104, 102, 105)
    # 102 and 103 tie on his lines over 30 days: her affinity decides
    assert close_circle(store.conn, human=HUMAN, n=2, now=T, days=30) == (103, 102)
    assert close_circle(store.conn, human=HUMAN, n=0, now=T) == ()


def test_his_lines_after_now_do_not_count(store):
    seed_test_cast(store)
    whisper(store, T + 60, HUMAN, 105)
    dm(store, T + 60, "dm:105", HUMAN)
    assert close_circle(store.conn, human=HUMAN, n=1, now=T) == (101,)  # all tie: by guid


# -- the live circle: only his few close members open private talk (Task 17) ----------------------

class Stub:
    """An installed circle that is always `members`."""
    def __init__(self, members):
        self._members = frozenset(members)

    def members(self, now):
        return self._members


def test_circle_cache_refreshes_every_ten_minutes(store):
    seed_test_cast(store)
    c = circle.CircleCache(store, lambda: HUMAN, 2)
    first = c.members(T)
    assert first == frozenset({101, 102})  # nothing of his yet: by guid
    for i in range(20):
        whisper(store, T + 1 + i, HUMAN, 105)
    assert c.members(T + 599) == first
    assert 105 in c.members(T + 600)
    assert circle.CIRCLE_REFRESH_S == 600.0


def test_no_circle_at_size_zero_with_no_human_or_none_installed(store):
    """[talk] close_circle 0, his guid not known yet, no cast stored yet, or nothing installed:
    anyone may open, as before round 1."""
    assert circle.CircleCache(store, lambda: HUMAN, 3).members(T) is None  # no cast_member rows
    seed_test_cast(store)
    assert circle.CircleCache(store, lambda: HUMAN, 0).members(T) is None
    assert circle.CircleCache(store, lambda: 0, 3).members(T) is None
    circle.install(None)
    assert circle.current(T) is None
    circle.install(circle.CircleCache(store, lambda: HUMAN, 3))
    assert circle.current(T) == frozenset({101, 102, 103})
    circle.install(None)
    assert circle.current(T) is None


def test_the_circle_logs_its_size_when_it_changes_and_never_a_guid(store, caplog):
    caplog.set_level(logging.INFO, logger="leeroy_mind")
    seed_test_cast(store)
    c = circle.CircleCache(store, lambda: HUMAN, 2)
    c.members(T)
    c.members(T + 600)  # the same two
    assert caplog.text.count("talk_circle: size=2") == 1
    for i in range(5):
        whisper(store, T + 601 + i, HUMAN, 104)
    c.members(T + 1200)
    assert caplog.text.count("talk_circle: size=2") == 2
    said = [r.getMessage() for r in caplog.records if "talk_circle" in r.getMessage()]
    assert said == ["talk_circle: size=2"] * 2


def test_a_failed_read_keeps_the_circle_it_had(store, caplog, monkeypatch):
    """A database error never stops a whisper or a DM opener: the last circle stands (none yet:
    anyone), logged with its code, and the next read is a refresh later."""
    seed_test_cast(store)
    c = circle.CircleCache(store, lambda: HUMAN, 2)
    first = c.members(T)

    def locked(*args, **kw):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(circle, "close_circle", locked)
    assert c.members(T + 600) == first
    assert circle.CircleCache(store, lambda: HUMAN, 2).members(T) is None
    assert "talk_circle_failed: code=" in caplog.text and "database is locked" not in caplog.text


def test_dm_openers_share_the_circle(store, clock, monkeypatch):
    """server/dms.py draws its openers with WhisperPlanner.start (the file untouched), so they
    come only from his circle too."""
    from server.test_dms import due, fixture

    async def go():
        opener, _, calls = fixture(store, clock, monkeypatch)
        circle.install(Stub({103, 105}))
        for _ in range(6):
            await due(opener, clock)
            await clock.advance(2401, step=2401)
        assert sorted(turn.speaker for turn, _ in calls) == [103, 105]
    run(go())


def test_the_engine_installs_his_circle_from_talk_close_circle(store, clock, tmp_path):
    from engine_rig import make_rig
    r = make_rig(store, clock, tmp_path)
    try:
        now = clock.now()
        assert r.cfg.talk.close_circle == CIRCLE_N
        assert circle.current(now) == frozenset({101, 102, 103, 104, 105})  # 8 of a cast of 5
        for i in range(3):
            whisper(store, now - 60 + i, HUMAN, 104)
        whisper(store, now - 30, HUMAN, 102)
        r.engine.apply_config(replace(r.cfg, talk=replace(r.cfg.talk, close_circle=2)))
        assert circle.current(now) == frozenset({102, 104})
        r.engine.apply_config(replace(r.cfg, talk=replace(r.cfg.talk, close_circle=0)))
        assert circle.current(now) is None
    finally:
        r.close()


def test_a_raid_flirt_from_outside_the_circle_goes_nowhere(store, clock, tmp_path, monkeypatch,
                                                           caplog):
    """[talk] wow_topic: her flirt while he raids is a whisper she starts, so only a member of his
    circle sends one; anyone else's goes nowhere, logged with reason=circle."""
    from engine_rig import make_rig, save_member
    from leeroy_mind.protocol import Group
    from leeroy_mind.talk import engine as engine_mod
    from leeroy_mind.talk import wowtopic
    from leeroy_mind.talk.turns import TurnKind
    caplog.set_level(logging.INFO, logger="leeroy_mind")
    monkeypatch.setattr(engine_mod, "flirt_chance", lambda p, candour: 1.0)
    monkeypatch.setattr(wowtopic, "PUBLIC_FLIRT_SHARE", 1.0)
    seed_test_cast(store)
    for g in (102, 104):
        save_member(store, g, player_gender="female", stance="lust", typo_rate=0.0,
                    split_rate=0.0, emoticon_rate=0.0, abbreviations={})
    r = make_rig(store, clock, tmp_path, wow_topic=True)
    try:
        r.engine.bits.pick = lambda *a, **k: None
        r.sync(r.event(Group(ts=0, leader_guid=HUMAN, raid=True,
                             members=(HUMAN, 101, 102, 103, 104))))
        r.world.human_last_active = clock.now()
        circle.install(Stub({104}))
        seen = []
        monkeypatch.setattr(r.engine, "_queue", lambda items: seen.extend(items))

        def flirt(guid):
            return r.engine._social_turn(TurnKind.OPEN, guid, "raid", addressee=None,
                                         trigger=None, room=2, now=clock.now(), delay=0.0)
        flirt(102)
        assert not seen
        assert "raid_flirt: guid=102 sent=none reason=circle" in caplog.text
        flirt(104)
        assert [(t.channel, m.why) for t, m in seen] == [("whisper", "whisper:raid_flirt")]
    finally:
        r.close()
