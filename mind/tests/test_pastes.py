"""Addon paste detection (variety track D1): synthetic lines, invented names."""
import random

import pytest

from leeroy_mind.storage.rows import ChatLineRow
from leeroy_mind.talk.pastes import (NUMBERED_RE, PASTE_BURST_S, PASTE_SETTLE_S, PasteBurst, focus_row,
                                     is_addon_row, machine_kind, named, paste_kind, row_members)


def row(i, text):
    return ChatLineRow(id=i, ts=100.0 + i, channel="guild", from_guid=1, from_name="Owner", to_guid=0,
                       text=text, map=0, zone=0, session_id=1, thread_id=None, origin="human")


@pytest.mark.parametrize("text", ["Recount - Damage Done for Overall Data", "3. Kath 327412 (7008.0, 1.6%)",
                                  "RBS:: missing flask: Arkon", "<Flask of the Frost Wyrm> Belra",
                                  "1. Zan 12.5k (900.1)", "Skada: Damage", "[RBS] done"])
def test_addon_rows_are_pastes(text):
    assert is_addon_row(text)


@pytest.mark.parametrize("text", ["3 more pulls", "1. pull the boss", "lol 10/10"])
def test_ordinary_lines_are_not_pastes(text):
    assert not is_addon_row(text)


def test_named_and_focus_rows():
    rows = [row(1, "Recount - Damage Done for Overall Data"), row(2, "1. Zan 327412 (7008.0, 1.6%)"),
            row(3, "2. Testmage 200000 (5000.0, 1.0%)"), row(4, "3. Zan 1 (1.0, 0.1%)")]
    names = {101: "Zan", 102: "Testmage", 103: "Quillon"}
    assert named(rows, names) == [101, 102]
    assert focus_row(rows, random.Random(1)) in (rows[1], rows[3])
    only = [row(1, "Recount - x")]
    assert focus_row(only, random.Random(1)) is only[0]
    assert PASTE_BURST_S == 60.0 and PASTE_SETTLE_S == 5.0
    assert PasteBurst("guild", 0, 100.0, rows).rows is rows


def test_named_strips_realm_suffix_and_trailing_punctuation():
    names = {101: "Zan", 102: "Testmage"}
    rows = [row(1, "1. Zan-Quillonrealm: 5000 (1.0, 1%)"), row(2, "2. Testmage, 400 (1.0, 1%)")]
    assert named(rows, names) == [101, 102]


def test_named_reads_rbs_and_flask_rows():
    names = {101: "Zan", 102: "Testmage", 103: "Quillon"}
    rows = [row(1, "RBS:: missing flask: Zan"), row(2, "<Flask of the Frost Wyrm> Testmage-Realm,")]
    assert named(rows, names) == [101, 102]
    assert named([row(3, "RBS:: missing flask: Nobody")], names) == []


def test_row_members_reads_any_check_tag_row():
    by_name = {"arkon": 101, "belra": 102, "coros": 103}
    assert row_members(row(1, " <Well Fed>: Belra"), by_name) == [102]
    assert row_members(row(2, " <Power Word: Fortitude>: Belra, Coros"), by_name) == [102, 103]
    assert row_members(row(3, " <Paladin blessing>: Coros(BoS), Arkon(BoS)"), by_name) == [103, 101]
    assert row_members(row(4, " <Flask or two Elixirs>: Arkon, Belra-Realm,"), by_name) == [101, 102]
    assert row_members(row(5, "<Flask of the Frost Wyrm> Coros"), by_name) == [103]
    assert row_members(row(6, " <Mana less than 80%>: 3"), by_name) == []


DETAILS = ["Details!: Damage Done for Trash Cleanup [0:16 EF]",
           "1. Qanyu ............... 5.13M (327.4k, 91.8%)", "2. Belra ........... 168.7K (10.8k, 3.0%)"]
RECOUNT = ["Recount - Damage Done for Overall Data", "1. Qanyu 5229432 (200591.9, 94%)"]
CHECKS = [" <Flask or two Elixirs>: Belra, Dunna", "<Food>: Qanyu", "RBS::Missing: Belra"]
SPEECH = ["<3 you", "<AFK> back in 5", "... ok", "..ok then", "1. tank pulls 2. we nuke",
          "instance reset?", "go away lol", "server down?", "lol...", "kiss on the cheek",
          "bw is broken again", "dbm says pull in 5", "BW?", "heads up, combat starts in 5, buff up",
          "he respawns in 2:00 btw", "..go on", "..bot?"]


def test_details_and_recount_rows_are_meter():
    assert all(machine_kind(t) == "meter" for t in DETAILS + RECOUNT)


def test_a_details_header_in_activity_time_is_meter():
    assert machine_kind("Details!: Healing Done for Overall [2:05 AC]") == "meter"


def test_a_details_header_it_cannot_read_is_still_meter():
    assert machine_kind("Details!: Damage Done for Overall [1:02:03 EF]") == "meter"
    assert machine_kind("Details!: Healing Done for Overall") == "meter"


def test_buff_check_rows_are_check():
    assert all(machine_kind(t) == "check" for t in CHECKS)
    assert machine_kind(" <Power Word: Fortitude>: Belra") == "check"


def test_his_own_status_tag_is_never_a_check():
    assert machine_kind("<AFK>: back in 5") is None and machine_kind("<busy>: brb") is None


def test_dbm_and_gm_lines():
    assert machine_kind("{rt8} Combat starts in 5") == "dbm"
    assert machine_kind("respawn in 0:45") == "dbm"
    assert machine_kind(".instance unbind all") == "gm" and machine_kind(".gm on") == "gm"


@pytest.mark.parametrize("text", [
    "Combat starts 0:05", "Ignis trash respawn 12:30",  # a timer bar posted to raid chat
    "{skull} Spread out", "DBM: Pull in 5 sec", "[DBM] Pull in 5 sec", "<BigWigs> Pull in 5",
    "<DBM> Testmage has wiped on Gormok at 50% health.", "<Deadly Boss Mods> Testmage is busy fighting Gormok"])
def test_boss_mod_announce_shapes_are_dbm(text):
    assert machine_kind(text) == "dbm"


def test_typed_speech_is_never_machine():
    assert [machine_kind(t) for t in SPEECH] == [None] * len(SPEECH)


def test_numbered_re_reads_dot_leader_names():
    assert NUMBERED_RE.match(DETAILS[1]).group(2) == "Qanyu"
    m = NUMBERED_RE.match(DETAILS[2])
    assert (m.group("rank"), m.group("name")) == ("2", "Belra")


def test_every_machine_kind_is_an_addon_row_and_pastes_keep_their_kind():
    for text in DETAILS + RECOUNT + CHECKS + ["{rt8} Combat starts in 5", ".instance unbind all"]:
        assert is_addon_row(text), text
    assert not any(is_addon_row(t) for t in SPEECH)
    assert [paste_kind(t) for t in (DETAILS[1], CHECKS[0])] == ["meter", "check"]


def test_named_reads_dot_leader_rows():
    names = {101: "Qanyu", 102: "Belra"}
    assert named([row(i, t) for i, t in enumerate(DETAILS)], names) == [101, 102]


# -- Task 9: one structured paste ---------------------------------------------------------------
import sqlite3

from leeroy_mind.talk.pastes import (PASTE_JOKE_SHARE, PASTE_SECOND_P, meaning, parse_burst, recent_paste,
                                     summary)

N = {1: "Qanyu", 102: "Belra", 103: "Coros", 104: "Dunna", 105: "Eddo"}


def rows_of(texts, start=0, ts0=100.0):
    return [ChatLineRow(id=start + i, ts=ts0 + i * 0.3, channel="raid", from_guid=1, from_name="Qanyu",
                        to_guid=0, text=t, map=0, zone=0, session_id=1, thread_id=None, origin="human")
            for i, t in enumerate(texts)]


def test_parse_details_burst():
    p = parse_burst(rows_of(DETAILS))
    assert (p.addon, p.segment, p.duration_s, p.rows[1].rank, p.rows[1].name, p.rows[1].share) == (
        "Details", "Trash Cleanup", 16, 2, "Belra", 3.0)
    assert (p.kind, p.metric) == ("meter", "damage")


def test_parse_recount_and_check_bursts():
    assert (parse_burst(rows_of(RECOUNT)).addon, parse_burst(rows_of(RECOUNT)).rows[0].share) == ("Recount", 94.0)
    assert parse_burst(rows_of(CHECKS)).checks[0] == ("Flask or two Elixirs", ("Belra", "Dunna"))
    p = parse_burst(rows_of(CHECKS))
    assert p.kind == "check" and [t for t, _ in p.checks] == ["Flask or two Elixirs", "Food", "Missing"]


def test_parse_check_rows_of_any_tag_and_a_flask_row():
    p = parse_burst(rows_of([" <Well Fed>: Dunna", " <Power Word: Fortitude>: Belra, Coros(BoS)",
                             "<Flask of the Frost Wyrm> Qanyu", " <Mana less than 80%>: 3"]))
    assert p.checks == (("Well Fed", ("Dunna",)), ("Power Word: Fortitude", ("Belra", "Coros")),
                        ("Flask of the Frost Wyrm", ("Qanyu",)))


def test_meaning_gives_her_own_rank():
    p = parse_burst(rows_of(DETAILS))
    text = meaning(p, guid=102, names=N, human=1, called="Rabbi")
    assert text == "Rabbi pasted Details damage for Trash Cleanup (0:16): he did 91.8%; you were 2nd at 3.0%."
    from leeroy_mind.perception.coverage import covered
    from leeroy_mind.perception.observed import Observed
    assert covered(Observed("meter_rank", ("2",), 0.0), text)


def test_meaning_not_on_the_meter():
    p = parse_burst(rows_of(DETAILS))
    assert meaning(p, guid=105, names=N, human=1, called="Rabbi").endswith("he did 91.8%; you aren't on it.")


def test_meaning_of_a_check_and_ordinals():
    p = parse_burst(rows_of(CHECKS))
    assert meaning(p, guid=102, names=N, human=1, called="Rabbi") == (
        "Rabbi pasted a buff check: you're listed under <Flask or two Elixirs>, <Missing>.")
    assert "you aren't on it" in meaning(p, guid=105, names=N, human=1, called="Rabbi")
    many = rows_of(["Details!: Damage Done for X [1:00 EF]"] + [f"{i}. P{i} 10 (1.0, 1.0%)" for i in (1, 11, 12, 13, 22)])
    assert [meaning(parse_burst(many), guid=g, names={g: f"P{i}"}, human=1, called="R").split("you were ")[1][:4]
            for g, i in ((2, 11), (3, 12), (4, 13), (5, 22))] == ["11th", "12th", "13th", "22nd"]


def test_summary():
    assert summary(parse_burst(rows_of(DETAILS + ["3. Coros 10 (1.0, 1.0%)"])), called="Rabbi") == (
        "(Rabbi pasted his damage meter: Details, Trash Cleanup, 0:16, 3 rows)")
    assert summary(parse_burst(rows_of(CHECKS)), called="Rabbi") == "(Rabbi pasted a buff check: 3 checks)"


def test_constants():
    assert (PASTE_SECOND_P, PASTE_JOKE_SHARE) == (0.35, 95.0)


def test_recent_paste_finds_his_newest_burst_inside_the_window(store):
    from leeroy_mind.protocol import Chat
    ids = []

    def say(text, ts, channel="raid", who=1):
        store.insert_chat_line(Chat(ts=0, channel=channel, from_guid=who, from_name="x", to_guid=0, text=text,
                                    map=0, zone=0), session_id=None, origin="human", ts=ts)
    say("Recount - Damage Done for Old", 10.0)
    say("1. Old 5 (1.0, 10%)", 10.2)
    for i, t in enumerate(DETAILS):
        say(t, 1000.0 + i * 0.3)
    say("nice", 1001.0)
    found = recent_paste(store.conn, human=1, now=1010.0)
    assert found is not None and found[0].segment == "Trash Cleanup" and len(found[0].rows) == 2
    assert found[1] == 1000.0 + 2 * 0.3
    assert recent_paste(store.conn, human=1, now=1500.0) is None
    assert recent_paste(store.conn, human=2, now=1010.0) is None


def test_a_share_only_meter_row_is_read_and_gives_her_rank():
    texts = ["Recount - Interrupts for Overall Data", "1. Belra 5 (25.0%)", "2. Qanyu 3 (15.0%)"]
    p = parse_burst(rows_of(texts))
    assert (p.kind, p.rows[0].name, p.rows[0].share, p.rows[0].per_s) == ("meter", "Belra", 25.0, "")
    assert named(rows_of(texts), N) == [102, 1]
    assert "you were 1st at 25.0%" in meaning(p, guid=102, names=N, human=1, called="Rabbi")
    p = parse_burst(rows_of(texts[1:]))
    assert p.kind == "meter" and meaning(p, guid=102, names=N, human=1, called="R").startswith(
        "R pasted his meter: he did 15.0%; you were 1st")


def test_the_kind_follows_the_rows_and_a_headless_meter_has_a_name():
    p = parse_burst(rows_of(["Recount - Damage Done for Overall Data", "1. Belra ??? (what)"]))
    assert p.kind == "meter" and "a buff check" not in meaning(p, guid=102, names=N, human=1, called="R")
    p = parse_burst(rows_of(["Details!: Damage Done for X [0:16 EF]"]))
    assert p.kind == "meter"
    p = parse_burst(rows_of(["1. Qanyu 5 (60.0%)"]))
    assert meaning(p, guid=105, names=N, human=1, called="Rabbi") == (
        "Rabbi pasted his meter: he did 60.0%; you aren't on it.")


def test_header_forms():
    p = parse_burst(rows_of(["Details!: Damage Done for Whole Raid [1:02:03 EF]", "1. Qanyu 5 (3.0k, 50.0%)"]))
    assert p.duration_s == 3723 and "(1:02:03)" in meaning(p, guid=102, names=N, human=1, called="R")
    assert "1:02:03" in summary(p, called="R")
    p = parse_burst(rows_of(["Skada: Damage for Patchwerk, 21:05:13 - 21:08:12:", "1. Qanyu 5 (3.0k, 50.0%)"]))
    assert (p.addon, p.metric, p.segment, p.duration_s) == ("Skada", "damage", "Patchwerk", None)
    p = parse_burst(rows_of(["Skada: Damage for Current:", "1. Qanyu 5 (3.0k, 50.0%)"]))
    assert p.segment == "Current"


def test_summary_is_singular_for_one():
    one = parse_burst(rows_of(["Details!: Damage Done for X [0:16 EF]", "1. Qanyu 5 (3.0k, 50.0%)"]))
    assert summary(one, called="R").endswith(", 1 row)")
    assert summary(parse_burst(rows_of([" <Food>: Qanyu"])), called="R") == "(R pasted a buff check: 1 check)"


def test_recent_paste_stops_at_a_head_and_at_a_channel_change(store):
    from leeroy_mind.protocol import Chat

    def say(text, ts, channel="raid"):
        store.insert_chat_line(Chat(ts=0, channel=channel, from_guid=1, from_name="x", to_guid=0, text=text,
                                    map=0, zone=0), session_id=None, origin="human", ts=ts)
    say(DETAILS[0], 3000.0)
    say(DETAILS[1], 3000.3)
    say("Recount - Healing Done for Z", 3010.0, channel="guild")
    say("1. Belra 5 (1.0, 50%)", 3010.3, channel="guild")
    p = recent_paste(store.conn, human=1, now=3020.0)[0]
    assert (p.addon, p.metric, [r.name for r in p.rows]) == ("Recount", "healing", ["Belra"])
    say(DETAILS[0], 4000.0)
    say("1. Qanyu 5 (1.0, 50%)", 4000.3)
    say("Details!: Healing Done for Q [0:16 EF]", 4010.0)
    say("1. Belra 5 (1.0, 50%)", 4010.3)
    p = recent_paste(store.conn, human=1, now=4020.0)[0]
    assert (p.metric, [r.name for r in p.rows]) == ("healing", ["Belra"])


def test_recent_paste_reads_no_private_or_restricted_line(store):
    """The episode block gives his paste to his group (talk/episodes.py): a paste he whispered,
    sent in a Discord DM, group DM or channel, or posted in officer chat is never one."""
    from leeroy_mind.protocol import Chat

    def say(text, ts, channel):
        store.insert_chat_line(Chat(ts=0, channel=channel, from_guid=1, from_name="x", to_guid=0, text=text,
                                    map=0, zone=0), session_id=None, origin="human", ts=ts)
    for i, channel in enumerate(("whisper", "dm:101", "gdm:7", "discord:123", "officer")):
        say(DETAILS[0], 6000.0 + i * 10, channel)
        say(DETAILS[1], 6000.3 + i * 10, channel)
    assert recent_paste(store.conn, human=1, now=6060.0) is None
    for i, channel in enumerate(("party", "raid", "raid_warning", "guild", "say", "yell")):
        say(DETAILS[0], 7000.0 + i * 100, channel)
        say(DETAILS[1], 7000.3 + i * 100, channel)
        assert recent_paste(store.conn, human=1, now=7010.0 + i * 100)[1] == 7000.3 + i * 100, channel


def test_a_meter_nothing_parses_is_still_a_meter():
    text = "1. Zan 12.5k (900.1"
    assert machine_kind(text) == "meter"
    p = parse_burst(rows_of([text]))
    assert p.kind == "meter" and p.rows == () and p.checks == ()
    said = meaning(p, guid=102, names=N, human=1, called="Rabbi")
    assert said == "Rabbi pasted his meter: you aren't on it." and "buff check" not in said
    assert summary(p, called="Rabbi") == "(Rabbi pasted his meter: 0 rows)"


def test_headless_rows_in_two_channels_do_not_merge(store):
    from leeroy_mind.protocol import Chat

    def say(text, ts, channel):
        store.insert_chat_line(Chat(ts=0, channel=channel, from_guid=1, from_name="x", to_guid=0, text=text,
                                    map=0, zone=0), session_id=None, origin="human", ts=ts)
    say("1. Qanyu 5 (1.0, 50%)", 5000.0, "raid")
    say("2. Coros 4 (1.0, 40%)", 5000.3, "raid")
    say("1. Belra 5 (1.0, 50%)", 5010.0, "guild")
    say("2. Dunna 4 (1.0, 40%)", 5010.3, "guild")
    p = recent_paste(store.conn, human=1, now=5020.0)[0]
    assert [r.name for r in p.rows] == ["Belra", "Dunna"]


def test_what_pasted_agrees_with_the_meaning():
    from leeroy_mind.talk.pastes import what_pasted
    headless = parse_burst(rows_of(["1. Qanyu 5 (3.0k, 50.0%)"]))
    assert what_pasted(headless) == "his meter"
    assert what_pasted(parse_burst(rows_of(DETAILS))) == "his damage meter"
    assert what_pasted(parse_burst(rows_of(CHECKS))) == "a buff check"
