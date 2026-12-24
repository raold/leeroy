"""The Throne of the Tides observer's ids (Dojo::Tott::Id in modules/mod-dojo/src/Lib/DojoTott.h) against their
sources: mod-leeroy's Throne of the Tides scripts and policy, playerbots' ToT strategy (patch 0094) and the judge. The
ids live in the Lib, which the native tests build without the core, and mod-leeroy's ThroneOfTheTides.h pulls in the
core's headers (CreatureAIImpl.h), so the Lib keeps its own copy, and this keeps the copy honest."""

import re
import unittest
from pathlib import Path

from leeroy_dojo.realm import tott

REPO = Path(__file__).resolve().parents[2]
LIB = REPO / "modules" / "mod-dojo" / "src" / "Lib" / "DojoTott.h"
SCRIPTS = REPO / "modules" / "mod-leeroy" / "src" / "Dungeons" / "ThroneOfTheTides"
POLICY = REPO / "modules" / "mod-leeroy" / "src" / "Lib" / "LeeroyTottPolicy.h"
STRATEGY = REPO / "patches" / "mod-playerbots"
INSTANCE = SCRIPTS / "Instance.cpp"
OBSERVER = REPO / "modules" / "mod-dojo" / "src" / "Runtime" / "DojoTottObserver.cpp"
STIM_LIB = REPO / "modules" / "mod-dojo" / "src" / "Lib" / "DojoTottStim.h"

# Each Id constant: the file it comes from and the name it has there.
SOURCES = {
    "Map": ("ThroneOfTheTides.h", "MapId"),
    "ProgressData": ("ThroneOfTheTides.h", "DATA_CURRENT_EVENT_PROGRESS"),
    "DoorOneData": ("ThroneOfTheTides.h", "DATA_ABYSSAL_MAW_DOOR_1"),
    "DoorFourData": ("ThroneOfTheTides.h", "DATA_ABYSSAL_MAW_DOOR_4"),
    "NeptulonData": ("ThroneOfTheTides.h", "DATA_NEPTULON"),
    "ErunakData": ("ThroneOfTheTides.h", "DATA_ERUNAK_STONESPEAKER"),
    "OzumatData": ("ThroneOfTheTides.h", "DATA_OZUMAT"),
    "FirstInvaders": ("LeeroyTottPolicy.h", "FirstInvaders"),
    "DefenseSystemUsed": ("LeeroyTottPolicy.h", "DefenseSystem"),
    "UlthokArrived": ("LeeroyTottPolicy.h", "UlthokArrived"),
    "Nazjar": ("ThroneOfTheTides.h", "BOSS_LADY_NAZJAR"),
    "Ulthok": ("ThroneOfTheTides.h", "BOSS_COMMANDER_ULTHOK"),
    "Ghursha": ("ThroneOfTheTides.h", "BOSS_MINDBENDER_GHURSHA"),
    "Ozumat": ("ThroneOfTheTides.h", "BOSS_OZUMAT"),
    "Erunak": ("ThroneOfTheTides.h", "NPC_ERUNAK_STONESPEAKER"),
    "Neptulon": ("ThroneOfTheTides.h", "NPC_NEPTULON"),
    "Sapper": ("ThroneOfTheTides.h", "NPC_FACELESS_SAPPER"),
    "Sentry": ("ThroneOfTheTides.h", "NPC_TAINTED_SENTRY"),
    "Corruption": ("ThroneOfTheTides.h", "NPC_UNSTABLE_CORRUPTION"),
    "Door1": ("ThroneOfTheTides.h", "GO_DOODAD_ABYSSAL_MAW_DOOR_1"),
    "Door4": ("ThroneOfTheTides.h", "GO_DOODAD_ABYSSAL_MAW_DOOR_4"),
    "WaterspoutShield": ("Nazjar.cpp", "SPELL_WATERSPOUT_SHIELD"),
    "GeyserEruption": ("Nazjar.cpp", "SPELL_GEYSER_ERUPTION"),
    "ShockBlast": ("Nazjar.cpp", "SPELL_SHOCK_BLAST"),
    "FissureDamage": ("0094", "SPELL_ULTHOK_DARK_FISSURE"),
    "ErunakHeld": ("ErunakGhursha.cpp", "SPELL_ERUNAK_HELD"),
    "Enslave": ("ErunakGhursha.cpp", "SPELL_ENSLAVE"),
    "AbsorbMagic": ("ErunakGhursha.cpp", "SPELL_ABSORB_MAGIC"),
    "AbsorbMagicHeal": ("ErunakGhursha.cpp", "SPELL_ABSORB_MAGIC_HEAL"),
    "UnrelentingAgony": ("ErunakGhursha.cpp", "SPELL_UNRELENTING_AGONY"),
    "TidalSurge": ("Ozumat.cpp", "SPELL_TIDAL_SURGE_2"),
}
BOSS_DATA = ("DATA_LADY_NAZJAR", "DATA_COMMANDER_ULTHOK", "DATA_MINDBENDER_GHURSHA", "DATA_OZUMAT")
# What the observer reads through the instance script by data (GetCreature, GetGameObject): the table Instance.cpp
# registers it in and the Id of its entry. An entry not registered under its data reads as absent: C4 at 0%, door
# shut.
READ_BY_DATA = {"NeptulonData": ("creatureData", "Neptulon"), "ErunakData": ("creatureData", "Erunak"),
                "OzumatData": ("creatureData", "Ozumat"), "DoorOneData": ("gameobjectData", "Door1"),
                "DoorFourData": ("gameobjectData", "Door4")}


def lib_ids() -> dict[str, int]:
    text = LIB.read_text(encoding="utf-8")
    block = text[text.index("namespace Id\n"):text.index("}  // namespace Id")]
    return {name: int(value) for name, value in re.findall(r"inline constexpr uint32_t (\w+) = (\d+);", block)}


def lib_flat_spells() -> tuple[int, ...]:
    ids = lib_ids()
    found = re.search(r"FlatSpells = \{([^}]*)\};", LIB.read_text(encoding="utf-8"))
    spells = (v.strip() for v in found.group(1).split(","))
    return tuple(int(v) if v.isdigit() else ids[v.removeprefix("Id::")] for v in spells)


def lib_bosses() -> tuple[str, ...]:
    found = re.search(r"enum class Boss : uint8_t\s*\{([^}]*)\}", LIB.read_text(encoding="utf-8"))
    return tuple(name.strip().lower() for name in found.group(1).split(",") if name.strip())


def registered(table: str) -> set[tuple[str, str]]:
    """Instance.cpp's ObjectData table as (entry, data) name pairs."""
    found = re.search(rf"ObjectData const {table}\[\] =\s*\{{(.*?)\n\}};", INSTANCE.read_text(encoding="utf-8"), re.S)
    return set(re.findall(r"\{\s*(\w+),\s*(\w+)\s*\}", found.group(1)))


def source_text(where: str) -> str:
    if where == "0094":
        return next(STRATEGY.glob("0094-*.patch")).read_text(encoding="utf-8")
    if where == "LeeroyTottPolicy.h":
        return POLICY.read_text(encoding="utf-8")
    return (SCRIPTS / where).read_text(encoding="utf-8")


def enumerators(text: str) -> dict[str, int]:
    """Every enumerator in the text, written or implicit: one after the last, or an earlier enumerator's value."""
    values: dict[str, int] = {}
    for body in re.findall(r"\benum\s+(?:class\s+)?\w+\s*(?::\s*[\w:]+)?\s*\{([^}]*)\}", text):
        following = 0
        for entry in re.sub(r"//[^\n]*", "", body).split(","):
            name, _, value = (part.strip() for part in entry.partition("="))
            if not name:
                continue
            if value:
                following = int(value) if value.isdigit() else values[value]
            values[name] = following
            following += 1
    return values


def source_value(text: str, name: str) -> int:
    found = set(re.findall(rf"\b{name}\s*=\s*(\d+)\b", text))
    if len(found) > 1:
        raise AssertionError(f"{name}: {len(found)} values in its source")
    if found:
        return int(found.pop())
    return enumerators(text)[name]


class TottIdsTest(unittest.TestCase):
    def test_every_id_is_its_source_s(self):
        ids = lib_ids()
        self.assertEqual(set(ids), set(SOURCES), "every Id constant has a source, and every source an Id constant")
        for name, (where, there) in SOURCES.items():
            with self.subTest(id=name):
                self.assertEqual(ids[name], source_value(source_text(where), there))

    def test_an_implicit_enumerator_follows_the_one_it_is_set_to(self):
        text = ("enum A : uint32\n{\n    X = 0,\n    Y = 1,\n    COUNT\n};\n"
                "enum B : uint32\n{\n    P = COUNT, // p\n    Q\n};")
        self.assertEqual(enumerators(text), {"X": 0, "Y": 1, "COUNT": 2, "P": 2, "Q": 3})

    def test_the_script_s_agony_kick_line_is_the_one_the_judge_reads(self):
        """#688 review r2 m4: G7 checks the observer's agony_interrupts against these lines, so the script's format must
        be what the judge parses: the tag, then exactly AGONY's fields."""
        text = (SCRIPTS / "ErunakGhursha.cpp").read_text(encoding="utf-8")
        formats = re.findall(r'LOG_\w+\(\s*"module\.leeroy",\s*"(tott_agony_interrupted\b[^"]*)"', text)
        self.assertEqual(len(formats), 1, "one tott_agony_interrupted line in Ghur'sha's script")
        self.assertRegex(formats[0], r"^tott_agony_interrupted( \w+=\{\})+$")
        self.assertEqual(re.findall(r"(\w+)=\{\}", formats[0]), list(tott.AGONY))
        line = formats[0].replace("{}", "1766")
        self.assertEqual(tott._rows([line], "tott_agony_interrupted", tott.AGONY), [{"spell": 1766}])

    def test_the_script_s_enslave_lines_are_the_ones_the_judge_reads(self):
        """G7 counts a break by these two lines, so every form mod-leeroy's own tests pin (TestTottPolicy.cpp) must read
        back here, and the reasons must be the judge's, all of them."""
        leeroy = REPO / "modules" / "mod-leeroy"
        pinned = re.findall(r'"(tott_enslave(?:_end)? player=[^"]*)"',
                            (leeroy / "tests" / "TestTottPolicy.cpp").read_text(encoding="utf-8"))
        starts = [line for line in pinned if line.startswith("tott_enslave ")]
        ends = [line for line in pinned if line.startswith("tott_enslave_end ")]
        self.assertTrue(starts and ends)
        for line in starts:
            with self.subTest(line=line):
                row, = tott._rows([line], "tott_enslave", tott.ENSLAVE)
                self.assertEqual(f"tott_enslave player={row['player']} hp={row['hp']:.2f}", line)
        for line in ends:
            with self.subTest(line=line):
                row = tott.enslave_end(line)
                health = "-" if row["hp"] is None else f"{row['hp']:.2f}"
                self.assertEqual(f"tott_enslave_end player={row['player']} ms={row['ms']} hp={health} why={row['why']}",
                                 line)
        policy = (leeroy / "src" / "Lib" / "LeeroyTottPolicy.cpp").read_text(encoding="utf-8")
        names = re.findall(r'case EnslaveEnd::\w+: return "(\w+)";', policy)
        self.assertEqual(sorted(set(names) - {"none"}), sorted(tott.ENSLAVE_WHY))

    def test_the_elevator_s_top_floor_is_r13_s(self):
        """S6 counts a member up by R13's own floor gap, so a member the strategy still sends up is not counted as
        arrived, and one it would leave is not counted as below."""
        ours = re.findall(r"inline constexpr float FloorGapYards = ([\d.]+)f;", STIM_LIB.read_text(encoding="utf-8"))
        r13 = re.findall(r"^\+constexpr float FLOOR_GAP = ([\d.]+)f;", source_text("0094"), re.M)
        self.assertEqual(len(ours), 1, "one FloorGapYards in DojoTottStim.h")
        self.assertEqual(len(r13), 1, "one FLOOR_GAP in patch 0094")
        self.assertEqual(float(ours[0]), float(r13[0]))

    def test_the_flat_spells_are_the_judge_s(self):
        self.assertEqual(lib_flat_spells(), tott.FLAT_SPELLS)

    def test_the_xp_level_is_the_judge_s(self):
        found = re.findall(r"inline constexpr uint32_t XpStimLevel = (\d+);", LIB.read_text(encoding="utf-8"))
        self.assertEqual([int(v) for v in found], [tott.XP_LEVEL])

    def test_the_boss_order_is_the_judge_s_and_the_instance_s_encounter_numbers(self):
        self.assertEqual(lib_bosses(), tott.BOSSES)
        header = source_text("ThroneOfTheTides.h")
        self.assertEqual([source_value(header, data) for data in BOSS_DATA], list(range(len(BOSS_DATA))))

    def test_what_the_observer_reads_by_data_is_registered_under_it(self):
        text = OBSERVER.read_text(encoding="utf-8")
        read = {(m.group(1), m.group(2)) for m in re.finditer(r"Get(Creature|GameObject)\(Id::(\w+)\)", text)}
        tables = {"Creature": "creatureData", "GameObject": "gameobjectData"}
        self.assertEqual({(tables[kind], data) for kind, data in read},
                         {(table, data) for data, (table, _) in READ_BY_DATA.items()})
        for data, (table, entry) in READ_BY_DATA.items():
            with self.subTest(data=data):
                self.assertIn((SOURCES[entry][1], SOURCES[data][1]), registered(table))

    def test_each_boss_is_registered_under_its_encounter_number(self):
        """The end line's boss health is read by it."""
        for boss, data in zip(("Nazjar", "Ulthok", "Ghursha", "Ozumat"), BOSS_DATA):
            with self.subTest(boss=boss):
                self.assertIn((SOURCES[boss][1], data), registered("creatureData"))

    def test_the_instance_s_encounter_names_are_the_judge_s(self):
        found = re.search(r"BossNames = \{([^}]*)\};", INSTANCE.read_text(encoding="utf-8"))
        self.assertEqual(tuple(re.findall(r'"(\w+)"', found.group(1))), tott.BOSSES)


if __name__ == "__main__":
    unittest.main()
