"""What a stimulus's instance wrote into its boot's Server.log (PM, 2026-12-31): the end line of every boss pull that the
stimulus made, without which its own gates have no data, and the lines that show a counter counting (gate rule H)."""

import inspect
import json
import shutil
import tempfile
import unittest
from collections import Counter
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import test_brc_judge as brc_runs
import test_stonecore_judge as sc_runs
import test_tjs_judge as tjs_runs
import test_tott_judge as tott_runs
from instance_lines import LEFT, OPENS, PULLED, boot_log, end_line, opened, pulls_of, told, whole
from leeroy_dojo.realm import brc, brc_stim, gates, runs, sets, stim, stonecore, stonecore_stim, tjs, tjs_stim, tott
from leeroy_dojo.realm import tott_stim
from test_brc_stim import INSTANCE, RunHarness

DUNGEONS = {"brc": brc_stim.DUNGEON, "tott": tott_stim.DUNGEON, "tjs": tjs_stim.DUNGEON, "sc": stonecore_stim.DUNGEON}
GOOD = {"brc": lambda: dict(brc_runs.STIMULI), "tott": lambda: dict(tott_runs.STIMULI), "tjs": tjs_runs.clean}
# The gates that each stimulus's own lines are judged by; C3-S4, G7-S7 and the like are parts of the sets' bars.
FEEDS = {
    "brc": {"wipe": {"G8"}, "restart-prep": {"G8"}, "restart": {"G8"}, "quickkill": {"G9"}, "puppy": {"C8"}},
    "tott": {"wipe": {"G8"}, "restart-prep": {"G8"}, "restart": {"G8"}, "quickkill": {"G9"}, "elevator": {"G11"},
             "sentries-prep": {"C3-S4"}, "sentries": {"C3-S4"}},
    "tjs": {"wipe": {"G8"}, "lorewalker-wipe": {"G8", "C1-S4"}, "restart-prep": {"G8", "C1-S2", "C2-S2"},
            "restart": {"G8", "C1-S2", "C2-S2"}, "quickkill": {"G9"}, "entrance": {"G11"}, "s7": {"G7-S7"},
            "figments": {"G7-S5", "C4-S5", "C8-S5"}}}
FAILS = {  # a stimulus's line that fails its gates, whatever its instance says
    "brc": ("puppy", "C8", ["dojo_brc_stim name=puppy beauty_out=0 pulls=2"]),
    "tott": ("elevator", "G11", ["dojo_tott_stim name=elevator members=5 reached=4 slowest_ms=12000"]),
    "tjs": ("entrance", "G11", [tjs_runs.entrance(refused79=0)])}


def judged(key, pulls=None, **stimuli):
    lines = told(key, {**GOOD[key](), **{name.replace("_", "-"): said for name, said in stimuli.items()}}, pulls)
    return {gate.name: gate for gate in DUNGEONS[key].judge(lines)}


def damaged(end):
    """An end line that is not whole, in every way: cut, glued, with a field missing, twice or out of its contract."""
    fields = dict(x.split("=") for x in end.split()[1:])
    ms, pull, boss = (f"{name}={fields[name]}" for name in ("ms", "pull", "boss"))
    return (end[:-6], end + end, "x " + end, end + " x", end.replace(f" {ms}", ""), end.replace(ms, "ms=?"),
            end.replace(f"result={fields['result']}", "result=x"), end.replace(pull, "pull=0"),
            end.replace(f"instance={fields['instance']} ", "instance=0 "), f"{end} {pull}",
            end.replace(boss, "boss=nobody"))


def verdicts(bars):
    return {name: gate.verdict for name, gate in bars.items()}


class EndLinesTest(unittest.TestCase):
    def test_every_pull_with_its_end_line_passes(self):
        for key in GOOD:
            with self.subTest(key):
                self.assertEqual(set(verdicts(judged(key)).values()), {"pass"})

    def test_a_line_that_is_missing_leaves_the_stimulus_s_own_gates_without_data_and_no_other(self):
        """Each of them by itself: the instance's first line, without which nothing says that its log was read, and the
        end of every pull, a second one of the same boss and one on the way included."""
        for key in GOOD:
            good, pulls = verdicts(judged(key)), pulls_of(key)
            for name, lines in pulls.items():
                for i, line in enumerate(lines):
                    with self.subTest(key, stimulus=name, line=line):
                        bars = judged(key, {**pulls, name: lines[:i] + lines[i + 1:]})
                        self.assertEqual(verdicts(bars), good | dict.fromkeys(FEEDS[key][name], "no data"))
                        for gate in FEEDS[key][name]:
                            self.assertIn(f"{name}: ", bars[gate].detail)

    def test_the_verdict_names_the_boss_and_how_many_of_its_pulls_have_no_end(self):
        for key, lines, words in (
                ("tott", opened("tott", 1, "ozumat"), "wipe: 1 of ozumat's 2 pulls has no end line"),
                ("tott", opened("tott", 1), "wipe: 2 of ozumat's 2 pulls have no end line"),
                ("tott", [], "wipe: its instance's log was not read"),
                ("brc", opened("brc", 1), "wipe: obsidius's pull has no end line"),
                ("brc", [], "wipe: its instance's log was not read")):
            with self.subTest(key, words=words):
                gate = judged(key, {**pulls_of(key), "wipe": lines})["G8"]
                self.assertEqual(gate.verdict, "no data")
                self.assertTrue(gate.detail.endswith(f"; {words}"), gate.detail)

    def test_a_known_fail_stays_a_fail_without_any_line_of_the_instance(self):
        for key, (name, gate, lines) in FAILS.items():
            for pulls in ({}, {**pulls_of(key), name: []}, pulls_of(key)):
                with self.subTest(key, pulls=len(pulls)):
                    self.assertEqual(judged(key, pulls, **{name: lines})[gate].verdict, "fail")

    def test_how_a_pull_ended_is_never_judged(self):
        """A31: a pull that lasts under a second may end as lost, a quick kill's too. Only of Blackrock's wipe is the
        end that says lost asked for (BlackrockWipeTest)."""
        for key in GOOD:
            for result in ("kill", "wipe", "reset", "lost", "unknown"):
                pulls = {name: lines if name in LEFT.get(key, {}) else
                         [line.replace("result=lost", f"result={result}") for line in lines]
                         for name, lines in pulls_of(key).items()}
                with self.subTest(key, result=result):
                    self.assertEqual(set(verdicts(judged(key, pulls)).values()), {"pass"})

    def test_a_line_that_is_not_whole_or_not_this_pull_s_is_no_end(self):
        """The second pull of the wipe's boss. The same line twice is one pull; another instance's or another boss's
        says nothing of this one."""
        for key, boss, another in (("brc", "obsidius", "karsh"), ("tott", "ozumat", "ulthok"), ("tjs", "liu", "sha")):
            first, second = end_line(key, 1, boss, 1, "wipe"), end_line(key, 1, boss, 2)
            for other in (first, *damaged(second), second.replace("instance=1", "instance=9"),
                          second.replace(boss, another)):
                with self.subTest(key, other=other):
                    got = judged(key, {**pulls_of(key), "wipe": [OPENS[key].format(1), first, other]})
                    self.assertEqual(verdicts(got), verdicts(judged(key)) | {"G8": "no data"})

    def test_an_end_line_counts_for_its_own_instance(self):
        """The Sha's quick kill kills Liu on the way. With his line in Mari's instance, his own has none of his."""
        lines = pulls_of("tjs")["quickkill"]
        sha = next(line for line in lines if " boss=sha " in line)
        there = sha.split()[1]
        mari = next(line for line in lines if " boss=mari " in line).split()[1]
        moved = [line.replace(f"{there} ", f"{mari} ") if line == sha else line for line in lines]
        got = judged("tjs", {**pulls_of("tjs"), "quickkill": moved})
        self.assertEqual(verdicts(got), verdicts(judged("tjs")) | {"G9": "no data"})
        self.assertIn("sha's pull has no end line", got["G9"].detail)

    def test_the_instance_with_the_most_pulls_is_matched_first(self):
        """Liu's own quick kill lost his end. The Sha's, which kills him on the way, still has both of its own."""
        pulls = pulls_of("tjs")
        liu = next(line for line in pulls["quickkill"] if " boss=liu " in line)
        gate = judged("tjs", {**pulls, "quickkill": [x for x in pulls["quickkill"] if x != liu]})["G9"]
        self.assertEqual(gate.verdict, "no data")
        self.assertTrue(gate.detail.endswith("; quickkill: liu's pull has no end line"), gate.detail)
        self.assertNotIn("sha's pull", gate.detail)

    def test_a_pull_that_no_table_names_takes_nothing_away(self):
        for key, boss in (("brc", "karsh"), ("tott", "ulthok"), ("tjs", "sha")):
            pulls = pulls_of(key)
            for name, lines in pulls.items():
                with self.subTest(key, stimulus=name):
                    more = [*lines, end_line(key, int(lines[0].split("instance=")[1].split()[0]), boss, 7)]
                    self.assertEqual(verdicts(judged(key, {**pulls, name: more})), verdicts(judged(key)))

    def test_the_sets_judge_reads_the_same_bars(self):
        for key, runs_, names in (("brc", brc_runs, ("G8", "G9", "C8")), ("tott", tott_runs, ("G8", "G9", "G11", "C3")),
                                  ("tjs", tjs_runs, ("G7", "G8", "G9", "G11", "C1", "C2", "C4", "C8"))):
            judge, sides = {"brc": (brc.judge, brc_runs.BOOT), "tott": (tott.judge, tott_runs.BOOT),
                            "tjs": (tjs.judge, tjs_runs.BOOT)}[key]
            a, b = ((tjs_runs.set_a(), tjs_runs.set_b()) if key == "tjs" else
                    ([runs_.run() for _ in range(10)], runs_.five()))
            more = {} if key == "brc" else dict(counts=runs_.COUNTS)
            for pulls, want in ((pulls_of(key), "pass"), ({}, "no data")):
                with self.subTest(key, want=want):
                    got = {g.name: g.verdict for g in judge(a, b, told(key, GOOD[key](), pulls), sides, runs_.IDS, **more)}
                    self.assertEqual({name: got[name] for name in names}, dict.fromkeys(names, want))
                    self.assertEqual({v for name, v in got.items() if name not in names} - {"report"}, {"pass"})


class BlackrockWipeTest(unittest.TestCase):
    """S1 pulls Obsidius twice, but its first pull can't be asked for: the fixture dies as soon as he has engaged, 11 to
    39 ms in the six recorded runs, and the observer reads once a second. What is asked for is the end of the pull that
    is played out (PM, 2026-12-31). The observer numbers the pulls that it saw, so that one is his first or his second;
    it ends as the fixture leaves, and only such an end reads lost."""
    WIPED, PLAYED = end_line("brc", 1, "obsidius", 1, "wipe"), end_line("brc", 1, "obsidius", 2)
    ALONE = "dojo_brc_end instance=1 pull=1 boss=obsidius result=lost ms=0 boss_pct=na alive=na raz=0"  # as recorded

    def g8(self, *ends):
        got = judged("brc", {**pulls_of("brc"), "wipe": [OPENS["brc"].format(1), *ends]})
        self.assertEqual(verdicts(got) | {"G8": "pass"}, verdicts(judged("brc")))
        return got["G8"].verdict, got["G8"].detail.partition("; wipe: ")[2]

    def test_without_the_wipe_s_end_the_other_is_enough(self):
        self.assertEqual(self.g8(self.ALONE), ("pass", ""))

    def test_the_wipe_s_end_alone_is_no_data(self):
        for result in ("wipe", "reset", "unknown", "kill"):
            with self.subTest(result=result):
                self.assertEqual(self.g8(self.WIPED.replace("result=wipe", f"result={result}")),
                                 ("no data", "obsidius's pull that the fixture left in has no end line"))

    def test_both_ends_pass(self):
        for result in ("wipe", "reset", "unknown"):
            wiped = self.WIPED.replace("result=wipe", f"result={result}")
            with self.subTest(result=result):
                self.assertEqual(self.g8(wiped, self.PLAYED), ("pass", ""))
                self.assertEqual(self.g8(self.PLAYED, wiped), ("pass", ""))

    def test_both_there_and_one_of_them_not_whole_is_no_data(self):
        for bad in damaged(self.WIPED):
            with self.subTest(wiped=bad):
                self.assertEqual(self.g8(bad, self.PLAYED), ("no data", "an end line is not whole"))
                self.assertEqual(self.g8(bad, self.ALONE), ("no data", "an end line is not whole"))
        for bad in damaged(self.PLAYED):
            with self.subTest(left=bad):
                self.assertEqual(self.g8(self.WIPED, bad), ("no data", "an end line is not whole"))
                self.assertEqual(self.g8(self.ALONE, bad), ("no data", "an end line is not whole"))

    def test_a_second_pull_without_the_first_or_two_ends_of_one_is_no_data(self):
        """The number says that the observer saw the wipe's pull, so its line is gone from the log."""
        gone = "no data", "an end line of obsidius's pulls is missing or there twice"
        for ends in ((self.PLAYED,), (self.WIPED, self.PLAYED.replace("pull=2", "pull=3")),
                     (self.WIPED, self.PLAYED.replace("pull=2", "pull=1")), (self.PLAYED, self.PLAYED)):
            with self.subTest(ends=ends):
                self.assertEqual(self.g8(*ends), gone)

    def test_the_last_pull_is_the_one_that_the_fixture_left_in(self):
        self.assertEqual(self.g8(self.ALONE, self.WIPED.replace("pull=1", "pull=2")),
                         ("no data", "obsidius's pull that the fixture left in has no end line"))

    def test_an_end_of_another_boss_or_instance_is_not_his(self):
        for other in (self.ALONE.replace("obsidius", "karsh"), self.ALONE.replace("instance=1", "instance=9")):
            with self.subTest(other=other):
                verdict, why = self.g8(other)
                self.assertEqual(verdict, "no data")
                self.assertIn("obsidius's pull has no end line", why)

    def test_after_the_restart_and_in_a_quick_kill_every_result_is_an_end(self):
        """S2 pulls him once and S3 each boss once, so there is nothing to tell apart."""
        pulls = {name: [line.replace("result=lost", "result=reset") for line in lines] if name != "wipe" else lines
                 for name, lines in pulls_of("brc").items()}
        self.assertEqual(set(verdicts(judged("brc", pulls)).values()), {"pass"})


class TablesTest(unittest.TestCase):
    def test_every_stimulus_of_a_table_names_the_bosses_it_pulls(self):
        """The tables beside the ones written out in instance_lines, in the order of the boots."""
        for key, pulled in PULLED.items():
            own = getattr(DUNGEONS[key], "instance", None)
            with self.subTest(key):
                self.assertIsNotNone(own)
                begun = [(name, arg) for session in DUNGEONS[key].sessions for name, arg in session]
                self.assertEqual(len(begun), len(pulled))
                want = {}
                for name, arg in begun:
                    want.setdefault(name, []).append(pulled[name, None if arg == stim.PREPARED else arg])
                self.assertEqual({name: [*cases] for name, cases in own.engaged.items()}, want)
                self.assertEqual(getattr(own, "left", None), LEFT.get(key, {}))

    def test_every_dungeon_of_the_sets_reads_the_same_lines_as_its_stimuli(self):
        for key, table in sets.TABLES.items():
            with self.subTest(key):
                own = getattr(table, "instance", None)
                self.assertIsNotNone(own)
                self.assertIs(own, DUNGEONS[key].instance)
                self.assertEqual(own.tags, table.tags)
                self.assertIn("named", inspect.signature(table.judge).parameters, "it takes no named lines")

    def test_every_table_s_judge_hands_the_named_lines_on(self):
        for key, module in (("tott", tott), ("tjs", tjs), ("sc", stonecore)):
            table = sets.TABLES[key]
            with self.subTest(key):
                self.assertIn("named", inspect.signature(table.judge).parameters)
                takes = inspect.signature(module.judge)
                sides, last = ([[]] * 3, [frozenset()]) if table.s5_runs else ([[]] * 2, [])
                with patch.object(module, "judge", return_value=[]) as judge:
                    table.judge(*sides, {}, (), module.LoadIds(*[frozenset()] * 4), *last, named=["a line"])
                self.assertEqual(takes.bind(*judge.call_args.args, **judge.call_args.kwargs).arguments["named"],
                                 ["a line"])

    def test_the_stonecore_s_instances_are_read_for_their_proofs_alone(self):
        own = getattr(DUNGEONS["sc"], "instance", None)
        self.assertIsNotNone(own)
        self.assertEqual((own.tags, own.engaged), (("dojo_sc_open", "dojo_sc_mech"), {}))

    def test_the_observers_own_lines_are_read(self):
        """Each end line of the C++ tests' files stands for a wipe's two. Of Blackrock's, one that says lost is enough
        and any other is not."""
        files = Path(__file__).resolve().parents[2] / "modules/mod-dojo/tests/fixtures"
        for key, file in (("brc", "brc_diag_lines"), ("tott", "tott_lines"), ("tjs", "tjs_lines")):
            said = [json.loads(line) for line in (files / f"{file}.jsonl").read_text(encoding="utf-8").splitlines()]
            ends = [case["line"] for case in said if case["kind"] == "end"]
            self.assertTrue(ends)
            boss, *_ = PULLED[key]["wipe", None]
            for line in ends:
                fields = dict(x.split("=") for x in line.split()[1:])
                pulls = [OPENS[key].format(fields["instance"])]
                pulls += [line.replace(f"pull={fields['pull']} boss={fields['boss']}", f"pull={n} boss={boss}")
                          for n in (1, 2)]
                both, one = "pass", "no data"
                if key in LEFT:
                    both = one = "pass" if fields["result"] == "lost" else "no data"
                with self.subTest(line=line):
                    self.assertEqual(judged(key, {**pulls_of(key), "wipe": pulls})["G8"].verdict, both)
                    self.assertEqual(judged(key, {**pulls_of(key), "wipe": pulls[:2]})["G8"].verdict, one)
                    self.assertEqual({*fields}, {x.split("=")[0] for x in end_line(key, 1, boss).split()[1:]})


class RunnerTest(RunHarness):
    """The runner reads them from the kept log of the very boot, by the instance that the native reported."""

    def setUp(self):
        super().setUp()
        self.edit = lambda session, lines: lines
        self.logged = []

    def server_log(self, session, entered):
        self.entered = entered
        return self.edit(session, boot_log("brc", entered))

    def play(self, **options):
        report = stim.run(self.layout, replace(brc_stim.DUNGEON, **options), log=self.logged.append)
        on_disk = json.loads((Path(report["out"]) / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(on_disk.get("instances"), report.get("instances"))
        return report

    def bars(self, report):
        return {gate["name"]: gate["verdict"] for gate in report["gates"]}

    def read(self, report):
        """What is kept of each stimulus's instance, by its name and argument."""
        kept = report.get("instances") or {}
        return {case["name"] + (f"-{case['arg']}" if case["arg"] else ""): kept.get(case["token"])
                for case in report["stimuli"]}

    def no_error(self, report):
        self.assertEqual([key for key in ("error", "verdict_error", "logs_error", "shutdown_error") if key in report], [])

    def test_each_stimulus_s_ends_reach_its_judge_and_stand_in_the_report(self):
        report = self.play()
        self.assertTrue(report["ok"], report)
        read = self.read(report)
        self.assertEqual(read["wipe"], dict(pulls=opened("brc", 1, "obsidius"), shows=[]))
        self.assertEqual(read["quickkill-corla"], dict(pulls=opened("brc", 3, "corla"), shows=[]))
        self.assertEqual(read["restart-prep"], dict(pulls=opened("brc", INSTANCE), shows=[]))
        self.assertEqual(read[f"restart-{INSTANCE}"], dict(pulls=opened("brc", INSTANCE, "obsidius"), shows=[]))
        self.assertEqual([[*case] for case in report["stimuli"]], [["name", "arg", "token", "observation"]] * 9)

    def test_a_missing_end_line_takes_its_own_gate_s_data_and_nothing_else(self):
        for session, line, gate in (("before-restart", end_line("brc", 1, "obsidius"), "G8"),
                                    ("before-restart", end_line("brc", 4, "karsh"), "G9"),
                                    ("after-restart", end_line("brc", INSTANCE, "obsidius"), "G8")):
            with self.subTest(session, line=line):
                self.setUp()
                self.edit = lambda at, lines: [x for x in lines if at != session or x != line]
                report = self.play()
                self.assertEqual(self.bars(report), {"G8": "pass", "G9": "pass", "C8": "pass"} | {gate: "no data"})
                self.assertFalse(report["ok"])
                self.no_error(report)
                self.doCleanups()

    def test_blackrock_s_wipe_keeps_both_ends_where_the_observer_saw_both(self):
        """A damaged one reaches the judge too, and G8 has no data for it."""
        alone, left = end_line("brc", 1, "obsidius"), end_line("brc", 1, "obsidius", 2)
        wiped = end_line("brc", 1, "obsidius", 1, "wipe")
        for ends, want in (((wiped, left), "pass"), ((wiped[:-6], left), "no data"), ((wiped[:-6], alone), "no data"),
                           ((wiped, left[:-6]), "no data"), ((wiped,), "no data"), ((left,), "no data")):
            with self.subTest(ends=ends):
                self.setUp()
                self.edit = lambda session, lines, ends=ends: [y for x in lines for y in (ends if x == alone else [x])]
                report = self.play()
                self.assertEqual(self.read(report)["wipe"]["pulls"], [OPENS["brc"].format(1), *ends])
                self.assertEqual(self.bars(report), {"G8": want, "G9": "pass", "C8": "pass"})
                self.no_error(report)
                self.doCleanups()

    def test_a_log_that_is_not_there_or_can_t_be_read_takes_the_data_of_its_boot_s_stimuli(self):
        def locked(session, lines):
            (Path(self.data_of(session)) / "Server.log").mkdir()

        for session, lost in (("before-restart", {"G8", "G9", "C8"}), ("after-restart", {"G8"})):
            for how in ("not there", "locked"):
                with self.subTest(session, how=how):
                    self.setUp()
                    self.edit = lambda at, lines: (lines if at != session else locked(at, lines) if how == "locked"
                                                   else None)
                    report = self.play()
                    self.assertEqual(self.bars(report), dict.fromkeys(("G8", "G9", "C8"), "pass")
                                     | dict.fromkeys(lost, "no data"))
                    self.no_error(report)
                    read = self.read(report)
                    unread = {name for name, said in read.items() if said and "unread" in said}
                    self.assertEqual(unread, {f"restart-{INSTANCE}"} if session == "after-restart"
                                     else {*read} - {f"restart-{INSTANCE}"})
                    self.assertTrue(any("Server.log" in line for line in self.logged), self.logged)
                    self.doCleanups()

    def data_of(self, session):
        return max((self.layout.data / "runs").glob(f"*/{session}"), key=lambda path: path.stat().st_mtime_ns)

    def test_an_instance_whose_lines_are_no_whole_span_is_not_read(self):
        mech = "dojo_brc_mech instance=1"
        first = OPENS["brc"].format(1)
        for how, edit in (("no first line", lambda lines: [x for x in lines if x != first]),
                          ("no last line", lambda lines: [x for x in lines if x != mech]),
                          ("two last lines", lambda lines: [y for x in lines for y in ([x, x] if x == mech else [x])]),
                          ("another inside", lambda lines: [y for x in lines for y in (
                              [x, OPENS["brc"].format(99)] if x == first else [x])]),
                          ("a last line of nobody", lambda lines: [y for x in lines for y in (
                              [x, "dojo_brc_mech instance=?"] if x == first else [x])]),
                          ("twice", lambda lines: [*lines, *whole("brc", 1, "obsidius", "obsidius")])):
            with self.subTest(how):
                self.setUp()
                self.edit = lambda session, lines, edit=edit: edit(lines) if session == "before-restart" else lines
                report = self.play()
                self.assertEqual(self.bars(report)["G8"], "no data")
                self.assertIn("unread", self.read(report)["wipe"] or {})
                self.no_error(report)
                self.doCleanups()

    def test_an_instance_that_two_stimuli_of_a_boot_name_is_nobody_s(self):
        """Whether the log has two spans of it, or one with the pulls of both."""
        one = whole("brc", 3, "corla", "karsh")
        for how in ("two spans", "one span"):
            with self.subTest(how):
                self.setUp()
                self.native.facts = {"quickkill karsh": {"instance": 3}, "restart-prep": {"instance": INSTANCE}}
                if how == "one span":
                    self.edit = lambda session, lines: lines if session != "before-restart" else [
                        *(x for x in lines if "instance=3 " not in f"{x} "), *one]
                report = self.play()
                self.assertEqual(self.bars(report), {"G8": "pass", "G9": "no data", "C8": "pass"})
                read = self.read(report)
                self.assertEqual([name for name, said in read.items() if said and "unread" in said],
                                 ["quickkill-corla", "quickkill-karsh"])
                self.doCleanups()

    def test_a_stimulus_without_its_instance_is_not_read(self):
        for facts in ({}, {"instance": None}, {"instance": 0}, {"instance": -1}, {"instance": True}, {"instance": "7"},
                      {"instance": 77}):
            with self.subTest(facts=facts):
                self.setUp()
                self.native.facts = {"puppy": facts, "restart-prep": {"instance": INSTANCE}}
                self.edit = lambda session, lines: [x for x in lines if "instance=77" not in x]
                report = self.play()
                self.assertEqual(self.bars(report), {"G8": "pass", "G9": "pass", "C8": "no data"})
                self.assertIn("unread", self.read(report)["puppy"] or {})
                self.no_error(report)
                self.doCleanups()

    def test_a_reader_that_raises_never_costs_the_receipt(self):
        with patch.object(runs, "spans", side_effect=ValueError("x")):
            report = self.play()
        self.assertEqual(self.bars(report), dict.fromkeys(("G8", "G9", "C8"), "no data"))
        self.no_error(report)
        self.assertTrue(report["stopped"])

    def test_the_lines_that_show_a_counter_are_kept_whole_ones_alone(self):
        """In the instance's own span: the mech line that ends it, and Rom'ogg's line."""
        def mech(n, **counts):
            return brc_runs.mech_line({**brc_runs.GOOD_MECH, **counts}).replace("dojo_brc_mech ",
                                                                                f"dojo_brc_mech instance={n} ")
        rises, romogg = mech(2, skull_hits=3), brc_runs.ROMOGG.replace("instance=1 ", "instance=2 ")
        nothing = mech(2, zealot_unbeamed_s_max=0, flicker_max_10s=0)
        for name, line, want in (("whole", rises, [rises]), ("nothing above 0", nothing, []),
                                 ("glued", rises + " x", []), ("cut", rises.rsplit(" ", 1)[0] + " raz_near_sam", [])):
            with self.subTest(name):
                self.setUp()
                self.edit = lambda session, lines, line=line: [
                    y for x in lines for y in ([romogg, line] if x == "dojo_brc_mech instance=2" else [x])]
                report = self.play()
                self.assertEqual((self.read(report)["quickkill-romogg"] or {}).get("shows"), [romogg, *want])
                self.assertEqual((self.read(report)["wipe"] or {}).get("shows"), [])
                self.doCleanups()

    def test_a_dungeon_without_such_lines_reads_none(self):
        report = self.play(**({"instance": None} if hasattr(brc_stim.DUNGEON, "instance") else {}))
        self.assertNotIn("instances", report)
        self.assertEqual(self.bars(report), dict.fromkeys(("G8", "G9", "C8"), "no data"))


class KeptTest(unittest.TestCase):
    """What stim.read_instances keeps of a boot's log."""

    def read(self, lines, own=None, **case):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        (folder / "boot").mkdir()
        (folder / "boot" / "Server.log").write_text("\n".join(lines) + "\n", encoding="utf-8")
        cases = [dict(name="wipe", token="t", observation=dict(facts=dict(instance=1)), **case)]
        return stim.read_instances(folder, [("boot", 0)], cases, own or brc.INSTANCE)

    def test_a_void_or_refused_stimulus_has_nothing(self):
        lines = whole("brc", 1, "obsidius", "obsidius")
        self.assertEqual([*self.read(lines)], ["t"])
        for case in (dict(void="its span is broken"), dict(refused="busy")):
            with self.subTest(case):
                self.assertEqual(self.read(lines, **case), {})

    def test_without_an_end_line_of_its_own_only_the_first_is_kept(self):
        lines = whole("brc", 1, "obsidius", "obsidius")
        self.assertEqual(self.read(lines, replace(brc.INSTANCE, end=""))["t"]["pulls"], lines[:1])

    def test_a_line_that_shows_nothing_more_than_those_before_it_is_not_kept(self):
        def mech(**counts):
            return self.mech_line(**{**dict.fromkeys(brc.COUNTERS, 0), **counts})
        for shown, kept in (((dict(skull_hits=2), dict(skull_hits=2)), 1), ((dict(skull_hits=2), dict(skull_hits=1)), 1),
                            ((dict(skull_hits=1), dict(skull_hits=2)), 2),
                            ((dict(skull_hits=2), dict(skull_hits=1, stall_samples=1)), 2)):
            with self.subTest(shown=shown):
                own = replace(brc.INSTANCE, tags=("dojo_brc_pool", "dojo_brc_last"))
                lines = [mech(**counts) for counts in shown]
                read = self.read([OPENS["brc"].format(1), *lines, "dojo_brc_last instance=1"], own)["t"]
                self.assertEqual(read["shows"], lines[:kept])

    @staticmethod
    def mech_line(**counts):
        line = brc_runs.mech_line({**brc_runs.GOOD_MECH, **counts})
        return line.replace("dojo_brc_mech ", "dojo_brc_mech instance=1 ")


class ProofTest(unittest.TestCase):
    """Gate rule H: the lines of a stimulus's instance show that a counter counts, and nothing else."""

    @staticmethod
    def mech(module, key, base, **counts):
        line = module.mech_line({**base, **counts})
        return line if " instance=" in line else line.replace(f"dojo_{key}_mech ", f"dojo_{key}_mech instance=7 ")

    def cases(self):
        """(dungeon, counter, its gates, the sets without it, a line that shows it, one that doesn't)"""
        for count, name in tott_runs.FloorsTest.BUILD:
            one = "0.10" if count == "absorb_heal_pct" else 1
            kw = tott_runs.FloorsTest().zero(count)
            yield ("tott", count, {name}, dict(a=kw["set_82"], b=kw["set_80"]),
                   *(self.mech(tott_runs, "tott", {**tott_runs.GOOD_MECH, **tott_runs.SHOWN}, **{count: value})
                     for value in (one, 0)))
        for label, (name, spells) in tjs_runs.HitShownTest.ROWS.items():
            quiet = tjs_runs.HitShownTest.without(*spells)
            kw = dict(a=tjs_runs.set_a(hits=quiet), b=tjs_runs.set_b(hits=quiet))
            for spell in spells:
                yield "tjs", label, {name}, kw, tjs_runs.HitShownTest.hit(spell), tjs_runs.HitShownTest.hit(12345)
        for spell, count in sc_runs.FloorsTest.SPELLS.items():
            kw = {k: v for k, v in sc_runs.FloorsTest().zero(count).items() if k != "stimuli"}
            yield ("sc", count, {"G7"}, kw,
                   *(self.mech(sc_runs, "sc", sc_runs.MECH, **{count: value}) for value in (1, 0)))
            yield "sc", count, {"G7"}, kw, sc_runs.hit(spell), sc_runs.hit(12345)
        kw = {k: v for k, v in sc_runs.FloorsTest().zero("fol_deaths").items() if k != "stimuli"}
        yield ("sc", "fol_deaths", {"C4"}, kw,
               *(self.mech(sc_runs, "sc", sc_runs.MECH, fol_deaths=value) for value in (1, 0)))
        for count, names in brc_runs.FloorsTest.BUILD.items():
            kw = brc_runs.FloorsTest().zero(count)
            yield ("brc", count, names, dict(a=kw["set_82"], b=kw["set_80"]),
                   *(self.mech(brc_runs, "brc", brc_runs.GOOD_MECH, **{count: value}) for value in (2, 0)))

    def judge(self, key, sides, named=(), pulls=()):
        judge = {"brc": brc.judge, "tott": tott.judge, "tjs": tjs.judge, "sc": stonecore.judge}[key]
        self.assertIn("named", inspect.signature(judge).parameters, f"{key}: its judge takes no named line")
        module = {"brc": brc_runs, "tott": tott_runs, "tjs": tjs_runs, "sc": sc_runs}[key]
        stimuli = sc_runs.clean() if key == "sc" else told(key, GOOD[key]())
        stimuli["wipe"] = [*stimuli["wipe"], *pulls]
        more = {} if key == "brc" else dict(counts=module.COUNTS)
        more |= dict(items=sc_runs.INSTALLED) if key == "sc" else {}
        return {g.name: g for g in judge(*sides.values(), stimuli, module.BOOT, module.IDS, **more, named=named)}

    def test_one_whole_line_is_the_proof_and_changes_no_other_bar(self):
        seen = Counter()
        for key, count, names, sides, line, _ in self.cases():
            with self.subTest(key, count=count, line=line[:40]):
                without, bars = self.judge(key, sides), self.judge(key, sides, [line])
                for name in names:
                    self.assertEqual((without[name].verdict, bars[name].verdict), ("no data", "pass"), bars[name].detail)
                self.assertEqual({k: v for k, v in bars.items() if k not in names},
                                 {k: v for k, v in without.items() if k not in names})
                seen[key] += 1
        self.assertEqual({*seen}, {"brc", "tott", "tjs", "sc"})

    def test_a_count_at_0_everywhere_and_a_line_that_is_not_whole_prove_nothing(self):
        for key, count, names, sides, line, nothing in self.cases():
            for said in (nothing, line + " x", "x " + line, line.rsplit(" ", 1)[0], line + " " + line,
                         line.replace("=", "=?", 2)):
                with self.subTest(key, count=count, said=said[:60]):
                    bars = self.judge(key, sides, [said])
                    self.assertEqual({bars[name].verdict for name in names}, {"no data"})

    def test_a_line_glued_to_one_of_the_pulls_proves_nothing(self):
        """Review of #904, I1: the runner hands the pulls to the judge among the stimulus's own lines, a first or an end
        line that lost its newline to the line behind it too."""
        for key, count, names, sides, line, _ in self.cases():
            boss = {"brc": "obsidius", "tott": "ozumat", "tjs": "liu"}.get(key)
            for before in (OPENS[key].format(7), *([end_line(key, 7, boss)] if boss else [])):
                with self.subTest(key, count=count, before=before[:14], line=line[:12]):
                    bars = self.judge(key, sides, pulls=[f"{before} {line}"])
                    self.assertEqual({bars[name].verdict for name in names}, {"no data"})

    def test_the_glued_lines_that_the_runner_keeps_prove_nothing(self):
        """The two courses of that review, from the boot's log on: Blackrock's and the Throne's last end line and the
        mech line that closes the span, and the Stonecore's first line and a hit's, which no gate asks for."""
        for key, count, names, sides, line, _ in self.cases():
            boss = {"brc": "obsidius", "tott": "ozumat"}.get(key)
            if key == "tjs" or key == "sc" and "_hit " not in line:
                continue
            first = OPENS[key].format(7)
            log = ([first, f"{end_line(key, 7, boss)} {line}"] if boss else
                   [f"{first} {line}", "dojo_sc_mech instance=7"])
            with self.subTest(key, count=count):
                folder = Path(tempfile.mkdtemp())
                self.addCleanup(shutil.rmtree, folder)
                (folder / "boot").mkdir()
                (folder / "boot" / "Server.log").write_text("\n".join(log) + "\n", encoding="utf-8")
                case = dict(name="wipe", token="t", observation=dict(lines=[], facts=dict(instance=7)))
                kept = stim.read_instances(folder, [("boot", 0)], [case], DUNGEONS[key].instance)
                self.assertEqual(kept, {"t": dict(pulls=log if boss else log[:1], shows=[])})
                bars = self.judge(key, sides, pulls=stim.stimuli_of([case], kept)["wipe"])
                self.assertEqual({bars[name].verdict for name in names}, {"no data"})

    def test_a_glued_line_of_s9_doesn_t_show_azil_s_evades(self):
        sides = {k: v for k, v in sc_runs.FloorsTest().zero("azil_evades").items() if k != "stimuli"}
        s9, = sc_runs.clean()["azil-evade"]
        for lines, want in (([s9], "pass"), ([OPENS["sc"].format(7) + " " + s9], "no data"), ([s9 + " x"], "no data"),
                            ([s9, "x " + s9], "no data")):
            with self.subTest(lines=lines):
                gate = {g.name: g for g in stonecore.judge(*sides.values(), sc_runs.clean() | {"azil-evade": lines},
                                                           sc_runs.BOOT, sc_runs.IDS, sc_runs.COUNTS,
                                                           sc_runs.INSTALLED)}["C9"]
                self.assertEqual(gate.verdict, want, gate.detail)

    def test_what_a_table_keeps_of_a_line_is_what_its_judge_takes(self):
        for key, count, _, _, line, nothing in self.cases():
            own = getattr(DUNGEONS[key], "instance", None)
            with self.subTest(key, count=count, line=line[:40]):
                self.assertIsNotNone(own)
                self.assertIn(count, own.shows(line))
                self.assertGreater(own.shows(line)[count], 0)
                self.assertNotIn(count, own.shows(nothing))
                for said in ("", "x", line + " x", "x " + line, line + " " + line, line.rsplit(" ", 1)[0],
                             OPENS[key].format(3), f"dojo_{key}_end instance=3"):
                    self.assertEqual(own.shows(said), {})

    def test_c6_s_dry_floor_may_come_from_a_stimulus_too(self):
        """Its two proofs: a hit of the waters, and one of a spell of Mari's on dry floor."""
        hits = tuple(h.replace("floor_band=dry", "floor_band=lower") for h in tjs_runs.HITS)
        sides = dict(a=tjs_runs.set_a(hits=hits), b=tjs_runs.set_b(hits=hits))
        hit = tjs_runs.HitShownTest.hit
        self.assertEqual(self.judge("tjs", sides)["C6"].verdict, "no data")
        for spell, boss in tjs.HIT_SPELLS.items():
            for band in tjs_runs.HitShownTest.BANDS:
                with self.subTest(spell=spell, band=band):
                    proof = boss == "mari" and band == "dry"
                    self.assertEqual(self.judge("tjs", sides, [hit(spell, band)])["C6"].verdict,
                                     "pass" if proof else "no data")
                    self.assertEqual("dry floor in Mari's room" in tjs.INSTANCE.shows(hit(spell, band)), proof)

    def test_the_tank_s_own_sand_blast_or_slam_proves_nothing(self):
        """Their counts leave the tank's hits out, so his own don't show that they rise."""
        for spell, count in sc_runs.FloorsTest.SPELLS.items():
            sides = {k: v for k, v in sc_runs.FloorsTest().zero(count).items() if k != "stimuli"}
            hit, proof = sc_runs.hit(spell, "tank"), spell not in stonecore.NON_TANKS
            with self.subTest(spell=spell):
                self.assertEqual(self.judge("sc", sides, [hit])["G7"].verdict, "pass" if proof else "no data")
                self.assertEqual(bool(stonecore.INSTANCE.shows(hit)), proof)

    def test_azil_s_evade_is_named_and_c9_still_asks_for_s9_itself(self):
        line = self.mech(sc_runs, "sc", sc_runs.MECH, azil_evades=1)
        self.assertEqual(stonecore.INSTANCE.shows(line).get("azil_evades"), 1)
        sides = {k: v for k, v in sc_runs.FloorsTest().zero("azil_evades").items() if k != "stimuli"}
        stimuli = sc_runs.clean() | {"azil-evade": []}
        bars = {g.name: g for g in stonecore.judge(*sides.values(), stimuli, sc_runs.BOOT, sc_runs.IDS, sc_runs.COUNTS,
                                                   sc_runs.INSTALLED, named=[line])}
        self.assertEqual(bars["C9"].verdict, "no data", bars["C9"].detail)

    def test_a_proof_never_hides_a_fail(self):
        for key, bad in (("tott", dict(geyser_hits=1)), ("sc", dict(ozr_shatter_hits=1)), ("brc", dict(skull_hits=1))):
            module = {"tott": tott_runs, "sc": sc_runs, "brc": brc_runs}[key]
            if key == "sc":
                sides = dict(a=sc_runs.set_a(mech=bad), b=sc_runs.set_b(), c=sc_runs.clear_83())
            else:
                sides = dict(a=[module.run(mech=bad) for _ in range(10)], b=module.five())
            loud = self.mech(module, key, {"tott": tott_runs.GOOD_MECH, "sc": sc_runs.MECH, "brc": brc_runs.GOOD_MECH}[key],
                             **bad)
            with self.subTest(key):
                self.assertEqual(self.judge(key, sides, [loud])["G7"].verdict, "fail")


if __name__ == "__main__":
    unittest.main()
