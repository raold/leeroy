// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#ifndef MOD_LEEROY_BRC_POLICY_H
#define MOD_LEEROY_BRC_POLICY_H

#include <cstddef>
#include <cstdint>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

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

// A place on the floor.
struct Point
{
    float x = 0.0f;
    float y = 0.0f;
};

// Corla's beam runs from its source to a zealot: which of the players takes it for the zealot, as a place in
// `players`. The one nearest the source of those standing in it; nobody means it reaches the zealot.
std::optional<std::size_t> BeamTarget(Point source, Point zealot, std::vector<Point> const& players);

// A place with its height.
struct Spot
{
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;
};

// Where Chains of Woe set a player down: at `place`, on the floor the map has there, looked for from Rom'ogg's height.
// Ground more than three yards off his own height isn't the floor he stands on (a gap in it, or no ground at all): then
// at his own place and height.
Spot ChainLanding(Spot romogg, Point place, float floor);

// Obsidius can't be fought while one of his wardens lives and Raz has not come to him.
bool ObsidiusLocked(unsigned livingWardens, std::uint32_t razArea);

// The auras a boss can leave on players, to take off when the fight ends. By the boss's number in the instance.
std::vector<std::uint32_t> const& PlayerAuras(std::uint32_t boss);

// A flame caller's three fire cyclones stand within 32 yards of its post, and the other post's are 58 yards or more
// away: whether a cyclone is one of this post's, such as one left behind when the caller's grid unloaded alone.
bool CycloneOfPost(Point cyclone, Point post);
}

#endif
