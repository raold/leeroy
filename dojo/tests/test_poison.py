import copy
import unittest

from leeroy_dojo.realm import poison

LOG = """\
living_poison_minute map=533 instance=7 window_ms=60000 hit_events=0 bot_samples=900 hazard_samples=120
living_poison_minute map=533 instance=7 window_ms=30000 hit_events=0 bot_samples=400 hazard_samples=60
living_poison_minute map=533 instance=8 window_ms=60000 hit_events=9 bot_samples=1 hazard_samples=1
group_rez_blocked reason=hazard dead=1 casters=3
group_rez_blocked reason=hazard dead=1 casters=3
group_rez_blocked reason=combat dead=1 casters=3
"""


def observation(case="cross", token="run"):
    return dict(kind="dojo-poison-observation", format=1, token=token, state="done", case=case, failure="",
                ready=True, cleanup=True, acted=True, elapsed_ms=90000, observe_ms=60000, samples=900, max_gap_ms=120,
                instance=7, poison_hit_events=0, poison_damage=0, exposure_samples=0, slime_seen_samples=300,
                min_slime_yards=9.0, crossed=True, cross_ms=40000, max_spread=14.0, park=[3108.0, -3141.0],
                park_samples=5000, in_park_samples=4950, raised=1, rez_casts_in_lane=0, rez_casts=[], deaths=[], bodies=[])


def counts(text=LOG):
    return poison.log_counts(text, 7)


class LogCountsTest(unittest.TestCase):
    def test_counts_only_the_measured_instance(self):
        found = counts()
        self.assertEqual((found["windows"], found["hit_events"], found["bot_samples"], found["hazard_samples"]),
                         (2, 0, 1300, 180))
        self.assertEqual(found["group_rez_blocked"], {"hazard": 2, "combat": 1})

    def test_hits_are_summed_per_window(self):
        found = poison.log_counts(LOG, 8)
        self.assertEqual((found["windows"], found["hit_events"]), (1, 9))

    def test_a_log_without_lines_counts_nothing(self):
        self.assertEqual(poison.log_counts("", 7)["windows"], 0)


class VerdictTest(unittest.TestCase):
    def judge(self, case="cross", **changes):
        o = observation(case)
        extra = changes.pop("log", None)
        o.update(changes)
        return poison.verdict(o, extra if extra is not None else counts(), token="run", case=case)

    def test_a_clean_crossing_passes(self):
        self.assertTrue(self.judge()["ok"])

    def test_a_hit_in_either_count_fails_the_candidate_not_the_plumbing(self):
        result = self.judge(poison_hit_events=1)
        self.assertFalse(result["ok"])
        self.assertTrue(result["behavior_problems"])
        self.assertFalse(result["plumbing_problems"])
        hit = poison.log_counts(LOG.replace("hit_events=0 bot_samples=900", "hit_events=3 bot_samples=900"), 7)
        self.assertFalse(self.judge(log=hit)["ok"])

    def test_a_death_to_the_poison_fails(self):
        result = self.judge(deaths=[dict(slot=2, killer_entry=16027, at_ms=100, by_living_poison=True)])
        self.assertFalse(result["ok"])
        self.assertEqual(result["measured"]["poison_deaths"], 1)

    def test_a_death_to_something_else_is_reported_not_blamed_on_the_poison(self):
        result = self.judge(deaths=[dict(slot=2, killer_entry=16018, at_ms=100, by_living_poison=False)])
        self.assertTrue(result["ok"])
        self.assertEqual((result["measured"]["member_deaths"], result["measured"]["poison_deaths"]), (1, 0))

    def test_no_slime_or_no_aware_bots_means_nothing_was_measured(self):
        for change in (dict(slime_seen_samples=0), dict(samples=5), dict(max_gap_ms=5000), dict(failure="x"),
                       dict(cleanup=False), dict(token="other")):
            with self.subTest(change=change):
                result = self.judge(**change)
                self.assertFalse(result["ok"])
                self.assertTrue(result["plumbing_problems"])
        other = poison.verdict(observation("rest"), counts(), token="run", case="cross")
        self.assertTrue(other["plumbing_problems"])
        blind = poison.log_counts(LOG.replace("bot_samples=900", "bot_samples=0").replace("bot_samples=400", "bot_samples=0"), 7)
        self.assertTrue(self.judge(log=blind)["plumbing_problems"])
        self.assertTrue(self.judge(log=poison.log_counts("", 7))["plumbing_problems"])

    def test_the_crossing_must_reach_the_far_end(self):
        self.assertFalse(self.judge(crossed=False)["ok"])

    def test_the_rest_party_stays_at_its_park(self):
        self.assertTrue(self.judge("rest")["ok"])
        self.assertFalse(self.judge("rest", in_park_samples=2000)["ok"])
        self.assertFalse(self.judge("rest", park_samples=50, in_park_samples=50)["ok"])

    def test_the_rez_case_needs_a_raised_body_a_hazard_hold_and_no_cast_in_a_lane(self):
        self.assertTrue(self.judge("rez")["ok"])
        self.assertFalse(self.judge("rez", raised=0)["ok"])
        self.assertFalse(self.judge("rez", rez_casts_in_lane=1)["ok"])
        unheld = poison.log_counts(LOG.replace("reason=hazard", "reason=combat"), 7)
        self.assertFalse(self.judge("rez", log=unheld)["ok"])

    def test_malformed_observations_are_plumbing_failures(self):
        o = observation()
        del o["deaths"]
        result = poison.verdict(o, counts(), token="run", case="cross")
        self.assertFalse(result["ok"])
        self.assertTrue(result["plumbing_problems"])
        o = copy.deepcopy(observation())
        o["samples"] = True
        self.assertFalse(poison.verdict(o, counts(), token="run", case="cross")["ok"])


if __name__ == "__main__":
    unittest.main()
