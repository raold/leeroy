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
    line.profiles = true;
    line.lapses = 21;
    line.jittered = 22;
    line.worldNs = 1234567;
    line.windowMs = 60000;
    line.urgentAbsorbed = 23;
    CHECK_EQ(FormatMinute(line), std::string("humanizer_minute on=1 space=1 delay=0 facing=1 profiles=1 "
        "members=9 samples=500 within1=120 exact=40 moving=200 standing=300 defined=480 starts=40 herd_milli=6000 "
        "facing_turns=6 nudges=11 in_hazard=10 urgent_delays=12 urgent_skipped=13 urgent_ms=14 cast_interrupts=15 "
        "follow_delays=16 follow_ms=17 lapses=21 spaced=18 rotated=19 crowded=20 jittered=22 world_us=1235 "
        "window_ms=60000 urgent_absorbed=23"));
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

namespace
{
bool SameProfile(Profile const& a, Profile const& b)
{
    return a.skill == b.skill && a.reactionScale == b.reactionScale && a.lapseChance == b.lapseChance
        && a.jitterYards == b.jitterYards && a.facingScale == b.facingScale;
}

double Sd(std::vector<double> const& values)
{
    double const mean = Mean(values);
    double sum = 0;
    for (double v : values)
        sum += (v - mean) * (v - mean);
    return std::sqrt(sum / static_cast<double>(values.size()));
}

// The keep criterion the dojo judges (between-member sd of each member's median reaction over the mean within-member
// sd), on `draws` answers a member from `members` guids, as the job draws them: its traits from its own stream, its
// profile from the guid (kNeutral with the switch off).
double SpreadRatio(DelayClass const& delay, bool profiles, std::uint32_t members, int draws)
{
    std::vector<double> medians, sds;
    for (std::uint32_t guid = 1; guid <= members; ++guid)
    {
        Rng rng(MemberSeed(guid));
        Traits const traits = DrawTraits(rng);
        Profile const profile = profiles ? DrawProfile(guid, Hint::None, 1.0) : kNeutral;
        double const offset = &delay == &kUrgent ? traits.urgentOffsetS : traits.normalOffsetS;
        std::vector<double> mine;
        for (int i = 0; i < draws; ++i)
        {
            Draw const d = DrawDelay(delay, offset, profile, rng);
            mine.push_back((d.ms + d.lapseMs) / 1000.0);
        }
        medians.push_back(Quantile(mine, 0.5));
        sds.push_back(Sd(mine));
    }
    return Sd(medians) / Mean(sds);
}

// The worst profile the population can hold: every competence knob at its sloppy bound.
Profile Worst()
{
    Profile worst;
    worst.skill = kSkillLimitSd;
    worst.reactionScale = kReactionMax;
    worst.lapseChance = kLapseCentre + kKnobLimitSd * kLapsePerSd;
    worst.jitterYards = kJitterCentreYards + kKnobLimitSd * kJitterPerSd;
    worst.facingScale = 1.0 + kKnobLimitSd * kFacingPerSd;
    worst.truncate = true; // as every drawn profile
    return worst;
}

// The sharpest profile the population can hold.
Profile Sharpest()
{
    Profile sharpest;
    sharpest.skill = -kSkillLimitSd;
    sharpest.reactionScale = kReactionMin;
    sharpest.jitterYards = kJitterCentreYards - kKnobLimitSd * kJitterPerSd;
    sharpest.facingScale = 1.0 - kKnobLimitSd * kFacingPerSd;
    sharpest.truncate = true;
    return sharpest;
}

// The largest share any single ms value holds among `n` draws of a class, and the share at `value`.
std::pair<double, double> Shares(DelayClass const& delay, double offset, Profile const& profile, int n,
    std::uint32_t value, std::uint64_t seed)
{
    Rng rng(seed);
    std::vector<int> counts(static_cast<std::size_t>(delay.maxS * 1000.0) + 2, 0);
    for (int i = 0; i < n; ++i)
    {
        Draw const d = DrawDelay(delay, offset, profile, rng);
        ++counts[std::min<std::size_t>(d.ms + d.lapseMs, counts.size() - 1)];
    }
    int const most = *std::max_element(counts.begin(), counts.end());
    return {most / static_cast<double>(n), counts[value] / static_cast<double>(n)};
}
}

LEEROY_TEST(Humanizer_AProfileIsTheGuidsOwnAndApartFromTheMemberStream)
{
    for (std::uint32_t guid : {1u, 101u, 3502u, 4000000000u})
        for (Hint hint : {Hint::None, Hint::Sharp, Hint::Sloppy})
            CHECK(SameProfile(DrawProfile(guid, hint, 1.0), DrawProfile(guid, hint, 1.0)));
    int differ = 0;
    for (std::uint32_t guid = 1; guid < 200; ++guid)
        differ += !SameProfile(DrawProfile(guid, Hint::None, 1.0), DrawProfile(guid + 1, Hint::None, 1.0));
    CHECK_EQ(differ, 199);
    // Its own seed: the member's traits and draws (#597) never see it.
    CHECK(MemberSeed(101, kProfileSalt) != MemberSeed(101));
    Rng a(MemberSeed(101));
    Traits const before = DrawTraits(a);
    DrawProfile(101, Hint::Sloppy, 1.0);
    Rng b(MemberSeed(101));
    Traits const after = DrawTraits(b);
    CHECK_EQ(before.urgentOffsetS, after.urgentOffsetS);
    CHECK_EQ(a.State(), b.State());
    // A hint moves the same member's skill, nothing else of its own.
    CHECK(DrawProfile(101, Hint::Sharp, 1.0).skill < DrawProfile(101, Hint::None, 1.0).skill
        || DrawProfile(101, Hint::None, 1.0).skill <= -kSkillLimitSd + 1e-9);
}

LEEROY_TEST(Humanizer_ProfilesShapeAGuildMostlyAverageWithAFewTails)
{
    std::vector<double> reaction, lapse, jitter, facing;
    int sharp = 0, sloppy = 0, central = 0;
    double sharpReaction = 0, sloppyReaction = 0;
    for (std::uint32_t guid = 1; guid <= 4000; ++guid)
    {
        Profile const p = DrawProfile(guid, Hint::None, 1.0);
        CHECK(std::fabs(p.skill) <= kSkillLimitSd);
        CHECK(p.reactionScale >= kReactionMin && p.reactionScale <= kReactionMax);
        CHECK(p.lapseChance >= 0.0 && p.lapseChance <= kLapseCentre + kKnobLimitSd * kLapsePerSd + 1e-12);
        CHECK(p.jitterYards >= kJitterCentreYards - kKnobLimitSd * kJitterPerSd - 1e-12
            && p.jitterYards <= kJitterCentreYards + kKnobLimitSd * kJitterPerSd + 1e-12);
        CHECK(p.facingScale >= 1.0 - kKnobLimitSd * kFacingPerSd - 1e-12
            && p.facingScale <= 1.0 + kKnobLimitSd * kFacingPerSd + 1e-12);
        reaction.push_back(p.reactionScale);
        lapse.push_back(p.lapseChance);
        jitter.push_back(p.jitterYards);
        facing.push_back(p.facingScale);
        central += std::fabs(p.reactionScale - 1.0) <= kReactionPerSd + 1e-12;
        if (TierOf(p) == Tier::Sharp)
        {
            ++sharp;
            sharpReaction += p.reactionScale;
        }
        else if (TierOf(p) == Tier::Sloppy)
        {
            ++sloppy;
            sloppyReaction += p.reactionScale;
        }
    }
    // A normal population: about 16% sharp, 68% average, 16% sloppy, and 68% within 1 sd of the reaction centre.
    CHECK(sharp > 520 && sharp < 760);
    CHECK(sloppy > 520 && sloppy < 760);
    CHECK(central > 2540 && central < 2900);
    // Tails on both sides, the sharp one further (0.6 against 1.3), so the mean stays at 1.
    CHECK(Quantile(reaction, 0.01) < 0.65 && Quantile(reaction, 0.99) > 1.25);
    CHECK(Mean(reaction) > 0.98 && Mean(reaction) < 1.005);
    CHECK(std::fabs(Mean(lapse) - kLapseCentre) < 0.003);
    CHECK(std::fabs(Mean(jitter) - kJitterCentreYards) < 0.02);
    CHECK(std::fabs(Mean(facing) - 1.0) < 0.02);
    // One skill: the sloppy are slower than the sharp, on average by more than a fifth.
    CHECK(sloppyReaction / sloppy - sharpReaction / sharp > 0.2);
}

LEEROY_TEST(Humanizer_APersonasSkillMovesItsProfileAndTheSpreadScalesAll)
{
    std::vector<double> sharp, sloppy;
    int sharpTier = 0, sharpTurnedSloppy = 0;
    for (std::uint32_t guid = 1; guid <= 2000; ++guid)
    {
        Profile const s = DrawProfile(guid, Hint::Sharp, 1.0);
        sharp.push_back(s.skill);
        sharpTier += TierOf(s) == Tier::Sharp;
        sharpTurnedSloppy += TierOf(s) == Tier::Sloppy;
        sloppy.push_back(DrawProfile(guid, Hint::Sloppy, 1.0).skill);
    }
    CHECK(std::fabs(Mean(sharp) + kHintShiftSd) < 0.05);
    CHECK(std::fabs(Mean(sloppy) - kHintShiftSd) < 0.05);
    CHECK(sharpTier > 900);       // about half at -1 or below
    CHECK(sharpTurnedSloppy <= 3); // a clutch persona is the sloppy one only beyond 3.3 sd
    // Spread 0: everyone at the centre, whatever the persona; half the spread, half the reach.
    for (std::uint32_t guid = 1; guid <= 300; ++guid)
    {
        for (Hint hint : {Hint::None, Hint::Sharp, Hint::Sloppy})
        {
            Profile const p = DrawProfile(guid, hint, 0.0);
            CHECK_EQ(p.skill, 0.0);
            CHECK_EQ(p.reactionScale, 1.0);
            CHECK_EQ(p.lapseChance, kLapseCentre);
            CHECK_EQ(p.jitterYards, kJitterCentreYards);
            CHECK_EQ(p.facingScale, 1.0);
            CHECK(TierOf(p) == Tier::Average);
        }
        Profile const half = DrawProfile(guid, Hint::None, 0.5);
        CHECK(std::fabs(half.reactionScale - 1.0) <= kReactionPerSd + 1e-12);
        CHECK(std::fabs(half.facingScale - 1.0) <= kFacingPerSd + 1e-12);
    }
}

LEEROY_TEST(Humanizer_TheSpreadSwitchReadsADecimalFromZeroToOne)
{
    CHECK(ReadSpread(std::nullopt) == std::optional<double>(1.0));
    CHECK(ReadSpread("0") == std::optional<double>(0.0));
    CHECK(ReadSpread("1") == std::optional<double>(1.0));
    CHECK(ReadSpread("1.0") == std::optional<double>(1.0));
    CHECK(ReadSpread("0.5") == std::optional<double>(0.5));
    CHECK(std::fabs(*ReadSpread(".25") - 0.25) < 1e-12);
    CHECK(std::fabs(*ReadSpread("0.35") - 0.35) < 1e-12);
    for (char const* bad : {"", "1.5", "2", "-0.5", "0.", ".", "abc", "0.5x", "0,5", " 0.5", "1e-1", "on"})
        CHECK(!ReadSpread(bad));
}

LEEROY_TEST(Humanizer_ProfilesOffDrawExactlyAsBefore)
{
    // kNeutral is #597: the same delay from the same stream, no lapse, for any member offset.
    for (DelayClass const* delay : {&kUrgent, &kNormal})
        for (double offset : {0.0, 0.137, -2 * kNormal.memberSd, 2 * kUrgent.memberSd})
        {
            Rng a(99), b(99);
            for (int i = 0; i < 20000; ++i)
            {
                Draw const d = DrawDelay(*delay, offset, kNeutral, a);
                CHECK_EQ(d.ms, DrawDelayMs(*delay, offset, b));
                CHECK_EQ(d.lapseMs, 0u);
            }
            CHECK_EQ(a.State(), b.State());
        }
    // The deadline rule, unchanged for a draw without a lapse.
    for (std::uint64_t deadline : {0ull, 1500ull, 2900ull, 3000ull, 9000ull})
        for (std::uint32_t travel : {0u, 700u, 2000u})
        {
            CHECK_EQ(DelayWithin(Draw{480, 0}, 1000, deadline, travel), DelayWithin(480, 1000, deadline, travel));
            CHECK_EQ(DelayWithin(Draw{480, 0}, 1000, std::nullopt, travel), 480u);
        }
    // Follow: the same waits and draws as the call without a profile.
    FollowGate g1, g2;
    Rng r1(13), r2(13);
    struct Step { bool walking, away; std::uint64_t now; };
    std::vector<Step> const steps{{false, false, 0}, {false, true, 1000}, {false, true, 1200}, {false, true, 5000},
        {true, true, 5100}, {false, true, 5200}, {false, false, 9000}, {false, true, 9500}, {false, true, 9600}};
    for (Step const& step : steps)
    {
        std::uint32_t old = 0;
        Draw now;
        CHECK_EQ(FollowHolds(g1, step.walking, step.away, step.now, 0.07, r1, &old),
            FollowHolds(g2, step.walking, step.away, step.now, 0.07, kNeutral, r2, &now));
        CHECK_EQ(old, now.ms);
        CHECK_EQ(g1.respondAtMs, g2.respondAtMs);
    }
    CHECK_EQ(r1.State(), r2.State());
    // Facing: the same rate; precision: nothing drawn, nothing moved.
    CHECK_EQ(FacingRate(kNeutral), kFacingRatePerS);
    std::vector<HazardPoint> candidates{{5, 0, 0}, {0, 5, 0}};
    Rng rng(14);
    std::uint64_t const state = rng.State();
    CHECK(!JitterFront(candidates, std::vector<HazardPoint>{}, 3.0f, kNeutral.jitterYards, rng));
    CHECK_EQ(candidates.size(), std::size_t(2));
    CHECK_EQ(candidates[0].x, 5.0f);
    CHECK_EQ(rng.State(), state);
}

LEEROY_TEST(Humanizer_TheWorstProfileStaysUnderTheUrgentCeiling)
{
    // No member the population can draw is worse than Worst() on any knob.
    Profile const worst = Worst();
    for (std::uint32_t guid = 1; guid <= 20000; ++guid)
        for (Hint hint : {Hint::None, Hint::Sloppy})
        {
            Profile const p = DrawProfile(guid, hint, 1.0);
            CHECK(p.reactionScale <= worst.reactionScale && p.lapseChance <= worst.lapseChance + 1e-12
                && p.jitterYards <= worst.jitterYards + 1e-12 && p.facingScale <= worst.facingScale + 1e-12);
        }
    // The ceiling: his genuine dodges' median, 1.02 s, is above every urgent answer of the worst profile with the
    // slowest member offset (+2 sd), lapses included; and that member still answers in 0.9 s or less half the time.
    Rng rng(31);
    std::vector<double> answers;
    int lapsed = 0;
    for (int i = 0; i < 100000; ++i)
    {
        Draw const d = DrawDelay(kUrgent, 2 * kUrgent.memberSd, worst, rng);
        CHECK(d.ms + d.lapseMs <= 1000u);
        CHECK(d.ms >= 150u);
        lapsed += d.lapseMs > 0;
        answers.push_back((d.ms + d.lapseMs) / 1000.0);
    }
    CHECK(*std::max_element(answers.begin(), answers.end()) <= kUrgent.maxS);
    CHECK(kUrgent.maxS < 1.02);
    CHECK(Quantile(answers, 0.5) <= 0.90);
    CHECK(lapsed > 0);
    // Follow too stays within its class's 4 s.
    for (int i = 0; i < 50000; ++i)
    {
        Draw const d = DrawDelay(kNormal, 2 * kNormal.memberSd, worst, rng);
        CHECK(d.ms + d.lapseMs <= 4000u);
    }
    // The population as a whole answers as fast as without profiles: the median member's urgent median within 20 ms.
    std::vector<double> on, off;
    for (std::uint32_t guid = 1; guid <= 400; ++guid)
    {
        Rng a(MemberSeed(guid)), b(MemberSeed(guid));
        Traits const traits = DrawTraits(a);
        DrawTraits(b);
        Profile const profile = DrawProfile(guid, Hint::None, 1.0);
        std::vector<double> mineOn, mineOff;
        for (int i = 0; i < 200; ++i)
        {
            Draw const d = DrawDelay(kUrgent, traits.urgentOffsetS, profile, a);
            mineOn.push_back((d.ms + d.lapseMs) / 1000.0);
            mineOff.push_back(DrawDelayMs(kUrgent, traits.urgentOffsetS, b) / 1000.0);
        }
        on.push_back(Quantile(mineOn, 0.5));
        off.push_back(Quantile(mineOff, 0.5));
    }
    CHECK(std::fabs(Quantile(on, 0.5) - Quantile(off, 0.5)) < 0.02);
}

LEEROY_TEST(Humanizer_ProfilesMakeTheSpreadBetweenMembersVisible)
{
    // The dojo's keep line: between-member sd of median reaction at least 25% of the within-member sd. #597 alone
    // already spreads its urgent class (member offsets of 0.10 s against a 0.16 s draw), not its follow class.
    double const followOff = SpreadRatio(kNormal, false, 300, 400);
    double const followOn = SpreadRatio(kNormal, true, 300, 400);
    double const urgentOn = SpreadRatio(kUrgent, true, 300, 400);
    CHECK(followOff < 0.22);
    CHECK(followOn > 0.28);
    CHECK(urgentOn > 0.5);
}

LEEROY_TEST(Humanizer_ALapseComesLateButNeverPastTheDeadline)
{
    // No deadline: the delay and the lapse.
    CHECK_EQ(DelayWithin(Draw{400, 300}, 1000, std::nullopt, 900), 700u);
    // A deadline with 100 ms of room past the delay: the lapse is cut to it.
    CHECK_EQ(DelayWithin(Draw{400, 300}, 1000, std::uint64_t{1000 + 400 + 700 + kDeadlineMarginMs + 100}, 700), 500u);
    // Room for all of it.
    CHECK_EQ(DelayWithin(Draw{400, 300}, 1000, 9000ull, 700), 700u);
    // The delay itself does not fit: none at all, as without a lapse.
    CHECK_EQ(DelayWithin(Draw{400, 300}, 1000, 2000ull, 700), 0u);
    // Whatever the draw, a bot that waits still sets out kDeadlineMarginMs before it would arrive late.
    Profile always = kNeutral;
    always.lapseChance = 1.0;
    Rng rng(41);
    for (int i = 0; i < 5000; ++i)
    {
        Draw const d = DrawDelay(kUrgent, 0.0, always, rng);
        CHECK(d.ms + d.lapseMs <= 1000u);
        CHECK(d.lapseMs <= 400u);
        CHECK(d.lapseMs >= 200u || d.ms + d.lapseMs >= 914u); // past the ceiling: within its band, never on it
        std::uint64_t const deadline = 1000 + static_cast<std::uint64_t>(rng.Uniform(0.0, 3000.0));
        std::uint32_t const travel = static_cast<std::uint32_t>(rng.Uniform(0.0, 1500.0));
        std::uint32_t const wait = DelayWithin(d, 1000, deadline, travel);
        CHECK(!wait || 1000 + wait + travel + kDeadlineMarginMs <= deadline);
        CHECK(wait <= d.ms + d.lapseMs);
    }
}

LEEROY_TEST(Humanizer_AProfiledUrgentDrawIsStillAReactionTimeFromTheOnset)
{
    auto const same = [](UrgentWait const& got, std::uint32_t waitMs, UrgentOutcome outcome, bool lapsed)
    { return got.waitMs == waitMs && got.outcome == outcome && got.lapsed == lapsed; };
    std::uint64_t const now = 10000;
    // The profile changes the draw: a fixed 400 ms class (no sd, no tail) scaled 1.5 draws 600 ms, from the same stream
    // as the neutral profile's 400.
    DelayClass const fixed{0.40, 0.0, 0.0, 0.0, kUrgent.minS, kUrgent.maxS, kUrgent.lapseMinS, kUrgent.lapseMaxS};
    Profile slow = kNeutral;
    slow.reactionScale = 1.5;
    Rng a(61), b(61);
    Draw const scaled = DrawDelay(fixed, 0.0, slow, a);
    CHECK_EQ(scaled.ms, 600u);
    CHECK_EQ(scaled.lapseMs, 0u);
    CHECK_EQ(DrawDelay(fixed, 0.0, kNeutral, b).ms, 400u);
    CHECK_EQ(a.State(), b.State());
    // The anchor changes nothing about the draw and still takes the latency off it: the hazard came up 250 ms ago, so
    // 350 of the 600 are left (the neutral 400 would leave 150); 700 ms ago the latency spent it all.
    CHECK(same(UrgentWaitFor(scaled, now, now - 250, std::nullopt, 0), 350, UrgentOutcome::Waits, false));
    CHECK(same(UrgentWaitFor(Draw{400, 0}, now, now - 250, std::nullopt, 0), 150, UrgentOutcome::Waits, false));
    CHECK(same(UrgentWaitFor(scaled, now, now - 700, std::nullopt, 0), 0, UrgentOutcome::Absorbed, false));
    // A lapse lengthens the draw at its end, and the latency comes off its front. A 400 ms delay with a 300 ms lapse:
    Draw const late{400, 300};
    // 300 ms spent leaves 100 of the delay and the whole lapse; 500 ms, 200 of the lapse alone.
    CHECK(same(UrgentWaitFor(late, now, now - 300, std::nullopt, 0), 400, UrgentOutcome::Waits, true));
    CHECK(same(UrgentWaitFor(late, now, now - 500, std::nullopt, 0), 200, UrgentOutcome::Waits, true));
    // 700 ms or more: the latency spent the lapse too, so the draw is absorbed, and no lapse held.
    CHECK(same(UrgentWaitFor(late, now, now - 700, std::nullopt, 0), 0, UrgentOutcome::Absorbed, false));
    CHECK(same(UrgentWaitFor(late, now, now - 900, std::nullopt, 0), 0, UrgentOutcome::Absorbed, false));
    // No onset: the whole draw from first sight, as DelayWithin(Draw) gives it.
    CHECK(same(UrgentWaitFor(late, now, std::nullopt, std::nullopt, 0), 700, UrgentOutcome::Waits, true));
    // DelayWithin(Draw)'s rule on the rest: with 100 ms left of the delay, a 700 ms walk and 100 ms of room past it,
    // the lapse is cut to the room; a delay left that does not fit is skipped, as without a lapse.
    std::uint64_t const fits = now + 100 + 700 + kDeadlineMarginMs;
    CHECK(same(UrgentWaitFor(late, now, now - 300, fits + 100, 700), 200, UrgentOutcome::Waits, true));
    CHECK(same(UrgentWaitFor(late, now, now - 300, fits - 1, 700), 0, UrgentOutcome::Skipped, false));
    // Only the lapse left: it waits as far as there is room, and not at all when the walk itself leaves none.
    CHECK(same(UrgentWaitFor(late, now, now - 500, now + 700 + kDeadlineMarginMs + 50, 700), 50,
        UrgentOutcome::Waits, true));
    CHECK(same(UrgentWaitFor(late, now, now - 500, now + 700 + kDeadlineMarginMs, 700), 0, UrgentOutcome::Skipped,
        false));
    // A spent draw is absorbed whatever the deadline says.
    CHECK(same(UrgentWaitFor(late, now, now - 900, now, 700), 0, UrgentOutcome::Absorbed, false));
    // Without a lapse it is the call without a profile, for every onset, deadline and walk.
    for (std::optional<std::uint64_t> onset : {std::optional<std::uint64_t>{}, std::optional<std::uint64_t>{9300},
             std::optional<std::uint64_t>{9600}, std::optional<std::uint64_t>{10200}})
        for (std::optional<std::uint64_t> deadline : {std::optional<std::uint64_t>{},
                 std::optional<std::uint64_t>{9000}, std::optional<std::uint64_t>{11000},
                 std::optional<std::uint64_t>{12500}})
            for (std::uint32_t travel : {0u, 300u, 1200u})
            {
                UrgentWait const profiled = UrgentWaitFor(Draw{480, 0}, now, onset, deadline, travel);
                UrgentWait const plain = UrgentWaitFor(480, now, onset, deadline, travel);
                CHECK(same(profiled, plain.waitMs, plain.outcome, false));
                CHECK(!plain.lapsed);
            }
    // Whatever the draw and the latency: never more than what is left, a wait still sets out in time, a draw the
    // latency spent whole is absorbed, and a lapse counts only when part of it held.
    Profile always = kNeutral;
    always.lapseChance = 1.0;
    always.reactionScale = kReactionMax;
    Rng rng(62);
    for (int i = 0; i < 20000; ++i)
    {
        Draw const d = DrawDelay(kUrgent, 0.0, i % 2 ? always : kNeutral, rng);
        std::uint64_t const spent = static_cast<std::uint64_t>(rng.Uniform(0.0, 1200.0));
        std::optional<std::uint64_t> const deadline =
            i % 3 ? std::optional<std::uint64_t>(now + static_cast<std::uint64_t>(rng.Uniform(0.0, 3000.0)))
                  : std::nullopt;
        std::uint32_t const travel = static_cast<std::uint32_t>(rng.Uniform(0.0, 1500.0));
        UrgentWait const w = UrgentWaitFor(d, now, now - spent, deadline, travel);
        std::uint64_t const whole = std::uint64_t{d.ms} + d.lapseMs;
        CHECK((w.outcome == UrgentOutcome::Absorbed) == (spent >= whole));
        CHECK(w.waitMs <= (spent < whole ? whole - spent : 0));
        CHECK((w.waitMs > 0) == (w.outcome == UrgentOutcome::Waits));
        CHECK(!w.waitMs || !deadline || now + w.waitMs + travel + kDeadlineMarginMs <= *deadline);
        CHECK(!w.lapsed || (d.lapseMs && w.waitMs > (spent < d.ms ? d.ms - spent : 0)));
        if (!deadline && spent < whole)
            CHECK_EQ(std::uint64_t{w.waitMs}, whole - spent);
    }
}

LEEROY_TEST(Humanizer_TheMemberStatsTakeEveryUrgentDrawWhole)
{
    std::uint64_t const now = 10000;
    Draw const late{400, 300};
    MemberStats stats;
    // The latency spent the whole draw: nothing to wait, and the member's stats still take all 700 ms and its lapse.
    UrgentWait const absorbed = AnswerUrgent(late, now, now - 900, std::nullopt, 0, &stats);
    CHECK(absorbed.outcome == UrgentOutcome::Absorbed);
    CHECK_EQ(absorbed.waitMs, 0u);
    CHECK_EQ(stats.urgent, 1u);
    CHECK_EQ(stats.urgentMs, 700u);
    CHECK_EQ(stats.urgentMs2, 490000u);
    CHECK_EQ(stats.lapses, 1u);
    // 500 ms spent: 200 of the lapse are waited, and the stats take the whole 700 again.
    UrgentWait const part = AnswerUrgent(late, now, now - 500, std::nullopt, 0, &stats);
    CHECK(part.outcome == UrgentOutcome::Waits);
    CHECK_EQ(part.waitMs, 200u);
    CHECK_EQ(stats.urgent, 2u);
    CHECK_EQ(stats.urgentMs, 1400u);
    CHECK_EQ(stats.lapses, 2u);
    // A deadline skips it: the whole draw all the same, and no lapse it did not draw.
    UrgentWait const skipped = AnswerUrgent(Draw{480, 0}, now, std::nullopt, now + 100, 300, &stats);
    CHECK(skipped.outcome == UrgentOutcome::Skipped);
    CHECK_EQ(stats.urgent, 3u);
    CHECK_EQ(stats.urgentMs, 1880u);
    CHECK_EQ(stats.urgentMs2, 2u * 490000u + 480u * 480u);
    CHECK_EQ(stats.lapses, 2u);
    // The wait is UrgentWaitFor's, with or without stats; without them nothing is counted.
    Rng rng(63);
    Profile always = kNeutral;
    always.lapseChance = 1.0;
    MemberStats seen;
    std::uint64_t sum = 0, lapses = 0;
    for (int i = 0; i < 2000; ++i)
    {
        Draw const d = DrawDelay(kUrgent, 0.0, i % 2 ? always : kNeutral, rng);
        std::uint64_t const onset = now - static_cast<std::uint64_t>(rng.Uniform(0.0, 1200.0));
        std::optional<std::uint64_t> const deadline =
            i % 3 ? std::optional<std::uint64_t>(now + static_cast<std::uint64_t>(rng.Uniform(0.0, 3000.0)))
                  : std::nullopt;
        UrgentWait const plain = UrgentWaitFor(d, now, onset, deadline, 400);
        UrgentWait const with = AnswerUrgent(d, now, onset, deadline, 400, &seen);
        UrgentWait const without = AnswerUrgent(d, now, onset, deadline, 400, nullptr);
        CHECK(with.waitMs == plain.waitMs && with.outcome == plain.outcome && with.lapsed == plain.lapsed);
        CHECK(without.waitMs == plain.waitMs && without.outcome == plain.outcome && without.lapsed == plain.lapsed);
        sum += d.ms + d.lapseMs;
        lapses += d.lapseMs > 0;
    }
    CHECK_EQ(seen.urgent, 2000u);
    CHECK_EQ(seen.urgentMs, sum);
    CHECK_EQ(seen.lapses, lapses);
    CHECK(lapses > 900u);
}

LEEROY_TEST(Humanizer_FollowWaitsOutALapseOnce)
{
    Profile always = kNeutral;
    always.lapseChance = 1.0;
    FollowGate gate;
    Rng rng(42);
    Draw drawn;
    CHECK(FollowHolds(gate, false, true, 1000, 0.0, always, rng, &drawn));
    CHECK(drawn.lapseMs >= 500u && drawn.lapseMs <= 1500u);
    CHECK_EQ(gate.respondAtMs, 1000 + drawn.ms + drawn.lapseMs);
    std::uint64_t const state = rng.State();
    CHECK(FollowHolds(gate, false, true, gate.respondAtMs - 1, 0.0, always, rng, nullptr));
    CHECK_EQ(rng.State(), state);
    CHECK(!FollowHolds(gate, false, true, gate.respondAtMs, 0.0, always, rng, nullptr));
    // A sharper member's whole draw is shorter: the scale multiplies it.
    Profile quick = kNeutral;
    quick.reactionScale = kReactionMin;
    Rng a(43), b(43);
    for (int i = 0; i < 1000; ++i)
        CHECK(DrawDelay(kNormal, 0.0, quick, a).ms <= DrawDelay(kNormal, 0.0, kNeutral, b).ms);
}

LEEROY_TEST(Humanizer_PrecisionPutsANearbyCopyOfTheSpotFirst)
{
    Rng rng(51);
    std::vector<double> off;
    for (int i = 0; i < 20000; ++i)
    {
        std::vector<HazardPoint> candidates{{5, 0, 2}, {0, 5, 2}};
        CHECK(JitterFront(candidates, std::vector<HazardPoint>{}, 3.0f, 1.0, rng));
        CHECK_EQ(candidates.size(), std::size_t(3));
        CHECK_EQ(candidates[1].x, 5.0f); // the spot as SpaceOrder left it comes next
        CHECK_EQ(candidates[2].y, 5.0f);
        CHECK_EQ(candidates[0].z, 2.0f);
        off.push_back(std::hypot(candidates[0].x - 5.0, candidates[0].y));
    }
    // Uniform over the disc: never beyond it, a mean of two thirds of it, half within 0.71 of it.
    CHECK(*std::max_element(off.begin(), off.end()) <= 1.0 + 1e-5);
    CHECK(std::fabs(Mean(off) - 2.0 / 3.0) < 0.01);
    CHECK(std::fabs(Quantile(off, 0.5) - std::sqrt(0.5)) < 0.02);
    // A copy in another member's space is not put first.
    std::vector<HazardPoint> crowded{{5, 0, 0}};
    std::vector<HazardPoint> const others{{5, 0.5f, 0}};
    CHECK(!JitterFront(crowded, others, 3.0f, 1.0, rng));
    CHECK_EQ(crowded.size(), std::size_t(1));
    std::vector<HazardPoint> none;
    CHECK(!JitterFront(none, others, 3.0f, 1.0, rng));
    // Restlessness scales the facing clock's rate.
    Profile restless = kNeutral;
    restless.facingScale = 1.5;
    CHECK(std::fabs(FacingRate(restless) - 0.21) < 1e-12);
}

LEEROY_TEST(Humanizer_TheMemberLineCarriesItsProfileAndCounts)
{
    MemberStats stats;
    CHECK(stats.Empty());
    stats.AddUrgent(400);
    stats.AddUrgent(600);
    stats.AddFollow(1500);
    stats.lapses = 1;
    stats.jittered = 2;
    stats.nudges = 3;
    CHECK(!stats.Empty());
    CHECK_EQ(stats.urgentMs2, 400ull * 400 + 600ull * 600);
    MemberLine line;
    line.guid = 1101;
    line.profiles = true;
    line.hint = Hint::Sharp;
    line.profile.skill = -1.2346;
    line.profile.reactionScale = 0.75;
    line.profile.lapseChance = 0.021;
    line.profile.jitterYards = 0.35;
    line.profile.facingScale = 1.125;
    line.stats = stats;
    line.windowMs = 600000;
    CHECK_EQ(FormatMember(line), std::string("humanizer_member guid=1101 profiles=1 hint=1 tier=1 skill_milli=-1235 "
        "reaction_milli=750 lapse_milli=21 jitter_milli=350 facing_milli=1125 urgent=2 urgent_ms=1000 "
        "urgent_ms2=520000 follow=1 follow_ms=1500 follow_ms2=2250000 lapses=1 jittered=2 nudges=3 "
        "window_ms=600000"));
    CHECK(FormatMember(MemberLine{}).find(" hint=0 tier=0 skill_milli=0 reaction_milli=1000 lapse_milli=0 ")
        != std::string::npos);
}

LEEROY_TEST(Humanizer_AProfiledDrawNeverPilesOntoABound)
{
    // #597's clamp (kNeutral, kept bit-exact) puts a share of a slow member's urgent answers on exactly 1000 ms.
    auto const clamped = Shares(kUrgent, 2 * kUrgent.memberSd, kNeutral, 200000, 1000, 71);
    CHECK(clamped.second > 0.03);
    // A profile draws again instead. The worst one with the slowest offset, lapses included: every answer within the
    // ceiling, none piled on it or on any other single value, and answers just under it still spread.
    Profile const worst = Worst();
    auto const ceiling = Shares(kUrgent, 2 * kUrgent.memberSd, worst, 200000, 1000, 72);
    CHECK(ceiling.second < 0.002);
    CHECK(ceiling.first < 0.006);
    Rng rng(73);
    int nearCeiling = 0;
    std::vector<int> top(16, 0);
    for (int i = 0; i < 200000; ++i)
    {
        Draw const d = DrawDelay(kUrgent, 2 * kUrgent.memberSd, worst, rng);
        std::uint32_t const answer = d.ms + d.lapseMs;
        CHECK(answer <= 1000u);
        if (answer >= 985u)
        {
            ++nearCeiling;
            ++top[answer - 985u];
        }
    }
    CHECK(nearCeiling > 1000);
    CHECK(*std::max_element(top.begin(), top.end()) < nearCeiling / 4); // spread over the last 15 ms, not one value
    // The sharpest profile with the quickest offset, at the floor.
    auto const floor = Shares(kUrgent, -2 * kUrgent.memberSd, Sharpest(), 200000, 150, 74);
    CHECK(floor.second < 0.02);
    CHECK(Shares(kUrgent, -2 * kUrgent.memberSd, kNeutral, 200000, 150, 75).second > floor.second);
    // The follow class: within its 4 s, nothing piled on it.
    auto const follow = Shares(kNormal, 2 * kNormal.memberSd, worst, 100000, 4000, 76);
    CHECK(follow.second < 0.002);
    CHECK(follow.first < 0.01);
}

LEEROY_TEST(Humanizer_ASolidPersonaNeverPlaysTheVeryWorst)
{
    int capped = 0, solidSharp = 0, solidSloppy = 0, randomWorst = 0;
    for (std::uint32_t guid = 1; guid <= 4000; ++guid)
    {
        Profile const solid = DrawProfile(guid, Hint::Solid, 1.0);
        Profile const random = DrawProfile(guid, Hint::None, 1.0);
        CHECK(solid.skill <= kSolidCapSd);
        CHECK(solid.lapseChance <= kLapseCentre + kSolidCapSd * kLapsePerSd + 1e-12);
        CHECK(solid.jitterYards <= kJitterCentreYards + kSolidCapSd * kJitterPerSd + 1e-12);
        // The same member as a random bot wherever the cap does not bite.
        if (random.skill <= kSolidCapSd)
            CHECK_EQ(solid.skill, random.skill);
        else
            ++capped;
        CHECK_EQ(solid.facingScale, random.facingScale); // restlessness is not competence
        solidSharp += TierOf(solid) == Tier::Sharp;
        solidSloppy += TierOf(solid) == Tier::Sloppy;
        randomWorst += random.lapseChance > kLapseCentre + kSolidCapSd * kLapsePerSd + 1e-12;
    }
    // A random bot keeps the whole population, its sloppiest tail included; a solid persona keeps its spread short of
    // that tail (still some sharp and some sloppy-tier members).
    CHECK(capped > 150 && capped < 400);
    CHECK(randomWorst > 0);
    CHECK(solidSharp > 500);
    CHECK(solidSloppy > 300);
    // Clutch and sloppy personas are as they were.
    CHECK(DrawProfile(101, Hint::Sharp, 1.0).skill != DrawProfile(101, Hint::Solid, 1.0).skill);
}

LEEROY_TEST(Humanizer_PrecisionKeepsAMechanicSpotsWholeMargin)
{
    using namespace Leeroy::Guild;
    float const reach = 1.5f;
    MechanicShape circle;
    circle.origin = {0, 0, 0};
    circle.radius = 8.0f;
    MechanicDuty leave;
    leave.leave = circle;
    MechanicDuty spacing;
    spacing.spacing = 5.0f;
    spacing.bodies = 1;
    std::vector<MechanicDuty> const duties{leave, spacing};
    std::vector<HazardPoint> const others{{15.0f, 6.0f, 0}};
    std::vector<HazardZone> const hazards;
    HazardPoint const at{2.0f, 0, 0}; // inside the circle
    std::vector<HazardPoint> const spots = MechanicSpots(at, duties, others, hazards, reach, 6, nullptr);
    CHECK(!spots.empty());
    auto const keeps = [&](HazardPoint const& p) { return MechanicSpotKeeps(p, duties, others, hazards, reach); };
    float const clear = circle.radius + reach + kMechanicMarginYards;
    Rng rng(81);
    int kept = 0, refused = 0, unguardedShort = 0;
    for (int i = 0; i < 5000 && !spots.empty(); ++i)
    {
        std::vector<HazardPoint> candidates = spots;
        if (JitterFront(candidates, std::vector<HazardPoint>{}, 1.0f, 1.1, rng, keeps))
        {
            ++kept;
            // The whole margin: out of the circle by the reach and the margin, and the spacing with its margin.
            CHECK(std::hypot(candidates[0].x, candidates[0].y) >= clear - 1e-4f);
            CHECK(keeps(candidates[0]));
            CHECK_EQ(candidates[1].x, spots[0].x);
            CHECK_EQ(candidates.size(), spots.size() + 1);
        }
        else
        {
            ++refused;
            CHECK_EQ(candidates.size(), spots.size()); // the spot as offered comes first
        }
        // Without the check a copy may eat the margin and still pass the responder's own test, which has none.
        std::vector<HazardPoint> bare = spots;
        if (JitterFront(bare, std::vector<HazardPoint>{}, 1.0f, 1.1, rng) && !keeps(bare[0])
            && MechanicKept(bare[0], duties, others, hazards, reach, nullptr))
            ++unguardedShort;
    }
    CHECK(kept > 500 && refused > 500);
    CHECK(unguardedShort > 500);
}

LEEROY_TEST(Humanizer_ALeavingBotGetsNoJitterCopyAndItsStreamDoesNotMove)
{
    // With profiles on, leaving blocks the copy but both draws are made: the next draw is the same either way.
    std::vector<HazardPoint> const spots{{10.0f, 0, 0}, {12.0f, 3.0f, 0}};
    Rng a(5), b(5);
    std::vector<HazardPoint> leave = spots, free = spots;
    CHECK(!JitterFront(leave, std::vector<HazardPoint>{}, 1.0f, 1.0, a, {}, true));
    CHECK_EQ(leave.size(), spots.size());
    CHECK_EQ(leave[0].x, spots[0].x);
    CHECK(JitterFront(free, std::vector<HazardPoint>{}, 1.0f, 1.0, b, {}, false));
    CHECK_EQ(a.Uniform(), b.Uniform());
}

LEEROY_TEST(Humanizer_TheSeedSaltGivesAnotherStreamAndZeroIsTheHumanizersOwn)
{
    // Salt 0 (live) is #597's salt: every member draws exactly the stream it drew before.
    CHECK_EQ(SaltFor(0), kSalt);
    CHECK_EQ(MemberSeed(1101, SaltFor(0)), MemberSeed(1101));
    // Any other salt: another stream for the same guid, a different one per salt (the dojo's pairs).
    std::vector<std::uint64_t> salts;
    for (std::uint32_t salt = 0; salt < 64; ++salt)
        salts.push_back(SaltFor(salt));
    std::sort(salts.begin(), salts.end());
    CHECK(std::adjacent_find(salts.begin(), salts.end()) == salts.end());
    Rng a(MemberSeed(1101, SaltFor(1))), b(MemberSeed(1101, SaltFor(2))), c(MemberSeed(1101));
    CHECK(a.Next() != b.Next());
    CHECK(Rng(MemberSeed(1101, SaltFor(1))).Next() != c.Next());
}

LEEROY_TEST(Humanizer_SeedSaltZeroKeepsEveryProfileStreamBitForBit)
{
    // A member met at salt 0 (live) starts from the seed its guid gave it before the salt (these are #603's
    // StreamSalt(0) and #597's MemberSeed(guid), printed from d22839b1 and 1ba7bda7), draws the same traits, and
    // draws the same delays with profiles off (kNeutral) and on (its own profile, any hint).
    struct Known
    {
        std::uint32_t guid;
        std::uint64_t seed;
    };
    for (Known const known : {Known{1, 0xfe4a77ea5d792f3cull}, Known{101, 0x18d615e766bf2937ull},
             Known{3502, 0x364fea49fb6bf126ull}})
    {
        CHECK_EQ(MemberSeed(known.guid), known.seed);
        for (Hint const hint : {Hint::None, Hint::Sharp, Hint::Sloppy, Hint::Solid})
        {
            MemberStart start = StartMember(known.guid, 0, hint, 1.0);
            Rng today(known.seed);
            Traits const traits = DrawTraits(today);
            CHECK_EQ(start.traits.spaceU, traits.spaceU);
            CHECK_EQ(start.traits.urgentOffsetS, traits.urgentOffsetS);
            CHECK_EQ(start.traits.normalOffsetS, traits.normalOffsetS);
            Profile const profile = DrawProfile(known.guid, hint, 1.0);
            CHECK(SameProfile(start.profile, profile));
            CHECK_EQ(start.rng.State(), today.State());
            for (int i = 0; i < 400; ++i)
            {
                Profile const& acting = i % 2 ? profile : kNeutral; // profiles 1, then 0, from the one stream
                DelayClass const& delay = i % 3 ? kNormal : kUrgent;
                double const offset = i % 3 ? traits.normalOffsetS : traits.urgentOffsetS;
                Draw const mine = DrawDelay(delay, offset, acting, start.rng);
                Draw const theirs = DrawDelay(delay, offset, acting, today);
                CHECK_EQ(mine.ms, theirs.ms);
                CHECK_EQ(mine.lapseMs, theirs.lapseMs);
            }
            CHECK_EQ(start.rng.State(), today.State());
        }
    }
}

LEEROY_TEST(Humanizer_AProfileNeverDependsOnTheSeedSalt)
{
    // The salt moves every member's stream (traits and draws) but never its skill profile, which comes from its
    // guid, hint and spread alone (kProfileSalt), so a dojo pair's salt cannot reassign who is sharp or sloppy.
    std::uint32_t const salts[] = {0u, 1u, 2u, 7u, 0x7fffffffu, 0xffffffffu};
    for (std::uint32_t const guid : {1u, 8u, 101u, 3502u, 4000000000u})
        for (Hint const hint : {Hint::None, Hint::Sharp, Hint::Sloppy, Hint::Solid})
            for (double const spread : {0.0, 0.5, 1.0})
            {
                MemberStart const at0 = StartMember(guid, 0, hint, spread);
                for (std::uint32_t const salt : salts)
                {
                    CHECK(SaltFor(salt) != kProfileSalt);
                    MemberStart start = StartMember(guid, salt, hint, spread);
                    CHECK(SameProfile(start.profile, at0.profile));
                    CHECK(SameProfile(start.profile, DrawProfile(guid, hint, spread)));
                    Rng zero = at0.rng;
                    if (salt)
                        CHECK(start.rng.Next() != zero.Next());
                    else
                        CHECK_EQ(start.rng.Next(), zero.Next());
                }
            }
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
