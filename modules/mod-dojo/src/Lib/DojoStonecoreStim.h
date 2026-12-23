// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Stonecore stimuli's pure parts (Task 9, task9-stim-design.md and the PM's rulings of 2026-12-23): each phase's
// clock, its settle and give-up, and the failure codes that make a stimulus no data, each named only on its cause.
// Training builds drive them from the world (src/Runtime/DojoStonecoreStimulus.cpp); their lines are DojoStonecore.h's
// Format*Stim and FormatStep.

#ifndef MOD_DOJO_STONECORE_STIM_H
#define MOD_DOJO_STONECORE_STIM_H

#include <cstdint>
#include <string_view>

namespace Dojo::StonecoreStim
{
// A creature a stimulus loads, or sees respawn, runs its JustRespawned, hence its Reset, at its first Update: in its
// dungeon map's first full pass after, which MapMgr::Update's step 2 gives every third world tick (a temporary summon
// skips it, the SUMMON_SKIP pin). Every start on such a creature waits both SettleMs and SettleTicks world ticks from
// that tick: time alone is no pass when the world stalls.
inline constexpr uint64_t SettleMs = 2000;
inline constexpr uint32_t SettleTicks = 3;

// One phase's clock, begun on its first tick (the load or respawn tick, or the moment it waits from) and ticked on each
// later tick the phase runs, so a stalled world or a phase left waiting never counts toward a settle or a give-up.
class PhaseClock
{
public:
    void Begin(uint64_t nowMs);
    void Tick(uint64_t nowMs);
    uint64_t Ms() const;
    uint32_t Ticks() const;
    bool Settled() const;
    // Both waitMs and waitTicks world ticks, never fewer than SettleTicks.
    bool GivenUp(uint64_t waitMs, uint32_t waitTicks = SettleTicks) const;

private:
    uint64_t _beganMs = 0;
    uint64_t _nowMs = 0;
    uint32_t _ticks = 0;
};

// Checked first in every phase: the fixture dead is fixture_died, whatever else the tick shows.
std::string_view FixtureFailure(bool fixtureAlive);

// Corborus's intro given up: corborus_intro_not_moved only when the trigger went out, Corborus is there with his AI and
// the event's progress is still 0. Anything else is intro_not_moved.
struct IntroMoment
{
    bool sent = false;
    bool corborusPresent = false;
    bool corborusAi = false;
    uint32_t progress = 0;
};
std::string_view IntroFailure(IntroMoment const& moment);

// Slabhide's landing given up: slabhide_not_landed only when she is alive, still not selectable and her intro ran
// (progress at least 2). Anything else is slabhide_not_attackable.
struct LandingMoment
{
    bool alive = false;
    bool unselectable = false;
    uint32_t progress = 0;
};
std::string_view LandingFailure(LandingMoment const& moment);

// Azil, from the stimulus's engage to its own wipe or kill. Every passive moment of her fight has a shield or flight:
// her intro's Energy Shield (82858), Earth Fury's (79050) and the flight down; her Reset's tail alone leaves her
// passive on the ground with neither. So azil_reset_after_start only when the tick shows that tail on an engaged Azil
// in progress, not casting. Out of progress or not engaged while both live: azil_start_lost. Held, or the fixture
// dead (fixture_died's), or Azil dead (the kill's): empty.
struct AzilMoment
{
    bool fixtureAlive = false;
    bool alive = false;
    bool engaged = false;
    bool inProgress = false;
    bool passive = false;
    bool flying = false;
    bool shield = false;
    bool furyShield = false;
    bool casting = false;
};
std::string_view AzilStartFailure(AzilMoment const& moment);

// S8's phase 2 given up: phase2_not_reached only when Azil is alive, engaged and in progress and Earth Fury never
// began. Anything else is azil_no_phase2.
struct Phase2Moment
{
    bool alive = false;
    bool engaged = false;
    bool inProgress = false;
    bool furyBegan = false;
};
std::string_view Phase2Failure(Phase2Moment const& moment);
}

#endif
