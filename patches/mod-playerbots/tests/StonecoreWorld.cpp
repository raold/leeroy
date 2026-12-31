// Patch 0099 (review r1, I3): the Stonecore's encounter wiring comes from the applied module: the four hazard scans,
// the boss and air-phase lookups, the tank, the per-tick cache, the interrupter's pick, the reach round a keep-out, the
// stop for a keep-out that just came up, the untouchable targets, the target exclusions and both moving actions. The
// creatures, the instance, the clock, the walls, the group and the spell tables are game boundaries.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <functional>
#include <iostream>
#include <list>
#include <map>
#include <set>
#include <stdexcept>
#include <string>
#include <string_view>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>

#include "STONECORERules.h"

using uint8 = std::uint8_t;
using uint16 = std::uint16_t;
using int16 = std::int16_t;
using int32 = std::int32_t;
using uint32 = std::uint32_t;
using uint64 = std::uint64_t;

namespace
{
void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "stonecore world regression: " << what << "\n";
    throw std::runtime_error(what);
}

bool same(float a, float b) { return std::fabs(a - b) < 0.01f; }
}  // namespace

// The clock, in ms.
uint32 now = 1000;
uint32 getMSTime() { return now; }
uint32 getMSTimeDiff(uint32 oldMs, uint32 newMs) { return newMs - oldMs; }

// The spell tables: radii, cones, and an interrupt's range.
constexpr uint8 MAX_SPELL_EFFECTS = 3;
enum SpellRangeFlag : uint32
{
    SPELL_RANGE_MELEE = 1
};
struct SpellRangeEntry
{
    uint32 Flags = 0;
};
SpellRangeEntry const meleeRange{SPELL_RANGE_MELEE};
SpellRangeEntry const castRange{0};
struct SpellEffectInfo
{
    float radius = 0.0f;
    float CalcRadius() const { return radius; }
};
struct SpellInfo
{
    SpellEffectInfo Effects[MAX_SPELL_EFFECTS];
    SpellRangeEntry const* RangeEntry = nullptr;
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
    CURRENT_AUTOREPEAT_SPELL = 3,
    CURRENT_MAX_SPELL = 4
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
struct Spell
{
    SpellState state = SPELL_STATE_PREPARING;
    SpellState getState() const { return state; }
};
enum ReactStates
{
    REACT_PASSIVE = 0,
    REACT_DEFENSIVE = 1,
    REACT_AGGRESSIVE = 2
};
enum UnitFlags : uint32
{
    UNIT_FLAG_NOT_SELECTABLE = 0x02000000
};

struct WorldObject;
struct Creature;

enum TypeID
{
    TYPEID_UNIT = 3,
    TYPEID_DYNAMICOBJECT = 6
};
enum GridMapTypeMask : uint32
{
    GRID_MAP_TYPE_MASK_DYNAMICOBJECT = 0x04
};

// The walls: a straight walk past x = wallX ends half a yard short of it. walkChecks counts a bot's own walks.
float wallX = 1.0e9f;
int walkChecks = 0;
struct Map
{
    bool CheckCollisionAndGetValidCoords(WorldObject const* source, float sx, float sy, float sz, float& x, float& y,
                                         float& z) const;
};
Map theMap;

std::vector<Creature*> world;  // the creatures on the map
int gridSearches = 0;

struct WorldObject : Position
{
    uint32 entry = 0;
    uint64 guid = 0;
    bool player = false;
    virtual ~WorldObject() = default;
    virtual TypeID GetTypeId() const { return TYPEID_UNIT; }
    uint32 GetEntry() const { return entry; }
    ObjectGuid GetGUID() const { return {guid}; }
    Map* GetMap() const { return &theMap; }
    float GetExactDist(WorldObject const* other) const { return Between(*this, *other); }
    void GetCreatureListWithEntryInGrid(std::list<Creature*>& found, uint32 wanted, float range) const;
    Creature* FindNearestCreature(uint32 wanted, float range, bool alive = true) const;
};

bool Map::CheckCollisionAndGetValidCoords(WorldObject const* source, float sx, float sy, float sz, float& x, float& y,
                                          float& z) const
{
    if (source->player)
        ++walkChecks;
    if (x > wallX && sx < wallX)
    {
        float const part = (wallX - 0.5f - sx) / (x - sx);
        x = sx + (x - sx) * part;
        y = sy + (y - sy) * part;
        z = sz + (z - sz) * part;
    }
    return true;
}

struct Unit : WorldObject
{
    bool alive = true;
    float size = 0.4f;
    float reach = 1.5f;
    float scale = 1.0f;
    uint32 flags = 0;
    std::set<uint32> auras;
    uint32 casting = 0;  // the spell it casts, 0 for none
    Spell cast;
    ReactStates react = REACT_AGGRESSIVE;
    bool IsAlive() const { return alive; }
    float GetObjectSize() const { return size; }
    float GetCombatReach() const { return reach; }
    float GetObjectScale() const { return scale; }
    bool HasAura(uint32 spell) const { return auras.count(spell) != 0; }
    bool HasUnitFlag(UnitFlags flag) const { return (flags & flag) != 0; }
    bool HasReactState(ReactStates state) const { return react == state; }
    Spell* FindCurrentSpellBySpellId(uint32 spell) { return casting && casting == spell ? &cast : nullptr; }
};

struct Creature : Unit
{
};

void WorldObject::GetCreatureListWithEntryInGrid(std::list<Creature*>& found, uint32 wanted, float range) const
{
    ++gridSearches;
    for (Creature* creature : world)
        if (creature->entry == wanted && Between(*this, *creature) <= range)
            found.push_back(creature);
}

Creature* WorldObject::FindNearestCreature(uint32 wanted, float range, bool alive) const
{
    ++gridSearches;
    Creature* nearest = nullptr;
    for (Creature* creature : world)
        if (creature->entry == wanted && creature->alive == alive && Between(*this, *creature) <= range &&
            (!nearest || Between(*this, *creature) < Between(*this, *nearest)))
            nearest = creature;
    return nearest;
}

// The instance: which encounters run, and the bosses' GUIDs.
std::set<uint32> running;
struct InstanceScript
{
    std::map<uint32, ObjectGuid> data;
    ObjectGuid GetGuidData(uint32 type) const
    {
        auto const found = data.find(type);
        return found == data.end() ? ObjectGuid() : found->second;
    }
};
InstanceScript instance;

struct Player;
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
    uint32 map = STONECORE_MAP_ID;
    bool tank = false;
    bool ranged = false;
    Group* group = nullptr;
    Spell* generic = nullptr;
    std::set<uint32> ready;  // the interrupts it can cast now
    Player()
    {
        reach = 1.5f;
        player = true;
    }
    uint32 GetMapId() const { return map; }
    InstanceScript* GetInstanceScript() const { return &instance; }
    Group* GetGroup() const { return group; }
    bool IsInMap(Player const* /*other*/) const { return true; }
    Spell* GetCurrentSpell(CurrentSpellTypes slot) const { return slot == CURRENT_GENERIC_SPELL ? generic : nullptr; }
    bool IsWithinMeleeRange(Unit const* unit) const { return GetExactDist(unit) <= 5.0f; }
    bool IsWithinCombatRange(Unit const* unit, float range) const { return GetExactDist(unit) <= range; }
    float GetSpellMaxRangeForTarget(Unit const* /*unit*/, SpellInfo const* spellInfo) const { return spellInfo->range; }
};

// The dynamic objects on the map, by spell, with the milliseconds each has left.
struct DynamicObject : WorldObject
{
    uint32 spell = 0;
    int32 left = 6000;
    TypeID GetTypeId() const override { return TYPEID_DYNAMICOBJECT; }
    uint32 GetSpellId() const { return spell; }
    int32 GetDuration() const { return left; }
};
std::vector<DynamicObject> dynamics;

void Drop(uint32 spell, float x, float y, float z, int32 left = 6000)
{
    DynamicObject dynamic;
    dynamic.spell = spell;
    dynamic.left = left;
    dynamic.x = x;
    dynamic.y = y;
    dynamic.z = z;
    dynamics.push_back(dynamic);
}

namespace EncounterHelpers
{
bool IsBossInProgress(Player* bot, uint32 mapId, uint32 boss) { return bot->GetMapId() == mapId && running.count(boss); }
std::vector<Position> GetDynamicObjectPositions(Player* bot, float range, uint32 spellId)
{
    ++gridSearches;
    std::vector<Position> found;
    for (DynamicObject const& dynamic : dynamics)
        if (dynamic.spell == spellId && Between(*bot, dynamic) <= range)
            found.push_back(dynamic);
    return found;
}
}  // namespace EncounterHelpers

// The core's grid search for world objects in range (GridNotifiers.h, CellImpl.h), over the dynamic objects.
namespace Acore
{
struct AllWorldObjectsInRange
{
    AllWorldObjectsInRange(WorldObject const* /*object*/, float range) : range(range) {}
    float range;
};

template <class Check>
struct WorldObjectListSearcher
{
    WorldObjectListSearcher(WorldObject const* /*searcher*/, std::list<WorldObject*>& found, Check& check,
                            uint32 /*mask*/)
        : found(found), check(check)
    {
    }
    std::list<WorldObject*>& found;
    Check& check;
};
}  // namespace Acore

struct Cell
{
    template <class Searcher>
    static void VisitObjects(WorldObject const* centre, Searcher& searcher, float /*radius*/)
    {
        ++gridSearches;
        for (DynamicObject& dynamic : dynamics)
            if (Between(*centre, dynamic) <= searcher.check.range)
                searcher.found.push_back(&dynamic);
    }
};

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

// A bot's AI: its interrupts' spell ids by name, and the roles.
std::map<std::string, uint32> const interruptIds = {{"kick", 1766}, {"counterspell", 2139}};
struct UintValue
{
    uint32 value = 0;
    uint32 Get() const { return value; }
};
struct AiObjectContext
{
    UintValue answer;
    template <class T>
    UintValue* GetValue(std::string const& /*name*/, std::string const& param)
    {
        auto const found = interruptIds.find(param);
        answer.value = found == interruptIds.end() ? 0 : found->second;
        return &answer;
    }
};
struct PlayerbotAI
{
    Player* bot = nullptr;
    AiObjectContext context;
    Player* GetBot() { return bot; }
    AiObjectContext* GetAiObjectContext() { return &context; }
    bool CanCastSpell(uint32 spellId, Unit* /*target*/) { return bot->ready.count(spellId) != 0; }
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

struct PlayerbotAIConfig
{
    float MeleeDistance = 0.75f;
};
PlayerbotAIConfig config;
#define sPlayerbotAIConfig config

Unit* currentTarget = nullptr;
#define AI_VALUE(type, name) currentTarget

int logged = 0;
#define LOG_INFO(...) ++logged

using GuidSet = std::set<ObjectGuid>;
enum class TargetValueExclusionType : uint8
{
    ANY = 0
};

// The engine's moves: the last MoveTo's spot.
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
StonecoreRules::Point movedTo{};
// Patch 0123: whether a step ends on a floor below the bot's, how often that was asked, and the tries that ended with a
// refused spot and no step at all.
struct StepAway
{
    bool refused = false;
};
std::function<bool(float, float)> lowerFloor = [](float, float) { return false; };
int floorsAsked = 0;
int stays = 0;
class MovementAction
{
public:
    explicit MovementAction(PlayerbotAI* ai) : botAI(ai), bot(ai->GetBot()) {}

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
    PlayerbotAI* botAI;
    Player* bot;
};
class ScMovementAction : public MovementAction
{
public:
    using MovementAction::MovementAction;

protected:
    bool WalkEnd(StonecoreRules::Point const& to, StonecoreRules::Point& end);
    bool MovePathed(StonecoreRules::Point const& to);
};
class ScLeaveHazardAction : public ScMovementAction
{
public:
    using ScMovementAction::ScMovementAction;
    bool Execute(Event event);

private:
    bool StepLeastBad(StonecoreRules::Hazards const& hazards, std::vector<StonecoreRules::Point> spots, StepAway& step);
    std::unordered_set<uint64> _loggedHazards;
};
class ScReachAroundAction : public ScMovementAction
{
public:
    using ScMovementAction::ScMovementAction;
    bool Execute(Event event);
};
class CataDungeonStonecoreStrategy
{
public:
    explicit CataDungeonStonecoreStrategy(PlayerbotAI* ai) : botAI(ai) {}
    void AppendTargetExclusions(GuidSet& exclusions, TargetValueExclusionType type);

private:
    PlayerbotAI* botAI;
};

Creature* ScBoss(Player* bot, uint32 boss);
bool ScAirPhase(Creature* slabhide);
bool ScTank(Player* bot);
StonecoreRules::Hazards ScLiveHazards(Player* bot);
StonecoreRules::Hazards ScHazardsNow(Player* bot);
bool ScWaitsUnderSlabhide(Player* bot);
bool ScUntouchable(Unit* unit);

#include "ScwPointOfObject.inc"
#include "ScwPointOfPosition.inc"
#include "ScwSpellRadius.inc"
#include "ScwConeArc.inc"
#include "ScwCasting.inc"
#include "ScwMidCast.inc"
#include "ScwAddCreatureZones.inc"
#include "ScwAddDynamicZones.inc"
#include "ScwLastingDynamicObjects.inc"
#include "ScwCorborusHazards.inc"
#include "ScwSlabhideHazards.inc"
#include "ScwOzrukHazards.inc"
#include "ScwAzilHazards.inc"
#include "ScwReadyInterrupt.inc"
#include "ScwBoss.inc"
#include "ScwAirPhase.inc"
#include "ScwTank.inc"
#include "ScwLiveHazards.inc"
#include "ScwHazardsNow.inc"
#include "ScwWaitsUnderSlabhide.inc"
#include "ScwHazardKey.inc"
#include "ScwMeleeRange.inc"
#include "ScwReachBlocked.inc"
#include "ScwStopsForHazard.inc"
#include "ScwGripToInterrupt.inc"
#include "ScwUntouchable.inc"
#include "ScwWalkEnd.inc"
#include "ScwMovePathed.inc"
#include "ScwLeaveHazard.inc"
#include "ScwStepLeastBad.inc"
#include "ScwReachAround.inc"
#include "ScwTargetExclusions.inc"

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
    wallX = 1.0e9f;
    now += 1000;  // a fresh tick: nothing cached
}

// Every half yard of a straight walk is clear of every keep-out (the test's own sampling, not the patch's).
bool WalkClear(StonecoreRules::Hazards const& hazards, StonecoreRules::Point from, StonecoreRules::Point to)
{
    float const length = std::hypot(to.x - from.x, to.y - from.y);
    for (float done = 0.0f; done < length; done += 0.5f)
    {
        float const part = done / length;
        if (!StonecoreRules::ClearOf(hazards, {from.x + (to.x - from.x) * part, from.y + (to.y - from.y) * part,
                                               from.z + (to.z - from.z) * part}))
            return false;
    }
    return StonecoreRules::ClearOf(hazards, to);
}

bool HasZone(StonecoreRules::Hazards const& hazards, uint32 source)
{
    for (StonecoreRules::Zone const& zone : hazards.zones)
        if (zone.source == source)
            return true;
    return false;
}

StonecoreRules::Zone ZoneOf(StonecoreRules::Hazards const& hazards, uint32 source)
{
    for (StonecoreRules::Zone const& zone : hazards.zones)
        if (zone.source == source)
            return zone;
    return {};
}

bool HasCone(StonecoreRules::Hazards const& hazards, uint32 source)
{
    for (StonecoreRules::Cone const& cone : hazards.cones)
        if (cone.source == source)
            return true;
    return false;
}

StonecoreRules::Hazards Fresh(Player* bot)
{
    now += 1000;
    return ScLiveHazards(bot);
}
}  // namespace

int main()
{
    spellBook[SPELL_CORBORUS_THRASHING_CHARGE].Effects[0].radius = 40.0f;
    coneBook[SPELL_CORBORUS_THRASHING_CHARGE].cone_degrees = 30;
    spellBook[SPELL_CORBORUS_CRYSTAL_BARRAGE].Effects[0].radius = 5.0f;
    spellBook[SPELL_SLABHIDE_SAND_BLAST].Effects[0].radius = 15.0f;
    coneBook[SPELL_SLABHIDE_SAND_BLAST].cone_degrees = 60;
    spellBook[SPELL_SLABHIDE_ERUPTION].Effects[0].radius = 5.0f;
    spellBook[SPELL_SLABHIDE_STALACTITE].Effects[0].radius = 2.0f;
    spellBook[SPELL_OZRUK_SHATTER].Effects[0].radius = 15.0f;
    spellBook[SPELL_OZRUK_GROUND_SLAM].Effects[0].radius = 4.0f;
    spellBook[SPELL_AZIL_GRAVITY_WELL_PULL].Effects[0].radius = 10.0f;
    spellBook[SPELL_AZIL_SHARD_IMPACT].Effects[0].radius = 3.5f;
    spellBook[1766].RangeEntry = &meleeRange;
    spellBook[2139].RangeEntry = &castRange;
    spellBook[2139].range = 30.0f;

    Player bot;
    bot.guid = 1;
    PlayerbotAI botAI;
    botAI.bot = &bot;
    ais[&bot] = &botAI;

    // R1 (review r1, M2): the stalker's charge cone only while it casts the charge, and the barrage pools; nothing
    // outside the encounter.
    Creature* stalker = Spawn(NPC_CORBORUS_THRASHING_CHARGE, 0.0f, 0.0f, 0.0f, 0.0f);
    stalker->casting = SPELL_CORBORUS_THRASHING_CHARGE;
    Drop(SPELL_CORBORUS_CRYSTAL_BARRAGE, 20.0f, 10.0f, 0.0f);
    bot.x = 20.0f;
    check(Fresh(&bot).cones.empty() && Fresh(&bot).zones.empty(), "R1: nothing while Corborus's encounter is idle");
    running.insert(DATA_SC_CORBORUS);
    StonecoreRules::Hazards hazards = Fresh(&bot);
    check(HasCone(hazards, SPELL_CORBORUS_THRASHING_CHARGE) && !StonecoreRules::ClearOf(hazards, {20.0f, 0.0f, 0.0f}),
          "R1: the charge's cone runs down the stalker's facing");
    check(same(hazards.cones.front().arcDegrees, 30.0f) && same(hazards.cones.front().reach, 40.9f),
          "R1: 30 degrees and 40 yd, the bot's size and half a yard more");
    check(same(ZoneOf(hazards, SPELL_CORBORUS_CRYSTAL_BARRAGE).keepOut, 5.9f), "R1: a barrage pool keeps 5.9 yd");
    stalker->casting = 0;
    check(!HasCone(Fresh(&bot), SPELL_CORBORUS_THRASHING_CHARGE), "M2: once the charge is cast its cone is gone");
    Clear();

    // R2: fissures for everyone, Sand Blast for non-tanks on the ground, and (review r1, M3) the stalactites' shades on
    // the floor in the air phase, measured on the ground.
    Creature* slabhide = Spawn(NPC_SLABHIDE, 0.0f, 0.0f, 0.0f, StonecoreRules::HALF_TURN / 2.0f);
    instance.data[DATA_SC_SLABHIDE] = slabhide->GetGUID();
    Creature* elsewhere = Spawn(NPC_OZRUK, 500.0f, 500.0f, 0.0f);
    instance.data[DATA_SC_OZRUK] = elsewhere->GetGUID();
    Spawn(NPC_SLABHIDE_LAVA_FISSURE, 10.0f, 0.0f, 0.0f);
    bot.x = 0.0f;
    bot.y = 10.0f;
    check(Fresh(&bot).cones.empty(), "R2: nothing while her encounter is idle");
    running.insert(DATA_SC_SLABHIDE);
    hazards = Fresh(&bot);
    check(HasCone(hazards, SPELL_SLABHIDE_SAND_BLAST) && !StonecoreRules::ClearOf(hazards, {0.0f, 10.0f, 0.0f}),
          "R2: a non-tank ahead of her is in Sand Blast");
    check(same(hazards.cones.front().arcDegrees, 60.0f), "R2: Sand Blast's 60 degrees");
    check(same(ZoneOf(hazards, NPC_SLABHIDE_LAVA_FISSURE).keepOut, 6.0f), "R2: a fissure keeps 6 yd");
    bot.tank = true;
    hazards = Fresh(&bot);
    check(!HasCone(hazards, SPELL_SLABHIDE_SAND_BLAST) && HasZone(hazards, NPC_SLABHIDE_LAVA_FISSURE),
          "R2: the tank minds the fissure, not Sand Blast");
    bot.tank = false;
    Drop(SPELL_SLABHIDE_STALACTITE_SHADE, 0.0f, 12.0f, 55.0f);
    Spawn(NPC_SLABHIDE_STALACTITE, -10.0f, 12.0f, 55.0f);
    check(!HasZone(Fresh(&bot), SPELL_SLABHIDE_STALACTITE_SHADE), "R2: no stalactite while she stands");
    slabhide->react = REACT_PASSIVE;
    hazards = Fresh(&bot);
    check(ScAirPhase(slabhide) && !HasCone(hazards, SPELL_SLABHIDE_SAND_BLAST), "R2: no Sand Blast in the air phase");
    check(HasZone(hazards, SPELL_SLABHIDE_STALACTITE_SHADE) && hazards.zones.size() == 2,
          "M3: one zone for the shade, none for its trigger");
    check(ZoneOf(hazards, SPELL_SLABHIDE_STALACTITE_SHADE).ground && !StonecoreRules::ClearOf(hazards, {0.0f, 10.0f, 0.0f}),
          "R2: a shade left up by its trigger still keeps out the floor under it, measured on the ground");
    check(same(ZoneOf(hazards, SPELL_SLABHIDE_STALACTITE_SHADE).keepOut, 3.0f), "R2: 80647's 2 yd and a yard");
    // Review r2 (M3), r3 (N5): its rock lands about 2.4 s into the shade's 6 s, later on slow ticks; a shade is kept
    // while more than 3 s is left.
    dynamics.front().left = 3000;
    check(!HasZone(Fresh(&bot), SPELL_SLABHIDE_STALACTITE_SHADE), "N5: a shade with 3 s left is let go");
    dynamics.front().left = 3100;
    check(HasZone(Fresh(&bot), SPELL_SLABHIDE_STALACTITE_SHADE), "N5: one with more left is kept");
    // R2: in the air phase a melee waits under her landing spot; a ranged does not.
    check(ScWaitsUnderSlabhide(&bot), "R2: a melee waits in the air phase");
    bot.ranged = true;
    check(!ScWaitsUnderSlabhide(&bot), "R2: a ranged does not");
    bot.ranged = false;
    Clear();

    // R3: Shatter by role while Spike Shield is up, and Ground Slam's circle ahead of him, cut short by a wall (M9).
    Creature* ozruk = Spawn(NPC_OZRUK, 0.0f, 0.0f, 0.0f, 0.0f);
    ozruk->reach = 6.0f;
    instance.data[DATA_SC_OZRUK] = ozruk->GetGUID();
    Creature* decoy = Spawn(NPC_SLABHIDE, 300.0f, 0.0f, 0.0f);
    instance.data[DATA_SC_SLABHIDE] = decoy->GetGUID();
    running.insert(DATA_SC_OZRUK);
    bot.x = -10.0f;
    bot.y = 0.0f;
    hazards = Fresh(&bot);
    check(!HasZone(hazards, SPELL_OZRUK_SHATTER), "R3: no Shatter keep-out without the shield");
    check(HasZone(hazards, SPELL_OZRUK_GROUND_SLAM), "R3: a non-tank always keeps out of Ground Slam's circle");
    StonecoreRules::Point const centre = ZoneOf(hazards, SPELL_OZRUK_GROUND_SLAM).at;
    check(same(centre.x, 6.0f) && same(centre.y, 0.0f) && same(ZoneOf(hazards, SPELL_OZRUK_GROUND_SLAM).keepOut, 5.0f),
          "R3: 5 yd round the spot 6 yd ahead of him (his reach)");
    ozruk->o = StonecoreRules::HALF_TURN / 2.0f;
    StonecoreRules::Point const turned = ZoneOf(Fresh(&bot), SPELL_OZRUK_GROUND_SLAM).at;
    check(same(turned.x, 0.0f) && same(turned.y, 6.0f), "R3: facing a quarter turn, the circle turns with him");
    ozruk->o = 0.0f;
    wallX = 3.0f;
    StonecoreRules::Point const cut = ZoneOf(Fresh(&bot), SPELL_OZRUK_GROUND_SLAM).at;
    check(cut.x < 3.0f && cut.x > 2.0f, "M9: a wall 3 yd ahead cuts the circle's spot short, as the core does");
    wallX = 1.0e9f;
    ozruk->auras.insert(SPELL_OZRUK_SPIKE_SHIELD);
    hazards = Fresh(&bot);
    check(HasZone(hazards, SPELL_OZRUK_SHATTER) && same(ZoneOf(hazards, SPELL_OZRUK_SHATTER).keepOut, 17.0f),
          "R3: with the shield up a non-tank keeps 17 yd");
    bot.tank = true;
    hazards = Fresh(&bot);
    check(!HasZone(hazards, SPELL_OZRUK_SHATTER), "R3: the tank stays in melee while the shield is up");
    check(!HasZone(hazards, SPELL_OZRUK_GROUND_SLAM), "R3: and stands in front of him until he casts Ground Slam");
    ozruk->casting = SPELL_OZRUK_SHATTER;
    check(HasZone(Fresh(&bot), SPELL_OZRUK_SHATTER), "R3: the tank leaves once Shatter's cast starts");
    ozruk->casting = SPELL_OZRUK_GROUND_SLAM;
    check(HasZone(Fresh(&bot), SPELL_OZRUK_GROUND_SLAM), "R3: and steps out of the circle once Ground Slam's starts");
    ozruk->casting = 0;
    bot.tank = false;
    ozruk->auras.clear();

    // Review r1 (M10): one scan a tick; the next tick scans again. Azil's wells give each scan a grid search to count.
    running.insert(DATA_SC_AZIL);
    now += 1000;
    int const before = gridSearches;
    ScHazardsNow(&bot);
    int const once = gridSearches - before;
    ScHazardsNow(&bot);
    ScHazardsNow(&bot);
    check(once > 0 && gridSearches - before == once, "M10: the same tick reuses the scan");
    now += StonecoreRules::HAZARD_CACHE_MS;
    ScHazardsNow(&bot);
    check(gridSearches - before == 2 * once, "M10: the next tick scans again");
    running.erase(DATA_SC_AZIL);

    // Review r1 (I4): a melee non-tank 12 yd ahead of Ozruk whose stock reach would end in the slam circle walks round
    // to a flank on its melee circle instead; from there a reach ends clear.
    bot.x = 12.0f;
    bot.y = 0.0f;
    currentTarget = ozruk;
    now += 1000;
    check(ScReachBlocked(&bot, ozruk), "I4: 12 yd ahead of him the stock reach is blocked");
    bot.ranged = true;
    check(!ScReachBlocked(&bot, ozruk), "I4: a ranged does not go round");
    bot.ranged = false;
    bot.tank = true;
    now += 1000;
    check(!ScReachBlocked(&bot, ozruk), "I4: nor the tank, while he casts nothing");
    ozruk->casting = SPELL_OZRUK_GROUND_SLAM;
    now += 1000;
    check(!ScReachBlocked(&bot, ozruk), "N1: nor the tank while he casts Ground Slam; it comes back after (R3)");
    ozruk->casting = 0;
    bot.tank = false;
    bot.x = -12.0f;
    now += 1000;
    check(!ScReachBlocked(&bot, ozruk), "I4: behind him the reach is clear");
    bot.x = 12.0f;
    now += 1000;
    ScReachAroundAction around(&botAI);
    moves = 0;
    walkChecks = 0;
    check(around.Execute(Event()) && moves == 1, "I4: the melee walks round");
    float const range = 0.75f + 1.5f + 6.0f;
    StonecoreRules::Point const ozrukAt{0.0f, 0.0f, 0.0f};
    hazards = Fresh(&bot);
    check(StonecoreRules::ClearOf(hazards, movedTo) &&
              StonecoreRules::ClearOf(hazards, StonecoreRules::ReachEnd(movedTo, ozrukAt, range)),
          "I4: to a spot clear of the slam, from which a reach ends clear");
    check(std::fabs(std::atan2(movedTo.y, movedTo.x)) > 40.0f * 3.14159265f / 180.0f &&
              std::fabs(std::atan2(movedTo.y, movedTo.x)) < 50.0f * 3.14159265f / 180.0f,
          "I4: the nearest flank, 45 degrees round");
    check(walkChecks == 1, "M10: one wall check for the first clear spot");
    // Review r2 (N1): every half yard of the walk, and of the reach in from where it ends, is clear of the slam.
    StonecoreRules::Point const from{12.0f, 0.0f, 0.0f};
    check(WalkClear(hazards, from, movedTo) &&
              WalkClear(hazards, movedTo, StonecoreRules::ReachEnd(movedTo, ozrukAt, range)),
          "N1: the walk round, and the reach in after it, never cross the slam");
    check(same(std::hypot(movedTo.x, movedTo.y), 12.0f), "N1: round at its own 12 yd");
    bot.x = movedTo.x;
    bot.y = movedTo.y;
    now += 1000;
    check(!ScReachBlocked(&bot, ozruk), "N1: from there stock reach closes in");
    bot.x = 12.0f;
    bot.y = 0.0f;
    // Review r2 (N1): a Gravity Well (2 yd) on the near flank's chord sends the walk round the other way.
    running.insert(DATA_SC_AZIL);
    Creature* chordWell = Spawn(NPC_AZIL_GRAVITY_WELL, 10.24f, 4.24f, 0.0f);
    chordWell->scale = 0.15f;
    now += 1000;
    moves = 0;
    check(around.Execute(Event()) && moves == 1 && movedTo.y < -1.0f && WalkClear(Fresh(&bot), from, movedTo),
          "N1: a keep-out on one flank's chord sends the walk round the other flank");
    chordWell->alive = false;
    // Review r3 (N6): a small well (1.2 yd) on the near flank's reach in, clear of its chord and of both its ends: the
    // walk goes round the other flank.
    Creature* radialWell = Spawn(NPC_AZIL_GRAVITY_WELL, 7.14f, 7.14f, 0.0f);
    radialWell->scale = 0.03f;
    now += 1000;
    moves = 0;
    check(around.Execute(Event()) && moves == 1 && movedTo.y < -1.0f &&
              WalkClear(Fresh(&bot), movedTo, StonecoreRules::ReachEnd(movedTo, ozrukAt, range)),
          "N6: a keep-out on one flank's reach in sends the walk round the other flank");
    radialWell->alive = false;
    running.erase(DATA_SC_AZIL);
    // Within Shatter's 17 yd nothing round him is clear: the melee stays out.
    ozruk->auras.insert(SPELL_OZRUK_SPIKE_SHIELD);
    bot.x = 20.0f;
    now += 1000;
    moves = 0;
    check(ScReachBlocked(&bot, ozruk) && !around.Execute(Event()) && moves == 0,
          "I4: with Spike Shield up no spot round him is clear, so nobody walks in");
    ozruk->auras.clear();

    // Review r1 (M10): out of a keep-out with few wall checks; hemmed in, the least bad spot with one.
    ScLeaveHazardAction leave(&botAI);
    ozruk->auras.insert(SPELL_OZRUK_SPIKE_SHIELD);
    bot.x = -5.0f;
    now += 1000;
    moves = 0;
    walkChecks = 0;
    check(leave.Execute(Event()) && moves == 1 && StonecoreRules::ClearOf(Fresh(&bot), movedTo),
          "a bot in Shatter's ring steps to a clear spot");
    check(walkChecks == 1, "M10: one wall check, for the first spot that is clear");
    ozruk->auras.clear();
    // Review r2 (N1, the step's own spots): the first clear spot, 7 yd straight out of a fissure, lies past a second
    // fissure; the step takes the next spot whose walk enters no keep-out but the one it starts in.
    Clear();
    Creature* split = Spawn(NPC_SLABHIDE, 500.0f, 500.0f, 0.0f);
    instance.data[DATA_SC_SLABHIDE] = split->GetGUID();
    running.insert(DATA_SC_SLABHIDE);
    bot.tank = true;
    bot.x = 0.0f;
    bot.y = 0.0f;
    Spawn(NPC_SLABHIDE_LAVA_FISSURE, -1.0f, 0.0f, 0.0f);
    Creature* across = Spawn(NPC_SLABHIDE_LAVA_FISSURE, 3.5f, 5.5f, 0.0f);
    now += 1000;
    moves = 0;
    walkChecks = 0;
    check(leave.Execute(Event()) && moves == 1 && movedTo.y < -1.0f, "N1: the step goes round the second fissure");
    bool wide = true;
    for (float part = 0.0f; part <= 1.0f; part += 0.05f)
        wide = wide && std::hypot(movedTo.x * part - across->x, movedTo.y * part - across->y) >= 6.0f;
    check(wide && walkChecks == 1, "N1: its walk never enters it, and the path check costs no wall check");
    // Review r3 (N4): every clear spot's walk crosses a small well (1.2 yd, 2 yd out on each of the step's eight
    // bearings): the step goes to the nearest clear spot, 7 yd out, not to the least bad one far away.
    Clear();
    Creature* crowded = Spawn(NPC_SLABHIDE, 500.0f, 500.0f, 0.0f);
    instance.data[DATA_SC_SLABHIDE] = crowded->GetGUID();
    running.insert(DATA_SC_SLABHIDE);
    running.insert(DATA_SC_AZIL);
    bot.x = 0.0f;
    bot.y = 0.0f;
    Spawn(NPC_SLABHIDE_LAVA_FISSURE, -0.5f, 0.0f, 0.0f);
    for (int turn = 0; turn < 8; ++turn)
        Spawn(NPC_AZIL_GRAVITY_WELL, std::cos(turn * 0.7854f) * 2.0f, std::sin(turn * 0.7854f) * 2.0f, 0.0f)->scale =
            0.03f;
    now += 1000;
    moves = 0;
    walkChecks = 0;
    logged = 0;
    check(leave.Execute(Event()) && moves == 1 && same(std::hypot(movedTo.x, movedTo.y), 7.0f) && logged == 0,
          "N4: with every walk crossing a keep-out, the nearest clear spot, not the least bad");
    check(walkChecks == 1, "N4: one wall check for it");
    bot.tank = false;
    // Hemmed in: a fissure on every step spot (on Slabhide's map, here the test's).
    Clear();
    Creature* hemmed = Spawn(NPC_SLABHIDE, 500.0f, 500.0f, 0.0f);
    instance.data[DATA_SC_SLABHIDE] = hemmed->GetGUID();
    running.insert(DATA_SC_SLABHIDE);
    bot.tank = true;
    bot.x = 0.0f;
    bot.y = 0.0f;
    for (float ring = 0.0f; ring <= 20.0f; ring += 4.0f)
        for (int turn = 0; turn < 12; ++turn)
            Spawn(NPC_SLABHIDE_LAVA_FISSURE, std::cos(turn * 0.5236f) * ring, std::sin(turn * 0.5236f) * ring, 0.0f);
    now += 1000;
    moves = 0;
    walkChecks = 0;
    logged = 0;
    leave.Execute(Event());
    check(walkChecks <= 1 && logged <= 1, "M10: hemmed in, at most one wall check, for the least bad spot");
    // Patch 0123: out of one fissure, with a lower floor beside the bot's own.
    Clear();
    Creature* edge = Spawn(NPC_SLABHIDE, 500.0f, 500.0f, 0.0f);
    instance.data[DATA_SC_SLABHIDE] = edge->GetGUID();
    running.insert(DATA_SC_SLABHIDE);
    Spawn(NPC_SLABHIDE_LAVA_FISSURE, -0.5f, 0.0f, 0.0f);
    auto const step = [&](std::function<bool(float, float)> lower)
    {
        lowerFloor = lower;
        now += 1000;
        moves = 0;
        floorsAsked = 0;
        stays = 0;
        return leave.Execute(Event());
    };
    check(step([](float, float) { return false; }) && moves == 1 && same(movedTo.x, 7.0f) && same(movedTo.y, 0.0f),
          "0123: on one floor, the first spot out of the fissure");
    check(step([](float x, float y) { return x > 6.0f && std::fabs(y) < 1.0f; }) && moves == 1 &&
              !same(movedTo.y, 0.0f) && StonecoreRules::ClearOf(Fresh(&bot), movedTo) && stays == 0,
          "0123: a spot on a lower floor is passed over for the next one");
    check(step([](float, float) { return floorsAsked <= 10; }) && moves == 1 && floorsAsked == 11,
          "0123: ten such spots use up none of the eight wall checks");
    check(step([](float x, float y) { return std::hypot(x + 0.5f, y) > 5.0f; }) && moves == 1 &&
              same(movedTo.x, 4.0f) && same(movedTo.y, 0.0f) && stays == 0,
          "0123: with every clear spot down there, the least bad one on its own floor");
    check(!step([](float, float) { return true; }) && moves == 0 && stays == 1,
          "0123: with nothing on its own floor it stays, and that is said");
    // N4's small wells round it again, so that every walk crosses one: the nearest clear spot is asked as well.
    running.insert(DATA_SC_AZIL);
    for (int turn = 0; turn < 8; ++turn)
        Spawn(NPC_AZIL_GRAVITY_WELL, std::cos(turn * 0.7854f) * 2.0f, std::sin(turn * 0.7854f) * 2.0f, 0.0f)->scale =
            0.03f;
    check(step([](float, float) { return false; }) && moves == 1 && same(movedTo.x, 7.0f) && same(movedTo.y, 0.0f),
          "0123: on one floor, the nearest clear spot across a well");
    check(step([](float x, float y) { return std::hypot(x - 7.0f, y) < 1.0f; }) && moves == 1 &&
              std::hypot(movedTo.x - 7.0f, movedTo.y) > 1.0f && stays == 0,
          "0123: with that one on a lower floor, another");
    check(!step([](float, float) { return true; }) && moves == 0 && stays == 1,
          "0123: with all of them down there it crosses no well to get there, and stays");
    lowerFloor = [](float, float) { return false; };
    bot.tank = false;
    Clear();

    // R4: wells by their own scale, and the marks a shard lands on.
    running.insert(DATA_SC_AZIL);
    Creature* well = Spawn(NPC_AZIL_GRAVITY_WELL, 5.0f, 0.0f, 0.0f);
    well->scale = 0.6f;
    Drop(SPELL_AZIL_SHARD_TARGETING, -5.0f, 0.0f, 0.0f);
    bot.x = 0.0f;
    hazards = Fresh(&bot);
    check(same(ZoneOf(hazards, NPC_AZIL_GRAVITY_WELL).keepOut, 5.0f), "R4: a 60% well keeps 4 yd and a yard");
    check(same(ZoneOf(hazards, SPELL_AZIL_SHARD_TARGETING).keepOut, 4.5f), "R4: a mark keeps 3.5 yd and a yard");

    // R4 (review r1, M5): the nearest member with an interrupt ready, unless it is mid-cast.
    Creature* azil = Spawn(NPC_AZIL, 0.0f, 20.0f, 0.0f);
    instance.data[DATA_SC_AZIL] = azil->GetGUID();
    azil->casting = SPELL_AZIL_FORCE_GRIP;
    Player mage;
    mage.guid = 2;
    mage.x = 0.0f;
    mage.y = 5.0f;
    mage.ready = {2139};
    PlayerbotAI mageAI;
    mageAI.bot = &mage;
    ais[&mage] = &mageAI;
    Player rogue;
    rogue.guid = 3;
    rogue.x = 0.0f;
    rogue.y = 16.0f;
    rogue.ready = {1766};
    PlayerbotAI rogueAI;
    rogueAI.bot = &rogue;
    ais[&rogue] = &rogueAI;
    Group group;
    group.Add(&mage);
    group.Add(&rogue);
    mage.group = &group;
    rogue.group = &group;
    std::string spell;
    check(ScGripToInterrupt(&rogue, spell) && spell == "kick", "R4: the rogue in melee range kicks");
    check(!ScGripToInterrupt(&mage, spell), "R4: the mage, farther, does not");
    rogue.y = 30.0f;
    check(ScGripToInterrupt(&mage, spell) && spell == "counterspell", "R4: out of the rogue's reach, the mage");
    rogue.y = 16.0f;
    mage.y = 18.0f;
    check(ScGripToInterrupt(&mage, spell) && !ScGripToInterrupt(&rogue, spell), "R4: the nearest one ready");
    Spell frostbolt;
    mage.generic = &frostbolt;
    check(!ScGripToInterrupt(&mage, spell) && ScGripToInterrupt(&rogue, spell),
          "M5: a mage mid-cast is passed over for the rogue");
    mage.generic = nullptr;
    azil->casting = 0;
    check(!ScGripToInterrupt(&mage, spell) && !ScGripToInterrupt(&rogue, spell), "R4: no grip, no interrupt");
    Clear();

    // Review r1 (M6): a bot mid-cast in a keep-out that just came up stops its cast.
    Creature* slammer = Spawn(NPC_OZRUK, 0.0f, 0.0f, 0.0f, 0.0f);
    instance.data[DATA_SC_OZRUK] = slammer->GetGUID();
    running.insert(DATA_SC_OZRUK);
    bot.x = 4.0f;
    bot.y = 0.0f;
    check(!ScStopsForHazard(&bot), "M6: not mid-cast, nothing to stop");
    Spell bolt;
    bot.generic = &bolt;
    check(ScStopsForHazard(&bot), "M6: mid-cast in the slam's circle, the cast stops");
    bot.x = -10.0f;
    check(!ScStopsForHazard(&bot), "M6: mid-cast clear of every keep-out, it goes on");
    bolt.state = SPELL_STATE_DELAYED;
    bot.x = 4.0f;
    check(!ScStopsForHazard(&bot), "M6: a bolt in flight is the trigger's to stop");
    bot.generic = nullptr;
    Clear();

    // R1 and R5: untouchable targets.
    Creature* corborus = Spawn(NPC_CORBORUS, 0.0f, 0.0f, 0.0f);
    check(!ScUntouchable(corborus), "R1: Corborus on the ground is a target");
    corborus->flags = UNIT_FLAG_NOT_SELECTABLE;
    check(ScUntouchable(corborus), "R1: not selectable, he is submerged");
    corborus->flags = 0;
    corborus->auras.insert(SPELL_CORBORUS_SUBMERGE);
    check(ScUntouchable(corborus), "R1: so with Submerge on him");
    Creature* millhouse = Spawn(NPC_MILLHOUSE, 0.0f, 0.0f, 0.0f);
    check(!ScUntouchable(millhouse), "R5: Millhouse without Blur or Tigule's is a target");
    millhouse->auras.insert(SPELL_MILLHOUSE_BLUR);
    check(ScUntouchable(millhouse), "R5: under Blur he is not");
    millhouse->auras = {SPELL_MILLHOUSE_BLEND};
    check(ScUntouchable(millhouse), "R5: nor under Tigule's");
    check(!ScUntouchable(Spawn(NPC_OZRUK, 0.0f, 0.0f, 0.0f)), "R5: any other unit is untouched by the rule");

    // Review r1 (M8): each boss's hazard creatures are left out of the target list only while its encounter runs;
    // submerged Corborus and Millhouse under Blur always.
    instance.data[DATA_SC_CORBORUS] = corborus->GetGUID();
    instance.data[DATA_SC_MILLHOUSE] = millhouse->GetGUID();
    Creature* chargeStalker = Spawn(NPC_CORBORUS_THRASHING_CHARGE, 10.0f, 0.0f, 0.0f);
    Creature* fissure = Spawn(NPC_SLABHIDE_LAVA_FISSURE, 10.0f, 5.0f, 0.0f);
    Creature* spike = Spawn(NPC_BOUNCER_SPIKE, 10.0f, -5.0f, 0.0f);
    CataDungeonStonecoreStrategy strategy(&botAI);
    GuidSet excluded;
    int const searchesBefore = gridSearches;
    strategy.AppendTargetExclusions(excluded, TargetValueExclusionType::ANY);
    check(gridSearches == searchesBefore, "M8: no encounter running, no world scan");
    check(excluded.count(corborus->GetGUID()) && excluded.count(millhouse->GetGUID()) && excluded.size() == 2,
          "R1 and R5: submerged Corborus and Millhouse under Tigule's");
    running.insert(DATA_SC_CORBORUS);
    excluded.clear();
    strategy.AppendTargetExclusions(excluded, TargetValueExclusionType::ANY);
    check(excluded.count(chargeStalker->GetGUID()) && !excluded.count(fissure->GetGUID()) &&
              !excluded.count(spike->GetGUID()),
          "M8: during Corborus his stalker, not Slabhide's fissure or Ozruk's spike");
    running = {DATA_SC_SLABHIDE, DATA_SC_OZRUK};
    excluded.clear();
    strategy.AppendTargetExclusions(excluded, TargetValueExclusionType::ANY);
    check(excluded.count(fissure->GetGUID()) && excluded.count(spike->GetGUID()) &&
              !excluded.count(chargeStalker->GetGUID()),
          "M8: their own hazard creatures during Slabhide and Ozruk");
    bot.map = 0;
    excluded.clear();
    strategy.AppendTargetExclusions(excluded, TargetValueExclusionType::ANY);
    check(excluded.empty(), "nothing left out off the Stonecore");
    bot.map = STONECORE_MAP_ID;
    Clear();

    std::cout << "stonecore world: ok\n";
    return 0;
}
