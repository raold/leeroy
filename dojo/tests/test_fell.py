"""The dojo_fell line and `dojo killat` (dungeon-clear 0028's and playerbots 0106's gate): the world side only reads and
does what it was told, and a fall line in a run leaves every judge's verdicts as they were."""

import copy
import re
import unittest
from pathlib import Path

import test_brc_judge
import test_stonecore_judge
import test_tjs_judge
import test_tott_judge
import test_vortex_pinnacle_judge

MODULE = Path(__file__).resolve().parents[2] / "modules" / "mod-dojo"
FELL = ("dojo_fell instance=3 map=645 player=12 x=150.40 y=933.70 z=-489.10 from_x=167.40 from_y=934.50 from_z=191.00 "
        "off_ms=2000 dead=1 move=run_away_from_rom_ogg move_off=follow")


def with_fall(runs):
    """The same runs with a fall line in the middle of each one's lines."""
    out = copy.deepcopy(runs)
    for run in out:
        run.lines.insert(len(run.lines) // 2, FELL)
    return out


class EveryJudgeKnowsTheLineTest(unittest.TestCase):
    def same(self, judged, *sets):
        before, after = judged(*sets), judged(*map(with_fall, sets))
        self.assertEqual([(g.name, g.verdict, g.detail) for g in after.values()],
                         [(g.name, g.verdict, g.detail) for g in before.values()])
        self.assertIn("pass", {g.verdict for g in before.values()})

    def test_blackrock_caverns(self):
        t = test_brc_judge
        self.same(t.gates, [t.run() for _ in range(10)], [t.run(level=80) for _ in range(5)])

    def test_throne_of_the_tides(self):
        t = test_tott_judge
        self.same(t.gates, [t.run() for _ in range(10)], [t.run(level=80) for _ in range(5)])

    def test_temple_of_the_jade_serpent(self):
        t = test_tjs_judge
        self.same(t.judged, t.set_a(), t.set_b())

    def test_the_stonecore(self):
        t = test_stonecore_judge
        self.same(t.judged, t.set_a(), t.set_b(), t.clear_83())

    def test_the_vortex_pinnacle(self):
        t = test_vortex_pinnacle_judge
        self.same(t.judged, t.set_a(), t.set_b(), t.clear_83())


class WorldSideTest(unittest.TestCase):
    def setUp(self):
        source = (MODULE / "src" / "Runtime" / "DojoFellWatch.cpp").read_text(encoding="utf-8")
        self.source = re.sub(r"//[^\n]*", "", source)
        self.falls = self.source[self.source.index("struct Falls"):self.source.index("struct KillAt")]
        self.kill = self.source[self.source.index("struct KillAt"):]

    def test_it_is_registered(self):
        self.assertIn("AddSC_dojo_fell();", (MODULE / "src" / "Runtime" / "DojoRaid.cpp").read_text(encoding="utf-8"))
        self.assertEqual(self.source.count("void AddSC_dojo_fell()"), 3)  # one for each build

    def test_the_watch_changes_nothing_in_a_run(self):
        self.assertNotRegex(self.falls, r"\b(?:Set\w*|Teleport\w*|NearTeleportTo|Kill\w*|Resurrect\w*|Cast\w*|"
                                        r"Remove\w*|Stop\w*|Clear\w*|DoAction|TellMaster\w*|Relocate)\(")

    def test_the_watch_reads_five_man_dungeons_only(self):
        self.assertRegex(self.falls, r"if \(!map->IsNonRaidDungeon\(\) \|\| !map->HavePlayers\(\)\)\s*return;")

    def test_whoever_is_carried_is_named(self):
        for word in ("IsFlying()", "IsInWater()", "GetTransport()", "GetVehicle()", "IsBeingTeleported()"):
            self.assertIn(word, self.falls)

    def test_killat_kills_once_without_an_attacker_and_keeps_the_self_res(self):
        self.assertEqual(self.kill.count("Unit::Kill(nullptr, player);"), 1)
        self.assertEqual(self.source.count("Unit::Kill("), 1)
        self.assertNotIn("SetUInt32Value(PLAYER_SELF_RES_SPELL", self.source)
        self.assertEqual(len(re.findall(r"\bNearTeleportTo\(", self.source)), 1)

    def test_killat_never_takes_a_person(self):
        self.assertIn("check.bot = ai && ai->GetMaster() != player;", self.kill)
        self.assertLess(self.kill.index("if (!refusal.empty())"), self.kill.index("NearTeleportTo("))


if __name__ == "__main__":
    unittest.main()
