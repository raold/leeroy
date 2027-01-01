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
#include <tuple>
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
// Beauty's puppies: Lucky, Spot and Buster, whom she calls into her fight, and Runty, whom she doesn't.
inline constexpr uint32_t PupLucky = 40008;
inline constexpr uint32_t PupSpot = 40011;
inline constexpr uint32_t PupBuster = 40013;
inline constexpr uint32_t Runty = 40015;
inline constexpr std::array<uint32_t, 3> Pups = { PupLucky, PupSpot, PupBuster };
// Round 3: Karsh's own cleave, and what Corla's beams come from (each zealot's nearest).
inline constexpr uint32_t Cleave = 15284;
inline constexpr uint32_t BeamSource = 39842;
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
    PostTurns,
    BeamLeftOther,
    BeamReturnOtherSMax,
    BeamPlans,
    KarshPlans,
    RazNearSamples,
    StallSamples,
    DarkCommandCasts,
    Count
};

inline constexpr std::array<char const*, std::size_t(MechId::Count)> MechNames = {
    "chain_up", "chain_first", "skull_casts", "skull_hits", "zealots_evolved", "mind_controlled", "karsh_armour",
    "karsh_stacks_max", "obsidius_69", "obsidius_34", "dark_command_interrupts", "raz_area2", "raz_stall_near",
    "wardens_dead_at_engage", "beam_left", "beam_return_s_max", "zealot_unbeamed_s_max", "flicker_max_10s",
    "beam_on_player", "tank_released", "post_turns", "beam_left_other", "beam_return_other_s_max", "beam_plans",
    "karsh_plans", "raz_near_samples", "stall_samples", "dark_command_casts"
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
    bool corlaKilled = false;  // else nothing counted her Dark Commands: na

    void Add(MechId id, uint32_t n = 1) { values[std::size_t(id)] += n; }
    void Raise(MechId id, uint32_t value)
    {
        if (value > values[std::size_t(id)])
            values[std::size_t(id)] = value;
    }
    void Flag(MechId id, bool on) { values[std::size_t(id)] = on ? 1 : 0; }
};

// The counters read from the bots' plans. playerbots' plan hook names no instance, so once a second one is open beside a
// run's, no plan can be told apart: both runs write these as na, which the judge reads as no data, never as 0.
inline constexpr std::array<MechId, 4> PlanCounters = { MechId::FlickerMax10s, MechId::TankReleased, MechId::BeamPlans,
                                                        MechId::KarshPlans };

// The pool and mech lines open and close a run's span; both name the instance, which the runner pairs with the dc
// record (the judge does not read it).
std::string FormatMech(uint32_t instance, Mech const& mech, bool plansShared = false);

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
// forced: how many of the stimulus's pulls nobody answered by proximity.
std::string FormatWipeStim(bool restart, bool obsidiusAttackable, bool engaged, uint32_t forced);
std::string FormatQuickKillStim(Boss boss, uint32_t aurasLeft);
std::string FormatPuppyStim(bool beautyOut, uint32_t pulls);
// One member at S5's close.
struct XpStimLine
{
    uint32_t member;  // its number among them, from 1 in order of entry, as in the other gates' xp lines
    uint32_t level;
    uint32_t gained;
    // its share of each kill as if five members were alive (Tjs::Gained5); none once a kill's rate was unread
    std::optional<uint32_t> gained5;
    uint32_t needed;
    uint32_t deadKills;    // the paying kills it got nothing of: dead, or not in the instance
    uint32_t payingKills;  // the run's kills that paid the party XP
};
std::string FormatXpStim(XpStimLine const& line);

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
// equal. 0092 set it to 16 yd; 0100 moved it to 17 (PM ruling 2026-12-23, before round 2's runs), 0109 to 13 (PM ruling
// 2026-12-25, before any run with it). The lines that count by it carry it as danger_yd. The blow itself reaches 12 yd,
// 3D.
inline constexpr float BotDangerYards = 13.0f;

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
    // From the bots' plans, na when a second instance was open (none):
    std::optional<uint32_t> chainBots;  // damage dealers whose chain plan went Go: alive, rooted, a chain within 40 yd
                                        // (who hit one is the chain lines')
    std::optional<uint32_t> runBots;    // bots whose Skullcracker plan went Go, NoPath or Unsearched
    std::optional<uint32_t> stuckBots;  // bots whose Skullcracker plan went Stuck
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

// Round 3 (PM ruling 2026-12-24, before its run): what cut a chain's channel short, as the chain stands when its aura goes.
enum class CutBy : uint8_t
{
    None,     // nothing on it: it ran out, or no hook can tell
    Stun,     // a stun on it, by that aura's spell
    Lockout   // its school locked out: an interrupt
};
// ...from the stun on it then and whether its channel's school is locked. A channel that ran out was cut by nothing.
std::pair<CutBy, uint32_t> ReadCut(ChannelCause cause, std::optional<uint32_t> stun, bool lockedOut);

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
    std::optional<uint32_t> healBreaks = 0;  // a healer's chain plan going Go to Stay while it was up; none: na
    uint32_t rangedOnChain = 0;  // rooted melee, out of melee reach, whose spell at it went off while it was up
    uint32_t burstOnChain = 0;   // players who cast a held boost (playerbots' ChainBurstNames) or a trinket while it was up
    // Round 3 (PM ruling 2026-12-24, before its run), written after burst_on_chain: the damage pets did to it (part of
    // their owners' above), and its channel's own end, whether or not the chain died first.
    uint64_t dmgPets = 0;
    std::optional<uint64_t> channelEndMs = std::nullopt;  // from his engage; none (still channelling) written -1
    CutBy cutBy = CutBy::None;
    uint32_t cutSpell = 0;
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
    uint32_t inDanger;       // ...within the bots' danger zone (BotDangerYards, 2D)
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
    bool plansShared = false;  // a second instance was open: the plan is na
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

// What took the tank's health in one pull, beside its fight line and in the unit of its tank_loss_pct_s, of which these
// are the parts: the boss's own swings and spells (a spell's ticks too), everybody else's (an add's, one's that he
// summoned, the tank's own), and the hits that no hook named, as lava and a fall. `swings` are the boss's that landed
// with damage, and one of two schools counts twice. A pull that cost the tank nothing has no line. No gate reads it: a
// boss's DamageModifier is in his own swings alone.
struct TankLine
{
    uint32_t instance;
    uint32_t pull;
    Boss boss;
    uint32_t swings;
    double swing;
    double spell;
    double otherSwing;
    double otherSpell;
    double untold;
};
std::string FormatTank(TankLine const& line);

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
bool IsPup(uint32_t entry);  // one of Beauty's puppies that fight beside her: not Runty

// Round 3's diagnosis (brc-diagnosis-session-design.md, registered 2026-12-24 before any run). No gate reads these lines.
//   dojo_brc_stage  once, when the first member arrives at one of dungeon-clear's later starts
//   dojo_brc_state  the fight as it stands: at the engage, every 5 s, each second of a Skullcracker, at its blow, at the end
//   dojo_brc_trash  a trash mob joining a boss's pull, and its death there
//   dojo_brc_end    at each pull's end, after its other lines
using Dungeon::Spot;

// A start behind the entrance: the bosses before `focus` are done, and Raz stands where razArea says he is by then.
struct Stage
{
    char const* token;  // dungeon-clear's scenario key, whose row has the start point
    Boss focus;
    uint32_t razArea;  // 0: left where he spawns
};
inline constexpr std::array<Stage, 4> Stages = { {
    { "brc-corla", Boss::Corla, 0 },
    { "brc-karsh", Boss::Karsh, 0 },
    { "brc-beauty", Boss::Beauty, 1 },
    { "brc-obsidius", Boss::Obsidius, 1 },
} };
struct StageStart
{
    std::string token;
    Spot at;
};
inline constexpr Spot Entrance = { 209.9f, 1133.0f, 205.6f };
inline constexpr float StageYards = 10.0f;     // an arrival this near a start came by it
inline constexpr float EntranceYards = 40.0f;  // a start this near the entrance is never a stage
std::optional<Stage> StageAt(std::vector<StageStart> const& starts, Spot const& arrival);

// Corla's beam posts (playerbots' BrcRules::BeamPost, BEAM_POST_DISTANCE): 3 yd before the zealot on its beam's line. A
// member within 3 yd of it holds the post; the relief's spot, 5 yd before the zealot, is inside. The tank never holds one.
inline constexpr float PostYards = 3.0f;
inline constexpr float PostReach = 3.0f;
bool AtPost(Spot const& member, Spot const& zealot, Spot const& source);
// The zealots about a member, as the runtime sees them: each with the stalker its beam comes from, if one is by it.
struct ZealotNow
{
    bool alive;
    Spot at;
    std::optional<Spot> source;
};
bool ReadPost(Role role, Spot const& member, std::vector<ZealotNow> const& zealots);  // at any living zealot's post
inline constexpr uint32_t PostTurnStacks = 50;  // C4's exposure: a turn this long (20 s of beam) that its holder left alive
inline constexpr uint64_t PostGapMs = 2000;     // no new stack for this long: the turn is over

// What a member is on: its victim, else what it has selected.
enum class On : uint8_t
{
    None,
    Boss,
    Chain,
    Trash
};
struct MemberNow
{
    uint64_t guid;
    Role role;
    bool alive;
    double healthPct;
    std::optional<double> manaPct;  // none: it has no mana (written na)
    double yards;                   // from the boss, 3D
    double z;
    bool rooted;
    On on;
    uint32_t target = 0;  // On::Trash: that mob's entry
    Spot at{};
};
// One of the zealots Corla summons (two, on heroic three), kneeling or evolved. They are no trash: they have no spawn.
struct ZealotSeen
{
    uint64_t guid;
    uint32_t entry;
    double healthPct;  // 0: dead
    Spot at;
    uint32_t stacks;   // of its own Evolution
};
struct PullNow
{
    std::optional<double> bossPct;  // none: the boss is gone
    bool fighting;                  // the boss is in its fight, neither dead nor evading
    bool casting;                   // a Skullcracker is being cast
    std::vector<uint32_t> trash;    // the entries of the living trash in the fight
    std::vector<MemberNow> members;
    std::vector<ZealotSeen> zealots;  // Corla's
};
// A boss as the instance has it, and the pull's part that is his (no boss: it is gone). All five despawn on evade,
// which leaves them dead at 0 health until that update is over: only a done state makes a dead boss's health a reading.
struct BossNow
{
    double healthPct;
    bool alive;
    bool inCombat;
    bool evading;
    bool casting;  // a Skullcracker
    bool done;     // his encounter's state
};
PullNow ReadBoss(std::optional<BossNow> const& boss);
// A member's target; party: a player, or something a player controls.
struct TargetNow
{
    bool party;
    bool boss;
    uint32_t entry;
};
std::pair<On, uint32_t> ReadTarget(std::optional<TargetNow> const& target);  // with On::Trash, the mob's entry
enum class At : uint8_t
{
    Engage,
    Tick,
    Cast,
    Blow,
    End
};
struct StateLine
{
    uint32_t instance;
    uint32_t pull;
    Boss boss;
    uint64_t ms;  // from the boss's engage (Rom'ogg's clock, as his other lines)
    At at;
    PullNow now;
};
std::string FormatState(StateLine const& line);
inline constexpr uint64_t StateMs = 5000;

// The chain window (PM, 2026-12-25, before any build with it): what the party does while a chain is up or The
// Skullcracker comes. No judge reads these lines, and they name no boss= field, so that brc_diag.py's own reading of
// "the lines that tell of a fight with him" stays as it was.
//   dojo_brc_window  each WindowMs of a chain up or a Skullcracker being cast: the living members
//   dojo_brc_spill   one per chain at his pull end, in the order they came, after the romogg line: the damage that
//                    went into Rom'ogg while it was up
inline constexpr uint64_t WindowMs = 500;

// What a member's cast went at; none: no unit (a spot on the ground, or nothing).
enum class CastOn : uint8_t
{
    None,
    Self,
    Member,  // or something a player controls
    Boss,
    Chain,
    Trash
};
CastOn ReadCast(std::optional<TargetNow> const& target, bool self);
// One of a member's spell slots as it stands. Under way: the cast is still being made, or the channel still runs; a
// bolt in flight keeps its slot, and isn't.
struct SlotNow
{
    uint32_t spell;
    bool underWay;
};
uint32_t ReadCasting(std::optional<SlotNow> const& cast, std::optional<SlotNow> const& channel);  // 0: neither
struct CastSeen
{
    uint32_t spell;
    CastOn on;
    uint64_t agoMs;
};
struct WindowMember
{
    uint64_t guid;
    Role role;
    double yards;  // from Rom'ogg, 3D
    Spot at;
    bool rooted;
    bool moving;
    uint32_t motion;               // the core's MovementGeneratorType
    uint32_t casting;              // the spell it is casting or channelling right now, 0 for none
    std::optional<CastSeen> cast;  // its last that was no trigger of another; the run knows it. None: none seen
};
struct WindowNow
{
    std::vector<WindowMember> members;  // the living
    std::optional<double> campYards;    // dungeon-clear's tank from the camp it set last, 3D; none: dead, or no camp
};
struct WindowLine
{
    uint32_t instance;
    uint32_t pull;
    uint64_t ms;        // from his engage, as his other lines
    uint32_t chainsUp;
    bool casting;       // a Skullcracker
    WindowNow now;
};
std::string FormatWindow(WindowLine const& line);

// Damage into Rom'ogg from one source: which member's, with which creature of its own (a pet, a guardian, a totem; 0
// for the member itself), and by what. Kind none: no hook named it (a damage shield, a split hit). Early: what of it
// fell into the chain's first SpillEarlyMs, in which hardly anyone can have turned yet.
inline constexpr uint64_t SpillEarlyMs = 2000;
struct Spill
{
    uint64_t guid;
    Role role;
    uint32_t entry;
    BlowKind kind;
    uint32_t spell;
    uint64_t damage;
    uint64_t early;
};
struct SpillLine
{
    uint32_t instance;
    uint32_t pull;
    uint32_t chain;  // the chain line's number
    uint64_t ms;     // how long that chain was up
    std::vector<Spill> by;
};
std::string FormatSpill(SpillLine const& line);  // most first

enum class PullResult : uint8_t
{
    Kill,
    Wipe,    // nobody was left alive
    Reset,   // the boss left the fight with members alive
    Lost,    // the party left
    Unknown  // not a kill, and nobody read who was alive
};
struct EndLine
{
    uint32_t instance;
    uint32_t pull;
    Boss boss;
    PullResult result;
    uint64_t ms;
    std::optional<double> bossPct;  // the last reading while he fought
    std::optional<uint32_t> alive;
    uint32_t razArea;  // as the pull began
};
std::string FormatEnd(EndLine const& line);

// A leave of a beam in Corla's fight and the way back (PM and two, 2026-12-24; no gate reads it): a player's Evolution
// ran out after it held a post, or at BeamLeaveStacks or more.
struct BeamLine
{
    uint32_t instance;
    uint32_t pull;
    uint64_t member;
    bool post;
    uint32_t stacks;
    uint64_t leftMs;                 // from her engage to its last stack
    std::optional<uint64_t> backMs;  // from its Evolution's end to its next stack; none when the fight ended first
    bool died;                       // these two at any moment of that way
    bool feared;                     // by her Dark Command
};
std::string FormatBeam(BeamLine const& line);

// A stretch in which nobody stood in a zealot's beam, once it is longer than C4 allows (PM, 2026-12-25; no gate reads
// it).
inline constexpr uint64_t UnbeamedMs = 15000;
enum class BeamEnd : uint8_t
{
    Taken,    // somebody stepped into the beam
    Evolved,  // the zealot did, of its own stacks
    Died,     // the zealot did
    Over      // her fight, with the beam still empty
};
struct UnbeamedLine
{
    uint32_t instance;
    uint32_t pull;
    uint64_t zealot;
    Spot at;  // it kneels there: its post is 3 yd before it
    uint64_t fromMs;  // from her engage: its first own stack
    uint64_t toMs;    // ...and its last
    BeamEnd ended;
};
std::string FormatUnbeamed(UnbeamedLine const& line);

// One of Beauty's Terrifying Roars as it went off, and whether her tank and healer had its fear then. none: that member
// is dead or not there (written na).
struct RoarMember
{
    Role role;
    bool alive;
    bool feared;
};
struct RoarLine
{
    uint32_t instance;
    uint32_t pull;
    uint64_t ms;  // from her engage
    std::optional<bool> tank;
    std::optional<bool> healer;
};
std::string FormatRoar(RoarLine const& line);

// A trash mob's way into a pull, the first of these that holds.
enum class JoinReason : uint8_t
{
    Fighting,     // it fought before the boss did
    CallForHelp,  // Rom'ogg's call hit it, and it was not fighting as the call began
    Hit,          // a member's damage started it
    Unknown
};
struct TrashLine
{
    uint32_t instance;
    uint32_t pull;
    Boss boss;
    uint64_t ms;
    bool died;  // else it joined
    uint32_t entry;
    uint64_t spawn;
    JoinReason reason;
};
std::string FormatTrash(TrashLine const& line);

// The follower check (realm diag): one member set down above the landing behind the tank, watched each second for 60 s.
// It passes once it stands within 10 yd of the tank past the landing, having walked there; a second in which it moved
// more than 15 yd is a teleport.
inline constexpr double FollowYards = 10.0;
inline constexpr double FollowJump = 15.0;
inline constexpr uint64_t FollowMs = 60000;
struct FollowNow
{
    uint64_t ms;    // since it was set down
    double yards;   // from the tank
    double moved;   // since the last reading
    bool past;      // past the landing
    bool alive;     // it and the tank
};
enum class FollowResult : uint8_t
{
    Walking,
    Pass,
    Teleported,
    Late,
    Died
};
class FollowWatch
{
public:
    FollowResult See(FollowNow const& now);  // the first result but Walking stands

private:
    FollowResult result = FollowResult::Walking;
    std::optional<uint64_t> last;
};
std::string FormatFollow(uint32_t instance, FollowNow const& now, FollowResult result);
// The follower check's party. The first time exactly one instance of the map has players in it, that instance is the
// check's from then on, and its party leaving it ends the check: a member of the next party is never taken.
struct FollowPlayer
{
    uint64_t guid;
    Role role;
    bool bot;    // a playerbot: nobody else is ever taken
    bool ready;  // alive, and not on its way somewhere
};
struct FollowInstance
{
    uint32_t instance;
    std::vector<FollowPlayer> players;
};
class FollowParty
{
public:
    // Every instance of the map with players in it, each update. False from the update in which its party has left.
    bool See(std::vector<FollowInstance> const& instances);
    uint32_t Instance() const { return instance; }  // 0: none yet
    // Its tank and the damage dealer to set down, the lowest guid of each; none while either is missing.
    std::optional<std::pair<uint64_t, uint64_t>> const& Pair() const { return pair; }

private:
    uint32_t instance = 0;
    bool gone = false;
    std::optional<std::pair<uint64_t, uint64_t>> pair;
};

// One of Beauty's puppies, alive as she is engaged.
struct PupNow
{
    uint64_t guid;
    bool fighting;
};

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

    // The bosses as the first player enters: where the watch starts, so a pull begun before the first tick is this
    // run's. The rest of the party entering changes nothing. Without one, the first tick is the start.
    void Baseline(std::array<uint8_t, BossCount> const& states) { watch.Start(states); }
    // Each second: the bosses' encounter states, where Raz is, and whether dungeon-clear's leader is stalled with Raz
    // within 15 yd. Each pull that ends gives its fight line. Obsidius' first engage takes Raz's area and the wardens
    // dead so far; an engage starts that boss's pull counters afresh and a kill keeps them; Corla's end stops every
    // beam clock.
    std::vector<std::string> Tick(std::array<uint8_t, BossCount> const& states, uint32_t razArea, bool stallBesideRaz,
                                  uint64_t nowMs);
    // A second in which a bot running dungeon-clear stood within 15 yd of a living Raz and its stall reason was read:
    // what raz_stall_near counts from.
    void BesideRaz() { mech.Add(MechId::RazNearSamples); }
    // A second in which that reading found a stall, wherever the bot stood: that it can find one at all.
    void Stalled() { mech.Add(MechId::StallSamples); }
    // Round 3's diagnosis. The first member's arrival decides, once, whether the run began at a later start: then its
    // stage line. A run from the entrance has no stage and nothing about it changes.
    std::vector<std::string> Arrived(std::vector<StageStart> const& starts, Spot const& arrival);
    std::optional<Stage> const& StageOf() const { return stage; }
    bool Fighting(Boss boss) const { return Open(boss); }
    // A boss's open pull as it stands, read each second before Tick, and by the runtime as a Skullcracker begins (Cast)
    // and lands (Blow). The first reading is the engage's; then one each StateMs, and every one while he casts.
    std::vector<std::string> See(Boss boss, PullNow const& now, uint64_t nowMs, At at = At::Tick);
    // A second instance is open beside this one: no plan can be told apart from here on.
    void PlansShared() { plansShared = true; }
    // A boss entering combat (before the tick sees its engage); a trash mob entering combat; a member's damage on one;
    // the trash still fighting (each second: the rest are forgotten); a trash mob's death. Tick writes their lines.
    void BossFights(Boss boss, uint64_t nowMs);
    void TrashFights(uint64_t guid, uint64_t spawn, uint32_t entry, uint64_t nowMs);
    void TrashHit(uint64_t guid, uint64_t nowMs);
    void TrashStanding(std::set<uint64_t> const& fighting);
    void TrashDied(uint64_t guid, uint64_t nowMs);
    // Beauty's puppies, which she summons, so they are no trash of the dungeon's own: the living ones as she is
    // engaged, read right after BossFights in the same ms; one entering combat; one's death; a member's damage on
    // Runty.
    void PupsAtEngage(std::vector<PupNow> const& living, uint64_t nowMs);
    void PupFights(uint64_t pup);
    void PupDied(uint64_t nowMs);
    void RuntyHit() { pups.runtyHit = true; }
    // Counted in every open pull, up to the health the tank had: a killing blow's overkill is no loss.
    // from: which of the five dealt it himself, none for anybody else; kind: what Damaged said of the same hit.
    void TankDamage(uint32_t damage, uint32_t health, uint32_t maxHealth, std::optional<Boss> from = std::nullopt,
                    BlowKind kind = BlowKind::None);
    void Cast(uint32_t casterEntry, uint32_t spell, uint64_t nowMs = 0);  // a cast that went off
    void Interrupted(uint32_t casterEntry, uint32_t spell);  // a kick: the runtime passes only casts locked out by one
    void DarkCommandBegins() { ++darkCommands; }  // Corla begins one: what a kick could have stopped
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
    void ChainChannelEnded(uint64_t chain, uint64_t nowMs, ChannelCause cause = ChannelCause::Other,
                           CutBy cutBy = CutBy::None, uint32_t cutSpell = 0);
    // Damage a player, or its pet (the owner's), did to a chain, after mitigation. A chain first known by its damage,
    // or its death, is up from then (late).
    void ChainDamaged(uint64_t chain, uint64_t player, Role role, uint32_t damage, uint64_t nowMs, bool byPet = false);
    // Round 1. The chains up at least ChainSnapMs, still up and not yet read; the first reading of each stands.
    std::vector<uint64_t> ChainsToSnap(uint64_t nowMs) const;
    void ChainSnapped(uint64_t chain, uint32_t onChain, uint32_t meleeFar, uint32_t noLos);
    // A rooted melee player's spell at a chain, out of melee reach, gone off; counted while the chain is up.
    void ChainShot(uint64_t chain, uint64_t player);
    // A player cast a held boost or a trinket: counted for every chain up.
    void BurstCast(uint64_t player);
    // The chain window. A member's cast gone off, no trigger of another; its last stands. Damage a member, or its pet,
    // did to Rom'ogg, counted for every chain up, by the hook that came first (PreHit, as for a member's own hits).
    // WindowDue: a chain is up or a Skullcracker comes, and the last reading is WindowMs old; Window writes the next.
    void MemberCast(uint64_t player, uint32_t spell, CastOn on, uint64_t nowMs);
    void Spilled(uint64_t romoggGuid, uint64_t attacker, uint64_t member, Role role, uint32_t entry, uint32_t damage,
                 uint64_t nowMs);
    bool WindowDue(uint64_t nowMs) const;
    std::vector<std::string> Window(WindowNow now, uint64_t nowMs);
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
    // Beauty's roar has gone off in her open pull, its fears on: its line.
    std::vector<std::string> Roared(std::vector<RoarMember> const& members, uint64_t nowMs);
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
    BlowKind Damaged(uint64_t victim, uint64_t attacker, uint32_t filedUnder, uint32_t damage, uint32_t health,
                     uint64_t nowMs);  // what kind of hit it was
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
    // atPost: a member's Evolution, and it holds a post (AtPost, and not the tank). at: a zealot's own place.
    std::vector<std::string> AuraApplied(Who who, uint32_t spell, uint32_t stacks, std::vector<int32_t> const& amounts,
                                         uint64_t nowMs, uint32_t maxStacks = 0, bool atPost = false,
                                         Spot const& at = {});
    // expired: it ran out, rather than being taken (at death, at 100 stacks, by a dispel).
    void AuraRemoved(Who who, uint32_t spell, uint32_t stacks, bool expired, uint64_t nowMs);
    // role: the bot's; a healer's chain plan going Go to Stay is a heal break for every chain up.
    void PlanChanged(uint64_t bot, uint8_t kind, Plan from, Plan to, uint64_t nowMs, Role role = Role::Dps);
    // S5: a player entering, with its level, that level's XP to the next and the level cap; its first entry stands. A
    // player who entered at XpStimLevel below the cap gets an xp line at close, before the mech line, with the kill XP it
    // was given here (before any rested bonus), even none. At the cap no XP can come, so no line: no data, not a fail.
    void Entered(uint64_t player, uint32_t level, uint32_t needed, uint32_t cap);
    void KillRate(uint64_t player, double xpRate);  // the core's rate for the kill whose XP comes next
    void XpGained(uint64_t player, uint32_t amount);
    // Rule D (PM, 2026-12-24): a kill that paid the party XP, once for each victim, with the members alive at it. Every
    // other member got none of it, one who enters later included.
    void PaidKill(uint64_t victim, std::set<uint64_t> const& alive);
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
        Spot at{};           // where the zealot kneels
        bool died = false;   // the zealot, with its beam still empty
        bool lined = false;  // its line is written
    };
    void KeepKillPull(Boss boss);
    void CountEvolved(uint64_t zealot);
    std::vector<std::string> LaterLines(Boss boss, uint32_t pull) const;
    // His chain lines, then his line, then each chain's spill line.
    std::vector<std::string> RomoggEnded(FightLine const& line, uint64_t nowMs);
    uint32_t CurrentRomoggPull() const;  // the pull a Rom'ogg line belongs to: the open one, else the next
    uint64_t RomoggMs(uint64_t nowMs) const;  // from the round-0 clock: 0 before it starts
    struct Chain;
    Chain& RomoggChain(uint64_t chain, uint64_t nowMs, ChainAnchor anchor,
                       std::optional<uint32_t> dpsAlive);  // known, else new
    void StopClock(uint64_t player, uint64_t nowMs);
    void StopClocks(uint64_t nowMs);
    uint64_t PullMs(Boss boss, uint64_t nowMs) const;  // from an open pull's engage, by the clock its own lines use
    // A pull's last two lines: the fight as last read (when it was), then its end.
    std::vector<std::string> EndLines(Boss boss, FightLine const& line, PullResult result, uint64_t stateMs);
    std::vector<std::string> TrashLines();  // what the trash did since the last tick, in the pull engaged last
    void CountPostTurns(uint64_t nowMs);
    // At Corla's end: each way back it cut short, then each long stretch of an empty beam not told of yet.
    std::vector<std::string> CorlaEnded(uint64_t nowMs);
    std::vector<std::string> TellUnbeamed(uint64_t zealot, Stretch& stretch, BeamEnd ended);  // its line, if one is due

    uint32_t instance;
    bool closed = false;
    bool arrived = false;  // somebody has: whether the run is staged is decided
    std::optional<Stage> stage;
    bool plansShared = false;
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
        uint64_t dmgPets = 0;
        CutBy cutBy = CutBy::None;
        uint32_t cutSpell = 0;
        // Into him while it was up, by source: in all, and early.
        std::map<std::tuple<uint64_t, Role, uint32_t, BlowKind, uint32_t>, std::pair<uint64_t, uint64_t>> spilled;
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
        std::optional<uint64_t> windowMs;                       // the chain window's last reading, game time
    };
    uint32_t ChainsUp() const;
    RomoggPull romogg;
    uint32_t romoggPulls = 0;
    bool romoggOpen = false;
    std::map<uint64_t, Plan> skullPlans;  // each bot's last Skullcracker plan, as the hook reported its changes
    uint32_t transformations = 0;   // this Obsidius pull's
    uint32_t karshArmour = 0;       // this Karsh pull's
    uint32_t karshStacks = 0;
    uint32_t kicks = 0;             // this Corla pull's
    uint32_t darkCommands = 0;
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
    // Round 3's diagnosis: what each boss's open pull was last read as.
    struct Reading
    {
        std::optional<uint64_t> fought;  // its entering combat, by the hook: at or before the tick's engage
        uint32_t razArea = 0;            // as the pull began
        std::optional<PullNow> last;
        std::optional<double> bossPct;   // the last while he fought
        std::optional<uint64_t> linedMs;
        struct Wipe
        {
            uint64_t ms = 0;
            std::optional<double> bossPct;
        };
        std::optional<Wipe> wiped;  // the first that found the whole party dead, whoever stands up later
    };
    std::array<Reading, BossCount> readings{};
    // The trash in combat, its deaths since the last tick among it.
    struct Trash
    {
        uint64_t spawn;
        uint32_t entry;
        uint64_t joinedMs;
        bool hit;     // a member's damage came in the ms it joined
        std::optional<Boss> lined;  // the open pull its join is written in
        JoinReason reason;
        std::optional<uint64_t> diedMs;
    };
    std::map<uint64_t, Trash> trash;
    std::map<uint64_t, uint64_t> trashHits;  // damage on trash not in combat yet: its join can come after it
    // Corla's beams (C4): each member's turn in one, and whether its last stack came at a post.
    struct BeamTurn
    {
        uint32_t stacks;
        uint64_t lastMs;
        bool atPost;
        bool over;  // counted, or ended in a way that never counts
    };
    std::map<uint64_t, BeamTurn> beamTurns;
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
    Tag TagOf(uint64_t victim, uint64_t attacker, uint64_t nowMs) const;  // kind none without one of this ms
    struct LastCast
    {
        uint32_t spell;
        CastOn on;
        uint64_t ms;
    };
    std::map<uint64_t, LastCast> casts;  // each member's last that was no trigger of another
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
        uint32_t cleaveNonTank = 0;
        std::vector<uint32_t> reheats;  // each reheat's last stack
        std::optional<uint64_t> lastHeatMs;
        uint32_t tankSwings = 0;  // the boss's own on the tank, and what each part cost it, in % of its health
        double tankSwing = 0.0;
        double tankSpell = 0.0;
        double tankOtherSwing = 0.0;
        double tankOtherSpell = 0.0;
        double tankUntold = 0.0;
    };
    std::array<LaterPull, BossCount> laterPulls{};
    // Beauty's puppies since her last pull ended. The reading as she is engaged starts the pull's own count; without
    // one, all but a hit on Runty is unread.
    struct PupsNow
    {
        std::optional<uint32_t> atEngage;
        std::set<uint64_t> joined;
        std::vector<uint64_t> diedAt;
        bool runtyHit = false;
    };
    PupsNow pups;
    LaterPull& Later(Boss boss) { return laterPulls[static_cast<std::size_t>(boss)]; }
    std::vector<std::string> TankLines(FightLine const& fight);  // the ended pull's tank line, or none
    uint64_t struckMs = 0;                                 // Twitchy's hits in that ms, by attacker and shadow
    std::set<std::pair<uint64_t, uint64_t>> struckNow;
    std::set<uint64_t> wardensDead;
    std::set<uint64_t> evolved;
    std::set<uint64_t> controlled;
    struct Clock
    {
        uint64_t since;
        bool held;  // it held a post: the bar's clock, else the one beside it
    };
    struct Leave
    {
        uint64_t sinceMs;  // its Evolution's end
        BeamLine line;
    };
    std::map<uint64_t, Leave> leaves;  // who is on the way back to a beam in Corla's open pull
    std::set<uint64_t> feared;         // players with Dark Command's fear on them
    std::map<uint64_t, Clock> clocks;        // a player who left its beam at 70 stacks: when its Evolution ran out
    std::map<uint64_t, Stretch> stretches;   // a zealot feeding itself, nobody in its beam
    std::set<std::pair<uint32_t, int32_t>> flats;
    struct Entrant
    {
        uint32_t level;
        uint32_t needed;
        uint32_t cap;
        uint64_t gained;
        uint32_t deadKills;
        uint32_t member;  // 0 for one without an xp line
        std::optional<double> gained5{ 0.0 };
        std::optional<double> rate{};
    };
    static bool WritesXp(uint32_t level, uint32_t cap) { return level == XpStimLevel && level < cap; }
    uint32_t Paid() const { return static_cast<uint32_t>(paidVictims.size()); }
    std::map<uint64_t, Entrant> entrants;
    uint32_t xpMembers = 0;
    std::set<uint64_t> paidVictims;
};
}  // namespace Dojo::Brc

#endif
