"""The fall watch and `dojo killat` (dungeon-clear 0028's and playerbots 0106's gate): the world side only reads and
does what it was told, and the watch's lines in a run leave every judge's verdicts as they were."""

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
UNDER = FELL.replace("dojo_fell", "dojo_under") + " ground_z=na"
LOWER = (FELL.replace("dojo_fell", "dojo_lower").replace("dead=1", "dead=0")
         + " leader_x=170.00 leader_y=930.50 leader_z=191.20 path=4")
WATCH = ("dojo_fell_watch instance=3 map=645 player=12 from_ms=1798148200000 to_ms=1798148677000 readings=470 "
         "gap_ms=1240 blind_ms=2100")


def with_fall(runs):
    """The same runs with the watch's lines in the middle of each one's lines."""
    out = copy.deepcopy(runs)
    for run in out:
        run.lines[len(run.lines) // 2:len(run.lines) // 2] = [UNDER, FELL, LOWER, WATCH]
    return out


class EveryJudgeKnowsTheLineTest(unittest.TestCase):
    def same(self, judged, *sets):
        before, after = judged(*sets), judged(*map(with_fall, sets))
        self.assertEqual([(g.name, g.verdict, g.detail) for g in after.values()],
                         [(g.name, g.verdict, g.detail) for g in before.values()])
        self.assertIn("pass", {g.verdict for g in before.values()})

    def test_blackrock_caverns(self):
        t = test_brc_judge
        self.same(t.gates, [t.run() for _ in range(10)], t.five())

    def test_throne_of_the_tides(self):
        t = test_tott_judge
        self.same(t.gates, [t.run() for _ in range(10)], t.five())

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
        carried = self.source[self.source.index("bool Carried("):self.source.index("std::optional<float> Ground(")]
        for word in ("IsFlying()", "IsInWater()", "GetTransport()", "GetVehicle()", "IsBeingTeleported()"):
            self.assertIn(word, carried)
        self.assertIn("sample.carried = Carried(player);", self.falls)

    def test_the_way_up_is_asked_for_only_when_the_height_says_so(self):
        """One path search per stay below the leader, never one per second (DojoFell.h, LowerWatch)."""
        self.assertEqual(self.source.count("CalculatePath("), 1)
        self.assertEqual(self.source.count("NoWayUp("), 2)  # the function and its one call
        self.assertRegex(self.falls, r"if \(std::optional<Lower> const low = member\.lower\.See\(sample\)\)\s*"
                                     r"if \(uint32 const path = NoWayUp\(player, low->leader\)\)\s*"
                                     r'LOG_INFO\("module\.dojo", "\{\}",\s*FormatLower\(')

    def test_a_leader_above_has_to_stand_on_a_floor_himself(self):
        leader = self.source[self.source.index("std::optional<Spot> LeaderOf("):self.source.index("uint32 NoWayUp(")]
        self.assertRegex(leader, r"leader == player \|\| leader->FindMap\(\) != map \|\| !leader->IsAlive\(\) \|\| "
                                 r"Carried\(leader\)\)\s*return std::nullopt;")
        self.assertRegex(leader, r"> LowerYd && !OnFloor\(at, Nearest\(map, leader\)\)\)\s*return std::nullopt;")
        self.assertIn("sample.leader = LeaderOf(map, player);", self.falls)

    def test_whoever_left_gets_a_coverage_line(self):
        """Without it a watch that never ran reads as no falls (#795 review, I-2)."""
        self.assertRegex(self.falls, r"for \(auto const& \[key, old\] : watches\)\s*if \(!seen\.contains\(key\)\)\s*"
                                     r'LOG_INFO\("module\.dojo", "\{\}", FormatWatch\(')
        self.assertLess(self.falls.index("FormatWatch("), self.falls.index("watches = std::move(seen);"))
        self.assertIn("falls.Update(diff);", self.kill)

    def test_the_axes_are_turned_by_the_tested_part(self):
        self.assertIn("DetourPoint const at = ToDetour(SpotOf(player));", self.source)
        self.assertIn("return FromDetour(found);", self.source)

    def test_slime_and_magma_are_no_floor_and_water_is_one(self):
        """#795, N-1: a slime sheet lies 25 yd under Rom'ogg's room, and a member that sank past it stood on a floor
        again. Water stays: at the Throne of the Tides' entrance the navmesh has nothing else."""
        nearest = self.source[self.source.index("std::optional<Spot> Nearest("):self.source.index("struct Member")]
        self.assertEqual(self.source.count("setIncludeFlags("), 1)
        self.assertIn("filter.setIncludeFlags(NAV_GROUND | NAV_GROUND_STEEP | NAV_WATER);", nearest)
        self.assertLess(nearest.index("setIncludeFlags("), nearest.index("findNearestPoly("))

    def test_the_ground_is_read_beside_the_second_mark_only(self):
        self.assertEqual(self.source.count("GetHeight("), 1)
        self.assertRegex(self.falls, r"if \(found\.under\)\s*LOG_INFO\(\"module\.dojo\", \"\{\}\",\s*FormatUnder\([^;]*"
                                     r"Ground\(map, player\)\)\);")

    def test_killat_kills_once_without_an_attacker_and_keeps_the_self_res(self):
        self.assertEqual(self.kill.count("Unit::Kill(nullptr, player, false);"), 1)  # false: no durability loss
        self.assertEqual(self.source.count("Unit::Kill("), 1)
        self.assertNotIn("SetUInt32Value(PLAYER_SELF_RES_SPELL", self.source)
        self.assertEqual(len(re.findall(r"\bNearTeleportTo\(", self.source)), 1)

    def test_killat_never_takes_a_person(self):
        self.assertIn("check.bot = ai && ai->GetMaster() != player;", self.kill)
        self.assertRegex(self.kill, r"if \(!refusal\.empty\(\)\)\s*\{\s*"
                                    r'h->PSendSysMessage\("dojo killat: \{\}", refusal\);\s*return true;\s*\}')
        self.assertLess(self.kill.index("if (!refusal.empty())"), self.kill.index("NearTeleportTo("))

    def test_killat_takes_only_a_party_s_member_in_the_named_instance(self):
        self.assertIn("check.named = player && player->GetInstanceId() == instance;", self.kill)
        self.assertIn("check.party = player && player->GetGroup();", self.kill)

    def test_every_harness_step_is_in_the_log_before_it_happens(self):
        """A judge must never take the harness's death for a bot's (#795 review, I-3)."""
        start = self.kill[self.kill.index("static bool Start("):]
        self.assertLess(start.index('Say("placing"'), start.index("NearTeleportTo("))
        self.assertLess(self.kill.index('Say("strike"'), self.kill.index("Unit::Kill("))
        self.assertIn('Say("failed"', self.kill)
        self.assertRegex(self.kill, r"void Say\([^)]*\)[^{]*\{\s*LOG_INFO\(\"module\.dojo\", \"\{\}\{\}\", "
                                    r"FormatKill\(instance, map, guid\.GetCounter\(\), ")


if __name__ == "__main__":
    unittest.main()
