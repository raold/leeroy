"""The counts the observers write so that a bar of the form "== 0" can be shown to have counted (gate rule H). Until a
judge has a floor on one, it judges a log with it and a log without it the same, so older sets stay readable."""

import unittest

import test_brc_judge
import test_tott_judge
from test_brc_lines_golden import EXPOSURE as BRC
from test_tott_lines_golden import EXPOSURE as TOTT


def judged(dungeon, counts, count=10):
    """Every bar's verdict and text: ten runs at 82 and five at 80, `count` of the ten and all five with the counts."""
    bars = dungeon.gates(set_82=dungeon.mixed({"mech": counts}, count),
                         set_80=[dungeon.run(level=80, mech=counts if count else None) for _ in range(5)])
    return {name: (bar.verdict, bar.detail) for name, bar in bars.items()}


class ExposureCountsTest(unittest.TestCase):
    def test_a_judge_reads_a_log_with_and_without_them_alike(self):
        for dungeon, names in ((test_brc_judge, BRC), (test_tott_judge, TOTT)):
            without = judged(dungeon, {}, 0)
            self.assertNotIn("fail", {verdict for verdict, _ in without.values()})
            for value in (0, 41):
                for count in (1, 10):
                    with self.subTest(dungeon=dungeon.__name__, value=value, runs=count):
                        self.assertEqual(judged(dungeon, dict.fromkeys(names, value), count), without)

    def test_the_logs_compared_do_differ(self):
        for dungeon, names in ((test_brc_judge, BRC), (test_tott_judge, TOTT)):
            old, = [x for x in dungeon.run().lines if "_mech " in x]
            new, = [x for x in dungeon.run(mech=dict.fromkeys(names, 41)).lines if "_mech " in x]
            self.assertEqual(new, old + "".join(f" {name}=41" for name in names))


if __name__ == "__main__":
    unittest.main()
