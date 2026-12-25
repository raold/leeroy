// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Temple of the Jade Serpent observer's run (Task 10 part B): one map 960 instance, from its first player in to its
// last player out, read from the bosses' encounter states, a per-second sample and the core's hooks, and written as
// DojoTjs.h's lines. Pure: no core headers; src/Runtime/DojoTjsObserver.cpp feeds it. And the training build's run
// setup: the Lorewalker force the sets runner asks for, and each member's XP zeroed at first entry.

#ifndef MOD_DOJO_TJS_RUN_H
#define MOD_DOJO_TJS_RUN_H

#include "DojoTjs.h"

#include <array>
#include <cstddef>
#include <cstdint>
#include <map>
#include <optional>
#include <set>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace Dojo::Tjs
{
// The ids the run reads: mod-leeroy's TempleOfTheJadeSerpent.h and boss scripts, each pinned to its source by
// dojo/tests/test_tjs_ids.py.
namespace Id
{
inline constexpr uint32_t Map = 960;
inline constexpr uint32_t Mari = 56448;
inline constexpr uint32_t Lorewalker = 56843;
inline constexpr uint32_t Liu = 56732;
inline constexpr uint32_t Sha = 56439;
inline constexpr uint32_t CorruptLivingWater = 56511;
inline constexpr uint32_t Sun = 56915;
inline constexpr uint32_t Zao = 58826;
inline constexpr uint32_t HauntingSha = 58856;
inline constexpr uint32_t Strife = 59051;
inline constexpr uint32_t Peril = 59726;
inline constexpr uint32_t MinionOfDoubt = 57109;
inline constexpr uint32_t LesserSha = 58319;
inline constexpr uint32_t Yulon = 56762;
inline constexpr uint32_t JadeFire = 56893;
inline constexpr uint32_t Figment = 56792;
// The library's ten elites (three of 59555), which the Scroll's death despawns (plan, "What every clear kills").
inline constexpr std::array<uint32_t, 8> LibElites = { 59544, 59545, 59546, 59547, 59552, 59553, 65317, 59555 };

inline constexpr uint32_t BubbleBurst = 106612;
inline constexpr uint32_t WaterBubble = 106062;
inline constexpr uint32_t WashAway = 106331;
inline constexpr uint32_t WashAwayHit = 106334;
inline constexpr uint32_t HydrolanceBottom = 106267;
inline constexpr uint32_t HydrolanceSide = 106105;
inline constexpr uint32_t HydrolancePulse = 106104;
inline constexpr uint32_t CorruptedWaters = 115167;
inline constexpr uint32_t ShaCorruption = 120000;
inline constexpr uint32_t Intensity = 113315;
inline constexpr uint32_t UltimatePower = 113309;
inline constexpr uint32_t JadeEssence = 106797;
inline constexpr uint32_t JadeFireDamage = 107110;
inline constexpr uint32_t CleansingBreath = 132387;
inline constexpr uint32_t Bounds = 117665;
inline constexpr uint32_t GatheringDoubt = 117570;
inline constexpr uint32_t ReleaseDoubt = 106112;
inline constexpr uint32_t Touch = 106113;
inline constexpr uint32_t Nothingness = 106228;
inline constexpr uint32_t WitherWill = 106736;
inline constexpr uint32_t ShaMelee = 0;  // the hit line's spell for the Sha's melee

inline constexpr uint32_t DoorMari = 213545;
inline constexpr uint32_t DoorTwin = 213544;
inline constexpr uint32_t DoorScrollkeepersExit = 213549;
inline constexpr uint32_t DoorFountainExit = 213550;
inline constexpr uint32_t DoorSha = 213548;
}  // namespace Id

// The spells C7's hit lines report (tjs.HIT_SPELLS), each with the boss whose pull it belongs to; none for any other.
std::optional<Boss> HitBoss(uint32_t spell);

// Jade Fire's streak (R6, ToT's Dark Fissure rule): hits within this of the one before keep a streak going.
inline constexpr uint64_t StreakGapMs = 1500;
// C5's Mari windows (A20): Bubble Burst within 7 s of the fourth water, 106062 gone within 2 s of its cast's end.
inline constexpr uint64_t BurstWindowMs = 7000;
inline constexpr uint64_t BubbleGoneMs = 2000;
// Bubble Burst's cast time, and the latest a recast starts after the first start: one cut in the 4 s, then 1 s.
inline constexpr uint64_t BurstCastMs = 4000;
inline constexpr uint64_t BurstRecastMs = 5000;
// C2: Liu comes at the 17th courtyard kill (Minions of Doubt and Lesser Shas).
inline constexpr uint32_t CourtyardKills = 17;

// C6's floor band: mod-leeroy's Corrupted Waters bands (LeeroyTjsPolicy.cpp, pinned equal by test_tjs_ids.py), applied
// to the floor under the victim (Map::GetHeight at its x, y, from its z + 2), never its own z (plan P:2043, Q3 as
// amended). Distance and arc are from the room's centre (WiseMari.cpp's RoomCenter): wading within 20 yd in its front
// half and 14 behind, the lower pool within 30.
inline constexpr float WadingLow = 173.95f;
inline constexpr float WadingHigh = 174.45f;
inline constexpr float LowerLow = 170.00f;
inline constexpr float LowerHigh = 170.50f;
inline constexpr float WadingFront = 20.0f;
inline constexpr float WadingBehind = 14.0f;
inline constexpr float LowerReach = 30.0f;
inline constexpr float RoomCenterX = 1046.941f;
inline constexpr float RoomCenterY = -2560.606f;
inline constexpr float RoomCenterZ = 174.9552f;
inline constexpr float RoomCenterO = 4.33f;
// The core's INVALID_HEIGHT (GridTerrainData.h): a GetHeight at or below it found no floor, and the band is unknown.
inline constexpr float NoHeight = -100000.0f;
FloorBand BandOf(float floorZ, float distance, bool inFrontArc);

using Dungeon::BossEvent;
using Dungeon::Who;
using Pulls = Dungeon::Pulls<Boss, BossCount>;
using BossWatch = Dungeon::BossWatch<Boss, BossCount>;

// How an aura ended, from the core's remove mode: a script's remove, a dispel, its expiry, a death, or a removal while
// the unit evades (the runtime reads the evade state first, so a reset's remove is never a script's).
enum class AuraEnd : uint8_t
{
    Scripted,
    Dispelled,
    Expired,
    Death,
    Evade,
    Other
};

enum class Door : uint8_t
{
    Mari,
    Twin,
    ScrollkeepersExit,
    FountainExit,
    Sha
};
inline constexpr std::size_t DoorCount = 5;
std::optional<Door> DoorOf(uint32_t goEntry);

// What the runtime reads of the instance each second.
struct Sample
{
    Variant told = Variant::None;  // GetData(DATA_LOREWALKER_VARIANT)
    uint32_t hydroVolleys = 0;     // DATA_HYDRO_VOLLEYS, DATA_WASH_TICKS, DATA_WATERS_TICKS: zeroed at each Mari engage
    uint32_t washTicks = 0;
    uint32_t watersTicks = 0;
    bool mariBubble = false;  // 106062 on Mari
    bool mariWash = false;    // 106331 on Mari
    double mariReach = 0.0;
    double liuPct = 0.0;  // Liu's health, percent of her maximum
    bool liuEssence = false;
    bool yulonSeen = false;
    bool yulonBeaten = false;  // Yu'lon NON_ATTACKABLE: her lethal hit has landed
    std::set<uint64_t> sunsSelectable;
    bool figmentDoubt = false;  // any figment holds Gathering Doubt
    std::array<std::optional<bool>, DoorCount> doors{};  // open; none while the door is not loaded
    // Each boss's health (percent; Lorewalker's is his foes') and distance from home while he fights, and the living
    // members: the end line's readings.
    std::array<std::optional<double>, BossCount> healthPct{};
    std::array<std::optional<double>, BossCount> homeYards{};
    std::optional<uint32_t> living;
};

// A watched spell's hit on a player, from the spell-hit hooks (before armor and absorb). Not HitInfo: the core's
// Unit.h has a global enum of that name.
struct TjsHit
{
    Who caster{ 0, 0 };
    uint32_t landed = 0;  // the hit as it landed; 0 for none
    uint32_t maxHealth = 0;
    Role role = Role::Dps;
    FloorBand band = FloorBand::Dry;
    uint32_t volley = 0;  // DATA_HYDRO_VOLLEYS as it lands
};

struct Death
{
    bool lootItems = false;  // items or quest items in its loot
    bool paying = false;     // a loot recipient and no CREATURE_FLAG_EXTRA_NO_XP
    uint32_t living = 0;     // a player's: the members still living after it
};

class Run
{
public:
    Run(uint32_t instance, uint64_t openMs) : instance(instance), openMs(openMs) { }
    uint32_t Instance() const { return instance; }

    // The bosses as the first player enters: the run's start and its first reading, so a pull begun before the first
    // tick is this run's. The rest of the party entering changes nothing.
    void Baseline(std::array<uint8_t, BossCount> const& states);
    // Each second: the bosses' events first (fight lines), then the sample. A boss's done second is not one of its
    // pull's samples, except that the instance's counters (volleys, wash and waters ticks) are read once more at the
    // end. The first reading is the run's baseline.
    std::vector<std::string> Tick(std::array<uint8_t, BossCount> const& states, Sample const& sample, uint64_t nowMs);
    // Counted in every open pull, up to the health the tank had.
    void TankDamage(uint32_t damage, uint32_t health, uint32_t maxHealth);
    // A cast's start, with the living players then. Bounds of Reality opens its wave here: it is channeled, so the core
    // prepares it inside the script's CastSpell and casts it in his next update, and the figments the script makes
    // in between are its own. Only its aura makes it a Bounds. A spell cast at once is prepared after its effects.
    void Prepared(uint32_t casterEntry, uint32_t spell, uint64_t nowMs, uint32_t living);
    void Cast(uint32_t casterEntry, uint32_t spell, uint64_t nowMs);      // a cast that went off (a player: entry 0)
    // A watched spell's landed hit: counted in its boss's open pull when anything landed (Q4, even absorbed to 0). A
    // HIT_SPELLS hit on a member is kept for the damage that follows it.
    void SpellHit(Who victim, uint32_t spell, TjsHit const& hit, uint64_t nowMs);
    // The damage a player lost, after armor and absorb. Its kept hit, from the same attacker in the same millisecond,
    // gives its hit line when the damage and the maximum health are above 0; anything else drops the kept hit.
    std::optional<std::string> Lost(Who victim, uint64_t attacker, uint32_t damage, uint64_t nowMs);
    void Heal(uint32_t targetEntry, uint32_t healerEntry, uint32_t spell);  // either may be the Sha (the core's order)
    // Damage dealt, at least one point to count: on Mari while 106062 held, on a Haunting Sha by a melee dealer.
    void Damage(Who attacker, bool meleeDps, Who victim, uint32_t damage, uint64_t nowMs);
    // An aura applied or stacked (stacks: after it).
    void AuraApplied(Who who, uint32_t spell, uint32_t stacks, uint64_t nowMs);
    void AuraRemoved(Who who, uint32_t spell, AuraEnd end, uint64_t nowMs);
    void Created(Who who, uint64_t nowMs);  // a creature added to the world
    void Died(Who who, Death const& death, uint64_t nowMs);
    void Credited(uint32_t creditEntry, bool updated);  // the instance's encounter credit (updated: a new bit)
    // A creature leaving its fight: the core's EvadeReason and how far from home it stood. Kept for a boss's end line.
    void Evaded(Who who, uint8_t reason, double homeYards);
    // A door's state change, with the bosses' states as the hook sees them (set before the door's update).
    void DoorChanged(uint32_t goEntry, bool open, std::array<uint8_t, BossCount> const& states, uint64_t nowMs);
    // A member's first entry stands: its level and that level's XP to the next. Each entry also says whether the
    // member is alive (a ghost's return is not).
    void Entered(uint64_t player, uint32_t level, uint32_t needed, bool alive = true);
    // A member's death and resurrection, on any map: a paying kill counts in dead_kills for each member down at it,
    // inside the instance or not (a corpse run's ghost); a member living elsewhere is not excused (I1).
    void Down(uint64_t player);
    void Up(uint64_t player);
    void KillRate(uint64_t player, double xpRate);  // the core's rate for the kill whose XP comes next
    void XpGained(uint64_t player, uint32_t amount);
    // The party has gone: each open pull is lost, then the chains are read, the xp lines (none without a told
    // variant) and the mech line; nothing once closed.
    std::vector<std::string> Close(uint64_t nowMs);
    // The same, read once more first with the instance's states and sample as its last player leaves.
    std::vector<std::string> Close(std::array<uint8_t, BossCount> const& states, Sample const& sample, uint64_t nowMs);

private:
    // A pull's counts, afresh at each engage.
    struct PullCounts
    {
        uint64_t engaged = 0;
        std::optional<uint64_t> wiped;  // the party's last member dead
        // The end line's: the last reading while he fought, and his own evade if he left it by one.
        std::optional<double> healthPct;
        std::optional<double> homeYards;
        std::optional<uint32_t> living;
        std::optional<uint8_t> evade;
        // Mari
        uint32_t waters = 0;
        std::optional<uint64_t> water4;
        std::optional<uint64_t> burstStart;
        std::optional<uint64_t> burstLast;  // its latest start: a burst that is cut is cast again
        std::optional<uint64_t> burstEnd;
        std::optional<uint64_t> bubbleGone;
        bool bubble = false;
        uint32_t bubbleDmg = 0;
        uint32_t hydroVolleys = 0;
        uint32_t washTicks = 0;
        uint32_t watersTicks = 0;
        uint32_t washSeen = 0;
        double reach = 0.0;
        std::set<std::pair<uint32_t, uint64_t>> hydroPairs;
        std::map<uint64_t, uint32_t> washHits;
        bool loot = false;
        bool credit = false;
        // Lorewalker
        Variant told = Variant::None;
        uint32_t sunsDead = 0;
        bool zaoCorrupted = false;
        uint32_t intensity59051 = 0;
        uint32_t intensity59726 = 0;
        uint32_t ultimates = 0;
        std::map<uint64_t, uint64_t> sunFrom;  // selectable since
        std::set<uint64_t> sunsDone;
        uint64_t sunMax = 0;
        std::map<uint64_t, uint64_t> shaFrom;  // released at
        std::set<uint64_t> shasDone;
        uint64_t shaMax = 0;
        std::set<uint64_t> shasHit;
        uint32_t holder = 0;
        bool holderLoot = false;
        std::optional<bool> firstLootEmpty;
        // Liu
        std::optional<double> essencePct;
        std::optional<double> yulonPct;
        std::set<uint64_t> puddles;
        struct Streak
        {
            uint64_t last = 0;
            uint32_t ticks = 0;
        };
        std::map<std::pair<uint64_t, uint64_t>, Streak> fire;          // a player in one puddle
        std::map<uint64_t, std::pair<uint64_t, uint64_t>> fireChain;  // a player's hits, any puddle: first, last
        uint32_t fireMax = 0;
        std::optional<uint64_t> lethal;
        std::optional<uint64_t> breath;
        std::optional<uint64_t> liuDied;
        // the Sha
        uint32_t bounds = 0;
        uint32_t boundsByFigments = 0;
        uint32_t boundsExpired = 0;
        uint32_t doubtSeen = 0;
        uint32_t releaseHeals = 0;
        uint32_t touchDispels = 0;
        struct Wave  // one Bounds of Reality, from its cast's start
        {
            uint64_t at = 0;
            uint32_t living = 0;
            uint32_t made = 0;
            bool up = false;
        };
        std::vector<Wave> waves;
        uint32_t strayFigments = 0;  // made before any
    };
    // A chain's two readings and its seen flag, as a pull leaves them.
    struct MariChain
    {
        uint32_t waters = 0;
        bool burst = false;
        uint32_t water4ToBurst = 0;
        uint32_t burstEndToGone = 0;
    };
    struct LiuChain
    {
        uint32_t lethalToBreath = 0;
        bool lethalSeen = false;
        uint32_t breathToDone = 0;
    };
    struct Entrant
    {
        uint32_t number = 0;
        uint32_t level = 0;
        uint32_t needed = 0;
        uint64_t gained = 0;
        double gained5 = 0.0;
        uint32_t deadKills = 0;
        bool down = false;  // dead or a ghost, wherever the member is
        std::optional<double> rate;
    };
    // A HIT_SPELLS hit on a member, kept for the damage it is paid with (Q4).
    struct Kept
    {
        uint64_t attacker = 0;
        uint64_t atMs = 0;
        uint32_t maxHealth = 0;
        Hit line;
    };

    bool Open(Boss boss) const { return open[static_cast<std::size_t>(boss)]; }
    PullCounts& Of(Boss boss) { return counts[static_cast<std::size_t>(boss)]; }
    void Engage(Boss boss, uint64_t nowMs);
    std::vector<std::string> End(Boss boss, bool kill, bool partyLeft, Sample const& sample, uint64_t nowMs);
    static PullEnd EndOf(PullCounts const& c, bool kill, bool partyLeft, std::optional<uint32_t> alive);
    void Read(Sample const& sample, uint64_t nowMs);
    void FireHit(PullCounts& c, uint64_t player, uint64_t puddle, uint64_t nowMs);

    uint32_t instance;
    uint64_t openMs;
    bool closed = false;
    std::optional<uint64_t> lastRead;
    BossWatch watch;
    Pulls pulls;
    Mech mech;
    std::array<uint8_t, BossCount> lastStates{};
    std::array<bool, BossCount> open{};
    std::array<PullCounts, BossCount> counts{};
    std::array<bool, BossCount> killed{};
    std::optional<MariChain> lastMari;
    std::optional<LiuChain> lastLiu;
    Variant told = Variant::None;
    std::optional<uint64_t> secondDone;
    std::optional<uint64_t> twinAt;
    std::optional<uint64_t> scrollkeepersAt;
    std::optional<uint64_t> fountainAt;
    uint32_t courtyard = 0;
    std::optional<uint64_t> kill17;
    std::optional<uint64_t> liuAdded;
    uint32_t libElites = 0;
    uint32_t payingKills = 0;
    std::set<uint64_t> touchHolders;
    std::map<uint64_t, Entrant> entrants;
    std::map<uint64_t, Kept> kept;
};

// The training build's run setup. The sets runner asks for the next run's Lorewalker story before each one-run
// plan; the next map 960 instance made takes it, which the open line names (A21 Q2). Each member's XP is zeroed
// once per instance, at its first entry, so a corpse run's return never zeroes it again (Q1).
class RunSetup
{
public:
    // "" when set; "force_pending" while an earlier force waits unconsumed (the plan before it never ran); "bad_force"
    // for none.
    std::string_view Force(Variant variant);
    void Clear();
    std::optional<Variant> Pending() const { return pending; }
    // The force an instance takes, once: the pending one at its first call, None when none waits; the same after. A
    // stimulus's instance takes None and leaves a pending force for the sets instance after it.
    Variant Consume(uint32_t instance, bool stimulus);
    std::optional<Variant> ForcedOf(uint32_t instance) const;
    bool ZeroXp(uint32_t instance, uint64_t player);  // true the first time the member enters the instance

private:
    std::optional<Variant> pending;
    std::map<uint32_t, Variant> forced;
    std::set<std::pair<uint32_t, uint64_t>> zeroed;
};
}  // namespace Dojo::Tjs

#endif
