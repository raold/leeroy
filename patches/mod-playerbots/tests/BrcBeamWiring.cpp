// Patch 0105: the wiring around Corla's posts, compiled from the applied module with fake game boundaries: the
// snapshot of her beams and of the group, the plan for leaving a beam (the one a training observer hears), where a bot
// walks, what holds its stock moves and its casts, and the listener that cuts a cast. Every failing check prints.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <functional>
#include <iostream>
#include <list>
#include <map>
#include <optional>
#include <set>
#include <sstream>
#include <string>
#include <vector>

#include "BRCBeamTurns.h"
#include "BRCRules.h"

using uint8 = std::uint8_t;
using uint32 = std::uint32_t;
using uint64 = std::uint64_t;

namespace
{
int failures = 0;

void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "brc beam wiring regression: " << what << "\n";
    ++failures;
}
}  // namespace

enum BlackrockCavernsIds : uint32
{
    BRC_MAP_ID = 645,
    NPC_CORLA_HERALD_OF_TWILIGHT = 39679,
    NPC_TWILIGHT_ZEALOT = 50284,
    NPC_BRC_INVISIBLE_STALKER = 39842,
    SPELL_EVOLUTION = 75697
};
float const BOSS_RANGE = 100.0f;
float const ZEALOT_RANGE = 60.0f;
float const STALKER_RANGE = 100.0f;
float const POST_REACHED = 1.0f;
float const POST_NEAR = 6.0f;
std::vector<BrcRules::Point> const ZEALOT_SPOTS = { { 585.0278f, 982.8993f },
                                                    { 561.9618f, 983.0191f },
                                                    { 573.4844f, 978.5851f } };

uint32 nowMs = 1000;
uint32 getMSTime() { return nowMs; }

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
};
// A one-liner in the module, so it is faked rather than extracted.
BrcRules::Point PointOf(Position const& at) { return { at.x, at.y }; }

struct ObjectGuid
{
    uint64 raw = 0;
    uint64 GetRawValue() const { return raw; }
    uint64 GetCounter() const { return raw; }
};
struct Aura
{
    int stacks = 0;
    int GetStackAmount() const { return stacks; }
};
struct SpellInfo
{
    uint32 Id = 0;
};
struct Spell
{
};

struct Map;
struct Creature;
std::vector<Creature*> world;

struct Unit
{
    uint32 entry = 0;
    Position at;
    bool alive = true;
    bool inCombat = false;
    Map* map = nullptr;
    uint32 mapId = BRC_MAP_ID;
    std::map<uint32, Aura> auras;

    bool IsAlive() const { return alive; }
    bool IsInCombat() const { return inCombat; }
    uint32 GetMapId() const { return mapId; }
    Map* GetMap() const { return map; }
    Position const& GetPosition() const { return at; }
    float GetPositionX() const { return at.x; }
    float GetPositionY() const { return at.y; }
    float GetPositionZ() const { return at.z; }
    float GetExactDist2d(Position const& other) const { return std::hypot(at.x - other.x, at.y - other.y); }
    float GetExactDist2d(Unit const* other) const { return GetExactDist2d(other->at); }
    Aura* GetAura(uint32 id)
    {
        auto const it = auras.find(id);
        return it == auras.end() || !it->second.stacks ? nullptr : &it->second;
    }
    Creature* FindNearestCreature(uint32 wanted, float range) const;
    void GetCreatureListWithEntryInGrid(std::list<Creature*>& found, uint32 wanted, float range) const;
};
struct Creature : Unit
{
};
Creature* Unit::FindNearestCreature(uint32 wanted, float range) const
{
    Creature* nearest = nullptr;
    for (Creature* creature : world)
        if (creature->entry == wanted && creature->alive && creature->map == map && GetExactDist2d(creature) <= range &&
            (!nearest || GetExactDist2d(creature) < GetExactDist2d(nearest)))
            nearest = creature;
    return nearest;
}
void Unit::GetCreatureListWithEntryInGrid(std::list<Creature*>& found, uint32 wanted, float range) const
{
    for (Creature* creature : world)
        if (creature->entry == wanted && creature->map == map && GetExactDist2d(creature) <= range)
            found.push_back(creature);
}

class PlayerbotAI;
struct Group;
struct Player : Unit
{
    uint64 guid = 0;
    uint32 instance = 1;
    bool tank = false;
    bool heal = false;
    bool ranged = false;
    bool charmed = false;
    Group* group = nullptr;
    PlayerbotAI* ai = nullptr;

    ObjectGuid GetGUID() const { return { guid }; }
    uint32 GetInstanceId() const { return instance; }
    Group* GetGroup() const { return group; }
    bool IsCharmed() const { return charmed; }
};
struct GroupReference
{
    Player* source = nullptr;
    GroupReference* following = nullptr;
    Player* GetSource() const { return source; }
    GroupReference* next() const { return following; }
};
struct Group
{
    std::vector<GroupReference> refs;
    explicit Group(std::vector<Player*> const& members)
    {
        for (Player* member : members)
            refs.push_back({ member, nullptr });
        for (std::size_t i = 0; i + 1 < refs.size(); ++i)
            refs[i].following = &refs[i + 1];
    }
    GroupReference* GetFirstMember() { return refs.empty() ? nullptr : &refs[0]; }
};
struct MapReference
{
    Player* player = nullptr;
    Player* GetSource() const { return player; }
};
struct Map
{
    using PlayerList = std::vector<MapReference>;
    PlayerList players;
    bool walled = false;  // no step ends where it was meant to
    bool ramp = false;    // patch 0118: from above the ramp's foot no straight line reaches the west post's side
    PlayerList const& GetPlayers() const { return players; }
    bool CheckCollisionAndGetValidCoords(Unit const*, float fromX, float fromY, float, float& x, float& y, float&) const
    {
        if (ramp && fromY < 956.8f && x < 575.0f)
        {
            x = fromX - 0.5f;
            y = fromY + 0.5f;
        }
        if (walled)
        {
            x = fromX;
            y = fromY;
        }
        return true;
    }
};

enum BotState
{
    BOT_STATE_COMBAT = 0
};
class PlayerbotAI
{
public:
    static bool IsTank(Player* player) { return player->tank; }
    static bool IsHeal(Player* player) { return player->heal; }
    static bool IsRanged(Player* player) { return player->ranged; }
    bool HasStrategy(std::string const& name, BotState /*state*/) const { return strategies.count(name) > 0; }
    void RequestSpellInterrupt() { ++cuts; }

    std::set<std::string> strategies{ "cata-brc" };
    int cuts = 0;
};
#define GET_PLAYERBOT_AI(object) ((object)->ai)

class Action
{
public:
    virtual ~Action() = default;
};
class MovementAction : public Action {};
class CastSpellAction : public Action {};

struct Beam
{
    Creature* zealot;
    Position source;
};
#include "BrcBeamFreeSpot.inc"
#include "BrcBeamFirstFreeSpot.inc"
#include "BrcBeamStacksOf.inc"
#include "BrcBeamBeams.inc"
#include "BrcBeamLineOf.inc"
#include "BrcBeamPostMembers.inc"
#include "BrcBeamPostsNow.inc"
#include "BrcBeamEscape.inc"
#include "BrcBeamLeavePlan.inc"

// The dojo's patch series, which CI applies before these tests, wraps the plan in Noted (BRCPlanHook.h), which hands
// back the plan it is given. It is inert here.
#if __has_include("BRCPlanHook.h")
#include "BRCPlanHook.h"
BrcRules::MovePlan Noted(Player* /*bot*/, BrcPlanHook::Kind /*kind*/, BrcRules::MovePlan plan) { return plan; }
#endif

#include "BrcEngagedBoss.inc"
#include "BrcBeamMove.inc"
#include "BrcHoldsBeamPost.inc"
#include "BrcWaitsOutEvolution.inc"
#include "BrcCutBeamCasts.inc"
#include "BrcHoldsBeamCasts.inc"

class BrcBeamCastMultiplier
{
public:
    explicit BrcBeamCastMultiplier(Player* player) : bot(player) {}
    float GetValue(Action* action);

private:
    Player* bot;
};
#include "BrcBeamCastMultiplier.inc"

// Patch 0118: the walk itself. The navmesh answers as a case asks, and what the bot is ordered to is kept.
struct
{
    bool BrcBeamPath = true;
} sPlayerbotAIConfig;
namespace G3D
{
struct Vector3
{
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;
};
}  // namespace G3D
enum PathType : uint32
{
    PATHFIND_NORMAL = 0x01,
    PATHFIND_SHORTCUT = 0x02,
    PATHFIND_INCOMPLETE = 0x04,
    PATHFIND_NOPATH = 0x08,
    PATHFIND_NOT_USING_PATH = 0x10,
    PATHFIND_SHORT = 0x20
};
struct Way
{
    uint32 type = PATHFIND_NORMAL;
    G3D::Vector3 end;
    std::vector<G3D::Vector3> points;
    float length = 0.0f;
};
std::function<std::optional<Way>(G3D::Vector3 const& to)> navmesh;  // none: the generator refuses
int paths = 0;
class PathGenerator
{
public:
    explicit PathGenerator(Player const* /*owner*/) {}
    void Clear() { way = Way(); }
    bool CalculatePath(float x, float y, float z, bool /*forceDest*/ = false)
    {
        ++paths;
        std::optional<Way> const made = navmesh({ x, y, z });
        if (made)
            way = *made;
        return made.has_value();
    }
    PathType GetPathType() const { return PathType(way.type); }
    G3D::Vector3 const& GetActualEndPosition() const { return way.end; }
    std::vector<G3D::Vector3> const& GetPath() const { return way.points; }
    float getPathLength() const { return way.length; }

private:
    Way way;
};
// The real one is compiled in BrcEscapeWiring.cpp. Here lava is what lies below her floor.
bool InLavaOrSlime(Player* /*bot*/, G3D::Vector3 const& point) { return point.z < 150.0f; }

std::vector<std::string> logged;
template <class... Args>
void Say(std::string const& text, Args const&... args)
{
    std::ostringstream line;
    line << text;
    ((line << " | " << args), ...);
    logged.push_back(line.str());
}
#define LOG_INFO(channel, ...) Say(__VA_ARGS__)

struct Event
{
};
enum class MovementPriority
{
    MOVEMENT_NORMAL,
    MOVEMENT_COMBAT,
    MOVEMENT_FORCED
};
std::vector<Position> orders;
// Why playerbots refuses an order: the same one was given within 5 s, the bot can't move, an earlier order still runs,
// or something it doesn't say (a module keeps the bot out of a mechanic).
struct
{
    bool again = false;
    bool held = false;
    bool earlier = false;
    bool kept = false;
} busy;
class BrcMovementAction : public Action
{
public:
    explicit BrcMovementAction(Player* player) : bot(player) {}

protected:
    bool MoveToSpot(Position const& to);
    bool MoveTo(uint32 mapId, float x, float y, float z, bool /*idle*/, bool /*react*/, bool /*normalOnly*/,
                bool exactWaypoint, MovementPriority priority)
    {
        check(mapId == bot->GetMapId() && exactWaypoint && priority == MovementPriority::MOVEMENT_COMBAT,
              "a walk of the beams is ordered as before: to the point itself, as a move of the fight");
        bool const refused = busy.again || busy.held || busy.earlier || busy.kept;
        if (!refused)
            orders.push_back({ x, y, z });
        return !refused;
    }
    bool IsDuplicateMove(float /*x*/, float /*y*/, float /*z*/) { return busy.again; }
    bool IsMovingAllowed() { return !busy.held; }
    bool IsWaitingForLastMove(MovementPriority /*priority*/) { return busy.earlier; }
    Player* bot;
};
class BrcCorlaBeamAction : public BrcMovementAction
{
public:
    using BrcMovementAction::BrcMovementAction;
    bool Execute(Event event);
};
#include "BrcWayOnFloor.inc"
#include "BrcBeamWay.inc"
#include "BrcBeamNoWay.inc"
#include "BrcMoveToSpot.inc"
#include "BrcCorlaBeamExecute.inc"

enum AllSpellHook
{
    ALLSPELLHOOK_ON_CAST = 3
};
class AllSpellScript
{
public:
    explicit AllSpellScript(char const* /*name*/, std::vector<AllSpellHook> /*hooks*/ = {}) {}
    virtual ~AllSpellScript() = default;
    virtual void OnSpellCast(Spell* /*spell*/, Unit* /*caster*/, SpellInfo const* /*spellInfo*/, bool /*skipCheck*/) {}
};
#include "BrcEvolutionListener.inc"
;

namespace
{
using BrcRules::MovePlan;

float const FLOOR = 155.4f;
Position const POST_EAST = { 585.03f, 979.9f, FLOOR };
Position const RELIEF_EAST = { 585.03f, 977.9f, FLOOR };
Position const RELIEF_WEST = { 561.96f, 978.02f, FLOOR };
Position const RESTING = { 573.0f, 1000.0f, FLOOR };

// Corla and her two zealots on normal, and a party of five bots: three damage dealers (the first ranged), healer, tank.
struct Pull
{
    Map map;
    Creature corla, east, west, eastSource, westSource;
    Player ranged, second, third, healer, tank;
    PlayerbotAI ais[5];
    std::vector<Player*> party{ &tank, &third, &second, &healer, &ranged };
    Group group{ party };

    explicit Pull(uint32 instance)
    {
        Creature* const creatures[] = { &corla, &east, &west, &eastSource, &westSource };
        uint32 const entries[] = { NPC_CORLA_HERALD_OF_TWILIGHT, NPC_TWILIGHT_ZEALOT, NPC_TWILIGHT_ZEALOT,
                                   NPC_BRC_INVISIBLE_STALKER, NPC_BRC_INVISIBLE_STALKER };
        Position const places[] = { { 573.5f, 967.0f, FLOOR }, { 585.03f, 982.9f, FLOOR }, { 561.96f, 983.02f, FLOOR },
                                    { 585.03f, 904.9f, 178.0f }, { 561.96f, 905.0f, 178.0f } };
        world.clear();
        for (int i = 0; i < 5; ++i)
        {
            creatures[i]->entry = entries[i];
            creatures[i]->at = places[i];
            creatures[i]->map = &map;
            world.push_back(creatures[i]);
        }
        corla.inCombat = true;
        uint64 guid = 0;
        for (Player* member : { &ranged, &second, &third, &healer, &tank })
        {
            member->ai = &ais[guid];
            member->guid = ++guid;
            member->instance = instance;
            member->map = &map;
            member->at = RESTING;
            member->group = &group;
            map.players.push_back({ member });
        }
        ranged.ranged = true;
        healer.heal = true;
        healer.ranged = true;
        tank.tank = true;
    }

    void Stand(Player& bot, Position const& at, int stacks)
    {
        bot.at = at;
        bot.auras[SPELL_EVOLUTION].stacks = stacks;
    }

    // The east post is held by the ranged dealer with these stacks, the west one by the second.
    void Held(int eastStacks, int westStacks)
    {
        Position to;
        Stand(ranged, RELIEF_EAST, 0);
        Stand(second, RELIEF_WEST, 0);
        BrcBeamMove(&ranged, to);
        Stand(ranged, RELIEF_EAST, 1);
        Stand(second, RELIEF_WEST, 1);
        BrcBeamMove(&ranged, to);
        Stand(ranged, POST_EAST, eastStacks);
        Stand(second, { 561.96f, 980.02f, FLOOR }, westStacks);
        BrcBeamMove(&ranged, to);
    }

    MovePlan Plan(Player& bot, Position& to)
    {
        std::vector<Beam> const beams = Beams(&corla);
        return BeamLeavePlan(&bot, beams, PostsNow(&bot, &corla, beams).Of(bot.guid), to);
    }

    // A beam feeds `fed`: 75697, which the target casts on itself.
    void Feeds(Unit& fed, uint32 spell = SPELL_EVOLUTION)
    {
        BrcEvolutionSpellListenerScript listener;
        SpellInfo const info{ spell };
        listener.OnSpellCast(nullptr, &fed, &info, true);
    }
    int Cuts(Player const& bot) const { return bot.ai->cuts; }
};

bool Near(Position const& a, float x, float y) { return std::hypot(a.x - x, a.y - y) < 0.1f; }
}  // namespace

int main()
{
    // The pull: each post gets one dealer, the ranged one first, at the relief spot 5 yd before the zealot. Nobody
    // else goes.
    {
        Pull pull(1);
        Position east, west, to;
        bool const first = BrcBeamMove(&pull.ranged, east) && Near(east, 585.03f, 977.9f);
        bool const next = BrcBeamMove(&pull.second, west) && Near(west, 561.96f, 978.02f);
        check(first && east.z == FLOOR, "the ranged dealer walks to the east relief spot, on the zealots' floor");
        check(next, "the second dealer walks to the west one");
        check(first && !BrcBeamMove(&pull.third, to) && !BrcBeamMove(&pull.healer, to) && !BrcBeamMove(&pull.tank, to),
              "the third dealer, the healer and the tank stay where they are");
        check(first && !BrcHoldsBeamPost(&pull.ranged), "on its way it isn't held on a post");
    }

    // One hand-off as a training observer hears it: Stay on the post, Go once the relief has the beam, Stay out of it.
    {
        Pull pull(2);
        pull.Held(40, 20);
        Position to;
        check(pull.Plan(pull.ranged, to) == MovePlan::Stay && !BrcBeamMove(&pull.ranged, to) &&
                  BrcHoldsBeamPost(&pull.ranged) && !BrcWaitsOutEvolution(&pull.ranged),
              "at 40 stacks the holder keeps its post (Stay)");
        pull.Stand(pull.ranged, POST_EAST, 60);
        check(BrcBeamMove(&pull.third, to) && Near(to, 585.03f, 977.9f), "the third dealer walks in as its relief");
        check(pull.Plan(pull.third, to) == MovePlan::Stay && pull.Plan(pull.ranged, to) == MovePlan::Stay,
              "walking in is no plan to leave, and the holder waits for it (Stay)");
        pull.Stand(pull.ranged, POST_EAST, 65);
        pull.Stand(pull.third, RELIEF_EAST, 1);
        MovePlan const go = pull.Plan(pull.ranged, to);
        check(go == MovePlan::Go && Near(to, 581.03f, 979.9f), "relieved, it leaves, 4 yd to the side (Go)");
        check(go == MovePlan::Go && BrcBeamMove(&pull.ranged, to) && Near(to, 581.03f, 979.9f), "and walks there");
        check(pull.Plan(pull.third, to) == MovePlan::Stay && BrcHoldsBeamPost(&pull.third), "the relief holds on");
        pull.Stand(pull.ranged, { 581.03f, 979.9f, FLOOR }, 65);
        check(pull.Plan(pull.ranged, to) == MovePlan::Stay && go == MovePlan::Go && !BrcBeamMove(&pull.ranged, to),
              "out of the beam it is done (Stay)");
        check(BrcWaitsOutEvolution(&pull.ranged) && !BrcHoldsBeamPost(&pull.ranged),
              "it waits its Evolution out where it stepped");
        check(BrcBeamMove(&pull.third, to) && Near(to, 585.03f, 979.9f), "and the relief steps up to the post");
        pull.Stand(pull.ranged, { 581.03f, 979.9f, FLOOR }, 0);
        check(go == MovePlan::Go && !BrcWaitsOutEvolution(&pull.ranged), "its Evolution gone, it moves freely");
    }

    // Nowhere free beside the beam: Stuck, and stock movement is let go to find a way out.
    {
        Pull pull(3);
        pull.Held(82, 20);
        Position to;
        bool const waits = BrcWaitsOutEvolution(&pull.ranged);
        MovePlan const open = pull.Plan(pull.ranged, to);
        pull.map.walled = true;
        check(open == MovePlan::Go && pull.Plan(pull.ranged, to) == MovePlan::Stuck && !BrcBeamMove(&pull.ranged, to),
              "with nowhere to step it is stuck");
        check(open == MovePlan::Go && waits && !BrcWaitsOutEvolution(&pull.ranged), "and a stuck bot isn't held");
    }

    // The tank takes no turns: in a beam it leaves at 70, as before. Far down the beam's line nobody is in it.
    {
        Pull pull(4);
        Position to;
        pull.Stand(pull.tank, POST_EAST, 69);
        MovePlan const at69 = pull.Plan(pull.tank, to);
        pull.Stand(pull.tank, POST_EAST, 70);
        check(at69 == MovePlan::Stay && pull.Plan(pull.tank, to) == MovePlan::Go, "the tank leaves a beam at 70");
        pull.Held(20, 20);
        pull.Stand(pull.third, { 585.03f, 981.0f, FLOOR }, 0);
        MovePlan const inside = pull.Plan(pull.third, to);
        pull.Stand(pull.third, { 585.03f, 950.0f, FLOOR }, 0);
        check(inside == MovePlan::Go && pull.Plan(pull.third, to) == MovePlan::Stay && !BrcBeamMove(&pull.third, to),
              "a dealer with no duty leaves the beam near the zealot, and is let be far down its line");
    }

    // Who takes turns. A player and a member Corla turned never do; with two dealers left the healer does.
    {
        Pull pull(5);
        Position to;
        pull.ranged.ai = nullptr;
        pull.third.charmed = true;
        bool const second = BrcBeamMove(&pull.second, to) && Near(to, 585.03f, 977.9f);
        bool const healer = BrcBeamMove(&pull.healer, to) && Near(to, 561.96f, 978.02f);
        check(second && healer, "one bot dealer left: it and the healer take the posts");
        check(second && !BrcBeamMove(&pull.third, to), "a turned member is given none");
        pull.ranged.ai = &pull.ais[0];
        pull.second.alive = false;
        pull.ranged.alive = false;
        nowMs += 6000;
        check(second && !BrcBeamMove(&pull.healer, to), "with no dealer the healer heals");
    }

    // A bot decides nothing during a cast, so the stack that must move it cuts the cast.
    {
        Pull pull(6);
        pull.Stand(pull.third, RESTING, 9);  // so nobody is free to relieve the ranged dealer
        pull.Held(81, 20);
        pull.Feeds(pull.ranged);
        int const at81 = pull.Cuts(pull.ranged);
        pull.Stand(pull.ranged, POST_EAST, 82);
        pull.Feeds(pull.ranged, 75676);
        int const other = pull.Cuts(pull.ranged);
        pull.Feeds(pull.ranged);
        int const others =
            pull.Cuts(pull.second) + pull.Cuts(pull.third) + pull.Cuts(pull.healer) + pull.Cuts(pull.tank);
        check(at81 == 0 && other == 0 && pull.Cuts(pull.ranged) == 1, "a cast begun before 82 stacks is cut at 82");
        check(pull.Cuts(pull.ranged) == 1 && others == 0, "nobody else's cast is cut");
    }
    {
        Pull pull(7);
        pull.Held(60, 20);
        pull.Feeds(pull.west);  // any stack will do, a zealot's own too
        pull.Feeds(pull.ranged);
        pull.Feeds(pull.second);
        int const others = pull.Cuts(pull.ranged) + pull.Cuts(pull.second) + pull.Cuts(pull.healer);
        check(pull.Cuts(pull.third) == 1, "a dealer called as relief has its cast cut, once");
        check(pull.Cuts(pull.third) == 1 && others == 0, "the holder, the other post's and the healer keep theirs");
        CastSpellAction cast;
        MovementAction walk;
        BrcBeamCastMultiplier third(&pull.third), second(&pull.second);
        check(BrcHoldsBeamCasts(&pull.third) && third.GetValue(&cast) == 0.0f && third.GetValue(&walk) == 1.0f,
              "it walks before it casts again");
        check(third.GetValue(&cast) == 0.0f && !BrcHoldsBeamCasts(&pull.second) && second.GetValue(&cast) == 1.0f,
              "a holder casts on");
        bool const held = BrcHoldsBeamCasts(&pull.third);
        pull.corla.inCombat = false;
        check(held && !BrcHoldsBeamCasts(&pull.third) && third.GetValue(&cast) == 1.0f, "her fight over, it casts");
    }
    {
        Pull pull(8);
        pull.third.alive = false;
        pull.Held(60, 20);
        pull.Feeds(pull.ranged);
        Position to;
        bool const called = BrcBeamMove(&pull.healer, to);
        check(called && pull.Cuts(pull.healer) == 0 && !BrcHoldsBeamCasts(&pull.healer),
              "the healer called as relief finishes its heal");
        pull.Stand(pull.healer, RELIEF_EAST, 1);
        BrcBeamMove(&pull.healer, to);
        pull.Stand(pull.ranged, RESTING, 61);
        pull.Stand(pull.healer, POST_EAST, 56);
        pull.Feeds(pull.healer);
        int const at56 = pull.Cuts(pull.healer);
        pull.Stand(pull.healer, POST_EAST, 57);
        pull.Feeds(pull.healer);
        check(at56 == 0 && pull.Cuts(pull.healer) == 1, "the healer holding a post has its heal cut at 57");
    }
    {
        Pull pull(9);
        pull.Held(60, 20);
        pull.ais[2].strategies.clear();
        pull.Feeds(pull.ranged);
        int const without = pull.Cuts(pull.third);
        pull.ais[2].strategies.insert("cata-brc");
        pull.Feeds(pull.ranged);
        check(without == 0 && pull.Cuts(pull.third) == 1, "only a bot on the strategy is cut");
    }

    // Outside her fight nothing of this exists: before the pull, on another map, or with no zealot left.
    {
        Pull pull(10);
        pull.Held(82, 60);
        Position to;
        pull.Feeds(pull.ranged);
        bool const live = BrcBeamMove(&pull.ranged, to) && BrcWaitsOutEvolution(&pull.ranged) &&
                          BrcHoldsBeamCasts(&pull.third) && pull.Cuts(pull.ranged) == 1 && pull.Cuts(pull.third) == 1;
        auto quiet = [&pull](Player& bot)
        {
            Position nowhere;
            return !BrcBeamMove(&bot, nowhere) && !BrcHoldsBeamPost(&bot) && !BrcWaitsOutEvolution(&bot) &&
                   !BrcHoldsBeamCasts(&bot);
        };
        auto allQuiet = [&]()
        {
            int const before = pull.Cuts(pull.ranged) + pull.Cuts(pull.third);
            pull.Feeds(pull.ranged);
            return std::all_of(pull.party.begin(), pull.party.end(), [&](Player* bot) { return quiet(*bot); }) &&
                   pull.Cuts(pull.ranged) + pull.Cuts(pull.third) == before;
        };
        pull.corla.inCombat = false;
        check(live && allQuiet(), "she isn't fighting: no post, no hold, no cut");
        pull.corla.inCombat = true;
        for (Player* bot : pull.party)
            bot->mapId = 1;
        check(live && allQuiet(), "another map: no post, no hold, no cut");
        for (Player* bot : pull.party)
        {
            bot->mapId = BRC_MAP_ID;
            pull.Stand(*bot, RESTING, 0);
        }
        // Their stacks last 15 s longer than the last beam.
        pull.Stand(pull.ranged, POST_EAST, 40);
        pull.Stand(pull.second, RESTING, 82);
        pull.Stand(pull.healer, RESTING, 60);
        pull.east.alive = false;
        pull.west.alive = false;
        check(live && allQuiet(), "no zealot kneels: no post, no hold, no cut");
    }

    // A wipe and a new pull: the old holders are forgotten. Two instances never share a post.
    {
        Pull pull(11);
        pull.Held(40, 40);
        Position to;
        bool const held = BrcHoldsBeamPost(&pull.ranged);
        for (Player* bot : pull.party)
            pull.Stand(*bot, RESTING, 0);
        bool const before = BrcBeamMove(&pull.ranged, to) && Near(to, 585.03f, 979.9f);
        nowMs += 6000;
        check(held && before && BrcBeamMove(&pull.ranged, to) && Near(to, 585.03f, 977.9f),
              "a new pull starts from no holders");
        BrcRules::BeamFights fights;
        BrcRules::BeamLine const line = { 0, { 585.03f, 904.9f }, { 585.03f, 982.9f }, 0 };
        std::vector<BrcRules::BeamMember> const one = { { 1, false, false, 0, { 575.0f, 1000.0f } } };
        fights.For(1, 100).Update({ line }, one, 100);
        check(fights.For(1, 200).Of(1).duty == BrcRules::BeamDuty::Relief &&
                  fights.For(2, 200).Of(1).duty == BrcRules::BeamDuty::None && fights.Current(1, 300) &&
                  !fights.Current(3, 300) && !fights.Current(1, 6000),
              "each instance has its own fight, and one nobody reads is over");
        // Two maps' threads read the clock on their own, so one can come a moment after the other with an earlier time.
        BrcRules::BeamFights late;
        late.For(1, 5000).Update({ line }, one, 5000);
        bool const reads = late.Current(1, 4999) != nullptr;
        late.For(2, 4999);
        check(reads && late.For(1, 5001).Of(1).duty == BrcRules::BeamDuty::Relief,
              "a clock read a moment earlier ends nobody's fight");
        // Patch 0124. Another map's thread may end a fight that its own still reads, after a tick that stood still
        // for seconds. What was handed out stays: the entry keeps its place, and only its own thread empties it.
        BrcRules::BeamFights two;
        BrcRules::BeamTurns const* const first = &two.For(1, 100);
        two.For(2, 6000);
        bool const over = !two.Current(1, 6000);
        bool const stays = &two.For(1, 6001) == first;
        check(over && stays, "a fight that is over keeps its place");
        two.For(1, 6001).Update({ line }, one, 6001);
        BrcRules::BeamTurns const* const read = two.Current(1, 6002);
        two.For(2, 12100);
        check(stays && read && read->Of(1).duty == BrcRules::BeamDuty::Relief,
              "a fight that another's thread ended can be read");
        check(!two.Current(1, 12100) && !two.Current(1, 12100 + (1u << 31)), "it is over all the same, and stays so");
        check(two.For(1, 12101).Of(1).duty == BrcRules::BeamDuty::None && two.Current(1, 12102) == read,
              "and the next pull starts from no holders");
    }

    // Something keeps the relief from its spot, 23 yd away. For 13 s it only walks; then it casts again where it
    // stands, and no cast of its own is cut anew.
    {
        Pull pull(12);
        pull.Held(60, 20);
        pull.Feeds(pull.ranged);
        Position to;
        bool walks = true;
        for (int i = 0; i < 5; ++i)
        {
            nowMs += 2400;
            walks = walks && BrcBeamMove(&pull.third, to) && BrcHoldsBeamCasts(&pull.third);
        }
        nowMs += 1000;
        bool const asked = BrcBeamMove(&pull.third, to) && Near(to, 585.03f, 977.9f);
        pull.Feeds(pull.ranged);
        check(walks && asked && !BrcHoldsBeamCasts(&pull.third) && pull.Cuts(pull.third) == 1,
              "a relief that can't get there casts again after 13 s");
    }

    // Patch 0118. A relief called on the ramp above her floor. A straight line from there to the west post ends at the
    // ramp's edge, so the bot went there and stood; the navmesh's way bends round the ramp's foot at (588.8, 956.8).
    {
        Position const RAMP = { 592.4f, 937.8f, 163.1f };
        Position const EDGE = { 589.6f, 952.7f, 157.8f };
        Position const FOOT = { 588.8f, 956.8f, 156.5f };
        G3D::Vector3 const west = { RELIEF_WEST.x, RELIEF_WEST.y, FLOOR };
        Way const round = { PATHFIND_NORMAL, west, { { RAMP.x, RAMP.y, RAMP.z }, { FOOT.x, FOOT.y, FOOT.z }, west },
                            53.5f };
        // What `bot` is ordered to from `at`: nothing, or where to.
        auto const ordered = [](Player& bot, Position const& at) -> std::optional<Position>
        {
            bot.at = at;
            orders.clear();
            logged.clear();
            paths = 0;
            BrcCorlaBeamAction action(&bot);
            bool const went = action.Execute(Event());
            check(went == (orders.size() == 1) && orders.size() <= 1, "an order given is what the action answers");
            return orders.empty() ? std::nullopt : std::optional<Position>(orders[0]);
        };
        auto const to = [](std::optional<Position> const& order, Position const& spot)
        { return order && Near(*order, spot.x, spot.y) && order->z == spot.z; };

        Pull pull(20);
        pull.map.ramp = true;
        navmesh = [&round](G3D::Vector3 const&) { return round; };
        check(to(ordered(pull.second, RAMP), RELIEF_WEST), "from up on the ramp it is sent to the west post itself");
        check(paths == 1 && logged.size() == 1 && logged[0].rfind("brc_beam_way instance=", 0) == 0 &&
                  logged[0].find(" | 20 | 2 | ") != std::string::npos && logged[0].find(" | 53.5") != std::string::npos,
              "one search and one line for it: its instance, the bot and the way's yards");
        check(to(ordered(pull.second, EDGE), RELIEF_WEST), "and from the ramp's edge, where it used to stand");
        check(to(ordered(pull.second, FOOT), RELIEF_WEST) && paths == 0 && logged.empty(),
              "from the ramp's foot the straight line does, with no search and no line");
        check(to(ordered(pull.ranged, RAMP), RELIEF_EAST) && paths == 0 && logged.empty(),
              "and to the east post it does from up there");

        // What stops a bot is in the log, once for each call: its instance, the bot, its yards to the spot, and why.
        uint32 instance = 100;
        auto const told = [](uint32 where, uint64 who, std::string const& why)
        {
            return logged.size() == 1 && logged[0].rfind("brc_beam_no_way instance=", 0) == 0 &&
                   logged[0].find(" | " + std::to_string(where) + " | " + std::to_string(who) + " | 50.") !=
                       std::string::npos &&
                   logged[0].size() > why.size() && logged[0].substr(logged[0].size() - why.size() - 3) == " | " + why;
        };
        auto const kept = [&](auto const& set, char const* why, char const* what)
        {
            Pull called(++instance);
            called.map.ramp = true;
            set();
            check(!ordered(called.second, RAMP) && (why ? told(instance, 2, why) : logged.empty()), what);
            check(!ordered(called.second, RAMP) && logged.empty(), "and not a second time for the same call");
            busy = {};
        };
        kept([] { busy.held = true; }, "cannot_move", "a bot that can't move is not ordered, and the log says why");
        kept([] { busy.earlier = true; }, "earlier_move", "nor is one that an earlier order still moves");
        kept([] { busy.kept = true; }, "refused", "nor one that playerbots refuses for a reason of its own");
        kept([] { busy.again = true; }, nullptr, "the same order within 5 s is no refusal: the bot walks on it");
        kept([] { busy.again = busy.earlier = true; }, nullptr, "nor is it while that order still runs");

        // Whatever is wrong with the way, the bot does what it did before.
        Position const before = { RAMP.x - 0.5f, RAMP.y + 0.5f, FLOOR };
        auto const refused = [&](std::optional<Way> const& way, char const* what, char const* why = "no_path")
        {
            Pull called(++instance);
            called.map.ramp = true;
            navmesh = [&way](G3D::Vector3 const&) { return way; };
            check(to(ordered(called.second, RAMP), before), what);
            check(why ? told(instance, 2, why) : logged.empty(), "and the log says why the way isn't taken");
            check(to(ordered(called.second, RAMP), before) && logged.empty(), "once for the call");
            Position spot;
            for (uint32 waited = 0; waited < BrcRules::BEAM_RELIEF_WALK_MS; waited += 2400)
            {
                nowMs += 2400;
                BrcBeamMove(&called.tank, spot);  // it never came, so the ranged dealer is called
            }
            check(to(ordered(called.ranged, RAMP), before) && (why ? told(instance, 1, why) : logged.empty()),
                  "and again for the next call");
        };
        refused(std::nullopt, "no way at all: the straight line, as before");
        for (uint32 broken : { PATHFIND_SHORTCUT, PATHFIND_INCOMPLETE, PATHFIND_NOPATH, PATHFIND_NOT_USING_PATH,
                               PATHFIND_SHORT })
        {
            Way way = round;
            way.type |= broken;
            refused(way, "a way that isn't whole: the straight line, as before");
        }
        Way way = round;
        way.end.x += 1.5f;
        refused(way, "a way that ends beside the post: the straight line, as before", "short");
        way = round;
        way.end.z += 2.5f;
        refused(way, "a way that ends on another floor: the straight line, as before", "level");
        way = round;
        way.points[1].z = 140.0f;
        refused(way, "a way through lava: the straight line, as before", "lava");
        sPlayerbotAIConfig.BrcBeamPath = false;
        refused(round, "switched off: the straight line, as before", nullptr);
        check(paths == 0, "and nothing is searched");
        sPlayerbotAIConfig.BrcBeamPath = true;

        // Leaving a beam goes to a spot that a straight line reaches, so it never searches.
        Pull fight(21);
        fight.Held(82, 20);
        check(to(ordered(fight.ranged, POST_EAST), { 581.03f, 979.9f, FLOOR }) && paths == 0,
              "a holder leaves its beam as before");
        navmesh = nullptr;
    }

    if (failures)
    {
        std::cerr << "brc beam wiring: " << failures << " failed\n";
        return 1;
    }
    std::cout << "brc beam wiring: ok\n";
    return 0;
}
