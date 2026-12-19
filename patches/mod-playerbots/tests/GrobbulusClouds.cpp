// Game boundaries only. The Grobbulus spot choice and both moves come from the applied module.
#define _USE_MATH_DEFINES
#include <cmath>
#include <cstdint>
#include <iostream>
#include <map>
#include <stdexcept>
#include <string>
#include <vector>

using uint32 = std::uint32_t;

void check(bool pass, char const* what)
{
    if (!pass)
        throw std::runtime_error(std::string("grobbulus cloud regression: ") + what);
}

using ObjectGuid = int;
using GuidVector = std::vector<ObjectGuid>;
enum class MovementPriority { MOVEMENT_IDLE, MOVEMENT_NORMAL, MOVEMENT_COMBAT, MOVEMENT_FORCED };
struct Event
{
};
struct Position
{
    Position(float x = 0.0f, float y = 0.0f, float z = 0.0f) : x(x), y(y), z(z) {}
    float x, y, z;
    float GetPositionX() const { return x; }
    float GetPositionY() const { return y; }
    float GetPositionZ() const { return z; }
    float GetExactDist2d(float ox, float oy) const { return std::hypot(x - ox, y - oy); }
    float GetExactDist2d(Position const* o) const { return GetExactDist2d(o->x, o->y); }
    float GetAngle(Position const* o) const { return std::atan2(o->y - y, o->x - x); }
};
struct Unit : Position
{
    float orientation = 0.0f;
    float reach = 1.5f;
    bool alive = true;
    float GetOrientation() const { return orientation; }
    float GetCombatReach() const { return reach; }
    bool IsAlive() const { return alive; }
};
using Creature = Unit;
struct Player : Unit
{
    uint32 GetMapId() const { return 533; }
};

// The world: every Grobbulus Cloud the map holds, found by entry around a centre.
std::map<ObjectGuid, Creature> world;
Position searchedAround;
float searchedRadius = 0.0f;
namespace EncounterHelpers
{
GuidVector FindCreatureGuidsAround(Player*, Position const& center, float radius, std::vector<uint32> const& entries)
{
    check(entries.size() == 1 && entries.front() == 16363, "the search asks for Grobbulus Cloud only");
    searchedAround = center;
    searchedRadius = radius;
    GuidVector guids;
    for (auto const& [guid, cloud] : world)
        if (center.GetExactDist2d(&cloud) <= radius)
            guids.push_back(guid);
    return guids;
}
}
namespace ObjectAccessor
{
Creature* GetCreature(Player const&, ObjectGuid guid)
{
    auto const found = world.find(guid);
    return found == world.end() ? nullptr : &found->second;
}
}

struct Moves
{
    int sent = 0;
    float x = 0.0f, y = 0.0f;
};
#define AI_VALUE(type, name) this->bossTarget
class MovementAction
{
public:
    bool MoveTo(uint32 mapId, float x, float y, float, bool, bool, bool, bool, MovementPriority priority)
    {
        check(mapId == 533 && priority == MovementPriority::MOVEMENT_COMBAT, "moves at combat priority on the map");
        ++moves.sent;
        moves.x = x;
        moves.y = y;
        return true;
    }
    Player* bot = nullptr;
    Unit* bossTarget = nullptr; // the "boss target" value
    Moves moves;
};
class GrobbulusGoBehindAction : public MovementAction
{
public:
    bool Execute(Event event);
    float distance = 24.0f, delta_angle = float(M_PI) / 8;
};
class GrobbulusMoveAwayAction : public MovementAction
{
public:
    bool Execute(Event event);
    float distance = 18.0f;
};
#include "IsClearOfGrobbulusClouds.inc"
#include "FindClearGrobbulusSpot.inc"
#include "GrobbulusGoBehind.inc"
#include "GrobbulusMoveAway.inc"

namespace
{
constexpr float ROOM_X = 3281.23f;
constexpr float ROOM_Y = -3310.38f;

// A cloud whose reach (its radius, before the bot's own reach and the margin) covers the spot at (x, y).
void CloudOn(ObjectGuid guid, float x, float y, float reach)
{
    Creature cloud;
    cloud.x = x;
    cloud.y = y;
    cloud.reach = reach;
    world[guid] = cloud;
}

bool Near(float a, float b) { return std::fabs(a - b) < 0.01f; }
}

int main()
{
    Player bot;
    Unit boss;
    boss.x = ROOM_X + 20.0f;
    boss.y = ROOM_Y;
    boss.orientation = 0.0f; // facing +x: behind it is -x
    bot.x = ROOM_X;
    bot.y = ROOM_Y;

    // The spot behind the boss (turned by delta_angle), as before, when no cloud is there.
    GrobbulusGoBehindAction behind;
    behind.bot = &bot;
    behind.bossTarget = &boss;
    check(behind.Execute({}) && behind.moves.sent == 1, "clear room: goes behind the boss");
    float const preferred = float(M_PI) + float(M_PI) / 8;
    float const firstX = boss.x + std::cos(preferred) * 24.0f;
    float const firstY = boss.y + std::sin(preferred) * 24.0f;
    check(Near(behind.moves.x, firstX) && Near(behind.moves.y, firstY), "clear room: the old spot");
    check(Near(searchedAround.x, ROOM_X) && Near(searchedAround.y, ROOM_Y) && searchedRadius >= 59.0f,
          "the search covers the room: the 35 yd kite and a cloud 24 yd behind the boss");

    // An old cloud covers that spot: the bot never walks into it, it takes the next spot behind the boss.
    CloudOn(1, firstX, firstY, 6.0f);
    check(behind.Execute({}) && behind.moves.sent == 2, "old cloud: still goes behind the boss");
    check(std::hypot(behind.moves.x - firstX, behind.moves.y - firstY) >= 6.0f + bot.reach + 1.0f,
          "old cloud: the spot is outside the cloud and the bot's own reach");
    check(std::hypot(behind.moves.x - boss.x, behind.moves.y - boss.y) > 23.9f, "old cloud: 24 yd from the boss");
    check(behind.moves.x < boss.x, "old cloud: still behind the boss, never in front of it");

    // The poison reaches the bot's own reach too, and a step to spare: a cloud 3 yd off the spot with a 1 yd reach
    // still covers it.
    world[1].reach = 1.0f;
    world[1].x = firstX + 3.0f;
    check(behind.Execute({}) && std::hypot(behind.moves.x - firstX, behind.moves.y - firstY) > 1.0f,
          "a cloud within the bot's reach of the spot covers it");
    world[1].x = firstX;

    // The cloud's reach grows (15 yd a minute): measured each time, so a grown cloud covers more spots.
    world[1].reach = 40.0f;
    int const sent = behind.moves.sent;
    check(!behind.Execute({}) && behind.moves.sent == sent, "every spot in a cloud: no move into it");
    world[1].alive = false;
    check(behind.Execute({}) && Near(behind.moves.x, firstX), "a gone cloud no longer counts");
    world.clear();

    // Melee with the injection step straight away from the boss, unless a cloud is there.
    bot.x = boss.x - 5.0f;
    bot.y = boss.y;
    GrobbulusMoveAwayAction away;
    away.bot = &bot;
    away.bossTarget = &boss;
    check(away.Execute({}) && Near(away.moves.x, boss.x - 18.0f) && Near(away.moves.y, boss.y),
          "melee: straight away from the boss");
    CloudOn(2, boss.x - 18.0f, boss.y, 4.0f);
    check(away.Execute({}) && away.moves.sent == 2, "melee: cloud on the straight line, still moves away");
    check(std::hypot(away.moves.x - (boss.x - 18.0f), away.moves.y - boss.y) >= 4.0f + bot.reach + 1.0f,
          "melee: outside the cloud");
    check(Near(std::hypot(away.moves.x - boss.x, away.moves.y - boss.y), 18.0f), "melee: 18 yd from the boss");
    bot.x = boss.x - 19.0f; // already far enough: nothing to do, cloud or not
    check(!away.Execute({}) && away.moves.sent == 2, "melee: far enough already");
    std::cout << "grobbulus cloud production-method regressions passed\n";
}
