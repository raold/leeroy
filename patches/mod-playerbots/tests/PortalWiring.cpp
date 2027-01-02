// Patch 0107: a bot follows its master through a portal, and patch 0129: through one that only a script opens. The
// triggers, their strategy, the three actions and the two food checks come from the applied module; the bot, the core's
// handler, the engine and the clock are game boundaries.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <optional>
#include <sstream>
#include <stdexcept>
#include <string>
#include <type_traits>
#include <utility>
#include <vector>

#include "LeeroyStonecorePolicy.h"
#include "PendingPortal.h"
#include "ScriptedPortals.h"

using uint8 = std::uint8_t;
using uint32 = std::uint32_t;

void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "portal regression: " << what << "\n";
    throw std::runtime_error(what);
}

std::string logged;  // the last debug line's values
int logLines = 0;
template <class... Values>
void Log(char const*, char const*, Values const&... values)
{
    std::ostringstream line;
    ((line << values << ' '), ...);
    logged = line.str();
    ++logLines;
}
#define LOG_DEBUG(...) Log(__VA_ARGS__)
constexpr uint32 IN_MILLISECONDS = 1000;
constexpr uint32 CMSG_AREATRIGGER = 0xB4;
enum { FORCED_MOVEMENT_NONE, MOVE_RUN, POWER_MANA, UNIT_STAND_STATE_STAND, BOT_STATE_NON_COMBAT };
enum { GAMEOBJECT_TYPE_SPELLCASTER, GAMEOBJECT_TYPE_GOOBER, SPELL_EFFECT_TELEPORT_UNITS, TRIGGERED_NONE };
enum class BotCheatMask { food };

uint32 clockMs = 1000000;
uint32 getMSTime() { return clockMs; }
struct GameTime
{
    struct Ms { uint32 count() const { return clockMs; } };
    static Ms GetGameTimeMS() { return {}; }  // one value for a whole tick
};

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
struct AreaTriggerTeleport
{
    uint32 target_mapId;
    float target_X, target_Y, target_Z;
};
constexpr uint32 Outside = 571, Dungeon = 960;
constexpr uint32 Portal = 7854, Newer = 7687, Exit = 7755, Upstairs = 702, Downstairs = 704, Tavern = 71;
constexpr uint32 ToSlabhide = 30002, ToEntrance = 30003;  // the Stonecore's teleporters: no row says where they lead
struct ObjectMgr
{
    struct Row { AreaTrigger trigger; bool teleports; AreaTriggerTeleport teleport; };
    std::vector<Row> rows{{{Portal, Outside, 5800.74f, 593.62f, 662.58f}, true, {Dungeon, 1, 1, 1}},
                          {{Newer, Outside, 5700.0f, 493.0f, 650.0f}, true, {Dungeon, 1, 1, 1}},
                          {{Exit, Dungeon, 960.0f, -2460.0f, 180.0f}, true, {Outside, 2, 2, 2}},
                          {{Upstairs, Outside, -9017.0f, 885.0f, 30.0f}, true, {Outside, 3, 3, 3}},
                          {{Downstairs, Outside, -9019.0f, 888.0f, 130.0f}, true, {Outside, 4, 4, 4}},
                          {{Tavern, Outside, 5810.0f, 600.0f, 660.0f}, false, {}},
                          {{ToSlabhide, Dungeon, 853.9f, 999.8f, 317.4f}, false, {}},
                          {{ToEntrance, Dungeon, 1308.0f, 1224.0f, 247.3f}, false, {}}};
    Row const* Find(uint32 id) const
    {
        for (Row const& row : rows)
            if (row.trigger.entry == id)
                return &row;
        return nullptr;
    }
    AreaTrigger const* GetAreaTrigger(uint32 id) const { return Find(id) ? &Find(id)->trigger : nullptr; }
    AreaTriggerTeleport const* GetAreaTriggerTeleport(uint32 id) const
    {
        return Find(id) && Find(id)->teleports ? &Find(id)->teleport : nullptr;
    }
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
    uint32 walks = 0, to = 0;
    void MovePoint(uint32, float x, float y, float z, int, float, float, bool generatePath, bool forceDestination);
};
struct Guid { uint32 GetCounter() const { return 1; } };
struct Place { float x, y, z; };
struct Player
{
    std::optional<Place> at;  // where a test gives one, distances are measured from it
    uint32 map = Outside;
    float distance = 20.0f, toTarget = 500.0f;  // from the trigger, and from where it leads
    bool inside = false, moving = false, sitting = false, fighting = false, alive = true;
    bool teleporting = false, inWorld = true;
    float slack = 0.0f;  // what the core's check was asked with
    WorldSession session{this};
    MotionMaster motion{this};

    uint32 GetMapId() const { return map; }
    Map* GetMap() { return map == Outside ? &outsideMap : &dungeonMap; }
    float GetPositionX() const { return 0; }
    float GetPositionY() const { return 0; }
    float GetPositionZ() const { return 0; }
    float GetDistance(float x, float y, float z) const
    {
        return at ? std::hypot(at->x - x, at->y - y, at->z - z) : x >= 1 && x <= 4 ? toTarget : distance;
    }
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
    bool const scripted = packet.data == ToSlabhide || packet.data == ToEntrance;
    if ((scripted || objectMgr.GetAreaTriggerTeleport(packet.data)) && player->inside && lets)
        player->teleporting = true;
}
void MotionMaster::MovePoint(uint32, float x, float y, float z, int, float, float, bool generatePath, bool force)
{
    to = 0;
    for (ObjectMgr::Row const& row : objectMgr.rows)
        if (x == row.trigger.x && y == row.trigger.y && z == row.trigger.z)
            to = row.trigger.entry;
    check(to != 0, "the walk goes to a trigger's centre");
    check(generatePath && !force, "along the ground, not through walls");
    check(!player->sitting, "the bot stands up before it walks");
    ++walks;
    player->moving = true;
}

// What the "teleport" command looks at first: no game object here teleports.
struct ObjectGuid {};
using GuidVector = std::vector<ObjectGuid>;
struct SpellInfo { bool HasEffect(int) const { return false; } };
struct SpellMgr
{
    static SpellMgr* instance() { static SpellMgr mgr; return &mgr; }
    SpellInfo const* GetSpellInfo(uint32) { return nullptr; }
};
struct SpellCastTargets { void SetUnitTarget(Player*) {} };
struct Spell
{
    Spell(Player*, SpellInfo const*, int) {}
    void prepare(SpellCastTargets*, void*) {}
    void cast(bool) {}
};
struct GameObjectTemplate
{
    int type = 0;
    struct { uint32 spellId = 0; } spellcaster;
    std::string name;
};
struct GameObject
{
    GameObjectTemplate info;
    GameObjectTemplate const* GetGOInfo() const { return &info; }
};

struct PlayerbotAIConfig { uint32 ReactDelay = 100; } sPlayerbotAIConfig;
struct PlayerbotTextMgr
{
    static PlayerbotTextMgr& instance() { static PlayerbotTextMgr mgr; return mgr; }
    std::string GetBotTextOrDefault(std::string, std::string text, std::vector<int>) { return text; }
};
struct RandomPlayerbotMgr
{
    bool pinned = false;
    bool IsPinned(uint32) { return pinned; }
} sRandomPlayerbotMgr;
struct PlayerbotAI
{
    Player* master = nullptr;
    bool canMove = true;
    uint32 slept = 0, wakes = clockMs;
    uint32 waits = 0, hellos = 0;
    Player* GetMaster() { return master; }
    void SetNextCheckDelay(uint32 ms) { slept = ms; wakes = clockMs + ms; }
    void TellError(std::string) { ++waits; }
    void TellMaster(std::string) { ++hellos; }
    void TellMasterNoFacing(std::string) {}
    void ChangeStrategy(std::string, int) {}
    GameObject* GetGameObject(ObjectGuid) { return nullptr; }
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
    GuidVector gameObjects;
    template <class T>
    auto GetValue(std::string const& name)
    {
        if constexpr (std::is_same_v<T, GuidVector>)
            return &gameObjects;
        else
        {
            check(name == "last area trigger", "one value holds the portal");
            return &value;
        }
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
struct WithinAreaTrigger : Action { bool IsActive(); };
struct TeleportAction : Action { bool Execute(Event event); };

struct WorldPacketTrigger
{
    WorldPacketTrigger(PlayerbotAI*, std::string) {}
    virtual ~WorldPacketTrigger() = default;
    virtual void ExternalEvent(WorldPacket& revData, Player*) { packet = revData; triggered = true; }
    virtual void Reset() { triggered = false; }
    WorldPacket packet;
    bool triggered = false;
};
struct NextAction
{
    std::string name;
    float relevance;
    NextAction(std::string name, float relevance) : name(name), relevance(relevance) {}
};
struct TriggerNode
{
    std::string name;
    std::vector<NextAction> actions;
    TriggerNode(std::string name, std::vector<NextAction> actions) : name(name), actions(actions) {}
};
struct PassThroughStrategy
{
    float relevance = 100.0f;
    void InitTriggers(std::vector<TriggerNode*>&) {}
};
struct WorldPacketHandlerStrategy : PassThroughStrategy { void InitTriggers(std::vector<TriggerNode*>& triggers); };

#include "PortalPacketClass.inc"
;
#include "PortalPacketEvent.inc"
#include "PortalPacketReset.inc"
#include "PortalStrategy.inc"
#include "PortalLogEnd.inc"
#include "PortalScriptTookMaster.inc"
#include "PortalWalkTo.inc"
#include "PortalReach.inc"
#include "PortalUse.inc"
#include "PortalTrigger.inc"
#include "PortalWalks.inc"
#include "PortalDrink.inc"
#include "PortalEat.inc"
#include "PortalTeleport.inc"

std::vector<TriggerNode*> const& Nodes()
{
    static std::vector<TriggerNode*> nodes;
    if (nodes.empty())
        WorldPacketHandlerStrategy().InitTriggers(nodes);
    return nodes;
}

enum class Tick
{
    Asleep,
    Held,  // the portal took it: nothing of less weight ran, following for example
    Free
};
struct Waiting
{
    std::string action;
    WorldPacket packet;
    uint32 since;
};
struct World
{
    Player bot, master;
    PlayerbotAI ai;
    AiObjectContext context;
    AreaTriggerPacketTrigger packets{&ai};
    std::vector<Waiting> queue;
    World()
    {
        ai.master = &master;
        sRandomPlayerbotMgr.pinned = false;
        logged.clear();
        logLines = 0;
    }
    template <class T>
    T Make()
    {
        T made{};
        static_cast<Action&>(made) = Action{&bot, &ai, &context};
        return made;
    }
    // His packets reach the bot at the start of a tick, the newest first (PacketHandlingHelper).
    void Hears(uint32 id)
    {
        WorldPacket packet;
        packet << id;
        packets.ExternalEvent(packet, &master);
    }
    bool Do(std::string const& action, Event event)
    {
        if (action == "reach area trigger")
            return Make<ReachAreaTriggerAction>().Execute(event);
        return action == "area trigger" && Make<AreaTriggerAction>().Execute(event);
    }
    // One tick of the bot, by the strategy's own nodes and in its queue's order (Engine::DoNextAction, Queue): one
    // action is done, the oldest first. The others wait up to 5 s, with the packet they came with.
    Tick Think(uint32 laterMs)
    {
        clockMs += laterMs;
        if (int(ai.wakes - clockMs) > 0 || master.teleporting)  // PlayerbotAI::UpdateAI and DoNextAction
            return Tick::Asleep;
        for (TriggerNode const* node : Nodes())
            if ((node->name == "area trigger" && packets.triggered) ||
                (node->name == "within area trigger" && Make<WithinAreaTrigger>().IsActive()))
                for (NextAction const& next : node->actions)
                    if (std::none_of(queue.begin(), queue.end(),
                                     [&next](Waiting const& w) { return w.action == next.name; }))
                        queue.push_back({next.name, packets.packet, clockMs});
        packets.Reset();
        bool held = false;
        while (!held && !queue.empty())
        {
            Waiting const first = queue.front();
            queue.erase(queue.begin());
            held = Do(first.action, Event{first.packet});
        }
        queue.erase(std::remove_if(queue.begin(), queue.end(),
                                   [](Waiting const& w) { return clockMs - w.since >= 5000; }), queue.end());
        return held ? Tick::Held : Tick::Free;
    }
    bool Follows(uint32 id)
    {
        Hears(id);
        return Think(0) == Tick::Held;
    }
    bool Teleport() { return Make<TeleportAction>().Execute(Event()); }
    bool WantsDrink() { return Make<DrinkAction>().isUseful(); }
    bool WantsFood() { return Make<EatAction>().isUseful(); }
    bool Forgot(char const* why)
    {
        return logLines == 1 && logged.find(why) != std::string::npos && WantsDrink() && WantsFood();
    }
};

void TheEdgeIsTheCoresOwn()
{
    World world;
    check(world.Follows(Portal) && world.bot.motion.walks == 1, "the packet starts the walk");
    check(world.bot.motion.to == Portal, "to its trigger");
    check(world.ai.waits == 1, "it says so once");
    check(world.ai.slept <= 1100, "it looks again after a second, however far it has to walk");
    world.master.map = Dungeon;
    world.bot.slack = 1.0f;
    check(world.Think(1100) == Tick::Held, "nothing turns a walking bot round");
    check(world.bot.session.used == 0, "no use before the core lets it");
    check(world.bot.slack == 0.0f, "the core's check is asked without slack");
    world.bot.inside = true;
    check(world.Think(100) == Tick::Held, "it uses the portal");
    check(world.bot.session.used == 1 && world.bot.session.last == Portal, "by the packet its client would send");
    check(world.ai.hellos == 1 && world.bot.teleporting, "it greets once it is through");
    check(logged == "1 7854 entered ", "the reason is logged");
    world.bot.teleporting = false;
    world.bot.map = Dungeon;
    check(world.Think(100) == Tick::Free && world.bot.session.used == 1, "and forgets the portal");
}

void APinnedBotDoesNotGreet()
{
    World world;
    sRandomPlayerbotMgr.pinned = true;
    world.Follows(Portal);
    world.master.map = Dungeon;
    world.bot.inside = true;
    check(world.Think(3000) == Tick::Held && world.bot.teleporting, "it is through");
    check(world.ai.hellos == 0, "without a canned word");
}

void AFightDoesNotKeepItOut()
{
    World world;
    world.Follows(Portal);
    world.master.map = Dungeon;
    world.bot.inside = world.bot.fighting = true;
    world.ai.canMove = false;
    check(world.Think(3000) == Tick::Held && world.bot.teleporting, "fighting and rooted, but in the trigger");
}

void ABotStoppedOnTheWayWalksOn()
{
    World world;
    world.master.map = Dungeon;
    check(world.WantsDrink() && world.WantsFood(), "hungry and thirsty");
    world.bot.sitting = true;
    world.Follows(Portal);  // MovePoint checks that it stood up
    check(!world.WantsDrink() && !world.WantsFood(), "it goes through before it eats or drinks");
    world.bot.moving = false;
    world.bot.distance = 2.0f;
    check(world.Think(1100) == Tick::Held && world.bot.motion.walks == 2, "a stopped walk is sent again");
    check(world.ai.waits == 1, "without another word");
    world.bot.fighting = true;
    check(world.WantsDrink() && world.WantsFood(), "a fight asks the food checks nothing new");
    world.bot.moving = false;
    check(world.Think(2000) == Tick::Free && world.bot.motion.walks == 2, "a fighting bot is not walked off");
    world.bot.fighting = false;
    world.ai.canMove = false;
    check(world.Think(2000) == Tick::Free && world.bot.motion.walks == 2, "nor one that cannot move");
}

void ARefusalIsTriedAgainAndEnds()
{
    World world;
    world.Follows(Upstairs);  // on this map: the master is in reach, and following would lead to him
    world.bot.inside = true;
    world.bot.session.lets = false;
    check(world.Think(3000) == Tick::Held && world.bot.session.used == 1, "refused");
    check(world.Think(100) == Tick::Held, "it waits in the trigger, and does not run after him");
    world.bot.fighting = true;
    check(world.Think(100) == Tick::Free, "a fight goes on meanwhile");
    world.bot.fighting = false;
    for (uint32 i = 0; i < 200; ++i)
        world.Think(100);
    check(world.bot.session.used == 3, "three uses, five seconds apart");
    check(world.ai.hellos == 0, "no greeting from outside");
    check(world.Forgot("refused"), "then it eats and drinks again, and the reason is logged");
}

void TheDeadlineGivesTheFoodBack()
{
    World world;
    world.master.map = Dungeon;
    world.Follows(Portal);  // 20 yd at 7 yd a second: 2857 ms
    world.bot.moving = false;
    world.ai.canMove = false;
    clockMs += 32800;  // and nobody asked the trigger
    check(!world.WantsDrink() && !world.WantsFood(), "30 s after it should have arrived");
    clockMs += 100;
    check(world.WantsDrink() && world.WantsFood(), "a bot is never left unable to drink");
    check(world.Think(100) == Tick::Free && world.bot.motion.walks == 1, "too late to walk on");
    check(world.Forgot("deadline"), "the reason is logged");

    World distant;
    distant.bot.distance = 2000.0f;
    distant.Follows(Portal);
    clockMs += 179900;
    check(!distant.WantsDrink(), "a long way has its time");
    clockMs += 100;
    check(distant.WantsDrink(), "but three minutes at the most");
}

void TheMasterTheCoreRefusedKeepsItsBots()
{
    World world;
    world.Follows(Portal);
    check(world.Think(1100) != Tick::Free, "his teleport may still come");
    world.bot.inside = true;
    check(world.Think(1900) == Tick::Free && world.bot.session.used == 0, "it does not go in without him");
    check(world.Forgot("master here"), "the reason is logged");

    World late;  // one thought between his packet and his teleport
    late.Follows(Portal);
    check(late.Think(1100) != Tick::Free, "still here");
    late.master.map = Dungeon;
    late.bot.inside = true;
    check(late.Think(1900) == Tick::Held && late.bot.teleporting, "the portal was not thrown away");
}

void TheMasterBackOutsideEndsIt()
{
    World world;
    world.master.map = Dungeon;
    world.Follows(Portal);
    world.master.map = Outside;  // out again within the walk, and no thought saw him away
    world.bot.inside = true;
    check(world.Think(3000) == Tick::Free && world.bot.session.used == 0, "it stays with him");
    check(world.Forgot("master here"), "the reason is logged");

    World sixty;
    sixty.bot.distance = 60.0f;  // 8.6 s on the way
    sixty.master.map = Dungeon;
    sixty.Follows(Portal);
    for (uint32 i = 0; i < 40; ++i)
        check(sixty.Think(100) != Tick::Free, "on its way");
    sixty.master.map = Outside;
    for (uint32 i = 0; i < 12; ++i)
        sixty.Think(100);
    check(sixty.Forgot("master here"), "it hears of it within a second, not at the end of its walk");

    World exit;  // his exit's packet says it before the two seconds are over
    exit.master.map = Dungeon;
    exit.Follows(Portal);
    exit.master.map = Outside;
    exit.Hears(Exit);
    exit.Think(1100);
    check(exit.Think(100) == Tick::Free, "the use that waited behind it finds no portal");
    check(exit.Forgot("master here"), "he comes back to the bot's map");
}

void ThePortalThatLeadsBackToTheBotIsNotWalked()
{
    World world;
    world.Follows(Upstairs);
    world.bot.distance = 122.0f;  // to the one upstairs
    world.bot.toTarget = 9.0f;    // where it leads
    world.Hears(Downstairs);
    world.Think(3000);
    check(world.bot.motion.walks == 1, "he comes back down: nobody walks to the far side");
    check(world.Think(100) == Tick::Free, "it follows him");
    check(world.Forgot("master here"), "and the first one is over, for one reason");

    World arena;  // a wide box round the floor that throws who falls into it back to the middle
    arena.bot.distance = 60.0f;
    arena.bot.toTarget = 25.0f;
    arena.Follows(Upstairs);
    check(arena.bot.motion.walks == 0 && arena.WantsDrink(), "it stays on the floor");

    World away;
    away.bot.distance = 25.0f;
    away.bot.toTarget = 60.0f;
    check(away.Follows(Upstairs) && away.bot.motion.walks == 1, "a portal away from the bot is walked");
    away.master.map = Outside;
    away.bot.inside = true;
    check(away.Think(3000) == Tick::Held && away.bot.teleporting, "though he is on the bot's map all the time");
}

void AnotherWayOntoAnotherMapEndsIt()
{
    World world;
    world.ai.master = nullptr;  // nobody to tell it by
    world.Follows(Portal);
    world.bot.map = Dungeon;  // summoned
    world.bot.moving = false;
    check(world.Think(3000) == Tick::Free && world.bot.motion.walks == 1, "no walk to a place on the map it left");
    check(world.Forgot("other map"), "nothing holds it back, and the reason is logged");
}

// The leader crosses more than one trigger while the bot sleeps or he loads. One of them waits for the bot.
void TheNewestPortalWaitsForTheBot()
{
    World batch;
    batch.Hears(Portal);  // the newest first
    batch.Hears(Tavern);
    batch.Think(0);
    check(batch.bot.motion.to == Portal, "in one tick: an older trigger does not take the portal's place");

    World two;
    two.Hears(Newer);
    two.Hears(Portal);
    two.Think(0);
    check(two.bot.motion.to == Newer, "in one tick: the newer of two portals");

    World inside;
    inside.Hears(Portal);
    inside.master.teleporting = true;
    check(inside.Think(100) == Tick::Asleep, "he loads");
    inside.master.teleporting = false;
    inside.master.map = Dungeon;
    inside.Hears(Tavern);
    inside.Think(0);
    check(inside.bot.motion.to == Portal, "a trigger he crosses behind it does not either");

    World later;
    later.Hears(Tavern);
    clockMs += 100;
    later.Hears(Portal);
    clockMs += 100;
    later.Hears(Newer);
    later.Think(0);
    check(later.bot.motion.to == Newer, "ticks apart: the last portal");
    later.Hears(Tavern);
    later.Think(3000);
    check(later.bot.session.last == Tavern, "and the next trigger is heard again");
}

// He types "teleport" when following by itself has failed: the command knows the portal until it is used or replaced.
void TheTeleportCommandStillKnowsThePortal()
{
    World refused;
    check(!refused.Teleport() && refused.ai.waits == 1, "no portal yet, and it says so");
    refused.master.map = Dungeon;
    refused.Follows(Portal);
    clockMs += 1100;
    refused.Follows(Newer);
    refused.bot.inside = true;
    refused.bot.session.lets = false;
    for (uint32 i = 0; i < 200; ++i)
        refused.Think(100);
    check(refused.bot.session.used == 3, "refused three times");
    refused.bot.session.lets = true;
    check(refused.Teleport() && refused.bot.teleporting, "then the command still takes it through");
    check(refused.bot.session.used == 4 && refused.bot.session.last == Newer, "through the newer of two");
    check(!refused.Teleport() && refused.bot.session.used == 4, "once");

    World late;
    late.master.map = Dungeon;
    late.Follows(Portal);
    late.bot.moving = false;
    late.ai.canMove = false;
    late.Think(40000);
    late.bot.inside = true;
    check(late.Teleport() && late.bot.teleporting, "after the deadline as well");

    World through;
    through.master.map = Dungeon;
    through.Follows(Portal);
    through.bot.inside = true;
    check(through.Think(3000) == Tick::Held && through.bot.teleporting, "it went in by itself");
    check(!through.Teleport(), "so the portal is used");
}

void TheTeleportCommandAndTheWalkDoNotFight()
{
    World early;
    early.master.map = Dungeon;
    early.Follows(Portal);
    check(early.Teleport() && !early.bot.teleporting, "too early: the core refuses");
    early.bot.inside = true;
    check(early.Think(3000) == Tick::Held && early.bot.teleporting, "it walks in all the same");

    World same;  // a portal inside one map
    same.Follows(Upstairs);
    same.bot.inside = true;
    check(same.Teleport() && same.bot.teleporting, "the command takes it through");
    check(logged == "1 702 entered ", "the reason is logged");
    same.bot.teleporting = same.bot.inside = same.bot.moving = false;
    check(same.Think(3000) == Tick::Free && same.bot.motion.walks == 1, "and it does not walk back to the portal");
}

void OtherTriggersAreOnlyPassedOn()
{
    World world;
    check(world.Follows(Tavern) && world.bot.session.used == 1 && world.bot.session.last == Tavern, "passed on");
    check(world.bot.motion.walks == 0, "not walked to");
    check(world.Think(100) == Tick::Free && world.WantsDrink(), "and nothing remembered");
    check(!world.Follows(1), "an unknown trigger is nothing");
    world.bot.map = Dungeon;
    check(world.Follows(Portal) && world.ai.waits == 1, "too far away: it says so");
    check(world.bot.motion.walks == 0, "and does not walk");
}

// Both on the Stonecore's map: the bot at the entrance, its leader in Slabhide's room, where the teleporter took him.
constexpr Place AtEntrance{840.0f, 995.0f, 317.4f}, InHerRoom{1316.0f, 1238.0f, 247.3f};
struct Stonecore : World
{
    Stonecore()
    {
        bot.map = master.map = Dungeon;
        bot.at = AtEntrance;
        master.at = InHerRoom;
    }
    // The leader, so many yards from one place on the straight line to another, and past it if there are more.
    void Runs(Place from, Place to, float yards)
    {
        Place const way{to.x - from.x, to.y - from.y, to.z - from.z};
        float const part = yards / std::hypot(way.x, way.y, way.z);
        master.at = Place{from.x + part * way.x, from.y + part * way.y, from.z + part * way.z};
    }
};
constexpr Place OnTheTeleporter{853.9f, 999.8f, 317.4f}, WhereItLeads{1310.539f, 1230.38f, 247.286f};
constexpr uint32 LongestRestMs = 27000;
constexpr float RunMeanwhile = 190.0f;  // 7 yd a second for as long

// mod-leeroy's script takes a player there, and the bots have to look for him at that place, each of the two by its id.
void BothLeadWhereTheirScriptSays()
{
    for (uint32 teleporter : {ToSlabhide, ToEntrance})
    {
        ScriptedPortal const* known = FindScriptedPortal(teleporter);
        std::optional<Leeroy::Stonecore::Point> const there = Leeroy::Stonecore::TeleporterArrival(teleporter, true);
        check(known && there && known->x == there->x && known->y == there->y && known->z == there->z,
              "a teleporter leads where mod-leeroy's script takes its players");
    }
    check(!FindScriptedPortal(Portal) && !FindScriptedPortal(Tavern), "and no other trigger is one");
}

void AScriptsTeleporterIsWalked()
{
    for (uint32 teleporter : {ToSlabhide, ToEntrance})
    {
        Stonecore world;
        if (teleporter == ToEntrance)
            std::swap(world.bot.at, world.master.at);
        check(world.Follows(teleporter) && world.bot.motion.to == teleporter, "it walks to the teleporter");
        check(world.bot.session.used == 0 && !world.WantsDrink(), "nothing is sent from where it stands");
        world.bot.inside = true;
        check(world.Think(2900) == Tick::Held && world.bot.teleporting, "and steps on it");
        check(world.bot.session.last == teleporter && logged == "1 " + std::to_string(teleporter) + " entered ",
              "by the packet its client would send, and the reason is logged");
    }

    Stonecore stopped;
    stopped.Follows(ToSlabhide);
    stopped.bot.moving = false;
    check(stopped.Think(1100) == Tick::Held && stopped.bot.motion.walks == 2, "a stopped walk is sent again");

    Stonecore both;
    both.Hears(ToSlabhide);
    both.Hears(Tavern);
    both.Think(0);
    check(both.bot.motion.to == ToSlabhide, "another trigger of his does not take its place");
}

// Until Slabhide is dead it takes nobody anywhere, and the leader crosses it on his way in.
void ATeleporterThatRefusedTheMasterIsNotWalked()
{
    Stonecore refused;
    refused.master.at = OnTheTeleporter;
    check(refused.Follows(ToSlabhide) && refused.bot.motion.walks == 0, "nobody walks to it");
    check(refused.bot.session.used == 1 && refused.bot.session.last == ToSlabhide, "its packet is only passed on");
    check(refused.Think(100) == Tick::Free && refused.WantsDrink() && logLines == 0, "and nothing remembered");

    Stonecore later;
    later.Hears(ToSlabhide);
    later.Runs(OnTheTeleporter, WhereItLeads, RunMeanwhile);
    check(later.Think(LongestRestMs) == Tick::Held && later.bot.motion.walks == 0 && later.bot.session.used == 1,
          "nor does a bot that rested, though he ran on towards Slabhide the whole time");
}

// After a wipe everybody eats and drinks at the entrance. A bot has no turn until it is done, and its leader doesn't
// wait where he arrived.
void ABotThatRestedWalksToItAsWell()
{
    for (Place towards : {Place{1443.0f, 1366.0f, 247.3f}, OnTheTeleporter})  // farther in, or back to the entrance
    {
        Stonecore world;
        world.Hears(ToSlabhide);
        world.ai.wakes = clockMs + LongestRestMs;
        check(world.Think(100) == Tick::Asleep && world.bot.motion.walks == 0, "it rests");
        world.Runs(WhereItLeads, towards, RunMeanwhile);
        check(world.Think(LongestRestMs) == Tick::Held && world.bot.motion.walks == 1 &&
                  world.bot.motion.to == ToSlabhide && world.bot.session.used == 0,
              "it walks to the teleporter 27 s later, 190 yd behind him");
    }

    Stonecore half;
    half.Runs(OnTheTeleporter, WhereItLeads, 254.0f);
    half.Follows(ToSlabhide);
    check(half.bot.motion.walks == 0, "nearer to the teleporter he did not come from it");
    half.Runs(OnTheTeleporter, WhereItLeads, 262.0f);
    half.Follows(ToSlabhide);
    check(half.bot.motion.walks == 1, "nearer to where it leads he did");
}

void ATeleporterThatLeadsToTheBotIsNotWalked()
{
    Stonecore stays;
    stays.bot.at = Place{1322.0f, 1234.0f, 247.3f};
    check(stays.Follows(ToSlabhide) && stays.bot.motion.walks == 0, "he comes back to a bot that stayed in her room");

    Stonecore back;
    back.Follows(ToSlabhide);
    back.master.at = Place{866.0f, 1003.0f, 317.4f};
    back.Hears(ToEntrance);
    back.Think(1100);
    back.Think(100);
    check(back.bot.motion.walks == 1 && back.Forgot("master here"), "nor to the far one, and the first is over");
}

void ATeleporterNeedsTheMasterOnTheBotsMap()
{
    Stonecore outside;
    outside.bot.map = Outside;
    check(outside.Follows(ToSlabhide) && outside.bot.motion.walks == 0 && outside.ai.waits == 0,
          "a bot outside neither walks nor says a word");
    Stonecore gone;
    gone.master.inWorld = false;
    check(gone.Follows(ToSlabhide) && gone.bot.motion.walks == 0, "nor one whose master has left the world");
    Stonecore alone;
    alone.ai.master = nullptr;
    check(alone.Follows(ToSlabhide) && alone.bot.motion.walks == 0, "nor one without a master");
}

int main()
{
    int failed = 0;
    for (void (*test)() : {TheEdgeIsTheCoresOwn, APinnedBotDoesNotGreet, AFightDoesNotKeepItOut,
                           ABotStoppedOnTheWayWalksOn, ARefusalIsTriedAgainAndEnds, TheDeadlineGivesTheFoodBack,
                           TheMasterTheCoreRefusedKeepsItsBots, TheMasterBackOutsideEndsIt,
                           ThePortalThatLeadsBackToTheBotIsNotWalked, AnotherWayOntoAnotherMapEndsIt,
                           TheNewestPortalWaitsForTheBot, TheTeleportCommandStillKnowsThePortal,
                           TheTeleportCommandAndTheWalkDoNotFight, OtherTriggersAreOnlyPassedOn,
                           BothLeadWhereTheirScriptSays, AScriptsTeleporterIsWalked,
                           ABotThatRestedWalksToItAsWell, ATeleporterThatRefusedTheMasterIsNotWalked,
                           ATeleporterThatLeadsToTheBotIsNotWalked, ATeleporterNeedsTheMasterOnTheBotsMap})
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
