// Patch 0099: under Elementium Bulwark nothing the core can reflect reaches Ozruk (R3, amended 2026-12-23; review r1, I1
// and M1). ScReflectable, ScUnderBulwark, the spread of an area or a chain, the casts that reach him, ScStopsForBulwark,
// ScStopsReflectable, ScBulwarkMultiplier::GetValue and the spell listener come from the applied module; the spells,
// units, actions, map and boss lookup are game boundaries.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <map>
#include <stdexcept>
#include <string>
#include <vector>

#include "STONECORERules.h"

using uint8 = std::uint8_t;
using uint32 = std::uint32_t;

namespace
{
void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "stonecore bulwark regression: " << what << "\n";
    throw std::runtime_error(what);
}
}  // namespace

enum SpellDmgClass : uint32
{
    SPELL_DAMAGE_CLASS_NONE = 0,
    SPELL_DAMAGE_CLASS_MAGIC = 1,
    SPELL_DAMAGE_CLASS_MELEE = 2,
    SPELL_DAMAGE_CLASS_RANGED = 3
};
enum SpellAttr0 : uint32
{
    SPELL_ATTR0_IS_ABILITY = 0x00000010,
    SPELL_ATTR0_NO_IMMUNITIES = 0x20000000
};
enum SpellAttr1 : uint32
{
    SPELL_ATTR1_NO_REFLECTION = 0x00000080
};
enum SpellEffects : uint32
{
    SPELL_EFFECT_SCHOOL_DAMAGE = 2,
    SPELL_EFFECT_PERSISTENT_AREA_AURA = 27,
    SPELL_EFFECT_DISPEL = 38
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

constexpr uint8 MAX_SPELL_EFFECTS = 3;
struct SpellEffectInfo
{
    uint32 Effect = SPELL_EFFECT_SCHOOL_DAMAGE;
    uint32 ChainTarget = 0;
    float radius = 0.0f;
    float CalcRadius() const { return radius; }
};
struct SpellInfo
{
    uint32 Id = 0;
    uint32 DmgClass = SPELL_DAMAGE_CLASS_MAGIC;
    uint32 attributes = 0;
    uint32 attributesEx = 0;
    bool passive = false;
    bool positive = false;
    bool dispel = false;
    float JumpDistance = 0.0f;
    SpellEffectInfo Effects[MAX_SPELL_EFFECTS];
    bool HasAttribute(SpellAttr0 attribute) const { return attributes & attribute; }
    bool HasAttribute(SpellAttr1 attribute) const { return attributesEx & attribute; }
    bool IsPassive() const { return passive; }
    bool IsPositive() const { return positive; }
    bool HasEffect(SpellEffects effect) const { return effect == SPELL_EFFECT_DISPEL && dispel; }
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
    float GetPositionX() const { return x; }
    float GetPositionY() const { return y; }
    float GetPositionZ() const { return z; }
};
struct WorldObject : Position
{
    virtual ~WorldObject() = default;
};

struct Map;
struct Unit : WorldObject
{
    uint32 entry = 0;
    uint32 map = STONECORE_MAP_ID;
    float size = 1.5f;
    bool bulwark = false;
    uint32 GetEntry() const { return entry; }
    uint32 GetMapId() const { return map; }
    float GetObjectSize() const { return size; }
    bool HasAura(uint32 spell) const { return spell == SPELL_OZRUK_BULWARK && bulwark; }
    Map* GetMap() const;
};
struct Creature : Unit
{
};
struct SpellCastTargets
{
    Unit* unit = nullptr;
    bool dst = false;
    Position dstPos;
    Unit* GetUnitTarget() const { return unit; }
    bool HasDst() const { return dst; }
    Position const* GetDstPos() const { return &dstPos; }
};
struct Spell
{
    SpellCastTargets m_targets;
    SpellInfo const* info = nullptr;
    SpellState state = SPELL_STATE_PREPARING;
    SpellInfo const* GetSpellInfo() const { return info; }
    SpellState getState() const { return state; }
};
struct PlayerbotAI
{
    int interrupts = 0;
    void RequestSpellInterrupt() { ++interrupts; }
};
struct Player : Unit
{
    Spell* current[CURRENT_MAX_SPELL] = {};
    int interrupted = 0;
    PlayerbotAI* ai = nullptr;
    bool stopsForHazard = false;
    Spell* GetCurrentSpell(CurrentSpellTypes slot) const { return current[slot]; }
    void InterruptSpell(CurrentSpellTypes slot)
    {
        current[slot] = nullptr;
        ++interrupted;
    }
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
Map theMap;
Map* Unit::GetMap() const { return &theMap; }

class Action
{
public:
    virtual ~Action() = default;
    Unit* target = nullptr;
    Unit* GetTarget() { return target; }
};
class CastSpellAction : public Action
{
public:
    std::string spell;
    std::string getSpell() { return spell; }
};
class MovementAction : public Action
{
};

// The spell id an action's spell name stands for: here the name is the id.
#define AI_VALUE2(type, name, param) type(std::stoul(param))

// The boss lookup: Ozruk while his encounter runs.
Creature* runningOzruk = nullptr;
Creature* ScBoss(Player* /*bot*/, uint32 boss) { return boss == DATA_SC_OZRUK ? runningOzruk : nullptr; }
// The keep-out stop, tested in the world test.
bool ScStopsForHazard(Player* bot) { return bot->stopsForHazard; }

#include "ScbPointOfObject.inc"
#include "ScbPointOfPosition.inc"
#include "ScbMidCast.inc"
#include "ScReflectable.inc"
#include "ScUnderBulwark.inc"
#include "ScbSpread.inc"
#include "ScbReachesOzruk.inc"
#include "ScbCastReachesOzruk.inc"
#include "ScbStopsForBulwark.inc"
#include "ScStopsReflectable.inc"

class ScBulwarkMultiplier
{
public:
    explicit ScBulwarkMultiplier(Player* player) : bot(player) {}
    float GetValue(Action* action);

private:
    Player* bot;
};

#include "ScBulwarkMultiplier.inc"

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
    virtual void OnSpellCast(Spell* /*spell*/, Unit* /*caster*/, SpellInfo const* /*spellInfo*/, bool /*skipCheck*/) {}
    virtual void OnSpellPrepare(Spell* /*spell*/, Unit* /*caster*/, SpellInfo const* /*spellInfo*/) {}
};
#include "ScbListener.inc"
;

int main()
{
    spellBook[1] = SpellInfo{};  // a harmful magic bolt
    SpellInfo strike;
    strike.DmgClass = SPELL_DAMAGE_CLASS_MELEE;
    spellBook[2] = strike;
    SpellInfo wand;
    wand.DmgClass = SPELL_DAMAGE_CLASS_RANGED;
    spellBook[3] = wand;
    SpellInfo ability;
    ability.attributes = SPELL_ATTR0_IS_ABILITY;
    spellBook[4] = ability;
    SpellInfo purge;
    purge.positive = true;
    purge.dispel = true;
    spellBook[5] = purge;
    SpellInfo heal;
    heal.positive = true;
    spellBook[6] = heal;
    SpellInfo unreflectable;
    unreflectable.attributesEx = SPELL_ATTR1_NO_REFLECTION;
    spellBook[7] = unreflectable;
    SpellInfo explosion;  // a 10 yd area round its caster
    explosion.Effects[0].radius = 10.0f;
    spellBook[8] = explosion;
    SpellInfo chain;  // three targets, 10 yd jumps
    chain.Effects[0].ChainTarget = 3;
    spellBook[9] = chain;
    SpellInfo ground;  // a persistent area on the ground: an aura, never reflected
    ground.Effects[0].Effect = SPELL_EFFECT_PERSISTENT_AREA_AURA;
    ground.Effects[0].radius = 8.0f;
    spellBook[10] = ground;
    SpellInfo flamestrike;  // a 5 yd area on a spot
    flamestrike.Effects[0].radius = 5.0f;
    spellBook[11] = flamestrike;

    check(ScReflectable(&spellBook[1]) && ScReflectable(&spellBook[5]), "a bolt and a dispel are reflectable");
    check(!ScReflectable(&spellBook[2]) && !ScReflectable(&spellBook[3]) && !ScReflectable(&spellBook[4]),
          "a strike, a wand shot and an ability are not");
    check(!ScReflectable(&spellBook[6]) && !ScReflectable(&spellBook[7]), "a heal and an unreflectable spell are not");
    // M1: an area spreads its radius, a chain its jumps (10 yd, or its own jump distance); a ground aura nothing.
    check(ScSpread(&spellBook[1]) == 0.0f && ScSpread(&spellBook[8]) == 10.0f && ScSpread(&spellBook[9]) == 20.0f,
          "M1: a bolt spreads nowhere, an explosion 10 yd, a three-target chain 20 yd");
    check(ScSpread(&spellBook[10]) == 0.0f, "M1: a persistent area is an aura, never rolled");
    spellBook[9].JumpDistance = 5.0f;
    check(ScSpread(&spellBook[9]) == 10.0f, "M1: a chain's own jump distance");
    spellBook[9].JumpDistance = 0.0f;

    Player bot;
    Creature ozruk;
    ozruk.entry = NPC_OZRUK;
    ozruk.size = 1.5f;
    ScBulwarkMultiplier multiplier(&bot);
    CastSpellAction bolt;
    bolt.spell = "1";
    bolt.target = &ozruk;
    CastSpellAction strikeAction;
    strikeAction.spell = "2";
    strikeAction.target = &ozruk;
    CastSpellAction wandAction;
    wandAction.spell = "3";
    wandAction.target = &ozruk;
    CastSpellAction purgeAction;
    purgeAction.spell = "5";
    purgeAction.target = &ozruk;
    MovementAction move;
    move.target = &ozruk;

    check(multiplier.GetValue(&bolt) == 1.0f, "no Ozruk fight: a bolt goes");
    runningOzruk = &ozruk;
    check(multiplier.GetValue(&bolt) == 1.0f, "no Bulwark: a bolt at Ozruk goes");
    ozruk.bulwark = true;
    check(multiplier.GetValue(&bolt) == 0.0f, "R3: under Bulwark a bolt at him waits");
    check(multiplier.GetValue(&purgeAction) == 0.0f, "R3: so does a purge at him: the core reflects dispels too");
    check(multiplier.GetValue(&strikeAction) == 1.0f && multiplier.GetValue(&wandAction) == 1.0f,
          "R3: strikes and wand shots go on");
    check(multiplier.GetValue(&move) == 1.0f, "R3: a move is no cast");
    // M1: a spell that spreads waits when it would reach him from where it lands.
    Unit add;
    add.x = 15.0f;
    bolt.target = &add;
    check(multiplier.GetValue(&bolt) == 1.0f, "M1: a bolt at another unit goes");
    CastSpellAction chainAction;
    chainAction.spell = "9";
    chainAction.target = &add;
    check(multiplier.GetValue(&chainAction) == 0.0f, "M1: a chain that can jump from 15 yd to him waits");
    add.x = 30.0f;
    check(multiplier.GetValue(&chainAction) == 1.0f, "M1: from 30 yd it cannot reach him");
    CastSpellAction explosionAction;
    explosionAction.spell = "8";
    bot.x = 8.0f;
    check(multiplier.GetValue(&explosionAction) == 0.0f, "M1: an explosion round a bot 8 yd from him waits");
    bot.x = 20.0f;
    check(multiplier.GetValue(&explosionAction) == 1.0f, "M1: 20 yd from him it goes");
    CastSpellAction groundAction;
    groundAction.spell = "10";
    add.x = 5.0f;
    groundAction.target = &add;
    check(multiplier.GetValue(&groundAction) == 1.0f, "M1: a ground aura beside him goes: it is never rolled");
    bolt.target = &ozruk;
    runningOzruk = nullptr;
    check(multiplier.GetValue(&bolt) == 1.0f, "R3: only Ozruk's Bulwark holds casts");
    runningOzruk = &ozruk;
    bot.map = 0;
    check(multiplier.GetValue(&bolt) == 1.0f, "nothing held outside the Stonecore");
    bot.map = STONECORE_MAP_ID;

    // The trigger: a channel, or a bolt already in flight, at him is stopped while Bulwark is up; a wand shot and a
    // cast at someone far from him are not.
    Spell castBolt;
    castBolt.info = &spellBook[1];
    castBolt.m_targets.unit = &ozruk;
    castBolt.state = SPELL_STATE_DELAYED;
    Spell channel;
    channel.info = &spellBook[1];
    channel.m_targets.unit = &ozruk;
    channel.state = SPELL_STATE_CASTING;
    Spell shot;
    shot.info = &spellBook[3];
    shot.m_targets.unit = &ozruk;
    bot.current[CURRENT_GENERIC_SPELL] = &castBolt;
    bot.current[CURRENT_CHANNELED_SPELL] = &channel;
    bot.current[CURRENT_AUTOREPEAT_SPELL] = &shot;
    check(ScStopsReflectable(&bot, false) && bot.interrupted == 0, "R3: asking stops nothing");
    check(ScStopsReflectable(&bot, true) && bot.interrupted == 2, "R3: the bolt in flight and the channel are stopped");
    check(bot.current[CURRENT_AUTOREPEAT_SPELL] == &shot, "R3: the wand shot goes on");
    check(!ScStopsReflectable(&bot, false), "R3: nothing left to stop");
    Unit other;
    other.x = 40.0f;
    castBolt.m_targets.unit = &other;
    bot.current[CURRENT_GENERIC_SPELL] = &castBolt;
    check(!ScStopsReflectable(&bot, true) && bot.interrupted == 2, "R3: a bolt at someone far from him goes on");
    castBolt.m_targets.unit = &ozruk;
    ozruk.bulwark = false;
    check(!ScStopsReflectable(&bot, true), "R3: with Bulwark gone the bolt goes on");
    bot.current[CURRENT_GENERIC_SPELL] = nullptr;

    // I1: when Bulwark is cast, a bot mid-cast with a reflectable spell that reaches him is asked to stop; its engine
    // does not run while the cast bar fills, so the trigger cannot. A heal, a bolt at someone far away, a physical
    // shot and a bolt already in flight are not.
    PlayerbotAI casterAI;
    bot.ai = &casterAI;
    Player human;  // no bot AI
    theMap.players = {{&bot}, {&human}};
    ScSpellListenerScript listener;
    spellBook[SPELL_OZRUK_BULWARK].Id = SPELL_OZRUK_BULWARK;
    Spell mindBlast;
    mindBlast.info = &spellBook[1];
    mindBlast.m_targets.unit = &ozruk;
    bot.current[CURRENT_GENERIC_SPELL] = &mindBlast;
    human.current[CURRENT_GENERIC_SPELL] = &mindBlast;
    listener.OnSpellCast(nullptr, &ozruk, &spellBook[SPELL_OZRUK_BULWARK], false);
    check(casterAI.interrupts == 1, "I1: a bolt being cast at him is asked to stop when Bulwark comes up");
    check(ScStopsForBulwark(&bot, &ozruk), "I1: ScStopsForBulwark says so");
    Spell renew;
    renew.info = &spellBook[6];
    renew.m_targets.unit = &ozruk;
    bot.current[CURRENT_GENERIC_SPELL] = &renew;
    check(!ScStopsForBulwark(&bot, &ozruk), "I1: a heal goes on");
    Spell farBolt;
    farBolt.info = &spellBook[1];
    farBolt.m_targets.unit = &other;
    bot.current[CURRENT_GENERIC_SPELL] = &farBolt;
    check(!ScStopsForBulwark(&bot, &ozruk), "I1: a bolt at someone far from him goes on");
    Spell aimedShot;
    aimedShot.info = &spellBook[3];
    aimedShot.m_targets.unit = &ozruk;
    bot.current[CURRENT_GENERIC_SPELL] = &aimedShot;
    check(!ScStopsForBulwark(&bot, &ozruk), "I1: a physical shot goes on");
    mindBlast.state = SPELL_STATE_DELAYED;
    bot.current[CURRENT_GENERIC_SPELL] = &mindBlast;
    check(!ScStopsForBulwark(&bot, &ozruk), "I1: a bolt in flight is the trigger's to stop");
    mindBlast.state = SPELL_STATE_PREPARING;
    // M1: a spot area cast by him (a dest, no unit) reaches him.
    Spell strikeSpot;
    strikeSpot.info = &spellBook[11];
    strikeSpot.m_targets.dst = true;
    strikeSpot.m_targets.dstPos = {2.0f, 0.0f, 0.0f};
    bot.current[CURRENT_GENERIC_SPELL] = &strikeSpot;
    check(ScStopsForBulwark(&bot, &ozruk), "M1: a spot area landing by him is asked to stop");
    strikeSpot.m_targets.dstPos = {20.0f, 0.0f, 0.0f};
    check(!ScStopsForBulwark(&bot, &ozruk), "M1: one landing 20 yd away goes on");
    bot.current[CURRENT_GENERIC_SPELL] = &mindBlast;
    casterAI.interrupts = 0;
    Creature notOzruk;
    notOzruk.entry = NPC_BOUNCER_SPIKE;
    listener.OnSpellCast(nullptr, &notOzruk, &spellBook[SPELL_OZRUK_BULWARK], false);
    listener.OnSpellCast(nullptr, &ozruk, &spellBook[1], false);
    ozruk.map = 0;
    listener.OnSpellCast(nullptr, &ozruk, &spellBook[SPELL_OZRUK_BULWARK], false);
    ozruk.map = STONECORE_MAP_ID;
    check(casterAI.interrupts == 0, "I1: only Ozruk's own Bulwark, on the Stonecore, asks");

    // M6: when the charge, Ground Slam or Shatter starts, a bot mid-cast in its keep-out is asked to stop.
    spellBook[SPELL_OZRUK_GROUND_SLAM].Id = SPELL_OZRUK_GROUND_SLAM;
    spellBook[SPELL_CORBORUS_THRASHING_CHARGE].Id = SPELL_CORBORUS_THRASHING_CHARGE;
    bot.stopsForHazard = true;
    listener.OnSpellPrepare(nullptr, &ozruk, &spellBook[SPELL_OZRUK_GROUND_SLAM]);
    check(casterAI.interrupts == 1, "M6: Ground Slam's start stops a cast in its circle");
    Creature stalker;
    stalker.entry = NPC_CORBORUS_THRASHING_CHARGE;
    listener.OnSpellPrepare(nullptr, &stalker, &spellBook[SPELL_CORBORUS_THRASHING_CHARGE]);
    check(casterAI.interrupts == 2, "M6: and the charge's start, from its stalker");
    listener.OnSpellPrepare(nullptr, &ozruk, &spellBook[SPELL_CORBORUS_THRASHING_CHARGE]);
    listener.OnSpellPrepare(nullptr, &ozruk, &spellBook[1]);
    check(casterAI.interrupts == 2, "M6: no other caster's cast and no other spell");
    bot.stopsForHazard = false;
    listener.OnSpellPrepare(nullptr, &ozruk, &spellBook[SPELL_OZRUK_GROUND_SLAM]);
    check(casterAI.interrupts == 2, "M6: a bot clear of it goes on");

    std::cout << "stonecore bulwark: ok\n";
    return 0;
}
