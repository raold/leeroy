// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "LeeroyBrcPolicy.h"

namespace Leeroy::Brc
{
std::string_view EncounterEvent(State from, State to)
{
    if (from == to || from == State::Loading)
        return {};
    if (to == State::InProgress)
        return "engage";
    if (to == State::Done)
        return "done";
    return from == State::InProgress ? "wipe" : std::string_view{};
}

std::string EncounterLine(std::string_view boss, std::string_view event, std::uint32_t ms, unsigned alive,
    unsigned deaths)
{
    std::string line = "brc_encounter boss=";
    line += boss;
    line += " event=";
    line += event;
    line += " ms=" + std::to_string(ms);
    line += " alive=" + std::to_string(alive);
    line += " deaths=" + std::to_string(deaths);
    return line;
}

std::uint32_t RazArea(std::uint32_t saved)
{
    return saved <= 2 ? saved : 0;
}

bool RazMayMove(std::uint32_t from, std::uint32_t to, bool bossDone)
{
    return bossDone && to == from + 1 && to <= 2;
}
}
