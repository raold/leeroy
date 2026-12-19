// Game boundaries only. Built once upstream's step out of a cloud (mod-playerbots #3090) is in the applied module:
// AvoidAoeAction::Execute, its cloud case, the step out and the hazard filter's exit all come from it.
#define _USE_MATH_DEFINES
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <ctime>
#include <iostream>
#include <list>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

using uint32 = std::uint32_t;

void check(bool pass, char const* what)
{
    if (!pass)
        throw std::runtime_error(std::string("avoid aoe reconcile regression: ") + what);
}

uint32 clockMs = 100000;
uint32 getMSTime() { return clockMs; }

constexpr int LOCALE_enUS = 0;
constexpr uint32 LANG_UNIVERSAL = 0;
enum AuraObjectType { UNIT_AURA_TYPE, DYNOBJ_AURA_TYPE };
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
    Position GetPosition() const { return *this; }
    void Relocate(float ox, float oy, float oz)
    {
        x = ox;
        y = oy;
        z = oz;
    }
    float GetExactDist(Position const& o) const { return std::sqrt((x - o.x) * (x - o.x) + (y - o.y) * (y - o.y) + (z - o.z) * (z - o.z)); }
    float GetExactDist(Position const* o) const { return GetExactDist(*o); }
    float GetExactDist2d(float ox, float oy) const { return std::hypot(x - ox, y - oy); }
    float GetExactDist2d(Position const* o) const { return GetExactDist2d(o->x, o->y); }
    static float NormalizeOrientation(float o)
    {
        float const turn = 2 * float(M_PI);
        o = std::fmod(o, turn);
        return o < 0 ? o + turn : o;
    }
    float GetAngle(Position const* o) const { return NormalizeOrientation(std::atan2(o->y - y, o->x - x)); }
};
struct Unit : Position
{
    float size = 0.5f;
    Unit* victim = nullptr;
    bool IsInWorld() const { return true; }
    float GetObjectSize() const { return size; }
    float GetCombatReach() const { return size; }
    Unit* GetVictim() const { return victim; }
    bool isFrozen() const { return false; }
    bool HasRootAura() const { return false; }
};
struct DynamicObject : Unit
{
    float radius = 5.0f;
    uint32 spellId = 0;
    float GetRadius() const { return radius; }
    uint32 GetSpellId() const { return spellId; }
};
struct SpellInfo
{
    uint32 Id = 0;
    char const* SpellName[1] = {"cloud"};
};
struct Aura
{
    DynamicObject* owner = nullptr;
    SpellInfo const* spell = nullptr;
    bool IsRemoved() const { return false; }
    bool IsExpired() const { return false; }
    DynamicObject* GetOwner() const { return owner; }
    AuraObjectType GetType() const { return DYNOBJ_AURA_TYPE; }
    SpellInfo const* GetSpellInfo() const { return spell; }
    DynamicObject* GetDynobjOwner() const { return owner; }
};
struct Player;
struct Map
{
    // Open, flat ground: every spot is reachable as asked.
    bool CheckCollisionAndGetValidCoords(Player const*, float, float, float, float&, float&, float&) const
    {
        return true;
    }
};
// MotionMaster::GetDestination: the final point of the spline the bot walks, while it walks one.
struct MotionMaster
{
    bool walking = false;
    float x = 0, y = 0;
    bool GetDestination(float& ox, float& oy, float& oz)
    {
        ox = x;
        oy = y;
        oz = 0;
        return walking;
    }
};
struct Player : Unit
{
    Map map;
    MotionMaster motion;
    uint32 GetMapId() const { return 533; }
    Map* GetMap() { return &map; }
    float GetDistance(Unit const* o) const { return GetExactDist(o) - size - o->size; }
    float GetMeleeRange(Unit const* o) const { return size + o->size + 4.0f / 3.0f; }
    bool isMoving() const { return motion.walking; }
    MotionMaster* GetMotionMaster() { return &motion; }
    bool IsMovementPreventedByCasting() const { return false; }
    void Say(std::string const&, uint32) {}
};
struct PlayerbotAI
{
    static bool IsMelee(Player*) { return false; }
    static bool IsTank(Player*) { return false; }
};
struct PlayerbotAIConfig
{
    std::set<uint32> AoeAvoidSpellWhitelist;
    float MaxAoeAvoidRadius = 15.0f;
    bool TellWhenAvoidAoe = false;
    float SpellDistance = 28.5f;
    float TooCloseDistance = 5.0f;
};
PlayerbotAIConfig sPlayerbotAIConfig;
// Other clouds of the same spell around the bot: none unless a scene places one.
std::vector<Position> sameSpellClouds;
namespace EncounterHelpers
{
std::vector<Position> GetDynamicObjectPositions(Player*, float, uint32) { return sameSpellClouds; }
}
struct FleeInfo
{
    Position fleePos;
    float radius;
    float angle;
    uint32 timestamp;
};
struct WorldPosition
{
    uint32 map = 0;
    float x = 0, y = 0;
    uint32 GetMapId() const { return map; }
    float GetExactDist2d(float ox, float oy) const { return std::hypot(x - ox, y - oy); }
};
struct LastMovement
{
    WorldPosition lastMoveShort;
    float lastdelayTime = 0; // above nought: the last MoveTo's own wait still runs
    void setShort(WorldPosition point) { lastMoveShort = point; }
};
class PlayerbotHazardFilter
{
public:
    bool exit = false;
    float x = 0.0f, y = 9.0f, z = 0.0f;
    bool HazardExit(Player*, float& ox, float& oy, float& oz)
    {
        ox = x;
        oy = y;
        oz = z;
        return exit;
    }
    static PlayerbotHazardFilter*& Slot() { static PlayerbotHazardFilter* slot = nullptr; return slot; }
    static PlayerbotHazardFilter* Get() { return Slot(); }
};
namespace
{
#include "AreaExitConstants.inc"
}

#define AI_VALUE(type, name) AiValue<type>()
class MovementAction
{
public:
    template <class T>
    T AiValue();
    bool IsMovingAllowed() { return true; }
    bool IsWaitingForLastMove(MovementPriority) { return lastMovement.lastdelayTime > 0; }
    // MovementAction::MoveTo as these moves meet it: refused while the last move's own wait runs (combat priority)
    // and for the same spot as the last move.
    bool MoveTo(uint32 mapId, float x, float y, float, bool, bool, bool, bool, MovementPriority priority)
    {
        check(priority == MovementPriority::MOVEMENT_COMBAT && mapId == bot->GetMapId(), "combat moves on the map");
        bool const duplicate = lastMovement.lastMoveShort.GetExactDist2d(x, y) < 0.01f;
        if (lastMovement.lastdelayTime > 0 || duplicate)
            return false;
        ++moves;
        lastMovement.lastMoveShort = {bot->GetMapId(), x, y};
        lastMovement.lastdelayTime = 1000;
        bot->motion = {true, x, y};
        return true;
    }
    bool FleePosition(Position, float) { return false; } // the old short step: not wanted where the step out works
    bool StepOutOfArea(Position const& centre, float radius, std::vector<Position> const& otherAreas = {},
                       uint32 minInterval = 1000);
    void RecordFlee(Position const& pos, float radius, float angle);
    bool CheckLastFlee(float curAngle, std::list<FleeInfo>& infoList);

    Player* bot = nullptr;
    Aura* areaDebuff = nullptr;
    Unit* currentTarget = nullptr;
    std::list<FleeInfo> fleeInfo;
    LastMovement lastMovement;
    int moves = 0;
};
template <>
Aura* MovementAction::AiValue<Aura*>() { return areaDebuff; }
template <>
Unit* MovementAction::AiValue<Unit*>() { return currentTarget; }
template <>
std::list<FleeInfo>& MovementAction::AiValue<std::list<FleeInfo>&>() { return fleeInfo; }
template <>
LastMovement& MovementAction::AiValue<LastMovement&>() { return lastMovement; }

class AvoidAoeAction : public MovementAction
{
public:
    bool Execute(Event event);
    bool AvoidAuraWithDynamicObj();
    bool AvoidGameObjectWithDamage() { return false; }
    bool AvoidUnitWithDamageAura() { return false; }
    bool AvoidFilteredHazard();
    bool exitSet = false;
    float exitX = 0.0f;
    float exitY = 0.0f;
    time_t lastTellTimer = 0;
    int lastMoveTimer = 0;
};
#include "AvoidAoeExecute.inc"
#include "AvoidAuraWithDynamicObj.inc"
#include "AvoidFilteredHazard.inc"
#include "StepOutOfArea.inc"
#include "RecordFlee.inc"
#include "CheckLastFlee.inc"

int main()
{
    Player bot;
    DynamicObject cloud; // a 5 yd ground cloud at the origin
    SpellInfo spell;
    spell.Id = 1000;
    cloud.spellId = spell.Id;
    Aura debuff{&cloud, &spell};
    PlayerbotHazardFilter filter;
    PlayerbotHazardFilter::Slot() = &filter;
    float const edge = cloud.radius + bot.size + cloud.size;

    // #3090 holds with our patches: in a cloud the stock filter does not answer for, the bot steps onto a spot
    // just outside the cloud, never the old short step that often stayed inside.
    {
        AvoidAoeAction action;
        action.bot = &bot;
        bot.Relocate(1.0f, 0.0f, 0.0f);
        bot.motion = {};
        action.areaDebuff = &debuff;
        check(action.Execute({}) && action.moves == 1, "cloud: steps out");
        check(std::hypot(bot.motion.x, bot.motion.y) >= edge, "cloud: the spot is outside the cloud");
        check(action.fleeInfo.size() == 1, "cloud: the step is recorded for the next ones");
    }
    // Our exit holds with #3090 in place: the hazard filter's exit sets out (the bot stands in a hazard only the
    // filter knows), then a stock cloud appears under the bot during the walk. While the exit's own wait runs the
    // cloud case yields (#3090's early return), and the exit's walk keeps the tick (0069): no other move.
    {
        AvoidAoeAction action;
        action.bot = &bot;
        bot.Relocate(1.0f, 0.0f, 0.0f);
        bot.motion = {};
        filter.exit = true;
        check(action.Execute({}) && action.moves == 1 && bot.motion.x == filter.x && bot.motion.y == filter.y,
              "filtered hazard: the exit sets out");
        action.areaDebuff = &debuff;
        for (int tick = 0; tick < 5; ++tick)
            check(action.Execute({}) && action.moves == 1 && bot.motion.y == filter.y,
                  "cloud under the exit's walk: the exit keeps the tick and its walk");
        // Once the exit's own wait is over and the bot is still in the stock cloud, the cloud case steps it out
        // of that cloud (the exit's spot answers the filter's hazards, the step those of the cloud's spell).
        action.lastMovement.lastdelayTime = 0;
        check(action.Execute({}) && action.moves == 2 && std::hypot(bot.motion.x, bot.motion.y) >= edge,
              "cloud after the exit's wait: the step out moves the bot out of the cloud");
        // The step's own walk is not the exit's: the exit leaves it alone while its wait runs.
        action.areaDebuff = nullptr;
        check(!action.Execute({}) && action.moves == 2, "the step out's walk: the exit does not replace it");
        filter.exit = false;
    }
    std::cout << "avoid aoe reconcile (#3090 + hazard exit) production-method regressions passed\n";
}
