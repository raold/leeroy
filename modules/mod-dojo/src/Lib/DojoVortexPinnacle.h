// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Vortex Pinnacle's dojo lines: the observer's run lines and the stimuli's (task9-prereg.md's line contract with
// its sections 8 and 9). What the gate's judge (dojo/leeroy_dojo/realm/vortex_pinnacle.py) reads, each line with its
// fields in order; tests/fixtures/vp_lines.jsonl pins them byte for byte on both sides. A reading that never came is
// written na, which the judge counts against its bar.

#ifndef MOD_DOJO_VORTEX_PINNACLE_H
#define MOD_DOJO_VORTEX_PINNACLE_H

#include "DojoDungeon.h"

#include <array>
#include <bitset>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

namespace Dojo::VortexPinnacle
{
// The bosses, in the instance's encounter order (mod-leeroy's VortexPinnacle.h, DATA_*).
enum class Boss : uint8_t
{
    Ertan,
    Altairus,
    Asaad
};
inline constexpr std::size_t BossCount = 3;
char const* BossName(Boss boss);  // ertan, altairus, asaad
std::optional<Boss> BossFromName(std::string_view name);

enum class Role : uint8_t
{
    Tank,
    Healer,
    Dps
};
char const* RoleName(Role role);  // tank, healer, dps

// The three islands in order: A with the entrance and Ertan, B with Altairus's platform, C with Asaad's. mod-leeroy's
// own lines number them 0 to 2.
enum class Island : uint8_t
{
    A,
    B,
    C
};
inline constexpr std::size_t IslandCount = 3;
char const* IslandName(Island island);  // a, b, c

// Where a teleport inside the instance goes: the entrance's arrival, A's catch spot, the landing of the leg to B or to
// C (each its island's catch spot too), or somewhere else.
enum class Place : uint8_t
{
    Arrival,
    CatchA,
    LandingB,
    LandingC,
    Other
};
char const* PlaceName(Place place);  // arrival, a, l1, l2, other

// A Howling Gale's phases, as S8 finds it.
enum class Phase : uint8_t
{
    Quiet,
    Weak,
    Strong
};
char const* PhaseName(Phase phase);  // quiet, weak, strong

using FightLine = Dungeon::FightLine<Boss>;
std::string FormatFight(FightLine const& line);

// A member's grounded island at its first sample and at each change. Members are named by their low GUID in every
// position line, as mod-leeroy's lines name them. live is the leg's state then, and always 1 on A, which has no leg.
std::string FormatIsland(uint32_t guid, Island island, bool live, uint64_t ms);
// A teleport inside the map: the member's last grounded island and the catch box holding it at that instant.
struct PortLine
{
    uint32_t guid = 0;
    std::optional<Island> from;
    std::optional<Island> box;
    Place spot = Place::Other;
    uint64_t ms = 0;
};
std::string FormatPort(PortLine const& port);
// Its landing, dist yards from the spot; na when none came within 5 s.
std::string FormatLand(uint32_t guid, Place spot, std::optional<float> dist, uint64_t ms);
// A creature of a dead boss's group, by its spawn id, added to the world after that boss's done.
std::string FormatBack(Boss boss, uint32_t guid, uint64_t ms);
// 10 s after an Altairus pull: how many of the four Air Currents hold 88244, and how many are not the engage's.
std::string FormatCurrents(uint32_t pull, bool kill, uint32_t carrying, uint32_t changed);

// How a pull ended (the PM's rule for every dungeon's first set, after BRC's): a reset is a wipe with a member still
// alive, a lost pull one the run closed on, an unknown one a wipe nobody sampled. In a set's run it is for a reader; in
// a stimulus the judge wants one for every pull, and an unknown one counts as none.
enum class Result : uint8_t
{
    Kill,
    Wipe,
    Reset,
    Lost,
    Unknown
};
struct EndLine
{
    Boss boss = Boss::Ertan;
    uint32_t pull = 0;
    Result result = Result::Unknown;
    uint64_t ms = 0;
    std::optional<double> hpPct;    // the boss's health at the pull's last sample
    std::optional<uint32_t> alive;  // the members alive then
};
std::string FormatEnd(EndLine const& end);

// One hit of a spell the judge names (HIT_SPELLS), as a share of the victim's maximum health in percent.
struct Hit
{
    uint32_t spell = 0;
    uint32_t victim = 0;  // the member's number, from 1
    Role role = Role::Dps;
    uint32_t src = 0;  // the caster's entry
    uint32_t ms = 0;   // from the pull
    double pct = 0.0;
};
std::string FormatHit(Hit const& hit);
// One boss kill's corpse loot, with the members its kill credited.
std::string FormatLoot(Boss boss, std::vector<uint32_t> const& items, uint32_t credit);
// One elite trash kill's gold and corpse loot, a summon's marked.
std::string FormatGold(uint32_t entry, bool summon, uint32_t copper, std::vector<uint32_t> const& items);
// One member at S6's close (G10), as Stonecore's.
struct XpLine
{
    uint32_t member = 0;
    uint32_t level = 0;
    uint32_t gained = 0;
    uint32_t gained5 = 0;
    uint32_t deadKills = 0;
    uint32_t payingKills = 0;
};
std::string FormatXp(XpLine const& line);

// The judge's MECH fields, in its order: the run fields, then each boss's kill fields (KILL_FIELDS).
enum class MechId : std::size_t
{
    DoneMask,
    GaleCasts,
    GaleHits,
    GaleQuiets,
    VoidMsMax,
    TrashDeadEnd,
    TrashDueEnd,
    ErtVisuals,
    ErtAuras,
    ErtChecks,
    ErtEdgeAvoidable,
    ErtEdgeHeld,
    ErtVortexHits,
    SummonedErtan,
    SummonsAlive5sErtan,
    TrashDeadErtan,
    TrashDueErtan,
    AltSafe10s,
    AltBreaths,
    AltBreathCasts,
    AltBreathDone,
    AltWinds,
    AltBlastHits,
    AltBreathOthers,
    SummonedAltairus,
    SummonsAlive5sAltairus,
    TrashDeadAltairus,
    TrashDueAltairus,
    AsaFields,
    AsaSupremacies,
    AsaSupremacyHits,
    AsaStars,
    SummonedAsaad,
    SummonsAlive5sAsaad,
    TrashDeadAsaad,
    TrashDueAsaad,
    Count
};

inline constexpr std::array<char const*, std::size_t(MechId::Count)> MechNames = {
    "done_mask", "gale_casts", "gale_hits", "gale_quiets", "void_ms_max", "trash_dead_end", "trash_due_end",
    "ert_visuals", "ert_auras", "ert_checks", "ert_edge_avoidable", "ert_edge_held", "ert_vortex_hits",
    "summoned_ertan", "summons_alive_5s_ertan", "trash_dead_ertan", "trash_due_ertan",
    "alt_safe_10s", "alt_breaths", "alt_breath_casts", "alt_breath_done", "alt_winds", "alt_blast_hits",
    "alt_breath_others", "summoned_altairus", "summons_alive_5s_altairus", "trash_dead_altairus",
    "trash_due_altairus",
    "asa_fields", "asa_supremacies", "asa_supremacy_hits", "asa_stars", "summoned_asaad", "summons_alive_5s_asaad",
    "trash_dead_asaad", "trash_due_asaad"
};
static_assert(
    [] {
        for (char const* name : MechNames)
            if (!name)
                return false;
        return true;
    }(),
    "every mech field has a name");

// The boss whose kill pull writes a field (R9: na exactly in a run without that kill), or none for a run field.
std::optional<Boss> KillOf(MechId id);

// The fields as they are written: a kill field stays na until something writes it, a run field starts at 0.
struct Mech
{
    std::array<uint32_t, std::size_t(MechId::Count)> values{};
    std::bitset<std::size_t(MechId::Count)> written;

    void Set(MechId id, uint32_t value)
    {
        values[std::size_t(id)] = value;
        written.set(std::size_t(id));
    }
};

// The open line starts a run's span, at its first player in, and the mech line closes it; both name the instance,
// which the sets runner pairs with the dc record.
std::string FormatOpen(uint32_t instance);
std::string FormatMech(uint32_t instance, Mech const& mech);

// S1-S3: the forced wipe, then the boss back at home and killed. The Supremacy is read at Asaad's wipe and printed na
// at the others'; forced says the fixture had to start the pull after the return itself.
enum class WipeBy : uint8_t
{
    Blow,  // the stimulus's own
    Boss   // he was quicker
};
struct WipeStim
{
    Boss boss = Boss::Ertan;
    std::optional<WipeBy> by;  // na: he left before anybody died
    uint32_t intoMs = 0;
    bool inSupremacy = false;
    uint32_t supremacyHits = 0;
    std::optional<uint32_t> backMs;  // na: never home
    std::optional<float> backDist;
    bool attackable = false;
    bool forced = false;
    bool killed = false;
    uint32_t summonAliveBeforeMax = 0;
    uint32_t aliveMax = 0;
    uint32_t summonsSeen = 0;  // the watched boss's copies that entered the world in the watch
};
std::string FormatWipeStim(WipeStim const& wipe);
// S4: which of the boss's list the fixture held at the kill, and which it still holds one second later.
struct QuickKillStim
{
    Boss boss = Boss::Ertan;
    uint32_t killMs = 0;
    bool forced = false;
    std::vector<uint32_t> held;
    std::vector<uint32_t> aurasLeft;
};
std::string FormatQuickKillStim(QuickKillStim const& kill);
// S5: a restart after Ertan's done (the leg to B) or Altairus's (to C), then the leg's trigger forged by the fixture.
struct RestartStim
{
    Boss point = Boss::Ertan;
    uint32_t trigger = 0;
    std::optional<Island> landed;
    std::optional<float> dist;
    uint32_t misplaced = 0;
    uint32_t relocated = 0;
    std::optional<float> relocatedDist;  // na when a misplaced member never came to the arrival, or none was misplaced
    uint32_t trashDead = 0;
    uint32_t trashAlive = 0;
    uint32_t trashUp = 0;
    uint32_t lateDead = 0;  // the group's creatures the stimulus killed after the done, before the restart
    uint32_t lateDue = 0;   // of those, due back 5 s after the death
};
std::string FormatRestartStim(RestartStim const& restart);
// S7: the first ports and moves count the fixture and the bots, members and onB the bots alone.
struct FollowersStim
{
    uint32_t members = 0;
    uint32_t boxBots = 0;
    uint32_t firstPorts = 0;
    uint32_t firstMoves = 0;
    uint32_t onB = 0;
    std::optional<uint32_t> lastMs;
};
std::string FormatFollowersStim(FollowersStim const& followers);
// S8: one spot by a gale.
struct GaleStim
{
    uint32_t spot = 0;
    Phase phase = Phase::Quiet;
    bool hit = false;
    bool overVoid = false;
    std::optional<uint32_t> caughtMs;
    std::optional<Island> island;
    std::optional<float> dist;
};
std::string FormatGaleStim(GaleStim const& gale);
// S9: the walk back after a wipe at Asaad.
std::string FormatReentryStim(uint32_t members, uint32_t onC, bool killed, bool manual);
// S10: a member placed in a catch box. The client path's trigger is forged, so it alone has a call that may have caught
// the member before it returned; the poll's is printed na.
struct BoxStim
{
    uint32_t trigger = 0;
    bool client = false;
    uint32_t guid = 0;
    bool inBox = false;
    bool handled = false;
    bool live = false;
    bool inCall = false;
    std::optional<uint32_t> caughtMs;
    uint32_t voidMs = 0;
    std::optional<Island> island;
    std::optional<float> dist;
};
std::string FormatBoxStim(BoxStim const& box);
// R11: one stimulus step, done or timed out.
std::string FormatStep(std::string_view stimulus, std::string_view step, bool ok);
}  // namespace Dojo::VortexPinnacle

#endif
