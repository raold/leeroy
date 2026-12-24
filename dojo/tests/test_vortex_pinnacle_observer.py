"""The Vortex Pinnacle gate's observer (modules/mod-dojo/src/Runtime/DojoVortexPinnacleObserver.cpp), its source pins:
CI compiles only mod-dojo's disabled variant, so what the runtime registers is pinned in its source here, as
test_stonecore_observer.py does for the Stonecore's. The ids are test_vortex_pinnacle_ids.py's."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / "modules" / "mod-dojo" / "src" / "Runtime"
OBSERVER = RUNTIME / "DojoVortexPinnacleObserver.cpp"
OBSERVER_H = RUNTIME / "DojoVortexPinnacleObserver.h"
RAID = RUNTIME / "DojoRaid.cpp"
# Every hook the observer feeds the run from, and the name its script enables it by; a script that leaves a hook out of
# its list compiles, and the core then never calls it. AllCreatureScript has no list.
HOOKS = {"OnPlayerEnterAll": "ALLMAPHOOK_ON_PLAYER_ENTER_ALL", "OnPlayerLeaveAll": "ALLMAPHOOK_ON_PLAYER_LEAVE_ALL",
         "OnDestroyMap": "ALLMAPHOOK_ON_DESTROY_MAP", "OnMapUpdate": "ALLMAPHOOK_ON_MAP_UPDATE",
         "OnBeforeSetBossState": "GLOBALHOOK_ON_BEFORE_SET_BOSS_STATE",
         "OnAfterUpdateEncounterState": "GLOBALHOOK_ON_AFTER_UPDATE_ENCOUNTER_STATE",
         "OnDamage": "UNITHOOK_ON_DAMAGE", "ModifySpellDamageTaken": "UNITHOOK_MODIFY_SPELL_DAMAGE_TAKEN",
         "ModifyPeriodicDamageAurasTick": "UNITHOOK_MODIFY_PERIODIC_DAMAGE_AURAS_TICK",
         "OnAuraApply": "UNITHOOK_ON_AURA_APPLY", "OnUnitDeath": "UNITHOOK_ON_UNIT_DEATH",
         "OnSpellPrepare": "ALLSPELLHOOK_ON_PREPARE", "OnSpellCast": "ALLSPELLHOOK_ON_CAST", "OnCreatureAddWorld": None,
         "OnPlayerBeforeTeleport": "PLAYERHOOK_ON_BEFORE_TELEPORT",
         "OnPlayerRewardKillRewarder": "PLAYERHOOK_ON_REWARD_KILL_REWARDER", "OnPlayerGiveXP": "PLAYERHOOK_ON_GIVE_EXP",
         "OnPlayerJustDied": "PLAYERHOOK_ON_PLAYER_JUST_DIED", "OnPlayerResurrect": "PLAYERHOOK_ON_PLAYER_RESURRECT"}


def observer() -> str:
    return OBSERVER.read_text(encoding="utf-8") if OBSERVER.exists() else ""


def signature_of(text: str, name: str) -> str:
    """The first method named name, from its name to its body's brace; empty when there is none."""
    found = re.search(rf"\b{name}\([^{{;]*\)[^{{;]*\{{", text)
    return found.group(0) if found else ""


def body_of(text: str, name: str) -> str:
    """The body of the first method named name, by its braces; empty when there is none."""
    signature = signature_of(text, name)
    if not signature:
        return ""
    depth, start = 0, text.index(signature) + len(signature) - 1
    for i in range(start, len(text)):
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        if depth == 0:
            return text[start:i + 1]
    return ""


class VortexPinnacleObserverTest(unittest.TestCase):
    def test_it_is_registered_after_the_stonecores(self):
        raid = RAID.read_text(encoding="utf-8")
        self.assertIn('#include "DojoVortexPinnacleObserver.h"', raid)
        self.assertRegex(raid, r"AddSC_dojo_sc_stimulus\(\);\n\s*AddSC_dojo_vortex_pinnacle\(\);\n")
        self.assertTrue(OBSERVER_H.exists())
        self.assertIn("void AddSC_dojo_vortex_pinnacle();", OBSERVER_H.read_text(encoding="utf-8"))

    def test_it_runs_only_in_the_training_builds_offline_acceptance(self):
        text = observer()
        self.assertTrue(text.startswith("// This file is part of leeroy (mod-dojo)"))
        guard = "#if DOJO_TRAINING_BUILD\n#if defined(DOJO_OFFLINE_ACCEPTANCE) && DOJO_OFFLINE_ACCEPTANCE\n"
        self.assertIn(guard, text)
        self.assertEqual(len(re.findall(r"#else\nvoid AddSC_dojo_vortex_pinnacle\(\) \{ \}\n#endif", text)), 2)

    def test_it_keeps_to_map_657_instances(self):
        text = observer()
        self.assertIn("map->GetId() == L::MapId && map->GetInstanceId() != 0", text)
        self.assertIn("static_assert(L::MapId == 657);", text)

    def test_every_hook_is_an_override_that_its_script_enables(self):
        text = observer()
        for hook, enabled in HOOKS.items():
            with self.subTest(hook=hook):
                self.assertIn(" override", signature_of(text, hook))
                if enabled:
                    self.assertEqual(len(re.findall(rf"\b{enabled}\b", text)), 1)
        self.assertEqual(len(re.findall(r"\) override\s*\{", text)), len(HOOKS), "a hook this list does not know")

    def test_every_script_is_registered(self):
        text = observer()
        scripts = re.findall(r"^class (\w+) : public \w+Script$", text, re.M)
        self.assertEqual(len(scripts), 6)
        self.assertEqual(re.findall(r"^    new (\w+)\(\);", text, re.M), scripts)

    def test_it_never_stops_a_teleport(self):
        body = body_of(observer(), "OnPlayerBeforeTeleport")
        self.assertTrue(body)
        returns = re.findall(r"\breturn\b([^;]*);", body)
        self.assertEqual({value.strip() for value in returns if "dest" not in value}, {"true"})

    def test_a_sample_s_excess_carries_to_the_next(self):
        body = body_of(observer(), "OnMapUpdate")
        self.assertIn("t.sinceSample < SampleMs", body)
        self.assertIn("t.sinceSample -= SampleMs;", body)
        self.assertNotIn("t.sinceSample = 0;", body)
        self.assertIn("constexpr uint32 SampleMs = 200;", observer())

    def test_storms_edge_counts_by_the_members_cast_with_ertans_aura_as_it_is_then(self):
        """The bar reads the members' 86299 casts (task9-prereg.md section 9, addendum 5), never the hit it causes."""
        body = body_of(observer(), "OnSpellCast")
        self.assertRegex(body, r"spellInfo->Id != V::EdgeStrike\)\s*return;")
        self.assertIn("run->EdgeCast(ertan && ertan->HasAura(V::EdgeAura));", body)

    def test_a_trash_spawn_nobody_has_loaded_is_not_dead(self):
        """C7: dead means seen alive in this run, a corpse, or a respawn saved; an unloaded grid is none of them."""
        body = body_of(observer(), "TrashIn")
        self.assertIn("if (!alive && !creature && !respawn && !t.trashSeen.count(guid))", body)

    def test_the_run_hears_of_each_trash_creatures_death(self):
        """C7: a death less than 5 s old at the close is left out, so the run needs its time."""
        body = body_of(observer(), "OnUnitDeath")
        self.assertRegex(body, r"if \(TrashOf\(creature\)\)\s*run->TrashDied\(creature->GetSpawnId\(\), Now\(\)\);")

    def test_a_summon_is_no_trash(self):
        body = body_of(observer(), "OnCreatureAddWorld")
        self.assertIn("creature->IsSummon() ? std::nullopt : TrashOf(creature)", body)

    def test_it_reads_the_world_and_writes_none_of_it(self):
        text = observer()
        self.assertTrue(text)
        for write in ("SetData(", "SetBossState(", "SetUInt32Value(", "SetUnitFlag(", "RemoveUnitFlag(", "SetGoState(",
                      "GiveXP(", "->Kill(", "CastSpell(", "AddAura(", "SetReactState(", "AttackStop(", "RemoveAura",
                      "SetHealth(", "ModifyHealth(", "DespawnOrUnsummon(", "TeleportTo(", "Respawn(", "AddThreat(",
                      "SpawnGroupSpawn(", "SaveCreatureRespawnTime("):
            with self.subTest(write=write):
                self.assertEqual(re.findall(r"(?<!\w)" + re.escape(write), text), [])
        self.assertEqual(re.findall(r"\b(?:damage|amount|rate|applySickness)\s*[-+*/|&]?=(?!=)", text), [])

    def test_every_hook_takes_the_lock_before_it_reads_a_run(self):
        """Map threads and the world thread both reach the runs."""
        text = observer()
        for hook in [*HOOKS, "Struck"]:
            body = body_of(text, hook)
            self.assertTrue(body, hook)
            for use in re.finditer(r"\bRunOf\(|\bruns\b|\btracked\b|\bClose\(|\bOpenRun\(", body):
                with self.subTest(hook=hook, use=use.group(0)):
                    self.assertIn("std::lock_guard<std::recursive_mutex> guard(observer);", body[:use.start()])


if __name__ == "__main__":
    unittest.main()
