// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#include "DojoFixtureDeath.h"

namespace Dojo::Dungeon
{
bool KilledBy(FixtureDeath const& /*death*/, std::vector<uint32_t> const& /*his*/) { return false; }

std::string FixtureDied(FixtureDeath const& /*death*/) { return {}; }
}  // namespace Dojo::Dungeon
