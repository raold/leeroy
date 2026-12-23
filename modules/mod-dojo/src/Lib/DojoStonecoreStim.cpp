// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoStonecoreStim.h"

namespace Dojo::StonecoreStim
{
void PhaseClock::Begin(uint64_t /*nowMs*/) { }

void PhaseClock::Tick(uint64_t /*nowMs*/) { }

uint64_t PhaseClock::Ms() const { return 0; }

uint32_t PhaseClock::Ticks() const { return 0; }

bool PhaseClock::Settled() const { return false; }

bool PhaseClock::GivenUp(uint64_t /*waitMs*/, uint32_t /*waitTicks*/) const { return false; }

std::string_view FixtureFailure(bool /*fixtureAlive*/) { return {}; }

std::string_view IntroFailure(IntroMoment const& /*moment*/) { return {}; }

std::string_view LandingFailure(LandingMoment const& /*moment*/) { return {}; }

std::string_view AzilStartFailure(AzilMoment const& /*moment*/) { return {}; }

std::string_view Phase2Failure(Phase2Moment const& /*moment*/) { return {}; }
}
