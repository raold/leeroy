// Patch 0107: a bot follows its master through a portal. The trigger, both actions and the two food checks come from
// the applied module; the bot, the core's handler and the clock are game boundaries.
#include <algorithm>
#include <cstdint>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

#include "PendingPortal.h"

using uint8 = std::uint8_t;
using uint32 = std::uint32_t;

void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "portal regression: " << what << "\n";
    throw std::runtime_error(what);
}

#define LOG_DEBUG(...) (void)0
constexpr uint32 IN_MILLISECONDS = 1000;
constexpr uint32 CMSG_AREATRIGGER = 0xB4;
enum { FORCED_MOVEMENT_NONE, MOVE_RUN, POWER_MANA, UNIT_STAND_STATE_STAND };
enum class BotCheatMask { food };

uint32 clockMs = 1000000;
uint32 getMSTime() { return clockMs; }

struct WorldPacket
{
    explicit WorldPacket(uint32 op = 0) : opcode(op) {}
    void rpos(int) {}
    WorldPacket& operator<<(uint32 value) { data = value; return *this; }
    WorldPacket& operator>>(uint32& value) { value = data; return *this; }
    uint32 opcode;
    uint32 data = 0;
};
struct Event
{
    WorldPacket packet;
    WorldPacket& getPacket() { return packet; }
};
struct AreaTrigger
{
    uint32 entry, map;
    float x, y, z;
};
constexpr uint32 Portal = 7854, Tavern = 71, Outside = 571, Dungeon = 960;
struct ObjectMgr
{
    AreaTrigger portal{Portal, Outside, 5800.74f, 593.62f, 662.58f};
    AreaTrigger tavern{Tavern, Outside, 5800.74f, 593.62f, 662.58f};
    AreaTrigger const* GetAreaTrigger(uint32 id) { return id == Portal ? &portal : id == Tavern ? &tavern : nullptr; }
    bool GetAreaTriggerTeleport(uint32 id) { return id == Portal; }
} objectMgr;
ObjectMgr* sObjectMgr = &objectMgr;

struct Map {} outsideMap, dungeonMap;
struct Player;
struct WorldSession
{
    Player* player;
    uint32 used = 0, last = 0;
    bool lets = true;
    void HandleAreaTriggerOpcode(WorldPacket& packet);
};
struct MotionMaster
{
    Player* player;
    uint32 walks = 0;
    template <class... Rest>
    void MovePoint(uint32, float x, float y, float z, Rest...);
};
struct Guid { uint32 GetCounter() const { return 1; } };
struct Player
{
    uint32 map = Outside;
    float distance = 20.0f;  // from the trigger
    bool inside = false, nearby = false, moving = false, sitting = false, fighting = false, alive = true;
    bool teleporting = false, inWorld = true;
    float slack = 0.0f;  // what the core's check was asked with
    WorldSession session{this};
    MotionMaster motion{this};

    uint32 GetMapId() const { return map; }
    Map* GetMap() { return map == Outside ? &outsideMap : &dungeonMap; }
    float GetPositionX() const { return 0; }
    float GetPositionY() const { return 0; }
    float GetPositionZ() const { return 0; }
    float GetDistance(float, float, float) const { return distance; }
    float GetSpeed(int) const { return 7.0f; }
    bool isMoving() const { return moving; }
    bool IsSitState() const { return sitting; }
    void SetStandState(int) { sitting = false; }
    bool IsInCombat() const { return fighting; }
    bool IsAlive() const { return alive; }
    bool IsInWorld() const { return inWorld; }
    bool IsBeingTeleported() const { return teleporting; }
    bool IsInAreaTriggerRadius(AreaTrigger const* at, float delta = 0.0f)
    {
        slack = delta;
        return at->map == map && inside;
    }
    WorldSession* GetSession() { return &session; }
    MotionMaster* GetMotionMaster() { return &motion; }
    Guid GetGUID() const { return {}; }
    uint32 GetMaxPower(int) const { return 100; }
    bool IsFullHealth() const { return false; }
};
void WorldSession::HandleAreaTriggerOpcode(WorldPacket& packet)
{
    ++used;
    last = packet.data;
    if (packet.data == Portal && player->inside && lets)
        player->teleporting = true;
}
template <class... Rest>
void MotionMaster::MovePoint(uint32, float x, float, float, Rest...)
{
    check(x == objectMgr.portal.x, "the walk goes to the trigger's centre");
    check(!player->sitting, "the bot stands up before it walks");
    ++walks;
    player->moving = true;
}

struct PlayerbotAIConfig { uint32 ReactDelay = 100; } sPlayerbotAIConfig;
struct PlayerbotTextMgr
{
    static PlayerbotTextMgr& instance() { static PlayerbotTextMgr mgr; return mgr; }
    std::string GetBotTextOrDefault(std::string, std::string text, std::vector<int>) { return text; }
};
struct RandomPlayerbotMgr { bool IsPinned(uint32) { return false; } } sRandomPlayerbotMgr;
struct PlayerbotAI
{
    Player* master = nullptr;
    bool canMove = true;
    float delay = 0;
    uint32 waits = 0, hellos = 0;
    Player* GetMaster() { return master; }
    void SetNextCheckDelay(uint32 ms) { delay = ms; }
    void TellError(std::string) { ++waits; }
    void TellMaster(std::string) { ++hellos; }
    bool HasCheat(BotCheatMask) { return false; }
};
bool IsSelfBot(Player*) { return false; }
bool IsFullMana(Player*) { return false; }

struct LastMovement
{
    uint32 lastAreaTrigger = 0;
    PendingPortal portal;
};
struct AiObjectContext
{
    LastMovement movement;
    struct Value
    {
        LastMovement* movement;
        LastMovement& Get() { return *movement; }
    } value{&movement};
    template <class T>
    Value* GetValue(std::string const& name)
    {
        check(name == "last area trigger", "one value holds the portal");
        return &value;
    }
};
struct Action
{
    Player* bot;
    PlayerbotAI* botAI;
    AiObjectContext* context;
};
struct PortalAction : Action
{
    bool IsMovingAllowed() { return botAI->canMove; }
    uint32 WalkTo(AreaTrigger const* at);
};
struct ReachAreaTriggerAction : PortalAction { bool Execute(Event event); };
struct AreaTriggerAction : PortalAction { bool Execute(Event event); };
struct UseItemAction : Action { bool WalksToPortal(); };
struct DrinkAction : UseItemAction { bool isUseful(); };
struct EatAction : UseItemAction { bool isUseful(); };
struct WithinAreaTrigger : Action
{
    bool IsActive();
    bool IsPointInAreaTriggerZone(AreaTrigger const*, uint32, float, float, float, float)  // the module's old own check
    {
        return bot->inside || bot->nearby;
    }
};

#include "PortalWalkTo.inc"
#include "PortalReach.inc"
#include "PortalUse.inc"
#include "PortalTrigger.inc"
#include "PortalWalks.inc"
#include "PortalDrink.inc"
#include "PortalEat.inc"

struct World
{
    Player bot, master;
    PlayerbotAI ai;
    AiObjectContext context;
    World() { ai.master = &master; }
    template <class T>
    T Make()
    {
        T made{};
        static_cast<Action&>(made) = Action{&bot, &ai, &context};
        return made;
    }
    bool Reach(uint32 id)
    {
        Event event;
        event.packet << id;
        return Make<ReachAreaTriggerAction>().Execute(event);
    }
    // One thought: whether the portal took it, so that nothing of less weight ran.
    bool Think(uint32 laterMs)
    {
        clockMs += laterMs;
        return Make<WithinAreaTrigger>().IsActive() && Make<AreaTriggerAction>().Execute(Event());
    }
    bool WantsDrink() { return Make<DrinkAction>().isUseful(); }
    bool WantsFood() { return Make<EatAction>().isUseful(); }
};

void TheEdgeIsTheCoresOwn()
{
    World world;
    check(world.Reach(Portal) && world.bot.motion.walks == 1, "the packet starts the walk");
    check(world.ai.waits == 1, "it says so once");
    check(world.ai.delay >= 2900 && world.ai.delay <= 3100, "it thinks again when it should be there");
    world.master.map = Dungeon;
    world.bot.nearby = true;  // half a yard before the box: the core would refuse
    world.bot.slack = 1.0f;
    check(world.Think(3000), "nothing turns a walking bot round");
    check(world.bot.session.used == 0, "no use before the core lets it");
    check(world.bot.slack == 0.0f, "the core's check is asked without slack");
    world.bot.inside = true;
    check(world.Think(100), "it uses the portal");
    check(world.bot.session.used == 1 && world.bot.session.last == Portal, "by the packet its client would send");
    check(world.ai.hellos == 1 && world.bot.teleporting, "it greets once it is through");
    world.bot.teleporting = false;
    world.bot.map = Dungeon;
    check(!world.Think(100) && world.bot.session.used == 1, "and forgets the portal");
}

void ABotStoppedOnTheWayWalksOn()
{
    World world;
    check(world.WantsDrink() && world.WantsFood(), "hungry and thirsty");
    world.bot.sitting = true;
    world.Reach(Portal);  // MovePoint checks that it stood up
    check(!world.WantsDrink() && !world.WantsFood(), "it goes through before it eats or drinks");
    world.bot.moving = false;
    world.bot.distance = 2.0f;
    check(world.Think(3000) && world.bot.motion.walks == 2, "a stopped walk is sent again");
    check(world.ai.waits == 1, "without another word");
    world.bot.fighting = true;
    check(world.WantsDrink() && world.WantsFood(), "a fight asks the food checks nothing new");
    world.bot.moving = false;
    check(!world.Think(2000) && world.bot.motion.walks == 2, "a fighting bot is not walked off");
    world.bot.fighting = false;
    world.ai.canMove = false;
    check(!world.Think(2000) && world.bot.motion.walks == 2, "nor one that cannot move");
}

void ARefusalIsTriedAgainAndEnds()
{
    World world;
    world.Reach(Portal);
    world.bot.inside = true;
    world.bot.session.lets = false;
    for (uint32 i = 0; i < 200; ++i)
        world.Think(100);
    check(world.bot.session.used == 3, "three uses, five seconds apart");
    check(world.ai.hellos == 0, "no greeting from outside");
    check(world.WantsDrink() && world.WantsFood(), "then it eats and drinks again");
    check(world.context.movement.portal.Ended() == PendingPortal::End::Refused, "and the reason is kept");
}

void TheDeadlineGivesTheFoodBack()
{
    World world;
    world.Reach(Portal);
    world.bot.moving = false;
    world.ai.canMove = false;
    clockMs += 40000;  // and nobody asked the trigger
    check(world.WantsDrink() && world.WantsFood(), "a bot is never left unable to drink");
    check(!world.Think(100) && world.bot.motion.walks == 1, "too late to walk on");
}

void TheMasterBackOutsideEndsIt()
{
    World world;
    world.Reach(Portal);
    world.master.teleporting = true;
    check(world.Think(3000), "his loading screen says nothing");
    world.master.teleporting = false;
    world.master.map = Dungeon;
    check(world.Think(100), "he is inside: on it goes");
    world.master.map = Outside;
    world.bot.inside = true;
    check(!world.Think(100) && world.bot.session.used == 0, "he is back: it stays with him");
}

void OtherTriggersAreOnlyPassedOn()
{
    World world;
    check(world.Reach(Tavern) && world.bot.session.used == 1 && world.bot.session.last == Tavern, "passed on");
    check(world.bot.motion.walks == 0 && !world.Think(100) && world.WantsDrink(), "and nothing remembered");
    check(!world.Reach(1), "an unknown trigger is nothing");
    world.bot.map = Dungeon;
    check(world.Reach(Portal) && world.bot.motion.walks == 0 && world.ai.waits == 1, "too far away: said, not walked");
}

int main()
{
    int failed = 0;
    for (void (*test)() : {TheEdgeIsTheCoresOwn, ABotStoppedOnTheWayWalksOn, ARefusalIsTriedAgainAndEnds,
                           TheDeadlineGivesTheFoodBack, TheMasterBackOutsideEndsIt, OtherTriggersAreOnlyPassedOn})
        try
        {
            test();
        }
        catch (std::runtime_error const&)
        {
            ++failed;
        }
    return failed;
}
