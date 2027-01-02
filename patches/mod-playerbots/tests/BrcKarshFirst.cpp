// Patch 0127: Karsh before his two Conflagrations, compiled from the applied module with fake game boundaries: the
// rule, the strategy's list of units that are no target, and playerbots' own pick with that list, a mark first and then
// the attackers.
// Every failing check prints.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <list>
#include <map>
#include <set>
#include <string>
#include <vector>

#include "BRCRules.h"

using int32 = std::int32_t;
using uint8 = std::uint8_t;
using uint32 = std::uint32_t;
using uint64 = std::uint64_t;

namespace
{
int failures = 0;

void check(bool pass, std::string const& what)
{
    if (pass)
        return;
    std::cerr << "brc karsh first regression: " << what << "\n";
    ++failures;
}
}  // namespace

enum BlackrockCavernsIds : uint32
{
    BRC_MAP_ID = 645,
    NPC_KARSH_STEELBENDER = 39698,
    NPC_CONFLAGRATION = 39994,
    SPELL_SUPERHEATED_QUICKSILVER_ARMOR = 75846,
    NPC_TWILIGHT_ZEALOT = 50284,
    NPC_LUCKY = 40008,
    NPC_SPOT = 40011,
    NPC_BUSTER = 40013,
    NPC_RUNTY = 40015,
    NPC_SHADOW_OF_OBSIDIUS = 40817
};
float const BOSS_RANGE = 100.0f;

enum class TargetValueExclusionType : uint8
{
    TankTarget,
    DpsTarget,
    DebuffTarget,
    Aoe
};

struct Config
{
    bool BrcSpareKneelingZealots = true;
    bool BrcKarshFirst = true;
    float SpellDistance = 28.5f;
    float MeleeDistance = 0.75f;
};
Config sPlayerbotAIConfig;

uint32 now = 0;
uint32 getMSTime() { return now; }

struct ObjectGuid
{
    uint64 raw = 0;
    explicit operator bool() const { return raw != 0; }
    bool operator<(ObjectGuid const& other) const { return raw < other.raw; }
    bool operator==(ObjectGuid const& other) const { return raw == other.raw; }
};
using GuidSet = std::set<ObjectGuid>;
using GuidVector = std::vector<ObjectGuid>;

struct Aura
{
    int stacks = 0;
    int GetStackAmount() const { return stacks; }
};
struct Map
{
    bool heroic = false;
    bool IsHeroic() const { return heroic; }
};
Map map;
class ThreatManager
{
};
struct Creature;
struct Player;
std::vector<Creature*> world;
uint64 nextGuid = 1;

struct Unit
{
    virtual ~Unit() = default;
    uint32 entry = 0;
    ObjectGuid guid{ nextGuid++ };
    uint32 mapId = BRC_MAP_ID;
    float x = 0.0f;
    float health = 0.0f;
    bool alive = true;
    bool inCombat = true;
    Unit* victim = nullptr;
    ThreatManager threat;

    uint32 GetEntry() const { return entry; }
    ObjectGuid GetGUID() const { return guid; }
    uint32 GetMapId() const { return mapId; }
    Map* GetMap() const { return &map; }
    float GetHealth() const { return health; }
    float GetDistance(Unit const* other) const { return std::fabs(x - other->x); }
    bool IsAlive() const { return alive; }
    bool IsInCombat() const { return inCombat; }
    Unit* GetVictim() const { return victim; }
    ThreatManager& GetThreatMgr() { return threat; }
    virtual Player* ToPlayer() { return nullptr; }
    void GetCreatureListWithEntryInGrid(std::list<Creature*>& found, uint32 wanted, float range) const;
    Creature* FindNearestCreature(uint32 wanted, float range) const;
};
struct Creature : Unit
{
    Aura armor;
    bool armored = false;
    Aura* GetAura(uint32 id) { return armored && id == SPELL_SUPERHEATED_QUICKSILVER_ARMOR ? &armor : nullptr; }
};
void Unit::GetCreatureListWithEntryInGrid(std::list<Creature*>& found, uint32 wanted, float range) const
{
    for (Creature* one : world)
        if (one->entry == wanted && one->mapId == mapId && GetDistance(one) <= range)
            found.push_back(one);
}
// As the core's: the nearest one that lives.
Creature* Unit::FindNearestCreature(uint32 wanted, float range) const
{
    for (Creature* one : world)
        if (one->entry == wanted && one->mapId == mapId && one->alive && GetDistance(one) <= range)
            return one;
    return nullptr;
}

struct Group
{
    ObjectGuid icons[8];
    ObjectGuid GetTargetIcon(uint8 icon) const
    {
        check(icon < 8, "there are eight marks, and no ninth is asked for");
        return icon < 8 ? icons[icon] : ObjectGuid{};
    }
};
struct Player : Unit
{
    bool tank = false;
    bool ranged = false;
    Group* group = nullptr;

    Player* ToPlayer() override { return this; }
    Group* GetGroup() { return group; }
    Unit* GetComboTarget() const { return nullptr; }
};

template <typename T>
struct Value
{
    T held{};
    T Get() const { return held; }
};
struct AiObjectContext
{
    Value<GuidVector> attackers;
    Value<GuidVector> ordered;
    Value<Unit*> current;
    Value<std::string> rti{ "skull" };
    Value<float> dps{ 100.0f };
    template <typename T>
    Value<T>* GetValue(std::string const& name);
};
template <>
Value<GuidVector>* AiObjectContext::GetValue<GuidVector>(std::string const& name)
{
    return name == "prioritized targets" ? &ordered : &attackers;
}
template <>
Value<Unit*>* AiObjectContext::GetValue<Unit*>(std::string const& /*name*/)
{
    return &current;
}
template <>
Value<std::string>* AiObjectContext::GetValue<std::string>(std::string const& /*name*/)
{
    return &rti;
}
template <>
Value<float>* AiObjectContext::GetValue<float>(std::string const& /*name*/)
{
    return &dps;
}
#define AI_VALUE(type, name) context->GetValue<type>(name)->Get()

class CataDungeonBrcStrategy;
class PlayerbotAI
{
public:
    explicit PlayerbotAI(Player* player) : bot(player) {}
    static bool IsTank(Player* player) { return player->tank; }
    static bool IsRanged(Player* player) { return player->ranged; }
    static bool IsCaster(Player* player) { return player->ranged; }
    static bool IsCombo(Player* /*player*/) { return false; }
    int GetNearGroupMemberCount() const { return 5; }
    Player* GetBot() const { return bot; }
    AiObjectContext* GetAiObjectContext() { return &context; }
    Unit* GetUnit(ObjectGuid guid) const
    {
        for (Creature* one : world)
            if (one->guid == guid)
                return one;
        return nullptr;
    }

    AiObjectContext context;
    CataDungeonBrcStrategy* rule = nullptr;

private:
    Player* bot;
};

class FindTargetStrategy;
class TargetValue
{
public:
    explicit TargetValue(PlayerbotAI* ai) : botAI(ai), bot(ai->GetBot()), context(ai->GetAiObjectContext()) {}
    Unit* FindTarget(FindTargetStrategy* strategy, GuidSet const& exclusions);

protected:
    PlayerbotAI* botAI;
    Player* bot;
    AiObjectContext* context;
};
// Playerbots' own pick of a marked unit, as far as it goes without walls and distances.
class RtiTargetValue : public TargetValue
{
public:
    using TargetValue::TargetValue;
    static int32 GetRtiIndex(std::string const rti);
    static int const skullIndex = 7;
    Unit* Calculate()
    {
        int32 const index = GetRtiIndex(AI_VALUE(std::string, "rti"));
        if (!bot->GetGroup() || index < 0)
            return nullptr;
        Unit* const unit = botAI->GetUnit(bot->GetGroup()->GetTargetIcon(index));
        return unit && unit->IsAlive() ? unit : nullptr;
    }
};
#include "BrcRtiIndex.inc"

Creature* BrcEngagedBoss(Player* bot, uint32 entry);
#include "BrcKarshEngagedBoss.inc"
#include "BrcOnLivingTank.inc"
#include "BrcAskedFor.inc"
#include "BrcKarshFirst.inc"

class CataDungeonBrcStrategy
{
public:
    explicit CataDungeonBrcStrategy(PlayerbotAI* ai) : botAI(ai) {}
    void AppendTargetExclusions(GuidSet& exclusions, TargetValueExclusionType type);

private:
    void SpareConflagrations(GuidSet& exclusions);

    PlayerbotAI* botAI;
    std::map<ObjectGuid, BrcRules::Steady> conflagrations;
};
#include "BrcTargetExclusions.inc"
#include "BrcSpareConflagrations.inc"

GuidSet GatherStrategyTargetExclusions(PlayerbotAI* ai, TargetValueExclusionType type)
{
    GuidSet excluded;
    ai->rule->AppendTargetExclusions(excluded, type);
    return excluded;
}

// Playerbots' own pick from the attackers.
class FindTargetStrategy
{
public:
    explicit FindTargetStrategy(PlayerbotAI* ai) : result(nullptr), botAI(ai) {}
    virtual ~FindTargetStrategy() = default;
    virtual void CheckAttacker(Unit* attacker, ThreatManager* threat) = 0;
    bool IsHighPriority(Unit* attacker);
    Unit* GetResult() { return result; }

protected:
    Unit* result;
    PlayerbotAI* botAI;
    bool foundHighPriority = false;
};
#include "BrcHighPriority.inc"
#include "BrcMeleePick.inc"
;
using ComboFindTargetSmartStrategy = GeneralFindTargetSmartStrategy;
#include "BrcCasterPick.inc"
;
#include "BrcFindTarget.inc"
class DpsTargetValue : public RtiTargetValue
{
public:
    using RtiTargetValue::RtiTargetValue;
    Unit* Calculate();
};
#include "BrcDpsTarget.inc"

namespace
{
constexpr uint32 HOLD = BrcRules::KARSH_FIRST_HOLD_MS;

// His fight on normal as it usually stands: his armour is hot, the tank has him and both Conflagrations. He starts with
// three times the health of one of them, as in the dungeon.
struct Fight
{
    Creature karsh;
    Creature first;
    Creature second;
    Player tank;
    Player healer;
    Player melee;
    Player caster;
    Creature pet;
    Group group;
    PlayerbotAI meleeAi{ &melee };
    PlayerbotAI casterAi{ &caster };
    PlayerbotAI tankAi{ &tank };
    CataDungeonBrcStrategy meleeRule{ &meleeAi };
    CataDungeonBrcStrategy casterRule{ &casterAi };
    CataDungeonBrcStrategy tankRule{ &tankAi };

    Fight()
    {
        now = 1000;
        map.heroic = false;
        sPlayerbotAIConfig = Config();
        karsh.entry = NPC_KARSH_STEELBENDER;
        karsh.health = 9000.0f;
        karsh.armored = true;
        karsh.armor.stacks = 5;
        first.entry = second.entry = NPC_CONFLAGRATION;
        first.health = 3000.0f;
        second.health = 2900.0f;
        karsh.victim = first.victim = second.victim = &tank;
        tank.tank = true;
        caster.ranged = true;
        world = { &karsh, &first, &second };
        for (PlayerbotAI* ai : { &meleeAi, &casterAi, &tankAi })
            ai->context.attackers.held = { karsh.guid, first.guid, second.guid };
        for (Player* player : { &tank, &healer, &melee, &caster })
            player->group = &group;
        meleeAi.rule = &meleeRule;
        casterAi.rule = &casterRule;
        tankAi.rule = &tankRule;
    }

    GuidSet Excluded(TargetValueExclusionType type = TargetValueExclusionType::DpsTarget)
    {
        GuidSet excluded;
        meleeRule.AppendTargetExclusions(excluded, type);
        return excluded;
    }
    bool BothSpared(TargetValueExclusionType type = TargetValueExclusionType::DpsTarget)
    {
        GuidSet const excluded = Excluded(type);
        return excluded.count(first.guid) && excluded.count(second.guid) && !excluded.count(karsh.guid);
    }
    // The fight stays as it is until the hold is over.
    void Settle()
    {
        Excluded();
        now += HOLD;
        check(BothSpared(), "once the hold is over both Conflagrations are left for later");
    }

    Unit* Choose(PlayerbotAI& ai) { return ai.context.current.held = DpsTargetValue(&ai).Calculate(); }
    Unit* MeleeTarget() { return Choose(meleeAi); }
    Unit* CasterTarget() { return Choose(casterAi); }
    // Both damage dealers are on Karsh, past the hold.
    void AllOnKarsh()
    {
        MeleeTarget();
        CasterTarget();
        now += HOLD;
        check(MeleeTarget() == &karsh && CasterTarget() == &karsh, "both damage dealers are on Karsh to begin with");
    }
};

void Rule()
{
    check(BrcRules::KarshFirst(1, true, false), "hot armour and a living tank on him: he comes first");
    check(!BrcRules::KarshFirst(0, true, false), "cold armour: he doesn't");
    check(!BrcRules::KarshFirst(-1, true, false), "a count that makes no sense: he doesn't");
    check(!BrcRules::KarshFirst(5, false, false), "off his tank: he doesn't");
    check(!BrcRules::KarshFirst(5, true, true), "on heroic: he doesn't");

    BrcRules::Steady steady;
    check(!steady.Read(true, 500, 3000), "the first good reading isn't enough");
    check(!steady.Read(true, 3499, 3000), "nor is one just before the hold is over");
    check(steady.Read(true, 3500, 3000), "after the hold it counts");
    check(!steady.Read(false, 3600, 3000), "one bad reading ends it at once");
    check(!steady.Read(true, 3700, 3000) && !steady.Read(true, 6699, 3000), "and the hold begins again");
    check(steady.Read(true, 6700, 3000), "in full");
    BrcRules::Steady wrapped;
    check(!wrapped.Read(true, 0xFFFFFF00u, 3000) && !wrapped.Read(true, 0x00000100u, 3000) &&
              wrapped.Read(true, 0x00000C00u, 3000),
          "the clock may start over at 0 in between");
}

void KarshComesFirst()
{
    Fight fight;
    check(fight.MeleeTarget() == &fight.second, "until the hold is over a melee bot takes the one with the least health");
    check(fight.CasterTarget() != nullptr, "and a caster has a target");
    fight.Settle();
    check(fight.MeleeTarget() == &fight.karsh, "then a melee bot is on Karsh");
    fight.CasterTarget();
    now += HOLD;
    check(fight.CasterTarget() == &fight.karsh, "and so is a caster");
    check(fight.BothSpared(TargetValueExclusionType::DebuffTarget), "nobody spends a debuff on the two either");
    check(fight.Excluded(TargetValueExclusionType::TankTarget).empty(), "the tank's pick still has them");
    check(fight.Excluded(TargetValueExclusionType::Aoe).empty(), "and an area spell still counts them");
    check(fight.BothSpared(), "and being asked for those two doesn't start the hold again");

    GuidSet excluded;
    fight.tankRule.AppendTargetExclusions(excluded, TargetValueExclusionType::DpsTarget);
    now += HOLD;
    fight.tankRule.AppendTargetExclusions(excluded, TargetValueExclusionType::DpsTarget);
    check(excluded.empty(), "a tank is never kept off them, whatever list it asks for");
}

// What can't be read, or isn't as it should be, leaves the pick as it was, in the same moment.
void OtherwiseAsBefore()
{
    struct Case
    {
        char const* what;
        void (*change)(Fight&);
    };
    std::vector<Case> const cases = {
        { "his armour is cold", [](Fight& fight) { fight.karsh.armored = false; } },
        { "his armour has no stacks", [](Fight& fight) { fight.karsh.armor.stacks = 0; } },
        { "he isn't fighting", [](Fight& fight) { fight.karsh.inCombat = false; } },
        { "he is dead", [](Fight& fight) { fight.karsh.alive = false; } },
        { "he isn't there", [](Fight&) { world.erase(world.begin()); } },
        { "he is on nobody", [](Fight& fight) { fight.karsh.victim = nullptr; } },
        { "his tank is dead", [](Fight& fight) { fight.tank.alive = false; } },
        { "he is on a damage dealer", [](Fight& fight) { fight.karsh.victim = &fight.caster; } },
        { "he is on a pet", [](Fight& fight) { fight.karsh.victim = &fight.pet; } },
        { "it is heroic", [](Fight&) { map.heroic = true; } },
        { "the switch is off", [](Fight&) { sPlayerbotAIConfig.BrcKarshFirst = false; } },
        { "the bot is elsewhere", [](Fight& fight) { fight.melee.mapId = 0; } },
    };
    for (Case const& one : cases)
    {
        Fight fight;
        fight.Settle();
        one.change(fight);
        check(fight.Excluded().empty(), std::string("nothing is left out when ") + one.what);
        now += 10 * HOLD;
        check(fight.Excluded().empty(), std::string("nor later, when ") + one.what);
    }

    Fight fight;
    Creature shadow;
    shadow.entry = NPC_SHADOW_OF_OBSIDIUS;
    world.push_back(&shadow);
    sPlayerbotAIConfig.BrcKarshFirst = false;
    check(fight.Excluded().count(shadow.guid), "the switch leaves the dungeon's other rules alone");
}

// Somebody has to take it off at once: no hold on this side.
void OneOnTheHealer()
{
    Fight fight;
    fight.Settle();
    for (Player* other : { &fight.healer, &fight.caster })
    {
        fight.first.victim = other;
        GuidSet const excluded = fight.Excluded();
        check(!excluded.count(fight.first.guid), "one that is on somebody else than the tank is a target in that moment");
        check(excluded.count(fight.second.guid), "the one that is on the tank still waits");
        check(fight.MeleeTarget() == &fight.first, "and the melee bot turns to it");

        fight.first.victim = &fight.tank;
        check(fight.MeleeTarget() == &fight.first, "it stays on it when the tank has just taken it back");
        now += HOLD - 1;
        check(fight.MeleeTarget() == &fight.first, "for as long as a taunt may hold it");
        now += 1;
        check(fight.MeleeTarget() == &fight.karsh, "and then goes back to Karsh");
    }
    fight.first.victim = &fight.pet;
    check(!fight.Excluded().count(fight.first.guid), "a pet is somebody else, too");
    fight.first.victim = nullptr;
    check(!fight.Excluded().count(fight.first.guid), "one that is on nobody isn't left out");
}

// What a person marks or orders comes before the rule, as before every stock pick.
void APersonsWord()
{
    int const cross = 6;
    int const skull = 7;
    {
        Fight fight;
        fight.AllOnKarsh();
        fight.group.icons[skull] = fight.first.guid;
        check(fight.MeleeTarget() == &fight.first, "the skull on a Conflagration brings a melee bot to it");
        check(fight.CasterTarget() == &fight.first, "and a caster");
        check(!fight.Excluded(TargetValueExclusionType::DebuffTarget).count(fight.first.guid), "debuffs may go on it");
        check(fight.Excluded().count(fight.second.guid), "the other one still waits");
        now += 10 * HOLD;
        check(fight.MeleeTarget() == &fight.first, "it stays their target");
        fight.group.icons[skull] = {};
        check(fight.MeleeTarget() == &fight.karsh && fight.CasterTarget() == &fight.karsh,
              "once the skull is gone they are back on Karsh, without a new hold");
        fight.group.icons[skull] = fight.karsh.guid;
        check(fight.BothSpared() && fight.MeleeTarget() == &fight.karsh, "a skull on Karsh changes nothing");
        fight.group.icons[skull] = fight.second.guid;
        fight.second.alive = false;
        check(fight.MeleeTarget() == &fight.karsh, "nor does one on a dead Conflagration");
    }
    {
        Fight fight;
        fight.AllOnKarsh();
        fight.meleeAi.context.rti.held = "cross";
        fight.group.icons[cross] = fight.first.guid;
        check(fight.MeleeTarget() == &fight.first, "a bot told to follow the cross goes where that is");
        check(fight.CasterTarget() == &fight.karsh, "one that follows the skull doesn't");
        fight.group.icons[cross] = {};
        fight.group.icons[skull] = fight.first.guid;
        check(fight.MeleeTarget() == &fight.first, "the skull counts for a bot that follows the cross, too");
        fight.group.icons[skull] = {};
        fight.meleeAi.context.rti.held = "no such mark";
        check(fight.MeleeTarget() == &fight.karsh, "a mark nobody knows is none");
    }
    {
        Fight fight;
        fight.AllOnKarsh();
        fight.meleeAi.context.ordered.held = { fight.first.guid };
        check(fight.MeleeTarget() == &fight.first, "an attack order brings the bot to it");
        check(fight.MeleeTarget() == &fight.first, "and the next pick doesn't send it back");
        check(fight.CasterTarget() == &fight.karsh, "a bot that got no order stays on Karsh");
        fight.melee.group = nullptr;
        check(fight.MeleeTarget() == &fight.first, "the order needs no group");
        fight.meleeAi.context.ordered.held = {};
        check(fight.MeleeTarget() == &fight.karsh, "and ends when it's taken back");
    }
}

// What changes from second to second must not send anybody back and forth.
void NoBackAndForth()
{
    struct Flicker
    {
        char const* what;
        void (*set)(Fight&, bool);
    };
    std::vector<Flicker> const flickers = {
        { "his victim", [](Fight& fight, bool good) { fight.karsh.victim = good ? &fight.tank : &fight.caster; } },
        { "his armour", [](Fight& fight, bool good) { fight.karsh.armored = good; } },
    };
    for (Flicker const& flicker : flickers)
        for (uint32 goodMs : { 250u, 500u, 1000u, 2000u, 2750u, 3000u, 4000u, 6000u, 10000u })
            for (uint32 badMs : { 250u, 1000u, 3000u })
            {
                Fight fight;
                uint32 const start = now;
                Unit* last = nullptr;
                uint32 backAt = 0;
                int back = 0;
                bool tooSoon = false;
                for (uint32 passed = 0; passed < 120000; passed += 250)
                {
                    now = start + passed;
                    flicker.set(fight, passed % (goodMs + badMs) < goodMs);
                    Unit* const target = fight.MeleeTarget();
                    if (target == &fight.karsh && last != &fight.karsh)
                    {
                        tooSoon = tooSoon || (back && now - backAt < HOLD + badMs);
                        backAt = now;
                        ++back;
                    }
                    last = target;
                }
                std::string const what = std::string(flicker.what) + ", good " + std::to_string(goodMs) + " ms, bad " +
                                         std::to_string(badMs) + " ms";
                if (goodMs <= 3000)  // a taunt's length
                    check(back == 0, "nobody turns to him while it flickers: " + what);
                else
                    check(back > 0 && !tooSoon, "two turns to him are at least the hold and the break apart: " + what);
            }
}

// With the tank dead his armour stays hot for 17 s at most, and then he takes almost nothing. So they take whichever
// falls sooner: him when he is nearly dead, else the two.
void TheTankIsDead()
{
    Fight fight;
    fight.Settle();
    fight.tank.alive = false;
    fight.karsh.victim = fight.first.victim = fight.second.victim = &fight.melee;
    check(fight.MeleeTarget() == &fight.second, "far from dead, he is left for a Conflagration");
    fight.karsh.health = 1000.0f;
    check(fight.MeleeTarget() == &fight.karsh, "nearly dead, he is finished");
    fight.karsh.health = 9000.0f;
    fight.first.alive = fight.second.alive = false;
    check(fight.MeleeTarget() == &fight.karsh, "and alone he is the only target");
    fight.CasterTarget();
    check(fight.casterAi.context.current.held == &fight.karsh, "a caster's too");
}

// One that dies and the fight after a wipe: nothing is carried over.
void StartsAfresh()
{
    Fight fight;
    fight.Settle();
    fight.second.alive = false;
    GuidSet const excluded = fight.Excluded();
    check(excluded.count(fight.first.guid) && !excluded.count(fight.second.guid), "a dead one isn't listed");
    fight.second.alive = true;

    fight.karsh.inCombat = false;
    fight.Excluded();
    fight.karsh.inCombat = true;
    check(fight.Excluded().empty(), "a new fight begins with a hold of its own");
    now += HOLD;
    check(fight.BothSpared(), "and then goes as the first");
}
}  // namespace

int main()
{
    Rule();
    KarshComesFirst();
    OtherwiseAsBefore();
    OneOnTheHealer();
    APersonsWord();
    NoBackAndForth();
    TheTankIsDead();
    StartsAfresh();
    if (failures)
        return 1;
    std::cout << "brc karsh first: ok\n";
    return 0;
}
