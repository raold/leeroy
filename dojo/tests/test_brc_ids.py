"""The Blackrock Caverns observer's ids (Dojo::Brc::Id in modules/mod-dojo/src/Lib/DojoBrc.h) against their sources:
mod-leeroy's Blackrock Caverns scripts, playerbots' BRC strategy (patch 0092) and the judge. The ids live in the Lib,
which the native tests build without the core, and mod-leeroy's BlackrockCaverns.h pulls in the core's headers
(CreatureAIImpl.h), so the Lib keeps its own copy, and this keeps the copy honest."""

import re
import unittest
from pathlib import Path

from leeroy_dojo.realm import brc

REPO = Path(__file__).resolve().parents[2]
LIB = REPO / "modules" / "mod-dojo" / "src" / "Lib" / "DojoBrc.h"
SCRIPTS = REPO / "modules" / "mod-leeroy" / "src" / "Dungeons" / "BlackrockCaverns"
POLICY = REPO / "modules" / "mod-leeroy" / "src" / "Lib" / "LeeroyBrcPolicy.cpp"
STRATEGY = REPO / "patches" / "mod-playerbots"

# Each Id constant: the file it comes from and the name it has there.
SOURCES = {
    "Map": ("BlackrockCaverns.h", "MapId"),
    "RazData": ("BlackrockCaverns.h", "DATA_RAZ_THE_CRAZED"),
    "RazArea": ("BlackrockCaverns.h", "DATA_RAZ_LAST_AREA_INDEX"),
    "RazAreaObsidius": ("BlackrockCaverns.h", "RAZ_AREA_INDEX_OBSIDIUS"),
    "Romogg": ("BlackrockCaverns.h", "BOSS_ROMOGG_BONECRUSHER"),
    "Corla": ("BlackrockCaverns.h", "BOSS_CORLA_HERALD_OF_TWILIGHT"),
    "Karsh": ("BlackrockCaverns.h", "BOSS_KARSH_STEELBENDER"),
    "Obsidius": ("BlackrockCaverns.h", "BOSS_ASCENDANT_LORD_OBSIDIUS"),
    "Zealot": ("BlackrockCaverns.h", "NPC_TWILIGHT_ZEALOT"),
    "EvolvedZealot": ("BlackrockCaverns.h", "NPC_EVOLVED_TWILIGHT_ZEALOT"),
    "Warden": ("BlackrockCaverns.h", "NPC_TWILIGHT_ELEMENT_WARDEN"),
    "Chain": ("0092", "NPC_CHAINS_OF_WOE"),
    "ChainsChannel": ("Romogg.cpp", "SPELL_CHAINS_OF_WOE_CHANNELED"),
    "Skullcracker": ("Romogg.cpp", "SPELL_THE_SKULLCRACKER"),
    "CallForHelp": ("Romogg.cpp", "SPELL_CALL_FOR_HELP"),
    "Evolution": ("Corla.cpp", "SPELL_EVOLUTION_STACKS"),
    "TwilightEvolution": ("Corla.cpp", "SPELL_TWILIGHT_EVOLUTION"),
    "DarkCommand": ("Corla.cpp", "SPELL_DARK_COMMAND"),
    "SuperheatedArmour": ("Karsh.cpp", "SPELL_SUPERHEATED_QUICKSILVER_ARMOR"),
    "Transformation": ("Obsidius.cpp", "SPELL_TRANSFORMATION"),
    "BeamLeaveStacks": ("0092", "BEAM_LEAVE_STACKS"),
    "MagmaBlast": ("Beauty.cpp", "SPELL_MAGMA_BLAST"),
    "TerrifyingRoar": ("Beauty.cpp", "SPELL_TERRIFYING_ROAR"),
    "BerserkerCharge": ("Beauty.cpp", "SPELL_BERSERKER_CHARGE"),
    "PupBreath": ("Beauty.cpp", "SPELL_LITTLE_BIG_FLAME_BREATH"),
    "CrepuscularVeil": ("Obsidius.cpp", "SPELL_CREPUSCULAR_VEIL"),
    "HeatWave": ("Karsh.cpp", "SPELL_HEAT_WAVE"),
    "Shadow": ("BlackrockCaverns.h", "NPC_SHADOW_OF_OBSIDIUS"),
    "PupLucky": ("BlackrockCaverns.h", "NPC_LUCKY"),
    "PupSpot": ("BlackrockCaverns.h", "NPC_SPOT"),
    "PupBuster": ("BlackrockCaverns.h", "NPC_BUSTER"),
    "Runty": ("BlackrockCaverns.h", "NPC_RUNTY"),
    "Cleave": ("Karsh.cpp", "SPELL_CLEAVE"),
    "BeamSource": ("0092", "NPC_BRC_INVISIBLE_STALKER"),
}
BOSS_DATA = ("DATA_ROMOGG_BONECRUSHER", "DATA_CORLA_HERALD_OF_TWILIGHT", "DATA_KARSH_STEELBENDER", "DATA_BEAUTY",
             "DATA_ASCENDANT_LORD_OBSIDIUS")


def lib_ids() -> dict[str, int]:
    text = LIB.read_text(encoding="utf-8")
    block = text[text.index("namespace Id\n"):text.index("}  // namespace Id")]
    return {name: int(value) for name, value in re.findall(r"inline constexpr uint32_t (\w+) = (\d+);", block)}


def lib_flat_spells() -> tuple[int, ...]:
    text = LIB.read_text(encoding="utf-8")
    found = re.search(r"FlatSpells = \{([^}]*)\};", text)
    return tuple(int(v) for v in found.group(1).split(","))


def lib_bosses() -> tuple[str, ...]:
    text = LIB.read_text(encoding="utf-8")
    found = re.search(r"enum class Boss : uint8_t\s*\{([^}]*)\}", text)
    return tuple(name.strip().lower() for name in found.group(1).split(",") if name.strip())


def source_text(where: str) -> str:
    if where == "0092":
        return next(STRATEGY.glob("0092-*.patch")).read_text(encoding="utf-8")
    return (SCRIPTS / where).read_text(encoding="utf-8")


def latest_value(name: str) -> int:
    """A playerbots constant as the series leaves it: the newest strategy patch whose added lines set it to a number."""
    for patch in sorted(STRATEGY.glob("0*.patch"), reverse=True):
        added = "\n".join(line[1:] for line in patch.read_text(encoding="utf-8").splitlines()
                          if line.startswith("+") and not line.startswith("+++"))
        found = re.findall(rf"\b{name}\s*=\s*(\d+)\b", added)
        if found:
            if len(set(found)) != 1:
                raise AssertionError(f"{name}: {len(set(found))} values in {patch.name}")
            return int(found[0])
    raise AssertionError(f"{name}: no patch sets it")


def source_value(text: str, name: str) -> int:
    found = re.findall(rf"\b{name}\s*=\s*(\d+)\b", text)
    if len(set(found)) != 1:
        raise AssertionError(f"{name}: {len(set(found))} values in its source")
    return int(found[0])


class BrcIdsTest(unittest.TestCase):
    def test_every_id_is_its_source_s(self):
        ids = lib_ids()
        self.assertEqual(set(ids), set(SOURCES), "every Id constant has a source, and every source an Id constant")
        for name, (where, there) in SOURCES.items():
            with self.subTest(id=name):
                self.assertEqual(ids[name], source_value(source_text(where), there))

    def test_the_flat_spells_are_the_judge_s(self):
        self.assertEqual(lib_flat_spells(), brc.FLAT_SPELLS)

    def test_beauty_s_puppies_are_the_three_she_calls_into_her_fight(self):
        """Her script calls everything she summoned but Runty."""
        self.assertIn("inline constexpr std::array<uint32_t, 3> Pups = { PupLucky, PupSpot, PupBuster };",
                      LIB.read_text(encoding="utf-8"))
        hers = source_text("Beauty.cpp")
        self.assertEqual(re.findall(r"(?:CallPuppy|DoSummon)\((NPC_\w+),", hers),
                         ["NPC_LUCKY", "NPC_SPOT", "NPC_BUSTER", "NPC_RUNTY"])
        self.assertEqual(hers.count("puppy->GetEntry() != NPC_RUNTY"), 1)

    def test_the_xp_level_is_the_judge_s(self):
        found = re.findall(r"inline constexpr uint32_t XpStimLevel = (\d+);", LIB.read_text(encoding="utf-8"))
        self.assertEqual([int(v) for v in found], [brc.XP_LEVEL])

    def test_the_bots_danger_zone_is_the_strategy_s(self):
        # 0092 set it to 16 yd; 0100 moved it to 17 (PM ruling 2026-12-23, before round 2's runs), 0109 to 13 (PM ruling
        # 2026-12-25, before any run with it).
        found = re.findall(r"inline constexpr float BotDangerYards = (\d+)\.0f;", LIB.read_text(encoding="utf-8"))
        self.assertEqual([int(v) for v in found], [latest_value("SKULLCRACKER_SAFE")])

    def test_a_post_stands_where_the_strategy_puts_it(self):
        found = re.findall(r"inline constexpr float PostYards = (\d+)\.0f;", LIB.read_text(encoding="utf-8"))
        self.assertEqual([int(v) for v in found], [latest_value("BEAM_POST_DISTANCE")])

    def test_the_bosses_with_nothing_to_check_are_those_without_player_auras(self):
        """Rule C (PM, 2026-12-24): G9 names a boss whose list is empty, whose quick kill's zero proves nothing."""
        text = POLICY.read_text(encoding="utf-8")
        block = text[text.index("PlayerAuras(std::uint32_t boss)"):]
        rows = re.findall(r"^        \{([ \d,]*)\}", block[:block.index("return auras[")], re.MULTILINE)
        self.assertEqual(len(rows), len(brc.BOSSES) + 1)  # the last for no such boss
        self.assertEqual(brc.NOTHING_TO_CHECK, tuple(b for b, row in zip(brc.BOSSES, rows) if not row.strip()))

    def test_the_boss_order_is_the_judge_s_and_the_instance_s_encounter_numbers(self):
        self.assertEqual(lib_bosses(), brc.BOSSES)
        header = source_text("BlackrockCaverns.h")
        self.assertEqual([source_value(header, data) for data in BOSS_DATA], list(range(len(BOSS_DATA))))


if __name__ == "__main__":
    unittest.main()
