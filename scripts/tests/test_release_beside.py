"""What was played beside the sets: the rounds before them, and after them the three readings and the restart test. Each
needs the PM's line, and what its report says decides whether that line is enough (PM, 2026-12-31)."""
from __future__ import annotations

from datetime import timedelta
from functools import partial
import json
import os
from pathlib import Path
import re
import shutil
import unittest

import release_records as records
from release_records import CRASHED, ENDED, HALTED, sha
import test_brc_live as played  # the dojo's own, for what the real runner writes

from leeroy_dojo.realm import brc_live, brc_rounds

SIGNED = "somebody read every place and found nothing in it"


class BesideCase(records.JudgedCase):
    def line(self, what):
        """The approvals' line of one kind, taken out of those a whole release has."""
        return self.beside.pop(what)

    def says(self, what, **said):
        """The report of the rounds or of a reading, with these fields instead of its own."""
        path = self.beside_file[what]
        report = {**json.loads(path.read_text(encoding="utf-8")), **said}
        path.write_text(json.dumps({k: v for k, v in report.items() if v is not ...}), encoding="utf-8")

    def lacks(self, what, words):
        """Its line is there and refused, for this."""
        self.refused(f"a line lacks .*{words}.*: (reading )?{what} ")

    def reason(self, what, words=SIGNED):
        """Its line with a reason behind the hash."""
        line = self.line(what)
        self.approvals.append(lambda: f"{line()} {words}")

    def yes(self):
        """What the release takes from a yes, as it asks for it itself."""
        self.goes_on()
        named = dict(zip(self.argv[1::2], self.argv[2::2]))
        return records.command().check_report(*(named[f"--{name}"] for name in (
            "repo", "run", "sha", "strand", "approvals", "build", "dungeon")))


class RoundsTest(BesideCase):
    OTHER = "20261220_070000-brc-rounds-ffffffff"

    def another(self, says, **how):
        """Another folder of rounds, by default this build's, with this in its report; None: without one."""
        run = self.sessions(self.OTHER, **how)
        if says is not None:
            report = json.loads(self.beside_file["rounds"].read_text(encoding="utf-8"))
            report.update(source=how.get("source", self.source), plan="r5", rounds=[], full=None)
            (run / "rounds-report.json").write_text(json.dumps(dict(report, **says)), encoding="utf-8")
        return run / "rounds-report.json"

    def test_a_yes_names_the_plan_and_every_other_rounds_of_the_build(self):
        """Which plans a build needs stands in no file, so whoever reads the yes has to see which ones were played."""
        said = self.goes_on()
        self.assertIn("plan r5-rows: May the sets start? yes", said)
        self.assertNotIn(self.OTHER, said)
        other = self.another({}, source=dict(self.source, rows_sha256="8" * 64))  # on other rows, and this build's
        self.assertIn(f"rounds {self.OTHER} {sha(other)} plan r5: May the sets start? yes", self.goes_on())

    def test_other_rounds_that_said_no_yes_need_a_line_with_the_reason(self):
        for says, words in ((dict(may_start="no", because=["Beauty: three losses"]), "says no: Beauty: three losses"),
                            (dict(paused="the owner is online"), "came to its end .paused: the owner is online"),
                            (dict(finished=False), "finished"), (None, "no rounds-report.json")):
            with self.subTest(says=says):
                self.setUp()
                self.another(says)
                self.refused(f"rounds_run: no signed line for {self.OTHER} .*{words}")
                self.approvals.append(f"rounds_run {self.OTHER} its rows were changed after it")
                self.assertRegex(self.goes_on(), f"used: rounds_run {self.OTHER} its rows .*\n +for: .*{words}")

    def test_other_rounds_that_can_t_be_read_refuse(self):
        for name in ("rounds-report.json", "state.json"):
            with self.subTest(name=name):
                self.setUp()
                (self.another({}).parent / name).write_text("{", encoding="utf-8")
                self.refused(f"{self.OTHER}/{name}: it can't be read whole")
        self.setUp()
        (self.runs / self.OTHER).mkdir()  # its runner was killed before its first word
        self.assertIn(f"rounds {self.OTHER}: empty", self.goes_on())

    def test_another_build_s_rounds_are_let_go(self):
        older = dict(self.source, revisions=dict(self.source["revisions"], source=self.before))
        report = self.another(dict(may_start="no", because=["lost"]), source=older, ends=(CRASHED,))
        self.assertNotIn(self.OTHER, self.goes_on())
        report.write_text("{", encoding="utf-8")
        self.assertEqual(self.goes_on().count(
            f"{self.OTHER} is another build's, and its rounds-report.json can't be read"), 1)

    def test_rounds_that_name_no_build_are_not_another_s(self):
        for revisions in ({}, None, [], "a build", dict(core="0" * 40)):
            with self.subTest(revisions=revisions):
                self.setUp()
                self.another(dict(may_start="no", because=["lost"]), source=dict(self.source, revisions=revisions))
                self.refused(f"rounds_run: no signed line for {self.OTHER} ")

    def test_rounds_that_were_played_after_the_sets_had_begun_are_none_before_them(self):
        for ends, folder in (((ENDED,), "20261220_143000-brc-rounds-dddddddd"), ((ENDED,) * 14, None)):
            with self.subTest(folder=folder):
                self.setUp()
                path = self.beside_file["rounds"]
                text = path.read_text(encoding="utf-8")
                shutil.rmtree(path.parent)
                run = self.sessions(folder or path.parent.name, ends=ends)
                self.put_beside("rounds", run / path.name, run, text)
                self.refused(f"{run.name}: these rounds went on after the sets had begun")

    def test_a_report_of_rounds_in_no_form_of_its_runner_s_is_no_yes(self):
        for said in (dict(because=None), dict(beside=None), dict(finished=False), dict(finished=...),
                     dict(because=["the full run: not played"])):
            with self.subTest(said=said):
                self.setUp()
                self.says("rounds", **said)
                self.lacks("rounds", "a yes" if said.get("because") else next(iter(said)))

    def test_a_release_names_its_rounds_and_prints_what_they_say(self):
        self.says("rounds", beside=["Beauty: seed 52 lost a dog early"])
        said = self.goes_on()
        self.assertIn("  used: rounds ", said)
        self.assertIn("May the sets start? yes (Beauty: seed 52 lost a dog early)", said)

    def test_without_their_line_it_refuses(self):
        self.line("rounds")
        self.refused("rounds: no signed line")

    def test_only_a_yes_of_theirs_will_do(self):
        for says in ("no", brc_rounds.TO_ASK, None, ...):
            with self.subTest(says=says):
                self.says("rounds", may_start=says, because=["the full run: not played"])
                self.lacks("rounds", "a yes" if says is not ... else "may_start")

    def test_no_reason_makes_a_yes_of_a_no(self):
        self.says("rounds", may_start="no", because=["the full run was lost at Beauty"])
        self.reason("rounds")
        self.lacks("rounds", "a yes")

    def test_rounds_that_stopped_or_are_something_else_refuse(self):
        for said in (dict(kind="dojo-brc-diag"), dict(kind=...), dict(paused="held"), dict(error="KeyError"),
                     dict(shutdown_error="it stayed up")):
            with self.subTest(said=said):
                self.setUp()
                self.says("rounds", **said)
                self.lacks("rounds", next(iter(said)) if "kind" not in said else "kind")


class WorldTest(BesideCase):
    """A world that crashed under something that a signed line names needs its own line, as one of the sets' does (PM,
    2026-12-31). The three readings are the runs nearest to live."""
    def its(self, what, **how):
        """This run with these sessions, and their outputs."""
        folder = self.beside_file[what].parent
        self.sessions(folder.name, **how)
        return folder, sorted(self.realm.logs.glob(f"worldserver-{folder.name[:11]}*.out"))

    def test_a_crash_in_it_needs_its_line_and_the_yes_names_the_cause(self):
        for what in ("rounds", "corla", "rest", "clash"):
            for end in (CRASHED, HALTED):
                with self.subTest(what=what, end=end[-20:]):
                    self.setUp()
                    folder, (out, _) = self.its(what, ends=(end, ENDED))
                    self.reason(what)  # one behind the hash is none for a crash
                    log = folder / "s1/Server.log"
                    said = self.refused(f"crash: no signed line for {out.name} {sha(out)} .a world of {folder.name}")
                    self.assertIn(f"crash: no signed line for {folder.name}/s1/Server.log {sha(log)}", said)
                    lines = [f"crash {name} {sha(path)} the disk was full that night"
                             for name, path in ((out.name, out), (f"{folder.name}/s1/Server.log", log))]
                    self.approvals += lines
                    said, why = self.goes_on(), f"a world of {folder.name} that did not end in order"
                    for line in lines:
                        self.assertIn(f"  used: {line}\n    for: {why}", said)

    def test_a_crash_in_other_rounds_needs_it_too(self):
        run = self.sessions("20261220_070000-brc-rounds-ffffffff", ends=(CRASHED,))
        shutil.copy2(self.beside_file["rounds"], run)
        self.refused(f"crash: no signed line for worldserver-20261220_070100.out .*{run.name}")

    def test_what_the_report_says_of_a_world_s_end_is_in_the_yes(self):
        for what in ("rounds", "corla", "clash"):
            self.says(what, world_ended=[dict(when=f"under {what} seed 62", reason="read the dump", session="s1")])
        said = self.goes_on()
        for what in ("rounds", "corla", "clash"):
            self.assertIn(f"its world ended under {what} seed 62: read the dump", said)

    def test_an_output_that_is_gone_may_have_been_a_crash(self):
        for what in ("rounds", "clash"):
            with self.subTest(what=what):
                self.setUp()
                folder, (_, out) = self.its(what, ends=(ENDED, ENDED))
                out.unlink()
                self.refused(f"{folder.name}: s2: no output of its world is there")

    def test_a_run_without_its_state_or_with_a_damaged_one_refuses(self):
        for what in ("rounds", "rest"):
            for text in (None, "{", '{"sessions": 1}'):
                with self.subTest(what=what, text=text):
                    self.setUp()
                    state = self.beside_file[what].with_name("state.json")
                    state.unlink() if text is None else state.write_text(text, encoding="utf-8")
                    self.refused(f"REFUSED: {state.parent.name}(/state.json)?: ")

    def test_a_folder_elsewhere_tells_nothing_of_its_worlds(self):
        for what in ("rounds", "corla"):
            with self.subTest(what=what):
                self.setUp()
                path = self.beside_file[what]
                line, folder = self.line(what)(), Path(shutil.copytree(path.parent, self.data / path.parent.name))
                self.approvals.append(line.replace(str(path.parent), str(folder)))
                self.refused(f"{folder.name}: it doesn't lie beside the sets")

    def test_an_attempt_that_the_guard_held_and_the_report_counts_refuses(self):
        for what, plan in (("rounds", "tp-rounds-1"), ("rounds", "tp-rounds-2"), ("corla", "tp-corla-human-1")):
            with self.subTest(plan=plan):
                self.setUp()
                folder = self.beside_file[what].parent
                self.hold(folder.name, "tp-another")
                self.goes_on()
                self.hold(folder.name, "tp-another", plan)
                self.refused(f"{folder.name}: the guard held {plan}, and its report counts it")

    def test_a_yes_says_how_the_worlds_of_all_the_build_s_runs_ended(self):
        said = self.goes_on()
        self.assertRegex(said, r"(?m)^worlds of this build: \d+, in \d+ run folders; not in order: "
                               "worldserver-20261220_184100.out, by the restart test$")
        self.assertNotIn("goes by in silence", said)


class BuildTest(BesideCase):
    def test_each_ran_on_the_judged_build_with_its_binary_and_its_rows(self):
        for what in ("rounds", "corla", "rest", "clash"):
            for key, other in (("revisions", dict(self.source["revisions"], playerbots="9" * 40)),
                               ("worldserver_sha256", "9" * 64), ("rows_sha256", "9" * 64), ("rows_sha256", None)):
                with self.subTest(what=what, key=key):
                    self.setUp()
                    self.says(what, source=dict(self.source, **{key: other}))
                    self.lacks(what, key)

    def test_a_field_that_neither_of_them_has_is_no_same_build(self):
        del self.source["worldserver_sha256"]
        for what in ("rounds", "corla"):
            self.says(what, source=self.source)
        self.lacks("rounds", "worldserver_sha256")
        self.lacks("corla", "worldserver_sha256")

    def test_another_judge_or_overlay_is_the_same_build(self):
        for what in ("rounds", "corla", "rest", "clash"):
            self.says(what, source=dict(self.source, judge="8" * 40, layout_sha256="8" * 64, configs={"a": "b"}))
        self.goes_on()

    def test_a_report_that_nobody_can_read_refuses(self):
        for what in ("rounds", "rest"):
            for text in ("{", "[]", "", '{"kind": "a", "kind": "b"}'):
                with self.subTest(what=what, text=text):
                    self.setUp()
                    path = self.beside_file[what]
                    path.write_text(text, encoding="utf-8")
                    self.refused(f"REFUSED: {path.parent.name}/{path.name}: it can't be read whole")

    def test_a_report_that_changed_after_it_was_signed_refuses(self):
        for what in ("rounds", "corla", "restart"):
            with self.subTest(what=what):
                self.setUp()
                line = self.line(what)()
                self.approvals.append(line)
                self.beside_file[what].write_bytes(self.beside_file[what].read_bytes() + b"\n")
                self.lacks(what, "with that hash")


class ReadingTest(BesideCase):
    def setUp(self):
        super().setUp()
        self.whole_rest = self.beside_file["rest"].read_text(encoding="utf-8")

    def test_all_three_are_needed(self):
        for what in ("corla", "rest", "clash"):
            with self.subTest(what=what):
                self.setUp()
                self.line(what)
                self.refused(f"reading: no signed line for {what}")

    def test_a_line_names_the_folder_of_its_own_reading(self):
        self.says("corla", reading="like-live")
        self.lacks("corla", "corla-human, not like-live")

    def test_the_words_looked_for_are_the_ones_the_runner_writes(self):
        beside = records.part("beside")
        self.assertEqual((beside.WAITS, beside.GOES_ON, beside.TO_PM),
                         (brc_live.WAITS, brc_live.GOES_ON, brc_live.TO_PM))
        self.assertEqual((beside.SHORT_OF_MANA, beside.MANA_HELD, beside.CLASH, beside.NO_CLASH),
                         (brc_live.SHORT_OF_MANA, brc_live.MANA_HELD, brc_live.CLASH, brc_live.NO_CLASH))
        self.assertEqual((beside.ROUNDS, beside.LIVE), (brc_rounds.KIND, brc_live.KIND))
        self.assertEqual(set(beside.READINGS.values()), set(brc_live.READINGS))

    def test_three_losses_at_corla_hold_the_release_whatever_is_signed(self):
        self.says("corla", answer=brc_live.WAITS)
        self.lacks("corla", "the release waits")
        self.reason("corla")
        self.lacks("corla", "the release waits")

    def test_an_answer_that_is_the_pm_s_needs_a_reason(self):
        yet = dict(read=["Corla"], unread=[], never=["Karsh"])
        for what, said in (("corla", dict(answer=brc_live.TO_PM)), ("corla", dict(answer=None)),
                           ("rest", dict(answer=None)), ("rest", dict(bosses=yet)),
                           ("rest", dict(bosses=dict(read=["Corla"], unread=["Beauty"], never=[]))),
                           ("rest", dict(aside=f"also 1 {brc_live.SHORT_OF_MANA} in runs without proof, for the PM")),
                           ("rest", dict(answer=f"{brc_live.MANA_HELD} at Corla (not known for seed 66 Corla pull 1, "
                                                "for the PM)")),
                           ("clash", dict(answer=f"2 {brc_live.CLASH}")), ("clash", dict(answer=brc_live.EMPTY)),
                           ("clash", dict(answer="something nobody has written yet"))):
            with self.subTest(what=what, said=said):
                self.setUp()
                self.says(what, **said)
                self.lacks(what, "a reason")
                self.reason(what, "ok then")
                self.lacks(what, "a reason")
                self.approvals.clear()
                self.beside[what] = self.whole[what]
                self.reason(what)
                self.goes_on()

    def test_a_reading_with_seeds_left_and_no_answer_is_not_over(self):
        for what in ("corla", "rest", "clash"):
            with self.subTest(what=what):
                self.setUp()
                self.says(what, answer=None, left=[62])
                self.reason(what)
                self.lacks(what, "a reading that is over")

    def test_an_answer_with_seeds_left_is_one(self):
        """The runner stops where the seeds that are left can't change it."""
        self.says("corla", left=[65])
        self.goes_on()

    def runner_says(self, how=lambda test: None, held=0, **more):
        """What the real runner leaves of Corla's reading, its report and its state, on the dojo tests' made-up realm.
        Every fight of its five seeds is won, but for what `how` changes. Only the times are made this day's; `held`:
        for how many minutes a game held the start of its world."""
        test = type("Play", (played.SessionTest,), dict(runTest=lambda _: None))()
        test.setUp()
        try:
            quiet = dict(beam_plans=3, zealots_evolved=0, zealot_unbeamed_s_max=1)
            test.lab.mech = {seed: dict(quiet) for seed in range(61, 66)}
            how(test)
            report = test.play(**more)
            state = json.loads((Path(report["out"]) / "state.json").read_text(encoding="utf-8"))
        finally:
            test.doCleanups()
        path = self.beside_file["corla"]
        folder, start = path.parent, records.began(path.parent.name) + timedelta(seconds=20)
        for log in folder.glob("*/Server.log"):
            log.unlink()
        (self.realm.logs / f"worldserver-{start + timedelta(seconds=40):{records.STAMP}}.out").unlink()
        up = start + timedelta(minutes=held, seconds=40)
        self.realm.world(up, minutes=25)
        session, = state["sessions"]
        session.update(started_at=start.timestamp(), native_logs=self.log(folder / session["name"], ENDED))
        for n, run in enumerate(state["runs"], 1):
            run["record"]["endedAt"] = (up + timedelta(minutes=4 * n)).timestamp() * 1000
        self.corla = folder / "state.json"
        self.corla.write_text(json.dumps(dict(state, source=self.source)), encoding="utf-8")
        path.write_text(json.dumps(dict(report, source=self.source)), encoding="utf-8")
        return report

    def no_times(self, *runs):
        """These tries of Corla's reading, from 0, ended as the lab writes of a group that went away: no time at all."""
        state = json.loads(self.corla.read_text(encoding="utf-8"))
        for n in runs:
            record = state["runs"][n]["record"]
            state["runs"][n]["record"] = dict({name: record[name] for name in ("batchId", "runId", "scenario")},
                                              schema=1, verdict="error", end="error:party gone", host="tr-1")
        self.corla.write_text(json.dumps(state), encoding="utf-8")

    def test_what_the_lab_writes_of_a_try_tells_when_its_world_had_begun(self):
        """Its records name no start, and some errors of its own no time at all."""
        for held, without, on in ((0, (), True), (25, (), True), (0, (0,), True), (25, (0,), True),
                                  (0, range(5), True), (25, range(5), False)):
            with self.subTest(held=held, without=without):
                self.setUp()
                self.assertEqual(self.runner_says(held=held)["answer"], brc_live.GOES_ON)
                self.no_times(*without)
                if on:
                    self.goes_on()
                else:  # then only a world that began soon is its own
                    self.refused(f"{self.corla.parent.name}: s1: no output of its world is there")

    def test_two_disturbed_tries_can_be_signed_as_the_runner_leaves_them(self):
        def disturbed(test):
            caller = played.joined("corla", 5400018, 39708)
            test.lab.plays[61], test.lab.logs = "wipe", {61: [caller], 62: [caller]}
        report = self.runner_says(disturbed)
        self.assertEqual([report[key] for key in ("answer", "paused", "left")],
                         [brc_live.TO_PM, brc_live.TO_PM, [63, 64, 65]])
        self.lacks("corla", f"a reason .*{brc_live.TO_PM}")
        self.reason("corla")
        self.assertRegex(self.goes_on(), f"{brc_live.TO_PM}; .*never played: seeds 63, 64, 65")

    def test_a_pause_behind_the_last_seed_changes_nothing(self):
        def comes_online(test):
            test.owner = [None] * 5 + ["the owner is online"]
        report = self.runner_says(comes_online)
        self.assertEqual([report[key] for key in ("answer", "paused", "left")],
                         [brc_live.GOES_ON, "the owner is online", []])
        self.goes_on()

    def test_any_other_pause_is_no_end(self):
        for said in (dict(paused="the owner is online", left=[65]), dict(paused=brc_live.TO_PM, left=[65]),
                     dict(answer=brc_live.TO_PM, paused="the owner is online", left=[65]), dict(error="KeyError"),
                     dict(shutdown_error="it stayed up")):
            with self.subTest(said=said):
                self.setUp()
                self.says("corla", **said)
                self.reason("corla")
                self.lacks("corla", "a report of a run that came to its end")

    def test_a_yes_names_what_it_never_met_or_played_and_what_the_guard_held(self):
        self.says("corla", left=[65], held=[62])
        self.says("rest", bosses=dict(read=["Corla"], unread=["Beauty"], never=["Karsh"]),
                  aside="also 1 pull in runs without proof, for the PM")
        self.reason("rest")
        said = self.goes_on()
        self.assertRegex(said, "the reading corla-human: .*; never played: seeds 65; held by the guard: seeds 62")
        self.assertRegex(said, "the reading like-live: .*for the PM; .*not readable: Beauty; never met: Karsh")

    def test_a_reading_that_names_no_boss_or_no_seeds_isn_t_a_quiet_one(self):
        for what, said in (("rest", dict(bosses=None)), ("clash", dict(bosses={})), ("rest", dict(bosses=[])),
                           ("clash", dict(bosses=dict(read=[], unread=[], never=[]))), ("rest", dict(left=None)),
                           ("corla", dict(left=None)), ("clash", dict(held=None)), ("corla", dict(world_ended=None))):
            with self.subTest(what=what, said=said):
                self.setUp()
                self.says(what, **said)
                self.reason(what)
                self.lacks(what, "a report that")

    def test_the_judged_rest_settings_can_be_chosen_by_a_word_of_their_own(self):
        """The reading may have no answer, and the driver writes live's configs by this."""
        line, answer = self.line("rest"), dict(answer=None, bosses=dict(read=[], unread=["Corla"], never=[]))
        for said, words, judged in (
                ({}, "", False), (answer, f" {SIGNED}", False), (answer, f" judged-rest {SIGNED}", True),
                ({}, f" judged-rest {SIGNED}", True), (dict(answer=f"{brc_live.SHORT_OF_MANA}: seed 66"), "", True)):
            with self.subTest(said=said, words=words):
                self.beside_file["rest"].write_text(self.whole_rest, encoding="utf-8")
                self.says("rest", **said)
                self.approvals[:] = [f"{line()}{words}"]
                self.assertEqual(self.yes().judged_rest, judged)
                self.assertEqual("rest settings: live's own" in self.goes_on(), not judged)
        for words in (" judged-rest", " judged-rest ok then"):
            with self.subTest(words=words):
                self.says("rest", answer=f"{brc_live.MANA_HELD} at Corla")
                self.approvals[:] = [f"{line()}{words}"]
                self.lacks("rest", "a reason")
        corla = self.line("corla")
        self.approvals[:] = [line(), f"{corla()} judged-rest"]
        self.assertFalse(self.yes().judged_rest)  # the word means something in one line alone

    def test_a_field_of_the_build_that_neither_side_names_is_not_the_same(self):
        for name in ("worldserver_sha256", "rows_sha256"):
            with self.subTest(name=name):
                self.setUp()
                source = {key: value for key, value in self.source.items() if key != name}
                self.report["source"] = source
                self.says("corla", source=source)
                self.lacks("corla", f"a report of the judged build: another {name}")

    OTHER = "20261220_213000-brc-live-corla-human-ffffffff"

    def another(self, says, source=None):
        """Another folder of Corla's reading, this build's by default, with this in its report; None: without one."""
        run = self.sessions(self.OTHER, source=source)
        if says is not None:
            report = json.loads(self.beside_file["corla"].read_text(encoding="utf-8"))
            (run / "live-report.json").write_text(json.dumps(dict(report, source=source or self.source, **says)),
                                                  encoding="utf-8")
        return run

    def test_a_yes_names_every_other_reading_of_the_build(self):
        """The runner makes no second one, so somebody did it by hand, and the line names the one they chose."""
        self.assertNotIn("another reading", self.goes_on())
        rows = dict(self.source, rows_sha256="8" * 64)
        for says, source, words in (({}, None, f"corla-human: {brc_live.GOES_ON}"),
                                    (dict(answer=brc_live.WAITS), None, f"corla-human: {brc_live.WAITS}"),
                                    (dict(answer=brc_live.WAITS), rows, f"corla-human: {brc_live.WAITS}"),
                                    (dict(answer=None), None, "corla-human: no answer"),
                                    (dict(error="KeyError"), None, "lacks .*came to its end .error: KeyError"),
                                    (None, None, "lacks a report: no live-report.json")):
            with self.subTest(says=says, source=source):
                self.setUp()
                self.another(says, source)
                self.assertRegex(self.goes_on(), f"another reading of this build, which no line names: {self.OTHER}.*"
                                                 f" {words}")

    def test_another_reading_that_can_t_be_read_refuses_if_it_may_be_this_build_s(self):
        older = dict(self.source, revisions=dict(self.source["revisions"], source=self.before))
        for name in ("live-report.json", "state.json"):
            with self.subTest(name=name):
                self.setUp()
                run = self.another({}, older)
                self.assertNotIn(self.OTHER, self.goes_on())
                (run / name).write_text("{", encoding="utf-8")
                self.assertIn(f"{self.OTHER} is another build's, and its {name} can't be read", self.goes_on())
                self.setUp()
                (self.another({}) / name).write_text("{", encoding="utf-8")
                self.refused(f"{self.OTHER}/{name}: it can't be read whole")

    def test_a_clean_one_needs_no_reason_and_may_have_one(self):
        self.reason("rest")
        self.assertIn(brc_live.MANA_HELD, self.goes_on())

    def test_a_loss_through_mana_goes_on_and_asks_for_the_judged_rest(self):
        self.assertIn("rest settings: live's own", self.goes_on())
        self.says("rest", left=[68], answer=f"{brc_live.SHORT_OF_MANA}: seed 66 Corla pull 1, so live gets the judged "
                                            "rest settings at the release")
        self.assertIn("rest settings: the judged ones", self.goes_on())

    def test_a_report_without_one_of_the_fields_refuses(self):
        for name in ("answer", "left", "aside", "bosses", "reading"):
            with self.subTest(name=name):
                self.setUp()
                self.says("rest", **{name: ...})
                self.reason("rest")
                self.lacks("rest", name)


class RestartTest(BesideCase):
    KILLED = "worldserver-20261220_184100.out"

    def setUp(self):
        super().setUp()
        self.text = self.beside_file["restart"].read_text(encoding="utf-8")

    def evidence(self, old, new):
        """Its evidence, with this in it changed."""
        self.assertIn(old, self.text)
        self.beside_file["restart"].write_text(self.text.replace(old, new), encoding="utf-8")

    def world(self, end, up=True):
        """One more world in its time, and the evidence says nothing of it."""
        self.realm.world("19:45", end, up=up)

    def stood(self, n, minutes):
        """Its world of this number, from 0, had its last word so long after its start."""
        path = sorted(self.realm.logs.glob("worldserver-20261220_1[89]*.out"))[n]
        records.dated(path, records.began(path.stem.removeprefix("worldserver-")) + timedelta(minutes=minutes))

    def test_the_restart_test_needs_its_line(self):
        self.line("restart")
        self.refused("restart: no signed line .*write: restart <its run folder> <sha256 of its restart.txt>")

    def test_its_evidence_names_the_build(self):
        own = self.source["worldserver_sha256"]
        self.goes_on()
        self.evidence(own, " ".join(self.source["revisions"].values()))
        self.goes_on()
        for build in ("", "9" * 64, self.source["revisions"]["source"], own[:63],
                      " ".join(list(self.source["revisions"].values())[1:])):
            with self.subTest(build=build):
                self.evidence(own, build)
                self.lacks("restart", "the build it ran on")

    def test_it_says_that_each_of_the_four_cases_passed(self):
        for old, new in (("R4 passed", "It passed"), ("R3 passed", "R3 failed"), ("R3 passed", "R3"),
                         ("R3 passed", "not R3 passed"),
                         ("R4 passed", "R4 passed, but R2 failed"), ("R1 passed", "R1 passed\nR1 failed: a bot twice"),
                         ("R1 passed", "R1 passed\nR1 fai"), ("R1 passed", "R1\nR1 passed"),
                         ("R1 passed", "failed: a bot twice\nR1 passed"), ("R4 passed", "R4 passed, FAILED at first"),
                         ("R4 passed", "R4 passed, but a bot fails to load"), ("R1 passed", "a Failure\nR1 passed")):
            with self.subTest(new=new):
                self.evidence(old, new)
                self.lacks("restart", "R[1-4] passed")

    def test_the_page_says_how_long_the_killed_world_was_silent(self):
        """One that hung just then leaves nothing else behind. Only the number: what it means a person says. The newest
        of its logs counts, since its output may be silent for a while (the world of 2026-12-31, 18:54)."""
        def said(silent, where):
            self.assertIn(f"restart test: killed on purpose at 2026-12-20 18:59:08, {silent} s after its last sign of "
                          f"life, in {where}\n", self.goes_on())
        said(8, "its output")
        self.stood(2, 17.5)
        said(38, "its output")
        self.stood(2, 18.2)  # written just after the test noted the kill
        said(0, "its output")
        self.stood(2, 17.5)
        self.realm.tick("18:58:40", 120)
        self.realm.tick("18:59:09", 120)  # from after the kill
        said(28, "Ticks.log")
        (self.realm.logs / "DungeonClear.log").write_text(
            "2026-12-20 18:12:00 a run before it\n2026-12-20 18:59:06 a run in it\n2026-12-20 19:12:00 one after it\n",
            encoding="utf-8")
        said(2, "DungeonClear.log")

    def test_the_page_says_how_long_each_world_took_to_stop(self):
        """Its last tick and its shutdown are in no log of the core's, so a hang there shows only here."""
        steps = self.beside_file["restart"].with_name("steps.txt")
        text, head = steps.read_text(encoding="utf-8"), ("restart test: from the order to stop until the process was "
                                                         "gone, by its steps.txt: ")
        took = ["w{} {} s after `server shutdown 30`".format(*of) for of in ((1, 33), (2, 33), (4, 33), (5, 33))]
        self.assertIn(f"{head}{', '.join(took)}\n", self.goes_on())
        steps.write_text(text.replace("18:39:00 not running", "18:40:10 not running"), encoding="utf-8")
        self.assertIn(f"{head}{', '.join(took).replace('w2 33', 'w2 103')}\n", self.goes_on())

    def test_its_own_record_has_to_be_there_and_whole(self):
        """Nothing else says when a world was gone after its stop, and when one was killed. Without a piece of it nobody
        knows whether a world hung just then."""
        steps = self.beside_file["restart"].with_name("steps.txt")
        text = steps.read_text(encoding="utf-8")
        for left, why in (
                (None, "[(]FileNotFoundError[)]"),
                ("", "it lacks one kill, not 0; the start of worldserver-20261220_180100.out; the start of "),
                (text[:-1], "it lacks the end of its last line$"),
                (text.replace("2026-12-20 18:39:00 not running\n", ""), "when w2 was gone after `server shutdown 30`$"),
                (text.replace("the process is killed", ""), "it lacks one kill, not 0; "),
                (text + text, "it lacks one kill, not 2$"),
                (text[:text.index("2026-12-20 19:38:27")], "it lacks the end of w5$"),
                (text[:text.index("2026-12-20 19:22:00")], "it lacks the start of worldserver-20261220_192100.out$"),
                (text.replace(f"w3: up, {self.KILLED}", "w3: up"), "names, not of w3; the start of " + self.KILLED),
                (text.replace("19:38:27 w5 +1040 s: server shutdown 30", "19:38:27 w5 +1040 s: on its way"),
                 "it lacks the end of w5$")):
            with self.subTest(why=why):
                steps.unlink() if left is None else steps.write_text(left, encoding="utf-8")
                said = self.refused(f"(?m)^REFUSED: {steps.parent.name}/steps.txt: it can't be read whole.*{why}")
                self.assertNotIn("killed on purpose at", said)
        steps.write_text(text, encoding="utf-8")
        self.goes_on()

    def test_what_it_writes_while_a_world_stops_is_no_end_of_it(self):
        """The lines are restart_dungeon.py's own, from its made-up realm. It watches on until the process is gone, so a
        slow tick and a hold fall into that time; the next pull calls the stop off, and another one follows after the
        next boss. That is a planned way to pass (PM, 2027-01-01)."""
        steps = self.beside_file["restart"].with_name("steps.txt")
        text = steps.read_text(encoding="utf-8")
        order, early, off, slow, held, tick = (f"2026-12-20 18:{line}\n" for line in (
            "18:27 w1 +1040 s: server shutdown 30", "08:27 w1 +377 s: server shutdown 30",
            "08:39 w1 +389 s: called off: the next pull began", "18:40 w1 +1053 s: a slow tick of 1.50 s",
            "18:50 w1 +1056 s: held for 91 s, which don't count",
            "18:55 w1 +1061 s: a tick of 9.0 s, the guard held the world for 8.0 s of it"))
        for said in (early + off + order, order + slow + held + tick, early + slow + off + early + off + order + slow):
            with self.subTest(said=said):
                steps.write_text(text.replace(order, said), encoding="utf-8")
                self.assertIn("by its steps.txt: w1 33 s after `server shutdown 30`, w2 33 s ", self.goes_on())
        gone = "2026-12-20 18:19:00 not running\n"
        up = "2026-12-20 18:18:55 w1b: up, worldserver-20261220_180100.out\n"
        kill = "2026-12-20 18:18:55 w1 +1061 s: the process is killed; its output was last written at +1000 s\n"
        lost = "when w1 was gone after `server shutdown 30`"
        for old, said, why in (
                (order, early + order, lost), (order, early + off.replace(" w1 ", " w2 ") + order, lost),
                (order, order + up, f"{lost}; the end of w1b"),
                (order, order + kill, f"{lost}; one kill, not 2; a kill of .* R3 line names, not of w1"),
                (text[text.index(gone):], "", f"{lost}; one kill, not 0; .*"), (order, order + off, "the end of w1")):
            with self.subTest(why=why, said=said):
                steps.write_text(text.replace(old, said), encoding="utf-8")
                self.refused(f"(?m)^REFUSED: {steps.parent.name}/steps.txt: it can't be read whole, it lacks {why}$")

    def test_a_world_that_no_case_names_needs_its_end_too(self):
        """The one that came up after the kill is only named in another line of the evidence."""
        steps = self.beside_file["restart"].with_name("steps.txt")
        text = steps.read_text(encoding="utf-8")
        steps.write_text(text + "2026-12-20 19:42:00 w6: up, worldserver-20261220_194100.out\n", encoding="utf-8")
        self.refused(f"(?m)^REFUSED: {steps.parent.name}/steps.txt: it can't be read whole, it lacks the end of w6$")

    def test_the_world_it_killed_is_the_one_that_its_line_names(self):
        """Or the silence on the page would be another world's."""
        self.evidence(self.KILLED, "worldserver-20261220_190100.out")
        self.refused("(?m)^REFUSED: .*/steps.txt: .* it lacks a kill of the world that its R3 line names, not of w3$")

    def test_the_ticks_have_to_say_when_the_killed_world_was_last_heard_of(self):
        """A log that isn't whole there would name too long a silence, or none."""
        log = self.realm.logs / "Ticks.log"
        text = log.read_text(encoding="utf-8")
        for left, why in ((None, "FileNotFoundError"), ("", "it has nothing from before 2026-12-20 18:59:08"),
                          (text[text.index("2026-12-20 19:"):], "it has nothing from before 2026-12-20 18:59:08"),
                          (text.replace("2026-12-20 18:43:12 Last 2 diffs summary:\n", ""), "it isn't whole at its "
                           r"line \d+, at 2026-12-20 18:43:12")):
            with self.subTest(why=why):
                self.refused("(?m)^REFUSED: claude-brc's Ticks.log can't say when the world of 2026-12-20 18:41:00 "
                             f"last wrote to it: {why}$", change=log.unlink if left is None else partial(
                                 log.write_text, left, encoding="utf-8"))
        for at in ("18:23:12", "19:03:12"):  # another world's place, before it and after the kill
            torn = text.replace(f"2026-12-20 {at} Last 2 diffs summary:\n", "")
            self.assertNotEqual(torn, text)
            _, said = self.answer(change=partial(log.write_text, torn, encoding="utf-8"))
            self.assertNotIn("can't say when", said)

    def test_one_command_reads_it_as_the_release_will(self):
        """It is asked right after the test, so that a no doesn't come only at the release (PM, 2027-01-01)."""
        proof, steps = self.beside_file["restart"], self.beside_file["restart"].with_name("steps.txt")
        page = [line for line in self.goes_on().splitlines() if line.startswith("restart test: ")]
        whole = steps.read_text(encoding="utf-8")

        def asked(run=proof.parent, of=self.runs / records.SETS):
            return self.command(["restart", "--run", str(run), "--of", str(of)])
        code, said = asked()
        self.assertEqual((code, [line for line in said.splitlines() if line.startswith("restart test: ")]), (0, page))
        self.assertEqual(said.splitlines()[-1], "NOT asked here: a long tick, a world without its first line, and a "
                         "damaged Ticks.log outside the killed world's time. The release asks for those, too")
        # `first.sh`, which plays the first restart test of a build, goes by this beginning and by "REFUSED: " below.
        self.assertEqual(said.splitlines()[-2], f"nothing lacks in it; its line: restart {proof.parent.resolve()} "
                                                f"{sha(proof)}")
        older, before = self.restarted(15), self.restarted(6)  # one after that run of the build, and one before it
        code, said = asked()
        self.assertNotIn(before.parent.name, said)
        self.assertIn((0, True), [(code, f"needs its line too: restart_run {older.parent.name} " in said)])
        for path, left, why in (
                (steps, whole.replace("not running", "", 1), "steps.txt: it can't be read whole, it lacks"),
                (proof, self.text.replace("R4 passed", "R4"), "restart.txt: it lacks one line that names R4"),
                (proof, None, "restart.txt")):
            with self.subTest(why=why):
                path.unlink() if left is None else path.write_text(left, encoding="utf-8")
                code, said = asked()
                self.assertEqual(code, 1, said)
                self.assertRegex(said, f"(?m)^REFUSED: .*{re.escape(why)}")
                self.assertNotRegex(said, "(?m)^nothing lacks in it")
                proof.write_text(self.text, encoding="utf-8")
                steps.write_text(whole, encoding="utf-8")
        for run, of, why in ((older.parent, self.runs / records.SETS, "it lacks the newest restart test since"),
                             (self.runs / records.SETS, self.runs / records.SETS, "a restart test's folder is"),
                             (proof.parent, proof.parent, "no report that names its realm")):
            with self.subTest(why=why):
                code, said = asked(run, of)
                self.assertEqual(code, 1, said)
                self.assertRegex(said, f"(?m)^REFUSED: .*{why}")

    def test_the_world_it_killed_belongs_to_it_alone(self):
        """Without its folder the same world is the last run's before it."""
        self.goes_on()
        shutil.rmtree(self.beside_file["restart"].parent)
        self.line("restart")
        self.refused("restart: no signed line")

    def test_it_has_a_folder_of_its_own_kind_beside_the_sets(self):
        for name in ("restart", "20261220_180000-brc-live-restart", "20261220_180000-tott-restart"):
            with self.subTest(name=name):
                self.setUp()
                line = self.line("restart")()
                folder = self.beside_file["restart"].parent
                folder.rename(self.runs / name)
                self.approvals.append(line.replace(folder.name, name))
                self.lacks("restart", "a folder <date>_<time>-brc-restart beside the sets', made after them")

    def test_its_line_names_the_world_it_killed(self):
        for named in ("", "worldserver-20261220_170100.out", "worldserver-20261220_180100.out",
                      f"{self.KILLED} worldserver-20261220_180100.out"):
            with self.subTest(named=named):
                self.evidence(self.KILLED, named)
                self.lacks("restart", "the output of the one world that it killed")

    def test_a_world_that_crashed_or_never_came_up_in_it_refuses(self):
        for end, up in ((CRASHED, True), (HALTED, True), (ENDED, False)):
            with self.subTest(end=end[-20:], up=up):
                self.setUp()
                self.world(end, up)
                self.lacks("restart", "but for the killed one: worldserver-20261220_194500.out")

    def test_each_case_names_the_outputs_of_its_worlds_and_they_are_there(self):
        """One that is gone may have been a crash, and nothing else would say so."""
        first, last = "worldserver-20261220_180100.out", "worldserver-20261220_192100.out"
        for old, new, why in ((f", {first}", "", "R1"), (first, "worldserver-20261220_170100.out", "20261220_170100"),
                              (first, "worldserver-20261220_180200.out", "20261220_180200")):
            with self.subTest(old=old, new=new):
                self.evidence(old, new)
                self.lacks("restart", f"the outputs of its worlds.*{why}")
        self.evidence("R1", "R1")
        self.goes_on()
        (self.realm.logs / last).unlink()
        self.lacks("restart", f"the outputs of its worlds.*{last}")
        (self.realm.logs / self.KILLED).unlink()  # its silence can't be told then, and the reason is the same
        self.lacks("restart", "the output of the one world that it killed")

    def test_a_world_that_was_started_after_it_needs_no_name(self):
        self.world(ENDED)
        self.goes_on()

    def test_the_killed_world_had_come_up(self):
        self.realm.world("18:41", CRASHED, up=False)
        self.lacks("restart", "the output of the one world that it killed")

    def test_the_server_started_again_after_it_was_killed(self):
        for minute in (1, 21):
            (self.realm.logs / f"worldserver-20261220_19{minute:02}00.out").unlink()
        self.lacks("restart", f"a world that came up after the killed one, {self.KILLED}")

    def test_the_world_it_killed_didn_t_end_by_itself(self):
        for broke in (">> ASSERTION FAILED: x", ">> ABORTED", ">> FATAL ERROR: y"):
            with self.subTest(broke=broke):
                records.dated(self.realm.world("18:41", f"{broke}\n  at a line", minutes=18), records.DAY + timedelta(
                    hours=18, minutes=59))
                self.lacks("restart", f"a world that somebody killed: {self.KILLED}")

    def test_its_worlds_stood_for_15_minutes_after_each_start(self):
        """From when they were up. The first one is where it began, and nobody started it for the test."""
        self.stood(0, 3)
        self.goes_on()
        for n, minutes in ((1, 5), (2, 5), (3, 17), (4, 14)):
            with self.subTest(n=n):
                self.setUp()
                self.stood(n, minutes)
                self.lacks("restart", "at least four that stood for 15 minutes, the killed one among them: 3 did")
        self.setUp()
        self.realm.world("19:45", ENDED, minutes=18)  # one more doesn't stand in for the killed one
        self.stood(2, 5)
        self.lacks("restart", "the killed one among them")

    def test_a_yes_prints_its_lines_and_says_what_nobody_checked(self):
        self.text = self.text.replace("R2 passed: the same", "R2 passed, but it didn't reach Rom'ogg: the same")
        self.beside_file["restart"].write_text(self.text, encoding="utf-8")
        said = self.goes_on()
        for line in self.text.splitlines():
            self.assertIn(f"restart test: {line}", said)
        self.assertRegex(said, "the restart test with bots inside.*NOT checked by this script: that no bot was loaded "
                               "twice, the way to Rom'ogg, and whether a world was held: that time isn't taken "
                               "off its 15 minutes")

    def test_a_crash_in_its_time_is_no_kill(self):
        """An access violation has no word in the world's own output (2026-12-24), only its dump."""
        began = 18 + self.AFTER
        for at in (began, began + 50 / 60, began + 3):
            with self.subTest(at=at):
                self.setUp()
                self.lacks_a_crash(self.realm.dump(at))
        self.setUp()
        dump = self.realm.dump(began - 1 / 60)
        said = self.refused(f"(?m)^REFUSED: .*-brc-live-.*: the server crashed, and .*: {re.escape(dump.name)}$")
        self.assertNotIn("in which no world crashed", said)  # the run's before it, and the same build's
        self.of_another(began - 1 / 30)
        self.realm.dump(began + 1, "020e207d73eb_worldserver.exe_[20-12_19-0-0].txt")
        self.goes_on()
        self.of_another(began + 2)
        self.realm.dump(began + 2.1)  # the next run's own
        self.goes_on()

    def of_another(self, hour):
        """A run of another build that began at this hour."""
        named = dict(self.source["revisions"], source="c" * 40)
        self.sessions(f"{records.DAY + timedelta(hours=hour):{records.STAMP}}-brc-diag-ffffffff",
                      source=dict(self.source, revisions=named))

    def test_without_the_server_s_own_folder_nobody_knows_of_a_dump(self):
        self.realm.server.unlink()
        self.lacks("restart", r"a report of the sets and worlds that can be read [(]ValueError: no worldserver.exe in ")

    def lacks_a_crash(self, dump):
        self.lacks("restart", f"a time in which no world crashed: .*{re.escape(dump.name)}")

    def test_a_folder_that_only_looks_like_one_refuses(self):
        """A second try in a folder of another name is what a person does by hand."""
        for name in ("20261220_200000-brc-restart-2", "20261220_200000-brc-restarted", "20261220_200000-BRC-restart",
                     "20261220_200000-brc-restart-aaaaaaaa", "20261220_200000-brc-live-restart", "brc-restart-again"):
            with self.subTest(name=name):
                (self.runs / name).mkdir()
                self.refused(f"{name}: it looks like a restart test, and one is a folder <date>_<time>-brc-restart")
                (self.runs / name).rmdir()
        # another dungeon's, and one from before the sets
        for name in ("20261220_200000-tott-restart", "20261220_080000-brc-restart-2"):
            (self.runs / name).mkdir()
        self.goes_on()

    def test_the_newest_one_counts_and_each_before_it_needs_a_line(self):
        first = self.line("restart")()
        newer = self.restarted(20)
        self.approvals.append(first)
        self.lacks("restart", "the newest restart test since the sets, 20261220_200000-brc-restart")
        self.approvals[:] = [f"restart {newer.parent} {sha(newer)}"]
        self.refused("restart_run: no signed line for 20261220_180000-brc-restart")
        self.approvals.append("restart_run 20261220_180000-brc-restart a member was pinned too late")
        self.refused(f"crash: no signed line for {self.KILLED} ")  # only the newest one explains its own
        self.approvals.append(f"crash {self.KILLED} {sha(self.realm.logs / self.KILLED)} killed on purpose by the test")
        self.assertIn("restart_run 20261220_180000-brc-restart a member was pinned too late", self.goes_on())

    def test_one_between_the_stimuli_and_the_end_of_the_sets_refuses(self):
        """It writes to the characters' database. One from before the stimuli says nothing of them, but it was played on
        this build too, which ran already, so the world that it killed needs its line."""
        self.restarted(6)
        killed = "worldserver-20261220_064100.out"
        self.refused(f"crash: no signed line for {killed} ")
        self.approvals.append(f"crash {killed} {sha(self.realm.logs / killed)} killed on purpose by the test")
        self.goes_on()
        for hour in (11, 12.5, 13.5):  # and one is made while the last session of the sets still plays
            with self.subTest(hour=hour):
                self.setUp()
                self.restarted(hour)
                self.refused("-brc-restart: a restart test between the stimuli and the end of the sets")


if __name__ == "__main__":
    unittest.main()
