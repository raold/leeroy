// Patch 0123: a step away from an enemy or out of a ground effect keeps to the floor the bot stands on. MoveAway,
// MoveFromGroup, Move, FleePosition with its two choices, StepOutOfArea, the rule itself, the steps of Blackrock
// Caverns and the Throne of the Tides and the look for a member on a lower floor come from the applied module. The bot,
// the map with its floors and its mesh, the core's path generator, MoveTo and the clock are game boundaries.
//
// 2026-12-31, Ozumat, seed 61: a hunter came down from the platform to a second floor 7yd below, which no way leads up
// from, and shot at nobody for the rest of the fight. It ran there, to an enemy still falling from high above; no step
// away took it down, and this rule would not have stopped it. A step away does come down like that where the mesh
// reaches a little past the edge of a floor: at ledges in Sunwell, Icecrown, the Black Temple and Ulduar.
#include <algorithm>
#include <cfloat>
#include <cmath>
#include <cstdint>
#include <functional>
#include <iostream>
#include <list>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

#include "NoFloorMesh.h"

using uint32 = std::uint32_t;

namespace
{
void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "step away regression: " << what << "\n";
    throw std::runtime_error(what);
}
}  // namespace

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif
#define INVALID_HEIGHT -100000.0f
constexpr uint32 IN_MILLISECONDS = 1000;
constexpr uint32 MAP_ID = 643;
constexpr float UPPER = 230.0f;
constexpr float LOWER = 223.0f;

enum PathType
{
    PATHFIND_NORMAL = 0x01,
    PATHFIND_SHORTCUT = 0x02,
    PATHFIND_INCOMPLETE = 0x04,
    PATHFIND_NOPATH = 0x08,
    PATHFIND_NOT_USING_PATH = 0x10,
    PATHFIND_SHORT = 0x20,
    PATHFIND_FARFROMPOLY_START = 0x40,
    PATHFIND_FARFROMPOLY_END = 0x80
};
enum class MovementPriority
{
    MOVEMENT_NORMAL,
    MOVEMENT_COMBAT,
    MOVEMENT_FORCED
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

struct Position
{
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;
    Position() = default;
    Position(float atX, float atY, float atZ) : x(atX), y(atY), z(atZ) {}
    float GetPositionX() const { return x; }
    float GetPositionY() const { return y; }
    float GetPositionZ() const { return z; }
    Position GetPosition() const { return *this; }
    void Relocate(float toX, float toY, float toZ) { *this = Position(toX, toY, toZ); }
    static float NormalizeOrientation(float angle)
    {
        float const turn = 2.0f * float(M_PI);
        float const left = std::fmod(angle, turn);
        return left < 0.0f ? left + turn : left;
    }
    float GetAngle(float toX, float toY) const { return NormalizeOrientation(std::atan2(toY - y, toX - x)); }
    float GetAngle(Position const* to) const { return GetAngle(to->x, to->y); }
    float GetExactDist2d(float toX, float toY) const { return std::hypot(toX - x, toY - y); }
    float GetExactDist2d(Position const* to) const { return GetExactDist2d(to->x, to->y); }
    float GetExactDist2d(Position const& to) const { return GetExactDist2d(to.x, to.y); }
    float GetExactDist(float toX, float toY, float toZ) const { return std::hypot(toX - x, toY - y, toZ - z); }
    float GetExactDist(Position const* to) const { return GetExactDist(to->x, to->y, to->z); }
    float GetExactDist(Position const& to) const { return GetExactDist(to.x, to.y, to.z); }
    bool operator!=(Position const& other) const { return x != other.x || y != other.y || z != other.z; }
};

// The room: the floor at each place, the places that the core's collision check calls invalid, where its ray stops at
// the edge of the mesh, and what the mesh knows of the way between two places.
struct Way
{
    int type;
    float length;
    float offBy = 0.0f;  // how far from the place asked for it ends
};
std::function<float(float, float)> ground;
std::function<bool(float, float)> invalid;
std::function<void(float&, float&)> ray;
std::function<Way(Position const&, Position const&)> wayTo;
bool meshUnderBot = true;
int waysAsked = 0;
uint32 now = 0;

struct Unit;
struct Player;
struct Map : MeshedMap
{
    bool dungeon = true;
    bool IsDungeon() const { return dungeon; }
    bool CheckCollisionAndGetValidCoords(Player const*, float, float, float, float& x, float& y, float& z,
                                         bool = true) const
    {
        if (invalid(x, y))
            return false;
        ray(x, y);
        z = ground(x, y);
        return true;
    }
};
struct Vehicle
{
};
struct Guid
{
    uint32 counter = 0;
    uint32 GetCounter() const { return counter; }
};
struct Unit : Position
{
    Unit* victim = nullptr;
    uint32 GetMapId() const { return MAP_ID; }
    float GetCombatReach() const { return 1.5f; }
    bool isFrozen() const { return false; }
    bool HasRootAura() const { return false; }
    Unit* GetVictim() const { return victim; }
};
using Creature = Unit;
struct Group;
struct Player : Unit
{
    Map* map = nullptr;
    Guid guid;
    Group* group = nullptr;
    Vehicle* vehicle = nullptr;
    bool alive = true;
    bool flying = false;
    bool swimming = false;
    bool melee = false;
    bool tank = false;
    Map* GetMap() const { return map; }
    Guid GetGUID() const { return guid; }
    Group* GetGroup() const { return group; }
    Vehicle* GetVehicle() const { return vehicle; }
    bool IsAlive() const { return alive; }
    bool IsFlying() const { return flying; }
    bool isSwimming() const { return swimming; }
    bool IsInMap(Player const* other) const { return map == other->map; }
    bool IsWithinMeleeRange(Unit const* target) const { return GetExactDist(target) <= GetMeleeRange(target); }
    float GetMeleeRange(Unit const*) const { return 5.0f; }
    float GetDistance2d(Player const* other) const { return GetExactDist2d(other); }
    float GetMapHeight(float atX, float atY, float) const { return ground(atX, atY); }
    float GetMapWaterOrGroundLevel(float atX, float atY, float) const { return ground(atX, atY); }
};
struct GroupReference
{
    Player* source = nullptr;
    GroupReference* following = nullptr;
    Player* GetSource() { return source; }
    GroupReference* next() { return following; }
};
struct Group
{
    GroupReference* first = nullptr;
    Guid leader;
    GroupReference* GetFirstMember() { return first; }
    Guid GetLeaderGUID() const { return leader; }
};
std::vector<Player*> online;
struct ObjectAccessor
{
    static Player* FindPlayer(Guid guid)
    {
        for (Player* player : online)
            if (player->guid.counter == guid.counter)
                return player;
        return nullptr;
    }
};

class PathGenerator
{
public:
    explicit PathGenerator(Player* owner) : _owner(owner) {}
    bool CalculatePath(float x, float y, float z) { return CalculatePath(_owner->x, _owner->y, _owner->z, x, y, z); }
    bool CalculatePath(float fromX, float fromY, float fromZ, float x, float y, float z, bool = false)
    {
        ++waysAsked;
        Way const way = wayTo({ fromX, fromY, fromZ }, { x, y, z });
        _type = PathType(way.type);
        _length = way.length;
        _end = { x + way.offBy, y, z };
        return true;
    }
    PathType GetPathType() const { return _type; }
    float getPathLength() const { return _length; }
    G3D::Vector3 const& GetActualEndPosition() const { return _end; }

private:
    Player* _owner;
    PathType _type = PATHFIND_NOPATH;
    float _length = 0.0f;
    G3D::Vector3 _end{};
};

struct FleeInfo
{
    Position fromPos;
    float radius;
    float angle;
    uint32 timestamp;
};
struct LastMovement
{
    float lastMoveToX = 0.0f;
    float lastMoveToY = 0.0f;
    float lastMoveToZ = 0.0f;
    uint32 msTime = 0;
    uint32 noFloorStepSaidMs = 0;
};
LastMovement lastMovement;
struct AiObjectContext
{
    struct Value
    {
        LastMovement& Get() { return lastMovement; }
    };
    template <class T>
    Value* GetValue(std::string const& name)
    {
        check(name == "last movement", "a value the test doesn't know");
        return &value;
    }
    Value value;
};
// Why MoveTo sends the bot nowhere, whatever the spot: it can't move, or an earlier order is still under way.
struct Busy
{
    bool held = false;
    bool earlier = false;
    MovementPriority priority = MovementPriority::MOVEMENT_NORMAL;  // the earlier order's
};
Busy busy;
std::list<FleeInfo> fled;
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
std::list<FleeInfo>& ValueOf<std::list<FleeInfo>&>(std::string const& name)
{
    check(name == "recently flee info", "a list the test doesn't know");
    return fled;
}
template <>
Unit* ValueOf<Unit*>(std::string const& name)
{
    check(name == "current target", "a unit the test doesn't know");
    return currentTarget;
}
#define AI_VALUE(type, name) ValueOf<type>(name)

uint32 getMSTime() { return now; }
uint32 getMSTimeDiff(uint32 from, uint32 to) { return to - from; }

std::vector<std::string> said;  // each line's first word and its values
template <class... Args>
void Say(char const*, std::string const& format, Args const&... args)
{
    std::ostringstream line;
    line << format.substr(0, format.find(' '));
    ((line << ' ' << args), ...);
    said.push_back(line.str());
}
#define LOG_INFO(logger, ...) Say(logger, __VA_ARGS__)

struct Config
{
    float FleeDistance = 5.0f;
    float TooCloseDistance = 5.0f;
    float SpellDistance = 30.0f;
} sPlayerbotAIConfig;
struct Event
{
};
class PlayerbotAI
{
public:
    explicit PlayerbotAI(Player* owner) : aiObjectContext(&values), bot(owner) {}
    static bool IsMelee(Player const* player) { return player->melee; }
    static bool IsTank(Player const* player) { return player->tank; }
    void NoteLowerFloor();
    AiObjectContext values;
    AiObjectContext* aiObjectContext;

private:
    Player* bot;
    uint32 lowerFloorAskedMs = 0;
    uint32 lowerFloorSaidMs = 0;
};
#include "StepAwayStruct.inc"
;
struct Step
{
    float x;
    float y;
    float z;
    bool exact;
};
std::vector<Step> steps;

class MovementAction
{
public:
    explicit MovementAction(Player* owner, std::string const& name = "a step") : bot(owner), _name(name) {}
    virtual ~MovementAction() = default;
    std::string const getName() const { return _name; }

    bool MoveAway(Unit* target, float distance = sPlayerbotAIConfig.FleeDistance, bool backwards = false);
    bool MoveFromGroup(float distance);
    bool Move(float angle, float distance, bool away = false);
    bool FleePosition(Position pos, float radius, uint32 minInterval = 1000);
    bool StepOutOfArea(Position const& centre, float radius, std::vector<Position> const& otherAreas = {},
                       uint32 minInterval = 1000);

protected:
    struct CheckAngle
    {
        float angle;
        bool strict;
    };
    bool MoveTo(uint32, float x, float y, float z, bool = false, bool = false, bool = false, bool exact = false,
                MovementPriority priority = MovementPriority::MOVEMENT_NORMAL, bool = false, bool = false)
    {
        if (!MayMoveNow(priority))
            return false;
        steps.push_back({ x, y, z, exact });
        return true;
    }
    Position BestPositionForMeleeToFlee(Position pos, float radius, StepAway& step);
    Position BestPositionForRangedToFlee(Position pos, float radius, StepAway& step);
    void RecordFlee(Position const& pos, float radius, float angle);
    bool CheckLastFlee(float curAngle, std::list<FleeInfo>& infoList);
#include "StepAwayKeepsDeclared.inc"
    bool MayMoveNow(MovementPriority priority);
    bool IsMovingAllowed() { return !busy.held; }
    bool IsWaitingForLastMove(MovementPriority priority) { return busy.earlier && priority <= busy.priority; }
    bool NoStepLeft(StepAway const& step);
    void SayNoFloor(char const* door, uint32& saidMs, float x, float y, float z, float ground);

    Player* bot;

private:
    std::string _name;
};

// Blackrock Caverns, whose steps out of a circle go through MoveToSpot as its walks to a place in the room do.
Position const KARSH_LAVA(3.0f, 0.0f, UPPER);
float const LAVA_RUN = 8.0f;
bool BrcTooCloseToLava(Player*) { return true; }
class BrcMovementAction : public MovementAction
{
public:
    using MovementAction::MovementAction;
    bool MoveToSpot(Position const& to, StepAway* away = nullptr);

protected:
    bool StepOutOf(Position const& center, float radius, StepAway& away);
};
class BrcKarshLavaAction : public BrcMovementAction
{
public:
    using BrcMovementAction::BrcMovementAction;
    bool Execute(Event event);
};

// The Throne of the Tides: the spots beside its hazards, and the one the bot stands in.
namespace TottRules
{
constexpr float STEP_PAST = 1.0f;
}  // namespace TottRules
std::vector<Position> besideHazards;
Creature* standsIn = nullptr;
std::vector<Position> TottHazardSteps(Player*, Creature*& hazard, float& keepOut)
{
    hazard = standsIn;
    keepOut = 4.0f;
    return besideHazards;
}
class TottMovementAction : public MovementAction
{
public:
    using MovementAction::MovementAction;
    bool MoveToSpot(Position const& to, StepAway* away = nullptr);

protected:
    bool MovePathed(Position const& to);
};
class TottLeaveHazardAction : public TottMovementAction
{
public:
    using TottMovementAction::TottMovementAction;
    bool Execute(Event event);
};

#include "NoFloorMeshTile.inc"
#include "NoFloorSay.inc"
#include "StepAwayAngles.inc"
#include "StepAwayPrune.inc"
#include "StepAwayRecord.inc"
#include "StepAwayLast.inc"
#include "StepAwayMay.inc"
#include "StepAwayKeeps.inc"
#include "StepAwayNone.inc"
#include "StepAwayMove.inc"
#include "StepAwayMoveAway.inc"
#include "StepAwayFromGroup.inc"
#include "StepAwayMelee.inc"
#include "StepAwayRanged.inc"
#include "StepAwayFlee.inc"
#include "StepAwayArea.inc"
#include "StepAwayBrcSpot.inc"
#include "StepAwayBrcOut.inc"
#include "StepAwayBrcLava.inc"
#include "StepAwayTottSpot.inc"
#include "StepAwayTottPathed.inc"
#include "StepAwayTottLeave.inc"
#include "StepAwayLowerFloor.inc"

namespace
{
float Straight(Position const& from, Position const& to) { return from.GetExactDist(to); }

// The bot stands in the middle of the platform with an enemy 3yd east of it, so a step back goes west.
struct Scene
{
    Map map;
    Player bot;
    Unit enemy;
    Scene()
    {
        ResetMesh();
        meshUnderBot = true;
        ground = [](float, float) { return UPPER; };
        invalid = [](float, float) { return false; };
        ray = [](float&, float&) {};
        // The two floors of Ozumat's platform: each has the mesh, and nothing leads from one to the other.
        wayTo = [](Position const& from, Position const& to)
        {
            if (!(from != to))
                return Way{ meshUnderBot ? PATHFIND_NORMAL : PATHFIND_NORMAL | PATHFIND_NOT_USING_PATH, 0.0f };
            bool const same = std::fabs(from.z - to.z) <= 3.0f;
            return Way{ int(same ? PATHFIND_NORMAL : PATHFIND_INCOMPLETE), Straight(from, to) };
        };
        waysAsked = 0;
        now = 100000;
        lastMovement = LastMovement();
        busy = Busy();
        fled.clear();
        said.clear();
        steps.clear();
        online.clear();
        besideHazards.clear();
        standsIn = nullptr;
        bot.map = &map;
        bot.guid = { 11 };
        bot.z = UPPER;
        enemy.x = 3.0f;
        enemy.z = UPPER;
        currentTarget = &enemy;
    }
};
// A bot in a group whose other member stands 3yd east of it.
struct Pair : Scene
{
    Player friendly;
    GroupReference second{ &friendly, nullptr };
    GroupReference first{ &bot, &second };
    Group group{ &first, { 11 } };
    Pair()
    {
        friendly.x = 3.0f;
        friendly.map = &map;
        bot.group = &group;
    }
};
void AllLower()
{
    ground = [](float, float) { return LOWER; };
}
bool SaidStep(std::size_t line, std::string const& name)
{
    std::string const first = "move_no_floor step 11 643 ";
    return line < said.size() && said[line].compare(0, first.size(), first) == 0 &&
           said[line].size() > name.size() &&
           said[line].compare(said[line].size() - name.size() - 1, std::string::npos, " " + name) == 0;
}

void AStepBackTakesTheNextAngleOnItsOwnFloor()
{
    Scene s;
    ground = [](float x, float y) { return x < -2.0f && std::fabs(y) < 1.0f ? LOWER : UPPER; };
    MovementAction flee(&s.bot);
    check(flee.MoveAway(&s.enemy) && steps.size() == 1, "one step");
    check(steps[0].z == UPPER && steps[0].exact, "on the bot's own floor");
    check(steps[0].x < -4.0f && std::fabs(std::fabs(steps[0].y) - 1.91f) < 0.1f, "the next angle, still away");
    check(said.empty(), "and nothing to say, since the bot got away");
}

void WithEveryAngleLowerTheBotStaysAndSaysSo()
{
    Scene s;
    AllLower();
    MovementAction flee(&s.bot, "flee");
    check(!flee.MoveAway(&s.enemy) && steps.empty(), "no jump down to get away");
    check(said.size() == 1 && SaidStep(0, "flee"), "it says why, with its action");
    now += 30 * IN_MILLISECONDS;
    check(!flee.MoveAway(&s.enemy) && steps.empty() && said.size() == 1, "once a minute");
    now += 31 * IN_MILLISECONDS;
    check(!flee.MoveAway(&s.enemy) && steps.empty() && said.size() == 2, "and again after it");
}

// The core's ray along the mesh stops at its edge, so a step over the edge only gets shorter. It comes down where the
// mesh reaches a little past the floor: the ground at the edge of the mesh is then the one below.
void TheRayStopsAtTheEdgeOfTheMesh()
{
    auto const edge = [](float& x, float& y)
    {
        if (x >= -2.0f)
            return;
        y *= -2.0f / x;
        x = -2.0f;
    };
    Scene s;
    ray = edge;
    ground = [](float x, float) { return x < -2.05f ? LOWER : UPPER; };
    MovementAction flee(&s.bot);
    check(flee.MoveAway(&s.enemy) && steps.size() == 1, "one step");
    check(std::fabs(steps[0].x + 2.0f) < 0.01f && std::fabs(steps[0].y) < 0.01f && steps[0].z == UPPER,
          "straight away, as far as the floor goes");
    check(waysAsked == 0 && said.empty(), "without a question");
    Scene t;
    ray = edge;
    ground = [](float x, float) { return x < -1.95f ? LOWER : UPPER; };
    MovementAction other(&t.bot);
    check(other.MoveAway(&t.enemy) && steps.size() == 1, "one step here too");
    check(steps[0].x > -1.95f && std::fabs(steps[0].y) > 4.0f && steps[0].z == UPPER, "along the edge, not down");
    check(said.empty(), "and nothing to say");
}

// 4yd down: a ramp has a whole way there, of about the step's own length.
void AStepDownNeedsAWholeWayOfAtMostTwiceItsLength()
{
    struct Case
    {
        Way way;  // its length in steps
        bool goes;
        char const* what;
    };
    for (Case const& at : { Case{ { PATHFIND_NORMAL, 1.0f }, true, "down a ramp" },
                            Case{ { PATHFIND_NORMAL, 1.9f }, true, "round a corner of the stairs" },
                            Case{ { PATHFIND_NORMAL, 2.1f }, false, "the long way round is no step" },
                            Case{ { PATHFIND_INCOMPLETE, 1.0f }, false, "a way that ends before it" },
                            Case{ { PATHFIND_NORMAL | PATHFIND_SHORT, 1.0f }, false, "a way that was cut off" },
                            Case{ { PATHFIND_NOPATH, 1.0f }, false, "no way" },
                            Case{ { PATHFIND_NORMAL | PATHFIND_NOT_USING_PATH, 1.0f }, false, "a line, not a way" },
                            Case{ { PATHFIND_NORMAL, 1.0f, 2.1f }, false, "a way to somewhere else" },
                            Case{ { PATHFIND_NORMAL, 1.0f, 1.9f }, true, "a way to a spot beside it" } })
    {
        Scene s;
        ground = [](float, float) { return UPPER - 4.0f; };
        wayTo = [&](Position const& from, Position const& to)
        {
            if (!(from != to))
                return Way{ PATHFIND_NORMAL, 0.0f };
            return Way{ at.way.type, at.way.length * Straight(from, to), at.way.offBy };
        };
        MovementAction flee(&s.bot);
        check(flee.MoveAway(&s.enemy) == at.goes && steps.empty() != at.goes, at.what);
    }
}

void MoreThanThreeYardsDownIsAnotherFloor()
{
    Scene s;
    ground = [](float, float) { return UPPER - 3.1f; };
    MovementAction flee(&s.bot);
    check(!flee.MoveAway(&s.enemy) && steps.empty() && said.size() == 1, "3.1yd down without a way: it stays");
    Scene t;
    ground = [](float, float) { return UPPER - 2.9f; };
    MovementAction other(&t.bot);
    check(other.MoveAway(&t.enemy) && steps.size() == 1 && waysAsked == 0, "2.9yd down it goes");
}

// The map knows no ground there, or it lies higher than the map looks. That is no lower floor, and MoveTo, which looks
// 8yd up too, decides as it always did.
void AHeightThatWasNotFoundIsNoLowerFloor()
{
    for (float missing : { INVALID_HEIGHT, -200000.0f })
    {
        Scene s;
        invalid = [](float, float) { return true; };
        ground = [=](float, float) { return missing; };
        MovementAction flee(&s.bot);
        check(flee.MoveAway(&s.enemy) && steps.size() == 1, "the step goes to MoveTo");
        check(!steps[0].exact && steps[0].z == UPPER, "at the bot's own height, to be searched");
        check(waysAsked == 0 && said.empty(), "without a question");
    }
}

void ABotWithoutAMeshUnderItStepsAsItAlwaysDid()
{
    auto const goes = [](Scene& s, char const* what)
    {
        AllLower();
        MovementAction flee(&s.bot);
        check(flee.MoveAway(&s.enemy) && steps.size() == 1 && steps[0].z == LOWER && said.empty(), what);
    };
    {
        Scene s;
        meshUnderBot = false;
        goes(s, "on a lift");
    }
    {
        Scene s;
        wayTo = [](Position const& from, Position const& to)
        {
            return Way{ from != to ? PATHFIND_INCOMPLETE : PATHFIND_INCOMPLETE | PATHFIND_FARFROMPOLY_START, 0.0f };
        };
        goes(s, "high up in the air");
    }
    {
        Scene s;
        mapHasMesh = false;
        goes(s, "with pathfinding off for the map");
    }
    {
        Scene s;
        tileLoaded = [](int, int) { return false; };
        goes(s, "on a tile that isn't loaded");
    }
    {
        Scene s;
        s.bot.flying = true;
        goes(s, "in flight");
    }
    {
        Scene s;
        s.bot.swimming = true;
        goes(s, "in the water");
    }
    {
        Scene s;
        Vehicle ride;
        s.bot.vehicle = &ride;
        goes(s, "in a vehicle");
    }
}

void AStepOnTheLevelAsksForNoWay()
{
    for (float floor : { UPPER, UPPER + 6.0f, UPPER - 2.9f })
    {
        Scene s;
        ground = [=](float, float) { return floor; };
        MovementAction flee(&s.bot);
        check(flee.MoveAway(&s.enemy) && steps.size() == 1 && steps[0].z == floor, "it goes");
        check(waysAsked == 0 && tilesAsked == 0, "and costs nothing");
    }
}

// Where the collision check finds no exact spot, MoveTo searches for the ground there. It is that ground that counts.
void ASpotWithoutACheckIsJudgedByItsGround()
{
    Scene s;
    invalid = [](float, float) { return true; };
    MovementAction flee(&s.bot);
    check(flee.MoveAway(&s.enemy) && steps.size() == 1 && !steps[0].exact, "it goes on the level");
    Scene t;
    invalid = [](float, float) { return true; };
    AllLower();
    MovementAction other(&t.bot);
    check(!other.MoveAway(&t.enemy) && steps.empty() && said.size() == 1, "and stays above a lower floor");
}

// One angle only: a member who would spread over the edge stays, and the line names who asked for it.
void AStepAwayFromTheGroupKeepsTheFloor()
{
    Pair s;
    MovementAction spread(&s.bot, "spread");
    check(spread.MoveFromGroup(8.0f) && steps.size() == 1 && std::fabs(steps[0].x + 5.0f) < 0.01f, "on the level");
    steps.clear();
    AllLower();
    check(!spread.MoveFromGroup(8.0f) && steps.empty(), "over the edge it stays");
    check(said.size() == 1 && SaidStep(0, "spread"), "and names the spread");
    // Move alone is no step away: a dungeon walks its bots to a boss with it.
    check(spread.Move(0.0f, 5.0f) && steps.size() == 1 && steps[0].z == LOWER, "a way to somebody isn't asked");
}

// Stock's way out of a ground effect weighs a few angles and goes to the farthest from its middle.
void AFleeingBotGoesToTheBestSpotOnItsOwnFloor()
{
    for (bool melee : { true, false })
    {
        Scene s;
        s.bot.melee = melee;
        s.enemy.x = melee ? 3.0f : 20.0f;
        Position const fire(0.0f, -3.0f, UPPER);
        MovementAction leave(&s.bot, "avoid aoe");
        check(leave.FleePosition(fire, 8.0f) && steps.size() == 1 && steps[0].y > 4.9f, "the farthest spot");
        check(fled.size() == 1, "and it is on record");

        Scene t;
        t.bot.melee = melee;
        t.enemy.x = melee ? 3.0f : 20.0f;
        ground = [](float, float y) { return y > 2.0f ? LOWER : UPPER; };
        MovementAction next(&t.bot, "avoid aoe");
        check(next.FleePosition(fire, 8.0f) && steps.size() == 1, "one step");
        check(steps[0].z == UPPER && std::fabs(steps[0].y) < 0.01f, "the farthest on its own floor");
        check(said.empty(), "nothing to say");

        Scene u;
        u.bot.melee = melee;
        u.enemy.x = melee ? 3.0f : 20.0f;
        AllLower();
        MovementAction none(&u.bot, "avoid aoe");
        check(!none.FleePosition(fire, 8.0f) && steps.empty() && fled.empty(), "with none it stays");
        check(said.size() == 1 && SaidStep(0, "avoid aoe"), "and says so");
    }
}

// Out of a cloud: 7yd down over 8yd and more is flatter than the 45 degrees that this step allows.
void AStepOutOfACloudKeepsTheFloor()
{
    Position const cloud(-1.0f, 0.0f, UPPER);
    Scene s;
    currentTarget = nullptr;
    ground = [](float x, float) { return x > 6.0f ? LOWER : UPPER; };
    MovementAction leave(&s.bot, "avoid aoe");
    check(leave.StepOutOfArea(cloud, 8.0f) && steps.size() == 1, "one step");
    check(steps[0].z == UPPER && steps[0].x > 5.0f && std::fabs(steps[0].y) > 6.0f, "the next angle");
    check(said.empty(), "nothing to say");
    Scene t;
    currentTarget = nullptr;
    AllLower();
    MovementAction none(&t.bot, "avoid aoe");
    check(!none.StepOutOfArea(cloud, 8.0f) && steps.empty() && fled.empty(), "with every angle lower it stays");
    check(said.size() == 1 && SaidStep(0, "avoid aoe"), "and says so");
}

// PM, 2026-12-31: the bot stands in the ground effect itself, and every way out of it leads down. It stays and takes
// the damage. Nobody jumps to save themselves.
void NobodyJumpsOutOfAGroundEffect()
{
    Scene s;
    AllLower();
    Creature hazard;
    hazard.x = 1.0f;
    hazard.z = UPPER;
    standsIn = &hazard;
    besideHazards = { { -5.0f, 0.0f, UPPER }, { 0.0f, 5.0f, UPPER } };
    TottLeaveHazardAction leave(&s.bot, "tott leave hazard");
    for (int turn = 0; turn < 3; ++turn)
    {
        check(!leave.Execute(Event()) && steps.empty(), "two spots beside it and seven angles: it stays in it");
        now += IN_MILLISECONDS;
    }
    check(said.size() == 1 && SaidStep(0, "tott leave hazard"), "one line for all of it");
    // Stock's own two tries, one after the other, as AvoidAuraWithDynamicObj asks them.
    Scene t;
    AllLower();
    Position const fire(0.5f, 0.0f, UPPER);
    MovementAction stock(&t.bot, "avoid aoe");
    check(!(stock.StepOutOfArea(fire, 8.0f) || stock.FleePosition(fire, 8.0f)) && steps.empty(), "stock's too");
    check(said.size() == 1, "one line again");
}

void TheThroneTakesTheNextSpot()
{
    Scene s;
    ground = [](float x, float) { return x < -2.0f ? LOWER : UPPER; };
    besideHazards = { { -5.0f, 0.0f, UPPER }, { 0.0f, 5.0f, UPPER } };
    TottLeaveHazardAction leave(&s.bot);
    check(leave.Execute(Event()) && steps.size() == 1 && steps[0].y == 5.0f && steps[0].z == UPPER, "the second");
    check(said.empty(), "nothing to say");
    // A walk to a place in the room is no step away.
    steps.clear();
    check(leave.MoveToSpot({ -5.0f, 0.0f, UPPER }) && steps.size() == 1 && steps[0].z == LOWER, "a walk goes down");
}

void BlackrockTakesTheNextBearing()
{
    Scene s;
    ground = [](float x, float y) { return x < -2.0f && std::fabs(y) < 1.0f ? LOWER : UPPER; };
    BrcKarshLavaAction leave(&s.bot, "brc karsh lava");
    check(leave.Execute(Event()) && steps.size() == 1, "one step out of the lava's reach");
    check(steps[0].z == UPPER && steps[0].x < -4.0f && std::fabs(steps[0].y) > 1.0f, "the next bearing");
    check(said.empty(), "nothing to say");
    steps.clear();
    check(leave.MoveToSpot({ -5.0f, 0.0f, UPPER }) && steps.size() == 1 && steps[0].z == LOWER, "a walk goes down");
    Scene t;
    AllLower();
    BrcKarshLavaAction none(&t.bot, "brc karsh lava");
    check(!none.Execute(Event()) && steps.empty(), "with every bearing lower it stays");
    check(said.size() == 1 && SaidStep(0, "brc karsh lava"), "and says so");
}

// MoveTo sends a bot nowhere that is stunned or still on its way, whatever the spot. It doesn't stay for the floor
// then, so it says nothing: a bot on its good way out would otherwise report "no step left" until it arrives.
void ABotThatMoveToSendsNowhereSaysNothing()
{
    auto const silent = [](Busy const& state, char const* what)
    {
        auto const quiet = [&](bool went)
        { check(!went && steps.empty() && fled.empty() && said.empty() && waysAsked == 0 && tilesAsked == 0, what); };
        Position const fire(0.5f, 0.0f, UPPER);
        Creature hazard;
        hazard.x = 1.0f;
        hazard.z = UPPER;
        {
            Scene s;
            busy = state;
            ground = [](float x, float y) { return x < -2.0f && std::fabs(y) < 1.0f ? LOWER : UPPER; };
            quiet(MovementAction(&s.bot).MoveAway(&s.enemy));
        }
        {
            Scene s;
            busy = state;
            AllLower();
            quiet(MovementAction(&s.bot).MoveAway(&s.enemy));
        }
        {
            Scene s;
            busy = state;
            AllLower();
            quiet(MovementAction(&s.bot).FleePosition(fire, 8.0f));
        }
        {
            Scene s;
            busy = state;
            AllLower();
            quiet(MovementAction(&s.bot).StepOutOfArea(fire, 8.0f));
        }
        {
            Pair s;
            busy = state;
            AllLower();
            quiet(MovementAction(&s.bot).MoveFromGroup(8.0f));
        }
        {
            Scene s;
            busy = state;
            AllLower();
            quiet(BrcKarshLavaAction(&s.bot).Execute(Event()));
        }
        {
            Scene s;
            busy = state;
            AllLower();
            standsIn = &hazard;
            besideHazards = { { -5.0f, 0.0f, UPPER }, { 0.0f, 5.0f, UPPER } };
            quiet(TottLeaveHazardAction(&s.bot).Execute(Event()));
        }
    };
    silent({ true, false, MovementPriority::MOVEMENT_NORMAL }, "a stunned bot");
    silent({ false, true, MovementPriority::MOVEMENT_COMBAT }, "a bot on its way out");
    silent({ false, true, MovementPriority::MOVEMENT_FORCED }, "a bot on a way that nothing outranks");
}

// A step of the fight takes a bot off an ordinary walk, so there it is asked and said. A spread is an ordinary move
// itself and waits for the walk.
void TheQuestionHasThePriorityOfItsStep()
{
    Busy const walking{ false, true, MovementPriority::MOVEMENT_NORMAL };
    Scene s;
    busy = walking;
    AllLower();
    MovementAction flee(&s.bot, "flee");
    check(!flee.MoveAway(&s.enemy) && steps.empty() && said.size() == 1 && SaidStep(0, "flee"), "a step back");
    Scene t;
    busy = walking;
    AllLower();
    BrcKarshLavaAction lava(&t.bot, "brc karsh lava");
    check(!lava.Execute(Event()) && steps.empty() && said.size() == 1, "a step out of the lava's reach");
    Pair u;
    busy = walking;
    AllLower();
    MovementAction spread(&u.bot, "spread");
    check(!spread.MoveFromGroup(8.0f) && steps.empty() && said.empty(), "a spread");
}

// The hunter of seed 61, who stood 7yd below the group: the log shows such a member, once a minute.
struct Below : Scene
{
    Player leader;
    Group group;
    PlayerbotAI ai{ &bot };
    Below()
    {
        bot.z = LOWER;
        leader.x = 5.0f;
        leader.z = UPPER;
        leader.map = &map;
        leader.guid = { 12 };
        group.leader = leader.guid;
        bot.group = &group;
        online = { &bot, &leader };
    }
};
void AMemberOnALowerFloorIsSaid()
{
    Below s;
    std::string const first = "move_lower_floor 11 643 ";
    s.ai.NoteLowerFloor();
    check(said.size() == 1 && said[0].compare(0, first.size(), first) == 0, "it is said");
    int const asked = waysAsked;
    now += 4900;
    s.ai.NoteLowerFloor();
    check(waysAsked == asked, "the mesh is asked once in 5s");
    now += 200;
    s.ai.NoteLowerFloor();
    check(waysAsked > asked && said.size() == 1, "and the line comes once a minute");
    now += 60 * IN_MILLISECONDS;
    s.ai.NoteLowerFloor();
    check(said.size() == 2, "again after it");
}
// Where it was last sent, and how long ago: for seed 61 that would have named the falling enemy's spot at once.
void ItsLineSaysWhereItWasLastSent()
{
    Below s;
    lastMovement.lastMoveToX = -168.2f;
    lastMovement.lastMoveToY = 963.3f;
    lastMovement.lastMoveToZ = 222.7f;
    lastMovement.msTime = now - 2000;
    s.ai.NoteLowerFloor();
    std::string const last = " -168.2 963.3 222.7 2000";
    check(said.size() == 1 && said[0].size() > last.size() &&
              said[0].compare(said[0].size() - last.size(), std::string::npos, last) == 0,
          "the last order's spot and its age");
}
void AMemberIsLookedForWithinFortyYards()
{
    Below s;
    s.leader.x = 39.0f;
    s.ai.NoteLowerFloor();
    check(said.size() == 1, "39yd from the leader it is said");
    Below t;
    t.leader.z = LOWER + 3.1f;
    t.ai.NoteLowerFloor();
    check(said.size() == 1, "and 3.1yd below them");
}
void OnlyAMemberWithoutAWayUpIsSaid()
{
    auto const silent = [](Below& s, char const* what)
    {
        s.ai.NoteLowerFloor();
        check(said.empty(), what);
    };
    for (int type : { int(PATHFIND_NORMAL), PATHFIND_NORMAL | PATHFIND_NOT_USING_PATH, int(PATHFIND_NOPATH),
                      PATHFIND_INCOMPLETE | PATHFIND_FARFROMPOLY_END })
    {
        Below s;
        wayTo = [=](Position const&, Position const&) { return Way{ type, 0.0f }; };
        silent(s, "a way up, or a leader without a floor of the mesh");
    }
    {
        Below s;
        s.leader.z = LOWER + 2.9f;
        silent(s, "on the same floor");
        check(waysAsked == 0, "without a look at the mesh");
    }
    {
        Below s;
        s.leader.x = 41.0f;
        silent(s, "far behind the leader");
        check(waysAsked == 0, "without a look at the mesh");
    }
    {
        Below s;
        s.map.dungeon = false;
        silent(s, "out in the world");
    }
    {
        Below s;
        Map other;
        s.leader.map = &other;
        silent(s, "in another map");
    }
    {
        Below s;
        s.bot.group = nullptr;
        silent(s, "alone");
    }
    {
        Below s;
        s.group.leader = s.bot.guid;
        silent(s, "the leader itself");
    }
    {
        Below s;
        s.bot.alive = false;
        silent(s, "dead");
    }
    {
        Below s;
        s.leader.alive = false;
        silent(s, "a dead leader");
    }
    {
        Below s;
        s.leader.flying = true;
        silent(s, "a leader in flight");
    }
    {
        Below s;
        s.bot.swimming = true;
        silent(s, "a swimmer");
    }
    {
        Below s;
        Vehicle ride;
        s.leader.vehicle = &ride;
        silent(s, "a leader in a vehicle");
    }
}
}  // namespace

int main()
{
    // Each test on its own, so that a run names everything that fails.
    int failed = 0;
    for (void (*test)() : {
             &AStepBackTakesTheNextAngleOnItsOwnFloor,
             &WithEveryAngleLowerTheBotStaysAndSaysSo,
             &TheRayStopsAtTheEdgeOfTheMesh,
             &MoreThanThreeYardsDownIsAnotherFloor,
             &AHeightThatWasNotFoundIsNoLowerFloor,
             &AStepDownNeedsAWholeWayOfAtMostTwiceItsLength,
             &ABotWithoutAMeshUnderItStepsAsItAlwaysDid,
             &AStepOnTheLevelAsksForNoWay,
             &ASpotWithoutACheckIsJudgedByItsGround,
             &AStepAwayFromTheGroupKeepsTheFloor,
             &AFleeingBotGoesToTheBestSpotOnItsOwnFloor,
             &AStepOutOfACloudKeepsTheFloor,
             &NobodyJumpsOutOfAGroundEffect,
             &TheThroneTakesTheNextSpot,
             &BlackrockTakesTheNextBearing,
             &ABotThatMoveToSendsNowhereSaysNothing,
             &TheQuestionHasThePriorityOfItsStep,
             &AMemberOnALowerFloorIsSaid,
             &ItsLineSaysWhereItWasLastSent,
             &AMemberIsLookedForWithinFortyYards,
             &OnlyAMemberWithoutAWayUpIsSaid,
         })
    {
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
    std::cout << "step away tests passed\n";
    return 0;
}
