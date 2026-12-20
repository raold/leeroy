// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#ifndef MOD_LEEROY_BRC_POLICY_H
#define MOD_LEEROY_BRC_POLICY_H

#include <cstdint>
#include <string>
#include <string_view>

// Blackrock Caverns (map 645): the decisions of its scripts that need no game objects.
namespace Leeroy::Brc
{
// A boss's state as the instance script sees it. Loading is the state before the instance's save is read.
enum class State : std::uint8_t
{
    Loading,
    NotStarted,
    InProgress,
    Done
};

// What a boss's change of state means for the encounter record: "engage", "wipe", "done", or nothing to record.
std::string_view EncounterEvent(State from, State to);

// "brc_encounter boss=<boss> event=<event> ms=<since the pull> alive=<players> deaths=<players since the pull>"
std::string EncounterLine(std::string_view boss, std::string_view event, std::uint32_t ms, unsigned alive,
    unsigned deaths);

// Where Raz the Crazed stands: 0 caged by Rom'ogg, 1 past Corla, 2 above Obsidius. A saved number that is none of
// these reads as 0.
std::uint32_t RazArea(std::uint32_t saved);

// Raz goes on to the next area only, and only once the boss he passes there is dead.
bool RazMayMove(std::uint32_t from, std::uint32_t to, bool bossDone);
}

#endif
