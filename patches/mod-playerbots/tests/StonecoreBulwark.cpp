// Patch 0099: under Elementium Bulwark nothing the core can reflect is cast at Ozruk (R3, amended 2026-12-23).
// ScReflectable, ScUnderBulwark, ScStopsReflectable and ScBulwarkMultiplier::GetValue come from the applied module;
// the spells, units and actions are game boundaries.
#include <cstdint>
#include <iostream>
#include <map>
#include <stdexcept>
#include <string>

#include "STONECORERules.h"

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
    SPELL_EFFECT_DISPEL = 38
};
enum CurrentSpellTypes : uint8_t
{
    CURRENT_MELEE_SPELL = 0,
    CURRENT_GENERIC_SPELL = 1,
    CURRENT_CHANNELED_SPELL = 2,
    CURRENT_AUTOREPEAT_SPELL = 3,
    CURRENT_MAX_SPELL = 4
};

struct SpellInfo
{
    uint32 DmgClass = SPELL_DAMAGE_CLASS_MAGIC;
    uint32 attributes = 0;
    uint32 attributesEx = 0;
    bool passive = false;
    bool positive = false;
    bool dispel = false;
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

struct Unit
{
    uint32 entry = 0;
    bool bulwark = false;
    virtual ~Unit() = default;
    uint32 GetEntry() const { return entry; }
    bool HasAura(uint32 spell) const { return spell == SPELL_OZRUK_BULWARK && bulwark; }
};
struct Creature : Unit
{
};
struct SpellCastTargets
{
    Unit* unit = nullptr;
    Unit* GetUnitTarget() const { return unit; }
};
struct Spell
{
    SpellCastTargets m_targets;
    SpellInfo const* info = nullptr;
    SpellInfo const* GetSpellInfo() const { return info; }
};
struct Player : Unit
{
    uint32 map = STONECORE_MAP_ID;
    Spell* current[CURRENT_MAX_SPELL] = {};
    int interrupted = 0;
    uint32 GetMapId() const { return map; }
    Spell* GetCurrentSpell(CurrentSpellTypes slot) const { return current[slot]; }
    void InterruptSpell(CurrentSpellTypes slot)
    {
        current[slot] = nullptr;
        ++interrupted;
    }
};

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

#include "ScReflectable.inc"
#include "ScUnderBulwark.inc"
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

    check(ScReflectable(&spellBook[1]) && ScReflectable(&spellBook[5]), "a bolt and a dispel are reflectable");
    check(!ScReflectable(&spellBook[2]) && !ScReflectable(&spellBook[3]) && !ScReflectable(&spellBook[4]),
          "a strike, a wand shot and an ability are not");
    check(!ScReflectable(&spellBook[6]) && !ScReflectable(&spellBook[7]), "a heal and an unreflectable spell are not");

    Player bot;
    Creature ozruk;
    ozruk.entry = NPC_OZRUK;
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

    check(multiplier.GetValue(&bolt) == 1.0f, "no Bulwark: a bolt at Ozruk goes");
    ozruk.bulwark = true;
    check(multiplier.GetValue(&bolt) == 0.0f, "R3: under Bulwark a bolt at him waits");
    check(multiplier.GetValue(&purgeAction) == 0.0f, "R3: so does a purge at him: the core reflects dispels too");
    check(multiplier.GetValue(&strikeAction) == 1.0f && multiplier.GetValue(&wandAction) == 1.0f,
          "R3: strikes and wand shots go on");
    check(multiplier.GetValue(&move) == 1.0f, "R3: a move is no cast");
    Creature spike;
    spike.entry = NPC_BOUNCER_SPIKE;
    spike.bulwark = true;
    bolt.target = &spike;
    check(multiplier.GetValue(&bolt) == 1.0f, "R3: only Ozruk's Bulwark holds casts");
    bolt.target = &ozruk;
    bot.map = 0;
    check(multiplier.GetValue(&bolt) == 1.0f, "nothing held outside the Stonecore");
    bot.map = STONECORE_MAP_ID;

    // A bolt already under way when Bulwark comes up is stopped; a wand shot and a cast at someone else are not.
    Spell castBolt;
    castBolt.info = &spellBook[1];
    castBolt.m_targets.unit = &ozruk;
    Spell channel;
    channel.info = &spellBook[1];
    channel.m_targets.unit = &ozruk;
    Spell shot;
    shot.info = &spellBook[3];
    shot.m_targets.unit = &ozruk;
    bot.current[CURRENT_GENERIC_SPELL] = &castBolt;
    bot.current[CURRENT_CHANNELED_SPELL] = &channel;
    bot.current[CURRENT_AUTOREPEAT_SPELL] = &shot;
    check(ScStopsReflectable(&bot, false) && bot.interrupted == 0, "R3: asking stops nothing");
    check(ScStopsReflectable(&bot, true) && bot.interrupted == 2, "R3: the cast and the channel at him are stopped");
    check(bot.current[CURRENT_AUTOREPEAT_SPELL] == &shot, "R3: the wand shot goes on");
    check(!ScStopsReflectable(&bot, false), "R3: nothing left to stop");
    Unit other;
    castBolt.m_targets.unit = &other;
    bot.current[CURRENT_GENERIC_SPELL] = &castBolt;
    check(!ScStopsReflectable(&bot, true) && bot.interrupted == 2, "R3: a bolt at someone else goes on");
    castBolt.m_targets.unit = &ozruk;
    ozruk.bulwark = false;
    check(!ScStopsReflectable(&bot, true), "R3: with Bulwark gone the bolt goes on");

    std::cout << "stonecore bulwark: ok\n";
    return 0;
}
