// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "LeeroyTottPolicy.h"

#include <algorithm>
#include <array>
#include <cmath>

namespace Leeroy::Tott
{
namespace
{
constexpr std::uint32_t TottMap = 643;
constexpr std::uint32_t Sentries = 4;
constexpr std::uint32_t EnslaveMs = 20000;
constexpr std::uint32_t MagicSchools = 126; // every school but physical
constexpr float PlayerReach = 1.5f;

bool Free(Member const& member)
{
    return member.alive && !member.charmed;
}

std::string_view NameOf(EnslaveEnd why)
{
    switch (why)
    {
        case EnslaveEnd::None: return "none";
        case EnslaveEnd::Half: return "half";
        case EnslaveEnd::Timer: return "timer";
        case EnslaveEnd::Died: return "died";
        case EnslaveEnd::Left: return "left";
        case EnslaveEnd::CharmGone: return "charm_gone";
        case EnslaveEnd::GhurshaDead: return "ghursha_dead";
        case EnslaveEnd::Reset: return "reset";
    }

    return "none";
}

// 49.873 as "49.87".
std::string Percent(float percent)
{
    long const hundredths = std::lround(percent * 100.0f);
    std::string const rest = std::to_string(hundredths % 100);
    return std::to_string(hundredths / 100) + (rest.size() < 2 ? ".0" : ".") + rest;
}
}

std::string EncounterLine(std::string_view boss, std::string_view event, std::uint32_t ms, unsigned alive,
    unsigned deaths)
{
    std::string line = "tott_encounter boss=";
    line += boss;
    line += " event=";
    line += event;
    line += " ms=" + std::to_string(ms);
    line += " alive=" + std::to_string(alive);
    line += " deaths=" + std::to_string(deaths);
    return line;
}

Progress ProgressOf(std::uint32_t saved)
{
    return saved <= static_cast<std::uint32_t>(Progress::NeptulonIntro) ? static_cast<Progress>(saved) : Progress::None;
}

bool ProgressMayMove(Progress from, Progress to)
{
    if (to == Progress::UlthokArrived)
        return from == Progress::DefenseSystem;

    return from < to;
}

bool CanSummonUlthok(bool nazjarDone, Progress progress)
{
    return nazjarDone && ProgressMayMove(progress, Progress::UlthokArrived);
}

std::uint32_t SentryDied(std::uint32_t dead)
{
    return dead < Sentries ? dead + 1 : Sentries;
}

bool DoorFourOpen(std::uint32_t sentriesDead)
{
    return sentriesDead >= Sentries;
}

Layout Restart(Progress progress, bool nazjarDone, bool ulthokDone, bool ozumatDone, std::uint32_t sentriesDead)
{
    Layout layout;
    layout.defenseUsable = nazjarDone && progress < Progress::DefenseSystem;
    layout.corridorOpen = progress >= Progress::DefenseSystem;
    layout.coralBroken = progress >= Progress::UlthokArrived;
    layout.ulthokAtHome = progress >= Progress::UlthokArrived && !ulthokDone;
    layout.doorFourOpen = ozumatDone || DoorFourOpen(sentriesDead);
    layout.wingSpawned = !layout.doorFourOpen;
    return layout;
}

std::uint32_t NazjarShieldAt(std::uint32_t done)
{
    switch (done)
    {
        case 0:
            return 60;
        case 1:
            return 30;
        default:
            return 0;
    }
}

bool NazjarMayDie(std::uint32_t shieldsDone, bool shielded)
{
    return shieldsDone >= 2 && !shielded;
}

std::uint32_t CappedDamage(std::uint32_t health, std::uint32_t keep, std::uint32_t damage)
{
    if (health <= keep)
        return 0;

    return std::min(damage, health - keep);
}

std::uint32_t ErunakFloor(std::uint32_t maxHealth)
{
    return maxHealth / 2 + maxHealth % 2;
}

bool ErunakReleased(std::uint32_t health, std::uint32_t maxHealth)
{
    return health <= ErunakFloor(maxHealth);
}

std::vector<std::size_t> SqueezeCandidates(std::vector<Member> const& members)
{
    std::vector<std::size_t> candidates;
    for (std::size_t i = 0; i < members.size(); ++i)
        if (members[i].engaged && !members[i].tank && Free(members[i]))
            candidates.push_back(i);
    return candidates;
}

std::vector<std::size_t> EnslaveCandidates(std::vector<Member> const& members)
{
    std::size_t freeMembers = 0;
    for (Member const& member : members)
        if (Free(member))
            ++freeMembers;

    if (freeMembers < 2)
        return {};

    return SqueezeCandidates(members);
}

bool EnslaveEnds(std::uint32_t elapsedMs, float healthPct)
{
    return elapsedMs >= EnslaveMs || healthPct <= 50.0f;
}

EnslaveEnd EnslaveEndOf(std::uint32_t elapsedMs, Held const& member)
{
    if (!member.here)
        return EnslaveEnd::Left;
    if (!member.alive)
        return EnslaveEnd::Died;
    if (!member.charmed)
        return EnslaveEnd::CharmGone;
    if (!EnslaveEnds(elapsedMs, member.healthPct))
        return EnslaveEnd::None;

    return elapsedMs >= EnslaveMs ? EnslaveEnd::Timer : EnslaveEnd::Half;
}

std::string EnslaveLine(std::uint32_t player, float healthPct)
{
    return "tott_enslave player=" + std::to_string(player) + " hp=" + Percent(healthPct);
}

std::string EnslaveEndLine(std::uint32_t player, std::uint32_t ms, Held const& member, EnslaveEnd why)
{
    std::string line = "tott_enslave_end player=" + std::to_string(player);
    line += " ms=" + std::to_string(ms);
    line += " hp=" + (member.here ? Percent(member.healthPct) : std::string("-"));
    line += " why=";
    line += NameOf(why);
    return line;
}

std::uint32_t AbsorbMagicHeal(std::uint32_t damage, std::uint32_t schoolMask)
{
    return (schoolMask & MagicSchools) ? damage : 0;
}

bool OzumatBeaten(std::uint32_t health, std::uint32_t damage)
{
    return damage >= health;
}

bool OzumatFails(bool neptulonAlive, unsigned livingPlayers)
{
    return !neptulonAlive || livingPlayers == 0;
}

BlightPulse BlightPulseOn(bool marked, bool own, std::uint32_t sinceMs)
{
    if (!marked || own)
        return BlightPulse::Marks;

    // A busy world's pulses come late, so one that is a little late is not missing yet.
    return sinceMs > BlightPulseMs * 3 / 2 ? BlightPulse::TakesOver : BlightPulse::LeavesOut;
}

float Distance(Point a, Point b)
{
    return std::sqrt((a.x - b.x) * (a.x - b.x) + (a.y - b.y) * (a.y - b.y) + (a.z - b.z) * (a.z - b.z));
}

float MeleeRangeTo(float reach)
{
    return reach + PlayerReach + 4.0f / 3.0f;
}

std::vector<std::uint32_t> const& PlayerAuras(std::uint32_t boss)
{
    static std::array<std::vector<std::uint32_t>, 4> const auras = {
        std::vector<std::uint32_t>{ 80564, 75992 },        // Naz'jar: Fungal Spores, the witches' Lightning Surge
        std::vector<std::uint32_t>{ 76026, 76094 },        // Ulthok: Squeeze, Curse of Fatigue
        std::vector<std::uint32_t>{ 76207, 76213, 76230 }, // Ghur'sha: Enslave, its strength, Mind Fog
        std::vector<std::uint32_t>{ 76155, 83561, 83608 }  // Ozumat: Tidal Surge, both Blights
    };
    static std::vector<std::uint32_t> const none;
    return boss < auras.size() ? auras[boss] : none;
}

std::vector<std::uint32_t> const& EnslaveAuras()
{
    static std::vector<std::uint32_t> const auras = { 76207, 76213 };
    return auras;
}

bool EnslaveLeftTheFight(std::uint32_t mapId)
{
    return mapId != TottMap;
}
}
