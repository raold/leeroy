// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// Falls through the floor, and one bot killed at a chosen spot, for the gate of dungeon-clear 0028 and playerbots 0106.
// The pure parts; the world side is src/Runtime/DojoFellWatch.cpp.
//
// What a fall is (written down 2026-12-24, before any build carries it):
//   - read once a second, for every member in a five-man dungeon;
//   - it stands on the floor when the navmesh of ground or water, not of slime or magma, lies within FloorSideYd
//     sideways and FloorHeightYd up or down of it;
//   - it has fallen when it is off that floor and more than BelowYd under the place it last stood on it, in two
//     readings in a row, or in one if it is dead;
//   - it is under the floor by the same rule at UnderYd: a line of its own, which also names the ground the map data
//     shows there, since a ledge without a navmesh or a lower room is no fall;
//   - nobody who flies, rides a transport or is being teleported has fallen, however low. Nor has a swimmer, but the
//     core knows that of a client's player only, never of a bot.
// One dojo_fell and one dojo_under line per fall, until it stands on a floor again. When a member leaves its instance
// one dojo_fell_watch line says how often it was read and how long it was not, so that no line at all is never taken
// for no fall. The lines only report: nothing in a run reads them, and nobody is moved, raised or stopped because of
// them.
//
// A lower floor with a navmesh is a floor, so the lines above never tell of a member that came down onto one. A
// dojo_lower line does (LowerWatch below), when the navmesh knows no whole way from there up to the party's leader.

#ifndef MOD_DOJO_FELL_H
#define MOD_DOJO_FELL_H

#include <array>
#include <cstdint>
#include <optional>
#include <string>

namespace Dojo::Fell
{
inline constexpr uint32_t SampleMs = 1000;
inline constexpr float BelowYd = 30.0f;
inline constexpr float UnderYd = 8.0f;
inline constexpr float FloorSideYd = 2.0f;
inline constexpr float FloorHeightYd = 5.0f;
inline constexpr float LowerYd = 3.0f;    // a leader more than this above stands on another floor, or up a ramp
inline constexpr float LeaderYd = 40.0f;  // sideways: farther off, the navmesh may not look all the way

struct Spot
{
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;
};

// Detour's x, y and z are the game's y, z and x.
using DetourPoint = std::array<float, 3>;
DetourPoint ToDetour(Spot const& spot);
Spot FromDetour(DetourPoint const& point);

// `nearest` is the navmesh's closest point to `at`, none when there is no mesh around it.
bool OnFloor(Spot const& at, std::optional<Spot> const& nearest);

struct Sample
{
    uint64_t ms = 0;
    uint64_t unixMs = 0;
    Spot at;
    bool alive = true;
    bool onFloor = false;
    bool carried = false;  // flying, on a transport or being teleported; swimming too, for a client's player
    std::string move;      // the last action that ran, as playerbots names it
    std::optional<Spot> leader = std::nullopt;  // the party's leader, none when it stands on no floor either
};

struct Fall
{
    Spot at;
    Spot from;           // where it last stood on the floor
    uint64_t offMs = 0;  // since then
    bool dead = false;
    std::string move;     // the last action while it stood there
    std::string moveOff;  // the last action at the first reading off the floor
};

// What one reading brought: nothing, one of the two lines, or both.
struct Found
{
    std::optional<Fall> under;
    std::optional<Fall> fell;
};

// How well a member was watched while it was in the instance.
struct Coverage
{
    uint64_t fromUnixMs = 0;
    uint64_t toUnixMs = 0;
    uint32_t readings = 0;
    uint64_t gapMs = 0;    // the longest time between two readings
    uint64_t blindMs = 0;  // the longest time without one that could tell: no floor known yet, or carried
};

// One member's readings, in order.
class Watch
{
public:
    Found See(Sample const& now);
    Coverage const& Seen() const { return seen_; }

private:
    // One depth under the last floor.
    struct Mark
    {
        bool low = false;      // the last reading was off the floor on its own feet, and low enough
        bool written = false;  // this fall has its line
        bool Hit(bool lowNow, bool alive);
    };

    void Count(Sample const& now);

    Coverage seen_;
    uint64_t lastMs_ = 0;
    uint64_t toldMs_ = 0;  // the last reading that could tell
    std::optional<Sample> floor_;
    std::string moveOff_;
    bool off_ = false;  // the last reading was off the floor on its own feet
    Mark under_;
    Mark below_;
};

// A member on a floor below its leader: `fall.from` is where it stood before it came down, at the leader's height or
// farther up. As high as `fall.at` means that the leader went up instead.
struct Lower
{
    Fall fall;
    Spot leader;
};

// One member's stays below its leader, from the same readings. A stay starts with the first reading more than LowerYd
// below the leader, or that far below the highest place of the stay before, so that a member who steps off a ramp
// starts a new one. It ends when a reading finds the member no longer below. Readings that can't tell (no floor, dead,
// no leader on a floor within LeaderYd) neither start nor end one.
class LowerWatch
{
public:
    // The member, once per stay, at the second reading in a row that finds it below: only then the navmesh is asked for
    // a way up, and only without a whole one the line is written.
    std::optional<Lower> See(Sample const& now);

private:
    struct Stay
    {
        Sample from;
        std::string moveOff;
        float top = 0.0f;
        bool asked = false;
    };
    std::optional<Sample> last_;       // the last reading that could tell
    std::optional<std::string> left_;  // the first action after it
    std::optional<Stay> stay_;
    bool row_ = false;  // the last reading found it below
};

std::string Format(uint32_t instance, uint32_t map, uint64_t player, Fall const& fall);
// `ground` is the height of the ground the map data shows about the spot, none when it shows none.
std::string FormatUnder(uint32_t instance, uint32_t map, uint64_t player, Fall const& fall,
                        std::optional<float> ground);
std::string FormatWatch(uint32_t instance, uint32_t map, uint64_t player, Coverage const& seen);
// `path` is the core's type of the path that ends short of the leader.
std::string FormatLower(uint32_t instance, uint32_t map, uint64_t player, Lower const& lower, uint32_t path);

// `dojo killat start <instance> <name> <x> <y> <z>`: one bot of the party in that instance put down at a spot and
// killed there without an attacker. Its self-res stays: that is what the scenario is about. A dojo_killat line goes out
// before it is moved and before it is struck, so that no reader takes the harness's death for a bot's.
struct KillCheck
{
    bool busy = false;
    bool spotValid = false;
    bool online = false;
    bool bot = false;  // a playerbot nobody plays
    bool dungeon = false;
    bool named = false;  // in the instance the command names
    bool party = false;
    bool alive = false;
};
std::string Refusal(KillCheck const& check);  // empty: go
std::string FormatKill(uint32_t instance, uint32_t map, uint64_t player, char const* state, Spot const& at);

inline constexpr float PutDownYd = 5.0f;
inline constexpr uint32_t PutDownMs = 10000;
enum class KillStep : uint8_t
{
    Wait,
    Strike,
    Late,
    Gone
};
KillStep NextStep(bool here, bool teleporting, float yards, uint32_t sinceMs);
}  // namespace Dojo::Fell

#endif
