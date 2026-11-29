// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#ifndef MOD_LEEROY_INSTANCE_MAP_POLICY_H
#define MOD_LEEROY_INSTANCE_MAP_POLICY_H

#include <cstddef>
#include <cstdint>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

// His position feed for the InstanceMapM addon (the instance-map plan's Contract A): addon whispers from him to
// himself, prefix LIM1, while he is on a dungeon or raid map.
namespace Leeroy::InstanceMap
{
inline constexpr std::uint32_t kDefaultIntervalMs = 500;
inline constexpr std::uint32_t kMinIntervalMs = 200;
inline constexpr std::uint32_t kMaxIntervalMs = 5000;
inline constexpr std::string_view kPrefix = "LIM1\t";
// The whole whisper text, prefix and tab included; the 3.3.5 client's addon message limit.
inline constexpr std::size_t kMaxTextBytes = 254;

// Leeroy.InstanceMap.IntervalMs, clamped to 200..5000.
std::uint32_t ClampIntervalMs(std::uint32_t ms);

// Adds elapsedMs to accumulatedMs; true once it reaches intervalMs. What is left over carries modulo the interval,
// so uneven ticks keep the average rate and a long stall sends once, never a burst.
bool Due(std::uint32_t& accumulatedMs, std::uint32_t elapsedMs, std::uint32_t intervalMs);

// One decimal place, rounded half away from zero, '.' whatever the locale; anything that rounds to zero is "0.0"
// (never "-0.0"), and a non-finite value too.
std::string FormatNumber(double value);

// The text of a whisper: kPrefix + body.
std::string AddonText(std::string_view body);

// "P <tick> <mapId> <x> <y> <z>"
std::string FormatSelf(std::uint32_t tick, std::uint32_t mapId, float x, float y, float z);

struct GroupEntry
{
    std::uint32_t guidLow = 0;
    float x = 0;
    float y = 0;
    bool dead = false;
};

// "G <tick> <guidLow>,<x>,<y>,<dead>;..." packed greedily: each body, with kPrefix, is at most kMaxTextBytes and
// no entry is ever split across two. Empty input gives no body.
std::vector<std::string> FormatGroup(std::uint32_t tick, std::vector<GroupEntry> const& members);

// Where he is on one of his updates.
struct Where
{
    std::uint64_t session = 0;   // his connection (the session object); a new one starts the feed over
    std::uint32_t guid = 0;
    bool active = false;         // the switch on, in world, on a dungeon or raid map
    std::uint64_t map = 0;       // the Map object, with mapId and instanceId naming one map instance
    std::uint32_t mapId = 0;
    std::uint32_t instanceId = 0;
};

struct FeedState
{
    std::uint64_t session = 0;
    std::uint32_t guid = 0;
    bool inside = false;
    std::uint64_t map = 0;
    std::uint32_t mapId = 0;
    std::uint32_t instanceId = 0;
    std::uint32_t accumulatedMs = 0;
    std::uint32_t tick = 0;      // the last tick sent
};

// One of his updates. The tick to send now, or nothing: at once on the first update on a map instance (entering,
// or moving to another), then each interval. An inactive update ends the instance and its timer, so entering again
// sends at once; the tick keeps counting (and wraps) for the whole session, which a new session or guid restarts.
// A relog through character select keeps the session and runs no update in between, so back on the same map
// instance the tick goes on and the first send waits for the running interval.
std::optional<std::uint32_t> Step(FeedState& state, Where const& where, std::uint32_t elapsedMs,
    std::uint32_t intervalMs);
}

#endif
