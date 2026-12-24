"""`realm diag`: the Blackrock Caverns diagnosis. Its rules and its readings are tested on tries and lines alone, its
session on a fake realm behind the seams `realm sets` uses (test_sets). No server, database or model runs."""

import argparse
import contextlib
import io
import json
import re
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from leeroy_dojo.realm import brc_diag, cli, sets
from leeroy_dojo.realm.brc_diag import Try
from leeroy_dojo.realm.layout import LayoutError

# Verbatim lines. The first five kinds are #772's modules/mod-dojo/tests/fixtures/brc_diag_lines.jsonl at 19cd31b4, the
# mech line its brc_lines.jsonl, and the chain, romogg, beauty, obsidius and karsh lines its tests/TestBrc.cpp.
STAGE = "dojo_brc_stage instance=77 from=brc-karsh"
STATE = ("dojo_brc_state instance=77 pull=2 boss=romogg ms=33000 at=cast boss_pct=83.25 trash=39978:2,39980:1 "
         "m=1001/t/95.00/na/3.46/191.20/1/chain;1002/h/0.00/12.50/20.00/191.30/0/none;"
         "1003/d/50.00/7.00/18.00/190.00/0/trash")
EMPTY_STATE = "dojo_brc_state instance=9 pull=1 boss=karsh ms=0 at=end boss_pct=na trash=none m=none"
END = "dojo_brc_end instance=77 pull=1 boss=obsidius result=kill ms=66123 boss_pct=1.50 alive=5 raz=2"
WIPE = "dojo_brc_end instance=77 pull=1 boss=corla result=wipe ms=9000 boss_pct=41.50 alive=0 raz=1"
LOST = "dojo_brc_end instance=77 pull=3 boss=beauty result=lost ms=2000 boss_pct=77.00 alive=3 raz=1"
UNKNOWN = "dojo_brc_end instance=77 pull=4 boss=karsh result=unknown ms=4000 boss_pct=na alive=na raz=0"
WALKING = "dojo_brc_follow instance=77 ms=4000 yd=12.34 moved=6.50 past=1 alive=1 result=walking"
PASS = "dojo_brc_follow instance=77 ms=5000 yd=9.00 moved=6.50 past=1 alive=1 result=pass"
TELEPORTED = "dojo_brc_follow instance=77 ms=5000 yd=60.00 moved=16.00 past=0 alive=1 result=teleported"
LATE = "dojo_brc_follow instance=77 ms=60001 yd=30.00 moved=0.00 past=0 alive=1 result=late"
DIED = "dojo_brc_follow instance=77 ms=8000 yd=30.00 moved=0.00 past=0 alive=0 result=died"
MECH = ("dojo_brc_mech instance=7 chain_up=1 chain_first=1 skull_casts=6 skull_hits=0 zealots_evolved=2 "
        "mind_controlled=0 karsh_armour=1 karsh_stacks_max=14 obsidius_69=1 obsidius_34=1 dark_command_interrupts=3 "
        "raz_area2=1 raz_stall_near=0 wardens_dead_at_engage=7 beam_left=4 beam_return_s_max=12 "
        "zealot_unbeamed_s_max=9 flicker_max_10s=2 beam_on_player=0 tank_released=1 post_turns=3 beam_left_other=1 "
        "beam_return_other_s_max=22 beam_plans=5 karsh_plans=2")
CHAIN = ("dojo_brc_chain instance=77 pull=1 chain=1 up_ms=30000 end_ms=38000 killed=0 end=channel anchor=aura "
         "dps_alive=3 dps_hit=1 tank_hit=1 heal_hit=0 dmg_d=1800 dmg_t=400 dmg_h=0 end_cause=interrupted "
         "first_d_ms=1000 first_t_ms=2500 first_h_ms=-1 on_chain=4 melee_far=1 no_los=0 heal_breaks=1 "
         "ranged_on_chain=2 burst_on_chain=2 pet_dmg=0 channel_end_ms=-1 cut_by=none")
ROMOGG = ("dojo_brc_romogg instance=77 pull=2 result=wipe ms=41057 clock=cfh helpers=3 helpers_fighting=1 chains=2 "
          "chains_killed=1 skull_begun=2 skull_landed=1 skull_hits=5 chain_bots=3 run_bots=1 stuck_bots=2")
BEAUTY = ("dojo_brc_beauty instance=77 pull=1 splash_hits=2 roar_fears=2 roar_fears_t=1 charge_t=0 charge_h=1 "
          "charge_d=2 breath_tank_raw=5100")
OBSIDIUS = ("dojo_brc_obsidius instance=77 pull=1 twitchy_t=1 twitchy_h=0 twitchy_d=4 veil_max_t=4 veil_max_h=0 "
            "veil_max_d=2 shadow_melee=4 shadows_engage=h,- shadows_t1=d,- shadows_t2=none")
KARSH = "dojo_brc_karsh instance=77 pull=1 heatwave_hits=3 heatwave_nontank=2 reheat_stacks=3,5 cleave_nontank=0"
# From a recorded set run's Server.log (round 2).
DEATH = ("dojo_brc_death instance=1 pull=1 boss=romogg at_ms=38356 player=103 role=t killer=39980 blow=melee "
         "blow_dmg=526 overkill=287 taken5=39982/melee=6220,39980/melee=5543,39978/melee=2877,39980/dot:76497=1796,other=4703 "
         "heal5=8640 alive=4")
# dungeon-clear's own words for how a run ended, from round 2's records.
NO_PATH = ("stalled for over 120s: Can't path to Karsh Steelbender: path didn't make forward progress. I'll try to "
           "clear intervening mobs; if that doesn't help, 'dc skip' to move on.")
DEAD_END = ("stalled for over 120s: Can't reach Karsh Steelbender: the route dead-ends short of it (likely on a ledge "
            "or across a gap the navmesh doesn't span). Use 'dc skip' to move to the next boss.")
REBUILT = "[DC:Tank] path rebuilt -> Karsh Steelbender (async): segs=16 firstSegPts=9 complete=true"
OPENED = "[DC] steep pass map=645 polys=7 opened"

PARTS = {part.name: part for part in brc_diag.PARTS}
FIVE = {"romogg": "brc", "corla": "brc-corla", "karsh": "brc-karsh", "beauty": "brc-beauty",
        "obsidius": "brc-obsidius"}
OWN = {"romogg": ROMOGG, "beauty": BEAUTY, "obsidius": OBSIDIUS, "karsh": KARSH}
AT = (470.0, 830.0, 126.5, 466.0)  # invented: the real spot is chosen on the mesh


def made(line, **fields):
    """A verbatim line with other values in its own fields."""
    for name, value in fields.items():
        line, n = re.subn(rf"(?<=\s){name}=\S*", lambda _: f"{name}={value}", line, count=1)
        assert n == 1, name
    return line


def party(yd=20.0, hp=100.0, size=5, **other):
    """A state line's members; `other` maps m1..m5 to their own fields after the role."""
    return ";".join(f"100{i}/{'thddd'[i - 1]}/" + other.get(f"m{i}", f"{hp:.2f}/50.00/{yd:.2f}") + "/113.00/0/boss"
                    for i in range(1, size + 1))


def pull_lines(boss, i, result="kill", ms=90000, number=1, **end):
    """A pull's lines, in the order the observer writes them."""
    lines = [made(STATE, instance=i, pull=number, boss=boss, ms=0, at="engage", m=party()),
             made(DEATH, instance=i, pull=number, boss=boss, at_ms=45000)]
    if boss == "romogg":
        lines.append(made(CHAIN, instance=i, pull=number))
    if boss in OWN:
        lines.append(made(OWN[boss], instance=i, pull=number))
    raz = 2 if boss == "obsidius" else 1
    return lines + [made(END, instance=i, pull=number, boss=boss, result=result, ms=ms,
                         **{"raz": raz, "alive": 0 if result == "wipe" else 4, **end})]


def record(plan="tp-1", instance=77, seed=1, **fields):
    return {**dict(runId=f"tr-{plan}", planId=plan, instanceId=instance, level=82, gearIlvl=245, compSeed=seed,
                   bossesKilled=0, bossesTotal=1, durationS=300, deaths=[], comp=[], result="wipe",
                   failReason="party wiped on him",
                   statusTimeline=[dict(t=1, state="moving"), dict(t=9, state="resting", detail="Waiting.")]),
            **fields}


def entry(part="karsh", rec=None, seed=1, **fields):
    return {**dict(part=part, seed=seed, session="s1", plan="tp-1", run="tr-tp-1", record=rec, manual=False, gone=False,
                   errors_from=0), **fields}


KILLED = record(bossesKilled=1, result="success", failReason="")


def read(boss="karsh", lines=None, rec=KILLED, errors=(), stage=None, **fields):
    """read_try on one run in instance 77: a kill unless told otherwise, its stage line first at a later start."""
    part = PARTS[boss]
    if stage is None:
        stage = [made(STAGE, **{"from": part.key})] if boss != "romogg" else []
    server = [*stage, *(pull_lines(boss, 77) if lines is None else lines), made(MECH, instance=77)]
    dc = ["2026-12-24 12:00:00 TESTRUN tr-tp-1 running: instance 77 with 1 bosses/objectives"]
    return brc_diag.read_try(part, entry(boss, rec, **fields), server, dc, errors)


def tries(text):
    """Tries by letter: K a kill, L a lost pull, k and l one to look at, P no path, S a stall, N never fought, H a
    harness fault, C a crash, T a party that died on its way."""
    kinds = dict(K=dict(pull="kill"), L=dict(pull="lost"), k=dict(pull="kill", look=["x"]),
                 l=dict(pull="lost", look=["x"]), P=dict(fault1="no path"), S=dict(fault1="stall"),
                 N=dict(fault1="boss never fought"), H=dict(pull="kill", harness=["x"]),
                 C=dict(pull="lost", fault5="the server went down"), T=dict())
    return [Try(seed=i, **{k: list(v) if isinstance(v, list) else v for k, v in kinds[c].items()})
            for i, c in enumerate(text, 1)]


class RulesTest(unittest.TestCase):
    """The design's sections 0, 4 and 5, over tries alone."""

    def test_a_real_pull_is_a_fight_with_no_fault_and_no_harness_fault(self):
        for text, want in (("KLK", (2, 1)), ("KHCPSNT", (1, 0)), ("kl", (0, 0)), ("", (0, 0))):
            with self.subTest(text=text):
                self.assertEqual(brc_diag.counts(tries(text)), want)

    def test_the_first_five_seeds_run_whatever_the_first_ones_did(self):
        for text, want in (("", 1), ("K", 2), ("KKK", 4), ("LLLL", 5), ("KKKK", 5)):
            with self.subTest(text=text):
                self.assertEqual(brc_diag.next_seed(tries(text)), want)

    def test_extra_seeds_go_on_until_three_kills_or_three_lost_pulls(self):
        for text, want in (("KKKLL", None), ("LLLKK", None), ("KKLLT", 6), ("KKLLTK", None), ("KKLLTL", None),
                           ("KTTTT", 6), ("KTTTTTTTT", 10), ("KTTTTTTTTT", None), ("KKLLC", 6), ("KKLLk", 6)):
            with self.subTest(text=text):
                self.assertEqual(brc_diag.next_seed(tries(text)), want)

    def test_seeds_that_run_out_first_leave_the_boss_undecided(self):
        self.assertIn("undecided", str(brc_diag.stopped(tries("KTTTTTTTTT"))))
        self.assertIsNone(brc_diag.sets_wait(tries("KTTTTTTTTT")))
        self.assertEqual(brc_diag.stopped(tries("KKKLL")), "3 kills")
        self.assertEqual(brc_diag.stopped(tries("KLLLK")), "3 lost pulls")
        self.assertIsNone(brc_diag.stopped(tries("KKK")))

    def test_the_first_two_tries_in_the_same_fault_1_stop_the_boss(self):
        for text, stops in (("PP", True), ("SS", True), ("NN", True), ("PS", False), ("P", False), ("KPP", False),
                            ("CC", False), ("TT", False), ("PPK", True)):
            with self.subTest(text=text):
                self.assertEqual(brc_diag.early_stop(tries(text)) is not None, stops)
        self.assertIn("no path", str(brc_diag.early_stop(tries("PP"))))
        self.assertIsNone(brc_diag.next_seed(tries("PP")))

    def test_a_harness_fault_is_never_the_dungeon_s_fault_1(self):
        both = tries("PP")
        both[1].harness.append("no stage line")
        self.assertIsNone(brc_diag.early_stop(both))

    def test_two_harness_faults_in_a_row_stop_the_boss_wherever_they_come(self):
        for text, seeds in (("HH", "1 and 2"), ("KLHH", "3 and 4"), ("KLTTTHH", "6 and 7"), ("HKH", None),
                            ("H", None)):
            with self.subTest(text=text):
                why = brc_diag.early_stop(tries(text))
                self.assertIn(seeds, why or "") if seeds else self.assertIsNone(why)

    def test_the_sets_wait_at_two_or_fewer_kills_in_the_first_five_real_pulls(self):
        for text, want in (("KKLLL", True), ("KKKLL", False), ("LLLLL", True), ("KKKKK", False),
                           ("LLL", True), ("KKK", False),  # five pulls could not change it any more
                           ("KKLL", None), ("KL", None), ("", None),
                           ("LLKKTLKKK", True),  # the fifth real pull is seed 6: what comes after does not count
                           ("HLLKKPK", False)):
            with self.subTest(text=text):
                self.assertIs(brc_diag.sets_wait(tries(text)), want)

    def test_a_try_to_look_at_counts_neither_way_until_a_person_rules(self):
        self.assertIsNone(brc_diag.sets_wait(tries("KKLLl")))
        self.assertIsNone(brc_diag.sets_wait(tries("KKLLk")))
        self.assertIs(brc_diag.sets_wait(tries("KKKll")), False)  # no ruling changes it
        self.assertIs(brc_diag.sets_wait(tries("LLLkk")), True)
        self.assertIs(brc_diag.sets_wait(tries("kkLLL")), True)
        self.assertIsNone(brc_diag.sets_wait(tries("KkkLL")))
        self.assertEqual(brc_diag.next_seed(tries("KKLLl")), 6)


class ReadTest(unittest.TestCase):
    """One run's record and lines, read into a try."""

    def test_a_kill_shows_the_table_s_readings(self):
        t = read("karsh")
        self.assertEqual((t.pull, t.fault1, t.fault5, t.harness, t.look), ("kill", None, None, [], []))
        self.assertTrue(t.real)
        shown = {k: t.shown.get(k) for k in ("result", "ms", "boss_pct", "alive", "raz", "avoidable", "counted")}
        self.assertEqual(shown, dict(result="kill", ms=90000, boss_pct=1.5, alive=4, raz=1,
                                     avoidable=dict(cleave_nontank=0), counted=dict(reheat_stacks="3,5")))
        self.assertEqual(t.shown.get("first_death"),
                         dict(ms=45000, role="t", killer="39980", blow="melee", alive=4))

    def test_each_boss_shows_its_own_avoidable_hits(self):
        for boss, want in (("beauty", dict(splash_hits=2)), ("corla", {}), ("romogg", {}),
                           ("obsidius", dict(twitchy_h=0, twitchy_d=4, veil_max_h=0, veil_max_d=2))):
            with self.subTest(boss=boss):
                self.assertEqual(read(boss).shown.get("avoidable"), want)
        self.assertEqual(read("beauty").shown.get("counted"), dict(roar_fears=2, charge_t=0, charge_h=1, charge_d=2))

    def test_a_normal_wipe_is_a_lost_pull_and_never_a_fault(self):
        for boss in FIVE:
            with self.subTest(boss=boss):
                t = read(boss, pull_lines(boss, 77, "wipe"), record())
                self.assertEqual((t.pull, t.fault1, t.fault5, t.harness, t.look), ("lost", None, None, [], []))
                self.assertEqual(brc_diag.verdict(t), "lost pull")

    def test_na_is_no_reading_and_never_0(self):
        lines = [made(CHAIN, heal_breaks="na"), made(ROMOGG, pull=1, chain_bots="na", run_bots="na", stuck_bots="na"),
                 made(UNKNOWN, pull=1, boss="romogg")]
        t = read("romogg", lines, record())
        self.assertEqual((t.shown.get("boss_pct", 0), t.shown.get("alive", 0)), (None, None))
        self.assertEqual({k: t.shown.get("counted", {}).get(k, 0) for k in ("chain_bots", "run_bots", "stuck_bots")},
                         dict(chain_bots=None, run_bots=None, stuck_bots=None))
        self.assertEqual([c["heal_breaks"] for c in t.shown.get("chains", [])], [None])

    def test_a_missing_line_or_field_is_no_reading(self):
        t = read("karsh", [line for line in pull_lines("karsh", 77) if "dojo_brc_karsh" not in line])
        self.assertEqual(t.shown.get("avoidable"), dict(cleave_nontank=None))
        t = read("karsh", [line.replace(" cleave_nontank=0", "") for line in pull_lines("karsh", 77)])
        self.assertEqual(t.shown.get("avoidable"), dict(cleave_nontank=None))

    def test_a_channel_cut_by_none_is_never_said_to_have_run_out(self):
        for logged, want in (("none", "not known: it ran out, or no hook could tell"), ("stun:853", "stun:853"),
                             ("lockout", "lockout"), ("na", None)):
            with self.subTest(logged=logged):
                lines = [made(CHAIN, cut_by=logged), *pull_lines("romogg", 77)[3:]]
                self.assertEqual([c["cut_by"] for c in read("romogg", lines).shown.get("chains", [])], [want])

    def test_only_lines_with_the_run_s_instance_are_read(self):
        others = [line for i in (7, 770) for line in pull_lines("karsh", i, "wipe")]
        t = read("karsh", [*others, "dojo_brc_fight boss=karsh pull=1 result=wipe ms=1 tank_loss_pct_s=0.00",
                           *pull_lines("karsh", 77), *others])
        self.assertEqual((t.pull, t.shown.get("later_pulls")), ("kill", 0))

    def test_the_boss_s_first_pull_is_the_try_and_later_ones_are_only_counted(self):
        t = read("karsh", pull_lines("karsh", 77, "wipe") + pull_lines("karsh", 77, "kill", number=2))
        self.assertEqual((t.pull, t.shown.get("later_pulls")), ("lost", 1))
        t = read("karsh", pull_lines("corla", 77, "wipe") + pull_lines("karsh", 77, number=2))
        self.assertEqual((t.pull, t.shown.get("pull")), ("kill", 2))

    def test_a_pull_that_ended_with_members_alive_is_to_look_at_and_never_decided(self):
        lines = pull_lines("karsh", 77, "reset", alive=1)
        lines.insert(1, made(STATE, pull=1, boss="karsh", ms=90000, at="end", m=party(hp=0, m1="35.00/na/62.40")))
        t = read("karsh", lines, record())
        self.assertEqual((t.pull, t.fault1, t.fault5, t.harness), ("lost", None, None, []))
        self.assertIn("1 alive, at 62 yd", " ".join(t.look))
        self.assertEqual(brc_diag.verdict(t), "to look at")
        for line in (LOST, UNKNOWN):
            with self.subTest(line=line):
                t = read("karsh", [made(line, pull=1, boss="karsh")], record())
                self.assertEqual((t.real, t.open, len(t.look)), (False, True, 1))

    def test_a_dead_boss_the_record_does_not_count_is_to_look_at(self):
        self.assertIn("counts no boss", " ".join(read("karsh", rec=record(bossesKilled=0)).look))
        self.assertTrue(read("romogg", rec=record(bossesKilled=0, result="aborted")).real)  # the runner stopped it

    def test_a_mechanic_that_never_came_in_a_long_enough_pull_is_to_look_at(self):
        def karsh(ms, stacks):
            lines = [made(line, reheat_stacks=stacks) if "dojo_brc_karsh" in line else line
                     for line in pull_lines("karsh", 77, "wipe", ms=ms)]
            return read("karsh", lines, record()).look
        self.assertIn("heated", " ".join(karsh(61000, "none")))
        self.assertEqual(karsh(59000, "none"), [])  # its moment had not come
        self.assertEqual(karsh(61000, "4"), [])
        self.assertEqual(karsh(61000, "na"), [])  # no reading is no evidence
        chainless = [made(ROMOGG, pull=1, chains=0, skull_begun=0), made(WIPE, boss="romogg", ms=60000)]
        self.assertEqual(len(read("romogg", chainless, record()).look), 2)

    def test_obsidius_transformations_are_read_from_a_kill_alone(self):
        for result, looks in (("kill", 1), ("wipe", 0)):
            with self.subTest(result=result):
                t = brc_diag.read_try(PARTS["obsidius"], entry("obsidius", record(bossesKilled=1)),
                                      [made(STAGE, **{"from": "brc-obsidius"}), *pull_lines("obsidius", 77, result),
                                       made(MECH, instance=77, obsidius_34=0)], [], [])
                self.assertEqual((t.pull, len(t.look)), ("kill" if looks else "lost", looks), t)

    def test_a_later_start_without_its_stage_line_is_a_harness_fault(self):
        for stage in ([], [made(STAGE, **{"from": "brc-corla"})], [STAGE, STAGE], [made(STAGE, instance=7)]):
            with self.subTest(stage=stage):
                t = read("karsh", stage=stage)
                self.assertEqual((len(t.harness), t.real, brc_diag.verdict(t)), (1, False, "harness fault"))
        self.assertEqual(read("karsh").harness, [])

    def test_a_stage_line_in_a_run_from_the_entrance_is_reported(self):
        t = read("romogg", stage=[STAGE])
        self.assertEqual((t.entrance_stage, t.real, brc_diag.verdict(t)), (True, False, "harness fault"))
        self.assertFalse(read("romogg").entrance_stage)
        self.assertFalse(read("karsh").entrance_stage)

    def test_an_obsidius_pull_that_began_without_raz_is_a_harness_fault(self):
        for raz, ok in ((2, True), (1, False), (0, False)):
            with self.subTest(raz=raz):
                t = read("obsidius", pull_lines("obsidius", 77, raz=raz))
                self.assertEqual((t.harness == [], t.real), (ok, ok))
        self.assertTrue(read("karsh", pull_lines("karsh", 77, raz=0)).real)

    def test_fault_1_is_named_from_the_record(self):
        for result, reason, want in (("stalled_timeout", NO_PATH, "no path"), ("stalled_timeout", DEAD_END, "no path"),
                                     ("stalled_timeout", "stalled for over 120s: (no reason)", "stall"),
                                     ("no_progress", "no boss/objective progress for 600s", "boss never fought"),
                                     ("overall_timeout", "exceeded the overall time limit (1800s)",
                                      "boss never fought")):
            with self.subTest(reason=reason):
                t = read("karsh", [], record(result=result, failReason=reason))
                self.assertEqual((t.pull, t.fault1, t.harness), (None, want, []))
                self.assertEqual(t.shown.get("dc"), dict(result=result, reason=reason, last_status="resting: Waiting."))

    def test_a_party_that_died_on_its_way_is_no_pull_and_no_fault(self):
        for result, reason in (("wipe", "party wiped to trash: Mad Prisoner"),
                               ("disabled", "run disabled: Tank died and no one left alive can resurrect")):
            with self.subTest(result=result):
                t = read("karsh", [], record(result=result, failReason=reason))
                self.assertEqual((t.pull, t.fault1, t.fault5, t.harness, t.look), (None, None, None, [], []))
                self.assertIn("died on its way", brc_diag.verdict(t))

    def test_a_server_that_went_down_is_fault_5_and_never_a_harness_fault(self):
        for lines, rec in ((pull_lines("karsh", 77)[:2], None), ([], None)):
            with self.subTest(lines=len(lines)):
                part = PARTS["karsh"]
                server = [STAGE, *lines] if lines else []
                dc = ["TESTRUN tr-tp-1 running: instance 77 with 1 bosses/objectives"]
                t = brc_diag.read_try(part, entry("karsh", rec, gone=True), server, dc, [])
                self.assertEqual((t.fault5, t.fault1, t.harness), ("the server went down", None, []))

    def test_a_script_s_error_is_fault_5_and_any_other_error_is_to_look_at(self):
        script = (69, "Script: `spell_karsh_quicksilver_armor` Spell: `75854` AuraScript::GetTarget called in a hook")
        t = read("karsh", errors=[script])
        self.assertIn("Errors.log line 69", t.fault5 or "")
        self.assertFalse(t.real)
        t = read("karsh", errors=[(70, "[DC] steep pass map=645: the navmesh changed, nothing was opened")])
        self.assertEqual((t.fault5, len(t.look)), (None, 1))
        self.assertTrue(read("karsh", errors=[(71, "Server shutdown in 1 second(s)."), (72, "")]).real)
        self.assertEqual(len(read("karsh", errors=None).look), 1)  # the log was not kept: nothing is ruled out

    def test_runs_the_harness_lost_are_harness_faults(self):
        kill = pull_lines("karsh", 77)
        for name, t in (("no record", read("karsh", kill, None)),
                        ("setup", read("karsh", [], record(result="setup_failed", instanceId=0), setup_failed=True)),
                        ("other instance", read("karsh", kill, record(instance=78))),
                        ("another run's", read("karsh", kill, mismatch="compSeed 9")),
                        ("the runner's limit", read("karsh", [], record(result="aborted"), manual=True)),
                        ("aborted", read("karsh", [], record(result="aborted", failReason="leader tank vanished"))),
                        ("no lines", read("karsh", [], record(instance=77), stage=[])),
                        ("no end", read("karsh", kill[:-1])),
                        ("an older build's lines", read("karsh", kill[1:-1], record())),
                        ("unreadable", read("karsh", [made(END, boss="karsh", ms="soon")]))):
            with self.subTest(name=name):
                self.assertEqual((len(t.harness), t.fault1, t.real), (1, None, False), t.harness)

    def test_a_pull_that_ended_before_the_runner_s_limit_still_counts(self):
        self.assertTrue(read("karsh", rec=record(result="aborted", bossesKilled=1), manual=True).real)


class NearTest(unittest.TestCase):
    """Karsh's third reading: every living member within 100 yd of him at some moment in the first 30 s."""

    @staticmethod
    def near(*readings):
        return brc_diag.near_early([dict(ms=ms, members=brc_diag.members(m)) for ms, m in readings])

    def test_the_members_of_a_state_line_are_read(self):
        got = brc_diag.members(STATE.split(" m=")[1])
        self.assertEqual([(m["guid"], m["role"], m["hp"], m["mana"], m["yd"]) for m in got],
                         [("1001", "t", 95.0, None, 3.46), ("1002", "h", 0.0, 12.5, 20.0),
                          ("1003", "d", 50.0, 7.0, 18.0)])
        self.assertEqual(brc_diag.members(EMPTY_STATE.split(" m=")[1]), [])

    def test_all_near_at_some_moment(self):
        self.assertIs(self.near((0, party(m5="100.00/50.00/140.00")), (5000, party())), True)
        self.assertIs(self.near((0, party(yd=100.0))), True)

    def test_one_never_near(self):
        self.assertIs(self.near((0, party(m5="100.00/50.00/140.00")), (30000, party(m5="90.00/50.00/100.01"))), False)
        self.assertIs(self.near((0, party(m5="100.00/50.00/140.00")), (35000, party())), False)  # too late

    def test_a_dead_member_shows_0_health_and_is_not_asked(self):
        self.assertIs(self.near((0, party(m5="0.00/50.00/140.00"))), True)

    def test_what_was_not_read_is_no_data(self):
        self.assertIsNone(self.near())
        self.assertIsNone(self.near((0, party(m5="100.00/50.00/invalid"))))
        self.assertIsNone(self.near((0, party(size=4))))

    def test_karsh_s_tries_show_it_and_no_other_boss_s(self):
        self.assertIs(read("karsh").shown.get("near_30s"), True)
        self.assertNotIn("near_30s", read("beauty").shown)


class FollowTest(unittest.TestCase):
    """The design's section 6: three checks, read from the one run."""

    def follow(self, *walk, dc=None, server=(), errors=(), stage=(STAGE,), **fields):
        if dc is None:
            dc = [f"2026-12-24 12:00:05 {OPENED}", "2026-12-24 12:30:00 TESTPLAN tp-1 launched tr-tp-1 brc-karsh (1/1)",
                  "2026-12-24 12:30:09 TESTRUN tr-tp-1 running: instance 77 with 1 bosses/objectives",
                  f"2026-12-24 12:30:10 {REBUILT}", "2026-12-24 12:40:00 TESTRUN END tr-tp-1 result=aborted"]
        found = brc_diag.read_follow(entry("follow", record(result="aborted"), **{"follow": "done", **fields}),
                                     [*stage, *walk, *server], dc, errors, "2026-12-24 12:00:00")
        return found["verdict"], {name: check["ok"] for name, check in found["checks"].items()}

    def test_it_passes_when_the_follower_walked_the_path_was_whole_and_the_landing_was_opened(self):
        self.assertEqual(self.follow(WALKING, PASS), ("passed", dict(walked=True, path=True, opened=True)))

    def test_a_teleport_a_late_or_a_dead_follower_does_not_pass(self):
        for line in (TELEPORTED, LATE, DIED):
            with self.subTest(line=line):
                self.assertEqual(self.follow(WALKING, line), ("not passed", dict(walked=False, path=True, opened=True)))

    def test_a_pass_whose_own_numbers_disagree_is_no_data(self):
        for line in (made(PASS, yd="10.01"), made(PASS, past=0), made(PASS, moved="15.01"), made(PASS, ms=60001),
                     made(PASS, yd="invalid")):
            with self.subTest(line=line):
                self.assertEqual(self.follow(WALKING, line), ("no data", dict(walked=None, path=True, opened=True)))
        self.assertEqual(self.follow(WALKING, made(PASS, ms=6500, moved="30.00"))[0], "passed")  # over 2.5 s

    def test_no_result_is_no_data(self):
        self.assertEqual(self.follow(WALKING)[0], "no data")
        self.assertEqual(self.follow(follow="failed tank_not_past")[0], "no data")
        self.assertEqual(self.follow(made(WALKING, instance=7), made(PASS, instance=7))[0], "no data")

    def test_only_the_run_s_first_path_to_karsh_counts(self):
        before = f"2026-12-24 12:00:06 {REBUILT}"
        launched = "2026-12-24 12:30:00 TESTPLAN tp-1 launched tr-tp-1 brc-karsh (1/1)"
        whole, cut = f"2026-12-24 12:30:20 {REBUILT}", f"2026-12-24 12:30:10 {REBUILT.replace('true', 'false')}"
        opened, other = f"2026-12-24 12:00:05 {OPENED}", f"2026-12-24 12:30:05 {REBUILT.replace('Karsh', 'Kash')}"
        running = "2026-12-24 12:30:09 TESTRUN tr-tp-1 running: instance 77 with 1 bosses/objectives"
        end = "2026-12-24 12:40:00 TESTRUN END tr-tp-1 result=aborted"
        for lines, want in (([cut, whole], ("not passed", False)), ([whole, cut], ("passed", True)),
                            ([other], ("no data", None)), ([end, whole], ("no data", None))):
            with self.subTest(lines=lines):
                verdict, checks = self.follow(PASS, dc=[opened, before, launched, running, *lines])
                self.assertEqual((verdict, checks["path"]), want)

    def test_the_opened_line_is_read_from_the_log_since_the_world_s_start(self):
        rest = ["2026-12-24 12:30:00 TESTPLAN tp-1 launched tr-tp-1 brc-karsh (1/1)", f"2026-12-24 12:30:10 {REBUILT}"]
        for stamp, want in (("2026-12-24 12:00:00", True), ("2026-12-24 11:59:59", None)):  # another world's
            with self.subTest(stamp=stamp):
                self.assertIs(self.follow(PASS, dc=[f"{stamp} {OPENED}", *rest])[1]["opened"], want)
        refused = "[DC] steep pass map=645 expected=7 found=6 too_steep=1: the navmesh changed, nothing was opened"
        self.assertEqual(self.follow(PASS, dc=rest, server=[refused])[1]["opened"], False)

    def test_a_harness_fault_or_a_crash_is_no_data(self):
        self.assertEqual(self.follow(PASS, stage=())[0], "no data")
        self.assertEqual(self.follow(PASS, gone=True)[0], "no data")


class Clock:
    """Older than the files the tests write, so each world's logs read as written since it began."""

    def __init__(self):
        self.now, self.on_sleep = 1_700_000_000.0, lambda: None

    def time(self):
        return self.now

    monotonic = time

    def sleep(self, seconds):
        self.now += seconds
        self.on_sleep()

    def localtime(self, at):
        return time.localtime(at)

    def strftime(self, form, at=None):
        return time.strftime(form, at or time.localtime(self.now))


class FakeRealm:
    """dungeon-clear and the dojo's observer over RA. `plays[(token, seed)]` says what a plan does, a kill by default:
    a pull's result, or stall, trash (dead on the way), crash, setup, hang, nostage, stage (an entrance run that shows
    one), noraz, script (an error in Errors.log). `refuse[(token, seed)]` plans end with no launch."""

    def __init__(self, test):
        self.test, self.plays, self.refuse = test, {}, {}
        self.sent, self.plans, self.instance, self.worlds = [], {}, 0, 0
        self.follow, self.follow_reply = "idle", "started"
        self.follow_waits = False  # the tank never comes past the landing

    def boot(self):
        self.worlds += 1
        self.instance, self.follow = 0, "idle"
        for plan in self.plans.values():
            plan["over"] = True

    def dc(self, text):
        self.test.log("DungeonClear.log", self.test.clock.strftime("%Y-%m-%d %H:%M:%S ") + text)

    def command(self, text):
        self.sent.append(text)
        if text.startswith(".dc test plan start "):
            token = text.split()[4]
            fields = dict(word.split("=") for word in text.split()[5:])
            seed, plan = int(fields["seed"]), f"tp-{len(self.plans) + 1}"
            self.plans[plan] = p = dict(token=token, seed=seed, polls=0, over=False, instance=None,
                                        play=self.plays.get((token, seed), "kill"))
            if self.refuse.get((token, seed), 0):
                self.refuse[(token, seed)] -= 1
                p["over"] = True
                self.dc(f"TESTPLAN END {plan} result=aborted runs=0/1 ok=0 fail=0 duration=0s")
            else:
                self.launch(plan, p)
            return f"Test plan started: {plan} {token} total=1 concurrent=1 gear=ilvl245 seedBase={seed}"
        if text.startswith(".dc test plan stop "):
            plan = text.split()[-1]
            if not self.plans[plan]["over"]:
                self.end(plan, result="aborted", failReason="aborted")
            return f"stopping {plan}"
        if text.startswith("dojo brcfollow start "):
            self.follow = "waiting" if self.follow_reply == "started" else "idle"
            return f"dojo brcfollow: {self.follow_reply}"
        if text == "dojo brcfollow status":
            return f"dojo brcfollow: state={self.follow} failure=none"
        return "There is no such command"

    def launch(self, plan, p):
        self.dc(f"TESTPLAN {plan} launched tr-{plan} {p['token']} (1/1)")
        if p["play"] == "setup":
            return self.end(plan, result="setup_failed", failReason="login timed out", instanceId=0)
        self.instance += 1
        p["instance"] = i = self.instance
        if i == 1:
            self.dc(OPENED)
        self.dc(f"TESTRUN tr-{plan} running: instance {i} with 1 bosses/objectives")
        if (p["token"] != "brc" and p["play"] != "nostage") or p["play"] == "stage":
            self.test.log("Server.log", made(STAGE, instance=i, **{"from": "brc-karsh" if p["token"] == "brc"
                                                                   else p["token"]}))
        if p["token"] == "brc-karsh":
            self.dc(REBUILT)

    def tick(self):
        for plan, p in self.plans.items():
            if p["over"] or p["play"] == "hang":
                continue
            p["polls"] += 1
            i, play = p["instance"], p["play"]
            if self.follow == "waiting" and not self.follow_waits:  # the follower check runs in this plan
                self.test.log("Server.log", made(WALKING, instance=i), made(PASS, instance=i))
                self.follow = "done"
                continue
            if p["polls"] < 2 or self.follow == "done":
                continue
            if play == "crash":
                p["over"], self.test.running = True, False
                continue
            if play == "stall":
                self.end(plan, result="stalled_timeout", failReason=NO_PATH)
            elif play == "trash":
                self.end(plan, result="wipe", failReason="party wiped to trash: Mad Prisoner")
            elif p["polls"] == 2:
                boss = next(boss for boss, token in FIVE.items() if token == p["token"])
                if play == "script":
                    self.test.log("Errors.log", "Script: `boss_x` Spell: `1` AuraScript::GetTarget called in a hook")
                result = play if play in ("kill", "wipe", "reset") else "kill"
                self.test.log("Server.log", *pull_lines(boss, i, result, **({"raz": 1} if play == "noraz" else {})))
                p["killed"] = result == "kill"
                if p["token"] != "brc":  # a run from the entrance goes on to the next boss until it is stopped
                    self.end(plan, result="success" if p["killed"] else "wipe")

    def end(self, plan, **fields):
        p = self.plans[plan]
        p["over"] = True
        if p["instance"]:
            self.test.log("Server.log", made(MECH, instance=p["instance"]))
        with (self.test.runtime / "dc_testruns.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(record(plan, **{"instance": p["instance"], "seed": p["seed"], "failReason": "",
                                               "bossesKilled": int(p.get("killed", False)), **fields})) + "\n")
        self.dc(f"TESTRUN END tr-{plan} result={fields['result']}")
        self.dc(f"TESTPLAN END {plan} result=completed runs=1/1 ok=1 fail=0 duration=60s")
        if self.follow == "done":
            self.follow = "over"


class Killed(BaseException):
    """A hard kill of the runner: nothing after it is the runner's own doing."""


class SessionTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = root = Path(temp.name)
        for name in ("build", "data/sql", "data/runs", "logs", "runtime", "configs/modules"):
            (root / name).mkdir(parents=True)
        self.runtime, self.logs = root / "runtime", root / "logs"
        (root / "configs/modules/mod_leeroy.conf").write_text("Leeroy.Enable = 0\n", encoding="utf-8")
        (root / "configs/modules/playerbots.conf").write_text("Playerbots.Enabled = 1\n", encoding="utf-8")
        (root / "configs/worldserver.conf").write_text("MaxPlayerLevel = 90\n", encoding="utf-8")
        for slug in sets.BRC.slugs:
            (root / "data/sql" / f"{slug}.sql").write_text(
                "INSERT INTO `creature` (`guid`, `id1`) VALUES (1, 39665);\n", encoding="utf-8")
        self.layout = SimpleNamespace(rules_overlay="dungeon-gate", configs=root / "configs", data=root / "data",
                                      logs=self.logs, runtime=self.runtime, roots=dict(build=str(root / "build")),
                                      server=SimpleNamespace(root_cnf="x"), schemas={})
        self.running, self.starts, self.source = False, 0, dict(source="abc")
        self.owner = []  # the live realm's answers, in order: None (offline) once they run out
        self.pool = {c: 3 for c in sets.CLASSES}
        self.clock, self.realm = Clock(), FakeRealm(self)
        self.clock.on_sleep = self.realm.tick
        for target, name, stub in (
                (sets.world, "running", lambda _: self.running), (sets.world, "preflight", lambda _: {"ok": True}),
                (sets.world, "start", self.start), (sets.world, "stop", self.stop), (sets.world, "ra", self.ra),
                (sets.mysql, "verify_identity", lambda *_: None), (sets.mysql, "Client", lambda *_: None),
                (sets.raids, "provenance", lambda _: self.source),
                (sets.offline, "retain_runtime_logs", self.keep_logs),
                (sets.presence, "owner_offline", lambda *_, **__: self.owner.pop(0) if self.owner else None),
                (sets.provision, "ensure_accounts", lambda *_, **__: {}), (sets, "pool_counts", lambda _: self.pool),
                (sets, "missing_rows", lambda *_: {})):
            patch.object(target, name, side_effect=stub).start()
        patch.object(sets, "time", self.clock).start()
        patch.object(brc_diag, "time", self.clock).start()
        self.addCleanup(patch.stopall)

    def log(self, name, *lines):
        with (self.logs / name).open("a", encoding="utf-8") as f:
            f.writelines(line + "\n" for line in lines)

    def start(self, layout, log=print):
        self.running, self.starts = True, self.starts + 1
        self.realm.boot()
        for name in ("Server.log", "Errors.log"):  # DungeonClear.log is appended across worlds
            (self.logs / name).write_text("", encoding="utf-8")
        self.log("Server.log", "WORLD: World Initialized In 0 Minutes 41 Seconds")
        self.log("Errors.log", "Script named 'boss_corborus' is not assigned in the database.")

    def stop(self, layout, log=print):
        if self.running:
            self.log("Errors.log", "Server shutdown in 1 second(s).")
        self.running = False

    def keep_logs(self, layout, out, started_at):
        for name in ("Server.log", "DungeonClear.log"):
            (Path(out) / name).write_bytes((self.logs / name).read_bytes())
        return {"Server.log": "sha", "DungeonClear.log": "sha"}

    @contextlib.contextmanager
    def ra(self, layout):
        if not self.running:
            raise ConnectionRefusedError(10061, "No connection could be made")
        yield self.realm

    def diag(self, **kw):
        kw.setdefault("follow", None if "resume" in kw or "only" in kw else AT)
        report = brc_diag.run(self.layout, log=lambda _: None, **kw)
        self.assertIn("out", report)
        return report

    def ran(self):
        """Each plan started, as (token, seed)."""
        return [(text.split()[4], int(text.rsplit("seed=", 1)[1])) for text in self.realm.sent
                if text.startswith(".dc test plan start ")]

    @staticmethod
    def boss(report, name):
        return next((boss for boss in report.get("bosses", []) if boss["boss"] == name),
                    dict(kills=None, tries=[], stopped=None, sets_wait=None, harness_faults=None, faults=None))

    def verdicts(self, report, name):
        return [t["verdict"] for t in self.boss(report, name)["tries"]]

    # The order, the commands, and where a run ends

    def test_the_session_runs_its_parts_in_order_each_seed_as_its_own_plan(self):
        report = self.diag()
        five = range(1, 6)
        self.assertEqual(self.ran(), [("brc", s) for s in five] + [("brc-karsh", 1)]
                         + [(f"brc-{b}", s) for b in ("corla", "karsh", "beauty", "obsidius") for s in five])
        self.assertEqual(self.realm.sent[0], ".dc test plan start brc total=1 concurrent=1 level=82 ilvl=245 seed=1")
        self.assertEqual((self.starts, report["finished"], report["left"], report["sets_wait"]), (1, True, [], "no"))
        self.assertEqual(self.boss(report, "karsh")["kills"], 5)  # the follower's run is outside the tries
        self.assertEqual(report["follower"]["verdict"], "passed")

    def test_only_rom_ogg_s_runs_and_the_follower_s_are_ended_by_the_runner(self):
        self.diag()
        stops = [text.split()[-1] for text in self.realm.sent if text.startswith(".dc test plan stop ")]
        self.assertEqual(stops, [f"tp-{n}" for n in range(1, 7)])
        self.assertEqual([self.realm.plans[plan]["token"] for plan in stops], ["brc"] * 5 + ["brc-karsh"])

    def test_rom_ogg_s_run_ends_at_his_first_end_line_and_no_other_boss_s(self):
        lines = pull_lines("corla", 1)
        self.realm.plays[("brc", 1)] = "hang"
        polls = []

        def poll():
            self.realm.tick()
            polls.append(1)
            if len(polls) == 2:
                self.log("Server.log", *lines, *pull_lines("romogg", 9))  # another boss, and another instance
            if len(polls) == 4:
                self.assertFalse([t for t in self.realm.sent if " stop " in t])
                self.log("Server.log", *pull_lines("romogg", 1, "wipe"))
        self.clock.on_sleep = poll
        report = self.diag(only=("romogg",))
        self.assertEqual(self.verdicts(report, "romogg")[:1], ["lost pull"])

    def test_the_follower_check_is_started_once_and_asked_until_it_is_over(self):
        self.diag(only=("follow",), follow=AT)
        self.assertEqual([text for text in self.realm.sent if "brcfollow" in text],
                         ["dojo brcfollow start 470.00 830.00 126.50 466.00", "dojo brcfollow status"])
        self.assertEqual(self.ran(), [("brc-karsh", 1)])

    def test_a_follower_check_that_does_not_start_is_no_data(self):
        self.realm.follow_reply = "busy"
        report = self.diag(only=("follow",), follow=AT)
        self.assertEqual((report["follower"] or {}).get("verdict"), "no data")
        self.assertIn("busy", json.dumps(report["follower"]))

    def test_a_follower_check_still_waiting_ends_its_world_before_the_next_try(self):
        self.realm.follow_waits = True  # the dojo would set the next party's follower down
        for play in ("trash", "setup"):
            with self.subTest(play=play):
                self.starts, self.realm.plays = 0, {("brc-karsh", 1): play}
                report = self.diag(only=("follow", "corla"), follow=AT)
                self.assertEqual((self.starts, report["sessions"], (report["follower"] or {}).get("verdict")),
                                 (2 if play == "trash" else 1, 2 if play == "trash" else 1, "no data"))
                self.assertEqual(self.boss(report, "corla")["kills"], 5)

    def test_the_follower_check_needs_its_coordinates_before_anything_starts(self):
        for kw in (dict(follow=None), dict(follow=None, only=("follow",)), dict(follow=(1.0, 2.0, 3.0)),
                   dict(follow=(1.0, 2.0, 3.0, float("nan")))):
            with self.subTest(kw=kw), self.assertRaisesRegex(LayoutError, "--follow"):
                brc_diag.run(self.layout, log=lambda _: None, **kw)
        self.assertEqual((self.starts, list((self.root / "data/runs").iterdir())), (0, []))
        self.assertEqual(self.verdicts(self.diag(only=("karsh",)), "karsh"), ["kill"] * 5)

    # Extra seeds, early stops and what is never run again

    def test_extra_seeds_and_an_early_stop_run_as_the_rules_say(self):
        self.realm.plays = {("brc-corla", 1): "stall", ("brc-corla", 2): "stall",
                            **{("brc-karsh", s): "wipe" for s in (1, 2, 6)}, ("brc-karsh", 3): "trash"}
        report = self.diag(only=("corla", "karsh"))
        self.assertEqual(self.ran(), [("brc-corla", 1), ("brc-corla", 2)] + [("brc-karsh", s) for s in range(1, 7)])
        corla, karsh = self.boss(report, "corla"), self.boss(report, "karsh")
        self.assertIn("same fault 1", corla["stopped"])
        self.assertEqual((karsh["kills"], karsh["lost_pulls"], karsh["stopped"], karsh["sets_wait"]),
                         (2, 3, "3 lost pulls", "yes"))
        self.assertEqual((report["sets_wait"], len(report["faults_first"])), ("yes", 2))

    def test_two_harness_faults_in_a_row_go_on_with_the_next_boss(self):
        self.realm.plays = {("brc-obsidius", 1): "noraz", ("brc-obsidius", 2): "noraz", ("brc-beauty", 3): "nostage",
                            ("brc-beauty", 5): "nostage"}
        report = self.diag(only=("beauty", "obsidius"))
        self.assertEqual(self.ran(), [("brc-beauty", s) for s in range(1, 6)] + [("brc-obsidius", s) for s in (1, 2)])
        self.assertEqual(self.boss(report, "beauty")["harness_faults"], [3, 5])
        self.assertIn("two harness faults", self.boss(report, "obsidius")["stopped"])

    def test_only_a_plan_that_never_launched_runs_again(self):
        self.realm.refuse = {("brc-karsh", 2): 1}
        self.realm.plays = {("brc-karsh", 4): "setup"}
        report = self.diag(only=("karsh",))
        self.assertEqual([s for _, s in self.ran()], [1, 2, 2, 3, 4, 5])
        self.assertEqual(self.verdicts(report, "karsh"), ["kill", "kill", "kill", "harness fault", "kill"])
        self.assertEqual(report["never_launched"], 1)

    def test_two_plans_in_a_row_that_never_launch_stop_the_session(self):
        self.realm.refuse = {("brc-karsh", 1): 2}
        report = self.diag(only=("karsh",))
        self.assertIn("never launched", report.get("error", ""))
        self.assertEqual((report["finished"], len(self.ran())), (False, 2))
        self.assertEqual(self.verdicts(self.diag(resume=Path(report["out"]), only=("karsh",)), "karsh"), ["kill"] * 5)

    def test_a_crash_is_fault_5_and_the_next_seed_runs_in_a_new_world(self):
        self.realm.plays = {("brc-karsh", 2): "crash"}
        report = self.diag(only=("karsh",))
        self.assertEqual([s for _, s in self.ran()], [1, 2, 3, 4, 5])
        self.assertEqual(self.starts, 2)
        self.assertEqual(self.verdicts(report, "karsh")[1:3], ["fault 5: the server went down", "kill"])
        self.assertEqual(report["faults_first"], ["Karsh seed 2: fault 5: the server went down"])

    def test_a_script_s_error_is_the_try_s_it_came_in(self):
        self.realm.plays = {("brc-karsh", 3): "script"}
        report = self.diag(only=("karsh",))
        self.assertEqual([v.startswith("fault 5") for v in self.verdicts(report, "karsh")],
                         [False, False, True, False, False])

    def test_a_run_past_the_runner_s_limit_is_stopped_as_a_harness_fault(self):
        self.realm.plays = {("brc-karsh", 1): "hang"}
        self.assertEqual(self.verdicts(self.diag(only=("karsh",)), "karsh")[0:1], ["harness fault"])

    def test_a_stage_line_in_a_run_from_the_entrance_stops_the_session_for_good(self):
        self.realm.plays = {("brc", 2): "stage"}
        report = self.diag()
        self.assertEqual(self.ran(), [("brc", 1), ("brc", 2)])
        self.assertIn("seed 2 began at the entrance", report.get("error", ""))
        again = self.diag(resume=Path(report["out"]))
        self.assertIn("seed 2 began at the entrance", again.get("error", ""))
        self.assertEqual((self.starts, len(self.ran())), (1, 2))

    # One part alone, and a session that goes on

    def test_one_part_alone_leaves_the_rest_for_a_resume(self):
        report = self.diag(only=("beauty",))
        self.assertEqual(self.ran(), [("brc-beauty", s) for s in range(1, 6)])
        self.assertEqual((report["finished"], report["left"]),
                         (False, ["romogg", "follow", "corla", "karsh", "obsidius"]))
        self.realm.sent.clear()
        again = self.diag(resume=Path(report["out"]), follow=AT)
        self.assertEqual((again["out"], again["finished"], len(self.ran())), (report["out"], True, 21))
        self.assertNotIn("brc-beauty", [token for token, _ in self.ran()])

    def test_the_owner_coming_online_pauses_the_session_and_a_resume_runs_what_is_left(self):
        self.owner = [None, None, "the owner is online"]
        report = self.diag()
        self.assertEqual((report["paused"], self.ran(), self.running), ("the owner is online", [("brc", 1), ("brc", 2)],
                                                                        False))
        again = self.diag(resume=Path(report["out"]))  # it kept the follower's coordinates
        self.assertEqual((again["finished"], len(self.ran())), (True, 26))
        self.assertEqual(len(set(self.ran())), 25)  # brc-karsh seed 1 twice: the follower's run and the try

    def test_an_owner_online_from_the_start_boots_nothing(self):
        self.owner = ["the owner is online"]
        report = self.diag()
        self.assertEqual((report["paused"], self.starts, self.ran()), ("the owner is online", 0, []))

    def killed(self, when, **kw):
        """Run until `when()` holds after a poll, then die as a hard kill does: state.json as it stood, no log kept."""
        snap = {}

        def poll():
            self.realm.tick()
            if when():
                [out] = (self.root / "data/runs").iterdir()
                snap.update(out=out, state=(out / "state.json").read_bytes())
                raise Killed()
        self.clock.on_sleep = poll
        with self.assertRaises(Killed):
            brc_diag.run(self.layout, log=lambda _: None, **kw)
        self.clock.on_sleep = self.realm.tick
        (snap["out"] / "state.json").write_bytes(snap["state"])
        for kept in snap["out"].rglob("*"):
            if kept.is_file() and kept.name != "state.json" and not kept.name.startswith("boot-"):
                kept.unlink()
        return snap["out"]

    def test_a_run_the_runner_died_in_never_runs_again(self):
        out = self.killed(lambda: self.realm.plans.get("tp-2", {}).get("polls") == 1, only=("karsh",))
        report = self.diag(resume=out, only=("karsh",))
        self.assertEqual([s for _, s in self.ran()], [1, 2, 3, 4, 5])
        self.assertEqual(self.verdicts(report, "karsh"), ["kill", "harness fault", "kill", "kill", "kill"])

    def test_a_run_whose_record_came_before_the_runner_died_is_read(self):
        out = self.killed(lambda: self.realm.plans.get("tp-2", {}).get("over"), only=("karsh",))
        self.assertEqual(self.verdicts(self.diag(resume=out, only=("karsh",)), "karsh"), ["kill"] * 5)
        self.assertEqual([s for _, s in self.ran()], [1, 2, 3, 4, 5])

    def test_a_resume_refuses_another_build_another_cap_and_another_kind_of_run(self):
        report = self.diag(only=("karsh",))
        out = Path(report["out"])
        self.source = dict(source="other")
        with self.assertRaisesRegex(LayoutError, "another build"):
            brc_diag.run(self.layout, resume=out, follow=AT, log=lambda _: None)
        self.source = dict(source="abc")
        (self.root / "configs/worldserver.conf").write_text("MaxPlayerLevel = 80\n", encoding="utf-8")
        with self.assertRaisesRegex(LayoutError, "cap"):
            brc_diag.run(self.layout, resume=out, follow=AT, log=lambda _: None)
        other = self.root / "data/runs/x-brc-sets-1"
        other.mkdir()
        (other / "state.json").write_text(json.dumps(dict(kind="dojo-brc-sets", source=self.source)), encoding="utf-8")
        with self.assertRaisesRegex(LayoutError, "no diagnosis"):
            brc_diag.run(self.layout, resume=other, follow=AT, log=lambda _: None)

    # What it refuses

    def test_any_number_but_one_at_once_is_refused_with_the_reason(self):
        for n in (0, 2, 4):
            with self.subTest(n=n), self.assertRaisesRegex(LayoutError, "N = 1.*name no instance"):
                brc_diag.run(self.layout, follow=AT, at_once=n, log=lambda _: None)
        self.assertEqual((self.starts, list((self.root / "data/runs").iterdir())), (0, []))

    def test_a_pool_that_cannot_fill_a_party_is_refused_before_any_plan(self):
        self.pool = {**self.pool, 11: 1}
        report = self.diag()
        self.assertIn("class 11: 1", report.get("error", ""))
        self.assertEqual((self.ran(), self.running), ([], False))

    def test_the_sets_own_checks_come_first(self):
        self.running = True
        with self.assertRaisesRegex(Exception, "stopped dedicated dojo realm"):
            brc_diag.run(self.layout, follow=AT, log=lambda _: None)
        self.running, self.layout.rules_overlay = False, "stock"
        with self.assertRaisesRegex(LayoutError, "overlay"):
            brc_diag.run(self.layout, follow=AT, log=lambda _: None)

    # The report, and who may never read it

    def test_both_forms_say_on_their_first_line_that_no_gate_may_read_them(self):
        out = Path(self.diag(only=("karsh",))["out"])
        for name in ("diag-report.json", "diag-report.txt"):
            with self.subTest(name=name):
                self.assertTrue((out / name).is_file())
                first = (out / name).read_text(encoding="utf-8").splitlines()[0]
                self.assertRegex(first, "diagnosis.*no gate may read it")
        self.assertEqual(json.loads((out / "diag-report.json").read_text(encoding="utf-8"))["kind"], "dojo-brc-diag")

    def test_the_text_shows_each_try_and_no_data_for_no_reading(self):
        self.realm.plays = {("brc-karsh", 1): "reset", ("brc-karsh", 2): "stall"}
        report = self.diag(only=("karsh",))
        text = brc_diag.text(report)
        self.assertRegex(text, r"Karsh \(brc-karsh\): kills 3, lost pulls 0, faults 1, harness faults 0, to look at 1; "
                               r"stopped by: 3 kills; the sets wait: no")
        self.assertRegex(text, r"(?m)^  3 +\| kill +\| 90\.0 s \| 1\.5% +\| 45\.0 s t by 39980 \(melee\) +\| "
                               r"cleave_nontank 0, reheat_stacks 3,5 \| yes +\| kill$")
        self.assertRegex(text, r"seed 1, to look at: he left the fight with 4 alive")
        self.assertRegex(text, r"seed 2, dungeon-clear: result stalled_timeout, reason stalled for over 120s: Can't")
        self.realm.plays = {}
        with patch.dict(OWN, karsh=made(KARSH, cleave_nontank="na")):
            text = brc_diag.text(self.diag(only=("karsh",)))
        self.assertIn("cleave_nontank no data", text)

    def test_no_judge_and_no_set_ever_picks_the_diagnosis_up(self):
        out = Path(self.diag()["out"])
        report = json.loads((out / "diag-report.json").read_text(encoding="utf-8")) if out.is_dir() else {}
        self.assertEqual(len(report.get("bosses", [])), 5)
        self.assertFalse({"gates", "ok", "stimuli"} & set(report))
        self.assertFalse((out / "report.json").exists())
        self.assertIsNone(sets.stim_report(self.layout, sets.BRC, self.source))
        self.assertEqual(sets.attempts(self.layout, sets.BRC, self.root / "data/runs/none", self.source), [])
        for table in sets.TABLES.values():
            with self.subTest(table=table.key), self.assertRaisesRegex(LayoutError, "no .* sets"):
                sets.rejudge(self.layout, table, out)
        with self.assertRaisesRegex(LayoutError, "another dungeon's"):
            sets.run(self.layout, sets.BRC, resume=out, log=lambda _: None)


class CliTest(unittest.TestCase):
    @staticmethod
    def parse(*argv):
        parser = argparse.ArgumentParser()
        cli.add_parser(parser.add_subparsers(dest="command"))
        return parser.parse_args(["realm", "--layout", "L", "diag", *argv])

    def call(self, *argv, **report):
        report = dict(diagnosis=brc_diag.NOTICE, out="o", finished=True, left=[], sets_wait="no", faults_first=[],
                      follower=None, bosses=[], paused=None) | report
        with patch.object(cli, "load", return_value="layout"), \
                patch.object(brc_diag, "run", return_value=report) as run, \
                contextlib.redirect_stdout(io.StringIO()) as printed:
            code = cli.run(self.parse(*argv))
        return run, code, printed.getvalue()

    def test_it_runs_the_whole_session_or_the_parts_named(self):
        run, code, printed = self.call("--follow", "470", "-830.5", "126.5", "466")
        run.assert_called_once_with("layout", only=None, resume=None, follow=[470.0, -830.5, 126.5, 466.0], at_once=1)
        self.assertEqual((code, printed.splitlines()[:1]), (0, [brc_diag.NOTICE]))
        run, _, _ = self.call("--only", "karsh", "--resume", "D", "--at-once", "3")
        run.assert_called_once_with("layout", only=("karsh",), resume=Path("D"), follow=None, at_once=3)

    def test_a_session_with_something_left_or_an_error_returns_1(self):
        self.assertEqual(self.call(finished=False, left=["karsh"])[1], 1)
        self.assertEqual(self.call("--only", "karsh", finished=False, left=["corla"])[1], 0)
        self.assertEqual(self.call("--only", "karsh", finished=False, left=["corla"], error="x")[1], 1)

    def test_an_unknown_part_is_refused_by_the_parser(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            self.parse("--only", "raz")


if __name__ == "__main__":
    unittest.main()
