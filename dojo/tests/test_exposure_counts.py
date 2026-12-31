"""The counts the observers write so that a bar of the form "== 0" can be shown to have counted (gate rule H). A log
from before them stays readable: only the bars with a floor on one lose their pass, and nothing else changes."""

import unittest

import test_brc_judge
import test_tott_judge
from test_brc_lines_golden import EXPOSURE as BRC
from test_tott_lines_golden import EXPOSURE as TOTT

FLOORS = ((test_brc_judge, BRC, {"C1"}), (test_tott_judge, TOTT, {"C2", "C3"}))


def judged(dungeon, counts):
    """Every bar's verdict and text: ten runs at 82 and five at 80, all with these counts."""
    bars = dungeon.gates(set_82=[dungeon.run(mech=counts) for _ in range(10)],
                         set_80=[dungeon.run(level=80, mech=counts) for _ in range(5)])
    return {name: (bar.verdict, bar.detail) for name, bar in bars.items()}


class ExposureCountsTest(unittest.TestCase):
    def test_a_log_without_them_leaves_only_their_own_bars_without_data(self):
        for dungeon, names, floors in FLOORS:
            whole = judged(dungeon, dict.fromkeys(names, 41))
            for lost in ({name: None} for name in names):
                with self.subTest(dungeon=dungeon.__name__, lost=lost):
                    self.differs(judged(dungeon, dict.fromkeys(names, 41) | lost), whole, floors)
            with self.subTest(dungeon=dungeon.__name__, lost="all"):
                old = judged(dungeon, dict.fromkeys(names))
                self.assertEqual({name for name in floors if old[name][0] != "no data"}, set())
                self.differs(old, whole, floors)

    def differs(self, got, whole, floors):
        self.assertLessEqual({name for name in whole if got[name] != whole[name]}, floors)
        self.assertLessEqual({got[name][0] for name in floors}, {"pass", "no data"})

    def test_the_logs_compared_do_differ(self):
        for dungeon, names, _ in FLOORS:
            old, = [x for x in dungeon.run(mech=dict.fromkeys(names)).lines if "_mech " in x]
            new, = [x for x in dungeon.run(mech=dict.fromkeys(names, 41)).lines if "_mech " in x]
            self.assertEqual(new, old + "".join(f" {name}=41" for name in names))


if __name__ == "__main__":
    unittest.main()
