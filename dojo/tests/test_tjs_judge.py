"""The Temple of the Jade Serpent gate's judge (realm/tjs.py), its stimulus part: S1-S7's lines judged against the
pre-registered bars (jade-serpent-plan.md "Pre-registered dojo gate": G7's S7 and S5 clauses, G8, G9, G11, C1's
restart clause, C2 at the restart, C4 and C8 at S5) and the Scroll's return (#696 review r1 C1, as amended by its
re-review r2 N2). No data is never a pass (R1)."""

import re
import unittest
from pathlib import Path

import dc_way
from instance_lines import told
from leeroy_dojo.realm import gates, tjs

TJS_SOURCES = (Path(__file__).resolve().parents[2] / "modules" / "mod-leeroy" / "src" / "Dungeons"
               / "TempleOfTheJadeSerpent")
POLICY = Path(__file__).resolve().parents[2] / "modules" / "mod-leeroy" / "src" / "Lib" / "LeeroyTjsPolicy.cpp"
STIM_H = Path(__file__).resolve().parents[2] / "modules" / "mod-dojo" / "src" / "Lib" / "DojoTjsStim.h"


def line(name, **fields):
    return f"dojo_tjs_stim name={name} " + " ".join(f"{k}={v}" for k, v in fields.items())


def wipe(**over):
    return line("wipe", **({"phase3": 1, "summons_left": 0, "liu_back_ms": 21000, "phase2_again": 1} | over))


def quickkill(boss, **over):
    return line("quickkill", **({"boss": boss, "kill_ms": 3000, "auras_left": "", "casters": ""} | over))


def lorewalker(case, **over):
    base = {"case": case, "variant": "trial" if case in ("strife6", "peril-dead") else "suns", "scroll_back_ms": 3000,
            "scroll_path": "object", "scroll_backs": 1, "foes_left": 0, "foes_gone_ms": 2500,
            "suns_next": 5 if case == "suns2" else 0,
            "done_at_death": 2 if case == "peril-dead" else 1, "next_done": 1}
    if case == "scroll-decay":
        base |= {"scroll_path": "spawn_id", "next_done": 0, "scroll_dead_s": 316, "scroll_looted": 0,
                 "story_again": 1}
    return line("lorewalker-wipe", **(base | over))


def s7(part, **over):
    base = ({"s7_part": "a", "stack10_ms": 21000, "ultimate_ms": 1200, "intensity_after": 0, "ultimate_casts": 1,
             "ultimate_aura": 1, "intensity_on": 1, "blows_landed": 22, "since_blow_ms": 21400}
            if part == "a" else {"s7_part": "b", "release_heals": 1, "figment_dead_ms": 600})
    return line("s7", **(base | over))


def restart(**over):
    return line("restart", **({"kills_saved": 9, "twin_open": 1, "exits_open": 1, "liu_ms": 4000} | over))


def figments(**over):
    return line("figments", **({"living": 4, "figments_made": 4, "killed_before_ms": 5200,
                                "touch_applications": 3, "touch_holders_max": 1} | over))


def bounds(**over):
    return line("bounds", **({"living": 5, "figments_made": 5, "held": 1, "back_ms": 50, "fights_ms": 1450,
                              "reason": "figments"} | over))


def entrance(**over):
    return line("entrance", **({"arrived": 1, "arrival_dist": "0.40", "bots": 4, "bots_ms_max": 12000,
                                "exit_dist": "0.20", "refused79": 1} | over))


def clean():
    return {"wipe": [wipe()], "quickkill": [quickkill(b) for b in tjs.BOSSES],
            "lorewalker-wipe": [lorewalker(c) for c in tjs.CASES], "s7": [s7("a"), s7("b")],
            "restart-prep": [], "restart": [restart()], "figments": [bounds(), figments()], "entrance": [entrance()]}


def stim_gates(stimuli, ended=None):
    return tjs.stimulus_gates(told("tjs", stimuli), ended)


def verdicts(stimuli):
    return {g.name: g.verdict for g in stim_gates(stimuli)}


class StimulusGatesTest(unittest.TestCase):
    def test_clean_lines_pass_every_stimulus_gate_in_order(self):
        self.assertEqual([(g.name, g.verdict) for g in stim_gates(clean())],
                         [(name, "pass") for name in tjs.STIM_GATES])
        self.assertEqual(tjs.STIM_GATES, ("G7-S7", "G7-S5", "G8", "G9", "G11", "C1-S2", "C2-S2", "C4-S5", "C8-S5",
                                          "C1-S4"))

    def test_no_lines_at_all_is_no_data_never_a_pass(self):
        self.assertEqual(set(verdicts({}).values()), {"no data"})

    def test_a_malformed_line_is_no_data_for_its_gate(self):
        stimuli = clean() | {"entrance": [entrance(arrived=2)]}
        self.assertEqual(verdicts(stimuli)["G11"], "no data")
        stimuli = clean() | {"wipe": [line("restart", kills_saved=9, twin_open=1, exits_open=1, liu_ms=4000)]}
        self.assertEqual(verdicts(stimuli)["G8"], "no data")


class S7Test(unittest.TestCase):
    """S7 (a): Ultimate Power within 3 s of the 10th Intensity stack, the stacks gone at the cast, no second cast while
    the first's aura holds. (b): Release Doubt heals the Sha exactly once, its figment dead within 2 s of the heal.
    Without S7, G7 is no data."""

    def check(self, part, verdict, **over):
        stimuli = clean() | {"s7": [s7(part, **over), s7("b" if part == "a" else "a")]}
        self.assertEqual(verdicts(stimuli)["G7-S7"], verdict, over)

    def test_the_cast_within_3_s_of_the_tenth_stack(self):
        self.check("a", "pass", ultimate_ms=3000)
        self.check("a", "fail", ultimate_ms=3001)

    def test_a_cast_before_the_tenth_stack_fails(self):
        """#706 review r2 N3: the runtime writes such a cast past every bar (S::UltimateShortMs, UINT32_MAX)."""
        self.check("a", "fail", ultimate_ms=4294967295)

    def test_the_stacks_gone_at_the_cast(self):
        self.check("a", "fail", intensity_after=1)

    def test_one_cast_while_its_aura_holds(self):
        self.check("a", "fail", ultimate_casts=2)
        self.check("a", "fail", ultimate_casts=0)

    def test_ultimate_power_s_aura_must_have_been_on_him(self):
        """A23: a cast whose aura never landed used to read as one clean cast."""
        self.check("a", "fail", ultimate_aura=0)

    def test_intensity_a_second_after_the_first_blow_is_printed_never_judged(self):
        for on, word in ((1, "on"), (0, "off"), ("na", "not read")):
            with self.subTest(on=on):
                gate, = (g for g in stim_gates(clean() | {"s7": [s7("a", intensity_on=on), s7("b")]})
                         if g.name == "G7-S7")
                self.assertEqual(gate.verdict, "pass")
                self.assertIn(f"Intensity {word} 1 s after the first blow", gate.detail)

    def test_a_part_a_line_without_its_new_readings_is_no_data(self):
        old = line("s7", s7_part="a", stack10_ms=21000, ultimate_ms=1200, intensity_after=0, ultimate_casts=1)
        self.assertEqual(verdicts(clean() | {"s7": [old, s7("b")]})["G7-S7"], "no data")
        older = line("s7", s7_part="a", stack10_ms=21000, ultimate_ms=1200, intensity_after=0, ultimate_casts=1,
                     ultimate_aura=1, intensity_on=1)
        self.assertEqual(verdicts(clean() | {"s7": [older, s7("b")]})["G7-S7"], "no data")

    def test_intensity_never_on_him_fails_and_names_the_blows(self):
        """PM 2026-12-24, gate rule B: the runtime writes this line only for blows that landed in his fight."""
        stalled = s7("a", stack10_ms=10900, ultimate_ms=4294967295, ultimate_casts=0, ultimate_aura=0, intensity_on=0,
                     blows_landed=9, since_blow_ms=9800)
        gate, = (g for g in stim_gates(clean() | {"s7": [stalled, s7("b")]}) if g.name == "G7-S7")
        self.assertEqual(gate.verdict, "fail")
        self.assertIn("Intensity off 1 s after the first blow, 9 blows landed in 9800 ms", gate.detail)

    def test_a_stimulus_without_a_line_names_how_it_ended(self):
        """PM 2026-12-24: a repeated no data can't hide what is wrong."""
        ended = {"figments": "sha_door_open", "s7-a": "no_blow_landed", "quickkill-liu": "aura_not_landed"}
        lines = clean() | {"figments": [], "s7": [s7("b")]}
        gates = {gate.name: gate for gate in stim_gates(lines, ended)}
        for name, words in (("C4-S5", "figments ended sha_door_open"), ("C8-S5", "figments ended sha_door_open"),
                            ("G7-S7", "s7-a ended no_blow_landed")):
            self.assertEqual(gates[name].verdict, "no data", name)
            self.assertIn(words, gates[name].detail)
        self.assertEqual({n: gate.verdict for n, gate in gates.items()}, verdicts(lines))

    def test_one_heal_and_the_figment_dead_within_2_s(self):
        self.check("b", "pass", figment_dead_ms=2000)
        self.check("b", "fail", figment_dead_ms=2001)
        self.check("b", "fail", release_heals=2)
        self.check("b", "fail", release_heals=0)

    def test_without_both_parts_g7_s7_is_no_data(self):
        self.assertEqual(verdicts(clean() | {"s7": [s7("a")]})["G7-S7"], "no data")
        self.assertEqual(verdicts(clean() | {"s7": []})["G7-S7"], "no data")

    def test_a_failed_part_fails_even_with_the_other_missing(self):
        self.assertEqual(verdicts(clean() | {"s7": [s7("a", intensity_after=3)]})["G7-S7"], "fail")


class G8Test(unittest.TestCase):
    """S1: Yu'lon and every summon gone, Liu back and attackable within 60 s, a new attempt that reaches phase 2.
    S2: the courtyard count still 9 at the first sample, the twin dragons door still open after the restart, Liu
    within 10 s of the 17th kill. S4: each registered case resets within 10 s (Scroll back, foes gone, each read on
    its own clock; 5 sun triggers on the next suns pull), the next pull reaches its DONE, and after one trial foe dead
    only at the second death."""

    def g8(self, **parts):
        return verdicts(clean() | {k.replace("_", "-"): v for k, v in parts.items()})["G8"]

    def test_s1_liu_back_within_60_s_with_every_summon_gone_and_phase_2_again(self):
        self.assertEqual(self.g8(wipe=[wipe(liu_back_ms=60000)]), "pass")
        self.assertEqual(self.g8(wipe=[wipe(liu_back_ms=60001)]), "fail")
        self.assertEqual(self.g8(wipe=[wipe(summons_left=1)]), "fail")
        self.assertEqual(self.g8(wipe=[wipe(phase2_again=0)]), "fail")
        self.assertEqual(self.g8(wipe=[wipe(phase3=0)]), "fail")

    def test_s2_the_door_open_and_liu_within_10_s(self):
        self.assertEqual(self.g8(restart=[restart(liu_ms=10000)]), "pass")
        self.assertEqual(self.g8(restart=[restart(liu_ms=10001)]), "fail")
        self.assertEqual(self.g8(restart=[restart(twin_open=0)]), "fail")

    def test_s2_the_courtyard_count_still_9_after_the_restart(self):
        """#706 review r1 I2 (Codex P2): a restore of 16 needs one kill to reach 17, and every other reading passes."""
        self.assertEqual(self.g8(restart=[restart(kills_saved=9)]), "pass")
        self.assertEqual(self.g8(restart=[restart(kills_saved=8)]), "fail")
        self.assertEqual(self.g8(restart=[restart(kills_saved=10)]), "fail")
        self.assertEqual(self.g8(restart=[restart(kills_saved=16)]), "fail")

    def test_s4_each_registered_case_resets_within_10_s_and_reaches_its_done(self):
        for case in tjs.REGISTERED_CASES:
            others = [lorewalker(c) for c in tjs.CASES if c != case]
            self.assertEqual(self.g8(lorewalker_wipe=others + [lorewalker(case, scroll_back_ms=10000)]), "pass")
            self.assertEqual(self.g8(lorewalker_wipe=others + [lorewalker(case, scroll_back_ms=10001)]), "fail")
            self.assertEqual(self.g8(lorewalker_wipe=others + [lorewalker(case, foes_left=1)]), "fail")
            self.assertEqual(self.g8(lorewalker_wipe=others + [lorewalker(case, foes_gone_ms=10000)]), "pass")
            self.assertEqual(self.g8(lorewalker_wipe=others + [lorewalker(case, foes_gone_ms=10001)]), "fail")
            self.assertEqual(self.g8(lorewalker_wipe=others + [lorewalker(case, next_done=0)]), "fail")

    def test_s4_the_scroll_back_in_time_with_the_foes_still_there_fails(self):
        """#706 review r1 I1: the Scroll back at 4 s and Strife, Peril or a sun trigger left until 25 s."""
        for case in tjs.REGISTERED_CASES:
            others = [lorewalker(c) for c in tjs.CASES if c != case]
            late = lorewalker(case, scroll_back_ms=4000, foes_gone_ms=25000, foes_left=0)
            self.assertEqual(self.g8(lorewalker_wipe=others + [late]), "fail")

    def test_s4_five_sun_triggers_on_the_next_suns_pull(self):
        rest = [lorewalker(c) for c in tjs.CASES if c != "suns2"]
        self.assertEqual(self.g8(lorewalker_wipe=rest + [lorewalker("suns2", suns_next=4)]), "fail")
        self.assertEqual(self.g8(lorewalker_wipe=rest + [lorewalker("suns2", suns_next=6)]), "fail")

    def test_s4_after_peril_dead_done_comes_only_at_the_second_death(self):
        rest = [lorewalker(c) for c in tjs.CASES if c != "peril-dead"]
        self.assertEqual(self.g8(lorewalker_wipe=rest + [lorewalker("peril-dead", done_at_death=1)]), "fail")

    def test_s4_needs_all_three_registered_cases(self):
        rest = [lorewalker(c) for c in tjs.CASES if c != "strife6"]
        self.assertEqual(self.g8(lorewalker_wipe=rest), "no data")

    def test_the_scroll_decay_case_is_not_part_of_g8(self):
        rest = [lorewalker(c) for c in tjs.REGISTERED_CASES]
        self.assertEqual(self.g8(lorewalker_wipe=rest + [lorewalker("scroll-decay", next_done=0)]), "pass")

    def test_a_missing_part_with_another_failing_fails(self):
        self.assertEqual(self.g8(wipe=[], restart=[restart(liu_ms=20000)]), "fail")
        self.assertEqual(self.g8(wipe=[]), "no data")


class G9Test(unittest.TestCase):
    """One second after each quick kill's beaten blow, no aura of the boss's PlayerAuras (the three DONE buffs aside)
    and none whose caster is a TJS creature. All four kills within 5 s, or no data. Any aura left fails."""

    def g9(self, *kills):
        return verdicts(clean() | {"quickkill": list(kills)})["G9"]

    def test_four_clean_kills_pass(self):
        self.assertEqual(self.g9(*[quickkill(b) for b in tjs.BOSSES]), "pass")

    def test_an_aura_of_the_boss_s_player_auras_fails(self):
        for boss in ("mari", "liu", "sha"):
            aura = tjs.PLAYER_AURAS[boss][0]
            kills = [quickkill(b, auras_left=aura, casters=0) if b == boss else quickkill(b) for b in tjs.BOSSES]
            self.assertEqual(self.g9(*kills), "fail", boss)

    def test_an_aura_cast_by_a_tjs_creature_fails_whatever_its_id(self):
        kills = [quickkill(b, auras_left=999999, casters=56792) if b == "sha" else quickkill(b) for b in tjs.BOSSES]
        self.assertEqual(self.g9(*kills), "fail")

    def test_a_boss_without_a_named_aura_is_said_to_check_nothing(self):
        """Gate audit: Lorewalker has no PlayerAuras, so his kill reads only what temple creatures cast."""
        self.assertEqual([b for b in tjs.BOSSES if not tjs.PLAYER_AURAS[b]], ["lorewalker"])
        for kills in ([quickkill(b) for b in tjs.BOSSES], [quickkill("mari")],
                      [quickkill(b, auras_left=106653, casters=0) if b == "mari" else quickkill(b)
                       for b in tjs.BOSSES]):
            gate, = (g for g in stim_gates(clean() | {"quickkill": kills}) if g.name == "G9")
            self.assertIn("lorewalker: no aura of his own to check", gate.detail)

    def test_a_done_buff_and_a_non_tjs_caster_pass(self):
        kills = [quickkill(b, auras_left="122714,121483,118714,8076", casters="0,56448,0,2630")
                 if b == "mari" else quickkill(b) for b in tjs.BOSSES]
        self.assertEqual(self.g9(*kills), "pass")

    def test_a_kill_past_5_s_reads_nothing(self):
        kills = [quickkill(b, kill_ms=5001) if b == "liu" else quickkill(b) for b in tjs.BOSSES]
        self.assertEqual(self.g9(*kills), "no data")
        kills = [quickkill(b, kill_ms=5000) if b == "liu" else quickkill(b) for b in tjs.BOSSES]
        self.assertEqual(self.g9(*kills), "pass")

    def test_a_slow_kill_with_an_aura_left_still_reads_nothing(self):
        """#706 review r1 M2: the aura rule reads quick kills only."""
        kills = [quickkill(b, kill_ms=5001, auras_left=106823, casters=0) if b == "liu" else quickkill(b)
                 for b in tjs.BOSSES]
        self.assertEqual(self.g9(*kills), "no data")

    def test_an_aura_left_fails_with_a_kill_missing(self):
        self.assertEqual(self.g9(quickkill("mari", auras_left=106653, casters=0)), "fail")
        self.assertEqual(self.g9(quickkill("mari")), "no data")

    def test_auras_and_casters_pair_up(self):
        kills = [quickkill(b, auras_left="106653,1", casters="0") if b == "mari" else quickkill(b) for b in tjs.BOSSES]
        self.assertEqual(self.g9(*kills), "no data")

    def test_the_player_auras_are_mod_leeroy_s(self):
        text = POLICY.read_text(encoding="utf-8")
        block = text[text.index("PlayerAuras(std::uint32_t boss)"):text.index("DoneBuffs()")]
        lists = [tuple(int(n) for n in re.findall(r"\d{5,}", body))
                 for body in re.findall(r"std::vector<std::uint32_t>\{([^}]*)\}", block)]
        self.assertEqual(tuple(tjs.PLAYER_AURAS[b] for b in tjs.BOSSES), tuple(lists))
        done = text[text.index("DoneBuffs()"):]
        self.assertEqual(tjs.DONE_BUFFS, tuple(int(n) for n in re.findall(r"\d{5,}", done[:done.index("}")])))

    def test_the_tjs_entries_are_every_npc_the_temple_s_scripts_name(self):
        named = set()
        for path in TJS_SOURCES.iterdir():
            named |= {int(n) for n in re.findall(r"\bNPC_[A-Z0-9_]+\s*=\s*(\d+)", path.read_text(encoding="utf-8"))}
        self.assertEqual(tjs.TJS_ENTRIES, frozenset(named))
        self.assertIn(56792, tjs.TJS_ENTRIES)  # the figment (plan review r3, N3-I2)


class G11Test(unittest.TestCase):
    """The fixture arrives within 1 yd of the entrance through trigger 7854, its four bots within 30 s; exit 7687 lands
    it within 1 yd of niche 7's land point; the level-79 fixture is refused and stays."""

    def g11(self, **over):
        return verdicts(clean() | {"entrance": [entrance(**over)]})["G11"]

    def test_each_reading(self):
        self.assertEqual(self.g11(arrival_dist="1.00", exit_dist="1.00", bots_ms_max=30000), "pass")
        self.assertEqual(self.g11(arrival_dist="1.01"), "fail")
        self.assertEqual(self.g11(exit_dist="1.01"), "fail")
        self.assertEqual(self.g11(bots_ms_max=30001), "fail")
        self.assertEqual(self.g11(bots=3), "fail")
        self.assertEqual(self.g11(arrived=0), "fail")
        self.assertEqual(self.g11(refused79=0), "fail")


class RestartAndS5Test(unittest.TestCase):
    def test_c1_s2_all_three_doors_open_at_the_first_sample_after_the_restart(self):
        self.assertEqual(verdicts(clean() | {"restart": [restart(exits_open=0)]})["C1-S2"], "fail")
        self.assertEqual(verdicts(clean() | {"restart": [restart(twin_open=0)]})["C1-S2"], "fail")
        self.assertEqual(verdicts(clean() | {"restart": []})["C1-S2"], "no data")

    def test_a_lost_count_s_restart_line_fails_g8_and_c2(self):
        """#706 review r2 N1: a restart that found a count other than nine writes its line with the count as found and
        Liu's whole wait (the runtime's S::LiuWaitMs), so G8 S2 and C2-S2 fail; never no data."""
        wait = int(re.search(r"LiuWaitMs = (\d+);", STIM_H.read_text(encoding="utf-8")).group(1))
        for found in (0, 8):
            got = verdicts(clean() | {"restart": [restart(kills_saved=found, liu_ms=wait)]})
            self.assertEqual(got["G8"], "fail", found)
            self.assertEqual(got["C2-S2"], "fail", found)

    def test_c2_s2_liu_summoned_within_10_s_of_the_17th_kill(self):
        self.assertEqual(verdicts(clean() | {"restart": [restart(liu_ms=10000)]})["C2-S2"], "pass")
        self.assertEqual(verdicts(clean() | {"restart": [restart(liu_ms=10001)]})["C2-S2"], "fail")

    def test_g7_s5_a_bounds_ends_by_its_figments_and_he_fights_again(self):
        """A30: one figment for each living member; it holds while one lives, ends by the last one's death and within
        1 s of it, and he fights within 10 s. Each bar fails alone."""
        for want, over in (("pass", {"back_ms": 1000, "fights_ms": 10000}), ("pass", {"back_ms": 0}),
                           ("pass", {"living": 4, "figments_made": 4}),
                           ("fail", {"held": 0}), ("fail", {"back_ms": 1001}), ("fail", {"back_ms": "na"}),
                           ("fail", {"fights_ms": 10001}), ("fail", {"fights_ms": "na"}),
                           ("fail", {"figments_made": 1}), ("fail", {"figments_made": 6}),
                           ("fail", {"reason": "expired"}), ("fail", {"reason": "reset"}),
                           ("fail", {"reason": "early"}), ("fail", {"reason": "na"}),
                           ("fail", {"back_ms": 10000, "fights_ms": "na", "reason": "na"}),
                           ("fail", {"held": 0, "back_ms": "na", "fights_ms": "na", "reason": "early"}),
                           ("no data", {"reason": "expiry"})):
            with self.subTest(over):
                got = verdicts(clean() | {"figments": [bounds(**over), figments()]})
                self.assertEqual(got["G7-S5"], want)
                if want != "no data":
                    self.assertEqual((got["C4-S5"], got["C8-S5"]), ("pass", "pass"))

    def test_g7_s5_names_why_the_bounds_ended(self):
        gate, = (g for g in stim_gates(clean() | {"figments": [bounds(reason="reset"), figments()]})
                 if g.name == "G7-S5")
        self.assertIn("reason reset", gate.detail)

    def test_g7_s5_counts_every_bounds_and_needs_one(self):
        """The first Bounds has its line whatever becomes of S5 after it, and an S5 without one gives no data."""
        got = verdicts(clean() | {"figments": [bounds(), figments(), bounds(back_ms=30000)]})
        self.assertEqual(got["G7-S5"], "fail")
        got = verdicts(clean() | {"figments": [bounds()]})
        self.assertEqual((got["G7-S5"], got["C4-S5"], got["C8-S5"]), ("pass", "no data", "no data"))
        gate, = (g for g in stim_gates(clean() | {"figments": [figments()]}, {"figments": "party_lost"})
                 if g.name == "G7-S5")
        self.assertEqual(gate.verdict, "no data")
        self.assertIn("figments ended party_lost", gate.detail)

    def test_c4_s5_one_figment_per_living_member(self):
        self.assertEqual(verdicts(clean() | {"figments": [figments(figments_made=5)]})["C4-S5"], "fail")
        self.assertEqual(verdicts(clean() | {"figments": [figments(living=4, figments_made=3)]})["C4-S5"], "fail")
        self.assertEqual(verdicts(clean() | {"figments": [figments(living=3, figments_made=3)]})["C4-S5"], "pass")

    def test_c8_s5_one_holder_at_once_and_no_application_is_no_data(self):
        self.assertEqual(verdicts(clean() | {"figments": [figments(touch_holders_max=2)]})["C8-S5"], "fail")
        self.assertEqual(verdicts(clean() | {"figments": [figments(touch_applications=0, touch_holders_max=0)]})
                         ["C8-S5"], "no data")


class ScrollBackTest(unittest.TestCase):
    """C1's Scroll clause, as amended (#696 re-review r2 N2), judged in S4: a wipe more than 5 min 10 s after the
    Scroll's death, its gold unlooted, brings it back within 10 s by its spawn id, logged once, and the story starts
    again at its next death; the registered cases prove the object path. C1's verdict is the AND of its clauses."""

    def verdict(self, decay=None, others=None):
        rows = [lorewalker(c, **(others or {})) for c in tjs.REGISTERED_CASES]
        rows += [lorewalker("scroll-decay", **(decay or {}))]
        return verdicts(clean() | {"lorewalker-wipe": rows})["C1-S4"]

    def test_both_paths_proven(self):
        self.assertEqual(self.verdict(), "pass")

    def test_the_decay_case_s_readings(self):
        self.assertEqual(self.verdict({"scroll_back_ms": 10001}), "fail")
        self.assertEqual(self.verdict({"scroll_path": "object"}), "fail")
        self.assertEqual(self.verdict({"scroll_backs": 2}), "fail")
        self.assertEqual(self.verdict({"story_again": 0}), "fail")
        self.assertEqual(self.verdict({"scroll_path": "none", "scroll_backs": 0}), "fail")

    def test_a_wait_not_past_5_min_10_s_or_a_looted_scroll_reads_nothing(self):
        self.assertEqual(self.verdict({"scroll_dead_s": 310}), "no data")
        self.assertEqual(self.verdict({"scroll_looted": 1}), "no data")

    def test_the_object_path_logged_once(self):
        """#706 review r1 M3."""
        self.assertEqual(self.verdict(others={"scroll_backs": 2}), "fail")

    def test_no_object_path_among_the_registered_cases_is_no_data(self):
        self.assertEqual(self.verdict(others={"scroll_path": "spawn_id"}), "no data")

    def test_no_decay_case_is_no_data(self):
        rows = [lorewalker(c) for c in tjs.REGISTERED_CASES]
        self.assertEqual(verdicts(clean() | {"lorewalker-wipe": rows})["C1-S4"], "no data")


class LinesTest(unittest.TestCase):
    def test_each_stimulus_s_fields_by_case_and_part(self):
        self.assertEqual(set(tjs.STIM), {"wipe", "quickkill", "lorewalker-wipe", "s7", "restart", "bounds",
                                         "figments", "entrance"})
        decay, = gates.raw([lorewalker("scroll-decay")], tjs.STIM_TAG)
        self.assertEqual(set(tjs.stim_schema("lorewalker-wipe", decay)) | {"name"}, set(decay))
        plain, = gates.raw([lorewalker("suns2")], tjs.STIM_TAG)
        self.assertEqual(set(tjs.stim_schema("lorewalker-wipe", plain)) | {"name"}, set(plain))
        for part in ("a", "b"):
            fields, = gates.raw([s7(part)], tjs.STIM_TAG)
            self.assertEqual(set(tjs.stim_schema("s7", fields)) | {"name"}, set(fields))



# The sets' judge: G1-G12 and C1-C8 over set A (ten runs at 86, runs 1-5 forcing the suns, 6-10 the trial) and set B
# (five at 85), with the stimulus gates as G7's, C1's, C2's, C4's and C8's clauses (jade-serpent-plan.md, the gate as
# registered and the observer contract as ruled by the PM on 2026-12-22, A1-A11).

KILL_MS = {"mari": 150000, "lorewalker": 100000, "liu": 120000, "sha": 150000}
MARI_MECH = dict(done_mask=15, waters=4, burst=1, bubble_dmg=0, phase1_ms=60000, hydro_volleys=3,
                 hydro_pairs=4, hydro_members_max=2, wash_seen=5, wash_ticks=12, wash_hits_max=2)
SUNS_MECH = dict(variant="suns", suns_dead=5, zao_corrupted=1, intensity_max_59051=0, intensity_max_59726=0,
                 ultimate_casts=0, suns_selectable=5, sun_ms_max=20000, shas_released=5, sha_ms_max=8000,
                 shas_melee_hit=5, lore_holder=58826, first_loot_empty=0)
TRIAL_MECH = dict(variant="trial", suns_dead=0, zao_corrupted=0, intensity_max_59051=4, intensity_max_59726=3,
                  ultimate_casts=0, suns_selectable=0, sun_ms_max=0, shas_released=0, sha_ms_max=0, shas_melee_hit=0,
                  lore_holder=59726, first_loot_empty=1)
REST_MECH = dict(essence_pct="68.50", yulon_pct="28.00", jade_fire_puddles=4, jade_fire_streak_s_max=1,
                 bounds_casts=2, bounds_by_figments=2, bounds_expired=0, gathering_doubt_seen=3, release_heals=0,
                 touch_dispels=2, door_mari_wrong=0, door_mari_samples=150, twin_opened=1, twin_after_ms=1000,
                 exits_opened=1, exits_after_ms=1000, doors_early=0, door_sha_wrong=0, door_sha_samples=150,
                 kill17_ms=900000, liu_summoned=1,
                 liu_after_ms=2000, mari_loot=1, mari_credit=1, liu_loot=1, liu_credit=1, lore_credit=1, lore_loot=1,
                 figments_expected=8, figments_made=8, figments_wrong=0, water4_to_burst_ms=5000,
                 burst_end_to_bubble_gone_ms=1000, bubble_stuck_pulls=0, bubble_gone_seen=1, lethal_to_breath_ms=4000,
                 lethal_seen=1,
                 breath_to_done_ms=2000, waters_ticks=30, waters_hits=6, waters_hits_dry=0, mari_reach="5.00",
                 waters_hits_wading=6, waters_hits_unknown=0,
                 touch_applications=4, touch_holders_max=1, nothingness_pulses=6,
                 nothingness_hits=6)
HITS = ("dojo_tjs_hit spell=106267 victim=11 role=tank src=101 ms=12000 floor_band=dry pct=12.50",
        "dojo_tjs_hit spell=106334 victim=12 role=healer src=102 ms=30000 floor_band=dry pct=8.00",
        "dojo_tjs_hit spell=107110 victim=13 role=dps src=103 ms=50000 floor_band=dry pct=6.00",
        "dojo_tjs_hit spell=106736 victim=11 role=tank src=104 ms=20000 floor_band=dry pct=10.00",
        "dojo_tjs_hit spell=0 victim=11 role=tank src=104 ms=21000 floor_band=dry pct=7.50",
        "dojo_tjs_hit spell=115167 victim=14 role=dps src=105 ms=25000 floor_band=wading pct=3.00")
NEEDED_86 = 1791300


# The fields a boss's kill writes, na in a run without it; the close fills the last-pull ones from the last pull without
# a kill, so they are na only for a boss never pulled (PM 2026-12-23, three's finding; A10, A12, A20, Q17).
KILL_FIELDS = {
    "mari": ("waters", "burst", "bubble_dmg", "phase1_ms", "hydro_volleys", "hydro_pairs", "hydro_members_max",
             "wash_seen", "wash_ticks", "wash_hits_max", "mari_reach", "mari_loot", "mari_credit", "water4_to_burst_ms",
             "burst_end_to_bubble_gone_ms"),
    "lorewalker": ("suns_dead", "zao_corrupted", "intensity_max_59051", "intensity_max_59726", "ultimate_casts",
                   "suns_selectable", "sun_ms_max", "shas_released", "sha_ms_max", "shas_melee_hit", "lore_credit",
                   "lore_holder", "lore_loot", "first_loot_empty"),
    "liu": ("essence_pct", "yulon_pct", "jade_fire_puddles", "jade_fire_streak_s_max", "liu_loot", "liu_credit",
            "lethal_to_breath_ms", "lethal_seen", "breath_to_done_ms"),
    "sha": ("bounds_casts", "bounds_by_figments", "bounds_expired", "gathering_doubt_seen", "release_heals",
            "touch_dispels", "figments_expected", "figments_made", "figments_wrong")}
LAST_PULL = {"mari": ("waters", "burst", "water4_to_burst_ms", "burst_end_to_bubble_gone_ms"),
             "liu": ("lethal_to_breath_ms", "lethal_seen", "breath_to_done_ms")}


def na_of(boss, fought=False):
    """A boss's kill fields as a run without its kill writes them: na, the last-pull ones aside when it was pulled."""
    return {f: "na" for f in KILL_FIELDS[boss] if not (fought and f in LAST_PULL.get(boss, ()))}


def unkilled(log, boss):
    """The run's lines with the boss's kill a pull that never reached DONE: no done line, its fight line a wipe."""
    return [ln.replace("result=kill", "result=wipe") if ln.startswith(f"dojo_tjs_fight boss={boss} ") else ln
            for ln in log if not ln.startswith(f"tjs_encounter boss={boss} event=done")]


def mech_of(variant, mech=None):
    return {**MARI_MECH, **(SUNS_MECH if variant == "suns" else TRIAL_MECH), **REST_MECH, **(mech or {})}


def mech_line(fields):
    return "dojo_tjs_mech instance=7 " + " ".join(f"{k}={v}" for k, v in fields.items() if v is not None)


def xp_line(member, variant, **over):
    fields = {"member": member, "level": 86, "gained": 560000, "needed": NEEDED_86, "lib_elites_killed": 6,
              "variant": variant, "gained5": 600000, "dead_kills": 0, "paying_kills": 40} | over
    return "dojo_tjs_xp " + " ".join(f"{k}={v}" for k, v in fields.items())


def enc(boss, event, ms=0, alive=5, deaths=0, reason=None):
    return (f"tjs_encounter boss={boss} event={event} ms={ms} alive={alive} deaths={deaths}"
            + (f" reason={reason}" if reason else ""))


def run_lines(variant="suns", kill_ms=None, boss_deaths=None, wipes=(), tank=2.5, mech=None, skip=(),
              encounter=True, bounds=None, liu_notes=(), xp=None, hits=HITS, extra=(), forced=None, rearms=0, bursts=0,
              wipe_bursts=0):
    """forced: the open line's force (A21, Q2), the told variant unless given; False leaves the open line out."""
    kill = {**KILL_MS, **(kill_ms or {})}
    fields = mech_of(variant, mech) if mech is not False else None
    if fields is not None:  # a skipped boss's kill fields are na, unless the test sets them
        fields |= {k: v for boss in skip for k, v in na_of(boss, boss in wipes).items() if k not in (mech or {})}
    out = [] if forced is False else [f"dojo_tjs_open instance=7 forced={forced or variant}"]
    for boss in wipes:
        tag = variant if boss == "lorewalker" else "none"
        if encounter:
            out.append(enc(boss, "engage"))
            if boss == "mari":
                out += [enc("mari", "burst_rearm", 30000 + 1000 * n) for n in range(wipe_bursts)]
            out.append(enc(boss, "wipe", 40000, 0, 5))
        out.append(f"dojo_tjs_fight boss={boss} pull=1 result=wipe ms=40000 tank_loss_pct_s=4.00 variant={tag}")
    for boss in tjs.BOSSES:
        if boss in skip:
            continue
        d = (boss_deaths or {}).get(boss, 0)
        rate = tank.get(boss, 2.5) if isinstance(tank, dict) else tank
        tag = variant if boss == "lorewalker" else "none"
        if encounter:
            out.append(enc(boss, "engage"))
            if boss == "sha":
                def count(k):  # an na count writes no line
                    return fields[k] if isinstance(fields[k], int) else 0
                ends = bounds if bounds is not None else (
                    ["figments"] * count("bounds_by_figments") + ["expiry"] * count("bounds_expired")
                    if fields else [])
                out += [enc("sha", "bounds_end", 30000, reason=r) for r in ends]
            out.append(enc(boss, "beaten", kill[boss] - 4000))
            if boss == "mari":
                out += [enc("mari", "hydro_rearm", 20000 + 1000 * n) for n in range(rearms)]
                out += [enc("mari", "burst_rearm", 60000 + 5000 * n) for n in range(bursts)]
            if boss == "liu":
                out += [enc("liu", "breath_retry", kill[boss] - 1000, reason=r) for r in liu_notes]
            out.append(enc(boss, "done", kill[boss], 5 - d, d))
        out.append(f"dojo_tjs_fight boss={boss} pull=2 result=kill ms={kill[boss]} tank_loss_pct_s={rate:.2f} "
                   f"variant={tag}")
    out += [xp_line(m, variant) for m in range(1, 6)] if xp is None else list(xp)
    # Nobody is hit by a boss that was never pulled, unless the test says so.
    out += [h for h in hits if hits is not HITS or tjs.HIT_SPELLS[int(h.split("spell=")[1].split()[0])] not in
            set(skip) - set(wipes)]
    if fields is not None:
        out.append(mech_line(fields))
    return out + list(extra)


def set_run(variant="suns", killed=None, duration=2400, deaths=0, level=86, record=True, manual=False, crashed=False,
            log=None, **log_kw):
    rec = record if record is not True else {
        **dc_way.ended("tjs", killed, deaths, log_kw.get("skip", ())), "durationS": duration, "level": level,
        "dungeon": "tjs"}
    return gates.Run(record=rec, lines=log if log is not None else run_lines(variant, **log_kw), manual=manual,
                   crashed=crashed)


def set_a(replace=None, **kw):
    """Ten good runs, 1-5 forcing and telling the suns and 6-10 the trial; replace maps a 0-based index to that run's
    own arguments (its force stays its place's unless given)."""
    runs = [set_run("suns" if i < 5 else "trial", forced="suns" if i < 5 else "trial", **kw) for i in range(10)]
    for i, over in (replace or {}).items():
        place = "suns" if i < 5 else "trial"
        runs[i] = set_run(**({"variant": place, "forced": place} | over))
    return runs


def set_b(**kw):
    return [set_run(("suns", "trial")[i % 2], level=85, **kw) for i in range(5)]


READY = "WORLD: World Initialized In 0 Minutes 41 Seconds"
BOOT = gates.Boot(lines=("Using configuration file worldserver.conf", READY), errors=())
IDS = gates.LoadIds(entries=frozenset(range(56400, 56500)), guids=frozenset(range(4960001, 4960301)),
                  spells=frozenset(range(106000, 106200)), scripts=frozenset({"boss_wise_mari_tjs"}))
COUNTS = {"entries": 100, "guids": 300, "spells": 200}


def judged(a=None, b=None, stimuli=None, boot=BOOT, ids=IDS, counts=COUNTS):
    return {g.name: g for g in tjs.judge(set_a() if a is None else a, set_b() if b is None else b,
                                         told("tjs", clean() if stimuli is None else stimuli), boot, ids, counts)}


def verdict_of(name, **kw):
    return judged(**kw)[name].verdict


def every_index(over, indices):
    return {i: over for i in indices}


class SetsEveryGateTest(unittest.TestCase):
    def test_good_runs_pass_every_bar_in_order(self):
        got = tjs.judge(set_a(), set_b(), told("tjs", clean()), BOOT, IDS, COUNTS)
        self.assertEqual(list(tjs.ORDER), [f"G{i}" for i in range(1, 13)] + [f"C{i}" for i in range(1, 9)])
        self.assertEqual([g.name for g in got], list(tjs.ORDER))
        want = {name: "report" if name == "C7" else "pass" for name in tjs.ORDER}
        self.assertEqual({g.name: g.verdict for g in got}, want, gates.summary(got))

    def test_the_shared_judge_picks_the_temple(self):
        got = gates.judge("tjs", set_a(), set_b(), clean(), BOOT, IDS, COUNTS)
        self.assertEqual([g.name for g in got], list(tjs.ORDER))

    def test_the_stimulus_gates_are_the_same_gates_inside_the_judge(self):
        """The judge reads stimulus_gates' verdicts; G8, G9 and G11 are those gates as they stand."""
        stim = {g.name: g for g in stim_gates(clean() | {"entrance": [entrance(refused79=0)]})}
        got = judged(stimuli=clean() | {"entrance": [entrance(refused79=0)]})
        for name in ("G8", "G9", "G11"):
            self.assertEqual((got[name].verdict, got[name].detail), (stim[name].verdict, stim[name].detail))
        self.assertEqual(got["G11"].verdict, "fail")


class SetsClearsTest(unittest.TestCase):
    def test_nine_clears_of_ten_pass_and_eight_fail(self):
        lost = {"skip": ("sha",), "mech": {"done_mask": 7}}
        for clears, want in ((10, "pass"), (9, "pass"), (8, "fail")):
            self.assertEqual(verdict_of("G2", a=set_a(every_index(lost, range(10 - clears)))), want, clears)

    def test_a_clear_is_the_instance_s_four_bosses_done_never_dc_s_count(self):
        self.assertEqual(verdict_of("G2", a=set_a(killed=4)), "pass")
        lost = {"killed": 12, "skip": ("liu", "sha"), "mech": {"done_mask": 3}}
        self.assertEqual(verdict_of("G2", a=set_a(every_index(lost, (0, 6)))), "fail")

    def test_three_of_five_clears_at_85(self):
        for clears, want in ((3, "pass"), (2, "fail")):
            b = set_b()
            for i in range(5 - clears):
                b[i] = set_run(("suns", "trial")[i % 2], level=85, skip=("sha",), mech={"done_mask": 7})
            self.assertEqual(verdict_of("G3", b=b), want, clears)

    def test_a_clear_takes_at_most_3000_seconds(self):
        for duration, want in ((3000, "pass"), (3001, "fail")):
            self.assertEqual(verdict_of("G2", a=set_a(every_index({"duration": duration}, (0, 1)))), want)

    def test_a_steered_or_crashed_run_is_not_a_clear(self):
        lost = {"skip": ("sha",), "mech": {"done_mask": 7}}
        for bad in ({"manual": True}, {"crashed": True}):
            self.assertEqual(verdict_of("G2", a=set_a({0: bad, 1: lost})), "fail", bad)

    def test_a_bad_field_elsewhere_never_hides_a_non_clear(self):
        """A19 M4: the done mask is read on its own; a bad rate beside a full mask stays unread."""
        lost = {"skip": ("sha",), "mech": {"done_mask": 7}}
        bad = {"skip": ("sha",), "mech": {"done_mask": 7, "essence_pct": "invalid"}}
        self.assertEqual(verdict_of("G2", a=set_a({0: lost, 1: bad})), "fail")
        full = {"mech": {"essence_pct": "invalid"}}
        self.assertEqual(verdict_of("G2", a=set_a({0: lost, 1: full})), "no data")

    def test_a_boot_line_naming_the_map_fails_g1(self):
        """I6: G1 reads map 960's own lines."""
        boot = gates.Boot(lines=BOOT.lines, errors=("ERROR: grid for map 960 is missing",))
        self.assertEqual(verdict_of("G1", boot=boot), "fail")
        other = gates.Boot(lines=BOOT.lines, errors=("ERROR: grid for map 961 is missing",))
        self.assertEqual(verdict_of("G1", boot=other), "pass")


class FightLengthTest(unittest.TestCase):
    def test_no_mari_kill_under_60_s(self):
        for ms, want in ((60000, "pass"), (59999, "fail")):
            self.assertEqual(verdict_of("G4", a=set_a({3: {"kill_ms": {"mari": ms}}})), want, ms)

    def test_no_kill_under_30_s(self):
        for ms, want in ((30000, "pass"), (29999, "fail")):
            self.assertEqual(verdict_of("G4", a=set_a({3: {"kill_ms": {"liu": ms}}})), want, ms)

    def test_lorewalker_s_30_s_is_said_to_be_his_talk_s(self):
        """Gate audit: from the Scroll's death his story alone talks 30.6 s to the suns and 29.9 s to the trial, so the
        30 s floor holds him to nothing; his medians do."""
        text = (TJS_SOURCES / "Lorewalker.cpp").read_text(encoding="utf-8")

        def talk(first, *later):
            waits = [re.search(rf"case {first}:\s*events\.ScheduleEvent\(\w+, (\d+)ms\);", text)]
            waits += [re.search(rf"ScheduleEvent\({event}, (\d+)ms\);", text) for event in later]
            return sum(int(w.group(1)) for w in waits)
        self.assertEqual(talk("ACTION_LOREWALKER_SUNS", "EVENT_SUN_1", "EVENT_SUN_2", "EVENT_SUN_3"), 30641)
        self.assertEqual(talk("ACTION_LOREWALKER_TRIAL", "EVENT_STRIFE_1", "EVENT_STRIFE_2", "EVENT_STRIFE_3"), 29860)
        self.assertIn("lorewalker's talk alone takes 30.6 s (suns) or 29.9 s (trial)", judged()["G4"].detail)

    def test_each_median_inside_its_window(self):
        for boss, ms, want in (("mari", 240000, "pass"), ("mari", 241000, "fail"), ("mari", 99000, "fail"),
                               ("liu", 180000, "pass"), ("liu", 69000, "fail"), ("sha", 220000, "pass"),
                               ("sha", 221000, "fail"), ("sha", 89000, "fail")):
            with self.subTest(boss=boss, ms=ms):
                self.assertEqual(verdict_of("G4", a=set_a(kill_ms={boss: ms})), want)

    def test_lorewalker_s_medians_are_per_forced_variant(self):
        """R7: the suns' five kills median 200 s fails while the trial's five at 100 s pass, and so the other way."""
        slow = {"kill_ms": {"lorewalker": 200000}}
        for slow_at, part in ((range(5), "lorewalker suns"), (range(5, 10), "lorewalker trial")):
            gate = judged(a=set_a(every_index(slow, slow_at)))["G4"]
            self.assertEqual(gate.verdict, "fail")
            self.assertIn(f"{part} median 200.000 s", gate.detail)
        mixed = set_a(every_index(slow, (0, 1, 5, 6)))  # each variant's median stays 100 s
        self.assertEqual(verdict_of("G4", a=mixed), "pass")

    def test_mari_s_registered_band_holds_her_death_10_s_after_the_kneel(self):
        """F-M: her G4 ends at her death, about 10 s after the kneel; 240 s is still inside the band."""
        self.assertEqual(verdict_of("G4", a=set_a(kill_ms={"mari": 240000})), "pass")

    def test_a_run_without_encounter_lines_is_no_data(self):
        got = judged(a=set_a({4: {"encounter": False}}))
        for name in ("G4", "G5", "G6", "G7", "G12"):
            with self.subTest(gate=name):
                self.assertEqual(got[name].verdict, "no data")
                self.assertIn("run 5", got[name].detail)
        self.assertEqual(got["G2"].verdict, "pass")

    def test_each_window_s_edges(self):
        """I6: on each edge passes, 1 ms outside fails; Lorewalker's per forced variant, the other variant inside."""
        for boss, lo, hi in (("mari", 100000, 240000), ("liu", 70000, 180000), ("sha", 90000, 220000)):
            for ms, want in ((lo, "pass"), (lo - 1, "fail"), (hi, "pass"), (hi + 1, "fail")):
                with self.subTest(boss=boss, ms=ms):
                    self.assertEqual(verdict_of("G4", a=set_a(kill_ms={boss: ms})), want)
        for variant, runs in (("suns", range(5)), ("trial", range(5, 10))):
            for ms, want in ((60000, "pass"), (59999, "fail"), (180000, "pass"), (180001, "fail")):
                with self.subTest(variant=variant, ms=ms):
                    a = set_a(every_index({"kill_ms": {"lorewalker": ms}}, runs))
                    self.assertEqual(verdict_of("G4", a=a), want)

    def test_a_kill_under_its_floor_fails_beside_an_unread_run(self):
        """A16 (review I3): the every-kill floors read every read kill; only the medians go no data."""
        gate = judged(a=set_a({0: {"encounter": False}, 3: {"kill_ms": {"mari": 50000}}}))["G4"]
        self.assertEqual(gate.verdict, "fail")
        self.assertIn("run 1", gate.detail)
        self.assertEqual(verdict_of("G4", a=set_a({0: {"encounter": False}, 3: {"kill_ms": {"liu": 29999}}})),
                         "fail")

    def test_a_mismatched_run_s_kill_under_30_s_fails(self):
        """A16: the 30 s floor is no per-variant bar, so an A9 run's Lorewalker kill is read for it."""
        a = set_a({0: {"variant": "trial", "kill_ms": {"lorewalker": 20000}}})
        self.assertEqual(verdict_of("G4", a=a), "fail")
        self.assertEqual(verdict_of("G4", a=set_a({0: {"variant": "trial"}})), "no data")


class DeathsAndToughTest(unittest.TestCase):
    def test_a_boss_median_of_two_kill_pull_deaths_fails(self):
        bad = {"boss_deaths": {"sha": 2}}
        self.assertEqual(verdict_of("G5", a=set_a(every_index(bad, range(6)))), "fail")
        self.assertEqual(verdict_of("G5", a=set_a(every_index(bad, range(4)))), "pass")

    def test_a_boss_wiped_in_three_runs_fails(self):
        bad = {"wipes": ("liu",)}
        self.assertEqual(verdict_of("G5", a=set_a(every_index(bad, range(3)))), "fail")
        self.assertEqual(verdict_of("G5", a=set_a(every_index(bad, range(2)))), "pass")

    def test_three_wipes_fail_beside_an_unread_run(self):
        """A16 (review I3): the wipe count is a count, so a run without a record leaves it known."""
        bad = {"wipes": ("liu",)}
        gate = judged(a=set_a(every_index(bad, (1, 2, 3)) | {0: {"record": None}}))["G5"]
        self.assertEqual(gate.verdict, "fail")
        self.assertIn("run 1", gate.detail)
        two = every_index(bad, (1, 2)) | {0: {"record": None}}
        self.assertEqual(verdict_of("G5", a=set_a(two)), "no data")

    def test_g6_at_exactly_2_percent_a_second(self):
        """I6: 2.00 counts as tough; 1.99 does not."""
        for rate, want in ((2.0, "pass"), (1.99, "fail")):
            a = set_a(tank={"liu": rate, "sha": rate, "lorewalker": 1.0})
            self.assertEqual(verdict_of("G6", a=a), want, rate)

    def test_g6_names_and_leaves_out_a_mismatched_run(self):
        """A19 M2: G6 applies A9 as written; its medians go no data on the left-out run, whichever variant."""
        for at, told, forced in ((0, "trial", "suns"), (6, "suns", "trial")):
            gate = judged(a=set_a({at: {"variant": told}}))["G6"]
            self.assertEqual(gate.verdict, "no data", at)
            self.assertIn(f"run {at + 1}: variant: told {told}, forced {forced}", gate.detail)

    def test_g6_reads_no_zao_kill(self):
        """Liu 1.0, the Sha 3.0 and the trial's foes 1.0 make one boss of three: a fail. Zao's 5.0 from the suns would
        lift a Lorewalker median read over all ten runs to 3.0."""
        a = ([set_run("suns", tank={"liu": 1.0, "sha": 3.0, "lorewalker": 5.0}) for _ in range(5)]
             + [set_run("trial", tank={"liu": 1.0, "sha": 3.0, "lorewalker": 1.0}) for _ in range(5)])
        self.assertEqual(verdict_of("G6", a=a), "fail")
        a = ([set_run("suns", tank={"liu": 1.0, "sha": 3.0, "lorewalker": 0.5}) for _ in range(5)]
             + [set_run("trial", tank={"liu": 1.0, "sha": 3.0, "lorewalker": 2.5}) for _ in range(5)])
        self.assertEqual(verdict_of("G6", a=a), "pass")


def g7(replace=None, stimuli=None, **kw):
    return judged(a=set_a(replace, **kw), stimuli=stimuli)["G7"]


class MechanicsTest(unittest.TestCase):
    def test_no_ultimate_power_and_no_release_heal_in_set_a_is_no_fail(self):
        """r3 N3-C1: good play never shows either; S7 proves the triggers."""
        self.assertEqual(g7(mech={"ultimate_casts": 0, "release_heals": 0}).verdict, "pass")

    def test_without_s7_g7_is_no_data_never_a_pass(self):
        self.assertEqual(g7(stimuli=clean() | {"s7": [s7("a")]}).verdict, "no data")
        self.assertEqual(g7(stimuli=clean() | {"s7": [s7("a"), s7("b", release_heals=2)]}).verdict, "fail")

    def test_a_floor_gates_only_a_pass(self):
        """A14 (review I1): below its floor, a reading inside the bound is no data and its run named; one that breaks
        the bound fails (three such runs for an 8/10 bar, two for the trial's 4/5, one for an every-run bar)."""
        three, two = (0, 1, 2), (8, 9)
        floors = (
            ("G7", (0,), three, {"wash_ticks": 0}, {"wash_ticks": 0, "wash_hits_max": 9}),
            ("G7", (0,), three, {"wash_seen": 0}, {"wash_seen": 0, "wash_hits_max": 9}),
            ("G7", (9,), two, {"intensity_max_59726": 0, "ultimate_casts": 1},
             {"intensity_max_59726": 0, "ultimate_casts": 3}),
            ("G7", (0,), three, {"jade_fire_puddles": 0}, {"jade_fire_puddles": 0, "jade_fire_streak_s_max": 9}),
            ("G7", (0,), three, {"bounds_casts": 0, "bounds_by_figments": 0},
             {"bounds_casts": 0, "bounds_by_figments": 0, "bounds_expired": 1}),
            ("G7", (0,), three, {"gathering_doubt_seen": 0, "release_heals": 1},
             {"gathering_doubt_seen": 0, "release_heals": 4}),
            ("G12", (0,), (0,), {"suns_selectable": 4}, {"suns_selectable": 4, "sun_ms_max": 90000}),
            ("C4", (4,), (4,), {"bounds_casts": 0, "bounds_by_figments": 0, "figments_expected": 0, "figments_made": 0},
             {"bounds_casts": 0, "bounds_by_figments": 0, "figments_expected": 0, "figments_made": 2}),
            ("C6", (0,), (0,), {"waters_ticks": 0}, {"waters_ticks": 0, "waters_hits_dry": 3}),
            ("C8", (4,), (4,), {"touch_applications": 0, "touch_holders_max": 0},
             {"touch_applications": 0, "touch_holders_max": 2}),
        )
        for name, at, bad_at, inside, broken in floors:
            with self.subTest(gate=name, over=inside):
                gate = judged(a=set_a(every_index({"mech": inside}, at)))[name]
                self.assertEqual(gate.verdict, "no data")
                self.assertIn(f"run {at[0] + 1}", gate.detail)
            with self.subTest(gate=name, over=broken):
                self.assertEqual(verdict_of(name, a=set_a(every_index({"mech": broken}, bad_at))), "fail")

    def test_the_hydrolance_floor_keeps_its_reading_unread(self):
        """A14's exception: below it a volley number may merge two volleys, so even a broken bound reads nothing."""
        over = {"mech": {"phase1_ms": 60000, "hydro_volleys": 1, "hydro_members_max": 5}}
        gate = g7(every_index(over, (0, 1)))
        self.assertEqual(gate.verdict, "no data")
        self.assertIn("run 1", gate.detail)
        self.assertIn("run 2", gate.detail)

    def test_hydrolance_at_most_three_members_a_volley(self):
        """N-C1: 60 s of phase 1 needs two volleys; one is below the floor. Two volleys with four members in one
        fail the run."""
        self.assertEqual(g7({0: {"mech": {"phase1_ms": 60000, "hydro_volleys": 1}}}).verdict, "no data")
        bad = {"mech": {"phase1_ms": 60000, "hydro_volleys": 2, "hydro_members_max": 4}}
        self.assertEqual(g7(every_index(bad, range(3))).verdict, "fail")
        good = {"mech": {"phase1_ms": 60000, "hydro_volleys": 2, "hydro_members_max": 3}}
        self.assertEqual(g7(every_index(good, range(3))).verdict, "pass")

    def test_the_hydrolance_floor_s_edges(self):
        for phase1, volleys, want in ((15000, 1, "pass"), (55999, 1, "pass"), (56000, 1, "no data"),
                                      (56000, 2, "pass"), (76000, 2, "no data")):
            with self.subTest(phase1=phase1, volleys=volleys):
                over = {"mech": {"phase1_ms": phase1, "hydro_volleys": volleys}}
                self.assertEqual(g7({0: over}).verdict, want)

    def test_wash_away_at_most_four_hits_a_member(self):
        for hits, want in ((4, "pass"), (5, "fail")):
            self.assertEqual(g7(every_index({"mech": {"wash_hits_max": hits}}, range(3))).verdict, want)

    def test_mari_s_waters_burst_and_bubble_in_every_kill(self):
        for over in ({"waters": 3}, {"burst": 0}, {"bubble_dmg": 1}):
            with self.subTest(over=over):
                self.assertEqual(g7({7: {"mech": over}}).verdict, "fail")

    def test_the_suns_five_dead_then_zao_corrupted_in_every_suns_kill(self):
        for over in ({"suns_dead": 4}, {"zao_corrupted": 0}):
            self.assertEqual(g7({2: {"mech": over}}).verdict, "fail", over)

    def test_the_trial_s_ultimate_power_at_most_once_in_four_of_five(self):
        self.assertEqual(g7({5: {"mech": {"ultimate_casts": 2}}}).verdict, "pass")
        self.assertEqual(g7(every_index({"mech": {"ultimate_casts": 2}}, (5, 6))).verdict, "fail")

    def test_jade_essence_at_65_to_70_and_yu_lon_at_25_to_30(self):
        """A3 (PM): Liu's health % at the first sample that sees each, in every kill."""
        for field, value, want in (("essence_pct", "65.00", "pass"), ("essence_pct", "70.00", "pass"),
                                   ("essence_pct", "64.99", "fail"), ("essence_pct", "70.01", "fail"),
                                   ("yulon_pct", "25.00", "pass"), ("yulon_pct", "30.00", "pass"),
                                   ("yulon_pct", "24.99", "fail"), ("yulon_pct", "30.01", "fail")):
            with self.subTest(field=field, value=value):
                self.assertEqual(g7({8: {"mech": {field: value}}}).verdict, want)

    def test_nobody_in_jade_fire_3_s_in_a_row(self):
        for streak, want in ((2, "pass"), (3, "fail")):
            self.assertEqual(g7(every_index({"mech": {"jade_fire_streak_s_max": streak}}, range(3))).verdict, want)

    def test_a_bounds_that_runs_out_fails_whatever_its_length(self):
        """I3: the judge reads how each Bounds ended, never how long it lasted."""
        out = {"mech": {"bounds_casts": 2, "bounds_by_figments": 1, "bounds_expired": 1}}
        self.assertEqual(g7(every_index(out, range(3))).verdict, "fail")

    def test_one_bounds_cut_short_by_his_death_is_no_fail(self):
        """A8: a Bounds still up at the Sha's death ends unlogged; a second one not ended by figments fails."""
        self.assertEqual(g7(every_index({"mech": {"bounds_casts": 3, "bounds_by_figments": 2}}, range(3))).verdict,
                         "pass")
        self.assertEqual(g7(every_index({"mech": {"bounds_casts": 4, "bounds_by_figments": 2}}, range(3))).verdict,
                         "fail")

    def test_the_script_s_bounds_end_lines_must_match_the_mech_line(self):
        """A8 as scoped by A15: a run whose bounds_end lines disagree has no Bounds reading, named with both counts."""
        gate = g7({4: {"bounds": ["figments"]}, 6: {"bounds": ["figments"]}})
        self.assertEqual(gate.verdict, "no data")
        self.assertIn("run 5: bounds_end: the script's 1 figments and 0 expiry lines, the mech line's 2 and 0",
                      gate.detail)
        self.assertIn("run 7: bounds_end: the script's 1 figments and 0 expiry lines, the mech line's 2 and 0",
                      gate.detail)

    def test_a_bounds_mismatch_leaves_every_other_clause_judged(self):
        """A15 (review I2): only the Bounds clause goes unread; the run's bubble damage still fails G7."""
        self.assertEqual(g7({4: {"bounds": ["figments"], "mech": {"bubble_dmg": 3}}}).verdict, "fail")

    def test_an_expiry_from_either_source_fails_the_bounds_clause(self):
        """A20: the script's expiry line with the mech line's 0 expired, or the other way, is a Bounds that ran out."""
        script = {"bounds": ["figments", "figments", "expiry"]}
        self.assertEqual(g7(every_index(script, (0, 1, 2))).verdict, "fail")
        self.assertEqual(g7(every_index(script, (0, 1))).verdict, "pass")
        mech = {"bounds": ["figments", "figments"], "mech": {"bounds_expired": 1}}
        self.assertEqual(g7(every_index(mech, (0, 1, 2))).verdict, "fail")

    def test_release_doubt_at_most_once_and_touch_dispelled(self):
        self.assertEqual(g7(every_index({"mech": {"release_heals": 2}}, range(3))).verdict, "fail")
        self.assertEqual(g7(every_index({"mech": {"touch_dispels": 0}}, range(3))).verdict, "fail")
        self.assertEqual(g7(every_index({"mech": {"release_heals": 1}}, range(3))).verdict, "pass")

    def test_each_8_of_10_clause_at_its_count(self):
        """I6: two failing runs pass and three fail, for each clause on its own."""
        clauses = ({"hydro_members_max": 4}, {"wash_hits_max": 5}, {"jade_fire_streak_s_max": 3},
                   {"bounds_casts": 4, "bounds_by_figments": 2}, {"release_heals": 2}, {"touch_dispels": 0})
        for over in clauses:
            with self.subTest(over=over):
                self.assertEqual(g7(every_index({"mech": over}, (0, 6))).verdict, "pass")
                self.assertEqual(g7(every_index({"mech": over}, (0, 3, 6))).verdict, "fail")

    def test_one_8_of_10_row_counts_a_run_only_when_every_clause_passes(self):
        """A18 (review I5): Mari's row and the Sha's are one count each."""
        mari = {0: {"mech": {"hydro_members_max": 4}}, 1: {"mech": {"hydro_members_max": 4}},
                2: {"mech": {"wash_hits_max": 5}}, 3: {"mech": {"wash_hits_max": 5}}}
        self.assertEqual(g7(mari).verdict, "fail")
        sha = {0: {"mech": {"bounds_casts": 4, "bounds_by_figments": 2}},
               1: {"mech": {"bounds_casts": 4, "bounds_by_figments": 2}},
               2: {"mech": {"release_heals": 2}}, 3: {"mech": {"release_heals": 2}},
               4: {"mech": {"touch_dispels": 0}}, 5: {"mech": {"touch_dispels": 0}}}
        self.assertEqual(g7(sha).verdict, "fail")
        self.assertEqual(g7({0: {"mech": {"hydro_members_max": 4, "wash_hits_max": 5}},
                             1: {"mech": {"release_heals": 2, "touch_dispels": 0}}}).verdict, "pass")

    def test_a_run_without_the_kill_counts_against_its_row(self):
        """I6: three runs without a Mari kill fail Mari's row; two pass it, and leave the bars over every Mari kill
        short of the nine that rule E asks for."""
        lost = {"skip": ("mari",), "mech": {"done_mask": 14}}
        two = g7(every_index(lost, (0, 6)))
        self.assertRegex(two.detail, r"nobody hit by Wash Away more than 4 times 8/10 \(needs 8\)")
        self.assertEqual(two.verdict, "no data")
        self.assertEqual(g7(every_index(lost, (0, 3, 6))).verdict, "fail")

    def test_each_row_and_floored_ratio_counts_all_ten_runs(self):
        """A18, A14: a run without the kill stays in the row's ten, so the count reads 9/10, never 9/9."""
        detail = g7({0: {"skip": ("mari",), "mech": {"done_mask": 14}},
                     6: {"skip": ("liu",), "mech": {"done_mask": 11}},
                     7: {"skip": ("sha",), "mech": {"done_mask": 7}}}).detail
        self.assertNotIn("unread", detail)
        for row in ("Hydrolance on at most 3 members", "nobody in Jade Fire", "every Bounds ended"):
            with self.subTest(row=row):
                self.assertRegex(detail, re.escape(row) + r"[^;]* 9/10 \(needs 8\)")

    def test_hydrolance_pairs_are_reported(self):
        """A19 M6."""
        self.assertIn("pairs 40", g7().detail)

    def test_re_arms_are_counted_from_the_encounter_lines(self):
        """A21 Q5: the re-arms reported are the hydro_rearm lines in each Mari kill pull; the mech line has none."""
        detail = g7({0: {"rearms": 2}, 1: {"rearms": 1}, 2: {"mech": {"hydro_rearms": 9}}}).detail
        self.assertIn("(re-arms 3, pairs 40)", detail)

    def test_a_burst_cast_again_is_reported(self):
        """#785: the script writes burst_rearm each time Bubble Burst was lost and will be cast again; it moves no
        verdict. Kill pulls only, like the row's own readings and Hydrolance's re-arms."""
        gate = g7({0: {"bursts": 2, "wipes": ("mari",), "wipe_bursts": 4}, 1: {"bursts": 1}})
        self.assertEqual(gate.verdict, "pass")
        self.assertIn("(cast again after a loss: 3)", gate.detail)
        self.assertIn("(cast again after a loss: 0)", g7().detail)

    def test_a_known_fail_beats_an_unread_run(self):
        gate = g7({0: {"encounter": False}, 1: {"mech": {"bubble_dmg": 2}}})
        self.assertEqual(gate.verdict, "fail")


class XpTest(unittest.TestCase):
    def test_30_36_percent_at_its_edges(self):
        """C4: 30.36% passes and 29.9% fails; 537,390-644,868 are 30% and 36% of 1,791,300."""
        self.assertEqual((tjs.XP_RANGE, tjs.XP_NEEDED), ((537390, 644868), NEEDED_86))
        self.assertEqual((30 * NEEDED_86 // 100, 36 * NEEDED_86 // 100), tjs.XP_RANGE)
        for gained5, want in ((543839, "pass"), (535599, "fail"), (537390, "pass"), (644868, "pass"),
                              (644869, "fail")):
            with self.subTest(gained5=gained5):
                xp = [xp_line(1, "trial", gained5=gained5)] + [xp_line(m, "trial") for m in range(2, 6)]
                self.assertEqual(verdict_of("G10", a=set_a({7: {"xp": xp}})), want)

    def test_judged_per_variant(self):
        low = [xp_line(m, "trial", gained5=500000) for m in range(1, 6)]
        gate = judged(a=set_a(every_index({"xp": low}, range(5, 10))))["G10"]
        self.assertEqual(gate.verdict, "fail")
        self.assertIn("suns: 25/25", gate.detail)
        self.assertIn("trial: 0/25", gate.detail)

    def test_a_member_dead_at_a_paying_kill_is_skipped(self):
        """N-I3: the core pays a dead member nothing; that member is reported, not judged."""
        xp = [xp_line(1, "suns", gained5=100000, dead_kills=1)] + [xp_line(m, "suns") for m in range(2, 6)]
        gate = judged(a=set_a({0: {"xp": xp}}))["G10"]
        self.assertEqual(gate.verdict, "pass")
        self.assertIn("1 skipped", gate.detail)

    def test_a_clear_with_no_judged_member_is_no_data(self):
        dead = [xp_line(m, "suns", dead_kills=2) for m in range(1, 6)]
        self.assertEqual(verdict_of("G10", a=set_a({0: {"xp": dead}})), "no data")
        self.assertEqual(verdict_of("G10", a=set_a({0: {"xp": ()}})), "no data")

    def test_a_run_that_is_not_a_clear_gives_no_reading(self):
        """A7 (PM): it is left out; the variant's other clears are judged."""
        lost = {"skip": ("sha",), "mech": {"done_mask": 7}, "xp": ()}
        self.assertEqual(verdict_of("G10", a=set_a({0: lost})), "pass")

    def test_a_variant_with_no_judged_member_is_no_data(self):
        lost = {"skip": ("sha",), "mech": {"done_mask": 7}, "xp": ()}
        gate = judged(a=set_a(every_index(lost, range(5, 10))))["G10"]
        self.assertEqual(gate.verdict, "no data")
        self.assertIn("trial: no judged member", gate.detail)

    def test_a_known_fail_beats_a_variant_with_no_data(self):
        lost = {"skip": ("sha",), "mech": {"done_mask": 7}, "xp": ()}
        replace = every_index(lost, range(5, 10)) | {0: {"xp": [xp_line(m, "suns", gained5=1) for m in range(1, 6)]}}
        self.assertEqual(verdict_of("G10", a=set_a(replace)), "fail")

    def test_an_xp_line_at_another_level_or_need_is_malformed(self):
        for over in ({"level": 85}, {"needed": 1704400}):
            xp = [xp_line(1, "suns", **over)] + [xp_line(m, "suns") for m in range(2, 6)]
            self.assertEqual(verdict_of("G10", a=set_a({0: {"xp": xp}})), "no data", over)

    def test_the_lines_name_the_library_elites(self):
        self.assertIn("library elites 6", judged()["G10"].detail)

    def test_a_clear_needs_a_line_for_each_of_its_five_members(self):
        """A13 (review C2): a missing line with every present member in band is no data, named; a present member out
        of band fails whatever is missing."""
        four = [xp_line(m, "suns") for m in range(1, 5)]
        gate = judged(a=set_a({2: {"xp": four}}))["G10"]
        self.assertEqual(gate.verdict, "no data")
        self.assertIn("run 3: xp lines for 4 of 5 members", gate.detail)
        low = [xp_line(1, "suns", gained5=500000)] + [xp_line(m, "suns") for m in range(2, 5)]
        self.assertEqual(verdict_of("G10", a=set_a({2: {"xp": low}})), "fail")
        only_one = {"xp": [xp_line(1, "suns")]}
        self.assertEqual(verdict_of("G10", a=set_a(every_index(only_one, range(5)))), "no data")
        six = [xp_line(m, "suns") for m in range(1, 5)] + [xp_line(6, "suns")]
        self.assertEqual(verdict_of("G10", a=set_a({2: {"xp": six}})), "no data")

    def test_a_line_without_its_member_or_paid_kills_is_read_as_before(self):
        """The Jade Serpent's lines have always named both; one without them is no line of the contract, and the run
        has no reading (2026-12-24)."""
        for name in ("member", "paying_kills", "dead_kills"):
            for first in ({}, {"gained5": 500000}):
                whole = [xp_line(1, "suns", **first)] + [xp_line(m, "suns") for m in range(2, 6)]
                torn = whole[:4] + [re.sub(rf" {name}=\S+", "", whole[4])]
                gate = judged(a=set_a({0: {"xp": torn}}))["G10"]
                self.assertEqual(gate.verdict, "no data", (name, first))
                self.assertIn(f"no {name}", gate.detail)

    def test_a_damaged_share_of_five_is_na(self):
        """Coordinator, 2026-12-24: it takes a pass away and never hides another member's fail."""
        for torn in ("x", "", "-1", "60000O", "na", None):
            with self.subTest(torn=torn):
                lines = [xp_line(m, "suns", **({"gained5": torn} if m == 2 else {})) for m in range(1, 6)]
                if torn is None:
                    lines = [line.replace(" gained5=None", "") for line in lines]
                gate = judged(a=set_a({0: {"xp": lines}}))["G10"]
                self.assertEqual(gate.verdict, "no data")
                self.assertIn("run 1: no share of five for member 2", gate.detail)
                low = lines[:4] + [xp_line(5, "suns", gained5=500000)]
                self.assertEqual(verdict_of("G10", a=set_a({0: {"xp": low}})), "fail")
                dead = lines[:4] + [xp_line(5, "suns", gained5=500000, dead_kills=1)]
                self.assertEqual(verdict_of("G10", a=set_a({0: {"xp": dead}})), "no data")

    def test_an_xp_line_for_another_member_is_named(self):
        """#710 review r2 m4: a sixth member's line beside members 1-5 is no data, naming member 6, never "5 of 5"."""
        extra = [xp_line(m, "suns") for m in range(1, 7)]
        gate = judged(a=set_a({2: {"xp": extra}}))["G10"]
        self.assertEqual(gate.verdict, "no data")
        self.assertIn("run 3: an xp line for member 6, not one of members 1-5", gate.detail)
        self.assertNotIn("5 of 5", gate.detail)
        short = [xp_line(m, "suns") for m in range(1, 5)] + [xp_line(6, "suns")]
        detail = judged(a=set_a({2: {"xp": short}}))["G10"].detail
        self.assertIn("run 3: xp lines for 4 of 5 members", detail)
        self.assertIn("run 3: an xp line for member 6, not one of members 1-5", detail)

    def test_a_mismatched_run_left_out_is_named(self):
        """A19 M5: a non-clear that told another variant is named, not dropped without a word."""
        lost = {"variant": "trial", "skip": ("sha",), "mech": {"done_mask": 7}, "xp": ()}
        self.assertIn("run 1", judged(a=set_a({0: lost}))["G10"].detail)


# Runs that ended before a fight or a door, as the observer writes them: with Lorewalker dead alone, with him and Mari
# dead, and with Liu dead too.
AT_MARI = {"skip": ("mari", "liu", "sha"),
           "mech": {"done_mask": 2, "door_mari_samples": 0, "door_sha_samples": 0, "twin_opened": 0, "twin_after_ms": 0,
                    "exits_opened": 0, "exits_after_ms": 0, "kill17_ms": 0, "liu_summoned": 0, "liu_after_ms": 0,
                    "bubble_gone_seen": 0, "waters_ticks": 0, "waters_hits": 0, "waters_hits_wading": 0,
                    "touch_applications": 0,
                    "touch_holders_max": 0, "nothingness_pulses": 0, "nothingness_hits": 0}}
AT_LOREWALKER = {"skip": ("lorewalker", "liu", "sha"),
                 "mech": {**AT_MARI["mech"], "done_mask": 1, "door_mari_samples": 150, "bubble_gone_seen": 1,
                          "waters_ticks": 30, "waters_hits": 6, "waters_hits_wading": 6}}
AT_COURTYARD = {"skip": ("liu", "sha"),
                "mech": {**AT_LOREWALKER["mech"], "done_mask": 3, "twin_opened": 1, "twin_after_ms": 1000,
                         "exits_opened": 1, "exits_after_ms": 1000}}
AT_SHA = {"skip": ("sha",), "mech": {"done_mask": 7, "door_sha_samples": 0, "touch_applications": 0,
                                     "touch_holders_max": 0, "nothingness_pulses": 0, "nothingness_hits": 0}}


class LateFightTest(unittest.TestCase):
    """Rule E (owner, 2026-12-24): a bar on a fight a run may not reach reads the runs that reached it, and needs nine
    of set A's ten."""
    # gate, a run that never got there, a run that breaks the bar, and what names the first (C1, C2 and C6)
    BARS = (("C1", AT_MARI, {"door_mari_wrong": 1}, "no Mari pull"),
            ("C1", AT_LOREWALKER, {"twin_after_ms": 2001}, "Mari and Lorewalker not both done"),
            ("C1", AT_SHA, {"door_sha_wrong": 1}, "no Sha pull"),
            ("C2", AT_COURTYARD, {"liu_after_ms": 10001}, "closed before its 17th courtyard kill"),
            ("C6", AT_MARI, {"waters_hits_dry": 1}, "no Mari pull"),
            ("C3", AT_MARI, {"mari_loot": 0}, None), ("C3", AT_LOREWALKER, {"lore_loot": 0}, None),
            ("C3", AT_COURTYARD, {"liu_loot": 0}, None), ("C4", AT_SHA, {"figments_wrong": 1}, None),
            ("C5", AT_MARI, {"water4_to_burst_ms": 7001}, None),
            ("C5", AT_COURTYARD, {"breath_to_done_ms": 10001}, None),
            ("C8", AT_SHA, {"touch_holders_max": 2}, None), ("G7", AT_MARI, {"bubble_dmg": 1}, None),
            ("G7", AT_LOREWALKER, {"zao_corrupted": 0}, None), ("G7", AT_COURTYARD, {"essence_pct": "71.00"}, None),
            ("G12", AT_LOREWALKER, {"sun_ms_max": 60001}, None))

    def test_nine_clean_runs_and_one_that_never_got_there_pass(self):
        for name, lost, _, why in self.BARS:
            for at in (3, 7):
                with self.subTest(gate=name, skip=lost["skip"], at=at):
                    gate = judged(a=set_a({at: lost}))[name]
                    self.assertEqual(gate.verdict, "pass", gate.detail)
                    if why:
                        self.assertIn(f"9 of 10 runs got there (needs 9), not run {at + 1} ({why})", gate.detail)

    def test_eight_clean_runs_are_no_data(self):
        for name, lost, _, why in self.BARS:
            with self.subTest(gate=name, skip=lost["skip"]):
                gate = judged(a=set_a({3: lost, 7: lost}))[name]
                self.assertEqual(gate.verdict, "no data", gate.detail)
                self.assertIn("8 of 10", gate.detail)
                if why:
                    self.assertIn(f"not run 4 ({why}), run 8 ({why})", gate.detail)

    def test_a_breach_fails_at_any_count_and_beside_an_unread_run(self):
        for name, lost, bad, _ in self.BARS:
            for others in ({3: lost}, {3: lost, 7: lost}, {3: {"mech": False}}, {i: lost for i in range(1, 10)}):
                with self.subTest(gate=name, bad=bad, others=sorted(others)):
                    self.assertEqual(verdict_of(name, a=set_a({**others, 0: {"mech": bad}})), "fail")

    def test_an_unread_run_is_not_one_that_never_got_there(self):
        """Its lines are lost, or a later fight of it says that it did get there."""
        for name, lost, _, why in self.BARS:
            with self.subTest(gate=name, skip=lost["skip"]):
                self.assertEqual(verdict_of(name, a=set_a({3: {"mech": False}})), "no data")
        for name, over in (("C1", {"skip": ("mari",), "mech": {"done_mask": 14, "door_mari_samples": 0}}),
                           ("C1", {"skip": ("lorewalker",), "mech": {"done_mask": 13}}),
                           ("C1", {**AT_SHA, "mech": {**AT_SHA["mech"], "door_sha_samples": 5}}),
                           ("C2", {"mech": {"kill17_ms": 0, "liu_summoned": 0, "liu_after_ms": 0}}),
                           ("C6", {"mech": {"waters_ticks": 0}})):
            with self.subTest(gate=name, over=over):
                gate = judged(a=set_a({3: over}))[name]
                self.assertEqual(gate.verdict, "no data")
                self.assertRegex(gate.detail, "run 4.* no reading|below the floor")

    def test_a_fight_line_alone_says_that_the_run_got_there(self):
        """Every encounter line of the boss is lost, in a run that wiped on it."""
        cut = {"lethal_seen": 0, "lethal_to_breath_ms": 0, "breath_to_done_ms": 0}
        mari = {"waters": 2, "burst": 0, "water4_to_burst_ms": 0, "burst_end_to_bubble_gone_ms": 0}
        for name, lost, boss, over in (("C1", AT_MARI, "mari", mari), ("C6", AT_MARI, "mari", mari),
                                       ("C1", AT_LOREWALKER, "liu", cut), ("C2", AT_COURTYARD, "liu", cut),
                                       ("C1", AT_SHA, "sha", {}), ("C8", AT_SHA, "sha", {})):
            with self.subTest(gate=name, boss=boss):
                whole = set_run(**{**lost, "wipes": (boss,), "mech": {**lost["mech"], **over}})
                torn = [x for x in whole.lines if not ("tjs_encounter" in x and f"boss={boss}" in x)]
                gate = judged(a=set_a({3: {"log": torn}}))[name]
                self.assertEqual(gate.verdict, "no data", gate.detail)
                self.assertNotIn("dojo_tjs_mech", gate.detail)
        torn = [x.replace("touch_holders_max=0", "touch_holders_max=2") for x in torn]
        self.assertEqual(verdict_of("C8", a=set_a({3: {"log": torn}})), "fail")

    def with_mech(self, lost, **mech):
        return {**lost, "mech": {**lost["mech"], **mech}}

    def test_a_run_behind_the_doors_got_past_mari_and_lorewalker(self):
        """Review of #804, I1: nothing is lost here. The run cleared the courtyard, or a door to it stood open, without
        a pull of Mari, or with only one of the two done."""
        for trace in ({"kill17_ms": 900000, "liu_summoned": 1}, {"kill17_ms": 900000}, {"liu_summoned": 1},
                      {"twin_opened": 1}, {"exits_opened": 1}):
            with self.subTest(trace=trace):
                gates_ = judged(a=set_a({3: self.with_mech(AT_MARI, **trace)}))
                for name in ("C1", "C6"):
                    self.assertEqual(gates_[name].verdict, "no data", gates_[name].detail)
                self.assertIn("run 4: no Mari pull, though she, the courtyard or a later boss may have been reached",
                              gates_["C1"].detail)
                self.assertIn("10 of 10 runs got there", gates_["C6"].detail)
                gate = judged(a=set_a({3: self.with_mech(AT_LOREWALKER, **trace)}))["C1"]
                self.assertEqual(gate.verdict, "no data", gate.detail)
                self.assertIn("run 4: Mari and Lorewalker not both done, though the courtyard or a later boss "
                              "may have been reached", gate.detail)

    def test_an_end_line_alone_says_that_the_run_got_there(self):
        """The observer's other line for a pull, when the script's and the fight line are lost."""
        for name, lost, boss in (("C1", AT_MARI, "mari"), ("C6", AT_MARI, "mari"), ("C1", AT_LOREWALKER, "liu"),
                                 ("C2", AT_COURTYARD, "liu"), ("C1", AT_SHA, "sha"), ("C8", AT_SHA, "sha")):
            for end in (" result=reset ms=21500 boss_pct=99.50 alive=5 home_yd=53.40 evade=boundary", ""):
                with self.subTest(gate=name, boss=boss, end=end):
                    line = f"dojo_tjs_end instance=7 pull=1 boss={boss}{end}"
                    gate = judged(a=set_a({3: {**lost, "extra": (line,)}}))[name]
                    self.assertEqual(gate.verdict, "no data", gate.detail)

    def test_a_torn_fight_line_or_the_last_pulls_fields_say_that_the_run_got_there(self):
        """The boss's encounter lines are lost and its fight line is cut, after the boss or before its name ends. Then
        the mech line still has the fields of the last pull."""
        mari = {"waters": 2, "burst": 0, "water4_to_burst_ms": 0, "burst_end_to_bubble_gone_ms": 0}
        liu = {"lethal_seen": 0, "lethal_to_breath_ms": 0, "breath_to_done_ms": 0}
        for name, lost, boss, last in (("C1", AT_MARI, "mari", mari), ("C6", AT_MARI, "mari", mari),
                                       ("C1", AT_LOREWALKER, "liu", liu), ("C2", AT_COURTYARD, "liu", liu)):
            for cut, over in ((boss, {}), (boss[:2], last)):
                with self.subTest(gate=name, boss=boss, cut=cut):
                    torn = self.with_mech(lost, **over) | {"extra": (f"dojo_tjs_fight boss={cut}",)}
                    gate = judged(a=set_a({3: torn}))[name]
                    self.assertEqual(gate.verdict, "no data", gate.detail)
                    self.assertNotIn("dojo_tjs_mech", gate.detail)

    def test_what_the_sha_s_pulls_count_says_that_the_run_got_to_his_door(self):
        """His door never loaded and every line of the pull is lost. C8 doesn't take these counts for a pull: A20."""
        for count in ("touch_applications", "touch_holders_max", "nothingness_pulses", "nothingness_hits"):
            with self.subTest(count=count):
                gates_ = judged(a=set_a({3: self.with_mech(AT_SHA, **{count: 1})}))
                self.assertEqual(gates_["C1"].verdict, "no data", gates_["C1"].detail)
                self.assertEqual(gates_["C8"].verdict, "pass", gates_["C8"].detail)

    def test_what_mari_s_pulls_count_says_that_the_run_got_to_her(self):
        for count in ("bubble_stuck_pulls", "bubble_gone_seen", "waters_ticks", "waters_hits", "waters_hits_unknown",
                      "waters_hits_dry"):
            with self.subTest(count=count):
                gates_ = judged(a=set_a({3: self.with_mech(AT_MARI, **{count: 1})}))
                self.assertEqual(gates_["C1"].verdict, "no data", gates_["C1"].detail)
                self.assertEqual(gates_["C6"].verdict, "fail" if count == "waters_hits_dry" else
                                 "pass" if count == "waters_ticks" else "no data", gates_["C6"].detail)

    def test_a_run_whose_encounters_cannot_be_read_never_counts_as_not_there(self):
        """C2 and C6 read the mech line alone, which cannot say whether a later boss was fought."""
        for name, lost in (("C2", AT_COURTYARD), ("C6", AT_MARI)):
            self.assertEqual(verdict_of(name, a=set_a({3: {**lost, "encounter": False}})), "no data", name)


class SunsTest(unittest.TestCase):
    def test_two_misses_in_five_suns_kills_name_l2(self):
        miss = {"mech": {"sun_ms_max": 61000}}
        gate = judged(a=set_a(every_index(miss, (0, 3))))["G12"]
        self.assertEqual(gate.verdict, "fail")
        self.assertIn("L1 out, build L2", gate.detail)
        gate = judged(a=set_a({0: miss}))["G12"]
        self.assertEqual(gate.verdict, "fail")
        self.assertNotIn("L2", gate.detail)

    def test_each_reading(self):
        for over, want in (({"sun_ms_max": 60000}, "pass"), ({"sha_ms_max": 30000}, "pass"),
                           ({"sha_ms_max": 30001}, "fail"), ({"shas_melee_hit": 1}, "fail")):
            with self.subTest(over=over):
                self.assertEqual(verdict_of("G12", a=set_a({2: {"mech": over}})), want)

    def test_every_suns_kill_releases_five_haunting_shas(self):
        """A17 (review I4): five suns, each releasing one Sha (Instance.cpp:77, 272-275, 631-634); any other count
        fails, with or without each released Sha's melee hit."""
        for released in (0, 4, 6):
            with self.subTest(released=released):
                over = {"shas_released": released, "shas_melee_hit": released}
                self.assertEqual(verdict_of("G12", a=set_a({2: {"mech": over}})), "fail")

    def test_a_broken_reading_below_the_floor_is_a_miss_toward_l2(self):
        """A14: two suns kills below the floor, each with a sun past 60 s, build L2."""
        miss = {"mech": {"suns_selectable": 4, "sun_ms_max": 90000}}
        self.assertIn("L1 out, build L2", judged(a=set_a(every_index(miss, (0, 3))))["G12"].detail)

    def test_a_mismatched_run_reads_nothing_for_g12(self):
        """I6 (A9): a suns run that told the trial is named and unread, even with a failing sun reading."""
        over = {"variant": "trial", "mech": {"suns_selectable": 5, "sun_ms_max": 90000, "shas_released": 5,
                                             "shas_melee_hit": 5}}
        gate = judged(a=set_a({0: over}))["G12"]
        self.assertEqual(gate.verdict, "no data")
        self.assertIn("run 1: variant: told trial, forced suns", gate.detail)

    def test_the_trial_s_runs_are_not_read(self):
        self.assertEqual(verdict_of("G12", a=set_a({6: {"mech": {"sun_ms_max": 99000, "suns_selectable": 0}}})),
                         "pass")


class DoorsTest(unittest.TestCase):
    def test_the_twin_dragons_door_and_the_exits_within_2_s(self):
        for over, want in (({"twin_after_ms": 2000, "exits_after_ms": 2000}, "pass"), ({"twin_after_ms": 2001}, "fail"),
                           ({"exits_after_ms": 2001}, "fail"), ({"twin_opened": 0, "twin_after_ms": 500}, "fail"),
                           ({"exits_opened": 0, "exits_after_ms": 500}, "fail")):
            with self.subTest(over=over):
                self.assertEqual(verdict_of("C1", a=set_a({1: {"mech": over}})), want)

    def test_mari_s_and_the_sha_s_doors(self):
        for over in ({"door_mari_wrong": 1}, {"door_sha_wrong": 1}):
            self.assertEqual(verdict_of("C1", a=set_a({1: {"mech": over}})), "fail", over)

    def test_a_door_never_read_in_its_boss_s_fight_is_no_data(self):
        """Gate audit: a door that was never loaded while its boss fought is no reading in that run, never a door that
        was right; a wrong sample anywhere still fails, whatever else was not read."""
        for field in ("door_mari", "door_sha"):
            with self.subTest(field=field):
                blank = {"mech": {f"{field}_samples": 0}}
                gate = judged(a=set_a({3: blank}))["C1"]
                self.assertEqual(gate.verdict, "no data")
                self.assertIn("run 4", gate.detail)
                self.assertEqual(verdict_of("C1", a=set_a({3: {"mech": {f"{field}_samples": 1}}})), "pass")
                self.assertEqual(verdict_of("C1", a=set_a({3: blank, 5: {"mech": {f"{field}_wrong": 2}}})), "fail")
                self.assertEqual(verdict_of("C1", a=set_a({3: {"mech": {f"{field}_samples": 0,
                                                                       f"{field}_wrong": 2}}})), "fail")

    def test_a_run_that_never_pulled_mari_says_so(self):
        """Review of #780, Minor 3: with no fight there was no door to load."""
        gate = judged(a=set_a({3: AT_MARI}))["C1"]
        self.assertIn("not run 4 (no Mari pull)", gate.detail)
        self.assertNotIn("in Mari's fight", gate.detail)

    def test_without_lorewalker_s_done_the_twin_door_has_no_reading(self):
        """I6 (A5): Mari done, the Sha engaged and done, Lorewalker not: only 213544's reading is missing."""
        gate = judged(a=set_a({3: {"skip": ("lorewalker",), "mech": {"done_mask": 13}}}))["C1"]
        self.assertEqual(gate.verdict, "no data")
        self.assertIn("run 4", gate.detail)

    def test_a_door_opened_before_the_second_done_fails(self):
        """A19 M10, A20: doors_early fails C1, even in a run where neither boss reached DONE."""
        self.assertEqual(verdict_of("C1", a=set_a({1: {"mech": {"doors_early": 1}}})), "fail")
        early = {"skip": ("mari", "lorewalker", "liu", "sha"), "wipes": ("mari",),
                 "mech": {"done_mask": 0, "doors_early": 1}}
        self.assertEqual(verdict_of("C1", a=set_a({1: early})), "fail")

    def test_every_run_without_a_reading_is_named(self):
        """A19 M5."""
        early = {"skip": ("lorewalker", "liu", "sha"), "mech": {"done_mask": 1}}
        gate = judged(a=set_a(every_index(early, (2, 4))))["C1"]
        self.assertIn("run 3", gate.detail)
        self.assertIn("run 5", gate.detail)

    def test_c1_is_the_and_of_its_clauses(self):
        """PM: the restart's doors (C1-S2) and the Scroll's return (C1-S4) are C1's own clauses."""
        self.assertEqual(verdict_of("C1", stimuli=clean() | {"restart": [restart(exits_open=0)]}), "fail")
        no_decay = clean() | {"lorewalker-wipe": [lorewalker(c) for c in tjs.REGISTERED_CASES]}
        self.assertEqual(verdict_of("C1", stimuli=no_decay), "no data")


class LiuSummonTest(unittest.TestCase):
    def test_a_summoned_liu_within_10_s(self):
        for over, want in (({"liu_after_ms": 10000}, "pass"), ({"liu_after_ms": 10001}, "fail"),
                           ({"liu_summoned": 0, "liu_after_ms": 12000}, "fail")):
            with self.subTest(over=over):
                self.assertEqual(verdict_of("C2", a=set_a({2: {"mech": over}})), want)

    def test_a_run_closed_before_its_17th_kill_or_within_10_s_of_it_is_no_data(self):
        for over in ({"liu_summoned": 0, "liu_after_ms": 9000}, {"kill17_ms": 0, "liu_summoned": 0,
                                                                 "liu_after_ms": 0}):
            with self.subTest(over=over):
                self.assertEqual(verdict_of("C2", a=set_a({2: {"mech": over}})), "no data")

    def test_no_liu_at_exactly_10_s_fails(self):
        """A19 M1: open the full 10 s past the 17th kill without her is a fail."""
        self.assertEqual(verdict_of("C2", a=set_a({2: {"mech": {"liu_summoned": 0, "liu_after_ms": 10000}}})), "fail")
        self.assertEqual(verdict_of("C2", a=set_a({2: {"mech": {"liu_summoned": 0, "liu_after_ms": 9999}}})),
                         "no data")

    def test_every_run_without_a_reading_is_named(self):
        """A19 M5."""
        closed = {"mech": {"kill17_ms": 0, "liu_summoned": 0, "liu_after_ms": 0}}
        gate = judged(a=set_a(every_index(closed, (2, 7))))["C2"]
        self.assertIn("run 3", gate.detail)
        self.assertIn("run 8", gate.detail)

    def test_c2_ands_the_restart_s_summon(self):
        self.assertEqual(verdict_of("C2", stimuli=clean() | {"restart": [restart(liu_ms=10001)]}), "fail")


class CreditTest(unittest.TestCase):
    def test_every_kill_s_loot_and_credit(self):
        for at, over in ((0, {"mari_loot": 0}), (0, {"mari_credit": 0}), (0, {"liu_loot": 0}), (0, {"liu_credit": 0}),
                         (0, {"lore_credit": 0}), (0, {"lore_loot": 0}), (0, {"lore_holder": 59051}),
                         (6, {"lore_holder": 58826}), (6, {"first_loot_empty": 0})):
            with self.subTest(at=at, over=over):
                self.assertEqual(verdict_of("C3", a=set_a({at: {"mech": over}})), "fail")
        self.assertEqual(verdict_of("C3", a=set_a({6: {"mech": {"lore_holder": 59051}}})), "pass")


class FigmentsTest(unittest.TestCase):
    def test_five_figments_with_a_member_dead_fail(self):
        self.assertEqual(verdict_of("C4", a=set_a({4: {"mech": {"figments_expected": 4, "figments_made": 5}}})),
                         "fail")

    def test_a_sha_kill_without_a_bounds_is_no_data(self):
        none = {"bounds_casts": 0, "bounds_by_figments": 0, "figments_expected": 0, "figments_made": 0}
        self.assertEqual(verdict_of("C4", a=set_a({4: {"mech": none}})), "no data")

    def test_each_bounds_reads_on_its_own(self):
        """A19 M3: one Bounds' extra figment cannot cancel another's missing one; figments_wrong counts them."""
        self.assertEqual(verdict_of("C4", a=set_a({4: {"mech": {"figments_wrong": 2}}})), "fail")
        self.assertEqual(verdict_of("C4", a=set_a({4: {"mech": {"figments_wrong": 0}}})), "pass")

    def test_the_stunned_member_is_said_to_be_checked_by_no_run(self):
        """Gate audit: no line reads a stunned member's figment; only TjsScripts_FigmentSummonIsTriggered holds it."""
        for a in (None, set_a({4: {"mech": {"figments_wrong": 2}}})):
            gate = (judged() if a is None else judged(a=a))["C4"]
            self.assertIn("a stunned member's figment: nothing to check in a run", gate.detail)

    def test_c4_ands_s5(self):
        self.assertEqual(verdict_of("C4", stimuli=clean() | {"figments": [figments(figments_made=5)]}), "fail")
        self.assertEqual(verdict_of("G7", stimuli=clean() | {"figments": [bounds(back_ms=30000), figments()]}), "fail")
        self.assertEqual(verdict_of("G7", stimuli=clean() | {"figments": [figments()]}), "no data")


class StuckGuardTest(unittest.TestCase):
    def test_mari_10_5_s_from_the_fourth_water_and_1_5_s_after_the_burst(self):
        for gone, want in ((1500, "pass"), (2000, "pass"), (2500, "fail")):
            over = {"water4_to_burst_ms": 5000, "burst_end_to_bubble_gone_ms": gone}
            self.assertEqual(verdict_of("C5", a=set_a({3: {"mech": over}})), want, gone)
        for over, want in (({"water4_to_burst_ms": 7000}, "pass"), ({"water4_to_burst_ms": 7001}, "fail"),
                           ({"burst": 0}, "fail")):
            self.assertEqual(verdict_of("C5", a=set_a({3: {"mech": over}})), want, over)

    def stuck_mari(self, wiped=True, **mech):
        """A run whose last Mari pull never reached DONE, Lorewalker done, and so no courtyard. It wiped, or the run was
        stopped in it."""
        shut = {k: v for k, v in AT_COURTYARD["mech"].items() if k not in AT_MARI["mech"] or not k.startswith("door_")}
        fields = shut | {"done_mask": 2, "waters": 4} | na_of("mari", fought=True) | mech
        lines = run_lines("suns", skip=("liu", "sha"), mech=fields)
        if wiped:
            at = next(i for i, line in enumerate(lines) if line.startswith("tjs_encounter boss=mari event=done"))
            lines.insert(at, enc("mari", "wipe", 150000, 0, 5))
        lines = unkilled(lines, "mari")
        return judged(a=set_a({3: {"log": lines, "record": set_run(skip=AT_MARI["skip"]).record}}))["C5"]

    def test_a_run_that_was_stopped_in_her_pull_is_not_left_out(self):
        """PM, 2026-12-31 (review of #884, I1): no line tells the end of it. A stuck bubble still fails."""
        for mech in (dict(burst=1, burst_end_to_bubble_gone_ms=300, bubble_gone_seen=1), dict(waters=3, burst=0)):
            with self.subTest(mech=mech):
                self.assertEqual(self.stuck_mari(**mech).verdict, "pass")
                gate = self.stuck_mari(wiped=False, **mech)
                self.assertEqual(gate.verdict, "no data")
                self.assertIn("run 4 may not be left out: no line tells the end of mari's pull", gate.detail)
        self.assertEqual(self.stuck_mari(wiped=False, burst=0, water4_to_burst_ms=7001).verdict, "fail")

    def test_mari_stuck_without_her_bubble_burst_fails(self):
        """A12 (review C1): the last Mari pull saw the fourth water die and no Bubble Burst; past 7 s, read long to
        the pull's close, it fails; closed sooner, it is no data and named."""
        for ms, want in ((600000, "fail"), (7001, "fail"), (7000, "no data"), (6000, "no data")):
            with self.subTest(ms=ms):
                gate = self.stuck_mari(burst=0, water4_to_burst_ms=ms)
                self.assertEqual(gate.verdict, want)
                if want == "no data":
                    self.assertIn(f"run 4: Mari's last pull closed {ms / 1000:.3f} s after the fourth water, no reading",
                                  gate.detail)

    def test_mari_stuck_in_her_bubble_after_the_burst_fails(self):
        """A20, A22 N1: Bubble Burst came; 106062 on past 2 s, read long to the close, fails with or without
        bubble_gone_seen. At or under 2 s, the flag reads it not stuck: the run has no Mari kill, adds nothing to C5
        and is named; without the flag it is no data, named (A20 stands)."""
        for flag in (0, 1):
            for gone in (600000, 2001):
                with self.subTest(flag=flag, gone=gone):
                    self.assertEqual(self.stuck_mari(burst=1, burst_end_to_bubble_gone_ms=gone,
                                                     bubble_gone_seen=flag).verdict, "fail")
        for gone in (300, 2000):
            with self.subTest(gone=gone):
                gate = self.stuck_mari(burst=1, burst_end_to_bubble_gone_ms=gone, bubble_gone_seen=1)
                self.assertEqual(gate.verdict, "pass")
                self.assertIn(f"run 4: no Mari kill, her bubble gone {gone / 1000:.3f} s after Bubble Burst's end, "
                              "not stuck", gate.detail)
                gate = self.stuck_mari(burst=1, burst_end_to_bubble_gone_ms=gone, bubble_gone_seen=0)
                self.assertEqual(gate.verdict, "no data")
                self.assertIn(f"run 4: Mari's last pull closed {gone / 1000:.3f} s after Bubble Burst's end, no "
                              "reading", gate.detail)

    def test_a_late_bubble_burst_without_her_done_fails(self):
        """A22 N1: a Burst more than 7 s after the fourth water is a reading that breaks C5, whatever the bubble did
        after it."""
        for flag in (0, 1):
            for late, want in ((9000, "fail"), (7001, "fail"), (7000, "pass" if flag else "no data")):
                with self.subTest(flag=flag, late=late):
                    gate = self.stuck_mari(burst=1, water4_to_burst_ms=late, burst_end_to_bubble_gone_ms=300,
                                           bubble_gone_seen=flag)
                    self.assertEqual(gate.verdict, want)

    def test_a_last_mari_pull_short_of_four_waters_is_not_read(self):
        self.assertEqual(self.stuck_mari(waters=3, burst=0, water4_to_burst_ms=600000).verdict, "pass")

    def test_any_stuck_mari_pull_of_the_run_fails(self):
        """A20: bubble_stuck_pulls counts every Mari pull that met either stuck case, the wiped ones included."""
        self.assertEqual(verdict_of("C5", a=set_a({3: {"mech": {"bubble_stuck_pulls": 1}}})), "fail")

    def test_a_mari_kill_short_of_four_waters_is_unread_for_c5(self):
        """I6: C5 reads the pull whose fourth water died; G7 fails a kill with three."""
        over = {"mech": {"waters": 3, "burst": 1, "water4_to_burst_ms": 600000}}
        self.assertEqual(verdict_of("C5", a=set_a({3: over})), "no data")

    def test_liu_done_within_10_s_of_the_breath(self):
        """I16: a DONE 11 s after the breath fails."""
        for over, want in (({"breath_to_done_ms": 11000}, "fail"), ({"breath_to_done_ms": 10000}, "pass"),
                           ({"lethal_to_breath_ms": 15001}, "fail"), ({"lethal_to_breath_ms": 15000}, "pass")):
            self.assertEqual(verdict_of("C5", a=set_a({3: {"mech": over}})), want, over)

    def test_a_liu_kill_without_her_lethal_hit_seen_is_unread_for_c5(self):
        """A21 Q17: the 0 written when no lethal hit was seen never reads as a pass; a known fail still stands."""
        blind = {"mech": {"lethal_seen": 0, "lethal_to_breath_ms": 0}}
        gate = judged(a=set_a({4: blind}))["C5"]
        self.assertEqual(gate.verdict, "no data")
        self.assertIn("run 5: no lethal hit seen, no reading", gate.detail)
        self.assertEqual(verdict_of("C5", a=set_a({4: blind, 6: {"mech": {"lethal_to_breath_ms": 15001}}})), "fail")

    def test_a_blind_liu_kill_keeps_its_known_fails(self):
        """A22 N2: with lethal_seen=0, a no_kill or no_breath guard's kill fails, and so does a DONE more than 10 s
        after the breath; only the lethal hit's time is unread, so the rest is no data, named."""
        blind = {"lethal_seen": 0, "lethal_to_breath_ms": 0}
        for over, notes, want in (({}, ("no_kill",), "fail"), ({}, ("no_breath",), "fail"),
                                  ({}, ("no_killer",), "no data"), ({"breath_to_done_ms": 10001}, (), "fail"),
                                  ({"breath_to_done_ms": 10000}, (), "no data")):
            with self.subTest(over=over, notes=notes):
                gate = judged(a=set_a({4: {"mech": blind | over, "liu_notes": notes}}))["C5"]
                self.assertEqual(gate.verdict, want)
                if want == "no data":
                    self.assertIn("run 5: no lethal hit seen, no reading", gate.detail)

    def test_a_guard_s_kill_fails_but_a_waiting_kill_is_no_retry(self):
        """A10: no_kill and no_breath fail the kill; no_killer is not an I16 retry."""
        for reason, want in (("no_killer", "pass"), ("no_kill", "fail"), ("no_breath", "fail")):
            self.assertEqual(verdict_of("C5", a=set_a({3: {"liu_notes": (reason,)}})), want, reason)

    def test_a_liu_kill_without_her_beaten_line_is_unread_for_c5(self):
        """A29 (gate rule H): a pull that stops after she was beaten shows by that line alone, so a kill without it says
        that the line can't be trusted. One of an earlier pull is not the kill's. A known fail still stands."""
        def without(over=None, extra=()):
            beaten = "tjs_encounter boss=liu event=beaten "
            log = [ln for ln in run_lines("suns", **(over or {})) if not ln.startswith(beaten)]
            at = log.index(enc("liu", "engage"))
            return {4: {"log": [*log[:at], *extra, *log[at:]]}}
        earlier = (enc("liu", "engage"), enc("liu", "beaten", 30000), enc("liu", "wipe", 40000, 0, 5),
                   "dojo_tjs_fight boss=liu pull=1 result=wipe ms=40000 tank_loss_pct_s=4.00 variant=none")
        for extra in ((), earlier):
            with self.subTest(extra=extra):
                gate = judged(a=set_a(without(extra=extra)))["C5"]
                self.assertEqual(gate.verdict, "no data")
                self.assertIn("run 5: no beaten line in Liu's kill pull, no reading", gate.detail)
        late = without({"mech": {"breath_to_done_ms": 10001}})
        self.assertEqual(verdict_of("C5", a=set_a(late)), "fail")

    def test_liu_left_30_s_past_the_lethal_hit_without_her_done_fails(self):
        """A10: both times read long to the close; 30 s past her lethal hit without DONE fails, less is no data."""
        for lethal, breath, want in ((20000, 10000, "fail"), (25000, 4000, "no data")):
            with self.subTest(lethal=lethal, breath=breath):
                mech = {"done_mask": 3, "lethal_to_breath_ms": lethal, "breath_to_done_ms": breath} | na_of("liu", True)
                log = unkilled(run_lines("suns", skip=("sha",), mech=mech), "liu")
                self.assertEqual(verdict_of("C5", a=set_a({3: {"log": log}})), want)


class KillFieldsNaTest(unittest.TestCase):
    """PM 2026-12-23 (three's finding): a boss's kill fields are na in a run without its kill, never a measured 0."""

    def parsed(self, **kw):
        return tjs._Parsed.of(set_run("suns", forced="suns", **kw), 4, True)

    def test_the_kill_fields_are_the_observer_s_47_and_the_last_pull_ones_its_7(self):
        self.assertEqual({b: set(f) for b, f in tjs.KILL_FIELDS.items()}, {b: set(f) for b, f in KILL_FIELDS.items()})
        self.assertEqual({b: set(f) for b, f in tjs.LAST_PULL.items()}, {b: set(f) for b, f in LAST_PULL.items()})
        every = {f for fields in KILL_FIELDS.values() for f in fields}
        self.assertEqual(len(every), 47)
        for name, kind in tjs.MECH.items():
            self.assertEqual(isinstance(kind, str) and kind.endswith("|na"), name in every, name)

    def test_na_reads_as_none_only_where_its_kind_allows_it(self):
        schema = {"a": "count|na", "b": "count|na", "c": "flag|na", "d": "rate|na", "e": "rate|na"}
        self.assertEqual(gates.typed({"a": "na", "b": "3", "c": "na", "d": "1.50", "e": "na"}, schema, "t"),
                         {"a": None, "b": 3, "c": None, "d": 1.5, "e": None})
        for kind, bad in (("count", "na"), ("flag", "na"), ("rate", "na"), ("count|na", "x"), ("flag|na", "2"),
                          ("rate|na", "invalid"), ("count|na", "")):
            with self.subTest(kind=kind, bad=bad), self.assertRaises(gates.Malformed):
                gates.typed({"a": bad}, {"a": kind}, "t")

    def test_a_run_without_a_boss_s_kill_reads_its_kill_fields_as_none(self):
        for boss, mask in (("mari", 14), ("lorewalker", 13), ("liu", 11), ("sha", 7)):
            with self.subTest(boss=boss):
                p = self.parsed(skip=(boss,), mech={"done_mask": mask})
                self.assertNotIn("mech", p.bad, p.bad)
                self.assertEqual({f: p.mech[f] for f in KILL_FIELDS[boss]}, dict.fromkeys(KILL_FIELDS[boss]))
                fought = self.parsed(skip=(boss,), wipes=(boss,), mech={"done_mask": mask})
                self.assertNotIn("mech", fought.bad, fought.bad)
                for f in KILL_FIELDS[boss]:
                    self.assertEqual(fought.mech[f] is None, f not in LAST_PULL.get(boss, ()), f)

    def test_na_in_a_killed_boss_s_field_is_malformed(self):
        for boss, fields in KILL_FIELDS.items():
            for f in fields:
                with self.subTest(field=f):
                    p = self.parsed(mech={f: "na"})
                    self.assertIn("mech", p.bad)
                    self.assertIn(f"{boss}'s {f}", p.bad["mech"])

    def test_a_kill_field_with_a_value_and_no_kill_is_malformed(self):
        for boss, mask in (("mari", 14), ("lorewalker", 13), ("liu", 11), ("sha", 7)):
            for f in KILL_FIELDS[boss]:
                with self.subTest(field=f):
                    value = mech_of("suns")[f]
                    p = self.parsed(skip=(boss,), mech={"done_mask": mask, f: value})
                    self.assertIn("mech", p.bad)
                    self.assertIn(f"{boss}'s {f}", p.bad["mech"])

    def test_a_last_pull_field_is_na_exactly_when_the_observer_saw_no_pull(self):
        for boss, mask in (("mari", 14), ("liu", 11)):
            for f in LAST_PULL[boss]:
                with self.subTest(field=f):
                    p = self.parsed(skip=(boss,), wipes=(boss,), mech={"done_mask": mask, f: "na"})
                    self.assertIn(f"{boss}'s {f}", p.bad.get("mech", ""))

    def test_a_suspect_mask_stays_no_reading_with_the_kill_fields_na(self):
        """#726 r1 I1: the script logged the Sha's DONE and the observer's mask lacks it, his kill fields na: the mask is
        suspect, so the run is no clear reading. G2 is no data beside a real non-clear, never a fail, and G10 names the
        run."""
        missed = {"mech": {"done_mask": 7} | na_of("sha")}
        lost = {"skip": ("sha",), "mech": {"done_mask": 7}}
        got = judged(a=set_a({0: missed, 1: lost}))
        self.assertEqual(got["G2"].verdict, "no data")
        self.assertIn("run 1: dojo_tjs_mech: done_mask does not match the done lines", got["G10"].detail)
        self.assertTrue(self.parsed(**missed).mask_suspect)

    def test_na_in_a_done_boss_s_field_is_malformed_with_the_fight_lines_unusable_too(self):
        """#726 r1b-M1: the done check comes before the fight lines' skip, so C4 and C7, which do not need the fight
        lines, never read a done boss's na: the Sha's done line and mask, no kill line for him, his fields na."""
        log = [ln for ln in run_lines("suns", mech=na_of("sha")) if not ln.startswith("dojo_tjs_fight boss=sha ")]
        p = self.parsed(log=log)
        self.assertIn("fight", p.bad)
        self.assertIn("sha's", p.bad["mech"])
        self.assertIn("is na in a run that killed it", p.bad["mech"])
        got = judged(a=set_a({3: {"log": log}}))
        for name in ("C4", "C7"):
            self.assertEqual(got[name].verdict, "no data", name)
            self.assertIn("run 4", got[name].detail, name)

    def test_c5_names_a_pull_the_observer_never_saw_with_usable_fight_lines(self):
        """#726 r1 M3: the script saw the boss's last pull and the observer wrote no fight line for it: its kill fields
        are all na, the mech line is usable, and C5 names the run unread."""
        for boss, mask, why in (("mari", 14, "run 4: the observer saw no Mari pull, no reading"),
                                ("liu", 11, "run 4: the observer saw no Liu pull, no reading")):
            with self.subTest(boss=boss):
                log = [ln for ln in run_lines("suns", mech={"done_mask": mask} | na_of(boss))
                       if not ln.startswith((f"tjs_encounter boss={boss} event=done", f"dojo_tjs_fight boss={boss} "))]
                p = self.parsed(log=log)
                self.assertNotIn("mech", p.bad, p.bad)
                self.assertNotIn("fight", p.bad, p.bad)
                gate = judged(a=set_a({3: {"log": log}}))["C5"]
                self.assertEqual(gate.verdict, "no data")
                self.assertIn(why, gate.detail)

    def test_c5_names_a_pull_the_observer_never_saw_when_the_fight_lines_are_unusable(self):
        """With the fight lines unusable the mech line's last-pull fields cannot be checked against them: a last pull
        the script saw and the observer did not is unread for C5, named, and never a crash."""
        twice = ("dojo_tjs_fight boss=sha pull=2 result=kill ms=1 tank_loss_pct_s=1.00 variant=none",)
        for boss, mask, why in (("mari", 14, "run 4: the observer saw no Mari pull, no reading"),
                                ("liu", 11, "run 4: the observer saw no Liu pull, no reading")):
            with self.subTest(boss=boss):
                mech = {"done_mask": mask} | na_of(boss)  # not seen by the observer: every kill field na
                log = unkilled(run_lines("suns", mech=mech, extra=twice), boss)
                gate = judged(a=set_a({3: {"log": log}}))["C5"]
                self.assertEqual(gate.verdict, "no data")
                self.assertIn(why, gate.detail)


class WatersTest(unittest.TestCase):
    def test_a_hit_on_dry_floor_fails_whatever_its_z(self):
        """C6: the observer classes each hit by the collision floor under the victim; the judge reads its count."""
        self.assertEqual(verdict_of("C6", a=set_a({8: {"mech": {"waters_hits_dry": 1}}})), "fail")

    def test_a_hit_with_no_floor_reading_leaves_its_run_unread(self):
        """r1 M3: a Corrupted Waters hit on a floor GetHeight could not find is no data for its run, named, never a
        pass."""
        gate = judged(a=set_a({8: {"mech": {"waters_hits_unknown": 2}}}))["C6"]
        self.assertEqual(gate.verdict, "no data")
        self.assertIn("run 9: 2 Corrupted Waters hits with no floor reading", gate.detail)

    def test_a_dry_hit_fails_whatever_the_unknown_ones(self):
        mech = {"waters_hits_unknown": 2, "waters_hits_dry": 1}
        self.assertEqual(verdict_of("C6", a=set_a({8: {"mech": mech}})), "fail")

    def test_c7_reports_the_hit_sizes_mari_s_reach_and_the_wading_hits(self):
        gate = judged()["C7"]
        self.assertEqual(gate.verdict, "report")
        for part in ("hydrolance median 12.50%", "wash_away median 8.00%", "jade_fire median 6.00%",
                     "wither_will median 10.00%", "sha_melee median 7.50%", "Mari's reach 5.00",
                     "wading Corrupted Waters hits 60"):
            self.assertIn(part, gate.detail)

    def test_a_hit_line_of_a_spell_the_contract_does_not_name_is_malformed(self):
        bad = HITS + ("dojo_tjs_hit spell=12345 victim=11 role=tank src=1 ms=1 floor_band=dry pct=1.00",)
        self.assertEqual(verdict_of("C7", a=set_a({0: {"hits": bad}})), "no data")


class HitShownTest(unittest.TestCase):
    """Gate rule H as A29 registered it before any set: G7's rows on Hydrolance, Wash Away and Jade Fire and C6 pass
    with nobody hit, and would with hits that nobody records. So a pass needs one hit line of the row's own spells, in
    either set, and C6 another one in Mari's room on dry floor."""
    ROWS = {"Hydrolance": ("G7", (106267, 106105, 106104)), "Wash Away": ("G7", (106334,)),
            "Jade Fire": ("G7", (107110,)), "Corrupted Waters": ("C6", (115167,))}
    BANDS = ("wading", "lower", "dry", "unknown")

    @staticmethod
    def hit(spell, band="wading", victim=11, ms=12000):
        return f"dojo_tjs_hit spell={spell} victim={victim} role=dps src=101 ms={ms} floor_band={band} pct=5.00"

    @staticmethod
    def without(*spells):
        return tuple(h for h in HITS if not any(f" spell={s} " in h for s in spells))

    def test_a_row_without_a_hit_line_in_the_build_is_no_data(self):
        for label, (name, spells) in self.ROWS.items():
            with self.subTest(row=label):
                quiet = self.without(*spells)
                got = judged(a=set_a(hits=quiet), b=set_b(hits=quiet))
                self.assertEqual({n: got[n].verdict for n in ("G7", "C6")},
                                 {"G7": "pass", "C6": "pass"} | {name: "no data"})
                self.assertIn(f"no {label} hit line in either set", got[name].detail)
        nobody = judged(a=set_a(hits=()), b=set_b(hits=()))
        for label, (name, _) in self.ROWS.items():
            self.assertIn(f"no {label} hit line in either set", nobody[name].detail)

    def test_one_hit_line_of_the_row_s_spells_is_enough_in_either_set(self):
        """Another row's says nothing: its spell id may be right alone."""
        for label, (name, spells) in self.ROWS.items():
            quiet = self.without(*spells)
            for spell in sorted(tjs.HIT_SPELLS):
                for where in ("a", "b"):
                    with self.subTest(row=label, spell=spell, where=where):
                        kw = dict(a=set_a(hits=quiet), b=set_b(hits=quiet))
                        kw[where][2] = set_run("suns", hits=(*quiet, self.hit(spell)), level={"a": 86, "b": 85}[where])
                        self.assertEqual(verdict_of(name, **kw), "pass" if spell in spells else "no data")

    def test_a_hit_line_that_cannot_be_read_shows_nothing(self):
        for label, (name, spells) in self.ROWS.items():
            quiet = self.without(*spells)
            whole = self.hit(spells[0])
            for torn in (whole.replace("role=dps", "role=x"), whole.replace(" src=101", "")):
                with self.subTest(row=label, torn=torn):
                    b = set_b(hits=quiet)
                    b[0] = set_run("suns", level=85, hits=(*quiet, torn))
                    self.assertEqual(verdict_of(name, a=set_a(hits=quiet), b=b), "no data")

    def test_a_run_with_a_hit_of_an_unknown_spell_shows_nothing(self):
        """Its other hit lines are whole, but nobody knows what its reading took them for."""
        for label, (name, spells) in self.ROWS.items():
            quiet = self.without(*spells)
            with self.subTest(row=label):
                b = set_b(hits=quiet)
                b[0] = set_run("suns", level=85, hits=(*quiet, self.hit(spells[0]), self.hit(12345)))
                self.assertEqual(verdict_of(name, a=set_a(hits=quiet), b=b), "no data")

    def test_c6_needs_a_hit_on_dry_floor_in_mari_s_room_too(self):
        """Without one nothing shows that the floor reading knows dry floor. Another boss's room is another floor."""
        for spell, boss in tjs.HIT_SPELLS.items():
            for band in self.BANDS:
                with self.subTest(spell=spell, band=band):
                    hits = tuple(h.replace("floor_band=dry", "floor_band=lower") for h in HITS)
                    b = set_b(hits=hits)
                    b[0] = set_run("suns", level=85, hits=(*hits, self.hit(spell, band)))
                    gate = judged(a=set_a(hits=hits), b=b)["C6"]
                    shown = boss == "mari" and band == "dry"
                    self.assertEqual(gate.verdict, "pass" if shown else "no data")
                    (self.assertNotIn if shown else self.assertIn)(
                        "no hit line on dry floor in Mari's room in either set", gate.detail)

    def test_a_fail_stays_a_fail_without_any_hit_line(self):
        three = {0: "suns", 1: "suns", 2: "suns"}
        for name, mech, runs in (("G7", {"hydro_members_max": 4}, three), ("G7", {"wash_hits_max": 5}, three),
                                 ("G7", {"jade_fire_streak_s_max": 3}, three), ("C6", {"waters_hits_dry": 1}, {0: ""})):
            with self.subTest(mech=mech):
                a = set_a({i: {"mech": mech, "hits": ()} for i in runs}, hits=())
                self.assertEqual(verdict_of(name, a=a, b=set_b(hits=())), "fail")


class HitCountTest(unittest.TestCase):
    """A hit line and the count of the same hit come from one call, so they have to agree (gate rule H; PM, 2026-12-31).
    Lines that show on their own what the bar forbids count as the count would. Lines that only say more than the count
    leave the run unread: a count stuck at 0 passed beside its own hit lines."""
    hit = staticmethod(HitShownTest.hit)

    def bar(self, name, hits, runs=1, mech=None, **over):
        """The bar with these lines more in the first `runs` runs of set A."""
        kept = tuple(h for h in HITS if not hits or f" spell={hits[0].split('spell=')[1].split()[0]} " not in h)
        a = set_a({i: dict(hits=(*kept, *hits), mech=mech, **over) for i in range(runs)})
        return judged(a=a)[name]

    def test_a_waters_hit_on_dry_floor_fails_c6_whatever_the_count_says(self):
        for torn in ((), ("dojo_tjs_hit spell=106334 victim=x",), ("dojo_tjs_hit spell=1 spell=1",),
                     (self.hit(12345),)):
            with self.subTest(torn=torn):  # beside a line that nobody can read too
                gate = self.bar("C6", (self.hit(115167, "dry"), *torn))
                self.assertEqual(gate.verdict, "fail", gate.detail)

    def test_waters_counts_below_their_hit_lines_leave_the_run_unread(self):
        wet = [self.hit(115167, ms=12000 + 1000 * n) for n in range(3)]
        for hits, mech, said in ((wet, dict(waters_hits=2, waters_hits_wading=3), "waters_hits=2 beside 3"),
                                 (wet, dict(waters_hits=3, waters_hits_wading=0), "waters_hits_wading=0 beside 3"),
                                 ([self.hit(115167, "unknown")], {}, "waters_hits_unknown=0 beside 1"),
                                 ([self.hit(115167, "lower")], dict(waters_hits=0), "waters_hits=0 beside 1")):
            with self.subTest(mech=mech):
                gate = self.bar("C6", hits, mech=mech)
                self.assertEqual(gate.verdict, "no data", gate.detail)
                self.assertIn(f"; run 1: {said} by its hit lines", gate.detail)
        self.assertEqual(self.bar("C6", wet, mech=dict(waters_hits=3, waters_hits_wading=3)).verdict, "pass")
        self.assertEqual(self.bar("C6", [self.hit(115167, "lower")], mech=dict(waters_hits=1)).verdict, "pass")

    def test_lines_that_break_a_bar_of_g7_fail_it_as_the_count_would(self):
        """More than two runs of ten, as with the count. In fewer they still show that the count beside them doesn't
        count, so the bar has no data (gate rule H; PM, 2026-12-31)."""
        wash = [self.hit(106334, victim=12, ms=30000 + 1000 * n) for n in range(tjs.WASH_HITS + 1)]
        volley = [self.hit(106105, victim=v, ms=13000) for v in range(1, tjs.HYDRO_MEMBERS + 2)]
        fire = [self.hit(107110, victim=13, ms=60000 + 1000 * n) for n in range(tjs.STREAK_S)]
        slow = [self.hit(107110, victim=13, ms=60000 + 1500 * n) for n in range(3)]
        burnt = dict(jade_fire_streak_s_max=tjs.STREAK_S + 1)
        for name, hits, count in (("wash", wash, dict(wash_hits_max=tjs.WASH_HITS + 1)),
                                  ("volley", volley, dict(hydro_members_max=tjs.HYDRO_MEMBERS + 1, hydro_pairs=9)),
                                  ("fire", fire, burnt), ("slow", slow, burnt),
                                  ("mixed", fire[::2] + fire[1::2], burnt)):
            with self.subTest(name=name):
                gate = self.bar("G7", hits, runs=3)
                self.assertEqual(gate.verdict, "fail", gate.detail)
                self.assertEqual(self.bar("G7", hits, runs=3, mech=count).verdict, "fail")
                for runs in (1, 2):
                    gate = self.bar("G7", hits, runs=runs)
                    self.assertEqual(gate.verdict, "no data", gate.detail)
                    self.assertRegex(gate.detail, rf"run {runs}: [^;]*{next(iter(count))}=\d+ beside \d+ by its hit")
                    self.assertEqual(self.bar("G7", hits, runs=runs, mech=count).verdict, "pass")

    def test_lines_that_only_say_more_than_the_count_leave_the_run_unread(self):
        wash = [self.hit(106334, victim=12, ms=30000 + 1000 * n) for n in range(3)]
        for hits, mech, said in (
                (wash, dict(wash_hits_max=2), "wash_hits_max=2 beside 3"),
                ([self.hit(106334)], dict(wash_hits_max=0), "wash_hits_max=0 beside 1"),
                ([self.hit(106267)], dict(hydro_pairs=0, hydro_members_max=0), "hydro_members_max=0 beside 1"),
                ([self.hit(106104, victim=v, ms=13000 + v) for v in range(4)], dict(hydro_pairs=3),
                 "hydro_pairs=3 beside 5"),  # with the usual run's own one
                ([self.hit(107110)], dict(jade_fire_streak_s_max=0), "jade_fire_streak_s_max=0 beside 1")):
            hits = [h.replace("victim=0 ", "victim=9 ") for h in hits]
            for runs in (1, 3):
                with self.subTest(said=said, runs=runs):
                    gate = self.bar("G7", hits, runs=runs, mech=mech)
                    self.assertEqual(gate.verdict, "no data", gate.detail)
                    for run in range(1, runs + 1):
                        self.assertRegex(gate.detail, rf"run {run}: [^;]*{said} by its hit lines")

    def test_a_kill_missed_by_one_count_still_shows_that_the_row_s_other_counter_does_not_count(self):
        wash, one = [self.hit(106334)], [self.hit(106267)]
        for hits, mech, said in (
                (wash, dict(hydro_members_max=4, wash_hits_max=0), "wash_hits_max=0 beside 1"),
                (one, dict(wash_hits_max=5, hydro_members_max=0, hydro_pairs=0), "hydro_members_max=0 beside 1"),
                (one, dict(wash_hits_max=5, hydro_pairs=0), "hydro_pairs=0 beside 1")):
            with self.subTest(said=said):
                gate = self.bar("G7", hits, mech=mech)
                self.assertEqual(gate.verdict, "no data", gate.detail)
                self.assertRegex(gate.detail, rf"run 1: [^;]*{said} by its hit lines")
                self.assertEqual(self.bar("G7", hits, runs=3, mech=mech).verdict, "fail")

    def test_lines_that_agree_say_nothing_more(self):
        wash = [self.hit(106334, victim=v, ms=30000 + 1000 * v) for v in (11, 12, 13, 11, 12, 13)]
        apart = [self.hit(107110, victim=13, ms=60000 + 1501 * n) for n in range(6)]
        two = [self.hit(107110, victim=11 + n % 2, ms=60000 + 1000 * n) for n in range(6)]
        volleys = [self.hit(106267, victim=v, ms=13000 + v) for v in range(1, 6)]
        again = [self.hit(106105, victim=12, ms=ms) for ms in (13000, 13200)]  # may be one volley, so one pair of it
        twice = [self.hit(spell, victim=v, ms=13000)
                 for spell, v in ((106267, 1), (106105, 1), (106105, 2), (106104, 3))]
        for name, hits, mech in (("wash", wash, dict(wash_hits_max=2)), ("apart", apart, {}), ("two", two, {}),
                                 ("volleys", volleys, dict(hydro_pairs=5, hydro_members_max=3)),
                                 ("again", again, dict(hydro_pairs=2)),
                                 ("twice", twice, dict(hydro_pairs=4, hydro_members_max=3))):
            with self.subTest(name=name):
                gate = self.bar("G7", hits, runs=10, mech=mech)
                self.assertEqual(gate.verdict, "pass", gate.detail)
                self.assertNotIn("by its hit lines", gate.detail)

    def test_a_boss_pulled_more_than_once_has_no_line_of_his_own(self):
        """A hit line names no pull, and the count is the kill pull's. The waters' counts are the whole run's."""
        wash = [self.hit(106334, victim=12, ms=30000 + 1000 * n) for n in range(tjs.WASH_HITS + 1)]
        fire = [self.hit(107110, victim=13, ms=60000 + 1000 * n) for n in range(tjs.STREAK_S)]
        for boss, hits in (("mari", wash), ("liu", fire)):
            with self.subTest(boss=boss):
                self.assertEqual(self.bar("G7", hits, runs=3, wipes=(boss,)).verdict, "pass")
        self.assertEqual(self.bar("C6", (self.hit(115167, "dry"),), wipes=("mari",)).verdict, "fail")

    def test_an_unread_run_breaks_a_kill_s_bar_only_by_the_lines_of_its_one_whole_pull(self):
        """A lost pull breaks no kill's bar, and beside a damaged encounter line nobody knows how many pulls there
        were."""
        wash = [self.hit(106334, victim=12, ms=30000 + 1000 * n) for n in range(tjs.WASH_HITS + 1)]
        fire = [self.hit(107110, victim=13, ms=60000 + 1000 * n) for n in range(tjs.STREAK_S)]
        for boss, hits in (("mari", wash), ("liu", fire)):
            for name in ("lost", "damaged"):
                with self.subTest(boss=boss, name=name):
                    a = set_a({i: dict(hits=(*HITS, *hits), mech=dict(waters="x")) for i in range(3)})
                    for run in a[:3]:
                        done = next(i for i, x in enumerate(run.lines) if f"tjs_encounter boss={boss} event=done" in x)
                        self.assertEqual(tjs._Parsed.of(run, 1, True).done.keys() & {boss}, {boss})
                        if name == "lost":
                            run.lines[done] = run.lines[done].replace("event=done", "event=wipe")
                        else:
                            run.lines.append(run.lines[done].replace("event=done", "event=engage") + " reason=x")
                    gate = judged(a=a)["G7"]
                    self.assertEqual(gate.verdict, "no data", gate.detail)
                    self.assertNotIn("its hit lines alone break it", gate.detail)

    def test_a_count_that_breaks_the_bar_still_fails_beside_more_lines(self):
        wash = [self.hit(106334, victim=12, ms=30000 + 1000 * n) for n in range(7)]
        self.assertEqual(self.bar("G7", wash, runs=3, mech=dict(wash_hits_max=5)).verdict, "fail")
        dry = [self.hit(115167, "dry", ms=12000 + 1000 * n) for n in range(3)]
        self.assertEqual(self.bar("C6", dry, mech=dict(waters_hits_dry=1)).verdict, "fail")
        self.assertEqual(self.bar("C6", dry, mech=dict(waters_hits_unknown=1)).verdict, "fail")
        one = [self.hit(106267, victim=12)]  # a pair more than its count, beside a volley on four by the count
        self.assertEqual(self.bar("G7", one, runs=3, mech=dict(hydro_members_max=4, hydro_pairs=0)).verdict, "fail")

    def test_a_line_that_breaks_a_bar_counts_in_a_run_whose_mech_line_cannot_be_read(self):
        dry = self.bar("C6", (self.hit(115167, "dry"),), mech=dict(waters="x"))
        self.assertEqual(dry.verdict, "fail", dry.detail)
        self.assertIn("; run 1: unread, but its hit lines alone break it", dry.detail)
        self.assertEqual(self.bar("C6", (self.hit(115167),), mech=dict(waters="x")).verdict, "no data")
        for hits in ([self.hit(106334, victim=12, ms=30000 + 1000 * n) for n in range(tjs.WASH_HITS + 1)],
                     [self.hit(106105, victim=v, ms=13000) for v in range(1, tjs.HYDRO_MEMBERS + 2)],
                     [self.hit(107110, victim=13, ms=60000 + 1000 * n) for n in range(tjs.STREAK_S)]):
            for runs, want in ((2, "no data"), (3, "fail")):
                with self.subTest(hit=hits[0], runs=runs):
                    gate = self.bar("G7", hits, runs=runs, mech=dict(waters="x"))
                    self.assertEqual(gate.verdict, want, gate.detail)
                    self.assertIn("; run 2: unread, but its hit lines alone break it", gate.detail)

    def test_every_other_bar_of_such_a_run_stays_read(self):
        """An unread count takes away its own bar's reading alone, or a known fail beside it would be hidden."""
        without = judged(a=set_a({0: dict(mech=dict(waters_hits=0, wash_hits_max=0, jade_fire_streak_s_max=0),
                                          hits=())}))
        with_it = judged(a=set_a({0: dict(mech=dict(waters_hits=0, wash_hits_max=0, jade_fire_streak_s_max=0))}))
        self.assertEqual({name for name in with_it if with_it[name] != without[name]} - {"C7"}, {"G7", "C6"})

    def test_a_dry_hit_in_set_b_is_named_beside_c6_and_changes_nothing(self):
        """C6 is set A's bar (PM, 2026-12-31)."""
        for hits, mech in (((*HITS, self.hit(115167, "dry")), {}), (HITS, dict(waters_hits_dry=1)),
                           ((*HITS, self.hit(115167, "dry")), dict(waters="x"))):
            with self.subTest(mech=mech):
                b = set_b()
                b[1] = set_run("trial", level=85, hits=hits, mech=mech)
                gate = judged(b=b)["C6"]
                self.assertEqual(gate.verdict, "pass", gate.detail)
                self.assertIn("; not judged here: 1 Corrupted Waters hit on dry floor in set B's run 2", gate.detail)
        self.assertNotIn("not judged here", judged()["C6"].detail)


class TouchTest(unittest.TestCase):
    def test_one_holder_at_once(self):
        """F-J: an application leaving two members holding 106113 fails; one passes."""
        self.assertEqual(verdict_of("C8", a=set_a({4: {"mech": {"touch_holders_max": 2}}})), "fail")
        self.assertEqual(verdict_of("C8"), "pass")

    def test_a_sha_pull_with_no_application_is_no_data(self):
        self.assertEqual(verdict_of("C8", a=set_a({4: {"mech": {"touch_applications": 0}}})), "no data")

    def test_a_run_with_no_sha_pull_leaves_c8_unchanged(self):
        """A20 (I6; Codex P2 answered with the registered text): C8 reads every set A Sha pull, so a run that never
        engaged the Sha is no reading of it, whatever its fields hold."""
        lost = {"skip": ("sha",), "mech": {"done_mask": 7, "touch_applications": 0, "touch_holders_max": 2}}
        self.assertEqual(verdict_of("C8", a=set_a({4: lost})), "pass")

    def test_no_sha_pull_at_its_floor_is_no_data(self):
        """A20: a set with fewer Sha pulls at the floor than it needs (here none) is no data, never a pass."""
        lost = {"skip": ("sha",), "mech": {"done_mask": 7}}
        self.assertEqual(verdict_of("C8", a=set_a(every_index(lost, range(10)))), "no data")
        bare = {"mech": {"touch_applications": 0, "touch_holders_max": 0}}
        self.assertEqual(verdict_of("C8", a=set_a(every_index(bare, range(10)))), "no data")

    def test_a_sha_pull_at_its_floor_needs_exactly_one_holder(self):
        """A14: at the floor (a Touch applied) the bound is exactly one holder; no holder there is a fail."""
        self.assertEqual(verdict_of("C8", a=set_a({4: {"mech": {"touch_applications": 1, "touch_holders_max": 0}}})),
                         "fail")

    def test_c8_ands_s5_and_reports_hits_per_pulse(self):
        self.assertEqual(verdict_of("C8", stimuli=clean() | {"figments": [figments(touch_holders_max=2)]}), "fail")
        self.assertIn("Nothingness 1.00 hits a pulse", judged()["C8"].detail)


PER_VARIANT = ("G4", "G6", "G7", "G10", "G12", "C3")


class ForcedVariantTest(unittest.TestCase):
    def test_a_run_that_told_another_variant_is_named_and_left_unread(self):
        """A9 (PM): a seed 1-5 run that told the trial reads nothing for the per-variant bars, and is named."""
        got = judged(a=set_a({0: {"variant": "trial"}}))
        for name in PER_VARIANT:
            with self.subTest(gate=name):
                self.assertEqual(got[name].verdict, "no data")
                self.assertIn("run 1: variant: told trial, forced suns", got[name].detail)
        for name in ("G2", "G5", "C1", "C4", "C8"):
            self.assertEqual(got[name].verdict, "pass", name)

    def test_each_run_s_force_is_read_from_its_open_line(self):
        """A21 Q2: run 1 forced the trial and run 7 the suns, so the set holds five of each and every bar reads."""
        got = judged(a=set_a({0: {"variant": "trial", "forced": "trial"}, 6: {"variant": "suns", "forced": "suns"}}))
        for name in PER_VARIANT:
            with self.subTest(gate=name):
                self.assertEqual(got[name].verdict, "pass")
                self.assertNotIn("forced", got[name].detail)

    def test_a_run_without_its_force_is_unread_and_named(self):
        """A21 Q2: no open line, or forced=none, leaves the run unread for the per-variant bars, named, and the set
        short of five of each."""
        for over in ({"forced": False}, {"forced": "none"}):
            got = judged(a=set_a({2: over}))
            for name in PER_VARIANT:
                with self.subTest(over=over, gate=name):
                    self.assertEqual(got[name].verdict, "no data")
                    self.assertIn("set A forces: suns 4, trial 5 (needs 5 of each)", got[name].detail)
                    self.assertIn("run 3: variant: no force", got[name].detail)
            for name in ("G2", "G5", "C1", "C4", "C8"):
                self.assertEqual(got[name].verdict, "pass", (over, name))

    def test_set_a_needs_five_runs_of_each_force(self):
        """A21 Q2: six suns runs and four trial runs, each told as forced, leave the per-variant bars no data."""
        got = judged(a=set_a({5: {"variant": "suns", "forced": "suns"}}))
        for name in PER_VARIANT:
            with self.subTest(gate=name):
                self.assertEqual(got[name].verdict, "no data")
                self.assertIn("set A forces: suns 6, trial 4 (needs 5 of each)", got[name].detail)
        for name in ("G2", "G5", "C1", "C4", "C8"):
            self.assertEqual(got[name].verdict, "pass", name)

    def test_a_known_fail_stands_on_an_off_count_set(self):
        """A22 N3: with the forces off five and five, or a run without its force, the every-kill clauses are still
        judged over the runs whose force was read and matches: a fail there fails the bar; a pass stays no data."""
        low = [xp_line(1, "suns", gained5=500000)] + [xp_line(m, "suns") for m in range(2, 6)]
        fails = {"G7": {"mech": {"zao_corrupted": 0}}, "G12": {"mech": {"shas_released": 4}},
                 "C3": {"mech": {"lore_credit": 0}}, "G10": {"xp": low}}
        shapes = {"six suns": {5: {"variant": "suns", "forced": "suns"}}, "run 3 unforced": {2: {"forced": False}}}
        for shape, off in shapes.items():
            for name, bad in fails.items():
                with self.subTest(shape=shape, gate=name):
                    self.assertEqual(verdict_of(name, a=set_a(off | {0: bad})), "fail")

    def test_the_trial_ratio_counts_its_shortfall_as_unread(self):
        """A22 N3 detail: four trial runs (six suns, or a trial-half run without its force) leave one short of five,
        counted as unread: two over the bar fail it (2 + 1 < 4); one is no data, named with the counts."""
        over = {"mech": {"ultimate_casts": 2}}
        shapes = {"six suns": ({5: {"variant": "suns", "forced": "suns"}}, (6, 7), "suns 6, trial 4"),
                  "run 8 unforced": ({7: {"forced": False}}, (5, 6), "suns 5, trial 4")}
        for shape, (off, bad, counts) in shapes.items():
            with self.subTest(shape=shape):
                two = set_a(off | {i: over for i in bad})
                self.assertEqual(verdict_of("G7", a=two), "fail")
                gate = judged(a=set_a(off | {bad[0]: over}))["G7"]
                self.assertEqual(gate.verdict, "no data")
                self.assertIn(f"set A forces: {counts} (needs 5 of each)", gate.detail)

    def test_two_open_lines_leave_the_run_without_its_force(self):
        """A21 Q2, #710 review r2 m1: a run must hold exactly one open line."""
        got = judged(a=set_a({0: {"extra": ("dojo_tjs_open instance=7 forced=suns",)}}))
        for name in PER_VARIANT:
            with self.subTest(gate=name):
                self.assertEqual(got[name].verdict, "no data")
                self.assertIn("run 1: variant: no force (dojo_tjs_open: twice)", got[name].detail)

    def test_a_trial_half_run_without_its_force_is_named(self):
        """#710 review r2 m1: the force count reads both halves, not the suns alone."""
        got = judged(a=set_a({7: {"forced": False}}))
        for name in PER_VARIANT:
            with self.subTest(gate=name):
                self.assertEqual(got[name].verdict, "no data")
                self.assertIn("set A forces: suns 5, trial 4 (needs 5 of each)", got[name].detail)
                self.assertIn("run 8: variant: no force", got[name].detail)

    def test_set_b_needs_no_force(self):
        """Set B judges G3 alone, whatever its open lines say."""
        b = [set_run(("suns", "trial")[i % 2], level=85, forced=False) for i in range(5)]
        self.assertEqual(verdict_of("G3", b=b), "pass")

    def test_the_fight_lines_and_the_mech_line_must_agree(self):
        log = [ln.replace("variant=suns", "variant=trial") if ln.startswith("dojo_tjs_fight") else ln
               for ln in run_lines("suns")]
        self.assertEqual(verdict_of("G7", a=set_a({0: {"log": log}})), "no data")


class SetsLinesTest(unittest.TestCase):
    def test_an_encounter_reason_must_fit_its_event(self):
        for bad in (enc("mari", "beaten", reason="figments"), enc("sha", "bounds_end"),
                    enc("liu", "breath_retry", reason="expiry")):
            with self.subTest(line=bad):
                got = judged(a=set_a({0: {"extra": (bad,)}}))
                self.assertEqual(got["G4"].verdict, "no data")
                self.assertEqual(got["G2"].verdict, "pass")

    def test_the_done_mask_must_name_the_done_lines(self):
        """The observer missed the Sha's DONE that the script logged: his kill fields are na (#726 r1 I1)."""
        got = judged(a=set_a({0: {"mech": {"done_mask": 7} | na_of("sha")}}))
        self.assertEqual(got["G2"].verdict, "no data")

    def test_a_wipe_or_done_outside_a_pull_is_malformed(self):
        self.assertEqual(verdict_of("G4", a=set_a({0: {"extra": (enc("mari", "done", 1000),)}})), "no data")

    def test_the_encounter_events_are_the_script_s(self):
        """Each event that the Temple's scripts write is one the judge knows, and none is left over: with an event of
        its own a run's lines can't be read, and no bar that reads them would ever pass."""
        text = {path.name: re.sub(r"//.*", "", path.read_text(encoding="utf-8")) for path in TJS_SOURCES.glob("*.*")}
        calls = [(name, args) for name in text for args in re.findall(r"\bNote\(((?:[^;{]|\{\})*)\);", text[name])]
        named = [re.search(r'(?:DATA_\w+), "(\w+)"', args) for _, args in calls]
        # The two without a name of their own hand one on: Boss.h's Note, and Record with the boss state's event.
        self.assertEqual(sorted((name, args) for (name, args), m in zip(calls, named) if not m),
                         [("Boss.h", "boss, event, reason"), ("Instance.cpp", "boss, event, {}")])
        self.assertEqual(re.findall(r"\bRecord\(((?:[^;{]|\{\})*)\);", "".join(text.values())),
                         ["type, Brc::EncounterEvent(from, StateOf(state))"])
        self.assertEqual("".join(text.values()).count("EncounterLine("), 1)
        policy = (POLICY.parent / "LeeroyBrcPolicy.cpp").read_text(encoding="utf-8")
        states = policy[policy.index("EncounterEvent(State from"):policy.index("EncounterLine(")]
        self.assertEqual(sorted({m.group(1) for m in named if m} | set(re.findall(r'"(\w+)"', states))),
                         sorted(tjs.EVENTS))

    def test_the_lorewalker_entries_are_mod_leeroy_s(self):
        header = (TJS_SOURCES / "TempleOfTheJadeSerpent.h").read_text(encoding="utf-8")
        npc = {name: int(value) for name, value in re.findall(r"(NPC_\w+) = (\d+)", header)}
        self.assertEqual(tjs.ZAO, npc["NPC_ZAO_SUNSEEKER"])
        self.assertEqual(tjs.TRIAL_FOES, (npc["NPC_STRIFE"], npc["NPC_PERIL"]))

    def test_the_open_line_carries_the_force(self):
        """A21 Q2."""
        self.assertEqual(tjs.OPEN, {"instance": "count", "forced": tjs.VARIANTS})

    def test_hydro_rearms_left_the_mech_line(self):
        """A21 Q5: a mech line without it reads."""
        self.assertNotIn("hydro_rearms", tjs.MECH)
        self.assertEqual(verdict_of("G7", a=set_a({0: {"mech": {"hydro_rearms": None}}})), "pass")

    def test_every_mech_field_has_a_type(self):
        self.assertEqual(set(mech_of("suns")), set(tjs.MECH))
        self.assertEqual(set(mech_of("trial")), set(tjs.MECH))

    def test_the_contract_s_new_fields_sit_beside_their_rows(self):
        """A19 M3 and M10, A20: figments_wrong after C4's sums, doors_early after the exits, bubble_stuck_pulls after
        Mari's C5 chain; A21 Q17: lethal_seen after Liu's first time."""
        names = [name for name, _ in tjs.MECH_FIELDS]
        for before, new, kind in (("figments_made", "figments_wrong", "count"),
                                  ("exits_after_ms", "doors_early", "flag"),
                                  ("burst_end_to_bubble_gone_ms", "bubble_stuck_pulls", "count"),
                                  ("bubble_stuck_pulls", "bubble_gone_seen", "flag"),
                                  ("lethal_to_breath_ms", "lethal_seen", "flag"),
                                  ("waters_hits_wading", "waters_hits_unknown", "count"),
                                  ("door_mari_wrong", "door_mari_samples", "count"),
                                  ("door_sha_wrong", "door_sha_samples", "count")):
            with self.subTest(field=new):
                self.assertEqual(names[names.index(before) + 1], new)
                self.assertEqual(dict(tjs.MECH_FIELDS)[new], kind)  # its kind; KillFieldsNaTest pins the |na


if __name__ == "__main__":
    unittest.main()
