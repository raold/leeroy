// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The R8 capture's pure parts (DojoTottDiag.h): its start command, its three lines (the shared fixture
// tests/fixtures/tott_diag_lines.jsonl, which dojo/tests/test_tott_diag.py parses back), the hold's rule, the
// Enslave windows and the capture's end.

#include "DojoTottDiag.h"
#include "TestHarness.h"

#include <nlohmann/json.hpp>

#include <fstream>
#include <string>
#include <vector>

using namespace Dojo::TottDiag;

namespace
{
std::vector<nlohmann::json> LoadDiagCases()
{
    std::ifstream in(std::string(DOJO_TEST_FIXTURES) + "/tott_diag_lines.jsonl", std::ios::binary);
    std::vector<nlohmann::json> cases;
    std::string line;
    while (std::getline(in, line))
        if (!line.empty())
            cases.push_back(nlohmann::json::parse(line));
    return cases;
}

char CharOf(nlohmann::json const& value)
{
    std::string const text = value.get<std::string>();
    CHECK_EQ(text.size(), std::size_t(1));
    return text.empty() ? '?' : text.front();
}

std::string DiagFormat(nlohmann::json const& c)
{
    std::string const kind = c.at("kind").get<std::string>();
    nlohmann::json const& f = c.at("fields");
    if (kind == "roster")
        return RosterLine({ f.at("bot").get<uint64_t>(), f.at("name").get<std::string>(), CharOf(f.at("role")) });
    if (kind == "party")
        return PartyLine({ f.at("ms").get<uint64_t>(), f.at("enslaved").get<uint64_t>(),
            f.at("charmed").get<int>() != 0, f.at("enslaved_hp").get<double>(), f.at("ghursha_hp").get<double>() });
    BotSample s;
    s.ms = f.at("ms").get<uint64_t>();
    s.bot = f.at("bot").get<uint64_t>();
    s.role = CharOf(f.at("role"));
    s.alive = f.at("alive").get<int>() != 0;
    s.engine = CharOf(f.at("engine"));
    s.ctarget = f.at("ctarget").get<uint64_t>();
    s.victim = f.at("victim").get<uint64_t>();
    s.forced = f.at("forced").get<uint64_t>();
    s.engaged = f.at("engaged").get<int>() != 0;
    s.hostile = f.at("hostile").get<int>() != 0;
    return BotLine(s);
}
}  // namespace

DOJO_TEST(TottDiagLinesMatchTheGoldenFixture)
{
    std::vector<nlohmann::json> const cases = LoadDiagCases();
    CHECK(cases.size() >= 7u);
    for (nlohmann::json const& c : cases)
        CHECK_EQ(DiagFormat(c), c.at("line").get<std::string>());
}

DOJO_TEST(TottDiagStartTakesTheCaseAndAToken)
{
    Parsed const ok = ParseStart("ghursha tottdiag-ghursha-0123abcd");
    CHECK(ok.start.has_value());
    CHECK(ok.start && ok.start->kind == Case::Ghursha);
    CHECK_EQ(ok.start ? ok.start->token : std::string(), std::string("tottdiag-ghursha-0123abcd"));
    CHECK_EQ(std::string(CaseName(Case::Ghursha)), std::string("ghursha"));
    CHECK_EQ(ParseStart("").refusal, std::string("unknown_case"));
    CHECK_EQ(ParseStart("ozumat tok").refusal, std::string("unknown_case"));
    CHECK_EQ(ParseStart("ghursha").refusal, std::string("invalid_token"));
    CHECK_EQ(ParseStart("ghursha Bad_Token").refusal, std::string("invalid_token"));
    CHECK_EQ(ParseStart("ghursha tok 4").refusal, std::string("invalid_arguments"));
    CHECK(!ParseStart("ghursha tok 4").start.has_value());
}

DOJO_TEST(TottDiagRolesAndEngineStates)
{
    CHECK_EQ(RoleOf(true, false), 't');
    CHECK_EQ(RoleOf(false, true), 'h');
    CHECK_EQ(RoleOf(false, false), 'd');
    // playerbots' BotState: COMBAT 0, NON_COMBAT 1, DEAD 2, REACTION 3.
    CHECK_EQ(EngineOf(0), 'c');
    CHECK_EQ(EngineOf(1), 'n');
    CHECK_EQ(EngineOf(2), 'd');
    CHECK_EQ(EngineOf(3), 'r');
    CHECK_EQ(EngineOf(4), '?');
}

DOJO_TEST(TottDiagHoldLeavesTheEnslavedAndTheDeadAlone)
{
    CHECK(HoldsWhole(true, false));
    CHECK(!HoldsWhole(true, true));
    CHECK(!HoldsWhole(false, false));
    CHECK(!HoldsWhole(false, true));
}

DOJO_TEST(TottDiagWindowsOpenAndCloseOnTheEnslavedMember)
{
    Windows w;
    w.Sample(0, 0);
    CHECK(!w.Open());
    w.Sample(4103, 10000);
    w.Sample(4103, 10200);
    CHECK(w.Open());
    CHECK_EQ(w.Closed(), 0u);
    w.Sample(0, 10400);
    CHECK(!w.Open());
    CHECK_EQ(w.Closed(), 1u);
    w.Sample(4104, 40000);
    w.Sample(4101, 40200);  // a new member without a free sample between: the first window ends there
    CHECK_EQ(w.Closed(), 2u);
    CHECK(w.Open());
    w.Sample(0, 41000);
    CHECK_EQ(w.Closed(), 3u);
    std::vector<Windows::Window> const& all = w.All();
    CHECK_EQ(all.size(), std::size_t(3));
    if (all.size() == 3)
    {
        CHECK_EQ(all[0].enslaved, uint64_t(4103));
        CHECK_EQ(all[0].fromMs, uint64_t(10000));
        CHECK_EQ(all[0].toMs, uint64_t(10400));
        CHECK_EQ(all[1].enslaved, uint64_t(4104));
        CHECK_EQ(all[1].toMs, uint64_t(40200));
        CHECK_EQ(all[2].enslaved, uint64_t(4101));
        CHECK_EQ(all[2].fromMs, uint64_t(40200));
    }
}

DOJO_TEST(TottDiagEndsAtTheKillTheResetThreeWindowsOrItsWatch)
{
    CHECK(EndOf(true, false, 0, 1000) == Ending::Killed);
    CHECK(EndOf(false, false, 0, 1000) == Ending::Reset);
    CHECK(EndOf(false, true, WindowsWanted, 1000) == Ending::Windows);
    CHECK(EndOf(false, true, 1, WatchMs) == Ending::Deadline);
    CHECK(EndOf(false, true, 2, WatchMs - 1) == Ending::None);
    CHECK_EQ(std::string(EndingName(Ending::Windows)), std::string("windows"));
    CHECK_EQ(std::string(EndingName(Ending::Deadline)), std::string("deadline"));
    static_assert(WindowsWanted == 3 && WatchMs == 120000 && SampleMs == 200, "the design's three windows in 120 s");
}
