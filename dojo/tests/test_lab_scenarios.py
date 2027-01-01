"""dojo/lab: the scenarios dungeon-clear's lab plays for a reading. They live here and never in the module's checkout: a
file added there makes it dirty, and no run starts on a dirty checkout. A world gets them by DC_LAB_DIR."""

import json
import math
import re
import unittest
from pathlib import Path

from leeroy_dojo.realm import sets

REPO = Path(__file__).resolve().parents[2]
LAB = REPO / "dojo" / "lab"
BOSSES = range(5400008, 5400013)  # the spawns of Rom'ogg, Corla, Karsh, Beauty and Obsidius
CORLA, OBSIDIUS = BOSSES[1], BOSSES[4]
HIDES_WITHIN = 41  # the region's radius, 1, and the lab's own 40


def scenario(name):
    return json.loads((LAB / "scenarios" / "brc" / f"{name}.json").read_text(encoding="utf-8"))


def packs(name):
    return scenario(name)["actors"]["native"]["packs"]


class BlackrockWithAPersonTest(unittest.TestCase):
    ROWS = {"corla-human": "brc-corla", "full-human": "brc"}

    def test_the_folder_holds_these_alone(self):
        self.assertEqual({p.relative_to(LAB).as_posix() for p in LAB.rglob("*") if p.is_file()},
                         {*(f"scenarios/brc/{name}.json" for name in self.ROWS), "humans/follows-the-tank.json"})

    def test_the_party_is_set_a_s(self):
        spec = next(spec for spec in sets.BRC.specs if spec.name == "A")
        for name in self.ROWS:
            with self.subTest(scenario=name):
                party = scenario(name)["party"]
                self.assertEqual((party["level"], party["ilvl"]), (spec.level, spec.ilvl))
                self.assertNotIn("comp", party)  # so the seed draws it, as it does a plan's
                self.assertFalse(scenario(name)["geometry"]["heroic"])

    def test_it_starts_where_the_rounds_and_the_sets_do(self):
        """dungeon-clear's own rows: mod-dojo knows the later start by its row's spot, marking earlier bosses done."""
        series = (REPO / "patches" / "mod-dungeon-clear").glob("*.patch")
        patches = "".join(patch.read_text(encoding="utf-8") for patch in series)
        for name, token in self.ROWS.items():
            with self.subTest(scenario=name):
                spot = r"\s+(?:645,\s+)?" + r",\s+".join([r"([-\d.]+)f"] * 4) + r",\s+(\d+),"
                rows = set(re.findall(rf'\{{ "{token}",\s+"[^"]*",(?:\s+645,)?(?:\n\+)?' + spot, patches))
                self.assertEqual(len(rows), 1, rows)
                [(x, y, z, o, level)] = rows
                geometry, party = scenario(name)["geometry"], scenario(name)["party"]
                self.assertEqual((geometry["map"], geometry["dungeon"]), (645, token))
                self.assertEqual(party["start"], [float(v) for v in (x, y, z, o)])
                self.assertEqual(party["level"], int(level))

    def test_one_damage_dealer_is_the_person(self):
        """Slot 0 is the tank, which leads dungeon-clear's run, and 1 the healer (DcTestComp's order)."""
        for name in self.ROWS:
            with self.subTest(scenario=name):
                human = scenario(name)["party"]["human"]
                self.assertIn(human["slot"], (2, 3, 4))
                self.assertNotIn("leads", human)  # the default: the person leads the group and is the bots' master
                script = json.loads((LAB / (human["script"] + ".json")).read_text(encoding="utf-8"))
                self.assertEqual([step["do"] for step in script["steps"]], [{"follow": "tank", "dist": 5}])

    def test_the_last_boss_s_death_ends_it(self):
        for name, entry, spawn in (("corla-human", 39679, CORLA), ("full-human", 0, OBSIDIUS)):
            with self.subTest(scenario=name):
                # with no objective dungeon-clear goes from boss to boss as in a set's run
                self.assertEqual(scenario(name)["geometry"]["objective"], entry)
                pack = scenario(name)["goal"]["kill"].removeprefix("pack:")
                self.assertEqual(packs(name)[pack], [spawn])

    def test_the_lab_hides_nobody(self):
        """The lab hides what stands near the region's centre, what joins after its staging without being listed, and at
        the staging each summon whose summoner isn't. A spawn id of 0 is a summon's."""
        for name in self.ROWS:
            with self.subTest(scenario=name):
                geometry, listed = scenario(name)["geometry"], {n for ids in packs(name).values() for n in ids}
                self.assertEqual((geometry["hide"], geometry["region"]["radius"]), ("region", 1.0))
                start = scenario(name)["party"]["start"]
                self.assertGreater(math.dist(geometry["region"]["center"][:2], start[:2]), HIDES_WITHIN)
                self.assertIn(0, listed)
        self.assertIn(CORLA, {n for ids in packs("corla-human").values() for n in ids})  # her zealots
        full = {n for ids in packs("full-human").values() for n in ids}
        self.assertLessEqual({*BOSSES, 5400013, 5400016}, full)  # and the callers of the fire cyclones

    def test_it_lists_no_more_than_it_needs(self):
        """While the party settles the lab resets every listed spawn that isn't at home, its auras gone, and it records
        each four times a second: never the patrols, nor the whole dungeon."""
        self.assertLessEqual(sum(map(len, packs("full-human").values())), 10)


if __name__ == "__main__":
    unittest.main()
