"""The Throne of the Tides gate's judge: the pre-registered bars (tot-creatures-plan.md "Gates", G1-G12 and C1-C7, G2,
C1, C3 and G9 as re-registered) over test runs. Fail closed: missing, empty or malformed input reads "no data"."""

import unittest

from leeroy_dojo.realm import gates as shared
from leeroy_dojo.realm import tott

KILL_MS = {"nazjar": 180000, "ulthok": 80000, "ghursha": 120000, "ozumat": 200000}
GOOD_MECH = dict(done_mask=15, nazjar_shields=2, geyser_casts=12, geyser_hits=0, shock_interrupts=2,
                 fissure_casts=150, fissure_streak_s_max=1, erunak_release_pct=48, erunak_friendly=1,
                 absorb_casts=5, absorb_heal_pct="1.50", enslave_ms_max=12000,
                 enslave_update_ms=0, agony_interrupts=1, neptulon_alive=1, sappers_killed=3, surge_all=1, p3_ms=60000,
                 p3_dealers=3, p3_dealers_hit=3, ozumat_reach="80.00", door1_samples=600, door1_shut=0, defense_used=1,
                 ulthok_summoned=1, ulthok_after_defense_ms=20000, stalls_before_ulthok=0, sentry4_dead=1,
                 door4_opened=1, door4_after_ms=0, corruptions_read=1, corruptions_65s=0, corruptions_120s=0,
                 corruptions_new=0, charmed_at_end=1, charm_after_ms_max=0)
KICK = "tott_agony_interrupted spell=1766"
FLATS = ["dojo_tott_flat spell=76155 amount=2000", "dojo_tott_flat spell=76155 amount=500"]


def window(player=4103, ms=12000, hp="48.20", why="half", free=3, looks=10, on=30, of=30, seen=True, end=True,
           taken="100.00"):
    """One Enslave as the log has it: the script's start with the member's health as it was taken, the observer's line
    as the member goes free (none when the aura outlived the charm: `seen`), then the script's end (none when the run
    closed first: `end`)."""
    out = [f"tott_enslave player={player} hp={taken}"]
    if seen:
        out.append(f"dojo_tott_enslave player={player} free_min={free} looks={looks} on={on} of={of}")
    if end:
        out.append(f"tott_enslave_end player={player} ms={ms} hp={hp} why={why}")
    return out


HELD = window(ms=20012, hp="96.30", why="timer", looks=18, on=54, of=54)  # nobody could break it


def mech_line(mech=None):
    fields = {**GOOD_MECH, **(mech or {})}
    return "dojo_tott_mech instance=7 " + " ".join(f"{k}={v}" for k, v in fields.items() if v is not None)


def lines(kill_ms=None, boss_deaths=None, wipes=(), tank=2.5, mech=None, skip=(), neptulon=80, flat=FLATS,
          encounter=True, extra=(), agony=None, agony_wiped=0, enslaves=(window(),), enslaves_wiped=()):
    kill = {**KILL_MS, **(kill_ms or {})}
    if agony is None:  # the script's kick lines agree with the mech line unless a test says otherwise
        want = {**GOOD_MECH, **(mech or {})}.get("agony_interrupts") if mech is not False else 0
        agony = want if isinstance(want, int) else 0
    out = []
    for boss in wipes:
        if encounter:
            out += [f"tott_encounter boss={boss} event=engage ms=0 alive=5 deaths=0",
                    *[KICK] * (agony_wiped if boss == "ghursha" else 0),
                    *[x for w in (enslaves_wiped if boss == "ghursha" else ()) for x in w],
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
                    *[KICK] * (agony if boss == "ghursha" else 0),
                    *[x for w in (enslaves if boss == "ghursha" else ()) for x in w],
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


def regen(unit, health=1000, half=500, after=500, ms=3000):
    return f"dojo_tott_regen unit={unit} max={health} half={half} after={after} ms={ms}"


REGEN = [regen("sapper"), regen("ozumat")]  # S3's Ozumat kill writes them before its own line
STIMULI = {
    "wipe": ["dojo_tott_stim name=wipe gossip_back_ms=31000 phase2=1 left_over=0"],
    "restart": ["dojo_tott_stim name=restart ulthok_summoned=1 engaged=1 forced=0"],
    "quickkill": [f"dojo_tott_stim name=quickkill boss={b} kill_ms=2000 auras_left=0" for b in tott.BOSSES] + REGEN,
    "sentries": ["dojo_tott_stim name=sentries door4_open=1 corruptions=0"],
    "xp": ["dojo_tott_stim name=xp member=1 level=81 gained=560000 gained5=560000 needed=1704400 missed=0 "
           "paying_kills=57"],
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

    def test_the_mobs_fights_change_no_verdict(self):
        """PM, 2026-12-24: `dojo_tott_trash` is for reading a short try. Whole or broken, no bar reads it, in a set
        run, a stimulus or the boot."""
        self._change_no_verdict([f"dojo_tott_trash instance=7 event={event} entry=40936 spawn=5401140 ms=61000"
                                 for event in ("join", "died", "left")]
                                + ["dojo_tott_trash instance=7 event=join entry=x spawn="])

    def test_what_ozumats_fight_did_to_the_party_changes_no_verdict(self):
        """PM, 2026-12-30: the lines a lost Ozumat pull leaves behind are for a person to read; no bar changes."""
        self._change_no_verdict([
            "dojo_tott_hurt instance=7 pull=1 phase=2 player=4101 from=44841 spell=0 hits=3 damage=15200 hit_max=6100",
            "dojo_tott_sapper instance=7 pull=1 sapper=1 event=alive pct=40.25 ms=185600",
            "dojo_tott_beast instance=7 pull=1 beast=1 event=comes after=na alive=2 ms=110000",
            "dojo_tott_beast instance=7 pull=1 beast=1 event=turns after=pet alive=2 ms=112000",
            "dojo_tott_death instance=7 pull=1 phase=2 player=4101 ms=139500",
            "dojo_tott_puddle instance=7 pull=1 player=4101 s=3",
            "dojo_tott_dealt instance=7 pull=1 phase=2 player=4103 to=44752 hits=41 damage=92400 hit_max=6200",
            "dojo_tott_pace instance=7 pull=1 player=4103 s=85 moving=31 idle=22",
            "dojo_tott_hall instance=7 pull=1 alive=2 dead=7 absent=1 living=5401141,5401150",
            "dojo_tott_dealt to=", "dojo_tott_pace s=x", "dojo_tott_hall living=x",
            "dojo_tott_hurt instance=7 pull=x", "dojo_tott_sapper", "dojo_tott_beast pull=", "dojo_tott_puddle s=-1",
            "dojo_tott_death ms="])

    def _change_no_verdict(self, told):
        lost = dict(wipes=("ghursha",), boss_deaths={"ghursha": 5}, skip=("ozumat",))
        for name, runs in (("won", {}), ("lost", lost)):
            for where in ("sets", "stimuli", "boot"):
                with self.subTest(runs=name, where=where):
                    extra = told if where == "sets" else ()
                    got = gates(set_82=[run(extra=extra, **runs) for _ in range(10)],
                                set_80=[run(level=80, extra=extra, **runs) for _ in range(5)],
                                stimuli={k: v + told for k, v in STIMULI.items()} if where == "stimuli" else None,
                                boot=tott.Boot(lines=(*told, *BOOT.lines), errors=()) if where == "boot" else BOOT)
                    self.assertEqual(got, gates(set_82=[run(**runs) for _ in range(10)],
                                                set_80=[run(level=80, **runs) for _ in range(5)]))

    def test_the_shared_judge_picks_the_dungeon(self):
        got = shared.judge("tott", [run() for _ in range(10)], [run(level=80) for _ in range(5)], STIMULI, BOOT, IDS,
                           COUNTS)
        self.assertEqual([g.name for g in got], list(tott.ORDER))
        with self.assertRaises(KeyError):
            shared.judge("made-up keep", [], [], {}, None, IDS, COUNTS)


class ClearsTest(unittest.TestCase):
    def test_nine_clears_of_ten_pass_and_eight_fail(self):
        for clears, want in ((10, "pass"), (9, "pass"), (8, "fail")):
            runs = mixed({"skip": ("ozumat",), "mech": {"done_mask": 7}}, 10 - clears)
            self.assertEqual(verdict("G2", set_82=runs), want, clears)

    def test_a_clear_is_the_instance_s_four_bosses_done_never_dc_s_count(self):
        """#682 review r1 I2: dc's record counts objectives (a full clear reads 10), so G2 reads the instance."""
        self.assertEqual(verdict("G2", set_82=[run(killed=4) for _ in range(10)]), "pass")
        for mask in (0b0111, 0b1011, 0b1101, 0b1110):
            with self.subTest(mask=mask):
                skip = tuple(b for i, b in enumerate(tott.BOSSES) if not mask >> i & 1)
                bad = {"killed": 10, "skip": skip, "mech": {"done_mask": mask}}
                self.assertEqual(verdict("G2", set_82=mixed(bad, 2)), "fail")

    def test_three_of_five_clears_at_80(self):
        for clears, want in ((4, "pass"), (3, "pass"), (2, "fail")):
            runs = [run(level=80) for _ in range(clears)] + [
                run(level=80, skip=("ghursha", "ozumat"), mech={"done_mask": 3}) for _ in range(5 - clears)]
            self.assertEqual(verdict("G3", set_80=runs), want, clears)

    def test_a_clear_takes_at_most_3000_seconds(self):
        for duration, want in ((3000, "pass"), (3001, "fail")):
            runs = mixed({"duration": duration}, 2)
            self.assertEqual(verdict("G2", set_82=runs), want, duration)

    def test_a_steered_or_crashed_run_is_not_a_clear(self):
        for bad in (run(manual=True), run(crashed=True), run(crashed=True, record=None)):
            with self.subTest(bad=bad):
                runs = [run() for _ in range(8)] + [bad, run(skip=("ulthok", "ghursha", "ozumat"),
                                                              mech={"done_mask": 1})]
                self.assertEqual(verdict("G2", set_82=runs), "fail")

    def test_cleared_is_g2_s_clear_for_the_sets_runner(self):
        """The runner judges S5's xp from a clear only (#692 review r1): tott.cleared is the clear G2 and G3 count, all
        four bosses done within 3000 s, never a steered or crashed run, and None when the run is unreadable."""
        for case, want in ((run(), True), (run(duration=3000), True), (run(duration=3001), False),
                           (run(skip=("ulthok", "ghursha", "ozumat"), mech={"done_mask": 1}), False),
                           (run(manual=True), False), (run(crashed=True), False),
                           (run(crashed=True, record=None), False), (run(mech=False), None), (run(record=None), None)):
            with self.subTest(case=case):
                self.assertIs(tott.cleared(case), want)

    def test_a_run_without_its_mech_line_or_record_is_no_data(self):
        for bad in (run(mech=False), run(record=None), run(record={"bossesKilled": 10})):
            with self.subTest(bad=bad):
                self.assertEqual(verdict("G2", set_82=[run() for _ in range(9)] + [bad]), "no data")

    def test_known_misses_fail_whatever_a_run_without_a_reading_holds(self):
        """PM 2026-12-21, #686 review r1 (g): two runs short of a clear and one unread leave 8 at most of the 9."""
        lost = {"skip": ("ozumat",), "mech": {"done_mask": 7}}
        runs = [run(mech=False)] + [run(**lost) for _ in range(2)] + [run() for _ in range(7)]
        self.assertEqual(verdict("G2", set_82=runs), "fail")
        runs = [run(mech=False)] + [run(**lost)] + [run() for _ in range(8)]
        self.assertEqual(verdict("G2", set_82=runs), "no data")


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

    def test_the_windows_include_their_edges(self):
        for boss, ms in (("nazjar", 120000), ("nazjar", 240000), ("ulthok", 50000), ("ulthok", 120000),
                         ("ghursha", 70000), ("ghursha", 170000), ("ozumat", 140000), ("ozumat", 300000)):
            with self.subTest(boss=boss, ms=ms):
                self.assertEqual(verdict("G4", set_82=[run(kill_ms={boss: ms}) for _ in range(10)]), "pass")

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

    def test_a_malformed_line_blanks_exactly_the_bars_that_read_its_kind(self):
        """#686 review r1 (h): each bar names the bad line, and a bar that does not read that kind keeps its verdict."""
        good = {name: gate.verdict for name, gate in gates().items()}
        cases = {
            "dojo_tott_mech instance=7 done_mask=x":
                ("dojo_tott_mech: bad done_mask", {"G2", "G5", "G7", "G12", "C1", "C2", "C3", "C5", "C7"}),
            "tott_encounter boss=romogg event=done ms=1 alive=5 deaths=0":
                ("tott_encounter: bad boss", {"G4", "G5", "G6", "G7", "G12", "C2", "C3", "C4", "C5", "C7"}),
            "dojo_tott_fight boss=ozumat pull=0 result=kill ms=1 tank_loss_pct_s=1":
                ("dojo_tott_fight: bad pull", {"G6", "G7", "G12", "C4"}),
            "tott_enslave_end player=x ms=1 hp=1.00 why=half": ("tott_enslave_end: bad player", {"G7"}),
        }
        for bad, (why, blank) in cases.items():
            with self.subTest(bad=bad):
                g = gates(mixed({"extra": [bad]}, 1))
                for name, gate in g.items():
                    if name in blank:
                        self.assertEqual(gate.verdict, "no data", name)
                        self.assertIn(f"run 1: {why}", gate.detail, name)
                    else:
                        self.assertEqual(gate.verdict, good[name], name)

    def test_a_done_mask_that_disagrees_with_the_done_lines_is_no_data(self):
        """#686 review r1 M5: a boss in the mask without its done line would count as cleared and drop out of every
        kill bar's population."""
        g = gates(mixed({"mech": {"done_mask": 7}}, 1))["G2"]
        self.assertEqual(g.verdict, "no data")
        self.assertIn("done_mask", g.detail)
        self.assertEqual(verdict("G2", set_82=mixed({"skip": ("ozumat",)}, 1)), "no data")

    def test_an_ozumat_pull_without_its_fight_line_leaves_c4_without_data(self):
        lost = ("tott_encounter boss=ozumat event=engage ms=0 alive=5 deaths=0",
                "tott_encounter boss=ozumat event=wipe ms=40000 alive=0 deaths=5")
        g = gates(mixed({"extra": lost}, 1))["C4"]
        self.assertEqual(g.verdict, "no data")
        self.assertIn("run 1", g.detail)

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

    def test_g1_judges_every_boot_of_the_sets(self):
        """G1 on every boot (as brc-dojo-gate 2c): an id hit in any initialised boot fails, and otherwise a boot that
        never reached World Initialized is no data."""
        hit = tott.Boot(lines=BOOT.lines, errors=("ERROR: map 643 has no grid",))
        short = tott.Boot(lines=("Using configuration file worldserver.conf",), errors=())
        self.assertEqual(verdict("G1", boot=(BOOT, BOOT)), "pass")
        self.assertEqual(verdict("G1", boot=(BOOT, hit)), "fail")
        self.assertEqual(verdict("G1", boot=(BOOT, short)), "no data")
        self.assertEqual(verdict("G1", boot=(short, hit)), "fail")
        self.assertEqual(verdict("G1", boot=()), "no data")


class DeathsAndToughnessTest(unittest.TestCase):
    def test_deaths(self):
        self.assertEqual(verdict("G5", set_82=[run(deaths=3) for _ in range(10)]), "fail")
        self.assertEqual(verdict("G5", set_82=[run(boss_deaths={"ozumat": 2}) for _ in range(10)]), "fail")
        self.assertEqual(verdict("G5", set_82=mixed({"wipes": ("nazjar",)}, 3)), "fail")
        self.assertEqual(verdict("G5", set_82=mixed({"wipes": ("nazjar",)}, 2)), "pass")

    def test_a_tough_boss_with_no_kill_line_is_no_data(self):
        """#686 review r1 (h): G6 reads each of the first three bosses' kills; one never killed is no data, while
        Ozumat's kills are not G6's to read."""
        never = {"nazjar": 14, "ulthok": 13, "ghursha": 11}
        for boss, mask in never.items():
            with self.subTest(boss=boss):
                g = gates([run(skip=(boss,), mech={"done_mask": mask}) for _ in range(10)])["G6"]
                self.assertEqual(g.verdict, "no data")
                self.assertEqual(g.detail, f"{boss}: no kill lines")
        self.assertEqual(verdict("G6", set_82=[run(skip=("ozumat",), mech={"done_mask": 7}) for _ in range(10)]),
                         "pass")

    def test_two_of_the_first_three_bosses_hurt_the_tank(self):
        self.assertEqual(verdict("G6", set_82=[run(tank={"nazjar": 1.0}) for _ in range(10)]), "pass")
        self.assertEqual(verdict("G6", set_82=[run(tank={"nazjar": 1.0, "ulthok": 1.9, "ozumat": 9.0})
                                               for _ in range(10)]), "fail")


class MechanicsTest(unittest.TestCase):
    def test_an_every_kill_bar_with_no_kill_reads_nothing(self):
        """#686 review r1 (h): G7's bars over every kill of one boss have no reading, never a pass, when no read run
        killed him; with Ozumat never killed, nothing else in G7 fails, and the bar is no data."""
        cases = {"nazjar": (14, 0, "both shield phases in Naz'jar kills"),
                 "ghursha": (11, 4, "Erunak let go at 45-50%, then friendly"),
                 "ozumat": (7, 8, "Neptulon alive, three sappers dead, Tidal Surge on everyone")}
        for boss, (mask, part, label) in cases.items():
            with self.subTest(boss=boss):
                runs = [tott._Parsed.of(run(skip=(boss,), mech={"done_mask": mask}), i) for i in range(1, 11)]
                self.assertEqual(tott._mechanics(runs, 0)[part], (None, f"{label}: no runs to judge"))
        g = gates([run(skip=("ozumat",), mech={"done_mask": 7}) for _ in range(10)])["G7"]
        self.assertEqual(g.verdict, "no data")
        self.assertIn("Neptulon alive, three sappers dead, Tidal Surge on everyone: no runs to judge", g.detail)

    CASES = (  # gate, mech override, runs with it, verdict
        ("G7", {"nazjar_shields": 1}, 1, "fail"),
        ("G7", {"geyser_hits": 1}, 2, "pass"), ("G7", {"geyser_hits": 1}, 3, "fail"),
        ("G7", {"geyser_casts": 0}, 2, "pass"), ("G7", {"geyser_casts": 0}, 3, "no data"),
        ("G7", {"geyser_casts": 0, "geyser_hits": 1}, 3, "fail"),
        ("G7", {"fissure_casts": 0}, 2, "pass"), ("G7", {"fissure_casts": 0}, 3, "no data"),
        ("G7", {"absorb_casts": 0}, 2, "pass"), ("G7", {"absorb_casts": 0}, 3, "no data"),
        ("G7", {"shock_interrupts": 0}, 2, "pass"), ("G7", {"shock_interrupts": 0}, 3, "fail"),
        ("G7", {"fissure_streak_s_max": 3}, 2, "pass"), ("G7", {"fissure_streak_s_max": 3}, 3, "fail"),
        ("G7", {"fissure_streak_s_max": 2}, 10, "pass"),
        ("G7", {"erunak_release_pct": 51}, 1, "fail"), ("G7", {"erunak_release_pct": 0}, 1, "fail"),
        ("G7", {"erunak_release_pct": 50}, 10, "pass"), ("G7", {"erunak_friendly": 0}, 1, "fail"),
        ("G7", {"erunak_release_pct": 45}, 10, "pass"), ("G7", {"erunak_release_pct": 44}, 1, "fail"),
        ("G7", {"absorb_heal_pct": "5.00"}, 2, "pass"), ("G7", {"absorb_heal_pct": "5.00"}, 3, "fail"),
        ("G7", {"enslave_ms_max": 20000}, 10, "pass"), ("G7", {"enslave_ms_max": 20001}, 1, "fail"),
        ("G7", {"enslave_ms_max": 20400, "enslave_update_ms": 400}, 10, "pass"),
        ("G7", {"enslave_ms_max": 20401, "enslave_update_ms": 400}, 1, "fail"),
        ("G7", {"enslave_ms_max": 20500, "enslave_update_ms": 900}, 10, "pass"),
        ("G7", {"enslave_ms_max": 20501, "enslave_update_ms": 900}, 1, "fail"),
        ("G7", {"enslave_update_ms": None}, 1, "no data"),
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
        ("C5", {"charmed_at_end": 0}, 9, "pass"), ("C5", {"charmed_at_end": 0}, 10, "no data"),
        ("C5", {"charmed_at_end": 0, "charm_after_ms_max": 2001}, 10, "fail"),
    )

    def test_each_mechanic_bar(self):
        for name, mech, count, want in self.CASES:
            with self.subTest(gate=name, mech=mech, count=count):
                self.assertEqual(verdict(name, set_82=mixed({"mech": mech}, count)), want)

    def test_who_lacked_the_surge_excuses_no_kill_yet(self):
        """`dojo_tott_surge` names each member surge_all=0 stands on. The PM's rule for one just raised (2026-12-25)
        comes to the judge on its own; until then such a kill is a miss, and the line, whole or broken, changes
        nothing."""
        raised = ("dojo_tott_surge pull=2 lacking=1 player=4103 spirit=0 died_ms=31000 raised_ms=350 renewed_ms=150 "
                  "blow_ms=420")
        spirit = raised.replace("spirit=0", "spirit=1")
        for line in (raised, spirit, "dojo_tott_surge pull=x player="):
            with self.subTest(line=line):
                self.assertEqual(verdict("G7", set_82=mixed({"mech": {"surge_all": 0}, "extra": (line,)}, 1)), "fail")
                self.assertEqual(gates(mixed({"extra": (line,)}, 10)), gates(mixed({}, 10)))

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

    def test_an_unreadable_new_reading_never_hides_what_a_run_failed(self):
        """An Enslave line, or a count of casts or charms, that cannot be read takes a pass away and nothing else."""
        torn = {"enslaves": (["tott_enslave player=4103 hp=?"],)}
        self.assertEqual(verdict("G7", set_82=mixed(torn, 1)), "no data")
        self.assertEqual(verdict("G7", set_82=[run(mech={"geyser_hits": 1}, **torn)]
                                 + mixed({"mech": {"geyser_hits": 1}}, 2)[:9]), "fail")
        for name, field, bad in (("G7", "geyser_casts", {"geyser_hits": 1}), ("G7", "absorb_casts", {"surge_all": 0}),
                                 ("G7", "fissure_casts", {"fissure_streak_s_max": 3}),
                                 ("C5", "charmed_at_end", {"charm_after_ms_max": 2001}),
                                 ("G2", "geyser_casts", {"done_mask": 15})):
            with self.subTest(gate=name, field=field):
                blind = {"mech": {field: None}}
                self.assertEqual(verdict(name, set_82=mixed(blind, 10)), "pass" if name == "G2" else "no data")
                if name != "G2":
                    self.assertEqual(verdict(name, set_82=mixed({"mech": {field: None, **bad}}, 10)), "fail")

    def test_c1_to_c3_say_how_many_runs_got_there_and_name_the_others(self):
        """Printed beside the verdict, which still needs every run's reading."""
        short = {"C1": ({"mech": {"door1_samples": 0}}, "no door 1 sample"),
                 "C2": ({"mech": {"defense_used": 0, "ulthok_summoned": 0, "ulthok_after_defense_ms": 0}},
                        "the defense system never used"),
                 "C3": ({"skip": ("ozumat",), "mech": {"done_mask": 7, "sentry4_dead": 0, "door4_opened": 0}},
                        "the fourth sentry never died")}
        for name, (lost, why) in short.items():
            with self.subTest(gate=name):
                g = gates(mixed(lost, 2))[name]
                self.assertEqual(g.verdict, "no data")
                self.assertIn(f"8 of 10 runs got there, no reading in run 1 ({why}), run 2 ({why})", g.detail)
                self.assertNotIn("got there", gates()[name].detail)

    def test_a_door_4_that_never_opened_fails_c3_whatever_the_corruption_readings(self):
        self.assertEqual(verdict("C3", set_82=mixed({"mech": {"door4_opened": 0, "corruptions_read": 0}}, 1)), "fail")

    def test_a_charm_2_5_seconds_after_ghursha_s_death_fails(self):
        g = gates(mixed({"mech": {"charm_after_ms_max": 2500}}, 1))["C5"]
        self.assertEqual(g.verdict, "fail")

    def test_a_known_fail_beats_a_run_without_a_reading(self):
        """PM 2026-12-21, #686 review r1 (g): the bar's verdict is fail, and the unread run is still named."""
        unused = run(mech={"defense_used": 0, "ulthok_summoned": 0, "ulthok_after_defense_ms": 0})
        g = gates([unused, run(mech={"ulthok_after_defense_ms": 90000})] + [run() for _ in range(8)])["C2"]
        self.assertEqual(g.verdict, "fail")
        self.assertIn("run 1", g.detail)
        shut = {**STIMULI, "sentries": ["dojo_tott_stim name=sentries door4_open=0 corruptions=0"]}
        self.assertEqual(verdict("C3", set_82=mixed({"mech": {"corruptions_read": 0}}, 1), stimuli=shut), "fail")

    def test_a_known_g7_fail_beats_an_unusable_run(self):
        runs = [run(encounter=False)] + [run(mech={"geyser_hits": 1}) for _ in range(3)] + [run() for _ in range(6)]
        self.assertEqual(verdict("G7", set_82=runs), "fail")
        runs = [run(encounter=False)] + [run(mech={"geyser_hits": 1}) for _ in range(2)] + [run() for _ in range(7)]
        self.assertEqual(verdict("G7", set_82=runs), "no data")

    def test_g7_needs_the_kill_lines_its_readings_come_with(self):
        """#686 review r1 I1: the observer writes every kill-pull reading with its kill line; without the line, a 0
        would pass by absence."""
        log = [line for line in lines() if not line.startswith("dojo_tott_fight boss=ulthok ")]
        g = gates([run(log=log)] + [run() for _ in range(9)])["G7"]
        self.assertEqual(g.verdict, "no data")
        self.assertIn("run 1", g.detail)

    def test_the_observer_s_agony_count_must_match_the_script_s(self):
        """#688 review r1 C2 (PM): agony_interrupts counts what ErunakGhursha's SpellHit counts, and the script's own
        tott_agony_interrupted lines in Ghur'sha's kill pull must agree, or the run's G7 reading is unusable."""
        g = gates(mixed({"agony": 0}, 1))["G7"]
        self.assertEqual(g.verdict, "no data")
        self.assertIn("run 1", g.detail)
        self.assertIn("tott_agony_interrupted", g.detail)
        self.assertEqual(verdict("G7", set_82=mixed({"agony": 2}, 1)), "no data")
        self.assertEqual(verdict("G7", set_82=mixed({"agony": 2, "mech": {"agony_interrupts": 2}}, 10)), "pass")
        self.assertEqual(verdict("G7", set_82=mixed({"agony": 0, "mech": {"agony_interrupts": 0}}, 2)), "pass")
        self.assertEqual(verdict("G7", set_82=mixed({"agony": 0, "mech": {"agony_interrupts": 0}}, 3)), "fail")
        self.assertEqual(verdict("G2", set_82=mixed({"agony": 0}, 1)), "pass")

    def test_only_the_kill_pull_s_agony_lines_count(self):
        self.assertEqual(verdict("G7", set_82=mixed({"wipes": ("ghursha",), "agony_wiped": 2}, 10)), "pass")
        self.assertEqual(verdict("G7", set_82=mixed({"extra": [KICK]}, 1)), "no data")
        bad = mixed({"agony": 0, "mech": {"agony_interrupts": 0}, "skip": ("ghursha", "ozumat"),
                     "extra": ["tott_agony_interrupted spell=x"]}, 1)
        self.assertEqual(verdict("G7", set_82=bad), "no data")

    def test_every_enslave_counts_whether_or_not_ghursha_died(self):
        """#686 review r1 I2: the Enslave bar is not bound to kills, and a run that wiped on him counts."""
        lost = {"skip": ("ghursha", "ozumat"), "mech": {"done_mask": 3, "enslave_ms_max": 25000}}
        self.assertEqual(verdict("G7", set_82=mixed(lost, 1)), "fail")

    def test_c5_needs_a_run_that_reached_ghursha(self):
        """#686 review r1 (d): with no Ghur'sha pull in any run there was nothing to stay charmed after. A member
        read as charmed when he ended does not stand in for the pull no line tells of (review of #774, I1)."""
        lost = {"skip": ("ghursha", "ozumat"), "mech": {"done_mask": 3, "charmed_at_end": 1}}
        g = gates(mixed(lost, 10))["C5"]
        self.assertEqual((g.verdict, g.detail), ("no data", "no run reached Ghur'sha"))
        self.assertEqual(verdict("C5", set_82=mixed(lost, 9)), "pass")

    def test_c5_needs_a_member_charmed_as_ghursha_ended(self):
        """#686 review r1 (d) and the PM's rule A, 2026-12-24: with nobody charmed at any of his ends, nobody could
        have stayed charmed after."""
        lost = {"skip": ("ghursha", "ozumat"), "mech": {"done_mask": 3, "charmed_at_end": 0}}
        self.assertEqual(verdict("C5", set_82=mixed(lost, 10)), "no data")
        self.assertEqual(verdict("C5", set_82=mixed(lost, 9)), "pass")
        g = gates(mixed({"mech": {"charmed_at_end": 0}}, 10))["C5"]
        self.assertIn("nobody charmed as Ghur'sha ended", g.detail)

    def test_c4_without_an_ozumat_kill_is_no_data(self):
        lost = {"skip": ("ozumat",), "mech": {"done_mask": 7}}
        self.assertEqual(verdict("C4", set_82=mixed(lost, 10)), "no data")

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

    def test_a_door_4_that_stayed_shut_in_the_sentries_prep_fails_c3(self):
        """PM 2026-12-24, rule B: the door not opening is the reading. Its line comes from S4's first half, which the
        runner files under that half's name."""
        shut = {k: v for k, v in STIMULI.items() if k != "sentries"}
        shut["sentries-prep"] = ["dojo_tott_stim name=sentries door4_open=0 corruptions=3"]
        self.assertEqual(verdict("C3", stimuli=shut), "fail")
        self.assertEqual(verdict("C3", stimuli={**STIMULI, "sentries-prep": []}), "pass")

    def test_flat_amounts_and_reach_are_reported(self):
        g = gates()
        self.assertEqual((g["C6"].verdict, g["C6"].detail), ("report", "76155=500,2000"))
        self.assertEqual(g["C7"].verdict, "report")
        self.assertIn("80.00", g["C7"].detail)


class EnslaveTest(unittest.TestCase):
    """G7's Enslave bar (tot-creatures-plan.md, registered 2026-12-24): every counted Enslave is broken by damage, the
    member at half health and free before the 20 s timer, in every run, killed or not."""

    def judged(self, *enslaves, count=1, **kw):
        return gates(mixed({"enslaves": enslaves, **kw}, count))["G7"]

    def test_three_untouched_enslaves_fail(self):
        """The hole this bar closes: an Enslave nobody touches ends at 20 s by itself, inside "over in 20 s"."""
        g = self.judged(HELD, HELD, HELD, mech={"enslave_ms_max": 20012, "enslave_update_ms": 100})
        self.assertEqual(g.verdict, "fail")
        self.assertIn("every Enslave over in 20 s 10/10", g.detail)
        self.assertIn("run 1: timer at 96.30%", g.detail)

    def over(self, runs):
        """G7's part "every Enslave over in 20 s" by itself: its verdict and its text."""
        part, = [part for part in tott._mechanics([tott._Parsed.of(r) for r in runs], 0) if "over in 20 s" in part[1]]
        return part

    def test_over_in_20_s_needs_an_enslave_that_was_timed(self):
        """Rule A (review of #797, M3): with nobody enslaved in any run, none could have lasted too long. The part says
        so itself, whatever the counted Enslaves beside it say."""
        never = {"enslaves": (), "mech": {"enslave_ms_max": 0}}
        self.assertEqual(self.over([run(**never) for _ in range(10)]),
                         (None, "every Enslave over in 20 s 10/10, timed in 0 of 10 runs"))
        self.assertEqual(self.over(mixed(never, 9)), (True, "every Enslave over in 20 s 10/10, timed in 1 of 10 runs"))
        self.assertEqual(self.over([run() for _ in range(10)]),
                         (True, "every Enslave over in 20 s 10/10, timed in 10 of 10 runs"))
        long = {"mech": {"enslave_ms_max": 20001}}
        self.assertEqual(self.over([run(**long)] + [run(**never) for _ in range(9)]),
                         (False, "every Enslave over in 20 s 9/10, timed in 1 of 10 runs"))

    def test_an_enslave_the_observer_never_timed_is_no_reading(self):
        """The script's lines tell of one, and the longest time still says 0: nobody knows how long it was."""
        lost = {"mech": {"enslave_ms_max": 0}}
        for count in (1, 10):
            with self.subTest(runs=count):
                g = gates(mixed(lost, count))["G7"]
                self.assertEqual(g.verdict, "no data", g.detail)
                self.assertIn(f"every Enslave over in 20 s 10/10, timed in {10 - count} of 10 runs, not timed in run 1",
                              g.detail)
        runs = [run(**lost), run(mech={"enslave_ms_max": 20001})] + [run() for _ in range(8)]
        self.assertEqual(verdict("G7", set_82=runs), "fail")

    def test_a_break_is_half_health_before_the_timer(self):
        for ms, hp, why, want in ((19999, "50.00", "half", "pass"), (400, "3.10", "half", "pass"),
                                  (19999, "50.01", "half", "fail"), (20000, "50.00", "half", "fail"),
                                  (20000, "49.00", "timer", "fail")):
            with self.subTest(ms=ms, hp=hp, why=why):
                self.assertEqual(self.judged(window(ms=ms, hp=hp, why=why)).verdict, want)

    def test_a_failed_enslave_names_its_cause_and_the_counts(self):
        """PM 2026-12-24: "level" when the free non-healers had the member as their target in at least 90% of the
        looks, "R8" under that, and no cause from fewer than three looks. The cause never changes the verdict."""
        for looks, on, of, cause in ((18, 54, 54, "level"), (10, 27, 30, "level"), (10, 26, 30, "R8"),
                                     (18, 0, 54, "R8"), (3, 9, 9, "level"), (2, 6, 6, "too short to tell"),
                                     (0, 0, 0, "too short to tell")):
            with self.subTest(looks=looks, on=on, of=of):
                g = self.judged(window(ms=20012, hp="96.30", why="timer", looks=looks, on=on, of=of))
                self.assertEqual(g.verdict, "fail")
                self.assertIn(f"{cause}: on the member in {on} of {of}", g.detail)

    def test_a_charm_gone_without_a_break_fails_and_is_named(self):
        """PM 2026-12-24: an unknown end is no break by damage. The aura may outlive the charm, so its line may lack."""
        for seen in (True, False):
            with self.subTest(seen=seen):
                g = self.judged(window(ms=5000, hp="80.00", why="charm_gone", seen=seen))
                self.assertEqual(g.verdict, "fail")
                self.assertIn("run 1: charm_gone at 80.00%", g.detail)

    def test_an_enslave_nobody_could_break_is_listed_and_not_counted(self):
        good = window()
        cases = {"fewer than two free": window(ms=20012, hp="96.30", why="timer", free=1),
                 "died": window(ms=9000, hp="0.00", why="died"), "left": window(ms=9000, hp="-", why="left"),
                 "ghursha_dead": window(ms=9000, hp="70.00", why="ghursha_dead"),
                 "reset": window(ms=9000, hp="70.00", why="reset")}
        for reason, cut in cases.items():
            with self.subTest(reason=reason):
                g = self.judged(good, cut)
                self.assertEqual(g.verdict, "pass", g.detail)
                self.assertIn(f"not counted: run 1 {reason}", g.detail)
                self.assertEqual(self.judged(cut).verdict, "no data")  # a kill without one counted Enslave
        for why in ("died", "left", "ghursha_dead", "reset"):  # the observer's line can come late or never there
            with self.subTest(unseen=why):
                hp = "-" if why == "left" else "70.00"
                self.assertEqual(self.judged(good, window(ms=9000, hp=hp, why=why, seen=False)).verdict, "pass")

    def test_an_enslave_open_as_the_run_closed_is_listed_and_not_counted(self):
        """The run's lines stop in the middle of Ghur'sha's fight: no wipe or done line follows the open Enslave."""
        engage = "tott_encounter boss=ghursha event=engage ms=0 alive=5 deaths=0"
        for seen in (True, False):
            with self.subTest(seen=seen):
                closed = {"skip": ("ghursha", "ozumat"), "mech": {"done_mask": 3},
                          "extra": [engage, *window(), *window(end=False, seen=seen)]}
                g = gates(mixed(closed, 1))["G7"]
                self.assertEqual(g.verdict, "pass", g.detail)
                self.assertIn("not counted: run 1 run closed", g.detail)

    def test_an_enslave_open_at_ghursha_s_end_lost_a_line_and_is_no_data(self):
        """Review of #774, I2: the script lets go of a member before it writes Ghur'sha's wipe or done line, so an
        Enslave still open there lost its end line, and nobody can say whether it was broken."""
        for name, bad in {"done": {"enslaves": (window(), HELD[:-1])},
                          "done, never seen": {"enslaves": (window(), HELD[:1])},
                          "wipe": {"wipes": ("ghursha",), "enslaves_wiped": (HELD[:-1],)}}.items():
            for count in (1, 10):
                with self.subTest(name=name, count=count):
                    g = gates(mixed(bad, count))["G7"]
                    self.assertEqual(g.verdict, "no data", g.detail)
                    self.assertIn("run 1: tott_enslave: no end before Ghur'sha's", g.detail)
        self.assertEqual(verdict("G2", set_82=mixed({"enslaves": (window(), HELD[:-1])}, 1)), "pass")

    def test_a_lost_line_never_hides_an_unbroken_enslave_of_the_same_run(self):
        g = self.judged(HELD, HELD[:-1])
        self.assertEqual(g.verdict, "fail", g.detail)
        self.assertIn("run 1: timer at 96.30%", g.detail)
        self.assertEqual(self.judged(HELD, [HELD[1]]).verdict, "fail")

    def test_a_member_taken_at_half_health_or_less_was_not_freed_by_the_party(self):
        """PM 2026-12-24: Ghur'sha lets go of a member at half health at once, so one taken there breaks by itself. It
        is listed and not counted, however it ended."""
        at_once = dict(ms=200, looks=0, on=0, of=0)
        for taken, hp, counted in (("50.00", "50.00", False), ("12.00", "9.50", False), ("50.01", "49.00", True)):
            with self.subTest(taken=taken):
                low = window(taken=taken, hp=hp, **at_once)
                g = self.judged(window(), low)
                self.assertEqual(g.verdict, "pass", g.detail)
                self.assertEqual("not counted: run 1 taken under half" in g.detail, not counted, g.detail)
                self.assertEqual(self.judged(low).verdict, "pass" if counted else "no data")
        healed = window(taken="40.00", ms=20012, hp="96.30", why="timer")  # nor does it count against them
        self.assertEqual(self.judged(window(), healed).verdict, "pass")

    def test_two_free_non_healers_are_enough_to_count(self):
        self.assertEqual(self.judged(window(ms=20012, hp="96.30", why="timer", free=2)).verdict, "fail")

    def test_a_kill_without_a_counted_enslave_is_no_data_and_a_known_fail_beats_it(self):
        g = self.judged()
        self.assertEqual(g.verdict, "no data")
        self.assertIn("run 1", g.detail)
        runs = [run(enslaves=()), run(enslaves=(HELD,))] + [run() for _ in range(8)]
        self.assertEqual(verdict("G7", set_82=runs), "fail")

    def test_a_lost_pull_s_enslaves_count_and_a_run_without_his_kill_needs_none(self):
        self.assertEqual(self.judged(window(), wipes=("ghursha",), enslaves_wiped=(HELD,)).verdict, "fail")
        lost = {"skip": ("ghursha", "ozumat"), "mech": {"done_mask": 3}}
        self.assertEqual(verdict("G7", set_82=mixed(lost, 1)), "pass")
        held = {**lost, "wipes": ("ghursha",), "enslaves_wiped": (HELD,)}
        self.assertEqual(verdict("G7", set_82=mixed(held, 1)), "fail")

    def test_enslave_lines_out_of_order_are_no_data(self):
        start, seen, end = window()
        other = seen.replace("4103", "4104")
        for name, bad in {"an end without its start": [end], "a start inside another": [start, start, seen, end],
                          "a break the observer never saw": [start, end], "another member's line": [start, other, end],
                          "a line with no Enslave": [seen], "the observer's line twice": [start, seen, seen, end],
                          "another member's end": [start, seen, end.replace("4103", "4104")],
                          "health only a member gone lacks": [start, seen, end.replace("48.20", "-")],
                          "a start without the member's health": [start.split(" hp=")[0], seen, end],
                          "a reason nobody knows": [start, seen, end.replace("half", "tired")]}.items():
            with self.subTest(name=name):
                g = self.judged(window(), bad)
                self.assertEqual(g.verdict, "no data", g.detail)
                self.assertIn("run 1: ", g.detail)


class OzumatReachTest(unittest.TestCase):
    def test_every_dealer_lands_damage_in_phase_three_within_90_seconds(self):
        self.assertEqual(verdict("G12"), "pass")
        self.assertEqual(verdict("G12", set_82=mixed({"mech": {"p3_dealers_hit": 2}}, 1)), "fail")
        self.assertEqual(verdict("G12", set_82=mixed({"mech": {"p3_ms": 90001}}, 1)), "fail")
        self.assertEqual(verdict("G12", set_82=mixed({"mech": {"p3_ms": 90000}}, 10)), "pass")
        self.assertEqual(verdict("G12", set_82=mixed({"mech": {"p3_dealers": 0, "p3_dealers_hit": 0}}, 1)),
                         "no data")

    def test_a_kill_with_no_dealer_left_is_no_data_never_a_miss(self):
        """#686 review r1 (b): with no living dealer at phase 3's last second, the reach was not read."""
        none_left = {"mech": {"p3_dealers": 0, "p3_dealers_hit": 0}}
        g = gates(mixed(none_left, 3))["G12"]
        self.assertEqual(g.verdict, "no data")
        self.assertNotIn("O2", g.detail)
        runs = [run(**none_left), run(mech={"p3_dealers_hit": 2})] + [run() for _ in range(8)]
        self.assertEqual(verdict("G12", set_82=runs), "fail")

    def test_a_kill_with_no_dealer_left_still_fails_a_phase_three_past_90_seconds(self):
        """Its time is read though its reach is not (review r1 (g)); it is still no miss toward O2 (b)."""
        slow = {"mech": {"p3_dealers": 0, "p3_dealers_hit": 0, "p3_ms": 90001}}
        g = gates(mixed(slow, 3))["G12"]
        self.assertEqual(g.verdict, "fail")
        self.assertNotIn("O2", g.detail)

    def test_g12_needs_the_kill_lines_its_readings_come_with(self):
        log = [line for line in lines() if not line.startswith(("dojo_tott_fight boss=ozumat ", "dojo_tott_neptulon "))]
        g = gates([run(log=log)] + [run() for _ in range(9)])["G12"]
        self.assertEqual(g.verdict, "no data")
        self.assertIn("run 1", g.detail)

    def test_without_an_ozumat_kill_g12_is_no_data(self):
        lost = {"skip": ("ozumat",), "mech": {"done_mask": 7}}
        self.assertEqual(verdict("G12", set_82=mixed(lost, 10)), "no data")

    def test_three_misses_in_ten_name_o2(self):
        two = gates(mixed({"mech": {"p3_dealers_hit": 1}}, 2))["G12"]
        three = gates(mixed({"mech": {"p3_dealers_hit": 1}}, 3))["G12"]
        self.assertEqual((two.verdict, three.verdict), ("fail", "fail"))
        self.assertNotIn("O2", two.detail)
        self.assertIn("build O2", three.detail)


class StimulusTest(unittest.TestCase):
    def test_wipe_and_restart(self):
        wipe, restart = "dojo_tott_stim name=wipe gossip_back_ms=", "dojo_tott_stim name=restart ulthok_summoned="
        for stim, want in (({"wipe": [wipe + "60000 phase2=1 left_over=0"]}, "pass"),
                           ({"wipe": [wipe + "60001 phase2=1 left_over=0"]}, "fail"),
                           ({"wipe": [wipe + "1000 phase2=0 left_over=0"]}, "fail"),
                           ({"wipe": [wipe + "1000 phase2=1 left_over=1"]}, "fail"),
                           ({"wipe": [wipe + "1000 phase2=1"]}, "no data"),
                           ({"restart": [restart + "1 engaged=0 forced=1"]}, "fail"),
                           ({"restart": [restart + "1 engaged=1 forced=1"]}, "pass"),
                           ({"restart": []}, "no data")):
            with self.subTest(stim=stim):
                self.assertEqual(verdict("G8", stimuli={**STIMULI, **stim}), want)

    def test_g8_names_an_ozumat_left_over_and_a_forced_pull(self):
        """PM 2026-12-24: an Ozumat still alive as S1's second attempt starts is a failure (tott-9), and a pull S2 had
        to force is printed, never a bar (rule G)."""
        self.assertIn("S2: Ulthok summoned and engaged in 1/1, 0 by a forced pull", gates()["G8"].detail)
        stim = {"wipe": ["dojo_tott_stim name=wipe gossip_back_ms=1000 phase2=0 left_over=1"],
                "restart": ["dojo_tott_stim name=restart ulthok_summoned=1 engaged=1 forced=1"]}
        g = gates(stimuli={**STIMULI, **stim})["G8"]
        self.assertIn("Ozumat left over from the wipe in 1", g.detail)
        self.assertIn("1 by a forced pull", g.detail)

    def test_quick_kills_leave_no_aura(self):
        self.assertEqual(verdict("G9", stimuli={**STIMULI, "quickkill": STIMULI["quickkill"][:3]}), "no data")
        bad = STIMULI["quickkill"][:2] + ["dojo_tott_stim name=quickkill boss=ghursha kill_ms=2000 auras_left=1",
                                          STIMULI["quickkill"][3], *REGEN]
        self.assertEqual(verdict("G9", stimuli={**STIMULI, "quickkill": bad}), "fail")

    def test_s3_is_one_quick_kill_of_each_boss_within_5_seconds(self):
        """PM 2026-12-21: S3 is four runs, one a boss; #686 review r1 (c): a kill past 5 s of its pull (Ozumat's: of
        phase 3) is no quick kill, so it reads nothing."""
        def stim(*extra, ozumat="kill_ms=2000 auras_left=0"):
            return {**STIMULI, "quickkill": STIMULI["quickkill"][:3] + [
                f"dojo_tott_stim name=quickkill boss=ozumat {ozumat}", *REGEN, *extra]}
        self.assertEqual(verdict("G9", stimuli=stim(ozumat="kill_ms=5000 auras_left=0")), "pass")
        self.assertEqual(verdict("G9", stimuli=stim(ozumat="kill_ms=5001 auras_left=0")), "no data")
        self.assertEqual(verdict("G9", stimuli=stim(ozumat="auras_left=0")), "no data")
        again = "dojo_tott_stim name=quickkill boss=ulthok kill_ms=2000 auras_left=0"
        g = gates(stimuli=stim(again))["G9"]
        self.assertEqual(g.verdict, "no data")
        self.assertIn("4 in all", g.detail)

    def test_s3_proves_a_sapper_and_ozumat_do_not_heal_themselves(self):
        """PM 2026-12-24: one blow kills either way, so S3 halves a sapper's health and Ozumat's and reads each 3 s
        later. A creature out of combat gives itself a third of its health every 2 s: health that went up fails."""
        def judged(*lines):
            return gates(stimuli={**STIMULI, "quickkill": STIMULI["quickkill"][:4] + list(lines)})["G9"]
        for unit in ("sapper", "ozumat"):
            other, = (line for line in REGEN if f"unit={unit} " not in line)
            for after, want in ((500, "pass"), (499, "pass"), (1, "pass"), (501, "fail"), (833, "fail")):
                with self.subTest(unit=unit, after=after):
                    g = judged(other, regen(unit, after=after))
                    self.assertEqual(g.verdict, want, g.detail)
                    if want == "fail":
                        self.assertIn(f"{unit} healed itself: 500 to {after} of 1000 in 3000 ms", g.detail)
            for name, bad in {"no reading": [], "too soon": [regen(unit, ms=2999)],
                              "never halved": [regen(unit, half=900, after=900)], "dead": [regen(unit, after=0)],
                              "no health at all": [regen(unit, health=0, half=0, after=0)],
                              "malformed": [f"dojo_tott_regen unit={unit} max=1000 half=500 after=500"],
                              "another unit": [regen("neptulon")]}.items():
                with self.subTest(unit=unit, name=name):
                    g = judged(other, *bad)
                    self.assertEqual(g.verdict, "no data", g.detail)
        self.assertEqual(judged(regen("sapper", health=77491, half=38745, after=38745), REGEN[1]).verdict, "pass")
        # A unit that healed fails the bar whatever else is missing, and one clean reading hides no other.
        self.assertEqual(judged(regen("sapper", after=833)).verdict, "fail")
        self.assertEqual(judged(*REGEN, regen("sapper", after=833)).verdict, "fail")

    def test_the_quick_kill_auras_are_the_plan_s(self):
        """The plan's G9 row, as re-registered 2026-12-21."""
        self.assertEqual(tott.QUICK_KILL_AURAS, (80564, 75992, 76026, 76094, 76207, 76213, 76230, 76155, 83561, 83608))

    def test_a_known_fail_beats_a_missing_stimulus(self):
        """PM 2026-12-21, #686 review r1 (g)."""
        late = {"wipe": ["dojo_tott_stim name=wipe gossip_back_ms=60001 phase2=1 left_over=0"], "restart": []}
        self.assertEqual(verdict("G8", stimuli={**STIMULI, **late}), "fail")
        left = STIMULI["quickkill"][:2] + ["dojo_tott_stim name=quickkill boss=ghursha kill_ms=2000 auras_left=1"]
        self.assertEqual(verdict("G9", stimuli={**STIMULI, "quickkill": left}), "fail")

    def test_xp_and_the_elevator(self):
        self.assertEqual(verdict("G10", stimuli={**STIMULI, "xp": ["dojo_tott_stim name=xp member=1 level=81 "
                                                                   "gained=100 gained5=100 needed=1000 missed=0 "
                                                                   "paying_kills=57"]}), "fail")
        for line, want in (("members=5 reached=4 slowest_ms=12000", "fail"),
                           ("members=5 reached=0 slowest_ms=0", "fail"),
                           ("members=5 reached=5 slowest_ms=30001", "fail"),
                           ("members=5 reached=5 slowest_ms=30000", "pass")):
            with self.subTest(line=line):
                self.assertEqual(verdict("G11", stimuli={**STIMULI, "elevator": [f"dojo_tott_stim name=elevator "
                                                                                 f"{line}"]}), want)

    def test_g10_judges_every_member_and_says_who_missed_a_paid_kill(self):
        """A kill pays only the living. The verdict reads every member; the missed kills are printed beside it."""
        line = ("dojo_tott_stim name=xp member=1 level=81 gained={0} gained5={0} needed=1000 missed={1} "
                "paying_kills=57").format
        for rows, want in (([line(330, 0), line(250, 3)], "fail"), ([line(330, 0), line(310, 1)], "pass"),
                           ([line(330, 1), line(330, 2)], "pass"), ([line(330, 0), line(300, 0)], "pass")):
            with self.subTest(rows=rows):
                self.assertEqual(verdict("G10", stimuli={**STIMULI, "xp": rows}), want)
        g = gates(stimuli={**STIMULI, "xp": [line(330, 0), line(250, 3), line(300, 1)]})["G10"]
        self.assertIn("2 of 3 members missed paid kills (0, 3, 1)", g.detail)
        self.assertIn("(0, 3, 1) of 57", g.detail)
        self.assertNotIn("missed", gates()["G10"].detail)

    def g10(self, *shares, rest="missed=0 paying_kills=57", member=" member={}"):
        return gates(stimuli={**STIMULI, "xp": [f"dojo_tott_stim name=xp{member.format(i)} level=81 {share} "
                                                f"needed=1000 {rest}" for i, share in enumerate(shares, 1)]})["G10"]

    def test_g10_reads_the_share_of_five_living_members_as_well(self):
        """PM, 2026-12-24: the core pays the living more while a member is dead. The raw window stands, as on main, and
        the share as if all five were alive must be inside it too, so this only ever tightens the verdict."""
        for gained5, want in ((299, "fail"), (300, "pass"), (360, "pass"), (361, "fail")):
            self.assertEqual(self.g10(f"gained=330 gained5={gained5}").verdict, want, gained5)
        lifted = self.g10("gained=305 gained5=290")
        self.assertEqual(lifted.verdict, "fail")
        self.assertIn("1/1 inside 30-36%: 30.500%", lifted.detail)
        self.assertIn("as if five were alive 0/1 inside 30-36%: 29.000%", lifted.detail)
        self.assertEqual(self.g10("gained=370 gained5=330").verdict, "fail", "the raw window stands")
        self.assertEqual(self.g10("gained=330 gained5=330", "gained=330 gained5=299").verdict, "fail", "one member")

    def test_g10_without_the_share_of_five_never_passes(self):
        """A line from before it, one whose rate the observer could not read, or a torn one: no data. A known fail
        still fails, whatever else is missing."""
        damaged = ("", " gained5=na", " gained5=?", " gained5=EVIL", " gained5=", " gained5=-3")
        for unread in (f"gained=330{share}" for share in damaged):
            got = self.g10(unread)
            self.assertEqual(got.verdict, "no data", unread)
            self.assertIn("no share of five in 1 of 1 lines", got.detail)
            self.assertEqual(self.g10(unread, "gained=330 gained5=330").verdict, "no data", unread)
            self.assertEqual(self.g10(unread, "gained=330 gained5=299").verdict, "fail", unread)
            self.assertEqual(self.g10(unread, "gained=299 gained5=330").verdict, "fail", unread)
        for unread in (f"gained=299{share}" for share in damaged):
            self.assertEqual(self.g10(unread).verdict, "fail", "main fails it")
        for rest in ("missed=0", "missed=0 paying_kills=?", "missed=? paying_kills=57"):
            self.assertEqual(self.g10("gained=330 gained5=330", rest=rest).verdict, "no data", rest)
            self.assertEqual(self.g10("gained=330 gained5=299", rest=rest).verdict, "fail", rest)

    def test_g10_needs_every_line_s_member(self):
        """The line names its member, from 1. One that does not is no data, and never hides a fail."""
        for member in ("", " member=", " member=0", " member=EVIL", " member=-3"):
            with self.subTest(member=member):
                got = self.g10("gained=330 gained5=330", member=member)
                self.assertEqual(got.verdict, "no data")
                self.assertIn("no member in 1 of 1 lines", got.detail)
                self.assertEqual(self.g10("gained=330 gained5=330", "gained=330 gained5=299", member=member).verdict,
                                 "fail")
                self.assertEqual(self.g10("gained=299 gained5=330", member=member).verdict, "fail", "main fails it")

    def test_an_unreadable_new_reading_never_hides_a_stimulus_that_failed(self):
        stim = "dojo_tott_stim name={}".format
        cases = (("G8", {"wipe": [stim("wipe gossip_back_ms=60001 phase2=1 left_over=?")]}, "fail"),
                 ("G8", {"wipe": [stim("wipe gossip_back_ms=1000 phase2=1 left_over=?")]}, "no data"),
                 ("G8", {"restart": [stim("restart ulthok_summoned=1 engaged=0 forced=?")]}, "fail"),
                 ("G8", {"restart": [stim("restart ulthok_summoned=1 engaged=1 forced=?")]}, "no data"),
                 ("G10", {"xp": [stim("xp level=81 gained=299 needed=1000 missed=?")]}, "fail"),
                 ("G10", {"xp": [stim("xp level=81 gained=330 needed=1000 missed=?")]}, "no data"),
                 ("C3", {"sentries": [stim("sentries door4_open=0 corruptions=0")],
                         "sentries-prep": [stim("sentries door4_open=0 corruptions=?")]}, "fail"),
                 ("C3", {"sentries-prep": [stim("sentries door4_open=0 corruptions=?")]}, "no data"))
        for name, lines_, want in cases:
            with self.subTest(gate=name, lines=lines_):
                self.assertEqual(verdict(name, stimuli={**STIMULI, **lines_}), want)

    def test_the_stimulus_gates_alone_are_judge_s(self):
        alone = {g.name: g for g in tott.stimulus_gates(STIMULI)}
        g = gates()
        self.assertEqual(sorted(alone), ["C3-S4", "G10", "G11", "G8", "G9"])
        for name in ("G8", "G9", "G10", "G11"):
            self.assertEqual(alone[name], g[name], name)

    def test_xp_lines_come_from_the_runs(self):
        [xp] = STIMULI["xp"]
        got, why = tott.xp_lines([run(extra=[xp])], cap=90)
        self.assertEqual((got, why), ([xp], ""))
        self.assertEqual(tott.xp_lines([run(extra=[xp])], cap=81)[0], [])


if __name__ == "__main__":
    unittest.main()
