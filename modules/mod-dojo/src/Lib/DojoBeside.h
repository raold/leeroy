// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The running-world cases for a dead bot that is raised beside its owner (Leeroy.GroupRez.RaiseBesideOwner): which bots
// stand there, who dies, how long it is watched, and what the watch writes. The judge is beside.py.

#ifndef MOD_DOJO_BESIDE_H
#define MOD_DOJO_BESIDE_H

#include <array>
#include <cstddef>
#include <cstdint>
#include <map>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

namespace Dojo::Beside
{
enum class Case : uint8_t
{
    Told,    // a bot is told to release
    Beside,  // the only one who can raise dies
    Off,     // the same with the switch off
    Boss,    // the same while Rom'ogg fights
    Ankh,    // a shaman with a ready ankh dies
    Wipe     // all five die, the owner releases and walks back in
};

inline constexpr std::size_t PartySize = 4;

struct Plan
{
    Case which;
    char const* word;
    std::array<char const*, PartySize> party;  // the second is the only one who can raise, and the one who dies
    uint32_t watchMs;                          // from the moment the case's condition is met
};

Plan const* PlanOf(std::string_view word);

struct Start
{
    Plan const* plan = nullptr;
    std::string token;
};
// "<case> <token>", and nothing else.
std::optional<Start> ParseStart(std::string const& args);

struct Member
{
    uint32_t guid = 0;
    bool alive = false;
    bool ghost = false;
    bool landed = false;  // in a world, no teleport under way
    uint32_t map = 0;
    uint32_t healthPct = 0;
    uint32_t manaPct = 0;
    float distance = 0.0f;  // to the owner, both of them on one map
    float above = 0.0f;
};

// Read every tick from the deaths on. A line for each change; `ms` counts from the deaths.
class Watch
{
public:
    explicit Watch(Plan const& plan) : plan(plan) { }
    // `met`: the case's condition holds on this tick. The owner is alive in the copy and nobody fights; for Told, the
    // bot has been told.
    std::vector<std::string> Read(uint32_t ms, bool met, std::vector<Member> const& members);
    // Where each one is at the end.
    std::vector<std::string> Last(uint32_t ms) const;
    bool Done(uint32_t ms) const;

private:
    Plan plan;
    std::optional<uint32_t> metMs;  // since when it holds
    std::map<uint32_t, Member> seen;
    std::map<uint32_t, bool> rising;  // up, and not yet read where it stands
};
}  // namespace Dojo::Beside

#endif
