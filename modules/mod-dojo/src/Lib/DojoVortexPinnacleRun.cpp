// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoVortexPinnacleRun.h"

// The red commit's stubs: they link and answer wrongly.
namespace Dojo::VortexPinnacle
{
std::optional<std::string> Walk::Port(Teleport const&, uint64_t) { return "?"; }
std::vector<std::string> Walk::Sample(std::vector<MemberSample> const&, std::array<bool, IslandCount> const&, uint64_t)
{
    return { "?" };
}
uint64_t Walk::VoidMsMax() const { return 7; }
Run::Run(uint32_t instance, uint64_t openMs) : instance(instance), openMs(openMs) { }
uint32_t Run::Instance() const { return 0; }
std::string Run::Opened() const { return "?"; }
bool Run::Closed() const { return false; }
std::vector<std::string> Run::BossStates(std::array<uint8_t, BossCount> const&, World const&, uint64_t)
{
    return { "?" };
}
std::vector<std::string> Run::Sample(World const&, uint64_t) { return { "?" }; }
std::vector<std::string> Run::Close(std::array<uint8_t, BossCount> const&, World const&, uint64_t)
{
    return { "?", "?" };
}
std::optional<std::string> Run::Port(Teleport const&, uint64_t) { return "?"; }
std::optional<std::string> Run::Added(Boss, uint32_t, uint64_t) { return "?"; }
void Run::TankLoss(uint32_t, uint32_t) { }
void Run::CastStarted(uint32_t) { }
void Run::CastDone(uint32_t) { }
void Run::EdgeCast(bool) { }
void Run::AuraApplied(uint32_t, uint32_t) { }
void Run::SafeAreaOn(uint32_t) { }
void Run::Summoned(uint32_t) { }
void Run::GaleHit(uint64_t, uint64_t) { }
std::optional<std::string> Run::MemberHit(Hit, bool, uint32_t, uint32_t, uint64_t) { return "?"; }
void Run::Entered(uint64_t, uint32_t, bool) { }
std::optional<uint32_t> Run::Number(uint64_t) const { return 9; }
void Run::MemberDown(uint64_t) { }
void Run::MemberUp(uint64_t) { }
void Run::KillRate(uint64_t, double) { }
void Run::XpGained(uint64_t, uint32_t) { }
void Run::Credited(uint32_t, uint32_t) { }
std::optional<std::string> Run::Died(CreatureDeath const&) { return "?"; }
}  // namespace Dojo::VortexPinnacle
