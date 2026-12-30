"""How a gate's group rested between fights, by its run's own record. No server or database runs."""

import unittest

from leeroy_dojo.realm import rest


def record(**fields):
    return {**dict(settings=dict(restManaPct=65, restHealthPct=0, smartRest=False),
                   watchdog=dict(pauseGraceS=60, stallGraceS=60, noProgressS=600, overallS=5400)), **fields}


def rested(**change):
    return record(settings={**record()["settings"], **change})


class RestTest(unittest.TestCase):
    def test_the_registered_values_are_the_gates_own(self):
        """PM 2026-12-25 03:08, for every dungeon. SmartRest stays off, stricter than live."""
        self.assertEqual(rest.GATE, dict(restManaPct=65, restHealthPct=0, smartRest=False, pauseGraceS=60))

    def test_a_run_that_rested_as_registered_has_no_fault(self):
        self.assertEqual(rest.measured(record()), rest.GATE)
        self.assertIsNone(rest.fault(record(), rest.GATE))

    def test_every_other_value_is_a_fault_that_names_it(self):
        for one, words in ((rested(restManaPct=0), "restManaPct 0, not 65"),
                           (rested(restHealthPct=85), "restHealthPct 85, not 0"),
                           (rested(smartRest=True), "smartRest True, not False"),
                           (record(watchdog=dict(pauseGraceS=300)), "pauseGraceS 300, not 60")):
            with self.subTest(words=words):
                self.assertIn(words, rest.fault(one, rest.GATE) or "")

    def test_all_that_differ_are_named_together(self):
        why = rest.fault(rested(restManaPct=0, smartRest=True), rest.GATE) or ""
        self.assertIn("restManaPct 0, not 65", why)
        self.assertIn("smartRest True, not False", why)
        self.assertNotIn("restHealthPct", why)

    def test_a_missing_value_is_a_fault_too(self):
        """An older dungeon-clear writes no `settings`, and a run that never began writes null."""
        older = record()
        older.pop("settings")
        for one in (older, record(settings=None), record(settings=65), record(settings={})):
            with self.subTest(settings=one.get("settings", "no key")):
                why = rest.fault(one, rest.GATE) or ""
                for name in ("restManaPct", "restHealthPct", "smartRest"):
                    self.assertIn(f"{name} not in the record", why)
                self.assertNotIn("pauseGraceS", why)
        self.assertIn("pauseGraceS not in the record", rest.fault(record(watchdog=None), rest.GATE) or "")

    def test_zero_and_off_are_two_values(self):
        self.assertIn("restHealthPct False, not 0", rest.fault(rested(restHealthPct=False), rest.GATE) or "")
        self.assertIn("smartRest 0, not False", rest.fault(rested(smartRest=0), rest.GATE) or "")

    def test_a_run_folder_takes_new_runs_only_under_the_values_it_began_with(self):
        self.assertIsNone(rest.refuse_older(dict(settings=dict(rest.GATE)), rest.GATE))
        self.assertIn("before", rest.refuse_older({}, rest.GATE) or "")
        self.assertIn("restManaPct", rest.refuse_older(dict(settings=dict(rest.GATE, restManaPct=0)), rest.GATE) or "")


if __name__ == "__main__":
    unittest.main()
