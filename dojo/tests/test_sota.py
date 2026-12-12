"""modules/mod-dojo's Strand of the Ancients trial (DojoSota, plan Task 12), checked statically: where it is
registered, how it includes the planner, and what its battleground factory may never do. test_module.py's scans of
every Runtime file (the disabled variant, who logs bots in, the endpoint's own words) already cover DojoSota.cpp.
Nothing is built or run."""

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
RUNTIME = REPO / "modules" / "mod-dojo" / "src" / "Runtime"


def read(name: str) -> str:
    return (RUNTIME / name).read_text(encoding="utf-8")


def function_body(text: str, signature: str) -> str:
    """The braces-balanced body of the first definition that starts with signature."""
    start = text.index(signature)
    open_at = text.index("{", start)
    depth = 0
    for i in range(open_at, len(text)):
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        if depth == 0:
            return text[open_at:i + 1]
    raise AssertionError(f"unbalanced {signature}")


class RegistrationTest(unittest.TestCase):
    def test_the_raid_registers_it_in_its_training_branch(self):
        raid = read("DojoRaid.cpp")
        self.assertIn('#include "DojoSota.h"', raid)
        training = raid[raid.index("#if defined(DOJO_RAID_ACCEPTANCE) && DOJO_RAID_ACCEPTANCE"):]
        body = function_body(training, "void AddSC_dojo_raid()")
        self.assertIn("AddSC_dojo_vehicle();", body)
        self.assertIn("AddSC_dojo_sota();", body)
        self.assertIn("void AddSC_dojo_sota();", read("DojoSota.h"))

    def test_every_variant_defines_it_and_only_the_trial_registers_scripts(self):
        """The trial sits inside DOJO_TRAINING_BUILD and DOJO_OFFLINE_ACCEPTANCE; the other variants are stubs."""
        sota = read("DojoSota.cpp")
        self.assertLess(sota.index("#if DOJO_TRAINING_BUILD"),
                        sota.index("#if defined(DOJO_OFFLINE_ACCEPTANCE) && DOJO_OFFLINE_ACCEPTANCE"))
        definitions = re.findall(r"(?m)^void AddSC_dojo_sota\(\)\s*\{([^}]*)\}", sota)
        self.assertEqual(len(definitions), 3)
        self.assertEqual(sum(1 for body in definitions if body.strip()), 1)

    def test_the_planner_is_included_only_where_the_candidate_has_it(self):
        """Ruling F3: other dojo instances build mod-dojo against playerbots roots without the SotA patches."""
        sota = read("DojoSota.cpp")
        guarded, stack = [], []
        for line in sota.splitlines():
            s = line.strip()
            if s.startswith("#if"):
                stack.append(s)
                continue
            if s.startswith("#endif") and stack:
                stack.pop()
                continue
            if s.startswith("#else") and stack:
                stack[-1] = "#else"
                continue
            match = re.match(r'#\s*include\s*"(Sota\w*\.h)"', s)
            if match:
                guarded.append((match.group(1), stack[-1] if stack else ""))
        self.assertTrue(guarded)
        for name, condition in guarded:
            with self.subTest(include=name):
                self.assertEqual(condition, '#if __has_include("SotaPlan.h")')


class CommandsTest(unittest.TestCase):
    def test_commands_are_console_only(self):
        """test_module.py's console-only check reads DojoCommands.cpp only."""
        entries = re.findall(r'\{"(\w+)", (\w+), (\w+), Console::(\w+)\}', read("DojoSota.cpp"))
        self.assertEqual(sorted(name for name, *_ in entries), ["abort", "prepare", "start", "status"])
        for name, _, security, console in entries:
            self.assertEqual((security, console), ("SEC_CONSOLE", "Yes"), name)


class EndTest(unittest.TestCase):
    def test_end_is_counted_after_the_grace_just_before_the_forced_leave(self):
        """Drivers and crews are seated at the instant of the end by design; `end` counts who is still seated or aboard
        once the bots have had EndGraceMs to leave, and the dojo's own leave comes only after it."""
        sota = read("DojoSota.cpp")
        self.assertIn("constexpr uint32 EndGraceMs = 10000;", sota)
        running = function_body(sota, "void Running()")
        wait = running[running.index("if (bg->GetStatus() == STATUS_WAIT_LEAVE)"):]
        grace = wait.index("if (onMap > 0 && elapsed - endSeenAt < EndGraceMs) return;")
        self.assertLess(wait.index("int32 const onMap = Seated(bg, inVehicle, aboard);"), grace)
        self.assertLess(grace, wait.index("SampleEnd(bg);"))
        self.assertLess(wait.index("SampleEnd(bg);"), wait.index('BeginCleanup("ended");'))
        self.assertIn("Seated(bg, endInVehicle, endAboard)", function_body(sota, "void SampleEnd("))
        self.assertEqual(sota.count("Seated(bg, endInVehicle, endAboard)"), 1)
        self.assertNotIn("endInVehicle", function_body(sota, "void Ended("))

    @staticmethod
    def gone() -> str:
        """Running()'s branch for a battleground that no longer exists."""
        running = function_body(read("DojoSota.cpp"), "void Running()")
        return running[running.index("if (!bg)"):running.index('if (mode == "negative") Strip(bg);')]

    def test_a_battleground_deleted_during_the_grace_is_a_clean_end(self):
        """Review r1 N1: the bots leave by themselves at WAIT_LEAVE and the core deletes the empty battleground inside
        the grace. After the end that is everyone having left: `end` is 0/0/0 and the cleanup is an ordinary end."""
        gone = self.gone()
        ended = gone.index("if (ended || endSeen)")
        self.assertLess(ended, gone.index("endInVehicle = endAboard = endOnMap = 0;"))
        self.assertLess(gone.index("endInVehicle = endAboard = endOnMap = 0;"), gone.index('BeginCleanup("ended");'))
        self.assertLess(gone.index('BeginCleanup("ended");'), gone.index('else Fail("battleground_lost");'))

    def test_a_battleground_lost_before_the_end_is_a_failure(self):
        gone = self.gone()
        self.assertRegex(gone, r'if \(ended \|\| endSeen\)\s*\{[^}]*\}\s*else Fail\("battleground_lost"\);\s*return;')
        running = function_body(read("DojoSota.cpp"), "void Running()")
        self.assertEqual(running.count('Fail("battleground_lost")'), 1)


class ProbeTest(unittest.TestCase):
    def test_reached_needs_one_exact_normal_path_that_ends_at_the_target(self):
        """The core answers an untiled or off-mesh end and the point limit with a straight two-point line ending at
        `to`: such a route is not reached, and nothing continues from a shortcut's end."""
        body = function_body(read("DojoSota.cpp"), "json RouteReceipt(")
        self.assertEqual(body.count("CalculatePath("), 1)
        self.assertNotIn("PATHFIND_SHORT", body)
        self.assertIn("bool const normal = type == uint32(PATHFIND_NORMAL);", body)
        self.assertIn("bool const close = points.size() >= 2 && std::hypot(end2d, endDz) <= ReachedRange;", body)
        self.assertIn("bool const reached = normal && close;", body)
        self.assertIn('{"reached", reached}', body)
        failure = function_body(read("DojoSota.cpp"), "std::string PathFailure(")
        for word in ('"nopath"', '"not_using_path"', '"short"', '"incomplete"', '"ends_off_target"'):
            self.assertIn(word, failure)


class FactoryTest(unittest.TestCase):
    def test_deserter_is_cleared_before_the_battleground_opens(self):
        """PM ruling (1): a live leave (cap, abort, probe) gives the fixtures Deserter."""
        sota = read("DojoSota.cpp")
        self.assertIn("constexpr uint32 DeserterSpell = 26013;", sota)
        starting = function_body(sota, "void Starting()")
        self.assertLess(starting.index("RemoveAurasDueToSpell(DeserterSpell)"), starting.index("OpenBattleground()"))

    def test_an_invite_that_never_entered_is_released(self):
        """The factory fills no queue slot, so only the no-argument overload sees its invite (as the worldport ack)."""
        cleaning = function_body(read("DojoSota.cpp"), "void Cleaning()")
        self.assertIn("p->IsInvitedForBattlegroundInstance() && p->GetBattlegroundId() == in->GetInstanceID()", cleaning)
        self.assertNotIn("IsInvitedForBattlegroundInstance(in", cleaning)

    def test_ab_runs_only_at_15_and_each_match_starts_clean(self):
        sota = read("DojoSota.cpp")
        start = function_body(sota, "std::string Start(")
        self.assertIn('if (where == "ab" && teamSize < 8) return "ab_needs_15";', start)
        clear = function_body(sota, "void ClearMatch()")
        for reset in ("rounds.clear()", "probe = json::array()", "fixtures = json::array()", "mode.clear()",
                      "bgName.clear()", "instance = 0"):
            self.assertIn(reset, clear)
        self.assertIn("ClearMatch();", function_body(sota, "std::string Prepare()"))
        self.assertIn("ClearMatch();", start)


    def test_the_stock_win_flow_stays_on_and_no_queue_can_join(self):
        sota = read("DojoSota.cpp")
        for forbidden in ("AddPlayerBot", "LogoutPlayerBot", "StartBattleground", "AddToBGFreeSlotQueue",
                          "SuppressesWinCheck", "SetRated(true)"):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, sota)
        self.assertIn("sBattlegroundMgr->CreateNewBattleground(type, bracket, 0, false)", sota)
        self.assertIn("sBattlegroundMgr->AddBattleground(bg);", sota)
        self.assertIn("Dojo::LoginRaidFixture(", sota)
        self.assertIn("Dojo::LogoutRaidFixture(", sota)


if __name__ == "__main__":
    unittest.main()
