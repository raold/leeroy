// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Throne of the Tides observer's pure parts: its lines (the shared fixture tests/fixtures/tott_lines.jsonl, which
// dojo/tests/test_tott_lines_golden.py reads back through the judge) and the run each map 643 instance keeps.

#include "DojoTott.h"
#include "TestHarness.h"

#include <nlohmann/json.hpp>

#include <fstream>
#include <string>
#include <vector>

using namespace Dojo::Tott;

namespace
{
std::vector<nlohmann::json> LoadTottCases()
{
    std::ifstream in(std::string(DOJO_TEST_FIXTURES) + "/tott_lines.jsonl", std::ios::binary);
    std::vector<nlohmann::json> cases;
    std::string line;
    while (std::getline(in, line))
        if (!line.empty())
            cases.push_back(nlohmann::json::parse(line));
    return cases;
}

Boss TottBossOf(nlohmann::json const& value)
{
    std::optional<Boss> boss = BossFromName(value.get<std::string>());
    CHECK(boss.has_value());
    return boss.value_or(Boss::Nazjar);
}

std::string TottFormat(nlohmann::json const& c)
{
    std::string const kind = c.at("kind").get<std::string>();
    nlohmann::json const& f = c.at("fields");
    if (kind == "fight")
        return FormatFight({ TottBossOf(f.at("boss")), f.at("pull").get<uint32_t>(), f.at("result") == "kill",
                             f.at("ms").get<uint64_t>(), f.at("tank_loss_pct_s").get<double>() });
    if (kind == "neptulon")
        return FormatNeptulon(f.at("pull").get<uint32_t>(), f.at("result") == "kill", f.at("min_pct").get<uint32_t>());
    if (kind == "mech")
    {
        Mech mech;
        for (std::size_t i = 0; i < MechNames.size(); ++i)
        {
            MechId const id = static_cast<MechId>(i);
            if (IsRate(id))
                mech.SetRate(id, f.at(MechNames[i]).get<double>());
            else
                mech.values[i] = f.at(MechNames[i]).get<uint32_t>();
        }
        return FormatMech(f.at("instance").get<uint32_t>(), mech);
    }
    if (kind == "flat")
        return FormatFlat(f.at("spell").get<uint32_t>(), f.at("amount").get<int32_t>());
    if (kind == "xp")
        return FormatXpStim(f.at("level").get<uint32_t>(), f.at("gained").get<uint32_t>(),
                            f.at("needed").get<uint32_t>());
    return "unknown kind " + kind;
}
}  // namespace

DOJO_TEST(TottLinesMatchTheSharedFixture)
{
    std::vector<nlohmann::json> const cases = LoadTottCases();
    CHECK_EQ(cases.size(), std::size_t(9));
    for (nlohmann::json const& c : cases)
        CHECK_EQ(TottFormat(c), c.at("line").get<std::string>());
}

DOJO_TEST(TottBossNamesRoundTrip)
{
    for (Boss boss : { Boss::Nazjar, Boss::Ulthok, Boss::Ghursha, Boss::Ozumat })
        CHECK(BossFromName(BossName(boss)) == boss);
    CHECK(!BossFromName("romogg").has_value());
    CHECK(!BossFromName("").has_value());
}

DOJO_TEST(TottMechRatesAreWrittenAsRates)
{
    Mech mech;
    mech.SetRate(MechId::AbsorbHealPct, -1.0);  // nothing measurable: the judge reads "invalid" as no data
    mech.SetRate(MechId::OzumatReach, 80.004);
    std::string const line = FormatMech(5, mech);
    CHECK(line.find(" absorb_heal_pct=invalid ") != std::string::npos);
    CHECK(line.find(" ozumat_reach=80.00 ") != std::string::npos);
    CHECK(IsRate(MechId::AbsorbHealPct) && IsRate(MechId::OzumatReach) && !IsRate(MechId::DoneMask));
}
