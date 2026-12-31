// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#ifndef MOD_DOJO_PATROL_H
#define MOD_DOJO_PATROL_H

#include "DojoFell.h"

#include <cstddef>
#include <cstdint>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

// The scenario of dungeon-clear 0048's gate: a member dies beside a boss who walks a round (Rom'ogg, Blackrock
// Caverns). Is a self-res beside him held, and is everybody raised from outside his way, or the party brought to the
// entrance?
// This part knows his round, the five cases and the order of the steps. The world side is Runtime/DojoPatrolRez.cpp.
//   waiting    until the run is on, all five are there and well, and nobody fights
//   gathering  the run paused, the packs on the entrance's side taken away, the party set down at WaitAt, outside his
//              disc. Left to clear his room, parties pulled him out of a pack's fight in four runs of ten.
//   ready      until he is as far from the case's spot as the case wants
//   striking   the run goes on, and the case's member is put down at the spot and killed there
//   watching   a line for each member and one for him, once a second
// It changes nothing about how the party raises. Whoever is set down alive within 20 yd of him is noticed before the
// blow, so H is struck while he still has a few seconds to go to the spot. A case that can't be set up ends as failed,
// with the reason.
namespace Dojo::Patrol
{
using Fell::Spot;

struct Node
{
    Spot at;
    uint32_t delayMs = 0;  // how long he stands there
};

inline constexpr double DiscYd = 23.0;  // his disc: 20 yd at the party's own level, and dungeon-clear's 3
inline constexpr Spot WaitAt{ 222.2f, 982.2f, 191.4f };

// How long until he is within `yd` of the spot: from where he stands, past the last node he reached, along his round
// with its stops. The stop he may be in counts nothing, since nobody knows how much of it is left, so this is the
// least it can be. None: he never comes that near, or that is no round.
std::optional<double> SecondsAway(std::vector<Node> const& round, Spot const& at, std::size_t last, double ydPerS,
                                  Spot const& spot, double yd);
// The spot's distance from his closed round; none without one.
std::optional<double> PathYd(std::vector<Node> const& round, Spot const& spot);

// Spawned as one of the packs between the entrance and the far side of his room. One of them walks past WaitAt.
bool IsPack(std::vector<Node> const& round, uint32_t entry, Spot const& spawn);

struct Setup
{
    char const* name;
    Spot spot;
    bool shaman;  // the shaman dies there; otherwise the tank
    double fromS;  // SecondsAway at the blow
    double toS;
    uint64_t watchMs;
    bool untilPull;  // the watch ends with the party's next pull
};
Setup const* Find(std::string_view name);
bool InPlace(Setup const& setup, std::optional<double> away);

inline constexpr uint64_t WaitMs = 180000;
inline constexpr uint64_t GatherMs = 15000;
inline constexpr uint64_t ReadyMs = 180000;  // two rounds
inline constexpr uint64_t StrikeMs = 12000;  // killat's own limit is 10 s
inline constexpr uint64_t PullMs = 5000;     // read on after the next pull

struct Now
{
    uint64_t ms = 0;
    bool anybody = false;  // one of the five at least is in the case's instance
    bool party = false;    // all five are
    bool runOn = false;    // dungeon-clear's run, neither off nor paused
    bool allAlive = false;
    bool anyFighting = false;
    bool bossAlive = false;
    bool bossFighting = false;
    bool roomClear = false;
    bool gathered = false;  // everybody stands at WaitAt
    bool member = false;    // the one who is to die is there and alive
    bool killed = false;    // that one lies at the spot
    std::optional<double> away;
};

enum class Order : uint8_t
{
    None,
    Gather,  // pause the run, take the packs away, set everybody down at WaitAt
    Strike,  // let the run go on, kill the member at the spot
    End
};

class Drive
{
public:
    explicit Drive(Setup const& setup) : setup(&setup) { }
    Order See(Now const& now);
    void Fail(char const* reason) { End("failed", reason); }  // the world side could not do what it was told
    char const* State() const { return state; }
    char const* Why() const { return why; }

private:
    Order Enter(char const* next, uint64_t ms, Order order);
    Order End(char const* how, char const* reason);

    Setup const* setup;
    char const* state = "waiting";
    char const* why = "";
    std::optional<uint64_t> since;  // when this state began
    std::optional<uint64_t> pulled;
};

struct MemberNow
{
    uint64_t player = 0;
    bool alive = false;
    bool spirit = false;
    bool fighting = false;
    float hpPct = 0.0f;
    float manaPct = -1.0f;  // below 0: has none
    Spot at;
    std::optional<double> pathYd;
};
std::string FormatMember(uint32_t instance, char const* name, uint64_t ms, MemberNow const& member);
// `victimPlayer`: creatures are counted apart from players, so a pet's number can be a member's.
std::string FormatBoss(uint32_t instance, char const* name, uint64_t ms, bool alive, Spot const& at, uint32_t node,
                       uint64_t victim, bool victimPlayer);
// `unixMs`: the wall clock, by which dungeon-clear's own log is laid beside these lines.
std::string FormatStep(uint32_t instance, char const* name, uint64_t ms, uint64_t unixMs, char const* state,
                       char const* why);
}  // namespace Dojo::Patrol

#endif
