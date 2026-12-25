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

#include <array>
#include <cstdint>
#include <functional>
#include <limits>
#include <optional>
#include <set>
#include <string>
#include <string_view>
#include <vector>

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
// phase3_not_reached. A Liu who never leaves her fight is the reading failing, not no data (A23).
std::string_view WipeFailure(bool phase3Reached);
// Liu back where a new attempt can start (A23): alive, not evading, both of the flags that keep a player off her gone,
// home, and her fight not started.
inline constexpr float LiuHomeYards = 4.0f;
struct LiuHome
{
    bool alive = false;
    bool evading = false;
    bool notSelectable = false;
    bool nonAttackable = false;
    float homeYards = 0.0f;
    bool notStarted = false;
};
bool LiuIsBack(LiuHome const& liu);
// Where her phase 3 leads once Yu'lon is up: S1's wipe; S3's quick kill of Liu, whose moment is Yu'lon's summon, to
// the kill; every other run, S3's Sha among them, on through her beaten blow toward the Sha (stim-fix C).
std::string_view AfterLiuPhase3(Kind kind, Tjs::Boss boss);  // wipe, kill, liu_beaten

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
// The exit's pools and rings are ToT's (a pool as wide as the search has no spot outside it), and so is Point.
using TottStim::ExitPools;
using TottStim::Point;
using TottStim::ExitRings;
using TottStim::ScanYards;
// burst_not_seen, zao_not_corrupted, yulon_not_summoned, bounds_not_seen
std::string_view MomentFailure(Tjs::Boss boss);
// Mari's Sha Residue reaches a player only from the pool a dying water leaves (A26), so her quick kill waits in one:
// the pool the fixture steps into, by its flat distance (none without a pool), and why the wait ends with no reading
// once QuickKillLimitMs is over: residue_pool_missing, aura_not_landed.
std::optional<std::size_t> NearestPool(Point at, std::vector<Pool> const& pools);
std::string_view PoolFailure(bool poolSeen, bool auraOn, uint64_t waitedMs);

// S3's and the prep's Mari (stim-fix A). The fixture waits out her pull and her waters on the landing, in her room,
// that stands farthest outside every Hydrolance volley's spots, each kept out by its spell's radius and StandMargin
// (the fixture's 1.5 yd size and 2.5 yd more): the Bottom volley's triggers (the 56542s her script fires, found as it
// finds them: within BottomReach of her), the Left and Right volleys' fixed spots (SideSpots) and every volley's
// pulse, PulseTicks spots along its facing from her combat reach, PulseStep apart. The candidates stand every
// StandStepDegrees from her facing (0, +15, -15, ..., 180) from Beside's distance (her reach and StandPastReach) out
// to StandFarYards (her room: her four fountains stand 25-29 yd from her; nothing in her script ranges on a player),
// StandRingYards apart, nearest first. A landing needs ground and her line of sight (`land`) and must clear every
// keep-out; the most clearance wins, the earlier on a tie. No clear landing, or no trigger (nothing then proves a
// spot clear), is none: no_clear_stand. Her waters need no keep-out: a melee crit and a Corrupted Waters tick, the
// most one update can bring, are under half the fixture's health, which SetFullHealth refills every tick.
inline constexpr float StandMargin = 4.0f;
inline constexpr float BottomRadius = 8.0f;  // 106267's
inline constexpr float SideRadius = 5.0f;    // 106105's
inline constexpr float PulseRadius = 3.5f;   // 106104's
inline constexpr float BottomReach = 50.0f;
inline constexpr uint32_t PulseTicks = 7;
inline constexpr float PulseStep = 2.0f;
inline constexpr int StandStepDegrees = 15;
inline constexpr float StandPastReach = 5.5f;
inline constexpr float StandRingYards = 2.0f;
inline constexpr float StandFarYards = 30.0f;
// WiseMari.cpp's HydrolanceLeft, then HydrolanceRight; a dojo test pins them to the script.
inline constexpr std::array<Point, 10> SideSpots = {{
    { 1061.411f, -2570.721f, 174.2403f },
    { 1058.921f, -2573.487f, 174.2403f },
    { 1055.910f, -2575.674f, 174.2403f },
    { 1052.511f, -2577.188f, 174.2403f },
    { 1048.871f, -2577.961f, 174.2403f },
    { 1035.333f, -2573.693f, 174.2403f },
    { 1032.795f, -2570.971f, 174.2403f },
    { 1030.878f, -2567.781f, 174.2403f },
    { 1029.667f, -2564.263f, 174.2403f },
    { 1029.213f, -2560.569f, 174.2403f }
}};
struct Zone
{
    Point at;
    float radius = 0.0f;
};
struct Volleys
{
    Point mari;
    float reach = 0.0f;          // her combat reach, where each pulse starts
    std::vector<float> facings;  // each volley's
    std::vector<Point> sideSpots;
    std::vector<Point> triggers;  // the Bottom volley's, as the world has them
};
std::vector<Zone> HydroZones(Volleys const& v);
float Clearance(Point at, std::vector<Zone> const& zones);  // flat yards outside the nearest keep-out; infinite for none
struct StandSpot
{
    int offsetDegrees = 0;
    float distance = 0.0f;
};
std::vector<StandSpot> StandCandidates(float mariReach);
struct Stand
{
    int offsetDegrees = 0;
    float distance = 0.0f;
    Point at;
    float clear = 0.0f;
};
using Land = std::function<std::optional<Point>(Point flat)>;  // a candidate's landing; none without ground or her sight
std::optional<Stand> MariStand(Volleys const& v, float facing, Land const& land);
// Her pull lost: once it was seen, the fixture dead (fixture_died) or standing (mari_wiped); before it, mari_no_pull.
std::string_view MariLoss(bool pulled, bool fixtureAlive);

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
// Whether Intensity's own aura is on Strife is read this long after the first blow that landed (A25): without it no
// stack can rise.
inline constexpr uint64_t IntensityReadMs = 1000;
bool IntensityDue(std::optional<uint64_t> firstBlowMs, uint64_t nowMs);
// What stalled stacks mean (PM 2026-12-24, gate rule B). A blow that landed on Strife in his fight, and Intensity never
// on him, is the script failing: the line is written. Without such a blow, after he left his fight, or with Intensity
// seen, nothing was read, and the stimulus ends with that name.
struct IntensityWatch
{
    uint32_t blows = 0;
    std::optional<uint64_t> firstMs;
    bool seen = false;
    bool left = false;

    void Blow(bool landed, bool inFight, uint64_t nowMs);
    void Sample(bool on, bool inFight);
    std::optional<uint32_t> SinceFirstMs(uint64_t nowMs) const;
    std::string_view StallFailure() const;  // no_blow_landed, strife_left, stacks_stalled; empty: write the line
};
// (a) trial_not_started, stacks_stalled; (b) bounds_not_seen, no_figment
std::string_view S7Failure(S7Part part, bool started, bool missing);
// The trial's melee (stim-fix B). Strife and Peril cannot move, so the fixture is placed inside the core's melee range
// of the foe, MeleeInside short of its edge: Unit::GetMeleeRange, both standing, is max(the two combat reaches + 4/3,
// NOMINAL_MELEE_RANGE). GetNearPoint adds the foe's reach to what it is given (with no searcher size): MeleeNear. Both
// reaches are the world's (#716 review r1 M7): a player's is its scale times 1.5. A placement left out of range, or
// never reached (Arrival), is made again from the next MeleeAngle round the foe, up to MeleeTries placements, the ruled
// bound; then strife_out_of_reach, or melee_not_reached when the last was never reached.
inline constexpr float NominalMeleeRange = 5.0f;
inline constexpr float MeleeInside = 1.0f;
inline constexpr uint32_t MeleeTries = 3;
float MeleeRange(float fixtureReach, float foeReach);
float MeleeNear(float fixtureReach, float foeReach);
float MeleeAngle(float foeFacing, uint32_t placement);
std::string_view MeleeFailure(uint32_t placements, bool reached);

// A placement, Mari's stand or the trial's melee (#716 review r1 M5). A near teleport is accepted at once and done when
// it is acknowledged, so the fixture has arrived once a later tick finds it within ArriveYards (flat) of where it was
// sent, by ArriveWaitMs; after that it never came. The core moves the fixture as it sends the teleport, so the bound
// is really on the acknowledgement; the ArriveYards check is defence (#716 review r2 N1).
inline constexpr float ArriveYards = 1.0f;
inline constexpr uint64_t ArriveWaitMs = 5000;
enum class Arrival : uint8_t
{
    Arrived,
    Waiting,
    NotReached
};
Arrival ArrivalOf(Point target, Point at, uint64_t sentMs, uint64_t nowMs);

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
// The party joins the fixture in his room before the pull (A25): his door shuts at it, and a member left outside
// draws him past his leash. The fixture's spot is past the door and out of his aggro. A member is inside when it
// stands DoorInsideYards past the door's plane toward his home and within his leash of it.
inline constexpr Point ShaRoomSpot{ 904.80f, -2637.38f, 184.72f };
inline constexpr float ShaLeashYards = 53.0f;  // ShaOfDoubt.cpp's EvadeRange
inline constexpr float DoorInsideYards = 2.0f;
bool InsideRoom(Point at, Point door, Point home);
std::string_view RoomFailure(uint32_t outside, bool doorShut);  // party_outside_room, sha_door_open
// second_bounds_not_seen, kill_late (the second Bounds came first), party_lost (a second death before the reading)
std::string_view FigmentsFailure(bool secondBoundsSeen, bool killInTime, bool partyLost);
// Which Bounds of Reality a figment is of. The cast's start is heard before its figments are first seen, as the spell is
// channeled (DojoTjsRun.h, Prepared); its aura comes an update later, and without it there was no Bounds.
class BoundsFigments
{
public:
    void Cast(uint32_t living);   // a Bounds' cast starts, with the living then: figments not seen before are its own
    void Up();                    // its aura is on him
    void Figment(uint64_t guid);  // a living figment, each time it is seen
    uint32_t Count() const { return count; }
    uint32_t Living() const { return livingAtCast; }
    uint32_t Made() const { return made; }

private:
    uint32_t count = 0;
    uint32_t livingAtCast = 0;
    uint32_t made = 0;
    std::set<uint64_t> seen;
};
// S5's first Bounds (A30, G7-S5): all its figments die but one, it has to hold, the last one dies, and he has to come
// back and fight. The clock is the stimulus's own. Settled once there is a line to write; a Bounds that ends or holds
// against the rule settles too, for that is the Sha's fault and never "no data".
inline constexpr uint64_t BoundsKillMs = 2000;    // from the aura to the death of all but one
inline constexpr uint64_t BoundsHoldMs = 1000;    // and on to the last one's
inline constexpr uint64_t BoundsBackMs = 10000;   // the longest wait for his return
inline constexpr uint64_t BoundsFightMs = 10000;  // and for his first blow or cast on a member; none by then stays empty
inline constexpr uint64_t BoundsSoonMs = 1000;    // the judge's bar for his return
// Why it ended, as its line names it. None while it still holds.
enum class BoundsReason
{
    Figments,  // its last figment died
    Expired,   // its aura ran out by itself
    Reset,     // he left the fight
    Early      // neither of the two was heard, and a figment of it lived, or it never made one
};
std::string_view ReasonName(std::optional<BoundsReason> reason);  // na without one
// What one tick of the stimulus shows of it: the state now, and what was heard since the last tick.
struct BoundsSeen
{
    bool auraUp = false;
    uint32_t figmentsAlive = 0;
    uint32_t figmentsMade = 0;
    bool evaded = false;
    bool expired = false;  // the aura, by itself
    bool fought = false;   // a blow of his at a member, or a cast
    bool lost = false;     // a member is dead
};
class BoundsEnd
{
public:
    enum class Step
    {
        None,
        KillAllButOne,
        KillLast
    };
    Step Next(uint64_t nowMs, BoundsSeen const& seen);  // each tick from the aura on, and right after the last kill
    bool Settled() const { return state == State::Settled; }
    bool Gone() const { return state == State::Gone; }  // its figments died by another hand: nothing to read
    bool Held() const { return held; }  // up as long as a figment of it lived
    std::optional<uint32_t> BackMs() const { return backMs; }
    std::optional<uint32_t> FightsMs() const { return fightsMs; }
    std::optional<BoundsReason> Reason() const { return reason; }

private:
    enum class State
    {
        Waiting,
        All,
        One,
        Last,
        Back,
        Settled,
        Gone
    };
    State state = State::Waiting;
    uint64_t since = 0;
    bool held = false;
    bool otherHand = false;  // its figments died, and not by the stimulus
    std::optional<uint32_t> backMs, fightsMs;
    std::optional<BoundsReason> reason;
};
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
// Where a player who takes Dalaran's teleport lands: the party's way to the portal starts here.
inline constexpr Point DalaranLanding{ 5804.15f, 624.77f, 647.77f };
inline constexpr uint64_t BotsWatchMs = ElevatorWatchMs;
inline constexpr float StayYards = 1.0f;
bool StayedPut(Point from, Point now);
// The spot `yards` along a path (its points in order), or its end when it is shorter, with the yards walked to it and
// the straight distance from the path's start; none for a path of fewer than two points.
struct PathSpot
{
    Point at;
    float walked = 0.0f;
    float straight = 0.0f;
};
std::optional<PathSpot> AlongPath(std::vector<Point> const& path, float yards);
// trigger_missing (a trigger row absent from the world database), no_party. A portal that moves nobody is the reading
// failing: its line says arrived=0.
std::string_view EntranceFailure(bool triggersFound, uint32_t members);
}  // namespace Dojo::TjsStim

#endif
