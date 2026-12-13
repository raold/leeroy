// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "LeeroyPvpStandingPolicy.h"
#include "TestHarness.h"
#include <cmath>
#include <cstring>
#include <limits>
using namespace Leeroy::PvpStanding;
namespace
{
std::vector<Entry> Faction(std::uint32_t n, std::uint8_t team, std::uint32_t firstGuid = 1)
{
    std::vector<Entry> out;
    for (std::uint32_t i = 0; i < n; ++i)
        out.push_back({firstGuid + i, team, double(n - i) * 10.0, 20});
    return out;
}
std::uint32_t CountAtLeast(std::unordered_map<std::uint32_t, std::uint8_t> const& r, int rank)
{
    std::uint32_t c = 0;
    for (auto const& kv : r)
        c += kv.second >= rank;
    return c;
}
std::uint32_t CountExactly(std::unordered_map<std::uint32_t, std::uint8_t> const& r, int rank)
{
    std::uint32_t c = 0;
    for (auto const& kv : r)
        c += kv.second == rank;
    return c;
}
std::uint8_t R(int v) { return std::uint8_t(v); }
bool SameBits(double a, double b)
{
    return std::memcmp(&a, &b, sizeof a) == 0;
}
}

LEEROY_TEST(PvpStanding_CutoffTableValuesAndIntegerUnitsAgree)
{
    CHECK_EQ(kBracketCutoff.size(), std::size_t(14));
    CHECK(kBracketCutoff[0] == 1.0);
    CHECK(kBracketCutoff[1] == 0.845);
    CHECK(kBracketCutoff[2] == 0.697);
    CHECK(kBracketCutoff[3] == 0.566);
    CHECK(kBracketCutoff[4] == 0.436);
    CHECK(kBracketCutoff[5] == 0.327);
    CHECK(kBracketCutoff[6] == 0.228);
    CHECK(kBracketCutoff[7] == 0.159);
    CHECK(kBracketCutoff[8] == 0.10);
    CHECK(kBracketCutoff[9] == 0.06);
    CHECK(kBracketCutoff[10] == 0.035);
    CHECK(kBracketCutoff[11] == 0.02);
    CHECK(kBracketCutoff[12] == 0.008);
    CHECK(kBracketCutoff[13] == 0.003);
    for (std::size_t i = 0; i < 14; ++i)
        CHECK_EQ(kBracketCutoffUnits[i], std::uint32_t(std::llround(kBracketCutoff[i] * 10000.0)));
}

LEEROY_TEST(PvpStanding_ThousandDistinctHonorMatchesCutoffs)
{
    auto const ranks = AssignRanks(Faction(1000, 0), 15);
    CHECK_EQ(ranks.size(), std::size_t(1000));
    CHECK_EQ(CountExactly(ranks, 14), 3u);
    CHECK_EQ(CountExactly(ranks, 13), 5u);
    CHECK_EQ(CountAtLeast(ranks, 13), 8u);
    CHECK_EQ(CountAtLeast(ranks, 12), 20u);
    CHECK_EQ(CountAtLeast(ranks, 11), 35u);
    CHECK_EQ(CountAtLeast(ranks, 10), 60u);
    CHECK_EQ(CountAtLeast(ranks, 9), 100u);
    CHECK_EQ(CountAtLeast(ranks, 8), 159u);
    CHECK_EQ(CountAtLeast(ranks, 7), 228u);
    CHECK_EQ(CountAtLeast(ranks, 6), 327u);
    CHECK_EQ(CountAtLeast(ranks, 5), 436u);
    CHECK_EQ(CountAtLeast(ranks, 4), 566u);
    CHECK_EQ(CountAtLeast(ranks, 3), 697u);
    CHECK_EQ(CountAtLeast(ranks, 2), 845u);
    CHECK_EQ(CountAtLeast(ranks, 1), 1000u);
    CHECK_EQ(ranks.at(1), R(14));
    CHECK_EQ(ranks.at(3), R(14));
    CHECK_EQ(ranks.at(4), R(13));
    CHECK_EQ(ranks.at(1000), R(1));
}

LEEROY_TEST(PvpStanding_TiesAtTheTopEdgeShareTheBetterRank)
{
    // Positions 3 and 4 tie (3 is the last rank 14 slot), so both take rank 14.
    std::vector<Entry> e = Faction(1000, 0);
    e[3].honor = e[2].honor;
    auto const ranks = AssignRanks(e, 15);
    CHECK_EQ(ranks.at(e[2].guid), R(14));
    CHECK_EQ(ranks.at(e[3].guid), R(14));
    CHECK_EQ(ranks.at(e[4].guid), R(13));
    // A tie that starts past the edge stays past it.
    std::vector<Entry> f = Faction(1000, 0);
    f[4].honor = f[3].honor;
    auto const r2 = AssignRanks(f, 15);
    CHECK_EQ(r2.at(f[3].guid), R(13));
    CHECK_EQ(r2.at(f[4].guid), R(13));
}

LEEROY_TEST(PvpStanding_MinimumKillsAndZeroHonorAreUnranked)
{
    std::vector<Entry> e = {{1, 0, 100.0, 14}, {2, 0, 100.0, 15}, {3, 0, 0.0, 50}, {4, 0, 50.0, 0}};
    auto const ranks = AssignRanks(e, 15);
    CHECK_EQ(ranks.size(), std::size_t(4));
    CHECK_EQ(ranks.at(1), R(0));
    CHECK_EQ(ranks.at(2), R(1));
    CHECK_EQ(ranks.at(3), R(0));
    CHECK_EQ(ranks.at(4), R(0));
    // The ineligible do not count toward the faction size.
    std::vector<Entry> g = Faction(10, 0);
    g.push_back({500, 0, 1000.0, 3});
    auto const r = AssignRanks(g, 15);
    CHECK_EQ(r.at(1), R(9));
    CHECK_EQ(r.at(500), R(0));
}

LEEROY_TEST(PvpStanding_TeamsAreRankedIndependently)
{
    std::vector<Entry> e = Faction(1000, 0, 1);
    auto h = Faction(10, 1, 5000);
    e.insert(e.end(), h.begin(), h.end());
    auto const ranks = AssignRanks(e, 15);
    CHECK_EQ(CountExactly(ranks, 14), 3u);
    CHECK_EQ(ranks.at(1), R(14));
    CHECK_EQ(ranks.at(5000), R(9));
    CHECK_EQ(ranks.at(5001), R(7));
    CHECK_EQ(ranks.at(5009), R(1));
}

LEEROY_TEST(PvpStanding_LoneCharacterIsRankOne)
{
    auto const ranks = AssignRanks({{7, 1, 5.0, 15}}, 15);
    CHECK_EQ(ranks.at(7), R(1));
}

LEEROY_TEST(PvpStanding_TenCharactersBestIsRankNineExactly)
{
    auto const ranks = AssignRanks(Faction(10, 0), 15);
    CHECK_EQ(ranks.at(1), R(9)); // 1/10 = 0.1 <= 0.10 exactly, with no floating epsilon
    CHECK_EQ(ranks.at(2), R(7)); // 2/10 = 0.2 <= 0.228
    CHECK_EQ(ranks.at(10), R(1));
    CHECK_EQ(CountExactly(ranks, 14), 0u);
}

LEEROY_TEST(PvpStanding_ExactBoundariesAtOtherSizes)
{
    // 200 eligible: the best is 0.005, past 0.3%, so rank 13 (0.008).
    auto const r200 = AssignRanks(Faction(200, 0), 15);
    CHECK_EQ(r200.at(1), R(13));
    // 1250 eligible: 0.008 * 1250 = 10 exactly, so position 10 is rank 13 and 11 is rank 12.
    auto const r = AssignRanks(Faction(1250, 0), 15);
    CHECK_EQ(r.at(3), R(14));
    CHECK_EQ(r.at(4), R(13)); // 4/1250 = 0.0032 > 0.003
    CHECK_EQ(r.at(10), R(13));
    CHECK_EQ(r.at(11), R(12));
}

LEEROY_TEST(PvpStanding_EmptyAndNoEligibleGiveZeros)
{
    CHECK(AssignRanks({}, 15).empty());
    auto const ranks = AssignRanks({{1, 0, 0.0, 99}, {2, 1, 5.0, 1}}, 15);
    CHECK_EQ(ranks.size(), std::size_t(2));
    CHECK_EQ(ranks.at(1), R(0));
    CHECK_EQ(ranks.at(2), R(0));
}

LEEROY_TEST(PvpStanding_TitleLifetimeByteAndChosenTitle)
{
    CHECK_EQ(TitleId(0, 0), 0u);
    CHECK_EQ(TitleId(0, 1), 0u);
    CHECK_EQ(TitleId(1, 0), 1u);
    CHECK_EQ(TitleId(14, 0), 14u);
    CHECK_EQ(TitleId(1, 1), 15u);
    CHECK_EQ(TitleId(14, 1), 28u);
    CHECK_EQ(LifetimeRankByte(0), R(0));
    CHECK_EQ(LifetimeRankByte(1), R(5));
    CHECK_EQ(LifetimeRankByte(14), R(18));
    CHECK_EQ(Highest(5, 3), R(5));
    CHECK_EQ(Highest(3, 5), R(5));
    CHECK_EQ(Highest(0, 0), R(0));
    CHECK_EQ(ChosenTitleAfter(3, 7, 0), 7u);
    CHECK_EQ(ChosenTitleAfter(14, 2, 0), 2u);
    CHECK_EQ(ChosenTitleAfter(15, 4, 1), 18u);
    CHECK_EQ(ChosenTitleAfter(28, 0, 1), 0u);
    CHECK_EQ(ChosenTitleAfter(9, 0, 0), 0u);
    CHECK_EQ(ChosenTitleAfter(0, 5, 0), 0u);
    CHECK_EQ(ChosenTitleAfter(29, 5, 0), 29u);
    CHECK_EQ(ChosenTitleAfter(42, 5, 1), 42u);
}

LEEROY_TEST(PvpStanding_DayKeyAcrossResetHourAndMidnight)
{
    std::int64_t const day = 20000LL * 86400;
    CHECK_EQ(DayKeyFromLocalSeconds(day + 3 * 3600 + 59 * 60, 4), 19999u);
    CHECK_EQ(DayKeyFromLocalSeconds(day + 4 * 3600, 4), 20000u);
    CHECK_EQ(DayKeyFromLocalSeconds(day + 23 * 3600 + 59 * 60, 4), 20000u);
    CHECK_EQ(DayKeyFromLocalSeconds(day + 86400 + 3 * 3600, 4), 20000u);
    CHECK_EQ(DayKeyFromLocalSeconds(day + 86400 + 4 * 3600, 4), 20001u);
    CHECK_EQ(DayKeyFromLocalSeconds(day - 1, 0), 19999u);
    CHECK_EQ(DayKeyFromLocalSeconds(day, 0), 20000u);
    CHECK_EQ(DayKeyFromLocalSeconds(-5, 0), 0u);
    // The zone-aware form stays within a day of the UTC count and advances with time.
    std::int64_t const t = 1790000000;
    std::int64_t const utc = t / 86400;
    CHECK(std::int64_t(DayKey(t, 0)) + 1 >= utc && std::int64_t(DayKey(t, 0)) <= utc + 1);
    CHECK(DayKey(t + 86400 * 3, 4) >= DayKey(t, 4) + 2);
}

LEEROY_TEST(PvpStanding_InWindowEdges)
{
    CHECK(InWindow(100, 100, 7));
    CHECK(InWindow(94, 100, 7));
    CHECK(!InWindow(93, 100, 7));
    CHECK(!InWindow(101, 100, 7));
    CHECK(!InWindow(100, 100, 0));
    CHECK(InWindow(0, 3, 7));
    CHECK(InWindow(100, 100, 1));
    CHECK(!InWindow(99, 100, 1));
}

LEEROY_TEST(PvpStanding_BotHonorPercentIsClampedToOneThroughHundred)
{
    static_assert(kDefaultBotHonorPercent == 33);
    CHECK_EQ(ClampBotHonorPercent(0), 1u);
    CHECK_EQ(ClampBotHonorPercent(1), 1u);
    CHECK_EQ(ClampBotHonorPercent(33), 33u);
    CHECK_EQ(ClampBotHonorPercent(99), 99u);
    CHECK_EQ(ClampBotHonorPercent(100), 100u);
    CHECK_EQ(ClampBotHonorPercent(101), 100u);
    CHECK_EQ(ClampBotHonorPercent(std::numeric_limits<std::uint32_t>::max()), 100u);
}

LEEROY_TEST(PvpStanding_CountedHonorScalesOnlyBotAccounts)
{
    CHECK(CountedHonor(698845.0, true, 33) == 698845 * 33 / 100.0);
    CHECK(CountedHonor(698845.0, true, 33) < 242066.0);
    CHECK(CountedHonor(698845.0, false, 33) == 698845.0);
    CHECK(CountedHonor(242066.0, false, 33) == 242066.0);
    CHECK(CountedHonor(1000.0, true, 50) == 500.0);
    CHECK(CountedHonor(0.0, true, 33) == 0.0);
    CHECK(CountedHonor(1.0, true, 1) > 0.0); // a positive honor stays positive: eligibility never changes
    // An invalid percent counts as its clamp.
    CHECK(CountedHonor(1000.0, true, 0) == CountedHonor(1000.0, true, 1));
    CHECK(CountedHonor(1000.0, true, 0) == 10.0);
    CHECK(CountedHonor(1000.0, true, 101) == 1000.0);
    CHECK(CountedHonor(1000.0, true, std::numeric_limits<std::uint32_t>::max()) == 1000.0);
}

LEEROY_TEST(PvpStanding_CountedHonorAtHundredIsTheHonorBitForBit)
{
    double const values[] = {0.0, -0.0, 0.1, 1.0, 242066.0, 698845.0, 123456.789, 1e300,
        std::numeric_limits<double>::denorm_min(), std::numeric_limits<double>::max(),
        std::numeric_limits<double>::infinity(), std::numeric_limits<double>::quiet_NaN()};
    for (double honor : values)
    {
        CHECK(SameBits(CountedHonor(honor, true, 100), honor));
        CHECK(SameBits(CountedHonor(honor, false, 100), honor));
        CHECK(SameBits(CountedHonor(honor, false, 33), honor));
        CHECK(SameBits(CountedHonor(honor, false, 0), honor));
    }
}
