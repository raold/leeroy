// Patch 0094: TottElevatorFor and TottElevatorAim come from the applied module. The bot, its leader, its strategies,
// the map's floor and the area trigger tables are game boundaries.
#include <cmath>
#include <cstdint>
#include <iostream>
#include <map>
#include <stdexcept>
#include <string>

#include "TOTTRules.h"

using uint32 = std::uint32_t;

namespace
{
void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "tott elevator regression: " << what << "\n";
    throw std::runtime_error(what);
}

bool same(float a, float b) { return std::fabs(a - b) < 0.01f; }
}  // namespace

#define INVALID_HEIGHT -100000.0f

struct Position
{
    float x;
    float y;
    float z;
    Position(float px, float py, float pz) : x(px), y(py), z(pz) {}
};

struct Map
{
    float ground = INVALID_HEIGHT;
    uint32 askedPhase = 0;
    float askedZ = 0.0f;
    float GetHeight(uint32 phaseMask, float /*x*/, float /*y*/, float z)
    {
        askedPhase = phaseMask;
        askedZ = z;
        return ground;
    }
};

enum BotState
{
    BOT_STATE_COMBAT = 0,
    BOT_STATE_NON_COMBAT = 1
};

struct Player;
struct PlayerbotAI
{
    Player* leader = nullptr;
    bool stayInCombat = false;
    bool stayOutOfCombat = false;
    Player* GetGroupLeader() { return leader; }
    bool HasStrategy(std::string const& name, BotState state) const
    {
        return name == "stay" && (state == BOT_STATE_COMBAT ? stayInCombat : stayOutOfCombat);
    }
};

struct Player
{
    uint32 map = TOTT_MAP_ID;
    uint32 instance = 1;
    bool alive = true;
    bool inCombat = false;
    float z = 0.0f;
    PlayerbotAI* ai = nullptr;
    Map* world = nullptr;
    uint32 phaseMask = 1;
    uint32 GetMapId() const { return map; }
    Map* GetMap() const { return world; }
    uint32 GetPhaseMask() const { return phaseMask; }
    bool IsAlive() const { return alive; }
    bool IsInCombat() const { return inCombat; }
    float GetPositionZ() const { return z; }
    bool IsInMap(Player const* other) const { return map == other->map && instance == other->instance; }
};
#define GET_PLAYERBOT_AI(object) ((object)->ai)

struct AreaTrigger
{
    uint32 entry;
    uint32 map;
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;
    float height = 0.0f;
};
struct AreaTriggerTeleport
{
    uint32 target_mapId;
};
struct ObjectMgr
{
    std::map<uint32, AreaTrigger> triggers;
    std::map<uint32, AreaTriggerTeleport> teleports;
    AreaTrigger const* GetAreaTrigger(uint32 id) const
    {
        auto const found = triggers.find(id);
        return found == triggers.end() ? nullptr : &found->second;
    }
    AreaTriggerTeleport const* GetAreaTriggerTeleport(uint32 id) const
    {
        auto const found = teleports.find(id);
        return found == teleports.end() ? nullptr : &found->second;
    }
};
ObjectMgr objectMgr;
#define sObjectMgr (&objectMgr)

#include "TottElevatorFor.inc"
#include "TottElevatorAim.inc"

int main()
{
    Player bot;
    Player leader;
    PlayerbotAI ai;
    bot.ai = &ai;
    ai.leader = &leader;
    objectMgr.triggers = {{AREATRIGGER_TOTT_ELEVATOR_UP, {AREATRIGGER_TOTT_ELEVATOR_UP, TOTT_MAP_ID}},
                          {AREATRIGGER_TOTT_ELEVATOR_DOWN, {AREATRIGGER_TOTT_ELEVATOR_DOWN, TOTT_MAP_ID}}};
    objectMgr.teleports = {{AREATRIGGER_TOTT_ELEVATOR_UP, {TOTT_MAP_ID}},
                           {AREATRIGGER_TOTT_ELEVATOR_DOWN, {TOTT_MAP_ID}}};

    // R13: a bot left on the other floor takes the area trigger that stands in for the elevator.
    bot.z = 253.7f;
    leader.z = 796.5f;
    check(TottElevatorFor(&bot) == AREATRIGGER_TOTT_ELEVATOR_UP, "R13: left below its leader, a bot goes up");
    bot.z = 796.5f;
    leader.z = 230.5f;
    check(TottElevatorFor(&bot) == AREATRIGGER_TOTT_ELEVATOR_DOWN, "R13: left above its leader, a bot goes down");
    leader.z = 806.0f;
    check(TottElevatorFor(&bot) == 0, "R13: on its leader's floor, a bot stays");
    leader.z = 230.5f;
    ai.leader = &bot;
    check(TottElevatorFor(&bot) == 0, "R13: a bot that leads goes nowhere");
    ai.leader = &leader;
    leader.instance = 2;
    check(TottElevatorFor(&bot) == 0, "R13: nor one whose leader is in another instance");
    leader.instance = 1;
    bot.alive = false;
    check(TottElevatorFor(&bot) == 0, "R13: nor a dead bot");
    bot.alive = true;
    bot.map = leader.map = 0;
    check(TottElevatorFor(&bot) == 0, "R13: nor outside Throne of the Tides");
    bot.map = leader.map = TOTT_MAP_ID;
    auto const triggers = objectMgr.triggers;
    objectMgr.triggers.clear();
    check(TottElevatorFor(&bot) == 0, "R13: without the converted triggers there is no elevator");
    objectMgr.triggers = triggers;
    check(TottElevatorFor(&bot) == AREATRIGGER_TOTT_ELEVATOR_DOWN, "R13: the triggers back, the bot goes down again");

    // A trigger without its teleport row would hold the bot on the platform for good, and a bot told to stay stays.
    auto const teleports = objectMgr.teleports;
    objectMgr.teleports.clear();
    check(TottElevatorFor(&bot) == 0, "R13: a trigger with no teleport row is no elevator");
    objectMgr.teleports = teleports;
    ai.stayOutOfCombat = true;
    check(TottElevatorFor(&bot) == 0, "R13: a bot told to stay stays");
    ai.stayOutOfCombat = false;
    bot.inCombat = true;
    ai.stayInCombat = true;
    check(TottElevatorFor(&bot) == 0, "R13: in combat too, by its combat stay");
    ai.stayInCombat = false;
    check(TottElevatorFor(&bot) == AREATRIGGER_TOTT_ELEVATOR_DOWN, "R13: and goes once the order is lifted");

    // I4: the walk to the elevator aims at the floor under the box's centre, where the platform stands: the lowered box
    // reaches 2 yd below it, so its bottom is no floor.
    Map world;
    bot.world = &world;
    bot.phaseMask = 3;
    AreaTrigger box{AREATRIGGER_TOTT_ELEVATOR_UP, TOTT_MAP_ID};
    box.x = -215.3f;
    box.y = 806.2f;
    box.z = 255.7f;
    box.height = 8.0f;
    world.ground = 253.7f;
    Position const aim = TottElevatorAim(&bot, &box);
    check(same(aim.x, -215.3f) && same(aim.y, 806.2f) && same(aim.z, 253.7f),
          "I4/R13: the bot aims at the platform under the box's centre, not the box's bottom");
    check(same(world.askedZ, 255.7f) && world.askedPhase == 3,
          "I4/R13: the floor is looked up down from the box's centre, in the bot's phase");
    world.ground = INVALID_HEIGHT;
    check(same(TottElevatorAim(&bot, &box).z, 251.7f), "I4/R13: with no floor found, the box's bottom");
    world.ground = -200000.0f;
    check(same(TottElevatorAim(&bot, &box).z, 251.7f), "I4/R13: and with the core's own no-height value, lower still");

    std::cout << "tott elevator: ok\n";
    return 0;
}
