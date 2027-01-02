// Patch 0121: no move takes a bot down through the floor. MoveTo with its search and its door, Move, MoveAway, "flee",
// the way to a place in the formation, Karathress' drop to the ground, the engine's DoNextAction and MeshTile::IsAt come
// from the applied module; the bot, the map with its holes and its mesh, the core's path generator, the queue and the
// clock are game boundaries.
//
// 2026-12-31, Rom'ogg, seed 37: a damage dealer stepped back from an enemy, 5yd, to a spot over a gap in the floor. The
// core's collision check called it valid and gave it the height of the terrain 680yd below, so there was nothing left
// to compare with the height asked for, and an exact waypoint never reaches the search of patch 0120.
#include <algorithm>
#include <cfloat>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <ctime>
#include <functional>
#include <iostream>
#include <list>
#include <stdexcept>
#include <string>
#include <vector>

#include "NoFloorMesh.h"

using std::abs;
using uint8 = std::uint8_t;
using uint32 = std::uint32_t;

namespace
{
void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "no floor door regression: " << what << "\n";
    throw std::runtime_error(what);
}
}  // namespace

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif
#define INVALID_HEIGHT -100000.0f
#define MAX_FALL_DISTANCE 250000.0f
constexpr uint32 IN_MILLISECONDS = 1000;
constexpr uint32 SSC_MAP_ID = 548;
constexpr float CARIBDIS_CYCLONE_DROP_HEIGHT = 1.0f;
constexpr float FLOOR = 191.0f;
constexpr float TERRAIN = -489.0f;

enum PathType
{
    PATHFIND_NORMAL = 0x01,
    PATHFIND_SHORTCUT = 0x02,
    PATHFIND_INCOMPLETE = 0x04,
    PATHFIND_NOPATH = 0x08,
    PATHFIND_NOT_USING_PATH = 0x10
};
enum class MovementPriority
{
    MOVEMENT_IDLE,
    MOVEMENT_WANDER,
    MOVEMENT_NORMAL,
    MOVEMENT_COMBAT,
    MOVEMENT_FORCED
};
enum StandState
{
    UNIT_STAND_STATE_STAND
};
enum MoveType
{
    MOVE_RUN,
    MOVE_RUN_BACK
};
enum MotionSlot
{
    MOTION_SLOT_CONTROLLED
};
enum MotionType
{
    IDLE_MOTION_TYPE,
    EFFECT_MOTION_TYPE
};
namespace G3D
{
struct Vector3
{
    float x;
    float y;
    float z;
};
}  // namespace G3D
namespace Movement
{
using PointsArray = std::vector<G3D::Vector3>;
}

// The room: one floor with the mesh on it, and whatever a test takes out of it.
std::function<bool(float, float)> hole;      // no floor and no mesh
std::function<bool(float, float)> platform;  // a floor without the mesh, at platformZ: a lift, a ship's deck
float platformZ = 0.0f;
bool inWater = false;  // the bottom of every hole
int pathsBuilt = 0;

struct Player;
struct Map : MeshedMap
{
    bool CheckCollisionAndGetValidCoords(Player const*, float, float, float, float& x, float& y, float& z,
                                         bool = true) const
    {
        // As the core does over a hole: "valid", with the height of the next ground below.
        z = platform(x, y) ? platformZ : hole(x, y) ? TERRAIN : FLOOR;
        return true;
    }
    bool IsInWater(uint32, float, float, float z, float) const { return inWater && z < FLOOR - 10.0f; }
};

struct WorldLocation
{
    float x;
    float y;
    float z;
    uint32 GetMapId() const { return 645; }
    float GetPositionX() const { return x; }
    float GetPositionY() const { return y; }
    float GetPositionZ() const { return z; }
    void Relocate(float toX, float toY, float toZ)
    {
        x = toX;
        y = toY;
        z = toZ;
    }
};
struct Vehicle;
struct Unit
{
    float x = 0.0f;
    float y = 0.0f;
    float z = FLOOR;
    uint32 GetMapId() const { return 645; }
    float GetPositionX() const { return x; }
    float GetPositionY() const { return y; }
    float GetPositionZ() const { return z; }
    WorldLocation GetWorldLocation() const { return { x, y, z }; }
    float GetAngle(Unit const* to) const { return std::atan2(to->y - y, to->x - x); }
    float GetExactDist2d(float toX, float toY) const { return std::hypot(toX - x, toY - y); }
    float GetExactDist2d(Unit const* to) const { return GetExactDist2d(to->x, to->y); }
    float GetExactDist(float toX, float toY, float toZ) const { return std::hypot(GetExactDist2d(toX, toY), toZ - z); }
    float GetSpeed(MoveType type) const { return type == MOVE_RUN ? 7.0f : 4.5f; }
    bool CanFly() const { return false; }
};
struct VehicleSeatEntry
{
    bool CanControl() const { return true; }
};
struct Vehicle
{
    VehicleSeatEntry seat;
    Unit base;
    VehicleSeatEntry const* GetSeatForPassenger(Unit const*) { return &seat; }
    Unit* GetBase() { return &base; }
};
struct MotionMaster
{
    MotionType GetMotionSlotType(MotionSlot) const { return IDLE_MOTION_TYPE; }
    void Clear() {}
};
struct Spline
{
    bool Finalized() const { return true; }
};
struct Guid
{
    uint32 GetCounter() const { return 11; }
};
struct Player : Unit
{
    Map map;
    MotionMaster motion;
    Spline spline;
    Spline* movespline = &spline;
    Vehicle* vehicle = nullptr;
    bool flying = false;
    bool swimming = false;
    Map* GetMap() { return &map; }
    MotionMaster* GetMotionMaster() { return &motion; }
    Vehicle* GetVehicle() { return vehicle; }
    float GetMapHeight(float atX, float atY, float from, bool = true, float = 50.0f) const
    {
        float const top = platform(atX, atY) ? platformZ : hole(atX, atY) ? TERRAIN : FLOOR;
        return top <= from + 2.0f ? top : TERRAIN;
    }
    float GetMapWaterOrGroundLevel(float atX, float atY, float from) const { return GetMapHeight(atX, atY, from); }
    uint32 GetPhaseMask() const { return 1; }
    float GetCollisionHeight() const { return 2.0f; }
    bool IsFlying() const { return flying; }
    bool isSwimming() const { return swimming; }
    bool InBattleground() const { return false; }
    bool IsSitState() const { return false; }
    void SetStandState(StandState) {}
    void StopMoving() {}
    float GetOrientation() const { return 0.0f; }
    Guid GetGUID() const { return Guid(); }
};

class PathGenerator
{
public:
    explicit PathGenerator(Player* owner) : _owner(owner) {}
    bool CalculatePath(float x, float y, float z) { return CalculatePath(_owner->x, _owner->y, _owner->z, x, y, z); }
    bool CalculatePath(float fromX, float fromY, float fromZ, float x, float y, float z, bool = false)
    {
        ++pathsBuilt;
        bool const mesh = mapHasMesh && Meshed(fromX, fromY, fromZ) && Meshed(x, y, z);
        _type = mesh ? PATHFIND_NORMAL : PathType(PATHFIND_NORMAL | PATHFIND_NOT_USING_PATH);
        _length = std::hypot(std::hypot(x - fromX, y - fromY), z - fromZ);
        return true;
    }
    Movement::PointsArray GetPath() const { return {}; }
    float getPathLength() const { return _length; }
    PathType GetPathType() const { return _type; }

private:
    // The core looks for the mesh up to 50yd above and below a point, and for nothing where a tile is missing.
    static bool Meshed(float x, float y, float z)
    {
        return HasTile(x, y) && !hole(x, y) && !platform(x, y) && std::fabs(z - FLOOR) <= 50.0f;
    }
    Player* _owner;
    PathType _type = PATHFIND_NOPATH;
    float _length = 0.0f;
};

struct LastMovement
{
    uint32 noFloorSpotSaidMs = 0;
    uint32 noFloorDropSaidMs = 0;
    int set = 0;
    void Set(uint32, float, float, float, float, float, MovementPriority) { ++set; }
};
LastMovement lastMovement;
Unit* currentTarget = nullptr;
template <class T>
T ValueOf(std::string const& name);
template <>
LastMovement& ValueOf<LastMovement&>(std::string const& name)
{
    check(name == "last movement", "a value the test doesn't know");
    return lastMovement;
}
template <>
Unit* ValueOf<Unit*>(std::string const& name)
{
    check(name == "current target", "a unit the test doesn't know");
    return currentTarget;
}
#define AI_VALUE(type, name) ValueOf<type>(name)

uint32 getMSTime() { return 1; }
uint32 getMSTimeDiff(uint32 from, uint32 to) { return to - from; }

std::vector<std::string> said;  // the action and the door of each line
template <class Door, class... Args>
void Say(char const*, char const*, Door const& door, Args const&...)
{
    said.push_back(door);
}
#define LOG_INFO(logger, ...) Say(logger, __VA_ARGS__)

struct PlayerbotMechanicGuard
{
    static PlayerbotMechanicGuard* Get() { return nullptr; }
    bool Active() const { return false; }
    bool MechanicRefuses(Player*, float, float, float) const { return false; }
};
struct Rebuff
{
    void RollBuffPendingCycle() {}
};
struct PlayerbotAI
{
    Player* master = nullptr;
    Rebuff forceRebuff;
    // Patch 0132: the one spot a strategy keeps the bot from walking to.
    bool refuses = false;
    float refusedX = 0.0f;
    float refusedY = 0.0f;
    void const* asker = nullptr;
    template <class Walk>
    bool RefusesWalkTo(Walk const& walk, float x, float y, float /*z*/)
    {
        asker = &walk;
        return refuses && x == refusedX && y == refusedY;
    }
    Player* GetMaster() { return master; }
    float GetReactDelay() const { return 100.0f; }
};
struct Config
{
    int DisableMoveSplinePath = 0;
    float MaxWaitForMove = 5000.0f;
    int MaxMovementSearchTime = 3;
    float FleeDistance = 5.0f;
    float FollowDistance = 1.5f;
    bool LogValuesPerTick = false;
    uint32 IterationsPerTick = 10;
} sPlayerbotAIConfig;

struct Event
{
};
class Action
{
public:
    explicit Action(std::string const& name) : _name(name) {}
    virtual ~Action() = default;
    virtual bool Execute(Event event) = 0;
    virtual bool isUseful() { return true; }
    virtual bool isPossible() { return true; }
    void setRelevance(float) {}
    std::string const getName() const { return _name; }

private:
    std::string _name;
};

struct Step
{
    float x;
    float y;
    float z;
    bool backwards;
};
std::vector<Step> steps;

class MovementAction : public Action
{
public:
    MovementAction(PlayerbotAI* ai, Player* owner, std::string const& name = "a move")
        : Action(name), botAI(ai), bot(owner)
    {
    }
    bool Execute(Event) override { return false; }
    bool MoveTo(uint32 mapId, float x, float y, float z, bool idle = false, bool react = false,
                bool normal_only = false, bool exact_waypoint = false,
                MovementPriority priority = MovementPriority::MOVEMENT_NORMAL, bool lessDelay = false,
                bool backwards = false);
    bool Move(float angle, float distance);
    bool MoveAway(Unit* target, float distance = sPlayerbotAIConfig.FleeDistance, bool backwards = false);

protected:
    virtual bool FollowsLeaderDown() const { return false; }
    bool GoesThroughFloor(float x, float y, float z);
    PlayerbotAI* botAI;
    Player* bot;

private:
    const Movement::PointsArray SearchForBestPath(float x, float y, float z, float& modified_z, int maxSearchCount = 5,
                                                  bool normal_only = false, float step = 8.0f);
    void SayNoFloor(char const* door, uint32& saidMs, float x, float y, float z, float ground);
    void UpdateMovementState() {}
    bool IsMovingAllowed() { return true; }
    bool IsDuplicateMove(float, float, float) { return false; }
    bool IsWaitingForLastMove(MovementPriority) { return false; }
    float MoveDelay(float distance, bool backwards) { return distance / (backwards ? 4.5f : 7.0f); }
    void DoMovePoint(Unit*, float x, float y, float z, bool, bool backwards)
    {
        steps.push_back({ x, y, z, backwards });
    }
};
class FleeAction : public MovementAction
{
public:
    FleeAction(PlayerbotAI* ai, Player* owner) : MovementAction(ai, owner, "flee") {}
    bool Execute(Event event) override;
};
// mod-leeroy's side of patch 0011: a fire on the ground, and the spot beside it that a follower is sent to instead.
struct PlayerbotHazardFilter
{
    float from = 0.0f;
    float to = 0.0f;
    WorldLocation beside{};
    static PlayerbotHazardFilter* Get();
    bool SafeFollowSpot(Player*, float& x, float& y, float& z)
    {
        if (x <= from || x >= to)
            return false;
        x = beside.x;
        y = beside.y;
        z = beside.z;
        return true;
    }
};
PlayerbotHazardFilter fire;
PlayerbotHazardFilter* PlayerbotHazardFilter::Get() { return &fire; }
namespace
{
#include "NoFloorDoorHazards.inc"  // its last line closes the namespace, as in FollowActions.cpp
// FollowAction and FollowChatShortcutAction carry the mark (CMakeLists.txt reads it in their headers).
class FollowAction : public MovementAction
{
public:
    using MovementAction::MovementAction;
    bool GoToPlace(WorldLocation const& place, Player* leader, MovementPriority priority);

protected:
    bool FollowsLeaderDown() const override { return true; }
};
class FathomLordKarathressDropToGroundAfterCycloneAction : public MovementAction
{
public:
    using MovementAction::MovementAction;
    bool Execute(Event event) override;
};

#include "NoFloorMeshTile.inc"
#include "NoFloorDoorSearch.inc"
#include "NoFloorDoorSay.inc"
#include "NoFloorDoorThrough.inc"
#include "NoFloorDoorMoveTo.inc"
#include "NoFloorDoorMove.inc"
#include "NoFloorDoorMoveAway.inc"
#include "NoFloorDoorFlee.inc"
#include "NoFloorDoorFollow.inc"
#include "NoFloorDoorCyclone.inc"

// The engine's own turn over a queue.
struct NextAction
{
};
struct ActionNode
{
    Action* action;
    std::string getName() const { return action->getName(); }
    std::vector<NextAction> getPrerequisites() const { return {}; }
    std::vector<NextAction> getAlternatives() const { return {}; }
    std::vector<NextAction> getContinuers() const { return {}; }
};
struct ActionBasket
{
    Action* action;
    float relevance;
    float getRelevance() const { return relevance; }
    bool isSkipPrerequisites() const { return true; }
    Event getEvent() const { return Event(); }
};
struct Queue
{
    std::list<ActionBasket> baskets;  // the most relevant first
    uint32 Size() const { return uint32(baskets.size()); }
    ActionBasket* Peek() { return baskets.empty() ? nullptr : &baskets.front(); }
    ActionNode* Pop()
    {
        ActionNode* node = new ActionNode{ baskets.front().action };
        baskets.pop_front();
        return node;
    }
    void RemoveExpired() {}
};
struct PerformanceData
{
};
struct PerfMonitorScope
{
    explicit PerfMonitorScope(PerformanceData*) {}
    ~PerfMonitorScope() {}
};
struct PerfMonitorOperation
{
    void finish() {}
};
constexpr int PERF_MON_ACTION = 0;
struct PerfMonitor
{
    PerfMonitorOperation* start(int, std::string const&, int*) { return nullptr; }
} sPerfMonitor;
struct Multiplier
{
    PerformanceData* GetPerfData() { return nullptr; }
    float GetValue(Action*) { return 1.0f; }
    void NoteBlock() {}
    std::string getName() const { return "none"; }
};
struct Context
{
    int performanceStack = 0;
};
class Engine
{
public:
    Engine(PlayerbotAI* ai, std::vector<ActionBasket> const& wanted) : botAI(ai), _wanted(wanted) {}
    bool DoNextAction(Unit* unit, uint32 depth, bool minimal);

private:
    template <class... Args>
    void LogAction(char const*, Args...)
    {
    }
    void LogValues() {}
    void ProcessTriggers(bool) { queue.baskets.assign(_wanted.begin(), _wanted.end()); }
    void PushDefaultActions() {}
    Action* InitializeAction(ActionNode* node) { return node->action; }
    bool MultiplyAndPush(std::vector<NextAction> const&, float, bool, Event, char const*) { return false; }
    void PushAgain(ActionNode*, float, Event) {}
    bool ListenAndExecute(Action* action, Event event) { return action->Execute(event); }

    PlayerbotAI* botAI;
    std::vector<ActionBasket> _wanted;
    Queue queue;
    std::vector<Multiplier*> multipliers;
    Context _context;
    Context* aiObjectContext = &_context;
    float lastRelevance = 0.0f;
};
#include "NoFloorDoorTurn.inc"

namespace
{
struct Scene
{
    Player bot;
    PlayerbotAI ai;
    Unit enemy;
    Player leader;
    Scene()
    {
        hole = [](float, float) { return false; };
        platform = [](float, float) { return false; };
        inWater = false;
        ResetMesh();
        pathsBuilt = 0;
        lastMovement = LastMovement();
        fire = PlayerbotHazardFilter();
        said.clear();
        steps.clear();
        // The enemy stands east of the bot, so a step back goes west.
        enemy.x = 3.0f;
        currentTarget = &enemy;
    }
    bool To(float x, float y, float z, bool exact, MovementPriority priority = MovementPriority::MOVEMENT_COMBAT)
    {
        steps.clear();
        MovementAction action(&ai, &bot);
        return action.MoveTo(645, x, y, z, false, false, false, exact, priority);
    }
    bool Follow(float x, float y, float z)
    {
        steps.clear();
        FollowAction action(&ai, &bot);
        WorldLocation place{ x, y, z };
        KeepOffHazards(&bot, place);  // as Execute does with the place in the formation
        return action.GoToPlace(place, ai.master, MovementPriority::MOVEMENT_NORMAL);
    }
};

void AStepBackDoesNotGoThroughTheFloor()
{
    Scene s;
    hole = [](float x, float y) { return x < -4.0f && std::fabs(y) < 1.0f; };
    FleeAction flee(&s.ai, &s.bot);
    check(flee.Execute(Event()), "there is floor to the side");
    check(steps.size() == 1 && steps[0].z == FLOOR, "the step goes there, on the floor");
    check(steps[0].backwards && steps[0].x < 0.0f, "backwards, and away from the enemy");
    check(said.size() == 1 && said[0] == "drop", "the refused angle is said, with its door");

    // Move() asks for the lowered height itself, so the search finds just what it was asked for.
    Scene t;
    hole = [](float x, float) { return x < -4.0f; };
    MovementAction spread(&t.ai, &t.bot, "spread");
    check(!spread.Move(float(M_PI), 8.0f), "a move away from the group to a hole");
    check(steps.empty() && lastMovement.set == 0, "nobody moves");
}

// With holes all round the bot stays, and the turn goes to the next action: in the same tick, and in each one after.
void AllAnglesRefusedCostNoTurn()
{
    struct Heal : Action
    {
        int cast = 0;
        Heal() : Action("heal") {}
        bool Execute(Event) override
        {
            ++cast;
            return true;
        }
    } heal;
    Scene s;
    hole = [](float x, float y) { return std::hypot(x, y) > 4.0f; };
    FleeAction flee(&s.ai, &s.bot);
    check(!flee.Execute(Event()), "no angle has a floor");
    Engine engine(&s.ai, { { &flee, 39.0f }, { &heal, 20.0f } });
    for (int tick = 1; tick <= 5; ++tick)
        check(engine.DoNextAction(nullptr, 0, false) && heal.cast == tick, "the heal comes in the same turn");
    check(steps.empty() && lastMovement.set == 0, "the bot stays, and no move is on record that others would wait for");
    check(said.size() == 1, "said once");
}

void AnExactWaypointPassesTheSameDoor()
{
    Scene s;
    hole = [](float x, float) { return x > 4.0f; };
    check(!s.To(5.0f, 0.0f, TERRAIN, true), "an exact waypoint");
    check(!s.To(5.0f, 0.0f, TERRAIN, true, MovementPriority::MOVEMENT_FORCED), "a forced one, a mechanic's own spot");
    check(!s.To(5.0f, 0.0f, TERRAIN, false), "and an ordinary move to the lowered height");
    check(steps.empty(), "nobody moves");
}

// Patch 0132: every walk to a point passes this door, whoever asks for it: loot, the way to the leader, a regroup.
void AWalkAStrategyRefusesIsNotMade()
{
    Scene s;
    s.ai.refuses = true;
    s.ai.refusedX = 5.0f;
    check(!s.To(5.0f, 0.0f, FLOOR, true), "an exact waypoint to the refused spot");
    check(!s.To(5.0f, 0.0f, FLOOR, false), "and a walk along a path");
    check(steps.empty() && lastMovement.set == 0, "nobody moves, and no move is on record that others would wait for");
    check(s.To(4.0f, 0.0f, FLOOR, true) && steps.size() == 1, "another spot stays open");
    MovementAction walk(&s.ai, &s.bot);
    walk.MoveTo(645, 5.0f, 0.0f, FLOOR, false, false, false, true, MovementPriority::MOVEMENT_COMBAT);
    check(s.ai.asker == &walk, "the strategies hear which action wants to walk");
}

void AForcedMoveIsNotAskedOfTheStrategies()
{
    Scene s;
    s.ai.refuses = true;
    s.ai.refusedX = 5.0f;
    check(s.To(5.0f, 0.0f, FLOOR, true, MovementPriority::MOVEMENT_FORCED) && steps.size() == 1, "a mechanic's own move");
}

// What a normal step costs: one comparison. No path is built and no water is asked for.
void OtherMovesAreNotAsked()
{
    Scene s;
    check(s.To(20.0f, 0.0f, FLOOR, true) && pathsBuilt == 0, "on the level");
    check(s.To(20.0f, 0.0f, FLOOR + 15.0f, true) && pathsBuilt == 0, "upwards");
    check(s.To(20.0f, 0.0f, FLOOR - 15.0f, true) && pathsBuilt == 0, "down a slope");
    check(s.To(1.0f, 0.0f, FLOOR - 2.9f, true) && pathsBuilt == 0, "down a step");
    // Under 45 degrees passes, and so does a drop of 3yd: a gap over a floor just below stays open.
    hole = [](float, float) { return true; };
    check(s.To(5.0f, 0.0f, FLOOR - 4.9f, true) && pathsBuilt == 0, "4.9yd down on a step of 5yd");
    check(tilesAsked == 0, "and none of them asks for a tile");
}

void ASteepWayDownToAFloorWithTheMeshStaysOpen()
{
    Scene s;
    s.bot.z = FLOOR + 12.0f;  // on a ledge, or thrown up into the air
    check(s.To(2.0f, 0.0f, FLOOR, true) && steps.size() == 1, "the floor below has the mesh");
    hole = [](float x, float) { return x < 1.0f; };
    check(s.To(2.0f, 0.0f, FLOOR, true), "though the bot itself is over a gap");
    check(said.empty(), "nothing to say");
}

void MapsWithoutTheMeshAndWaterStayOpen()
{
    Scene s;
    hole = [](float, float) { return true; };
    mapHasMesh = false;
    check(s.To(2.0f, 0.0f, FLOOR - 20.0f, true), "a map without the mesh says nothing about a floor");
    ResetMesh();
    // The Lich King's platform: pathfinding is on for the map, and the spot's tile isn't there.
    int const row = TileOf(-1.0f);
    tileLoaded = [=](int, int y) { return y != row; };
    check(s.To(2.0f, -1.0f, FLOOR - 20.0f, true), "nor does a missing tile");
    check(!s.To(2.0f, 0.0f, FLOOR - 20.0f, true), "the tile beside it does");
    ResetMesh();
    inWater = true;
    check(s.To(2.0f, 0.0f, FLOOR - 20.0f, true), "down into the water");
    inWater = false;
    check(!s.To(2.0f, 0.0f, FLOOR - 20.0f, true), "neither of the two");
    s.bot.swimming = true;
    check(s.To(2.0f, 0.0f, FLOOR - 20.0f, true), "a swimmer");
    s.bot.swimming = false;
    s.bot.flying = true;
    check(s.To(2.0f, 0.0f, FLOOR - 20.0f, true), "a flyer");
    s.bot.flying = false;
    Vehicle mount;
    s.bot.vehicle = &mount;
    check(s.To(2.0f, 0.0f, FLOOR - 20.0f, true), "a vehicle finds its own way");
}

// The lines of one bot are counted by their door, so neither door holds back the other's.
void EachDoorHasItsOwnClock()
{
    Scene s;
    hole = [](float x, float) { return x > 4.0f; };
    for (int again = 0; again < 2; ++again)
    {
        check(!s.To(5.0f, 0.0f, TERRAIN, true), "a move down through the floor");
        check(!s.To(5.0f, 0.0f, FLOOR, false), "a move to a spot without a floor");
    }
    check(said == std::vector<std::string>{ "drop", "spot" }, "each door says its own line, once");
}

// Karathress' cyclone leaves a bot hanging in the air, and its strategy puts it down: straight, exact and on purpose.
void ADropOnPurposeGoesOnWorking()
{
    Scene s;
    s.bot.z = FLOOR + 14.0f;
    FathomLordKarathressDropToGroundAfterCycloneAction drop(&s.ai, &s.bot);
    check(drop.Execute(Event()), "the drop to the ground");
    check(steps.size() == 1 && steps[0].z == FLOOR && said.empty(), "ends on the floor");
}

// Corla's ramp (patch 0118): from (589.2,952.0) a bot is ordered to the west beam post itself, as an exact waypoint. The
// places are those of the bot that walked it on 2026-12-31, and the top of the ramp.
void TheWayDownCorlasRampStaysOpen()
{
    struct Place
    {
        float x;
        float y;
        float z;
    };
    Place const post{ 562.4f, 980.1f, 155.4f };
    Scene s;
    hole = [&](float x, float y) { return std::hypot(x - post.x, y - post.y) > 3.0f; };
    for (Place const& at : { Place{ 592.4f, 937.8f, 163.1f }, Place{ 589.7f, 945.8f, 160.6f },
                             Place{ 589.2f, 952.0f, 157.8f }, Place{ 587.1f, 958.2f, 155.7f },
                             Place{ 576.3f, 967.0f, 155.3f }, Place{ 565.4f, 975.9f, 155.4f } })
    {
        s.bot.x = at.x;
        s.bot.y = at.y;
        s.bot.z = at.z;
        check(s.To(post.x, post.y, post.z, true) && steps.size() == 1, "down the ramp to the post");
        check(steps[0].x == post.x && steps[0].y == post.y, "to the post itself");
    }
    check(pathsBuilt == 0 && tilesAsked == 0 && said.empty(), "whatever the mesh is like where the bot stands");
    // Without a whole way the bot goes where the straight line ends, at the ramp's edge. The floor under it has the
    // mesh.
    hole = [](float, float) { return false; };
    s.bot.x = 589.7f;
    s.bot.y = 945.8f;
    s.bot.z = 160.6f;
    check(s.To(586.5f, 945.8f, 155.4f, true) && pathsBuilt == 1, "off the ramp's edge to the floor below");
}

// A lift has no mesh. Whoever follows a leader who rides one down goes there.
void AFollowerGoesDownToItsLeader()
{
    Scene s;
    platformZ = FLOOR - 30.0f;
    platform = [](float x, float) { return x > 4.0f; };
    s.leader.x = 6.0f;
    s.leader.z = platformZ;
    check(!s.Follow(5.0f, 0.0f, platformZ), "nobody to follow");
    s.ai.master = &s.leader;
    check(s.Follow(5.0f, 0.0f, platformZ) && steps.size() == 1, "down to the leader on the lift");
    check(!s.To(5.0f, 0.0f, platformZ, true), "without the mark the same move is refused");
}

// A place in the formation can lie over a gap as long as the leader stands beside it. Nobody stays behind for that.
void AFollowerWithoutAFloorAtItsPlaceGoesToItsLeader()
{
    Scene s;
    hole = [](float x, float) { return x > 14.0f && x < 16.0f; };
    s.leader.x = 20.0f;
    check(!s.Follow(15.0f, 0.0f, TERRAIN) && steps.empty(), "without a leader to go to it stays");
    s.ai.master = &s.leader;
    check(s.Follow(15.0f, 0.0f, TERRAIN), "it follows");
    check(steps.size() == 1 && steps[0].x == 20.0f && steps[0].z == FLOOR, "to the leader's own place");
    check(s.Follow(18.0f, 0.0f, FLOOR) && steps.size() == 1 && steps[0].x == 18.0f, "a place with a floor is taken");
    s.bot.x = 19.0f;
    check(!s.Follow(15.0f, 0.0f, TERRAIN) && steps.empty(), "beside its leader it stays");
}

// The leader stands in a fire. Its own place is kept off the fire like a place in the formation.
void AFollowerWithoutAFloorAtItsPlaceDoesNotGoIntoTheFireOfItsLeader()
{
    Scene s;
    hole = [](float x, float) { return x > 14.0f && x < 16.0f; };
    s.leader.x = 20.0f;
    s.ai.master = &s.leader;
    fire.from = 19.0f;
    fire.to = 26.0f;
    fire.beside = { 18.0f, 2.0f, FLOOR };
    check(s.Follow(15.0f, 0.0f, TERRAIN) && steps.size() == 1, "it follows");
    check(steps[0].x == 18.0f && steps[0].y == 2.0f && steps[0].z == FLOOR, "to the spot beside the fire");
    s.bot.x = 18.0f;
    s.bot.y = 2.0f;
    check(!s.Follow(15.0f, 0.0f, TERRAIN) && steps.empty(), "and stays there");
    s.bot.x = s.bot.y = 0.0f;
    fire.beside = { 15.0f, 0.0f, TERRAIN };
    check(!s.Follow(15.0f, 0.0f, TERRAIN) && steps.empty(), "that spot has no floor either: it stays where it is");
    fire.to = 19.5f;
    check(s.Follow(15.0f, 0.0f, TERRAIN) && steps.size() == 1 && steps[0].x == 20.0f && steps[0].z == FLOOR,
          "the leader stands beside the fire: to the leader's own place");
}

// A leader over the gap, on the way across or falling: its own place has no floor either. The follower stays where it is
// and asks again on its next turn.
void AFollowerDoesNotGoAfterALeaderOverAHole()
{
    Scene s;
    hole = [](float x, float) { return x > 4.0f && x < 40.0f; };
    s.ai.master = &s.leader;
    s.leader.x = 20.0f;
    for (float z : { FLOOR, FLOOR - 14.0f, FLOOR - 100.0f, FLOOR - 400.0f })
    {
        s.leader.z = z;
        check(!s.Follow(18.5f, 0.0f, TERRAIN) && steps.empty(), "it stays while the leader has no floor");
    }
    s.leader.x = 50.0f;
    s.leader.z = FLOOR;
    check(s.Follow(48.5f, 0.0f, FLOOR) && steps.size() == 1 && steps[0].x == 48.5f && steps[0].z == FLOOR,
          "it follows once the leader stands on a floor again");
}

// A leader who lies on the terrain under the dungeon already: the follower goes down to them, as it always did, or the
// group would stay parted.
void AFollowerGoesDownToALeaderOnTheTerrain()
{
    Scene s;
    hole = [](float x, float) { return x > 4.0f && x < 40.0f; };
    s.ai.master = &s.leader;
    s.leader.x = 20.0f;
    s.leader.z = TERRAIN;
    check(s.Follow(18.5f, 0.0f, TERRAIN) && steps.size() == 1, "it goes to the leader");
    check(steps[0].x == 18.5f && steps[0].z == TERRAIN && said.empty(), "to its place beside them, down there");
}
}  // namespace

int main()
{
    // Each test on its own, so that a run names everything that fails.
    int failed = 0;
    for (void (*test)() : {
             &AStepBackDoesNotGoThroughTheFloor,
             &AllAnglesRefusedCostNoTurn,
             &AnExactWaypointPassesTheSameDoor,
             &AWalkAStrategyRefusesIsNotMade,
             &AForcedMoveIsNotAskedOfTheStrategies,
             &OtherMovesAreNotAsked,
             &ASteepWayDownToAFloorWithTheMeshStaysOpen,
             &MapsWithoutTheMeshAndWaterStayOpen,
             &EachDoorHasItsOwnClock,
             &ADropOnPurposeGoesOnWorking,
             &TheWayDownCorlasRampStaysOpen,
             &AFollowerGoesDownToItsLeader,
             &AFollowerWithoutAFloorAtItsPlaceGoesToItsLeader,
             &AFollowerWithoutAFloorAtItsPlaceDoesNotGoIntoTheFireOfItsLeader,
             &AFollowerDoesNotGoAfterALeaderOverAHole,
             &AFollowerGoesDownToALeaderOnTheTerrain,
         })
    {
        ResetMesh();
        try
        {
            test();
        }
        catch (std::runtime_error const&)
        {
            ++failed;
        }
    }
    if (failed)
        return 1;
    std::cout << "no floor door tests passed\n";
    return 0;
}
