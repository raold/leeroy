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
inline constexpr uint32_t ChainsChannel = 75441;  // the chain's self-channel, applied as it is summoned
inline constexpr uint32_t Skullcracker = 75543;
inline constexpr uint32_t CallForHelp = 82137;
inline constexpr uint32_t Evolution = 75697;
inline constexpr uint32_t TwilightEvolution = 75732;
inline constexpr uint32_t DarkCommand = 75823;
inline constexpr uint32_t SuperheatedArmour = 75846;
inline constexpr uint32_t Transformation = 76196;
// Round 2: the later bosses' counters (mod-leeroy's Beauty.cpp, Obsidius.cpp, Karsh.cpp).
inline constexpr uint32_t MagmaBlast = 76070;            // a Magma Spit missile's splash, cast by the Spit's target
inline constexpr uint32_t TerrifyingRoar = 76028;
inline constexpr uint32_t BerserkerCharge = 76030;
inline constexpr uint32_t PupBreath = 76665;             // Little Big Flame Breath
inline constexpr uint32_t CrepuscularVeil = 76189;  // on players, healing taken down; the shadows' 76190 stacks it
inline constexpr uint32_t HeatWave = 75851;
inline constexpr uint32_t Shadow = 40817;  // Obsidius' shadows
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
// NoPath and Unsearched are Skullcracker plans alone (the dojo's 0007).
enum class Plan : uint8_t
{
    Stay,
    Go,
    Stuck,
    NoPath,
    Unsearched
};
inline constexpr uint8_t PlanBeam = 0;
inline constexpr uint8_t PlanKarsh = 1;
// Rom'ogg's, from the dojo's patch 0006: a damage dealer's chain plan (Go: it attacks a chain) and a bot's Skullcracker
// plan (Go: it runs out of the blow; Stuck: it is in reach and rooted). Round 0 counts them; C5 and the mech never see
// them. Round 2 (the dojo's 0007, on playerbots 0100): NoPath, its escape search found no checked way out, and
// Unsearched, it was never searched in the cast; in both the old step-out runs, and both count among the bots that ran.
inline constexpr uint8_t PlanChain = 2;
inline constexpr uint8_t PlanSkull = 3;

// The bots' Skullcracker danger zone, 2D from Rom'ogg: playerbots' SKULLCRACKER_SAFE, which test_brc_ids.py keeps
// equal. 0092 set it to 16 yd; 0100 moved it to 17 (PM ruling 2026-12-23, before round 2's runs). The blow itself
// reaches 12 yd, 3D.
inline constexpr float BotDangerYards = 17.0f;

// A player's role as playerbots reads it (PlayerbotAI::IsTank, IsHeal), written t, h or d.
enum class Role : uint8_t
{
    Tank,
    Healer,
    Dps
};

// Round 0 (registered 2026-12-22, before its run; review r1's additions before its rebuild): what each Rom'ogg pull
// did, to choose the first tuning change after the failed gate. The judge reads none of these lines; the mech line keeps
// its own Rom'ogg counters unchanged.
//   dojo_brc_chain        one per chain at his pull end, in the order they came, before the romogg line
//   dojo_brc_romogg       at each of his pull ends: kills, wipes and a pull lost at close, before the mech line
//   dojo_brc_skull        at each Skullcracker cast begun
//   dojo_brc_skull_hit    for each player its blow hits, as the blow is worked out
//   dojo_brc_skull_landed at each Skullcracker that goes off, its blow done
// Every time is from his engage: Call for Help's cast begun, which his engage starts (clock=cfh), or else the tick that
// saw the engage (clock=tick, up to a second late).
struct RomoggLine
{
    uint32_t instance;
    uint32_t pull;
    bool kill;
    uint64_t ms;
    bool clockExact;           // the pull's clock started at Call for Help (cfh), not at the tick (tick)
    uint32_t helpers;          // the allies Call for Help hit, Rom'ogg left out
    uint32_t helpersFighting;  // ...of which already fighting as it began
    uint32_t chains;           // the chains up in the pull (each has its chain line)
    uint32_t chainsKilled;
    uint32_t skullBegun;       // Skullcracker casts begun
    uint32_t skullLanded;      // ...that went off: a cast cut short by a wipe or an evade never lands
    uint32_t skullHits;
    uint32_t chainBots;  // damage dealers whose chain plan went Go: alive, rooted, a chain within 40 yd (who hit one is
                         // the chain lines')
    uint32_t runBots;    // bots whose Skullcracker plan went Go, NoPath or Unsearched
    uint32_t stuckBots;  // bots whose Skullcracker plan went Stuck
};
std::string FormatRomogg(RomoggLine const& line);

// How a chain's up time is known: its channel's aura as it is summoned (aura), a sighting by the 1 s scan (scan), or
// only its first damage or its death (late).
enum class ChainAnchor : uint8_t
{
    Aura,
    Scan,
    Late
};

// A chain ends at its death (killed), else at its channel's end, else at its pull's end.
enum class ChainEnd : uint8_t
{
    Death,
    Channel,
    Pull
};

// Round 1: how a chain's channel ended, from its aura's removal mode. The core's interrupt (Spell::cancel, by another)
// removes it by cancel; its natural end lets it expire. Anything else, or unproven, is other.
enum class ChannelCause : uint8_t
{
    Expired,
    Interrupted,
    Other
};

// Round 1: a chain's diagnostics are read this long after it came up.
inline constexpr uint64_t ChainSnapMs = 2000;

struct ChainLine
{
    uint32_t instance;
    uint32_t pull;
    uint32_t chain;    // its number in the pull, from 1, in the order they came
    uint64_t upMs;     // from his engage
    uint64_t endMs;
    ChainEnd end;
    ChainAnchor anchor;
    std::optional<uint32_t> dpsAlive;  // damage dealers alive as it came; none on a late line (written -1)
    uint32_t dpsHit;                   // ...who damaged it, a pet's damage its owner's
    bool tankHit;
    bool healHit;
    uint64_t dmgDps;  // the damage it took, after mitigation, by role
    uint64_t dmgTank;
    uint64_t dmgHealer;
    // Round 1 (registered 2026-12-23, before its run), written after dmg_h. end_cause: killed at its death, else its
    // channel's cause (channel_end, interrupted, other), else other at its pull's end.
    ChannelCause channelCause = ChannelCause::Other;
    std::optional<uint64_t> firstDpsMs;  // from its up time to that role's first damage on it; none written -1
    std::optional<uint64_t> firstTankMs;
    std::optional<uint64_t> firstHealerMs;
    std::optional<uint32_t> onChain;   // read ChainSnapMs after it came up: living players whose target it is
    std::optional<uint32_t> meleeFar;  // ...rooted melee farther than melee reach from it
    std::optional<uint32_t> noLos;     // ...living players without line of sight to it; none: gone by then, -1
    uint32_t healBreaks = 0;     // a healer's chain plan going Go to Stay while it was up
    uint32_t rangedOnChain = 0;  // rooted melee, out of melee reach, whose spell at it went off while it was up
    uint32_t burstOnChain = 0;   // players who cast a held boost (playerbots' ChainBurstNames) or a trinket while it was up
};
std::string FormatChain(ChainLine const& line);

struct SkullLine
{
    uint32_t instance;
    uint32_t pull;
    uint32_t cast;           // its number in the pull, from 1
    uint64_t atMs;           // from his engage
    uint32_t chainsUp;       // chains alive about him
    uint32_t alive;          // players alive
    uint32_t inReach;        // ...within the blow's reach (3D, centre to centre, as the core's area check)
    uint32_t rootedInReach;  // ...of which rooted
    uint32_t inDanger;       // ...within the bots' 16 yd danger zone (2D, playerbots' SKULLCRACKER_SAFE)
};
std::string FormatSkull(SkullLine const& line);

struct SkullHitLine
{
    uint32_t instance;
    uint32_t pull;
    uint32_t cast;  // the cast begun last
    uint64_t player;
    Role role;
    double yards;             // from Rom'ogg, 3D
    bool rooted;
    std::optional<Plan> plan;  // its last Skullcracker plan, none if it never changed
    uint32_t rawDamage;       // before armour, block, resilience and absorbs: lethality is the landed line's
    uint32_t health;          // the health it met, and that player's maximum
    uint32_t maxHealth;
    // Round 2 (registered 2026-12-23, before its run): for a victim free at the hit, how long before it and how far from
    // Rom'ogg (3D, as yards) it last lost a root in this pull; none (written -1) if rooted at the hit or never rooted.
    std::optional<uint64_t> freeMs = std::nullopt;
    std::optional<double> ydAtFree = std::nullopt;
};
std::string FormatSkullHit(SkullHitLine const& line);

// At each Skullcracker that goes off: 75543's cast hook comes after its blow (75428, cast at 75543's launch) is done,
// so the hits and their deaths are in and positions and roots are as the blow found them. A victim counts with the root
// and yards of its hit, and as alive when the blow came, even if it killed it.
struct SkullLandedLine
{
    uint32_t instance;
    uint32_t pull;
    uint32_t cast;
    uint64_t atMs;
    uint32_t alive;          // alive when the blow came
    uint32_t inReach;
    uint32_t rootedInReach;
    uint32_t freeOut;        // out of reach and not rooted
    uint32_t rootedOut;      // out of reach, rooted
    uint32_t hits;
    uint32_t killed;         // victims dead after it, by role
    uint32_t killedTank;
    uint32_t killedHealer;
    uint32_t killedDps;
    uint32_t diedInCast;     // players who died while it was cast, none of them its victims
};
std::string FormatSkullLanded(SkullLandedLine const& line);

// Round 2 (PM ruling 2026-12-23): the killing-blow line, one per member death in a run. The blow is the last hit that
// landed on the member, its kind from the hook that came before its damage for the same attacker (melee, spell or dot),
// none when no such hook came; the killer is the one the core passed to the death. Ids and counts only.
enum class BlowKind : uint8_t
{
    None,
    Melee,
    Spell,
    Dot
};
inline constexpr uint64_t DeathWindowMs = 5000;  // the damage and healing before a death that its line sums
inline constexpr std::size_t DeathTopSources = 4;
inline constexpr uint64_t ShadowReadMs = 6000;  // Obsidius' shadows read this long after each Transformation
inline constexpr uint64_t ReheatGapMs = 2000;   // a Superheated stack this long after the last starts a new reheat
inline constexpr std::size_t ShadowTransformations = 2;  // normal: at 69% and 34%

// What a hit or a killer is filed under: a creature's entry, or its owner's when a creature or a player owns it (a pet,
// a totem, a guardian). 0 is a player; FiledEnvironment is harm whose attacker is the victim itself (lava, a fall, its
// own spell's backlash), env; FiledNobody is harm with no attacker at all (a DoT outliving its caster), none, as a
// death with no killer is.
inline constexpr uint32_t FiledEnvironment = 0xFFFFFFFFu;
inline constexpr uint32_t FiledNobody = 0xFFFFFFFEu;
uint32_t FiledUnder(uint32_t entry, std::optional<uint32_t> owner);

struct DeathLine
{
    uint32_t instance;
    uint32_t pull;                   // the open boss pull's number, 0 for none
    std::optional<Boss> boss;        // none: no pull open
    std::optional<uint64_t> atMs;    // from that pull's engage, as the tick saw it; none written -1
    uint64_t player;                 // the member's guid
    Role role;
    std::optional<uint32_t> killer;  // filed under (0: a player); none: no killer (a fall, the environment)
    BlowKind blow;
    uint32_t blowSpell;
    uint32_t blowDamage;
    uint32_t overkill;               // that hit past the health it met
    std::vector<std::pair<std::string, uint64_t>> taken;  // the top sources of its last DeathWindowMs, most first
    uint64_t takenOther;                                  // ...and the rest
    uint64_t heal5;                  // healing it took in that window
    uint32_t alive;                  // members alive after it
};
std::string FormatDeath(DeathLine const& line);
// Round 2: the spells and the member auras the later bosses' counters read; the observer checks a spell or an aura
// against these before it takes the lock or a member's role.
bool CountsLaterSpell(uint32_t spell);
bool CountsMemberAura(uint32_t spell);

// A player as a Skullcracker finds it when it goes off.
struct LandedPlayer
{
    uint64_t guid;
    bool alive;
    double yards;  // from Rom'ogg, 3D
    bool rooted;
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
    void Cast(uint32_t casterEntry, uint32_t spell, uint64_t nowMs = 0);  // a cast that went off
    void Interrupted(uint32_t casterEntry, uint32_t spell);  // a kick: the runtime passes only casts locked out by one
    // A player hit by The Skullcracker's blow, as the blow is worked out: counted for the mech, and its
    // dojo_brc_skull_hit line with its role, its last Skullcracker plan and, free at the hit, its last root's end.
    std::vector<std::string> SkullHit(uint64_t player, Role role, double yards, bool rooted, uint32_t rawDamage,
                                      uint32_t health, uint32_t maxHealth, uint64_t nowMs);
    // Round 2: a player lost a root (an aura that roots, removed) in Rom'ogg's open pull, this far from him (3D); the last
    // one in the pull stands. Outside his pull it is ignored, and so is a root its death removed (byDeath).
    void RootDropped(uint64_t player, double yards, uint64_t nowMs, bool byDeath = false);
    // A Chains of Woe up: at its channel's aura (exact, applied as it is summoned), else a sighting by the scan. The
    // first knowledge of a chain stands, so a dead chain is never up again. dpsAlive: damage dealers alive as it came.
    void ChainUp(uint64_t chain, uint64_t nowMs, uint32_t dpsAlive = 0, bool exact = false);
    void ChainChannelEnded(uint64_t chain, uint64_t nowMs, ChannelCause cause = ChannelCause::Other);
    // Damage a player, or its pet (the owner's), did to a chain, after mitigation. A chain first known by its damage,
    // or its death, is up from then (late).
    void ChainDamaged(uint64_t chain, uint64_t player, Role role, uint32_t damage, uint64_t nowMs);
    // Round 1. The chains up at least ChainSnapMs, still up and not yet read; the first reading of each stands.
    std::vector<uint64_t> ChainsToSnap(uint64_t nowMs) const;
    void ChainSnapped(uint64_t chain, uint32_t onChain, uint32_t meleeFar, uint32_t noLos);
    // A rooted melee player's spell at a chain, out of melee reach, gone off; counted while the chain is up.
    void ChainShot(uint64_t chain, uint64_t player);
    // A player cast a held boost or a trinket: counted for every chain up.
    void BurstCast(uint64_t player);
    // Round 0. Call for Help comes as he engages, before the tick sees the engage, so what it does is kept for the pull
    // that ends next, and its cast begun starts that pull's clock. A Skullcracker begun gives its dojo_brc_skull line,
    // one gone off its dojo_brc_skull_landed line.
    void CallForHelpBegins(std::vector<uint64_t> const& fightingNear, uint64_t nowMs);  // allies in reach fighting
    void CallForHelpHit(std::vector<uint64_t> const& targets);  // the allies it hit, Rom'ogg left out
    std::vector<std::string> SkullcrackerBegins(uint32_t chainsUpNow, uint32_t alive, uint32_t inReach,
                                                uint32_t rootedInReach, uint32_t inDanger, uint64_t nowMs);
    // Every player on the map; reach: the blow's.
    std::vector<std::string> SkullcrackerLanded(std::vector<LandedPlayer> const& players, double reach, uint64_t nowMs);
    // An evolved zealot the scan saw, alive or not, and who summoned it: it counts only as Corla's own summon (summoner
    // her guid, never 0), seen in her encounter. Map 645 keeps evolved zealots on patrol of its own.
    void Evolved(uint64_t zealot, uint64_t summoner, uint64_t corla);
    // Round 2 (PM ruling 2026-12-23): the later bosses' counters, diagnostic only. Each counts in its own boss's open
    // pull only and gives that pull's line as it ends, after its fight line (dojo_brc_beauty, dojo_brc_obsidius,
    // dojo_brc_karsh). A spell's damage worked out on a member (before absorbs), with its caster:
    void LaterSpellHit(uint32_t spell, uint64_t caster, Role role, uint64_t victim, uint32_t rawDamage);
    void MemberAura(uint32_t spell, Role role, uint32_t stacks);  // an aura applied or stacked on a member
    // A hit with damage worked out on a shadow by a member or its pet (role: the owner's), one per attacker, shadow and
    // game-time ms, since a player's swing works out two damage parts: a bound on the procs that can turn a shadow, not
    // their count, since it takes misses too, and several hits by one attacker on one shadow in one tick count once.
    // A Veil applied or stacked (MemberAura) is a shadow's landed melee hit.
    void ShadowStruck(uint64_t attacker, uint64_t shadow, Role role, uint64_t nowMs);
    // Each second: each shadow's victim's role, none when it has none or it is not a member. The first reading with a
    // victim is the engage's; the first at least ShadowReadMs after each Transformation, that one's.
    void ShadowVictims(std::vector<std::optional<Role>> const& victims, uint64_t nowMs);
    // Round 2: the killing-blow line. A hook that says what kind of hit an attacker is landing on a member comes first,
    // then its damage (as it lands, with the health it met), which takes the hook of the same attacker if it came in
    // the same game-time ms (set once per world tick, so a hook and its damage share it: a missed swing or an absorbed
    // hit leaves a tag no later tick's hit takes, and each part of a two-school melee hit takes its swing's); a
    // member's healing taken; its death, which writes its line and starts its
    // ledger afresh.
    void PreHit(uint64_t victim, uint64_t attacker, BlowKind kind, uint32_t spell, uint64_t nowMs);
    void Damaged(uint64_t victim, uint64_t attacker, uint32_t filedUnder, uint32_t damage, uint32_t health,
                 uint64_t nowMs);
    void Healed(uint64_t player, uint32_t amount, uint64_t nowMs);
    // A heal landed on a member, whatever it gave (OnHeal, a full overheal's gain 0 included): the pair's pending tag
    // was that heal's own periodic tick, since the core runs the periodic damage hook for heal ticks too, so it goes,
    // and a hit of the pair in the same ms (lava or a fall is the member's own) never takes it.
    void HealLanded(uint64_t member, uint64_t healer);
    std::vector<std::string> MemberDied(uint64_t player, Role role, std::optional<uint32_t> killer, uint32_t alive,
                                        uint64_t nowMs);
    // A player's death stops no beam clock (dying is not back); one while a Skullcracker is cast is noted for its
    // landed line.
    void Died(Who who, uint64_t nowMs);
    // An aura applied or stacked (stacks: after it), with each aura effect's amount and the spell's stack cap (0 when
    // unknown). A FLAT spell's first stack on a player gives a flat line for each amount not seen before; nothing else
    // gives a line. A zealot's Evolution reaching its cap evolves it (Corla's evolution script turns it into 39987 on
    // that hit), so an evolution counts even when Corla's evade despawns it before the scan sees it.
    std::vector<std::string> AuraApplied(Who who, uint32_t spell, uint32_t stacks, std::vector<int32_t> const& amounts,
                                         uint64_t nowMs, uint32_t maxStacks = 0);
    // expired: it ran out, rather than being taken (at death, at 100 stacks, by a dispel).
    void AuraRemoved(Who who, uint32_t spell, uint32_t stacks, bool expired, uint64_t nowMs);
    // role: the bot's; a healer's chain plan going Go to Stay is a heal break for every chain up.
    void PlanChanged(uint64_t bot, uint8_t kind, Plan from, Plan to, uint64_t nowMs, Role role = Role::Dps);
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
    void CountEvolved(uint64_t zealot);
    std::vector<std::string> LaterLines(Boss boss, uint32_t pull) const;
    std::vector<std::string> RomoggEnded(FightLine const& line, uint64_t nowMs);  // his chain lines, then his line
    uint32_t CurrentRomoggPull() const;  // the pull a Rom'ogg line belongs to: the open one, else the next
    uint64_t RomoggMs(uint64_t nowMs) const;  // from the round-0 clock: 0 before it starts
    struct Chain;
    Chain& RomoggChain(uint64_t chain, uint64_t nowMs, ChainAnchor anchor,
                       std::optional<uint32_t> dpsAlive);  // known, else new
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
    struct Chain
    {
        uint32_t number;
        uint64_t upMs;  // game time, as every time kept here
        ChainAnchor anchor;
        std::optional<uint32_t> dpsAlive;
        std::optional<uint64_t> diedMs;
        std::optional<uint64_t> channelEndMs;
        std::set<uint64_t> dpsHitters;
        bool tankHit = false;
        bool healHit = false;
        uint64_t dmgDps = 0;
        uint64_t dmgTank = 0;
        uint64_t dmgHealer = 0;
        ChannelCause channelCause = ChannelCause::Other;
        std::optional<uint64_t> firstDps;  // game time
        std::optional<uint64_t> firstTank;
        std::optional<uint64_t> firstHealer;
        bool snapped = false;
        uint32_t onChain = 0;
        uint32_t meleeFar = 0;
        uint32_t noLos = 0;
        uint32_t healBreaks = 0;
        std::set<uint64_t> shooters;
        std::set<uint64_t> bursters;
        bool Up() const { return !diedMs && !channelEndMs; }
    };
    struct Victim
    {
        Role role;
        bool rooted;
        double yards;
    };
    struct RomoggPull
    {
        std::optional<uint64_t> clock;  // its engage, game time
        bool clockExact = false;
        std::set<uint64_t> fightingNear;
        std::set<uint64_t> helpers;
        std::map<uint64_t, Chain> chains;
        uint32_t skullBegun = 0;
        uint32_t skullLanded = 0;
        uint32_t skullHits = 0;
        bool casting = false;  // a Skullcracker begun, not yet gone off
        std::map<uint64_t, Victim> victims;  // this cast's
        std::set<uint64_t> castDeaths;       // players dead while it was cast
        std::set<uint64_t> chainBots;
        std::set<uint64_t> runBots;
        std::set<uint64_t> stuckBots;
        std::map<uint64_t, std::pair<uint64_t, double>> freed;  // each player's last root lost: when, yards from him
    };
    RomoggPull romogg;
    uint32_t romoggPulls = 0;
    bool romoggOpen = false;
    std::map<uint64_t, Plan> skullPlans;  // each bot's last Skullcracker plan, as the hook reported its changes
    uint32_t transformations = 0;   // this Obsidius pull's
    uint32_t karshArmour = 0;       // this Karsh pull's
    uint32_t karshStacks = 0;
    uint32_t kicks = 0;             // this Corla pull's
    uint32_t beamHits = 0;
    bool obsidiusEngaged = false;
    bool corlaFighting = false;  // her pull is open
    // Round 2: each boss's pull open now, from its engage as the tick saw it (pulls can overlap, and each keeps its own
    // counters), the order of the engages, and each boss's pulls so far.
    std::array<std::optional<uint64_t>, BossCount> openSince{};
    std::array<uint64_t, BossCount> engageOrder{};
    uint64_t engages = 0;
    std::array<uint32_t, BossCount> pullsSeen{};
    bool Open(Boss boss) const { return openSince[static_cast<std::size_t>(boss)].has_value(); }
    std::optional<Boss> LastOpen() const;  // the open pull engaged last
    struct Landed
    {
        uint64_t ms;
        std::string source;  // filed under, then the kind: 39665/melee, 39665/spell:75272, player/dot:75571
        uint32_t damage;
    };
    struct Ledger
    {
        std::deque<Landed> hits;
        std::deque<std::pair<uint64_t, uint32_t>> heals;
        BlowKind blow = BlowKind::None;  // the last hit that landed
        uint32_t blowSpell = 0;
        uint32_t blowDamage = 0;
        uint32_t overkill = 0;
    };
    std::map<uint64_t, Ledger> ledgers;
    struct Tag
    {
        BlowKind kind;
        uint32_t spell;
        uint64_t ms;
    };
    std::map<std::pair<uint64_t, uint64_t>, Tag> preHits;  // (victim, attacker): the hook's
    // Round 2: the later bosses' counters, each boss's for its pull open now (started afresh at its engage).
    struct LaterPull
    {
        uint32_t splashHits = 0;
        uint32_t roarFears = 0;
        uint32_t roarFearsTank = 0;
        std::array<uint32_t, 3> charges{};  // by role: t, h, d
        uint64_t breathTankRaw = 0;
        std::array<uint32_t, 3> twitchy{};
        std::array<uint32_t, 3> veilMax{};
        uint32_t shadowMelee = 0;
        std::vector<uint64_t> transformedAt;
        std::vector<std::optional<std::string>> shadowReads;  // the engage's, then each Transformation's
        uint32_t heatWaveHits = 0;
        uint32_t heatWaveNonTank = 0;
        std::vector<uint32_t> reheats;  // each reheat's last stack
        std::optional<uint64_t> lastHeatMs;
    };
    std::array<LaterPull, BossCount> laterPulls{};
    LaterPull& Later(Boss boss) { return laterPulls[static_cast<std::size_t>(boss)]; }
    uint64_t struckMs = 0;                                 // Twitchy's hits in that ms, by attacker and shadow
    std::set<std::pair<uint64_t, uint64_t>> struckNow;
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
