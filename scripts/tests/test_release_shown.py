"""The other runs that showed the judge that a counter counts: control runs, in which a thing was made to happen, and
one of the rounds (gate rule H). Blackrock is judged so: no counter ever rose in its sets. The release asks the judge's
own code for what each of them gave, and they are evidence then, their records and their worlds too (PM, 2026-12-31)."""
from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import re
import shutil
import tempfile
import unittest
from unittest import mock

import release_records as records
from release_records import CRASHED, ENDED, JudgedCase, SETS, UP, sha
import test_brc_control as played  # the dojo's own control runs and rounds, on a made-up realm
import test_release_sets as of_sets
from leeroy_dojo.realm import brc_control

OTHER = "20231114_160000-brc-control-dddddddd"


class ShownTest(JudgedCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        temporary = tempfile.TemporaryDirectory(prefix="leeroy-shown-")
        cls.addClassCleanup(temporary.cleanup)
        cls.kept = Path(temporary.name)
        maker = played.ShownByTest()
        maker.setUp()
        try:
            maker.source = dict(records.SOURCE, revisions=dict(records.SOURCE["revisions"], source=cls.build),
                                judge=cls.judge)
            maker.rows.update(records.ROWS)
            for out in (maker.play()["out"], maker.rounds(mind_controlled=1, flicker_max_10s=2)["out"]):
                shutil.copytree(out, cls.kept / Path(out).name)
        finally:
            maker.doCleanups()

    def setUp(self):
        """Sets in which no counter ever rose, and the two folders that show the judge that each of them counts."""
        super().setUp()
        ran, lines = records._whole()
        quiet = {session: [re.sub(f"({'|'.join(brc_control.COUNTERS)})=\\d+", r"\1=0", line) for line in of]
                 for session, of in lines.items()}
        whole = mock.patch.object(records, "_whole", lambda: (ran, quiet))
        whole.start()
        self.addCleanup(whole.stop)
        self.control, self.rounds = (Path(shutil.copytree(folder, self.runs / folder.name))
                                     for kind in ("control", "rounds") for folder in self.kept.glob(f"*-{kind}-*"))
        self.outputs = {folder: self.world_of(folder) for folder in (self.control, self.rounds)}
        self.show(self.control, self.rounds)

    def world_of(self, folder):
        """The output of the one world that a folder's session had, and what its runner wrote of it."""
        log = folder / "s1" / "Server.log"
        log.write_text(f"{UP}\n{log.read_text(encoding='utf-8')}{ENDED}\n", encoding="utf-8")
        report, = folder.glob("*-report.json")
        self.change(report, lambda said: said.update(preflight=self.preflight))

        def settled(state):
            session, = state["sessions"]
            session["native_logs"]["Server.log"] = sha(log)
            for n, run in enumerate(state["runs"]):
                run["record"]["startedAtMs"] = int(session["started_at"] + 60 * n + 90) * 1000
        state = self.change(folder / "state.json", settled)
        return self.realm.world(datetime.fromtimestamp(state["sessions"][0]["started_at"] + 1))

    @staticmethod
    def change(path, how):
        said = json.loads(path.read_text(encoding="utf-8"))
        how(said)
        path.write_text(json.dumps(said), encoding="utf-8")
        return said

    def show(self, *folders):
        """What `realm sets --judge <run> --shown-by <folder>...` writes of these folders."""
        self.report["shown_by"] = json.loads(json.dumps(brc_control.shown_by(folders, self.source)[1]))

    def test_the_judge_counts_what_control_runs_and_the_rounds_showed(self):
        said = self.goes_on()
        self.assertRegex(said, f"shown by {self.control.name} .*zealots_evolved 2 .*stall_samples 110 .*skull_hits 4 ")
        self.assertRegex(said, f"shown by {self.rounds.name} .*mind_controlled 1 ")

    def test_a_yes_names_every_folder_each_record_in_it_and_what_gave_nothing(self):
        other = Path(shutil.copytree(self.control, self.runs / OTHER))
        self.change(other / "state.json", lambda state: state["source"]["revisions"].update(source=self.before))
        (self.control / "rulings.json").write_text("[]", encoding="utf-8")
        self.show(self.control, self.rounds, other)
        said = self.goes_on()
        self.assertIn(f"nothing from {OTHER}, another build's commits", said)
        for folder in (self.control, self.rounds, other):
            for path in folder.glob("*.json"):
                with self.subTest(folder=folder.name, name=path.name):
                    self.assertIn(f"shown_by {folder.name}/{path.name} {sha(path)}", said)

    def test_sets_that_need_what_other_runs_showed_go_on_with_all_of_it_alone(self):
        def without(kind):
            return lambda: self.report.update(shown_by=[
                of for of in self.report["shown_by"] if kind not in of["folder"]])

        def longer():
            with (self.control / "s1" / "Server.log").open("a", encoding="utf-8") as log:
                log.write("a line that its runner didn't keep\n")

        def another():
            self.change(self.rounds / "state.json", lambda state: state["source"].update(worldserver_sha256="9" * 64))

        def more():
            self.report["shown_by"][0]["counters"]["skull_hits"]["value"] = 5

        def elsewhere():
            self.report["shown_by"][0]["folder"] = f"../runs/{self.control.name}"
        for change, words in ((lambda: self.report.pop("shown_by"), "gates: G7 pass, .*again.* no data"),
                              (without("control"), "gates: G7 pass, .*again.* no data"),
                              (without("rounds"), "gates: G7 pass, .*again.* no data"),
                              (lambda: shutil.rmtree(self.control), "judge, again: .*no readable state.json"),
                              (longer, "judge, again: .*don't show what the report says"),
                              (another, "judge, again: .*don't show what the report says"),
                              (elsewhere, "judge, again: .*don't show what the report says"),
                              (more, "judge, again: .*don't show what the report says")):
            with self.subTest(words=words, change=change.__name__):
                self.setUp()
                change()
                self.refused(words)

    def test_every_record_of_theirs_that_can_t_be_read_whole_refuses(self):
        """A ruling or a hold that nobody can read would be none."""
        for folder in (self.control, self.rounds):
            for name, said in (("rulings", []), ("guard-notes", dict(unreadable=[], void=[])),
                               ("guard-void", dict(rule="r", unreadable=[], void=[]))):
                (folder / f"{name}.json").write_text(json.dumps(said), encoding="utf-8")
        self.show(self.control, self.rounds)
        self.goes_on()
        wrong = of_sets.DamagedTest.WRONG
        rulings = dict(wrong, twice=lambda data: b'[{"plan": "tp-1", "plan": "tp-2"}]', a_list=lambda data: b"{}")
        there = [path for folder in (self.control, self.rounds) for path in sorted(folder.glob("*.json"))]
        self.assertEqual(len(there), 10)
        for path in there:
            for how, damage in (rulings if path.name == "rulings.json" else wrong).items():
                with self.subTest(path=f"{path.parent.name[16:]}/{path.name}", how=how):
                    code, said = of_sets.DamagedTest.damaged(self, path, damage)
                    self.assertEqual(code, 1, said)
                    self.assertRegex(said, f"REFUSED: {path.parent.name}/{path.name}: it can't be read whole")

    def test_a_world_of_theirs_that_crashed_needs_its_line(self):
        for folder, output in self.outputs.items():
            with self.subTest(folder=folder.name[16:]):
                kept = self.approvals
                self.realm.world(datetime.strptime(output.stem[-15:], records.STAMP), CRASHED)
                self.assertRegex(self.refused(f"write: crash {output.name} "), f"a world of {folder.name} that did not")
                self.approvals = [*kept, f"crash {output.name} {sha(output)} the disk was full that night"]
                self.goes_on()

    def test_a_world_of_theirs_without_its_output_or_its_log_refuses(self):
        self.outputs[self.rounds].unlink()
        self.refused(f"REFUSED: {self.rounds.name}: s1: no output of its world is there")  # and no line signs that
        self.setUp()
        with (self.rounds / "s1" / "Server.log").open("a", encoding="utf-8") as log:
            log.write("a line that its runner didn't keep\n")
        self.show(self.control, self.rounds)
        self.refused(f"{self.rounds.name}: its s1/Server.log is another one than it kept")

    def test_their_worlds_are_looked_for_in_their_own_realm(self):
        there, output = records.Realm(self.data / "elsewhere", "claude-brc-2"), self.outputs[self.rounds]
        shutil.move(output, there.logs / output.name)
        self.refused(f"REFUSED: {self.rounds.name}: s1: no output of its world is there")
        self.change(self.rounds / "rounds-report.json",
                    lambda said: said["preflight"].update(layout=str(there.layout)))
        self.goes_on()

    def test_worlds_that_nobody_can_read_refuse(self):
        self.change(self.rounds / "state.json", lambda state: state["sessions"][0].pop("started_at"))
        self.refused(f"{self.rounds.name}: its worlds can't be read")

    def test_a_report_from_behind_a_resume_says_what_has_to_follow(self):
        """`--resume` writes one without `shown_by`, so the gate has no data again."""
        self.report["ok"] = False
        for gate in self.report["gates"]:
            if gate["name"] == "G7":
                gate["verdict"] = "no data"
        self.assertNotIn("--resume", self.refused("gates: G7 no data"))
        self.report.pop("shown_by")
        said = self.refused("gates: G7 no data")
        self.assertRegex(said, "after every `--resume` comes `realm sets --judge .*--shown-by.* judge's checkout")
        self.report.update(stopped=..., preflight=..., sessions=...)
        self.assertRegex(self.refused("only `--resume` writes how the run ended"),
                         "after every `--resume` comes `realm sets --judge .*--shown-by.* judge's checkout")


if __name__ == "__main__":
    unittest.main()
