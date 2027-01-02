"""modules/mod-dojo's Strand of the Ancients trial (DojoSota, plan Task 12), checked statically: where it is
registered, how it includes the planner, and what its battleground factory may never do. test_module.py's scans of
every Runtime file (the disabled variant, who logs bots in, the endpoint's own words) already cover DojoSota.cpp.
Then realm/sota.py's verdicts (plan Task 13) on synthetic observations. Nothing is built or run."""

import argparse
import json
import os
import re
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from leeroy_dojo.realm import cli, conf, sota
from leeroy_dojo.realm.layout import LayoutError
from leeroy_dojo.realm.offline_fixture import FixtureCheckpoint, validate_training
from leeroy_dojo.realm.world import WorldError
from test_realm import running_worlds

REPO = Path(__file__).resolve().parents[2]
RUNTIME = REPO / "modules" / "mod-dojo" / "src" / "Runtime"
RULES = REPO / "scripts" / "dojo" / "training-rules.json"
SWITCH = "Playerbots.SotaTactics"


def read(name: str) -> str:
    return (RUNTIME / name).read_text(encoding="utf-8")


def flat(text: str) -> str:
    """The text with each run of whitespace as one space, so a pin survives a line wrap."""
    return re.sub(r"\s+", " ", text)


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

    def test_wall_checks_get_the_same_receipt_in_their_own_list(self):
        """The planner routes go to `probe` and Sota::WallChecks to `walls`, each walked on foot with the same
        receipt plus its set of separating gates; the observation carries both lists, cleared together."""
        text = read("DojoSota.cpp")
        step = function_body(text, "bool ProbeStep(Battleground* bg")
        self.assertIn("auto const checks = Sota::WallChecks();", step)
        self.assertIn("out.push_back(RouteReceipt(routes[next], routes[next].vehicle ? vehicle : walker));", step)
        self.assertRegex(step, r'json receipt = RouteReceipt\(\{check\.name, check\.from, check\.to, false, '
                               r'check\.destroyed\}, walker\);\s*json gates = json::array\(\);\s*'
                               r'for \(uint32 g = 0; g < Sota::GateCount; \+\+g\)\s*'
                               r'if \(check\.gates & Sota::Bit\(Sota::Gate\(g\)\)\) gates\.push_back\(g\);\s*'
                               r'receipt\["wall_gates"\] = gates;\s*walls\.push_back\(receipt\);')
        self.assertIn("return next >= routes.size() + checks.size();", step)
        self.assertIn('{"probe", probe}, {"walls", walls}', text)
        self.assertIn("probe = json::array(); walls = json::array();", text)
        self.assertIn("probeDone = ProbeStep(bg, map, guids, probeNext, probe, walls);", text)


class FactoryTest(unittest.TestCase):
    def test_deserter_is_cleared_before_the_battleground_opens(self):
        """PM ruling (1): a live leave (cap, abort, probe) gives the fixtures Deserter."""
        sota = read("DojoSota.cpp")
        self.assertIn("constexpr uint32 DeserterSpell = 26013;", sota)
        starting = function_body(sota, "void Starting()")
        self.assertLess(starting.index("RemoveAurasDueToSpell(DeserterSpell)"), starting.index("OpenBattleground()"))

    def test_an_invite_that_never_entered_is_released(self):
        """The factory fills no queue slot, so only the no-argument overload sees its invite (as the worldport ack)."""
        sota = read("DojoSota.cpp")
        release = function_body(sota, "static void ReleaseInvite(")
        self.assertIn("p->IsInvitedForBattlegroundInstance() && p->GetBattlegroundId() == in->GetInstanceID()", release)
        self.assertNotIn("IsInvitedForBattlegroundInstance(in", release)
        self.assertIn("if (!in->GetPlayers().count(p->GetGUID())) ReleaseInvite(p, in);",
                      function_body(sota, "void Cleaning()"))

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


class ReviewRoundOneNativeTest(unittest.TestCase):
    """PR #593 review B, round 1, read from DojoSota.cpp: the observer's own teleport receipt (M1) and the led case
    (M2), in which only the scripted master is ever moved and the led bot lets go of him before he logs out."""

    def test_the_teleport_receipt_is_the_core_hook_not_the_planner_counters(self):
        sota = read("DojoSota.cpp")
        self.assertIn('PlayerScript("DojoSotaTeleports", {PLAYERHOOK_ON_BEFORE_TELEPORT})', sota)
        self.assertIn("new Teleports();", function_body(sota, "void AddSC_dojo_sota()"))
        sota = flat(sota)
        hook = function_body(sota, "bool OnPlayerBeforeTeleport(")
        # #593 review r2: a living fixture's fallback from a boat (a docked deck too, N3) or the sea, warmup included
        # (Codex P2), counted for the round whose clock it fell in, the status read at the teleport (N7). The rules
        # themselves are DojoSotaRules.h's (TestSotaRules.cpp).
        for clause in ("FallbackTeleport(player->IsAlive(), Aboard(player), player->GetPositionX(), "
                       "x)", "bool const live = bg && bg->GetStatus() == STATUS_IN_PROGRESS;",
                       "TeleportCredit(live, trial.inRound, open && open->attackers != TEAM_NEUTRAL) == Credit::Open",
                       "player->GetBgTeamId() != r.attackers", "r.teleported[std::size_t(index)]",
                       "++r.teleportedAshore;",
                       "else trial.pendingSide[std::size_t(index)] = uint8(player->GetBgTeamId());"):
            with self.subTest(clause=clause):
                self.assertIn(clause, hook)
        for gone in ("!trial.inRound) return true;", "player->GetPositionX() <= AtSeaX", "x > AtSeaX"):
            with self.subTest(gone=gone):
                self.assertNotIn(gone, hook)
        self.assertNotIn("return false", hook, "the receipt never blocks a teleport")
        self.assertIn('{"teleported_ashore", teleportedAshore}', sota)
        self.assertIn("r.teleported.assign(guids.size(), false);", function_body(sota, "void BeginRound("))
        observe = function_body(sota, "void Observe(")
        fold = "r.teleportedAshore += FoldPending(pendingSide, r.teleported, uint8(r.attackers));"
        self.assertIn(fold, observe)
        self.assertLess(observe.index("if (r.attackers == TEAM_NEUTRAL) return;"), observe.index(fold))
        self.assertLess(observe.index("if (!inRound || !IsSota()) return;"), observe.index(fold))
        self.assertIn("pendingSide.assign(guids.size(), NoSide);", function_body(sota, "std::string Start("))
        self.assertIn("pendingSide.clear();", function_body(sota, "void ClearMatch()"))
        self.assertIn('#include "DojoSotaRules.h"', sota)
        self.assertIn("static_assert(AtSeaX == Dojo::SotaRules::AtSeaX && TEAM_ALLIANCE == Dojo::SotaRules::Alliance "
                      "&& TEAM_HORDE == Dojo::SotaRules::Horde && TEAM_NEUTRAL == Dojo::SotaRules::NoSide);", sota)

    def test_the_led_receipt_says_which_boat_each_was_on(self):
        """#593 review r2, N4: the boat each was on at the warmup's last sample, carried into the round it opens."""
        sota = flat(read("DojoSota.cpp"))
        warmup = function_body(sota, "void LeadWarmup(")
        self.assertIn("warmBotBoat = BoatOf(bot);", warmup)
        self.assertIn("warmHumanBoat = BoatOf(human);", warmup)
        self.assertLess(warmup.index("warmHumanBoat = BoatOf(human);"), warmup.index("human->NearTeleportTo("))
        begin = function_body(sota, "void BeginRound(")
        self.assertIn("r.ledBotBoat = warmBotBoat;", begin)
        self.assertIn("r.ledHumanBoat = warmHumanBoat;", begin)
        self.assertIn("warmBotBoat = warmHumanBoat = -1;", begin)
        self.assertIn('{"bot_boat", BoatName(ledBotBoat)}, {"human_boat", BoatName(ledHumanBoat)}', sota)
        self.assertIn("warmBotBoat = warmHumanBoat = -1;", function_body(sota, "void ClearMatch()"))
        self.assertIn("Aboard(p) || p->GetPositionX() > AtSeaX ? int8(BoatSide(p->GetPositionY())) : int8(-1)",
                      function_body(sota, "int8 BoatOf("))
        self.assertIn("return !p->GetVehicle() && !p->GetTransGUID().IsEmpty();",
                      function_body(sota, "bool Aboard(Player const* p)"))

    def test_the_led_receipt_reads_the_boats_where_the_round_starts(self):
        """#593 review r3, M3: a move at the warmup's very last sample lands after it, so the round's own first sample
        (BeginRound, before LeadLive puts him ashore from it) reads the boats when neither is between places, and a
        move at the last sample records where it puts him."""
        sota = flat(read("DojoSota.cpp"))
        begin = function_body(sota, "void BeginRound(")
        settled = ("if (human && bot && human->GetMap() == bot->GetMap() && !human->IsBeingTeleported() "
                   "&& !bot->IsBeingTeleported())")
        self.assertIn(settled, begin)
        self.assertLess(begin.index("r.ledHumanBoat = warmHumanBoat;"), begin.index(settled))
        self.assertLess(begin.index(settled), begin.index("r.ledBotBoat = BoatOf(bot);"))
        self.assertIn("r.ledHumanBoat = BoatOf(human);", begin)
        observe = function_body(sota, "void Observe(")
        self.assertLess(observe.index("BeginRound(bg);"), observe.index("LeadLive(r, t, map);"))
        warmup = function_body(sota, "void LeadWarmup(")
        self.assertLess(warmup.index("human->NearTeleportTo(start[0]"),
                        warmup.index("warmHumanBoat = int8(1 - BoatSide(bot->GetPositionY()));"))

    def test_the_led_case_waits_for_him_between_maps_and_releases_his_invite(self):
        """#593 review r2, N9: a null Human() while he changes maps is waited for until ArriveMs, as a fixture is, so
        the case does not depend on which world script ticks first; an invite he never used is released."""
        sota = flat(read("DojoSota.cpp"))
        starting = function_body(sota, "void Starting()")
        arrive = starting[starting.index("if (led && !humanArrived)"):]
        self.assertIn("if (auto why = Dojo::HumanFixtureError(token); !why.empty()) { Fail(why); return; }", arrive)
        self.assertIn("if (!human || human->IsBeingTeleported() || human->GetBattleground() != bg "
                      "|| human->GetMap() != bg->FindBgMap())", arrive)
        self.assertNotIn('if (!human) { Fail("human_lost"); return; }', starting)
        cleaning = function_body(sota, "void Cleaning()")
        self.assertIn("ReleaseInvite(p, in);", cleaning)
        self.assertIn("ReleaseInvite(human, in);", cleaning)
        self.assertLess(cleaning.index("ReleaseInvite(human, in);"),
                        cleaning.index("humanEnded = Dojo::EndHumanFixture(token);"))
        self.assertIn("if (human->IsBeingTeleported()) left = false;", cleaning)
        release = function_body(sota, "static void ReleaseInvite(")
        self.assertIn("in->DecreaseInvitedCount(p->GetBgTeamId());", release)
        self.assertNotIn("DecreaseInvitedCount", cleaning)

    def test_a_party_left_from_a_killed_case_is_left_before_the_led_case(self):
        """#593 review r2, N9 (PM): the checkpoint keeps the characters database as prepared, so a party that a
        killed poison, lead or vehicle run left Dojomaster in returns with every restore. The led start has him leave
        it, as his level, health and deserter are reset; a battleground, its party or its queue stays unclean
        (CheckHuman, TestSotaRules.cpp)."""
        sota = flat(read("DojoSota.cpp"))
        starting = function_body(sota, "void Starting()")
        check = ("CheckHuman(party != nullptr, party && (party->isBGGroup() || party->isBFGroup()), "
                 "human->InBattleground(), human->InBattlegroundQueue())")
        self.assertIn(check, starting)
        self.assertIn("if (start == HumanStart::LeaveParty)", starting)
        self.assertIn("human->RemoveFromGroup();", starting)
        self.assertIn('if (start != HumanStart::Clean) { Fail("unclean_human"); return; }', starting)
        self.assertLess(starting.index("human->RemoveFromGroup();"), starting.index("human->GiveLevel(80);"))
        self.assertNotIn("if (human->GetGroup() || human->InBattleground() || human->InBattlegroundQueue())", starting)

    def test_the_led_case_puts_dojomaster_in_the_last_alliance_slot(self):
        sota = read("DojoSota.cpp")
        start = function_body(sota, "std::string Start(")
        self.assertIn('if (how == "led" && where != "sa") return "led_needs_sa";', start)
        self.assertIn("if (!(withHuman && side == 0 && slot + 1 == teamSize)) wanted.push_back(side * SideSlots + slot);",
                      start)
        self.assertLess(start.index("Dojo::BeginHumanFixture(id)"), start.index("ClearMatch();"))
        self.assertIn("constexpr std::size_t LedRow = 0;", sota)
        opened = function_body(sota, "std::string OpenBattleground()")
        self.assertIn("sBattlegroundMgr->SendToBattleground(human, bg->GetInstanceID(), type)", opened)
        starting = function_body(sota, "void Starting()")
        self.assertLess(starting.index("humanArrived = true;"), starting.index("GET_PLAYERBOT_AI(bot)->SetMaster(human);"))
        self.assertLess(starting.index("GET_PLAYERBOT_AI(bot)->SetMaster(human);"), starting.index('Phase("running");'))
        self.assertIn('mode == "led"', function_body(sota, "static bool Start(ChatHandler* h"))

    def test_only_dojomaster_is_moved_and_the_bot_lets_go_before_he_logs_out(self):
        sota = read("DojoSota.cpp")
        for name in ("void LeadWarmup(", "void LeadLive("):
            body = function_body(sota, name)
            with self.subTest(name):
                self.assertIn("human->NearTeleportTo(", body)
                self.assertNotRegex(body, r"bot->(Near)?TeleportTo\(")
        self.assertIn("ReleaseMaster();", function_body(sota, "void BeginCleanup("))
        cleaning = function_body(sota, "void Cleaning()")
        self.assertLess(cleaning.index("ReleaseMaster();"), cleaning.index("humanEnded = Dojo::EndHumanFixture(token);"))
        self.assertIn("(!led || humanEnded)", cleaning)
        self.assertIn('"human_cleanup_failed"', cleaning)
        self.assertIn("ai->SetMaster(nullptr);", function_body(sota, "void ReleaseMaster()"))


# --- realm/sota.py (plan Task 13): synthetic observations in the Task 12 contract ---

TOKEN = "0123abcd"
ALLIANCE_CLASSES = (1, 2, 4, 8, 3, 7, 6, 9, 5, 2, 1, 4, 8, 3, 6)
HORDE_CLASSES = (1, 11, 4, 8, 3, 7, 6, 9, 5, 2, 1, 4, 8, 3, 6)
MINUTE = ("sota_minute instance=12 round=1 phase=live attackers=alliance live_s=75 landed_jump=3 landed_teleport=1 "
          "boarded_demolisher=4 boarded_cannon=2 left_vehicle=0 opening_casts=1 relic_uses=0 hunt_targets=2 "
          "gates=green:0,yellow:100,blue:64,red:100,purple:100,chamber:100 destroyed=green "
          "banners=east:horde,west:alliance,central:horde driven=1 crewed=2")
# A real `playerbots pmon` PrintStats block (a dojo offline run, 2026-11-26), trimmed to a few rows per type.
PRINT_STATS = "\n".join((
    "--------------------------------------[TOTAL BOT]------------------------------------------------------",
    "percentage     time  |     min ..     max (      avg  of      count) - type      : name",
    "-------------------------------------------------------------------------------------------------------",
    "  0.052%      0.006s |     0.1 ..     0.6 (     0.373 of         17) - Trigger    : power word: fortitude on party",
    "  0.056%      0.007s |     0.0 ..     1.1 (     0.000 of      36132) - Trigger    : quests",
    " 28.058%      3.442s |     0.0 ..     7.9 (     0.001 of    6486199) - Trigger    : Total",
    " ",
    "  2.082%      0.255s |     0.0 ..     7.9 (     0.005 of      51591) - Value     : health",
    " 11.909%      1.461s |     0.0 ..     7.9 (     0.003 of     540979) - Value     : Total",
    " ",
    "  2.566%      0.315s |     0.0 ..     2.0 (     0.074 of       4235) - Action    : dungeon clear follow tank",
    "  8.976%      1.101s |     0.0 ..     6.5 (     0.047 of      23357) - Action    : Total",
    " ",
    "  0.937%      0.115s |     0.0 ..     0.4 (     0.002 of      46263) - Mult      : dungeon clear combat [blocked 1453]",
    "  2.970%      0.364s |     0.0 ..     0.6 (     0.002 of     223607) - Mult      : Total [blocked 10886]",
    " ",
    "  4.404%      0.540s |     0.1 ..     2.7 (     0.262 of       2059) - Total     : PlayerbotAI::UpdateAIInternal 0",
    " 95.596%     11.729s |     0.1 ..    31.4 (     0.961 of      12204) - Total     : PlayerbotAI::UpdateAIInternal I",
    "100.000%     12.269s |     0.1 ..    31.4 (     0.860 of      14263) - Total     : Total",
    " "))


def roster(size):
    return [dict(slot=slot, side=side, guid=100 + 15 * k + slot, cls=classes[slot])
            for k, (side, classes) in enumerate((("alliance", ALLIANCE_CLASSES), ("horde", HORDE_CLASSES)))
            for slot in range(size)]


def led_round(attacking=False, **change):
    """A round's led receipts as the observer leaves them outside the led case."""
    return dict(dict(attacking=attacking, ashore_ms=-1, teleported=False, seated_samples=0, charge_samples=0,
                     objective_casts=0, follow_samples=0, follow_near=0, master_lost_samples=0, human_ashore=False,
                     bot_boat=None, human_boat=None),
                **change)


def played(number, attackers, size=15, start_ms=125000):
    """A round the tactics played: landed, spread out, drove, broke Green and took the West graveyard behind it."""
    return dict(round=number, attackers=attackers, start_ms=start_ms, end_ms=480000, relic_ms=-1, at_sea_15s=0,
                spread_90s=0.93, defenders_at_spawn=0, beach_boarded_30s=4, first_outer_damage_ms=41000,
                gate_destroyed_ms=[150000, 260000, -1, -1, 330000, 420000], banner_captured_ms=[-1, 190000, 300000],
                workshop_boarded=2, cannons_manned_max=3, defenders_posted_max=4, demolishers_destroyed=2,
                attackers_count=size, defenders_count=size,
                damage_by_spell={"52339": 90000, "60206": 41000, "52408": 6000, "other": 300},
                casts={"52338": 400, "60206": 120, "49872": 30, "21651": 2},
                relic_proof=dict(message=False, criterion=False, end_of_round=True, opens=0),
                regions=dict(unknown_ms=[0] * (2 * size), mismatch_ms=[0] * (2 * size)), teleported_ashore=1,
                led=led_round())


def quiet(number, size=15, end_ms=700000):
    """A round as the observer leaves it when nothing SotA-specific happens (the AB baseline's one round)."""
    return dict(played(number, "", size), end_ms=end_ms, at_sea_15s=-1, spread_90s=-1.0, defenders_at_spawn=-1,
                beach_boarded_30s=0, first_outer_damage_ms=-1, gate_destroyed_ms=[-1] * 6, banner_captured_ms=[-1] * 3,
                workshop_boarded=0, cannons_manned_max=0, defenders_posted_max=0, demolishers_destroyed=0,
                attackers_count=0, defenders_count=0, damage_by_spell={"52339": 0, "60206": 0, "52408": 0, "other": 0},
                casts={"52338": 0, "60206": 0, "49872": 0, "21651": 0},
                relic_proof=dict(message=False, criterion=False, end_of_round=False, opens=0), teleported_ashore=0)


def observation(size=15, mode="normal", bg="sa"):
    return dict(kind="dojo-sota-observation", format=1, token=TOKEN, state="done", failure="", mode=mode, bg=bg,
                size=size, fixtures=roster(size), samples=6500, max_gap_ms=230, elapsed_ms=1400000, ended=True,
                winner="alliance", cleanup=True,
                rounds=[played(1, "alliance", size), played(2, "horde", size, start_ms=725000)],
                end=dict(in_vehicle=0, on_transport=0, on_map=0, grace_ms=10000),
                end_instant=dict(in_vehicle=6, on_transport=0), probe=[], walls=[], stopped="ended", step="",
                instance=3,
                planner=True, gate_order=list(sota.GATES), bodies=[],
                led=dict(slot=-1, human_joined=False, human_ended=False, master_moves=0, follow_range=20.0,
                         follow_grace_ms=20000))


def smoke(o):
    """R16's 7v7: one beach demolisher, outer damage within 90 s, no gate, graveyard or defence receipts."""
    for r in o["rounds"]:
        r.update(beach_boarded_30s=1, first_outer_damage_ms=85000, gate_destroyed_ms=[-1] * 6,
                 banner_captured_ms=[-1] * 3, workshop_boarded=0, cannons_manned_max=0, defenders_posted_max=0,
                 demolishers_destroyed=0)
    return o


def stranded(o):
    """The stock idle: attackers left on the boats, nobody drives, nothing breaks."""
    for r in o["rounds"]:
        r.update(end_ms=600000, at_sea_15s=6, spread_90s=0.0, beach_boarded_30s=0, first_outer_damage_ms=-1,
                 gate_destroyed_ms=[-1] * 6, banner_captured_ms=[-1] * 3, workshop_boarded=0, cannons_manned_max=0,
                 defenders_posted_max=0, demolishers_destroyed=0)
    o["end"].update(on_transport=5)
    return o


def route(name, **change):
    return dict(dict(name=name, vehicle=False, type=1, length=120.5, max_slope_deg=18.2, crosses=-1, reached=True,
                     failure="", points=14, end_2d=0.4, end_dz=-0.2, destroyed=0, regions=["courtyard"]), **change)


def wall(name, *gates):
    """A wall check's receipt: its set of separating gates, and a path that meets the first of them."""
    indexes = [sota.GATES.index(gate) for gate in gates]
    return route(name, crosses=indexes[0], wall_gates=sorted(indexes))


def probed():
    o = observation(size=7, mode="probe")
    o.update(rounds=[], ended=False, winner="", stopped="probe", samples=40, max_gap_ms=900,
             end=dict(in_vehicle=-1, on_transport=-1, on_map=-1, grace_ms=10000),
             probe=[route("beach-1-to-green-waypoint", vehicle=True), route("standoff-chamber-to-relic-floor"),
                    route("defender-spawn-to-relic-floor"), route("east-gy-to-post-blue")],
             walls=[wall("east-gy-to-post-green", "blue", "red"), wall("defender-spawn-to-cannon-3", "yellow"),
                    wall("defender-spawn-to-cannon-4", "yellow"), wall("defender-spawn-to-post-yellow", "yellow"),
                    wall("defender-spawn-to-post-chamber", "yellow")])
    return o


def first(o):
    return o["rounds"][0]


def led_match(size=15):
    """The led case: Dojomaster in the last Alliance slot, Sotala his; it lands in the Alliance attack, then follows."""
    o = observation(size=size, mode="led")
    if size == 7:
        smoke(o)
    o["fixtures"] = [f for f in o["fixtures"] if not (f["side"] == "alliance" and f["slot"] == size - 1)]
    for r in o["rounds"]:
        r["regions"] = dict(unknown_ms=[0] * (2 * size - 1), mismatch_ms=[0] * (2 * size - 1))
    first(o).update(attackers_count=size - 1, teleported_ashore=1,
                    led=led_round(True, ashore_ms=9000, follow_samples=2400, follow_near=2300, human_ashore=True,
                                  bot_boat="west", human_boat="east"))
    o["rounds"][1].update(defenders_count=size - 1, led=led_round(follow_samples=2600, follow_near=2550))
    o["led"] = dict(o["led"], slot=0, human_joined=True, human_ended=True, master_moves=1)
    return o


class SotaVerdictTest(unittest.TestCase):
    def judge(self, o, **kw):
        return sota.verdict(o, token=TOKEN, mode=kw.get("mode", o["mode"]), size=kw.get("size", o["size"]),
                            bg=kw.get("bg", o["bg"]))

    def assertBehaviorOnly(self, result):
        self.assertFalse(result["ok"])
        self.assertEqual(result["plumbing_problems"], [])
        self.assertTrue(result["behavior_problems"])

    def test_a_full_15v15_match_passes(self):
        result = self.judge(observation())
        self.assertTrue(result["ok"], result["problems"])
        self.assertEqual(result["problems"], [])

    def test_each_15v15_receipt_failing_alone_is_a_behavior_problem(self):
        failures = {
            "attackers left at sea": lambda o: first(o).update(at_sea_15s=2),
            "attackers stacked at the docks": lambda o: first(o).update(spread_90s=0.79),
            "a defender left at the spawn": lambda o: first(o).update(defenders_at_spawn=1),
            "two beach demolishers": lambda o: first(o).update(beach_boarded_30s=2),
            "no outer damage": lambda o: first(o).update(first_outer_damage_ms=-1),
            "late outer damage": lambda o: first(o).update(first_outer_damage_ms=60001),
            "no outer gate destroyed": lambda o: first(o).update(gate_destroyed_ms=[-1, 260000, -1, -1, 330000, -1]),
            "west graveyard late": lambda o: first(o).update(banner_captured_ms=[-1, 240001, 300000]),
            "west graveyard never": lambda o: first(o).update(banner_captured_ms=[-1, -1, 300000]),
            "east taken where west was due": lambda o: first(o).update(banner_captured_ms=[160000, -1, 300000]),
            "west taken where east was due": lambda o: first(o).update(
                gate_destroyed_ms=[200000, -1, 100000, -1, -1, -1], banner_captured_ms=[-1, 150000, -1]),
            "no workshop demolisher": lambda o: first(o).update(workshop_boarded=0),
            "one cannon manned": lambda o: first(o).update(cannons_manned_max=1),
            "no demolisher destroyed": lambda o: [r.update(demolishers_destroyed=0) for r in o["rounds"]],
            "no defender posted": lambda o: first(o).update(defenders_posted_max=0),
            "round 2 kept the attackers": lambda o: o["rounds"][1].update(attackers="alliance"),
            "only one round": lambda o: o["rounds"].pop(),
            "the match did not end": lambda o: o.update(ended=False, winner="", stopped="cap"),
            "no winner": lambda o: o.update(winner=""),
            "left in a vehicle": lambda o: o["end"].update(in_vehicle=1),
            "left aboard": lambda o: o["end"].update(on_transport=1),
            "cleanup unproved": lambda o: o.update(cleanup=False),
            "cleanup failed natively": lambda o: o.update(state="cleanup_failed", cleanup=False,
                                                          failure="fixture_cleanup_failed"),
        }
        for name, change in failures.items():
            with self.subTest(name):
                o = observation()
                change(o)
                self.assertBehaviorOnly(self.judge(o))

    def test_one_round_without_a_destroyed_demolisher_is_not_a_failure(self):
        o = observation()
        first(o).update(demolishers_destroyed=0)
        self.assertTrue(self.judge(o)["ok"])

    def test_one_slow_map_update_is_survived_but_not_a_stalled_observer(self):
        """Review fix 2: a single gap up to 1000 ms passes (as poison.py and offline_icc.py); the 400 ms nominal
        spacing only bounds the coverage, samples x 400 >= live ms (960 s here)."""
        self.assertTrue(self.judge(dict(observation(), max_gap_ms=1000))["ok"])
        self.assertTrue(self.judge(dict(observation(), max_gap_ms=1001))["plumbing_problems"])
        self.assertTrue(self.judge(dict(observation(), samples=2400))["ok"])
        self.assertTrue(self.judge(dict(observation(), samples=2399))["plumbing_problems"])

    def test_a_graveyard_taken_before_its_gate_fell_passes(self):
        """Review fix 4: taking the banner early (another lane) is good play; only "not by fall + 90 s" fails."""
        for taken in (120000, 240000):
            with self.subTest(taken=taken):
                o = observation()
                first(o).update(banner_captured_ms=[-1, taken, 300000])
                self.assertTrue(self.judge(o)["ok"], self.judge(o)["problems"])

    def test_the_banner_behind_blue_is_east(self):
        o = observation()
        first(o).update(gate_destroyed_ms=[200000, -1, 100000, -1, -1, -1], banner_captured_ms=[150000, -1, -1])
        self.assertTrue(self.judge(o)["ok"], self.judge(o)["problems"])

    def test_the_7v7_smoke_uses_the_r16_thresholds(self):
        o = smoke(observation(size=7))
        self.assertTrue(self.judge(o)["ok"], self.judge(o)["problems"])
        self.assertFalse(self.judge(smoke(observation()))["ok"], "15v15 keeps the full receipts")
        for at_spawn in (2, -1):  # review fix 3: defenders at the spawn are a 15v15 receipt only (R16)
            with self.subTest(defenders_at_spawn=at_spawn):
                o = smoke(observation(size=7))
                first(o).update(defenders_at_spawn=at_spawn)
                self.assertTrue(self.judge(o)["ok"], self.judge(o)["problems"])
        for name, change in {"no beach demolisher": lambda o: first(o).update(beach_boarded_30s=0),
                             "outer damage after 90 s": lambda o: first(o).update(first_outer_damage_ms=90001),
                             "at sea": lambda o: first(o).update(at_sea_15s=1),
                             "stacked": lambda o: first(o).update(spread_90s=0.5),
                             "only one round": lambda o: o["rounds"].pop(),
                             "left aboard": lambda o: o["end"].update(on_transport=1)}.items():
            with self.subTest(name):
                o = smoke(observation(size=7))
                change(o)
                self.assertBehaviorOnly(self.judge(o))

    def test_the_negative_control_passes_only_when_round_one_shows_the_bug(self):
        self.assertTrue(self.judge(stranded(observation(mode="negative")))["ok"])
        spread_only = stranded(observation(mode="negative"))
        first(spread_only).update(at_sea_15s=0, spread_90s=0.3)
        self.assertTrue(self.judge(spread_only)["ok"])
        played_anyway = self.judge(observation(mode="negative"))
        self.assertBehaviorOnly(played_anyway)
        self.assertIn("stock control did not show the bug", played_anyway["behavior_problems"])
        boarded = stranded(observation(mode="negative"))
        first(boarded).update(beach_boarded_30s=1)
        self.assertIn("stock control did not show the bug", self.judge(boarded)["behavior_problems"])
        self.assertBehaviorOnly(self.judge(dict(stranded(observation(mode="negative")), cleanup=False)))

    def test_malformed_fields_are_plumbing_problems(self):
        malformed = {
            "wrong token": lambda o: o.update(token="someone-else"),
            "wrong kind": lambda o: o.update(kind="dojo-vehicle-observation"),
            "count as text": lambda o: o.update(samples="6500"),
            "bool for a count": lambda o: first(o).update(at_sea_15s=False),
            "missing round field": lambda o: first(o).pop("spread_90s"),
            "missing end": lambda o: o.pop("end"),
            "short gate list": lambda o: first(o).update(gate_destroyed_ms=[150000, -1]),
            "fixture of the wrong class": lambda o: o["fixtures"][1].update(cls=1),
            "a fixture missing": lambda o: o["fixtures"].pop(),
            "a native failure": lambda o: o.update(failure="battleground_lost", stopped="failure"),
            "an observation gap": lambda o: o.update(max_gap_ms=1001),
            "too few samples": lambda o: o.update(samples=100),
            "a receipt never sampled": lambda o: first(o).update(spread_90s=-1.0),
            "still running": lambda o: o.update(state="running"),
            "another mode": lambda o: o.update(mode="negative"),
            "no planner": lambda o: o.update(planner=False),
            "end not sampled": lambda o: o["end"].update(in_vehicle=-1),
            "unknown attackers": lambda o: first(o).update(attackers=""),
        }
        for name, change in malformed.items():
            with self.subTest(name):
                o = observation()
                change(o)
                result = sota.verdict(o, token=TOKEN, mode="normal", size=15)
                self.assertFalse(result["ok"])
                self.assertTrue(result["plumbing_problems"])
        self.assertTrue(sota.verdict(None, token=TOKEN, mode="normal", size=15)["plumbing_problems"])

    def test_the_ab_baseline_needs_a_live_match_and_a_cleanup_not_a_finish(self):
        o = observation(bg="ab")
        o.update(rounds=[quiet(1)], ended=False, winner="", stopped="cap")
        self.assertTrue(self.judge(o)["ok"], self.judge(o)["problems"])
        self.assertTrue(self.judge(dict(o, ended=True, winner="horde", stopped="ended"))["ok"])
        self.assertBehaviorOnly(self.judge(dict(o, cleanup=False)))
        self.assertTrue(self.judge(dict(o, rounds=[]))["plumbing_problems"])
        self.assertTrue(self.judge(o, size=7)["plumbing_problems"], "the AB baseline is 15v15")
        # Review fix 5: under 2 minutes of live match is no cost baseline.
        self.assertTrue(self.judge(dict(o, rounds=[quiet(1, end_ms=120000)]))["ok"])
        self.assertTrue(self.judge(dict(o, rounds=[quiet(1, end_ms=119999)]))["plumbing_problems"])


class ReviewRoundOneVerdictTest(unittest.TestCase):
    """PR #593 review B, round 1: the bars registered 2026-12-21, before any receipt run."""

    def judge(self, o, **kw):
        return sota.verdict(o, token=TOKEN, mode=kw.pop("mode", o["mode"]), size=o["size"], bg=kw.pop("bg", o["bg"]),
                            **kw)

    def assertBehaviorOnly(self, result):
        self.assertFalse(result["ok"])
        self.assertEqual(result["plumbing_problems"], [])
        self.assertTrue(result["behavior_problems"])

    def test_at_most_a_fifth_of_the_attackers_reach_the_shore_by_teleport(self):
        """M1: nobody at sea at 15 s is no proof of boat work while R9 teleports the stragglers."""
        self.assertEqual(sota.TELEPORT_SHARE, (1, 5))
        for size, allowed in ((15, 3), (7, 1)):
            with self.subTest(size=size):
                o = observation(size=size) if size == 15 else smoke(observation(size=7))
                first(o).update(teleported_ashore=allowed)
                self.assertTrue(self.judge(o)["ok"], self.judge(o)["problems"])
                first(o).update(teleported_ashore=allowed + 1)
                result = self.judge(o)
                self.assertBehaviorOnly(result)
                self.assertIn(f"round 1: {allowed + 1} of {size} attackers teleported ashore, over a fifth",
                              result["behavior_problems"])
        for bad in (-1, "2", None):
            with self.subTest(teleported_ashore=bad):
                o = observation()
                first(o)["teleported_ashore"] = bad
                self.assertTrue(self.judge(o)["plumbing_problems"])
        o = observation()
        del first(o)["teleported_ashore"]
        self.assertTrue(self.judge(o)["plumbing_problems"])
        control = stranded(observation(mode="negative"))
        first(control).update(teleported_ashore=15)
        self.assertTrue(self.judge(control)["ok"], "a control is judged only on the bug")

    def test_the_switch_off_control_passes_only_when_round_one_shows_the_bug(self):
        """M3: Playerbots.SotaTactics = 0, the pre-PR state (neither battleground nor strand), must leave them idle."""
        self.assertTrue(self.judge(stranded(observation()), control=True)["ok"])
        played_anyway = self.judge(observation(), control=True)
        self.assertBehaviorOnly(played_anyway)
        self.assertEqual(played_anyway["behavior_problems"], ["switch-off control did not show the bug"])
        self.assertTrue(self.judge(observation(mode="negative"), mode="normal", control=True)["plumbing_problems"])

    def test_a_led_bot_that_lands_then_follows_passes(self):
        for size in (15, 7):
            with self.subTest(size=size):
                result = self.judge(led_match(size))
                self.assertTrue(result["ok"], result["problems"])
        teleported = led_match()
        first(teleported)["led"].update(teleported=True)
        self.assertTrue(self.judge(teleported)["ok"], "R9's teleport is part of a led attacker's boat work (I-1)")
        self.assertEqual((sota.LED_ASHORE_MS, sota.FOLLOW_RANGE, sota.FOLLOW_SHARE, sota.FOLLOW_MIN_SAMPLES),
                         (15000, 20.0, 0.8, 300))

    def test_each_led_receipt_failing_alone_is_a_behavior_problem(self):
        failing = {
            "lands after the window": lambda o: first(o)["led"].update(ashore_ms=15001),
            "never lands": lambda o: first(o)["led"].update(ashore_ms=-1, follow_samples=0, follow_near=0),
            "follows too little ashore": lambda o: first(o)["led"].update(follow_near=1919),
            "follows too little in defence": lambda o: o["rounds"][1]["led"].update(follow_near=2079),
            "drove or crewed": lambda o: o["rounds"][1]["led"].update(seated_samples=1),
            "carried a charge": lambda o: first(o)["led"].update(charge_samples=1),
            "an objective cast": lambda o: first(o)["led"].update(objective_casts=1),
            "attackers at sea": lambda o: first(o).update(at_sea_15s=1),
            "teleported attackers": lambda o: first(o).update(teleported_ashore=3),
            "one round": lambda o: o["rounds"].pop(),
            "left aboard": lambda o: o["end"].update(on_transport=1),
        }
        for name, change in failing.items():
            with self.subTest(name):
                o = led_match()
                change(o)
                self.assertBehaviorOnly(self.judge(o))

    def test_the_led_case_must_be_observed_as_set_up(self):
        broken = {
            "the full roster": lambda o: o.update(fixtures=roster(15)),
            "no led slot": lambda o: o["led"].update(slot=-1),
            "dojomaster never joined": lambda o: o["led"].update(human_joined=False),
            "another follow range": lambda o: o["led"].update(follow_range=25.0),
            "another grace": lambda o: o["led"].update(follow_grace_ms=10000),
            "the master was lost": lambda o: o["rounds"][1]["led"].update(master_lost_samples=3),
            "dojomaster left at sea": lambda o: first(o)["led"].update(human_ashore=False),
            "no attacking round": lambda o: first(o)["led"].update(attacking=False),
            "two attacking rounds": lambda o: o["rounds"][1]["led"].update(attacking=True),
            "follow not sampled": lambda o: o["rounds"][1]["led"].update(follow_samples=299, follow_near=299),
            "a malformed receipt": lambda o: first(o)["led"].update(ashore_ms="9000"),
            "a missing receipt": lambda o: o["rounds"][1].pop("led"),
            "no led block": lambda o: o.pop("led"),
            # #593 review r2, N4: the registered case is Dojomaster on the other boat.
            "dojomaster on the bot's boat": lambda o: first(o)["led"].update(human_boat="west"),
            "the bot's boat not seen": lambda o: first(o)["led"].update(bot_boat=None),
            "his boat not seen": lambda o: first(o)["led"].update(human_boat=None),
            "a malformed boat": lambda o: first(o)["led"].update(bot_boat="north"),
            "a boat receipt missing": lambda o: first(o)["led"].pop("human_boat"),
            "a boat in the defending round": lambda o: o["rounds"][1]["led"].update(bot_boat=7),
        }
        for name, change in broken.items():
            with self.subTest(name):
                o = led_match()
                change(o)
                result = self.judge(o)
                self.assertFalse(result["ok"])
                self.assertTrue(result["plumbing_problems"], result["problems"])
        self.assertEqual(sota.verdict(led_match(), token=TOKEN, mode="led", size=15, bg="ab")["plumbing_problems"],
                         ["unsupported case"])
        same = led_match()
        first(same)["led"].update(bot_boat="east", human_boat="east")
        self.assertEqual(self.judge(same)["plumbing_problems"],
                         ["round 1: Dojomaster and the led bot were both on the east boat at the warmup's end"])
        self.assertTrue(sota.verdict(led_match(), token=TOKEN, mode="normal", size=15)["plumbing_problems"])


class ProbeVerdictTest(unittest.TestCase):
    def test_every_route_must_be_a_reached_normal_path_through_open_gates(self):
        self.assertTrue(sota.probe_verdict(probed())["ok"])
        self.assertTrue(sota.verdict(probed(), token=TOKEN, mode="probe", size=7)["ok"])
        for name, change, word in (("not reached", dict(reached=False, failure="short"), "short"),
                                   ("crosses blue", dict(crosses=2), "blue"),
                                   ("not a normal path", dict(type=4), "type 4")):
            with self.subTest(name):
                o = probed()
                o["probe"][0].update(change)
                result = sota.probe_verdict(o)
                self.assertFalse(result["ok"])
                self.assertTrue(any(word in p for p in result["behavior_problems"]), result)
                self.assertFalse(sota.verdict(o, token=TOKEN, mode="probe", size=7)["ok"])

    def test_attackers_must_reach_the_relic_floor(self):
        far = probed()
        far["probe"][1].update(end_2d=4.2, end_dz=1.0)
        self.assertTrue(sota.probe_verdict(far)["behavior_problems"])
        missing = probed()
        missing["probe"].pop(1)
        self.assertTrue(sota.probe_verdict(missing)["plumbing_problems"])

    def test_malformed_probes_are_plumbing(self):
        for name, change in (("none", lambda o: o.update(probe=[])),
                             ("duplicate", lambda o: o["probe"].append(dict(o["probe"][0]))),
                             ("bool type", lambda o: o["probe"][0].update(type=True)),
                             ("text end", lambda o: o["probe"][0].update(end_2d="0.4"))):
            with self.subTest(name):
                o = probed()
                change(o)
                self.assertTrue(sota.probe_verdict(o)["plumbing_problems"])
        stopped_early = dict(probed(), stopped="ended")
        self.assertTrue(sota.verdict(stopped_early, token=TOKEN, mode="probe", size=7)["plumbing_problems"])

    def test_a_wall_check_passes_only_when_its_path_meets_a_gate_of_its_set(self):
        """A different assertion from the planner routes': the first gate the path meets must be one of the set that
        separates its ends in the region model (the native TestRegions derives each set)."""
        self.assertEqual(sota.WALL_CHECKS, {"east-gy-to-post-green": ("blue", "red"),
                                            "defender-spawn-to-cannon-3": ("yellow",),
                                            "defender-spawn-to-cannon-4": ("yellow",),
                                            "defender-spawn-to-post-yellow": ("yellow",),
                                            "defender-spawn-to-post-chamber": ("yellow",)})
        for k, (name, gates) in enumerate(sota.WALL_CHECKS.items()):
            for gate in gates:
                with self.subTest(name=name, gate=gate):
                    o = probed()
                    o["walls"][k].update(crosses=sota.GATES.index(gate))
                    self.assertTrue(sota.probe_verdict(o)["ok"], sota.probe_verdict(o))
            for case, change, word in (("leak", dict(crosses=-1), "leaks"),
                                       ("a gate outside the set", dict(crosses=sota.GATES.index("green")), "green"),
                                       ("not reached", dict(reached=False, failure="short"), "short"),
                                       ("not a normal path", dict(type=4), "type 4")):
                with self.subTest(name=name, case=case):
                    o = probed()
                    o["walls"][k].update(change)
                    result = sota.probe_verdict(o)
                    self.assertFalse(result["ok"])
                    self.assertFalse(result["plumbing_problems"], result)
                    self.assertTrue(any(name in p and word in p for p in result["behavior_problems"]), result)
                    self.assertFalse(sota.verdict(o, token=TOKEN, mode="probe", size=7)["ok"])

    def test_planner_routes_stay_strict_beside_the_wall_checks(self):
        o = probed()
        o["probe"][3].update(crosses=sota.GATES.index("blue"))
        result = sota.probe_verdict(o)
        self.assertTrue(any("east-gy-to-post-blue" in p and "blue" in p for p in result["behavior_problems"]), result)

    def test_routes_and_wall_checks_are_typed_apart(self):
        for case, change in (
                ("wall check among the routes", lambda o: o["probe"].append(wall("east-gy-to-post-green", "blue"))),
                ("route among the wall checks", lambda o: o["walls"].append(wall("east-gy-to-post-blue", "blue"))),
                ("route marked with wall gates", lambda o: o["probe"][3].update(wall_gates=[2])),
                ("wall check without its gates", lambda o: o["walls"][0].pop("wall_gates")),
                ("wall check naming another set", lambda o: o["walls"][0].update(wall_gates=[2])),
                ("wall check naming gates by name", lambda o: o["walls"][0].update(wall_gates=["blue", "red"])),
                ("wall check missing", lambda o: o["walls"].pop(4)),
                ("duplicate wall check", lambda o: o["walls"].append(dict(o["walls"][0]))),
                ("walls not a list", lambda o: o.update(walls=None))):
            with self.subTest(case):
                o = probed()
                change(o)
                result = sota.probe_verdict(o)
                self.assertTrue(result["plumbing_problems"], result)
                self.assertFalse(sota.verdict(o, token=TOKEN, mode="probe", size=7)["ok"])

    def test_the_case_report_keeps_the_two_lists_apart(self):
        o = probed()
        o["walls"][1].update(crosses=-1)
        o["probe"][0].update(crosses=0)
        probe = sota.verdict(o, token=TOKEN, mode="probe", size=7)["probe"]
        self.assertEqual((probe["routes"], probe["walls"]), (4, 5))
        self.assertEqual(len(probe["route_problems"]), 1)
        self.assertIn("beach-1-to-green-waypoint", probe["route_problems"][0])
        self.assertEqual(len(probe["wall_problems"]), 1)
        self.assertIn("defender-spawn-to-cannon-3", probe["wall_problems"][0])


def minute(round_, phase, relic_uses):
    return MINUTE.replace("instance=12", "instance=3").replace("round=1", f"round={round_}").replace(
        "phase=live", f"phase={phase}").replace("relic_uses=0", f"relic_uses={relic_uses}")


def series(matches=3, yellow=3, chamber=3, capture=True):
    cases = [dict(observation=observation(), minutes=[]) for _ in range(matches)]
    rounds = [r for case in cases for r in case["observation"]["rounds"]]
    for k, r in enumerate(rounds):
        r["gate_destroyed_ms"][1] = 260000 if k < yellow else -1
        r["gate_destroyed_ms"][5] = 420000 if k < chamber else -1
    if capture and cases:
        first(cases[0]["observation"]).update(relic_ms=470000, end_ms=470000, relic_proof=dict(
            message=True, criterion=True, end_of_round=False, opens=1))
        # The capture's counter goes out with the next line, which already belongs to round 2's warmup.
        cases[0]["minutes"] = sota.minute_lines("\n".join((minute(1, "live", 0), minute(2, "warmup", 1))), 3)
    return cases


class SeriesVerdictTest(unittest.TestCase):
    def test_six_rounds_half_with_yellow_and_chamber_and_one_proved_capture_pass(self):
        result = sota.series_verdict(series())
        self.assertTrue(result["ok"], result["problems"])
        self.assertEqual((result["rounds"], result["yellow"], result["chamber"], result["relic_captures"]), (6, 3, 3, 1))
        self.assertEqual(result["relic"][0]["relic_uses"], 1)

    def test_each_series_receipt_fails_alone(self):
        for name, cases in (("four rounds", series(matches=2, yellow=2, chamber=2)),
                            ("yellow in two of six", series(yellow=2)),
                            ("chamber in two of six", series(chamber=2)),
                            ("no capture", series(capture=False))):
            with self.subTest(name):
                self.assertFalse(sota.series_verdict(cases)["ok"])

    def test_a_capture_needs_the_message_or_criterion_and_no_end_of_round_cast(self):
        timed_out = series()
        first(timed_out[0]["observation"])["relic_proof"]["end_of_round"] = True
        self.assertFalse(sota.series_verdict(timed_out)["ok"])
        unproved = series()
        first(unproved[0]["observation"])["relic_proof"].update(message=False, criterion=False)
        self.assertFalse(sota.series_verdict(unproved)["ok"])
        by_criterion = series()
        first(by_criterion[0]["observation"])["relic_proof"]["message"] = False
        self.assertTrue(sota.series_verdict(by_criterion)["ok"])

    def test_relic_uses_corroborate_but_do_not_decide(self):
        quiet_log = series()
        quiet_log[0]["minutes"] = []
        result = sota.series_verdict(quiet_log)
        self.assertTrue(result["ok"])
        self.assertTrue(any("relic_uses" in note for note in result["notes"]), result["notes"])
        same_round = series()
        same_round[0]["minutes"] = sota.minute_lines(minute(1, "live", 2), 3)
        self.assertEqual(sota.series_verdict(same_round)["relic"][0]["relic_uses"], 2)


class CostTest(unittest.TestCase):
    def test_pmon_total_reads_the_last_total_line(self):
        self.assertAlmostEqual(sota.pmon_total(PRINT_STATS), 12.269)
        older = PRINT_STATS.replace("     12.269s", "      3.500s")
        self.assertAlmostEqual(sota.pmon_total(older + "\nPerformance monitor enabled\n" + PRINT_STATS), 12.269)
        self.assertAlmostEqual(sota.pmon_total(PRINT_STATS + "\n" + older), 3.5)
        self.assertIsNone(sota.pmon_total("Performance monitor enabled\n"))

    def test_the_cost_margin_and_the_top_five(self):
        self.assertTrue(sota.pmon_verdict(1.25, 1.0, ["health", "dps target"])["ok"])
        self.assertFalse(sota.pmon_verdict(1.26, 1.0, ["health"])["ok"])
        self.assertFalse(sota.pmon_verdict(1.0, 1.0, ["health", "sota order"])["ok"])
        self.assertFalse(sota.pmon_verdict(None, 1.0, [])["ok"])
        self.assertFalse(sota.pmon_verdict(1.0, 0.0, [])["ok"])

    def test_cost_is_per_bot_second_of_the_window_pmon_covers(self):
        """Ruling F7 and review fix 1: pmon runs from the reset before `dojo sota start` to the `stack` after the
        cleanup, so a ~23 min SotA match and a shorter AB match compare per fixture x elapsed second of the trial,
        the same kind of window for both, whatever their live time."""
        o = observation()
        self.assertAlmostEqual(sota.bot_seconds(o), 30 * 1400.0)
        self.assertAlmostEqual(sota.pmon_rate(42.0, o), 0.001)
        baseline = dict(observation(bg="ab"), rounds=[quiet(1, end_ms=300000)], elapsed_ms=1400000)
        self.assertAlmostEqual(sota.pmon_rate(42.0, baseline), sota.pmon_rate(42.0, o))
        self.assertAlmostEqual(sota.pmon_rate(21.0, dict(baseline, elapsed_ms=700000)), 0.001)
        self.assertIsNone(sota.pmon_rate(None, o))
        self.assertIsNone(sota.pmon_rate(1.0, dict(o, elapsed_ms=0)))
        self.assertIsNone(sota.pmon_rate(1.0, dict(o, elapsed_ms="1400000")))

    def test_the_top_five_sums_every_stack_of_a_name(self):
        def rows(*pairs):
            return [dict(name=name, totalTime=total) for name, total in pairs]
        stats = dict(metrics=[
            dict(type="Trigger", rows=rows(("often", 500), ("bg active", 100))),
            dict(type="Value", rows=rows(("sota order [sota move]", 300), ("sota order [sota use|strand]", 300),
                                         ("health", 450))),
            dict(type="Action", rows=rows(("melee", 400), ("move to", 420))),
            dict(type="Mult", rows=rows(("cast time", 10))),
            dict(type="Total", rows=rows(("PlayerbotAIBase::FullTick", 99999)))])
        self.assertEqual(sota.pmon_top(stats), ["sota order", "often", "health", "move to", "melee"])
        self.assertEqual(sota.pmon_top(None), [])


class MinuteLinesTest(unittest.TestCase):
    def test_the_task_6_line_parses(self):
        self.assertEqual(sota.minute_lines(MINUTE, 12), [dict(
            instance=12, round=1, phase="live", attackers="alliance", live_s=75, landed_jump=3, landed_teleport=1,
            boarded_demolisher=4, boarded_cannon=2, left_vehicle=0, opening_casts=1, relic_uses=0, hunt_targets=2,
            gates=dict(green=0, yellow=100, blue=64, red=100, purple=100, chamber=100), destroyed=["green"],
            banners=dict(east="horde", west="alliance", central="horde"), driven=1, crewed=2)])

    def test_only_this_instance_and_whole_lines_count(self):
        other = MINUTE.replace("instance=12", "instance=4")
        none = MINUTE.replace("destroyed=green", "destroyed=none")
        two = MINUTE.replace("destroyed=green", "destroyed=green+blue")
        cut = MINUTE[:MINUTE.index(" crewed=")]
        text = "\n".join(("2026-12-12 03:00:01 " + MINUTE, other, none, two, cut, "Performance monitor enabled"))
        lines = sota.minute_lines(text, 12)
        self.assertEqual([line["destroyed"] for line in lines], [["green"], [], ["green", "blue"]])
        self.assertEqual(sota.minute_lines(text, 7), [])


def sota_roster():
    return dict(kind="dojo-sota-fixture", format=1, account=7, characters=[
        dict(guid=100 + 15 * k + slot, name=prefix + "abcdefghijklmno"[slot], cls=classes[slot], level=80, account=7)
        for k, (prefix, classes) in enumerate((("Sotal", ALLIANCE_CLASSES), ("Sotah", HORDE_CLASSES)))
        for slot in range(15)])


class FixtureTest(unittest.TestCase):
    def test_the_checkpoint_needs_thirty_level_80_fixtures(self):
        sota.validate_fixture(sota_roster())
        changes = {
            "29 fixtures": lambda f: f["characters"].pop(),
            "a stranger": lambda f: f["characters"][0].update(name="Dojotank"),
            "the wrong class": lambda f: f["characters"][1].update(cls=1),
            "a bool class": lambda f: f["characters"][0].update(cls=True),
            "level 79": lambda f: f["characters"][2].update(level=79),
            "a duplicate guid": lambda f: f["characters"][3].update(guid=100),
            "another account": lambda f: f["characters"][4].update(account=8),
            "the offline receipt": lambda f: f.clear(),
        }
        for name, change in changes.items():
            with self.subTest(name):
                fixture = sota_roster()
                change(fixture)
                with self.assertRaises(WorldError):
                    sota.validate_fixture(fixture)

    def test_each_checkpoint_has_its_own_folder_and_validation(self):
        """Ruling F9: FixtureCheckpoint keeps its name and validation and uses them in save() and restore()."""
        layout = SimpleNamespace(secrets=Path("secrets"))
        offline = FixtureCheckpoint(layout)
        self.assertEqual((offline.root, offline.validate), (Path("secrets/offline-fixture"), validate_training))
        checkpoint = FixtureCheckpoint(layout, name="sota-fixture", validate=sota.validate_fixture)
        self.assertEqual(checkpoint.root, Path("secrets/sota-fixture"))
        self.assertEqual(checkpoint.receipt, Path("secrets/sota-fixture/receipt.json"))
        with patch.object(checkpoint, "_client") as client, self.assertRaises(WorldError):
            checkpoint.save(dict(fixture_preparation_version=2))
        client.assert_not_called()

    def test_restore_validates_with_the_checkpoints_own_rule_before_importing(self):
        with tempfile.TemporaryDirectory() as folder:
            layout = SimpleNamespace(secrets=Path(folder), instance="test",
                                     schemas={kind: "dojo_" + kind for kind in FixtureCheckpoint.KINDS})
            checkpoint = FixtureCheckpoint(layout, name="sota-fixture", validate=sota.validate_fixture)
            checkpoint.root.mkdir()
            checkpoint.receipt.write_text(json.dumps(dict(format=1, instance="test", schemas=dict(layout.schemas),
                files={}, fixture=OfflineFixture.trained())), encoding="utf-8")
            with patch.object(checkpoint, "_client"), patch("leeroy_dojo.realm.offline_fixture.subprocess.run") as run:
                with self.assertRaisesRegex(WorldError, "30"):
                    checkpoint.restore()
                run.assert_not_called()


class OfflineFixture:
    @staticmethod
    def trained():
        return dict(fixture_preparation_version=2, trained_ranks=[
            dict(slot=slot, base=11366, expected=42891, known=True) for slot in (6, 12)])


def plan_names(**kw):
    defaults = dict(size=15, matches=3, negative=True, ab_baseline=True, probe=False, switch_off=True, led=True)
    return [case["name"] for case in sota.plan(**{**defaults, **kw})]


class RunPlanTest(unittest.TestCase):
    def test_cases_run_probe_matches_negative_then_ab(self):
        self.assertEqual(plan_names(probe=True), ["probe", "sa-normal-1", "sa-normal-2", "sa-normal-3",
                                                  "sa-negative", "sa-off", "sa-led", "ab-normal"])
        cases = sota.plan(size=15, matches=1, negative=True, ab_baseline=True, probe=True)
        self.assertEqual([(c["bg"], c["mode"], c.get("control")) for c in cases],
                         [("sa", "probe", None), ("sa", "normal", None), ("sa", "negative", None),
                          ("sa", "normal", "off"), ("sa", "led", None), ("ab", "normal", None)])
        # Tasks 15 and 16.
        self.assertEqual(plan_names(size=7, matches=0, negative=False, ab_baseline=False, probe=True, switch_off=False,
                                    led=False), ["probe"])
        self.assertEqual(plan_names(size=7, matches=1, ab_baseline=False),
                         ["sa-normal-1", "sa-negative", "sa-off", "sa-led"])
        self.assertEqual(plan_names(size=7, matches=1, ab_baseline=False, switch_off=False, led=False),
                         ["sa-normal-1", "sa-negative"])

    def test_the_page_on_raids_lists_what_each_of_its_commands_plans(self):
        """#593 review r2, N5: the probe command in docs/raids.md is a probe-only run, and each of its three commands names
        the cases the CLI plans for it."""
        text = re.sub(r"\s+", " ", (REPO / "dojo" / "docs" / "raids.md").read_text(encoding="utf-8"))
        found = re.findall(r"the (probe|smoke|receipts) `([^`]+)` \(([^)]*)\)", text)
        self.assertEqual([name for name, _, _ in found], ["probe", "smoke", "receipts"])
        parser = argparse.ArgumentParser()
        cli.add_parser(parser.add_subparsers(dest="command"))
        for name, flags, listed in found:
            with self.subTest(name):
                args = parser.parse_args(["realm", "--layout", "L", "sota-acceptance", *flags.split()])
                planned = plan_names(size=args.size, matches=args.matches, negative=not args.no_negative,
                                     ab_baseline=not args.no_ab_baseline, probe=args.probe,
                                     switch_off=not args.no_switch_control, led=not args.no_led)
                self.assertEqual([case.strip() for case in listed.split(",")], planned)
        self.assertEqual(found[0][2], "probe")

    def test_impossible_plans_are_refused(self):
        for kw in (dict(size=7), dict(size=9, ab_baseline=False), dict(matches=-1), dict(matches=11),
                   dict(matches=0, negative=False, ab_baseline=False, switch_off=False, led=False)):
            with self.subTest(kw), self.assertRaises(sota.LayoutError):
                plan_names(**kw)

    @staticmethod
    def report(size=15, matches=3, ab_baseline=True, probe=False, negative=True, switch_off=True, led=True):
        planned = sota.plan(size=size, matches=matches, negative=negative, ab_baseline=ab_baseline, probe=probe,
                            switch_off=switch_off, led=led)
        cases = []
        for spec, (observed, minutes) in zip(planned, [(o["observation"], o["minutes"]) for o in series(matches)]
                                             + [(None, [])] * 5):
            case = dict(spec, ok=True, observation=observed, minutes=minutes, pmon=dict(rate=1.0e-4, top=["health"]))
            if spec["bg"] == "ab":
                case["pmon"] = dict(rate=0.9e-4, top=["often"])
            cases.append(case)
        return dict(size=size, matches=matches, ab_baseline=ab_baseline, planned=[c["name"] for c in planned],
                    cases=cases, stopped=True)

    def test_the_series_and_the_cost_are_enforced_only_for_a_full_15v15_run(self):
        """Ruling F6."""
        full = self.report()
        sota.judge(full)
        self.assertTrue(full["ok"], (full["series"], full["pmon"]))
        self.assertTrue(full["series"]["ok"] and full["pmon"]["ok"])
        costly = self.report()
        costly["cases"][0]["pmon"]["rate"] = 1.2e-4
        sota.judge(costly)
        self.assertFalse(costly["ok"])
        self.assertAlmostEqual(costly["pmon"]["ratio"], 1.2e-4 / 0.9e-4)
        for kw in (dict(size=7, matches=1, ab_baseline=False), dict(matches=2), dict(ab_baseline=False)):
            with self.subTest(kw):
                report = self.report(**kw)
                sota.judge(report)
                self.assertTrue(report["ok"])
                self.assertTrue(report["series"]["skipped"] and report["pmon"]["skipped"])

    def test_a_probe_only_run_is_its_probe_and_every_planned_case_must_pass(self):
        probe_only = self.report(size=7, matches=0, negative=False, ab_baseline=False, probe=True, switch_off=False,
                                 led=False)
        sota.judge(probe_only)
        self.assertTrue(probe_only["ok"])
        probe_only["cases"][0]["ok"] = False
        sota.judge(probe_only)
        self.assertFalse(probe_only["ok"])
        short = self.report()
        self.assertEqual(short["cases"].pop(-4)["name"], "sa-negative")
        sota.judge(short)
        self.assertTrue(short["series"]["ok"] and short["pmon"]["ok"])
        self.assertFalse(short["ok"])
        running = self.report()
        running["stopped"] = False
        sota.judge(running)
        self.assertFalse(running["ok"])


class FakeRa:
    """The worldserver's console as one case sees it: admission, two status polls (running, then done)."""
    def __init__(self, change=lambda o: None, states=None, start_refused=False):
        self.commands, self.token, self.change = [], None, change
        self.states, self.start_refused = states, start_refused

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def command(self, text):
        self.commands.append(text)
        if text.startswith("dojo sota start "):
            self.token = text.split()[3]
            return "dojo sota: fixture_busy" if self.start_refused else "dojo sota: started"
        if text == "dojo sota prepare":
            return "dojo sota: started"
        if text == "dojo sota status":
            o = observation()
            o["token"] = self.token
            self.change(o)
            polls = self.commands.count(text)
            if self.states:
                o["state"] = self.states[min(polls, len(self.states)) - 1]
            elif polls == 1:
                o["state"] = "running"
            return "noise\ndojo-sota " + json.dumps(o)
        return ""


class RunCaseTest(unittest.TestCase):
    def case(self, spec, size=15, pmon="0", change=lambda o: None):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        layout = SimpleNamespace(logs=root / "logs", configs=root / "configs", schemas={"characters": "dojo_characters"},
                                 server=SimpleNamespace(root_cnf=root / "root.cnf"))
        layout.logs.mkdir()
        out = root / "out"
        out.mkdir()
        client = FakeRa(change)

        def stop(layout, log=print):
            (layout.logs / "Playerbots.log").write_text(minute(1, "live", 0) + "\n" + PRINT_STATS + "\n", encoding="utf-8")
            (layout.logs / "pmon_total.json").write_text(json.dumps(dict(enabled=True, generatedAt=2 ** 40, metrics=[
                dict(type="Value", rows=[dict(name="sota order [sota move]", totalTime=5)])])), encoding="utf-8")
            for path in layout.logs.iterdir():  # a coarse file clock may stamp a fresh file before time.time()
                os.utime(path, (time.time() + 60, time.time() + 60))

        with patch.object(sota, "prepare_fixture", return_value=({}, "digest")), \
                patch.object(sota.raids, "provenance", return_value={"source": "candidate"}), \
                patch.object(sota.world, "start"), patch.object(sota.world, "stop", side_effect=stop), \
                patch.object(sota.world, "ra", return_value=client), \
                patch.object(sota, "read_conf",
                             return_value={SWITCH: "1"} if pmon is None
                             else {SWITCH: "1", "Playerbots.PerfMonEnabled": pmon}), \
                patch.object(sota.mysql, "Client") as database, patch.object(sota.time, "sleep"), \
                patch.object(sota.presence, "owner_offline", return_value=None):
            database.return_value.query.return_value = [["100", "1", "2"], ["999", "5", "5"]]
            return sota._case(layout, spec, size, out, lambda *_: None), client, out

    def test_one_case_switches_pmon_on_observes_profiles_and_judges(self):
        case, client, out = self.case(dict(name="sa-normal-1", bg="sa", mode="normal"))
        self.assertEqual(client.commands, ["playerbots pmon toggle", "playerbots pmon reset",
                                           f"dojo sota start {client.token} 15 normal sa", "dojo sota status",
                                           "dojo sota status", "playerbots pmon stack"])
        self.assertTrue(case["ok"], case["problems"])
        self.assertEqual((case["name"], case["token"], case["fixture_checkpoint_sha256"]),
                         ("sa-normal-1", client.token, "digest"))
        self.assertAlmostEqual(case["pmon"]["total_s"], 12.269)
        self.assertAlmostEqual(case["pmon"]["rate"], 12.269 / (30 * 1400))
        self.assertEqual(case["pmon"]["top"], ["sota order"])
        self.assertEqual(case["landings"], dict(jump=3, teleport=1))
        self.assertEqual(len(case["minutes"]), 1)
        self.assertEqual(case["regions"][0]["unknown_ms"], 0)
        self.assertEqual(case["pvpstats"], dict(players=1, demolishers_destroyed=dict(alliance=1, horde=0),
                                                gates_destroyed=dict(alliance=2, horde=0)))
        self.assertEqual(len((out / "sa-normal-1.jsonl").read_text(encoding="utf-8").splitlines()), 2)
        self.assertEqual(set(case["logs"]), {"Playerbots.log", "pmon_total.json"})

    def test_pmon_already_on_is_not_toggled_off_and_the_ab_baseline_runs_15v15(self):
        def ab(o):
            o.update(bg="ab", rounds=[quiet(1)], ended=False, winner="", stopped="cap")
        case, client, _ = self.case(dict(name="ab-normal", bg="ab", mode="normal"), size=7, pmon="1", change=ab)
        self.assertNotIn("playerbots pmon toggle", client.commands)
        self.assertIn(f"dojo sota start {client.token} 15 normal ab", client.commands)
        self.assertTrue(case["ok"], case["problems"])
        self.assertNotIn("minutes", case)

    def test_pmon_is_read_with_the_native_boolean_rules(self):
        """Codex P2: GetOption<bool> reads 1/y/yes/on/true as on and 0/n/no/off/false as off, the words in any case;
        anything else, and a missing key, is the compiled default (off). Only a monitor already on skips the toggle."""
        spec = dict(name="sa-normal-1", bg="sa", mode="normal")
        for value in (None, "0", "false", "FALSE", "off", "Off", "no", "n", "N", "", "2", "enabled"):
            with self.subTest(value=value):
                case, client, _ = self.case(spec, pmon=value)
                self.assertIn("playerbots pmon toggle", client.commands)
                self.assertTrue(case["ok"], case["problems"])
        for value in ("1", "true", "True", "on", "ON", "yes", "y", "Y"):
            with self.subTest(value=value):
                _, client, _ = self.case(spec, pmon=value)
                self.assertNotIn("playerbots pmon toggle", client.commands)

    SOURCE = {"revisions": {"source": "a" * 40}, "worldserver_sha256": "b" * 64}

    def run_cases(self, root, case):
        """A 7v7 with its no-strand control in this folder, each of the two played by `case`: (report, world.stop)."""
        (root / "build").mkdir()
        (root / "build" / "dojo-configure.json").write_text(json.dumps({"offline_acceptance": True}))
        layout = SimpleNamespace(roots={"build": str(root / "build")}, configs=root / "configs",
                                 data=root / "data", server=SimpleNamespace(root_cnf=root / "root.cnf"))
        running = iter([False, True, False])
        with patch.object(sota.world, "running", side_effect=lambda _: next(running)), \
                patch.object(sota.world, "preflight", return_value={"ok": True}), \
                patch.object(sota.world, "stop") as stop, patch.object(sota.mysql, "verify_identity"), \
                patch.object(sota.mysql, "Client"), \
                patch.object(sota.raids, "provenance", return_value=self.SOURCE), \
                patch.object(sota, "read_conf", return_value={"Leeroy.Enable": "0", "Playerbots.RandomBotJoinBG": "0",
                                                              SWITCH: "1"}), \
                patch.object(sota.offline, "_fixture_accounts"), patch.object(sota, "_case", side_effect=case):
            return sota.run(layout, size=7, matches=1, ab_baseline=False, switch_off=False, led=False,
                            log=lambda *_: None), stop

    def test_a_run_s_folder_names_its_build_before_any_world(self):
        """report.json comes at the end only, so a killed run would leave nothing that says which build it was."""
        with tempfile.TemporaryDirectory() as folder:
            left = []

            def case(layout, spec, size, out, log):
                left.append({path.name: path.read_text(encoding="utf-8") for path in out.iterdir()})
                return dict(spec, ok=True, problems=[])
            report, _ = self.run_cases(Path(folder), case)
            self.assertEqual([list(files) for files in left], [["source.json"]] * 2)
            self.assertEqual(json.loads(left[0]["source.json"]), dict(kind="dojo-sota-source", source=self.SOURCE))
            self.assertEqual(report["source"], self.SOURCE)

    def test_no_match_is_played_without_that_record(self):
        with tempfile.TemporaryDirectory() as folder:
            played = []
            with patch("os.replace", side_effect=OSError("disk full")):
                try:
                    self.run_cases(Path(folder), lambda layout, spec, *_: played.append(spec) or dict(spec, ok=True))
                except OSError:
                    pass
            self.assertEqual(played, [])
            self.assertEqual(list(Path(folder).glob("data/runs/*/*.json")), [])  # nor half a record

    def test_run_writes_its_report_and_stops_the_world_after_a_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            seen = []

            def case(layout, spec, size, out, log):
                seen.append(spec["name"])
                if spec["mode"] == "negative":
                    raise WorldError("deadline")
                return dict(spec, ok=True, problems=[])
            report, stop = self.run_cases(Path(folder), case)
            self.assertEqual(seen, ["sa-normal-1", "sa-negative"])
            self.assertEqual((report["error"], report["ok"], report["stopped"]), ("deadline", False, True))
            stop.assert_called_once()
            saved = json.loads((Path(report["out"]) / "report.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["planned"], ["sa-normal-1", "sa-negative"])
            self.assertTrue(saved["series"]["skipped"])

    def test_a_running_world_is_refused_and_said_to_be_one_with_settings_of_its_own(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(sota.world, "running", return_value=True), \
                patch.object(sota, "switch_on", side_effect=AssertionError("it changed that world's config")):
            layout = SimpleNamespace(run_dir=Path(folder) / "run")
            for refusal in running_worlds(layout):
                with self.subTest(refusal), self.assertRaisesRegex(WorldError, refusal):
                    sota.run(layout, size=7, matches=1, ab_baseline=False)

    def test_random_bots_may_not_queue_for_battlegrounds(self):
        """Review m2 (Task 12), carried to Task 14: a live leave puts the battleground in the free-slot queue."""
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "build").mkdir()
            (root / "build" / "dojo-configure.json").write_text(json.dumps({"offline_acceptance": True}))
            layout = SimpleNamespace(roots={"build": str(root / "build")}, configs=root / "configs",
                                     server=SimpleNamespace(root_cnf=root / "root.cnf"))
            for conf in ({"Leeroy.Enable": "0", "Playerbots.RandomBotJoinBG": "1", SWITCH: "1"},
                         {"Leeroy.Enable": "0", SWITCH: "1"},
                         {"Leeroy.Enable": "0", "Playerbots.RandomBotJoinBG": "0", "Playerbots.RandomBotAutoJoinBG": "1",
                          SWITCH: "1"}):
                with self.subTest(conf), patch.object(sota.world, "running", return_value=False), \
                        patch.object(sota.world, "preflight"), patch.object(sota.mysql, "verify_identity"), \
                        patch.object(sota.mysql, "Client"), patch.object(sota.raids, "provenance"), \
                        patch.object(sota, "read_conf", return_value=conf), \
                        patch.object(sota.offline, "_fixture_accounts") as accounts:
                    with self.assertRaisesRegex(sota.LayoutError, "random bots must not queue"):
                        sota.run(layout, size=7, matches=1, ab_baseline=False)
                    accounts.assert_not_called()

    def run_on(self, text):
        """sota.run() on real config files, with a preflight that refuses a non-stock SotaTactics as preflight.ps1's
        rules check does (preflight.ps1:782-785). Returns (what ran, the conf's switch, the log, the error)."""
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "build").mkdir()
            (root / "build" / "dojo-configure.json").write_text(json.dumps({"offline_acceptance": True}))
            (root / "configs" / "modules").mkdir(parents=True)
            playerbots = root / "configs" / "modules" / "playerbots.conf"
            playerbots.write_text(text + "Playerbots.RandomBotJoinBG = 0\n", encoding="utf-8")
            (root / "configs" / "modules" / "mod_leeroy.conf").write_text("Leeroy.Enable = 0\n", encoding="utf-8")
            layout = SimpleNamespace(roots={"build": str(root / "build")}, configs=root / "configs",
                                     data=root / "data", server=SimpleNamespace(root_cnf=root / "root.cnf"))
            seen, logged, error = [], [], None

            def preflight(layout):
                value = sota.read_conf(playerbots).get(SWITCH)
                if value != "1":
                    raise WorldError(f"preflight did not pass: {SWITCH} = {value} is not the training value 1")
                seen.append("preflight")
                return {"ok": True}

            def case(layout, spec, size, out, log):
                seen.append(spec["name"])
                return dict(spec, ok=True, problems=[])

            with patch.object(sota.world, "running", return_value=False), \
                    patch.object(sota.world, "preflight", side_effect=preflight), \
                    patch.object(sota.world, "stop"), patch.object(sota.mysql, "verify_identity"), \
                    patch.object(sota.mysql, "Client"), patch.object(sota.raids, "provenance", return_value={}), \
                    patch.object(sota.offline, "_fixture_accounts"), patch.object(sota, "_case", side_effect=case):
                try:
                    sota.run(layout, size=7, matches=1, negative=False, ab_baseline=False, switch_off=False,
                             led=False, log=logged.append)
                except (LayoutError, WorldError) as failure:
                    error = failure
            return seen, sota.read_conf(playerbots).get(SWITCH), logged, error

    def test_run_puts_a_switch_a_killed_control_left_at_0_back_before_its_preflight(self):
        """#593 review r3, D1 (Codex P2 on 456db0f8): run() preflights before any case, and the rules check refuses
        the 0 a killed switch-off control leaves. The run puts the stock 1 back first, so the next run is not stopped."""
        seen, value, logged, error = self.run_on(f"{SWITCH} = 0\n")
        self.assertIsNone(error)
        self.assertEqual((seen, value), (["preflight", "sa-normal-1"], "1"))
        self.assertTrue(any(SWITCH in line and "restored" in line for line in logged), logged)
        seen, value, logged, error = self.run_on(f"{SWITCH} = 1\n")
        self.assertEqual((error, seen, value), (None, ["preflight", "sa-normal-1"], "1"))
        self.assertFalse(any("restored" in line for line in logged), logged)

    def test_run_refuses_any_other_switch_value_before_its_preflight(self):
        for text, message in ((f"{SWITCH} = 2\n", r"is '2', not the stock '1'"),
                              ("", r"modules/playerbots\.conf has no Playerbots\.SotaTactics")):
            with self.subTest(text=text):
                seen, value, _, error = self.run_on(text)
                self.assertIsInstance(error, LayoutError)
                self.assertRegex(str(error), message + r".*`realm provision --configs-only`")
                self.assertEqual(seen, [])


def frozen(limit=20000):
    """A clock that never moves; past `limit` reads it fails the test instead of hanging a loop with no count bound."""
    reads = []

    def now():
        reads.append(1)
        if len(reads) > limit:
            raise AssertionError("an unbounded poll loop")
        return 0.0
    return now


class ReviewRoundOneCaseTest(unittest.TestCase):
    """PR #593 review B, round 1, around one case: the owner guard (I1), the switch-off control (M3), the led case
    (M2), poll loops capped by count as well as time (R1), the trace kept small (R2) and a past deadline (R3)."""

    def case(self, spec, change=lambda o: None, states=None, online=(None, None), deadlines=None, clock=None,
             start_refused=False, switch="1", overlay=None):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        layout_file = root / "layout.json"
        layout_file.write_text(json.dumps({"marker": "leeroy-dojo-training", "instance": "t1"}, indent=2) + "\n",
                               encoding="utf-8")
        self.layout_text = layout_file.read_text(encoding="utf-8")
        layout = SimpleNamespace(path=str(layout_file), rules_overlay=overlay, logs=root / "logs",
                                 configs=root / "configs", schemas={"characters": "dojo_characters"},
                                 server=SimpleNamespace(root_cnf=root / "root.cnf"))
        self.layout = layout
        layout.logs.mkdir()
        out = root / "out"
        out.mkdir()
        client = FakeRa(change, states=states, start_refused=start_refused)
        self.confs = {"Playerbots.PerfMonEnabled": "1", **({SWITCH: switch} if switch is not None else {})}
        self.sets, self.booted_with, self.booted_overlays = [], [], []
        self.guarded = []
        answers = iter(online)

        def owner_offline(layout, log=print, label="A/B"):
            self.guarded.append(label)
            return next(answers)

        def set_conf(layout, name, values):
            self.sets.append((name, dict(values)))
            self.confs.update(values)

        def start(layout, log=print):
            # #593 review r2, Codex P1: the boot's own rules check, as preflight.ps1 runs it on playerbots.conf: the
            # real training rules with the booted layout's overlay, against a stock .dist.
            rules = conf.load_rules(RULES, layout.rules_overlay)["modules/playerbots.conf"]
            dist = {**rules.ordinary, SWITCH: "1", "Playerbots.PerfMonEnabled": "1"}
            problems = conf.check(rules, {**rules.ordinary, **rules.training, **self.confs}, dist)
            if problems:
                raise WorldError("preflight did not pass: " + "; ".join(problems))
            self.booted_with.append(self.confs.get(SWITCH))
            self.booted_overlays.append(layout.rules_overlay)

        def load_layout(path):
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            return SimpleNamespace(**{**vars(layout), "path": str(path), "rules_overlay": data.get("rules_overlay")})

        def stop(layout, log=print):
            (layout.logs / "Playerbots.log").write_text(minute(1, "live", 0) + "\n" + PRINT_STATS + "\n", encoding="utf-8")

        patches = [patch.object(sota, "prepare_fixture", return_value=({}, "digest")),
                   patch.object(sota.raids, "provenance", return_value={"source": "candidate"}),
                   patch.object(sota.world, "start", side_effect=start),
                   patch.object(sota, "load_layout", side_effect=load_layout, create=True),
                   patch.object(sota.world, "stop", side_effect=stop),
                   patch.object(sota.world, "ra", return_value=client),
                   patch.object(sota, "read_conf", side_effect=lambda path: dict(self.confs)),
                   patch.object(sota.offline, "_set", side_effect=set_conf),
                   patch.object(sota.presence, "owner_offline", side_effect=owner_offline),
                   patch.object(sota.mysql, "Client"), patch.object(sota.time, "sleep")]
        if deadlines is not None:
            patches.append(patch.object(sota, "DEADLINE_S", deadlines))
        if clock is not None:
            patches.append(patch.object(sota.time, "monotonic", side_effect=clock))
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.client, self.out = client, out
        return sota._case(layout, spec, 15, out, lambda *_: None)

    def test_every_boot_waits_for_the_owner_to_be_offline(self):
        case = self.case(dict(name="sa-normal-1", bg="sa", mode="normal"))
        self.assertTrue(case["ok"], case["problems"])
        self.assertEqual(self.guarded, ["SotA acceptance", "SotA acceptance"])
        with self.assertRaisesRegex(WorldError, "owner online"):
            self.case(dict(name="sa-normal-1", bg="sa", mode="normal"), online=("owner online",))
        sota.prepare_fixture.assert_not_called()
        self.assertEqual(self.booted_with, [])
        with self.assertRaisesRegex(WorldError, "owner online"):
            self.case(dict(name="sa-normal-1", bg="sa", mode="normal"), online=(None, "owner online"))
        sota.prepare_fixture.assert_called_once()
        self.assertEqual(self.booted_with, [])

    def test_the_switch_off_control_boots_with_sota_tactics_0_and_restores_it(self):
        case = self.case(dict(name="sa-off", bg="sa", mode="normal", control="off"))
        self.assertIn(f"dojo sota start {self.client.token} 15 normal sa", self.client.commands)
        self.assertEqual(self.booted_with, ["0"])
        self.assertEqual(self.sets, [("modules/playerbots.conf", {"Playerbots.SotaTactics": "0"}),
                                     ("modules/playerbots.conf", {"Playerbots.SotaTactics": "1"})])
        self.assertFalse(case["ok"])
        self.assertEqual(case["behavior_problems"], ["switch-off control did not show the bug"])
        idle = self.case(dict(name="sa-off", bg="sa", mode="normal", control="off"), change=stranded)
        self.assertTrue(idle["ok"], idle["problems"])
        with self.assertRaises(WorldError):
            self.case(dict(name="sa-off", bg="sa", mode="normal", control="off"), start_refused=True)
        self.assertEqual(self.sets[-1], ("modules/playerbots.conf", {"Playerbots.SotaTactics": "1"}))
        self.assertEqual(self.confs["Playerbots.SotaTactics"], "1")

    def test_the_switch_off_control_boots_through_the_rules_check_with_its_reviewed_overlay(self):
        """#593 review r2, Codex P1: preflight refuses a non-stock key unless the rules cover it, so the control boots
        from a copy of the layout that opts into the reviewed `sota-switch-off` overlay; the layout is never edited,
        and every other case boots the layout as it is."""
        self.case(dict(name="sa-off", bg="sa", mode="normal", control="off"))
        self.assertEqual(self.booted_with, ["0"])
        self.assertEqual(self.booted_overlays, ["sota-switch-off"])
        self.assertEqual(Path(self.layout.path).read_text(encoding="utf-8"), self.layout_text)
        self.case(dict(name="sa-normal-1", bg="sa", mode="normal"))
        self.assertEqual(self.booted_overlays, [None])
        self.case(dict(name="sa-led", bg="sa", mode="led"))
        self.assertEqual(self.booted_overlays, [None])

    def test_a_layout_with_its_own_overlay_cannot_host_the_switch_off_control(self):
        with self.assertRaisesRegex(LayoutError, "rules_overlay"):
            self.case(dict(name="sa-off", bg="sa", mode="normal", control="off"), overlay="brc-foundation")
        sota.prepare_fixture.assert_not_called()
        self.assertEqual((self.booted_with, self.sets), ([], []))

    def test_a_switch_left_off_by_a_killed_control_is_put_back_before_the_first_boot(self):
        """#593 review r2, N2: a hard kill skips the control's finally and leaves the switch at 0. The next case puts
        the stock 1 back before anything boots, and the control restores the stock 1, not the value it read."""
        case = self.case(dict(name="sa-normal-1", bg="sa", mode="normal"), switch="0")
        self.assertTrue(case["ok"], case["problems"])
        self.assertEqual(self.sets, [("modules/playerbots.conf", {"Playerbots.SotaTactics": "1"})])
        self.assertEqual(self.booted_with, ["1"])
        self.case(dict(name="sa-off", bg="sa", mode="normal", control="off"), switch="0")
        self.assertEqual(self.sets, [("modules/playerbots.conf", {"Playerbots.SotaTactics": "1"}),
                                     ("modules/playerbots.conf", {"Playerbots.SotaTactics": "0"}),
                                     ("modules/playerbots.conf", {"Playerbots.SotaTactics": "1"})])
        self.assertEqual(self.booted_with, ["0"])

    def test_any_other_switch_value_stops_the_case_naming_the_switch_and_the_fix(self):
        """#593 review r3: only the exact 0 the control writes is put back; any other value is refused as it is."""
        for value in ("2", "off", "", "00", " 0"):
            with self.subTest(value=value):
                with self.assertRaisesRegex(LayoutError,
                                            r"Playerbots\.SotaTactics is .*, not the stock '1'.*"
                                            r"`realm provision --configs-only`"):
                    self.case(dict(name="sa-normal-1", bg="sa", mode="normal"), switch=value)
                sota.prepare_fixture.assert_not_called()
                self.assertEqual((self.booted_with, self.sets), ([], []))

    def test_a_conf_without_the_switch_is_refused_with_its_own_message(self):
        """#593 review r3, M1 as ruled: a rendered playerbots.conf always carries the .dist's key, so its absence is a
        broken render, refused as such rather than read as the compiled default."""
        with self.assertRaisesRegex(LayoutError, r"modules/playerbots\.conf has no Playerbots\.SotaTactics.*"
                                                 r"`realm provision --configs-only`"):
            self.case(dict(name="sa-normal-1", bg="sa", mode="normal"), switch=None)
        sota.prepare_fixture.assert_not_called()
        self.assertEqual((self.booted_with, self.sets), ([], []))

    def test_the_led_case_starts_the_led_mode(self):
        def led(o):
            match = led_match()
            match["token"] = o["token"]
            o.clear()
            o.update(match)
        case = self.case(dict(name="sa-led", bg="sa", mode="led"), change=led)
        self.assertIn(f"dojo sota start {self.client.token} 15 led sa", self.client.commands)
        self.assertTrue(case["ok"], case["problems"])
        self.assertEqual(self.sets, [])

    def test_polls_are_capped_by_count_as_well_as_time(self):
        """R1: a clock that never moves still ends the observation, after DEADLINE_S / 0.5 s polls plus a margin."""
        with self.assertRaisesRegex(WorldError, "deadline exceeded"):
            self.case(dict(name="sa-normal-1", bg="sa", mode="normal"), states=["running"],
                      deadlines=dict(sota.DEADLINE_S, sa=5), clock=frozen())
        polls = self.client.commands.count("dojo sota status")
        self.assertEqual(polls, sota.max_polls(5, sota.POLL_S))
        self.assertEqual(sota.max_polls(5, sota.POLL_S), 10 + sota.POLL_MARGIN)
        self.assertEqual(self.client.commands[-1], "dojo sota abort")

    def test_a_deadline_already_past_is_a_deadline_not_a_crash(self):
        """R3: no poll at all leaves no observation, and that is the deadline's error, never a NameError."""
        times = iter([0.0] + [10.0 ** 9] * 10)
        with self.assertRaisesRegex(WorldError, "deadline exceeded"):
            self.case(dict(name="sa-normal-1", bg="sa", mode="normal"), clock=lambda: next(times))
        self.assertNotIn("dojo sota status", self.client.commands)
        self.assertEqual(self.client.commands[-1], "dojo sota abort")

    def test_the_trace_keeps_every_tenth_poll_each_change_and_the_end(self):
        """R2: one full observation every 0.5 s made tens of MB a case; now about one line in ten."""
        case = self.case(dict(name="sa-normal-1", bg="sa", mode="normal"), states=["running"] * 25 + ["done"])
        self.assertTrue(case["ok"], case["problems"])
        lines = [json.loads(line) for line in (self.out / "sa-normal-1.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([line["state"] for line in lines], ["running", "running", "running", "done"])
        self.assertEqual(self.client.commands.count("dojo sota status"), 26)

    def test_fixture_preparation_polls_are_capped_too(self):
        """R1 for the one-time `dojo sota prepare` loop."""
        client = FakeRa(states=["preparing"])
        checkpoint = SimpleNamespace(restore=lambda: None, save=lambda receipt: None, digest=lambda receipt: "d",
                                     receipt=None)
        with patch.object(sota, "FixtureCheckpoint", return_value=checkpoint), patch.object(sota.world, "start"), \
                patch.object(sota.world, "stop"), patch.object(sota.world, "ra", return_value=client), \
                patch.object(sota.time, "sleep"), patch.object(sota.time, "monotonic", side_effect=frozen()):
            with self.assertRaisesRegex(WorldError, "timed out"):
                sota.prepare_fixture(SimpleNamespace(), log=lambda *_: None)
        self.assertEqual(client.commands.count("dojo sota status"), sota.max_polls(sota.PREPARE_S, 1))
        self.assertEqual(client.commands[-1], "dojo sota abort")


class SotaCliTest(unittest.TestCase):
    def test_the_command_and_its_switches(self):
        parser = argparse.ArgumentParser()
        cli.add_parser(parser.add_subparsers(dest="command"))
        args = parser.parse_args(["realm", "--layout", "L", "sota-acceptance", "--size", "7", "--matches", "0",
                                  "--no-negative", "--no-ab-baseline", "--probe", "--no-switch-control", "--no-led"])
        self.assertEqual((args.realm_command, args.size, args.matches, args.no_negative, args.no_ab_baseline,
                          args.probe, args.no_switch_control, args.no_led),
                         ("sota-acceptance", 7, 0, True, True, True, True, True))
        defaults = parser.parse_args(["realm", "--layout", "L", "sota-acceptance"])
        self.assertEqual((defaults.size, defaults.matches, defaults.no_negative, defaults.no_ab_baseline,
                          defaults.probe, defaults.no_switch_control, defaults.no_led),
                         (15, 3, False, False, False, False, False))
        with self.assertRaises(SystemExit), patch("sys.stderr"):
            parser.parse_args(["realm", "--layout", "L", "sota-acceptance", "--size", "10"])

    def test_the_training_realm_records_battleground_statistics(self):
        from leeroy_dojo.realm import conf
        rules = conf.load_rules(REPO / "scripts" / "dojo" / "training-rules.json")["worldserver.conf"]
        self.assertEqual(rules.training["Battleground.StoreStatistics.Enable"], "1")


if __name__ == "__main__":
    unittest.main()
