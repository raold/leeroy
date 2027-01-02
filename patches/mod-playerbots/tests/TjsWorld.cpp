// Patch 0097 (review r1, I4): Temple of the Jade Serpent's hazard scans, steps, climb out of the pool, targets, Touch
// of Nothingness's dispel, target exclusions and forced-target multiplier come from the applied module. The creatures,
// the instance, the floor, the clock, the group and the spell tables are game boundaries.
// Patch 0132: the same for Sha Residue outside Mari's fight, where a group rests.
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <functional>
#include <initializer_list>
#include <iostream>
#include <list>
#include <map>
#include <mutex>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

#include "TJSRules.h"

using uint8 = std::uint8_t;
using uint16 = std::uint16_t;
using int16 = std::int16_t;
using uint32 = std::uint32_t;
using uint64 = std::uint64_t;

namespace
{
void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "tjs world regression: " << what << "\n";
    throw std::runtime_error(what);
}

bool same(float a, float b) { return std::fabs(a - b) < 0.01f; }
}  // namespace

struct WorldObject;

// The spell tables: each spell's effect radius, and its range.
constexpr uint8 MAX_SPELL_EFFECTS = 3;
struct SpellEffectInfo
{
    float radius = 0.0f;
    float CalcRadius() const { return radius; }
};
struct SpellInfo
{
    SpellEffectInfo Effects[MAX_SPELL_EFFECTS];
    float range = 0.0f;
    float GetMaxRange(bool /*positive*/, WorldObject* /*caster*/) const { return range; }
};
std::map<uint32, SpellInfo> spellBook;
struct SpellMgr
{
    SpellInfo const* GetSpellInfo(uint32 id) const
    {
        auto const found = spellBook.find(id);
        return found == spellBook.end() ? nullptr : &found->second;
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
    Position() = default;
    Position(float px, float py, float pz, float po = 0.0f) : x(px), y(py), z(pz), o(po) {}
    float GetPositionX() const { return x; }
    float GetPositionY() const { return y; }
    float GetPositionZ() const { return z; }
    float GetOrientation() const { return o; }
    void Relocate(float px, float py, float pz)
    {
        x = px;
        y = py;
        z = pz;
    }
};

float Between(Position const& a, Position const& b)
{
    return std::sqrt((a.x - b.x) * (a.x - b.x) + (a.y - b.y) * (a.y - b.y) + (a.z - b.z) * (a.z - b.z));
}

struct ObjectGuid
{
    uint32 entry = 0;
    uint32 counter = 0;
    uint32 GetEntry() const { return entry; }
    uint32 GetCounter() const { return counter; }
    bool operator<(ObjectGuid const& other) const { return counter < other.counter; }
};

// The log, each line as its format with the values after it.
std::vector<std::string> logged;
template <class... Args>
void Log(char const* format, Args const&... args)
{
    std::ostringstream line;
    line << format;
    ((line << " | " << args), ...);
    logged.push_back(line.str());
}
#define LOG_INFO(filter, format, ...) Log(format, __VA_ARGS__)

// The clock, in ms.
uint32 now = 1000;
uint32 getMSTime() { return now; }
uint32 GetMSTimeDiffToNow(uint32 then) { return now - then; }

// The floor: the walkway's where `dry` says so, the wading pool's elsewhere.
constexpr float WALKWAY_FLOOR = 174.70f;
constexpr float POOL_FLOOR = 174.17f;
std::function<bool(float, float)> dry;
struct Map
{
    float GetHeight(uint32 /*phaseMask*/, float px, float py, float /*pz*/) const
    {
        return dry(px, py) ? WALKWAY_FLOOR : POOL_FLOOR;
    }
};
Map theMap;

struct Creature;
struct Player;
std::vector<Creature*> world;  // the creatures on the map

struct WorldObject : Position
{
    uint32 entry = 0;
    uint32 counter = 0;
    virtual ~WorldObject() = default;
    ObjectGuid GetGUID() const { return {entry, counter}; }
    float GetExactDist(WorldObject const* other) const { return Between(*this, *other); }
    void GetCreatureListWithEntryInGrid(std::list<Creature*>& found, uint32 wanted, float range) const;
    Creature* FindNearestCreature(uint32 wanted, float range) const;
};

struct Spell
{
};
struct Aura
{
    uint8 stacks = 1;
    uint8 GetStackAmount() const { return stacks; }
};
enum UnitFlags : uint32
{
    UNIT_FLAG_NON_ATTACKABLE = 0x00000002,
    UNIT_FLAG_NOT_SELECTABLE = 0x02000000,
};

struct Unit : WorldObject
{
    bool alive = true;
    bool friendly = false;
    bool inSight = true;  // whether the bot sees it
    bool moving = false;  // a spline under way
    float size = 1.5f;    // a player's
    float reach = 1.5f;
    uint32 flags = 0;
    uint32 casting = 0;  // the spell it casts, 0 for none
    Spell cast;
    std::map<uint32, Aura> auras;
    bool IsAlive() const { return alive; }
    bool isMoving() const { return moving; }
    bool IsFriendlyTo(Unit const* other) const { return other->friendly; }
    bool IsWithinLOSInMap(Unit const* other) const { return other->inSight; }
    // As the core measures it: both sizes count.
    bool IsWithinDistInMap(Unit const* other, float range) const
    {
        return Between(*this, *other) <= range + size + other->size;
    }
    float GetObjectSize() const { return size; }
    float GetCombatReach() const { return reach; }
    bool HasUnitFlag(UnitFlags flag) const { return (flags & flag) != 0; }
    bool HasAura(uint32 spell) const { return auras.count(spell) != 0; }
    Aura* GetAura(uint32 spell)
    {
        auto const found = auras.find(spell);
        return found == auras.end() ? nullptr : &found->second;
    }
    Spell* FindCurrentSpellBySpellId(uint32 spell) { return casting && casting == spell ? &cast : nullptr; }
    virtual Player* ToPlayer() { return nullptr; }
};

struct TempSummon
{
    Unit* summoner = nullptr;
    ObjectGuid GetSummonerGUID() const { return summoner ? summoner->GetGUID() : ObjectGuid(); }
    Unit* GetSummonerUnit() const { return summoner; }
};

struct Creature : Unit
{
    bool summoned = false;
    TempSummon summon;
    uint32 GetEntry() const { return entry; }
    TempSummon* ToTempSummon() { return summoned ? &summon : nullptr; }
};

void WorldObject::GetCreatureListWithEntryInGrid(std::list<Creature*>& found, uint32 wanted, float range) const
{
    for (Creature* creature : world)
        if (creature->entry == wanted && Between(*this, *creature) <= range)
            found.push_back(creature);
}

// As the core's: the nearest living one.
Creature* WorldObject::FindNearestCreature(uint32 wanted, float range) const
{
    Creature* nearest = nullptr;
    for (Creature* creature : world)
        if (creature->entry == wanted && creature->alive && Between(*this, *creature) <= range &&
            (!nearest || Between(*this, *creature) < Between(*this, *nearest)))
            nearest = creature;
    return nearest;
}

struct InstanceScript
{
    std::map<uint32, uint32> data;
    std::map<uint32, ObjectGuid> guids;
    uint32 GetData(uint32 type) const
    {
        auto const found = data.find(type);
        return found == data.end() ? 0 : found->second;
    }
    ObjectGuid GetGuidData(uint32 type) const
    {
        auto const found = guids.find(type);
        return found == guids.end() ? ObjectGuid() : found->second;
    }
};
InstanceScript instance;

struct GroupReference
{
    Player* source = nullptr;
    GroupReference* following = nullptr;
    GroupReference* next() { return following; }
    Player* GetSource() { return source; }
};
struct Group
{
    std::list<GroupReference> refs;
    GroupReference* GetFirstMember() { return refs.empty() ? nullptr : &refs.front(); }
    void Add(Player* member)
    {
        GroupReference* last = refs.empty() ? nullptr : &refs.back();
        refs.push_back({member, nullptr});
        if (last)
            last->following = &refs.back();
    }
};

struct SpellIdValue
{
    uint32 id = 0;
    uint32 Get() const { return id; }
};
struct AiObjectContext
{
    std::map<std::string, uint32> spellIds;  // "spell id" by the spell's name
    SpellIdValue answer;
    template <class T>
    SpellIdValue* GetValue(std::string const& /*name*/, std::string const& qualifier)
    {
        auto const found = spellIds.find(qualifier);
        answer.id = found == spellIds.end() ? 0 : found->second;
        return &answer;
    }
};
struct PlayerbotAI
{
    AiObjectContext context;
    Player* bot = nullptr;
    AiObjectContext* GetAiObjectContext() { return &context; }
    Player* GetBot() { return bot; }
    bool CanCastSpell(std::string const& /*spell*/, Unit* /*target*/) { return true; }
    static bool IsTank(Player const* player);
    static bool IsHeal(Player const* player);
    static bool IsRanged(Player const* player);
};
#define GET_PLAYERBOT_AI(player) ((player)->ai)

struct Player : Unit
{
    uint32 map = TJS_MAP_ID;
    uint32 instanceId = 7;
    bool tank = false;
    bool healer = false;
    bool ranged = false;
    bool inCombat = false;
    Group* group = nullptr;
    PlayerbotAI* ai = nullptr;
    uint32 GetMapId() const { return map; }
    bool IsInCombat() const { return inCombat; }
    uint32 GetInstanceId() const { return instanceId; }
    InstanceScript* GetInstanceScript() const { return &instance; }
    Map* GetMap() const { return &theMap; }
    uint32 GetPhaseMask() const { return 1; }
    Group* GetGroup() const { return group; }
    Player* ToPlayer() override { return this; }
};
bool PlayerbotAI::IsTank(Player const* player) { return player->tank; }
bool PlayerbotAI::IsHeal(Player const* player) { return player->healer; }
bool PlayerbotAI::IsRanged(Player const* player) { return player->ranged; }

std::set<uint32> running;        // the encounters in progress
std::vector<Position> residues;  // Sha Residue's dynamic objects

namespace EncounterHelpers
{
bool IsBossInProgress(WorldObject* /*object*/, uint32 /*mapId*/, uint32 bossId) { return running.count(bossId) != 0; }
std::vector<Position> GetDynamicObjectPositions(Player* bot, float range, uint32 spellId)
{
    std::vector<Position> found;
    if (spellId == SPELL_SHA_RESIDUE)
        for (Position const& residue : residues)
            if (Between(*bot, residue) <= range)
                found.push_back(residue);
    return found;
}
}  // namespace EncounterHelpers

namespace ObjectAccessor
{
Creature* GetCreature(WorldObject const& /*from*/, ObjectGuid guid)
{
    for (Creature* creature : world)
        if (guid.counter && creature->counter == guid.counter)
            return creature;
    return nullptr;
}
}  // namespace ObjectAccessor

#include "TjsHazardTag.inc"
;
#include "TjsHazardsStruct.inc"
;
Creature* TjsBoss(Player* bot, uint32 boss);
bool TjsWashAwayUp(Creature* mari);
TjsHazards TjsLiveHazards(Player* bot);
bool TjsClearOf(TjsHazards const& hazards, TjsRules::Point spot);
bool TjsPoolUnder(Player* bot, float x, float y, float& ground);
bool TjsWalkwaySpot(Player* bot, Position& to);

#include "TjsTriggerConstants.inc"
#include "TjsPointOfPosition.inc"
#include "TjsSpellRadius.inc"
#include "TjsSummonerEntry.inc"
#include "TjsAttackable.inc"
#include "TjsRanked.inc"
#include "TjsSeenVolley.inc"
;
std::mutex volleyMutex;
std::unordered_map<uint32, SeenVolley> seenVolleys;
std::mutex residueMutex;
std::unordered_map<uint32, std::vector<TjsRules::PoolVisit>> residueVisits;
#include "TjsCurrentVolley.inc"
#include "TjsVolleyHazards.inc"
#include "TjsResidueHazards.inc"
#include "TjsFireHazards.inc"
#include "TjsTrialTarget.inc"
#include "TjsRoleOf.inc"
#include "TjsMagicDispel.inc"
#include "TjsBoss.inc"
#include "TjsWashAwayUp.inc"
#include "TjsInHydrolance.inc"
#include "TjsInShaResidue.inc"
#include "TjsWalksIntoResidue.inc"
#include "TjsBesideResidue.inc"
#include "TjsNoteResidue.inc"
#include "TjsInJadeFire.inc"
#include "TjsLiveHazards.inc"
#include "TjsClearOf.inc"
#include "TjsStepSpots.inc"
#include "TjsPoolUnder.inc"
#include "TjsWalkwaySpot.inc"
#include "TjsWashAwayHolds.inc"
#include "TjsForcedTarget.inc"
#include "TjsTouchToDispel.inc"

class TjsHazardTrigger
{
public:
    explicit TjsHazardTrigger(Player* player) : bot(player) {}
    bool IsActive();

private:
    Player* bot;
};
#include "TjsHazardTriggerActive.inc"

// The climb out of the pool, with the spots it walks to.
struct Event
{
};
uint32 const SPOT_KEPT_MS = 2000;
class TjsLeavePoolAction
{
public:
    explicit TjsLeavePoolAction(Player* player) : bot(player) {}
    bool Execute(Event event);
    std::vector<Position> walked;

private:
    bool MovePathed(Position const& to)
    {
        walked.push_back(to);
        return true;
    }
    Player* bot;
    Position _spot;
    bool _held = false;
    uint32 _climbed = 0;
};
#include "TjsLeavePoolExecute.inc"

// The actions the forced-target multiplier weighs.
class Action
{
public:
    virtual ~Action() = default;
};
class DpsAssistAction : public Action
{
};
class TankAssistAction : public Action
{
};
class DpsAoeAction : public Action
{
};
class FollowAction : public Action
{
};
// The walks a resting bot sets out on (patch 0132): to loot, and dungeon-clear's own.
class MoveToLootAction : public Action
{
};
class DungeonClearWalk : public Action
{
};
class TjsForcedTargetMultiplier
{
public:
    explicit TjsForcedTargetMultiplier(Player* player) : bot(player) {}
    float GetValue(Action* action);

private:
    Player* bot;
};
#include "TjsForcedTargetMultiplier.inc"

using GuidSet = std::set<ObjectGuid>;
enum class TargetValueExclusionType : uint8
{
    Attack
};
float const EXCLUSION_RANGE = 100.0f;
class MopDungeonTjsStrategy
{
public:
    explicit MopDungeonTjsStrategy(PlayerbotAI* ai) : botAI(ai) {}
    void AppendTargetExclusions(GuidSet& exclusions, TargetValueExclusionType type);
    bool EndsRest();
    bool RefusesWalkTo(Action const& walk, float x, float y, float z);

private:
    PlayerbotAI* botAI;
};
#include "TjsTargetExclusions.inc"
#include "TjsEndsRest.inc"
#include "TjsRefusesWalkTo.inc"

namespace
{
// Mari's spawn and combat reach (mod-leeroy's TjsPolicy::MariReach), and the ten Hydrolance triggers around the lower
// pool (pandaria's world data).
constexpr TjsRules::Point MARI{1047.01f, -2560.26f, 174.24f};
constexpr float MARI_REACH = 16.5f;
std::vector<TjsRules::Point> const TRIGGERS = {
    {1050.25f, -2536.33f, 170.292f}, {1040.67f, -2536.93f, 170.292f}, {1045.61f, -2535.87f, 170.292f},
    {1070.37f, -2553.73f, 170.292f}, {1068.62f, -2549.29f, 170.292f}, {1054.23f, -2537.28f, 170.292f},
    {1058.21f, -2538.86f, 170.292f}, {1062.45f, -2541.35f, 170.292f}, {1065.88f, -2545.26f, 170.292f},
    {1051.66f, -2545.79f, 170.274f}};
// A player in reach of Mari stands on a ring her reach and its own, less a yard, from her.
constexpr float MELEE_RING = MARI_REACH + 1.5f - 1.0f;
constexpr uint32 DISPEL_MAGIC = 527;  // a priest's, 30 yd
constexpr uint32 CLEANSE = 4987;      // a paladin's, 40 yd

std::list<Creature> spawned;
uint32 lastCounter = 100;

Creature* Spawn(uint32 entry, Position const& at, Unit* summoner = nullptr)
{
    spawned.emplace_back();
    Creature* creature = &spawned.back();
    creature->entry = entry;
    creature->counter = ++lastCounter;
    creature->Relocate(at.x, at.y, at.z);
    creature->o = at.o;
    creature->summoned = summoner != nullptr;
    creature->summon.summoner = summoner;
    world.push_back(creature);
    return creature;
}

void Reset()
{
    world.clear();
    running.clear();
    residues.clear();
    instance = InstanceScript();
    seenVolleys.clear();
    residueVisits.clear();
    logged.clear();
    dry = [](float, float) { return true; };
    now = 1000;
}

Creature* SpawnMari(float facing)
{
    Creature* mari = Spawn(NPC_WISE_MARI, Position(MARI.x, MARI.y, MARI.z, facing));
    mari->reach = MARI_REACH;
    running.insert(TJS_BOSS_MARI);
    instance.guids[TJS_BOSS_MARI] = mari->GetGUID();
    return mari;
}

Player Bot(Position const& at)
{
    Player bot;
    bot.Relocate(at.x, at.y, at.z);
    return bot;
}

// A spot `along` Mari's facing, at her height.
Position Along(float facing, float along)
{
    return Position(MARI.x + std::cos(facing) * along, MARI.y + std::sin(facing) * along, MARI.z);
}

// The spot on the ring in reach of Mari, `turn` from straight behind her, on the walkway.
Position RingSpot(float facing, float turn)
{
    float const bearing = facing + TjsRules::HALF_TURN + turn;
    return Position(MARI.x + std::cos(bearing) * MELEE_RING, MARI.y + std::sin(bearing) * MELEE_RING, WALKWAY_FLOOR);
}

float FromMari(float px, float py) { return std::hypot(px - MARI.x, py - MARI.y); }

bool SameSpot(Position const& a, Position const& b) { return same(a.x, b.x) && same(a.y, b.y); }

// Patch 0132. The pool a Corrupt Living Water (59873) leaves on the way to Mari: no encounter runs, and the group rests
// right there.
constexpr float REST_FLOOR = 180.6f;
Position const DIED_AT(1000.0f, -2515.0f, REST_FLOOR);

// A bot `away` yd east of where the water died, in the strategy's hands.
struct Resting
{
    Player bot;
    PlayerbotAI ai;
    MopDungeonTjsStrategy strategy{&ai};
    TjsHazardTrigger trigger{&bot};
    explicit Resting(float away, uint32 counter = 11)
    {
        ai.bot = &bot;
        bot.counter = counter;
        Stand(away);
    }
    void Stand(float away) { bot.Relocate(DIED_AT.x + away, DIED_AT.y, DIED_AT.z); }
    bool Refused(float away) { return Refused(DungeonClearWalk(), away); }
    bool Refused(Action const& walk, float away)
    {
        return strategy.RefusesWalkTo(walk, DIED_AT.x + away, DIED_AT.y, DIED_AT.z);
    }
};

void APoolOutsideMarisFightIsOneToo()
{
    residues.push_back(DIED_AT);
    Resting in(3.0f);
    check(TjsInShaResidue(&in.bot), "R3: a pool lies where a water died before Mari's fight");
    check(in.trigger.IsActive(), "R3: and the bot is told to leave it");
    TjsHazards const hazards = TjsLiveHazards(&in.bot);
    bool clear = false;
    for (Position const& step : TjsStepSpots(&in.bot, hazards))
        clear |= TjsClearOf(hazards, {step.x, step.y, step.z});
    check(hazards.zones.size() == 1 && clear, "R3: a step out of it is there");
    Resting out(7.2f);
    check(!TjsInShaResidue(&out.bot) && !out.trigger.IsActive(), "R3: 7.2 yd away nothing holds the bot");
}

void ARestInAPoolEnds()
{
    residues.push_back(DIED_AT);
    Resting in(3.0f);
    check(in.strategy.EndsRest(), "a bot that drinks in a pool stops");
}

void ARestElsewhereGoesOn()
{
    residues.push_back(DIED_AT);
    Resting out(8.0f);
    check(!out.strategy.EndsRest(), "a bot that drinks beside a pool drinks on");
    residues.clear();
    Resting in(3.0f);
    check(!in.strategy.EndsRest(), "and so does one where the pool has gone");
}

void AWalkIntoAPoolIsRefused()
{
    residues.push_back(DIED_AT);
    Resting out(12.0f);
    check(out.Refused(0.0f), "to the corpse in its middle");
    check(out.Refused(-6.5f), "to a place on its far side, still within it");
}

// The tank leads: refused a step, dungeon-clear would call it stuck, and refused a pull, leave the foe alone. It waits
// beside the pool instead (TjsPositionMultiplier).
void TheTanksOwnWayStaysOpen()
{
    residues.push_back(DIED_AT);
    Resting tank(12.0f);
    tank.bot.tank = true;
    check(!tank.Refused(0.0f), "its way on and its way to a foe");
    check(tank.Refused(MoveToLootAction(), 0.0f), "but not to the loot in the middle");
    check(tank.Refused(FollowAction(), 0.0f), "nor to the place beside a leader");
}

void ATankBesideAPoolIsSeen()
{
    residues.push_back(DIED_AT);
    Resting tank(8.0f);
    check(TjsBesideResidue(&tank.bot), "a yard from it");
    tank.Stand(11.9f);
    check(TjsBesideResidue(&tank.bot), "just under 5 yd from it");
    tank.Stand(12.1f);
    check(!TjsBesideResidue(&tank.bot), "farther away nothing waits");
    tank.Stand(8.0f);
    residues.clear();
    check(!TjsBesideResidue(&tank.bot), "nor once it has gone");
}

// The scan for a step reaches 30 yd; a walk may be longer.
void ALongWalkIntoAPoolIsRefusedToo()
{
    residues.push_back(DIED_AT);
    Resting out(45.0f);
    check(out.Refused(1.0f), "from 45 yd away");
}

void OtherWalksStayOpen()
{
    residues.push_back(DIED_AT);
    Resting out(12.0f);
    check(!out.Refused(7.2f), "a walk that ends beside the pool");
    check(!out.Refused(-20.0f), "one across it: only the end counts");
    Resting in(3.0f);
    check(!in.Refused(5.0f), "a step inside the pool: the bot's own way out may be one");
    residues.clear();
    check(!out.Refused(0.0f), "the corpse once the pool has gone");
}

void NothingHoldsOutsideTheTemple()
{
    residues.push_back(DIED_AT);
    Resting in(3.0f);
    in.bot.map = 0;
    check(!in.trigger.IsActive() && !in.strategy.EndsRest(), "no step and no rest ended on another map");
    Resting out(12.0f);
    out.bot.map = 0;
    check(!out.Refused(0.0f), "and no walk refused");
    check(logged.empty(), "and nothing said");
}

// What a run's receipt counts: how often each bot goes into each pool while it lies there.
void EachWayIntoAPoolIsCounted()
{
    residues.push_back(DIED_AT);
    Resting one(12.0f);
    one.trigger.IsActive();
    check(logged.empty(), "outside: nothing");
    one.Stand(3.0f);
    one.trigger.IsActive();
    one.trigger.IsActive();
    check(logged.size() == 1, "one line as it goes in, none while it stays");
    check(logged[0].find("tjs_pool_entered bot={} x={:.1f} y={:.1f} times={} combat={} | 11 | 1000 | -2515 | 1 | 0") == 0,
          "with the bot, the pool and the count");
    one.Stand(8.0f);
    one.trigger.IsActive();
    one.Stand(6.0f);
    one.bot.inCombat = true;
    one.trigger.IsActive();
    check(logged.size() == 2 && logged[1].find("| 11 | 1000 | -2515 | 2 | 1") != std::string::npos,
          "its second way in, this one in a fight");

    Resting other(3.0f, 12);
    other.trigger.IsActive();
    check(logged.size() == 3 && logged[2].find("| 12 | 1000 | -2515 | 1 | 0") != std::string::npos,
          "another bot has its own count");
}

void EachPoolHasItsOwnCount()
{
    residues.push_back(DIED_AT);
    residues.push_back(Position(DIED_AT.x + 20.0f, DIED_AT.y, DIED_AT.z));
    Resting one(3.0f);
    one.trigger.IsActive();
    one.Stand(17.0f);
    one.trigger.IsActive();
    check(logged.size() == 2 && logged[1].find("| 11 | 1020 | -2515 | 1 | 0") != std::string::npos,
          "the next pool starts at one");
    // The first has gone; a new one lies where it lay.
    residues.erase(residues.begin());
    one.trigger.IsActive();
    residues.push_back(DIED_AT);
    one.Stand(3.0f);
    one.trigger.IsActive();
    check(logged.size() == 3 && logged[2].find("| 11 | 1000 | -2515 | 1 | 0") != std::string::npos,
          "and so does a new one in an old place");
}

void ADeadBotIsLeftAlone()
{
    residues.push_back(DIED_AT);
    Resting in(3.0f);
    in.bot.alive = false;
    check(!in.trigger.IsActive() && logged.empty(), "no step and no line for the dead");
    Resting out(12.0f);
    out.bot.alive = false;
    check(!out.Refused(0.0f), "and a ghost walks where it wants");
}

// Each on its own, so that a run names everything that fails.
int RestPools()
{
    int failed = 0;
    for (void (*test)() : {
             &APoolOutsideMarisFightIsOneToo,
             &ARestInAPoolEnds,
             &ARestElsewhereGoesOn,
             &AWalkIntoAPoolIsRefused,
             &TheTanksOwnWayStaysOpen,
             &ATankBesideAPoolIsSeen,
             &ALongWalkIntoAPoolIsRefusedToo,
             &OtherWalksStayOpen,
             &NothingHoldsOutsideTheTemple,
             &EachWayIntoAPoolIsCounted,
             &EachPoolHasItsOwnCount,
             &ADeadBotIsLeftAlone,
         })
    {
        Reset();
        try
        {
            test();
        }
        catch (std::runtime_error const&)
        {
            ++failed;
        }
    }
    return failed;
}
}  // namespace

int main()
{
    spellBook[SPELL_HYDROLANCE_SIDE].Effects[0].radius = 5.0f;
    spellBook[SPELL_HYDROLANCE_BOTTOM].Effects[0].radius = 8.0f;
    spellBook[SPELL_HYDROLANCE_PULSE_DAMAGE].Effects[0].radius = 3.5f;
    spellBook[SPELL_SHA_RESIDUE].Effects[0].radius = 5.0f;
    spellBook[SPELL_JADE_FIRE_PULSE].Effects[0].radius = 3.5f;
    spellBook[DISPEL_MAGIC].range = 30.0f;
    spellBook[CLEANSE].range = 40.0f;

    // C1: the pulse lands from Mari's combat reach out, where the core's GetNearPoint2D puts each tick.
    Reset();
    Creature* mari = SpawnMari(TjsRules::FACING_LEFT);
    mari->casting = SPELL_HYDROLANCE_VISUAL;
    instance.data[TJS_DATA_HYDRO_PHASE] = 2;
    Player bot = Bot(Along(TjsRules::FACING_LEFT, 25.0f));
    check(TjsInHydrolance(&bot), "C1: 25 yd along the Left facing, past her reach, is in the pulse");
    bot = Bot(Along(TjsRules::FACING_LEFT, 8.0f));
    check(!TjsInHydrolance(&bot), "C1: 8 yd along it, inside her reach, is clear");

    // M2: the volley is the one DATA_HYDRO_PHASE names, whichever way Mari faces; without it, her facing's.
    Reset();
    mari = SpawnMari(TjsRules::FACING_RIGHT);
    mari->casting = SPELL_HYDROLANCE_VISUAL;
    instance.data[TJS_DATA_HYDRO_PHASE] = 2;
    TjsRules::Point const leftSpot = TjsRules::HYDROLANCE_LEFT[2];
    bot = Bot(Position(leftSpot.x, leftSpot.y, leftSpot.z));
    check(TjsInHydrolance(&bot), "M2: phase 2 names Left: its spots hold while she still faces Right");
    instance.data.erase(TJS_DATA_HYDRO_PHASE);
    check(!TjsInHydrolance(&bot), "M2: no phase: her facing names Right, whose zones miss the Left spot");

    // I1: the side hits land 250 ms after the pulse drops: the volley seen coming holds 750 ms after it was last seen,
    // though the instance has moved on to the next one.
    Reset();
    mari = SpawnMari(TjsRules::FACING_LEFT);
    instance.data[TJS_DATA_HYDRO_PHASE] = 2;
    mari->auras[SPELL_HYDROLANCE_PULSE] = Aura();
    now = 1200;
    check(TjsInHydrolance(&bot), "I1: the pulse is on: the Left spots hold");
    mari->auras.erase(SPELL_HYDROLANCE_PULSE);
    instance.data[TJS_DATA_HYDRO_PHASE] = 3;
    mari->o = TjsRules::FACING_RIGHT;
    now = 1900;
    check(TjsInHydrolance(&bot), "I1: 700 ms after the pulse dropped, its Left spots still hold");
    now = 1951;
    check(!TjsInHydrolance(&bot), "I1: 751 ms after, they are released");

    // The tags line up with the zones: each Bottom trigger's, in turn, then the pulse's.
    Reset();
    mari = SpawnMari(TjsRules::FACING_BOTTOM);
    mari->casting = SPELL_HYDROLANCE_VISUAL;
    instance.data[TJS_DATA_HYDRO_PHASE] = 1;
    std::vector<Creature*> triggers;
    for (TjsRules::Point const& at : TRIGGERS)
        triggers.push_back(Spawn(NPC_HYDROLANCE_TRIGGER, Position(at.x, at.y, at.z)));
    bot = Bot(Position(MARI.x + 40.0f, MARI.y, MARI.z));
    TjsHazards const bottom = TjsLiveHazards(&bot);
    check(bottom.zones.size() == TRIGGERS.size() + TjsRules::PULSE_TICKS &&
              bottom.zoneTags.size() == bottom.zones.size(),
          "Bottom: a zone and a tag for each trigger and each pulse tick");
    for (std::size_t i = 0; i < TRIGGERS.size(); ++i)
        check(bottom.zoneTags[i].source == SPELL_HYDROLANCE_BOTTOM && bottom.zoneTags[i].guid == triggers[i]->counter &&
                  same(bottom.zones[i].at.x, TRIGGERS[i].x) && same(bottom.zones[i].keepOut, 9.0f),
              "Bottom: each trigger's zone carries its own tag");
    check(bottom.zoneTags.back().source == SPELL_HYDROLANCE_PULSE_DAMAGE && bottom.zoneTags.back().guid == 0,
          "Bottom: the pulse's tags come last");

    // I2: Sha Residue's dynamic object reaches the bot's size farther: 5 yd, a player's 1.5 and half a yard.
    Reset();
    SpawnMari(TjsRules::FACING_LEFT);
    residues.push_back(Position(1000.0f, -2500.0f, WALKWAY_FLOOR));
    bot = Bot(Position(1006.2f, -2500.0f, WALKWAY_FLOOR));
    check(TjsInShaResidue(&bot), "I2: 6.2 yd from a pool, a player is inside its reach");
    bot = Bot(Position(1007.2f, -2500.0f, WALKWAY_FLOOR));
    check(!TjsInShaResidue(&bot), "I2: 7.2 yd away, it is clear");

    // TjsStepSpots: straight away from the nearest keep-out the bot stands in first, ring by ring, 8 bearings each.
    TjsHazards hand;
    hand.zones = {{{0.0f, 0.0f, 0.0f}, 10.0f}, {{6.0f, 0.0f, 0.0f}, 10.0f}};
    bot = Bot(Position(4.0f, 0.0f, 0.0f));
    std::vector<Position> steps = TjsStepSpots(&bot, hand);
    check(steps.size() == 40, "steps: 5 rings of 8 bearings");
    check(SameSpot(steps[0], Position(0.0f, 0.0f, 0.0f)) && SameSpot(steps[8], Position(-3.0f, 0.0f, 0.0f)),
          "steps: straight away from the nearer keep-out, 4 then 7 yd");
    // Out of a wave's path: square off the way it runs, on the bot's own side.
    hand = TjsHazards();
    hand.waves = {{{0.0f, 0.0f, 0.0f}, 0.0f}};
    bot = Bot(Position(30.0f, 2.0f, 0.0f));
    steps = TjsStepSpots(&bot, hand);
    check(SameSpot(steps[0], Position(30.0f, 6.0f, 0.0f)), "steps: off a wave's path on the bot's left");
    bot = Bot(Position(30.0f, -2.0f, 0.0f));
    steps = TjsStepSpots(&bot, hand);
    check(SameSpot(steps[0], Position(30.0f, -6.0f, 0.0f)), "steps: and on its right");
    bot.map = 0;
    check(TjsStepSpots(&bot, hand).empty(), "steps: none outside the Temple");
    bot.map = TJS_MAP_ID;
    bot.alive = false;
    check(TjsStepSpots(&bot, hand).empty(), "steps: none for the dead");

    // I3: out of the pool, a dry spot in reach of Mari first, straight behind her, then round to her front.
    float const facing = TjsRules::FACING_BOTTOM;
    Reset();
    mari = SpawnMari(facing);
    dry = [](float px, float py) { return FromMari(px, py) >= 16.0f; };
    bot = Bot(Position(MARI.x + 10.0f, MARI.y, POOL_FLOOR));
    Position to;
    check(TjsWalkwaySpot(&bot, to) && SameSpot(to, RingSpot(facing, 0.0f)) && same(to.z, WALKWAY_FLOOR),
          "I3: straight behind her, in her reach, on the walkway's floor");
    dry = [facing](float px, float py)
    {
        float const bearing = std::atan2(py - MARI.y, px - MARI.x);
        return FromMari(px, py) >= 16.0f &&
               TjsRules::AngleBetween(bearing, facing + TjsRules::HALF_TURN) >= TjsRules::HALF_TURN / 4;
    };
    check(TjsWalkwaySpot(&bot, to) && SameSpot(to, RingSpot(facing, TjsRules::HALF_TURN / 3)),
          "I3: 30 degrees either side of behind her wet: 60 degrees round, the left first");
    dry = [](float px, float py) { return FromMari(px, py) >= 16.0f; };
    residues.push_back(RingSpot(facing, 0.0f));
    check(TjsWalkwaySpot(&bot, to) && SameSpot(to, RingSpot(facing, TjsRules::HALF_TURN / 6)),
          "I3: a Sha Residue pool behind her: the next spot round that is clear");
    residues.clear();
    // No dry spot in her reach: the nearest about the bot, away from her first, then anywhere round it.
    bot = Bot(Position(MARI.x + 20.0f, MARI.y, POOL_FLOOR));
    dry = [](float px, float py) { return FromMari(px, py) >= 29.5f; };
    check(TjsWalkwaySpot(&bot, to) && SameSpot(to, Position(MARI.x + 30.0f, MARI.y, 0.0f)),
          "I3: none in her reach: 10 yd straight away from her");
    dry = [](float px, float py) { return std::hypot(px - (MARI.x + 15.0f), py - MARI.y) <= 1.5f; };
    check(TjsWalkwaySpot(&bot, to) && SameSpot(to, Position(MARI.x + 15.0f, MARI.y, 0.0f)),
          "I3: the only dry floor lies toward her: it is found all the same");
    // No dry spot at all: nothing holds the bot in the pool.
    dry = [](float, float) { return false; };
    mari->auras[SPELL_WASH_AWAY] = Aura();
    check(!TjsWalkwaySpot(&bot, to) && !TjsWashAwayHolds(&bot), "I3: no dry spot: no hold, never frozen in the pool");
    dry = [](float px, float py) { return FromMari(px, py) >= 16.0f; };
    check(TjsWashAwayHolds(&bot), "I3: Wash Away and a dry spot: R4 holds");
    mari->auras.erase(SPELL_WASH_AWAY);
    check(!TjsWashAwayHolds(&bot), "I3: no Wash Away: no hold");

    // M8: Mari turns all through Wash Away; the climb keeps its spot while it stays clear and the bot walks to it, and
    // picks afresh when a pool covers it, when the bot stands short of it (N1) or after a break.
    Reset();
    mari = SpawnMari(facing);
    dry = [](float px, float py) { return FromMari(px, py) >= 16.0f; };
    bot = Bot(Position(MARI.x + 10.0f, MARI.y, POOL_FLOOR));
    TjsLeavePoolAction climb(&bot);
    check(climb.Execute(Event()) && climb.walked.size() == 1 && SameSpot(climb.walked[0], RingSpot(facing, 0.0f)),
          "M8: the climb walks behind her");
    bot.moving = true;
    mari->o = facing + TjsRules::HALF_TURN / 40;
    now += 250;
    check(climb.Execute(Event()) && SameSpot(climb.walked[1], climb.walked[0]), "M8: she turns: it keeps its spot");
    // N1: the climb runs only while the bot is in the pool, and its spot is dry: a bot standing still has stopped short
    // of it, at a partial path's end.
    bot.moving = false;
    now += 250;
    check(climb.Execute(Event()) && SameSpot(climb.walked[2], RingSpot(mari->o, 0.0f)) &&
              !SameSpot(climb.walked[2], climb.walked[0]),
          "N1: it stands in the pool short of its spot: it picks afresh");
    bot.moving = true;
    residues.push_back(climb.walked[2]);
    now += 250;
    check(climb.Execute(Event()) && SameSpot(climb.walked[3], RingSpot(mari->o, TjsRules::HALF_TURN / 6)),
          "M8: a pool on its spot: it picks afresh");
    residues.clear();
    now += 2500;
    check(climb.Execute(Event()) && SameSpot(climb.walked[4], RingSpot(mari->o, 0.0f)),
          "M8: a climb broken off 2.5 s picks afresh");

    // R1 and M1: the water first, then the droplets it split into; a droplet the room spawned is trash.
    Reset();
    SpawnMari(TjsRules::FACING_LEFT);
    Player dps = Bot(Position(MARI.x + 20.0f, MARI.y, MARI.z));
    Creature* water = Spawn(NPC_CORRUPT_LIVING_WATER, Position(MARI.x + 40.0f, MARI.y, MARI.z));
    Creature* split = Spawn(NPC_CORRUPT_DROPLET_SPLIT, Position(MARI.x + 35.0f, MARI.y, MARI.z), water);
    Spawn(NPC_CORRUPT_DROPLET_SPLIT, Position(MARI.x + 22.0f, MARI.y, MARI.z));
    check(TjsForcedTarget(&dps) == water, "R1: the water first");
    Player healer = dps;
    healer.healer = true;
    check(TjsForcedTarget(&healer) == nullptr, "healers get no target from any rule");
    water->alive = false;
    check(TjsForcedTarget(&dps) == split, "M1: then the droplet it split into, not the nearer one the room spawned");
    split->alive = false;
    check(TjsForcedTarget(&dps) == nullptr, "M1: the room's own droplet is no target of the rule");

    // R5 and R6: the suns, then the trial; R6 is the damage dealers', the tank keeps both foes.
    Reset();
    running.insert(TJS_BOSS_LOREWALKER);
    Player ranged = Bot(Position(0.0f, 0.0f, 0.0f));
    ranged.ranged = true;
    Player melee = Bot(Position(0.0f, 0.0f, 0.0f));
    Creature* sun = Spawn(NPC_ZAO_SUN, Position(20.0f, 0.0f, 0.0f));
    Creature* haunting = Spawn(NPC_HAUNTING_SHA, Position(10.0f, 0.0f, 0.0f));
    check(TjsForcedTarget(&ranged) == sun, "R5: ranged on a sun they can select");
    check(TjsForcedTarget(&melee) == haunting, "R5: melee on the Haunting Sha");
    sun->alive = false;
    haunting->alive = false;
    Creature* strife = Spawn(NPC_STRIFE, Position(5.0f, 0.0f, 0.0f));
    strife->auras[SPELL_INTENSITY].stacks = 8;
    Creature* peril = Spawn(NPC_PERIL, Position(8.0f, 0.0f, 0.0f));
    peril->auras[SPELL_INTENSITY].stacks = 2;
    check(TjsForcedTarget(&melee) == peril, "R6: a damage dealer leaves Strife at 8 stacks for Peril");
    Player tank = melee;
    tank.tank = true;
    check(TjsForcedTarget(&tank) == nullptr, "R6: the tank keeps both foes: no forced target");
    peril->auras[SPELL_INTENSITY].stacks = 9;
    check(TjsForcedTarget(&melee) == strife, "R6: and back to Strife once Peril is further ahead");

    // R8: Yu'lon once she can be hit.
    Reset();
    running.insert(TJS_BOSS_LIU);
    Creature* yulon = Spawn(NPC_YU_LON, Position(10.0f, 0.0f, 0.0f));
    yulon->flags = UNIT_FLAG_NON_ATTACKABLE;
    check(TjsForcedTarget(&melee) == nullptr, "R8: Yu'lon out of reach: no target");
    yulon->flags = 0;
    check(TjsForcedTarget(&melee) == yulon, "R8: then everyone on her");
    // ... and the forced-target multiplier holds the stock target choices while she is the target.
    TjsForcedTargetMultiplier holdChoice(&melee);
    DpsAssistAction assist;
    TankAssistAction tankAssist;
    DpsAoeAction aoe;
    FollowAction follow;
    check(holdChoice.GetValue(&assist) == 0.0f && holdChoice.GetValue(&tankAssist) == 0.0f &&
              holdChoice.GetValue(&aoe) == 0.0f,
          "a forced target holds dps assist, tank assist and dps aoe");
    check(holdChoice.GetValue(&follow) == 1.0f, "a forced target leaves other actions alone");
    yulon->alive = false;
    check(holdChoice.GetValue(&assist) == 1.0f, "no forced target: the stock choice runs");

    // R9: under Bounds of Reality, the healer's figment, then the damage dealers', then the tank's.
    Reset();
    Creature* sha = Spawn(NPC_SHA_OF_DOUBT, Position(0.0f, 0.0f, 0.0f));
    running.insert(TJS_BOSS_SHA);
    instance.guids[TJS_BOSS_SHA] = sha->GetGUID();
    sha->auras[SPELL_BOUNDS_OF_REALITY] = Aura();
    Player tankMember = Bot(Position(0.0f, 0.0f, 0.0f));
    tankMember.tank = true;
    Player healerMember = Bot(Position(0.0f, 0.0f, 0.0f));
    healerMember.healer = true;
    Player dpsMember = Bot(Position(0.0f, 0.0f, 0.0f));
    Spawn(NPC_FIGMENT_OF_DOUBT, Position(5.0f, 0.0f, 0.0f), &tankMember);
    Creature* dpsFigment = Spawn(NPC_FIGMENT_OF_DOUBT, Position(10.0f, 0.0f, 0.0f), &dpsMember);
    Creature* healerFigment = Spawn(NPC_FIGMENT_OF_DOUBT, Position(15.0f, 0.0f, 0.0f), &healerMember);
    check(TjsForcedTarget(&melee) == healerFigment, "R9: the healer's figment first, though the farthest");
    healerFigment->alive = false;
    check(TjsForcedTarget(&melee) == dpsFigment, "R9: then the damage dealers'");
    sha->auras.erase(SPELL_BOUNDS_OF_REALITY);
    check(TjsForcedTarget(&melee) == nullptr, "R9: no Bounds of Reality: no figment target");

    // R10 and M6: a healer takes Touch of Nothingness off a member within its dispel's own range, in sight.
    PlayerbotAI priestAI;
    Player priest = Bot(Position(0.0f, 0.0f, 0.0f));
    priest.healer = true;
    priest.ai = &priestAI;
    priestAI.bot = &priest;
    priestAI.context.spellIds["dispel magic"] = DISPEL_MAGIC;
    Player beyond = Bot(Position(35.0f, 0.0f, 0.0f));
    beyond.auras[SPELL_TOUCH_OF_NOTHINGNESS] = Aura();
    Player hidden = Bot(Position(25.0f, 0.0f, 0.0f));
    hidden.auras[SPELL_TOUCH_OF_NOTHINGNESS] = Aura();
    hidden.inSight = false;
    Player reachable = Bot(Position(28.0f, 0.0f, 0.0f));
    reachable.auras[SPELL_TOUCH_OF_NOTHINGNESS] = Aura();
    Group group;
    group.Add(&beyond);
    group.Add(&hidden);
    group.Add(&reachable);
    priest.group = &group;
    std::string spell;
    check(TjsTouchToDispel(&priest, spell) == &reachable && spell == "dispel magic",
          "M6: Dispel Magic's 30 yd and sight: past 30 yd and out of sight are passed over");
    priestAI.context.spellIds.clear();
    priestAI.context.spellIds["cleanse"] = CLEANSE;
    check(TjsTouchToDispel(&priest, spell) == &beyond && spell == "cleanse", "M6: Cleanse's 40 yd reaches farther");
    priestAI.context.spellIds.clear();
    check(TjsTouchToDispel(&priest, spell) == nullptr, "R10: a healer without a magic dispel leaves it");
    priestAI.context.spellIds["dispel magic"] = DISPEL_MAGIC;
    priest.healer = false;
    check(TjsTouchToDispel(&priest, spell) == nullptr, "R10: only a healer takes it off");
    priest.healer = true;
    running.clear();
    check(TjsTouchToDispel(&priest, spell) == nullptr, "R10: only while the Sha's encounter runs");

    // The exclusions: mod-leeroy's hostile triggers within 100 yd, and the Sha while Bounds of Reality is on him.
    Reset();
    PlayerbotAI lookerAI;
    Player looker = Bot(Position(0.0f, 0.0f, 0.0f));
    lookerAI.bot = &looker;
    std::vector<Creature*> hostile = {Spawn(NPC_HYDROLANCE_TRIGGER, Position(10.0f, 0.0f, 0.0f)),
                                      Spawn(NPC_ZAO_SUN_TRIGGER, Position(20.0f, 0.0f, 0.0f)),
                                      Spawn(NPC_DRAGON_WAVE, Position(30.0f, 0.0f, 0.0f)),
                                      Spawn(NPC_JADE_FIRE, Position(40.0f, 0.0f, 0.0f))};
    Creature* distant = Spawn(NPC_HYDROLANCE_TRIGGER, Position(150.0f, 0.0f, 0.0f));
    sha = Spawn(NPC_SHA_OF_DOUBT, Position(50.0f, 0.0f, 0.0f));
    sha->auras[SPELL_BOUNDS_OF_REALITY] = Aura();
    MopDungeonTjsStrategy strategy(&lookerAI);
    GuidSet excluded;
    strategy.AppendTargetExclusions(excluded, TargetValueExclusionType::Attack);
    for (Creature* trigger : hostile)
        check(excluded.count(trigger->GetGUID()) == 1, "exclusions: every hostile trigger within 100 yd");
    check(excluded.count(distant->GetGUID()) == 0, "exclusions: none past 100 yd");
    check(excluded.count(sha->GetGUID()) == 1, "R9: the Sha under Bounds of Reality");
    sha->auras.erase(SPELL_BOUNDS_OF_REALITY);
    excluded.clear();
    strategy.AppendTargetExclusions(excluded, TargetValueExclusionType::Attack);
    check(excluded.count(sha->GetGUID()) == 0 && excluded.size() == hostile.size(),
          "R9: the Sha without it is a target again");
    looker.map = 0;
    excluded.clear();
    strategy.AppendTargetExclusions(excluded, TargetValueExclusionType::Attack);
    check(excluded.empty(), "exclusions: none outside the Temple");

    if (RestPools())
        return 1;

    std::cout << "tjs world: ok\n";
    return 0;
}
