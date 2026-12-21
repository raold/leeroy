// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Blackrock Caverns observer's pure parts: the lines the gate's judge (dojo/leeroy_dojo/realm/brc.py) reads, the
// C5 flicker window and the pull tracker. Training builds feed them from the world.

#ifndef MOD_DOJO_BRC_H
#define MOD_DOJO_BRC_H

#include <array>
#include <cstddef>
#include <cstdint>
#include <deque>
#include <map>
#include <optional>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace Dojo::Brc
{
enum class Boss : uint8_t
{
    Romogg,
    Corla,
    Karsh,
    Beauty,
    Obsidius
};
inline constexpr std::size_t BossCount = 5;

char const* BossName(Boss boss);
std::optional<Boss> BossFromName(std::string_view name);

// One boss pull. The rate is the tank's loss in percent of its maximum health per second of the pull.
struct FightLine
{
    Boss boss;
    uint32_t pull;
    bool kill;
    uint64_t ms;
    double tankLossPctPerSecond;
};

// A rate below zero, not finite or too large to write is written "invalid", which the judge reads as no data.
std::string FormatFight(FightLine const& line);

// The judge's MECH_COUNTERS, in its order.
enum class MechId : std::size_t
{
    ChainUp,
    ChainFirst,
    SkullCasts,
    SkullHits,
    ZealotsEvolved,
    MindControlled,
    KarshArmour,
    KarshStacksMax,
    Obsidius69,
    Obsidius34,
    DarkCommandInterrupts,
    RazArea2,
    RazStallNear,
    WardensDeadAtEngage,
    BeamLeft,
    BeamReturnSMax,
    ZealotUnbeamedSMax,
    FlickerMax10s,
    BeamOnPlayer,
    TankReleased,
    Count
};

inline constexpr std::array<char const*, std::size_t(MechId::Count)> MechNames = {
    "chain_up", "chain_first", "skull_casts", "skull_hits", "zealots_evolved", "mind_controlled", "karsh_armour",
    "karsh_stacks_max", "obsidius_69", "obsidius_34", "dark_command_interrupts", "raz_area2", "raz_stall_near",
    "wardens_dead_at_engage", "beam_left", "beam_return_s_max", "zealot_unbeamed_s_max", "flicker_max_10s",
    "beam_on_player", "tank_released"
};
static_assert(
    [] {
        for (char const* name : MechNames)
            if (!name)
                return false;
        return true;
    }(),
    "every mech counter has a name");

struct Mech
{
    std::array<uint32_t, std::size_t(MechId::Count)> values{};

    void Add(MechId id, uint32_t n = 1) { values[std::size_t(id)] += n; }
    void Raise(MechId id, uint32_t value)
    {
        if (value > values[std::size_t(id)])
            values[std::size_t(id)] = value;
    }
    void Flag(MechId id, bool on) { values[std::size_t(id)] = on ? 1 : 0; }
};

// The pool and mech lines open and close a run's span; both name the instance, which the runner pairs with the dc
// record (the judge does not read it).
std::string FormatMech(uint32_t instance, Mech const& mech);

struct PoolLine
{
    uint32_t instance;
    uint32_t pool;
    uint32_t spawned;
    uint32_t limit;
    std::vector<uint32_t> entries;
};

std::string FormatPool(PoolLine const& line);
std::string FormatFlat(uint32_t spell, int32_t amount);
std::string FormatWipeStim(bool restart, bool obsidiusAttackable, bool engaged);
std::string FormatQuickKillStim(Boss boss, uint32_t aurasLeft);
std::string FormatPuppyStim(bool beautyOut, uint32_t pulls);
std::string FormatXpStim(uint32_t level, uint32_t gained, uint32_t needed);

// A bot's Corla beam or Karsh tank plan, as playerbots' dojo patch 0005 reports it.
enum class Plan : uint8_t
{
    Stay,
    Go,
    Stuck
};

// C5: the most changes between Go and Stuck that one bot's plan of one kind made in any 10 s. A change exactly 10 s
// before another is outside its window.
class Flicker
{
public:
    void Note(uint64_t bot, uint8_t kind, Plan from, Plan to, uint64_t nowMs);
    uint32_t Max() const { return most; }
    void Clear();

private:
    std::map<std::pair<uint64_t, uint8_t>, std::deque<uint64_t>> recent;
    uint32_t most = 0;
};

// Each boss's pulls, numbered from 1, at most one open at a time.
class Pulls
{
public:
    bool Engage(Boss boss, uint64_t nowMs);  // false when that boss's pull is already open
    void TankLoss(Boss boss, uint32_t damage, uint32_t maxHealth);  // ignored with no open pull or no health
    std::optional<FightLine> End(Boss boss, bool kill, uint64_t nowMs);  // none when nothing is open
    void Clear();

private:
    struct State
    {
        uint32_t pulls = 0;
        bool open = false;
        uint64_t start = 0;
        double lossPct = 0.0;
    };
    std::array<State, BossCount> bosses{};
};
enum class BossEvent : uint8_t
{
    Engage,
    Wipe,
    Kill
};

// Each boss's encounter state as the instance reports it (the core's EncounterState: 0 not started, 1 in progress,
// 2 fail, 3 done, 4 special, 5 to be decided), read on the map's update. The first reading is the starting point, not
// an event: a boss in any other state then (a pull already under way) is ignored until it first reaches not started,
// fail or done, so no pull starts mid-fight. In progress opens a pull; done after it is a kill, not started or fail a
// wipe; a script's other states keep it open. A boss done without a pull the watch saw start is no event: no fight is
// invented.
class BossWatch
{
public:
    std::vector<std::pair<Boss, BossEvent>> Observe(std::array<uint8_t, BossCount> const& states);
    void Clear();

private:
    bool started = false;
    std::array<bool, BossCount> open{};
    std::array<bool, BossCount> ignoring{};
};
}  // namespace Dojo::Brc

#endif
