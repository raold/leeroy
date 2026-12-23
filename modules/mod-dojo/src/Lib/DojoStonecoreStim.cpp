// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoStonecoreStim.h"

#include <algorithm>

namespace Dojo::StonecoreStim
{
char const* KindName(Kind /*kind*/) { return ""; }

Parsed ParseStart(std::string_view /*args*/) { return {}; }

uint32_t DeadlineMs(Kind /*kind*/) { return 0; }

void PhaseClock::Begin(uint64_t nowMs)
{
    _beganMs = nowMs;
    _nowMs = nowMs;
    _ticks = 0;
}

void PhaseClock::Tick(uint64_t nowMs)
{
    _nowMs = std::max(nowMs, _beganMs);
    ++_ticks;
}

uint64_t PhaseClock::Ms() const { return _nowMs - _beganMs; }

uint32_t PhaseClock::Ticks() const { return _ticks; }

bool PhaseClock::Settled() const { return Ms() >= SettleMs && _ticks >= SettleTicks; }

bool PhaseClock::GivenUp(uint64_t waitMs, uint32_t waitTicks) const
{
    return Ms() >= waitMs && _ticks >= std::max(waitTicks, SettleTicks);
}

std::string_view FixtureFailure(bool fixtureAlive) { return fixtureAlive ? std::string_view() : "fixture_died"; }

std::string_view IntroFailure(IntroMoment const& moment)
{
    bool const cause = moment.sent && moment.corborusPresent && moment.corborusAi && moment.progress == 0;
    return cause ? "corborus_intro_not_moved" : "intro_not_moved";
}

std::string_view LandingFailure(LandingMoment const& moment)
{
    bool const cause = moment.alive && moment.unselectable && moment.progress >= 2;
    return cause ? "slabhide_not_landed" : "slabhide_not_attackable";
}

std::string_view AzilStartFailure(AzilMoment const& moment)
{
    if (!moment.fixtureAlive || !moment.alive)
        return {};
    if (!moment.engaged || !moment.inProgress)
        return "azil_start_lost";
    bool const tail = moment.passive && !moment.flying && !moment.shield && !moment.furyShield && !moment.casting;
    return tail ? "azil_reset_after_start" : std::string_view();
}

std::string_view Phase2Failure(Phase2Moment const& moment)
{
    bool const cause = moment.alive && moment.engaged && moment.inProgress && !moment.furyBegan;
    return cause ? "phase2_not_reached" : "azil_no_phase2";
}
}
