"""The nightly speech tells panel (turing/speech_panel.py): one invented table per metric. TEST_CAST
101-105, his guid 1 and his name "Testmage"; no persona content, no line of his."""
import pytest

from conftest import seed_test_cast
from leeroy_mind.protocol import Chat
from leeroy_mind.turing.panel import Metric
from leeroy_mind.turing.speech_panel import NAMES, speech_panel

HUMAN = 1
DAY = 86400.0
T0 = 1_800_000_000.0
END = T0 + DAY
START = END - 14 * DAY


def chat(store, ts, channel, sender, text, *, to=0):
    origin = "human" if sender == HUMAN else "mind"
    return store.insert_chat_line(Chat(0, channel, sender, f"M{sender}", to, text, 0, 0),
                                  session_id=None, origin=origin, ts=ts)


def whisper(store, ts, member, text, *, his=False):
    return chat(store, ts, "whisper", HUMAN if his else member, text,
                to=member if his else HUMAN)


def discord(store, ts, channel, author, text):
    with store.transaction():
        return store.conn.execute(
            "INSERT INTO discord_message(channel, author, origin, text, ts) VALUES (?,?,?,?,?)",
            (channel, author, "human" if author == HUMAN else "mind", text, ts)).lastrowid


def dm(store, ts, member, text, *, his=False):
    return discord(store, ts, f"dm:{member}", HUMAN if his else member, text)


def utter(store, ts, guid, trigger, why, *, dropped=None):
    store.log_utterance(ts, guid, "raid", "reply_human", "a reply", [], dropped, None, why=why,
                        trigger_line=trigger)


def panel(store, *, start=START, end=END, circle=(101, 102)):
    return speech_panel(store.conn, human=HUMAN, start=start, end=end, his_names=("Testmage",),
                        circle=circle)


def test_every_metric_of_the_map_on_an_empty_window(store):
    m = panel(store)
    assert tuple(m) == NAMES
    assert set(NAMES) == {
        "game.replies_per_paste", "game.machine_rows_answered", "dm.ratio_median",
        "dm.shorter_share", "dm.p90_words", "private.absence_openers", "private.absence_present",
        "private.openers_per_play_hour", "private.opener_members_7d",
        "private.opener_circle_share", "private.capital_start", "private.end_period", "dm.comma",
        "private.apostrophes_per100", "private.star_fixes_per100", "dm.asides",
        "private.names_him", "private.epithets_7d", "dm.hedged", "dm.honestly",
        "cast.costume_density", "guild.disagree_per_agree", "discord.disagree_per_agree",
        "dm.latency_p50", "whisper.latency_p50", "flags.per100"}
    assert all(isinstance(v, Metric) and v.n == 0 for v in m.values())
    counts = {"game.machine_rows_answered", "private.absence_present",
              "private.opener_members_7d", "private.epithets_7d"}
    assert all(m[k].value == 0 for k in counts)
    assert all(m[k].value is None for k in set(NAMES) - counts)


def test_dm_ratio_shorter_share_and_p90(store):
    dm(store, T0, 101, "one two three four", his=True)
    dm(store, T0 + 30, 101, "a b c d e f g h")
    dm(store, T0 + 100, 102, "one two three four five", his=True)
    dm(store, T0 + 140, 102, "a b c d e f")
    dm(store, T0 + 150, 102, "g h i j")              # the same turn of hers
    dm(store, T0 + 200, 103, "one two three", his=True)
    dm(store, T0 + 260, 103, "a b c d e f")
    dm(store, T0 + 400, 105, "one two", his=True)
    dm(store, T0 + 410, 105, "three four", his=True)  # his turn of two lines
    dm(store, T0 + 450, 105, "a b c d e f g h")
    whisper(store, T0 + 300, 104, "hi", his=True)     # a whisper: not a DM
    whisper(store, T0 + 325, 104, "a b c d e f g h i j k l")
    m = panel(store)
    assert m["dm.ratio_median"] == Metric(2.0, 4) and m["dm.shorter_share"] == Metric(0.0, 4)
    assert m["dm.p90_words"].value == pytest.approx(9.4) and m["dm.p90_words"].n == 4
    assert m["dm.latency_p50"] == Metric(40.0, 4) and m["whisper.latency_p50"] == Metric(25.0, 1)


def test_a_shorter_reply_and_a_reply_outside_the_window(store):
    dm(store, T0, 101, "one two three four five six", his=True)
    dm(store, T0 + 20, 101, "ok sure")
    dm(store, START - 100, 102, "one two", his=True)
    dm(store, START - 50, 102, "a b c d e f g h")    # before the window
    m = panel(store)
    assert m["dm.ratio_median"].value == pytest.approx(2 / 6) and m["dm.shorter_share"] == Metric(1.0, 1)


def test_absence_counted_and_present_excuses_flagged(store):
    whisper(store, T0 - 3600, 101, "earlier line")
    whisper(store, T0, 101, "you there", his=True)
    whisper(store, T0 + 90, 101, "just saw this lol")       # her own line was an hour ago
    dm(store, T0 - 600, 102, "brb")
    dm(store, T0 - 300, 102, "hey", his=True)
    dm(store, T0, 102, "sorry just woke up")                # she wrote here 10 minutes ago
    dm(store, T0, 103, "hi", his=True)
    dm(store, T0 + 20, 103, "hey hi")
    whisper(store, T0, 104, "yo", his=True)
    whisper(store, T0 + 50, 104, "omg sorry was driving")
    m = panel(store)
    assert m["private.absence_openers"] == Metric(0.75, 4)
    assert m["private.absence_present"] == Metric(1, 3)


def test_openers_per_play_hour_uses_his_online_hours(store):
    with store.transaction():
        store.conn.executemany("INSERT INTO session(started, ended) VALUES (?, ?)",
                               [(START - 1800, START + 1800), (T0, T0 + 5400)])
    whisper(store, T0 + 100, 101, "hey you")                 # opener
    whisper(store, T0 + 200, 101, "hi", his=True)
    whisper(store, T0 + 300, 101, "how was it")
    whisper(store, T0 + 300 + 7200, 101, "back again")      # two hours of silence: an opener
    dm(store, T0 + 1000, 102, "morning")                    # opener
    dm(store, T0 + 2000, 103, "hello")                      # opener
    whisper(store, T0 + 3000, 104, "psst")                  # opener
    whisper(store, T0 + 4000, 105, "hey", his=True)         # his opener
    whisper(store, T0 + 4100, 105, "hey yourself")
    whisper(store, START - 3600, 103, "late night")
    whisper(store, START + 100, 103, "still up")            # an hour after her last line
    dm(store, END - 10 * DAY, 105, "long time")             # opener, before the last 7 days
    m = panel(store)
    assert m["private.openers_per_play_hour"].value == pytest.approx(3.0)
    assert m["private.openers_per_play_hour"].n == 6
    assert m["private.opener_members_7d"] == Metric(4, 5)
    assert m["private.opener_circle_share"] == Metric(0.5, 6)


def test_typography_rates(store):
    whisper(store, T0, 101, "Hello there")
    whisper(store, T0 + 1, 101, "ok sure.")
    dm(store, T0 + 2, 102, "yeah")
    dm(store, T0 + 3, 102, "I'm here...")
    whisper(store, T0 + 4, 101, "Big Line.", his=True)
    m = panel(store)
    assert (m["private.capital_start"].value, m["private.end_period"].value) == (0.5, 0.25)
    assert m["private.capital_start"].n == 4


def test_commas_apostrophes_and_star_fixes(store):
    for i, text in enumerate(["I'm sure it's fine", "yes, ok", "*there", "sure, why not"]):
        dm(store, T0 + i, 101, text)
    whisper(store, T0 + 10, 102, "dont worry")
    whisper(store, T0 + 11, 102, "you're right, it's late")
    dm(store, T0 + 12, 101, "Sure, it's fine", his=True)
    m = panel(store)
    assert m["dm.comma"] == Metric(0.5, 4)
    assert m["private.apostrophes_per100"].value == pytest.approx(400 / 6)
    assert m["private.star_fixes_per100"].value == pytest.approx(100 / 6)
    assert m["private.apostrophes_per100"].n == 6


def test_asides_names_epithets_hedges(store):
    for i, text in enumerate(["[sighs] ok", "of course, my king", "Testmage, honestly yes", "sure"]):
        dm(store, T0 + i, 101, text)
    m = panel(store)
    assert (m["dm.asides"].value, m["private.names_him"].value, m["private.epithets_7d"].value,
            m["dm.hedged"].value, m["dm.honestly"].value) == (0.25, 0.25, 1, 0.25, 0.25)
    assert m["private.epithets_7d"].n == 4


def test_epithets_count_only_the_last_seven_days(store):
    whisper(store, END - 8 * DAY, 101, "yes my lord")
    whisper(store, END - 2 * DAY, 102, "as you wish, sire")
    whisper(store, END - 2 * DAY + 5, 102, "ok")
    assert panel(store)["private.epithets_7d"] == Metric(1, 2)


def guild_lines(store, member, texts, ts):
    for i, text in enumerate(texts):
        chat(store, ts + i, "guild", member, text)


def test_costume_density_top5_distinctive_words(store):
    own = ["espresso", "ferret", "zeppelin", "quokka", "marimba"]
    guild_lines(store, 101, [w for w in own for _ in range(3)] + ["lantern"] + ["ok yes"] * 14, T0)
    guild_lines(store, 102, ["lantern"] * 20 + ["ok yes"] * 10, T0 + 100)
    guild_lines(store, 103, ["telescope"] * 12 + ["ok yes"] * 18, T0 + 200)
    guild_lines(store, 104, ["telescope"] * 10, T0 + 300)   # under 30 lines: not measured
    m = panel(store)
    assert m["cast.costume_density"].value == pytest.approx(0.5)
    assert m["cast.costume_density"].n == 3


def test_costume_density_reads_the_last_fourteen_days_whatever_the_window(store):
    """Review fix round 1: a nightly window is about a day; S21 keeps the baseline's 14 days."""
    guild_lines(store, 101, ["espresso"] * 15 + ["ok yes"] * 15, END - 3 * DAY)  # before the night
    guild_lines(store, 102, ["telescope"] * 30, END - 15 * DAY)                  # too old
    guild_lines(store, 103, ["lantern"] * 20 + ["ok yes"] * 20, END - 2 * DAY)
    m = panel(store, start=END - DAY)
    assert m["cast.costume_density"] == Metric(pytest.approx(0.5), 2)  # 101 and 103, not 102
    assert m["dm.comma"].n == 0  # the other metrics keep the night's window


def test_a_prop_outranks_words_used_once(store):
    """Her prop is in 10 of her 40 lines and others use it too; five words she used once each and
    nobody else did must not push it out of her top five (log-odds over its standard error)."""
    once = ["albatross", "bobsleigh", "cuttlefish", "dirigible", "edelweiss"]
    guild_lines(store, 101, ["espresso"] * 10 + once + ["ok yes"] * 25, T0)
    guild_lines(store, 102, ["espresso"] * 5 + ["telescope"] * 10 + ["ok yes"] * 15, T0 + 100)
    guild_lines(store, 103, ["ok yes"] * 70, T0 + 200)
    m = panel(store)
    # the median member is 101: espresso and four of the once-words, 14 of her 40 lines (ranked by
    # the plain ratio, the five once-words would push espresso out: 5 of 40); 102 holds 15 of 30
    # and 103 nothing
    assert m["cast.costume_density"] == Metric(pytest.approx(14 / 40), 3)


def test_disagree_per_agree_member_to_member_only(store):
    t = T0
    chat(store, t, "guild", 101, "the boss is up")
    chat(store, t + 30, "guild", 102, "yeah lets go")      # agree
    chat(store, t + 60, "guild", 103, "nah wait for heals")  # disagree
    chat(store, t + 90, "guild", 104, "true")              # agree
    chat(store, t + 95, "guild", 104, "for sure")          # after her own line
    chat(store, t + 100, "guild", 101, "exactly")          # agree
    chat(store, t + 120, "guild", HUMAN, "go")
    chat(store, t + 130, "guild", 102, "yes sir")          # after his line
    chat(store, t + 600, "guild", 103, "nope")             # more than 3 minutes later
    for i, (who, text) in enumerate([(101, "anyone up"), (102, "nah"), (103, "eh no"),
                                     (104, "yeah")]):
        discord(store, t + i * 10, "general", who, text)
    dm(store, t, 105, "no", his=False)
    m = panel(store)
    assert m["guild.disagree_per_agree"].value == pytest.approx(1 / 3)
    assert m["guild.disagree_per_agree"].n == 4
    assert m["discord.disagree_per_agree"] == Metric(2.0, 3)


def test_replies_per_paste_and_machine_rows_answered(store):
    seed_test_cast(store)
    a1 = chat(store, T0, "raid", HUMAN, "Details!: Damage Done for Trash Cleanup [0:16 EF]")
    a2 = chat(store, T0 + 1, "raid", HUMAN, "1. Arkon ......... 5.13M (327.4k, 91.8%)")
    a3 = chat(store, T0 + 2, "raid", HUMAN, "2. Belra ......... 168.7K (10.8k, 3.0%)")
    for i in range(5):
        utter(store, T0 + 10 + i, 101 + i, a2, "reply:named")
        utter(store, T0 + 20 + i, 101 + i, a3, "reply:named")
    utter(store, T0 + 30, 103, a1, "reply:paste")
    utter(store, T0 + 31, 104, a2, "reply:named", dropped="guards")  # planned, never said
    utter(store, T0 + 32, 105, a2, "reply:named", dropped="guards")
    b1 = chat(store, T0 + 600, "raid", HUMAN, "Recount - Damage Done for Overall Data")
    chat(store, T0 + 601, "raid", HUMAN, "1. Arkon 5229432 (200591.9, 94%)")
    utter(store, T0 + 610, 102, b1, "reply:paste")
    c1 = chat(store, T0 + 1200, "raid", HUMAN, "<Flask or two Elixirs>: Belra, Dunna")
    for i in range(12):
        utter(store, T0 + 1210 + i, 101 + i % 5, c1, "reply:named")
    dbm = chat(store, T0 + 2000, "raid", HUMAN, "{rt8} Combat starts in 5")
    utter(store, T0 + 2005, 101, dbm, "reply:reason_pool")
    chat(store, T0 + 2100, "raid", HUMAN, ".instance unbind all")
    typed = chat(store, T0 + 2200, "raid", HUMAN, "go go go")
    utter(store, T0 + 2205, 102, typed, "reply:named")
    m = panel(store)
    assert m["game.replies_per_paste"] == Metric(11, 3)
    assert m["game.machine_rows_answered"] == Metric(25, 28)


def test_paste_bursts_follow_the_engine(store):
    rows = [chat(store, T0, "raid", HUMAN, "1. Arkon ......... 5.13M (327.4k, 91.8%)"),
            chat(store, T0 + 30, "raid", HUMAN, "2. Belra ......... 168.7K (10.8k, 3.0%)"),
            chat(store, T0 + 59.9, "raid", HUMAN, "3. Coros ......... 99.1K (5.0k, 2.0%)"),
            chat(store, T0 + 60, "raid", HUMAN, "4. Dunna ......... 98.0K (4.9k, 1.9%)"),
            chat(store, T0 + 10, "raid", HUMAN, "<Food>: Coros"),
            chat(store, T0 + 5, "party", HUMAN, "1. Ebbo ......... 1.0M (50.0k, 90%)")]
    for row, n in zip([rows[0], rows[1], rows[2], rows[3], rows[5]], [1, 1, 1, 1, 2]):
        for i in range(n):
            utter(store, T0 + 100 + i, 101 + i, row, "reply:named")
    utter(store, END + 2 * DAY, 105, rows[3], "reply:named")  # long after the window: not read
    m = panel(store)
    # bursts: raid meter rows 1-3 (3 replies), raid row 4 (1), the food check (0), party (2)
    assert m["game.replies_per_paste"] == Metric(1.5, 4)


def test_flags_per_hundred_member_lines(store):
    lines = [whisper(store, T0 + i, 101 + i % 5, "hello there") for i in range(40)]
    whisper(store, T0 + 50, 101, "hi", his=True)
    with store.transaction():
        store.conn.executemany(
            "INSERT INTO owner_flag(ts, ref, guid, family, source) VALUES (?,?,?,?,?)",
            [(T0 + 60, f"c:{lines[0]}", 101, "private", "game"),
             (T0 + 61, f"c:{lines[1]}", 102, "private", "game"),
             (START - 10, f"c:{lines[2]}", 103, "private", "game")])
    assert panel(store)["flags.per100"] == Metric(5.0, 40)


def test_no_owner_flag_table_reads_none(store):
    whisper(store, T0, 101, "hello there")
    with store.transaction():
        store.conn.execute("DROP TABLE owner_flag")
    assert panel(store)["flags.per100"] == Metric(None, 1)
