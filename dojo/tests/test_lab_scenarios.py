"""dojo/lab: the scenarios dungeon-clear's lab plays for a reading. They live here and never in the module's checkout: a
file added there makes it dirty, and no run starts on a dirty checkout. A world gets them by DC_LAB_DIR."""

import json
import re
import unittest
from pathlib import Path

from leeroy_dojo.realm import sets

REPO = Path(__file__).resolve().parents[2]
LAB = REPO / "dojo" / "lab"
CORLA, CORLA_SPAWN = 39679, 5400009


class CorlaWithAPersonTest(unittest.TestCase):
    def setUp(self):
        self.scenario = json.loads((LAB / "scenarios" / "brc" / "corla-human.json").read_text(encoding="utf-8"))
        self.packs = self.scenario["actors"]["native"]["packs"]

    def test_the_party_is_set_a_s(self):
        spec = next(spec for spec in sets.BRC.specs if spec.name == "A")
        party = self.scenario["party"]
        self.assertEqual((party["level"], party["ilvl"]), (spec.level, spec.ilvl))
        self.assertNotIn("comp", party)  # so the seed draws it, as it does a plan's
        self.assertFalse(self.scenario["geometry"]["heroic"])

    def test_it_starts_where_the_rounds_do(self):
        """dungeon-clear's own `brc-corla` row: mod-dojo knows the later start by it, marking earlier bosses done."""
        series = (REPO / "patches" / "mod-dungeon-clear").glob("*.patch")
        patches = "".join(patch.read_text(encoding="utf-8") for patch in series)
        spot = r"\n\+ *" + ", ".join([r"([-\d.]+)f"] * 4) + r", (\d+),"
        rows = set(re.findall(r'\{ "brc-corla",[^\n]*' + spot, patches))
        self.assertEqual(len(rows), 1, rows)
        [(x, y, z, o, level)] = rows
        geometry = self.scenario["geometry"]
        self.assertEqual((geometry["map"], geometry["dungeon"], geometry["objective"]), (645, "brc-corla", CORLA))
        self.assertEqual(self.scenario["party"]["start"], [float(v) for v in (x, y, z, o)])
        self.assertEqual(self.scenario["party"]["level"], int(level))

    def test_one_damage_dealer_is_the_person(self):
        """Slot 0 is the tank, which leads dungeon-clear's run, and 1 the healer (DcTestComp's order)."""
        human = self.scenario["party"]["human"]
        self.assertIn(human["slot"], (2, 3, 4))
        self.assertNotIn("leads", human)  # the default: the person leads the group and is the bots' master
        script = json.loads((LAB / (human["script"] + ".json")).read_text(encoding="utf-8"))
        self.assertEqual([step["do"] for step in script["steps"]], [{"follow": "tank", "dist": 5}])

    def test_only_corla_s_death_ends_it(self):
        self.assertEqual(self.scenario["goal"]["kill"], "pack:corla")
        self.assertEqual(self.packs["corla"], [CORLA_SPAWN])

    def test_nothing_of_the_dungeon_is_hidden_from_the_party(self):
        """The lab hides whatever enters the map and is not listed, summons without a listed summoner included; 0 is
        what a summon's spawn id reads as."""
        rest = self.packs["rest"]
        self.assertEqual(rest[0], 0)
        self.assertEqual(len(rest), len(set(rest)))
        pools = set(range(5400039, 5400075))  # Rom'ogg's rooms, behind the start: listing one would spawn its twin too
        self.assertEqual(set(rest[1:]) | {CORLA_SPAWN}, set(range(5400000, 5400211)) - pools)


if __name__ == "__main__":
    unittest.main()
