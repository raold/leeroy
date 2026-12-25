"""The Stonecore gate's observer (modules/mod-dojo/src/Runtime/DojoStonecoreObserver.cpp), its source pins: the runtime
is never compiled by CI (only mod-dojo's disabled variant), so what task 9 registers about it is pinned in its source
here, as test_tjs_observer.py does for the Temple of the Jade Serpent's."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / "modules" / "mod-dojo" / "src" / "Runtime"
OBSERVER = RUNTIME / "DojoStonecoreObserver.cpp"
OBSERVER_H = RUNTIME / "DojoStonecoreObserver.h"
RAID = RUNTIME / "DojoRaid.cpp"
# Every hook the observer feeds the run from, by the core's own method name.
HOOKS = ("OnPlayerEnterAll", "OnPlayerLeaveAll", "OnDestroyMap", "OnMapUpdate", "OnBeforeSetBossState",
         "OnAfterUpdateEncounterState", "CanAreaTrigger", "OnDamage", "DealDamage", "ModifySpellDamageTaken",
         "ModifyPeriodicDamageAurasTick", "OnUnitEnterEvadeMode", "OnUnitEnterCombat", "OnUnitDeath", "OnSpellPrepare",
         "OnSpellCast", "OnSpellCastCancel", "OnCreatureAddWorld", "OnCreatureRemoveWorld", "OnGameObjectStateChanged",
         "OnPlayerRewardKillRewarder", "OnPlayerGiveXP", "OnPlayerJustDied", "OnPlayerResurrect")
# The flags of those that have one, by script: the core never calls a hook whose flag is left out, and what it counts
# then reads 0 for ever. DealDamage has none.
FLAGS = {"ScMaps": "ON_DESTROY_MAP ON_MAP_UPDATE ON_PLAYER_ENTER_ALL ON_PLAYER_LEAVE_ALL",
         "ScStates": "ON_BEFORE_SET_BOSS_STATE ON_AFTER_UPDATE_ENCOUNTER_STATE",
         "ScUnits": "ON_DAMAGE MODIFY_SPELL_DAMAGE_TAKEN MODIFY_PERIODIC_DAMAGE_AURAS_TICK ON_UNIT_ENTER_EVADE_MODE "
                    "ON_UNIT_ENTER_COMBAT ON_UNIT_DEATH",
         "ScSpells": "ON_PREPARE ON_CAST ON_CAST_CANCEL",
         "ScXp": "ON_REWARD_KILL_REWARDER ON_GIVE_EXP ON_PLAYER_JUST_DIED ON_PLAYER_RESURRECT"}
# The run's ids, each pinned against mod-leeroy's Stonecore.h at compile time.
PINNED = ("L::BOSS_CORBORUS) == S::CorborusEntry", "L::BOSS_SLABHIDE) == S::SlabhideEntry",
          "L::BOSS_OZRUK) == S::OzrukEntry", "L::BOSS_HIGH_PRIESTESS_AZIL) == S::AzilEntry",
          "L::NPC_TRASHING_CHARGE) == S::ChargeStalker", "L::NPC_LAVA_FISSURE) == S::LavaFissure",
          "L::NPC_STALACTITE_TRIGGER) == S::StalactiteTrigger", "L::NPC_DEVOUT_FOLLOWER) == S::DevoutFollower",
          "L::NPC_SEISMIC_SHARD) == S::SeismicShard", "L::ENCOUNTER_COUNT) == S::BossCount")


def observer() -> str:
    return OBSERVER.read_text(encoding="utf-8") if OBSERVER.exists() else ""


def body_of(text: str, name: str) -> str:
    """The body of the first method named name, by its braces; empty when there is none."""
    found = re.search(rf"\b{name}\([^{{;]*\)[^{{;]*\{{", text)
    if not found:
        return ""
    depth, start = 0, found.end() - 1
    for i in range(start, len(text)):
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        if depth == 0:
            return text[start:i + 1]
    return ""


class ObserverSourceTest(unittest.TestCase):
    def assertHas(self, text: str, pattern: str):
        """A pattern in a source, failing with the pattern rather than the whole file."""
        self.assertTrue(re.search(pattern, text), f"no match for {pattern}")

    def test_it_is_registered_after_the_tjs_observer(self):
        raid = RAID.read_text(encoding="utf-8")
        self.assertIn('#include "DojoStonecoreObserver.h"', raid)
        self.assertHas(raid, r"AddSC_dojo_tjs\(\);\n\s*AddSC_dojo_stonecore\(\);\n")
        self.assertTrue(OBSERVER_H.exists())
        self.assertIn("void AddSC_dojo_stonecore();", OBSERVER_H.read_text(encoding="utf-8"))

    def test_it_runs_only_in_the_training_builds_offline_acceptance(self):
        """As TJS's: the sets run dungeon-clear parties, which only the offline acceptance build carries; any other
        build gets an empty AddSC."""
        text = observer()
        self.assertTrue(text.startswith("// This file is part of leeroy (mod-dojo)"))
        guard = "#if DOJO_TRAINING_BUILD\n#if defined(DOJO_OFFLINE_ACCEPTANCE) && DOJO_OFFLINE_ACCEPTANCE\n"
        self.assertIn(guard, text)
        self.assertEqual(len(re.findall(r"#else\nvoid AddSC_dojo_stonecore\(\) \{ \}\n#endif", text)), 2)

    def test_a_run_opens_with_its_first_player_and_before_it_is_told_of_them(self):
        """Opened after, the first member would have no number, XP line or hits; opened as the map is made, an instance
        nobody enters would have a run."""
        self.assertEqual(observer().count("OpenRun("), 2)  # its own definition, and the one call
        entry = body_of(observer(), "OnPlayerEnterAll")
        self.assertIn("OpenRun(map);", entry)
        self.assertLess(entry.index("OpenRun(map);"), entry.index("->Entered("))

    def test_it_keeps_to_map_725_instances(self):
        text = observer()
        self.assertIn("map->GetId() == L::MapId && map->GetInstanceId() != 0", text)
        self.assertIn("static_assert(L::MapId == 725);", text)

    def test_its_ids_are_mod_leeroys(self):
        text = observer()
        for pinned in PINNED:
            with self.subTest(pinned=pinned):
                self.assertIn(pinned, text)

    def test_it_feeds_the_run_from_every_designed_hook(self):
        text = observer()
        for hook in HOOKS:
            with self.subTest(hook=hook):
                self.assertTrue(body_of(text, hook), f"no {hook}")

    def test_every_hook_with_a_flag_is_registered(self):
        """The review's R8 (#824)."""
        text = observer()
        for name, flags in FLAGS.items():
            with self.subTest(name=name):
                found = re.search(rf"\b{name}\(\) : \w+\(\"\w+\", (?:true, )?\{{([^}}]*)\}}\)", text)
                self.assertIsNotNone(found, "its list of hooks")
                self.assertEqual(sorted(re.findall(r"HOOK_(\w+)", found.group(1))), sorted(flags.split()))

    def test_it_samples_every_kind_of_summon_c5_counts(self):
        """The review's R9 (#824): one left out of the list is never alive, so C5 passes on it unseen."""
        counted = re.search(r"CountedSummons = \{([^}]*)\};", observer()).group(1)
        self.assertEqual([word.strip() for word in counted.split(",")], [
            "S::RockBorer", "S::ChargeStalker", "S::LavaFissure", "S::StalactiteTrigger", "43357", "S::DevoutFollower",
            "S::GravityWell", "S::SeismicShard"])

    def test_every_hook_is_an_override(self):
        """r1 M-6: a misspelt hook without override compiles as a new method nobody calls, and CI never compiles the
        runtime: each hook's own signature says override."""
        text = observer()
        for hook in HOOKS:
            with self.subTest(hook=hook):
                found = re.search(rf"\b{hook}\([^{{;]*\)[^{{;]*\{{", text)
                self.assertIsNotNone(found, f"no {hook}")
                self.assertIn(" override", found.group(0))

    def test_it_never_handles_an_area_trigger(self):
        """The core skips a trigger's own script when an ALE script returns true: the intro's sent step only looks."""
        body = body_of(observer(), "CanAreaTrigger")
        self.assertTrue(body)
        self.assertNotIn("return true", body)
        self.assertEqual(len(re.findall(r"\breturn\b", body)), 2)
        self.assertEqual(body.count("return false;"), 2)

    def test_it_samples_every_200_ms(self):
        body = body_of(observer(), "OnMapUpdate")
        self.assertIn("t.sinceSample < S::SampleMs", body)
        self.assertIn("SampleNow(map, *run, t);", body)

    def test_the_close_reads_the_living_summons_as_a_sample_does(self):
        """A sample can come late, so the last player's leave may be the first reading five seconds after a kill. A map
        that unloads has nothing left to read."""
        text = observer()
        self.assertIn("run.Summons(AliveIn(map, t), now);", body_of(text, "SampleNow"))
        close = " ".join(body_of(text, "Close").split())
        self.assertIn("Close(States(ScriptOf(leftBy)), PresentOf(leftBy), AliveIn(leftBy, t), Now())", close)
        self.assertIn("Close(t.states, t.present, std::nullopt, Now())", close)

    def test_a_sample_s_excess_carries_to_the_next(self):
        """r1 M-3: OnMapUpdate fires on whole world passes only, so a sample comes past SampleMs; the excess carries
        over (the run times each sample itself, for the deadband)."""
        body = body_of(observer(), "OnMapUpdate")
        self.assertIn("t.sinceSample -= uint32(S::SampleMs);", body)
        self.assertNotIn("t.sinceSample = 0;", body)

    def test_a_summon_s_death_is_marked_for_c8(self):
        """r1 I-6: C8's gold population is elites placed in creature rows (the PM's ruling of 2026-12-23)."""
        body = body_of(observer(), "OnUnitDeath")
        self.assertIn("death.summon = creature->IsSummon();", body)
        self.assertLess(body.index("death.summon = "), body.index("run->Died(death)"))

    def test_it_reads_the_world_and_writes_none_of_it(self):
        """Task 9's observer changes nothing: no instance data, flags, XP or state of its own making. A call is the
        name where an identifier starts, so the hooks it overrides (OnBeforeSetBossState, OnPlayerGiveXP) are no
        call; nor is a by-reference argument (damage, amount) ever assigned."""
        text = observer()
        for write in ("SetData(", "SetBossState(", "SetUInt32Value(", "SetUnitFlag(", "RemoveUnitFlag(",
                      "SetGoState(", "GiveXP(", "->Kill(", "CastSpell(", "AddAura(", "SetReactState(", "AttackStop(",
                      "RemoveAura", "SetHealth(", "ModifyHealth(", "DespawnOrUnsummon(", "TeleportTo(", "Respawn(",
                      "AddThreat("):  # r1 M-6
            with self.subTest(write=write):
                self.assertEqual(re.findall(r"(?<!\w)" + re.escape(write), text), [])
        self.assertEqual(re.findall(r"\b(?:damage|amount)\s*[-+*/|&]?=(?!=)", text), [])

    def test_its_write_check_sees_a_call_and_not_a_hook_of_the_same_name(self):
        hook = "void OnBeforeSetBossState(uint32 id) override {}\nvoid OnPlayerGiveXP(uint32& amount) override {}"
        def calls(name, code):
            return len(re.findall(r"(?<!\w)" + re.escape(name), code))
        self.assertEqual(calls("SetBossState(", hook) + calls("GiveXP(", hook), 0)
        self.assertEqual(calls("SetBossState(", "instance->SetBossState(1, DONE);"), 1)
        self.assertEqual(calls("GiveXP(", "player->GiveXP(5, nullptr);"), 1)
        assigned = r"\b(?:damage|amount)\s*[-+*/|&]?=(?!=)"
        for line in ("amount = 0;", "damage -= 5;", "amount *= 2;"):
            with self.subTest(line=line):
                self.assertEqual(len(re.findall(assigned, line)), 1)
        for line in ("if (damage == 0)", "amount >= 5", "damage <= x", "uint32& amount"):
            with self.subTest(line=line):
                self.assertEqual(re.findall(assigned, line), [])

    def test_a_shard_s_hits_and_its_circle_are_its_damage_spell_s(self):
        """The audit's stonecore-1 (PM 2026-12-24): 79014 only launches the shard; 79021 hits, and its radius is the
        circle M4 watches round the missile's destination."""
        text = observer()
        spells = re.search(r"HitSpells = \{([^}]*)\};", text).group(1)
        self.assertHas(spells, r"\bS::ShardDamage\b")
        self.assertNotIn("S::ShardMissile", spells)
        self.assertIn("RadiusOf(S::ShardDamage, ShardFallback)", text)
        self.assertNotIn("RadiusOf(S::ShardMissile", text)
        self.assertIn("spellInfo->Id == S::ShardMissile", body_of(text, "OnSpellCast"))  # its destination

    def test_azil_s_evade_comes_with_the_players_alive_in_her_instance(self):
        """The audit's stonecore-3 (PM 2026-12-24): the run decides who of them has not died since her engage."""
        text = observer()
        hook = body_of(text, "OnUnitEnterEvadeMode")
        self.assertHas(hook, r"run->AzilEvaded\(Living\(unit->FindMap\(\)\), Now\(\)\)")
        self.assertHas(hook, r"\|\| unit->GetEntry\(\) != S::AzilEntry \|\|")  # hers alone (the review's R11, #824)
        living = body_of(text, "Living")
        self.assertIn("DoForAllPlayers", living)
        self.assertIn("IsAlive()", living)
        self.assertIn("!player->IsGameMaster()", living)

    def test_the_stimuli_read_azil_s_evades_from_the_open_run(self):
        """Gate rule H: S8 and S9 print the count C9 reads, from the same run, so S9 shows that it can count and S8 that
        a full party death does not. Without an open run there is nothing to print, never a 0."""
        text = observer()
        self.assertIn("std::optional<uint32_t> AzilEvadesSoFar(uint32_t instance);",
                      OBSERVER_H.read_text(encoding="utf-8"))
        body = " ".join(body_of(text, "AzilEvadesSoFar").split())
        self.assertIn("std::lock_guard<std::recursive_mutex> guard(observer);", body)
        self.assertIn("runs.find(instance)", body)
        self.assertIn("return std::nullopt;", body)
        self.assertIn("it->second.AzilEvades()", body)
        self.assertEqual(text.count("AzilEvadesSoFar("), 1)

    def test_c5_s_floors_are_told_each_summon_as_it_enters_the_world(self):
        """The audit's stonecore-4 (PM 2026-12-24): summons only, so a creature row of the same entry is none."""
        body = body_of(observer(), "OnCreatureAddWorld")
        self.assertEqual(body.count("SummonSeen("), 1)
        told = re.search(r"if \(summon\)\s*\{([^}]*)\}", body)
        self.assertIsNotNone(told, "the summon's own block")
        self.assertIn("run->SummonSeen(entry, Now());", told.group(1))

    def test_a_cast_is_cut_off_only_by_a_kick(self):
        """Force Grip interrupted means the school lock an interrupt sets before it cancels the cast (item 9)."""
        body = body_of(observer(), "OnSpellCastCancel")
        self.assertIn("IsSchoolLocked(spellInfo->GetSchoolMask())", body)
        self.assertIn("spellInfo->Id != GripSpell", body)


if __name__ == "__main__":
    unittest.main()
