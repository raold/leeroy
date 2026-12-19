// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "LeeroyMechanicSpacing.h"
#include "TestHarness.h"

#include <algorithm>
#include <cmath>
#include <limits>
#include <vector>

using namespace Leeroy::Guild;

namespace
{
constexpr float kReach = 1.5f;
constexpr float kYards = 9.5f;
constexpr float kPi = 3.14159265358979f;

float Distance(HazardPoint a, HazardPoint b)
{
    return std::hypot(a.x - b.x, a.y - b.y);
}

bool Near(float a, float b, float tolerance = 0.01f)
{
    return std::fabs(a - b) <= tolerance;
}

float NearestTo(HazardPoint at, std::vector<HazardPoint> const& others)
{
    float nearest = 1e9f;
    for (HazardPoint const& other : others)
        nearest = std::min(nearest, Distance(at, other));
    return nearest;
}

SpacingFacts Idle(std::uint8_t role)
{
    SpacingFacts facts;
    facts.on = true;
    facts.engaged = true;
    facts.role = role;
    facts.combat = true;
    return facts;
}
}

LEEROY_TEST(SpacingListsDeathwhisperAtDeathAndDecaysReach)
{
    auto const encounter = SpacingEncounterOn(631);
    CHECK(encounter.has_value());
    CHECK_EQ(encounter->boss, 36855u);
    // Death and Decay: an 8-yard circle, and the core counts the target's 1.5-yard combat reach.
    CHECK(Near(encounter->yards, 8.0f + 1.5f));
    CHECK(!SpacingEncounterOn(649).has_value());
    CHECK(!SpacingEncounterOn(0).has_value());
}

LEEROY_TEST(SpacingMovesHealersAndRangedOnlyMeleeAndTanksStayOnTheBoss)
{
    CHECK(SpacingRole(kMechanicHealer));
    CHECK(SpacingRole(kMechanicRanged));
    CHECK(!SpacingRole(kMechanicMelee));
    CHECK(!SpacingRole(kMechanicTank));
    CHECK(SpacingApplies(Idle(kMechanicHealer)));
    CHECK(SpacingApplies(Idle(kMechanicRanged)));
    CHECK(!SpacingApplies(Idle(kMechanicMelee)));
    CHECK(!SpacingApplies(Idle(kMechanicTank)));
}

LEEROY_TEST(SpacingSwitchOffObservesTheEncounterButNeverSpaces)
{
    // Spacing off (a control arm): the run and phase lines are still logged, the spacing never runs (no keys, so
    // SpacingBinds answers false, no owner read, no hazard scan) and no body may space.
    SpacingEngagement off = SpacingEngagementFor(true, true, false);
    CHECK(off.observe);
    CHECK(!off.space);
    SpacingFacts facts = Idle(kMechanicRanged);
    facts.on = false;
    CHECK(!SpacingApplies(facts));
    // Spacing on: both.
    SpacingEngagement const on = SpacingEngagementFor(true, true, true);
    CHECK(on.observe && on.space);
    // The responder off (no table, Leeroy.Mechanics.Enable 0) or no boss in the fight: nothing at all.
    for (bool spacing : {false, true})
    {
        SpacingEngagement const none = SpacingEngagementFor(false, true, spacing);
        CHECK(!none.observe && !none.space);
        SpacingEngagement const idle = SpacingEngagementFor(true, false, spacing);
        CHECK(!idle.observe && !idle.space);
    }
}

LEEROY_TEST(SpacingChurnCountsLivingHealersAndRangedInTheFight)
{
    CHECK(SpacingCountsBot(kMechanicHealer, true, true));
    CHECK(SpacingCountsBot(kMechanicRanged, true, true));
    CHECK(!SpacingCountsBot(kMechanicRanged, false, true)); // dead
    CHECK(!SpacingCountsBot(kMechanicHealer, true, false)); // waiting outside the fight
    CHECK(!SpacingCountsBot(kMechanicMelee, true, true));
    CHECK(!SpacingCountsBot(kMechanicTank, true, true));
}

LEEROY_TEST(SpacingSwitchOffLeavesEveryBodyAlone)
{
    for (std::uint8_t role : {kMechanicTank, kMechanicHealer, kMechanicMelee, kMechanicRanged})
    {
        SpacingFacts facts = Idle(role);
        facts.on = false;
        CHECK(!SpacingApplies(facts));
    }
}

LEEROY_TEST(SpacingWaitsWhileAMechanicBindsTheBotOrSomethingElseOwnsIt)
{
    SpacingFacts facts = Idle(kMechanicRanged);
    facts.bound = true; // answering Death and Decay: not idle
    CHECK(!SpacingApplies(facts));
    facts = Idle(kMechanicRanged);
    facts.yielded = true; // the raid lead's order or a stock forced move
    CHECK(!SpacingApplies(facts));
    facts = Idle(kMechanicHealer);
    facts.hazard = true; // the hazard exit first
    CHECK(!SpacingApplies(facts));
    facts = Idle(kMechanicHealer);
    facts.engaged = false; // the boss is not in combat (or dead)
    CHECK(!SpacingApplies(facts));
    facts = Idle(kMechanicHealer);
    facts.combat = false;
    CHECK(!SpacingApplies(facts));
}

LEEROY_TEST(SpacingCrowdedIsTheNearestOtherOnTheFloorInsideTheSpacing)
{
    HazardPoint const at{0, 0, 0};
    CHECK(SpacingCrowded(at, {{9.4f, 0, 0}}, kYards));
    CHECK(!SpacingCrowded(at, {{9.6f, 0, 0}}, kYards));
    CHECK(!SpacingCrowded(at, {{0, 9.5f, 0}}, kYards));
    CHECK(!SpacingCrowded(at, {{2, 0, 12}}, kYards)); // another floor
    CHECK(!SpacingCrowded(at, {}, kYards));
    CHECK(!SpacingCrowded(at, {{1, 0, 0}}, 0.0f));
}

LEEROY_TEST(SpacingStepsStraightAwayAndOnlyAsFarAsClearsTheNearest)
{
    HazardPoint const at{0, 0, 0};
    // One member 8 yards east: 2 yards west clears it (and every spot offered clears it, at most kSpacingStepOffers).
    auto steps = SpacingSteps(at, {{8, 0, 0}}, kYards, {}, {}, kReach, 0.0f);
    CHECK_EQ(steps.size(), kSpacingStepOffers);
    for (HazardPoint const& step : steps)
        CHECK(NearestTo(step, {{8, 0, 0}}) >= kYards + kSpacingSlackYards - 0.01f);
    CHECK(Near(steps.front().x, -(kYards + kSpacingSlackYards - 8.0f)));
    CHECK(Near(steps.front().y, 0.0f));
    // One on top of the bot's elbow: no spot within reach clears it, so the one that clears most, straight away and
    // never more than kSpacingStepYards an answer.
    steps = SpacingSteps(at, {{2, 0, 0}}, kYards, {}, {}, kReach, 0.0f);
    CHECK(Near(Distance(at, steps.front()), kSpacingStepYards));
    CHECK(steps.front().x < 0);
    // Just inside: what clears it, and never under kSpacingMinStepYards.
    steps = SpacingSteps(at, {{9.45f, 0, 0}}, kYards, {}, {}, kReach, 0.0f);
    CHECK(Near(Distance(at, steps.front()), std::max(kSpacingMinStepYards, kYards + kSpacingSlackYards - 9.45f)));
    // Not crowded: nothing.
    CHECK(SpacingSteps(at, {{10, 0, 0}}, kYards, {}, {}, kReach, 0.0f).empty());
}

LEEROY_TEST(SpacingStepsWeighTheCrowdByHowFarInsideEachStands)
{
    HazardPoint const at{0, 0, 0};
    // A near member east and a far one north: away from both, more from the near one.
    auto const steps = SpacingSteps(at, {{3, 0, 0}, {0, 8, 0}}, kYards, {}, {}, kReach, 0.0f);
    CHECK(!steps.empty());
    CHECK(steps.front().x < 0);
    CHECK(steps.front().y < 0);
    CHECK(std::fabs(steps.front().x) > std::fabs(steps.front().y));
    // Two on either side cancel: the third, south, decides.
    auto const pinched = SpacingSteps(at, {{4, 0, 0}, {-4, 0, 0}, {0, -6, 0}}, kYards, {}, {}, kReach, 0.0f);
    CHECK(Near(pinched.front().x, 0.0f));
    CHECK(pinched.front().y > 0);
}

LEEROY_TEST(SpacingStepsTakeTheFallbackWhenTheOthersStandOnTheBot)
{
    HazardPoint const at{5, 5, 0};
    auto const steps = SpacingSteps(at, {{5, 5, 0}}, kYards, {}, {}, kReach, kPi / 2);
    CHECK(!steps.empty());
    CHECK(Near(steps.front().x, 5.0f));
    CHECK(Near(steps.front().y, 5.0f + kSpacingStepYards));
}

LEEROY_TEST(SpacingKeepsRangedInRangeOfTheBossAndHealersInRangeOfTheTanks)
{
    // playerbots' own stand-offs, less half a yard: stock never walks a spaced bot back.
    static_assert(kSpacingRangedYards < 28.5f && kSpacingHealerYards < 38.5f);
    HazardPoint const boss{0, 0, 0};
    // A ranged member 26 yards out, crowded from the boss's side: straight out would leave its range.
    HazardPoint const at{26, 0, 0};
    std::vector<SpacingLeash> const ranged{{boss, kSpacingRangedYards}};
    auto const steps = SpacingSteps(at, {{24, 0, 0}}, kYards, ranged, {}, kReach, 0.0f);
    CHECK(!steps.empty());
    for (HazardPoint const& step : steps)
        CHECK(Distance(step, boss) <= kSpacingRangedYards + 0.001f);
    CHECK(std::fabs(steps.front().y) > 0.1f); // turned along the arc, not out
    // Already beyond its range (stock brings it back): a step never takes it farther still.
    HazardPoint const beyond{30, 0, 0};
    auto const back = SpacingSteps(beyond, {{30, 2, 0}}, kYards, ranged, {}, kReach, 0.0f);
    CHECK(!back.empty());
    for (HazardPoint const& step : back)
        CHECK(Distance(step, boss) <= 30.0f + 0.001f);
    CHECK(back.front().x < 30.0f);
    // A healer keeps every tank within its range, or no farther than it stands.
    HazardPoint const tankA{0, 0, 0};
    HazardPoint const tankB{0, 10, 0};
    HazardPoint const healer{37, 0, 0};
    std::vector<SpacingLeash> const heal{{tankA, kSpacingHealerYards}, {tankB, kSpacingHealerYards}};
    auto const healSteps = SpacingSteps(healer, {{34, 0, 0}}, kYards, heal, {}, kReach, 0.0f);
    CHECK(!healSteps.empty());
    for (HazardPoint const& step : healSteps)
    {
        CHECK(Distance(step, tankA) <= kSpacingHealerYards + 0.001f);
        CHECK(Distance(step, tankB) <= std::max(kSpacingHealerYards, Distance(healer, tankB)) + 0.001f);
    }
    // Hemmed in against its range on every side offered: no step at all, it stays.
    HazardPoint const edge{kSpacingRangedYards, 0, 0};
    CHECK(SpacingSteps(edge, {{kSpacingRangedYards - 7.0f, 0, 0}}, kYards, ranged, {}, kReach, 0.0f).empty());
    CHECK(SpacingKeepsLeashes(edge, {kSpacingRangedYards - 1.0f, 0, 0}, ranged));
    CHECK(!SpacingKeepsLeashes(edge, {kSpacingRangedYards + 1.0f, 0, 0}, ranged));
}

LEEROY_TEST(SpacingStepsStayOutOfKnownGroundHazards)
{
    HazardPoint const at{0, 0, 0};
    HazardZone fire;
    fire.x = -4;
    fire.y = 0;
    fire.z = 0;
    fire.radius = 1;
    auto const steps = SpacingSteps(at, {{2, 0, 0}}, kYards, {}, {fire}, kReach, 0.0f);
    CHECK(!steps.empty());
    for (HazardPoint const& step : steps)
        CHECK(HazardClear(step, {fire}, kReach));
    CHECK(std::fabs(steps.front().y) > 0.1f);
}

LEEROY_TEST(SpacingStepsSettleARangedPackBeyondTheSpacing)
{
    // Five casters within 4 yards, each stepping once an answer from where the others stand: they spread.
    std::vector<HazardPoint> pack{{0, 0, 0}, {2, 0, 0}, {0, 2, 0}, {-2, 1, 0}, {1, -2, 0}};
    for (int round = 0; round < 40; ++round)
        for (std::size_t i = 0; i < pack.size(); ++i)
        {
            std::vector<HazardPoint> others;
            for (std::size_t j = 0; j < pack.size(); ++j)
                if (j != i)
                    others.push_back(pack[j]);
            auto const steps = SpacingSteps(pack[i], others, kYards, {}, {}, kReach, float(i));
            if (!steps.empty())
                pack[i] = steps.front();
        }
    for (std::size_t i = 0; i < pack.size(); ++i)
    {
        std::vector<HazardPoint> others;
        for (std::size_t j = 0; j < pack.size(); ++j)
            if (j != i)
                others.push_back(pack[j]);
        CHECK(NearestTo(pack[i], others) >= kYards - 0.01f);
    }
}

LEEROY_TEST(SpacingYieldsToEveryMoveStockMadeForAWhile)
{
    for (SpacingMove move : {SpacingMove::Normal, SpacingMove::Combat, SpacingMove::Forced})
    {
        CHECK(SpacingYieldsToStock(move, false, 0));
        CHECK(SpacingYieldsToStock(move, false, kSpacingStockYieldMs - 1));
        CHECK(!SpacingYieldsToStock(move, false, kSpacingStockYieldMs));
        CHECK(!SpacingYieldsToStock(move, true, 0)); // the responder's own move
    }
    // stock's Deathwhisper regroup (normal) and add evasion (combat) own the bot as its kite (forced) does
    CHECK(SpacingYieldsToStock(SpacingMove::Normal, false, 1500));
    CHECK(SpacingYieldsToStock(SpacingMove::Combat, false, 1500));
    CHECK(!SpacingYieldsToStock(SpacingMove::Idle, false, 0));
    CHECK(!SpacingYieldsToStock(SpacingMove::Wander, false, 0));
}

LEEROY_TEST(SpacingWaitsForAChasedOrCastingBot)
{
    SpacingFacts facts = Idle(kMechanicRanged);
    facts.chased = true; // an add has it as its victim: stock's evasion moves it
    CHECK(!SpacingApplies(facts));
    facts = Idle(kMechanicHealer);
    facts.casting = true; // preparing a cast or channelling (Penance, Divine Hymn, Blizzard): a step would end it
    CHECK(!SpacingApplies(facts));
    facts.casting = false;
    CHECK(SpacingApplies(facts)); // idle again: it may step
}

LEEROY_TEST(SpacingDropsItsStepWhenSomeoneElseMovedTheBot)
{
    HazardPoint const spot{3, 0, 0};
    HazardPoint const at{0, 0, 0};
    HazardPoint const before{-5, 4, 0}; // where its last move went before this step
    // Chosen on the trigger's question, asked again by the action in the same update: not sent yet, the same step.
    CHECK(SpacingKeepsWalking(spot, at, before, true, false, 0, true));
    // Sent: kept while its last move goes there.
    CHECK(SpacingKeepsWalking(spot, at, spot, true, true, 100, true));
    CHECK(SpacingKeepsWalking(spot, at, {3.3f, 0.2f, 0}, true, true, 100, true)); // as the navmesh landed it
    // stock walked it toward its regroup spot meanwhile: the step is dropped, never walked back over
    CHECK(!SpacingKeepsWalking(spot, at, {-20, 0, 0}, true, true, 100, true));
    CHECK(!SpacingKeepsWalking(spot, {2.8f, 0, 0}, spot, true, true, 100, true)); // there
    CHECK(!SpacingKeepsWalking(spot, at, spot, true, true, kSpacingWalkMs, true)); // too long
    CHECK(!SpacingKeepsWalking(spot, at, spot, true, true, 100, false));           // a hazard there now
    CHECK(!SpacingKeepsWalking(spot, at, spot, false, false, 100, true));          // nothing was found then
}

LEEROY_TEST(SpacingCountsOnlyFreshStepsOfOthers)
{
    CHECK(SpacingStepCounts(true, 0));
    CHECK(SpacingStepCounts(true, kSpacingWalkMs - 1));
    CHECK(!SpacingStepCounts(true, kSpacingWalkMs)); // a stale step is no body
    CHECK(!SpacingStepCounts(false, 0));
}

LEEROY_TEST(SpacingLeashesByRoleAndPhase)
{
    SpacingEncounter const encounter = *SpacingEncounterOn(631);
    HazardPoint const boss{-634.7f, 2211.4f, 50};
    SpacingLeashFacts ranged;
    ranged.role = kMechanicRanged;
    ranged.boss = boss;
    ranged.target = HazardPoint{-620, 2190, 50};
    auto leashes = SpacingLeashes(encounter, ranged);
    CHECK_EQ(leashes.size(), std::size_t(2)); // the boss and its own target
    CHECK(Near(leashes[0].yards, kSpacingRangedYards));
    // Phase two: stock's regroup ring joins them, 18 yards less half a yard.
    ranged.bossHealthPct = 94.0f;
    leashes = SpacingLeashes(encounter, ranged);
    CHECK_EQ(leashes.size(), std::size_t(3));
    CHECK(Near(leashes.back().yards, 17.5f));
    CHECK(Near(leashes.back().at.x, encounter.regroup.x) && Near(leashes.back().at.y, encounter.regroup.y));
    CHECK(SpacingRegroups(encounter, 95.0f)); // stock's !HealthAbovePct(95): the line counts
    CHECK(!SpacingRegroups(encounter, 95.5f));
    // Melee and tanks have none: they never space.
    SpacingLeashFacts melee;
    melee.role = kMechanicMelee;
    melee.bossHealthPct = 50.0f;
    CHECK(SpacingLeashes(encounter, melee).empty());
}

LEEROY_TEST(SpacingLeashesHealersToEveryTankTheOwnerIncluded)
{
    SpacingEncounter const encounter = *SpacingEncounterOn(631);
    SpacingLeashFacts healer;
    healer.role = kMechanicHealer;
    healer.boss = HazardPoint{0, 0, 0};
    // No tank at all: the boss.
    auto leashes = SpacingLeashes(encounter, healer);
    CHECK_EQ(leashes.size(), std::size_t(1));
    CHECK(Near(leashes[0].at.x, 0) && Near(leashes[0].yards, kSpacingHealerYards));
    // The owner tanking a side door's adds, with no tank bot: he is the leash, not the boss.
    healer.ownerTank = HazardPoint{-40, 10, 0};
    leashes = SpacingLeashes(encounter, healer);
    CHECK_EQ(leashes.size(), std::size_t(1));
    CHECK(Near(leashes[0].at.x, -40) && Near(leashes[0].yards, kSpacingHealerYards));
    // With a bot tank too: both.
    healer.tanks = {HazardPoint{10, 0, 0}};
    leashes = SpacingLeashes(encounter, healer);
    CHECK_EQ(leashes.size(), std::size_t(2));
    // A healer 37 yards from him, crowded from his side, never steps out of its range of him.
    HazardPoint const at{-40 + 37, 10, 0};
    auto const steps = SpacingSteps(at, {{at.x - 2, at.y, 0}}, kYards, leashes, {}, kReach, 0.0f);
    CHECK(!steps.empty());
    for (HazardPoint const& step : steps)
        CHECK(Distance(step, *healer.ownerTank) <= kSpacingHealerYards + 0.001f);
    // A ranged member does not leash to him.
    SpacingLeashFacts ranged = healer;
    ranged.role = kMechanicRanged;
    for (SpacingLeash const& leash : SpacingLeashes(encounter, ranged))
        CHECK(!Near(leash.at.x, -40));
}

LEEROY_TEST(SpacingKeepsHealersInsideStocksPhaseTwoRegroupToo)
{
    SpacingEncounter const encounter = *SpacingEncounterOn(631);
    SpacingLeashFacts healer;
    healer.role = kMechanicHealer;
    healer.boss = encounter.regroup;
    healer.tanks = {HazardPoint{encounter.regroup.x + 2, encounter.regroup.y, encounter.regroup.z}};
    healer.bossHealthPct = 94.0f;
    auto const leashes = SpacingLeashes(encounter, healer);
    CHECK_EQ(leashes.size(), std::size_t(2)); // its tank, then the ring
    CHECK(Near(leashes.back().yards, encounter.regroupYards));
    CHECK(Near(leashes.back().at.x, encounter.regroup.x) && Near(leashes.back().at.y, encounter.regroup.y));
    // a healer 17 yards out, crowded from inside, never leaves the ring though its tank leash would allow it
    HazardPoint const at{encounter.regroup.x + 17.0f, encounter.regroup.y, encounter.regroup.z};
    auto const steps = SpacingSteps(at, {{at.x - 2.0f, at.y, at.z}}, kYards, leashes, {}, kReach, 0.0f);
    CHECK(!steps.empty());
    for (HazardPoint const& step : steps)
        CHECK(Distance(step, encounter.regroup) <= encounter.regroupYards + 0.001f);
    // phase one: no ring
    healer.bossHealthPct = 96.0f;
    CHECK_EQ(SpacingLeashes(encounter, healer).size(), std::size_t(1));
}

LEEROY_TEST(SpacingCountsAStepCutShortByAMoveOfSomeoneElses)
{
    HazardPoint const spot{3, 0, 0};
    HazardPoint const at{1, 0, 0};
    HazardPoint const stock{-20, 0, 0}; // stock's regroup or add evasion took it there
    CHECK(SpacingStepCut(spot, at, stock, true, true, 500));
    CHECK(!SpacingStepCut(spot, at, spot, true, true, 500));                   // still its own move: not cut
    CHECK(!SpacingStepCut(spot, {2.8f, 0, 0}, stock, true, true, 500));        // it got there first
    CHECK(!SpacingStepCut(spot, at, stock, true, false, 500));                 // never sent: nothing walked
    CHECK(!SpacingStepCut(spot, at, stock, false, true, 500));                 // already dropped: counted once
    CHECK(!SpacingStepCut(spot, at, stock, true, true, kSpacingWalkMs));       // given up on anyway
}

LEEROY_TEST(SpacingChurnRateIsStepsPerBotPerMinute)
{
    CHECK(Near(SpacingStepsPerBotMinute(60, 6, 60000), 10.0f));
    CHECK(Near(SpacingStepsPerBotMinute(30, 6, 30000), 10.0f));
    CHECK(Near(SpacingStepsPerBotMinute(81, 16, 90000), 81.0f * 60.0f / (16.0f * 90.0f)));
    CHECK(Near(SpacingStepsPerBotMinute(10, 0, 60000), 0.0f)); // no spacing bot
    CHECK(Near(SpacingStepsPerBotMinute(10, 6, 0), 0.0f));     // no time
}

LEEROY_TEST(SpacingHoldsTheSpotItGotSpacedOn)
{
    static_assert(kSpacingHoldYards < kYards && kSpacingHoldSpotYards > kSpacingArriveYards);
    HazardPoint const spot{10, 0, 0};
    // No hold: the encounter's own distance.
    CHECK(Near(SpacingTriggerYards(kYards, std::nullopt, spot), kYards));
    // Standing on the spot it holds (a step's walk ends within kSpacingArriveYards of it): only real crowding.
    CHECK(Near(SpacingTriggerYards(kYards, spot, spot), kSpacingHoldYards));
    CHECK(Near(SpacingTriggerYards(kYards, spot, {10.4f, 0.4f, 0}), kSpacingHoldYards));
    // Moved off it (stock's regroup, a mechanic exit): the full distance again.
    CHECK(Near(SpacingTriggerYards(kYards, spot, {12, 0, 0}), kYards));
    // A sent step it got to inside its walk window holds that step's spot; one it never sent, has not reached, or
    // reached only after its window, does not.
    CHECK(SpacingStepReached(spot, {9.6f, 0, 0}, true, true, 500));
    CHECK(!SpacingStepReached(spot, {9.0f, 0, 0}, true, true, 500));
    CHECK(!SpacingStepReached(spot, spot, true, false, 500));
    CHECK(!SpacingStepReached(spot, spot, false, true, 500));
    CHECK(!SpacingStepReached(spot, spot, true, true, kSpacingWalkMs));
    // After an answer that took no step: the spot it still stands on stays held (not where it shuffled to on it);
    // moved off it, where it stands is held once nothing is inside the spacing, else nothing is.
    CHECK(SpacingHoldAfter(spot, {10.3f, 0, 0}, false).has_value());
    CHECK(Near(SpacingHoldAfter(spot, {10.3f, 0, 0}, true)->x, 10.0f));
    HazardPoint const elsewhere{20, 0, 0};
    CHECK(Near(SpacingHoldAfter(spot, elsewhere, true)->x, 20.0f));
    CHECK(!SpacingHoldAfter(spot, elsewhere, false).has_value());
    CHECK(Near(SpacingHoldAfter(std::nullopt, elsewhere, true)->x, 20.0f));
    CHECK(!SpacingHoldAfter(std::nullopt, elsewhere, false).has_value());
}

namespace
{
// The step before #606's ring-edge fix, for the replays: as far as clears the nearest by kSpacingSlackYards, 0.5 to 3
// yards, away from the crowd, straight, then turned 30, 60 and 90 degrees either way; every one that keeps the
// leashes, in that order.
std::vector<HazardPoint> OldSpacingSteps(HazardPoint at, std::vector<HazardPoint> const& others,
    std::vector<SpacingLeash> const& leashes)
{
    float const nearest = NearestTo(at, others);
    if (!(nearest < kYards))
        return {};
    float vx = 0;
    float vy = 0;
    for (HazardPoint const& other : others)
    {
        float const distance = Distance(at, other);
        if (distance >= kYards || distance < 0.01f)
            continue;
        vx += (at.x - other.x) / distance * (kYards - distance) / kYards;
        vy += (at.y - other.y) / distance * (kYards - distance) / kYards;
    }
    float const heading = std::hypot(vx, vy) > 1e-4f ? std::atan2(vy, vx) : 0.0f;
    float const length = std::clamp(kYards + kSpacingSlackYards - nearest, kSpacingMinStepYards, 3.0f);
    std::vector<HazardPoint> steps;
    for (float const turn : {0.0f, 30.0f, -30.0f, 60.0f, -60.0f, 90.0f, -90.0f})
    {
        float const angle = heading + turn * kPi / 180.0f;
        HazardPoint const step{at.x + std::cos(angle) * length, at.y + std::sin(angle) * length, at.z};
        if (SpacingKeepsLeashes(at, step, leashes))
            steps.push_back(step);
    }
    return steps;
}

// One spacing bot answering once a row, the way Guild/MechanicJob.cpp carries it: a hold it got (reaching its step,
// or standing clear), the trigger that hold gives, the step weighed from that hold, and a step walked to by the next
// row. `hold` false is the rule before the hold: every answer at the encounter's distance; `oldStep` the step before
// the ring-edge fix; `stepFromHold` false the step before #606's round 5, which did not weigh the hold.
struct ReplayBot
{
    HazardPoint at;
    std::optional<HazardPoint> held;
    bool hold = true;
    bool oldStep = false;
    bool stepFromHold = true;
    int steps = 0;

    void Answer(std::vector<HazardPoint> const& others, std::vector<SpacingLeash> const& leashes)
    {
        std::optional<HazardPoint> const mine = hold ? held : std::nullopt;
        if (!SpacingCrowded(at, others, SpacingTriggerYards(kYards, mine, at)))
        {
            held = SpacingHoldAfter(mine, at, !SpacingCrowded(at, others, kYards));
            return;
        }
        auto const options = oldStep ? OldSpacingSteps(at, others, leashes)
                                     : SpacingSteps(at, others, kYards, leashes, {}, kReach, 0.0f,
                                           stepFromHold ? mine : std::nullopt);
        if (options.empty())
            return;
        ++steps;
        held.reset();
        HazardPoint const spot = options.front();
        at = spot; // walked by the next row (6 yards take 0.86 s at run speed)
        if (SpacingStepReached(spot, at, true, true, 0))
            held = spot;
    }
};

// A neighbour standing `yards` from the bot, on the side the receipt had it (west of the bot, along the ring).
HazardPoint NeighbourAt(HazardPoint bot, float yards)
{
    return HazardPoint{bot.x - yards, bot.y, bot.z};
}
}

LEEROY_TEST(SpacingHoldEndsThePhaseTwoJostleAtTheLine)
{
    // The dojo's 1216d treatment, phase two (+177 to +181 s), simplified: a healer had just stepped out of the tank
    // pile after stock's regroup walk and stood 10 yards out on the ring; its neighbours then shifted about the
    // 9.5-yard line, nearest at 9.3, 9.0, 9.6, 9.4 and 9.2 yards in rows a second apart, and it stepped 0.4-0.8 yards
    // in every one of them. Then a member came inside 8 yards: real crowding.
    SpacingEncounter const encounter = *SpacingEncounterOn(631);
    HazardPoint const ring = encounter.regroup; // tanks and the boss on it
    std::vector<float> const line{9.3f, 9.0f, 9.6f, 9.4f, 9.2f};
    for (bool const fixed : {false, true})
    {
        ReplayBot bot;
        bot.hold = fixed;
        bot.at = HazardPoint{ring.x, ring.y + 10.0f, ring.z};
        // Its last escape step from the pile, reached: what it stands on is that step's spot.
        bot.held = bot.at;
        std::vector<SpacingLeash> const leashes{{ring, encounter.regroupYards}};
        HazardPoint const tanks = ring;
        for (float const yards : line)
            bot.Answer({NeighbourAt(bot.at, yards), tanks}, leashes);
        if (!fixed)
            CHECK_EQ(bot.steps, 4); // before: a step for every row inside 9.5
        else
            CHECK_EQ(bot.steps, 0); // after: it holds its spot against the line
        // A member inside 8 yards: both rules step, out past the spacing.
        int const before = bot.steps;
        bot.Answer({NeighbourAt(bot.at, 7.5f), tanks}, leashes);
        CHECK_EQ(bot.steps, before + 1);
    }
}

LEEROY_TEST(SpacingHoldStillWalksABotOutOfTheTankPile)
{
    // Stock's regroup walks a ranged bot onto the tank spot (the receipt: 17 walks in phase two, nearest member at
    // the destination 0.0 yards). It holds nothing there and steps out, a step a row (a full reach first, then what
    // clears), until no member is inside kSpacingHoldYards; it never leaves the regroup ring.
    SpacingEncounter const encounter = *SpacingEncounterOn(631);
    HazardPoint const ring = encounter.regroup;
    std::vector<SpacingLeash> const leashes{{ring, encounter.regroupYards}};
    ReplayBot bot;
    bot.at = HazardPoint{ring.x + 0.5f, ring.y, ring.z};
    std::vector<HazardPoint> const pile{ring, ring}; // both tanks
    for (int row = 0; row < 10; ++row)
        bot.Answer(pile, leashes);
    CHECK(bot.steps >= 2);
    CHECK(bot.steps <= 3);
    CHECK(NearestTo(bot.at, pile) >= kSpacingHoldYards);
    CHECK(Distance(bot.at, ring) <= encounter.regroupYards + 0.001f);
    CHECK(bot.held.has_value()); // and holds where it got
}

namespace
{
HazardPoint OnRing(HazardPoint ring, float radius, float radians)
{
    return HazardPoint{ring.x + radius * std::cos(radians), ring.y + radius * std::sin(radians), ring.z};
}
}

LEEROY_TEST(SpacingStepAtTheRingEdgeTakesASpotThatClears)
{
    // The 1216d receipt: 14 of 32 phase-two steps ended on the regroup ring's edge, where the leash turned the old
    // step sideways (0.15 yards of clearance gained per yard walked, median) and half of them left a member inside the
    // spacing. Simplified: a ranged bot 17 yards out (the boss tanked on stock's spot), a member 8.1 yards in from it.
    SpacingEncounter const encounter = *SpacingEncounterOn(631);
    HazardPoint const ring = encounter.regroup;
    std::vector<SpacingLeash> const leashes{{ring, encounter.regroupYards}, {ring, kSpacingRangedYards}};
    HazardPoint const at{ring.x + 17.0f, ring.y, ring.z};
    std::vector<HazardPoint> const others{{ring.x + 9.5f, ring.y - 3.0f, ring.z}, ring, ring};
    // Before: straight out is past the ring, so the step turns 60 degrees and stops 9.2 yards from the member.
    auto const old = OldSpacingSteps(at, others, leashes);
    CHECK(!old.empty());
    CHECK(NearestTo(old.front(), others) < kYards);
    // After: a spot along the ring that clears every member to the step's target, inside the ring, within reach.
    auto const steps = SpacingSteps(at, others, kYards, leashes, {}, kReach, 0.0f);
    CHECK(!steps.empty());
    CHECK(NearestTo(steps.front(), others) >= kYards + kSpacingSlackYards - 0.01f);
    CHECK(Distance(steps.front(), ring) <= encounter.regroupYards + 0.001f);
    CHECK(Distance(at, steps.front()) <= kSpacingStepYards + 0.001f);
    // Replayed with the hold: the old step holds the bot 9.2 yards from the member, inside the spacing, for good; the
    // new one takes one step and stands clear.
    for (bool const oldStep : {true, false})
    {
        ReplayBot bot;
        bot.at = at;
        bot.oldStep = oldStep;
        for (int row = 0; row < 8; ++row)
            bot.Answer(others, leashes);
        CHECK_EQ(bot.steps, 1);
        if (oldStep)
            CHECK(NearestTo(bot.at, others) < kYards);
        else
            CHECK(NearestTo(bot.at, others) >= kYards + kSpacingSlackYards - 0.01f);
    }
}

LEEROY_TEST(SpacingStepWithNoSpotThatClearsTakesTheBestAndStops)
{
    // Pinched on the ring's edge between two members 5 yards either side along it: nothing within reach clears both.
    // Before, the bot stepped every row, back and forth between them; now it takes the spot that clears most (gaining
    // at least kSpacingStepGainYards), holds it, and stops once no member is inside kSpacingHoldYards.
    SpacingEncounter const encounter = *SpacingEncounterOn(631);
    HazardPoint const ring = encounter.regroup;
    std::vector<SpacingLeash> const leashes{{ring, encounter.regroupYards}, {ring, kSpacingRangedYards}};
    HazardPoint const at = OnRing(ring, 17.0f, 0.0f);
    float const side = 2.0f * std::asin(2.5f / 17.0f); // a 5-yard chord
    std::vector<HazardPoint> const others{OnRing(ring, 17.0f, side), OnRing(ring, 17.0f, -side), ring, ring};
    auto const steps = SpacingSteps(at, others, kYards, leashes, {}, kReach, 0.0f);
    CHECK(!steps.empty());
    CHECK(NearestTo(steps.front(), others) < kYards + kSpacingSlackYards);                    // none clears
    CHECK(NearestTo(steps.front(), others) >= NearestTo(at, others) + kSpacingStepGainYards); // it gains
    ReplayBot before;
    before.at = at;
    before.hold = false;
    before.oldStep = true;
    ReplayBot after;
    after.at = at;
    std::vector<int> afterSteps;
    for (int row = 0; row < 10; ++row)
    {
        before.Answer(others, leashes);
        after.Answer(others, leashes);
        afterSteps.push_back(after.steps);
    }
    CHECK_EQ(before.steps, 10); // a step every row
    CHECK(after.steps <= 2);
    CHECK_EQ(afterSteps.back(), afterSteps[1]); // none after the first two rows
    CHECK(NearestTo(after.at, others) >= kSpacingHoldYards);
    CHECK(after.held.has_value());
    // From where it holds, nothing gains on where it stands, or nothing is inside the hold: no further step.
    CHECK(!SpacingCrowded(after.at, others, SpacingTriggerYards(kYards, after.held, after.at))
        || SpacingSteps(after.at, others, kYards, leashes, {}, kReach, 0.0f).empty());
}

LEEROY_TEST(SpacingStepWithNoSpotThatClearsTakesOneClearOfTheHold)
{
    // Nothing within reach clears both members (the bot stands 2.1 yards from them). The straight-away spot clears 7.9
    // yards and one a turn over 8.1: both within half a yard of the best, but only one clear of real crowding, so the
    // bot does not hold a spot with a member inside kSpacingHoldYards when one without is on offer.
    HazardPoint const at{0, 0, 0};
    std::vector<HazardPoint> const others{{-0.4f, 3.7f, 0}, {-2.1f, 0.3f, 0}};
    auto const steps = SpacingSteps(at, others, kYards, {}, {}, kReach, 0.0f);
    CHECK(!steps.empty());
    float const chosen = NearestTo(steps.front(), others);
    CHECK(chosen < kYards + kSpacingSlackYards); // none clears
    CHECK(chosen >= kSpacingHoldYards);
    bool straighterInside = false; // a spot inside kSpacingHoldYards, within the band, was on offer
    for (HazardPoint const& step : steps)
    {
        float const clear = NearestTo(step, others);
        straighterInside = straighterInside || (clear < kSpacingHoldYards && clear >= chosen - kSpacingStepGainYards);
    }
    CHECK(straighterInside);
}

LEEROY_TEST(SpacingStepBandTakesTheStraighterOfNearlyEqualSpotsAndNeedsAGain)
{
    // The band: a near member east, a far one north; nothing within reach clears the near one. The straight-away spot
    // clears 8.95 yards and one two turns over 8.97: within kSpacingStepGainYards of the best, the straighter first.
    HazardPoint const at{0, 0, 0};
    std::vector<HazardPoint> const crowd{{3, 0, 0}, {0, 8, 0}};
    auto const steps = SpacingSteps(at, crowd, kYards, {}, {}, kReach, 0.0f);
    CHECK(!steps.empty());
    float most = 0;
    for (HazardPoint const& step : steps)
        most = std::max(most, NearestTo(step, crowd));
    CHECK(NearestTo(steps.front(), crowd) < most);
    CHECK(NearestTo(steps.front(), crowd) >= most - kSpacingStepGainYards);
    // The gain: a ranged bot at its 28-yard range from the boss, a member straight in from it. At 6.5 yards the best
    // spot gains 0.46 yards: no step, it stays. At 6 yards it gains 0.67: it steps.
    HazardPoint const boss{0, 0, 0};
    std::vector<SpacingLeash> const range{{boss, kSpacingRangedYards}};
    HazardPoint const edge{kSpacingRangedYards, 0, 0};
    CHECK(SpacingSteps(edge, {{21.5f, 0, 0}}, kYards, range, {}, kReach, 0.0f).empty());
    auto const gains = SpacingSteps(edge, {{22.0f, 0, 0}}, kYards, range, {}, kReach, 0.0f);
    CHECK(!gains.empty());
    CHECK(NearestTo(gains.front(), {{22.0f, 0, 0}}) >= 6.0f + kSpacingStepGainYards);
}

LEEROY_TEST(SpacingStepIsWalkedToForLongerWhenTheBotIsSlowed)
{
    // At run speed (7 yards a second) the longest step takes 0.86 s: the 2-second window.
    CHECK_EQ(SpacingWalkWindowMs(kSpacingStepYards, 7.0f), kSpacingWalkMs);
    // Slowed to 2 yards a second, a 6-yard step takes 3 s: walked to for half again that.
    std::uint64_t const slow = SpacingWalkWindowMs(6.0f, 2.0f);
    CHECK_EQ(slow, std::uint64_t(4500));
    CHECK_EQ(SpacingWalkWindowMs(3.0f, 0.0f), kSpacingWalkMs); // no speed read: the default
    // Never past twice stock's yield, however slow: a 99% slow (7 yards a second to 0.07), or a speed barely above
    // zero, whose walk would not fit an integer.
    std::uint64_t const cap = 2 * std::uint64_t(kSpacingStockYieldMs);
    CHECK_EQ(SpacingWalkWindowMs(kSpacingStepYards, 0.07f), cap);
    CHECK_EQ(SpacingWalkWindowMs(kSpacingStepYards, 1e-30f), cap);
    CHECK_EQ(SpacingWalkWindowMs(kSpacingStepYards, std::numeric_limits<float>::denorm_min()), cap);
    CHECK(slow < cap); // a 2-yard-a-second walk stays under it
    HazardPoint const spot{6, 0, 0};
    HazardPoint const midway{3, 0, 0};
    // Still on its way at 3 s: kept inside its own window, given up under the default one.
    CHECK(SpacingKeepsWalking(spot, midway, spot, true, true, 3000, true, slow));
    CHECK(!SpacingKeepsWalking(spot, midway, spot, true, true, 3000, true));
    CHECK(SpacingStepCounts(true, 3000, slow)); // the others still count its step as a body
    CHECK(!SpacingStepCounts(true, 3000));
    CHECK(SpacingStepCut(spot, midway, {-20, 0, 0}, true, true, 3000, slow));
    // Arriving inside its window gets the hold; arriving after it does not.
    CHECK(SpacingStepReached(spot, {5.7f, 0, 0}, true, true, 4000, slow));
    CHECK(!SpacingStepReached(spot, {5.7f, 0, 0}, true, true, slow, slow));
    CHECK(!SpacingStepReached(spot, {5.7f, 0, 0}, true, true, 4000));
}

LEEROY_TEST(SpacingNavmeshClippedLandingHoldsOnlyIfItStillClears)
{
    std::vector<HazardPoint> const others{{0, 0, 0}};
    // The navmesh left it where it was weighed (a nudge within kSpacingSameSpotYards): it holds, clearing or not.
    CHECK(SpacingLandingHolds({10.5f, 0, 0}, {10.5f, 0, 0}, others, kYards));
    CHECK(SpacingLandingHolds({7.5f, 0, 0}, {7.8f, 0, 0}, others, kYards)); // a best spot that clears no one
    // Clipped short but still clearing every member: it holds.
    CHECK(SpacingLandingHolds({12, 0, 0}, {10.2f, 0, 0}, others, kYards));
    // Clipped short of clearing: it walks there but holds nothing, so it spaces at the full distance on arrival.
    CHECK(!SpacingLandingHolds({10.5f, 0, 0}, {8.5f, 0, 0}, others, kYards));
    CHECK(!SpacingLandingHolds({7.5f, 0, 0}, {6.0f, 0, 0}, others, kYards));
}

LEEROY_TEST(SpacingHoldBelongsToTheRunItWasTakenIn)
{
    SpacingHoldStamp const run{631, 1, 5000};
    SpacingHeld const stored{{10, 0, 0}, run};
    CHECK(SpacingHoldIn(stored, run).has_value());
    CHECK(Near(SpacingHoldIn(stored, run)->x, 10.0f));
    // The next pull in the same instance: a stale stamp is no hold, so a write that crossed the run's end is moot.
    CHECK(!SpacingHoldIn(stored, SpacingHoldStamp{631, 1, 9000}).has_value());
    CHECK(!SpacingHoldIn(stored, SpacingHoldStamp{631, 2, 5000}).has_value()); // another instance
    CHECK(!SpacingHoldIn(stored, SpacingHoldStamp{631, 1, 0}).has_value());    // no run engaged
    // A run's end erases every hold taken in it, wherever its bot stands now.
    CHECK(SpacingHoldEndsWith(run, 631, 1));
    CHECK(!SpacingHoldEndsWith(run, 631, 2));
    CHECK(!SpacingHoldEndsWith(run, 649, 1));
}

LEEROY_TEST(SpacingStepFromAHeldSpotGetsPastTheHoldOrGainsARung)
{
    // From the spot a bot holds, a step that clears no one must get past kSpacingHoldYards or gain
    // kSpacingHoldGainYards on its nearest. Off its spot, or where a spot clears, nothing changes.
    // A ranged bot at its 28-yard range from the boss, a member straight in from it (as in the gain test above).
    HazardPoint const boss{0, 0, 0};
    std::vector<SpacingLeash> const range{{boss, kSpacingRangedYards}};
    HazardPoint const edge{kSpacingRangedYards, 0, 0};
    // 6 yards in: the best spot gains 0.67 and is still inside 8. Not holding: the step, as before. Holding: none.
    std::vector<HazardPoint> const six{{22.0f, 0, 0}};
    auto const unheld = SpacingSteps(edge, six, kYards, range, {}, kReach, 0.0f);
    CHECK(!unheld.empty());
    CHECK(NearestTo(unheld.front(), six) < kSpacingHoldYards);
    CHECK(SpacingSteps(edge, six, kYards, range, {}, kReach, 0.0f, edge).empty());
    // Holding a spot it no longer stands on (1.5 yards off, past kSpacingHoldSpotYards): the step, as before.
    auto const off = SpacingSteps(edge, six, kYards, range, {}, kReach, 0.0f, HazardPoint{edge.x, 1.5f, 0});
    CHECK_EQ(off.size(), unheld.size());
    // 3 yards in, real crowding: the best spot gains 2.6. Holding, it still steps; every spot offered gains a rung
    // (two of the six it would have weighed before).
    std::vector<HazardPoint> const three{{25.0f, 0, 0}};
    auto const deep = SpacingSteps(edge, three, kYards, range, {}, kReach, 0.0f, edge);
    CHECK(!deep.empty());
    for (HazardPoint const& step : deep)
        CHECK(NearestTo(step, three) >= 3.0f + kSpacingHoldGainYards);
    CHECK(deep.size() < SpacingSteps(edge, three, kYards, range, {}, kReach, 0.0f).size());
    // The pinched bot of the test above, holding its first step's spot (7.2 yards clear): the spots past the hold.
    SpacingEncounter const encounter = *SpacingEncounterOn(631);
    HazardPoint const ring = encounter.regroup;
    std::vector<SpacingLeash> const leashes{{ring, encounter.regroupYards}, {ring, kSpacingRangedYards}};
    float const side = 2.0f * std::asin(2.5f / 17.0f);
    std::vector<HazardPoint> const pinch{OnRing(ring, 17.0f, side), OnRing(ring, 17.0f, -side), ring, ring};
    auto const first = SpacingSteps(OnRing(ring, 17.0f, 0.0f), pinch, kYards, leashes, {}, kReach, 0.0f);
    CHECK(!first.empty());
    CHECK(NearestTo(first.front(), pinch) < kSpacingHoldYards);
    auto const past = SpacingSteps(first.front(), pinch, kYards, leashes, {}, kReach, 0.0f, first.front());
    CHECK(!past.empty());
    for (HazardPoint const& step : past)
        CHECK(NearestTo(step, pinch) >= kSpacingHoldYards);
    // A spot that clears is never held back: one member 7 yards off, nothing else.
    HazardPoint const alone{0, 0, 0};
    std::vector<HazardPoint> const one{{7.0f, 0, 0}};
    auto const clearing = SpacingSteps(alone, one, kYards, {}, {}, kReach, 0.0f);
    auto const clearingHeld = SpacingSteps(alone, one, kYards, {}, {}, kReach, 0.0f, alone);
    CHECK(!clearing.empty());
    CHECK_EQ(clearingHeld.size(), clearing.size());
    CHECK(!clearingHeld.empty() && Near(clearingHeld.front().x, clearing.front().x)
        && Near(clearingHeld.front().y, clearing.front().y));
    CHECK(NearestTo(clearingHeld.front(), one) >= kYards + kSpacingSlackYards - 0.01f);
}

LEEROY_TEST(SpacingHoldStopsRun7sStairsOnTheRingEdge)
{
    // Run 7 of the 1216f A/B (phase two at 10.1 steps a bot a minute, over the keep line): healers and ranged pinched
    // against each other on the regroup ring's edge, each answer a half-yard-to-a-yard gain that left a member inside
    // 8 yards, so the next answer stepped again (26 of its 59 sampled steps landed inside 8; 11-13 in the other runs).
    // Simplified to its row 159 s after the pull, in yards from stock's tank spot: healers 4 (-11.5, -13.1) and 5
    // (-8.7, -11.3), 3.3 yards apart, and ranged 9 (-4.5, -18.6); tank 2 off the spot at (-1.9, -10.6), tank 3 at
    // (10.8, 0), the melee on her at (-10.4, -3.2) and (-10.6, -2.4). Each bot holds where it stands and answers
    // once a row, its step walked by the next. In the receipt bot 5 then stepped three times in 1.2 s, to 6.0, 6.2
    // and 6.4 yards from its nearest.
    SpacingEncounter const encounter = *SpacingEncounterOn(631);
    HazardPoint const ring = encounter.regroup;
    std::vector<SpacingLeash> const leashes{{ring, encounter.regroupYards}};
    auto const from = [&](float x, float y) { return HazardPoint{ring.x + x, ring.y + y, ring.z}; };
    std::vector<HazardPoint> const fixed{from(-1.9f, -10.6f), from(10.8f, 0), from(-10.4f, -3.2f), from(-10.6f, -2.4f)};
    auto const othersOf = [&](std::vector<ReplayBot> const& bots, std::size_t self)
    {
        std::vector<HazardPoint> others = fixed;
        for (std::size_t i = 0; i < bots.size(); ++i)
            if (i != self)
                others.push_back(bots[i].at);
        return others;
    };
    for (bool const fix : {false, true})
    {
        std::vector<ReplayBot> bots(3);
        bots[0].at = from(-11.5f, -13.1f);
        bots[1].at = from(-8.7f, -11.3f);
        bots[2].at = from(-4.5f, -18.6f);
        for (ReplayBot& bot : bots)
        {
            bot.held = bot.at;
            bot.stepFromHold = fix;
        }
        std::vector<int> perRow;
        for (int row = 0; row < 8; ++row)
        {
            int moved = 0;
            for (std::size_t i = 0; i < bots.size(); ++i)
            {
                int const before = bots[i].steps;
                bots[i].Answer(othersOf(bots, i), leashes);
                moved += bots[i].steps - before;
            }
            perRow.push_back(moved);
        }
        if (!fix)
        {
            // Before: five steps in two rows. Bot 4 out of bot 5 to 6.0 yards, then 0.65 more; bot 5 to 7.3, then
            // 7.7; bot 9 to 9.0. Four land inside kSpacingHoldYards, and the bot holding there steps again.
            CHECK_EQ(bots[0].steps, 2);
            CHECK_EQ(bots[1].steps, 2);
            CHECK_EQ(bots[2].steps, 1);
            CHECK_EQ(perRow[1], 2); // the repeats
            continue;
        }
        // After: bot 4's step out of real crowding (3.3 yards; it gains 2.7) is still taken. From there, and for bot 5
        // (6.6 yards), nothing within reach gets past 8 or gains kSpacingHoldGainYards, so they hold; bot 9 stands
        // 8.4 yards clear.
        CHECK_EQ(bots[0].steps, 1);
        CHECK_EQ(bots[1].steps, 0);
        CHECK_EQ(bots[2].steps, 0);
        CHECK_EQ(perRow[0], 1);
        for (std::size_t row = 1; row < perRow.size(); ++row)
            CHECK_EQ(perRow[row], 0);
        // A member then comes 6 yards from bot 9, with room beyond it: real crowding still moves it, past the hold.
        std::vector<HazardPoint> others = othersOf(bots, 2);
        others.push_back(HazardPoint{bots[2].at.x - 5.2f, bots[2].at.y + 3.0f, bots[2].at.z});
        bots[2].Answer(others, leashes);
        CHECK_EQ(bots[2].steps, 1);
        CHECK(NearestTo(bots[2].at, others) >= kSpacingHoldYards);
    }
}

LEEROY_TEST(SpacingNeverPushesPastStocksPhaseTwoRegroup)
{
    SpacingEncounter const encounter = *SpacingEncounterOn(631);
    SpacingLeashFacts ranged;
    ranged.role = kMechanicRanged;
    ranged.boss = encounter.regroup; // tanked at stock's spot
    ranged.bossHealthPct = 60.0f;
    auto const leashes = SpacingLeashes(encounter, ranged);
    // 17 yards out from the tank spot, crowded from inside: no step leaves the 17.5-yard ring.
    HazardPoint const at{encounter.regroup.x + 17.0f, encounter.regroup.y, encounter.regroup.z};
    auto const steps = SpacingSteps(at, {{at.x - 2.0f, at.y, at.z}}, kYards, leashes, {}, kReach, 0.0f);
    CHECK(!steps.empty());
    for (HazardPoint const& step : steps)
        CHECK(Distance(step, encounter.regroup) <= 17.5f + 0.001f);
    // Already beyond it: never farther.
    HazardPoint const out{encounter.regroup.x + 20.0f, encounter.regroup.y, encounter.regroup.z};
    for (HazardPoint const& step : SpacingSteps(out, {{out.x - 2.0f, out.y, out.z}}, kYards, leashes, {}, kReach, 0.0f))
        CHECK(Distance(step, encounter.regroup) <= 20.0f + 0.001f);
}

namespace
{
StopCastFacts MidCastInside()
{
    StopCastFacts facts;
    facts.on = true;
    facts.kind = MechanicKind::AvoidGround;
    facts.inside = true;
    facts.casting = true;
    facts.live = true;
    facts.canMove = true;
    facts.exitFound = true;
    facts.remainingMs = 1500;
    facts.walkMs = 400;
    return facts;
}
}

LEEROY_TEST(StopCastsInterruptsDeathAndDecayAtOnce)
{
    // An instant: live from its start, so the landing pass stops the cast.
    CHECK(MechanicAreaLive(1000, 1000, 0));
    StopCastFacts facts = MidCastInside();
    facts.live = MechanicAreaLive(1000, 1000, 0);
    CHECK(MechanicStopsCast(facts));
}

LEEROY_TEST(StopCastsLeavesAPreLandingCastAlone)
{
    // Meteor Strike-style: a 3 s boss cast; the area exists only once it completes.
    StopCastFacts facts = MidCastInside();
    for (std::uint64_t now : {0ull, 1000ull, 2999ull})
    {
        facts.live = MechanicAreaLive(now, 0, 3000);
        CHECK(!MechanicStopsCast(facts));
    }
    facts.live = MechanicAreaLive(3000, 0, 3000);
    CHECK(MechanicStopsCast(facts));
}

LEEROY_TEST(StopCastsNeverInterruptsABotThatCannotLeave)
{
    StopCastFacts facts = MidCastInside();
    facts.canMove = false; // rooted, charmed or cycloned
    for (int pass = 0; pass < 40; ++pass) // every 250 ms pass of a 10 s area
        CHECK(!MechanicStopsCast(facts));
    facts = MidCastInside();
    facts.exitFound = false; // the mechanic move found no reachable spot
    CHECK(!MechanicStopsCast(facts));
}

LEEROY_TEST(StopCastsLetsACastFinishThatEndsBeforeTheWalkWould)
{
    StopCastFacts facts = MidCastInside();
    facts.remainingMs = 300;
    facts.walkMs = 400; // it would not be out sooner
    CHECK(!MechanicStopsCast(facts));
    facts.remainingMs = 400;
    CHECK(!MechanicStopsCast(facts));
    facts.remainingMs = 401;
    CHECK(MechanicStopsCast(facts));
}

namespace
{
// Algalon's uld.algalon.leave_hole: avoid_ground round the nearest black hole, 6 yards.
MechanicRule BlackHole()
{
    MechanicRule rule;
    rule.id = "uld.algalon.leave_hole";
    rule.kind = MechanicKind::AvoidGround;
    rule.area = MechanicArea::Nearest;
    rule.roles = kMechanicHealer | kMechanicMelee | kMechanicRanged;
    rule.spells = {64445};
    rule.radius = 6.0f;
    rule.duration = 3.0f;
    rule.entries = {32953, 34099};
    return rule;
}

// What MechanicJob's StopCastsInside decides for one body, with its own area resolved as the mechanic move does.
bool StopsFor(MechanicRule const& rule, MechanicCast const& cast, std::vector<MechanicAnchor> const& anchors,
    HazardPoint body, std::uint32_t remainingMs, std::uint32_t walkMs)
{
    auto const shape = MechanicLeaveAreaFor(rule, cast, cast.caster, anchors, body);
    StopCastFacts facts = MidCastInside();
    facts.inside = shape && InMechanicShape(body, *shape, kReach);
    facts.remainingMs = remainingMs;
    facts.walkMs = walkMs;
    return MechanicStopsCast(facts);
}
}

LEEROY_TEST(StopCastsJudgesANearestAreaByTheBodysOwnAnchor)
{
    MechanicRule const rule = BlackHole();
    MechanicCast cast; // 64445 names no place: the anchor is per body
    cast.caster = {-50, 0, 0};
    std::vector<MechanicAnchor> const holes{{32953, {0, 0, 0}}, {34099, {30, 0, 0}}};
    // Without the anchor (the raw cast) there is no area at all: the bug this pins.
    CHECK(!MechanicLeaveArea(rule, cast, cast.caster).has_value());
    // A healer 2 yards inside the first hole, 1.5 s left of a heal, a 0.8 s walk out: stopped.
    HazardPoint const inFirst{2, 0, 0};
    auto const first = MechanicLeaveAreaFor(rule, cast, cast.caster, holes, inFirst);
    CHECK(first.has_value());
    CHECK(Near(first->origin.x, 0.0f));
    CHECK(StopsFor(rule, cast, holes, inFirst, 1500, 800));
    // The same healer with a cast that ends before it could be out: finished.
    CHECK(!StopsFor(rule, cast, holes, inFirst, 600, 800));
    // A body near the second hole is judged by that hole, not the first: 9 yards from it, outside, untouched.
    HazardPoint const nearSecond{21, 0, 0};
    auto const second = MechanicLeaveAreaFor(rule, cast, cast.caster, holes, nearSecond);
    CHECK(second.has_value());
    CHECK(Near(second->origin.x, 30.0f));
    CHECK(!StopsFor(rule, cast, holes, nearSecond, 1500, 800));
    // One inside the second hole is stopped by its own hole.
    CHECK(StopsFor(rule, cast, holes, HazardPoint{27, 0, 0}, 1500, 800));
    // No hole within reach of the body: no area, nothing stopped (the move does nothing either).
    CHECK(!MechanicLeaveAreaFor(rule, cast, cast.caster, holes, HazardPoint{0, 80, 0}).has_value());
    CHECK(!StopsFor(rule, cast, holes, HazardPoint{0, 80, 0}, 1500, 800));
    // A hole of an entry the rule does not name is no anchor.
    CHECK(!MechanicLeaveAreaFor(rule, cast, cast.caster, {{12345, {2, 0, 0}}}, inFirst).has_value());
}

LEEROY_TEST(StopCastsResolvesEveryOtherAreaAsTheCastGivesIt)
{
    // dest, ring, line and caster areas need nothing per body: the same shape whoever asks.
    MechanicCast cast;
    cast.caster = {0, 0, 0};
    cast.dest = HazardPoint{10, 0, 0};
    std::vector<MechanicAnchor> const holes{{32953, {50, 0, 0}}};
    for (MechanicArea area : {MechanicArea::Dest, MechanicArea::Ring, MechanicArea::Line, MechanicArea::Caster})
    {
        MechanicRule rule = BlackHole();
        rule.area = area;
        rule.entries.clear();
        rule.range = 10.0f;
        auto const direct = MechanicLeaveArea(rule, cast, cast.caster);
        auto const forA = MechanicLeaveAreaFor(rule, cast, cast.caster, holes, {11, 0, 0});
        auto const forB = MechanicLeaveAreaFor(rule, cast, cast.caster, holes, {-30, 5, 0});
        CHECK(direct.has_value() && forA.has_value() && forB.has_value());
        CHECK(Near(forA->origin.x, direct->origin.x) && Near(forB->origin.x, direct->origin.x));
        CHECK(Near(forA->radius, direct->radius) && Near(forA->length, direct->length));
    }
}

LEEROY_TEST(StopCastsOnlyForABotMidCastInsideAnAreaItMustLeave)
{
    CHECK(MechanicStopsCast(MidCastInside()));
    StopCastFacts facts = MidCastInside();
    facts.on = false; // switch off: the cast is finished first
    CHECK(!MechanicStopsCast(facts));
    facts = MidCastInside();
    facts.inside = false; // outside: keep casting
    CHECK(!MechanicStopsCast(facts));
    facts = MidCastInside();
    facts.casting = false; // nothing to stop
    CHECK(!MechanicStopsCast(facts));
    for (MechanicKind kind : {MechanicKind::Spread, MechanicKind::Stack, MechanicKind::MoveOutCone})
    {
        facts = MidCastInside();
        facts.kind = kind;
        CHECK(!MechanicStopsCast(facts));
    }
}
