// Patch 0101: The Vortex Pinnacle's encounter wiring comes from the applied module: the five hazard scans (Ertan's
// keep-in, vortices and knockback; Safe Area and Chilling Breath; Asaad's triangle; the dragons' blast; the gales), the
// boss and tank lookups, the per-tick cache, the stop for a keep-out that just came up, the follow end, the Skyfall
// Star, the drag out of a Healing Well, the gale's shooter, the target exclusions, the spell listener and the actions.
// The creatures, their splines, the instance, the clock, the walls, the group and the spell tables are game
// boundaries. Every failing check prints; the run fails if any did.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <functional>
#include <iostream>
#include <list>
#include <map>
#include <mutex>
#include <set>
#include <string>
#include <string_view>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>

#include "VORTEXPINNACLERules.h"

using uint8 = std::uint8_t;
using uint16 = std::uint16_t;
using int16 = std::int16_t;
using int32 = std::int32_t;
using uint32 = std::uint32_t;
using uint64 = std::uint64_t;

namespace
{
int failures = 0;

void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "vortex pinnacle world regression: " << what << "\n";
    ++failures;
}

bool same(float a, float b) { return std::fabs(a - b) < 0.01f; }
}  // namespace

// The clock, in ms.
uint32 now = 1000;
uint32 getMSTime() { return now; }
uint32 getMSTimeDiff(uint32 oldMs, uint32 newMs) { return newMs - oldMs; }

// The spell tables: radii, values, triggers, cones, and a shot's range.
constexpr uint8 MAX_SPELL_EFFECTS = 3;
struct SpellEffectInfo
{
    float radius = 0.0f;
    int32 value = 0;
    uint32 TriggerSpell = 0;
    float CalcRadius() const { return radius; }
    int32 CalcValue() const { return value; }
};
struct SpellInfo
{
    uint32 Id = 0;
    SpellEffectInfo Effects[MAX_SPELL_EFFECTS];
    float range = 0.0f;
};
struct SpellCone
{
    int16 cone_degrees = 0;
};
std::map<uint32, SpellInfo> spellBook;
std::map<uint32, SpellCone> coneBook;
struct SpellMgr
{
    SpellInfo const* GetSpellInfo(uint32 id) const
    {
        auto const found = spellBook.find(id);
        return found == spellBook.end() ? nullptr : &found->second;
    }
    SpellCone const* GetSpellCone(uint32 id) const
    {
        auto const found = coneBook.find(id);
        return found == coneBook.end() ? nullptr : &found->second;
    }
};
SpellMgr spellMgr;
#define sSpellMgr (&spellMgr)

struct Position
{
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;
    float o = 0.0f;
    float GetPositionX() const { return x; }
    float GetPositionY() const { return y; }
    float GetPositionZ() const { return z; }
    float GetOrientation() const { return o; }
};

float Between(Position const& a, Position const& b)
{
    return std::sqrt((a.x - b.x) * (a.x - b.x) + (a.y - b.y) * (a.y - b.y) + (a.z - b.z) * (a.z - b.z));
}

struct ObjectGuid
{
    uint64 raw = 0;
    uint64 GetRawValue() const { return raw; }
    uint32 GetCounter() const { return uint32(raw); }
    bool IsEmpty() const { return raw == 0; }
    bool operator==(ObjectGuid const& other) const { return raw == other.raw; }
    bool operator<(ObjectGuid const& other) const { return raw < other.raw; }
};

enum CurrentSpellTypes : uint8
{
    CURRENT_MELEE_SPELL = 0,
    CURRENT_GENERIC_SPELL = 1,
    CURRENT_CHANNELED_SPELL = 2,
    CURRENT_AUTOREPEAT_SPELL = 3
};
enum SpellState
{
    SPELL_STATE_NULL = 0,
    SPELL_STATE_PREPARING = 1,
    SPELL_STATE_CASTING = 2,
    SPELL_STATE_FINISHED = 3
};
struct Unit;
struct SpellCastTargets
{
    Unit* unit = nullptr;
    Unit* GetUnitTarget() const { return unit; }
};
struct Spell
{
    SpellState state = SPELL_STATE_PREPARING;
    SpellCastTargets m_targets;
    int32 castTime = 0;
    SpellState getState() const { return state; }
    int32 GetCastTime() const { return castTime; }
};

// A unit's spline (MoveSpline.h): finalized when it stands, else its end and how far through it is.
namespace Movement
{
struct Vector3
{
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;
};
struct MoveSpline
{
    bool done = true;
    Vector3 end;
    int32 length = 0;
    int32 passed = 0;
    bool Finalized() const { return done; }
    Vector3 FinalDestination() const { return end; }
    int32 Duration() const { return length; }
    int32 timePassed() const { return passed; }
};
}  // namespace Movement

struct WorldObject;
struct Creature;
struct Player;

// The walls: a straight walk past x = wallX ends half a yard short of it.
float wallX = 1.0e9f;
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
    bool CheckCollisionAndGetValidCoords(WorldObject const* source, float sx, float sy, float sz, float& x, float& y,
                                         float& z) const;
};
Map theMap;

std::vector<Creature*> world;  // the creatures on the map

struct WorldObject : Position
{
    uint32 entry = 0;
    uint64 guid = 0;
    uint32 map = VP_MAP_ID;
    uint32 instanceId = 1;
    virtual ~WorldObject() = default;
    uint32 GetEntry() const { return entry; }
    ObjectGuid GetGUID() const { return {guid}; }
    uint32 GetMapId() const { return map; }
    uint32 GetInstanceId() const { return instanceId; }
    Map* GetMap() const { return &theMap; }
    bool IsInMap(WorldObject const* /*other*/) const { return true; }
    float GetExactDist(WorldObject const* other) const { return Between(*this, *other); }
    void GetCreatureListWithEntryInGrid(std::list<Creature*>& found, uint32 wanted, float range) const;
    Creature* FindNearestCreature(uint32 wanted, float range, bool alive = true) const;
};

bool Map::CheckCollisionAndGetValidCoords(WorldObject const* /*source*/, float sx, float sy, float sz, float& x,
                                          float& y, float& z) const
{
    if (x > wallX && sx < wallX)
    {
        float const part = (wallX - 0.5f - sx) / (x - sx);
        x = sx + (x - sx) * part;
        y = sy + (y - sy) * part;
        z = sz + (z - sz) * part;
    }
    return true;
}

struct Aura
{
};
Aura ownedAura;

struct Unit : WorldObject
{
    bool alive = true;
    float size = 0.4f;
    float reach = 1.5f;
    std::set<uint32> auras;  // applied to it
    std::set<uint32> owned;  // its own area auras
    uint32 casting = 0;      // the spell it casts, 0 for none
    Spell cast;
    Unit* victim = nullptr;
    Movement::MoveSpline spline;
    Movement::MoveSpline* movespline = &spline;
    Unit() = default;
    Unit(Unit const&) = delete;
    Unit& operator=(Unit const&) = delete;
    bool IsAlive() const { return alive; }
    float GetObjectSize() const { return size; }
    float GetCombatReach() const { return reach; }
    bool HasAura(uint32 spell) const { return auras.count(spell) != 0; }
    Aura* GetOwnedAura(uint32 spell) const { return owned.count(spell) ? &ownedAura : nullptr; }
    Spell* FindCurrentSpellBySpellId(uint32 spell) { return casting && casting == spell ? &cast : nullptr; }
    Unit* GetVictim() const { return victim; }
    // Unit::GetMeleeRange: both combat reaches and 4/3 yd, at least 5 yd.
    float GetMeleeRange(Unit const* target) const { return std::max(reach + target->reach + 4.0f / 3.0f, 5.0f); }
};

struct CreatureAI
{
    std::map<int32, ObjectGuid> guids;
    ObjectGuid GetGUID(int32 type) const
    {
        auto const found = guids.find(type);
        return found == guids.end() ? ObjectGuid() : found->second;
    }
};

struct Creature : Unit
{
    uint32 spawnId = 0;
    bool IsAIEnabled = true;
    CreatureAI ai;
    uint32 GetSpawnId() const { return spawnId; }
    CreatureAI* AI() { return &ai; }
};

void WorldObject::GetCreatureListWithEntryInGrid(std::list<Creature*>& found, uint32 wanted, float range) const
{
    for (Creature* creature : world)
        if (creature->entry == wanted && Between(*this, *creature) <= range)
            found.push_back(creature);
}

Creature* WorldObject::FindNearestCreature(uint32 wanted, float range, bool alive) const
{
    Creature* nearest = nullptr;
    for (Creature* creature : world)
        if (creature->entry == wanted && creature->alive == alive && Between(*this, *creature) <= range &&
            (!nearest || Between(*this, *creature) < Between(*this, *nearest)))
            nearest = creature;
    return nearest;
}

// The instance: which encounters run, the bosses' GUIDs, and each gale's phase under its spawn id.
std::set<uint32> running;
struct InstanceScript
{
    std::map<uint32, ObjectGuid> data;
    std::map<uint32, uint32> values;
    ObjectGuid GetGuidData(uint32 type) const
    {
        auto const found = data.find(type);
        return found == data.end() ? ObjectGuid() : found->second;
    }
    // mod-leeroy's instance: Strong for a gale that has published no phase yet.
    uint32 GetData(uint32 type) const
    {
        auto const found = values.find(type);
        return found == values.end() ? 2 : found->second;
    }
};
InstanceScript instance;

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
    GroupReference* GetFirstMember() { return refs.empty() ? nullptr : &refs.front(); }
    void Add(Player* member)
    {
        refs.push_back({member, nullptr});
        for (std::size_t i = 0; i + 1 < refs.size(); ++i)
            refs[i].following = &refs[i + 1];
    }
};

struct Player : Unit
{
    bool tank = false;
    bool ranged = false;
    Group* group = nullptr;
    Spell* generic = nullptr;
    std::set<uint32> ready;  // the spells it can cast now
    InstanceScript* GetInstanceScript() const { return &instance; }
    Group* GetGroup() const { return group; }
    Spell* GetCurrentSpell(CurrentSpellTypes slot) const { return slot == CURRENT_GENERIC_SPELL ? generic : nullptr; }
    bool IsWithinCombatRange(Unit const* unit, float range) const { return GetExactDist(unit) <= range; }
    float GetSpellMaxRangeForTarget(Unit const* /*unit*/, SpellInfo const* spellInfo) const { return spellInfo->range; }
};

// The dynamic objects on the map, by spell.
struct DynamicObject : Position
{
    uint32 spell = 0;
};
std::vector<DynamicObject> dynamics;

namespace EncounterHelpers
{
bool IsBossInProgress(Player* bot, uint32 mapId, uint32 boss) { return bot->GetMapId() == mapId && running.count(boss); }
std::vector<Position> GetDynamicObjectPositions(Player* bot, float range, uint32 spellId)
{
    std::vector<Position> found;
    for (DynamicObject const& dynamic : dynamics)
        if (dynamic.spell == spellId && Between(*bot, dynamic) <= range)
            found.push_back(dynamic);
    return found;
}
}  // namespace EncounterHelpers

namespace ObjectAccessor
{
Creature* GetCreature(WorldObject const& /*from*/, ObjectGuid guid)
{
    for (Creature* creature : world)
        if (!guid.IsEmpty() && creature->GetGUID() == guid)
            return creature;
    return nullptr;
}
}  // namespace ObjectAccessor

// The bot's formation (Formations.h): the unit it follows by name, else the spot it keeps.
struct WorldLocation : Position
{
    uint32 mapId = 0xFFFFFFFF;
    uint32 GetMapId() const { return mapId; }
};
struct Formation
{
    std::string target;
    WorldLocation location;
    std::string const GetTargetName() { return target; }
    WorldLocation GetLocation() { return location; }
    static bool IsNullLocation(WorldLocation const& location) { return location.mapId == 0xFFFFFFFF; }
};
Formation formation;
std::map<std::string, Unit*> named;  // the units the bot's values name

// A bot's AI: its spells' ids by name, the roles, its group's leader, and what it casts.
std::map<std::string, uint32> const spellIds = {{"arcane shot", 3044}, {"frostbolt", 116}, {"shoot", 5019}};
Player* groupLeader = nullptr;
int interrupts = 0;
std::string castName;
Unit* castAt = nullptr;
Spell barred;          // the cast a shot with a cast time fills a bar with
int32 shotCastMs = 0;  // that cast time, 0 for an instant
struct UintValue
{
    uint32 value = 0;
    uint32 Get() const { return value; }
};
template <class T>
struct Value
{
    T value{};
    T Get() const { return value; }
};
struct AiObjectContext
{
    UintValue answer;
    template <class T>
    UintValue* GetValue(std::string const& /*name*/, std::string const& param)
    {
        auto const found = spellIds.find(param);
        answer.value = found == spellIds.end() ? 0 : found->second;
        return &answer;
    }
    template <class T>
    Value<T>* GetValue(std::string const& name);
};
template <>
Value<Formation*>* AiObjectContext::GetValue<Formation*>(std::string const& /*name*/)
{
    static Value<Formation*> held;
    held.value = &formation;
    return &held;
}
template <>
Value<Unit*>* AiObjectContext::GetValue<Unit*>(std::string const& name)
{
    static Value<Unit*> held;
    auto const found = named.find(name);
    held.value = found == named.end() ? nullptr : found->second;
    return &held;
}
struct PlayerbotAI
{
    Player* bot = nullptr;
    AiObjectContext context;
    Player* GetBot() { return bot; }
    AiObjectContext* GetAiObjectContext() { return &context; }
    bool CanCastSpell(uint32 spellId, Unit* /*target*/) { return bot->ready.count(spellId) != 0; }
    Player* GetGroupLeader() { return groupLeader; }
    bool CastSpell(std::string const& name, Unit* target)
    {
        castName = name;
        castAt = target;
        barred.castTime = shotCastMs;
        bot->generic = shotCastMs ? &barred : nullptr;
        return true;
    }
    void RequestSpellInterrupt() { ++interrupts; }
    static bool IsMainTank(Player* player) { return player->tank; }
    static bool IsRanged(Player* player) { return player->ranged; }
};
std::map<Player const*, PlayerbotAI*> ais;
PlayerbotAI* AiOf(Player const* player)
{
    auto const found = ais.find(player);
    return found == ais.end() ? nullptr : found->second;
}
#define GET_PLAYERBOT_AI(player) AiOf(player)

Unit* currentTarget = nullptr;
#define AI_VALUE(type, name) currentTarget

int logged = 0;
#define LOG_INFO(...) ++logged
int warned = 0;
#define LOG_WARN(...) ++warned

using GuidSet = std::set<ObjectGuid>;
enum class TargetValueExclusionType : uint8
{
    ANY = 0
};

// The engine's moves and attacks: the last MoveTo's spot, the last attack's target.
enum class MovementPriority
{
    MOVEMENT_IDLE,
    MOVEMENT_NORMAL,
    MOVEMENT_COMBAT,
    MOVEMENT_FORCED
};
struct Event
{
};
int moves = 0;
VortexPinnacleRules::Point movedTo{};
Unit* attacked = nullptr;
class Action
{
public:
    explicit Action(PlayerbotAI* ai) : botAI(ai), bot(ai->GetBot()) {}
    virtual ~Action() = default;

protected:
    PlayerbotAI* botAI;
    Player* bot;
};
// Patch 0123: whether a step ends on a floor below the bot's, how often that was asked, and the tries that ended with a
// refused spot and no step at all.
struct StepAway
{
    bool refused = false;
};
std::function<bool(float, float)> lowerFloor = [](float, float) { return false; };
int floorsAsked = 0;
int stays = 0;
class MovementAction : public Action
{
public:
    using Action::Action;

protected:
    bool KeepsTheFloor(float x, float y, float /*z*/, StepAway& step)
    {
        ++floorsAsked;
        if (!lowerFloor(x, y))
            return true;
        step.refused = true;
        return false;
    }
    bool NoStepLeft(StepAway const& step)
    {
        stays += step.refused ? 1 : 0;
        return false;
    }
    bool MoveTo(uint32 /*mapId*/, float x, float y, float z, bool /*idle*/ = false, bool /*react*/ = false,
                bool /*normalOnly*/ = false, bool /*exactWaypoint*/ = false,
                MovementPriority /*priority*/ = MovementPriority::MOVEMENT_NORMAL)
    {
        ++moves;
        movedTo = {x, y, z};
        return true;
    }
};
class AttackAction : public MovementAction
{
public:
    using MovementAction::MovementAction;

protected:
    bool Attack(Unit* target, bool /*withPet*/ = true)
    {
        attacked = target;
        return true;
    }
};
class VpMovementAction : public MovementAction
{
public:
    using MovementAction::MovementAction;

protected:
    bool WalkEnd(VortexPinnacleRules::Point const& to, VortexPinnacleRules::Point& end);
    bool MovePathed(VortexPinnacleRules::Point const& to);
};
class VpLeaveHazardAction : public VpMovementAction
{
public:
    using VpMovementAction::VpMovementAction;
    bool Execute(Event event);

private:
    bool StepLeastBad(VortexPinnacleRules::Hazards const& hazards, std::vector<VortexPinnacleRules::Point> spots,
                      StepAway& step);
    std::unordered_set<uint64> _loggedHazards;
};
class VpDragDragonAction : public VpMovementAction
{
public:
    using VpMovementAction::VpMovementAction;
    bool Execute(Event event);
};
class VpAttackSkyfallStarAction : public AttackAction
{
public:
    using AttackAction::AttackAction;
    bool Execute(Event event);
};
class VpShootGaleAction : public Action
{
public:
    using Action::Action;
    bool Execute(Event event);
};
class CataDungeonVortexPinnacleStrategy
{
public:
    explicit CataDungeonVortexPinnacleStrategy(PlayerbotAI* ai) : botAI(ai) {}
    void AppendTargetExclusions(GuidSet& exclusions, TargetValueExclusionType type);

private:
    PlayerbotAI* botAI;
};

enum AllSpellHook
{
    ALLSPELLHOOK_ON_CAST = 3,
    ALLSPELLHOOK_ON_PREPARE = 4
};
class AllSpellScript
{
public:
    explicit AllSpellScript(char const* /*name*/, std::vector<AllSpellHook> /*hooks*/ = {}) {}
    virtual ~AllSpellScript() = default;
    virtual void OnSpellPrepare(Spell* /*spell*/, Unit* /*caster*/, SpellInfo const* /*spellInfo*/) {}
};

Creature* VpBoss(Player* bot, uint32 boss);
bool VpTank(Player* bot);
VortexPinnacleRules::Hazards VpLiveHazards(Player* bot);
VortexPinnacleRules::Hazards VpHazardsNow(Player* bot);
bool VpInHazard(Player* bot);
bool VpStopsForHazard(Player* bot);
uint64 VpHazardKey(VortexPinnacleRules::Hazards const& hazards, int hazard);
bool VpFollowEnd(Player* bot, VortexPinnacleRules::Point& end);
Creature* VpStarToAttack(Player* bot, Unit* target);
bool VpDragSpot(Player* bot, VortexPinnacleRules::Point& to);
Creature* VpGaleToShoot(Player* bot, std::string& shot);
void VpNoteGaleShot(Player* shooter, Creature* gale);

#include "VpwPointOfObject.inc"
#include "VpwPointOfPosition.inc"
#include "VpwFirstReport.inc"
#include "VpwEffectRadius.inc"
#include "VpwSpellRadius.inc"
#include "VpwEffectValue.inc"
#include "VpwTriggeredRadius.inc"
#include "VpwConeArc.inc"
#include "VpwCasting.inc"
#include "VpwMidCast.inc"
#include "VpwSharedKey.inc"
#include "VpwAimOf.inc"
#include "VpwVortexZone.inc"
#include "VpwStormsEdgeNow.inc"
#include "VpwErtanHazards.inc"
#include "VpwAltairusHazards.inc"
#include "VpwAsaadHazards.inc"
#include "VpwDragonHazards.inc"
#include "VpwGaleHazards.inc"
#include "VpwGaleShots.inc"
#include "VpwReadyShot.inc"
#include "VpwBoss.inc"
#include "VpwTank.inc"
#include "VpwLiveHazards.inc"
#include "VpwHazardsNow.inc"
#include "VpwInHazard.inc"
#include "VpwStopsForHazard.inc"
#include "VpwHazardKey.inc"
#include "VpwFollowEnd.inc"
#include "VpwStarToAttack.inc"
#include "VpwDragSpot.inc"
#include "VpwGaleToShoot.inc"
#include "VpwNoteGaleShot.inc"
#include "VpwWalkEnd.inc"
#include "VpwMovePathed.inc"
#include "VpwLeaveHazard.inc"
#include "VpwStepLeastBad.inc"
#include "VpwDragDragon.inc"
#include "VpwAttackStar.inc"
#include "VpwShootGale.inc"
#include "VpwTargetExclusions.inc"
#include "VpwListener.inc"
;

namespace
{
uint64 nextGuid = 100;

Creature* Spawn(uint32 entry, float x, float y, float z, float facing = 0.0f)
{
    Creature* creature = new Creature();
    creature->entry = entry;
    creature->guid = ++nextGuid;
    creature->x = x;
    creature->y = y;
    creature->z = z;
    creature->o = facing;
    world.push_back(creature);
    return creature;
}

void Clear()
{
    for (Creature* creature : world)
        delete creature;
    world.clear();
    dynamics.clear();
    running.clear();
    instance.data.clear();
    instance.values.clear();
    wallX = 1.0e9f;
    groupLeader = nullptr;
    named.clear();
    formation = {};
    currentTarget = nullptr;
    attacked = nullptr;
    castAt = nullptr;
    castName.clear();
    moves = 0;
    now += 1000;  // a fresh tick: nothing cached
}

void Place(Player& player, float x, float y, float z)
{
    player.x = x;
    player.y = y;
    player.z = z;
}

VortexPinnacleRules::Hazards Fresh(Player* bot)
{
    now += 1000;
    return VpLiveHazards(bot);
}

bool HasZone(VortexPinnacleRules::Hazards const& hazards, uint32 source)
{
    for (VortexPinnacleRules::Zone const& zone : hazards.zones)
        if (zone.source == source)
            return true;
    return false;
}

VortexPinnacleRules::Zone ZoneOf(VortexPinnacleRules::Hazards const& hazards, uint32 source)
{
    for (VortexPinnacleRules::Zone const& zone : hazards.zones)
        if (zone.source == source)
            return zone;
    return {};
}

bool SamePoint(VortexPinnacleRules::Point a, VortexPinnacleRules::Point b)
{
    return same(a.x, b.x) && same(a.y, b.y) && same(a.z, b.z);
}

// Whether the strategy leaves the creature out of the target list.
bool LeftOut(PlayerbotAI& ai, Creature* creature)
{
    GuidSet exclusions;
    CataDungeonVortexPinnacleStrategy(&ai).AppendTargetExclusions(exclusions, TargetValueExclusionType::ANY);
    return exclusions.count(creature->GetGUID()) != 0;
}
}  // namespace

int main()
{
    spellBook[SPELL_VP_CYCLONE_SHIELD].Effects[0].TriggerSpell = SPELL_VP_CYCLONE_SHIELD_DAMAGE;
    spellBook[SPELL_VP_CYCLONE_SHIELD_DAMAGE].Effects[0].radius = 3.0f;
    spellBook[SPELL_VP_STORMS_EDGE_RANGE].Effects[0].value = 25;
    spellBook[SPELL_VP_STORMS_EDGE_KNOCKBACK].Effects[0].radius = 50000.0f;
    spellBook[SPELL_VP_STORMS_EDGE_KNOCKBACK].Effects[1].radius = 5.0f;
    spellBook[SPELL_VP_SAFE_AREA].Effects[0].radius = 50.0f;
    spellBook[SPELL_VP_CHILLING_BREATH].Effects[1].radius = 80.0f;
    spellBook[SPELL_VP_CHILLING_BLAST].Effects[0].radius = 50.0f;
    spellBook[SPELL_VP_HEALING_WELL].Effects[0].radius = 8.0f;
    spellBook[SPELL_VP_GALE_STRONG].Effects[0].radius = 17.0f;
    spellBook[SPELL_VP_GALE_WEAK].Effects[0].radius = 5.0f;
    spellBook[3044].range = 35.0f;
    spellBook[116].range = 30.0f;
    spellBook[5019].range = 30.0f;
    for (auto& [id, info] : spellBook)
        info.Id = id;

    Player bot;
    bot.guid = 1;
    PlayerbotAI botAI;
    botAI.bot = &bot;
    ais[&bot] = &botAI;

    // R1: nothing before Ertan's encounter runs.
    Clear();
    Creature* ertan = Spawn(NPC_VP_ERTAN, 0.0f, 0.0f, 0.0f);
    instance.data[DATA_VP_ERTAN] = ertan->GetGUID();
    Place(bot, 10.0f, 0.0f, 0.0f);
    VortexPinnacleRules::Hazards hazards = Fresh(&bot);
    check(hazards.zones.empty() && hazards.rings.empty(), "R1: nothing before his encounter runs");
    running.insert(DATA_VP_ERTAN);
    hazards = Fresh(&bot);
    check(hazards.rings.size() == 1 && same(hazards.rings.empty() ? 0.0f : hazards.rings[0].keepIn, 24.0f) &&
              !hazards.rings.empty() && hazards.rings[0].ground,
          "R1: the keep-in, 86284's value of 25 yd less a yard, flat, round him");
    spellBook.erase(SPELL_VP_STORMS_EDGE_RANGE);
    hazards = Fresh(&bot);
    check(!hazards.rings.empty() && same(hazards.rings[0].keepIn, 24.0f), "R1: without 86284, the 25 yd fallback");
    spellBook[SPELL_VP_STORMS_EDGE_RANGE].Effects[0].value = 25;

    // R1 (entry 1): a standing vortex keeps out 86292's 3 yd, read from 86267's trigger, and a yard.
    Creature* vortex = Spawn(NPC_VP_ERTANS_VORTEX, 20.0f, 0.0f, 0.0f);
    hazards = Fresh(&bot);
    VortexPinnacleRules::Zone zone = ZoneOf(hazards, NPC_VP_ERTANS_VORTEX);
    check(HasZone(hazards, NPC_VP_ERTANS_VORTEX) && same(zone.keepOut, 4.0f) && SamePoint(zone.at, zone.to),
          "R1: a standing vortex, 4 yd round it");
    spellBook.erase(SPELL_VP_CYCLONE_SHIELD_DAMAGE);
    hazards = Fresh(&bot);
    check(same(ZoneOf(hazards, NPC_VP_ERTANS_VORTEX).keepOut, 4.0f), "R1: without 86292, the 3 yd fallback");
    spellBook[SPELL_VP_CYCLONE_SHIELD_DAMAGE].Effects[0].radius = 3.0f;
    spellBook[SPELL_VP_CYCLONE_SHIELD_DAMAGE].Id = SPELL_VP_CYCLONE_SHIELD_DAMAGE;

    // Entry 6: a moving vortex also keeps out where its spline puts it a second ahead.
    vortex->spline.done = false;
    vortex->spline.end = {20.0f, 20.0f, 0.0f};
    vortex->spline.length = 6667;
    vortex->spline.passed = 0;
    hazards = Fresh(&bot);
    zone = ZoneOf(hazards, NPC_VP_ERTANS_VORTEX);
    check(SamePoint(zone.to, {20.0f, 3.0f, 0.0f}), "entry 6: 20 yd in 6.667 s: the sweep reaches 3 yd on");
    vortex->spline.passed = 6000;
    hazards = Fresh(&bot);
    check(SamePoint(ZoneOf(hazards, NPC_VP_ERTANS_VORTEX).to, {20.0f, 20.0f, 0.0f}),
          "entry 6: less than a second left: to the spline's end");
    vortex->spline.passed = 0;
    // A bot standing 6.5 yd ahead of it on its way: not yet within 4 yd, but in the sweep, so it steps aside now.
    Place(bot, 20.0f, 6.5f, 0.0f);
    check(Between(bot, *vortex) > 4.0f && VpInHazard(&bot), "entry 6: a bot in its way is in a hazard before it arrives");
    VpLeaveHazardAction leave(&botAI);
    moves = 0;
    now += 1000;
    check(leave.Execute(Event()) && moves == 1, "entry 6: it steps");
    check(VortexPinnacleRules::ClearOf(Fresh(&bot), movedTo), "entry 6: to a spot clear of the sweep");
    vortex->alive = false;
    Place(bot, 20.0f, 6.5f, 0.0f);
    hazards = Fresh(&bot);
    check(!HasZone(hazards, NPC_VP_ERTANS_VORTEX), "R1: a dead vortex keeps nothing out");
    vortex->alive = true;
    vortex->spline.done = true;

    // R1 (entry 2): from 86329's cast until 86310 ends, 86311's knockback (its effect 1's 5 yd, not effect 0's).
    Place(bot, 10.0f, 0.0f, 0.0f);
    hazards = Fresh(&bot);
    check(!HasZone(hazards, SPELL_VP_STORMS_EDGE_KNOCKBACK), "R1: no knockback ring outside Storm's Edge");
    ertan->casting = SPELL_VP_STORMS_EDGE_VISUAL;
    hazards = Fresh(&bot);
    check(HasZone(hazards, SPELL_VP_STORMS_EDGE_KNOCKBACK) &&
              same(ZoneOf(hazards, SPELL_VP_STORMS_EDGE_KNOCKBACK).keepOut, 6.0f),
          "R1: from the visual's cast, 5 yd and a yard round him");
    ertan->casting = 0;
    ertan->auras.insert(SPELL_VP_STORMS_EDGE_VISUAL);
    hazards = Fresh(&bot);
    check(HasZone(hazards, SPELL_VP_STORMS_EDGE_KNOCKBACK), "R1: while the visual is on him");
    // 86310 waits for the Lightning Bolt he is casting when it falls due: neither is on him for up to 1.5 s.
    ertan->auras.clear();
    hazards = Fresh(&bot);
    check(HasZone(hazards, SPELL_VP_STORMS_EDGE_KNOCKBACK), "R1: a second after the visual, 86310 still to come");
    ertan->auras.insert(SPELL_VP_STORMS_EDGE_AURA);
    hazards = Fresh(&bot);
    check(HasZone(hazards, SPELL_VP_STORMS_EDGE_KNOCKBACK), "R1: while 86310 is on him");
    // A bot on him steps out, to a spot clear of everything and still within 25 yd.
    Place(bot, 1.0f, 0.0f, 0.0f);
    now += 1000;
    moves = 0;
    check(leave.Execute(Event()) && moves == 1, "R1: a bot on Ertan steps out of the ring");
    hazards = Fresh(&bot);
    check(VortexPinnacleRules::ClearOf(hazards, movedTo) && std::hypot(movedTo.x, movedTo.y) >= 6.0f &&
              std::hypot(movedTo.x, movedTo.y) <= 24.0f,
          "R1: outside the ring, inside 25 yd, clear of the vortex");
    ertan->auras.clear();
    hazards = Fresh(&bot);
    check(!HasZone(hazards, SPELL_VP_STORMS_EDGE_KNOCKBACK), "R1: once 86310 has come and gone, no ring");
    ertan->auras.insert(SPELL_VP_STORMS_EDGE_VISUAL);
    Fresh(&bot);
    ertan->auras.clear();
    now += 1450;
    hazards = Fresh(&bot);
    check(HasZone(hazards, SPELL_VP_STORMS_EDGE_KNOCKBACK), "R1: 2.45 s on, behind a slowed Lightning Bolt, still to come");
    hazards = Fresh(&bot);
    check(!HasZone(hazards, SPELL_VP_STORMS_EDGE_KNOCKBACK), "R1: a 86310 that never came frees the ring 3.45 s on");

    // R2 (entry 7): Safe Area round the stalker that owns the aura, 3D, the member's size counted.
    Clear();
    Creature* altairus = Spawn(NPC_VP_ALTAIRUS, 0.0f, 0.0f, 0.0f);
    instance.data[DATA_VP_ALTAIRUS] = altairus->GetGUID();
    running.insert(DATA_VP_ALTAIRUS);
    Spawn(NPC_VP_INVISIBLE_STALKER, 5.0f, 5.0f, 10.0f);  // another stalker, without the aura
    Creature* stalker = Spawn(NPC_VP_INVISIBLE_STALKER, 0.0f, 0.0f, 10.0f);
    stalker->owned.insert(SPELL_VP_SAFE_AREA);
    Place(bot, 48.0f, 0.0f, 0.0f);
    hazards = Fresh(&bot);
    check(hazards.rings.size() == 1 && !hazards.rings.empty() && same(hazards.rings[0].keepIn, 49.4f) &&
              !hazards.rings[0].ground && same(hazards.rings[0].at.z, 10.0f),
          "R2: one ring, at the stalker that owns Safe Area: 50 yd less a yard plus the bot's size, 3D");
    check(!VpInHazard(&bot), "R2: 48 yd out on the floor, under a stalker 10 yd up, is inside");
    Place(bot, 48.5f, 0.0f, 0.0f);
    now += 1000;
    check(VpInHazard(&bot), "R2: 48.5 yd is not");
    // Entry 3: everyone but the breath's target keeps out of 88308's cone from its cast start.
    Player target;
    target.guid = 2;
    Place(target, 10.0f, 0.0f, 0.0f);
    altairus->casting = SPELL_VP_CHILLING_BREATH;
    altairus->cast.state = SPELL_STATE_PREPARING;
    altairus->cast.m_targets.unit = &target;
    Place(bot, 30.0f, 5.0f, 0.0f);
    hazards = Fresh(&bot);
    check(hazards.cones.size() == 1 && !hazards.cones.empty() && same(hazards.cones[0].facing, 0.0f) &&
              same(hazards.cones[0].reach, 80.9f) && same(hazards.cones[0].arcDegrees, 120.0f),
          "R2: the breath's cone, toward its target, 80 yd and the size margin, the 120 degree fallback");
    check(VpInHazard(&bot), "R2: a bot 30 yd down its line is in it");
    spellBook[SPELL_VP_CHILLING_BREATH].Effects[1].radius = 60.0f;
    hazards = Fresh(&bot);
    check(!hazards.cones.empty() && same(hazards.cones[0].reach, 60.9f),
          "R2: the breath's reach is its effect 1's, not the fallback");
    spellBook[SPELL_VP_CHILLING_BREATH].Effects[1].radius = 80.0f;
    coneBook[SPELL_VP_CHILLING_BREATH].cone_degrees = 90;
    hazards = Fresh(&bot);
    check(!hazards.cones.empty() && same(hazards.cones[0].arcDegrees, 90.0f), "R2: a spell_cone row's arc wins");
    coneBook.erase(SPELL_VP_CHILLING_BREATH);
    altairus->cast.m_targets.unit = &bot;
    hazards = Fresh(&bot);
    check(hazards.cones.empty(), "R2: the breath's own target is not held");
    altairus->cast.m_targets.unit = &target;
    altairus->cast.state = SPELL_STATE_FINISHED;
    hazards = Fresh(&bot);
    check(hazards.cones.empty(), "R2: a finished breath holds nothing");
    altairus->casting = 0;

    // R3: from the Unstable Grounding Field until Supremacy ends, the triangle of Asaad's chosen trio.
    Clear();
    Creature* asaad = Spawn(NPC_VP_ASAAD, 10.0f, 10.0f, 15.0f);
    instance.data[DATA_VP_ASAAD] = asaad->GetGUID();
    running.insert(DATA_VP_ASAAD);
    Creature* corner1 = Spawn(NPC_VP_STORM_TARGET, 0.0f, 0.0f, 0.0f);
    Creature* corner2 = Spawn(NPC_VP_STORM_TARGET, 30.0f, 0.0f, 0.0f);
    Creature* corner3 = Spawn(NPC_VP_STORM_TARGET, 0.0f, 30.0f, 0.0f);
    Spawn(NPC_VP_STORM_TARGET, -30.0f, -30.0f, 0.0f);  // a storm target of another trio
    asaad->ai.guids[0] = corner1->GetGUID();
    asaad->ai.guids[1] = corner2->GetGUID();
    asaad->ai.guids[2] = corner3->GetGUID();
    Place(bot, 40.0f, 40.0f, 0.0f);
    hazards = Fresh(&bot);
    check(hazards.triangles.empty(), "R3: nothing before the field");
    Creature* field = Spawn(NPC_VP_UNSTABLE_GROUNDING_FIELD, 5.0f, 5.0f, 0.0f);
    hazards = Fresh(&bot);
    check(hazards.triangles.size() == 1 && !hazards.triangles.empty() &&
              SamePoint(hazards.triangles[0].a, {0.0f, 0.0f, 0.0f}) &&
              SamePoint(hazards.triangles[0].b, {30.0f, 0.0f, 0.0f}) &&
              SamePoint(hazards.triangles[0].c, {0.0f, 30.0f, 0.0f}),
          "R3: once the field is up, the triangle of the trio Asaad's AI names");
    now += 1000;
    moves = 0;
    check(leave.Execute(Event()) && moves == 1 && SamePoint(movedTo, {10.0f, 10.0f, 0.0f}),
          "R3: a bot outside it goes to its middle first");
    field->alive = false;
    Creature* grounding = Spawn(NPC_VP_GROUNDING_FIELD, 10.0f, 10.0f, 20.0f);
    hazards = Fresh(&bot);
    check(hazards.triangles.size() == 1, "R3: while the Grounding Field it becomes is up");
    grounding->alive = false;
    asaad->auras.insert(SPELL_VP_SUPREMACY);
    hazards = Fresh(&bot);
    check(hazards.triangles.size() == 1, "R3: and while Supremacy is on him, both fields gone");
    asaad->auras.clear();
    hazards = Fresh(&bot);
    check(hazards.triangles.empty(), "R3: and not after");
    field->alive = true;
    asaad->ai.guids.erase(2);
    hazards = Fresh(&bot);
    check(hazards.triangles.empty(), "R3: a corner it cannot name: no triangle");
    asaad->ai.guids[2] = corner3->GetGUID();
    asaad->IsAIEnabled = false;
    hazards = Fresh(&bot);
    check(hazards.triangles.empty(), "R3: no AI, no trio");
    asaad->IsAIEnabled = true;
    // R3: a living Skyfall Star is a ranged member's first target.
    Creature* star = Spawn(NPC_VP_SKYFALL_STAR, 20.0f, 20.0f, 5.0f);
    bot.ranged = true;
    check(VpStarToAttack(&bot, asaad) == star, "R3: a ranged bot on Asaad turns to the star");
    check(!VpStarToAttack(&bot, star), "R3: not while it already shoots a star");
    bot.ranged = false;
    check(!VpStarToAttack(&bot, asaad), "R3: melee stay on Asaad");
    bot.ranged = true;
    star->alive = false;
    check(!VpStarToAttack(&bot, asaad), "R3: a dead star is no target");
    star->alive = true;
    running.clear();
    check(!VpStarToAttack(&bot, asaad), "R3: only while his encounter runs");
    running.insert(DATA_VP_ASAAD);
    currentTarget = asaad;
    VpAttackSkyfallStarAction attackStar(&botAI);
    check(attackStar.Execute(Event()) && attacked == star, "R3: the action attacks it");
    bot.ranged = false;

    // R4: non-tanks keep out of Chilling Blast while a dragon casts it.
    Clear();
    Creature* dragon = Spawn(NPC_VP_YOUNG_STORM_DRAGON, 0.0f, 0.0f, 0.0f, 0.0f);
    dragon->size = 2.0f;
    dragon->reach = 4.0f;
    Place(bot, 20.0f, 2.0f, 0.0f);
    hazards = Fresh(&bot);
    check(hazards.cones.empty(), "R4: nothing while it casts nothing");
    dragon->casting = SPELL_VP_CHILLING_BLAST;
    hazards = Fresh(&bot);
    check(hazards.cones.size() == 1 && !hazards.cones.empty() && same(hazards.cones[0].reach, 50.9f) &&
              same(hazards.cones[0].arcDegrees, 120.0f),
          "R4: its cone, 50 yd and the size margin, the 120 degree fallback");
    bot.tank = true;
    hazards = Fresh(&bot);
    check(hazards.cones.empty(), "R4: the tank takes it");
    dragon->casting = 0;
    // R4: the tank drags the dragon out of its Healing Well: its melee range past the well's edge.
    dragon->x = 2.0f;
    dragon->victim = &bot;
    DynamicObject well;
    well.spell = SPELL_VP_HEALING_WELL;
    dynamics.push_back(well);
    Place(bot, 5.0f, 0.0f, 0.0f);
    VortexPinnacleRules::Point drag{};
    check(VpDragSpot(&bot, drag) && SamePoint(drag, {10.5f + 4.0f + 1.5f + 4.0f / 3.0f, 0.0f, 0.0f}),
          "R4: 8 yd + the dragon's 2 yd + half a yard, then its melee range, on the tank's side");
    VpDragDragonAction dragAction(&botAI);
    moves = 0;
    check(dragAction.Execute(Event()) && moves == 1 && SamePoint(movedTo, drag), "R4: the tank walks there");
    dragon->x = 12.0f;
    check(!VpDragSpot(&bot, drag), "R4: a dragon out of the well stays put");
    dragon->x = 2.0f;
    dragon->victim = &target;
    check(!VpDragSpot(&bot, drag), "R4: only the dragon on this tank");
    dragon->victim = &bot;
    bot.tank = false;
    check(!VpDragSpot(&bot, drag), "R4: only the tank drags");
    spellBook.erase(SPELL_VP_HEALING_WELL);
    bot.tank = true;
    check(VpDragSpot(&bot, drag) && same(drag.x, 10.5f + 4.0f + 1.5f + 4.0f / 3.0f), "R4: without 88201, its 8 yd");
    spellBook[SPELL_VP_HEALING_WELL].Effects[0].radius = 8.0f;
    spellBook[SPELL_VP_HEALING_WELL].Id = SPELL_VP_HEALING_WELL;
    bot.tank = false;

    // R5 (entry 4): an unquieted gale keeps out its knockback and 2 yd, its phase the instance's data.
    Clear();
    Creature* gale = Spawn(NPC_VP_HOWLING_GALE, 0.0f, 0.0f, 0.0f);
    gale->spawnId = VP_GALE_SPAWN_A;
    Place(bot, 30.0f, 0.0f, 0.0f);
    instance.values[VP_GALE_SPAWN_A] = VortexPinnacleRules::GALE_STRONG;
    hazards = Fresh(&bot);
    check(HasZone(hazards, NPC_VP_HOWLING_GALE) && same(ZoneOf(hazards, NPC_VP_HOWLING_GALE).keepOut, 19.0f) &&
              ZoneOf(hazards, NPC_VP_HOWLING_GALE).ground,
          "R5: strong, 17 yd and 2, flat");
    instance.values[VP_GALE_SPAWN_A] = VortexPinnacleRules::GALE_WEAK;
    hazards = Fresh(&bot);
    check(same(ZoneOf(hazards, NPC_VP_HOWLING_GALE).keepOut, 7.0f), "R5: weak, 5 yd and 2");
    instance.values[VP_GALE_SPAWN_A] = VortexPinnacleRules::GALE_QUIET;
    hazards = Fresh(&bot);
    check(!HasZone(hazards, NPC_VP_HOWLING_GALE), "R5: quiet, nothing");
    instance.values.erase(VP_GALE_SPAWN_A);
    hazards = Fresh(&bot);
    check(same(ZoneOf(hazards, NPC_VP_HOWLING_GALE).keepOut, 19.0f),
          "R5: a phase the instance has not published reads strong, its default");
    spellBook.erase(SPELL_VP_GALE_STRONG);
    hazards = Fresh(&bot);
    check(same(ZoneOf(hazards, NPC_VP_HOWLING_GALE).keepOut, 19.0f), "R5: without 85159, its 17 yd");
    spellBook[SPELL_VP_GALE_STRONG].Effects[0].radius = 17.0f;
    spellBook[SPELL_VP_GALE_STRONG].Id = SPELL_VP_GALE_STRONG;
    instance.values[VP_GALE_SPAWN_A] = VortexPinnacleRules::GALE_STRONG;
    warned = 0;
    spellBook[SPELL_VP_GALE_STRONG].Effects[0].radius = 12.0f;
    hazards = Fresh(&bot);
    check(same(ZoneOf(hazards, NPC_VP_HOWLING_GALE).keepOut, 14.0f), "R5: the spell's own radius, when it can be one");
    check(warned == 0, "R5: nothing to report of a radius that can be one");
    // The source's effect 0 names two radii, 50000 yd first: a conversion that keeps the first must not hold the map.
    warned = 0;
    spellBook[SPELL_VP_GALE_STRONG].Effects[0].radius = 50000.0f;
    Fresh(&bot);
    hazards = Fresh(&bot);
    check(same(ZoneOf(hazards, NPC_VP_HOWLING_GALE).keepOut, 19.0f), "R5: 85159 at 50000 yd keeps out its 17 yd and 2");
    check(warned == 1, "R5: two scans report 85159 once");
    spellBook[SPELL_VP_GALE_WEAK].Effects[0].radius = 50000.0f;
    instance.values[VP_GALE_SPAWN_A] = VortexPinnacleRules::GALE_WEAK;
    Fresh(&bot);
    hazards = Fresh(&bot);
    check(same(ZoneOf(hazards, NPC_VP_HOWLING_GALE).keepOut, 7.0f), "R5: 85085 at 50000 yd keeps out its 5 yd and 2");
    check(warned == 2, "R5: and 85085 once, on its own line");
    spellBook[SPELL_VP_GALE_STRONG].Effects[0].radius = 17.0f;
    spellBook[SPELL_VP_GALE_WEAK].Effects[0].radius = 5.0f;
    instance.values[VP_GALE_SPAWN_A] = VortexPinnacleRules::GALE_STRONG;

    // R5: the nearest ranged member with a shot ready hits it; the others do not.
    Player distant;
    distant.guid = 3;
    PlayerbotAI distantAI;
    distantAI.bot = &distant;
    ais[&distant] = &distantAI;
    Player melee;
    melee.guid = 4;
    PlayerbotAI meleeAI;
    meleeAI.bot = &melee;
    ais[&melee] = &meleeAI;
    Group group;
    group.Add(&bot);
    group.Add(&distant);
    group.Add(&melee);
    bot.group = &group;
    distant.group = &group;
    melee.group = &group;
    bot.ranged = true;
    distant.ranged = true;
    bot.ready = {116};
    distant.ready = {3044};
    melee.ready = {5019};
    Place(bot, 25.0f, 0.0f, 0.0f);
    Place(distant, 32.0f, 0.0f, 0.0f);
    Place(melee, 5.0f, 0.0f, 0.0f);
    groupLeader = &melee;
    std::string shot;
    check(VpGaleToShoot(&bot, shot) == gale && shot == "frostbolt", "R5: the nearest ranged member, with its frostbolt");
    check(!VpGaleToShoot(&distant, shot), "R5: the farther one waits");
    check(!VpGaleToShoot(&melee, shot), "R5: melee never shoot it");
    VpShootGaleAction shoot(&botAI);
    check(shoot.Execute(Event()) && castName == "frostbolt" && castAt == gale, "R5: the action casts it at the gale");
    check(!VpGaleToShoot(&bot, shot) && !VpGaleToShoot(&distant, shot),
          "R5: with a shot on its way, nobody fires again");
    // Creature GUIDs are their map's own: another instance's gale can hold the same one.
    gale->instanceId = 2;
    check(VpGaleToShoot(&bot, shot) == gale, "R5: a shot in one instance holds no fire in another");
    gale->instanceId = 1;
    Creature* other = Spawn(NPC_VP_HOWLING_GALE, 1.0f, 0.0f, 0.0f);
    other->spawnId = VP_GALE_SPAWN_B;
    check(VpGaleToShoot(&bot, shot) == other, "R5: nor at the other gale");
    instance.values[VP_GALE_SPAWN_B] = VortexPinnacleRules::GALE_QUIET;
    now += 2000;
    check(VpGaleToShoot(&bot, shot) == gale, "R5: a shot that did not quiet it is fired again");
    // A shot with a cast time is in flight only once it is cast: 3 s and 1.5 s from its start.
    shotCastMs = 3000;
    shoot.Execute(Event());
    now += 2000;
    check(!VpGaleToShoot(&distant, shot), "R5: while the shooter fills its bar, the next member holds its fire");
    bot.generic = nullptr;
    now += 2400;
    check(!VpGaleToShoot(&bot, shot) && !VpGaleToShoot(&distant, shot), "R5: and while that shot flies");
    now += 200;
    check(VpGaleToShoot(&bot, shot) == gale, "R5: 4.6 s on, a cast that did not quiet it is fired again");
    shotCastMs = 0;
    instance.values[VP_GALE_SPAWN_A] = VortexPinnacleRules::GALE_QUIET;
    check(!VpGaleToShoot(&bot, shot), "R5: never while it is quiet");
    instance.values[VP_GALE_SPAWN_A] = VortexPinnacleRules::GALE_WEAK;
    check(VpGaleToShoot(&bot, shot) == gale, "R5: weak again, 10 s on: hit again");
    Place(bot, 35.0f, 0.0f, 0.0f);
    check(VpGaleToShoot(&distant, shot) == gale && shot == "arcane shot",
          "R5: out of its frostbolt's 30 yd, the next ranged member with a shot in range");
    Place(bot, 25.0f, 0.0f, 0.0f);
    Place(melee, 50.0f, 0.0f, 0.0f);
    check(!VpGaleToShoot(&bot, shot), "R5: a gale the party is not passing is left alone");
    Place(melee, 5.0f, 0.0f, 0.0f);

    // A follow ends where FollowAction walks: at the unit its formation names, else at the formation's spot.
    VortexPinnacleRules::Point end{};
    formation.target = "master target";
    named["master target"] = &melee;
    check(VpFollowEnd(&bot, end) && SamePoint(end, {5.0f, 0.0f, 0.0f}), "a follow ends at the unit it follows");
    named["master target"] = &bot;
    check(!VpFollowEnd(&bot, end), "a bot following itself goes nowhere");
    named.clear();
    check(!VpFollowEnd(&bot, end), "a target it cannot name: no end");
    formation.target.clear();
    formation.location.x = 7.0f;
    formation.location.y = 1.0f;
    formation.location.mapId = VP_MAP_ID;
    check(VpFollowEnd(&bot, end) && SamePoint(end, {7.0f, 1.0f, 0.0f}), "a formation with no target: its spot");
    formation.location.mapId = 0;
    check(!VpFollowEnd(&bot, end), "a spot on another map: no end");
    formation.location.mapId = 0xFFFFFFFF;
    check(!VpFollowEnd(&bot, end), "no spot: no end");
    groupLeader = nullptr;
    bot.group = nullptr;
    bot.ranged = false;

    // The per-tick cache, the map, the dead, and the stop for a keep-out that has just come up.
    Clear();
    gale = Spawn(NPC_VP_HOWLING_GALE, 0.0f, 0.0f, 0.0f);
    gale->spawnId = VP_GALE_SPAWN_B;
    instance.values[VP_GALE_SPAWN_B] = VortexPinnacleRules::GALE_STRONG;
    Place(bot, 10.0f, 0.0f, 0.0f);
    check(VpInHazard(&bot), "in a strong gale's 19 yd");
    instance.values[VP_GALE_SPAWN_B] = VortexPinnacleRules::GALE_QUIET;
    now += 10;
    check(VpInHazard(&bot), "within 50 ms the tick's scan stands");
    now += 100;
    check(!VpInHazard(&bot), "after it, a fresh scan");
    instance.values[VP_GALE_SPAWN_B] = VortexPinnacleRules::GALE_STRONG;
    bot.map = 0;
    check(Fresh(&bot).zones.empty(), "nothing outside The Vortex Pinnacle");
    bot.map = VP_MAP_ID;
    bot.alive = false;
    check(Fresh(&bot).zones.empty(), "nothing for the dead");
    bot.alive = true;
    Spell filling;
    bot.generic = &filling;
    check(VpStopsForHazard(&bot), "a bot filling a cast bar in a keep-out stops");
    filling.state = SPELL_STATE_CASTING;
    check(!VpStopsForHazard(&bot), "not once the cast is out");
    filling.state = SPELL_STATE_PREPARING;
    Place(bot, 30.0f, 0.0f, 0.0f);
    check(!VpStopsForHazard(&bot), "nor clear of every keep-out");
    bot.generic = nullptr;
    hazards = Fresh(&bot);
    check(VpHazardKey(hazards, 0) == ((uint64(NPC_VP_HOWLING_GALE) << 32) | 0u) && VpHazardKey(hazards, -1) == 0,
          "a hazard's key: its source and its yard");

    // The spell listener: the casts that bring a keep-out stop a bot's cast inside it.
    Clear();
    altairus = Spawn(NPC_VP_ALTAIRUS, 0.0f, 0.0f, 0.0f);
    instance.data[DATA_VP_ALTAIRUS] = altairus->GetGUID();
    running.insert(DATA_VP_ALTAIRUS);
    Place(target, 10.0f, 0.0f, 0.0f);
    altairus->casting = SPELL_VP_CHILLING_BREATH;
    altairus->cast.state = SPELL_STATE_PREPARING;
    altairus->cast.m_targets.unit = &target;
    Place(bot, 30.0f, 2.0f, 0.0f);
    bot.generic = &filling;
    theMap.players = {{&bot}};
    VpSpellListenerScript listener;
    interrupts = 0;
    listener.OnSpellPrepare(&altairus->cast, altairus, &spellBook[SPELL_VP_CHILLING_BREATH]);
    check(interrupts == 1, "R2: the breath's cast start stops a cast in its cone");
    interrupts = 0;
    Place(bot, -30.0f, 2.0f, 0.0f);
    listener.OnSpellPrepare(&altairus->cast, altairus, &spellBook[SPELL_VP_CHILLING_BREATH]);
    check(interrupts == 0, "R2: not one behind him");
    Place(bot, 30.0f, 2.0f, 0.0f);
    listener.OnSpellPrepare(&altairus->cast, altairus, &spellBook[SPELL_VP_SAFE_AREA]);
    check(interrupts == 0, "only the casts that bring a keep-out");
    bot.generic = nullptr;
    theMap.players.clear();
    altairus->casting = 0;

    // The target exclusions, a row at a time: left out while its boss's encounter runs, not while only the other two
    // run; the prisms and the gales with none running and with all three.
    struct Row
    {
        uint32 entry;
        uint32 boss;
        char const* name;
    };
    std::vector<Row> const rows = {{46007, 0, "Ertan's Vortex"},
                                   {47305, 1, "the Air Current"},
                                   {46387, 2, "the storm target"},
                                   {46492, 2, "the Unstable Grounding Field"},
                                   {47000, 2, "the Grounding Field"},
                                   {47085, VP_ALWAYS, "the prism's corner"},
                                   {45572, VP_ALWAYS, "the Howling Gale"}};
    Clear();
    Place(bot, 10.0f, 0.0f, 0.0f);
    for (Row const& row : rows)
    {
        std::string const name = std::string("exclusions: ") + row.name;
        Creature* creature = Spawn(row.entry, 20.0f, 0.0f, 0.0f);
        bool const always = row.boss == VP_ALWAYS;
        running = always ? std::set<uint32>{} : std::set<uint32>{0, 1, 2};
        running.erase(row.boss);
        check(LeftOut(botAI, creature) == always,
              (name + (always ? " with no encounter running" : " is a target outside its boss's encounter")).c_str());
        running = always ? std::set<uint32>{0, 1, 2} : std::set<uint32>{row.boss};
        check(LeftOut(botAI, creature),
              (name + (always ? " with all three running" : " is none while its boss's encounter runs")).c_str());
    }
    bot.map = 0;
    check(!LeftOut(botAI, world.back()), "exclusions: none outside The Vortex Pinnacle");
    bot.map = VP_MAP_ID;

    // A wall cuts a step short: where the walk ends is what must be clear. A weak gale (7 yd), the bot 3 yd from it,
    // a wall 6 yd out: the steps straight away end 5.5 yd out, inside; one square off it does not.
    Clear();
    gale = Spawn(NPC_VP_HOWLING_GALE, 0.0f, 0.0f, 0.0f);
    gale->spawnId = VP_GALE_SPAWN_A;
    instance.values[VP_GALE_SPAWN_A] = VortexPinnacleRules::GALE_WEAK;
    Place(bot, 3.0f, 0.0f, 0.0f);
    wallX = 6.0f;
    now += 1000;
    moves = 0;
    check(leave.Execute(Event()) && moves == 1, "a step out past a wall still goes");
    hazards = Fresh(&bot);
    check(VortexPinnacleRules::ClearOf(hazards, movedTo) && movedTo.x < 6.0f,
          "and ends clear, not short of the wall inside the gale");

    // Patch 0123: out of the same gale without a wall, and with a lower floor beside the bot's own.
    wallX = 1.0e9f;
    auto const step = [&](std::function<bool(float, float)> lower)
    {
        lowerFloor = lower;
        now += 1000;
        moves = 0;
        floorsAsked = 0;
        stays = 0;
        return leave.Execute(Event());
    };
    check(step([](float, float) { return false; }) && moves == 1 && floorsAsked == 1, "0123: on one floor, one spot");
    VortexPinnacleRules::Point const first = movedTo;
    check(step([=](float x, float y) { return std::hypot(x - first.x, y - first.y) < 1.0f; }) && moves == 1 &&
              !SamePoint(movedTo, first) && VortexPinnacleRules::ClearOf(Fresh(&bot), movedTo) && stays == 0,
          "0123: a spot on a lower floor is passed over for the next one");
    check(step([](float, float) { return floorsAsked <= 10; }) && moves == 1 && floorsAsked == 11,
          "0123: ten such spots use up none of the eight wall checks");
    check(step([](float x, float y) { return std::hypot(x, y) > 5.2f; }) && moves == 1 &&
              same(std::hypot(movedTo.x, movedTo.y), 5.0f) && stays == 0,
          "0123: with every clear spot down there, the least bad one on its own floor");
    check(!step([](float, float) { return true; }) && moves == 0 && stays == 1,
          "0123: with nothing on its own floor it stays, and that is said");
    // A second weak gale 12 yd beyond the first: the walk to the clear spot 10 yd out, at 45 degrees, crosses its edge.
    Creature* beyond = Spawn(NPC_VP_HOWLING_GALE, 12.0f, 0.0f, 0.0f);
    beyond->spawnId = VP_GALE_SPAWN_B;
    instance.values[VP_GALE_SPAWN_B] = VortexPinnacleRules::GALE_WEAK;
    VortexPinnacleRules::Point const across{3.0f + 7.0711f, 7.0711f, 0.0f};
    check(step([=](float x, float y) { return std::hypot(x - across.x, y - across.y) > 1.0f; }) && moves == 1 &&
              SamePoint(movedTo, across) && stays == 0,
          "0123: the only spot on its own floor lies across the second gale: it goes there");
    check(!step([](float, float) { return true; }) && moves == 0 && stays == 1,
          "0123: with that one on a lower floor too it stays");
    lowerFloor = [](float, float) { return false; };

    Clear();
    if (failures)
    {
        std::cerr << "vortex pinnacle world: " << failures << " failed\n";
        return 1;
    }
    std::cout << "vortex pinnacle world: ok\n";
    return 0;
}
