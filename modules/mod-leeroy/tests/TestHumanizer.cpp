// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "LeeroyHumanizer.h"
#include "LeeroyMechanicPolicy.h"
#include "TestHarness.h"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <optional>
#include <string>
#include <vector>

using namespace Leeroy::Humanizer;

namespace
{
constexpr double kPi = 3.14159265358979323846;

double Deg(double radians) { return radians * 180.0 / kPi; }

double Quantile(std::vector<double> values, double q)
{
    std::sort(values.begin(), values.end());
    return values[static_cast<std::size_t>(q * static_cast<double>(values.size() - 1))];
}

double Mean(std::vector<double> const& values)
{
    double sum = 0;
    for (double v : values)
        sum += v;
    return sum / static_cast<double>(values.size());
}

std::vector<double> Delays(DelayClass const& delay, double offset, int n, std::uint64_t seed)
{
    Rng rng(seed);
    std::vector<double> out;
    for (int i = 0; i < n; ++i)
        out.push_back(DrawDelayMs(delay, offset, rng) / 1000.0);
    return out;
}
}

LEEROY_TEST(Humanizer_ASeedRepeatsItsStreamAndMembersDiffer)
{
    Rng a(MemberSeed(101));
    Rng b(MemberSeed(101));
    Rng c(MemberSeed(102));
    bool differs = false;
    for (int i = 0; i < 16; ++i)
    {
        std::uint64_t const x = a.Next();
        CHECK_EQ(x, b.Next());
        differs = differs || x != c.Next();
    }
    CHECK(differs);
    CHECK(MemberSeed(101) != MemberSeed(101, 7));
}

LEEROY_TEST(Humanizer_SeedSaltZeroKeepsEveryMembersStreamBitForBit)
{
    // Leeroy.Humanizer.SeedSalt = 0 (its default, and live) is today's seed: kSalt itself.
    CHECK_EQ(SaltFor(0), kSalt);
    for (std::uint32_t guid : {1u, 2u, 3u, 5u, 11u, 101u, 4000000000u})
    {
        CHECK_EQ(MemberSeed(guid, SaltFor(0)), MemberSeed(guid));
        Rng today(MemberSeed(guid));
        Rng salted(MemberSeed(guid, SaltFor(0)));
        for (int i = 0; i < 32; ++i)
            CHECK_EQ(salted.Next(), today.Next());
    }
}

LEEROY_TEST(Humanizer_TwoSeedSaltsGiveEveryMemberADifferentStream)
{
    // The dojo's A/B stages one salt per pair: each value mixes kSalt with it, deterministically, and no member's
    // stream repeats across salts or matches today's.
    CHECK_EQ(SaltFor(7), SaltFor(7));
    for (std::uint32_t const value : {1u, 2u, 7u, 0x7fffffffu, 0xffffffffu})
        CHECK(SaltFor(value) != kSalt);
    for (std::uint32_t guid = 1; guid <= 12; ++guid)
    {
        std::uint64_t const a = MemberSeed(guid, SaltFor(1));
        std::uint64_t const b = MemberSeed(guid, SaltFor(2));
        CHECK(a != b);
        CHECK(a != MemberSeed(guid) && b != MemberSeed(guid));
        Rng ra(a), rb(b);
        Traits const ta = DrawTraits(ra), tb = DrawTraits(rb);
        CHECK(ta.normalOffsetS != tb.normalOffsetS);
        CHECK(DrawDelayMs(kNormal, ta.normalOffsetS, ra) != DrawDelayMs(kNormal, tb.normalOffsetS, rb)
            || ra.Next() != rb.Next());
    }
}

LEEROY_TEST(Humanizer_DrawsHaveTheirShapes)
{
    Rng rng(42);
    std::vector<double> uniform, normal, exponential;
    for (int i = 0; i < 100000; ++i)
    {
        double const u = rng.Uniform();
        CHECK(u > 0.0 && u < 1.0);
        uniform.push_back(u);
        normal.push_back(rng.Normal());
        exponential.push_back(rng.Exponential(2.0));
    }
    CHECK(std::fabs(Mean(uniform) - 0.5) < 0.01);
    CHECK(std::fabs(Mean(normal)) < 0.02);
    CHECK(std::fabs(Quantile(normal, 0.8413) - 1.0) < 0.03);
    CHECK(std::fabs(Mean(exponential) - 2.0) < 0.05);
    CHECK_EQ(rng.Exponential(0.0), 0.0);
}

LEEROY_TEST(Humanizer_UrgentDelaysKeepThePriorAndAreBounded)
{
    std::vector<double> const d = Delays(kUrgent, 0.0, 50000, 7);
    CHECK(*std::min_element(d.begin(), d.end()) >= kUrgent.minS);
    CHECK(*std::max_element(d.begin(), d.end()) <= kUrgent.maxS);
    // mu + tau = 0.50 s; the clamp at 1 s barely trims the tail (p(> 1 s) under 2%).
    CHECK(std::fabs(Mean(d) - 0.50) < 0.02);
    CHECK(std::fabs(Quantile(d, 0.5) - (0.35 + 0.15 * std::log(2.0))) < 0.03);
    CHECK(Quantile(d, 0.99) <= 1.0);
}

LEEROY_TEST(Humanizer_NormalDelaysKeepTheHerdClassAndAreBounded)
{
    std::vector<double> const d = Delays(kNormal, 0.0, 50000, 8);
    CHECK(*std::min_element(d.begin(), d.end()) >= kNormal.minS);
    CHECK(*std::max_element(d.begin(), d.end()) <= kNormal.maxS);
    // mu + tau = 1.5 s, less the tail the 4 s clamp cuts (e^-3.5 of it).
    CHECK(Mean(d) > 1.40 && Mean(d) < 1.52);
    CHECK(Quantile(d, 0.5) > 1.0 && Quantile(d, 0.5) < 1.35);
}

LEEROY_TEST(Humanizer_MemberTraitsSpreadAndStayInBounds)
{
    std::vector<double> urgent, normal, space;
    for (std::uint32_t guid = 1; guid <= 4000; ++guid)
    {
        Rng rng(MemberSeed(guid));
        Traits const t = DrawTraits(rng);
        CHECK(std::fabs(t.urgentOffsetS) <= 2 * kUrgent.memberSd + 1e-12);
        CHECK(std::fabs(t.normalOffsetS) <= 2 * kNormal.memberSd + 1e-12);
        CHECK(t.spaceU > 0.0 && t.spaceU < 1.0);
        urgent.push_back(t.urgentOffsetS);
        normal.push_back(t.normalOffsetS);
        space.push_back(t.spaceU);
    }
    CHECK(std::fabs(Quantile(urgent, 0.8413) - 0.10) < 0.01);
    CHECK(std::fabs(Quantile(normal, 0.8413) - 0.15) < 0.015);
    CHECK(std::fabs(Mean(space) - 0.5) < 0.03);
    // A member's offset moves its draws, and the clamp still holds.
    std::vector<double> const slow = Delays(kUrgent, 2 * kUrgent.memberSd, 20000, 9);
    CHECK(Mean(slow) > Mean(Delays(kUrgent, -2 * kUrgent.memberSd, 20000, 9)) + 0.3);
    CHECK(*std::max_element(slow.begin(), slow.end()) <= kUrgent.maxS);
}

LEEROY_TEST(Humanizer_PersonalSpaceByRole)
{
    CHECK_EQ(SpaceRadius(Role::Tank, 0.7), 0.0f);
    CHECK_EQ(SpaceRadius(Role::Ranged, 0.0), 2.5f);
    CHECK_EQ(SpaceRadius(Role::Ranged, 1.0), 4.0f);
    CHECK_EQ(SpaceRadius(Role::Healer, 0.5), 3.25f);
    CHECK_EQ(SpaceRadius(Role::Melee, 0.0), 1.0f);
    CHECK_EQ(SpaceRadius(Role::Melee, 1.0), 2.0f);
    CHECK_EQ(SpaceRadius(Role::Melee, 7.0), 2.0f);
}

LEEROY_TEST(Humanizer_ADeadlineCloserThanTheDelaySkipsIt)
{
    // No deadline (a hazard the bot already stands in): the whole delay.
    CHECK_EQ(DelayWithin(480, 1000, std::nullopt, 900), 480u);
    // A cast landing 3 s from now, a 1 s walk: 480 ms fits.
    CHECK_EQ(DelayWithin(480, 1000, 4000ull, 1000), 480u);
    // Landing 1.5 s from now with a 1 s walk: 1000 + 480 + 1000 + 500 > 2500, so none.
    CHECK_EQ(DelayWithin(480, 1000, 2500ull, 1000), 0u);
    // Exactly on the margin still fits.
    CHECK_EQ(DelayWithin(480, 1000, std::uint64_t{1000 + 480 + 1000 + kDeadlineMarginMs}, 1000), 480u);
    // Landed already (an instant cast, a landing rule): none.
    CHECK_EQ(DelayWithin(480, 5000, 4000ull, 0), 0u);
    CHECK_EQ(DelayWithin(0, 1000, 4000ull, 0), 0u);
}

LEEROY_TEST(Humanizer_AHoldEndsAtItsTimeOrWhenTheDeadlineCloses)
{
    CHECK(HoldUntil(1000, 1400, std::nullopt, 500));
    CHECK(!HoldUntil(1400, 1400, std::nullopt, 500));
    CHECK(HoldUntil(1000, 1400, 3000ull, 1000));
    // The spot moved: the walk now takes 2 s, so 1400 + 2000 + 500 > 3000 and it sets out at once.
    CHECK(!HoldUntil(1000, 1400, 3000ull, 2000));
    CHECK(!HoldUntil(1000, 1400, 900ull, 0));
}

LEEROY_TEST(Humanizer_AnUrgentDrawAnchoredAtItsOnsetWaitsOnlyWhatIsLeft)
{
    auto const same = [](UrgentWait const& got, std::uint32_t waitMs, UrgentOutcome outcome)
    { return got.waitMs == waitMs && got.outcome == outcome; };
    std::uint64_t const now = 10000;
    // The hazard came up 400 ms ago: 100 ms of a 500 ms draw are left.
    CHECK(same(UrgentWaitFor(500, now, 9600ull, std::nullopt, 0), 100, UrgentOutcome::Waits));
    // 700 ms ago, or exactly the draw ago: the pipeline spent it all, so the bot sets out at once.
    CHECK(same(UrgentWaitFor(500, now, 9300ull, std::nullopt, 0), 0, UrgentOutcome::Absorbed));
    CHECK(same(UrgentWaitFor(500, now, 9500ull, std::nullopt, 0), 0, UrgentOutcome::Absorbed));
    // No onset known: the whole draw from first sight, as before the anchor; an onset not yet past counts as now.
    CHECK(same(UrgentWaitFor(500, now, std::nullopt, std::nullopt, 0), 500, UrgentOutcome::Waits));
    CHECK(same(UrgentWaitFor(500, now, 10200ull, std::nullopt, 0), 500, UrgentOutcome::Waits));
    // The deadline rule judges the rest: 100 left and a 300 ms walk fit a landing at 10000 + 100 + 300 + the margin,
    // and not 1 ms sooner (DelayWithin's rule).
    std::uint64_t const fits = now + 100 + 300 + kDeadlineMarginMs;
    CHECK(same(UrgentWaitFor(500, now, 9600ull, fits, 300), 100, UrgentOutcome::Waits));
    CHECK(same(UrgentWaitFor(500, now, 9600ull, fits - 1, 300), 0, UrgentOutcome::Skipped));
    // The same landing skips the whole draw from first sight.
    CHECK(same(UrgentWaitFor(500, now, std::nullopt, fits, 300), 0, UrgentOutcome::Skipped));
    // A spent draw is absorbed whatever the deadline says.
    CHECK(same(UrgentWaitFor(500, now, 9000ull, now, 300), 0, UrgentOutcome::Absorbed));
}

LEEROY_TEST(Humanizer_AnExposureAnchorsOnlyOnAHazardThatCameUpUnderTheBot)
{
    // A cloud whose poison began at 9600, first published by the hazard pass at 9900.
    std::vector<HazardAge> const cloud{{9600ull, 9900}};
    // Never seen clear, or last seen clear at 9800 (that sight read the pass before the cloud was known): it came up
    // under the bot, so its onset anchors the draw.
    CHECK(ExposureOnset(cloud, std::nullopt) == std::optional<std::uint64_t>(9600));
    CHECK(ExposureOnset(cloud, 9800ull) == std::optional<std::uint64_t>(9600));
    // Seen clear of it after it was known (or on the pass that published it): it walked in, so its first sight stays.
    CHECK(!ExposureOnset(cloud, 9950ull));
    CHECK(!ExposureOnset(cloud, 9900ull));
    // A hazard of unknown age, and none at all: first sight.
    std::vector<HazardAge> const unknown{{std::nullopt, 9900}};
    CHECK(!ExposureOnset(unknown, std::nullopt));
    CHECK(!ExposureOnset(std::vector<HazardAge>{}, std::nullopt));
    // Several: the earliest of those that came up under it. An older one it walked into after it was known does not
    // pull the anchor back.
    std::vector<HazardAge> const both{{9000ull, 9100}, {9700ull, 9800}, {9650ull, 9900}};
    CHECK(ExposureOnset(both, 9500ull) == std::optional<std::uint64_t>(9650));
    CHECK(ExposureOnset(both, std::nullopt) == std::optional<std::uint64_t>(9000));
}

LEEROY_TEST(Humanizer_AHazardsAgeComesFromItsAuraOrItsStamp)
{
    // Grobbulus's cloud aura: 60 s, 59.6 s left.
    CHECK(AuraAgeMs(60000, 59600) == std::optional<std::uint32_t>(400));
    CHECK(AuraAgeMs(60000, 60000) == std::optional<std::uint32_t>(0));
    CHECK(AuraAgeMs(60000, 0) == std::optional<std::uint32_t>(60000));
    // Permanent, unset or unreadable: no age.
    CHECK(!AuraAgeMs(-1, -1));
    CHECK(!AuraAgeMs(0, 0));
    CHECK(!AuraAgeMs(60000, 61000));
    CHECK(!AuraAgeMs(60000, -1));
    // A DynamicObject's cast time on the core's 32-bit ms clock, across its wrap too.
    CHECK_EQ(StampAgeMs(1000, 1400), 400u);
    CHECK_EQ(StampAgeMs(1400, 1400), 0u);
    CHECK_EQ(StampAgeMs(0xFFFFFF00u, 0x100u), 0x200u);
}

LEEROY_TEST(Humanizer_ACastBegunDuringAWaitIsInterruptedWhenItWouldOutlastIt)
{
    Hold const hold{10000, 10500};
    // Begun 100 ms into the wait, 2.5 s long: it would keep the bot standing until 12500.
    CHECK(InterruptForHold(10200, hold, 2500, 2400));
    // Ending before the wait does: let it finish.
    CHECK(!InterruptForHold(10200, hold, 400, 300));
    // Begun before the wait (beyond the slack): the bot's own, as without the humanizer.
    CHECK(!InterruptForHold(10200, hold, 3000, 2000));
    // Begun just before (a channel's time read from its spell): within the slack it counts.
    CHECK(InterruptForHold(10200, hold, 3000, 2600));
    // Begun after the wait ended: the bot reacted already; a stale wait never interrupts later casts.
    CHECK(!InterruptForHold(12000, hold, 2500, 2400));
    CHECK(!InterruptForHold(60000, hold, 2500, 2500));
    // Nothing left, or nothing cast.
    CHECK(!InterruptForHold(10200, hold, 2500, 0));
    CHECK(!InterruptForHold(10200, hold, 0, 0));
}

LEEROY_TEST(Humanizer_TravelTimeAtRunSpeed)
{
    CHECK_EQ(TravelMs(7.0f, 7.0f), 1000u);
    CHECK_EQ(TravelMs(10.5f, 7.0f), 1500u);
    CHECK_EQ(TravelMs(0.0f, 7.0f), 0u);
    CHECK_EQ(TravelMs(5.0f, 0.0f), 0u);
}

LEEROY_TEST(Humanizer_FollowWaitsOncePerStartFromRest)
{
    FollowGate gate;
    Rng rng(11);
    std::uint32_t drawn = 0;
    // Standing near its spot: nothing.
    CHECK(!FollowHolds(gate, false, false, 0, 0.0, rng, &drawn));
    CHECK_EQ(drawn, 0u);
    // He walks off: the spot is far and it stands, so it waits its draw.
    std::uint64_t const state = rng.State();
    CHECK(FollowHolds(gate, false, true, 1000, 0.0, rng, &drawn));
    CHECK(drawn >= 150 && drawn <= 4000);
    CHECK(rng.State() != state);
    std::uint64_t const after = rng.State();
    CHECK(FollowHolds(gate, false, true, 1000 + drawn - 1, 0.0, rng));
    CHECK_EQ(rng.State(), after); // one draw an answer, not one a tick
    CHECK(!FollowHolds(gate, false, true, 1000 + drawn, 0.0, rng));
    // Under way, then a short stop with the goal still far: no new wait.
    CHECK(!FollowHolds(gate, true, true, 1000 + drawn + 500, 0.0, rng));
    CHECK(!FollowHolds(gate, false, true, 1000 + drawn + 700, 0.0, rng));
    CHECK_EQ(rng.State(), after);
    // It arrives; the next start from rest draws again.
    CHECK(!FollowHolds(gate, false, false, 9000, 0.0, rng));
    drawn = 0;
    CHECK(FollowHolds(gate, false, true, 10000, 0.0, rng, &drawn));
    CHECK(drawn > 0);
    CHECK(rng.State() != after);
}

LEEROY_TEST(Humanizer_FollowUnderWayNeverWaits)
{
    FollowGate gate;
    Rng rng(12);
    std::uint64_t const state = rng.State();
    CHECK(!FollowHolds(gate, true, true, 0, 0.0, rng));
    CHECK(!FollowHolds(gate, false, true, 100, 0.0, rng));
    CHECK_EQ(rng.State(), state);
}

LEEROY_TEST(Humanizer_CrowdedCountsTheFloorAndTheRadius)
{
    std::vector<HazardPoint> const others{{10, 0, 0}, {0, 0, 20}};
    CHECK(Crowded({8, 0, 0}, others, 2.5f));
    CHECK(!Crowded({7, 0, 0}, others, 2.5f));
    CHECK(!Crowded({0, 1, 0}, others, 2.5f)); // the body 20 yards up is on another floor
    CHECK(!Crowded({0, 1, 9}, std::vector<HazardPoint>{{0, 0, 20}}, 2.5f));
    CHECK(Crowded({0, 1, 13}, std::vector<HazardPoint>{{0, 0, 20}}, 2.5f));
    CHECK(!Crowded({10, 0, 0}, others, 0.0f));
}

LEEROY_TEST(Humanizer_SpaceOrderPromotesTheUncrowdedInTheirOrder)
{
    Rng rng(3);
    HazardPoint const at{0, 0, 0};
    // The first two lie on another member's reserved spot; the third and fourth are clear.
    std::vector<HazardPoint> candidates{{5, 0, 0}, {5, 1, 0}, {0, 5, 0}, {-5, 0, 0}, {0, -5, 0}};
    std::vector<HazardPoint> const others{{5, 0.5f, 0}};
    CHECK(SpaceOrder(candidates, at, std::nullopt, std::nullopt, others, 3.0f, rng) == SpaceResult::Reordered);
    CHECK_EQ(candidates.size(), std::size_t(5));
    CHECK_EQ(candidates[0].y, 5.0f);
    CHECK_EQ(candidates[1].x, -5.0f);
    CHECK_EQ(candidates[2].y, -5.0f);
    CHECK_EQ(candidates[3].x, 5.0f);
    CHECK_EQ(candidates[3].y, 0.0f);
    CHECK_EQ(candidates[4].y, 1.0f);
}

LEEROY_TEST(Humanizer_SpaceOrderKeepsAClearFirstAndATank)
{
    Rng rng(4);
    std::vector<HazardPoint> const original{{5, 0, 0}, {0, 5, 0}};
    std::vector<HazardPoint> candidates = original;
    std::vector<HazardPoint> const others{{0, 5, 0}};
    CHECK(SpaceOrder(candidates, {0, 0, 0}, std::nullopt, std::nullopt, others, 3.0f, rng) == SpaceResult::Kept);
    CHECK_EQ(candidates[0].x, 5.0f);
    std::vector<HazardPoint> const crowd{{5, 0, 0}};
    CHECK(SpaceOrder(candidates, {0, 0, 0}, std::nullopt, std::nullopt, crowd, 0.0f, rng) == SpaceResult::Kept);
    CHECK_EQ(candidates[0].x, 5.0f);
    std::vector<HazardPoint> none;
    CHECK(SpaceOrder(none, {0, 0, 0}, std::nullopt, std::nullopt, crowd, 3.0f, rng) == SpaceResult::Kept);
}

LEEROY_TEST(Humanizer_SpaceOrderNeverPromotesAFarSpot)
{
    Rng rng(5);
    HazardPoint const at{0, 0, 0};
    // The clear spot is 6 yards farther from the bot than the first: beyond the slack.
    std::vector<HazardPoint> candidates{{6, 0, 0}, {12, 0, 0}};
    std::vector<HazardPoint> const others{{6, 0, 0}};
    SpaceResult const result = SpaceOrder(candidates, at, std::nullopt, std::nullopt, others, 2.5f, rng);
    CHECK(result == SpaceResult::Rotated);
    CHECK_EQ(candidates.size(), std::size_t(3));
    CHECK_EQ(candidates[1].x, 6.0f);
    CHECK_EQ(candidates[2].x, 12.0f);
    // A goal: a spot as near the bot but farther from the goal than the slack stays behind.
    std::vector<HazardPoint> sided{{6, 0, 0}, {-6, 0, 0}};
    HazardPoint const goal{20, 0, 0};
    CHECK(SpaceOrder(sided, at, goal, std::nullopt, others, 2.5f, rng) != SpaceResult::Reordered);
    CHECK_EQ(sided.back().x, -6.0f);
}

LEEROY_TEST(Humanizer_SpaceOrderTurnsTheFirstRoundTheBotWhenAllAreCrowded)
{
    Rng rng(6);
    HazardPoint const at{0, 0, 0};
    std::vector<HazardPoint> candidates{{6, 0, 0}, {6, 1, 0}};
    std::vector<HazardPoint> const others{{6, 0.5f, 0}};
    CHECK(SpaceOrder(candidates, at, std::nullopt, std::nullopt, others, 3.0f, rng) == SpaceResult::Rotated);
    CHECK_EQ(candidates.size(), std::size_t(3));
    HazardPoint const turned = candidates.front();
    CHECK(std::fabs(std::hypot(turned.x, turned.y) - 6.0f) < 1e-4f); // the same distance from the bot
    double const degrees = std::fabs(Deg(std::atan2(turned.y, turned.x)));
    CHECK(degrees >= 30.0 - 1e-6 && degrees <= 90.0 + 1e-6);
    CHECK(!Crowded(turned, others, 3.0f));
    // Crowded all round: nothing added.
    std::vector<HazardPoint> ring;
    for (int k = 0; k < 36; ++k)
        ring.push_back({static_cast<float>(6 * std::cos(k * kPi / 18)),
            static_cast<float>(6 * std::sin(k * kPi / 18)), 0});
    std::vector<HazardPoint> boxed{{6, 0, 0}};
    CHECK(SpaceOrder(boxed, at, std::nullopt, std::nullopt, ring, 3.0f, rng) == SpaceResult::Crowded);
    CHECK_EQ(boxed.size(), std::size_t(1));
}

LEEROY_TEST(Humanizer_SpaceOrderRepeatsForASeed)
{
    std::vector<HazardPoint> const others{{6, 0.5f, 0}};
    std::vector<HazardPoint> a{{6, 0, 0}}, b{{6, 0, 0}};
    Rng ra(MemberSeed(55)), rb(MemberSeed(55));
    SpaceOrder(a, {0, 0, 0}, std::nullopt, std::nullopt, others, 3.0f, ra);
    SpaceOrder(b, {0, 0, 0}, std::nullopt, std::nullopt, others, 3.0f, rb);
    CHECK_EQ(a.front().x, b.front().x);
    CHECK_EQ(a.front().y, b.front().y);
}

LEEROY_TEST(Humanizer_SpaceOrderLeavingAnAreaNeverPromotesAFartherSpot)
{
    HazardPoint const at{0, 0, 0};
    // The first exit, 4 yards out, is crowded; a clear one lies 6 yards out, within today's 3-yard slack.
    std::vector<HazardPoint> const offered{{4, 0, 0}, {0, 6, 0}};
    std::vector<HazardPoint> const others{{4, 0.5f, 0}};
    std::vector<HazardPoint> inside = offered;
    Rng a(7);
    CHECK(SpaceOrder(inside, at, std::nullopt, at, others, 2.5f, a) == SpaceResult::Crowded);
    CHECK_EQ(inside.size(), std::size_t(2));
    CHECK_EQ(inside[0].x, 4.0f);
    CHECK_EQ(inside[1].y, 6.0f);
    // The same bot outside any area: today's rule, the clear one comes first.
    std::vector<HazardPoint> outside = offered;
    Rng b(7);
    CHECK(SpaceOrder(outside, at, std::nullopt, std::nullopt, others, 2.5f, b) == SpaceResult::Reordered);
    CHECK_EQ(outside[0].y, 6.0f);
    CHECK_EQ(outside[1].x, 4.0f);
}

LEEROY_TEST(Humanizer_SpaceOrderLeavingAnAreaPromotesASpotAsNearWithinTheTie)
{
    HazardPoint const at{0, 0, 0};
    std::vector<HazardPoint> const others{{4, 0.5f, 0}};
    // 0.2 yards farther than the first: a float tie, promoted.
    std::vector<HazardPoint> tie{{4, 0, 0}, {0, 4.2f, 0}};
    Rng a(8);
    CHECK(SpaceOrder(tie, at, std::nullopt, at, others, 2.5f, a) == SpaceResult::Reordered);
    CHECK_EQ(tie[0].y, 4.2f);
    CHECK_EQ(tie[1].x, 4.0f);
    // Nearer than the first: promoted.
    std::vector<HazardPoint> nearer{{4, 0, 0}, {0, -3.5f, 0}};
    CHECK(SpaceOrder(nearer, at, std::nullopt, at, others, 2.5f, a) == SpaceResult::Reordered);
    CHECK_EQ(nearer[0].y, -3.5f);
    // 0.3 yards farther: past the tie, kept behind.
    std::vector<HazardPoint> past{{4, 0, 0}, {0, 4.3f, 0}};
    CHECK(SpaceOrder(past, at, std::nullopt, at, others, 2.5f, a) == SpaceResult::Crowded);
    CHECK_EQ(past[0].x, 4.0f);
}

LEEROY_TEST(Humanizer_SpaceOrderLeavingAnAreaNeverTurnsTheExit)
{
    HazardPoint const at{0, 0, 0};
    std::vector<HazardPoint> const offered{{6, 0, 0}, {6, 1, 0}};
    std::vector<HazardPoint> const others{{6, 0.5f, 0}};
    int turnedOutside = 0;
    for (std::uint64_t seed = 0; seed < 200; ++seed)
    {
        std::vector<HazardPoint> inside = offered;
        Rng a(seed);
        CHECK(SpaceOrder(inside, at, std::nullopt, at, others, 3.0f, a) == SpaceResult::Crowded);
        CHECK_EQ(inside.size(), offered.size());
        CHECK_EQ(inside[0].x, 6.0f);
        CHECK_EQ(inside[0].y, 0.0f);
        // Outside, the same draws turn it; and the member's stream moves the same either way.
        std::vector<HazardPoint> outside = offered;
        Rng b(seed);
        turnedOutside += SpaceOrder(outside, at, std::nullopt, std::nullopt, others, 3.0f, b) == SpaceResult::Rotated;
        CHECK_EQ(a.State(), b.State());
    }
    CHECK_EQ(turnedOutside, 200);
}

LEEROY_TEST(Humanizer_SpaceOrderLeavingMeasuresFromTheBotNotTheAskedSpot)
{
    // The follow filter asks about a formation spot (from) and names the bot (toward). Standing in a hazard, the bot
    // is the one leaving: the tie is measured from it.
    HazardPoint const spot{10, 0, 0};
    HazardPoint const bot{0, 0, 0};
    std::vector<HazardPoint> const others{{12, 0.5f, 0}};
    // The clear spot lies within today's slack of both, but 0.75 yards farther from the bot than the first.
    std::vector<HazardPoint> const offered{{12, 0, 0}, {12.5f, -2.5f, 0}};
    std::vector<HazardPoint> inside = offered;
    Rng a(9);
    CHECK(SpaceOrder(inside, spot, bot, bot, others, 2.5f, a) == SpaceResult::Crowded);
    CHECK_EQ(inside[0].x, 12.0f);
    std::vector<HazardPoint> outside = offered;
    Rng b(9);
    CHECK(SpaceOrder(outside, spot, bot, std::nullopt, others, 2.5f, b) == SpaceResult::Reordered);
    CHECK_EQ(outside[0].x, 12.5f);
}

LEEROY_TEST(Humanizer_FacingClockFiresAtItsRateOverEligibleTimeOnly)
{
    FacingClock clock;
    Rng rng(21);
    int fired = 0;
    for (int tick = 0; tick < 400000; ++tick) // 100000 s at 250 ms
        fired += FacingDue(clock, true, 250, kFacingRatePerS, rng);
    CHECK(std::fabs(fired / 100000.0 - kFacingRatePerS) < 0.005);
    // While it may not turn, it never does, and the clock waits.
    FacingClock held;
    int none = 0;
    for (int tick = 0; tick < 4000; ++tick)
        none += FacingDue(held, false, 250, kFacingRatePerS, rng);
    CHECK_EQ(none, 0);
    double const left = held.leftS;
    FacingDue(held, false, 250, kFacingRatePerS, rng);
    CHECK_EQ(held.leftS, left);
    CHECK(!FacingDue(held, true, 250, 0.0, rng));
}

LEEROY_TEST(Humanizer_FacingTurnsFollowHisStandingTurns)
{
    Rng rng(22);
    std::vector<double> sizes;
    int left = 0;
    for (int i = 0; i < 50000; ++i)
    {
        double const turn = DrawFacingTurn(rng);
        left += turn < 0;
        sizes.push_back(std::fabs(Deg(turn)));
    }
    // His tap: median 29 degrees, p10 6, p90 114 (the log-normal sits between his two tails).
    CHECK(std::fabs(Quantile(sizes, 0.5) - 29.0) < 1.5);
    CHECK(Quantile(sizes, 0.1) > 5.5 && Quantile(sizes, 0.1) < 8.0);
    CHECK(Quantile(sizes, 0.9) > 110.0 && Quantile(sizes, 0.9) < 135.0);
    CHECK(*std::min_element(sizes.begin(), sizes.end()) >= kFacingMinDeg - 1e-9);
    CHECK(*std::max_element(sizes.begin(), sizes.end()) <= kFacingMaxDeg + 1e-9);
    CHECK(left > 24000 && left < 26000);
}

LEEROY_TEST(Humanizer_ANudgeNeverTurnsABotAwayFromItsTarget)
{
    double const cap = kFacingCapDeg * kPi / 180.0;
    // No target: the turn as drawn.
    CHECK(std::fabs(NudgedFacing(1.0f, 0.5, std::nullopt, cap) - 1.5f) < 1e-6f);
    CHECK(std::fabs(NudgedFacing(6.0f, 0.5, std::nullopt, cap) - static_cast<float>(6.5 - 2 * kPi)) < 1e-5f);
    CHECK(std::fabs(NudgedFacing(0.2f, -0.5, std::nullopt, cap) - static_cast<float>(2 * kPi - 0.3)) < 1e-5f);
    // Facing the target, a 100 degree turn stops at the cap.
    float const toward = 2.0f;
    float const turned = NudgedFacing(toward, 100.0 * kPi / 180.0, toward, cap);
    CHECK(std::fabs(turned - static_cast<float>(toward + cap)) < 1e-5f);
    // Every draw stays within the cap of the target, wherever it starts within it.
    Rng rng(23);
    for (int i = 0; i < 20000; ++i)
    {
        float const start = static_cast<float>(toward + rng.Uniform(-cap, cap));
        float const o = NudgedFacing(start, DrawFacingTurn(rng), toward, cap);
        double d = std::remainder(static_cast<double>(o) - toward, 2 * kPi);
        CHECK(std::fabs(d) <= cap + 1e-5);
        CHECK(o >= 0.0f && o < static_cast<float>(2 * kPi));
    }
    // Facing away already: the nudge brings it within the cap, never farther.
    float const back = NudgedFacing(static_cast<float>(toward + kPi), 0.1, toward, cap);
    CHECK(std::fabs(std::remainder(static_cast<double>(back) - toward, 2 * kPi)) <= cap + 1e-5);
}

LEEROY_TEST(Humanizer_FacingOnlyStandingFreeAndNeverATankInCombat)
{
    FacingFacts idle;
    idle.alive = true;
    idle.standing = true;
    CHECK(FacingAllowed(idle));
    FacingFacts combat = idle;
    combat.combat = true;
    CHECK(FacingAllowed(combat));      // between casts
    FacingFacts tank = combat;
    tank.tank = true;
    CHECK(!FacingAllowed(tank));       // a tank faces the boss for the raid
    tank.combat = false;
    CHECK(FacingAllowed(tank));        // out of combat it may
    for (bool FacingFacts::*field : {&FacingFacts::casting, &FacingFacts::hazard, &FacingFacts::seated,
             &FacingFacts::controlled, &FacingFacts::carried})
    {
        FacingFacts f = idle;
        f.*field = true;
        CHECK(!FacingAllowed(f));
    }
    FacingFacts moving = idle;
    moving.standing = false;
    CHECK(!FacingAllowed(moving));
    FacingFacts dead = idle;
    dead.alive = false;
    CHECK(!FacingAllowed(dead));
}

LEEROY_TEST(Humanizer_TheMinuteCountsSpacingStartsHerdAndTurns)
{
    std::vector<std::uint8_t> scratch;
    Minute minute;
    // Second 0: three bots, two on one 0.1 yd spot, him 0.6 yd from the third; a fourth bot elsewhere.
    std::vector<Pose> poses(5);
    for (Pose& p : poses)
    {
        p.map = 533;
        p.instance = 7;
        p.alive = true;
    }
    poses[0].x = 10.01f;
    poses[1].x = 10.04f;
    poses[2].x = 20.0f;
    poses[3].x = 20.6f;
    poses[3].counted = false; // him
    poses[4].x = 40.0f;
    poses[4].hazard = true;
    std::vector<Track> tracks(poses.size());
    SampleSecond(poses, tracks, minute, scratch);
    CHECK_EQ(minute.samples, 4u);
    CHECK_EQ(minute.exact, 2u);
    CHECK_EQ(minute.within1, 3u);
    CHECK_EQ(minute.inHazard, 1u);
    CHECK_EQ(minute.defined, 0u); // no step yet
    // Second 1: all stand; bot 2 turns 10 degrees.
    poses[2].o = static_cast<float>(10.0 * kPi / 180.0);
    SampleSecond(poses, tracks, minute, scratch);
    CHECK_EQ(minute.standing, 4u);
    CHECK_EQ(minute.facingTurns, 1u);
    CHECK_EQ(minute.defined, 0u); // a step is known, not yet the one before it
    // Second 2: bots 0 and 1 set off together; bot 2 and 4 stand.
    poses[0].y += 5.0f;
    poses[1].y += 5.0f;
    SampleSecond(poses, tracks, minute, scratch);
    CHECK_EQ(minute.defined, 4u);
    CHECK_EQ(minute.starts, 2u);
    CHECK_EQ(minute.moving, 2u);
    // Two starts among four defined: 2 * 1 / 3, in whole thousandths.
    CHECK_EQ(minute.herdMilli, 666u);
    // Second 3: they keep moving: no new start.
    poses[0].y += 5.0f;
    poses[1].y += 5.0f;
    SampleSecond(poses, tracks, minute, scratch);
    CHECK_EQ(minute.starts, 2u);
    CHECK_EQ(minute.moving, 4u);
    // A death resets the track: no step across it.
    poses[4].alive = false;
    SampleSecond(poses, tracks, minute, scratch);
    poses[4].alive = true;
    std::uint64_t const defined = minute.defined;
    SampleSecond(poses, tracks, minute, scratch);
    CHECK_EQ(minute.defined, defined + 3); // bot 4 has a step again, not yet the one before
}

LEEROY_TEST(Humanizer_TheMinuteLineCarriesEveryFieldInOrderWithItsWorldTime)
{
    MinuteLine line;
    line.on = true;
    line.space = true;
    line.delay = false;
    line.facing = true;
    line.members = 9;
    line.minute = Minute{500, 120, 40, 200, 300, 480, 40, 6000, 6, 10};
    line.nudges = 11;
    line.urgentDelays = 12;
    line.urgentSkipped = 13;
    line.urgentMs = 14;
    line.castInterrupts = 15;
    line.followDelays = 16;
    line.followMs = 17;
    line.spaced = 18;
    line.rotated = 19;
    line.crowded = 20;
    line.worldNs = 1234567;
    line.windowMs = 60000;
    line.urgentAbsorbed = 21;
    CHECK_EQ(FormatMinute(line), std::string("humanizer_minute on=1 space=1 delay=0 facing=1 members=9 samples=500 "
        "within1=120 exact=40 moving=200 standing=300 defined=480 starts=40 herd_milli=6000 facing_turns=6 nudges=11 "
        "in_hazard=10 urgent_delays=12 urgent_skipped=13 urgent_ms=14 cast_interrupts=15 follow_delays=16 "
        "follow_ms=17 spaced=18 rotated=19 crowded=20 world_us=1235 window_ms=60000 urgent_absorbed=21"));
    // world_us rounds to the nearest microsecond; an idle minute's is 0.
    line.worldNs = 1499;
    CHECK(FormatMinute(line).find(" world_us=1 ") != std::string::npos);
    line.worldNs = 1500;
    CHECK(FormatMinute(line).find(" world_us=2 ") != std::string::npos);
    CHECK(FormatMinute(MinuteLine{}).find(" world_us=0 window_ms=0") != std::string::npos);
}

LEEROY_TEST(Humanizer_TheMinuteKeepsInstancesApart)
{
    std::vector<std::uint8_t> scratch;
    Minute minute;
    std::vector<Pose> poses(2);
    poses[0] = {533, 1, 5, 5, 0, 0, true, true, false};
    poses[1] = {533, 2, 5, 5, 0, 0, true, true, false}; // the same spot in another instance
    std::vector<Track> tracks(2);
    SampleSecond(poses, tracks, minute, scratch);
    CHECK_EQ(minute.exact, 0u);
    CHECK_EQ(minute.within1, 0u);
}

LEEROY_TEST(Humanizer_ARotatedMechanicSpotKeepsTheWholeMargin)
{
    using namespace Leeroy::Guild;
    // A bot inside a leave circle near its edge: the offered spot lies straight out, kMechanicMarginYards beyond the
    // circle and the bot's reach. Another member stands on it, so every candidate is crowded and SpaceOrder turns the
    // first 30-90 degrees round the bot, which always carries it back into the margin (here 7.9-10.7 yards from the
    // centre against the 11 the spot was offered with; past about 62 degrees into the circle itself).
    float const reach = 1.5f;
    MechanicShape circle;
    circle.origin = {0, 0, 0};
    circle.radius = 8.0f;
    MechanicDuty leave;
    leave.leave = circle;
    std::vector<MechanicDuty> const duties{leave};
    std::vector<HazardPoint> const unbound;
    std::vector<HazardZone> const hazards;
    HazardPoint const at{6.0f, 0, 0};
    std::vector<HazardPoint> const spots = MechanicSpots(at, duties, unbound, hazards, reach, 1, nullptr);
    CHECK_EQ(spots.size(), std::size_t(1));
    if (spots.empty())
        return;
    auto const keeps = [&](HazardPoint const& p) { return MechanicSpotKeeps(p, duties, unbound, hazards, reach); };
    CHECK(keeps(spots.front()));
    std::vector<HazardPoint> const crowd{spots.front()};
    float const clear = circle.radius + reach + kMechanicMarginYards;
    int unguardedShort = 0;
    for (std::uint64_t seed = 0; seed < 200; ++seed)
    {
        // With the job's margin check: the turned copy never comes first, the spot as offered does.
        std::vector<HazardPoint> guarded = spots;
        Rng a(seed);
        SpaceResult const result = SpaceOrder(guarded, at, std::nullopt, std::nullopt, crowd, 2.5f, a, keeps);
        CHECK(result == SpaceResult::Crowded);
        CHECK(keeps(guarded.front()));
        CHECK(std::hypot(guarded.front().x, guarded.front().y) >= clear);
        CHECK_EQ(guarded.size(), spots.size());
        // The draws are the same with or without the check: a member's stream does not move with it.
        std::vector<HazardPoint> bare = spots;
        Rng b(seed);
        SpaceResult const unchecked = SpaceOrder(bare, at, std::nullopt, std::nullopt, crowd, 2.5f, b);
        CHECK_EQ(a.State(), b.State());
        // Without it (#597 as first written) the turned copy goes first: inside the margin, yet clear of the bare
        // shape the responder's own test checks, so nothing after it would have caught it.
        if (unchecked == SpaceResult::Rotated && !keeps(bare.front())
            && MechanicKept(bare.front(), duties, unbound, hazards, reach, nullptr))
            ++unguardedShort;
    }
    CHECK(unguardedShort > 50); // turns under about 62 degrees: about half
    // Since the 2026-12-14 slime A/B the responder reads this bot as leaving the circle (MechanicStandsIn), so no
    // turned copy is tried at all; the margin check stays for a bot that stands in no area (a spread beside a pool).
    CHECK(MechanicStandsIn(at, duties, hazards, reach));
    std::vector<HazardPoint> leaving = spots;
    Rng c(0);
    CHECK(SpaceOrder(leaving, at, std::nullopt, at, crowd, 2.5f, c, keeps) == SpaceResult::Crowded);
    CHECK_EQ(leaving.size(), spots.size());
}
