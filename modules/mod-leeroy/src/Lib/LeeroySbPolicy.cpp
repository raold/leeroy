/*
* This file is part of the Pandaria 5.4.8 Project. See THANKS file for Copyright information
*
* This program is free software; you can redistribute it and/or modify it
* under the terms of the GNU General Public License as published by the
* Free Software Foundation; either version 2 of the License, or (at your
* option) any later version.
*
* This program is distributed in the hope that it will be useful, but WITHOUT
* ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or
* FITNESS FOR A PARTICULAR PURPOSE. See the GNU General Public License for
* more details.
*
* You should have received a copy of the GNU General Public License along
* with this program. If not, see <http://www.gnu.org/licenses/>.
*/

// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
// Modified 2026-12 for leeroy from alexkulya/pandaria_5.4.8 e6b18fd2: the points and rules of instance_stormstout_brewery.cpp, stormstout_brewery.h, boss_ook_ook.cpp, boss_hoptallus.cpp and boss_yanzhu_the_uncasked.cpp.
// The THANKS file above is THANKS.md of alexkulya/pandaria_5.4.8 at e6b18fd2.

#include "LeeroySbPolicy.h"

#include <algorithm>
#include <cmath>
#include <sstream>
#include <string>

namespace Leeroy::Sb
{
namespace
{
constexpr float Pi = 3.14159265358979f;

Spot Around(Spot const& centre, float angle, float yards)
{
    return Spot{ centre.x + yards * std::cos(angle), centre.y + yards * std::sin(angle) };
}
}

std::optional<Saved> ParseSave(std::string_view text)
{
    std::istringstream in{std::string(text)};
    for (char const* header = SaveHeader; *header; ++header)
    {
        char read = 0;
        if (!(in >> read) || read != *header)
            return std::nullopt;
    }

    Saved saved;
    for (Encounter& state : saved.states)
    {
        std::uint32_t read = 0;
        if (!(in >> read))
            return std::nullopt;

        if (read == unsigned(Encounter::InProgress) || read == unsigned(Encounter::Fail)
            || read == unsigned(Encounter::Special))
            read = unsigned(Encounter::NotStarted);

        state = read < unsigned(Encounter::ToBeDecided) ? Encounter(read) : Encounter::ToBeDecided;
    }

    if (!(in >> saved.slain >> saved.waves >> saved.intro))
        return std::nullopt;

    return saved;
}

bool IsCountedHozen(std::uint32_t entry)
{
    switch (entry)
    {
        case 57097:  // Hozen Party Animal
        case 59684:  // Hozen Party Animal
        case 56927:  // Hozen Party Animal
        case 56862:  // Drunken Hozen Brawler
        case 56863:  // Sleepy Hozen Brawler
        case 56924:  // Inflamed Hozen Brawler
        case 59605:  // Sodden Hozen Brawler
            return true;
        default:
            return false;
    }
}

bool HozenGateOpen(std::uint32_t slain)
{
    return slain >= kHozenGate;
}

OokPlace OokOnAppear(std::uint32_t slain, Encounter ook)
{
    if (ook == Encounter::Done)
        return OokPlace::Dead;
    return HozenGateOpen(slain) ? OokPlace::Floor : OokPlace::Balcony;
}

HoptallusPlace HoptallusOnAppear(bool introDone, Encounter hoptallus)
{
    if (hoptallus == Encounter::Done)
        return HoptallusPlace::Dead;
    return introDone ? HoptallusPlace::Landing : HoptallusPlace::Keg;
}

YanZhuState YanZhuOnAppear(std::uint8_t wavesDone, Encounter yanZhu)
{
    if (yanZhu == Encounter::Done)
        return YanZhuState::Dead;
    return wavesDone >= kGaoWaves ? YanZhuState::Attackable : YanZhuState::Inert;
}

Wave GaoWave(std::uint8_t wave)
{
    switch (wave)
    {
        case 0:
            return Wave{ 59520, 4 };  // Fizzy Brew Alemental
        case 1:
            return Wave{ 59521, 9 };  // Bubbling Brew Alemental
        case 2:
            return Wave{ 59518, 2 };  // Bloated Brew Alemental
        default:
            return Wave{ 0, 0 };
    }
}

GaoStep GaoNext(std::uint8_t wavesDone, std::uint8_t survivorsAlive, bool startFires)
{
    if (wavesDone >= kGaoWaves)
        return GaoStep::Done;
    if (!startFires)
        return GaoStep::Wait;
    return survivorsAlive ? GaoStep::FightSurvivors : GaoStep::Summon;
}

bool HazardsLive(Encounter boss)
{
    return boss == Encounter::InProgress;
}

bool InRegion(Region const& region, float x, float y, float z)
{
    if (z < region.minZ || z > region.maxZ)
        return false;
    if (region.shape == Shape::Cylinder)
        return std::hypot(x - region.x0, y - region.y0) <= region.x1;
    return x >= region.x0 && x <= region.x1 && y >= region.y0 && y <= region.y1;
}

bool AnyDown(std::span<Who const> mapPlayers)
{
    for (Who const& who : mapPlayers)
        if (!who.partyAllAlive || (!who.gm && (!who.alive || who.spirit)))
            return true;
    return false;
}

std::uint32_t AllAliveNext(std::uint32_t allAliveS, bool anyDown)
{
    return anyDown ? 0 : (std::min)(allAliveS + 1, kStartGraceS + 1);
}

bool StartFires(Region const& region, std::span<Who const> mapPlayers, std::uint32_t allAliveS)
{
    if (allAliveS <= kStartGraceS || AnyDown(mapPlayers))
        return false;
    for (Who const& who : mapPlayers)
        if (CountsForRoom(who) && InRegion(region, who.x, who.y, who.z))
            return true;
    return false;
}

bool CountsForRoom(Who const& who)
{
    return !who.gm && who.alive && !who.spirit;
}

bool RoomPollDue(RoomWatch& watch, std::uint32_t diffMs)
{
    watch.sinceMs += diffMs;
    if (watch.sinceMs < kRoomPollMs)
        return false;

    watch.sinceMs %= kRoomPollMs;
    return true;
}

bool RoomEmptyNext(RoomWatch& watch, bool livingMemberInside)
{
    if (livingMemberInside)
    {
        watch.emptyS = 0;
        return false;
    }
    if (watch.emptyS < kRoomEmptyS)
        ++watch.emptyS;
    return watch.emptyS >= kRoomEmptyS;
}

BlackoutStep BlackoutNext(int stacks, bool moving)
{
    if (moving)
        return BlackoutStep{ stacks - 1 <= 0 ? 0 : stacks - 1, false };
    if (stacks + 1 >= kBlackoutDrunkAt)
        return BlackoutStep{ 0, true };
    return BlackoutStep{ stacks + 1, false };
}

bool BlackoutMoving(bool flagMoving, bool falling, float movedYd)
{
    return flagMoving || falling || movedYd >= kBlackoutMovedYd;
}

bool CarrotDoorOpen(Encounter hoptallus)
{
    return hoptallus == Encounter::Done;
}

std::vector<std::uint32_t> const& FightAuras(std::uint32_t boss)
{
    static std::vector<std::uint32_t> const ookOok = {
        106648,  // Brew Explosion, a barrel's
        106808   // Ground Pound's stun
    };
    static std::vector<std::uint32_t> const hoptallus = {
        112945,  // Carrot Breath
        114291   // Explosive Brew's stun, a hopper's
    };
    static std::vector<std::uint32_t> const yanZhu = {
        106546,  // Bloat
        106560,  // Gushing Brew, a stalker's
        106851,  // Blackout Brew
        106857,  // Blackout Drunk
        114386,  // Carbonation's silence
        114548   // Brew Bolt
    };
    static std::vector<std::uint32_t> const none;

    switch (boss)
    {
        case DATA_OOK_OOK:
            return ookOok;
        case DATA_HOPTALLUS:
            return hoptallus;
        case DATA_YAN_ZHU:
            return yanZhu;
        default:
            return none;
    }
}

bool BananasDue(float healthPct, std::uint32_t stacks)
{
    return stacks < 3 && healthPct < 90.0f - 30.0f * float(stacks);
}

Spot CarrotSpot(Spot const& boss, std::uint32_t step, bool clockwise)
{
    float const angle = float(step) * Pi / 16;
    return Around(boss, clockwise ? -angle : angle, kCarrotYd);
}

Spot ShieldSpot(Spot const& boss, std::uint8_t shield)
{
    return Around(boss, float(shield) * Pi / 4, kShieldYd);
}

float StalkerFacing(float host, std::uint8_t stalker)
{
    if (!stalker)
        return host;
    return host < Pi ? host + Pi : host - Pi;
}

Spot MeleeBubble(Spot const& boss, Spot const& victim)
{
    return Around(boss, std::atan2(victim.y - boss.y, victim.x - boss.x), kMeleeBubbleYd);
}

bool Sheltered(Spot const& member, std::span<Spot const> bubbles)
{
    for (Spot const& bubble : bubbles)
        if (std::hypot(member.x - bubble.x, member.y - bubble.y) <= kShelterYd)
            return true;
    return false;
}
}
