"""A run the harness killed a member in (`dojo killat`) never helps a dungeon's judge: no clear, no fight, no death."""

import tempfile
import unittest
from pathlib import Path

import test_brc_judge
import test_stonecore_judge
import test_tjs_judge
import test_tott_judge
import test_vortex_pinnacle_judge
from leeroy_dojo.realm import sets
from leeroy_dojo.realm.gates import Run

KILLED = "the harness killed a member"
STRUCK = Run(record=None, lines=[], no_lines=f"instance 3: {KILLED}")


class EveryJudgeTest(unittest.TestCase):
    def struck(self, judged, *sets):
        """The gates that still pass once each set's first run was struck, by name. Every other one that passed before is
        no data and says why."""
        before, after = judged(*sets), judged(*[[STRUCK, *runs[1:]] for runs in sets])
        passed = [name for name, gate in before.items() if gate.verdict == "pass"]
        self.assertTrue(passed)
        for name in passed:
            if after[name].verdict != "pass":
                self.assertEqual(after[name].verdict, "no data", name)
                self.assertIn(KILLED, after[name].detail, name)
        return {name: after[name].detail for name in passed if after[name].verdict == "pass"}

    def runless(self, still, *names):
        """What still passes reads the boot logs and the stimuli alone, never a run."""
        self.assertEqual(set(still), set(names))

    def test_blackrock_caverns(self):
        t = test_brc_judge
        self.runless(self.struck(t.gates, [t.run() for _ in range(10)], [t.run(level=80) for _ in range(5)]),
                     "G1", "G8", "G9", "G10", "C8")

    def test_throne_of_the_tides(self):
        t = test_tott_judge
        self.runless(self.struck(t.gates, [t.run() for _ in range(10)], [t.run(level=80) for _ in range(5)]),
                     "G1", "G8", "G9", "G10", "G11")

    def test_temple_of_the_jade_serpent(self):
        t = test_tjs_judge
        self.runless(self.struck(t.judged, t.set_a(), t.set_b()), "G1", "G8", "G9", "G11")

    def test_the_stonecore(self):
        t = test_stonecore_judge
        self.runless(self.struck(t.judged, t.set_a(), t.set_b(), t.clear_83()),
                     "G1", "G8", "G9", "G11", "C2b", "C5b", "C7")

    def test_the_vortex_pinnacle(self):
        t = test_vortex_pinnacle_judge
        still = self.struck(t.judged, t.set_a(), t.set_b(), t.clear_83())
        counted = {"G2": "9/10", "G3": "4/5", "G7": "9/10", "C3": "9/10"}  # enough runs without the struck one
        for name, count in counted.items():
            self.assertIn(count, still.pop(name), name)
        self.runless(still, "G1", "G8", "G9", "G11", "C4", "C9")


class SetsRunnerTest(unittest.TestCase):
    """The sets' runner never expects the line (#808's review, M-1): every judged set goes through this one place."""

    def test_a_struck_run_reaches_no_judge(self):
        for name, table in sets.TABLES.items():
            opened, closed = table.tags
            log = [f"{tag} instance={i} pool=900" for i in (7, 8) for tag in (opened, closed)]
            log.insert(1, "dojo_killat instance=7 map=645 player=12 state=strike x=150.40 y=933.70 z=-489.10")
            state = dict(sessions=[dict(name="s1")],
                         runs=[dict(set="A", seed=i, session="s1", plan=f"tp-{i}", manual=False, crashed=False,
                                    record=dict(instanceId=i, compSeed=i)) for i in (7, 8)])
            with self.subTest(name), tempfile.TemporaryDirectory() as out:
                folder = Path(out) / "s1"
                folder.mkdir()
                (folder / "Server.log").write_text("\n".join(log) + "\n", encoding="utf-8")
                struck, other = [run for _, run in sets._paired(Path(out), state, table)]
                self.assertEqual((struck.record, struck.lines, struck.no_lines), (None, [], f"instance 7: {KILLED}"))
                self.assertEqual((other.record["compSeed"], len(other.lines)), (8, 2))


if __name__ == "__main__":
    unittest.main()
