"""The Temple of the Jade Serpent gate's observer (modules/mod-dojo/src/Runtime/DojoTjsObserver.cpp), its source pins:
the runtime is never compiled by CI (only mod-dojo's disabled variant), so what the plan registers about it is pinned in
its source here (jade-serpent-plan.md, Task 10, plan review r3 N3-M3; the B design's rulings Q1-Q3)."""

import hashlib
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / "modules" / "mod-dojo" / "src" / "Runtime"
OBSERVER = Path("modules/mod-dojo/src/Runtime/DojoTjsObserver.cpp")
STONECORE_OBSERVER = Path("modules/mod-dojo/src/Runtime/DojoStonecoreObserver.cpp")
BRC_OBSERVER = Path("modules/mod-dojo/src/Runtime/DojoBrcObserver.cpp")
TOTT_OBSERVER = Path("modules/mod-dojo/src/Runtime/DojoTottObserver.cpp")
VORTEX_PINNACLE_OBSERVER = Path("modules/mod-dojo/src/Runtime/DojoVortexPinnacleObserver.cpp")
OBSERVER_H = RUNTIME / "DojoTjsObserver.h"
RAID = RUNTIME / "DojoRaid.cpp"
STIMULUS = RUNTIME / "DojoTjsStimulus.cpp"
STIMULUS_H = RUNTIME / "DojoTjsStimulus.h"
LIB = ROOT / "modules" / "mod-dojo" / "src" / "Lib"
LIB_HEADERS = ("DojoTjs.h", "DojoTjsRun.h", "DojoDungeon.h")
FIXTURES = RUNTIME / "DojoFixtures.cpp"
GOLDEN = ROOT / "modules" / "mod-dojo" / "tests" / "fixtures"
KILL_REWARDER = re.compile(r"PLAYERHOOK_ON_REWARD_KILL_REWARDER|void\s+OnPlayerRewardKillRewarder\s*\(")
# Blackrock Caverns' and Throne of the Tides' golden lines, as they stand before the observer: B changes neither (Q1).
# Blackrock Caverns' own fields for its round 3 moved its pin on 2026-12-24, and gate rule H's counts moved both. The
# lines of a lost Ozumat pull moved the Throne's on 2026-12-30.
GOLDEN_SHA256 = {
    "brc_lines.jsonl": "261e57da0942c7c69805982357e9ebace249b23d66f4aee2f046e965daee50cb",
    "tott_lines.jsonl": "3faec0b440867ac88ccb1e5830ddfdfeedda4526726d7bcbeff86e48b088f0b4",
}
# Every hook the B design's section 7 feeds the run from, by the core's own method name.
HOOKS = ("OnPlayerEnterAll", "OnPlayerLeaveAll", "OnCreateMap", "OnDestroyMap", "OnMapUpdate", "OnDamage",
         "ModifySpellDamageTaken", "ModifyPeriodicDamageAurasTick", "ModifyMeleeDamage", "ModifyHealReceived",
         "OnAuraApply", "OnAuraRemove", "OnUnitDeath", "OnSpellPrepare", "OnSpellCast", "OnCreatureAddWorld",
         "OnGameObjectStateChanged", "OnAfterUpdateEncounterState", "OnPlayerGiveXP", "OnPlayerRewardKillRewarder",
         "OnPlayerJustDied", "OnPlayerResurrect", "OnUnitEnterEvadeMode")
# The core's global types the observer's headers carry: a Lib type of the same name is ambiguous under the observer's
# using-directive (r1 C1: the core's enum HitInfo, Unit.h:96).
CORE_GLOBALS = frozenset({
    "CharmType", "VictimState", "HitInfo", "UnitModifierFlatType", "UnitModifierPctType", "WeaponDamageRange",
    "UnitMods", "BaseModGroup", "BaseModType", "WeaponAttackType", "CombatRating", "DamageEffectType",
    "DiminishingLevels", "MeleeHitOutcome", "ExtraAttackSpells", "CurrentSpellTypes", "ReactStates",
    "CommandStates", "ReactiveType", "SpellCooldownFlags", "Map", "InstanceMap", "Unit", "Player", "Creature",
    "GameObject", "WorldObject", "Object", "Spell", "SpellInfo", "Aura", "AuraApplication", "AuraEffect", "Position",
    "ObjectGuid", "InstanceScript", "Group", "Item", "Loot", "Pet", "Corpse", "KillRewarder", "ChatHandler",
    "Quest", "Battleground", "PlayerbotAI"})
APPLY_LOADOUT_XP = ("    if (player->GetLevel() != l.level)\n    {\n        player->GiveLevel(uint8(l.level));\n"
                    "        player->SetUInt32Value(PLAYER_XP, 0);\n    }\n")


def observer() -> str:
    path = ROOT / OBSERVER
    return path.read_text(encoding="utf-8") if path.exists() else ""


RATE_WRITE = re.compile(r"\brate\s*(?:[-+*/]?=(?!=)|\+\+|--)|(?:\+\+|--)\s*rate\b")
DAMAGE_TESTS = re.compile(r"!\s*damage\b|\bdamage\s*(==|<=|<)\s*\d|\b0\s*==\s*damage\b")


def absorbed_hit_problems(body: str) -> list:
    """r1 M1 and r2 m2: in OnDamage, nothing before Lost may test the damage, and the player branch may not return
    before it, so a watched hit absorbed to 0 still drops its kept hit."""
    lost = body.find("Lost(")
    if lost < 0:
        return ["OnDamage never calls Lost"]
    player = body.find("ToPlayer()")
    if not 0 <= player < lost:
        return ["Lost is not in OnDamage's player branch"]
    problems = [f"a damage test before Lost: {m.group(0)}" for m in DAMAGE_TESTS.finditer(body[:lost])]
    if re.search(r"\breturn\b", body[player:lost]):
        problems.append("the player branch returns before Lost")
    return problems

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


def kill_rewarder_users():
    """Every source of the dojo build's scripts that registers or overrides the kill-rewarder hook: the repo's modules
    and the patches it applies to playerbots, dungeon-clear and the dojo's own series (a patch counts by the lines it
    adds)."""
    users = set()
    for base, patterns in (("modules", ("*.cpp", "*.h")), ("patches", ("*.patch",))):
        for pattern in patterns:
            for path in (ROOT / base).rglob(pattern):
                if "tests" in path.relative_to(ROOT).parts:
                    continue
                lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
                if path.suffix == ".patch":
                    lines = [line[1:] for line in lines if line.startswith("+") and not line.startswith("+++")]
                if any(KILL_REWARDER.search(line) for line in lines):
                    users.add(path.relative_to(ROOT))
    return users


class KillRewarderTest(unittest.TestCase):
    def test_the_gate_observers_are_the_only_kill_rewarder_users(self):
        """G10's gained5 scales each kill by the rate OnPlayerRewardKillRewarder passes by reference: no other script
        of the dojo build may register that hook, so the rate the observer reads is the core's own (N3-M3). The
        Stonecore gate's observer reads it the same way (task 9), Blackrock Caverns' and the Throne of the Tides' since
        2026-12-24, and the Vortex Pinnacle's from its start; none of the five ever writes it."""
        observers = (OBSERVER, STONECORE_OBSERVER, BRC_OBSERVER, TOTT_OBSERVER, VORTEX_PINNACLE_OBSERVER)
        self.assertEqual(kill_rewarder_users(), set(observers))
        for path in observers:
            with self.subTest(path=path.name):
                body = body_of((ROOT / path).read_text(encoding="utf-8"), "OnPlayerRewardKillRewarder")
                self.assertTrue(body, "the hook's body")
                self.assertIsNone(RATE_WRITE.search(body), "writes the rate")


class ObserverSourceTest(unittest.TestCase):
    def assertHas(self, text: str, pattern: str):
        """A pattern in a source, failing with the pattern rather than the whole file."""
        self.assertTrue(re.search(pattern, text), f"no match for {pattern}")

    def test_it_is_registered_beside_the_tott_observer(self):
        raid = RAID.read_text(encoding="utf-8")
        self.assertTrue('#include "DojoTjsObserver.h"' in raid, "DojoRaid.cpp includes the observer's header")
        self.assertHas(raid, r"AddSC_dojo_tott\(\);\n(?:\s*AddSC_\w+\(\);\n)*\s*AddSC_dojo_tjs\(\);")
        self.assertTrue(OBSERVER_H.exists() and "void AddSC_dojo_tjs();" in OBSERVER_H.read_text(encoding="utf-8"))

    def test_it_runs_only_in_the_training_builds_offline_acceptance(self):
        """As ToT's: the sets run dungeon-clear parties, which only the offline acceptance build carries; any other
        build gets an empty AddSC."""
        text = observer()
        self.assertTrue(text.startswith("// This file is part of leeroy (mod-dojo)"))
        guard = "#if DOJO_TRAINING_BUILD\n#if defined(DOJO_OFFLINE_ACCEPTANCE) && DOJO_OFFLINE_ACCEPTANCE\n"
        self.assertTrue(guard in text, "the training build's offline acceptance guard")
        self.assertEqual(len(re.findall(r"#else\nvoid AddSC_dojo_tjs\(\) \{ \}\n#endif", text)), 2)

    def test_it_keeps_to_map_960_instances(self):
        text = observer()
        self.assertTrue("Id::Map" in text, "filters on Id::Map")
        self.assertTrue("GetInstanceId() != 0" in text, "filters out the open world")

    def test_each_boss_s_state_is_its_own(self):
        """One boss's state read for all would open a pull for every boss at once, from the entry on."""
        body = body_of(observer(), "States")
        self.assertHas(body, r"for \(uint32 i = 0; i < BossCount; \+\+i\)\n"
                             r"\s*states\[i\] = uint8\(script \? script->GetBossState\(i\) : TO_BE_DECIDED\);")

    def test_a_run_reads_the_bosses_as_its_first_player_enters(self):
        """A pull begun before the first tick is this run's: the states at the entry are where it starts, and later
        entries change nothing."""
        body = body_of(observer(), "OpenRun")
        self.assertHas(body, r"if \(runs\.count\(instance\)\)\n\s*return;\n"
                             r"\s*runs\.emplace\(instance, Run\(instance, Now\(\)\)\)\.first->second"
                             r"\.Baseline\(States\(ScriptOf\(map\)\)\);")
        self.assertEqual(observer().count(".Baseline("), 1)

    def test_a_run_opens_with_its_first_player_and_before_it_is_told_of_them(self):
        """Opened after, the first member would have no number, XP line or hits; opened as the map is made, an instance
        nobody enters would have a run."""
        self.assertEqual(observer().count("OpenRun("), 2)  # its own definition, and the one call
        entry = body_of(observer(), "OnPlayerEnterAll")
        self.assertIn("OpenRun(map);", entry)
        self.assertLess(entry.index("OpenRun(map);"), entry.index("->Entered("))

    def test_a_member_on_a_far_teleport_still_counts_as_living(self):
        """The script makes a Bounds' figments from the same list, so nothing else may thin it here."""
        self.assertHas(body_of(observer(), "Living"),
                       r"if \(player->IsAlive\(\) && !player->IsGameMaster\(\)\)\n\s*\+\+living;")

    def test_it_feeds_the_run_from_every_designed_hook(self):
        text = observer()
        for hook in HOOKS:
            with self.subTest(hook=hook):
                self.assertHas(text, rf"void {hook}\(")

    def test_a_bounds_is_told_with_the_living_at_its_cast(self):
        """#818 review N3, N4: the living are counted at the Bounds' cast alone, and nobody can forget to say them."""
        text = observer()
        hooks = {}
        for hook in ("OnSpellPrepare", "OnAuraApply"):
            body, = re.findall(rf"void {hook}\(.*?\n    \}}\n", text, re.S)
            hooks[hook] = " ".join(body.split())
        self.assertIn("run->Prepared(caster->GetEntry(), spellInfo->Id, Now(), "
                      "spellInfo->Id == Id::Bounds ? Living(caster->FindMap()) : 0);", hooks["OnSpellPrepare"])
        self.assertNotIn("Living(", hooks["OnAuraApply"])
        header = (ROOT / "modules/mod-dojo/src/Lib/DojoTjsRun.h").read_text(encoding="utf-8")
        self.assertIn("void Prepared(uint32_t casterEntry, uint32_t spell, uint64_t nowMs, uint32_t living);", header)

    def test_it_classes_a_hit_by_the_floor_under_the_victim(self):
        """C6 reads the collision floor at the victim's x, y, searched down from its z + 2, never the victim's own z
        (plan P:2043, Q3 as amended)."""
        text = observer()
        self.assertHas(text, r"GetHeight\([^;]*GetPositionZ\(\) \+ 2\.0f")
        calls = re.findall(r"BandOf\(([^;]*)\);", text)
        self.assertTrue(calls, "BandOf is called")
        for call in calls:
            self.assertNotIn("GetPositionZ", call)

    def test_the_run_setup_forces_lorewalker_and_zeroes_xp_once(self):
        """Q2 (b): `.dojo tjs force suns|trial|clear` sets the force the next instance takes at its creation, which
        its open line names. Q1: each member's XP is zeroed at its first entry into the instance."""
        text = observer()
        self.assertHas(text, r'\{\s*"force"')
        self.assertHas(text, r"void OnCreateMap\([^)]*\)[^{]*\{[^}]*Consume\(")
        self.assertTrue("SetData(" in text, "the force is written into the instance")
        self.assertHas(text, r"FormatOpen\([^;]*ForcedOf\(")
        self.assertHas(text, r"ZeroXp\([^;]*\)\)\s*\n\s*player->SetUInt32Value\(PLAYER_XP, 0\);")

    def test_a_stimulus_instance_leaves_a_pending_force(self):
        """r1 M4: only a sets instance takes a pending force; an instance made while the stimulus runs takes none."""
        text = observer()
        self.assertHas(text, r"void OnCreateMap\([^)]*\)[^{]*\{[^}]*Consume\([^;]*DojoTjsStimulusActive\(\)\)")
        self.assertTrue('#include "DojoTjsStimulus.h"' in text, "the observer includes the stimulus's header")
        self.assertTrue("bool DojoTjsStimulusActive();" in STIMULUS_H.read_text(encoding="utf-8"))
        self.assertHas(STIMULUS.read_text(encoding="utf-8"),
                       r"\nbool DojoTjsStimulusActive\(\)\n\{\n\s*return trial\.active;\n\}")

    def test_the_stimulus_is_active_from_its_start_through_its_last_instance(self):
        """r1 M4's condition: trial.active is set once, by the start that returns "started" before its login phase (map
        960 is entered only in the phases after it), and cleared only where a terminal phase follows."""
        stim = STIMULUS.read_text(encoding="utf-8")
        self.assertEqual(len(re.findall(r"\bactive = true;", stim)), 1)
        self.assertHas(stim, r'\bactive = true;\n\s*Phase\("login"\);\n\s*return "started";')
        clears = re.findall(r"\bactive = false;\n\s*(Phase\([^;]*\));", stim)
        self.assertEqual(len(clears), len(re.findall(r"\bactive = false;", stim)), "each clear is followed by a phase")
        for phase in clears:
            self.assertIn(phase, ('Phase("done")', 'Phase("cleanup_failed")',
                                  'Phase(cleanup ? "done" : "cleanup_failed")'))

    def test_each_pull_s_end_is_read_while_the_boss_still_fights(self):
        """PM 2026-12-24: the end line's health, distance from home and living members. A boss read after he left his
        fight is home and whole, which says nothing, so only a living one in combat and not evading is read; where he
        evaded comes from the hook, since his leash is read every tick and the sample once a second."""
        text = observer()
        sample = body_of(text, "SampleOf")
        for word in ("sample.living = Living(map);", "sample.healthPct[", "sample.homeYards[", "Fights("):
            self.assertIn(word, sample)
        fights = body_of(text, "Fights")
        for word in ("IsAlive()", "IsInCombat()", "!creature->IsInEvadeMode()"):
            self.assertIn(word, fights)
        evade = body_of(text, "OnUnitEnterEvadeMode")
        self.assertHas(evade, r"run->Evaded\(WhoOf\(unit\), evadeReason, unit->GetExactDist\([^;]*GetHomePosition\(\)\)\);")
        self.assertIn("UNITHOOK_ON_UNIT_ENTER_EVADE_MODE", text)

    def test_an_absorbed_hit_drops_its_kept_hit(self):
        """r1 M1: a watched hit absorbed to 0 still reaches Lost, which drops its kept hit; the damage test comes after
        the player branch."""
        self.assertEqual(absorbed_hit_problems(body_of(observer(), "OnDamage")), [])

    def test_the_absorbed_hit_pin_refuses_a_damage_test_before_lost(self):
        """r2 m2: a damage test or a return anywhere before Lost, the player branch included, fails the M1 pin."""
        body = body_of(observer(), "OnDamage")
        branch = body.find("{", body.find("ToPlayer()")) + 1
        for test in ("!damage", "damage == 0", "damage <= 0", "player->IsGameMaster()"):
            with self.subTest(test=test):
                early = f"\n            if ({test})\n                return;"
                self.assertNotEqual(absorbed_hit_problems(body[:branch] + early + body[branch:]), [])

    def test_a_member_down_or_up_on_any_map_reaches_the_run(self):
        """r1 I1: a paying kill counts for each member down at it, inside the instance or not; the two player hooks
        carry each death and resurrection to the runs (the Lib keeps them for that run's entrants only)."""
        text = observer()
        for hook, call in (("OnPlayerJustDied", "Down("), ("OnPlayerResurrect", "Up(")):
            with self.subTest(hook=hook):
                body = body_of(text, hook)
                self.assertTrue(call in body, f"{hook} calls {call}")
                self.assertNotIn("Tjs(", body)  # any map
        for hook in ("PLAYERHOOK_ON_PLAYER_JUST_DIED", "PLAYERHOOK_ON_PLAYER_RESURRECT"):
            self.assertTrue(hook in text, f"{hook} is registered")
        self.assertHas(text, r"Entered\([^;]*IsAlive\(\)")
        self.assertNotIn("deadEntrants", text)

    def test_a_floor_not_found_is_no_band_reading(self):
        """r1 M3: the Lib's NoHeight is the core's INVALID_HEIGHT; at or below it the band is unknown, never dry."""
        self.assertHas(observer(), r"static_assert\(NoHeight == INVALID_HEIGHT")

    def test_no_lib_type_shares_a_core_global_s_name(self):
        """r1 C1: under the observer's using-directive a Lib type named as a global of the core is ambiguous, which only
        the MSVC /Zs would see (CI never compiles the runtime)."""
        names = set()
        for header in LIB_HEADERS:
            text = (LIB / header).read_text(encoding="utf-8")
            names |= set(re.findall(r"^(?:template\s*<[^>]*>\s*)?(?:struct|class|enum class|enum|union)\s+(\w+)",
                                    text, re.M))
            names |= set(re.findall(r"^using\s+(\w+)\s*=", text, re.M))
        self.assertTrue({"Run", "Sample", "Death"} <= names, "the Lib's types are read")
        self.assertEqual(names & CORE_GLOBALS, set())
        self.assertFalse(re.search(r"\bHitInfo\b", observer()), "the observer names no HitInfo")

    def test_only_the_tjs_setup_writes_xp_beside_apply_loadouts_level_change(self):
        """BRC's and ToT's start XP stay as they were: ApplyLoadout zeroes it only on a level change, and the only
        other writer of PLAYER_XP in the runtime is the TJS setup (Q1)."""
        writers = {path.name for path in RUNTIME.glob("*.cpp")
                   if re.search(r"SetUInt32Value\(PLAYER_XP", path.read_text(encoding="utf-8"))}
        self.assertEqual(writers, {"DojoFixtures.cpp", "DojoTjsObserver.cpp"})
        fixtures = FIXTURES.read_text(encoding="utf-8")
        self.assertEqual(fixtures.count("PLAYER_XP"), 1)
        self.assertTrue(APPLY_LOADOUT_XP in fixtures, "ApplyLoadout zeroes XP only on a level change")

    def test_brc_and_tott_golden_lines_are_unchanged(self):
        for name, digest in GOLDEN_SHA256.items():
            with self.subTest(fixture=name):
                data = (GOLDEN / name).read_bytes().replace(b"\r\n", b"\n")
                self.assertEqual(hashlib.sha256(data).hexdigest(), digest)


if __name__ == "__main__":
    unittest.main()
