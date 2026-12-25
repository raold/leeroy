// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Vortex Pinnacle stimuli's pure parts (Task 9, task9-stim-design.md): the command, each stimulus's steps, and what
// they decide from what they read. Training builds drive them from the world; their lines are DojoVortexPinnacle.h's
// Format*Stim and FormatStep. S9 waits for the dungeon-clear route, and S6 is a clear in the sets.

#ifndef MOD_DOJO_VORTEX_PINNACLE_STIM_H
#define MOD_DOJO_VORTEX_PINNACLE_STIM_H

#include "DojoStonecoreStim.h"
#include "DojoVortexPinnacle.h"

#include <cstdint>
#include <map>
#include <optional>
#include <set>
#include <string>
#include <string_view>
#include <vector>

namespace Dojo::VortexPinnacleStim
{
using StonecoreStim::PhaseClock;  // each start's settle and each wait's end, on time and world ticks both
using VortexPinnacle::Boss;
using VortexPinnacle::Island;

enum class Kind : uint8_t
{
    QuickKill,    // S4: one boss killed on the first tick the fixture holds the boss's whole list
    Wipe,         // S1-S3: the forced wipe, the boss back, then a kill
    RestartPrep,  // S5's first half: a boss killed, some of its trash before and after it, the fixture logged out
    Restart,      // S5's second half, after the worldserver restarted: the trash read, then the leg's trigger
    Box,          // S10: a member in each island's catch box, by the client's path and by the poll's
    Gale,         // S8: a playerbot in a gale's reach
    Followers     // S7: the leg to Altairus with four playerbots behind, before Ertan's death and after it
};
char const* KindName(Kind kind);  // quickkill, wipe, restart-prep, restart, box, gale, followers

// What S5's second half has to know from before the restart, in one word: the point (0 Ertan, 1 Altairus), the group's
// living, its late dead, those of them due back, then every dead one's spawn id. 0,12,1,0,5404003,5404009
struct Carry
{
    Boss point = Boss::Ertan;
    uint32_t alive = 0;
    uint32_t lateDead = 0;
    uint32_t lateDue = 0;
    std::vector<uint32_t> dead;
};
std::string FormatCarry(Carry const& carry);
// None for anything but such a word: a number missing or malformed, another point, a spawn id twice, more late dead
// than dead or more due back than late dead.
std::optional<Carry> ParseCarry(std::string_view word);

struct Start
{
    Kind kind = Kind::QuickKill;
    std::string token;
    Boss boss = Boss::Ertan;  // quickkill's, wipe's and restart-prep's
    uint32_t instance = 0;    // restart's: the map 657 instance its prep left the fixture in
    Carry carry;              // restart's
};

// `dojo vp start <name> <token> [<boss>|<instance> <carry>]`. A refusal is one of unknown_stimulus, invalid_token,
// invalid_arguments, unknown_boss, unknown_point, invalid_instance, invalid_carry.
struct Parsed
{
    std::optional<Start> start;
    std::string refusal;
};
Parsed ParseStart(std::string_view args);

// The steps a stimulus walks, in order. A boss is fought only with every boss before it dead, so that whoever falls is
// caught on that boss's own island.
enum class Step : uint8_t
{
    Clear,      // the boss engaged and killed by the stimulus's blow, read nothing
    QuickKill,  // S4's reading
    Wipe,       // S1-S3's reading
    Trash,      // S5: one of the boss's group killed before him
    Late,       // S5: one killed after him, its respawn read 5 s later
    Logout,     // S5: the fixture logged out inside, after Ertan on C
    Read,       // S5: the trash and the relocation, 5 s after the login
    Leg,        // S5: the leg's trigger as a client sends it, then the landing
    Party,      // the playerbots grouped under the fixture
    Client,     // S10: the fixture in a box, the box's trigger sent
    Poll,       // S10: a playerbot in a box, nothing sent
    Spots,      // S8: a playerbot at each picked spot
    Blocked,    // S7: 30004 sent while Ertan lives, then the watch
    Follow      // S7: 30004 sent again
};
struct PlanStep
{
    Step step = Step::Clear;
    Boss boss = Boss::Ertan;  // Clear's, QuickKill's, Wipe's, Trash's and Late's
    uint32_t trigger = 0;     // Client's and Poll's catch box
};
std::vector<PlanStep> PlanOf(Start const& start);
// clear-<boss>, quickkill-<boss>, wipe-<boss>, trash-<boss>, late-<boss>, logout, read, leg, party, client-<trigger>,
// poll-<trigger>, spots, blocked, follow
std::string StepWord(PlanStep const& step);

// One stimulus from its start to its last reading; past it the native cleans up, for which the runner leaves 2 min.
inline constexpr uint32_t TrialMs = 360000;

// S4: every aura the boss's list names (the judge's PLAYER_AURAS), for `held` and `auras_left`.
std::vector<uint32_t> const& ListedAuras(Boss boss);
// The whole list held: Altairus's Upwind and Downwind count as one.
bool HoldsList(Boss boss, std::vector<uint32_t> const& held);
// The blow falls on the first tick the whole list is held, and after a minute with whatever is held then.
inline constexpr uint64_t QuickKillMs = 60000;
bool QuickKillDue(Boss boss, std::vector<uint32_t> const& held, uint64_t intoMs);

// S1 and S2: the fixture dies this long into the pull. S3: not before it, and only inside a Supremacy of the Storm that
// has hit him; after SupremacyWaitMs anyway, so that the line is written.
inline constexpr uint64_t WipeAfterMs = 20000;
inline constexpr uint64_t SupremacyWaitMs = 90000;
bool WipeDue(Boss boss, uint64_t intoMs, bool inSupremacy, uint32_t supremacyHits);

// S1-S3's watch after the wipe, past the judge's 40 s so that a late return reads long.
inline constexpr uint64_t BackWatchMs = 60000;
class ReturnWatch
{
public:
    // A creature of the boss's entry added to the world, with this many living ones there before it.
    void Added(uint32_t livingBefore);
    // Each world tick: the boss's living copies, and the living one's distance from its spot. He is back at the first
    // living copy after a tick without one.
    void Sample(uint32_t living, std::optional<float> dist, bool attackable, uint64_t sinceMs);
    // back_ms, back_dist, attackable, summon_alive_before_max and alive_max.
    void ReadInto(VortexPinnacle::WipeStim& line) const;

private:
    bool _gone = false;
    std::optional<uint32_t> _backMs;
    std::optional<float> _backDist;
    bool _attackable = false;
    uint32_t _beforeMax = 0;
    uint32_t _aliveMax = 0;
};

// S5: one creature row of a boss's trash group.
struct GroupCreature
{
    uint32_t guid = 0;  // its spawn id
    uint32_t entry = 0;
    bool alive = false;
};
inline constexpr uint32_t TrashStar = 45932, TrashSkyfall = 45981;
// The one the stimulus kills: the living one with the lowest spawn id, never a Skyfall Star or its Skyfall.
std::optional<uint32_t> TrashPick(std::vector<GroupCreature> const& group);
// Of those dead before the restart, how many stand again.
uint32_t TrashUp(std::vector<uint32_t> const& deadBefore, std::vector<GroupCreature> const& now);

// S8: where the playerbot is put by a gale, at most five spots. The gust pushes away from the gale: a spot is half its
// reach out, on the island, and the first is the one with the shortest way on to the island's edge.
struct Spot
{
    float x = 0.0f;
    float y = 0.0f;
};
inline constexpr std::size_t GaleSpotsMax = 5;
inline constexpr float GaleSpotsApart = 5.0f;
std::vector<Spot> GaleSpots(Spot gale, float reach, std::vector<Spot> const& hull);  // the hull counter-clockwise

// S10: the time from a placement to its catch, from the instance's time since it last caught the member (its largest
// value for never); none for a catch before the placement.
std::optional<uint32_t> CaughtMs(uint64_t placedMs, uint64_t nowMs, uint32_t msSinceCaught);
// S10's poll rows: a playerbot goes into a box right after a poll, so that the samples see it over the void before the
// next one. Without a poll seen yet, or after PlaceWaitMs, at once.
inline constexpr uint64_t PollEveryMs = 500;
inline constexpr uint64_t AfterPollMs = 150;
inline constexpr uint64_t PlaceWaitMs = 2000;
bool PlaceNow(std::optional<uint64_t> polledMs, uint64_t nowMs, uint64_t waitedMs);

// S7: who ported or left A while Ertan lived, the fixture included, then the playerbots' way to B.
struct MemberAt
{
    uint32_t guid = 0;
    std::optional<Island> on;
};
class FollowWatch
{
public:
    FollowWatch(uint32_t fixture, std::vector<uint32_t> bots);
    void Ported(uint32_t guid);  // a teleport inside the map
    void Sample(std::vector<MemberAt> const& members, uint64_t nowMs);
    void Opened(uint64_t nowMs);  // the trigger went out again, Ertan dead
    bool AllOver() const;         // every playerbot has stood on B
    // last_ms is the slowest one's, na until all have come.
    VortexPinnacle::FollowersStim Line(uint32_t boxBots) const;

private:
    uint32_t _fixture = 0;
    std::vector<uint32_t> _bots;
    std::set<uint32_t> _ported;
    std::set<uint32_t> _moved;
    std::map<uint32_t, uint64_t> _onB;  // each playerbot's first moment there
    std::optional<uint64_t> _openedMs;
};
}

#endif
