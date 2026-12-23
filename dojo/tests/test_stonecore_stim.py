"""The Stonecore stimuli's core pins (Task 9, the PM's rulings of 2026-12-23, Q5): SUMMON_SKIP and BOSS_RESET, each a
digest of its span at core 020e207d that fails closed. Comments and spacing change nothing; a dropped or changed guard,
a missing file or a missing span refuses the run before anything starts."""

import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import call, patch

from leeroy_dojo.realm import brc_stim, stim, stonecore_stim, tjs_stim, tott_stim
import test_brc_stim  # its harness by module: a TestCase imported by name would run here again

CREATURE = "src/server/game/Entities/Creature/Creature.cpp"
SCRIPTED_CREATURE = "src/server/game/AI/ScriptedAI/ScriptedCreature.cpp"

# Creature::Update's opening at core 020e207d, verbatim.
SUMMON_SKIP = """    if (IsAIEnabled && TriggerJustRespawned && getDeathState() != DeathState::Dead)
    {
        TriggerJustRespawned = false;

        // Skip for temp summons: InitializeAI already reset them, and JustRespawned would clobber state set \
synchronously during SUMMON.
        if (!IsSummon())
        {
            if (_respawnCompatibilityMode && m_vehicleKit)
                m_vehicleKit->Reset();
            AI()->JustRespawned();
        }
    }

    """

# BossAI::_Reset's opening at core 020e207d, verbatim.
BOSS_RESET = """void BossAI::_Reset()
{
    if (!me->IsAlive())
        return;

    if (me->IsEngaged())
        return;

    """


def write_core(root, skip=SUMMON_SKIP, boss_reset=BOSS_RESET):
    creature = Path(root) / CREATURE
    creature.parent.mkdir(parents=True, exist_ok=True)
    creature.write_text("void Creature::Update(uint32 diff)\n{\n" + skip + "switch (m_deathState)\n    {\n    }\n}\n",
                        encoding="utf-8")
    scripted = Path(root) / SCRIPTED_CREATURE
    scripted.parent.mkdir(parents=True, exist_ok=True)
    scripted.write_text(boss_reset + "me->SetCombatPulseDelay(0);\n    me->ResetLootMode();\n}\n", encoding="utf-8")


class CorePinTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.core = Path(self.temp.name)

    def refusal(self, pin, skip=SUMMON_SKIP, boss_reset=BOSS_RESET):
        write_core(self.core, skip=skip, boss_reset=boss_reset)
        return stim.core_pin_refusal(self.core, pin)

    def test_each_pin_matches_the_core_it_was_taken_from(self):
        self.assertIsNone(self.refusal(stonecore_stim.SUMMON_SKIP))
        self.assertIsNone(self.refusal(stonecore_stim.BOSS_RESET))
        self.assertEqual(stonecore_stim.SUMMON_SKIP.path, CREATURE)
        self.assertEqual(stonecore_stim.BOSS_RESET.path, SCRIPTED_CREATURE)

    def test_its_core_pins_are_both_guards_the_receive_loop_and_the_near_teleport(self):
        pins = stonecore_stim.CORE_PINS
        self.assertIn(stonecore_stim.SUMMON_SKIP, pins)
        self.assertIn(stonecore_stim.BOSS_RESET, pins)
        digests = {(p.path, p.start, p.end, p.sha256) for p in pins}
        for theirs in (tott_stim.RECEIVE_LOOP, tjs_stim.NEAR_TELEPORT):
            with self.subTest(pin=theirs.start):
                self.assertIn((theirs.path, theirs.start, theirs.end, theirs.sha256), digests)
        self.assertEqual(len(pins), 4)
        for pin in pins:
            with self.subTest(why=pin.start):
                self.assertTrue(pin.why)
                self.assertEqual(len(pin.sha256), 64)

    def test_comments_and_spacing_change_nothing(self):
        skip = "/* first update */\n" + SUMMON_SKIP.replace("if (!IsSummon())", "if (!IsSummon())  // summons", 1)
        boss = "/* reset */\n" + BOSS_RESET.replace("if (me->IsEngaged())", "if (me->IsEngaged())  // pulled", 1)
        self.assertIsNone(self.refusal(stonecore_stim.SUMMON_SKIP, skip=skip.replace("    ", "\t")))
        self.assertIsNone(self.refusal(stonecore_stim.BOSS_RESET, boss_reset=boss.replace("    ", "\t")))

    def test_the_summon_skip_dropped_or_changed_refuses(self):
        cases = {
            "skip dropped": SUMMON_SKIP.replace("        if (!IsSummon())\n        {\n", "        {\n", 1),
            "skip inverted": SUMMON_SKIP.replace("if (!IsSummon())", "if (IsSummon())", 1),
            "skip narrowed": SUMMON_SKIP.replace("if (!IsSummon())", "if (!IsSummon() || IsPet())", 1),
            "respawn moved out": SUMMON_SKIP.replace("            AI()->JustRespawned();\n        }\n",
                                                     "        }\n        AI()->JustRespawned();\n", 1),
        }
        for name, skip in cases.items():
            with self.subTest(name=name):
                self.assertNotEqual(skip, SUMMON_SKIP)
                why = self.refusal(stonecore_stim.SUMMON_SKIP, skip=skip)
                self.assertIsNotNone(why)
                self.assertIn(CREATURE, why)

    def test_either_boss_reset_guard_dropped_or_changed_refuses(self):
        cases = {
            "dead guard dropped": BOSS_RESET.replace("    if (!me->IsAlive())\n        return;\n\n", "", 1),
            "engaged guard dropped": BOSS_RESET.replace("    if (me->IsEngaged())\n        return;\n\n", "", 1),
            "engaged guard narrowed": BOSS_RESET.replace("me->IsEngaged()", "me->IsInCombat()", 1),
        }
        for name, boss in cases.items():
            with self.subTest(name=name):
                self.assertNotEqual(boss, BOSS_RESET)
                why = self.refusal(stonecore_stim.BOSS_RESET, boss_reset=boss)
                self.assertIsNotNone(why)
                self.assertIn(SCRIPTED_CREATURE, why)

    def test_a_core_without_the_file_or_its_span_refuses(self):
        for index, pin in enumerate((stonecore_stim.SUMMON_SKIP, stonecore_stim.BOSS_RESET)):
            with self.subTest(pin=pin.start):
                core = self.core / str(index)
                core.mkdir()
                self.assertIn(pin.path, stim.core_pin_refusal(core, pin))
                write_core(core, skip="", boss_reset="")
                self.assertIn(pin.path, stim.core_pin_refusal(core, pin))


class GuardedRunTest(unittest.TestCase):
    """The shared runner's guards the Stonecore stimuli take (the PM's rulings of 2026-12-23): Q1, two reads of the
    live realm 5 min apart before each boot; Q2, the live realm read again between stimuli; Q4, fg_game's now()
    through each stimulus, at most every FG_NOW_S. Either stop the run, named, and the stimulus they caught is void:
    never judged. Driven through Blackrock Caverns' runner fakes with the guards turned on."""

    _brc = test_brc_stim.RunTest
    setUp, prepare, start, presence, keep_logs, stop, ra, starts = (
        _brc.setUp, _brc.prepare, _brc.start, _brc.presence, _brc.keep_logs, _brc.stop, _brc.ra, _brc.starts)
    GUARDED = replace(brc_stim.DUNGEON, presence_gap_s=300, live_guards=True)

    def run_with(self, d, fg=()):
        self.fg = list(fg)  # fg_game's now() answers in order; free once they run out
        with patch.object(stim.fggame, "now", side_effect=self.fg_now) as now, \
                patch.object(stim.fggame, "script_path", return_value=Path("fg_game.py")):
            report = stim.run(self.layout, d, log=lambda _: None)
        self.fg_reads = now.call_count
        return report

    def fg_now(self, script):
        self.assertEqual(script, Path("fg_game.py"))
        self.calls.append(("fg_game",))
        return self.fg.pop(0) if self.fg else None

    def test_each_boot_reads_the_live_realm_twice_the_gap_apart(self):
        report = self.run_with(replace(brc_stim.DUNGEON, presence_gap_s=300))
        self.assertTrue(report["ok"], report)
        self.assertEqual([c[0] for c in self.calls].count("presence"), 4)
        self.assertEqual(self.mocks["sleep"].call_args_list.count(call(300)), 2)
        self.assertEqual([c[0] for c in self.calls[:2]], ["presence", "presence"])
        boots = [i for i, c in enumerate(self.calls) if c[0] == "start"]
        self.assertEqual([self.calls[i - 1][0] for i in boots], ["prepare", "presence"])
        self.assertEqual(self.calls[boots[1] - 2][0], "presence")

    def test_a_player_at_the_second_read_stops_before_the_boot(self):
        self.live = [None, "owner online"]
        with self.assertRaises(stim.world.WorldError) as caught:
            self.run_with(replace(brc_stim.DUNGEON, presence_gap_s=300))
        self.assertIn("owner online", str(caught.exception))
        self.assertEqual([c[0] for c in self.calls], ["presence", "presence"])

    def test_a_player_between_stimuli_stops_the_session_and_voids_the_stimulus_before(self):
        self.live = [None, None, "owner online"]
        report = self.run_with(self.GUARDED)
        self.assertEqual(self.starts(), [["wipe"]])
        wipe, = report["stimuli"]
        self.assertIn("owner online", wipe["void"])
        self.assertIn("owner online", report["error"])
        self.assertIn("wipe", report["error"])
        self.assertEqual({g["name"]: g["verdict"] for g in report["gates"]}["G8"], "no data")
        self.assertFalse(report["ok"])
        self.assertTrue(report["stopped"])

    def test_a_busy_check_between_stimuli_voids_the_stimulus_before(self):
        report = self.run_with(self.GUARDED, fg=[None, "fg_game: busy"])
        self.assertEqual(self.starts(), [["wipe"]])
        self.assertEqual(report["stimuli"][0]["void"], "fg_game: busy")
        self.assertIn("fg_game", report["error"])
        self.assertFalse(report["ok"])

    def test_a_busy_check_mid_stimulus_aborts_it_void(self):
        self.native = test_brc_stim.FakeNative(never_done={"wipe"})
        with patch.object(stim, "FG_NOW_S", 0):
            report = self.run_with(self.GUARDED, fg=[None, "fg_game: busy"])
        self.assertIn("dojo brc abort", self.native.sent)
        self.assertEqual(self.starts(), [["wipe"]])
        self.assertEqual(report["stimuli"][0]["void"], "fg_game: busy")
        self.assertIn("fg_game", report["error"])
        self.assertFalse(report["ok"])
        self.assertTrue(report["stopped"])

    def test_the_check_runs_at_most_every_fg_now_s_through_a_stimulus(self):
        self.assertEqual(stim.FG_NOW_S, 30)
        report = self.run_with(self.GUARDED)
        self.assertTrue(report["ok"], report)
        stimuli = sum(len(s) for s in self.GUARDED.sessions)
        self.assertEqual(self.fg_reads, 2 * stimuli)  # its first poll, then between: each ends within FG_NOW_S

    def test_without_the_guards_neither_check_runs(self):
        report = self.run_with(brc_stim.DUNGEON)
        self.assertTrue(report["ok"], report)
        self.assertEqual(self.fg_reads, 0)
        self.assertEqual([c[0] for c in self.calls].count("presence"), 2)
        self.assertNotIn(call(300), self.mocks["sleep"].call_args_list)
        self.assertEqual((brc_stim.DUNGEON.presence_gap_s, brc_stim.DUNGEON.live_guards), (0, False))

    def test_a_void_stimulus_is_never_judged_and_fails_the_run(self):
        done = dict(cleanup=True, failure="", lines=["a line"])
        cases = [dict(name="wipe", void="fg_game: busy", observation=done), dict(name="puppy", observation=done)]
        self.assertEqual(stim.stimuli_of(cases), {"puppy": ["a line"]})
        d = replace(brc_stim.DUNGEON, sessions=((("wipe", None), ("puppy", None)),), gates=())
        report = dict(stimuli=cases, gates=[], stopped=True)
        self.assertFalse(stim.passed(report, d))
        self.assertTrue(stim.passed(dict(report, stimuli=[dict(cases[0], void=None), cases[1]]), d))


if __name__ == "__main__":
    unittest.main()
