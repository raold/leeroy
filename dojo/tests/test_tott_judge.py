"""The Throne of the Tides gate's judge: the pre-registered bars (tot-creatures-plan.md "Gates", G1-G12 and C1-C7, G2,
C1, C3 and G9 as re-registered) over test runs. Fail closed: missing, empty or malformed input reads "no data"."""

import re
import unittest

import dc_way
from instance_lines import told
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
                 corruptions_new=0, charmed_at_end=1, charm_after_ms_max=0, before_ulthok_samples=3,
                 corruptions_before_max=4, stall_samples=0)
# What a good run leaves at 0 and one line of the build has to show above it (gate rule H).
SHOWN = dict(geyser_hits=1, stall_samples=2)
# What the mech line counts from a boss's pull on. It stays 0 in a run that ended before him.
COUNTED = {"ulthok": ("fissure_casts", "fissure_streak_s_max"),
           "ghursha": ("erunak_release_pct", "erunak_friendly", "absorb_casts", "absorb_heal_pct", "enslave_ms_max",
                       "enslave_update_ms", "agony_interrupts", "charmed_at_end", "charm_after_ms_max"),
           "ozumat": ("neptulon_alive", "sappers_killed", "surge_all", "p3_ms", "p3_dealers", "p3_dealers_hit",
                      "ozumat_reach")}
CRASHED = {"record": None, "crashed": True, "log": []}  # a crashed run as the runner has it (runs.py): no line at all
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


def lines(kill_ms=None, boss_deaths=None, wipes=(), tank=2.5, mech=None, skip=(), neptulon=80, flat=None,
          encounter=True, extra=(), agony=None, agony_wiped=0, enslaves=(window(),), enslaves_wiped=()):
    kill = {**KILL_MS, **(kill_ms or {})}
    if agony is None:  # the script's kick lines agree with the mech line unless a test says otherwise
        want = {**GOOD_MECH, **(mech or {})}.get("agony_interrupts") if mech is not False else 0
        agony = want if isinstance(want, int) else 0
    if flat is None:  # Tidal Surge's amounts, so only of a run that fought Ozumat
        flat = FLATS if "ozumat" in wipes or "ozumat" not in skip else ()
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


def run(killed=None, duration=2400, deaths=0, level=82, record=True, manual=False, crashed=False, log=None, **log_kw):
    rec = record if record is not True else {
        **dc_way.ended("tott", killed, deaths, log_kw.get("skip", ())), "durationS": duration, "level": level,
        "dungeon": "tott"}
    return tott.Run(record=rec, lines=log if log is not None else lines(**log_kw), manual=manual, crashed=crashed)


def mixed(bad: dict, count: int, **good):
    return [run(**bad) for _ in range(count)] + [run(**good) for _ in range(10 - count)]


def five():
    """Set B. Its last run shows the counts that a good run leaves at 0."""
    return [run(level=80) for _ in range(4)] + [run(level=80, mech=SHOWN)]


def never(*bosses, **mech):
    """A run that never got to these bosses: no line, no bit and no count of theirs."""
    mask = sum(1 << i for i, boss in enumerate(tott.BOSSES) if boss not in bosses)
    return {"skip": bosses, "mech": {"done_mask": mask, **{k: 0 for b in bosses for k in COUNTED.get(b, ())}, **mech}}


def regen(unit, health=1000, half=500, after=500, ms=3000):
    return f"dojo_tott_regen unit={unit} max={health} half={half} after={after} ms={ms}"


REGEN = [regen("sapper"), regen("ozumat")]  # S3's Ozumat kill writes them before its own line
STIMULI = {
    "wipe": ["dojo_tott_stim name=wipe gossip_back_ms=31000 phase2=1 left_over=0"],
    "restart": ["dojo_tott_stim name=restart ulthok_summoned=1 engaged=1 forced=0"],
    "quickkill": [f"dojo_tott_stim name=quickkill boss={b} kill_ms=2000 auras_left=0" for b in tott.BOSSES] + REGEN,
    "sentries": ["dojo_tott_stim name=sentries door4_open=1 corruptions=0"],
    "xp": [f"dojo_tott_stim name=xp member={m} level=81 gained=560000 gained5=560000 needed=1704400 missed=0 "
           "paying_kills=57" for m in range(1, 6)],
    "elevator": ["dojo_tott_stim name=elevator members=5 reached=5 slowest_ms=12000"],
}
READY = "WORLD: World Initialized In 0 Minutes 41 Seconds"
BOOT = tott.Boot(lines=("Using configuration file worldserver.conf", READY), errors=())
IDS = tott.LoadIds(entries=frozenset(range(40580, 40620)), guids=frozenset(range(1643001, 1643301)),
                   spells=frozenset(range(75680, 75800)), scripts=frozenset({"boss_lady_nazjar"}))
COUNTS = {"entries": 40, "guids": 300, "spells": 120}


def gates(set_82=None, set_80=None, stimuli=None, boot=BOOT, ids=IDS, counts=COUNTS):
    return {g.name: g for g in tott.judge(set_82 if set_82 is not None else [run() for _ in range(10)],
                                          set_80 if set_80 is not None else five(),
                                          told("tott", STIMULI if stimuli is None else stimuli), boot, ids, counts)}


def verdict(name, **kw):
    return gates(**kw)[name].verdict


class EveryGateTest(unittest.TestCase):
    def test_good_runs_pass_every_bar_in_order(self):
        got = tott.judge([run() for _ in range(10)], five(), told("tott", STIMULI), BOOT, IDS, COUNTS)
        self.assertEqual([g.name for g in got], list(tott.ORDER))
        self.assertEqual(list(tott.ORDER), [f"G{i}" for i in range(1, 13)] + [f"C{i}" for i in range(1, 8)])
        want = {name: "report" if name in ("C6", "C7") else "pass" for name in tott.ORDER}
        self.assertEqual({g.name: g.verdict for g in got}, want, shared.summary(got))

    def test_the_mobs_fights_change_no_verdict(self):
        """PM, 2026-12-24: `dojo_tott_trash` is for reading a short try. Whole or broken, no bar reads it, in a set
        run, a stimulus or the boot. A broken one in a run that ended early may have told of a later boss, so that run
        is unread for the bars that would leave it out (PM, 2026-12-30)."""
        trash = [f"dojo_tott_trash instance=7 event={event} entry=40936 spawn=5401140 ms=61000"
                 for event in ("join", "died", "left")]
        torn = ["dojo_tott_trash instance=7 event=join entry=x spawn="]
        self._change_no_verdict(trash, torn)
        early = never("ozumat")
        for extra, want in ((trash, "pass"), (trash + torn, "no data")):
            self.assertEqual(verdict("C4", set_82=mixed({**early, "flat": (), "extra": extra}, 1)), want)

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

    def _change_no_verdict(self, told, torn=()):
        """`torn` is left out of the sets' runs that ended early."""
        both = [*told, *torn]
        lost = dict(wipes=("ghursha",), boss_deaths={"ghursha": 5}, skip=("ozumat",))
        for name, runs in (("won", {}), ("lost", lost)):
            for where in ("sets", "stimuli", "boot"):
                with self.subTest(runs=name, where=where):
                    extra = () if where != "sets" else both if name == "won" else told
                    got = gates(set_82=[run(extra=extra, **runs) for _ in range(10)],
                                set_80=[run(level=80, extra=extra, **runs) for _ in range(5)],
                                stimuli={k: v + both for k, v in STIMULI.items()} if where == "stimuli" else None,
                                boot=tott.Boot(lines=(*both, *BOOT.lines), errors=()) if where == "boot" else BOOT)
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
                ("dojo_tott_fight: bad pull", {"G5", "G6", "G7", "G12", "C4"}),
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
        cases = {"nazjar": (0, "both shield phases in Naz'jar kills"),
                 "ghursha": (4, "Erunak let go at 45-50%, then friendly"),
                 "ozumat": (8, "Neptulon alive, three sappers dead, Tidal Surge on everyone")}
        for boss, (part, label) in cases.items():
            with self.subTest(boss=boss):
                runs = [tott._Parsed.of(run(**never(boss)), i) for i in range(1, 11)]
                self.assertEqual(tott._mechanics(runs, 0)[part], (None, f"{label}: no runs to judge"))
        g = gates([run(**never("ozumat")) for _ in range(10)])["G7"]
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

    # Runs that ended before what C2 and C3 read, as the observer writes them. Tidal Surge's amounts are Ozumat's.
    BEFORE_DEFENSE = {"killed": 4, "skip": ("ulthok", "ghursha", "ozumat"), "flat": (),
                      "mech": {"done_mask": 1, "defense_used": 0, "ulthok_summoned": 0,
                               "ulthok_after_defense_ms": 0, "before_ulthok_samples": 0, "sentry4_dead": 0,
                               "door4_opened": 0, "corruptions_read": 0,
                               **{k: 0 for boss in ("ulthok", "ghursha", "ozumat") for k in COUNTED[boss]}}}
    BEFORE_SENTRY_4 = {"killed": 8, "skip": ("ozumat",), "flat": (),
                       "mech": {"done_mask": 7, "sentry4_dead": 0, "door4_opened": 0, "corruptions_read": 0,
                                **{k: 0 for k in COUNTED["ozumat"]}}}
    LATE = (("C2", BEFORE_DEFENSE, "the defense system never used", {"ulthok_after_defense_ms": 60001}),
            ("C3", BEFORE_SENTRY_4, "the fourth sentry never died", {"door4_after_ms": 2001}))

    def test_c1_needs_a_door_1_sample_in_every_run(self):
        """Review r1 of #820, I1: the samples begin with the first invaders, before Naz'jar. So a run that says anything
        did get to door 1, and none is left out, not even one that ended before her."""
        early = {**self.BEFORE_DEFENSE, "mech": {**self.BEFORE_DEFENSE["mech"], "door1_samples": 0}}
        wiped = {**early, "skip": tott.BOSSES, "wipes": ("nazjar",), "mech": {**early["mech"], "done_mask": 0}}
        shut = {**early, "mech": {**early["mech"], "door1_shut": 3}}
        silent = {**early, "extra": ("tott_progress from=0 to=1",), "skip": tott.BOSSES,
                  "mech": {**early["mech"], "done_mask": 0}}
        for name, lost in (("killed", early), ("wiped", wiped), ("shut", shut), ("no encounter, fight or end", silent)):
            with self.subTest(lost=name):
                one = gates(mixed(lost, 1))["C1"]
                self.assertEqual(one.verdict, "no data", one.detail)
                self.assertIn("no reading in run 1 (no door 1 sample)", one.detail)
                broke = mixed(lost, 1)
                broke[-1] = run(mech={"door1_shut": 1})
                self.assertEqual(verdict("C1", set_82=broke), "fail")
        self.assertEqual(verdict("C1", set_82=mixed(self.BEFORE_DEFENSE, 10)), "pass", "every one has its samples")

    def test_c2_and_c3_read_the_runs_that_got_there_and_name_the_others(self):
        """Rule E (owner, 2026-12-24): nine of ten decide, and each has to meet the bar."""
        for name, lost, why, _ in self.LATE:
            with self.subTest(gate=name):
                one = gates(mixed(lost, 1))[name]
                self.assertEqual(one.verdict, "pass", one.detail)
                self.assertIn(f"9 of 10 runs got there (needs 9), not run 1 ({why})", one.detail)
                two = gates(mixed(lost, 2))[name]
                self.assertEqual(two.verdict, "no data", two.detail)
                self.assertIn(f"8 of 10 runs got there (needs 9), not run 1 ({why}), run 2 ({why})", two.detail)
                self.assertEqual(verdict(name, set_82=mixed(lost, 10)), "no data")

    def test_a_breach_of_c2_and_c3_fails_at_any_count_and_is_named_with_the_runs_left_out(self):
        for name, lost, why, bad in self.LATE:
            for others in (lost, {"mech": False}):
                for count in (1, 5):
                    with self.subTest(gate=name, others=others, count=count):
                        runs = mixed(others, count)
                        runs[-1] = run(mech=bad)
                        got = gates(runs)[name]
                        self.assertEqual(got.verdict, "fail")
                        if others is lost:
                            self.assertIn(f"{10 - count} of 10 runs got there (needs 9), not run 1 ({why})", got.detail)

    def test_an_unread_run_of_c1_to_c3_is_not_one_that_never_got_there(self):
        """Its lines are lost, or a later fight of it says that it did get there."""
        fought = {"C1": {"door1_samples": 0},
                  "C2": {"defense_used": 0, "before_ulthok_samples": 0, "ulthok_summoned": 0,
                         "ulthok_after_defense_ms": 0},
                  "C3": {"sentry4_dead": 0, "door4_opened": 0, "corruptions_read": 0}}
        for name, mech in fought.items():
            with self.subTest(gate=name):
                self.assertEqual(verdict(name, set_82=mixed({"mech": False}, 1)), "no data")
                got = gates(mixed({"mech": mech}, 1))[name]
                self.assertEqual(got.verdict, "no data")
                self.assertRegex(got.detail, r"no reading in run 1 .*, though (ulthok was fought|ozumat was fought)"
                                 if name != "C1" else r"no reading in run 1 \(no door 1 sample\)")

    def test_a_wipe_or_a_fight_line_alone_says_that_the_run_got_there(self):
        """The later boss's engage lines are lost, with or without its fight lines, or all of its encounter lines."""
        for name, lost, _, _ in self.LATE:
            boss = "ozumat" if name == "C3" else "ulthok"
            for gone in (("event=engage",), ("event=engage", "dojo_tott_fight"), ("tott_encounter",)):
                with self.subTest(gate=name, gone=gone):
                    log = [x for x in lines(**{k: v for k, v in lost.items() if k != "killed"}, wipes=(boss,))
                           if not (any(g in x for g in gone) and f"boss={boss}" in x)]
                    got = gates([run(log=log, killed=lost["killed"])] + [run() for _ in range(9)])[name]
                    self.assertEqual(got.verdict, "no data", got.detail)
                    self.assertIn(f"though {boss} was fought", got.detail)

    def test_a_run_that_got_past_the_start_of_c2_or_c3_is_not_one_that_never_got_there(self):
        """Whatever lies behind it says so: the event's next steps, any later boss's line, whole or cut, or a count of
        his. Nothing else of the run is lost or damaged."""
        opened = ("door4_opened", "door4_after_ms", "corruptions_read", "corruptions_65s", "corruptions_120s",
                  "corruptions_new")
        summoned = ("before_ulthok_samples", "ulthok_summoned", "ulthok_after_defense_ms", "stalls_before_ulthok",
                    "sentry4_dead", *opened)
        behind = {"C2": (summoned, ("ulthok", "ghursha", "ozumat")), "C3": (opened, ("ozumat",))}
        for name, lost, why, _ in self.LATE:
            steps, bosses = behind[name]
            past = [(step, {**lost, "mech": {**lost["mech"], step: 1}})
                    for step in (*steps, *(k for boss in bosses for k in COUNTED[boss] if k != "agony_interrupts"))]
            past += [(line, {**lost, "extra": (line,)}) for boss in bosses for line in (
                f"dojo_tott_end instance=7 pull=1 boss={boss} result=reset ms=21500 boss_pct=99.50 alive=5",
                f"dojo_tott_end instance=7 pull=1 boss={boss}", f"dojo_tott_fight boss={boss}")]
            for trace, over in past:
                with self.subTest(gate=name, trace=trace):
                    got = gates(mixed(over, 1))[name]
                    self.assertEqual(got.verdict, "no data", got.detail)
                    self.assertIn(f"no reading in run 1 ({why}, though ", got.detail)

    def test_a_later_boss_s_count_that_cannot_be_read_never_says_that_a_run_ended_before_him(self):
        """Four of the mech line's counts are read each on its own, so the rest of it still stands without them."""
        for count, bars in (("fissure_casts", ("C2",)), ("absorb_casts", ("C2",)), ("charmed_at_end", ("C2",)),
                            ("geyser_casts", ())):  # Naz'jar's, before the first step of either bar
            for value in ("1.5", None):
                for name, lost, why, _ in self.LATE:
                    with self.subTest(count=count, value=value, gate=name):
                        got = gates(mixed({**lost, "mech": {**lost["mech"], count: value}}, 1))[name]
                        self.assertEqual(got.verdict, "no data" if name in bars else "pass", got.detail)
                        if name in bars:
                            self.assertIn(f"no reading in run 1 ({why}, though a count of ", got.detail)

    # The event's and the fights' own lines, which name no boss in a field, and the bars that begin at or before them.
    OWN = (("tott_progress from=2 to=3", ("C2",)), ("tott_progress from=3 to=4", ("C2",)),
           ("tott_progress from=4 to=5", ("C2", "C3")),
           ("tott_sentry dead=1", ("C2",)), ("tott_sentry dead=4", ("C2", "C3")),
           ("tott_enslave player=4103 hp=100.00", ("C2",)),
           ("dojo_tott_enslave player=4103 free_min=3 looks=10 on=30 of=30", ("C2",)),
           ("tott_enslave_end player=4103 ms=12000 hp=48.20 why=half", ("C2",)),
           ("tott_agony_interrupted spell=1766", ("C2",)),
           ("dojo_tott_neptulon pull=1 result=wipe min_pct=10", ("C2", "C3")),
           ("dojo_tott_flat spell=76155 amount=2000", ("C2", "C3")),
           ("tott_surge_renewed player=4103", ("C2", "C3")))

    def test_the_event_s_and_the_fights_own_lines_say_how_far_a_run_got(self):
        """Review r1 of #820, I2: the counts are silent and the boss's own lines lost, one line is left of it."""
        for line, bars in self.OWN:
            for name, lost, why, _ in self.LATE:
                with self.subTest(line=line, gate=name):
                    got = gates(mixed({**lost, "extra": (line,)}, 1))[name]
                    if name in bars:
                        self.assertEqual(got.verdict, "no data", got.detail)
                        self.assertIn(f"no reading in run 1 ({why}, though ", got.detail)
                    else:
                        self.assertEqual(got.verdict, "pass", got.detail)
        for early, want in (("tott_progress from=0 to=1", "pass"), ("tott_progress from=1 to=2", "pass"),
                            ("tott_progress from=3", "no data"), ("tott_progress from=1", "no data")):
            for name, lost, _, _ in self.LATE:
                with self.subTest(line=early, gate=name):
                    self.assertEqual(verdict(name, set_82=mixed({**lost, "extra": (early,)}, 1)), want)

    @staticmethod
    def trash(event, entry=40925, spawn=5401160, ms=1500000):
        return f"dojo_tott_trash instance=7 event={event} entry={entry} spawn={spawn} ms={ms}"

    def test_a_fight_behind_ulthok_says_that_the_run_used_the_defense_system(self):
        """Codex on #820: the observer's line of a mob's fight names the bosses and the sentries too."""
        for entry in (40925, 40788, 40825):
            for line in (self.trash("join", entry), f"dojo_tott_trash instance=7 event=join entry={entry}"):
                with self.subTest(line=line):
                    got = gates(mixed({**self.BEFORE_DEFENSE, "extra": (line,)}, 1))["C2"]
                    self.assertEqual(got.verdict, "no data", got.detail)
                    self.assertIn("no reading in run 1 (the defense system never used, though ", got.detail)

    def test_four_sentries_deaths_say_that_the_fourth_died(self):
        """The script counts deaths, and a sentry that came back dies again: four lines are four deaths, of four spawns
        or fewer. Three are never read as four, whatever other mobs died, but one torn beside them may be a fourth."""
        four = range(5401160, 5401164)
        torn = "dojo_tott_trash instance=7 event=died entry=40925"
        for name, extra, want in (
                ("four spawns", [self.trash("died", spawn=n) for n in four], "no data"),
                ("one came back", [self.trash("died", spawn=n, ms=n) for n in (*four[:3], four[0])], "no data"),
                ("one line torn", [*(self.trash("died", spawn=n) for n in four[:3]), torn], "no data"),
                ("three", [self.trash("died", spawn=n) for n in four[:3]], "pass"),
                ("three, and one more fight", [*(self.trash("died", spawn=n) for n in four[:3]),
                                               self.trash("join", spawn=four[3]), self.trash("left", spawn=four[3])],
                 "pass"),
                ("four others", [self.trash("died", 40936, n) for n in four], "pass"),
                ("an entry cut short", [*(self.trash("died", spawn=n) for n in four[:3]), torn[:-1]], "no data")):
            with self.subTest(name):
                got = gates(mixed({**self.BEFORE_SENTRY_4, "extra": extra}, 1))["C3"]
                self.assertEqual(got.verdict, want, got.detail)

    def test_a_crashed_run_has_no_line_and_leaves_these_bars_no_data(self):
        """It is a failed run, not a missing one, only for G2 and G3."""
        got = gates(mixed(CRASHED, 1))
        self.assertEqual({name: got[name].verdict for name in ("G2", "G7", "G12", "C1", "C2", "C3", "C4", "C5")},
                         {"G2": "pass", **dict.fromkeys(("G7", "G12", "C1", "C2", "C3", "C4", "C5"), "no data")})

    def test_a_run_closed_before_the_120_s_reading_has_none_unless_it_already_failed(self):
        """It did reach door 4, so it isn't left out; what it shows by then can still break the bar."""
        closed = {"skip": ("ozumat",), "mech": {"done_mask": 7, "corruptions_read": 0}}
        got = gates(mixed(closed, 1))["C3"]
        self.assertEqual(got.verdict, "no data")
        self.assertIn("no reading in run 1 (closed before the corruptions' 120 s reading)", got.detail)
        for bad in ({"door4_after_ms": 2001}, {"corruptions_65s": 1}, {"corruptions_new": 1}):
            broke = {**closed, "mech": {**closed["mech"], **bad}}
            self.assertEqual(verdict("C3", set_82=mixed(broke, 1)), "fail", bad)
        killed = gates(mixed({"mech": {"corruptions_read": 0}}, 1))["C3"]  # the same with Ozumat killed
        self.assertEqual(killed.verdict, "no data")
        self.assertIn("run 1", killed.detail)

    def test_a_bar_over_every_kill_needs_nine_of_them(self):
        """Rule E: the run left out is a non-clear, which G2 counts. A breach fails at any count."""
        ozumat, ghursha = never("ozumat"), never("ghursha", "ozumat")
        nazjar = {**never(*tott.BOSSES), "wipes": ("nazjar",), "flat": ()}
        cases = (("G7", nazjar, {"mech": {"nazjar_shields": 1}}), ("G7", ghursha, {"mech": {"erunak_friendly": 0}}),
                 ("G7", ozumat, {"mech": {"surge_all": 0}}), ("G12", ozumat, {"mech": {"p3_ms": 90001}}),
                 ("C4", ozumat, {"neptulon": 29}), ("C5", ghursha, {"mech": {"charm_after_ms_max": 2001}}))
        for name, lost, bad in cases:
            with self.subTest(gate=name, lost=lost["skip"]):
                self.assertEqual(verdict(name, set_82=mixed(lost, 1)), "pass")
                two = gates(mixed(lost, 2))[name]
                self.assertEqual(two.verdict, "no data", two.detail)
                self.assertIn("8/10", two.detail)
                broke = mixed(lost, 2)
                broke[-1] = run(**bad)
                self.assertEqual(verdict(name, set_82=broke), "fail")

    def test_an_ozumat_kill_only_the_mask_still_names_leaves_c4_without_data(self):
        """All of his lines are lost: that run did get there."""
        lost = {"skip": ("ozumat",)}
        got = gates(mixed(lost, 1))["C4"]
        self.assertEqual(got.verdict, "no data", got.detail)
        self.assertIn("1 unread", got.detail)
        broke = mixed(lost, 1)
        broke[-1] = run(neptulon=29)
        self.assertEqual(verdict("C4", set_82=broke), "fail")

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

    def test_a_clean_kill_whose_casts_can_t_be_read_is_unread(self):
        """PM, 2026-12-31: eight others don't stand in for it. What fails without it still does."""
        for field, bad in (("geyser_casts", {"geyser_hits": 1}), ("fissure_casts", {"fissure_streak_s_max": 3}),
                           ("absorb_casts", {"absorb_heal_pct": "5.00"})):
            with self.subTest(field=field):
                for blind in (1, 2, 3):
                    got = gates(set_82=mixed({"mech": {field: None}}, blind))["G7"]
                    self.assertEqual(got.verdict, "no data", got.detail)
                    self.assertIn(f"{blind} clean with the casts not read", got.detail)
                for blind in (1, 7):
                    lost = [run(mech={field: None}) for _ in range(blind)] + [run(mech=bad) for _ in range(3)]
                    self.assertEqual(verdict("G7", set_82=lost + [run() for _ in range(7 - blind)]), "fail")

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
        for missing in (9, 2, 1):  # a count of his says that his lines are lost
            self.assertEqual(verdict("C5", set_82=mixed(lost, missing)), "no data", missing)
        early = {"flat": (), **never("ghursha", "ozumat")}
        for missing, want in ((9, "no data"), (2, "no data"), (1, "pass")):  # rule E: nine of the ten
            self.assertEqual(verdict("C5", set_82=mixed(early, missing)), want, missing)
        late = {**lost, "mech": {**lost["mech"], "charm_after_ms_max": 2001}}  # only a fight of his writes that
        self.assertEqual(verdict("C5", set_82=mixed(late, 1, **lost)), "fail")

    def test_c5_needs_a_member_charmed_as_ghursha_ended(self):
        """#686 review r1 (d) and the PM's rule A, 2026-12-24: with nobody charmed at any of his ends, nobody could
        have stayed charmed after."""
        lost = {"flat": (), **never("ghursha", "ozumat")}
        self.assertEqual(verdict("C5", set_82=mixed(lost, 10)), "no data")
        self.assertEqual(verdict("C5", set_82=mixed(lost, 1)), "pass")
        g = gates(mixed({"mech": {"charmed_at_end": 0}}, 10))["C5"]
        self.assertIn("nobody charmed as Ghur'sha ended", g.detail)

    def test_c4_without_an_ozumat_kill_is_no_data(self):
        lost = {"skip": ("ozumat",), "mech": {"done_mask": 7}}
        self.assertEqual(verdict("C4", set_82=mixed(lost, 10)), "no data")

    def test_a_kill_bar_counts_only_runs_that_killed_the_boss(self):
        self.assertEqual(verdict("G7", set_82=mixed(never("ghursha", "ozumat"), 1)), "pass")
        """A count of his without any encounter line: they are lost, and nobody can say whether he died."""
        for count in ({"erunak_friendly": 1}, {"absorb_casts": 2}):
            with self.subTest(count=count):
                got = gates(mixed(never("ghursha", "ozumat", **count), 1))["G7"]
                self.assertEqual(got.verdict, "no data", got.detail)
                self.assertIn("run 1: ghursha's encounter lines are lost", got.detail)

    def test_neptulon_under_30_percent_in_a_kill_fails_c4_and_every_attempt_is_reported(self):
        g = gates(mixed({"neptulon": 29}, 1))["C4"]
        self.assertEqual(g.verdict, "fail")
        g = gates(mixed({"wipes": ("ozumat",)}, 1))["C4"]
        self.assertEqual(g.verdict, "pass")
        self.assertIn("lowest in a wipe 10%", g.detail)
        g = gates(mixed({"neptulon": 30}, 1))["C4"]
        self.assertEqual(g.verdict, "pass")
        self.assertIn("lowest in a kill 30%", g.detail)

    def test_without_its_mask_a_run_may_have_lost_ozumat_s_lines(self):
        """C4 reads no mech line, but its done mask tells lost lines from a fight never reached (rule E). Without one
        the run is unread, unless it did kill him."""
        early = {"killed": 3, "skip": ("ozumat",)}
        self.assertEqual(verdict("C4", set_82=mixed(early | never("ozumat"), 1)), "pass")
        for mech in (False, {"done_mask": "x"}):
            with self.subTest(mech=mech):
                g = gates(mixed(early | {"mech": mech}, 1))["C4"]
                self.assertEqual(g.verdict, "no data", g.detail)
                self.assertIn("1 unread", g.detail)
                self.assertEqual(verdict("C4", set_82=mixed({"mech": mech}, 1)), "pass")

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


def surge(**over):
    """The observer's line for a member alive without Tidal Surge at the last reading: here one raised 350 ms before."""
    fields = {"pull": 2, "lacking": 1, "player": 4103, "spirit": 0, "died_ms": 31000, "raised_ms": 350,
              "renewed_ms": 150, "blow_ms": 420} | over
    return "dojo_tott_surge " + " ".join(f"{k}={v}" for k, v in fields.items())


NEVER_DIED = {"died_ms": "na", "raised_ms": "na", "renewed_ms": "na"}


class SurgeTest(unittest.TestCase):
    """The PM's rule for a kill with surge_all=0 (2026-12-25; what the bar reads then, 2026-12-31): a raised member has
    no Tidal Surge until the script's next renewal, up to 500 ms later. A kill whose lines show that this alone was
    missing is no miss: the bar has no data and a person reads the kill. In every other case it fails as before."""

    def g7(self, *lines, count=1, mech=None, deaths=1, **over):
        """G7 with these lines in Ozumat's kill, whose own end tells of a death and of nobody dead: one was raised."""
        kill = run(mech={"surge_all": 0, **(mech or {})}, extra=lines, boss_deaths={"ozumat": deaths}, **over)
        kill.lines[:] = [re.sub(r"(boss=ozumat event=done .*alive=)\d", r"\g<1>5", line) for line in kill.lines]
        return gates(set_82=[kill] * count + [run() for _ in range(10 - count)])["G7"]

    def excused(self, *lines, **kw):
        gate = self.g7(*lines, **kw)
        self.assertEqual(gate.verdict, "no data", gate.detail)
        self.assertIn("; run 1: Tidal Surge missing only as after a raise or in Spirit of Redemption, for a person to "
                      "read", gate.detail)
        return gate

    def fails(self, *lines, **kw):
        gate = self.g7(*lines, **kw)
        self.assertEqual(gate.verdict, "fail", gate.detail)
        return gate

    def test_a_member_raised_just_before_the_reading_leaves_the_bar_without_data(self):
        gate = self.excused(surge())
        self.assertIn("Tidal Surge on everyone 9/9, 1 unread", gate.detail)
        self.excused(surge(), count=10)

    def test_the_renewal_or_the_blow_comes_within_500_ms_and_750_ms_of_the_raise(self):
        for over in (dict(raised_ms=250, renewed_ms=500, blow_ms="na"),
                     dict(raised_ms=250, renewed_ms="na", blow_ms=500),
                     dict(raised_ms=650, renewed_ms=900, blow_ms=100), dict(raised_ms=650, renewed_ms=100, blow_ms=900),
                     dict(raised_ms=0, renewed_ms=0, blow_ms=0), dict(raised_ms=750, renewed_ms=0, blow_ms="na"),
                     dict(died_ms=350, raised_ms=350)):
            with self.subTest(**over):
                self.excused(surge(**over))
        for over in (dict(raised_ms=251, renewed_ms=500, blow_ms="na"),
                     dict(raised_ms=251, renewed_ms="na", blow_ms=500),
                     dict(raised_ms=0, renewed_ms=501, blow_ms="na"), dict(raised_ms=0, renewed_ms="na", blow_ms=501),
                     dict(raised_ms=0, renewed_ms=501, blow_ms=501), dict(raised_ms=751, renewed_ms=0, blow_ms=0),
                     dict(raised_ms=0, renewed_ms="na", blow_ms="na")):
            with self.subTest(**over):
                self.fails(surge(**over))

    def test_the_member_died_in_the_pull_and_was_raised_before_the_reading(self):
        for over in (NEVER_DIED, dict(died_ms="na"), dict(raised_ms="na"), dict(died_ms=349)):
            with self.subTest(**over):
                self.fails(surge(**over))

    def test_the_death_lies_inside_the_pull_and_its_end_counts_it(self):
        """The surge line alone said so (PM, 2026-12-31)."""
        self.excused(surge(died_ms=KILL_MS["ozumat"]))
        self.fails(surge(died_ms=KILL_MS["ozumat"] + 1))
        self.fails(surge(died_ms=9999999))
        self.fails(surge(), deaths=0)
        self.excused(surge(), deaths=2)
        self.excused(surge(spirit=1, **NEVER_DIED), deaths=0)  # a priest in the spirit is none the core counts yet

    def test_a_late_count_of_the_mech_line_that_cannot_be_read_excuses_nothing(self):
        """Each is read on its own, so it isn't among the run's damaged lines (PM, 2026-12-31)."""
        late = [name for name in tott.APART if name in GOOD_MECH]
        self.assertEqual(len(late), 7)
        for name in late:
            for bad in ("x", None):  # None: not there, as when the line was cut before it
                with self.subTest(name=name, bad=bad):
                    self.fails(surge(), mech={name: bad})

    def test_exactly_one_living_member_lacked_it_and_every_line_is_there(self):
        for lines in ((), (surge(lacking=2),), (surge(lacking=2), surge(lacking=2, player=4104)),
                      (surge(), surge(player=4104)), (surge(lacking=2), surge(lacking=2)),
                      (surge(lacking=2, spirit=1), surge(lacking=2)), (surge(lacking=1), surge(lacking=2, player=4104)),
                      (surge(pull=1),), (surge(), surge(pull=1, player=4104)),
                      (surge(lacking=2, player=4104), surge(pull=1, lacking=2))):
            with self.subTest(lines=lines):
                self.fails(*lines)

    def test_a_line_that_cannot_be_read_excuses_nothing(self):
        for bad in ("dojo_tott_surge pull=x player=", surge(spirit="x"), surge().replace(" blow_ms=420", ""),
                    surge(raised_ms="-1"), surge(lacking=0), surge() + " spirit=0",
                    "tott_surge pull=2 lacking=1 player=4104", "pull=2 lacking=1 player=4104"):
            with self.subTest(line=bad):
                self.fails(bad)
                self.fails(surge(), bad)

    def test_the_kill_s_other_lines_have_to_be_whole(self):
        for bad in ("dojo_tott_flat spell=76155 amount=x", "tott_enslave player=x hp=90.00",
                    "dojo_tott_death pull=x phase=3"):
            with self.subTest(line=bad):
                self.fails(surge(), bad)
        self.fails(surge(), neptulon="x")

    def test_a_priest_in_spirit_of_redemption_is_excused_without_the_other_conditions(self):
        spirit = surge(spirit=1, **NEVER_DIED, blow_ms="na")
        self.excused(spirit)
        self.excused(surge(lacking=2, spirit=1, player=4104, **NEVER_DIED), surge(lacking=2))
        self.excused(surge(lacking=2, spirit=1), surge(lacking=2, spirit=1, player=4104))
        self.fails(surge(lacking=2, spirit=1, player=4104), surge(lacking=2, **NEVER_DIED))
        self.fails(surge(lacking=2), surge(lacking=2, player=4104), deaths=2)
        self.fails(surge(lacking=3, spirit=1, player=4105), surge(lacking=3), surge(lacking=3, player=4104))
        self.fails(surge(lacking=2, spirit=1))

    def test_the_rest_of_an_excused_kill_is_still_judged(self):
        for mech in ({"neptulon_alive": 0}, {"sappers_killed": 2}, {"erunak_friendly": 0}):
            with self.subTest(mech=mech):
                self.fails(surge(), mech=mech)
        runs = mixed({"mech": {"surge_all": 0}, "extra": (surge(),)}, 1)
        runs[5] = run(mech={"surge_all": 0})
        self.assertEqual(verdict("G7", set_82=runs), "fail")

    def test_a_kill_with_the_surge_on_everyone_and_a_line_that_someone_lacked_it_is_unread(self):
        """Both come from the same reading, so they have to agree (gate rule H; PM, 2026-12-31)."""
        for line in (surge(), surge(spirit=1), surge(pull=1), "dojo_tott_surge pull=x player=", "dojo_tott_surge",
                     "xdojo_tott_surge pull=2", "tott_surge pull=2 lacking=1 player=4103", "urge pull=2 lacking=1",
                     "pull=2 lacking=1 player=4103", "lacking=1 player=4103", "2 lacking=x"):  # its front is gone
            with self.subTest(line=line):
                gate = self.g7(line, mech={"surge_all": 1})
                self.assertEqual(gate.verdict, "no data", gate.detail)
                self.assertIn("Tidal Surge on everyone 9/9, 1 unread; run 1: surge_all=1 beside a dojo_tott_surge line",
                              gate.detail)
        for mech in ({"neptulon_alive": 0}, {"sappers_killed": 2}):
            with self.subTest(mech=mech):
                self.fails(surge(), mech={"surge_all": 1, **mech})
        runs = mixed({"extra": (surge(),)}, 1)
        runs[5] = run(mech={"surge_all": 0})
        self.assertEqual(verdict("G7", set_82=runs), "fail")

    def test_only_g7_reads_it(self):
        for mech in ({}, {"surge_all": 0}):
            with_it, without = (gates(mixed({"mech": mech, "extra": extra, "boss_deaths": {"ozumat": 1}}, 1))
                                for extra in ((surge(),), ()))
            with self.subTest(mech=mech):
                self.assertEqual({k for k in with_it if with_it[k] != without[k]}, {"G7"})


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
        """The run's lines stop in the middle of Ghur'sha's fight: no wipe or done line follows the open Enslave. Such a
        run ended on him, so it isn't left out of his bars either (PM, 2026-12-31)."""
        engage = "tott_encounter boss=ghursha event=engage ms=0 alive=5 deaths=0"
        for seen in (True, False):
            with self.subTest(seen=seen):
                closed = {**never("ghursha", "ozumat", enslave_ms_max=19000),
                          "extra": [engage, *window(), *window(end=False, seen=seen)]}
                g = gates(mixed(closed, 1))["G7"]
                self.assertEqual(g.verdict, "no data", g.detail)
                self.assertIn("not counted: run 1 run closed", g.detail)
                self.assertIn("run 1 may not be left out: no line tells the end of ghursha's pull", g.detail)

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
        lost = never("ghursha", "ozumat")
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


class FloorsTest(unittest.TestCase):
    """Gate rule H (2026-12-24): a bar that passes on a 0 shows that the count behind it does count."""
    BUILD = (("geyser_hits", "G7"), ("fissure_streak_s_max", "G7"), ("absorb_heal_pct", "G7"), ("stall_samples", "C2"))

    def zero(self, count):
        """Both sets with this count at 0 in every run, and the others as they are."""
        return {"set_82": [run(mech={count: 0}) for _ in range(10)],
                "set_80": [run(level=80, mech={**SHOWN, count: 0}) for _ in range(5)]}

    def test_a_count_never_above_0_in_the_build_leaves_its_bar_without_data(self):
        for count, name in self.BUILD:
            with self.subTest(count=count):
                bars = gates(**self.zero(count))
                self.assertEqual(bars[name].verdict, "no data", bars[name].detail)
                self.assertIn(f"{count} never above 0 in this build", bars[name].detail)
                self.assertEqual({k for k, bar in bars.items() if bar.verdict not in ("pass", "report")}, {name})

    def test_one_line_of_the_build_above_0_is_enough_wherever_it_stands(self):
        for count, name in self.BUILD:
            one = {count: "0.10" if count == "absorb_heal_pct" else 1}
            for where in ("set_82", "set_80", "stimuli"):
                with self.subTest(count=count, where=where):
                    kw = self.zero(count)
                    if where == "stimuli":
                        kw["stimuli"] = {**STIMULI, "wipe": [*STIMULI["wipe"], mech_line({**SHOWN, **one})]}
                    else:
                        kw[where][-1] = run(level=80 if where == "set_80" else 82, mech={**SHOWN, **one})
                    self.assertEqual(verdict(name, **kw), "pass")

    def test_a_line_that_is_lost_or_cannot_be_read_shows_nothing(self):
        for count, name in self.BUILD:
            for gone in (False, {**SHOWN, count: 1, "done_mask": "x"}, {**SHOWN, count: "x"}):
                with self.subTest(count=count, gone=gone):
                    kw = self.zero(count)
                    kw["set_80"][0] = run(level=80, mech=gone)
                    self.assertEqual(verdict(name, **kw), "no data")
                    if gone:
                        kw["stimuli"] = {**STIMULI, "wipe": [*STIMULI["wipe"], mech_line(gone)]}
                        self.assertEqual(verdict(name, **kw), "no data")

    def test_a_missing_proof_never_hides_a_fail(self):
        for count, name, bad in (("geyser_hits", "G7", {"shock_interrupts": 0}),
                                 ("absorb_heal_pct", "G7", {"fissure_streak_s_max": 3}),
                                 ("fissure_streak_s_max", "G7", {"geyser_hits": 1}),
                                 ("stall_samples", "C2", {"stalls_before_ulthok": 1}),
                                 ("stall_samples", "C2", {"ulthok_after_defense_ms": 60001})):
            with self.subTest(count=count, bad=bad):
                kw = self.zero(count)
                kw["set_82"][:3] = [run(mech={count: 0, **bad}) for _ in range(3)]
                self.assertEqual(verdict(name, **kw), "fail")

    def test_c2_needs_dungeon_clear_read_between_the_defense_and_ulthok(self):
        """The seconds in which its stall reason was read there, in every run that got there. The two recorded kills
        had about 4.1 s between the two, so three or so."""
        for seconds, want in ((3, "pass"), (2, "pass"), (1, "no data"), (0, "no data"), (None, "no data"),
                              ("1.5", "no data")):
            with self.subTest(seconds=seconds):
                got = gates(mixed({"mech": {"before_ulthok_samples": seconds}}, 1))["C2"]
                self.assertEqual(got.verdict, want, got.detail)
                if want == "no data":
                    self.assertIn("no reading in run 1 (dungeon-clear not read for 2 s before Ulthok)", got.detail)
                    broke = {"mech": {"before_ulthok_samples": seconds, "stalls_before_ulthok": 1}}
                    self.assertEqual(verdict("C2", set_82=mixed(broke, 1)), "fail")

    def test_a_run_whose_steps_cannot_all_be_read_is_not_one_that_never_got_there(self):
        lost = {**MechanicsTest.BEFORE_DEFENSE, "mech": {**MechanicsTest.BEFORE_DEFENSE["mech"],
                                                         "before_ulthok_samples": None}}
        got = gates(mixed(lost, 1))["C2"]
        self.assertEqual(got.verdict, "no data", got.detail)
        self.assertIn("though its before_ulthok_samples cannot be read", got.detail)

    def test_a_stall_in_dungeon_clear_s_own_record_has_to_be_in_the_stall_count(self):
        """Its record says where it stood stalled as the run ended (`stallAtEnd`), from the same value."""
        def stalled(where, **mech):
            r = run(level=80 if where == "set_80" else 82, mech=mech)
            r.record["stallAtEnd"] = "no path to the next boss"
            return r
        for where in ("set_82", "set_80"):
            for mech, want in (({"stall_samples": 0}, "no data"), ({"stall_samples": None}, "no data"),
                               ({"stall_samples": 7}, "pass")):
                with self.subTest(where=where, mech=mech):
                    kw = {"set_82": [run() for _ in range(10)], "set_80": five()}
                    kw[where][0] = stalled(where, **mech)
                    got = gates(**kw)["C2"]
                    self.assertEqual(got.verdict, want, got.detail)
                    if want == "no data":
                        self.assertIn("1 run ended in a stall that stall_samples lacks", got.detail)
                        kw["set_82"][0] = run(mech={"stalls_before_ulthok": 1})
                        self.assertEqual(verdict("C2", **kw), "fail")
        for value, want in (("", "pass"), (None, "no data"), ("gone", "no data")):
            with self.subTest(value=value):
                quiet = [run() for _ in range(10)]
                quiet[0].record["stallAtEnd"] = value
                if value == "gone":
                    del quiet[0].record["stallAtEnd"]
                got = gates(quiet)["C2"]
                self.assertEqual(got.verdict, want, got.detail)

    def test_c3_needs_a_corruption_seen_before_door_4_opened(self):
        """Without one the readings after it could not have found any either."""
        for seen, want in ((1, "pass"), (0, "no data"), (None, "no data"), ("x", "no data")):
            with self.subTest(seen=seen):
                got = gates(mixed({"mech": {"corruptions_before_max": seen}}, 1))["C3"]
                self.assertEqual(got.verdict, want, got.detail)
                if want == "no data":
                    self.assertIn("no reading in run 1 (no corruption seen before door 4 opened)", got.detail)
                    for bad in ({"corruptions_65s": 1}, {"door4_after_ms": 2001}, {"door4_opened": 0}):
                        broke = {"mech": {"corruptions_before_max": seen, **bad}}
                        self.assertEqual(verdict("C3", set_82=mixed(broke, 1)), "fail", bad)
        self.assertEqual(verdict("C3", set_82=mixed(MechanicsTest.BEFORE_SENTRY_4, 1)), "pass")

    def test_a_phase_three_of_0_ms_with_dealers_in_it_is_unread(self):
        got = gates(mixed({"mech": {"p3_ms": 0}}, 1))["G12"]
        self.assertEqual(got.verdict, "no data")
        self.assertIn("1 with dealers in a phase 3 of 0 ms", got.detail)
        self.assertEqual(verdict("G12", set_82=mixed({"mech": {"p3_ms": 1}}, 1)), "pass")
        self.assertEqual(verdict("G12", set_82=mixed({"mech": {"p3_ms": 0, "p3_dealers_hit": 2}}, 1)), "fail")

    def test_an_enslave_line_beside_a_longest_enslave_of_0_ms_is_unread(self):
        """Both come from the same aura."""
        clause = "every Enslave over in 20 s"
        for kept in (*window(), *("x hp=9" + x for x in window())):  # any one of its lines, glued to another too
            with self.subTest(kept=kept):
                got = gates(mixed({"enslaves": ([kept],), "mech": {"enslave_ms_max": 0, "enslave_update_ms": 0}},
                                  1))["G7"]
                self.assertEqual(got.verdict, "no data")
                self.assertIn(f"{clause} 10/10, timed in 9 of 10 runs, not timed in run 1", got.detail)
        lost = {"skip": ("ghursha", "ozumat"),
                "mech": {"done_mask": 3, **{k: 0 for boss in ("ghursha", "ozumat") for k in COUNTED[boss]}}}
        got = gates(mixed(lost, 1))["G7"]  # it never fought him, so it has no Enslave at all
        self.assertEqual(got.verdict, "pass", got.detail)
        self.assertIn(f"{clause} 10/10", got.detail)

    def test_a_wipe_line_and_the_fight_line_s_wipe_have_to_agree(self):
        """Per run and boss: G5 counts the script's wipe lines, and the observer writes its own."""
        whole = lines(wipes=("ulthok",))
        self.assertEqual(verdict("G5", set_82=mixed({"wipes": ("ulthok",)}, 2)), "pass")
        for gone in ("event=wipe", "result=wipe"):
            with self.subTest(gone=gone):
                got = gates([run(log=[x for x in whole if gone not in x])] + [run() for _ in range(9)])["G5"]
                self.assertEqual(got.verdict, "no data", got.detail)
                self.assertRegex(got.detail, r"run 1: ulthok .*wipe")
        both = [x for x in whole if "event=wipe" not in x and "result=wipe" not in x]
        got = gates([run(log=both)] + [run() for _ in range(9)])["G5"]
        self.assertEqual(got.verdict, "no data")
        self.assertIn("run 1: ulthok engaged 2 times and ended 1", got.detail)
        cut = [x.replace(" result=wipe ms=40000 tank_loss_pct_s=4.00", "") for x in whole if "event=wipe" not in x]
        self.assertEqual(verdict("G5", set_82=[run(log=cut)] + [run() for _ in range(9)]), "no data")

    def test_wipes_that_do_not_agree_never_hide_a_fail_of_g5(self):
        torn = [x for x in lines(wipes=("ulthok",)) if "result=wipe" not in x]
        self.assertEqual(verdict("G5", set_82=[run(log=torn, deaths=3)] + [run(deaths=3) for _ in range(9)]), "fail")
        self.assertEqual(verdict("G5", set_82=[run(log=torn) for _ in range(3)] + [run() for _ in range(7)]), "fail")

    def test_members_missing_at_a_kill_have_to_be_among_its_deaths(self):
        """The done line's deaths come from the death hook, its living members from a look at the group."""
        for deaths, alive, want in ((0, 5, "pass"), (1, 4, "pass"), (0, 4, "no data"), (1, 3, "no data"),
                                    (2, 5, "pass")):  # raised again in the fight
            with self.subTest(deaths=deaths, alive=alive):
                log = [f"tott_encounter boss=ulthok event=done ms=80000 alive={alive} deaths={deaths}"
                       if "boss=ulthok event=done" in x else x for x in lines()]
                got = gates([run(log=log)] + [run() for _ in range(9)])["G5"]
                self.assertEqual(got.verdict, want, got.detail)
                if want == "no data":
                    self.assertIn(f"run 1: ulthok killed with {alive} of 5 alive and {deaths} deaths", got.detail)

    def test_an_impossible_mask_is_no_mask(self):
        """Review r1 of #820, M8: C4 took 23 for a run that never killed Ozumat."""
        for mask in (16, 23, 6):  # out of range, out of range beside three kills, and one that lacks a done line's boss
            with self.subTest(mask=mask):
                got = gates(mixed({"skip": ("ozumat",), "mech": {"done_mask": mask}}, 1))["C4"]
                self.assertEqual(got.verdict, "no data", got.detail)
                self.assertIn("1 unread", got.detail)

    # The counts whose 0 in every line of the build still leaves a bar's pass, and why.
    SILENT = {"door1_shut": "C1: its samples are counted, a shut door is not shown",
              "stalls_before_ulthok": "C2: a place where it should never happen: stall_samples shows the reading",
              "door4_after_ms": "C3: the door opened at the look that found the fourth sentry dead",
              "corruptions_65s": "C3: corruptions_before_max shows the reading",
              "corruptions_120s": "C3: corruptions_before_max shows the reading",
              "corruptions_new": "C3: corruptions_before_max shows the reading",
              "charm_after_ms_max": "C5: charmed_at_end shows that a charm is seen",
              "enslave_update_ms": "G7: only ever lengthens what the bar allows",
              "ulthok_after_defense_ms": "C2: the summon itself has its flag",
              "ozumat_reach": "C7: a report"}

    def test_every_count_at_0_in_the_whole_build_leaves_no_silent_pass_but_the_listed(self):
        good = {name for name, bar in gates().items() if bar.verdict == "pass"}
        for count in GOOD_MECH:
            with self.subTest(count=count):
                bars = gates(set_82=[run(mech={count: 0}) for _ in range(10)],
                             set_80=[run(level=80, mech={**SHOWN, count: 0}) for _ in range(5)])
                self.assertEqual({name for name in good if bars[name].verdict != "pass"} == set(),
                                 count in self.SILENT)

    def test_every_kind_of_line_lost_in_the_whole_build_leaves_no_silent_pass(self):
        kinds = {re.search(r"(?:^|\s)((?:dojo_)?tott_\w+)", x)[1] for x in run().lines} - {"dojo_tott_flat"}
        self.assertEqual(len(kinds), 8, kinds)
        good = {name for name, bar in gates().items() if bar.verdict == "pass"}
        for kind in kinds:
            with self.subTest(kind=kind):
                left = [x for x in run().lines if not re.search(rf"(?:^|\s){kind}\s", x)]
                bars = gates(set_82=[run(log=left) for _ in range(10)])
                self.assertTrue({name for name in good if bars[name].verdict == "no data"})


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

    def test_g10_leaves_out_a_member_who_missed_a_paid_kill_and_prints_its_share(self):
        """Rule D (owner, 2026-12-24): a kill pays only the living, trash included."""
        def g10(*members):
            members += ((330, 0),) * (5 - len(members))
            return self.five(**{f"m{m}": {"gained": gained, "gained5": gained, "missed": missed}
                                for m, (gained, missed) in enumerate(members, 1)})
        for rows, want in ((((250, 3),), "pass"), (((310, 1),), "pass"), (((299, 0), (310, 1)), "fail"),
                           (((330, 1),) * 5, "no data"), (((250, 1),) * 5, "no data"), (((300, 0),), "pass")):
            with self.subTest(rows=rows):
                self.assertEqual(g10(*rows).verdict, want)
        g = g10((330, 0), (250, 3), (300, 1))
        self.assertIn("3/3 inside 30-36%: 33.000%", g.detail)
        self.assertIn("left out, paid kills missed of 57: 25.000% 3, 30.000% 1", g.detail)
        self.assertNotIn("left out", gates()["G10"].detail)
        self.assertIn("nobody was alive at every paid kill", g10(*((330, 1),) * 5).detail)

    def five(self, *others, **over):
        """S5's lines since 2026-12-24: one for each of members 1-5, `over` naming the fields a member (m1..m5) has
        otherwise, None for no line, then `others`."""
        rows = {m: {"member": m, "level": 81, "gained": 330, "gained5": 330, "needed": 1000, "missed": 0,
                    "paying_kills": 57} for m in range(1, 6)}
        rows = [rows[m] | (over.get(f"m{m}") or {}) for m in rows if over.get(f"m{m}", {}) is not None] + list(others)
        return gates(stimuli={**STIMULI, "xp": ["dojo_tott_stim name=xp " + " ".join(
            f"{k}={v}" for k, v in row.items() if v is not None) for row in rows]})["G10"]

    LOW = {"gained5": 299}

    def test_g10_needs_a_line_for_each_of_the_five_members(self):
        """Coordinator, 2026-12-24 (#790's review): a member whose line is missing is no data, never a pass. A judged
        member out of the window fails whatever is missing."""
        self.assertEqual(self.five().verdict, "pass")
        twice = {"member": 1, "level": 81, "gained": 330, "gained5": 330, "needed": 1000, "missed": 0,
                 "paying_kills": 57}
        for why, over, others, said in (
                ("a line missing", {"m5": None}, (), "xp lines for 4 of 5 members (4 lines)"),
                ("one line", {f"m{m}": None for m in range(2, 6)}, (), "xp lines for 1 of 5 members (1 lines)"),
                ("a member twice for another", {"m5": {"member": 4}}, (), "xp lines for 4 of 5 members (5 lines)"),
                ("a member twice", {}, (twice,), "xp lines for 5 of 5 members (6 lines)"),
                ("another's line", {"m5": {"member": 6}}, (), "xp lines for 4 of 5 members (5 lines)"),
                ("a sixth", {}, (twice | {"member": 6},), "xp lines for 5 of 5 members (6 lines)"),
                ("no number", {"m5": {"member": None}}, (), "xp lines for 4 of 5 members (5 lines)"),
                ("a damaged number", {"m5": {"member": "x"}}, (), "xp lines for 4 of 5 members (5 lines)")):
            with self.subTest(why=why):
                got = self.five(*others, **over)
                self.assertEqual(got.verdict, "no data")
                self.assertIn(said, got.detail)
                low = self.five(*others, **over | {"m1": self.LOW | over.get("m1", {})})
                self.assertEqual(low.verdict, "fail")

    def test_g10_judges_only_members_there_and_alive_at_every_paid_kill(self):
        got = self.five(m2=self.LOW | {"missed": 3})
        self.assertEqual(got.verdict, "pass")
        self.assertIn("4/4 inside 30-36%", got.detail)
        self.assertEqual(self.five(m2={"missed": 3}, m3=self.LOW).verdict, "fail")
        self.assertEqual(self.five(m2=self.LOW | {"missed": "?"}).verdict, "no data", "judged or left out, who knows")
        self.assertEqual(self.five(**{f"m{m}": {"missed": 1} for m in range(1, 6)}).verdict, "no data")

    def test_g10_needs_every_line_s_member(self):
        """Coordinator, 2026-12-24, 19:00: no data, as #792 had it, where this test first read such lines as before. The
        observer always writes the number now. A judged member out of the window still fails."""
        for member in ("", " member=", " member=0", " member=EVIL", " member=-3"):
            with self.subTest(member=member):
                got = self.g10(member=member)
                self.assertEqual(got.verdict, "no data")
                self.assertIn("xp lines for 0 of 5 members (5 lines)", got.detail)
                self.assertEqual(self.g10("gained=330 gained5=299", member=member).verdict, "fail")
                self.assertEqual(self.g10("gained=299 gained5=330", member=member).verdict, "no data", "paid")
        old = "dojo_tott_stim name=xp level=81 gained=330 gained5={} needed=1000 missed=0 paying_kills=57".format
        for share, want in ((330, "no data"), (299, "fail")):
            for count in (1, 4, 5, 6):
                self.assertEqual(verdict("G10", stimuli={**STIMULI, "xp": [old(share)] * count}), want, (share, count))

    def test_g10_reads_a_damaged_share_of_five_as_na(self):
        """It takes a pass away and never hides another member's fail."""
        for torn in ("x", "", "-1", "33O", "330.5", None):
            with self.subTest(torn=torn):
                got = self.five(m2={"gained5": torn})
                self.assertEqual(got.verdict, "no data")
                self.assertIn("no share of five in 1 of 5 lines", got.detail)
                self.assertEqual(self.five(m2={"gained5": torn}, m3=self.LOW).verdict, "fail")

    # What makes a line unreadable, or not the clear's at 81: (a field's good text, its torn one).
    TORN = (("gained=560000", "gained=?"), ("needed=1704400", "needed=0"), ("level=81", "level=82"),
            ("level=81", "level=x"), ("name=xp", "name=wipe"), ("gained=", "gained=1 gained="))

    def test_g10_a_breach_fails_beside_another_line_that_cannot_be_read(self):
        """Review r1 of #820, M5, as in the other judges: another member's share still counts."""
        for good, torn in self.TORN:
            for low, want in ((None, "no data"), (2, "no data"), (3, "fail")):
                with self.subTest(torn=torn, low=low):
                    xp = [line.replace("gained5=560000", "gained5=500000") if m == low else line
                          for m, line in enumerate(STIMULI["xp"], 1)]
                    self.assertIn(good, xp[1])
                    xp[1] = xp[1].replace(good, torn)
                    got = gates(stimuli={**STIMULI, "xp": xp})["G10"]
                    self.assertEqual(got.verdict, want, got.detail)
                    self.assertIn("xp lines for 4 of 5 members (4 lines)", got.detail)

    def test_g10_a_line_too_many_that_cannot_be_read_is_no_data(self):
        """Five good lines don't make up for it: it may be one of theirs, written twice with another number."""
        for good, torn in self.TORN:
            xp = [*STIMULI["xp"], STIMULI["xp"][1].replace(good, torn)]
            self.assertEqual(gates(stimuli={**STIMULI, "xp": xp})["G10"].verdict, "no data", torn)

    def test_g10_reads_a_field_after_a_stray_character(self):
        """Review of #790, R2-1, which the Throne's judge never had: it takes the fields from the line's own parser."""
        line = ("dojo_tott_stim name=xp member={} level=81 gained=330 gained5={} needed=1000 missed=0 "
                "paying_kills=57").format
        for name in ("gained5", "member", "missed", "paying_kills"):
            for low, want in ((None, "pass"), (2, "fail"), (3, "fail")):
                with self.subTest(name=name, low=low):
                    rows = [line(m, 299 if m == low else 330) for m in range(1, 6)]
                    rows[1] = rows[1].replace(f" {name}=", f" #{name}=")
                    self.assertEqual(verdict("G10", stimuli={**STIMULI, "xp": rows}), want)

    def g10(self, *shares, rest="missed=0 paying_kills=57", member=" member={}"):
        """These lines for the first members, and a good one for each of the five left."""
        shares += ("gained=330 gained5=330",) * (5 - len(shares))
        return gates(stimuli={**STIMULI, "xp": [f"dojo_tott_stim name=xp{member.format(i)} level=81 {share} "
                                                f"needed=1000 {rest}" for i, share in enumerate(shares, 1)]})["G10"]

    def test_g10_judges_the_share_of_five_living_members_alone(self):
        """Owner, 2026-12-24, 16:21: the core pays the living more while a member is dead, so what a member was paid is
        printed and never judged."""
        for gained5, want in ((299, "fail"), (300, "pass"), (360, "pass"), (361, "fail")):
            self.assertEqual(self.g10(f"gained=330 gained5={gained5}").verdict, want, gained5)
        for gained in (200, 370):
            got = self.g10(f"gained={gained} gained5=330")
            self.assertEqual(got.verdict, "pass", gained)
            self.assertIn(f"paid {gained / 10:.3f}%", got.detail)
        lifted = self.g10("gained=305 gained5=290")
        self.assertEqual(lifted.verdict, "fail")
        self.assertIn("4/5 inside 30-36%: 29.000%", lifted.detail)
        self.assertEqual(self.g10("gained=330 gained5=330", "gained=330 gained5=299").verdict, "fail", "one member")

    def test_g10_without_the_share_of_five_never_passes(self):
        """A line from before it, one whose rate the observer could not read, or a torn one: no data. A judged fail
        still fails, whatever else is missing."""
        damaged = ("", " gained5=na", " gained5=?", " gained5=EVIL", " gained5=", " gained5=-3")
        for unread in (f"gained={gained}{share}" for gained in (330, 299) for share in damaged):
            got = self.g10(unread)
            self.assertEqual(got.verdict, "no data", unread)
            self.assertIn("no share of five in 1 of 5 lines", got.detail)
            self.assertEqual(self.g10(unread, "gained=330 gained5=330").verdict, "no data", unread)
            self.assertEqual(self.g10(unread, "gained=330 gained5=299").verdict, "fail", unread)
        for rest in ("missed=0", "missed=0 paying_kills=?"):
            self.assertEqual(self.g10("gained=330 gained5=330", rest=rest).verdict, "no data", rest)
            self.assertEqual(self.g10("gained=330 gained5=299", rest=rest).verdict, "fail", rest)
        self.assertEqual(self.g10("gained=330 gained5=299", rest="missed=? paying_kills=57").verdict, "no data")

    def test_an_unreadable_new_reading_never_hides_a_stimulus_that_failed(self):
        stim = "dojo_tott_stim name={}".format
        cases = (("G8", {"wipe": [stim("wipe gossip_back_ms=60001 phase2=1 left_over=?")]}, "fail"),
                 ("G8", {"wipe": [stim("wipe gossip_back_ms=1000 phase2=1 left_over=?")]}, "no data"),
                 ("G8", {"restart": [stim("restart ulthok_summoned=1 engaged=0 forced=?")]}, "fail"),
                 ("G8", {"restart": [stim("restart ulthok_summoned=1 engaged=1 forced=?")]}, "no data"),
                 ("G10", {"xp": [stim("xp level=81 gained=299 needed=1000 missed=?")]}, "no data"),
                 ("G10", {"xp": [stim("xp level=81 gained=330 gained5=299 needed=1000 missed=0")]}, "fail"),
                 ("G10", {"xp": [stim("xp level=81 gained=330 needed=1000 missed=?")]}, "no data"),
                 ("C3", {"sentries": [stim("sentries door4_open=0 corruptions=0")],
                         "sentries-prep": [stim("sentries door4_open=0 corruptions=?")]}, "fail"),
                 ("C3", {"sentries-prep": [stim("sentries door4_open=0 corruptions=?")]}, "no data"))
        for name, lines_, want in cases:
            with self.subTest(gate=name, lines=lines_):
                self.assertEqual(verdict(name, stimuli={**STIMULI, **lines_}), want)

    def test_the_stimulus_gates_alone_are_judge_s(self):
        alone = {g.name: g for g in tott.stimulus_gates(told("tott", STIMULI))}
        g = gates()
        self.assertEqual(sorted(alone), ["C3-S4", "G10", "G11", "G8", "G9"])
        for name in ("G8", "G9", "G10", "G11"):
            self.assertEqual(alone[name], g[name], name)

    def test_xp_lines_come_from_the_runs(self):
        xp = STIMULI["xp"][0]
        got, why = tott.xp_lines([run(extra=[xp])], cap=90)
        self.assertEqual((got, why), ([xp], ""))
        self.assertEqual(tott.xp_lines([run(extra=[xp])], cap=81)[0], [])


if __name__ == "__main__":
    unittest.main()
