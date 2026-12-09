"""The episode tracker (talk/episodes.py): what just happened that a member could have seen, from
her vantage, ranked by salience. Invented data only: the owner (guid 1, "Testmage", called
"Testy"), TEST_CAST 101-105. Row times are the mind's clock; payload times are the server's
milliseconds, deliberately SKEW_MS apart, so a duration read from row times would show."""
import json

import pytest

from conftest import seed_test_cast
from leeroy_mind.clock import local_at
from leeroy_mind.protocol import BgJoin, BgRow, BgScore, BgStart, BgUpdate
from leeroy_mind.talk.episodes import (EPISODE_WINDOW_S, HALF_LIFE_S, HAPPENED_HEAD, HAPPENED_TOKENS,
                                       MAX_FACTS, ONE_SHOT_S, REFERENT_FREE, Fact, facts_for, happened,
                                       kill_record, salience)
from leeroy_mind.talk.pastes import meaning, recent_paste
from leeroy_mind.text import estimate_tokens

HUMAN = 1
CALLED = "Testy"
NAMES = {1: "Testmage", 101: "Arkon", 102: "Belra", 103: "Coros", 104: "Dunna", 105: "Ebbo"}
NOW = 1_800_000_000.0
SKEW_MS = 3_217  # the server's clock runs ahead of the mind's
DALARAN, ORGRIMMAR, CRYSTALSONG = 4395, 1637, 2817
EVERYONE = (HUMAN, 101, 102, 103, 104)
DETAILS = ["Details!: Damage Done for Heigan the Unclean [0:04 EF]",
           "1. Belra .......... 5.13M (327.4k, 91.8%)",
           "2. Arkon .......... 168.0k (10.5k, 3.0%)"]


@pytest.fixture
def db(store):
    seed_test_cast(store)
    store.set_meta("human_guid", str(HUMAN))
    return store


def event(store, ts, kind, payload, *, guid=None, ms=None):
    body = {"ts": int(ts * 1000) + SKEW_MS if ms is None else ms, **payload}
    with store.transaction():
        return store.conn.execute("INSERT INTO game_event(ts, type, guid, payload) VALUES (?,?,?,?)",
                                  (ts, kind, guid, json.dumps(body))).lastrowid


def chat(store, ts, channel, sender, text, *, to=0, origin="human"):
    with store.transaction():
        store.conn.execute(
            "INSERT INTO chat_line(ts, channel, from_guid, from_name, to_guid, text, map, zone, origin) "
            "VALUES (?,?,?,?,?,?,?,?,?)", (ts, channel, sender, NAMES.get(sender, "x"), to, text, 0, 0, origin))


def fight(store, end, seconds, *, state="killed", members=EVERYONE, map_id=533, boss_id=4, inst=7, name=""):
    """An engage and its end `seconds` apart by the server's clock; the mind heard the end 2 s
    late, so its rows are 2 s further apart. Returns the end's server ms."""
    end_ms = int(end * 1000) + SKEW_MS
    p = {"map": map_id, "instance_id": inst, "boss_id": boss_id, "boss_name": name, "members": list(members)}
    event(store, end - seconds - 2, "boss", {**p, "state": "engaged"}, ms=end_ms - int(seconds * 1000))
    event(store, end, "boss", {**p, "state": state}, ms=end_ms)
    return end_ms


def pull(store, pid, end_ms, seconds, damage, *, outcome="killed", size=10, difficulty=0, map_id=533,
         boss_id=4, inst=7, kind="his", assisted=0, complete=1):
    with store.transaction():
        store.conn.execute(
            "INSERT INTO tg_pull(id, context, map, instance_id, boss_id, difficulty, size, outcome, start_ms, "
            "end_ms, members, assisted, boss_entry, upd_mean_ms, kind, complete, scoreable, received) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (pid, f"{map_id}:{boss_id}:{difficulty}", map_id, inst, boss_id, difficulty, size, outcome,
             end_ms - int(seconds * 1000), end_ms, len(damage), assisted, 15936, 500, kind, complete, 1,
             end_ms / 1000))
        for guid, dealt in damage.items():
            store.conn.execute(
                "INSERT INTO tg_member(pull, guid, class, spec_tab, role, ilvl, damage, damage_boss, healing, "
                "overheal, taken, deaths, interrupts, active_ms, detail) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (pid, guid, 1, 0, "melee", 245, dealt, dealt, 0, 0, 0, 0, 0, 4000, "{}"))


def gate_passed(store):
    store.set_meta("tg_gate", json.dumps({"phase": "passed"}))


def ab_match(store, end, *, guids=(HUMAN, 101)):
    """Arathi Basin: entered 4:58 before it ended, Horde 1600-0."""
    start = end - 298
    for g in guids:
        store.insert_game_event(BgJoin(0, 9, 3, g, "horde"), session_id=None, ts=start)
    store.insert_game_event(BgStart(0, 9, 3, 529), session_id=None, ts=start + 120)
    rows = tuple(BgRow(g, "horde", 69 if g == HUMAN else 3, 74, 0, 100, 1000, 0, (2, 0)) for g in guids)
    store.insert_game_event(BgScore(0, 9, 3, 529, 298_000, "horde", 0, 1600, rows), session_id=None, ts=end)


def pvp_death(store, ts, victim, *, zone=CRYSTALSONG, map_id=571, killer=2356):
    event(store, ts, "pvp_kill", {"killer": killer, "victim": victim, "map": map_id, "zone": zone})
    event(store, ts, "death", {"guid": victim, "map": map_id, "killer_entry": 0}, guid=victim)


def female(store, guid):
    with store.transaction():
        store.conn.execute("UPDATE persona_core SET json = json_set(json, '$.identity.player_gender', 'female') "
                           "WHERE guid=?", (guid,))


def lines(store, guid, *, now=NOW, group=(), zone=0, trigger="", **kw):
    return happened(store.conn, guid=guid, human=HUMAN, now=now, names=NAMES, called=CALLED,
                    group=frozenset(group), zone=zone, trigger=trigger, **kw)


def facts(store, guid, *, now=NOW, group=(), zone=0):
    return facts_for(store.conn, guid=guid, human=HUMAN, now=now, names=NAMES, called=CALLED,
                     group=frozenset(group), zone=zone)


def text(store, guid, **kw) -> str:
    return "\n".join(lines(store, guid, **kw))


def hm(ts) -> str:
    return local_at(ts).strftime("%H:%M")


# -- constants -------------------------------------------------------------------------------------

def test_constants():
    assert (EPISODE_WINDOW_S, HALF_LIFE_S, MAX_FACTS, HAPPENED_TOKENS, ONE_SHOT_S) == (1800.0, 300.0, 5, 180, 5.0)
    assert HAPPENED_HEAD == "What just happened (you saw it; it comes first):"
    for said in ("how did that go", "How was it?", "gg", "ggg!", "lol", "nice", "niceee", "rez?", "wtf", "??"):
        assert REFERENT_FREE.match(said), said
    for said in ("", "gg heigan", "how was work", "rez me pls"):
        assert not REFERENT_FREE.match(said), said


# -- case A and the battleground -------------------------------------------------------------------

def test_case_a_battleground_tops_the_block(db):
    """Case A, invented: Arathi Basin won 1600-0 with him 12 s ago and her Perfection with it, her
    world-PvP deaths before she joined him, and two Auriaya wipes 35 min old."""
    for t in (NOW - 2120, NOW - 2100):
        fight(db, t, 40, state="wiped", members=(HUMAN, 101), map_id=603, boss_id=6, inst=3)
    event(db, NOW - 1500, "zone", {"guid": 101, "zone_id": CRYSTALSONG, "zone_name": "Crystalsong Forest"}, guid=101)
    for i in range(5):
        pvp_death(db, NOW - 900 + 60 * i, 101)
    ab_match(db, NOW - 12)
    event(db, NOW - 12, "achievement", {"guid": 101, "achievement_id": 165, "name": "Arathi Basin Perfection"},
          guid=101)
    got = lines(db, 101, group={HUMAN, 101}, zone=3358, trigger="how did that go")
    assert "Arathi Basin" in got[0] and "1600-0" in got[0] and "shutout" in got[0]
    assert not any("Auriaya" in line for line in got)
    assert any("You earned Arathi Basin Perfection" in line for line in got)


def test_battleground_fact_is_the_last_match_wording_and_a_live_match_is_the_cards(db):
    ab_match(db, NOW - 120)
    bg = [f for f in facts(db, 101) if f.kind == "bg"]
    assert len(bg) == 1 and bg[0].text.startswith("Last battleground (2 min ago): Arathi Basin with Testy, "
                                                   "Horde won 1600-0 in 4:58, a shutout.")
    assert (bg[0].his, bg[0].shared, bg[0].surprise, bg[0].at) == (True, True, 2.0, NOW - 120)
    assert "arathi basin" in bg[0].keys
    for g in (HUMAN, 101):  # another match, still on: the card's match part shows it (C5)
        db.insert_game_event(BgJoin(0, 12, 2, g, "horde"), session_id=None, ts=NOW - 60)
    db.insert_game_event(BgUpdate(0, 12, 2, 60_000, 1, 0, ()), session_id=None, ts=NOW - 5)
    assert [f.text[:30] for f in facts(db, 101) if f.kind == "bg"] == [bg[0].text[:30]]


def test_a_match_ended_at_the_window_edge_is_left_to_the_card(db):
    ab_match(db, NOW - EPISODE_WINDOW_S)  # the card's ended_before takes it (Task 14)
    assert [f for f in facts(db, 101) if f.kind == "bg"] == []
    assert [f.kind for f in facts(db, 101, now=NOW - 1)] == ["bg"]


# -- boss fights -----------------------------------------------------------------------------------

def test_boss_named_with_time_and_his_share(db):
    end = fight(db, NOW - 60, 4)
    pull(db, "p1", end, 4, {HUMAN: 9900, 103: 50, 102: 30, 101: 15, 104: 5})
    boss = [f for f in facts(db, 101) if f.kind == "boss"]
    assert [f.text for f in boss] == ["Heigan the Unclean died 60 s ago, 4 s after the pull (first kill tonight). "
                                      "Testy did 99% of the damage; you were 4th."]
    assert (boss[0].his, boss[0].shared, boss[0].surprise) == (True, True, 2.5)  # first + one-shot
    assert {"heigan the unclean", "heigan"} <= boss[0].keys


def test_boss_named_by_the_bridge_then_the_raids_then_the_dungeons(db):
    fight(db, NOW - 300, 30, members=(HUMAN, 101), map_id=601, boss_id=2, inst=11)
    fight(db, NOW - 200, 30, members=(HUMAN, 101), map_id=533, boss_id=0, inst=7, name="Big Bad")
    fight(db, NOW - 100, 30, members=(HUMAN, 101), map_id=999, boss_id=3, inst=12)
    fight(db, NOW - 50, 30, members=(HUMAN, 101), map_id=631, boss_id=13, inst=13)  # a gauntlet: no fight
    got = sorted(f.text.split(" died")[0] for f in facts(db, 101) if f.kind == "boss")
    assert got == ["Anub'arak", "Big Bad", "The boss"]


def test_fight_durations_come_from_the_server_and_ages_from_the_rows(db):
    fight(db, NOW - 300, 12.6)
    fight(db, NOW - 200, 1.5, map_id=603, boss_id=6, inst=3)
    fight(db, NOW - 150, 185, map_id=603, boss_id=7, inst=3)
    got = {f.text.split(" died")[0]: f.text for f in facts(db, 101) if f.kind == "boss"}
    assert "died 5 min ago, 13 s after the pull" in got["Heigan the Unclean"]
    assert "died 3 min ago, 1.5 s after the pull" in got["Auriaya"]
    assert "died 2 min ago, 3:05 after the pull" in got["Hodir"]


def test_a_boss_row_without_its_engage_has_no_time(db):
    event(db, NOW - 30, "boss", {"map": 533, "instance_id": 7, "boss_id": 4, "boss_name": "", "state": "killed",
                                 "members": [HUMAN, 101]})
    assert [f.text for f in facts(db, 101) if f.kind == "boss"] == [
        "Heigan the Unclean died 30 s ago (first kill tonight)."]


def test_first_kill_only_once_tonight_and_a_replayed_row_counts_once(db):
    fight(db, NOW - 10 * 3600, 4)  # ten hours ago: still tonight
    fight(db, NOW - 600, 4)
    boss = [f for f in facts(db, 101) if f.kind == "boss"]
    assert len(boss) == 1 and "first kill tonight" not in boss[0].text and boss[0].surprise == 1.5
    row = db.conn.execute("SELECT ts, payload FROM game_event WHERE type='boss' ORDER BY id DESC LIMIT 1").fetchone()
    with db.transaction():
        db.conn.execute("INSERT INTO game_event(ts, type, guid, payload) VALUES (?, 'boss', NULL, ?)",
                        (row[0] + 1, row[1]))
    assert len([f for f in facts(db, 101) if f.kind == "boss"]) == 1


def test_a_kill_after_a_long_quiet_is_a_first_again(db):
    fight(db, NOW - 13 * 3600, 4)
    fight(db, NOW - 600, 4)
    assert "(first kill tonight)" in [f for f in facts(db, 101) if f.kind == "boss"][0].text


def test_tonight_is_twelve_hours_before_the_kill(db):
    fight(db, NOW - 600 - 12 * 3600 - 60, 4)  # read (the span reaches 12.5 h back) but a night before
    fight(db, NOW - 600, 4)
    assert "(first kill tonight)" in [f for f in facts(db, 101) if f.kind == "boss"][0].text


def test_a_one_shot_is_five_seconds_at_most(db):
    fight(db, NOW - 300, ONE_SHOT_S)
    fight(db, NOW - 200, ONE_SHOT_S + 0.1, map_id=603, boss_id=6, inst=3)
    got = {f.text.split(" died")[0]: f.surprise for f in facts(db, 101) if f.kind == "boss"}
    assert got == {"Heigan the Unclean": 2.5, "Auriaya": 2.0}  # first kills, one a one-shot


def test_an_engage_an_hour_before_is_another_fights(db):
    end_ms = int((NOW - 60) * 1000) + SKEW_MS
    p = {"map": 533, "instance_id": 7, "boss_id": 4, "boss_name": "", "members": [HUMAN, 101]}
    event(db, NOW - 60 - 3601, "boss", {**p, "state": "engaged"}, ms=end_ms - 4000)
    event(db, NOW - 60, "boss", {**p, "state": "killed"}, ms=end_ms)
    assert [f.text for f in facts(db, 101) if f.kind == "boss"] == [
        "Heigan the Unclean died 60 s ago (first kill tonight)."]


def test_wipes_count_and_the_third_lifts(db):
    for t in (NOW - 900, NOW - 600, NOW - 300):
        fight(db, t, 41, state="wiped")
    got = sorted((f for f in facts(db, 101) if f.kind == "boss"), key=lambda f: f.at)
    assert got[0].text == "Your group wiped on Heigan the Unclean 15 min ago, 41 s after the pull."
    assert got[1].text.endswith("(the 2nd wipe on it tonight).") and got[1].surprise == 1.0
    assert got[2].text.endswith("(the 3rd wipe on it tonight).") and got[2].surprise == 1.5


def test_her_rank_alone_when_he_is_not_on_the_meter(db):
    end = fight(db, NOW - 60, 30, members=(101, 102))
    pull(db, "off", end, 30, {101: 10, 102: 90}, kind="offline")
    boss = [f for f in facts(db, 101) if f.kind == "boss"][0]
    assert boss.text.endswith(" You were 2nd on damage.") and (boss.his, boss.shared) == (False, False)


# -- records ---------------------------------------------------------------------------------------

def _kill_now(store, seconds=4.0, **kw):
    end = fight(store, NOW - 60, seconds)
    pull(store, "now", end, seconds, {HUMAN: 9900, 101: 100}, **kw)


def test_record_only_with_history(db):
    gate_passed(db)
    _kill_now(db)
    assert "fastest" not in text(db, 101) and "previous best" not in text(db, 101)
    pull(db, "old", int((NOW - 86400) * 1000), 21, {HUMAN: 100})
    got = text(db, 101)
    assert "the fastest Heigan the Unclean kill yet (previous best 21 s)" in got
    boss = [f for f in facts(db, 101) if f.kind == "boss"][0]
    assert boss.surprise == 3.5  # first tonight, a record, a one-shot


def test_no_record_against_another_size_or_difficulty_or_a_faster_kill(db):
    gate_passed(db)
    _kill_now(db, 10.0)
    pull(db, "25", int((NOW - 86400) * 1000), 3, {HUMAN: 100}, size=25, difficulty=1)
    pull(db, "hc", int((NOW - 86300) * 1000), 3, {HUMAN: 100}, difficulty=2)
    assert "fastest" not in text(db, 101)
    pull(db, "fast", int((NOW - 86200) * 1000), 8, {HUMAN: 100})
    assert "fastest" not in text(db, 101)  # 10 s is no record against 8 s


def test_no_record_while_the_gate_measures_or_from_an_assisted_pull(db):
    _kill_now(db)
    pull(db, "old", int((NOW - 86400) * 1000), 21, {HUMAN: 100})
    assert "fastest" not in text(db, 101)  # the gate has not passed: the pulls are a sample
    gate_passed(db)
    with db.transaction():
        db.conn.execute("UPDATE tg_pull SET assisted=1 WHERE id='now'")
    assert "fastest" not in text(db, 101)


def test_a_record_needs_his_complete_pull_and_a_faster_time(db):
    gate_passed(db)
    pull(db, "old", int((NOW - 86400) * 1000), 21, {HUMAN: 100})
    end = fight(db, NOW - 60, 21)
    pull(db, "now", end, 21, {HUMAN: 100})
    assert "fastest" not in text(db, 101)  # as fast is no record
    for column, value in (("kind", "other"), ("complete", 0)):
        with db.transaction():
            db.conn.execute(f"UPDATE tg_pull SET {column}=?, start_ms=end_ms - 4000 WHERE id='now'", (value,))
        assert "fastest" not in text(db, 101), column
        with db.transaction():
            db.conn.execute("UPDATE tg_pull SET kind='his', complete=1 WHERE id='now'")
    assert "fastest" in text(db, 101)  # the same 4 s pull, his and complete


def test_kill_record_filters(db):
    assert kill_record(db.conn, map_id=533, boss_id=4, before=NOW) is None
    pull(db, "a", int((NOW - 9000) * 1000), 21, {HUMAN: 1})
    pull(db, "b", int((NOW - 8000) * 1000), 3, {HUMAN: 1}, size=25, difficulty=1)
    pull(db, "c", int((NOW - 7000) * 1000), 2, {HUMAN: 1}, outcome="wiped")
    pull(db, "d", int((NOW - 6000) * 1000), 1, {HUMAN: 1}, kind="other")
    pull(db, "e", int((NOW - 5000) * 1000), 1, {HUMAN: 1}, assisted=1)
    pull(db, "f", int((NOW + 100) * 1000), 1, {HUMAN: 1})
    assert kill_record(db.conn, map_id=533, boss_id=4, before=NOW) is None  # no gate yet
    gate_passed(db)
    assert kill_record(db.conn, map_id=533, boss_id=4, before=NOW) == 3.0
    assert kill_record(db.conn, map_id=533, boss_id=4, before=NOW, size=10, difficulty=0) == 21.0
    assert kill_record(db.conn, map_id=533, boss_id=4, before=NOW - 8500) == 21.0
    assert kill_record(db.conn, map_id=533, boss_id=5, before=NOW) is None
    db.set_meta("tg_gate", json.dumps({"phase": "passed", "passed_at": NOW - 8500}))
    assert kill_record(db.conn, map_id=533, boss_id=4, before=NOW) == 3.0
    assert kill_record(db.conn, map_id=533, boss_id=4, before=NOW, size=10) is None


# -- his death and hers ----------------------------------------------------------------------------

def test_his_death_for_group_members_only(db):                         # Review Focus 4
    event(db, NOW - 600, "zone", {"guid": HUMAN, "zone_id": DALARAN, "zone_name": "Dalaran"}, guid=HUMAN)
    event(db, NOW - 24, "death", {"guid": HUMAN, "map": 571, "killer_entry": 0}, guid=HUMAN)
    event(db, NOW - 10, "zone", {"guid": HUMAN, "zone_id": ORGRIMMAR, "zone_name": "Orgrimmar"}, guid=HUMAN)
    assert "Testy died 24 s ago." in lines(db, 101, group={HUMAN, 101}, zone=ORGRIMMAR)
    assert any("Testy died" in line for line in lines(db, 103, group={HUMAN, 101}, zone=DALARAN))
    assert not any("Testy died" in line for line in lines(db, 105, group={HUMAN, 101}, zone=ORGRIMMAR))
    assert not any("Testy died" in line for line in lines(db, 105, group={HUMAN, 101}, zone=0))
    death = [f for f in facts(db, 101, group={HUMAN, 101}) if f.kind == "his_death"][0]
    assert (death.his, death.shared, death.surprise) == (True, True, 2.0) and "rez" in death.keys


def test_his_newest_death_she_could_see(db):
    event(db, NOW - 900, "zone", {"guid": HUMAN, "zone_id": DALARAN, "zone_name": "Dalaran"}, guid=HUMAN)
    event(db, NOW - 600, "death", {"guid": HUMAN, "map": 571, "killer_entry": 0}, guid=HUMAN)
    event(db, NOW - 300, "zone", {"guid": HUMAN, "zone_id": ORGRIMMAR, "zone_name": "Orgrimmar"}, guid=HUMAN)
    event(db, NOW - 100, "death", {"guid": HUMAN, "map": 1, "killer_entry": 0}, guid=HUMAN)
    assert [line for line in lines(db, 103, zone=DALARAN) if "died" in line] == ["Testy died 10 min ago."]
    assert [line for line in lines(db, 105, zone=ORGRIMMAR) if "died" in line] == ["Testy died 100 s ago."]


def test_his_death_in_an_instance_only_for_his_group(db):              # Review Focus 4
    """A zone id is the same in every copy of an instance: another Naxxramas is not his."""
    event(db, NOW - 600, "zone", {"guid": HUMAN, "zone_id": 3456, "zone_name": "Naxxramas"}, guid=HUMAN)
    event(db, NOW - 24, "death", {"guid": HUMAN, "map": 533, "killer_entry": 0}, guid=HUMAN)
    assert not any("Testy died" in line for line in lines(db, 105, group={HUMAN, 101}, zone=3456))
    assert "Testy died 24 s ago." in lines(db, 101, group={HUMAN, 101}, zone=3456)


def test_an_unknown_zone_is_no_vantage(db):
    event(db, NOW - 600, "zone", {"guid": HUMAN, "zone_id": 0, "zone_name": ""}, guid=HUMAN)
    event(db, NOW - 24, "death", {"guid": HUMAN, "map": 571, "killer_entry": 0}, guid=HUMAN)
    assert not any("Testy died" in line for line in lines(db, 105, group={HUMAN, 101}, zone=0))


def test_his_death_names_the_spell_tg_death_names(db):
    end = fight(db, NOW - 20, 30, state="wiped", members=(HUMAN, 101))
    pull(db, "w1", end, 30, {HUMAN: 10, 101: 5}, outcome="wiped")
    event(db, NOW - 24, "death", {"guid": HUMAN, "map": 533, "killer_entry": 15936}, guid=HUMAN, ms=end - 4000)
    with db.transaction():  # at_ms counts from the pull's start (26 s into a 30 s pull)
        db.conn.execute("INSERT INTO tg_death(pull, guid, at_ms, spell, source, x, y, hits) "
                        "VALUES ('w1', ?, 26000, 28375, 15936, 0, 0, '[]')", (HUMAN,))
    assert "Testy died 24 s ago." in lines(db, 101, group={HUMAN, 101})  # no name for the spell yet
    db.set_meta("tg:spell_names", json.dumps({"28375": "Decimate"}))
    assert "Testy died 24 s ago to Decimate." in lines(db, 101, group={HUMAN, 101})


def test_her_world_pvp_deaths_collapse(db):
    event(db, NOW - 1500, "zone", {"guid": 101, "zone_id": CRYSTALSONG, "zone_name": "Crystalsong Forest"},
          guid=101)
    for i in range(5):
        pvp_death(db, NOW - 900 + 60 * i, 101)
    pvp_death(db, NOW - 400, 101, map_id=529, zone=3358)  # in Arathi Basin: the scoreboard's
    got = [f for f in facts(db, 101) if f.kind == "her_death"]
    assert [f.text for f in got] == [
        f"You were killed by players 5 times in Crystalsong Forest ({hm(NOW - 900)}-{hm(NOW - 660)})."]
    assert (got[0].his, got[0].shared, got[0].at) == (False, False, NOW - 660)
    assert [f for f in facts(db, 102) if f.kind == "her_death"] == []


def test_one_world_pvp_death_and_her_other_deaths(db):
    pvp_death(db, NOW - 300, 101, zone=4197)
    event(db, NOW - 180, "death", {"guid": 101, "map": 533, "killer_entry": 15936}, guid=101)
    event(db, NOW - 170, "death", {"guid": 101, "map": 489, "killer_entry": 0}, guid=101)  # Warsong Gulch
    got = sorted(f.text for f in facts(db, 101) if f.kind == "her_death")
    assert got == ["You died 3 min ago in Naxxramas.", "You were killed by a player 5 min ago."]
    pvp_death(db, NOW - 60, 102, map_id=572, zone=3968)  # an arena: no scoreboard has it
    event(db, NOW - 3000, "zone", {"guid": 102, "zone_id": 3968, "zone_name": "Ruins of Lordaeron"}, guid=102)
    assert [f.text for f in facts(db, 102) if f.kind == "her_death"] == [
        "You were killed by a player in Ruins of Lordaeron 60 s ago."]


# -- achievements, loot, group, zone ---------------------------------------------------------------

def test_achievement_referent_for_her_and_for_the_guild(db):
    female(db, 104)
    event(db, NOW - 12, "achievement", {"guid": 104, "achievement_id": 165, "name": "Arathi Basin Perfection"},
          guid=104)
    assert "You earned Arathi Basin Perfection 12 s ago; the gz are for you." in text(db, 104)
    assert "Dunna earned Arathi Basin Perfection 12 s ago; the guild's gz are for her." in text(db, 102)
    hers = [f for f in facts(db, 104) if f.kind == "achievement"][0]
    theirs = [f for f in facts(db, 102) if f.kind == "achievement"][0]
    assert (hers.surprise, theirs.surprise, hers.shared, hers.his) == (2.0, 1.0, True, False)
    event(db, NOW - 8, "achievement", {"guid": 103, "achievement_id": 7, "name": "Quiet Deed"}, guid=103)
    event(db, NOW - 6, "achievement", {"guid": HUMAN, "achievement_id": 8, "name": "Loud Deed"}, guid=HUMAN)
    assert "Coros earned Quiet Deed 8 s ago; the guild's gz are for him." in text(db, 102)
    assert "Testy earned Loud Deed 6 s ago; the guild's gz are for him." in text(db, 102)


def test_a_shared_achievement_is_one_line_and_the_kill_stays_on_top(db):
    """The reviewer's case: a six-member kill and the achievement every one of them earned with
    it. One line for the achievement, and "how did that go" still means the kill."""
    everyone = (HUMAN, 101, 102, 103, 104, 105)
    fight(db, NOW - 20, 4, members=everyone)
    for g in everyone:
        event(db, NOW - 19, "achievement", {"guid": g, "achievement_id": 2140, "name": "Big Deed"}, guid=g)
    got = lines(db, 101, group=everyone, trigger="how did that go")
    assert got[0].startswith("Heigan the Unclean died 20 s ago")
    assert [line for line in got if "Big Deed" in line] == [
        "You, Testy and 4 others earned Big Deed 19 s ago; the gz are for you all."]
    assert lines(db, 101, group=everyone)[0].startswith("Heigan the Unclean died")
    deed = [f for f in facts(db, 101) if f.kind == "achievement"]
    assert len(deed) == 1 and (deed[0].his, deed[0].shared, deed[0].surprise) == (True, True, 2.0)


def test_an_achievement_burst_chains_from_its_last_earner(db):
    for i, g in enumerate((102, 103, 104)):  # 50 s apart: the third is 100 s after the first
        event(db, NOW - 150 + 50 * i, "achievement", {"guid": g, "achievement_id": 9, "name": "Slow Deed"}, guid=g)
    assert [f.text for f in facts(db, 101) if f.kind == "achievement"] == [
        "Belra and 2 others earned Slow Deed 50 s ago; the guild's gz are for them."]


def test_an_achievement_burst_without_her_or_him(db):
    for i, g in enumerate((102, 103, 104, 105)):
        event(db, NOW - 120 + 20 * i, "achievement", {"guid": g, "achievement_id": 7, "name": "Big Deed"}, guid=g)
    event(db, NOW - 20, "achievement", {"guid": 104, "achievement_id": 7, "name": "Big Deed"}, guid=104)
    assert "Belra and 3 others earned Big Deed 60 s ago; the guild's gz are for them." in text(db, 101)
    event(db, NOW - 10, "achievement", {"guid": 102, "achievement_id": 8, "name": "Other Deed"}, guid=102)
    event(db, NOW + 50 - 1, "achievement", {"guid": 103, "achievement_id": 8, "name": "Other Deed"}, guid=103)
    got = [f.text for f in facts(db, 101, now=NOW + 60) if "Other Deed" in f.text]
    assert got == ["Belra and 1 other earned Other Deed 11 s ago; the guild's gz are for them."]
    event(db, NOW + 200, "achievement", {"guid": 104, "achievement_id": 8, "name": "Other Deed"}, guid=104)
    assert len([f for f in facts(db, 101, now=NOW + 210) if "Other Deed" in f.text]) == 2  # a later moment


def test_loot_is_hers_only(db):
    event(db, NOW - 90, "loot_won", {"guid": 101, "item_id": 40287, "name": "Plague Scientist's Boots",
                                     "method": "roll"}, guid=101)
    assert "You won Plague Scientist's Boots 90 s ago." in lines(db, 101, group={HUMAN, 101, 102})
    assert not any("Boots" in line for line in lines(db, 102, group={HUMAN, 101, 102}))


def test_group_join_and_his_zone_for_his_group(db):
    event(db, NOW - 4000, "group", {"leader_guid": HUMAN, "raid": False, "members": [HUMAN, 102]})
    event(db, NOW - 200, "group", {"leader_guid": HUMAN, "raid": False, "members": [HUMAN, 101, 102]})
    event(db, NOW - 100, "zone", {"guid": HUMAN, "zone_id": DALARAN, "zone_name": "Dalaran"}, guid=HUMAN)
    group = {HUMAN, 101, 102}
    assert "You joined Testy's group 3 min ago." in lines(db, 101, group=group)
    assert not any("joined" in line for line in lines(db, 102, group=group))  # in it all along
    assert "Testy went to Dalaran 100 s ago." in lines(db, 102, group=group)
    assert not any("Dalaran" in line or "joined" in line for line in lines(db, 105, group=group))
    zone = [f for f in facts(db, 102, group=group, zone=DALARAN) if f.kind == "zone"][0]
    joined = [f for f in facts(db, 101, group=group) if f.kind == "group"][0]
    # context, never what "how was that" points at
    assert (zone.his, zone.shared, joined.his, joined.shared) == (True, False, True, False)
    event(db, NOW - 150, "group", {"leader_guid": HUMAN, "raid": False, "members": [HUMAN, 101, 102, 103]})
    event(db, NOW - 50, "group", {"leader_guid": HUMAN, "raid": False, "members": [HUMAN, 101, 102]})
    assert not any("joined" in line for line in lines(db, 103, group=group))  # she left again


def test_he_joins_a_group_she_is_in(db):
    """A group row is always his group: Belra's raid appears with Coros already in it, so he joined."""
    event(db, NOW - 300, "group", {"leader_guid": HUMAN, "raid": False, "members": [HUMAN, 105]})
    event(db, NOW - 200, "group", {"leader_guid": 102, "raid": True, "members": [102, HUMAN, 103]})
    assert "Testy joined Belra's raid, with you in it, 3 min ago." in lines(db, 103, group={102, HUMAN, 103})
    assert "Testy joined your raid 3 min ago." in lines(db, 102, group={102, HUMAN, 103})
    event(db, NOW - 100, "group", {"leader_guid": 999, "raid": False, "members": [999, HUMAN, 104]})
    assert "Testy joined the group you are in 100 s ago." in lines(db, 104, group={999, HUMAN, 104})


def test_she_joins_a_group_he_is_in(db):
    event(db, NOW - 300, "group", {"leader_guid": 102, "raid": True, "members": [102, HUMAN]})
    event(db, NOW - 200, "group", {"leader_guid": 102, "raid": True, "members": [102, HUMAN, 103]})
    assert "You joined Belra's raid with Testy 3 min ago." in lines(db, 103, group={102, HUMAN, 103})
    event(db, NOW - 120, "group", {"leader_guid": 999, "raid": False, "members": [999, HUMAN]})
    event(db, NOW - 100, "group", {"leader_guid": 999, "raid": False, "members": [999, HUMAN, 104]})
    assert "You joined a group with Testy 100 s ago." in lines(db, 104, group={999, HUMAN, 104})
    event(db, NOW - 60, "group", {"leader_guid": HUMAN, "raid": False, "members": [HUMAN, 999, 104, 105]})
    assert "You joined Testy's group 60 s ago." in lines(db, 105, group={999, HUMAN, 104, 105})


# -- pastes and privacy ----------------------------------------------------------------------------

def test_his_paste_is_her_meaning_for_his_group_only(db):
    for i, line in enumerate(DETAILS):
        chat(db, NOW - 20 + i * 0.3, "raid", HUMAN, line)
    paste = recent_paste(db.conn, human=HUMAN, now=NOW)[0]
    assert meaning(paste, guid=101, names=NAMES, human=HUMAN, called=CALLED) in lines(db, 101, group={HUMAN, 101})
    assert lines(db, 105, group={HUMAN, 101}) == []
    fact = [f for f in facts(db, 101, group={HUMAN, 101}) if f.kind == "paste"][0]
    assert (fact.his, fact.shared) == (True, True) and fact.at == pytest.approx(NOW - 20 + 0.6)


def test_no_private_line_ever_feeds_a_fact(db):                        # Review Focus 4
    secret = ["Details!: Damage Done for Velvet Hour [0:16 EF]", "1. Arkon .......... 5.13M (327.4k, 91.8%)"]
    for i, line in enumerate(secret):
        chat(db, NOW - 60 + i, "whisper", HUMAN, line, to=101)
        chat(db, NOW - 50 + i, "dm:101", HUMAN, line, to=101)
        chat(db, NOW - 40 + i, "gdm:7", HUMAN, line)
        chat(db, NOW - 30 + i, "officer", HUMAN, line)
    for guid in (101, 102):
        got = facts(db, guid, group={HUMAN, 101, 102})
        assert all(f.kind != "paste" for f in got)
        assert not any("Velvet Hour" in line for line in lines(db, guid, group={HUMAN, 101, 102}))


def test_non_participant_never_sees_a_battleground_or_a_fight(db):     # Review Focus 4
    ab_match(db, NOW - 30)
    fight(db, NOW - 300, 4, members=(HUMAN, 101, 102))
    event(db, NOW - 600, "zone", {"guid": HUMAN, "zone_id": DALARAN, "zone_name": "Dalaran"}, guid=HUMAN)
    event(db, NOW - 24, "death", {"guid": HUMAN, "map": 571, "killer_entry": 0}, guid=HUMAN)
    event(db, NOW - 200, "group", {"leader_guid": HUMAN, "raid": True, "members": [HUMAN, 101, 102]})
    event(db, NOW - 90, "loot_won", {"guid": 101, "item_id": 1, "name": "Some Boots", "method": "roll"}, guid=101)
    pvp_death(db, NOW - 500, 101)
    for i, line in enumerate(DETAILS):
        chat(db, NOW - 20 + i * 0.3, "raid", HUMAN, line)
    group = {HUMAN, 101, 102}
    assert happened(db.conn, guid=105, human=HUMAN, now=NOW, names=NAMES, called=CALLED,
                    group=frozenset(group), zone=ORGRIMMAR, trigger="how did that go") == []
    assert {f.kind for f in facts(db, 101, group=group, zone=DALARAN)} >= {"bg", "boss", "his_death", "paste",
                                                                            "loot", "her_death", "group", "zone"}
    assert lines(db, HUMAN, group=group) == []  # his own block is no member's


# -- salience and the block ------------------------------------------------------------------------

def _fact(**kw):
    base = dict(kind="boss", at=NOW - 300, text="x", shared=True, his=True, surprise=1.5,
                keys=frozenset({"heigan", "heigan the unclean"}))
    return Fact(**{**base, **kw})


def test_salience_formula():
    assert salience(_fact(), now=NOW, trigger="") == pytest.approx(0.75)
    assert salience(_fact(), now=NOW, trigger="heigan ez") == pytest.approx(1.5)
    assert salience(_fact(), now=NOW, trigger="Heigan the Unclean, finally") == pytest.approx(1.5)
    assert salience(_fact(), now=NOW, trigger="heiganx") == pytest.approx(0.75)
    assert salience(_fact(his=False, shared=False), now=NOW, trigger="") == pytest.approx(0.5 * 0.5 * 0.6 * 1.5)
    assert salience(_fact(at=NOW), now=NOW, trigger="gg") == pytest.approx(1.5)  # not the newest: no lift
    assert salience(_fact(at=NOW), now=NOW, trigger="gg", newest=True) == pytest.approx(3.0)
    assert salience(_fact(at=NOW, his=False), now=NOW, trigger="gg", newest=True) == pytest.approx(0.75)
    assert salience(_fact(at=NOW, kind="achievement"), now=NOW, trigger="gg", newest=True) == pytest.approx(1.5)


def test_referent_free_trigger_lifts_the_newest_shared_fact(db):
    fight(db, NOW - 4 * 3600, 4, members=(HUMAN, 101))   # so the next is not tonight's first
    fight(db, NOW - 600, 4, members=(HUMAN, 101))
    event(db, NOW - 10, "achievement", {"guid": 104, "achievement_id": 7, "name": "Quiet Deed"}, guid=104)
    assert "earned" in lines(db, 101, group={HUMAN, 101}, trigger="")[0]
    assert "Heigan" in lines(db, 101, group={HUMAN, 101}, trigger="gg")[0]
    assert "Heigan" in lines(db, 101, group={HUMAN, 101}, trigger="heigan was easy")[0]


def test_only_the_newest_shared_fact_is_lifted(db):
    fight(db, NOW - 300, 4, members=(HUMAN, 101))  # tonight's first one-shot: 0.5 x 2.5
    for i, line in enumerate(DETAILS):  # his paste after it: about 0.96
        chat(db, NOW - 20 + i * 0.3, "raid", HUMAN, line)
    assert lines(db, 101, group={HUMAN, 101})[0].startswith("Heigan the Unclean died")
    assert lines(db, 101, group={HUMAN, 101}, trigger="gg")[0].startswith("Testy pasted")


def test_block_fits_its_budget_and_count(db):
    female(db, 104)
    ab_match(db, NOW - 400)
    end = fight(db, NOW - 300, 4)
    pull(db, "p1", end, 4, {HUMAN: 9900, 101: 100})
    event(db, NOW - 24, "death", {"guid": HUMAN, "map": 533, "killer_entry": 0}, guid=HUMAN)
    event(db, NOW - 12, "achievement", {"guid": 104, "achievement_id": 7, "name": "Quiet Deed"}, guid=104)
    event(db, NOW - 90, "loot_won", {"guid": 101, "item_id": 1, "name": "Some Boots", "method": "roll"}, guid=101)
    pvp_death(db, NOW - 700, 101)
    for i, line in enumerate(DETAILS):
        chat(db, NOW - 20 + i * 0.3, "raid", HUMAN, line)
    group = {HUMAN, 101}
    every = {f.text for f in facts(db, 101, group=group)}
    got = lines(db, 101, group=group)
    assert len(every) > MAX_FACTS and len(got) == MAX_FACTS and set(got) <= every
    assert estimate_tokens(HAPPENED_HEAD + "\n" + "\n".join("- " + line for line in got)) <= HAPPENED_TOKENS
    small = lines(db, 101, group=group, budget=60)
    assert small and set(small) <= every and len(small) < len(got)
    assert estimate_tokens(HAPPENED_HEAD + "\n" + "\n".join("- " + line for line in small)) <= 60
    assert lines(db, 101, group=group, most=2) == got[:2]


def test_no_episode_no_lines(db):
    assert happened(db.conn, guid=101, human=HUMAN, now=NOW, names=NAMES, called=CALLED,
                    group=frozenset({HUMAN, 101}), zone=DALARAN, trigger="how did that go") == []
    assert facts(db, 101) == []


def test_old_episodes_are_gone(db):
    ab_match(db, NOW - EPISODE_WINDOW_S - 60)
    fight(db, NOW - EPISODE_WINDOW_S - 60, 4)
    event(db, NOW - EPISODE_WINDOW_S - 1, "achievement", {"guid": 101, "achievement_id": 7, "name": "Old Deed"},
          guid=101)
    assert lines(db, 101, group={HUMAN, 101}) == []



def test_his_meter_row_is_read_by_his_character_name(db):
    """Codex round (#571): his addon names him by his character ("Testmage"), while the guild calls
    him by his nickname ("Zan" in the live prompt's name map). His share is read by his_name, his
    character's; the line still says what the guild calls him."""
    rows = ["Details!: Damage Done for Heigan the Unclean [0:04 EF]",
            "1. Testmage .......... 5.13M (327.4k, 91.8%)", "2. Arkon .......... 168.0k (10.5k, 3.0%)"]
    for i, row in enumerate(rows):
        chat(db, NOW - 30 + i, "raid", HUMAN, row)
    called = {**NAMES, HUMAN: "Zan"}  # the live map: his guid resolves to what the guild calls him
    kw = dict(guid=101, human=HUMAN, now=NOW, names=called, called="Zan", group=frozenset(EVERYONE), zone=0,
              trigger="")
    got = " ".join(happened(db.conn, his_name="Testmage", **kw))
    assert "Zan pasted" in got and "he did 91.8%" in got and "you were 2nd" in got
    assert "Testmage" not in got
    assert "he did" not in " ".join(happened(db.conn, **kw))  # without his character's name, no share
