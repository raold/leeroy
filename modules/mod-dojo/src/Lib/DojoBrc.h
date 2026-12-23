// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Blackrock Caverns observer's pure parts: the lines the gate's judge (dojo/leeroy_dojo/realm/brc.py) reads, the
// C5 flicker window and the run each map 645 instance keeps; the pull tracker and the boss watch are DojoDungeon's.
// Training builds feed them from the world (src/Runtime/DojoBrcObserver.cpp).

#ifndef MOD_DOJO_BRC_H
#define MOD_DOJO_BRC_H

#include "DojoDungeon.h"

#include <array>
#include <cstddef>
#include <cstdint>
#include <deque>
#include <map>
#include <optional>
#include <set>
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

// The ids the observer reads, from mod-leeroy's Blackrock Caverns scripts (src/Dungeons/BlackrockCaverns), playerbots'
// BRC strategy (patches/mod-playerbots 0092) and the judge's FLAT_SPELLS; dojo/tests/test_brc_ids.py checks each against
// its source. The bosses' encounter numbers are the Boss order.
namespace Id
{
inline constexpr uint32_t Map = 645;
inline constexpr uint32_t RazData = 5;          // DATA_RAZ_THE_CRAZED: the instance's handle on Raz
inline constexpr uint32_t RazArea = 6;          // DATA_RAZ_LAST_AREA_INDEX: where Raz is
inline constexpr uint32_t RazAreaObsidius = 2;  // RAZ_AREA_INDEX_OBSIDIUS
inline constexpr uint32_t Romogg = 39665;
inline constexpr uint32_t Corla = 39679;
inline constexpr uint32_t Karsh = 39698;
inline constexpr uint32_t Obsidius = 39705;
inline constexpr uint32_t Zealot = 50284;
inline constexpr uint32_t EvolvedZealot = 39987;
inline constexpr uint32_t Warden = 40017;
inline constexpr uint32_t Chain = 40447;
inline constexpr uint32_t Skullcracker = 75543;
inline constexpr uint32_t CallForHelp = 82137;
inline constexpr uint32_t Evolution = 75697;
inline constexpr uint32_t TwilightEvolution = 75732;
inline constexpr uint32_t DarkCommand = 75823;
inline constexpr uint32_t SuperheatedArmour = 75846;
inline constexpr uint32_t Transformation = 76196;
inline constexpr uint32_t BeamLeaveStacks = 70;
inline constexpr std::array<uint32_t, 4> FlatSpells = { 76478, 76512, 77568, 76561 };
}  // namespace Id

// S5 (G10): the level whose XP a clear is judged by, the judge's XP_LEVEL.
inline constexpr uint32_t XpStimLevel = 81;

char const* BossName(Boss boss);
std::optional<Boss> BossFromName(std::string_view name);

using FightLine = Dungeon::FightLine<Boss>;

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

// A bot's Corla beam or Karsh tank plan, as playerbots' dojo patch 0005 reports it, and its kinds (BrcPlanHook::Kind).
enum class Plan : uint8_t
{
    Stay,
    Go,
    Stuck
};
inline constexpr uint8_t PlanBeam = 0;
inline constexpr uint8_t PlanKarsh = 1;
// Rom'ogg's, from the dojo's patch 0006: a damage dealer's chain plan (Go: it attacks a chain) and a bot's Skullcracker
// plan (Go: it runs out of the blow; Stuck: it is in reach and rooted). Round 0 counts them; C5 and the mech never see
// them.
inline constexpr uint8_t PlanChain = 2;
inline constexpr uint8_t PlanSkull = 3;

// Round 0 (registered 2026-12-22, before its run): what each Rom'ogg pull did, to choose the first tuning change after
// the failed gate. The judge reads none of these lines; the mech line keeps its own Rom'ogg counters unchanged.
//   dojo_brc_romogg    at each of his pull ends: kills, wipes and a pull lost at close, before the mech line
//   dojo_brc_skull     at each Skullcracker cast begun
//   dojo_brc_skull_hit for each player its blow hits
struct RomoggLine
{
    uint32_t instance;
    uint32_t pull;
    bool kill;
    uint64_t ms;
    uint32_t helpers;                   // the allies Call for Help hit, Rom'ogg left out
    uint32_t helpersFighting;           // ...of which already fighting as it began
    uint32_t chains;                    // the chains seen alive or dying in the pull
    uint32_t chainsKilled;
    std::vector<uint64_t> chainKillMs;  // each chain killed after a sighting: from its first sighting, in death order
    uint32_t skullBegun;                // Skullcracker casts begun (the mech's skull_casts counts those that went off)
    uint32_t skullHits;
    uint32_t chainBots;                 // bots whose chain plan went Go
    uint32_t runBots;                   // bots whose Skullcracker plan went Go
    uint32_t stuckBots;                 // bots whose Skullcracker plan went Stuck
};
std::string FormatRomogg(RomoggLine const& line);

struct SkullLine
{
    uint32_t instance;
    uint32_t pull;
    uint32_t cast;           // its number in the pull, from 1
    uint64_t atMs;           // from the tick that saw his engage
    uint32_t chainsUp;       // chains alive about him
    uint32_t inReach;        // players alive within the blow's reach
    uint32_t rootedInReach;  // ...of which rooted
};
std::string FormatSkull(SkullLine const& line);

struct SkullHitLine
{
    uint32_t instance;
    uint32_t pull;
    uint32_t cast;  // the cast begun last
    uint64_t player;
    double yards;   // from Rom'ogg
    bool rooted;
    uint32_t damage;  // before the hit lands: its damage, the health it met and that player's maximum
    uint32_t health;
    uint32_t maxHealth;
};
std::string FormatSkullHit(SkullHitLine const& line);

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

using Dungeon::BossEvent;
using Pulls = Dungeon::Pulls<Boss, BossCount>;
using BossWatch = Dungeon::BossWatch<Boss, BossCount>;
using Dungeon::OthersRemain;
using Dungeon::Present;
using Dungeon::Who;

// One map 645 instance, from its pool lines to its mech line: the runtime feeds it the world's events and logs the
// lines it returns. The counters the bars word "in every X kill" come from that boss's kill pull: the chain flags,
// Karsh's armour and stacks, Obsidius' transformations, Dark Command's kicks and the beam's hits on players. Each starts
// afresh at its boss's engage and is kept at its kill, so a wiped pull, or one the party leaves, gives nothing. Every
// other counter covers the whole run.
class Run
{
public:
    explicit Run(uint32_t instance) : instance(instance) { }
    uint32_t Instance() const { return instance; }

    // Each second: the bosses' encounter states, where Raz is, and whether dungeon-clear's leader is stalled with Raz
    // within 15 yd. Each pull that ends gives its fight line. Obsidius' first engage takes Raz's area and the wardens
    // dead so far; an engage starts that boss's pull counters afresh and a kill keeps them; Corla's end stops every
    // beam clock.
    std::vector<std::string> Tick(std::array<uint8_t, BossCount> const& states, uint32_t razArea, bool stallBesideRaz,
                                  uint64_t nowMs);
    // Counted in every open pull, up to the health the tank had: a killing blow's overkill is no loss.
    void TankDamage(uint32_t damage, uint32_t health, uint32_t maxHealth);
    void Cast(uint32_t casterEntry, uint32_t spell);        // a cast that went off
    void Interrupted(uint32_t casterEntry, uint32_t spell);  // a kick: the runtime passes only casts locked out by one
    // A player hit by The Skullcracker's blow: counted for the mech, and its dojo_brc_skull_hit line.
    std::vector<std::string> SkullHit(uint64_t player, double yards, bool rooted, uint32_t damage, uint32_t health,
                                      uint32_t maxHealth);
    void ChainUp(uint64_t chain, uint64_t nowMs);  // a Chains of Woe seen alive
    // Round 0. Call for Help comes as he engages, before the tick sees the engage, so what it does is kept for the pull
    // that ends next. A Skullcracker begun gives its dojo_brc_skull line.
    void CallForHelpBegins(std::vector<uint64_t> const& fightingNear);  // the allies in its reach already fighting
    void CallForHelpHit(std::vector<uint64_t> const& targets);          // the allies it hit, Rom'ogg left out
    std::vector<std::string> SkullcrackerBegins(uint32_t chainsUpNow, uint32_t inReach, uint32_t rootedInReach,
                                                uint64_t nowMs);
    void Evolved(uint64_t zealot);  // an evolved zealot seen, alive or not
    void Died(Who who, uint64_t nowMs);  // a player's death stops no beam clock: dying is not back
    // An aura applied or stacked (stacks: after it), with each aura effect's amount and the spell's stack cap (0 when
    // unknown). A FLAT spell's first stack on a player gives a flat line for each amount not seen before; nothing else
    // gives a line. A zealot's Evolution reaching its cap evolves it (Corla's evolution script turns it into 39987 on
    // that hit), so an evolution counts even when Corla's evade despawns it before the scan sees it.
    std::vector<std::string> AuraApplied(Who who, uint32_t spell, uint32_t stacks, std::vector<int32_t> const& amounts,
                                         uint64_t nowMs, uint32_t maxStacks = 0);
    // expired: it ran out, rather than being taken (at death, at 100 stacks, by a dispel).
    void AuraRemoved(Who who, uint32_t spell, uint32_t stacks, bool expired, uint64_t nowMs);
    void PlanChanged(uint64_t bot, uint8_t kind, Plan from, Plan to, uint64_t nowMs);
    // S5: a player entering, with its level, that level's XP to the next and the level cap; its first entry stands. A
    // player who entered at XpStimLevel below the cap gets an xp line at close, before the mech line, with the kill XP it
    // was given here (before any rested bonus), even none. At the cap no XP can come, so no line: no data, not a fail.
    void Entered(uint64_t player, uint32_t level, uint32_t needed, uint32_t cap);
    void XpGained(uint64_t player, uint32_t amount);
    // The party has gone: each pull still open is lost and every beam clock stops. Their fight lines, then the mech
    // line; nothing once closed.
    std::vector<std::string> Close(uint64_t nowMs);
    // The same, with the bosses' states as the instance has them when its last player leaves: read once more first,
    // so a boss dead in the second before is a kill rather than a lost pull.
    std::vector<std::string> Close(std::array<uint8_t, BossCount> const& states, uint32_t razArea, uint64_t nowMs);

private:
    struct Stretch
    {
        uint64_t start;
        uint64_t last;
    };
    void KeepKillPull(Boss boss);
    std::string RomoggEnded(FightLine const& line);
    uint32_t CurrentRomoggPull() const;  // the pull a Rom'ogg line belongs to: the open one, else the next
    void StopClock(uint64_t player, uint64_t nowMs);
    void StopClocks(uint64_t nowMs);

    uint32_t instance;
    bool closed = false;
    BossWatch watch;
    Pulls pulls;
    Mech mech;
    Flicker flicker;
    std::set<uint64_t> chainsUp;    // this Rom'ogg pull's
    std::set<uint64_t> chainsDead;
    // Round 0: what the Rom'ogg pull that ends next did, kept from his Call for Help to his pull's end.
    struct RomoggPull
    {
        std::set<uint64_t> fightingNear;
        std::set<uint64_t> helpers;
        std::map<uint64_t, uint64_t> chainSeen;  // its first sighting
        std::set<uint64_t> chainsDead;
        std::vector<uint64_t> chainKillMs;
        uint32_t skullBegun = 0;
        uint32_t skullHits = 0;
        std::set<uint64_t> chainBots;
        std::set<uint64_t> runBots;
        std::set<uint64_t> stuckBots;
    };
    RomoggPull romogg;
    uint32_t romoggPulls = 0;
    bool romoggOpen = false;
    uint64_t romoggStart = 0;
    uint32_t transformations = 0;   // this Obsidius pull's
    uint32_t karshArmour = 0;       // this Karsh pull's
    uint32_t karshStacks = 0;
    uint32_t kicks = 0;             // this Corla pull's
    uint32_t beamHits = 0;
    bool obsidiusEngaged = false;
    std::set<uint64_t> wardensDead;
    std::set<uint64_t> evolved;
    std::set<uint64_t> controlled;
    std::map<uint64_t, uint64_t> clocks;     // a player who left its beam at 70 stacks: when its Evolution ran out
    std::map<uint64_t, Stretch> stretches;   // a zealot feeding itself, nobody in its beam
    std::set<std::pair<uint32_t, int32_t>> flats;
    struct Entrant
    {
        uint32_t level;
        uint32_t needed;
        uint32_t cap;
        uint64_t gained;
    };
    std::map<uint64_t, Entrant> entrants;
};
}  // namespace Dojo::Brc

#endif
