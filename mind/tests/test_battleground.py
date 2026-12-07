"""The battleground a member played, live and after (talk/battleground.py), from Task 10's bg_*
rows. Invented data only: owner guid 1, TEST_CAST 101-105."""
import json
from dataclasses import replace

import pytest

from leeroy_mind.perception.coverage import covered
from leeroy_mind.perception.observed import Observed
from leeroy_mind.protocol import BgJoin, BgLeave, BgRow, BgScore, BgStart, BgUpdate
from leeroy_mind.culture.wowcal import BOOT_KEY
from leeroy_mind.talk.battleground import (LAST_MATCH_S, LIVE_STALE_S, OBJECTIVES, SILENCE_S, Match,
                                           match_line, match_lines, matches, memory_text,
                                           participant)

HUMAN = 1
AV, WSG, AB = 1, 2, 3
NAMES = {1: "Rabbi", 101: "Arkon", 102: "Belra", 103: "Coros", 104: "Dunna", 105: "Ebbo"}
T = 50_000.0  # mind-clock seconds


def put(store, ev, ts):
    return store.insert_game_event(ev, session_id=None, ts=ts)


def row(guid, kb, deaths=0, objectives=(), team="horde"):
    return BgRow(guid, team, kb, kb + 5, deaths, 100, 1000, 0, tuple(objectives))


def lines(store, guid, now, **kw):
    return match_lines(store.conn, guid=guid, human=HUMAN, now=now, names=kw.pop("names", NAMES),
                       called="Rabbi", **kw)


def joins(store, t, guids=(HUMAN, 101), *, inst=9, bg=AB, team="horde"):
    for g in guids:
        put(store, BgJoin(0, inst, bg, g, team), t)


def live_ab(store, t=T, *, inst=9, guids=(HUMAN, 101), rows=None):
    """Him and Arkon in Arathi Basin, created as they joined: the gates opened 2 min in, the newest
    scoreboard at 4:12 on the match clock."""
    joins(store, t, guids, inst=inst)
    put(store, BgStart(0, inst, AB, 529), t + 120)
    rows = rows if rows is not None else (row(HUMAN, 31), row(101, 2, 0, (0, 0)))
    put(store, BgUpdate(0, inst, AB, 252_000, 430, 1210, rows), t + 252)
    return t + 252


def finished_ab(store, t=T, *, inst=9, guids=(HUMAN, 101), alliance=0, horde=1600, rows=None):
    """The same match played out: Horde 1600-0 in 4:58; returns when it ended."""
    live_ab(store, t, inst=inst, guids=guids)
    rows = rows if rows is not None else (row(HUMAN, 69, 0, (5, 1)), row(101, 3, 0, (2, 0)))
    put(store, BgScore(0, inst, AB, 529, 298_000, "horde", alliance, horde, rows), t + 298)
    return t + 298


# -- live -----------------------------------------------------------------------------------------

def test_live_match_card_for_participants_only(store):                    # Review Focus 4
    at = live_ab(store)
    assert lines(store, 101, at) == ["In Arathi Basin with Rabbi, 4:12 in: Horde 1210, Alliance 430. "
                                     "You: 2 killing blows, 0 deaths. Rabbi: 31 killing blows."]
    assert lines(store, 105, at) == []
    assert lines(store, HUMAN, at) == []  # his own card is no member's


def test_live_clock_runs_on_from_the_newest_scoreboard(store):
    at = live_ab(store)
    assert lines(store, 101, at + 30)[0].startswith("In Arathi Basin with Rabbi, 4:42 in: ")


def test_live_match_goes_quiet_after_its_last_update_is_stale(store):
    at = live_ab(store)
    assert lines(store, 101, at + LIVE_STALE_S)
    assert lines(store, 101, at + LIVE_STALE_S + 1) == []


def test_her_team_first_in_the_live_score(store):
    rows = (row(HUMAN, 31), row(101, 2, team="alliance"))
    at = live_ab(store, rows=rows)
    assert ": Alliance 430, Horde 1210. " in lines(store, 101, at)[0]


def test_waiting_for_the_gates_shows_the_last_match_not_a_live_one(store):
    end = finished_ab(store)
    joins(store, end + 600, inst=12)  # queued again: joined, no scoreboard yet
    got = lines(store, 101, end + 660)
    assert len(got) == 1 and got[0].startswith("Last battleground (11 min ago): Arathi Basin")


def test_late_joiner_without_a_start_is_in_the_live_match(store):
    put(store, BgJoin(0, 9, AB, 101, "horde"), T + 300)  # no bg_start: the gates were open
    put(store, BgUpdate(0, 9, AB, 400_000, 500, 900, (row(101, 1),)), T + 310)
    assert lines(store, 101, T + 310) == ["In Arathi Basin, 6:40 in: Horde 900, Alliance 500. "
                                          "You: 1 killing blow, 0 deaths."]


def test_a_member_who_left_gets_no_live_line(store):
    at = live_ab(store)
    put(store, BgLeave(0, 9, 101), at + 5)
    assert lines(store, 101, at + 6) == []
    assert lines(store, 102, at + 6) == []
    put(store, BgLeave(0, 9, HUMAN), at + 5)
    joins(store, at + 7, (102,))
    put(store, BgUpdate(0, 9, AB, 270_000, 450, 1300, (row(102, 0),)), at + 8)
    assert lines(store, 102, at + 8) == ["In Arathi Basin, 4:30 in: Horde 1300, Alliance 450. "
                                         "You: 0 killing blows, 0 deaths."]  # he left: not "with" him


def test_other_guild_members_in_the_match_are_named_after_him(store):
    at = live_ab(store, guids=(HUMAN, 101, 102, 104),
                 rows=(row(HUMAN, 31), row(101, 2), row(102, 1), row(104, 0)))
    line = lines(store, 101, at)[0]
    assert line.startswith("In Arathi Basin with Rabbi, Belra and Dunna, 4:12 in: ")
    assert "Arkon" not in line
    assert lines(store, 101, at, names={1: "Rabbi"})[0].startswith("In Arathi Basin with Rabbi, 4:12 in")


# -- last match -----------------------------------------------------------------------------------

def test_last_match_fixed_wording(store):
    end = finished_ab(store, alliance=430)
    assert lines(store, 101, end + 35 * 60) == [
        "Last battleground (35 min ago): Arathi Basin with Rabbi, Horde won 1600-430 in 4:58. "
        "You: 3 killing blows, 0 deaths, 2 bases assaulted. Rabbi: 69 killing blows, 0 deaths."]


def test_shutout_wording(store):
    end = finished_ab(store)
    line = lines(store, 101, end + 35 * 60)[0]
    assert "1600-0" in line and "shutout" in line
    assert line.startswith("Last battleground (35 min ago): Arathi Basin with Rabbi, "
                           "Horde won 1600-0 in 4:58, a shutout. You: ")


def test_last_match_kept_six_hours_then_gone(store):
    end = finished_ab(store)
    assert lines(store, 101, end + 6 * 3600 - 1) and lines(store, 101, end + 6 * 3600)
    assert lines(store, 101, end + 6 * 3600 + 1) == []
    assert LAST_MATCH_S == 6 * 3600 and LIVE_STALE_S == 90


def test_only_her_own_last_match(store):
    end = finished_ab(store)
    finished_ab(store, end + 600, inst=10, guids=(HUMAN, 102),
                rows=(row(HUMAN, 10), row(102, 4)))
    assert lines(store, 101, end + 1800)[0].startswith("Last battleground (30 min ago): ")
    assert lines(store, 102, end + 1800)[0].startswith("Last battleground (15 min ago): ")
    assert lines(store, 105, end + 1800) == []


def test_live_match_outranks_her_last_one(store):
    end = finished_ab(store)
    at = live_ab(store, end + 300, inst=10)
    assert lines(store, 101, at)[0].startswith("In Arathi Basin with Rabbi, 4:12 in")
    assert len(lines(store, 101, at)) == 1


def test_objectives_named_by_bg_type(store):
    end = finished_ab(store)
    line = lines(store, 101, end + 60)[0]
    assert "2 bases assaulted" in line and "flag" not in line and "bases defended" not in line
    put(store, BgJoin(0, 11, WSG, 102, "horde"), end + 100)
    put(store, BgScore(0, 11, WSG, 489, 900_000, "horde", 1, 3, (row(102, 4, 1, (1, 2)),)), end + 1000)
    wsg = lines(store, 102, end + 1060)[0]
    assert "You: 4 killing blows, 1 death, 1 flag capture, 2 flag returns." in wsg
    assert "Horde won 3-1 in 15:00." in wsg and "base" not in wsg
    put(store, BgJoin(0, 12, WSG, 103, "horde"), end + 100)
    put(store, BgScore(0, 12, WSG, 489, 1_500_000, "horde", 0, 0, (row(103, 0),)), end + 1600)
    nil = lines(store, 103, end + 1660)[0]  # a known 0-0 with a winner is no shutout
    assert "Horde won 0-0 in 25:00." in nil and "shutout" not in nil
    assert OBJECTIVES[AB] == ("bases assaulted", "bases defended") and OBJECTIVES[7] == ("flag captures",)


def test_unknown_team_scores_are_never_numbers(store):
    put(store, BgJoin(0, 12, AV, 101, "horde"), T)
    put(store, BgUpdate(0, 12, AV, 252_000, -1, -1, (row(101, 2, 1, (1, 0, 0, 0, 0)),)), T + 300)
    live = lines(store, 101, T + 300)[0]
    assert live == "In Alterac Valley, 4:12 in. You: 2 killing blows, 1 death, 1 graveyard assaulted."
    put(store, BgScore(0, 12, AV, 30, 1_120_000, "horde", -1, -1, (row(101, 4, 2, (1, 0, 2, 0, 0)),)),
        T + 1200)
    last = lines(store, 101, T + 1260)[0]
    assert last == ("Last battleground (1 min ago): Alterac Valley, Horde won in 18:40. "
                    "You: 4 killing blows, 2 deaths, 1 graveyard assaulted, 2 towers assaulted.")
    assert "-1" not in live + last and "0-0" not in last and "shutout" not in last


def test_no_winner_reads_as_a_draw(store):
    put(store, BgJoin(0, 13, WSG, 101, "horde"), T)
    put(store, BgScore(0, 13, WSG, 489, 1_500_000, "none", 1, 1, (row(101, 6),)), T + 1500)
    assert "Warsong Gulch, a draw at 1-1 in 25:00." in lines(store, 101, T + 1560)[0]
    put(store, BgJoin(0, 14, AV, 102, "horde"), T)
    put(store, BgScore(0, 14, AV, 30, 1_500_000, "none", -1, -1, (row(102, 6),)), T + 1500)
    assert "Alterac Valley, no winner in 25:00." in lines(store, 102, T + 1560)[0]


def test_she_left_before_the_end(store):
    live_ab(store, guids=(HUMAN, 101, 102))
    put(store, BgLeave(0, 9, 102), T + 380)  # Belra left: no row on the final scoreboard
    end = T + 400
    put(store, BgScore(0, 9, AB, 529, 298_000, "horde", 0, 1600,
                       (row(HUMAN, 69), row(101, 3, 0, (2, 0)))), end)
    line = lines(store, 102, end + 60)[0]
    assert line.startswith("Last battleground (1 min ago): Arathi Basin with Rabbi and Arkon, ")
    assert "You left before the end." in line and "You:" not in line


def test_ended_before_filters_finished_matches_only(store):              # pre-flight C5
    end = finished_ab(store)
    assert lines(store, 101, end + 60, ended_before=end - 1) == []
    assert lines(store, 101, end + 60, ended_before=end)[0].startswith("Last battleground")
    at = live_ab(store, end + 300, inst=10)
    assert lines(store, 101, at, ended_before=end - 1)[0].startswith("In Arathi Basin")


def test_a_recycled_instance_id_is_a_new_match(store):
    end = finished_ab(store, guids=(HUMAN, 102), rows=(row(HUMAN, 9), row(102, 1)))
    at = live_ab(store, end + 900)  # instance 9 again, after the server restarted
    found = matches(store.conn, now=at, since=T)
    assert [(m.instance_id, m.ended is None) for m in found] == [(9, False), (9, True)]
    assert found[1].joined == frozenset({HUMAN, 101}) and not participant(found[1], 102)
    assert lines(store, 102, at)[0].startswith("Last battleground (19 min ago)")


def test_matches_and_participant(store):
    end = finished_ab(store, guids=(HUMAN, 101, 102))
    m, = matches(store.conn, now=end + 10, since=end - 1)
    assert (m.instance_id, m.bg_type, m.started, m.ended, m.winner) == (9, AB, T + 120, end, "horde")
    assert (m.alliance, m.horde, m.duration_s) == (0, 1600, 298)
    assert set(m.rows) == {HUMAN, 101} and m.joined == frozenset({HUMAN, 101, 102})
    assert participant(m, 102) and participant(m, 101) and not participant(m, 105)
    assert matches(store.conn, now=end + 10, since=end + 5) == []


def test_match_line_renders_a_given_match(store):                        # pre-flight C6
    end = finished_ab(store)
    m, = matches(store.conn, now=end + 120, since=end - 1)
    kw = dict(guid=101, human=HUMAN, now=end + 120, names=NAMES, called="Rabbi")
    assert match_line(m, **kw) == lines(store, 101, end + 120)[0]
    live = replace(m, ended=None, winner="", alliance=430, horde=1210, duration_s=252)
    assert match_line(live, **kw).startswith("In Arathi Basin with Rabbi, 4:12 in: Horde 1210")


def test_the_last_match_meets_the_p1_yardstick(store):
    end = finished_ab(store)
    seen = Observed("bg_result", ("Arathi Basin",), end)
    assert covered(seen, "Battleground:\n- " + lines(store, 101, end + 60)[0])


# -- memory text ----------------------------------------------------------------------------------

def match(**kw):
    base = dict(instance_id=9, bg_type=AB, started=T, ended=T + 298, winner="horde", alliance=0,
                horde=1600, duration_s=298, rows={HUMAN: row(HUMAN, 69), 101: row(101, 3, 0, (2, 0))},
                joined=frozenset({HUMAN, 101}))
    return Match(**{**base, **kw})


def test_memory_text_in_her_own_words():
    assert memory_text(match(), guid=101, human=HUMAN, called="Rabbi") == (
        "I played Arathi Basin with Rabbi: we won 1600-0 in 4:58, a shutout. "
        "I had 3 killing blows, 0 deaths and 2 bases assaulted; Rabbi had 69 killing blows.")
    lost = match(rows={101: row(101, 1, 4, team="alliance")}, alliance=430, joined=frozenset({101}))
    assert memory_text(lost, guid=101, human=HUMAN, called="Rabbi") == (
        "I played Arathi Basin: we lost 430-1600 in 4:58. I had 1 killing blow and 4 deaths.")
    av = match(bg_type=AV, alliance=-1, horde=-1, rows={101: row(101, 2)}, joined=frozenset({101}))
    assert "we won in 4:58." in memory_text(av, guid=101, human=HUMAN, called="Rabbi")
    gone = match(rows={HUMAN: row(HUMAN, 69)})
    assert "I left before the end" in memory_text(gone, guid=101, human=HUMAN, called="Rabbi")


@pytest.mark.parametrize("seconds,clock", [(0, "0:00"), (59, "0:59"), (298, "4:58"), (3725, "1:02:05")])
def test_durations_read_as_a_clock(seconds, clock):
    m = match(duration_s=seconds)
    assert f" in {clock}" in match_line(m, guid=101, human=HUMAN, now=T + 400, names=NAMES,
                                         called="Rabbi")


# -- one instance id, several matches (a worldserver stop sends no bg_score; ids start again) ----

def test_a_dead_match_without_a_start_stays_apart_from_the_next_on_its_id(store):
    put(store, BgJoin(0, 9, AB, 104, "horde"), T)  # Dunna joined after its gates opened
    put(store, BgUpdate(0, 9, AB, 400_000, 100, 200, (row(104, 1),)), T + 30)
    end = finished_ab(store, T + 3600)  # the server restarted; him and Arkon, same id and type
    assert lines(store, 104, end - 46) == [] and lines(store, 104, end + 60) == []
    assert lines(store, 101, end + 60)[0].startswith("Last battleground (1 min ago): Arathi Basin with Rabbi, Horde")
    found = matches(store.conn, now=end + 60, since=T - 1)
    assert [(sorted(m.joined), m.ended is None) for m in found] == [([104], True), ([HUMAN, 101], False)]


def test_a_dead_match_with_a_start_keeps_none_of_the_next_matchs_joins(store):
    joins(store, T, (104,))
    put(store, BgStart(0, 9, AB, 529), T + 120)
    put(store, BgUpdate(0, 9, AB, 300_000, 100, 200, (row(104, 1),)), T + 300)
    t2 = T + 3600
    joins(store, t2, (HUMAN, 101, 102))
    put(store, BgLeave(0, 9, 102), t2 + 60)  # Belra left during the preparation
    put(store, BgStart(0, 9, AB, 529), t2 + 120)
    put(store, BgUpdate(0, 9, AB, 252_000, 430, 1210, (row(HUMAN, 31), row(101, 2))), t2 + 252)
    put(store, BgScore(0, 9, AB, 529, 298_000, "horde", 0, 1600, (row(HUMAN, 69), row(101, 3, 0, (2, 0)))),
        t2 + 298)
    assert "You left before the end." in lines(store, 102, t2 + 360)[0]
    assert lines(store, 104, t2 + 360) == []
    old, new = matches(store.conn, now=t2 + 360, since=T - 1)
    assert (old.joined, old.ended) == (frozenset({104}), None)
    assert new.joined == frozenset({HUMAN, 101, 102}) and new.started == t2 + 120


def test_another_type_under_the_same_id_is_another_match(store):
    put(store, BgJoin(0, 9, WSG, 104, "horde"), T)
    put(store, BgJoin(0, 9, AB, 101, "horde"), T + 300)
    found = matches(store.conn, now=T + 300, since=T - 1)
    assert [(m.bg_type, sorted(m.joined)) for m in found] == [(WSG, [104]), (AB, [101])]


def test_waiting_rows_far_apart_are_two_matches(store):
    put(store, BgJoin(0, 9, AB, 104, "horde"), T)  # queued, then the server went down
    put(store, BgJoin(0, 9, AB, 101, "horde"), T + SILENCE_S + 1)
    assert [sorted(m.joined) for m in matches(store.conn, now=T + 2000, since=T - 1)] == [[104], [101]]


def test_a_worldserver_start_ends_every_match_before_it(store):
    put(store, BgJoin(0, 9, AB, 104, "horde"), T)
    put(store, BgJoin(0, 9, AB, 101, "horde"), T + 200)
    assert [sorted(m.joined) for m in matches(store.conn, now=T + 300, since=T - 1)] == [[101, 104]]
    store.set_meta(BOOT_KEY, json.dumps({"started": T + 100, "seen": T + 150}))  # culture's hello note
    assert [sorted(m.joined) for m in matches(store.conn, now=T + 300, since=T - 1)] == [[104], [101]]


def test_a_long_match_is_one_match_though_only_its_newest_update_is_kept(store):
    joins(store, T, (101, 102), inst=12, bg=AV)
    put(store, BgStart(0, 12, AV, 30), T + 120)
    put(store, BgLeave(0, 12, 102), T + 1500)  # 23 min of stored silence: the keepalives were replaced
    put(store, BgUpdate(0, 12, AV, 2_400_000, -1, -1, (row(101, 9),)), T + 2400)
    m, = matches(store.conn, now=T + 2400, since=T - 1)
    assert m.joined == frozenset({101, 102}) and m.started == T + 120
    assert lines(store, 101, T + 2400)[0].startswith("In Alterac Valley, 40:00 in. You: 9 killing blows")
    put(store, BgScore(0, 12, AV, 30, 2_500_000, "horde", -1, -1, (row(101, 9),)), T + 2500)
    assert "You left before the end." in lines(store, 102, T + 2560)[0]


def test_a_score_stored_twice_is_one_match(store):
    end = finished_ab(store)
    again = BgScore(0, 9, AB, 529, 298_000, "horde", 0, 1600, (row(HUMAN, 69, 0, (5, 1)), row(101, 3, 0, (2, 0))))
    put(store, again, end + 30)  # the bridge sent it again
    assert len(matches(store.conn, now=end + 120, since=T - 1)) == 1
    assert lines(store, 101, end + 120)[0].startswith("Last battleground (2 min ago): ")


def test_a_start_dates_its_match(store):
    put(store, BgJoin(0, 9, AB, 104, "horde"), T)  # the old run, cut in its preparation
    joins(store, T + 400, (HUMAN, 101))  # the next run on the same id, under SILENCE_S later
    put(store, BgStart(0, 9, AB, 529), T + 520)
    assert [sorted(m.joined) for m in matches(store.conn, now=T + 530, since=T - 1)] == [[104], [HUMAN, 101]]


def test_a_late_joiners_scoreboard_dates_its_match(store):
    put(store, BgJoin(0, 9, AB, 104, "horde"), T)  # the old run
    put(store, BgJoin(0, 9, AB, 101, "horde"), T + 500)  # joined the next after its gates: no bg_start
    put(store, BgUpdate(0, 9, AB, 210_000, 300, 400, (row(101, 0),)), T + 510)  # created at T + 300
    assert [sorted(m.joined) for m in matches(store.conn, now=T + 510, since=T - 1)] == [[104], [101]]
    assert lines(store, 104, T + 510) == []


def test_a_scoreboard_stored_late_keeps_its_matchs_joins(store):
    joins(store, T, (HUMAN, 101))
    put(store, BgStart(0, 9, AB, 529), T + 120)
    put(store, BgScore(0, 9, AB, 529, 298_000, "horde", 0, 1600, (row(HUMAN, 69), row(101, 3, 0, (2, 0)))),
        T + 448)  # the mind took it 150 s after the end: its clock dates the match too late
    m, = matches(store.conn, now=T + 500, since=T - 1)
    assert m.joined == frozenset({HUMAN, 101}) and m.started == T + 120
