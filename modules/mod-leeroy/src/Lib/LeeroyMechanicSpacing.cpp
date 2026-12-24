// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "LeeroyMechanicSpacing.h"

#include <algorithm>
#include <cmath>
#include <limits>
#include <utility>

namespace Leeroy::Guild
{
namespace
{
constexpr float kPi = 3.14159265358979f;
// A spot straight away from one member lands on the step's target only to float rounding.
constexpr float kClearRoundingYards = 0.01f;

// One spot a step weighs: where, the nearest member from there, how far it walks and how far it turns (0 straight).
struct StepSpot
{
    HazardPoint at;
    float clear = 0;
    float length = 0;
    int turn = 0;
};

float Distance2d(HazardPoint a, HazardPoint b)
{
    return std::hypot(a.x - b.x, a.y - b.y);
}

bool SameFloor(HazardPoint a, HazardPoint b)
{
    return std::fabs(a.z - b.z) <= kHazardHeightYards;
}

float Nearest(HazardPoint at, std::vector<HazardPoint> const& others)
{
    float nearest = std::numeric_limits<float>::infinity();
    for (HazardPoint const& other : others)
        if (SameFloor(at, other))
            nearest = std::min(nearest, Distance2d(at, other));
    return nearest;
}

// The bot still stands on the spot it holds.
bool StandsOn(std::optional<HazardPoint> held, HazardPoint at)
{
    return held && Distance2d(*held, at) <= kSpacingHoldSpotYards;
}
}

std::optional<SpacingEncounter> SpacingEncounterOn(std::uint32_t map)
{
    for (SpacingEncounter const& encounter : kSpacingEncounters)
        if (encounter.map == map)
            return encounter;
    return std::nullopt;
}

bool SpacingRegroups(SpacingEncounter const& encounter, float bossHealthPct)
{
    return encounter.regroupYards > 0 && bossHealthPct <= encounter.regroupAtPct;
}

bool SpacingRole(std::uint8_t role)
{
    return role == kMechanicHealer || role == kMechanicRanged;
}

SpacingEngagement SpacingEngagementFor(bool responderOn, bool bossEngaged, bool spacingOn)
{
    SpacingEngagement out;
    out.observe = responderOn && bossEngaged;
    out.space = out.observe && spacingOn;
    return out;
}

bool SpacingCountsBot(std::uint8_t role, bool alive, bool combat)
{
    return SpacingRole(role) && alive && combat;
}

bool SpacingApplies(SpacingFacts const& facts)
{
    return facts.on && facts.engaged && SpacingRole(facts.role) && facts.combat && !facts.bound && !facts.yielded
        && !facts.hazard && !facts.chased && !facts.casting;
}

bool SpacingYieldsToStock(SpacingMove lastMove, bool lastMoveOurs, std::uint32_t sinceMs)
{
    bool const counts = lastMove == SpacingMove::Normal || lastMove == SpacingMove::Combat
        || lastMove == SpacingMove::Forced;
    return counts && !lastMoveOurs && sinceMs < kSpacingStockYieldMs;
}

std::uint64_t SpacingWalkWindowMs(float length, float speed)
{
    if (!(speed > 0) || !(length > 0))
        return kSpacingWalkMs;
    // clamped as a float first: a speed near zero makes the walk huge or infinite, past what an integer holds
    float const cap = 2.0f * static_cast<float>(kSpacingStockYieldMs);
    float const walkMs = std::min(std::ceil(1500.0f * length / speed), cap);
    return std::max(kSpacingWalkMs, static_cast<std::uint64_t>(walkMs));
}

bool SpacingKeepsWalking(HazardPoint spot, HazardPoint at, HazardPoint lastDestination, bool walking, bool sent,
    std::uint64_t ageMs, bool clear, std::uint64_t windowMs)
{
    return walking && clear && ageMs < windowMs && Distance2d(spot, at) > kSpacingArriveYards
        && (!sent || Distance2d(spot, lastDestination) <= kSpacingSameSpotYards);
}

bool SpacingStepCounts(bool walking, std::uint64_t ageMs, std::uint64_t windowMs)
{
    return walking && ageMs < windowMs;
}

bool SpacingStepCut(HazardPoint spot, HazardPoint at, HazardPoint lastDestination, bool walking, bool sent,
    std::uint64_t ageMs, std::uint64_t windowMs)
{
    return walking && sent && ageMs < windowMs && Distance2d(spot, at) > kSpacingArriveYards
        && Distance2d(spot, lastDestination) > kSpacingSameSpotYards;
}

float SpacingStepsPerBotMinute(std::uint32_t steps, std::uint32_t bots, std::uint64_t ms)
{
    if (!bots || !ms)
        return 0;
    return static_cast<float>(static_cast<double>(steps) * 60000.0 / (static_cast<double>(bots) * ms));
}

bool SpacingKeepsLeashes(HazardPoint from, HazardPoint to, std::vector<SpacingLeash> const& leashes)
{
    for (SpacingLeash const& leash : leashes)
        if (Distance2d(to, leash.at) > std::max(leash.yards, Distance2d(from, leash.at)))
            return false;
    return true;
}

std::vector<SpacingLeash> SpacingLeashes(SpacingEncounter const& encounter, SpacingLeashFacts const& facts)
{
    std::vector<SpacingLeash> leashes;
    if (facts.role == kMechanicRanged)
    {
        leashes.push_back({facts.boss, kSpacingRangedYards});
        if (facts.target)
            leashes.push_back({*facts.target, kSpacingRangedYards});
    }
    else if (facts.role == kMechanicHealer)
    {
        for (HazardPoint const& tank : facts.tanks)
            leashes.push_back({tank, kSpacingHealerYards});
        if (facts.ownerTank)
            leashes.push_back({*facts.ownerTank, kSpacingHealerYards});
        if (leashes.empty())
            leashes.push_back({facts.boss, kSpacingHealerYards});
    }
    else
        return leashes;
    if (SpacingRegroups(encounter, facts.bossHealthPct))
        leashes.push_back({encounter.regroup, encounter.regroupYards});
    return leashes;
}

bool SpacingCrowded(HazardPoint at, std::vector<HazardPoint> const& others, float yards)
{
    return yards > 0 && Nearest(at, others) < yards;
}

float SpacingTriggerYards(float yards, std::optional<HazardPoint> held, HazardPoint at)
{
    return StandsOn(held, at) ? std::min(yards, kSpacingHoldYards) : yards;
}

bool SpacingStepReached(HazardPoint spot, HazardPoint at, bool walking, bool sent, std::uint64_t ageMs,
    std::uint64_t windowMs)
{
    return walking && sent && ageMs < windowMs && Distance2d(spot, at) <= kSpacingArriveYards;
}

bool SpacingLandingHolds(HazardPoint step, HazardPoint landed, std::vector<HazardPoint> const& others, float yards)
{
    return Distance2d(step, landed) <= kSpacingSameSpotYards
        || Nearest(landed, others) >= yards + kSpacingSlackYards - kClearRoundingYards;
}

std::optional<HazardPoint> SpacingHoldAfter(std::optional<HazardPoint> held, HazardPoint at, bool clear)
{
    if (StandsOn(held, at))
        return held;
    if (clear)
        return at;
    return std::nullopt;
}

std::optional<HazardPoint> SpacingHoldIn(SpacingHeld const& stored, SpacingHoldStamp now)
{
    if (now.run == 0 || !(stored.stamp == now))
        return std::nullopt;
    return stored.spot;
}

bool SpacingHoldEndsWith(SpacingHoldStamp const& stamp, std::uint32_t map, std::uint32_t instance)
{
    return stamp.map == map && stamp.instance == instance;
}

std::vector<HazardPoint> SpacingSteps(HazardPoint at, std::vector<HazardPoint> const& others, float yards,
    std::vector<SpacingLeash> const& leashes, std::vector<HazardZone> const& hazards, float reach, float fallback,
    std::optional<HazardPoint> held)
{
    float const nearest = Nearest(at, others);
    if (!(yards > 0) || !(nearest < yards))
        return {};
    // From the spot it holds, a spot that clears no one gets past the hold or gains kSpacingHoldGainYards.
    bool const holding = StandsOn(held, at);
    float vx = 0;
    float vy = 0;
    for (HazardPoint const& other : others)
    {
        if (!SameFloor(at, other))
            continue;
        float const dx = at.x - other.x;
        float const dy = at.y - other.y;
        float const distance = std::hypot(dx, dy);
        if (distance >= yards || distance < 0.01f)
            continue; // one standing on the bot gives no way: the sum of the rest, else the fallback
        float const weight = (yards - distance) / yards;
        vx += dx / distance * weight;
        vy += dy / distance * weight;
    }
    float heading = fallback;
    if (std::hypot(vx, vy) > 1e-4f)
        heading = std::atan2(vy, vx);
    // The lengths: what clears the nearest straight away, then every rung to the reach.
    float const target = yards + kSpacingSlackYards;
    std::vector<float> lengths{std::clamp(target - nearest, kSpacingMinStepYards, kSpacingStepYards)};
    for (int rung = 1; rung * kSpacingStepRungYards <= kSpacingStepYards + 0.001f; ++rung)
        if (std::fabs(rung * kSpacingStepRungYards - lengths.front()) > 0.001f)
            lengths.push_back(rung * kSpacingStepRungYards);
    std::vector<StepSpot> clearing;
    std::vector<StepSpot> gaining;
    float best = 0;
    for (int turn = 0; turn < kSpacingStepDirections; ++turn)
    {
        // 0, then +1, -1, +2, -2 ... parts of a turn, the last straight back
        float const parts = static_cast<float>((turn + 1) / 2) * (turn % 2 ? 1.0f : -1.0f);
        float const angle = heading + parts * 2.0f * kPi / static_cast<float>(kSpacingStepDirections);
        for (float const length : lengths)
        {
            HazardPoint const step{at.x + std::cos(angle) * length, at.y + std::sin(angle) * length, at.z};
            if (!SpacingKeepsLeashes(at, step, leashes) || !HazardClear(step, hazards, reach))
                continue;
            StepSpot const spot{step, Nearest(step, others), length, turn};
            if (spot.clear >= target - kClearRoundingYards)
                clearing.push_back(spot);
            else if (spot.clear >= nearest + kSpacingStepGainYards
                && (!holding || spot.clear >= kSpacingHoldYards || spot.clear >= nearest + kSpacingHoldGainYards))
            {
                gaining.push_back(spot);
                best = std::max(best, spot.clear);
            }
        }
    }
    std::vector<StepSpot> ranked;
    if (!clearing.empty())
    {
        // the shortest walk that clears everyone, least turned first
        std::sort(clearing.begin(), clearing.end(), [](StepSpot const& a, StepSpot const& b)
        {
            if (a.length < b.length || b.length < a.length)
                return a.length < b.length;
            return a.turn < b.turn;
        });
        ranked = std::move(clearing);
    }
    else
    {
        // none clears: those that clear most (within kSpacingStepGainYards of the best, and clear of kSpacingHoldYards
        // when the best is, so the bot never holds a spot with real crowding when one without is on offer), least
        // turned, then shortest; then the rest, most clearance first
        bool const holdClear = best >= kSpacingHoldYards;
        auto const tier = [&](StepSpot const& spot)
        {
            bool const band =
                spot.clear >= best - kSpacingStepGainYards && (!holdClear || spot.clear >= kSpacingHoldYards);
            return band ? 0 : 1;
        };
        std::sort(gaining.begin(), gaining.end(), [&](StepSpot const& a, StepSpot const& b)
        {
            if (tier(a) != tier(b))
                return tier(a) < tier(b);
            if (tier(a) == 0)
                return a.turn != b.turn ? a.turn < b.turn : a.length < b.length;
            if (a.clear < b.clear || b.clear < a.clear)
                return a.clear > b.clear;
            if (a.length < b.length || b.length < a.length)
                return a.length < b.length;
            return a.turn < b.turn;
        });
        ranked = std::move(gaining);
    }
    std::vector<HazardPoint> steps;
    for (StepSpot const& spot : ranked)
    {
        if (steps.size() == kSpacingStepOffers)
            break;
        steps.push_back(spot.at);
    }
    return steps;
}

bool MechanicAreaLive(std::uint64_t nowMs, std::uint64_t startMs, std::uint32_t castMs)
{
    return nowMs >= startMs + castMs;
}

std::optional<MechanicShape> MechanicLeaveAreaFor(MechanicRule const& rule, MechanicCast cast, HazardPoint casterNow,
    std::vector<MechanicAnchor> const& anchors, HazardPoint body)
{
    if (rule.area == MechanicArea::Nearest)
    {
        cast.nearest = MechanicNearestAnchor(anchors, rule.entries, body);
        if (!cast.nearest)
            return std::nullopt;
    }
    return MechanicLeaveArea(rule, cast, casterNow);
}

bool MechanicStopsCast(StopCastFacts const& facts)
{
    return facts.on && facts.kind == MechanicKind::AvoidGround && facts.inside && facts.casting && facts.live
        && facts.canMove && facts.exitFound && facts.remainingMs > facts.walkMs;
}
}
