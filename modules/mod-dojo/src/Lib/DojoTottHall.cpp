// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoTottHall.h"

namespace Dojo::Tott
{
std::string FormatHall(HallLine const& line)
{
    uint32_t alive = 0, dead = 0;
    std::set<uint32_t> named;
    for (uint32_t const spawn : Id::HallSpawns)
        if (line.living.count(spawn))
        {
            named.insert(spawn);
            ++alive;
        }
        else if (line.died.count(spawn))
            ++dead;
    std::string living;
    for (uint32_t const spawn : named)
        living += (living.empty() ? "" : ",") + std::to_string(spawn);
    return "dojo_tott_hall instance=" + std::to_string(line.instance) + " pull=" + std::to_string(line.pull) +
           " alive=" + std::to_string(alive) + " dead=" + std::to_string(dead) +
           " absent=" + std::to_string(Id::HallSpawns.size() - alive - dead) + " living=" + living;
}

void HallWatch::Died(uint32_t /*spawn*/) { }

void HallWatch::Left() { }

std::optional<std::string> HallWatch::Read(bool fighting, std::set<uint32_t> const& living)
{
    bool const begins = fighting && !on;
    on = fighting;
    if (!begins)
        return std::nullopt;
    return FormatHall({ instance, ++pulls, living, died });
}
}  // namespace Dojo::Tott
