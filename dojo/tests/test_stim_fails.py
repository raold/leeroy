"""A set run's judgment over every stimulus run of its build (PM, 2026-12-24): the passes come from one report, the
newest sound one's or the one the run already has, and a failing line of any other run, finished or not, older or newer,
fails its gate until there is a new build."""

import dataclasses
import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

import test_brc_judge
import test_sets
from leeroy_dojo.realm import brc, brc_stim, cli, gates, sets, tjs_stim, tott_stim
from leeroy_dojo.realm.layout import LayoutError

GOOD = {name: lines for name, lines in test_brc_judge.STIMULI.items() if name != "xp"}  # S5 writes the xp lines
G8_FAIL = dict(wipe=["dojo_brc_stim name=wipe obsidius_attackable=0 engaged=0 forced=1"])
C8_FAIL = dict(puppy=["dojo_brc_stim name=puppy beauty_out=0 pulls=2"])
ENDINGS = ("whole", "error", "killed", "cut short")
LOST = ("voided by the log", "killed", "logs locked")  # how a stimulus is left whose lines no judge reads
SOUND = "20261222_100000-brc-stim-sound"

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

    def put(self, at, name, ending="whole", lines=None, void=False, unreadable=False, **extra):
        """A stimulus run of `at` o'clock, whose files say so too: finished, ended with an error, killed before its
        report, or killed as it wrote it. Its lines are good ones but for `lines`."""
        folder = self.root / "data/runs" / f"20261222_{at:02}0000-brc-stim-{name}"
        cases = [dict(name=stimulus, observation=dict(lines=said))
                 for stimulus, said in {**GOOD, **(lines or {})}.items()]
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
                    sets.raids.provenance.return_value = dict(source="next")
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
                          ("{", "unreadable"), ("[]", "unreadable"), ("3", "unreadable")):
            with self.subTest(said=said):
                self.setUp()
                bad = self.unread(9, "bad")
                self.put(10, "sound")
                if isinstance(said, dict):
                    self.clear(bad, **said)
                else:
                    (self.root / "data/runs" / bad / "cleared.json").write_text(said, encoding="utf-8")
                self.assertRegex(self.held_back() or "", f"{bad} \\(cleared.json {why}")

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
                self.assertEqual((listed["folder"], len(listed["unread_lines"])), (held, 1))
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

    def test_nothing_changes_for_a_dungeon_without_log_tags(self):
        """The Throne's table among them: its stimuli never have the key, so its lines are judged as they are reported,
        held or killed, and no clearing is asked for or read."""
        for table in (brc_stim.DUNGEON, tott_stim.DUNGEON, tjs_stim.DUNGEON):
            self.assertEqual(table.log_tags, (), table.key)
        for how in LOST:
            with self.subTest(how=how):
                self.setUp()
                bad = self.unread(9, "bad", how, tagged=False)
                self.put(10, "sound")
                self.clear(bad)
                said = self.held_back()
                if how == "voided by the log":  # void, so its line is no reading; only the runner's own guard does this
                    self.assertIsNone(said)
                else:
                    self.assertRegex(said or "", f"{bad}: G8 .*only a new build")
                    self.assertNotIn("cleared", said)
                    out = self.root / "data/runs" / "20261222_130000-brc-sets-x"
                    self.report = dict(attempts=sets.attempts(self.layout, self.table, out, dict(source="abc")))
                self.assertEqual([a for a in self.report["attempts"] if {"unread_lines", "clearing"} & set(a)], [])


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
