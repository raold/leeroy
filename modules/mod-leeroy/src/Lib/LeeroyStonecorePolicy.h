// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#ifndef MOD_LEEROY_STONECORE_POLICY_H
#define MOD_LEEROY_STONECORE_POLICY_H

#include <array>
#include <chrono>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

// The Stonecore's rules that need no game objects, so the unit tests can check them: the intro order, who the instance
// summons and where, its save, the Millhouse event's members, the teleporters, and the fights' arithmetic.
namespace Leeroy::Stonecore
{
// One line for each pull, wipe and kill: ids, counts and times only.
std::string EncounterLine(std::string_view boss, std::string_view event, std::uint32_t ms, unsigned alive,
    unsigned deaths);

// CPP's event index: how far the two intros have gone.
enum class EventIndex : std::uint32_t
{
    None = 0,
    CorborusIntro = 1,
    SlabhideIntro = 2
};

bool CorborusIntroAllowed(EventIndex index);
// Slabhide's intro waits for Corborus's (finding 4), unless Corborus is already dead.
bool SlabhideIntroAllowed(EventIndex index, bool corborusDone);

// Where the instance summons Corborus or Slabhide: where they stand before their intro, or where it leaves them.
enum class Spot : std::uint8_t
{
    Spawn,
    Respawn
};

Spot BossSpot(EventIndex index, EventIndex intro);
// Whether the instance summons a boss now: never once it is dead, nor while one is in the world.
bool SummonBoss(bool done, bool inWorld);
// A lost fight brings the boss back this long after it leaves.
inline constexpr std::chrono::seconds FailRespawn{30};

// A saved number that is no event index reads as none.
EventIndex EventIndexOf(std::uint32_t saved);

inline constexpr std::uint32_t SavedEventIndexAt = 0;
inline constexpr std::uint32_t SavedCount = 1;

// The instance saves the event index only through these, with itself as the store (its InstanceScript's persistent
// data), so the tests can round-trip the same calls on a store that behaves like the core's.
template <typename Store>
void DeclareSave(Store& store)
{
    store.SetPersistentDataCount(SavedCount);
}

template <typename Store>
void SaveEventIndex(Store& store, EventIndex index)
{
    store.StorePersistentData(SavedEventIndexAt, static_cast<std::uint32_t>(index));
}

template <typename Store>
EventIndex SavedEventIndex(Store const& store)
{
    return EventIndexOf(store.GetPersistentData(SavedEventIndexAt));
}

// The Millhouse event: Millhouse and his two formations, which the rows lead with these spawn ids.
inline constexpr std::uint32_t MillhouseEntry = 43391;
inline constexpr std::uint32_t MillhouseTrashFormation = 5403002;
inline constexpr std::uint32_t MillhouseLastGroupFormation = 5403075;

// Whether a creature is one the intro sends away, by entry and formation (0: none).
bool IsEventMember(std::uint32_t entry, std::uint32_t formation);
// Whether a member created again is sent away again: once the intro has run.
bool EventMemberStaysDown(EventIndex index);
inline constexpr std::chrono::milliseconds EventDespawnDelay{3000};
inline constexpr std::chrono::seconds EventDespawnRespawn = std::chrono::hours(24 * 7);

struct Point
{
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;
    float o = 0.0f;
};

// Where a teleporter trigger (Q5: 30002, 30003) sends a player; nowhere until Slabhide is dead.
std::optional<Point> TeleporterArrival(std::uint32_t trigger, bool slabhideDone);

// The auras a boss's fight leaves on players, which the instance takes off as the fight ends; none for anything else.
std::vector<std::uint32_t> const& PlayerAuras(std::uint32_t boss);

// Slabhide: the damage a hit does, which in the air stops at 1 health.
std::uint32_t AirborneDamage(bool flying, std::uint32_t health, std::uint32_t damage);

// Ozruk: the Bouncer Spikes, one for each seat of his vehicle 867 (MoP Classic's Vehicle table), stand this far off
// him at these follow angles.
inline constexpr std::size_t BouncerSpikeCount = 8;
inline constexpr float BouncerSpikeDistance = 3.0f;
std::array<float, BouncerSpikeCount> BouncerSpikeAngles();

// Azil: Force Grip squeezes its victim this often while she channels it.
inline constexpr std::chrono::milliseconds ForceGripSqueezeEvery{1200};

enum class GripStep : std::uint8_t
{
    Squeeze,
    Release
};

GripStep ForceGripTick(bool channeling, bool victimAlive);

// Azil: while she holds a victim, a grip spell no longer live (its cast bar failed at its end, its target was lost)
// has ended with no AI hook to say so: the victim goes free.
bool ForceGripLost(bool holding, bool gripLive);

// Azil: her Seismic Shards rise this high and hover; each launch takes the next one that rose.
inline constexpr std::size_t SeismicShardCount = 3;
inline constexpr float SeismicShardRise = 25.0f;
std::optional<std::size_t> NextShard(std::size_t launched, std::size_t risen);
}

#endif
