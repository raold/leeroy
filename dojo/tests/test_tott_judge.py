"""The Throne of the Tides gate's judge: the pre-registered bars (tot-creatures-plan.md "Gates", G1-G12 and C1-C7, G2,
C1, C3 and G9 as re-registered) over test runs. Fail closed: missing, empty or malformed input reads "no data"."""

import unittest

from leeroy_dojo.realm import gates as shared
from leeroy_dojo.realm import tott

KILL_MS = {"nazjar": 180000, "ulthok": 80000, "ghursha": 120000, "ozumat": 200000}
GOOD_MECH = dict(done_mask=15, nazjar_shields=2, geyser_hits=0, shock_interrupts=2, fissure_streak_s_max=1,
                 erunak_release_pct=48, erunak_friendly=1, absorb_heal_pct="1.50", enslave_ms_max=12000,
                 agony_interrupts=1, neptulon_alive=1, sappers_killed=3, surge_all=1, p3_ms=60000, p3_dealers=3,
                 p3_dealers_hit=3, ozumat_reach="80.00", door1_samples=600, door1_shut=0, defense_used=1,
                 ulthok_summoned=1, ulthok_after_defense_ms=20000, stalls_before_ulthok=0, sentry4_dead=1,
                 door4_opened=1, door4_after_ms=0, corruptions_read=1, corruptions_65s=0, corruptions_120s=0,
                 corruptions_new=0, charm_after_ms_max=0)
FLATS = ["dojo_tott_flat spell=76155 amount=2000", "dojo_tott_flat spell=76155 amount=500"]


def mech_line(mech=None):
    fields = {**GOOD_MECH, **(mech or {})}
    return "dojo_tott_mech instance=7 " + " ".join(f"{k}={v}" for k, v in fields.items() if v is not None)


def lines(kill_ms=None, boss_deaths=None, wipes=(), tank=2.5, mech=None, skip=(), neptulon=80, flat=FLATS,
          encounter=True, extra=()):
    kill = {**KILL_MS, **(kill_ms or {})}
    out = []
    for boss in wipes:
        if encounter:
            out += [f"tott_encounter boss={boss} event=engage ms=0 alive=5 deaths=0",
                    f"tott_encounter boss={boss} event=wipe ms=40000 alive=0 deaths=5"]
        out.append(f"dojo_tott_fight boss={boss} pull=1 result=wipe ms=40000 tank_loss_pct_s=4.00")
        if boss == "ozumat":
            out.append("dojo_tott_neptulon pull=1 result=wipe min_pct=10")
    for boss in tott.BOSSES:
        if boss in skip:
            continue
        d = (boss_deaths or {}).get(boss, 0)
        rate = tank.get(boss, 2.5) if isinstance(tank, dict) else tank
        if encounter:
            out += [f"tott_encounter boss={boss} event=engage ms=0 alive=5 deaths=0",
                    f"tott_encounter boss={boss} event=done ms={kill[boss]} alive={5 - d} deaths={d}"]
        out.append(f"dojo_tott_fight boss={boss} pull=2 result=kill ms={kill[boss]} tank_loss_pct_s={rate:.2f}")
        if boss == "ozumat":
            out.append(f"dojo_tott_neptulon pull=2 result=kill min_pct={neptulon}")
    if mech is not False:
        out.append(mech_line(mech))
    return out + list(flat) + list(extra)


def run(killed=10, duration=2400, deaths=0, level=82, record=True, manual=False, crashed=False, log=None, **log_kw):
    rec = record if record is not True else {
        "result": "success", "bossesKilled": killed, "durationS": duration, "level": level,
        "deaths": [{"name": "b", "killer": 1} for _ in range(deaths)], "dungeon": "tott"}
    return tott.Run(record=rec, lines=log if log is not None else lines(**log_kw), manual=manual, crashed=crashed)


def mixed(bad: dict, count: int, **good):
    return [run(**bad) for _ in range(count)] + [run(**good) for _ in range(10 - count)]


STIMULI = {
    "wipe": ["dojo_tott_stim name=wipe gossip_back_ms=31000 phase2=1"],
    "restart": ["dojo_tott_stim name=restart ulthok_summoned=1 engaged=1"],
    "quickkill": [f"dojo_tott_stim name=quickkill boss={b} auras_left=0" for b in tott.BOSSES],
    "sentries": ["dojo_tott_stim name=sentries door4_open=1 corruptions=0"],
    "xp": ["dojo_tott_stim name=xp level=81 gained=560000 needed=1704400"],
    "elevator": ["dojo_tott_stim name=elevator members=5 reached=5 slowest_ms=12000"],
}
READY = "WORLD: World Initialized In 0 Minutes 41 Seconds"
BOOT = tott.Boot(lines=("Using configuration file worldserver.conf", READY), errors=())
IDS = tott.LoadIds(entries=frozenset(range(40580, 40620)), guids=frozenset(range(1643001, 1643301)),
                   spells=frozenset(range(75680, 75800)), scripts=frozenset({"boss_lady_nazjar"}))
COUNTS = {"entries": 40, "guids": 300, "spells": 120}


def gates(set_82=None, set_80=None, stimuli=None, boot=BOOT, ids=IDS, counts=COUNTS):
    return {g.name: g for g in tott.judge(set_82 if set_82 is not None else [run() for _ in range(10)],
                                          set_80 if set_80 is not None else [run(level=80) for _ in range(5)],
                                          STIMULI if stimuli is None else stimuli, boot, ids, counts)}


def verdict(name, **kw):
    return gates(**kw)[name].verdict


class EveryGateTest(unittest.TestCase):
    def test_good_runs_pass_every_bar_in_order(self):
        got = tott.judge([run() for _ in range(10)], [run(level=80) for _ in range(5)], STIMULI, BOOT, IDS, COUNTS)
        self.assertEqual([g.name for g in got], list(tott.ORDER))
        self.assertEqual(list(tott.ORDER), [f"G{i}" for i in range(1, 13)] + [f"C{i}" for i in range(1, 8)])
        want = {name: "report" if name in ("C6", "C7") else "pass" for name in tott.ORDER}
        self.assertEqual({g.name: g.verdict for g in got}, want, shared.summary(got))

    def test_the_shared_judge_picks_the_dungeon(self):
        got = shared.judge("tott", [run() for _ in range(10)], [run(level=80) for _ in range(5)], STIMULI, BOOT, IDS,
                           COUNTS)
        self.assertEqual([g.name for g in got], list(tott.ORDER))
        with self.assertRaises(KeyError):
            shared.judge("stonecore", [], [], {}, None, IDS, COUNTS)


class ClearsTest(unittest.TestCase):
    def test_nine_clears_of_ten_pass_and_eight_fail(self):
        for clears, want in ((10, "pass"), (9, "pass"), (8, "fail")):
            runs = mixed({"mech": {"done_mask": 7}}, 10 - clears)
            self.assertEqual(verdict("G2", set_82=runs), want, clears)

    def test_a_clear_is_the_instance_s_four_bosses_done_never_dc_s_count(self):
        """#682 review r1 I2: dc's record counts objectives (a full clear reads 10), so G2 reads the instance."""
        self.assertEqual(verdict("G2", set_82=[run(killed=4) for _ in range(10)]), "pass")
        for mask in (0b0111, 0b1011, 0b1101, 0b1110):
            with self.subTest(mask=mask):
                self.assertEqual(verdict("G2", set_82=mixed({"killed": 10, "mech": {"done_mask": mask}}, 2)), "fail")

    def test_three_of_five_clears_at_80(self):
        for clears, want in ((4, "pass"), (3, "pass"), (2, "fail")):
            runs = [run(level=80) for _ in range(clears)] + [run(level=80, mech={"done_mask": 3})
                                                             for _ in range(5 - clears)]
            self.assertEqual(verdict("G3", set_80=runs), want, clears)

    def test_a_clear_takes_at_most_3000_seconds(self):
        for duration, want in ((3000, "pass"), (3001, "fail")):
            runs = mixed({"duration": duration}, 2)
            self.assertEqual(verdict("G2", set_82=runs), want, duration)

    def test_a_steered_or_crashed_run_is_not_a_clear(self):
        for bad in (run(manual=True), run(crashed=True), run(crashed=True, record=None)):
            with self.subTest(bad=bad):
                runs = [run() for _ in range(8)] + [bad, run(mech={"done_mask": 1})]
                self.assertEqual(verdict("G2", set_82=runs), "fail")

    def test_a_run_without_its_mech_line_or_record_is_no_data(self):
        for bad in (run(mech=False), run(record=None), run(record={"bossesKilled": 10})):
            with self.subTest(bad=bad):
                self.assertEqual(verdict("G2", set_82=[run() for _ in range(9)] + [bad]), "no data")


class FightLengthTest(unittest.TestCase):
    def test_medians_inside_their_windows(self):
        self.assertEqual(verdict("G4"), "pass")
        for boss, ms in (("nazjar", 119000), ("nazjar", 241000), ("ulthok", 49000), ("ulthok", 121000),
                         ("ghursha", 69000), ("ghursha", 171000), ("ozumat", 139000), ("ozumat", 301000)):
            with self.subTest(boss=boss, ms=ms):
                self.assertEqual(verdict("G4", set_82=[run(kill_ms={boss: ms}) for _ in range(10)]), "fail")

    def test_an_ozumat_kill_under_110_seconds_fails(self):
        """His first phase is fixed at 96 s: a kill under 110 s did not fight him."""
        self.assertEqual(verdict("G4", set_82=mixed({"kill_ms": {"ozumat": 109999}}, 1)), "fail")
        self.assertEqual(verdict("G4", set_82=mixed({"kill_ms": {"ozumat": 110000}}, 1)), "pass")

    def test_no_kill_under_30_seconds(self):
        self.assertEqual(verdict("G4", set_82=mixed({"kill_ms": {"ulthok": 29999}}, 1)), "fail")
        self.assertEqual(verdict("G4", set_82=mixed({"kill_ms": {"ulthok": 30000}}, 1)), "pass")


class NoDataTest(unittest.TestCase):
    def test_a_run_without_tott_encounter_lines_is_no_data(self):
        g = gates(mixed({"encounter": False}, 1))
        for name in ("G4", "G5", "G6", "G7", "G12"):
            self.assertEqual(g[name].verdict, "no data", name)
            self.assertIn("tott_encounter: missing", g[name].detail, name)

    def test_a_malformed_line_is_no_data(self):
        for bad in ("dojo_tott_mech instance=7 done_mask=x", "tott_encounter boss=romogg event=done ms=1 alive=5 "
                    "deaths=0", "dojo_tott_fight boss=ozumat pull=0 result=kill ms=1 tank_loss_pct_s=1"):
            with self.subTest(bad=bad):
                g = gates(mixed({"extra": [bad]}, 1))
                self.assertIn("no data", {g[n].verdict for n in ("G2", "G4", "G6")}, bad)

    def test_a_set_of_the_wrong_size_is_no_data(self):
        for size in (9, 11, 0):
            g = gates([run() for _ in range(size)])
            for name in ("G2", "G4", "G5", "G6", "G7", "G12", "C1", "C2", "C3", "C4", "C5"):
                self.assertEqual(g[name].verdict, "no data", (size, name))

    def test_g1_needs_the_dry_run_s_counts(self):
        self.assertEqual(verdict("G1"), "pass")
        self.assertEqual(verdict("G1", counts=None), "no data")
        self.assertEqual(verdict("G1", counts={**COUNTS, "guids": 299}), "no data")
        boot = tott.Boot(lines=BOOT.lines, errors=("ERROR: map 643 has no grid",))
        self.assertEqual(verdict("G1", boot=boot), "fail")
        boot = tott.Boot(lines=BOOT.lines, errors=("WARN: creature 40590 has no model",))
        self.assertEqual(verdict("G1", boot=boot), "fail")


class DeathsAndToughnessTest(unittest.TestCase):
    def test_deaths(self):
        self.assertEqual(verdict("G5", set_82=[run(deaths=3) for _ in range(10)]), "fail")
        self.assertEqual(verdict("G5", set_82=[run(boss_deaths={"ozumat": 2}) for _ in range(10)]), "fail")
        self.assertEqual(verdict("G5", set_82=mixed({"wipes": ("nazjar",)}, 3)), "fail")
        self.assertEqual(verdict("G5", set_82=mixed({"wipes": ("nazjar",)}, 2)), "pass")

    def test_two_of_the_first_three_bosses_hurt_the_tank(self):
        self.assertEqual(verdict("G6", set_82=[run(tank={"nazjar": 1.0}) for _ in range(10)]), "pass")
        self.assertEqual(verdict("G6", set_82=[run(tank={"nazjar": 1.0, "ulthok": 1.9, "ozumat": 9.0})
                                               for _ in range(10)]), "fail")


class MechanicsTest(unittest.TestCase):
    CASES = (  # gate, mech override, runs with it, verdict
        ("G7", {"nazjar_shields": 1}, 1, "fail"),
        ("G7", {"geyser_hits": 1}, 2, "pass"), ("G7", {"geyser_hits": 1}, 3, "fail"),
        ("G7", {"shock_interrupts": 0}, 2, "pass"), ("G7", {"shock_interrupts": 0}, 3, "fail"),
        ("G7", {"fissure_streak_s_max": 3}, 2, "pass"), ("G7", {"fissure_streak_s_max": 3}, 3, "fail"),
        ("G7", {"fissure_streak_s_max": 2}, 10, "pass"),
        ("G7", {"erunak_release_pct": 51}, 1, "fail"), ("G7", {"erunak_release_pct": 0}, 1, "fail"),
        ("G7", {"erunak_release_pct": 50}, 10, "pass"), ("G7", {"erunak_friendly": 0}, 1, "fail"),
        ("G7", {"absorb_heal_pct": "5.00"}, 2, "pass"), ("G7", {"absorb_heal_pct": "5.00"}, 3, "fail"),
        ("G7", {"enslave_ms_max": 20000}, 10, "pass"), ("G7", {"enslave_ms_max": 20001}, 1, "fail"),
        ("G7", {"agony_interrupts": 0}, 2, "pass"), ("G7", {"agony_interrupts": 0}, 3, "fail"),
        ("G7", {"neptulon_alive": 0}, 1, "fail"), ("G7", {"sappers_killed": 2}, 1, "fail"),
        ("G7", {"surge_all": 0}, 1, "fail"),
        ("C1", {"door1_shut": 1}, 1, "fail"), ("C1", {"door1_samples": 0}, 1, "no data"),
        ("C2", {"ulthok_summoned": 0}, 1, "fail"), ("C2", {"ulthok_after_defense_ms": 60000}, 10, "pass"),
        ("C2", {"ulthok_after_defense_ms": 60001}, 1, "fail"), ("C2", {"stalls_before_ulthok": 1}, 1, "fail"),
        ("C3", {"door4_opened": 0}, 1, "fail"), ("C3", {"door4_after_ms": 2000}, 10, "pass"),
        ("C3", {"door4_after_ms": 2001}, 1, "fail"), ("C3", {"corruptions_65s": 1}, 1, "fail"),
        ("C3", {"corruptions_120s": 1}, 1, "fail"), ("C3", {"corruptions_new": 1}, 1, "fail"),
        ("C5", {"charm_after_ms_max": 2000}, 10, "pass"),
    )

    def test_each_mechanic_bar(self):
        for name, mech, count, want in self.CASES:
            with self.subTest(gate=name, mech=mech, count=count):
                self.assertEqual(verdict(name, set_82=mixed({"mech": mech}, count)), want)

    def test_a_run_lost_before_the_defense_system_leaves_c2_without_data(self):
        """PM 2026-12-21: such a run has no C2 reading; the bar still needs every run's, so it is no data, never a
        pass."""
        unused = {"mech": {"defense_used": 0, "ulthok_summoned": 0, "ulthok_after_defense_ms": 0}}
        for count in (1, 10):
            g = gates(mixed(unused, count))["C2"]
            self.assertEqual(g.verdict, "no data", count)
            self.assertIn("run 1", g.detail)

    def test_a_run_lost_before_the_fourth_sentry_leaves_c3_without_data(self):
        lost = {"skip": ("ozumat",), "mech": {"done_mask": 7, "sentry4_dead": 0, "door4_opened": 0}}
        for count in (1, 10):
            g = gates(mixed(lost, count))["C3"]
            self.assertEqual(g.verdict, "no data", count)
            self.assertIn("run 1", g.detail)
        self.assertEqual(verdict("C3", set_82=mixed({"mech": {"door4_opened": 0}}, 1)), "fail")

    def test_a_run_closed_before_both_corruption_readings_leaves_c3_without_data(self):
        g = gates(mixed({"mech": {"corruptions_read": 0}}, 1))["C3"]
        self.assertEqual(g.verdict, "no data")
        self.assertIn("run 1", g.detail)

    def test_a_door_4_that_never_opened_fails_c3_whatever_the_corruption_readings(self):
        self.assertEqual(verdict("C3", set_82=mixed({"mech": {"door4_opened": 0, "corruptions_read": 0}}, 1)), "fail")

    def test_a_charm_2_5_seconds_after_ghursha_s_death_fails(self):
        g = gates(mixed({"mech": {"charm_after_ms_max": 2500}}, 1))["C5"]
        self.assertEqual(g.verdict, "fail")

    def test_a_kill_bar_counts_only_runs_that_killed_the_boss(self):
        no_ghursha = {"skip": ("ghursha", "ozumat"), "mech": {"done_mask": 3, "erunak_friendly": 0}}
        self.assertEqual(verdict("G7", set_82=mixed(no_ghursha, 1)), "pass")

    def test_neptulon_under_30_percent_in_a_kill_fails_c4_and_every_attempt_is_reported(self):
        g = gates(mixed({"neptulon": 29}, 1))["C4"]
        self.assertEqual(g.verdict, "fail")
        g = gates(mixed({"wipes": ("ozumat",)}, 1))["C4"]
        self.assertEqual(g.verdict, "pass")
        self.assertIn("lowest in a wipe 10%", g.detail)
        g = gates(mixed({"neptulon": 30}, 1))["C4"]
        self.assertEqual(g.verdict, "pass")
        self.assertIn("lowest in a kill 30%", g.detail)

    def test_an_ozumat_wipe_without_its_neptulon_reading_leaves_c4_without_data(self):
        log = [line for line in lines(wipes=("ozumat",)) if not line.startswith("dojo_tott_neptulon pull=1 ")]
        g = gates([run(log=log)] + [run() for _ in range(9)])["C4"]
        self.assertEqual(g.verdict, "no data")
        self.assertIn("run 1", g.detail)

    def test_a_neptulon_reading_for_a_pull_ozumat_never_fought_leaves_c4_without_data(self):
        log = lines(extra=("dojo_tott_neptulon pull=5 result=wipe min_pct=50",))
        self.assertEqual(gates([run(log=log)] + [run() for _ in range(9)])["C4"].verdict, "no data")

    def test_the_sentries_stimulus_belongs_to_c3(self):
        self.assertEqual(verdict("C3", stimuli={**STIMULI, "sentries": ["dojo_tott_stim name=sentries door4_open=0 "
                                                                         "corruptions=0"]}), "fail")
        self.assertEqual(verdict("C3", stimuli={**STIMULI, "sentries": ["dojo_tott_stim name=sentries door4_open=1 "
                                                                         "corruptions=2"]}), "fail")
        self.assertEqual(verdict("C3", stimuli={k: v for k, v in STIMULI.items() if k != "sentries"}), "no data")

    def test_flat_amounts_and_reach_are_reported(self):
        g = gates()
        self.assertEqual((g["C6"].verdict, g["C6"].detail), ("report", "76155=500,2000"))
        self.assertEqual(g["C7"].verdict, "report")
        self.assertIn("80.00", g["C7"].detail)


class OzumatReachTest(unittest.TestCase):
    def test_every_dealer_lands_damage_in_phase_three_within_90_seconds(self):
        self.assertEqual(verdict("G12"), "pass")
        self.assertEqual(verdict("G12", set_82=mixed({"mech": {"p3_dealers_hit": 2}}, 1)), "fail")
        self.assertEqual(verdict("G12", set_82=mixed({"mech": {"p3_ms": 90001}}, 1)), "fail")
        self.assertEqual(verdict("G12", set_82=mixed({"mech": {"p3_ms": 90000}}, 10)), "pass")
        self.assertEqual(verdict("G12", set_82=mixed({"mech": {"p3_dealers": 0, "p3_dealers_hit": 0}}, 1)), "fail")

    def test_three_misses_in_ten_name_o2(self):
        two = gates(mixed({"mech": {"p3_dealers_hit": 1}}, 2))["G12"]
        three = gates(mixed({"mech": {"p3_dealers_hit": 1}}, 3))["G12"]
        self.assertEqual((two.verdict, three.verdict), ("fail", "fail"))
        self.assertNotIn("O2", two.detail)
        self.assertIn("build O2", three.detail)


class StimulusTest(unittest.TestCase):
    def test_wipe_and_restart(self):
        for stim, want in (({"wipe": ["dojo_tott_stim name=wipe gossip_back_ms=60000 phase2=1"]}, "pass"),
                           ({"wipe": ["dojo_tott_stim name=wipe gossip_back_ms=60001 phase2=1"]}, "fail"),
                           ({"wipe": ["dojo_tott_stim name=wipe gossip_back_ms=1000 phase2=0"]}, "fail"),
                           ({"restart": ["dojo_tott_stim name=restart ulthok_summoned=1 engaged=0"]}, "fail"),
                           ({"restart": []}, "no data")):
            with self.subTest(stim=stim):
                self.assertEqual(verdict("G8", stimuli={**STIMULI, **stim}), want)

    def test_quick_kills_leave_no_aura(self):
        self.assertEqual(verdict("G9", stimuli={**STIMULI, "quickkill": STIMULI["quickkill"][:3]}), "no data")
        bad = STIMULI["quickkill"] + ["dojo_tott_stim name=quickkill boss=ghursha auras_left=1"]
        self.assertEqual(verdict("G9", stimuli={**STIMULI, "quickkill": bad}), "fail")

    def test_xp_and_the_elevator(self):
        self.assertEqual(verdict("G10", stimuli={**STIMULI, "xp": ["dojo_tott_stim name=xp level=81 gained=100 "
                                                                   "needed=1000"]}), "fail")
        for line, want in (("members=5 reached=4 slowest_ms=12000", "fail"),
                           ("members=5 reached=5 slowest_ms=30001", "fail"),
                           ("members=5 reached=5 slowest_ms=30000", "pass")):
            with self.subTest(line=line):
                self.assertEqual(verdict("G11", stimuli={**STIMULI, "elevator": [f"dojo_tott_stim name=elevator "
                                                                                 f"{line}"]}), want)

    def test_the_stimulus_gates_alone_are_judge_s(self):
        alone = {g.name: g for g in tott.stimulus_gates(STIMULI)}
        g = gates()
        self.assertEqual(sorted(alone), ["C3-S4", "G10", "G11", "G8", "G9"])
        for name in ("G8", "G9", "G10", "G11"):
            self.assertEqual(alone[name], g[name], name)

    def test_xp_lines_come_from_the_runs(self):
        xp = "dojo_tott_stim name=xp level=81 gained=560000 needed=1704400"
        got, why = tott.xp_lines([run(extra=[xp])], cap=90)
        self.assertEqual((got, why), ([xp], ""))
        self.assertEqual(tott.xp_lines([run(extra=[xp])], cap=81)[0], [])


if __name__ == "__main__":
    unittest.main()
