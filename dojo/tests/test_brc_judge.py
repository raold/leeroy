"""The Blackrock Caverns gate's judge: the pre-registered bars (brc-dojo-gate.md, G1-G10 and C1-C9) over test runs.
Fail closed throughout: missing, empty, malformed or duplicate input reads "no data", never a pass."""

import json
import re
import unittest

from leeroy_dojo.realm import brc

KILL_MS = {"romogg": 60000, "corla": 55000, "karsh": 70000, "beauty": 50000, "obsidius": 65000}
GOOD_MECH = dict(chain_up=1, chain_first=1, skull_casts=2, skull_hits=0, zealots_evolved=0, mind_controlled=0,
                 karsh_armour=1, karsh_stacks_max=5, obsidius_69=1, obsidius_34=1, dark_command_interrupts=2,
                 raz_area2=1, raz_stall_near=0, wardens_dead_at_engage=7, beam_left=2, beam_return_s_max=8,
                 zealot_unbeamed_s_max=4, flicker_max_10s=1, beam_on_player=1, tank_released=0, post_turns=2,
                 beam_left_other=0, beam_return_other_s_max=0, beam_plans=3, karsh_plans=2)
POOLS = ["dojo_brc_pool pool=900 spawned=1 limit=1 entries=39978", "dojo_brc_pool pool=901 spawned=2 limit=2 entries=39985,39986",
         *(f"dojo_brc_pool pool={pool} spawned=1 limit=1 entries=39978" for pool in range(902, 918))]
SET_BARS = ("G4", "G5", "G6", "G7", "C1", "C2", "C3", "C4", "C5", "C6", "C7", "C9")


def mech_line(mech=None):
    fields = {**GOOD_MECH, **(mech or {})}
    return "dojo_brc_mech " + " ".join(f"{k}={v}" for k, v in fields.items() if v is not None)


def lines(kill_ms=None, boss_deaths=None, wipes=(), tank=2.5, mech=None, pools=POOLS, flat=(), skip=(), extra=()):
    kill = {**KILL_MS, **(kill_ms or {})}
    out = []
    for boss in wipes:
        out += [f"brc_encounter boss={boss} event=engage ms=0 alive=5 deaths=0",
                f"brc_encounter boss={boss} event=wipe ms=40000 alive=0 deaths=5",
                f"dojo_brc_fight boss={boss} pull=1 result=wipe ms=40000 tank_loss_pct_s=4.00"]
    for boss in brc.BOSSES:
        if boss in skip:
            continue
        d = (boss_deaths or {}).get(boss, 0)
        rate = tank.get(boss, 2.5) if isinstance(tank, dict) else tank
        rate = f"{rate:.2f}" if isinstance(rate, float) else rate
        out += [f"brc_encounter boss={boss} event=engage ms=0 alive=5 deaths=0",
                f"brc_encounter boss={boss} event=done ms={kill[boss]} alive={5 - d} deaths={d}",
                f"dojo_brc_fight boss={boss} pull=2 result=kill ms={kill[boss]} tank_loss_pct_s={rate}"]
    if mech is not False:
        out.append(mech_line(mech))
    return out + list(pools) + list(flat) + list(extra)


def run(result="success", killed=5, duration=1800, deaths=0, level=82, record=True, manual=False, crashed=False,
        log=None, **log_kw):
    rec = record if record is not True else {
        "result": result, "bossesKilled": killed, "bossesTotal": 5, "durationS": duration, "level": level,
        "deaths": [{"name": "b", "killer": 1} for _ in range(deaths)], "dungeon": "brc"}
    return brc.Run(record=rec, lines=log if log is not None else lines(**log_kw), manual=manual, crashed=crashed)


def mixed(bad: dict, count: int, **good):
    return [run(**bad) for _ in range(count)] + [run(**good) for _ in range(10 - count)]


STIMULI = {
    "wipe": ["dojo_brc_stim name=wipe obsidius_attackable=1 engaged=1 forced=1"],
    "restart": ["dojo_brc_stim name=restart obsidius_attackable=1 engaged=1 forced=0"],
    "quickkill": [f"dojo_brc_stim name=quickkill boss={b} auras_left=0" for b in brc.BOSSES],
    "puppy": ["dojo_brc_stim name=puppy beauty_out=1 pulls=2"],
    "xp": ["dojo_brc_stim name=xp member=1 level=81 gained=560000 gained5=560000 needed=1704400 dead_kills=0 "
           "paying_kills=60"],
}
READY = "WORLD: World Initialized In 0 Minutes 41 Seconds"
BOOT = brc.Boot(lines=("Using configuration file worldserver.conf", READY), errors=())
IDS = brc.LoadIds(entries=frozenset(range(39650, 39683)), guids=frozenset(range(1645001, 1645212)),
                  spells=frozenset(range(76400, 76503)), scripts=frozenset({"boss_romogg"}))


def gates(set_82=None, set_80=None, stimuli=None, boot=BOOT, ids=IDS):
    return {g.name: g for g in brc.judge(set_82 if set_82 is not None else [run() for _ in range(10)],
                                         set_80 if set_80 is not None else [run(level=80) for _ in range(5)],
                                         STIMULI if stimuli is None else stimuli, boot, ids)}


def verdict(name, **kw):
    return gates(**kw)[name].verdict


class ClearsTest(unittest.TestCase):
    def test_nine_of_ten_clears_at_82(self):
        for clears, want in ((10, "pass"), (9, "pass"), (8, "fail")):
            runs = [run() for _ in range(clears)] + [run(result="wipe", killed=3) for _ in range(10 - clears)]
            self.assertEqual(verdict("G2", set_82=runs), want, clears)

    def test_three_of_five_clears_at_80(self):
        for clears, want in ((4, "pass"), (3, "pass"), (2, "fail")):
            runs = [run(level=80) for _ in range(clears)] + [run(killed=2, level=80) for _ in range(5 - clears)]
            self.assertEqual(verdict("G3", set_80=runs), want, clears)

    def test_a_clear_takes_at_most_2700_seconds(self):
        for duration, want in ((2699, "pass"), (2700, "pass"), (2701, "fail")):
            runs = [run() for _ in range(8)] + [run(duration=duration), run(killed=3)]
            self.assertEqual(verdict("G2", set_82=runs), want, duration)

    def test_a_steered_crashed_or_short_run_is_not_a_clear(self):
        for bad in (run(manual=True), run(crashed=True), run(crashed=True, record=None), run(killed=4)):
            with self.subTest(bad=bad):
                self.assertEqual(verdict("G2", set_82=[run() for _ in range(8)] + [bad, run(killed=3)]), "fail")
        self.assertEqual(verdict("G2", set_82=[run() for _ in range(9)] + [run(crashed=True, record=None)]), "pass")

    def test_a_crashed_run_without_a_record_is_evidence_not_missing_data(self):
        g = gates([run() for _ in range(9)] + [run(crashed=True, record=None)])
        for name in ("G2", "G5", "C1"):
            self.assertEqual(g[name].verdict, "pass", name)

    def test_a_clear_is_five_kills_in_time_whatever_the_verdict_token(self):
        self.assertEqual(verdict("G2", set_82=[run(result="wipe", killed=5) for _ in range(10)]), "pass")

    def test_a_missing_or_malformed_record_is_no_data(self):
        good = {"result": "success", "bossesKilled": 5, "bossesTotal": 5, "durationS": 1800, "deaths": []}
        for record in (None, {}, {**good, "bossesKilled": "5"}, {**good, "bossesKilled": True},
                       {**good, "durationS": 1800.5}, {**good, "durationS": -1}, {**good, "deaths": "two"},
                       {k: v for k, v in good.items() if k != "durationS"}):
            with self.subTest(record=record):
                self.assertEqual(verdict("G2", set_82=[run() for _ in range(9)] + [run(record=record)]), "no data")

    def test_a_set_of_the_wrong_size_is_no_data_for_every_set_bar(self):
        for size in (9, 11, 0):
            g = gates([run() for _ in range(size)])
            for name in ("G2",) + SET_BARS:
                self.assertEqual(g[name].verdict, "no data", (size, name))
        for size in (4, 6):
            self.assertEqual(verdict("G3", set_80=[run(level=80) for _ in range(size)]), "no data", size)


class FightLengthTest(unittest.TestCase):
    def test_every_window_edge_one_under_and_one_over(self):
        for boss in brc.BOSSES:
            lo, hi = brc.WINDOWS_MS[boss]
            for ms, want in ((lo, "pass"), (lo - 1, "fail"), (hi, "pass"), (hi + 1, "fail")):
                runs = [run(kill_ms={boss: ms}) for _ in range(10)]
                self.assertEqual(verdict("G4", set_82=runs), want, (boss, ms))

    def test_no_kill_under_30_seconds(self):
        for fastest, want in ((30000, "pass"), (29999, "fail"), (30001, "pass")):
            runs = [run(kill_ms={"beauty": fastest})] + [run() for _ in range(9)]
            self.assertEqual(verdict("G4", set_82=runs), want, fastest)

    def test_a_run_without_encounter_lines_is_no_data(self):
        silent = run(log=[line for line in lines() if "brc_encounter" not in line])
        g = gates([run() for _ in range(9)] + [silent])
        for name in ("G4", "G5", "G6", "G7", "C2", "C3", "C9"):
            self.assertEqual(g[name].verdict, "no data", name)

    def test_a_boss_without_kills_is_no_data(self):
        self.assertEqual(verdict("G4", set_82=[run(skip=("beauty",)) for _ in range(10)]), "no data")

    def test_a_duplicate_kill_line_is_no_data(self):
        twice = run(extra=["brc_encounter boss=corla event=done ms=55000 alive=5 deaths=0"])
        self.assertEqual(verdict("G4", set_82=[run() for _ in range(9)] + [twice]), "no data")

    def test_a_malformed_time_is_no_data(self):
        for ms in ("60000.5", "nan", "-5", "", "6e4"):
            with self.subTest(ms=ms):
                runs = [run() for _ in range(9)] + [run(kill_ms={"romogg": ms})]
                self.assertEqual(verdict("G4", set_82=runs), "no data")


class DeathsTest(unittest.TestCase):
    def test_median_deaths_per_clear(self):
        for deaths, want in ((1, "pass"), (2, "pass"), (3, "fail")):
            self.assertEqual(verdict("G5", set_82=[run(deaths=deaths) for _ in range(10)]), want, deaths)
        self.assertEqual(verdict("G5", set_82=mixed({"deaths": 3}, 5, deaths=2)), "fail")

    def test_kill_pull_deaths_per_boss(self):
        for d, want in ((0, "pass"), (1, "pass"), (2, "fail")):
            g = gates([run(boss_deaths={"corla": d}) for _ in range(10)])["G5"]
            self.assertEqual(g.verdict, want, d)
            self.assertIn("corla", g.detail)

    def test_at_most_two_wipes_per_boss(self):
        for wipes, want in ((1, "pass"), (2, "pass"), (3, "fail")):
            self.assertEqual(verdict("G5", set_82=mixed({"wipes": ["karsh"]}, wipes)), want, wipes)

    def test_no_cleared_run_is_no_data(self):
        self.assertEqual(verdict("G5", set_82=[run(killed=4) for _ in range(10)]), "no data")


class TankTest(unittest.TestCase):
    def test_two_percent_a_second_on_three_bosses(self):
        for rate, want in ((2.0, "pass"), (1.99, "fail"), (2.01, "pass")):
            self.assertEqual(verdict("G6", set_82=[run(tank=rate) for _ in range(10)]), want, rate)
        three = {"romogg": 2.0, "corla": 2.0, "karsh": 2.0, "beauty": 1.0, "obsidius": 1.0}
        two = {**three, "karsh": 1.0}
        self.assertEqual(verdict("G6", set_82=[run(tank=three) for _ in range(10)]), "pass")
        self.assertEqual(verdict("G6", set_82=[run(tank=two) for _ in range(10)]), "fail")

    def test_a_missing_duplicate_or_malformed_fight_line_is_no_data(self):
        dropped = run(log=[line for line in lines() if not line.startswith("dojo_brc_fight boss=obsidius")])
        twice = run(extra=["dojo_brc_fight boss=karsh pull=2 result=kill ms=70000 tank_loss_pct_s=2.50"])
        stray = run(skip=("beauty",), extra=["dojo_brc_fight boss=beauty pull=2 result=kill ms=50000 tank_loss_pct_s=2.50"])
        for bad in (dropped, twice, stray) + tuple(run(tank=r) for r in ("inf", "nan", "-1", "x", "")):
            with self.subTest(bad=bad.lines[-8:]):
                self.assertEqual(verdict("G6", set_82=[run() for _ in range(9)] + [bad]), "no data")


class MechanicsTest(unittest.TestCase):
    def test_eight_in_ten_bars(self):
        for bad in ({"skull_hits": 1}, {"skull_casts": 0}, {"zealots_evolved": 1}, {"dark_command_interrupts": 0}):
            for count, want in ((1, "pass"), (2, "pass"), (3, "fail")):
                self.assertEqual(verdict("G7", set_82=mixed({"mech": bad}, count)), want, (bad, count))

    def test_ratio_bars_count_over_the_registered_ten_not_the_kills_seen(self):
        self.assertEqual(verdict("G7", set_82=mixed({"skip": ("romogg",)}, 2)), "pass")
        self.assertEqual(verdict("G7", set_82=mixed({"skip": ("romogg",)}, 3)), "fail")
        self.assertEqual(verdict("G7", set_82=mixed({"skip": ("corla",)}, 2)), "fail")

    def test_mind_control_allows_one_run_in_ten(self):
        for count, want in ((0, "pass"), (1, "pass"), (2, "fail")):
            self.assertEqual(verdict("G7", set_82=mixed({"mech": {"mind_controlled": 1}}, count)), want, count)

    def test_every_kill_bars_are_at_least_once(self):
        for bad in ({"karsh_armour": 0}, {"obsidius_34": 0}, {"obsidius_69": 0}, {"chain_first": 0}):
            self.assertEqual(verdict("G7", set_82=mixed({"mech": bad}, 1)), "fail", bad)
        for over in ({"karsh_armour": 3}, {"obsidius_34": 2}, {"obsidius_69": 2}, {"dark_command_interrupts": 1}):
            self.assertEqual(verdict("G7", set_82=[run(mech=over) for _ in range(10)]), "pass", over)
        self.assertEqual(verdict("G7", set_82=mixed({"mech": {"chain_up": 0, "chain_first": 0}}, 3)), "pass")

    def test_an_empty_population_is_no_data(self):
        self.assertEqual(verdict("G7", set_82=[run(skip=("karsh",)) for _ in range(10)]), "no data")
        self.assertEqual(verdict("G7", set_82=[run(skip=("obsidius",)) for _ in range(10)]), "no data")
        self.assertEqual(verdict("G7", set_82=[run(mech={"chain_up": 0, "chain_first": 0}) for _ in range(10)]),
                         "no data")

    def test_a_missing_duplicate_or_malformed_mech_line_is_no_data(self):
        bad_runs = (run(mech=False), run(extra=[mech_line()]), run(mech={"karsh_armour": None}),
                    run(mech={"beam_on_player": None}), run(mech={"chain_up": 2}), run(mech={"skull_hits": -1}),
                    run(mech={"skull_casts": "x"}), run(mech={"flicker_max_10s": "1.5"}),
                    run(extra=["dojo_brc_mech chain_up=1 chain_up=0"]))
        for bad in bad_runs:
            with self.subTest(bad=bad.lines[-4:]):
                g = gates([run() for _ in range(9)] + [bad])
                for name in ("G7", "C1", "C2", "C3", "C4", "C5", "C9"):
                    self.assertEqual(g[name].verdict, "no data", name)


class ChecklistTest(unittest.TestCase):
    def test_c1_raz(self):
        self.assertEqual(verdict("C1"), "pass")
        self.assertEqual(verdict("C1", set_82=mixed({"mech": {"raz_area2": 0}}, 1)), "fail")
        self.assertEqual(verdict("C1", set_82=mixed({"mech": {"raz_stall_near": 1}}, 1)), "fail")
        self.assertEqual(verdict("C1", set_82=mixed({"mech": {"raz_stall_near": 1}, "killed": 4}, 1)), "pass")
        self.assertEqual(verdict("C1", set_82=[run(killed=4) for _ in range(10)]), "no data")

    def test_c2_karsh_stacks(self):
        for stacks, count, want in ((4, 2, "pass"), (4, 3, "fail"), (6, 10, "pass"), (5, 10, "pass")):
            runs = mixed({"mech": {"karsh_stacks_max": stacks}}, count)
            self.assertEqual(verdict("C2", set_82=runs), want, (stacks, count))
        self.assertEqual(verdict("C2", set_82=mixed({"skip": ("karsh",)}, 3)), "fail")

    def test_c3_wardens(self):
        for wardens, want in ((7, "pass"), (6, "fail"), (8, "pass")):
            self.assertEqual(verdict("C3", set_82=mixed({"mech": {"wardens_dead_at_engage": wardens}}, 1)), want)

    def test_c3_needs_every_run_at_obsidius_and_names_those_that_were_not(self):
        """main's verdict: one run that never engaged him is no data, whatever the others read."""
        missed = {"skip": ("obsidius",), "mech": {"wardens_dead_at_engage": 0}}
        got = gates(set_82=mixed(missed, 1))["C3"]
        self.assertEqual(got.verdict, "no data")
        self.assertIn("9/10 runs reached Obsidius, not run 1", got.detail)
        two = gates(set_82=mixed(missed, 2))["C3"]
        self.assertEqual(two.verdict, "no data")
        self.assertIn("8/10 runs reached Obsidius, not run 1 2", two.detail)

    def test_c4_beam_waits(self):
        for back, want in ((19, "pass"), (20, "pass"), (21, "fail")):
            self.assertEqual(verdict("C4", set_82=mixed({"mech": {"beam_return_s_max": back}}, 1)), want, back)
        self.assertEqual(verdict("C4", set_82=mixed({"mech": {"beam_left": 0, "beam_return_s_max": 0}}, 1)), "no data")
        self.assertEqual(verdict("C4", set_82=mixed({"mech": {"beam_left": 1}}, 10)), "pass")
        for unbeamed, count, want in ((15, 10, "pass"), (16, 2, "pass"), (16, 3, "fail")):
            runs = mixed({"mech": {"zealot_unbeamed_s_max": unbeamed}}, count)
            self.assertEqual(verdict("C4", set_82=runs), want, (unbeamed, count))
        for field in ("beam_left", "beam_return_s_max", "zealot_unbeamed_s_max", "post_turns", "beam_left_other",
                      "beam_return_other_s_max"):
            self.assertEqual(verdict("C4", set_82=mixed({"mech": {field: None}}, 1)), "no data", field)

    def test_c4_judges_whoever_left_at_70_with_a_post_or_without(self):
        """main's beam_left and beam_return_s_max cover everyone who left a beam at 70 stacks. The observer now tells who
        held a post; the bar reads both together, so neither the need for a leave nor the 20 s got easier."""
        others = {"beam_left": 0, "beam_return_s_max": 0, "beam_left_other": 1}
        for back, want in ((20, "pass"), (21, "fail")):
            runs = mixed({"mech": {**others, "beam_return_other_s_max": back}}, 1)
            self.assertEqual(verdict("C4", set_82=runs), want, back)
        none = gates(set_82=mixed({"mech": {**others, "beam_left_other": 0}}, 1))["C4"]
        self.assertEqual(none.verdict, "no data")
        self.assertIn("run 1: nobody left a beam at 70 stacks", none.detail)

    def test_c4_prints_the_post_turns_beside_the_bar_and_never_reads_them(self):
        idle = {"mech": {"post_turns": 0}}
        got = gates(set_82=mixed(idle, 2))["C4"]
        self.assertEqual(got.verdict, "pass")
        self.assertIn("post turns a run 0 0 2 2 2 2 2 2 2 2", got.detail)
        slow = {"mech": {"post_turns": 0, "zealot_unbeamed_s_max": 16}}
        self.assertEqual(verdict("C4", set_82=mixed(slow, 3)), "fail")  # a run without a turn is judged as any other
        self.assertIn("post turns a run", gates(set_82=mixed({"mech": {"beam_left": 0}}, 1))["C4"].detail)

    def test_c4_prints_the_late_returns_and_never_reads_them(self):
        """two and the PM, 2026-12-24: whether Corla's fear or a death made a return late. An open return's time is the
        fight's length less the last stack and the aura's 15 s."""
        def beams(*lines):
            extra = [f"dojo_brc_beam instance=1 pull=2 member=12 {line}" for line in lines]
            return gates(set_82=[run(extra=extra)] + [run() for _ in range(9)])["C4"]
        plain = gates()["C4"]
        self.assertIn("returns over 20 s: 0 of 0 reported", plain.detail)
        length = KILL_MS["corla"]
        got = beams("post=1 stacks=82 left_ms=1000 back_ms=20000 ended=back died=0 feared=1",
                    "post=1 stacks=82 left_ms=1000 back_ms=20001 ended=back died=0 feared=1",
                    "post=0 stacks=70 left_ms=1000 back_ms=30000 ended=back died=1 feared=0",
                    "post=1 stacks=57 left_ms=1000 back_ms=30000 ended=back died=0 feared=1",
                    f"post=1 stacks=83 left_ms={length - 35000} back_ms=-1 ended=over died=1 feared=0",
                    f"post=1 stacks=83 left_ms={length - 35001} back_ms=-1 ended=over died=1 feared=0")
        self.assertEqual(got.verdict, plain.verdict)
        self.assertIn("returns over 20 s: 3 of 5 reported (1 feared, 2 died)", got.detail)
        broken = beams("post=1 stacks=EVIL left_ms=1000 back_ms=5 ended=back died=0 feared=0")
        self.assertEqual(broken.verdict, plain.verdict)
        self.assertIn("returns over 20 s: unreadable in run 1", broken.detail)
        self.assertNotIn("EVIL", broken.detail)
        orphan = gates(set_82=[run(extra=["dojo_brc_beam instance=1 pull=9 member=12 post=1 stacks=83 left_ms=1000 "
                                          "back_ms=-1 ended=over died=0 feared=0"])] + [run() for _ in range(9)])["C4"]
        self.assertEqual(orphan.verdict, plain.verdict)
        self.assertIn("returns over 20 s: unreadable in run 1", orphan.detail, "its pull has no fight line")

    def test_c4_tells_who_left_with_a_post_and_who_without(self):
        got = gates(set_82=mixed({"mech": {"beam_left_other": 3, "beam_return_other_s_max": 14}}, 1))["C4"]
        self.assertEqual(got.verdict, "pass")
        self.assertIn("left at 70 from a post 20, longest 8 s; others 3, longest 14 s", got.detail)

    def test_c5_flicker(self):
        for flicker, want in ((2, "pass"), (3, "pass"), (4, "fail"), ("na", "no data")):
            self.assertEqual(verdict("C5", set_82=mixed({"mech": {"flicker_max_10s": flicker}}, 1)), want, flicker)

    def test_c5_needs_both_fights_with_plans_heard_in_nine_runs(self):
        """brc-4: without a plan heard nothing could have flickered, so the zero says nothing."""
        for bad in ({"mech": {"beam_plans": 0}}, {"mech": {"karsh_plans": 0}}, {"skip": ("corla",)},
                    {"skip": ("karsh",)}):
            with self.subTest(bad=bad):
                got = gates(set_82=mixed(bad, 1))["C5"]
                self.assertEqual(got.verdict, "pass")
                self.assertIn("9/10", got.detail)
                self.assertEqual(verdict("C5", set_82=mixed(bad, 2)), "no data")
        for unknown in ({"beam_plans": "na"}, {"karsh_plans": "na"}, {"beam_plans": None}):
            self.assertEqual(verdict("C5", set_82=mixed({"mech": unknown}, 1)), "no data", unknown)
        loud = mixed({"mech": {"beam_plans": 0, "flicker_max_10s": 4}}, 1)
        self.assertEqual(verdict("C5", set_82=loud), "fail")  # the bar itself is over every run
        quiet = {"mech": {"beam_plans": 0}}
        for others in (quiet, {"mech": {"beam_plans": "na"}}, {"mech": {"flicker_max_10s": "na"}}):
            runs = mixed(others, 3)
            runs[-1] = run(mech={"flicker_max_10s": 4})
            self.assertEqual(verdict("C5", set_82=runs), "fail", others)  # too few heard never hides a flicker seen
        twice = {"extra": ["brc_encounter boss=corla event=done ms=55000 alive=5 deaths=0"]}
        for unread in ({"skip": tuple(KILL_MS)}, twice):  # R2-1 on #772: nor does a run whose encounters can't be read
            runs = mixed(unread, 1)
            got = gates(set_82=runs)["C5"]
            self.assertEqual((got.verdict, "run 1: brc_encounter" in got.detail), ("no data", True), got.detail)
            runs[1] = run(mech={"flicker_max_10s": 5})
            self.assertEqual(verdict("C5", set_82=runs), "fail", unread)

    def test_a_plan_counter_two_instances_shared_never_reads_as_zero(self):
        got = gates(set_82=mixed({"mech": {"tank_released": "na"}}, 1))["C2"]
        self.assertEqual(got.verdict, "pass")  # C2's count is a report line
        self.assertIn("tank released for no free spot: no data in 1/10 runs", got.detail)
        self.assertIn("released for no free spot 0 times", gates()["C2"].detail)
        for field in ("post_turns", "skull_casts", "beam_left"):
            self.assertEqual(verdict("C4", set_82=mixed({"mech": {field: "na"}}, 1)), "no data", field)

    def test_c6_flat_amounts_are_reported_never_judged(self):
        flat = ["dojo_brc_flat spell=76478 amount=750", "dojo_brc_flat spell=77568 amount=-500"]
        g = gates([run(flat=flat) for _ in range(10)])["C6"]
        self.assertEqual(g.verdict, "report")
        self.assertIn("76478=750", g.detail)
        self.assertIn("77568=-500", g.detail)
        self.assertIn("76512=none", g.detail)
        self.assertEqual(verdict("C6", set_82=mixed({"flat": ["dojo_brc_flat spell=76478 amount=x"]}, 1)), "no data")

    def test_c7_pool_rolls(self):
        g = gates()["C7"]
        self.assertEqual(g.verdict, "pass")
        self.assertIn("repeats", g.detail)
        self.assertIn("18 pools", g.detail)
        short = ["dojo_brc_pool pool=900 spawned=0 limit=1 entries=", *POOLS[1:]]
        self.assertEqual(verdict("C7", set_82=mixed({"pools": short}, 1)), "fail")
        for pools in ([], [POOLS[0]], ["dojo_brc_pool pool=900 limit=1 entries=39978", *POOLS[1:]],
                      ["dojo_brc_pool pool=900 spawned=1 entries=39978", *POOLS[1:]], POOLS + [POOLS[0]],
                      ["dojo_brc_pool pool=900 spawned=1 limit=1 entries=39978,x", *POOLS[1:]],
                      ["dojo_brc_pool pool=900 spawned=1 limit=1 entries=39978,39979", *POOLS[1:]],
                      ["dojo_brc_pool pool=900 spawned=1 limit=1 entries=", *POOLS[1:]],
                      ["dojo_brc_pool pool=900 spawned=0 limit=0 entries=", *POOLS[1:]]):
            with self.subTest(pools=pools):
                self.assertEqual(verdict("C7", set_82=mixed({"pools": pools}, 1)), "no data")

    def test_c7_needs_the_eighteen_pools_of_the_installed_rows(self):
        """brc-12: ten runs that all lack the same pool agree with each other."""
        for pools in (POOLS[:17], [*POOLS, "dojo_brc_pool pool=918 spawned=1 limit=1 entries=39978"]):
            got = gates(set_82=[run(pools=pools) for _ in range(10)])["C7"]
            self.assertEqual(got.verdict, "no data", len(pools))
            self.assertIn(f"{len(pools)} pools", got.detail)
            short = ["dojo_brc_pool pool=900 spawned=0 limit=1 entries=", *pools[1:]]
            runs = [run(pools=short), *(run(pools=pools) for _ in range(9))]
            self.assertEqual(verdict("C7", set_82=runs), "fail", len(pools))  # as on main, whatever the count

    def test_c9_corla_beam(self):
        for hits, want in ((1, "pass"), (0, "fail"), (3, "pass")):
            self.assertEqual(verdict("C9", set_82=mixed({"mech": {"beam_on_player": hits}}, 1)), want, hits)
        self.assertEqual(verdict("C9", set_82=[run(skip=("corla",)) for _ in range(10)]), "no data")


class StimuliTest(unittest.TestCase):
    def stim(self, **changes):
        return {**STIMULI, **changes}

    def test_g8_every_wipe_and_restart_line(self):
        self.assertEqual(verdict("G8"), "pass")
        bad = "dojo_brc_stim name=restart obsidius_attackable=0 engaged=1 forced=0"
        self.assertEqual(verdict("G8", stimuli=self.stim(restart=STIMULI["restart"] + [bad])), "fail")
        self.assertEqual(verdict("G8", stimuli=self.stim(restart=[bad] + STIMULI["restart"])), "fail")
        self.assertEqual(verdict("G8", stimuli=self.stim(wipe=[])), "no data")
        short, wiped = "dojo_brc_stim name=wipe obsidius_attackable=1", bad.replace("restart", "wipe")  # one cut off
        for lost in ([], [short]):  # a line that fails does so whatever the other stimulus lacks (review of #807, I1)
            self.assertEqual(verdict("G8", stimuli=self.stim(wipe=lost, restart=[bad])), "fail")
            self.assertEqual(verdict("G8", stimuli=self.stim(restart=lost, wipe=[wiped])), "fail")
        self.assertEqual(gates(stimuli=self.stim(wipe=[], restart=[]))["G8"].detail,
                         "no wipe stimulus; no restart stimulus")
        for odd in ("obsidius_attackable=yes engaged=1 forced=0", "obsidius_attackable=1 engaged=1",
                    "obsidius_attackable=1 engaged=1 forced=x"):
            wipe = [f"dojo_brc_stim name=wipe {odd}"]
            self.assertEqual(verdict("G8", stimuli=self.stim(wipe=wipe)), "no data", odd)

    def test_g8_prints_the_forced_pulls_and_never_judges_them(self):
        """Rule G (PM, 2026-12-24)."""
        got = gates()["G8"]
        self.assertIn("wipe: attackable and engaged in 1/1, pulls forced 1", got.detail)
        self.assertIn("restart: attackable and engaged in 1/1, pulls forced 0", got.detail)
        both = ["dojo_brc_stim name=wipe obsidius_attackable=1 engaged=1 forced=2"]
        self.assertEqual(verdict("G8", stimuli=self.stim(wipe=both)), "pass")

    def test_g9_names_the_boss_with_nothing_to_check(self):
        """Rule C: Karsh leaves no aura on a player, so his quick kill's zero proves nothing."""
        self.assertIn("karsh: nothing to check", gates()["G9"].detail)
        for boss in ("romogg", "corla", "beauty", "obsidius"):
            self.assertNotIn(f"{boss}: nothing to check", gates()["G9"].detail)

    def test_g9_every_quick_kill_line(self):
        self.assertEqual(verdict("G9"), "pass")
        left = STIMULI["quickkill"][:4] + ["dojo_brc_stim name=quickkill boss=obsidius auras_left=1"]
        self.assertEqual(verdict("G9", stimuli=self.stim(quickkill=left)), "fail")
        self.assertEqual(verdict("G9", stimuli=self.stim(quickkill=STIMULI["quickkill"][:4])), "no data")
        early = STIMULI["quickkill"][:1] + ["dojo_brc_stim name=quickkill boss=corla auras_left=2"]
        got = gates(stimuli=self.stim(quickkill=early))["G9"]  # an aura left fails whatever boss is missing
        self.assertEqual(got.verdict, "fail")
        self.assertIn("corla=2", got.detail)
        self.assertIn("no quick kill of karsh, beauty, obsidius", got.detail)
        again = STIMULI["quickkill"] + ["dojo_brc_stim name=quickkill boss=karsh auras_left=2"]
        self.assertEqual(verdict("G9", stimuli=self.stim(quickkill=again)), "fail")
        odd = STIMULI["quickkill"] + ["dojo_brc_stim name=quickkill boss=nobody auras_left=0"]
        self.assertEqual(verdict("G9", stimuli=self.stim(quickkill=odd)), "no data")

    def test_every_stimulus_line_is_its_own_stimulus(self):
        restart_as_wipe = self.stim(wipe=["dojo_brc_stim name=restart obsidius_attackable=1 engaged=1 forced=0"])
        self.assertEqual(verdict("G8", stimuli=restart_as_wipe), "no data")
        nameless = self.stim(wipe=["dojo_brc_stim obsidius_attackable=1 engaged=1 forced=0"])
        self.assertEqual(verdict("G8", stimuli=nameless), "no data")
        wrong = self.stim(quickkill=STIMULI["quickkill"] + ["dojo_brc_stim name=wipe boss=karsh auras_left=0"])
        self.assertEqual(verdict("G9", stimuli=wrong), "no data")
        self.assertEqual(verdict("C8", stimuli=self.stim(puppy=["dojo_brc_stim name=xp beauty_out=1 pulls=2"])),
                         "no data")
        for level, want in ((80, "no data"), (81, "pass"), (82, "no data")):
            xp = [f"dojo_brc_stim name=xp level={level} gained=560000 gained5=560000 needed=1704400 dead_kills=0"]
            self.assertEqual(verdict("G10", stimuli=self.stim(xp=xp)), want, level)

    def test_g10_xp_edges(self):
        for gained, want in ((511319, "fail"), (511320, "pass"), (511321, "pass"), (613583, "pass"),
                             (613584, "pass"), (613585, "fail")):
            xp = [f"dojo_brc_stim name=xp level=81 gained={gained} gained5=560000 needed=1704400 dead_kills=0"]
            self.assertEqual(verdict("G10", stimuli=self.stim(xp=xp)), want, gained)
        for line in ("dojo_brc_stim name=xp level=81 gained5=560000 needed=1704400 dead_kills=0",
                     "dojo_brc_stim name=xp level=81 gained=abc gained5=560000 needed=1704400 dead_kills=0",
                     "dojo_brc_stim name=xp level=81 gained=560000 gained5=560000 needed=0 dead_kills=0",
                     "dojo_brc_stim name=xp level=81 gained=560000 gained5=560000 needed=1704400",
                     "dojo_brc_stim name=xp level=81 gained=560000 gained5=560000 needed=1704400 dead_kills=x",
                     "dojo_brc_stim name=xp level=81 gained=560000 gained5=abc needed=1704400 dead_kills=0"):
            self.assertEqual(verdict("G10", stimuli=self.stim(xp=[line])), "no data", line)
        self.assertEqual(verdict("G10", stimuli={}), "no data")
        two = STIMULI["xp"] + ["dojo_brc_stim name=xp level=81 gained=500000 gained5=500000 needed=1704400 dead_kills=0"]
        self.assertEqual(verdict("G10", stimuli=self.stim(xp=two)), "fail")

    def test_g10_judges_every_member_and_tells_who_was_dead_at_a_paid_kill(self):
        """main's verdict: a member paid too little fails the bar, dead at a kill or not. The kills it missed are printed."""
        dead = "dojo_brc_stim name=xp level=81 gained=300000 gained5=290000 needed=1704400 dead_kills=2"
        got = gates(stimuli=self.stim(xp=STIMULI["xp"] + [dead]))["G10"]
        self.assertEqual(got.verdict, "fail")
        self.assertIn("1/2 inside 30-36%", got.detail)
        self.assertIn("dead at a paid kill: 17.602% missed 2", got.detail)
        inside = "dojo_brc_stim name=xp level=81 gained=560000 gained5=530000 needed=1704400 dead_kills=1"
        self.assertEqual(verdict("G10", stimuli=self.stim(xp=[inside])), "pass")
        self.assertNotIn("dead at", gates()["G10"].detail)

    def test_g10_reads_the_share_of_five_living_members_as_well(self):
        """PM, 2026-12-24: the core pays the living more while a member is dead. The raw window stands, as on main, and the
        share as if all five were alive must be inside it too: this only ever tightens the verdict."""
        def g10(*lines):
            return gates(stimuli=self.stim(xp=[f"dojo_brc_stim name=xp level=81 {line} needed=1704400 dead_kills=0"
                                               for line in lines]))["G10"]
        for gained5, want in ((511319, "fail"), (511320, "pass"), (613584, "pass"), (613585, "fail")):
            self.assertEqual(g10(f"gained=560000 gained5={gained5}").verdict, want, gained5)
        lifted = g10("gained=520000 gained5=480000")
        self.assertEqual(lifted.verdict, "fail")
        self.assertIn("1/1 inside 30-36%: 30.509%", lifted.detail)
        self.assertIn("as if five were alive 0/1 inside 30-36%: 28.162%", lifted.detail)
        self.assertEqual(g10("gained=640000 gained5=560000").verdict, "fail", "the raw window stands")

    def test_g10_without_the_share_of_five_never_passes(self):
        """A line without it, or one whose rate the observer could not read, is no data; a known fail still fails."""
        def g10(*lines):
            return gates(stimuli=self.stim(xp=[f"dojo_brc_stim name=xp level=81 {line} needed=1704400 dead_kills=0"
                                               for line in lines]))["G10"]
        for unread in ("gained=560000", "gained=560000 gained5=na"):
            got = g10(unread)
            self.assertEqual(got.verdict, "no data", unread)
            self.assertIn("no share of five in 1/1 lines", got.detail)
            self.assertEqual(g10(unread, "gained=560000 gained5=560000").verdict, "no data", unread)
            self.assertEqual(g10(unread, "gained=560000 gained5=500000").verdict, "fail", unread)
        self.assertEqual(g10("gained=500000").verdict, "fail", "main fails it")
        self.assertEqual(g10("gained=500000 gained5=na").verdict, "fail")
        for damaged in ("gained5=EVIL", "gained5=", "gained5=-3", "gained5=5e5", "gained5=560000x"):
            with self.subTest(damaged=damaged):  # the review of #790, I1: main fails these, whatever the share says
                self.assertEqual(g10(f"gained=560000 {damaged}").verdict, "no data")
                self.assertEqual(g10(f"gained=300000 {damaged}").verdict, "fail")
                hidden = g10(f"gained=560000 {damaged}", "gained=300000 gained5=300000")
                self.assertEqual(hidden.verdict, "fail", "another member's fail stands")
                self.assertNotIn("EVIL", hidden.detail)

    def test_g10_takes_the_member_and_the_paying_kills_and_judges_neither(self):
        """The review of #790, M3: read for the rules PR, which will. An older line has neither."""
        def g10(*lines):
            return gates(stimuli=self.stim(xp=[f"dojo_brc_stim name=xp level=81 {line} needed=1704400 dead_kills=0"
                                               for line in lines]))["G10"]
        for gained, want in ((560000, "pass"), (500000, "fail")):
            paid = f"gained={gained} gained5={gained}"
            old = g10(paid)
            self.assertEqual(old.verdict, want)
            for more in ("member=2 paying_kills=60", "member=2", "paying_kills=60", "member=na paying_kills=na",
                         "member=EVIL paying_kills=-1", "member= paying_kills="):
                with self.subTest(gained=gained, more=more):
                    self.assertEqual(g10(f"{more} {paid}"), old)
        same = "member=1 paying_kills=60 gained=560000 gained5=560000"
        self.assertEqual(g10(same, same).verdict, "pass", "one member twice is the rules PR's to refuse")
        self.assertEqual(g10("member=1 member=2 gained=300000 gained5=300000").verdict, "no data", "as on main")

    def test_c8_puppy_after_both_pulls(self):
        self.assertEqual(verdict("C8"), "pass")
        for line, want in (("beauty_out=1 pulls=1", "fail"), ("beauty_out=1 pulls=3", "fail"),
                           ("beauty_out=0 pulls=2", "fail"), ("beauty_out=1", "no data"),
                           ("beauty_out=x pulls=2", "no data")):
            puppy = [f"dojo_brc_stim name=puppy {line}"]
            self.assertEqual(verdict("C8", stimuli=self.stim(puppy=puppy)), want, line)
        self.assertEqual(verdict("C8", stimuli=self.stim(puppy=[])), "no data")

    def test_the_stimulus_gates_alone_are_judge_s(self):
        """The stimulus runner judges G8, G9, G10 and C8 from its lines alone, exactly as judge() does."""
        alone = brc.stimulus_gates(STIMULI)
        self.assertEqual([g.name for g in alone], ["G8", "G9", "G10", "C8"])
        whole = gates()
        for g in alone:
            self.assertEqual(g, whole[g.name], g.name)
        bad = self.stim(puppy=["dojo_brc_stim name=puppy beauty_out=0 pulls=2"])
        self.assertEqual({g.name: g.verdict for g in brc.stimulus_gates(bad)}["C8"], "fail")
        self.assertEqual([g.verdict for g in brc.stimulus_gates({})], ["no data"] * 4)


class XpLinesTest(unittest.TestCase):
    XP = "dojo_brc_stim name=xp level=81 gained=560000 gained5=560000 needed=1704400 dead_kills=0"

    def runs(self):
        mech = "dojo_brc_mech instance=7 " + " ".join(f"{k}={v}" for k, v in GOOD_MECH.items())
        return [brc.Run(record={"instanceId": 7}, lines=[POOLS[0], self.XP, mech]),
                brc.Run(record=None, lines=[], crashed=True),
                brc.Run(record={"instanceId": 8}, lines=["dojo_brc_stim name=wipe obsidius_attackable=1 engaged=1",
                                                         "dojo_brc_stim name=xp level=81 gained=5 needed=9"])]

    def test_s5_s_lines_come_from_the_runs_spans(self):
        got, why = brc.xp_lines(self.runs(), cap=90)
        self.assertEqual(got, [self.XP, "dojo_brc_stim name=xp level=81 gained=5 needed=9"])
        self.assertEqual(why, "")
        self.assertEqual(brc.xp_lines([], cap=82), ([], ""))

    def test_below_cap_82_a_clear_at_81_is_no_data_never_a_fail(self):
        for cap in (80, 81):
            got, why = brc.xp_lines(self.runs(), cap=cap)
            self.assertEqual(got, [], cap)
            self.assertIn("82", why)
            self.assertEqual(verdict("G10", stimuli={**STIMULI, "xp": got}), "no data")
        self.assertEqual(brc.xp_lines(self.runs(), cap=82)[1], "")

    def test_a_malformed_xp_line_is_kept_for_the_judge_to_refuse(self):
        twice = "dojo_brc_stim name=xp level=81 gained=1 gained=2 needed=9"
        got, _ = brc.xp_lines([brc.Run(record={}, lines=[twice])], cap=90)
        self.assertEqual(got, [twice])
        self.assertEqual(verdict("G10", stimuli={**STIMULI, "xp": got}), "no data")


class LoadTest(unittest.TestCase):
    def test_a_boot_line_naming_a_brc_id_fails_the_load_gate(self):
        for line in ("Table `creature` has creature (GUID: 12) with wrong map", "Loaded 645 creature templates"):
            self.assertEqual(verdict("G1", boot=brc.Boot(lines=(READY,), errors=(line,))), "pass", line)
        for line in ("Creature (Entry: 39665) has wrong faction", "Table `creature` has creature (GUID: 1645001) x",
                     "Spell 76478 listed in `spell_script_names` does not exist",
                     "Script named 'boss_romogg' is not assigned in the database.", "Map 645 has no instance_template",
                     "Map (ID: 645) has no instance_template", "MapID: 645 missing", "areatrigger map_id=645 bad"):
            with self.subTest(line=line):
                g = gates(boot=brc.Boot(lines=(READY,), errors=(line,)))["G1"]
                self.assertEqual(g.verdict, "fail")
                self.assertNotIn(line, g.detail)

    def test_a_missing_or_truncated_boot_log_is_no_data(self):
        self.assertEqual(verdict("G1", boot=None), "no data")
        for lines in ((), ("Using configuration file worldserver.conf",), ("World Initialized",)):
            self.assertEqual(verdict("G1", boot=brc.Boot(lines=lines, errors=())), "no data", lines)
        named = brc.Boot(lines=("Using configuration file worldserver.conf",), errors=("Map 645 has no instance",))
        self.assertEqual(verdict("G1", boot=named), "no data")
        self.assertEqual(verdict("G1", boot=brc.Boot(lines=(READY,), errors=())), "pass")

    def test_every_boot_of_the_sets_is_judged(self):
        """brc-dojo-gate 2c (2026-12-22): G1 on every boot. The sets runner passes each session's boot: a BRC id in
        any initialised boot fails it, and otherwise one boot that never reached World Initialized is no data, so it
        never hides behind a boot that did."""
        clean = brc.Boot(lines=(READY,), errors=())
        hit = brc.Boot(lines=(READY,), errors=("Creature (Entry: 39665) has wrong faction",))
        short = brc.Boot(lines=("Using configuration file worldserver.conf",), errors=())
        self.assertEqual(verdict("G1", boot=(clean, clean, clean)), "pass")
        self.assertEqual(verdict("G1", boot=(clean,)), verdict("G1", boot=clean))
        self.assertEqual(verdict("G1", boot=(clean, hit, clean)), "fail")
        self.assertEqual(verdict("G1", boot=(clean, short)), "no data")
        self.assertEqual(verdict("G1", boot=(short, hit)), "fail")
        self.assertEqual(verdict("G1", boot=()), "no data")
        g = gates(boot=(clean, hit))["G1"]
        self.assertIn("boot 2", g.detail)
        self.assertNotIn("wrong faction", g.detail)

    def test_the_registered_id_counts_are_required(self):
        short = brc.LoadIds(entries=frozenset(range(39650, 39682)), guids=IDS.guids, spells=IDS.spells,
                            scripts=IDS.scripts)
        empty = brc.LoadIds(entries=frozenset(), guids=frozenset(), spells=frozenset(), scripts=frozenset())
        for ids in (short, empty, brc.LoadIds(IDS.entries, IDS.guids, IDS.spells, frozenset())):
            self.assertEqual(verdict("G1", ids=ids), "no data")


class InstanceFieldTest(unittest.TestCase):
    def test_an_instance_field_on_the_pool_and_mech_lines_parses_cleanly(self):
        def tagged(r):
            lines = [re.sub(r"^(dojo_brc_(?:pool|mech)) ", r"\1 instance=7 ", line) for line in r.lines]
            return brc.Run(record=r.record, lines=lines, manual=r.manual, crashed=r.crashed)
        plain = [run() for _ in range(10)]
        with_instance = [tagged(r) for r in plain]
        for r in with_instance:
            self.assertEqual(sum(line.startswith("dojo_brc_mech instance=7 ") for line in r.lines), 1)
            self.assertTrue(any(line.startswith("dojo_brc_pool instance=7 pool=") for line in r.lines))
        self.assertEqual({k: (g.verdict, g.detail) for k, g in gates(set_82=with_instance).items()},
                         {k: (g.verdict, g.detail) for k, g in gates(set_82=plain).items()})


class UnassembledRunTest(unittest.TestCase):
    def test_a_run_the_runner_could_not_assemble_is_no_data_for_every_line_gate(self):
        for keep_lines in (False, True):  # its lines, if any, are never read
            with self.subTest(keep_lines=keep_lines):
                runs = [run() for _ in range(10)]
                runs[2] = brc.Run(record=runs[2].record, lines=runs[2].lines if keep_lines else [],
                                  no_lines="instance 12: no mech line")
                got = gates(set_82=runs)
                for name in SET_BARS:
                    self.assertEqual((got[name].verdict, got[name].detail),
                                     ("no data", "run 3: instance 12: no mech line"), name)
                self.assertEqual(got["G2"].verdict, "pass")  # its record, which dungeon-clear writes, still counts


class SummaryTest(unittest.TestCase):
    def test_one_line_per_gate_in_order(self):
        text = brc.summary(brc.judge([run() for _ in range(10)], [run(level=80) for _ in range(5)], STIMULI, BOOT, IDS))
        self.assertEqual([line.split()[0] for line in text.splitlines()], list(brc.ORDER))
        self.assertEqual(text.count(" pass:") + text.count(" report:"), len(brc.ORDER))
        json.dumps([g.__dict__ for g in brc.judge([], [], {}, None, IDS)])

    def test_raw_log_values_never_reach_a_verdict(self):
        stim = {**STIMULI, "xp": ["dojo_brc_stim name=xp level=81 gained=EVIL needed=1704400"],
                "wipe": ["dojo_brc_stim name=wipe obsidius_attackable=SECRET engaged=1"]}
        runs = [run() for _ in range(9)] + [run(mech={"skull_casts": "HIDDEN"}, kill_ms={"romogg": "WORD"})]
        text = brc.summary(brc.judge(runs, [run(level=80) for _ in range(5)], stim, BOOT, IDS))
        for word in ("EVIL", "SECRET", "HIDDEN", "WORD"):
            self.assertNotIn(word, text)


# Round 0's Rom'ogg lines (registered 2026-12-22, before its run): diagnostics the observer writes for choosing the
# first tuning change. No gate reads them and no span breaks on them.
def round_zero_cast(pull, cast=1):
    return [f"dojo_brc_skull instance=1 pull={pull} cast={cast} at_ms=33000 chains_up=1 alive=5 in_reach=4 "
            "rooted_in_reach=3 in_danger=5",
            f"dojo_brc_skull_hit instance=1 pull={pull} cast={cast} player=12 role=t yd=3.40 rooted=1 plan=stuck "
            "raw_dmg=60000 hp=30000 max_hp=45000",
            f"dojo_brc_skull_landed instance=1 pull={pull} cast={cast} at_ms=45000 alive=5 in_reach=4 rooted_in_reach=3 "
            "free_out=1 rooted_out=0 hits=4 killed=2 killed_t=1 killed_h=1 killed_d=0 died_in_cast=0"]


def round_zero_end(pull, result):
    return [f"dojo_brc_chain instance=1 pull={pull} chain=1 up_ms=32000 end_ms=40000 killed=1 end=death anchor=aura "
            "dps_alive=3 dps_hit=2 tank_hit=1 heal_hit=0 dmg_d=1700 dmg_t=300 dmg_h=0 end_cause=killed first_d_ms=3400 "
            "first_t_ms=5400 first_h_ms=-1 on_chain=4 melee_far=1 no_los=0 heal_breaks=1 ranged_on_chain=1 "
            "burst_on_chain=2",
            f"dojo_brc_romogg instance=1 pull={pull} result={result} ms=41000 clock=cfh helpers=3 helpers_fighting=1 "
            "chains=1 chains_killed=1 skull_begun=2 skull_landed=1 skull_hits=4 chain_bots=2 run_bots=1 stuck_bots=2"]


ROUND_ZERO = [*round_zero_cast(1), *round_zero_end(1, "wipe")]


def with_round_zero(log):
    """The log as the observer writes it: each Rom'ogg pull's casts inside it, before its fight line, and its chain and
    romogg lines right after that fight line."""
    out = []
    for line in log:
        if line.startswith("dojo_brc_fight boss=romogg "):
            fields = dict(word.split("=", 1) for word in line.split()[1:])
            out += [*round_zero_cast(fields["pull"]), line, *round_zero_end(fields["pull"], fields["result"])]
        else:
            out.append(line)
    return out


# The chain window's lines (PM, 2026-12-25), as modules/mod-dojo/tests/TestBrc.cpp has them.
WINDOW = ["dojo_brc_window instance=1 pull=1 ms=33500 chains=1 casting=1 camp_yd=27.13 "
          "m=12/d/14.40/230.50/912.25/190.00/0/1/8/0/54785/boss/250;"
          "98/h/3.46/228.00/905.00/190.50/1/0/0/48782/0/none/-1",
          "dojo_brc_window instance=1 pull=1 ms=0 chains=0 casting=0 camp_yd=na m=none",
          "dojo_brc_spill instance=1 pull=1 chain=2 ms=8400 total=8400 early=3100 pets=1400 "
          "by=12/d/0/dot:47843/5200/2100,12/d/26125/spell:47468/1400/0,33/t/0/melee/900/100,98/h/0/none/900/900",
          "dojo_brc_spill instance=1 pull=1 chain=1 ms=0 total=0 early=0 pets=0 by=none"]


class ChainWindowLinesTest(unittest.TestCase):
    def test_no_verdict_changes_with_the_window_and_spill_lines(self):
        for label, kw in (("passing", {}), ("failing", {"killed": 0, "result": "wipe"})):
            with self.subTest(sets=label):
                plain = gates(set_82=[run(**kw) for _ in range(10)], set_80=[run(level=80, **kw) for _ in range(5)])
                more = gates(set_82=[run(extra=WINDOW, **kw) for _ in range(10)],
                             set_80=[run(level=80, extra=WINDOW, **kw) for _ in range(5)])
                self.assertEqual(more, plain)


class RoundZeroLinesTest(unittest.TestCase):
    def test_no_verdict_changes_with_the_romogg_lines(self):
        for label, kw in (("passing", {}), ("failing", {"killed": 0, "result": "wipe"})):
            with self.subTest(sets=label):
                plain = gates(set_82=[run(**kw) for _ in range(10)], set_80=[run(level=80, **kw) for _ in range(5)])
                more = gates(set_82=[run(extra=ROUND_ZERO, **kw) for _ in range(10)],
                             set_80=[run(level=80, extra=ROUND_ZERO, **kw) for _ in range(5)])
                self.assertEqual(more, plain)

    def test_no_verdict_changes_with_the_romogg_lines_inside_a_failing_set(self):
        shapes = (("a wipe, then the kill", {"wipes": ("romogg",)}, {"result": "success"}),
                  ("wiped out at Rom'ogg", {"wipes": ("romogg",), "skip": brc.BOSSES, "mech": False},
                   {"result": "wipe", "killed": 0}))
        for label, log_kw, rec_kw in shapes:
            with self.subTest(shape=label):
                log = lines(**log_kw)
                self.assertNotEqual(with_round_zero(log), log)
                plain = gates(set_82=[run(log=log, **rec_kw) for _ in range(10)],
                              set_80=[run(level=80, log=log, **rec_kw) for _ in range(5)])
                more = gates(set_82=[run(log=with_round_zero(log), **rec_kw) for _ in range(10)],
                             set_80=[run(level=80, log=with_round_zero(log), **rec_kw) for _ in range(5)])
                self.assertEqual(more, plain)
                self.assertTrue(any(g.verdict == "fail" for g in plain.values()), label)

    def test_a_span_carries_the_romogg_lines_unbroken(self):
        from leeroy_dojo.realm import brc_runs
        log = ["dojo_brc_pool instance=1 pool=900 spawned=1 limit=1 entries=39978", *ROUND_ZERO,
               mech_line().replace("dojo_brc_mech ", "dojo_brc_mech instance=1 ")]
        spans = brc_runs.spans(log)
        self.assertEqual(len(spans), 1)
        self.assertIsNone(spans[0].broken)
        self.assertEqual(spans[0].lines, log)


if __name__ == "__main__":
    unittest.main()
