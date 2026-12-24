// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoVortexPinnacleStim.h"

#include <utility>

namespace Dojo::VortexPinnacleStim
{
char const* KindName(Kind) { return ""; }
std::string FormatCarry(Carry const&) { return ""; }
std::optional<Carry> ParseCarry(std::string_view) { return Carry{}; }
Parsed ParseStart(std::string_view) { return {}; }
std::vector<PlanStep> PlanOf(Start const&) { return {}; }
std::string StepWord(PlanStep const&) { return ""; }
std::vector<uint32_t> const& ListedAuras(Boss)
{
    static std::vector<uint32_t> const none;
    return none;
}
bool HoldsList(Boss, std::vector<uint32_t> const& held) { return held.empty(); }
bool QuickKillDue(Boss, std::vector<uint32_t> const& held, uint64_t) { return held.empty(); }
bool WipeDue(Boss, uint64_t intoMs, bool, uint32_t) { return intoMs < WipeAfterMs; }
void ReturnWatch::Added(uint32_t) { }
void ReturnWatch::Sample(uint32_t, std::optional<float>, bool, uint64_t) { }
void ReturnWatch::ReadInto(VortexPinnacle::WipeStim& line) const
{
    line.backMs = _backMs.value_or(_gone ? 1 : 2);
    line.backDist = _backDist;
    line.attackable = !_attackable;
    line.summonAliveBeforeMax = _beforeMax + 9;
    line.aliveMax = _aliveMax + 9;
}
std::optional<uint32_t> TrashPick(std::vector<GroupCreature> const&) { return 0; }
uint32_t TrashUp(std::vector<uint32_t> const&, std::vector<GroupCreature> const&) { return 99; }
std::vector<Spot> GaleSpots(Spot, float, std::vector<Spot> const&) { return { Spot{} }; }
std::optional<uint32_t> CaughtMs(uint64_t, uint64_t, uint32_t) { return 99; }
bool PlaceNow(std::optional<uint64_t> polledMs, uint64_t, uint64_t) { return polledMs.has_value(); }
FollowWatch::FollowWatch(uint32_t fixture, std::vector<uint32_t> bots) : _fixture(fixture), _bots(std::move(bots)) { }
void FollowWatch::Ported(uint32_t) { }
void FollowWatch::Sample(std::vector<MemberAt> const&, uint64_t) { }
void FollowWatch::Opened(uint64_t) { }
bool FollowWatch::AllOver() const { return _fixture == 0; }
VortexPinnacle::FollowersStim FollowWatch::Line(uint32_t) const { return {}; }
}  // namespace Dojo::VortexPinnacleStim
