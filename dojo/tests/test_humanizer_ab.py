import copy
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from leeroy_dojo.realm import humanizer, offline, poison, presence
from leeroy_dojo.realm.layout import LayoutError

FIELDS = dict(on=0, space=1, delay=1, facing=1, members=9, samples=500, within1=120, exact=40, moving=200,
              standing=300, defined=480, starts=40, herd_milli=6000, facing_turns=6, nudges=0, in_hazard=10,
              urgent_delays=0, urgent_skipped=0, urgent_ms=0, cast_interrupts=0, follow_delays=0, follow_ms=0,
              spaced=0, rotated=0, crowded=0, world_us=600, window_ms=60000, urgent_absorbed=0)


def minute(**changes):
    fields = dict(FIELDS, **changes)
    return "mod-leeroy: humanizer_minute " + " ".join(f"{k}={v}" for k, v in fields.items())


def pmon(us_per_update=200.0, count=1000, enabled=True):
    rows = [dict(name="PlayerbotAI::UpdateAIInternal I", totalTime=int(us_per_update * count * 0.75), count=int(count * 0.75)),
            dict(name="PlayerbotAI::UpdateAIInternal 0", totalTime=int(us_per_update * count * 0.25), count=int(count * 0.25)),
            dict(name="PlayerbotAIBase::FullTick", totalTime=999999, count=10)]
    return dict(enabled=enabled, timeUnit="microseconds", generatedAt=10, fullTickCount=10,
                metrics=[dict(type="Total", rows=rows),
                         dict(type="Action", totalTime=5, rows=[dict(name="PlayerbotAI::UpdateAIInternal x", totalTime=5, count=1)])])


def slime_row(at, *, stage="running", live=True, hits=0, late=0, unknown=0, gap=120, alive=None, wipes=0, casts=20):
    alive = alive or {}
    pools = [dict(guid=5, casts=casts, age_ms=25000, last_ms=500 if live else 3000, minimum_radius=3.0,
                  maximum_radius=9.0)] if casts else []
    return dict(observed_at=at, native=dict(active=stage != "done", stage=stage, event=dict(wipes=wipes)),
                bodies=[dict(slot=i, alive=alive.get(i, True), x=0.0, y=0.0) for i in range(1, 11)],
                slime=dict(pools=pools, max_gap_ms=gap, inside_samples=3, escapes=2, outside_ms=4000, hits=hits,
                           late_hits=late, unknown_hits=unknown, mechanics_enabled=True))


def record(side, pair, *, hits=0, minutes=10.0, deaths=0, pmon_us=200.0, pmon_updates=1000, lines=None,
           case="poison-cross", plumbing=None, source="a", checkpoint="c", outcome=()):
    if lines is None:
        on = 1 if side == "treatment" else 0
        lines = [minute(on=on)] if case == "poison-cross" or side == "treatment" else []
    summary = humanizer.minute_summary("\n".join(lines))
    return dict(pair=pair, side=side, out=f"{side}{pair}", child_ok=True, stopped=True, error=None,
                checkpoint=checkpoint, source=dict(revisions=dict(source=source), worldserver_sha256="w"),
                plumbing=list(plumbing or []), humanizer=summary, pmon_us=pmon_us, pmon_updates=pmon_updates,
                world_us=summary["totals"]["world_us"], hits=hits, member_minutes=minutes, deaths=deaths,
                outcome=list(outcome))


def crossing(**changes):
    """A clean Living Poison crossing as the native fixture reports it: the leader at 40 s, everyone within 45 s."""
    members = [dict(slot=i, crossed=True, crossed_ms=40000 + 500 * i, dead_at_end=False) for i in range(9)]
    return dict(dict(poison_hit_events=0, observe_ms=60000, members=members, deaths=[], crossed=True, cross_ms=40000),
                **changes)


def runs(case="poison-cross", pairs=3, control=None, treatment=None):
    out = []
    for pair in range(1, pairs + 1):
        for side in humanizer.order(pair):
            out.append(record(side, pair, case=case, **((treatment if side == "treatment" else control) or {})))
    return out


class OrderTest(unittest.TestCase):
    def test_pairs_alternate_which_side_runs_first(self):
        schedule = [side for pair in range(1, 4) for side in humanizer.order(pair)]
        self.assertEqual(schedule, ["control", "treatment", "treatment", "control", "control", "treatment"])

    def test_the_sides_differ_only_in_the_master_switch_and_both_measure(self):
        c, t = humanizer.SIDES["control"], humanizer.SIDES["treatment"]
        self.assertEqual(set(c), set(humanizer.KEYS))
        self.assertEqual({k for k in c if c[k] != t[k]}, {"Leeroy.Humanizer.Enable"})
        self.assertEqual((c["Leeroy.Humanizer.Enable"], t["Leeroy.Humanizer.Enable"]), ("0", "1"))
        self.assertEqual(c["Leeroy.Humanizer.Measure"], "1")

    def test_the_keys_are_the_candidate_conf_dist_keys(self):
        dist = Path(__file__).resolve().parents[2] / "modules/mod-leeroy/conf/mod_leeroy.conf.dist"
        text = dist.read_text(encoding="utf-8")
        for key in humanizer.keys_for("profiles"):
            self.assertIn(f"\n{key} = {'0' if key == humanizer.SALT_KEY else '1'}", text)


class MinuteSummaryTest(unittest.TestCase):
    def test_lines_are_summed_whatever_the_prefix_and_field_order(self):
        reordered = "humanizer_minute " + " ".join(f"{k}={v}" for k, v in reversed(list(FIELDS.items())))
        found = humanizer.minute_summary("\n".join([minute(), "noise line", reordered]))
        self.assertEqual(found["lines"], 2)
        self.assertEqual(found["totals"]["samples"], 1000)
        self.assertEqual(found["totals"]["herd_milli"], 12000)
        self.assertEqual((found["on"], found["knobs"], found["members_max"]), ([0], [[1, 1, 1]], 9))

    def test_a_torn_line_and_an_invalid_switch_are_counted_never_read(self):
        torn = minute()[:60]
        text = "\n".join([torn, "humanizer_invalid key=Leeroy.Humanizer.Enable reason=switch_not_boolean", minute(on=1)])
        found = humanizer.minute_summary(text)
        self.assertEqual((found["lines"], found["torn"], found["invalid_switches"]), (1, 1, 1))
        self.assertEqual(found["on"], [1])

    def test_world_time_is_summed_and_a_line_without_it_is_torn(self):
        summary = humanizer.minute_summary("\n".join([minute(world_us=700), minute(world_us=1300)]))
        self.assertEqual(summary["totals"]["world_us"], 2000)
        old = " ".join(f"{k}={v}" for k, v in FIELDS.items() if k != "world_us")
        summary = humanizer.minute_summary("humanizer_minute " + old)
        self.assertEqual((summary["lines"], summary["torn"]), (0, 1))

    def test_absorbed_draws_are_summed_and_a_line_without_them_is_torn(self):
        summary = humanizer.minute_summary("\n".join([minute(urgent_absorbed=3), minute(urgent_absorbed=4)]))
        self.assertEqual(summary["totals"]["urgent_absorbed"], 7)
        old = " ".join(f"{k}={v}" for k, v in FIELDS.items() if k != "urgent_absorbed")
        summary = humanizer.minute_summary("humanizer_minute " + old)
        self.assertEqual((summary["lines"], summary["torn"]), (0, 1))

    def test_the_parser_reads_the_native_line_as_mod_leeroy_formats_it(self):
        # Humanizer_TheMinuteLineCarriesEveryFieldInOrderWithItsWorldTime's expected line, logged by LOG_INFO.
        native = ("mod-leeroy humanizer_minute on=1 space=1 delay=0 facing=1 profiles=1 members=9 samples=500 "
                  "within1=120 exact=40 moving=200 standing=300 defined=480 starts=40 herd_milli=6000 facing_turns=6 "
                  "nudges=11 in_hazard=10 urgent_delays=12 urgent_skipped=13 urgent_ms=14 cast_interrupts=15 "
                  "follow_delays=16 follow_ms=17 lapses=21 spaced=18 rotated=19 crowded=20 jittered=22 world_us=1235 "
                  "window_ms=60000 urgent_absorbed=23")
        summary = humanizer.minute_summary(native)
        self.assertEqual((summary["lines"], summary["torn"]), (1, 0))
        self.assertEqual(summary["totals"]["world_us"], 1235)
        self.assertEqual((summary["totals"]["lapses"], summary["totals"]["jittered"],
                          summary["totals"]["urgent_absorbed"]), (21, 22, 23))
        self.assertEqual(summary["knobs"], [[1, 0, 1]])
        self.assertEqual(summary["profiles"], [1])
        self.assertNotIn("seeds", summary)  # one seed key: the salt's own humanizer_seed line (seed_salts)
        self.assertEqual(humanizer.minute_summary(native + "\nmod-leeroy humanizer_seed salt=7")["seed_salts"], [7])

    def test_an_empty_log_counts_nothing(self):
        found = humanizer.minute_summary("")
        self.assertEqual((found["lines"], found["on"], found["totals"]["samples"]), (0, [], 0))


class PmonTest(unittest.TestCase):
    def test_microseconds_per_bot_update_come_from_the_update_rows_alone(self):
        self.assertAlmostEqual(humanizer.pmon_per_update(pmon(250.0)), 250.0)

    def test_the_update_count_comes_from_the_same_rows(self):
        self.assertEqual(humanizer.pmon_update_count(pmon(250.0, count=2000)), 2000)
        self.assertIsNone(humanizer.pmon_update_count(pmon(enabled=False)))
        self.assertIsNone(humanizer.pmon_update_count(None))

    def test_a_disabled_monitor_or_an_empty_sample_gives_nothing(self):
        self.assertIsNone(humanizer.pmon_per_update(pmon(enabled=False)))
        self.assertIsNone(humanizer.pmon_per_update(dict(enabled=True, timeUnit="microseconds", metrics=[])))
        self.assertIsNone(humanizer.pmon_per_update(None))


class SlimeMeasuresTest(unittest.TestCase):
    def test_exposure_counts_only_running_seconds_with_a_live_pool(self):
        rows = [slime_row(0.0, live=False), slime_row(1.0), slime_row(2.0), slime_row(3.0, hits=2),
                slime_row(4.0, stage="tearing_down", hits=2)]
        found = humanizer.slime_measures(rows)
        self.assertEqual(found["plumbing"], [])
        self.assertEqual(found["hits"], 2)
        # Live and running from 1.0 to 4.0: three seconds, ten members.
        self.assertAlmostEqual(found["member_minutes"], 10 * 3 / 60)
        self.assertEqual(found["deaths"], 0)

    def test_deaths_are_falls_while_the_job_runs_and_teardown_is_ignored(self):
        rows = [slime_row(0.0), slime_row(1.0, alive={3: False}), slime_row(2.0, alive={3: False}),
                slime_row(3.0), slime_row(4.0, alive={3: False, 4: False}),
                slime_row(5.0, stage="tearing_down", alive={i: False for i in range(1, 11)})]
        self.assertEqual(humanizer.slime_measures(rows)["deaths"], 3)

    def test_missing_or_broken_slime_evidence_is_plumbing(self):
        self.assertTrue(humanizer.slime_measures([])["plumbing"])
        for changes, why in ((dict(unknown=1), "never seen"), (dict(gap=400), "200 ms"), (dict(casts=0), "no Slime Pool was ever cast")):
            with self.subTest(why=why):
                rows = [slime_row(0.0, **changes), slime_row(1.0, **changes)]
                self.assertTrue(any(why in p for p in humanizer.slime_measures(rows)["plumbing"]))
        off = [slime_row(0.0), slime_row(1.0)]
        off[-1]["slime"]["mechanics_enabled"] = False
        self.assertTrue(any("responder was off" in p for p in humanizer.slime_measures(off)["plumbing"]))
        idle = [slime_row(0.0, live=False), slime_row(1.0, live=False)]
        self.assertTrue(any("no live Slime Pool" in p for p in humanizer.slime_measures(idle)["plumbing"]))


class PoisonMeasuresTest(unittest.TestCase):
    def child(self, native=0, logged=0, observe=60000, deaths=(), plumbing=(), **changes):
        return dict(observation=crossing(poison_hit_events=native, observe_ms=observe, deaths=list(deaths), **changes),
                    log_counts=dict(hit_events=logged), plumbing_problems=list(plumbing))

    def test_hits_take_the_larger_count_over_the_members_minutes(self):
        found = humanizer.poison_measures(self.child(native=1, logged=3, deaths=[{}]))
        self.assertEqual((found["hits"], found["member_minutes"], found["deaths"]), (3, 9.0, 1))
        self.assertEqual(found["plumbing"], [])

    def test_the_case_plumbing_carries_and_a_missing_receipt_is_plumbing(self):
        self.assertEqual(humanizer.poison_measures(self.child(plumbing=["x"]))["plumbing"], ["x"])
        found = humanizer.poison_measures(dict(observation={}, log_counts={}))
        self.assertIsNone(found["hits"])
        self.assertTrue(found["plumbing"])

    def test_the_case_s_own_crossing_rules_are_kept_apart_from_hits_and_deaths(self):
        self.assertEqual(humanizer.poison_measures(self.child())["outcome"], [])
        self.assertEqual(humanizer.poison_measures(self.child(crossed=False))["outcome"],
                         ["the party never walked the lane to its end"])
        late = crossing()["members"]
        late[4] = dict(late[4], crossed_ms=86000)
        self.assertIn("within 45 s of the leader", humanizer.poison_measures(self.child(members=late))["outcome"][0])
        never = crossing()["members"]
        never[2] = dict(never[2], crossed=False, crossed_ms=-1)
        self.assertTrue(humanizer.poison_measures(self.child(members=never))["outcome"])
        # A member dead at the end is a death, judged as one: not also a crossing failure.
        dead = crossing()["members"]
        dead[3] = dict(dead[3], crossed=False, crossed_ms=-1, dead_at_end=True)
        self.assertEqual(humanizer.poison_measures(self.child(members=dead, deaths=[{}]))["outcome"], [])


class VerdictTest(unittest.TestCase):
    def judge(self, case="poison-cross", pairs=3, **kw):
        return humanizer.verdict(case, runs(case, pairs, **kw), pairs=pairs)

    def better(self):
        # Fewer stacked and exact seconds, herd at chance and facing turns at his rate.
        return dict(lines=[minute(on=1, within1=60, exact=5, herd_milli=3600, facing_turns=42, nudges=40)])

    def test_a_safe_treatment_that_meets_every_target_is_kept(self):
        result = self.judge(treatment=self.better())
        self.assertEqual(result["decision"], "keep", result["problems"])
        self.assertTrue(result["ok"])
        success = result["measured"]["success"]
        self.assertTrue(all(item["met"] for item in success.values()))
        self.assertAlmostEqual(success["herd_near_chance"]["value"], (3600 / 1000 / 40) / (40 / 480))

    def test_unchanged_stacking_is_a_hold_not_a_kill(self):
        result = self.judge()
        self.assertEqual(result["decision"], "hold")
        self.assertFalse(result["kill"])
        self.assertFalse(result["plumbing_problems"])
        self.assertTrue(any(p.startswith("miss: within1_falls") for p in result["behavior_problems"]))

    def test_hits_over_half_again_the_control_kill(self):
        result = self.judge("toc-slime-pools", control=dict(hits=10), treatment=dict(hits=16))
        self.assertEqual(result["decision"], "kill")
        self.assertTrue(any("hits rose" in k for k in result["kill_reasons"]))
        held = self.judge("toc-slime-pools", control=dict(hits=10), treatment=dict(hits=14))
        self.assertEqual(held["decision"], "hold")
        self.assertTrue(any(m.startswith("hits") for m in held["misses"]))
        kept = self.judge("toc-slime-pools", control=dict(hits=10), treatment=dict(hits=12))
        self.assertEqual(kept["decision"], "keep", kept["problems"])

    def test_a_zero_baseline_uses_the_floor(self):
        # 30 member-minutes a side: 0.1 a member-minute is 3 hits.
        under = self.judge(control=dict(hits=0), treatment=dict(self.better(), hits=1))
        self.assertFalse(under["kill"])
        self.assertEqual(under["decision"], "hold")
        over = self.judge(control=dict(hits=0), treatment=dict(self.better(), hits=2))
        self.assertEqual(over["decision"], "kill")
        self.assertAlmostEqual(over["measured"]["hit_line"], 0.1)

    def test_a_treatment_that_fails_the_case_s_own_outcome_is_never_kept(self):
        late = ["a member did not reach the lanes' end within 45 s of the leader"]
        result = self.judge(treatment=dict(self.better(), outcome=late))
        self.assertEqual(result["decision"], "hold")
        self.assertFalse(result["kill"])
        self.assertIn(f"pair 1 treatment: {late[0]}", result["misses"])
        self.assertEqual(len(result["measured"]["treatment"]["outcome_failures"]), 3)
        baseline = self.judge(control=dict(outcome=late), treatment=self.better())
        self.assertEqual(baseline["decision"], "keep", baseline["problems"])
        self.assertTrue(any("the control failed its own case" in n for n in baseline["notes"]))

    def test_any_treatment_death_kills_and_a_control_death_is_only_a_note(self):
        self.assertEqual(self.judge(treatment=dict(self.better(), deaths=1))["decision"], "kill")
        result = self.judge(control=dict(deaths=1), treatment=self.better())
        self.assertEqual(result["decision"], "keep")
        self.assertTrue(any("control lost" in n for n in result["notes"]))

    def test_the_humanizer_s_added_ai_time_kills_over_twenty_microseconds(self):
        self.assertEqual(self.judge(treatment=dict(self.better(), pmon_us=221.0))["decision"], "kill")
        result = self.judge(treatment=dict(self.better(), pmon_us=219.0))
        self.assertEqual(result["decision"], "keep")
        self.assertAlmostEqual(result["measured"]["pmon_delta_us"], 19.0)

    def test_a_cost_over_the_line_that_the_pairs_disagree_on_is_a_miss_not_a_kill(self):
        found = runs(treatment=self.better())
        for r, us in zip([r for r in found if r["side"] == "treatment"], (260.0, 260.0, 160.0)):
            r["pmon_us"] = us
        result = humanizer.verdict("poison-cross", found, pairs=3)
        self.assertEqual(result["decision"], "hold")
        self.assertFalse(result["kill"])
        self.assertEqual(result["measured"]["pmon_pair_deltas_us"], [60.0, 60.0, -40.0])
        self.assertTrue(any(m.startswith("cost:") and "disagree" in m for m in result["misses"]))

    def test_world_thread_time_is_spread_over_the_bots_updates_and_reported_per_pair(self):
        result = self.judge(treatment=self.better())
        self.assertEqual(result["decision"], "keep", result["problems"])
        treatment = result["measured"]["treatment"]
        # 600 us a run over 1000 updates; pooled over three runs, the same.
        self.assertAlmostEqual(treatment["world_us_per_update"], 0.6)
        self.assertEqual(treatment["world_us"], 1800)
        self.assertEqual(result["measured"]["world_pair_us"], [0.6, 0.6, 0.6])
        self.assertEqual([r["world_us_per_update"] for r in treatment["runs"]], [0.6, 0.6, 0.6])
        self.assertAlmostEqual(result["measured"]["control"]["world_us_per_update"], 0.6)
        self.assertTrue(any("world_us" in n for n in result["notes"]))
        self.assertIn("world 0.60 us/update", humanizer.summary_line(dict(result, case="poison-cross", out="o")))

    def test_world_thread_time_over_twenty_microseconds_a_bot_update_kills(self):
        heavy = [minute(on=1, within1=60, exact=5, herd_milli=3600, facing_turns=42, nudges=40, world_us=21000)]
        result = self.judge(treatment=dict(lines=heavy))
        self.assertEqual(result["decision"], "kill")
        self.assertTrue(any("world-thread work cost 21.0 us" in k for k in result["kill_reasons"]))
        under = [minute(on=1, within1=60, exact=5, herd_milli=3600, facing_turns=42, nudges=40, world_us=19000)]
        self.assertEqual(self.judge(treatment=dict(lines=under))["decision"], "keep")
        # Only the treatment is judged: a dear control (its measuring pass) is no kill.
        self.assertEqual(self.judge(control=dict(lines=[minute(world_us=50000)]), treatment=self.better())["decision"],
                         "keep")

    def test_one_pair_over_the_world_line_with_the_pool_under_is_a_miss(self):
        found = runs(treatment=self.better())
        line = minute(on=1, within1=60, exact=5, herd_milli=3600, facing_turns=42, nudges=40, world_us=30000)
        for r in found:
            if r["side"] == "treatment" and r["pair"] == 2:
                r["humanizer"] = humanizer.minute_summary(line)
                r["world_us"] = 30000
                r["pmon_updates"] = 1000
            elif r["side"] == "treatment":
                r["pmon_updates"] = 10000
        result = humanizer.verdict("poison-cross", found, pairs=3)
        self.assertEqual(result["decision"], "hold")
        self.assertFalse(result["kill"])
        self.assertEqual(result["measured"]["world_pair_us"], [0.06, 30.0, 0.06])
        self.assertTrue(any(m.startswith("world cost:") and "run more pairs" in m for m in result["misses"]))

    def test_the_offline_case_is_judged_on_hits_and_deaths_and_says_stacking_was_not_measured(self):
        result = self.judge("toc-slime-pools", control=dict(hits=10), treatment=dict(
            hits=10, lines=[minute(on=1, members=0, samples=0, spaced=3, urgent_skipped=7, urgent_absorbed=2)]))
        self.assertEqual(result["decision"], "keep", result["problems"])
        self.assertEqual(set(result["measured"]["success"]), {"hits"})
        self.assertTrue(any("not measured" in n for n in result["notes"]))
        self.assertEqual(result["measured"]["treatment"]["stacking"]["acted"]["spaced"], 9)
        # The urgent delay never waited: the receipt says it does not cover that knob's hit cost, and counts both the
        # draws a deadline cut and the draws the latency had spent.
        self.assertTrue(any("urgent delay never held a bot (21 answers a deadline cut, 6 the latency had spent)" in n
                            for n in result["notes"]))
        self.assertFalse(any("H1" in n or "H3" in n or "follow" in n for n in result["notes"]))

    def test_plumbing_is_never_judged_even_when_the_hits_would_kill(self):
        cases = {
            "sample": dict(pairs=2),
            "incomplete": dict(drop=1),
            "candidate": dict(treatment=dict(source="b")),
            "checkpoint": dict(control=dict(checkpoint="d")),
            "switch": dict(control=dict(lines=[minute(on=1)])),
            "knob": dict(treatment=dict(lines=[minute(on=1, facing=0)])),
            "invalid": dict(control=dict(lines=[minute(), "humanizer_invalid key=Leeroy.Humanizer.Measure"])),
            "unsampled": dict(control=dict(lines=[minute(samples=0)])),
            "child": dict(treatment=dict(plumbing=["no hit, time or death receipt"])),
            "world": dict(treatment=dict(pmon_updates=None)),
        }
        for name, kw in cases.items():
            with self.subTest(name):
                pairs, drop = kw.pop("pairs", 3), kw.pop("drop", 0)
                treatment = dict(kw.pop("treatment", {}))
                treatment.setdefault("hits", 50)
                found = runs("poison-cross", pairs, treatment=treatment, **kw)
                result = humanizer.verdict("poison-cross", found[:len(found) - drop], pairs=pairs)
                self.assertEqual(result["decision"], "invalid")
                self.assertFalse(result["kill"])
                self.assertFalse(result["ok"])
                self.assertTrue(result["plumbing_problems"])
                self.assertFalse(result["behavior_problems"])

    def test_a_silent_offline_treatment_is_plumbing(self):
        result = self.judge("toc-slime-pools", treatment=dict(lines=[]))
        self.assertEqual(result["decision"], "invalid")
        self.assertTrue(any("never answered a mechanic move" in p for p in result["plumbing_problems"]))

    def test_an_a_b_error_is_plumbing(self):
        result = humanizer.verdict("poison-cross", runs(), pairs=3, error="boom")
        self.assertEqual(result["decision"], "invalid")


class RunTest(unittest.TestCase):
    """run() against fake child runs: the schedule, the switches each run boots with, what it restores and its receipt."""

    PRIOR = ("Leeroy.Enable = 0\nLeeroy.Humanizer.Enable = 1\nLeeroy.Humanizer.Space = 0\nLeeroy.Humanizer.Delay = 1\n"
             "Leeroy.Humanizer.Facing = 1\nLeeroy.Humanizer.Measure = 0\nLeeroy.Humanizer.SeedSalt = 0\n")

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        (root / "configs/modules").mkdir(parents=True)
        (root / "data").mkdir()
        self.conf = root / "configs/modules/mod_leeroy.conf"
        self.conf.write_text(self.PRIOR, encoding="utf-8")
        self.layout = SimpleNamespace(configs=root / "configs", data=root / "data",
                                      production=dict(install_root=str(root / "live")))
        self.root = root
        self.running = False
        self.seen = []
        self.children = []
        # The live realm's presence guard: 0 players unless a test queues other answers (None: no answer).
        self.players, self.asked, self.slept, self.clock = [], 0, [], [0.0]

        def players(layout):
            self.asked += 1
            return self.players.pop(0) if self.players else 0

        def sleep(seconds):
            self.slept.append(seconds)
            self.clock[0] += seconds
        patch.object(presence, "connected_players", side_effect=players).start()
        patch.object(presence, "_sleep", side_effect=sleep).start()
        patch.object(presence, "_now", side_effect=lambda: self.clock[0]).start()
        patches = dict(
            running=patch.object(humanizer.world, "running", side_effect=lambda _: self.running),
            preflight=patch.object(humanizer.world, "preflight", return_value={}),
            child=patch.object(humanizer, "_child", side_effect=self.child))
        self.mocks = {k: v.start() for k, v in patches.items()}
        self.addCleanup(patch.stopall)

    def child(self, case, layout, log):
        values = offline.read_conf(self.conf)
        self.seen.append({k: values[k] for k in humanizer.KEYS + (humanizer.SALT_KEY,)})
        on = int(values["Leeroy.Humanizer.Enable"])
        out = self.root / f"run{len(self.seen)}"
        out.mkdir()
        (out / "Server.log").write_text(f"humanizer_seed salt={values[humanizer.SALT_KEY]}\n" + minute(on=on) + "\n",
                                        encoding="utf-8")
        (out / "pmon_total.json").write_text(json.dumps(pmon()), encoding="utf-8")
        child = dict(out=str(out), ok=True, stopped=True, fixture_checkpoint_sha256="c",
                     source=dict(revisions=dict(source="a"), worldserver_sha256="w"), performance_file="pmon_total.json",
                     observation=crossing(),
                     log_counts=dict(hit_events=0), plumbing_problems=[])
        if self.children:
            child.update(self.children.pop(0))
        return child

    def go(self, case="poison-cross", pairs=3):
        return humanizer.run(self.layout, case=case, pairs=pairs, log=lambda _: None)

    def test_the_pairs_boot_with_their_side_s_switches_and_the_conf_is_restored(self):
        report = self.go()
        enables = [s["Leeroy.Humanizer.Enable"] for s in self.seen]
        self.assertEqual(enables, ["0", "1", "1", "0", "0", "1"])
        self.assertTrue(all(s["Leeroy.Humanizer.Measure"] == "1" and s["Leeroy.Humanizer.Space"] == "1" for s in self.seen))
        self.assertEqual(self.conf.read_text(encoding="utf-8"), self.PRIOR)
        self.assertEqual([(r["pair"], r["side"]) for r in report["runs"]],
                         [(1, "control"), (1, "treatment"), (2, "treatment"), (2, "control"), (3, "control"), (3, "treatment")])
        saved = json.loads(Path(report["out"], "report.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["decision"], report["decision"])
        self.assertEqual(report["decision"], "hold")  # identical sides: safe, but nothing humanized
        self.assertFalse(report["plumbing_problems"], report["plumbing_problems"])

    def test_each_pair_runs_on_its_own_seed_salt_on_both_arms(self):
        report = self.go()
        salts = [int(s[humanizer.SALT_KEY]) for s in self.seen]
        per_pair = [salts[0:2], salts[2:4], salts[4:6]]
        self.assertTrue(all(a == b and a > 0 for a, b in per_pair), salts)
        self.assertEqual(len({a for a, _ in per_pair}), 3, salts)
        self.assertEqual(report["salts"], [dict(pair=p, salt=per_pair[p - 1][0]) for p in (1, 2, 3)])
        self.assertEqual([r["seed_salt"] for r in report["runs"]], salts)
        self.assertEqual([r["humanizer"]["seed_salts"] for r in report["runs"]], [[v] for v in salts])
        self.assertEqual(self.conf.read_text(encoding="utf-8"), self.PRIOR)  # SeedSalt back to 0

    def test_the_salts_are_distinct_positive_and_fit_the_native_key(self):
        for pairs in (1, 3, humanizer.MAX_PAIRS):
            salts = humanizer.pair_salts(pairs)
            self.assertEqual(len(set(salts)), pairs)
            self.assertTrue(all(type(v) is int and 0 < v < 2 ** 31 for v in salts), salts)

    def test_the_guard_is_asked_before_every_boot(self):
        self.go(pairs=4)
        self.assertEqual((self.asked, len(self.seen)), (8, 8))

    def test_the_owner_coming_online_stops_the_ab_before_the_next_boot(self):
        self.players = [0, 0, 1]
        report = self.go(pairs=4)
        self.assertEqual(len(self.seen), 2)
        self.assertEqual(self.conf.read_text(encoding="utf-8"), self.PRIOR)
        self.assertEqual(report["decision"], "not_exercised")
        self.assertIn("stopped: owner online", report["notes"])
        self.assertNotIn("error", report)
        self.assertEqual(report["measured"]["complete_pairs"], 1)
        saved = json.loads(Path(report["out"], "report.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["decision"], "not_exercised")

    def test_a_stop_after_4_complete_pairs_keeps_them_in_the_receipt(self):
        self.players = [0] * 8 + [1]
        report = self.go(pairs=5)
        self.assertEqual(len(self.seen), 8)
        self.assertEqual((report["decision"], report["measured"]["complete_pairs"]), ("not_exercised", 4))
        self.assertEqual(len(report["runs"]), 8)
        self.assertIn("stopped: owner online", report["notes"])

    def test_a_guard_with_no_answer_retries_each_minute_and_goes_on_at_0(self):
        self.players = [None, None, 0]
        report = self.go(pairs=4)
        self.assertEqual(self.slept, [60, 60])
        self.assertEqual(len(self.seen), 8)
        self.assertNotIn("stopped", report)

    def test_a_guard_with_no_answer_for_15_minutes_stops_before_the_boot(self):
        self.players = [None] * 100
        report = self.go(pairs=4)
        self.assertEqual(self.slept, [60] * 15)
        self.assertEqual(self.seen, [])
        self.assertEqual(report["decision"], "not_exercised")
        self.assertIn("stopped: the live realm did not answer for 15 min", report["notes"])
        self.assertEqual(self.conf.read_text(encoding="utf-8"), self.PRIOR)

    def test_a_candidate_without_the_salt_key_is_refused_before_anything_runs(self):
        self.conf.write_text(self.PRIOR.replace("Leeroy.Humanizer.SeedSalt = 0\n", ""), encoding="utf-8")
        with self.assertRaises(LayoutError) as caught:
            self.go()
        self.assertIn("Leeroy.Humanizer.SeedSalt", str(caught.exception))
        self.mocks["child"].assert_not_called()

    def test_an_infrastructure_failure_ends_the_a_b_as_plumbing(self):
        self.children = [{}, dict(stopped=False)]
        report = self.go()
        self.assertEqual(len(self.seen), 2)
        self.assertEqual(report["decision"], "invalid")
        self.assertTrue(any("did not stop" in p for p in report["plumbing_problems"]))

    def test_a_child_that_raises_still_leaves_a_receipt_and_the_conf_restored(self):
        self.mocks["child"].side_effect = humanizer.world.WorldError("preflight did not pass")
        report = self.go()
        self.assertEqual(report["decision"], "invalid")
        self.assertIn("preflight did not pass", report["error"])
        self.assertEqual(self.conf.read_text(encoding="utf-8"), self.PRIOR)
        self.assertTrue(Path(report["out"], "report.json").is_file())

    def test_refusals_come_before_anything_runs(self):
        with self.assertRaises(LayoutError):
            humanizer.run(self.layout, case="toc-beasts")
        with self.assertRaises(LayoutError):
            self.go(pairs=0)
        self.conf.write_text("Leeroy.Enable = 0\n", encoding="utf-8")
        with self.assertRaises(LayoutError):
            self.go()
        self.conf.write_text(self.PRIOR, encoding="utf-8")
        self.running = True
        with self.assertRaises(humanizer.world.WorldError):
            self.go()
        self.mocks["child"].assert_not_called()

    def test_the_slime_case_reads_its_trace(self):
        rows = [slime_row(0.0), slime_row(30.0, hits=1), slime_row(60.0, hits=2, stage="tearing_down")]

        def child(case, layout, log):
            made = self.child(case, layout, log)
            made.update(cleanup=True, reached=True)
            Path(made["out"], "observations.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n",
                                                                encoding="utf-8")
            if self.seen[-1]["Leeroy.Humanizer.Enable"] == "0":  # a control logs no line in an offline raid
                Path(made["out"], "Server.log").write_text("", encoding="utf-8")
            return made
        self.mocks["child"].side_effect = child
        report = self.go("toc-slime-pools")
        self.assertEqual(report["decision"], "keep", report["problems"])
        self.assertAlmostEqual(report["measured"]["control"]["member_minutes"], 3 * 10 * 60 / 60)

        def unreached(case, layout, log):
            made = child(case, layout, log)
            if self.seen[-1]["Leeroy.Humanizer.Enable"] == "1":
                made["reached"] = False
            return made
        self.mocks["child"].side_effect = unreached
        report = self.go("toc-slime-pools")
        self.assertEqual(report["decision"], "hold")
        self.assertTrue(all("never met the Slime Pool gate" in m for m in report["misses"]))
        self.assertEqual(len(report["misses"]), 3)


class PmonHelpersTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        for name in ("logs", "out", "configs/modules"):
            (root / name).mkdir(parents=True)
        self.layout = SimpleNamespace(configs=root / "configs", logs=root / "logs")
        self.out = root / "out"
        self.sent = []

    def client(self, stats):
        outer = self

        class Client:
            def command(self, text):
                outer.sent.append(text)
                if text == "playerbots pmon stack" and stats is not None:
                    (outer.layout.logs / "pmon_total.json").write_text(json.dumps(stats), encoding="utf-8")
                return ""
        return Client()

    def test_the_monitor_is_switched_on_only_from_off_then_zeroed(self):
        offline.pmon_begin(self.client(None), self.layout)
        self.assertEqual(self.sent, ["playerbots pmon toggle", "playerbots pmon reset"])
        self.sent.clear()
        (self.layout.configs / "modules/playerbots.conf").write_text("Playerbots.PerfMonEnabled = 1\n", encoding="utf-8")
        offline.pmon_begin(self.client(None), self.layout)
        self.assertEqual(self.sent, ["playerbots pmon reset"])

    def test_a_fresh_sample_is_kept_in_the_run_and_a_stale_one_refused(self):
        fresh = dict(pmon(), generatedAt=2_000_000_000)
        self.assertEqual(offline.pmon_capture(self.client(fresh), self.layout, self.out, 1_000_000_000), "pmon_total.json")
        self.assertTrue((self.out / "pmon_total.json").is_file())
        stale = copy.deepcopy(fresh)
        stale["generatedAt"] = 5
        with self.assertRaises(offline.world.WorldError):
            offline.pmon_capture(self.client(stale), self.layout, self.out, 1_000_000_000)


def cloud_members(answers, stayed=0, inside=950, moves=None):
    """Per member by guid, as clouds_measures keeps it: the exits dealt round-robin over the 9 members, the stayed
    exposures to the first member (at CLOUD_STAYED_MS); the first movements (and estimates) dealt the same way, by
    default the exits themselves."""
    exits = list(answers) + [humanizer.CLOUD_STAYED_MS] * stayed
    moves = list(moves) if moves is not None else exits
    members = {100 + i: dict(inside_ms=0, exposures=0, answers=[], moves=[], estimates=[]) for i in range(9)}
    for n, a in enumerate(answers):
        members[100 + n % 9]["answers"].append(a)
    members[100]["answers"] += [humanizer.CLOUD_STAYED_MS] * stayed
    for n, a in enumerate(moves):
        members[100 + n % 9]["moves"].append(a)
        members[100 + n % 9]["estimates"].append(a)
    for m in members.values():
        m["exposures"] = len(m["answers"])
        m["inside_ms"] = inside * m["exposures"]
    return members


def cloud_member_set(reactions, *, count=8, fill=850):
    """Per member by guid (100-108), as clouds_measures keeps it: `reactions` maps a guid to its first moves (a list)
    or to one value `count` times; every other member has `count` at `fill`."""
    members = {}
    for i in range(9):
        value = reactions.get(100 + i, fill)
        moves = list(value) if isinstance(value, list) else [value] * count
        members[100 + i] = dict(inside_ms=950 * len(moves), exposures=len(moves), answers=list(moves), moves=moves,
                                estimates=list(moves))
    return members


# The skill profiles' A/B (flip="profiles"): mod-leeroy's humanizer_member lines, the noise-corrected spread between
# members, and the judge scoped to what acted.
MEMBER_FIELDS = ("guid", "profiles", "hint", "tier", "skill_milli", "reaction_milli", "lapse_milli", "jitter_milli",
                 "facing_milli", "urgent", "urgent_ms", "urgent_ms2", "follow", "follow_ms", "follow_ms2", "lapses",
                 "jittered", "nudges", "window_ms")


def member(guid, *, profiles=1, follow=(), urgent=(), **changes):
    fields = dict(guid=guid, profiles=profiles, hint=0, tier=0, skill_milli=-250, reaction_milli=950, lapse_milli=40,
                  jitter_milli=600, facing_milli=1000, urgent=len(urgent), urgent_ms=sum(urgent),
                  urgent_ms2=sum(x * x for x in urgent), follow=len(follow), follow_ms=sum(follow),
                  follow_ms2=sum(x * x for x in follow), lapses=0, jittered=2, nudges=5, window_ms=600000)
    fields.update(changes)
    return "mod-leeroy: humanizer_member " + " ".join(f"{k}={fields[k]}" for k in MEMBER_FIELDS)


def draws(rng, mean, n, sd=1000.0):
    return [max(0, int(rng.gauss(mean, sd))) for _ in range(n)]


def profile_lines(side, pair, *, spread_sd=0.0, members=24, follows=20, urgents=0, seed=0, jittered=12,
                  urgent_delays=None, profiles=None, member_profiles=None, minute_changes=None, salt="pair",
                  urgent_scale=0.3):
    """One run's Server.log lines for the profiles A/B: one minute line, and one member line a member. Member i's
    follow delays are N(3000 + its offset, 1000) ms, the offsets N(0, spread_sd) fixed per member (by guid, across
    runs), so the true between-member sd over the within sd is spread_sd / 1000. The world states the pair's seed
    salt (`salt`: "pair" for pair_salt(pair), a number, or None for a world that states none) in its humanizer_seed
    line."""
    import random
    want = 1 if side == "treatment" else 0
    offsets = random.Random(99)
    rng = random.Random(seed * 1000 + pair * 10 + want)
    fields = dict(on=1, profiles=want if profiles is None else profiles, lapses=3, jittered=jittered,
                  urgent_delays=urgent_delays if urgent_delays is not None else urgents * members)
    fields.update(minute_changes or {})
    lines = [minute(**fields)]
    if salt is not None:
        lines.append(f"mod-leeroy: humanizer_seed salt={pair_salt(pair) if salt == 'pair' else salt}")
    for i in range(members):
        offset = offsets.gauss(0, spread_sd)
        lines.append(member(5000 + i, profiles=want if member_profiles is None else member_profiles,
                            follow=draws(rng, 3000 + offset, follows),
                            urgent=draws(rng, 600 + offset * urgent_scale, urgents, sd=160.0) if urgents else ()))
    return lines


class MemberSummaryTest(unittest.TestCase):
    def test_the_parser_reads_the_native_member_line_and_sums_a_member_over_its_lines(self):
        # Humanizer_TheMemberLineCarriesItsProfileAndCounts's expected line, logged by LOG_INFO.
        native = ("mod-leeroy humanizer_member guid=1101 profiles=1 hint=1 tier=1 skill_milli=-1235 "
                  "reaction_milli=750 lapse_milli=21 jitter_milli=350 facing_milli=1125 urgent=2 urgent_ms=1000 "
                  "urgent_ms2=520000 follow=1 follow_ms=1500 follow_ms2=2250000 lapses=1 jittered=2 nudges=3 "
                  "window_ms=600000")
        found = humanizer.member_summary("\n".join([native, "noise", native]))
        self.assertEqual((found["lines"], found["torn"], found["profiles"]), (2, 0, [1]))
        m = found["members"][1101]
        self.assertEqual((m["urgent"], m["urgent_ms"], m["urgent_ms2"], m["follow"], m["nudges"]),
                         (4, 2000, 1040000, 2, 6))
        self.assertEqual((m["skill_milli"], m["tier"], m["reaction_milli"]), (-1235, 1, 750))

    def test_a_torn_or_negative_count_line_is_counted_never_read(self):
        good = member(7, follow=(1000, 1200))
        torn = good[:70]
        negative = member(8, follow=(1000,), nudges=-1)
        found = humanizer.member_summary("\n".join([good, torn, negative]))
        self.assertEqual((found["lines"], found["torn"]), (1, 2))
        self.assertEqual(list(found["members"]), [7])

    def test_the_minute_line_s_profiles_field_and_new_counters_are_read_when_present(self):
        found = humanizer.minute_summary("\n".join([minute(profiles=1, lapses=4, jittered=9), minute()]))
        self.assertEqual((found["lines"], found["profiles"], found["without_profiles"]), (2, [1], 1))
        self.assertEqual((found["totals"]["lapses"], found["totals"]["jittered"]), (4, 9))


class SpreadTest(unittest.TestCase):
    def members(self, spread_sd, *, k=24, n=60, seed=1):
        found = humanizer.member_summary("\n".join(profile_lines("treatment", 1, spread_sd=spread_sd, members=k,
                                                                 follows=n, seed=seed)))
        return found["members"]

    def test_noise_alone_passes_the_raw_ratio_but_not_the_corrected_one(self):
        # Every member draws from one distribution: their means differ by chance only.
        ratios = [humanizer.spread(self.members(0.0, n=20, seed=s), "follow") for s in range(1, 11)]
        self.assertGreater(sum(r["raw_ratio"] for r in ratios) / 10, 0.18)
        self.assertLess(sum(r["ratio"] for r in ratios) / 10, 0.1)

    def test_a_real_spread_is_recovered(self):
        found = humanizer.spread(self.members(400.0, k=40, n=200, seed=3), "follow")
        self.assertEqual((found["members"], found["draws"]), (40, 8000))
        self.assertAlmostEqual(found["ratio"], 0.4, delta=0.1)
        self.assertAlmostEqual(found["within_ms"], 1000.0, delta=60.0)

    def test_too_few_members_or_draws_give_no_spread(self):
        self.assertIsNone(humanizer.spread(self.members(400.0, k=7), "follow")["ratio"])
        few = humanizer.spread(self.members(400.0, k=24, n=4), "follow")
        self.assertEqual((few["members"], few["ratio"]), (0, None))
        self.assertIsNone(humanizer.spread(self.members(400.0), "urgent")["ratio"])

    def test_a_side_s_members_pool_by_guid_across_its_runs(self):
        runs_ = [dict(members=humanizer.member_summary("\n".join(profile_lines("treatment", p, spread_sd=400.0))))
                 for p in (1, 2, 3)]
        pooled = humanizer.pooled_members(runs_)
        self.assertEqual(len(pooled), 24)
        self.assertTrue(all(m["follow"] == 60 for m in pooled.values()))


def pair_salt(pair):
    """The seed salt the profiles helpers stage for a pair (distinct across pairs, as pair_salts draws them)."""
    return 11 * pair


def profile_record(side, pair, *, hits=0, deaths=0, lines=None, case="poison-cross", staged="pair", **kw):
    """One profiles run: its minute, seed and member lines, and the salt run() staged for it (`staged`: "pair" for
    pair_salt(pair), a number, or None for none)."""
    lines = profile_lines(side, pair, **kw) if lines is None else lines
    out = record(side, pair, hits=hits, deaths=deaths, lines=[line for line in lines if "humanizer_member" not in line],
                 case=case)
    out["members"] = humanizer.member_summary("\n".join(lines))
    if staged is not None:
        out["seed_salt"] = pair_salt(pair) if staged == "pair" else staged
    return out


def profile_runs(pairs=3, *, control=None, treatment=None, case="poison-cross"):
    out = []
    for pair in range(1, pairs + 1):
        for side in humanizer.order(pair):
            given = dict(spread_sd=0.0) if side == "control" else dict(spread_sd=400.0)
            given.update((treatment if side == "treatment" else control) or {})
            out.append(profile_record(side, pair, case=case, **given))
    return out


class ProfilesVerdictTest(unittest.TestCase):
    def judge(self, pairs=3, case="poison-cross", **kw):
        return humanizer.verdict(case, profile_runs(pairs, case=case, **kw), pairs=pairs, flip="profiles")

    def test_a_visible_spread_with_safe_hits_is_kept_for_follow_and_precision_only(self):
        result = self.judge()
        self.assertEqual(result["decision"], "keep", result["problems"])
        measured = result["measured"]
        self.assertEqual(measured["scope"], ["follow", "precision"])
        decision = measured["spread"]["follow"]["decisions"][0]
        self.assertEqual(measured["spread"]["basis"], "pooled")
        self.assertGreater(decision["treatment"]["ratio"], humanizer.SPREAD_KEEP)
        self.assertLess(decision["treatment"]["p"], humanizer.SPREAD_ALPHA)
        self.assertLess(decision["paired"]["p"], humanizer.SPREAD_ALPHA)
        self.assertLess(decision["control"]["ratio"], 0.15)
        self.assertTrue(any(n.startswith("scope: the treatment waited 0 urgent delays") and "follow and precision only"
                            in n for n in result["notes"]))

    def test_the_urgent_path_is_judged_only_once_it_acted(self):
        result = self.judge(treatment=dict(spread_sd=400.0, urgents=10), control=dict(spread_sd=0.0, urgents=10))
        self.assertEqual(result["decision"], "keep", result["problems"])
        self.assertEqual(result["measured"]["scope"], ["follow", "precision", "urgent"])
        self.assertIn("urgent_spread", result["measured"]["success"])
        self.assertFalse(any(n.startswith("scope:") for n in result["notes"]))
        # Waited too seldom: the urgent path stays out of the scope however its few draws spread.
        few = self.judge(treatment=dict(spread_sd=400.0, urgents=10, urgent_delays=5))  # 15 over the three runs
        self.assertEqual(few["measured"]["scope"], ["follow", "precision"])

    def test_no_spread_is_a_hold(self):
        result = self.judge(treatment=dict(spread_sd=0.0))
        self.assertEqual(result["decision"], "hold")
        self.assertTrue(any(m.startswith("follow_spread:") for m in result["misses"]))

    def test_too_few_follow_delays_is_a_miss_not_a_keep(self):
        result = self.judge(treatment=dict(spread_sd=400.0, follows=1))
        self.assertEqual(result["decision"], "hold")
        self.assertTrue(any("run more pairs" in m for m in result["misses"]))

    def test_precision_that_never_acted_leaves_the_scope(self):
        result = self.judge(treatment=dict(spread_sd=400.0, jittered=0))
        self.assertEqual(result["measured"]["scope"], ["follow"])
        self.assertTrue(any("precision never moved a spot" in n for n in result["notes"]))

    def test_the_kill_lines_are_the_humanizer_s(self):
        deaths = self.judge(treatment=dict(spread_sd=400.0, deaths=1))
        self.assertEqual(deaths["decision"], "kill")
        hits = self.judge(control=dict(spread_sd=0.0, hits=2), treatment=dict(spread_sd=400.0, hits=9))
        self.assertEqual(hits["decision"], "kill")

    def test_a_candidate_without_profiles_or_a_wrong_side_is_plumbing(self):
        old = [line.replace(" profiles=0", "").replace(" profiles=1", "")
               for line in profile_lines("control", 1) if "humanizer_minute" in line]
        runs_ = profile_runs()
        runs_[0] = profile_record("control", 1, lines=old)
        result = humanizer.verdict("poison-cross", runs_, pairs=3, flip="profiles")
        self.assertEqual(result["decision"], "invalid")
        self.assertTrue(any("carry no profiles=" in p for p in result["plumbing_problems"]))
        wrong = self.judge(control=dict(spread_sd=0.0, profiles=1))
        self.assertTrue(any("says profiles=1, not the side's 0" in p for p in wrong["plumbing_problems"]))
        members = self.judge(treatment=dict(spread_sd=400.0, member_profiles=0))
        self.assertTrue(any("humanizer_member line says profiles=0" in p for p in members["plumbing_problems"]))
        # Both sides are humanized: a control line with on=0 is the wrong candidate setup.
        off = self.judge(control=dict(spread_sd=0.0, minute_changes=dict(on=0)))
        self.assertTrue(any("says on=0, not the side's 1" in p for p in off["plumbing_problems"]))

    def test_the_enable_flip_is_unchanged_by_member_lines(self):
        result = humanizer.verdict("poison-cross", runs(treatment=VerdictTest.better(None)), pairs=3)
        self.assertEqual(result["decision"], "keep", result["problems"])
        self.assertNotIn("scope", result["measured"])


class ProfilesRunTest(unittest.TestCase):
    """run(flip="profiles") against fake child runs, on RunTest's rig."""
    PRIOR = RunTest.PRIOR + "Leeroy.Humanizer.Profiles = 1\nLeeroy.Humanizer.ProfileSpread = 0.5\n"
    setUp = RunTest.setUp

    def child(self, case, layout, log):
        values = offline.read_conf(self.conf)
        made = RunTest.child(self, case, layout, log)
        self.seen[-1] = {k: values[k] for k in humanizer.keys_for("profiles")}
        side = "treatment" if values["Leeroy.Humanizer.Profiles"] == "1" else "control"
        pair, salt = (len(self.seen) + 1) // 2, int(values[humanizer.SALT_KEY])
        lines = profile_lines(side, pair, spread_sd=400.0 if side == "treatment" else 0.0, salt=salt)
        Path(made["out"], "Server.log").write_text("\n".join(lines) + "\n", encoding="utf-8")
        return made

    def test_the_pairs_boot_with_the_humanizer_on_and_the_profiles_flipped(self):
        report = humanizer.run(self.layout, case="poison-cross", pairs=3, flip="profiles", log=lambda _: None)
        self.assertEqual([s["Leeroy.Humanizer.Profiles"] for s in self.seen], ["0", "1", "1", "0", "0", "1"])
        salts = [s[humanizer.SALT_KEY] for s in self.seen]
        self.assertTrue(salts[0::2] == salts[1::2] and len(set(salts)) == 3 and "0" not in salts, salts)
        self.assertEqual(report["measured"]["spread"]["basis"], "pooled")
        self.assertTrue(all(s["Leeroy.Humanizer.Enable"] == "1" and s["Leeroy.Humanizer.ProfileSpread"] == "1"
                            for s in self.seen))
        self.assertEqual(self.conf.read_text(encoding="utf-8"), self.PRIOR)
        self.assertEqual((report["flip"], report["decision"]), ("profiles", "keep"), report["problems"])
        self.assertIn("-humanizer-ab-profiles-poison-cross-", report["out"])
        self.assertIn("Skill profiles A/B poison-cross: keep (covers follow, precision)",
                      humanizer.summary_line(report))

    def test_a_candidate_without_the_profile_switches_is_refused(self):
        self.conf.write_text(RunTest.PRIOR, encoding="utf-8")
        with self.assertRaises(LayoutError):
            humanizer.run(self.layout, case="poison-cross", flip="profiles", log=lambda _: None)
        # A candidate from before the seed salt: refused as well.
        self.conf.write_text(RunTest.PRIOR.replace("Leeroy.Humanizer.SeedSalt = 0\n", "")
                             + "Leeroy.Humanizer.Profiles = 1\nLeeroy.Humanizer.ProfileSpread = 1\n", encoding="utf-8")
        with self.assertRaises(LayoutError):
            humanizer.run(self.layout, case="poison-cross", flip="profiles", log=lambda _: None)
        with self.assertRaises(LayoutError):
            humanizer.run(self.layout, case="poison-cross", flip="sideways", log=lambda _: None)
        self.mocks["child"].assert_not_called()


def exgauss_members(rng, traits, n):
    """`traits` (offset s, scale, lapse chance) a member: n follow delays each, drawn as mod-leeroy draws them (the
    normal class, truncated to its bounds, scaled by the profile, with lapses), as a side's member dicts."""
    out = {}
    for guid, (offset, scale, lapse) in traits.items():
        delays = []
        for _ in range(n):
            while True:
                s = (0.5 + offset + 0.1 * rng.gauss(0, 1) + rng.expovariate(1.0)) * scale
                if 0.15 <= s <= 4.0:
                    break
            if lapse and rng.random() < lapse:
                s = min(4.0, s + rng.uniform(0.5, 1.5))
            delays.append(int(s * 1000))
        out[guid] = dict(follow=n, follow_ms=sum(delays), follow_ms2=sum(d * d for d in delays), urgent=0,
                         urgent_ms=0, urgent_ms2=0)
    return out


def member_traits(rng, k, kind):
    """`kind`: "noise" (every member alike), "offsets" (#597's member offsets only: the control, or profiles that did
    nothing) or "profiles" (offsets and a skill profile each, as DrawProfile shapes them)."""
    traits = {}
    for i in range(k):
        offset = max(-0.3, min(0.3, rng.gauss(0, 0.15)))
        g = rng.gauss(0, 1)
        z_reaction = max(-2.0, min(2.0, 0.8 * g + 0.6 * rng.gauss(0, 1)))
        z_lapse = max(-2.0, min(2.0, 0.8 * g + 0.6 * rng.gauss(0, 1)))
        if kind == "noise":
            traits[5000 + i] = (0.0, 1.0, 0.0)
        elif kind == "offsets":
            traits[5000 + i] = (offset, 1.0, 0.0)
        else:
            traits[5000 + i] = (offset, max(0.6, min(1.3, 1 + 0.2 * z_reaction)), max(0.0, 0.04 + 0.02 * z_lapse))
    return traits


class SpreadDecisionTest(unittest.TestCase):
    """The keep test on simulated members: noise never keeps more than about SPREAD_ALPHA, whatever the size the
    judge accepts and whether the pairs repeat one stream; a real profile spread does keep."""
    SIZES = ((8, 5), (10, 10), (10, 20), (24, 20))

    def keeps(self, k, n, treated, control, *, basis, trials, seed, pairs=3):
        import random
        rng = random.Random(seed)
        kept = 0
        for _ in range(trials):
            t_traits, c_traits = member_traits(rng, k, treated), member_traits(rng, k, control)
            if treated == control == "offsets":
                c_traits = t_traits  # the same guids: the same #597 offsets on both sides
            if treated == "profiles":
                c_traits = {g: (offset, 1.0, 0.0) for g, (offset, _, _) in t_traits.items()}
            if basis == "per pair":  # the pairs repeat one stream: the very same draws in every pair
                t_seed, c_seed = rng.random(), rng.random()
                t = [exgauss_members(random.Random(t_seed), t_traits, n)] * pairs
                c = [exgauss_members(random.Random(c_seed), c_traits, n)] * pairs
            else:
                t = [exgauss_members(rng, t_traits, n) for _ in range(pairs)]
                c = [exgauss_members(rng, c_traits, n) for _ in range(pairs)]
            kept += humanizer.judge_spread(t, c, "follow", basis)["ok"]
        return kept / trials

    def test_noise_alone_keeps_at_most_about_the_test_level(self):
        for k, n in self.SIZES:
            for basis in ("per pair", "pooled"):
                rate = self.keeps(k, n, "noise", "noise", basis=basis, trials=300, seed=k * 100 + n)
                self.assertLessEqual(rate, 0.05, (k, n, basis, rate))

    def test_profiles_that_change_nothing_keep_at_most_about_the_test_level(self):
        # #597's member offsets spread the members on both sides alike (the same guids); a profile that did nothing
        # must not pass for one.
        for k, n in self.SIZES:
            rate = self.keeps(k, n, "offsets", "offsets", basis="per pair", trials=300, seed=7 + k * 100 + n)
            self.assertLessEqual(rate, 0.05, (k, n, rate))

    def test_a_real_profile_spread_keeps(self):
        # 24 members over 3 independent pairs of 20 follow delays each.
        rate = self.keeps(24, 20, "profiles", "offsets", basis="pooled", trials=60, seed=11)
        self.assertGreaterEqual(rate, 0.7)

    def test_the_f_survival_matches_known_quantiles(self):
        self.assertAlmostEqual(humanizer.f_survival(3.0, 2, 10), 0.0954, places=4)
        self.assertAlmostEqual(humanizer.f_survival(2.0, 23, 456), 0.00398, delta=0.0003)
        self.assertAlmostEqual(humanizer.f_survival(1.0, 7, 32), 0.4498, delta=0.001)
        self.assertEqual(humanizer.f_survival(0.0, 3, 30), 1.0)


class SpreadBasisTest(unittest.TestCase):
    """spread_basis on main's salt check: every pair staged one salt on both arms, each run's world stated exactly
    it (humanizer_seed), and no two pairs share one; else the pairs are judged one by one."""

    def sides(self, *, staged=lambda pair, side: pair_salt(pair), said=None, repeat=False):
        said = said or staged
        sides = {"control": [], "treatment": []}
        for pair in (1, 2, 3):
            for side in ("control", "treatment"):
                lines = profile_lines(side, 1 if repeat else pair, salt=said(pair, side))
                run = dict(pair=pair, humanizer=humanizer.minute_summary("\n".join(lines)),
                           members=humanizer.member_summary("\n".join(lines)))
                if staged(pair, side) is not None:
                    run["seed_salt"] = staged(pair, side)
                sides[side].append(run)
        return sides

    def test_pairs_on_their_own_salts_pool(self):
        self.assertEqual(humanizer.spread_basis(self.sides(), 3), ("pooled", 0))

    def test_missing_equal_split_or_unechoed_salts_or_repeated_draws_are_judged_pair_by_pair(self):
        for kw in (dict(staged=lambda pair, side: None),                      # no salt staged (an old run)
                   dict(staged=lambda pair, side: 4),                         # one salt for every pair
                   dict(staged=lambda pair, side: pair_salt(pair) + (side == "control")),  # the arms apart
                   dict(said=lambda pair, side: None),                        # a world that states none
                   dict(said=lambda pair, side: pair_salt(pair) + (pair == 2))):  # a world on another salt
            self.assertEqual(humanizer.spread_basis(self.sides(**kw), 3)[0], "per pair", kw)
        # Salts distinct and echoed, yet every member drew exactly the same delays in every run: repeats all the same.
        basis, repeats = humanizer.spread_basis(self.sides(repeat=True), 3)
        self.assertEqual((basis, repeats), ("per pair", 48))


def clouds_child_summary(*, hits=18, inside=950, exposed=9, deaths=0, stayed=0, observe=90000, answers=None,
                         entries=0, members=None, moves=None, estimates=None, tick_ms=20.0, moving_at_start=0):
    """A clouds run's record as summarise() keeps it (clouds_measures' keys). The first movements default to the
    exits (stayed ones at CLOUD_STAYED_MS), the estimates to the first movements."""
    answers = list(answers if answers is not None else [850] * 72)
    exposures = len(answers) + stayed
    moves = list(moves) if moves is not None else answers + [humanizer.CLOUD_STAYED_MS] * stayed
    estimates = list(estimates) if estimates is not None else moves
    outcome = ([f"members stayed in a cloud until it went in {stayed} of {exposures} exposures (over 2%)"]
               if exposures and stayed / exposures > 0.02 else [])
    return dict(hits=hits, member_minutes=9 * observe / 60000, deaths=deaths, exposures=exposures,
                inside_ms=exposures * inside, exposed_members=exposed, answers=answers, stayed=stayed,
                moves=moves, estimates=estimates, tick_ms=tick_ms, moving_at_start=moving_at_start,
                entries=entries, answer_ms=sum(answers) / len(answers) if answers else None, combat_share=0.6,
                dummy_share=0.4, cloud_members=members or cloud_members(answers, stayed, inside, moves),
                outcome=outcome)


def clouds_runs(pairs=3, *, control=None, treatment=None, control_lines=None, treatment_lines=None, by_pair=None):
    """`by_pair` maps a pair to its treatment's own changes (summary keys, or `lines`)."""
    out = []
    for pair in range(1, pairs + 1):
        for side in humanizer.order(pair):
            changes = dict((treatment if side == "treatment" else control) or {})
            lines = (treatment_lines if side == "treatment" else control_lines) or [
                minute(on=1 if side == "treatment" else 0, urgent_delays=36 if side == "treatment" else 0,
                       urgent_ms=36 * 500 if side == "treatment" else 0)]
            if side == "treatment" and by_pair and pair in by_pair:
                changes.update(by_pair[pair])
                lines = changes.pop("lines", lines)
            r = record(side, pair, lines=lines, case="poison-cross")
            r.update(clouds_child_summary(**changes))
            out.append(r)
    return out


HUMAN = dict(hits=30, answers=[1200] * 72)  # a human-paced treatment: 1.67x the control's hits, answers at 1.2 s


class CloudsVerdictTest(unittest.TestCase):
    """poison-clouds, the enable flip (PM ruling R-A): the absolute human band, then control_failed, then
    not_exercised per run."""

    def judge(self, pairs=3, **kw):
        return humanizer.verdict("poison-clouds", clouds_runs(pairs, **kw), pairs=pairs)

    def test_a_human_paced_treatment_inside_the_band_is_kept(self):
        result = self.judge(treatment=dict(hits=30, answers=[1250] * 72))
        self.assertEqual(result["decision"], "keep", result["problems"])
        urgent = result["measured"]["urgent"]
        self.assertEqual((urgent["waited"], urgent["exercised"]), (108, True))
        self.assertTrue(all(run["exercised"] for run in urgent["runs"]))
        # The receipt surfaces the answers beside his own dodge (M8).
        measured = result["measured"]
        self.assertEqual(measured["treatment"]["reaction"], dict(n=216, mean_ms=1250.0, median_ms=1250, p90_ms=1250))
        self.assertEqual(measured["reaction_basis"], "first move out (measured, one world tick)")
        self.assertEqual((measured["treatment"]["moving_at_start_share"], measured["moving_at_start_imbalance"]),
                         (0.0, False))
        self.assertEqual(measured["control"]["exit"]["median_ms"], 850)
        self.assertEqual(measured["treatment"]["tick_ms"], [20.0] * 3)
        self.assertEqual(measured["his_dodge_median_ms"], 1020)
        self.assertAlmostEqual(measured["treatment"]["realized_urgent_ms"], 500.0)
        self.assertAlmostEqual(measured["treatment"]["entries_per_exposure"], 0.0)
        self.assertAlmostEqual(measured["treatment"]["inside_ms_per_exposure"], 950.0)
        self.assertEqual(measured["treatment"]["combat_share"], [0.6] * 3)

    def test_codex_probe_29_hits_against_20_is_decided_by_the_budget_and_the_band(self):
        # Under 2321cc2a's rule hits were not judged at all, so 29 against 20 (1.45x) kept with nothing else said.
        # Now the hits are within the 2.0x budget, so the latency band decides.
        inside = self.judge(control=dict(hits=20), treatment=dict(hits=29, answers=[1200] * 72))
        self.assertEqual(inside["decision"], "keep", inside["problems"])
        slow = self.judge(control=dict(hits=20), treatment=dict(hits=29, answers=[1300] * 72))
        self.assertEqual(slow["decision"], "kill")
        self.assertTrue(any("median reaction" in k for k in slow["kill_reasons"]), slow["kill_reasons"])

    def test_the_hits_budget_is_two_times_the_control_and_replaces_the_shared_lines(self):
        # 35 against 20 (1.75x) trips the A/B's shared 1.5x line elsewhere; here it is the stated cost of reacting.
        self.assertEqual(self.judge(control=dict(hits=20), treatment=dict(hits=35, answers=[1200] * 72))["decision"],
                         "keep")
        self.assertEqual(self.judge(control=dict(hits=20), treatment=dict(hits=40, answers=[1200] * 72))["decision"],
                         "keep")
        over = self.judge(control=dict(hits=20), treatment=dict(hits=41, answers=[1200] * 72))
        self.assertEqual(over["decision"], "kill")
        self.assertTrue(any("human-reaction budget" in k for k in over["kill_reasons"]), over["kill_reasons"])
        self.assertFalse(any("over the line" in k for k in over["kill_reasons"]))
        # The floor: a control with no hits allows control + 0.1 per member-minute (4 hits over 40.5 member-minutes).
        self.assertEqual(self.judge(control=dict(hits=0), treatment=dict(hits=1, answers=[1200] * 72))["decision"],
                         "keep")

    def test_the_median_and_the_p90_lines(self):
        self.assertEqual(self.judge(treatment=dict(HUMAN, answers=[1250] * 72))["decision"], "keep")
        median = self.judge(treatment=dict(HUMAN, answers=[1251] * 72))
        self.assertEqual(median["decision"], "kill")
        # p90 (nearest rank over the pooled 216): 8 slow answers of 72 put it at 2500 ms; 6 leave it at 1000.
        tail = self.judge(treatment=dict(HUMAN, answers=[1000] * 64 + [2500] * 8))
        self.assertEqual(tail["decision"], "kill")
        self.assertTrue(any("p90 reaction" in k for k in tail["kill_reasons"]), tail["kill_reasons"])
        self.assertEqual(self.judge(treatment=dict(HUMAN, answers=[1000] * 66 + [2500] * 6))["decision"], "keep")

    def test_stayed_exposures_count_in_the_tail_at_the_clouds_life(self):
        result = self.judge(treatment=dict(HUMAN, answers=[900] * 64, stayed=8))
        self.assertEqual(result["decision"], "kill")
        self.assertEqual(result["measured"]["treatment"]["reaction"]["p90_ms"], humanizer.CLOUD_STAYED_MS)
        # One stayed exposure in 73 is under the case's 2% and leaves the tail alone.
        one = self.judge(treatment=dict(HUMAN, answers=[1200] * 72, stayed=1))
        self.assertEqual(one["decision"], "keep", one["problems"])

    def test_a_treatment_failing_its_own_case_is_a_hold(self):
        result = self.judge(treatment=dict(HUMAN, answers=[1000] * 70, stayed=2))
        self.assertEqual(result["decision"], "hold")
        self.assertTrue(any("stayed in a cloud" in m for m in result["misses"]))

    def test_every_treatment_run_must_be_exercised(self):
        # The review's probe (I4): one run with no urgent draw among two with 36 is not exercised, pooled or not.
        low = self.judge(treatment=HUMAN, by_pair={2: dict(lines=[minute(on=1, urgent_delays=0, urgent_skipped=40)])})
        self.assertEqual(low["decision"], "not_exercised")
        self.assertFalse(low["ok"])
        self.assertEqual([run["exercised"] for run in low["measured"]["urgent"]["runs"]], [True, False, True])
        self.assertTrue(any(n.startswith("not exercised: pair 2 waited 0 urgent delays") for n in low["notes"]),
                        low["notes"])
        narrow = self.judge(treatment=HUMAN, by_pair={3: dict(exposed=7)})
        self.assertEqual(narrow["decision"], "not_exercised")
        few = self.judge(treatment=HUMAN, treatment_lines=[minute(on=1, urgent_delays=29, urgent_ms=29 * 500)])
        self.assertEqual(few["decision"], "not_exercised")

    def test_a_control_that_failed_its_own_case_is_control_failed(self):
        # The review's probe (I5): a control whose members never leave against a slow treatment kept before.
        never = self.judge(control=dict(answers=[850] * 40, stayed=32, inside=7000),
                           treatment=dict(HUMAN, inside=7900))
        self.assertEqual(never["decision"], "control_failed")
        self.assertFalse(never["ok"])
        self.assertTrue(any(n.startswith("control_failed:") for n in never["notes"]), never["notes"])
        died = self.judge(control=dict(deaths=1), treatment=HUMAN)
        self.assertEqual(died["decision"], "control_failed")
        self.assertEqual(len(died["measured"]["control_failures"]), 3)
        # A kill still stands over a dirty baseline.
        both = self.judge(control=dict(deaths=1), treatment=dict(HUMAN, deaths=1))
        self.assertEqual(both["decision"], "kill")

    def test_kill_lines_stand_when_not_exercised(self):
        lines = [minute(on=1, urgent_delays=2, urgent_ms=1000)]
        death = self.judge(treatment=dict(HUMAN, deaths=1), treatment_lines=lines)
        self.assertEqual(death["decision"], "kill")
        slow = self.judge(treatment=dict(HUMAN, answers=[1600] * 72), treatment_lines=lines)
        self.assertEqual(slow["decision"], "kill")
        hits = self.judge(control=dict(hits=18), treatment=dict(HUMAN, hits=40), treatment_lines=lines)
        self.assertEqual(hits["decision"], "kill")

    def test_the_band_times_the_first_move_out_not_the_exit(self):
        # His 1.02 s is cue to first movement; the exit adds the walk to the edge. A treatment that starts moving out at
        # a 1.2 s median but leaves the reach at 2.4 s is inside the band (hits, deaths and the exit line permitting:
        # the control's members walk out too, here at 1.3 s).
        walk = self.judge(control=dict(answers=[1300] * 72, moves=[500] * 72),
                          treatment=dict(HUMAN, moves=[1200] * 72, answers=[2400] * 72))
        self.assertEqual(walk["decision"], "keep", walk["problems"])
        self.assertEqual(walk["measured"]["treatment"]["exit"]["median_ms"], 2400)
        self.assertEqual(walk["measured"]["treatment"]["first_move"]["median_ms"], 1200)
        self.assertEqual(walk["measured"]["exit_line_ms"], 2550)
        slow = self.judge(treatment=dict(HUMAN, moves=[1400] * 72, answers=[1600] * 72))
        self.assertEqual(slow["decision"], "kill")
        self.assertTrue(any("median reaction to a cloud (first move out" in k for k in slow["kill_reasons"]),
                        slow["kill_reasons"])

    def test_an_exit_held_past_one_human_reaction_kills_whatever_the_moves_say(self):
        # The re-review's N1: a move out at a fine median, but the exit far later than the control's.
        late = self.judge(treatment=dict(HUMAN, moves=[1000] * 72, answers=[3000] * 72))
        self.assertEqual(late["decision"], "kill")
        self.assertTrue(any("median exit from a cloud took 3000 ms" in k for k in late["kill_reasons"]),
                        late["kill_reasons"])
        # Exactly the control's median plus 1250 ms keeps; a millisecond more kills.
        edge = self.judge(treatment=dict(HUMAN, moves=[1000] * 72, answers=[850 + 1250] * 72))
        self.assertEqual(edge["decision"], "keep", edge["problems"])
        over = self.judge(treatment=dict(HUMAN, moves=[1000] * 72, answers=[850 + 1251] * 72))
        self.assertEqual(over["decision"], "kill")

    def test_a_failed_control_voids_the_relative_kills_but_not_the_absolute_ones(self):
        # Hits and the exit compare against the control: a control that failed its own case sets them aside.
        hits = self.judge(control=dict(hits=20, deaths=1), treatment=dict(HUMAN, hits=60))
        self.assertEqual(hits["decision"], "control_failed")
        self.assertTrue(any(n.startswith("set aside against a failed control: hits rose") for n in hits["notes"]),
                        hits["notes"])
        late = self.judge(control=dict(deaths=1), treatment=dict(HUMAN, answers=[3000] * 72, moves=[1000] * 72))
        self.assertEqual(late["decision"], "control_failed")
        # A treatment death, the band and the world-thread line still kill first.
        self.assertEqual(self.judge(control=dict(deaths=1), treatment=dict(HUMAN, hits=60, deaths=1))["decision"],
                         "kill")
        band = self.judge(control=dict(deaths=1), treatment=dict(HUMAN, moves=[1300] * 72))
        self.assertEqual(band["decision"], "kill")
        world = self.judge(control=dict(deaths=1), treatment=HUMAN,
                           treatment_lines=[minute(on=1, urgent_delays=36, urgent_ms=36 * 500, world_us=40000)])
        self.assertEqual(world["decision"], "kill")
        # With a clean control the same hits kill.
        self.assertEqual(self.judge(control=dict(hits=20), treatment=dict(HUMAN, hits=60))["decision"], "kill")

    def test_the_reaction_floor_is_exactly_30(self):
        # 10 reactions a run, one run with 9: 29 pooled is a hold; 30 keeps.
        short = self.judge(treatment=dict(HUMAN, moves=[1200] * 10, moving_at_start=62),
                           by_pair={2: dict(moves=[1200] * 9, moving_at_start=63)})
        self.assertEqual(short["measured"]["treatment"]["reaction"]["n"], 29)
        self.assertEqual(short["decision"], "hold")
        self.assertTrue(any("only 29 reactions" in m for m in short["misses"]), short["misses"])
        enough = self.judge(control=dict(moving_at_start=62, moves=[500] * 10),
                            treatment=dict(HUMAN, moves=[1200] * 10, moving_at_start=62))
        self.assertEqual(enough["measured"]["treatment"]["reaction"]["n"], 30)
        self.assertEqual(enough["decision"], "keep", enough["problems"])

    def test_a_moving_at_start_imbalance_is_flagged(self):
        # 62 of 72 exposures begun moving out in the treatment (86%) against none in the control.
        result = self.judge(treatment=dict(HUMAN, moves=[1200] * 10, moving_at_start=62))
        measured = result["measured"]
        self.assertAlmostEqual(measured["treatment"]["moving_at_start_share"], 62 / 72)
        self.assertEqual(measured["control"]["moving_at_start_share"], 0.0)
        self.assertTrue(measured["moving_at_start_imbalance"])
        self.assertTrue(any(n.startswith("moving_at_start imbalance:") for n in result["notes"]), result["notes"])

    def test_a_coarse_world_tick_falls_back_to_the_exit_estimate_and_says_so(self):
        # A run whose world tick is over 100 ms cannot time a first movement: the band reads the exit less the walk.
        coarse = self.judge(treatment=dict(HUMAN, moves=[1200] * 72, estimates=[1400] * 72),
                            by_pair={2: dict(tick_ms=150.0)})
        self.assertEqual(coarse["decision"], "kill")
        self.assertEqual(coarse["measured"]["reaction_basis"],
                         "exit less the walk to the edge at run speed (estimate)")
        self.assertTrue(any(n.startswith("the reaction is an estimate") for n in coarse["notes"]))
        fine = self.judge(treatment=dict(HUMAN, moves=[1200] * 72, estimates=[1400] * 72))
        self.assertEqual(fine["decision"], "keep", fine["problems"])

    def test_too_few_still_exposures_is_a_hold(self):
        result = self.judge(treatment=dict(HUMAN, moves=[1200] * 9, moving_at_start=63))
        self.assertEqual(result["decision"], "hold")
        self.assertTrue(any("reactions were measured" in m for m in result["misses"]), result["misses"])

    def test_no_measured_answer_is_a_hold_at_best(self):
        result = self.judge(treatment=dict(HUMAN, answers=[], exposed=9))
        self.assertNotEqual(result["decision"], "keep")

    def test_the_world_thread_budget_kills(self):
        lines = [minute(on=1, urgent_delays=36, urgent_ms=36 * 500, world_us=40000)]
        result = self.judge(treatment=HUMAN, treatment_lines=lines)
        self.assertEqual(result["decision"], "kill")
        self.assertTrue(any("world-thread work" in k for k in result["kill_reasons"]))

    def test_the_party_must_have_been_sampled(self):
        lines = [minute(on=1, urgent_delays=36, samples=0)]
        result = self.judge(treatment=HUMAN, treatment_lines=lines)
        self.assertEqual(result["decision"], "invalid")


def native_member(i, answers=(900,) * 8, stayed=0, lost=0, entries=0, started_inside=None, **movement):
    answers = list(answers)
    exposures = len(answers) + stayed + lost
    member = dict(slot=i, guid=100 + i, exposures=exposures, answered=len(answers), stayed=stayed, lost=lost, died=0,
                  clear=0, unstarted=0, started_inside=exposures if started_inside is None else started_inside,
                  entries=entries, answer_ms=sum(answers), answer_ms2=sum(a * a for a in answers), answers=answers,
                  inside_ms=950 * exposures, hits=2)
    member.update(movement)
    member.setdefault("still", 0)
    member.setdefault("moving_at_start", 0)
    member.setdefault("moved", member["started_inside"] - lost - member["still"] - member["moving_at_start"])
    member.setdefault("moves", [500] * member["moved"])
    member.setdefault("estimates", [600] * min(member["answered"], member["moved"] + member["still"]))
    return member


class CloudsMeasuresTest(unittest.TestCase):
    """clouds_measures, from a child's own native observation (M5)."""

    def child(self, members=None, deaths=(), observe=90000):
        members = members or [native_member(i) for i in range(9)]
        block = dict(rounds=8, placed=sum(m["exposures"] for m in members), missing=0, aura_seen=True, hits=18,
                     damage=36000, member_ticks=9000, combat_ticks=4500, dummy_ticks=3000, round_ms=10000,
                     life_ms=8000, members=members)
        return dict(observation=dict(clouds=block, observe_ms=observe, samples=observe // 20, deaths=list(deaths)),
                    plumbing_problems=[])

    def test_a_clean_run_reads_hits_answers_and_members(self):
        found = humanizer.clouds_measures(self.child())
        self.assertEqual(found["plumbing"], [])
        self.assertEqual((found["hits"], found["member_minutes"], found["deaths"]), (18, 13.5, 0))
        self.assertEqual((found["exposures"], found["exposed_members"], found["stayed"]), (72, 9, 0))
        self.assertEqual(len(found["answers"]), 72)
        self.assertEqual((found["combat_share"], found["dummy_share"]), (0.5, 3000 / 9000))
        self.assertEqual(found["cloud_members"][104], dict(inside_ms=950 * 8, exposures=8, answers=[900] * 8,
                                                           moves=[500] * 8, estimates=[600] * 8))
        self.assertEqual(found["outcome"], [])
        self.assertEqual((len(found["moves"]), found["moving_at_start"], found["tick_ms"]), (72, 0, 20.0))

    def test_still_and_unanswered_exposures_enter_the_reactions_at_the_clouds_life(self):
        members = [native_member(i) for i in range(9)]
        members[3] = native_member(3, (900,) * 7, stayed=1, moved=6, still=1, moving_at_start=1, moves=[500] * 6,
                                   estimates=[600] * 6)
        found = humanizer.clouds_measures(self.child(members))
        m = found["cloud_members"][103]
        self.assertEqual(m["moves"], [500] * 6 + [humanizer.CLOUD_STAYED_MS])
        # 7 exposures begun still (6 moved, 1 still), 6 with an exit estimate: the seventh has none.
        self.assertEqual(m["estimates"], [600] * 6 + [humanizer.CLOUD_STAYED_MS])
        self.assertEqual(found["moving_at_start"], 1)

    def test_stayed_members_enter_the_answers_at_the_clouds_life_and_the_outcome_over_the_share(self):
        members = [native_member(i) for i in range(9)]
        members[2] = native_member(2, (900,) * 6, stayed=2, entries=3)
        found = humanizer.clouds_measures(self.child(members))
        self.assertEqual(found["stayed"], 2)
        self.assertEqual(found["entries"], 3)
        self.assertEqual(found["cloud_members"][102]["answers"], [900] * 6 + [humanizer.CLOUD_STAYED_MS] * 2)
        self.assertTrue(found["outcome"] and "2 of 72" in found["outcome"][0], found["outcome"])

    def test_a_lost_cloud_is_no_exposure_and_a_broken_block_is_plumbing(self):
        members = [native_member(i) for i in range(9)]
        members[0] = native_member(0, (900,) * 7, lost=1)
        found = humanizer.clouds_measures(self.child(members))
        self.assertEqual((found["exposures"], found["cloud_members"][100]["exposures"]), (71, 7))
        broken = self.child()
        broken["observation"]["clouds"]["placed"] = 70
        self.assertEqual(humanizer.clouds_measures(broken)["plumbing"], ["no cloud, time or death receipt"])


def clouds_profile_runs(pairs=3, *, control=None, treatment=None, urgents=10, treatment_spread=400.0,
                        treatment_lines=None, by_pair=None):
    """The profiles flip on poison-clouds: both sides' minute and member lines (urgent draws for every member, the
    treatment's spread between members) and each run's cloud receipts. `by_pair` maps a pair to its treatment's own
    changes (summary keys, `urgents` or `lines`)."""
    out = []
    for pair in range(1, pairs + 1):
        for side in humanizer.order(pair):
            treated = side == "treatment"
            changes = dict((treatment if treated else control) or {})
            lines = treatment_lines if treated else None
            pair_urgents = urgents
            if treated and by_pair and pair in by_pair:
                changes.update(by_pair[pair])
                pair_urgents = changes.pop("urgents", urgents)
                lines = changes.pop("lines", lines)
            lines = lines or profile_lines(side, pair, spread_sd=treatment_spread if treated else 0.0, follows=0,
                                           urgents=pair_urgents)
            r = profile_record(side, pair, lines=lines)
            r.update(clouds_child_summary(**changes))
            out.append(r)
    return out


class CloudsProfilesVerdictTest(unittest.TestCase):
    """poison-clouds with --flip profiles (PM ruling R-B): relative to the humanizer alone (hits within 1.2x, time
    inside paired by member within 250 ms, no death), the slowest member's median first step within 1.5 s, the urgent
    spread, control_failed and not_exercised per run."""

    def judge(self, **kw):
        return humanizer.verdict("poison-clouds", clouds_profile_runs(**kw), pairs=3, flip="profiles")

    def test_a_visible_urgent_spread_with_safe_time_inside_is_kept_for_the_urgent_path(self):
        result = self.judge(treatment=dict(inside=1100), control=dict(inside=950))
        self.assertEqual(result["decision"], "keep", result["problems"])
        measured = result["measured"]
        self.assertIn("urgent", measured["scope"])
        self.assertTrue(measured["success"]["urgent_spread"]["met"])
        self.assertEqual([run["members_drew"] for run in measured["urgent"]["runs"]], [24, 24, 24])
        self.assertNotIn("members_waited", measured["urgent"]["runs"][0])
        self.assertAlmostEqual(measured["inside_paired"]["mean_rise_ms"], 150.0)
        self.assertEqual([r["members"] for r in measured["inside_paired"]["pairs"]], [9, 9, 9])
        self.assertEqual(measured["worst_member"]["median_ms"], 850)
        self.assertTrue(any("follow spread is not judged here" in n for n in result["notes"]))

    def test_no_urgent_spread_is_a_hold(self):
        result = self.judge(treatment_spread=0.0)
        self.assertEqual(result["decision"], "hold")
        self.assertTrue(any(m.startswith("urgent_spread:") for m in result["misses"]))

    def test_time_inside_is_paired_by_member_and_kills_only_when_most_pairs_agree(self):
        every = self.judge(treatment=dict(inside=950 + 251), control=dict(inside=950))
        self.assertEqual(every["decision"], "kill")
        self.assertTrue(any("250 ms tolerance in 3 of 3 pairs" in k for k in every["kill_reasons"]),
                        every["kill_reasons"])
        # A mean over the line from one pair (600, 100, 100 ms: 267 on average) is a miss to look at (M6).
        one = self.judge(treatment=dict(inside=1050), control=dict(inside=950), by_pair={1: dict(inside=1550)})
        self.assertEqual(one["decision"], "hold")
        self.assertTrue(any("only 1 of 3 pairs agree" in m for m in one["misses"]), one["misses"])
        # A member the control never measured is not paired: its time inside does not count.
        extra = cloud_members([850] * 72, inside=1000)
        extra[999] = dict(inside_ms=9000, exposures=1, answers=[850])
        paired = self.judge(treatment=dict(members=extra), control=dict(inside=950))
        self.assertEqual(paired["decision"], "keep", paired["problems"])
        self.assertAlmostEqual(paired["measured"]["inside_paired"]["mean_rise_ms"], 50.0)

    def test_the_slowest_member_has_an_absolute_band(self):
        slow = [1600 if n % 9 == 0 else 1000 for n in range(72)]
        result = self.judge(treatment=dict(answers=slow))
        self.assertEqual(result["decision"], "kill")
        self.assertTrue(any(k.startswith("member 100's median reaction to a cloud") for k in result["kill_reasons"]),
                        result["kill_reasons"])
        self.assertEqual(result["measured"]["worst_member"],
                         dict(guid=100, median_ms=1600, n=24, control_median_ms=850, control_n=24, rise_ms=750,
                              judged="both lines", kill=True, line_ms=1500, rise_line_ms=250,
                              basis="first move out (measured, one world tick)"))
        self.assertEqual(result["measured"]["members_over_line"],
                         [dict(guid=100, median_ms=1600, n=24, control_median_ms=850, control_n=24, rise_ms=750,
                               judged="both lines", kill=True)])
        edge = [1500 if n % 9 == 0 else 1000 for n in range(72)]
        self.assertEqual(self.judge(treatment=dict(answers=edge))["decision"], "keep")
        # The band times the first movement: a member moving at 1.4 s but out of the reach at 2.6 s is inside it.
        walk = self.judge(treatment=dict(answers=[2600 if n % 9 == 0 else 1000 for n in range(72)],
                                         moves=[1400 if n % 9 == 0 else 800 for n in range(72)]))
        self.assertEqual(walk["decision"], "keep", walk["problems"])
        self.assertEqual(walk["measured"]["worst_member"]["median_ms"], 1400)
        self.assertEqual(walk["measured"]["members_over_line"], [])

    def test_a_member_is_set_against_its_own_control(self):
        """PM ruling 2026-12-15, pre-registered: a member kills only when its treatment median is over 1500 ms AND
        over its own control median by more than 250 ms."""
        def one(slow, fill=1000):
            return [slow if n % 9 == 0 else fill for n in range(72)]
        # As slow without its profile (control 1580, treatment 1586) is no kill, and the receipt shows both medians.
        same = self.judge(treatment=dict(answers=one(1586)), control=dict(answers=one(1580, 850)))
        self.assertEqual(same["decision"], "keep", same["problems"])
        worst = same["measured"]["worst_member"]
        self.assertEqual((worst["guid"], worst["median_ms"], worst["control_median_ms"], worst["rise_ms"]),
                         (100, 1586, 1580, 6))
        self.assertTrue(any("1586 ms" in n and "1580 ms" in n for n in same["notes"]), same["notes"])
        # Treatment 1800 against its control's 1400: over the band and 400 ms over its own control, a kill naming both.
        slower = self.judge(treatment=dict(answers=one(1800)), control=dict(answers=one(1400, 850)))
        self.assertEqual(slower["decision"], "kill")
        reason = next(k for k in slower["kill_reasons"] if "median reaction to a cloud" in k)
        self.assertIn("1800 ms", reason)
        self.assertIn("1400 ms", reason)
        # Treatment 1400 against 1000: 400 ms slower, but under the 1500 ms band.
        under = self.judge(treatment=dict(answers=one(1400)), control=dict(answers=one(1000, 850)))
        self.assertEqual(under["decision"], "keep", under["problems"])
        # Both lines are strict: over 1500 by exactly 250 more than its control is no kill.
        edge = self.judge(treatment=dict(answers=one(1750)), control=dict(answers=one(1500, 850)))
        self.assertEqual(edge["decision"], "keep", edge["problems"])
        self.assertEqual(edge["measured"]["worst_member"]["rise_ms"], 250)

    def test_every_member_is_judged_not_only_the_slowest(self):
        # The 1214d receipt's medians (guids 2-8, 10, 11 as 100-108; guid 8 is 106): only guid 8 is over 1500, as slow
        # without its profile, so no kill; the receipt lists it with both medians and both n.
        guids = (2, 3, 4, 5, 6, 7, 8, 10, 11)
        treated = dict(zip(guids, (752, 892, 890, 880, 1038, 1262, 1586, 859, 1062)))
        control = dict(zip(guids, (755, 957, 1006, 848, 952, 1117, 1580, 941, 942)))
        shape = self.judge(treatment=dict(members=cloud_member_set({100 + i: treated[g] for i, g in enumerate(guids)})),
                           control=dict(members=cloud_member_set({100 + i: control[g] for i, g in enumerate(guids)})))
        self.assertEqual(shape["decision"], "keep", shape["problems"])
        self.assertEqual(shape["measured"]["members_over_line"],
                         [dict(guid=106, median_ms=1586, n=24, control_median_ms=1580, control_n=24, rise_ms=6,
                               judged="both lines", kill=False)])
        # The second-slowest member at 1600 against its control's 1300 kills, though the slowest (1700 against 1650)
        # does not.
        two = self.judge(treatment=dict(members=cloud_member_set({100: 1700, 101: 1600}, fill=1000)),
                         control=dict(members=cloud_member_set({100: 1650, 101: 1300})))
        self.assertEqual(two["decision"], "kill")
        reasons = [k for k in two["kill_reasons"] if "median reaction to a cloud" in k]
        self.assertEqual(len(reasons), 1, two["kill_reasons"])
        self.assertTrue(reasons[0].startswith("member 101's"), reasons)
        self.assertIn("1300 ms", reasons[0])
        self.assertEqual([(m["guid"], m["kill"]) for m in two["measured"]["members_over_line"]],
                         [(100, False), (101, True)])
        self.assertEqual(two["measured"]["worst_member"]["guid"], 100)

    def test_a_member_with_few_reactions_on_a_side(self):
        # Treatment n 4 (2 in each of two runs) at 2000 ms: not judged, and the receipt notes it.
        four = self.judge(treatment=dict(members=cloud_member_set({108: [2000, 2000]}, fill=1000)),
                          by_pair={3: dict(members=cloud_member_set({108: []}, fill=1000))})
        self.assertEqual(four["decision"], "keep", four["problems"])
        self.assertEqual(four["measured"]["members_over_line"], [])
        self.assertTrue(any(n.startswith("member 108 gave 4 reactions") and "not judged" in n for n in four["notes"]),
                        four["notes"])
        # Control n 3 against treatment 1600 (n 20: 7, 7 and 6): judged on the 1500 ms line alone, a kill, and noted,
        # although 1600 is within 250 ms of those 3 (1550).
        few = self.judge(treatment=dict(members=cloud_member_set({100: [1600] * 7}, fill=1000)),
                         by_pair={3: dict(members=cloud_member_set({100: [1600] * 6}, fill=1000))},
                         control=dict(members=cloud_member_set({100: [1550]})))
        self.assertEqual(few["decision"], "kill")
        self.assertEqual(few["measured"]["members_over_line"],
                         [dict(guid=100, median_ms=1600, n=20, control_median_ms=1550, control_n=3, rise_ms=50,
                               judged="band alone", kill=True)])
        self.assertTrue(any(k.startswith("member 100's") and "line alone" in k for k in few["kill_reasons"]),
                        few["kill_reasons"])
        self.assertTrue(any(n.startswith("member 100's control gave 3 reactions") and "1500 ms line alone" in n
                            for n in few["notes"]), few["notes"])
        # A member the control never timed (n 0), likewise: 1600 kills, 1400 is kept, and both are noted.
        alone = cloud_member_set({})
        del alone[100]
        slow = self.judge(treatment=dict(answers=[1600 if n % 9 == 0 else 1000 for n in range(72)]),
                          control=dict(members=alone))
        self.assertEqual(slow["decision"], "kill")
        worst = slow["measured"]["worst_member"]
        self.assertEqual((worst["guid"], worst["median_ms"], worst["control_median_ms"], worst["control_n"],
                          worst["rise_ms"], worst["judged"]), (100, 1600, None, 0, None, "band alone"))
        self.assertTrue(any("control gave 0 reactions" in n and "1500 ms line alone" in n for n in slow["notes"]),
                        slow["notes"])
        fine = self.judge(treatment=dict(answers=[1400 if n % 9 == 0 else 1000 for n in range(72)]),
                          control=dict(members=alone))
        self.assertEqual(fine["decision"], "keep", fine["problems"])
        self.assertTrue(any("1500 ms line alone" in n for n in fine["notes"]), fine["notes"])

    def test_a_member_the_treatment_never_timed_is_noted_not_judged(self):
        only = cloud_member_set({})
        del only[108]
        result = self.judge(treatment=dict(members=only))
        self.assertEqual(result["decision"], "keep", result["problems"])
        self.assertIn("member 108 gave 24 reactions to a cloud in the control and none in the treatment: not judged",
                      result["notes"])

    def test_a_failed_control_s_medians_are_flagged_where_they_spare_a_member(self):
        # A control that failed its own case can carry stayed exposures at the cloud's life in a member's median, so a
        # member over the band within 250 ms of it may be spared by an inflated median. Never a false keep (the decision
        # is control_failed), but the receipt says so for each member it spared.
        spared = self.judge(treatment=dict(members=cloud_member_set({100: 1700})),
                            control=dict(deaths=1, members=cloud_member_set({100: 1600})))
        self.assertEqual(spared["decision"], "control_failed")
        self.assertTrue(any(n.startswith("member 100's control median of 1600 ms comes from a control that failed its "
                                         "own case") for n in spared["notes"]), spared["notes"])
        clean = self.judge(treatment=dict(members=cloud_member_set({100: 1700})),
                           control=dict(members=cloud_member_set({100: 1600})))
        self.assertFalse(any("failed its own case" in n for n in clean["notes"]), clean["notes"])

    def test_hits_stay_relative_to_the_humanizer_alone(self):
        self.assertEqual(self.judge(control=dict(hits=18), treatment=dict(hits=21))["decision"], "keep")
        over = self.judge(control=dict(hits=18), treatment=dict(hits=22))
        self.assertEqual(over["decision"], "hold")
        self.assertTrue(any(m.startswith("hits:") for m in over["misses"]), over["misses"])
        # The Codex probe: 29 hits against 20 (1.45x) is never a keep on the profiles flip.
        probe = self.judge(control=dict(hits=20), treatment=dict(hits=29))
        self.assertEqual(probe["decision"], "hold")
        # Over the A/B's shared 1.5x line it kills, as on every other case.
        self.assertEqual(self.judge(control=dict(hits=20), treatment=dict(hits=31))["decision"], "kill")

    def test_a_treatment_death_kills_and_a_control_death_is_control_failed(self):
        self.assertEqual(self.judge(treatment=dict(deaths=1))["decision"], "kill")
        failed = self.judge(control=dict(deaths=1))
        self.assertEqual(failed["decision"], "control_failed")
        self.assertFalse(failed["ok"])

    def test_a_failed_control_voids_the_relative_kills_but_not_the_absolute_ones(self):
        # Hits over the shared line and paired time inside compare against the control: set aside when it failed.
        hits = self.judge(control=dict(hits=20, deaths=1), treatment=dict(hits=31))
        self.assertEqual(hits["decision"], "control_failed")
        self.assertTrue(any(n.startswith("set aside against a failed control: hits rose") for n in hits["notes"]))
        inside = self.judge(control=dict(inside=950, deaths=1), treatment=dict(inside=950 + 300))
        self.assertEqual(inside["decision"], "control_failed")
        # The slowest member's band and a treatment death still kill first.
        slow = self.judge(control=dict(deaths=1), treatment=dict(answers=[1600 if n % 9 == 0 else 1000
                                                                           for n in range(72)]))
        self.assertEqual(slow["decision"], "kill")
        self.assertEqual(self.judge(control=dict(deaths=1), treatment=dict(deaths=1))["decision"], "kill")

    def test_every_treatment_run_must_be_exercised_by_its_own_members(self):
        low = self.judge(by_pair={2: dict(urgents=0)})
        self.assertEqual(low["decision"], "not_exercised")
        self.assertEqual([run["exercised"] for run in low["measured"]["urgent"]["runs"]], [True, False, True])
        # Plenty of waits in the minute line, but only 7 members drew in their own lines in one run.
        seven = profile_lines("treatment", 3, spread_sd=400.0, follows=0, urgents=10, members=7,
                              urgent_delays=240)
        narrow = self.judge(by_pair={3: dict(lines=seven)})
        self.assertEqual(narrow["decision"], "not_exercised")
        self.assertEqual(narrow["measured"]["urgent"]["runs"][2]["members_drew"], 7)

    def test_without_urgent_waits_it_is_not_exercised(self):
        result = self.judge(urgents=0)
        self.assertEqual(result["decision"], "not_exercised")
        self.assertTrue(any(n.startswith("not exercised:") for n in result["notes"]))


def follow_native(starts=(600,) * 72, still=0, moving=0, windows=(10250,) * 8):
    """The native follow block of a run from BEFORE the instrument fix (no fall-behind records): 8 legs of 9 members.
    The moved starts (ms from his set-out) are dealt round the members in order, then each member's still starts, then
    its moving ones (untimed), so every member has 8 starts."""
    rows = [dict(moves=[], still=0, moving=0) for _ in range(9)]
    for i, ms in enumerate(starts):
        rows[i % 9]["moves"].append(ms)
    for i in range(still):
        rows[(len(starts) + i) % 9]["still"] += 1
    for i in range(moving):
        rows[(len(starts) + still + i) % 9]["moving"] += 1
    assert all(len(r["moves"]) + r["still"] + r["moving"] == 8 for r in rows), "8 starts a member"
    members = [dict(slot=i, guid=100 + i, starts=8, moved=len(r["moves"]), still=r["still"], moving=r["moving"],
                    lost=0, open=False, moves=r["moves"]) for i, r in enumerate(rows)]
    return dict(legs=8, planned=8, leg_walk_ms=[2200] * 8, leg_window_ms=list(windows), stop_ms=8000,
                member_ticks=9000, combat_ticks=0, members=members)


FALL_MS, WINDOW_MS = 430, 10250


def start(leg, own=150, *, end="moved", fall=FALL_MS, busy=0, hold=0, casts=(), carried=False):
    """One closed start in the fall-behind format: the member's spot passed the stop `fall` ms after his set-out and it
    moved `own` ms later (still: never, to the leg's close; arrived: its spot came back inside; moving: still walking
    in when he set out, untimed; `carried`: still beyond the stop when he set out, so its fall-behind is 0). As a world
    tick sees it: `busy` from its fall-behind through its hold, `hold` only in its hold, the last busy tick one tick
    (50 ms) before the move, free on the move's own tick."""
    fall = 0 if carried else (-1 if end == "arrived" else fall)
    setout = dict(moved=max(fall, 0) + own, still=WINDOW_MS, arrived=WINDOW_MS, moving=0, lost=WINDOW_MS)[end]
    kinds = busy | hold
    if kinds and (end == "moving" or (end == "moved" and own < 50)):
        raise ValueError("a busy start needs a hold: its last busy tick comes at least one tick (50 ms) before its "
                         "move")
    return dict(leg=leg, end=end, setout_ms=setout, fall_ms=-1 if end == "moving" else fall, carried=carried,
                busy_fall=busy, busy_hold=kinds, busy_last_ms=max(fall, setout - 50) if kinds else -1,
                casts=[dict(spell=s, at_ms=a) for s, a in casts], cast_count=len(casts))


def fb_native(own=150, changes=None, timed=None):
    """A run's native follow block in the fall-behind format: 9 members (guid 100 + slot) x 8 legs, every start moving
    `own` ms after its fall-behind, `changes[(slot, leg)]` in place of the default start, and, with `timed`, only the
    first `timed` starts (leg by leg, slot by slot) from rest: the rest were still walking in (moving)."""
    members = []
    for slot in range(9):
        records = []
        for leg in range(8):
            record = (changes or {}).get((slot, leg)) or start(leg, own)
            if timed is not None and leg * 9 + slot >= timed:
                record = start(leg, end="moving")
            records.append(dict(record, leg=leg))
        ends = {e: sum(1 for r in records if r["end"] == e) for e in ("moved", "still", "arrived", "moving", "lost")}
        members.append(dict(slot=slot, guid=100 + slot, starts=8, open=False,
                            moves=[r["setout_ms"] for r in records if r["end"] == "moved"], records=records, **ends))
    return dict(legs=8, planned=8, leg_walk_ms=[2200] * 8, leg_window_ms=[WINDOW_MS] * 8, stop_ms=8000,
                member_ticks=9000, combat_ticks=0, members=members)


def follow_child(native):
    return dict(observation=dict(observe_ms=90000, samples=1800, poison_hit_events=0, deaths=[], follow=native))


SALTS = (11, 22, 33)


def follow_runs(pairs=3, *, control=None, treatment=None, by_pair=None, delays=72, draw_ms=1500, salts=SALTS,
                echo=None, lines=None, legacy=False):
    """poison-follow pairs in the fall-behind format. Each run's native block is fb_native(**control) or
    fb_native(**treatment) (control: 150 ms from fall-behind; treatment: 1350), a treatment's own in `by_pair[pair]`;
    the treatment's minute line draws `delays` follow delays of `draw_ms` (`by_pair[pair]` may set them too, and
    `lines` replaces the treatment's lines). Each pair runs on `salts[pair - 1]`, staged on both arms, and each run's
    log echoes it (`echo[(pair, side)]` echoes another value, None none). `legacy`: blocks from before the fix."""
    control = dict(own=150) if control is None else control
    treatment = dict(own=1350) if treatment is None else treatment
    out = []
    for pair in range(1, pairs + 1):
        for side in humanizer.order(pair):
            treated = side == "treatment"
            own = dict((by_pair or {}).get(pair, {})) if treated else {}
            drawn, ms = own.pop("delays", delays), own.pop("draw_ms", draw_ms)
            kwargs = dict(treatment if treated else control, **own)
            native = follow_native(**kwargs) if legacy else fb_native(**kwargs)
            salt = salts[pair - 1] if salts is not None else None
            said = (echo or {}).get((pair, side), salt)
            text = (lines if treated and lines is not None
                    else [minute(on=int(treated), follow_delays=drawn if treated else 0,
                                 follow_ms=ms * drawn if treated else 0)])
            text = list(text) + ([f"mod-leeroy humanizer_seed salt={said}"] if said is not None else [])
            r = record(side, pair, case="poison-follow", lines=text)
            measures = humanizer.follow_measures(follow_child(native))
            assert not measures.pop("plumbing")
            r.update(measures)
            if salt is not None:
                r["seed_salt"] = salt
            out.append(r)
    return out


class FollowMeasuresTest(unittest.TestCase):
    def test_a_run_reads_each_start_from_its_own_fall_behind(self):
        native = fb_native(own=400, changes={(1, 3): start(3, end="still", busy=3),
                                             (2, 5): start(5, end="arrived")})
        found = humanizer.follow_measures(follow_child(native))
        self.assertEqual(found["plumbing"], [])
        self.assertEqual((found["hits"], found["member_minutes"], found["deaths"]), (0, 13.5, 0))
        self.assertEqual((found["follow_format"], found["follow_arrived"], found["follow_still"]),
                         ("fall_behind", 1, 1))
        # 70 moved and 1 never moved, each timed from its own fall-behind, over all 9 members.
        self.assertEqual((found["follow_own_timed"], found["follow_members_own_timed"]), (71, 9))
        records = found["follow_records"]
        self.assertEqual(len(records), 72)
        tank = next(r for r in records if r["guid"] == 101 and r["leg"] == 3)
        self.assertEqual((tank["own_ms"], tank["busy"]), (WINDOW_MS - FALL_MS, True))
        # The set-out timing stays beside it: 830 ms from his set-out for the default starts.
        self.assertEqual(found["follow_moves"][:2], [830, 830])
        self.assertAlmostEqual(found["tick_ms"], 50.0)

    def test_a_run_from_before_the_fix_has_no_start_timed_from_fall_behind(self):
        found = humanizer.follow_measures(follow_child(follow_native(starts=(400,) * 63, still=9)))
        self.assertEqual((found["follow_format"], found["follow_own_timed"], found["follow_members_own_timed"]),
                         ("setout", 0, 0))
        self.assertEqual((found["follow_moves"], found["follow_still"], found["follow_timed"]), ([400] * 63, 9, 72))
        self.assertIsNone(found["follow_arrived"])

    def test_a_broken_block_is_plumbing(self):
        broken = follow_child(fb_native())
        broken["observation"]["follow"]["members"] = broken["observation"]["follow"]["members"][:8]
        broken["plumbing_problems"] = ["x"]
        found = humanizer.follow_measures(broken)
        self.assertEqual(found["plumbing"], ["x", "no follow, time, hit or death receipt"])
        self.assertIsNone(found["follow_moves"])


class FollowVerdictTest(unittest.TestCase):
    """poison-follow's lines as the PM pre-registered them after 1215b (PM log, 08:3x fix-follow-tail returned
    MEASUREMENT), every start timed from the member's own fall-behind: not_exercised unless every treatment run drew 30
    follow delays and timed 30 starts from fall-behind over 8 members, and the pairs ran on distinct salts; K1 the mean
    draw 1250-1750 ms over 100 draws; K2 over 1% of the treatment's non-busy starts past 4000 + the control's non-busy
    p90 + the member's AI update (100 + guid % 201) + a tick; K3 the never-moved share (arrived out, busy in) over the
    control's by more than a point; K4 the shared hits, deaths and cost; keep the median shift 800-1600 ms."""

    def judge(self, pairs=3, **kw):
        return humanizer.verdict("poison-follow", follow_runs(pairs, **kw), pairs=pairs)

    def test_a_treatment_that_holds_each_start_by_its_draw_is_kept(self):
        result = self.judge()
        self.assertEqual(result["decision"], "keep", result["problems"])
        follow = result["measured"]["follow"]
        self.assertEqual((follow["control"]["starts"]["median_ms"], follow["treatment"]["starts"]["median_ms"]),
                         (150, 1350))
        self.assertEqual(follow["median_shift_ms"], 1200)
        # The set-out timing is kept beside it, reported, not judged.
        self.assertEqual((follow["control"]["setout"]["median_ms"], follow["treatment"]["setout"]["median_ms"]),
                         (580, 1780))
        self.assertEqual(follow["setout_median_shift_ms"], 1200)
        self.assertEqual((follow["treatment"]["follow_delays"], follow["treatment"]["mean_follow_draw_ms"]),
                         (216, 1500))
        self.assertTrue(follow["exercised"])
        self.assertTrue(any("stacking, herd and facing are reported, not judged" in n for n in result["notes"]))
        self.assertIn("follow start from fall-behind: control 150 ms, treatment 1350 ms (shift 1200 ms), 216 follow "
                      "delays (mean draw 1500 ms)", humanizer.summary_line(dict(result, case="poison-follow", out="o")))

    def test_the_receipt_shows_each_pair_s_salt(self):
        follow = self.judge()["measured"]["follow"]
        self.assertEqual(follow["salts"], [dict(pair=p, salt=v, echoed=dict(control=[v], treatment=[v]))
                                           for p, v in ((1, 11), (2, 22), (3, 33))])
        self.assertTrue(follow["independent_pairs"])

    def test_the_shift_band_is_800_to_1600_ms(self):
        for shift, decision in ((799, "hold"), (800, "keep"), (1600, "keep"), (1601, "kill")):
            result = self.judge(treatment=dict(own=150 + shift))
            self.assertEqual(result["decision"], decision, (shift, result["problems"]))
        under = self.judge(treatment=dict(own=949))
        self.assertIn("follow delay shifts starts by less than the designed draw: 799 ms from fall-behind "
                      "(800-1600 ms)", under["misses"])
        over = self.judge(treatment=dict(own=1751))
        self.assertIn("followers start later than the designed draw: 1601 ms from fall-behind (800-1600 ms)",
                      over["kill_reasons"])

    def test_every_treatment_run_must_draw_thirty_delays_and_time_thirty_starts_from_fall_behind(self):
        self.assertEqual(self.judge(by_pair={2: dict(delays=29)})["decision"], "not_exercised")
        self.assertEqual(self.judge(by_pair={2: dict(delays=30)})["decision"], "keep")
        short = self.judge(by_pair={2: dict(timed=29)})
        self.assertEqual(short["decision"], "not_exercised", short["problems"])
        self.assertTrue(any("pair 2" in n and "timed 29 starts from fall-behind" in n for n in short["notes"]),
                        short["notes"])
        self.assertEqual(self.judge(by_pair={2: dict(timed=30)})["decision"], "keep")
        # A move whose spot never passed the stop is no follow start: it is not timed from a fall-behind.
        early = {(slot, leg): start(leg, own=90, fall=-1) for slot in range(9) for leg in range(8)
                 if leg * 9 + slot >= 29}
        self.assertEqual(self.judge(by_pair={2: dict(changes=early)})["decision"], "not_exercised")

    def test_eight_members_timed_from_fall_behind_is_the_floor(self):
        arrived = lambda slots: {(s, leg): start(leg, end="arrived") for s in slots for leg in range(8)}
        seven = self.judge(by_pair={2: dict(changes=arrived((7, 8)))})
        self.assertEqual(seven["decision"], "not_exercised", seven["problems"])
        self.assertTrue(any("over 7 members" in n for n in seven["notes"]), seven["notes"])
        self.assertEqual(self.judge(by_pair={2: dict(changes=arrived((8,)))})["decision"], "keep")

    def test_pairs_not_run_on_distinct_salts_are_not_exercised(self):
        same = self.judge(salts=(11, 11, 33))
        self.assertEqual(same["decision"], "not_exercised", same["problems"])
        self.assertTrue(any("distinct seed salts" in n for n in same["notes"]), same["notes"])
        self.assertFalse(same["measured"]["follow"]["independent_pairs"])
        # A run whose world never said its salt (a build without it), or said another, did not run on it.
        for echo in ({(2, "treatment"): None}, {(3, "control"): 34}):
            result = self.judge(echo=echo)
            self.assertEqual(result["decision"], "not_exercised", (echo, result["problems"]))
        self.assertEqual(self.judge(salts=None)["decision"], "not_exercised")

    def test_k1_the_mean_draw_is_judged_over_a_hundred_draws(self):
        few = self.judge(delays=33, draw_ms=1000)
        self.assertEqual(few["decision"], "hold")
        self.assertTrue(any(m.startswith("too few draws to check the follow draw") for m in few["misses"]))
        for draw, decision in ((1249, "kill"), (1250, "keep"), (1750, "keep"), (1751, "kill")):
            result = self.judge(by_pair={1: dict(delays=34, draw_ms=draw), 2: dict(delays=33, draw_ms=draw),
                                         3: dict(delays=33, draw_ms=draw)})
            self.assertEqual(result["decision"], decision, (draw, result["problems"]))
        self.assertTrue(any("mean follow draw" in k for k in self.judge(draw_ms=1000)["kill_reasons"]))

    def test_k2_more_than_one_percent_of_the_non_busy_starts_past_the_member_s_own_line(self):
        # 216 non-busy treatment starts; slot 0 (guid 100) has the line 4000 + the control's p90 (150) + its AI update
        # (100 + 100 % 201 = 200) + one tick (50) = 4400 ms.
        late = lambda n, own=4401, slot=0: dict(changes={(slot, leg): start(leg, own) for leg in range(n)})
        two = self.judge(by_pair={1: late(2)})
        self.assertEqual(two["decision"], "keep", two["problems"])
        k2 = two["measured"]["follow"]["k2"]
        self.assertEqual((k2["base_line_ms"], k2["late"], k2["starts"]), (4200, 2, 216))
        three = self.judge(by_pair={1: late(3)})
        self.assertEqual(three["decision"], "kill")
        self.assertTrue(any("outlived its draw" in k and "3 of 216" in k for k in three["kill_reasons"]),
                        three["kill_reasons"])
        self.assertEqual(self.judge(by_pair={1: late(3, own=4400)})["decision"], "keep")
        # The member's own AI update: guid 108's line is 4408, so 4405 is late for guid 100 but not for it.
        self.assertEqual(self.judge(by_pair={1: late(3, own=4405, slot=0)})["decision"], "kill")
        self.assertEqual(self.judge(by_pair={1: late(3, own=4405, slot=8)})["decision"], "keep")
        # A never-moved start has no first move: it is not K2's (K3, relative to the control, reads it).
        still = self.judge(by_pair={1: dict(changes={(0, leg): start(leg, end="still") for leg in range(3)})})
        self.assertFalse(any("outlived its draw" in k for k in still["kill_reasons"]), still["kill_reasons"])
        self.assertEqual(still["measured"]["follow"]["k2"]["starts"], 213)
        self.assertTrue(any("never followed" in k for k in still["kill_reasons"]), still["kill_reasons"])

    def test_the_same_never_moved_share_on_both_sides_kills_neither_k2_nor_k3(self):
        stills = {(slot, 0): start(0, end="still") for slot in range(3)}
        result = self.judge(control=dict(changes=stills), treatment=dict(own=1350, changes=stills))
        self.assertEqual(result["decision"], "keep", result["problems"])
        k2 = result["measured"]["follow"]["k2"]
        self.assertEqual((k2["late"], k2["starts"], k2["control_p90_ms"]), (0, 207, 150))

    def test_k2_sets_aside_starts_busy_at_their_fall_behind(self):
        # Already seated and drinking when its spot passed the stop: the late start is not the hold's doing. Out of K2,
        # reported per side.
        busy = dict(changes={(0, leg): start(leg, 7000, busy=poison.BUSY_SEATED | poison.BUSY_DRINKING)
                             for leg in range(6)})
        result = self.judge(by_pair={1: busy})
        self.assertEqual(result["decision"], "keep", result["problems"])
        follow = result["measured"]["follow"]
        self.assertEqual((follow["treatment"]["busy"]["starts"], follow["k2"]["starts"]), (6, 210))
        self.assertEqual((follow["treatment"]["busy"]["at_fall"], follow["treatment"]["busy"]["in_hold"]), (6, 0))
        self.assertEqual(follow["treatment"]["busy"]["kinds"], dict(seated=6, drinking=6, casting=0, channelling=0))

    def test_k2_judges_starts_that_turned_busy_inside_their_hold(self):
        # Free when its spot passed the stop, then a conjure (or a drink) begun while held: the hold opened that
        # standing window (concern 1), so the late start is K2's.
        held = dict(changes={(0, leg): start(leg, 7000, hold=poison.BUSY_CASTING, casts=[(47878, 900)])
                             for leg in range(6)})
        result = self.judge(by_pair={1: held})
        self.assertEqual(result["decision"], "kill", result["problems"])
        self.assertTrue(any("outlived its draw" in k and "6 of 216" in k for k in result["kill_reasons"]),
                        result["kill_reasons"])
        follow = result["measured"]["follow"]
        self.assertEqual((follow["treatment"]["busy"]["at_fall"], follow["treatment"]["busy"]["in_hold"]), (0, 6))
        self.assertEqual(follow["treatment"]["casts_in_hold"], dict(starts=6, casts=6, spells={"47878": 6}))
        drink = dict(changes={(0, leg): start(leg, 7000, hold=poison.BUSY_SEATED | poison.BUSY_DRINKING)
                              for leg in range(6)})
        self.assertEqual(self.judge(by_pair={1: drink})["decision"], "kill")
        # At the edge: guid 100's line is 4400 ms; three starts busy in the hold at it are not late, one ms over are.
        edge = lambda own: dict(changes={(0, leg): start(leg, own, hold=poison.BUSY_CASTING) for leg in range(3)})
        self.assertEqual(self.judge(by_pair={1: edge(4400)})["decision"], "keep")
        over = self.judge(by_pair={1: edge(4401)})
        self.assertEqual(over["decision"], "kill")
        self.assertEqual(over["measured"]["follow"]["k2"]["late"], 3)

    def test_the_control_s_p90_is_over_the_same_starts_as_k2(self):
        # Starts busy at their fall-behind are out of the control's p90: 30 such control starts at 8000 ms leave its
        # line at 4400.
        control_busy = {(slot, leg): start(leg, 8000, busy=poison.BUSY_CASTING)
                        for slot in range(9) for leg in range(8) if leg * 9 + slot < 30}
        kill = self.judge(control=dict(changes=control_busy), by_pair={1: dict(changes={
            (0, leg): start(leg, 4401) for leg in range(3)})})
        self.assertEqual(kill["measured"]["follow"]["k2"]["control_p90_ms"], 150)
        self.assertEqual(kill["decision"], "kill")

    def test_casts_begun_in_the_hold_are_counted_apart_per_side(self):
        casts = {(3, leg): start(leg, 4200, hold=poison.BUSY_CASTING, casts=[(47878, 600)]) for leg in range(2)}
        follow = self.judge(by_pair={2: dict(changes=casts)})["measured"]["follow"]
        self.assertEqual(follow["treatment"]["casts_in_hold"], dict(starts=2, casts=2, spells={"47878": 2}))
        self.assertEqual(follow["control"]["casts_in_hold"], dict(starts=0, casts=0, spells={}))

    def test_a_1215b_shaped_receipt_does_not_kill_when_its_excess_is_busy_or_arrived(self):
        # The control (by the old line, 4 of 213 = 1.88% late or never): the tank drinks through leg 3 in every run,
        # and is late once more seated; one start a run still walking in.
        drink = poison.BUSY_SEATED | poison.BUSY_DRINKING
        control = {(0, 3): start(3, end="still", busy=drink), (8, 7): start(7, end="moving")}
        control_one = {**control, (0, 4): start(4, 4700, busy=drink)}
        # The treatment (by the old line, 14 of 215 = 6.51%): four clamped 4.0 s draws plus two AI updates, the
        # turnaround timed from its last fall-behind (one arrived), the tank drinking (3 never, 1 late) and the warlock
        # conjuring inside its hold (2 late, 1 never).
        conj = poison.BUSY_CASTING
        t1 = {(1, 7): start(7, 4121), (5, 4): start(4, 2793), (0, 3): start(3, end="still", busy=drink),
              (7, 1): start(1, 4205, hold=conj, casts=[(6366, 1000)]),
              (7, 3): start(3, 4232, busy=conj)}  # a soul shard begun before its fall-behind: busy at it
        t2 = {(1, 7): start(7, 4195), (5, 4): start(4, 4066), (0, 3): start(3, end="still", busy=drink),
              (7, 5): start(5, end="still", hold=conj, casts=[(11730, 2500)])}
        t3 = {(1, 7): start(7, 4124), (2, 3): start(3, 4122), (5, 4): start(4, end="arrived"),
              (0, 2): start(2, end="still", busy=drink), (0, 3): start(3, 6935, busy=drink),
              (8, 7): start(7, end="moving")}
        runs = follow_runs(control=dict(changes=control), treatment=dict(own=1300),
                           by_pair={1: dict(changes=t1), 2: dict(changes=t2), 3: dict(changes=t3)})
        for r in runs:
            if r["side"] == "control" and r["pair"] == 1:
                r.update(humanizer.follow_measures(follow_child(fb_native(changes=control_one))))
                r.pop("plumbing")
        result = humanizer.verdict("poison-follow", runs, pairs=3)
        self.assertFalse(any("outlived its draw" in k for k in result["kill_reasons"]), result["kill_reasons"])
        self.assertFalse(any("never followed" in k for k in result["kill_reasons"]), result["kill_reasons"])
        self.assertEqual(result["decision"], "keep", result["problems"])
        follow = result["measured"]["follow"]
        # K2 judges 208 treatment starts: the warlock's in-hold conjure (T1, 4205 ms against 4407) among them; out of
        # it the never-moved, the arrived, the walking-in and the two busy when they fell behind.
        self.assertEqual((follow["k2"]["late"], follow["k2"]["starts"]), (0, 208))
        self.assertEqual((follow["control"]["still"], follow["treatment"]["still"], follow["treatment"]["arrived"]),
                         (3, 4, 1))
        self.assertEqual((follow["control"]["busy"]["starts"], follow["treatment"]["busy"]["starts"]), (4, 7))
        self.assertEqual(follow["treatment"]["casts_in_hold"]["casts"], 2)

    def test_k3_the_never_moved_share_over_the_control_s_by_more_than_a_point(self):
        # The treatment times 200 starts (67 + 67 + 66; the rest still walking in) against the control's 216 with none
        # never moved: one point is 2 never-moved treatment starts.
        def pairs(still=(1, 1, 0), end="still", busy=0):
            return {p: dict(timed=(67, 67, 66)[p - 1],
                            changes={(slot, 0): start(0, end=end, busy=busy) for slot in range(still[p - 1])})
                    for p in (1, 2, 3)}
        exactly = self.judge(by_pair=pairs())
        self.assertEqual(exactly["decision"], "keep", exactly["problems"])  # 2 of 200: one point, not more
        over = self.judge(by_pair=pairs(still=(1, 1, 1)))
        self.assertEqual(over["decision"], "kill")
        self.assertTrue(any("never followed" in k and "3 of 200" in k for k in over["kill_reasons"]),
                        over["kill_reasons"])
        # Arrived legs are out on both sides; busy starts are in.
        arrived = self.judge(by_pair=pairs(still=(1, 1, 1), end="arrived"))
        self.assertEqual(arrived["decision"], "keep", arrived["problems"])
        busy = self.judge(by_pair=pairs(still=(1, 1, 1), busy=poison.BUSY_CASTING))
        self.assertEqual(busy["kill_reasons"], [k for k in busy["kill_reasons"] if "never followed" in k])
        self.assertTrue(busy["kill_reasons"], busy["problems"])
        # Relative to the control: the same share on both sides (here over the case's own 2%) is no kill, and no
        # longer a failed control.
        drink = poison.BUSY_SEATED | poison.BUSY_DRINKING
        control = dict(changes={(slot, 0): start(0, end="still", busy=drink) for slot in range(2)})
        both = self.judge(control=control, treatment=dict(own=1350, changes=control["changes"]))
        self.assertEqual(both["decision"], "keep", both["problems"])

    def test_a_start_carried_over_from_the_last_leg_is_counted_apart_and_never_timed(self):
        # Six moved starts a run that never reached their spot in the last leg: carried, so outside the timed starts,
        # K2 and the keep median, however late (here 9 s from his set-out).
        late = {(0, leg): start(leg, 9000, carried=True) for leg in range(6)}
        result = self.judge(by_pair={p: dict(changes=late) for p in (1, 2, 3)})
        self.assertEqual(result["decision"], "keep", result["problems"])
        follow = result["measured"]["follow"]
        self.assertEqual((follow["treatment"]["carried"], follow["control"]["carried"]), (18, 0))
        self.assertEqual((follow["treatment"]["starts"]["n"], follow["k2"]["starts"]), (198, 198))
        self.assertEqual(follow["treatment"]["starts"]["median_ms"], 1350)
        # Every treatment run still needs 30 starts timed from fall-behind without them.
        many = {(slot, leg): start(leg, carried=True) for slot in range(9) for leg in range(8) if leg * 9 + slot >= 29}
        self.assertEqual(self.judge(by_pair={2: dict(changes=many)})["decision"], "not_exercised")
        # Their outcome still counts in K3: three never-moved carried starts against a clean control.
        stuck = {(0, leg): start(leg, end="still", carried=True) for leg in range(3)}
        k3 = self.judge(by_pair={1: dict(changes=stuck)})
        self.assertTrue(any("never followed" in k and "3 of 216" in k for k in k3["kill_reasons"]), k3["kill_reasons"])

    def test_a_move_with_no_fall_behind_standing_is_untimed_but_counts_in_k3(self):
        # The fixture writes fall_ms -1 for a move seen with the spot back inside the stop: no follow start to time, so
        # out of the timed starts, K2 and the keep median, however late; still a moved outcome in K3's share.
        late = {(0, leg): start(leg, 9000, fall=-1) for leg in range(6)}
        result = self.judge(by_pair={p: dict(changes=late) for p in (1, 2, 3)})
        self.assertEqual(result["decision"], "keep", result["problems"])
        follow = result["measured"]["follow"]
        self.assertEqual((follow["treatment"]["moved_unanchored"], follow["treatment"]["moved"]), (18, 216))
        self.assertEqual((follow["treatment"]["starts"]["n"], follow["k2"]["starts"]), (198, 198))
        self.assertEqual(follow["treatment"]["starts"]["median_ms"], 1350)

    def test_the_start_helper_never_writes_a_busy_start_without_a_hold(self):
        with self.assertRaises(ValueError):
            start(0, 40, busy=poison.BUSY_CASTING)
        with self.assertRaises(ValueError):
            start(0, 40, hold=poison.BUSY_CASTING)
        with self.assertRaises(ValueError):
            start(0, end="moving", busy=poison.BUSY_SEATED)
        self.assertEqual(start(0, 50, hold=poison.BUSY_CASTING)["busy_last_ms"], FALL_MS)
        self.assertEqual(start(0, 40)["busy_last_ms"], -1)

    def test_salts_gate_ahead_of_k2_k3_and_the_shift_but_after_k1_and_k4(self):
        late = {1: dict(changes={(0, leg): start(leg, 4401) for leg in range(3)})}
        # Distinct salts: K2 kills.
        self.assertEqual(self.judge(by_pair=late)["decision"], "kill")
        # The same counts on replayed draws (equal, missing or unechoed salts): not_exercised, the kill set aside.
        for kw in (dict(salts=(11, 11, 33)), dict(salts=None), dict(echo={(1, "treatment"): None})):
            result = self.judge(by_pair=late, **kw)
            self.assertEqual(result["decision"], "not_exercised", (kw, result["problems"]))
            self.assertEqual(result["kill_reasons"], [])
            self.assertTrue(any(n.startswith("set aside on pairs not run on distinct seed salts") and "outlived" in n
                                for n in result["notes"]), result["notes"])
        stuck = {1: dict(changes={(0, leg): start(leg, end="still") for leg in range(3)})}
        self.assertEqual(self.judge(by_pair=stuck, salts=(11, 11, 33))["decision"], "not_exercised")
        self.assertEqual(self.judge(treatment=dict(own=1751), salts=(11, 11, 33))["decision"], "not_exercised")
        # K1 and K4 decide ahead of the salts, and the relative lines' counts stay set aside even then.
        self.assertEqual(self.judge(draw_ms=1000, salts=(11, 11, 33))["decision"], "kill")
        both = self.judge(by_pair=late, draw_ms=1000, salts=(11, 11, 33))
        self.assertEqual(both["decision"], "kill")
        self.assertEqual(len(both["kill_reasons"]), 1, both["kill_reasons"])
        self.assertIn("mean follow draw", both["kill_reasons"][0])
        self.assertTrue(any(n.startswith("set aside on pairs not run on distinct seed salts") and "outlived" in n
                            for n in both["notes"]), both["notes"])
        # On distinct salts the relative reasons stand beside the absolute one.
        self.assertEqual(len(self.judge(by_pair=late, draw_ms=1000)["kill_reasons"]), 2)
        deaths = follow_runs(salts=(11, 11, 33))
        for r in deaths:
            if r["side"] == "treatment":
                r["deaths"] = 1
        self.assertEqual(humanizer.verdict("poison-follow", deaths, pairs=3)["decision"], "kill")

    def test_k4_the_shared_lines_still_kill(self):
        deaths = follow_runs()
        for r in deaths:
            if r["side"] == "treatment":
                r["deaths"] = 1
        self.assertEqual(humanizer.verdict("poison-follow", deaths, pairs=3)["decision"], "kill")
        costly = follow_runs()
        for r in costly:
            if r["side"] == "treatment":
                r["pmon_us"] = 221.0
        self.assertEqual(humanizer.verdict("poison-follow", costly, pairs=3)["decision"], "kill")
        hits = follow_runs()
        for r in hits:
            if r["side"] == "treatment":
                r["hits"] = 5
        self.assertEqual(humanizer.verdict("poison-follow", hits, pairs=3)["decision"], "kill")

    def test_receipts_from_before_the_fix_say_what_they_cannot_give(self):
        result = self.judge(legacy=True, control=dict(starts=(250,) * 72),
                            treatment=dict(starts=(1450,) * 69, still=3), salts=None)
        self.assertEqual(result["decision"], "not_exercised", result["problems"])
        self.assertTrue(any("no fall-behind" in m for m in result["misses"]), result["misses"])
        self.assertFalse(any("outlived its draw" in k or "never followed" in k for k in result["kill_reasons"]))
        follow = result["measured"]["follow"]
        self.assertEqual((follow["treatment"]["setout"]["median_ms"], follow["setout_median_shift_ms"]), (1450, 1200))
        self.assertIsNone(follow["median_shift_ms"])

    def test_the_follow_readout_keeps_out_of_the_other_cases(self):
        self.assertNotIn("follow", humanizer.verdict("poison-cross", runs(), pairs=3)["measured"])
        self.assertNotIn("follow start", humanizer.summary_line(
            dict(humanizer.verdict("poison-cross", runs(), pairs=3), case="poison-cross", out="o")))

    def test_a_follow_run_whose_pass_never_sampled_the_party_is_plumbing(self):
        result = humanizer.verdict("poison-follow", follow_runs(lines=[minute(on=1, samples=0)]), pairs=3)
        self.assertEqual(result["decision"], "invalid")
        self.assertTrue(any("never sampled the party" in p for p in result["plumbing_problems"]))

    def test_the_follow_case_runs_the_poison_fixture_s_follow_case(self):
        with patch.object(humanizer.poison, "run", return_value={}) as run:
            humanizer._child("poison-follow", "layout", print)
        run.assert_called_once_with("layout", case="follow", profile=True, log=print)
        self.assertIn("poison-follow", humanizer.CASES)


# The profiles flip on poison-follow runs 5 pairs (PM ruling, round 4b), each on its own salt.
PROFILE_SALTS = (11, 22, 33, 44, 55)


def follow_profile_runs(pairs=5, *, control=None, treatment=None, by_pair=None, control_by_pair=None, delays=72,
                        draw_ms=1500, salts=PROFILE_SALTS, echo=None, spread_sd=400.0, follows=20,
                        control_follows=None, urgents=0, urgent_scale=0.3):
    """The profiles flip on poison-follow: both sides humanized (on=1), the control at profiles=0 and the treatment at
    1. Each run has its minute line (`delays` follow delays of `draw_ms` on both sides), its member lines
    (profile_lines: the treatment's members `spread_sd` apart, `follows` follow delays each) and its native follow
    block in the fall-behind format (fb_native(**control) or fb_native(**treatment), both 1300 ms from fall-behind by
    default, near 1216a's 1254). `by_pair[pair]` and `control_by_pair[pair]` hold a side's own changes in that pair
    (fb_native's, `delays`, `draw_ms`, `hits`, `deaths`); `hits` and `deaths` may also sit in `control` or
    `treatment`. Each pair runs on `salts[pair - 1]`, staged on both arms and stated by each run's world
    (`echo[(pair, side)]` states another value, None none). `control_follows` gives the control's members their own
    follow draws; `urgents` and `urgent_scale` give every member urgent draws (profile_lines')."""
    control = dict(own=1300) if control is None else control
    treatment = dict(own=1300) if treatment is None else treatment
    out = []
    for pair in range(1, pairs + 1):
        for side in humanizer.order(pair):
            treated = side == "treatment"
            own = (by_pair if treated else control_by_pair) or {}
            kwargs = dict(treatment if treated else control, **dict(own.get(pair, {})))
            drawn, ms = kwargs.pop("delays", delays), kwargs.pop("draw_ms", draw_ms)
            hits, deaths = kwargs.pop("hits", 0), kwargs.pop("deaths", 0)
            salt = salts[pair - 1] if salts is not None else None
            said = (echo or {}).get((pair, side), salt)
            lines = profile_lines(side, pair, spread_sd=spread_sd if treated else 0.0, salt=said,
                                  follows=follows if treated or control_follows is None else control_follows,
                                  urgents=urgents, urgent_scale=urgent_scale,
                                  minute_changes=dict(follow_delays=drawn, follow_ms=ms * drawn))
            r = profile_record(side, pair, lines=lines, case="poison-follow", staged=salt)
            measures = humanizer.follow_measures(follow_child(fb_native(**kwargs)))
            assert not measures.pop("plumbing")
            r.update(measures, hits=hits, deaths=deaths)
            out.append(r)
    return out


class FollowProfilesVerdictTest(unittest.TestCase):
    """poison-follow with --flip profiles (PM ruling, pre-registered 2026-12-16 10:2x, before any run, refined in round
    4b): both sides humanized, the control Profiles 0 and the treatment 1, a salt per pair, 5 pairs. In order: K4 (hits
    over max(1.2x the control's, the control's + 0.1 a member-minute), deaths beyond the control's, the cost) and K1
    (the treatment's mean follow draw 1250-1750 ms over 100 draws); the salt and the 5-pair gates; K2 on its own line
    (4000 + two of the member's AI updates + a tick), K3 as the enable flip's, the population's median start from
    fall-behind within 250 ms above the control's (250 below is a miss), every profiled member's median start over
    1900 ms and over its own control's by more than 250 ms; the floors (30/30/8, and a measurable follow spread); keep
    on the follow spread."""

    def judge(self, pairs=5, **kw):
        return humanizer.verdict("poison-follow", follow_profile_runs(pairs, **kw), pairs=pairs, flip="profiles")

    def test_a_follow_spread_on_safe_lines_is_kept(self):
        result = self.judge()
        self.assertEqual(result["decision"], "keep", result["problems"])
        measured = result["measured"]
        self.assertIn("follow", measured["scope"])
        self.assertTrue(measured["success"]["follow_spread"]["met"])
        self.assertEqual(measured["spread"]["basis"], "pooled")
        follow = measured["follow"]
        self.assertEqual(follow["population_shift"], dict(value_ms=0, control_median_ms=1300, treatment_median_ms=1300,
                                                         line_ms=250))
        self.assertEqual((follow["k2"]["late"], follow["k2"]["starts"]), (0, 360))
        self.assertEqual(follow["members_over_line"], [])
        self.assertEqual(follow["worst_member"]["median_ms"], 1300)
        self.assertTrue(any("reported, not judged" in n and "busy at the fall-behind" in n for n in result["notes"]),
                        result["notes"])
        line = humanizer.summary_line(dict(result, case="poison-follow", flip="profiles", out="o"))
        self.assertIn("Skill profiles A/B poison-follow: keep (covers follow", line)
        self.assertIn("follow start from fall-behind: control 1300 ms, treatment 1300 ms (shift 0 ms)", line)

    def test_it_runs_five_pairs_and_fewer_are_not_exercised(self):
        self.assertEqual(humanizer.PROFILE_FOLLOW_MIN_PAIRS, 5)
        for pairs in (3, 4):
            result = self.judge(pairs)
            self.assertEqual(result["decision"], "not_exercised", (pairs, result["problems"]))
            self.assertTrue(any(n.startswith(f"not exercised: {pairs} pairs") and "needs 5" in n
                                for n in result["notes"]), result["notes"])
            self.assertFalse(result["measured"]["follow"]["exercised"])
        # A relative kill at 3 pairs is set aside (the worst-member line is too noisy there); K1 and K4 still kill.
        for kw in (dict(treatment=dict(own=1551)),
                   dict(treatment=dict(own=1300, changes={(0, leg): start(leg, 2500) for leg in range(8)}))):
            three = self.judge(3, **kw)
            self.assertEqual(three["decision"], "not_exercised", (kw, three["problems"]))
            self.assertEqual(three["kill_reasons"], [])
            self.assertTrue(any(n.startswith("set aside on fewer than 5 pairs") for n in three["notes"]),
                            three["notes"])
            self.assertEqual(self.judge(**kw)["decision"], "kill", kw)
        self.assertEqual(self.judge(3, draw_ms=1000)["decision"], "kill")
        self.assertEqual(self.judge(3, by_pair={1: dict(deaths=1)})["decision"], "kill")

    def test_k4_hits_over_the_flip_s_ratio_or_the_shared_floor(self):
        # Against a control without hits the ratio does not judge: the floor does, 0.1 a member-minute over the
        # treatment's 67.5 member-minutes (5 runs of 13.5).
        self.assertEqual(self.judge(by_pair={1: dict(hits=1)})["decision"], "keep")
        self.assertEqual(self.judge(by_pair={1: dict(hits=6)})["decision"], "keep")  # 0.089
        floor = self.judge(by_pair={1: dict(hits=7)})  # 0.104
        self.assertEqual(floor["decision"], "kill")
        self.assertTrue(any(k.startswith("hits rose to 0.104 per member-minute against the control's 0.000")
                            for k in floor["kill_reasons"]), floor["kill_reasons"])
        self.assertAlmostEqual(floor["measured"]["hit_line"], 0.1)
        # Above it, the ratio: control 40 hits a run (2.963 a member-minute) has its line at 1.2x (3.556), over the
        # floor's 3.063.
        self.assertEqual(self.judge(control=dict(own=1300, hits=40), treatment=dict(own=1300, hits=47))["decision"],
                         "keep")  # 3.481: over the floor, under the ratio
        ratio = self.judge(control=dict(own=1300, hits=40), treatment=dict(own=1300, hits=49))  # 3.630
        self.assertEqual(ratio["decision"], "kill")
        self.assertTrue(any(k.startswith("hits rose to 3.630") for k in ratio["kill_reasons"]), ratio["kill_reasons"])
        self.assertAlmostEqual(ratio["measured"]["hit_line"], 1.2 * 200 / 67.5)
        # Deaths: only beyond the control's.
        same = self.judge(control=dict(own=1300, deaths=1), treatment=dict(own=1300, deaths=1))
        self.assertEqual(same["decision"], "keep", same["problems"])
        self.assertTrue(any(n.startswith("the control lost 5 members") for n in same["notes"]), same["notes"])
        beyond = self.judge(control=dict(own=1300, deaths=1), treatment=dict(own=1300, deaths=1),
                            by_pair={2: dict(deaths=2)})
        self.assertEqual(beyond["decision"], "kill")
        self.assertIn("the treatment lost 6 members, more than the control's 5", beyond["kill_reasons"])
        self.assertEqual(self.judge(by_pair={3: dict(deaths=1)})["decision"], "kill")
        costly = follow_profile_runs()
        for r in costly:
            if r["side"] == "treatment":
                r["pmon_us"] = 221.0
        self.assertEqual(humanizer.verdict("poison-follow", costly, pairs=5, flip="profiles")["decision"], "kill")

    def test_k1_the_treatment_s_mean_follow_draw_over_a_hundred_draws(self):
        for draw, decision in ((1249, "kill"), (1250, "keep"), (1750, "keep"), (1751, "kill")):
            result = self.judge(by_pair={p: dict(delays=30, draw_ms=draw) for p in range(1, 6)})  # 150 draws
            self.assertEqual(result["decision"], decision, (draw, result["problems"]))
        # Under 100 draws K1 is not judged (a miss); at 5 pairs that also misses the 30-a-run floor.
        few = self.judge(by_pair={p: dict(delays=19, draw_ms=1000) for p in range(1, 6)})  # 95 draws
        self.assertEqual(few["decision"], "not_exercised")
        self.assertTrue(any(m.startswith("too few draws to check the follow draw") for m in few["misses"]))

    def test_k2_late_starts_carry_the_pair_and_the_busy_receipt(self):
        # A kill splits into casts begun in a hold and clean holds that outlived their draw without a re-derivation.
        changes = {(0, 0): start(0, 4451, hold=2, casts=[(47878, 600), (47878, 900)])}
        changes.update({(0, leg): start(leg, 4451) for leg in range(1, 4)})
        k2 = self.judge(by_pair={3: dict(changes=changes)})["measured"]["follow"]["k2"]
        found = {x["leg"]: x for x in k2["late_starts"]}
        self.assertEqual(sorted(found), [0, 1, 2, 3])
        self.assertEqual({x["pair"] for x in found.values()}, {3})
        self.assertEqual((found[0]["busy_fall"], found[0]["busy_hold"], found[0]["cast_count"]), (0, 2, 2))
        self.assertEqual(found[0]["busy_last_ms"], 4831)
        self.assertEqual((found[1]["busy_fall"], found[1]["busy_hold"], found[1]["busy_last_ms"], found[1]["cast_count"]),
                         (0, 0, -1, 0))

    def test_k2_on_two_ai_updates_and_a_tick_with_no_control_p90(self):
        # guid 100's line is 4000 + 2 x its AI update (100 + 100 % 201 = 200) + one tick (50) = 4450 ms, whatever the
        # control (whose humanized p90 already holds #597's draw). 4 late of 360 is over 1%, 3 is not.
        late = lambda n, own=4451, slot=0: {1: dict(changes={(slot, leg): start(leg, own) for leg in range(n)})}
        self.assertEqual(self.judge(by_pair=late(3))["decision"], "keep")
        four = self.judge(by_pair=late(4))
        self.assertEqual(four["decision"], "kill")
        self.assertTrue(any("outlived its draw" in k and "4 of 360" in k and "two of the member's AI updates" in k
                            for k in four["kill_reasons"]), four["kill_reasons"])
        k2 = four["measured"]["follow"]["k2"]
        self.assertEqual((k2["base_line_ms"], k2["control_p90_ms"], k2["ai_updates"]), (4050, None, 2))
        self.assertEqual(k2["late_starts"][0]["line_ms"], 4450)
        self.assertEqual(self.judge(by_pair=late(4, own=4450))["decision"], "keep")
        # guid 108's line is 4466 (2 x 208 + 4050): 4451 is not late for it.
        self.assertEqual(self.judge(by_pair=late(4, slot=8))["decision"], "keep")
        self.assertEqual(self.judge(by_pair=late(4, own=4467, slot=8))["decision"], "kill")
        # A slow control does not lift the line (the enable flip's would be 4000 + its p90 3500 + 200 + 50).
        slow = self.judge(control=dict(own=3500), by_pair=late(4))
        self.assertTrue(any("outlived its draw" in k for k in slow["kill_reasons"]), slow["kill_reasons"])
        # Busy rules as main's: starts busy at their fall-behind are out, in-hold busy ones are in.
        busy_fall = {1: dict(changes={(0, leg): start(leg, 7000, busy=poison.BUSY_SEATED) for leg in range(4)})}
        self.assertFalse(any("outlived" in k for k in self.judge(by_pair=busy_fall)["kill_reasons"]))
        held = {1: dict(changes={(0, leg): start(leg, 7000, hold=poison.BUSY_CASTING) for leg in range(4)})}
        self.assertTrue(any("outlived" in k for k in self.judge(by_pair=held)["kill_reasons"]))

    def test_k3_as_the_enable_flip_s(self):
        # One point of 360 is just over 3 never-moved starts against none.
        still = lambda n: {1: dict(changes={(0, leg): start(leg, end="still") for leg in range(n)})}
        self.assertEqual(self.judge(by_pair=still(3))["decision"], "keep")
        k3 = self.judge(by_pair=still(4))
        self.assertEqual(k3["decision"], "kill")
        self.assertTrue(any("never followed" in k and "4 of 360" in k for k in k3["kill_reasons"]),
                        k3["kill_reasons"])

    def test_the_population_shift_within_250_ms_of_the_control_s_median(self):
        for own, decision in ((1550, "keep"), (1551, "kill"), (1050, "keep"), (1049, "hold")):
            result = self.judge(treatment=dict(own=own))
            self.assertEqual(result["decision"], decision, (own, result["problems"]))
            self.assertEqual(result["measured"]["follow"]["population_shift"]["value_ms"], own - 1300)
        later = self.judge(treatment=dict(own=1551))
        self.assertIn("the treatment's median start from fall-behind took 1551 ms against the control's 1300 ms: 251 "
                      "ms later, more than 250 ms (the profiles keep the population's mean)", later["kill_reasons"])
        faster = self.judge(treatment=dict(own=1049))
        self.assertIn("the treatment's median start from fall-behind took 1049 ms against the control's 1300 ms: 251 "
                      "ms earlier, more than 250 ms (the profiles made everyone faster)", faster["misses"])

    def test_the_worst_follow_member_over_1900_ms_and_250_over_its_own_control(self):
        def member(treated_ms, control_ms):
            return dict(treatment=dict(own=1300, changes={(0, leg): start(leg, treated_ms) for leg in range(8)}),
                        control=dict(own=1300, changes={(0, leg): start(leg, control_ms) for leg in range(8)}))
        kill = self.judge(**member(1901, 1650))
        self.assertEqual(kill["decision"], "kill")
        self.assertIn("member 100's median start from fall-behind took 1901 ms (n 40), over 1900 ms, and 251 ms over "
                      "its own control median of 1650 ms (n 40): more than 250 ms", kill["kill_reasons"])
        self.assertEqual(kill["measured"]["follow"]["members_over_line"],
                         [dict(guid=100, median_ms=1901, n=40, control_median_ms=1650, control_n=40, rise_ms=251,
                               judged="both lines", kill=True)])
        worst = kill["measured"]["follow"]["worst_member"]
        self.assertEqual((worst["guid"], worst["line_ms"], worst["rise_line_ms"]), (100, 1900, 250))
        # Within 250 of its own control: as slow without its profile, no kill, and a note with both medians.
        same = self.judge(**member(1901, 1651))
        self.assertEqual(same["decision"], "keep", same["problems"])
        self.assertTrue(any("1901 ms" in n and "1651 ms" in n and "no kill" in n for n in same["notes"]), same["notes"])
        # At the line itself: no kill, however far over its control.
        self.assertEqual(self.judge(**member(1900, 1000))["decision"], "keep")
        # Fewer than 5 control starts (one in each of 3 runs): judged on the 1900 ms line alone, noted.
        gone = {(0, leg): start(leg, end="arrived") for leg in range(8)}
        one = {**gone, (0, 0): start(0, 1000)}
        few = {p: dict(changes=one if p <= 3 else gone) for p in range(1, 6)}
        alone = self.judge(treatment=member(1901, 1000)["treatment"], control_by_pair=few)
        self.assertEqual(alone["decision"], "kill")
        self.assertTrue(any(k.startswith("member 100's median start from fall-behind took 1901 ms")
                            and "on the line alone: its control gave 3 starts (fewer than 5)" in k
                            for k in alone["kill_reasons"]), alone["kill_reasons"])
        self.assertTrue(any(n.startswith("member 100's control gave 3 starts from fall-behind (fewer than 5)")
                            and "1900 ms line alone" in n for n in alone["notes"]), alone["notes"])
        fine = self.judge(treatment=member(1900, 1000)["treatment"], control_by_pair=few)
        self.assertEqual(fine["decision"], "keep", fine["problems"])
        self.assertTrue(any("1900 ms line alone" in n for n in fine["notes"]), fine["notes"])
        # Fewer than 5 treatment starts: not judged, noted.
        thin = {p: dict(changes={**gone, (0, 0): start(0, 2500)} if p <= 3 else gone) for p in range(1, 6)}
        unjudged = self.judge(by_pair=thin)
        self.assertEqual(unjudged["decision"], "keep", unjudged["problems"])
        self.assertTrue(any(n.startswith("member 100 gave 3 starts from fall-behind in the treatment (fewer than 5)")
                            for n in unjudged["notes"]), unjudged["notes"])

    def test_the_follow_spread_must_be_measurable_and_meet_its_target(self):
        few = self.judge(follows=0)
        self.assertEqual(few["decision"], "hold")
        self.assertTrue(any(m.startswith("follow spread: fewer than 8 members") for m in few["misses"]), few["misses"])
        flat = self.judge(spread_sd=0.0)
        self.assertEqual(flat["decision"], "hold")
        self.assertTrue(any(m.startswith("follow_spread:") for m in flat["misses"]), flat["misses"])

    def test_every_treatment_run_must_draw_thirty_delays_and_time_thirty_starts_over_eight_members(self):
        self.assertEqual(self.judge(by_pair={2: dict(delays=29)})["decision"], "not_exercised")
        self.assertEqual(self.judge(by_pair={2: dict(timed=29)})["decision"], "not_exercised")
        arrived = {(s, leg): start(leg, end="arrived") for s in (7, 8) for leg in range(8)}
        self.assertEqual(self.judge(by_pair={2: dict(changes=arrived)})["decision"], "not_exercised")

    def test_the_salt_gate_sets_the_relative_reasons_aside(self):
        relative = (dict(treatment=dict(own=1551)),  # the population shift
                    dict(by_pair={1: dict(changes={(0, leg): start(leg, 4451) for leg in range(4)})}),  # K2
                    dict(treatment=dict(own=1300, changes={(0, leg): start(leg, 2500) for leg in range(8)})))  # worst
        for kw in relative:
            self.assertEqual(self.judge(**kw)["decision"], "kill", kw)
            for salts in (dict(salts=(11, 11, 33, 44, 55)), dict(salts=None), dict(echo={(2, "control"): None})):
                result = self.judge(**kw, **salts)
                self.assertEqual(result["decision"], "not_exercised", (kw, salts, result["problems"]))
                self.assertEqual(result["kill_reasons"], [])
                self.assertTrue(any(n.startswith("set aside on pairs not run on distinct seed salts")
                                    for n in result["notes"]), result["notes"])
        # K1 and K4 decide ahead of the salts, the relative reasons still set aside.
        both = self.judge(treatment=dict(own=1551), draw_ms=1000, salts=(11, 11, 33, 44, 55))
        self.assertEqual(both["decision"], "kill")
        self.assertEqual(len(both["kill_reasons"]), 1, both["kill_reasons"])
        self.assertIn("mean follow draw", both["kill_reasons"][0])
        self.assertEqual(self.judge(by_pair={1: dict(deaths=1)}, salts=(11, 11, 33, 44, 55))["decision"], "kill")

    def test_the_urgent_spread_never_enters_the_follow_case_s_scope(self):
        # 30 or more urgent waits and members that do not spread on them: urgent answers are poison-clouds' to judge,
        # so this keeps on the follow lines and covers follow and precision only.
        result = self.judge(urgents=10, urgent_scale=0.0)
        self.assertGreaterEqual(result["measured"]["treatment"]["stacking"]["acted"]["urgent_delays"], 30)
        self.assertFalse(result["measured"]["spread"]["urgent"]["ok"])
        self.assertEqual(result["decision"], "keep", result["problems"])
        self.assertEqual(result["measured"]["scope"], ["follow", "precision"])
        self.assertNotIn("urgent_spread", result["measured"]["success"])
        self.assertTrue(any("urgent answers are judged on poison-clouds" in n for n in result["notes"]),
                        result["notes"])

    def test_the_pairs_and_salt_gates_set_a_k3_kill_aside_too(self):
        still = lambda n: {1: dict(changes={(0, leg): start(leg, end="still") for leg in range(n)})}
        self.assertEqual(self.judge(by_pair=still(4))["decision"], "kill")  # 4 of 360
        three = self.judge(3, by_pair=still(4))  # 4 of 216: a K3 kill at 3 pairs
        self.assertEqual(three["decision"], "not_exercised", three["problems"])
        self.assertEqual(three["kill_reasons"], [])
        self.assertTrue(any(n.startswith("set aside on fewer than 5 pairs") and "never followed" in n
                            for n in three["notes"]), three["notes"])
        salted = self.judge(by_pair=still(4), salts=(11, 11, 33, 44, 55))
        self.assertEqual(salted["decision"], "not_exercised", salted["problems"])
        self.assertTrue(any(n.startswith("set aside on pairs not run on distinct seed salts") and "never followed" in n
                            for n in salted["notes"]), salted["notes"])

    def test_the_follow_spread_needs_both_sides_measurable(self):
        # The treatment's members draw follow delays, the control's none: the paired test cannot be made, a miss.
        result = self.judge(control_follows=0)
        self.assertEqual(result["measured"]["spread"]["follow"]["decisions"][0]["treatment"]["members"], 24)
        self.assertEqual(result["decision"], "hold")
        self.assertTrue(any(m.startswith("follow spread: fewer than 8 members") for m in result["misses"]),
                        result["misses"])
        self.assertNotIn("follow", result["measured"]["scope"])

    def test_k1_s_hundred_draw_edge(self):
        # At 5 pairs the 30-a-run floor already gives 150 draws, so K1 is always judged when the floors hold.
        self.assertGreaterEqual(humanizer.FOLLOW_MIN_DELAYS * humanizer.PROFILE_FOLLOW_MIN_PAIRS,
                                humanizer.FOLLOW_MIN_DRAWS)
        floor = self.judge(by_pair={p: dict(delays=30) for p in range(1, 6)})
        self.assertEqual(floor["measured"]["follow"]["k1"], dict(draws=150, mean_ms=1500, band_ms=[1250, 1750],
                                                                judged=True))
        self.assertEqual(floor["decision"], "keep", floor["problems"])
        # The edge is reachable at 3 pairs, where K1 (absolute) still decides ahead of the pairs gate: 100 draws at
        # 1000 ms kill, 99 are not judged.
        hundred = self.judge(3, by_pair={1: dict(delays=34, draw_ms=1000), 2: dict(delays=33, draw_ms=1000),
                                         3: dict(delays=33, draw_ms=1000)})
        self.assertEqual(hundred["decision"], "kill")
        self.assertTrue(any("mean follow draw was 1000 ms over 100 draws" in k for k in hundred["kill_reasons"]))
        short = self.judge(3, by_pair={p: dict(delays=33, draw_ms=1000) for p in (1, 2, 3)})
        self.assertEqual(short["decision"], "not_exercised")
        self.assertFalse(short["measured"]["follow"]["k1"]["judged"])
        self.assertTrue(any(m.startswith("too few draws to check the follow draw: 99 pooled") for m in short["misses"]))

    def test_the_k2_reason_counts_the_updates_the_line_takes(self):
        late = {1: dict(changes={(0, leg): start(leg, 4651) for leg in range(4)})}
        with patch.object(humanizer, "PROFILE_FOLLOW_K2_UPDATES", 3):
            result = self.judge(by_pair=late)  # guid 100: 4000 + 3 x 200 + 50 = 4650
        self.assertEqual(result["measured"]["follow"]["k2"]["ai_updates"], 3)
        self.assertTrue(any("three of the member's AI updates (3 x (100 + guid % 201) ms" in k
                            for k in result["kill_reasons"]), result["kill_reasons"])
        two = self.judge(by_pair={1: dict(changes={(0, leg): start(leg, 4451) for leg in range(4)})})
        self.assertTrue(any("two of the member's AI updates (2 x (100 + guid % 201) ms" in k
                            for k in two["kill_reasons"]), two["kill_reasons"])

    def test_a_member_the_treatment_never_timed_is_noted_not_judged(self):
        gone = {(8, leg): start(leg, end="arrived") for leg in range(8)}
        result = self.judge(treatment=dict(own=1300, changes=gone))
        self.assertEqual(result["decision"], "keep", result["problems"])
        self.assertIn("member 108 gave 40 starts from fall-behind in the control and none in the treatment: not "
                      "judged", result["notes"])

    def test_busy_starts_and_the_set_out_timing_are_reported_not_judged(self):
        busy = {(0, leg): start(leg, 1300, busy=poison.BUSY_SEATED | poison.BUSY_DRINKING) for leg in range(2)}
        busy.update({(1, leg): start(leg, 1300, hold=poison.BUSY_CASTING, casts=[(47878, 900)]) for leg in range(2)})
        result = self.judge(treatment=dict(own=1300, changes=busy))
        self.assertEqual(result["decision"], "keep", result["problems"])
        follow = result["measured"]["follow"]
        self.assertEqual((follow["treatment"]["busy"]["at_fall"], follow["treatment"]["busy"]["in_hold"]), (10, 10))
        self.assertIn("setout", follow["treatment"])
        self.assertNotIn("shift", result["measured"]["success"])  # the enable flip's 800-1600 band is not judged


if __name__ == "__main__":
    unittest.main()
