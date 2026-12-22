// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "LeeroyGroupRezPolicy.h"
#include "LeeroyHazardPolicy.h"
#include "TestHarness.h"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdio>
#include <optional>
#include <random>
#include <vector>

using namespace Leeroy::Guild;

namespace
{
constexpr float kStockCap = 15.0f;
constexpr float kReach = 0.5f;

HazardMemberFacts Member()
{
    HazardMemberFacts f;
    f.enabled = f.cast = f.bot = f.ownerGroup = f.ownerMaster = true;
    return f;
}

HazardHold Hold(bool journaled, bool present, bool sameLife = true)
{
    HazardHold h;
    h.journaled = journaled;
    h.present = present;
    h.sameLife = sameLife;
    return h;
}

float Dist(HazardPoint a, HazardPoint b) { return std::hypot(a.x - b.x, a.y - b.y); }

// A straight walk to `end` as HazardMovingThreat reads a walk: a path of that one point, or none.
std::vector<HazardPoint> WalkTo(std::optional<HazardPoint> end)
{
    return end ? std::vector<HazardPoint>{*end} : std::vector<HazardPoint>{};
}

HazardSpellIds Ids(std::uint32_t spell, std::uint32_t base = 0, std::uint32_t auraBaseTrigger = 0)
{
    return {spell, base, auraBaseTrigger};
}
}

LEEROY_TEST(Hazard_StockSizedAreasKeepTheirRadiusUpToTheCap)
{
    CHECK_EQ(HazardAvoidRadius(Ids(28794), 10.0f, 0.0f, kStockCap, false), 10.0f); // Faerlina's Rain of Fire
    CHECK_EQ(HazardAvoidRadius(Ids(1), 15.0f, 0.0f, kStockCap, false), 15.0f);
    CHECK_EQ(HazardAvoidRadius(Ids(1), 15.5f, 0.0f, kStockCap, false), 0.0f);
    CHECK_EQ(HazardAvoidRadius(Ids(1), 0.0f, 0.0f, kStockCap, false), 0.0f); // no radius, as stock
    CHECK_EQ(HazardAvoidRadius(Ids(1), 8.0f, 0.0f, 5.0f, false), 0.0f);      // a lower configured cap still holds
}

LEEROY_TEST(Hazard_TheStockWhitelistIsNeverAvoided)
{
    CHECK_EQ(HazardAvoidRadius(Ids(57491), 7.0f, 0.0f, kStockCap, true), 0.0f); // Flame Tsunami
    CHECK_EQ(HazardAvoidRadius(Ids(69789), 25.0f, 0.0f, kStockCap, true), 0.0f);
}

LEEROY_TEST(Hazard_OnlyTheMeasuredEscapableLargeHazardsPassTheCap)
{
    CHECK(LargeHazardRule(69789) == LargeHazardRadius::Spell);
    CHECK(LargeHazardRule(71588) == LargeHazardRadius::Spell);
    CHECK(LargeHazardRule(28241) == LargeHazardRadius::CasterReach);
    CHECK_EQ(HazardAvoidRadius(Ids(69789), 25.0f, 1.5f, kStockCap, false), 25.0f); // Ooze Flood
    // Out of the band: boss-centred, a vehicle phase, a jet line, a sweeping orb.
    for (std::uint32_t spell : {30122u, 61886u, 61878u, 62553u, 64168u, 57429u, 70461u, 62017u, 62392u})
    {
        CHECK(!LargeHazardRule(spell));
        CHECK_EQ(HazardAvoidRadius(Ids(spell), 25.0f, 1.0f, kStockCap, false), 0.0f);
    }
}

LEEROY_TEST(Hazard_RaidWideEffectsAreNeverFledEvenWhenAllowListed)
{
    CHECK_EQ(HazardAvoidRadius(Ids(68983), 45.0f, 0.0f, kStockCap, false), 0.0f); // Remorseless Winter
    CHECK_EQ(HazardAvoidRadius(Ids(72754), 200.0f, 0.0f, kStockCap, false), 0.0f); // Defile, scripted size
    CHECK_EQ(HazardAvoidRadius(Ids(69789), 36.0f, 0.0f, kStockCap, false), 0.0f);
    CHECK_EQ(HazardAvoidRadius(Ids(69789), 35.0f, 0.0f, kStockCap, false), 35.0f);
}

LEEROY_TEST(Hazard_GrobbulusCloudUsesItsGrowingReachNotTheSpellRadius)
{
    CHECK_EQ(HazardAvoidRadius(Ids(28241), 30.0f, 2.0f, kStockCap, false), 2.0f);  // a fresh cloud
    CHECK_EQ(HazardAvoidRadius(Ids(28241), 30.0f, 17.0f, kStockCap, false), 17.0f); // a minute later
    CHECK_EQ(HazardAvoidRadius(Ids(28241), 30.0f, 0.0f, kStockCap, false), 0.0f);
}

LEEROY_TEST(Hazard_InsideMeansWithinRadiusPlusReachOnTheSameFloor)
{
    HazardZone const zone{0, 0, 0, 8};
    CHECK(InHazard({8.4f, 0, 0}, zone, kReach));
    CHECK(!InHazard({8.6f, 0, 0}, zone, kReach));
    CHECK(InHazard({0, 0, 7.9f}, zone, kReach));
    CHECK(!InHazard({0, 0, 8.5f}, zone, kReach)); // the floor above
    std::vector<HazardZone> zones{{50, 50, 0, 5}, zone};
    CHECK(HazardAt({1, 1, 0}, zones, kReach) == std::size_t(1));
    CHECK(!HazardAt({20, 0, 0}, zones, kReach));
}

LEEROY_TEST(Hazard_ClearNeedsTheMarginBeyondTheEdge)
{
    std::vector<HazardZone> zones{{0, 0, 0, 8}};
    CHECK(!HazardClear({9.0f, 0, 0}, zones, kReach)); // outside, but inside the margin
    CHECK(HazardClear({10.1f, 0, 0}, zones, kReach));
    CHECK(HazardClear({0, 0, 20}, zones, kReach));
    CHECK(HazardClear({0, 0, 0}, {}, kReach));
}

LEEROY_TEST(Hazard_AClearSpotIsLeftAlone)
{
    std::vector<HazardZone> zones{{0, 0, 0, 8}};
    CHECK(HazardSafeSpots({30, 0, 0}, {30, 0, 0}, zones, kReach, 4).empty());
    CHECK(HazardSafeSpots({0, 0, 0}, {0, 0, 0}, {}, kReach, 4).empty());
    CHECK(HazardSafeSpots({0, 0, 0}, {0, 0, 0}, zones, kReach, 0).empty());
}

LEEROY_TEST(Hazard_ASpotInOneZoneMovesStraightOutPastTheMargin)
{
    std::vector<HazardZone> zones{{0, 0, 0, 8}};
    auto spots = HazardSafeSpots({4, 0, 0}, {4, 0, 0}, zones, kReach, 3);
    CHECK(!spots.empty());
    CHECK(spots.front().x >= 9.99f && spots.front().x <= 10.11f); // radius + reach + margin, straight out
    CHECK(std::fabs(spots.front().y) < 0.01f);
    CHECK(HazardClear(spots.front(), zones, kReach));
    for (std::size_t i = 1; i < spots.size(); ++i) // nearest first
        CHECK(Dist(spots[i - 1], {4, 0, 0}) <= Dist(spots[i], {4, 0, 0}));
}

LEEROY_TEST(Hazard_DeadCentreLeavesTowardTheMaster)
{
    std::vector<HazardZone> zones{{10, 10, 0, 6}};
    auto spots = HazardSafeSpots({10, 10, 0}, {10, -20, 0}, zones, kReach, 1);
    CHECK_EQ(spots.size(), std::size_t(1));
    CHECK(spots.front().y < 10.0f - 6.0f);
    CHECK(std::fabs(spots.front().x - 10.0f) < 0.01f);
}

LEEROY_TEST(Hazard_OverlappingZonesFindASpotClearOfBoth)
{
    // Two touching pools with the spot between them: neither straight exit is clear of the other.
    std::vector<HazardZone> zones{{-5, 0, 0, 6}, {5, 0, 0, 6}};
    auto spots = HazardSafeSpots({0, 0, 0}, {0, -30, 0}, zones, kReach, 4);
    CHECK(!spots.empty());
    for (auto const& spot : spots)
    {
        CHECK(HazardClear(spot, zones, kReach));
        CHECK(Dist(spot, {0, 0, 0}) <= kHazardMaxShiftYards);
    }
    CHECK(spots.front().y < 0.0f); // equal distances break toward the master
}

LEEROY_TEST(Hazard_TheLargestAllowedZoneStillHasAnExitWithinTheShift)
{
    std::vector<HazardZone> zones{{0, 0, 0, kHazardLargeCapYards}};
    auto spots = HazardSafeSpots({0, 0, 0}, {1, 0, 0}, zones, 1.5f, 1);
    CHECK_EQ(spots.size(), std::size_t(1));
    CHECK(Dist(spots.front(), {0, 0, 0}) <= kHazardMaxShiftYards);
}

LEEROY_TEST(Hazard_NoSpotWhenEverythingNearIsCovered)
{
    std::vector<HazardZone> zones;
    for (int x = -60; x <= 60; x += 10)
        for (int y = -60; y <= 60; y += 10)
            zones.push_back({float(x), float(y), 0, 8});
    CHECK(HazardSafeSpots({0, 0, 0}, {0, 0, 0}, zones, kReach, 4).empty());
}

LEEROY_TEST(Hazard_OnlyHisGroupsCastBotsWithHimAsMasterQualify)
{
    CHECK(HazardEligible(Member()));
    CHECK(HazardAware(Member()));
    for (auto field : {&HazardMemberFacts::enabled, &HazardMemberFacts::cast, &HazardMemberFacts::bot,
             &HazardMemberFacts::ownerGroup, &HazardMemberFacts::ownerMaster})
    {
        auto f = Member();
        f.*field = false;
        CHECK(!HazardEligible(f));
        CHECK(!HazardAware(f));
    }
    auto fenced = Member();
    fenced.fenced = true;
    CHECK(HazardEligible(fenced));
    CHECK(!HazardAware(fenced));
}

LEEROY_TEST(Hazard_AddsOnlyWhereAbsentAndNeverTakesOverAnotherOwnersStrategy)
{
    CHECK(DecideHazardStrategy(Member(), Hold(false, false)) == HazardStep::Add);
    CHECK(DecideHazardStrategy(Member(), Hold(false, true)) == HazardStep::None); // someone else added it
    CHECK(DecideHazardStrategy(Member(), Hold(true, true)) == HazardStep::None);
    auto off = Member();
    off.enabled = false;
    CHECK(DecideHazardStrategy(off, Hold(false, true)) == HazardStep::None); // not ours to remove
    CHECK(DecideHazardStrategy(off, Hold(false, false)) == HazardStep::None);
}

LEEROY_TEST(Hazard_RemovesItsOwnAdditionWhenTheMemberNoLongerQualifies)
{
    for (auto field : {&HazardMemberFacts::enabled, &HazardMemberFacts::cast, &HazardMemberFacts::bot,
             &HazardMemberFacts::ownerGroup, &HazardMemberFacts::ownerMaster})
    {
        auto f = Member();
        f.*field = false;
        CHECK(DecideHazardStrategy(f, Hold(true, true)) == HazardStep::Remove);
        CHECK(DecideHazardStrategy(f, Hold(true, false)) == HazardStep::Forget);
    }
}

LEEROY_TEST(Hazard_AResetThatDroppedItIsReaddedWhileHeStillQualifies)
{
    CHECK(DecideHazardStrategy(Member(), Hold(true, false)) == HazardStep::Add);
}

LEEROY_TEST(Hazard_AFencedBodyIsLeftToItsOwner)
{
    auto fenced = Member();
    fenced.fenced = true;
    CHECK(DecideHazardStrategy(fenced, Hold(false, false)) == HazardStep::None);
    CHECK(DecideHazardStrategy(fenced, Hold(true, true)) == HazardStep::None);
    fenced.ownerGroup = false;
    CHECK(DecideHazardStrategy(fenced, Hold(true, true)) == HazardStep::None);
}

LEEROY_TEST(Hazard_ANewLifeIsForgottenNeverWrittenTo)
{
    CHECK(DecideHazardStrategy(Member(), Hold(true, true, false)) == HazardStep::Forget);
    auto fenced = Member();
    fenced.fenced = true;
    CHECK(DecideHazardStrategy(fenced, Hold(true, false, false)) == HazardStep::Forget);
}

LEEROY_TEST(Hazard_OffReasonNamesTheFirstMissingCondition)
{
    auto f = Member();
    f.ownerMaster = false;
    CHECK_EQ(HazardOffReason(f), std::string_view("master"));
    f.ownerGroup = false;
    CHECK_EQ(HazardOffReason(f), std::string_view("not_in_group"));
    f.bot = false;
    CHECK_EQ(HazardOffReason(f), std::string_view("not_bot"));
    f.cast = false;
    CHECK_EQ(HazardOffReason(f), std::string_view("not_cast"));
    f.enabled = false;
    CHECK_EQ(HazardOffReason(f), std::string_view("off"));
}

LEEROY_TEST(Hazard_Grobbulus25ManCloudIsCoveredDirectlyAndThroughItsAura)
{
    CHECK(LargeHazardRule(54363) == LargeHazardRadius::CasterReach);
    CHECK_EQ(HazardAvoidRadius(Ids(54363), 30.0f, 6.0f, kStockCap, false), 6.0f);
    // An unlisted damage spell whose aura's 10-man twin triggers an allowed one.
    CHECK_EQ(HazardAvoidRadius(Ids(999001, 0, 28241), 30.0f, 6.0f, kStockCap, false), 6.0f);
}

LEEROY_TEST(Hazard_DifficultyVersionsFollowTheirFirstVersion)
{
    CHECK(LargeHazardRule(Ids(999002, 69789)) == LargeHazardRadius::Spell);
    CHECK_EQ(HazardAvoidRadius(Ids(999002, 69789), 25.0f, 1.0f, kStockCap, false), 25.0f);
    CHECK(!LargeHazardRule(Ids(999002, 999003, 999004)));
    CHECK(!LargeHazardRule(Ids(0, 0, 0)));
    CHECK_EQ(HazardAvoidRadius(Ids(999002, 69789), 25.0f, 1.0f, kStockCap, true), 0.0f); // whitelisted stays out
}

LEEROY_TEST(Hazard_TriggerZonesAddTheNpcsReachAsStockDoesUnlessThatReachIsTheRadius)
{
    CHECK_EQ(HazardTriggerZoneRadius(Ids(1), 10.0f, 1.5f, kStockCap, false), 11.5f);
    CHECK_EQ(HazardTriggerZoneRadius(Ids(1), 16.0f, 1.5f, kStockCap, false), 0.0f); // the cap is on the spell
    CHECK_EQ(HazardTriggerZoneRadius(Ids(69789), 25.0f, 1.5f, kStockCap, false), 26.5f);
    CHECK_EQ(HazardTriggerZoneRadius(Ids(28241), 30.0f, 9.0f, kStockCap, false), 9.0f);
    CHECK_EQ(HazardTriggerZoneRadius(Ids(1), 10.0f, 1.5f, kStockCap, true), 0.0f);
}

LEEROY_TEST(Hazard_ASegmentIsClearOnlyIfItNeverComesWithinRadiusPlusReach)
{
    std::vector<HazardZone> zones{{0, 0, 0, 8}};
    CHECK(!HazardSegmentClear({-20, 0, 0}, {20, 0, 0}, zones, kReach));
    CHECK(HazardSegmentClear({-20, 9, 0}, {20, 9, 0}, zones, kReach));
    CHECK(!HazardSegmentClear({-20, 8.4f, 0}, {20, 8.4f, 0}, zones, kReach));
    CHECK(HazardSegmentClear({-20, 0, 0}, {-12, 0, 0}, zones, kReach)); // stops short
    CHECK(HazardSegmentClear({-20, 0, 20}, {20, 0, 20}, zones, kReach)); // the floor above
}

namespace
{
// Walks a bot along detour waypoints as follow would, checking every leg; true when it reaches the goal.
bool WalkRound(HazardPoint bot, HazardPoint goal, std::vector<HazardZone> const& zones, float reach, int& legs)
{
    for (legs = 0; legs < 20; ++legs)
    {
        auto const waypoints = HazardDetour(bot, goal, zones, reach);
        HazardPoint const next = waypoints.empty() ? goal : waypoints.front();
        if (!HazardSegmentClear(bot, next, zones, reach) || HazardAt(next, zones, reach))
            return false;
        bot = next;
        if (Dist(bot, goal) < 0.01f)
            return true;
    }
    return false;
}
}

// Review of #296, P2-1: zone at (0,0) radius 8, reach 1.5; he stands at (10,0) and the bot's arrow spot (4,0)
// is in the zone; the bot comes from (-20,0).
LEEROY_TEST(Hazard_TheReviewsCrossingNeverEntersTheZone)
{
    std::vector<HazardZone> zones{{0, 0, 0, 8, 7}};
    float const reach = 1.5f;
    auto spots = HazardSafeSpots({4, 0, 0}, {-20, 0, 0}, zones, reach, 1);
    CHECK_EQ(spots.size(), std::size_t(1));
    HazardPoint const goal = spots.front();
    CHECK(goal.x > 0.0f); // his side of the zone
    auto const first = HazardDetour({-20, 0, 0}, goal, zones, reach);
    CHECK_EQ(first.size(), std::size_t(2)); // round either way
    CHECK(Dist(first.front(), goal) < Dist({-20, 0, 0}, goal));
    int legs = 0;
    CHECK(WalkRound({-20, 0, 0}, goal, zones, reach, legs));
    CHECK(legs >= 2 && legs <= 6);
}

LEEROY_TEST(Hazard_HeAlreadyCrossedAndHisSpotIsClearButTheLineIsNot)
{
    std::vector<HazardZone> zones{{0, 0, 0, 8, 7}};
    HazardPoint const goal{15, 1, 0}; // clear, beyond the zone
    CHECK(HazardClear(goal, zones, 1.5f));
    CHECK(HazardSafeSpots(goal, goal, zones, 1.5f, 1).empty());
    CHECK(!HazardDetour({-20, 0, 0}, goal, zones, 1.5f).empty());
    int legs = 0;
    CHECK(WalkRound({-20, 0, 0}, goal, zones, 1.5f, legs));
}

LEEROY_TEST(Hazard_NoDetourForAClearLineOrABotStandingInAZone)
{
    std::vector<HazardZone> zones{{0, 0, 0, 8, 7}};
    CHECK(HazardDetour({-20, 12, 0}, {20, 12, 0}, zones, 1.5f).empty());
    CHECK(HazardDetour({-5, 0, 0}, {20, 0, 0}, zones, 1.5f).empty()); // stepping out comes first
    CHECK(HazardDetour({-20, 0, 0}, {20, 0, 0}, {}, 1.5f).empty());
}

LEEROY_TEST(Hazard_TheDetourGoesRoundTheFirstZoneAndAvoidsTheOthers)
{
    // A second zone sits right above the first: the way round over the top is shut, the bottom is open.
    std::vector<HazardZone> zones{{0, 0, 0, 6, 1}, {0, 14, 0, 6, 2}, {40, 0, 0, 3, 3}};
    auto const waypoints = HazardDetour({-20, 0, 0}, {20, 0, 0}, zones, 1.0f);
    CHECK(!waypoints.empty());
    for (auto const& w : waypoints)
    {
        CHECK(HazardClear(w, zones, 1.0f));
        CHECK(HazardSegmentClear({-20, 0, 0}, w, zones, 1.0f));
    }
    int legs = 0;
    CHECK(WalkRound({-20, 0, 0}, {20, 0, 0}, zones, 1.0f, legs));
}

LEEROY_TEST(Hazard_JustInsideTheNearEdgeStepsBackAndThenGoesRound)
{
    std::vector<HazardZone> zones{{0, 0, 0, 8, 7}};
    float const reach = 1.5f;
    HazardPoint const goal{11.1f, 0, 0};
    auto const exits = HazardExitSpots({-9.5f, 0, 0}, goal, {10, 0, 0}, zones, reach, 3);
    CHECK(!exits.empty());
    CHECK(exits.front().x < -10.9f); // 1.6 yards back beats 20 yards through
    int legs = 0;
    CHECK(WalkRound(exits.front(), goal, zones, reach, legs)); // follow then never re-enters: no loop
}

LEEROY_TEST(Hazard_PastTheMiddleTheExitFinishesTheCrossingTowardHisSide)
{
    std::vector<HazardZone> zones{{0, 0, 0, 8, 7}};
    float const reach = 1.5f;
    HazardPoint const goal{11.1f, 0, 0};
    // Straight back out is nearer (10.1 vs 12 yards), but the goal is in plain view only from his side.
    auto const exits = HazardExitSpots({-1, 0, 0}, goal, {10, 0, 0}, zones, reach, 3);
    CHECK(!exits.empty());
    CHECK(exits.front().x > 0.0f);
    CHECK(HazardSegmentClear(exits.front(), goal, zones, reach));
    // Without a goal (in combat) the nearest exit wins.
    auto const nearest = HazardExitSpots({-1, 0, 0}, std::nullopt, {10, 0, 0}, zones, reach, 1);
    CHECK(nearest.front().x < 0.0f);
}

LEEROY_TEST(Hazard_AnExitLoopWithAnotherMoverYieldsOnTheThirdEntry)
{
    HazardExitGuard guard;
    std::vector<std::uint64_t> const seven{7};
    CHECK(NoteHazardEntry(guard, seven, 1000) == HazardEntry::Exit);
    CHECK(!HazardExitYielded(guard, seven, 1000));
    CHECK(NoteHazardEntry(guard, seven, 3000) == HazardEntry::Exit);
    CHECK(NoteHazardEntry(guard, seven, 5000) == HazardEntry::YieldStarts); // a mover keeps walking it back in
    CHECK(HazardExitYielded(guard, seven, 5000));
    CHECK(HazardExitYielded(guard, seven, 5000 + kHazardYieldMs - 1));
    CHECK(NoteHazardEntry(guard, seven, 6000) == HazardEntry::Yielded);
    CHECK(!HazardExitYielded(guard, {8}, 6000)); // another hazard is still stepped out of
    CHECK(!HazardExitYielded(guard, {7, 8}, 6000)); // so is a spot where it overlaps a yielded one
    CHECK(!HazardExitYielded(guard, seven, 5000 + kHazardYieldMs));
    CHECK(NoteHazardEntry(guard, seven, 5000 + kHazardYieldMs + 1) == HazardEntry::Exit); // a fresh window
    CHECK(!HazardExitYielded(guard, {}, 0));
}

LEEROY_TEST(Hazard_SlowEntriesNeverYield)
{
    HazardExitGuard guard;
    std::vector<std::uint64_t> const seven{7};
    CHECK(NoteHazardEntry(guard, seven, 0) == HazardEntry::Exit);
    CHECK(NoteHazardEntry(guard, seven, kHazardExitWindowMs - 1) == HazardEntry::Exit);
    CHECK(NoteHazardEntry(guard, seven, 3 * kHazardExitWindowMs) == HazardEntry::Exit); // counting again
    CHECK(NoteHazardEntry(guard, seven, 4 * kHazardExitWindowMs + 1) == HazardEntry::Exit);
    CHECK(!HazardExitYielded(guard, seven, 4 * kHazardExitWindowMs + 2));
}

// Re-review of #296, R-P3-1: a route through two overlapping hazards enters them by turns; each is counted on
// its own, so both yield and the bot is let through.
LEEROY_TEST(Hazard_OverlappingHazardsEnteredByTurnsBothYield)
{
    HazardExitGuard guard;
    std::uint64_t now = 1000;
    std::vector<std::vector<std::uint64_t>> const turns{{2}, {1}, {2, 1}, {1}, {2}, {1, 2}};
    std::vector<HazardEntry> seen;
    for (auto const& inside : turns)
        seen.push_back(NoteHazardEntry(guard, inside, now += 1000));
    CHECK(seen[0] == HazardEntry::Exit);
    CHECK(seen[1] == HazardEntry::Exit);
    CHECK(seen[2] == HazardEntry::Exit);
    CHECK(seen[3] == HazardEntry::YieldStarts); // zone 1's third entry
    CHECK(seen[4] == HazardEntry::YieldStarts); // zone 2's third entry
    CHECK(seen[5] == HazardEntry::Yielded);
    CHECK(HazardExitYielded(guard, {1, 2}, now));
}

// Re-review of #296, R-P2-1: a second zone shuts the shorter way round a degree or two from the bot, so the
// farthest clear step there is its own spot. It must be skipped for the other way round.
LEEROY_TEST(Hazard_ADetourNeverStallsOnTheBotsOwnSpot)
{
    std::vector<HazardZone> zones{{-20.4f, 18.0f, 0, 9.3f, 1}, {-29.8f, 18.5f, 0, 10.6f, 2}};
    HazardPoint const from{-22.1f, 30.83f, 0};
    HazardPoint const goal{-21.2f, -5.0f, 0};
    for (float reach : {0.5f, 1.0f, 1.5f})
    {
        for (auto const& w : HazardDetour(from, goal, zones, reach))
            CHECK(Dist(from, w) >= kHazardDetourMinStepYards);
        int legs = 0;
        WalkRound(from, goal, zones, reach, legs);
        CHECK(legs < 20);
    }
}

namespace
{
// A fixed generator, so the layouts are the same on every compiler.
struct Layouts
{
    std::uint32_t state;
    float Next(float low, float high)
    {
        state = state * 1664525u + 1013904223u;
        return low + (high - low) * static_cast<float>(state >> 8) / static_cast<float>(1u << 24);
    }
};

enum class Walk { Reached, Stalled, Wandered };

// Follow as the filter drives it: a waypoint is kept until the bot is within `step` of it, a new one comes from
// HazardDetour, and with none the bot walks straight at its goal; 0.7 yards a tick. Stalled means follow would
// stand still short of the goal: playerbots walks only while the distance from the bot's edge (centre distance
// less its reach) exceeds the 1.5-yard follow distance.
Walk FollowWalk(HazardPoint bot, HazardPoint goal, std::vector<HazardZone> const& zones, float reach, float step,
    int& noProgress)
{
    std::optional<HazardPoint> kept;
    HazardDetourTrack track;
    for (int tick = 0; tick < 4000; ++tick)
    {
        if (Dist(bot, goal) - reach <= 1.5f)
            return Walk::Reached;
        if (kept && (Dist(bot, *kept) <= step || !HazardSegmentClear(bot, *kept, zones, reach)))
            kept.reset();
        if (!kept && !HazardSegmentClear(bot, goal, zones, reach) && !HazardAt(bot, zones, reach)
            && HazardDetourAllowed(track, bot, goal))
        {
            auto const waypoints = HazardDetour(bot, goal, zones, reach, step);
            if (!waypoints.empty())
            {
                kept = waypoints.front();
                if (Dist(bot, *kept) < step - 0.001f)
                    ++noProgress;
            }
        }
        HazardPoint const target = kept.value_or(goal);
        float const left = Dist(bot, target);
        if (left - reach <= 1.5f)
            return Walk::Stalled;
        float const move = std::min(0.7f, left);
        bot.x += (target.x - bot.x) / left * move;
        bot.y += (target.y - bot.y) / left * move;
    }
    return Walk::Wandered;
}
}

LEEROY_TEST(Hazard_RandomFieldsNeverStallAFollower)
{
    Layouts random{20261114u};
    int reached = 0, stalled = 0, wandered = 0, noProgress = 0, runs = 0;
    for (int layout = 0; layout < 4000; ++layout)
    {
        std::vector<HazardZone> zones;
        int const count = 1 + static_cast<int>(random.Next(0.0f, 3.999f));
        for (int i = 0; i < count; ++i)
            zones.push_back({random.Next(-30, 30), random.Next(-30, 30), 0, random.Next(2, 12),
                static_cast<std::uint64_t>(i + 1)});
        float const reach = random.Next(0.4f, 1.5f);
        auto const clearPoint = [&]() -> std::optional<HazardPoint>
        {
            for (int tries = 0; tries < 50; ++tries)
            {
                HazardPoint const p{random.Next(-50, 50), random.Next(-50, 50), 0};
                if (HazardClear(p, zones, reach))
                    return p;
            }
            return std::nullopt;
        };
        auto const start = clearPoint();
        auto const goal = clearPoint();
        if (!start || !goal || Dist(*start, *goal) < 10.0f)
            continue;
        ++runs;
        switch (FollowWalk(*start, *goal, zones, reach, HazardDetourStep(1.5f, reach), noProgress))
        {
            case Walk::Reached: ++reached; break;
            case Walk::Stalled: ++stalled; break;
            case Walk::Wandered: ++wandered; break;
        }
    }
    CHECK(runs > 3000);
    CHECK_EQ(noProgress, 0);
    CHECK_EQ(stalled, 0);
    CHECK_EQ(wandered, 0);
    CHECK_EQ(reached, runs);
}

LEEROY_TEST(Hazard_DetoursGiveUpOnlyWhenTheyStopGainingOnTheGoal)
{
    HazardDetourTrack track;
    HazardPoint const goal{100, 0, 0};
    CHECK(HazardDetourAllowed(track, {0, 0, 0}, goal));
    for (int leg = 1; leg <= 10; ++leg) // steady gains never give up
        CHECK(HazardDetourAllowed(track, {static_cast<float>(leg) * 5.0f, 3, 0}, goal));
    for (std::uint32_t leg = 0; leg < kHazardDetourIdleLegs; ++leg) // circling at the same distance
        CHECK(HazardDetourAllowed(track, {50, leg % 2 ? 4.0f : -4.0f, 0}, goal));
    CHECK(!HazardDetourAllowed(track, {50, 4, 0}, goal));
    CHECK(!HazardDetourAllowed(track, {10, 0, 0}, goal)); // given up for this goal
    CHECK(HazardDetourAllowed(track, {50, 4, 0}, {100, 10, 0})); // he moved: a fresh start
}

// A pocket between four hazards from the random fields: the greedy waypoints alternated for ever.
LEEROY_TEST(Hazard_APocketBetweenHazardsEndsInAStraightWalk)
{
    std::vector<HazardZone> zones{{6.8f, -20.5f, 0, 6.1f, 1}, {-4.4f, 11.7f, 0, 7.1f, 2}, {5.4f, -7.1f, 0, 10.3f, 3},
        {-12.3f, -15.7f, 0, 7.4f, 4}};
    int noProgress = 0;
    CHECK(FollowWalk({-23.7f, 31.1f, 0}, {41.0f, -41.7f, 0}, zones, 1.33f, HazardDetourStep(1.5f, 1.33f),
        noProgress) == Walk::Reached);
    CHECK_EQ(noProgress, 0);
}

LEEROY_TEST(Hazard_DetourStepsClearFollowsOwnStopDistance)
{
    CHECK_EQ(HazardDetourStep(1.5f, 1.5f), 3.5f); // a player: 1.5 follow distance from his 1.5-yard edge
    CHECK_EQ(HazardDetourStep(0.5f, 0.4f), kHazardDetourMinStepYards);
    CHECK_EQ(HazardDetourStep(3.0f, 1.0f), 4.5f);
}

// Re-review 2 of #296: a first waypoint 2.7 yards off cleared the old 2.5-yard step but not follow's stop
// distance (1.5 beyond the bot's 1.5-yard reach), so follow never walked to it.
LEEROY_TEST(Hazard_AWaypointInsideFollowsStopDistanceIsNeverTaken)
{
    std::vector<HazardZone> zones{{3.8f, -13.3f, 0, 10.3f, 1}, {-28.5f, 18.3f, 0, 11.5f, 2},
        {-10.4f, 15.1f, 0, 11.3f, 3}, {-9.6f, 4.4f, 0, 6.2f, 4}};
    HazardPoint const from{-14.5f, 29.1f, 0};
    HazardPoint const goal{2.6f, -20.1f, 0};
    float const reach = 1.5f;
    float const step = HazardDetourStep(1.5f, reach);
    for (auto const& w : HazardDetour(from, goal, zones, reach, step))
        CHECK(Dist(from, w) - reach > 1.5f);
    int noProgress = 0;
    CHECK(FollowWalk(from, goal, zones, reach, step, noProgress) == Walk::Reached);
    CHECK_EQ(noProgress, 0);
}

// Ruby Sanctum, heroic 25-man Halion: a Living Inferno is a selectable add, so stock's trigger npc case never sees
// its Blazing Aura (75885 -> 75886, 75887 on 25-man, 15 yards).
LEEROY_TEST(Hazard_OnlyTheMeasuredAddsBurningAurasAreHeld)
{
    CHECK(HeldAuraHazard(Ids(75886, 75886)));
    CHECK(HeldAuraHazard(Ids(75887, 75886))); // the 25-man tick by its 10-man twin
    CHECK(HeldAuraHazard(Ids(75887)));
    CHECK(!HeldAuraHazard(Ids(74717, 74717))); // a meteor flame: a trigger npc, stock's own case
    CHECK(!HeldAuraHazard(Ids(69789, 69789))); // Ooze Flood: a large hazard, not an add's aura
    CHECK(!HeldAuraHazard(Ids(0)));
    CHECK_EQ(HazardHeldAuraRadius(Ids(75887, 75886), 15.0f, 1.5f, false), 16.5f); // its own reach counts
    CHECK_EQ(HazardHeldAuraRadius(Ids(75887, 75886), 15.0f, 1.5f, true), 0.0f);   // whitelisted: never
    CHECK_EQ(HazardHeldAuraRadius(Ids(1234), 15.0f, 1.5f, false), 0.0f);          // any other add's aura
    CHECK_EQ(HazardHeldAuraRadius(Ids(75886), 0.0f, 1.5f, false), 0.0f);
    CHECK_EQ(HazardHeldAuraRadius(Ids(75886), 36.0f, 1.5f, false), 0.0f); // past the large cap
}

LEEROY_TEST(Hazard_ATankHoldsAnAddInItsOwnFire)
{
    HazardZone fire{0, 0, 0, 4.5f, 1};
    HazardZone inferno{10, 0, 0, 16.5f, 2};
    inferno.held = true;
    std::vector<HazardZone> const zones{fire, inferno};
    CHECK(HazardApplies(inferno, 1, false));
    CHECK(!HazardApplies(inferno, 1, true));
    CHECK(HazardApplies(fire, 1, true)); // a tank still keeps out of ground fire
    auto const mine = HazardZonesFor(zones, 1, true);
    CHECK_EQ(mine.size(), std::size_t(1));
    CHECK_EQ(mine.front().id, std::uint64_t(1));
    CHECK_EQ(HazardZonesFor(zones, 1, false).size(), std::size_t(2));

    // A healer beside the inferno steps out of its fire; its tank stays.
    HazardPoint const at{14, 0, 0};
    auto const exits = HazardExitSpots(at, std::nullopt, at, HazardZonesFor(zones, 1, false), kReach, 3);
    CHECK(!exits.empty());
    for (auto const& spot : exits)
        CHECK(Dist(spot, {10, 0, 0}) >= 16.5f + kReach + kHazardMarginYards);
    CHECK(HazardExitSpots(at, std::nullopt, at, HazardZonesFor(zones, 1, true), kReach, 3).empty());
}

LEEROY_TEST(Hazard_AZoneInAnotherPhaseNeverConcernsABody)
{
    // Halion's realms: the physical realm is phase 1, the twilight realm 32; heroic combustions burn in both (33).
    HazardZone physical{0, 0, 0, 3, 1, 1};
    HazardZone twilight{0, 0, 0, 6, 2, 32};
    HazardZone both{20, 0, 0, 6, 3, 33};
    HazardZone any{40, 0, 0, 3, 4, 0};
    std::vector<HazardZone> const zones{physical, twilight, both, any};
    std::vector<std::uint64_t> ids;
    for (auto const& zone : HazardZonesFor(zones, 32, false))
        ids.push_back(zone.id);
    CHECK(ids == std::vector<std::uint64_t>({2, 3, 4}));
    ids.clear();
    for (auto const& zone : HazardZonesFor(zones, 1, false))
        ids.push_back(zone.id);
    CHECK(ids == std::vector<std::uint64_t>({1, 3, 4}));
    // The crater in the physical realm is no hazard to a twilight body standing on the same spot.
    CHECK(!HazardAt({0, 0, 0}, HazardZonesFor({physical}, 32, false), kReach).has_value());
    CHECK(HazardAt({0, 0, 0}, HazardZonesFor({physical}, 1, false), kReach).has_value());
}

// Review of #392: a follow goal memoised in one realm must not be reused in the other, nor across a tank reading.
LEEROY_TEST(Hazard_AnAnswerIsMemoisedPerPhaseAndTankReading)
{
    std::uint64_t const physical = HazardSelectionKey(7, 1, false);
    CHECK_EQ(physical, HazardSelectionKey(7, 1, false));
    CHECK(physical != HazardSelectionKey(7, 32, false)); // into the twilight realm
    CHECK(physical != HazardSelectionKey(7, 1, true));   // now read as a tank
    CHECK(physical != HazardSelectionKey(8, 1, false));  // the zones changed
    CHECK(HazardSelectionKey(1, 0xFFFFFFFFu, true) != HazardSelectionKey(2, 0xFFFFFFFFu, true));
}

// Npcs that go off when a player comes near (2026-11-21: bots walked into the Living Poison of Naxxramas's
// Construct Quarter hall). Measured from the core's scripts and Spell.dbc; see the README.
LEEROY_TEST(Hazard_OnlyTheMeasuredProximityNpcsAreAllowListed)
{
    for (std::uint32_t entry : {16027u, 34362u, 33292u, 39137u})
    {
        auto const rule = ProximityHazardFor(entry);
        CHECK(rule.has_value());
        CHECK_EQ(rule->entry, entry);
    }
    CHECK(!ProximityHazardFor(0).has_value());
    CHECK(!ProximityHazardFor(40681).has_value()); // the Living Inferno: an add a tank holds (HeldAuraHazard)
    CHECK(!ProximityHazardFor(16290).has_value()); // a Fallout Slime: an add the raid kills in its cloud
    CHECK(!ProximityHazardFor(34628).has_value()); // a Concentrated Darkness orb: the raid collects its colour
}

LEEROY_TEST(Hazard_AProximityNpcsZoneIsItsTriggerOrItsLargerBlast)
{
    auto const poison = *ProximityHazardFor(16027);
    auto const mine = *ProximityHazardFor(34362);
    auto const cloud = *ProximityHazardFor(33292);
    auto const trap = *ProximityHazardFor(39137);
    CHECK_EQ(poison.blast, 0u);
    CHECK_EQ(HazardProximityRadius(poison, 5.0f, 1.5f), 1.5f); // Explode's 5 yards would shut its lanes
    CHECK_EQ(mine.blast, 66351u);
    CHECK_EQ(HazardProximityRadius(mine, 3.0f, 1.0f), 3.0f); // the blast beats its 1.9-yard trigger
    CHECK_EQ(HazardProximityRadius(mine, 0.0f, 1.0f), 1.9f); // no spell to read: the trigger still holds
    CHECK_EQ(HazardProximityRadius(cloud, 0.0f, 1.0f), 7.0f); // 6 yards from its edge
    CHECK_EQ(HazardProximityRadius(cloud, 0.0f, -1.0f), 6.0f);
    CHECK_EQ(trap.blast, 73529u);
    CHECK_EQ(HazardProximityRadius(trap, 10.0f, 1.0f), 10.0f);
    CHECK_EQ(HazardProximityRadius(trap, 40.0f, 1.0f), 3.0f); // a blast past the large cap: its trigger alone
    CHECK_EQ(HazardProximityRadius(ProximityHazardRule{}, 0.0f, 1.0f), 0.0f);
}

LEEROY_TEST(Hazard_NobodyHoldsAProximityNpc)
{
    HazardZone const poison{0, 0, 0, 1.5f, 1};
    CHECK(HazardApplies(poison, 1, true));
    CHECK_EQ(HazardZonesFor({poison}, 1, true).size(), std::size_t(1));
    CHECK(HazardAt({2.5f, 0, 0}, HazardZonesFor({poison}, 1, true), 1.5f).has_value()); // a tank steps out too
}

LEEROY_TEST(Hazard_AMovingHazardLeadsAlongItsPath)
{
    HazardZone const poison{0, 0, 0, 1.5f, 7, 1};
    HazardZone const led = HazardLeadZone(poison, HazardPoint{0, -20, 0}, 2.5f);
    CHECK(std::fabs(led.x) < 0.001f);
    CHECK(std::fabs(led.y + 1.25f) < 0.001f);      // halfway to where it is in a second
    CHECK(std::fabs(led.radius - 2.75f) < 0.001f); // round both
    CHECK_EQ(led.id, poison.id);
    CHECK_EQ(led.phase, poison.phase);
    HazardZone const close = HazardLeadZone(poison, HazardPoint{0.5f, 0, 0}, 2.5f); // never past its path's point
    CHECK(std::fabs(close.x - 0.25f) < 0.001f);
    CHECK(std::fabs(close.radius - 1.75f) < 0.001f);
    CHECK(HazardLeadZone(poison, std::nullopt, 2.5f) == poison);
    CHECK(HazardLeadZone(poison, HazardPoint{0, -20, 0}, 0.0f) == poison);
    CHECK(HazardLeadZone(poison, HazardPoint{0, -20, 0}, std::nanf("")) == poison);
    CHECK(HazardLeadZone(poison, HazardPoint{0, 0, 0}, 2.5f) == poison); // at its point already
    CHECK(led.moving && close.moving && !poison.moving);
}

// A walk near a slime walking south at 2.5 yards a second, judged as both move (the dojo's after-run 4: a bot that
// crossed a lane a yard in front of one set it off, the led circle being clear at the start).
LEEROY_TEST(Hazard_AWalkIsJudgedAgainstWhereAMovingNpcGoes)
{
    HazardZone const slime = HazardLeadZone({0, 0, 0, 1.5f, 1}, HazardPoint{0, -40, 0}, 2.5f);
    float const reach = 1.5f;
    std::vector<HazardZone> const zones{slime};
    // Its led circle (2.75 yards round a point 1.25 ahead) leaves this line clear, but it comes down onto the bot.
    CHECK(Dist({0, -6, 0}, {slime.x, slime.y, 0}) > slime.radius + reach);
    CHECK(!HazardSegmentClear({-10, -6, 0}, {10, -6, 0}, zones, reach));
    CHECK(HazardSegmentClear({-10, 6, 0}, {10, 6, 0}, zones, reach)); // behind it: it has gone
    CHECK(!HazardSegmentClear({-10, -8, 0}, {0, -8, 0}, zones, reach)); // stopping in its way: it arrives
    CHECK(HazardSegmentClear({-10, -8, 0}, {-5, -8, 0}, zones, reach)); // stopping off its way
    HazardZone parked = slime;
    parked.until = 0.0f; // at its path's end: it stays
    CHECK(HazardSegmentClear({-10, -8, 0}, {0, -8, 0}, {parked}, reach));
}

// A bot waits for a gap only where no slime comes within 2 s; beside a lane with one coming it steps aside
// instead of leaving itself to the exit.
LEEROY_TEST(Hazard_ABotWaitsOnlyWhereNoSlimeComes)
{
    float const reach = 1.5f;
    // A lane running south along x = 0 and a slime 3 yards north of the bot's latitude, coming.
    HazardZone const slime = HazardLeadZone({0, 3, 0, 1.5f, 1}, HazardPoint{0, -40, 0}, 2.5f);
    std::vector<HazardZone> const zones{slime};
    HazardPoint const beside{4, 0, 0};
    CHECK(!HazardAt(beside, zones, reach).has_value()); // not in its zone yet
    CHECK(!HazardStandClear(beside, zones, reach));      // but in its way within 2 s
    HazardPoint const goal{-30, 0, 0};                   // across the lane: no walk gets ahead of it
    auto const leg = HazardMovingLeg(beside, goal, std::nullopt, zones, reach, 3.5f);
    CHECK(leg.has_value());
    CHECK(Dist(*leg, beside) > 1.0f);                    // a step, not a wait on the spot
    CHECK(leg->x >= 4.5f);                               // its radius, the reach and the margin from the lane
    CHECK(HazardStandClear(*leg, zones, reach));
    // Well clear of the lane it waits where it stands.
    HazardPoint const back{9, 0, 0};
    CHECK(HazardStandClear(back, zones, reach));
    auto const wait = HazardMovingLeg(back, goal, std::nullopt, zones, reach, 3.5f);
    CHECK(wait.has_value() && Dist(*wait, back) < 0.01f);
}

// A slime that walks onto a bot again and again is no mover walking the bot back in: never counted, never yielded.
LEEROY_TEST(Hazard_AMovingHazardNeverYieldsTheExit)
{
    HazardZone slime{0, 0, 0, 1.5f, 5};
    slime.moving = true;
    HazardZone const pool{0, 0, 0, 4, 6};
    HazardExitGuard guard;
    for (std::uint64_t now = 0; now < 10000; now += 1000)
    {
        guard.standing.clear(); // stood clear, then the slime walked onto it again
        CHECK(NoteHazardZoneEntry(guard, {slime}, now) == HazardEntry::Exit);
    }
    CHECK(!guard.zones.contains(5));
    // Walked back into the pool where the slime is, the pool's entries count as ever, but the bot still steps out.
    for (std::uint64_t now : {11000u, 12000u, 13000u})
    {
        guard.standing.clear();
        CHECK(NoteHazardZoneEntry(guard, {slime, pool}, now) == HazardEntry::Exit);
    }
    CHECK(HazardExitYielded(guard, {6}, 13000));
    CHECK(!HazardExitYielded(guard, {5, 6}, 13000));
    CHECK(NoteHazardZoneEntry(guard, {pool}, 14000) == HazardEntry::Yielded); // the pool alone is let through
}

LEEROY_TEST(Hazard_DistantMotionStillCrossesAndBoundaryTouchesStillBlock)
{
    HazardZone const fast = HazardLeadZone({0, 31, 0, 1.5f, 1}, HazardPoint{0, -30, 0}, 20.0f);
    // The current/led circle misses the entire segment; its later trajectory does not.
    CHECK(fast.y - fast.radius > 1.0f);
    CHECK(!HazardSegmentClear({-7, 0, 0}, {7, 0, 0}, {fast}, 1.0f));
    CHECK(!HazardSegmentClear({7, 0, 0}, {-7, 0, 0}, {fast}, 1.0f));
    CHECK(!HazardSegmentClear({-7, 0, 0}, {7, 0, 0}, {{0, 3, 0, 2, 2}}, 1.0f));
    CHECK(HazardSegmentClear({-7, 0, 0}, {7, 0, 0}, {{0, 3.01f, 0, 2, 2}}, 1.0f));
    CHECK(HazardSegmentClear({-7, 0, 0}, {7, 0, 0}, {{1000, 1000, 0, 2, 3}}, 1.0f));
}

LEEROY_TEST(Hazard_StepAsideTriesReachableSpotsAndNeverReturnsAnUncheckedGoal)
{
    HazardPoint const at{4, 0, 0}, goal{-30, 0, 0};
    HazardZone const slime = HazardLeadZone({0, 3, 0, 1.5f, 1}, HazardPoint{0, -40, 0}, 2.5f);
    auto const blocked = HazardMovingLeg(at, goal, std::nullopt, {slime}, 1.5f, 3.5f,
        [](HazardPoint const&) { return false; });
    CHECK(blocked.has_value());
    CHECK(Dist(*blocked, at) < 0.01f);
    // A wall closes the nearest candidate but leaves the north side reachable.
    auto const around = HazardMovingLeg(at, goal, std::nullopt, {slime}, 1.5f, 3.5f,
        [](HazardPoint const& point) { return point.y > 0.4f; });
    CHECK(around.has_value());
    CHECK(around->y > 0.4f);
    CHECK(HazardStandClear(*around, {slime}, 1.5f));
}

// Every hold on the bot's own spot says why, for the routes line: a slime shuts the walk across its lane (Shut), or
// the bot stands in a slime's way with no reachable step aside (Threat). A leg is no hold.
LEEROY_TEST(Hazard_AHoldOnTheBotsOwnSpotSaysWhy)
{
    float const reach = 1.5f;
    HazardZone const slime = HazardLeadZone({0, 3, 0, 1.5f, 1}, HazardPoint{0, -40, 0}, 2.5f);
    std::vector<HazardZone> const zones{slime};
    auto const refuse = [](HazardPoint const&) { return false; };
    HazardPoint const back{9, 0, 0}, beside{4, 0, 0}, across{-30, 0, 0}, away{40, 0, 0};
    HazardLegReason why = HazardLegReason::None;
    // Across the lane with the slime coming: it waits where it stands, whatever the navmesh says.
    auto const shut = HazardMovingLeg(back, across, std::nullopt, zones, reach, 3.5f, refuse, &why);
    CHECK(shut.has_value() && Dist(*shut, back) < 0.01f);
    CHECK(why == HazardLegReason::Shut);
    // In the slime's way, with every step aside refused.
    auto const threat = HazardMovingLeg(beside, across, std::nullopt, zones, reach, 3.5f, refuse, &why);
    CHECK(threat.has_value() && Dist(*threat, beside) < 0.01f);
    CHECK(why == HazardLegReason::Threat);
    // A leg is no hold.
    auto const leg = HazardMovingLeg(back, away, std::nullopt, zones, reach, 3.5f, {}, &why);
    CHECK(leg.has_value() && Dist(*leg, back) > 1.0f);
    CHECK(why == HazardLegReason::None);
}

// A hold is for a slime, never for the navmesh (2026-12-19, Naxxramas's Living Poison hall): from a spot against a
// ledge every straight leg toward him hits it, and the bot stood still while any slime was within 20 yards. Where
// the walk is clear and only the navmesh refuses it, and no slime comes onto the bot's spot, follow walks the core's
// own path (nullopt), guarded each tick as before.
LEEROY_TEST(Hazard_ABotOnlyTheNavmeshRefusesFollowsTheCoresOwnPath)
{
    float const reach = 1.5f;
    HazardZone const slime = HazardLeadZone({0, 3, 0, 1.5f, 1}, HazardPoint{0, -40, 0}, 2.5f);
    std::vector<HazardZone> const zones{slime};
    auto const refuse = [](HazardPoint const&) { return false; };
    HazardLegReason why = HazardLegReason::None;
    // Walking away from the lane, with every candidate refused.
    HazardPoint const back{9, 0, 0}, away{40, 0, 0};
    CHECK(HazardStandClear(back, zones, reach));
    CHECK(HazardMovingLeg(back, away, std::nullopt, zones, reach, 3.5f).has_value()); // the leg engages here
    CHECK(!HazardMovingLeg(back, away, std::nullopt, zones, reach, 3.5f, refuse, &why).has_value());
    CHECK(why == HazardLegReason::Refused);
    // Toward the lane, where the first leg ends clear short of it but the navmesh refuses it: the slime farther on
    // does not hold a bot no slime comes near. It is a mixed yield (RefusedShut): the straight walk meets the slime
    // farther on, and only the exit's guard carries the core's path past it.
    HazardPoint const wide{14, 0, 0}, across{-30, 0, 0};
    CHECK(HazardStandClear(wide, zones, reach));
    auto const leg = HazardMovingLeg(wide, across, std::nullopt, zones, reach, 3.5f);
    CHECK(leg.has_value() && Dist(*leg, wide) > 1.0f);
    CHECK(!HazardMovingLeg(wide, across, std::nullopt, zones, reach, 3.5f, refuse, &why).has_value());
    CHECK(why == HazardLegReason::RefusedShut);
    // A slime that shuts the walk before any spot to stand on still holds it.
    auto const shut = HazardMovingLeg(back, across, std::nullopt, zones, reach, 3.5f, refuse, &why);
    CHECK(shut.has_value() && Dist(*shut, back) < 0.01f);
    CHECK(why == HazardLegReason::Shut);
}

// A ray the navmesh cut short refuses every farther point along it without a check of its own, so the six checks
// an answer gets reach the step-aside spots; nearer points and other directions still get theirs.
LEEROY_TEST(Hazard_ARayCutShortRefusesItsFartherPointsUnchecked)
{
    HazardPoint const at{10, 5, 0};
    std::vector<HazardCutRay> cut;
    CHECK(!HazardOnCutRay(cut, at, {6, 5, 0}));
    HazardNoteCutRay(cut, at, at); // the bot's own spot cuts nothing
    CHECK(cut.empty());
    HazardNoteCutRay(cut, at, {6, 5, 0}); // 4 yards west, cut short
    CHECK(HazardOnCutRay(cut, at, {6, 5, 0}));
    for (float x = 5.0f; x > -30.0f; x -= 1.0f)
        CHECK(HazardOnCutRay(cut, at, {x, 5, 0}));
    CHECK(!HazardOnCutRay(cut, at, {7, 5, 0}));  // nearer: the boundary may lie beyond it
    CHECK(!HazardOnCutRay(cut, at, {6, 7, 0}));  // another direction
    CHECK(!HazardOnCutRay(cut, at, {14, 5, 0})); // the other way
    // A leg's points, as HazardMovingLeg makes them: one cut 4 yards out covers the rest of the leg.
    HazardPoint const goal{-20, -25, 3};
    float const length = std::hypot(goal.x - at.x, goal.y - at.y);
    auto const along = [&](float yards)
    {
        float const part = yards / length;
        return HazardPoint{at.x + (goal.x - at.x) * part, at.y + (goal.y - at.y) * part, at.z + (goal.z - at.z) * part};
    };
    std::vector<HazardCutRay> leg;
    HazardNoteCutRay(leg, at, along(4.0f));
    for (float yards = 5.0f; yards <= length; yards += 1.0f)
        CHECK(HazardOnCutRay(leg, at, along(yards)));
    CHECK(!HazardOnCutRay(leg, at, along(3.5f)));
    // The step-aside rings (AsideSpots): ring 2 cut in one direction covers rings 4 to 10 in it, and no other.
    float const angle = 2.0f * 3.14159265f * 3.0f / 16.0f;
    auto const ring = [&](float yards, float a)
    { return HazardPoint{at.x + yards * std::cos(a), at.y + yards * std::sin(a), at.z}; };
    std::vector<HazardCutRay> aside;
    HazardNoteCutRay(aside, at, ring(2.0f, angle));
    for (float yards : {4.0f, 6.0f, 8.0f, 10.0f})
    {
        CHECK(HazardOnCutRay(aside, at, ring(yards, angle)));
        CHECK(!HazardOnCutRay(aside, at, ring(yards, angle + 2.0f * 3.14159265f / 16.0f)));
    }
}

// In combat a navmesh refusal holds the bot (review r1 I2): follow records its path at the escape's own priority, so
// a long core path would keep the exit's escape waiting for it (playerbots' MaxWaitForMove, up to 5 s).
LEEROY_TEST(Hazard_InCombatTheNavmeshHoldsABotItWouldGiveBackOutOfCombat)
{
    float const reach = 1.5f;
    HazardZone const slime = HazardLeadZone({0, 3, 0, 1.5f, 1}, HazardPoint{0, -40, 0}, 2.5f);
    std::vector<HazardZone> const zones{slime};
    auto const refuse = [](HazardPoint const&) { return false; };
    HazardLegReason why = HazardLegReason::None;
    HazardPoint const back{9, 0, 0}, away{40, 0, 0}, wide{14, 0, 0}, across{-30, 0, 0};
    auto const pure = HazardMovingLeg(back, away, std::nullopt, zones, reach, 3.5f, refuse, &why, false);
    CHECK(pure.has_value() && Dist(*pure, back) < 0.01f);
    CHECK(why == HazardLegReason::Refused);
    auto const mixed = HazardMovingLeg(wide, across, std::nullopt, zones, reach, 3.5f, refuse, &why, false);
    CHECK(mixed.has_value() && Dist(*mixed, wide) < 0.01f);
    CHECK(why == HazardLegReason::RefusedShut);
    // A leg the navmesh allows is a leg in combat too, and a slime's shut walk holds as ever.
    auto const leg = HazardMovingLeg(back, away, std::nullopt, zones, reach, 3.5f, {}, &why, false);
    CHECK(leg.has_value() && Dist(*leg, back) > 1.0f);
    CHECK(why == HazardLegReason::None);
    auto const shut = HazardMovingLeg(back, across, std::nullopt, zones, reach, 3.5f, refuse, &why, false);
    CHECK(shut.has_value() && Dist(*shut, back) < 0.01f);
    CHECK(why == HazardLegReason::Shut);
}

// The exit judges the walk along the path under way, never the straight line to its final end (review r1 I1): a
// yielded follow path bends round a ledge, and that line can leave the lane clear while the path runs on into the
// slime. HazardJob takes the path from the spline's points still ahead (WalkUnderWay).
LEEROY_TEST(Hazard_AThreatIsJudgedAlongThePathUnderWayNotTheLineToItsEnd)
{
    float const reach = 1.5f;
    HazardZone const slime = HazardLeadZone({0, 10, 0, 1.5f, 1}, HazardPoint{0, -40, 0}, 2.5f); // walking south
    std::vector<HazardZone> const zones{slime};
    HazardPoint const parked{0, 0, 0};
    // The path runs up the lane toward the slime, then bends off it to its end beside the lane.
    std::vector<HazardPoint> const bent{{0, 6, 0}, {8, 6, 0}};
    CHECK(!HazardMovingThreat(parked, WalkTo(bent.back()), zones, reach)); // the line to its end would stand down
    CHECK(HazardMovingThreat(parked, bent, zones, reach)); // the path itself walks up the lane to meet it
}

// The core lays a path point every 4 yards or so (review r1fix N1): a walk across a lane is judged on the whole
// crossing, out to kHazardMovingNearYards, not on the step under way, which ends mid-lane. Each later step is judged
// with the slime where it will be when the bot gets there.
LEEROY_TEST(Hazard_AWalkAcrossALaneIsJudgedOnTheWholeCrossingNotTheStepUnderWay)
{
    float const reach = 1.5f;
    HazardPoint const west{-3, 0, 0}; // inside the lane's margin, west of its line
    std::vector<HazardPoint> const across{{1, 0, 0}, {5, 0, 0}, {9, 0, 0}};
    HazardZone const coming = HazardLeadZone({0, 8, 0, 1.5f, 1}, HazardPoint{0, -40, 0}, 2.5f);
    CHECK(HazardMovingThreat(west, WalkTo(across.front()), {coming}, reach)); // the step alone ends in the lane
    CHECK(!HazardMovingThreat(west, across, {coming}, reach)); // the crossing reaches the far side first
    // Nearer, the slime reaches the crossing's second step by the time the bot does: the crossing is no way out.
    HazardZone const close = HazardLeadZone({0, 6.5f, 0, 1.5f, 1}, HazardPoint{0, -40, 0}, 2.5f);
    CHECK(HazardMovingThreat(west, across, {close}, reach));
}

// A path heading away from the slime stands the threat down once it reaches a spot to wait on, though the step under
// way ends inside the lane's margin; one heading up the lane to meet it does not.
LEEROY_TEST(Hazard_APathHeadingAwayFromASlimeIsNoThreat)
{
    float const reach = 1.5f;
    HazardZone const slime = HazardLeadZone({0, 10, 0, 1.5f, 1}, HazardPoint{0, -40, 0}, 2.5f); // walking south
    std::vector<HazardZone> const zones{slime};
    HazardPoint const parked{0, 0, 0};
    std::vector<HazardPoint> const away{{2, 0, 0}, {6, 0, 0}, {10, 0, 0}};
    CHECK(HazardMovingThreat(parked, WalkTo(away.front()), zones, reach));
    CHECK(!HazardMovingThreat(parked, away, zones, reach));
    std::vector<HazardPoint> const toward{{0, 3, 0}, {0, 7, 0}};
    CHECK(HazardMovingThreat(parked, toward, zones, reach));
}

// A hold is timed from its first held answer; one more than kHazardHoldGapMs after the last begins a fresh hold.
LEEROY_TEST(Hazard_AHoldIsTimedFromItsFirstHeldAnswer)
{
    HazardHoldClock clock;
    CHECK_EQ(HazardHoldFor(clock, 10000), std::uint64_t{0});
    CHECK_EQ(HazardHoldFor(clock, 10400), std::uint64_t{400});
    CHECK_EQ(HazardHoldFor(clock, 10400 + kHazardHoldGapMs), std::uint64_t{400} + kHazardHoldGapMs);
    // Its AI kept it busy past the gap: a fresh hold from here.
    std::uint64_t const later = 10400 + 2 * kHazardHoldGapMs + 1;
    CHECK_EQ(HazardHoldFor(clock, later), std::uint64_t{0});
    CHECK_EQ(HazardHoldFor(clock, later + 300), std::uint64_t{300});
}

// An exit planned again and again inside the same zones is one entry; a bot another mover walks from one
// overlapping zone into the other and back, never out of both, enters each in turn (review of #424).
LEEROY_TEST(Hazard_OnlyAZoneNewlyEnteredCountsTowardTheYield)
{
    HazardZone const a{0, 0, 0, 4, 1};
    HazardZone const b{6, 0, 0, 4, 2};
    HazardExitGuard guard;
    std::uint64_t now = 1000;
    for (int replan = 0; replan < 10; ++replan)
        CHECK(NoteHazardZoneEntry(guard, {a}, now += 100) == HazardEntry::Exit);
    CHECK_EQ(guard.zones.at(1).exits, 1u);
    std::vector<std::vector<HazardZone>> const turns{{a, b}, {b}, {b, a}, {a}, {a, b}, {b}, {b, a}, {a}, {a, b}};
    std::vector<HazardEntry> seen;
    for (auto const& inside : turns)
        seen.push_back(NoteHazardZoneEntry(guard, inside, now += 1000));
    for (std::size_t i = 0; i < 6; ++i)
        CHECK(seen[i] == HazardEntry::Exit);
    CHECK(seen[6] == HazardEntry::Exit);         // a's third entry yields a, but b is not yielded
    CHECK(seen[7] == HazardEntry::Yielded);      // standing in a alone, a lets it through
    CHECK(seen[8] == HazardEntry::YieldStarts);  // b's third entry
    CHECK(HazardExitYielded(guard, {1, 2}, now));
    // Stood clear, and back in the same zone after the window: a fresh count.
    guard.standing.clear();
    CHECK(NoteHazardZoneEntry(guard, {a}, now + kHazardYieldMs + kHazardExitWindowMs + 1) == HazardEntry::Exit);
}

namespace
{
// instance_naxxramas.cpp LivingPoisonDataList: start, end and despawn; one slime per lane every 5 s, walking at
// 2.5 yards a second (speed_walk 1).
struct PoisonLane
{
    HazardPoint start, end;
    float despawn;
};
PoisonLane const kPoisonLanes[3]{
    {{3128.59f, -3118.81f, 293.346f}, {3130.322f, -3156.51f, 293.324f}, 15.2f},
    {{3154.25f, -3125.7f, 293.43f}, {3144.779f, -3158.416f, 293.324f}, 14.8f},
    {{3175.42f, -3134.86f, 293.34f}, {3158.778f, -3164.201f, 293.312f}, 14.8f},
};
constexpr float kPoisonSpeed = 2.5f;

struct Poison
{
    HazardPoint at;
    std::optional<HazardPoint> next;
    std::uint64_t id;
};

std::vector<Poison> PoisonsAt(float t)
{
    std::vector<Poison> out;
    for (int lane = 0; lane < 3; ++lane)
        for (int wave = 0; static_cast<float>(wave) * 5.0f <= t; ++wave)
        {
            PoisonLane const& l = kPoisonLanes[lane];
            float const age = t - static_cast<float>(wave) * 5.0f;
            if (age >= l.despawn)
                continue;
            float const length = Dist(l.start, l.end);
            float const walked = std::min(length, age * kPoisonSpeed);
            HazardPoint const at{l.start.x + (l.end.x - l.start.x) * walked / length,
                l.start.y + (l.end.y - l.start.y) * walked / length, l.start.z};
            out.push_back({at, walked < length ? std::optional<HazardPoint>(l.end) : std::nullopt,
                static_cast<std::uint64_t>(wave * 3 + lane + 1)});
        }
    return out;
}

// What the scan publishes for them: each slime's zone, led along its lane.
std::vector<HazardZone> PoisonZones(float t)
{
    float const radius = HazardProximityRadius(*ProximityHazardFor(16027), 5.0f, 1.5f);
    std::vector<HazardZone> zones;
    for (Poison const& p : PoisonsAt(t))
        zones.push_back(HazardHaltedZone(HazardLeadZone({p.at.x, p.at.y, p.at.z, radius, p.id}, p.next, kPoisonSpeed)));
    return zones;
}

struct Crossing
{
    bool reached = false;
    float nearest = 1000.0f; // the closest any slime's centre came to the bot's
    int yields = 0;          // ticks a yield left the bot standing in a zone to follow
};

// A bot following him across the hall at 7 yards a second, 0.1 s a tick, as the filter drives it: the zones of
// the last 500 ms pass; standing in one, the exit (kept while clear, entries counted per slime); else follow,
// a detour waypoint kept until reached, blocked or the zones change. `aware` false walks straight, as stock.
Crossing CrossHall(HazardPoint bot, HazardPoint goal, float start, bool aware)
{
    float const reach = 1.5f;
    float const step = HazardDetourStep(1.5f, reach);
    Crossing out;
    std::vector<HazardZone> zones;
    std::optional<HazardPoint> kept, leave;
    HazardDetourTrack track;
    HazardExitGuard guard;
    for (int tick = 0; tick < 600; ++tick)
    {
        float const t = start + static_cast<float>(tick) * 0.1f;
        auto const now = static_cast<std::uint64_t>(t * 1000.0f);
        for (Poison const& p : PoisonsAt(t))
            out.nearest = std::min(out.nearest, Dist(bot, p.at));
        if (Dist(bot, goal) - reach <= 1.5f)
        {
            out.reached = true;
            return out;
        }
        if (aware && tick % 5 == 0)
        {
            zones = PoisonZones(t);
            kept.reset(); // a new version: the memoised waypoint is asked again
        }
        std::vector<HazardZone> inside;
        for (HazardZone const& zone : zones)
            if (InHazard(bot, zone, reach))
                inside.push_back(zone);
        std::optional<HazardPoint> target;
        if (inside.empty())
        {
            leave.reset();
            guard.standing.clear();
        }
        else if (NoteHazardZoneEntry(guard, inside, now) != HazardEntry::Exit)
            ++out.yields; // left to follow
        else if (leave && HazardClear(*leave, zones, reach))
            target = leave;
        else
        {
            // in a zone with no exit yet, or the one chosen was taken by a slime: planned again
            auto const spots = HazardExitSpots(bot, goal, goal, zones, reach, 1);
            leave = spots.empty() ? std::nullopt : std::optional<HazardPoint>(spots.front());
            target = leave;
        }
        if (!target)
        {
            if (kept && (Dist(bot, *kept) <= step || !HazardSegmentClear(bot, *kept, zones, reach)))
                kept.reset();
            if (!kept && inside.empty() && !HazardSegmentClear(bot, goal, zones, reach)
                && HazardDetourAllowed(track, bot, goal))
            {
                auto const waypoints = HazardDetour(bot, goal, zones, reach, step);
                if (!waypoints.empty())
                    kept = waypoints.front();
            }
            target = kept.value_or(goal);
        }
        float const left = Dist(bot, *target);
        if (left > 0.001f)
        {
            float const move = std::min(0.7f, left);
            bot.x += (target->x - bot.x) / left * move;
            bot.y += (target->y - bot.y) / left * move;
        }
    }
    return out;
}
}

// The owner's hallway: three lanes of slimes 12.5 yards apart, each set off at 1.5 yards. Walking straight sets
// them off; with the zones a follower crosses every lane between them, whenever it starts. The paths cross the
// middle of the lanes: a slime that appears on a bot standing at its pipe (a lane's start) is not foreseen.
LEEROY_TEST(Hazard_AFollowerCrossesTheLivingPoisonLanesWithoutSettingOneOff)
{
    int runs = 0, reached = 0, setOff = 0, straightSetOff = 0, yields = 0;
    float nearest = 1000.0f;
    for (float y : {-3140.0f, -3145.0f, -3150.0f})
        for (int offset = 0; offset < 40; ++offset)
        {
            float const start = 20.0f + static_cast<float>(offset) * 0.125f; // every phase of the 5 s waves
            HazardPoint const from{3105.0f, y, 293.3f};
            HazardPoint const goal{3192.0f, y - 3.0f, 293.3f};
            ++runs;
            Crossing const crossing = CrossHall(from, goal, start, true);
            reached += crossing.reached ? 1 : 0;
            setOff += crossing.nearest <= 1.5f ? 1 : 0;
            nearest = std::min(nearest, crossing.nearest);
            yields += crossing.yields;
            straightSetOff += CrossHall(from, goal, start, false).nearest <= 1.5f ? 1 : 0;
        }
    CHECK(straightSetOff > runs / 4); // the hall is a real hazard to a straight walk
    CHECK_EQ(setOff, 0);
    CHECK(nearest > 2.5f); // measured 3.04
    CHECK_EQ(yields, 0);   // a slime walking onto a bot never counts as the bot walking back in
    CHECK_EQ(reached, runs);
}

namespace
{
constexpr float kRunSpeed = 7.0f;

// A bot as playerbots moves it (MovementAction::MoveTo): each move sets out on one leg and commits to it for the
// leg's walk time less the react delay (0.1 s), at most MaxWaitForMove (5 s). Until then a move of the same or a
// lower priority waits (IsWaitingForLastMove), and a move to the same spot is a duplicate for 5 s.
struct Mover
{
    HazardPoint at;
    std::optional<HazardPoint> dest = std::nullopt;
    float until = -1.0f;
    float issued = -10.0f;
    int priority = 0; // 1 follow, 2 avoid aoe

    bool Move(HazardPoint to, int moveAt, float now)
    {
        if (moveAt <= priority && now < until)
            return false;
        if (dest && Dist(*dest, to) < 0.01f && now < issued + 5.0f)
            return false;
        float const length = Dist(at, to);
        if (length < 0.01f)
            return false;
        dest = to;
        issued = now;
        priority = moveAt;
        until = now + std::clamp(length / kRunSpeed - 0.1f, 0.0f, 5.0f);
        return true;
    }

    void Step(float dt)
    {
        if (!dest)
            return;
        float const left = Dist(at, *dest);
        float const move = std::min(left, kRunSpeed * dt);
        if (left > 0.001f)
        {
            at.x += (dest->x - at.x) / left * move;
            at.y += (dest->y - at.y) / left * move;
        }
        if (left - move < 0.001f)
            dest.reset();
    }
};

struct HallRun
{
    int crossings = 0;
    int hits = 0;            // slimes the bot set off
    float nearest = 1000.0f; // the closest any slime's centre came to the bot's
};

// The dojo's Living Poison case (PR #452): the leader stands at one end of the hall, the bot follows him across,
// and once it is within 6 yards he is put at the other end; 70 s. A slime goes off (and is gone) when the bot's
// centre comes within 1.5 yards. Every 0.1 s the bot's AI first steps out of a zone it stands in (avoid aoe, at most
// once a second), else follows: the formation spot beside him moved off the zones, a detour waypoint kept until
// reached or the zones change (follow stops FollowDistance, 1.5, from the bot's edge; with `chaos`, the default formation,
// a spot up to 3.5 yards off and the stop that much wider, drawn afresh every 3 s), and, with `movingRules`, the moving-npc rules (HazardMovingLeg, and no pocket
// given up while a moving npc is the one in the way); without them, as #424 released it. `aware` false walks as stock.
HallRun DojoHall(float start, bool aware, bool movingRules, bool chaos = false, bool withGuard = false)
{
    float const reach = 1.5f;
    float followStop = 1.5f; // Playerbots.FollowDistance
    float step = HazardDetourStep(followStop, reach);
    float dx = 0.0f, dy = 0.0f;
    std::mt19937 draws(static_cast<std::uint32_t>(start * 1000.0f));
    HazardPoint const ends[2]{{3108.0f, -3141.0f, 293.34f}, {3195.0f, -3148.0f, 293.34f}};
    Mover bot{ends[0]};
    int side = 1; // where he stands
    HallRun out;
    std::vector<HazardZone> zones;
    std::vector<std::uint64_t> gone;
    std::optional<HazardPoint> kept, leave;
    HazardDetourTrack track;
    HazardExitGuard guard;
    float lastAvoid = -10.0f;
    float const dt = 0.05f;
    for (int tick = 0; tick < 1400; ++tick)
    {
        float const t = start + static_cast<float>(tick) * dt;
        auto const now = static_cast<std::uint64_t>(t * 1000.0f);
        for (Poison const& p : PoisonsAt(t))
        {
            if (std::find(gone.begin(), gone.end(), p.id) != gone.end())
                continue;
            float const d = Dist(bot.at, p.at);
            out.nearest = std::min(out.nearest, d);
            if (d <= 1.5f)
            {
                ++out.hits;
                gone.push_back(p.id);
            }
        }
        HazardPoint const he = ends[side];
        if (Dist(bot.at, he) < 6.0f)
        {
            ++out.crossings;
            side = 1 - side;
            kept.reset();
        }
        if (aware && tick % 10 == 0)
        {
            zones.clear();
            for (HazardZone const& zone : PoisonZones(t))
                if (std::find(gone.begin(), gone.end(), zone.id) == gone.end())
                    zones.push_back(zone);
            kept.reset(); // a new version: the memoised waypoint is asked again
        }
        if (chaos && tick % 60 == 0) // ChaosFormation: a fresh offset every 3 s, half TooCloseDistance (5) each way
        {
            // mt19937's output is the same everywhere (a distribution's is not): urand(0, 10) by modulo
            dx = (static_cast<float>(draws() % 11) / 10.0f - 0.5f) * 5.0f;
            dy = (static_cast<float>(draws() % 11) / 10.0f - 0.5f) * 5.0f;
            followStop = 1.5f + std::hypot(dx, dy);
            step = HazardDetourStep(followStop, reach);
        }
        if (tick % 2 == 0)
        {
            float const toBot = Dist(he, bot.at);
            HazardPoint goal = toBot > 0.01f ? HazardPoint{he.x + (bot.at.x - he.x) / toBot * 1.5f + dx,
                he.y + (bot.at.y - he.y) / toBot * 1.5f + dy, he.z} : he;
            if (auto const spots = HazardSafeSpots(goal, bot.at, zones, reach, 1); !spots.empty())
                goal = spots.front();
            std::vector<HazardZone> inside;
            for (HazardZone const& zone : zones)
                if (InHazard(bot.at, zone, reach))
                    inside.push_back(zone);
            // With `withGuard`, the exit also guards against moving npcs (HazardMovingThreat), follow's leg being the
            // walk under way unless it is the exit's own.
            std::optional<HazardPoint> heading = bot.dest;
            if (heading && leave && Dist(*heading, *leave) < 2.0f)
                heading.reset();
            bool const threat = withGuard && HazardMovingThreat(bot.at, WalkTo(heading), zones, reach);
            bool const moving = threat
                || std::any_of(inside.begin(), inside.end(), [](HazardZone const& z) { return z.moving; });
            bool avoided = false;
            if (inside.empty() && !threat)
            {
                leave.reset();
                guard.standing.clear();
            }
            else if (t - lastAvoid >= 1.0f && NoteHazardZoneEntry(guard, inside, now) == HazardEntry::Exit)
            {
                if (!leave
                    || !(withGuard && moving ? HazardEscapeClear(bot.at, *leave, zones, reach, true)
                                             : HazardClear(*leave, zones, reach)))
                {
                    auto exits = withGuard && moving ? HazardEscapeSpots(bot.at, goal, zones, reach, 1).spots
                                                     : std::vector<HazardPoint>{};
                    if (exits.empty() && !inside.empty())
                        exits = HazardExitSpots(bot.at, goal, goal, zones, reach, 1);
                    leave = exits.empty() ? std::nullopt : std::optional<HazardPoint>(exits.front());
                }
                if (leave && bot.Move(*leave, 2, t))
                {
                    lastAvoid = t;
                    avoided = true;
                }
            }
            if (!avoided)
            {
                if (kept && (Dist(bot.at, *kept) <= step || !HazardSegmentClear(bot.at, *kept, zones, reach)))
                    kept.reset();
                if (!kept && inside.empty() && !HazardSegmentClear(bot.at, goal, zones, reach)
                    && ((movingRules && HazardFirstCrossingMoves(bot.at, goal, zones, reach)) || HazardDetourAllowed(track, bot.at, goal)))
                {
                    auto const waypoints = HazardDetour(bot.at, goal, zones, reach, step);
                    if (!waypoints.empty())
                        kept = waypoints.front();
                }
                std::optional<HazardPoint> const leg =
                    movingRules ? HazardMovingLeg(bot.at, goal, kept, zones, reach, step) : std::nullopt;
                HazardPoint const target = leg.value_or(kept.value_or(goal));
                if (Dist(bot.at, target) - reach > followStop) // FollowAction::isUseful, from the bot's edge
                    bot.Move(target, 1, t);
            }
        }
        bot.Step(dt);
    }
    return out;
}
}

// The dojo's hall crossing as playerbots drives a bot, legs committed as it commits them, over 200 phases of the
// waves. As #424 released it the zones still set slimes off: slimes stream through the lanes, so the detour soon
// gave a crossing up as a pocket and walked straight. With the moving-npc rules none goes off and no crossing stalls.
LEEROY_TEST(Hazard_TheDojoHallCrossingSetsNoSlimeOff)
{
    int runs = 0, hits = 0, withoutHits = 0, straightHits = 0, fewCrossings = 0;
    float nearest = 1000.0f;
    for (int offset = 0; offset < 200; ++offset)
    {
        float const start = 20.0f + static_cast<float>(offset) * 0.025f; // every phase of the 5 s waves
        ++runs;
        for (bool chaos : {false, true}) // near or arrow; chaos, playerbots' default
            for (bool withGuard : {false, true}) // and with the exit's guard against moving npcs
            {
                HallRun const run = DojoHall(start, true, true, chaos, withGuard);
                hits += run.hits;
                nearest = std::min(nearest, run.nearest);
                fewCrossings += run.crossings < 2 ? 1 : 0;
            }
        withoutHits += DojoHall(start, true, false).hits;
        straightHits += DojoHall(start, false, false).hits;
    }
    CHECK(straightHits > runs);  // stock walks into them
    CHECK(withoutHits > 0);      // #424's rules alone (5)
    CHECK_EQ(hits, 0);
    CHECK(nearest > 2.0f);       // measured 2.37
    CHECK_EQ(fewCrossings, 0);
}

// A bot another mover holds on a slime's lane (dungeon-clear resting or rezzing his group in the hall, 2026-12-05):
// the exit as released waited until the slime's zone reached it, a second or so before it went off. The guard
// moves it while the slime is still on its way, unless the walk it is on leaves in time.
LEEROY_TEST(Hazard_AMovingNpcComingOntoAHeldBotIsAThreatBeforeItArrives)
{
    float const reach = 1.5f;
    HazardZone const slime = HazardLeadZone({0, 10, 0, 1.5f, 1}, HazardPoint{0, -40, 0}, 2.5f); // walking south
    std::vector<HazardZone> const zones{slime};
    HazardPoint const parked{0, 0, 0};
    CHECK(!HazardAt(parked, zones, reach).has_value()); // the released exit does nothing yet
    CHECK(HazardMovingThreat(parked, {}, zones, reach));
    CHECK(!HazardMovingThreat({5, 0, 0}, {}, zones, reach)); // beside the lane, past the margin
    HazardZone const distant = HazardLeadZone({0, 20, 0, 1.5f, 1}, HazardPoint{0, -40, 0}, 2.5f);
    CHECK(!HazardMovingThreat(parked, {}, {distant}, reach)); // more than 2 s away
    HazardZone gone = slime;
    gone.y = -10.0f;
    gone.py = -11.25f; // past the bot, going away
    CHECK(!HazardMovingThreat(parked, {}, {gone}, reach));
    // Another mover walks it off in time.
    CHECK(!HazardMovingThreat(parked, WalkTo(HazardPoint{6, 0, 0}), zones, reach));
    CHECK(HazardMovingThreat(parked, WalkTo(HazardPoint{0, 3, 0}), zones, reach)); // up the lane to meet it: no
    CHECK(HazardMovingThreat({6, 0, 0}, WalkTo(HazardPoint{0, 0, 0}), zones, reach) == false); // its spot is clear
    // Only npcs that move: a zone that stays is the exit's as before.
    CHECK(!HazardMovingThreat(parked, {}, {{0, 3, 0, 1.5f, 2}}, reach));
}

// Out of a slime's lane, never ahead of it: the released exit stepped "straight out" of its led circle, which on
// the lane is down it, where the slime arrives two seconds later; the escape steps aside, away from the slime.
LEEROY_TEST(Hazard_AnEscapeLeavesTheLaneAndNeverWalksAheadOfTheSlime)
{
    float const reach = 1.5f;
    HazardZone const slime = HazardLeadZone({0, 4, 0, 1.5f, 1}, HazardPoint{0, -40, 0}, 2.5f);
    std::vector<HazardZone> const zones{slime};
    HazardPoint const parked{0, 0, 0};
    CHECK(HazardAt(parked, zones, reach).has_value());
    auto const released = HazardExitSpots(parked, std::nullopt, parked, zones, reach, 1);
    CHECK(!released.empty());
    CHECK(std::fabs(released.front().x) < 0.01f && released.front().y < -2.0f); // down the lane
    CHECK(!HazardStandClear(released.front(), zones, reach));                   // where the slime comes
    HazardPoint const toward{-20, 0, 0};
    auto const escapes = HazardEscapeSpots(parked, toward, zones, reach, 3).spots;
    CHECK(escapes.size() == 3u);
    for (HazardPoint const& spot : escapes)
    {
        CHECK(std::fabs(spot.x) >= 4.5f);          // its radius, the reach and the margin off the lane
        CHECK(spot.y <= 0.01f);                     // never toward the slime
        CHECK(HazardStandClear(spot, zones, reach));
        CHECK(HazardEscapeClear(parked, spot, zones, reach));
    }
    CHECK(escapes.front().x < 0.0f); // ties go toward his side
    // Straight across, the slime gains on the bot as it goes: no; under way, only its own radius counts.
    CHECK(!HazardEscapeClear(parked, {6, 0, 0}, zones, reach));
    CHECK(HazardEscapeClear(parked, {6, 0, 0}, zones, reach, true));
    // Never into another lane's slime, nor across a zone that stays.
    HazardZone const other = HazardLeadZone({-8, 2, 0, 1.5f, 2}, HazardPoint{-8, -40, 0}, 2.5f);
    for (HazardPoint const& spot : HazardEscapeSpots(parked, toward, {slime, other}, reach, 8).spots)
        CHECK(std::fabs(spot.x + 8.0f) >= 4.5f && HazardStandClear(spot, {slime, other}, reach));
    HazardZone const pool{-7, -4, 0, 2, 3};
    for (HazardPoint const& spot : HazardEscapeSpots(parked, toward, {slime, pool}, reach, 8).spots)
        CHECK(HazardSegmentClear(parked, spot, {pool}, reach));
    CHECK(!HazardEscapeSpots(parked, toward, zones, reach, 1).kept);
    // Already nearer a slime than its radius plus the reach (the pass as old as it may be): no walk keeps that far,
    // so the escape takes one that never comes nearer, and says so, for the caller's landed re-check.
    HazardZone const close = HazardLeadZone({0, 2.6f, 0, 1.5f, 4}, HazardPoint{0, -40, 0}, 2.5f);
    HazardEscapes const tight = HazardEscapeSpots(parked, toward, {close}, reach, 1);
    CHECK(tight.kept && tight.spots.size() == 1u);
    CHECK(!HazardEscapeClear(parked, tight.spots.front(), {close}, reach));
    CHECK(HazardEscapeClear(parked, tight.spots.front(), {close}, reach, true));
    // An escape under way still never crosses a zone that stays and that it is not in.
    HazardZone const cloud{-3, -3, 0, 1.0f, 5};
    CHECK(!HazardEscapeClear(parked, {-6, -6, 0}, {slime, cloud}, reach, true));
}

namespace
{
// A member of his group in a dungeon-clear run, as playerbots and dungeon-clear move it. Dungeon-clear holds it on a
// slot (follow-tank's MoveFollow, installed straight on the MotionMaster) on every tick avoid aoe does not take. The
// exit takes a tick when MovementAction::MoveTo sets out at combat priority; MoveTo refuses a new spot while the last
// walk's own wait runs (its walk time) and the same spot for MaxWaitForMove (5 s). With `keepTick` (playerbots patch
// 0069) the exit also takes the tick while the bot walks its own last spot, and, its own move being the last
// recorded, clears that wait and duplicate to set out for a fresh answer or after another mover took the bot away.
struct Held
{
    HazardPoint at, slot;
    std::optional<HazardPoint> dest;
    bool exitWalk = false;
    std::optional<HazardPoint> sent;
    float until = -1.0f, issued = -10.0f;
    bool memo = false, moved = false, alive = true;
    float castEnd = -1.0f;   // casting until then: playerbots waits a cast out, so nothing moves it
    float channelEnd = -1.0f; // channelling until then: held where it stands, its AI still turning
    float heldUntil = -1.0f; // group rez holds its AI until then (SetNextCheckDelay)
    float eatUntil = -1.0f;  // sat down to eat and drink: playerbots' food cheat holds its AI until then
    bool rested = false;     // dungeon-clear's Smart Rest holds it: it sits down to eat wherever it stands
    std::uint64_t version = 0;
    HazardPoint asked, answer;
    std::uint64_t askedMs = 0; // when the exit last gave its answer
    HazardExitGuard guard;
};

struct RestRun
{
    int raised = 0;   // runs in which the body stood up
    int setOff = 0;   // slimes a member set off
    int hits = 0;     // members caught in their blasts (5 yards)
    int samples = 0;  // member samples once the walk in is over (10 s on)
    int channels = 0; // channels run to their end
    int cuts = 0;     // channels interrupted
    int channelled = 0; // tenths of a second spent channelling (what the channels' mana and cooldowns bought)
    int nearSlot = 0; // of which within 12 yards of the slot dungeon-clear holds it on
};

// HazardJob's exit for one member, as released (`guardRules` false) or with the moving-npc guard and escapes.
std::optional<HazardPoint> ExitFor(Held& bot, std::vector<HazardZone> const& zones, std::uint64_t version,
    std::uint64_t now, HazardPoint goal, bool guardRules)
{
    float const reach = 1.5f;
    std::vector<HazardZone> inside;
    for (HazardZone const& zone : zones)
        if (InHazard(bot.at, zone, reach))
            inside.push_back(zone);
    std::optional<HazardPoint> heading = bot.dest;
    if (heading && bot.memo && bot.moved && Dist(bot.answer, *heading) < 2.0f)
        heading.reset(); // the exit's own walk
    bool const threat = guardRules && HazardMovingThreat(bot.at, WalkTo(heading), zones, reach);
    if (inside.empty() && !threat)
    {
        bot.memo = false;
        bot.guard.standing.clear();
        return std::nullopt;
    }
    HazardExitPlan const plan = HazardExitPlanFor(NoteHazardZoneEntry(bot.guard, inside, now), threat);
    if (plan == HazardExitPlan::Yield)
    {
        bot.memo = false;
        return std::nullopt;
    }
    bool const moving =
        threat || std::any_of(inside.begin(), inside.end(), [](HazardZone const& z) { return z.moving; });
    if (bot.memo && bot.moved
        && (guardRules && moving ? HazardEscapeClear(bot.at, bot.answer, zones, reach, true)
                                 : HazardClear(bot.answer, zones, reach))
        && Dist(bot.answer, bot.at) <= kHazardMaxShiftYards)
        return bot.answer;
    if (bot.memo && !bot.moved && bot.version == version && Dist(bot.asked, bot.at) < 0.5f)
    {
        bot.askedMs = now; // still no way out, as of now
        return std::nullopt;
    }
    std::vector<HazardPoint> spots;
    if (guardRules && moving) // FirstEscape: no walls here, so the landed spot is the candidate
        spots = HazardEscapeSpots(bot.at, goal, zones, reach, 1).spots;
    if (spots.empty() && !inside.empty() && plan != HazardExitPlan::EscapeOnly)
        spots = HazardExitSpots(bot.at, goal, goal, zones, reach, 1);
    bot.memo = true;
    bot.version = version;
    bot.asked = bot.at;
    bot.askedMs = now;
    bot.moved = !spots.empty();
    if (bot.moved)
        bot.answer = spots.front();
    return bot.moved ? std::optional<HazardPoint>(bot.answer) : std::nullopt;
}

// The exit's last answer for a member as a pass reads it between the member's own turns (HazardJob's ExitStateAt).
HazardExitState ExitStateOf(Held const& bot, std::uint64_t now)
{
    std::optional<HazardExitAnswer> answer;
    if (bot.memo)
        answer = HazardExitAnswer{bot.asked, bot.moved, bot.askedMs};
    return HazardExitStateAt(answer, bot.at, now);
}

// One AI turn of a member (every 0.1 s): the exit (as released, or with the guard), MoveTo's waits and duplicates, and
// with `keepTick` playerbots patch 0069; whenever the exit does not take the turn, dungeon-clear's follow walks the
// member to its slot.
void AiTurn(Held& bot, std::vector<HazardZone> const& zones, std::uint64_t version, std::uint64_t now, float t,
    HazardPoint goal, bool guardRules, bool keepTick)
{
    bool owned = false;
    auto const to = ExitFor(bot, zones, version, now, goal, guardRules);
    if (to)
    {
        bool const waiting = t < bot.until;
        bool const duplicate = bot.sent && Dist(*bot.sent, *to) < 0.01f && t < bot.issued + 5.0f;
        if (!waiting && !duplicate && Dist(bot.at, *to) > 0.01f)
        {
            bot.dest = bot.sent = *to;
            bot.exitWalk = true;
            bot.issued = t;
            bot.until = t + std::min(Dist(bot.at, *to) / kRunSpeed, 5.0f);
            owned = true;
        }
        else if (keepTick)
        {
            // Walking the exit's own last spot: it keeps the tick. Otherwise the last recorded move is the
            // exit's own (dungeon-clear and group rez record none here): its wait and duplicate are cleared
            // and it sets out, for a fresh answer or after another mover took the bot elsewhere.
            if (bot.dest && bot.exitWalk && bot.sent && Dist(*bot.sent, *to) < 0.5f)
                owned = true;
            else if (bot.sent && Dist(bot.at, *to) > 0.01f)
            {
                bot.dest = bot.sent = *to;
                bot.issued = t;
                bot.until = t + std::min(Dist(bot.at, *to) / kRunSpeed, 5.0f);
                bot.exitWalk = true;
                owned = true;
            }
        }
    }
    if (!owned)
    {
        bot.dest = Dist(bot.at, bot.slot) > 1.0f ? std::optional<HazardPoint>(bot.slot) : std::nullopt;
        bot.exitWalk = false;
    }
}

HazardPoint OnLane(int lane, float walked)
{
    PoisonLane const& l = kPoisonLanes[lane];
    float const length = Dist(l.start, l.end);
    return {l.start.x + (l.end.x - l.start.x) * walked / length, l.start.y + (l.end.y - l.start.y) * walked / length,
        l.start.z};
}

// Dungeon-clear rests his group in the hall (2026-12-05 04:59:40, "Smart Rest", then a rez in a lane): the tank
// parked on `lane` `walked` yards from its pipe, six members in a ring 3.5 yards round it, a rezzer by a body lying
// further down the lane and the member it raises standing up on that body for 8 s; 30 s, from the walk in. Each
// 0.05 s a slime goes off
// when a member's centre comes within 1.5 yards and hits every member within 5; each member's AI runs every 0.1 s,
// the scan every 0.5 s (a new version each pass while slimes move).
// `channelRule`: one ring member channels an 8 s spell (Blizzard) each second it is not on an exit walk, held where it
// stands as it channels (its AI still turns, nothing moves it): 0 none; 1 never interrupted (round 2); 2 cut when a
// moving npc would outlast the channel (round 1); 3 cut only when the exit would move it now (HazardCast::Channel).
// `eatRule`: dungeon-clear's Smart Rest (its rest outranks its follow) sits each ring member down where it stands once
// it has reached its slot and the exit does not take its turn, and playerbots' food cheat then holds its AI for 20 s
// (SetActionDuration): 0 no rest; 1 nothing wakes it (as released); 2 each pass wakes a held member the exit would
// move (HazardWakeHeld).
RestRun DcRest(int lane, float walked, float start, bool guardRules, bool keepTick, bool rezCast = false,
    bool castRules = false, int channelRule = 0, int eatRule = 0)
{
    HazardPoint const tank = OnLane(lane, walked);
    HazardPoint const body = OnLane(lane, std::min(walked + 3.0f, 33.0f));
    HazardPoint const goal{3108.0f, -3141.0f, 293.34f}; // his side: he trails at the hall's west end
    std::vector<Held> party;
    // Dungeon-clear walks each member in from the hall's west end to its slot; the raised one stands up on the body.
    auto add = [&](HazardPoint slot)
    {
        Held held;
        float const i = static_cast<float>(party.size());
        held.at = {3110.0f + i * 0.7f, -3139.0f - std::fmod(i, 3.0f) * 1.5f, slot.z};
        held.slot = slot;
        held.dest = slot;
        party.push_back(held);
    };
    add(tank);
    for (int i = 0; i < 6; ++i)
    {
        float const angle = static_cast<float>(i) * 2.39996323f;
        add({tank.x + 3.5f * std::cos(angle), tank.y + 3.5f * std::sin(angle), tank.z});
    }
    add({body.x + 1.5f, body.y, body.z}); // the rezzer, in rez range of the body
    add(body);                            // raised where it died, once no slime stands on the body
    party.back().at = body;
    party.back().dest.reset();
    party.back().alive = false;
    RestRun out;
    // Smart Rest latches the whole ring at once on its slots (the gate wounds and drains it 1.5 s after the clear
    // starts there); a member the exit does not take sits down where it stands.
    if (eatRule)
        for (std::size_t i = 0; i < 7; ++i)
        {
            party[i].at = party[i].slot;
            party[i].dest.reset();
            party[i].rested = true;
        }
    int raised = -1;
    HazardPoint const raisedSlot{tank.x - 2.0f, tank.y + 2.0f, tank.z};
    std::vector<std::uint64_t> gone;
    std::vector<HazardZone> zones;
    std::uint64_t version = 0;
    float const dt = 0.05f;
    for (int tick = 0; tick < 600; ++tick)
    {
        float const t = start + static_cast<float>(tick) * dt;
        auto const now = static_cast<std::uint64_t>(t * 1000.0f);
        Held& corpse = party.back();
        Held& rezzer = party[party.size() - 2];
        std::vector<Poison> const slimes = PoisonsAt(t);
        bool const bodyClear = std::none_of(slimes.begin(), slimes.end(), [&](Poison const& p)
            { return std::find(gone.begin(), gone.end(), p.id) == gone.end() && Dist(p.at, body) < 4.0f; });
        if (rezCast)
        {
            // Group rez (GroupRezJob, each second, once the party has settled on its park): a 10 s rez from where the
            // rezzer stands, motion cleared, once it is in range; with
            // `castRules` only where no moving npc comes before the cast's end plus the escape it then needs (round
            // 2's start rule, HazardMovingComes on the pass's zones; group rez now judges a fresh scan's blasts,
            // HazardBlastComes), and each pass a cast that a moving npc would outlast is interrupted.
            if (rezzer.castEnd >= 0.0f && t >= rezzer.castEnd)
            {
                rezzer.castEnd = -1.0f;
                if (!corpse.alive)
                    raised = -2; // accepted: up as soon as no slime stands on the body
            }
            if (castRules && rezzer.castEnd >= 0.0f && tick % 10 == 0 && HazardInterruptCast(rezzer.at, zones, 1.5f,
                    HazardCast::Preparing, rezzer.castEnd - t, HazardExitState::Unknown))
                rezzer.castEnd = -1.0f; // InterruptDoomedCasts
            if (!corpse.alive && raised == -1 && rezzer.castEnd < 0.0f && tick % 20 == 0 && tick >= 140
                && Dist(rezzer.at, body) <= 30.0f)
            {
                if (!castRules || !HazardMovingComes(rezzer.at, zones, 1.5f, 10.0f + kHazardEscapeAfterCast))
                {
                    rezzer.castEnd = t + 10.0f;
                    rezzer.dest.reset();
                    rezzer.exitWalk = false;
                }
                else // a moving npc comes first: it walks on toward the body, held as group rez holds a walk-in
                {
                    rezzer.dest = body;
                    rezzer.exitWalk = false;
                    rezzer.heldUntil = t + 1.5f;
                }
            }
            if (!corpse.alive && raised == -2 && bodyClear)
            {
                corpse.alive = true;
                raised = tick;
                ++out.raised;
            }
        }
        else if (!corpse.alive && tick >= 40 && bodyClear)
        {
            corpse.alive = true;
            raised = tick;
            ++out.raised;
        }
        if (raised >= 0 && tick == raised + 160)
            corpse.slot = raisedSlot; // up, and back to the ring
        for (Poison const& p : slimes)
        {
            if (std::find(gone.begin(), gone.end(), p.id) != gone.end())
                continue;
            if (std::none_of(party.begin(), party.end(),
                    [&](Held const& m) { return m.alive && Dist(m.at, p.at) <= 1.5f; }))
                continue;
            if (eatRule && tick < 10) // set down on a slime as the rest latched: not the rest's doing
            {
                gone.push_back(p.id);
                continue;
            }
            ++out.setOff;
            gone.push_back(p.id);
            out.hits += static_cast<int>(std::count_if(party.begin(), party.end(),
                [&](Held const& m) { return m.alive && Dist(m.at, p.at) <= 5.0f; }));
        }
        if (tick % 10 == 0)
        {
            zones.clear();
            for (HazardZone const& zone : PoisonZones(t))
                if (std::find(gone.begin(), gone.end(), zone.id) == gone.end())
                    zones.push_back(zone);
            ++version;
        }
        if (channelRule)
        {
            Held& mage = party[1];
            out.channelled += mage.channelEnd >= 0.0f && tick % 2 == 0 ? 1 : 0;
            if (mage.channelEnd >= 0.0f && t >= mage.channelEnd)
            {
                mage.channelEnd = -1.0f;
                ++out.channels;
            }
            if (mage.channelEnd >= 0.0f && tick % 10 == 0 && channelRule > 1)
            {
                // InterruptDoomedCasts: round 1 by the time the channel has left, now by the exit's own answer.
                HazardExitState const exit = ExitStateOf(mage, now);
                bool const cut = channelRule == 2
                    ? HazardInterruptCast(mage.at, zones, 1.5f, HazardCast::Preparing, mage.channelEnd - t, exit)
                    : HazardInterruptCast(mage.at, zones, 1.5f, HazardCast::Channel, mage.channelEnd - t, exit);
                if (cut)
                {
                    mage.channelEnd = -1.0f;
                    ++out.cuts;
                }
            }
            if (mage.channelEnd < 0.0f && tick >= 140 && tick % 20 == 0 && !mage.exitWalk)
            {
                mage.channelEnd = t + 8.0f;
                mage.dest.reset();
                mage.exitWalk = false;
            }
        }
        // ReleaseThreatenedWalkers, each world tick: a held walker a moving npc threatens is let go.
        for (Held& bot : party)
            if (t < bot.heldUntil && HazardMovingThreat(bot.at, WalkTo(bot.dest), zones, 1.5f))
                bot.heldUntil = -1.0f;
        // WakeHeldMembers, each pass: a member whose AI an action holds is woken when the exit would move it.
        if (eatRule == 2 && tick % 10 == 0)
            for (Held& bot : party)
            {
                HazardExitState const exit = ExitStateOf(bot, now);
                if (bot.alive && t < bot.eatUntil && HazardWakeHeld(bot.at, WalkTo(bot.dest), zones, 1.5f, exit))
                    bot.eatUntil = -1.0f;
            }
        if (tick % 2 == 0)
            for (std::size_t i = 0; i < party.size(); ++i)
            {
                Held& bot = party[i];
                if (!bot.alive || bot.castEnd >= 0.0f || t < bot.heldUntil || t < bot.eatUntil)
                    continue;
                if (bot.channelEnd >= 0.0f) // its AI turns, but 0069 sends no move and nothing else moves it
                {
                    ExitFor(bot, zones, version, now, goal, guardRules);
                    continue;
                }
                AiTurn(bot, zones, version, now, t, goal, guardRules, keepTick);
                if (eatRule && i < 7 && !bot.exitWalk && bot.rested)
                {
                    bot.dest.reset();
                    bot.eatUntil = t + 20.0f;
                }
            }
        if (tick >= 200)
            for (Held const& bot : party)
                if (bot.alive)
                {
                    ++out.samples;
                    out.nearSlot += Dist(bot.at, bot.slot) <= 12.0f ? 1 : 0;
                }
        for (Held& bot : party)
        {
            if (!bot.dest || !bot.alive || bot.castEnd >= 0.0f || bot.channelEnd >= 0.0f)
                continue;
            float const left = Dist(bot.at, *bot.dest);
            float const move = std::min(left, kRunSpeed * dt);
            if (left > 0.001f)
            {
                bot.at.x += (bot.dest->x - bot.at.x) / left * move;
                bot.at.y += (bot.dest->y - bot.at.y) / left * move;
            }
            if (left - move < 0.001f)
            {
                bot.dest.reset();
                bot.exitWalk = false;
            }
        }
    }
    return out;
}
}

// A cast-time spell holds a bot until it ends (playerbots waits it out), so it is interrupted when a moving npc would
// outlast it. A channel holds the bot where it stands too (Unit::IsMovementPreventedByCasting), but its AI still
// turns: it is cut only when the exit would move the bot now, so a long channel is not cut seconds early (round 2
// never cut it, leaving the channeller frozen in the lane; round 1 cut it at its remaining time plus 1 s). One with
// the action-allowed attribute moves as it channels: never.
LEEROY_TEST(Hazard_ACastIsInterruptedOnlyWhenTheBotMustMoveBeforeItEnds)
{
    float const reach = 1.5f;
    HazardPoint const at{0, 0, 0};
    HazardZone const coming = HazardLeadZone({0, 12, 0, 1.5f, 1}, HazardPoint{0, -40, 0}, 2.5f); // ~4 s away
    HazardZone const close = HazardLeadZone({0, 7, 0, 1.5f, 2}, HazardPoint{0, -40, 0}, 2.5f);   // within 2 s
    auto const cut = [&](HazardZone const& zone, HazardCast cast, float left, HazardExitState exit)
    { return HazardInterruptCast(at, {zone}, reach, cast, left, exit); };
    CHECK(cut(coming, HazardCast::Preparing, 10.0f, HazardExitState::Unknown)); // a 10 s rez would still run
    CHECK(!cut(coming, HazardCast::Preparing, 0.5f, HazardExitState::Unknown)); // one ending in time is left alone
    CHECK(!cut(coming, HazardCast::Preparing, 10.0f, HazardExitState::None));  // no way out from here: no loop
    CHECK(!cut(coming, HazardCast::Channel, 8.0f, HazardExitState::Moves));    // not yet: the channel runs on
    CHECK(cut(close, HazardCast::Channel, 8.0f, HazardExitState::Moves));      // the exit must move it now
    CHECK(!cut(close, HazardCast::Channel, 8.0f, HazardExitState::Unknown));   // the exit has not answered yet
    CHECK(!cut(close, HazardCast::Channel, 8.0f, HazardExitState::None));
    CHECK(!cut(close, HazardCast::MovableChannel, 8.0f, HazardExitState::Moves)); // it walks as it channels
    CHECK(!HazardInterruptCast({6, 0, 0}, {close}, reach, HazardCast::Preparing, 10.0f, HazardExitState::Unknown));
    CHECK(!HazardInterruptCast(at, {}, reach, HazardCast::Channel, 8.0f, HazardExitState::Moves));
}

namespace
{
struct ApproachRun
{
    int rezzed = 0;   // runs in which the rez went off
    int setOff = 0;   // slimes the rezzer set off
};

// Group rez walking a rezzer in from out of range (GroupRezJob::Approach) while dungeon-clear holds it on a slot at the
// hall's west end. Each second group rez sends it toward a body lying in a lane and holds its AI 1.5 s; whenever its
// AI turns, the exit may take the turn, else dungeon-clear's follow takes it back toward its slot. In range, a 10 s rez
// begins where no moving npc comes first (else it walks on toward the body), and a cast a moving npc would outlast is
// interrupted; an approach that has not led to a rez in 25 s is given up. 40 s. `holdRule` false: round 1's rule, no
// hold within 20 yards of a moving npc; true: held, and let go once a moving npc threatens it (ReleaseThreatenedWalkers).
ApproachRun RezApproach(int lane, float walked, float start, bool holdRule)
{
    float const reach = 1.5f;
    HazardPoint const goal{3108.0f, -3141.0f, 293.34f};
    HazardPoint const body = OnLane(lane, walked);
    Held rezzer;
    rezzer.at = rezzer.slot = goal;
    ApproachRun out;
    std::vector<std::uint64_t> gone;
    std::vector<HazardZone> zones;
    std::uint64_t version = 0;
    std::optional<float> approachSince;
    float const dt = 0.05f;
    for (int tick = 0; tick < 800 && !out.rezzed; ++tick)
    {
        float const t = start + static_cast<float>(tick) * dt;
        auto const now = static_cast<std::uint64_t>(t * 1000.0f);
        for (Poison const& p : PoisonsAt(t))
            if (std::find(gone.begin(), gone.end(), p.id) == gone.end() && Dist(rezzer.at, p.at) <= 1.5f)
            {
                ++out.setOff;
                gone.push_back(p.id);
            }
        if (tick % 10 == 0)
        {
            zones.clear();
            for (HazardZone const& zone : PoisonZones(t))
                if (std::find(gone.begin(), gone.end(), zone.id) == gone.end())
                    zones.push_back(zone);
            ++version;
            if (rezzer.castEnd >= 0.0f && HazardInterruptCast(rezzer.at, zones, reach, HazardCast::Preparing,
                    rezzer.castEnd - t, HazardExitState::Unknown))
                rezzer.castEnd = -1.0f;
        }
        if (rezzer.castEnd >= 0.0f && t >= rezzer.castEnd)
        {
            out.rezzed = 1;
            break;
        }
        if (tick % 20 == 0 && rezzer.castEnd < 0.0f && (!approachSince || t - *approachSince < 25.0f))
        {
            if (Dist(rezzer.at, body) <= 30.0f
                && !HazardMovingComes(rezzer.at, zones, reach, 10.0f + kHazardEscapeAfterCast))
            {
                rezzer.castEnd = t + 10.0f;
                rezzer.dest.reset();
                rezzer.exitWalk = false;
            }
            else // out of range, or in range where a moving npc comes first: it walks on toward the body
            {
                if (!approachSince)
                    approachSince = t;
                rezzer.dest = body;
                rezzer.exitWalk = false;
                bool const hold = holdRule || std::none_of(zones.begin(), zones.end(), [&](HazardZone const& z)
                    { return z.moving && Dist({z.x, z.y, z.z}, rezzer.at) <= 20.0f; });
                if (hold)
                    rezzer.heldUntil = t + 1.5f;
            }
        }
        if (holdRule && t < rezzer.heldUntil && HazardMovingThreat(rezzer.at, WalkTo(rezzer.dest), zones, reach))
            rezzer.heldUntil = -1.0f;
        if (tick % 2 == 0 && rezzer.castEnd < 0.0f && t >= rezzer.heldUntil)
            AiTurn(rezzer, zones, version, now, t, goal, true, true);
        if (rezzer.castEnd < 0.0f && rezzer.dest)
        {
            float const left = Dist(rezzer.at, *rezzer.dest);
            float const move = std::min(left, kRunSpeed * dt);
            if (left > 0.001f)
            {
                rezzer.at.x += (rezzer.dest->x - rezzer.at.x) / left * move;
                rezzer.at.y += (rezzer.dest->y - rezzer.at.y) / left * move;
            }
            if (left - move < 0.001f)
            {
                rezzer.dest.reset();
                rezzer.exitWalk = false;
            }
        }
    }
    return out;
}
}

// A rezzer walked in from out of range toward a body in a lane, dungeon-clear holding it on its slot at the hall's
// west end. Round 1 left its AI free within 20 yards of a moving npc, so follow took the walk back on its next turn and
// the approach ran out; holding it, and letting it go only once a slime threatens it, brings it in, with nothing set
// off.
LEEROY_TEST(Hazard_AGroupRezWalkInNearALaneStillComesIntoRange)
{
    ApproachRun free, held;
    int runs = 0;
    for (int lane = 1; lane < 3; ++lane)
        for (float walked : {27.0f, 30.0f})
            for (int phase = 0; phase < 20; ++phase)
            {
                float const start = 20.0f + static_cast<float>(phase) * 0.25f;
                ++runs;
                ApproachRun const a = RezApproach(lane, walked, start, false);
                ApproachRun const b = RezApproach(lane, walked, start, true);
                free.rezzed += a.rezzed;
                free.setOff += a.setOff;
                held.rezzed += b.rezzed;
                held.setOff += b.setOff;
            }
    std::printf("rez walk-in over %d runs: rezzed / set off: round 1 rule %d/%d, held, let go on a threat %d/%d\n",
        runs, free.rezzed, free.setOff, held.rezzed, held.setOff);
    CHECK(held.rezzed > free.rezzed);
    CHECK(held.rezzed * 10 >= runs * 9);
    CHECK_EQ(held.setOff, 0);
}

// The 2026-12-05 failure, replayed: dungeon-clear parks his group where the lanes end and holds it there. As
// released the exit loses each walk to dungeon-clear's follow 0.1 s in and the members stay where every slime
// reaches them; each blast catches several. The guard alone still loses its walks to dungeon-clear. With 0069 as
// finished (its own wait cleared once a mover that records none took the bot away) the released exit alone also
// clears this open-floor rest; the guard is still what keeps a cast out of a slime's way, steps sideways rather than
// down a lane against the hall's walls, and lets group rez's walk-in through (the rez variants and the walk-in).
LEEROY_TEST(Hazard_ADungeonClearRestInTheHallSetsNoSlimeOff)
{
    RestRun released, guardOnly, tickOnly, fixed;
    // The rez cast in the lane (group rez casting at 04:59:56-05:00:02): the rezzer frozen for 10 s where it stands.
    RestRun castReleased, castUnruled, castFixed;
    // An 8 s channel (Blizzard) on a ring member's slot, with every other fix on.
    RestRun channelNever, channelEarly, channelNow;
    int runs = 0;
    for (int lane = 0; lane < 3; ++lane)
        for (float walked : {27.0f, 30.0f})
            for (int phase = 0; phase < 20; ++phase)
            {
                float const start = 20.0f + static_cast<float>(phase) * 0.25f; // every phase of the 5 s waves
                ++runs;
                auto add = [](RestRun& total, RestRun const& run)
                {
                    total.raised += run.raised;
                    total.setOff += run.setOff;
                    total.hits += run.hits;
                    total.samples += run.samples;
                    total.nearSlot += run.nearSlot;
                    total.channels += run.channels;
                    total.cuts += run.cuts;
                    total.channelled += run.channelled;
                };
                add(released, DcRest(lane, walked, start, false, false));
                add(guardOnly, DcRest(lane, walked, start, true, false));
                add(tickOnly, DcRest(lane, walked, start, false, true));
                add(fixed, DcRest(lane, walked, start, true, true));
                add(castReleased, DcRest(lane, walked, start, false, false, true, false));
                add(castUnruled, DcRest(lane, walked, start, true, true, true, false));
                add(castFixed, DcRest(lane, walked, start, true, true, true, true));
                add(channelNever, DcRest(lane, walked, start, true, true, true, true, 1));
                add(channelEarly, DcRest(lane, walked, start, true, true, true, true, 2));
                add(channelNow, DcRest(lane, walked, start, true, true, true, true, 3));
            }
    std::printf("dc rest over %d runs: set off / caught: released %d/%d, guard only %d/%d, 0069 only %d/%d, both %d/%d "
                "(near park %d/%d); rez cast: released %d/%d, no cast rules %d/%d, all %d/%d (raised %d)\n",
        runs, released.setOff, released.hits, guardOnly.setOff, guardOnly.hits, tickOnly.setOff, tickOnly.hits,
        fixed.setOff, fixed.hits, fixed.nearSlot, fixed.samples, castReleased.setOff, castReleased.hits,
        castUnruled.setOff, castUnruled.hits, castFixed.setOff, castFixed.hits, castFixed.raised);
    CHECK(released.setOff > runs);           // the live shape: slime after slime
    CHECK(released.hits > released.setOff);   // and each blast hits several
    CHECK(guardOnly.setOff > runs);
    CHECK_EQ(fixed.setOff, 0);
    CHECK_EQ(fixed.hits, 0);
    CHECK(fixed.nearSlot * 100 >= fixed.samples * 95); // the party stays round its park
    CHECK(castReleased.setOff > runs);
    CHECK(castUnruled.setOff > 0);           // a rezzer frozen in a lane for its cast
    CHECK_EQ(castFixed.setOff, 0);
    CHECK_EQ(castFixed.hits, 0);
    CHECK(castFixed.raised * 10 >= runs * 8); // and the body still stands up within the 30 s (104 of 120)
    std::printf("channel over %d runs: set off / caught / channels run out / cut / seconds channelled: never cut "
                "%d/%d/%d/%d/%d, cut at its remaining time %d/%d/%d/%d/%d, cut when it must move %d/%d/%d/%d/%d\n",
        runs, channelNever.setOff, channelNever.hits, channelNever.channels, channelNever.cuts,
        channelNever.channelled / 10, channelEarly.setOff, channelEarly.hits, channelEarly.channels, channelEarly.cuts,
        channelEarly.channelled / 10, channelNow.setOff, channelNow.hits, channelNow.channels, channelNow.cuts,
        channelNow.channelled / 10);
    CHECK(channelNever.setOff > 0);           // round 2: the channeller frozen in the lane
    CHECK_EQ(channelNow.setOff, 0);
    CHECK_EQ(channelNow.hits, 0);
    CHECK(channelNow.channelled > channelEarly.channelled); // and more of each channel's cost spent channelling
}

// A bot whose AI an action holds never asks the exit: playerbots' food cheat sits it down to eat and drink and holds
// its AI for up to 20 s (SetActionDuration), and dungeon-clear's Smart Rest sits the whole party down. It is woken
// when the exit would move it now (a moving npc comes onto its spot within the guard's time, and the walk it is on, if
// any, does not take it off first), and never where the exit found no way out (it would only sit down again).
LEEROY_TEST(Hazard_AHeldBotIsWokenOnlyWhenTheExitWouldMoveIt)
{
    float const reach = 1.5f;
    HazardPoint const at{0, 0, 0};
    HazardZone const coming = HazardLeadZone({0, 12, 0, 1.5f, 1}, HazardPoint{0, -40, 0}, 2.5f); // ~4 s away
    HazardZone const close = HazardLeadZone({0, 7, 0, 1.5f, 2}, HazardPoint{0, -40, 0}, 2.5f);   // within 2 s
    CHECK(!HazardWakeHeld(at, {}, {coming}, reach, HazardExitState::Unknown)); // not yet: let it eat
    CHECK(HazardWakeHeld(at, {}, {close}, reach, HazardExitState::Unknown));
    CHECK(HazardWakeHeld(at, {}, {close}, reach, HazardExitState::Moves));
    CHECK(!HazardWakeHeld(at, {}, {close}, reach, HazardExitState::None)); // no way out from here
    CHECK(!HazardWakeHeld({8, 0, 0}, {}, {close}, reach, HazardExitState::Unknown)); // beside the lane
    CHECK(!HazardWakeHeld(at, {}, {}, reach, HazardExitState::Unknown));
    HazardZone const pool{0, 0, 0, 3.0f, 3}; // a zone that stays: the stock exit's, not this guard's
    CHECK(!HazardWakeHeld(at, {}, {pool}, reach, HazardExitState::Unknown));
    // Held on a walk (another mover's, a walk-in group rez holds its AI for): its own walk takes it off first when it
    // runs across the lane to a spot to wait on, not when it runs up the lane at the slime or stops in it.
    CHECK(!HazardWakeHeld(at, WalkTo(HazardPoint{8, 0, 0}), {close}, reach, HazardExitState::Unknown));
    CHECK(HazardWakeHeld(at, WalkTo(HazardPoint{0, 10, 0}), {close}, reach, HazardExitState::Unknown));
    CHECK(HazardWakeHeld(at, WalkTo(HazardPoint{0, -1, 0}), {close}, reach, HazardExitState::Unknown));
    // The wake reads every zone that concerns the bot, as the exit does (HazardThreatenedFor's view): the same walk
    // across the lane, ending in a zone that stays beside it, reaches no spot to wait on, so the bot is woken; judged
    // on the moving zones alone (above) it was left held.
    HazardZone const bank{10, 0, 0, 3.0f, 4};
    CHECK(HazardWakeHeld(at, WalkTo(HazardPoint{8, 0, 0}), {close, bank}, reach, HazardExitState::Unknown));
    // No way out: never.
    CHECK(!HazardWakeHeld(at, WalkTo(HazardPoint{0, -1, 0}), {close}, reach, HazardExitState::None));
}

// The pass reads the exit's last answer between the bot's own updates. A held bot asks the exit nothing, so its
// "no way out" stands only for the guard's 2 s: a later slime, on another way, may leave it one, and must still wake
// it or interrupt its cast. "Moves" is kept as before, and any answer only from where it was asked.
LEEROY_TEST(Hazard_ANoWayOutAnswerStandsOnlyBriefly)
{
    float const reach = 1.5f;
    HazardPoint const at{0, 0, 0};
    HazardZone const close = HazardLeadZone({0, 7, 0, 1.5f, 2}, HazardPoint{0, -40, 0}, 2.5f); // within 2 s
    std::uint64_t const asked = 100000;
    HazardExitAnswer const none{at, false, asked};
    HazardExitAnswer const moves{at, true, asked};
    CHECK(HazardExitStateAt(std::nullopt, at, asked) == HazardExitState::Unknown);
    CHECK(HazardExitStateAt(none, at, asked) == HazardExitState::None);
    CHECK(HazardExitStateAt(none, at, asked + 1500) == HazardExitState::None);
    CHECK(HazardExitStateAt(none, at, asked + kHazardNoWayOutMs) == HazardExitState::None);
    CHECK(HazardExitStateAt(none, at, asked + kHazardNoWayOutMs + 1) == HazardExitState::Unknown);
    CHECK(HazardExitStateAt(none, at, asked + 20000) == HazardExitState::Unknown); // the food cheat's whole sit
    CHECK(HazardExitStateAt(moves, at, asked + 20000) == HazardExitState::Moves);
    CHECK(HazardExitStateAt(none, HazardPoint{0.6f, 0, 0}, asked) == HazardExitState::Unknown); // asked elsewhere
    CHECK(HazardExitStateAt(moves, HazardPoint{0, 0.6f, 0}, asked) == HazardExitState::Unknown);
    // A fresh "no way out" stops the wake and a cast's interrupt (they would only loop); one from 2.5 s ago does not.
    auto const wake = [&](std::uint64_t now)
    { return HazardWakeHeld(at, {}, {close}, reach, HazardExitStateAt(none, at, now)); };
    auto const cut = [&](std::uint64_t now)
    {
        return HazardInterruptCast(at, {close}, reach, HazardCast::Preparing, 3.0f, HazardExitStateAt(none, at, now));
    };
    CHECK(!wake(asked + 500));
    CHECK(!cut(asked + 500));
    CHECK(wake(asked + 2500));
    CHECK(cut(asked + 2500));
}

// A casting bot asks the exit nothing until its cast ends, so a "no way out" answer that was fresh when the cast
// began stands for the whole cast: lapsing mid-cast, it let dungeon-clear's 10 s rez be cut every 2 s while a slime
// passed within reach, and the body was never raised. One that had lapsed before the cast began does not.
LEEROY_TEST(Hazard_ANoWayOutAnswerFreshAtACastsStartStandsForTheCast)
{
    float const reach = 1.5f;
    HazardPoint const at{0, 0, 0};
    HazardZone const coming = HazardLeadZone({0, 12, 0, 1.5f, 1}, HazardPoint{0, -40, 0}, 2.5f); // ~4 s away
    std::uint64_t const asked = 100000;
    HazardExitAnswer const none{at, false, asked};
    // A 10 s cast, 6 s in (4 s left), begun 0.3 s after the answer: it stands, where the plain 2 s rule lapsed.
    std::uint64_t const sixIn = asked + 300 + 6000;
    CHECK(HazardExitStateForCast(none, at, sixIn, 10000, 4000) == HazardExitState::None);
    CHECK(HazardExitStateAt(none, at, sixIn) == HazardExitState::Unknown);
    CHECK(!HazardInterruptCast(at, {coming}, reach, HazardCast::Preparing, 4.0f,
        HazardExitStateForCast(none, at, sixIn, 10000, 4000)));
    // Asked within 2 s before the cast began (1.9 s), or after it began: it stands too.
    CHECK(HazardExitStateForCast(none, at, asked + 1900 + 6000, 10000, 4000) == HazardExitState::None);
    CHECK(HazardExitStateForCast(none, at, asked + 500, 10000, 9000) == HazardExitState::None);
    // Begun 3 s after the answer: it had lapsed, so the cast is cut as for an exit that never answered.
    std::uint64_t const lateSixIn = asked + 3000 + 6000;
    CHECK(HazardExitStateForCast(none, at, lateSixIn, 10000, 4000) == HazardExitState::Unknown);
    CHECK(HazardInterruptCast(at, {coming}, reach, HazardCast::Preparing, 4.0f,
        HazardExitStateForCast(none, at, lateSixIn, 10000, 4000)));
    // Moves, the spot it was asked from, and no answer: as HazardExitStateAt.
    CHECK(HazardExitStateForCast(HazardExitAnswer{at, true, asked}, at, lateSixIn, 10000, 4000)
        == HazardExitState::Moves);
    CHECK(HazardExitStateForCast(none, HazardPoint{0.6f, 0, 0}, sixIn, 10000, 4000) == HazardExitState::Unknown);
    CHECK(HazardExitStateForCast(std::nullopt, at, sixIn, 10000, 4000) == HazardExitState::Unknown);
    // A cast time remaining beyond the cast time (never in the core), or a clock before the start: no underflow.
    CHECK(HazardExitStateForCast(none, at, asked, 3000, 5000) == HazardExitState::None);
    CHECK(HazardExitStateForCast(none, at, 100, 10000, 0) == HazardExitState::None);
}

// The wake ends the hold of every threatened member whose AI waits, a free bot's react delay between two updates
// (0.1-0.3 s) included: harmless. Only a real hold the pass ended counts as a woken one (wake_members=).
LEEROY_TEST(Hazard_OnlyARealHoldCountsAsWoken)
{
    CHECK(!HazardWakeCounts({})); // a free bot between two updates, or casting an instant that waits on its update
    CHECK(HazardWakeCounts({.seated = true}));                        // seated to eat and drink
    CHECK(!HazardWakeCounts({.seated = true, .masterSeated = true})); // sat beside its seated master: no hold
    CHECK(!HazardWakeCounts({.castMs = 3000}));                       // its next update waits the cast out
    CHECK(HazardWakeCounts({.castMs = 3000, .interrupted = true}));   // a spellstone interrupted with its hold
    CHECK(!HazardWakeCounts({.interrupted = true}));                  // a channel cut: it never held the AI
    CHECK(HazardWakeCounts({.longHold = true}));                      // a 5 s walk's wait
    CHECK(HazardWakeCounts({.masterSeated = true, .longHold = true}));
}

// A rez caster stands still for its whole cast, and anyone setting a slime off near it catches it in the blast:
// Living Poison's Explode reaches 5 yards (Spell.dbc 28433, radius index 8), not the 1.5-yard trigger the step aside
// keeps out of (with the reach and the margin, 4.5). Dojo 065000 began a 10 s rez 4.5 yards off a slime's walk.
LEEROY_TEST(Hazard_ARezCasterKeepsOutOfASlimesBlastNotJustItsTrigger)
{
    float const reach = 1.5f;
    ProximityHazardRule const poison = *ProximityHazardFor(16027);
    CHECK_EQ(poison.burst, 28433u);
    CHECK_EQ(poison.blast, 0u); // its zone still leaves the blast out
    float const burst = HazardBurstRadius(poison, 5.0f, 0.0f, 1.0f);
    CHECK_EQ(burst, 5.0f);
    // No burst spell: its zone plus the margin, as the step aside keeps (Ominous Cloud: 6 yards from its edge; a mine
    // whose own blast is its zone).
    CHECK_EQ(HazardBurstRadius(*ProximityHazardFor(33292), 0.0f, 0.0f, 1.0f), 6.0f + 1.0f + kHazardMarginYards);
    CHECK_EQ(HazardBurstRadius(*ProximityHazardFor(34362), 0.0f, 3.0f, 1.0f), 3.0f + kHazardMarginYards);
    CHECK_EQ(HazardBurstRadius(ProximityHazardRule{}, 0.0f, 0.0f, 1.0f), 0.0f);
    // A slime walking down the y axis from (0, 20) at 2.5 yards a second, 16 s to its lane's end at (0, -20).
    HazardBlaster const slime{{0, 20, 0}, 0.0f, -2.5f, 16.0f, burst, true};
    float const cast = 10.0f + kHazardEscapeAfterCast;
    HazardPoint const off{4.7f, 0, 0};
    HazardZone const zone = HazardLeadZone({0, 20, 0, HazardProximityRadius(poison, 0.0f, 1.0f), 1},
        HazardPoint{0, -20, 0}, 2.5f);
    CHECK(!HazardMovingComes(off, {zone}, reach, cast)); // the trigger rule began a rez 4.7 yards off its walk
    CHECK(HazardBlastComes(off, {slime}, reach, cast));
    CHECK(HazardBlastComes({4.5f, 0, 0}, {slime}, reach, cast));
    CHECK(HazardBlastComes({6.4f, 0, 0}, {slime}, reach, cast)); // within the blast and the caster's reach
    CHECK(!HazardBlastComes({6.6f, 0, 0}, {slime}, reach, cast));
    // Only what it walks within the cast: 11 s take it to (0, -7.5), so a caster at (0, -15) is clear of a 10 s rez
    // and not of a 20 s one; one walking away, one on another floor, or nothing that blasts, never.
    CHECK(!HazardBlastComes({0, -15, 0}, {slime}, reach, cast));
    CHECK(HazardBlastComes({0, -15, 0}, {slime}, reach, 20.0f));
    CHECK(HazardBlastComes({0, 26, 0}, {slime}, reach, cast)); // behind it, 6 yards off where it starts: within 6.5
    CHECK(!HazardBlastComes({0, 27, 0}, {slime}, reach, cast));
    CHECK(!HazardBlastComes({0, 0, 12.0f}, {slime}, reach, cast));
    CHECK(!HazardBlastComes(off, {HazardBlaster{{0, 20, 0}, 0.0f, -2.5f, 16.0f, 0.0f, true}}, reach, cast));
    // A slime at its lane's end stands there until it despawns: whoever walks into it sets it off.
    HazardBlaster const halted{{0, -20, 0}, 0.0f, 0.0f, 0.0f, burst, true};
    CHECK(HazardBlastComes({5.0f, -20, 0}, {halted}, reach, cast));
    CHECK(!HazardBlastComes({7.0f, -20, 0}, {halted}, reach, cast));
}

// Group rez's and follow's scan lines (2026-12-20): in 18 dojo rez runs group rez refused a start for a slime once,
// though its lane bands refuse every spot by the middle lane, so the line counts what the scan held when it decided.
LEEROY_TEST(Hazard_AScanIsCountedAsTheRezStartReadsIt)
{
    float const reach = 1.5f;
    float const cast = 10.0f + kHazardEscapeAfterCast;
    float const burst = HazardBurstRadius(*ProximityHazardFor(16027), 5.0f, 0.0f, 1.0f);
    HazardScanCounts const none = HazardCountScan({0, 0, 0}, {}, reach, cast);
    CHECK_EQ(none.blasters, 0u);
    CHECK_EQ(none.walkers, 0u);
    CHECK_EQ(none.laneWalkers, 0u);
    CHECK(!none.blast);
    CHECK(!none.band);
    // A slime walking its lane down the y axis, one standing at the lane's end, and a walker on no lane (a cloud that
    // circles): three blasters, two walking, one of them on a lane.
    std::vector<HazardBlaster> const npcs{
        {{0, 20, 0}, 0.0f, -2.5f, 16.0f, burst, true},
        {{0, -20, 0}, 0.0f, 0.0f, 0.0f, burst, true},
        {{40, 40, 0}, 1.0f, 0.0f, 5.0f, burst, false},
    };
    HazardScanCounts const by = HazardCountScan({4.7f, 0, 0}, npcs, reach, cast);
    CHECK_EQ(by.blasters, 3u);
    CHECK_EQ(by.walkers, 2u);
    CHECK_EQ(by.laneWalkers, 1u);
    CHECK(by.blast);
    CHECK(by.band);
    // Behind the walker, past its blast within the cast but on its lane: refused for the band alone.
    HazardScanCounts const behind = HazardCountScan({0, 50, 0}, npcs, reach, cast);
    CHECK(!behind.blast);
    CHECK(behind.band);
    HazardScanCounts const clear = HazardCountScan({20, 0, 0}, npcs, reach, cast);
    CHECK(!clear.blast);
    CHECK(!clear.band);
    // The two halves are HazardRezStartRefused's answer, everywhere.
    for (float x = -30.0f; x <= 30.0f; x += 1.5f)
        for (float y = -30.0f; y <= 60.0f; y += 1.5f)
        {
            HazardScanCounts const at = HazardCountScan({x, y, 0}, npcs, reach, cast);
            CHECK_EQ(at.blast || at.band, HazardRezStartRefused({x, y, 0}, npcs, reach, cast));
        }
}

// Dojo rez gate 2026-12-22 (runs 2-4): the core walks a Living Poison to its lane's end along a smoothed navmesh path,
// a point every 4 yards (PointMovementGenerator calls MoveTo with generatePath true even for a MovePoint without one),
// so its spline's current segment ends at most 4 yards ahead. A scan that led it only there saw a slime 12 yards up the
// lane come no nearer than its next point, and passed a caster 2.6 yards off the lane in its path.
LEEROY_TEST(Hazard_ALaneWalkerIsLedToItsWalksEndNotItsNextPathPoint)
{
    float const reach = 1.5f;
    float const cast = 10.0f + kHazardEscapeAfterCast;
    ProximityHazardRule const rule = *ProximityHazardFor(16027);
    float const burst = HazardBurstRadius(rule, 5.0f, 0.0f, 1.0f);
    HazardBlaster const slime =
        HazardBlasterOf({0, 12, 0}, HazardPoint{0, 8, 0}, HazardPoint{0, -20, 0}, 2.5f, burst, rule.walks);
    CHECK(slime.lane);
    CHECK(std::fabs(slime.vx) < 0.001f && std::fabs(slime.vy + 2.5f) < 0.001f);
    CHECK(std::fabs(slime.until - 12.8f) < 0.001f); // the 32 yards to its lane's end, at its own speed
    HazardPoint const caster{2.6f, 0, 0};
    CHECK(HazardBlastComes(caster, {slime}, reach, cast));
    CHECK(!HazardOutOfBands(caster, HazardLaneBands({slime}, reach)));
    CHECK(HazardRezStartRefused(caster, {slime}, reach, cast));
    // Not walking (no spline): it stands where it is, on its lane.
    HazardBlaster const halted = HazardBlasterOf({0, -20, 0}, std::nullopt, std::nullopt, 0.0f, burst, rule.walks);
    CHECK(halted.vx == 0.0f && halted.vy == 0.0f && halted.until == 0.0f && halted.lane);
}

// A walk's end leads a lane walker only: an npc whose rule walks no lane keeps its current segment. Yogg-Saron's Ominous
// Cloud circles the room, so the last point of its spline says nothing of where it goes next.
LEEROY_TEST(Hazard_AWalkerOnNoLaneKeepsItsCurrentSegment)
{
    ProximityHazardRule const rule = *ProximityHazardFor(33292);
    CHECK(!rule.walks);
    float const burst = HazardBurstRadius(rule, 0.0f, 0.0f, 1.0f);
    HazardBlaster const cloud =
        HazardBlasterOf({40, 40, 0}, HazardPoint{44, 40, 0}, HazardPoint{40, 80, 0}, 1.0f, burst, rule.walks);
    CHECK(!cloud.lane);
    CHECK(std::fabs(cloud.vx - 1.0f) < 0.001f && std::fabs(cloud.vy) < 0.001f);
    CHECK(std::fabs(cloud.until - 4.0f) < 0.001f);
    // Nothing is projected toward that last point: a spot the cloud would pass on the way there is not judged.
    CHECK(!HazardBlastComes({40, 52, 0}, {cloud}, 1.5f, 11.0f));
}

// Dojo lead-cross 2026-12-20: the follow scan line spent its one line a minute at the first follow call, in the setup,
// before any slime was near. It samples the first time a slime is around the member instead.
LEEROY_TEST(Hazard_TheFollowScanLineSamplesWhenASlimeIsAround)
{
    // A moving zone in the member's snapshot: the line, whatever the scan clock says.
    CHECK(HazardSampleNext(1000, 0, 0, 1) == HazardSampleStep::Log);
    CHECK(HazardSampleNext(1500, 0, 1000, 2) == HazardSampleStep::Log);
    // None: a fresh scan (logged only if it finds a blaster), at most one every kHazardSampleScanMs.
    CHECK(HazardSampleNext(1000, 0, 0, 0) == HazardSampleStep::Scan);
    CHECK(HazardSampleNext(1000 + kHazardSampleScanMs - 1, 0, 1000, 0) == HazardSampleStep::Wait);
    CHECK(HazardSampleNext(1000 + kHazardSampleScanMs, 0, 1000, 0) == HazardSampleStep::Scan);
    // A line logged: nothing more for kHazardSampleLineMs, moving zone or not.
    CHECK(HazardSampleNext(1000 + kHazardSampleLineMs - 1, 1000, 0, 3) == HazardSampleStep::Wait);
    CHECK(HazardSampleNext(1000 + kHazardSampleLineMs - 1, 1000, 0, 0) == HazardSampleStep::Wait);
    CHECK(HazardSampleNext(1000 + kHazardSampleLineMs, 1000, 0, 3) == HazardSampleStep::Log);
}

// Dojo 072354: group rez began the tank's 10 s Redemption 20.2 yards down the middle lane, 2.5 yards off its line; the
// slime that reached it spawned at the lane's head 0.08 s before the cast, after the last pass (one every 0.5 s), so
// the snapshot the start was judged on did not hold it. The start is judged on a scan made at that moment.
LEEROY_TEST(Hazard_ARezStartSeesASlimeThatSpawnedJustBefore)
{
    float const reach = 1.5f;
    float const cast = 10.0f + kHazardEscapeAfterCast;
    float const burst = HazardBurstRadius(*ProximityHazardFor(16027), 5.0f, 0.0f, 1.0f);
    PoisonLane const& lane = kPoisonLanes[1];
    float const length = Dist(lane.start, lane.end);
    float const ux = (lane.end.x - lane.start.x) / length;
    float const uy = (lane.end.y - lane.start.y) / length;
    auto const down = [&](float yards, float aside)
    {
        return HazardPoint{lane.start.x + ux * yards - uy * aside, lane.start.y + uy * yards + ux * aside,
            lane.start.z};
    };
    auto const walker = [&](float yards)
    {
        return HazardBlaster{down(yards, 0.0f), ux * kPoisonSpeed, uy * kPoisonSpeed,
            (length - yards) / kPoisonSpeed, burst, true};
    };
    HazardPoint const caster = down(20.2f, 2.5f);
    // The last pass, 0.42 s before the cast: the lane's previous slime had passed the caster and walks on, away.
    HazardZone const passed = HazardLeadZone({down(27.0f, 0.0f).x, down(27.0f, 0.0f).y, lane.start.z,
        HazardProximityRadius(*ProximityHazardFor(16027), 0.0f, 1.0f), 1}, lane.end, kPoisonSpeed);
    CHECK(!HazardMovingComes(caster, {passed}, reach, cast)); // judged on it, round 2 began the rez
    // A scan at the cast: that slime 1 yard on, and the new one at the lane's head, 8.1 s from the caster.
    CHECK(!HazardBlastComes(caster, {walker(28.0f)}, reach, cast));
    CHECK(HazardBlastComes(caster, {walker(28.0f), walker(0.2f)}, reach, cast));
}

namespace
{
// How near p comes to a Living Poison lane's walk, head to end (instance_naxxramas.cpp LivingPoisonDataList).
float LaneYards(HazardPoint p)
{
    float best = 1000.0f;
    for (PoisonLane const& lane : kPoisonLanes)
    {
        float const dx = lane.end.x - lane.start.x;
        float const dy = lane.end.y - lane.start.y;
        float const along =
            std::clamp(((p.x - lane.start.x) * dx + (p.y - lane.start.y) * dy) / (dx * dx + dy * dy), 0.0f, 1.0f);
        best = std::min(best, std::hypot(lane.start.x + dx * along - p.x, lane.start.y + dy * along - p.y));
    }
    return best;
}

// What a scan at the moment of asking sees of the slimes (HazardBlastersNear): each walking on down its lane, or
// standing at its end, Explode's 5 yards round it.
std::vector<HazardBlaster> PoisonBlasters(float t, std::vector<std::uint64_t> const& gone)
{
    std::vector<HazardBlaster> out;
    for (Poison const& p : PoisonsAt(t))
    {
        if (std::find(gone.begin(), gone.end(), p.id) != gone.end())
            continue;
        HazardBlaster npc{p.at, 0.0f, 0.0f, 0.0f, 5.0f, true};
        if (p.next)
        {
            float const left = Dist(p.at, *p.next);
            npc.vx = (p.next->x - p.at.x) / left * kPoisonSpeed;
            npc.vy = (p.next->y - p.at.y) / left * kPoisonSpeed;
            npc.until = left / kPoisonSpeed;
        }
        out.push_back(npc);
    }
    return out;
}

struct HallRez
{
    bool raised = false;
    float seconds = 0;   // until the body stood up
    int casts = 0;       // rez casts begun
    int castsInBand = 0; // of which within a slime's blast and the caster's reach (6.5 yards) of a lane's walk
    int interrupts = 0;  // casts interrupted for a slime
    int spots = 0;       // walks to a cast spot out of the lanes
    int setOff = 0;      // slimes a rezzer set off
    int caught = 0;      // rezzers caught in a blast
};

// He leads the hall himself, dungeon-clear off: a member lies dead on `lane`, `walked` yards from its head, and he
// stands `aside` yards off that lane's line beside the body, his two rezzers following him. Group rez, each second:
// a rezzer in range and clear of every slime's blast for its 10 s cast and 1 s (HazardBlastComes on a scan made then)
// casts; refused, it walks on, held 1.5 s a pass and let go when a moving npc threatens it: to the body (round 5), or
// with `spots` to the nearest spot out of every lane band (HazardRezSpots; the one it walks to kept while it holds,
// HazardRezSpotHolds), the body when there is none, and a start refused in a band too (HazardRezStartRefused). Its AI
// otherwise turns every 0.1 s: the exit with the guard and patch 0069, else follow back to its slot by him. Each pass
// a cast a slime would outlast is interrupted (the exit's answer as it stood when the cast began). Up to `seconds`.
HallRez RezInTheHall(int lane, float walked, float aside, float start, bool spots, float seconds)
{
    HazardPoint const body = OnLane(lane, walked);
    PoisonLane const& l = kPoisonLanes[lane];
    float const length = Dist(l.start, l.end);
    float const nx = -(l.end.y - l.start.y) / length;
    float const ny = (l.end.x - l.start.x) / length;
    HazardPoint const owner{body.x + nx * aside, body.y + ny * aside, body.z};
    std::array<Held, 2> rezzers;
    rezzers[0].at = rezzers[0].slot = {owner.x + 1.5f, owner.y + 1.0f, owner.z};
    rezzers[1].at = rezzers[1].slot = {owner.x - 1.5f, owner.y - 1.0f, owner.z};
    for (Held& bot : rezzers)
        bot.dest.reset();
    std::array<std::optional<HazardPoint>, 2> aimed;
    GroupRezMemory memory;
    GroupRezCasters casters;
    std::vector<std::uint64_t> gone;
    std::vector<HazardZone> zones;
    std::uint64_t version = 0;
    HallRez out;
    int casting = -1;
    float const dt = 0.05f;
    for (int tick = 0; static_cast<float>(tick) * dt < seconds; ++tick)
    {
        float const t = start + static_cast<float>(tick) * dt;
        auto const now = static_cast<std::uint64_t>(t * 1000.0f);
        for (Poison const& p : PoisonsAt(t))
        {
            if (std::find(gone.begin(), gone.end(), p.id) != gone.end()
                || std::none_of(rezzers.begin(), rezzers.end(), [&](Held const& m) { return Dist(m.at, p.at) <= 1.5f; }))
                continue;
            ++out.setOff;
            gone.push_back(p.id);
            out.caught += static_cast<int>(std::count_if(rezzers.begin(), rezzers.end(),
                [&](Held const& m) { return Dist(m.at, p.at) <= 5.0f; }));
        }
        if (tick % 10 == 0)
        {
            zones.clear();
            for (HazardZone const& zone : PoisonZones(t))
                if (std::find(gone.begin(), gone.end(), zone.id) == gone.end())
                    zones.push_back(zone);
            ++version;
        }
        for (Held& bot : rezzers) // ReleaseThreatenedWalkers
            if (t < bot.heldUntil && HazardMovingThreat(bot.at, WalkTo(bot.dest), zones, 1.5f))
                bot.heldUntil = -1.0f;
        if (casting >= 0)
        {
            Held& caster = rezzers[static_cast<std::size_t>(casting)];
            if (t >= caster.castEnd)
            {
                out.raised = true;
                out.seconds = t - start;
                return out;
            }
            if (tick % 10 == 0) // InterruptDoomedCasts
            {
                std::optional<HazardExitAnswer> answer;
                if (caster.memo)
                    answer = HazardExitAnswer{caster.asked, caster.moved, caster.askedMs};
                auto const left = static_cast<std::int32_t>((caster.castEnd - t) * 1000.0f);
                if (HazardInterruptCast(caster.at, zones, 1.5f, HazardCast::Preparing, caster.castEnd - t,
                        HazardExitStateForCast(answer, caster.at, now, 10000, left)))
                {
                    caster.castEnd = -1.0f;
                    casting = -1;
                    ++out.interrupts;
                }
            }
        }
        if (tick % 20 == 0 && casting < 0) // TickGroupRez
        {
            std::vector<HazardBlaster> const blasters = PoisonBlasters(t, gone);
            std::vector<GroupRezCandidate> candidates;
            for (std::size_t i = 0; i < rezzers.size(); ++i)
            {
                GroupRezCandidate c;
                c.guid = static_cast<std::uint32_t>(i + 1);
                c.distance = Dist(rezzers[i].at, body);
                c.castRange = 30.0f;
                c.los = true;
                c.mana = 1000;
                c.manaCost = 100;
                float const cast = 10.0f + kHazardEscapeAfterCast;
                c.hazard = spots ? HazardRezStartRefused(rezzers[i].at, blasters, 1.5f, cast)
                                 : HazardBlastComes(rezzers[i].at, blasters, 1.5f, cast);
                candidates.push_back(c);
            }
            GroupRezBody state;
            state.bot = true;
            state.instance = true;
            GroupRezDecision const decision = DecideGroupRez(state, false, candidates, memory, casters, now, 0);
            if (decision.step == GroupRezStep::Cast)
            {
                Held& caster = rezzers[decision.caster - 1];
                caster.castEnd = t + 10.0f;
                caster.dest.reset();
                caster.exitWalk = false;
                caster.heldUntil = -1.0f;
                casting = static_cast<int>(decision.caster) - 1;
                ++out.casts;
                out.castsInBand += LaneYards(caster.at) <= 6.5f ? 1 : 0;
            }
            else if (decision.step == GroupRezStep::Approach)
            {
                Held& walker = rezzers[decision.caster - 1];
                std::optional<HazardPoint>& kept = aimed[decision.caster - 1];
                HazardPoint target = body;
                std::vector<HazardLaneBand> const bands = HazardLaneBands(blasters, 1.5f);
                if (!spots || decision.block != GroupRezBlock::Hazard)
                    kept.reset();
                else if (kept && HazardRezSpotHolds(*kept, body, 28.0f, bands))
                    target = *kept;
                else if (auto const found = HazardRezSpots(walker.at, body, 28.0f, bands, 1); !found.empty())
                {
                    target = *(kept = found.front());
                    ++out.spots;
                }
                else
                    kept.reset();
                walker.dest = target;
                walker.exitWalk = false;
                walker.heldUntil = t + 1.5f;
            }
        }
        if (tick % 2 == 0)
            for (std::size_t i = 0; i < rezzers.size(); ++i)
                if (static_cast<int>(i) != casting && t >= rezzers[i].heldUntil)
                    AiTurn(rezzers[i], zones, version, now, t, owner, true, true);
        for (std::size_t i = 0; i < rezzers.size(); ++i)
        {
            Held& bot = rezzers[i];
            if (!bot.dest || static_cast<int>(i) == casting)
                continue;
            float const left = Dist(bot.at, *bot.dest);
            float const move = std::min(left, kRunSpeed * dt);
            if (left > 0.001f)
            {
                bot.at.x += (bot.dest->x - bot.at.x) / left * move;
                bot.at.y += (bot.dest->y - bot.at.y) / left * move;
            }
            if (left - move < 0.001f)
            {
                bot.dest.reset();
                bot.exitWalk = false;
            }
        }
    }
    return out;
}
}

// Where a rezzer refused for a blast casts from instead, on the hall's lanes: a scan seeing one slime on each marks
// each lane, its line carried back toward the head and on to its end, 6.5 yards wide (Explode's 5 and the reach). For
// a body on lane 1's line, the spots lie out of every lane's walk by more than that, within range of the body, nearest
// the rezzer first; a slime spawned after the scan reaches none of them; out of range of any, none.
LEEROY_TEST(Hazard_ARezzerRefusedInALaneGetsASpotOutOfEveryLane)
{
    float const reach = 1.5f;
    std::vector<HazardBlaster> npcs;
    for (int lane = 0; lane < 3; ++lane)
    {
        PoisonLane const& l = kPoisonLanes[lane];
        float const length = Dist(l.start, l.end);
        HazardPoint const at = OnLane(lane, length / 2.0f);
        npcs.push_back({at, (l.end.x - l.start.x) / length * kPoisonSpeed, (l.end.y - l.start.y) / length * kPoisonSpeed,
            length / 2.0f / kPoisonSpeed, 5.0f, true});
    }
    std::vector<HazardLaneBand> const bands = HazardLaneBands(npcs, reach);
    CHECK_EQ(bands.size(), 3u);
    for (int lane = 0; lane < 3; ++lane)
    {
        PoisonLane const& l = kPoisonLanes[lane];
        CHECK(Dist(bands[lane].to, l.end) < 0.01f);                                   // on to its end
        CHECK(Dist(bands[lane].from, OnLane(lane, Dist(l.start, l.end) / 2.0f - kHazardLaneBackYards)) < 0.01f);
        CHECK(Dist(bands[lane].from, npcs[lane].at) > Dist(l.start, npcs[lane].at)); // back past its head
        CHECK_EQ(bands[lane].radius, 6.5f);
    }
    HazardPoint const body = OnLane(1, 20.0f);
    HazardPoint const rezzer{body.x + 1.5f, body.y + 1.0f, body.z};
    CHECK(!HazardOutOfBands(body, bands)); // round 5 walked it onto the body
    std::vector<HazardPoint> const spots = HazardRezSpots(rezzer, body, 28.0f, bands, 8);
    CHECK_EQ(spots.size(), 8u);
    if (spots.empty())
        return;
    for (std::size_t k = 0; k < spots.size(); ++k)
    {
        CHECK(HazardOutOfBands(spots[k], bands));
        CHECK(LaneYards(spots[k]) > 6.5f);
        CHECK(Dist(spots[k], body) <= 28.0f);
        CHECK(k == 0 || Dist(rezzer, spots[k - 1]) <= Dist(rezzer, spots[k]));
    }
    // A slime that spawns at lane 1's head after the scan never reaches the spot within a 10 s rez and 1 s.
    PoisonLane const& middle = kPoisonLanes[1];
    float const length = Dist(middle.start, middle.end);
    HazardBlaster const spawned{middle.start, (middle.end.x - middle.start.x) / length * kPoisonSpeed,
        (middle.end.y - middle.start.y) / length * kPoisonSpeed, length / kPoisonSpeed, 5.0f, true};
    CHECK(!HazardBlastComes(spots.front(), {spawned}, reach, 11.0f));
    CHECK(HazardBlastComes(rezzer, {spawned}, reach, 11.0f));
    // No spot within range: none, and the job walks it to the body as before.
    CHECK(HazardRezSpots(rezzer, body, 4.0f, bands, 8).empty());
    CHECK(HazardRezSpots(rezzer, body, 0.0f, bands, 8).empty());
}

// The spot is the nearest to the rezzer out of the bands: on one lane down the y axis, from just either side of its
// line, the first grid point past 6.5 yards on its own side; a rezzer already out of every band stays where it is; a
// slime standing still marks a circle; a lane on another floor marks nothing here.
LEEROY_TEST(Hazard_TheCastSpotIsTheNearestOutOfTheLanes)
{
    HazardPoint const body{0, 0, 0};
    std::vector<HazardLaneBand> const bands =
        HazardLaneBands({HazardBlaster{{0, 10, 0}, 0.0f, -2.5f, 8.0f, 5.0f, true}}, 1.5f);
    CHECK_EQ(bands.size(), 1u);
    CHECK(Dist(bands[0].from, {0, 50, 0}) < 0.01f);
    CHECK(Dist(bands[0].to, {0, -10, 0}) < 0.01f);
    auto const first = [&](HazardPoint rezzer, std::vector<HazardLaneBand> const& in)
    {
        auto const found = HazardRezSpots(rezzer, body, 28.0f, in, 1);
        return found.empty() ? HazardPoint{1000, 1000, 0} : found.front();
    };
    CHECK(Dist(first({-1, 0, 0}, bands), {-7, 0, 0}) < 0.01f);
    CHECK(Dist(first({1, 0, 0}, bands), {7, 0, 0}) < 0.01f);
    CHECK(Dist(first({-1, 3, 0}, bands), {-7, 3, 0}) < 0.01f);
    CHECK(Dist(first({0, -20, 0}, bands), {0, -20, 0}) < 0.01f); // past the lane's end: out already
    // Just past its end: round the end's cap, nearer than straight on down the line (0, -17).
    HazardPoint const capped = first({0, -12, 0}, bands);
    CHECK(HazardOutOfBands(capped, bands));
    CHECK(Dist(capped, {0, -12, 0}) < 5.0f);
    std::vector<HazardLaneBand> const standing = HazardLaneBands({HazardBlaster{{0, 0, 0}, 0, 0, 0, 5.0f, true}}, 1.5f);
    CHECK(Dist(standing[0].from, standing[0].to) < 0.01f);
    HazardPoint const round = first({1, 0, 0}, standing);
    CHECK(Dist(round, body) > 6.5f);
    CHECK(Dist(round, {1, 0, 0}) < 6.0f); // just out of the circle, on the rezzer's side
    std::vector<HazardLaneBand> const above =
        HazardLaneBands({HazardBlaster{{0, 10, 12.0f}, 0.0f, -2.5f, 8.0f, 5.0f, true}}, 1.5f);
    CHECK(Dist(first({1, 0, 0}, above), {1, 0, 0}) < 0.01f);
    // Nothing that blasts.
    CHECK(HazardLaneBands({HazardBlaster{{0, 10, 0}, 0.0f, -2.5f, 8.0f, 0.0f, true}}, 1.5f).empty());
}

// The start check sees only the slimes there now. A rezzer standing 5.5 yards off lane 1's line near its head, the
// lane's last slime already past it and walking away, is clear of every blast for its 10 s rez; but the next slime
// spawns at the head within 5 s and passes it within its blast. Standing in the lane's band, it is refused, and walks
// to a spot out of every band, which the next slime never reaches.
LEEROY_TEST(Hazard_ARezIsNotBegunInALaneBandWithNoSlimeBehindIt)
{
    float const reach = 1.5f;
    float const cast = 10.0f + kHazardEscapeAfterCast;
    PoisonLane const& lane = kPoisonLanes[1];
    float const length = Dist(lane.start, lane.end);
    float const ux = (lane.end.x - lane.start.x) / length;
    float const uy = (lane.end.y - lane.start.y) / length;
    auto const down = [&](float yards, float aside)
    {
        return HazardPoint{lane.start.x + ux * yards - uy * aside, lane.start.y + uy * yards + ux * aside,
            lane.start.z};
    };
    auto const walker = [&](float yards)
    {
        return HazardBlaster{down(yards, 0.0f), ux * kPoisonSpeed, uy * kPoisonSpeed,
            (length - yards) / kPoisonSpeed, 5.0f, true};
    };
    HazardPoint const rezzer = down(8.0f, 5.5f);
    std::vector<HazardBlaster> const scan{walker(14.0f)}; // past it, walking on down the lane
    CHECK(!HazardBlastComes(rezzer, scan, reach, cast));  // round 5's check alone began the rez
    CHECK(HazardBlastComes(rezzer, {walker(0.0f)}, reach, cast)); // the slime that spawns 2 s later passes it
    CHECK(HazardRezStartRefused(rezzer, scan, reach, cast));
    std::vector<HazardPoint> const spots = HazardRezSpots(rezzer, down(10.0f, 0.0f), 28.0f,
        HazardLaneBands(scan, reach), 1);
    CHECK_EQ(spots.size(), 1u);
    if (spots.empty())
        return;
    CHECK(!HazardRezStartRefused(spots.front(), scan, reach, cast));
    CHECK(!HazardBlastComes(spots.front(), {walker(0.0f)}, reach, cast));
    // Out of every band and clear of the slimes there: begun, as before.
    CHECK(!HazardRezStartRefused(down(8.0f, 7.0f), scan, reach, cast));
}

// The tries spread round the body: on one lane down the y axis, the nearest spot to a rezzer just west of the line
// is (-7, 0), and the rest of a sector's spots lie along that one band edge; one a sector puts the other side of the
// lane, 13 yards on, among the tries, so a wall along the west edge (the job's navmesh and sight checks) still leaves
// a spot. Each try lies in a sector of its own, nearest the rezzer first.
LEEROY_TEST(Hazard_CastSpotsSpreadRoundTheBody)
{
    HazardPoint const body{0, 0, 0};
    HazardPoint const rezzer{-1, 0, 0};
    std::vector<HazardLaneBand> const bands =
        HazardLaneBands({HazardBlaster{{0, 10, 0}, 0.0f, -2.5f, 8.0f, 5.0f, true}}, 1.5f);
    std::vector<HazardPoint> const spots = HazardRezSpots(rezzer, body, 28.0f, bands, kHazardRezSectors);
    CHECK_EQ(spots.size(), static_cast<std::size_t>(kHazardRezSectors));
    if (spots.empty())
        return;
    CHECK(Dist(spots.front(), {-7, 0, 0}) < 0.01f);
    std::vector<int> sectors;
    for (std::size_t k = 0; k < spots.size(); ++k)
    {
        CHECK(HazardOutOfBands(spots[k], bands));
        CHECK(Dist(spots[k], body) <= 28.0f);
        CHECK(k == 0 || Dist(rezzer, spots[k - 1]) <= Dist(rezzer, spots[k]));
        sectors.push_back(static_cast<int>((std::atan2(spots[k].y, spots[k].x) + 3.14159265f) / (3.14159265f / 4.0f)));
    }
    std::sort(sectors.begin(), sectors.end());
    CHECK(std::adjacent_find(sectors.begin(), sectors.end()) == sectors.end());
    // A wall along the band's west edge turns away every spot west of the lane: one east of it is still tried.
    auto const east = std::find_if(spots.begin(), spots.end(), [](HazardPoint const& p) { return p.x > 0.0f; });
    CHECK(east != spots.end());
    if (east != spots.end())
        CHECK(east->x > 6.5f);
}

// While a rezzer walks to its cast spot, the spot is kept as long as it stays in range and out of every band on the
// fresh scan (a slime moving on down its lane marks the same band); a new lane's band over it, or the body out of
// range of it, has a new one searched for.
LEEROY_TEST(Hazard_ARezzersCastSpotHoldsWhileOutOfTheLanes)
{
    HazardPoint const body{0, 0, 0};
    HazardPoint const spot{-7, 0, 0};
    std::vector<HazardLaneBand> const now =
        HazardLaneBands({HazardBlaster{{0, 10, 0}, 0.0f, -2.5f, 8.0f, 5.0f, true}}, 1.5f);
    std::vector<HazardLaneBand> const later =
        HazardLaneBands({HazardBlaster{{0, 5, 0}, 0.0f, -2.5f, 6.0f, 5.0f, true}}, 1.5f);
    CHECK(HazardRezSpotHolds(spot, body, 28.0f, now));
    CHECK(HazardRezSpotHolds(spot, body, 28.0f, later));
    std::vector<HazardLaneBand> const across =
        HazardLaneBands({HazardBlaster{{-20, -1, 0}, 2.5f, 0.0f, 12.0f, 5.0f, true}}, 1.5f); // a lane along the x axis
    CHECK(!HazardRezSpotHolds(spot, body, 28.0f, across));
    CHECK(!HazardRezSpotHolds(spot, body, 6.0f, now));
}

// Yogg-Saron's Ominous Clouds drift round the room in circles (MoveCirclePath): a band along a cloud's current tangent
// would refuse a rezzer on a line the cloud curves away from. Only lane walkers (a rule's `walks`: straight to a known
// end) mark lanes; a cloud marks none, and only its blast within the cast refuses a start, as round 5's check did.
LEEROY_TEST(Hazard_ACirclingCloudMarksNoLaneButItsBlastStillRefuses)
{
    float const reach = 1.5f;
    float const cast = 10.0f + kHazardEscapeAfterCast;
    float const burst = HazardBurstRadius(*ProximityHazardFor(33292), 0.0f, 0.0f, 1.0f); // 6 + 1 + 1.5
    CHECK(!ProximityHazardFor(33292)->walks);
    // Drifting east along y = 0 at 2 yards a second for 3 s, to its next circle point at (6, 0).
    HazardBlaster const cloud{{0, 0, 0}, 2.0f, 0.0f, 3.0f, burst, false};
    CHECK(HazardLaneBands({cloud}, reach).empty());
    HazardPoint const behind{-25, 0, 0}; // on its tangent, behind it: a lane walker's band would cover it
    CHECK(!HazardOutOfBands(behind, HazardLaneBands({HazardBlaster{{0, 0, 0}, 2.0f, 0.0f, 3.0f, burst, true}}, reach)));
    CHECK(!HazardRezStartRefused(behind, {cloud}, reach, cast));
    CHECK(HazardRezStartRefused({8, 5, 0}, {cloud}, reach, cast)); // within its blast and reach of its drift
    CHECK(HazardBlastComes({8, 5, 0}, {cloud}, reach, cast));
    CHECK(HazardRezSpots({8, 5, 0}, {8, 0, 0}, 28.0f, HazardLaneBands({cloud}, reach), 8).size() == 8u); // no band
}

// A bot walked back into a zone that stays three times in the window yields it to that mover (NoteHazardZoneEntry).
// A moving npc coming onto its spot before it stands in the npc's zone is no such entry: the escape from it is still
// planned (EscapeOnly), though not an exit from the yielded zone, and the zone's entries count all the same, so the
// yield starts on that answer and holds for the answers after; with nothing coming, the yield stands (Codex, #544).
LEEROY_TEST(Hazard_AMovingThreatOverridesAYieldToZonesThatStay)
{
    HazardZone const pool{0, 0, 0, 3.0f, 7};
    CHECK(HazardExitPlanFor(HazardEntry::Exit, false) == HazardExitPlan::Exit);
    CHECK(HazardExitPlanFor(HazardEntry::Exit, true) == HazardExitPlan::Exit);
    CHECK(HazardExitPlanFor(HazardEntry::Yielded, false) == HazardExitPlan::Yield);
    CHECK(HazardExitPlanFor(HazardEntry::YieldStarts, false) == HazardExitPlan::Yield);
    CHECK(HazardExitPlanFor(HazardEntry::Yielded, true) == HazardExitPlan::EscapeOnly);
    CHECK(HazardExitPlanFor(HazardEntry::YieldStarts, true) == HazardExitPlan::EscapeOnly);
    // The same walk back into the pool, with and without a slime coming at the last two answers: the guard keeps
    // the same counts and yield, and only what the exit does differs.
    auto const walk = [&](bool threat)
    {
        HazardExitGuard guard;
        std::vector<HazardExitPlan> plans;
        std::uint64_t now = 1000;
        int const entries = static_cast<int>(kHazardExitsPerWindow) + 1;
        for (int entry = 0; entry < entries; ++entry, now += 1000)
        {
            plans.push_back(HazardExitPlanFor(NoteHazardZoneEntry(guard, {pool}, now), threat && entry + 2 >= entries));
            guard.standing.clear(); // stood clear between entries
        }
        return std::pair{guard, plans};
    };
    auto const [calm, calmPlans] = walk(false);
    auto const [coming, comingPlans] = walk(true);
    CHECK(calmPlans.back() == HazardExitPlan::Yield);
    CHECK(comingPlans.back() == HazardExitPlan::EscapeOnly);
    CHECK(calmPlans[kHazardExitsPerWindow - 1] == HazardExitPlan::Yield); // the entry that starts the yield
    CHECK(comingPlans[kHazardExitsPerWindow - 1] == HazardExitPlan::EscapeOnly);
    CHECK(calmPlans.front() == HazardExitPlan::Exit);
    CHECK(comingPlans.front() == HazardExitPlan::Exit);
    CHECK_EQ(coming.zones.size(), calm.zones.size());
    CHECK_EQ(coming.zones.at(7).exits, calm.zones.at(7).exits);
    CHECK_EQ(coming.zones.at(7).yieldUntil, calm.zones.at(7).yieldUntil);
    CHECK(HazardExitYielded(coming, {7}, 1000 + 1000 * kHazardExitsPerWindow));
}

// Dungeon-clear off, he leads the hall himself and stands by a member that died on a lane, his two rezzers following
// him (RezInTheHall). Round 5 refused every start in the lane's band and walked the elected rezzer onto the body: the
// guard stepped it 4.5-6 yards aside, still in the band, follow took it back by him, and the next pass sent it to the
// body again, so the body was not raised. Walked to the nearest spot out of every lane instead, it casts from there.
LEEROY_TEST(Hazard_AGroupRezInTheHallWithDungeonClearOffRaisesTheBody)
{
    int runs = 0, raised5 = 0, raised6 = 0, inBand6 = 0, casts6 = 0, setOff6 = 0, caught6 = 0, spots6 = 0;
    int interrupts6 = 0, setOff5 = 0, inBand5 = 0;
    float slowest = 0.0f, total = 0.0f;
    for (int lane = 0; lane < 3; ++lane)
        for (float walked : {12.0f, 20.0f, 28.0f})
            for (float aside : {-4.0f, 4.0f})
                for (int phase = 0; phase < 5; ++phase)
                {
                    float const start = 20.0f + static_cast<float>(phase);
                    ++runs;
                    HallRez const round5 = RezInTheHall(lane, walked, aside, start, false, 60.0f);
                    HallRez const round6 = RezInTheHall(lane, walked, aside, start, true, 60.0f);
                    raised5 += round5.raised ? 1 : 0;
                    setOff5 += round5.setOff;
                    inBand5 += round5.castsInBand;
                    raised6 += round6.raised ? 1 : 0;
                    inBand6 += round6.castsInBand;
                    casts6 += round6.casts;
                    setOff6 += round6.setOff;
                    caught6 += round6.caught;
                    spots6 += round6.spots;
                    interrupts6 += round6.interrupts;
                    if (round6.raised)
                    {
                        slowest = std::max(slowest, round6.seconds);
                        total += round6.seconds;
                    }
                }
    std::printf("group rez in the hall, dc off, over %d runs: round 5 raised %d (casts in a band %d, set off %d); "
                "cast spots raised %d, slowest %.1f s, mean %.1f s, casts %d (in a band %d), interrupts %d, walks to a "
                "spot %d, set off %d, caught %d\n",
        runs, raised5, inBand5, setOff5, raised6, static_cast<double>(slowest),
        static_cast<double>(raised6 ? total / static_cast<float>(raised6) : 0.0f), casts6, inBand6, interrupts6, spots6,
        setOff6, caught6);
    CHECK_EQ(raised6, runs);
    CHECK_EQ(inBand6, 0);
    CHECK(slowest <= 30.0f);
    CHECK(raised5 * 2 < runs); // round 5 shuttles
}

// The dojo gate's rest case (#583, 2026-12-10): dungeon-clear's Smart Rest sits the party down in a lane and
// playerbots' food cheat holds each member's AI for up to 20 s, so the exit never runs and slime after slime walks
// into a seated party. Waking a held member the exit would move lets it step aside and sit down again off the lane.
LEEROY_TEST(Hazard_ADungeonClearSmartRestInALaneSetsNoSlimeOff)
{
    RestRun asleep, woken;
    int runs = 0;
    for (int lane = 0; lane < 3; ++lane)
        for (float walked : {20.0f, 27.0f})
            for (int phase = 0; phase < 20; ++phase)
            {
                float const start = 20.0f + static_cast<float>(phase) * 0.25f;
                ++runs;
                auto add = [](RestRun& total, RestRun const& run)
                {
                    total.setOff += run.setOff;
                    total.hits += run.hits;
                    total.samples += run.samples;
                    total.nearSlot += run.nearSlot;
                };
                add(asleep, DcRest(lane, walked, start, true, true, false, false, 0, 1));
                add(woken, DcRest(lane, walked, start, true, true, false, false, 0, 2));
            }
    std::printf("smart rest over %d runs: set off / caught: nothing wakes a held member %d/%d, woken when the exit "
                "would move it %d/%d (near park %d/%d)\n",
        runs, asleep.setOff, asleep.hits, woken.setOff, woken.hits, woken.nearSlot, woken.samples);
    CHECK(asleep.setOff > runs); // the gate's shape: slime after slime walks into the seated party
    CHECK(asleep.hits > asleep.setOff);
    CHECK_EQ(woken.setOff, 0);
    CHECK_EQ(woken.hits, 0);
    CHECK(woken.nearSlot * 100 >= woken.samples * 90); // and the party still rests round its park
}
