// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "LeeroyMechanicSpacing.h"
#include "TestHarness.h"

#include <algorithm>
#include <cmath>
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
    HazardPoint const far{30, 0, 0};
    auto const back = SpacingSteps(far, {{30, 2, 0}}, kYards, ranged, {}, kReach, 0.0f);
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

LEEROY_TEST(SpacingYieldsToAStockForcedMoveForAWhile)
{
    CHECK(SpacingYieldsToStock(true, false, 0));
    CHECK(SpacingYieldsToStock(true, false, kSpacingStockYieldMs - 1));
    CHECK(!SpacingYieldsToStock(true, false, kSpacingStockYieldMs));
    CHECK(!SpacingYieldsToStock(true, true, 0));   // the responder's own forced move
    CHECK(!SpacingYieldsToStock(false, false, 0)); // an ordinary move: spacing's forced step comes first
}

LEEROY_TEST(StopCastsOnlyForABotMidCastInsideAnAreaItMustLeave)
{
    CHECK(MechanicStopsCast(true, MechanicKind::AvoidGround, true, true));
    CHECK(!MechanicStopsCast(false, MechanicKind::AvoidGround, true, true)); // switch off: the cast is finished first
    CHECK(!MechanicStopsCast(true, MechanicKind::AvoidGround, false, true)); // outside: keep casting
    CHECK(!MechanicStopsCast(true, MechanicKind::AvoidGround, true, false)); // nothing to stop
    CHECK(!MechanicStopsCast(true, MechanicKind::Spread, true, true));
    CHECK(!MechanicStopsCast(true, MechanicKind::Stack, true, true));
    CHECK(!MechanicStopsCast(true, MechanicKind::MoveOutCone, true, true));
}
