"""The simpler rule for Blackrock Caverns: the build's stimuli passed, no world of it crashed without a word of the
PM's, and at least three full runs on its rows killed every boss. Its yes says in plain words what nobody asked."""
from __future__ import annotations

from datetime import timedelta
import json
from pathlib import Path
import re
import shutil
import unittest

import release_records as records
from release_records import (CRASHED, ENDED, FULL, OLDER, PROBE, ROWS, SETS, SMALL, SQL, STIM, began, git, good, ids,
                             sha)

ROUNDS, CONTROL = records.BESIDE["rounds"][0], "20261220_110000-brc-control-77777777"
LATER = "20261220_160000-brc-sets-99999999"
LIKE, CLASH = "20261220_140000-brc-live-like-live-eeeeeeee", "20261220_150000-brc-live-clash-eeeeeeee"
ALONE = "20261220_170000-brc-full-eeeeeeee"  # `realm full-run`, for a person to read
REASON = "the owner takes the simpler rule"
PAGES = Path(__file__).with_name("release_simple_pages.txt")  # what it says of Blackrock, by main of 2027-01-01
LOST = dict(good.ended("karsh"), deaths=5)  # two bosses dead, and then no more
SIGNED = ("Each loss, each failed check and each missing yes has its own signed reason below; a check that measured "
          "nothing has none.")
NO_REASON = "no check failed, and their report says no all the same"
GATES = [dict(name=name, verdict="pass", detail="") for name in ("G8", "G9", "C8")]
SETTINGS = dict(restManaPct=65, restHealthPct=0, smartRest=False, pauseGraceS=60)
STRAND_OFF = ("Strand of the Ancients stays as it is today; its new tactics are in but switched off until their own "
              "test has passed.")


class SimpleCase(records.JudgedCase):
    """The stimuli, one full run in the rounds before them and two in sets that passed, and a restart test."""

    def setUp(self):
        self.lines = {}
        super().setUp()
        for line, (folder, _, _) in records.BESIDE.items():
            if line != "rounds":
                shutil.rmtree(self.runs / folder)
                self.beside.pop(line.split()[-1])
                (self.realm.logs / f"worldserver-{began(folder) + timedelta(minutes=1):{records.STAMP}}.out").unlink()
        shutil.rmtree(self.runs / STIM)
        self.stim(STIM, gates=GATES)
        self.guard = "watched from 2026-12-20 07:00:00 to 2026-12-20 18:00:00: claude-brc\n"
        self.simple = [f"simple live-rest {REASON}"]
        self.full(ROUNDS, ("full-rows", 59, good.run()))
        self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run(deaths=1)))

    def played(self, session):
        return self.lines.get(session.parent.name, [])

    def full(self, folder, *ran, change=None, minutes=50, report=..., **more):
        """A folder that full runs are played in, in whose one session these were: each one's set, seed and run. Sets
        say that they passed, unless they get another report or None."""
        self.lines[folder], entries = [], []
        for n, (name, seed, run) in enumerate(ran, 1):
            self.lines[folder] += [] if run.crashed else records.in_instance(run, n)
            entries.append(dict(set=name, seed=seed, session="s1", plan=f"tp-{seed}-{n}", manual=run.manual,
                                crashed=run.crashed,
                                record=None if run.crashed else dict(run.record, instanceId=n)))
        state = dict(kind=f"dojo-brc-{folder.split('-')[2]}", format=1, source=self.source, rows=ROWS,
                     settings=SETTINGS, sessions=[],
                     sql=ids.fingerprints(self.sql / name for name in SQL), faults=[], voids=[], inflight=None,
                     runs=entries)
        state.update(more)
        if change:
            change(state)
        if report is ...:
            report = dict(source=state["source"], ok=True, gates=[
                dict(name="G3", verdict="pass", detail="3/5")]) if "-sets-" in folder else None
        (self.runs / folder / "report.json").unlink(missing_ok=True)
        return self.play(folder, report, state, sessions=1, minutes=minutes)

    def listed(self, *lines, path=None):
        """Dungeon-clear's own list of the plans in the realm, or that of its lab: a record or a text for each line."""
        path = path or self.realm.logs.parent / "dc_testruns.jsonl"
        path.parent.mkdir(exist_ok=True)
        path.write_text("".join(f"{line if isinstance(line, str) else json.dumps(line)}\n" for line in lines),
                        encoding="utf-8")

    def rewrite(self, folder, change):
        """The state of a folder that was played, with this change."""
        path = self.runs / folder / "state.json"
        state = json.loads(path.read_text(encoding="utf-8"))
        change(state)
        path.write_text(json.dumps(state), encoding="utf-8")

    def verdict(self, *gates, folder=SETS, **more):
        """The report of the sets in this folder, with these bars: each one's name, verdict and detail."""
        path = self.runs / folder / "report.json"
        path.write_text(json.dumps(dict(dict(source=self.source, ok=False, gates=[
            dict(zip(("name", "verdict", "detail"), gate)) for gate in gates]), **more)), encoding="utf-8")
        return path

    def answer(self, change=lambda: None):
        approvals, self.approvals = self.approvals, [*self.simple, *self.approvals]
        try:
            return self.ask(self.runs / STIM, change)
        finally:
            self.approvals = approvals

    def yes(self):
        self.goes_on()
        named = dict(zip(self.argv[1::2], self.argv[2::2]))
        return records.command().check_report(*(named[f"--{name}"] for name in (
            "repo", "run", "sha", "strand", "approvals", "build", "dungeon")))

    def no_strand(self):
        """Strand's own test wasn't played on this build."""
        for folder in self.runs.glob("*-sota-*"):
            shutil.rmtree(folder)


class YesTest(SimpleCase):
    def test_the_yes_says_what_was_asked_and_what_was_not(self):
        said = self.goes_on()
        self.assertIn(f"brc: build {self.build} by the SIMPLE rule, for the PM's reason: {REASON}\n", said)
        self.assertIn("NOT asked: whether the sets passed (G2 to G7, G10, C1 to C7, C9), and the readings of Corla "
                      "with a person, of live's rest settings and of a clash\n", said)
        self.assertIn("NOT known: how often a group wins. 3 cleared and 0 lost says little about that\n", said)
        self.assertIn("NOT measured by anybody on this build: a person in the group at Corla; mod-leeroy's rules in a "
                      "boss fight; a group at level 80\n", said)
        self.assertIn(f"stimuli {STIM} {sha(self.runs / STIM / 'report.json')} passed: G8, G9, C8, by the judge "
                      f"{self.judge}; they are the build's last ones\n", said)
        self.assertRegex(said, f"G1 pass, by the judge's own code, in the boots of {ROUNDS}: 1 boots, 3 error and "
                               "warning lines, none names a Blackrock Caverns id\n")
        self.assertIn("full runs on this build and these rows: 3 cleared, 0 lost, 0 held, 0 broken off\n", said)
        for text in (f"{ROUNDS} full-rows 59 tp-59-1: 5 of 5 bosses dead in 1800 s, 0 deaths, level 82",
                     f"{SETS} A 17 tp-17-1: 5 of 5 bosses dead in 1800 s, 0 deaths, level 82",
                     f"{SETS} A 18 tp-18-2: 5 of 5 bosses dead in 1800 s, 1 death, level 82"):
            self.assertIn(f"  cleared {text}\n", said)
        self.assertIn("rest settings: live's own, by the PM's word; the full runs were played with 65 % mana, 0 % "
                      "health and smart rest off\n", said)
        self.assertIn("restart test: R1 passed: five bots inside", said)
        self.assertIn(f"sets {SETS} {sha(self.runs / SETS / 'report.json')}, whose verdict was NOT asked: no bar of it "
                      "failed\n", said)
        self.assertNotIn("THE NORMAL TESTS", said)
        self.assertNotIn("goes by in silence", said)  # every world of the build was asked

    def test_the_whole_page_stays_as_it_is(self):
        """Word for word, whatever the rule learns of other dungeons: a yes, one over failed sets and a refusal."""
        pages = [self.goes_on()]
        self.verdict(("G6", "fail", "two bosses"), ("C7", "no data", "none"))
        self.full(LATER, ("A", 19, good.run()), ("B", 27, good.run(**LOST)), ("B", 28, good.run(crashed=True)))
        self.approvals = [f"failed_bar {SETS} G6 the owner knows it", f"lost_run {LATER} tp-27-2 two packs at once",
                          f"lost_run {LATER} tp-28-3 nobody knows what became of it"]
        pages.append(self.goes_on())
        self.approvals, self.beside, self.simple, self.guard = [], {}, [], None
        (self.runs / "20261220_170000-brc-again-12345678").mkdir()
        pages.append(self.answer()[1])
        said = "\n".join(pages).replace(self.build, "<build>").replace(self.judge, "<judge>")
        said = re.sub("[0-9a-f]{64}", "<sha256>", said.replace(str(self.data.resolve()), "<data>").replace(
            str(self.data), "<data>").replace("\\", "/"))
        self.assertEqual(said, PAGES.read_text(encoding="utf-8"))

    def test_what_the_release_takes_from_it_comes_from_the_stimuli_and_the_full_runs(self):
        yes = self.yes()
        self.assertEqual((yes.core, yes.judge), ("1" * 40, self.judge))
        self.assertEqual(yes.sql, ids.fingerprints(self.sql / name for name in SQL))
        self.assertEqual((yes.judged_rest, yes.strand_off), (False, False))

    def test_the_rest_settings_are_a_word_that_has_to_be_there(self):
        self.simple = [f"simple judged-rest {REASON}"]
        self.assertTrue(self.yes().judged_rest)
        self.assertIn("rest settings: the judged ones, by the PM's word; the full runs", self.goes_on())
        for lines in ([], [f"simple {REASON}"], [f"simple both-rests {REASON}"], ["simple live-rest because"],
                      [f"simple live-rest {REASON}", f"simple judged-rest {REASON}"]):
            with self.subTest(lines=lines):
                self.simple = lines
                self.refused("simple: no signed line.* write: simple .*live-rest")

    def test_another_dungeon_can_t_go_live_by_its_stimuli(self):
        self.dungeon = "tott"  # test_release_dungeons.py has the rule for that one
        self.refused(f"kind: {STIM} is of the kind dojo-brc-stim, and tott was asked for")

    def test_a_group_at_level_80_is_no_longer_named_once_one_was_played(self):
        self.full(SETS, ("A", 17, good.run()), ("B", 27, good.run(level=80)))
        said = self.goes_on()
        self.assertIn("boss fight\n", said)
        self.assertNotIn("a group at level 80", said)

    def test_a_reading_with_a_person_at_corla_is_named_and_no_longer_missing(self):
        folder, name, says = records.BESIDE["reading corla"]
        run = self.sessions(folder)
        (run / name).write_text(json.dumps(dict(says, format=1, source=self.source, paused=None)), encoding="utf-8")
        said = self.goes_on()
        self.assertNotIn("a person in the group at Corla", said)
        self.assertIn("NOT measured by anybody on this build: mod-leeroy's rules in a boss fight; ", said)
        self.assertIn(f"another reading of this build, which no line names: {folder}: corla-human", said)
        self.assertNotIn(f"{folder} corla-human 61", said)  # one boss is no full run

    def test_a_clash_that_was_read_is_no_longer_missing_either(self):
        folder, name, says = records.BESIDE["reading clash"]
        run = self.sessions(folder)
        for answer, missing in (("3 places to read for a clash", False), (says["answer"], False), (None, True),
                                ("empty: no proof that mod-leeroy's rules were on for all four bots", True)):
            (run / name).write_text(json.dumps(dict(says, format=1, source=self.source, paused=None, answer=answer)),
                                    encoding="utf-8")
            with self.subTest(answer=answer):
                self.assertEqual("mod-leeroy's rules in a boss fight" in self.goes_on(), missing)

    def test_a_reading_of_corla_that_says_wait_needs_a_line_of_its_own(self):
        """Also one that broke off behind its answer."""
        folder, name, says = records.BESIDE["reading corla"]
        run = self.sessions(folder)
        for more in ({}, dict(paused="the owner is in the game", left=[65]), dict(error="RA dropped")):
            with self.subTest(more=more):
                (run / name).write_text(json.dumps(dict(dict(says, format=1, source=self.source,
                                                             answer="the release waits"), **more)), encoding="utf-8")
                key = f"reading_run {folder} {sha(run / name)}"
                self.refused(f"reading_run: no signed line for {folder} {sha(run / name)} .*corla-human.*the release "
                             "waits" + "; it lacks a report of a run that came to its end" * bool(more))
                self.approvals = [f"{key} he plays a hunter and stands in no beam"]
                said = self.goes_on()
                self.assertIn(f"{key} he plays a hunter and stands in no beam", said)
                self.assertNotIn("which no line names", said)
                self.approvals = []

    def test_a_report_of_the_sets_is_named_with_each_bar_that_did_not_pass(self):
        path = self.verdict(("G2", "fail"), ("G3", "pass"), ("C6", "report"), ("C7", "no data"))
        self.approvals = [f"failed_bar {SETS} G2 the next build repairs it"]
        self.assertIn(f"sets {SETS} {sha(path)}, whose verdict was NOT asked: G2 fail, C7 no data\n", self.goes_on())
        self.verdict()
        self.approvals = [f"no_verdict {SETS} the judge was never asked"]
        self.assertIn(f"{sha(path)}, whose verdict was NOT asked: it has no bar\n", self.goes_on())
        path.unlink()
        self.assertIn(f"sets {SETS}: no report, so no verdict\n", self.goes_on())


class FailedSetsTest(SimpleCase):
    """Sets that ended in order and failed: nobody may sign for them without having read what failed."""
    WEAK = "1 bosses at 2%/s or more (needs 3): karsh=4.28"
    BARS = ("G3", "pass", "3/5"), ("G6", "fail", WEAK), ("G7", "no data", "never above 0"), ("C6", "report", "x=1")

    def first(self):
        return self.goes_on().splitlines()[0]

    def test_each_failed_bar_needs_a_line_of_its_own(self):
        self.verdict(*self.BARS, ("C2", "fail", "no free spot"))
        line = f"failed_bar {SETS} G6 <why it may go live all the same, at least 3 words>"
        said = self.refused(f"failed_bar: no signed line for {SETS} G6 [(]a bar of the sets that says fail: "
                            f"{self.WEAK.replace('(', '[(]').replace(')', '[)]')}[)]; write: {line}")
        self.assertIn(f"no signed line for {SETS} C2", said)
        for name in ("G3", "G7", "C6"):
            self.assertNotIn(f"{SETS} {name} ", said)
        self.approvals = [f"failed_bar {SETS} G6 the owner knows it"]
        self.assertNotIn(f"no signed line for {SETS} G6", self.refused(f"no signed line for {SETS} C2"))
        self.approvals.append(f"failed_bar {SETS} C2 the owner knows it")
        self.assertIn(f"used: failed_bar {SETS} G6 the owner knows it\n    for: a bar of the sets that says fail: "
                      f"{self.WEAK}\n", self.goes_on())

    def test_a_word_that_nobody_here_knows_is_no_pass(self):
        for word in ("partial", None):
            self.verdict(("G6", word, "half of it"))
            self.refused(f"failed_bar: no signed line for {SETS} G6 [(]a bar of the sets that says {word}: half of it")

    def test_a_line_for_a_bar_that_did_not_fail_fits_nothing(self):
        self.verdict(*self.BARS)
        self.approvals = [f"failed_bar {SETS} {name} the owner knows it" for name in ("G6", "G7")]
        self.refused(f"a line lacks anything here that it fits: failed_bar {SETS} G7")

    def test_the_yes_begins_with_it_in_plain_words(self):
        self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run()), ("A", 19, good.run(**LOST)),
                  ("A", 20, good.run(**LOST)), change=lambda state: state.update(
                      voids=[dict(state["runs"].pop(), void="game", at="12:00:05", state="open")]))
        self.verdict(*self.BARS, ("C1", "no data", "-"))
        self.approvals = [f"failed_bar {SETS} G6 the owner knows it", f"lost_run {SETS} tp-19-3 the owner knows it",
                          f"lost_run {SETS} tp-20-4 the owner knows it"]
        self.assertEqual(self.first(), f"THE NORMAL TESTS FAILED, {SETS}. 1 check failed: G6 ({self.WEAK}). 2 checks "
                                       "measured nothing: G7, C1. 1 of 3 full runs was lost, and 1 more that doesn't "
                                       f"count because it was disturbed. {SIGNED}")

    def test_one_that_the_guard_held_and_that_was_won_is_not_called_lost(self):
        self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run()), ("A", 19, good.run()), change=lambda state: (
            state.update(voids=[dict(state["runs"].pop(), void="game", at="12:00:05", state="open")])))
        self.verdict(*self.BARS)
        self.approvals = [f"failed_bar {SETS} G6 the owner knows it"]
        self.assertEqual(self.first(), f"THE NORMAL TESTS FAILED, {SETS}. 1 check failed: G6 ({self.WEAK}). 1 check "
                                       f"measured nothing: G7. {SIGNED}")

    def test_it_begins_with_it_whatever_else_there_is_to_say(self):
        other = dict(self.source, revisions=dict(self.source["revisions"], source=self.before))
        self.full(LATER, ("A", 19, good.run()), source=other)
        (self.runs / LATER / "report.json").write_text("{", encoding="utf-8")
        self.verdict(*self.BARS)
        self.approvals = [f"failed_bar {SETS} G6 the owner knows it"]
        self.assertIn(f"{LATER} is another build's, and its report.json can't be read\n", self.goes_on())
        self.assertIn(f"THE NORMAL TESTS FAILED, {SETS}. ", self.first())

    def test_bars_say_more_than_the_report_s_own_word(self):
        self.verdict(*self.BARS, ok=True)
        self.approvals = [f"failed_bar {SETS} G6 the owner knows it"]
        self.assertIn("THE NORMAL TESTS FAILED", self.first())

    def test_a_no_that_no_failed_bar_explains_needs_a_line_whatever_else_has_one(self):
        """The report's own reason is said, and a lost run that was signed is none."""
        ran = [("A", 17, good.run()), ("A", 18, good.run())]
        passed, empty = dict(name="G3", verdict="pass", detail="3/5"), dict(name="G7", verdict="no data", detail="-")
        nothing = "1 check measured nothing: G7. "
        for gates, more, why, rest in (
                ([passed, empty], {}, NO_REASON, nothing),
                ([empty], dict(void_error="guard-void.json is cut"), "void_error: guard-void.json is cut", nothing),
                ([passed], dict(shutdown_error="it still\u2014ran", left={"A": 2}, error=None),
                 "shutdown_error: it still-ran; left: {'A': 2}", "")):
            with self.subTest(why=why):
                self.full(SETS, *ran, ("A", 19, good.run(**LOST)), report=dict(
                    more, source=self.source, ok=False, gates=gates))
                self.approvals = [f"lost_run {SETS} tp-19-3 the owner knows it"]
                self.refused(f"no_verdict: no signed line for {SETS} [(]sets without a yes: {why}[)]")
                self.approvals.append(f"no_verdict {SETS} the owner knows it")
                self.assertEqual(self.first(), f"THE NORMAL TESTS FAILED, {SETS}. Why: {why}. {rest}1 of 3 full runs "
                                               f"was lost. {SIGNED}")
        self.approvals = [f"lost_run {SETS} tp-19-3 the owner knows it"]
        for word in ("error", "judge_error", "settle_error", "paused", "stopped_early"):
            self.verdict(("G3", "pass", "3/5"), **{word: "the reason"})
            self.refused(f"no_verdict: no signed line for {SETS} [(]sets without a yes: {word}: the reason[)]")

    def test_a_reason_beside_a_failed_bar_needs_its_line_too(self):
        self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run()))
        self.verdict(*self.BARS, shutdown_error="it still ran")
        self.approvals = [f"failed_bar {SETS} G6 the owner knows it"]
        self.refused(f"no_verdict: no signed line for {SETS} [(]sets without a yes: shutdown_error: it still ran[)]")

    def test_a_bar_that_is_there_twice_or_has_no_name_refuses(self):
        """Or one line would sign two."""
        for bars, odd in (((("G6", "fail", "x"), ("G6", "fail", "y")), "G6"), (((None, "pass", "x"),), "None"),
                          ((("G6", "pass", "x"), ("G6", "fail", "y")), "G6")):
            self.verdict(*bars)
            self.refused(f"{SETS}/report.json: a check without a name, or one that is there twice: {odd}")

    def test_sets_without_a_verdict_need_a_line_and_are_said_first_too(self):
        failed, unknown = "THE NORMAL TESTS FAILED", "NOBODY KNOWS WHETHER THE NORMAL TESTS PASSED"
        ran = [("A", 17, good.run()), ("A", 18, good.run())]
        passed = [dict(name="G3", verdict="pass", detail="3/5")]
        for report, head, why in ((None, unknown, "they left no report"),
                                  (dict(ok=True, gates=[]), unknown, "their report has no check"),
                                  (dict(ok=True), unknown, "their report has no check"),
                                  (dict(ok=False, gates=[]), failed, "their report has no check"),
                                  (dict(ok=False, gates=passed), failed, NO_REASON),
                                  (dict(gates=passed), failed, NO_REASON)):
            with self.subTest(report=report):
                self.full(SETS, *ran, report=report and dict(report, source=self.source))
                self.approvals = []
                self.refused(f"no_verdict: no signed line for {SETS} [(]sets without a yes: {why}[)]; "
                             f"write: no_verdict {SETS} <why it may go live all the same, at least 3 words>")
                self.approvals = [f"no_verdict {SETS} the owner knows it"]
                self.assertEqual(self.first(), f"{head}, {SETS}. Why: {why}. {SIGNED}")
        self.full(SETS, *ran, ("A", 19, good.run(**LOST)), report=None)
        self.approvals.append(f"lost_run {SETS} tp-19-3 the owner knows it")
        self.assertEqual(self.first(), f"{unknown}, {SETS}. Why: they left no report. 1 of 3 full runs was lost. "
                                       f"{SIGNED}")

    def test_sets_that_passed_or_that_nobody_played_need_none(self):
        self.full(LATER, report=None)
        self.assertNotIn("THE NORMAL TESTS", self.goes_on())
        self.full(LATER, ("A", 19, good.run()), report=None, source=dict(self.source, rows_sha256="8" * 64),
                  sql={"other": "1"})
        self.assertNotIn("THE NORMAL TESTS", self.goes_on())
        self.full(LATER, ("A", 19, good.run()), report=None)
        self.refused(f"no_verdict: no signed line for {LATER}")

    def test_a_detail_in_any_letters_can_be_printed(self):
        self.verdict(("G6", "fail", "karsh \u2014 \u2192 4.28"))
        self.approvals = [f"failed_bar {SETS} G6 the owner knows it"]
        self.assertIn("G6 (karsh - ? 4.28)", self.first())

    def test_every_folder_of_sets_is_asked_but_one_on_other_rows(self):
        self.full(LATER, ("A", 19, good.run()), source=dict(self.source, worldserver_sha256="9" * 64))
        self.verdict(("G6", "fail", "x"), folder=LATER, source=dict(self.source, worldserver_sha256="9" * 64))
        self.refused(f"failed_bar: no signed line for {LATER} G6")
        other = dict(self.source, rows_sha256="8" * 64)
        self.full(LATER, ("A", 19, good.run()), source=other, sql={"other": "1"})
        path = self.verdict(("G6", "fail", "x"), folder=LATER, source=other)
        said = self.goes_on()
        self.assertNotIn("THE NORMAL TESTS FAILED", said)
        self.assertIn(f"sets {LATER} {sha(path)}, whose verdict was NOT asked: G6 fail\n", said)


class FullRunTest(SimpleCase):
    def test_it_takes_three(self):
        self.full(SETS, ("A", 17, good.run()))
        self.refused("full runs: 2 cleared on this build and these rows before the restart test, and it takes 3")

    def test_a_clear_whose_folder_was_copied_counts_once(self):
        """Each run has a number of its own."""
        copy = SETS[:-8] + "c" * 8
        self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run()))
        shutil.copytree(self.runs / SETS, self.runs / copy)
        said = self.goes_on()
        self.assertIn("full runs on this build and these rows: 3 cleared, 0 lost", said)
        for n in (1, 2):
            self.assertRegex(said, f"(?m)^  cleared, not counted {copy} A {16 + n} tp-{16 + n}-{n}: a copy of the one "
                                   f"in {SETS}, 5 of 5 bosses dead in 1800 s")
        self.full(SETS, ("A", 17, good.run()))
        shutil.rmtree(self.runs / copy)
        shutil.copytree(self.runs / SETS, self.runs / copy)
        self.refused("full runs: 2 cleared on this build and these rows before the restart test, and it takes 3")

    def test_a_lost_one_needs_a_line_of_its_own_and_is_named(self):
        for run, text in ((good.run(**LOST), "2 of 5 bosses dead in 1800 s, 5 deaths, level 82"),
                          (good.run(duration=2701), "5 of 5 bosses dead in 2701 s"),
                          (good.run(manual=True), "5 of 5 bosses dead in 1800 s, 0 deaths, level 82, stopped at the"),
                          (good.run(killed=5, skip=("karsh",)), "4 of 5 bosses dead by its lines and 5 by its record")):
            with self.subTest(text=text):
                self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run()), ("A", 19, run))
                self.refused(f"lost_run: no signed line for {SETS} tp-19-3 .*{text}")
                self.approvals = [f"lost_run {SETS} tp-19-3 the group pulled two packs at once"]
                said = self.goes_on()
                self.assertIn("3 cleared, 1 lost, 0 held, 0 broken off", said)
                self.assertRegex(said, f"  lost {SETS} A 19 tp-19-3: {text}")
                self.approvals = []

    def test_one_whose_party_regrouped_is_none_of_the_three(self):
        """PM, 2027-01-01. It is named, and needs a line like any other that wasn't won."""
        again = good.run()
        again.record.update(schema=15, regroups=[dict(t=60, entry=39665)])
        self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run()), ("A", 19, again))
        self.refused(f"lost_run: no signed line for {SETS} tp-19-3 .*5 of 5 bosses dead in 1800 s")
        self.approvals = [f"lost_run {SETS} tp-19-3 the party regrouped at Rom'ogg"]
        said = self.goes_on()
        self.assertIn("3 cleared, 1 lost, 0 held, 0 broken off", said)
        self.assertIn(f"  lost {SETS} A 19 tp-19-3: 5 of 5 bosses dead in 1800 s", said)
        self.full(SETS, ("A", 17, good.run()), ("A", 19, again))
        self.approvals = [f"lost_run {SETS} tp-19-2 the party regrouped at Rom'ogg"]
        self.refused("full runs: 2 cleared on this build and these rows before the restart test, and it takes 3")

    def test_its_own_judge_asks_for_no_word_of_dungeon_clear(self):
        """The other dungeons need `success` too. Blackrock's rule is the one that its release was asked by."""
        last = good.run()
        last.record["result"] = "wipe"
        self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run()), ("A", 19, last))
        said = self.goes_on()
        self.assertIn("4 cleared, 0 lost, 0 held, 0 broken off", said)
        self.assertNotIn("NO CLEAR", said)

    def test_a_lost_one_says_when_its_party_regrouped(self):
        """Every boss may be dead in such a run, and nothing after it counts."""
        for at, said in (((), ""), ((600,), "; the party regrouped at 600 s, so it is no clear"),
                         ((600, 1500), "; the party regrouped at 600 s, 1500 s, so it is no clear")):
            with self.subTest(at=at):
                lost = good.run(duration=2701)
                lost.record["regroups"] = [dict(t=t, entry=39665, name="Rom'ogg Bonecrusher") for t in at]
                self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run()), ("A", 19, lost))
                self.refused(f"lost_run: no signed line for {SETS} tp-19-3 .*5 of 5 bosses dead in 2701 s, 0 deaths, "
                             f"level 82{said}[)]")

    def regrouped(self, **record):
        """A run that its judge calls a clear, and what dungeon-clear's record says of its party."""
        its = good.run()
        its.record.update(record)
        return its

    def test_one_whose_party_regrouped_is_no_clear_whatever_its_judge_says(self):
        """This judge knows nothing of it yet (PM, 2027-01-01)."""
        gone = self.regrouped(schema=15, regroups=[dict(t=600, entry=39665, name="Rom'ogg Bonecrusher")])
        self.full(SETS, ("A", 17, good.run()), ("A", 18, gone))
        self.refused("full runs: 2 cleared on this build and these rows before the restart test, and it takes 3")
        self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run()), ("A", 19, gone))
        text = "5 of 5 bosses dead in 1800 s, 0 deaths, level 82; the party regrouped at 600 s, so it is no clear"
        self.refused(f"lost_run: no signed line for {SETS} tp-19-3 [(]a full run on this build and these rows that was "
                     f"lost: {text}[)]")
        self.approvals = [f"lost_run {SETS} tp-19-3 the group pulled two packs at once"]
        said = self.goes_on()
        self.assertIn("3 cleared, 1 lost, 0 held, 0 broken off", said)
        self.assertIn(f"  lost {SETS} A 19 tp-19-3: {text}\n", said)
        self.approvals = []
        self.hold_in(SETS, "tp-19-3")
        self.refused(f"lost_run: no signed line for {SETS} tp-19-3 .*lost and held by the guard [(]game[)], {text}")

    def test_one_of_which_nobody_can_read_whether_it_regrouped_is_none_either(self):
        """From its record's form 15 on dungeon-clear always says it."""
        for record in (dict(schema=15), dict(schema=16), dict(schema=15, regroups=None), dict(schema=15, regroups={}),
                       dict(schema=15, regroups=["x"]), dict(schema=15, regroups=[dict(entry=39665)]),
                       dict(schema=14, regroups=None)):
            with self.subTest(record=record):
                self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run()), ("A", 19, self.regrouped(**record)))
                self.refused(f"lost_run: no signed line for {SETS} tp-19-3 .*level 82; nobody can read whether its "
                             "party regrouped, so it is no clear[)]")

    def test_the_page_says_if_the_build_doesn_t_record_it(self):
        line = "NOT known: whether the party of a cleared run regrouped. This build doesn't record it\n"
        self.assertIn(line, self.goes_on())
        for record, there in ((dict(schema=14), True), (dict(schema=15, regroups=[]), False)):
            with self.subTest(record=record):
                for folder in (ROUNDS, SETS):
                    self.rewrite(folder, lambda state: [entry["record"].update(record) for entry in state["runs"]])
                self.assertEqual(line in self.goes_on(), there)

    def test_it_says_so_beside_a_lost_one_as_well(self):
        self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run()), ("A", 19, good.run(**LOST)))
        self.approvals = [f"lost_run {SETS} tp-19-3 the group pulled two packs at once"]
        self.assertIn("NOT known: whether the party of a cleared run regrouped", self.goes_on())

    def test_a_signed_place_in_the_source_answers_it(self):
        """A build may be unable to regroup, which no record of its runs says (PM, 2027-01-02)."""
        line, place = "NOT known: whether the party", "only the raids' code calls the revival"
        self.approvals = [f"no_regroup {self.build} {place}"]
        said = self.goes_on()
        self.assertNotIn(line, said)
        self.assertIn(f"  used: no_regroup {self.build} {place}\n    for: this build's party can't regroup in this "
                      "dungeon\n", said)
        for signed, why in ((f"no_regroup {self.build}", "a line lacks a reason of at least 3 words"),
                            (f"no_regroup {'0' * 40} {place}", "a line lacks anything here that it fits")):
            with self.subTest(signed=signed):
                self.approvals = [signed]
                self.refused(f"approvals: {why}: no_regroup")
        for folder in (ROUNDS, SETS):  # a record that says it needs no line
            self.rewrite(folder, lambda state: [entry["record"].update(schema=15, regroups=[])
                                                for entry in state["runs"]])
        self.approvals = [f"no_regroup {self.build} {place}"]
        self.refused("approvals: a line lacks anything here that it fits: no_regroup")

    def test_a_lost_one_says_why_in_dungeon_clear_s_own_words(self):
        """In letters that every console can print."""
        why = "run disabled: Onges died and no one left alive\ncan resurrect \u2014 killed by Rom'ogg \u2192 his chains"
        said = "run disabled: Onges died and no one left alive can resurrect - killed by Rom'ogg [?] his chains"
        lost = good.run(**LOST)
        lost.record["failReason"] = why
        self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run()), ("A", 19, lost))
        self.refused(f"lost_run: no signed line for {SETS} tp-19-3 .*2 of 5 bosses dead in 1800 s, 5 deaths, level 82; "
                     f"{said}[)]")
        self.broke(("A", 17, good.run()), ("A", 18, good.run()))
        self.listed(dict(planId="tp-20-3", result="wipe", failReason="party wiped on Corla"))
        self.refused(f"lost_run: no signed line for {SETS} tp-20-3 .*own list says: wipe; party wiped on Corla[)]")

    def test_one_that_the_guard_held_counts_for_nothing_and_needs_a_line_if_it_was_lost(self):
        """Only where nobody can have been inside yet did it never begin: the dojo's own rule (SETUP_FAULTS)."""
        ran = [(good.run(), False), (good.run(**LOST), True)]
        for stage, lost in (("spawning_bots", False), ("provisioning", False), ("grouping", False),
                            ("teleporting", True), ("starting", True), (None, True)):
            setup = good.run(**LOST)
            setup.record.update(result="setup_failed", setupStage=stage)
            ran.append((setup, lost))
        for run, lost in ran:
            self.approvals = []
            self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run()), ("A", 19, run))
            self.hold_in(SETS, "tp-19-3")
            if lost:
                self.refused(f"lost_run: no signed line for {SETS} tp-19-3 [(]a full run on this build and these rows "
                             "that was lost and held by the guard [(]game[)], 2 of 5 bosses dead in 1800 s, 5 deaths")
                self.approvals = [f"lost_run {SETS} tp-19-3 the group pulled two packs"]
            said = self.goes_on()
            self.assertIn("3 cleared, 0 lost, 1 held, 0 broken off", said)
            self.assertIn(f"  held {SETS} A 19 tp-19-3: by the guard (game)", said)
        self.hold_in(SETS, "tp-18-2")
        self.refused("full runs: 2 cleared")

    def hold_in(self, folder, plan):
        said = dict(rule="r", unreadable=[], void=[dict(hold=1.0, instance="x", reason="game", at="12:00:05", tries=[
            dict(plan=plan, set="A", seed=19, state="open")])])
        (self.runs / folder / "guard-void.json").write_text(json.dumps(said), encoding="utf-8")

    def test_one_that_the_runner_took_out_for_the_guard_is_held_too(self):
        def held(state):
            state["voids"] = [dict(state["runs"].pop(), void="game", at="12:00:05", state="open")]
        self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run()), ("A", 19, good.run()), change=held)
        self.assertIn(f"  held {SETS} A 19 tp-19-3: by the guard (game)", self.goes_on())
        lost = good.run(**LOST)
        lost.record["failReason"] = "party wiped on Karsh"
        self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run()), ("A", 19, lost), change=held)
        said = (f"{SETS} tp-19-3 [(]a full run on this build and these rows that was lost and held by the guard "
                "[(]game[)], 2 of 5 bosses dead in 1800 s, 5 deaths, level 82; party wiped on Karsh[)]")
        self.refused(f"lost_run: no signed line for {said}")

    def test_one_that_the_runner_took_out_without_its_record_counts_by_dungeon_clear_s_own_list(self):
        def held(state):
            state["voids"] = [dict(state["runs"].pop(), record=None, void="game", at="12:00:05", state="open")]
        self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run()), ("A", 19, good.run()), change=held)
        self.listed(dict(planId="tp-18-2", result="success"))
        self.assertIn(f"  held {SETS} A 19 tp-19-3: by the guard (game), it left no record\n", self.goes_on())
        for still_there in (False, True):  # whether the runner has taken it out of its runs yet
            if still_there:
                self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run()), ("A", 19, good.run(crashed=True)))
                self.hold_in(SETS, "tp-19-3")
            self.listed(dict(planId="tp-19-3", result="wipe", failReason="party wiped on Corla"))
            self.refused(f"lost_run: no signed line for {SETS} tp-19-3 .*lost and held by the guard [(]game[)], "
                         "dungeon-clear's own list says: wipe; party wiped on Corla[)]")
            self.listed("{", dict(planId="tp-18-2", result="success"))  # that line may be this run's
            self.refused(f"lost_run: no signed line for {SETS} tp-19-3 .*lost and held by the guard [(]game[)], it "
                         "left no record, and dc_testruns.jsonl: its line 1 can't be read[)]")

    def test_one_whose_world_crashed_needs_that_world_s_line_and_no_other(self):
        self.ends[SETS, 1] = self.ends[SETS, "s1"] = CRASHED
        self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run()), ("A", 19, good.run(crashed=True)))
        said = self.refused(f"crash: no signed line for worldserver-20261220_120100.out .*a world of {SETS}")
        self.assertNotIn("lost_run", said)
        logs = [self.realm.logs / "worldserver-20261220_120100.out", self.runs / SETS / "s1/Server.log"]
        self.approvals = [f"crash {name} {sha(path)} the power went out here" for name, path in zip(
            (logs[0].name, f"{SETS}/s1/Server.log"), logs)]
        self.assertIn(f"  lost {SETS} A 19 tp-19-3: its world crashed", self.goes_on())
        self.verdict(("G3", "pass", "3/5"))
        self.refused(f"no_verdict: no signed line for {SETS} [(]sets without a yes: {NO_REASON}[)]")
        self.approvals.append(f"no_verdict {SETS} the owner knows it")
        self.assertIn(f"THE NORMAL TESTS FAILED, {SETS}. Why: {NO_REASON}. 1 of 3 full runs was lost. ", self.goes_on())

    def test_one_without_a_record_whose_world_ended_in_order_is_a_lost_one(self):
        self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run()), ("A", 19, good.run(crashed=True)))
        self.refused(f"lost_run: no signed line for {SETS} tp-19-3 .*it left no record")
        self.listed(dict(planId="tp-19-3", result="success"))  # the judge can't read it there, so it says nothing
        self.refused(f"lost_run: no signed line for {SETS} tp-19-3 .*it left no record")

    def test_while_one_is_being_played_nobody_says_yes(self):
        def playing(state):
            state["runs"][-1].update(record=None, pending=True)
        self.full(LATER, ("A", 17, good.run()), change=playing)
        self.rewrite(LATER, lambda state: state["sessions"][0].pop("closed"))
        shutil.rmtree(self.beside_file["restart"].parent)
        self.beside.pop("restart")
        for path in self.realm.logs.glob("worldserver-20261220_1[89]*"):
            path.unlink()
        said = self.refused(f"{LATER}: seed 17 is still being played")
        self.assertNotIn("crash: ", said)
        self.full(SETS, ("A", 17, good.run()))
        self.refused("full runs: 2 cleared on this build and these rows before the restart test, and it takes 3; those "
                     f"of {LATER}, which is still being played, aren't counted yet")

    def test_one_whose_world_ended_by_itself_is_no_longer_being_played(self):
        """Its runner was there and wrote down that the world didn't stop as it was asked to."""
        self.ends[LATER, 1] = CRASHED
        self.full(LATER)
        self.rewrite(LATER, lambda state: state["sessions"][0].update(closed=False))
        shutil.rmtree(self.beside_file["restart"].parent)
        self.beside.pop("restart")
        for path in self.realm.logs.glob("worldserver-20261220_1[89]*"):
            path.unlink()
        said = self.refused("crash: no signed line for worldserver-20261220_160100.out")
        self.assertNotIn("still being played", said)

    def test_one_that_was_never_settled_is_named_once_another_world_has_run(self):
        def cut(state):
            state["inflight"] = dict(set="A", seed=19, session="s1", plan="tp-19-3")
            state["runs"][-1].update(record=None, pending=True)
        self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run()), ("A", 20, good.run()), change=cut)
        self.rewrite(SETS, lambda state: state["sessions"][0].pop("closed"))
        said = self.goes_on()
        self.assertIn("3 cleared, 0 lost, 0 held, 2 broken off", said)
        for text in ("19 tp-19-3", "20 tp-20-3"):
            self.assertIn(f"  broken off {SETS} A {text}: its runner stopped before it wrote down how it ended", said)

    def broke(self, *ran):
        """Sets whose runner stopped under the last of these, and under one more that it knew no launch of."""
        def cut(state):
            state["runs"][-1].update(record=None, pending=True)
            state["inflight"] = dict(set="A", seed=21, session="s1", plan="tp-21-9")
        self.full(SETS, *ran, ("A", 20, good.run()), change=cut)
        self.rewrite(SETS, lambda state: state["sessions"][0].pop("closed"))

    def test_one_whose_runner_stopped_counts_by_dungeon_clear_s_own_list(self):
        """The runner also gives up after it read the record, if the group wore or rested otherwise."""
        self.broke(("A", 17, good.run()), ("A", 18, good.run()))
        self.listed(dict(planId="tp-1", result="wipe"), dict(planId="tp-20-3", result="wipe", level=82),
                    dict(planId="tp-21-9", result="success", level=82))
        said = self.refused(f"lost_run: no signed line for {SETS} tp-20-3 .*dungeon-clear's own list says: wipe")
        self.assertNotIn(f"lost_run: no signed line for {SETS} tp-21-9", said)
        self.approvals = [f"lost_run {SETS} tp-20-3 the group pulled two packs at once"]
        said = self.goes_on()
        self.assertIn("3 cleared, 1 lost, 0 held, 0 broken off", said)
        self.assertIn(f"  cleared, not counted {SETS} A 21 tp-21-9: its runner stopped before it wrote down how it "
                      "ended, and dungeon-clear's own list says: success; nobody checked what its group wore", said)
        self.broke(("A", 17, good.run()))
        self.refused("full runs: 2 cleared")

    def test_a_line_of_that_list_that_nobody_can_read_may_be_a_lost_one(self):
        self.broke(("A", 17, good.run()), ("A", 18, good.run()))
        self.listed(dict(planId="tp-21-9", result="success"), '{"planId": "tp-20-')
        said = self.refused(f"lost_run: no signed line for {SETS} tp-20-3 .*dc_testruns.jsonl: its line 2 can't be "
                            "read")
        self.assertNotIn(f"lost_run: no signed line for {SETS} tp-21-9", said)

    def test_one_of_a_reading_or_for_a_person_to_read_is_named_and_counts_for_nothing(self):
        for folder, name in ((LIKE, "like-live"), (ALONE, "A")):
            with self.subTest(folder=folder):
                self.full(folder, (name, 66, good.run(**LOST)))
                self.refused(f"lost_run: no signed line for {folder} tp-66-1 .*2 of 5 bosses dead")
                self.approvals = [f"lost_run {folder} tp-66-1 the group pulled two packs at once"]
                self.assertIn("3 cleared, 1 lost", self.goes_on())
                self.approvals = []
                self.full(folder, (name, 66, good.run()))
                said = self.goes_on()
                self.assertIn("3 cleared, 0 lost", said)
                self.assertIn(f"  cleared, not counted {folder} {name} 66 tp-66-1: a reading, or a run for a person to "
                              "read, 5 of 5 bosses dead", said)
        self.full(SETS, ("A", 17, good.run()))
        self.refused("full runs: 2 cleared")

    def lab(self, word, **more):
        """The clash: a full run in dungeon-clear's lab, whose record is none of a plan's."""
        record = dict(batchId="tp-69-1", end=word, endedAt=int(began(CLASH).timestamp() + 2400) * 1000)
        self.full(CLASH, ("clash", 69, good.run()), change=lambda state: state["runs"][-1].update(
            dict(dict(record=record), **more)))

    def test_one_in_the_lab_is_won_by_its_goal_s_word_alone(self):
        self.lab("goal")
        self.assertIn(f"  cleared, not counted {CLASH} clash 69 tp-69-1: with a person in the group, and "
                      "dungeon-clear's lab says: goal, which is Obsidius's death and no word of the other four",
                      self.goes_on())
        for word in ("wipe", "timeout", "dc-disabled", "error:party aborted", "objective-killed", "a new word", None):
            with self.subTest(word=word):
                self.lab(word)
                self.refused(f"lost_run: no signed line for {CLASH} tp-69-1 .*dungeon-clear's lab says: {word}")

    def test_the_clash_names_no_objective_or_the_lab_would_have_another_word_for_it(self):
        """DcLabJob.cpp scores `objective-killed` for a scenario with an objective alone, and `goal` for its goal."""
        clash, corla = (json.loads((records.ROOT / f"dojo/lab/scenarios/brc/{name}-human.json").read_text(
            encoding="utf-8")) for name in ("full", "corla"))
        self.assertEqual((clash["geometry"]["objective"], clash["goal"]["kill"]), (0, "pack:obsidius"))
        self.assertTrue(corla["geometry"]["objective"])

    def test_one_that_a_reading_s_runner_stopped_under_counts_by_either_list(self):
        def cut(state):
            [run] = state["runs"]
            del run["manual"], run["crashed"]
            run.update(record=None, cut="RA dropped")
            state["faults"] = [dict(set="like-live", seed=67, session="s1", plan="tp-67-9", cut=True)]
        self.full(LIKE, ("like-live", 66, good.run()), change=cut)
        said = self.goes_on()
        self.assertIn("3 cleared, 0 lost, 0 held, 2 broken off", said)
        for text in ("66 tp-66-1", "67 tp-67-9"):
            self.assertIn(f"  broken off {LIKE} like-live {text}: its runner stopped", said)
            self.assertEqual(said.count(f"{LIKE} like-live {text}"), 1)
        self.listed(dict(planId="tp-66-1", result="wipe"), dict(planId="tp-67-9", result="aborted"))
        said = self.refused(f"lost_run: no signed line for {LIKE} tp-66-1 .*own list says: wipe")
        self.assertIn(f"lost_run: no signed line for {LIKE} tp-67-9", said)
        self.full(LIKE, ("like-live", 66, good.run()))
        self.lab("", record=None, cut=True)
        self.assertIn(f"  broken off {CLASH} clash 69 tp-69-1: its runner stopped", self.goes_on())
        self.listed(dict(batchId="tp-69-1", end="wipe"), path=self.runs / CLASH / "lab" / "labruns.jsonl")
        self.refused(f"lost_run: no signed line for {CLASH} tp-69-1 .*dungeon-clear's lab says: wipe")

    def test_one_of_a_reading_whose_world_crashed_needs_that_world_s_line_and_no_other(self):
        self.ends[LIKE, 1] = CRASHED
        self.full(LIKE, ("like-live", 66, good.run()), change=lambda state: state["runs"][-1].update(
            record=None, gone=True))
        said = self.refused("crash: no signed line for worldserver-20261220_140100.out")
        self.assertNotIn("lost_run", said)

    def test_one_on_other_rows_is_named_and_counts_for_nothing(self):
        other = dict(self.source, rows_sha256="8" * 64)
        for run in (good.run(), good.run(**LOST)):
            self.full("20261220_070000-brc-rounds-ffffffff", ("full-again", 58, run), source=other, sql={"other": "1"})
            self.put_rounds("20261220_070000-brc-rounds-ffffffff", other)
            said = self.goes_on()
            self.assertIn("full runs on this build and these rows: 3 cleared, 0 lost", said)
            self.assertRegex(said, "not counted, on other rows: 20261220_070000-brc-rounds-ffffffff full-again 58 "
                                   "tp-58-1: [25] of 5 bosses dead")

    def put_rounds(self, folder, source):
        report = json.loads(self.beside_file["rounds"].read_text(encoding="utf-8"))
        (self.runs / folder / "rounds-report.json").write_text(
            json.dumps(dict(report, source=source, rounds=[], full=None)), encoding="utf-8")

    def test_one_on_another_server_of_the_same_commit_counts_only_when_it_is_lost(self):
        """Building again would else wipe a loss out."""
        other = dict(self.source, worldserver_sha256="9" * 64)
        self.full(LATER, ("A", 19, good.run()), source=other)
        said = self.goes_on()
        self.assertIn("3 cleared, 0 lost", said)
        self.assertIn(f"  cleared, not counted {LATER} A 19 tp-19-1: not on the stimuli's server, commits and rows, "
                      "5 of 5", said)
        self.full(LATER, ("A", 19, good.run(**LOST)), source=other)
        self.refused(f"lost_run: no signed line for {LATER} tp-19-1")

    def test_one_that_ended_after_the_restart_test_had_begun_does_not_count(self):
        """That test killed a world, and the characters that the run was played with came through it."""
        late = "20261220_210000-brc-sets-99999999"
        self.full(SETS, ("A", 17, good.run()))
        self.full(late, ("A", 18, good.run()))
        self.refused("full runs: 2 cleared")
        self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run()))
        self.full(late, ("A", 19, good.run()))
        self.assertIn(f"  cleared, not counted {late} A 19 tp-19-1: after the restart test had begun, 5 of 5",
                      self.goes_on())
        self.full(late, ("A", 19, good.run(**LOST)))
        self.refused(f"lost_run: no signed line for {late} tp-19-1")

    def test_the_first_of_two_restart_tests_ends_the_counting(self):
        older, killed = self.restarted(14), "worldserver-20261220_144100.out"
        self.approvals = [f"restart_run {older.parent.name} a bot was missing and we tried again",
                          f"crash {killed} {sha(self.realm.logs / killed)} that test killed it on purpose"]
        self.full(LATER, ("A", 19, good.run()))
        self.assertIn(f"  cleared, not counted {LATER} A 19 tp-19-1: after the restart test had begun", self.goes_on())

    def test_one_that_was_still_going_on_then_does_not_count_either(self):
        begun = "20261220_173000-brc-sets-99999999"
        self.full(SETS, ("A", 17, good.run()))
        self.full(begun, ("A", 18, good.run()), minutes=25)
        self.refused("full runs: 2 cleared")
        self.full(begun, ("A", 18, good.run(duration=1500)), minutes=25)
        self.goes_on()

    def test_a_short_try_is_no_full_run(self):
        self.full(ROUNDS, ("obsidius-rows", 82, good.run(**LOST)), ("full-rows", 59, good.run()))
        said = self.goes_on()
        self.assertNotIn("obsidius-rows", said)
        self.full(ROUNDS, ("a new round", 82, good.run()), ("full-rows", 59, good.run()))
        self.refused(f"judge, results of {ROUNDS}: .*a new round")

    def test_a_fault_is_named_and_one_that_lost_needs_a_line(self):
        fault = dict(set="A", seed=19, session="s1", plan="tp-19-9", why="cut off before its launch")
        self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run()), faults=[fault])
        self.assertIn(f"  no run {SETS} A 19 tp-19-9: cut off before its launch\n", self.goes_on())
        self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run()), faults=[dict(fault, result="success")])
        self.assertIn(f"  no run {SETS} A 19 tp-19-9: cut off before its launch\n", self.goes_on())
        self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run()), faults=[dict(fault, why="gear", result="wiped")])
        self.refused(f"lost_run: no signed line for {SETS} tp-19-9 .*gear; its result: wiped")
        why = "record: party of four, result wiped"
        self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run()), faults=[dict(fault, why=why)])
        self.refused(f"lost_run: no signed line for {SETS} tp-19-9 .*{why}; its result: not kept")
        self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run()), faults=[
            dict(fault, why="record: the run's setup failed", setupStage="login", failReason="a bot never came")])
        self.assertIn(f"  no run {SETS} A 19 tp-19-9: record: the run's setup failed\n", self.goes_on())
        self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run()), faults=[dict(fault, void="game")])
        self.assertIn(f"  held {SETS} A 19 tp-19-9: by the guard (game)", self.goes_on())
        self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run()), faults=[
            dict(fault, void="game", why="gear", result="wiped")])
        self.refused(f"lost_run: no signed line for {SETS} tp-19-9 .*lost and held by the guard [(]game[)], gear; its "
                     "result: wiped")

    def test_a_part_that_nobody_here_knows_may_be_one(self):
        """Wherever the runner wrote it down: a new part of the rounds or of a reading."""
        new = dict(set="new-part", seed=19, session="s1", plan="tp-19-9", why="cut off before its launch")
        for where, entries in (("runs", None), ("voids", [dict(new, void="game", record=None, manual=False)]),
                               ("faults", [new]), ("faults", [dict(new, cut=True)]), ("inflight", new)):
            with self.subTest(where=where):
                self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run()), change=lambda state: state.update(
                    {where: entries or [*state["runs"][:-1], dict(state["runs"][-1], set="new-part")]}))
                self.refused(f"judge, results of {SETS}: .*nobody knows whether new-part is a full run")


class EvidenceTest(SimpleCase):
    def test_an_error_about_the_dungeon_in_a_boot_refuses(self):
        self.errors = (*records.ERRORS, "Creature entry 39665 has no script")
        self.full(ROUNDS, ("full-rows", 59, good.run()))
        self.refused(f"G1 fail in the boots of {ROUNDS}")

    def test_so_does_one_in_a_boot_whose_runs_were_all_lost(self):
        self.approvals = [f"lost_run {LATER} tp-19-1 the group pulled two packs at once"]
        self.full(LATER, ("A", 19, good.run(**LOST)))
        self.assertIn(f"G1 pass, by the judge's own code, in the boots of {LATER}", self.goes_on())
        self.errors = (*records.ERRORS, "Creature entry 39665 has no script")
        self.full(LATER, ("A", 19, good.run(**LOST)))
        self.refused(f"G1 fail in the boots of {LATER}")

    def test_sets_that_never_came_to_a_boot_have_none_to_ask(self):
        self.full(LATER)
        self.rewrite(LATER, lambda state: state.update(sessions=[]))
        self.assertNotIn(f"in the boots of {LATER}", self.goes_on())

    def test_a_boot_s_log_that_is_gone_or_cut_refuses(self):
        for name in ("Errors", "Server"):
            self.full(ROUNDS, ("full-rows", 59, good.run()))
            path = self.runs / ROUNDS / "s1" / f"boot-{name}.log"
            path.write_bytes(path.read_bytes()[:-3])
            self.refused(f"{ROUNDS}: its s1/boot-{name}.log isn't as it was kept")
            path.unlink()
            self.refused(f"{ROUNDS}: its s1/boot-{name}.log can't be read")

    def test_rows_that_are_no_longer_the_played_ones_refuse(self):
        with open(self.sql / "blackrock-caverns.sql", "a", encoding="utf-8") as file:
            file.write("-- one line more\n")
        self.refused("rows' files are not those that it was played on")

    def test_a_state_whose_rows_are_not_its_source_s_refuses(self):
        self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run()), rows={"creature": "9"})
        self.refused(f"{SETS}: its rows aren't those that its source was hashed from")

    def test_every_counted_run_has_to_lie_in_the_guard_s_watch(self):
        self.guard = records.WATCHED  # from ten o'clock, and the rounds were played at eight
        self.refused("a line lacks the guard's watch over claude-brc's worldserver-20261220_080100.out")

    def test_so_has_every_world_of_the_stimuli(self):
        self.guard = ("watched from 2026-12-20 07:00:00 to 2026-12-20 09:50:00: claude-brc\n"
                      "watched from 2026-12-20 11:50:00 to 2026-12-20 18:00:00: claude-brc\n")
        self.refused("a line lacks the guard's watch over claude-brc's worldserver-20261220_100100.out")

    def test_a_full_run_whose_world_left_no_output_refuses(self):
        (self.realm.logs / "worldserver-20261220_120100.out").unlink()
        self.refused(f"REFUSED: {SETS}: s1: no output of its world is there")  # and no line signs that
        self.sessions(CONTROL)
        for folder in (ROUNDS, CONTROL):
            log = self.runs / folder / "s1" / "Server.log"
            kept = log.read_bytes()
            log.unlink()
            self.refused(f"REFUSED: {folder}: its s1/Server.log is missing")
            log.write_bytes(kept)

    def test_a_world_that_crashed_in_any_run_of_the_build_needs_its_line(self):
        """Also one of a control run, of a reading or of the rounds, which no other line names."""
        for folder in (CONTROL, "20261220_150000-brc-live-clash-eeeeeeee", "20261220_170000-tott-tries-x-1234abcd"):
            with self.subTest(folder=folder):
                run = self.sessions(folder, ends=(ENDED, CRASHED))
                output = f"worldserver-{began(folder) + timedelta(minutes=21):{records.STAMP}}.out"
                self.refused(f"crash: no signed line for {output}")
                shutil.rmtree(run)
                (self.realm.logs / output).unlink()

    def test_a_line_for_one_is_signed_only_if_the_server_didn_t_crash(self):
        (self.runs / LATER).mkdir()
        self.realm.world("16:01", CRASHED)
        self.refused("crash: no signed line for worldserver-20261220_160100.out .*a cause that was found and that lies "
                     "outside the code that goes live: the PC restarted or the world was killed on purpose, and not "
                     "because it hung, of which no log has a word; never for a crash of the server")

    def test_a_crash_of_the_server_refuses_whatever_is_signed(self):
        """The owner's rule begins with it: the server didn't crash on this build (PM, 2027-01-01)."""
        (self.runs / LATER).mkdir()
        for word in ("ABORTED", "ASSERTION FAILED", "FATAL ERROR"):
            with self.subTest(word=word):
                world = self.realm.world("16:01", f"a line before it\n>> {word}\n\nand where it was")
                self.approvals = [f"crash {world.name} {sha(world)} somebody killed it on purpose"]
                self.refused(f"{LATER}: the server crashed, and no signed line lifts that: {world.name} says itself "
                             "why it ended")
        world = self.realm.world("16:01", CRASHED)
        self.approvals = [f"crash {world.name} {sha(world)} somebody killed it on purpose"]
        self.goes_on()

    def test_so_does_its_dump_in_the_time_of_any_run_of_the_build(self):
        """An access violation has no word in the world's own output (2026-12-24), and one came after the last line of
        a world that had played everything."""
        self.another(records.BEFORE)
        (self.runs / LATER).mkdir()
        self.realm.world("16:01")
        (self.realm.server.parent / "Crashes").mkdir()  # the yes says whether it is there
        before = self.goes_on()
        for hour, folder in ((8.5, ROUNDS), (10.5, STIM), (12.5, SETS), (16.1, LATER),
                             (18.5, "20261220_180000-brc-restart")):
            with self.subTest(folder=folder):
                dump = self.realm.dump(hour)
                self.refused(f"{folder}: the server crashed, and no signed line lifts that: {re.escape(dump.name)}")
                dump.unlink()
        self.realm.dump(-8.78)  # under another build's run
        self.realm.dump(16.1, "020e207d73eb_worldserver.exe_[20-12_16-6-0].txt")
        self.assertEqual(self.goes_on(), before)

    def test_a_yes_names_the_folder_in_which_it_found_none(self):
        """The server makes it at its first crash, so a folder that isn't there says only that none came before."""
        self.another(records.BEFORE)
        where = str(self.realm.server.parent / "Crashes")
        self.assertIn(f"crash dumps from the time of this build's runs: none in {where}, which isn't there: the server "
                      "makes it at its first crash\n", self.goes_on())
        self.realm.dump(-8.78)  # under that run
        self.assertIn(f"crash dumps from the time of this build's runs: none in {where}\n", self.goes_on())

    def test_without_the_server_beside_it_nobody_knows_whether_that_is_the_place(self):
        self.realm.server.unlink()
        self.refused(f"{SETS}: its worlds can't be read [(]ValueError: no worldserver.exe in "
                     f"{re.escape(str(self.realm.server.parent))}, and it leaves its crash dumps beside itself")
        self.refused("the worlds between two builds can't be read [(]ValueError: no worldserver.exe in ")

    def test_one_in_a_session_that_went_on_after_another_build_s_run_is_its_own(self):
        self.sessions(CONTROL, ends=(ENDED, ENDED))  # the second one begins at 11:20
        self.sessions("20261220_111000-brc-control-88888888", source=dict(
            self.source, revisions=dict(self.source["revisions"], source="c" * 40)))
        self.goes_on()
        self.realm.dump(11.4)
        self.refused(f"{CONTROL}: the server crashed, and no signed line lifts that: ")

    def test_a_world_of_a_folder_that_names_no_build_is_this_build_s_after_its_first_run(self):
        folder = self.runs / "20261220_170000-brc-something"
        folder.mkdir()
        self.realm.world("17:01", CRASHED)
        self.refused("crash: no signed line for worldserver-20261220_170100.out")

    def test_so_is_one_of_an_empty_folder_of_sets(self):
        (self.runs / LATER).mkdir()
        self.realm.world("16:01", CRASHED)
        self.refused(f"crash: no signed line for worldserver-20261220_160100.out .*a world of {LATER}")

    def test_a_folder_of_a_kind_that_nobody_here_knows_refuses_with_its_name(self):
        """The next new command may play full runs in it. A name without a date is none of a runner's."""
        for name in ("20261220_170000-brc-again-12345678", "20261220_170000-brc-restart-2nd", "20261220_170000-x",
                     "20261220_170000-tjs-sets-12345678", "20261220_170000-sc-full", "20261220_170000-brc-sets",
                     "runs by hand"):
            with self.subTest(name=name):
                (self.runs / name).mkdir()
                self.refused(f"{name}: nobody here knows what is played in a folder of this kind, and it may be full "
                             "runs")
                (self.runs / name).rmdir()

    def test_every_kind_that_is_played_on_the_machine_is_known(self):
        for kind in ("brc-diag", "brc-control", "tott-stim", "tott-sets", "tott-reading-ozumat", "tott-tries-ghursha",
                     "tottdiag-stim", "tjs-full", "sc-full", "beside"):
            (self.runs / f"20261220_170000-{kind}-12345678").mkdir()
        self.goes_on()

    def test_a_world_that_may_still_be_up_is_not_called_a_crashed_one(self):
        """While Strand's own test is being played its last world simply runs."""
        self.no_strand()
        self.approvals = [StrandTest.LINE]
        self.realm.strand(20, PROBE, source=self.source, worlds=[CRASHED, CRASHED], killed=True)
        said = self.refused("crash: no signed line for worldserver-20261220_200600.out .*is still up, or was cut off: "
                            "no world has started since")
        self.assertRegex(said, r"crash: no signed line for worldserver-20261220_200100.out \S+ \(a world of \S+ "
                               "that did not end in order; ")

    def test_only_the_newest_restart_test_explains_a_world_that_was_killed(self):
        older, name = self.restarted(14), "worldserver-20261220_144100.out"
        self.approvals = [f"restart_run {older.parent.name} a bot was missing and we tried again"]
        self.refused(f"crash: no signed line for {name} ")
        self.approvals.append(f"crash {name} {sha(self.realm.logs / name)} that test killed it on purpose")
        self.assertIn(f"not in order: {name}, worldserver-20261220_184100.out, by the restart test\n", self.goes_on())

    def test_a_restart_test_that_broke_off_or_was_tried_out_is_known_and_its_killed_world_asked(self):
        """Its runner gives the folder one of these names then. It says nothing about the build, so the world that it
        killed needs its own line, and the newest test that has the name stays the one."""
        for hour, name in ((14, "broken-off"), (20, "trial")):
            with self.subTest(name=name):
                folder = self.restarted(hour).parent
                (folder / "restart.txt").unlink()
                (folder / "report.json").write_text(json.dumps(dict(
                    kind="dojo-brc-restart", format=1, build=self.source["worldserver_sha256"], sets=None,
                    end="the test could not go on, which says nothing about the build", why="a bot is missing",
                    proof=[], worlds=[])), encoding="utf-8")
                folder.rename(folder.with_name(folder.name.replace("-restart", f"-{name}")))
                killed = f"worldserver-20261220_{hour}4100.out"
                self.refused(f"crash: no signed line for {killed} ")
                self.approvals.append(f"crash {killed} {sha(self.realm.logs / killed)} that test killed it on purpose")
                self.assertIn("worldserver-20261220_184100.out, by the restart test", self.goes_on())

    def test_such_a_folder_of_any_dungeon_is_named_and_is_no_restart_test(self):
        tried = [f"20261220_170000-{key}-{what}" for key in ("brc", "sc", "tjs", "tott") for what in ("broken-off",
                                                                                                    "trial")]
        named = [*tried, *(f"20261220_170000-{key}-restart" for key in ("sc", "tjs", "tott"))]
        for name in named:
            (self.runs / name).mkdir()
        for name in ("brc-trial-2", "sc-broken-off-12345678"):  # no runner of ours gives such a name
            (self.runs / f"20261220_170000-{name}").mkdir()
            self.refused(f"20261220_170000-{name}: nobody here knows what is played in a folder of this kind")
            (self.runs / f"20261220_170000-{name}").rmdir()
        said = self.goes_on()
        self.assertIn("played on this build and NOT read here, but for how its worlds ended: "
                      f"{', '.join(sorted(named))}\n", said)
        self.assertIn("restart test: R1 passed: five bots inside", said)
        test = self.runs / "20261220_180000-brc-restart"
        for what in ("trial", "broken-off"):
            with self.subTest(what=what):
                other = test.rename(test.with_name(f"20261220_180000-brc-{what}"))
                self.beside["restart"] = lambda: f"restart {other} {sha(other / 'restart.txt')}"
                self.refused("a line lacks a folder <date>_<time>-brc-restart beside the stimuli's")
                other.rename(test)

    def test_what_the_guard_held_of_another_build_is_not_asked_either(self):
        """Nobody can read the voids of a run with only an older guard's notes of one, or ever write them for it."""
        before = self.goes_on()
        old = dict(self.source, revisions=dict(self.source["revisions"], source=self.before))
        folder = self.stim("20261210_011513-brc-stim-41ab60e4", source=old).parent
        (folder / "guard-notes.json").write_text(json.dumps(dict(void=[dict(seed=17)])), encoding="utf-8")
        self.assertEqual(self.goes_on(), before)

    def test_another_build_s_world_is_not_asked(self):
        other = dict(self.source, revisions=dict(self.source["revisions"], source="c" * 40))
        self.sessions("20261219_150000-brc-control-77777777", ends=(CRASHED,), source=other)
        (self.runs / "20261219_120000-brc-something").mkdir()  # before that one, and so not this build's either
        self.realm.world(began("20261219_120000-x") + timedelta(minutes=1), CRASHED)
        self.sessions("20261219_170000-brc-again-12345678", source=other)
        (self.runs / "runs by hand").mkdir()
        (self.runs / "runs by hand" / "state.json").write_text(json.dumps(dict(source=other)), encoding="utf-8")
        self.goes_on()

    def test_a_restart_test_counts_as_this_build_s_whatever_server_it_names(self):
        """This rule has always asked for it. Only the look that is new to the rule for passed sets lets one go."""
        crashed = f"{records.TESTED}: the server crashed, and no signed line lifts that"
        self.server_named(records.TESTED, ">> ABORTED")
        self.assertNotIn("its report names", self.refused(crashed))
        self.another(records.BEFORE, worldserver_sha256="9" * 64)
        self.assertNotIn("let go", self.refused(crashed))

    def test_what_lies_between_two_builds_is_named(self):
        lost = "20261219_120000-brc-something"
        (self.runs / lost).mkdir()
        self.another(records.BEFORE)
        out = self.realm.world(began(records.BEFORE) + timedelta(hours=7), ">> ABORTED")
        self.another("20261219_090000-brc-control-88888888")  # what lies between two others is none of its business
        self.realm.world(began(records.BEFORE) - timedelta(hours=5), ">> ABORTED")
        self.refused("between: no signed line for 1 ")
        self.approvals.append("between 1 the older build, its own first lines say so")
        said = self.goes_on()
        self.assertIn(f"{lost} names no build that can be read, and it is taken for another one's", said)
        self.assertIn(f"worlds that no run claims, between this build's runs and another's: 1: {out.name} (CRASHED)",
                      said)

    def test_a_crash_behind_a_run_of_this_build_stays_that_run_s(self):
        """Up to the next run's folder, whoseever that is. This rule has always asked for it, and no line lifts it."""
        records.dated(self.runs / STIM / "report.json", began(STIM) + timedelta(minutes=30))
        out = self.realm.world(began(STIM) + timedelta(minutes=40), ">> ABORTED")
        against = f"{STIM}: the server crashed, and no signed line lifts that: "
        self.refused(f"{against}{out.name} says itself why it ended")
        self.another("20261220_104500-tott-control-88888888")
        self.assertNotIn("between:", self.refused(f"{against}{out.name} says itself why it ended"))
        self.approvals.append("between 1 the older build, its own first lines say so")
        self.refused(f"{against}{out.name} says itself why it ended")
        out.unlink()
        dump = self.realm.dump(10.68)
        self.refused(f"{against}{re.escape(dump.name)}")

    def test_the_stimuli_of_another_dungeon_are_asked_for_their_worlds_too(self):
        """As by the rule for passed sets, which has the cases."""
        self.stim(records.THRONE)
        self.goes_on()
        (self.realm.logs / "worldserver-20261220_060100.out").unlink()
        self.refused(f"crash: no signed line for {records.THRONE} none ")

    def test_a_run_whose_state_lacks_its_sessions_refuses(self):
        path = self.sessions("20261220_173000-tott-tries-x-1234abcd") / "state.json"
        self.goes_on()
        path.write_text(json.dumps(dict(source=self.source, runs=[])), encoding="utf-8")
        self.refused("20261220_173000-tott-tries-x-1234abcd: its worlds can't be read [(]KeyError: 'sessions'[)]")

    def test_the_worlds_are_counted_and_the_killed_one_is_named(self):
        said = self.goes_on()
        self.assertRegex(said, r"worlds of this build: \d+, in \d+ run folders; not in order: "
                               r"worldserver-20261220_184100\.out, by the restart test\n")

    def test_a_merge_between_the_build_and_its_judge_needs_its_line(self):
        self.judged_by(self.merged)
        shutil.rmtree(self.runs / STIM)
        self.stim(STIM, gates=GATES, merges=[dict(number=901, commit=self.merged, title="Note it")])
        self.refused(f"merges: no signed line for 901 {self.merged}")
        self.approvals = [f"merges 901 {self.merged} it is a note and nothing native"]
        self.goes_on()

    def test_rounds_after_the_stimuli_are_as_good(self):
        """Beside whole sets they have to lie before these. Here the stimuli stand in the sets' place."""
        path = self.beside_file["rounds"]
        text = path.read_text(encoding="utf-8")
        shutil.rmtree(path.parent)
        run = self.runs / "20261220_140000-brc-rounds-dddddddd"
        self.full(run.name, ("full-rows", 59, good.run()))
        self.put_beside("rounds", run / path.name, run, text)
        self.assertIn(f"cleared {run.name} full-rows 59", self.goes_on())

    def test_the_rounds_line_is_asked_as_ever(self):
        self.beside.pop("rounds")
        self.refused("rounds: no signed line")

    def test_a_restart_test_after_the_stimuli_is_asked_as_ever(self):
        self.beside.pop("restart")
        self.refused("restart: no signed line")

    def test_a_restart_test_from_before_the_stimuli_is_none(self):
        shutil.rmtree(self.beside_file["restart"].parent)
        proof = self.restarted(8.5)
        self.beside["restart"] = lambda: f"restart {proof.parent} {sha(proof)}"
        self.refused("a line lacks a folder .*-brc-restart beside the stimuli's")

    def test_a_record_that_can_t_be_read_whole_refuses_with_its_name(self):
        self.sessions(CONTROL)
        for folder, name in ((ROUNDS, "state.json"), (SETS, "state.json"), (SETS, "report.json"),
                             (SETS, "guard-void.json"), (CONTROL, "state.json"), (ROUNDS, "guard-void.json")):
            with self.subTest(folder=folder, name=name):
                path = self.runs / folder / name
                kept = path.read_bytes() if path.is_file() else None
                path.write_text('{"source": ', encoding="utf-8")
                self.refused(f"{folder}/{name}: it can't be read whole")
                path.unlink() if kept is None else path.write_bytes(kept)

    def test_a_folder_of_full_runs_without_its_state_refuses_unless_it_is_empty(self):
        (self.runs / LATER).mkdir()  # its runner gave up before it wrote anything
        self.goes_on()
        (self.runs / SETS / "state.json").unlink()
        self.refused(f"{SETS}: no state.json, so nobody knows which full runs it had")


class StimulusTest(SimpleCase):
    def test_a_failing_line_in_an_older_run_refuses(self):
        lines = dict(records.LINES, puppy=["dojo_brc_stim name=puppy beauty_out=0 pulls=2"])
        self.stim(OLDER, lines=lines, ok=False, gates=[dict(name="C8", verdict="fail", detail="")])
        self.refused(f"failing stimulus line, C8 in {OLDER}")

    def test_the_named_ones_have_to_be_the_last(self):
        self.stim("20261220_113000-brc-stim-dddddddd", gates=GATES)
        said = self.refused("20261220_113000-brc-stim-dddddddd: a later stimulus run, and the release has to name the "
                            "last")
        self.assertIn("stimuli: the build's last are 20261220_113000-brc-stim-dddddddd", said)

    def test_their_gates_are_asked_again_and_have_to_be_whole(self):
        for gates, words in ((GATES[:2], "stimuli: its gates are G8 pass, G9 pass, and the judge says"),
                             ([*GATES[:2], dict(GATES[2], verdict="fail")], "gates: C8 fail"), ([], "gates: none")):
            with self.subTest(words=words):
                shutil.rmtree(self.runs / STIM)
                self.stim(STIM, gates=gates)
                self.refused(words)
        shutil.rmtree(self.runs / STIM)
        lines = dict(records.LINES, puppy=["dojo_brc_stim name=puppy beauty_out=0 pulls=2"])
        self.stim(STIM, lines=lines, gates=GATES)
        self.refused("stimuli: its gates are G8 pass, G9 pass, C8 pass, and the judge says")

    def other_judge(self, *changes, **stimuli):
        """The stimuli, judged by a commit of main with these changes to the judge's own code."""
        realm = self.repo / "dojo" / "leeroy_dojo" / "realm"
        kept = {name: (realm / name).read_text(encoding="utf-8") for name, _, _ in changes}
        self.addCleanup(lambda: [(realm / name).write_text(text, encoding="utf-8") for name, text in kept.items()])
        self.addCleanup(git, self.repo, "update-ref", "refs/remotes/origin/main", self.merged)
        for name, old, new in changes:
            self.assertEqual(kept[name].count(old), 1)
            judge = self.commit(kept[name].replace(old, new), f"dojo/leeroy_dojo/realm/{name}", title="Other")
        git(self.repo, "update-ref", "refs/remotes/origin/main", judge)
        self.judged_by(judge)
        shutil.rmtree(self.runs / STIM)
        self.stim(STIM, gates=GATES, merges=[dict(number=901, commit=self.merged, title="Note it")], **stimuli)
        self.approvals.append(f"merges 901 {self.merged} it is a note and nothing native")
        return judge

    def test_an_older_judge_that_reads_no_instances_is_asked_in_its_own_way(self):
        """Its runner wrote each pull among the stimulus's own lines, and a report without instances."""
        judge = self.other_judge(
            ("stim.py", "def stimuli_of(cases, instances=None):\n", "def stimuli_of(cases):\n    instances = None\n"),
            ("sets.py", 'stimuli_of(report.get("stimuli") or [], report.get("instances"))',
             'stimuli_of(report.get("stimuli") or [])'),
            lines={name: [*lines, *records.PULLS[name]["pulls"]] for name, lines in records.LINES.items()})
        path = self.runs / STIM / "report.json"
        report = json.loads(path.read_text(encoding="utf-8"))
        del report["instances"]
        path.write_text(json.dumps(report), encoding="utf-8")
        self.assertIn(f"passed: G8, G9, C8, by the judge {judge}", self.goes_on())

    def test_a_report_that_only_the_judge_s_own_code_reads_refuses(self):
        """Whoever looks for the build's runs must not open it before: then it reads as one that was looked at here."""
        start = "    for run in reversed(_stim_runs(layout, table, source)):\n"
        more = ("        for path in Path(layout.data).glob(f\"runs/{run['folder']}/live-report.json\"):\n"
                "            path.read_bytes()\n")
        self.other_judge(("sets.py", start, f"{start}{more}"))
        self.goes_on()
        (self.runs / STIM / "live-report.json").write_text("{}", encoding="utf-8")
        self.refused(f"judge: its own code also read {STIM}/live-report.json, and nothing here looked at it")

    def test_a_runner_that_was_stopped_leaves_one_world_without_a_log(self):
        """As by the rule for passed sets, which has the cases."""
        for run in (OLDER, records.THRONE):
            with self.subTest(run=run):
                self.setUp()
                self.stopped(run)
                self.realm.world(began(run) + timedelta(minutes=40))  # somebody's
                self.goes_on()
                (self.realm.logs / f"worldserver-{began(run) + timedelta(minutes=11):{records.STAMP}}.out").unlink()
                self.refused(f"crash: no signed line for {run} none [(]nobody knows whether {run} had one world more")

    def test_what_the_judge_s_own_code_can_t_say_refuses(self):
        """Nobody else asks for a failing line in the build's other stimuli, so no answer must not read as none."""
        start = "    for run in reversed(_stim_runs(layout, table, source)):\n"
        self.other_judge(("sets.py", start, f"    raise ValueError('a run of no known form')\n{start}"))
        self.refused("judge, failing: ValueError: a run of no known form")

    def test_ones_that_did_not_end_well_or_were_held_refuse(self):
        for more, words in ((dict(ok=False), "ok: False"), (dict(stopped=False), "stopped: False"),
                            (dict(error="RA dropped"), "error: 'RA dropped'"), (dict(rows={"creature": "9"}), "rows")):
            with self.subTest(words=words):
                shutil.rmtree(self.runs / STIM)
                self.stim(STIM, **{**dict(gates=GATES), **more})
                self.refused(words)
        shutil.rmtree(self.runs / STIM)
        self.stim(STIM, gates=GATES)
        self.hold(STIM, STIM)
        self.refused(f"the guard held {STIM}")


class StrandTest(SimpleCase):
    LINE = "without strand its own test has to wait"

    def test_without_its_test_it_takes_the_line_and_the_tactics_stay_off(self):
        self.no_strand()
        self.refused("strand: 0 probe of the judged build, not 1")
        self.approvals = [self.LINE]
        said = self.goes_on()
        self.assertIn(f"{STRAND_OFF}\n", said)
        self.assertIn("for: a release before Strand of the Ancients' own test, which was NOT played on this build",
                      said)
        self.assertTrue(self.yes().strand_off)

    def test_with_its_test_the_tactics_are_on_and_the_line_has_no_place(self):
        self.assertNotIn(STRAND_OFF, self.goes_on())
        self.assertFalse(self.yes().strand_off)
        self.approvals = [self.LINE]
        self.refused("strand: its own test passed on this build, so `without strand` has no place")

    def test_a_lost_run_of_it_needs_a_line_all_the_same(self):
        self.no_strand()
        lost = self.realm.strand(4, SMALL, source=self.source, spoil={"sa-normal-1": "behavior"})
        self.approvals = [self.LINE]
        key = f"{lost.name} {sha(lost / 'report.json')}"
        self.refused(f"strand: no signed line for {key} .*it lost: ")
        self.approvals.append(f"strand {key} its tactics are switched off anyway")
        self.assertIn("which has not passed on this build", self.goes_on())

    def test_one_that_broke_off_and_a_crash_in_it_are_asked_as_ever(self):
        self.no_strand()
        self.realm.strand(4, PROBE, source=self.source, worlds=[ENDED, CRASHED])
        self.approvals = [self.LINE]
        self.refused("crash: no signed line for worldserver-20261220_040600.out")
        broke = self.realm.strand(5, FULL, source=self.source, spoil={"sa-normal-1": "plumbing"})
        self.refused(f"strand: no signed line for {broke.name}")


class WholeSetsTest(records.JudgedCase):
    """What the lines of the simpler rule mean where the sets have passed."""

    def test_the_simple_word_fits_nothing(self):
        self.approvals = [f"simple live-rest {REASON}"]
        self.refused("a line lacks anything here that it fits: simple")

    def test_a_lost_run_can_t_be_signed_there(self):
        self.approvals = [f"lost_run {SETS} tp-A-17 the group pulled two packs"]
        self.refused("a line lacks anything here that it fits: lost_run")

    def test_nor_can_a_failed_bar_or_a_missing_verdict(self):
        for line in (f"failed_bar {SETS} G6", f"no_verdict {SETS}"):
            self.approvals = [f"{line} the owner knows it"]
            self.refused(f"a line lacks anything here that it fits: {line}")

    def test_nor_can_a_lost_run_of_strand_s_test(self):
        lost = self.realm.strand(4, SMALL, source=self.source, spoil={"sa-normal-1": "behavior"})
        self.approvals = [f"strand {lost.name} {sha(lost / 'report.json')} its tactics are switched off anyway"]
        self.refused("a line lacks anything here that it fits: strand")

    def test_without_strand_leaves_out_its_test_and_switches_the_tactics_off(self):
        for folder in self.runs.glob("*-sota-*"):
            shutil.rmtree(folder)
        self.refused("strand: 0 probe of the judged build, not 1")
        self.approvals = [StrandTest.LINE]
        self.assertIn(STRAND_OFF, self.goes_on())


if __name__ == "__main__":
    unittest.main()
