// Patch 0100: Rom'ogg's The Skullcracker. A free bot in its reach escapes at once along a path-checked way out,
// searched once per bot per cast, on the cast's start or the bot's root dropping. The real functions (BRCTriggers.cpp,
// BRCActions.cpp, BRCScripts.cpp) are compiled against fake game objects, as 0098's chain wiring test does.
#include <chrono>
#include <cmath>
#include <cstdint>
#include <functional>
#include <iostream>
#include <optional>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#include "BRCRules.h"

namespace
{
void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "brc escape wiring regression: " << what << "\n";
    throw std::runtime_error(what);
}

bool same(float a, float b) { return std::fabs(a - b) < 0.01f; }
}  // namespace

using uint8 = std::uint8_t;
using uint16 = std::uint16_t;
using uint32 = std::uint32_t;
using uint64 = std::uint64_t;

enum BlackrockCavernsIds : uint32
{
    BRC_MAP_ID = 645,
    NPC_ROMOGG_BONECRUSHER = 39665,
    NPC_CHAINS_OF_WOE = 40447,
    SPELL_THE_SKULLCRACKER = 75543
};
float const BOSS_RANGE = 100.0f;
float const SKULLCRACKER_SAFE = BrcRules::SKULLCRACKER_SAFE;
float const SKULLCRACKER_RUN = BrcRules::SKULLCRACKER_RUN;

enum CurrentSpellTypes
{
    CURRENT_MELEE_SPELL = 0,
    CURRENT_GENERIC_SPELL = 1,
    CURRENT_CHANNELED_SPELL = 2,
    CURRENT_AUTOREPEAT_SPELL = 3,
    CURRENT_MAX_SPELL = 4
};
enum BotState
{
    BOT_STATE_COMBAT = 0,
    BOT_STATE_NON_COMBAT = 1,
    BOT_STATE_DEAD = 2
};
enum AuraType
{
    SPELL_AURA_NONE = 0,
    SPELL_AURA_MOD_ROOT = 26
};
enum AuraRemoveMode
{
    AURA_REMOVE_NONE = 0,
    AURA_REMOVE_BY_DEFAULT = 1
};
enum class MovementPriority
{
    MOVEMENT_IDLE,
    MOVEMENT_WANDER,
    MOVEMENT_NORMAL,
    MOVEMENT_COMBAT,
    MOVEMENT_FORCED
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
    PATHFIND_FARFROMPOLY_END = 0x80
};
#define MAP_LIQUID_TYPE_WATER 0x01
#define MAP_LIQUID_TYPE_MAGMA 0x04
#define MAP_LIQUID_TYPE_SLIME 0x08
enum LiquidStatus
{
    LIQUID_MAP_NO_WATER = 0x00000000,
    LIQUID_MAP_ABOVE_WATER = 0x00000001,
    LIQUID_MAP_WATER_WALK = 0x00000002,
    LIQUID_MAP_IN_WATER = 0x00000004,
    LIQUID_MAP_UNDER_WATER = 0x00000008
};
struct LiquidData
{
    uint32 Entry = 0;
    uint32 Flags = 0;
    float Level = 0.0f;
    float DepthLevel = 0.0f;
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

// The log: each line as the format fills it, "{}" and "{:.2f}" alike.
std::vector<std::string> logged;
void Fill(std::ostringstream& out, std::string const& format, std::size_t at)
{
    out << format.substr(at);
}
template <typename First, typename... Rest>
void Fill(std::ostringstream& out, std::string const& format, std::size_t at, First const& first, Rest const&... rest)
{
    std::size_t const open = format.find('{', at);
    std::size_t const close = format.find('}', open);
    out << format.substr(at, open - at);
    if (format.compare(open, close - open + 1, "{:.2f}") == 0)
    {
        std::ostringstream fixed;
        fixed.setf(std::ios::fixed);
        fixed.precision(2);
        fixed << first;
        out << fixed.str();
    }
    else
        out << first;
    Fill(out, format, close + 1, rest...);
}
template <typename... Args>
void Log(char const* filter, std::string const& format, Args const&... args)
{
    std::ostringstream out;
    Fill(out, format, 0, args...);
    logged.push_back(std::string(filter) + ": " + out.str());
}
#define LOG_INFO(filter, ...) Log(filter, __VA_ARGS__)

struct SpellInfo
{
    uint32 Id = 0;
    bool root = false;
    bool HasAura(AuraType type) const { return type == SPELL_AURA_MOD_ROOT && root; }
};
struct Spell
{
    SpellInfo info;
};
struct Aura
{
    SpellInfo info;
    SpellInfo const* GetSpellInfo() const { return &info; }
};
struct AuraApplication
{
    Aura* base = nullptr;
    Aura* GetBase() const { return base; }
};

struct ObjectGuid
{
    uint64 raw = 0;
    uint64 GetRawValue() const { return raw; }
    uint32 GetCounter() const { return uint32(raw & 0xFFFFFFFF); }
};

struct Position
{
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;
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

// The map's lava: points within a yard of one of these are in it.
std::vector<G3D::Vector3> lava;

struct Player;
struct MapReference
{
    Player* player = nullptr;
    Player* GetSource() const { return player; }
};
struct Map
{
    using PlayerList = std::vector<MapReference>;
    PlayerList players;
    PlayerList const& GetPlayers() const { return players; }
    LiquidData const GetLiquidData(uint32 /*phaseMask*/, float x, float y, float /*z*/, float /*collisionHeight*/,
                                   std::optional<uint8> /*wanted*/)
    {
        LiquidData data;
        for (G3D::Vector3 const& pool : lava)
            if (std::hypot(x - pool.x, y - pool.y) <= 1.0f)
            {
                data.Flags = MAP_LIQUID_TYPE_MAGMA;
                data.Status = LIQUID_MAP_IN_WATER;
            }
        return data;
    }
};

struct Creature;
struct Player;
std::vector<Creature*> world;  // every creature the grid searches see
float const GROUND = 50.0f;     // where every candidate snaps to

struct Unit
{
    uint32 entry = 0;
    uint64 guid = 0;
    uint32 instanceId = 7;
    float x = 0.0f;
    float y = 0.0f;
    float z = 53.0f;
    bool alive = true;
    bool inCombat = false;
    Map* map = nullptr;
    uint32 mapId = BRC_MAP_ID;
    Spell* current[CURRENT_MAX_SPELL] = {};

    virtual ~Unit() = default;
    uint32 GetEntry() const { return entry; }
    ObjectGuid GetGUID() const { return { guid }; }
    uint32 GetInstanceId() const { return instanceId; }
    float GetPositionX() const { return x; }
    float GetPositionY() const { return y; }
    float GetPositionZ() const { return z; }
    Position GetPosition() const { return { x, y, z }; }
    uint32 GetPhaseMask() const { return 1; }
    float GetCollisionHeight() const { return 2.0f; }
    bool IsAlive() const { return alive; }
    bool IsInCombat() const { return inCombat; }
    uint32 GetMapId() const { return mapId; }
    Map* GetMap() const { return map; }
    void UpdateAllowedPositionZ(float /*atX*/, float /*atY*/, float& atZ) const { atZ = GROUND; }
    Spell* FindCurrentSpellBySpellId(uint32 id) const
    {
        for (Spell* spell : current)
            if (spell && spell->info.Id == id)
                return spell;
        return nullptr;
    }
    float GetExactDist2d(Unit const* other) const { return std::hypot(x - other->x, y - other->y); }
    Creature* FindNearestCreature(uint32 wanted, float range) const;
    virtual Player* ToPlayer() { return nullptr; }
    virtual Creature* ToCreature() { return nullptr; }
};
struct Creature : Unit
{
    Creature* ToCreature() override { return this; }
};
Creature* Unit::FindNearestCreature(uint32 wanted, float range) const
{
    Creature* nearest = nullptr;
    for (Creature* creature : world)
        if (creature->entry == wanted && creature->alive && creature->map == map &&
            GetExactDist2d(creature) <= range && (!nearest || GetExactDist2d(creature) < GetExactDist2d(nearest)))
            nearest = creature;
    return nearest;
}

class PlayerbotAI
{
public:
    bool HasStrategy(std::string const& name, BotState state) const
    {
        return state == BOT_STATE_COMBAT && strategies.count(name) > 0;
    }
    void RequestSpellInterrupt() { ++interrupts; }

    std::set<std::string> strategies{ "cata-brc" };
    int interrupts = 0;
};
#define GET_PLAYERBOT_AI(object) ((object)->ai)

struct Player : Unit
{
    bool rooted = false;
    PlayerbotAI* ai = nullptr;
    Player* ToPlayer() override { return this; }
};
// 0092's Rooted reads the root state and the root aura; a one-liner, so it is faked rather than extracted.
bool Rooted(Player* bot) { return bot->rooted; }

// The navmesh: a whole straight path to wherever it is asked, unless a test says otherwise for a spot. It counts the
// paths it builds, so a test sees every search.
struct Way
{
    uint32 type = PATHFIND_NORMAL;
    G3D::Vector3 end{ 0.0f, 0.0f, 0.0f };
    std::vector<G3D::Vector3> points;
    float length = 0.0f;
};
std::function<std::optional<Way>(Player const* from, G3D::Vector3 to)> navmesh;
int paths = 0;

class PathGenerator
{
public:
    explicit PathGenerator(Player const* owner) : owner(owner) {}
    bool CalculatePath(float destX, float destY, float destZ, bool /*forceDest*/ = false)
    {
        ++paths;
        G3D::Vector3 const to{ destX, destY, destZ };
        std::optional<Way> const made = navmesh ? navmesh(owner, to) : std::nullopt;
        if (made)
            way = *made;
        else
            way = Way{ PATHFIND_NORMAL,
                       to,
                       { { owner->x, owner->y, owner->z }, to },
                       std::hypot(destX - owner->x, destY - owner->y) };
        return true;
    }
    PathType GetPathType() const { return PathType(way.type); }
    G3D::Vector3 const& GetActualEndPosition() const { return way.end; }
    std::vector<G3D::Vector3> const& GetPath() const { return way.points; }
    float getPathLength() const { return way.length; }

private:
    Player const* owner;
    Way way;
};

class AllSpellScript
{
public:
    AllSpellScript(char const* /*name*/, std::vector<uint16> /*hooks*/) {}
    virtual ~AllSpellScript() = default;
    virtual void OnSpellPrepare(Spell* /*spell*/, Unit* /*caster*/, SpellInfo const* /*spellInfo*/) {}
};
enum AllSpellHook : uint16
{
    ALLSPELLHOOK_ON_PREPARE = 1
};
class UnitScript
{
public:
    UnitScript(char const* /*name*/, bool /*addToScripts*/, std::vector<uint16> /*hooks*/) {}
    virtual ~UnitScript() = default;
    virtual void OnAuraRemove(Unit* /*unit*/, AuraApplication* /*aurApp*/, AuraRemoveMode /*mode*/) {}
};
enum UnitHook : uint16
{
    UNITHOOK_ON_AURA_REMOVE = 1
};

struct Event
{
};

void BrcSkullcrackerEscapeNow(Player* bot, Creature* romogg);
void BrcSkullcrackerCastStarts(Creature* romogg);

namespace
{
#include "BrcCasterOf.inc"
#include "BrcInLavaOrSlime.inc"
#include "BrcPathTo.inc"
#include "BrcSearchEscape.inc"
}  // namespace

#include "BrcEngagedBoss.inc"
#include "BrcSkullcrackerComing.inc"
#include "BrcSkullcrackerDanger.inc"
#include "BrcSkullcrackerCastStarts.inc"
#include "BrcSkullcrackerEscapeNow.inc"
#include "BrcSkullcrackerEscape.inc"

// The run action, with its moves recorded.
struct Move
{
    float x;
    float y;
    float z;
    MovementPriority priority;
};
class BrcSkullcrackerRunAction
{
public:
    explicit BrcSkullcrackerRunAction(Player* player) : bot(player) {}
    bool Execute(Event event);

    bool MoveTo(uint32 /*mapId*/, float x, float y, float z, bool /*idle*/, bool /*react*/, bool /*normalOnly*/,
                bool /*exactWaypoint*/, MovementPriority priority)
    {
        moves.push_back({ x, y, z, priority });
        return true;
    }
    bool StepOutOf(Position const& /*center*/, float radius)
    {
        steps.push_back(radius);
        return true;
    }
    bool MoveAway(Unit* /*target*/, float distance)
    {
        aways.push_back(distance);
        return true;
    }

    Player* bot;
    std::vector<Move> moves;
    std::vector<float> steps;
    std::vector<float> aways;
};
#include "BrcSkullcrackerRunExecute.inc"

#include "BrcSkullcrackerSpellListener.inc"
;
#include "BrcSkullcrackerRootListener.inc"
;

namespace
{
Player Bot(Map& instance, PlayerbotAI& ai, uint64 guid, float x)
{
    Player bot;
    bot.guid = guid;
    bot.map = &instance;
    bot.ai = &ai;
    bot.x = x;
    bot.y = 200.0f;
    return bot;
}

// The map's players are the test's own bots, by address.
void Seat(Map& instance, std::vector<Player*> const& bots)
{
    instance.players.clear();
    for (Player* bot : bots)
        instance.players.push_back({ bot });
}

std::string LastLog() { return logged.empty() ? std::string() : logged.back(); }
}  // namespace

int main()
{
    Map instance;
    Creature romogg;
    romogg.entry = NPC_ROMOGG_BONECRUSHER;
    romogg.guid = 1001;
    romogg.map = &instance;
    romogg.x = 100.0f;
    romogg.y = 200.0f;
    romogg.inCombat = true;
    world = { &romogg };
    Spell skullcracker{ { SPELL_THE_SKULLCRACKER, false } };
    Spell other{ { 12345, false } };
    BrcSkullcrackerSpellListenerScript castListener;
    BrcSkullcrackerRootListenerScript rootListener;
    Aura chains{ { 82192, true } };
    AuraApplication chainsGone{ &chains };
    Aura slow{ { 1234, false } };
    AuraApplication slowGone{ &slow };

    PlayerbotAI runnerAI;
    Player runner = Bot(instance, runnerAI, 11, 105.0f);  // 5 yd east of him
    PlayerbotAI rootedAI;
    Player held = Bot(instance, rootedAI, 12, 95.0f);  // 5 yd west, rooted by a chain
    held.rooted = true;
    PlayerbotAI outsideAI;
    Player outside = Bot(instance, outsideAI, 13, 118.0f);  // 18 yd out
    Seat(instance, { &runner, &held, &outside });
    BrcRules::Caster const him{ romogg.instanceId, romogg.guid };
    Position to;

    // Inert: no other spell, caster or map starts anything, and with no cast nothing escapes.
    castListener.OnSpellPrepare(&other, &romogg, &other.info);
    romogg.entry = NPC_CHAINS_OF_WOE;
    castListener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
    romogg.entry = NPC_ROMOGG_BONECRUSHER;
    romogg.mapId = 0;
    castListener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
    romogg.mapId = BRC_MAP_ID;
    check(BrcRules::Escapes().Current(him) == 0 && paths == 0 && runnerAI.interrupts == 0,
          "another spell, caster or map starts no cast, no search and no interrupt");
    held.rooted = false;
    rootListener.OnAuraRemove(&held, &chainsGone, AURA_REMOVE_BY_DEFAULT);
    check(paths == 0 && rootedAI.interrupts == 0, "a root dropping with no Skullcracker coming does nothing");
    held.rooted = true;
    BrcSkullcrackerRunAction runnerRun(&runner);
    check(!runnerRun.Execute(Event()) && runnerRun.moves.empty() && runnerRun.steps.empty(),
          "with no Skullcracker coming, the run never moves");
    romogg.inCombat = false;
    romogg.current[CURRENT_GENERIC_SPELL] = &skullcracker;
    check(!runnerRun.Execute(Event()) && runnerRun.moves.empty() && runnerRun.steps.empty(),
          "nor with Rom'ogg not engaged");
    romogg.inCombat = true;
    romogg.current[CURRENT_GENERIC_SPELL] = nullptr;

    // The cast starts: each runner bot in its reach (17 yd) gets its escape searched and its cast cut, nobody else.
    romogg.current[CURRENT_GENERIC_SPELL] = &skullcracker;
    castListener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
    check(BrcRules::Escapes().Current(him) == 1, "the cast is counted");
    check(runnerAI.interrupts == 1, "the free bot in its reach has its cast cut, so its engine runs");
    check(rootedAI.interrupts == 0 && outsideAI.interrupts == 0, "a rooted bot and one 18 yd out are left alone");
    check(paths == 8, "one search, nearest first, stopping after 8 valid paths");
    check(LastLog().rfind("playerbots: brc_escape_search bot=11 cast=1 tried=8 valid=8 ms=", 0) == 0,
          "the search logs its bot, cast, tries, valid paths and time");
    check(BrcSkullcrackerEscape(&runner, &romogg, to) == BrcRules::MovePlan::Go && same(to.x, 117.0f) &&
              same(to.y, 200.0f) && same(to.z, GROUND),
          "its escape: 17 yd straight out on its side, on the ground");

    // The trigger fires and the run goes there at once, ahead of every move, and never searches again in the cast.
    check(BrcSkullcrackerDanger(&runner), "in danger: free, within 17 yd, the cast coming");
    check(runnerRun.Execute(Event()) && runnerRun.moves.size() == 1 && same(runnerRun.moves[0].x, 117.0f) &&
              same(runnerRun.moves[0].y, 200.0f) && same(runnerRun.moves[0].z, GROUND) &&
              runnerRun.moves[0].priority == MovementPriority::MOVEMENT_FORCED,
          "the run takes it to its escape, as a forced move");
    for (int tick = 0; tick < 5; ++tick)
        runnerRun.Execute(Event());
    rootListener.OnAuraRemove(&runner, &chainsGone, AURA_REMOVE_BY_DEFAULT);
    check(paths == 8, "ticks and later events in the same cast reuse the search");
    runner.x = 116.5f;
    std::size_t const movesBefore = runnerRun.moves.size();
    check(BrcSkullcrackerEscape(&runner, &romogg, to) == BrcRules::MovePlan::Stay && !runnerRun.Execute(Event()) &&
              runnerRun.moves.size() == movesBefore,
          "within a yard of its escape it stays");
    runner.x = 105.0f;
    BrcSkullcrackerRunAction outsideRun(&outside);
    check(!BrcSkullcrackerDanger(&outside) && !outsideRun.Execute(Event()) && outsideRun.moves.empty() &&
              outsideRun.steps.empty(),
          "a bot 17 yd or more out does not move");

    // The rooted bot's root drops mid-cast, while it casts: it is searched for and its cast cut, so the trigger fires
    // on its next tick.
    Spell heal{ { 2061, false } };
    held.current[CURRENT_GENERIC_SPELL] = &heal;
    rootListener.OnAuraRemove(&held, &slowGone, AURA_REMOVE_BY_DEFAULT);
    check(paths == 8 && rootedAI.interrupts == 0, "an aura that roots nobody dropping does nothing");
    held.rooted = false;
    rootListener.OnAuraRemove(&held, &chainsGone, AURA_REMOVE_BY_DEFAULT);
    check(rootedAI.interrupts == 1 && paths == 16, "its root dropping: one search, and its cast cut, heals included");
    check(BrcSkullcrackerDanger(&held), "and the trigger fires on its next tick");
    check(BrcSkullcrackerEscape(&held, &romogg, to) == BrcRules::MovePlan::Go && same(to.x, 83.0f),
          "its escape: 17 yd straight out on its own side");
    rootListener.OnAuraRemove(&held, &chainsGone, AURA_REMOVE_BY_DEFAULT);
    check(paths == 16, "a second root dropping in the same cast searches nothing");
    held.current[CURRENT_GENERIC_SPELL] = nullptr;

    // A new cast searches again; one 16.5 yd out still goes.
    outside.x = 116.5f;
    castListener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
    check(BrcRules::Escapes().Current(him) == 2 && paths == 40, "a new cast: every bot in its reach searched again");
    check(outsideAI.interrupts == 1, "one 16.5 yd out is in its reach");
    outside.x = 118.0f;

    // A wall: the nearest candidate has no whole path, so the next reachable one is taken.
    navmesh = [](Player const* from, G3D::Vector3 spot) -> std::optional<Way>
    {
        if (from->guid == 11 && same(spot.x, 117.0f) && same(spot.y, 200.0f))
            return Way{ PATHFIND_INCOMPLETE, { 110.0f, 200.0f, GROUND }, {}, 5.0f };
        return std::nullopt;
    };
    castListener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
    check(BrcSkullcrackerEscape(&runner, &romogg, to) == BrcRules::MovePlan::Go &&
              std::hypot(to.x - romogg.x, to.y - romogg.y) >= SKULLCRACKER_SAFE - 0.01f &&
              !(same(to.x, 117.0f) && same(to.y, 200.0f)),
          "a candidate behind a wall is skipped for a reachable one 17 yd or more out");

    // Lava: a path through it is skipped the same way.
    navmesh = nullptr;
    lava = { { 111.0f, 200.0f, GROUND } };
    navmesh = [](Player const* from, G3D::Vector3 spot) -> std::optional<Way>
    {
        if (from->guid == 11 && same(spot.x, 117.0f) && same(spot.y, 200.0f))
            return Way{ PATHFIND_NORMAL, spot, { { from->x, from->y, from->z }, { 111.0f, 200.0f, GROUND }, spot },
                        12.0f };
        return std::nullopt;
    };
    castListener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
    check(BrcSkullcrackerEscape(&runner, &romogg, to) == BrcRules::MovePlan::Go &&
              !(same(to.x, 117.0f) && same(to.y, 200.0f)),
          "a path through lava is skipped");
    lava.clear();

    // No way out: the search tries all 48, and the old step-out runs.
    navmesh = [](Player const*, G3D::Vector3 spot) -> std::optional<Way>
    { return Way{ PATHFIND_NOPATH, spot, {}, 0.0f }; };
    int const before = paths;
    castListener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
    check(paths - before == 96, "both bots in its reach try all 48");
    check(LastLog().find(" tried=48 valid=0 ") != std::string::npos, "the search logs no valid path");
    check(BrcSkullcrackerEscape(&runner, &romogg, to) == BrcRules::MovePlan::NoPath, "no path: the plan says so");
    BrcSkullcrackerRunAction lost(&runner);
    check(lost.Execute(Event()) && lost.moves.empty() && lost.steps.size() == 1 && same(lost.steps[0], 18.0f),
          "and the old step-out runs, a yard past the zone");
    navmesh = nullptr;

    // A rooted bot never gets the escape; nor a dead one, one without the strategy, or one off the map.
    held.rooted = true;
    int const heldInterrupts = rootedAI.interrupts;
    castListener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
    check(rootedAI.interrupts == heldInterrupts && !BrcSkullcrackerDanger(&held), "a rooted bot never escapes");
    runner.alive = false;
    int const runnerInterrupts = runnerAI.interrupts;
    castListener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
    check(runnerAI.interrupts == runnerInterrupts, "nor a dead one");
    runner.alive = true;
    runnerAI.strategies.clear();
    castListener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
    check(runnerAI.interrupts == runnerInterrupts, "nor one without the dungeon's strategy");
    runnerAI.strategies = { "cata-brc" };
    runner.mapId = 0;
    check(!BrcSkullcrackerDanger(&runner), "nor one off map 645");
    runner.mapId = BRC_MAP_ID;
    romogg.current[CURRENT_GENERIC_SPELL] = nullptr;
    check(!BrcSkullcrackerDanger(&runner), "and with the cast over, nobody is in danger");

    std::cout << "brc escape wiring: ok\n";
    return 0;
}
