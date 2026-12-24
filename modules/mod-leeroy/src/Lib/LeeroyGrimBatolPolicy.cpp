// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "LeeroyGrimBatolPolicy.h"

namespace Leeroy::GrimBatol
{
std::optional<std::uint32_t> CatchRegionOfTrigger(std::uint32_t)
{
    return std::nullopt;
}

Point Landing(std::uint32_t)
{
    return Point{};
}

bool Inside(Shape const&, float, float, float)
{
    return false;
}

CatchTables MapTables()
{
    return CatchTables{};
}

std::optional<std::uint32_t> CatchRegionOfPoint(CatchTables const&, float, float, float)
{
    return std::nullopt;
}

std::optional<std::uint32_t> CatchRegionOfPoint(float, float, float)
{
    return std::nullopt;
}

bool OnListedIsland(CatchTables const&, float, float, float)
{
    return false;
}

bool OnListedIsland(float, float, float)
{
    return false;
}

bool Catchable(bool, bool, bool)
{
    return false;
}

bool HangingOverTheVoid(HangRead const&)
{
    return false;
}

std::uint32_t StillClock::Seen(float, float, float, std::uint32_t)
{
    _from.reset();
    _stillMs = 0;
    return _stillMs;
}

void LastGrounded::Seen(CatchTables const&, float, float, float, float)
{
    _spot.reset();
}

void LastGrounded::Seen(float, float, float, float)
{
    _spot.reset();
}

std::optional<Point> LastGrounded::Spot() const
{
    return _spot;
}

bool EggStaysDown(EncounterState)
{
    return false;
}

std::chrono::seconds EggDespawnRespawn(EncounterState)
{
    return std::chrono::seconds(0);
}

void EggQueue::Created(std::uint32_t, EncounterState)
{
    _queued.clear();
}

std::vector<std::uint32_t> EggQueue::Due()
{
    _queued.clear();
    return {};
}

std::string SaveString(BossStates const&)
{
    return {};
}

std::optional<BossStates> LoadBossStates(std::string_view)
{
    return std::nullopt;
}

bool SummonCorruptor(EncounterState)
{
    return false;
}

bool DrahgaSelectable(Phase)
{
    return false;
}

Step PhaseTwoEdge()
{
    return Step{};
}

Step PosOneSteps()
{
    return Step{};
}

Step LandingSteps()
{
    return Step{};
}

Step ForcedLandingSteps(bool)
{
    return Step{};
}

Step FleeEdge()
{
    return Step{};
}

Step LostEdge()
{
    return Step{};
}

void Apply(PairState&, Step const&)
{
}

PhaseTwoOutcome PhaseTwoExit(PhaseTwoEvent)
{
    return PhaseTwoOutcome::Stays;
}

bool ValionaLost(Phase, bool)
{
    return false;
}

bool WalkFailSafeDue(bool, std::chrono::milliseconds)
{
    return false;
}

bool ForcedLandingDue(bool, std::chrono::milliseconds)
{
    return false;
}

bool ValionaEvadePullsFirst(ValionaEvadeRead const&)
{
    return false;
}

bool ValionaEvadeHeld(ValionaEvadeRead const&, bool)
{
    return false;
}

Hit DrahgaHit(Phase, std::uint32_t, std::uint32_t, std::uint32_t)
{
    return Hit{};
}

Hit ValionaHit(bool, std::uint32_t, std::uint32_t, std::uint32_t)
{
    return Hit{};
}

StunCall ImpaleStun(ImpaleMoment, bool)
{
    return StunCall::None;
}
}
