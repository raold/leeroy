import copy
import json
import tempfile
import unittest
from pathlib import Path

from leeroy_dojo.realm.offline import TARGETS, reached
from leeroy_dojo.realm.offline_hall import (DEADLINE_MS, ENGAGE_WINDOW_MS, FALLBACK_ENGAGE_MS, HALL, RED_RUNS,
                                            SETUP_BOSSES, SETUP_MASK, judge, overdue, summary, timing, verdict)


def gate(**changes):
    value = dict(state="ready", instance=123, measured_ms=95000, setup_bosses=list(SETUP_BOSSES),
                 setup_completed_mask=SETUP_MASK, setup_location="poison_cross_start", patchwerk_dead=True,
                 corridor_cleared=14, strategies_restored=True, hits=0, setup_hits=0, hit_slots=[0] * 10, deaths=0,
                 hall_deaths=0, inside_samples=120, aware_samples=120, engaged=True, engage_ms=95000,
                 teardown_checked=True, teardown_avoid_aoe=0)
    value.update(changes)
    return value


def observation(**changes):
    states = [3 if i in SETUP_BOSSES else 0 for i in range(15)]
    states[1] = 1
    return dict(token="run", error="", samples=100, scripted_wipe=False,
                native=dict(active=True, cleanup=False, stage="running", map=533, boss_states=states,
                            event=dict(id="run", instance_id=123, wipes=0, kills=0, state="running", reason="")),
                bodies=[dict(slot=1, map=533, instance=123, alive=True, owned=True, pinned=True, bosses=states)],
                naxx_hall=gate(**changes))


def minute(instance, hits, bots=40):
    return (f"living_poison_minute map=533 instance={instance} window_ms=60000 hit_events={hits} "
            f"bot_samples={bots} hazard_samples=12")


class ReachedTest(unittest.TestCase):
    def test_the_target_is_a_naxx_offline_scenario(self):
        self.assertEqual(TARGETS[HALL], (HALL, 533, None))

    def test_grobbulus_engaged_after_a_sound_setup_is_reached(self):
        self.assertTrue(reached(observation(), target=HALL, token="run"))

    def test_a_broken_setup_or_no_engagement_is_never_reached(self):
        changes = [("state", "arriving"), ("setup_bosses", [3, 4, 5, 6, 7, 8, 10]), ("setup_completed_mask", 0x7F),
                   ("setup_location", "razuvious_room"), ("patchwerk_dead", False), ("strategies_restored", False),
                   ("engaged", False), ("engage_ms", 0), ("engage_ms", DEADLINE_MS + 1), ("engage_ms", True),
                   ("measured_ms", 0), ("instance", 0)]
        for key, value in changes:
            with self.subTest(key=key, value=value):
                self.assertFalse(reached(observation(**{key: value}), target=HALL, token="run"))

    def test_only_the_real_instance_state_counts(self):
        for section, key, value in (("event", "wipes", 1), ("event", "kills", 1), ("native", "stage", "restarting"),
                                    ("native", "active", False), ("body", "alive", False), ("body", "owned", False),
                                    ("body", "instance", 456)):
            obs = observation()
            part = {"event": obs["native"]["event"], "native": obs["native"], "body": obs["bodies"][0]}[section]
            part[key] = value
            with self.subTest(section=section, key=key):
                self.assertFalse(reached(obs, target=HALL, token="run"))
        for index in (0, 1, 3, 11):
            obs = copy.deepcopy(observation())
            obs["bodies"][0]["bosses"][index] = 0 if index != 1 else 3
            with self.subTest(boss=index):
                self.assertFalse(reached(obs, target=HALL, token="run"))


class OverdueTest(unittest.TestCase):
    def test_a_wipe_or_no_engagement_by_the_deadline_stops_the_run(self):
        self.assertFalse(overdue(observation(engaged=False, measured_ms=DEADLINE_MS)))
        self.assertTrue(overdue(observation(engaged=False, measured_ms=DEADLINE_MS + 1)))
        obs = observation(engaged=False)
        obs["native"]["event"]["wipes"] = 1
        self.assertTrue(overdue(obs))
        self.assertFalse(overdue(observation(state="arriving", measured_ms=DEADLINE_MS + 1, engaged=False)))


RED = dict(kind="red", reference_ms=50000, limit_ms=50000 + ENGAGE_WINDOW_MS, red_runs=1)
FALLBACK = dict(kind="fallback", reference_ms=None, limit_ms=FALLBACK_ENGAGE_MS, red_runs=RED_RUNS)


class BaselineVerdictTest(unittest.TestCase):
    def test_a_hit_or_a_hall_death_is_the_red_receipt(self):
        for changes, log in (({"hits": 3}, ""), ({"hall_deaths": 1}, ""), ({}, minute(123, 2))):
            with self.subTest(changes=changes, log=log):
                result = verdict(gate(**changes), log, baseline=True, timing=None, cleanup=True)
                self.assertTrue(result["red"])
                self.assertTrue(result["ok"], result["problems"])

    def test_red_is_proven_engaged_or_not(self):
        # Unaware members can die in the hall before the raid ever reaches Grobbulus: still a red receipt.
        result = verdict(gate(hall_deaths=4, deaths=10, engaged=False, engage_ms=0), "", baseline=True, timing=None,
                         cleanup=True)
        self.assertTrue(result["ok"], result["problems"])
        self.assertFalse(result["engaged"])

    def test_a_green_baseline_is_no_receipt(self):
        result = verdict(gate(), minute(999, 5), baseline=True, timing=None, cleanup=True)
        self.assertFalse(result["red"])
        self.assertIn("baseline_green", result["problems"])
        self.assertFalse(result["ok"])

    def test_a_baseline_must_have_walked_the_hall_and_cleaned_up(self):
        for changes, cleanup, problem in (({"inside_samples": 0, "aware_samples": 0, "hits": 3}, True, "never_in_hall"),
                                          ({"hits": 3}, False, "cleanup"),
                                          ({"hits": 3, "state": "arriving"}, True, "setup")):
            with self.subTest(problem=problem):
                result = verdict(gate(**changes), "", baseline=True, timing=None, cleanup=cleanup)
                self.assertIn(problem, result["problems"])
                self.assertFalse(result["ok"])

    def test_the_baseline_need_not_be_aware(self):
        result = verdict(gate(hits=2, aware_samples=0), "", baseline=True, timing=None, cleanup=True)
        self.assertTrue(result["ok"], result["problems"])
        self.assertFalse(result["aware"])


class CandidateVerdictTest(unittest.TestCase):
    def test_a_clean_crossing_within_the_reference_passes(self):
        result = verdict(gate(), minute(123, 0), baseline=False, timing=RED, cleanup=True)
        self.assertTrue(result["ok"], result["problems"])
        self.assertEqual((result["timing"], result["engage_limit_ms"]), ("red", 50000 + ENGAGE_WINDOW_MS))
        self.assertTrue(verdict(gate(engage_ms=95000), "", baseline=False, timing=RED, cleanup=True)["ok"])

    def test_without_an_engaged_red_run_the_bound_is_600_s_from_ready(self):
        result = verdict(gate(engage_ms=FALLBACK_ENGAGE_MS), "", baseline=False, timing=FALLBACK, cleanup=True)
        self.assertTrue(result["ok"], result["problems"])
        self.assertEqual((result["timing"], result["engage_limit_ms"], result["reference_ms"]),
                         ("fallback", 600000, None))
        late = verdict(gate(engage_ms=FALLBACK_ENGAGE_MS + 1), "", baseline=False, timing=FALLBACK, cleanup=True)
        self.assertEqual(late["problems"], ["engage_late"])
        # The rest of the bar is unchanged under the fallback.
        self.assertIn("hits", verdict(gate(hits=1), "", baseline=False, timing=FALLBACK, cleanup=True)["problems"])

    def test_every_bar_fails_the_candidate(self):
        cases = [({"hits": 1}, "", True, RED, "hits"),
                 ({}, minute(123, 1), True, RED, "hits"),
                 ({"hall_deaths": 1}, "", True, RED, "hall_deaths"),
                 ({"aware_samples": 119}, "", True, RED, "aware"),
                 ({"inside_samples": 0, "aware_samples": 0}, "", True, RED, "never_in_hall"),
                 ({"engage_ms": 95001}, "", True, RED, "engage_late"),
                 ({"engaged": False, "engage_ms": 0}, "", True, RED, "not_engaged"),
                 ({}, "", True, None, "no_timing"),
                 ({"teardown_avoid_aoe": 1}, "", True, RED, "avoid_aoe_after_teardown"),
                 ({"teardown_checked": False}, "", True, RED, "avoid_aoe_after_teardown"),
                 ({}, "", False, RED, "cleanup"),
                 ({"strategies_restored": False}, "", True, RED, "setup")]
        for changes, log, cleanup, timing_, problem in cases:
            with self.subTest(problem=problem, changes=changes):
                result = verdict(gate(**changes), log, baseline=False, timing=timing_, cleanup=cleanup)
                self.assertIn(problem, result["problems"])
                self.assertFalse(result["ok"])

    def test_the_log_counts_only_the_measured_instance(self):
        result = verdict(gate(), minute(124, 7) + "\n" + minute(123, 0), baseline=False, timing=RED, cleanup=True)
        self.assertEqual((result["log_hits"], result["hits"]), (0, 0))
        self.assertTrue(result["ok"], result["problems"])

    def test_world_thread_time_is_reported_not_judged(self):
        log = "humanizer_minute members=10 world_us=1500\nhumanizer_minute members=10 world_us=2500"
        result = verdict(gate(), log, baseline=False, timing=RED, cleanup=True)
        self.assertEqual((result["humanizer_windows"], result["world_us"]), (2, 4000))
        self.assertTrue(result["ok"])


def red_report(folder, name, *, token=None, ok=True, target=HALL, **hall):
    value = dict(baseline=True, red=True, ok=True, engaged=False, engage_ms=0)
    value.update(hall)
    path = Path(folder) / f"{name}.json"
    path.write_text(json.dumps(dict(target=target, token=token or name, ok=ok, naxx_hall=value)), encoding="utf-8")
    return path


class TimingTest(unittest.TestCase):
    def test_the_reference_is_the_earliest_engagement_among_the_engaged_red_runs(self):
        with tempfile.TemporaryDirectory() as folder:
            runs = [red_report(folder, "a", engaged=True, engage_ms=70000),
                    red_report(folder, "b", engaged=True, engage_ms=61000), red_report(folder, "c")]
            found, why = timing(runs)
            self.assertIsNone(why)
            self.assertEqual(found, dict(kind="red", reference_ms=61000, limit_ms=61000 + ENGAGE_WINDOW_MS, red_runs=3))
            found, why = timing(runs[:1])
            self.assertEqual((found["kind"], found["reference_ms"], found["red_runs"]), ("red", 70000, 1))

    def test_three_valid_red_runs_none_engaged_fall_back_to_600_s(self):
        with tempfile.TemporaryDirectory() as folder:
            runs = [red_report(folder, name) for name in "abc"]
            found, why = timing(runs)
            self.assertIsNone(why)
            self.assertEqual(found, dict(kind="fallback", reference_ms=None, limit_ms=600000, red_runs=3))

    def test_fewer_than_three_red_runs_without_an_engagement_mean_running_red_again(self):
        with tempfile.TemporaryDirectory() as folder:
            found, why = timing([red_report(folder, "a"), red_report(folder, "b")])
            self.assertIsNone(found)
            self.assertIn("run red again", why)
            # One run named three times is one run.
            same = red_report(folder, "c")
            found, why = timing([same, same, red_report(folder, "d", token="c")])
            self.assertIsNone(found)
            self.assertIn("1 valid red run", why)

    def test_no_valid_red_run_means_reworking_the_case(self):
        with tempfile.TemporaryDirectory() as folder:
            runs = [red_report(folder, "green", red=False, ok=False, engaged=True, engage_ms=50000),
                    red_report(folder, "failed", ok=False, engaged=True, engage_ms=50000),
                    red_report(folder, "candidate", baseline=False, engaged=True, engage_ms=50000)]
            found, why = timing(runs)
            self.assertIsNone(found)
            self.assertIn("rework the case", why)
            found, why = timing([red_report(folder, "other", target="toc-beasts", engaged=True, engage_ms=50000),
                                 Path(folder) / "missing.json"])
            self.assertIsNone(found)
            self.assertIn("rework the case", why)

    def test_at_most_three_red_runs_and_at_least_one(self):
        with tempfile.TemporaryDirectory() as folder:
            runs = [red_report(folder, name, engaged=True, engage_ms=60000) for name in "abcd"]
            self.assertEqual(timing(runs), (None, f"at most {RED_RUNS} red runs"))
            self.assertEqual(timing([]), (None, "no red run given"))


class NativeAgreementTest(unittest.TestCase):
    def test_the_fixture_prepares_and_reports_what_the_judge_reads(self):
        root = Path(__file__).resolve().parents[2] / "modules/mod-dojo/src/Runtime"
        hall = (root / "DojoNaxxHall.h").read_text(encoding="utf-8")
        poison = (root / "DojoPoison.cpp").read_text(encoding="utf-8")
        offline = (root / "DojoOffline.cpp").read_text(encoding="utf-8")
        self.assertIn("Prepared{" + ", ".join(map(str, SETUP_BOSSES)) + "}", hall)
        self.assertIn(f"PreparedMask = {SETUP_MASK:#x};", hall)
        self.assertIn("GrobbulusSlot = 1;", hall)
        # The raid starts where poison-acceptance's cross case does.
        self.assertIn("SetupX = 3141.f, SetupY = -3121.f, SetupZ = 293.4f;", hall)
        self.assertIn("CrossX = 3141.f, CrossY = -3121.f, CrossZ = 293.4f;", poison)
        for field in ("state", "instance", "measured_ms", "setup_bosses", "setup_completed_mask", "setup_location",
                      "patchwerk_dead", "strategies_restored", "hits", "setup_hits", "hit_slots", "deaths",
                      "hall_deaths", "inside_samples", "aware_samples", "engaged", "engage_ms", "teardown_checked",
                      "teardown_avoid_aoe"):
            with self.subTest(field=field):
                self.assertIn('{"' + field + '", ', hall)
        self.assertIn('{"setup_location", "poison_cross_start"}', hall)
        self.assertIn('scenario == "naxx-poison-hall"', offline)
        self.assertIn('{"naxx_hall", naxxHall.Snapshot()}', offline)


class RunArgumentsTest(unittest.TestCase):
    def test_refused_before_the_realm_is_touched(self):
        from leeroy_dojo.realm.layout import LayoutError
        from leeroy_dojo.realm.offline import run
        with tempfile.TemporaryDirectory() as folder:
            red = Path(folder) / "report.json"
            red.write_text(json.dumps(dict(target=HALL, token="r", ok=True, naxx_hall=dict(
                baseline=True, red=True, ok=True, engaged=False, engage_ms=0))), encoding="utf-8")
            green = Path(folder) / "green.json"
            green.write_text(json.dumps(dict(target=HALL, token="g", ok=False, naxx_hall=dict(
                baseline=True, red=False, ok=False, engaged=True, engage_ms=61000))), encoding="utf-8")
            for kwargs in (dict(target="toc-beasts", baseline=True), dict(target="toc-beasts", reference=[red]),
                           dict(target=HALL), dict(target=HALL, reference=[]), dict(target=HALL, reference=[green]),
                           dict(target=HALL, reference=[red, green]), dict(target=HALL, reference=[red] * 4),
                           dict(target=HALL, baseline=True, reference=[red])):
                with self.subTest(**{k: str(v) for k, v in kwargs.items()}):
                    with self.assertRaises(LayoutError):
                        run(None, **kwargs)


class JudgeTest(unittest.TestCase):
    def test_the_terminal_observation_and_the_runs_log_are_judged(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            (out / "Server.log").write_text(minute(123, 4), encoding="utf-8")
            report = dict(target=HALL, cleanup=True, terminal=dict(naxx_hall=gate(hits=1)))
            self.assertTrue(judge(report, out, baseline=True, timing=None))
            self.assertEqual((report["naxx_hall"]["native_hits"], report["naxx_hall"]["log_hits"]), (1, 4))
            self.assertEqual(summary(report), "naxx hall: red receipt (hits 4, hall deaths 0)")
            report = dict(target=HALL, cleanup=True, milestone=dict(naxx_hall=gate()))
            self.assertFalse(judge(report, out, baseline=False, timing=RED))
            self.assertIn("hits", report["naxx_hall"]["problems"])
            self.assertTrue(summary(report).startswith("naxx hall: NOT passed (hits"))

    def test_no_observation_is_no_verdict(self):
        with tempfile.TemporaryDirectory() as folder:
            report = dict(target=HALL, cleanup=True)
            self.assertFalse(judge(report, Path(folder), baseline=True, timing=None))
            self.assertEqual(report["naxx_hall"]["problems"], ["no_observation"])
            self.assertIsNone(summary(dict(target="toc-beasts")))


if __name__ == "__main__":
    unittest.main()
