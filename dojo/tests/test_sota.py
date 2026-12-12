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


class FactoryTest(unittest.TestCase):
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
