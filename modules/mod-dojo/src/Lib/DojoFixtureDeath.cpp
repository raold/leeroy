// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#include "DojoFixtureDeath.h"

#include <algorithm>

namespace Dojo::Dungeon
{
bool KilledBy(FixtureDeath const& death, std::vector<uint32_t> const& his)
{
    return std::any_of(his.begin(), his.end(),
                       [&death](uint32_t entry) { return entry && (entry == death.by || entry == death.summoner); });
}

std::string FixtureDied(FixtureDeath const& death)
{
    return "fixture_died by=" + std::to_string(death.by) + " spell=" + std::to_string(death.spell) +
           " at_ms=" + std::to_string(death.atMs);
}
}  // namespace Dojo::Dungeon
