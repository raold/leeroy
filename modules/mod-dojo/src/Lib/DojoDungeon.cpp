// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoDungeon.h"

#include <algorithm>
#include <cmath>

namespace Dojo::Dungeon
{
std::string Rate(double value)
{
    if (!std::isfinite(value) || value < 0.0 || value > 1e12)
        return "invalid";
    uint64_t const hundredths = static_cast<uint64_t>(std::llround(value * 100.0));
    std::string fraction = std::to_string(hundredths % 100);
    if (fraction.size() < 2)
        fraction.insert(0, 1, '0');
    return std::to_string(hundredths / 100) + "." + fraction;
}

std::string Bit(bool on) { return on ? "1" : "0"; }

uint32_t WholeSeconds(uint64_t ms) { return static_cast<uint32_t>((ms + 999) / 1000); }

bool OthersRemain(std::vector<Present> const& present, uint64_t leaving)
{
    return std::any_of(present.begin(), present.end(),
                       [leaving](Present const& p) { return p.guid != leaving && p.inWorld; });
}
}  // namespace Dojo::Dungeon
