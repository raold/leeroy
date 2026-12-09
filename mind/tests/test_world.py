from conftest import HUMAN, OFFICERS, mem
from leeroy_mind.protocol import (AfkEvent, Cast, Chat, Death, Group, Hello, Login, Logout,
                                  Resurrect, Zone)
from leeroy_mind.storage.rows import ChatLineRow
from leeroy_mind.talk.world import OFFLINE_ACK_S, WorldView, looks_like_bot_command

def row(channel, from_guid, text="hi", to_guid=0, zone=10, i=1, ts=0.0):
    return ChatLineRow(id=i, ts=ts, channel=channel, from_guid=from_guid, from_name="x",
                       to_guid=to_guid, text=text, map=0, zone=zone, session_id=None,
                       thread_id=None, origin="game")


def make_world(members=None):
    w = WorldView(is_officer=lambda g: g in OFFICERS)
    w.apply(Hello(ts=0, server="s", version="1", guild_id=1, human_guid=HUMAN), 0.0)
    members = members or [mem(101), mem(102), mem(103), mem(104),
                          mem(105, online=False)]
    w.apply(Cast(ts=0, members=tuple(members)), 0.0)
    return w


def test_bot_command_detection():
    for t in ("follow", "dc on", "co +wait for attack", "attack my target", "summon Arkon",
              "stay", "do pull", "Follow.", "nc +dps", "wait", "follow me to bank"):
        assert looks_like_bot_command(t), t
    for t in ("follow me to the bank guys, drinks are on me", "evening all",
              "who's up for ICC", "do you think we can pull it tonight", "", "   ",
              "do you need heals", "do u need heals", "do we have a tank", "ready?",
              "wait what", "follow me to the bank", "stay on the boss?"):
        assert not looks_like_bot_command(t), t


def test_audience_per_channel():
    w = make_world()
    w.apply(Group(ts=0, leader_guid=HUMAN, raid=False, members=(HUMAN, 101, 103)), 0.0)
    assert w.audience("guild", from_guid=101, to_guid=0, zone=10) == {101, 102, 103, 104}
    assert w.audience("officer", from_guid=102, to_guid=0, zone=10) == {102, 104}
    assert w.audience("whisper", from_guid=HUMAN, to_guid=103, zone=10) == {103}
    assert w.audience("whisper", from_guid=101, to_guid=103, zone=10) == {101, 103}
    assert w.audience("party", from_guid=101, to_guid=0, zone=10) == {101, 103}
    assert w.audience("say", from_guid=HUMAN, to_guid=0, zone=10) == {101, 103}
    assert w.audience("say", from_guid=HUMAN, to_guid=0, zone=99) == frozenset()
    assert w.audience("emote", from_guid=101, to_guid=0, zone=10) == frozenset()
    for ch in ("guild", "officer", "party", "say", "whisper"):
        assert HUMAN not in w.audience(ch, from_guid=HUMAN, to_guid=101, zone=10)


def test_visible_to_respects_audience_at_the_time():
    w = make_world()
    off = w.add_line(row("officer", 102, "keep it quiet", i=1), 1.0)
    whisper = w.add_line(row("whisper", 101, "psst", to_guid=103, i=2), 2.0)
    guild = w.add_line(row("guild", 101, "evening", i=3), 3.0)
    assert w.visible_to(off, 104) and not w.visible_to(off, 103)
    assert w.visible_to(whisper, 103) and w.visible_to(whisper, 101)
    assert not w.visible_to(whisper, 102)
    w.apply(Login(ts=0, guid=105, human=False), 4.0)  # arrives late: sees nothing earlier
    assert not w.visible_to(guild, 105)
    assert [r.text for r in w.recent_visible(103)] == ["psst", "evening"]
    assert [r.text for r in w.recent_visible(103, channel="guild")] == ["evening"]
    assert [r.text for r in w.recent_visible(104, n=1)] == ["evening"]
    assert w.last_spoke[101] == 3.0


def test_the_window_skips_what_keep_refuses_and_still_fills_up():
    w = make_world()
    for i, (ch, frm, to) in enumerate([("guild", 101, 0), ("whisper", HUMAN, 103),
                                       ("guild", 102, 0), ("whisper", 103, 101),
                                       ("guild", 104, 0)], 1):
        w.add_line(row(ch, frm, f"l{i}", to_guid=to, i=i), float(i))
    assert [r.text for r in w.recent_visible(103, n=2)] == ["l4", "l5"]
    public = [r.text for r in w.recent_visible(103, n=2, keep=lambda r: r.channel != "whisper")]
    assert public == ["l3", "l5"]


def test_cast_logout_zone_and_idle():
    w = make_world()
    assert w.online == {101, 102, 103, 104} and w.human_online
    w.apply(Logout(ts=0, guid=103, human=False), 5.0)
    assert 103 not in w.online and not w.members[103].online
    w.apply(Zone(ts=0, guid=101, zone_id=77, zone_name="Somewhere"), 5.0)
    assert w.members[101].zone == 77
    w.apply(Cast(ts=0, members=(mem(105),)), 6.0)  # a push replaces
    assert set(w.members) == {105} and w.online == {105}
    w.apply(Chat(ts=0, channel="guild", from_guid=HUMAN, from_name="h", to_guid=0, text="yo",
                 map=0, zone=10), 1000.0)
    assert not w.human_idle(1000.0 + 599)
    assert w.human_idle(1000.0 + 601)
    assert w.human_idle(1000.0 + 301, idle_s=300)


def test_zone_with_map_updates_the_continent():
    w = make_world()
    w.apply(Zone(1, 101, 1637, "Orgrimmar", map=1), 0.0)
    assert w.place_of(101) == (1637, 1, True)
    assert w.members[101].map == 1


def test_a_zone_without_its_map_leaves_the_map_stale_until_one_is_seen():
    """place_of says whether her map was seen at least as late as her zone: a zone event from an
    older native carries no map, so the cast's continent no longer goes with the zone. Order
    decides, not the clock: one second holds many events."""
    w = make_world()
    assert w.place_of(101) == (10, 0, True)  # the cast's own observation
    w.apply(Zone(1, 101, 1637, "Orgrimmar"), 1.0)
    assert w.place_of(101) == (1637, 0, False)
    w.apply(Death(2, 101, 1, 0), 1.0)
    assert w.place_of(101) == (1637, 1, True)
    w.apply(Zone(3, 101, 14, "Durotar"), 1.0)
    assert w.place_of(101) == (14, 1, False)
    w.apply(Chat(ts=0, channel="discord:general", from_guid=101, from_name="x", to_guid=0,
                 text="hi", map=0, zone=0), 2.0)
    assert w.place_of(101) == (14, 1, False)  # a Discord line says nothing of where she is
    w.apply(Chat(ts=0, channel="guild", from_guid=101, from_name="x", to_guid=0, text="hi",
                 map=1, zone=14), 2.0)
    assert w.place_of(101) == (14, 1, True)
    w.apply(Zone(4, 101, 1637, "Orgrimmar"), 3.0)
    w.apply(Cast(ts=0, members=(mem(101, zone=12),)), 3.0)  # a push carries both
    assert w.place_of(101) == (12, 0, True)
    assert w.place_of(999) == (0, -1, False)  # nobody the world knows


def test_afk_events():
    w = make_world()
    w.apply(Zone(ts=0, guid=HUMAN, zone_id=10, zone_name="z"), 100.0)
    assert not w.human_idle(101.0)
    w.apply(AfkEvent(ts=0, guid=HUMAN, on=True), 102.0)
    assert w.human_afk and w.human_idle(102.0)
    w.apply(AfkEvent(ts=0, guid=HUMAN, on=False), 103.0)
    assert not w.human_afk and not w.human_idle(103.0)
    w.apply(AfkEvent(ts=0, guid=101, on=True), 104.0)
    assert w.afk == {101}
    w.apply(AfkEvent(ts=0, guid=101, on=False), 105.0)
    assert w.afk == set()


def test_group_empty_event_clears_group():
    w = make_world()
    w.apply(Group(ts=0, leader_guid=HUMAN, raid=True, members=(HUMAN, 101)), 0.0)
    assert w.group is not None and w.in_group(101) and not w.in_group(103)
    w.apply(Group(ts=0, leader_guid=0, raid=False, members=()), 1.0)
    assert w.group is None and not w.in_group(101)


def test_hello_keeps_last_nonzero_human_guid():
    w = make_world()
    w.apply(Hello(ts=0, server="s", version="1", guild_id=1, human_guid=0), 1.0)
    assert w.human_guid == HUMAN


def test_production_startup_order_attributes_events_to_the_human():
    """The mind starts first: hello carries guid 0, the human is not in the cast."""
    w = WorldView(is_officer=lambda g: g in OFFICERS)
    w.apply(Hello(ts=0, server="s", version="1", guild_id=1, human_guid=0), 0.0)
    w.apply(Cast(ts=0, members=(mem(101), mem(102))), 0.0)
    assert not w.human_online and w.human_idle(5000.0)
    w.apply(Login(ts=0, guid=HUMAN, human=True), 5000.0)
    assert w.human_guid == HUMAN and w.human_online and not w.human_idle(5001.0)
    w.apply(AfkEvent(ts=0, guid=HUMAN, on=True), 5002.0)
    assert w.human_afk and w.afk == set()
    w.apply(AfkEvent(ts=0, guid=HUMAN, on=False), 5003.0)
    w.apply(Zone(ts=0, guid=HUMAN, zone_id=44, zone_name="z"), 5100.0)
    assert w.human_zone == 44 and w.human_last_active == 5100.0
    w.apply(Chat(ts=0, channel="guild", from_guid=HUMAN, from_name="h", to_guid=0, text="yo",
                 map=0, zone=45), 5200.0)
    assert w.human_last_active == 5200.0 and w.human_zone == 45
    w.apply(Logout(ts=0, guid=HUMAN, human=True), 5300.0)
    assert not w.human_online


def test_a_new_hello_clears_every_afk_flag():
    """Correctness I2 (ruling): after a worldserver restart (ac-server.sh stop is a hard kill,
    so no logout arrives) the bridge republishes only the players who ARE afk. The mind's old
    flags would leave him idle all evening: a hello forgets them all."""
    w = make_world()
    w.apply(AfkEvent(ts=0, guid=HUMAN, on=True), 1.0)
    w.apply(AfkEvent(ts=0, guid=101, on=True), 1.0)
    assert w.human_afk and w.afk == {101}  # positive control
    w.apply(Hello(ts=0, server="s", version="1", guild_id=1, human_guid=0), 2.0)
    w.apply(Cast(ts=0, members=(mem(101), mem(102), mem(103), mem(104))), 2.0)
    w.apply(Login(ts=0, guid=HUMAN, human=True), 3.0)
    assert not w.human_afk and not w.human_idle(3.5) and w.afk == set()
    w.apply(AfkEvent(ts=0, guid=101, on=True), 4.0)  # the bridge's poll re-sends a real one
    w.apply(AfkEvent(ts=0, guid=HUMAN, on=True), 4.0)
    assert w.afk == {101} and w.human_afk
    w.apply(Hello(ts=0, server="s", version="1", guild_id=1, human_guid=HUMAN), 5.0)
    assert w.afk == set() and not w.human_afk  # a hello with him online, too


def test_restart_hello_with_guid_marks_the_human_online():
    w = WorldView(is_officer=lambda g: False)
    w.apply(Hello(ts=0, server="s", version="1", guild_id=1, human_guid=HUMAN), 700.0)
    w.apply(Cast(ts=0, members=(mem(101),)), 700.0)
    assert w.human_online and not w.human_idle(701.0)
    assert w.cast_guids() == {101}


def test_an_offline_ack_takes_her_out_until_she_shows_up_again():
    """Correctness M3, liveops M4: one "offline" ack (a bot between maps on a far teleport)
    took her out of `online` until the next cast or reconnect, and pinned bots never log out,
    so the cast would fall silent one by one. Any event of hers brings her back, and the mark
    runs out after OFFLINE_ACK_S."""
    w = make_world()
    w.mark_offline(101, 1000.0)
    assert 101 not in w.online
    w.apply(Zone(ts=0, guid=101, zone_id=12, zone_name="Dalaran"), 1001.0)
    assert 101 in w.online and w.members[101].zone == 12
    for ev in (Death(ts=0, guid=101, map=631, killer_entry=0), Resurrect(ts=0, guid=101),
               AfkEvent(ts=0, guid=101, on=False), Chat(ts=0, channel="guild", from_guid=101,
                                                       from_name="x", to_guid=0, text="back",
                                                       map=0, zone=12)):
        w.mark_offline(101, 1100.0)
        w.apply(ev, 1101.0)
        assert 101 in w.online, ev
    w.mark_offline(101, 1200.0)
    w.refresh(1200.0 + OFFLINE_ACK_S - 1)
    assert 101 not in w.online
    w.refresh(1200.0 + OFFLINE_ACK_S)
    assert 101 in w.online
    w.mark_offline(102, 1300.0)  # a real logout is never undone
    w.apply(Logout(ts=0, guid=102, human=False), 1301.0)
    w.refresh(2000.0)
    assert 102 not in w.online
    w.mark_offline(103, 1300.0)
    w.apply(AfkEvent(ts=0, guid=HUMAN, on=True), 1301.0)  # his events are not hers
    assert 103 not in w.online


def out_tail(rows, n):
    return [r.text for r in rows[-n:]]


def test_recent_visible_collapses_his_paste_rows():
    w = make_world()
    w.human_called = "Rabbi"
    texts = ["Details!: Damage Done for Trash Cleanup [0:16 EF]", "1. Qanyu ..... 5.13M (327.4k, 91.8%)",
             "2. Belra ..... 168.7K (10.8k, 3.0%)"]
    w.add_line(row("guild", 101, "morning", i=1, ts=1.0), 1.0)
    for i, t in enumerate(texts, 2):
        w.add_line(row("guild", HUMAN, t, i=i, ts=2.0 + i), 2.0 + i)
    w.add_line(row("guild", 101, "nice", i=9, ts=9.0), 9.0)
    w.add_line(row("guild", HUMAN, "<Food>: Belra", i=10, ts=10.0), 10.0)
    w.add_line(row("guild", HUMAN, "good run tonight", i=11, ts=11.0), 11.0)
    w.add_line(row("guild", HUMAN, "{rt8} Combat starts in 5", i=12, ts=12.0), 12.0)
    w.add_line(row("guild", 101, "1. Belra ..... 168.7K (10.8k, 3.0%)", i=13, ts=13.0), 13.0)
    out = w.recent_visible(101)
    assert [r.text for r in out] == [
        "morning", "(Rabbi pasted his damage meter: Details, Trash Cleanup, 0:16, 2 rows)", "nice",
        "(Rabbi pasted a buff check: 1 check)", "good run tonight", "{rt8} Combat starts in 5",
        "1. Belra ..... 168.7K (10.8k, 3.0%)"]  # his typed and DBM lines, and a member's rows, stay
    assert [r.text for r in w.recent_visible(101, 3)] == out_tail(out, 3)
    assert [r.text for r in w.recent_visible(101, channel="guild", keep=lambda r: r.from_guid == 101)] == [
        "morning", "nice", "1. Belra ..... 168.7K (10.8k, 3.0%)"]


def paste_world():
    w = make_world()
    w.human_called = "Rabbi"
    return w


def put(w, text, ts, i, channel="guild", to_guid=0):
    w.add_line(row(channel, HUMAN, text, i=i, ts=ts, to_guid=to_guid), ts)


def test_two_meters_with_their_own_heads_stay_two_summaries_with_their_own_time():
    w = paste_world()
    put(w, "Details!: Damage Done for Boss One [0:16 EF]", 100.0, 1)
    put(w, "1. Qanyu ..... 5.13M (327.4k, 91.8%)", 100.3, 2)
    put(w, "Details!: Healing Done for Boss Two [1:30 EF]", 299.0, 3)
    put(w, "1. Belra ..... 1.13M (27.4k, 61.8%)", 299.3, 4)
    out = w.recent_visible(101)
    assert [(r.text, r.ts) for r in out] == [
        ("(Rabbi pasted his damage meter: Details, Boss One, 0:16, 1 row)", 100.3),
        ("(Rabbi pasted his healing meter: Details, Boss Two, 1:30, 1 row)", 299.3)]


def test_a_new_head_splits_even_seconds_apart():
    w = paste_world()
    for i, (t, ts) in enumerate([("Details!: Damage Done for A [0:16 EF]", 10.0), ("1. Qanyu 5 (3.0k, 50.0%)", 10.3),
                                 ("Details!: Healing Done for B [0:16 EF]", 11.0), ("1. Qanyu 5 (3.0k, 50.0%)", 11.3)]):
        put(w, t, ts, i + 1)
    assert len(w.recent_visible(101)) == 2


def test_pastes_in_two_channels_or_to_two_people_are_two_summaries():
    w = paste_world()
    put(w, "1. Qanyu 5 (3.0k, 50.0%)", 10.0, 1, channel="guild")
    put(w, "2. Belra 4 (2.0k, 40.0%)", 10.3, 2, channel="guild")
    put(w, "1. Coros 5 (3.0k, 50.0%)", 20.0, 3, channel="whisper", to_guid=101)
    assert [r.channel for r in w.recent_visible(101)] == ["guild", "whisper"]


def test_a_headless_burst_with_a_short_gap_is_one_summary_and_a_long_gap_splits():
    w = paste_world()
    put(w, "1. Qanyu 5 (3.0k, 50.0%)", 10.0, 1)
    put(w, "2. Belra 4 (2.0k, 40.0%)", 50.0, 2)  # 40 s later: still one burst
    assert [r.text for r in w.recent_visible(101)] == ["(Rabbi pasted his meter: 2 rows)"]
    put(w, "3. Coros 3 (1.0k, 30.0%)", 111.0, 3)  # 61 s after the last: its own
    assert len(w.recent_visible(101)) == 2


def test_a_change_of_recipient_splits_a_run():
    w = paste_world()
    put(w, "1. Qanyu 5 (3.0k, 50.0%)", 10.0, 1, to_guid=0)
    put(w, "2. Belra 4 (2.0k, 40.0%)", 10.3, 2, to_guid=7)
    assert len(w.recent_visible(101)) == 2


def test_a_change_of_channel_alone_or_of_kind_splits_a_run():
    w = paste_world()
    put(w, "1. Qanyu 5 (3.0k, 50.0%)", 10.0, 1, channel="guild")
    put(w, "2. Belra 4 (2.0k, 40.0%)", 10.3, 2, channel="officer")
    assert [r.channel for r in w.recent_visible(102)] == ["guild", "officer"]
    w = paste_world()
    put(w, "1. Qanyu 5 (3.0k, 50.0%)", 10.0, 1)
    put(w, " <Food>: Belra", 10.3, 2)
    assert [r.text for r in w.recent_visible(101)] == ["(Rabbi pasted his meter: 1 row)",
                                                        "(Rabbi pasted a buff check: 1 check)"]
