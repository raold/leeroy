"""The Temple of the Jade Serpent gate's judge (realm/tjs.py), its stimulus part: S1-S7's lines judged against the
pre-registered bars (jade-serpent-plan.md "Pre-registered dojo gate": G7's S7 clause, G8, G9, G11, C1's restart
clause, C2 at the restart, C4 and C8 at S5) and the Scroll's return (#696 review r1 C1, as amended by its re-review r2
N2). No data is never a pass (R1)."""

import re
import unittest
from pathlib import Path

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
    base = ({"s7_part": "a", "stack10_ms": 21000, "ultimate_ms": 1200, "intensity_after": 0, "ultimate_casts": 1}
            if part == "a" else {"s7_part": "b", "release_heals": 1, "figment_dead_ms": 600})
    return line("s7", **(base | over))


def restart(**over):
    return line("restart", **({"kills_saved": 9, "twin_open": 1, "exits_open": 1, "liu_ms": 4000} | over))


def figments(**over):
    return line("figments", **({"living": 4, "figments_made": 4, "killed_before_ms": 5200,
                                "touch_applications": 3, "touch_holders_max": 1} | over))


def entrance(**over):
    return line("entrance", **({"arrived": 1, "arrival_dist": "0.40", "bots": 4, "bots_ms_max": 12000,
                                "exit_dist": "0.20", "refused79": 1} | over))


def clean():
    return {"wipe": [wipe()], "quickkill": [quickkill(b) for b in tjs.BOSSES],
            "lorewalker-wipe": [lorewalker(c) for c in tjs.CASES], "s7": [s7("a"), s7("b")],
            "restart-prep": [], "restart": [restart()], "figments": [figments()], "entrance": [entrance()]}


def verdicts(stimuli):
    return {g.name: g.verdict for g in tjs.stimulus_gates(stimuli)}


class StimulusGatesTest(unittest.TestCase):
    def test_clean_lines_pass_every_stimulus_gate_in_order(self):
        self.assertEqual([(g.name, g.verdict) for g in tjs.stimulus_gates(clean())],
                         [(name, "pass") for name in tjs.STIM_GATES])
        self.assertEqual(tjs.STIM_GATES, ("G7-S7", "G8", "G9", "G11", "C1-S2", "C2-S2", "C4-S5", "C8-S5",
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
        self.assertEqual(set(tjs.STIM), {"wipe", "quickkill", "lorewalker-wipe", "s7", "restart", "figments",
                                         "entrance"})
        decay, = gates.raw([lorewalker("scroll-decay")], tjs.STIM_TAG)
        self.assertEqual(set(tjs.stim_schema("lorewalker-wipe", decay)) | {"name"}, set(decay))
        plain, = gates.raw([lorewalker("suns2")], tjs.STIM_TAG)
        self.assertEqual(set(tjs.stim_schema("lorewalker-wipe", plain)) | {"name"}, set(plain))
        for part in ("a", "b"):
            fields, = gates.raw([s7(part)], tjs.STIM_TAG)
            self.assertEqual(set(tjs.stim_schema("s7", fields)) | {"name"}, set(fields))


if __name__ == "__main__":
    unittest.main()
