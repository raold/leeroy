"""The Stonecore run's ids (Dojo::Stonecore in modules/mod-dojo/src/Lib/DojoStonecoreRun.h) against their sources:
mod-leeroy's Stonecore scripts, dungeon-clear's patch 0017, the observer and the judge. The Lib builds without the core
and keeps its own copy; the observer static_asserts the entries against Stonecore.h, but only in the runtime build CI
never compiles, so this keeps the copy honest on every change. The formation, the Rock Borer, the well and the intro
triggers' scripts come from the staged world rows, which stay local (task9-prereg.md section 8, item 10)."""

import re
import unittest
from pathlib import Path

from leeroy_dojo.realm import stonecore

REPO = Path(__file__).resolve().parents[2]
LIB = REPO / "modules" / "mod-dojo" / "src" / "Lib" / "DojoStonecoreRun.h"
LIB_CPP = REPO / "modules" / "mod-dojo" / "src" / "Lib" / "DojoStonecoreRun.cpp"
OBSERVER = REPO / "modules" / "mod-dojo" / "src" / "Runtime" / "DojoStonecoreObserver.cpp"
SCRIPTS = REPO / "modules" / "mod-leeroy" / "src" / "Dungeons" / "Stonecore"
DC_0017 = next((REPO / "patches" / "mod-dungeon-clear").glob("0017-*.patch"))
STRATEGY = next((REPO / "patches" / "mod-playerbots").glob("*-feat-Dungeon-Stonecore-Add-a-strategy-*.patch"))

# Each Lib constant the scripts name: the file and the name it has there.
SOURCES = {
    "CorborusEntry": ("Stonecore.h", "BOSS_CORBORUS"),
    "SlabhideEntry": ("Stonecore.h", "BOSS_SLABHIDE"),
    "OzrukEntry": ("Stonecore.h", "BOSS_OZRUK"),
    "AzilEntry": ("Stonecore.h", "BOSS_HIGH_PRIESTESS_AZIL"),
    "ChargeStalker": ("Stonecore.h", "NPC_TRASHING_CHARGE"),
    "LavaFissure": ("Stonecore.h", "NPC_LAVA_FISSURE"),
    "StalactiteTrigger": ("Stonecore.h", "NPC_STALACTITE_TRIGGER"),
    "DevoutFollower": ("Stonecore.h", "NPC_DEVOUT_FOLLOWER"),
    "SeismicShard": ("Stonecore.h", "NPC_SEISMIC_SHARD"),
    "WallEntry": ("Stonecore.h", "GAMEOBJECT_SLABHIDE_ROCK_WALL"),
    "GroundSlam": ("Ozruk.cpp", "SPELL_GROUND_SLAM"),
    "WellDamage": ("Azil.cpp", "SPELL_GRAVITY_WELL_DAMAGE"),
    "ShardMissile": ("Azil.cpp", "SPELL_SEISMIC_SHARD_MISSLE"),
}
# The run's casts (CastsDone in DojoStonecoreRun.cpp), each spell by its script's name.
CAST_SPELLS = {81629: ("Corborus.cpp", "SPELL_SUBMERGE"), 81828: ("Corborus.cpp", "SPELL_TRASHING_CHARGE_EFFECT"),
               80800: ("Slabhide.cpp", "SPELL_LAVA_FISSURE_ERUPTION"), 80807: ("Slabhide.cpp", "SPELL_SAND_BLAST"),
               80656: ("Slabhide.cpp", "SPELL_STALACTITE_SUMMON"), 78807: ("Ozruk.cpp", "SPELL_SHATTER"),
               78903: ("Ozruk.cpp", "SPELL_GROUND_SLAM"), 79340: ("Azil.cpp", "SPELL_SUMMON_GRAVITY_WELL"),
               79014: ("Azil.cpp", "SPELL_SEISMIC_SHARD_MISSLE")}
# The two hit spells the run reads with no field: Gravity Well's and Force Grip's damage.
DAMAGE_SPELLS = {79249: ("Azil.cpp", "SPELL_GRAVITY_WELL_DAMAGE"), 79358: ("Azil.cpp", "SPELL_FORCE_GRIP_DAMAGE")}


def lib_constants() -> dict:
    """Every `inline constexpr uint32_t A = 1, B = 2;` of the Lib's header, by name."""
    found = {}
    for decl in re.findall(r"inline constexpr uint(?:32|64)_t ([^;]+);", LIB.read_text(encoding="utf-8")):
        for name, value in re.findall(r"(\w+) = (\d+)", decl):
            found[name] = int(value)
    return found


def script_value(file: str, name: str) -> int:
    text = (SCRIPTS / file).read_text(encoding="utf-8")
    found = re.search(rf"\b{name}\s*=\s*(\d+)", text)
    if not found:
        raise AssertionError(f"{name} not in {file}")
    return int(found.group(1))


def table_spells(name: str) -> list:
    """The spell column of one of DojoStonecoreRun.cpp's constexpr tables, as the Lib names or numbers them."""
    text = LIB_CPP.read_text(encoding="utf-8")
    body = re.search(rf"{name} = \{{ \{{(.*?)\}} \}};", text, re.S).group(1)
    return [row.split(",")[col].strip() for row, col in
            ((r, 1 if name == "CastsDone" else 0) for r in re.findall(r"\{ ([^{}]+) \}", body))]


def resolve(token: str, constants: dict) -> int:
    return int(token) if token.isdigit() else constants[token]


class StonecoreIdsTest(unittest.TestCase):
    def test_every_named_id_is_its_scripts(self):
        constants = lib_constants()
        for name, (file, script_name) in SOURCES.items():
            with self.subTest(name=name):
                self.assertEqual(constants[name], script_value(file, script_name))

    def test_the_intro_triggers_are_the_ones_dungeon_clear_sends(self):
        constants = lib_constants()
        patch = DC_0017.read_text(encoding="utf-8")
        for name, dc_name in (("CorborusIntroTrigger", "AREATRIGGER_CORBORUS_INTRO"),
                              ("SlabhideIntroTrigger", "AREATRIGGER_SLABHIDE_INTRO")):
            with self.subTest(name=name):
                dc = re.search(rf"^\+\s*constexpr uint32 {dc_name} = (\d+);", patch, re.M)
                self.assertEqual(constants[name], int(dc.group(1)))

    def test_each_counted_cast_is_its_scripts_spell(self):
        constants = lib_constants()
        spells = [resolve(token, constants) for token in table_spells("CastsDone")]
        grip = script_value("Azil.cpp", "SPELL_FORCE_GRIP")
        self.assertEqual(sorted(set(spells) - {grip}), sorted(CAST_SPELLS))
        for spell, (file, script_name) in CAST_SPELLS.items():
            with self.subTest(spell=spell):
                self.assertEqual(spell, script_value(file, script_name))
        self.assertEqual(f"GripSpell = {grip}", re.search(r"GripSpell = \d+", OBSERVER.read_text("utf-8")).group(0))

    def test_the_hit_spells_are_the_judges_everywhere(self):
        """The Lib's HitRules, the observer's HitSpells and the judge's HIT_SPELLS are one set."""
        constants = lib_constants()
        lib = {resolve(token, constants) for token in table_spells("HitRules")}
        self.assertEqual(lib, set(stonecore.HIT_SPELLS))
        observer = re.search(r"HitSpells = \{([^}]*)\};", OBSERVER.read_text(encoding="utf-8")).group(1)
        tokens = [t.strip().removeprefix("S::") for t in observer.split(",") if t.strip()]
        self.assertEqual({resolve(t, constants) for t in tokens}, set(stonecore.HIT_SPELLS))
        self.assertEqual(constants["WellDamage"], stonecore.WELL_DAMAGE)
        for spell, (file, script_name) in DAMAGE_SPELLS.items():
            with self.subTest(spell=spell):
                self.assertEqual(spell, script_value(file, script_name))

    def test_a_shard_is_launched_by_one_spell_and_hits_with_another(self):
        """The audit's stonecore-1 (PM 2026-12-24): the script casts the missile 79014, which does no damage; 79021
        does, as the bots' strategy names it. The missile stays the floor's cast and is no hit spell."""
        constants = lib_constants()
        impact = int(re.search(r"^\+\s*SPELL_AZIL_SHARD_IMPACT = (\d+),", STRATEGY.read_text(encoding="utf-8"),
                               re.M).group(1))
        self.assertEqual(impact, 79021)
        self.assertEqual(constants.get("ShardDamage"), impact)
        hits = {resolve(token, constants) for token in table_spells("HitRules")}
        casts = {resolve(token, constants) for token in table_spells("CastsDone")}
        missile = script_value("Azil.cpp", "SPELL_SEISMIC_SHARD_MISSLE")
        for name, spells in (("the Lib", hits), ("the judge", stonecore.HIT_SPELLS)):
            with self.subTest(hits=name):
                self.assertIn(impact, spells)
                self.assertNotIn(missile, spells)
        self.assertIn(missile, casts)
        self.assertNotIn(impact, casts)

    def test_the_summons_and_hazards_are_stonecore_entries(self):
        """Every entry the run or the observer reads is one the judge knows for the instance."""
        constants = lib_constants()
        for name in ("CorborusEntry", "SlabhideEntry", "OzrukEntry", "AzilEntry", "ChargeStalker", "LavaFissure",
                     "StalactiteTrigger", "DevoutFollower", "SeismicShard", "GravityWell"):
            with self.subTest(name=name):
                self.assertIn(constants[name], stonecore.STONECORE_ENTRIES)


if __name__ == "__main__":
    unittest.main()
