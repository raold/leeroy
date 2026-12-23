// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoStonecore.h"

namespace Dojo::Stonecore
{
// Task 9 red: the lines are not written yet.
char const* BossName(Boss) { return ""; }
std::optional<Boss> BossFromName(std::string_view) { return std::nullopt; }
char const* RoleName(Role) { return ""; }
char const* HazardName(Hazard) { return ""; }
char const* IntroName(Intro) { return ""; }
char const* IntroStepName(IntroStep) { return ""; }
std::string FormatFight(FightLine const&) { return ""; }
std::string FormatIntro(Intro, IntroStep, uint32_t, uint32_t) { return ""; }
std::string FormatGone(uint32_t, uint32_t, int64_t) { return ""; }
std::string FormatHit(Hit const&) { return ""; }
std::string FormatLoot(Boss, std::vector<uint32_t> const&, uint32_t) { return ""; }
std::string FormatGold(uint32_t, uint32_t, std::vector<uint32_t> const&) { return ""; }
std::string FormatXp(XpLine const&) { return ""; }
std::string FormatReentry(Reentry const&) { return ""; }
std::string FormatM1(uint32_t, uint32_t) { return ""; }
std::optional<Boss> KillOf(MechId) { return std::nullopt; }
std::string FormatOpen(uint32_t) { return ""; }
std::string FormatMech(uint32_t, Mech const&) { return ""; }
std::string FormatWipeStim(WipeStim const&) { return ""; }
std::string FormatQuickKillStim(Boss, uint32_t, std::vector<uint32_t> const&, std::vector<uint32_t> const&)
{
    return "";
}
std::string FormatRestartStim(RestartStim const&) { return ""; }
std::string FormatSoftlockStim(bool, uint32_t, bool, bool) { return ""; }
std::string FormatAzilWipeStim(AzilWipeStim const&) { return ""; }
std::string FormatTeleportStim(uint32_t, uint32_t, uint32_t) { return ""; }
std::string FormatStep(std::string_view, std::string_view, bool) { return ""; }
}  // namespace Dojo::Stonecore
