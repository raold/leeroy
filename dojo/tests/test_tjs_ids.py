"""The Temple of the Jade Serpent observer's ids and numbers (Dojo::Tjs in modules/mod-dojo/src/Lib/DojoTjsRun.h)
against their sources: mod-leeroy's Temple of the Jade Serpent scripts and policy, the stimulus and the judge. The Lib
builds without the core, and mod-leeroy's TempleOfTheJadeSerpent.h pulls in the core's headers, so the Lib keeps its own
copy, and this keeps the copy honest (jade-serpent-plan.md Task 10 part B; the B design's Q3 as amended)."""

import re
import unittest
from pathlib import Path

from leeroy_dojo.realm import tjs

REPO = Path(__file__).resolve().parents[2]
LIB = REPO / "modules" / "mod-dojo" / "src" / "Lib" / "DojoTjsRun.h"
LIB_CPP = REPO / "modules" / "mod-dojo" / "src" / "Lib" / "DojoTjsRun.cpp"
TJS_LIB = REPO / "modules" / "mod-dojo" / "src" / "Lib" / "DojoTjs.h"
SCRIPTS = REPO / "modules" / "mod-leeroy" / "src" / "Dungeons" / "TempleOfTheJadeSerpent"
POLICY = REPO / "modules" / "mod-leeroy" / "src" / "Lib" / "LeeroyTjsPolicy.cpp"
POLICY_H = REPO / "modules" / "mod-leeroy" / "src" / "Lib" / "LeeroyTjsPolicy.h"
STIMULUS = REPO / "modules" / "mod-dojo" / "src" / "Runtime" / "DojoTjsStimulus.cpp"

HEADER = "TempleOfTheJadeSerpent.h"
# Each Id constant the scripts name: the file and the name it has there.
SOURCES = {
    "Map": (HEADER, "MapId"),
    "Mari": (HEADER, "NPC_WISE_MARI"),
    "Lorewalker": (HEADER, "NPC_LOREWALKER_STONESTEP"),
    "Liu": (HEADER, "NPC_LIU_FLAMEHEART"),
    "Sha": (HEADER, "NPC_SHA_OF_DOUBT"),
    "CorruptLivingWater": (HEADER, "NPC_CORRUPT_LIVING_WATER"),
    "Sun": (HEADER, "NPC_ZAO_SUN"),
    "Zao": (HEADER, "NPC_ZAO_SUNSEEKER"),
    "HauntingSha": (HEADER, "NPC_HAUNTING_SHA"),
    "Strife": (HEADER, "NPC_STRIFE"),
    "Peril": (HEADER, "NPC_PERIL"),
    "MinionOfDoubt": (HEADER, "NPC_MINION_OF_DOUBT"),
    "LesserSha": (HEADER, "NPC_LESSER_SHA"),
    "Yulon": (HEADER, "NPC_YU_LON"),
    "JadeFire": (HEADER, "NPC_JADE_FIRE"),
    "Figment": (HEADER, "NPC_FIGMENT_OF_DOUBT"),
    "BubbleBurst": ("WiseMari.cpp", "SPELL_BUBBLE_BURST"),
    "WaterBubble": ("WiseMari.cpp", "SPELL_WATER_BUBBLE_WISE"),
    "WashAway": ("WiseMari.cpp", "SPELL_WASH_AWAY"),
    "HydrolanceBottom": ("WiseMari.cpp", "SPELL_HYDROLANCE_DMG_BOTTOM"),
    "HydrolanceSide": ("WiseMari.cpp", "SPELL_HYDROLANCE_DMG"),
    "HydrolancePulse": ("WiseMari.cpp", "SPELL_HYDROLANCE_PULSE_DAMAGE"),
    "ShaCorruption": (HEADER, "SPELL_SHA_CORRUPTION_2"),
    "Intensity": ("Lorewalker.cpp", "SPELL_INTENSITY_STACK"),
    "UltimatePower": ("Lorewalker.cpp", "SPELL_ULTIMATE_POWER"),
    "JadeEssence": (HEADER, "SPELL_JADE_ESSENCE"),
    "CleansingBreath": ("Liu.cpp", "SPELL_CLEANSING_BREATH"),
    "Bounds": ("ShaOfDoubt.cpp", "SPELL_BOUNDS_OF_REALITY"),
    "GatheringDoubt": ("ShaOfDoubt.cpp", "SPELL_GATHERING_DOUBT"),
    "ReleaseDoubt": ("ShaOfDoubt.cpp", "SPELL_RELEASE_DOUBT"),
    "Touch": ("ShaOfDoubt.cpp", "SPELL_TOUCH_OF_NOTHINGNESS"),
    "WitherWill": ("ShaOfDoubt.cpp", "SPELL_WITHER_WILL"),
    "DoorMari": (HEADER, "GO_DOOR_WISE_MARI"),
    "DoorTwin": (HEADER, "GO_DOOR_TWIN_DRAGONS"),
    "DoorScrollkeepersExit": (HEADER, "GO_DOOR_SCROLLKEEPERS_EXIT"),
    "DoorFountainExit": (HEADER, "GO_DOOR_FOUNTAIN_EXIT"),
    "DoorSha": (HEADER, "GO_DOOR_SHA_OF_DOUBT"),
}
# The ids no script names: the judge's and the stimulus's.
JUDGED = {
    "WashAwayHit": dict(tjs.HIT_GROUPS)["wash_away"][0],
    "JadeFireDamage": dict(tjs.HIT_GROUPS)["jade_fire"][0],
    "CorruptedWaters": tjs.CORRUPTED_WATERS,
    "ShaMelee": dict(tjs.HIT_GROUPS)["sha_melee"][0],
}
STIMULUS_NAMED = {"Nothingness": "Nothingness"}
# The library's elites, by the names the header gives them.
LIB_ELITES = ("NPC_THE_NODDING_TIGER", "NPC_GOLDEN_BEETLE", "NPC_TALKING_FISH", "NPC_JIANG", "NPC_CRYBABY_HOZEN",
              "NPC_THE_SONGBIRD_QUEEN", "NPC_XIANG", "NPC_HAUNTING_SHA_3")
BANDS = ("WadingLow", "WadingHigh", "LowerLow", "LowerHigh", "WadingFront", "WadingBehind", "LowerReach")
HIT_BOSSES = {"mari": (106267, 106105, 106104, 106334, 115167), "liu": (107110,), "sha": (106736, 0)}


def lib_text() -> str:
    return LIB.read_text(encoding="utf-8")


def lib_ids() -> dict[str, int]:
    text = lib_text()
    block = text[text.index("namespace Id\n"):text.index("}  // namespace Id")]
    return {name: int(value) for name, value in re.findall(r"inline constexpr uint32_t (\w+) = (\d+);", block)}


def lib_elites() -> tuple[int, ...]:
    found = re.search(r"LibElites = \{([^}]*)\};", lib_text())
    return tuple(int(v) for v in found.group(1).split(","))


def lib_float(name: str) -> float:
    return float(re.search(rf"inline constexpr float {name} = ([\d.-]+)f;", lib_text()).group(1))


def source_value(text: str, name: str) -> int:
    found = set(re.findall(rf"\b{name}\s*=\s*(\d+)\b", text))
    if len(found) != 1:
        raise AssertionError(f"{name}: {len(found)} values in its source")
    return int(found.pop())


def hit_bosses() -> dict[str, set[int]]:
    """DojoTjsRun.cpp's HitBoss as boss -> spells: each `case Id::X:` run up to its `return Boss::Y;`."""
    text = LIB_CPP.read_text(encoding="utf-8")
    body = re.search(r"std::optional<Boss> HitBoss\(uint32_t spell\)\s*\{(.*?)\n\}", text, re.S)
    if not body:
        return {}
    ids = lib_ids()
    out: dict[str, set[int]] = {}
    for cases, boss in re.findall(r"((?:\s*case Id::\w+:)+)\s*return Boss::(\w+);", body.group(1)):
        out.setdefault(boss.lower(), set()).update(ids[name] for name in re.findall(r"Id::(\w+)", cases))
    return out


def enum_values(text: str, name: str) -> dict[str, int]:
    """An enum class's names and numbers, an implicit one following the one before."""
    found = re.search(rf"enum class {name}\b[^{{]*\{{([^}}]*)\}}", text)
    values, next_value = {}, 0
    for item in (found.group(1) if found else "").split(","):
        item = re.sub(r"//.*", "", item).strip()
        if not item:
            continue
        key, _, value = (part.strip() for part in item.partition("="))
        next_value = int(value) if value else next_value
        values[key] = next_value
        next_value += 1
    return values

class TjsIdsTest(unittest.TestCase):
    def test_every_id_is_its_source_s(self):
        ids = lib_ids()
        self.assertEqual(set(ids), set(SOURCES) | set(JUDGED) | set(STIMULUS_NAMED),
                         "every Id constant has a source, and every source an Id constant")
        for name, (where, there) in SOURCES.items():
            with self.subTest(id=name):
                self.assertEqual(ids[name], source_value((SCRIPTS / where).read_text(encoding="utf-8"), there))
        for name, value in JUDGED.items():
            with self.subTest(id=name):
                self.assertEqual(ids[name], value)
        stimulus = STIMULUS.read_text(encoding="utf-8")
        for name, there in STIMULUS_NAMED.items():
            with self.subTest(id=name):
                self.assertEqual(ids[name], source_value(stimulus, there))

    def test_the_library_elites_are_the_scripts_ten(self):
        header = (SCRIPTS / HEADER).read_text(encoding="utf-8")
        self.assertEqual(lib_elites(), tuple(source_value(header, name) for name in LIB_ELITES))
        self.assertLessEqual(set(lib_elites()), tjs.TJS_ENTRIES)

    def test_the_floor_bands_are_mod_leeroys(self):
        """C6 classes the floor under a hit by the script's own Corrupted Waters bands (Q3 as amended)."""
        policy = POLICY.read_text(encoding="utf-8")
        for name in BANDS:
            with self.subTest(band=name):
                self.assertEqual(lib_float(name), float(re.search(rf"constexpr float {name} = ([\d.]+)f;",
                                                                  policy).group(1)))

    def test_the_variants_are_numbered_as_mod_leeroys(self):
        """r1 M2: the observer casts DATA_LOREWALKER_VARIANT to Dojo::Tjs::Variant and writes a force's number into
        DATA_LOREWALKER_FORCED_VARIANT: both are mod-leeroy's ForcedVariant numbering, which ToldVariant writes."""
        dojo = enum_values(TJS_LIB.read_text(encoding="utf-8"), "Variant")
        self.assertEqual(dojo, {"None": 0, "Suns": 1, "Trial": 2})
        self.assertEqual(enum_values(POLICY_H.read_text(encoding="utf-8"), "ForcedVariant"), dojo)
        told = (r"std::uint32_t ToldVariant\(Variant variant\)\n\{\n\s*return static_cast<std::uint32_t>\("
                r"variant == Variant::Suns \? ForcedVariant::Suns : ForcedVariant::Trial\);")
        self.assertTrue(re.search(told, POLICY.read_text(encoding="utf-8")), "ToldVariant writes ForcedVariant's")

    def test_the_room_centre_is_wise_maris(self):
        found = re.search(r"Position const RoomCenter = \{ ([^}]*) \};",
                          (SCRIPTS / "WiseMari.cpp").read_text(encoding="utf-8"))
        script = tuple(float(v.strip().rstrip("f")) for v in found.group(1).split(","))
        self.assertEqual(tuple(lib_float(f"RoomCenter{axis}") for axis in "XYZO"), script)

    def test_each_hit_spell_belongs_to_its_boss(self):
        """HitBoss covers the judge's HIT_SPELLS exactly, each with the boss whose pull it is timed from (Q16)."""
        got = hit_bosses()
        self.assertEqual({boss: set(spells) for boss, spells in HIT_BOSSES.items()}, got)
        self.assertEqual({spell: boss.lower() for boss, spells in got.items() for spell in spells}, tjs.HIT_SPELLS)

    def test_the_bosses_are_in_the_instance_s_order(self):
        found = re.search(r"enum class Boss : uint8_t\s*\{([^}]*)\}", TJS_LIB.read_text(encoding="utf-8"))
        bosses = [name.strip() for name in found.group(1).split(",") if name.strip()]
        header = (SCRIPTS / HEADER).read_text(encoding="utf-8")
        data = ("DATA_WISE_MARI", "DATA_LOREWALKER", "DATA_LIU", "DATA_SHA_OF_DOUBT")
        self.assertEqual(bosses, ["Mari", "Lorewalker", "Liu", "Sha"])
        self.assertEqual([source_value(header, name) for name in data], [0, 1, 2, 3])


if __name__ == "__main__":
    unittest.main()
