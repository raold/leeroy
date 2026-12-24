// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "LeeroyVortexPinnaclePolicy.h"
#include "../Dungeons/VortexPinnacle/VortexPinnacle.h"

#include <cmath>
#include <sstream>

namespace Leeroy::VortexPinnacle
{
namespace
{
// A fall catch's box as AreaTrigger.dbc gives it, and the island it lies under.
struct CatchBox
{
    std::uint32_t trigger;
    Island island;
    float x, y, z, length, width, height, orientation;
};

constexpr std::array<CatchBox, 7> CatchBoxes = { {
    { 6477, Island::Entrance, -548.262f, -65.316f, 515.0f, 650.0f, 550.0f, 200.0f, 0.2036f },
    { 6651, Island::Altairus, -945.635f, -165.389f, 640.0f, 275.0f, 275.0f, 40.0f, 5.539f },
    { 6652, Island::Altairus, -1179.78f, 41.83f, 676.0f, 500.0f, 375.0f, 30.0f, 5.539f },
    { 6660, Island::Asaad, -1122.7f, 498.941f, 617.0f, 280.0f, 300.0f, 30.0f, 5.539f },
    { 6661, Island::Asaad, -929.373f, 619.988f, 682.0f, 280.0f, 275.0f, 30.0f, 5.539f },
    { 6663, Island::Asaad, -726.688f, 469.625f, 628.0f, 300.0f, 300.0f, 30.0f, 5.539f },
    { 6667, Island::Asaad, -1000.0f, 395.0f, 643.5f, 80.0f, 160.0f, 20.0f, 5.539f },
} };

// The portal's arrival (area trigger 6612) and the two slipstream landings, as TDB's spell_target_position has them.
constexpr Point Arrival = { -337.627f, 15.3073f, 626.979f, 3.89208f };
constexpr Point LandingB = { -906.08f, -176.514f, 664.505f, 2.86234f };    // 89499, L1
constexpr Point LandingC = { -1193.67f, 472.835f, 634.865f, 0.506145f };   // 89501, L2
constexpr Point SpotA = { -361.017f, -6.35938f, 632.781f, 0.0f };          // 89526, CPP's EntranceTeleportPos

constexpr double TwoPi = 6.283185307179586;
constexpr float HangAbove = 10.0f;
constexpr std::uint32_t HangStillMs = 2000;

// Position::IsWithinBox with Player::IsInAreaTriggerRadius's half-extents, in the core's own types.
bool WithinBox(CatchBox const& box, float x, float y, float z)
{
    double const rotation = TwoPi - box.orientation;
    double const sinVal = std::sin(rotation);
    double const cosVal = std::cos(rotation);
    float const boxDistX = x - box.x;
    float const boxDistY = y - box.y;
    float const rotX = float(box.x + boxDistX * cosVal - boxDistY * sinVal);
    float const rotY = float(box.y + boxDistY * cosVal + boxDistX * sinVal);
    return std::fabs(rotX - box.x) <= box.length / 2 && std::fabs(rotY - box.y) <= box.width / 2
        && std::fabs(z - box.z) <= box.height / 2;
}

float Cross(IslandHull const& o, IslandHull const& a, float x, float y)
{
    return (a.x - o.x) * (y - o.y) - (a.y - o.y) * (x - o.x);
}

// Inside the counter-clockwise hull or on its edge, as test_portal_room.py's in_hull; an empty hull holds nothing.
bool InHull(IslandHull const* hull, std::size_t size, float x, float y)
{
    if (size == 0)
        return false;

    for (std::size_t i = 0; i < size; ++i)
        if (Cross(hull[i], hull[(i + 1) % size], x, y) < 0.0f)
            return false;

    return true;
}
}

std::string EncounterLine(std::string_view boss, std::string_view event, std::uint32_t ms, unsigned alive,
    unsigned deaths)
{
    std::string line = "vp_encounter boss=";
    line += boss;
    line += " event=";
    line += event;
    line += " ms=" + std::to_string(ms);
    line += " alive=" + std::to_string(alive);
    line += " deaths=" + std::to_string(deaths);
    return line;
}

std::optional<Island> IslandOfCatchTrigger(std::uint32_t trigger)
{
    for (CatchBox const& box : CatchBoxes)
        if (box.trigger == trigger)
            return box.island;

    return std::nullopt;
}

std::optional<Island> IslandOfCatchBox(float x, float y, float z)
{
    for (CatchBox const& box : CatchBoxes)
        if (WithinBox(box, x, y, z))
            return box.island;

    return std::nullopt;
}

std::optional<Island> IslandOfGround(float x, float y)
{
    if (InHull(HullEntrance.data(), HullEntrance.size(), x, y))
        return Island::Entrance;
    if (InHull(HullAltairus.data(), HullAltairus.size(), x, y))
        return Island::Altairus;
    if (InHull(HullAsaad.data(), HullAsaad.size(), x, y))
        return Island::Asaad;

    return std::nullopt;
}

Island CatchIsland(std::optional<Island> box, std::optional<Island> lastGrounded)
{
    if (box)
        return *box;

    return lastGrounded.value_or(Island::Entrance);
}

Point CatchSpot(Island island)
{
    switch (island)
    {
        case Island::Altairus:
            return LandingB;
        case Island::Asaad:
            return LandingC;
        default:
            return SpotA;
    }
}

Island LandingIsland(Island island, BossStates const& states)
{
    switch (island)
    {
        case Island::Altairus:
            return states.ertanDone ? island : Island::Entrance;
        case Island::Asaad:
            return states.altairusDone ? island : Island::Entrance;
        default:
            return Island::Entrance;
    }
}

Point CatchLanding(Island island, BossStates const& states)
{
    return CatchSpot(LandingIsland(island, states));
}

bool HangingOverTheVoid(HangRead const& read)
{
    if (!read.alive || read.flying || read.teleporting || read.splineActive || read.gm || read.stillMs < HangStillMs)
        return false;

    return read.groundZ <= InvalidHeight || read.z - read.groundZ >= HangAbove;
}

bool LightningBlastOnRemoval(BlastRead const& read)
{
    return read.removeModeDefault && read.altairusInCombat && !read.altairusEvading && read.stalkerAlive
        && read.targetAlive && !read.targetTeleporting && !read.targetWithinSafeArea
        && read.msSinceCaught >= CaughtSparesMs;
}

std::optional<Point> RelocateOnEnter(std::optional<Island> island, BossStates const& states)
{
    if (island && LandingIsland(*island, states) != *island)
        return Arrival;

    return std::nullopt;
}

std::optional<Point> SlipstreamArrival(std::uint32_t trigger, BossStates const& states)
{
    switch (trigger)
    {
        case 30004:
        case 30007:
            return states.ertanDone ? std::optional<Point>(LandingB) : std::nullopt;
        case 30005:
        case 30008:
            return states.altairusDone ? std::optional<Point>(LandingC) : std::nullopt;
        case 30006:
            return states.asaadDone ? std::optional<Point>(Arrival) : std::nullopt;
        default:
            return std::nullopt;
    }
}

std::uint32_t TrashGroup(std::uint32_t boss)
{
    return boss < TrashGroups.size() ? TrashGroups[boss] : 0;
}

bool TrashGroupSpawns(Encounter state)
{
    return state != Encounter::Done;
}

GalePhase GaleTick(GaleCounter& counter)
{
    if (counter.quietTicks > 0)
    {
        --counter.quietTicks;
        return GalePhase::Quiet;
    }

    if (counter.weakTicks > 0)
    {
        --counter.weakTicks;
        return GalePhase::Weak;
    }

    return GalePhase::Strong;
}

void GaleHit(GaleCounter& counter, std::uint32_t nowMs)
{
    if (counter.lastHitMs && nowMs - *counter.lastHitMs < GaleHitCooldownMs)
        return;

    counter.lastHitMs = nowMs;
    counter.quietTicks = GaleQuietTicks;
    counter.weakTicks = GaleWeakTicks;
}

std::optional<Encounters> ParseSave(std::string_view text)
{
    std::istringstream in{std::string(text)};
    for (char const* header = SaveHeader; *header; ++header)
    {
        char read = 0;
        if (!(in >> read) || read != *header)
            return std::nullopt;
    }

    Encounters states{};
    for (Encounter& state : states)
    {
        std::uint32_t read = 0;
        if (!(in >> read))
            return std::nullopt;

        if (read == unsigned(Encounter::InProgress) || read == unsigned(Encounter::Fail)
            || read == unsigned(Encounter::Special))
            read = unsigned(Encounter::NotStarted);

        state = read < unsigned(Encounter::ToBeDecided) ? Encounter(read) : Encounter::ToBeDecided;
    }

    return states;
}

std::vector<std::uint32_t> const& PlayerAuras(std::uint32_t boss)
{
    static std::vector<std::uint32_t> const ertan = { 86292 };  // Cyclone Shield, his vortices' slow
    static std::vector<std::uint32_t> const altairus = { 88282, 88286 };  // Upwind, Downwind
    static std::vector<std::uint32_t> const asaad = { 87474 };  // the Grounding Field's
    static std::vector<std::uint32_t> const none;
    switch (boss)
    {
        case DATA_GRAND_VIZIER_ERTAN:
            return ertan;
        case DATA_ALTAIRUS:
            return altairus;
        case DATA_ASAAD:
            return asaad;
        default:
            return none;
    }
}

bool Downwind(float windFacing, float memberFacing)
{
    constexpr float Pi = 3.14159265f;
    float apart = std::fmod(std::fabs(windFacing - memberFacing), 2 * Pi);
    if (apart > Pi)
        apart = 2 * Pi - apart;
    return apart <= Pi / 2;
}
}
