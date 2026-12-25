// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The dungeon observers' shared pure parts (DojoBrc, DojoTott): each boss's pulls and the tank's loss in them, the
// watch that turns an instance's encounter states into engage, wipe and kill, who is still in an instance when a player
// leaves, and the number formats every dungeon's lines use; and their stimuli's (DojoBrcStim, DojoTottStim): the start
// command's words, the quick kill's clock and the auras a quick kill leaves. A dungeon's Lib names its bosses (an enum
// whose values are the instance's encounter numbers, 0 to N - 1) and instantiates the templates with them.

#ifndef MOD_DOJO_DUNGEON_H
#define MOD_DOJO_DUNGEON_H

#include <array>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace Dojo::Dungeon
{
enum class BossEvent : uint8_t
{
    Engage,
    Wipe,
    Kill
};

// One boss pull. The rate is the tank's loss in percent of its maximum health per second of the pull.
template <typename Boss>
struct FightLine
{
    Boss boss;
    uint32_t pull;
    bool kill;
    uint64_t ms;
    double tankLossPctPerSecond;
};

// A rate with two decimals; one below zero, not finite or too large to write is "invalid", which a judge reads as no
// data.
std::string Rate(double value);
std::string Bit(bool on);
// Whole seconds, rounded up: a bar on them never passes a time over it.
uint32_t WholeSeconds(uint64_t ms);

// Each boss's pulls, numbered from 1, at most one open at a time.
template <typename Boss, std::size_t N>
class Pulls
{
public:
    bool Engage(Boss boss, uint64_t nowMs)  // false when that boss's pull is already open
    {
        State& state = bosses[static_cast<std::size_t>(boss)];
        if (state.open)
            return false;
        state.open = true;
        state.start = nowMs;
        state.lossPct = 0.0;
        ++state.pulls;
        return true;
    }
    void TankLoss(Boss boss, uint32_t damage, uint32_t maxHealth)  // ignored with no open pull or no health
    {
        State& state = bosses[static_cast<std::size_t>(boss)];
        if (state.open && maxHealth > 0)
            state.lossPct += 100.0 * damage / maxHealth;
    }
    std::optional<FightLine<Boss>> End(Boss boss, bool kill, uint64_t nowMs)  // none when nothing is open
    {
        State& state = bosses[static_cast<std::size_t>(boss)];
        if (!state.open)
            return std::nullopt;
        state.open = false;
        uint64_t const ms = nowMs >= state.start ? nowMs - state.start : 0;
        double const seconds = static_cast<double>(ms > 0 ? ms : 1) / 1000.0;
        return FightLine<Boss>{ boss, state.pulls, kill, ms, state.lossPct / seconds };
    }
    void Clear() { bosses = {}; }

private:
    struct State
    {
        uint32_t pulls = 0;
        bool open = false;
        uint64_t start = 0;
        double lossPct = 0.0;
    };
    std::array<State, N> bosses{};
};

// Each boss's encounter state as the instance reports it (the core's EncounterState: 0 not started, 1 in progress,
// 2 fail, 3 done, 4 special, 5 to be decided), read on the map's update. The first reading is the starting point, not
// an event: a boss in progress or special then (a pull already under way) is ignored until it first reaches not started,
// fail or done, so no pull starts mid-fight. One still to be decided has no creature loaded yet, so nobody has pulled
// it: in progress at the next reading is its pull. In progress opens a pull; done after it is a kill, not started or
// fail a wipe; a script's other states keep it open. A boss done without a pull the watch saw start is no event: no
// fight is invented.
// The core's EncounterState values the watch reads; named here, not in Observe, so no local hides a caller's own names.
namespace Encounter
{
inline constexpr uint8_t NotStarted = 0;
inline constexpr uint8_t InProgress = 1;
inline constexpr uint8_t Fail = 2;
inline constexpr uint8_t Done = 3;
inline constexpr uint8_t ToBeDecided = 5;
}  // namespace Encounter

template <typename Boss, std::size_t N>
class BossWatch
{
public:
    // The starting point, if the watch has none yet.
    void Start(std::array<uint8_t, N> const& states)
    {
        if (started)
            return;
        started = true;
        for (std::size_t i = 0; i < N; ++i)
            ignoring[i] = !Settled(states[i]) && states[i] != Encounter::ToBeDecided;
    }
    std::vector<std::pair<Boss, BossEvent>> Observe(std::array<uint8_t, N> const& states)
    {
        std::vector<std::pair<Boss, BossEvent>> events;
        if (!started)
        {
            Start(states);
            return events;
        }
        for (std::size_t i = 0; i < N; ++i)
        {
            Boss const boss = static_cast<Boss>(i);
            uint8_t const state = states[i];
            if (ignoring[i])
                ignoring[i] = !Settled(state);
            else if (!open[i])
            {
                if (state == Encounter::InProgress)
                {
                    open[i] = true;
                    events.emplace_back(boss, BossEvent::Engage);
                }
            }
            else if (state == Encounter::Done)
            {
                open[i] = false;
                events.emplace_back(boss, BossEvent::Kill);
            }
            else if (state == Encounter::NotStarted || state == Encounter::Fail)
            {
                open[i] = false;
                events.emplace_back(boss, BossEvent::Wipe);
            }
        }
        return events;
    }
    void Clear()
    {
        started = false;
        open = {};
        ignoring = {};
    }

private:
    // Not started, fail or done: no pull under way.
    static bool Settled(uint8_t state)
    {
        return state == Encounter::NotStarted || state == Encounter::Fail || state == Encounter::Done;
    }

    bool started = false;
    std::array<bool, N> open{};
    std::array<bool, N> ignoring{};
};

// A player on the map's list when one leaves. A far teleport takes a player out of the world before the leave hook,
// but its map reference is dropped only when the teleport is acknowledged, so dungeon-clear's five, sent home in one
// loop, are all still listed at each leave.
struct Present
{
    uint64_t guid;
    bool inWorld;
};
// Whether anyone but the leaving player is still in the instance: listed and in the world.
bool OthersRemain(std::vector<Present> const& present, uint64_t leaving);

// A unit as a run sees it; a player has no entry.
struct Who
{
    uint64_t guid;
    uint32_t entry;
    bool IsPlayer() const { return entry == 0; }
};

// A stimulus's start command: its words (split on spaces and tabs), its token (1-64 of a-z, 0-9 and '-') and an
// instance id (decimal, 1 to 4294967295).
std::vector<std::string_view> Words(std::string_view args);
bool ValidToken(std::string_view token);
std::optional<uint32_t> InstanceId(std::string_view text);

// A quick kill comes two seconds after the first sight of the pull, inside the registered five; the auras are counted
// one second after it. A kill the world's ticks made later than five seconds is no quick kill.
inline constexpr uint64_t QuickKillAfterMs = 2000;
inline constexpr uint64_t QuickKillLimitMs = 5000;
inline constexpr uint64_t QuickSampleMs = 1000;
static_assert(QuickKillAfterMs < QuickKillLimitMs, "the kill comes inside the registered 5 s");

class QuickKill
{
public:
    void Engaged(uint64_t nowMs);          // the first sight of the pull; later calls change nothing
    bool KillDue(uint64_t nowMs) const;    // engaged, not yet killed, QuickKillAfterMs gone
    void Killed(uint64_t nowMs);
    bool InTime() const;                   // killed no later than QuickKillLimitMs after the engage
    bool SampleDue(uint64_t nowMs) const;  // killed, QuickSampleMs gone
    // The kill's time after the engage; none before the kill, or if the clock went back.
    std::optional<uint64_t> KillMs() const;

private:
    std::optional<uint64_t> engaged;
    std::optional<uint64_t> killed;
};

// A quick kill's reading: for each player the auras it has (any order, repeats allowed), how many of the boss's
// PlayerAuras they hold between them, each counted once a player.
uint32_t AurasLeft(std::vector<std::vector<uint32_t>> const& players, std::vector<uint32_t> const& bossAuras);

// Spots on the ground about a centre, which a stimulus's runtime makes candidates of (ground, line of sight and a
// path, as it finds them), for Blackrock Caverns' and Throne of the Tides' stimuli.
struct Spot
{
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;
};
// count spots on a circle of the radius around the centre, the first due east (+x), counter-clockwise; z the centre's.
std::vector<Spot> Ring(Spot center, float radius, unsigned count);
struct Candidate
{
    Spot at;
    bool reachable = false;
};

// A quick kill's hazard exit: after the kill the fixture leaves every live hazard (a creature's persistent area aura's
// pool, or a creature's enemy area aura such as Ghur'sha's Mind Fog, each read as a pool of its radius), so the count
// reads what the kill left on a player standing in none: a hazard puts its aura back on whoever stands in it. The exit
// is the first reachable candidate at least each pool's radius plus the margin from its centre, across the ground,
// height aside. The runtime's first candidate is the fixture's own spot, so a fixture clear of every pool stays. None
// leaves no reading (no_pool_exit).
struct Pool
{
    Spot at;
    float radius = 0.0f;
};
inline constexpr float PoolMargin = 5.0f;
std::optional<std::size_t> ExitSpot(std::vector<Candidate> const& candidates, std::vector<Pool> const& pools,
                                    float margin = PoolMargin);

// A quick kill's tick, read just before the kill. No line unless the boss is still in its fight and every one of its
// PlayerAuras the kill puts on the fixture landed.
struct KillMoment
{
    bool bossInFight = false;       // alive, engaged and not evading
    std::vector<uint32_t> missing;  // the boss's PlayerAuras the fixture lacks
    bool charmed = false;           // recorded only: Corla's 75732 and Ghur'sha's Enslave charm him by design
};
std::string_view KillFailure(KillMoment const& moment);  // boss_left_before_kill, aura_not_landed
}  // namespace Dojo::Dungeon

#endif
