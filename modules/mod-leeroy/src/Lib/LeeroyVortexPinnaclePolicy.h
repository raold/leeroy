// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#ifndef MOD_LEEROY_VORTEX_PINNACLE_POLICY_H
#define MOD_LEEROY_VORTEX_PINNACLE_POLICY_H

#include <array>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

// The Vortex Pinnacle's rules that need no game objects, so the unit tests can check them: its three islands and the
// fall catch, the slipstreams, the trash groups, the Howling Gale's cycle, Altairus's Lightning Blast and the save.
namespace Leeroy::VortexPinnacle
{
// One line for each pull, wipe and kill: ids, counts and times only.
std::string EncounterLine(std::string_view boss, std::string_view event, std::uint32_t ms, unsigned alive,
    unsigned deaths);

// The three islands, each its own navmesh component (finding 2): A holds the entrance and Ertan, B Altairus, C Asaad.
enum class Island : std::uint8_t
{
    Entrance,
    Altairus,
    Asaad
};

// "A", "B" or "C", for the logs.
char IslandLetter(Island island);

struct Point
{
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;
    float o = 0.0f;
};

// One corner of an island's xy hull.
struct IslandHull
{
    float x = 0.0f;
    float y = 0.0f;
};

// The core's EncounterState, value for value (the instance asserts it).
enum class Encounter : std::uint8_t
{
    NotStarted = 0,
    InProgress = 1,
    Fail = 2,
    Done = 3,
    Special = 4,
    ToBeDecided = 5
};

// Which bosses are dead: all the rules about legs and catches ask only that.
struct BossStates
{
    bool ertanDone = false;
    bool altairusDone = false;
    bool asaadDone = false;
};

inline constexpr std::size_t BossCount = 3;
using Encounters = std::array<Encounter, BossCount>;

BossStates DoneOf(Encounters const& states);

// The island a catch box lies under, by its trigger id; nothing for any other trigger.
std::optional<Island> IslandOfCatchTrigger(std::uint32_t trigger);
// The island whose catch box holds the point, by AzerothCore's box rule (Position::IsWithinBox: the point turned by
// 2 pi less the box's yaw, then each half-extent); nothing outside every box.
std::optional<Island> IslandOfCatchBox(float x, float y, float z);
// The island whose xy hull holds the point (counter-clockwise, its edges included); nothing off every island.
std::optional<Island> IslandOfGround(float x, float y);

// Where a catch sends a member: the box's island, else the island the member last stood on, else the entrance (the
// caller logs vp_catch_noisland). Never the nearest anchor (r1 C3).
Island CatchIsland(std::optional<Island> box, std::optional<Island> lastGrounded);
// Each island's catch spot (Q5): A at CPP's 89526, B at landing L1, C at landing L2.
Point CatchSpot(Island island);
// The island a catch lands on: its own once its leg is live (A always, B once Ertan is dead, C once Altairus is),
// else the entrance, so no catch puts a member on an island before its leg (r2 M-N1).
Island LandingIsland(Island island, BossStates const& states);
Point CatchLanding(Island island, BossStates const& states);

// The core's height when it finds no floor (Map.h's INVALID_HEIGHT); anything at or below it is no floor.
inline constexpr float InvalidHeight = -100000.0f;

// What the instance's poll reads of a member. stillMs is the time since the poll last saw the position move more than
// 0.1 yd in x, y or z (r1 M9).
struct HangRead
{
    float z = 0.0f;
    float groundZ = 0.0f;
    std::uint32_t stillMs = 0;
    bool flying = false;
    bool teleporting = false;
    bool alive = true;
    bool splineActive = false;
    bool gm = false;
};

// How far a position may move between two polls and still count as standing still.
inline constexpr float StillWithin = 0.1f;
// A member this close above the floor stands on it: the poll records the island under them.
inline constexpr float GroundedWithin = 2.0f;

// A member left hanging over the void: alive, not flying, not being teleported, no spline running, not a GM, still for
// 2 s, and 10 yd or more above the floor, or over none.
bool HangingOverTheVoid(HangRead const& read);

// What Altairus's Safe Area script reads as a member loses the aura. targetWithinSafeArea is the aura's own measure,
// IsWithinDistInMap(stalker, radius) with its defaults (r2 M-N3). msSinceCaught is the time since the instance last
// caught the member (the maximum for never).
struct BlastRead
{
    bool removeModeDefault = false;
    bool altairusInCombat = false;
    bool altairusEvading = false;
    bool stalkerAlive = false;
    bool targetAlive = false;
    bool targetTeleporting = false;
    bool targetWithinSafeArea = false;
    std::uint32_t msSinceCaught = std::numeric_limits<std::uint32_t>::max();
};

// A caught member is spared the blast for this long.
inline constexpr std::uint32_t CaughtSparesMs = 2000;

// Lightning Blast only on walking out of Safe Area (decision 14).
bool LightningBlastOnRemoval(BlastRead const& read);

// Where the instance moves a member who comes in on an island whose leg is not live: the arrival; nothing otherwise
// (r1 I2).
std::optional<Point> RelocateOnEnter(std::optional<Island> island, BossStates const& states);
// Where a slipstream trigger's teleport row lands, once its boss is dead; nothing before, and for any other trigger.
std::optional<Point> SlipstreamArrival(std::uint32_t trigger, BossStates const& states);

// The trash group of a boss (its index 0-2); 0 for any other.
std::uint32_t TrashGroup(std::uint32_t boss);
// A trash group spawns until its boss is dead (decision 5).
bool TrashGroupSpawns(Encounter state);

// The Howling Gale's cycle (CPP's counter): a hit quiets it for 20 ticks, then 10 weak ones, then strong again. A hit
// within 10 s of the last one it took is ignored, as spell_proc's cooldown does (r1 I6). A phase nobody has published
// reads as Strong.
enum class GalePhase : std::uint8_t
{
    Quiet,
    Weak,
    Strong
};

struct GaleCounter
{
    std::uint8_t quietTicks = 0;
    std::uint8_t weakTicks = 0;
    std::optional<std::uint32_t> lastHitMs;
};

inline constexpr std::uint8_t GaleQuietTicks = 20;
inline constexpr std::uint8_t GaleWeakTicks = 10;
inline constexpr std::uint32_t GaleHitCooldownMs = 10000;

// One periodic tick: the phase it acts in.
GalePhase GaleTick(GaleCounter& counter);
void GaleHit(GaleCounter& counter, std::uint32_t nowMs);

// What a boss leaves on players, taken off everyone as its fight ends however it ends: Altairus's Upwind and Downwind
// (CPP's DoRemoveAurasDueToSpellOnPlayers). Never Safe Area 88350, which the stalker's own area aura manages
// (decision 14). Nothing for any other boss.
std::vector<std::uint32_t> const& PlayerAuras(std::uint32_t boss);

// Altairus's Upwind/Downwind split (CPP's spell_altairus_upwind_of_altairus): a member facing within a quarter turn of
// Altairus's own facing stands downwind. The facings are compared on the circle, so 0.1 and 6.2 face the same way
// (r1 M4).
bool Downwind(float altairusFacing, float memberFacing);

// The instance's save, as the core writes and reads it (InstanceScript::GetSaveData and Load): each header character
// and a space, then each boss's state and a space. CPP's golden-orb count is dropped. Loading leaves a fight in
// progress, lost or special as not started, and a number past the core's states as undecided; a wrong header loads
// nothing.
inline constexpr char const* SaveHeader = "VP";
std::string SaveString(Encounters const& states);
std::optional<Encounters> LoadString(std::string_view text);
// The core's save as InstanceScript::Load would read it, or nothing for one it would misread: the header and three
// states, each loaded as the core loads it. The instance refuses what this refuses before the core reads it.
std::optional<Encounters> ParseSave(std::string_view text);
}

#endif
