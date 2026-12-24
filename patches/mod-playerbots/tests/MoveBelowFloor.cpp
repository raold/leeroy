// Patch 0106: a bot's ordinary move is refused when it would end on the bare terrain far below a dungeon. The real
// MoveTo, MoveAway, SearchForBestPath, EndsBelowFloor and LastMovement run over a fake map: built floors, the terrain
// under them, a navmesh and water. The fake heights and path types follow the core's Map::GetHeight,
// WorldObject::UpdateAllowedPositionZ and PathGenerator::BuildPolyPath, and a move is judged by where its line ends.
#ifndef _USE_MATH_DEFINES
#define _USE_MATH_DEFINES
#endif
#include <math.h>
#include <stdlib.h>

#include <algorithm>
#include <cfloat>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <ctime>
#include <exception>
#include <future>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

using int32 = std::int32_t;
using uint32 = std::uint32_t;
using uint64 = std::uint64_t;

void check(bool pass, char const* what)
{
    if (!pass)
        throw std::runtime_error(what);
}

// ---- The core's names, with its values.
#define INVALID_HEIGHT -100000.0f
#define MAP_LIQUID_STATUS_SWIMMING (LIQUID_MAP_IN_WATER | LIQUID_MAP_UNDER_WATER)
#define MAP_LIQUID_STATUS_IN_CONTACT (MAP_LIQUID_STATUS_SWIMMING | LIQUID_MAP_WATER_WALK)
enum TimeConstants
{
    IN_MILLISECONDS = 1000
};
enum UnitMoveType
{
    MOVE_RUN = 1,
    MOVE_RUN_BACK = 2
};
enum UnitStandStateType
{
    UNIT_STAND_STATE_STAND = 0
};
enum LiquidStatus
{
    LIQUID_MAP_NO_WATER = 0x00,
    LIQUID_MAP_ABOVE_WATER = 0x01,
    LIQUID_MAP_WATER_WALK = 0x02,
    LIQUID_MAP_IN_WATER = 0x04,
    LIQUID_MAP_UNDER_WATER = 0x08
};
enum PathType
{
    PATHFIND_BLANK = 0x00,
    PATHFIND_NORMAL = 0x01,
    PATHFIND_SHORTCUT = 0x02,
    PATHFIND_INCOMPLETE = 0x04,
    PATHFIND_NOPATH = 0x08,
    PATHFIND_NOT_USING_PATH = 0x10,
    PATHFIND_SHORT = 0x20,
    PATHFIND_FARFROMPOLY_START = 0x40,
    PATHFIND_FARFROMPOLY_END = 0x80,
    PATHFIND_FARFROMPOLY = PATHFIND_FARFROMPOLY_START | PATHFIND_FARFROMPOLY_END
};
enum class MovementPriority
{
    MOVEMENT_IDLE,
    MOVEMENT_WANDER,
    MOVEMENT_NORMAL,
    MOVEMENT_COMBAT,
    MOVEMENT_FORCED
};
struct LiquidData
{
    LiquidStatus Status = LIQUID_MAP_NO_WATER;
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

uint32 clockMs = 0;
uint32 getMSTime() { return clockMs; }
uint32 getMSTimeDiff(uint32 before, uint32 after) { return after - before; }
uint32 GetMSTimeDiffToNow(uint32 before) { return clockMs - before; }

// ---- The log: each line as its format fills it, with "{:.Nf}" to N places.
std::vector<std::string> logged;
void Fill(std::ostringstream& out, std::string const& format, std::size_t at) { out << format.substr(at); }
template <typename First, typename... Rest>
void Fill(std::ostringstream& out, std::string const& format, std::size_t at, First const& first, Rest const&... rest)
{
    std::size_t const open = format.find('{', at);
    std::size_t const close = format.find('}', open);
    check(open != std::string::npos && close != std::string::npos, "a log line with more values than places");
    out << format.substr(at, open - at);
    std::ostringstream value;
    std::string const place = format.substr(open, close - open + 1);
    if (place.size() == 6 && place.compare(0, 3, "{:.") == 0)
    {
        value.setf(std::ios::fixed);
        value.precision(place[3] - '0');
    }
    value << first;
    out << value.str();
    Fill(out, format, close + 1, rest...);
}
template <typename... Args>
void Log(std::string const& format, Args const&... args)
{
    std::ostringstream out;
    Fill(out, format, 0, args...);
    logged.push_back(out.str());
}
#define LOG_INFO(filter, ...) Log(__VA_ARGS__)
#define LOG_WARN(filter, ...) Log(__VA_ARGS__)

// ---- The map.
struct Floor
{
    float minX;
    float maxX;
    float minY;
    float maxY;
    float z;
    bool built;   // a floor of the building; otherwise only navmesh, over the terrain or a lake
    bool meshed;  // the navmesh knows it
    int group;    // floors of one group are joined on the navmesh
    bool onePolygon = false;  // its navmesh is a single polygon
    float detour = 0.0f;      // how much longer than the straight line a walk on it is

    // How far a point is from the floor's rectangle on each axis.
    float OffX(float x) const { return std::max(0.0f, std::max(minX - x, x - maxX)); }
    float OffY(float y) const { return std::max(0.0f, std::max(minY - y, y - maxY)); }
};

// Rom'ogg's room as the fall study has it: its floor at 190.9 ends at x 165, and under the whole map lies flat terrain
// at -489.142 that the navmesh leaves out.
Floor const ROOM{ 165.0f, 400.0f, 800.0f, 1100.0f, 190.9f, true, true, 1 };
float const UNDER_THE_MAP = -489.142f;

struct World
{
    bool dungeon = true;
    bool navmesh = true;
    float terrain = UNDER_THE_MAP;
    std::vector<Floor> floors{ ROOM };
    float water = INVALID_HEIGHT;  // the surface of a lake over every x below 165
    bool wall = true;              // the collision check fails past a floor's edge; otherwise it takes the terrain

    bool Wet(float x) const { return water > INVALID_HEIGHT && x < 165.0f; }
    LiquidStatus StatusAt(float x, float z) const
    {
        if (!Wet(x))
            return LIQUID_MAP_NO_WATER;
        float const depth = water - z;
        return depth > 2.0f    ? LIQUID_MAP_UNDER_WATER
               : depth > 0.0f  ? LIQUID_MAP_IN_WATER
               : depth > -0.1f ? LIQUID_MAP_WATER_WALK
                               : LIQUID_MAP_ABOVE_WATER;
    }
    // The highest built floor at or below a height, looked for 50 yd down.
    float BuiltFloor(float x, float y, float fromZ) const
    {
        float best = INVALID_HEIGHT;
        for (Floor const& floor : floors)
            if (floor.built && floor.OffX(x) <= 0.0f && floor.OffY(y) <= 0.0f && floor.z <= fromZ &&
                floor.z >= fromZ - 50.0f)
                best = std::max(best, floor.z);
        return best;
    }
    // Map::GetHeight: a built floor within 50 yd, else the terrain however deep it is.
    float Height(float x, float y, float fromZ) const
    {
        float const land = fromZ >= terrain - 0.05f ? terrain : INVALID_HEIGHT;
        return std::max(land, BuiltFloor(x, y, fromZ));
    }
    // PathGenerator::GetPolyByLocation: the nearest floor of the navmesh within 3 yd aside and 50 yd up or down.
    Floor const* Nearest(G3D::Vector3 const& point, float& off) const
    {
        Floor const* best = nullptr;
        off = FLT_MAX;
        for (Floor const& floor : floors)
        {
            float const aside = std::hypot(floor.OffX(point.x), floor.OffY(point.y));
            float const up = std::fabs(floor.z - point.z);
            if (!navmesh || !floor.meshed || aside > 3.0f || up > 50.0f || std::hypot(aside, up) >= off)
                continue;
            off = std::hypot(aside, up);
            best = &floor;
        }
        return best;
    }
};
World world;

struct Unit;
struct Player;
struct Map
{
    bool IsDungeon() const { return world.dungeon; }
    float GetGridHeight(float /*x*/, float /*y*/) const { return world.terrain; }
    // Map::CheckCollisionAndGetValidCoords as it goes past a floor's edge: a wall stops it, or it takes the terrain
    // height itself and calls the spot valid.
    bool CheckCollisionAndGetValidCoords(Unit const* /*source*/, float startX, float startY, float startZ, float& destX,
                                         float& destY, float& destZ, bool /*failOnCollision*/ = true) const
    {
        float const floor = world.BuiltFloor(destX, destY, startZ + 2.0f);
        if (floor > INVALID_HEIGHT)
        {
            destZ = floor;
            return true;
        }
        if (!world.wall)
        {
            destZ = world.terrain;
            return true;
        }
        destX = startX;
        destY = startY;
        destZ = startZ;
        return false;
    }
};
Map instanceMap;

// The paths built and the heights looked up so far, without those of the core once a bot sets out.
struct Work
{
    int paths = 0;
    int heights = 0;
};
Work work;

struct ObjectGuid
{
    uint64 raw = 0;
    uint64 GetRawValue() const { return raw; }
    std::string ToString() const { return "GUID Type: Player Low: " + std::to_string(raw); }
};

struct Unit
{
    Unit(float atX, float atY, float atZ) : x(atX), y(atY), z(atZ) {}
    virtual ~Unit() = default;

    float x;
    float y;
    float z;
    bool canFly = false;
    bool falling = false;

    uint32 GetMapId() const { return 645; }
    Map* GetMap() const { return &instanceMap; }
    float GetPositionX() const { return x; }
    float GetPositionY() const { return y; }
    float GetPositionZ() const { return z; }
    float GetOrientation() const { return 0.0f; }
    float GetAngle(Unit const* other) const
    {
        float const angle = std::atan2(other->y - y, other->x - x);
        return angle >= 0.0f ? angle : angle + 2.0f * float(M_PI);
    }
    float GetExactDist(float toX, float toY, float toZ) const { return std::hypot(x - toX, y - toY, z - toZ); }
    float GetSpeed(UnitMoveType type) const { return type == MOVE_RUN_BACK ? 4.5f : 7.0f; }
    bool CanFly() const { return canFly; }
    bool IsFalling() const { return falling; }
    LiquidData GetLiquidData() const { return { world.StatusAt(x, z) }; }
    bool IsInWater() const { return (GetLiquidData().Status & MAP_LIQUID_STATUS_SWIMMING) != 0; }
    float GetMapHeight(float atX, float atY, float fromZ) const
    {
        ++work.heights;
        return world.Height(atX, atY, fromZ + 2.0f);
    }
    void UpdateAllowedPositionZ(float atX, float atY, float& atZ, float* groundZ = nullptr) const
    {
        ++work.heights;
        Settle(atX, atY, atZ, groundZ);
    }
    // WorldObject::UpdateAllowedPositionZ: a walker's point drops to the floor under it, or to the water's surface.
    void Settle(float atX, float atY, float& atZ, float* groundZ = nullptr) const
    {
        float const ground = world.Height(atX, atY, atZ + 2.0f);
        if (groundZ)
            *groundZ = ground;
        if (ground <= INVALID_HEIGHT)
            return;
        float const top = !canFly && world.Wet(atX) ? std::max(world.water, ground) : ground;
        if (atZ < ground)
            atZ = ground;
        else if (!canFly && atZ > top)
            atZ = top;
    }
};

// PathGenerator::BuildPolyPath for a player.
class PathGenerator
{
public:
    explicit PathGenerator(Unit const* unit) : owner(unit) {}
    bool CalculatePath(float destX, float destY, float destZ, bool forceDest = false)
    {
        return CalculatePath(owner->x, owner->y, owner->z, destX, destY, destZ, forceDest);
    }
    bool CalculatePath(float x, float y, float z, float destX, float destY, float destZ, bool /*forceDest*/)
    {
        ++work.paths;
        G3D::Vector3 const start{ x, y, z };
        G3D::Vector3 const dest{ destX, destY, destZ };
        float startOff = 0.0f;
        float destOff = 0.0f;
        Floor const* const from = world.Nearest(start, startOff);
        Floor const* const to = world.Nearest(dest, destOff);
        // A hole in the mesh: a player gets a straight line, called a normal path.
        if (!from || !to)
            return Shortcut(start, dest, PATHFIND_NORMAL | PATHFIND_NOT_USING_PATH);
        uint32 flags = 0;
        if (startOff > 7.0f)
            flags |= PATHFIND_FARFROMPOLY_START;
        if (destOff > 7.0f)
            flags |= PATHFIND_FARFROMPOLY_END;
        LiquidStatus const startIn = world.StatusAt(start.x, start.z);
        LiquidStatus const destIn = world.StatusAt(dest.x, dest.z);
        bool const dive =
            (startIn == LIQUID_MAP_UNDER_WATER && (destIn & MAP_LIQUID_STATUS_IN_CONTACT) != 0) ||
            (destIn == LIQUID_MAP_UNDER_WATER && (startIn & MAP_LIQUID_STATUS_IN_CONTACT) != 0);
        if (flags != 0 && (dive || owner->CanFly() || (owner->IsFalling() && dest.z < start.z)))
            return Shortcut(start, dest, PATHFIND_NORMAL | PATHFIND_NOT_USING_PATH | flags);
        // On the mesh: to the end, or as close to it as the bot's own floor goes.
        bool const joined = from->group == to->group;
        Floor const& last = joined ? *to : *from;
        G3D::Vector3 end{ std::clamp(dest.x, last.minX, last.maxX), std::clamp(dest.y, last.minY, last.maxY), last.z };
        // Within one polygon the end is not drawn to the edge: it is the very point, dropped to whatever lies under it.
        if (from == to && to->onePolygon && flags == 0)
        {
            end = dest;
            owner->Settle(end.x, end.y, end.z);
        }
        points = { start, end };
        detour = last.detour;
        type = joined && flags == 0 ? uint32(PATHFIND_NORMAL) : PATHFIND_INCOMPLETE | flags;
        return true;
    }
    PathType GetPathType() const { return PathType(type); }
    Movement::PointsArray const& GetPath() const { return points; }
    float getPathLength() const
    {
        float length = detour;
        for (std::size_t i = 1; i < points.size(); ++i)
            length += std::hypot(points[i].x - points[i - 1].x, points[i].y - points[i - 1].y,
                                 points[i].z - points[i - 1].z);
        return length;
    }

private:
    bool Shortcut(G3D::Vector3 const& start, G3D::Vector3 dest, uint32 kind)
    {
        owner->Settle(dest.x, dest.y, dest.z);
        points = { start, dest };
        detour = 0.0f;
        type = kind;
        return true;
    }

    Unit const* owner;
    Movement::PointsArray points;
    float detour = 0.0f;
    uint32 type = PATHFIND_BLANK;
};

// ---- The bot and its AI.
struct Position
{
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;

    bool operator==(Position const& other) const { return x == other.x && y == other.y && z == other.z; }
    bool operator!=(Position const& other) const { return !(*this == other); }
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
struct WorldPosition
{
    WorldPosition() = default;
    WorldPosition(uint32 mapId, float atX, float atY, float atZ, float orientation)
        : map(mapId), x(atX), y(atY), z(atZ), o(orientation)
    {
    }
    float GetExactDist(float toX, float toY, float toZ) const { return std::hypot(x - toX, y - toY, z - toZ); }

    uint32 map = 0;
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;
    float o = 0.0f;
};
struct TravelPath
{
    void clear() {}
};
#include "FloorLastMovement.inc"
;
LastMovement::LastMovement() { clear(); }
#include "FloorLastMovementClear.inc"
#include "FloorLastMovementSet.inc"

template <class T>
struct Value
{
    T held;
    T Get() { return held; }
    operator T() { return held; }
};
struct AiObjectContext
{
    LastMovement last;
    Value<LastMovement&> value{ last };

    template <class T>
    Value<T>* GetValue(std::string const& name)
    {
        check(name == "last movement", "only the last movement is read");
        return &value;
    }
};
#define AI_VALUE(type, name) context->GetValue<type>(name)->Get()

struct PlayerbotAI
{
    bool CanMove() const { return true; }
    uint32 GetReactDelay() const { return 100; }
};
struct VehicleSeatEntry
{
    bool CanControl() const { return true; }
};
struct Vehicle
{
    VehicleSeatEntry seat;
    Unit* base = nullptr;
    VehicleSeatEntry const* GetSeatForPassenger(Unit const* /*passenger*/) const { return &seat; }
    Unit* GetBase() const { return base; }
};

// A move the bot was given, and where its line ends.
struct Order
{
    Unit const* unit;
    G3D::Vector3 to;
    G3D::Vector3 end;
};

struct Player : Unit
{
    using Unit::Unit;

    ObjectGuid guid{ 4711 };
    PlayerbotAI ai;
    AiObjectContext context;
    std::vector<Order> orders;
    bool flying = false;
    bool swimming = false;
    Vehicle* vehicle = nullptr;

    ObjectGuid GetGUID() const { return guid; }
    std::string GetName() const { return "Elyell"; }
    bool IsFlying() const { return flying; }
    bool isSwimming() const { return swimming; }
    bool InBattleground() const { return false; }
    Vehicle* GetVehicle() const { return vehicle; }
    bool IsSitState() const { return false; }
    void SetStandState(int /*state*/) {}
};
struct PlayerbotMechanicGuard
{
    static PlayerbotMechanicGuard* Get() { return nullptr; }
    bool Active() const { return false; }
    bool MechanicRefuses(Player* /*bot*/, float /*x*/, float /*y*/, float /*z*/) const { return false; }
};
struct PlayerbotAIConfig
{
    uint32 MaxWaitForMove = 5000;
    uint32 DisableMoveSplinePath = 0;
    uint32 MaxMovementSearchTime = 3;
};
PlayerbotAIConfig sPlayerbotAIConfig;

class MovementAction
{
public:
    explicit MovementAction(Player& player, std::string const& called = "flee")
        : bot(&player), botAI(&player.ai), context(&player.context), name(called)
    {
    }
    std::string const getName() { return name; }

    bool MoveTo(uint32 mapId, float x, float y, float z, bool idle = false, bool react = false,
                bool normal_only = false, bool exact_waypoint = false,
                MovementPriority priority = MovementPriority::MOVEMENT_NORMAL, bool lessDelay = false,
                bool backwards = false, Position* longWalk = nullptr);
    bool MoveAway(Unit* target, float distance, bool backwards = false);

private:
    bool IsDuplicateMove(float x, float y, float z);
    bool IsWaitingForLastMove(MovementPriority priority);
    bool IsMovingAllowed() { return botAI->CanMove(); }
    void UpdateMovementState() {}
    float MoveDelay(float distance, bool /*backwards*/) { return distance / 7.0f; }
    const Movement::PointsArray SearchForBestPath(float x, float y, float z, float& modified_z, uint32& pathType,
                                                  std::pair<float, float>& onMesh, int maxSearchCount = 5,
                                                  bool normal_only = false, float step = 8.0f);
    bool EndsBelowFloor(float x, float y, float askedZ, float z, uint32 pathType, bool writeLog = true);
    // DoMovePoint's point move, up to where PointMovementGenerator's own path ends.
    void DoMovePoint(Unit* unit, float x, float y, float z, bool generatePath, bool /*backwards*/)
    {
        G3D::Vector3 const to{ x, y, z };
        G3D::Vector3 end = to;
        if (generatePath)
        {
            Work const before = work;
            PathGenerator path(unit);
            path.CalculatePath(x, y, z);
            end = path.GetPath().back();
            work = before;
        }
        bot->orders.push_back({ unit, to, end });
    }

    Player* bot;
    PlayerbotAI* botAI;
    AiObjectContext* context;
    std::string name;
};
#include "FloorMoveTo.inc"
#include "FloorMoveAway.inc"
#include "FloorIsDuplicateMove.inc"
#include "FloorIsWaitingForLastMove.inc"
#include "FloorSearchForBestPath.inc"
#include "FloorEndsBelowFloor.inc"

// ---- The cases.
namespace
{
uint32 const HERE = 645;
float const ROOM_Z = 190.9f;
// The study's bot, and the spot 17 yd straight away from its boss, past the room's edge.
float const BOT_X = 167.4f;
float const BOT_Y = 934.5f;
float const PAST_X = 150.4f;
float const PAST_Y = 933.7f;

bool same(float a, float b) { return std::fabs(a - b) < 0.1f; }

// The two ways MoveTo sends a walking bot: to the best height it finds, or to the very point it is given.
enum class Way
{
    Search,
    Exact
};
bool Send(MovementAction& action, float x, float y, float z, Way way,
          MovementPriority priority = MovementPriority::MOVEMENT_COMBAT)
{
    return action.MoveTo(HERE, x, y, z, false, false, way == Way::Search, way == Way::Exact, priority);
}

void Refused(bool sent, Player const& bot, char const* what) { check(!sent && bot.orders.empty(), what); }
// Allowed: one order, to the point as it was asked for, and nothing in the log.
void Allowed(bool sent, Player const& bot, float x, float y, float z, char const* what)
{
    check(sent && bot.orders.size() == 1 && same(bot.orders[0].to.x, x) && same(bot.orders[0].to.y, y) &&
              same(bot.orders[0].to.z, z) && logged.empty(),
          what);
}
// A meshed floor over the terrain past the room's edge, not joined to the room.
Floor OpenGround(float z) { return { 100.0f, 165.0f, 800.0f, 1100.0f, z, false, true, 2 }; }

// -- Refused.
void SearchedHeight()
{
    Player bot(BOT_X, BOT_Y, ROOM_Z);
    MovementAction action(bot);
    Refused(Send(action, PAST_X, PAST_Y, ROOM_Z, Way::Search), bot, "an unchecked spot past the edge");
    Refused(action.MoveTo(HERE, PAST_X, PAST_Y, ROOM_Z), bot, "the same at normal priority, any path type taken");
}
void ExactOnTerrain()
{
    Player bot(BOT_X, BOT_Y, ROOM_Z);
    MovementAction action(bot);
    Refused(Send(action, PAST_X, PAST_Y, UNDER_THE_MAP, Way::Exact), bot, "an exact point on the terrain below");
}
void ExactAtTheBotsHeight()
{
    // The asked height is the bot's own; the path generator lets the end of the line drop to the terrain.
    Player bot(BOT_X, BOT_Y, ROOM_Z);
    MovementAction action(bot);
    Refused(Send(action, PAST_X, PAST_Y, ROOM_Z, Way::Exact), bot, "an exact point with no floor under it");
}
void ExactWithSplinePathsOff()
{
    sPlayerbotAIConfig.DisableMoveSplinePath = 2;
    Player bot(BOT_X, BOT_Y, ROOM_Z);
    MovementAction action(bot);
    Refused(Send(action, PAST_X, PAST_Y, ROOM_Z, Way::Search), bot, "DisableMoveSplinePath sends every move exact");
}
void FortyYardsDown()
{
    // The shallowest fall the study counted.
    world.terrain = ROOM_Z - 40.0f;
    Player bot(BOT_X, BOT_Y, ROOM_Z);
    MovementAction action(bot);
    Refused(Send(action, PAST_X, PAST_Y, ROOM_Z, Way::Search), bot, "terrain 40 yd down, searched");
    Refused(Send(action, PAST_X, PAST_Y, world.terrain, Way::Exact), bot, "terrain 40 yd down, exact");
}
void PastTheEdgeAndDown()
{
    Player bot(172.0f, BOT_Y, ROOM_Z);
    MovementAction action(bot);
    Refused(Send(action, 161.0f, BOT_Y, ROOM_Z, Way::Exact), bot, "4 yd past the edge the core finds no floor either");
    world.floors[0].onePolygon = true;
    Refused(Send(action, 163.0f, BOT_Y, ROOM_Z, Way::Exact), bot, "within one polygon the core lets the bot fall");
}

// -- MoveAway, with the study's boss.
void NoWayOutStays()
{
    Unit boss(176.7f, 934.9f, ROOM_Z);
    Player bot(BOT_X, BOT_Y, ROOM_Z);
    MovementAction action(bot, "brc skullcracker run");
    Refused(action.MoveAway(&boss, 17.0f), bot, "every spot is past the edge, the check stopped by a wall");
    world.wall = false;
    Refused(action.MoveAway(&boss, 17.0f), bot, "every spot is past the edge, the check content with the terrain");
}
void TakesTheWayOut()
{
    // The floor goes on past x 165 up to y 920: of the seven directions only the one 67.5 degrees round ends on it.
    world.floors.push_back({ 100.0f, 165.0f, 800.0f, 920.0f, ROOM_Z, true, true, 1 });
    Unit boss(176.7f, 934.9f, ROOM_Z);
    Player bot(BOT_X, BOT_Y, ROOM_Z);
    MovementAction action(bot, "brc skullcracker run");
    check(action.MoveAway(&boss, 17.0f) && bot.orders.size() == 1, "one spot is on the floor, and the bot goes");
    check(same(bot.orders[0].end.x, 161.57f) && same(bot.orders[0].end.y, 918.53f) &&
              same(bot.orders[0].end.z, ROOM_Z),
          "the bot goes to the spot on the floor");
}
void FreeOnTheNextTick()
{
    Unit boss(176.7f, 934.9f, ROOM_Z);
    Player bot(BOT_X, BOT_Y, ROOM_Z);
    MovementAction action(bot, "brc skullcracker run");
    Refused(action.MoveAway(&boss, 17.0f), bot, "no way out");
    LastMovement const& last = bot.context.last;
    check(last.msTime == 0 && last.lastdelayTime == 0.0f, "a refused move leaves no wait and no last move behind");
    // Another move of the same priority goes at once, and the refused spot itself once there is a floor.
    world.floors.push_back({ 100.0f, 165.0f, 800.0f, 1100.0f, ROOM_Z, true, true, 1 });
    clockMs += 100;
    check(action.MoveAway(&boss, 17.0f) && bot.orders.size() == 1 && same(bot.orders[0].end.x, 150.41f) &&
              same(bot.orders[0].end.z, ROOM_Z),
          "the next tick decides anew");
}

// Over every spot past the room's edge a balcony 8 yd up, 150 yd of walking away, and the terrain 100 yd down.
World Balcony()
{
    World made;
    made.terrain = ROOM_Z - 100.0f;
    made.floors.push_back({ 100.0f, 165.0f, 800.0f, 1100.0f, ROOM_Z + 8.0f, true, true, 1 });
    made.floors.back().detour = 150.0f;
    return made;
}
void WayOutBeforeTheWalk()
{
    world = Balcony();
    world.floors.push_back({ 100.0f, 165.0f, 800.0f, 920.0f, ROOM_Z, true, true, 1 });
    Unit boss(176.7f, 934.9f, ROOM_Z);
    Player bot(BOT_X, BOT_Y, ROOM_Z);
    MovementAction action(bot, "brc skullcracker run");
    check(action.MoveAway(&boss, 17.0f) && bot.orders.size() == 1, "one spot is on the bot's own floor");
    check(same(bot.orders[0].end.x, 161.57f) && same(bot.orders[0].end.y, 918.53f) &&
              same(bot.orders[0].end.z, ROOM_Z),
          "a direction on the bot's own floor before the long walk to another");
    check(logged.size() == 1, "the direction given up for it is logged");
}
void TheWalkIfNothingElse()
{
    world = Balcony();
    Unit boss(176.7f, 934.9f, ROOM_Z);
    Player bot(BOT_X, BOT_Y, ROOM_Z);
    MovementAction action(bot, "brc skullcracker run");
    check(action.MoveAway(&boss, 17.0f) && bot.orders.size() == 1, "with no other direction the bot takes the walk");
    check(same(bot.orders[0].end.x, 150.41f) && same(bot.orders[0].end.y, 933.77f) &&
              same(bot.orders[0].end.z, ROOM_Z + 8.0f),
          "the walk of the first direction, straight away from the boss");
    // A balcony from y 938 on: the third direction, 22.5 degrees to the other side, is the first with a walk.
    world.floors.back().minY = 938.0f;
    Player next(BOT_X, BOT_Y, ROOM_Z);
    MovementAction run(next, "brc skullcracker run");
    check(run.MoveAway(&boss, 17.0f) && next.orders.size() == 1 && same(next.orders[0].end.x, 151.43f) &&
              same(next.orders[0].end.y, 940.33f) && same(next.orders[0].end.z, ROOM_Z + 8.0f),
          "a direction with no walk leaves room for a later one's");
}
void AwayOnOpenFloor()
{
    Unit boss(290.0f, 934.5f, ROOM_Z);
    Player bot(280.0f, 934.5f, ROOM_Z);
    MovementAction action(bot);
    check(action.MoveAway(&boss, 17.0f) && bot.orders.size() == 1 && same(bot.orders[0].end.x, 263.0f) &&
              same(bot.orders[0].end.y, 934.5f) && same(bot.orders[0].end.z, ROOM_Z) && logged.empty(),
          "straight away from the boss");
}

// -- Allowed.
void DeepOnTheNavmesh()
{
    for (Way way : { Way::Search, Way::Exact })
        for (int group : { 1, 2 })  // joined to the room by a ramp, or not: then the path stops at the room's edge
        {
            world = World();
            world.floors.push_back({ 100.0f, 165.0f, 800.0f, 1100.0f, 90.9f, true, true, group });
            Player bot(BOT_X, BOT_Y, ROOM_Z);
            MovementAction action(bot);
            Allowed(Send(action, PAST_X, PAST_Y, 90.9f, way), bot, PAST_X, PAST_Y, 90.9f, "a floor 100 yd down");
            // The same on open ground: bare terrain, but the navmesh knows it.
            world = World();
            world.terrain = 90.9f;
            world.floors.push_back(OpenGround(90.9f));
            world.floors.back().group = group;
            Player walker(BOT_X, BOT_Y, ROOM_Z);
            MovementAction walk(walker);
            Allowed(Send(walk, PAST_X, PAST_Y, 90.9f, way), walker, PAST_X, PAST_Y, 90.9f, "ground 100 yd down");
        }
}
void SecondLookOnTheNavmesh()
{
    // The search finds a ledge the navmesh lacks, then open ground 70 yd down on it, by a shorter path, and takes that.
    world.terrain = 120.9f;
    world.floors.push_back({ 100.0f, 165.0f, 800.0f, 1100.0f, 180.9f, true, false, 0 });
    world.floors.push_back(OpenGround(120.9f));
    Player bot(BOT_X, BOT_Y, ROOM_Z);
    MovementAction action(bot);
    Allowed(Send(action, PAST_X, PAST_Y, 184.9f, Way::Search), bot, PAST_X, PAST_Y, 120.9f,
            "the type of the path the search took counts, not of the first it built");
}
void StepPastTheEdge()
{
    // No floor under the spot, but the room's navmesh within 3 yd of it: the core walks the bot to the edge.
    for (float x : { 164.0f, 163.0f, 162.5f })
    {
        Player bot(172.0f, BOT_Y, ROOM_Z);
        MovementAction action(bot);
        Allowed(Send(action, x, BOT_Y, ROOM_Z, Way::Exact), bot, x, BOT_Y, ROOM_Z,
                "an exact spot up to 3 yd past the edge");
        check(same(bot.orders[0].end.x, 165.0f) && same(bot.orders[0].end.z, ROOM_Z), "the bot stops at the edge");
    }
}
void StepPastADeepEdge()
{
    // A ramp leads to a floor 100 yd down that ends 2.4 yd short of the spot: the core walks the bot to that edge.
    world.floors.push_back({ 100.0f, 148.0f, 800.0f, 1100.0f, 90.9f, true, true, 1 });
    Player bot(BOT_X, BOT_Y, ROOM_Z);
    MovementAction action(bot);
    Allowed(Send(action, PAST_X, PAST_Y, 90.9f, Way::Exact), bot, PAST_X, PAST_Y, 90.9f,
            "an exact spot just past the edge of a floor 100 yd down");
    check(same(bot.orders[0].end.x, 148.0f) && same(bot.orders[0].end.z, 90.9f), "the bot stops at the deep edge");
}

// A room whose navmesh takes the long way round, 100 yd over the terrain. The search looks from 8 yd below the asked
// height too, there from under the floor, and finds the terrain: the straight line to it is the shorter path.
World LongWayRound()
{
    World made;
    made.terrain = ROOM_Z - 100.0f;
    made.floors[0].detour = 200.0f;
    return made;
}
void StepAlong(float asked, float chosen, char const* what,
               MovementPriority priority = MovementPriority::MOVEMENT_COMBAT)
{
    Player bot(280.0f, BOT_Y, ROOM_Z);
    MovementAction action(bot);
    Allowed(Send(action, 290.0f, BOT_Y, asked, Way::Search, priority), bot, 290.0f, BOT_Y, chosen, what);
}
void WalkInsteadOfTheLine()
{
    for (float asked : { ROOM_Z + 1.0f, ROOM_Z - 5.0f })  // the search finds the floor first, or second
    {
        world = LongWayRound();
        StepAlong(asked, ROOM_Z, "the walk on the navmesh, not the line to the terrain");
    }
    for (float detour : { 150.0f, 250.0f })
    {
        world = LongWayRound();
        world.floors.push_back({ 165.0f, 400.0f, 800.0f, 1100.0f, 198.0f, true, true, 1 });
        world.floors.back().detour = detour;
        StepAlong(ROOM_Z + 1.0f, detour < 200.0f ? 198.0f : ROOM_Z, "the shorter of two walks on the navmesh");
    }
}
void LineStillWins()
{
    // Where the line is not refused, the search's own choice stands.
    world = LongWayRound();
    float const terrain = world.terrain;
    StepAlong(ROOM_Z + 1.0f, terrain, "a forced move takes the line", MovementPriority::MOVEMENT_FORCED);
    world.dungeon = false;
    StepAlong(ROOM_Z + 1.0f, terrain, "outside dungeons and raids the line is taken");
    world = LongWayRound();
    world.floors.push_back({ 165.0f, 400.0f, 800.0f, 1100.0f, 137.0f, true, false, 0 });
    StepAlong(ROOM_Z + 1.0f, 137.0f, "a line to a built floor the navmesh lacks is taken");
}
void WaterJustBelow()
{
    // A lake as deep as the terrain, its surface 5 yd below the bot and not on the navmesh.
    world.water = ROOM_Z - 5.0f;
    Player bot(BOT_X, BOT_Y, ROOM_Z);
    MovementAction action(bot);
    Allowed(Send(action, PAST_X, PAST_Y, ROOM_Z, Way::Exact), bot, PAST_X, PAST_Y, ROOM_Z,
            "a step down to the water, however deep it is");
}
void ForcedMove()
{
    for (Way way : { Way::Search, Way::Exact })
    {
        Player bot(BOT_X, BOT_Y, ROOM_Z);
        MovementAction action(bot);
        Allowed(Send(action, PAST_X, PAST_Y, UNDER_THE_MAP, way, MovementPriority::MOVEMENT_FORCED), bot, PAST_X,
                PAST_Y, UNDER_THE_MAP, "a raid strategy's forced drop");
    }
}
void SmallStepDown()
{
    for (Way way : { Way::Search, Way::Exact })
        for (float drop : { 5.0f, 23.0f, 29.0f })  // 23: as far as Al'ar's platforms stand over the ground
        {
            world.terrain = ROOM_Z - drop;
            Player bot(BOT_X, BOT_Y, ROOM_Z);
            MovementAction action(bot);
            Allowed(Send(action, PAST_X, PAST_Y, world.terrain, way), bot, PAST_X, PAST_Y, world.terrain,
                    "a step down off the navmesh");
        }
}
void LedgeTheNavmeshLacks()
{
    for (Way way : { Way::Search, Way::Exact })
    {
        world = World();
        world.floors.push_back({ 100.0f, 165.0f, 800.0f, 1100.0f, ROOM_Z - 40.0f, true, false, 0 });
        Player bot(BOT_X, BOT_Y, ROOM_Z);
        MovementAction action(bot);
        Allowed(Send(action, PAST_X, PAST_Y, ROOM_Z - 40.0f, way), bot, PAST_X, PAST_Y, ROOM_Z - 40.0f,
                "a built floor or platform 40 yd down");
    }
}
void Outdoors()
{
    world.dungeon = false;
    world.terrain = ROOM_Z - 60.0f;
    for (Way way : { Way::Search, Way::Exact })
    {
        Player bot(BOT_X, BOT_Y, ROOM_Z);
        MovementAction action(bot);
        Allowed(Send(action, PAST_X, PAST_Y, world.terrain, way), bot, PAST_X, PAST_Y, world.terrain,
                "a cliff in the open world or a battleground");
    }
}
void UpwardMove()
{
    world.terrain = ROOM_Z + 60.0f;
    Player bot(BOT_X, BOT_Y, ROOM_Z);
    MovementAction action(bot);
    Allowed(Send(action, PAST_X, PAST_Y, world.terrain, Way::Exact), bot, PAST_X, PAST_Y, world.terrain,
            "a move up is no fall");
}
void FlyingAndSwimming()
{
    Player flyer(BOT_X, BOT_Y, ROOM_Z);
    flyer.flying = true;
    MovementAction fly(flyer);
    Allowed(Send(fly, PAST_X, PAST_Y, 100.0f, Way::Search), flyer, PAST_X, PAST_Y, 100.0f, "a flying bot");
    Player swimmer(BOT_X, BOT_Y, ROOM_Z);
    swimmer.swimming = true;
    MovementAction swim(swimmer);
    Allowed(Send(swim, PAST_X, PAST_Y, 100.0f, Way::Search), swimmer, PAST_X, PAST_Y, 100.0f, "a swimming bot");
    Player winged(BOT_X, BOT_Y, ROOM_Z);
    winged.canFly = true;
    MovementAction takeOff(winged);
    Allowed(Send(takeOff, PAST_X, PAST_Y, 100.0f, Way::Exact), winged, PAST_X, PAST_Y, 100.0f,
            "a bot that can fly, still on its feet");
}
void DiveIntoALake()
{
    // A lake 40 yd deep west of the room, its surface on the navmesh. The generator gives a dive a straight line.
    world.terrain = 150.0f;
    world.water = ROOM_Z;
    world.floors.push_back(OpenGround(ROOM_Z));
    world.floors.back().group = 1;
    Player diver(160.0f, BOT_Y, 190.0f);
    MovementAction dive(diver);
    Allowed(Send(dive, 143.0f, PAST_Y, 150.0f, Way::Exact), diver, 143.0f, PAST_Y, 150.0f, "a bot in the water");
    Player dry(BOT_X, BOT_Y, ROOM_Z);
    MovementAction shore(dry);
    Allowed(Send(shore, PAST_X, PAST_Y, 150.0f, Way::Exact), dry, PAST_X, PAST_Y, 150.0f, "a bot on the shore");
}
void InAVehicle()
{
    Unit base(BOT_X, BOT_Y, ROOM_Z);
    Vehicle vehicle;
    vehicle.base = &base;
    Player bot(BOT_X, BOT_Y, ROOM_Z);
    bot.vehicle = &vehicle;
    MovementAction action(bot);
    Allowed(Send(action, PAST_X, PAST_Y, ROOM_Z, Way::Search), bot, PAST_X, PAST_Y, ROOM_Z, "a vehicle's own move");
    check(bot.orders[0].unit == &base, "the vehicle moves, not the bot");
}
// Where the bot itself has no navmesh under it, "off the navmesh" says nothing about the spot it is sent to.
void MapWithoutNavmesh()
{
    world.navmesh = false;
    world.terrain = ROOM_Z - 40.0f;
    Player bot(BOT_X, BOT_Y, ROOM_Z);
    MovementAction action(bot);
    Allowed(Send(action, PAST_X, PAST_Y, world.terrain, Way::Search), bot, PAST_X, PAST_Y, world.terrain,
            "a map without a navmesh");
}
void BotOffTheNavmesh()
{
    world.terrain = 120.0f;
    world.floors[0].meshed = false;
    world.floors.push_back(OpenGround(120.0f));
    Player bot(BOT_X, BOT_Y, ROOM_Z);
    MovementAction action(bot);
    Allowed(Send(action, PAST_X, PAST_Y, 120.0f, Way::Exact), bot, PAST_X, PAST_Y, 120.0f,
            "a bot on a floor the navmesh lacks comes down to real ground");
}
void BotInTheAir()
{
    // Knocked 15 yd up, or a falling flag that never cleared: the generator gives it a straight line to real ground.
    world.terrain = 150.0f;
    world.floors.push_back(OpenGround(150.0f));
    Player bot(BOT_X, BOT_Y, ROOM_Z + 15.0f);
    bot.falling = true;
    MovementAction action(bot);
    Allowed(Send(action, PAST_X, PAST_Y, 150.0f, Way::Exact), bot, PAST_X, PAST_Y, 150.0f,
            "a bot in the air comes down to real ground");
}

// -- The log.
void OneLineInTenSeconds()
{
    Player bot(BOT_X, BOT_Y, ROOM_Z);
    MovementAction run(bot, "brc skullcracker run");
    MovementAction flee(bot, "flee");
    check(!Send(run, PAST_X, PAST_Y, 195.0f, Way::Search) && logged.size() == 1, "a refused order is logged");
    for (char const* part : { "4711", "brc skullcracker run", "167.4", "934.5", "190.9", "150.4", "933.7", "195.0",
                              "-489.1", "path type 17" })
        check(logged[0].find(part) != std::string::npos, part);
    check(logged[0].find(bot.GetName()) == std::string::npos, "no names in the log");
    Unit boss(176.7f, 934.9f, ROOM_Z);
    check(!run.MoveAway(&boss, 17.0f) && logged.size() == 1, "seven refused directions add no line");
    clockMs += 9999;
    check(!Send(flee, PAST_X, PAST_Y, ROOM_Z, Way::Exact) && logged.size() == 1,
          "another action of the same bot adds none within 10 s");
    Player other(BOT_X, BOT_Y, ROOM_Z);
    other.guid = { 4712 };
    MovementAction others(other);
    check(!Send(others, PAST_X, PAST_Y, ROOM_Z, Way::Search) && logged.size() == 2 &&
              logged[1].find("4712") != std::string::npos,
          "another bot has its own line");
    clockMs += 1;
    check(!Send(flee, PAST_X, PAST_Y, ROOM_Z, Way::Exact) && logged.size() == 3, "after 10 s it is logged again");
}

// -- The cost.
void Costs(int paths, int heights, char const* what)
{
    check(work.paths <= paths && work.heights <= heights, what);
    work = Work();
}
void WhatAnOrderCosts()
{
    float const TO_X = 290.0f;
    Player searching(280.0f, BOT_Y, ROOM_Z);
    MovementAction search(searching);
    check(Send(search, TO_X, BOT_Y, ROOM_Z, Way::Search), "a searched step along the floor");
    Costs(1, 1, "a searched order on the navmesh costs no more than its search");
    Player walking(280.0f, BOT_Y, ROOM_Z);
    MovementAction walk(walking);
    check(Send(walk, TO_X, BOT_Y, ROOM_Z, Way::Exact), "an exact step along the floor");
    Costs(0, 1, "an exact order over deep terrain costs one height and no path");
    Player pushed(280.0f, BOT_Y, ROOM_Z);
    MovementAction push(pushed);
    check(Send(push, TO_X, BOT_Y, ROOM_Z, Way::Exact, MovementPriority::MOVEMENT_FORCED), "a forced step");
    Costs(0, 0, "a forced order costs nothing");
    Player stopped(BOT_X, BOT_Y, ROOM_Z);
    MovementAction stop(stopped);
    check(!Send(stop, PAST_X, PAST_Y, ROOM_Z, Way::Search), "a refused searched order");
    Costs(4, 3, "a refused searched order adds one path to its search's three: the bot's own spot");
    check(!Send(stop, PAST_X, PAST_Y, ROOM_Z, Way::Exact), "a refused exact order");
    Costs(3, 1, "a refused exact order: one height and three paths, to the ground, the asked height and its own spot");
    check(!Send(stop, PAST_X, PAST_Y, UNDER_THE_MAP, Way::Exact), "a refused exact order to the ground itself");
    Costs(2, 1, "asked for the ground's own height, it builds no path twice");
    world.terrain = ROOM_Z - 20.0f;
    Player level(280.0f, BOT_Y, ROOM_Z);
    MovementAction stroll(level);
    check(Send(stroll, TO_X, BOT_Y, ROOM_Z, Way::Exact), "an exact step with the terrain 20 yd below");
    Costs(0, 0, "with no deep terrain below, an exact order costs nothing");
    world = World();
    world.dungeon = false;
    Player outside(280.0f, BOT_Y, ROOM_Z);
    MovementAction roam(outside);
    check(Send(roam, TO_X, BOT_Y, ROOM_Z, Way::Exact), "an exact step outdoors");
    Costs(0, 0, "outside dungeons and raids an exact order costs nothing");
}

int failures = 0;
void Case(char const* name, void (*body)())
{
    world = World();
    sPlayerbotAIConfig = PlayerbotAIConfig();
    logged.clear();
    work = Work();
    clockMs = 100000;
    try
    {
        body();
        std::cout << "ok " << name << "\n";
    }
    catch (std::exception const& failure)
    {
        ++failures;
        std::cerr << "FAILED " << name << ": " << failure.what() << "\n";
    }
}
}  // namespace

int main()
{
    Case("searched_height", SearchedHeight);
    Case("exact_on_terrain", ExactOnTerrain);
    Case("exact_at_the_bots_height", ExactAtTheBotsHeight);
    Case("exact_with_spline_paths_off", ExactWithSplinePathsOff);
    Case("forty_yards_down", FortyYardsDown);
    Case("past_the_edge_and_down", PastTheEdgeAndDown);
    Case("no_way_out_stays", NoWayOutStays);
    Case("takes_the_way_out", TakesTheWayOut);
    Case("free_on_the_next_tick", FreeOnTheNextTick);
    Case("way_out_before_the_walk", WayOutBeforeTheWalk);
    Case("the_walk_if_nothing_else", TheWalkIfNothingElse);
    Case("away_on_open_floor", AwayOnOpenFloor);
    Case("deep_on_the_navmesh", DeepOnTheNavmesh);
    Case("second_look_on_the_navmesh", SecondLookOnTheNavmesh);
    Case("step_past_the_edge", StepPastTheEdge);
    Case("step_past_a_deep_edge", StepPastADeepEdge);
    Case("walk_instead_of_the_line", WalkInsteadOfTheLine);
    Case("line_still_wins", LineStillWins);
    Case("water_just_below", WaterJustBelow);
    Case("forced_move", ForcedMove);
    Case("small_step_down", SmallStepDown);
    Case("ledge_the_navmesh_lacks", LedgeTheNavmeshLacks);
    Case("outdoors", Outdoors);
    Case("upward_move", UpwardMove);
    Case("flying_and_swimming", FlyingAndSwimming);
    Case("dive_into_a_lake", DiveIntoALake);
    Case("in_a_vehicle", InAVehicle);
    Case("map_without_navmesh", MapWithoutNavmesh);
    Case("bot_off_the_navmesh", BotOffTheNavmesh);
    Case("bot_in_the_air", BotInTheAir);
    Case("one_line_in_ten_seconds", OneLineInTenSeconds);
    Case("what_an_order_costs", WhatAnOrderCosts);
    std::cout << (failures ? "move below floor: failures above\n" : "move below floor regressions passed\n");
    return failures ? 1 : 0;
}
