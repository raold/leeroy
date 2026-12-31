"""The Stonecore gate's judge (realm/stonecore.py): the registered bars (stonecore-plan.md "Dojo gate: REGISTERED",
with the PM's fills of 2026-12-23) read as task9-prereg.md pins them: R1-R12, the line contract, the reading table and
the PM's rulings of 2026-12-23. No data is never a pass (R1), and a known fail beats no data."""

import json
import re
import unittest
from pathlib import Path

import dc_way
from leeroy_dojo.realm import gates, stonecore

ROOT = Path(__file__).resolve().parents[2]
SC_SOURCES = ROOT / "modules" / "mod-leeroy" / "src" / "Dungeons" / "Stonecore"
POLICY = ROOT / "modules" / "mod-leeroy" / "src" / "Lib" / "LeeroyStonecorePolicy.cpp"
POLICY_H = ROOT / "modules" / "mod-leeroy" / "src" / "Lib" / "LeeroyStonecorePolicy.h"
ITEMS = ROOT / "modules" / "mod-leeroy" / "tools" / "level90_items" / "stonecore.json"

BOSSES = ("corborus", "slabhide", "ozruk", "azil")


# -- the stimuli (S1-S4, S6-S8) ----------------------------------------------------------------------------------------

def stim(name, **fields):
    return f"dojo_sc_stim name={name} " + " ".join(f"{k}={v}" for k, v in fields.items())


def step(name, which, result="ok", forced=0):
    return f"dojo_sc_step name={name} step={which} result={result} forced={forced}"


def wipe(boss, **over):
    """S1 (Corborus) and S2 (Slabhide): the forced wipe, then the boss summoned again and killed."""
    base = {"boss": boss, "back_ms": 21000, "back_dist": "1.50", "killed": 1, "summon_alive_before_max": 0,
            "alive_max": 1, "walls_open_ms": 800 if boss == "slabhide" else "na",
            "walls_closed_at_wipe": 1 if boss == "slabhide" else "na"}
    return stim("wipe", **(base | over))


def quickkill(boss, **over):
    return stim("quickkill", **({"boss": boss, "kill_ms": 3000, "auras_left": "", "casters": ""} | over))


def restart(point, **over):
    """S4: the first restart between Corborus's intro and his death, the second between Slabhide's and hers."""
    first = point == "corborus"
    base = {"point": point, "boss_dist": "1.20", "attackable": 1, "door_open": 1,
            "planned_path_yd": "140.0" if first else "na", "near_millhouse": 0 if first else "na"}
    return stim("restart", **(base | over))


def softlock(**over):
    return stim("softlock", **({"in_box": 1, "slab_moved_before": 0, "progress_max": 1, "cleared": 1, "order_ok": 1}
                               | over))


def azil_wipe(**over):
    return stim("azil-wipe", **({"into_p2_ms": 24000, "followers_at_wipe": 3, "followers_gone_ms": 6000,
                                 "back_ms": 25000, "back_dist": "2.00", "attackable": 1, "killed": 1,
                                 "fixture_max_hp": 24500, "fixture_min_hp": 12400, "fixture_died": 0, "evades": 0}
                                | over))


def azil_evade(**over):
    """S9: the fixture leaves Azil's fight alive, so she evades for want of anybody to fight."""
    return stim("azil-evade", **({"evades": 1, "fixture_alive": 1, "back_ms": 30400, "back_dist": "0.50",
                                  "attackable": 1, "back_full": 1} | over))


def teleport(**over):
    return stim("teleport", **({"members": 4, "in_room": 4, "last_ms": 9000, "path_yd": "30.00",
                                "straight_yd": "27.50"} | over))


def clean():
    return {"wipe": [wipe("corborus"), wipe("slabhide")], "quickkill": [quickkill(b) for b in BOSSES],
            "restart": [restart("corborus"), restart("slabhide")], "softlock": [softlock()],
            "azil-wipe": [azil_wipe()], "azil-evade": [azil_evade()], "teleport": [teleport()]}


def verdicts(stimuli):
    return {g.name: g.verdict for g in stonecore.stimulus_gates(stimuli)}


class StimulusGatesTest(unittest.TestCase):
    def test_clean_lines_pass_every_stimulus_gate_in_order(self):
        self.assertEqual(stonecore.STIM_GATES, ("G8", "G9", "G11", "C2b", "C5b", "C7", "C9-S9", "C9-S8"))
        self.assertEqual([(g.name, g.verdict) for g in stonecore.stimulus_gates(clean())],
                         [(name, "pass") for name in stonecore.STIM_GATES])

    def test_no_lines_at_all_is_no_data_never_a_pass(self):
        self.assertEqual(set(verdicts({}).values()), {"no data"})

    def test_a_malformed_line_is_no_data_for_its_gate(self):
        self.assertEqual(verdicts(clean() | {"teleport": [teleport(in_room="x")]})["C7"], "no data")
        self.assertEqual(verdicts(clean() | {"softlock": [teleport()]})["C2b"], "no data")  # another stimulus's line

    def test_verdicts_carry_no_line_text(self):
        for g in stonecore.stimulus_gates(clean() | {"wipe": [wipe("corborus", back_ms=99999), wipe("slabhide")]}):
            self.assertNotIn("dojo_sc_stim", g.detail)


class StimStepTest(unittest.TestCase):
    """R11: a stimulus step that never completes names itself; its gate is no data unless another part fails."""

    def test_a_timed_out_step_is_named_and_leaves_its_gate_no_data(self):
        stimuli = clean() | {"wipe": [step("wipe", "summon", "timeout"), wipe("corborus"), wipe("slabhide")]}
        gate = {g.name: g for g in stonecore.stimulus_gates(stimuli)}["G8"]
        self.assertEqual(gate.verdict, "no data")
        self.assertIn("summon", gate.detail)
        self.assertIn("timeout", gate.detail)

    def test_ok_steps_change_nothing(self):
        stimuli = clean() | {"wipe": [step("wipe", "summon"), wipe("corborus"), wipe("slabhide")]}
        self.assertEqual(verdicts(stimuli)["G8"], "pass")

    def test_a_known_fail_beats_a_timed_out_step(self):
        stimuli = clean() | {"wipe": [step("wipe", "kill", "timeout"), wipe("corborus", alive_max=2),
                                      wipe("slabhide")]}
        self.assertEqual(verdicts(stimuli)["G8"], "fail")


class ForcedPullTest(unittest.TestCase):
    """The audit's rule G (PM 2026-12-24): a pull nobody answered by proximity is forced; its step's line says so and
    the gate's detail names it. It isn't a bar: no verdict moves on it."""

    # each gate with a stimulus of its own that pulls, and one of that stimulus's steps
    PULLS = {"G8": ("wipe", "wipe-slabhide"), "G9": ("quickkill", "quickkill-ozruk"),
             "C2b": ("softlock", "clear-corborus"), "C5b": ("azil-wipe", "azil-wipe"),
             "C7": ("teleport", "clear-slabhide")}

    def gates(self, stimuli):
        return {g.name: g for g in stonecore.stimulus_gates(stimuli)}

    def test_a_forced_pull_is_named_in_its_gate_and_passes(self):
        for name, (stimulus, which) in self.PULLS.items():
            with self.subTest(gate=name):
                got = self.gates(clean() | {stimulus: [step(stimulus, which, forced=1), *clean()[stimulus]]})
                self.assertEqual({n: g.verdict for n, g in got.items()}, dict.fromkeys(stonecore.STIM_GATES, "pass"))
                self.assertIn(f"{stimulus} step {which}: forced pull", got[name].detail)
                self.assertEqual([n for n, g in got.items() if "forced" in g.detail],
                                 [name, "C9-S8"] if name == "C5b" else [name])  # S8's one pull is both gates'

    def test_g11_names_a_forced_pull_of_its_preparation(self):
        """S4 pulls Corborus only on the way to its second point, in restart-prep; the restart itself pulls nobody."""
        got = self.gates(clean() | {"restart-prep": [step("restart-prep", "clear-corborus", forced=1),
                                                     step("restart-prep", "prep")]})
        self.assertEqual(got["G11"].verdict, "pass")
        self.assertIn("restart-prep step clear-corborus: forced pull", got["G11"].detail)
        self.assertNotIn("step prep", got["G11"].detail)

    def test_a_pull_that_was_answered_is_not_named(self):
        got = self.gates(clean() | {"wipe": [step("wipe", "wipe-corborus"), *clean()["wipe"]]})
        self.assertEqual(got["G8"].verdict, "pass")
        self.assertNotIn("forced", got["G8"].detail)

    def test_a_forced_pull_neither_saves_nor_excuses_a_fail_or_no_data(self):
        forced = step("wipe", "wipe-corborus", forced=1)
        got = self.gates(clean() | {"wipe": [forced, wipe("corborus", killed=0), wipe("slabhide")]})
        self.assertEqual(got["G8"].verdict, "fail")
        self.assertIn("forced pull", got["G8"].detail)
        got = self.gates(clean() | {"wipe": [forced, wipe("slabhide")]})
        self.assertEqual(got["G8"].verdict, "no data")
        self.assertIn("forced pull", got["G8"].detail)

    def test_a_step_that_timed_out_after_a_forced_pull_says_both(self):
        got = self.gates(clean() | {"azil-wipe": [step("azil-wipe", "azil-wipe", "timeout", forced=1)]})
        self.assertEqual(got["C5b"].verdict, "no data")
        self.assertIn("azil-wipe step azil-wipe: timeout", got["C5b"].detail)
        self.assertIn("azil-wipe step azil-wipe: forced pull", got["C5b"].detail)

    def test_a_boss_that_never_came_back_from_a_forced_wipe_fails_and_the_pull_is_named(self):
        """The review's M1 (#777): the wipe's line and its step given up. The missing return fails; the step moves
        nothing."""
        got = self.gates(clean() | {
            "wipe": [step("wipe", "wipe-corborus", "timeout", forced=1), wipe("corborus", back_ms=60000, killed=0),
                     wipe("slabhide")],
            "azil-wipe": [step("azil-wipe", "azil-wipe", "timeout", forced=1), azil_wipe(back_ms=60000, killed=0)]})
        for name, pull in (("G8", "wipe step wipe-corborus"), ("C5b", "azil-wipe step azil-wipe")):
            with self.subTest(gate=name):
                self.assertEqual(got[name].verdict, "fail")
                self.assertIn(f"{pull}: forced pull", got[name].detail)

    def test_a_step_line_without_its_flag_is_malformed(self):
        line = step("wipe", "wipe-corborus")
        for bad in (line.replace(" forced=0", ""), line.replace("forced=0", "forced=2")):
            with self.subTest(line=bad):
                self.assertEqual(self.gates(clean() | {"wipe": [bad, *clean()["wipe"]]})["G8"].verdict, "no data")


class G8Test(unittest.TestCase):
    """S1: Corborus summoned again within 40 s at his respawn spot, then a kill. S2: the rock walls open within 2 s of
    the wipe, Slabhide summoned again within 40 s, then a kill. Never two copies of either boss: every summon of
    43438/43214 in the 60 s after the wipe finds none alive (R10, its add-to-world hook), and every sample counts at
    most one."""

    def g8(self, *lines):
        return verdicts(clean() | {"wipe": list(lines)})["G8"]

    def test_s1_back_within_40_s_at_his_spot_then_a_kill(self):
        s2 = wipe("slabhide")
        self.assertEqual(self.g8(wipe("corborus", back_ms=40000), s2), "pass")
        self.assertEqual(self.g8(wipe("corborus", back_ms=40001), s2), "fail")
        self.assertEqual(self.g8(wipe("corborus", back_dist="5.00"), s2), "pass")
        self.assertEqual(self.g8(wipe("corborus", back_dist="5.01"), s2), "fail")
        self.assertEqual(self.g8(wipe("corborus", killed=0), s2), "fail")

    def test_s2_the_walls_open_within_2_s(self):
        s1 = wipe("corborus")
        self.assertEqual(self.g8(s1, wipe("slabhide", walls_open_ms=2000)), "pass")
        self.assertEqual(self.g8(s1, wipe("slabhide", walls_open_ms=2001)), "fail")
        self.assertEqual(self.g8(s1, wipe("slabhide", back_ms=40001)), "fail")

    def test_two_alive_copies_within_60_s_of_a_wipe_fail(self):
        """Task 9 step 1: two alive 43438 within 60 s of an S1 wipe fail G8; the same for 43214 at S2."""
        self.assertEqual(self.g8(wipe("corborus", alive_max=2), wipe("slabhide")), "fail")
        self.assertEqual(self.g8(wipe("corborus"), wipe("slabhide", alive_max=2)), "fail")

    def test_a_summon_beside_a_living_copy_fails_whatever_the_samples_read(self):
        """R10: the summon's own hook sees the copy a sample between two seconds would miss."""
        self.assertEqual(self.g8(wipe("corborus", summon_alive_before_max=1, alive_max=1), wipe("slabhide")), "fail")

    def test_both_wipes_are_needed(self):
        self.assertEqual(self.g8(wipe("corborus")), "no data")
        self.assertEqual(self.g8(wipe("slabhide")), "no data")
        self.assertEqual(self.g8(wipe("slabhide", walls_open_ms=5000)), "fail")

    def test_the_walls_are_read_at_slabhide_only(self):
        self.assertEqual(self.g8(wipe("corborus", walls_open_ms=100), wipe("slabhide")), "no data")
        self.assertEqual(self.g8(wipe("corborus"), wipe("slabhide", walls_open_ms="na")), "no data")

    def test_s2_needs_the_walls_closed_at_the_wipe(self):
        """r1 I-4: "open within 2 s" presumes they were closed. S2's line reads both walls on the wipe's tick (R7's
        floor): open there fails; a line without the reading, or one at Corborus's wipe, is malformed (no data)."""
        s1 = wipe("corborus")
        self.assertEqual(self.g8(s1, wipe("slabhide")), "pass")
        self.assertEqual(self.g8(s1, wipe("slabhide", walls_closed_at_wipe=0)), "fail")
        self.assertEqual(self.g8(s1, wipe("slabhide").replace(" walls_closed_at_wipe=1", "")), "no data")
        self.assertEqual(self.g8(wipe("corborus", walls_closed_at_wipe=1), wipe("slabhide")), "no data")
        self.assertEqual(self.g8(s1, wipe("slabhide", walls_closed_at_wipe="na")), "no data")


class G9Test(unittest.TestCase):
    """S3: one second after each quick kill (kill_ms <= 5000), no player has an aura of the boss's PlayerAuras, and
    none whose caster is a Stonecore creature. A kill past 5 s reads nothing; any aura left fails."""

    def g9(self, *kills):
        return verdicts(clean() | {"quickkill": list(kills)})["G9"]

    def test_four_clean_kills_pass(self):
        self.assertEqual(self.g9(*[quickkill(b) for b in BOSSES]), "pass")

    def test_slabhide_s_empty_part_is_named(self):
        """The audit's rule C (PM 2026-12-24): she has no listed aura, so her kill checks only the casters; the verdict
        says so, and of no other boss."""
        self.assertEqual([b for b in BOSSES if not stonecore.PLAYER_AURAS[b]], ["slabhide"])
        left = [quickkill(b, auras_left=79351, casters=0) if b == "azil" else quickkill(b) for b in BOSSES]
        for want, kills in (("pass", [quickkill(b) for b in BOSSES]), ("fail", left)):
            with self.subTest(want=want):
                gate = {g.name: g for g in stonecore.stimulus_gates(clean() | {"quickkill": kills})}["G9"]
                self.assertEqual(gate.verdict, want)
                self.assertIn("slabhide: nothing to check", gate.detail)
                self.assertEqual(gate.detail.count("nothing to check"), 1)

    def test_an_aura_of_the_boss_s_player_auras_fails(self):
        for boss in ("corborus", "ozruk", "azil"):
            aura = stonecore.PLAYER_AURAS[boss][0]
            kills = [quickkill(b, auras_left=aura, casters=0) if b == boss else quickkill(b) for b in BOSSES]
            self.assertEqual(self.g9(*kills), "fail", boss)

    def test_an_aura_cast_by_a_stonecore_creature_fails_whatever_its_id(self):
        for caster in (43743, 42499, 42355):
            kills = [quickkill(b, auras_left=999999, casters=caster) if b == "azil" else quickkill(b) for b in BOSSES]
            self.assertEqual(self.g9(*kills), "fail", caster)

    def test_another_aura_from_a_creature_outside_the_stonecore_passes(self):
        kills = [quickkill(b, auras_left="8076,1459", casters="0,2630") if b == "ozruk" else quickkill(b)
                 for b in BOSSES]
        self.assertEqual(self.g9(*kills), "pass")

    def test_a_kill_past_5_s_reads_nothing(self):
        kills = [quickkill(b, kill_ms=5001) if b == "slabhide" else quickkill(b) for b in BOSSES]
        self.assertEqual(self.g9(*kills), "no data")
        kills = [quickkill(b, kill_ms=5000) if b == "slabhide" else quickkill(b) for b in BOSSES]
        self.assertEqual(self.g9(*kills), "pass")

    def test_an_aura_left_fails_with_a_kill_missing(self):
        self.assertEqual(self.g9(quickkill("azil", auras_left=79351, casters=0)), "fail")
        self.assertEqual(self.g9(quickkill("azil")), "no data")

    def test_auras_and_casters_pair_up(self):
        kills = [quickkill(b, auras_left="79351,1", casters="0") if b == "azil" else quickkill(b) for b in BOSSES]
        self.assertEqual(self.g9(*kills), "no data")

    def test_the_player_auras_are_mod_leeroy_s(self):
        text = POLICY.read_text(encoding="utf-8")
        block = text[text.index("PlayerAuras(std::uint32_t boss)"):text.index("AirborneDamage(")]
        lists = [tuple(int(n) for n in re.findall(r"\d{5,}", body))
                 for body in re.findall(r"std::vector<std::uint32_t>\{([^}]*)\}", block)]
        self.assertEqual(tuple(stonecore.PLAYER_AURAS[b] for b in BOSSES), tuple(lists))

    def test_the_stonecore_entries_are_every_creature_its_scripts_name(self):
        named = set()
        for path in SC_SOURCES.iterdir():
            named |= {int(n) for n in re.findall(r"\b(?:NPC|BOSS)_[A-Z0-9_]+\s*=\s*(\d+)",
                                                 path.read_text(encoding="utf-8"))}
        millhouse = int(re.search(r"MillhouseEntry\s*=\s*(\d+)", POLICY_H.read_text(encoding="utf-8")).group(1))
        well = 42499  # Gravity Well, summoned by spell 79340 (C5's list), named by no script
        self.assertEqual(stonecore.STONECORE_ENTRIES, frozenset(named | {millhouse, well}))


class G11Test(unittest.TestCase):
    """S4: after each restart the boss is at its respawn spot (within 5 yd, P6) and attackable; after the first, rock
    door 207343 is open."""

    def g11(self, *lines):
        return verdicts(clean() | {"restart": list(lines)})["G11"]

    def test_each_reading(self):
        second = restart("slabhide")
        self.assertEqual(self.g11(restart("corborus", boss_dist="5.00"), second), "pass")
        self.assertEqual(self.g11(restart("corborus", boss_dist="5.01"), second), "fail")
        self.assertEqual(self.g11(restart("corborus", attackable=0), second), "fail")
        self.assertEqual(self.g11(restart("corborus", door_open=0), second), "fail")
        self.assertEqual(self.g11(restart("corborus"), restart("slabhide", attackable=0)), "fail")

    def test_a_boss_that_never_came_back_fails(self):
        """The audit's rule B (PM 2026-12-24): the stimulus writes its line past the bar beside the read step's
        timeout, so G11 fails; without the line it could only read no data."""
        gone_ = dict(boss_dist="9999.00", attackable=0, planned_path_yd="na", near_millhouse="na")
        timeout = step("restart", "read", "timeout")
        self.assertEqual(self.g11(timeout, restart("corborus", **gone_), restart("slabhide")), "fail")
        self.assertEqual(self.g11(restart("corborus"), timeout, restart("slabhide", **gone_)), "fail")
        self.assertEqual(self.g11(restart("corborus"), timeout), "no data")

    def test_the_door_is_read_after_the_first_restart_only(self):
        self.assertEqual(self.g11(restart("corborus"), restart("slabhide", door_open=0)), "pass")

    def test_both_restarts_are_needed(self):
        self.assertEqual(self.g11(restart("corborus")), "no data")
        self.assertEqual(self.g11(restart("slabhide", boss_dist="9.00")), "fail")


class C2bTest(unittest.TestCase):
    """S7: the fixture teleported into trigger 6070's box before Corborus's intro. Slabhide's intro does not run, the
    event index stays below 2, and a full clear follows with C2 holding."""

    def c2b(self, *lines):
        return verdicts(clean() | {"softlock": list(lines)})["C2b"]

    def test_slabhide_s_intro_run_or_the_index_at_2_fails(self):
        """Task 9 step 1."""
        self.assertEqual(self.c2b(softlock(slab_moved_before=1)), "fail")
        self.assertEqual(self.c2b(softlock(progress_max=2)), "fail")
        self.assertEqual(self.c2b(softlock(progress_max=1)), "pass")

    def test_a_full_clear_with_c2_holding_follows(self):
        self.assertEqual(self.c2b(softlock(cleared=0)), "fail")
        self.assertEqual(self.c2b(softlock(order_ok=0)), "fail")

    def test_without_s7_c2b_is_no_data(self):
        self.assertEqual(self.c2b(), "no data")

    def test_the_hold_counts_only_with_the_fixture_proved_in_6070_s_box(self):
        """r1 C-1: the core drops a trigger from outside its box silently, and a hold the instance never saw reads
        exactly as a guard that held. The line proves the box (in_box=1, read on the replay's tick); out of it, or
        without the field, it is no data, never a pass."""
        self.assertEqual(self.c2b(softlock(in_box=1)), "pass")
        self.assertEqual(self.c2b(softlock(in_box=0)), "no data")
        self.assertEqual(self.c2b(softlock(in_box=0, cleared=0)), "no data")
        self.assertEqual(self.c2b(softlock().replace(" in_box=1", "")), "no data")
        self.assertEqual(self.c2b(softlock(in_box=0), softlock(slab_moved_before=1)), "fail")

    def test_the_in_box_floor_stays_whole(self):
        """r2 (PM): out of 6070's box the intro never fired, so nothing was tested: every clause is unread, a failing
        one included."""
        self.assertEqual(self.c2b(softlock(in_box=0, slab_moved_before=1, progress_max=2, cleared=0, order_ok=0)),
                         "no data")


class C5bTest(unittest.TestCase):
    """S8: a forced wipe at Azil at least 20 s into her phase 2 (P9). Within 10 s no follower she summoned is alive,
    and Azil is back at her spot within 40 s, attackable, then a kill (PM 2026-12-22)."""

    def c5b(self, *lines):
        return verdicts(clean() | {"azil-wipe": list(lines)})["C5b"]

    def test_a_summoned_follower_alive_11_s_after_the_wipe_fails(self):
        """Task 9 step 1."""
        self.assertEqual(self.c5b(azil_wipe(followers_gone_ms=11000)), "fail")
        self.assertEqual(self.c5b(azil_wipe(followers_gone_ms=10000)), "pass")

    def test_back_at_her_spot_within_40_s_attackable_then_a_kill(self):
        self.assertEqual(self.c5b(azil_wipe(back_ms=40001)), "fail")
        self.assertEqual(self.c5b(azil_wipe(back_dist="5.01")), "fail")
        self.assertEqual(self.c5b(azil_wipe(attackable=0)), "fail")
        self.assertEqual(self.c5b(azil_wipe(killed=0)), "fail")

    def test_a_wipe_before_20_s_into_phase_2_is_not_the_registered_stimulus(self):
        self.assertEqual(self.c5b(azil_wipe(into_p2_ms=19999)), "no data")
        self.assertEqual(self.c5b(azil_wipe(into_p2_ms=20000)), "pass")
        self.assertEqual(self.c5b(), "no data")

    def test_a_wipe_with_none_of_her_followers_alive_tests_only_their_clause_nothing(self):
        """r1 I-5: the followers clause's bar is her waves cleared; with no summoned follower alive on the wipe's tick
        that clause is unread, and with no other wipe to read it C5b is no data."""
        self.assertEqual(self.c5b(azil_wipe(followers_at_wipe=1)), "pass")
        self.assertEqual(self.c5b(azil_wipe(followers_at_wipe=0)), "no data")
        self.assertEqual(self.c5b(azil_wipe(followers_at_wipe=0, followers_gone_ms=0)), "no data")
        self.assertEqual(self.c5b(azil_wipe(followers_at_wipe=0, followers_gone_ms=60000)), "no data")
        self.assertEqual(self.c5b(azil_wipe().replace(" followers_at_wipe=3", "")), "no data")

    def test_azil_s_clauses_are_read_on_every_wipe_a_known_fail_beats_no_data(self):
        """r2 (PM): the followers floor gates only the followers clause. Azil's return, her spot, attackable and the
        kill are read on every S8 wipe 20 s or more into her phase 2, and a fail there is C5b's FAIL with no follower
        alive; a wipe before 20 s is still not the registered stimulus for any clause."""
        for bad in (dict(back_ms=40001), dict(back_dist="5.01"), dict(attackable=0), dict(killed=0)):
            with self.subTest(**bad):
                self.assertEqual(self.c5b(azil_wipe(followers_at_wipe=0, **bad)), "fail")
                self.assertEqual(self.c5b(azil_wipe(followers_at_wipe=0, **bad), azil_wipe()), "fail")
                self.assertEqual(self.c5b(azil_wipe(into_p2_ms=19999, followers_at_wipe=0, **bad)), "no data")
        self.assertEqual(self.c5b(azil_wipe(followers_at_wipe=0, followers_gone_ms=60000), azil_wipe()), "pass")
        self.assertEqual(self.c5b(azil_wipe(followers_at_wipe=0), azil_wipe(followers_gone_ms=11000)), "fail")

    DIED = dict(fixture_died=1, fixture_min_hp=0)

    def test_a_fixture_dead_before_the_wipe_is_the_stimulus_s_fault_and_reads_nothing(self):
        """The PM, 2026-12-24: he died before her phase 2 was 20 s old, so nothing on the line is Azil's. That holds on
        the tick his 20 s ran out, and for a line that would fail."""
        for over in (dict(into_p2_ms=12000), dict(into_p2_ms=0), dict(), dict(back_ms=60000, killed=0),
                     dict(followers_gone_ms=60000)):
            with self.subTest(**over):
                gate, = (g for g in stonecore.stimulus_gates(clean() | {"azil-wipe": [azil_wipe(**self.DIED, **over)]})
                         if g.name == "C5b")
                self.assertEqual(gate.verdict, "no data")
                self.assertIn("the fixture died before the wipe", gate.detail)

    def test_another_wipe_is_read_beside_one_the_fixture_did_not_live_to(self):
        self.assertEqual(self.c5b(azil_wipe(killed=0, **self.DIED), azil_wipe()), "pass")
        self.assertEqual(self.c5b(azil_wipe(**self.DIED), azil_wipe(killed=0)), "fail")

    def test_the_fixture_s_health_is_in_the_verdict(self):
        gate, = (g for g in stonecore.stimulus_gates(clean()) if g.name == "C5b")
        self.assertEqual(gate.verdict, "pass")
        self.assertIn("the fixture's lowest health 12400 of 24500", gate.detail)

    def test_a_line_without_the_fixture_s_health_is_malformed(self):
        for field in (" fixture_max_hp=24500", " fixture_min_hp=12400", " fixture_died=0"):
            with self.subTest(field=field):
                self.assertIn(field, azil_wipe())
                self.assertEqual(self.c5b(azil_wipe().replace(field, "")), "no data")


class C9StimulusTest(unittest.TestCase):
    """C9's two readings in the stimuli (#824; PM, 2026-12-31). S9: the fixture leaves Azil's fight alive and she
    evades, which shows that the count of her evades can rise (gate rule H). S8: a full party death is no evade."""

    def gate(self, name, **stimuli):
        got = {g.name: g for g in stonecore.stimulus_gates(clean() | {k.replace("_", "-"): v
                                                                      for k, v in stimuli.items()})}
        self.assertIn(name, got)
        return got[name]

    def test_s9_passes_on_an_evade_and_never_fails(self):
        """What S9 lacks says nothing of Azil: it leaves C9's count without its proof."""
        for lines, want in (([azil_evade()], "pass"), ([azil_evade(evades=2)], "pass"),
                            ([azil_evade(back_ms=60000, back_dist="0.00", attackable=0, back_full=0)], "pass"),
                            ([azil_evade(evades=0)], "no data"), ([azil_evade(evades="na")], "no data"),
                            ([azil_evade(evades="x")], "no data"), ([azil_evade() + " evades=1"], "no data"),
                            ([azil_evade().replace(" evades=1", "")], "no data"),
                            ([azil_evade(fixture_alive=0)], "no data"), ([], "no data"),
                            ([azil_evade(), azil_evade(evades=0)], "no data"), ([azil_wipe()], "no data"),
                            ([step("azil-evade", "azil-evade", "timeout"), azil_evade()], "no data")):
            with self.subTest(lines=lines):
                self.assertEqual(self.gate("C9-S9", azil_evade=lines).verdict, want)

    def test_s8_fails_on_an_evade_and_passes_without_one(self):
        died = dict(fixture_died=1, fixture_min_hp=0)
        for lines, want in (([azil_wipe()], "pass"), ([azil_wipe(evades=1)], "fail"),
                            ([azil_wipe(), azil_wipe(evades=1)], "fail"),
                            ([azil_wipe(evades="na"), azil_wipe(evades=1)], "fail"),
                            ([azil_wipe(evades="na")], "no data"), ([azil_wipe(evades="x")], "no data"),
                            ([azil_wipe().replace(" evades=0", "")], "no data"),
                            ([azil_wipe(), azil_wipe(evades="na")], "no data"),
                            ([azil_wipe() + " evades=0"], "no data"), ([azil_wipe(**died)], "no data"),
                            ([azil_wipe(into_p2_ms=19999)], "no data"), ([], "no data"),
                            ([azil_wipe(into_p2_ms=19999, evades=1)], "fail"),
                            ([step("azil-wipe", "azil-wipe", "timeout"), azil_wipe()], "no data"),
                            ([step("azil-wipe", "azil-wipe", "timeout"), azil_wipe(evades=1)], "fail")):
            with self.subTest(lines=lines):
                self.assertEqual(self.gate("C9-S8", azil_wipe=lines).verdict, want)

    def test_c5b_reads_a_wipe_as_before_whatever_its_evades_say(self):
        for line in (azil_wipe(), azil_wipe(evades=1), azil_wipe(evades="na"), azil_wipe(evades="x"),
                     azil_wipe().replace(" evades=0", "")):
            with self.subTest(line=line):
                self.assertEqual(self.gate("C5b", azil_wipe=[line]).verdict, "pass")

    def test_each_says_what_it_read(self):
        for name, stimuli, words in (
                ("C9-S9", {}, "S9: an evade counted as the fixture leaves her fight alive in 1/1"),
                ("C9-S9", dict(azil_evade=[]), "no azil-evade stimulus"),
                ("C9-S8", {}, "S8: no evade counted by the end of the watch after the wipe 1/1"),
                ("C9-S8", dict(azil_wipe=[azil_wipe(evades="na")]), "no runs to judge, 1 unread"),
                ("C9-S8", dict(azil_wipe=[]), "no azil-wipe stimulus")):
            with self.subTest(name=name, words=words):
                self.assertIn(words, self.gate(name, **stimuli).detail)


class C7Test(unittest.TestCase):
    """S6 (Q5's pair): every member in Slabhide's room within 30 s of the fixture."""

    def c7(self, *lines):
        return verdicts(clean() | {"teleport": list(lines)})["C7"]

    def test_every_member_within_30_s(self):
        self.assertEqual(self.c7(teleport(last_ms=30000)), "pass")
        self.assertEqual(self.c7(teleport(last_ms=30001)), "fail")
        self.assertEqual(self.c7(teleport(in_room=3)), "fail")

    def test_a_teleporter_that_never_moved_him_fails_and_a_box_he_never_reached_is_no_data(self):
        """The PM's ruling of 2026-12-23: teleport_not_taken writes his reading, nobody in her room, beside the fire
        step's timeout; fixture_not_at_trigger writes no line, so only that timeout is left."""
        self.assertEqual(self.c7(step("teleport", "fire", "timeout"), teleport(in_room=0, last_ms=0)), "fail")
        self.assertEqual(self.c7(step("teleport", "fire", "timeout")), "no data")

    def test_a_party_of_another_size_is_not_the_registered_stimulus(self):
        self.assertEqual(self.c7(teleport(members=3, in_room=3)), "no data")
        self.assertEqual(self.c7(), "no data")


# -- the sets (A: ten runs at 84; B: five at 82; S5's clear at 83) -----------------------------------------------------

KILL_MS = {"corborus": 150000, "slabhide": 200000, "ozruk": 190000, "azil": 170000}
CORB = dict(corb_submerges=2, corb_charges=3, corb_charge_hits=0, corb_borers=6, summons_alive_5s_corborus=0,
            reentries_corborus=0)
SLAB = dict(slab_air=2, slab_fissures=6, slab_fissure_hits=0, slab_sandblasts=4, slab_sandblast_nontank_hits=0,
            slab_stalactites=12, walls_closed_ms=3000, walls_open_after_ms=1000, summons_alive_5s_slabhide=0,
            reentries_slabhide=0)
OZR = dict(ozr_shatters=2, ozr_shatter_hits=0, ozr_slams=4, ozr_slam_nontank_hits=0, reentries_ozruk=0,
           deadband_s="0.0")
AZIL = dict(azil_grips=3, azil_grip_interrupts=2, azil_shards=4, azil_shard_hits=0, azil_wells=3,
            azil_well_streak_s_max=1, azil_land_ms=90000, azil_p3_melee_hits=12, summons_alive_5s_azil=0,
            reentries_azil=0)
AZIL_LATER = dict(azil_followers_max=12)  # builds before #824 don't write it
RUN_FIELDS = dict(done_mask=15, intro_order_ok=1, millhouse_gone_10s=1, last_group_party_kills=0, fol_engaged=60,
                  fol_deaths=0, fol_wipe=0, azil_pre_engage_hits=0, azil_evades=0)
# The fields a boss's kill writes, na in a run without it (R9: each carries a written bit in the observer).
KILL_FIELDS = {"corborus": tuple(CORB), "slabhide": tuple(SLAB), "ozruk": tuple(OZR), "azil": tuple(AZIL)}
MECH = {**RUN_FIELDS, **CORB, **SLAB, **OZR, **AZIL, **AZIL_LATER}
NOT_KILLED = {b: dict.fromkeys((*names, *(AZIL_LATER if b == "azil" else ())), "na")
              for b, names in KILL_FIELDS.items()}
# The counts that a bar passes on at 0, each above 0 once in the build (gate rule H): set B's last run
SHOWN = dict(corb_charge_hits=1, slab_fissure_hits=1, slab_sandblast_nontank_hits=1, ozr_shatter_hits=1,
             ozr_slam_nontank_hits=1, azil_shard_hits=1, azil_well_streak_s_max=1, fol_deaths=1, azil_evades=1)


def enc(boss, event, ms=0, alive=5, deaths=0):
    return f"sc_encounter boss={boss} event={event} ms={ms} alive={alive} deaths={deaths}"


def intro(which, what, ms, progress):
    return f"dojo_sc_intro intro={which} step={what} ms={ms} progress={progress}"


INTROS = (intro("corborus", "sent", 60000, 0), intro("corborus", "moved", 60500, 1),
          intro("corborus", "attackable", 68000, 1), intro("slabhide", "sent", 400000, 1),
          intro("slabhide", "moved", 400400, 2), intro("slabhide", "attackable", 404000, 2))
DC_LINES = (
    "[DC:Tank] Stonecore \u2014 hook 76 fired: areatrigger 6076 from (1.0,2.0,3.0), progress 0 -> 1",
    "[DC:Tank] Stonecore \u2014 hook 76 done: progress 1, boss 43438 state 0 found 1 flags 0x0, millhouse 0",
    "[DC:Tank] Stonecore \u2014 hook 77 fired: areatrigger 6070 from (4.0,5.0,6.0), progress 1 -> 2",
    "[DC:Tank] Stonecore \u2014 hook 77 done: progress 2, boss 43214 state 0 found 1 flags 0x0, millhouse 0")
# Millhouse's spawn and every member of formations 5403002 and 5403075, by guid, from the staged creature and
# creature_formations rows (PM 2026-12-23, #733: C1 reads their remove-from-world event lines, R10).
GONE = {5403001: 43391, 5403002: 43537, 5403003: 42696, 5403005: 42696, 5403006: 43430, 5403075: 43430,
        5403076: 43430, 5403077: 42696, 5403078: 42696, 5403079: 43537, 5403080: 43537, 5403081: 42696,
        5403082: 43537, 5403083: 42696}


def gone(guid, ms=3000, entry=None):
    """A member's remove-from-world, ms from Corborus's intro `moved` (below 0: gone before it)."""
    return f"dojo_sc_gone entry={GONE[guid] if entry is None else entry} guid={guid} ms={ms}"


GONES = tuple(gone(guid) for guid in GONE)
# Slabhide's two rock walls (gameobject 204381), by guid, from the staged gameobject rows (PM 2026-12-23, #733: C3
# reads their state-change event lines against her engage and done).
WALLS = {5403003: 204381, 5403004: 204381}


def door(guid, state, ms, pull=1, entry=None):
    """A wall's state change: pull is Slabhide's pull it came in (0 before her first engage), ms since its engage."""
    return f"dojo_sc_door entry={WALLS[guid] if entry is None else entry} guid={guid} pull={pull} state={state} ms={ms}"
GOLDS = ("dojo_sc_gold entry=42808 summon=0 copper=5000 items=",
         "dojo_sc_gold entry=42810 summon=0 copper=11000 items=33470")
LOOT = {"corborus": (55792, 55793, 55794, 55796), "slabhide": (55797, 55798, 55799, 55801),
        "ozruk": (55802, 55803, 55804, 55811), "azil": (55812, 55813, 55815, 55817, 55818, 55819, 55820)}
GOOD_LOOT = {"corborus": "55792", "slabhide": "55797", "ozruk": "55802", "azil": "55812,55819"}
HITS = ("dojo_sc_hit spell=79249 victim=11 role=dps src=201 ms=120000 pct=4.00 dist=3.50",
        "dojo_sc_hit spell=79249 victim=12 role=healer src=202 ms=125000 pct=2.50 dist=7.00")


def mech_line(fields):
    return "dojo_sc_mech instance=7 " + " ".join(f"{k}={v}" for k, v in fields.items() if v is not None)


def xp_line(member, **over):
    fields = {"member": member, "level": 83, "gained": 540000, "gained5": 560000, "dead_kills": 0,
              "paying_kills": 60} | over
    return "dojo_sc_xp " + " ".join(f"{k}={v}" for k, v in fields.items())


def run_lines(kill_ms=None, boss_deaths=None, wipes=(), tank=2.5, mech=None, skip=(), encounter=True, intros=INTROS,
              gones=GONES, doors=None, loot=None, golds=GOLDS, hits=HITS, xp=(), extra=()):
    """One run's Server.log span: the open line, the intros, each pull's sc_encounter and fight lines (with the walls'
    lines in Slabhide's kill pull: closed 4 s after engage, open 0.8 s after done, unless doors is given), each kill's
    loot, the gold, the hits, and the mech line at the close. A skipped boss is never killed: its kill fields read
    na."""
    kill = {**KILL_MS, **(kill_ms or {})}
    fields = None
    if mech is not False:
        fields = dict(MECH) | {"done_mask": sum(1 << i for i, b in enumerate(BOSSES) if b not in skip)}
        for boss in skip:
            fields |= NOT_KILLED[boss]
        fields |= (mech or {})
    out = ["dojo_sc_open instance=7", *intros, *gones]
    for boss in wipes:
        if encounter:
            out += [enc(boss, "engage"), enc(boss, "wipe", 40000, 0, 5)]
        out.append(f"dojo_sc_fight boss={boss} pull=1 result=wipe ms=40000 tank_loss_pct_s=4.00")
    for boss in BOSSES:
        if boss in skip:
            continue
        d = (boss_deaths or {}).get(boss, 0)
        rate = tank.get(boss, 2.5) if isinstance(tank, dict) else tank
        pull = 2 if boss in wipes else 1
        walls = (doors if doors is not None else
                 tuple(door(w, "closed", 4000, pull) for w in WALLS) + tuple(door(w, "open", kill[boss] + 800, pull)
                                                                             for w in WALLS))
        if encounter:
            out += [enc(boss, "engage"), enc(boss, "done", kill[boss], 5 - d, d)]
        if boss == "slabhide":
            out += list(walls)
        out.append(f"dojo_sc_fight boss={boss} pull={pull} result=kill ms={kill[boss]} tank_loss_pct_s={rate:.2f}")
        items = (loot or {}).get(boss, GOOD_LOOT[boss])
        out.append(f"dojo_sc_loot boss={boss} items={items} credit=5")
    if hits is HITS and "azil" in set(skip) - set(wipes):  # nobody stands in the well of a boss that was never pulled
        hits = ()
    out += list(golds) + list(hits) + list(xp)
    if fields is not None:
        out.append(mech_line(fields))
    return out + list(extra)


CRASHED = dict(record=None, crashed=True, log=[])  # a crashed run as the runner has it (runs.py): no line at all


def set_run(killed=None, duration=2400, deaths=0, level=84, record=True, manual=False, crashed=False, log=None,
            dc=DC_LINES, no_lines=None, **log_kw):
    """Every run has the five members' XP lines at its end; the fewer bosses it killed, the fewer kills paid."""
    paid = 6 + 25 * len(set(BOSSES) - set(log_kw.get("skip", ())))
    log_kw.setdefault("xp", [xp_line(m, level=level, paying_kills=paid) for m in range(1, 6)])
    rec = record if record is not True else {
        **dc_way.ended("stonecore", killed, deaths, log_kw.get("skip", ())), "durationS": duration, "level": level,
        "dungeon": "stonecore"}
    return gates.Run(record=rec, lines=log if log is not None else run_lines(**log_kw), manual=manual,
                     crashed=crashed, no_lines=no_lines, dc_lines=dc)


def ended(boss):
    """A run that ended before this boss's kill. Before the first one it has a wipe on him: without any encounter line
    it would be unread."""
    return dict(skip=BOSSES[BOSSES.index(boss):], wipes=BOSSES[:1] if boss == BOSSES[0] else ())


def set_a(replace=None, **kw):
    """Ten good runs; replace maps a 0-based index to that run's own arguments."""
    runs = [set_run(**kw) for _ in range(10)]
    for i, over in (replace or {}).items():
        runs[i] = set_run(**over)
    return runs


def set_b(shown=SHOWN, **kw):
    unread = {field for boss in kw.get("skip", ()) for field in KILL_FIELDS[boss]}
    last = {**kw, "mech": {k: v for k, v in shown.items() if k not in unread} | kw.get("mech", {})}
    return [set_run(level=82, **over) for over in (kw, kw, kw, kw, last)]


def clear_83(**kw):
    return [set_run(level=83, xp=[xp_line(m) for m in range(1, 6)], **kw)]


def every_index(over, indices):
    return {i: over for i in indices}


READY = "WORLD: World Initialized In 0 Minutes 41 Seconds"
BOOT = gates.Boot(lines=("Using configuration file worldserver.conf", READY), errors=())
IDS = gates.LoadIds(entries=frozenset(range(42100, 42200)), guids=frozenset(range(5403001, 5403301)),
                    spells=frozenset(range(79000, 79200)), scripts=frozenset({"boss_corborus"}))
COUNTS = {"entries": 100, "guids": 300, "spells": 200}
INSTALLED = frozenset(i for ids in LOOT.values() for i in ids)


def judged(a=None, b=None, c=None, stimuli=None, boot=BOOT, ids=IDS, counts=COUNTS, items=INSTALLED):
    return {g.name: g for g in stonecore.judge(set_a() if a is None else a, set_b() if b is None else b,
                                               clear_83() if c is None else c, clean() if stimuli is None else stimuli,
                                               boot, ids, counts, items)}


def verdict_of(name, **kw):
    return judged(**kw)[name].verdict


class SetsEveryGateTest(unittest.TestCase):
    def test_good_runs_pass_every_bar_in_order(self):
        got = stonecore.judge(set_a(), set_b(), clear_83(), clean(), BOOT, IDS, COUNTS, INSTALLED)
        self.assertEqual(stonecore.ORDER, tuple(f"G{i}" for i in range(1, 12)) + (
            "C1", "C2", "C2b", "C3", "C4", "C5", "C5b", "C6", "C7", "C8", "C9", "C10", "W"))
        self.assertEqual([g.name for g in got], list(stonecore.ORDER))
        want = {name: "report" if name in ("C6", "W") else "pass" for name in stonecore.ORDER}
        self.assertEqual({g.name: g.verdict for g in got}, want, gates.summary(got))

    def test_the_shared_judge_picks_the_stonecore(self):
        got = gates.judge("stonecore", set_a(), set_b(), clear_83(), clean(), BOOT, IDS, COUNTS, INSTALLED)
        self.assertEqual([g.name for g in got], list(stonecore.ORDER))

    def test_the_stimulus_gates_are_the_same_gates_inside_the_judge(self):
        stimuli = clean() | {"teleport": [teleport(in_room=2)]}
        stim = {g.name: g for g in stonecore.stimulus_gates(stimuli)}
        got = judged(stimuli=stimuli)
        for name in stonecore.STIM_GATES:
            if name in got:
                self.assertEqual((got[name].verdict, got[name].detail), (stim[name].verdict, stim[name].detail))
            else:  # a half of C9's
                self.assertIn(f"{name}: {stim[name].detail}", got[name.partition("-")[0]].detail)
        self.assertEqual(got["C7"].verdict, "fail")

    def test_g1_reads_the_boot_log(self):
        bad = gates.Boot(lines=BOOT.lines, errors=("ERROR: map 725 failed to load",))
        self.assertEqual(verdict_of("G1", boot=bad), "fail")
        self.assertEqual(verdict_of("G1", counts=None), "no data")

    def test_verdicts_carry_no_line_text_and_no_bot_name(self):
        for g in judged(a=set_a(replace={2: dict(dc=DC_LINES[:1])})).values():
            self.assertNotIn("Tank", g.detail)
            self.assertNotIn("dojo_sc_", g.detail)


class SetsClearsTest(unittest.TestCase):
    def test_nine_clears_of_ten_pass_and_eight_fail(self):
        """Task 9 step 1."""
        self.assertEqual(verdict_of("G2", a=set_a(replace={0: dict(skip=("azil",))})), "pass")
        self.assertEqual(verdict_of("G2", a=set_a(replace=every_index(dict(skip=("azil",)), (0, 1)))), "fail")

    def test_a_clear_is_the_instance_s_four_bosses_done_never_dc_s_count(self):
        """R2: the mech line's done_mask, never the record's bossesKilled."""
        self.assertEqual(verdict_of("G2", a=set_a(killed=0)), "pass")
        self.assertEqual(verdict_of("G2", a=set_a(replace=every_index(dict(killed=4, skip=("ozruk",)), (0, 1)))),
                         "fail")

    def test_a_steered_crashed_or_slow_run_is_not_a_clear(self):
        for over in (dict(manual=True), dict(crashed=True), dict(duration=3001)):
            with self.subTest(over=over):
                self.assertEqual(verdict_of("G2", a=set_a(replace=every_index(over, (0, 1)))), "fail")
        self.assertEqual(verdict_of("G2", a=set_a(duration=3000)), "pass")

    def test_g3_three_clears_of_five(self):
        runs = set_b()
        runs[0], runs[1] = set_run(level=82, skip=("azil",)), set_run(level=82, skip=("azil",))
        self.assertEqual(verdict_of("G3", b=runs), "pass")
        runs[2] = set_run(level=82, skip=("azil",))
        self.assertEqual(verdict_of("G3", b=runs), "fail")
        self.assertEqual(verdict_of("G3", b=set_b()[:4]), "no data")

    def test_the_mask_must_match_the_done_lines(self):
        bad = set_run(mech={"done_mask": 7})
        self.assertEqual(verdict_of("G2", a=set_a(replace={0: dict(log=bad.lines)})), "no data")


class FightLengthTest(unittest.TestCase):
    """G4: medians Corborus 90-220 s, Slabhide 120-300 s, Ozruk 120-280 s, Azil 95-250 s, from each done line's ms
    (an event, never a sample); no kill under 30 s."""

    def test_a_slabhide_kill_under_30_s_fails(self):
        """Task 9 step 1: whatever the median."""
        self.assertEqual(verdict_of("G4", a=set_a(replace={3: dict(kill_ms={"slabhide": 29999})})), "fail")
        self.assertEqual(verdict_of("G4", a=set_a(replace={3: dict(kill_ms={"slabhide": 30000})})), "pass")

    def test_a_run_without_sc_encounter_lines_is_no_data(self):
        """Task 9 step 1."""
        gate = judged(a=set_a(replace={4: dict(encounter=False)}))["G4"]
        self.assertEqual(gate.verdict, "no data")
        self.assertIn("run 5", gate.detail)

    def test_each_window_s_edges(self):
        for boss, (lo, hi) in stonecore.WINDOWS_MS.items():
            with self.subTest(boss=boss):
                self.assertEqual(stonecore.WINDOWS_MS[boss], {"corborus": (90000, 220000),
                                                              "slabhide": (120000, 300000),
                                                              "ozruk": (120000, 280000),
                                                              "azil": (95000, 250000)}[boss])
                self.assertEqual(verdict_of("G4", a=set_a(kill_ms={boss: lo})), "pass")
                self.assertEqual(verdict_of("G4", a=set_a(kill_ms={boss: hi})), "pass")
                self.assertEqual(verdict_of("G4", a=set_a(kill_ms={boss: lo - 1})), "fail")
                self.assertEqual(verdict_of("G4", a=set_a(kill_ms={boss: hi + 1})), "fail")

    def test_a_kill_under_30_s_fails_beside_an_unread_run(self):
        runs = set_a(replace={0: dict(kill_ms={"ozruk": 20000}), 1: dict(encounter=False)})
        self.assertEqual(verdict_of("G4", a=runs), "fail")

    def test_a_kill_under_30_s_fails_when_only_its_fight_line_is_missing(self):
        """Codex P2 on #733: the floor reads the done line's ms, which a run missing only its fight line still holds;
        missing instrumentation never erases a known fail."""
        lines = [x for x in run_lines(kill_ms={"corborus": 1000}) if not x.startswith("dojo_sc_fight boss=corborus ")]
        gate = judged(a=set_a(replace={2: dict(log=lines)}))["G4"]
        self.assertEqual(gate.verdict, "fail")
        self.assertIn("run 3 corborus 1.000 s", gate.detail)

    def test_a_run_missing_its_fight_line_with_no_kill_under_30_s_is_still_no_data(self):
        lines = [x for x in run_lines() if not x.startswith("dojo_sc_fight boss=corborus ")]
        gate = judged(a=set_a(replace={2: dict(log=lines)}))["G4"]
        self.assertEqual(gate.verdict, "no data")
        self.assertIn("run 3", gate.detail)


class DeathsAndToughTest(unittest.TestCase):
    def test_median_deaths_a_clear(self):
        self.assertEqual(verdict_of("G5", a=set_a(deaths=2)), "pass")
        self.assertEqual(verdict_of("G5", a=set_a(deaths=3)), "fail")

    def test_a_boss_median_of_two_kill_pull_deaths_fails(self):
        self.assertEqual(verdict_of("G5", a=set_a(boss_deaths={"azil": 2})), "fail")
        self.assertEqual(verdict_of("G5", a=set_a(boss_deaths={"azil": 1})), "pass")

    def test_a_boss_wiped_in_three_runs_fails(self):
        self.assertEqual(verdict_of("G5", a=set_a(replace=every_index(dict(wipes=("ozruk",)), (0, 1)))), "pass")
        self.assertEqual(verdict_of("G5", a=set_a(replace=every_index(dict(wipes=("ozruk",)), (0, 1, 2)))), "fail")

    def test_three_wipes_fail_beside_an_unread_run(self):
        runs = set_a(replace={**every_index(dict(wipes=("ozruk",)), (0, 1, 2)), 3: dict(mech=False)})
        self.assertEqual(verdict_of("G5", a=runs), "fail")

    def test_g6_two_bosses_at_2_pct_a_second(self):
        self.assertEqual(verdict_of("G6", a=set_a(tank={"corborus": 1.0, "slabhide": 1.0})), "pass")
        self.assertEqual(verdict_of("G6", a=set_a(tank={"corborus": 1.0, "slabhide": 1.0, "ozruk": 1.9})), "fail")


def g7(replace=None, **kw):
    return judged(a=set_a(replace=replace, **kw))["G7"]


class MechanicsTest(unittest.TestCase):
    """G7 from each kill pull, with R7's floors: a floor counts the mechanic, never hits on players; below it a reading
    inside its bound reads nothing and one that breaks it fails. A run counts toward a boss's "n of 10" only when it
    passes every clause of that boss's line (TJS A18), and a run without the kill counts against it."""

    def test_good_runs_pass(self):
        self.assertEqual(g7().verdict, "pass")

    def test_corborus_submerges_in_every_kill(self):
        self.assertEqual(g7({0: dict(mech={"corb_submerges": 0})}).verdict, "fail")

    def test_slabhide_takes_to_the_air_in_every_kill(self):
        self.assertEqual(g7({0: dict(mech={"slab_air": 0})}).verdict, "fail")

    def test_eight_of_ten_per_boss_line(self):
        for field in ("corb_charge_hits", "slab_fissure_hits", "slab_sandblast_nontank_hits", "ozr_shatter_hits",
                      "ozr_slam_nontank_hits", "azil_shard_hits"):
            with self.subTest(field=field):
                self.assertEqual(g7(every_index(dict(mech={field: 1}), (0, 1))).verdict, "pass")
                self.assertEqual(g7(every_index(dict(mech={field: 1}), (0, 1, 2))).verdict, "fail")

    def test_force_grip_interrupted_at_least_once_in_eight_of_ten(self):
        self.assertEqual(g7(every_index(dict(mech={"azil_grip_interrupts": 0}), (0, 1))).verdict, "pass")
        self.assertEqual(g7(every_index(dict(mech={"azil_grip_interrupts": 0}), (0, 1, 2))).verdict, "fail")

    def test_gravity_well_under_3_s_in_a_row(self):
        self.assertEqual(g7(every_index(dict(mech={"azil_well_streak_s_max": 2}), range(10))).verdict, "pass")
        self.assertEqual(g7(every_index(dict(mech={"azil_well_streak_s_max": 3}), (0, 1, 2))).verdict, "fail")

    def test_a_row_counts_a_run_only_when_every_clause_passes(self):
        """A18: three runs each failing one different Azil clause fail the line."""
        runs = {0: dict(mech={"azil_shard_hits": 1}), 1: dict(mech={"azil_grip_interrupts": 0}),
                2: dict(mech={"azil_well_streak_s_max": 4})}
        self.assertEqual(g7(runs).verdict, "fail")

    def test_below_the_floor_a_clean_reading_is_unread_and_a_hit_fails(self):
        """R7: no charge cast means no charge reading; a hit still fails."""
        quiet = every_index(dict(mech={"corb_charges": 0}), (0, 1, 2))
        gate = g7(quiet)
        self.assertEqual(gate.verdict, "no data")
        self.assertIn("run 1", gate.detail)
        hit = every_index(dict(mech={"corb_charges": 0, "corb_charge_hits": 1}), (0, 1, 2))
        self.assertEqual(g7(hit).verdict, "fail")

    def test_each_floor(self):
        """As TJS's A14: one run below a floor with a clean reading leaves the bar no data, that run named."""
        for floor in ("corb_charges", "slab_fissures", "slab_sandblasts", "ozr_shatters", "ozr_slams", "azil_grips",
                      "azil_shards", "azil_wells"):
            with self.subTest(floor=floor):
                gate = g7({0: dict(mech={floor: 0})})
                self.assertEqual(gate.verdict, "no data")
                self.assertIn("run 1", gate.detail)

    def test_a_run_without_the_kill_counts_against_its_row(self):
        self.assertEqual(g7(every_index(ended("ozruk"), (0, 1))).verdict, "pass")
        self.assertEqual(g7(every_index(ended("ozruk"), (0, 1, 2))).verdict, "fail")

    def test_a_known_fail_beats_an_unread_run(self):
        runs = {**every_index(dict(mech={"ozr_shatter_hits": 2}), (0, 1, 2)), 3: dict(mech=False)}
        self.assertEqual(g7(runs).verdict, "fail")


class MillhouseTest(unittest.TestCase):
    """C1: in every run Corborus's intro moves the event, and 10 s later Millhouse and every member of formations
    5403002 and 5403075 are gone; zero party kills of the last group. No intro `moved` fails (P5)."""

    def test_good_runs_pass(self):
        self.assertEqual(verdict_of("C1"), "pass")

    def test_a_run_with_no_intro_moved_fails_never_no_data(self):
        """P5 (PM 2026-12-23)."""
        intros = tuple(i for i in INTROS if "intro=corborus step=moved" not in i)
        self.assertEqual(verdict_of("C1", a=set_a(replace={6: dict(intros=intros)})), "fail")

    def test_millhouse_gone_and_no_party_kill_of_the_last_group(self):
        self.assertEqual(verdict_of("C1", a=set_a(replace={0: dict(mech={"last_group_party_kills": 1})})), "fail")

    def test_every_member_gone_within_10_s_by_the_gone_lines(self):
        """PM 2026-12-23 (#733): a despawn is an event (R10), so C1 reads dojo_sc_gone, never the 10 s sample."""
        for guid in (5403001, 5403003, 5403083):
            with self.subTest(guid=guid):
                late = tuple(gone(g, 10001 if g == guid else 3000) for g in GONE)
                runs = set_a(replace={0: dict(gones=late, mech={"millhouse_gone_10s": 0})})
                self.assertEqual(verdict_of("C1", a=runs), "fail")
        self.assertEqual(verdict_of("C1", a=set_a(gones=tuple(gone(g, 10000) for g in GONE))), "pass")

    def test_a_missing_gone_line_counts_as_not_gone(self):
        for guid in (5403001, 5403006, 5403079):
            with self.subTest(guid=guid):
                some = tuple(gone(g) for g in GONE if g != guid)
                runs = set_a(replace={0: dict(gones=some, mech={"millhouse_gone_10s": 0})})
                self.assertEqual(verdict_of("C1", a=runs), "fail")

    def test_gone_before_the_intro_counts_and_a_second_gone_line_keeps_the_first(self):
        early = tuple(gone(g, -500 if g == 5403001 else 3000) for g in GONE)
        self.assertEqual(verdict_of("C1", a=set_a(gones=early)), "pass")
        self.assertEqual(verdict_of("C1", a=set_a(gones=GONES + (gone(5403001, 20000),))), "pass")

    def test_a_gone_line_names_only_millhouse_and_the_two_formations(self):
        for extra in (gone(5403001, entry=43430), "dojo_sc_gone entry=43430 guid=5403004 ms=3000"):
            with self.subTest(extra=extra):
                gate = judged(a=set_a(replace={4: dict(gones=GONES + (extra,))}))["C1"]
                self.assertEqual(gate.verdict, "no data")
                self.assertIn("run 5", gate.detail)

    def test_the_gone_members_are_the_staged_rows(self):
        self.assertEqual(stonecore.GONE_MS, 10000)
        self.assertEqual(dict(stonecore.GONE_EXPECTED), GONE)

    def test_a_stalled_hook_76_is_named(self):
        """R11: dc's `hook 76 fired` with no `hook 76 done` by the run's close."""
        gate = judged(a=set_a(replace={2: dict(dc=DC_LINES[:1] + DC_LINES[2:])}))["C1"]
        self.assertIn("run 3: stall=hook76", gate.detail)


class IntroOrderTest(unittest.TestCase):
    """C2: in every run Corborus's intro comes before Slabhide's, read from the dojo_sc_intro event lines (R10)."""

    def test_a_slabhide_intro_before_corborus_s_fails(self):
        """Task 9 step 1."""
        early = (intro("slabhide", "sent", 50000, 0), intro("slabhide", "moved", 50400, 2)) + INTROS[:3]
        runs = set_a(replace={1: dict(intros=early, mech={"intro_order_ok": 0})})
        self.assertEqual(verdict_of("C2", a=runs), "fail")

    def test_the_event_lines_decide_never_the_mech_flag(self):
        """R10: a mech flag that disagrees with the intro lines cannot hide the order the lines show."""
        early = (intro("slabhide", "sent", 50000, 0), intro("slabhide", "moved", 50400, 2)) + INTROS[:3]
        self.assertEqual(verdict_of("C2", a=set_a(replace={1: dict(intros=early)})), "fail")

    def test_a_stalled_hook_77_is_named(self):
        gate = judged(a=set_a(replace={5: dict(dc=DC_LINES[:3])}))["C2"]
        self.assertIn("run 6: stall=hook77", gate.detail)


class FlagDisagreementTest(unittest.TestCase):
    """PM 2026-12-23 (#733): a mech flag that disagrees with the run's dojo_sc_intro lines makes that mech line
    unusable, its run unread and named in every gate that reads it, while C1 and C2 read the event lines themselves.
    The disagreement only ever makes a verdict stricter: it never turns a fail into no data."""

    MECH_GATES = ("G7", "C4", "C5", "C9", "C10")
    EARLY = (intro("slabhide", "sent", 50000, 0), intro("slabhide", "moved", 50400, 2)) + INTROS[:3]

    def unread_in_mech_gates(self, got, run, field):
        for name in self.MECH_GATES:
            with self.subTest(gate=name):
                self.assertEqual(got[name].verdict, "no data")
                self.assertIn(f"run {run}", got[name].detail)
                self.assertIn(field, got[name].detail)

    def test_the_wrong_order_with_the_flag_set_fails_c2(self):
        got = judged(a=set_a(replace={1: dict(intros=self.EARLY, mech={"intro_order_ok": 1})}))
        self.assertEqual(got["C2"].verdict, "fail")
        self.unread_in_mech_gates(got, 2, "intro_order_ok")

    def test_millhouse_gone_set_with_no_move_of_corborus_s_intro_fails_c1(self):
        """No event line reports Millhouse at 10 s (the flag is that sample, as ruled): the lines' side of C1 is
        Corborus's intro `moved`. Without it, the flag claiming him gone disagrees, and C1 fails (P5)."""
        intros = tuple(i for i in INTROS if "intro=corborus step=moved" not in i)
        got = judged(a=set_a(replace={6: dict(intros=intros, mech={"intro_order_ok": 0, "millhouse_gone_10s": 1})}))
        self.assertEqual(got["C1"].verdict, "fail")
        self.unread_in_mech_gates(got, 7, "millhouse_gone_10s")

    def test_the_flag_against_the_gone_lines_is_a_disagreement(self):
        """PM 2026-12-23 (#733): millhouse_gone_10s stays as the sample's cross-check of the gone lines."""
        late = tuple(gone(g, 10001 if g == 5403001 else 3000) for g in GONE)
        got = judged(a=set_a(replace={2: dict(gones=late, mech={"millhouse_gone_10s": 1})}))
        self.assertEqual(got["C1"].verdict, "fail")
        self.unread_in_mech_gates(got, 3, "millhouse_gone_10s")
        got = judged(a=set_a(replace={2: dict(mech={"millhouse_gone_10s": 0})}))
        self.assertEqual(got["C1"].verdict, "no data")
        self.unread_in_mech_gates(got, 3, "millhouse_gone_10s")

    def test_the_disagreement_never_turns_a_fail_into_no_data(self):
        for name, over in (("G7", {"corb_submerges": 0}), ("C1", {"last_group_party_kills": 1}),
                           ("C5", {"summons_alive_5s_azil": 1}),
                           ("C9", {"azil_evades": 1}), ("C10", {"azil_p3_melee_hits": 0})):
            with self.subTest(gate=name):
                runs = set_a(replace={1: dict(intros=self.EARLY, mech={"intro_order_ok": 1} | over)})
                gate = judged(a=runs)[name]
                self.assertEqual(gate.verdict, "fail")
                self.assertIn("run 2", gate.detail)

    def test_a_disagreeing_run_counts_toward_a_known_fail_of_a_ratio_or_a_clear_count(self):
        wipe = dict(mech={"fol_wipe": 1, "fol_deaths": 5})
        runs = set_a(replace={0: wipe, 1: dict(intros=self.EARLY, mech={"intro_order_ok": 1, "fol_wipe": 1,
                                                                         "fol_deaths": 5})})
        self.assertEqual(verdict_of("C4", a=runs), "fail")
        runs = set_a(replace={0: dict(skip=("azil",)), 1: dict(intros=self.EARLY, mech={"intro_order_ok": 1},
                                                               duration=3001)})
        self.assertEqual(verdict_of("G2", a=runs), "fail")

    def test_the_disagreement_never_makes_a_pass(self):
        runs = set_a(replace={1: dict(intros=self.EARLY, mech={"intro_order_ok": 1})})
        got = judged(a=runs)
        self.assertEqual(got["G2"].verdict, "no data")
        self.assertEqual(got["C1"].verdict, "no data")


class WallsTest(unittest.TestCase):
    """C3: every Slabhide kill, both rock walls 204381 closed by 6 s after her engage and open within 2 s after her
    done, read from their dojo_sc_door event lines in the kill pull (PM 2026-12-23, #733, R10). A missing line is not
    closed or not open. walls_closed_ms and walls_open_after_ms stay as the cross-check under the stricter-only
    rule."""

    KILL = KILL_MS["slabhide"]

    def walls(self, closed=(4000, 4000), opened=(800, 800), pull=1):
        return tuple(door(w, "closed", c, pull) for w, c in zip(WALLS, closed) if c is not None) + \
            tuple(door(w, "open", self.KILL + o, pull) for w, o in zip(WALLS, opened) if o is not None)

    def test_good_runs_pass(self):
        self.assertEqual(verdict_of("C3"), "pass")

    def test_each_wall_closed_by_6_s_after_engage(self):
        self.assertEqual(verdict_of("C3", a=set_a(doors=self.walls(closed=(6000, 6000)))), "pass")
        for closed in ((6001, 4000), (4000, 6001)):
            with self.subTest(closed=closed):
                runs = set_a(replace={0: dict(doors=self.walls(closed=closed), mech={"walls_closed_ms": 6001})})
                self.assertEqual(verdict_of("C3", a=runs), "fail")

    def test_each_wall_open_within_2_s_after_done(self):
        self.assertEqual(verdict_of("C3", a=set_a(doors=self.walls(opened=(0, 2000)))), "pass")
        for opened in ((2001, 800), (800, 2001)):
            with self.subTest(opened=opened):
                runs = set_a(replace={0: dict(doors=self.walls(opened=opened), mech={"walls_open_after_ms": 2001})})
                self.assertEqual(verdict_of("C3", a=runs), "fail")

    def test_a_missing_line_is_not_closed_or_not_open(self):
        for over, field in ((dict(closed=(4000, None)), "walls_closed_ms"),
                            (dict(opened=(None, 800)), "walls_open_after_ms")):
            with self.subTest(over=over):
                runs = set_a(replace={3: dict(doors=self.walls(**over), mech={field: 999999})})
                self.assertEqual(verdict_of("C3", a=runs), "fail")

    def test_an_open_before_the_done_is_not_the_open_after_it(self):
        early = self.walls() + (door(5403003, "open", 9000),)
        self.assertEqual(verdict_of("C3", a=set_a(doors=early)), "pass")
        runs = set_a(replace={0: dict(doors=self.walls(opened=(None, 800)) + (door(5403003, "open", 9000),),
                                      mech={"walls_open_after_ms": 999999})})
        self.assertEqual(verdict_of("C3", a=runs), "fail")

    def test_only_the_kill_pull_s_lines_count(self):
        wiped = tuple(door(w, "closed", 9000, 1) for w in WALLS) + tuple(door(w, "open", 99000, 1) for w in WALLS)
        runs = set_a(wipes=("slabhide",), doors=wiped + self.walls(pull=2))
        self.assertEqual(verdict_of("C3", a=runs), "pass")
        runs = set_a(replace={0: dict(wipes=("slabhide",), doors=self.walls(pull=1),
                                      mech={"walls_closed_ms": 999999, "walls_open_after_ms": 999999})})
        self.assertEqual(verdict_of("C3", a=runs), "fail")

    def test_a_change_before_her_first_engage_is_read_as_no_pull(self):
        loaded = tuple(door(w, "open", "na", pull=0) for w in WALLS)
        self.assertEqual(verdict_of("C3", a=set_a(doors=loaded + self.walls())), "pass")

    def test_a_door_line_names_only_the_two_walls_and_its_pull_s_time(self):
        for extra in (door(5403003, "closed", 4000, entry=207343), "dojo_sc_door entry=204381 guid=5403002 pull=1 "
                      "state=closed ms=4000", door(5403003, "open", "na", pull=1), door(5403003, "open", 5, pull=0)):
            with self.subTest(extra=extra):
                gate = judged(a=set_a(replace={4: dict(doors=self.walls() + (extra,))}))["C3"]
                self.assertEqual(gate.verdict, "no data")
                self.assertIn("run 5", gate.detail)

    def test_the_walls_are_the_staged_rows(self):
        self.assertEqual((stonecore.WALLS_CLOSED_MS, stonecore.WALLS_OPEN_MS), (6000, 2000))
        self.assertEqual(dict(stonecore.WALLS_EXPECTED), WALLS)

    def test_the_event_lines_decide_never_the_mech_fields(self):
        late = set_a(replace={0: dict(doors=self.walls(closed=(7000, 4000)))})
        self.assertEqual(verdict_of("C3", a=late), "fail")
        self.assertEqual(verdict_of("C3", a=set_a(replace={0: dict(mech={"walls_open_after_ms": 2001})})), "pass")

    def test_the_fields_against_the_door_lines_are_a_disagreement(self):
        for run, over in ((dict(doors=self.walls(closed=(7000, 4000))), "walls_closed_ms"),
                          (dict(mech={"walls_closed_ms": 6001}), "walls_closed_ms"),
                          (dict(doors=self.walls(opened=(800, 2500))), "walls_open_after_ms"),
                          (dict(mech={"walls_open_after_ms": 2001}), "walls_open_after_ms")):
            with self.subTest(run=run):
                got = judged(a=set_a(replace={2: run}))
                for name in FlagDisagreementTest.MECH_GATES:
                    self.assertEqual(got[name].verdict, "no data")
                    self.assertIn("run 3", got[name].detail)
                    self.assertIn(over, got[name].detail)

    def test_the_disagreement_never_turns_a_fail_into_no_data(self):
        runs = set_a(replace={1: dict(doors=self.walls(closed=(7000, 4000)), mech={"corb_submerges": 0})})
        got = judged(a=runs)
        self.assertEqual((got["G7"].verdict, got["C3"].verdict), ("fail", "fail"))
        self.assertIn("run 2", got["G7"].detail)


class FollowersTest(unittest.TestCase):
    """C4: the follower pack's pull, from the first follower engaged to the last dead (event lines): median deaths at
    most 1, and no wipe in at least 9 of 10. A run with no follower engaged is no data for C4, never a pass (P3)."""

    def test_a_follower_pack_wipe_in_two_of_ten_fails(self):
        """Task 9 step 1."""
        self.assertEqual(verdict_of("C4", a=set_a(replace={0: dict(mech={"fol_wipe": 1, "fol_deaths": 5})})),
                         "pass")
        runs = set_a(replace=every_index(dict(mech={"fol_wipe": 1, "fol_deaths": 5}), (0, 1)))
        self.assertEqual(verdict_of("C4", a=runs), "fail")

    def test_median_deaths_at_most_one(self):
        self.assertEqual(verdict_of("C4", a=set_a(mech={"fol_deaths": 1})), "pass")
        self.assertEqual(verdict_of("C4", a=set_a(mech={"fol_deaths": 2})), "fail")

    def test_a_run_with_no_follower_engaged_is_no_data_never_a_pass(self):
        """P3 (PM 2026-12-23)."""
        quiet = dict(mech={"fol_engaged": 0, "fol_deaths": "na", "fol_wipe": "na"})
        gate = judged(a=set_a(replace={3: quiet}))["C4"]
        self.assertEqual(gate.verdict, "no data")
        self.assertIn("run 4", gate.detail)

    def test_the_wipe_count_fails_beside_a_run_with_no_follower(self):
        quiet = dict(mech={"fol_engaged": 0, "fol_deaths": "na", "fol_wipe": "na"})
        runs = set_a(replace={**every_index(dict(mech={"fol_wipe": 1, "fol_deaths": 5}), (0, 1)), 2: quiet})
        self.assertEqual(verdict_of("C4", a=runs), "fail")

    def test_follower_fields_are_na_exactly_when_none_was_engaged(self):
        """R9 for the pack's two readings."""
        bad = set_run(mech={"fol_engaged": 0})
        self.assertEqual(verdict_of("C4", a=set_a(replace={0: dict(log=bad.lines)})), "no data")
        bad = set_run(mech={"fol_deaths": "na"})
        self.assertEqual(verdict_of("C4", a=set_a(replace={0: dict(log=bad.lines)})), "no data")


class SummonsGoneTest(unittest.TestCase):
    """C5: 5 s after each boss's done, none of its summons alive (Ozruk has none)."""

    def test_each_boss_s_summons(self):
        for boss in ("corborus", "slabhide", "azil"):
            with self.subTest(boss=boss):
                field = f"summons_alive_5s_{boss}"
                self.assertEqual(verdict_of("C5", a=set_a(replace={0: dict(mech={field: 1})})), "fail")
        self.assertEqual(verdict_of("C5"), "pass")

    FLOORS = {"corborus": "corb_borers", "slabhide": "slab_stalactites", "azil": "azil_followers_max"}

    def test_a_count_of_her_followers_without_her_kill_hides_no_breach(self):
        """No observer writes that. The line contradicts itself, so its run is unread, but a fail that the line shows
        as written stays one, as on main, where the judge doesn't know this count."""
        hit = {"mech": {"corb_charge_hits": 1}}
        odd = {"skip": ("azil",), "mech": {"azil_followers_max": 12}}
        both = {"skip": ("azil",), "mech": {"azil_followers_max": 12, "corb_charge_hits": 1}}
        why = "run 3: dojo_sc_mech: azil's azil_followers_max is set in a run without its kill"
        for runs, want in (((odd,), "no data"), ((hit, hit, odd), "no data"), ((hit, hit, both), "fail")):
            got = judged(a=set_a(replace=dict(enumerate(runs, 3 - len(runs)))))["G7"]
            with self.subTest(runs=runs):
                self.assertEqual(got.verdict, want, got.detail)
                self.assertIn(why, got.detail)

    def test_a_line_without_the_count_of_followers_seen_alive_passes_nothing(self):
        """PM, 2026-12-25: the observer doesn't write it yet. Until it does no pass of C5 stands, a fail does, and no
        other bar asks for it."""
        for value in (None, "na", "1.5"):
            lost = dict(mech={"azil_followers_max": value})
            for over, runs in (({4: lost}, "run 5"), (dict.fromkeys(range(10), lost), "run 1, run 2, ")):
                with self.subTest(value=value, runs=runs):
                    got = judged(a=set_a(replace=over))
                    self.assertEqual({name for name, bar in got.items() if bar.verdict not in ("pass", "report")},
                                     {"C5"})
                    self.assertEqual(got["C5"].verdict, "no data")
                    self.assertIn("azil_followers_max not read in azil's kill pull: " + runs, got["C5"].detail)
                    left = {**over, 6: dict(mech={**lost["mech"], "summons_alive_5s_azil": 1})}
                    self.assertEqual(verdict_of("C5", a=set_a(replace=left)), "fail")
        # A run that never killed her has none to show, and one whose line has a reading of her kill did kill her.
        for value, want in ((None, "pass"), ("na", "pass"), (0, "no data"), (12, "no data")):
            skip = dict(skip=("azil",), mech={"azil_followers_max": value})
            self.assertEqual(verdict_of("C5", a=set_a(replace={4: skip})), want, value)

    def test_a_kill_that_saw_none_of_them_is_unread_and_named(self):
        """The audit's stonecore-4 (PM 2026-12-24): none alive afterwards says nothing of a kill that saw no Rock Borer
        43917, no stalactite trigger 43159, or no Devout Follower 42428 alive. One is enough."""
        for boss, floor in self.FLOORS.items():
            with self.subTest(boss=boss):
                gate = judged(a=set_a(replace={2: dict(mech={floor: 0})}))["C5"]
                self.assertEqual(gate.verdict, "no data")
                self.assertIn("run 3", gate.detail)
                self.assertEqual(verdict_of("C5", a=set_a(replace={2: dict(mech={floor: 1})})), "pass")

    def test_a_summon_left_alive_fails_whatever_the_floors_read(self):
        """R7: below the floor a reading that breaks the bar still fails, and a known fail beats no data."""
        for boss, floor in self.FLOORS.items():
            with self.subTest(boss=boss):
                alive = {f"summons_alive_5s_{boss}": 1}
                self.assertEqual(verdict_of("C5", a=set_a(replace={0: dict(mech={floor: 0} | alive)})), "fail")
                self.assertEqual(verdict_of("C5", a=set_a(replace={0: dict(mech={floor: 0}), 1: dict(mech=alive)})),
                                 "fail")
        runs = set_a(replace={0: dict(mech={"corb_borers": 0}), 1: dict(mech={"summons_alive_5s_azil": 2})})
        self.assertEqual(verdict_of("C5", a=runs), "fail")

    def test_a_run_without_the_kill_needs_no_floor(self):
        for boss in self.FLOORS:
            with self.subTest(boss=boss):
                self.assertEqual(verdict_of("C5", a=set_a(replace={0: ended(boss)})), "pass")


class FlatAmountsTest(unittest.TestCase):
    def test_gravity_well_hits_are_reported_never_judged(self):
        gate = judged()["C6"]
        self.assertEqual(gate.verdict, "report")
        self.assertIn("4.00", gate.detail)
        self.assertEqual(judged(a=set_a(hits=()))["C6"].verdict, "report")


class HitSpellsTest(unittest.TestCase):
    def test_a_shard_s_hit_is_its_damage_never_its_missile(self):
        """The audit's stonecore-1 (PM 2026-12-24): 79014 launches a Seismic Shard and does no damage; 79021 does. A hit
        line names the damage; one of the missile is out of contract, its run unread."""
        self.assertIn(79021, stonecore.HIT_SPELLS)
        self.assertNotIn(79014, stonecore.HIT_SPELLS)
        line = "dojo_sc_hit spell={} victim=5 role=dps src=42355 ms=50000 pct=50.00 dist=0.00"
        for spell, unread in ((79021, False), (79014, True)):
            with self.subTest(spell=spell):
                detail = judged(a=set_a(replace={3: dict(hits=(*HITS, line.format(spell)))}))["C6"].detail
                self.assertEqual("run 4: dojo_sc_hit: a spell the contract does not name" in detail, unread, detail)


def c8(**kw):
    return judged(**kw)["C8"]


class LootTest(unittest.TestCase):
    """C8, every kill in sets A and B: Corborus, Slabhide and Ozruk each exactly 1 item from their pre-registered list,
    Azil exactly 2 from hers, each id installed; no dropped id ever; elite trash gold within 1,673-11,712 copper."""

    def test_good_loot_passes(self):
        self.assertEqual(c8().verdict, "pass")

    def test_ozruk_with_none_or_two_items_fails(self):
        """Task 9 step 1."""
        self.assertEqual(c8(a=set_a(replace={0: dict(loot={"ozruk": ""})})).verdict, "fail")
        self.assertEqual(c8(a=set_a(replace={0: dict(loot={"ozruk": "55802,55803"})})).verdict, "fail")

    def test_azil_with_one_item_fails(self):
        self.assertEqual(c8(a=set_a(replace={0: dict(loot={"azil": "55812"})})).verdict, "fail")

    def test_an_item_from_another_list_fails(self):
        self.assertEqual(c8(a=set_a(replace={0: dict(loot={"corborus": "55797"})})).verdict, "fail")

    def test_a_dropped_id_fails(self):
        """Task 9 step 1: 63043, the mount, among them."""
        for dropped in stonecore.DROPPED:
            with self.subTest(dropped=dropped):
                self.assertEqual(c8(a=set_a(replace={0: dict(loot={"slabhide": f"55797,{dropped}"})})).verdict,
                                 "fail")
                golds = (f"dojo_sc_gold entry=42808 summon=0 copper=5000 items=33470,{dropped}",)
                self.assertEqual(c8(a=set_a(replace={0: dict(golds=golds)})).verdict, "fail")

    def test_elite_gold_within_its_band(self):
        """The PM's correction of 2026-12-23, before data: the band is ToT's, which is BRC's 1,673-11,712 ("as in Forge
        of Souls"), never the misquoted 10,000-15,000. Both edges pass, one copper outside either fails."""
        for copper, verdict in ((1672, "fail"), (1673, "pass"), (11712, "pass"), (11713, "fail"), (9999, "pass"),
                                (15000, "fail")):
            with self.subTest(copper=copper):
                golds = (f"dojo_sc_gold entry=42808 summon=0 copper={copper} items=",)
                self.assertEqual(c8(a=set_a(replace={0: dict(golds=golds)})).verdict, verdict)

    def test_an_item_not_installed_fails_and_no_item_table_is_no_data(self):
        self.assertEqual(c8(items=INSTALLED - {55812}).verdict, "fail")
        self.assertEqual(c8(items=None).verdict, "no data")

    def test_no_elite_gold_in_either_set_is_no_data_and_a_known_fail_still_fails(self):
        """Codex P2 on #733: an empty population is no data (the judge's fail-closed rule), never 0/0 passed."""
        gate = c8(a=set_a(golds=()), b=set_b(golds=()))
        self.assertEqual(gate.verdict, "no data")
        self.assertIn("no elite gold", gate.detail)
        failing = set_a(golds=(), replace={0: dict(golds=(), loot={"azil": "55812"})})
        self.assertEqual(c8(a=failing, b=set_b(golds=())).verdict, "fail")

    def test_set_a_s_runs_need_gold_lines_of_their_own(self):
        """PM, 2026-12-25: with all of set A's lost, set B's passed the bar. A run with a boss kill went through
        Millhouse's elites, so without a line of one it has lost them."""
        self.assertEqual(c8(b=set_b(golds=())).verdict, "pass")
        summon = ("dojo_sc_gold entry=43014 summon=1 copper=0 items=",)
        for golds in ((), summon):
            for runs, named in ((range(10), "run A10"), ((4,), "run A5")):
                with self.subTest(golds=golds, runs=runs):
                    gate = c8(a=set_a(replace=every_index(dict(golds=golds), runs)))
                    self.assertEqual(gate.verdict, "no data", gate.detail)
                    self.assertIn(f"{named}: boss kills and no elite gold", gate.detail)
        self.assertEqual(c8(a=set_a(golds=(), replace={0: dict(golds=(), loot={"azil": "55812"})})).verdict, "fail")
        self.assertEqual(c8(a=set_a(golds=()), items=INSTALLED - {55812}).verdict, "fail")

    def test_a_run_without_a_kill_may_have_no_gold(self):
        early = dict(golds=(), skip=BOSSES, wipes=("corborus",))
        self.assertEqual(c8(a=set_a(replace={4: early})).verdict, "pass")

    def test_no_kill_in_either_set_is_no_data(self):
        """The same rule for the kills: every pull a wipe leaves every run read with no done line, no data, never 0/0
        passed."""
        gate = c8(a=set_a(skip=BOSSES, wipes=BOSSES), b=set_b(skip=BOSSES, wipes=BOSSES))
        self.assertEqual(gate.verdict, "no data")
        self.assertIn("no kills", gate.detail)

    def test_summon_kills_are_out_of_the_gold_population_and_reported(self):
        """r1 I-6, the PM's ruling of 2026-12-23: C8's gold population is elites placed in creature rows, found before
        data. An elite summon (43014, 43159, 43743: rank 1, no gold by design, none placed in map 725) is marked
        summon=1: never in or out of the band, its loot still read for dropped ids, its count reported. The staged rows'
        other two rank-1, 0-gold entries never reach the population: 43357 (placed, but unselectable and a trigger) and
        Millhouse 43391 (placed, damage clamped, despawns), neither killed with a loot recipient (r2 N-4)."""
        imp = "dojo_sc_gold entry=43014 summon=1 copper=0 items="
        gate = c8(a=set_a(replace={0: dict(golds=GOLDS + (imp,))}))
        self.assertEqual(gate.verdict, "pass")
        self.assertIn("summon kills set aside 1", gate.detail)
        self.assertIn("summon kills set aside 0", c8().detail)
        alone = c8(a=set_a(golds=(imp,)), b=set_b(golds=()))
        self.assertEqual(alone.verdict, "no data")  # summons alone are no population
        self.assertIn("no elite gold", alone.detail)
        dropped = f"dojo_sc_gold entry=43014 summon=1 copper=0 items={next(iter(stonecore.DROPPED))}"
        self.assertEqual(c8(a=set_a(replace={0: dict(golds=GOLDS + (dropped,))})).verdict, "fail")

    def test_set_b_s_kills_are_judged_too(self):
        runs = set_b()
        runs[2] = set_run(level=82, loot={"azil": "55812"})
        self.assertEqual(c8(b=runs).verdict, "fail")

    def test_the_lists_are_task_3_s_batch(self):
        """P7: pinned from main's T5 batch, none written from a run's drops."""
        batch = json.loads(ITEMS.read_text(encoding="utf-8"))
        self.assertEqual(batch["map"], stonecore.MAP)
        entries = {43438: "corborus", 43214: "slabhide", 42188: "ozruk", 42333: "azil"}
        got = {entries[b["entry"]]: tuple(i["id"] for i in b["items"]) for b in batch["bosses"]}
        drops = {entries[b["entry"]]: b["drops"] for b in batch["bosses"]}
        self.assertEqual(stonecore.LOOT, got)
        self.assertEqual(stonecore.LOOT, LOOT)
        self.assertEqual(stonecore.DROPS, drops)
        self.assertEqual(stonecore.DROPPED, (52325, 52506, 55822, 58256, 58268, 68197, 68198, 63043))
        self.assertEqual(stonecore.GOLD_RANGE, (1673, 11712))


class AzilTest(unittest.TestCase):
    def test_an_azil_evade_in_a_kill_pull_fails_c9(self):
        """Task 9 step 1."""
        self.assertEqual(verdict_of("C9"), "pass")
        self.assertEqual(verdict_of("C9", a=set_a(replace={7: dict(mech={"azil_evades": 1})})), "fail")

    def test_an_azil_evade_fails_c9_in_a_run_that_never_killed_her(self):
        """The audit's stonecore-3 (PM 2026-12-24): she evades as her pull ends, so the evade is the run's and not a
        kill pull's. One counts whether or not a kill follows."""
        for over in (dict(skip=("azil",)), dict(skip=("azil",), wipes=("azil",)), dict(wipes=("azil",))):
            with self.subTest(**over):
                runs = set_a(replace={7: dict(mech={"azil_evades": 1}, **over)})
                self.assertEqual(verdict_of("C9", a=runs), "fail")
        self.assertEqual(verdict_of("C9", a=set_a(skip=("azil",), mech={"azil_evades": 1})), "fail")

    def test_c9_takes_both_stimuli_s_readings(self):
        """S9 proves that the count can rise, so ten clean kills pass with it and are no data without it; an evade at
        S8's wipe is Azil's and fails C9 whatever else is missing."""
        quiet = {k: f(mech={"azil_evades": 0}) for k, f in (("a", set_a), ("b", set_b), ("c", clear_83))}
        for stimuli, want in (({}, "pass"), ({"azil-evade": [azil_evade(evades=0)]}, "no data"),
                              ({"azil-evade": []}, "no data"), ({"azil-wipe": [azil_wipe(evades="na")]}, "no data"),
                              ({"azil-wipe": [azil_wipe(evades=1)]}, "fail"),
                              ({"azil-wipe": [azil_wipe(evades=1)], "azil-evade": []}, "fail")):
            with self.subTest(stimuli=stimuli):
                gate = judged(**quiet, stimuli=clean() | stimuli)["C9"]
                self.assertEqual(gate.verdict, want, gate.detail)
        evaded = quiet | {"a": set_a(mech={"azil_evades": 0}, replace={7: dict(mech={"azil_evades": 1})})}
        self.assertEqual(verdict_of("C9", **evaded, stimuli=clean() | {"azil-evade": []}), "fail")

    def test_a_run_that_never_killed_her_and_saw_no_evade_leaves_c9_alone(self):
        self.assertEqual(verdict_of("C9", a=set_a(replace={7: dict(skip=("azil",), wipes=("azil",))})), "pass")
        self.assertEqual(verdict_of("C9", a=set_a(skip=("azil",))), "no data")  # nor is it a pass on its own

    def test_an_azil_kill_without_a_phase_3_melee_hit_fails_c10(self):
        """Task 9 step 1."""
        self.assertEqual(verdict_of("C10"), "pass")
        self.assertEqual(verdict_of("C10", a=set_a(replace={7: dict(mech={"azil_p3_melee_hits": 0})})), "fail")

    def test_a_kill_without_its_landing_is_unread_and_named(self):
        """P8 and R9: azil_land_ms na in a run that killed her."""
        gate = judged(a=set_a(replace={4: dict(mech={"azil_land_ms": "na"})}))["C10"]
        self.assertEqual(gate.verdict, "no data")
        self.assertIn("run 5", gate.detail)
        self.assertIn("azil_land_ms", gate.detail)


class LateFightFloorTest(unittest.TestCase):
    """Rule E of the gate audit (PM 2026-12-24): a bar over every kill leaves out a run that never got there, and needs
    the kill in at least 9 of set A's 10, each of them meeting the bar. Under 9 it reads no data; a run that breaks the
    bar still fails (R7)."""

    NO_WALLS = dict(doors=(), mech={"walls_closed_ms": 999999, "walls_open_after_ms": 999999})
    BARS = (("G7", "corborus", dict(mech={"corb_submerges": 0})), ("G7", "slabhide", dict(mech={"slab_air": 0})),
            ("C3", "slabhide", NO_WALLS),
            *(("C5", b, dict(mech={f"summons_alive_5s_{b}": 1})) for b in ("corborus", "slabhide", "azil")),
            *(("C8", b, dict(loot={b: ""})) for b in BOSSES),
            ("C9", "azil", dict(mech={"azil_evades": 1})), ("C10", "azil", dict(mech={"azil_p3_melee_hits": 0})))

    def test_nine_kills_that_meet_the_bar_pass(self):
        """The tenth run's lines and record say that it ended before his kill. One that went on past him lost his
        lines, whatever its mask says (PM, 2026-12-30)."""
        for name, boss, _ in self.BARS:
            with self.subTest(name=name, boss=boss):
                self.assertEqual(verdict_of(name, a=set_a(replace={4: ended(boss)})), "pass")
                on = "pass" if boss == BOSSES[-1] else "no data"
                self.assertEqual(verdict_of(name, a=set_a(replace={4: dict(skip=(boss,))})), on)

    def test_eight_kills_read_no_data_and_the_verdict_says_how_many(self):
        for name, boss, _ in self.BARS:
            with self.subTest(name=name, boss=boss):
                gate = judged(a=set_a(replace=every_index(dict(skip=(boss,)), (0, 1))))[name]
                self.assertEqual(gate.verdict, "no data")
                self.assertIn(f"{boss}'s kill in 8/10 of set A (needs 9)", gate.detail)

    def test_a_run_that_breaks_the_bar_fails_with_eight_kills_or_fewer(self):
        for name, boss, broken in self.BARS:
            with self.subTest(name=name, boss=boss):
                for without in ((0, 1), range(9)):
                    runs = set_a(replace=every_index(dict(skip=(boss,)), without) | {9: broken})
                    self.assertEqual(verdict_of(name, a=runs), "fail")

    def test_a_kill_only_the_mask_still_names_is_unread_never_a_boss_not_reached(self):
        """Rule E (owner, 2026-12-24): a run whose lines for a boss are lost did get there. C3 and C8 read no mech line,
        so they ask its mask; a breach still fails beside such a run."""
        def without(boss):
            return dict(log=[line for line in run_lines() if f"boss={boss}" not in line
                             and not (boss == "slabhide" and line.startswith("dojo_sc_door"))])
        for name, bosses in (("C3", ("slabhide",)), ("C8", BOSSES)):
            for boss in bosses:
                with self.subTest(name=name, boss=boss):
                    gate = judged(a=set_a(replace={4: without(boss)}))[name]
                    self.assertEqual(gate.verdict, "no data")
                    self.assertIn(f"5: the mask names {boss}'s kill, its lines are lost", gate.detail)
                    broken = self.NO_WALLS if name == "C3" else dict(loot={"azil": "55812"} if boss != "azil" else
                                                                     {"corborus": ""})
                    self.assertEqual(verdict_of(name, a=set_a(replace={4: without(boss), 9: broken})), "fail")
        for boss in BOSSES:
            b = set_b()
            b[2] = set_run(level=82, **without(boss))
            self.assertEqual(verdict_of("C8", b=b), "no data", boss)

    def test_without_its_mask_a_run_may_have_lost_a_boss_s_lines(self):
        """Without a readable done mask nothing tells a loss from a boss not reached, so the run is unread for every
        boss without a done line."""
        for name, skip in (("C3", ("slabhide", "ozruk", "azil")), ("C8", ("azil",))):
            for mech in (False, {"done_mask": "x"}):
                with self.subTest(name=name, mech=mech):
                    gate = judged(a=set_a(replace={4: dict(skip=skip, mech=mech)}))[name]
                    self.assertEqual(gate.verdict, "no data", gate.detail)
                    self.assertIn(f"5: no done mask tells whether {skip[0]} was killed", gate.detail)
                    self.assertEqual(verdict_of(name, a=set_a(replace={4: dict(mech=mech)})), "pass")

    def test_a_crashed_run_has_no_line_and_leaves_these_bars_no_data(self):
        """It is a failed run, not a missing one, only for G2 and G3."""
        got = judged(a=set_a(replace={4: CRASHED}))
        self.assertEqual({name: got[name].verdict for name in ("G2", "G7", "C3", "C5", "C8", "C9", "C10")},
                         {"G2": "pass", **dict.fromkeys(("G7", "C3", "C5", "C8", "C9", "C10"), "no data")})

    def test_set_b_has_no_floor(self):
        """C8 alone reads set B's kills, and G3 lets two of its five runs stop early."""
        for boss in BOSSES:
            with self.subTest(boss=boss):
                self.assertEqual(verdict_of("C8", b=set_b(skip=(boss,))), "pass")


def hit(spell, role="dps", ms=50000):
    return f"dojo_sc_hit spell={spell} victim=5 role={role} src=42355 ms={ms} pct=50.00 dist=0.00"


class FloorsTest(unittest.TestCase):
    """Gate rule H (2026-12-24): a bar that passes on a 0 shows that the count behind it does count."""
    SPELLS = {81828: "corb_charge_hits", 80800: "slab_fissure_hits", 80807: "slab_sandblast_nontank_hits",
              78807: "ozr_shatter_hits", 78903: "ozr_slam_nontank_hits", 79021: "azil_shard_hits",
              79249: "azil_well_streak_s_max"}
    BUILD = {**dict.fromkeys(SPELLS.values(), "G7"), "fol_deaths": "C4", "azil_evades": "C9"}
    LABEL = {count: f"{count} never above 0 in this build" for count in BUILD}

    def zero(self, count):
        """Every run with this count at 0 and without a hit line, and the other counts as they are. S9 shows Azil's
        evades, so without them it saw none either."""
        kw = dict(mech={count: 0}, hits=() if count == "azil_well_streak_s_max" else HITS)
        s9 = {"azil-evade": [azil_evade(evades=0)]} if count == "azil_evades" else {}
        return {"a": set_a(**kw), "b": set_b(**kw), "c": clear_83(**kw), "stimuli": clean() | s9}

    def test_a_count_never_above_0_in_the_build_leaves_its_bar_without_data(self):
        for count, name in self.BUILD.items():
            with self.subTest(count=count):
                bars = judged(**self.zero(count))
                self.assertEqual(bars[name].verdict, "no data", bars[name].detail)
                self.assertIn(self.LABEL[count], bars[name].detail)
                self.assertEqual({k for k, bar in bars.items() if bar.verdict not in ("pass", "report")}, {name})

    def test_nothing_that_the_observer_counts_is_the_first_set_s_reading(self):
        """The audit's S1: every hit count at 0 and no hit line at all, which is also what a dead hook writes."""
        dead = dict(mech=dict.fromkeys(self.SPELLS.values(), 0), hits=())
        gate = judged(a=set_a(**dead), b=set_b(**dead), c=clear_83(**dead))["G7"]
        self.assertEqual(gate.verdict, "no data")
        for count in self.SPELLS.values():
            self.assertIn(self.LABEL[count], gate.detail)

    def test_one_line_of_the_build_above_0_is_enough_wherever_it_stands(self):
        """But for C9: S9 is a reading of its own there, so an evade in another run doesn't stand in for it."""
        for count, name in self.BUILD.items():
            for where in ("a", "b", "c", "stimuli"):
                with self.subTest(count=count, where=where):
                    kw = self.zero(count)
                    if where == "stimuli":
                        kw["stimuli"] |= {"wipe": [*clean()["wipe"], mech_line({**MECH, count: 1})]}
                    else:
                        kw[where][0] = (clear_83(mech={count: 1})[0] if where == "c" else
                                        set_run(level={"a": 84, "b": 82}[where], mech={count: 1}))
                    want = "pass" if name != "C9" else "fail" if where == "a" else "no data"
                    gate = judged(**kw)[name]
                    self.assertEqual(gate.verdict, want, gate.detail)
                    self.assertNotIn(self.LABEL[count], gate.detail)

    def test_a_hit_line_of_the_very_spell_shows_its_count(self):
        """The observer writes it where it raises the count. Another spell's says nothing: its id may be right alone."""
        for spell, count in self.SPELLS.items():
            for other in self.SPELLS:
                with self.subTest(spell=spell, other=other):
                    want = "pass" if other == spell else "no data"
                    for where, level in (("b", 82), ("stimuli", 0)):
                        kw = self.zero(count)
                        if where == "stimuli":
                            kw["stimuli"] = clean() | {"wipe": [*clean()["wipe"], hit(other)]}
                        else:
                            kw["b"][0] = set_run(level=level, mech={count: 0}, hits=(hit(other),))
                        self.assertEqual(verdict_of("G7", **kw), want)

    def test_the_tank_s_own_hit_shows_a_non_tank_s_count_once_roles_are_told_apart(self):
        """Sand Blast and Ground Slam hit the tank in every clean run, and its lines say role=tank. Beside a line with
        another role they show the spell and the role; alone, a reading that calls everybody a tank writes the same."""
        for spell in (80807, 78903):
            with self.subTest(spell=spell):
                quiet = dict(mech={self.SPELLS[spell]: 0}, hits=())
                kw = dict(a=set_a(**quiet | dict(hits=(hit(spell, "tank"),))), b=set_b(**quiet), c=clear_83(**quiet))
                self.assertEqual(verdict_of("G7", **kw), "no data")
                kw["b"][0] = set_run(level=82, **quiet | dict(hits=HITS))
                self.assertEqual(verdict_of("G7", **kw), "pass")

    def test_a_line_that_is_lost_or_cannot_be_read_shows_nothing(self):
        for count, name in self.BUILD.items():
            for gone in (False, {count: 1, "corb_charges": "x"}, {count: "x"}):
                with self.subTest(count=count, gone=gone):
                    kw = self.zero(count)
                    hits = () if count == "azil_well_streak_s_max" else HITS
                    kw["b"][0] = set_run(level=82, mech=gone, hits=hits)
                    if gone:
                        kw["stimuli"] |= {"wipe": [*clean()["wipe"], mech_line({**MECH, **gone})]}
                    self.assertEqual(verdict_of(name, **kw), "no data")
        for torn in (hit(81828).replace("role=dps", "role=x"), hit(81828).replace(" victim=5", "")):
            kw = self.zero("corb_charge_hits")
            kw["b"][0] = set_run(level=82, mech={"corb_charge_hits": 0}, hits=(torn,))
            kw["stimuli"] = clean() | {"wipe": [*clean()["wipe"], torn]}
            self.assertEqual(verdict_of("G7", **kw), "no data", torn)

    def test_a_missing_proof_never_hides_a_fail(self):
        for count, name, bad in (("corb_charge_hits", "G7", {"corb_submerges": 0}),
                                 ("azil_shard_hits", "G7", {"azil_grip_interrupts": 0}),
                                 ("azil_well_streak_s_max", "G7", {"ozr_shatter_hits": 1}),
                                 ("fol_deaths", "C4", {"fol_wipe": 1}), ("azil_evades", "C9", {"azil_evades": 2})):
            with self.subTest(count=count, bad=bad):
                kw = self.zero(count)
                kw["a"][:3] = [set_run(mech={count: 0, **bad}) for _ in range(3)]
                self.assertEqual(verdict_of(name, **kw), "fail")

    def test_a_hit_line_that_the_count_lacks_leaves_the_run_unread(self):
        """He was pulled once, so the line is from the pull that killed him."""
        for spell, count in self.SPELLS.items():
            with self.subTest(spell=spell):
                over = dict(mech={count: 0}, hits=(hit(spell),))
                gate = g7({0: over})
                self.assertEqual(gate.verdict, "no data", gate.detail)
                self.assertIn(f"run 1: a hit by {spell} that {count} lacks", gate.detail)
                broken = every_index(dict(mech={count: 3}), (3, 4, 5))
                self.assertEqual(g7({0: over} | broken).verdict, "fail")
                boss = next(b for b, fields in KILL_FIELDS.items() if count in fields)
                self.assertEqual(g7(every_index(over | dict(wipes=(boss,)), (0, 1, 2))).verdict, "pass")
        for spell in (80807, 78903):
            self.assertEqual(g7(every_index(dict(hits=(hit(spell, "tank"),)), (0, 1, 2))).verdict, "pass")

    @staticmethod
    def died(count, **over):
        """A run whose dungeon-clear record holds this many deaths, each with whom the group fought then."""
        got = set_run(**{k: v for k, v in over.items() if k not in ("entry", "boss")})
        got.record["deaths"] = [{"t": 900, "name": "b", "opponent": "x", "opponentEntry": over.get("entry", 42428),
                                 "onBoss": over.get("boss", False)} for _ in range(count)]
        return got

    def test_the_followers_deaths_have_to_hold_what_dungeon_clear_recorded(self):
        for deaths, over, want in ((1, dict(mech={"fol_deaths": 1}), "pass"), (1, {}, "no data"),
                                   (2, dict(mech={"fol_deaths": 1}), "no data"), (1, dict(entry=42696), "pass"),
                                   (1, dict(boss=True), "pass"), (1, dict(boss_deaths={"azil": 1}), "pass"),
                                   (2, dict(boss_deaths={"azil": 1}), "no data"),
                                   (5, dict(wipes=("azil",)), "pass"), (0, {}, "pass")):
            with self.subTest(deaths=deaths, over=over):
                runs = set_a()
                runs[2] = self.died(deaths, **over)
                gate = judged(a=runs)["C4"]
                self.assertEqual(gate.verdict, want, gate.detail)
                if want == "no data":
                    self.assertIn("run 3: fol_deaths lacks deaths at the followers", gate.detail)
                runs[:2] = [set_run(mech={"fol_wipe": 1, "fol_deaths": 5}) for _ in range(2)]
                self.assertEqual(verdict_of("C4", a=runs), "fail")

    def test_a_death_in_the_record_that_does_not_say_at_whom_is_unread(self):
        for row in ({}, {"opponentEntry": None, "onBoss": False}, {"opponentEntry": "42428", "onBoss": False}, "x"):
            with self.subTest(row=row):
                runs = set_a()
                runs[2] = self.died(1, entry=42696)
                self.assertEqual(judged(a=runs)["C4"].verdict, "pass")
                runs[2].record["deaths"].append(row)
                gate = judged(a=runs)["C4"]
                self.assertEqual(gate.verdict, "no data", gate.detail)
                self.assertIn("run 3: record: bad deaths", gate.detail)

    def test_a_run_in_which_slabhide_s_intro_never_moved_has_no_order_to_read(self):
        """The PM's ruling of 2026-12-25. All ten like that passed C2."""
        quiet = dict(intros=INTROS[:3], mech={"intro_order_ok": "na"})
        for runs in (range(10), (4,)):
            with self.subTest(runs=runs):
                gate = judged(a=set_a(replace=every_index(quiet, runs)))["C2"]
                self.assertEqual(gate.verdict, "no data")
                self.assertIn("run 5: Slabhide's intro never moved", gate.detail)
        early = (intro("slabhide", "sent", 50000, 0), intro("slabhide", "moved", 50400, 2)) + INTROS[:3]
        runs = set_a(replace={4: quiet, 5: dict(intros=early, mech={"intro_order_ok": 0})})
        self.assertEqual(verdict_of("C2", a=runs), "fail")

    def test_a_done_mask_that_cannot_be_true_tells_nothing(self):
        """Review r1 of #820, M8: the mask is believed only in a whole mech line that agrees with itself and names every
        boss with a done line. The run lost all of Azil's or Slabhide's lines."""
        def lost(boss, mech):
            return dict(log=[x for x in run_lines(mech=mech, doors=(), hits=()) if f"boss={boss}" not in x])
        for name, boss, denies in (("C8", "azil", 7), ("C3", "slabhide", 13)):
            none = NOT_KILLED[boss]
            for mech in ({"done_mask": denies}, {"done_mask": denies, **none, "fol_engaged": "x"},
                         {"done_mask": denies | 16, **none}, {"done_mask": 0, **none},
                         {"done_mask": denies, **none, KILL_FIELDS[boss][-1]: 0},
                         {"done_mask": denies, **none, [*none][-1]: 0},
                         {"done_mask": denies, **none, "azil_followers_max": "x"},
                         {"done_mask": denies, **none, "azil_followers_max": ""}):
                with self.subTest(name=name, mech={k: v for k, v in mech.items() if v != "na"}):
                    gate = judged(a=set_a(replace={4: lost(boss, mech)}))[name]
                    self.assertEqual(gate.verdict, "no data", gate.detail)
                    self.assertIn(f"5: no done mask tells whether {boss} was killed", gate.detail)
                    broken = dict(loot={"corborus": ""}) if name == "C8" else LateFightFloorTest.NO_WALLS
                    self.assertEqual(verdict_of(name, a=set_a(replace={4: lost(boss, mech), 9: broken})), "fail")
            # A whole mask that denies him is believed, but not against the lines of a boss behind him.
            doors = () if boss == "slabhide" else None  # the walls are hers
            log = [x for x in run_lines(mech={"done_mask": denies, **none}, doors=doors, hits=())
                   if f"boss={boss}" not in x]
            whole = {"log": log, "record": set_run(skip=(boss,)).record}
            gate = judged(a=set_a(replace={4: whole}))[name]
            self.assertEqual(gate.verdict, "pass" if boss == "azil" else "no data", gate.detail)
            if boss == "slabhide":
                self.assertIn("run 5 may not be left out: slabhide has no kill, but the run got to ozruk", gate.detail)

    def test_a_wipe_line_and_the_fight_line_s_wipe_have_to_agree(self):
        """Her wipe is the run's last pull, so no later engage stands inside an open one."""
        over = dict(skip=("azil",), wipes=("azil",))
        whole = run_lines(**over)
        self.assertEqual(verdict_of("G5", a=set_a(replace={0: over})), "pass")
        for gone in (("event=wipe",), ("result=wipe",), ("event=wipe", "result=wipe")):
            with self.subTest(gone=gone):
                log = [x for x in whole if not any(g in x for g in gone)]
                gate = judged(a=set_a(replace={0: dict(log=log)}))["G5"]
                self.assertEqual(gate.verdict, "no data", gate.detail)
                self.assertRegex(gate.detail, "run 1: azil (wiped|engaged) ")
                self.assertEqual(verdict_of("G5", a=set_a(replace={0: dict(log=log)}, deaths=3)), "fail")

    def test_members_missing_at_a_kill_have_to_be_among_its_deaths(self):
        for deaths, alive, want in ((0, 5, "pass"), (1, 4, "pass"), (0, 4, "no data"), (1, 3, "no data")):
            with self.subTest(deaths=deaths, alive=alive):
                log = [enc("azil", "done", KILL_MS["azil"], alive, deaths) if "boss=azil event=done" in x else x
                       for x in run_lines()]
                self.assertEqual(verdict_of("G5", a=set_a(replace={0: dict(log=log)})), want)

    # The counts whose 0 in every line of the build still leaves a bar's pass, and why.
    SILENT = {"last_group_party_kills": "C1: by hand, the last group's deaths in one run (silent-lines.md, S4)",
              **dict.fromkeys((f"summons_alive_5s_{b}" for b in ("corborus", "slabhide", "azil")),
                              "C5: each kill's own count of them seen says that there were some (silent-lines.md, S3)"),
              "fol_wipe": "C4: five of the deaths that fol_deaths counts",
              **dict.fromkeys(("walls_closed_ms", "walls_open_after_ms"), "C3: its door lines decide (PM, #733)"),
              "azil_land_ms": "C10: at least one hit after it",
              **dict.fromkeys(("azil_pre_engage_hits", "deadband_s", *(f"reentries_{b}" for b in BOSSES)),
                              "a watch line")}

    def test_every_count_at_0_in_the_whole_build_leaves_no_silent_pass_but_the_listed(self):
        good = {name for name, bar in judged().items() if bar.verdict == "pass"}
        for count in MECH:
            with self.subTest(count=count):
                bars = judged(**self.zero(count))
                self.assertEqual({name for name in good if bars[name].verdict != "pass"} == set(), count in self.SILENT)

    def test_every_kind_of_line_lost_in_the_whole_build_leaves_no_silent_pass(self):
        kinds = {x.split()[0] for x in run_lines()}
        self.assertEqual(kinds, {"sc_encounter", "dojo_sc_open", "dojo_sc_fight", "dojo_sc_intro", "dojo_sc_gone",
                                 "dojo_sc_door", "dojo_sc_hit", "dojo_sc_loot", "dojo_sc_gold", "dojo_sc_mech"})
        good = {name for name, bar in judged().items() if bar.verdict == "pass"}
        quiet = {"dojo_sc_open": "bounds the run's span", "dojo_sc_hit": "C6's report; its counts are shown elsewhere"}
        for kind in kinds:
            with self.subTest(kind=kind):
                a, b = set_a(), set_b()
                for r in a + b:
                    r.lines[:] = [x for x in r.lines if x.split()[0] != kind]
                bars = judged(a=a, b=b)
                self.assertEqual({name for name in good if bars[name].verdict != "pass"} == set(), kind in quiet)


class KillFieldsNaTest(unittest.TestCase):
    """R9: every kill field carries a written bit in the observer; na reads as no value. A boss with a done line has
    every kill field written, and a boss without one has them na; anything else makes the mech line unusable, its run
    unread with the field named."""

    def test_the_kill_fields_are_pinned(self):
        self.assertEqual({b: tuple(fields) for b, fields in stonecore.KILL_FIELDS.items()}, KILL_FIELDS)
        self.assertEqual([name for name, _ in stonecore.RUN_FIELDS], list(RUN_FIELDS))

    def test_a_run_without_a_boss_s_kill_reads_its_fields_na(self):
        self.assertEqual(verdict_of("C10", a=set_a(replace={0: ended("azil")})), "pass")
        self.assertEqual(verdict_of("C3", a=set_a(replace={0: ended("slabhide")})), "pass")

    def test_na_in_a_killed_boss_s_field_is_malformed_and_named(self):
        for boss, fields in KILL_FIELDS.items():
            with self.subTest(boss=boss):
                gate = judged(a=set_a(replace={8: dict(mech={fields[0]: "na"})}))["G7"]
                self.assertEqual(gate.verdict, "no data")
                self.assertIn("run 9", gate.detail)
                self.assertIn(fields[0], gate.detail)

    def test_a_field_with_a_value_and_no_kill_is_malformed(self):
        log = run_lines(skip=("ozruk",), mech={"ozr_shatters": 2})
        gate = judged(a=set_a(replace={8: dict(log=log)}))["G7"]
        self.assertEqual(gate.verdict, "no data")
        self.assertIn("ozr_shatters", gate.detail)

    def test_na_where_its_kind_does_not_allow_it_is_malformed(self):
        log = run_lines(mech={"done_mask": "na"})
        self.assertEqual(verdict_of("G2", a=set_a(replace={0: dict(log=log)})), "no data")


class ForegroundGameTest(unittest.TestCase):
    """R12: a run the foreground-game check stopped is unread and named, never judged."""

    def test_a_stopped_run_is_unread_and_named(self):
        runs = set_a(replace={2: dict(no_lines="fg_game: busy")})
        got = judged(a=runs)
        for name in ("G2", "G4", "G7", "C4"):
            with self.subTest(gate=name):
                self.assertEqual(got[name].verdict, "no data")
                self.assertIn("run 3: fg_game", got[name].detail)


class XpTest(unittest.TestCase):
    """G10, S5's clear at 83: each judged member's five-member share 30-36% of 1,738,600; a member dead or a ghost at
    a paying kill is reported, not judged; a clear with no judged member is no data."""

    def g10(self, *lines, **kw):
        return judged(c=clear_83(**kw) if not lines else [set_run(level=83, xp=list(lines))])["G10"]

    def test_inside_30_to_36_pct(self):
        self.assertEqual(stonecore.XP_RANGE, (521580, 625896))
        self.assertEqual(self.g10().verdict, "pass")
        lo, hi = stonecore.XP_RANGE
        for gained5, verdict in ((lo, "pass"), (hi, "pass"), (lo - 1, "fail"), (hi + 1, "fail")):
            with self.subTest(gained5=gained5):
                lines = [xp_line(m, gained5=gained5 if m == 1 else 560000) for m in range(1, 6)]
                self.assertEqual(self.g10(*lines).verdict, verdict)

    def test_a_member_dead_at_a_paying_kill_is_reported_not_judged(self):
        lines = [xp_line(m, gained5=100 if m == 2 else 560000, dead_kills=3 if m == 2 else 0) for m in range(1, 6)]
        self.assertEqual(self.g10(*lines).verdict, "pass")

    def test_a_clear_with_no_judged_member_is_no_data(self):
        lines = [xp_line(m, dead_kills=1) for m in range(1, 6)]
        self.assertEqual(self.g10(*lines).verdict, "no data")

    def test_a_run_that_is_not_a_clear_gives_no_reading(self):
        self.assertEqual(judged(c=[set_run(level=83, skip=("azil",), xp=[xp_line(m) for m in range(1, 6)])])["G10"]
                         .verdict, "no data")
        self.assertEqual(judged(c=[])["G10"].verdict, "no data")

    def test_a_line_at_another_level_is_malformed(self):
        lines = [xp_line(m, level=84 if m == 1 else 83) for m in range(1, 6)]
        self.assertEqual(self.g10(*lines).verdict, "no data")

    def test_a_line_without_its_member_or_paid_kills_is_damaged(self):
        """The Stonecore's lines have always named both. One without them breaks the contract: no data, beside which
        another member's share still fails (2026-12-24)."""
        for name in ("member", "paying_kills", "dead_kills"):
            whole = [xp_line(m) for m in range(1, 6)]
            whole[4] = re.sub(rf" {name}=\S+", "", whole[4])
            self.assertEqual(self.g10(*whole).verdict, "no data", name)
            whole[0] = xp_line(1, gained5=100000)
            self.assertEqual(self.g10(*whole).verdict, "fail", name)

    def test_a_breach_fails_beside_another_line_that_cannot_be_read(self):
        """Review r1 of #820, M5: whatever is torn in one member's line, another member's share still counts."""
        for over, own in ((dict(dead_kills="x"), "no data"), (dict(gained="x"), "no data"), (dict(level=84), "no data"),
                          (dict(level="x"), "no data"), (dict(gained="1 gained=1"), "no data"),
                          (dict(member="x"), "fail"), (dict(member=1), "fail"), (dict(paying_kills=""), "fail")):
            for low, want in ((None, "no data"), (2, own), (3, "fail")):
                with self.subTest(over=over, low=low):
                    lines = [xp_line(**({"member": m} | ({"gained5": 100000} if m == low else {})
                                        | (over if m == 2 else {}))) for m in range(1, 6)]
                    self.assertEqual(self.g10(*lines).verdict, want)

    def test_a_line_too_many_is_no_data(self):
        """Five good lines don't make up for it: it may be one of theirs, written twice with another number."""
        for over in ({}, dict(dead_kills="x"), dict(gained="x"), dict(level=84), dict(level="x"), dict(member="x")):
            lines = [*(xp_line(m) for m in range(1, 6)), xp_line(**({"member": 2} | over))]
            self.assertEqual(self.g10(*lines).verdict, "no data", over)

    def test_a_dead_member_s_share_that_cannot_be_read_is_no_data_too(self):
        """Nobody judges it, but its line is damaged, and a damaged line never passes."""
        for torn in ("x", "na", ""):
            lines = [xp_line(m, **({"gained5": torn, "dead_kills": 1} if m == 2 else {})) for m in range(1, 6)]
            self.assertEqual(self.g10(*lines).verdict, "no data", torn)

    def test_a_damaged_share_of_five_is_na(self):
        """Coordinator, 2026-12-24: it takes a pass away and never hides another member's fail."""
        for torn in ("x", "", "-1", "56000O", "na", None):
            with self.subTest(torn=torn):
                lines = [xp_line(m, **({"gained5": torn} if m == 2 else {})) for m in range(1, 6)]
                if torn is None:
                    lines = [line.replace(" gained5=None", "") for line in lines]
                got = self.g10(*lines)
                self.assertEqual(got.verdict, "no data")
                self.assertIn("no share of five in 1 of 5 lines", got.detail)
                self.assertEqual(self.g10(*lines[:4], xp_line(5, gained5=100000)).verdict, "fail")
                self.assertEqual(self.g10(*lines[:4], xp_line(5, gained5=100000, dead_kills=1)).verdict, "no data")

    def test_a_clear_needs_a_line_for_each_member(self):
        self.assertEqual(self.g10(*[xp_line(m) for m in range(1, 5)]).verdict, "no data")


def reentry(boss, move="follow", hazard="well", out_ms=600):
    return f"dojo_sc_reentry boss={boss} victim=12 role=dps hazard={hazard} out_ms={out_ms} move={move}"


class WatchTest(unittest.TestCase):
    """The watch lines (section 4, P1): reported, never pass or fail."""

    def test_always_a_report(self):
        self.assertEqual(verdict_of("W"), "report")
        self.assertEqual(verdict_of("W", a=set_a(replace={0: dict(mech=False)})), "report")

    def test_no_reentry_reads_none_seen_at_200_ms_never_none(self):
        """P2 (PM 2026-12-23): a count of 0 is what a 200 ms sample saw, and the report states that floor."""
        detail = judged()["W"].detail
        self.assertIn("none seen at 200 ms", detail)
        self.assertNotRegex(detail, r"re-?entr\w* none(?! seen at 200 ms)")

    def test_reentries_are_counted_with_the_move_that_took_each_back(self):
        lines = (reentry("azil", "follow"), reentry("azil", "follow"), reentry("ozruk", "tank_face", "slam"))
        runs = set_a(replace={0: dict(extra=lines, mech={"reentries_azil": 2, "reentries_ozruk": 1})})
        detail = judged(a=runs)["W"].detail
        self.assertIn("follow 2", detail)
        self.assertIn("tank_face 1", detail)

    def test_a_kill_pull_count_beyond_the_run_s_lines_is_named(self):
        """The lines cover every pull and the mech field the kill pull, so the field can never exceed the lines."""
        runs = set_a(replace={0: dict(mech={"reentries_azil": 2})})
        self.assertIn("run 1", judged(a=runs)["W"].detail)

    def test_the_dead_band_is_reported(self):
        detail = judged(a=set_a(replace={0: dict(mech={"deadband_s": "3.5"})}))["W"].detail
        self.assertIn("3.5", detail)

    def test_m1_pulls_on_the_knocked_back_group_are_counted(self):
        runs = set_a(replace={0: dict(extra=("dojo_sc_m1 entry=43430 ms=2500",))})
        self.assertIn("m1 1", judged(a=runs)["W"].detail)

    def test_hook_pairs_and_stalls_are_named(self):
        """R11 in the watch report too; a run whose dc lines were not collected is named as such."""
        runs = set_a(replace={2: dict(dc=DC_LINES[:1]), 3: dict(dc=None)})
        detail = judged(a=runs)["W"].detail
        self.assertIn("run 3: stall=hook76", detail)
        self.assertIn("run 4: no dc lines", detail)

    def test_a_run_without_dc_lines_says_why_when_the_runner_knows(self):
        runs = set_a(replace={3: dict(dc=None), 5: dict(dc=None)})
        runs[3].no_dc_lines = "no END line"
        self.assertIn("run 4: no dc lines (no END line); run 6: no dc lines;", judged(a=runs)["W"].detail)

    def test_a_damaged_hook_line_is_not_one_that_was_done(self):
        """Review of #735, M1: a hook's line behind another one counts, and one that can't be read is named."""
        fired, done, sent, moved = DC_LINES
        unread = "run 1: a hook line that can't be read"
        for damage, lines, said in (("behind another", (fired, done + sent), "run 1: stall=hook77"),
                                    ("done behind it", (fired + done, sent + moved), "every fired hook done"),
                                    ("another hook", (*DC_LINES, fired.replace("76", "78")), "every fired hook done"),
                                    ("cut", (fired, done, sent.partition(": ")[0]), unread),
                                    ("a damaged number", (fired, done, sent.replace("77", "7\ufffd")), unread),
                                    ("its end cut", (fired, done.partition(" done")[0], sent, moved),
                                     f"run 1: stall=hook76; {unread}")):
            with self.subTest(damage):
                detail = judged(a=set_a(replace={0: dict(dc=lines)}))["W"].detail
                self.assertIn(f"hooks 76 and 77: {said};", detail)

    def test_m5_is_read_from_the_first_restart(self):
        """r1 M-5 (the PM's ruling of 2026-12-23): S4 runs no dc resume, so M5 is the planned path PathGenerator gives
        from the restart to Corborus, named as such (report-only)."""
        stimuli = clean() | {"restart": [restart("corborus", planned_path_yd="512.0", near_millhouse=1),
                                         restart("slabhide")]}
        detail = judged(stimuli=stimuli)["W"].detail
        self.assertIn("planned path 512.0 yd", detail)

    def test_the_watch_lines_never_change_a_verdict(self):
        """PM 2026-12-23 (#733): W is report-only. Every watch reading at its loudest, a stalled hook among them, moves
        no gate's verdict, on a set that passes and on one that fails."""
        loud = dict(mech={"reentries_corborus": 4, "reentries_ozruk": 2, "deadband_s": "40.0",
                          "azil_pre_engage_hits": 9},
                    extra=(reentry("corborus", "set_behind", "charge"),) * 4
                    + (reentry("ozruk", "tank_face", "slam"),) * 2 + ("dojo_sc_m1 entry=43430 ms=2500",),
                    dc=DC_LINES[:1])
        stimuli = clean() | {"restart": [restart("corborus", planned_path_yd="900.0", near_millhouse=1),
                                         restart("slabhide")]}
        for base in ({}, {"kill_ms": {"slabhide": 29999}}):
            with self.subTest(base=base):
                quiet = judged(a=set_a(**base))
                noisy = judged(a=set_a(**base, **loud), stimuli=stimuli)
                self.assertEqual({n: g.verdict for n, g in noisy.items()}, {n: g.verdict for n, g in quiet.items()})
                self.assertEqual(noisy["W"].verdict, "report")

    def test_party_damage_to_azil_before_her_engage_is_reported(self):
        detail = judged(a=set_a(replace={0: dict(mech={"azil_pre_engage_hits": 4})}))["W"].detail
        self.assertIn("azil before engage 4", detail)


if __name__ == "__main__":
    unittest.main()
