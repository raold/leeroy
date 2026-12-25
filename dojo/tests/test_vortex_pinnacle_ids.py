"""The Vortex Pinnacle run's ids (modules/mod-dojo/src/Lib/DojoVortexPinnacleRun.h) against their sources: mod-leeroy's
scripts, the observer and the judge. The Lib builds without the core and keeps its own copy; the observer static_asserts
the entries against VortexPinnacle.h, but only in the runtime build, which CI never compiles."""

import re
import unittest
from pathlib import Path

from leeroy_dojo.realm import vortex_pinnacle as vp

REPO = Path(__file__).resolve().parents[2]
LIB = REPO / "modules" / "mod-dojo" / "src" / "Lib" / "DojoVortexPinnacleRun.h"
OBSERVER = REPO / "modules" / "mod-dojo" / "src" / "Runtime" / "DojoVortexPinnacleObserver.cpp"
SCRIPTS = REPO / "modules" / "mod-leeroy" / "src" / "Dungeons" / "VortexPinnacle"

# Each Lib constant the scripts name: the file and the name it has there.
ENTRIES = {"ErtanEntry": "BOSS_GRAND_VIZIER_ERTAN", "AltairusEntry": "BOSS_ALTAIRUS", "AsaadEntry": "BOSS_ASAAD",
           "ErtansVortex": "NPC_ERTANS_VORTEX", "InvisibleStalker": "NPC_INVISIBLE_STALKER",
           "AirCurrent": "NPC_AIR_CURRENT", "StormTarget": "NPC_STORM_TARGET",
           "UnstableField": "NPC_UNSTABLE_GROUNDING_FIELD", "GroundingField": "NPC_GROUNDING_FIELD_ASAAD",
           "SkyfallStar": "NPC_SKYFALL_STAR"}
SPELLS = {"EdgeVisual": ("Ertan.cpp", "SPELL_STORMS_EDGE_VISUAL"),
          "EdgeAura": ("Ertan.cpp", "SPELL_STORMS_EDGE_PERIODIC_2"),
          "EdgeCheck": ("Ertan.cpp", "SPELL_STORMS_EDGE_TRIGGERED_1"),
          "EdgeStrike": ("Ertan.cpp", "SPELL_STORMS_EDGE_SCRIPT"),
          "CallTheWind": ("Altairus.cpp", "SPELL_CALL_THE_WIND_AURA"), "SafeArea": ("Altairus.cpp", "SPELL_SAFE_AREA"),
          "LightningBlast": ("Altairus.cpp", "SPELL_LIGHTNING_BLAST"),
          "Breath": ("Altairus.cpp", "SPELL_CHILLING_BREATH"),
          "GaleStrong": ("Trash.cpp", "SPELL_HOWLING_GALE_KNOCKBACK_STRONG"),
          "GaleWeak": ("Trash.cpp", "SPELL_HOWLING_GALE_KNOCKBACK_WEAK")}
# These the scripts never name: another spell's effect casts them (86299's, 86267's, 88322's and 86930's). The judge's
# list is the other copy (test_vortex_pinnacle_lines_golden.py holds the two together).
CAST_BY_AN_EFFECT = {"EdgeDamage": 86309, "CycloneShield": 86292, "BreathDamage": 88308, "Supremacy": 87553}


def lib_constants() -> dict:
    """Every `inline constexpr uint32_t A = 1, B = 2;` of the Lib's header with a five-digit value, by name."""
    found = {}
    for decl in re.findall(r"inline constexpr uint32_t ([^;]+);", LIB.read_text(encoding="utf-8")):
        found |= {name: int(value) for name, value in re.findall(r"(\w+) = (\d{5})\b", decl)}
    return found


def script_value(file: str, name: str) -> int:
    found = re.search(rf"\b{name}\s*=\s*(\d+)", (SCRIPTS / file).read_text(encoding="utf-8"))
    if not found:
        raise AssertionError(f"{name} not in {file}")
    return int(found.group(1))


class VortexPinnacleIdsTest(unittest.TestCase):
    def test_every_id_is_its_scripts(self):
        constants = lib_constants()
        for name, script_name in ENTRIES.items():
            with self.subTest(name=name):
                self.assertEqual(constants[name], script_value("VortexPinnacle.h", script_name))
        for name, (file, script_name) in SPELLS.items():
            with self.subTest(name=name):
                self.assertEqual(constants[name], script_value(file, script_name))
        self.assertEqual({k: v for k, v in constants.items() if k not in ENTRIES and k not in SPELLS},
                         CAST_BY_AN_EFFECT)

    def test_the_observer_pins_every_entry_at_compile_time(self):
        text = OBSERVER.read_text(encoding="utf-8") if OBSERVER.exists() else ""
        for name, script_name in ENTRIES.items():
            with self.subTest(name=name):
                self.assertIn(f"uint32(L::{script_name}) == V::{name}", text)
        self.assertIn("uint32(L::ENCOUNTER_COUNT) == V::BossCount", text)

    def test_the_judge_reads_the_same_bosses_and_aura(self):
        constants = lib_constants()
        self.assertEqual(vp.PLAYER_AURAS["ertan"], ((constants["CycloneShield"],),))
        self.assertIn((constants["SafeArea"],), vp.PLAYER_AURAS["altairus"])


if __name__ == "__main__":
    unittest.main()
