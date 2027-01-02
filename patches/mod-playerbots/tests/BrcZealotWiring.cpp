// Patch 0112: nobody fights Corla's kneeling zealots, compiled from the applied module with fake game boundaries: the
// strategy's list of units that are no target, playerbots' own pick from the attackers with that list, and the step
// that takes a bot off a kneeling zealot it is already on. Every failing check prints.
#include <cmath>
#include <cstdint>
#include <iostream>
#include <list>
#include <map>
#include <set>
#include <sstream>
#include <string>
#include <vector>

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
    std::cerr << "brc zealot wiring regression: " << what << "\n";
    ++failures;
}
}  // namespace

enum BlackrockCavernsIds : uint32
{
    BRC_MAP_ID = 645,
    NPC_CORLA_HERALD_OF_TWILIGHT = 39679,
    NPC_TWILIGHT_ZEALOT = 50284,
    NPC_LUCKY = 40008,
    NPC_SPOT = 40011,
    NPC_BUSTER = 40013,
    NPC_RUNTY = 40015,
    NPC_SHADOW_OF_OBSIDIUS = 40817
};
uint32 const NPC_EVOLVED_TWILIGHT_ZEALOT = 39987;  // mod-leeroy's; the module's rule never names it

enum class TargetValueExclusionType : uint8
{
    TankTarget,
    DpsTarget,
    DebuffTarget,
    Aoe
};
enum BotState
{
    BOT_STATE_COMBAT = 0
};

struct Config
{
    bool BrcSpareKneelingZealots = true;
};
Config sPlayerbotAIConfig;

// The log: each line as the format fills it.
std::vector<std::string> logged;
void Fill(std::ostringstream& out, std::string const& format, std::size_t at)
{
    out << format.substr(at);
}
template <typename First, typename... Rest>
void Fill(std::ostringstream& out, std::string const& format, std::size_t at, First const& first, Rest const&... rest)
{
    std::size_t const open = format.find("{}", at);
    out << format.substr(at, open - at) << first;
    Fill(out, format, open + 2, rest...);
}
template <typename... Args>
void Log(char const* filter, std::string const& format, Args const&... args)
{
    std::ostringstream out;
    Fill(out, format, 0, args...);
    logged.push_back(std::string(filter) + ": " + out.str());
}
#define LOG_INFO(filter, ...) Log(filter, __VA_ARGS__)

struct ObjectGuid
{
    uint64 raw = 0;
    uint64 GetCounter() const { return raw; }
    bool operator<(ObjectGuid const& other) const { return raw < other.raw; }
    bool operator==(ObjectGuid const& other) const { return raw == other.raw; }
};
using GuidSet = std::set<ObjectGuid>;
using GuidVector = std::vector<ObjectGuid>;

class ThreatManager
{
};
struct Creature;
std::vector<Creature*> world;
uint64 nextGuid = 1;

struct Unit
{
    uint32 entry = 0;
    ObjectGuid guid{ nextGuid++ };
    uint32 mapId = BRC_MAP_ID;
    float x = 0.0f;
    bool alive = true;
    bool inCombat = true;
    bool creature = false;
    bool minion = false;
    Unit* victim = nullptr;
    ThreatManager threat;

    uint32 GetEntry() const { return entry; }
    ObjectGuid GetGUID() const { return guid; }
    uint32 GetMapId() const { return mapId; }
    bool IsAlive() const { return alive; }
    bool IsInCombat() const { return inCombat; }
    Unit* GetVictim() const { return victim; }
    ThreatManager& GetThreatMgr() { return threat; }
    Creature* ToCreature();
    void GetCreatureListWithEntryInGrid(std::list<Creature*>& found, uint32 wanted, float range) const;
};
struct Creature : Unit
{
    Creature() { creature = true; }
};
Creature* Unit::ToCreature() { return creature ? static_cast<Creature*>(this) : nullptr; }
// The core's search compares the entry a creature has now, so one that evolved is no longer found by its old one.
void Unit::GetCreatureListWithEntryInGrid(std::list<Creature*>& found, uint32 wanted, float range) const
{
    for (Creature* one : world)
        if (one->entry == wanted && one->mapId == mapId && std::fabs(one->x - x) <= range)
            found.push_back(one);
}

struct Player : Unit
{
    uint32 instance = 7;
    bool tank = false;
    std::set<Unit*> m_Controlled;
    std::map<std::string, Unit*> values;  // "current target", "tank target", "dps target"

    uint32 GetInstanceId() const { return instance; }
};

// EncounterHelpers' two, whose real bodies BrcChainWiring.cpp runs.
bool IsControllableMinion(Unit* unit) { return unit && unit->minion; }
int petOrders = 0;
bool CommandPetAttack(Creature* pet, Unit* target)
{
    ++petOrders;
    pet->victim = target;
    return true;
}

class Strategy
{
public:
    virtual ~Strategy() = default;
    virtual void AppendTargetExclusions(GuidSet& /*exclusions*/, TargetValueExclusionType /*type*/) {}
};
template <typename T>
struct Value
{
    T held;
    T Get() const { return held; }
};
struct AiObjectContext
{
    Value<GuidVector> attackers;
    template <typename T>
    Value<T>* GetValue(std::string const& /*name*/)
    {
        return &attackers;
    }
};
class PlayerbotAI
{
public:
    explicit PlayerbotAI(Player* player) : bot(player) {}
    static bool IsTank(Player* player) { return player->tank; }
    Player* GetBot() const { return bot; }
    bool HasTargetExclusions() const { return strategy != nullptr; }
    std::vector<std::string> GetStrategies(BotState /*state*/) const { return { "cata-brc" }; }
    Strategy* GetStrategy(std::string const& /*name*/, BotState /*state*/) const { return strategy; }
    AiObjectContext* GetAiObjectContext() { return &context; }
    Unit* GetUnit(ObjectGuid guid) const
    {
        for (Creature* one : world)
            if (one->guid == guid)
                return one;
        return nullptr;
    }

    Strategy* strategy = nullptr;
    AiObjectContext context;

private:
    Player* bot;
};

class CataDungeonBrcStrategy : public Strategy
{
public:
    explicit CataDungeonBrcStrategy(PlayerbotAI* ai) : botAI(ai) {}
    void AppendTargetExclusions(GuidSet& exclusions, TargetValueExclusionType type) override;

private:
    void SpareConflagrations(GuidSet& /*exclusions*/) {}  // Karsh's, in BrcKarshFirst.cpp

    PlayerbotAI* botAI;
};
#include "BrcTargetExclusions.inc"

// Playerbots' own pick: every unit that attacks the group, less the strategies' list.
class FindTargetStrategy
{
public:
    void CheckAttacker(Unit* attacker, ThreatManager* /*threat*/)
    {
        offered.push_back(attacker);
        if (!result)
            result = attacker;
    }
    Unit* GetResult() { return result; }

    std::vector<Unit*> offered;
    Unit* result = nullptr;
};
class TargetValue
{
public:
    explicit TargetValue(PlayerbotAI* ai) : botAI(ai) {}
    Unit* FindTarget(FindTargetStrategy* strategy, GuidSet const& exclusions);

private:
    PlayerbotAI* botAI;
};
#include "BrcGatherExclusions.inc"
#include "BrcFindTarget.inc"

struct Event
{
};
#define AI_VALUE(type, name) (bot->values[name])
#include "BrcOnKneelingZealot.inc"
class BrcLeaveZealotTrigger
{
public:
    explicit BrcLeaveZealotTrigger(Player* player) : bot(player) {}
    bool IsActive();

private:
    Player* bot;
};
#include "BrcLeaveZealotTrigger.inc"
class BrcLeaveZealotAction
{
public:
    explicit BrcLeaveZealotAction(Player* player) : bot(player) {}
    bool Execute(Event event);
    bool refused = false;  // the stock attack does not take effect

private:
    bool Attack(Unit* target)
    {
        if (refused)
            return false;
        bot->values["current target"] = target;
        return true;
    }
    Player* bot;
};
#include "BrcLeaveZealotExecute.inc"

namespace
{
Creature Spawn(uint32 entry, float x)
{
    Creature creature;
    creature.entry = entry;
    creature.x = x;
    return creature;
}

GuidSet Excluded(CataDungeonBrcStrategy& strategy, TargetValueExclusionType type = TargetValueExclusionType::DpsTarget)
{
    GuidSet excluded;
    strategy.AppendTargetExclusions(excluded, type);
    return excluded;
}

// Her fight on heroic: she and three kneeling zealots, which fight nobody.
struct Fight
{
    Creature corla = Spawn(NPC_CORLA_HERALD_OF_TWILIGHT, 20.0f);
    Creature left = Spawn(NPC_TWILIGHT_ZEALOT, 5.0f);
    Creature middle = Spawn(NPC_TWILIGHT_ZEALOT, 8.0f);
    Creature right = Spawn(NPC_TWILIGHT_ZEALOT, 11.0f);
    Player bot;
    PlayerbotAI ai{ &bot };
    CataDungeonBrcStrategy strategy{ &ai };

    Fight()
    {
        world = { &left, &middle, &right, &corla };
        ai.strategy = &strategy;
        logged.clear();
        petOrders = 0;
    }
};

void NoTarget()
{
    Fight fight;
    for (TargetValueExclusionType type : { TargetValueExclusionType::TankTarget, TargetValueExclusionType::DpsTarget,
                                           TargetValueExclusionType::DebuffTarget, TargetValueExclusionType::Aoe })
    {
        GuidSet const excluded = Excluded(fight.strategy, type);
        check(excluded.count(fight.left.guid) && excluded.count(fight.middle.guid) && excluded.count(fight.right.guid),
              "each kneeling zealot is left out of every target list");
        check(!excluded.count(fight.corla.guid), "Corla herself is not");
    }

    // UpdateEntry keeps the creature and its GUID, so the rule must ask for the entry it has now.
    fight.middle.entry = NPC_EVOLVED_TWILIGHT_ZEALOT;
    GuidSet const excluded = Excluded(fight.strategy);
    check(!excluded.count(fight.middle.guid), "one that evolves is a target in the same update");
    check(excluded.count(fight.left.guid) && excluded.count(fight.right.guid), "the two that still kneel are not");

    fight.left.alive = false;
    check(!Excluded(fight.strategy).count(fight.left.guid), "a dead one is not listed");

    // From the top of her ramp to the other side's post it is 55 yd.
    fight.right.x = 60.0f;
    check(Excluded(fight.strategy).count(fight.right.guid), "one across her room is listed too");

    fight.bot.mapId = 0;
    check(Excluded(fight.strategy).empty(), "nothing is left out off Blackrock Caverns");
}

void SwitchedOff()
{
    Fight fight;
    Creature shadow = Spawn(NPC_SHADOW_OF_OBSIDIUS, 30.0f);
    world.push_back(&shadow);
    fight.bot.values["current target"] = &fight.left;
    fight.bot.values["dps target"] = &fight.corla;
    sPlayerbotAIConfig.BrcSpareKneelingZealots = false;
    GuidSet const excluded = Excluded(fight.strategy);
    check(!excluded.count(fight.left.guid), "with the switch off a kneeling zealot is a target as before");
    check(excluded.count(shadow.guid), "the switch leaves Obsidius' shadows alone");
    check(!BrcLeaveZealotTrigger(&fight.bot).IsActive(), "with the switch off nobody is taken off one");
    check(!BrcLeaveZealotAction(&fight.bot).Execute({}) && fight.bot.values["current target"] == &fight.left,
          "nor by the action itself");
    sPlayerbotAIConfig.BrcSpareKneelingZealots = true;
    check(Excluded(fight.strategy).count(shadow.guid), "with it on the shadows are no target either");
}

// A real player in the group hits a kneeling one: it is among the group's attackers, and first there.
void PlayerHitsOne()
{
    Fight fight;
    fight.ai.context.attackers.held = { fight.left.guid, fight.corla.guid };
    for (TargetValueExclusionType type : { TargetValueExclusionType::TankTarget, TargetValueExclusionType::DpsTarget })
    {
        FindTargetStrategy pick;
        Unit* const found = TargetValue(&fight.ai).FindTarget(&pick, GatherStrategyTargetExclusions(&fight.ai, type));
        check(found == &fight.corla && pick.offered.size() == 1, "the bots' own pick stays on Corla");
    }
    fight.left.entry = NPC_EVOLVED_TWILIGHT_ZEALOT;
    FindTargetStrategy pick;
    check(TargetValue(&fight.ai).FindTarget(
              &pick, GatherStrategyTargetExclusions(&fight.ai, TargetValueExclusionType::DpsTarget)) == &fight.left,
          "once it has evolved they may turn to it");
}

// The stock tank rule changes only from a target that fights a tank, and a kneeling zealot has no victim: without this
// step a tank that opened on one never leaves it.
void TakenOffOne()
{
    for (bool tank : { true, false })
    {
        Fight fight;
        Creature pet = Spawn(1, 5.0f);
        pet.minion = true;
        pet.victim = &fight.left;
        Creature second = Spawn(1, 20.0f);
        second.minion = true;
        second.victim = &fight.corla;
        Creature totem = Spawn(2, 5.0f);
        fight.bot.guid = ObjectGuid{ 35 };
        fight.bot.tank = tank;
        fight.bot.m_Controlled = { &pet, &second, &totem };
        fight.bot.values["current target"] = &fight.left;
        fight.bot.values[tank ? "tank target" : "dps target"] = &fight.corla;
        fight.bot.values[tank ? "dps target" : "tank target"] = &fight.right;  // the other role's pick is not asked
        BrcLeaveZealotTrigger trigger(&fight.bot);
        BrcLeaveZealotAction action(&fight.bot);
        check(trigger.IsActive(), "a bot on a kneeling zealot leaves it");
        check(action.Execute({}) && fight.bot.values["current target"] == &fight.corla, "for its own role's pick");
        check(pet.victim == &fight.corla && petOrders == 1,
              "its pet goes along, one already there and its totem get no order");
        check(logged == std::vector<std::string>{ std::string("playerbots: brc_zealot_left instance=7 bot=35 tank=") +
                                                  (tank ? "1" : "0") + " to=39679" },
              "one line counts it");
        check(!trigger.IsActive() && !action.Execute({}) && logged.size() == 1, "and then it is over");
    }
}

void StaysWhereItIs()
{
    Fight fight;
    BrcLeaveZealotTrigger trigger(&fight.bot);
    BrcLeaveZealotAction action(&fight.bot);
    check(!trigger.IsActive() && !action.Execute({}), "a bot with no target");
    fight.bot.values["current target"] = &fight.corla;
    check(!trigger.IsActive(), "a bot on Corla");
    fight.bot.values["current target"] = &fight.left;
    check(trigger.IsActive() && !action.Execute({}) && logged.empty(), "with nothing else to fight, no change, no line");
    fight.bot.values["dps target"] = &fight.left;
    check(!action.Execute({}) && logged.empty(), "nor for the same zealot again");
    fight.bot.values["dps target"] = &fight.corla;
    action.refused = true;
    check(!action.Execute({}) && logged.empty(), "nor when the attack is refused");
    fight.left.entry = NPC_EVOLVED_TWILIGHT_ZEALOT;
    check(!trigger.IsActive(), "a bot stays on one that has evolved");
    fight.left.entry = NPC_TWILIGHT_ZEALOT;
    fight.left.alive = false;
    check(!trigger.IsActive(), "a dead one is stock's business");
    fight.left.alive = true;
    fight.bot.mapId = 0;
    check(!trigger.IsActive(), "and off Blackrock Caverns nothing happens");
}
}  // namespace

int main()
{
    NoTarget();
    SwitchedOff();
    PlayerHitsOne();
    TakenOffOne();
    StaysWhereItIs();
    if (failures)
        return 1;
    std::cout << "brc zealot wiring: ok\n";
    return 0;
}
