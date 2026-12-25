// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Stonecore stimuli's pure parts (Task 9, task9-stim-design.md and the PM's rulings of 2026-12-23): each phase's
// clock, its settle and give-up, and the failure codes that make a stimulus no data, each named only on its cause.
// Training builds drive them from the world (src/Runtime/DojoStonecoreStimulus.cpp); their lines are DojoStonecore.h's
// Format*Stim and FormatStep.

#ifndef MOD_DOJO_STONECORE_STIM_H
#define MOD_DOJO_STONECORE_STIM_H

#include "DojoStonecore.h"

#include <cstdint>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

namespace Dojo::StonecoreStim
{
enum class Kind : uint8_t
{
    QuickKill,    // S3: one boss killed within 5 s of its moment
    Wipe,         // S1 (Corborus) and S2 (Slabhide): the forced wipe, the boss back, then a kill
    AzilWipe,     // S8: the forced wipe 20 s into Azil's phase 2, her back, then a kill
    AzilEvade,    // S9: the fixture leaves Azil's fight alive, her evade and her back, no kill
    Softlock,     // S7: the fixture in 6070's box before Corborus's intro, then a clear
    RestartPrep,  // S4's first half: the event played to its point, the fixture logged out inside
    Restart,      // S4's second half, after the worldserver restarted: back in that instance, read at once
    Teleport      // S6: the teleporter after Slabhide, the fixture and three playerbots
};
char const* KindName(Kind kind);  // quickkill, wipe, azil-wipe, azil-evade, softlock, restart-prep, restart, teleport

struct Start
{
    Kind kind = Kind::QuickKill;
    std::string token;
    Stonecore::Boss boss = Stonecore::Boss::Corborus;     // quickkill's; wipe's, Corborus or Slabhide
    Stonecore::Intro point = Stonecore::Intro::Corborus;  // restart-prep's
    uint32_t instance = 0;  // restart's: the map 725 instance its prep left the fixture in
};

// `dojo sc start <name> <token> [<boss>|<point>|<instance>]`. A refusal is one of unknown_stimulus, invalid_token,
// invalid_arguments, unknown_boss, unknown_point, invalid_instance.
struct Parsed
{
    std::optional<Start> start;
    std::string refusal;
};
Parsed ParseStart(std::string_view args);

// Each stimulus's own deadline, start to cleanup, inside the runner's (stonecore_stim.py) by its cleanup and the far
// teleport home: TrialMs for most, S7's whole clear and S8's phase 2, wipe and respawn longer.
inline constexpr uint32_t TrialMs = 360000;
inline constexpr uint32_t SoftlockMs = 600000;
inline constexpr uint32_t AzilWipeMs = 480000;
uint32_t DeadlineMs(Kind kind);

// A creature a stimulus loads, or sees respawn, runs its JustRespawned, hence its Reset, at its first Update: in its
// dungeon map's first full pass after, which MapMgr::Update's step 2 gives every third world tick (a temporary summon
// skips it, the SUMMON_SKIP pin). Every start on such a creature waits both SettleMs and SettleTicks world ticks from
// that tick: time alone is no pass when the world stalls.
inline constexpr uint64_t SettleMs = 2000;
inline constexpr uint32_t SettleTicks = 3;

// One phase's clock, begun on its first tick (the load or respawn tick, or the moment it waits from) and ticked on each
// later tick the phase runs, so a stalled world or a phase left waiting never counts toward a settle or a give-up.
class PhaseClock
{
public:
    void Begin(uint64_t nowMs);
    void Tick(uint64_t nowMs);
    uint64_t Ms() const;
    uint32_t Ticks() const;
    bool Settled() const;
    // Both waitMs and waitTicks world ticks, never fewer than SettleTicks.
    bool GivenUp(uint64_t waitMs, uint32_t waitTicks = SettleTicks) const;

private:
    uint64_t _beganMs = 0;
    uint64_t _nowMs = 0;
    uint32_t _ticks = 0;
};

// Checked first in every phase: the fixture dead is fixture_died, whatever else the tick shows.
std::string_view FixtureFailure(bool fixtureAlive);

// Corborus's intro given up: out of the trigger's box on the tick it went out, fixture_not_at_trigger (the core drops
// such a trigger before any script runs: a placement fault, r1 I-1); corborus_intro_not_moved only when it went out,
// Corborus is there with his AI and the event's progress is still 0. Anything else is intro_not_moved.
struct IntroMoment
{
    bool sent = false;
    bool corborusPresent = false;
    bool corborusAi = false;
    uint32_t progress = 0;
    bool inBox = false;  // the fixture in the trigger's box on the tick it went out (Player::IsInAreaTriggerRadius)
};
std::string_view IntroFailure(IntroMoment const& moment);

// Slabhide's landing given up: slabhide_not_landed only when she is alive, still not selectable and her intro ran
// (progress at least 2). Anything else is slabhide_not_attackable.
struct LandingMoment
{
    bool alive = false;
    bool unselectable = false;
    uint32_t progress = 0;
};
std::string_view LandingFailure(LandingMoment const& moment);

// Azil, from the stimulus's engage to its own wipe or kill. Every passive moment of her fight has a shield or flight:
// her intro's Energy Shield (82858), Earth Fury's (79050) and the flight down; her Reset's tail alone leaves her
// passive on the ground with neither. So azil_reset_after_start only when the tick shows that tail on an engaged Azil
// in progress, not casting. Out of progress or not engaged while both live: azil_start_lost. Her copy off the map or
// dead with no corpse while the fixture lives: azil_evaded, her evade's despawn (r1 M-1; the narrowing of design
// section 3 is prereg section 8's ruling). Held, or the fixture dead (fixture_died's), or Azil dead with a corpse (the
// kill's): empty.
struct AzilMoment
{
    bool fixtureAlive = false;
    bool alive = false;
    bool engaged = false;
    bool inProgress = false;
    bool passive = false;
    bool flying = false;
    bool shield = false;
    bool furyShield = false;
    bool casting = false;
    bool vanished = false;  // her copy off the map, or dead with no corpse: a despawn (her evade), never a kill
};
std::string_view AzilStartFailure(AzilMoment const& moment);

// S8's phase 2 given up: phase2_not_reached only when Azil is alive, engaged and in progress and Earth Fury never
// began. Anything else is azil_no_phase2.
struct Phase2Moment
{
    bool alive = false;
    bool engaged = false;
    bool inProgress = false;
    bool furyBegan = false;
};
std::string_view Phase2Failure(Phase2Moment const& moment);

// S6 measures the teleporter itself (the PM's ruling of 2026-12-23). Given up LeaderUpMs after 30002 fired with the
// fixture not in Slabhide's room: teleport_not_taken when he stood in its box on the tick it fired, the teleporter's
// own fault and C7's FAIL (his reading is written); else fixture_not_at_trigger, the harness's (no data).
std::string_view TeleportFailure(bool fixtureInBox);

// The steps a stimulus walks, in order (task9-stim-design.md section 2). Corborus and Slabhide are fought only after
// their intros, and Slabhide's intro only once Corborus is dead (it waits for his); Ozruk and Azil are rows, fought
// where they stand. Each step's word is its R11 step line's.
enum class Step : uint8_t
{
    CorborusIntro,  // 6076 as a client sends it, then Corborus attackable
    SlabhideIntro,  // 6070, then her landing
    Clear,          // the boss engaged and killed by the stimulus's blow, read nothing
    QuickKill,      // S3's reading
    Wipe,           // S1's and S2's reading
    AzilWipe,       // S8's reading
    AzilEvade,      // S9's reading
    Box,            // S7: into 6070's box, its trigger sent, then the hold
    Prep,           // S4: the fixture logged out inside
    Read,           // S4: the restart's reading
    Party,          // S6: three playerbots grouped under the fixture at the entrance's teleporter
    Fire            // S6: 30002 as a client takes it, then the watch
};
struct PlanStep
{
    Step step = Step::Read;
    Stonecore::Boss boss = Stonecore::Boss::Corborus;  // Clear's, QuickKill's and Wipe's
};
std::vector<PlanStep> PlanOf(Start const& start);
// corborus-intro, slabhide-intro, clear-<boss>, quickkill-<boss>, wipe-<boss>, azil-wipe, azil-evade, box, prep, read,
// party, fire
std::string StepWord(PlanStep const& step);

// S8: the fixture dies this long into Azil's phase 2 (P9), read from the tick Earth Fury's shield is first seen, which
// is never before it began.
inline constexpr uint64_t IntoPhase2Ms = 20000;
// S1, S2 and S8: the watch after the wipe runs past the judge's 40 s, so a late return reads long, never no data. S9's
// watch, from the fixture leaving her fight, is as long.
inline constexpr uint64_t BackWatchMs = 60000;
// S7: the hold in 6070's box before Corborus's intro; Slabhide's intro, if let through, moves her at once.
inline constexpr uint64_t HoldMs = 10000;

// S7's hold and clear, sampled each tick: the event's progress and whether Slabhide moved. Before Corborus's intro is
// sent is the hold. Corborus's intro is first seen at progress 1; Slabhide's at her first move or progress 2, whichever
// comes first. The order is ok only when his was seen in an earlier sample than hers.
class SoftlockWatch
{
public:
    void Sample(uint32_t progress, bool slabhideMoved, uint64_t nowMs);
    void CorborusIntroSent(uint64_t nowMs);
    bool SlabMovedBefore() const;
    uint32_t ProgressMax() const;  // the hold's
    bool OrderOk() const;

private:
    bool _sent = false;
    bool _slabMovedBefore = false;
    uint32_t _progressMax = 0;
    std::optional<uint64_t> _corborusMs;
    std::optional<uint64_t> _slabhideMs;
};

// S4: the reading of a boss that never came back after the restart (the audit's rule B: what the stimulus tests
// went wrong, so its line is written). Its distance is past G11's bar and it is not attackable; M5's path is unread.
inline constexpr float NotBackYards = 9999.0f;
Stonecore::RestartStim NotBack(Stonecore::Intro point, bool doorOpen);

// S8: the fixture's own health, sampled each world tick before the stimulus refills it: his maximum at the first
// sample, his lowest since, and whether he died. The first sample comes before any refill, so what he then lacks was
// lost before the fight and is not his lowest. A dead fixture samples 0. The stimulus's own wipe ends the watch.
class FixtureWatch
{
public:
    void Sample(uint32_t health, uint32_t maxHealth);
    void Wiped();
    uint32_t MaxHp() const;
    uint32_t MinHp() const;
    bool Died() const;

private:
    bool _sampled = false;
    bool _wiped = false;
    bool _died = false;
    uint32_t _maxHp = 0;
    uint32_t _minHp = 0;
};
}

#endif
