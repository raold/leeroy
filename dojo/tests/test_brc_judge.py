"""The Blackrock Caverns gate's judge: the pre-registered bars (brc-dojo-gate.md, G1-G10 and C1-C9) over test runs."""

import json
import unittest

from leeroy_dojo.realm import brc

KILL_MS = {"romogg": 60000, "corla": 55000, "karsh": 70000, "beauty": 50000, "obsidius": 65000}
GOOD_MECH = dict(chain_up=1, chain_first=1, skull_casts=2, skull_hits=0, zealots_evolved=0, mind_controlled=0,
                 karsh_armour=1, karsh_stacks_max=5, obsidius_69=1, obsidius_34=1, dark_command_interrupts=2,
                 raz_area2=1, raz_stall_near=0, wardens_dead_at_engage=7, beam_left=2, beam_return_s_max=8,
                 zealot_unbeamed_s_max=4, flicker_max_10s=1, beam_on_player=1, tank_released=0)
POOLS = ["dojo_brc_pool pool=900 spawned=1 limit=1 entries=39978", "dojo_brc_pool pool=901 spawned=2 limit=2 entries=39985"]


def lines(kill_ms=None, deaths=None, wipes=(), tank=2.5, mech=None, pools=POOLS, flat=()):
    out = []
    for boss in wipes:
        out += [f"brc_encounter boss={boss} event=engage ms=0 alive=5 deaths=0",
                f"brc_encounter boss={boss} event=wipe ms=40000 alive=0 deaths=5",
                f"dojo_brc_fight boss={boss} pull=1 result=wipe ms=40000 tank_loss_pct_s=4.00"]
    for boss in brc.BOSSES:
        ms = (kill_ms or KILL_MS)[boss]
        d = (deaths or {}).get(boss, 0)
        out += [f"brc_encounter boss={boss} event=engage ms=0 alive=5 deaths=0",
                f"brc_encounter boss={boss} event=done ms={ms} alive={5 - d} deaths={d}",
                f"dojo_brc_fight boss={boss} pull=2 result=kill ms={ms} tank_loss_pct_s={tank:.2f}"]
    out.append("dojo_brc_mech " + " ".join(f"{k}={v}" for k, v in {**GOOD_MECH, **(mech or {})}.items()))
    out += list(pools) + list(flat)
    return out


def run(result="success", killed=5, duration=1800, deaths=0, level=82, **kw):
    rec = {"result": result, "bossesKilled": killed, "bossesTotal": 5, "durationS": duration, "level": level,
           "deaths": [{"name": "b", "killer": 1} for _ in range(deaths)], "dungeon": "brc"}
    return brc.Run(record=rec, lines=kw.pop("log", None) or lines(**kw.pop("log_kw", {})),
                   manual=kw.pop("manual", False), crashed=kw.pop("crashed", False))


STIMULI = {
    "wipe": ["dojo_brc_stim name=wipe obsidius_attackable=1 engaged=1"],
    "restart": ["dojo_brc_stim name=restart obsidius_attackable=1 engaged=1"],
    "quickkill": [f"dojo_brc_stim name=quickkill boss={b} auras_left=0" for b in brc.BOSSES],
    "puppy": ["dojo_brc_stim name=puppy beauty_out=1 pulls=2"],
    "xp": ["dojo_brc_stim name=xp level=81 gained=560000 needed=1704400"],
}
IDS = brc.LoadIds(entries={39665, 39679}, guids={1645001}, spells={76478, 75543}, scripts={"boss_romogg"})


def gates(set_82=None, set_80=None, stimuli=None, boot=()):
    return {g.name: g for g in brc.judge(set_82 if set_82 is not None else [run() for _ in range(10)],
                                         set_80 if set_80 is not None else [run(level=80) for _ in range(5)],
                                         STIMULI if stimuli is None else stimuli, list(boot), IDS)}


class ClearsTest(unittest.TestCase):
    def test_nine_of_ten_clears_at_82_pass_and_eight_fail(self):
        self.assertEqual(gates([run() for _ in range(9)] + [run(result="wipe", killed=3)])["G2"].verdict, "pass")
        eight = [run() for _ in range(8)] + [run(result="wipe", killed=3), run(result="no_progress", killed=4)]
        self.assertEqual(gates(eight)["G2"].verdict, "fail")

    def test_a_slow_crashed_or_steered_clear_does_not_count(self):
        for bad in (run(duration=2701), run(crashed=True), run(manual=True), run(killed=4)):
            with self.subTest(bad=bad):
                self.assertEqual(gates([run() for _ in range(8)] + [bad, bad])["G2"].verdict, "fail")
        self.assertEqual(gates([run() for _ in range(9)] + [run(duration=2701)])["G2"].verdict, "pass")

    def test_three_of_five_clears_at_80_pass_and_two_fail(self):
        three = [run(level=80) for _ in range(3)] + [run(result="wipe", killed=2, level=80) for _ in range(2)]
        two = [run(level=80) for _ in range(2)] + [run(result="wipe", killed=2, level=80) for _ in range(3)]
        self.assertEqual(gates(set_80=three)["G3"].verdict, "pass")
        self.assertEqual(gates(set_80=two)["G3"].verdict, "fail")

    def test_a_set_of_the_wrong_size_is_no_data(self):
        self.assertEqual(gates([run() for _ in range(9)])["G2"].verdict, "no data")
        self.assertEqual(gates(set_80=[run(level=80) for _ in range(6)])["G3"].verdict, "no data")

    def test_a_clear_is_five_kills_in_time_whatever_the_verdict_token(self):
        late_wipe = [run(result="wipe", killed=5) for _ in range(10)]
        self.assertEqual(gates(late_wipe)["G2"].verdict, "pass")

    def test_a_run_without_a_record_never_counts_as_a_clear(self):
        missing = brc.Run(record=None, lines=lines())
        self.assertEqual(gates([run() for _ in range(8)] + [missing, missing])["G2"].verdict, "fail")


class FightsTest(unittest.TestCase):
    def test_a_29_second_kill_fails_its_boss(self):
        fast = [run(log_kw={"kill_ms": {**KILL_MS, "beauty": 29000}})] + [run() for _ in range(9)]
        g = gates(fast)["G4"]
        self.assertEqual(g.verdict, "fail")
        self.assertIn("beauty", g.detail)

    def test_karsh_has_his_own_window(self):
        slow = {**KILL_MS, "karsh": 110000}
        self.assertEqual(gates([run(log_kw={"kill_ms": slow}) for _ in range(10)])["G4"].verdict, "pass")
        slow = {**KILL_MS, "romogg": 110000}
        self.assertEqual(gates([run(log_kw={"kill_ms": slow}) for _ in range(10)])["G4"].verdict, "fail")
        slow = {**KILL_MS, "karsh": 121000}
        self.assertEqual(gates([run(log_kw={"kill_ms": slow}) for _ in range(10)])["G4"].verdict, "fail")

    def test_runs_without_brc_encounter_lines_are_no_data_never_a_pass(self):
        silent = [run(log=["dojo_brc_mech chain_up=0"]) for _ in range(10)]
        g = gates(silent)
        for name in ("G4", "G5", "G6", "G7"):
            self.assertEqual(g[name].verdict, "no data", name)

    def test_deaths_and_wipes(self):
        self.assertEqual(gates([run(deaths=2) for _ in range(10)])["G5"].verdict, "pass")
        self.assertEqual(gates([run(deaths=3) for _ in range(10)])["G5"].verdict, "fail")
        bloody = [run(log_kw={"deaths": {"corla": 2}}) for _ in range(10)]
        self.assertIn("corla", gates(bloody)["G5"].detail)
        self.assertEqual(gates(bloody)["G5"].verdict, "fail")
        two_wipes = [run(log_kw={"wipes": ["karsh"]}) for _ in range(2)] + [run() for _ in range(8)]
        three_wipes = [run(log_kw={"wipes": ["karsh"]}) for _ in range(3)] + [run() for _ in range(7)]
        self.assertEqual(gates(two_wipes)["G5"].verdict, "pass")
        self.assertEqual(gates(three_wipes)["G5"].verdict, "fail")

    def test_the_tank_must_lose_two_percent_a_second_on_three_bosses(self):
        self.assertEqual(gates([run(log_kw={"tank": 2.0}) for _ in range(10)])["G6"].verdict, "pass")
        self.assertEqual(gates([run(log_kw={"tank": 1.99}) for _ in range(10)])["G6"].verdict, "fail")


class MechanicsTest(unittest.TestCase):
    def with_mech(self, bad: dict, count: int):
        return [run(log_kw={"mech": bad}) for _ in range(count)] + [run() for _ in range(10 - count)]

    def test_eight_in_ten_bars(self):
        for bad in ({"skull_hits": 1}, {"zealots_evolved": 1}, {"dark_command_interrupts": 0}):
            with self.subTest(bad=bad):
                self.assertEqual(gates(self.with_mech(bad, 2))["G7"].verdict, "pass")
                self.assertEqual(gates(self.with_mech(bad, 3))["G7"].verdict, "fail")

    def test_every_kill_bars(self):
        for bad in ({"karsh_armour": 0}, {"obsidius_34": 0}, {"chain_first": 0}):
            with self.subTest(bad=bad):
                self.assertEqual(gates(self.with_mech(bad, 1))["G7"].verdict, "fail")
        self.assertEqual(gates(self.with_mech({"chain_up": 0, "chain_first": 0}, 3))["G7"].verdict, "pass")

    def test_mind_control_allows_one_run_in_ten(self):
        self.assertEqual(gates(self.with_mech({"mind_controlled": 1}, 1))["G7"].verdict, "pass")
        self.assertEqual(gates(self.with_mech({"mind_controlled": 1}, 2))["G7"].verdict, "fail")

    def test_checklist(self):
        cases = (("C1", {"raz_area2": 0}, 1), ("C1", {"raz_stall_near": 1}, 1), ("C2", {"karsh_stacks_max": 4}, 3),
                 ("C3", {"wardens_dead_at_engage": 6}, 1), ("C3", {"wardens_dead_at_engage": None}, 1),
                 ("C4", {"beam_return_s_max": 21}, 1),
                 ("C4", {"zealot_unbeamed_s_max": 16}, 3), ("C5", {"flicker_max_10s": 4}, 1),
                 ("C9", {"beam_on_player": 0}, 1))
        for name, bad, count in cases:
            with self.subTest(name=name, bad=bad):
                self.assertEqual(gates(self.with_mech(bad, count))[name].verdict, "fail")
                self.assertEqual(gates()[name].verdict, "pass")
        self.assertEqual(gates(self.with_mech({"zealot_unbeamed_s_max": 16}, 2))["C4"].verdict, "pass")
        self.assertEqual(gates(self.with_mech({"karsh_stacks_max": 4}, 2))["C2"].verdict, "pass")

    def test_flat_amounts_are_reported_never_judged(self):
        flat = ["dojo_brc_flat spell=76478 amount=750", "dojo_brc_flat spell=77568 amount=-500"]
        g = gates([run(log_kw={"flat": flat}) for _ in range(10)])["C6"]
        self.assertEqual(g.verdict, "report")
        self.assertIn("76478=750", g.detail)
        self.assertIn("76512=none", g.detail)

    def test_pool_rolls(self):
        short = ["dojo_brc_pool pool=900 spawned=0 limit=1 entries=", POOLS[1]]
        self.assertEqual(gates([run(log_kw={"pools": short})] + [run() for _ in range(9)])["C7"].verdict, "fail")
        g = gates()["C7"]
        self.assertEqual(g.verdict, "pass")
        self.assertIn("repeats", g.detail)


class StimuliTest(unittest.TestCase):
    def test_wipe_restart_quick_kill_puppy_and_xp(self):
        self.assertEqual({n: gates()[n].verdict for n in ("G8", "G9", "G10", "C8")},
                         dict.fromkeys(("G8", "G9", "G10", "C8"), "pass"))
        bad = {**STIMULI, "restart": ["dojo_brc_stim name=restart obsidius_attackable=0 engaged=0"]}
        self.assertEqual(gates(stimuli=bad)["G8"].verdict, "fail")
        bad = {**STIMULI, "quickkill": STIMULI["quickkill"][:4] + ["dojo_brc_stim name=quickkill boss=obsidius auras_left=1"]}
        self.assertEqual(gates(stimuli=bad)["G9"].verdict, "fail")
        self.assertEqual(gates(stimuli={**STIMULI, "quickkill": STIMULI["quickkill"][:4]})["G9"].verdict, "no data")
        for gained, verdict in ((511320, "pass"), (613584, "pass"), (500000, "fail"), (620000, "fail")):
            xp = {**STIMULI, "xp": [f"dojo_brc_stim name=xp level=81 gained={gained} needed=1704400"]}
            self.assertEqual(gates(stimuli=xp)["G10"].verdict, verdict, gained)
        self.assertEqual(gates(stimuli={})["G10"].verdict, "no data")
        puppy = {**STIMULI, "puppy": ["dojo_brc_stim name=puppy beauty_out=0 pulls=2"]}
        self.assertEqual(gates(stimuli=puppy)["C8"].verdict, "fail")


class LoadTest(unittest.TestCase):
    def test_a_boot_line_naming_a_brc_id_fails_the_load_gate(self):
        self.assertEqual(gates(boot=["Table `creature` has creature (GUID: 12) with wrong map"])["G1"].verdict, "pass")
        for line in ("Creature (Entry: 39665) has wrong faction", "Table `creature` has creature (GUID: 1645001) x",
                     "Spell 76478 listed in `spell_script_names` does not exist", "Script named 'boss_romogg' is not "
                     "assigned in the database.", "Map 645 has no instance_template"):
            with self.subTest(line=line):
                g = gates(boot=[line])["G1"]
                self.assertEqual(g.verdict, "fail")
                self.assertNotIn(line, g.detail)

    def test_no_boot_log_is_no_data(self):
        self.assertEqual(brc.judge([], [], {}, None, IDS)[0].verdict, "no data")


class SummaryTest(unittest.TestCase):
    def test_one_line_per_gate_in_order(self):
        text = brc.summary(brc.judge([run() for _ in range(10)], [run(level=80) for _ in range(5)], STIMULI, [], IDS))
        names = [line.split()[0] for line in text.splitlines()]
        self.assertEqual(names, ["G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8", "G9", "G10",
                                 "C1", "C2", "C3", "C4", "C5", "C6", "C7", "C8", "C9"])
        json.dumps([g.__dict__ for g in brc.judge([], [], {}, [], IDS)])


if __name__ == "__main__":
    unittest.main()
