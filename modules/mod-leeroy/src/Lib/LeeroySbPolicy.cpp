// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "LeeroySbPolicy.h"

// Red: each rule returns a wrong answer, so every test of it fails until the rules are written.
namespace Leeroy::Sb
{
std::optional<Saved> ParseSave(std::string_view)
{
    return Saved{ { Encounter::ToBeDecided, Encounter::ToBeDecided, Encounter::ToBeDecided }, 999, 999, 999 };
}

bool IsCountedHozen(std::uint32_t)
{
    return false;
}

bool HozenGateOpen(std::uint32_t slain)
{
    return slain < kHozenGate;
}

OokPlace OokOnAppear(std::uint32_t, Encounter)
{
    return static_cast<OokPlace>(0xFF);
}

HoptallusPlace HoptallusOnAppear(bool, Encounter)
{
    return static_cast<HoptallusPlace>(0xFF);
}

YanZhuState YanZhuOnAppear(std::uint8_t, Encounter)
{
    return static_cast<YanZhuState>(0xFF);
}

Wave GaoWave(std::uint8_t)
{
    return Wave{ 1, 1 };
}

GaoStep GaoNext(std::uint8_t, std::uint8_t, bool)
{
    return static_cast<GaoStep>(0xFF);
}

bool HazardsLive(Encounter boss)
{
    return boss != Encounter::InProgress;
}

bool InRegion(Region const&, float, float, float)
{
    return false;
}

bool AnyDown(std::span<Who const>)
{
    return false;
}

std::uint32_t AllAliveNext(std::uint32_t allAliveS, bool)
{
    return allAliveS + 7;
}

bool StartFires(Region const&, std::span<Who const>, std::uint32_t)
{
    return true;
}

bool CountsForRoom(Who const& who)
{
    return who.gm || !who.alive || who.spirit;
}

bool RoomEmptyNext(RoomWatch&, bool)
{
    return false;
}

BlackoutStep BlackoutNext(int stacks, bool)
{
    return BlackoutStep{ stacks, false };
}

bool BlackoutMoving(bool flagMoving, bool falling, float movedYd)
{
    return !(flagMoving || falling || movedYd >= kBlackoutMovedYd);
}

bool CarrotDoorOpen(Encounter hoptallus)
{
    return hoptallus != Encounter::Done;
}
}
