// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoStonecoreRun.h"

namespace Dojo::Stonecore
{
std::string IntroWatch::Sent(Intro, uint32_t, uint64_t) { return {}; }
std::optional<std::string> IntroWatch::Progress(uint32_t, uint64_t) { return std::nullopt; }
std::optional<std::string> IntroWatch::Attackable(Intro, uint32_t, uint64_t) { return std::nullopt; }
std::optional<uint64_t> IntroWatch::Moved(Intro) const { return std::nullopt; }
std::optional<bool> IntroWatch::OrderOk() const { return std::nullopt; }

std::vector<std::string> GoneWatch::Moved(uint64_t) { return {}; }
std::optional<std::string> GoneWatch::Removed(uint32_t, uint32_t, uint64_t) { return std::nullopt; }
void GoneWatch::Sample(std::set<uint32_t> const&, uint64_t, bool) { }
std::optional<bool> GoneWatch::Gone10s() const { return std::nullopt; }

void WallWatch::Engage(uint64_t) { }
void WallWatch::Ended(bool, uint64_t) { }
std::optional<std::string> WallWatch::Changed(uint32_t, uint32_t, bool, uint64_t) { return std::nullopt; }
std::optional<uint64_t> WallWatch::ClosedMs(uint64_t) const { return std::nullopt; }
std::optional<uint64_t> WallWatch::OpenAfterMs(uint64_t) const { return std::nullopt; }

void WellStreak::Hit(uint64_t, uint64_t, uint64_t) { }
uint32_t WellStreak::Max() const { return 0; }

void FollowerPack::Engaged(uint64_t, uint64_t) { }
void FollowerPack::Died(uint64_t, uint64_t) { }
void FollowerPack::Down(uint64_t, uint64_t) { }
void FollowerPack::Up(uint64_t) { }
uint32_t FollowerPack::EngagedCount() const { return 0; }
std::optional<std::pair<uint32_t, bool>> FollowerPack::DeathsAndWipe(uint64_t) const { return std::nullopt; }

Boss HazardBoss(Hazard) { return Boss::Corborus; }
std::vector<Reentry> ReentryWatch::Sample(std::vector<MemberSample> const&, uint64_t) { return {}; }
}  // namespace Dojo::Stonecore
