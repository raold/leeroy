"""A run the harness killed a member in (`dojo killat`) never helps a dungeon's judge: no clear, no fight, no death."""

import unittest

import test_brc_judge
import test_stonecore_judge
import test_tjs_judge
import test_tott_judge
import test_vortex_pinnacle_judge
from leeroy_dojo.realm.gates import Run

KILLED = "the harness killed a member"
STRUCK = Run(record=None, lines=[], no_lines=f"instance 3: {KILLED}")


class EveryJudgeTest(unittest.TestCase):
    def struck(self, judged, *sets):
        """Every gate's verdict once each set's first run was struck, by name; only those that passed before."""
        before, after = judged(*sets), judged(*[[STRUCK, *runs[1:]] for runs in sets])
        passed = [name for name, gate in before.items() if gate.verdict == "pass"]
        self.assertTrue(passed)
        for name in passed:
            if after[name].verdict != "pass":
                self.assertEqual(after[name].verdict, "no data", name)
                self.assertIn(KILLED, after[name].detail, name)
        return {name for name in passed if after[name].verdict == "pass"}

    def test_blackrock_caverns(self):
        t = test_brc_judge
        self.assertEqual(self.struck(t.gates, [t.run() for _ in range(10)], [t.run(level=80) for _ in range(5)]),
                         set())

    def test_throne_of_the_tides(self):
        t = test_tott_judge
        self.assertEqual(self.struck(t.gates, [t.run() for _ in range(10)], [t.run(level=80) for _ in range(5)]),
                         set())

    def test_temple_of_the_jade_serpent(self):
        t = test_tjs_judge
        self.assertEqual(self.struck(t.judged, t.set_a(), t.set_b()), set())

    def test_the_stonecore(self):
        t = test_stonecore_judge
        self.assertEqual(self.struck(t.judged, t.set_a(), t.set_b(), t.clear_83()), set())

    def test_the_vortex_pinnacle(self):
        t = test_vortex_pinnacle_judge
        self.assertEqual(self.struck(t.judged, t.set_a(), t.set_b(), t.clear_83()), set())


if __name__ == "__main__":
    unittest.main()
