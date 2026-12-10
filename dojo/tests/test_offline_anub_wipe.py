import copy
import time
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from leeroy_dojo.realm.offline import anub_wipe_lines, configure_full_raid_features, reached
from leeroy_dojo.realm.offline_toc import (ANUB_WIPE_MAX_REFUSALS, anub_engaged, surface_agrees, surface_lines,
                                           track_latch, wipe_refused)

TARGET = "toc-full-anub-wipe"


def terminal(**changes):
    sample = dict(token="run", error="", samples=100, scripted_wipe=True, wipe_boss=4, wipe_killed=10,
                  toc_twins=dict(enabled=True, active_samples=50, essence_seen=[True] * 10),
                  native=dict(active=False, cleanup=True, map=649, boss_states=[3] * 5,
                              event=dict(id="run", instance_id=7, state="done", reason="cleared", kills=5, wipes=1)))
    sample.update(changes)
    return sample


def running(states, *, wiped=False, latch=None):
    return dict(scripted_wipe=wiped, native=dict(stage="running"),
                bodies=[dict(slot=i, bosses=states, toc_surface_latch=latch if i == 1 else
                             dict(instance=0, boss=0, spent=0)) for i in range(1, 11)])


LOG = """2026-12-10 11:59:59 dc_toc_anub_trigger instance=7
2026-12-10 12:00:00 [DC:Tank] run-instance transition: last=0 now=7
2026-12-10 12:01:00 dc_toc_anub_trigger instance=7
2026-12-10 12:01:15 dc_toc_anub_surface_pull instance=7 after_ms=15193 members=10
2026-12-10 12:01:15 dc_toc_anub_surface_pull instance=17 after_ms=1 members=10
2026-12-10 12:01:25 dc_toc_anub_trigger instance=70
2026-12-10 12:02:10 dc_toc_recovery instance=7 present=1
2026-12-10 12:04:00 [DC:Tank] raid muster: staging at Anub'arak — topping the raid off to full before the pull
2026-12-10 12:05:00 [DC:Tank] raid muster: muster budget spent; buffs cancelled, going with what we have for Anub'arak — releasing the pull
"""
SINCE, WIPED = "2026-12-10 12:00:00", "2026-12-10 12:01:25"
LATCH = dict(supported=True, before_wipe_samples=900, before_wipe_held=15, before_wipe_spent=600,
             after_wipe_samples=400, after_wipe_held=0, after_wipe_spent=400)


class AnubWipeGateTest(unittest.TestCase):
    def test_terminal_requires_the_forced_anub_wipe_then_the_ordinary_clear(self):
        self.assertTrue(reached(terminal(), target=TARGET, token="run"))
        self.assertFalse(reached(terminal(), target="toc-full", token="run"))
        # A natural wipe still passes the plain full clear; only the stimulus is reserved to this target.
        self.assertTrue(reached(terminal(scripted_wipe=False, wipe_boss=0), target="toc-full", token="run"))
        for key, value in (("scripted_wipe", False), ("scripted_wipe", None), ("wipe_boss", 3), ("wipe_boss", 0),
                           # A stimulus that killed nobody (all already dead) is a natural wipe booked as forced.
                           ("wipe_killed", 0), ("wipe_killed", None), ("wipe_killed", True)):
            with self.subTest(key=key, value=value):
                self.assertFalse(reached(terminal(**{key: value}), target=TARGET, token="run"))
        for key, value in (("wipes", 0), ("wipes", True), ("wipes", None), ("reason", "boss_wipe_cap"),
                           ("kills", 4), ("state", "failed")):
            sample = copy.deepcopy(terminal())
            sample["native"]["event"][key] = value
            with self.subTest(event=key, value=value):
                self.assertFalse(reached(sample, target=TARGET, token="run"))
        sample = copy.deepcopy(terminal())
        sample["native"]["boss_states"][4] = 5
        self.assertFalse(reached(sample, target=TARGET, token="run"))
        sample = copy.deepcopy(terminal())
        sample["toc_twins"]["essence_seen"][2] = False
        self.assertFalse(reached(sample, target=TARGET, token="run"))

    def test_stimulus_waits_for_his_real_encounter_and_fires_once(self):
        self.assertTrue(anub_engaged(running([3, 3, 3, 3, 1])))
        for states, wiped in (([3, 3, 3, 3, 0], False), ([3, 3, 3, 3, 2], False), ([3, 3, 3, 1, 0], False),
                              ([3, 3, 3, 3, 1], True), ([3, 3, 3, 1], False), (None, False)):
            with self.subTest(states=states, wiped=wiped):
                self.assertFalse(anub_engaged(running(states, wiped=wiped)))
        sample = running([3, 3, 3, 3, 1])
        sample["native"]["stage"] = "restarting"
        self.assertFalse(anub_engaged(sample))

    def test_refusals_are_counted_by_code_and_bounded(self):
        refusals = {}
        self.assertEqual(wipe_refused(refusals, "dojo offline: wipe_actor_not_ready\n"),
                         ("wipe_actor_not_ready", True, False))
        self.assertEqual(wipe_refused(refusals, "dojo offline: wipe_actor_not_ready"), ("wipe_actor_not_ready", False, False))
        self.assertEqual(wipe_refused(refusals, ""), ("no_reply", True, False))
        for _ in range(ANUB_WIPE_MAX_REFUSALS - 4):
            self.assertFalse(wipe_refused(refusals, "dojo offline: wipe_boss_not_engaged")[2])
        self.assertEqual(wipe_refused(refusals, "dojo offline: wipe_boss_not_engaged"), ("wipe_boss_not_engaged", False, True))
        self.assertEqual(sum(refusals.values()), ANUB_WIPE_MAX_REFUSALS)
        self.assertEqual(set(refusals), {"wipe_actor_not_ready", "no_reply", "wipe_boss_not_engaged"})

    def test_latch_trace_splits_at_the_wipe(self):
        trace = {}
        track_latch(trace, running([3] * 4 + [0], latch=dict(instance=7, boss=99, spent=0)))
        track_latch(trace, running([3] * 4 + [1], latch=dict(instance=0, boss=0, spent=7)))
        track_latch(trace, running([3] * 4 + [2], wiped=True, latch=dict(instance=0, boss=0, spent=7)))
        self.assertEqual(trace, dict(supported=True, before_wipe_samples=2, before_wipe_held=1, before_wipe_spent=1,
                                     after_wipe_samples=1, after_wipe_held=0, after_wipe_spent=1))
        track_latch(trace, running([3] * 4 + [0], wiped=True, latch=dict(instance=7, boss=100, spent=7)))
        self.assertEqual(trace["after_wipe_held"], 1)
        older = {}
        sample = running([3] * 4 + [0])
        for body in sample["bodies"]:
            body["toc_surface_latch"] = None
        track_latch(older, sample)
        self.assertNotIn("supported", older)

    def test_lines_count_this_boot_and_instance_split_at_the_wipe(self):
        counts = surface_lines(LOG, 7, SINCE, WIPED)
        self.assertEqual(counts, {"dc_toc_anub_trigger_before": 1, "dc_toc_anub_surface_pull_before": 1,
                                  "dc_toc_recovery_after": 1, "muster_after": 1})
        self.assertTrue(surface_agrees(counts, LATCH))

    def test_the_muster_counts_only_for_a_run_owner_in_the_measured_instance(self):
        other = ("2026-12-10 12:00:05 [DC:Other] run-instance transition: last=0 now=8\n"
                 "2026-12-10 12:04:30 [DC:Other] raid muster: staging at Anub'arak — topping the raid off\n"
                 "2026-12-10 12:04:40 [DC:Stray] raid muster: staging at Anub'arak — topping the raid off\n")
        self.assertEqual(surface_lines(LOG + other, 7, SINCE, WIPED)["muster_after"], 1)
        self.assertEqual(surface_lines(LOG + other, 8, SINCE, WIPED).get("muster_after"), 1)
        # The owner moved on to another instance before the muster: it is not this instance's.
        moved = LOG.replace(
            "2026-12-10 12:02:10 dc_toc_recovery instance=7 present=1\n",
            "2026-12-10 12:02:10 dc_toc_recovery instance=7 present=1\n"
            "2026-12-10 12:03:00 [DC:Tank] run-instance transition: last=7 now=9\n")
        self.assertNotIn("muster_after", surface_lines(moved, 7, SINCE, WIPED))
        # A transition from before this boot does not place the owner.
        stale = LOG.replace("2026-12-10 12:00:00 [DC:Tank] run-instance", "2026-12-10 11:00:00 [DC:Tank] run-instance")
        self.assertNotIn("muster_after", surface_lines(stale, 7, SINCE, WIPED))

    def test_a_stale_latch_misfire_or_missing_ordinary_path_fails(self):
        cases = {
            "second_trigger": "2026-12-10 12:03:00 dc_toc_anub_trigger instance=7",
            "second_pull": "2026-12-10 12:03:30 dc_toc_anub_surface_pull instance=7 after_ms=3 members=10",
            "gave_up_after": "2026-12-10 12:03:30 dc_toc_anub_surface_gave_up instance=7 reason=immune outside=0",
            "gave_up_before": "2026-12-10 12:01:10 dc_toc_anub_surface_gave_up instance=7 reason=raid outside=1",
        }
        for name, line in cases.items():
            with self.subTest(name=name):
                self.assertFalse(surface_agrees(surface_lines(LOG + line + "\n", 7, SINCE, WIPED), LATCH))
        no_muster = "\n".join(line for line in LOG.splitlines() if "staging at" not in line)
        self.assertFalse(surface_agrees(surface_lines(no_muster, 7, SINCE, WIPED), LATCH))
        no_pull = "\n".join(line for line in LOG.splitlines() if "surface_pull instance=7 " not in line)
        self.assertFalse(surface_agrees(surface_lines(no_pull, 7, SINCE, WIPED), LATCH))
        good = surface_lines(LOG, 7, SINCE, WIPED)
        # The latch must have been seen held before the wipe, so the field is wired to the run the log describes.
        for key, value in (("supported", None), ("before_wipe_held", 0), ("before_wipe_held", None),
                           ("after_wipe_samples", 0), ("after_wipe_held", 1)):
            with self.subTest(latch=key, value=value):
                self.assertFalse(surface_agrees(good, LATCH | {key: value} if value is not None
                                                else {k: v for k, v in LATCH.items() if k != key}))

    def test_anub_wipe_lines_reads_this_runs_log_for_its_instance(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            # The gate stamps epochs in local time, as the native log does.
            stamp = lambda text: time.mktime(time.strptime(text, "%Y-%m-%d %H:%M:%S"))
            (out / "DungeonClear.log").write_text(LOG, encoding="utf-8")
            report = dict(terminal=terminal(), anub_wipe_at=stamp(WIPED) + 0.6, surface_latch=dict(LATCH))
            self.assertTrue(anub_wipe_lines(report, out, stamp(SINCE)))
            self.assertEqual(report["surface_lines"]["muster_after"], 1)
            # The milestone, when reached, names the instance; a missing or bad one, file, start or wipe time is False.
            self.assertTrue(anub_wipe_lines(dict(report, milestone=terminal()), out, stamp(SINCE)))
            for name, changed, started in (
                    ("no wipe", dict(report, anub_wipe_at=None), stamp(SINCE)),
                    ("no start", dict(report), None),
                    ("bad instance", dict(report, terminal=dict(native=dict(event=dict(instance_id=0)))), stamp(SINCE)),
                    ("other instance", dict(report, terminal=dict(native=dict(event=dict(instance_id=17)))), stamp(SINCE)),
                    ("held latch unseen", dict(report, surface_latch=dict(LATCH, before_wipe_held=0)), stamp(SINCE))):
                with self.subTest(name=name):
                    self.assertFalse(anub_wipe_lines(changed, out, started))
            missing = dict(report)
            (out / "DungeonClear.log").unlink()
            self.assertFalse(anub_wipe_lines(missing, out, stamp(SINCE)))
            self.assertIsNone(missing["surface_lines"])

    def test_forced_wipe_target_pins_the_full_toc_features(self):
        with tempfile.TemporaryDirectory() as folder:
            layout = SimpleNamespace(configs=Path(folder))
            path = layout.configs / "modules/playerbots.conf"
            path.parent.mkdir()
            path.write_text("Playerbots.TwinValkyrInteractions = 0\nPlayerbots.TocWormSupport = 0\n")
            self.assertEqual(configure_full_raid_features(layout, TARGET),
                             {"Playerbots.TwinValkyrInteractions": "1", "Playerbots.TocWormSupport": "1"})


if __name__ == "__main__":
    unittest.main()
