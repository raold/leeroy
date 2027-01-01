"""The simpler rule for Blackrock Caverns: the build's stimuli passed, no world of it crashed without a word of the
PM's, and at least three full runs on its rows killed every boss. Its yes says in plain words what nobody asked."""
from __future__ import annotations

from datetime import timedelta
import json
import shutil
import unittest

import release_records as records
from release_records import (CRASHED, ENDED, FULL, OLDER, PROBE, ROWS, SETS, SMALL, SQL, STIM, began, git, good, ids,
                             sha)

ROUNDS, CONTROL = records.BESIDE["rounds"][0], "20261220_110000-brc-control-77777777"
LATER = "20261220_160000-brc-sets-99999999"
REASON = "the owner takes the simpler rule"
LOST = dict(good.ended("karsh"), deaths=5)  # two bosses dead, and then no more
GATES = [dict(name=name, verdict="pass", detail="") for name in ("G8", "G9", "C8")]
SETTINGS = dict(restManaPct=65, restHealthPct=0, smartRest=False, pauseGraceS=60)
STRAND_OFF = ("Strand of the Ancients stays as it is today; its new tactics are in but switched off until their own "
              "test has passed.")


class SimpleCase(records.JudgedCase):
    """The stimuli, one full run in the rounds before them and two in sets that nobody finished, and a restart test."""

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

    def full(self, folder, *ran, change=None, minutes=50, **more):
        """A folder of rounds or of sets, in whose one session these were played: each one's set, seed and run."""
        self.lines[folder], entries = [], []
        for n, (name, seed, run) in enumerate(ran, 1):
            self.lines[folder] += [] if run.crashed else records.in_instance(run, n)
            entries.append(dict(set=name, seed=seed, session="s1", plan=f"tp-{seed}-{n}", manual=run.manual,
                                crashed=run.crashed,
                                record=None if run.crashed else dict(run.record, instanceId=n)))
        kind = "rounds" if "-rounds-" in folder else "sets"
        state = dict(kind=f"dojo-brc-{kind}", format=1, source=self.source, rows=ROWS, settings=SETTINGS, sessions=[],
                     sql=ids.fingerprints(self.sql / name for name in SQL), faults=[], voids=[], inflight=None,
                     runs=entries)
        state.update(more)
        if change:
            change(state)
        return self.play(folder, None, state, sessions=1, minutes=minutes)

    def rewrite(self, folder, change):
        """The state of a folder that was played, with this change."""
        path = self.runs / folder / "state.json"
        state = json.loads(path.read_text(encoding="utf-8"))
        change(state)
        path.write_text(json.dumps(state), encoding="utf-8")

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
        for text in (f"{ROUNDS} full-rows 59 tp-59-1: 5 of 5 dead in 1800 s, 0 deaths, level 82",
                     f"{SETS} A 17 tp-17-1: 5 of 5 dead in 1800 s, 0 deaths, level 82",
                     f"{SETS} A 18 tp-18-2: 5 of 5 dead in 1800 s, 1 death, level 82"):
            self.assertIn(f"  cleared {text}\n", said)
        self.assertIn("rest settings: live's own, by the PM's word; the full runs were played with 65 % mana, 0 % "
                      "health and smart rest off\n", said)
        self.assertIn("restart test: R1 passed: five bots inside", said)
        self.assertIn(f"sets {SETS}: no report, so no verdict\n", said)
        self.assertNotIn("goes by in silence", said)  # every world of the build was asked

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

    def test_it_is_for_blackrock_alone(self):
        self.dungeon = "tott"
        self.refused("dungeon")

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
        self.assertIn(f"another reading of this build, which no line names: {folder}: corla-human", said)

    def test_a_report_of_the_sets_is_named_with_each_bar_that_did_not_pass(self):
        gates = [dict(name="G2", verdict="fail"), dict(name="G3", verdict="pass"), dict(name="C6", verdict="report"),
                 dict(name="C7", verdict="no data")]
        path = self.runs / SETS / "report.json"
        path.write_text(json.dumps(dict(source=self.source, gates=gates)), encoding="utf-8")
        self.assertIn(f"sets {SETS} {sha(path)}, whose verdict was NOT asked: G2 fail, C7 no data\n", self.goes_on())


class FullRunTest(SimpleCase):
    def test_it_takes_three(self):
        self.full(SETS, ("A", 17, good.run()))
        self.refused("full runs: 2 cleared on this build and these rows before the restart test, and it takes 3")

    def test_a_lost_one_needs_a_line_of_its_own_and_is_named(self):
        for run, text in ((good.run(**LOST), "2 of 5 dead in 1800 s, 5 deaths, level 82"),
                          (good.run(duration=2701), "5 of 5 dead in 2701 s"),
                          (good.run(manual=True), "5 of 5 dead in 1800 s, 0 deaths, level 82, stopped at the runner's"),
                          (good.run(killed=5, skip=("karsh",)), "4 of 5 dead by its lines and 5 by its record")):
            with self.subTest(text=text):
                self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run()), ("A", 19, run))
                self.refused(f"lost_run: no signed line for {SETS} tp-19-3 .*{text}")
                self.approvals = [f"lost_run {SETS} tp-19-3 the group pulled two packs at once"]
                said = self.goes_on()
                self.assertIn("3 cleared, 1 lost, 0 held, 0 broken off", said)
                self.assertRegex(said, f"  lost {SETS} A 19 tp-19-3: {text}")
                self.approvals = []

    def test_one_that_the_guard_held_counts_for_nothing_and_needs_no_line(self):
        for run in (good.run(), good.run(**LOST)):
            self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run()), ("A", 19, run))
            self.hold_in(SETS, "tp-19-3")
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

    def test_one_whose_world_crashed_needs_that_world_s_line_and_no_other(self):
        self.ends[SETS, 1] = self.ends[SETS, "s1"] = CRASHED
        self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run()), ("A", 19, good.run(crashed=True)))
        said = self.refused(f"crash: no signed line for worldserver-20261220_120100.out .*a world of {SETS}")
        self.assertNotIn("lost_run", said)
        logs = [self.realm.logs / "worldserver-20261220_120100.out", self.runs / SETS / "s1/Server.log"]
        self.approvals = [f"crash {name} {sha(path)} the power went out here" for name, path in zip(
            (logs[0].name, f"{SETS}/s1/Server.log"), logs)]
        self.assertIn(f"  lost {SETS} A 19 tp-19-3: its world crashed", self.goes_on())

    def test_one_without_a_record_whose_world_ended_in_order_is_a_lost_one(self):
        self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run()), ("A", 19, good.run(crashed=True)))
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

    def test_one_on_other_rows_is_named_and_counts_for_nothing(self):
        other = dict(self.source, rows_sha256="8" * 64)
        for run in (good.run(), good.run(**LOST)):
            self.full("20261220_070000-brc-rounds-ffffffff", ("full-again", 58, run), source=other, sql={"other": "1"})
            self.put_rounds("20261220_070000-brc-rounds-ffffffff", other)
            said = self.goes_on()
            self.assertIn("full runs on this build and these rows: 3 cleared, 0 lost", said)
            self.assertRegex(said, "not counted, on other rows: 20261220_070000-brc-rounds-ffffffff full-again 58 "
                                   "tp-58-1: [25] of 5 dead")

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
        self.full(SETS, ("A", 17, good.run()), ("A", 18, good.run()), faults=[dict(fault, void="game")])
        self.assertIn(f"  held {SETS} A 19 tp-19-9: by the guard (game)", self.goes_on())


class EvidenceTest(SimpleCase):
    def test_an_error_about_the_dungeon_in_a_boot_refuses(self):
        self.errors = (*records.ERRORS, "Creature entry 39665 has no script")
        self.full(ROUNDS, ("full-rows", 59, good.run()))
        self.refused(f"G1 fail in the boots of {ROUNDS}")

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

    def test_a_world_that_crashed_in_any_run_of_the_build_needs_its_line(self):
        """Also one of a control run, of a reading or of the rounds, which no other line names."""
        for folder in (CONTROL, "20261220_150000-brc-live-clash-eeeeeeee", "20261220_170000-tott-tries-x-1234abcd"):
            with self.subTest(folder=folder):
                run = self.sessions(folder, ends=(ENDED, CRASHED))
                output = f"worldserver-{began(folder) + timedelta(minutes=21):{records.STAMP}}.out"
                self.refused(f"crash: no signed line for {output}")
                shutil.rmtree(run)
                (self.realm.logs / output).unlink()

    def test_a_world_of_a_folder_that_names_no_build_is_this_build_s_after_its_first_run(self):
        folder = self.runs / "20261220_170000-brc-something"
        folder.mkdir()
        self.realm.world("17:01", CRASHED)
        self.refused("crash: no signed line for worldserver-20261220_170100.out")

    def test_another_build_s_world_is_not_asked(self):
        other = dict(self.source, revisions=dict(self.source["revisions"], source="c" * 40))
        self.sessions("20261219_150000-brc-control-77777777", ends=(CRASHED,), source=other)
        (self.runs / "20261219_120000-brc-something").mkdir()  # before that one, and so not this build's either
        self.realm.world(began("20261219_120000-x") + timedelta(minutes=1), CRASHED)
        self.goes_on()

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

    def test_a_folder_of_full_runs_without_its_state_refuses(self):
        (self.runs / SETS / "state.json").unlink()
        self.refused(f"{SETS}: no state.json, so nobody knows which full runs it had")


class StimulusTest(SimpleCase):
    def test_a_failing_line_in_an_older_run_refuses(self):
        lines = dict(records.LINES, puppy=["dojo_brc_stim name=puppy beauty_out=0 pulls=2"])
        self.stim(OLDER, lines=lines, ok=False, gates=[dict(name="C8", verdict="fail", detail="")])
        self.refused(f"failing stimulus line, C8 in {OLDER}")

    def test_the_named_ones_have_to_be_the_last(self):
        self.stim("20261220_113000-brc-stim-dddddddd", gates=GATES)
        self.refused("20261220_113000-brc-stim-dddddddd: a later stimulus run, and the release has to name the last")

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

    def test_an_older_judge_that_reads_no_instances_is_asked_in_its_own_way(self):
        """Its runner wrote each pull among the stimulus's own lines, and a report without instances."""
        realm = self.repo / "dojo" / "leeroy_dojo" / "realm"
        kept = {name: (realm / name).read_text(encoding="utf-8") for name in ("stim.py", "sets.py")}
        try:
            for name, old, new in (
                    ("stim.py", "def stimuli_of(cases, instances=None):\n",
                     "def stimuli_of(cases):\n    instances = None\n"),
                    ("sets.py", 'stimuli_of(report.get("stimuli") or [], report.get("instances"))',
                     'stimuli_of(report.get("stimuli") or [])')):
                self.assertEqual(kept[name].count(old), 1)
                judge = self.commit(kept[name].replace(old, new), f"dojo/leeroy_dojo/realm/{name}", title="Older")
            git(self.repo, "update-ref", "refs/remotes/origin/main", judge)
            self.judged_by(judge)
            shutil.rmtree(self.runs / STIM)
            self.stim(STIM, gates=GATES, merges=[dict(number=901, commit=self.merged, title="Note it")], lines={
                name: [*lines, *records.PULLS[name]["pulls"]] for name, lines in records.LINES.items()})
            path = self.runs / STIM / "report.json"
            report = json.loads(path.read_text(encoding="utf-8"))
            del report["instances"]
            path.write_text(json.dumps(report), encoding="utf-8")
            self.approvals.append(f"merges 901 {self.merged} it is a note and nothing native")
            self.assertIn(f"passed: G8, G9, C8, by the judge {judge}", self.goes_on())
        finally:
            git(self.repo, "update-ref", "refs/remotes/origin/main", self.merged)
            for name, text in kept.items():
                (realm / name).write_text(text, encoding="utf-8")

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

    def test_without_strand_leaves_out_its_test_and_switches_the_tactics_off(self):
        for folder in self.runs.glob("*-sota-*"):
            shutil.rmtree(folder)
        self.refused("strand: 0 probe of the judged build, not 1")
        self.approvals = [StrandTest.LINE]
        self.assertIn(STRAND_OFF, self.goes_on())


if __name__ == "__main__":
    unittest.main()
