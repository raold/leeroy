"""The Stonecore stimuli's core pins (Task 9, the PM's rulings of 2026-12-23, Q5): SUMMON_SKIP and BOSS_RESET, each a
digest of its span at core 020e207d that fails closed. Comments and spacing change nothing; a dropped or changed guard,
a missing file or a missing span refuses the run before anything starts."""

import tempfile
import unittest
from pathlib import Path

from leeroy_dojo.realm import stim, stonecore_stim, tjs_stim, tott_stim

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


if __name__ == "__main__":
    unittest.main()
