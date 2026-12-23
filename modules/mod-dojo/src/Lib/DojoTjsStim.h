// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Temple of the Jade Serpent stimuli's pure parts (jade-serpent-plan.md S1-S7, Task 10's stimulus design): what
// `dojo tjs start` accepts, each stimulus's clocks and the failure codes that make it no data. Training builds drive
// them from the world (src/Runtime/DojoTjsStimulus.cpp); their lines are DojoTjs.h's Format*Stim. The quick kill's
// clock and hazard exit are Blackrock Caverns' and Throne of the Tides' (DojoDungeon.h), and S6's points and watch are
// Throne of the Tides' elevator's (DojoTottStim.h).

#ifndef MOD_DOJO_TJS_STIM_H
#define MOD_DOJO_TJS_STIM_H

#include "DojoDungeon.h"
#include "DojoTjs.h"
#include "DojoTottStim.h"

#include <cstdint>
#include <limits>
#include <optional>
#include <string>
#include <string_view>

namespace Dojo::TjsStim
{
enum class Kind : uint8_t
{
    Wipe,            // S1: a wipe in Liu's phase 3, then a new attempt
    QuickKill,       // S3: one boss killed within 5 s of its moment
    LorewalkerWipe,  // S4: a wipe while the story is in progress, then the same variant again
    S7,              // S7: (a) Strife's Intensity to Ultimate Power, (b) a figment left to Release Doubt
    RestartPrep,     // S2's first half: Mari and Lorewalker done, 9 courtyard kills, the fixture logged out inside
    Restart,         // S2's second half, after the worldserver restarted: back in that instance, then Liu
    Figments,        // S5: a party member killed 5 s before the Sha's second Bounds of Reality
    Entrance         // S6: niche 7's trigger with four playerbots behind, the exit back, then the level-79 fixture
};
char const* KindName(Kind kind);  // wipe, quickkill, lorewalker-wipe, s7, restart-prep, restart, figments, entrance

enum class S7Part : uint8_t
{
    A,
    B
};

struct Start
{
    Kind kind = Kind::Wipe;
    std::string token;
    Tjs::Boss boss = Tjs::Boss::Mari;                                 // quickkill's
    Tjs::LorewalkerCase lorewalkerCase = Tjs::LorewalkerCase::Suns2;  // lorewalker-wipe's
    S7Part part = S7Part::A;                                          // s7's
    uint32_t instance = 0;  // restart's: the map 960 instance its prep left the fixture in
};

// `dojo tjs start <name> <token> [<boss>|<case>|<part>|<instance>]`. A refusal is one of unknown_stimulus,
// invalid_token, invalid_arguments, unknown_boss, unknown_case, unknown_part, invalid_instance.
struct Parsed
{
    std::optional<Start> start;
    std::string refusal;
};
Parsed ParseStart(std::string_view args);

// S1: from the wipe to Liu home, attackable and not started, read up to 90 s, past G8's 60 s: a return that never comes
// reads the whole wait (long, a fail), never under the bar.
inline constexpr uint64_t LiuBackWaitMs = 90000;
uint32_t LiuBackMs(uint64_t wipedMs, std::optional<uint64_t> backMs, uint64_t nowMs);
bool LiuBackWaitOver(uint64_t wipedMs, uint64_t nowMs);
std::string_view WipeFailure(bool phase3Reached, bool wiped);  // phase3_not_reached, no_wipe

// S3, shared with Blackrock Caverns and Throne of the Tides. Each boss's moment: Mari's Bubble Burst, Zao's
// corruption, Yu'lon's summon, the Sha's Bounds of Reality. One never seen is no reading.
using Dungeon::AurasLeft;
using Dungeon::Candidate;
using Dungeon::ExitSpot;
using Dungeon::Pool;
using Dungeon::QuickKill;
using Dungeon::QuickKillAfterMs;
using Dungeon::QuickKillLimitMs;
using Dungeon::QuickSampleMs;
using Dungeon::Ring;
using Dungeon::Spot;
// The exit's pools and rings are ToT's (a pool as wide as the search has no spot outside it).
using TottStim::ExitPools;
using TottStim::ExitRings;
using TottStim::ScanYards;
// burst_not_seen, zao_not_corrupted, yulon_not_summoned, bounds_not_seen
std::string_view MomentFailure(Tjs::Boss boss);

// S4: each case plays to its state (two suns killed, six Intensity stacks on Strife, Peril dead), then the wipe; the
// reset is read up to 30 s, past the 10 s bar. The Scroll's slow case waits until more than its corpse's 310 s after
// its death, then needs the story again within 2 s of the Scroll's next death.
inline constexpr uint32_t SunsKilled = 2;
inline constexpr uint32_t StrifeStacks = 6;
inline constexpr uint32_t SunTriggers = 5;  // on the next suns pull
inline constexpr uint64_t ResetWaitMs = 30000;
inline constexpr uint64_t ScrollDecayMs = 310000;
inline constexpr uint64_t StoryAgainMs = 2000;
uint32_t ResetReadMs(uint64_t wipedMs, std::optional<uint64_t> backMs, uint64_t nowMs);
bool DecayWaitOver(uint64_t diedMs, uint64_t nowMs);  // more than ScrollDecayMs
uint32_t DeadSeconds(uint64_t ms);                    // rounded up
// story_not_started, state_not_reached, scroll_object_left (the slow case's Scroll object still there at the wipe)
std::string_view LorewalkerFailure(bool storyStarted, bool stateReached, bool scrollObjectLeft);

// S7 (a): the fixture's own blows on Strife; a stack count with no rise in 10 s has stalled. Ultimate Power is read up
// to 10 s after the 10th stack, past the 3 s bar. (b): read until 45 s after Bounds of Reality's start (design D5).
inline constexpr uint32_t IntensityCap = 10;
inline constexpr uint64_t StacksStalledMs = 10000;
inline constexpr uint64_t UltimateWaitMs = 10000;
inline constexpr uint64_t ReleaseWatchMs = 45000;
bool StacksStalled(uint64_t lastRiseMs, uint64_t nowMs);
uint32_t UltimateMs(uint64_t stack10Ms, std::optional<uint64_t> castMs, uint64_t nowMs);
// ultimate_ms for a cast short of the 10th stack: the script failing, written past every bar (#706 review r2 N3).
inline constexpr uint32_t UltimateShortMs = std::numeric_limits<uint32_t>::max();
// (a) trial_not_started, stacks_stalled; (b) bounds_not_seen, no_figment
std::string_view S7Failure(S7Part part, bool started, bool missing);

// S2: 9 of the courtyard's 17 kills before the restart; Liu is read up to 20 s after the 17th, past the 10 s bar.
inline constexpr uint32_t CourtyardPrepKills = 9;
inline constexpr uint32_t CourtyardKills = 17;
inline constexpr uint64_t LiuWaitMs = 20000;
std::string_view PrepFailure(uint32_t courtyardKills);  // count_not_saved
// A restart short of its 17th kill: a count found other than the prep's nine is S2's reading failing, so its line goes
// out (the count as found, Liu's whole wait); nine found and still short is the courtyard's own loss, no data
// (#706 review r2 N1).
bool CountLost(uint32_t killsSaved);
uint32_t LiuMs(uint64_t lastKillMs, std::optional<uint64_t> summonedMs, uint64_t nowMs);

// S5: one bot killed 55 s after the first Bounds' start, about 5 s before the second. Touch of Nothingness holders are
// counted at each application and each Nothingness pulse.
inline constexpr uint64_t KillAfterFirstBoundsMs = 55000;
// second_bounds_not_seen, kill_late (the second Bounds came first), party_lost (a second death before the reading)
std::string_view FigmentsFailure(bool secondBoundsSeen, bool killInTime, bool partyLost);
class TouchCount
{
public:
    void Application(uint32_t holders);  // a new application, with the holders after it
    void Sample(uint32_t holders);       // a pulse's count
    uint32_t Applications() const { return applications; }
    uint32_t HoldersMax() const { return holdersMax; }

private:
    uint32_t applications = 0;
    uint32_t holdersMax = 0;
};

// S6: niche 7's entrance trigger, the temple's exit, and the registered points (G11). The bots' watch is the
// elevator's; the level-79 fixture is refused when it stays within 1 yd of where it stood.
using TottStim::DestinationName;
using TottStim::ElevatorWatch;
using TottStim::ElevatorWatchMs;
using TottStim::MoverName;
using TottStim::Point;
using TottStim::Yards;
// Its party logs in and out as ToT's S6 party does.
using TottStim::PartyLogout;
using TottStim::PartyLogoutState;
using TottStim::PartyStep;
using TottStim::PartyStepOf;
inline constexpr uint32_t EntranceTrigger = 7854;
inline constexpr uint32_t ExitTrigger = 7687;
inline constexpr Point EntranceArrival{ 953.37f, -2487.5f, 180.43f };
inline constexpr Point NicheLand{ 5803.97f, 591.09f, 660.88f };
inline constexpr uint64_t BotsWatchMs = ElevatorWatchMs;
inline constexpr float StayYards = 1.0f;
bool StayedPut(Point from, Point now);
// trigger_missing (a trigger row absent from the world database), no_party, fixture_not_teleported
std::string_view EntranceFailure(bool triggersFound, uint32_t members, bool fixtureTeleported);
}  // namespace Dojo::TjsStim

#endif
