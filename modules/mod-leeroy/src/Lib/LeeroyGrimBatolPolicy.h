// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#ifndef MOD_LEEROY_GRIM_BATOL_POLICY_H
#define MOD_LEEROY_GRIM_BATOL_POLICY_H

#include <array>
#include <chrono>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <vector>

// Grim Batol's rules that need no game objects, so the unit tests can check them: the catch (decision 3), the eggs, the
// save, Drahga and Valiona's phase Two (decision 5) and Throngus's impale (decision 6).
namespace Leeroy::GrimBatol
{
// The core's encounter states (InstanceScript.h). Inside this namespace the name hides the core's ::EncounterState, so
// the instance's overrides spell that one ::EncounterState.
enum class EncounterState : std::uint8_t
{
    NotStarted = 0,
    InProgress = 1,
    Fail = 2,
    Done = 3,
    Special = 4
};

struct Point
{
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;

    bool operator==(Point const&) const = default;
};

// The six catch regions (decision 3): the five TDB zones by their trigger's id, and the east drop under Drahga's
// platform (r1 I1), which has no trigger.
inline constexpr std::uint32_t RegionTrench6023 = 6023;
inline constexpr std::uint32_t RegionTrench6024 = 6024;
inline constexpr std::uint32_t RegionTrench6025 = 6025;
inline constexpr std::uint32_t RegionTrench6026 = 6026;
inline constexpr std::uint32_t RegionDrakeLedge = 6676;
inline constexpr std::uint32_t RegionEastDrop = 1;

// The region a catch trigger (at_gb_catch_fall) lands its player in; none for any other trigger, the exit 6177
// included.
std::optional<std::uint32_t> CatchRegionOfTrigger(std::uint32_t trigger);

// Where a region lands its fallers: finding 3's provisional points until Task 2 snaps each onto the main component. A
// region none of the six gives the zero point.
Point Landing(std::uint32_t region);

// A catch or island shape (finding 3): an oriented box (centre, half its length on its local x, half its width on its
// local y, its yaw) or a vertical cylinder (centre, radius), each between two heights, both ends inside.
enum class ShapeKind : std::uint8_t
{
    Box,
    Cylinder
};

struct Shape
{
    ShapeKind kind = ShapeKind::Box;
    float x = 0.0f;
    float y = 0.0f;
    float halfLength = 0.0f;
    float halfWidth = 0.0f;
    float yaw = 0.0f;
    float radius = 0.0f;
    float zLow = 0.0f;
    float zHigh = 0.0f;
};

constexpr Shape OrientedBox(float x, float y, float halfLength, float halfWidth, float yaw, float zLow, float zHigh)
{
    Shape shape;
    shape.kind = ShapeKind::Box;
    shape.x = x;
    shape.y = y;
    shape.halfLength = halfLength;
    shape.halfWidth = halfWidth;
    shape.yaw = yaw;
    shape.zLow = zLow;
    shape.zHigh = zHigh;
    return shape;
}

constexpr Shape VerticalCylinder(float x, float y, float radius, float zLow, float zHigh)
{
    Shape shape;
    shape.kind = ShapeKind::Cylinder;
    shape.x = x;
    shape.y = y;
    shape.radius = radius;
    shape.zLow = zLow;
    shape.zHigh = zHigh;
    return shape;
}

// Whether a point is inside a shape: within its z band, and for a box by AzerothCore's rule (Position::IsWithinBox:
// the point turned by 2 pi - yaw into the box's frame, its length on local x, its width on local y).
bool Inside(Shape const& shape, float x, float y, float z);

// One of a region's hand-placed shapes (r2 N-I2, Q10).
struct RegionShape
{
    std::uint32_t region = 0;
    Shape shape;
};

// A listed island (r2 N-I2; freeze condition 2): a raised off-component spot, no pit. One within knockback reach of a
// fight carries the region it catches into; one out of reach carries none and catches nothing.
struct Island
{
    Shape shape;
    std::optional<std::uint32_t> region;
};

// Grim Batol's own shapes and islands: Task 2 places them on the converted mmaps; empty until then.
inline constexpr std::array<RegionShape, 0> CatchShapes{};
inline constexpr std::array<Island, 0> Islands{};

struct CatchTables
{
    std::span<RegionShape const> shapes;
    std::span<Island const> islands;
};

// The two tables above.
CatchTables MapTables();

// The region a point is in (r1 C1; r2 N-I2): inside one of a region's shapes, else on an island within reach; the first
// match in table order; none outside them all.
std::optional<std::uint32_t> CatchRegionOfPoint(CatchTables const& tables, float x, float y, float z);
std::optional<std::uint32_t> CatchRegionOfPoint(float x, float y, float z);

// Whether a point is on a listed island, within reach or not (freeze condition 2).
bool OnListedIsland(CatchTables const& tables, float x, float y, float z);
bool OnListedIsland(float x, float y, float z);

// The core's INVALID_HEIGHT (GridTerrainData.h), the bound its own height checks use: a ground height at or below it is
// none. Map::GetHeight hands back VMAP_INVALID_HEIGHT_VALUE (IVMapMgr.h) when it finds no ground at all.
inline constexpr float InvalidHeight = -100000.0f;
inline constexpr float InvalidHeightValue = -200000.0f;

// The hang rule's numbers (VP's; r1 I8, M6): still for 2 s, 10 yd or more over the ground; a move of more than 0.1 yd
// in x, y or z is no stillness; within 2 yd of the ground is grounded.
inline constexpr std::uint32_t HangStillMs = 2000;
inline constexpr float HangHeight = 10.0f;
inline constexpr float StillMove = 0.1f;
inline constexpr float GroundedHeight = 2.0f;

// Alive or an unreleased body; never a ghost (r2 N-M1) or a GM.
bool Catchable(bool alive, bool ghost, bool gm);

struct HangRead { float z, groundZ; std::uint32_t stillMs; bool flying, teleporting, catchable, splineActive, gm; };

// A member hanging over the void: catchable, not flying, not teleporting, no spline running, not a GM, still for 2 s,
// and 10 yd or more over the ground or over none.
bool HangingOverTheVoid(HangRead const& read);

// A member's stillMs as the poll sees it: a move of more than 0.1 yd in x, y or z from where the clock last started
// starts it again.
class StillClock
{
public:
    // The member's place at this poll, `elapsedMs` after the last one; returns stillMs.
    std::uint32_t Seen(float x, float y, float z, std::uint32_t elapsedMs);

private:
    std::optional<Point> _from;
    std::uint32_t _stillMs = 0;
};

// A member's last grounded spot (r2's builder question 1; freeze condition 2), where a hang sends it back: the poll
// keeps a spot only within 2 yd of the ground, inside no catch shape and on no listed island.
class LastGrounded
{
public:
    void Seen(CatchTables const& tables, float x, float y, float z, float groundZ);
    void Seen(float x, float y, float z, float groundZ);
    // None until the poll has seen the member grounded.
    std::optional<Point> Spot() const;

private:
    std::optional<Point> _spot;
};

// The six regions, in Landing's order.
inline constexpr std::array<std::uint32_t, 6> Regions{ RegionTrench6023, RegionTrench6024, RegionTrench6025,
                                                       RegionTrench6026, RegionDrakeLedge, RegionEastDrop };

// Where a hang sends a member (PM ruling 2026-12-24): its last grounded spot; with none yet (it arrived hanging, or
// after a restart), the landing of the catch region the point is in, else the landing nearest it across the floor
// (2D, as the reach rule). Never nowhere.
Point HangTarget(CatchTables const& tables, std::optional<Point> lastGrounded, float x, float y, float z);
Point HangTarget(std::optional<Point> lastGrounded, float x, float y, float z);

// The eggs (decision 8): Erudax's FAIL sends them away for 30 s, his DONE for a week, and while they stay down any egg
// created again goes the same way.
inline constexpr std::chrono::seconds EggFailRespawn{30};
inline constexpr std::chrono::seconds EggDoneRespawn = std::chrono::hours(24 * 7);

bool EggStaysDown(EncounterState erudax);
// 0 for the states that send no egg away.
std::chrono::seconds EggDespawnRespawn(EncounterState erudax);

// Eggs created again while they stay down, by spawn id: queued in OnCreatureCreate and despawned on the instance's next
// Update, never inside AddToMap (r1 M8).
class EggQueue
{
public:
    void Created(std::uint32_t spawnId, EncounterState erudax);
    // Every egg queued since the last call, each once.
    std::vector<std::uint32_t> Due();

private:
    std::vector<std::uint32_t> _queued;
};

// The four bosses by their DATA ids (CPP's DATA_GENERAL_UMBRISS 0 to DATA_ERUDAX 3).
inline constexpr std::size_t BossCount = 4;
inline constexpr std::size_t UmbrissAt = 0;
inline constexpr std::size_t ThrongusAt = 1;
inline constexpr std::size_t DrahgaAt = 2;
inline constexpr std::size_t ErudaxAt = 3;
using BossStates = std::array<EncounterState, BossCount>;

// The save as the core writes it (InstanceScript::GetSaveData): each header letter, then each boss's state, each
// followed by a space. The header and the four bosses are all the instance declares; the drake state is not saved
// (decision 2).
inline constexpr char const* SaveHeader = "GB";
std::string SaveString(BossStates const& states);
// The save read back as the core reads it (InstanceScript::Load): a header that differs, fewer than four states or a
// state that is no number loads nothing (PM ruling 2026-12-24), so a corrupt row is refused, never half reset; a boss
// caught in progress, failing or special loads as not started, so a restart inside Drahga's phase Two brings him back
// fresh. Not "LoadString": windows.h defines that as a macro, and the Lib's own files never include windows.h.
std::optional<BossStates> LoadBossStates(std::string_view saved);

// Erudax: a Faceless Corruptor is summoned only while he is engaged.
bool SummonCorruptor(EncounterState erudax);

// Drahga and Valiona (decision 5; Task 6's table).
enum class Phase : std::uint8_t
{
    One = 1,
    Two = 2,
    Three = 3
};

// Drahga is NOT_SELECTABLE exactly in phase Two, from Valiona's summon to her flee.
bool DrahgaSelectable(Phase phase);

// The edge that armed Drahga's casts in phase Two (PM ruling 2026-12-24): her landing, her flee or her loss. The script
// schedules them once and logs `gb_drahga casts_on=<name>`.
enum class CastsEdge : std::uint8_t
{
    Land,
    Flee,
    Lost
};

std::string_view CastsEdgeName(CastsEdge edge);

// One unit's part of a step; an empty field leaves that flag as it is.
struct UnitChange
{
    std::optional<bool> attackable;  // UNIT_FLAG_NON_ATTACKABLE off (true) or on (false)
    std::optional<bool> selectable;  // UNIT_FLAG_NOT_SELECTABLE off (true) or on (false)
    std::optional<bool> aggressive;  // REACT_AGGRESSIVE (true) or REACT_PASSIVE (false)
    std::optional<bool> events;      // its fight's casts scheduled (true) or stopped (false)
    bool stopAttackers = false;      // its own AttackStop, RemoveAllAttackers, AttackStop on each pet at it (r1 I4)
    bool dropPlayerAuras = false;    // every aura a player cast on it goes, so no tick lands while it is out
    bool zonePull = false;           // DoZoneInCombat
};

// One step of phase Two: everything it does to both units, on the same tick.
struct Step
{
    std::optional<Phase> phase;              // Drahga's phase after it
    UnitChange drahga;
    UnitChange valiona;
    bool summonValiona = false;
    bool teleportToLanding = false;          // her spline stopped, NearTeleportTo(LandingPos)
    std::optional<bool> twilightProtection;  // 76303 on Drahga
    std::optional<bool> follow;              // Drahga follows her at 0 yd
    std::optional<bool> pulse;               // her 5 s zone pull (X-C2 (a))
    std::optional<bool> landed;              // her gravity on and hover off (true), or flying (false)
    std::optional<bool> posOne;              // her Pos1 steps have run
    std::optional<CastsEdge> castsEdge;      // the edge this step is, when it turns Drahga's casts on
};

// His 30%: Valiona summoned as CPP does (NON_ATTACKABLE, passive, hovering) and Drahga NOT_SELECTABLE and passive, his
// casts stopped, every attacker stopped (r1 I4), every player aura gone, Twilight Protection on.
Step PhaseTwoEdge();
// Her first intro point (CPP's steps): attackable, a zone pull, her pulse on.
Step PosOneSteps();
// Her landing (CPP's steps): aggressive, a zone pull, her casts, Drahga's casts, Drahga following.
Step LandingSteps();
// No landing 76 s after his arrival (r1 C2): moved to her landing, every Pos1 step not yet run, every landing step.
Step ForcedLandingSteps(bool posOneRun);
// Her 20%: she turns NOT_SELECTABLE and passive, loses her attackers, her player auras and her pulse, and takes off; on
// the same tick Drahga is selectable and aggressive where she stood, with his casts, without Twilight Protection.
Step FleeEdge();
// She is gone without fleeing: Drahga enters phase Three as at her flee.
Step LostEdge();

// The flags the steps move, to follow a run of them.
struct UnitState
{
    bool attackable = true;
    bool selectable = true;
    bool aggressive = true;
    bool events = true;

    bool operator==(UnitState const&) const = default;
};

struct PairState
{
    Phase phase = Phase::One;
    UnitState drahga;
    UnitState valiona{ false, true, false, false };
    bool valionaSummoned = false;
    bool twilightProtection = false;
    bool follow = false;
    bool pulse = false;
    bool landed = false;
    bool posOne = false;

    bool operator==(PairState const&) const = default;
};

void Apply(PairState& state, Step const& step);

// The edge whose step schedules Drahga's casts: only one that turns them on while they are off, so each phase Two
// schedules them exactly once, whichever of her landing, her flee or her loss comes first.
std::optional<CastsEdge> DrahgaCastsOn(PairState const& before, Step const& step);

// What can happen in phase Two. Evade is an evade that reaches Drahga's: his own, or hers when her rule did not hold
// her.
enum class PhaseTwoEvent : std::uint8_t
{
    ArrivedAtBorder,
    MovedToBorder,
    ReachedPosOne,
    Landed,
    ForcedLanding,
    Pulse,
    EvadeHeld,
    Evade,
    Flee,
    Gone
};

enum class PhaseTwoOutcome : std::uint8_t
{
    Stays,
    PhaseThree,
    EncounterFail
};

// Every way out of phase Two is her flee, her loss (phase Three) or an evade (the encounter FAILs).
PhaseTwoOutcome PhaseTwoExit(PhaseTwoEvent event);

// Drahga's update in phase Two with no Valiona in the world: she is gone.
bool ValionaLost(Phase phase, bool valionaInWorld);

// The fail-safes' clocks (r1 I2): his walk from the summon, her landing from his arrival at the border. The intro is
// CPP's 5 s boarding delay, 142.8 yd at 4.5 yd/s and 17.6 yd at 17.5 yd/s.
inline constexpr std::chrono::milliseconds WalkFailSafe{15000};
inline constexpr std::chrono::milliseconds IntroTime{37700};
inline constexpr std::chrono::milliseconds ForcedLandingAfter{76000};

bool WalkFailSafeDue(bool arrived, std::chrono::milliseconds sinceSummon);
bool ForcedLandingDue(bool landed, std::chrono::milliseconds sinceArrival);

// Her pulse and her pull's reach (X-C2; DoZoneInCombat's default).
inline constexpr std::chrono::milliseconds PulseEvery{5000};
inline constexpr float PullReach = 250.0f;

// The core's evade reasons (CreatureAI::EvadeReason).
enum class EvadeReason : std::uint8_t
{
    NoHostiles = 0,
    Boundary = 1,
    SequenceBreak = 2,
    NoPath = 3,
    Other = 4
};

// What her EnterEvadeMode reads (X-C2 (b); r2 N-I1). `why` is carried only so the tests can show it is never read.
struct ValionaEvadeRead
{
    EvadeReason why = EvadeReason::Other;
    bool threatListEmpty = false;
    bool livingMemberInReach = false;  // a living player of the map within PullReach
};

// Her threat list empty with a living member in reach: she zone-pulls before anything else.
bool ValionaEvadePullsFirst(ValionaEvadeRead const& read);
// She stays only if that pull put anyone on her threat list; otherwise her evade is Drahga's and the encounter FAILs.
bool ValionaEvadeHeld(ValionaEvadeRead const& read, bool pullEngaged);

// A hit in DamageTaken: the damage that lands, and whether it crosses the unit's edge (his 30% in phase One, her 20%
// before her flee), judged before the clamp as CPP does (Unit::HealthBelowPctDamaged). Drahga's clamp (damage stops at
// 1 health) holds outside phase Three; Valiona's always (r1 M10).
inline constexpr std::uint32_t DrahgaPhaseTwoPct = 30;
inline constexpr std::uint32_t ValionaFleePct = 20;

struct Hit
{
    std::uint32_t damage = 0;
    bool edge = false;
};

Hit DrahgaHit(Phase phase, std::uint32_t health, std::uint32_t maxHealth, std::uint32_t damage);
Hit ValionaHit(bool fled, std::uint32_t health, std::uint32_t maxHealth, std::uint32_t damage);

// Throngus's Impaling Slam (decision 6): the victim's stun is bound to 75056's aura. Its hooks stun and release, and
// his every update while the aura is up stuns again (r1 M11; r2 N-M4), since another stun aura's removal clears the
// state once no stun aura remains (Unit.cpp:14185-14189), and 75056 carries none.
inline constexpr std::uint32_t ImpalingSlamAura = 75056;

enum class ImpaleMoment : std::uint8_t
{
    AuraApplied,
    AuraRemoved,
    ThrongusUpdate
};

// SetControlled(true or false, UNIT_STATE_STUNNED) on the victim, or nothing.
enum class StunCall : std::uint8_t
{
    None,
    Stun,
    Release
};

StunCall ImpaleStun(ImpaleMoment moment, bool impaleUp);
}

#endif
