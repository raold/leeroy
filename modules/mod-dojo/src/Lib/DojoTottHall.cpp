// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoTottHall.h"

namespace Dojo::Tott
{
std::string FormatHall(HallLine const& line)
{
    uint32_t alive = 0, dead = 0;
    std::map<uint32_t, bool> named;
    for (uint32_t const spawn : Id::HallSpawns)
        if (auto const it = line.seen.find(spawn); it != line.seen.end())
        {
            named.insert(*it);
            ++(it->second ? alive : dead);
        }
    std::string living;
    for (auto const& [spawn, lives] : named)
        if (lives)
            living += (living.empty() ? "" : ",") + std::to_string(spawn);
    return "dojo_tott_hall instance=" + std::to_string(line.instance) + " pull=" + std::to_string(line.pull) +
           " alive=" + std::to_string(alive) + " dead=" + std::to_string(dead) +
           " absent=" + std::to_string(Id::HallSpawns.size() - named.size()) +
           " living=" + living;
}

std::optional<std::string> HallWatch::Read(bool fighting, std::map<uint32_t, bool> const& seen)
{
    bool const begins = fighting && !on;
    on = fighting;
    if (!begins)
        return std::nullopt;
    return FormatHall({ instance, ++pulls, seen });
}
}  // namespace Dojo::Tott
