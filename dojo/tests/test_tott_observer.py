"""The Throne of the Tides observer's wiring (modules/mod-dojo/src/Runtime/DojoTottObserver.cpp). CI compiles only its
disabled build, so what each hook hands the run is pinned here from the source; what the run makes of it is the native
tests' (TestTott.cpp)."""

import re
import unittest
from pathlib import Path

OBSERVER = Path(__file__).resolve().parents[2] / "modules" / "mod-dojo" / "src" / "Runtime" / "DojoTottObserver.cpp"


class TottObserverWiringTest(unittest.TestCase):
    def setUp(self):
        self.text = OBSERVER.read_text(encoding="utf-8")

    def method(self, name):
        found = re.search(rf"^    void {name}\([^{{]*\) override\n    \{{\n(.*?)^    \}}$", self.text, re.M | re.S)
        self.assertIsNotNone(found, f"one {name}")
        return found.group(1)

    def function(self, head):
        found = re.search(rf"^{re.escape(head)}\([^{{]*\)\n\{{\n(.*?)^\}}$", self.text, re.M | re.S)
        self.assertIsNotNone(found, f"one {head}")
        return found.group(1)

    def test_a_removed_aura_brings_the_unit_s_health_and_its_line_is_written(self):
        """tott-2: Erunak's health is read as his hold leaves him, before the core heals him out of combat."""
        body = self.method("OnAuraRemove")
        self.assertRegex(body, r"Write\(run->AuraRemoved\(WhoOf\(unit\), application->GetBase\(\)->GetId\(\), Now\(\),"
                               r"\s*unit->GetHealth\(\),\s*unit->GetMaxHealth\(\)\)\);")
        self.assertNotIn("erunakHealth", self.text)

    def test_every_creature_s_cast_is_counted_as_it_begins(self):
        """tott-5: Spell::prepare calls the hook for every cast that starts, triggered and kicked ones too."""
        self.assertIn("ALLSPELLHOOK_ON_PREPARE", self.text)
        body = self.method("OnSpellPrepare")
        self.assertIn("caster->IsPlayer()", body)
        self.assertIn("run->CastBegun(spellInfo->Id);", body)
        for spell in ("GeyserEruption", "FissureDamage", "AbsorbMagic"):  # the only three it locks the runs for
            self.assertIn(f"Id::{spell}", body)

    def test_a_kill_s_xp_brings_the_victim_and_the_living(self):
        """tott-4: the players alive in the instance as the core pays a kill; the rest missed it. One teleporting out
        alive is still in the map's list but out of the world, and the core pays them nothing."""
        body = self.method("OnPlayerGiveXP")
        self.assertRegex(body, r"run->XpGained\(player->GetGUID\(\)\.GetRawValue\(\), amount, victim->GetGUID\(\)"
                               r"\.GetRawValue\(\),\s*Living\(player->FindMap\(\)\), Now\(\)\);")
        self.assertIn("!victim", body)
        living = re.search(r"^std::set<uint64_t> Living\(Map\* map\)\n\{\n(.*?)^\}$", self.text, re.M | re.S)
        self.assertIsNotNone(living, "one Living(map)")
        self.assertIn("if (player->IsAlive() && player->IsInWorld())\n", living.group(1))

    def test_a_kill_s_rate_reaches_the_run_before_its_xp(self):
        """G10's gained5: the core shows a kill's rate in its own hook, just before that kill's XP."""
        self.assertRegex(self.text, r"PlayerScript\(\"DojoTottXp\",\s*\{[^}]*PLAYERHOOK_ON_REWARD_KILL_REWARDER[^}]*\}")
        body = self.method("OnPlayerRewardKillRewarder")
        self.assertIn("Tott(player->FindMap())", body)
        self.assertIn("run->KillRate(player->GetGUID().GetRawValue(), rate);", body)

    def test_a_sample_has_the_living_free_non_healers_and_their_targets(self):
        sample = re.search(r"^Sample SampleOf\(.*?^\}$", self.text, re.M | re.S).group(0)
        self.assertRegex(sample, r"if \(!player->IsCharmed\(\) && !PlayerbotAI::IsHeal\(player\)\)\n"
                                 r"\s*sample\.nonHealers\[guid\] = [^;]*GetVictim\(\)[^;]*;")

    def test_a_sample_says_whether_a_stall_reason_was_read(self):
        """Gate rule H: before_ulthok_samples shows that stalls_before_ulthok could have counted, so the sample says so
        only after a bot running dungeon-clear had its stall reason read."""
        sample = re.search(r"^Sample SampleOf\(.*?^\}$", self.text, re.M | re.S).group(0)
        self.assertRegex(sample, r"if \(PlayerbotAI\* ai = GET_PLAYERBOT_AI\(player\);"
                                 r" ai && DcRun::Of\(ai\)\.enabled\)\n\s*\{\n"
                                 r"\s*if \(!ai->[^;]*DcKey::StallReason[^;]*empty\(\)\)\n"
                                 r"\s*sample\.stalled = true;\n\s*sample\.stallRead = true;\n\s*\}\n")
        self.assertEqual(sample.count("sample.stallRead"), 1)
        self.assertEqual(self.text.count("run->Tick(States(script), SampleOf(map, script), Now())"), 1)

    def test_each_boss_s_state_is_its_own(self):
        """One boss's state read for all would open a pull for every boss at once, from the entry on."""
        body = self.function("std::array<uint8_t, BossCount> States")
        self.assertRegex(body, r"for \(uint32 i = 0; i < BossCount; \+\+i\)\n"
                               r"\s*states\[i\] = uint8\(script \? script->GetBossState\(i\) : TO_BE_DECIDED\);")

    def test_a_run_reads_the_bosses_and_the_progress_as_its_first_player_enters(self):
        """A pull or the defense used in the first second, before the first tick, is this run's."""
        body = self.function("void OpenRun")
        self.assertRegex(body, r"if \(runs\.count\(instance\)\)\n\s*return;")
        self.assertIn("InstanceScript* script = ScriptOf(map);", body)
        self.assertRegex(body, r"runs\.emplace\(instance, Run\(instance\)\)\.first->second"
                               r"\.Baseline\(States\(script\),\s*script \? script->GetData\(Id::ProgressData\) : 0,"
                               r"\s*Now\(\)\);")
        self.assertEqual(self.text.count(".Baseline("), 1)

    def test_a_run_opens_with_its_first_player_and_before_it_is_told_of_them(self):
        """Opened after, the first member would have no number and no XP line; opened as the map is made, an instance
        nobody enters would have a run."""
        self.assertEqual(self.text.count("OpenRun("), 2)  # its own definition, and the one call
        entry = self.method("OnPlayerEnterAll")
        self.assertIn("OpenRun(map);", entry)
        self.assertLess(entry.index("OpenRun(map);"), entry.index("->Entered("))

    def test_a_sample_names_the_living_without_the_surge(self):
        """Who surge_all=0 stands on. The list is the one the script renews the surge from, so nothing thins it here."""
        sample = re.search(r"^Sample SampleOf\(.*?^\}$", self.text, re.M | re.S).group(0)
        living = re.search(r"^        if \(player->IsAlive\(\)\)\n        \{\n(.*?)^        \}$", sample, re.M | re.S)
        self.assertIsNotNone(living, "one block for the living")
        self.assertRegex(living.group(1), r"\n            if \(!player->HasAura\(Id::TidalSurge\)\)\n"
                                          r"\s*sample\.unsurged\.insert\(guid\);\n")
        self.assertIn("    sample.surgeAll = anyAlive && sample.unsurged.empty();\n", sample)
        # A priest in Spirit of Redemption is alive for the core, so surge_all counts them; the line says so beside.
        self.assertRegex(living.group(1), r"\n            if \(player->HasSpiritOfRedemptionAura\(\)\)\n"
                                          r"\s*sample\.spirits\.insert\(guid\);\n")

    def test_a_raise_and_every_death_reach_the_run(self):
        self.assertRegex(self.text, r'PlayerScript\("DojoTottRaises",\s*\{ ?PLAYERHOOK_ON_PLAYER_RESURRECT ?\}\)')
        body = self.method("OnPlayerResurrect")
        self.assertIn("!Tott(player->FindMap())", body)
        self.assertIn("run->Raised(player->GetGUID().GetRawValue(), Now());", body)
        self.assertRegex(self.text, r"\n    new TottRaises\(\);\n")
        self.assertIn("run->Died(WhoOf(unit), Now());", self.method("OnUnitDeath"))

    def test_nothing_thins_what_feeds_the_surge_s_line(self):
        """The review of #840, M2: with any of these hooks narrowed the line says `na`, or a wrong 0, for a death, a
        raise, a return or a blow that was there, and the rule for a raised member would excuse the wrong kill."""
        unit = ("        if (!unit || !Tott(unit->FindMap()))\n            return;\n"
                "        std::lock_guard<std::recursive_mutex> guard(observer);\n"
                "        if (Run* run = RunOf(unit->FindMap()))\n"
                "            run->Died(WhoOf(unit), Now());\n")
        aura = ("        if (!unit || !aura || !Tott(unit->FindMap()))\n            return;\n"
                "        std::vector<int32> amounts;\n"
                "        for (uint8 i = 0; i < MAX_SPELL_EFFECTS; ++i)\n"
                "            if (AuraEffect const* effect = aura->GetEffect(i))\n"
                "                amounts.push_back(effect->GetAmount());\n"
                "        std::lock_guard<std::recursive_mutex> guard(observer);\n"
                "        if (Run* run = RunOf(unit->FindMap()))\n"
                "            Write(run->AuraApplied(WhoOf(unit), aura->GetId(), aura->GetStackAmount(), amounts, "
                "Now()));\n")
        raised = ("        if (!player || !Tott(player->FindMap()))\n            return;\n"
                  "        std::lock_guard<std::recursive_mutex> guard(observer);\n"
                  "        if (Run* run = RunOf(player->FindMap()))\n"
                  "            run->Raised(player->GetGUID().GetRawValue(), Now());\n")
        hit = ("        if (!damage || !victim || !Tott(victim->FindMap()))\n            return;\n"
               "        std::lock_guard<std::recursive_mutex> guard(observer);\n"
               "        Run* run = RunOf(victim->FindMap());\n"
               "        if (!run)\n            return;\n"
               "        if (victim->IsPlayer() && ")
        for name, start in (("OnUnitDeath", unit), ("OnAuraApply", aura), ("OnPlayerResurrect", raised),
                            ("OnDamage", hit)):
            with self.subTest(hook=name):
                self.assertEqual(self.method(name)[:len(start)], start)
        self.assertEqual(self.method("OnAuraApply"), aura)
        self.assertEqual(self.method("OnPlayerResurrect"), raised)

    def test_every_hit_on_ozumat_is_told_with_his_health_before_it(self):
        """The hook comes after his script's cap and before the health goes, so the blow leaves him exactly 1. Whoever
        dealt it: a hit nobody owns can be the blow, too."""
        body = self.method("OnDamage")
        self.assertRegex(body, r"else if \(!victim->IsPlayer\(\) && victim->GetEntry\(\) == Id::Ozumat\)\n"
                               r"\s*\{\n\s*run->Struck\(victim->GetHealth\(\), damage, Now\(\)\);\n")
        self.assertRegex(body, r"attacker \? attacker->GetCharmerOrOwnerPlayerOrPlayerItself\(\) : nullptr\)\n"
                               r"\s*run->Damage\(player->GetGUID\(\)\.GetRawValue\(\), Id::Ozumat\);")

    def test_a_sample_has_each_boss_s_health_and_the_members_alive(self):
        """For the end line: a dead or absent boss has no health to read, and nobody there is not nobody alive."""
        sample = re.search(r"^Sample SampleOf\(.*?^\}$", self.text, re.M | re.S).group(0)
        self.assertRegex(sample, r"for \(uint32 i = 0; i < BossCount; \+\+i\)\n"
                                 r"\s*if \(Creature\* boss = script->GetCreature\(i\); boss && boss->IsAlive\(\)\)\n"
                                 r"\s*sample\.bossPct\[i\] = boss->GetHealthPct\(\);")
        self.assertRegex(sample, r"sample\.alive = sample\.alive\.value_or\(0\) \+ \(player->IsAlive\(\) \? 1 : 0\);")

    def test_a_mob_s_fight_with_the_party_is_written_as_it_begins_and_ends(self):
        """PM, 2026-12-24: a short try at a boss has to show whether a patrol was in it. Only a fight with a player or
        a player's pet begins at the hook; the reading each second finds one that began on somebody else. Every spawned
        mob counts, a boss too: a mob's `left` is read against the boss's own `join`."""
        self.assertRegex(self.text, r'UnitScript\("DojoTottUnits", true, \{[^}]*UNITHOOK_ON_UNIT_ENTER_COMBAT[^}]*\}')
        begin = self.method("OnUnitEnterCombat")
        self.assertIn("!victim->GetCharmerOrOwnerPlayerOrPlayerItself()", begin)
        self.assertRegex(begin, r"Write\(watch->Joined\(mob->GetGUID\(\)\.GetRawValue\(\), MobOf\(mob\), Now\(\)\)\);")
        self.assertIn("Write(watch->Died(unit->GetGUID().GetRawValue(), Now()));", self.method("OnUnitDeath"))
        self.assertRegex(self.function("void Tick"), r"(?s)Write\(watch->Read\(TrashFighting\(map\), Now\(\)\)\);"
                                                     r".*Write\(run->Tick\(")  # before the run's lines of the reading
        self.assertIn("trash.emplace(instance, TrashWatch(instance, Now()));", self.function("void OpenRun"))
        self.assertIn("trash.erase(instance);", self.function("bool Close"))
        fighting = self.function("std::map<uint64_t, TrashMob> TrashFighting")
        self.assertIn("one->GetCombatManager().GetPvECombatRefs()", fighting)
        self.assertRegex(fighting, r"meets\(player\);\n\s*for \(Unit\* pet : player->m_Controlled\)\n"
                                   r"\s*if \(pet && pet->IsInWorld\(\)\)\n\s*meets\(pet\);")  # held by a pet alone, too
        # A spell on its way already holds the mob for the caster, not yet for the mob: it fights from the hit on.
        self.assertRegex(fighting, r"mob && mob->IsAlive\(\) && !entry\.second->IsSuppressedFor\(mob\)\)\n"
                                   r"\s*fighting\.emplace\(")
        self.assertIn("return mob && mob->GetSpawnId() ? mob : nullptr;", self.function("Creature* TrashOf"))


if __name__ == "__main__":
    unittest.main()
