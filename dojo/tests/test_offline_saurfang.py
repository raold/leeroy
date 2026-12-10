import copy
import unittest

from leeroy_dojo.realm.offline import TARGETS, reached
from leeroy_dojo.realm.offline_icc import intro_lines, lines_agree


def gate(**changes):
    value = dict(state="ready", control=False, candidate_intro=True, latched_refused=False, setup_ms=0,
                 measured_ms=90000, samples=900, max_gap_ms=120, setup_bosses=[0, 1, 2],
                 setup_boss_deaths=[36612, 36855], setup_completed_mask=0, setup_location="deathbringers_rise",
                 setup_captain_restored=False, captain_ready=True, clicked=True, click_ms=9000, intro_done=True,
                 intro_done_ms=56000, door_opened=True, hold_samples=470, hold_max_displacement=1.5,
                 engaged_during_intro=False, engaged=True, engage_ms=70000, engage_bound_ms=300000,
                 hold_bound_yards=10.0, instance=42, strategies_restored=True)
    value.update(changes)
    return value


def observation():
    return dict(token="run", error="", samples=1000, scripted_wipe=False,
        native=dict(active=True, stage="running", map=631, driver=True, leader=15, elected=15,
                    boss_states=[3, 3, 3, 1] + [0] * 11,
                    event=dict(id="run", instance_id=42, wipes=0, kills=0)),
        bodies=[dict(slot=i, guid=14 + i, alive=True, owned=True, pinned=True, map=631, instance=42,
                     bosses=[3, 3, 3, 1] + [0] * 11) for i in range(1, 11)],
        saurfang_intro=gate())


def control():
    obs = observation()
    obs["native"].update(active=False, cleanup=True, stage=None)
    obs["native"]["event"].update(state="done", reason="dc_door_blocked")
    obs["saurfang_intro"] = gate(control=True, latched_refused=True, clicked=False, click_ms=0, intro_done=False,
                                 intro_done_ms=0, engaged=False, engage_ms=0, hold_samples=0,
                                 hold_max_displacement=0.0, measured_ms=330000)
    return obs


class SaurfangIntroTest(unittest.TestCase):
    def test_targets_are_icc_and_separate(self):
        self.assertEqual(TARGETS["icc-saurfang-intro"][1], 631)
        self.assertEqual(TARGETS["icc-saurfang-intro-control"][1], 631)
        self.assertFalse(reached(observation(), target="icc-saurfang-intro-control", token="run"))
        self.assertFalse(reached(control(), target="icc-saurfang-intro", token="run"))

    def test_click_hold_and_pull_within_the_bound(self):
        self.assertTrue(reached(observation(), target="icc-saurfang-intro", token="run"))
        for key, value in (("state", "arriving"), ("strategies_restored", False), ("captain_ready", False),
                           ("clicked", False), ("intro_done", False), ("engaged", False),
                           ("engaged_during_intro", True), ("candidate_intro", False), ("latched_refused", True),
                           ("setup_completed_mask", 1), ("setup_bosses", [0, 1]), ("setup_boss_deaths", [36612]),
                           ("setup_location", "deathwhisper_room"), ("click_ms", 0), ("intro_done_ms", 9000),
                           ("engage_ms", 300001), ("engage_ms", 50000), ("measured_ms", 60000),
                           ("hold_samples", 5), ("hold_max_displacement", 25.0), ("max_gap_ms", 1500),
                           ("samples", 3), ("engage_bound_ms", 600000), ("instance", 43), ("control", True)):
            bad = observation()
            bad["saurfang_intro"][key] = value
            with self.subTest(key=key, value=value):
                self.assertFalse(reached(bad, target="icc-saurfang-intro", token="run"))
        for key in observation()["saurfang_intro"]:
            if key in ("door_opened", "setup_captain_restored", "hold_bound_yards"):
                continue
            bad = observation()
            del bad["saurfang_intro"][key]
            with self.subTest(missing=key):
                self.assertFalse(reached(bad, target="icc-saurfang-intro", token="run"))

    def test_the_real_encounter_must_be_in_progress_and_nothing_earned_by_setup(self):
        for change in (lambda o: o["bodies"][0].__setitem__("bosses", [3, 3, 3, 0] + [0] * 11),
                       lambda o: o["bodies"][0].__setitem__("bosses", [3, 3, 0, 1] + [0] * 11),
                       lambda o: o["native"]["event"].__setitem__("kills", 2),
                       lambda o: o["native"]["event"].__setitem__("wipes", 1),
                       lambda o: o["native"].__setitem__("stage", "restarting"),
                       lambda o: o.__setitem__("scripted_wipe", True),
                       lambda o: o["bodies"][0].__setitem__("owned", False),
                       lambda o: o["bodies"][0].__setitem__("instance", 43)):
            bad = observation()
            change(bad)
            with self.subTest():
                self.assertFalse(reached(bad, target="icc-saurfang-intro", token="run"))

    def test_control_ends_at_the_door_through_the_ordinary_hold(self):
        self.assertTrue(reached(control(), target="icc-saurfang-intro-control", token="run"))
        without = control()
        without["saurfang_intro"].update(candidate_intro=False, latched_refused=False)
        self.assertTrue(reached(without, target="icc-saurfang-intro-control", token="run"))
        for change in (lambda o: o["saurfang_intro"].__setitem__("latched_refused", False),
                       lambda o: o["saurfang_intro"].__setitem__("clicked", True),
                       lambda o: o["saurfang_intro"].__setitem__("engaged", True),
                       lambda o: o["native"]["event"].__setitem__("reason", "dc_unreachable"),
                       lambda o: o["native"]["event"].__setitem__("reason", "cleared"),
                       lambda o: o["native"].__setitem__("cleanup", False),
                       lambda o: o["native"].__setitem__("active", True),
                       lambda o: o["native"]["event"].__setitem__("wipes", 1)):
            bad = control()
            change(bad)
            with self.subTest():
                self.assertFalse(reached(bad, target="icc-saurfang-intro-control", token="run"))

    def test_dungeon_clear_lines_must_agree(self):
        text = "\n".join(["dc_icc_saurfang_intro instance=42", "dc_icc_saurfang_intro instance=420",
                          "dc_icc_saurfang_intro_refused instance=7 clicks=11", "dc_icc_saurfang_intro_missing instance=42 what=boss"])
        counts = intro_lines(text, 42)
        self.assertEqual(counts["dc_icc_saurfang_intro"], 1)
        self.assertEqual(counts["dc_icc_saurfang_intro_refused"], 0)
        self.assertEqual(counts["dc_icc_saurfang_intro_missing"], 1)
        self.assertTrue(lines_agree(counts, control=False, candidate_intro=True))
        self.assertFalse(lines_agree(counts, control=True, candidate_intro=True))
        self.assertFalse(lines_agree(dict(counts, dc_icc_saurfang_intro=0), control=False, candidate_intro=True))
        self.assertFalse(lines_agree(dict(counts, dc_icc_saurfang_intro_stuck=1), control=False, candidate_intro=True))
        self.assertTrue(lines_agree(dict(counts, dc_icc_saurfang_intro=0), control=True, candidate_intro=True))

    def test_only_this_boots_lines_count(self):
        # The log is appended across worlds, and a fresh world reuses instance id 1.
        text = "\n".join(["2026-12-09 07:17:52 dc_icc_saurfang_intro instance=1",
                          "2026-12-09 07:21:32 [DC:Dojotank] door-blocked: can't open -> auto-pausing",
                          "dc_icc_saurfang_intro instance=1"])
        self.assertEqual(intro_lines(text, 1)["dc_icc_saurfang_intro"], 2)
        later = intro_lines(text, 1, since="2026-12-09 07:18:50")
        self.assertEqual(later["dc_icc_saurfang_intro"], 0)
        self.assertTrue(lines_agree(later, control=True, candidate_intro=True))
        self.assertEqual(intro_lines(text, 1, since="2026-12-09 07:17:00")["dc_icc_saurfang_intro"], 1)


if __name__ == "__main__":
    unittest.main()
