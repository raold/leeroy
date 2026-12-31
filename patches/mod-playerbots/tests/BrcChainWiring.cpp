// Patch 0098: the wiring around Rom'ogg's chain rules, compiled from the applied module with fake game boundaries:
// 0092's BrcEngagedBoss (map and fight), the healer's scan, BrcChainToKill (role, the rules' argument order, the guard
// forgotten with no chain), BrcChainToShoot, BrcHoldsBurst, BrcStopsCastForChain, both triggers, both actions' Execute
// and the chain's spell listener. Patch 0104: the attack action's order to the bot's pets, given through playerbots' own
// CommandPetAttack.
#include <cmath>
#include <cstdint>
#include <iostream>
#include <set>
#include <stdexcept>
#include <string>
#include <vector>

#include "BRCRules.h"

using uint8 = std::uint8_t;
using uint32 = std::uint32_t;
using uint64 = std::uint64_t;

namespace
{
void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "brc chain wiring regression: " << what << "\n";
    throw std::runtime_error(what);
}
}  // namespace

enum BlackrockCavernsIds : uint32
{
    BRC_MAP_ID = 645,
    NPC_ROMOGG_BONECRUSHER = 39665,
    NPC_CHAINS_OF_WOE = 40447,
    SPELL_CHAINS_OF_WOE_CHANNEL = 75441,
    SPELL_THE_SKULLCRACKER = 75543
};
float const BOSS_RANGE = 100.0f;
float const CHAIN_RANGE = 40.0f;
float const CHAIN_NEAR_ROMOGG = 60.0f;
float const SKULLCRACKER_SAFE = BrcRules::SKULLCRACKER_SAFE;  // 0109: 13 yd, one zone with the escape

enum CurrentSpellTypes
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
enum UnitState
{
    UNIT_STATE_FOLLOW = 0x00000200
};
enum ReactStates
{
    REACT_PASSIVE = 0,
    REACT_DEFENSIVE = 1,
    REACT_AGGRESSIVE = 2
};
enum BotState
{
    BOT_STATE_COMBAT = 0,
    BOT_STATE_NON_COMBAT = 1,
    BOT_STATE_DEAD = 2
};

struct Unit;
struct SpellInfo
{
    uint32 Id = 0;
    bool positive = false;
    bool IsPositive() const { return positive; }
};
struct SpellCastTargets
{
    Unit* target = nullptr;
    Unit* GetUnitTarget() const { return target; }
};
struct Spell
{
    SpellInfo info;
    SpellState state = SPELL_STATE_PREPARING;
    SpellCastTargets m_targets;
    SpellInfo const* GetSpellInfo() const { return &info; }
    SpellState getState() const { return state; }
};
Spell CastAt(Unit* target, SpellState state, bool positive = false, uint32 id = 1)
{
    Spell spell;
    spell.info.Id = id;
    spell.info.positive = positive;
    spell.state = state;
    spell.m_targets.target = target;
    return spell;
}

struct ObjectGuid
{
    uint64 raw = 0;
    uint64 GetRawValue() const { return raw; }
};

struct Map;
struct Creature;
std::vector<Creature*> world;  // every creature the grid searches see
int searches = 0;              // how many grid searches ran

struct Unit
{
    uint32 entry = 0;
    float x = 0.0f;
    float y = 0.0f;
    bool alive = true;
    bool inCombat = false;
    Unit* victim = nullptr;
    Map* map = nullptr;
    uint32 mapId = BRC_MAP_ID;
    Spell* current[CURRENT_MAX_SPELL] = {};
    bool creature = false;
    Unit* owner = nullptr;
    uint32 unitState = 0;

    Creature* ToCreature();
    Unit* GetCharmerOrOwner() const { return owner; }
    bool IsCharmed() const { return false; }
    bool IsValidAttackTarget(Unit const* target) const { return target->alive; }
    void ClearUnitState(uint32 state) { unitState &= ~state; }
    void AttackStop() { victim = nullptr; }
    uint32 GetEntry() const { return entry; }
    bool IsAlive() const { return alive; }
    bool IsInCombat() const { return inCombat; }
    Unit* GetVictim() const { return victim; }
    uint32 GetMapId() const { return mapId; }
    Map* GetMap() const { return map; }
    Spell* GetCurrentSpell(CurrentSpellTypes type) const { return current[type]; }
    Spell* FindCurrentSpellBySpellId(uint32 id) const
    {
        for (Spell* spell : current)
            if (spell && spell->info.Id == id)
                return spell;
        return nullptr;
    }
    float GetExactDist2d(Unit const* other) const { return std::hypot(x - other->x, y - other->y); }
    Creature* FindNearestCreature(uint32 wanted, float range) const;
};
// What a pet or guardian with pet controls was told last; a totem has none.
struct CharmInfo
{
    bool commandAttack = false;
    bool atStay = false;
    bool following = false;
    bool commandFollow = false;
    bool returning = false;
    void SetIsCommandAttack(bool value) { commandAttack = value; }
    bool IsCommandAttack() const { return commandAttack; }
    void SetIsAtStay(bool value) { atStay = value; }
    void SetIsFollowing(bool value) { following = value; }
    void SetIsCommandFollow(bool value) { commandFollow = value; }
    void SetIsReturning(bool value) { returning = value; }
};
struct CreatureAI
{
    Creature* me = nullptr;
    void AttackStart(Unit* target);
};
struct Creature : Unit
{
    Creature() { creature = true; }
    bool petControls = false;
    CharmInfo charmInfo;
    ReactStates react = REACT_DEFENSIVE;
    bool IsAIEnabled = true;
    int orders = 0;  // how often it was sent at a target
    CreatureAI ai;

    CharmInfo* GetCharmInfo() { return petControls ? &charmInfo : nullptr; }
    bool CanCreatureAttack(Unit const* target) const { return target->alive; }
    CreatureAI* AI()
    {
        ai.me = this;
        return &ai;
    }
    bool Attack(Unit* target, bool /*melee*/)
    {
        ++orders;
        victim = target;
        return true;
    }
};
Creature* Unit::ToCreature() { return creature ? static_cast<Creature*>(this) : nullptr; }
// PetAI's: a passive pet goes only under command.
void CreatureAI::AttackStart(Unit* target)
{
    if (me->react != REACT_PASSIVE || me->charmInfo.commandAttack)
        me->Attack(target, true);
}
Creature* Unit::FindNearestCreature(uint32 wanted, float range) const
{
    ++searches;
    Creature* nearest = nullptr;
    for (Creature* creature : world)
        if (creature->entry == wanted && creature->alive && creature->map == map &&
            GetExactDist2d(creature) <= range && (!nearest || GetExactDist2d(creature) < GetExactDist2d(nearest)))
            nearest = creature;
    return nearest;
}

class PlayerbotAI;
struct Group;
struct Player : Unit
{
    uint64 guid = 0;
    uint8 playerClass = 1;
    bool rooted = false;
    bool tank = false;
    bool heal = false;
    bool ranged = false;
    float healthPct = 100.0f;
    float meleeReach = 5.0f;
    Group* group = nullptr;
    PlayerbotAI* ai = nullptr;
    Unit* currentTarget = nullptr;
    std::set<Unit*> m_Controlled;
    std::vector<CurrentSpellTypes> interrupted;

    ObjectGuid GetGUID() const { return { guid }; }
    uint8 getClass() const { return playerClass; }
    float GetHealthPct() const { return healthPct; }
    Group* GetGroup() const { return group; }
    bool IsWithinMeleeRange(Unit const* other) const { return GetExactDist2d(other) <= meleeReach; }
    void InterruptSpell(CurrentSpellTypes type, bool /*withDelayed*/)
    {
        interrupted.push_back(type);
        current[type] = nullptr;
    }
};
// 0092's Rooted reads the root state and the root aura; a one-liner, so it is faked rather than extracted.
bool Rooted(Player* bot) { return bot->rooted; }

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

struct Event
{
};
class PlayerbotAI
{
public:
    static bool IsTank(Player* player) { return player->tank; }
    static bool IsHeal(Player* player) { return player->heal; }
    static bool IsRanged(Player* player) { return player->ranged; }
    bool HasStrategy(std::string const& name, BotState state) const
    {
        return state == BOT_STATE_COMBAT && strategies.count(name) > 0;
    }
    void RequestSpellInterrupt() { ++interrupts; }
    bool DoSpecificAction(std::string const& name, Event /*event*/, bool /*silent*/)
    {
        tried.push_back(name);
        return works.count(name) > 0;
    }

    std::set<std::string> strategies{ "cata-brc" };
    std::set<std::string> works;
    std::vector<std::string> tried;
    int interrupts = 0;
};
#define GET_PLAYERBOT_AI(object) ((object)->ai)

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
};

#include "BrcEngagedBoss.inc"
#include "BrcHealerHealing.inc"
#include "BrcChainToKill.inc"
#include "BrcChainToShoot.inc"
#include "BrcHoldsBurst.inc"
#include "BrcStopsCastForChain.inc"

// The dojo's patch series, which CI applies before these tests, adds a training seam to the chain trigger
// (BRCPlanHook.h and Noted, which hands back the plan it is given). It is inert here.
#if __has_include("BRCPlanHook.h")
#include "BRCPlanHook.h"
BrcRules::MovePlan Noted(Player* /*bot*/, BrcPlanHook::Kind /*kind*/, BrcRules::MovePlan plan) { return plan; }
#endif

#define AI_VALUE(type, name) (bot->currentTarget)
class BrcChainsOfWoeTrigger
{
public:
    explicit BrcChainsOfWoeTrigger(Player* player) : bot(player) {}
    bool IsActive();

private:
    Player* bot;
};
#include "BrcChainsOfWoeTrigger.inc"

class BrcChainRangedTrigger
{
public:
    explicit BrcChainRangedTrigger(Player* player) : bot(player) {}
    bool IsActive();

private:
    Player* bot;
};
#include "BrcChainRangedTrigger.inc"

// Playerbots' own pet order (EncounterHelpers).
#include "BrcIsControllableMinion.inc"
#include "BrcCommandPetAttack.inc"

class BrcAttackChainsOfWoeAction
{
public:
    explicit BrcAttackChainsOfWoeAction(Player* player) : bot(player) {}
    bool Execute(Event event);
    Unit* attacked = nullptr;
    bool refused = false;  // the stock attack does not take effect

private:
    bool Attack(Unit* target)
    {
        if (refused)
            return false;
        attacked = target;
        bot->currentTarget = target;
        return true;
    }
    Player* bot;
};
#include "BrcAttackChainsOfWoeExecute.inc"

class BrcChainRangedAction
{
public:
    explicit BrcChainRangedAction(Player* player) : bot(player), botAI(player->ai) {}
    bool Execute(Event event);

private:
    Player* bot;
    PlayerbotAI* botAI;
};
#include "BrcChainRangedExecute.inc"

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
#include "BrcChainsOfWoeListener.inc"
;

namespace
{
uint64 nextGuid = 1;

// A bot on the instance's map, at x yards east of Rom'ogg.
Player Bot(Map& instance, PlayerbotAI& ai, float x)
{
    Player bot;
    bot.guid = nextGuid++;
    bot.map = &instance;
    bot.x = x;
    bot.ai = &ai;
    return bot;
}

// A pet with pet controls, hitting Rom'ogg on its own since its owner attacked him.
Creature PetOf(Player& owner, Creature& romogg)
{
    Creature pet;
    pet.petControls = true;
    pet.owner = &owner;
    pet.map = owner.map;
    pet.victim = &romogg;
    return pet;
}

bool Forgotten(Player& healer)
{
    // A healer its guard has healing keeps healing at 65%; one forgotten goes back to the chain there.
    return !BrcRules::HealerGuards().Heals(healer.GetGUID().GetRawValue(), 65, 100);
}
}  // namespace

int main()
{
    Map instance;
    Map otherInstance;
    Creature romogg;
    romogg.entry = NPC_ROMOGG_BONECRUSHER;
    romogg.map = &instance;
    romogg.inCombat = true;
    Creature chain;
    chain.entry = NPC_CHAINS_OF_WOE;
    chain.map = &instance;
    chain.x = 10.0f;
    world = { &romogg, &chain };
    Spell skullcracker = CastAt(nullptr, SPELL_STATE_PREPARING, false, SPELL_THE_SKULLCRACKER);

    // 0092's BrcEngagedBoss: Rom'ogg alive, fighting and within reach, on map 645 only.
    PlayerbotAI dpsAI;
    Player dps = Bot(instance, dpsAI, 12.0f);
    check(BrcEngagedBoss(&dps, NPC_ROMOGG_BONECRUSHER) == &romogg, "Rom'ogg fighting near the bot is engaged");
    romogg.inCombat = false;
    check(!BrcEngagedBoss(&dps, NPC_ROMOGG_BONECRUSHER), "Rom'ogg out of combat is not");
    romogg.inCombat = true;
    dps.mapId = 0;
    int before = searches;
    check(!BrcEngagedBoss(&dps, NPC_ROMOGG_BONECRUSHER) && searches == before, "off map 645, nothing is looked up");
    dps.mapId = BRC_MAP_ID;
    dps.x = 150.0f;
    check(!BrcEngagedBoss(&dps, NPC_ROMOGG_BONECRUSHER), "Rom'ogg beyond 100 yd is not engaged");
    dps.x = 12.0f;

    // BrcChainToKill for a damage dealer, as 0092 had it: the chain, except while The Skullcracker comes for a free one
    // in the blast. Each case pins one argument of AttacksChain.
    check(BrcChainToKill(&dps) == &chain, "a damage dealer attacks the chain");
    chain.alive = false;
    check(!BrcChainToKill(&dps), "no chain, nothing to attack");
    chain.alive = true;
    romogg.current[CURRENT_GENERIC_SPELL] = &skullcracker;
    check(!BrcChainToKill(&dps), "The Skullcracker coming: a free melee one in the blast runs instead");
    dps.rooted = true;
    check(BrcChainToKill(&dps) == &chain, "a rooted one keeps attacking");
    dps.rooted = false;
    dps.ranged = true;
    check(!BrcChainToKill(&dps), "a free ranged one in the blast runs too");
    dps.x = 12.9f;
    check(!BrcChainToKill(&dps), "so does one at 12.9 yd, inside The Skullcracker's 13 yd zone");
    dps.x = 13.0f;
    check(BrcChainToKill(&dps) == &chain, "0109: one at 13 yd, as near as a close spot puts it, keeps shooting");
    dps.x = 20.0f;
    check(BrcChainToKill(&dps) == &chain, "a free ranged one already clear of the blast keeps shooting");
    dps.ranged = false;
    dps.x = 12.0f;
    romogg.current[CURRENT_GENERIC_SPELL] = nullptr;

    // The tank: only while rooted and Rom'ogg attacks nobody (no victim, or The Skullcracker cast).
    PlayerbotAI tankAI;
    Player tank = Bot(instance, tankAI, 3.0f);
    tank.tank = true;
    tank.rooted = true;
    romogg.victim = &tank;
    check(!BrcChainToKill(&tank), "a rooted tank Rom'ogg is hitting stays on him");
    romogg.victim = nullptr;
    check(BrcChainToKill(&tank) == &chain, "a rooted tank attacks the chain while Rom'ogg swings at nobody");
    romogg.victim = &tank;
    romogg.current[CURRENT_GENERIC_SPELL] = &skullcracker;
    check(BrcChainToKill(&tank) == &chain, "and while he casts The Skullcracker");
    tank.rooted = false;
    check(!BrcChainToKill(&tank), "a free tank stays on stock tanking, cast or not");
    romogg.victim = nullptr;
    check(!BrcChainToKill(&tank), "even with Rom'ogg swinging at nobody");
    romogg.current[CURRENT_GENERIC_SPELL] = nullptr;
    tank.rooted = true;

    // The healer: rooted and off healing. Its guard remembers, and is forgotten whenever no chain is up.
    PlayerbotAI healerAI;
    Player healer = Bot(instance, healerAI, 11.0f);
    healer.heal = true;
    healer.rooted = true;
    Group group({ &healer, &tank, &dps });
    healer.group = tank.group = dps.group = &group;
    check(BrcChainToKill(&healer) == &chain, "a rooted healer with everyone healthy attacks the chain");
    dps.healthPct = 45.0f;
    check(!BrcChainToKill(&healer), "someone below 50%: it heals instead");
    dps.healthPct = 65.0f;
    check(!BrcChainToKill(&healer), "and keeps healing until everyone is at 70%");
    chain.alive = false;
    check(!BrcChainToKill(&healer), "with no chain there is nothing to attack");
    chain.alive = true;
    check(BrcChainToKill(&healer) == &chain,
          "and the guard was forgotten: the next chain starts with the healer on it");
    dps.healthPct = 45.0f;
    check(!BrcChainToKill(&healer), "breaking off again");
    healer.mapId = 0;
    check(!BrcChainToKill(&healer) && Forgotten(healer), "off map 645: no chain, and the guard is forgotten");
    healer.mapId = BRC_MAP_ID;
    check(!BrcChainToKill(&healer), "healing again");
    romogg.inCombat = false;
    check(!BrcChainToKill(&healer) && Forgotten(healer), "Rom'ogg out of combat: no chain, and the guard is forgotten");
    romogg.inCombat = true;
    dps.healthPct = 100.0f;
    healer.rooted = false;
    check(!BrcChainToKill(&healer), "a free healer stays on stock healing");
    healer.rooted = true;

    // The healer's scan: the living members on its own instance, itself included, the lowest tank's health apart.
    BrcRules::HealerGuards().Forget(healer.guid);
    dps.healthPct = 10.0f;
    dps.alive = false;
    check(!HealerHealing(&healer), "a dead member does not count");
    dps.alive = true;
    dps.map = &otherInstance;
    check(!HealerHealing(&healer), "nor one in another instance of the map");
    dps.map = &instance;
    dps.healthPct = 100.0f;
    healer.healthPct = 40.0f;
    check(HealerHealing(&healer), "the healer counts itself");
    BrcRules::HealerGuards().Forget(healer.guid);
    healer.healthPct = 100.0f;
    PlayerbotAI offTankAI;
    Player offTank = Bot(instance, offTankAI, 4.0f);
    offTank.tank = true;
    offTank.healthPct = 55.0f;
    tank.healthPct = 90.0f;
    Group twoTanks({ &healer, &tank, &offTank });
    healer.group = &twoTanks;
    check(HealerHealing(&healer), "the lowest of two tanks below 60%: it heals");
    BrcRules::HealerGuards().Forget(healer.guid);
    offTank.healthPct = 90.0f;
    check(!HealerHealing(&healer), "both tanks at 60% or more: it does not");
    healer.group = &group;
    tank.healthPct = 100.0f;

    // BrcChainToShoot: a rooted melee bot out of reach of its chain, with something to shoot. The cheap checks come
    // first, so a bot that never shoots looks nothing up.
    PlayerbotAI dkAI;
    Player dk = Bot(instance, dkAI, 16.0f);
    dk.playerClass = uint8(BrcRules::ClassId::DeathKnight);
    dk.rooted = true;
    check(BrcChainToShoot(&dk) == &chain, "a rooted death knight 6 yd from the chain shoots it");
    dk.x = 13.0f;
    check(!BrcChainToShoot(&dk), "in melee reach it hits it instead");
    dk.x = 16.0f;
    dk.rooted = false;
    before = searches;
    check(!BrcChainToShoot(&dk) && searches == before, "a free one does not shoot, and looks nothing up");
    dk.rooted = true;
    dk.ranged = true;
    before = searches;
    check(!BrcChainToShoot(&dk) && searches == before, "a ranged one neither");
    dk.ranged = false;
    PlayerbotAI catAI;
    Player cat = Bot(instance, catAI, 16.0f);
    cat.playerClass = uint8(BrcRules::ClassId::Druid);
    cat.rooted = true;
    before = searches;
    check(!BrcChainToShoot(&cat) && searches == before, "a class with nothing to shoot neither");

    // BrcHoldsBurst: one window for everyone, from Rom'ogg: no chain near him holds the boosts, a chain near him
    // releases them even for a bot far from it.
    chain.alive = false;
    check(BrcHoldsBurst(&dps), "Rom'ogg engaged and no chain: the burst waits");
    chain.alive = true;
    PlayerbotAI farAI;
    Player farBot = Bot(instance, farAI, 60.0f);
    check(!BrcHoldsBurst(&farBot), "a chain up near Rom'ogg releases a bot 50 yd from it too");
    romogg.inCombat = false;
    chain.alive = false;
    check(!BrcHoldsBurst(&dps), "Rom'ogg not engaged: nothing waits");
    romogg.inCombat = true;
    chain.alive = true;

    // BrcStopsCastForChain: as the chain comes up, a bot that turns to it stops a damage cast at Rom'ogg, being cast or
    // channelled. Never a heal, a cast at anything else or a cast already past casting.
    Spell bolt = CastAt(&romogg, SPELL_STATE_PREPARING);
    dps.current[CURRENT_GENERIC_SPELL] = &bolt;
    check(BrcStopsCastForChain(&dps), "a damage dealer casting at Rom'ogg stops");
    bolt.m_targets.target = &chain;
    check(!BrcStopsCastForChain(&dps), "a cast at the chain goes on");
    bolt.m_targets.target = nullptr;
    check(!BrcStopsCastForChain(&dps), "and so does an area cast with no target");
    bolt.m_targets.target = &romogg;
    bolt.info.positive = true;
    check(!BrcStopsCastForChain(&dps), "a positive cast is never stopped");
    bolt.info.positive = false;
    bolt.state = SPELL_STATE_DELAYED;
    check(!BrcStopsCastForChain(&dps), "a cast in flight is already gone");
    Spell drain = CastAt(&romogg, SPELL_STATE_CASTING);
    dps.current[CURRENT_CHANNELED_SPELL] = &drain;
    check(BrcStopsCastForChain(&dps), "a channel at Rom'ogg stops");
    dps.current[CURRENT_GENERIC_SPELL] = nullptr;
    dps.current[CURRENT_CHANNELED_SPELL] = nullptr;
    check(!BrcStopsCastForChain(&dps), "nothing cast, nothing to stop");
    bolt.state = SPELL_STATE_PREPARING;
    dps.current[CURRENT_GENERIC_SPELL] = &bolt;
    dpsAI.strategies.clear();
    check(!BrcStopsCastForChain(&dps), "a bot without the dungeon's strategy is left alone");
    dpsAI.strategies.insert("cata-brc");
    dps.ai = nullptr;
    check(!BrcStopsCastForChain(&dps), "and so is a player who is not a bot");
    dps.ai = &dpsAI;
    dps.alive = false;
    check(!BrcStopsCastForChain(&dps), "and a dead one");
    dps.alive = true;
    romogg.inCombat = false;
    check(!BrcStopsCastForChain(&dps), "Rom'ogg not engaged: nothing stops");
    romogg.inCombat = true;
    Spell tankBolt = CastAt(&romogg, SPELL_STATE_PREPARING);
    tank.current[CURRENT_GENERIC_SPELL] = &tankBolt;
    tank.rooted = false;
    check(!BrcStopsCastForChain(&tank), "a bot that does not turn to the chain goes on casting");
    tank.current[CURRENT_GENERIC_SPELL] = nullptr;
    tank.rooted = true;

    // The chain's spell listener asks exactly those bots, and only for the chain's own channel.
    PlayerbotAI idleAI;
    Player idle = Bot(instance, idleAI, 12.0f);
    instance.players = { { &dps }, { &idle }, { &tank } };
    BrcChainsOfWoeSpellListenerScript listener;
    SpellInfo channel;
    channel.Id = SPELL_CHAINS_OF_WOE_CHANNEL;
    SpellInfo other;
    other.Id = SPELL_THE_SKULLCRACKER;
    listener.OnSpellCast(nullptr, &chain, &other, false);
    check(dpsAI.interrupts == 0, "another spell of the chain asks nothing");
    listener.OnSpellCast(nullptr, &romogg, &channel, false);
    check(dpsAI.interrupts == 0, "the channel from anyone but a chain asks nothing");
    listener.OnSpellCast(nullptr, &chain, &channel, false);
    check(dpsAI.interrupts == 1, "the chain's channel asks the bot casting at Rom'ogg to stop");
    check(idleAI.interrupts == 0 && tankAI.interrupts == 0, "and nobody else");
    dps.current[CURRENT_GENERIC_SPELL] = nullptr;

    // The triggers: the attack while the chain is not the bot's target yet, the shot once it is.
    BrcChainsOfWoeTrigger turn(&dps);
    dps.currentTarget = &romogg;
    check(turn.IsActive(), "a damage dealer on Rom'ogg turns to the chain");
    dps.currentTarget = &chain;
    check(!turn.IsActive(), "one already on it does not");
    BrcChainRangedTrigger shoot(&dk);
    dk.currentTarget = &chain;
    check(shoot.IsActive(), "a rooted death knight out of reach of its target chain shoots it");
    dk.currentTarget = &romogg;
    check(!shoot.IsActive(), "not while its target is anything else");
    dk.currentTarget = &chain;
    dk.x = 13.0f;
    check(!shoot.IsActive(), "nor within reach of the chain");
    dk.x = 16.0f;
    dk.currentTarget = nullptr;
    dps.currentTarget = nullptr;

    // BrcAttackChainsOfWoeAction: it attacks the chain, cutting a damage channel at Rom'ogg; a hard cast is the
    // listener's to stop.
    BrcAttackChainsOfWoeAction attack(&dps);
    check(attack.Execute(Event()) && attack.attacked == &chain, "the attack action attacks the chain");
    drain.state = SPELL_STATE_CASTING;
    drain.m_targets.target = &romogg;
    dps.current[CURRENT_CHANNELED_SPELL] = &drain;
    attack.Execute(Event());
    check(dps.interrupted == std::vector<CurrentSpellTypes>{ CURRENT_CHANNELED_SPELL }, "a channel at Rom'ogg is cut");
    dps.interrupted.clear();
    for (Unit* at : { static_cast<Unit*>(&chain), static_cast<Unit*>(nullptr) })
    {
        drain.m_targets.target = at;
        dps.current[CURRENT_CHANNELED_SPELL] = &drain;
        attack.Execute(Event());
    }
    drain.m_targets.target = &romogg;
    drain.info.positive = true;
    attack.Execute(Event());
    check(dps.interrupted.empty(), "a channel at the chain, an area channel and a positive one go on");
    drain.info.positive = false;
    dps.current[CURRENT_CHANNELED_SPELL] = nullptr;
    dps.current[CURRENT_GENERIC_SPELL] = &bolt;
    attack.Execute(Event());
    check(dps.interrupted.empty(), "the action never touches a hard cast");
    dps.current[CURRENT_GENERIC_SPELL] = nullptr;
    chain.alive = false;
    attack.attacked = nullptr;
    check(!attack.Execute(Event()) && !attack.attacked, "no chain: nothing to attack");
    chain.alive = true;

    // BrcChainRangedAction: the class's shots in order, the first that runs wins, while its target is the chain. A bot
    // already auto-shooting the chain does not cast Shoot again.
    PlayerbotAI warriorAI;
    Player warrior = Bot(instance, warriorAI, 16.0f);
    warrior.playerClass = uint8(BrcRules::ClassId::Warrior);
    warrior.rooted = true;
    warrior.currentTarget = &chain;
    warriorAI.works = { "shoot" };
    BrcChainRangedAction ranged(&warrior);
    check(ranged.Execute(Event()) && warriorAI.tried == std::vector<std::string>{ "heroic throw", "shoot" },
          "a warrior tries Heroic Throw, then shoots");
    warriorAI.tried.clear();
    Spell autoShot = CastAt(&chain, SPELL_STATE_CASTING);
    warrior.current[CURRENT_AUTOREPEAT_SPELL] = &autoShot;
    check(!ranged.Execute(Event()) && warriorAI.tried == std::vector<std::string>{ "heroic throw" },
          "auto-shooting the chain already: Shoot is not cast again, and lower actions run");
    warriorAI.tried.clear();
    autoShot.m_targets.target = &romogg;
    check(ranged.Execute(Event()) && warriorAI.tried == std::vector<std::string>{ "heroic throw", "shoot" },
          "auto-shooting something else: it shoots the chain");
    warriorAI.tried.clear();
    warrior.currentTarget = &romogg;
    check(!ranged.Execute(Event()) && warriorAI.tried.empty(), "its target not the chain: no shot");
    dkAI.works = { "icy touch" };
    dk.currentTarget = &chain;
    BrcChainRangedAction dkRanged(&dk);
    check(dkRanged.Execute(Event()) && dkAI.tried == std::vector<std::string>{ "death coil", "icy touch" },
          "a death knight stops at the first shot that runs");

    // Patch 0104, the pets. A pet with a living victim ignores its owner's new target, so a bot whose attack on a chain
    // takes effect sends its pets there too. Turns run as the engine runs them: the action while its trigger fires.
    PlayerbotAI hunterAI;
    Player hunter = Bot(instance, hunterAI, 12.0f);
    hunter.ranged = true;
    hunter.currentTarget = &romogg;
    Creature pet = PetOf(hunter, romogg);
    hunter.m_Controlled = { &pet };
    BrcChainsOfWoeTrigger hunterTurns(&hunter);
    BrcAttackChainsOfWoeAction hunterAttacks(&hunter);
    auto turns = [&](int count)
    {
        for (int i = 0; i < count; ++i)
            if (hunterTurns.IsActive())
                hunterAttacks.Execute(Event());
    };
    // The same start for each case: the bot and its pet on Rom'ogg, and the pet not under command.
    auto backOnRomogg = [&]
    {
        hunter.currentTarget = &romogg;
        hunterAttacks.attacked = nullptr;
        pet = PetOf(hunter, romogg);
    };
    turns(1);
    check(hunterAttacks.attacked == &chain, "a hunter turns to the chain");
    check(pet.GetVictim() == &chain, "0104: its pet is sent to the chain with it");
    turns(5);
    check(pet.orders == 1, "0104: one order for the chain, not one a turn");
    // What the core asks before it sends a pet on to its owner's next target, once the chain is dead: neither passive,
    // nor called back, nor told to stay.
    check(pet.react == REACT_DEFENSIVE && !pet.charmInfo.commandFollow && !pet.charmInfo.atStay,
          "0104: the order changes no stance and calls nobody back, so the pet is free for the next target");

    backOnRomogg();
    pet.victim = &chain;
    turns(1);
    check(hunterAttacks.attacked == &chain && pet.orders == 0 && pet.GetVictim() == &chain,
          "0104: a pet already on the chain gets no order, though it went there without a command");

    backOnRomogg();
    turns(3);
    chain.alive = false;
    Creature nextChain;
    nextChain.entry = NPC_CHAINS_OF_WOE;
    nextChain.map = &instance;
    nextChain.x = 10.0f;
    world.push_back(&nextChain);
    hunter.currentTarget = &romogg;
    pet.victim = &romogg;
    turns(3);
    check(pet.GetVictim() == &nextChain && pet.orders == 2, "0104: the next chain gets an order of its own");
    world.pop_back();
    chain.alive = true;

    backOnRomogg();
    pet.alive = false;
    turns(1);
    check(hunterAttacks.attacked == &chain && pet.orders == 0, "0104: a dead pet gets no order");

    backOnRomogg();
    hunterAttacks.refused = true;
    check(!hunterAttacks.Execute(Event()) && pet.orders == 0 && pet.GetVictim() == &romogg,
          "0104: the bot's own attack did not take effect: its pet stays where it is");
    hunterAttacks.refused = false;

    backOnRomogg();
    chain.alive = false;
    check(!hunterAttacks.Execute(Event()) && pet.orders == 0, "0104: no living chain: no order");
    chain.alive = true;
    romogg.inCombat = false;
    check(!hunterAttacks.Execute(Event()) && pet.orders == 0, "0104: Rom'ogg not engaged: no order");
    romogg.inCombat = true;
    hunter.mapId = 0;
    check(!hunterAttacks.Execute(Event()) && pet.orders == 0, "0104: off map 645: no order");
    hunter.mapId = BRC_MAP_ID;
    check(hunterAttacks.Execute(Event()) && pet.orders == 1, "0104: and with all three back, it goes");

    // Everything the bot controls that takes pet orders goes: a shaman's two wolves, never its totem.
    PlayerbotAI shamanAI;
    Player shaman = Bot(instance, shamanAI, 12.0f);
    Creature wolf = PetOf(shaman, romogg);
    Creature otherWolf = PetOf(shaman, romogg);
    Creature totem = PetOf(shaman, romogg);
    totem.petControls = false;
    totem.victim = nullptr;
    shaman.m_Controlled = { &wolf, &totem, &otherWolf };
    BrcAttackChainsOfWoeAction shamanAttacks(&shaman);
    check(shamanAttacks.Execute(Event()) && wolf.GetVictim() == &chain && otherWolf.GetVictim() == &chain,
          "0104: both wolves are sent to the chain");
    check(totem.orders == 0 && !totem.GetVictim(), "0104: a totem takes no orders and gets none");
    shaman.m_Controlled.clear();
    check(shamanAttacks.Execute(Event()) && shamanAttacks.attacked == &chain, "0104: a bot without one attacks alone");

    std::cout << "brc chain wiring: ok\n";
    return 0;
}
