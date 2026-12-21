// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The level 90 foundation stimuli's pure parts: their lines (the shared fixture tests/fixtures/found_lines.jsonl, which
// dojo/tests/test_found_lines_golden.py reads back through the judge) and the before and after comparisons.

#include "DojoFound.h"
#include "TestHarness.h"

#include <nlohmann/json.hpp>

#include <fstream>
#include <limits>
#include <string>
#include <vector>

using namespace Dojo::Found;

namespace
{
std::vector<nlohmann::json> LoadCases()
{
    std::ifstream in(std::string(DOJO_TEST_FIXTURES) + "/found_lines.jsonl", std::ios::binary);
    std::vector<nlohmann::json> cases;
    std::string line;
    while (std::getline(in, line))
        if (!line.empty())
            cases.push_back(nlohmann::json::parse(line));
    return cases;
}

LiftSnapshot LiftOf(nlohmann::json const& s)
{
    std::vector<double> const pos = s.at("pos").get<std::vector<double>>();
    return { s.at("level").get<uint32_t>(), s.at("items").get<std::vector<uint64_t>>(),
             s.at("talents").get<std::vector<uint32_t>>(), s.at("guild").get<uint32_t>(), s.at("map").get<uint32_t>(),
             pos.at(0), pos.at(1), pos.at(2) };
}

RegearSnapshot RegearOf(nlohmann::json const& s)
{
    return { s.at("items").get<std::vector<uint64_t>>(), s.at("mail").get<std::vector<uint32_t>>() };
}

std::string Format(nlohmann::json const& c)
{
    std::string const kind = c.at("kind").get<std::string>();
    nlohmann::json const& a = c.at("args");
    if (kind == "regen")
        return FormatRegen(a.at("class").get<uint32_t>(), a.at("level").get<uint32_t>(), a.at("spirit").get<double>(),
                           a.at("intellect").get<double>(), a.at("regen").get<double>(),
                           a.at("interrupted").get<double>(), a.at("interrupt_pct").get<uint32_t>());
    if (kind == "equip")
        return FormatEquip(a.at("level").get<uint32_t>(), a.at("item").get<uint32_t>(), a.at("required").get<uint32_t>(),
                           a.at("error").get<uint32_t>(), a.at("equipped").get<bool>());
    if (kind == "lift")
        return FormatLift(a.at("guid").get<uint32_t>(), a.at("journal").get<bool>(), LiftOf(a.at("before")),
                          LiftOf(a.at("after")));
    if (kind == "regear")
        return FormatRegear(a.at("guid").get<uint32_t>(), a.at("level").get<uint32_t>(), RegearOf(a.at("before")),
                            RegearOf(a.at("after")));
    if (kind == "arena")
        return FormatArena(a.at("level").get<uint32_t>(), a.at("type").get<uint32_t>(), a.at("queued").get<bool>(),
                           a.at("bracket").get<uint32_t>());
    if (kind == "charter")
    {
        std::string const step = a.at("step").get<std::string>();
        CharterStep const which = step == "buy" ? CharterStep::Buy : step == "sign" ? CharterStep::Sign
            : step == "offer" ? CharterStep::Offer : CharterStep::Invite;
        return FormatCharter(which, a.at("bot").get<bool>(), a.at("level").get<uint32_t>(), a.at("effect").get<bool>(),
                             a.at("too_low").get<bool>(), a.at("cap").get<uint32_t>());
    }
    return "unknown kind " + kind;
}
}  // namespace

DOJO_TEST(FoundLinesMatchTheSharedFixture)
{
    std::vector<nlohmann::json> const cases = LoadCases();
    CHECK_EQ(cases.size(), std::size_t(15));
    for (nlohmann::json const& c : cases)
        CHECK_EQ(Format(c), c.at("line").get<std::string>());
}

DOJO_TEST(FoundSameIgnoresOrderButNotContent)
{
    CHECK(SameSet(std::vector<uint64_t>{ 3, 1, 2 }, std::vector<uint64_t>{ 1, 2, 3 }));
    CHECK(!SameSet(std::vector<uint64_t>{ 1, 2 }, std::vector<uint64_t>{ 1, 2, 2 }));
    CHECK(!SameSet(std::vector<uint64_t>{ 1, 2 }, std::vector<uint64_t>{ 1, 3 }));
    CHECK(SameSet(std::vector<uint64_t>{}, std::vector<uint64_t>{}));
}

DOJO_TEST(FoundDecimalsFailClosed)
{
    CHECK_EQ(Decimal6(0.0), std::string("0.000000"));
    CHECK_EQ(Decimal6(1.0000004), std::string("1.000000"));
    CHECK_EQ(Decimal6(1.0000006), std::string("1.000001"));
    CHECK_EQ(Decimal6(-0.000001), std::string("invalid"));
    CHECK_EQ(Decimal6(std::numeric_limits<double>::quiet_NaN()), std::string("invalid"));
    CHECK_EQ(Decimal6(std::numeric_limits<double>::infinity()), std::string("invalid"));
    CHECK_EQ(Decimal6(2e12), std::string("invalid"));
}
