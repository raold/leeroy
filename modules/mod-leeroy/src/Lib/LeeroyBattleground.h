// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#ifndef MOD_LEEROY_LEEROY_BATTLEGROUND_H
#define MOD_LEEROY_LEEROY_BATTLEGROUND_H

// The battleground capture's pure half: the bg_* event lines, the update throttle and his `.bot` arguments. The game
// side (LeeroyEvents.cpp, LeeroyOwnerFlag.cpp) reads the core's battleground and scores into a Snapshot. No core types.

#include "LeeroyProtocol.h"

#include <atomic>
#include <cstddef>
#include <cstdint>
#include <mutex>
#include <optional>
#include <string>
#include <string_view>
#include <unordered_map>
#include <unordered_set>
#include <vector>

namespace Leeroy::Battleground
{
// A row's and a join's team, as the core's TeamId numbers them (TEAM_ALLIANCE 0, TEAM_HORDE 1); any other is "none".
inline constexpr std::uint8_t kAlliance = 0;
inline constexpr std::uint8_t kHorde = 1;

// Leeroy.Battleground.UpdateMs: the shortest time between two bg_update lines of one battleground.
inline constexpr std::uint32_t kDefaultUpdateMs = 5000;
inline constexpr std::uint32_t kMinUpdateMs = 1000;
inline constexpr std::uint32_t kMaxUpdateMs = 60000;

// One tracked player's scoreboard line. objectives: the type's own columns in the scoreboard's order (README,
// "Battlegrounds"): WSG flag captures, returns; AB and IC bases assaulted, defended; EotS flag captures; AV graveyards
// assaulted, defended, towers assaulted, defended, mines captured; SotA demolishers, gates destroyed.
struct ScoreRow
{
    std::uint32_t guid = 0;
    std::uint8_t team = 0;
    std::uint32_t killingBlows = 0, honorableKills = 0, deaths = 0, bonusHonor = 0, damageDone = 0, healingDone = 0;
    std::vector<std::uint32_t> objectives;
};

// One battleground now: bgType the type it plays (the core's GetBgTypeID(true), never Random), elapsedMs the core's
// own match clock (GetStartTime), and the rows of its tracked players only.
struct Snapshot
{
    std::uint32_t instanceId = 0, bgType = 0, mapId = 0, elapsedMs = 0, allianceScore = 0, hordeScore = 0;
    std::vector<ScoreRow> rows;
};

std::string_view TeamName(std::uint8_t team);

// Each returns one line without '\n' carrying "v":1, "type", "ts".
std::string EncodeStart(std::int64_t ts, std::uint32_t instanceId, std::uint32_t bgType, std::uint32_t mapId);
std::string EncodeJoin(std::int64_t ts, std::uint32_t instanceId, std::uint32_t bgType, std::uint32_t guid,
    std::uint8_t team);
std::string EncodeLeave(std::int64_t ts, std::uint32_t instanceId, std::uint32_t guid);
std::string EncodeUpdate(std::int64_t ts, Snapshot const& s);
std::string EncodeScore(std::int64_t ts, Snapshot const& s, BgWinner winner);

// Everything a bg_update says but its clock: equal fingerprints mean nothing on the scoreboard moved.
std::uint64_t Fingerprint(Snapshot const& s);

// When a battleground's next bg_update is due: once periodMs passed since its last one, and only when its
// fingerprint changed. Any thread (battleground updates, map threads, the world thread): a mutex inside.
class UpdateThrottle
{
public:
    explicit UpdateThrottle(std::uint32_t periodMs);

    // True, and remembered as sent, when instanceId has none yet, or periodMs passed since its last and the
    // fingerprint differs from it.
    bool Due(std::uint32_t instanceId, std::uint64_t nowMs, std::uint64_t fingerprint);
    void Forget(std::uint32_t instanceId);
    void SetPeriod(std::uint32_t periodMs);   // a config reload; the sent times are kept

private:
    struct Sent
    {
        std::uint64_t atMs = 0;
        std::uint64_t fingerprint = 0;
    };

    std::mutex _mutex;
    std::uint32_t _periodMs;
    std::unordered_map<std::uint32_t, Sent> _sent;
};

// How often a held battleground's scoreboard is read for a bg_update, in its own update time (the core updates
// battlegrounds every world tick).
inline constexpr std::uint32_t kReadMs = 1000;

// The battlegrounds that hold a tracked player, by instance: filled by AddPlayer, emptied by RemovePlayerAtLeave and
// End. Only a held battleground publishes. Any thread (map threads, the world thread): a mutex inside; Empty() is a
// lock-free hint for the per-tick hook.
class Attendance
{
public:
    bool Join(std::uint32_t instanceId, std::uint32_t guid);    // true when guid was not held there yet
    bool Leave(std::uint32_t instanceId, std::uint32_t guid);   // true when guid was held there; the last one forgets it
    bool End(std::uint32_t instanceId);                         // forgets it; true when it held anyone
    bool Holds(std::uint32_t instanceId) const;
    bool Empty() const { return _held.load(std::memory_order_relaxed) == 0; }
    // An update of a held battleground, diffMs after its last: true when its scoreboard is due a read (at once after
    // the first join, then every kReadMs).
    bool Read(std::uint32_t instanceId, std::uint32_t diffMs);

private:
    struct Instance
    {
        std::unordered_set<std::uint32_t> guids;
        std::uint32_t sinceReadMs = kReadMs;
    };

    mutable std::mutex _mutex;
    std::unordered_map<std::uint32_t, Instance> _instances;
    std::atomic<std::size_t> _held{0};
};

// `.bot [name]`: empty (or blank) is "" (no name), one word is that name, more than one is nullopt.
std::optional<std::string> ParseBotMomentArgs(std::string_view args);
}

#endif
