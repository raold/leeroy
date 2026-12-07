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
