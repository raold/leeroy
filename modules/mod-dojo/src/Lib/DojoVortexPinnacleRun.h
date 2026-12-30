// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Vortex Pinnacle observer's run: pure (no core headers), fed by the runtime from the core's hooks and its 200 ms
// samples. It writes DojoVortexPinnacle.h's lines and the mech fields (task9-prereg.md, sections 2, 8 and 9). A time
// that cannot be read exactly errs long, so it can only fail a run falsely. Times are ms since the run's open unless a
// line says otherwise.

#ifndef MOD_DOJO_VORTEX_PINNACLE_RUN_H
#define MOD_DOJO_VORTEX_PINNACLE_RUN_H

#include "DojoVortexPinnacle.h"

#include <array>
#include <cstdint>
#include <map>
#include <optional>
#include <set>
#include <string>
#include <vector>

namespace Dojo::VortexPinnacle
{
// The ids the run reads, mod-leeroy's (the observer pins them against its VortexPinnacle.h).
inline constexpr uint32_t ErtanEntry = 43878, AltairusEntry = 43873, AsaadEntry = 43875;
inline constexpr uint32_t ErtansVortex = 46007, InvisibleStalker = 42844, AirCurrent = 47305;
inline constexpr uint32_t StormTarget = 46387, UnstableField = 46492, GroundingField = 47000, SkyfallStar = 52019;
inline constexpr uint32_t EdgeVisual = 86329, EdgeAura = 86310, EdgeCheck = 86284;
inline constexpr uint32_t EdgeStrike = 86299;  // the hit member's own cast, which a vortex answers with EdgeDamage
inline constexpr uint32_t EdgeDamage = 86309;
inline constexpr uint32_t CycloneShield = 86292, CallTheWind = 88244, SafeArea = 88350, LightningBlast = 88357;
inline constexpr uint32_t Breath = 88322, BreathDamage = 88308, Supremacy = 87553;
inline constexpr uint32_t GaleStrong = 85159, GaleWeak = 85085;

inline constexpr uint32_t CurrentCount = 4;
inline constexpr uint64_t LandMs = 5000;           // a port without its landing by then landed nowhere
inline constexpr uint64_t CurrentsMs = 10000;      // the Air Currents are read this long after a pull's end
inline constexpr uint64_t SafeAreaMs = 10000;      // alt_safe_10s
inline constexpr uint64_t AfterKillMs = 5000;      // summons_alive_5s and trash_due
inline constexpr uint64_t GaleQuietMs = 1000;      // gale_quiets
inline constexpr uint64_t RespawnDueS = 86400;     // a saved respawn nearer than this is due
inline constexpr uint64_t LateDeathMs = 5000;      // the instance gives a late death its long respawn 3 s after it

struct Point
{
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;
};

// One member of the party in the instance, at a sample.
struct MemberSample
{
    uint32_t guid = 0;
    bool alive = false;
    std::optional<Island> ground;  // mod-leeroy's IslandOfGround: alive and under 2 yd over an island's floor
    bool floor = false;            // any floor within 10 yd below it
    bool teleporting = false;      // a teleport called and not yet done
    Point at;
};
struct CurrentSample
{
    uint64_t guid = 0;
    bool carrying = false;  // it holds 88244
};
struct GaleSample
{
    uint64_t guid = 0;
    bool quiet = false;
};
// One creature row of a boss's trash group. dueInS is its saved respawn's distance, none without a saved one.
struct TrashSpawn
{
    Boss group = Boss::Ertan;
    uint32_t guid = 0;  // its spawn id
    bool dead = false;
    std::optional<uint64_t> dueInS;
};
// The instance at one moment, as the runtime reads it.
struct World
{
    std::vector<MemberSample> members;
    std::vector<CurrentSample> currents;  // at most one for each of the four Air Currents' spawn ids
    std::vector<GaleSample> gales;
    std::vector<uint32_t> summons;  // the entries of the living TempSummons
    std::vector<TrashSpawn> trash;
    std::array<std::optional<double>, BossCount> bossHp{};  // in percent, none for a boss not in the world
};

// A teleport about to start inside the map (the core's OnPlayerBeforeTeleport).
struct Teleport
{
    uint32_t guid = 0;
    std::optional<Island> box;  // the catch box holding the member at this instant
    Place spot = Place::Other;  // the named point within 1 yd of the destination
    std::optional<Island> to;   // the island the destination stands on
    Point dest;
};

// Where the members stand (C1, C2, C10): each one's island at its first grounded sample and at each change, its
// teleports and their landings, and the longest a living one stayed without a floor.
class Walk
{
public:
    // The port's line. None for a second call to the same spot before the landing (the core calls the hook again for
    // a delayed teleport), nor for a jump to nowhere named that stays on the member's island.
    std::optional<std::string> Port(Teleport const& teleport, uint64_t ms);
    // The landings, then the islands. live is each island's leg, as the boss states have it.
    std::vector<std::string> Sample(std::vector<MemberSample> const& members, std::array<bool, IslandCount> const& live,
                                    uint64_t ms);
    uint64_t VoidMsMax() const;

private:
    struct Pending
    {
        Place spot = Place::Other;
        Point dest;
        uint64_t ms = 0;
    };
    struct Fall
    {
        uint64_t last = 0;             // the member's last sample, at its first one the walk's sample before
        std::optional<uint64_t> from;  // since the last sample that had a floor
    };
    std::map<uint32_t, Island> islands;
    std::map<uint32_t, Pending> pending;
    std::map<uint32_t, Fall> falls;
    uint64_t sampled = 0;  // the last sample, at first the run's open
    uint64_t voidMax = 0;
};

// A creature's death as the core's death hook sees it, last in Unit::Kill: its loot filled, its kill's XP given.
struct CreatureDeath
{
    uint32_t entry = 0;
    bool recipient = false;       // it has a loot recipient: the party's kill
    bool xp = true;               // without CREATURE_FLAG_EXTRA_NO_XP
    bool elite = false;           // of elite rank or above
    std::vector<uint32_t> items;  // its loot's item ids, quest items included
    uint32_t copper = 0;
    bool summon = false;          // a TempSummon
};

// The run: one map 657 instance from its first player in to its last player out. The runtime gives it the boss states
// once at the open (the baseline) and then at each change; a pull's kill fields start afresh at its engage, and a boss
// the run saw killed has every one of them written at the close but one never read (summons_alive_5s and trash_due
// when the run closes within AfterKillMs).
class Run
{
public:
    Run(uint32_t instance, uint64_t openMs);
    uint32_t Instance() const;
    std::string Opened() const;
    bool Closed() const;

    std::vector<std::string> BossStates(std::array<uint8_t, BossCount> const& states, World const& world,
                                        uint64_t nowMs);
    std::vector<std::string> Sample(World const& world, uint64_t nowMs);
    std::vector<std::string> Close(std::array<uint8_t, BossCount> const& states, World const& world, uint64_t nowMs);

    std::optional<std::string> Port(Teleport const& teleport, uint64_t nowMs);
    // A creature row of a boss's trash group added to the world: its line when that boss is dead.
    std::optional<std::string> Added(Boss group, uint32_t guid, uint64_t nowMs);
    // A creature row of a boss's trash group died, by its spawn id: the close leaves out one dead for less than
    // LateDeathMs.
    void TrashDied(uint32_t guid, uint64_t nowMs);

    void TankLoss(uint32_t damage, uint32_t maxHealth);  // in every open pull
    // The core's spell hooks: a cast begun and one gone off, with or without a target.
    void CastStarted(uint32_t spell);
    void CastDone(uint32_t spell);
    void EdgeCast(bool held);  // a member's 86299, and whether Ertan holds 86310
    void AuraApplied(uint32_t spell, uint32_t entry);  // on a creature
    void SafeAreaOn(uint32_t member, uint64_t nowMs);  // 88350 on a member, by its low GUID; none after SafeAreaMs
    void Summoned(uint32_t entry);
    void GaleHit(uint64_t gale, uint64_t nowMs);  // the party's harmful hit on a Howling Gale
    // A hit on a member of a spell the judge names, its damage with what was absorbed. aimed: this Chilling Breath was
    // cast at this member. Its line, with the ms from its boss's engage; none with that boss not engaged, for another
    // spell, or without a maximum health.
    std::optional<std::string> MemberHit(Hit hit, bool aimed, uint32_t damage, uint32_t maxHealth, uint64_t nowMs);

    // Members are numbered from 1 in the order they first entered, at their first entry's level.
    void Entered(uint64_t player, uint32_t level, bool alive = true);
    std::optional<uint32_t> Number(uint64_t player) const;
    void MemberDown(uint64_t player);
    void MemberUp(uint64_t player);
    void KillRate(uint64_t player, double xpRate);  // the core's rate for the kill whose XP comes next
    void XpGained(uint64_t player, uint32_t amount);
    void Credited(uint32_t creditEntry, uint32_t members);
    // A boss's loot waits for the close and its credit; an elite the party killed writes its gold line now.
    std::optional<std::string> Died(CreatureDeath const& death);

private:
    struct PullCounts
    {
        std::array<uint32_t, std::size_t(MechId::Count)> n{};
        uint64_t engaged = 0;
        std::set<uint32_t> safe;  // the members 88350 reached within SafeAreaMs
        std::optional<bool> safe10s;
        std::set<uint32_t> trashDead;  // the group's dead at the done, by spawn id
        bool after = false;            // the readings AfterKillMs past the done are in
        // The pull's last sample, for its end line and a pull that ends before SafeAreaMs.
        bool sampled = false;
        std::optional<double> hp;
        std::set<uint32_t> living;
        struct Wipe
        {
            uint64_t ms = 0;
            std::optional<double> hp;
        };
        std::optional<Wipe> wiped;  // the first sample that found the whole party dead, whoever stands up later
    };
    struct OwedCurrents
    {
        uint32_t pull = 0;
        bool kill = false;
        uint64_t due = 0;
    };
    struct QuietOwed
    {
        uint64_t gale = 0;
        uint64_t ms = 0;
    };
    struct Entrant
    {
        uint32_t number = 0;
        uint32_t level = 0;
        uint64_t gained = 0;
        double gained5 = 0.0;
        uint32_t deadKills = 0;
        bool down = false;
        std::optional<double> rate;
    };
    uint64_t Since(uint64_t nowMs) const;
    void Count(MechId field);
    bool Dead(Boss boss) const;
    std::array<bool, IslandCount> Live() const;
    std::vector<std::string> Apply(std::array<uint8_t, BossCount> const& states, World const& world, uint64_t ms);
    // What the run is owed by now: landings, islands and falls, a kill's readings AfterKillMs after it, a pull's Air
    // Currents and the gales' phases. The close takes it too, but not the open pulls' party: it has left by then.
    std::vector<std::string> Read(World const& world, uint64_t ms);
    void End(Boss boss, Result result, World const& world, uint64_t ms, std::vector<std::string>& lines);
    std::string ReadCurrents(World const& world);
    static bool AllSafe(PullCounts const& pull);

    uint32_t instance;
    uint64_t openMs;
    bool closed = false;
    Dungeon::BossWatch<Boss, BossCount> watch;
    Dungeon::Pulls<Boss, BossCount> pulls;
    std::array<uint8_t, BossCount> states{};
    std::array<bool, BossCount> open{};
    std::array<PullCounts, BossCount> counts{};
    std::array<std::optional<PullCounts>, BossCount> kills{};  // each kill pull's
    std::array<uint64_t, BossCount> doneMs{};
    std::map<uint32_t, uint64_t> trashDiedMs;  // each trash creature's last death, by spawn id
    Walk walk;
    std::set<uint64_t> engagedCurrents;  // the Air Currents at Altairus's last engage
    std::optional<OwedCurrents> currents;
    std::map<uint64_t, bool> galeQuiet;  // each gale's phase at the last sample
    std::vector<QuietOwed> galeOwed;
    uint32_t galeCasts = 0;
    uint32_t galeHits = 0;
    uint32_t galeQuiets = 0;
    std::map<uint64_t, Entrant> entrants;
    uint32_t payingKills = 0;
    std::array<std::optional<std::vector<uint32_t>>, BossCount> bossLoot{};
    std::array<uint32_t, BossCount> credit{};
};
}  // namespace Dojo::VortexPinnacle

#endif
