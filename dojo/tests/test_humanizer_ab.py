import copy
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from leeroy_dojo.realm import humanizer, offline
from leeroy_dojo.realm.layout import LayoutError

FIELDS = dict(on=0, space=1, delay=1, facing=1, members=9, samples=500, within1=120, exact=40, moving=200,
              standing=300, defined=480, starts=40, herd_milli=6000, facing_turns=6, nudges=0, in_hazard=10,
              urgent_delays=0, urgent_skipped=0, urgent_ms=0, cast_interrupts=0, follow_delays=0, follow_ms=0,
              spaced=0, rotated=0, crowded=0, world_us=600, window_ms=60000)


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
            self.assertIn(f"\n{key} = {'0' if key == humanizer.SEED_KEY else '1'}", text)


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

    def test_the_parser_reads_the_native_line_as_mod_leeroy_formats_it(self):
        # Humanizer_TheMinuteLineCarriesEveryFieldInOrderWithItsWorldTime's expected line, logged by LOG_INFO.
        native = ("mod-leeroy humanizer_minute on=1 space=1 delay=0 facing=1 profiles=1 seed=7 members=9 samples=500 "
                  "within1=120 exact=40 moving=200 standing=300 defined=480 starts=40 herd_milli=6000 facing_turns=6 "
                  "nudges=11 in_hazard=10 urgent_delays=12 urgent_skipped=13 urgent_ms=14 cast_interrupts=15 "
                  "follow_delays=16 follow_ms=17 lapses=21 spaced=18 rotated=19 crowded=20 jittered=22 world_us=1235 "
                  "window_ms=60000")
        summary = humanizer.minute_summary(native)
        self.assertEqual((summary["lines"], summary["torn"]), (1, 0))
        self.assertEqual(summary["totals"]["world_us"], 1235)
        self.assertEqual(summary["knobs"], [[1, 0, 1]])
        self.assertEqual((summary["profiles"], summary["seeds"]), ([1], [7]))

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
            hits=10, lines=[minute(on=1, members=0, samples=0, spaced=3, urgent_skipped=7)]))
        self.assertEqual(result["decision"], "keep", result["problems"])
        self.assertEqual(set(result["measured"]["success"]), {"hits"})
        self.assertTrue(any("not measured" in n for n in result["notes"]))
        self.assertEqual(result["measured"]["treatment"]["stacking"]["acted"]["spaced"], 9)
        # The urgent delay was skipped every time: the receipt says it does not cover that knob's hit cost.
        self.assertTrue(any("urgent delay never held a bot (21 answers skipped it)" in n for n in result["notes"]))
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
             "Leeroy.Humanizer.Facing = 1\nLeeroy.Humanizer.Measure = 0\n")

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        (root / "configs/modules").mkdir(parents=True)
        (root / "data").mkdir()
        self.conf = root / "configs/modules/mod_leeroy.conf"
        self.conf.write_text(self.PRIOR, encoding="utf-8")
        self.layout = SimpleNamespace(configs=root / "configs", data=root / "data")
        self.root = root
        self.running = False
        self.seen = []
        self.children = []
        patches = dict(
            running=patch.object(humanizer.world, "running", side_effect=lambda _: self.running),
            preflight=patch.object(humanizer.world, "preflight", return_value={}),
            child=patch.object(humanizer, "_child", side_effect=self.child))
        self.mocks = {k: v.start() for k, v in patches.items()}
        self.addCleanup(patch.stopall)

    def child(self, case, layout, log):
        values = offline.read_conf(self.conf)
        self.seen.append({k: values[k] for k in humanizer.KEYS})
        on = int(values["Leeroy.Humanizer.Enable"])
        out = self.root / f"run{len(self.seen)}"
        out.mkdir()
        (out / "Server.log").write_text(minute(on=on) + "\n", encoding="utf-8")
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


if __name__ == "__main__":
    unittest.main()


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
                  urgent_delays=None, profiles=None, member_profiles=None, minute_changes=None, stream_seed="pair"):
    """One run's Server.log lines for the profiles A/B: one minute line, and one member line a member. Member i's
    follow delays are N(3000 + its offset, 1000) ms, the offsets N(0, spread_sd) fixed per member (by guid, across
    runs), so the true between-member sd over the within sd is spread_sd / 1000. The minute line logs the pair's
    stream seed (`stream_seed`: "pair", a number, or None for a candidate that logs none)."""
    import random
    want = 1 if side == "treatment" else 0
    offsets = random.Random(99)
    rng = random.Random(seed * 1000 + pair * 10 + want)
    fields = dict(on=1, profiles=want if profiles is None else profiles, lapses=3, jittered=jittered,
                  urgent_delays=urgent_delays if urgent_delays is not None else urgents * members)
    if stream_seed is not None:
        fields["seed"] = pair if stream_seed == "pair" else stream_seed
    fields.update(minute_changes or {})
    lines = [minute(**fields)]
    for i in range(members):
        offset = offsets.gauss(0, spread_sd)
        lines.append(member(5000 + i, profiles=want if member_profiles is None else member_profiles,
                            follow=draws(rng, 3000 + offset, follows),
                            urgent=draws(rng, 600 + offset * 0.3, urgents, sd=160.0) if urgents else ()))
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


def profile_record(side, pair, *, hits=0, deaths=0, lines=None, case="poison-cross", **kw):
    lines = profile_lines(side, pair, **kw) if lines is None else lines
    out = record(side, pair, hits=hits, deaths=deaths, lines=[line for line in lines if "humanizer_minute" in line],
                 case=case)
    out["members"] = humanizer.member_summary("\n".join(lines))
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
    PRIOR = (RunTest.PRIOR + "Leeroy.Humanizer.Profiles = 1\nLeeroy.Humanizer.ProfileSpread = 0.5\n"
             "Leeroy.Humanizer.Seed = 0\n")
    setUp = RunTest.setUp

    def child(self, case, layout, log):
        values = offline.read_conf(self.conf)
        made = RunTest.child(self, case, layout, log)
        self.seen[-1] = {k: values[k] for k in humanizer.keys_for("profiles")}
        side = "treatment" if values["Leeroy.Humanizer.Profiles"] == "1" else "control"
        pair = int(values[humanizer.SEED_KEY])
        lines = profile_lines(side, pair, spread_sd=400.0 if side == "treatment" else 0.0)
        Path(made["out"], "Server.log").write_text("\n".join(lines) + "\n", encoding="utf-8")
        return made

    def test_the_pairs_boot_with_the_humanizer_on_and_the_profiles_flipped(self):
        report = humanizer.run(self.layout, case="poison-cross", pairs=3, flip="profiles", log=lambda _: None)
        self.assertEqual([s["Leeroy.Humanizer.Profiles"] for s in self.seen], ["0", "1", "1", "0", "0", "1"])
        self.assertEqual([s[humanizer.SEED_KEY] for s in self.seen], ["1", "1", "2", "2", "3", "3"])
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
        # A candidate from before the stream seed: refused as well.
        self.conf.write_text(RunTest.PRIOR + "Leeroy.Humanizer.Profiles = 1\nLeeroy.Humanizer.ProfileSpread = 1\n",
                             encoding="utf-8")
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
    def sides(self, *, seeds=lambda pair, side: pair, repeat=False):
        sides = {"control": [], "treatment": []}
        for pair in (1, 2, 3):
            for side in ("control", "treatment"):
                lines = profile_lines(side, 1 if repeat else pair, stream_seed=seeds(pair, side))
                sides[side].append(dict(pair=pair, humanizer=humanizer.minute_summary("\n".join(lines)),
                                        members=humanizer.member_summary("\n".join(lines))))
        return sides

    def test_pairs_with_their_own_seeds_pool(self):
        self.assertEqual(humanizer.spread_basis(self.sides(), 3), ("pooled", 0))

    def test_no_seed_one_seed_or_repeated_draws_are_judged_pair_by_pair(self):
        self.assertEqual(humanizer.spread_basis(self.sides(seeds=lambda pair, side: None), 3)[0], "per pair")
        self.assertEqual(humanizer.spread_basis(self.sides(seeds=lambda pair, side: 0), 3)[0], "per pair")
        self.assertEqual(humanizer.spread_basis(self.sides(seeds=lambda pair, side: 4), 3)[0], "per pair")
        self.assertEqual(humanizer.spread_basis(self.sides(seeds=lambda pair, side: pair + (side == "control")), 3)[0],
                         "per pair")
        # Seeds logged as distinct, yet every member drew exactly the same delays in every run: repeats all the same.
        basis, repeats = humanizer.spread_basis(self.sides(repeat=True), 3)
        self.assertEqual((basis, repeats), ("per pair", 48))


def clouds_child_summary(*, hits=18, inside=950, exposed=9, deaths=0, unanswered=0, observe=90000):
    """A clouds run's record as summarise() keeps it."""
    return dict(hits=hits, member_minutes=9 * observe / 60000, deaths=deaths, exposures=72,
                inside_ms=72 * inside, exposed_members=exposed,
                outcome=["a member stayed in a cloud until it went (or died in it)"] if unanswered else [])


def clouds_runs(pairs=3, *, control=None, treatment=None, control_lines=None, treatment_lines=None):
    out = []
    for pair in range(1, pairs + 1):
        for side in humanizer.order(pair):
            lines = (treatment_lines if side == "treatment" else control_lines) or [
                minute(on=1 if side == "treatment" else 0, urgent_delays=36 if side == "treatment" else 0)]
            r = record(side, pair, lines=lines, case="poison-cross")
            r.update(clouds_child_summary(**((treatment if side == "treatment" else control) or {})))
            out.append(r)
    return out


class CloudsVerdictTest(unittest.TestCase):
    """poison-clouds: exercised or not, safe, unsafe, and the cost lines."""

    def judge(self, pairs=3, **kw):
        return humanizer.verdict("poison-clouds", clouds_runs(pairs, **kw), pairs=pairs)

    def test_an_exercised_safe_treatment_is_kept(self):
        result = self.judge(treatment=dict(hits=22, inside=1350))
        self.assertEqual(result["decision"], "keep", result["problems"])
        urgent = result["measured"]["urgent"]
        self.assertEqual((urgent["waited"], urgent["exercised"]), (108, True))
        self.assertAlmostEqual(result["measured"]["inside_ms_per_exposure"]["treatment"], 1350.0)

    def test_too_few_urgent_waits_or_members_is_not_exercised_never_a_keep(self):
        few = self.judge(treatment_lines=[minute(on=1, urgent_delays=5, urgent_skipped=40)])
        self.assertEqual(few["decision"], "not_exercised")
        self.assertFalse(few["ok"])
        self.assertTrue(any(n.startswith("not exercised: the treatment waited 15 urgent delays (120 skipped)")
                            for n in few["notes"]))
        narrow = self.judge(treatment=dict(exposed=6))
        self.assertEqual(narrow["decision"], "not_exercised")

    def test_time_inside_past_the_tolerance_kills(self):
        result = self.judge(treatment=dict(inside=950 + 1001))
        self.assertEqual(result["decision"], "kill")
        self.assertTrue(any("inside a cloud per exposure" in k for k in result["kill_reasons"]))
        # Within the tolerance: the urgent delay's own second is allowed.
        self.assertEqual(self.judge(treatment=dict(inside=950 + 999))["decision"], "keep")

    def test_hits_over_the_line_and_any_treatment_death_kill_even_when_not_exercised(self):
        hits = self.judge(control=dict(hits=18), treatment=dict(hits=40))
        self.assertEqual(hits["decision"], "kill")
        death = self.judge(treatment=dict(deaths=1), treatment_lines=[minute(on=1, urgent_delays=2)])
        self.assertEqual(death["decision"], "kill")

    def test_a_member_left_in_a_cloud_is_a_miss(self):
        result = self.judge(treatment=dict(unanswered=1))
        self.assertEqual(result["decision"], "hold")
        self.assertTrue(any("stayed in a cloud" in m for m in result["misses"]))

    def test_the_world_thread_budget_kills(self):
        lines = [minute(on=1, urgent_delays=36, world_us=40000)]
        result = self.judge(treatment_lines=lines)
        self.assertEqual(result["decision"], "kill")
        self.assertTrue(any("world-thread work" in k for k in result["kill_reasons"]))

    def test_the_party_must_have_been_sampled(self):
        lines = [minute(on=1, urgent_delays=36, samples=0)]
        result = self.judge(treatment_lines=lines)
        self.assertEqual(result["decision"], "invalid")



def clouds_profile_runs(pairs=3, *, control=None, treatment=None, urgents=10, treatment_spread=400.0,
                        treatment_lines=None):
    """The profiles flip on poison-clouds: both sides' minute and member lines (urgent draws for every member, the
    treatment's spread between members) and each run's cloud receipts."""
    out = []
    for pair in range(1, pairs + 1):
        for side in humanizer.order(pair):
            treated = side == "treatment"
            lines = treatment_lines if treated and treatment_lines else profile_lines(
                side, pair, spread_sd=treatment_spread if treated else 0.0, follows=0, urgents=urgents)
            r = profile_record(side, pair, lines=lines)
            r.update(clouds_child_summary(**((treatment if treated else control) or {})))
            out.append(r)
    return out


class CloudsProfilesVerdictTest(unittest.TestCase):
    """poison-clouds with --flip profiles: the urgent spread judged by the same noise-corrected tests."""

    def judge(self, **kw):
        return humanizer.verdict("poison-clouds", clouds_profile_runs(**kw), pairs=3, flip="profiles")

    def test_a_visible_urgent_spread_with_safe_time_inside_is_kept_for_the_urgent_path(self):
        result = self.judge(treatment=dict(inside=1100), control=dict(inside=950))
        self.assertEqual(result["decision"], "keep", result["problems"])
        self.assertIn("urgent", result["measured"]["scope"])
        self.assertTrue(result["measured"]["success"]["urgent_spread"]["met"])
        self.assertEqual(result["measured"]["urgent"]["members_waited"], 24)
        self.assertTrue(any("follow spread is not judged here" in n for n in result["notes"]))

    def test_no_urgent_spread_is_a_hold(self):
        result = self.judge(treatment_spread=0.0)
        self.assertEqual(result["decision"], "hold")
        self.assertTrue(any(m.startswith("urgent_spread:") for m in result["misses"]))

    def test_time_inside_past_the_profiles_tolerance_kills(self):
        result = self.judge(treatment=dict(inside=950 + 251), control=dict(inside=950))
        self.assertEqual(result["decision"], "kill")
        self.assertTrue(any("250 ms tolerance" in k for k in result["kill_reasons"]))

    def test_without_urgent_waits_it_is_not_exercised(self):
        result = self.judge(urgents=0)
        self.assertEqual(result["decision"], "not_exercised")
        self.assertTrue(any(n.startswith("not exercised:") for n in result["notes"]))
