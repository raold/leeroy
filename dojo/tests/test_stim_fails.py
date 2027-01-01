"""A set run's judgment over every stimulus run of its build (PM, 2026-12-24): the passes come from one report, the
newest sound one's or the one the run already has, and a failing line of any other run, finished or not, older or newer,
fails its gate until there is a new build."""

import dataclasses
import itertools
import json
import os
import re
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import test_brc_judge
import test_sets
import test_stim_instances
import test_stonecore_judge
import test_tjs_judge
import test_tott_judge
import test_vortex_pinnacle_judge
from instance_lines import pulls_of
from leeroy_dojo.realm import brc, brc_stim, cli, gates, sets, stonecore, tjs, tjs_stim, tott_stim, vortex_pinnacle
from leeroy_dojo.realm.layout import LayoutError

# S5 writes the xp lines, and restart-prep none.
GOOD = {name: lines for name, lines in test_brc_judge.STIMULI.items() if name != "xp"} | {"restart-prep": []}
G8_FAIL = dict(wipe=["dojo_brc_stim name=wipe obsidius_attackable=0 engaged=0 forced=1"])
C8_FAIL = dict(puppy=["dojo_brc_stim name=puppy beauty_out=0 pulls=2"])
ENDINGS = ("whole", "error", "killed", "cut short")
LOST = ("voided by the log", "killed", "logs locked")  # how a stimulus is left whose lines no judge reads
UNREAD = ("The report.json on disk is out of date; nobody could judge some stimuli of its build, or has cleared their "
          "runs: ")
SOUND = "20261222_100000-brc-stim-sound"
G9_FAIL = "dojo_brc_stim name=quickkill boss=corla auras_left=2"
# Of the other judges with stimuli: each verdict that a line can fail, the text in the first clean
# line of that stimulus that holds it, and what stands there instead.
FAILING = {
    "tjs": (tjs, test_tjs_judge.clean(), {
        "G7-S7": ("s7", "ultimate_ms=1200", "ultimate_ms=999999"), "G7-S5": ("figments", "living=5", "living=1"),
        "G8": ("wipe", "phase3=1", "phase3=0"),
        "G9": ("quickkill", "auras_left= casters=", "auras_left=106653 casters=56448"),
        "G11": ("entrance", "arrived=1", "arrived=0"), "C1-S2": ("restart", "twin_open=1", "twin_open=0"),
        "C2-S2": ("restart", "liu_ms=4000", "liu_ms=999999"), "C4-S5": ("figments", "living=4", "living=1"),
        "C8-S5": ("figments", "touch_holders_max=1", "touch_holders_max=0"),
        "C1-S4": ("lorewalker-wipe", "scroll_backs=1", "scroll_backs=0")}),
    "stonecore": (stonecore, test_stonecore_judge.clean(), {
        "G8": ("wipe", "back_ms=21000", "back_ms=40001"),
        "G9": ("quickkill", "auras_left= casters=", "auras_left=82415 casters=43438"),
        "G11": ("restart", "boss_dist=1.20", "boss_dist=5.01"),
        "C2b": ("softlock", "slab_moved_before=0", "slab_moved_before=1"),
        "C5b": ("azil-wipe", "followers_gone_ms=6000", "followers_gone_ms=10001"),
        "C7": ("teleport", "in_room=4", "in_room=0"), "C9-S8": ("azil-wipe", "evades=0", "evades=1")}),
    "vortex_pinnacle": (vortex_pinnacle, test_vortex_pinnacle_judge.clean(), {
        "G8": ("wipe", "back_ms=21000", "back_ms=999999"),
        "G9": ("quickkill", "auras_left=", f"auras_left={vortex_pinnacle.PLAYER_AURAS['ertan'][0][0]}"),
        "G11": ("restart", "dist=0.80", "dist=999.00"), "C3": ("gale", "caught_ms=3000", "caught_ms=999999"),
        "C4": ("reentry", "on_c=5", "on_c=0"), "C9": ("followers", "first_ports=0", "first_ports=1")}),
}
# S9 only proves that a count can rise. The Pinnacle's C2 fails on S10's own clean lines, each judged by itself, which
# the table that brings its sets has to repair: such a line shows nothing beside a damaged one yet.
NO_LINE = {"tjs": set(), "stonecore": {"C9-S9"}, "vortex_pinnacle": {"C2"}}


def built(overlay="dungeon-gate", commit="c1", binary="b1"):
    """A run's `source` as basis.read gives it: the layout, the configs, the judge and the rows beside the build."""
    return dict(revisions=dict(source=commit, core="c0"), worldserver_sha256=binary, layout_sha256=overlay,
                configs={"worldserver.conf": overlay}, judge=commit,
                rows_sha256=sets.basis.digest(test_sets.ROWS))


# SetsTest's realm, runner and helpers without its tests, which a subclass would run again.
Fixture = type("Fixture", (unittest.TestCase,), {name: value for name, value in vars(test_sets.SetsTest).items()
                                                 if not name.startswith("test_")})


class StimFailsTest(Fixture):
    def setUp(self):
        super().setUp()
        self.table = dataclasses.replace(self.table, judge=self.every_gate, stim_gates=brc.stimulus_gates)

    def every_gate(self, a, b, stimuli, boots, load_ids):
        """Passes every gate, so that what reads otherwise in the report is the runner's doing."""
        self.judged.append(dict(stimuli=stimuli))
        return [gates.Gate(name, "pass", "judged") for name in brc.ORDER]

    def put(self, at, name, ending="whole", lines=None, void=False, unreadable=False, pulls=None, **extra):
        """A stimulus run of `at` o'clock, whose files say so too: finished, ended with an error, killed before its
        report, or killed as it wrote it. Its lines are good ones but for `lines`; a stimulus of None never ran. Its
        instances show every pull's end but for `pulls`; False is a report from before they were read."""
        folder = self.root / "data/runs" / f"20261222_{at:02}0000-brc-stim-{name}"
        cases = [dict(name=stimulus, token=stimulus, observation=dict(lines=said, cleanup=True))
                 for stimulus, said in {**GOOD, **(lines or {})}.items() if said is not None]
        its = {stimulus: dict(pulls=said, shows=[]) for stimulus, said in {**pulls_of("brc"), **(pulls or {})}.items()}
        extra |= {} if pulls is False else dict(instances=its)
        self.stim(f"20261222_{at:02}0000", name, stimuli=cases, **extra,
                  **(dict(error="RA timed out") if ending == "error" else {}))
        report = folder / "report.json"
        text = report.read_text(encoding="utf-8")
        if ending in ("killed", "cut short"):
            (folder / "progress.json").write_text(text, encoding="utf-8")
            report.write_text(text[:40], encoding="utf-8")
        if ending == "killed":
            report.unlink()
        if void or unreadable:
            self.note_stim(folder.name, unreadable=unreadable)
        for path in folder.iterdir():
            os.utime(path, (1.7e9 + at, 1.7e9 + at))
        return folder.name

    def rejudged(self, out):
        return sets.rejudge(self.layout, self.table, out)

    def failed(self, report):
        return {name: detail for name, (verdict, detail) in self.verdicts(report).items() if verdict == "fail"}

    def test_a_failing_line_of_any_stimulus_run_of_the_build_fails_its_gate(self):
        """Finished or not, older or newer than the run the judge read, and also once a set run has its report."""
        for ending in ENDINGS:
            for at in (9, 11):
                for kept in (False, True):
                    with self.subTest(ending=ending, at=at, kept=kept):
                        self.setUp()
                        if kept:
                            self.put(10, "sound")
                        out = self.run_sets()["out"]
                        if not kept:
                            self.put(10, "sound")
                        bad = self.put(at, "bad", ending, G8_FAIL)
                        report = self.rejudged(out)
                        self.assertEqual(list(self.failed(report)), ["G8"], self.verdicts(report))
                        self.assertIn(bad, self.failed(report)["G8"])
                        self.assertFalse(report["ok"])
                        self.assertEqual({verdict for name, (verdict, _) in self.verdicts(report).items()
                                          if name != "G8"}, {"pass"})
                        if kept or at == 9:
                            self.assertEqual(report["stimuli_report"], SOUND)
                        elif ending == "whole":
                            self.assertEqual(report["stimuli_report"], bad)
                        else:
                            self.assertRegex(report["stimuli_report"], f"^none found: .*{bad}")
                        self.put(12, "later")  # a later sound run clears nothing
                        self.assertEqual(list(self.failed(self.rejudged(out))), ["G8"])

    def test_a_failing_line_counts_though_its_run_never_came_to_the_stimuli_after_it(self):
        """Review of #807, I1: Blackrock's G8 and G9 read a failing line as no data when another stimulus or boss had
        none, so that a later sound run passed them."""
        good, later = GOOD["quickkill"], dict(puppy=None, restart=None)
        for ending in ENDINGS:
            for gate, lines in (("G8", {**G8_FAIL, **later, "quickkill": None}),  # the wipe failed, no restart after it
                                ("G9", {**later, "quickkill": [good[0], G9_FAIL]}),  # an aura left, three bosses to go
                                ("G9", dict(quickkill=[good[0], G9_FAIL, *good[3:]]))):  # one boss without a line
                with self.subTest(ending=ending, gate=gate, lines=lines):
                    self.setUp()
                    out = self.run_sets()["out"]
                    bad = self.put(9, "bad", ending, lines)
                    self.put(10, "sound")
                    with self.assertRaisesRegex(LayoutError, f"{bad}: {gate} .*only a new build"):
                        self.run_sets()
                    report = self.rejudged(out)
                    self.assertEqual(list(self.failed(report)), [gate])
                    self.assertEqual(list(report["attempts"][0]["failing"]), [gate])

    def test_another_configuration_of_the_same_build_clears_no_failing_line(self):
        """Review of #807, I2 (PM, 2026-12-24): a failing line stands for the commits, whatever overlay, layout or
        config the runs had. For the passes the whole source counts, so a run under another is none."""
        traced = built("dungeon-gate-pulltrace")
        for ending in ENDINGS:
            with self.subTest(ending=ending):
                self.setUp()
                self.source = traced
                self.put(10, "sound", source=traced)
                out = self.run_sets()["out"]
                bad = self.put(9, "bad", ending, G8_FAIL, source=built())
                with self.assertRaisesRegex(LayoutError, f"{bad}: G8 .*only a new build"):
                    self.run_sets()
                report = self.rejudged(out)
                self.assertEqual((list(self.failed(report)), report["stimuli_report"]), (["G8"], SOUND))
                [listed, sound] = report["attempts"]
                self.assertEqual((listed["folder"], list(listed["failing"])), (bad, ["G8"]))
                self.assertEqual(listed.get("differs"), ["configs", "layout"])
                self.assertNotIn("differs", sound)

    def test_the_same_commits_built_again_clear_no_failing_line(self):
        """PM, 2026-12-24: another binary's hash is no new build, or building again without a change would clear the
        line. The passes still belong to the whole source, so the binary built again needs stimuli of its own."""
        again = built(binary="b2")
        for ending in ENDINGS:
            with self.subTest(ending=ending):
                self.setUp()
                self.source = again
                out = self.run_sets()["out"]
                bad = self.put(9, "bad", ending, G8_FAIL, source=built())
                self.put(10, "before", source=built())
                self.assertRegex(self.rejudged(out)["stimuli_report"], "^none found: no dojo-brc-stim report")
                sound = self.put(11, "sound", source=again)
                with self.assertRaisesRegex(LayoutError, f"{bad}: G8 .*only a new build"):
                    self.run_sets()
                report = self.rejudged(out)
                self.assertEqual((list(self.failed(report)), report["stimuli_report"]), (["G8"], sound))
                self.assertEqual([a.get("differs") for a in report["attempts"]], [["binary"], ["binary"], None])
                core = built()
                core["revisions"]["core"] = "c1"
                for at, new in ((12, built(commit="c2")), (13, core)):
                    self.source = new
                    self.put(at, "new", source=new)
                    self.assertTrue(self.run_sets()["ok"])

    def test_a_run_under_another_configuration_gives_no_pass_and_holds_nothing(self):
        for ending in ENDINGS:
            with self.subTest(ending=ending):
                self.setUp()
                self.source = built()
                other = self.put(11, "other", ending, source=built("dungeon-gate-pulltrace"))
                report = self.run_sets()
                self.assertRegex(report["stimuli_report"], "^none found: no dojo-brc-stim report")
                self.put(10, "sound", source=built())
                report = self.run_sets()
                self.assertEqual((report["ok"], report["stimuli_report"]), (True, SOUND))
                self.assertEqual([a["folder"] for a in report["attempts"] if a.get("differs")], [other])

    def test_a_failing_line_beside_a_damaged_one_is_found(self):
        """Review of #807, m2: one line that can't be read makes its whole stimulus unread for the judge."""
        cut = "dojo_brc_stim name=wipe obsidius_attackable=1"
        for ending in ENDINGS:
            for gate, lines in (("G8", dict(wipe=[*G8_FAIL["wipe"], cut])), ("G8", dict(wipe=[cut, *G8_FAIL["wipe"]])),
                                ("G9", dict(quickkill=[*GOOD["quickkill"], G9_FAIL, "dojo_brc_stim name=quickkill"])),
                                ("G8", dict(wipe=[*G8_FAIL["wipe"], 4]))):
                with self.subTest(ending=ending, gate=gate, lines=lines):
                    self.setUp()
                    out = self.run_sets()["out"]
                    bad = self.put(9, "bad", ending, lines)
                    self.put(10, "sound")
                    failed = self.failed(self.rejudged(out))
                    self.assertEqual(list(failed), [gate])
                    self.assertEqual(failed[gate].count(bad), 1)
                    with self.assertRaisesRegex(LayoutError, f"{bad}: {gate} .*only a new build"):
                        self.run_sets()
        self.setUp()  # a damaged line alone fails nothing, and in the run the judge reads it is no data
        self.put(9, "damaged", lines=dict(wipe=[*GOOD["wipe"], cut]))
        self.put(10, "sound")
        self.assertTrue(self.run_sets()["ok"])

    def test_a_failing_line_beside_a_damaged_one_is_found_in_the_throne_too(self):
        kills = test_tott_judge.STIMULI["quickkill"]
        aura = kills[0].replace("auras_left=0", "auras_left=1")
        for lines, want in (([aura, *kills[1:], "dojo_tott_stim name=quickkill boss="], ["G9"]),
                            ([*kills, "dojo_tott_stim name=quickkill boss="], [])):
            found = sets._failing_gates(sets.TABLES["tott"], [dict(name="quickkill", observation=dict(lines=lines))])
            self.assertEqual(list(found), want)

    def test_a_failing_line_beside_a_damaged_one_is_found_in_every_judge_with_stimuli(self):
        """#829's M3. Before their sets have a table too: the runner reads a judge's stimulus gates alone."""
        for key, (judge, clean, failing) in FAILING.items():
            table = SimpleNamespace(stim_gates=judge.stimulus_gates)
            self.assertEqual(set(failing) | NO_LINE[key], set(judge.STIM_GATES), key)
            for name, (stimulus, good, bad) in failing.items():
                with self.subTest(judge=key, gate=name):
                    lines = list(clean[stimulus])
                    at = next((n for n, line in enumerate(lines) if good in line), None)
                    self.assertIsNotNone(at, good)
                    tag = lines[at].split(" ")[0]
                    torn = f"{tag} name={stimulus} torn"
                    lines[at] = lines[at].replace(good, bad)
                    for said, want in ((lines, True), ([*lines, torn], True), ([torn, *lines], True),
                                       ([*clean[stimulus], torn], False)):
                        found = sets._failing_gates(table, [dict(name=stimulus, observation=dict(lines=said))])
                        self.assertEqual(name.partition("-")[0] in found, want, (said, found))

    def test_a_stimulus_that_cannot_be_read_hides_no_failing_one_after_it(self):
        failing = dict(name="wipe", observation=dict(lines=G8_FAIL["wipe"]))
        for broken in (3, dict(observation=dict(lines=["x"]))):
            with self.subTest(broken=broken):
                self.assertEqual(list(sets._failing_gates(sets.BRC, [broken, failing])), ["G8"])

    def test_a_failing_line_is_told_once_and_among_all_the_lines_of_its_stimulus(self):
        lines = [*GOOD["wipe"], *G8_FAIL["wipe"]]
        found = sets._failing_gates(sets.BRC, [dict(name="wipe", observation=dict(lines=lines))])
        self.assertEqual(found, {"G8": "wipe: attackable and engaged in 1/2, pulls forced 2; no restart stimulus"})

    def test_every_failed_run_counts_however_many_there_are(self):
        out = self.run_sets()["out"]
        first = self.put(8, "first", "error", G8_FAIL)
        second = self.put(9, "second", "killed", {**G8_FAIL, **C8_FAIL})
        self.put(10, "sound")
        failed = self.failed(self.rejudged(out))
        self.assertEqual(sorted(failed), ["C8", "G8"])
        self.assertIn(first, failed["G8"])
        self.assertIn(second, failed["G8"])
        self.assertIn(second, failed["C8"])
        self.assertNotIn(first, failed["C8"])

    def test_a_failing_half_bar_fails_the_gate_it_belongs_to_and_none_is_dropped(self):
        """A stimulus verdict named after its half (C8-S5) is the gate's, and one the judge has no gate for is added."""
        self.table = dataclasses.replace(self.table, stim_gates=lambda stimuli: [
            gates.Gate("C8-S5", "fail", "half"), gates.Gate("C99", "fail", "unknown"), gates.Gate("G9", "no data", "")])
        out = self.run_sets()["out"]
        self.put(10, "bad")
        self.assertEqual(sorted(self.failed(self.rejudged(out))), ["C8", "C99"])

    def test_every_table_s_stimulus_verdicts_belong_to_its_judge_s_gates(self):
        for key, table in sets.TABLES.items():
            with self.subTest(key=key):
                named = {gate.name.partition("-")[0] for gate in table.stim_gates({})}
                self.assertLessEqual(named, set(test_sets.ORDERS[key]))
                self.assertTrue(named)

    def test_a_failing_line_of_another_build_or_kind_changes_nothing(self):
        for ending in ENDINGS:
            for other in (dict(source="other"), dict(kind="dojo-tott-stim")):
                with self.subTest(ending=ending, **other):
                    self.setUp()
                    self.put(10, "sound")
                    self.put(11, "foreign", ending, G8_FAIL, **other)
                    report = self.run_sets()
                    self.assertEqual((report["ok"], report["stimuli_report"]), (True, SOUND))

    def test_no_set_starts_over_a_failing_line_until_there_is_a_new_build(self):
        """Nor a partial one, and a later sound stimulus run opens nothing. Refused before anything changes."""
        for ending in ENDINGS:
            for at in (9, 11):
                with self.subTest(ending=ending, at=at):
                    self.setUp()
                    self.put(10, "sound")
                    bad = self.put(at, "bad", ending, G8_FAIL)
                    self.put(12, "later")
                    before = sorted((self.root / "data/runs").iterdir())
                    for kw in ({}, dict(only=("A",)), dict(seeds={"A": 1})):
                        with self.assertRaisesRegex(LayoutError, f"{bad}.*G8.*only a new build"):
                            sets.run(self.layout, self.table, log=lambda _: None, **kw)
                    self.assertEqual((self.calls, sorted((self.root / "data/runs").iterdir())), ([], before))
                    self.source = test_sets.built("next")
                    self.put(13, "next", source="next")
                    self.assertTrue(self.run_sets()["ok"])

    def test_a_resume_over_a_failing_line_starts_nothing_though_the_run_has_its_report(self):
        self.put(10, "sound")
        out = self.run_killed(lambda: "tp-3" in self.dc.plans)
        for kept in (False, True):
            with self.subTest(kept=kept):
                if kept:
                    state = json.loads((out / "state.json").read_text(encoding="utf-8"))
                    state["judged_with"] = dict(stimuli_report=SOUND, stimuli=GOOD)
                    (out / "state.json").write_text(json.dumps(state), encoding="utf-8")
                bad = self.put(11, f"bad-{kept}", "error", G8_FAIL)
                report = self.run_sets(resume=out)
                self.assertRegex(report["paused"] or "", f"{bad}.*G8.*only a new build")
                self.assertEqual((self.seeds_started(), report["left"]), ([1, 2, 3], {"B": 2, "S5": 1}))

    def test_an_unsound_run_without_a_failing_line_blocks_until_a_later_sound_one(self):
        """No older report stands in for it and no set starts. A set run that has its report keeps it."""
        for ending in ("error", "killed", "cut short", "nothing"):
            with self.subTest(ending=ending):
                self.setUp()
                fresh = self.run_sets()["out"]
                self.put(10, "sound")
                has = self.run_sets()["out"]
                bad = self.put(11, "bad", ending)
                if ending == "nothing":  # killed before it wrote anything: its build is unknown, so it may be this one
                    (self.root / "data/runs" / bad / "report.json").unlink()
                report = self.rejudged(fresh)
                self.assertRegex(report["stimuli_report"], f"^none found: .*{bad}")
                self.assertNotIn("wipe", self.judged[-1]["stimuli"])
                self.assertNotIn("judged_with", self.state_of(report))
                self.assertEqual(self.rejudged(has)["stimuli_report"], SOUND)
                with self.assertRaisesRegex(LayoutError, f"{bad}.*start once the stimuli have run again"):
                    self.run_sets()
                later = self.put(12, "later")
                self.assertEqual(self.rejudged(fresh)["stimuli_report"], later)
                self.assertTrue(self.run_sets()["ok"])

    def test_a_killed_run_written_after_the_one_named_last_leaves_the_last_unknown(self):
        """The clock was set back between them. What it kept as it went says when it ran."""
        out = self.run_sets()["out"]
        killed = self.put(10, "killed", "killed")
        last = self.put(11, "last")
        os.utime(self.root / "data/runs" / killed / "progress.json", (1.7e9 + 12, 1.7e9 + 12))
        self.assertRegex(self.rejudged(out)["stimuli_report"], f"^none found: .*{killed} was written after {last}")

    def test_every_run_before_the_last_is_compared_by_its_time_and_not_only_the_one_before(self):
        out = self.run_sets()["out"]
        first = self.put(8, "first", "killed")
        self.put(10, "middle")
        last = self.put(11, "last")
        os.utime(self.root / "data/runs" / first / "progress.json", (1.7e9 + 12, 1.7e9 + 12))
        self.assertRegex(self.rejudged(out)["stimuli_report"], f"^none found: .*{first} was written after {last}")

    def test_a_last_run_named_ahead_of_the_clock_is_told_as_such(self):
        """Review of #807, m4: the clock was ahead when it ran. No new run is later by its name until the clock has
        passed it, so running the stimuli again would not help, and the refusal says so."""
        for ending in ("error", "killed", "nothing", "whole"):  # a whole one is sound, but another was written after it
            with self.subTest(ending=ending):
                self.setUp()
                ahead = self.put(13, "ahead", ending)  # the runner's clock reads 12:00
                if ending == "nothing":
                    (self.root / "data/runs" / ahead / "report.json").unlink()
                since = self.put(11, "since")
                os.utime(self.root / "data/runs" / since / "report.json", (1.7e9 + 14, 1.7e9 + 14))
                with self.assertRaises(LayoutError) as refused:
                    self.run_sets()
                self.assertRegex(str(refused.exception), f"{ahead} is named ahead of this PC's clock .20261222_120000.")
                self.assertNotIn("have run again", str(refused.exception))
                with patch.object(self.clock, "strftime", lambda fmt, *args: "20261222_140000"):
                    with self.assertRaisesRegex(LayoutError, f"{ahead}.*have run again"):
                        self.run_sets()

    def test_a_last_run_without_a_date_in_its_name_is_told_as_such(self):
        """A copy somebody left there. Neither the clock nor new stimuli would help."""
        for ending in ("whole", "error"):
            with self.subTest(ending=ending):
                self.setUp()
                old, name = self.put(9, "old", ending), "backup-brc-stim-old"
                (self.root / "data/runs" / old).rename(self.root / "data/runs" / name)
                self.put(10, "sound")
                with self.assertRaises(LayoutError) as refused:
                    self.run_sets()
                self.assertRegex(str(refused.exception), f"{name} begins with no date.*give it back its old name")
                for other in ("clock", "have run again", "out of runs"):  # its failing lines would go with it
                    self.assertNotIn(other, str(refused.exception))

    def test_a_run_without_a_date_that_new_ones_come_after_only_needs_a_new_one(self):
        """Second look at the unread lines, m7: such a name isn't the last for good."""
        for name in ("1-brc-stim-x", "20261222-brc-stim-x"):
            with self.subTest(name=name):
                self.setUp()
                old = self.put(9, "old", "error")
                (self.root / "data/runs" / old).rename(self.root / "data/runs" / name)
                with self.assertRaises(LayoutError) as refused:
                    self.run_sets()
                self.assertRegex(str(refused.exception), f"{name}: ended with error; .*have run again")
                self.assertNotIn("no date", str(refused.exception))
                self.put(10, "sound")
                self.assertTrue(self.run_sets()["ok"])

    def test_of_several_unsound_runs_the_last_is_the_one_asked_for_the_clock(self):
        self.put(11, "first", "error")
        ahead = self.put(13, "ahead", "error")
        with self.assertRaisesRegex(LayoutError, f"{ahead} is named ahead of this PC's clock"):
            self.run_sets()

    def test_a_run_dated_ahead_of_the_clock_is_told_as_such(self):
        """Review of #807, N2: the clock jumped ahead while it ran. Every run since is written before it, so the last
        one is not known, and running the stimuli again would not help until the clock has passed that time."""
        for ending in ("whole", "error", "killed"):
            for since in (None, "whole", "error"):
                with self.subTest(ending=ending, since=since):
                    self.setUp()
                    jumped = self.put(9, "jumped", ending)
                    dated = datetime(2026, 12, 22, 20).timestamp()  # the runner's clock reads 12:00
                    os.utime(self.root / "data/runs" / jumped / (
                        "progress.json" if ending == "killed" else "report.json"), (dated, dated))
                    for at in (10, 11) if since else ():
                        self.put(at, "since", since)
                    if ending == "whole" and not since:  # it is the last by its name too
                        self.assertTrue(self.run_sets()["ok"])
                        continue
                    with self.assertRaises(LayoutError) as refused:
                        self.run_sets()
                    self.assertRegex(str(refused.exception), f"{jumped} is dated 20261222_200000, ahead of this PC's "
                                                             "clock .20261222_120000.*check the clock")
                    self.assertNotIn("have run again", str(refused.exception))
                    with patch.object(self.clock, "strftime", lambda fmt, *args: "20261222_210000"):
                        with self.assertRaisesRegex(LayoutError, "have run again"):
                            self.run_sets()

    def test_a_guard_file_written_again_after_a_later_run_makes_no_held_run_the_last(self):
        """What a run without a report kept as it went says when it ended, before the guard's file does."""
        held = self.put(9, "held", "killed", void=True)
        self.put(10, "sound")
        os.utime(self.root / "data/runs" / held / "guard-void.json", (1.7e9 + 12, 1.7e9 + 12))
        self.assertTrue(self.run_sets()["ok"])

    def test_a_report_with_an_empty_build_or_kind_stops_nothing_but_itself(self):
        """Review of #807, m1: it raised, so that no set of any build started and none was judged. What a killed run
        kept is a person's to clear first (PM, 2026-12-25): without its build nobody knows whose lines those are."""
        for ending in ("whole", "killed"):
            for empty in (dict(source={}), dict(kind="")):
                with self.subTest(ending=ending, **empty):
                    self.setUp()
                    bad = self.put(9, "bad", ending, **empty)
                    self.put(10, "sound")
                    said = dict(folder=bad, unread="report.json unreadable")
                    if ending == "killed":
                        self.assertIn(f"{bad} (no cleared.json)", self.held_back() or "")
                        self.clear(bad)
                        said = dict(folder=bad, unread="no report.json", clearing=dict(
                            reason="killed=0 is the log's own count", by="PM"), unread_lines=[
                            "its progress.json can't be read, so nobody knows its build or what its stimuli reported"])
                    report = self.run_sets()
                    self.assertEqual((report["ok"], report["stimuli_report"]), (True, SOUND))
                    self.assertEqual(report["attempts"][0], said)

    def test_a_run_that_only_lacks_a_line_is_read_as_it_is_and_cleared_by_a_later_one(self):
        self.table = dataclasses.replace(self.table, specs=sets.BRC.specs, judge=brc.judge)
        out = self.run_sets()["out"]
        self.put(10, "sound")
        short = self.put(11, "short", lines=dict(wipe=[]))
        with patch.object(sets, "_save"):  # not kept, as in a run judged for the first time later
            report = self.rejudged(out)
        self.assertEqual((report["stimuli_report"], self.verdicts(report)["G8"][0]), (short, "no data"))
        self.put(12, "later")
        self.assertEqual(self.verdicts(self.rejudged(out))["G8"][0], "pass")

    def test_the_same_failing_line_fails_from_a_sound_older_run_and_is_no_data_from_a_held_one(self):
        """The last run was held, so nothing passes G8 here; a sound one after it passes G8 only over the held line."""
        for held, now, later in ((False, "fail", "fail"), (True, "no data", "pass")):
            with self.subTest(held=held):
                self.setUp()
                self.table = dataclasses.replace(self.table, specs=sets.BRC.specs, judge=brc.judge)
                out = self.run_sets()["out"]
                self.put(9, "older", lines=G8_FAIL, void=held)
                self.put(10, "last", void=True)
                self.assertEqual(self.verdicts(self.rejudged(out))["G8"][0], now)
                self.put(11, "since")
                self.assertEqual(self.verdicts(self.rejudged(out))["G8"][0], later)

    LACKS_AN_END = dict(restart=pulls_of("brc")["restart"][:1])

    def test_no_set_starts_while_the_stimuli_lack_a_line_of_a_pull_that_a_gate_needs(self):
        """Review of #904, I2 (PM, 2026-12-31): the sets' first judgment keeps the stimuli's report for good, and by
        rule F no stimulus runs once they have begun. So what would leave a gate without data is asked for before."""
        gate = dict(wipe="G8", restart="G8", quickkill="G9", puppy="C8") | {"restart-prep": "G8"}
        for stimulus, lines in pulls_of("brc").items():
            for i, line in enumerate(lines):
                with self.subTest(stimulus=stimulus, line=line):
                    self.setUp()
                    short = self.put(10, "short", pulls={stimulus: lines[:i] + lines[i + 1:]})
                    boss = re.search(r"boss=(\w+)", line)
                    why = f"{boss[1]}'s pull has no end line" if boss else "its instance's log was not read"
                    self.starts_nothing(rf"{short} lacks lines that the judge needs: {gate[stimulus]} "
                                        rf"\(([^)]*; )?{stimulus}: {why}(; [^)]*)?\); all stimuli run again before the "
                                        "Test sets start$")
                    self.put(11, "again")
                    self.assertTrue(self.run_sets()["ok"])

    def test_the_refusal_asks_what_the_judge_asks(self):
        """By the same function: what it finds is refused in its very words, and the judge reads the same."""
        said = "a word that only this test has"
        self.table = dataclasses.replace(self.table, judge=brc.judge, specs=sets.BRC.specs)
        self.put(10, "sound")
        with patch.object(gates, "_no_ends", return_value=[said]):
            self.starts_nothing(rf"needs: G8 \(wipe: {said}; restart-prep: {said}; restart: {said}\), "
                                rf"G9 \(quickkill: {said}\), C8 \(puppy: {said}\); all stimuli run again ")
        out = self.run_sets()["out"]
        with patch.object(gates, "_no_ends", return_value=[said]):
            verdict, detail = self.verdicts(self.rejudged(out))["G8"]
        self.assertEqual((verdict, detail.count(said)), ("no data", 3))

    def test_every_table_with_end_lines_refuses_and_names_the_stimulus_and_its_gates(self):
        for key, clean in test_stim_instances.GOOD.items():
            shipped, pulls = sets.TABLES[key], pulls_of(key)
            self.table = dataclasses.replace(self.table, label=shipped.label, stim_gates=shipped.stim_gates,
                                             instance=shipped.instance)
            for name in (None, *pulls):
                with self.subTest(key, stimulus=name):
                    self.no_folders()
                    cases = [dict(name=stimulus, token=stimulus, observation=dict(lines=lines))
                             for stimulus, lines in {**dict.fromkeys(pulls, []), **clean()}.items() if stimulus != "xp"]
                    its = {stimulus: dict(pulls=[] if stimulus == name else lines, shows=[])
                           for stimulus, lines in pulls.items()}
                    self.stim("20261222_100000", "x", stimuli=cases, instances=its)
                    source = dict(self.source, rows_sha256=sets.basis.digest(self.rows))
                    why = sets._wait_for_stimuli(self.layout, self.table, dict(source=source, rows=self.rows))
                    if name is None:
                        self.assertIsNone(why)
                        continue
                    want = {gate.partition("-")[0] for gate in test_stim_instances.FEEDS[key][name]}
                    said = re.findall(rf"(\w+) \({name}: its instance's log was not read", why or "")
                    self.assertEqual({*said}, want)
                    self.assertIn(f"before the {shipped.label} sets start", why)

    def test_a_stimulus_run_from_before_its_instances_were_read_is_refused_in_plain_words(self):
        old = self.put(10, "old", pulls=False)
        self.starts_nothing(rf"{old}.* is from before the runner read what the stimuli's own instances wrote "
                            r"\(its report has no `instances`\).* G8 \(wipe: its instance's log was not read; .*G9 \(.*"
                            "all stimuli run again before the Test sets start$")

    def test_sets_under_way_are_never_refused_for_it(self):
        """Rule F would leave them no way out: the gate has no data, and a judgment says so."""
        for held in (False, True):
            with self.subTest(held=held):
                self.setUp()
                self.table = dataclasses.replace(self.table, judge=brc.judge, specs=sets.BRC.specs)
                self.live = [None, "owner online"]
                if held:
                    self.hold("tp-1+")
                report = self.run_sets()
                self.assertEqual((len(self.state_of(report)["runs"]), len(self.state_of(report).get("voids", []))),
                                 (0, 1) if held else (1, 0))
                short = self.put(11, "short", pulls=self.LACKS_AN_END)
                self.live = []
                report = self.run_sets(resume=Path(report["out"]))
                self.assertEqual((report["paused"], report["left"], report["stimuli_report"]), (None, {}, short))
                self.assertEqual(self.verdicts(report)["G8"][0], "no data")
                self.assertEqual(self.verdicts(self.rejudged(report["out"]))["G8"][0], "no data")

    def test_sets_that_began_no_run_wait_for_the_stimuli_and_are_judged_with_the_last_ones(self):
        """A run that paused before its first boot, whatever stimuli it had then: only a judgment keeps their report."""
        for first in (None, "sound"):
            with self.subTest(first=first):
                self.setUp()
                self.table = dataclasses.replace(self.table, judge=brc.judge, specs=sets.BRC.specs)
                if first:
                    self.put(9, first)
                self.live = ["owner online"]
                report = self.run_sets()
                self.assertEqual((report["paused"], self.state_of(report)["runs"]), ("owner online", []))
                short = self.put(10, "short", pulls=self.LACKS_AN_END)
                for _ in range(2):
                    report = self.run_sets(resume=Path(report["out"]))
                    self.assertRegex(str(report["paused"]), rf"{short}.* G8 \(restart: .*all stimuli run again before")
                    self.assertEqual(self.starts(), [])
                again = self.put(11, "again")
                report = self.run_sets(resume=Path(report["out"]))
                self.assertEqual((report["paused"], report["stimuli_report"]), (None, again))
                self.assertEqual(self.verdicts(report)["G8"][0], "pass")

    def test_new_sets_wait_for_it_whatever_other_sets_have_begun(self):
        """Review of #904, R1 (PM, 2026-12-31): others could only begin on whole stimuli, so the gap came after them and
        the release check refuses them anyway. The new ones start once the stimuli are whole."""
        def another(source):
            mine, self.source = self.source, source
            self.run_sets()
            self.source = mine

        def unread():
            out = Path(self.run_sets()["out"])
            (out / "state.json").write_text("{", encoding="utf-8")

        def waiting():
            self.live = ["owner online"]
            self.run_sets()
        for how, before in (("whole", self.run_sets), ("partial", lambda: self.run_sets(seeds={"A": 1})),
                            ("another build's", lambda: another(built(commit="c9"))),
                            ("another configuration's", lambda: another(built("other"))),
                            ("another binary's", lambda: another(built(binary="b2"))),
                            ("not to be read", unread), ("none begun", waiting)):
            for since in (False, True):  # the stimuli ran before the other sets, or since they began
                with self.subTest(how, since=since):
                    self.setUp()
                    self.source = built()
                    if since:
                        self.now("20261222_100000")
                    before()
                    self.now("20261222_120000")
                    self.put(11, "short", pulls=self.LACKS_AN_END, source=built())
                    self.starts_nothing(r"G8 \(restart: obsidius's pull has no end line\); all stimuli run again ")
                    self.put(12, "again", source=built())
                    self.assertTrue(self.run_sets()["ok"])

    def now(self, stamp):
        self.clock.strftime = lambda *_: stamp

    COST = "a stimulus run takes counted sets of the same commit their ground, and the release check refuses them then: "

    def cost(self):
        """The set folders that the refusal of new sets names as those a stimulus run would cost."""
        with self.assertRaises(LayoutError) as refused:
            self.run_sets()
        said = str(refused.exception).split(self.COST)
        return said[1].split(" (gate rule F)")[0].split(", ") if len(said) == 2 else said[1:]

    def test_the_refusal_names_the_counted_sets_that_a_stimulus_run_would_cost(self):
        """Review of #904, R2 (PM, 2026-12-31): the release check goes by the source commit alone, so sets under other
        configs, whose own stimuli were whole, are lost with the stimuli that these sets ask for."""
        other, revisions = built("other"), dict(source="c1", core="another")

        def edited(**fields):
            report = self.run_sets()
            path = Path(report["out"]) / "state.json"
            path.write_text(json.dumps(dict(self.state_of(report), **fields)), encoding="utf-8")
            return report

        def waiting():
            self.live = ["owner online"]
            return self.run_sets()
        held = dict(runs=[], voids=[dict(set="A", seed=1)])
        for how, source, sets_of, named in (
                ("another configuration's", built(), self.run_sets, True),
                ("another binary's", built("other", binary="b2"), self.run_sets, True),
                ("a later Python's", dict(other, judge="c9"), self.run_sets, True),
                ("of other core commits", dict(other, revisions=revisions), self.run_sets, True),
                ("on the same source", other, self.run_sets, True),
                ("another commit's", built("other", commit="c9"), self.run_sets, False),
                ("partial", built(), lambda: self.run_sets(seeds={"A": 1}), False),
                ("none begun", built(), waiting, False), ("only held", built(), lambda: edited(**held), False),
                ("of no known build", built(), lambda: edited(source=None), False)):
            with self.subTest(how):
                self.setUp()
                self.put(8, "short", pulls=self.LACKS_AN_END, source=other)
                self.source = source
                with patch.object(sets, "_wait_for_stimuli", return_value=None):  # as if on whole ones of their own
                    folder = Path(sets_of()["out"]).name
                self.source = other
                self.assertEqual(self.cost(), [folder] * named)

    def test_it_names_every_one_and_none_that_a_stimulus_run_has_cost_already(self):
        self.source = built()
        self.put(8, "sound", source=built())
        self.now("20261222_083000")
        lost = Path(self.run_sets()["out"]).name
        self.put(9, "since", source=built("third"))
        self.now("20261222_120000")
        counted = sorted(Path(self.run_sets()["out"]).name for _ in range(2))
        self.put(12, "same second", source=built("third"))
        self.source = built("other")
        self.put(7, "short", pulls=self.LACKS_AN_END, source=built("other"))
        self.assertEqual(self.cost(), counted)
        self.assertNotIn(lost, counted)

    def test_every_refusal_that_asks_for_the_stimuli_again_says_what_that_costs(self):
        """The last run is not sound, or none ran from this Python; not one that asks for a new build or for the clock."""
        for how, put, named in (
                ("unsound", lambda: self.put(10, "bad", "error", source=self.source), True),
                ("held", lambda: self.put(10, "bad", void=True, source=self.source), True),
                ("not ok", lambda: self.put(10, "bad", ok=False, source=self.source), True),
                ("none from this Python", lambda: None, True),
                ("failed", lambda: self.put(10, "bad", lines=G8_FAIL, source=self.source), False),
                ("ahead", lambda: self.put(13, "bad", "error", source=self.source), False)):
            with self.subTest(how):
                self.setUp()
                self.source = built()
                counted = Path(self.run_sets()["out"]).name
                self.source = dict(built("other"), judge="c9")
                put()
                self.assertEqual(self.cost(), [counted] * named)

    NEW_SETS = ("; the release check takes no sets that were started before their stimuli, so new sets have to be started "
                "after them (gate rule F)")

    def test_a_set_folder_that_waits_for_the_stimuli_is_told_that_new_sets_have_to_be_started(self):
        """Review of #904, R3 (PM, 2026-12-31): the release check compares the folders' times. A partial run releases
        nothing, and a run without a folder yet starts after the stimuli anyway."""
        for how, spoil in (("gap", lambda: self.put(10, "bad", pulls=self.LACKS_AN_END)),
                           ("not ok", lambda: self.put(10, "bad", ok=False)),
                           ("held", lambda: self.put(10, "bad", void=True))):
            for seeds, live, said in ((None, ["owner online"], True), ({"A": 2}, ["owner online"], False),
                                      (None, [None, "owner online"], how == "held")):
                with self.subTest(how, seeds=seeds, begun=len(live) == 2):
                    self.setUp()
                    self.live = live
                    report = self.run_sets(seeds=seeds)
                    spoil()
                    out = Path(report["out"])
                    paused = self.run_sets(resume=out / ".." / out.name)["paused"] or ""
                    self.assertEqual(paused.endswith(self.NEW_SETS), said, paused)
                    self.assertNotIn(self.COST, paused)  # these sets themselves are none of those
        self.no_folders()
        self.put(10, "bad", ok=False)
        with self.assertRaises(LayoutError) as refused:
            self.run_sets()
        self.assertNotIn(self.NEW_SETS, str(refused.exception))

    def not_ok(self, at, name, *cases, lacks=None, **fields):
        """A finished stimulus run that did not pass (stim.passed): its report's fields, one that it lacks, and what
        each case has else."""
        folder = self.put(at, name, **dict(dict(ok=False, stopped=True), **fields))
        path = self.root / "data/runs" / folder / "report.json"
        report = json.loads(path.read_text(encoding="utf-8"))
        for case, more in zip(report["stimuli"], cases):
            case.update(more, observation=dict(case["observation"], **more.get("observation", {})))
        report.pop(lacks, None)
        path.write_text(json.dumps(report), encoding="utf-8")
        os.utime(path, (1.7e9 + at, 1.7e9 + at))
        return folder

    def test_no_set_starts_on_stimuli_that_did_not_pass_and_the_refusal_says_why(self):
        """Review of #904, R4 (PM, 2026-12-31): the release check asks `ok` of the run that the passes rest on."""
        no_data = dict(name="G8", verdict="no data", detail="no wipe stimulus")
        for how, cases, fields, why in (
                ("a gate", (), dict(gates=[dict(name="G9", verdict="pass", detail="x"), no_data]),
                 r"G8 no data \(no wipe stimulus\)"),
                ("two gates", (), dict(gates=[no_data, dict(name="C8", verdict="no data", detail="")]),
                 r"G8 no data \(no wipe stimulus\); C8 no data \(no detail\)"),
                ("a stimulus", (dict(arg=6, observation=dict(failure="lucky_missing")),), {}, "wipe-6: lucky_missing"),
                ("no cleanup", (dict(observation=dict(cleanup=False)),), {}, "wipe: its cleanup did not pass"),
                ("both", (dict(observation=dict(failure="lucky_missing", cleanup=None)),), {},
                 "wipe: lucky_missing, its cleanup did not pass"),
                ("the runner's guard", (dict(void="a game runs", by_guard=True),), {}, "wipe: void, a game runs"),
                ("the world", (), dict(stopped=False), "its world was not seen down"),
                ("nothing else", (), {}, "its report says ok: False"),
                ("no ok", (), dict(lacks="ok"), "its report says ok: None"),
                ("a word", (), dict(ok="true"), "its report says ok: true")):
            for seeds in (None, {"A": 1}):
                with self.subTest(how, seeds=seeds):
                    self.setUp()
                    bad = self.not_ok(10, "bad", *cases, **fields)
                    with self.assertRaisesRegex(LayoutError, rf"^the last stimulus run {bad} did not pass: {why}; all "
                                                             "stimuli run again before the Test sets start$"):
                        self.run_sets(seeds=seeds)
                    self.assertEqual((self.starts(), self.set_folders()), ([], []))
                    self.put(11, "again")
                    self.assertEqual(self.run_sets(seeds=seeds)["left"], {})

    def test_a_gap_and_another_reason_are_both_named(self):
        self.not_ok(10, "bad", dict(observation=dict(failure="lucky_missing")), pulls=self.LACKS_AN_END)
        self.starts_nothing(r"brc-stim-bad lacks lines that the judge needs: G8 \(restart: obsidius's pull has no end "
                            "line\\) and did not pass: wipe: lucky_missing; all stimuli run again before the Test sets "
                            "start$")

    def test_such_a_report_that_can_t_be_read_and_that_a_person_cleared_is_refused_too(self):
        for fields in (dict(gates=["x"]), dict(gates=[dict(name="G8")]), dict(gates=[dict(verdict="no data")]),
                       dict(gates=None)):
            with self.subTest(**fields):
                self.setUp()
                self.clear(self.not_ok(10, "bad", **fields))
                self.starts_nothing("^the last stimulus run .*-brc-stim-bad did not pass: its report can't be read "
                                    r"\((Type|Key)Error\); all stimuli run again before the Test sets start$")

    def test_sets_under_way_and_a_judgment_never_ask_whether_the_stimuli_passed(self):
        for held in (False, True):
            with self.subTest(held=held):
                self.setUp()
                self.live = [None, "owner online"]
                if held:
                    self.hold("tp-1+")
                report = self.run_sets()
                self.assertEqual(len(self.starts()), 1)
                bad = self.not_ok(11, "bad", dict(observation=dict(failure="lucky_missing")))
                self.live = []
                report = self.run_sets(resume=Path(report["out"]))
                self.assertEqual((report["paused"], report["left"], report["stimuli_report"]), (None, {}, bad))
                self.assertTrue(report["ok"])
                self.assertTrue(self.rejudged(report["out"])["ok"])

    def test_a_partial_run_waits_for_it_too_and_goes_on_once_it_has_begun(self):
        short = self.put(10, "short", pulls=self.LACKS_AN_END)
        with self.assertRaisesRegex(LayoutError, rf"{short}.* G8 \(restart: "):
            self.run_sets(seeds={"A": 2})
        self.no_folders()
        self.live = [None, "owner online"]
        report = self.run_sets(seeds={"A": 2})
        self.put(10, "short", pulls=self.LACKS_AN_END)
        report = self.run_sets(resume=Path(report["out"]))
        self.assertEqual((report["paused"], report["left"]), (None, {}))

    def test_a_stimulus_that_failed_its_gate_is_refused_as_a_fail_alone(self):
        """It lacks nothing that running it again could mend, also with a pull's end missing beside it."""
        bad = self.put(10, "bad", lines=G8_FAIL, pulls=dict(self.LACKS_AN_END, puppy=[]), ok=False)
        with self.assertRaisesRegex(LayoutError, f"^a stimulus of this build failed: {bad}: G8 ") as refused:
            self.run_sets()
        self.assertNotIn("all stimuli run again", str(refused.exception))

    def test_a_count_at_0_in_the_stimuli_holds_no_sets(self):
        """A control run or the sets themselves may still show the count."""
        zeros = test_brc_judge.mech_line().replace("dojo_brc_mech ", "dojo_brc_mech instance=1 ")
        self.assertNotIn("skull_hits", brc.INSTANCE.shows(zeros))
        self.put(10, "zeros", pulls=dict(wipe=[*pulls_of("brc")["wipe"], zeros]))
        self.assertTrue(self.run_sets()["ok"])

    def test_of_a_gate_that_has_no_data_anyway_the_judge_asks_for_no_end(self):
        said = "no wipe stimulus"
        self.put(10, "bad", lines=dict(wipe=[]), pulls=dict(wipe=[]), ok=False,
                 gates=[dict(name="G8", verdict="no data", detail=said)])
        self.starts_nothing(rf"^the last stimulus run .*-brc-stim-bad did not pass: G8 no data \({said}\); all stimuli ")

    def test_the_failing_lines_of_a_run_the_guard_held_are_listed_and_not_counted(self):
        """So are those of a run whose guard file leaves open whether it was held."""
        for unreadable in (False, True):
            for ending in ENDINGS:
                with self.subTest(unreadable=unreadable, ending=ending):
                    self.setUp()
                    held = self.put(9, "held", ending, G8_FAIL, void=not unreadable, unreadable=unreadable)
                    self.put(10, "sound")
                    report = self.run_sets()
                    self.assertTrue(report["ok"], report)
                    [listed] = report["attempts"][:1]
                    self.assertEqual((listed["folder"], list(listed["failing"])), (held, ["G8"]))
                    self.assertIn("void_error" if unreadable else "voids", listed)

    def test_a_judgment_asks_the_guard_s_file_afresh_and_never_the_earlier_report(self):
        """The guard's file may change after a report: a line counted before is then a held run's, or the other way
        round. A refused judgment says that its report left out a line that counts now."""
        doubt = self.put(9, "doubt", lines=G8_FAIL, unreadable=True)
        self.put(10, "sound")
        report = self.run_sets()
        self.assertTrue(report["ok"], report)
        out, notes = Path(report["out"]), self.root / "data/runs" / doubt / "guard-void.json"
        unknown = notes.read_text(encoding="utf-8")
        sql = self.root / "data/sql/test-dungeon.sql"
        sql.write_text(test_sets.SQL + "-- another\n", encoding="utf-8")  # refused, whatever else there is
        self.assertNotIn(self.STALE, self.refused(out))
        notes.write_text(json.dumps(dict(json.loads(unknown), void=[], unreadable=[])), encoding="utf-8")
        self.assertRegex(self.refused(out), f"{self.STALE}; .*lines it does not count: {doubt}: G8 ")
        sql.write_text(test_sets.SQL, encoding="utf-8")
        self.assertEqual(list(self.failed(self.rejudged(out))), ["G8"])
        notes.write_text(json.dumps(dict(json.loads(unknown), unreadable=[])), encoding="utf-8")
        self.assertTrue(self.rejudged(out)["ok"])

    def test_every_judgment_lists_each_run_s_failing_lines_and_only_those(self):
        out = self.run_sets()["out"]
        bad = self.put(9, "bad", "killed", G8_FAIL)
        self.put(10, "sound")
        report = self.rejudged(out)
        self.assertEqual([a["folder"] for a in report["attempts"]], [bad, SOUND])
        self.assertEqual([list(a.get("failing", [])) for a in report["attempts"]], [["G8"], []])
        self.assertNotIn("failing", report["attempts"][1])
        on_disk = json.loads((self.root / "data/runs" / out / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(on_disk["attempts"], report["attempts"])

    def test_a_refused_judgment_names_the_failing_lines_its_report_does_not_list(self):
        """A stimulus run failed after the report was written: whoever takes that report as it stands is told. A held
        run's line and another build's say nothing."""
        self.put(10, "sound")
        out = Path(self.run_sets()["out"])
        sql = self.root / "data/sql/test-dungeon.sql"

        def said():
            sql.write_text(test_sets.SQL + "-- another\n", encoding="utf-8")  # refused, whatever else there is
            text = self.refused(out)
            sql.write_text(test_sets.SQL, encoding="utf-8")
            return text

        self.put(11, "held", lines=G8_FAIL, void=True)
        self.put(12, "foreign", lines=G8_FAIL, source="other")
        self.assertNotIn(self.STALE, said())
        bad = self.put(13, "bad", "killed", G8_FAIL)
        self.assertRegex(said(), f"--sql-out files changed.*{self.STALE}; .*lines it does not count: {bad}: G8 ")
        self.rejudged(out)  # which lists it
        self.assertNotIn(self.STALE, said())
        worse = self.put(14, "worse", lines={**G8_FAIL, **C8_FAIL})
        self.assertRegex(said(), f"{self.STALE}; .*{worse}: G8 .*{worse}: C8 ")
        self.assertNotIn(bad, said())

    def test_a_failing_line_changes_no_verdict_of_a_partial_run_or_of_one_with_unread_voids(self):
        partial = self.run_sets(seeds={"A": 1, "B": 1})["out"]
        whole = self.run_sets()["out"]
        self.put(10, "bad", lines=G8_FAIL)
        self.assertEqual({v for v, _ in self.verdicts(self.rejudged(partial)).values()}, {"partial"})
        (self.root / "data/runs" / whole / "guard-void.json").write_text("{", encoding="utf-8")
        self.assertEqual({v for v, _ in self.verdicts(self.rejudged(whole)).values()}, {"no data"})

    def test_a_stimulus_run_whose_lines_cannot_be_judged_is_not_sound(self):
        for cases in (3, [3], [dict(observation=dict(lines=["x"]))], [dict(name="wipe", observation=dict(lines=[4]))]):
            with self.subTest(cases=cases):
                self.setUp()
                out = self.run_sets()["out"]
                self.put(10, "sound")
                bad = self.put(11, "bad")
                path = self.root / "data/runs" / bad / "report.json"
                path.write_text(json.dumps(dict(json.loads(path.read_text(encoding="utf-8")), stimuli=cases)),
                                encoding="utf-8")
                self.assertRegex(self.rejudged(out)["stimuli_report"], f"^none found: .*{bad}")

    def unread(self, at, name, how="voided by the log", tagged=True, **extra):
        """A stimulus run whose wipe reported a failing line that its log leaves in doubt, or whose log nobody read. An
        `untagged` one is a dungeon's without log_tags: the same, but for the key that only such a table's have."""
        lost = dict(name="wipe", arg=None, token="brc-wipe-1", observation=dict(lines=G8_FAIL["wipe"]))
        if tagged:
            lost["log_lines"] = None
        if how == "voided by the log":
            lost["void"] = "its marks in Server.log read none, not start, end"
        folder = self.put(at, name, "killed" if how == "killed" else "whole", **extra)
        path = self.root / "data/runs" / folder / ("progress.json" if how == "killed" else "report.json")
        report = json.loads(path.read_text(encoding="utf-8"))
        read = [dict(c, log_lines=c["observation"]["lines"]) if tagged else c for c in report["stimuli"]
                if c["name"] != "wipe"]
        report["stimuli"] = [lost, *read]
        if how != "killed":
            report["logs_error"] = "a reason"
        path.write_text(json.dumps(report), encoding="utf-8")
        os.utime(path, (1.7e9 + at, 1.7e9 + at))
        return folder

    def clear(self, folder, **said):
        """A person's word that a run's unread lines fail nothing. A key given as None is left out."""
        said = dict(dict(run=folder, reason="killed=0 is the log's own count", by="PM"), **said)
        (self.root / "data/runs" / folder / "cleared.json").write_text(
            json.dumps({key: value for key, value in said.items() if value is not None}), encoding="utf-8")

    def held_back(self, **kw):
        """Why no set starts, or None: then the whole run went through."""
        before = sorted((self.root / "data/runs").iterdir())
        try:
            self.report = sets.run(self.layout, self.table, log=lambda _: None, **kw)
        except LayoutError as error:
            self.assertEqual((self.calls, sorted((self.root / "data/runs").iterdir())), ([], before))
            return str(error)
        return None

    def test_no_set_starts_over_lines_nobody_could_judge_until_a_person_clears_their_run(self):
        """A stimulus the log voided, one of a run killed on the way and one whose logs were locked: the lines it
        reported are printed, and a later sound run opens nothing. The clearing is in every report after it."""
        for how in LOST:
            with self.subTest(how=how):
                self.setUp()
                bad = self.unread(9, "bad", how)
                self.put(10, "sound")
                why = "void: its marks.*" if how == "voided by the log" else "never read"
                for kw in ({}, dict(only=("A",)), dict(seeds={"A": 1})):
                    self.assertRegex(self.held_back(**kw) or "", f"{bad} \\(no cleared.json\\): brc-wipe-1 {why}; it "
                                                              f"reported: {G8_FAIL['wipe'][0]}.*by its name")
                self.clear(bad)
                self.assertIsNone(self.held_back())
                self.assertTrue(self.report["ok"], self.report)
                [listed, sound] = self.report["attempts"]
                self.assertEqual((listed["folder"], listed["clearing"]),
                                 (bad, dict(reason="killed=0 is the log's own count", by="PM")))
                self.assertRegex("|".join(listed["unread_lines"]),
                                 f"^brc-wipe-1 {why}; it reported: {G8_FAIL['wipe'][0]}$")
                self.assertEqual({"unread_lines", "clearing"} & set(sound), set())

    def test_a_clearing_without_its_run_its_reason_or_its_author_holds(self):
        """Nor does one that can't be read, or one copied from another run. The refusal says what is wrong with it."""
        for said, why in ((dict(reason=None), "has no reason"), (dict(reason=" "), "has no reason"),
                          (dict(reason=3), "has no reason"), (dict(by=None), "has no by"),
                          (dict(run=None), "names another run"),
                          (dict(run="20261222_080000-brc-stim-bad"), "names another run"),
                          ("{", "unreadable"), ("[]", "unreadable"), ("3", "unreadable"), ("", "unreadable")):
            with self.subTest(said=said):
                self.setUp()
                bad = self.unread(9, "bad")
                self.put(10, "sound")
                if isinstance(said, dict):
                    self.clear(bad, **said)
                else:
                    (self.root / "data/runs" / bad / "cleared.json").write_text(said, encoding="utf-8")
                self.assertRegex(self.held_back() or "", f"{bad} \\(cleared.json {why}")

    def test_a_clearing_with_a_byte_order_mark_counts(self):
        """Windows PowerShell 5.1 writes one with `-Encoding utf8`."""
        bad = self.unread(9, "bad")
        self.put(10, "sound")
        self.clear(bad)
        path = self.root / "data/runs" / bad / "cleared.json"
        path.write_text(path.read_text(encoding="utf-8"), encoding="utf-8-sig")
        self.assertIsNone(self.held_back())
        self.assertEqual(self.report["attempts"][0]["clearing"]["by"], "PM")

    def test_a_refused_judgment_names_the_runs_nobody_has_cleared_since_its_report(self):
        """Review of the unread lines, m3: the report on disk still says ok. A run the guard held, another build's and
        one that is cleared say nothing."""
        self.put(10, "sound")
        out = Path(self.run_sets()["out"])
        sql = self.root / "data/sql/test-dungeon.sql"

        def said():
            sql.write_text(test_sets.SQL + "-- another\n", encoding="utf-8")  # refused, whatever else there is
            text = self.refused(out)
            sql.write_text(test_sets.SQL, encoding="utf-8")
            return text

        self.unread(11, "held", void=True)
        self.unread(12, "foreign", source="other")
        self.clear(self.unread(13, "cleared"))
        self.assertNotIn(self.STALE, said())
        first, second = self.unread(14, "first", "killed"), self.unread(15, "second")
        self.assertRegex(said(), f"--sql-out files changed.*{re.escape(UNREAD)}{first}, {second}, so no report from "
                                 "before them is ok$")
        self.assertFalse(self.rejudged(out)["ok"])  # which lists both
        self.assertNotIn(self.STALE, said())
        self.clear(first)
        self.assertNotIn(self.STALE, said())
        self.rejudged(out)  # which lists the clearing, taken back afterwards
        (self.root / "data/runs" / first / "cleared.json").unlink()
        self.assertRegex(said(), f"{re.escape(UNREAD)}{first}, so no report from before them is ok$")

    def test_unread_lines_under_another_configuration_or_binary_of_the_same_commits_hold_too(self):
        """As a failing line would: neither provisioning another overlay nor building again may clear what nobody has
        read."""
        for how, other in itertools.product(LOST, (built("dungeon-gate-pulltrace"), built(binary="b2"))):
            with self.subTest(how=how, other=other):
                self.setUp()
                self.source = built()
                bad = self.unread(9, "bad", how, source=other)
                self.put(10, "sound", source=built())
                self.assertIn(f"{bad} (no cleared.json)", self.held_back() or "")
                self.clear(bad)
                self.assertIsNone(self.held_back())
                self.assertEqual([a["folder"] for a in self.report["attempts"] if a.get("differs")], [bad])

    def test_each_run_needs_its_own_clearing(self):
        first, second = self.unread(8, "first"), self.unread(9, "second", "killed")
        self.put(10, "sound")
        self.assertRegex(self.held_back() or "", f"{first} .*{second} ")
        self.clear(first)
        said = self.held_back() or ""
        self.assertIn(second, said)
        self.assertNotIn(first, said)
        self.clear(second)
        self.assertIsNone(self.held_back())

    def test_a_clearing_clears_no_failing_line_and_no_unsound_run(self):
        """A line the judge could read and failed still needs a new build, and a last run that did not end sound still
        needs a later one."""
        bad = self.unread(9, "bad", lines=C8_FAIL)
        self.assertRegex(self.held_back() or "", f"{bad}: C8 .*only a new build.*{bad} \\(no cleared.json\\)")
        self.clear(bad)
        self.assertRegex(self.held_back() or "", f"{bad}: C8 .*only a new build")
        self.setUp()
        last = self.unread(9, "last")
        again = f"{last}: ended with logs_error.*have run again"
        self.assertRegex(self.held_back() or "", f"{last} \\(no cleared.json.*{again}")
        self.clear(last)
        said = self.held_back() or ""
        self.assertRegex(said, again)
        self.assertNotIn("reported", said)

    def test_lines_of_a_run_the_guard_held_are_listed_and_hold_nothing(self):
        """Unless its file leaves open whether it was held: then the run may be sound, and a person reads them."""
        for how in LOST:
            with self.subTest(how=how):
                self.setUp()
                held = self.unread(9, "held", how, void=True)
                self.put(10, "sound")
                self.assertIsNone(self.held_back())
                [listed] = self.report["attempts"][:1]
                self.assertEqual((listed["folder"], len(listed.get("unread_lines", []))), (held, 1))
                self.assertNotIn("clearing", listed)
                self.assertTrue(self.report["ok"], self.report)
        self.setUp()
        doubt = self.unread(9, "doubt", unreadable=True)
        self.put(10, "sound")
        self.assertIn(f"{doubt} (no cleared.json)", self.held_back() or "")

    def test_a_resume_and_a_judgment_hold_over_a_later_run_s_unread_lines_too(self):
        self.put(10, "sound")
        out = self.run_killed(lambda: "tp-3" in self.dc.plans)
        bad = self.unread(11, "bad", "killed")
        self.put(12, "later")
        report = self.run_sets(resume=out)
        self.assertRegex(report["paused"] or "", f"{bad} \\(no cleared.json")
        self.assertEqual((self.seeds_started(), report["left"]), ([1, 2, 3], {"B": 2, "S5": 1}))
        self.clear(bad)
        report = self.run_sets(resume=out)
        self.assertTrue(report["ok"], report)
        late = self.unread(13, "late")
        self.assertFalse(self.rejudged(out)["ok"])
        self.clear(late)
        self.assertTrue(self.rejudged(out)["ok"])

    def test_a_stimulus_that_never_began_or_was_read_or_is_another_build_s_holds_nothing(self):
        def edit(folder, **change):
            path = self.root / "data/runs" / folder / "report.json"
            report = json.loads(path.read_text(encoding="utf-8"))
            report["stimuli"][0] = {k: v for k, v in dict(report["stimuli"][0], **change).items() if v != "gone"}
            path.write_text(json.dumps(report), encoding="utf-8")
            os.utime(path, (1.7e9 + 9, 1.7e9 + 9))

        for change, other in ((dict(refused="busy", observation=None, void="gone"), {}),
                              (dict(log_lines=[], void="gone"), {}), ({}, dict(source="other")),
                              ({}, dict(kind="dojo-tott-stim"))):
            with self.subTest(change=change, **other):
                self.setUp()
                edit(self.unread(9, "bad", **other), **change)
                self.put(10, "sound")
                self.assertIsNone(self.held_back())

    def test_a_stimulus_killed_before_it_reported_or_one_that_cannot_be_read_holds_too(self):
        """Its log may hold a line nobody saw."""
        for change, said in ((dict(observation=None), "brc-wipe-1 never read; it reported: no line"),
                             (dict(observation=3), "one that can't be read .AttributeError."),
                             (dict(observation=dict(lines=[4])), "one that can't be read .TypeError.")):
            with self.subTest(change=change):
                self.setUp()
                bad = self.unread(9, "bad", "killed")
                path = self.root / "data/runs" / bad / "progress.json"
                report = json.loads(path.read_text(encoding="utf-8"))
                report["stimuli"][0].update(change)
                path.write_text(json.dumps(report), encoding="utf-8")
                self.put(10, "sound")
                self.assertRegex(self.held_back() or "", f"{bad} \\(no cleared.json\\): {said}")

    TORN = ("", "{", "\0" * 40, "[]", '{"kind": "dojo-brc-stim"}')  # the last without its build

    def torn(self, at, name, text="", ending="killed", **extra):
        """A run whose progress.json is there, but can't be read."""
        folder = self.put(at, name, ending, **extra)
        path = self.root / "data/runs" / folder / "progress.json"
        path.write_text(text, encoding="utf-8")
        os.utime(path, (1.7e9 + at, 1.7e9 + at))
        return folder

    def test_a_run_whose_progress_nobody_can_read_holds_until_a_person_clears_it(self):
        """PM, 2026-12-25: after a power loss, say. Nobody knows its build or saw what its stimuli reported, so a later
        sound run doesn't make up for it, with log_tags or without."""
        for ending, text in (*(("killed", text) for text in self.TORN), ("cut short", "{")):
            with self.subTest(ending=ending, text=text):
                self.setUp()
                torn = self.torn(9, "torn", text, ending)
                self.put(10, "sound")
                self.assertRegex(self.held_back() or "", f"{torn} \\(no cleared.json\\): .*progress.json can't be read")
                self.clear(torn)
                self.assertIsNone(self.held_back())
                self.assertTrue(self.report["ok"], self.report)
                listed = self.report["attempts"][0]
                self.assertEqual((listed["folder"], listed.get("clearing", {}).get("by")), (torn, "PM"))
                self.assertIn("progress.json can't be read", "".join(listed.get("unread_lines", [])))

    def test_a_refused_judgment_names_a_later_run_whose_progress_nobody_can_read(self):
        self.put(10, "sound")
        out = Path(self.run_sets()["out"])
        torn = self.torn(11, "torn")
        self.put(12, "later")
        self.assertFalse(self.rejudged(out)["ok"])
        self.clear(torn)
        self.assertTrue(self.rejudged(out)["ok"])

    def test_a_run_without_progress_or_with_its_report_or_that_the_guard_held_asks_nobody(self):
        """A runner before 2026-12-24 kept no progress, and a report that can be read tells everything itself."""
        for how in ("no progress", "a report", "held"):
            with self.subTest(how=how):
                self.setUp()
                torn = self.torn(9, "torn", "{", "whole" if how == "a report" else "killed", void=how == "held")
                if how == "no progress":
                    (self.root / "data/runs" / torn / "progress.json").unlink()
                self.put(10, "sound")
                self.assertIsNone(self.held_back())
                self.assertTrue(self.report["ok"], self.report)
                self.assertNotIn("clearing", self.report["attempts"][0])

    def test_nothing_changes_for_a_dungeon_without_log_tags(self):
        """The Throne's table among them: its stimuli never have the key, so its lines are judged as they are reported,
        killed or not, and no clearing is asked for or read. None of the three has the runner's own guard either, the
        only one that voids a stimulus there (test_stonecore_stim.py)."""
        for table in (brc_stim.DUNGEON, tott_stim.DUNGEON, tjs_stim.DUNGEON):
            self.assertEqual((table.log_tags, table.live_guards), ((), False), table.key)
        for how in LOST[1:]:
            with self.subTest(how=how):
                self.setUp()
                bad = self.unread(9, "bad", how, tagged=False)
                self.put(10, "sound")
                self.clear(bad)
                said = self.held_back()
                self.assertRegex(said or "", f"{bad}: G8 .*only a new build")
                self.assertNotIn("cleared", said)
                out = self.root / "data/runs" / "20261222_130000-brc-sets-x"
                attempts = sets.attempts(self.layout, self.table, out, dict(source="abc"))
                self.assertEqual([a for a in attempts if {"unread_lines", "clearing"} & set(a)], [])


class CliTest(unittest.TestCase):
    def test_the_command_prints_each_unread_line_and_who_cleared_its_run(self):
        attempts = [dict(folder="s1", gates={}, failures=[], aborted=[], unread_lines=["t1 void: x; it reported: a"],
                         clearing=dict(reason="the log's own count", by="PM")),
                    dict(folder="s2", unread="no report.json", unread_lines=["t2 never read; it reported: b", "t3"],
                         clearing=dict(unread="no cleared.json")),
                    dict(folder="s3", gates={}, failures=[], aborted=[], unread_lines=["t4"], voids=[dict(void="wow")])]
        done = dict(ok=False, out="o", gates=[], left={}, paused=None, stimuli_report="s1", attempts=attempts)
        with patch.object(cli, "load", return_value="layout"), patch.object(sets, "rejudge", return_value=done), \
                patch("builtins.print") as printed:
            cli.run(test_sets.CliTest.parse("--dungeon", "brc", "--judge", "D"))
        said = [call.args[0] for call in printed.call_args_list if "unread stimulus" in call.args[0]]
        self.assertEqual(said, [
            "     unread stimulus lines in s1, cleared by PM (the log's own count): t1 void: x; it reported: a",
            "     unread stimulus lines in s2, held (no cleared.json): t2 never read; it reported: b; t3",
            "     unread stimulus lines in s3, void, not counted: t4"])

    def test_the_command_prints_the_lines_of_a_stimulus_the_runner_s_own_guard_stopped(self):
        attempts = [dict(folder="s1", gates={}, failures=[], aborted=[], guarded_lines=["t1 void: x; it reported: a"])]
        done = dict(ok=False, out="o", gates=[], left={}, paused=None, stimuli_report="s1", attempts=attempts)
        with patch.object(cli, "load", return_value="layout"), patch.object(sets, "rejudge", return_value=done), \
                patch("builtins.print") as printed:
            cli.run(test_sets.CliTest.parse("--dungeon", "brc", "--judge", "D"))
        self.assertIn("     stimulus lines in s1, void by the runner's own guard, not counted: t1 void: x; it "
                      "reported: a", [call.args[0] for call in printed.call_args_list])

    def test_the_command_prints_each_failing_line_and_says_which_do_not_count(self):
        failing = dict(G8="obsidius", C8="puppy")
        done = dict(ok=False, out="o", gates=[], left={}, paused=None, stimuli_report="s3", attempts=[
            dict(folder="s1", gates={}, failures=[], aborted=[], failing=failing),
            dict(folder="s2", unread="no report.json", failing=dict(G8="obsidius"), voids=[dict(void="wow")]),
            dict(folder="s3", gates={}, failures=[], aborted=[]),
            dict(folder="s4", gates={}, failures=[], aborted=[], failing=dict(C8="puppy"), void_error="unread")])
        with patch.object(cli, "load", return_value="layout"), patch.object(sets, "rejudge", return_value=done), \
                patch("builtins.print") as printed:
            cli.run(test_sets.CliTest.parse("--dungeon", "brc", "--judge", "D"))
        said = [call.args[0] for call in printed.call_args_list if "failing" in call.args[0]]
        self.assertEqual(said, ["     failing stimulus line in s1: G8 (obsidius), C8 (puppy)",
                                "     failing stimulus line in s2, void, not counted: G8 (obsidius)",
                                "     failing stimulus line in s4, void or not is unknown, not counted: C8 (puppy)"])


if __name__ == "__main__":
    unittest.main()
