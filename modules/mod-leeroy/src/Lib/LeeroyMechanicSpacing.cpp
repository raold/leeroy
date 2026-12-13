// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "LeeroyMechanicSpacing.h"

#include <algorithm>
#include <cmath>
#include <limits>

namespace Leeroy::Guild
{
namespace
{
constexpr float kPi = 3.14159265358979f;
// Straight away from the crowd first, then turned either way.
constexpr float kTurnsDegrees[] = {0.0f, 30.0f, -30.0f, 60.0f, -60.0f, 90.0f, -90.0f};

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
}

std::optional<SpacingEncounter> SpacingEncounterOn(std::uint32_t map)
{
    for (SpacingEncounter const& encounter : kSpacingEncounters)
        if (encounter.map == map)
            return encounter;
    return std::nullopt;
}

bool SpacingRole(std::uint8_t role)
{
    return role == kMechanicHealer || role == kMechanicRanged;
}

bool SpacingApplies(SpacingFacts const& facts)
{
    return facts.on && facts.engaged && SpacingRole(facts.role) && facts.combat && !facts.bound && !facts.yielded
        && !facts.hazard;
}

bool SpacingYieldsToStock(bool lastMoveForced, bool lastMoveOurs, std::uint32_t sinceMs)
{
    return lastMoveForced && !lastMoveOurs && sinceMs < kSpacingStockYieldMs;
}

bool SpacingKeepsLeashes(HazardPoint from, HazardPoint to, std::vector<SpacingLeash> const& leashes)
{
    for (SpacingLeash const& leash : leashes)
        if (Distance2d(to, leash.at) > std::max(leash.yards, Distance2d(from, leash.at)))
            return false;
    return true;
}

bool SpacingCrowded(HazardPoint at, std::vector<HazardPoint> const& others, float yards)
{
    return yards > 0 && Nearest(at, others) < yards;
}

std::vector<HazardPoint> SpacingSteps(HazardPoint at, std::vector<HazardPoint> const& others, float yards,
    std::vector<SpacingLeash> const& leashes, std::vector<HazardZone> const& hazards, float reach, float fallback)
{
    float const nearest = Nearest(at, others);
    if (!(yards > 0) || !(nearest < yards))
        return {};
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
    float const length = std::clamp(yards + kSpacingSlackYards - nearest, kSpacingMinStepYards, kSpacingStepYards);
    std::vector<HazardPoint> steps;
    for (float turn : kTurnsDegrees)
    {
        float const angle = heading + turn * kPi / 180.0f;
        HazardPoint const step{at.x + std::cos(angle) * length, at.y + std::sin(angle) * length, at.z};
        if (SpacingKeepsLeashes(at, step, leashes) && HazardClear(step, hazards, reach))
            steps.push_back(step);
    }
    return steps;
}

bool MechanicStopsCast(bool on, MechanicKind kind, bool inside, bool casting)
{
    return on && kind == MechanicKind::AvoidGround && inside && casting;
}
}
