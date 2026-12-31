// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Stonecore observer's run parts (Task 9): the watches its run is built from, each pure (no core headers) and fed
// by src/Runtime/DojoStonecoreObserver.cpp from the core's hooks and its 200 ms samples. Each writes DojoStonecore.h's
// lines, or the mech fields the judge cross-checks them with (task9-prereg.md; the PM's rulings of 2026-12-23 and
// #733).
// Times are ms since the run's open unless a line says otherwise.

#ifndef MOD_DOJO_STONECORE_RUN_H
#define MOD_DOJO_STONECORE_RUN_H

#include "DojoStonecore.h"

#include <array>
#include <cstdint>
#include <map>
#include <optional>
#include <set>
#include <string>
#include <string_view>
#include <tuple>
#include <utility>
#include <vector>

namespace Dojo::Stonecore
{
// The ids the run reads, mod-leeroy's Stonecore's (the observer pins them against its Stonecore.h).
inline constexpr uint32_t CorborusEntry = 43438, SlabhideEntry = 43214, OzrukEntry = 42188, AzilEntry = 42333;
// No script names the Rock Borer, and the staged rows stay local, so it was read by hand (2026-12-24) in the staged
// spell_dbc.sql: Submerge 81629 triggers 82190, 82190 forces 82188, and 82188's Effect_1 is 28 (summon) with
// EffectMiscValue_1 = 43917. The same rows give 43159 for the stalactite triggers, by 81028 and by 80656's 80650.
inline constexpr uint32_t RockBorer = 43917, ChargeStalker = 43743, LavaFissure = 43242, StalactiteTrigger = 43159;
inline constexpr uint32_t DevoutFollower = 42428, SeismicShard = 42355, GravityWell = 42499;
inline constexpr uint32_t GroundSlam = 78903, WellDamage = 79249;
// A Seismic Shard's launch, which does no damage, and the damage where it lands (the gate audit's stonecore-1).
inline constexpr uint32_t ShardMissile = 79014, ShardDamage = 79021;
inline constexpr uint32_t CorborusIntroTrigger = 6076, SlabhideIntroTrigger = 6070;

// C1's 14 (PM, #733): Millhouse's spawn and every member of formations 5403002 and 5403075, each a creature row's guid
// (its spawn id) with its entry, from the staged creature and creature_formations rows; stonecore.GONE_EXPECTED.
struct Member
{
    uint32_t guid;
    uint32_t entry;
};
inline constexpr std::array<Member, 14> GoneMembers = { {
    { 5403001, 43391 }, { 5403002, 43537 }, { 5403003, 42696 }, { 5403005, 42696 }, { 5403006, 43430 },
    { 5403075, 43430 }, { 5403076, 43430 }, { 5403077, 42696 }, { 5403078, 42696 }, { 5403079, 43537 },
    { 5403080, 43537 }, { 5403081, 42696 }, { 5403082, 43537 }, { 5403083, 42696 } } };
// Millhouse's last group, formation 5403075's nine of the 14, by guid. The route has to kill the entrance's others.
inline constexpr uint32_t LastGroupFirst = 5403075, LastGroupLast = 5403083;
inline constexpr uint64_t GoneSampleMs = 10000;  // millhouse_gone_10s: the first sample this long after the moved
// C3's two rock walls (PM, #733): gameobject 204381's rows, by guid; stonecore.WALLS_EXPECTED.
inline constexpr uint32_t WallEntry = 204381;
inline constexpr std::array<uint32_t, 2> WallGuids = { 5403003, 5403004 };
// C4's follower pack: the 60 Devout Followers (42428) of formation 5403426, which assist one another (dc 0017). The
// runtime tells a member by its formation's leader; the 40 lone followers are not the pack.
inline constexpr uint32_t FollowerFormation = 5403426;
inline constexpr uint32_t PartySize = 5;
// M4's re-entry: back inside the hazard it left within this.
inline constexpr uint64_t ReentryMs = 2000;
// R6: hits within this of the one before keep a Gravity Well streak going (ToT's Dark Fissure rule).
inline constexpr uint64_t WellGapMs = 1500;
// Gravity Well's 79249 ticks this often (79244's aura period), and each tick stands for that long.
inline constexpr uint64_t WellTickMs = 500;
// C5: summons_alive_5s is read at the first sample this long after its boss's done, or at the close if none came.
inline constexpr uint64_t SummonsSampleMs = 5000;
// N3: the dead band is read this long after each Ground Slam's end, a sample counting for each member in it the real
// time since the sample before (from the slam's end at the earliest; r1 M-3). The observer samples
// on average every SampleMs, each on a whole world pass; after a stall, on consecutive passes until caught up (its
// excess carried, r2 N-5).
inline constexpr uint64_t DeadbandWindowMs = 5000;
inline constexpr uint64_t SampleMs = 200;

// The two intros' lines (C1, C2, R10). Sent: each sight of its trigger. Moved: each rise of DATA_EVENT_PROGRESS, to 1
// for Corborus's intro and 2 for Slabhide's (from 0 when Corborus died without his), timed at the sample before the
// one that saw it (R4, r1 I-3: what it starts errs long); the first reading is the run's baseline, not a move.
// Attackable: an intro's boss first without its flags, once.
class IntroWatch
{
public:
    std::string Sent(Intro which, uint32_t progress, uint64_t ms);
    std::optional<std::string> Progress(uint32_t value, uint64_t ms);
    std::optional<std::string> Attackable(Intro which, uint32_t progress, uint64_t ms);
    std::optional<uint64_t> Moved(Intro which) const;
    // intro_order_ok: unset until Slabhide's intro moved, then whether Corborus's moved before it.
    std::optional<bool> OrderOk() const;

private:
    bool baseline = false;
    uint32_t last = 0;
    std::optional<uint64_t> previous;  // the last sample's time, whatever its value
    std::array<std::optional<uint64_t>, 2> moved{};
    std::array<bool, 2> attackable{};
};

// C1's gone lines (PM, #733): each of the 14's first remove from the world, ms from Corborus's intro moved. One before
// the moved waits for it and is written then, its ms below 0; none is written if it never comes. And the cross-check,
// millhouse_gone_10s: at the first sample GoneSampleMs or more after the moved, or the run's close if sooner, whether
// none of the 14 is in the world.
class GoneWatch
{
public:
    std::vector<std::string> Moved(uint64_t ms);  // Corborus's intro moved, once: the lines that waited for it
    std::optional<std::string> Removed(uint32_t entry, uint32_t guid, uint64_t ms);
    void Sample(std::set<uint32_t> const& present, uint64_t ms, bool closing = false);  // the 14's guids in the world
    std::optional<bool> Gone10s() const;

private:
    std::optional<uint64_t> moved;
    std::set<uint32_t> seen;
    std::vector<std::tuple<uint32_t, uint32_t, uint64_t>> waiting;  // entry, guid, ms
    std::optional<bool> gone10s;
};

// C3's door lines (PM, #733): each change of a wall, with Slabhide's pull as the boss-state hook sees it (0 before her
// first engage) and the ms since that pull's engage. And the kill pull's two cross-check fields: from her engage until
// both walls closed, from her done until both open, each from the walls' first such change and to the run's close while
// it never came (R4); unset without a kill.
class WallWatch
{
public:
    void Engage(uint64_t ms);
    void Ended(bool kill, uint64_t ms);
    std::optional<std::string> Changed(uint32_t entry, uint32_t guid, bool closed, uint64_t ms);
    std::optional<uint64_t> ClosedMs(uint64_t closeMs) const;     // walls_closed_ms
    std::optional<uint64_t> OpenAfterMs(uint64_t closeMs) const;  // walls_open_after_ms

private:
    struct Change
    {
        uint32_t pull = 0;
        bool closed = false;
        uint64_t ms = 0;
    };
    // The wall's first change in the kill pull of that state, at or after the given time.
    std::optional<uint64_t> First(uint32_t guid, bool closed, uint64_t from) const;

    uint32_t pull = 0;
    uint64_t engaged = 0;
    std::optional<uint32_t> killPull;
    uint64_t killEngaged = 0;
    uint64_t done = 0;
    std::map<uint32_t, std::vector<Change>> changes;
};

// R6's longest Gravity Well streak on one player in a pull, in whole seconds: a run of the player's 79249 hits, from
// any well, broken by a gap over WellGapMs. Its length is time, never a count of hits: the last less the first, to the
// nearest tick (a hit is stamped with the world update that saw it), plus the last tick's own WellTickMs.
class WellStreak
{
public:
    void Hit(uint64_t player, uint64_t well, uint64_t ms);
    uint32_t Max() const;

private:
    std::map<uint64_t, std::pair<uint64_t, uint64_t>> chains;  // each player's run under way: first, last
    uint32_t max = 0;
};

// C4's pack pull (P3): from the first pack member engaged to the last one dead, or the run's close while any engaged
// member still lives (R4). fol_engaged counts the members engaged (a member that dies unseen counts too); fol_deaths
// the party's deaths in the window; fol_wipe whether all five were down at once in it. Both na with none engaged.
class FollowerPack
{
public:
    void Engaged(uint64_t guid, uint64_t ms);
    void Died(uint64_t guid, uint64_t ms);
    void Down(uint64_t player, uint64_t ms);
    void Up(uint64_t player);
    uint32_t EngagedCount() const;
    std::optional<std::pair<uint32_t, bool>> DeathsAndWipe(uint64_t closeMs) const;  // fol_deaths, fol_wipe

private:
    std::set<uint64_t> engaged;
    std::set<uint64_t> dead;
    std::optional<uint64_t> first;
    uint64_t lastDeath = 0;
    std::set<uint64_t> down;
    std::vector<uint64_t> deaths;  // each party death's time
    std::vector<uint64_t> wipes;   // each time the fifth went down
};

// M4's re-entry watch (P2): from 200 ms samples, a member back inside a hazard (the observer's own, from the world)
// within ReentryMs of the last sample that saw it inside, out_ms that time: it errs long, so it under-reports.
struct InHazard
{
    Hazard kind = Hazard::Charge;
    uint64_t id = 0;  // the hazard's own: the well's or fissure's guid, the cast's
};
struct MemberSample
{
    uint32_t number = 0;  // 1 to 5, the victim field
    Role role = Role::Dps;
    std::vector<InHazard> inside;
    std::string move;  // its last movement's playerbots action, empty when none is recorded
    // N3: a living melee member outside every hazard, beyond Ozruk's melee reach and inside 30 degrees of his facing.
    bool deadband = false;
};
Boss HazardBoss(Hazard kind);  // the boss whose pull a hazard is fought in
// A playerbots action's name as the reentry line's move, the word the judge reads ([a-z][a-z0-9_]*): lowercased, each
// other character an underscore, cut to its first letter; "unknown" when nothing is left.
std::string MoveWord(std::string_view action);
// The action a playerbots engine last executed, from its action trail (Engine::GetLastAction: "|--- AI Tick ---|A:follow
// - OK|..."): the name in its last "A:<name> - OK" entry, empty when it has none.
std::string LastExecuted(std::string_view trail);
class ReentryWatch
{
public:
    std::vector<Reentry> Sample(std::vector<MemberSample> const& members, uint64_t ms);

private:
    struct State
    {
        bool in = false;
        uint64_t lastIn = 0;
    };
    std::map<std::tuple<uint32_t, Hazard, uint64_t>, State> states;  // member, hazard kind, hazard id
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
    bool summon = false;          // a TempSummon (IsSummon): out of C8's gold population (r1 I-6)
};

// The run: one map 725 instance from its first player in to its last player out. Times are the runtime's clock, and
// its lines count from the run's open. The boss-state hook (GlobalScript::OnBeforeSetBossState) gives the instance's
// states with the new one put in, the first call the run's baseline (Dungeon::BossWatch): each pull's fight line at
// its end, Slabhide's pulls timing the walls. A pull's kill fields start afresh at its engage (R3); each boss the run
// saw killed has every one of them written at the close and any other boss none (R9). The close reads the states
// once more, loses each open pull, takes the gone sample if it is still owed (R4) and a kill's summons if they are due,
// and writes the mech line.
class Run
{
public:
    Run(uint32_t instance, uint64_t openMs);
    uint32_t Instance() const;
    std::string Opened() const;
    std::vector<std::string> BossStates(std::array<uint8_t, BossCount> const& states, uint64_t nowMs);
    void TankLoss(uint32_t damage, uint32_t maxHealth);  // in every open pull
    std::string IntroSent(Intro which, uint32_t progress, uint64_t nowMs);
    // A moved line, then the gone lines that waited for Corborus's.
    std::vector<std::string> Progress(uint32_t value, uint64_t nowMs);
    std::optional<std::string> Attackable(Intro which, uint32_t progress, uint64_t nowMs);
    std::optional<std::string> Removed(uint32_t entry, uint32_t guid, uint64_t nowMs);
    std::optional<std::string> WallChanged(uint32_t entry, uint32_t guid, bool closed, uint64_t nowMs);
    void FollowerEngaged(uint64_t guid, uint64_t nowMs);
    void FollowerDied(uint64_t guid, uint64_t nowMs);
    void MemberDown(uint64_t player, uint64_t nowMs);
    void MemberUp(uint64_t player);
    // A cast begun, gone off or interrupted (the core's spell hooks), by its caster's entry, each counted in its boss's
    // open pull: Submerge, Thrashing Charge by its stalker, Lava Fissure's eruption by its fissure, Sand Blast,
    // Stalactite Summon (Slabhide at her air spot), Shatter and Ground Slam gone off; Force Grip begun and interrupted;
    // Seismic Shard's launch by its shard; Gravity Well's summon. Anything else: nothing.
    void CastStarted(uint32_t casterEntry, uint32_t spell, uint64_t nowMs);
    void CastDone(uint32_t casterEntry, uint32_t spell, uint64_t nowMs);
    void CastInterrupted(uint32_t casterEntry, uint32_t spell, uint64_t nowMs);
    // A HIT_SPELLS hit that landed on a member, its damage with what was absorbed: counted in its boss's open pull
    // (non-tanks only for Sand Blast and Ground Slam; a Gravity Well tick in R6's streak instead). Its line with the
    // ms from that pull's engage and the damage as a percent of the member's maximum health, none without a maximum.
    // Another spell, or its boss with no open pull: nothing.
    std::optional<std::string> MemberHit(Hit hit, uint64_t wellGuid, uint32_t damage, uint32_t maxHealth,
                                         uint64_t nowMs);
    // azil_evades: her evade while a member who has not died since her engage is still alive in the instance, living
    // being the players alive there. Counted for the run: the core ends her pull before the evade's hook. A full
    // party death is no evade, and a member who died and came back is not one of the living.
    void AzilEvaded(std::vector<uint64_t> const& living, uint64_t nowMs);
    uint32_t AzilEvades() const;  // so far, for the stimuli S8 and S9
    void AzilLanded(uint64_t nowMs);   // her Earth Fury landing's end: azil_land_ms from her pull's engage, the first
    void MeleeOnAzil(uint64_t nowMs);  // a melee hit on her after that landing: azil_p3_melee_hits
    // Party damage to a creature: M1's line for the first on each of C1's 14 within 10 s after Corborus's intro was
    // first sent (ms since then); and azil_pre_engage_hits, on Azil after a pack member engaged and before her first
    // engage.
    std::optional<std::string> PartyDamage(uint32_t victimEntry, uint64_t victimGuid, uint64_t nowMs);
    // last_group_party_kills: one of Millhouse's last group (LastGroupFirst to LastGroupLast), by its guid (spawn id)
    // and entry.
    void PartyKill(uint32_t entry, uint64_t guid);
    // G10's members, numbered from 1 in the order they first entered, at their first entry's level; each entry also
    // says whether the member is alive (a ghost's return is not).
    void Entered(uint64_t player, uint32_t level, bool alive = true);
    std::optional<uint32_t> Number(uint64_t player) const;
    void KillRate(uint64_t player, double xpRate);  // the core's rate for the kill whose XP comes next
    void XpGained(uint64_t player, uint32_t amount);
    // C8: a boss's new encounter credit, with the members in the instance it reached; another entry's, nothing.
    void Credited(uint32_t creditEntry, uint32_t members);
    // A paying kill (a loot recipient, XP allowed) counts in paying_kills and in dead_kills of each member down at it
    // (MemberDown to MemberUp). A boss's first death keeps its loot for its loot line, written at the close with its
    // credit (0 without one), so the two hooks may come in either order; an elite trash kill the party made writes its
    // gold line now.
    std::optional<std::string> Died(CreatureDeath const& death);
    // Each 200 ms sample: the 14's guids in the world, and each member's hazards. A re-entry is written and counted
    // only in its hazard's boss's open pull.
    std::vector<std::string> Sample(std::set<uint32_t> const& present, std::vector<MemberSample> const& members,
                                    uint64_t nowMs);
    // C5, each 200 ms sample: the entries of the summoned creatures alive in the map (its TempSummons, so Azil's
    // followers and never the pack's). A killed boss's first sample SummonsSampleMs after its done counts its own
    // (Corborus: Rock Borers 43917 and charge stalkers 43743; Slabhide: Lava Fissures 43242 and stalactite triggers
    // 43159 and 43357; Azil: followers 42428, wells 42499 and shards 42355). The close counts them too when no sample
    // has; a kill the run closes sooner than that leaves summons_alive_5s na. In Azil's pull each sample also keeps
    // the most followers and wells alive at once: azil_followers_max and azil_wells_max, lower bounds, since one that
    // came and went between two samples is in none. A kill pull without a sample leaves both na.
    void Summons(std::vector<uint32_t> const& aliveEntries, uint64_t nowMs);
    // C5's floors: a summon entering the world. corb_borers counts the Rock Borers 43917 of Corborus's kill pull,
    // slab_stalactites the stalactite triggers 43159 of Slabhide's.
    void SummonSeen(uint32_t entry, uint64_t nowMs);
    // aliveEntries as in Summons, none for a map that unloads.
    std::vector<std::string> Close(std::array<uint8_t, BossCount> const& states, std::set<uint32_t> const& present,
                                   std::optional<std::vector<uint32_t>> const& aliveEntries, uint64_t nowMs);
    bool Closed() const;

private:
    // A pull's kill-field counts, by MechId, afresh at each engage.
    struct PullCounts
    {
        std::array<uint32_t, std::size_t(MechId::Count)> n{};
        uint64_t engaged = 0;  // since the open
        uint64_t deadbandMs = 0;
        std::optional<uint64_t> slamEnd;
        WellStreak wells;
        std::optional<uint32_t> landMs;
        std::optional<uint32_t> summonsAlive;
        bool summonsRead = false;  // Azil's: a sample of the summons in the pull
    };
    void Count(MechId field);
    uint64_t Since(uint64_t nowMs) const;
    std::vector<std::string> Apply(std::array<uint8_t, BossCount> const& states, uint64_t ms);
    std::optional<std::string> End(Boss boss, bool kill, uint64_t ms);

    uint32_t instance;
    uint64_t openMs;
    bool closed = false;
    Dungeon::BossWatch<Boss, BossCount> watch;
    Dungeon::Pulls<Boss, BossCount> pulls;
    std::array<bool, BossCount> open{};
    std::array<PullCounts, BossCount> counts{};
    std::array<std::optional<PullCounts>, BossCount> kills{};  // each kill pull's, as it ended
    std::array<uint64_t, BossCount> doneMs{};
    IntroWatch intro;
    GoneWatch gone;
    WallWatch walls;
    FollowerPack pack;
    ReentryWatch reentry;
    std::optional<uint64_t> firstSent;  // Corborus's intro, for M1
    std::set<uint64_t> m1Seen;
    bool packEngaged = false;
    bool azilEngaged = false;
    uint32_t preEngageHits = 0;
    uint32_t lastGroupKills = 0;
    uint32_t azilEvades = 0;
    std::optional<uint64_t> lastSample;  // the last Sample's time, for the dead band's intervals (r1 M-3)
    struct Entrant
    {
        uint32_t number = 0;
        uint32_t level = 0;
        uint64_t gained = 0;
        double gained5 = 0.0;
        uint32_t deadKills = 0;
        bool down = false;
        bool diedSinceAzil = false;  // since Azil's last engage, or down at it: not one of the living at her evade
        std::optional<double> rate;
    };
    std::map<uint64_t, Entrant> entrants;
    uint32_t payingKills = 0;
    std::array<std::optional<std::vector<uint32_t>>, BossCount> bossLoot{};
    std::array<uint32_t, BossCount> credit{};
};
}  // namespace Dojo::Stonecore

#endif
