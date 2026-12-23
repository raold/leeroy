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
OBSERVER_H = RUNTIME / "DojoTjsObserver.h"
RAID = RUNTIME / "DojoRaid.cpp"
FIXTURES = RUNTIME / "DojoFixtures.cpp"
GOLDEN = ROOT / "modules" / "mod-dojo" / "tests" / "fixtures"
KILL_REWARDER = re.compile(r"PLAYERHOOK_ON_REWARD_KILL_REWARDER|void\s+OnPlayerRewardKillRewarder\s*\(")
# Blackrock Caverns' and Throne of the Tides' golden lines, as they stand before the observer: B changes neither (Q1).
GOLDEN_SHA256 = {
    "brc_lines.jsonl": "addba4f97b8f71c46211615cad3c3b37f70152550e253edc9403bca358207a0f",
    "tott_lines.jsonl": "a9c91395e98ec97493e47c5822e3bc36cc015c418d931db16982063216b93946",
}
# Every hook the B design's section 7 feeds the run from, by the core's own method name.
HOOKS = ("OnPlayerEnterAll", "OnPlayerLeaveAll", "OnCreateMap", "OnDestroyMap", "OnMapUpdate", "OnDamage",
         "ModifySpellDamageTaken", "ModifyPeriodicDamageAurasTick", "ModifyMeleeDamage", "ModifyHealReceived",
         "OnAuraApply", "OnAuraRemove", "OnUnitDeath", "OnSpellPrepare", "OnSpellCast", "OnCreatureAddWorld",
         "OnGameObjectStateChanged", "OnAfterUpdateEncounterState", "OnPlayerGiveXP", "OnPlayerRewardKillRewarder")
APPLY_LOADOUT_XP = ("    if (player->GetLevel() != l.level)\n    {\n        player->GiveLevel(uint8(l.level));\n"
                    "        player->SetUInt32Value(PLAYER_XP, 0);\n    }\n")


def observer() -> str:
    path = ROOT / OBSERVER
    return path.read_text(encoding="utf-8") if path.exists() else ""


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
    def test_the_observer_is_the_only_kill_rewarder_user(self):
        """G10's gained5 scales each kill by the rate OnPlayerRewardKillRewarder passes by reference: no other script
        of the dojo build may register that hook, so the rate the observer reads is the core's own (N3-M3)."""
        self.assertEqual(kill_rewarder_users(), {OBSERVER})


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

    def test_it_feeds_the_run_from_every_designed_hook(self):
        text = observer()
        for hook in HOOKS:
            with self.subTest(hook=hook):
                self.assertHas(text, rf"void {hook}\(")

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
