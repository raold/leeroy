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


# Every call the observer makes, each read for whether it changes anything: the core's and playerbots', which only read;
# the run's and the libraries'; the standard library's; and its own functions, casts and keywords.
READS = set("""DoForAllPlayers FindMap GetBossState GetCharmerOrOwnerPlayerOrPlayerItself GetCounter GetCreature
    GetCreatureBySpawnIdStore GetCreatureRespawnTime GetCreatureTemplate GetData GetEntry GetExactDist GetGUID
    GetGameTime GetGameTimeMS GetHealthPct GetHeight GetId GetInstanceId GetInstanceScript GetLevel GetMap GetMaxHealth
    GetPhaseMask GetPositionX GetPositionY GetPositionZ GetRawValue GetSpawnData GetSpawnDataForGroup GetSpawnId
    GetUnitTargetGUID HasAura HasPlayerFlag IsAlive IsBeingTeleported IsCreature IsGameMaster IsHeal IsInWorld IsPlayer
    IsSummon IsTank ToCreature ToInstanceMap ToPlayer getIntConfig hasLootRecipient isElite""".split())
RUN_CALLS = set("""Added AuraApplied BossStates BossSummon CastDone CastStarted CatchSpot Close Credited Died EdgeCast
    Entered GaleHit HitSpell Island IslandOfCatchBox IslandOfGround KillRate MemberDown MemberHit MemberUp Number Opened
    Port RelocateOnEnter SafeAreaOn Sample Summoned TankLoss XpGained""".split())
STD_CALLS = set("begin count emplace end equal_range erase find insert optional push_back size".split())
OWN_CALLS = set("""AddSC_dojo_vortex_pinnacle Boss BySpawn Close LOG_INFO LOG_WARN Now OpenRun OthersRemain Ours Party
    RoleOf Run RunOf SampleOf ScriptOf SpotAt States Struck TrashIn TrashOf Vp WorldOf Write WriteIf at dest for guard
    if static_assert uint32 uint64 uint8""".split())
OWN_CONTAINERS = {"death.items", "present", "runs", "t.summons", "t.trashSeen", "tracked", "trash", "world.currents",
                  "world.gales", "world.members", "world.summons"}


def observer() -> str:
    return OBSERVER.read_text(encoding="utf-8") if OBSERVER.exists() else ""


def code(text: str) -> str:
    """The text without its comments, preprocessor lines and the inside of its strings."""
    text = re.sub(r"//[^\n]*|/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"^\s*#.*$", "", re.sub(r'"(?:\\.|[^"\\\n])*"', '""', text), flags=re.M)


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

    def test_a_run_opens_with_its_first_player_and_before_it_is_told_of_them(self):
        """Opened after, the first member would have no number, XP line or hits; opened as the map is made, an instance
        nobody enters would have a run."""
        text = code(observer())
        self.assertEqual(text.count("OpenRun("), 2)  # its own definition, and the one call
        entry = body_of(text, "OnPlayerEnterAll")
        self.assertIn("OpenRun(map);", entry)
        self.assertLess(entry.index("OpenRun(map);"), entry.index("->Entered("))

    def test_a_run_reads_the_bosses_as_its_first_player_enters(self):
        """A pull begun before the first sample is this run's: the states at the entry are where it starts, and later
        entries change nothing."""
        body = " ".join(body_of(code(observer()), "OpenRun").split())
        self.assertIn("if (runs.count(instance)) return;", body)
        read, told = body.index("t.states = States(ScriptOf(map));"), body.index("run.BossStates(t.states,")
        self.assertLess(body.index("runs.emplace(instance,"), read)
        self.assertLess(read, told)

    def test_each_boss_s_state_is_its_own(self):
        """One boss's state read for all would open a pull for every boss at once, from the entry on."""
        self.assertIn("for (uint32 i = 0; i < BossCount; ++i) "
                      "states[i] = uint8(script ? script->GetBossState(i) : TO_BE_DECIDED);",
                      " ".join(body_of(code(observer()), "States").split()))

    def test_it_never_stops_a_teleport(self):
        body = body_of(observer(), "OnPlayerBeforeTeleport")
        self.assertTrue(body)
        returns = re.findall(r"\breturn\b([^;]*);", body)
        self.assertEqual({value.strip() for value in returns}, {"true"})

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

    def test_a_summon_is_no_trash(self):
        body = body_of(observer(), "OnCreatureAddWorld")
        self.assertIn("creature->IsSummon() ? std::nullopt : TrashOf(creature)", body)

    def test_it_calls_nothing_this_list_does_not_name(self):
        """It reads the world and writes none of it. Every call it makes stands here, so a new one asks whether it only
        reads. What it puts into a container goes into its own."""
        text = code(observer())
        self.assertTrue(text)
        calls = [(m[1], m[2]) for m in re.finditer(r"(->|\.|::)?\s*\b(\w+)\s*(?:<[\w:, *]+>)?\s*\(", text)]
        self.assertEqual({name for by, name in calls if by}, READS | RUN_CALLS | STD_CALLS)
        scripts = set(re.findall(r"^class (\w+) : public \w+Script$", text, re.M))
        bases = set(re.findall(r"^class \w+ : public (\w+Script)$", text, re.M))
        self.assertEqual({name for by, name in calls if not by} - set(HOOKS) - scripts - bases, OWN_CALLS)
        text = re.sub(r"\btracked\[[^;]*?\]\.", "t.", text)
        filled = set(re.findall(r"([\w.>\-]+?)\.(?:insert|erase|push_back|emplace)\(", text))
        self.assertEqual(filled, OWN_CONTAINERS)

    def test_it_changes_no_hook_argument_and_no_field_of_the_world(self):
        text = code(observer())
        self.assertTrue(text)
        given = r"(?:damage|amount|rate|applySickness)"
        for change in (rf"\b{given}\s*(?:[-+*/%|&^]|<<|>>)?=(?!=)", rf"(?:\+\+|--)\s*{given}\b",
                       rf"\b{given}\s*(?:\+\+|--)", r"->\w+(?:\.\w+)*\s*(?:[-+*/%|&^]|<<|>>)?=(?!=)"):
            with self.subTest(change=change):
                self.assertEqual(re.findall(change, text), [])

    def test_a_hits_target_is_its_victim(self):
        """Turned round, no direct hit on a member is ever recorded, and G7's clauses pass for good."""
        text = observer()
        damage = {"ModifySpellDamageTaken": ("int32& damage", "damage > 0 ? uint32(damage) : 0"),
                  "ModifyPeriodicDamageAurasTick": ("uint32& damage", "damage")}
        for hook, (taken, given) in damage.items():
            with self.subTest(hook=hook):
                self.assertIn(f"{hook}(Unit* target, Unit* attacker, {taken}, SpellInfo const* spellInfo)",
                              re.sub(r"\s+", " ", signature_of(text, hook)))
                self.assertIn(f"Struck(target, attacker, spellInfo->Id, {given});", body_of(text, hook))
        self.assertIn("static void Struck(Unit* target, Unit* attacker, uint32 spell, uint32 damage)", text)
        self.assertEqual(len(re.findall(r"\bStruck\(", text)), 3)

    def test_a_hit_is_asked_for_its_spell_before_the_lock(self):
        """Every spell hit and periodic tick on a member comes by, heals included."""
        body = body_of(observer(), "Struck")
        self.assertIn("if (!player || !V::HitSpell(spell) || !Vp(player->FindMap()))", body)
        self.assertLess(body.index("V::HitSpell(spell)"), body.index("guard(observer)"))

    def test_a_respawn_is_due_by_the_time_left(self):
        """The clock time in its place is never within a day, and trash due back in two hours passes C7."""
        self.assertIn("spawn.dueInS = respawn > now ? uint64(respawn - now) : 0;", body_of(observer(), "TrashIn"))

    def test_the_bosses_summons_are_the_librarys_list(self):
        """One missing from a second list would stand 5 s after its boss's death unseen, and C5 would pass."""
        text = re.sub(r"static_assert\([^;]*\);", "", code(observer()))
        self.assertIn("creature->IsSummon() && V::BossSummon(creature->GetEntry())", text)
        for name in ("ErtansVortex", "InvisibleStalker", "StormTarget", "UnstableField", "GroundingField",
                     "SkyfallStar"):
            with self.subTest(name=name):
                self.assertNotIn(f"V::{name}", text)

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
