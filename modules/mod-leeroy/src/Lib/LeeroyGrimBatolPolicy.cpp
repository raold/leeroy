// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "LeeroyGrimBatolPolicy.h"

#include <cmath>
#include <sstream>

namespace Leeroy::GrimBatol
{
namespace
{
constexpr double TwoPi = 6.283185307179586;

void Set(bool& flag, std::optional<bool> change)
{
    if (change)
        flag = *change;
}

void Take(UnitState& unit, UnitChange const& change)
{
    Set(unit.attackable, change.attackable);
    Set(unit.selectable, change.selectable);
    Set(unit.aggressive, change.aggressive);
    Set(unit.events, change.events);
}

// Unit::HealthBelowPctDamaged: below `pct` of its health once the whole hit lands.
bool BelowPctAfter(std::uint32_t health, std::uint32_t maxHealth, std::uint32_t damage, std::uint32_t pct)
{
    return static_cast<std::int64_t>(health) - static_cast<std::int64_t>(damage)
        < static_cast<std::int64_t>(static_cast<std::uint64_t>(maxHealth) * pct / 100);
}

// CPP's clamp: a hit that would kill stops at 1 health.
std::uint32_t Clamped(std::uint32_t health, std::uint32_t damage)
{
    if (damage >= health)
        return health > 0 ? health - 1 : 0;

    return damage;
}
}

std::optional<std::uint32_t> CatchRegionOfTrigger(std::uint32_t trigger)
{
    switch (trigger)
    {
        case 6023: // the four trenches' boxes
        case 6024:
        case 6025:
        case 6026:
        case 6676: // the sphere under the drake ledge
            return trigger;
        default:
            return std::nullopt;
    }
}

Point Landing(std::uint32_t region)
{
    switch (region)
    {
        case RegionTrench6023: // the bridge deck over each trench's middle, on the ring floor
            return Point{ -532.91f, -338.47f, 268.8f };
        case RegionTrench6024:
            return Point{ -628.53f, -363.99f, 268.8f };
        case RegionTrench6025:
            return Point{ -628.57f, -695.37f, 268.8f };
        case RegionTrench6026:
            return Point{ -533.22f, -721.93f, 268.8f };
        case RegionDrakeLedge: // CPP's own drop-off point for the drakes' riders
            return Point{ -452.23f, -357.59f, 269.0f };
        case RegionEastDrop: // Drahga's border, CPP's own walk target at the platform's edge
            return Point{ -402.139f, -668.642f, 266.121f };
        default:
            return Point{};
    }
}

bool Inside(Shape const& shape, float x, float y, float z)
{
    if (z < shape.zLow || z > shape.zHigh)
        return false;

    float const dx = x - shape.x;
    float const dy = y - shape.y;
    if (shape.kind == ShapeKind::Cylinder)
        return dx * dx + dy * dy <= shape.radius * shape.radius;

    double const rotation = TwoPi - static_cast<double>(shape.yaw);
    double const s = std::sin(rotation);
    double const c = std::cos(rotation);
    double const localX = dx * c - dy * s;
    double const localY = dy * c + dx * s;
    return std::fabs(localX) <= shape.halfLength && std::fabs(localY) <= shape.halfWidth;
}

CatchTables MapTables()
{
    return CatchTables{ CatchShapes, Islands };
}

std::optional<std::uint32_t> CatchRegionOfPoint(CatchTables const& tables, float x, float y, float z)
{
    for (RegionShape const& entry : tables.shapes)
        if (Inside(entry.shape, x, y, z))
            return entry.region;

    for (Island const& island : tables.islands)
        if (island.region && Inside(island.shape, x, y, z))
            return island.region;

    return std::nullopt;
}

std::optional<std::uint32_t> CatchRegionOfPoint(float x, float y, float z)
{
    return CatchRegionOfPoint(MapTables(), x, y, z);
}

bool OnListedIsland(CatchTables const& tables, float x, float y, float z)
{
    for (Island const& island : tables.islands)
        if (Inside(island.shape, x, y, z))
            return true;

    return false;
}

bool OnListedIsland(float x, float y, float z)
{
    return OnListedIsland(MapTables(), x, y, z);
}

bool Catchable(bool alive, bool ghost, bool gm)
{
    bool const unreleasedBody = !alive && !ghost;
    return (alive || unreleasedBody) && !ghost && !gm;
}

bool HangingOverTheVoid(HangRead const& read)
{
    if (!read.catchable || read.flying || read.teleporting || read.splineActive || read.gm)
        return false;

    if (read.stillMs < HangStillMs)
        return false;

    return read.groundZ <= InvalidHeight || read.z - read.groundZ >= HangHeight;
}

std::uint32_t StillClock::Seen(float x, float y, float z, std::uint32_t elapsedMs)
{
    if (!_from || std::fabs(x - _from->x) > StillMove || std::fabs(y - _from->y) > StillMove
        || std::fabs(z - _from->z) > StillMove)
    {
        _from = Point{ x, y, z };
        _stillMs = 0;
        return _stillMs;
    }

    _stillMs += elapsedMs;
    return _stillMs;
}

void LastGrounded::Seen(CatchTables const& tables, float x, float y, float z, float groundZ)
{
    if (z - groundZ >= GroundedHeight)
        return;

    if (CatchRegionOfPoint(tables, x, y, z) || OnListedIsland(tables, x, y, z))
        return;

    _spot = Point{ x, y, z };
}

void LastGrounded::Seen(float x, float y, float z, float groundZ)
{
    Seen(MapTables(), x, y, z, groundZ);
}

std::optional<Point> LastGrounded::Spot() const
{
    return _spot;
}

Point HangTarget(CatchTables const& tables, std::optional<Point> lastGrounded, float x, float y, float z)
{
    if (lastGrounded)
        return *lastGrounded;

    if (std::optional<std::uint32_t> region = CatchRegionOfPoint(tables, x, y, z))
        return Landing(*region);

    Point nearest = Landing(Regions.front());
    float nearestSq = -1.0f;
    for (std::uint32_t region : Regions)
    {
        Point const landing = Landing(region);
        float const dx = landing.x - x;
        float const dy = landing.y - y;
        float const distSq = dx * dx + dy * dy;
        if (nearestSq < 0.0f || distSq < nearestSq)
        {
            nearest = landing;
            nearestSq = distSq;
        }
    }

    return nearest;
}

Point HangTarget(std::optional<Point> lastGrounded, float x, float y, float z)
{
    return HangTarget(MapTables(), lastGrounded, x, y, z);
}

bool EggStaysDown(EncounterState erudax)
{
    return erudax == EncounterState::Done;
}

std::chrono::seconds EggDespawnRespawn(EncounterState erudax)
{
    switch (erudax)
    {
        case EncounterState::Fail:
            return EggFailRespawn;
        case EncounterState::Done:
            return EggDoneRespawn;
        default:
            return std::chrono::seconds(0);
    }
}

void EggQueue::Created(std::uint32_t spawnId, EncounterState erudax)
{
    if (EggStaysDown(erudax))
        _queued.push_back(spawnId);
}

std::vector<std::uint32_t> EggQueue::Due()
{
    std::vector<std::uint32_t> due;
    due.swap(_queued);
    return due;
}

std::string SaveString(BossStates const& states)
{
    std::string saved;
    for (char const* header = SaveHeader; *header != '\0'; ++header)
    {
        saved += *header;
        saved += ' ';
    }

    for (EncounterState state : states)
    {
        saved += std::to_string(static_cast<unsigned>(state));
        saved += ' ';
    }

    return saved;
}

std::optional<BossStates> LoadBossStates(std::string_view saved)
{
    std::istringstream in{ std::string(saved) };
    for (char const* header = SaveHeader; *header != '\0'; ++header)
    {
        char got = 0;
        in >> got;
        if (got != *header)
            return std::nullopt;
    }

    // In progress, failing and special read as not started (InstanceScript::ReadSaveDataBossStates), and so does any
    // number that is no state: only a kill survives a restart.
    BossStates states{};
    for (EncounterState& state : states)
    {
        std::uint32_t value = 0;
        if (!(in >> value))
            return std::nullopt;

        state = value == static_cast<std::uint32_t>(EncounterState::Done) ? EncounterState::Done
            : EncounterState::NotStarted;
    }

    return states;
}

bool SummonCorruptor(EncounterState erudax)
{
    return erudax == EncounterState::InProgress;
}

std::string_view CastsEdgeName(CastsEdge edge)
{
    switch (edge)
    {
        case CastsEdge::Land:
            return "land";
        case CastsEdge::Flee:
            return "flee";
        case CastsEdge::Lost:
            return "lost";
    }

    return "unknown";
}

bool DrahgaSelectable(Phase phase)
{
    return phase != Phase::Two;
}

Step PhaseTwoEdge()
{
    Step step;
    step.phase = Phase::Two;
    step.summonValiona = true;
    step.valiona.attackable = false;
    step.valiona.selectable = true;
    step.valiona.aggressive = false;
    step.valiona.events = false;
    step.landed = false;
    step.posOne = false;
    step.pulse = false;
    step.drahga.selectable = false;
    step.drahga.aggressive = false;
    step.drahga.events = false;
    step.drahga.stopAttackers = true;
    step.drahga.dropPlayerAuras = true;
    step.twilightProtection = true;
    step.follow = false;
    return step;
}

Step PosOneSteps()
{
    Step step;
    step.valiona.attackable = true;
    step.valiona.zonePull = true;
    step.pulse = true;
    step.posOne = true;
    return step;
}

Step LandingSteps()
{
    Step step;
    step.landed = true;
    step.valiona.aggressive = true;
    step.valiona.zonePull = true;
    step.valiona.events = true;
    step.drahga.events = true;
    step.follow = true;
    step.castsEdge = CastsEdge::Land;
    return step;
}

Step ForcedLandingSteps(bool posOneRun)
{
    Step step = LandingSteps();
    step.teleportToLanding = true;
    if (!posOneRun)
    {
        step.valiona.attackable = true;
        step.pulse = true;
        step.posOne = true;
    }

    return step;
}

Step FleeEdge()
{
    Step step;
    step.phase = Phase::Three;
    step.valiona.selectable = false;
    step.valiona.aggressive = false;
    step.valiona.events = false;
    step.valiona.stopAttackers = true;
    step.valiona.dropPlayerAuras = true;
    step.pulse = false;
    step.landed = false;
    step.drahga.selectable = true;
    step.drahga.aggressive = true;
    step.drahga.events = true;
    step.twilightProtection = false;
    step.follow = false;
    step.castsEdge = CastsEdge::Flee;
    return step;
}

Step LostEdge()
{
    Step step;
    step.phase = Phase::Three;
    step.pulse = false;
    step.drahga.selectable = true;
    step.drahga.aggressive = true;
    step.drahga.events = true;
    step.twilightProtection = false;
    step.follow = false;
    step.castsEdge = CastsEdge::Lost;
    return step;
}

void Apply(PairState& state, Step const& step)
{
    if (step.phase)
        state.phase = *step.phase;

    if (step.summonValiona)
        state.valionaSummoned = true;

    Take(state.drahga, step.drahga);
    Take(state.valiona, step.valiona);
    Set(state.twilightProtection, step.twilightProtection);
    Set(state.follow, step.follow);
    Set(state.pulse, step.pulse);
    Set(state.landed, step.landed);
    Set(state.posOne, step.posOne);
}

std::optional<CastsEdge> DrahgaCastsOn(PairState const& before, Step const& step)
{
    if (step.castsEdge && step.drahga.events.value_or(false) && !before.drahga.events)
        return step.castsEdge;

    return std::nullopt;
}

PhaseTwoOutcome PhaseTwoExit(PhaseTwoEvent event)
{
    switch (event)
    {
        case PhaseTwoEvent::Flee:
        case PhaseTwoEvent::Gone:
            return PhaseTwoOutcome::PhaseThree;
        case PhaseTwoEvent::Evade:
            return PhaseTwoOutcome::EncounterFail;
        default:
            return PhaseTwoOutcome::Stays;
    }
}

bool ValionaLost(Phase phase, bool valionaInWorld)
{
    return phase == Phase::Two && !valionaInWorld;
}

bool WalkFailSafeDue(bool arrived, std::chrono::milliseconds sinceSummon)
{
    return !arrived && sinceSummon >= WalkFailSafe;
}

bool ForcedLandingDue(bool landed, std::chrono::milliseconds sinceArrival)
{
    return !landed && sinceArrival >= ForcedLandingAfter;
}

bool ValionaEvadePullsFirst(ValionaEvadeRead const& read)
{
    return read.threatListEmpty && read.livingMemberInReach;
}

bool ValionaEvadeHeld(ValionaEvadeRead const& read, bool pullEngaged)
{
    return ValionaEvadePullsFirst(read) && pullEngaged;
}

Hit DrahgaHit(Phase phase, std::uint32_t health, std::uint32_t maxHealth, std::uint32_t damage)
{
    Hit hit;
    hit.edge = phase == Phase::One && BelowPctAfter(health, maxHealth, damage, DrahgaPhaseTwoPct);
    Phase const after = hit.edge ? Phase::Two : phase;
    hit.damage = after == Phase::Three ? damage : Clamped(health, damage);
    return hit;
}

Hit ValionaHit(bool fled, std::uint32_t health, std::uint32_t maxHealth, std::uint32_t damage)
{
    Hit hit;
    hit.edge = !fled && BelowPctAfter(health, maxHealth, damage, ValionaFleePct);
    hit.damage = Clamped(health, damage);
    return hit;
}

StunCall ImpaleStun(ImpaleMoment moment, bool impaleUp)
{
    switch (moment)
    {
        case ImpaleMoment::AuraApplied:
            return StunCall::Stun;
        case ImpaleMoment::AuraRemoved:
            return StunCall::Release;
        case ImpaleMoment::ThrongusUpdate:
            return impaleUp ? StunCall::Stun : StunCall::None;
    }

    return StunCall::None;
}
}
