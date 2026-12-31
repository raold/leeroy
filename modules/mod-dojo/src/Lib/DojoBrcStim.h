// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Blackrock Caverns stimuli's pure parts (brc-dojo-gate S1-S4): what `dojo brc start` accepts, the quick kill's
// clock, the auras a quick kill leaves, where a puppy can be pulled alone and what the puppy's pulls saw. Training builds
// drive them from the world (src/Runtime/DojoBrcStimulus.cpp); S5's XP comes from the observer's run (DojoBrc.h).

#ifndef MOD_DOJO_BRC_STIM_H
#define MOD_DOJO_BRC_STIM_H

#include "DojoBrc.h"
#include "DojoFixtureDeath.h"

#include <nlohmann/json.hpp>

#include <array>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

namespace Dojo::BrcStim
{
enum class Kind : uint8_t
{
    Wipe,         // S1: a forced wipe on Obsidius, then a pull
    RestartPrep,  // S2's first half: the wardens dead, the fixture logged out inside the instance
    Restart,      // S2's second half, after the worldserver restarted: back in the same instance, then a pull
    QuickKill,    // S3: one boss killed two seconds into its pull
    Puppy         // S4: Beauty's puppy pulled alone, a wipe, pulled again
};
char const* KindName(Kind kind);  // wipe, restart-prep, restart, quickkill, puppy

struct Start
{
    Kind kind = Kind::Wipe;
    std::string token;
    Brc::Boss boss = Brc::Boss::Romogg;  // quickkill's
    uint32_t instance = 0;               // restart's: the map 645 instance restart-prep left the fixture in
};

// `dojo brc start <name> <token> [<boss>|<instance>]`: quickkill takes a boss, restart an instance id (1 or more), the
// rest nothing more. A token is 1-64 of a-z, 0-9 and '-'. A refusal is one of unknown_stimulus, invalid_token,
// invalid_arguments, unknown_boss, invalid_instance.
struct Parsed
{
    std::optional<Start> start;
    std::string refusal;
};
Parsed ParseStart(std::string_view args);

// S3: the quick kill's clock and G9's count, shared with Throne of the Tides (DojoDungeon.h).
using Dungeon::AurasLeft;
using Dungeon::QuickKill;
using Dungeon::QuickKillAfterMs;
using Dungeon::QuickKillLimitMs;
using Dungeon::QuickSampleMs;

// S4's pull spot. Lucky stands 21 yd from Beauty, about her aggro range, so the fixture waits further off and the puppy
// is sent to it: the first candidate the puppy can reach (ground, line of sight and a whole path, as the runtime finds)
// that is more than its aggro range plus the margin from every other living hostile, in three dimensions.
using Dungeon::Candidate;
using Dungeon::Ring;
using Dungeon::Spot;
struct Watcher
{
    Spot at;
    float aggro = 0.0f;  // its aggro range against the fixture
    uint64_t guid = 0;   // its guid's counter, so a spot that was not quiet can say whether it was counted
};
inline constexpr float PullMargin = 8.0f;
std::optional<std::size_t> PullSpot(std::vector<Candidate> const& candidates, std::vector<Watcher> const& watchers,
                                    float margin = PullMargin);

// S4's account of a spot that was not quiet (pull_spot_not_quiet; PM, 2026-12-22): every creature engaged with the
// fixture there, nearest first (equal distances by guid), as objects {entry, guid, distance, aggro, in_los, watcher}.
// distance is centre to centre in three dimensions, as PullSpot measures; aggro its aggro range against the fixture;
// in_los whether it sees him; watcher whether the spot was chosen against it (Lucky is one, as are the others it saw).
struct Engager
{
    uint32_t entry = 0;
    uint64_t guid = 0;  // the guid's counter
    float distance = 0.0f;
    float aggro = 0.0f;
    bool inLos = false;
};
nlohmann::json EngagedFacts(std::vector<Engager> engaged, std::vector<Watcher> const& watchers);

// S4's spot, as the first two real runs (2026-12-22) taught it:
// - Beauty summons her puppies when she appears, so the spot waits for a living Lucky within 40 yd of her and ends
//   lucky_missing only once LuckyWaitMs has passed.
// - Lucky is a watcher too: he wanders 5 yd about his post, and the fixture must stand quiet until his pull. With his
//   aggro range and the margin the near rings are not clear, so the rings reach 40 yd.
// - The grids about Beauty are loaded first, out to PuppyPreloadYards (Lucky within 40 yd of her, the watchers 80 yd
//   about him): she stands about 50 yd from a grid line.
inline constexpr uint32_t LuckyWaitMs = 10000;
bool LuckyLate(uint32_t waitedMs);
inline constexpr std::array<float, 5> PuppyRings = { 20.0f, 25.0f, 30.0f, 35.0f, 40.0f };
inline constexpr float PuppyPreloadYards = 120.0f;
inline constexpr float GridYards = 533.3333f;  // a map grid's side (SIZE_OF_GRIDS)
// Points that between them lie in every grid a square of half-side `radius` about `centre` touches: its centre and its
// corners. Holds while the square is narrower than a grid.
std::vector<Spot> GridProbes(Spot centre, float radius);

// S3: after the kill the fixture leaves every pool a creature's persistent area aura left (Beauty's puppies' Lava
// Drool), so G9 counts what the kill left on a player standing in no live hazard (DojoDungeon.h's ExitSpot).
using Dungeon::ExitSpot;
using Dungeon::Pool;
using Dungeon::PoolMargin;

// C8: the pulls the puppy answered, and whether Beauty stayed out at every look from the first pull on.
class PuppyWatch
{
public:
    void Pulled(bool puppyEngaged);
    void SawBeauty(bool engaged);
    bool BeautyOut() const { return out; }
    uint32_t Pulls() const { return pulls; }

private:
    uint32_t pulls = 0;
    bool out = true;
};

// S1 and S2: how long a pull may take to engage Obsidius before it reads as not engaged.
inline constexpr uint64_t EngageWaitMs = 10000;

// S1 and S2: what the fixture does while he hasn't answered a pull. A creature is told of a player who moves, and of one
// who stands still only once, so after StepAfterMs it steps nearer, once; from ForceAfterMs it is pressed.
inline constexpr uint64_t StepAfterMs = 1500;
inline constexpr uint64_t ForceAfterMs = 3000;
enum class PullMove : uint8_t
{
    Wait,
    Step,   // a yard and more nearer
    Press,  // into his melee range
    Swing
};
PullMove NextPullMove(uint64_t ms, bool stepped, bool pressing);
// What he answered, for the facts and no gate: the fixture standing where it came, its step nearer (or into his melee
// range, before a swing), the press, or none.
std::string_view PullAnswer(bool engaged, bool stepped, bool pressed);

// The calls between a stimulus's line and a failure with none, which the judge reads as no data. Each gives the
// failure, or an empty view to go on.
// S1 and S2: a pull that engaged or whose wait ran out. Wipe's first pull must engage, or there is no wipe to read
// after (first_pull_failed); wipe's second pull and restart's pull are the reading itself, engaged or not.
std::string_view PullFailure(Kind kind, bool wiped, bool engaged);
// S1: Obsidius after the wipe, read once he stands again or the wait ran out. The second pull counts only after a
// completed reset: gone at his evade, back at his post with OnAppear's second over (`settled`) and in no fight, or it
// would read the first fight still going (obsidius_not_back).
std::string_view ReturnFailure(bool gone, bool settled, bool inFight);
// S1 and S2: the waits before Obsidius is read. He frees himself ObsidiusFreesMs after he appears (his OnAppear), by
// his own clock, and that one moves only in the full passes of his dungeon map, every third world tick
// (DojoTottStim.h), each with all the time since the pass before. AppearMs runs from the look that finds him at his
// post again after the wipe (Lucky's way home takes no less), SettleMs at the staging spot. Time alone is no pass when
// the world stalls, and SettleTicks counted from the phase's start wouldn't do either, since a stall in the last of
// them reaches him a pass later. Counted from the tick SettleMs is over, that one too, they hold a pass that has seen
// all of SettleMs.
inline constexpr uint32_t ObsidiusFreesMs = 1000;
inline constexpr uint32_t SettleMs = 3000;
inline constexpr uint32_t AppearMs = 2000;
inline constexpr uint32_t SettleTicks = 3;
class StagedWait
{
public:
    // Asked once each world tick of the phase, `ms` after it began; true once he may be read.
    bool Over(uint64_t ms);

private:
    uint32_t _ticks = 0;  // since SettleMs is over
};
// S4: Lucky after the wipe, read once he is home or the wait ran out: out of his fight and done evading, or the second
// pull would count the first fight still going (lucky_not_home).
std::string_view HomeFailure(bool inFight, bool evading);
// S4: a pull once Lucky answered it or the wait ran out. The line needs both pulls answered (puppy_pull1_unanswered,
// puppy_pull2_unanswered).
std::string_view PuppyPullFailure(uint32_t pull, bool answered);
// Rule B (PM, 2026-12-24): when the thing a stimulus tests goes wrong, its line is written beside the failure, so the gate
// fails; only a fault of the stimulus itself ends without a line. A wipe's and the puppy's test begins once the first
// pull was wiped (tested), a restart's as the fixture is back in the instance.
bool FailureWritesLine(Kind kind, bool tested, std::string_view failure);
// That beginning: S1's wipe, S2's restart, S4's first pull. `pulls` are the ones the caller counts, made or answered.
bool TestBegun(Kind kind, bool wiped, uint32_t pulls);
// ...and once a gate's fail was seen (PM, 2026-12-30), each later ending writes the failing line, a timeout, an abort
// and a fault of the setup too, or the fail would read as no data. For C8 that is Beauty in, from the first pull on,
// for G8 Obsidius read as locked after the wipe or the restart.
bool EndingWritesLine(Kind kind, bool tested, bool beautyIn, bool locked, std::string_view failure);
// S2 with no staging spot left: wardens who are back take the spots away, and that is the very fail it looks for. Only
// they and his own death are asked. He frees himself a second after he appears, and this reads him in the tick that
// loads him, so whether he is immune says nothing yet, wherever the fixture stands.
bool NoSpotReadsLocked(Kind kind, uint32_t livingWardens, bool obsidiusAlive);
// S1, S2 and S4: the fixture dead before his pull was read (DojoFixtureDeath.h), by whose kill. Only the killer counts,
// never who summoned it: Obsidius summons his shadows and Beauty her puppies, and nothing brings either to their
// fights. A warden's kill is no fight of Obsidius' either, since he is locked while one of them lives.
inline constexpr uint32_t BeautyEntry = 39700;
enum class DeathReads : uint8_t
{
    Nothing,     // the stimulus's own fault: fixture_died, no line
    Fought,      // Obsidius killed him: engaged, and before the wipe, the wipe
    Locked,      // a warden is back, and Obsidius can't be attacked: not engaged
    Answered,    // Lucky killed him: that pull was answered
    BeautyCame   // she killed him, or is or was in: fixture_died beside the failing line
};
// `tested` as for FailureWritesLine, but S4's begins with the first pull itself: before it, a fight at the pull spot is
// a spot badly chosen. `attackable` is Obsidius' reading at the death: while he can be attacked, a warden's kill tells
// nothing. `beautyIn`: she is or was in since the first pull, which comes before the question whose kill it was.
DeathReads ReadDeath(Kind kind, bool tested, bool attackable, bool beautyIn, Dungeon::FixtureDeath const& death);
// Whether he can be attacked, for ReadDeath: as he is now, and by this round's reading once there is one. A warden may
// be back since that reading, and either of the two says that he is locked.
bool AttackableAtDeath(bool read, bool reading, bool now);
// S3: the kill's tick, read just before the kill, shared with Throne of the Tides (DojoDungeon.h).
using Dungeon::KillFailure;
using Dungeon::KillMoment;
}  // namespace Dojo::BrcStim

#endif
