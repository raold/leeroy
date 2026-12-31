// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Stonecore's dojo lines: the observer's run lines and the stimuli's (task9-prereg.md's line contract, as the PM
// ruled it on 2026-12-23, and his #733 rulings). What the gate's judge (dojo/leeroy_dojo/realm/stonecore.py) reads,
// each line with stonecore.py's fields in order; tests/fixtures/sc_lines.jsonl pins them byte for byte on both sides.

#ifndef MOD_DOJO_STONECORE_H
#define MOD_DOJO_STONECORE_H

#include "DojoDungeon.h"

#include <array>
#include <bitset>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

namespace Dojo::Stonecore
{
// The bosses, in the instance's encounter order (mod-leeroy's Stonecore.h: DATA_CORBORUS 0 to
// DATA_HIGH_PRIESTESS_AZIL 3).
enum class Boss : uint8_t
{
    Corborus,
    Slabhide,
    Ozruk,
    Azil
};
inline constexpr std::size_t BossCount = 4;
char const* BossName(Boss boss);  // corborus, slabhide, ozruk, azil
std::optional<Boss> BossFromName(std::string_view name);

enum class Role : uint8_t
{
    Tank,
    Healer,
    Dps
};
char const* RoleName(Role role);  // tank, healer, dps

// The keep-outs M4 watches (task9-prereg.md section 4): Thrashing Charge's lane, Lava Fissure, Slabhide's shade,
// Gravity Well, a Seismic Shard's impact, Ground Slam's cone.
enum class Hazard : uint8_t
{
    Charge,
    Fissure,
    Shade,
    Well,
    Shard,
    Slam
};
char const* HazardName(Hazard hazard);  // charge, fissure, shade, well, shard, slam

// The two intros (areatriggers 6076 and 6070) and their steps: sent when the instance sees the trigger (it may
// repeat while dungeon-clear re-sends it), moved when DATA_EVENT_PROGRESS changes, attackable when the boss first
// loses its flags (R10).
enum class Intro : uint8_t
{
    Corborus,
    Slabhide
};
char const* IntroName(Intro intro);  // corborus, slabhide

enum class IntroStep : uint8_t
{
    Sent,
    Moved,
    Attackable
};
char const* IntroStepName(IntroStep step);  // sent, moved, attackable

using FightLine = Dungeon::FightLine<Boss>;
std::string FormatFight(FightLine const& line);
std::string FormatIntro(Intro intro, IntroStep step, uint32_t ms, uint32_t progress);
// A member of C1's 14 (Millhouse and formations 5403002 and 5403075) removed from the world: its entry, its creature
// row's guid (the spawn id) and the ms from Corborus's intro moved, below 0 when it went before (PM, #733).
std::string FormatGone(uint32_t entry, uint32_t guid, int64_t ms);
// A state change of one of Slabhide's two rock walls (C3, PM #733): its entry and gameobject row's guid, her pull it
// came in (0 before her first engage) and the ms since that pull's engage, both from the boss-state hook. At pull 0 the
// ms is written na, whatever is passed.
std::string FormatDoor(uint32_t entry, uint32_t guid, uint32_t pull, bool closed, uint64_t ms);

// One hit of a spell the judge names (HIT_SPELLS), as a share of the victim's maximum health in percent, and the
// victim's distance from the Gravity Well that hit it (C6's report; 0 for the other spells).
struct Hit
{
    uint32_t spell = 0;
    uint32_t victim = 0;  // the member's number, from 1
    Role role = Role::Dps;
    uint32_t src = 0;  // the caster's entry
    uint32_t ms = 0;   // from the pull
    double pct = 0.0;
    double dist = 0.0;
};
std::string FormatHit(Hit const& hit);

// One boss kill's corpse loot, with the members its kill credited (C8).
std::string FormatLoot(Boss boss, std::vector<uint32_t> const& items, uint32_t credit);
// One elite trash kill's gold and corpse loot (C8; the PM's #733 ruling 3), a summon's marked: C8's gold population
// is elites placed in creature rows (the PM's ruling of 2026-12-23, r1 I-6).
std::string FormatGold(uint32_t entry, bool summon, uint32_t copper, std::vector<uint32_t> const& items);

// One member at S5's close (G10).
struct XpLine
{
    uint32_t member = 0;  // the member's number, from 1
    uint32_t level = 0;
    uint32_t gained = 0;   // OnPlayerGiveXP's kill amounts, before rest
    uint32_t gained5 = 0;  // each kill's Tjs::Gained5, summed, then rounded
    uint32_t deadKills = 0;
    uint32_t payingKills = 0;
};
std::string FormatXp(XpLine const& line);

// M4: a member back inside a keep-out within 2 s of leaving it, read from 200 ms samples (P2). move is the playerbots
// action that last moved the member, or "unknown"; a word of lowercase letters, digits and underscores.
struct Reentry
{
    Boss boss = Boss::Corborus;
    uint32_t victim = 0;
    Role role = Role::Dps;
    Hazard hazard = Hazard::Charge;
    uint32_t outMs = 0;
    std::string move = "unknown";
};
std::string FormatReentry(Reentry const& reentry);
// M1: party damage to the knocked-back last group (43430, 42696, 43537 or 43391) within 10 s of Corborus's intro sent.
std::string FormatM1(uint32_t entry, uint32_t ms);

// The judge's MECH fields, in its order: the run fields, then each boss's kill fields (stonecore.KILL_FIELDS).
enum class MechId : std::size_t
{
    DoneMask,
    IntroOrderOk,
    MillhouseGone10s,
    LastGroupPartyKills,
    FolEngaged,
    FolDeaths,
    FolWipe,
    AzilPreEngageHits,
    AzilEvades,  // the run's: the core ends her pull before the evade's hook
    CorbSubmerges,
    CorbCharges,
    CorbChargeHits,
    CorbBorers,
    SummonsAlive5sCorborus,
    ReentriesCorborus,
    SlabAir,
    SlabFissures,
    SlabFissureHits,
    SlabSandblasts,
    SlabSandblastNontankHits,
    SlabStalactites,
    WallsClosedMs,
    WallsOpenAfterMs,
    SummonsAlive5sSlabhide,
    ReentriesSlabhide,
    OzrShatters,
    OzrShatterHits,
    OzrSlams,
    OzrSlamNontankHits,
    ReentriesOzruk,
    DeadbandS,
    AzilGrips,
    AzilGripInterrupts,
    AzilShards,
    AzilShardHits,
    AzilWells,
    AzilWellStreakSMax,
    AzilLandMs,
    AzilP3MeleeHits,
    SummonsAlive5sAzil,
    ReentriesAzil,
    AzilFollowersMax,  // these two: the most alive at one sample of her pull, so C5's count of them can count (rule H)
    AzilWellsMax,
    Count
};

inline constexpr std::array<char const*, std::size_t(MechId::Count)> MechNames = {
    "done_mask", "intro_order_ok", "millhouse_gone_10s", "last_group_party_kills", "fol_engaged", "fol_deaths",
    "fol_wipe", "azil_pre_engage_hits", "azil_evades",
    "corb_submerges", "corb_charges", "corb_charge_hits", "corb_borers", "summons_alive_5s_corborus",
    "reentries_corborus",
    "slab_air", "slab_fissures", "slab_fissure_hits", "slab_sandblasts", "slab_sandblast_nontank_hits",
    "slab_stalactites", "walls_closed_ms", "walls_open_after_ms", "summons_alive_5s_slabhide", "reentries_slabhide",
    "ozr_shatters", "ozr_shatter_hits", "ozr_slams", "ozr_slam_nontank_hits", "reentries_ozruk", "deadband_s",
    "azil_grips", "azil_grip_interrupts", "azil_shards", "azil_shard_hits", "azil_wells", "azil_well_streak_s_max",
    "azil_land_ms", "azil_p3_melee_hits", "summons_alive_5s_azil", "reentries_azil", "azil_followers_max",
    "azil_wells_max"
};
static_assert(
    [] {
        for (char const* name : MechNames)
            if (!name)
                return false;
        return true;
    }(),
    "every mech field has a name");

constexpr bool IsRate(MechId id) { return id == MechId::DeadbandS; }

// The boss whose kill pull writes a field (R9: na in a run without that kill), or none for a run field.
std::optional<Boss> KillOf(MechId id);

// A field FormatMech prints as na until something writes it: every kill field (R9), and four run fields with a reason
// to have no value: intro_order_ok without Slabhide's intro moved, millhouse_gone_10s without Corborus's, and the
// pack's deaths and wipe with no follower engaged (P3).
constexpr bool NaUntilWritten(MechId id)
{
    return id >= MechId::CorbSubmerges || id == MechId::IntroOrderOk || id == MechId::MillhouseGone10s ||
           id == MechId::FolDeaths || id == MechId::FolWipe;
}

struct Mech
{
    std::array<uint32_t, std::size_t(MechId::Count)> values{};  // a rate's slot stays 0
    std::array<double, std::size_t(MechId::Count)> rates{};
    std::bitset<std::size_t(MechId::Count)> written;  // every accepted write marks its field (NaUntilWritten's na)

    // FormatMech reads a rate field's rate slot and every other field's count slot: a write to the wrong slot is
    // refused and marks nothing. A Raise below the slot's value is accepted and keeps the higher one.
    bool Add(MechId id, uint32_t n = 1)
    {
        if (IsRate(id))
            return false;
        values[std::size_t(id)] += n;
        written.set(std::size_t(id));
        return true;
    }
    bool Raise(MechId id, uint32_t value)
    {
        if (IsRate(id))
            return false;
        if (value > values[std::size_t(id)])
            values[std::size_t(id)] = value;
        written.set(std::size_t(id));
        return true;
    }
    bool Set(MechId id, uint32_t value)
    {
        if (IsRate(id))
            return false;
        values[std::size_t(id)] = value;
        written.set(std::size_t(id));
        return true;
    }
    bool Flag(MechId id, bool on) { return Set(id, on ? 1 : 0); }
    bool SetRate(MechId id, double value)
    {
        if (!IsRate(id))
            return false;
        rates[std::size_t(id)] = value;
        written.set(std::size_t(id));
        return true;
    }
};

// The open line starts a run's span, at its first player in, and the mech line closes it; both name the instance,
// which the sets runner pairs with the dc record (the judge reads neither instance). A rate below zero, not finite or
// too large is written "invalid", which the judge reads as malformed.
std::string FormatOpen(uint32_t instance);
std::string FormatMech(uint32_t instance, Mech const& mech);

// S1 (Corborus) and S2 (Slabhide): the forced wipe, then the boss summoned again and killed. wallsOpenMs is read at
// Slabhide's wipe only and printed na at Corborus's.
struct WipeStim
{
    Boss boss = Boss::Corborus;
    uint32_t backMs = 0;
    float backDist = 0.0f;
    bool killed = false;
    uint32_t summonAliveBeforeMax = 0;  // the most copies alive at any summon's add-to-world hook (R10)
    uint32_t aliveMax = 0;              // the most copies alive at any 1 s sample
    uint32_t wallsOpenMs = 0;
    bool wallsClosedAtWipe = false;  // S2: both walls closed on the wipe's tick (R7's floor for walls_open_ms)
};
std::string FormatWipeStim(WipeStim const& wipe);
// S3: the auras the fixture still holds one second after the quick kill, each with its caster's entry (0 for a player).
std::string FormatQuickKillStim(Boss boss, uint32_t killMs, std::vector<uint32_t> const& aurasLeft,
                                std::vector<uint32_t> const& casters);
// S4: the first restart (point Corborus, between his intro and his death) and the second (Slabhide). The path to the
// boss and whether it passes near Millhouse's first spot are M5's watch, read at the first restart only and printed
// na at the second, and at the first when no path was found.
struct RestartStim
{
    Intro point = Intro::Corborus;
    float bossDist = 0.0f;
    bool attackable = false;
    bool doorOpen = false;
    std::optional<float> plannedPathYd;  // M5: PathGenerator's path to Corborus, not a walked one (report-only)
    bool nearMillhouse = false;
};
std::string FormatRestartStim(RestartStim const& restart);
// S7: the teleport into trigger 6070's box before Corborus's intro, in_box proving it on the replay's tick (r1 C-1).
std::string FormatSoftlockStim(bool inBox, bool slabMovedBefore, uint32_t progressMax, bool cleared, bool orderOk);
// S8: the forced wipe at Azil, at least 20 s into her phase 2 (P9).
struct AzilWipeStim
{
    uint32_t intoP2Ms = 0;
    uint32_t followersAtWipe = 0;  // her summoned followers alive on the wipe's tick
    uint32_t followersGoneMs = 0;
    uint32_t backMs = 0;
    float backDist = 0.0f;
    bool attackable = false;
    bool killed = false;
    uint32_t fixtureMaxHp = 0;  // the fixture's maximum health at the start, his lowest up to the stimulus's wipe
    uint32_t fixtureMinHp = 0;
    bool fixtureDied = false;  // before that wipe: the stimulus's own fault, so nothing else on the line is read
    // azil_evades at the end of the watch after the wipe: 0 expected, a full party death is no evade; na before that
    // watch ended, or with no open run.
    std::optional<uint32_t> evades;
};
std::string FormatAzilWipeStim(AzilWipeStim const& wipe);
// S9: Azil's evade from a fixture who left her fight alive, the one case azil_evades (C9) counts, so a 0 there can be
// told from a count that never rises (gate rule H).
struct AzilEvadeStim
{
    std::optional<uint32_t> evades;  // azil_evades so far: 1 expected; na with no open run
    bool fixtureAlive = false;       // on every tick; if not, that is the stimulus's own fault and nothing else is read
    uint32_t backMs = 0;             // since he left her fight
    float backDist = 0.0f;
    bool attackable = false;
    bool backFull = false;           // back with full health
};
std::string FormatAzilEvadeStim(AzilEvadeStim const& evade);
// S6: the party in Slabhide's room after the teleporter (Q5's pair), and the three's start: its navmesh path length
// and straight distance from the fixture (r2 N-1, report-only).
std::string FormatTeleportStim(uint32_t members, uint32_t inRoom, uint32_t lastMs, float pathYd, float straightYd);
// R11: one stimulus step, done or timed out, with whether any pull of it was forced (the audit's rule G: printed in
// its gate's detail, never a bar).
std::string FormatStep(std::string_view stimulus, std::string_view step, bool ok, bool forced);
}  // namespace Dojo::Stonecore

#endif
