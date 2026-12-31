"""What was played beside the sets: the rounds before them, and after them the three readings and the restart test. Each
needs the PM's line, and what its report says decides whether that line is enough (PM, 2026-12-31)."""
from __future__ import annotations

import json
import shutil
import unittest

import release_records as records
from release_records import CRASHED, ENDED, HALTED, sha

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


class RoundsTest(BesideCase):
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


class BuildTest(BesideCase):
    def test_each_ran_on_the_judged_build_with_its_binary_and_its_rows(self):
        for what in ("rounds", "corla", "rest", "clash"):
            for key, other in (("revisions", dict(self.source["revisions"], playerbots="9" * 40)),
                               ("worldserver_sha256", "9" * 64), ("rows_sha256", "9" * 64), ("rows_sha256", None)):
                with self.subTest(what=what, key=key):
                    self.setUp()
                    self.says(what, source=dict(self.source, **{key: other}))
                    self.lacks(what, key)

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
    KILLED = "worldserver-20261220_182100.out"

    def setUp(self):
        super().setUp()
        self.text = self.beside_file["restart"].read_text(encoding="utf-8")

    def evidence(self, old, new):
        """Its evidence, with this in it changed."""
        self.assertIn(old, self.text)
        self.beside_file["restart"].write_text(self.text.replace(old, new), encoding="utf-8")

    def world(self, minute, end, up=True):
        """One more world in its time, and the evidence says nothing of it."""
        self.realm.world(f"18:{minute:02}", end, up=up)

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
        for old, new in (("R3 passed", "R3 failed"), ("R3 passed", "R3"), ("R3 passed", "not R3 passed"),
                         ("R4 passed", "R4 passed, but R2 failed"), ("R1 passed", "R1 passed\nR1 failed: a bot twice"),
                         ("R1 passed", "R1 passed\nR1 fai"), ("R1 passed", "R1\nR1 passed"),
                         ("R1 passed", "failed: a bot twice\nR1 passed")):
            with self.subTest(new=new):
                self.evidence(old, new)
                self.lacks("restart", "R[1-4] passed")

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
                self.world(45, end, up)
                self.lacks("restart", "but for the killed one: worldserver-20261220_184500.out")

    def test_it_names_the_output_of_each_of_its_worlds(self):
        """One that is gone may have been a crash, and nothing else would say so."""
        gone = "worldserver-20261220_180100.out"
        for old, new, other in ((f", {gone}", "", gone), (gone, self.KILLED, gone),
                                (gone, "worldserver-20261220_170100.out", "worldserver-20261220_170100.out"),
                                (", worldserver-20261220_184100.out", "", "worldserver-20261220_184100.out")):
            with self.subTest(old=old, new=new):
                self.evidence(old, new)
                self.lacks("restart", f"the output of each of its worlds.*{other}")
        self.evidence("R1", "R1")
        self.goes_on()
        self.world(45, ENDED)
        self.lacks("restart", "the output of each of its worlds.*worldserver-20261220_184500.out")
        (self.realm.logs / "worldserver-20261220_184500.out").unlink()
        self.goes_on()
        (self.realm.logs / gone).unlink()
        self.lacks("restart", f"the output of each of its worlds.*{gone}")
        self.evidence(f", {gone}", "")
        self.lacks("restart", "the output of each of its worlds.*R1")

    def test_the_killed_world_had_come_up(self):
        self.realm.world("18:21", CRASHED, up=False)
        self.lacks("restart", "the output of the one world that it killed")

    def test_the_server_started_again_after_it_was_killed(self):
        for minute in (31, 41):
            (self.realm.logs / f"worldserver-20261220_18{minute}00.out").unlink()
        self.lacks("restart", f"a world that came up after the killed one, {self.KILLED}")

    def test_the_newest_one_counts_and_each_before_it_needs_a_line(self):
        first = self.line("restart")()
        newer = self.restarted(20)
        self.approvals.append(first)
        self.lacks("restart", "the newest restart test since the sets, 20261220_200000-brc-restart")
        self.approvals[:] = [f"restart {newer.parent} {sha(newer)}"]
        self.refused("restart_run: no signed line for 20261220_180000-brc-restart")
        self.approvals.append("restart_run 20261220_180000-brc-restart a member was pinned too late")
        self.assertIn("restart_run 20261220_180000-brc-restart a member was pinned too late", self.goes_on())

    def test_one_between_the_stimuli_and_the_end_of_the_sets_refuses(self):
        """It writes to the characters' database. One from before the stimuli was another build's."""
        self.restarted(9)
        self.goes_on()
        for hour in (11, 12.5):
            with self.subTest(hour=hour):
                self.setUp()
                self.restarted(hour)
                self.refused("-brc-restart: a restart test between the stimuli and the end of the sets")


if __name__ == "__main__":
    unittest.main()
