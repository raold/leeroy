// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoVortexPinnacle.h"

// The red commit's stubs: they link and answer wrongly.
namespace Dojo::VortexPinnacle
{
char const* BossName(Boss) { return "?"; }
std::optional<Boss> BossFromName(std::string_view) { return Boss::Ertan; }
char const* RoleName(Role) { return "?"; }
char const* IslandName(Island) { return "?"; }
char const* PlaceName(Place) { return "?"; }
char const* PhaseName(Phase) { return "?"; }
std::string FormatFight(FightLine const&) { return "?"; }
std::string FormatIsland(uint32_t, Island, bool, uint64_t) { return "?"; }
std::string FormatPort(PortLine const&) { return "?"; }
std::string FormatLand(uint32_t, Place, std::optional<float>, uint64_t) { return "?"; }
std::string FormatBack(Boss, uint32_t, uint64_t) { return "?"; }
std::string FormatCurrents(uint32_t, bool, uint32_t, uint32_t) { return "?"; }
std::string FormatEnd(EndLine const&) { return "?"; }
std::string FormatHit(Hit const&) { return "?"; }
std::string FormatLoot(Boss, std::vector<uint32_t> const&, uint32_t) { return "?"; }
std::string FormatGold(uint32_t, bool, uint32_t, std::vector<uint32_t> const&) { return "?"; }
std::string FormatXp(XpLine const&) { return "?"; }
std::optional<Boss> KillOf(MechId id) { return id == MechId::DoneMask ? Boss::Ertan : std::optional<Boss>(); }
std::string FormatOpen(uint32_t) { return "?"; }
std::string FormatMech(uint32_t, Mech const&) { return "?"; }
std::string FormatWipeStim(WipeStim const&) { return "?"; }
std::string FormatQuickKillStim(QuickKillStim const&) { return "?"; }
std::string FormatRestartStim(RestartStim const&) { return "?"; }
std::string FormatFollowersStim(FollowersStim const&) { return "?"; }
std::string FormatGaleStim(GaleStim const&) { return "?"; }
std::string FormatReentryStim(uint32_t, uint32_t, bool, bool) { return "?"; }
std::string FormatBoxStim(BoxStim const&) { return "?"; }
std::string FormatStep(std::string_view, std::string_view, bool) { return "?"; }
}  // namespace Dojo::VortexPinnacle
