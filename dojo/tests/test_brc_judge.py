"""The Blackrock Caverns gate's judge: the pre-registered bars (brc-dojo-gate.md, G1-G10 and C1-C9) over test runs.
Fail closed throughout: missing, empty, malformed or duplicate input reads "no data", never a pass."""

import json
import re
import unittest

import dc_way
from instance_lines import told
from leeroy_dojo.realm import brc

KILL_MS = {"romogg": 60000, "corla": 55000, "karsh": 70000, "beauty": 50000, "obsidius": 65000}
GOOD_MECH = dict(chain_up=1, chain_first=1, skull_casts=2, skull_hits=0, zealots_evolved=0, mind_controlled=0,
                 karsh_armour=1, karsh_stacks_max=5, obsidius_69=1, obsidius_34=1, dark_command_interrupts=2,
                 raz_area2=1, raz_stall_near=0, wardens_dead_at_engage=7, beam_left=2, beam_return_s_max=8,
                 zealot_unbeamed_s_max=4, flicker_max_10s=1, beam_on_player=1, tank_released=0, post_turns=2,
                 beam_left_other=0, beam_return_other_s_max=0, beam_plans=3, karsh_plans=2, raz_near_samples=6,
                 stall_samples=0)
# What a good run leaves at 0 and one line of the build has to show above it (gate rule H).
SHOWN = dict(skull_hits=1, zealots_evolved=1, mind_controlled=1, stall_samples=2)
# And the line that shows Go and Stuck told apart on their way in (C5). A real one, from the rounds of 2026-12-31.
ROMOGG = ("dojo_brc_romogg instance=1 pull=1 result=kill ms=66178 clock=cfh helpers=1 helpers_fighting=0 chains=1 "
          "chains_killed=1 skull_begun=1 skull_landed=1 skull_hits=0 chain_bots=5 run_bots=5 stuck_bots=4 danger_yd=13")
POOLS = ["dojo_brc_pool pool=900 spawned=1 limit=1 entries=39978", "dojo_brc_pool pool=901 spawned=2 limit=2 entries=39985,39986",
         *(f"dojo_brc_pool pool={pool} spawned=1 limit=1 entries=39978" for pool in range(902, 918))]
# What the mech line counts from a boss's pull on. It stays 0 in a run that ended before him.
COUNTED = {
    "romogg": ("chain_up", "chain_first", "skull_casts", "skull_hits"),
    "corla": ("zealots_evolved", "mind_controlled", "dark_command_interrupts", "beam_left", "beam_return_s_max",
              "zealot_unbeamed_s_max", "beam_on_player", "post_turns", "beam_left_other", "beam_return_other_s_max",
              "beam_plans"),
    "karsh": ("karsh_armour", "karsh_stacks_max", "karsh_plans", "tank_released"),
    "beauty": (),
    "obsidius": ("obsidius_69", "obsidius_34", "raz_area2", "wardens_dead_at_engage"),
}
CRASHED = {"record": None, "crashed": True, "log": []}  # a crashed run as the runner has it (runs.py): no line at all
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


def run(result=None, killed=None, duration=1800, deaths=0, level=82, record=True, manual=False, crashed=False,
        log=None, **log_kw):
    rec = record if record is not True else {
        **dc_way.ended("brc", killed, deaths, log_kw.get("skip", ())), "bossesTotal": 5, "durationS": duration,
        "level": level, "dungeon": "brc", **({"result": result} if result else {})}
    return brc.Run(record=rec, lines=log if log is not None else lines(**log_kw), manual=manual, crashed=crashed)


def mixed(bad: dict, count: int, **good):
    return [run(**bad) for _ in range(count)] + [run(**good) for _ in range(10 - count)]


def ended(before, **mech):
    """A run that ended before this boss, as the observer writes it. Before the first one it would have no encounter
    line (test_dc_record.py has those), so that run wiped on him."""
    rest = brc.BOSSES[brc.BOSSES.index(before):]
    return {"killed": len(brc.BOSSES) - len(rest), "skip": rest, "wipes": brc.BOSSES[:1] if len(rest) == 5 else (),
            "mech": {k: 0 for boss in rest for k in COUNTED[boss]} | mech}


STIMULI = {
    "wipe": ["dojo_brc_stim name=wipe obsidius_attackable=1 engaged=1 forced=1"],
    "restart": ["dojo_brc_stim name=restart obsidius_attackable=1 engaged=1 forced=0"],
    "quickkill": [f"dojo_brc_stim name=quickkill boss={b} auras_left=0" for b in brc.BOSSES],
    "puppy": ["dojo_brc_stim name=puppy beauty_out=1 pulls=2"],
    "xp": [f"dojo_brc_stim name=xp member={m} level=81 gained=560000 gained5=560000 needed=1704400 dead_kills=0 "
           "paying_kills=60" for m in range(1, 6)],
}
READY = "WORLD: World Initialized In 0 Minutes 41 Seconds"
BOOT = brc.Boot(lines=("Using configuration file worldserver.conf", READY), errors=())
IDS = brc.LoadIds(entries=frozenset(range(39650, 39683)), guids=frozenset(range(1645001, 1645212)),
                  spells=frozenset(range(76400, 76503)), scripts=frozenset({"boss_romogg"}))


def five():
    """Set B. Its last run shows the counts that a good run leaves at 0, and Rom'ogg's own line."""
    return [run(level=80) for _ in range(4)] + [run(level=80, mech=SHOWN, extra=[ROMOGG])]


def gates(set_82=None, set_80=None, stimuli=None, boot=BOOT, ids=IDS, named=()):
    return {g.name: g for g in brc.judge(set_82 if set_82 is not None else [run() for _ in range(10)],
                                         set_80 if set_80 is not None else five(),
                                         told("brc", STIMULI if stimuli is None else stimuli), boot, ids,
                                         *([named] if named else []))}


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
        for name, want in (("G2", "pass"), ("G5", "pass"), ("C1", "no data")):  # its lines here show five kills
            self.assertEqual(g[name].verdict, want, name)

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
        for name in ("G4", "G5", "G6", "G7", "C3", "C9"):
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
        got = gates(set_82=mixed({"skip": ("romogg",), "killed": 4}, 2))["G7"]
        self.assertIn("Skullcracker cast, nobody hit 8/10 (needs 8)", got.detail)
        self.assertEqual(got.verdict, "no data")  # the ratio holds; the chains need his kill in nine runs (rule E)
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
                for name in ("G7", "C1", "C3", "C4", "C5", "C9"):
                    self.assertEqual(g[name].verdict, "no data", name)
                self.assertEqual(g["C2"].verdict, "pass")  # nine clean runs decide eight of ten, whatever this one held
                self.assertIn("1 unread", g["C2"].detail)
                short = [run(mech={"karsh_stacks_max": 4}) for _ in range(2)]
                self.assertEqual(verdict("C2", set_82=short + [run() for _ in range(7)] + [bad]), "no data")


class ChecklistTest(unittest.TestCase):
    def test_c1_raz(self):
        self.assertEqual(verdict("C1"), "pass")
        self.assertEqual(verdict("C1", set_82=mixed({"mech": {"raz_area2": 0}}, 1)), "fail")
        self.assertEqual(verdict("C1", set_82=mixed({"mech": {"raz_stall_near": 1}}, 1)), "fail")
        self.assertEqual(verdict("C1", set_82=mixed(ended("obsidius", raz_stall_near=1), 1)), "pass")
        self.assertEqual(verdict("C1", set_82=[run(killed=4) for _ in range(10)]), "no data")

    def test_c1_leaves_a_run_out_only_if_its_lines_say_too_that_it_was_no_clear(self):
        """PM, 2026-12-31 (review of #884, M4): five kills in its record beside fewer in its lines, or the other way
        round, is unread. A breach in it still counts, where the record says that it was a clear."""
        cut = [x if "boss=karsh event=done" not in x else x[:-9] for x in lines()]
        early = ended("obsidius", raz_area2=1)
        for name, over in (("four kills", {"killed": 4}), ("a clear", {**early, "killed": 5}),
                           ("a damaged encounter line", {"log": cut}),
                           ("a damaged encounter line, no clear", {"log": cut, "killed": 4})):
            for mech in ({}, {"raz_area2": 0}):
                with self.subTest(run=name, mech=mech):
                    one = {**over, "mech": {**over.get("mech", {}), **mech}}
                    if "log" in one:
                        one["log"] = [mech_line(one["mech"]) if "_mech " in x else x for x in one["log"]]
                    got = gates(set_82=mixed(one, 1))["C1"]
                    clear = name in ("a clear", "a damaged encounter line")
                    self.assertEqual(got.verdict, "fail" if mech and clear else "no data", got.detail)
        self.assertEqual(verdict("C1", set_82=mixed(early, 1)), "pass")

    def test_c1_reads_a_run_with_five_kills_in_its_record_and_its_lines_whatever_its_time(self):
        """PM, 2026-12-31: over the limit it is no clear for G2, but its data is whole. So is that of a run that a
        person steered."""
        slow = {"duration": brc.CLEAR_LIMIT_S + 1}
        for name, over in (("slow", slow), ("a person's", {"manual": True})):
            for mech, want in (({}, "pass"), ({"raz_stall_near": 1}, "fail"), ({"raz_area2": 0}, "fail"),
                               ({"raz_near_samples": 2}, "no data")):
                with self.subTest(run=name, mech=mech):
                    got = gates(set_82=mixed({**over, "mech": mech}, 1))["C1"]
                    self.assertEqual(got.verdict, want, got.detail)
                    self.assertIn("cleared in 9/10 runs (needs 9)", got.detail)
        # It is no clear, so it doesn't count toward the nine: two of them leave C1 without a pass, as before.
        self.assertEqual(verdict("C1", set_82=mixed(slow, 2)), "no data")
        self.assertEqual(verdict("C1", set_82=mixed({**slow, "mech": {"raz_stall_near": 1}}, 2)), "fail")

    def test_c2_karsh_stacks(self):
        for stacks, count, want in ((4, 2, "pass"), (4, 3, "fail"), (6, 10, "pass"), (5, 10, "pass")):
            runs = mixed({"mech": {"karsh_stacks_max": stacks}}, count)
            self.assertEqual(verdict("C2", set_82=runs), want, (stacks, count))
        self.assertEqual(verdict("C2", set_82=mixed({"skip": ("karsh",)}, 3)), "fail")

    def test_c3_wardens(self):
        for wardens, want in ((7, "pass"), (6, "fail"), (8, "pass")):
            self.assertEqual(verdict("C3", set_82=mixed({"mech": {"wardens_dead_at_engage": wardens}}, 1)), want)

    def test_c3_reads_the_runs_that_engaged_obsidius_and_names_the_others(self):
        """Rule E (owner, 2026-12-24): one run may have ended before him."""
        missed = ended("obsidius")
        got = gates(set_82=mixed(missed, 1))["C3"]
        self.assertEqual(got.verdict, "pass")
        self.assertIn("Obsidius reached in 9/10 runs (needs 9), not run 1", got.detail)
        two = gates(set_82=mixed(missed, 2))["C3"]
        self.assertEqual(two.verdict, "no data")
        self.assertIn("Obsidius reached in 8/10 runs (needs 9), not run 1 2", two.detail)

    def test_c4_beam_waits(self):
        for back, want in ((19, "pass"), (20, "pass"), (21, "fail")):
            self.assertEqual(verdict("C4", set_82=mixed({"mech": {"beam_return_s_max": back}}, 1)), want, back)
        self.assertEqual(verdict("C4", set_82=mixed({"mech": {"beam_left": 1}}, 10)), "pass")
        for unbeamed, count, want in ((15, 10, "pass"), (16, 2, "pass"), (16, 3, "fail")):
            runs = mixed({"mech": {"zealot_unbeamed_s_max": unbeamed}}, count)
            self.assertEqual(verdict("C4", set_82=runs), want, (unbeamed, count))
        for field in ("beam_left", "beam_return_s_max", "zealot_unbeamed_s_max", "post_turns", "beam_left_other",
                      "beam_return_other_s_max"):
            self.assertEqual(verdict("C4", set_82=mixed({"mech": {field: None}}, 1)), "no data", field)

    NO_LEAVE = {"mech": {"beam_left": 0, "beam_return_s_max": 0}}

    def test_c4_needs_a_post_holders_leave_at_70_in_nine_runs(self):
        """Rule E (owner, 2026-12-24); the exposure stays at 70 stacks (PM, 15:42)."""
        got = gates(set_82=mixed(self.NO_LEAVE, 1))["C4"]
        self.assertEqual(got.verdict, "pass")
        self.assertIn("a post holder left at 70 stacks in 9/10 runs (needs 9), not run 1", got.detail)
        two = gates(set_82=mixed(self.NO_LEAVE, 2))["C4"]
        self.assertEqual(two.verdict, "no data")
        self.assertIn("8/10 runs (needs 9), not run 1 2", two.detail)

    def test_c4_fails_on_a_late_post_holder_at_any_count(self):
        for others in (self.NO_LEAVE, {"mech": False}):
            for count in (1, 5):
                runs = mixed(others, count)
                runs[-1] = run(mech={"beam_return_s_max": 21})
                self.assertEqual(verdict("C4", set_82=runs), "fail", (others, count))
        torn = {"mech": {"beam_left": 0, "beam_return_s_max": 21}}  # the two counts disagree: the late one still fails
        self.assertEqual(verdict("C4", set_82=mixed(torn, 1)), "fail")
        runs = mixed(self.NO_LEAVE, 7)
        runs[-3:] = [run(mech={"zealot_unbeamed_s_max": 16}) for _ in range(3)]
        self.assertEqual(verdict("C4", set_82=runs), "fail")

    def test_c4_keeps_only_post_holders_on_the_clock(self):
        """Owner, 2026-12-24: somebody who left without a post is printed, never judged, and tests nothing."""
        late = {"beam_left_other": 3, "beam_return_other_s_max": 90}
        got = gates(set_82=mixed({"mech": late}, 10))["C4"]
        self.assertEqual(got.verdict, "pass")
        self.assertIn("others 30, longest 90 s", got.detail)
        only_others = {"mech": {"beam_left": 0, "beam_return_s_max": 0, "beam_left_other": 1}}
        self.assertEqual(verdict("C4", set_82=mixed(only_others, 2)), "no data")

    def test_c4_counts_a_run_without_a_post_turn_among_the_two_slow_ones(self):
        """The fourth entry: it hasn't shown a clean fight. If it alone decides the bar, the bar reads no data."""
        idle = {"beam_left": 0, "beam_return_s_max": 0, "post_turns": 0}
        for slow, idle_unbeamed, want in ((1, 4, "pass"), (2, 4, "no data"), (1, 16, "pass"), (2, 16, "fail"),
                                          (3, 4, "fail")):
            runs = mixed({"mech": {"zealot_unbeamed_s_max": 16}}, slow)
            at_corla = ended("corla", **idle, zealot_unbeamed_s_max=idle_unbeamed)
            runs[-1] = run(**{**at_corla, "wipes": ("corla",)})
            self.assertEqual(verdict("C4", set_82=runs), want, (slow, idle_unbeamed))

    def test_c4_prints_the_post_turns(self):
        got = gates(set_82=mixed({"mech": {"post_turns": 5}}, 2))["C4"]
        self.assertEqual(got.verdict, "pass")
        self.assertIn("post turns a run 5 5 2 2 2 2 2 2 2 2", got.detail)
        self.assertIn("post turns a run", gates(set_82=mixed(self.NO_LEAVE, 3))["C4"].detail)
        for slow, count, want in ((0, 2, "pass"), (0, 3, "no data"), (16, 2, "pass"), (16, 3, "fail")):
            runs = mixed({"mech": {"post_turns": 0, "zealot_unbeamed_s_max": slow}}, count)
            got = gates(set_82=runs)["C4"]  # somebody left at 70 stacks all the same, so only the turns tell
            self.assertEqual(got.verdict, want, (slow, count))
            self.assertIn("post turns a run " + "0 " * count + "2", got.detail)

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
        for bad in ({"mech": {"beam_plans": 0}}, {"mech": {"karsh_plans": 0}}, ended("corla"), ended("karsh")):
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

    # What shows that a flicker would be counted (PM, 2026-12-31)

    LACKS = "no whole dojo_brc_romogg line of this build has run_bots and stuck_bots above 0"
    IN_NO_WORLD = "shown only by the native unit tests (BrcFlicker...), in no world"
    ACCEPTED = "accepted as an exception (PM, 2026-12-31)"  # why it passes all the same

    def c5(self, line, where="set_80", mech=None):
        """C5 on a build in which this line of Rom'ogg's is the only one, and stands there."""
        kw = dict(set_82=[run(mech=mech) for _ in range(10)], set_80=[run(level=80, mech=mech) for _ in range(5)])
        if where == "stimuli":
            kw["stimuli"] = {**STIMULI, "wipe": [*STIMULI["wipe"], line]}
        elif where == "named":
            kw["named"] = [line]
        else:
            kw[where][-1] = run(level=80 if where == "set_80" else 82, mech=mech, extra=[line])
        return gates(**kw)["C5"]

    def test_c5_needs_go_and_stuck_told_apart_once_in_the_build(self):
        bare = gates(set_80=[run(level=80, mech=SHOWN) for _ in range(5)])["C5"]
        self.assertEqual((bare.verdict, self.LACKS in bare.detail), ("no data", True), bare.detail)
        self.assertNotIn(self.ACCEPTED, bare.detail)
        for where in ("set_82", "set_80", "stimuli", "named"):
            with self.subTest(where=where):
                got = self.c5(ROMOGG, where)
                self.assertEqual((got.verdict, self.LACKS in got.detail), ("pass", False), got.detail)

    def test_a_line_of_his_that_is_cut_glued_damaged_or_unknown_tells_nothing_apart(self):
        for line in (ROMOGG.replace("run_bots=5", "run_bots=0"), ROMOGG.replace("stuck_bots=4", "stuck_bots=0"),
                     ROMOGG.replace("run_bots=5", "run_bots=na"), ROMOGG.replace("stuck_bots=4", "stuck_bots=na"),
                     ROMOGG.replace("run_bots=5", "run_bots="), ROMOGG.replace("run_bots=5", "run_bots=x"),
                     ROMOGG.replace(" stuck_bots=4", ""), ROMOGG[:ROMOGG.index(" danger_yd")], ROMOGG[:-2],
                     ROMOGG + " run_bots=5", ROMOGG + "dojo_brc_end", ROMOGG + " and more", "0.0 yd " + ROMOGG,
                     "hp=9" + ROMOGG, ROMOGG.replace("result=kill", "result=none"), ROMOGG.replace("ms=66178", "ms=x"),
                     ROMOGG.replace("dojo_brc_romogg", "dojo_brc_romog")):
            for where in ("set_80", "named"):
                with self.subTest(line=line, where=where):
                    got = self.c5(line, where)
                    self.assertEqual((got.verdict, self.LACKS in got.detail), ("no data", True), got.detail)
        apart = [ROMOGG.replace("run_bots=5", "run_bots=0"), ROMOGG.replace("stuck_bots=4", "stuck_bots=0")]
        self.assertEqual(self.c5("", "set_80").verdict, "no data")
        self.assertEqual(gates(set_80=[run(level=80)] * 5, named=apart)["C5"].verdict, "no data")  # one line has both

    def test_a_flicker_seen_fails_c5_whatever_the_build_shows(self):
        got = gates(set_82=mixed({"mech": {"flicker_max_10s": 4}}, 1), set_80=[run(level=80) for _ in range(5)])["C5"]
        self.assertEqual(got.verdict, "fail")

    def test_c5_says_that_its_count_was_shown_in_no_world_until_the_build_has_one_above_0(self):
        for flicker, said in ((0, True), ("na", True), (1, False), (3, False), (4, False)):
            for where in ("set_82", "set_80", "stimuli", "named"):
                with self.subTest(flicker=flicker, where=where):
                    quiet = {"flicker_max_10s": 0}
                    kw = dict(set_82=[run(mech=quiet) for _ in range(10)],
                              set_80=[run(level=80, mech=quiet, extra=[ROMOGG]) for _ in range(5)])
                    line = mech_line({"flicker_max_10s": flicker})
                    if where == "stimuli":
                        kw["stimuli"] = {**STIMULI, "wipe": [*STIMULI["wipe"], line]}
                    elif where == "named":
                        kw["named"] = [line]
                    else:
                        kw[where][0] = run(level=80 if where == "set_80" else 82, mech={"flicker_max_10s": flicker},
                                           extra=[ROMOGG])
                    got = gates(**kw)["C5"]
                    self.assertEqual(self.IN_NO_WORLD in got.detail, said, got.detail)
                    want = "pass" if where != "set_82" else {"na": "no data", 4: "fail"}.get(flicker, "pass")
                    self.assertEqual(got.verdict, want, got.detail)  # the words alone change no verdict
                    self.assertEqual(self.ACCEPTED in got.detail, said and want == "pass", got.detail)

    def test_a_plan_counter_two_instances_shared_never_reads_as_zero(self):
        got = gates(set_82=mixed({"mech": {"tank_released": "na"}}, 1))["C2"]
        self.assertEqual(got.verdict, "pass")  # C2's count is a report line
        self.assertIn("tank released for no free spot: no data in 1/10 runs", got.detail)
        self.assertIn("released for no free spot 0 times", gates()["C2"].detail)
        for field in ("post_turns", "skull_casts", "beam_left"):
            self.assertEqual(verdict("C4", set_82=mixed({"mech": {field: "na"}}, 1)), "no data", field)


class LateFightTest(unittest.TestCase):
    """Rule E (owner, 2026-12-24): a bar over every kill reads the runs that got there and needs nine of set A's ten."""
    BARS = (("C3", "obsidius", {"wardens_dead_at_engage": 6}), ("C9", "corla", {"beam_on_player": 0}),
            ("G7", "karsh", {"karsh_armour": 0}), ("G7", "obsidius", {"obsidius_69": 0}),
            ("G7", "romogg", {"chain_first": 0}), ("C1", None, {"raz_area2": 0}), ("C1", None, {"raz_stall_near": 1}))

    def missed(self, boss):
        """A run that ended before the boss, or for C1 one that is no clear."""
        return ended(boss or "obsidius")

    def test_nine_clean_runs_and_one_that_never_got_there_pass_and_eight_are_no_data(self):
        for name, boss, _ in self.BARS:
            for count, want in ((1, "pass"), (2, "no data")):
                with self.subTest(name=name, boss=boss, count=count):
                    got = gates(set_82=mixed(self.missed(boss), count))[name]
                    if boss and name != "C3":
                        self.assertIn(f"{boss} killed in {10 - count}/10 runs (needs 9)", got.detail)
                    if boss == "romogg" and count == 2:  # two runs without a kill also fail G7's "9 of 10" row
                        want = "fail"
                    self.assertEqual(got.verdict, want, got.detail)

    def test_a_breach_fails_at_any_count_and_beside_an_unread_run(self):
        for name, boss, bad in self.BARS:
            for others in (self.missed(boss), {"mech": False}):
                for count in (1, 2):
                    with self.subTest(name=name, bad=bad, others=others, count=count):
                        runs = mixed(others, count)
                        runs[-1] = run(mech=bad)
                        self.assertEqual(verdict(name, set_82=runs), "fail")

    def test_an_unread_run_is_not_one_that_never_got_there(self):
        """Lines lost, not a fight never reached: the record counts more kills than the lines tell."""
        for name, boss, _ in self.BARS:
            with self.subTest(name=name, boss=boss):
                self.assertEqual(verdict(name, set_82=mixed({"mech": False}, 1)), "no data")
                if boss:
                    got = gates(set_82=mixed({"skip": (boss,), "killed": 5}, 1))[name]
                    self.assertEqual(got.verdict, "no data", got.detail)
                    self.assertIn("1 unread", got.detail)

    def test_a_run_that_lost_only_some_lines_of_a_boss_did_get_there(self):
        """Whatever still names the boss (another event, the fight line, the counter written at his engage) shows that
        the run got there: without its engage line it is unread, and a breach that it shows still fails."""
        def torn(gone, **kw):
            return run(log=[line for line in lines(**kw) if not ("boss=obsidius" in line and gone(line))],
                       killed=4 if kw.get("wipes") else 5)
        wiped = dict(skip=("obsidius",), wipes=("obsidius",))
        for name, gone, kw in (("the engage of a kill", lambda x: "event=engage" in x, {}),
                               ("the engage of a wipe", lambda x: "event=engage" in x, wiped),
                               ("all but the fight line", lambda x: "brc_encounter" in x, wiped),
                               ("all but the wipe line", lambda x: "event=wipe" not in x, wiped),
                               ("every line", lambda x: True, wiped)):
            with self.subTest(name=name):
                got = gates(set_82=[torn(gone, **kw)] + [run() for _ in range(9)])["C3"]
                self.assertEqual(got.verdict, "no data", got.detail)
                self.assertIn("run 1: Obsidius's engage line is lost", got.detail)
                early = torn(gone, **kw, mech={"wardens_dead_at_engage": 6})
                self.assertEqual(verdict("C3", set_82=[early] + [run() for _ in range(9)]), "fail")

    # Each names a pull of the boss: the observer's other lines, whole or cut after the name.
    LINES = ("dojo_brc_fight boss={} pull=1 result=wipe ms=40000 tank_loss_pct_s=4.00", "dojo_brc_fight boss={}",
             "dojo_brc_end instance=7 pull=1 boss={} result=reset ms=21500 boss_pct=99.50 alive=5 raz=2",
             "dojo_brc_end instance=7 pull=1 boss={}",
             "dojo_brc_state instance=7 pull=1 boss={} ms=0 at=engage boss_pct=100.00 trash=none m=none",
             "dojo_brc_trash instance=7 pull=1 boss={} ms=900 event=join entry=39994 spawn=1 reason=assist",
             "dojo_brc_death instance=7 pull=1 boss={} at_ms=21000 player=12 role=t killer=39705 taken=39705=90000",
             "dojo_brc_death instance=7 pull=1 boss={}")
    # And the lines of one boss alone, which don't name him in a field.
    OWN = {"corla": ("dojo_brc_beam instance=7 pull=1 member=12 post=0 stacks=71 left_ms=900 back_ms=-1 ended=over "
                     "died=0 feared=0", "dojo_brc_beam", "dojo_brc_flat spell=76561 amount=4000"),
           "karsh": ("dojo_brc_karsh instance=7 pull=1 heatwave_hits=2", "dojo_brc_karsh"),
           "beauty": ("dojo_brc_beauty instance=7 pull=1 splash_hits=3", "dojo_brc_beauty",
                      "dojo_brc_roar instance=7 pull=1 ms=36012 tank=1 heal=0", "dojo_brc_roar"),
           "obsidius": ("dojo_brc_obsidius instance=7 pull=1 twitchy_t=0", "dojo_brc_obsidius")}

    def test_whatever_tells_of_obsidius_says_that_the_run_got_to_him(self):
        """C3 with his encounter lines lost. The wardens' count is read at his engage, so its 0 is a breach."""
        for line in (*self.LINES, *self.OWN["obsidius"]):
            for wardens, want in ((0, "fail"), (7, "no data")):
                with self.subTest(line=line, wardens=wardens):
                    late = ended("obsidius", wardens_dead_at_engage=wardens) | {"extra": [line.format("obsidius")]}
                    got = gates(set_82=mixed(late, 1))["C3"]
                    self.assertEqual(got.verdict, want, got.detail)
                    self.assertIn("run 1: Obsidius's engage line is lost", got.detail)
        for count in ("raz_area2", "obsidius_69", "obsidius_34"):
            with self.subTest(count=count):
                got = gates(set_82=mixed(ended("obsidius", **{count: 1}), 1))["C3"]
                self.assertEqual(got.verdict, "fail", got.detail)

    def test_a_run_that_got_past_a_boss_is_not_one_that_never_got_there(self):
        """No kill of his in its lines and as many in its record, but a boss behind him was fought: this map has no
        mask to say that he was never killed, so the run is unread."""
        for name, boss, _ in self.BARS:
            for later in brc.BOSSES[brc.BOSSES.index(boss) + 1:] if boss else ():
                past = [ended(boss) | {"wipes": (later,)}, {"skip": (boss,), "killed": 4},
                        *(ended(boss) | {"extra": [line.format(later)]} for line in
                          (*self.LINES[1:], *self.OWN[later])),
                        *(ended(boss, **{count: 1}) for count in COUNTED[later])]
                for over in past:
                    with self.subTest(name=name, boss=boss, over=over):
                        got = gates(set_82=mixed(over, 1))[name]
                        self.assertEqual(got.verdict, "no data", got.detail)

    def test_beauty_s_roar_says_that_the_run_got_past_karsh(self):
        """Codex's P1 on #860: nine good runs, and one whose lines end at Karsh but for a roar, which only Beauty's open
        pull has. It got past him, so his missing result is unread, and it isn't left out as one that ended before him.
        The same with the line cut short, and with a member who was dead or not there."""
        line = "dojo_brc_roar instance=7 pull=1 ms=36012 tank=1 heal=0"
        for roar in (line, line.replace("heal=0", "heal=na"), line[:line.index(" ms")], "x hp=9" + line):
            with self.subTest(line=roar):
                got = gates(set_82=mixed(ended("karsh") | {"extra": [roar]}, 1))["G7"]
                self.assertEqual(got.verdict, "no data", got.detail)

    def test_rom_ogg_s_own_line_names_his_kill_but_not_a_lost_pull_s(self):
        for result, want in (("kill", "no data"), ("wipe", "pass")):
            line = f"dojo_brc_romogg instance=7 pull=1 result={result} ms=41057 chain_t=9000"
            got = gates(set_82=mixed(ended("romogg") | {"extra": [line]}, 1))["G7"]
            self.assertEqual(got.verdict, want, got.detail)

    def test_a_plan_counter_that_reads_na_never_says_how_far_a_run_got(self):
        """PM, 2026-12-25: na is a count that could not be read, since a second instance was open. The run is unread in
        every bar that would leave it out as one that never got there. C1 leaves out a run that was no clear, which no
        plan counter could tell."""
        never = [(name, boss, self.missed(boss), bad) for name, boss, bad in self.BARS if boss]
        never += [(name, "none", {"mech": {"beam_left": 0, "beam_return_s_max": 0}}, {"beam_return_s_max": 21})
                  for name in ("C4",)]
        for count in ("flicker_max_10s", "tank_released", "beam_plans", "karsh_plans"):
            for name, boss, early, bad in never:
                with self.subTest(count=count, name=name, boss=boss):
                    self.assertEqual(verdict(name, set_82=mixed(early, 1)), "pass")
                    shared = {**early, "mech": {**early["mech"], count: "na"}}
                    got = gates(set_82=mixed(shared, 1))[name]
                    self.assertEqual(got.verdict, "no data", got.detail)
                    if name in ("C3", "C4"):
                        self.assertIn("run 1: a second instance was open, so its plan counters cannot tell", got.detail)
                    self.assertEqual(verdict(name, set_82=mixed(shared, 1)[:9] + [run(mech=bad)]), "fail")
            with self.subTest(count=count, name="C1"):
                self.assertEqual(verdict("C1", set_82=mixed(ended("obsidius", **{count: "na"}), 1)), "pass")
            with self.subTest(count=count, name="good runs"):  # it takes nothing from a run that got there
                got = gates(set_82=mixed({"mech": {count: "na"}}, 10))
                self.assertEqual({got[name].verdict for name in ("G7", "C1", "C2", "C3", "C4", "C9")}, {"pass"})

    def test_only_gravity_strike_s_flat_amount_is_corla_s(self):
        """The other flat amounts are trash's and name no boss: a run ended at Rom'ogg stays one that got no further."""
        for spell in brc.FLAT_SPELLS:
            got = gates(set_82=mixed(ended("romogg") | {"extra": [f"dojo_brc_flat spell={spell} amount=900"]}, 1))["G7"]
            self.assertEqual(got.verdict, "no data" if spell == 76561 else "pass", (spell, got.detail))

    def test_a_crashed_run_has_no_line_and_leaves_these_bars_no_data(self):
        """It is a failed run, not a missing one, only where the record counts."""
        got = gates(set_82=mixed(CRASHED, 1))
        self.assertEqual({name: got[name].verdict for name in ("G2", "G7", "C1", "C3", "C4", "C9")},
                         {"G2": "pass", **dict.fromkeys(("G7", "C1", "C3", "C4", "C9"), "no data")})

    def test_a_beam_line_from_a_post_at_70_stacks_says_that_c4_s_moment_came(self):
        """The count says that nobody left a post at 70 stacks, a line of that run that somebody did: unread, not left
        out. A leave from no post or under 70 stacks is not what C4 reads."""
        beam = ("dojo_brc_beam instance=7 pull=1 member=12 post={} stacks={} left_ms=900 back_ms=2000 ended=back "
                "died=0 feared=0")
        idle = {"mech": {"beam_left": 0, "beam_return_s_max": 0}}
        for line, want in ((beam.format(1, 70), "no data"), (beam.format(1, 83), "no data"),
                           (beam.format(1, 69), "pass"), (beam.format(0, 83), "pass"),
                           ("dojo_brc_beam instance=7 pull=1 member=12", "no data"),
                           ("dojo_brc_beam instance=7 pull=1 member=12 post=1 stacks=8", "no data")):
            with self.subTest(line=line):
                got = gates(set_82=mixed(idle | {"extra": [line]}, 1))["C4"]
                self.assertEqual(got.verdict, want, got.detail)
                late = [run(**idle, extra=[line]), run(mech={"beam_return_s_max": 21}), *(run() for _ in range(8))]
                self.assertEqual(verdict("C4", set_82=late), "fail")

    def test_an_end_line_alone_names_a_kill_but_not_a_lost_pull_s(self):
        """A run whose end line says kill, or whose encounter lines know nothing of the pull that ended or don't end it
        themselves (review of #884, I1), lost lines."""
        end = "dojo_brc_end instance=7 pull=1 boss={} result={} ms=21500 boss_pct=0.00 alive=5 raz=1"
        engage = "brc_encounter boss={} event=engage ms=0 alive=5 deaths=0"
        for name, boss, _ in self.BARS:
            if boss and name != "C3":
                for result, first, want in (("kill", (), "no data"), ("kill", (engage,), "no data"),
                                            ("reset", (), "no data"), ("reset", (engage,), "no data")):
                    if boss == "romogg" and (result, first) == ("reset", ()):
                        want = "pass"  # his encounter lines tell of a wipe
                    with self.subTest(name=name, boss=boss, result=result, engaged=bool(first)):
                        over = ended(boss) | {"extra": [x.format(boss, result) for x in (*first, end)]}
                        got = gates(set_82=mixed(over, 1))[name]
                        self.assertEqual(got.verdict, want, got.detail)

    def test_a_fight_line_alone_still_names_a_kill(self):
        """Also when the record counts no more kills than the torn lines do, and in a run that ended behind him."""
        for boss, name in (("corla", "C9"), ("karsh", "G7")):
            after = ended(brc.BOSSES[brc.BOSSES.index(boss) + 1])
            log = [line for line in lines(skip=after["skip"], mech=after["mech"])
                   if not ("brc_encounter" in line and f"boss={boss}" in line)]
            for record in (dict(killed=after["killed"] - 1), dict(record=None)):
                got = gates(set_82=[run(log=log, **record)] + [run() for _ in range(9)])[name]
                self.assertEqual(got.verdict, "no data", (record, got.detail))

    def test_without_its_record_a_run_may_have_lost_a_boss_s_lines(self):
        """The record's kill count tells a loss from a fight never reached. Without a usable one the run is unread for
        every boss that its lines don't show, whatever the reason."""
        for name, boss, _ in self.BARS:
            if boss:
                for record in (None, {"bossesKilled": "?", "durationS": 1800, "deaths": []}):
                    with self.subTest(name=name, boss=boss, record=record):
                        got = gates(set_82=mixed(self.missed(boss) | {"record": record}, 1))[name]
                        self.assertEqual(got.verdict, "no data", got.detail)

    def test_an_eight_in_ten_bar_is_no_data_only_if_the_unread_run_could_decide_it(self):
        for unread in ({"mech": False}, {"log": [line for line in lines() if "brc_encounter" not in line]}):
            for short, want in ((0, "pass"), (1, "pass"), (2, "no data"), (3, "fail")):
                runs = mixed({"mech": {"karsh_stacks_max": 4}}, short)
                runs[-1] = run(**unread)
                got = gates(set_82=runs)["C2"]
                self.assertEqual(got.verdict, want, (short, got.detail))
                self.assertIn("run 10: ", got.detail)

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


class FloorsTest(unittest.TestCase):
    """Gate rule H (2026-12-24): a bar that passes on a 0 shows that the count behind it does count."""
    BUILD = {"skull_hits": {"G7"}, "zealots_evolved": {"G7"}, "mind_controlled": {"G7"},
             "zealot_unbeamed_s_max": {"G7", "C4"}, "stall_samples": {"C1"}}

    def zero(self, count):
        """Both sets with this count at 0 in every run, and the others as they are."""
        return {"set_82": [run(mech={count: 0}) for _ in range(10)],
                "set_80": [run(level=80, mech={**SHOWN, count: 0}, extra=[ROMOGG]) for _ in range(5)]}

    def test_a_count_never_above_0_in_the_build_leaves_its_bars_without_data(self):
        for count, names in self.BUILD.items():
            with self.subTest(count=count):
                bars = gates(**self.zero(count))
                for name in names:
                    self.assertEqual(bars[name].verdict, "no data", bars[name].detail)
                    self.assertIn(f"{count} never above 0 in this build", bars[name].detail)
                self.assertEqual({k for k, bar in bars.items() if bar.verdict not in ("pass", "report")}, names)

    def test_one_line_of_the_build_above_0_is_enough_wherever_it_stands(self):
        for count, names in self.BUILD.items():
            for where in ("set_82", "set_80", "stimuli", "named"):
                with self.subTest(count=count, where=where):
                    kw = self.zero(count)
                    if where == "stimuli":
                        kw["stimuli"] = {**STIMULI, "wipe": [*STIMULI["wipe"], mech_line({**SHOWN, count: 1})]}
                    elif where == "named":
                        kw["named"] = [mech_line({**SHOWN, count: 1})]
                    else:
                        kw[where][-1] = run(level=80 if where == "set_80" else 82, mech={**SHOWN, count: 1})
                    self.assertEqual({gates(**kw)[name].verdict for name in names}, {"pass"})

    def test_a_line_that_is_lost_or_cannot_be_read_shows_nothing(self):
        for count, names in self.BUILD.items():
            for gone in (False, {**SHOWN, count: 1, "chain_up": "x"}, {**SHOWN, count: "x"}, {**SHOWN, count: None}):
                with self.subTest(count=count, gone=gone):
                    kw = self.zero(count)
                    kw["set_80"][0] = run(level=80, mech=gone)
                    if gone:
                        kw["stimuli"] = {**STIMULI, "wipe": [*STIMULI["wipe"], mech_line(gone)]}
                    self.assertEqual({gates(**kw)[name].verdict for name in names}, {"no data"})

    def test_a_missing_proof_never_hides_a_fail(self):
        for count, name, bad in (("skull_hits", "G7", {"zealots_evolved": 1}),
                                 ("zealots_evolved", "G7", {"chain_first": 0}),
                                 ("zealot_unbeamed_s_max", "C4", {"beam_return_s_max": 21}),
                                 ("stall_samples", "C1", {"raz_stall_near": 1}),
                                 ("stall_samples", "C1", {"raz_area2": 0})):
            with self.subTest(count=count, bad=bad):
                kw = self.zero(count)
                kw["set_82"][:3] = [run(mech={count: 0, **bad}) for _ in range(3)]
                self.assertEqual(verdict(name, **kw), "fail")

    def test_a_hit_that_the_count_lacks_leaves_the_run_unread(self):
        """The landed line that contradicts itself, and any other line that tells of a hit by the blow (75428)."""
        landed = ("dojo_brc_skull_landed instance=1 pull=2 cast=1 at_ms=45000 alive=5 in_reach=4 rooted_in_reach=3 "
                  "free_out=1 rooted_out=0 hits={} killed={} killed_t=0 killed_h=0 killed_d=0 died_in_cast=0")
        dead = "dojo_brc_death instance=1 pull=2 boss=romogg at_ms=45403 player=210 role=d killer=39665 blow={} alive=4"
        told = (landed.format(0, 1), landed.format(2, 0), *round_zero_cast(2)[1:2], *round_zero_end(2, "kill")[1:],
                "x hp=9" + landed.format(2, 0), "x hp=9" + round_zero_cast(2)[1],
                dead.format("spell:75428 blow_dmg=33818 overkill=26073 taken5=39665/spell:75428=33818"),
                dead.format("melee blow_dmg=818 overkill=73 taken5=39665/spell:75428=33818,39982/melee=6724"))
        for line in told:
            with self.subTest(line=line):
                got = gates(mixed({"extra": [line]}, 3))["G7"]
                self.assertEqual(got.verdict, "no data", got.detail)
                self.assertIn("nobody hit 7/10 (needs 8), 3 unread, 3 with a hit that skull_hits lacks", got.detail)
                self.assertEqual(verdict("G7", set_82=mixed({"extra": [line]}, 2)), "pass")  # eight others were clean
                runs = mixed({"extra": [line]}, 1)
                runs[1:4] = [run(mech={"skull_hits": 1}) for _ in range(3)]
                self.assertEqual(verdict("G7", set_82=runs), "fail")
                # A run that isn't clean anyway stays so: the hit makes no unread run of it that could still pass.
                for other in ({"mech": {"skull_casts": 0}}, {"skip": ("romogg",)}):
                    runs = mixed({"extra": [line], **other}, 2)
                    runs[2] = run(mech={"skull_hits": 1})
                    got = gates(runs)["G7"]
                    self.assertEqual(got.verdict, "fail", got.detail)
        for line in (landed.format(0, 0), dead.format("melee blow_dmg=818 overkill=73 taken5=39982/melee=6724"),
                     *round_zero_end(2, "kill", hits=0)[1:]):
            with self.subTest(line=line):
                self.assertIn("nobody hit 10/10", gates(mixed({"extra": [line]}, 3))["G7"].detail)

    def test_c1_needs_dungeon_clear_read_beside_raz_for_three_seconds(self):
        """The one recorded kill of Rom'ogg that has a reading there has four seconds of it."""
        for seconds, want in ((4, "pass"), (3, "pass"), (2, "no data"), (0, "no data"), (None, "no data"),
                              ("x", "no data")):
            with self.subTest(seconds=seconds):
                got = gates(mixed({"mech": {"raz_near_samples": seconds}}, 1))["C1"]
                self.assertEqual(got.verdict, want, got.detail)
                if want == "no data":
                    self.assertIn("no stall beside Raz 9/9, 1 unread, 1 under 3 s beside him", got.detail)
                    broke = {"mech": {"raz_near_samples": seconds, "raz_stall_near": 1}}
                    self.assertEqual(verdict("C1", set_82=mixed(broke, 1)), "fail")
        short = {"killed": 4, "skip": ("obsidius",), "mech": {"raz_near_samples": 0}}  # no clear: C1 leaves it out
        self.assertEqual(verdict("C1", set_82=mixed(short, 1)), "pass")

    def test_a_stall_in_dungeon_clear_s_own_record_has_to_be_in_the_stall_count(self):
        for where in ("set_82", "set_80"):
            for mech, want in (({"stall_samples": 0}, "no data"), ({"stall_samples": None}, "no data"),
                               ({"stall_samples": 7}, "pass")):
                with self.subTest(where=where, mech=mech):
                    kw = {"set_82": [run() for _ in range(10)], "set_80": five()}
                    kw[where][0] = run(level=80 if where == "set_80" else 82, killed=4, skip=("obsidius",), mech=mech)
                    kw[where][0].record["stallAtEnd"] = "no path to the next boss"
                    got = gates(**kw)["C1"]
                    self.assertEqual(got.verdict, want, got.detail)
                    if want == "no data":
                        self.assertIn("1 run ended in a stall that stall_samples lacks", got.detail)

    def test_a_record_that_does_not_say_whether_its_run_ended_in_a_stall_is_no_quiet_one(self):
        """Dungeon-clear always writes `stallAtEnd`, empty without a stall."""
        for where in ("set_82", "set_80"):
            for value in ("gone", None, 0):
                with self.subTest(where=where, value=value):
                    kw = {"set_82": [run() for _ in range(10)], "set_80": five()}
                    self.assertEqual(verdict("C1", **kw), "pass")
                    if value == "gone":
                        del kw[where][0].record["stallAtEnd"]
                    else:
                        kw[where][0].record["stallAtEnd"] = value
                    got = gates(**kw)["C1"]
                    self.assertEqual(got.verdict, "no data", got.detail)
                    self.assertIn("1 run without word of whether it ended in a stall", got.detail)

    def test_a_leave_with_a_return_of_0_s_is_unread(self):
        """The return rounds up to a whole second."""
        got = gates(mixed({"mech": {"beam_left": 1, "beam_return_s_max": 0}}, 1))["C4"]
        self.assertEqual(got.verdict, "no data")
        self.assertIn("back in a beam within 20 s 9/9, 1 unread", got.detail)
        self.assertIn("1 with a leave and a return of 0 s", got.detail)
        self.assertEqual(verdict("C4", set_82=mixed({"mech": {"beam_left": 1, "beam_return_s_max": 1}}, 1)), "pass")
        runs = mixed({"mech": {"beam_left": 1, "beam_return_s_max": 0}}, 1)
        runs[-1] = run(mech={"beam_return_s_max": 21})
        self.assertEqual(verdict("C4", set_82=runs), "fail")

    def test_a_wipe_line_and_the_fight_line_s_wipe_have_to_agree(self):
        whole = lines(wipes=("karsh",))
        self.assertEqual(verdict("G5", set_82=mixed({"wipes": ("karsh",)}, 2)), "pass")
        for gone in (("event=wipe",), ("result=wipe",), ("event=wipe", "result=wipe")):
            with self.subTest(gone=gone):
                log = [x for x in whole if not any(g in x for g in gone)]
                got = gates([run(log=log)] + [run() for _ in range(9)])["G5"]
                self.assertEqual(got.verdict, "no data", got.detail)
                self.assertRegex(got.detail, "run 1: karsh (wiped|engaged) ")
                self.assertEqual(verdict("G5", set_82=[run(log=log, deaths=3) for _ in range(10)]), "fail")

    def test_members_missing_at_a_kill_have_to_be_among_its_deaths(self):
        for deaths, alive, want in ((0, 5, "pass"), (1, 4, "pass"), (0, 4, "no data"), (1, 3, "no data")):
            with self.subTest(deaths=deaths, alive=alive):
                log = [f"brc_encounter boss=karsh event=done ms=70000 alive={alive} deaths={deaths}"
                       if "boss=karsh event=done" in x else x for x in lines()]
                got = gates([run(log=log)] + [run() for _ in range(9)])["G5"]
                self.assertEqual(got.verdict, want, got.detail)

    def test_a_group_that_died_to_the_last_at_a_boss_has_an_end_line_of_that_pull(self):
        """From #833 (PM, 2026-12-25): only the death lines still tell of such a pull once its other lines are lost."""
        dead = [f"dojo_brc_death instance=7 pull=1 boss=karsh at_ms=21000 player={i} role=d killer=39698 blow=melee "
                f"blow_dmg=9000 overkill=70 taken5=none heal5=0 alive={5 - i}" for i in range(1, 6)]
        whole = [*dead, *lines(wipes=("karsh",))]
        self.assertEqual(gates([run(log=whole)] + [run() for _ in range(9)])["G5"].verdict, "pass")
        lost = [*dead, *lines()]  # his engage, wipe and fight lines of pull 1 are gone
        got = gates([run(log=lost)] + [run() for _ in range(9)])["G5"]
        self.assertEqual(got.verdict, "no data", got.detail)
        self.assertIn("run 1: the whole group died at karsh in pull 1, which has no end", got.detail)
        for log in ([*dead[:4], *lines()], [x.replace("boss=karsh", "boss=none") for x in dead] + lines()):
            self.assertEqual(verdict("G5", set_82=[run(log=log)] + [run() for _ in range(9)]), "pass")
        self.assertEqual(verdict("G5", set_82=[run(log=lost, deaths=3) for _ in range(10)]), "fail")
        no_kill = [*dead, *lines(skip=("karsh", "beauty", "obsidius"))]  # never killed: no other line names him
        self.assertEqual(verdict("G5", set_82=[run(killed=2, log=no_kill)] + [run() for _ in range(9)]), "no data")

    # The counts whose 0 in every line of the build still leaves a bar's pass, and why.
    SILENT = {"raz_stall_near": "C1: a place where it should never happen: stall_samples shows the reading",
              "flicker_max_10s": "C5: the named exception, and its line says so (PM, 2026-12-31)",
              **dict.fromkeys(("tank_released", "beam_left_other", "beam_return_other_s_max"), "C2 and C4: printed")}

    def test_every_count_at_0_in_the_whole_build_leaves_no_silent_pass_but_the_listed(self):
        good = {name for name, bar in gates().items() if bar.verdict == "pass"}
        for count in GOOD_MECH:
            with self.subTest(count=count):
                bars = gates(**self.zero(count))
                self.assertEqual({name for name in good if bars[name].verdict != "pass"} == set(), count in self.SILENT)

    def test_a_named_run_s_line_changes_nothing_but_what_was_never_above_0(self):
        """Rule H: a control run counts for nothing else. No line of one can make a bar fail, and none a breach pass."""
        loud = [mech_line({name: 99 for name in GOOD_MECH if name not in brc.FLAGS}), ROMOGG]
        self.assertEqual(gates(named=loud), gates())
        bad = {"set_82": mixed({"mech": {"skull_hits": 1, "mind_controlled": 1, "zealots_evolved": 1}}, 3)}
        self.assertEqual((gates(**bad)["G7"].verdict, gates(**bad, named=loud)["G7"].verdict), ("fail", "fail"))
        for kw in (self.zero("skull_hits"), {"set_82": [run() for _ in range(9)]}, {"set_82": [run(mech=False)] * 10}):
            without, said = gates(**kw), gates(**kw, named=loud)
            self.assertEqual({name for name in said if said[name].verdict != without[name].verdict},
                             {"G7"} if "set_80" in kw else set())

    def test_a_named_line_that_is_damaged_shows_nothing(self):
        for count, names in self.BUILD.items():
            whole = mech_line({**SHOWN, count: 1})
            for line in (whole.replace(f"{count}=1", f"{count}=x"), whole.replace(f"{count}=1", f"{count}=na"),
                         whole.replace(f" {count}=1", ""), whole + f" {count}=1", whole.replace("chain_up=1", "chain_up=x"),
                         whole.replace("dojo_brc_mech", "dojo_brc_mecha")):
                with self.subTest(line=line):
                    bars = gates(**self.zero(count), named=[line])
                    self.assertEqual({bars[name].verdict for name in names}, {"no data"})

    def test_every_kind_of_line_lost_in_the_whole_build_leaves_no_silent_pass(self):
        kinds = {x.split()[0] for x in run().lines}
        self.assertEqual(kinds, {"brc_encounter", "dojo_brc_fight", "dojo_brc_mech", "dojo_brc_pool"})
        good = {name for name, bar in gates().items() if bar.verdict == "pass"}
        for kind in kinds:
            with self.subTest(kind=kind):
                bars = gates(set_82=[run(log=[x for x in run().lines if x.split()[0] != kind]) for _ in range(10)])
                self.assertTrue({name for name in good if bars[name].verdict == "no data"})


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
            xp = [line.replace("level=81", f"level={level}") for line in STIMULI["xp"]]
            self.assertEqual(verdict("G10", stimuli=self.stim(xp=xp)), want, level)

    def test_g10_xp_edges(self):
        for gained, want in ((511319, "fail"), (511320, "pass"), (511321, "pass"), (613583, "pass"),
                             (613584, "pass"), (613585, "fail")):
            self.assertEqual(self.g10(f"gained=560000 gained5={gained}").verdict, want, gained)
        for line in ("gained5=560000 needed=1704400 dead_kills=0",
                     "gained=abc gained5=560000 needed=1704400 dead_kills=0",
                     "gained=560000 gained5=560000 needed=0 dead_kills=0",
                     "gained=560000 gained5=560000 needed=1704400",
                     "gained=560000 gained5=560000 needed=1704400 dead_kills=x",
                     "gained=560000 gained5=abc needed=1704400 dead_kills=0"):
            xp = STIMULI["xp"][:4] + [f"dojo_brc_stim name=xp member=5 level=81 {line} paying_kills=60"]
            self.assertEqual(verdict("G10", stimuli=self.stim(xp=xp)), "no data", line)
        self.assertEqual(verdict("G10", stimuli={}), "no data")
        self.assertEqual(self.g10("gained=500000 gained5=500000").verdict, "fail", "one of five")

    DEAD = ("dojo_brc_stim name=xp member=5 level=81 gained=300000 gained5=290000 needed=1704400 dead_kills=2 "
            "paying_kills=60")

    def test_g10_leaves_out_a_member_dead_at_a_paid_kill_and_prints_its_share(self):
        """Rule D (owner, 2026-12-24)."""
        got = gates(stimuli=self.stim(xp=STIMULI["xp"][:4] + [self.DEAD]))["G10"]
        self.assertEqual(got.verdict, "pass")
        self.assertIn("4/4 inside 30-36%: 32.856%", got.detail)
        self.assertIn("left out, dead or absent at a paid kill: 17.602% missed 2 of 60", got.detail)
        self.assertNotIn("left out", gates()["G10"].detail)

    def test_g10_without_a_member_alive_at_every_paid_kill_is_no_data(self):
        inside = [line.replace("dead_kills=0", "dead_kills=1") for line in STIMULI["xp"]]
        for xp in (inside, inside[:4] + [self.DEAD]):
            got = gates(stimuli=self.stim(xp=xp))["G10"]
            self.assertEqual(got.verdict, "no data", xp)
            self.assertIn("nobody was alive at every paid kill", got.detail)

    def g10(self, *lines, member="member={} "):
        """These lines for the first members, and a good one for each of the five left."""
        lines += ("gained=560000 gained5=560000",) * (5 - len(lines))
        return gates(stimuli=self.stim(xp=[
            f"dojo_brc_stim name=xp {member.format(m)}level=81 {line} needed=1704400 dead_kills=0 paying_kills=60"
            for m, line in enumerate(lines, 1)]))["G10"]

    def test_g10_judges_the_share_of_five_living_members_alone(self):
        """Owner, 2026-12-24, 16:10: the core pays the living more while a member is dead, so what a member was paid is
        printed and never judged."""
        for gained in (300000, 640000):
            got = self.g10(f"gained={gained} gained5=560000")
            self.assertEqual(got.verdict, "pass", gained)
            self.assertIn(f"paid {100 * gained / 1704400:.3f}%", got.detail)
        lifted = self.g10("gained=520000 gained5=480000")
        self.assertEqual(lifted.verdict, "fail")
        self.assertIn("4/5 inside 30-36%: 28.162%", lifted.detail)

    def test_g10_without_the_share_of_five_never_passes(self):
        """A line without it, or one whose rate the observer could not read, is no data; a judged fail still fails."""
        for unread in ("gained=560000", "gained=560000 gained5=na", "gained=500000", "gained=500000 gained5=na"):
            got = self.g10(unread)
            self.assertEqual(got.verdict, "no data", unread)
            self.assertIn("no share of five in 1/5 lines", got.detail)
            self.assertEqual(self.g10(unread, "gained=560000 gained5=560000").verdict, "no data", unread)
            self.assertEqual(self.g10(unread, "gained=560000 gained5=500000").verdict, "fail", unread)

    def five(self, *others, **over):
        """S5's lines since 2026-12-24: one for each of members 1-5, `over` naming the fields a member (m1..m5) has
        otherwise, None for no line, then `others`."""
        rows = {m: {"member": m, "level": 81, "gained": 560000, "gained5": 560000, "needed": 1704400, "dead_kills": 0,
                    "paying_kills": 57} for m in range(1, 6)}
        rows = [rows[m] | (over.get(f"m{m}") or {}) for m in rows if over.get(f"m{m}", {}) is not None] + list(others)
        return gates(stimuli=self.stim(xp=["dojo_brc_stim name=xp " + " ".join(f"{k}={v}" for k, v in row.items()
                                                                               if v is not None)
                                           for row in rows]))["G10"]

    LOW = {"gained5": 500000}

    def test_g10_needs_a_line_for_each_of_the_five_members(self):
        """Coordinator, 2026-12-24 (#790's review): a member whose line is missing is no data, never a pass. A judged
        member out of the window fails whatever is missing."""
        self.assertEqual(self.five().verdict, "pass")
        twice = {"member": 1, "level": 81, "gained": 560000, "gained5": 560000, "needed": 1704400, "dead_kills": 0,
                 "paying_kills": 57}
        for why, over, others, said in (
                ("a line missing", {"m5": None}, (), "xp lines for 4 of 5 members (4 lines)"),
                ("one line", {f"m{m}": None for m in range(2, 6)}, (), "xp lines for 1 of 5 members (1 lines)"),
                ("a member twice for another", {"m5": {"member": 4}}, (), "xp lines for 4 of 5 members (5 lines)"),
                ("a member twice", {}, (twice,), "xp lines for 5 of 5 members (6 lines)"),
                ("another's line", {"m5": {"member": 6}}, (), "xp lines for 4 of 5 members (5 lines)"),
                ("a sixth", {}, (twice | {"member": 6},), "xp lines for 5 of 5 members (6 lines)"),
                ("no number", {"m5": {"member": None}}, (), "xp lines for 4 of 5 members (5 lines)"),
                ("a damaged number", {"m5": {"member": "x"}}, (), "xp lines for 4 of 5 members (5 lines)"),
                ("no numbers at all", {f"m{m}": {"member": None} for m in range(1, 6)}, (),
                 "xp lines for 0 of 5 members (5 lines)")):
            with self.subTest(why=why):
                got = self.five(*others, **over)
                self.assertEqual(got.verdict, "no data")
                self.assertIn(said, got.detail)
                low = self.five(*others, **over | {"m1": self.LOW | over.get("m1", {})})
                self.assertEqual(low.verdict, "fail")

    def test_g10_judges_only_members_there_and_alive_at_every_paid_kill(self):
        """dead_kills == 0 is the one condition: since #790 it counts the kills paid before a member came in too."""
        got = self.five(m2=self.LOW | {"dead_kills": 3})
        self.assertEqual(got.verdict, "pass")
        self.assertIn("4/4 inside 30-36%", got.detail)
        self.assertIn("missed 3 of 57", got.detail)
        self.assertEqual(self.five(m2={"dead_kills": 3}, m3=self.LOW).verdict, "fail")
        nobody = self.five(**{f"m{m}": {"dead_kills": 1} for m in range(1, 6)})
        self.assertEqual(nobody.verdict, "no data")
        for paying in ("x", "na", "-1", "", None):
            self.assertEqual(self.five(m2={"paying_kills": paying}).verdict, "no data", paying)
            self.assertEqual(self.five(m2={"paying_kills": paying}, m3=self.LOW).verdict, "fail", paying)

    def test_g10_needs_every_line_s_member(self):
        """Coordinator, 2026-12-24, 19:00: no data, as #792 had it, where this test first read such lines as before. The
        observer always writes the number now. A judged member out of the window still fails."""
        for member in ("", "member= ", "member=0 ", "member=EVIL ", "member=-3 ", "member=na "):
            with self.subTest(member=member):
                got = self.g10(member=member)
                self.assertEqual(got.verdict, "no data")
                self.assertIn("xp lines for 0 of 5 members (5 lines)", got.detail)
                self.assertEqual(self.g10("gained=560000 gained5=500000", member=member).verdict, "fail")
                self.assertEqual(self.g10("gained=500000 gained5=560000", member=member).verdict, "no data", "paid")
        old = "dojo_brc_stim name=xp level=81 gained=560000 gained5={} needed=1704400 dead_kills=0".format
        for share, want in ((560000, "no data"), (500000, "fail")):
            for count in (1, 4, 5, 6):
                self.assertEqual(verdict("G10", stimuli=self.stim(xp=[old(share)] * count)), want, (share, count))

    def test_g10_reads_a_damaged_share_of_five_as_na(self):
        """It takes a pass away and never hides another member's fail."""
        for torn in ("x", "", "-3", "56000O", "560000.5", "5e5", "EVIL", None):
            with self.subTest(torn=torn):
                got = self.five(m2={"gained5": torn})
                self.assertEqual(got.verdict, "no data")
                self.assertIn("no share of five in 1/5 lines", got.detail)
                self.assertNotIn("EVIL", got.detail)
                self.assertEqual(self.five(m2={"gained5": torn}, m3=self.LOW).verdict, "fail")

    # What makes a line unreadable, or not the clear's at 81: (a field's good text, its torn one).
    TORN = (("dead_kills=0", "dead_kills=x"), (" dead_kills=0", ""), ("gained=560000", "gained=?"),
            ("needed=1704400", "needed=0"), ("level=81", "level=82"), ("level=81", "level=x"),
            ("name=xp", "name=wipe"), ("gained=", "gained=1 gained="))

    def test_g10_a_breach_fails_beside_another_line_that_cannot_be_read(self):
        """Review r1 of #820, M5: whatever is torn in one member's line, another member's share still counts."""
        for good, torn in self.TORN:
            for low, want in ((None, "no data"), (2, "no data"), (3, "fail")):
                with self.subTest(torn=torn, low=low):
                    xp = [line.replace("gained5=560000", "gained5=500000") if m == low else line
                          for m, line in enumerate(STIMULI["xp"], 1)]
                    self.assertIn(good, xp[1])
                    xp[1] = xp[1].replace(good, torn)
                    got = gates(stimuli=self.stim(xp=xp))["G10"]
                    self.assertEqual(got.verdict, want, got.detail)
                    self.assertIn("xp lines for 4 of 5 members (4 lines)", got.detail)

    def test_g10_a_line_too_many_that_cannot_be_read_is_no_data(self):
        """Five good lines don't make up for it: it may be one of theirs, written twice with another number."""
        for good, torn in self.TORN:
            got = gates(stimuli=self.stim(xp=[*STIMULI["xp"], STIMULI["xp"][1].replace(good, torn)]))["G10"]
            self.assertEqual(got.verdict, "no data", torn)

    def test_g10_refuses_a_line_with_a_field_twice(self):
        for twice in ("member=2", "gained5=560000", "paying_kills=60"):
            self.assertEqual(self.g10(f"{twice} gained=560000 gained5=500000").verdict, "no data", twice)

    def test_g10_reads_the_new_fields_after_a_stray_character(self):
        """Review of #790, R2-1: the line's own parser finds a name after any character that is no part of a word, so
        what looks for the new fields has to find it there too, and never writes one twice."""
        def stray(*names, low=None):
            rows = []
            for m in range(1, 6):
                line = (f"dojo_brc_stim name=xp member={m} level=81 gained=560000 gained5="
                        f"{500000 if m == low else 560000} needed=1704400 dead_kills=0 paying_kills=57")
                rows.append(line)
            for name in names:
                rows[1] = rows[1].replace(f" {name}=", f" #{name}=")
            return gates(stimuli=self.stim(xp=rows))["G10"].verdict
        for names in (("gained5",), ("member",), ("paying_kills",), ("gained5", "member", "paying_kills")):
            for low, want in ((None, "pass"), (2, "fail"), (3, "fail")):
                with self.subTest(names=names, low=low):
                    self.assertEqual(stray(*names, low=low), want)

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
        alone = brc.stimulus_gates(told("brc", STIMULI))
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
                    self.assertEqual(got[name].verdict, "pass" if name == "C2" else "no data", name)
                    self.assertIn("run 3: instance 12: no mech line", got[name].detail, name)
                self.assertEqual(got["G2"].verdict, "pass")  # its record, which dungeon-clear writes, still counts


class SummaryTest(unittest.TestCase):
    def test_one_line_per_gate_in_order(self):
        text = brc.summary(brc.judge([run() for _ in range(10)], five(), told("brc", STIMULI), BOOT, IDS))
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
def round_zero_cast(pull, cast=1, hits=4):
    return [f"dojo_brc_skull instance=1 pull={pull} cast={cast} at_ms=33000 chains_up=1 alive=5 in_reach=4 "
            "rooted_in_reach=3 in_danger=5",
            *[f"dojo_brc_skull_hit instance=1 pull={pull} cast={cast} player={12 + i} role=t yd=3.40 rooted=1 "
              "plan=stuck raw_dmg=60000 hp=30000 max_hp=45000" for i in range(hits)],
            f"dojo_brc_skull_landed instance=1 pull={pull} cast={cast} at_ms=45000 alive=5 in_reach=4 rooted_in_reach=3 "
            f"free_out=1 rooted_out=0 hits={hits} killed={hits // 2} killed_t={hits // 4} killed_h={hits // 4} "
            "killed_d=0 died_in_cast=0"]


def round_zero_end(pull, result, hits=4):
    return [f"dojo_brc_chain instance=1 pull={pull} chain=1 up_ms=32000 end_ms=40000 killed=1 end=death anchor=aura "
            "dps_alive=3 dps_hit=2 tank_hit=1 heal_hit=0 dmg_d=1700 dmg_t=300 dmg_h=0 end_cause=killed first_d_ms=3400 "
            "first_t_ms=5400 first_h_ms=-1 on_chain=4 melee_far=1 no_los=0 heal_breaks=1 ranged_on_chain=1 "
            "burst_on_chain=2",
            f"dojo_brc_romogg instance=1 pull={pull} result={result} ms=41000 clock=cfh helpers=3 helpers_fighting=1 "
            "chains=1 chains_killed=1 skull_begun=2 skull_landed=1 skull_hits=4 chain_bots=2 run_bots=1 stuck_bots=2"
            .replace("skull_hits=4", f"skull_hits={hits}")]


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
        """As long as the mech line counted the hits that they tell of (gate rule H, 2026-12-24)."""
        unhit = [*round_zero_cast(1, hits=0), *round_zero_end(1, "wipe", hits=0)]
        for label, kw, more_lines in (("passing", {}, unhit), ("hit", {"mech": {"skull_hits": 4}}, ROUND_ZERO),
                                      ("failing", {"killed": 0, "result": "wipe"}, unhit)):
            with self.subTest(sets=label):
                plain = gates(set_82=[run(**kw) for _ in range(10)], set_80=five())
                more = gates(set_82=[run(extra=more_lines, **kw) for _ in range(10)], set_80=five())
                self.assertEqual(more, plain)
                self.assertEqual(plain["G7"].verdict, "fail" if label == "hit" else "pass")

    def test_no_verdict_changes_with_the_romogg_lines_inside_a_failing_set(self):
        shapes = (("a wipe, then the kill", {"wipes": ("romogg",), "mech": {"skull_hits": 8}}, {"result": "success"}),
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
