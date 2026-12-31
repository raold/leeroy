// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "LeeroyTjsPolicy.h"

#include <algorithm>
#include <array>
#include <cmath>

namespace Leeroy::TjsPolicy
{
namespace
{
// Finding 11's bands around the measured floors.
constexpr float WadingLow = 173.95f;
constexpr float WadingHigh = 174.45f;
constexpr float LowerLow = 170.00f;
constexpr float LowerHigh = 170.50f;
constexpr float WadingFront = 20.0f;
constexpr float WadingBehind = 14.0f;
constexpr float LowerReach = 30.0f;
constexpr std::uint32_t ZaoAfterShas = 5;
// The core's encounter states before a story: not started, or failed.
constexpr std::uint32_t LoreNotStarted = 0;
constexpr std::uint32_t LoreFailed = 2;

// The four fountain feet on the wading floor, each 8 yd from its trigger toward the room's centre (Task 4's navcheck).
constexpr std::array<Point, 4> Feet = { {
    { 1030.78f, -2566.83f, 174.17f },
    { 1055.74f, -2574.84f, 174.17f },
    { 1029.37f, -2548.76f, 174.21f },
    { 1067.23f, -2561.13f, 174.15f },
} };
}

std::string EncounterLine(std::string_view boss, std::string_view event, std::uint32_t ms, unsigned alive,
    unsigned deaths, std::string_view reason)
{
    std::string line = "tjs_encounter boss=";
    line += boss;
    line += " event=";
    line += event;
    line += " ms=" + std::to_string(ms);
    line += " alive=" + std::to_string(alive);
    line += " deaths=" + std::to_string(deaths);
    if (!reason.empty())
    {
        line += " reason=";
        line += reason;
    }

    return line;
}

std::string EngagedLine(std::string_view boss, bool player, bool playersOwn, std::uint32_t entry)
{
    std::string line = "tjs_engaged boss=";
    line += boss;
    line += player ? " by=player" : playersOwn ? " by=pet" : " by=creature";
    line += " entry=" + std::to_string(entry);
    return line;
}

bool WarriorLeaves(bool alive, bool leaving)
{
    return alive && !leaving;
}

bool BurstAgain(bool alive, bool engaged, bool beaten, bool washing)
{
    return alive && engaged && !beaten && !washing;
}

bool LiuDue(std::uint32_t courtyardKills)
{
    return courtyardKills >= LiuAfterKills;
}

bool ResummonLiu(bool liuSummoned, bool liuDone)
{
    return liuSummoned && !liuDone;
}

bool TwinDoorOpen(bool mariDone, bool loreDone, bool liuInProgress)
{
    return mariDone && loreDone && !liuInProgress;
}

bool ExitsOpen(bool mariDone, bool loreDone)
{
    return mariDone && loreDone;
}

bool ShaDoorOpen(bool liuDone, bool shaInProgress)
{
    return liuDone && !shaInProgress;
}

bool MariDoorOpen(bool mariInProgress)
{
    return !mariInProgress;
}

bool IsWipe(unsigned livingNonGmPlayers)
{
    return livingNonGmPlayers == 0;
}

Variant PickVariant(std::uint32_t roll, std::uint32_t forced)
{
    if (forced == static_cast<std::uint32_t>(ForcedVariant::Suns))
        return Variant::Suns;
    if (forced == static_cast<std::uint32_t>(ForcedVariant::Trial))
        return Variant::Trial;
    return roll == 0 ? Variant::Suns : Variant::Trial;
}

std::uint32_t ToldVariant(Variant variant)
{
    return static_cast<std::uint32_t>(variant == Variant::Suns ? ForcedVariant::Suns : ForcedVariant::Trial);
}

std::pair<float, float> Ahead(float x, float y, float o, float d)
{
    return { x + d * std::cos(o), y + d * std::sin(o) };
}

float HydroFacing(std::uint32_t phase)
{
    switch (static_cast<HydroPhase>(phase))
    {
        case HydroPhase::Left:
            return 5.25f;
        case HydroPhase::Right:
            return 3.55f;
        default:
            return 1.23f;
    }
}

HydroPhase NextHydroPhase(std::uint32_t phase)
{
    switch (static_cast<HydroPhase>(phase))
    {
        case HydroPhase::Left:
            return HydroPhase::Right;
        case HydroPhase::Right:
            return HydroPhase::Bottom;
        default:
            return HydroPhase::Left;
    }
}

std::uint64_t Killer(std::uint64_t lootRecipient, std::vector<std::uint64_t> const& livingMembers)
{
    if (lootRecipient && std::find(livingMembers.begin(), livingMembers.end(), lootRecipient) != livingMembers.end())
        return lootRecipient;
    return livingMembers.empty() ? 0 : livingMembers.front();
}

std::uint32_t FigmentCount(std::vector<bool> const& membersAlive)
{
    return static_cast<std::uint32_t>(std::count(membersAlive.begin(), membersAlive.end(), true));
}

void BoundsWave::Begin(std::uint32_t figmentsMade)
{
    ++current;
    made = figmentsMade;
    dead = 0;
    open = true;
    up = false;
}

bool BoundsWave::AuraUp()
{
    up = open;
    return EndsNow();
}

bool BoundsWave::FigmentDied(std::uint32_t generation)
{
    if (!open || generation != current)
        return false;

    ++dead;
    return EndsNow();
}

bool BoundsWave::AuraGone()
{
    bool const wasUp = up;
    Clear();
    return wasUp;
}

void BoundsWave::Clear()
{
    open = false;
    up = false;
}

bool BoundsWave::EndsNow()
{
    if (!up || !made || dead < made)
        return false;

    Clear();
    return true;
}

std::uint32_t BoundsWave::Generation() const
{
    return current;
}

bool OutOfPool(float z)
{
    return z > WadingHigh;
}

bool InWadingPool(float z, float distance, bool inFrontArc)
{
    return distance < (inFrontArc ? WadingFront : WadingBehind) && z > WadingLow && z < WadingHigh;
}

bool InLowerPool(float z, float distance)
{
    return distance < LowerReach && z > LowerLow && z < LowerHigh;
}

Point WaterFoot(float x, float y)
{
    auto const distance = [x, y](Point const& p) { return (p.x - x) * (p.x - x) + (p.y - y) * (p.y - y); };
    return *std::min_element(Feet.begin(), Feet.end(),
        [&distance](Point const& a, Point const& b) { return distance(a) < distance(b); });
}

bool ScrollComesBack(bool scrollDead, std::uint32_t loreState)
{
    return scrollDead && (loreState == LoreNotStarted || loreState == LoreFailed);
}

std::string ScrollBackLine(ScrollBack path)
{
    return std::string("tjs_scroll_back path=") + (path == ScrollBack::SpawnId ? "spawn_id"
        : path == ScrollBack::Object ? "object" : "none");
}

bool ZaoCorruptsAt(std::uint32_t sunsDefeated)
{
    return sunsDefeated == ZaoAfterShas;
}

std::uint32_t TrialLootHolder(std::uint32_t firstDeadEntry)
{
    if (firstDeadEntry == StrifeEntry)
        return PerilEntry;
    if (firstDeadEntry == PerilEntry)
        return StrifeEntry;
    return 0;
}

std::vector<std::uint32_t> const& PlayerAuras(std::uint32_t boss)
{
    static std::array<std::vector<std::uint32_t>, 4> const auras = {
        std::vector<std::uint32_t>{ 106653, 115167, 128437 }, // Mari: Sha Residue, Corrupted Waters, Dry
        std::vector<std::uint32_t>{},                         // Lorewalker: none reaches a player
        std::vector<std::uint32_t>{ 106823, 106841 },         // Liu: both Serpent Strikes
        std::vector<std::uint32_t>{ 106113, 106290 }          // the Sha: Touch of Nothingness, Draw Doubt
    };
    static std::vector<std::uint32_t> const none;
    return boss < auras.size() ? auras[boss] : none;
}

std::vector<std::uint32_t> const& DoneBuffs()
{
    static std::vector<std::uint32_t> const buffs = { 122714, 121483, 118714 };
    return buffs;
}
}
