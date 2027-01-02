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
from types import SimpleNamespace
import unittest
from unittest import mock

import release_records as records
from release_records import CRASHED, ENDED, git, JudgedCase, OLDER, PULLS, SETS, STIM, UP, sha
import test_brc_control as played  # the dojo's own control runs and rounds, on a made-up realm
import test_release_sets as of_sets
from leeroy_dojo.realm import brc_control, sets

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
        # These rounds were played for the counter alone, and their own answer isn't a yes.
        self.approvals.append(f"rounds_run {self.rounds.name} played to show the judge a counter")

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
        self.change(other / "state.json", lambda state: (  # and how its world ended nobody can tell any more
            state["source"]["revisions"].update(source=self.before), state["sessions"][0].update(started_at=4e9)))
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
        self.outputs[self.control].unlink()  # nothing else asks about the worlds of control runs
        self.refused(f"REFUSED: {self.control.name}: s1: no output of its world is there")
        self.setUp()
        with (self.rounds / "s1" / "Server.log").open("a", encoding="utf-8") as log:
            log.write("a line that its runner didn't keep\n")
        self.show(self.control, self.rounds)
        self.refused(f"{self.rounds.name}: its s1/Server.log is another one than it kept")

    def test_their_worlds_are_looked_for_in_their_own_realm(self):
        there, output = records.Realm(self.data / "elsewhere", "claude-brc-2"), self.outputs[self.rounds]
        there.world(datetime.strptime(output.stem[-15:], records.STAMP))  # with its ticks, as a real one's
        output.unlink()
        self.refused(f"REFUSED: {self.rounds.name}: s1: no output of its world is there")
        self.change(self.rounds / "rounds-report.json",
                    lambda said: said["preflight"].update(layout=str(there.layout)))
        self.goes_on()

    def test_worlds_that_nobody_can_read_refuse(self):
        self.change(self.rounds / "state.json", lambda state: state["sessions"][0].pop("started_at"))
        self.refused(f"{self.rounds.name}: its worlds can't be read")

    # The sets' own stimuli: the judge lists them too as soon as a line of theirs shows a counter

    RISEN = dict(skull_hits=4, zealots_evolved=2, zealot_unbeamed_s_max=4, mind_controlled=1, stall_samples=110,
                 flicker_max_10s=1)

    def own(self, folder=STIM, **shows):
        """These counters rise in one instance of the stimuli. Returns what the judge writes of them by itself."""
        line = records.good.mech_line({**dict.fromkeys(brc_control.COUNTERS, 0), **shows})
        pulls = dict(PULLS, wipe=dict(PULLS["wipe"], shows=[line.replace("_mech ", "_mech instance=1 ")]))
        shutil.rmtree(self.runs / folder, ignore_errors=True)
        self.stim(folder, instances=pulls)
        layout = SimpleNamespace(data=self.data / "data")
        return json.loads(json.dumps(sets._stimuli_show(layout, sets.BRC, folder, self.source)[1]))

    def test_what_the_sets_own_stimuli_showed_goes_on_alone_and_beside_a_named_run(self):
        """They are no run that a person named, and are asked already as the ones that decide (PM, 2026-12-31)."""
        for named, shows in (((), self.RISEN), ((self.control,), dict(mind_controlled=1))):
            with self.subTest(named=len(named)):
                self.setUp()
                self.show(*(self.runs / folder.name for folder in named))
                self.report["shown_by"].append(self.own(**shows))
                said = self.goes_on()
                self.assertRegex(said, f"shown by {STIM} .*mind_controlled 1 .stimulus wipe, dojo_brc_mech")
                self.assertNotIn(f"shown_by {STIM}/", said)

    def test_the_judge_has_to_write_the_same_of_them_again(self):
        def count(own):
            own["counters"]["skull_hits"]["value"] = 5

        def line(own):
            own["counters"]["skull_hits"]["line"] += " "
        for how in (count, line, lambda own: self.report["shown_by"].remove(own),
                    lambda own: self.report["shown_by"].append(own), lambda own: self.report["shown_by"].reverse(),
                    lambda own: self.report.pop("shown_by")):
            with self.subTest(how=how.__name__):
                self.setUp()
                self.show(self.control)
                self.report["shown_by"].append(own := self.own(**self.RISEN))
                how(own)
                self.refused("judge, again: .*don't show what the report says")

    def test_other_stimuli_of_the_build_show_the_judge_nothing(self):
        self.show()
        self.report["shown_by"] += [self.own(OLDER, **self.RISEN), self.own(**self.RISEN)]
        self.refused(f"judge, again: .*--shown-by {OLDER}")

    def test_a_dungeon_whose_judge_takes_no_named_run_goes_on_with_them(self):
        code = self.repo / "dojo" / "leeroy_dojo" / "realm" / "sets.py"
        kept = code.read_text(encoding="utf-8")
        try:
            self.assertEqual(kept.count("shown_by=_brc_shown,"), 1)
            other = self.commit(kept.replace("shown_by=_brc_shown,", ""), "dojo/leeroy_dojo/realm/sets.py",
                                title="a table without --shown-by")
            git(self.repo, "update-ref", "refs/remotes/origin/main", other)
            self.judged_by(other)
            self.approvals.append(f"merges 901 {self.merged} it only adds a line")
            self.report["merges"] = [dict(number=901, commit=self.merged, title="Both sides", sides="both")]
            self.report["shown_by"] = [self.own(**self.RISEN)]
            self.goes_on()
        finally:
            git(self.repo, "update-ref", "refs/remotes/origin/main", self.merged)
            code.write_text(kept, encoding="utf-8")

    def test_a_resume_leaves_them_alone_and_the_named_runs_are_still_asked_for(self):
        self.report.update(ok=False, shown_by=[self.own(mind_controlled=1)])
        for gate in self.report["gates"]:
            if gate["name"] == "G7":
                gate["verdict"] = "no data"
        self.assertRegex(self.refused("gates: G7 no data"), "after every `--resume` comes `realm sets --judge ")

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
        self.refused("only `--resume` writes how the run ended, and after every `--resume` comes `realm sets --judge "
                     ".*--shown-by.* judge's checkout")


if __name__ == "__main__":
    unittest.main()
