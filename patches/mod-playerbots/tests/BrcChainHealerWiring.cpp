// Patch 0116: the wiring around a healer that hits Rom'ogg's chain. The real functions (BRCChainHealer.cpp) and patch
// 0098's own (BRCTriggers.cpp: which chain, the healer's guard) are compiled against fake game objects. Every case is
// read before the program fails.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <functional>
#include <iostream>
#include <list>
#include <set>
#include <sstream>
#include <string>
#include <vector>

#include "BRCChainHealerRules.h"
#include "BRCRules.h"

using uint8 = std::uint8_t;
using uint16 = std::uint16_t;
using uint32 = std::uint32_t;
using uint64 = std::uint64_t;

namespace
{
int failed = 0;
void check(bool pass, std::string const& what)
{
    if (pass)
        return;
    std::cerr << "brc chain healer wiring regression: " << what << "\n";
    ++failed;
}
}  // namespace

enum BlackrockCavernsIds : uint32
{
    BRC_MAP_ID = 645,
    NPC_ROMOGG_BONECRUSHER = 39665,
    NPC_CHAINS_OF_WOE = 40447,
    SPELL_THE_SKULLCRACKER = 75543
};
uint32 const NPC_TRASH = 39980;
uint32 const BLOW = 75428;
float const BOSS_RANGE = 100.0f;
float const CHAIN_RANGE = 40.0f;
float const SKULLCRACKER_SAFE = BrcRules::SKULLCRACKER_SAFE;

enum CurrentSpellTypes
{
    CURRENT_GENERIC_SPELL = 1,
    CURRENT_CHANNELED_SPELL = 2,
    CURRENT_MAX_SPELL = 4
};
enum SpellState
{
    SPELL_STATE_PREPARING = 1,
    SPELL_STATE_CASTING = 2,
    SPELL_STATE_DELAYED = 5
};
enum SpellMissInfo
{
    SPELL_MISS_NONE = 0,
    SPELL_MISS_RESIST = 2
};
enum Powers
{
    POWER_MANA = 0
};
enum ShapeshiftForm
{
    FORM_NONE = 0,
    FORM_TREE = 2,
    FORM_MOONKIN = 31
};
enum BotState
{
    BOT_STATE_COMBAT = 0
};

std::vector<std::string> logged;
void Fill(std::ostringstream& out, std::string const& format, std::size_t at) { out << format.substr(at); }
template <typename First, typename... Rest>
void Fill(std::ostringstream& out, std::string const& format, std::size_t at, First const& first, Rest const&... rest)
{
    std::size_t const open = format.find('{', at);
    std::size_t const close = format.find('}', open);
    out << format.substr(at, open - at) << first;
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

struct Config
{
    bool BrcChainHealer = true;
};
Config sPlayerbotAIConfig;

struct ObjectGuid
{
    uint64 raw = 0;
    uint32 entry = 0;
    uint64 GetRawValue() const { return raw; }
    uint64 GetCounter() const { return raw; }
    uint32 GetEntry() const { return entry; }
};
struct SpellInfo
{
    uint32 Id = 0;
};
struct Unit;
struct SpellCastTargets
{
    Unit* target = nullptr;
    Unit* GetUnitTarget() const { return target; }
};
struct TargetInfo
{
    ObjectGuid targetGUID;
    SpellMissInfo missCondition = SPELL_MISS_NONE;
};
struct Spell
{
    SpellInfo info;
    SpellState state = SPELL_STATE_PREPARING;
    SpellCastTargets m_targets;
    bool triggered = false;
    std::list<TargetInfo> targets;
    SpellInfo const* GetSpellInfo() const { return &info; }
    SpellState getState() const { return state; }
    bool IsTriggered() const { return triggered; }
    std::list<TargetInfo>* GetUniqueTargetInfo() { return &targets; }
};

struct Map;
struct Creature;
struct Player;
std::vector<Creature*> world;
int searches = 0;

struct Unit
{
    uint64 guid = 0;
    uint32 entry = 0;
    float x = 0.0f;
    bool alive = true;
    float healthPct = 100.0f;
    bool inCombat = false;
    Unit* victim = nullptr;
    Map* map = nullptr;
    uint32 mapId = BRC_MAP_ID;
    Spell* current[CURRENT_MAX_SPELL] = {};
    std::vector<CurrentSpellTypes> cut;  // the casts cut, whoever cut them
    std::set<Unit*> attackers;
    virtual ~Unit() = default;

    virtual Player* ToPlayer() { return nullptr; }
    virtual Creature* ToCreature() { return nullptr; }
    ObjectGuid GetGUID() const { return { guid, entry }; }
    uint32 GetEntry() const { return entry; }
    bool IsAlive() const { return alive; }
    float GetHealthPct() const { return healthPct; }
    bool IsInCombat() const { return inCombat; }
    Unit* GetVictim() const { return victim; }
    uint32 GetMapId() const { return mapId; }
    Map* GetMap() const { return map; }
    uint32 GetInstanceId() const { return 5; }
    std::set<Unit*> const& getAttackers() const { return attackers; }
    Spell* GetCurrentSpell(CurrentSpellTypes type) const { return current[type]; }
    void InterruptSpell(CurrentSpellTypes type)
    {
        cut.push_back(type);
        current[type] = nullptr;
    }
    Spell* FindCurrentSpellBySpellId(uint32 id) const
    {
        for (Spell* spell : current)
            if (spell && spell->info.Id == id)
                return spell;
        return nullptr;
    }
    float GetExactDist2d(Unit const* other) const { return std::fabs(x - other->x); }
    Creature* FindNearestCreature(uint32 wanted, float range) const;
};
struct Creature : Unit
{
    Creature* ToCreature() override { return this; }
};
Creature* Unit::FindNearestCreature(uint32 wanted, float range) const
{
    ++searches;
    for (Creature* creature : world)
        if (creature->entry == wanted && creature->alive && GetExactDist2d(creature) <= range)
            return creature;
    return nullptr;
}

struct Event
{
};
class PlayerbotAI
{
public:
    static bool IsTank(Player* player);
    static bool IsHeal(Player* player);
    static bool IsRanged(Player* player);
    bool HasStrategy(std::string const& name, BotState state) const
    {
        return state == BOT_STATE_COMBAT && strategies.count(name) > 0;
    }
    bool DoSpecificAction(std::string const& name, Event /*event*/, bool silent)
    {
        check(silent, "a bot trying what it has tells nobody");
        tried.push_back(name);
        if (!works.count(name))
            return false;
        if (onCast)
            onCast(name);
        return true;
    }
    void RequestSpellInterrupt() { requested = true; }
    void SetNextCheckDelay(uint32 to) { delay = to; }
    uint32 GetReactDelay() const { return 500; }
    void YieldThread(Player* /*bot*/, uint32 ms) { delay = std::max(delay, ms); }

    std::set<std::string> strategies;
    std::set<std::string> works;
    std::vector<std::string> tried;
    std::function<void(std::string const&)> onCast;
    bool requested = false;
    uint32 delay = 0;
};
struct Group;
struct Player : Unit
{
    uint8 playerClass = 1;
    bool rooted = false;
    bool tank = false;
    bool heal = false;
    float manaPct = 100.0f;
    ShapeshiftForm form = FORM_NONE;
    Group* group = nullptr;
    PlayerbotAI* ai = nullptr;
    Unit* currentTarget = nullptr;
    Player* ToPlayer() override { return this; }
    uint8 getClass() const { return playerClass; }
    ShapeshiftForm GetShapeshiftForm() const { return form; }
    float GetPowerPct(Powers /*power*/) const { return manaPct; }
    Group* GetGroup() const { return group; }
};
bool PlayerbotAI::IsTank(Player* player) { return player->tank; }
bool PlayerbotAI::IsHeal(Player* player) { return player->heal; }
bool PlayerbotAI::IsRanged(Player* player) { return player->heal; }
bool Rooted(Player* bot) { return bot->rooted; }
#define GET_PLAYERBOT_AI(object) ((object)->ai)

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

#define AI_VALUE(type, name) (bot->currentTarget)
#include "BrcChainHealerView.inc"
;
#include "BrcChainHealerViewOf.inc"
class BrcChainHealerTrigger
{
public:
    explicit BrcChainHealerTrigger(Player* player) : bot(player), botAI(player->ai) {}
    bool IsActive();

private:
    Player* bot;
    PlayerbotAI* botAI;
};
#include "BrcChainHealerTrigger.inc"
class BrcChainHealerAction
{
public:
    explicit BrcChainHealerAction(Player* player) : bot(player), botAI(player->ai) {}
    bool Execute(Event event);

private:
    Player* bot;
    PlayerbotAI* botAI;
};
#include "BrcChainHealerExecute.inc"
#include "BrcCutChainHealers.inc"
#include "BrcChainHealerCast.inc"
#include "BrcLogChainHealers.inc"

enum AllSpellHook
{
    ALLSPELLHOOK_ON_CAST = 3
};
class AllSpellScript
{
public:
    AllSpellScript(char const* /*name*/, std::vector<uint16> hooks) : asked(hooks) {}
    virtual ~AllSpellScript() = default;
    virtual void OnSpellCast(Spell* /*spell*/, Unit* /*caster*/, SpellInfo const* /*spellInfo*/, bool /*skipCheck*/) {}
    std::vector<uint16> asked;
};
enum UnitHook
{
    UNITHOOK_ON_DAMAGE = 2
};
class UnitScript
{
public:
    UnitScript(char const* /*name*/, bool /*addToScripts*/, std::vector<uint16> hooks) : asked(hooks) {}
    virtual ~UnitScript() = default;
    virtual void OnDamage(Unit* /*attacker*/, Unit* /*victim*/, uint32& /*damage*/) {}
    std::vector<uint16> asked;
};
#include "BrcChainHealerBlow.inc"
#include "BrcChainHealerSpellListener.inc"
;
#include "BrcChainHealerDamageListener.inc"
;

namespace
{
// Rom'ogg makes The Skullcracker, his chain holds all five, nobody else is there and everybody is whole.
struct Scene
{
    Map map;
    Creature romogg;
    Creature chain;
    Creature mob;
    Spell skullcracker;
    std::vector<PlayerbotAI> ais = std::vector<PlayerbotAI>(5);
    std::vector<Player> bots = std::vector<Player>(5);
    Group group{ std::vector<Player*>() };
    Player& tank = bots[0];
    Player& healer = bots[1];
    Player& dealer = bots[2];

    explicit Scene(BrcRules::ClassId healing)
    {
        static uint64 guids = 100;
        romogg.entry = NPC_ROMOGG_BONECRUSHER;
        chain.entry = NPC_CHAINS_OF_WOE;
        mob.entry = NPC_TRASH;
        for (Creature* creature : { &romogg, &chain, &mob })
        {
            creature->guid = ++guids;
            creature->map = &map;
        }
        romogg.inCombat = true;
        skullcracker.info.Id = SPELL_THE_SKULLCRACKER;
        romogg.current[CURRENT_GENERIC_SPELL] = &skullcracker;
        std::vector<Player*> members;
        for (std::size_t i = 0; i < bots.size(); ++i)
        {
            bots[i].guid = ++guids;
            bots[i].map = &map;
            bots[i].x = 3.0f;
            bots[i].rooted = true;
            bots[i].ai = &ais[i];
            bots[i].currentTarget = &chain;
            members.push_back(&bots[i]);
            map.players.push_back({ &bots[i] });
        }
        tank.tank = true;
        healer.heal = true;
        healer.playerClass = uint8(healing);
        group = Group(members);
        for (Player& bot : bots)
            bot.group = &group;
        world = { &romogg, &chain, &mob };
        logged.clear();
        BrcRules::Escapes().Begin({ romogg.GetInstanceId(), romogg.guid });
    }
    Scene(Scene const&) = delete;

    bool Asks() { return BrcChainHealerTrigger(&healer).IsActive(); }
    bool Acts() { return BrcChainHealerAction(&healer).Execute(Event()); }
    std::vector<std::string>& Tried() { return healer.ai->tried; }
    // The healer stands in a cast at the chain and decides nothing until it is through.
    void Casting(Spell& cast)
    {
        cast.m_targets.target = &chain;
        healer.current[CURRENT_GENERIC_SPELL] = &cast;
        healer.ai->delay = 2500;
    }
    // The healer's next update, 50 ms later, as PlayerbotAI::UpdateAI: it waits for its delay, then cuts a cast it was
    // asked to cut or waits for one, else it decides. Each of these ends in a new delay.
    bool Decides()
    {
        PlayerbotAI& ai = *healer.ai;
        ai.delay = ai.delay > 50 ? ai.delay - 50 : 0;
        if (ai.delay)
            return false;
        Spell const* spell = healer.current[CURRENT_GENERIC_SPELL];
        bool const prepares = spell && spell->state == SPELL_STATE_PREPARING;
        if (prepares && ai.requested)
            healer.InterruptSpell(CURRENT_GENERIC_SPELL);
        ai.requested = false;
        ai.YieldThread(&healer, ai.GetReactDelay());
        return !prepares;
    }
    void Attack(Unit& member, Unit& by)
    {
        member.attackers.insert(&by);
        by.victim = &member;
    }
    void Hurt(Unit& member)
    {
        uint32 damage = 500;
        BrcChainHealerDamageListenerScript().OnDamage(&mob, &member, damage);
        check(damage == 500, "the listener leaves the damage as it is");
    }
    void Blow()
    {
        Spell blow;
        blow.info.Id = BLOW;
        blow.triggered = true;
        BrcChainHealerSpellListenerScript().OnSpellCast(&blow, &romogg, &blow.info, false);
    }
};

using BrcRules::ClassId;
}  // namespace

int main()
{
    // When it hits: what stock's rule refuses.
    {
        Scene s(ClassId::Druid);
        s.healer.manaPct = 35.0f;
        check(s.Asks(), "everybody whole and 35% mana: the healer hits the chain");
        s.dealer.healthPct = 80.0f;
        check(s.Asks(), "one member at 80%: it still does");
        s.dealer.healthPct = 70.0f;
        s.healer.manaPct = 25.0f;
        check(s.Asks(), "at both limits it does");
        s.dealer.healthPct = 69.9f;
        check(!s.Asks(), "below 70% healing goes first");
        s.dealer.healthPct = 100.0f;
        s.healer.manaPct = 24.9f;
        check(!s.Asks(), "below 25% mana it hits nothing");
        s.healer.manaPct = 100.0f;
        s.healer.healthPct = 60.0f;
        check(!s.Asks(), "its own health counts as well");
        s.healer.healthPct = 100.0f;
        s.dealer.healthPct = 0.0f;
        s.dealer.alive = false;
        check(s.Asks(), "a dead member's doesn't");
        Map other;
        s.dealer.alive = true;
        s.dealer.map = &other;
        check(s.Asks(), "nor one's on another map");
        s.dealer.map = &s.map;
        s.dealer.healthPct = 100.0f;
        s.healer.group = nullptr;
        check(s.Asks(), "without a group it looks at itself");
        s.healer.healthPct = 60.0f;
        check(!s.Asks(), "and heals itself first then, too");
    }
    // While somebody attacks the group it is stock's.
    {
        Scene s(ClassId::Priest);
        check(s.Asks(), "nobody attacks the group");
        s.Attack(s.dealer, s.mob);
        check(!s.Asks(), "a mob on a member: stock's rule, not this one");
        s.dealer.attackers.clear();
        s.Attack(s.healer, s.mob);
        check(!s.Asks(), "nor with one on the healer");
        s.healer.attackers.clear();
        s.Attack(s.tank, s.romogg);
        check(s.Asks(), "Rom'ogg himself doesn't count, while he makes The Skullcracker");
        s.romogg.current[CURRENT_GENERIC_SPELL] = nullptr;
        check(s.Asks(), "nor when he hits the tank and nobody else is there");
        s.Attack(s.tank, s.chain);
        check(s.Asks(), "nor does his chain");
        s.Attack(s.tank, s.mob);
        check(!s.Asks(), "a mob beside him does");
        s.tank.attackers.clear();
        s.Attack(s.tank, s.mob);
        s.Attack(s.dealer, s.romogg);
        check(!s.Asks(), "and on one member while he hits a later one");
    }
    // Who asks, and when not.
    {
        Scene s(ClassId::Shaman);
        int const before = searches;
        check(!BrcChainHealerTrigger(&s.dealer).IsActive() && searches == before,
              "a damage dealer is told no before anything is searched");
        s.healer.rooted = false;
        check(!s.Asks(), "a healer that is free goes its way");
        s.healer.rooted = true;
        s.healer.currentTarget = &s.romogg;
        check(!s.Asks(), "the chain is its target first (patch 0098)");
        s.healer.currentTarget = &s.chain;
        s.chain.alive = false;
        check(!s.Asks(), "no chain, nothing to hit");
        s.chain.alive = true;
        s.dealer.healthPct = 45.0f;
        check(!s.Asks(), "its guard has it healing (patch 0098)");
        s.dealer.healthPct = 100.0f;
        check(s.Asks(), "and lets it go back");
        sPlayerbotAIConfig.BrcChainHealer = false;
        check(!s.Asks(), "switched off it is stock's");
        sPlayerbotAIConfig.BrcChainHealer = true;
        s.healer.ai->strategies = { "blanketing" };
        check(!s.Asks(), "a healer told to blanket the group with its heals does that");
    }
    // What it does.
    {
        Scene s(ClassId::Druid);
        s.healer.ai->works = { "cancel tree form", "moonfire", "wrath" };
        check(s.Acts(), "a druid hits the chain");
        check(s.Tried() == std::vector<std::string>({ "cancel tree form", "moonfire" }),
              "out of its tree first, and in the same turn the first that runs");
        s.Tried().clear();
        s.healer.ai->works = { "wrath" };
        check(s.Acts() && s.Tried() == std::vector<std::string>({ "cancel tree form", "moonfire", "wrath" }),
              "with that one up already, the next");
        s.Tried().clear();
        s.healer.ai->works = { "cancel tree form" };
        check(!s.Acts(), "leaving its tree alone is no hit: something else may have the turn");
        s.Tried().clear();
        s.healer.currentTarget = &s.romogg;
        check(!s.Acts() && s.Tried().empty(), "never at anything but the chain");
    }
    {
        // The way back into its tree costs a druid a turn: it leaves it for a chain once, not for one nearly dead.
        Scene s(ClassId::Druid);
        s.healer.form = FORM_TREE;
        s.chain.healthPct = 26.0f;
        check(s.Asks(), "a druid leaves its tree for a chain at 26%");
        s.chain.healthPct = 25.9f;
        check(!s.Asks(), "not for one at 25%");
        s.healer.form = FORM_NONE;
        check(s.Asks(), "out of its tree it hits that one, too");
        s.healer.form = FORM_MOONKIN;
        check(s.Asks(), "and in a form that is no tree");
    }
    {
        Scene s(ClassId::Priest);
        s.healer.ai->works = { "smite" };
        check(s.Acts() && !s.Tried().empty() && s.Tried().back() == "smite", "a priest hits it, too");
        check(std::find(s.Tried().begin(), s.Tried().end(), "cancel tree form") == s.Tried().end(),
              "and has no tree to leave");
    }
    // A cast at the chain ends as soon as the group needs the healer.
    {
        Scene s(ClassId::Shaman);
        Spell bolt;
        s.healer.ai->works = { "lightning bolt" };
        s.healer.ai->onCast = [&](std::string const&) { s.Casting(bolt); };
        check(s.Asks() && s.Acts(), "it casts at the chain");
        s.Hurt(s.dealer);
        check(s.healer.cut.empty() && !s.Decides(), "a member hurt a little, by nobody that attacks: it goes on");
        s.Attack(s.dealer, s.mob);
        s.Hurt(s.dealer);
        check(s.healer.cut == std::vector<CurrentSpellTypes>{ CURRENT_GENERIC_SPELL }, "a mob hits a member: cut");
        check(s.Decides(), "and it decides in its next update, not half a second later");
        s.Casting(bolt);
        s.Hurt(s.dealer);
        check(s.healer.cut.size() == 1 && !s.Decides(), "once: what stock has it cast next at the chain goes on");

        s.dealer.attackers.clear();
        check(s.Asks() && s.Acts(), "with the mob gone it casts again");
        s.dealer.healthPct = 69.0f;
        s.Hurt(s.dealer);
        check(s.healer.cut.size() == 2, "somebody falls below 70%: cut as well");
        check(s.Decides(), "and it decides in its next update again");

        s.dealer.healthPct = 100.0f;
        check(s.Asks() && s.Acts(), "and again");
        s.healer.manaPct = 10.0f;
        s.Hurt(s.dealer);
        check(s.healer.cut.size() == 2, "low on mana is no reason to throw a cast away");
        s.healer.manaPct = 100.0f;
        s.Attack(s.dealer, s.mob);
        bolt.state = SPELL_STATE_DELAYED;
        s.Hurt(s.dealer);
        check(s.healer.cut.size() == 2, "a bolt in the air is through");
        bolt.state = SPELL_STATE_PREPARING;
        Spell heal;
        heal.m_targets.target = &s.dealer;
        s.healer.current[CURRENT_GENERIC_SPELL] = &heal;
        s.Hurt(s.dealer);
        check(s.healer.cut.size() == 2, "a heal is never cut");
        s.healer.current[CURRENT_GENERIC_SPELL] = nullptr;
        s.Hurt(s.dealer);
        check(s.healer.cut.size() == 2, "nor is there anything to cut without a cast");
    }
    {
        Scene s(ClassId::Shaman);
        Spell bolt;
        s.Attack(s.dealer, s.mob);
        check(!s.Asks(), "a mob on a member");
        s.Casting(bolt);
        s.Hurt(s.dealer);
        check(s.healer.cut.empty() && s.healer.ai->delay == 2500 && !s.Decides(),
              "what stock casts at the chain by its own rule isn't cut");
    }
    {
        Scene s(ClassId::Shaman);
        Spell bolt;
        s.healer.ai->works = { "lightning bolt" };
        s.healer.ai->onCast = [&](std::string const&) { s.Casting(bolt); };
        check(s.Asks() && s.Acts(), "it casts at the chain");
        s.Attack(s.dealer, s.mob);
        s.dealer.mapId = 0;
        s.Hurt(s.dealer);
        s.Hurt(s.mob);
        check(s.healer.cut.empty() && s.healer.ai->delay == 2500, "only a player of this dungeon counts");
        s.dealer.mapId = BRC_MAP_ID;
        // Another instance's bots are updated by its own thread: nothing here may touch one.
        Map other;
        s.healer.map = &other;
        s.healer.healthPct = 60.0f;
        s.Hurt(s.dealer);
        check(s.healer.cut.empty() && s.healer.ai->delay == 2500, "nor is a healer in another instance touched");
        s.healer.healthPct = 100.0f;
        s.healer.map = &s.map;
        PlayerbotAI* const ai = s.healer.ai;
        s.healer.ai = nullptr;
        s.Hurt(s.dealer);
        s.healer.ai = ai;
        check(s.healer.cut.empty() && ai->delay == 2500, "a player that heals decides for itself");
        s.dealer.group = nullptr;
        s.Hurt(s.dealer);
        check(s.healer.cut.empty() && ai->delay == 2500, "and one without a group has no healer");
    }
    // The line: one for each healer at each blow, the switch on or off.
    {
        Scene s(ClassId::Shaman);
        Spell shock;
        shock.info.Id = 49233;
        shock.targets = { { s.chain.GetGUID(), SPELL_MISS_NONE } };
        BrcChainHealerSpellListenerScript listener;
        s.healer.manaPct = 48.0f;
        s.dealer.healthPct = 86.0f;
        s.healer.ai->works = { "flame shock" };
        s.healer.ai->onCast = [&](std::string const&) { listener.OnSpellCast(&shock, &s.healer, &shock.info, false); };
        check(s.Asks() && s.Acts(), "it hits the chain");
        s.healer.manaPct = 44.0f;
        shock.targets.front().missCondition = SPELL_MISS_RESIST;
        check(s.Asks() && s.Acts(), "and is resisted");
        s.healer.manaPct = 22.0f;
        check(!s.Asks(), "and runs low");
        std::string const who = std::to_string(s.healer.guid);
        s.Blow();
        check(logged.size() == 1 &&
                  logged[0] == "playerbots: brc_chain_healer instance=5 bot=" + who +
                                   " cast=1 hits=1 own=2 cut=0 looks=3 attacked=0 heal_first=0 low_mana=1 in_tree=0 "
                                   "mana=48 mana_end=22 low=86",
              "the line, byte for byte: " + (logged.empty() ? std::string("none") : logged[0]));
        logged.clear();
        s.Blow();
        check(logged.size() == 1 && logged[0].find(" hits=0 own=0 cut=0 looks=0 ") != std::string::npos &&
                  logged[0].find(" mana=na mana_end=na low=na") != std::string::npos,
              "a chain it never looked at gives no false zeros");
    }
    {
        Scene s(ClassId::Paladin);
        sPlayerbotAIConfig.BrcChainHealer = false;
        BrcChainHealerSpellListenerScript listener;
        Spell judgement;
        judgement.targets = { { s.chain.GetGUID(), SPELL_MISS_NONE } };
        check(!s.Asks(), "switched off");
        listener.OnSpellCast(&judgement, &s.healer, &judgement.info, false);
        Spell damage = judgement;
        damage.triggered = true;
        listener.OnSpellCast(&damage, &s.healer, &damage.info, false);
        listener.OnSpellCast(&judgement, &s.dealer, &judgement.info, false);
        Spell heal;
        heal.targets = { { s.dealer.GetGUID(), SPELL_MISS_NONE } };
        listener.OnSpellCast(&heal, &s.healer, &heal.info, false);
        s.Blow();
        check(logged.size() == 1 && logged[0].find(" hits=1 own=0 ") != std::string::npos &&
                  logged[0].find(" looks=1 ") != std::string::npos,
              "stock's hits are counted the same way: one a cast, the healer's only, at the chain only");
        check(BrcRules::ChainHealers().Take(s.dealer.GetGUID().GetRawValue()).hits == 0, "a dealer's aren't even kept");
        sPlayerbotAIConfig.BrcChainHealer = true;
    }
    {
        Scene s(ClassId::Druid);
        s.healer.alive = false;
        s.Blow();
        check(logged.size() == 1, "a healer that is dead by the blow has its line");
        logged.clear();
        PlayerbotAI* const ai = s.healer.ai;
        s.healer.ai = nullptr;
        s.Blow();
        check(logged.empty(), "a player that heals has none");
        s.healer.ai = ai;
        Spell other;
        other.info.Id = SPELL_THE_SKULLCRACKER;
        BrcChainHealerSpellListenerScript listener;
        listener.OnSpellCast(&other, &s.romogg, &other.info, false);
        check(logged.empty(), "no other spell of his is the blow");
        Spell blow;
        blow.info.Id = BLOW;
        listener.OnSpellCast(&blow, &s.mob, &blow.info, false);
        s.romogg.mapId = 0;
        listener.OnSpellCast(&blow, &s.romogg, &blow.info, false);
        check(logged.empty(), "nor is anybody else's, nor his elsewhere");
    }
    check(BrcChainHealerSpellListenerScript().asked == std::vector<uint16>{ ALLSPELLHOOK_ON_CAST } &&
              BrcChainHealerDamageListenerScript().asked == std::vector<uint16>{ UNITHOOK_ON_DAMAGE },
          "each listener asks for its one hook");

    if (failed)
        return 1;
    std::cout << "brc chain healer wiring: ok\n";
    return 0;
}
