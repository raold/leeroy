// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Throne of the Tides observer's pure parts: the lines the gate's judge (dojo/leeroy_dojo/realm/tott.py) reads.
// The pull tracker and the boss watch are DojoDungeon's.

#ifndef MOD_DOJO_TOTT_H
#define MOD_DOJO_TOTT_H

#include "DojoDungeon.h"

#include <array>
#include <cstddef>
#include <cstdint>
#include <map>
#include <optional>
#include <set>
#include <string>
#include <string_view>
#include <vector>

namespace Dojo::Tott
{
// The bosses, in the instance's encounter order (mod-leeroy's ThroneOfTheTides.h: DATA_LADY_NAZJAR 0 to DATA_OZUMAT
// 3).
enum class Boss : uint8_t
{
    Nazjar,
    Ulthok,
    Ghursha,
    Ozumat
};
inline constexpr std::size_t BossCount = 4;

// S5: the level whose XP a clear is judged by, the judge's XP_LEVEL.
inline constexpr uint32_t XpStimLevel = 81;

// mod-leeroy's ThroneOfTheTides.h and its spells.
namespace Id
{
inline constexpr uint32_t Map = 643;
inline constexpr uint32_t ProgressData = 4;  // DATA_CURRENT_EVENT_PROGRESS: Progress, LeeroyTottPolicy.h
inline constexpr uint32_t DoorOneData = 6;   // the instance data a sample reads its objects by
inline constexpr uint32_t DoorFourData = 8;
inline constexpr uint32_t NeptulonData = 15;
inline constexpr uint32_t ErunakData = 17;
inline constexpr uint32_t OzumatData = 3;
inline constexpr uint32_t FirstInvaders = 1;
inline constexpr uint32_t DefenseSystemUsed = 3;
inline constexpr uint32_t UlthokArrived = 4;
inline constexpr uint32_t Nazjar = 40586;
inline constexpr uint32_t Ulthok = 40765;
inline constexpr uint32_t Ghursha = 40788;
inline constexpr uint32_t Ozumat = 44566;
inline constexpr uint32_t Erunak = 40825;
inline constexpr uint32_t Neptulon = 40792;
inline constexpr uint32_t Sapper = 44752;      // Faceless Sapper
inline constexpr uint32_t Sentry = 40925;      // Tainted Sentry
inline constexpr uint32_t Corruption = 40923;  // Unstable Corruption
inline constexpr uint32_t Door1 = 204338;
inline constexpr uint32_t Door4 = 204341;
inline constexpr uint32_t WaterspoutShield = 75683;
inline constexpr uint32_t GeyserEruption = 75700;
inline constexpr uint32_t ShockBlast = 76008;
inline constexpr uint32_t FissureDamage = 76085;  // Dark Fissure's 1 s tick (76066 triggers it)
inline constexpr uint32_t ErunakHeld = 76616;
inline constexpr uint32_t AbsorbMagic = 76307;
inline constexpr uint32_t Enslave = 76207;
inline constexpr uint32_t AbsorbMagicHeal = 76308;
inline constexpr uint32_t UnrelentingAgony = 76339;
inline constexpr uint32_t TidalSurge = 76155;
}  // namespace Id

// The spells whose flat amounts the judge's C6 reports.
inline constexpr std::array<uint32_t, 1> FlatSpells = { Id::TidalSurge };

char const* BossName(Boss boss);
std::optional<Boss> BossFromName(std::string_view name);

using FightLine = Dungeon::FightLine<Boss>;
std::string FormatFight(FightLine const& line);
// How a pull ended, after its other lines: for reading a lost pull, no gate reads it.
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
    std::optional<double> bossPct;  // the last reading while it fought: a boss that evades is whole again at once
    std::optional<uint32_t> alive;
};
std::string FormatEnd(EndLine const& line);
// One Ozumat pull: Neptulon's lowest health in it, in percent.
std::string FormatNeptulon(uint32_t pull, bool kill, uint32_t minPct);

// The judge's MECH fields, in its order. Two are rates (IsRate); the rest are counts and flags.
enum class MechId : std::size_t
{
    DoneMask,
    NazjarShields,
    GeyserCasts,
    GeyserHits,
    ShockInterrupts,
    FissureCasts,
    FissureStreakSMax,
    ErunakReleasePct,
    ErunakFriendly,
    AbsorbCasts,
    AbsorbHealPct,
    EnslaveMsMax,
    EnslaveUpdateMs,
    AgonyInterrupts,
    NeptulonAlive,
    SappersKilled,
    SurgeAll,
    P3Ms,
    P3Dealers,
    P3DealersHit,
    OzumatReach,
    Door1Samples,
    Door1Shut,
    DefenseUsed,
    UlthokSummoned,
    UlthokAfterDefenseMs,
    StallsBeforeUlthok,
    Sentry4Dead,
    Door4Opened,
    Door4AfterMs,
    CorruptionsRead,
    Corruptions65s,
    Corruptions120s,
    CorruptionsNew,
    CharmedAtEnd,
    CharmAfterMsMax,
    BeforeUlthokSamples,
    CorruptionsBeforeMax,
    StallSamples,
    Count
};

inline constexpr std::array<char const*, std::size_t(MechId::Count)> MechNames = {
    "done_mask", "nazjar_shields", "geyser_casts", "geyser_hits", "shock_interrupts", "fissure_casts",
    "fissure_streak_s_max", "erunak_release_pct", "erunak_friendly", "absorb_casts", "absorb_heal_pct",
    "enslave_ms_max", "enslave_update_ms", "agony_interrupts", "neptulon_alive", "sappers_killed", "surge_all", "p3_ms",
    "p3_dealers", "p3_dealers_hit", "ozumat_reach", "door1_samples", "door1_shut", "defense_used", "ulthok_summoned",
    "ulthok_after_defense_ms", "stalls_before_ulthok", "sentry4_dead", "door4_opened", "door4_after_ms",
    "corruptions_read", "corruptions_65s", "corruptions_120s", "corruptions_new", "charmed_at_end",
    "charm_after_ms_max", "before_ulthok_samples", "corruptions_before_max",
    "stall_samples"
};
static_assert(
    [] {
        for (char const* name : MechNames)
            if (!name)
                return false;
        return true;
    }(),
    "every mech field has a name");

constexpr bool IsRate(MechId id) { return id == MechId::AbsorbHealPct || id == MechId::OzumatReach; }

struct Mech
{
    std::array<uint32_t, std::size_t(MechId::Count)> values{};  // a rate's slot stays 0: see rates
    std::array<double, std::size_t(MechId::Count)> rates{};

    void Add(MechId id, uint32_t n = 1) { values[std::size_t(id)] += n; }
    void Raise(MechId id, uint32_t value)
    {
        if (value > values[std::size_t(id)])
            values[std::size_t(id)] = value;
    }
    void Set(MechId id, uint32_t value) { values[std::size_t(id)] = value; }
    void Flag(MechId id, bool on) { values[std::size_t(id)] = on ? 1 : 0; }
    void SetRate(MechId id, double value) { rates[std::size_t(id)] = value; }
};

// The open line starts a run's span, at its first player in, and the mech line closes it; both name the instance,
// which the runner pairs with the dc record (the judge reads neither). A rate below zero, not finite or too large is
// written "invalid", which the judge reads as no data.
std::string FormatOpen(uint32_t instance);
std::string FormatMech(uint32_t instance, Mech const& mech);
std::string FormatFlat(uint32_t spell, int32_t amount);
// One Enslave as the party had it, written as the member is let go, before the script's own tott_enslave_end: the
// fewest living, free non-healers there were at any moment of it, and, over the seconds from EnslaveLookFromMs in
// (looks), how often one of them had the member as its attack target (on) of all the times one was looked at (of).
struct EnslaveLine
{
    uint64_t player = 0;
    uint32_t freeMin = 0;
    uint32_t looks = 0;
    uint32_t on = 0;
    uint32_t of = 0;
};
inline constexpr uint64_t EnslaveLookFromMs = 2000;
std::string FormatEnslave(EnslaveLine const& line);
// A member alive without Tidal Surge at the last reading before Ozumat's beaten blow: whom a kill's surge_all=0 stands
// on. A death takes the surge off, and the script gives it back up to 500 ms after a raise. Every time is counted from
// that reading: back to the member's last death in the pull and to the raise after it, on to the surge's return and to
// the blow. None: not seen. G7 tells by them a kill that missed the surge only as after a raise.
struct SurgeLine
{
    uint32_t pull = 0;
    uint32_t lacking = 0;  // how many lacked it at that reading, so that a lost line shows
    uint64_t player = 0;
    bool spirit = false;  // Spirit of Redemption: has died, though the core still has the priest alive
    std::optional<uint64_t> diedMs;
    std::optional<uint64_t> raisedMs;
    std::optional<uint64_t> renewedMs;
    std::optional<uint64_t> blowMs;
};
std::string FormatSurge(SurgeLine const& line);
// member: its number among the players who entered, from 1.
// gained5: its share of each kill as if five members were alive (Tjs::Gained5); none once a payment's rate was unread.
// missed: the paid kills the player was not there alive for, of payingKills in the run.
std::string FormatXpStim(uint32_t member, uint32_t level, uint32_t gained, std::optional<uint32_t> gained5,
                         uint32_t needed, uint32_t missed, uint32_t payingKills);
// The stimuli's lines (DojoTottStim.h; src/Runtime/DojoTottStimulus.cpp), each with tott.py's STIM fields in order.
std::string FormatWipeStim(uint32_t gossipBackMs, bool phase2, bool leftOver);  // leftOver: Ozumat of the wiped attempt
std::string FormatRestartStim(bool ulthokSummoned, bool engaged, bool forced);
std::string FormatQuickKillStim(Boss boss, uint32_t killMs, uint32_t aurasLeft);
std::string FormatSentriesStim(bool door4Open, uint32_t corruptions);
std::string FormatElevatorStim(uint32_t members, uint32_t reached, uint32_t slowestMs);
// S3's proof that the two units that never fight don't heal either: a creature out of combat gives itself a third of
// its health every two seconds, unless its script stops it. The unit's health is halved, then read RegenReadMs later
// (DojoTottStim.h). A line of its own, written at the reading, so nothing that goes wrong after it can lose it.
enum class RegenUnit : uint8_t
{
    Sapper,
    Ozumat
};
std::string FormatRegen(RegenUnit unit, uint64_t maxHealth, uint64_t half, uint64_t after, uint64_t ms);
// A spawned mob's fight with the party, a boss's too, whose join is his engage on the same clock: for reading a try a
// patrol may have walked into. No gate reads it.
enum class TrashEvent : uint8_t
{
    Join,  // the fight begins
    Died,
    Left   // it lives but no longer fights the party: it evaded, despawned, or the party got away
};
struct TrashMob
{
    uint32_t entry = 0;
    uint64_t spawn = 0;
};
std::string FormatTrash(uint32_t instance, TrashEvent event, TrashMob const& mob, uint64_t ms);  // ms: into the run

using Dungeon::BossEvent;
using Dungeon::Who;
using Pulls = Dungeon::Pulls<Boss, BossCount>;
using BossWatch = Dungeon::BossWatch<Boss, BossCount>;

// What the runtime reads of the instance each second.
struct Sample
{
    uint32_t progress = 0;  // the event progress (Id::ProgressData)
    bool door1Open = false;
    bool door4Open = false;
    bool erunakFriendly = false;
    bool neptulonAlive = false;
    uint32_t neptulonHealth = 0;
    uint32_t neptulonMaxHealth = 0;
    bool ozumatAttackable = false;  // phase 3: selectable
    bool ozumatBeaten = false;      // alive at 1 HP: his beaten blow has landed (his script keeps exactly 1)
    double ozumatReach = 0.0;
    bool surgeAll = false;          // Tidal Surge on every living member
    std::set<uint64_t> unsurged;    // the living members without it
    std::set<uint64_t> spirits;     // the living members in Spirit of Redemption
    bool stalled = false;           // dungeon-clear's leader stalled
    bool stallRead = false;         // a bot running dungeon-clear was there and its stall reason was read
    std::set<uint64_t> corruptions;  // the Unstable Corruptions alive
    std::set<uint64_t> charmed;      // the players charmed
    std::set<uint64_t> dealers;      // the damage dealers alive
    std::map<uint64_t, uint64_t> nonHealers;  // the living, free (not charmed) non-healers: each one's attack target
    std::array<std::optional<double>, BossCount> bossPct{};  // each boss's health; none: not there, or dead
    std::optional<uint32_t> alive;                           // the members alive; none: nobody is there
};

// The mobs that fight the party in one run: a line as each fight begins and one as it ends. A mob that left and comes
// back begins another. Apart from Run, so that nothing here can change a line the judge reads.
class TrashWatch
{
public:
    TrashWatch(uint32_t instance, uint64_t openedMs) : instance(instance), openedMs(openedMs) { }
    // A mob starting on the party: its line, or none if it was fighting already.
    std::vector<std::string> Joined(uint64_t guid, TrashMob const& mob, uint64_t nowMs);
    // Any unit's death: a line if it was fighting.
    std::vector<std::string> Died(uint64_t guid, uint64_t nowMs);
    // Each second, the living mobs that fight the party: those gone since have left, and one not seen to start (it
    // began on somebody else) joins here.
    std::vector<std::string> Read(std::map<uint64_t, TrashMob> const& seen, uint64_t nowMs);

private:
    std::string Line(TrashEvent event, TrashMob const& mob, uint64_t nowMs) const;

    uint32_t instance;
    uint64_t openedMs;
    std::map<uint64_t, TrashMob> fighting;
};

// One map 643 instance's run, from its first player in to its last player out: its lines, ids and counts only. A
// "kill pull" field starts afresh at that boss's engage and is kept at its kill; the rest cover the whole run.
class Run
{
public:
    explicit Run(uint32_t instance) : instance(instance) { }
    uint32_t Instance() const { return instance; }

    // The bosses and the instance's progress as the first player enters: the run's start, so a pull begun or the defense
    // used before the first tick is this run's. The rest of the party entering changes nothing.
    void Baseline(std::array<uint8_t, BossCount> const& states, uint32_t progress, uint64_t nowMs);
    // Each second: the bosses' encounter states and the sample. Each pull that ends gives its fight line, an Ozumat
    // pull then its Neptulon line, and its end line last. The bosses' events come first, then the sample is read: the
    // second of a boss's done is not one of its pull's samples, since his done can despawn what the pull is judged by.
    // Ozumat's end readings (Neptulon, the surge, the damage dealers) stop at the last second before his beaten blow,
    // which strips the surge from every player three seconds before his done. The first reading is the run's start:
    // event progress already past the defense system or Ulthok's arrival then is not this run's.
    std::vector<std::string> Tick(std::array<uint8_t, BossCount> const& states, Sample const& sample, uint64_t nowMs);
    // Counted in every open pull, up to the health the tank had: a killing blow's overkill is no loss.
    void TankDamage(uint32_t damage, uint32_t health, uint32_t maxHealth);
    void Cast(uint32_t casterEntry, uint32_t spell);         // a cast that went off
    void CastBegun(uint32_t spell);                          // any cast that started, kicked or not
    void Interrupted(uint32_t casterEntry, uint32_t spell);  // a kick: a cast cancelled, its school locked out
    // A landed hit (not missed or immune) of a spell with an interrupt effect, from its cast's hook. Unrelenting Agony
    // is an instant self-aura that no kick cancels: Ghur'sha's script ends it on such a hit while it runs and counts
    // that (tott_agony_interrupted), and an instant spell's hits come before its cast hook, so a hit in the tick his
    // Agony ended is that kick. One kick to each end.
    void InterruptHit(uint32_t victimEntry, uint64_t nowMs);
    // A creature's update and its interval: Ghur'sha's script ends an Enslave at his first update 20 s in.
    void Updated(uint32_t entry, uint32_t diff);
    // A spell's hit on a unit, damage or not, by its caster (each Dark Fissure ticks as its own; 0: none known).
    void SpellHit(Who victim, uint32_t spell, uint64_t nowMs, uint64_t caster = 0);
    void Heal(uint32_t targetEntry, uint32_t spell, uint32_t amount, uint32_t maxHealth);
    void Damage(uint64_t attacker, uint32_t victimEntry);  // a player's damage, at least one point
    // A hit on Ozumat as it lands, with his health before it: his script caps his beaten blow to leave him exactly 1.
    void Struck(uint32_t health, uint32_t damage, uint64_t nowMs);
    // An aura applied or stacked (stacks: after it), with each aura effect's amount. A FLAT spell's first stack on a
    // player gives a flat line for each amount not seen before; nothing else gives a line.
    std::vector<std::string> AuraApplied(Who who, uint32_t spell, uint32_t stacks, std::vector<int32_t> const& amounts,
                                         uint64_t nowMs);
    // The unit's health is read as the aura leaves it: Erunak's release, before the core heals him out of combat. An
    // Enslave gives its line.
    std::vector<std::string> AuraRemoved(Who who, uint32_t spell, uint64_t nowMs, uint32_t health = 0,
                                         uint32_t maxHealth = 0);
    void Died(Who who, uint64_t nowMs);
    void Raised(uint64_t player, uint64_t nowMs);
    // S5: a player entering, with its level, that level's XP to the next and the level cap; its first entry stands.
    // A player who entered at XpStimLevel below the cap gets an xp line at close, before the mech line, with the kill
    // XP it was given here (before any rested bonus), even none, and the paid kills it missed. At the cap no XP can
    // come, so no line: no data.
    void Entered(uint64_t player, uint32_t level, uint32_t needed, uint32_t cap);
    void KillRate(uint64_t player, double xpRate);  // the core's rate for the kill whose XP comes next
    // One player's XP for a kill, with the players alive in the instance at it. The core rewards a kill in one tick, so
    // the victim and the time name it; whoever is not among the living missed it, whatever it was given.
    void XpGained(uint64_t player, uint32_t amount, uint64_t victim, std::set<uint64_t> const& living, uint64_t nowMs);
    // The party has gone: each pull still open is lost. Their lines, those of the Enslaves still on, the xp lines, then
    // the mech line; nothing once closed.
    std::vector<std::string> Close(uint64_t nowMs);
    // The same, with the bosses' states and the sample as the instance has them when its last player leaves: read once
    // more first, so a boss dead in the second before is a kill rather than a lost pull.
    std::vector<std::string> Close(std::array<uint8_t, BossCount> const& states, Sample const& sample, uint64_t nowMs);

private:
    // A kill pull's counts, started afresh at each engage.
    struct PullCounts
    {
        std::optional<double> bossPct;  // the boss's health when last read
        uint64_t engaged = 0;
        struct Wipe
        {
            uint64_t ms = 0;
            std::optional<double> bossPct;
        };
        std::optional<Wipe> wiped;  // the first reading that found the whole party dead, whoever stands up later
        uint32_t shields = 0;
        uint32_t geyserCasts = 0;
        uint32_t geyserHits = 0;
        uint32_t shockKicks = 0;
        uint32_t fissureCasts = 0;
        uint32_t fissureMax = 0;
        struct Streak
        {
            uint64_t last = 0;  // its last tick
            uint32_t ticks = 0;
        };
        std::map<std::pair<uint64_t, uint64_t>, Streak> fissure;  // a player in one fissure
        std::map<uint64_t, std::pair<uint64_t, uint64_t>> fissureChain;  // a player's hits, any fissure: first, last
        uint32_t releasePct = 0;
        uint32_t absorbCasts = 0;
        double absorbPct = 0.0;
        uint32_t agonyKicks = 0;
        std::optional<uint64_t> died;  // Ghur'sha's death
        uint32_t neptulonMinPct = 100;
        bool neptulonAlive = false;
        bool surgeAll = false;
        struct Fall
        {
            std::optional<uint64_t> died;    // the last time
            std::optional<uint64_t> raised;  // since
        };
        std::map<uint64_t, Fall> falls;  // a player's in this pull
        struct Unsurged
        {
            Fall fall;  // as the reading found it
            bool spirit = false;
            std::optional<uint64_t> renewed;
        };
        std::map<uint64_t, Unsurged> unsurged;  // the living without the surge at the last reading before the blow
        uint64_t surgeRead = 0;                 // when that was
        std::optional<uint64_t> struck;         // the blow as it landed, after that reading
        uint32_t sappers = 0;
        std::optional<uint64_t> blow;    // Ozumat's beaten blow first seen: his end readings and phase 3 stop
        std::optional<uint64_t> phase3;  // the sample before its first one
        double reach = 0.0;
        std::set<uint64_t> dealers;  // phase 3's last sample's
        std::set<uint64_t> hitters;
    };
    bool Open(Boss boss) const { return open[static_cast<std::size_t>(boss)]; }
    PullCounts& Of(Boss boss) { return counts[static_cast<std::size_t>(boss)]; }
    void Engage(Boss boss, uint64_t nowMs);
    std::vector<std::string> End(Boss boss, bool kill, Sample const& sample, uint64_t nowMs, bool left = false);
    void Read(Sample const& sample, uint64_t nowMs);
    struct Hold
    {
        uint64_t since = 0;
        EnslaveLine line;
    };
    std::vector<std::string> CloseEnslaves(uint64_t nowMs);
    void EnslaveEnded(uint32_t ms, uint32_t updateMs);  // the longest keeps its update interval
    void StartAt(uint32_t progress);                    // what is past already is not this run's
    void CountFree(Hold& hold) const;                   // lowers the hold's fewest free non-healers to what is seen

    uint32_t instance;
    bool closed = false;
    bool started = false;
    std::optional<uint64_t> lastRead;  // the last sample's time, the baseline's before the first
    std::optional<uint32_t> lastAlive;  // the members alive when last read
    BossWatch watch;
    Pulls pulls;
    Mech mech;
    std::array<uint8_t, BossCount> lastStates{};
    std::array<bool, BossCount> open{};
    std::array<PullCounts, BossCount> counts{};
    bool ulthokEngaged = false;
    bool ulthokDone = false;
    bool defenseBefore = false;  // past it at the first reading: not this run's
    bool ulthokBefore = false;
    std::optional<uint64_t> defenseAt;
    bool ulthokSeen = false;
    bool wasStalled = false;
    uint32_t sentriesDead = 0;
    std::optional<uint64_t> fourthSentryAt;
    bool door4ShutBefore = false;
    bool lastDoor4Open = false;
    std::optional<uint64_t> door4OpenAt;
    std::set<uint64_t> lastCorruptions;
    bool read65 = false;
    std::optional<uint64_t> charmFrom;  // Ghur'sha's death; a wipe or evade: the second before it was seen
    std::set<uint64_t> charmWatch;      // the players charmed then
    std::set<uint64_t> lastCharmed;     // the last sample's
    std::map<uint64_t, Hold> enslaved;  // a player: its Enslave
    std::map<uint64_t, uint64_t> lastNonHealers;  // the last sample's, less those who died since
    uint32_t ghurshaUpdateMs = 0;           // his last update's interval
    std::optional<uint64_t> agonyEnded;     // his last Agony's end, until a kick takes it
    std::set<std::pair<uint32_t, int32_t>> flats;
    struct Entrant
    {
        uint32_t level;
        uint32_t needed;
        uint32_t cap;
        uint64_t gained;
        uint32_t missed;
        std::optional<double> gained5{ 0.0 };
        std::optional<double> rate{};
    };
    std::map<uint64_t, Entrant> entrants;
    std::set<std::pair<uint64_t, uint64_t>> paid;  // the paid kills: the victim, when
};
}  // namespace Dojo::Tott

#endif
