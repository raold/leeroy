// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// Falls through the floor, and one bot killed at a chosen spot, for the gate of dungeon-clear 0028 and playerbots 0106.
// The pure parts; the world side is src/Runtime/DojoFellWatch.cpp.
//
// What a fall is (written down 2026-12-24, before any build carries it):
//   - read once a second, for every member in a five-man dungeon;
//   - it stands on the floor when the navmesh lies within FloorSideYd sideways and FloorHeightYd up or down of it;
//   - it has fallen when it is off that floor and more than BelowYd under the place it last stood on it, in two
//     readings in a row, or in one if it is dead;
//   - nobody who flies, swims, rides a transport or is being teleported has fallen, however low.
// One dojo_fell line per fall, until it stands on a floor again. The line only reports: nothing in a run reads it, and
// nobody is moved, raised or stopped because of it.

#ifndef MOD_DOJO_FELL_H
#define MOD_DOJO_FELL_H

#include <cstdint>
#include <optional>
#include <string>

namespace Dojo::Fell
{
inline constexpr uint32_t SampleMs = 1000;
inline constexpr float BelowYd = 30.0f;
inline constexpr float FloorSideYd = 2.0f;
inline constexpr float FloorHeightYd = 5.0f;

struct Spot
{
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;
};

// `nearest` is the navmesh's closest point to `at`, none when there is no mesh around it.
bool OnFloor(Spot const& at, std::optional<Spot> const& nearest);

struct Sample
{
    uint64_t ms = 0;
    Spot at;
    bool alive = true;
    bool onFloor = false;
    bool carried = false;  // flying, swimming, on a transport or being teleported
    std::string move;      // the last action that ran, as playerbots names it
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

// One member's readings, in order.
class Watch
{
public:
    std::optional<Fall> See(Sample const& now);

private:
    std::optional<Sample> floor_;
    std::string moveOff_;
    bool off_ = false;      // the last reading was off the floor on its own feet
    bool below_ = false;    // ...and low enough
    bool written_ = false;  // this fall has its line
};

std::string Format(uint32_t instance, uint32_t map, uint64_t player, Fall const& fall);

// `dojo killat start <name> <x> <y> <z>`: one bot put down at a spot and killed there without an attacker. Its self-res
// stays: that is what the scenario is about.
struct KillCheck
{
    bool busy = false;
    bool spotValid = false;
    bool online = false;
    bool bot = false;  // a playerbot nobody plays
    bool dungeon = false;
    bool alive = false;
};
std::string Refusal(KillCheck const& check);  // empty: go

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
