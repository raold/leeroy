// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "LeeroyPvpStandingPolicy.h"
#include "LeeroyPvpStandingService.h"
#include "TestHarness.h"
#include <atomic>
#include <cmath>
#include <cstring>
#include <limits>
#include <set>
#include <thread>
using namespace Leeroy::PvpStanding;
namespace
{
using Ids = std::vector<std::uint32_t>;
std::uint8_t R(int v) { return std::uint8_t(v); }
PlayerRanks Ranks(std::uint8_t team, Ids titles, std::uint32_t chosen, int questsUpTo, std::uint8_t byte)
{
    PlayerRanks p;
    p.team = team;
    for (std::uint32_t id : titles)
        p.knownTitle[id] = true;
    p.chosenTitle = chosen;
    for (int r = 1; r <= questsUpTo; ++r)
        p.rankQuest[r] = true;
    p.lifetimeByte = byte;
    return p;
}
bool Contains(std::string const& text, std::string const& part) { return text.find(part) != std::string::npos; }
}

LEEROY_TEST(PvpStandingService_TeamFromRace)
{
    for (int race : {1, 3, 4, 7, 11})
        CHECK(TeamForRace(R(race)) == std::optional<std::uint8_t>(0));
    for (int race : {2, 5, 6, 8, 10})
        CHECK(TeamForRace(R(race)) == std::optional<std::uint8_t>(1));
    for (int race : {0, 9, 12, 255})
        CHECK(!TeamForRace(R(race)));
}

LEEROY_TEST(PvpStandingApply_PromotionSwapsTheTitleAndRewardsTheNewQuests)
{
    // Alliance Sergeant (3) promoted to Knight (6); she was showing her rank title.
    ApplyPlan const plan = PlanApply(Ranks(0, {3}, 3, 3, 7), 6, 3);
    CHECK_EQ(plan.highest, R(6));
    CHECK_EQ(plan.grantTitle, 6u);
    CHECK(plan.removeTitles == Ids{3});
    CHECK_EQ(plan.chosenTitle, 6u);
    CHECK(plan.setChosen);
    CHECK_EQ(plan.lifetimeByte, R(10));
    CHECK(plan.setLifetimeByte);
    CHECK(plan.rewardQuests == (Ids{66104, 66105, 66106}));
    CHECK(plan.TitlesChange());
}

LEEROY_TEST(PvpStandingApply_DemotionShowsTheLowerTitleButKeepsGearRights)
{
    // Horde Legionnaire (rank 8, title 22) falls to Senior Sergeant (rank 4, title 18).
    ApplyPlan const plan = PlanApply(Ranks(1, {22}, 22, 8, 12), 4, 8);
    CHECK_EQ(plan.highest, R(8));
    CHECK_EQ(plan.grantTitle, 18u);
    CHECK(plan.removeTitles == Ids{22});
    CHECK_EQ(plan.chosenTitle, 18u);
    CHECK_EQ(plan.lifetimeByte, R(12));
    CHECK(!plan.setLifetimeByte);
    CHECK(plan.rewardQuests.empty());
}

LEEROY_TEST(PvpStandingApply_UnrankedLosesEveryRankTitleOfEitherTeam)
{
    ApplyPlan const plan = PlanApply(Ranks(0, {2, 5, 20}, 5, 5, 9), 0, 5);
    CHECK_EQ(plan.grantTitle, 0u);
    CHECK(plan.removeTitles == (Ids{2, 5, 20}));
    CHECK_EQ(plan.chosenTitle, 0u);
    CHECK(plan.setChosen);
    CHECK_EQ(plan.highest, R(5));
    CHECK_EQ(plan.lifetimeByte, R(9));
    CHECK(!plan.setLifetimeByte);
    CHECK(plan.rewardQuests.empty());

    // Never ranked at all: nothing to do, the byte stays 0.
    CHECK(PlanApply(Ranks(1, {}, 0, 0, 0), 0, 0).Empty());
}

LEEROY_TEST(PvpStandingApply_NonPvpChosenTitleIsKept)
{
    // A Horde Grunt showing a non-PvP title (the field's bit index 42, past the rank titles' 1..28).
    ApplyPlan const plan = PlanApply(Ranks(1, {16}, 42, 2, 6), 5, 2);
    CHECK_EQ(plan.grantTitle, 19u);
    CHECK(plan.removeTitles == Ids{16});
    CHECK_EQ(plan.chosenTitle, 42u);
    CHECK(!plan.setChosen);
    CHECK(PlanApply(Ranks(0, {}, 42, 0, 0), 0, 0).chosenTitle == 42u);
    // No title chosen stays none, also when ranked.
    ApplyPlan const none = PlanApply(Ranks(0, {}, 0, 0, 0), 3, 0);
    CHECK_EQ(none.chosenTitle, 0u);
    CHECK(!none.setChosen);
    CHECK_EQ(none.grantTitle, 3u);
}

LEEROY_TEST(PvpStandingApply_FirstApplySeedsHighestFromTheRankQuests)
{
    // The owner's High Warlord from the kill-count ladder: all 14 quests, no row yet, unranked this week.
    ApplyPlan const plan = PlanApply(Ranks(1, {15, 20, 28}, 28, 14, 18), 0, 0);
    CHECK_EQ(plan.highest, R(14));
    CHECK_EQ(plan.lifetimeByte, R(18));
    CHECK(!plan.setLifetimeByte);
    CHECK(plan.rewardQuests.empty());
    CHECK(plan.removeTitles == (Ids{15, 20, 28}));
    CHECK_EQ(plan.chosenTitle, 0u);
    // A login before any apply: the byte is 0 until the apply sets it.
    CHECK(PlanApply(Ranks(1, {28}, 28, 14, 0), 0, 0).setLifetimeByte);
    // The quests also count against a lower stored highest and a lower rank.
    ApplyPlan const lower = PlanApply(Ranks(0, {3}, 0, 9, 0), 3, 4);
    CHECK_EQ(lower.highest, R(9));
    CHECK_EQ(lower.lifetimeByte, R(13));
    CHECK(lower.rewardQuests.empty());
    CHECK_EQ(HighestRankQuest(Ranks(0, {}, 0, 0, 0)), R(0));
}

LEEROY_TEST(PvpStandingApply_SettledCharacterNeedsNothingAndGapsAreFilled)
{
    CHECK(PlanApply(Ranks(0, {7}, 7, 7, 11), 7, 7).Empty());
    PlayerRanks gap = Ranks(0, {5}, 0, 2, 9);
    gap.rankQuest[5] = true;
    ApplyPlan const plan = PlanApply(gap, 5, 5);
    CHECK(plan.rewardQuests == (Ids{66103, 66104}));
    CHECK(!plan.TitlesChange());
    // A stored highest beyond 14 (a bad row) is capped.
    CHECK_EQ(PlanApply(Ranks(0, {}, 0, 0, 0), 0, 200).highest, R(14));
}

LEEROY_TEST(PvpStandingLedger_OneCellPerGuidAndDay)
{
    PendingLedger ledger;
    CHECK(ledger.Empty());
    ledger.Add(7, 100, 10.0, 1);
    ledger.Add(7, 100, 5.0, 1);
    ledger.Add(7, 101, 3.0, 1);
    ledger.Add(8, 100, std::numeric_limits<double>::quiet_NaN(), 1);
    ledger.Add(8, 100, -4.0, 1);
    ledger.Add(9, 100, 0.0, 1);  // a kill (the HK hook)
    ledger.Add(9, 100, 25.0, 0); // sampled honor
    auto const rows = ledger.Take();
    CHECK_EQ(rows.size(), std::size_t(4));
    CHECK(rows[3].honor == 25.0);
    CHECK_EQ(rows[3].kills, 1u);
    CHECK(ledger.Empty());
    CHECK_EQ(rows[0].guid, 7u);
    CHECK_EQ(rows[0].day, 100u);
    CHECK(rows[0].honor == 15.0);
    CHECK_EQ(rows[0].kills, 2u);
    CHECK_EQ(rows[1].day, 101u);
    CHECK_EQ(rows[2].guid, 8u);
    CHECK(rows[2].honor == 0.0); // the kills count, a bad honor value does not
    CHECK_EQ(rows[2].kills, 2u);
    CHECK(ledger.Take().empty());
}

LEEROY_TEST(PvpStandingLedger_ConcurrentAddsDuringTakesLoseAndDoubleNothing)
{
    PendingLedger ledger;
    constexpr int Threads = 4;
    constexpr int PerThread = 20000;
    std::atomic<bool> done{false};
    double takenHonor = 0.0;
    std::uint64_t takenKills = 0;
    auto take = [&]()
    {
        for (LedgerRow const& row : ledger.Take())
        {
            takenHonor += row.honor;
            takenKills += row.kills;
        }
    };
    std::thread taker([&]()
    {
        while (!done.load())
            take();
    });
    std::vector<std::thread> adders;
    for (int t = 0; t < Threads; ++t)
        adders.emplace_back([&ledger, t]()
        {
            for (int i = 0; i < PerThread; ++i)
                ledger.Add(std::uint32_t(1 + (i % 7)), std::uint32_t(500 + t % 2), 2.0, 1);
        });
    for (std::thread& adder : adders)
        adder.join();
    done.store(true);
    taker.join();
    take();
    CHECK_EQ(takenKills, std::uint64_t(Threads) * PerThread);
    CHECK(takenHonor == 2.0 * Threads * PerThread);
}

LEEROY_TEST(PvpStandingClock_DueAtStartThenOnceWhenTheResetHourPasses)
{
    constexpr std::int64_t Day = 86400;
    std::int64_t const base = 20000 * Day; // a local midnight
    RecomputeClock clock;
    std::uint32_t const before = DayKeyFromLocalSeconds(base + 5 * 3600 + 59 * 60, 6); // 05:59
    CHECK(clock.Due(before, 0));
    clock.Done(before);
    CHECK(!clock.Due(before, 1));
    std::uint32_t const atReset = DayKeyFromLocalSeconds(base + 6 * 3600, 6);
    CHECK_EQ(atReset, before + 1);
    CHECK(clock.Due(atReset, 2));
    clock.Done(atReset);
    for (std::int64_t later : std::vector<std::int64_t>{6 * 3600 + 60, 12 * 3600, 23 * 3600 + 3599, Day,
             Day + 5 * 3600 + 3599})
        CHECK(!clock.Due(DayKeyFromLocalSeconds(base + later, 6), 3));
    CHECK(clock.Due(DayKeyFromLocalSeconds(base + Day + 6 * 3600, 6), 3));

    // A failed read waits for the retry, then tries again.
    RecomputeClock retry;
    retry.Failed(1000, 300000);
    CHECK(!retry.Due(5, 300999));
    CHECK(retry.Due(5, 301000));
}

LEEROY_TEST(PvpStandingSeed_FollowsTheCoreRuleForWhoseDayTheColumnsAre)
{
    constexpr std::int64_t Day = 86400;
    std::int64_t const now = 20500 * Day + 15 * 3600; // 15:00 UTC
    std::uint32_t const today = 900;
    std::vector<CharacterHonor> characters = {
        {1, 300, 200, 20, 10, now - 3600},            // saved today: today's and yesterday's columns
        {2, 150, 999, 5, 99, 20500 * Day - 60},       // saved yesterday: today's columns are yesterday's
        {3, 400, 400, 40, 40, 20499 * Day - 60},      // saved two days ago: nothing
        {4, 0, 0, 0, 0, now},                         // nothing to seed
        {5, 0, 80, 0, 4, now},                        // only yesterday's
        {1, 999, 999, 99, 99, now},                   // the same guid again is ignored
        {0, 50, 50, 5, 5, now},                       // the read's guid 0 row
        {6, 0, 0, 3, 0, now},                         // kills without honor still count
    };
    auto const rows = SeedRows(characters, now, today);
    CHECK_EQ(rows.size(), std::size_t(5));
    auto has = [&](std::uint32_t guid, std::uint32_t day, double honor, std::uint32_t kills)
    {
        for (LedgerRow const& r : rows)
            if (r.guid == guid && r.day == day && r.honor == honor && r.kills == kills)
                return true;
        return false;
    };
    CHECK(has(1, 900, 300, 20));
    CHECK(has(1, 899, 200, 10));
    CHECK(has(2, 899, 150, 5));
    CHECK(has(5, 899, 80, 4));
    CHECK(has(6, 900, 0, 3));
    // Day key 0 has no yesterday.
    CHECK_EQ(SeedRows({{9, 10, 10, 1, 1, now}}, now, 0).size(), std::size_t(1));
}

LEEROY_TEST(PvpStandingRecompute_UniqueGuidsAndTheHighestEverKept)
{
    std::vector<StandingRow> rows = {
        {0, 0, 0, 0, 0},       // the read's guid 0 row
        {10, 1, 500, 30, 2},   // Alliance human, best of 1: rank 1, stored highest 2 kept
        {10, 1, 9999, 99, 0},  // the same guid again: ignored
        {11, 2, 900, 30, 0},   // Horde orc
        {12, 2, 800, 10, 13},  // too few kills: unranked, keeps 13
        {13, 9, 800, 30, 0},   // no team: skipped
        {14, 5, 0, 0, 0},      // a rank row with no ledger rows: rank 0
    };
    std::unordered_map<std::uint32_t, Standing> previous = {
        {11, {1, 9, 9}}, {14, {1, 6, 6}}, {15, {0, 4, 7}},
    };
    Recomputed const out = Recompute(rows, previous, 15, 100);
    CHECK_EQ(out.rows.size(), std::size_t(4));
    CHECK_EQ(out.standings.size(), std::size_t(5));
    CHECK_EQ(out.standings.at(10).rank, R(1));
    CHECK_EQ(out.standings.at(10).highest, R(2));
    CHECK_EQ(out.standings.at(10).team, R(0));
    CHECK_EQ(out.standings.at(11).rank, R(1)); // best of two Horde, but 12 is not eligible: N = 1
    CHECK_EQ(out.standings.at(11).highest, R(9));
    CHECK_EQ(out.standings.at(12).rank, R(0));
    CHECK_EQ(out.standings.at(12).highest, R(13));
    CHECK_EQ(out.standings.at(14).rank, R(0));
    CHECK_EQ(out.standings.at(14).highest, R(6));
    CHECK_EQ(out.standings.at(15).rank, R(0)); // only in the previous cache: carried at rank 0
    CHECK_EQ(out.standings.at(15).highest, R(7));
    CHECK(!out.standings.count(13));
    CHECK_EQ(out.allianceRanked, 1u);
    CHECK_EQ(out.hordeRanked, 1u);
    CHECK_EQ(out.unranked, 2u);
    CHECK_EQ(out.top14, 0u);
    for (RankRow const& row : out.rows)
        CHECK(row.guid != 0 && row.guid != 13);
}

LEEROY_TEST(PvpStandingRecompute_TenEligibleTopIsRankNineAndRaisesHighest)
{
    std::vector<StandingRow> rows;
    for (std::uint32_t i = 0; i < 10; ++i)
        rows.push_back({100 + i, 4, double(1000 - i), 20, 0});
    Recomputed const out = Recompute(rows, {}, 15, 100);
    CHECK_EQ(out.standings.at(100).rank, R(9));
    CHECK_EQ(out.standings.at(100).highest, R(9));
    CHECK_EQ(out.allianceRanked, 10u);
    CHECK_EQ(out.rows.size(), std::size_t(10));
    CHECK(Recompute({}, {}, 15, 100).rows.empty());
}

namespace
{
RankRow const& RowOf(Recomputed const& out, std::uint32_t guid)
{
    for (RankRow const& row : out.rows)
        if (row.guid == guid)
            return row;
    static RankRow const none{};
    CHECK(false);
    return none;
}
}

LEEROY_TEST(PvpStandingRecompute_BotHonorCountsAtThePercentOnBotAccountsOnly)
{
    std::vector<StandingRow> rows = {
        {1, 2, 900, 30, 0, false}, // Horde human
        {2, 2, 900, 30, 0, true},  // Horde bot, the same raw honor
        {3, 1, 600, 20, 0, true},  // Alliance bot
        {4, 1, 100, 20, 0, false}, // Alliance human
    };
    Recomputed const out = Recompute(rows, {}, 15, 33);
    CHECK(RowOf(out, 1).honor == 900.0);
    CHECK(RowOf(out, 2).honor == 900 * 33 / 100.0);
    CHECK(RowOf(out, 3).honor == 600 * 33 / 100.0);
    CHECK(RowOf(out, 4).honor == 100.0);
    for (std::uint32_t guid : {1u, 2u})
        CHECK_EQ(RowOf(out, guid).kills, 30u); // kills are never scaled
    CHECK_EQ(RowOf(out, 3).kills, 20u);
    CHECK_EQ(out.standings.at(1).rank, R(4)); // the better of two
    CHECK_EQ(out.standings.at(2).rank, R(1));
    CHECK_EQ(out.standings.at(3).rank, R(4)); // 198 still beats the human's 100
    CHECK_EQ(out.standings.at(4).rank, R(1));
    CHECK_EQ(out.hordeRanked, 2u);
    CHECK_EQ(out.allianceRanked, 2u);
}

LEEROY_TEST(PvpStandingRecompute_AtHundredRanksExactlyAsBefore)
{
    // Before the bot percent, Recompute ranked AssignRanks on the raw honor and wrote it as honor7.
    std::vector<StandingRow> rows;
    std::vector<Entry> raw;
    for (std::uint32_t i = 0; i < 400; ++i)
    {
        std::uint32_t const guid = 1000 + i;
        std::uint8_t const race = i % 2 ? 2 : 1;
        double const honor = double((i * 7919) % 2003) + (i % 5 ? 0.0 : 0.5);
        std::uint32_t const kills = 10 + i % 11;
        rows.push_back({guid, race, honor, kills, std::uint8_t(i % 15), i % 3 != 0});
        raw.push_back({guid, std::uint8_t(i % 2), honor, kills});
    }
    std::unordered_map<std::uint32_t, Standing> const previous = {{1000, {0, 3, 9}}, {7, {1, 2, 5}}};
    auto const expected = AssignRanks(raw, 15);
    Recomputed const out = Recompute(rows, previous, 15, 100);
    CHECK_EQ(out.rows.size(), std::size_t(400));
    for (std::size_t i = 0; i < rows.size(); ++i)
    {
        RankRow const& row = out.rows[i];
        CHECK_EQ(row.guid, rows[i].guid);
        CHECK_EQ(row.rank, expected.at(row.guid));
        CHECK(std::memcmp(&row.honor, &rows[i].honor, sizeof row.honor) == 0);
        CHECK_EQ(row.kills, rows[i].kills);
    }
    // And the same rows marked as nobody's bots give the same result field for field.
    std::vector<StandingRow> humans = rows;
    for (StandingRow& row : humans)
        row.botAccount = false;
    Recomputed const plain = Recompute(humans, previous, 15, 33);
    CHECK_EQ(plain.rows.size(), out.rows.size());
    for (std::size_t i = 0; i < out.rows.size(); ++i)
    {
        CHECK_EQ(plain.rows[i].rank, out.rows[i].rank);
        CHECK_EQ(plain.rows[i].highest, out.rows[i].highest);
        CHECK(plain.rows[i].honor == out.rows[i].honor);
    }
    CHECK_EQ(plain.standings.size(), out.standings.size());
    CHECK_EQ(plain.allianceRanked, out.allianceRanked);
    CHECK_EQ(plain.hordeRanked, out.hordeRanked);
    CHECK_EQ(plain.unranked, out.unranked);
    CHECK_EQ(plain.top14, out.top14);
}

LEEROY_TEST(PvpStandingRecompute_OwnerAt242066OutranksBotsAt698845AtThirtyThreeNotAtHundred)
{
    // 2026-12-12's Horde: the owner's 242066 under three bots at 650k-700k, over 996 bots below him.
    auto horde = [](bool botAccount)
    {
        std::vector<StandingRow> rows = {{1, 2, 242066, 400, 0, false}};
        double const top[] = {698845, 690000, 650000};
        for (std::uint32_t i = 0; i < 3; ++i)
            rows.push_back({2 + i, 8, top[i], 11000, 0, botAccount});
        for (std::uint32_t i = 0; i < 996; ++i)
            rows.push_back({10 + i, 5, double(1000 + i * 200), 500, 0, botAccount});
        return rows;
    };
    Recomputed const scaled = Recompute(horde(true), {}, 15, 33);
    CHECK_EQ(scaled.hordeRanked, 1000u);
    CHECK_EQ(scaled.standings.at(1).rank, R(14)); // first of 1,000: the top 0.3%
    CHECK(RowOf(scaled, 1).honor > RowOf(scaled, 2).honor);
    CHECK(RowOf(scaled, 2).honor == 698845 * 33 / 100.0);
    for (RankRow const& row : scaled.rows)
        if (row.guid != 1)
            CHECK(row.honor < 242066.0);

    Recomputed const whole = Recompute(horde(true), {}, 15, 100);
    CHECK_EQ(whole.standings.at(1).rank, R(13)); // fourth of 1,000: under the three bots' 14
    for (std::uint32_t guid : {2u, 3u, 4u})
        CHECK_EQ(whole.standings.at(guid).rank, R(14));
    CHECK(RowOf(whole, 2).honor == 698845.0);

    // The same characters off bot accounts rank as at 100.
    Recomputed const humans = Recompute(horde(false), {}, 15, 33);
    CHECK_EQ(humans.standings.at(1).rank, R(13));
}

LEEROY_TEST(PvpStandingRecompute_BotPercentKeepsTiesAndMinKills)
{
    std::vector<StandingRow> rows = {
        {1, 1, 600, 20, 0, true},     // two bots on the same honor: still tied
        {2, 1, 600, 20, 0, true},
        {3, 1, 300, 20, 0, true},
        {4, 1, 99999, 14, 0, true},   // one kill short: unranked at any percent
        {5, 1, 99999, 14, 0, false},  // a human one kill short too
        {6, 1, 1, 15, 0, true},       // exactly MinKills and the least honor: ranked, even at 1%
        {7, 1, 198, 15, 0, false},    // a human on exactly the bots' counted 198
        {8, 1, 0, 40, 0, true},       // no honor: unranked
    };
    for (std::uint32_t percent : {1u, 33u, 100u})
    {
        Recomputed const out = Recompute(rows, {}, 15, percent);
        CHECK_EQ(out.standings.at(1).rank, out.standings.at(2).rank);
        CHECK(out.standings.at(1).rank >= out.standings.at(3).rank);
        CHECK_EQ(out.standings.at(4).rank, R(0));
        CHECK_EQ(out.standings.at(5).rank, R(0));
        CHECK(out.standings.at(6).rank >= R(1));
        CHECK_EQ(out.standings.at(8).rank, R(0));
        CHECK_EQ(out.allianceRanked, 5u);
        CHECK_EQ(out.unranked, 3u);
        CHECK_EQ(RowOf(out, 4).kills, 14u);
    }
    // At 33 the bots' 600 count 198, level with the human's 198: they tie on the better rank, as any tie.
    Recomputed const out = Recompute(rows, {}, 15, 33);
    CHECK(RowOf(out, 1).honor == 198.0);
    CHECK_EQ(out.standings.at(7).rank, out.standings.at(1).rank);
    CHECK_EQ(out.standings.at(1).rank, R(7)); // positions 1-3 of 5 share position 1's rank
    CHECK_EQ(out.standings.at(3).rank, R(2));
    CHECK_EQ(out.standings.at(6).rank, R(1));
}

LEEROY_TEST(PvpStandingWindow_BoundsMatchInWindow)
{
    for (std::uint32_t today : {0u, 3u, 6u, 7u, 13u, 14u, 500u})
        for (std::uint32_t window : {1u, 7u, 30u})
        {
            std::uint32_t const start = WindowStart(today, window);
            CHECK(InWindow(start, today, window));
            if (start > 0)
                CHECK(!InWindow(start - 1, today, window));
            std::uint32_t const keep = KeepFrom(today, window);
            CHECK(keep <= start);
            if (keep > 0)
                CHECK_EQ(today - keep + 1, 2 * window);
            // A ranking reads the window's complete days before today plus today so far, and the prune keeps them.
            std::uint32_t const ranked = today >= window ? today - window : 0;
            CHECK_EQ(WindowStart(today, window + 1), ranked);
            CHECK(keep <= ranked);
            CHECK(Contains(StandingQuery(today, window), "WHERE `day` >= " + std::to_string(ranked) + " AND `day` <= "
                + std::to_string(today) + " GROUP BY"));
        }
    CHECK_EQ(WindowStart(500, 7), 494u);
    CHECK_EQ(KeepFrom(500, 7), 487u);
    CHECK_EQ(KeepFrom(5, 7), 0u);
    CHECK_EQ(WindowStart(5, 0), 5u); // a window of 0 days is read as 1
}

LEEROY_TEST(PvpStandingSql_StatementsCarryOnlyNumbersAndAddIncrements)
{
    CHECK_EQ(FormatHonor(15.0), std::string("15"));
    CHECK_EQ(FormatHonor(15.5), std::string("15.5"));
    CHECK_EQ(FormatHonor(1e20), std::string("1e+20"));
    CHECK_EQ(FormatHonor(-3.0), std::string("0"));
    CHECK_EQ(FormatHonor(std::numeric_limits<double>::infinity()), std::string("0"));

    auto const ledger = LedgerStatements({{1, 900, 12, 1}, {2, 900, 7.5, 3}, {3, 899, 0, 1}}, 2);
    CHECK_EQ(ledger.size(), std::size_t(2));
    CHECK_EQ(ledger[0], std::string("INSERT INTO `leeroy_pvp_honor` (`guid`, `day`, `honor`, `kills`) VALUES "
        "(1, 900, 12, 1), (2, 900, 7.5, 3) ON DUPLICATE KEY UPDATE `honor` = `honor` + VALUES(`honor`), "
        "`kills` = `kills` + VALUES(`kills`)"));
    CHECK(Contains(ledger[1], "VALUES (3, 899, 0, 1) ON DUPLICATE"));
    CHECK(LedgerStatements({}).empty());

    std::string const query = StandingQuery(500, 7);
    CHECK(query.find("SELECT CAST(0 AS UNSIGNED) AS `guid`") == 0);
    CHECK(Contains(query, "WHERE `day` >= 493 AND `day` <= 500 GROUP BY `guid`")); // 7 whole days and today
    CHECK(Contains(StandingQuery(500, 1), "WHERE `day` >= 499 AND `day` <= 500 GROUP BY `guid`"));
    CHECK(Contains(query, "WHERE h.`guid` IS NOT NULL OR p.`guid` IS NOT NULL"));

    auto const ranks = RankStatements({{5, 1, 14, 14, 3000, 90}}, 1795982935u);
    CHECK_EQ(ranks.size(), std::size_t(1));
    CHECK(Contains(ranks[0], "VALUES (5, 1, 14, 14, 3000, 90, 1795982935) ON DUPLICATE KEY UPDATE"));
    CHECK(Contains(ranks[0], "`highest` = GREATEST(`highest`, VALUES(`highest`))"));
    CHECK(Contains(ranks[0], "`rank` = VALUES(`rank`)"));

    std::string const raise = RaiseHighestStatement(1, {1, 0, 14}, 77);
    CHECK(Contains(raise, "VALUES (1, 1, 0, 14, 0, 0, 77) ON DUPLICATE KEY UPDATE "
        "`highest` = GREATEST(`highest`, VALUES(`highest`))"));
    CHECK(!Contains(raise, "`rank` = "));

    CHECK(PruneStatement(10, 7).empty());
    CHECK_EQ(PruneStatement(500, 7), std::string("DELETE FROM `leeroy_pvp_honor` WHERE `day` < 487"));
    CHECK(std::string(kSeedQuery).find("SELECT CAST(0 AS UNSIGNED) AS `guid`") == 0);
    CHECK(Contains(kCreateRankTable, "`rank` TINYINT UNSIGNED"));
}

LEEROY_TEST(PvpStandingApply_BotAccountsGetTheByteButNoRankQuests)
{
    PlayerRanks bot = Ranks(0, {3}, 3, 0, 0);
    bot.botAccount = true;
    ApplyPlan const plan = PlanApply(bot, 9, 4);
    CHECK_EQ(plan.highest, R(9));
    CHECK_EQ(plan.lifetimeByte, R(13));
    CHECK_EQ(plan.grantTitle, 9u);
    CHECK(plan.removeTitles == Ids{3});
    CHECK_EQ(plan.chosenTitle, 9u);
    CHECK(plan.rewardQuests.empty());
    bot.botAccount = false;
    CHECK_EQ(PlanApply(bot, 9, 4).rewardQuests.size(), std::size_t(9));
}

LEEROY_TEST(PvpStandingHonor_DeltaFollowsTheCoreFieldAndItsUtcRollover)
{
    std::int64_t const day = 20786;
    HonorSample const last{100, day};
    CHECK_EQ(HonorEarned(last, 130, 7, day), 30u);  // the same UTC day: growth
    CHECK_EQ(HonorEarned(last, 100, 7, day), 0u);
    CHECK_EQ(HonorEarned(last, 20, 7, day), 20u);   // a drop within the day is a reset: the new value is new
    CHECK_EQ(HonorEarned(last, 130, 7, day - 1), 30u); // a clock set back: still growth
    // The next UTC day: the core moved today's value (with what came after the sample) into yesterday's.
    CHECK_EQ(HonorEarned(last, 30, 120, day + 1), 50u);
    CHECK_EQ(HonorEarned(last, 0, 120, day + 1), 20u);
    CHECK_EQ(HonorEarned(last, 0, 100, day + 1), 0u);
    CHECK_EQ(HonorEarned(last, 5, 0, day + 1), 5u);  // yesterday's field lower than the sample: nothing from it
    CHECK_EQ(HonorEarned(last, 7, 400, day + 3), 7u); // days without a sample: today's only
    CHECK_EQ(HonorEarned({0, day}, 0, 0, day), 0u);
    CHECK_EQ(UtcDay(0), std::int64_t(0));
    CHECK_EQ(UtcDay(86399), std::int64_t(0));
    CHECK_EQ(UtcDay(86400), std::int64_t(1));
    CHECK_EQ(UtcDay(-1), std::int64_t(-1));
}

LEEROY_TEST(PvpStandingSeed_DropsTheStaleTodayHonorTheCoreKeepsAfterDaysAway)
{
    constexpr std::int64_t Day = 86400;
    std::int64_t const now = 20500 * Day + 15 * 3600;
    std::uint32_t const today = 900;
    std::vector<CharacterHonor> characters = {
        {1, 700, 0, 0, 0, now - 60},             // the else branch's shape, saved today: dropped
        {2, 700, 0, 0, 0, 20500 * Day - 60},     // the same shape saved yesterday: dropped
        {3, 700, 0, 3, 0, now - 60},             // kills today: kept
        {4, 700, 50, 0, 0, now - 60},            // honor yesterday: kept
        {5, 700, 0, 0, 2, now - 60},             // kills yesterday: kept
    };
    auto const rows = SeedRows(characters, now, today);
    std::set<std::uint32_t> guids;
    for (LedgerRow const& row : rows)
        guids.insert(row.guid);
    CHECK(guids == (std::set<std::uint32_t>{3, 4, 5}));
    CHECK_EQ(rows.size(), std::size_t(5)); // 3 today; 4 today and yesterday; 5 today and yesterday
}
