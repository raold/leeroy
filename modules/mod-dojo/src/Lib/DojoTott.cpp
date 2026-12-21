// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoTott.h"

namespace Dojo::Tott
{
namespace
{
constexpr std::array<char const*, BossCount> BossNames = { "nazjar", "ulthok", "ghursha", "ozumat" };

using Dungeon::Rate;
}  // namespace

char const* BossName(Boss boss) { return BossNames[static_cast<std::size_t>(boss)]; }

std::optional<Boss> BossFromName(std::string_view name)
{
    for (std::size_t i = 0; i < BossCount; ++i)
        if (name == BossNames[i])
            return static_cast<Boss>(i);
    return std::nullopt;
}

std::string FormatFight(FightLine const& line)
{
    return std::string("dojo_tott_fight boss=") + BossName(line.boss) + " pull=" + std::to_string(line.pull) +
           " result=" + (line.kill ? "kill" : "wipe") + " ms=" + std::to_string(line.ms) +
           " tank_loss_pct_s=" + Rate(line.tankLossPctPerSecond);
}

std::string FormatNeptulon(uint32_t pull, bool kill, uint32_t minPct)
{
    return "dojo_tott_neptulon pull=" + std::to_string(pull) + " result=" + (kill ? "kill" : "wipe") +
           " min_pct=" + std::to_string(minPct);
}

std::string FormatMech(uint32_t instance, Mech const& mech)
{
    std::string line = "dojo_tott_mech instance=" + std::to_string(instance);
    for (std::size_t i = 0; i < MechNames.size(); ++i)
    {
        MechId const id = static_cast<MechId>(i);
        line += std::string(" ") + MechNames[i] + "=" +
                (IsRate(id) ? Rate(mech.rates[i]) : std::to_string(mech.values[i]));
    }
    return line;
}

std::string FormatFlat(uint32_t spell, int32_t amount)
{
    return "dojo_tott_flat spell=" + std::to_string(spell) + " amount=" + std::to_string(amount);
}

std::string FormatXpStim(uint32_t level, uint32_t gained, uint32_t needed)
{
    return "dojo_tott_stim name=xp level=" + std::to_string(level) + " gained=" + std::to_string(gained) +
           " needed=" + std::to_string(needed);
}
}  // namespace Dojo::Tott
