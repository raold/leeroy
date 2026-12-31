// Patch 0100: Rom'ogg's The Skullcracker. A free bot in its reach escapes at once along a path-checked way out,
// searched once per bot per cast, on the cast's start or the bot's root dropping. The real functions (BRCTriggers.cpp,
// BRCActions.cpp, BRCScripts.cpp) are compiled against fake game objects, as 0098's chain wiring test does. The fake
// path generator refuses a path built on the last one's corridor, as the core's splices it (review I1 on #724).
// Patch 0108: a free bot keeps running, and one whose root drops decides at once. The checks that refuse a repeated
// order are playerbots' own, extracted too.
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <ctime>
#include <functional>
#include <iostream>
#include <map>
#include <optional>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <type_traits>
#include <utility>
#include <vector>

#include "BRCDefenses.h"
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
using int32 = std::int32_t;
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
    SPELL_AURA_MOD_ROOT = 26,
    SPELL_AURA_SCHOOL_IMMUNITY = 39,
    SPELL_AURA_DAMAGE_IMMUNITY = 40
};
enum SpellSchoolMask
{
    SPELL_SCHOOL_MASK_NORMAL = 1
};
enum AuraRemoveMode
{
    AURA_REMOVE_NONE = 0,
    AURA_REMOVE_BY_DEFAULT = 1
};
enum SpellState
{
    SPELL_STATE_NULL = 0,
    SPELL_STATE_PREPARING = 1,
    SPELL_STATE_CASTING = 2,
    SPELL_STATE_FINISHED = 3,
    SPELL_STATE_IDLE = 4,
    SPELL_STATE_DELAYED = 5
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

enum SpellEffects : uint32
{
    SPELL_EFFECT_SCHOOL_DAMAGE = 2,
    SPELL_EFFECT_APPLY_AURA = 6,
    SPELL_EFFECT_LEAP = 29,
    SPELL_EFFECT_TRIGGER_SPELL = 64,
    SPELL_EFFECT_CHARGE = 96,
    SPELL_EFFECT_LEAP_BACK = 138,
    SPELL_EFFECT_CHARGE_DEST = 149
};
struct SpellInfo
{
    uint32 Id = 0;
    bool root = false;
    std::set<uint32> effects = {};
    bool HasAura(AuraType type) const { return type == SPELL_AURA_MOD_ROOT && root; }
    bool HasEffect(SpellEffects effect) const { return effects.count(effect) > 0; }
    uint32 castTime = 0;
    bool channeled = false;
    bool IsChanneled() const { return channeled; }
    template <typename Caster>
    uint32 CalcCastTime(Caster* /*caster*/) const
    {
        return castTime;
    }
};
// The spells' data, with the effects the client's Spell.dbc gives each (read on 2026-12-25).
struct SpellMgr
{
    std::map<uint32, SpellInfo> spells;
    SpellInfo const* GetSpellInfo(uint32 id) const
    {
        auto const it = spells.find(id);
        return it == spells.end() ? nullptr : &it->second;
    }
};
SpellMgr spellMgr;
#define sSpellMgr (&spellMgr)

struct Config
{
    uint32 MaxWaitForMove = 5000;  // the default: a repeated order is refused this long
    bool BrcSkullcrackerKeepRunning = true;
    bool BrcSkullcrackerQuickestWay = true;
};
Config sPlayerbotAIConfig;
uint32 now = 1000000;
int paths = 0;  // every path asked for
// The real clock runs on while a search does, a millisecond a path here; the world's own, below, stands still.
uint32 getMSTime() { return now + paths; }
using namespace std::chrono_literals;
// The core's: the same all through one update of the world.
namespace GameTime
{
std::chrono::milliseconds GetGameTimeMS() { return std::chrono::milliseconds(now); }
}  // namespace GameTime
// A unit's events, as the core's EventProcessor runs them: at each of its updates every one whose time has come, one
// added meanwhile for the same time included, so one that adds itself again with no offset would never end.
struct EventProcessor
{
    uint64 time = 0;
    std::multimap<uint64, std::function<void()>> events;
    template <typename Event>
    void AddEventAtOffset(Event&& event, std::chrono::milliseconds offset)
    {
        events.emplace(time + offset.count(), std::forward<Event>(event));
    }
    void Update(uint32 ms)
    {
        time += ms;
        for (int ran = 0; !events.empty() && events.begin()->first <= time; ++ran)
        {
            check(ran < 100, "an event that comes again and again in one update");
            std::function<void()> const event = events.begin()->second;
            events.erase(events.begin());
            event();
        }
    }
};

// What playerbots keeps of a bot's last move order, as far as its two refusals read it.
struct WorldPosition
{
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;
    float GetExactDist(float toX, float toY, float toZ) const
    {
        return std::sqrt((x - toX) * (x - toX) + (y - toY) * (y - toY) + (z - toZ) * (z - toZ));
    }
};
struct LastMovement
{
    WorldPosition lastMoveShort;
    uint32 msTime = 0;
    float lastdelayTime = 0.0f;
    MovementPriority priority = MovementPriority::MOVEMENT_NORMAL;
};
struct LastMovementValue
{
    LastMovement held;
    LastMovement& Get() { return held; }
    operator LastMovement&() { return held; }
};
// The last spell the bot began, and when, in seconds: playerbots sets it once the cast has started.
struct LastSpellCast
{
    uint32 id = 0;
    std::time_t timer = 0;
};
struct LastSpellCastValue
{
    LastSpellCast held;
    LastSpellCast& Get() { return held; }
};
struct SpellIdValue
{
    uint32 id = 0;
    uint32 Get() const { return id; }
};
struct Unit;
struct TargetValue
{
    Unit* unit = nullptr;
    Unit* Get() const { return unit; }
};
struct AiObjectContext
{
    TargetValue target;
    LastMovementValue lastMovement;
    LastSpellCastValue lastSpell;
    SpellIdValue spellId;
    std::map<std::string, uint32> spells;  // the bot's own, by name

    template <typename T>
    auto* GetValue(std::string const& name)
    {
        if constexpr (std::is_same_v<T, LastSpellCast&>)
        {
            check(name == "last spell cast", "the bot's last spell by its own name");
            return &lastSpell;
        }
        else if constexpr (std::is_same_v<T, Unit*>)
        {
            check(name == "current target", "the only unit the hold reads");
            return &target;
        }
        else
        {
            check(name == "last movement", "the only other value without a parameter that the run reads");
            return &lastMovement;
        }
    }
    template <typename T>
    SpellIdValue* GetValue(std::string const& name, std::string const& param)
    {
        check(name == "spell id", "the only value with a parameter that the hold reads");
        auto const it = spells.find(param);
        spellId.id = it == spells.end() ? 0 : it->second;
        return &spellId;
    }
};
#define AI_VALUE(type, name) context->GetValue<type>(name)->Get()
#define AI_VALUE2(type, name, param) context->GetValue<type>(name, param)->Get()
struct Spell
{
    SpellInfo info;
    uint32 state = SPELL_STATE_PREPARING;
    int left = 0;
    uint32 getState() const { return state; }
    int GetCastTimeRemaining() const { return left; }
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

// The map's lava: points within a yard of one of these are in it, as the liquid's status says (in it, or above it on
// a bridge).
struct Pool
{
    G3D::Vector3 at;
    LiquidStatus status;
};
std::vector<Pool> lava;

// The core's: an unknown height, and how far above a unit's own height WorldObject::GetMapHeight starts looking.
#define INVALID_HEIGHT -100000.0f
float const Z_OFFSET_FIND_HEIGHT = 2.0f;
float const GROUND = 50.0f;  // the floor everywhere, 3 yd under the bots, unless a test says otherwise for a spot
std::function<std::optional<float>(float x, float y)> floors;
float heightFrom = 0.0f;  // the height the last floor was looked for from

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
    // As the core's: the highest floor at or below the height it is given, which it looks from as it is.
    float GetHeight(uint32 /*phaseMask*/, float x, float y, float fromZ, bool /*vmap*/ = true,
                    float /*maxSearchDist*/ = 50.0f) const
    {
        heightFrom = fromZ;
        std::optional<float> const floor = floors ? floors(x, y) : std::nullopt;
        return floor ? *floor : GROUND;
    }
    LiquidData const GetLiquidData(uint32 /*phaseMask*/, float x, float y, float /*z*/, float /*collisionHeight*/,
                                   std::optional<uint8> /*wanted*/)
    {
        LiquidData data;
        for (Pool const& pool : lava)
            if (std::hypot(x - pool.at.x, y - pool.at.y) <= 1.0f)
            {
                data.Flags = MAP_LIQUID_TYPE_MAGMA;
                data.Status = pool.status;
            }
        return data;
    }
};

struct Creature;
struct Player;
std::vector<Creature*> world;  // every creature the grid searches see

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
    std::vector<CurrentSpellTypes> cut;  // the casts cut here, at once
    EventProcessor m_Events;
    bool inWorld = true;
    bool teleporting = false;
    bool removing = false;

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
    // As the core's (Object.cpp): it looks from the unit's own height, 2 yd at least, above the height it is given.
    float GetMapHeight(float atX, float atY, float fromZ) const
    {
        return map->GetHeight(GetPhaseMask(), atX, atY, fromZ + std::max(GetCollisionHeight(), Z_OFFSET_FIND_HEIGHT));
    }
    Spell* GetCurrentSpell(CurrentSpellTypes type) const { return current[type]; }
    void InterruptSpell(CurrentSpellTypes type)
    {
        cut.push_back(type);
        current[type] = nullptr;
    }
    bool IsInWorld() const { return inWorld; }
    bool IsBeingTeleported() const { return teleporting; }
    bool IsDuringRemoveFromWorld() const { return removing; }
    Spell* FindCurrentSpellBySpellId(uint32 id) const
    {
        for (Spell* spell : current)
            if (spell && spell->info.Id == id)
                return spell;
        return nullptr;
    }
    float GetExactDist2d(Unit const* other) const { return std::hypot(x - other->x, y - other->y); }
    float GetExactDist2d(Position const* to) const { return std::hypot(x - to->x, y - to->y); }
    bool moving = false;
    bool isMoving() const { return moving; }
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
    void RequestSpellInterrupt()
    {
        ++interrupts;
        requested = true;
    }
    // PlayerbotAIBase's: the bot decides nothing until its delay has run down, and each update of its AI sets a new
    // one.
    void SetNextCheckDelay(uint32 ms) { delay = ms; }
    uint32 GetReactDelay() const { return 500; }
    void YieldThread(Player* /*bot*/, uint32 ms) { delay = std::max(delay, ms); }
    AiObjectContext* GetAiObjectContext() { return &context; }

    std::set<std::string> strategies{ "cata-brc" };
    int interrupts = 0;
    bool requested = false;
    uint32 delay = 0;
    AiObjectContext context;
};
#define GET_PLAYERBOT_AI(object) ((object)->ai)

struct WorldSession
{
    bool loggingOut = false;
    bool IsLoggingOut() const { return loggingOut; }
};
// What an immunity on a player says of itself: against which schools, and how long it still lasts.
struct HeldAura
{
    int duration = 0;
    int GetDuration() const { return duration; }
};
struct AuraEffect
{
    int misc = 0;
    HeldAura* base = nullptr;
    int GetMiscValue() const { return misc; }
    HeldAura* GetBase() const { return base; }
};
struct Player : Unit
{
    bool rooted = false;
    std::map<uint32, std::vector<AuraEffect*>> effects;
    std::vector<AuraEffect*> const& GetAuraEffectsByType(AuraType type) const
    {
        static std::vector<AuraEffect*> const none;
        auto const it = effects.find(type);
        return it == effects.end() ? none : it->second;
    }
    PlayerbotAI* ai = nullptr;
    WorldSession session;
    WorldSession* GetSession() { return &session; }
    Player* ToPlayer() override { return this; }
};
// 0092's Rooted reads the root state and the root aura; a one-liner, so it is faked rather than extracted.
bool Rooted(Player* bot) { return bot->rooted; }

// The navmesh: a whole straight path to wherever it is asked, unless a test says otherwise for a spot. It counts the
// paths it builds, so a test sees every search. The core's generator keeps its last corridor and splices the next path
// onto it unless it is cleared (PathGenerator::BuildPolyPath), so a second path on an uncleared generator is refused.
struct Way
{
    uint32 type = PATHFIND_NORMAL;
    G3D::Vector3 end{ 0.0f, 0.0f, 0.0f };
    std::vector<G3D::Vector3> points;
    float length = 0.0f;
};
std::function<std::optional<Way>(Player const* from, G3D::Vector3 to)> navmesh;

class PathGenerator
{
public:
    explicit PathGenerator(Player const* owner) : owner(owner) {}
    // As the core's: it drops the corridor and the points, and keeps the last path's type and end.
    void Clear()
    {
        built = false;
        way.points.clear();
    }
    bool CalculatePath(float destX, float destY, float destZ, bool /*forceDest*/ = false)
    {
        if (built)
            throw std::runtime_error("a path built on the last one's corridor: the generator was not cleared");
        built = true;
        ++paths;
        if (!(std::fabs(destZ) <= 17066.0f))  // as the core's: an invalid height (no floor found) is refused, unset
            return false;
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
    bool built = false;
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

bool BrcSkullcrackerEscapeNow(Player* bot, Creature* romogg);
void BrcSkullcrackerCastStarts(Creature* romogg);
void BrcSkullcrackerWake(Player* bot, Creature* romogg, bool cuts);

namespace
{
#include "BrcCasterOf.inc"
#include "BrcInLavaOrSlime.inc"
#include "BrcWayOnFloor.inc"
#include "BrcPathTo.inc"
#include "BrcSearchEscape.inc"
#include "BrcActsNow.inc"
#include "BrcCountsAtBlow.inc"
#include "BrcImmuneToBlow.inc"
#include "BrcFreeInBlast.inc"
#include "BrcImmuneToThisBlow.inc"
#include "BrcCastOf.inc"
}  // namespace

#include "BrcEngagedBoss.inc"
#include "BrcSkullcrackerComing.inc"
#include "BrcSkullcrackerDanger.inc"
#include "BrcSkullcrackerCastStarts.inc"
#include "BrcSkullcrackerEscapeNow.inc"
#include "BrcSkullcrackerWake.inc"
#include "BrcSkullcrackerEscape.inc"
#include "BrcHoldsCharge.inc"
#include "BrcSkullcrackerRunAgain.inc"
#include "BrcSkullcrackerRunOrdered.inc"

struct StepAway
{
    bool refused = false;
};
class MovementAction
{
public:
    explicit MovementAction(AiObjectContext* values) : context(values) {}
    bool IsDuplicateMove(float x, float y, float z);
    bool IsWaitingForLastMove(MovementPriority priority);

    AiObjectContext* context;
};
#include "BrcIsDuplicateMove.inc"
#include "BrcIsWaitingForLastMove.inc"

// The run action, with its moves recorded.
struct Move
{
    float x;
    float y;
    float z;
    MovementPriority priority;
};
class BrcSkullcrackerRunAction : public MovementAction
{
public:
    explicit BrcSkullcrackerRunAction(Player* player) : MovementAction(player->ai->GetAiObjectContext()), bot(player) {}
    bool Execute(Event event);

    // As MovementAction::MoveTo: refused while playerbots' own checks say the last order still runs; else the bot sets
    // off, and the order is kept with the time its walk should take.
    bool Order(float x, float y, float z, MovementPriority priority)
    {
        if (IsDuplicateMove(x, y, z) || IsWaitingForLastMove(priority))
            return false;
        LastMovement& last = context->lastMovement.held;
        last.lastMoveShort = { x, y, z };
        last.msTime = getMSTime();
        last.lastdelayTime = 1000.0f * std::hypot(x - bot->x, y - bot->y) / 7.0f;
        last.priority = priority;
        bot->moving = true;
        return true;
    }

    bool MoveTo(uint32 /*mapId*/, float x, float y, float z, bool /*idle*/, bool /*react*/, bool /*normalOnly*/,
                bool /*exactWaypoint*/, MovementPriority priority)
    {
        if (!Order(x, y, z, priority))
            return false;
        moves.push_back({ x, y, z, priority });
        return true;
    }
    // Straight out on the bot's side, an ordinary combat move as MoveToSpot's.
    bool StepOutOf(Position const& center, float radius, StepAway& away)
    {
        away.refused = lowerFloor;
        if (lowerFloor)
            return false;
        if (!Order(center.x + (bot->x < center.x ? -radius : radius), bot->y, bot->z,
                   MovementPriority::MOVEMENT_COMBAT))
            return false;
        steps.push_back(radius);
        return true;
    }
    bool MoveAway(Unit* /*target*/, float distance)
    {
        if (lowerFloor || IsWaitingForLastMove(MovementPriority::MOVEMENT_COMBAT))
            return false;
        aways.push_back(distance);
        return true;
    }
    bool NoStepLeft(StepAway const& away)
    {
        stays += away.refused ? 1 : 0;
        return false;
    }

    Player* bot;
    std::vector<Move> moves;
    std::vector<float> steps;
    std::vector<float> aways;
    bool lowerFloor = false;  // every step away ends on a floor below the bot's
    int stays = 0;            // the tries that ended with such a spot and no step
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
    Map elsewhere;
    PlayerbotAI strayAI;
    Player stray = Bot(elsewhere, strayAI, 14, 104.0f);  // in his map's list, but on another map: leaving it
    Seat(instance, { &runner, &held, &outside, &stray });
    BrcRules::Caster const him{ romogg.instanceId, romogg.guid };
    Position to;
    // Up to patch 0108's cases its switch is off, which is the behaviour before it.
    sPlayerbotAIConfig.BrcSkullcrackerKeepRunning = false;

    // Patch 0109's cases are all read before the program fails, the ones its 13 yd zone changed among them.
    int failed0109 = 0;
    auto const quick = [&failed0109](bool pass, char const* what)
    {
        if (pass)
            return;
        std::cerr << "brc escape wiring regression (0109): " << what << "\n";
        ++failed0109;
    };

    // Inert: no other spell, caster or map starts anything, and with no cast nothing escapes.
    castListener.OnSpellPrepare(&other, &romogg, &other.info);
    romogg.entry = NPC_CHAINS_OF_WOE;
    castListener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
    romogg.entry = NPC_ROMOGG_BONECRUSHER;
    romogg.mapId = 0;
    castListener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
    romogg.mapId = BRC_MAP_ID;
    check(BrcRules::Escapes().Current(him) == 0 && paths == 0 && runnerAI.interrupts == 0 && runner.cut.empty(),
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

    // The cast starts: each free bot in its zone (13 yd) gets its escape searched and its cast cut, nobody else. The
    // listener runs in Rom'ogg's cast on his map's thread, which updates the bot and its AI as well, so it cuts the
    // cast itself (review M9 on #724): its engine runs on its next tick, not the one after.
    Spell heal{ { 2061, false } };
    runner.current[CURRENT_GENERIC_SPELL] = &heal;
    romogg.current[CURRENT_GENERIC_SPELL] = &skullcracker;
    castListener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
    check(BrcRules::Escapes().Current(him) == 1, "the cast is counted");
    check(runner.cut.size() == 1 && runner.cut[0] == CURRENT_GENERIC_SPELL && !runner.current[CURRENT_GENERIC_SPELL] &&
              runnerAI.interrupts == 0,
          "the free bot in its reach has its cast cut at once, by the listener itself, heals included");
    check(held.cut.empty() && outside.cut.empty() && rootedAI.interrupts == 0 && outsideAI.interrupts == 0,
          "a rooted bot and one 18 yd out are left alone");
    check(stray.cut.empty() && strayAI.interrupts == 0, "and so is one on another map (review M2)");
    check(paths == 8, "one search, nearest first, stopping after 8 valid paths, on a generator cleared for each");
    check(LastLog().rfind("playerbots: brc_escape_search instance=7 bot=11 cast=1 tried=8 valid=8 ms=", 0) == 0,
          "the search logs its instance, bot, cast, tries, valid paths and time");
    check(same(heightFrom, runner.z + BrcRules::ESCAPE_CLIMB),
          "each floor is looked for from 4 yd above the bot, no higher (review r2 N1)");
    check(BrcSkullcrackerEscape(&runner, &romogg, to) == BrcRules::MovePlan::Go && same(to.x, 117.0f) &&
              same(to.y, 200.0f) && same(to.z, GROUND),
          "its escape: 17 yd straight out on its side, on the floor there");

    // The trigger fires and the run goes there at once, ahead of every move, and never searches again in the cast.
    check(BrcSkullcrackerDanger(&runner), "in danger: free, within 13 yd, the cast coming");
    check(runnerRun.Execute(Event()) && runnerRun.moves.size() == 1 && same(runnerRun.moves[0].x, 117.0f) &&
              same(runnerRun.moves[0].y, 200.0f) && same(runnerRun.moves[0].z, GROUND) &&
              runnerRun.moves[0].priority == MovementPriority::MOVEMENT_FORCED,
          "the run takes it to its escape, as a forced move");
    for (int tick = 0; tick < 5; ++tick)
        runnerRun.Execute(Event());
    rootListener.OnAuraRemove(&runner, &chainsGone, AURA_REMOVE_BY_DEFAULT);
    check(paths == 8, "ticks and later events in the same cast reuse the search");
    check(runnerAI.interrupts == 1, "a later root dropping still has its AI cut its cast, as it will move");
    runner.x = 116.5f;
    std::size_t const movesBefore = runnerRun.moves.size();
    check(BrcSkullcrackerEscape(&runner, &romogg, to) == BrcRules::MovePlan::Stay && !runnerRun.Execute(Event()) &&
              runnerRun.moves.size() == movesBefore,
          "within a yard of its escape it stays");
    rootListener.OnAuraRemove(&runner, &chainsGone, AURA_REMOVE_BY_DEFAULT);
    check(runnerAI.interrupts == 1, "and a root dropping then cuts nothing: it will not move (review M3)");
    runner.x = 105.0f;
    BrcSkullcrackerRunAction outsideRun(&outside);
    check(!BrcSkullcrackerDanger(&outside) && !outsideRun.Execute(Event()) && outsideRun.moves.empty() &&
              outsideRun.steps.empty(),
          "a bot out of the zone does not move");

    // The rooted bot's root drops mid-cast, while it casts: it is searched for and its cast cut, so the trigger fires
    // on its next tick. Not while it leaves the world, teleports or logs out (review M2), and through its AI: this
    // runs inside the aura's removal.
    held.current[CURRENT_GENERIC_SPELL] = &heal;
    rootListener.OnAuraRemove(&held, &slowGone, AURA_REMOVE_BY_DEFAULT);
    check(paths == 8 && rootedAI.interrupts == 0, "an aura that roots nobody dropping does nothing");
    held.rooted = false;
    held.inWorld = false;
    rootListener.OnAuraRemove(&held, &chainsGone, AURA_REMOVE_BY_DEFAULT);
    held.inWorld = true;
    held.teleporting = true;
    rootListener.OnAuraRemove(&held, &chainsGone, AURA_REMOVE_BY_DEFAULT);
    held.teleporting = false;
    held.session.loggingOut = true;
    rootListener.OnAuraRemove(&held, &chainsGone, AURA_REMOVE_BY_DEFAULT);
    held.session.loggingOut = false;
    held.removing = true;
    rootListener.OnAuraRemove(&held, &chainsGone, AURA_REMOVE_BY_DEFAULT);
    held.removing = false;
    check(paths == 8 && rootedAI.interrupts == 0 && held.cut.empty(),
          "out of the world, teleporting, logging out or being removed: no search and no cut");
    // Patch 0115: Hand of Protection takes the root off, and the blow does nothing to who is under it: its heal goes
    // on. It runs at its next decision all the same, so its way out is searched.
    HeldAura hand{ 2001 };
    AuraEffect shield{ 1, &hand };
    held.effects[SPELL_AURA_SCHOOL_IMMUNITY] = { &shield };
    skullcracker.left = 2000;
    rootListener.OnAuraRemove(&held, &chainsGone, AURA_REMOVE_BY_DEFAULT);
    quick(paths == 16 && rootedAI.interrupts == 0 && held.cut.empty(),
          "immune until the blow has landed: its way out is searched, and its cast is kept");
    quick(BrcSkullcrackerEscape(&held, &romogg, to) == BrcRules::MovePlan::Go && same(to.x, 83.0f),
          "so that it runs by a checked way, not by the old step-out");
    hand.duration = 2000;  // from here on it is over as the blow lands, so it must run
    rootListener.OnAuraRemove(&held, &chainsGone, AURA_REMOVE_BY_DEFAULT);
    check(rootedAI.interrupts == 1 && held.cut.empty() && paths == 16,
          "its root dropping: one search, and its cast cut by its AI, heals included");
    check(BrcSkullcrackerDanger(&held), "and the trigger fires on its next tick");
    check(BrcSkullcrackerEscape(&held, &romogg, to) == BrcRules::MovePlan::Go && same(to.x, 83.0f),
          "its escape: 17 yd straight out on its own side");
    rootListener.OnAuraRemove(&held, &chainsGone, AURA_REMOVE_BY_DEFAULT);
    check(paths == 16, "a second root dropping in the same cast searches nothing");
    held.current[CURRENT_GENERIC_SPELL] = nullptr;

    // One that comes into its reach later in the cast, with no root dropping, was never searched: its plan says so
    // (review M5), apart from a search that found nothing, and the old step-out runs.
    outside.x = 112.0f;
    check(BrcSkullcrackerDanger(&outside) &&
              BrcSkullcrackerEscape(&outside, &romogg, to) == BrcRules::MovePlan::Unsearched,
          "a bot never searched in the cast: unsearched");
    check(outsideRun.Execute(Event()) && outsideRun.moves.empty() && outsideRun.steps.size() == 1,
          "and it takes the old step-out");
    quick(same(outsideRun.steps[0], 14.0f), "which goes to 14 yd, a yard past the zone");
    check(paths == 16, "with no search");

    // A new cast searches again. One 13 yd out, as near as a close spot puts it, is out of it (0109): no search, and
    // its cast is kept. A channel is cut as a cast is.
    outside.x = 113.0f;
    outside.current[CURRENT_GENERIC_SPELL] = &heal;
    Spell channel{ { 15407, false } };
    runner.current[CURRENT_CHANNELED_SPELL] = &channel;
    castListener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
    check(BrcRules::Escapes().Current(him) == 2, "a new cast");
    quick(paths == 32, "every bot in its zone is searched again, and one 13 yd out isn't");
    quick(!BrcSkullcrackerDanger(&outside) && outside.current[CURRENT_GENERIC_SPELL] == &heal && outside.cut.empty(),
          "it stays put, and its cast is kept");
    check(runner.cut.size() == 2 && runner.cut[1] == CURRENT_CHANNELED_SPELL &&
              !runner.current[CURRENT_CHANNELED_SPELL],
          "a channel is cut at once");
    outside.current[CURRENT_GENERIC_SPELL] = nullptr;
    outside.x = 118.0f;

    // Each cast below searches again: the runner's nearest candidate (117, 200) is refused for another one 17 yd or
    // more out.
    auto const refusedNearest = [&](char const* what)
    {
        castListener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
        check(BrcSkullcrackerEscape(&runner, &romogg, to) == BrcRules::MovePlan::Go &&
                  std::hypot(to.x - romogg.x, to.y - romogg.y) >= 16.99f &&
                  !(same(to.x, 117.0f) && same(to.y, 200.0f)),
              what);
    };
    auto const nearest = [](Player const* from, G3D::Vector3 spot)
    { return from->guid == 11 && same(spot.x, 117.0f) && same(spot.y, 200.0f); };

    // A wall: no whole path.
    navmesh = [&](Player const* from, G3D::Vector3 spot) -> std::optional<Way>
    {
        if (nearest(from, spot))
            return Way{ PATHFIND_INCOMPLETE, { 110.0f, 200.0f, GROUND }, {}, 5.0f };
        return std::nullopt;
    };
    refusedNearest("a candidate behind a wall is skipped for a reachable one 17 yd or more out");
    // The core's answer for a missing navmesh tile or a hole in it, and one cut short (review M7).
    navmesh = [&](Player const* from, G3D::Vector3 spot) -> std::optional<Way>
    {
        if (nearest(from, spot))
            return Way{ PATHFIND_NORMAL | PATHFIND_NOT_USING_PATH, spot, { { from->x, from->y, from->z }, spot },
                        12.0f };
        return std::nullopt;
    };
    refusedNearest("a straight line where the navmesh has no path is skipped");
    navmesh = [&](Player const* from, G3D::Vector3 spot) -> std::optional<Way>
    {
        if (nearest(from, spot))
            return Way{ PATHFIND_NORMAL | PATHFIND_SHORT, spot, { { from->x, from->y, from->z }, spot }, 12.0f };
        return std::nullopt;
    };
    refusedNearest("a path cut short is skipped");
    // Another level (review M4): a candidate down a ledge, and a path that ends on a floor below its candidate's.
    navmesh = nullptr;
    floors = [](float x, float y) -> std::optional<float>
    {
        if (same(x, 117.0f) && same(y, 200.0f))
            return GROUND - 6.0f;
        return std::nullopt;
    };
    refusedNearest("a candidate 9 yd down a ledge is skipped");
    floors = nullptr;
    navmesh = [&](Player const* from, G3D::Vector3 spot) -> std::optional<Way>
    {
        if (nearest(from, spot))
            return Way{ PATHFIND_NORMAL, { spot.x, spot.y, GROUND - 5.0f }, { { from->x, from->y, from->z }, spot },
                        12.0f };
        return std::nullopt;
    };
    refusedNearest("a path ending 5 yd below its candidate is skipped");
    // Lava: a path through it is skipped the same way.
    lava = { { { 111.0f, 200.0f, GROUND }, LIQUID_MAP_IN_WATER } };
    navmesh = [&](Player const* from, G3D::Vector3 spot) -> std::optional<Way>
    {
        if (nearest(from, spot))
            return Way{ PATHFIND_NORMAL, spot, { { from->x, from->y, from->z }, { 111.0f, 200.0f, GROUND }, spot },
                        12.0f };
        return std::nullopt;
    };
    refusedNearest("a path through lava is skipped");
    // ... but not one over it, on a bridge (review M7).
    lava = { { { 111.0f, 200.0f, GROUND }, LIQUID_MAP_ABOVE_WATER } };
    castListener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
    check(BrcSkullcrackerEscape(&runner, &romogg, to) == BrcRules::MovePlan::Go && same(to.x, 117.0f) &&
              same(to.y, 200.0f),
          "a path above lava is no hazard");
    lava.clear();

    // No way out: the search tries all 64, and the old step-out runs. His next cast comes 35 s later.
    now += 35000;
    navmesh = [](Player const*, G3D::Vector3 spot) -> std::optional<Way>
    { return Way{ PATHFIND_NOPATH, spot, {}, 0.0f }; };
    int const before = paths;
    castListener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
    quick(paths - before == 128, "both bots in its zone try all 64");
    quick(LastLog().find(" tried=64 valid=0 ") != std::string::npos, "the search logs no valid path");
    quick(LastLog().find(" to_yd=-1.00 ") != std::string::npos, "and no distance, since there is no spot");
    check(BrcSkullcrackerEscape(&runner, &romogg, to) == BrcRules::MovePlan::NoPath,
          "searched with no path: the plan says so");
    BrcSkullcrackerRunAction lost(&runner);
    check(lost.Execute(Event()) && lost.moves.empty() && lost.steps.size() == 1, "and the old step-out runs");
    quick(same(lost.steps[0], 14.0f), "a yard past the zone");
    navmesh = nullptr;

    // A rooted bot never gets the escape; nor a dead one, one without the strategy, or one off the map.
    held.rooted = true;
    int searchedFrom = paths;
    castListener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
    check(paths - searchedFrom == 8 && !BrcSkullcrackerDanger(&held), "a rooted bot never escapes");
    runner.alive = false;
    searchedFrom = paths;
    castListener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
    check(paths == searchedFrom, "nor a dead one");
    runner.alive = true;
    runnerAI.strategies.clear();
    castListener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
    check(paths == searchedFrom, "nor one without the dungeon's strategy");
    runnerAI.strategies = { "cata-brc" };
    runner.mapId = 0;
    check(!BrcSkullcrackerDanger(&runner), "nor one off map 645");
    runner.mapId = BRC_MAP_ID;
    romogg.current[CURRENT_GENERIC_SPELL] = nullptr;
    check(!BrcSkullcrackerDanger(&runner), "and with the cast over, nobody is in danger");

    // A path the core refuses (no floor found: an invalid height) is no whole path, explicitly: the core's Clear keeps
    // the last path's type and end, so they say nothing about this one (review r2 N3).
    {
        PathGenerator path(&runner);
        check(PathTo(&runner, path, { 117.0f, 200.0f }).normal, "a whole path first");
        floors = [](float, float) -> std::optional<float> { return INVALID_HEIGHT; };
        BrcRules::EscapePath const refused = PathTo(&runner, path, { 117.0f, 200.0f });
        check(!refused.normal && !refused.level, "then one the core refuses is neither whole nor on the bot's level");
        floors = nullptr;
    }

    // Patch 0108: a free bot keeps running. playerbots refuses an order again for the time the walk should take, and the
    // same spot for 5 s, whether the bot still moves or not. Every case below is read before the program fails.
    int failed = 0;
    auto const expect = [&failed](bool pass, char const* what)
    {
        if (pass)
            return;
        std::cerr << "brc escape wiring regression (0108): " << what << "\n";
        ++failed;
    };
    auto const lines = [](std::string const& start)
    {
        return std::count_if(logged.begin(), logged.end(),
                             [&start](std::string const& line) { return line.rfind(start, 0) == 0; });
    };
    now += 35000;
    sPlayerbotAIConfig.BrcSkullcrackerKeepRunning = true;
    romogg.current[CURRENT_GENERIC_SPELL] = &skullcracker;
    PlayerbotAI chargerAI;
    Player charger = Bot(instance, chargerAI, 21, 105.0f);
    Seat(instance, { &charger });
    castListener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
    std::string const cast = std::to_string(BrcRules::Escapes().Current(him));
    std::string const again = "playerbots: brc_escape_again instance=7 bot=21 cast=" + cast;
    {
        BrcSkullcrackerRunAction run(&charger);
        // One of its updates: how long after the last, where it is by then, and whether it moves.
        auto const update = [&](uint32 ms, float x, bool moves)
        {
            now += ms;
            charger.x = x;
            charger.moving = moves;
            return run.Execute(Event());
        };
        expect(run.Execute(Event()) && run.moves.size() == 1, "the first order goes");
        expect(lines(again) == 0, "and isn't logged as one more");
        expect(!update(100, 105.7f, true) && !update(100, 106.4f, true) && run.moves.size() == 1,
               "a bot on its way is left alone");
        expect(update(800, 108.0f, false) && run.moves.size() == 2 && same(run.moves.back().x, 117.0f),
               "one that stands still in his reach is ordered again at once, though its walk's time isn't up");
        expect(LastLog() == again + " order=2 yd=8.00 moving=0 casting=0",
               "logged with the order's number and its distance");
        expect(!update(100, 108.7f, true) && !update(100, 108.7f, true) && update(100, 108.7f, true),
               "one that moves but gets nowhere is ordered again at the second such update");
        expect(LastLog() == again + " order=3 yd=8.70 moving=1 casting=0", "and logged so");
        expect(!update(100, 108.7f, true), "but never at every update");
        expect(!update(100, 109.4f, true) && !update(100, 110.1f, true), "on its way again: left alone");
        std::size_t const moved = run.moves.size();
        expect(update(3000, 111.0f, false) && run.moves.size() == moved + 1,
               "its walk's time is up, but the same spot is refused for 5 s: ordered again too");
        // What held it up: its engine doesn't run while it makes a hard cast, so by the next order that cast is over.
        spellMgr.spells = { { 2061, { 2061 } }, { 139, { 139 } }, { 64843, { 64843 } } };
        spellMgr.spells[2061].castTime = 1500;
        spellMgr.spells[64843].channeled = true;
        LastSpellCast& began = chargerAI.context.lastSpell.held;
        began = { 2061, 500 };
        expect(update(1500, 111.0f, false) && LastLog().find(" moving=0 casting=2061") != std::string::npos,
               "one that made a hard cast since its last order is logged as casting, not as standing");
        expect(update(100, 111.0f, false) && LastLog().find(" moving=0 casting=0") != std::string::npos,
               "the same cast isn't told twice");
        began = { 2061, 502 };
        expect(update(1500, 111.0f, false) && LastLog().find(" casting=2061") != std::string::npos,
               "the same spell begun again is");
        began = { 139, 503 };
        expect(update(100, 111.0f, false) && LastLog().find(" casting=0") != std::string::npos,
               "an instant holds nobody up");
        began = { 64843, 504 };
        expect(update(100, 111.0f, false) && LastLog().find(" casting=64843") != std::string::npos, "a channel does");
        std::size_t const moved2 = run.moves.size();
        sPlayerbotAIConfig.BrcSkullcrackerKeepRunning = false;
        expect(!update(1000, 111.0f, false) && !update(1000, 111.0f, false) && run.moves.size() == moved2,
               "switched off, it stands there until the 5 s are over, as before");
        sPlayerbotAIConfig.BrcSkullcrackerKeepRunning = true;
        charger.x = 116.5f;
        std::size_t const all = run.moves.size();
        expect(!run.Execute(Event()) && run.moves.size() == all, "within a yard of its spot it still stays");
    }
    {
        // Never searched in this cast, so the old step-out: the same, with no spot to get nearer to.
        PlayerbotAI lateAI;
        Player late = Bot(instance, lateAI, 22, 110.0f);
        BrcSkullcrackerRunAction run(&late);
        expect(run.Execute(Event()) && run.steps.size() == 1, "the step-out goes");
        now += 300;
        late.x = 111.0f;
        expect(!run.Execute(Event()) && run.steps.size() == 1 && run.aways.empty(), "and is left alone on its way");
        now += 100;
        late.moving = false;
        expect(run.Execute(Event()) && run.steps.size() == 2, "it stands still: it steps out again");
        expect(LastLog() == "playerbots: brc_escape_again instance=7 bot=22 cast=" + cast +
                                " order=2 yd=11.00 moving=0 casting=0",
               "logged the same way");
    }
    {
        // Patch 0123: every step out leads down to a lower floor. It stays, and the end of the try says so.
        PlayerbotAI edgeAI;
        Player edge = Bot(instance, edgeAI, 97, 110.0f);
        BrcSkullcrackerRunAction run(&edge);
        run.lowerFloor = true;
        expect(!run.Execute(Event()) && run.moves.empty() && run.steps.empty() && run.aways.empty() && run.stays == 1,
               "nobody jumps out of the blast");
    }
    {
        // Only a spot across him is free: the way there leads past him, and is a way all the same.
        PlayerbotAI acrossAI;
        Player across = Bot(instance, acrossAI, 23, 105.0f);
        Seat(instance, { &across });
        navmesh = [](Player const*, G3D::Vector3 spot) -> std::optional<Way>
        {
            if (same(spot.x, 83.0f) && same(spot.y, 200.0f))
                return std::nullopt;
            return Way{ PATHFIND_NOPATH, spot, {}, 0.0f };
        };
        castListener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
        navmesh = nullptr;
        BrcSkullcrackerRunAction run(&across);
        expect(run.Execute(Event()) && run.moves.size() == 1 && same(run.moves[0].x, 83.0f), "it goes across him");
        for (float x : { 104.3f, 103.6f, 102.9f, 102.2f, 101.5f })
        {
            now += 100;
            across.x = x;
            run.Execute(Event());
        }
        expect(run.moves.size() == 1, "nearer to him, but nearer its spot too: its walk is never started anew");
        Seat(instance, { &charger });
    }

    // ... and a free bot casts nothing that takes it to its target while the blow comes: a charge effect (96 or 149) in
    // the spell's data, or Killing Spree, whose jumps are its script's.
    spellMgr.spells = {
        { 54785, { 54785, false, { SPELL_EFFECT_CHARGE, SPELL_EFFECT_TRIGGER_SPELL } } },
        { 25275, { 25275, false, { SPELL_EFFECT_CHARGE, SPELL_EFFECT_TRIGGER_SPELL } } },
        { 16979, { 16979, false, { SPELL_EFFECT_CHARGE, SPELL_EFFECT_TRIGGER_SPELL } } },
        { 3411, { 3411, false, { SPELL_EFFECT_CHARGE, SPELL_EFFECT_APPLY_AURA } } },
        { 99001, { 99001, false, { SPELL_EFFECT_CHARGE_DEST } } },  // made up: no class spell of a bot's has it
        { 51690, { 51690, false, { SPELL_EFFECT_APPLY_AURA } } },
        { 1953, { 1953, false, { SPELL_EFFECT_LEAP, SPELL_EFFECT_APPLY_AURA } } },
        { 781, { 781, false, { SPELL_EFFECT_LEAP_BACK } } },
        { 47809, { 47809, false, { SPELL_EFFECT_SCHOOL_DAMAGE } } },
    };
    chargerAI.context.spells = { { "demon charge", 54785 },  { "intercept", 25275 },    { "feral charge - bear", 16979 },
                                 { "intervene", 3411 },      { "charge to a place", 99001 }, { "killing spree", 51690 },
                                 { "blink", 1953 },          { "disengage", 781 },      { "shadow bolt", 47809 } };
    charger.x = 105.0f;
    std::string const heldNow =
        "playerbots: brc_charge_held instance=7 bot=21 cast=" + std::to_string(BrcRules::Escapes().Current(him)) +
        " spell=";
    for (char const* name :
         { "demon charge", "intercept", "feral charge - bear", "intervene", "charge to a place", "killing spree" })
        expect(BrcHoldsCharge(&charger, name), (std::string("held: ") + name).c_str());
    // Blink and Disengage leap away from the bot's target: out of the blast when that is him, perhaps into it when not.
    chargerAI.context.target.unit = &romogg;
    for (char const* name : { "blink", "disengage", "shadow bolt", "a spell it doesn't have" })
        expect(!BrcHoldsCharge(&charger, name), (std::string("not held: ") + name).c_str());
    expect(BrcHoldsCharge(&charger, "demon charge"), "a charge at him is held: he stands in the middle of the blast");
    expect(lines(heldNow + "54785") == 1 && lines(heldNow + "51690") == 1 && lines(heldNow) == 6,
           "each held spell is logged once a cast, however often it is asked for");
    Creature add;
    add.map = &instance;
    chargerAI.context.target.unit = &add;
    expect(BrcHoldsCharge(&charger, "blink") && BrcHoldsCharge(&charger, "disengage"),
           "a leap away from anyone else is held");
    expect(lines(heldNow + "1953") == 1 && lines(heldNow + "781") == 1, "and logged as the others are");
    expect(!BrcHoldsCharge(&charger, "shadow bolt"), "a spell that moves nobody isn't, whatever the target");
    chargerAI.context.target.unit = nullptr;
    expect(BrcHoldsCharge(&charger, "blink"), "with no target there is no telling where a leap goes: held");
    charger.x = 130.0f;
    expect(BrcHoldsCharge(&charger, "demon charge"), "a bot out of the blast isn't taken back into it either");
    charger.rooted = true;
    expect(!BrcHoldsCharge(&charger, "demon charge"), "a rooted bot isn't free: nothing of its own is held");
    charger.rooted = false;
    sPlayerbotAIConfig.BrcSkullcrackerKeepRunning = false;
    expect(!BrcHoldsCharge(&charger, "demon charge"), "switched off, nothing is held");
    sPlayerbotAIConfig.BrcSkullcrackerKeepRunning = true;
    romogg.current[CURRENT_GENERIC_SPELL] = nullptr;
    expect(!BrcHoldsCharge(&charger, "demon charge"), "nor with no Skullcracker coming");
    romogg.current[CURRENT_GENERIC_SPELL] = &skullcracker;
    castListener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
    std::size_t const before0108 = logged.size();
    expect(BrcHoldsCharge(&charger, "demon charge") && logged.size() == before0108 + 1, "a new cast logs it again");

    // Patch 0108: a bot whose root drops in the blast decides at once. Its own time for it would be up to 0.7 s off,
    // and with a cast to cut first, twice that.
    //
    // One update of a bot, in the core's order: its events, its auras (what drops then), its AI. The AI is as
    // PlayerbotAI::UpdateAI: it waits for its delay, then cuts a cast it was asked to cut or waits for one, else it
    // decides, which here is the run alone; and each of these ends in a new delay.
    auto const updateBot = [](BrcSkullcrackerRunAction& run, uint32 ms, std::function<void()> const& auras)
    {
        Player& bot = *run.bot;
        PlayerbotAI& ai = *bot.ai;
        bot.m_Events.Update(ms);
        if (auras)
            auras();
        ai.delay = ai.delay > ms ? ai.delay - ms : 0;
        if (ai.delay)
            return;
        Spell const* spell = bot.current[CURRENT_GENERIC_SPELL];
        bool const prepares = spell && spell->state == SPELL_STATE_PREPARING;
        if (prepares || (ai.requested && bot.current[CURRENT_CHANNELED_SPELL]))
        {
            if (ai.requested)
                bot.InterruptSpell(prepares ? CURRENT_GENERIC_SPELL : CURRENT_CHANNELED_SPELL);
        }
        else
            run.Execute(Event());
        ai.requested = false;
        ai.YieldThread(&bot, ai.GetReactDelay());
    };
    auto const drop = [&](Player& bot)
    {
        bot.rooted = false;
        rootListener.OnAuraRemove(&bot, &chainsGone, AURA_REMOVE_BY_DEFAULT);
    };
    // A new cast of his, with these bots in his blast and rooted.
    auto const newCast = [&](std::vector<Player*> const& bots)
    {
        now += 35000;
        romogg.current[CURRENT_GENERIC_SPELL] = &skullcracker;
        Seat(instance, bots);
        for (Player* bot : bots)
            bot->rooted = true;
        castListener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
    };
    {
        // After how many updates of 50 ms the order goes out: 0 is the one in which the root drops, when that is the
        // bot's own. Else it drops between two of them, as the chain dies. -2: something else happened, too.
        auto const ordered = [&](Spell* cast, CurrentSpellTypes type, bool ownUpdate, bool isCut)
        {
            PlayerbotAI ai;
            Player bot = Bot(instance, ai, 31, 105.0f);
            newCast({ &bot });
            bot.current[type] = cast;
            ai.delay = 600;
            BrcSkullcrackerRunAction run(&bot);
            if (!ownUpdate)
                drop(bot);
            for (int update = ownUpdate ? 0 : 1; update < 40; ++update)
            {
                now += 50;
                updateBot(run, 50, update == 0 ? std::function<void()>([&]() { drop(bot); }) : nullptr);
                if (run.moves.empty() && run.steps.empty())
                    continue;
                std::vector<CurrentSpellTypes> const expected(isCut ? 1 : 0, type);
                return run.steps.empty() && bot.cut == expected ? update : -2;
            }
            return -1;
        };
        Spell cast{ { 2061, false } };
        Spell flying{ { 47809, false } };
        flying.state = SPELL_STATE_DELAYED;
        expect(ordered(nullptr, CURRENT_GENERIC_SPELL, true, false) == 0,
               "its root drops in its own update: it runs in the same one");
        expect(ordered(nullptr, CURRENT_GENERIC_SPELL, false, false) == 1,
               "it drops between two of its updates: it runs in the next");
        expect(ordered(&cast, CURRENT_GENERIC_SPELL, true, true) == 1,
               "in the middle of a cast: that is cut and the bot runs, both in the next update");
        expect(ordered(&cast, CURRENT_GENERIC_SPELL, false, true) == 1, "the same when it drops between two");
        expect(ordered(&cast, CURRENT_CHANNELED_SPELL, true, true) == 1, "a channel as a cast");
        expect(ordered(&cast, CURRENT_CHANNELED_SPELL, false, true) == 1, "between two updates as well");
        expect(ordered(&flying, CURRENT_GENERIC_SPELL, false, false) == 1, "a bolt in flight holds nobody up: not cut");
    }
    {
        // All five roots drop in one update, and each bot's ten nearest spots are refused: 18 paths each. They are
        // spread over three updates, and nobody runs before its search, though each would have decided by itself now.
        std::vector<PlayerbotAI> ais(5);
        std::vector<Player> bots;
        std::vector<Player*> all;
        for (std::size_t i = 0; i < ais.size(); ++i)
            bots.push_back(Bot(instance, ais[i], 32 + i, 105.0f));
        std::vector<BrcSkullcrackerRunAction> runs;
        for (Player& bot : bots)
        {
            all.push_back(&bot);
            runs.emplace_back(&bot);
            bot.ai->delay = 50;
        }
        // A sixth stands outside the blast. Its root drops after the others', with no search left in that update.
        PlayerbotAI outerAI;
        Player outer = Bot(instance, outerAI, 38, 118.0f);
        outerAI.delay = 300;
        all.push_back(&outer);
        newCast(all);
        std::map<uint64, int> asked;
        navmesh = [&asked](Player const* from, G3D::Vector3 spot) -> std::optional<Way>
        {
            if (asked[from->guid]++ < 10)
                return Way{ PATHFIND_NOPATH, spot, {}, 0.0f };
            return std::nullopt;
        };
        std::vector<int> tried;
        std::vector<std::ptrdiff_t> running;
        for (int update = 0; update < 4; ++update)
        {
            now += 50;
            int const before = paths;
            for (BrcSkullcrackerRunAction& run : runs)
                updateBot(run, 50, update == 0 ? std::function<void()>([&]() { drop(*run.bot); }) : nullptr);
            if (update == 0)
                drop(outer);
            tried.push_back(paths - before);
            running.push_back(std::count_if(runs.begin(), runs.end(),
                                            [](BrcSkullcrackerRunAction const& run) { return !run.moves.empty(); }));
        }
        navmesh = nullptr;
        expect(tried == std::vector<int>{ 36, 36, 18, 0 }, "five searches at once: two in each update, no more");
        expect(running == std::vector<std::ptrdiff_t>{ 2, 4, 5, 5 }, "each bot runs in the update of its search");
        expect(std::all_of(runs.begin(), runs.end(), [](BrcSkullcrackerRunAction const& run)
                           { return run.steps.empty() && run.moves.size() == 1; }),
               "to its searched spot, never by the old step-out, and once");
        expect(outerAI.delay == 300 && outer.m_Events.events.empty(), "one outside the blast waits for no search");
    }
    {
        // The same limit as the cast starts, with all five free and their ten nearest spots refused again. Two are
        // searched at once. The others' casts go on and they decide nothing, until their own search one or two updates
        // later. In the update of the start itself, where the bots come after him, nobody else is searched.
        std::vector<PlayerbotAI> ais(5);
        std::vector<Player> bots;
        std::vector<Player*> all;
        Spell cast{ { 2061, false } };
        for (std::size_t i = 0; i < ais.size(); ++i)
            bots.push_back(Bot(instance, ais[i], 51 + i, 105.0f));
        std::vector<BrcSkullcrackerRunAction> runs;
        for (std::size_t i = 0; i < bots.size(); ++i)
        {
            all.push_back(&bots[i]);
            runs.emplace_back(&bots[i]);
            bots[i].ai->delay = 50;
            if (i % 2 == 0)
                bots[i].current[CURRENT_GENERIC_SPELL] = &cast;
        }
        PlayerbotAI tiedAI;
        Player tied = Bot(instance, tiedAI, 56, 105.0f);
        tied.rooted = true;
        PlayerbotAI outerAI;
        Player outer = Bot(instance, outerAI, 57, 118.0f);
        for (Player* bot : { &tied, &outer })
        {
            bot->ai->delay = 300;
            bot->current[CURRENT_GENERIC_SPELL] = &cast;
            all.push_back(bot);
        }
        std::map<uint64, int> asked;
        navmesh = [&asked](Player const* from, G3D::Vector3 spot) -> std::optional<Way>
        {
            if (asked[from->guid]++ < 10)
                return Way{ PATHFIND_NOPATH, spot, {}, 0.0f };
            return std::nullopt;
        };
        now += 35000;
        romogg.current[CURRENT_GENERIC_SPELL] = &skullcracker;
        Seat(instance, all);
        int before = paths;
        castListener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
        std::vector<int> tried{ paths - before };
        expect(bots[0].cut.size() == 1 && bots[2].cut.empty() && bots[4].cut.empty(),
               "the start cuts the cast of one it searched, and lets the others' go on");
        std::vector<std::ptrdiff_t> running;
        for (int update = 0; update < 4; ++update)
        {
            before = paths;
            for (BrcSkullcrackerRunAction& run : runs)
                updateBot(run, 50, nullptr);
            tried.push_back(paths - before);
            running.push_back(std::count_if(runs.begin(), runs.end(),
                                            [](BrcSkullcrackerRunAction const& run) { return !run.moves.empty(); }));
            now += 50;
        }
        expect(tried == std::vector<int>{ 36, 0, 36, 18, 0 }, "five free at the start: two in each update");
        expect(running == std::vector<std::ptrdiff_t>{ 2, 4, 5, 5 }, "each runs once it was searched, none before");
        expect(std::all_of(runs.begin(), runs.end(), [](BrcSkullcrackerRunAction const& run)
                           { return run.steps.empty() && run.moves.size() == 1; }),
               "at the start too: to its searched spot, never by the old step-out, and once");
        std::vector<CurrentSpellTypes> const once{ CURRENT_GENERIC_SPELL };
        expect(bots[0].cut == once && bots[2].cut == once && bots[4].cut == once && bots[1].cut.empty() &&
                   bots[3].cut.empty(),
               "each cast in the way is cut, once");
        for (Player* bot : { &tied, &outer })
            expect(bot->ai->delay == 300 && bot->cut.empty() && bot->m_Events.events.empty(),
                   "past the limit, a rooted bot and one outside the blast are still left alone");
        // Switched off: all at once, as before patch 0108, and the last one's cast is cut there too.
        asked.clear();
        bots[4].current[CURRENT_GENERIC_SPELL] = &cast;
        now += 35000;
        sPlayerbotAIConfig.BrcSkullcrackerKeepRunning = false;
        before = paths;
        castListener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
        sPlayerbotAIConfig.BrcSkullcrackerKeepRunning = true;
        navmesh = nullptr;
        expect(paths - before == 90 && bots[4].m_Events.events.empty() && bots[4].cut.size() == 2 &&
                   ais[4].interrupts == 0,
               "switched off: the start searches all five and cuts their casts itself");
    }
    {
        // The blow reaches 12 yd, and a bot has to be 13 yd out. Between the two it is in his blast as well.
        PlayerbotAI ai;
        Player edge = Bot(instance, ai, 58, 112.5f);
        Seat(instance, { &edge });
        now += 35000;
        castListener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
        BrcRules::Escape found;
        expect(BrcRules::Escapes().Known(edge.guid, him, BrcRules::Escapes().Current(him), found) && found.found,
               "12.5 yd out as the cast starts: its escape is searched");
        newCast({ &edge });
        ai.delay = 600;
        drop(edge);
        expect(ai.delay == 0, "its root drops 12.5 yd out: it decides at once");
    }
    {
        // Patch 0115: immune until the blow has landed. Its way out is known for when it next decides, but nothing
        // hurries it.
        PlayerbotAI ai;
        Player safe = Bot(instance, ai, 59, 105.0f);
        HeldAura shieldAura{ 60000 };
        AuraEffect shield{ 1, &shieldAura };
        safe.effects[SPELL_AURA_SCHOOL_IMMUNITY] = { &shield };
        auto const searched = [&]()
        {
            BrcRules::Escape found;
            return BrcRules::Escapes().Known(safe.guid, him, BrcRules::Escapes().Current(him), found) && found.found;
        };
        Spell cast{ { 2061, false } };
        newCast({ &safe });
        safe.current[CURRENT_GENERIC_SPELL] = &cast;
        ai.delay = 600;
        drop(safe);
        expect(searched(), "immune as its root drops: its way out is searched");
        // Waking it would only set an event down for its next update, and that one cuts.
        now += 50;
        safe.m_Events.Update(50);
        expect(ai.delay == 600 && ai.interrupts == 0 && safe.cut.empty(), "but it isn't woken, and its cast is kept");
        now += 35000;
        castListener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
        expect(searched(), "immune and free as his cast starts: searched as well");
        expect(ai.delay == 600 && ai.interrupts == 0 && safe.cut.empty(), "with its cast kept then, too");
        safe.effects.clear();
        safe.effects[SPELL_AURA_DAMAGE_IMMUNITY] = { &shield };
        now += 35000;
        castListener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
        expect(searched() && ai.delay == 600 && safe.cut.empty(), "the same with the other kind of immunity");
    }
    {
        // Nobody else is woken, cut or held back: a root dropping changes nothing for a bot that isn't both free and in
        // his blast while it comes.
        struct Case
        {
            char const* what;
            std::function<void(Player&, PlayerbotAI&)> set;
        };
        Spell cast{ { 2061, false } };
        for (Case const& one : std::vector<Case>{
                 { "with no Skullcracker coming", [&](Player&, PlayerbotAI&)
                   { romogg.current[CURRENT_GENERIC_SPELL] = nullptr; } },
                 { "with another spell of his coming", [&](Player&, PlayerbotAI&)
                   { romogg.current[CURRENT_GENERIC_SPELL] = &other; } },
                 { "with Rom'ogg not fighting", [&](Player&, PlayerbotAI&) { romogg.inCombat = false; } },
                 { "outside the blast", [](Player& bot, PlayerbotAI&) { bot.x = 118.0f; } },
                 { "as near as a close spot puts it", [](Player& bot, PlayerbotAI&) { bot.x = 113.0f; } },
                 { "still rooted by something else", [](Player& bot, PlayerbotAI&) { bot.rooted = true; } },
                 { "in another dungeon", [](Player& bot, PlayerbotAI&) { bot.mapId = 0; } },
                 { "in another instance", [&](Player& bot, PlayerbotAI&) { bot.map = &elsewhere; } },
                 { "dead", [](Player& bot, PlayerbotAI&) { bot.alive = false; } },
                 { "without the dungeon's strategy", [](Player&, PlayerbotAI& ai) { ai.strategies.clear(); } },
                 { "leaving the world", [](Player& bot, PlayerbotAI&) { bot.removing = true; } },
                 { "out of the world", [](Player& bot, PlayerbotAI&) { bot.inWorld = false; } },
                 { "in a teleport", [](Player& bot, PlayerbotAI&) { bot.teleporting = true; } },
                 { "logging out", [](Player& bot, PlayerbotAI&) { bot.session.loggingOut = true; } } })
        {
            PlayerbotAI ai;
            Player bot = Bot(instance, ai, 41, 105.0f);
            newCast({ &bot });
            bot.rooted = false;
            bot.current[CURRENT_GENERIC_SPELL] = &cast;
            ai.delay = 300;
            one.set(bot, ai);
            rootListener.OnAuraRemove(&bot, &chainsGone, AURA_REMOVE_BY_DEFAULT);
            bool const waiting = !bot.m_Events.events.empty();
            now += 50;
            bot.m_Events.Update(50);
            expect(!waiting && ai.delay == 300 && ai.interrupts == 0 && bot.cut.empty(),
                   (std::string("left alone: ") + one.what).c_str());
            romogg.inCombat = true;
        }
        PlayerbotAI ai;
        Player bot = Bot(instance, ai, 42, 105.0f);
        newCast({ &bot });
        bot.rooted = false;
        ai.delay = 300;
        rootListener.OnAuraRemove(&bot, &slowGone, AURA_REMOVE_BY_DEFAULT);
        expect(ai.delay == 300 && bot.m_Events.events.empty(), "left alone: an aura that roots nobody drops");
        Player person = Bot(instance, ai, 43, 105.0f);
        person.ai = nullptr;
        rootListener.OnAuraRemove(&person, &chainsGone, AURA_REMOVE_BY_DEFAULT);
        expect(person.m_Events.events.empty(), "left alone: a real player");
        // The blow lands, or he dies, before the bot's next update: its cast goes on.
        bot.current[CURRENT_GENERIC_SPELL] = &cast;
        drop(bot);
        romogg.current[CURRENT_GENERIC_SPELL] = nullptr;
        now += 50;
        bot.m_Events.Update(50);
        expect(bot.cut.empty() && ai.delay > 0 && !ai.requested, "the blow has landed by then: nothing is cut");
        // Switched off: its AI is asked to cut the cast, in its own time, as before.
        newCast({ &bot });
        sPlayerbotAIConfig.BrcSkullcrackerKeepRunning = false;
        ai.delay = 300;
        ai.interrupts = 0;
        drop(bot);
        expect(ai.interrupts == 1 && ai.delay == 300 && bot.cut.empty() && bot.m_Events.events.empty(),
               "switched off: its AI is asked to cut the cast, and nothing is woken");
        sPlayerbotAIConfig.BrcSkullcrackerKeepRunning = true;
    }
    check(failed == 0, "patch 0108's cases above");

    // Patch 0109: the way with the least time in the blast. A healer 9.61 yd from him, as in seed 5: every spot on its
    // side at 17 yd and more is refused, and the valid ones lead back past him.
    PlayerbotAI healerAI;
    Player healer = Bot(instance, healerAI, 31, 109.61f);
    Seat(instance, { &healer });
    navmesh = [&](Player const*, G3D::Vector3 spot) -> std::optional<Way>
    {
        if (std::hypot(spot.x - romogg.x, spot.y - romogg.y) > 16.0f && spot.x > 101.0f)
            return Way{ PATHFIND_NOPATH, spot, {}, 0.0f };
        return std::nullopt;
    };
    int from = paths;
    now += 35000;
    castListener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
    quick(BrcSkullcrackerEscape(&healer, &romogg, to) == BrcRules::MovePlan::Go && same(to.x, 114.0f) &&
              same(to.y, 200.0f) && same(to.z, GROUND),
          "the close spot on its own side, on the floor there");
    quick(paths - from == 30, "after 8 valid ways that all take longer, the close ring, up to one as quick as can be");
    quick(LastLog().find(" tried=30 valid=9 ms=") != std::string::npos &&
              LastLog().find(" no_path=21 lava=0 level=0 short=0 from_yd=9.61 to=114.00,200.00 to_yd=14.00 way_yd=4.39 "
                             "blast_yd=2.39 changed=1 shortest_blast_yd=13.33") != std::string::npos,
          "logged with the reasons, the spot, and what the shortest way would have cost");
    healer.x = 113.1f;
    quick(!BrcSkullcrackerDanger(&healer), "within a yard of it, it is out of the zone, and never sent on");
    healer.x = 109.61f;
    // Every farther way first goes round something: 3.40 yd in the blast where straight out is 2.39. That is no quick
    // way, by the blow's 12 yd; by the zone's 13 it would be one.
    navmesh = [&](Player const* bot, G3D::Vector3 spot) -> std::optional<Way>
    {
        if (std::hypot(spot.x - romogg.x, spot.y - romogg.y) < 16.0f)
            return std::nullopt;
        G3D::Vector3 const round{ 112.68f, 203.95f, bot->z };
        return Way{ PATHFIND_NORMAL, spot, { { bot->x, bot->y, bot->z }, round, spot },
                    std::hypot(round.x - bot->x, round.y - bot->y) + std::hypot(spot.x - round.x, spot.y - round.y) };
    };
    now += 35000;
    castListener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
    quick(BrcSkullcrackerEscape(&healer, &romogg, to) == BrcRules::MovePlan::Go && same(to.x, 114.0f) &&
              LastLog().find(" shortest_blast_yd=3.40") != std::string::npos,
          "a yard more in the blast than straight out isn't quick: the close spot");
    navmesh = [&](Player const*, G3D::Vector3 spot) -> std::optional<Way>
    {
        if (std::hypot(spot.x - romogg.x, spot.y - romogg.y) > 16.0f && spot.x > 101.0f)
            return Way{ PATHFIND_NOPATH, spot, {}, 0.0f };
        return std::nullopt;
    };
    sPlayerbotAIConfig.BrcSkullcrackerQuickestWay = false;
    from = paths;
    now += 35000;
    castListener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
    quick(BrcSkullcrackerEscape(&healer, &romogg, to) == BrcRules::MovePlan::Go && same(to.x, 100.0f) &&
              paths - from < 48,
          "switched off: the shortest of the first 8 valid ways, as before");
    quick(LastLog().find(" way_yd=19.53 blast_yd=13.33 changed=0 ") != std::string::npos, "logged the same way");
    sPlayerbotAIConfig.BrcSkullcrackerQuickestWay = true;
    navmesh = nullptr;
    now += 35000;
    castListener.OnSpellPrepare(&skullcracker, &romogg, &skullcracker.info);
    quick(BrcSkullcrackerEscape(&healer, &romogg, to) == BrcRules::MovePlan::Go && same(to.x, 117.0f) &&
              LastLog().find(" tried=8 valid=8 ") != std::string::npos &&
              LastLog().find(" changed=0 ") != std::string::npos,
          "nothing refused: 17 yd straight out, not 14, after 8 ways");
    check(failed0109 == 0, "patch 0109's cases above");

    std::cout << "brc escape wiring: ok\n";
    return 0;
}
