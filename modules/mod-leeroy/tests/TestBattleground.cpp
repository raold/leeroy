// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
// perception_protocol.jsonl is shared with the mind's suite (mind/tests/test_protocol_perception.py), which parses
// every row; here each row the build encodes is its encoder's exact output.
#include "LeeroyBattleground.h"
#include "LeeroyProtocol.h"
#include "TestHarness.h"
#include <nlohmann/json.hpp>
#include <cstdint>
#include <fstream>
#include <limits>
#include <optional>
#include <set>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

using namespace Leeroy::Battleground;
using json = nlohmann::json;

namespace
{
constexpr std::int64_t kTs = 1700000000000;

std::vector<json> Rows()
{
    std::ifstream file(LEEROY_TEST_FIXTURES "/perception_protocol.jsonl");
    if (!file)
        throw std::runtime_error("cannot open the perception fixture");
    std::vector<json> rows;
    for (std::string line; std::getline(file, line);)
        if (!line.empty())
            rows.push_back(json::parse(line));
    return rows;
}

json Msg(std::string const& name)
{
    for (auto const& row : Rows())
        if (row.at("name").get<std::string>() == name)
            return row.at("msg");
    throw std::runtime_error("missing perception fixture row " + name);
}

ScoreRow Row(std::uint32_t guid, std::uint32_t kb, std::uint32_t hk, std::uint32_t deaths, std::uint32_t honor,
    std::uint32_t damage, std::uint32_t healing, std::vector<std::uint32_t> objectives)
{
    ScoreRow row;
    row.guid = guid;
    row.team = kHorde;
    row.killingBlows = kb;
    row.honorableKills = hk;
    row.deaths = deaths;
    row.bonusHonor = honor;
    row.damageDone = damage;
    row.healingDone = healing;
    row.objectives = std::move(objectives);
    return row;
}

Snapshot Update()
{
    Snapshot s;
    s.instanceId = 9;
    s.bgType = 3;
    s.mapId = 529;
    s.elapsedMs = 252000;
    s.allianceScore = 430;
    s.hordeScore = 1210;
    s.rows = {Row(1, 2, 9, 0, 120, 51000, 3000, {1, 0})};
    return s;
}

Snapshot Final()
{
    Snapshot s;
    s.instanceId = 9;
    s.bgType = 3;
    s.mapId = 529;
    s.elapsedMs = 298000;
    s.allianceScore = 0;
    s.hordeScore = 1600;
    s.rows = {Row(1, 3, 12, 0, 180, 64000, 3500, {2, 1}), Row(101, 31, 40, 1, 260, 412000, 0, {0, 3})};
    return s;
}
}

LEEROY_TEST(Battleground_EncodeShapesMatchFixture)
{
    CHECK(json::parse(EncodeStart(kTs, 9, 3, 529)) == Msg("bg_start"));
    CHECK(json::parse(EncodeJoin(kTs, 9, 3, 101, kHorde)) == Msg("bg_join"));
    CHECK(json::parse(EncodeLeave(kTs, 9, 101)) == Msg("bg_leave"));
    CHECK(json::parse(EncodeUpdate(kTs, Update())) == Msg("bg_update"));
    CHECK(json::parse(EncodeScore(kTs, Final(), Leeroy::BgWinner::Horde)) == Msg("bg_score"));
    for (std::string const& line : {EncodeStart(kTs, 9, 3, 529), EncodeUpdate(kTs, Update()),
        EncodeScore(kTs, Final(), Leeroy::BgWinner::Horde)})
        CHECK(line.find('\n') == std::string::npos);
}

LEEROY_TEST(Battleground_TeamScoresTheCoreKeepsApartAreUnknown)
{
    // Only Warsong Gulch, Arathi Basin and Eye of the Storm fill GetTeamScore. Alterac Valley, Strand of the Ancients,
    // Isle of Conquest and Slavery Valley (31) keep theirs apart, and a type nobody listed is unknown too: -1, not 0.
    Snapshot av;
    av.instanceId = 12;
    av.bgType = 1;
    av.mapId = 30;
    av.elapsedMs = 1500000;
    av.rows = {Row(101, 4, 30, 2, 310, 220000, 15000, {1, 0, 2, 0, 0})};
    CHECK(json::parse(EncodeScore(kTs, av, Leeroy::BgWinner::Alliance)) == Msg("bg_score_av_unknown_scores"));
    for (std::uint32_t type : {1u, 9u, 30u, 31u, 0u, 32u, 99u, std::numeric_limits<std::uint32_t>::max()})
    {
        CHECK(!TeamScoresKnown(type));
        Snapshot s = Final();
        s.bgType = type;
        s.allianceScore = 5;
        auto const update = json::parse(EncodeUpdate(kTs, s));
        CHECK_EQ(update["alliance"], -1); CHECK_EQ(update["horde"], -1);
    }
    for (std::uint32_t type : {2u, 3u, 7u})
    {
        CHECK(TeamScoresKnown(type));
        Snapshot s = Final();
        s.bgType = type;
        CHECK_EQ(json::parse(EncodeScore(kTs, s, Leeroy::BgWinner::Horde))["horde"], 1600);
    }
}

LEEROY_TEST(Battleground_EveryFixtureRowIsCheckedOrAnOlderNative)
{
    std::set<std::string> names;
    for (auto const& row : Rows())
    {
        names.insert(row.at("name").get<std::string>());
        CHECK_EQ(row.at("kind").get<std::string>(), "event");
        CHECK(row.at("valid").get<bool>());
        CHECK_EQ(row.at("msg").at("v").get<int>(), Leeroy::kProtocolVersion);
    }
    // zone_older_native is a zone line from a build before the map: only the mind reads it.
    CHECK(names == std::set<std::string>({"bg_start", "bg_join", "bg_leave", "bg_update", "bg_score",
        "bg_score_av_unknown_scores", "zone_with_map", "zone_older_native", "owner_flag", "owner_flag_no_name"}));
}

LEEROY_TEST(Battleground_TeamsAndWinnersAreNamed)
{
    CHECK_EQ(json::parse(EncodeJoin(kTs, 9, 3, 101, kAlliance))["team"], "alliance");
    CHECK_EQ(json::parse(EncodeJoin(kTs, 9, 3, 101, 7))["team"], "none");
    CHECK_EQ(json::parse(EncodeScore(kTs, Final(), Leeroy::BgWinner::Alliance))["winner"], "alliance");
    CHECK_EQ(json::parse(EncodeScore(kTs, Final(), Leeroy::BgWinner::None))["winner"], "none");
    Snapshot none = Final();
    none.rows.clear();
    auto const empty = json::parse(EncodeScore(kTs, none, Leeroy::BgWinner::Horde));
    CHECK(empty["rows"].is_array() && empty["rows"].empty());
    none.rows = {Row(101, 0, 0, 0, 0, 0, 0, {})};
    auto const bare = json::parse(EncodeUpdate(kTs, none))["rows"][0];
    CHECK(bare["objectives"].is_array() && bare["objectives"].empty());
}

LEEROY_TEST(Battleground_AFullScoreFitsOneBridgeLine)
{
    Snapshot s = Final();
    constexpr std::uint32_t top = std::numeric_limits<std::uint32_t>::max();
    s.instanceId = s.bgType = s.mapId = s.elapsedMs = s.allianceScore = s.hordeScore = top;
    s.rows.clear();
    for (std::uint32_t i = 0; i < 80; ++i)
        s.rows.push_back(Row(top - i, top, top, top, top, top, top, {top, top, top, top, top}));
    std::string const line = EncodeScore(std::numeric_limits<std::int64_t>::max(), s, Leeroy::BgWinner::Alliance);
    CHECK(line.size() < Leeroy::kMaxLineBytes);
    CHECK(EncodeUpdate(std::numeric_limits<std::int64_t>::max(), s).size() < Leeroy::kMaxLineBytes);
}

LEEROY_TEST(Battleground_ThrottleWaitsForPeriodAndChange)
{
    UpdateThrottle throttle(5000);
    std::uint64_t const f1 = 11, f2 = 22;
    CHECK(throttle.Due(9, 0, f1));
    CHECK(!throttle.Due(9, 4999, f2));   // the period has not passed
    CHECK(!throttle.Due(9, 5000, f1));   // unchanged
    CHECK(throttle.Due(9, 5000, f2));
    CHECK(!throttle.Due(9, 9999, 33));   // the period runs from the last one sent
    CHECK(!throttle.Due(9, 5001, f1));
    throttle.Forget(9);
    CHECK(throttle.Due(9, 5001, f2));
    CHECK(throttle.Due(10, 5001, f2));   // each instance on its own
    CHECK(!throttle.Due(10, 5002, f1));
}

LEEROY_TEST(Battleground_AQuietMatchStillSendsOnceAMinute)
{
    UpdateThrottle throttle(5000);
    CHECK(throttle.Due(9, 0, 1));
    CHECK(!throttle.Due(9, 59999, 1));   // unchanged for 59 s: nothing
    CHECK(throttle.Due(9, kKeepaliveMs, 1));   // unchanged for 60 s: sent anyway
    CHECK(!throttle.Due(9, kKeepaliveMs + 4999, 2));
    CHECK(!throttle.Due(9, 2 * kKeepaliveMs - 1, 1));
    CHECK(throttle.Due(9, 2 * kKeepaliveMs, 1));
    UpdateThrottle slowest(kMaxUpdateMs);
    CHECK(slowest.Due(9, 0, 1));
    CHECK(!slowest.Due(9, kKeepaliveMs - 1, 2));
    CHECK(slowest.Due(9, kKeepaliveMs, 1));
}

LEEROY_TEST(Battleground_ThrottlePeriodFollowsTheConfig)
{
    UpdateThrottle throttle(5000);
    CHECK(throttle.Due(9, 0, 1));
    throttle.SetPeriod(1000);
    CHECK(!throttle.Due(9, 999, 2));
    CHECK(throttle.Due(9, 1000, 2));
    throttle.SetPeriod(60000);
    CHECK(!throttle.Due(9, 59999, 3));
    CHECK(throttle.Due(9, 61000, 3));
}

LEEROY_TEST(Battleground_PublishesOnlyWhileItHoldsATrackedPlayer)
{
    Attendance seen;
    CHECK(seen.Empty());
    CHECK(!seen.Holds(9));
    CHECK(seen.Join(9, 101));
    CHECK(!seen.Join(9, 101));             // a second AddPlayer of the same player: no second bg_join
    CHECK(seen.Join(9, 1));
    CHECK(seen.Holds(9) && !seen.Holds(10) && !seen.Empty());
    CHECK(!seen.Leave(9, 102));            // nobody it held: no bg_leave
    CHECK(!seen.Leave(10, 101));
    CHECK(seen.Leave(9, 101));
    CHECK(seen.Holds(9));
    CHECK(seen.Leave(9, 1));
    CHECK(!seen.Holds(9) && seen.Empty());   // its last tracked player left: it publishes nothing more
    CHECK(seen.Join(9, 1));
    CHECK(seen.Join(10, 101));
    CHECK(seen.End(9));
    CHECK(!seen.Holds(9) && seen.Holds(10));
    CHECK(!seen.Leave(9, 1));              // leaving after the end: nothing
    CHECK(!seen.End(9));
    CHECK(seen.End(10) && seen.Empty());
}

LEEROY_TEST(Battleground_FingerprintIgnoresElapsed)
{
    Snapshot const a = Final();
    Snapshot b = a;
    b.elapsedMs += 5000;
    CHECK_EQ(Fingerprint(a), Fingerprint(b));
    auto differs = [&a](auto change)
    {
        Snapshot c = a;
        change(c);
        return Fingerprint(c) != Fingerprint(a);
    };
    CHECK(differs([](Snapshot& c) { c.rows[0].guid = 7; }));
    CHECK(differs([](Snapshot& c) { c.rows[0].killingBlows += 1; }));
    CHECK(differs([](Snapshot& c) { c.rows[1].healingDone += 1; }));
    CHECK(differs([](Snapshot& c) { c.rows[0].team = kAlliance; }));
    CHECK(differs([](Snapshot& c) { c.rows[0].objectives = {1, 2}; }));      // swapped places
    CHECK(differs([](Snapshot& c) { c.rows[1].objectives.push_back(0); }));   // one more objective
    CHECK(differs([](Snapshot& c) { c.allianceScore += 10; }));
    CHECK(differs([](Snapshot& c) { c.hordeScore += 10; }));
    CHECK(differs([](Snapshot& c) { c.rows.pop_back(); }));
    CHECK(differs([](Snapshot& c) { std::swap(c.rows[0], c.rows[1]); }));
}

LEEROY_TEST(Protocol_ZoneCarriesMap)
{
    CHECK(json::parse(Leeroy::EncodeZone(kTs, 101, 3358, "Arathi Basin", 529)) == Msg("zone_with_map"));
    auto const z = json::parse(Leeroy::EncodeZone(1, 7, 4395, "", 571));
    CHECK_EQ(z["map"], 571); CHECK_EQ(z["zone_id"], 4395); CHECK_EQ(z["zone_name"], "");
}

LEEROY_TEST(Protocol_OwnerFlagShape)
{
    CHECK(json::parse(Leeroy::EncodeOwnerFlag(kTs, 101)) == Msg("owner_flag"));
    CHECK(json::parse(Leeroy::EncodeOwnerFlag(kTs, 0)) == Msg("owner_flag_no_name"));
}

LEEROY_TEST(OwnerFlag_ParseArgs)
{
    CHECK(ParseBotMomentArgs("") == std::optional<std::string>(""));
    CHECK(ParseBotMomentArgs("   ") == std::optional<std::string>(""));
    CHECK(ParseBotMomentArgs(" Qanyu ") == std::optional<std::string>("Qanyu"));
    CHECK(ParseBotMomentArgs("\tQanyu\t") == std::optional<std::string>("Qanyu"));
    CHECK(ParseBotMomentArgs("Qanyu") == std::optional<std::string>("Qanyu"));
    CHECK(!ParseBotMomentArgs("two words"));
    CHECK(!ParseBotMomentArgs(" Qanyu  now "));
}
