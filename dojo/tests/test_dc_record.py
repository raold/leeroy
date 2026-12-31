"""What dungeon-clear's own record says of how far a run got (second look at #820, S2 and S3): a trace beside the
log's lines, and with them the proof that a run ended before its first boss. Every bar on a fight leaves such a run out,
the first boss's own too (rule E, and the owner's decision of 2026-12-30), at most one of set A's ten, and only when
both sources say so (PM, 2026-12-25) and every line of it can be read (PM, 2026-12-30)."""

import re
import tempfile
import unittest
from pathlib import Path

import dc_way
import test_brc_judge as brc_runs
import test_judge_traces as traces
import test_stonecore_judge as sc_runs
import test_tjs_judge as tjs_runs
import test_tott_judge as tott_runs
import test_vortex_pinnacle_judge as vp_runs
from leeroy_dojo.realm import brc, sets, stonecore, tjs, tott, vortex_pinnacle

OBJECTIVE = dc_way.OBJECTIVE
# What dungeon-clear says that a run does (DcStatusPublisher::BuildStatusPayload), but for a boss's fight.
STATES = ("off", "paused", "pulling", "fighting_trash", "door_blocked", "resting", "looting", "stalled",
          "clearing_room", "event", "recovering", "pursuing", "pathing", "moving", "idle")


def record(dungeon, killed, alive=(), **over):
    """The fields the judges read of a dc_testruns.jsonl record, as dungeon-clear writes them (schema 14): of a run that
    ended after this many of its steps, with these bosses left alive on the way."""
    return {"dungeon": dungeon, "result": "stalled_timeout", "bossesKilled": killed, "durationS": 1100, "level": 82,
            "stallAtEnd": "", "wipeOnBoss": False, "wipeOpponentEntry": 0, "deaths": [], "pulls": [], "pullsElided": 0,
            "bossTimeline": dc_way.kills(dungeon, alive, killed),
            "statusTimeline": [{"t": 3, "state": "pathing", "detail": "Plotting a route."}]} | over


def naming(entry, killed, dungeon, alive=()):
    """A record that names this mob, in each of the four places: as its last kill, too. The entry 0 is nobody's, so
    that kill is an objective."""
    boss = entry in dc_way.ENTRIES.values()
    death = {"t": 900, "name": "b", "opponent": "x", "opponentEntry": entry, "onBoss": boss}
    last = {"t": 900, **({"entry": entry, "name": "x", "via": "mask"} if entry else OBJECTIVE)}
    return tuple((field, record(dungeon, killed, alive, **over)) for field, over in (
        ("wipeOpponentEntry", {"wipeOpponentEntry": entry, "wipeOnBoss": boss}),
        ("deaths", {"deaths": [dc_way.DEATH, death if entry else dc_way.DEATH]}),
        ("pulls", {"pulls": [{"t": 9, "entry": 1}, {"t": 800, "entry": entry}]}),
        ("bossTimeline", {"bossTimeline": [*dc_way.kills(dungeon, alive, max(killed - 1, 0)), last]})))


def death(pull=0, boss="none", killer=39978, alive=4):
    """A Blackrock run's line of a member's death. Its defaults are a death to the trash before Rom'ogg."""
    return (f"dojo_brc_death instance=7 pull={pull} boss={boss} at_ms=-1 player=13 role=d killer={killer} blow=none "
            f"blow_dmg=0 overkill=0 taken5=none heal5=0 alive={alive}")


class ThroneTraceTest(unittest.TestCase):
    """C2 and C3 leave a run out that never got to the defense system or the fourth sentry."""
    # Ulthok, a sentry, Ghur'sha, Erunak; Ozumat and the adds that only he summons; and those before the first step.
    NAMES = {**dict.fromkeys((40765, 40925, 40788, 40825), ("C2",)),
             **dict.fromkeys((44566, 44658, 44715, 44648, 44752, 44841), ("C2", "C3")),
             **dict.fromkeys((40586, 40633, 44404, 39616, 40936, 0), ())}
    LATE = {name: (lost, why) for name, lost, why, _ in tott_runs.MechanicsTest.LATE}
    KILLED = {"C2": 4, "C3": 8}

    def got(self, name, rec, **over):
        lost, _ = self.LATE[name]
        return tott_runs.gates(tott_runs.mixed({**lost, "record": rec, **over}, 1))[name]

    def test_a_mob_that_the_record_names_says_how_far_the_run_got(self):
        for entry, bars in self.NAMES.items():
            for name, killed in self.KILLED.items():
                for field, rec in naming(entry, killed, "tott"):
                    with self.subTest(entry=entry, gate=name, field=field):
                        got = self.got(name, rec)
                        self.assertEqual(got.verdict, "no data" if name in bars else "pass", got.detail)
                        if name in bars:
                            self.assertIn(f"though dungeon-clear's record names {entry}", got.detail)

    def test_its_count_of_kills_and_objectives_says_so_too(self):
        """Three objectives and Naz'jar stand before the defense system, four more steps before the sentries' end.
        These records count, and name nobody."""
        for name, killed, want in (("C2", 4, "pass"), ("C2", 5, "no data"), ("C2", 10, "no data"), ("C3", 5, "pass"),
                                   ("C3", 8, "pass"), ("C3", 9, "no data")):
            with self.subTest(gate=name, killed=killed):
                rec = record("tott", killed, bossTimeline=[{"t": 60 * i, **OBJECTIVE} for i in range(killed)])
                got = self.got(name, rec)
                self.assertEqual(got.verdict, want, got.detail)
                if want == "no data":
                    self.assertIn(f"though dungeon-clear's record counts {killed} kills and objectives", got.detail)

    def test_a_record_that_cannot_be_read_names_nobody_and_leaves_nobody_out(self):
        for over in ({"pulls": None}, {"pulls": ["x", {"entry": "40765"}]},
                     {"bossTimeline": {"entry": 1}}, {"wipeOpponentEntry": "40765"}):
            with self.subTest(over=over):
                got = self.got("C2", record("tott", 4, **over))
                self.assertEqual(got.verdict, "no data", got.detail)
                self.assertIn("run 1 may not be left out: its record's", got.detail)

    def test_a_kill_that_only_the_record_names_is_a_lost_one(self):
        """Review of #857, M2, as in Blackrock Caverns: the bars over his kills have no data then."""
        for boss, lacks, killed, bars in (("ghursha", ("ghursha", "ozumat"), 7, ("G7",)),
                                          ("ozumat", ("ozumat",), 9, ("G7", "G12", "C4"))):
            for wipes in ((), (boss,)):
                lost = {**tott_runs.never(*lacks), "flat": (), "wipes": wipes}
                for field, rec in ((None, record("tott", killed)), *naming(tott.ENTRIES[boss], killed, "tott")):
                    got = tott_runs.gates(tott_runs.mixed({**lost, "record": rec}, 1))
                    for bar in bars:
                        with self.subTest(boss=boss, bar=bar, field=field, wipes=wipes):
                            # Named without a pull in the lines, he is no wipe that both tell of.
                            left_out = field is None or field != "bossTimeline" and wipes
                            self.assertEqual(got[bar].verdict, "pass" if left_out else "no data", got[bar].detail)
                            if field == "bossTimeline":
                                why = "1 unread" if bar == "C4" else f"run 1: {boss}'s encounter lines are lost"
                                self.assertIn(why, got[bar].detail)

    def test_it_never_hides_a_breach(self):
        lost, _ = self.LATE["C2"]
        runs = tott_runs.mixed({**lost, "record": record("tott", 4, wipeOpponentEntry=40765)}, 1)
        runs[-1] = tott_runs.run(mech={"ulthok_after_defense_ms": 60001})
        self.assertEqual(tott_runs.gates(runs)["C2"].verdict, "fail")


class BlackrockTraceTest(unittest.TestCase):
    # The bar that leaves out a run ended before the boss, and the first boss that the run lacks. The adds are Corla's
    # kneeling zealots and Karsh's Bound Flames.
    NAMES = {39679: "corla", 50284: "corla", 39698: "karsh", 50417: "karsh", 39700: "beauty", 39705: "obsidius"}
    # Rom'ogg, a trash mob, and those that can be fought without their boss: an evolved zealot, a shadow and a puppy.
    OTHERS = (39665, 39978, 39987, 40817, 40011)

    def test_a_mob_that_the_record_names_says_how_far_the_run_got(self):
        for entry, boss in self.NAMES.items():
            gate, before = traces.BlackrockTest.BEFORE[boss]
            early = brc_runs.ended(before)
            for named, want in ((entry, "no data"), *((other, "pass") for other in self.OTHERS)):
                for field, rec in naming(named, early["killed"], "brc"):
                    if field == "bossTimeline" and named != entry:
                        continue  # a kill that the lines lack
                    with self.subTest(entry=named, boss=boss, field=field):
                        got = brc_runs.gates(set_82=brc_runs.mixed({**early, "record": rec}, 1))[gate]
                        self.assertEqual(got.verdict, want, got.detail)

    def test_a_kill_in_its_timeline_is_a_kill_that_the_lines_lost(self):
        """The count agrees with the done lines, and the name doesn't."""
        rec = record("brc", 1, bossTimeline=[{"t": 900, "entry": 39679, "name": "x", "via": "mask"}])
        got = brc_runs.gates(set_82=brc_runs.mixed({**brc_runs.ended("corla"), "record": rec}, 1))["C9"]
        self.assertEqual(got.verdict, "no data", got.detail)

    def test_the_record_alone_shows_no_breach_of_the_wardens(self):
        """C3 reads the wardens at Obsidius's engage. A pull only planned leaves them at 0."""
        early = brc_runs.ended("obsidius")
        for _, rec in naming(39705, 4, "brc"):
            got = brc_runs.gates(set_82=brc_runs.mixed({**early, "record": rec}, 1))["C3"]
            self.assertEqual(got.verdict, "no data", got.detail)
            self.assertIn("run 1: dungeon-clear's record names Obsidius, its lines don't", got.detail)

    def test_the_reason_names_the_dead_wardens(self):
        """PM, 2026-12-25: so that a person sees them. A count above 0 is a line that tells of him, so it can fail."""
        for dead, want, why in ((0, "no data", "dungeon-clear's record names Obsidius, its lines don't"),
                                (5, "fail", "Obsidius's engage line is lost"),
                                (7, "no data", "Obsidius's engage line is lost")):
            with self.subTest(dead=dead):
                early = {**brc_runs.ended("obsidius", wardens_dead_at_engage=dead),
                         "record": record("brc", 4, wipeOpponentEntry=39705)}
                got = brc_runs.gates(set_82=brc_runs.mixed(early, 1))["C3"]
                self.assertEqual(got.verdict, want, got.detail)
                self.assertIn(f"run 1: {why} (wardens dead at his engage: {dead})", got.detail)


def damaged(log):
    """The log with one field of one line lost, emptied or an x, for each field of each kind of line but the mech
    line's, whose counts have their own tests. An empty list of items is one that the observer writes too, and `move`
    holds any word."""
    for name in sorted({line.split()[0] for line in log} - {x for x in (y.split()[0] for y in log) if "_mech" in x}):
        at = next(i for i, line in enumerate(log) if line.split()[0] == name)
        for key, value in re.findall(r" (\w+)=([\w.-]*)", log[at]):
            for spoilt in ("", *([f" {key}="] if value and key != "items" else []),
                           *([f" {key}=x"] if key != "move" else [])):
                line = re.sub(rf" {key}=[\w.-]*", spoilt, log[at], count=1)
                yield f"{name}, {key} -> {spoilt!r}", [*log[:at], line, *log[at + 1:]]


class VortexPinnacleTraceTest(unittest.TestCase):
    """PM, 2026-12-30 (review of #857, I3): a run is left out of a boss's bars there only if dungeon-clear's record says
    as well as the log that it ended before him, or fought him and never killed him."""
    BARS = {"ertan": ("C5", "C6", "C7"), "altairus": ("C5", "C6", "C7", "C8"), "asaad": ("C5", "C6", "C7")}

    def judged(self, boss, rec, **over):
        behind = vortex_pinnacle.BOSSES[vortex_pinnacle.BOSSES.index(boss):]
        got = vp_runs.judged(a=vp_runs.set_a({3: {"skip": behind, "record": rec, **over}}))
        return {bar: got[bar] for bar in self.BARS[boss]}

    def check(self, want, got):
        for bar, gate in got.items():
            with self.subTest(bar=bar):
                self.assertEqual(gate.verdict, want, gate.detail)

    def test_a_run_whose_record_names_him_or_one_behind_him_is_unread(self):
        for at, boss in enumerate(vortex_pinnacle.BOSSES):
            for other in vortex_pinnacle.BOSSES:
                for field, rec in naming(vortex_pinnacle.ENTRIES[other], at, "vortex-pinnacle"):
                    if field == "bossTimeline" and vortex_pinnacle.BOSSES.index(other) < at:
                        continue  # a kill that the lines have too
                    with self.subTest(boss=boss, named=other, field=field):
                        got = self.judged(boss, rec)
                        early = vortex_pinnacle.BOSSES.index(other) < at
                        self.check("pass" if early else "no data", got)
                        if not early:
                            self.assertIn(f"dungeon-clear's record names {other}", got["C5"].detail)
            self.check("pass", self.judged(boss, record("vortex-pinnacle", at)))

    def test_the_first_boss_needs_nine_others_that_show_him(self):
        """As in the Throne and Blackrock (second review of #857, N2): no bar of his passes on eight kills."""
        early = {"skip": vortex_pinnacle.BOSSES, "record": record("vortex-pinnacle", 0)}
        lost = {"log": [x for x in vp_runs.run_lines() if "boss=ertan" not in x]}
        for name, others in (("one", {}), ("two", {5: early}), ("one that lost his lines", {5: lost})):
            got = vp_runs.judged(a=vp_runs.set_a({3: early, **others}))
            for bar in ("G4", "G5", "G6", "G7", "C5", "C6", "C7"):
                with self.subTest(beside=name, bar=bar):
                    self.assertEqual(got[bar].verdict, "no data" if others else "pass", got[bar].detail)

    def test_a_wipe_that_both_tell_of_is_no_lost_kill(self):
        for at, boss in enumerate(vortex_pinnacle.BOSSES):
            for field, rec in naming(vortex_pinnacle.ENTRIES[boss], at, "vortex-pinnacle"):
                with self.subTest(boss=boss, field=field):
                    self.check("no data" if field == "bossTimeline" else "pass",
                               self.judged(boss, rec, wipes=(boss,)))

    def test_a_line_that_names_a_later_boss_says_that_it_went_on(self):
        over = {"at": {"end": ["dojo_vp_loot boss=asaad items=55850 credit=5"]}}
        got = self.judged("altairus", record("vortex-pinnacle", 1), **over)["C8"]
        self.assertEqual(got.verdict, "no data", got.detail)
        self.assertIn("altairus has no kill, but the run got to asaad", got.detail)

    def test_a_record_that_cannot_be_read_says_nothing_of_the_kind(self):
        rec = record("vortex-pinnacle", 1)
        for over in ({"deaths": 1}, {"deaths": ["x"]}, {"pulls": None}, {"pulls": [{"t": 1}]}, {"bossTimeline": 3},
                     {"wipeOpponentEntry": "0"}, {"bossesKilled": None}, {"durationS": None}, {"result": None},
                     {"result": "success"}, {"result": ""}, {"pullsElided": 3}, {"pullsElided": None}):
            with self.subTest(over=over):
                self.check("no data", self.judged("altairus", rec | over))

    def test_it_never_hides_a_breach(self):
        for field, rec in naming(vortex_pinnacle.ENTRIES["ertan"], 0, "vortex-pinnacle"):
            got = vp_runs.judged(a=vp_runs.set_a({3: {"skip": vortex_pinnacle.BOSSES, "record": rec},
                                                  5: {"mech": {"summons_alive_5s_ertan": 1}}}))
            self.assertEqual(got["C5"].verdict, "fail", field)


class EveryBossTest(unittest.TestCase):
    """PM, 2026-12-30 (second review of #857, N3): in every dungeon a run is left out of a boss's bars only if its lines
    and dungeon-clear's record both say that it ended before his kill. A record that names his, or one behind him, that
    names him without a pull in the lines, that is a success, or that is missing or can't be read makes it unread."""
    # The judge, its lines' tag, a run and set A with their verdicts; then for each boss what a run finishes before him,
    # the arguments of one that ended there, and the bars that leave it out. The first boss has a rule of his own
    # (EarlyCase), but where his bars leave a run out by the done mask.
    BOTH = ("G4", "G5", "G6", "G7")
    DUNGEONS = {
        "tott": (tott, "tott", tott_runs.run, lambda: tott_runs.mixed({}, 0), tott_runs.gates, {
            "ulthok": (5, {"flat": (), **tott_runs.never(*tott.BOSSES[1:])}, (*BOTH, "C2")),
            "ghursha": (7, {"flat": (), **tott_runs.never(*tott.BOSSES[2:])}, (*BOTH, "C3", "C5")),
            "ozumat": (9, {"flat": (), **tott_runs.never("ozumat")}, ("G4", "G5", "G7", "G12", "C3", "C4"))}),
        "brc": (brc, "brc", brc_runs.run, lambda: brc_runs.mixed({}, 0), brc_runs.gates, {
            "corla": (1, brc_runs.ended("corla"), (*BOTH, "C4", "C5", "C9")),
            "karsh": (2, brc_runs.ended("karsh"), (*BOTH, "C5")),
            "beauty": (3, brc_runs.ended("beauty"), ("G4", "G5", "G6")),
            "obsidius": (4, brc_runs.ended("obsidius"), (*BOTH, "C3"))}),
        "stonecore": (stonecore, "sc", sc_runs.set_run, sc_runs.set_a, lambda a: sc_runs.judged(a=a), {
            "slabhide": (6, {"skip": stonecore.BOSSES[1:]}, (*BOTH, "C3", "C5", "C8")),
            "ozruk": (7, {"skip": stonecore.BOSSES[2:]}, (*BOTH, "C8")),
            "azil": (9, {"skip": ("azil",)}, (*BOTH, "C5", "C8", "C9", "C10"))}),
        "vortex-pinnacle": (vortex_pinnacle, "vp", vp_runs.set_run, vp_runs.set_a, lambda a: vp_runs.judged(a=a), {
            "ertan": (0, {"skip": vortex_pinnacle.BOSSES}, (*BOTH, "C5", "C6", "C7")),
            "altairus": (1, {"skip": vortex_pinnacle.BOSSES[1:]}, (*BOTH, "C5", "C6", "C7", "C8")),
            "asaad": (2, {"skip": ("asaad",)}, (*BOTH, "C5", "C6", "C7"))}),
        "tjs": (tjs, "tjs", tjs_runs.set_run, tjs_runs.set_a, lambda a: tjs_runs.judged(a=a), {
            "mari": (3, tjs_runs.AT_MARI, (*BOTH, "C1", "C3", "C5", "C6")),
            "lorewalker": (3, tjs_runs.AT_LOREWALKER, (*BOTH, "G12", "C1", "C3")),
            "liu": (5, tjs_runs.AT_COURTYARD, (*BOTH, "C2", "C3", "C5")),
            "sha": (7, tjs_runs.AT_SHA, (*BOTH, "C1", "C4", "C8"))})}

    # The first boss of the three others: a run that wiped on him and ended there, and the bars that leave it out.
    FIRST = {"tott": ({**tott_runs.never(*tott.BOSSES), "wipes": tott.BOSSES[:1], "flat": ()}, BOTH),
             "brc": ({**brc_runs.ended("romogg"), "wipes": brc.BOSSES[:1]}, BOTH),
             "stonecore": (sc_runs.ended("corborus"), (*BOTH, "C5", "C8"))}

    def cases(self):
        """Each with a function for set A's verdicts with one run that ended before him in it, spoilt as asked for, and
        its record: with whom it leaves alive, for Mari not the Lorewalker."""
        for dungeon, (judge, _, run, set_a, gates, bosses) in self.DUNGEONS.items():
            for boss, (killed, early, bars) in bosses.items():
                alive = tuple(b for b in judge.BOSSES[judge.BOSSES.index(boss):]
                              if (boss, b) != ("mari", "lorewalker"))

                def judged(boss, spoil=None, early=early, run=run, set_a=set_a, gates=gates, **over):
                    runs = set_a()
                    if spoil:
                        over["log"] = spoil(list(run(**early).lines))
                    runs[3] = run(**early | over)
                    return gates(runs)
                yield dungeon, judge, boss, (dungeon, killed, alive), judged, bars

    def check(self, want, got, bars):
        self.assertEqual({bar: got[bar].verdict for bar in bars}, dict.fromkeys(bars, want))

    def test_the_table_has_every_bar_that_leaves_a_run_out(self):
        """Review of #884, M3: G7 of Blackrock reads nothing of Beauty's."""
        for dungeon, (judge, *_, bosses) in self.DUNGEONS.items():
            for boss in judge.BOSSES:
                with self.subTest(dungeon=dungeon, boss=boss):
                    bars = bosses[boss][2] if boss in bosses else self.FIRST[dungeon][1]
                    self.assertEqual(sorted(bars), sorted(bar for bar, of in judge.LEAVES.items() if boss in of))

    def test_a_run_that_ended_on_the_first_boss_needs_the_record_too(self):
        """Second review of #884, R2-3: it wiped on him, so it has encounter lines, and the rule is the others'."""
        for dungeon, (early, bars) in self.FIRST.items():
            judge, _, run, set_a, gates, _ = self.DUNGEONS[dungeon]
            rec = record(dungeon, len(dc_way.kills(dungeon, judge.BOSSES)), judge.BOSSES)
            kill = {"t": 900, "entry": judge.ENTRIES[judge.BOSSES[0]], "name": "x", "via": "mask"}
            for want, over in (("pass", {}), ("no data", {"bossTimeline": [*rec["bossTimeline"], kill]}),
                               ("no data", {"result": "success"}), ("no data", {"pulls": None})):
                with self.subTest(dungeon=dungeon, over=over):
                    runs = set_a()
                    runs[3] = run(**early, record=rec | over)
                    self.check(want, gates(runs), bars)

    def test_a_run_that_both_say_ended_before_him_is_left_out(self):
        for dungeon, _, boss, way, judged, bars in self.cases():
            with self.subTest(dungeon=dungeon, boss=boss):
                self.check("pass", judged(boss, record=record(*way)), bars)

    def test_a_record_that_names_him_or_one_behind_him_makes_it_unread(self):
        for dungeon, judge, boss, way, judged, bars in self.cases():
            for other in way[2]:
                for field, rec in naming(judge.ENTRIES[other], way[1], dungeon, way[2]):
                    with self.subTest(dungeon=dungeon, boss=boss, named=other, field=field):
                        self.check("no data", judged(boss, record=rec), bars)

    def test_so_does_one_that_is_a_success_or_missing_or_cannot_be_read(self):
        for dungeon, _, boss, way, judged, bars in self.cases():
            rec = record(*way)
            for name, bad in (("none", None), ("success", rec | {"result": "success"}),
                              ("pulls", rec | {"pulls": None}), ("result", rec | {"result": None}),
                              ("deaths", rec | {"deaths": ["x"]}),
                              ("timeline", rec | {"bossTimeline": [{"t": 1}]}),
                              ("opponent", rec | {"wipeOpponentEntry": "0"}), ("no result", rec | {"result": ""}),
                              ("pulls left out", rec | {"pullsElided": 3}), ("elided", rec | {"pullsElided": None})):
                with self.subTest(dungeon=dungeon, boss=boss, record=name):
                    self.check("no data", judged(boss, record=bad), bars)

    def test_so_does_one_whose_kills_name_nobody(self):
        """Review of #884, I3: a kill without an entry read as if nobody had been killed. dungeon-clear writes one with
        0 itself, as "encounter #N", when its roster has no row for the encounter's bit."""
        for dungeon, _, boss, way, judged, bars in self.cases():
            rec = record(*way)
            rows, death = rec["bossTimeline"], {**dc_way.DEATH, "opponent": boss}
            kill = {"t": 900, "entry": 0, "name": "encounter #3", "via": "mask"}
            for name, over in (
                    ("no entry", {"bossTimeline": [*rows, kill], "bossesKilled": way[1] + 1}),
                    ("his name alone", {"bossTimeline": [*rows, {**kill, "name": boss}], "bossesKilled": way[1] + 1}),
                    *((f"via {via!r}", {"bossTimeline": [*rows, {**kill, "via": via}], "bossesKilled": way[1] + 1})
                      for via in (None, "", "x")),
                    ("no via", {"bossTimeline": [*rows, {"t": 900, "entry": 0}], "bossesKilled": way[1] + 1}),
                    ("a count above the rows", {"bossesKilled": way[1] + 1}),
                    ("a count without rows", {"bossTimeline": [], "bossesKilled": max(way[1], 1)}),
                    ("a wipe on a boss", {"result": "wipe", "wipeOnBoss": True, "wipeOpponent": boss}),
                    ("a wipe on nobody knows whom", {"wipeOnBoss": None}),
                    ("a death at a boss", {"deaths": [{**death, "onBoss": True}]}),
                    ("a death at nobody knows whom", {"deaths": [{**death, "onBoss": None}]})):
                with self.subTest(dungeon=dungeon, boss=boss, record=name):
                    self.check("no data", judged(boss, record=rec | over), bars)

    def test_so_does_one_that_lists_more_kills_than_the_lines_show(self):
        """Second review of #884, R2-2: a mob that the judge doesn't know, or a kill listed twice."""
        for dungeon, judge, boss, way, judged, bars in self.cases():
            rec = record(*way)
            killed = [row for row in rec["bossTimeline"] if row["entry"]]
            for name, row in (("unknown", {"t": 900, "entry": 99999, "name": "x", "via": "mask"}),
                              *([("twice", killed[0])] if killed else [])):
                for count in (0, 1):
                    with self.subTest(dungeon=dungeon, boss=boss, row=name, count=count):
                        more = {**rec, "bossTimeline": [*rec["bossTimeline"], row], "bossesKilled": way[1] + count}
                        self.check("no data", judged(boss, record=more), bars)

    def test_a_run_without_a_whole_mech_line_is_not_left_out(self):
        """Review of #884, I1: the lines say nothing of his kill then, and the record alone is no proof."""
        for dungeon, _, boss, way, judged, bars in self.cases():
            for name, spoil in (("missing", lambda x: []), ("cut", lambda x: [x[:len(x) // 2]])):
                with self.subTest(dungeon=dungeon, boss=boss, mech=name):
                    got = judged(boss, record=record(*way), spoil=lambda log, spoil=spoil: [
                        y for x in log for y in (spoil(x) if "_mech " in x else [x])])
                    # The Vortex Pinnacle's G7 wants eight clean ones of ten; one without an encounter line is none.
                    self.check("no data", got, [b for b in bars if (boss, b) != ("ertan", "G7")])

    def test_nor_is_one_that_ended_on_him(self):
        """Review of #884, I1: no line tells the end of his pull."""
        for dungeon, _, boss, way, judged, bars in self.cases():
            tag = self.DUNGEONS[dungeon][1]
            with self.subTest(dungeon=dungeon, boss=boss):
                got = judged(boss, record=record(*way), spoil=lambda log: [
                    *log[:-1], f"{tag}_encounter boss={boss} event=engage ms=0 alive=5 deaths=0", log[-1]])
                # Obsidius's wardens are counted at his engage, so these fixtures' 0 is a breach.
                self.assertEqual(got["C3"].verdict, "fail") if boss == "obsidius" else None
                self.check("no data", got, [b for b in bars if (boss, b) != ("obsidius", "C3")])

    def test_a_line_that_lost_its_name_behind_its_head_makes_it_unread(self):
        """Review of #884, I2: it did so for the first boss alone."""
        for dungeon, _, boss, way, judged, bars in self.cases():
            tag = self.DUNGEONS[dungeon][1]
            for line in (f"dojo_{tag}_ instance=7 ms=900000", f"{tag}_ ms=900000 alive=5 deaths=0",
                         f"x hp=9 dojo_{tag}_ instance=7"):
                with self.subTest(dungeon=dungeon, boss=boss, line=line):
                    got = judged(boss, record=record(*way), spoil=lambda log, line=line: [*log[:-1], line, log[-1]])
                    self.check("no data", got, bars)

    def test_a_wipe_that_both_tell_of_is_no_lost_kill(self):
        """But a kill of him in the record is one that the lines lost, whatever they say of his wipe."""
        for dungeon, judge, boss, way, judged, bars in self.cases():
            for field, rec in naming(judge.ENTRIES[boss], way[1], dungeon, way[2]):
                if dungeon == "tjs" and field != "bossTimeline":  # its fixtures lack the counts of such a last pull
                    continue
                with self.subTest(dungeon=dungeon, boss=boss, field=field):
                    # Obsidius's wardens are counted at his engage, and these fixtures have no count there.
                    self.check("no data" if field == "bossTimeline" else "pass",
                               judged(boss, record=rec, wipes=(boss,)),
                               [b for b in bars if (dungeon, b) != ("brc", "C3")])


class StateWordsTest(unittest.TestCase):
    def test_no_patch_of_ours_gives_dungeon_clear_another_state(self):
        """The words are those of its source at the pin; a patch that adds one has to add it to gates.STATES."""
        series = sorted((Path(__file__).resolve().parents[2] / "patches" / "mod-dungeon-clear").glob("*.patch"))
        self.assertGreater(len(series), 20)
        added = {word for q in series for word in
                 re.findall(r'(?m)^\+.*\bstateStr = "(\w+)"', q.read_text(encoding="utf-8", errors="replace"))}
        self.assertLessEqual(added, {*STATES, "fighting_boss"})


class DeathsTest(unittest.TestCase):
    def test_a_number_of_deaths_stops_no_judge(self):
        """Review of #857, M4: dungeon-clear writes a list of them, all 162 recorded runs have one. A number says how
        many died, which is all that G5 asks, but not at whom: the Stonecore's C4 has no data."""
        for name, runs, gates in (
                ("Blackrock Caverns", [brc_runs.run() for _ in range(10)], lambda a: brc_runs.gates(set_82=a)),
                ("the Throne", [tott_runs.run() for _ in range(10)], tott_runs.gates),
                ("the Stonecore", sc_runs.set_a(), lambda a: sc_runs.judged(a=a)),
                ("the Vortex Pinnacle", vp_runs.set_a(), lambda a: vp_runs.judged(a=a)),
                ("the Jade Serpent", tjs_runs.set_a(), lambda a: tjs_runs.judged(a=a))):
            good = gates(runs)
            for deaths in (0, 2):
                runs[4].record["deaths"] = deaths
                got = gates(runs)
                for bar, gate in good.items():
                    with self.subTest(dungeon=name, deaths=deaths, bar=bar):
                        unread = (name, bar) == ("the Stonecore", "C4")
                        self.assertEqual(got[bar].verdict, "no data" if unread else gate.verdict, got[bar].detail)
                        if unread:
                            self.assertEqual(gate.verdict, "pass")
                            self.assertIn("run 5: record: bad deaths", got[bar].detail)


class StonecoreIntroTest(unittest.TestCase):
    """C2 reads the order of two intros, the second one Slabhide's, the second boss. Under rule E it leaves out one run
    that ended before it (PM, 2026-12-25)."""
    LATER = (43214, 43159, 43242, 43357, 42188, 42189, 42333, 42355, 42428, 42499)
    # What such a run may write: all but the intros' own lines and Corborus's.
    EVER = {"dojo_sc_open", "dojo_sc_mech", "dojo_sc_xp"}
    TELLS = ("sc_encounter boss=slabhide event=engage ms=0 alive=5 deaths=0", "sc_encounter event=engage",
             "sc_encounter", "dojo_sc_fight boss=ozruk pull=1 result=wipe ms=40000 tank_loss_pct_s=4.00",
             "dojo_sc_loot boss=azil items=55812,55819 credit=5",
             "dojo_sc_reentry boss=slabhide victim=12 role=dps hazard=fissure out_ms=600 move=follow",
             "dojo_sc_door entry=204381 guid=5403003 pull=1 state=closed ms=4000",
             "dojo_sc_door entry=204381 guid=5403003 pull=0 state=closed ms=na",
             "dojo_sc_door entry=204381 guid=5403003", sc_runs.hit(80800), sc_runs.hit(79249), "dojo_sc_hit spell=",
             "dojo_sc_gold entry=42428 summon=0 copper=5000 items=", "dojo_sc_gold entry=",
             "dojo_sc_m1 entry=42188 ms=400", "dojo_sc_open instance=7",
             *("dojo_sc_intro intro=slabhide step=sent ms=400000 progress=1"[n:] for n in range(1, 19)))
    WAY = ("done_mask", "millhouse_gone_10s", "last_group_party_kills", *sc_runs.CORB)

    def early(self, killed=True, mech=None, more=(), **over):
        """A run that wiped on Corborus and ended there, or after his kill."""
        fields = {"intro_order_ok": "na", "fol_engaged": 0, "fol_deaths": "na", "fol_wipe": "na", **(mech or {})}
        log = sc_runs.run_lines(wipes=("corborus",), skip=stonecore.BOSSES[killed:], mech=fields, doors=(),
                                intros=sc_runs.INTROS[:3], hits=(sc_runs.hit(81828),))
        walls = [sc_runs.door(w, "open", "na", pull=0) for w in sc_runs.WALLS]
        log[-1:-1] = [f"dojo_sc_xp member={m} level=84 gained=0 gained5=0 dead_kills=0 paying_kills=31"
                      for m in range(1, 6)]  # as at the end of every run, whatever its level
        return {"record": record("stonecore", 4 + killed, wipeOpponentEntry=43438, wipeOnBoss=True), "dc": (),
                "log": [*log[:1], *walls, *log[1:], *more], **over}

    def judged(self, *early):
        return sc_runs.judged(a=sc_runs.set_a(replace=dict(enumerate(early))))["C2"]

    def unread(self, early, why=""):
        got = self.judged(early)
        self.assertEqual(got.verdict, "no data", got.detail)
        self.assertRegex(got.detail, "run 1: (Slabhide's intro never moved|dojo_sc_intro)")
        self.assertIn(why, got.detail)

    def test_its_mech_line_has_the_last_count_too(self):
        """Third review of #857, R3: builds before #824 lack azil_followers_max, and a line cut inside the word looks
        the same."""
        early = self.early()
        mech = next(x for x in early["log"] if x.startswith("dojo_sc_mech "))
        at = mech.index(" azil_followers_max=na")
        for cut in (mech.replace(" azil_followers_max=na", ""), *(mech[:at + n] for n in (0, 5, 19, 20))):
            with self.subTest(end=cut[at:]):
                self.unread({**early, "log": [cut if x == mech else x for x in early["log"]]})

    def test_a_later_line_beside_a_whole_early_one_is_read_too(self):
        """Third review of #857, R1: in front of it or behind it, with a space between."""
        early = self.early()
        for name, line in {x.split()[0]: x for x in early["log"]}.items():
            for later in ("dojo_sc_fight boss=ozruk pull=1 result=wipe ms=40000 tank_loss_pct_s=4.00",
                          "dojo_sc_loot boss=azil items=55812,55819 credit=5", sc_runs.hit(80800),
                          "dojo_sc_door entry=204381 guid=5403003 pull=1 state=closed ms=4000"):
                for both in (f"{later} {line}", f"{line} {later}"):
                    with self.subTest(early=name, line=both):
                        self.unread({**early, "log": [both if x == line else x for x in early["log"]]})

    def test_one_run_that_ended_before_it_is_left_out_by_name(self):
        for killed in (True, False):
            for more in ((), ("dojo_sc_gold entry=43430 summon=0 copper=5000 items=", "dojo_sc_m1 entry=42696 ms=300")):
                with self.subTest(killed=killed, more=more):
                    got = self.judged(self.early(killed, more=more))
                    self.assertEqual(got.verdict, "pass", got.detail)
                    self.assertIn("9/9, not run 1, which ended before it", got.detail)

    def test_a_second_one_leaves_too_few(self):
        for count in (2, 3, 10):
            got = self.judged(*[self.early()] * count)
            self.assertEqual(got.verdict, "no data", got.detail)
            why = (f"{count} runs ended before it, at most 1 is left out" if count < 10 else
                   "no clear in the set to compare its paying kills with")
            self.assertIn(f"run 1: Slabhide's intro never moved ({why})", got.detail)

    def test_one_beside_an_unread_run_leaves_too_few(self):
        self.assertEqual(self.judged(self.early(), {"dc": (), "intros": sc_runs.INTROS[:3],
                                                    "mech": {"intro_order_ok": "na"}}).verdict, "no data")

    def test_a_wrong_order_still_fails(self):
        wrong = {"intros": (sc_runs.intro("slabhide", "sent", 50000, 0), sc_runs.intro("slabhide", "moved", 50400, 2),
                            *sc_runs.INTROS[:3]), "mech": {"intro_order_ok": 0}}
        self.assertEqual(self.judged(self.early(), wrong).verdict, "fail")

    def test_an_engaged_slabhide_without_her_intro_is_no_data(self):
        for over in ({"wipes": ("slabhide",), "skip": stonecore.BOSSES[1:]}, {"skip": stonecore.BOSSES[2:]}, {}):
            with self.subTest(over=over):
                log = sc_runs.run_lines(intros=sc_runs.INTROS[:3], mech={"intro_order_ok": "na"}, hits=(), **over)
                self.unread({**self.early(), "log": log})

    def test_every_other_line_says_that_it_got_there(self):
        for name in sorted(traces.names("sc", stonecore) - self.EVER):
            for front in ("", "x hp=9"):
                with self.subTest(line=front + name):
                    self.unread(self.early(more=(f"{front}{name} instance=7",)))
        for line in ("x hp=9dojo_sc_gold entry=43430 summon=0 copper=5000 items=", "c_gold entry=43430 summon=0",
                     "dojo_sc_gold entry=43430", "dojo_"):
            with self.subTest(damaged=line):
                self.unread(self.early(more=(line,)))
        for line in (*self.TELLS, *(f"dojo_sc_gold entry={x} summon=0 copper=5000 items=" for x in self.LATER)):
            with self.subTest(line=line):
                self.unread(self.early(more=(line,)))
        for step in ("sent", "attackable"):
            with self.subTest(step=step):
                self.unread(self.early(more=(sc_runs.intro("slabhide", step, 400000, 1),)))

    def test_a_damaged_field_leaves_it_unread_whatever_it_says(self):
        early = self.early(more=("dojo_sc_gold entry=42808 summon=0 copper=5000 items=33470",
                                 "dojo_sc_m1 entry=42696 ms=300", sc_runs.gone(5403001), sc_runs.reentry("corborus")))
        self.assertEqual(self.judged(early).verdict, "pass")
        for what, log in damaged(early["log"]):
            with self.subTest(what=what):
                self.unread({**early, "log": log})

    def test_every_later_count_says_so_too(self):
        for count in sc_runs.MECH:
            if count not in self.WAY:
                with self.subTest(count=count):
                    self.unread(self.early(mech={count: 1}))
        for count, value in (("azil_followers_max", "x"), ("ozr_shatters", 0), ("azil_wells", 0),
                             ("intro_order_ok", 0)):
            with self.subTest(count=count, value=value):
                self.unread(self.early(mech={count: value}))
        for mask in (0, 2, 3, 8, 9, 15, 17, "x"):
            with self.subTest(mask=mask):
                self.unread(self.early(mech={"done_mask": mask}))

    def test_a_log_that_lost_a_line_never_proves_it(self):
        early = self.early()
        for gone in ("dojo_sc_open", "dojo_sc_mech", "sc_encounter", "dojo_sc_intro intro=corborus step=moved"):
            with self.subTest(gone=gone):
                self.unread({**early, "log": [x for x in early["log"] if gone not in x]})
        self.unread({**early, "log": [x.rsplit(" ", 2)[0] if "_mech" in x else x for x in early["log"]]})
        quiet = self.early(mech={"millhouse_gone_10s": "na"})  # agrees with a log without any intro line
        self.unread({**quiet, "log": [x for x in quiet["log"] if "dojo_sc_intro" not in x]},
                    "no line that Corborus's intro moved")

    def test_dungeon_clear_s_record_has_to_say_so_too(self):
        early = self.early()
        for entry in self.LATER:
            for field, rec in naming(entry, 5, "stonecore"):
                with self.subTest(entry=entry, field=field):
                    self.unread({**early, "record": rec}, f"its record names {entry}")
        for field, rec in naming(43430, 5, "stonecore"):  # a Berserker of Millhouse's
            self.assertEqual(self.judged({**early, "record": rec}).verdict, "pass", field)
        self.unread({**early, "record": record("stonecore", 6)}, "its record counts 6 kills and objectives")
        for over in ({"result": "success"}, {"result": None}, {"deaths": 1}, {"pulls": None}, {"bossTimeline": 3},
                     {"wipeOpponentEntry": "0"}, {"bossesKilled": None}, {"result": ""}, {"pullsElided": 3},
                     {"wipeOpponentEntry": 0, "wipeOnBoss": True}, {"deaths": [{**dc_way.DEATH, "onBoss": True}]},
                     {"bossTimeline": early["record"]["bossTimeline"][1:]},
                     {"bossTimeline": [*early["record"]["bossTimeline"][1:], {**OBJECTIVE, "t": 1, "via": "mask"}]}):
            with self.subTest(over=over):
                self.unread({**early, "record": early["record"] | over})
        for over in ({"record": None}, {"crashed": True}, {"manual": True}, sc_runs.CRASHED):
            with self.subTest(over=over):
                self.unread({**early, **over})

    def test_its_xp_lines_are_whole_as_a_set_too(self):
        """Review of #884, M1: the observer writes one for each of the five at the end of every run, all with the same
        count of paid kills."""
        early = self.early()
        self.assertEqual(self.judged(early).verdict, "pass")
        xp = [x for x in early["log"] if "_xp " in x]
        other = xp[2].replace("paying_kills=31", "paying_kills=32")
        for name, lines in (("none", []), ("four", xp[1:]), ("one twice", [xp[0], *xp[:4]]), ("six", [*xp, xp[0]]),
                            ("a sixth member", [*xp, xp[0].replace("member=1", "member=6")]),
                            ("another", [*xp[1:], xp[0].replace("member=1", "member=6")]),
                            ("not the same kills", [*xp[:2], other, *xp[3:]])):
            with self.subTest(lines=name):
                self.assertNotEqual(lines, xp)
                rest = [x for x in early["log"] if x not in xp]
                self.unread({**early, "log": [*rest[:-1], *lines, rest[-1]]})

    def test_it_paid_fewer_kills_than_every_clear_of_the_set(self):
        """Second review of #884, R2-1: any number passed, 5000 too. A clear of these sets pays 106."""
        early = self.early()

        def paying(count, level=84):
            return {**early, "log": [x.replace("paying_kills=31", f"paying_kills={count}").replace(
                "level=84", f"level={level}") if "_xp " in x else x for x in early["log"]]}
        self.assertEqual(self.judged(paying(105)).verdict, "pass")
        for name, run, why in (("as many", paying(106), "106 paying kills, run 2 has 106"),
                               ("5000", paying(5000), "5000 paying kills, run 2 has 106"),
                               ("level 85", paying(31, 85), "at another level than 84"),
                               ("level 83", paying(31, 83), "at another level than 84")):
            with self.subTest(early=name):
                self.unread(run, why)
        few = [sc_runs.xp_line(m, level=84, paying_kills=31) for m in range(1, 6)]
        for name, clear, why in (("the least of them", {"xp": few}, "31 paying kills, run 10 has 31"),
                                 ("no XP lines", {"xp": ()}, "run 10's XP lines can't be compared"),
                                 ("four", {"xp": few[1:]}, "run 10's XP lines can't be compared")):
            with self.subTest(clear=name):
                got = sc_runs.judged(a=sc_runs.set_a(replace={0: early, 9: clear}))["C2"]
                self.assertEqual(got.verdict, "no data", got.detail)
                self.assertIn(why, got.detail)
        # The other nine without a clear have nothing to compare it with; their own order still counts.
        short = {i: {"skip": ("azil",)} for i in range(1, 10)}
        got = sc_runs.judged(a=sc_runs.set_a(replace={0: early, **short}))["C2"]
        self.assertEqual(got.verdict, "no data", got.detail)
        self.assertIn("no clear in the set", got.detail)
        self.assertEqual(sc_runs.judged(a=sc_runs.set_a(replace={0: {}, **short}))["C2"].verdict, "pass")

    def test_dungeon_clear_s_own_hook_says_so_too(self):
        for line in sc_runs.DC_LINES[2:]:
            self.unread({**self.early(), "dc": (*sc_runs.DC_LINES[:2], line)}, "hook 77")
        self.assertEqual(self.judged({**self.early(), "dc": sc_runs.DC_LINES[:2]}).verdict, "pass")
        self.assertEqual(self.judged({**self.early(), "dc": None}).verdict, "pass", "not every runner collects it")

    def test_a_missing_or_damaged_part_of_dungeon_clear_s_log_is_not_one_without_hook_77(self):
        """Review of #735, I1. In this run that line alone says that Slabhide's intro was sent. A byte that is no text
        is one mark by the time the log is read (sets._lines)."""
        launch, end = "TESTPLAN tp-1 launched tr-1 stonecore (1/1)", "TESTPLAN END tp-1 result=ok runs=1/1"
        fired, done, sent = sc_runs.DC_LINES[:3]
        other = "TESTPLAN tp-2 launched tr-2 stonecore (1/1)"
        unread = "a hook line of dungeon-clear's that can't be read"
        for damage, log, why in (
                ("none", (launch, fired, done, sent, end), "hook 77 fired"),
                ("the END line is cut", (launch, fired, done, sent, end[:11]), "no END line"),
                ("the launch line is lost", (fired, done, sent, end), "no launch line"),
                ("no log", None, "no DungeonClear.log"),
                ("cut before its colon", (launch, fired, done, sent.partition(": ")[0], end), unread),
                ("cut behind its first word", (launch, fired, done, sent.partition(" 77")[0], end), unread),
                ("a damaged number", (launch, fired, done, sent.replace("77", "7\ufffd"), end), unread),
                ("behind hook 76's", (launch, fired, done + sent, end), "hook 77 fired"),
                ("before the END line", (launch, fired, done, sent + end), "hook 77 fired"),
                ("the next launch behind the END line", (launch, fired, done, sent, end + other), "hook 77 fired")):
            with self.subTest(damage), tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "DungeonClear.log"
                if log is not None:
                    path.write_text("".join(f"{line}\n" for line in log), encoding="utf-8")
                runs = sc_runs.set_a(replace={3: self.early()})
                runs[3].dc_lines, runs[3].no_dc_lines = sets.dc_spans(path, ("tp-1",))["tp-1"]
                got = sc_runs.judged(a=runs)["C2"]
                self.assertEqual(got.verdict, "no data", got.detail)
                self.assertRegex(got.detail, f"run 4: Slabhide's intro never moved.*{why}")


class EarlyCase:
    """One dungeon's runs that ended before the first boss. `runs` are its judge's tests, `clean` such a run. LATER are
    the bars on later bosses alone, FIRST those with the first one in them, WHOLE those over the whole run."""

    def judged(self, *early):
        return self.gates([self.runs.run(**x) for x in early] + [self.runs.run() for _ in range(10 - len(early))])

    def good(self):
        return {name: bar.verdict for name, bar in self.judged().items()
                if name in (*self.LATER, *self.FIRST, *self.WHOLE)}

    def test_every_bar_on_set_a_is_in_one_of_the_three_groups(self):
        """A bar on set A is one that has no data without it."""
        empty = self.gates([])
        judged = {name for name, bar in self.judged().items() if bar.verdict != empty[name].verdict}
        self.assertEqual(sorted((*self.LATER, *self.FIRST, *self.WHOLE, "G2")), sorted(judged))

    def test_one_such_run_is_left_out_of_every_boss_s_bars_and_read_by_those_over_the_whole_run(self):
        for early in self.clean():
            with self.subTest(early=early["record"]):
                got = self.judged(early)
                self.assertEqual({name: got[name].verdict for name in self.good()}, self.good(),
                                 {name: got[name].detail for name in self.good()})
                self.assertEqual(got["G2"].verdict, "pass", "a non-clear, which it can carry once")

    def test_what_the_whole_run_shows_counts_there_too(self):
        """It is read by such a bar, not left out."""
        early = self.clean()[0]
        for name, bad in self.SHOWS:
            with self.subTest(gate=name):
                self.assertEqual(self.judged(bad(early))[name].verdict, "fail")

    def test_a_second_one_is_unread(self):
        """At most one of set A's ten, for every bar."""
        early = self.clean()[0]
        for count in (2, 3, 10):
            got = self.judged(*[early] * count)
            for name in self.UNREAD:
                with self.subTest(count=count, gate=name):
                    self.assertEqual(got[name].verdict, "no data", got[name].detail)
            self.assertIn(f"{count} runs ended before the first boss, at most 1 is left out", got["G4"].detail)

    def test_one_beside_another_run_that_fell_short_leaves_too_few(self):
        for name, early, short in self.short():
            with self.subTest(gate=name):
                self.assertEqual(self.judged(short)[name].verdict, "pass")
                self.assertEqual(self.judged(early, short)[name].verdict, "no data")

    def test_it_needs_nine_others_whose_lines_show_the_first_boss(self):
        """The owner's condition for the first boss: nine of the ten reached him. A run that lost his lines doesn't
        show it, and G4 and G6 read kills alone, which would then be eight. Alone it has no data either."""
        first = self.judge.BOSSES[0]
        for gone in (f"boss={first}", f"{self.PREFIX}_encounter boss={first}", f"boss={first} event=done"):
            lost = {"log": [x for x in self.runs.run().lines if gone not in x]}
            self.assertIn("run 1 may not be left out", self.judged(lost)["G4"].detail)
            got = self.judged(self.clean()[0], lost)
            for name in ("G4", "G6"):
                with self.subTest(gate=name, gone=gone):
                    self.assertEqual(got[name].verdict, "no data", got[name].detail)
                    self.assertIn(f"the lines of run 2 don't show {first} and the end of each pull", got[name].detail)

    def test_a_breach_still_fails(self):
        early = self.clean()[0]
        for name, bad in self.BREACH:
            with self.subTest(gate=name):
                self.assertEqual(self.judged(early, *[bad] * 3)[name].verdict, "fail")

    def unread(self, early, why=""):
        """The run is unread for every bar, as each one without an encounter line was before the ruling."""
        got = self.judged(early)
        for name in self.UNREAD:
            self.assertEqual(got[name].verdict, "no data", got[name].detail)
        self.assertIn(f"run 1: {self.PREFIX}_encounter: ", got["G4"].detail)
        self.assertIn(why, got["G4"].detail)

    def test_a_later_line_beside_a_whole_early_one_is_read_too(self):
        """Third review of #857, R1: in front of it or behind it, with a space between."""
        lines = {line.split()[0]: (early, line) for early in self.clean() for line in early["log"]}
        for name, (early, line) in lines.items():
            for later in self.LATER_LINES:
                for both in (f"{later} {line}", f"{line} {later}"):
                    with self.subTest(early=name, line=both):
                        self.unread({**early, "log": [both if x == line else x for x in early["log"]]})

    def test_the_record_has_to_be_there_whole_and_to_name_no_boss(self):
        early = self.clean()[0]
        rec = early["record"]
        for field in ("result", "bossesKilled", "durationS", "wipeOpponentEntry", "deaths", "pulls", "pullsElided",
                      "bossTimeline", "statusTimeline"):
            with self.subTest(without=field):
                self.unread({**early, "record": {k: v for k, v in rec.items() if k != field}})
                self.unread({**early, "record": rec | {field: None}})
        for over in ({"result": "success"}, {"result": None}, {"bossesKilled": self.STEPS + 1}, {"deaths": 1},
                     {"wipeOpponentEntry": None}, {"wipeOpponentEntry": "0"}, {"pulls": ["x"]}, {"pulls": [{"t": 1}]},
                     {"deaths": [{"opponentEntry": "0"}]}, {"bossTimeline": [{"t": 1, "name": "objective"}]},
                     {"bossTimeline": [{"t": 1, "entry": 0, "name": "encounter #0", "via": "mask"}]},
                     {"bossTimeline": [{"t": 1, "entry": 39978, "name": "x", "via": "anchor"}]},
                     {"statusTimeline": [{"t": 1, "state": "fighting_boss", "detail": "Engaging x."}]},
                     {"statusTimeline": ["x"]}, {"result": ""}, {"pullsElided": 3}, {"statusTimeline": []},
                     *({"bossTimeline": [{"t": 1, **OBJECTIVE, field: None}]} for field in ("entry", "via")),
                     {"bossTimeline": [{"t": 1, "entry": 0, "name": "objective"}]}, {"deaths": [{}]}, {"pulls": [{}]},
                     *({"wipeOpponentEntry": 0, "wipeOnBoss": on} for on in (True, None)),
                     *({"deaths": [{**dc_way.DEATH, "onBoss": on}]} for on in (True, None)),
                     {"bossTimeline": rec["bossTimeline"][1:], "bossesKilled": max(rec["bossesKilled"], 1)}):
            with self.subTest(over=over):
                self.unread({**early, "record": rec | over})
        for entry in self.BOSSES:
            for field, named in naming(entry, 0, self.PREFIX):
                with self.subTest(entry=entry, field=field):
                    self.unread({**early, "record": rec | {field: named[field]}})
        for over in ({"record": None}, {"record": None, "crashed": True}, {"crashed": True}, {"manual": True}):
            with self.subTest(over=over):
                self.unread({**early, **over})

    def test_a_line_that_lost_its_name_behind_its_head_leaves_it_unread(self):
        early = self.clean()[0]
        for line in (f"dojo_{self.PREFIX}_ instance=7", f"x hp=9dojo_{self.PREFIX}_ instance=7"):
            with self.subTest(line=line):
                self.unread({**early, "log": [*early["log"], line]})

    def test_every_state_of_its_timeline_has_to_be_a_word_that_dungeon_clear_writes(self):
        """Codex on #857: a row without one said nothing of a fight, and the run was left out. "..." stands for the
        states that dungeon-clear leaves out of a long timeline."""
        early = self.clean()[0]
        good = early["record"]["statusTimeline"]
        for row in ({}, *({"t": 9, "state": state} for state in (None, "", "x", "fighting", "...", 3, ["moving"], {}))):
            for rows in ([row], [*good, row], [row, *good]):
                with self.subTest(rows=rows):
                    self.unread({**early, "record": early["record"] | {"statusTimeline": rows}})
        for state in STATES:
            with self.subTest(state=state):
                got = self.judged({**early, "record": early["record"] | {"statusTimeline": [{"t": 9, "state": state}]}})
                self.assertEqual({name: got[name].verdict for name in self.good()}, self.good())

    def test_the_log_has_to_be_there_whole_and_to_tell_of_nothing_more(self):
        early = self.clean()[0]
        for gone in self.NEEDED:
            for lost in ([x for x in early["log"] if gone not in x],
                         [x.rsplit(" ", 1)[0] if gone in x else x for x in early["log"]]):
                with self.subTest(gone=gone, left=len(lost)):
                    self.unread({**early, "log": lost})
        for name in sorted(traces.names(self.PREFIX, self.judge) - self.EVER):
            for front in ("", "x hp=9"):
                with self.subTest(line=front + name):
                    self.unread({**early, "log": [*early["log"], f"{front}{name} instance=7"]})
        for line in self.TELLS:
            with self.subTest(line=line):
                self.unread({**early, "log": [*early["log"], line]})
        for line in traces.TornTest.WHOLE[self.PREFIX]:
            name = line.split()[0]
            for n in (1, 5, 6, 8, len(name) - 1, len(name) + 1):
                with self.subTest(line=name, without_its_first=n):
                    self.unread({**early, "log": [*early["log"], line[n:]]})

    def test_a_damaged_field_leaves_it_unread_whatever_it_says(self):
        """PM, 2026-12-30: a run is only left out when it can be read in full."""
        early = self.clean()[-1]
        for what, log in damaged(early["log"]):
            with self.subTest(what=what):
                self.unread({**early, "log": log})

    def test_every_count_but_those_of_the_whole_way_has_to_be_0(self):
        early = self.clean()[0]
        for count in self.judge.MECH:
            for value in (1, None):
                with self.subTest(count=count, value=value):
                    line = self.runs.mech_line({**self.ZERO, count: value})
                    log = [line if "_mech" in x else x for x in early["log"]]
                    if value and count in self.WAY:
                        self.assertEqual(self.judged({**early, "log": log})["C5"].verdict, "pass")
                    else:
                        self.unread({**early, "log": log})

    def test_ten_of_them_are_no_set(self):
        self.assertEqual({name: bar.verdict for name, bar in self.judged(*[self.clean()[0]] * 10).items()
                          if name in self.UNREAD}, dict.fromkeys(self.UNREAD, "no data"))


class ThroneEarlyTest(EarlyCase, unittest.TestCase):
    runs, judge, PREFIX, STEPS = tott_runs, tott, "tott", 3
    LATER, FIRST, WHOLE = ("G12", "C2", "C3", "C4", "C5", "C7"), ("G4", "G6", "G7"), ("G5", "C1", "C6")
    SHOWS = (("C1", lambda early: {**early, "log": [*early["log"][:-1], tott_runs.mech_line(
        {**ThroneEarlyTest.ZERO, "door1_shut": 3})]}),)
    UNREAD = ("G4", "G5", "G6", "G7", "G12", "C2", "C3", "C4", "C5", "C7")
    BREACH = (("G7", {"mech": {"geyser_hits": 1}}), ("C2", {"mech": {"ulthok_after_defense_ms": 60001}}),
              ("C3", {"mech": {"corruptions_65s": 1}}), ("G12", {"mech": {"p3_ms": 90001}}))
    BOSSES = tuple(tott.MET)
    ZERO = {**dict.fromkeys(tott.MECH, 0), "door1_samples": 305, "stall_samples": 120, "corruptions_before_max": 6}
    WAY = ("door1_samples", "corruptions_before_max", "stall_samples", "door1_shut")
    EVER = {"dojo_tott_open", "dojo_tott_mech", "dojo_tott_trash", "tott_progress"}
    NEEDED = ("dojo_tott_open", "dojo_tott_mech")
    TELLS = ("tott_progress from=2 to=3", "tott_progress from=1", "tott_progress", "dojo_tott_open instance=7",
             *(f"dojo_tott_trash instance=7 event=join entry={x} spawn=5401140 ms=61000" for x in BOSSES),
             "dojo_tott_trash instance=7 event=join", "dojo_tott_trash instance=7 event=join entry=",
             # Such a line can be read in full when it is a whole one, and only then (PM, 2026-12-30).
             "x hp=9dojo_tott_trash instance=7 event=join entry=40577 spawn=5401133 ms=61000",
             "ott_trash instance=7 event=join entry=40577 spawn=5401133 ms=61000",
             "dojo_tott_trash instance=7 event=x entry=40577 spawn=5401133 ms=61000",
             "dojo_tott_trash instance=7 event=join entry=40577", "x hp=9tott_progress from=0 to=1", "dojo_")
    LATER_LINES = ("dojo_tott_hall instance=7 pull=1 alive=0 dead=10 absent=0 living=",
                   "dojo_tott_fight boss=ghursha pull=1 result=wipe ms=40000 tank_loss_pct_s=4.00",
                   "tott_sentry dead=1")
    # The four recorded set runs that ended in Naz'jar's gauntlet (sets of 2026-12-22 and 12-23): their timelines, the
    # mobs of their pulls and their samples of door 1. Their build's mech line lacked the counts added since.
    RECORDED = (((134, 298), (39616, 40577), 410), ((79, 429), (39616, 40577), 563),
                ((135, 305), (39616, 39616, 40577, 40584), 305), ((76, 300), (39616, 39616, 40577, 40584), 357))

    def gates(self, runs):
        return tott_runs.gates(runs)

    def clean(self):
        out = []
        for times, pulls, door in self.RECORDED:
            rec = record("tott", 2, bossTimeline=[{"t": t, **OBJECTIVE} for t in times],
                         pulls=[{"t": 200 + i, "entry": e} for i, e in enumerate(pulls)],
                         stallAtEnd="I can't progress the event at Naz'jar's gauntlet on my own.")
            log = ["dojo_tott_open instance=7", "tott_progress from=0 to=1", "tott_progress from=1 to=2",
                   "dojo_tott_trash instance=7 event=join entry=40577 spawn=5401133 ms=61000",
                   tott_runs.mech_line({**self.ZERO, "door1_samples": door})]
            out.append({"record": rec, "log": log})
        return out

    def short(self):
        early = self.clean()[0]
        for name, lost, _, _ in tott_runs.MechanicsTest.LATE:
            yield name, early, {**lost, "record": record("tott", ThroneTraceTest.KILLED[name])}

    def test_a_recorded_line_without_the_later_counts_is_not_whole(self):
        early = self.clean()[0]
        old = tott_runs.mech_line({**self.ZERO, **dict.fromkeys(tott.APART)})
        self.unread({**early, "log": [*early["log"][:-1], old]})

    def test_without_a_sample_of_door_1_it_is_still_unread_for_c1(self):
        early = self.clean()[0]
        log = [*early["log"][:-1], tott_runs.mech_line({**self.ZERO, "door1_samples": 0})]
        self.assertEqual(self.judged({**early, "log": log})["C1"].verdict, "no data")


class BlackrockEarlyTest(EarlyCase, unittest.TestCase):
    runs, judge, PREFIX, STEPS = brc_runs, brc, "brc", 0
    LATER, FIRST, WHOLE = ("C2", "C3", "C4", "C5", "C9"), ("G4", "G6", "G7"), ("G5", "C1", "C6", "C7")
    SHOWS = (("C7", lambda early: {**early, "log": [
        "dojo_brc_pool pool=900 spawned=0 limit=1 entries=", *early["log"][1:]]}),)
    UNREAD = ("G4", "G5", "G6", "G7", "C3", "C5", "C9")  # C2 wants eight of the ten, which nine good ones have
    BREACH = (("G7", {"mech": {"skull_hits": 1}}), ("C3", {"mech": {"wardens_dead_at_engage": 6}}),
              ("C9", {"mech": {"beam_on_player": 0}}))
    BOSSES = tuple(brc.MET) + (39987, 40008, 40011, 40013, 40015, 40817)  # and the mobs behind him that prove no boss
    ZERO = {**dict.fromkeys(brc.MECH, 0), "stall_samples": 60, "raz_near_samples": 4}
    WAY = ("raz_stall_near", "raz_near_samples", "stall_samples")
    EVER = {"dojo_brc_pool", "dojo_brc_mech"}
    NEEDED = ("dojo_brc_pool pool=905 ", "dojo_brc_mech")
    TELLS = ("dojo_brc_pool pool=905 spawned=1 limit=1 entries=39978",
             "dojo_brc_trash instance=7 pull=1 boss=romogg ms=900 event=join entry=39994 spawn=1 reason=hit",
             "dojo_brc_flat spell=76561 amount=4000", "dojo_brc_flat spell=76478", "dojo_brc_flat spell=76478 amount=",
             "dojo_brc_flat spell=764780 amount=750", death(pull=1), death().rsplit(" ", 1)[0], death(boss="romogg"),
             *(death(killer=x) for x in BOSSES),
             # Such a line can be read in full when it is a whole one, and only then (PM, 2026-12-30).
             "x hp=9dojo_brc_flat spell=76478 amount=750", "c_flat spell=76478 amount=750", "x hp=9" + death(),
             death().replace("taken5=", "taken="), "dojo_",
             # Beauty's roar line (#860) is written in her open pull alone.
             "dojo_brc_roar instance=7 pull=1 ms=36012 tank=1 heal=0",
             "dojo_brc_roar instance=7 pull=0 ms=36012 tank=na heal=na", "dojo_brc_roar instance=7 pull=1",
             "dojo_brc_roar", "x hp=9dojo_brc_roar instance=7 pull=1 ms=36012 tank=1 heal=0")
    LATER_LINES = ("dojo_brc_chain instance=7 pull=1 chain=2 up_ms=30500 end_ms=39000 killed=1 end=death anchor=aura",
                   "dojo_brc_skull_hit instance=7 pull=1 cast=2 player=1001 role=t yd=3.46 rooted=1 plan=go "
                   "raw_dmg=60000", "dojo_brc_roar instance=7 pull=1 ms=36012 tank=1 heal=0")

    def gates(self, runs):
        return brc_runs.gates(set_82=runs)

    def clean(self):
        died = {"t": 219, "name": "b", "opponent": "x", "opponentEntry": 39978, "onBoss": False}
        rec = record("brc", 0, result="wipe", wipeOpponentEntry=39978, deaths=[died] * 5,
                     pulls=[{"t": 111, "entry": 39708}, {"t": 200, "entry": 39978}])
        mech = brc_runs.mech_line(self.ZERO)
        trash = ["dojo_brc_flat spell=76478 amount=750", "dojo_brc_flat spell=76512 amount=745",
                 "dojo_brc_flat spell=77568 amount=-500", *(death(alive=i) for i in range(5))]
        return [{"record": rec, "log": [*brc_runs.POOLS, *more, mech]} for more in ((), trash)]

    def short(self):
        early = self.clean()[0]
        for name, before in (("C3", "obsidius"), ("C9", "corla"), ("G7", "obsidius")):
            lost = brc_runs.ended(before)
            yield name, early, {**lost, "record": record("brc", lost["killed"])}

    def test_a_plan_counter_that_reads_na_is_never_left_out(self):
        """PM, 2026-12-25: a second instance was open."""
        early = self.clean()[0]
        for count in brc.PLAN_COUNTERS:
            with self.subTest(count=count):
                self.unread({**early, "log": [*brc_runs.POOLS, brc_runs.mech_line({**self.ZERO, count: "na"})]})

    def test_corla_s_dark_commands_have_to_read_na_there(self):
        """Any other value tells of her kill, 0 too. A log from before that count has none."""
        def told(value):
            return {**self.clean()[0], "log": [*brc_runs.POOLS, brc_runs.mech_line(
                {**self.ZERO, "dark_command_casts": value})]}
        got = self.judged(told("na"))
        self.assertEqual({name: got[name].verdict for name in self.good()}, self.good())
        for value in (0, 3, "x", ""):
            with self.subTest(value=value):
                self.unread(told(value))


del EarlyCase
