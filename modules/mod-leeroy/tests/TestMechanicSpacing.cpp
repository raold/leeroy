// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "LeeroyMechanicSpacing.h"
#include "TestHarness.h"

#include <algorithm>
#include <cmath>
#include <iterator>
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
    CHECK(!SpacingEncounterOn(616).has_value());
    CHECK(!SpacingEncounterOn(0).has_value());
}

LEEROY_TEST(SpacingListsFaerlinaAtRainOfFiresReach)
{
    auto const encounter = SpacingEncounterOn(533);
    CHECK(encounter.has_value());
    CHECK_EQ(encounter->boss, 15953u);
    // Rain of Fire: a 10-yard circle round a random player, and the core counts the target's 1.5-yard reach.
    CHECK(Near(encounter->yards, 10.0f + 1.5f));
    // No phase: stock never regroups her raid, so no ring at any health.
    CHECK(Near(encounter->regroupYards, 0.0f));
    for (float pct : {100.0f, 50.0f, 1.0f, 0.0f})
        CHECK(!SpacingRegroups(*encounter, pct));
}

LEEROY_TEST(SpacingListsJaraxxusAtFelLightningsJump)
{
    auto const encounter = SpacingEncounterOn(649);
    CHECK(encounter.has_value());
    CHECK_EQ(encounter->boss, 34780u);
    // Fel Lightning jumps 10 yards, counted between both bodies' 1.5-yard reach.
    CHECK(Near(encounter->yards, 10.0f + 2 * 1.5f));
    CHECK(Near(encounter->regroupYards, 0.0f));
    for (float pct : {100.0f, 50.0f, 1.0f, 0.0f})
        CHECK(!SpacingRegroups(*encounter, pct));
    // Two casters 12.9 yards apart: one jump reaches the other, so they space; 13.1 apart they do not.
    HazardPoint const at{0, 0, 0};
    CHECK(SpacingCrowded(at, {{12.9f, 0, 0}}, encounter->yards));
    CHECK(!SpacingCrowded(at, {{13.1f, 0, 0}}, encounter->yards));
}

LEEROY_TEST(SpacingListsOneFightPerMapAndDeathwhisperAsBefore)
{
    // SpacingEncounterOn answers the first entry on a map, so no map may list two.
    std::size_t const count = std::size(kSpacingEncounters);
    for (std::size_t i = 0; i < count; ++i)
    {
        for (std::size_t j = i + 1; j < count; ++j)
            CHECK(kSpacingEncounters[i].map != kSpacingEncounters[j].map);
        auto const found = SpacingEncounterOn(kSpacingEncounters[i].map);
        CHECK(found.has_value());
        CHECK_EQ(found->boss, kSpacingEncounters[i].boss);
    }
    // Deathwhisper's entry is untouched by the new ones.
    SpacingEncounter const dw = *SpacingEncounterOn(631);
    CHECK(dw.yards == 9.5f && dw.regroupYards == 17.5f && dw.regroupAtPct == 95.0f);
    CHECK(dw.regroup.x == -593.7436f && dw.regroup.y == 2211.298f && dw.regroup.z == 49.476673f);
}

LEEROY_TEST(SpacingFaerlinaAndJaraxxusSpaceIdleHealersAndRangedAndYieldToStock)
{
    for (std::uint32_t map : {533u, 649u})
    {
        SpacingEncounter const encounter = *SpacingEncounterOn(map);
        // Who: healers and ranged; melee and tanks stay on the boss and have no ranges to keep.
        CHECK(SpacingApplies(Idle(kMechanicHealer)) && SpacingApplies(Idle(kMechanicRanged)));
        CHECK(!SpacingApplies(Idle(kMechanicMelee)) && !SpacingApplies(Idle(kMechanicTank)));
        for (std::uint8_t role : {kMechanicMelee, kMechanicTank})
        {
            SpacingLeashFacts facts;
            facts.role = role;
            CHECK(SpacingLeashes(encounter, facts).empty());
        }
        // Waits as at Deathwhisper: a mechanic in force (Rain of Fire, the Fel Lightning spread, Infernal Eruption),
        // the raid lead's order or a stock move, an add on it (Faerlina's followers, a Mistress of Pain), a cast.
        for (bool SpacingFacts::*wait : {&SpacingFacts::bound, &SpacingFacts::yielded, &SpacingFacts::chased,
                 &SpacingFacts::casting, &SpacingFacts::hazard})
        {
            SpacingFacts facts = Idle(kMechanicRanged);
            facts.*wait = true;
            CHECK(!SpacingApplies(facts));
        }
        CHECK(SpacingYieldsToStock(SpacingMove::Combat, false, kSpacingStockYieldMs - 1));
        // Ranges: a ranged member the boss and its own target at 28 yards, at any health (no ring).
        HazardPoint const boss{100, 100, 0};
        SpacingLeashFacts ranged;
        ranged.role = kMechanicRanged;
        ranged.boss = boss;
        ranged.target = HazardPoint{110, 100, 0};
        for (float pct : {100.0f, 20.0f, 1.0f})
        {
            ranged.bossHealthPct = pct;
            auto const leashes = SpacingLeashes(encounter, ranged);
            CHECK_EQ(leashes.size(), std::size_t(2));
            for (SpacingLeash const& leash : leashes)
                CHECK(Near(leash.yards, kSpacingRangedYards));
        }
        // A healer every tank at 38 yards, else the boss; never a ring.
        SpacingLeashFacts healer;
        healer.role = kMechanicHealer;
        healer.boss = boss;
        healer.bossHealthPct = 1.0f;
        healer.tanks = {HazardPoint{102, 100, 0}, HazardPoint{98, 100, 0}};
        auto leashes = SpacingLeashes(encounter, healer);
        CHECK_EQ(leashes.size(), std::size_t(2));
        for (SpacingLeash const& leash : leashes)
            CHECK(Near(leash.yards, kSpacingHealerYards));
        healer.tanks.clear();
        leashes = SpacingLeashes(encounter, healer);
        CHECK_EQ(leashes.size(), std::size_t(1));
        CHECK(Near(leashes[0].at.x, boss.x) && Near(leashes[0].yards, kSpacingHealerYards));
    }
}

LEEROY_TEST(SpacingFaerlinaAndJaraxxusSettleARangedPackWithinRange)
{
    // Five casters bunched 15 yards behind the boss, stepping in turn at each fight's distance, inside the ranged
    // leash: they end beyond the distance from each other and still within 28 yards of the boss.
    for (std::uint32_t map : {533u, 649u})
    {
        SpacingEncounter const encounter = *SpacingEncounterOn(map);
        HazardPoint const boss{0, 0, 0};
        std::vector<SpacingLeash> const ranged{{boss, kSpacingRangedYards}};
        std::vector<HazardPoint> pack{{-15, 0, 0}, {-13, 0, 0}, {-15, 2, 0}, {-17, 1, 0}, {-14, -2, 0}};
        for (int round = 0; round < 60; ++round)
            for (std::size_t i = 0; i < pack.size(); ++i)
            {
                std::vector<HazardPoint> others;
                for (std::size_t j = 0; j < pack.size(); ++j)
                    if (j != i)
                        others.push_back(pack[j]);
                auto const steps = SpacingSteps(pack[i], others, encounter.yards, ranged, {}, kReach, float(i));
                if (!steps.empty())
                    pack[i] = steps.front();
            }
        for (std::size_t i = 0; i < pack.size(); ++i)
        {
            std::vector<HazardPoint> others;
            for (std::size_t j = 0; j < pack.size(); ++j)
                if (j != i)
                    others.push_back(pack[j]);
            CHECK(NearestTo(pack[i], others) >= encounter.yards - 0.01f);
            CHECK(Distance(pack[i], boss) <= kSpacingRangedYards + 0.001f);
        }
    }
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
    // One member 8 yards east: 1.5 yards west clears it.
    auto steps = SpacingSteps(at, {{8, 0, 0}}, kYards, {}, {}, kReach, 0.0f);
    CHECK_EQ(steps.size(), std::size_t(7));
    CHECK(Near(steps.front().x, -(kYards + kSpacingSlackYards - 8.0f)));
    CHECK(Near(steps.front().y, 0.0f));
    // One on top of the bot's elbow: never more than kSpacingStepYards an answer.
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
