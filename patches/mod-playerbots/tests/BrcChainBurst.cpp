// Patch 0104: on one of Rom'ogg's chains a damage dealer fires its held boosts, whatever the fight's "balance" says. It
// hits the chain first, and once more between any two boosts with a global cooldown. BrcChainToBurst, the trigger and
// the action are compiled from the applied module with fake game boundaries, and run turn by turn as the engine does.
#include <array>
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
void check(bool pass, std::string const& what)
{
    if (pass)
        return;
    std::cerr << "brc chain burst regression: " << what << "\n";
    throw std::runtime_error(what);
}
}  // namespace

enum BlackrockCavernsIds : uint32
{
    BRC_MAP_ID = 645,
    NPC_ROMOGG_BONECRUSHER = 39665,
    NPC_CHAINS_OF_WOE = 40447,
    SPELL_THE_SKULLCRACKER = 75543
};
float const BOSS_RANGE = 100.0f;
float const CHAIN_RANGE = 40.0f;
float const CHAIN_NEAR_ROMOGG = 60.0f;
float const SKULLCRACKER_SAFE = BrcRules::SKULLCRACKER_SAFE;

enum SpellDmgClass
{
    SPELL_DAMAGE_CLASS_NONE = 0,
    SPELL_DAMAGE_CLASS_MAGIC = 1,
    SPELL_DAMAGE_CLASS_MELEE = 2,
    SPELL_DAMAGE_CLASS_RANGED = 3
};
enum SpellEffects
{
    SPELL_EFFECT_SCHOOL_DAMAGE = 2,
    SPELL_EFFECT_APPLY_AURA = 6,
    SPELL_EFFECT_SUMMON = 28,
    SPELL_EFFECT_TRIGGER_SPELL = 64,
    SPELL_EFFECT_ADD_COMBO_POINTS = 80
};
struct SpellEffectInfo
{
    uint32 Effect;
    uint32 Amplitude;  // how often an aura ticks
    bool IsEffect() const { return Effect != 0; }
    bool IsEffect(SpellEffects effect) const { return Effect == uint32(effect); }
};
struct SpellInfo
{
    uint32 Id;
    char const* name;
    uint32 StartRecoveryTime;  // its global cooldown
    uint32 DmgClass;
    bool positive;
    std::array<SpellEffectInfo, 3> Effects;
    bool IsPositive() const { return positive; }
};
SpellEffectInfo const Damage{ SPELL_EFFECT_SCHOOL_DAMAGE, 0 };
SpellEffectInfo const Summon{ SPELL_EFFECT_SUMMON, 0 };
SpellEffectInfo const Trigger{ SPELL_EFFECT_TRIGGER_SPELL, 0 };
SpellEffectInfo const Combo{ SPELL_EFFECT_ADD_COMBO_POINTS, 0 };
SpellEffectInfo const Aura{ SPELL_EFFECT_APPLY_AURA, 0 };
SpellEffectInfo const Tick1s{ SPELL_EFFECT_APPLY_AURA, 1000 };
SpellEffectInfo const Tick3s{ SPELL_EFFECT_APPLY_AURA, 3000 };
// The client's own numbers for these spells, and the core's sign for each: negative with an enemy as its target.
std::vector<SpellInfo> const spellBook = {
    { 49238, "lightning bolt", 1500, SPELL_DAMAGE_CLASS_MAGIC, false, { Damage } },
    { 48666, "mutilate", 1000, SPELL_DAMAGE_CLASS_MELEE, false, { Combo, Trigger, Trigger } },
    { 47813, "corruption", 1500, SPELL_DAMAGE_CLASS_MAGIC, false, { Tick3s } },
    { 53338, "hunter's mark", 1500, SPELL_DAMAGE_CLASS_NONE, false, { Aura, Aura } },
    { 47865, "curse of the elements", 1500, SPELL_DAMAGE_CLASS_MAGIC, false, { Aura, Aura } },
    { 53201, "starfall", 1500, SPELL_DAMAGE_CLASS_MAGIC, true, { Tick1s } },
    { 49206, "summon gargoyle", 1500, SPELL_DAMAGE_CLASS_NONE, false, { Summon, Tick1s, Trigger } },
    { 32182, "heroism", 1500, SPELL_DAMAGE_CLASS_NONE, true, { Aura, Aura, Aura } },
    { 16166, "elemental mastery", 0, SPELL_DAMAGE_CLASS_MAGIC, true, { Aura, Trigger } },
    { 51533, "feral spirit", 1500, SPELL_DAMAGE_CLASS_NONE, true, { Summon } },
    { 2894, "fire elemental totem", 1000, SPELL_DAMAGE_CLASS_MAGIC, true, { Summon } },
    { 12472, "icy veins", 0, SPELL_DAMAGE_CLASS_MAGIC, true, { Aura, Aura } },
    { 12042, "arcane power", 0, SPELL_DAMAGE_CLASS_MAGIC, true, { Aura, Aura, Aura } },
    { 55342, "mirror image", 1500, SPELL_DAMAGE_CLASS_NONE, true, { Aura, Trigger, Tick1s } },
};
uint32 IdOf(std::string const& name)
{
    for (SpellInfo const& spell : spellBook)
        if (name == spell.name)
            return spell.Id;
    return 0;  // the bot does not know it, or it is no spell ("use trinket")
}
struct SpellMgr
{
    SpellInfo const* GetSpellInfo(uint32 id) const
    {
        for (SpellInfo const& spell : spellBook)
            if (id == spell.Id)
                return &spell;
        return nullptr;
    }
};
SpellMgr spellMgr;
#define sSpellMgr (&spellMgr)

struct ObjectGuid
{
    uint64 raw = 0;
    uint64 GetRawValue() const { return raw; }
    bool operator==(ObjectGuid const& other) const { return raw == other.raw; }
    bool operator!=(ObjectGuid const& other) const { return raw != other.raw; }
};
uint64 nextGuid = 1;

struct Spell
{
};
Spell skullcracker;

struct Creature;
std::vector<Creature*> world;  // every creature the grid searches see
int searches = 0;              // how many grid searches ran

struct Unit
{
    ObjectGuid guid{ nextGuid++ };
    uint32 entry = 0;
    uint32 mapId = BRC_MAP_ID;
    float x = 0.0f;
    float y = 0.0f;
    bool alive = true;
    bool inCombat = false;
    bool castsSkullcracker = false;
    Unit* victim = nullptr;

    ObjectGuid GetGUID() const { return guid; }
    uint32 GetEntry() const { return entry; }
    uint32 GetMapId() const { return mapId; }
    bool IsAlive() const { return alive; }
    bool IsInCombat() const { return inCombat; }
    Unit* GetVictim() const { return victim; }
    Spell* FindCurrentSpellBySpellId(uint32 id) const
    {
        return castsSkullcracker && id == SPELL_THE_SKULLCRACKER ? &skullcracker : nullptr;
    }
    float GetExactDist2d(Unit const* other) const { return std::hypot(x - other->x, y - other->y); }
    bool IsWithinMeleeRange(Unit const* other) const { return GetExactDist2d(other) <= 5.0f; }
    bool IsWithinCombatRange(Unit const* other, float range) const { return GetExactDist2d(other) <= range; }
    Creature* FindNearestCreature(uint32 wanted, float range) const;
};
struct Creature : Unit
{
};
Creature* Unit::FindNearestCreature(uint32 wanted, float range) const
{
    ++searches;
    Creature* nearest = nullptr;
    for (Creature* creature : world)
        if (creature->entry == wanted && creature->alive && GetExactDist2d(creature) <= range &&
            (!nearest || GetExactDist2d(creature) < GetExactDist2d(nearest)))
            nearest = creature;
    return nearest;
}
struct Player : Unit
{
    bool rooted = false;
    bool tank = false;
    bool heal = false;
    bool ranged = false;
};
bool Rooted(Player* bot) { return bot->rooted; }
bool HealerHealing(Player* /*bot*/) { return false; }  // everyone is healthy

// The values a bot's triggers and actions read.
struct LastSpellCast
{
    uint32 id = 0;
    ObjectGuid target;
};
template <class T>
struct Read
{
    T value;
    Read* operator->() { return this; }
    T Get() { return value; }
};
struct Strategy
{
};
Strategy boostStrategy;
class AiObjectContext
{
public:
    template <class T>
    Read<T> GetValue(std::string const& name, std::string const& param = "");

    // As the bot's own class registers it, on or off; null when the class has none of that name.
    Strategy* GetStrategy(std::string const& name)
    {
        check(name == "boost", "the fake holds no strategy \"" + name + "\"");
        ++strategyAsks;
        return classHasBoost ? &boostStrategy : nullptr;
    }

    Unit* currentTarget = nullptr;
    LastSpellCast last;
    uint32 living = 5;
    bool classHasBoost = true;
    int strategyAsks = 0;
};
template <>
Read<Unit*> AiObjectContext::GetValue<Unit*>(std::string const& name, std::string const& /*param*/)
{
    check(name == "current target", "the fake holds no unit \"" + name + "\"");
    return { currentTarget };
}
template <>
Read<LastSpellCast&> AiObjectContext::GetValue<LastSpellCast&>(std::string const& name,
                                                               std::string const& /*param*/)
{
    check(name == "last spell cast", "the fake holds no cast \"" + name + "\"");
    return { last };
}
template <>
Read<uint32> AiObjectContext::GetValue<uint32>(std::string const& name, std::string const& param)
{
    check(name == "spell id", "the fake holds no number \"" + name + "\"");
    return { IdOf(param) };
}
// What every stock boost trigger waits for, at 50 or less: the living members' levels against the attackers', with an
// elite's counted three times. Five of level 82 against Rom'ogg alone: 166.
template <>
Read<uint8> AiObjectContext::GetValue<uint8>(std::string const& name, std::string const& /*param*/)
{
    check(name == "balance", "the fake holds no percentage \"" + name + "\"");
    return { uint8(living * 82 * 100 / (3 * 82)) };
}
#define AI_VALUE(type, name) context->GetValue<type>(name)->Get()
#define AI_VALUE2(type, name, param) context->GetValue<type>(name, param)->Get()

struct Event
{
};
enum BotState
{
    BOT_STATE_COMBAT = 0,
    BOT_STATE_NON_COMBAT = 1,
    BOT_STATE_DEAD = 2
};
class PlayerbotAI
{
public:
    PlayerbotAI(Player* player, AiObjectContext* values) : bot(player), context(values) {}
    static bool IsTank(Player* player) { return player->tank; }
    static bool IsHeal(Player* player) { return player->heal; }
    static bool IsRanged(Player* player) { return player->ranged; }
    Player* GetBot() { return bot; }
    AiObjectContext* GetAiObjectContext() { return context; }
    float GetRange(std::string const& type) const { return type == "spell" ? 28.5f : 5.0f; }
    // Only a strategy the class has can be on.
    bool HasStrategy(std::string const& name, BotState state) const
    {
        return name == "boost" && state == BOT_STATE_COMBAT && context->classHasBoost && boostOn;
    }

    // As playerbots runs an action by name: not when it is on cooldown, nor one with a global cooldown while that runs.
    // A spell becomes the last one cast, at the bot's target; a trinket does not.
    bool DoSpecificAction(std::string const& name, Event /*event*/, bool /*silent*/)
    {
        check(BrcRules::HeldForChain(name), "only a held boost is asked for, not \"" + name + "\"");
        auto const it = ready.find(name);
        if (it == ready.end())
            return false;
        SpellInfo const* spell = sSpellMgr->GetSpellInfo(IdOf(name));
        if (spell && spell->StartRecoveryTime && globalCooldown)
            return false;
        ready.erase(it);
        if (spell)
            Cast(*spell);
        done.push_back(name);
        return true;
    }
    void Cast(SpellInfo const& spell)
    {
        globalCooldown = globalCooldown || spell.StartRecoveryTime;
        context->last.id = spell.Id;
        context->last.target = context->currentTarget ? context->currentTarget->GetGUID() : bot->GetGUID();
    }

    std::multiset<std::string> ready;  // the held boosts off cooldown; two trinkets are two of the same name
    std::vector<std::string> done;     // what went off
    bool globalCooldown = false;
    bool boostOn = true;  // as every bot starts; "co -boost" turns it off

private:
    Player* bot;
    AiObjectContext* context;
};

#include "BrcEngagedBoss.inc"
#include "BrcChainToKill.inc"
#include "BrcHoldsBurst.inc"
#include "BrcChainToBurst.inc"

class BrcChainBurstTrigger
{
public:
    explicit BrcChainBurstTrigger(PlayerbotAI* ai)
        : botAI(ai), bot(ai->GetBot()), context(ai->GetAiObjectContext())
    {
    }
    bool IsActive();

protected:
    PlayerbotAI* botAI;
    Player* bot;
    AiObjectContext* context;
};
#include "BrcChainBurstTrigger.inc"

class BrcChainBurstAction
{
public:
    explicit BrcChainBurstAction(PlayerbotAI* ai)
        : botAI(ai), bot(ai->GetBot()), context(ai->GetAiObjectContext())
    {
    }
    bool Execute(Event event);

protected:
    PlayerbotAI* botAI;
    Player* bot;
    AiObjectContext* context;
};
#include "BrcChainBurstExecute.inc"

namespace
{
using Names = std::vector<std::string>;

// Rom'ogg fighting with a chain up, five living members, the trash dead, and a melee damage dealer on the chain.
struct Fight
{
    Creature romogg;
    Creature chain;
    Player bot;
    AiObjectContext context;
    PlayerbotAI ai;
    BrcChainBurstTrigger trigger;
    BrcChainBurstAction action;

    Fight() : ai(&bot, &context), trigger(&ai), action(&ai)
    {
        romogg.entry = NPC_ROMOGG_BONECRUSHER;
        romogg.inCombat = true;
        chain.entry = NPC_CHAINS_OF_WOE;
        chain.x = 10.0f;
        bot.x = 12.0f;
        context.currentTarget = &chain;
        world = { &romogg, &chain };
        searches = 0;
    }
    Fight(Fight const&) = delete;
    Fight& operator=(Fight const&) = delete;

    void LastCast(std::string const& name, Unit const& at)
    {
        context.last.id = IdOf(name);
        context.last.target = at.GetGUID();
    }

    // One turn, once the last global cooldown is over: the burst, above the rotation, while its trigger fires; then the
    // rotation's own hit, unless the burst used the turn up. What went off, in order.
    Names Turn()
    {
        ai.done.clear();
        ai.globalCooldown = false;
        if (trigger.IsActive() && action.Execute(Event()))
            return ai.done;
        if (!ai.globalCooldown)
        {
            ai.Cast(*sSpellMgr->GetSpellInfo(IdOf("lightning bolt")));
            ai.done.push_back("hit");
        }
        return ai.done;
    }
};

// A bot that has just hit its chain, with a trinket and Heroism ready, and one thing changed. Both halves are asked, so
// neither leans on the other: the trigger, and the action run all the same.
using Change = void (*)(Fight&);
bool Bursts(Change change)
{
    Fight fight;
    fight.ai.ready = { "use trinket", "heroism" };
    fight.LastCast("lightning bolt", fight.chain);
    change(fight);
    return fight.trigger.IsActive() && fight.action.Execute(Event()) &&
           fight.ai.done == Names{ "use trinket", "heroism" };
}
bool Waits(Change change)
{
    Fight fight;
    fight.ai.ready = { "use trinket", "heroism" };
    fight.LastCast("lightning bolt", fight.chain);
    change(fight);
    return !fight.trigger.IsActive() && !fight.action.Execute(Event()) && fight.ai.done.empty();
}
}  // namespace

int main()
{
    // The bug: with the trash dead and all five living the balance is 166, so no stock trigger fires a held boost at a
    // chain, though the hold lets it go.
    {
        Fight fight;
        fight.ai.ready = { "heroism" };
        check(fight.context.GetValue<uint8>("balance")->Get() == 166, "five living against Rom'ogg alone: 166");
        check(!BrcHoldsBurst(&fight.bot), "a chain is up, so nothing holds the boosts");
        check(fight.Turn() == Names{ "hit" }, "the first turn on a chain is a hit");
        check(fight.Turn() == Names{ "heroism" }, "a ready boost fires at the chain, whatever the balance");
        check(fight.Turn() == Names{ "hit" } && fight.Turn() == Names{ "hit" }, "none left: it goes on hitting");
    }

    // Several with a global cooldown: a hit between any two. Those without one go together, along with one that has it.
    // Feral Spirit is aimed at the chain and is still no hit.
    {
        Fight fight;
        fight.ai.ready = { "use trinket",       "use trinket",  "heroism",
                           "elemental mastery", "feral spirit", "mirror image" };
        std::vector<Names> const wanted = {
            { "hit" },
            { "use trinket", "heroism", "elemental mastery" },
            { "hit" },
            { "use trinket", "feral spirit" },
            { "hit" },
            { "mirror image" },
            { "hit" },
            { "hit" },
        };
        for (std::size_t turn = 0; turn < wanted.size(); ++turn)
            check(fight.Turn() == wanted[turn], "boosts and hits take turns, turn " + std::to_string(turn + 1));
    }

    // Boosts without a global cooldown cost no turn: the hit goes in the same one.
    {
        Fight fight;
        fight.bot.ranged = true;
        fight.ai.ready = { "icy veins", "arcane power" };
        check(fight.Turn() == Names{ "hit" }, "a caster hits first too");
        check(fight.Turn() == Names{ "icy veins", "arcane power", "hit" }, "two of them and the hit in one turn");
    }

    // A boost on cooldown is passed over for the next one with a global cooldown.
    {
        Fight fight;
        fight.ai.ready = { "mirror image" };
        fight.Turn();
        check(fight.Turn() == Names{ "mirror image" }, "Heroism on cooldown does not keep Mirror Image back");
    }

    // Hit first. The case every one below changes: the last cast a hit on this chain.
    check(Bursts([](Fight&) {}), "after a hit on the chain the boosts go");
    check(Bursts([](Fight& f) { f.LastCast("mutilate", f.chain); }), "a strike that hits by another spell is one");
    check(Bursts([](Fight& f) { f.LastCast("corruption", f.chain); }), "so is damage over time");
    check(Waits([](Fight& f) { f.context.last = LastSpellCast(); }), "nothing cast yet: no boost before the first hit");
    check(Waits([](Fight& f) { f.LastCast("lightning bolt", f.romogg); }), "a hit on Rom'ogg is none on the chain");
    check(Waits(
              [](Fight& f)
              {
                  Creature chainBefore;
                  f.LastCast("lightning bolt", chainBefore);
              }),
          "nor is one on the chain before");
    check(Waits([](Fight& f) { f.LastCast("hunter's mark", f.chain); }), "a mark is no hit");
    check(Waits([](Fight& f) { f.LastCast("curse of the elements", f.chain); }), "nor a curse that does no damage");
    check(Waits([](Fight& f) { f.LastCast("summon gargoyle", f.chain); }), "nor a boost aimed at the chain");
    check(Waits([](Fight& f) { f.LastCast("starfall", f.chain); }), "nor one that ticks from the bot itself");
    check(Waits([](Fight& f) { f.LastCast("heroism", f.bot); }), "nor a boost on the bot itself");
    check(Waits([](Fight& f) { f.context.last.id = 999; }), "nor a spell the server does not know");

    // On the chain, in its own reach.
    check(Waits([](Fight& f) { f.context.currentTarget = &f.romogg; }), "a bot on Rom'ogg fires nothing");
    check(Waits([](Fight& f) { f.context.currentTarget = nullptr; }), "nor one with no target");
    check(Waits([](Fight& f) { f.bot.x = 16.0f; }), "a melee bot 6 yd from its chain fires nothing");
    check(Bursts(
              [](Fight& f)
              {
                  f.bot.ranged = true;
                  f.bot.x = 16.0f;
              }),
          "a ranged one there does");
    check(Waits(
              [](Fight& f)
              {
                  f.bot.ranged = true;
                  f.bot.x = 45.0f;
              }),
          "but not at 35 yd, beyond its spells");
    // Two chains up: the bot is about to turn to the nearer one, so nothing goes at the one it is still on.
    check(Waits(
              [](Fight& f)
              {
                  static Creature nearer;
                  nearer.entry = NPC_CHAINS_OF_WOE;
                  nearer.x = 15.0f;
                  world.push_back(&nearer);
                  f.bot.ranged = true;
                  f.bot.x = 20.0f;
              }),
          "a second chain nearer than its own: nothing");

    // Damage dealers only: a rooted tank or healer hits the chain, and keeps its boosts for its own work.
    check(Waits(
              [](Fight& f)
              {
                  f.bot.tank = true;
                  f.bot.rooted = true;
              }),
          "a tank on the chain fires nothing");
    check(Waits(
              [](Fight& f)
              {
                  f.bot.heal = true;
                  f.bot.rooted = true;
              }),
          "nor does a healer");

    // While The Skullcracker comes, a free melee bot leaves its chain and a rooted one stays on it.
    check(Waits([](Fight& f) { f.romogg.castsSkullcracker = true; }), "a bot that has to run fires nothing");
    check(Bursts(
              [](Fight& f)
              {
                  f.romogg.castsSkullcracker = true;
                  f.bot.rooted = true;
              }),
          "a rooted one does");

    // Inert elsewhere, and the hold is what it was.
    check(Waits([](Fight& f) { f.chain.alive = false; }), "no living chain: nothing");
    check(Waits([](Fight& f) { f.romogg.inCombat = false; }), "Rom'ogg not engaged: nothing");
    check(Waits([](Fight& f) { f.bot.mapId = 0; }), "off map 645: nothing");
    {
        Fight fight;
        fight.chain.alive = false;
        fight.context.currentTarget = &fight.romogg;
        fight.ai.ready = { "heroism", "icy veins" };
        check(BrcHoldsBurst(&fight.bot), "with no chain up the boosts are held");
        searches = 0;
        for (int turn = 0; turn < 3; ++turn)
            check(fight.Turn() == Names{ "hit" }, "and the burst does not fire them past the hold");
        check(searches == 0, "a bot whose target is no chain looks nothing up");
        check(fight.context.strategyAsks == 0, "nor is its boost strategy asked for");
    }

    // A player who switched a bot's boosts off meant it, on a chain too. Hunters, warriors and death knights have no
    // boost strategy, so it is never on for them: they burst.
    check(Waits([](Fight& f) { f.ai.boostOn = false; }), "boost switched off: nothing");
    check(Bursts([](Fight& f) { f.ai.boostOn = true; }), "switched on: the boosts go");
    check(Bursts([](Fight& f) { f.context.classHasBoost = false; }), "a class without the switch bursts");
    {
        Fight fight;
        check(!fight.trigger.IsActive() && fight.context.strategyAsks == 0,
              "on the chain before its first hit the strategy is not asked for");
    }

    // The Greater Fire Elemental and the Ebon Gargoyle fight only what they are in combat with, and a chain never is.
    // Neither is fired at one, nor uses up a turn there, and the boosts after them on the list still go.
    {
        Fight fight;
        fight.ai.ready = { "fire elemental totem", "summon gargoyle", "mirror image" };
        check(fight.Turn() == Names{ "hit" }, "the first turn is a hit here too");
        check(fight.Turn() == Names{ "mirror image" }, "the Fire Elemental stays back on a chain, the next boost goes");
        check(fight.Turn() == Names{ "hit" } && fight.Turn() == Names{ "hit" }, "and so does the Gargoyle");
        check(fight.ai.ready == std::multiset<std::string>{ "fire elemental totem", "summon gargoyle" },
              "both are still ready after the chain");
    }

    std::cout << "brc chain burst: ok\n";
    return 0;
}
