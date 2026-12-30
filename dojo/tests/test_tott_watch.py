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

    def function(self, head):
        found = re.findall(rf"^{re.escape(head)}\n\{{\n(.*?)^\}}$", self.text, re.M | re.S)
        self.assertEqual(len(found), 1, f"one {head}")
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

    def test_a_hits_source_is_noted_as_it_is_reckoned(self):
        """Each hook before the damage names its spell, a swing none (0). Without it every hit would read `spell=na`."""
        for name in ("ModifySpellDamageTaken", "ModifyPeriodicDamageAurasTick"):
            self.assertRegex(self.method(name),
                             r"^        if \(spellInfo\)\n            Note\(target, attacker, spellInfo->Id\);$", name)
        self.assertRegex(self.method("ModifyMeleeDamage"), r"^        Note\(target, attacker, 0\);\n")
        self.assertRegex(self.function("void Note(Unit* target, Unit* attacker, uint32 spell)"),
                         r"\n        watch->Struck\(target->GetGUID\(\)\.GetRawValue\(\), "
                         r"attacker \? attacker->GetGUID\(\)\.GetRawValue\(\) : 0, spell, Now\(\)\);\n$")

    def test_a_reading_has_every_living_member(self):
        """Busy is a cast, a channel, the global cooldown or the wait for the next swing at a target in reach: who acts
        as often as they can is never idle, and neither is a tank (review of #866, I2 and N1)."""
        body = self.function("OzumatNow OzumatNowOf(Map* map, InstanceScript* script)")
        self.assertRegex(body, r"map->DoForAllPlayers\(\[&\]\(Player\* player\) \{\n"
                               r"        if \(!player->IsAlive\(\)\)\n            return;\n")
        self.assertRegex(body, r"\n        now\.members\[guid\] = MemberNow\{ player->isMoving\(\), "
                               r"player->IsNonMeleeSpellCast\(false, false, true\),\s+"
                               r"OnGlobalCooldown\(player\) \|\| Swinging\(player\) \};\n")
        swings = re.findall(r"^bool Swinging\(Player\* player\)\n\{\n(.*?)^\}$", self.text, re.M | re.S)
        self.assertEqual(swings, ["    Unit* victim = player->GetVictim();\n"
                                  "    return victim && player->HasUnitState(UNIT_STATE_MELEE_ATTACKING) && "
                                  "player->IsWithinMeleeRange(victim);\n"])
        self.assertRegex(self.function("bool OnGlobalCooldown(Player* player)"),
                         r"sSpellMgr->GetSpellInfo\(Id::Fireball\);\n"
                         r"    return \w+ && player->GetSpellHistory\(\)->HasGlobalCooldown\(\w+\);\n$")

    def test_ozumat_ends_phase_two_only_once_he_can_be_attacked(self):
        body = self.function("OzumatNow OzumatNowOf(Map* map, InstanceScript* script)")
        self.assertRegex(body, r"script->GetCreature\(Id::OzumatData\)\)\n    \{\n        now\.there = true;\n"
                               r"        now\.attackable = ozumat->IsAlive\(\) && "
                               r"!ozumat->HasUnitFlag\(UNIT_FLAG_NOT_SELECTABLE\);\n")

    def test_the_living_sappers_and_beasts_are_read_each_by_its_own_entry(self):
        body = self.function("OzumatNow OzumatNowOf(Map* map, InstanceScript* script)")
        self.assertRegex(body, r"GetCreatureListWithEntryInGrid\(sappers, Id::Sapper, SearchYards\);\n"
                               r"        for \(Creature\* sapper : sappers\)\n            if \(sapper->IsAlive\(\)\)\n"
                               r"                now\.sappers\[sapper->GetGUID\(\)\.GetRawValue\(\)\] = "
                               r"sapper->GetHealthPct\(\);\n")
        self.assertRegex(body, r"GetCreatureListWithEntryInGrid\(beasts, Id::BlightBeast, SearchYards\);\n"
                               r"        for \(Creature\* beast : beasts\)\n            if \(beast->IsAlive\(\)\)\n"
                               r"                now\.beasts\[beast->GetGUID\(\)\.GetRawValue\(\)\] = "
                               r"AfterOf\(beast->GetVictim\(\)\);\n")

    def test_a_beast_is_after_a_player_a_pet_a_npc_or_nobody(self):
        """`na` for a pet or Neptulon would read as nobody (review of #866, M2)."""
        self.assertRegex(self.function("After AfterOf(Unit* victim)"),
                         r"^    if \(!victim\)\n        return \{\};\n    if \(victim->IsPlayer\(\)\)\n"
                         r"        return \{ AfterKind::Player, victim->GetGUID\(\)\.GetRawValue\(\) \};\n"
                         r"    return \{ victim->GetCharmerOrOwnerPlayerOrPlayerItself\(\) \? AfterKind::Pet : "
                         r"AfterKind::Npc, 0 \};\n$")

    def test_who_stands_in_a_blight_is_who_one_has_only_just_hit(self):
        """What a Blight leaves on a member lasts 6 s after they have walked out (review of #866, I1). Where two
        overlap, the newest hit's aura takes the other's place."""
        body = self.function("OzumatNow OzumatNowOf(Map* map, InstanceScript* script)")
        self.assertRegex(body, r"\n        if \(StandsInBlight\(player\)\)\n"
                               r"            now\.inBlight\.insert\(guid\);\n")
        self.assertNotIn("HasAura", self.text)
        blight = self.function("bool StandsInBlight(Player* player)")
        self.assertRegex(blight, r"player->GetAppliedAuras\(\)\.equal_range\(Id::BlightPuddle\);\n"
                                 r"    for \(auto it = range\.first; it != range\.second; \+\+it\)\n")
        self.assertRegex(blight, r"FreshFromBlight\(aura->GetMaxDuration\(\), aura->GetDuration\(\)\)\)\n"
                                 r"\s+return true;\n    return false;\n$")

    def test_every_death_is_told_a_members_and_a_creatures(self):
        """A mob of the hall leaves the world minutes after its death, so only the death itself tells (review of #866,
        C1)."""
        body = self.method("OnUnitDeath")
        self.assertRegex(body, r"if \(!unit \|\| !Tott\(unit->FindMap\(\)\)\)\n            return;\n")
        # also while nobody is inside, and only if the core calls it at all
        self.assertRegex(body, r"= WatchesOf\(unit->FindMap\(\)\);\n        if \(!found\)\n            return;\n")
        self.assertRegex(self.text, r'UnitScript\("DojoTottWatchUnits", true, \{[^}]*\bUNITHOOK_ON_UNIT_DEATH\b[^}]*\}')
        self.assertRegex(body, r"if \(unit->IsPlayer\(\)\)\n            Write\(found->ozumat\.MemberDied\("
                               r"unit->GetGUID\(\)\.GetRawValue\(\), Now\(\)\)\);\n")
        self.assertRegex(body, r"else if \(Creature\* creature = unit->ToCreature\(\)\)\n        \{\n"
                               r"            found->hall\.Died\(creature->GetSpawnId\(\)\);\n"
                               r"            Write\(found->ozumat\.Died\(creature->GetGUID\(\)\.GetRawValue\(\), "
                               r"creature->GetEntry\(\), Now\(\)\)\);\n        \}\n")

    def test_the_hall_is_read_by_spawn_id_and_only_its_living_ones(self):
        """A body says nothing: it goes, and a mob that despawns alive leaves one for a moment too."""
        self.assertRegex(self.function("std::set<uint32_t> HallLiving(Map* map)"),
                         r"for \(uint32 const spawn : Id::HallSpawns\)\n(?s:.*)"
                         r"it->second->IsInWorld\(\) && it->second->IsAlive\(\)\)\n\s*living\.insert\(spawn\);")

    def test_each_boss_has_the_reading_of_his_own_pull(self):
        body = self.method("OnMapUpdate")
        self.assertRegex(body, r"bool const ozumat = found->party && Fighting\(script, Boss::Ozumat\);\n"
                               r"        Write\(found->ozumat\.Read\(ozumat, "
                               r"ozumat \? OzumatNowOf\(map, script\) : OzumatNow\{\}, Now\(\)\)\);\n")
        self.assertRegex(body, r"bool const ghursha = found->party && Fighting\(script, Boss::Ghursha\);\n"
                               r"(?s:.*)found->hall\.Read\(ghursha, HallLiving\(map\)\)")

    def test_the_halls_deaths_are_kept_until_the_map_goes(self):
        """PM, 2026-12-30: not only until the last player leaves, as a group does to run back from a wipe."""
        self.assertRegex(self.text, r'AllMapScript\("DojoTottWatchMaps", \{[^}]*\bALLMAPHOOK_ON_DESTROY_MAP\b[^}]*\}')
        left = self.method("OnPlayerLeaveAll")
        self.assertRegex(left, r"\n        Left\(map->GetInstanceId\(\)\);\n$")
        self.assertRegex(self.function("void Left(uint32 instance)"),
                         r"Write\(it->second\.ozumat\.Close\(Now\(\)\)\);\n    it->second\.hall\.Left\(\);\n"
                         r"    it->second\.party = false;\n$")
        self.assertRegex(self.method("OnPlayerEnterAll"),
                         r"watches\.try_emplace\(map->GetInstanceId\(\), map->GetInstanceId\(\)\)"
                         r"\.first->second\.party = true;\n$")
        self.assertRegex(self.method("OnDestroyMap"), r"\n        Left\(map->GetInstanceId\(\)\);\n"
                                                      r"        watches\.erase\(map->GetInstanceId\(\)\);\n$")
        self.assertEqual(self.text.count("watches.erase("), 1)


if __name__ == "__main__":
    unittest.main()
