"""The wiring of what a person reads of the Throne of the Tides (modules/mod-dojo/src/Runtime/DojoTottWatch.cpp):
Ozumat's fight and the hall before Ghur'sha. What each hook hands on is pinned here from the source; what is made of it
is the native tests' (TestTottOzumat.cpp, TestTottHall.cpp)."""

import re
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[2] / "modules" / "mod-dojo" / "src" / "Runtime"
WATCH = RUNTIME / "DojoTottWatch.cpp"


class TottWatchWiringTest(unittest.TestCase):
    def setUp(self):
        self.assertTrue(WATCH.exists(), "no DojoTottWatch.cpp")
        self.text = WATCH.read_text(encoding="utf-8")

    def method(self, name):
        found = re.findall(rf"^    void {name}\([^{{]*\) override\n    \{{\n(.*?)^    \}}$", self.text, re.M | re.S)
        self.assertEqual(len(found), 1, f"one {name}")
        return found[0]

    def test_it_stands_apart_from_the_observer_the_judge_reads(self):
        """Nothing here can change a line the judge reads, and nothing there feeds this."""
        self.assertNotRegex(self.text, r"\bRun\b|RunOf|DojoTottObserver\.h")
        observer = (RUNTIME / "DojoTottObserver.cpp").read_text(encoding="utf-8")
        self.assertNotRegex(observer, r"DojoTottOzumat|DojoTottHall|OzumatWatch|HallWatch")

    def test_it_is_registered_before_the_observer(self):
        """As the party leaves, its lines come before the observer's mech line, which ends the run's."""
        raid = (RUNTIME / "DojoRaid.cpp").read_text(encoding="utf-8")
        self.assertRegex(raid, r"\n    AddSC_dojo_tott_watch\(\);[^\n]*\n    AddSC_dojo_tott\(\);\n")

    def test_it_runs_only_in_the_training_builds_offline_acceptance(self):
        self.assertRegex(self.text, r"#if DOJO_TRAINING_BUILD\n#if defined\(DOJO_OFFLINE_ACCEPTANCE\) && "
                                    r"DOJO_OFFLINE_ACCEPTANCE\n")
        self.assertEqual(self.text.count("void AddSC_dojo_tott_watch() { }"), 2)

    def test_it_changes_nothing_in_the_world(self):
        self.assertNotRegex(self.text, r"(->|\.)(Set(?!At)\w*|Cast\w*|Kill|DealDamage|\w*Teleport\w*|AddAura|"
                                       r"RemoveAura\w*|Despawn\w*|Attack\w*|Summon\w*)\(")
        for name in ("OnDamage", "ModifySpellDamageTaken", "ModifyPeriodicDamageAurasTick", "ModifyMeleeDamage"):
            self.assertNotRegex(self.method(name), r"\bdamage\s*[-+*/]?=[^=]", name)

    def test_the_damage_a_member_takes_and_deals_is_told_with_the_health_it_finds(self):
        body = self.method("OnDamage")
        self.assertRegex(body, r"watch->Hurt\(victim->GetGUID\(\)\.GetRawValue\(\), [^;]*\bdamage, "
                               r"victim->GetHealth\(\),\s*Now\(\)\);")
        self.assertRegex(body, r"attacker->GetCharmerOrOwnerPlayerOrPlayerItself\(\)")
        self.assertRegex(body, r"watch->Dealt\(\w+->GetGUID\(\)\.GetRawValue\(\), victim->GetEntry\(\), damage, "
                               r"victim->GetHealth\(\)\);")

    def test_a_member_acts_by_a_swing_or_a_cast_of_their_own(self):
        """A tick of what they cast before, a proc and a pet's swing are none; a hunter's auto shot is their swing."""
        self.assertRegex(self.method("ModifyMeleeDamage"), r"Acted\(attacker\)")
        self.assertNotIn("Acted", self.method("ModifyPeriodicDamageAurasTick"))
        self.assertNotIn("Acted", self.method("ModifySpellDamageTaken"))
        self.assertRegex(self.method("OnSpellCast"),
                         r"!spell->IsTriggered\(\) \|\| spellInfo->IsAutoRepeatRangedSpell\(\)")
        self.assertRegex(self.text, r"void Acted\(Unit\* unit\)\n\{\n    if \(!unit \|\| !unit->IsPlayer\(\)")

    def test_a_reading_has_every_living_member(self):
        self.assertRegex(self.text, r"now\.members\[guid\] = MemberNow\{ player->isMoving\(\), "
                                    r"player->IsNonMeleeSpellCast\(false, false, true\) \};")

    def test_the_hall_is_read_by_spawn_id_and_only_what_is_in_the_world(self):
        self.assertRegex(self.text, r"for \(uint32 const spawn : Id::HallSpawns\)")
        self.assertRegex(self.text, r"IsInWorld\(\)\)\n\s*seen\[spawn\] = seen\[spawn\] \|\| \S+->IsAlive\(\);")


if __name__ == "__main__":
    unittest.main()
