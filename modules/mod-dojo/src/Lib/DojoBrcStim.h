// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Blackrock Caverns stimuli's pure parts (brc-dojo-gate S1-S4): what `dojo brc start` accepts, the quick kill's
// clock, the auras a quick kill leaves, where a puppy can be pulled alone and what the puppy's pulls saw. Training builds
// drive them from the world (src/Runtime/DojoBrcStimulus.cpp); S5's XP comes from the observer's run (DojoBrc.h).

#ifndef MOD_DOJO_BRC_STIM_H
#define MOD_DOJO_BRC_STIM_H

#include "DojoBrc.h"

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

// S3: the kill comes two seconds after the first sight of the pull, inside the registered five; the auras are counted one
// second after it. A kill the world's ticks made later than five seconds is no quick kill.
inline constexpr uint64_t QuickKillAfterMs = 2000;
inline constexpr uint64_t QuickKillLimitMs = 5000;
inline constexpr uint64_t QuickSampleMs = 1000;
static_assert(QuickKillAfterMs < QuickKillLimitMs, "the kill comes inside the registered 5 s");

class QuickKill
{
public:
    void Engaged(uint64_t nowMs);          // the first sight of the pull; later calls change nothing
    bool KillDue(uint64_t nowMs) const;    // engaged, not yet killed, QuickKillAfterMs gone
    void Killed(uint64_t nowMs);
    bool InTime() const;                   // killed no later than QuickKillLimitMs after the engage
    bool SampleDue(uint64_t nowMs) const;  // killed, QuickSampleMs gone

private:
    std::optional<uint64_t> engaged;
    std::optional<uint64_t> killed;
};

// G9's count: for each player the auras it has (any order, repeats allowed), how many of the boss's PlayerAuras they
// hold between them, each counted once a player.
uint32_t AurasLeft(std::vector<std::vector<uint32_t>> const& players, std::vector<uint32_t> const& bossAuras);

// S4's pull spot. Lucky stands 21 yd from Beauty, about her aggro range, so the fixture waits further off and the puppy
// is sent to it: the first candidate the puppy can reach (ground, line of sight and a whole path, as the runtime finds)
// that is more than its aggro range plus the margin from every other living hostile, in three dimensions.
struct Spot
{
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;
};
// count spots on a circle of the radius around the centre, the first due east (+x), counter-clockwise; z the centre's.
std::vector<Spot> Ring(Spot center, float radius, unsigned count);
struct Candidate
{
    Spot at;
    bool reachable = false;
};
struct Watcher
{
    Spot at;
    float aggro = 0.0f;  // its aggro range against the fixture
};
inline constexpr float PullMargin = 8.0f;
std::optional<std::size_t> PullSpot(std::vector<Candidate> const& candidates, std::vector<Watcher> const& watchers,
                                    float margin = PullMargin);

// S3: after the kill the fixture leaves every pool a creature's persistent area aura left (Beauty's puppies' Lava
// Drool), so G9 counts what the kill left on a player standing in no live hazard: a pool puts its aura back on whoever
// stands in it. The exit is the first candidate reachable (ground and line of sight, as the runtime finds) at least
// each pool's radius plus the margin from its centre, across the ground, height aside. The runtime's first candidate
// is the fixture's own spot, so a fixture clear of every pool stays. None leaves no reading (no_pool_exit).
struct Pool
{
    Spot at;
    float radius = 0.0f;
};
inline constexpr float PoolMargin = 5.0f;
std::optional<std::size_t> ExitSpot(std::vector<Candidate> const& candidates, std::vector<Pool> const& pools,
                                    float margin = PoolMargin);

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

// The calls between a stimulus's line and a failure with none, which the judge reads as no data. Each gives the
// failure, or an empty view to go on.
// S1 and S2: a pull that engaged or whose wait ran out. Wipe's first pull must engage, or there is no wipe to read
// after (first_pull_failed); wipe's second pull and restart's pull are the reading itself, engaged or not.
std::string_view PullFailure(Kind kind, bool wiped, bool engaged);
// S1: Obsidius after the wipe, read once he stands again or the wait ran out. The second pull counts only after a
// completed reset: gone at his evade, back at his post with OnAppear's second over (`settled`) and in no fight, or it
// would read the first fight still going (obsidius_not_back).
std::string_view ReturnFailure(bool gone, bool settled, bool inFight);
// S4: Lucky after the wipe, read once he is home or the wait ran out: out of his fight and done evading, or the second
// pull would count the first fight still going (lucky_not_home).
std::string_view HomeFailure(bool inFight, bool evading);
// S4: a pull once Lucky answered it or the wait ran out. The line needs both pulls answered (puppy_pull1_unanswered,
// puppy_pull2_unanswered).
std::string_view PuppyPullFailure(uint32_t pull, bool answered);
// S3: the kill's tick, read just before the kill.
struct KillMoment
{
    bool bossInFight = false;       // alive, engaged and not evading
    std::vector<uint32_t> missing;  // the boss's PlayerAuras the fixture lacks
    bool charmed = false;           // recorded only: 75732 charms him by design, and the line stands
};
std::string_view KillFailure(KillMoment const& moment);  // boss_left_before_kill, aura_not_landed
}  // namespace Dojo::BrcStim

#endif
