// Patch 0094: TottForcedTargetMultiplier::GetValue, TottAbsorbMagicMultiplier::GetValue and the school a hit takes
// come from the applied module. The actions, units, spells and items are game boundaries.
#include <cstdint>
#include <iostream>
#include <map>
#include <stdexcept>
#include <string>

#include "TOTTRules.h"

using uint32 = std::uint32_t;

namespace
{
void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "tott target multipliers regression: " << what << "\n";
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
enum SpellAttr2 : uint32
{
    SPELL_ATTR2_AUTO_REPEAT = 0x00000020
};
enum WeaponAttackType
{
    BASE_ATTACK,
    OFF_ATTACK,
    RANGED_ATTACK
};
enum ItemSubclassWeapon : uint32
{
    ITEM_SUBCLASS_WEAPON_BOW = 2,
    ITEM_SUBCLASS_WEAPON_WAND = 19
};

struct ItemDamage
{
    uint32 DamageType = 0;
};
struct ItemTemplate
{
    uint32 SubClass = 0;
    ItemDamage Damage[2];
};
struct Item
{
    ItemTemplate proto;
    ItemTemplate const* GetTemplate() const { return &proto; }
};

struct SpellInfo
{
    uint32 DmgClass = SPELL_DAMAGE_CLASS_MAGIC;
    bool autoRepeat = false;
    uint32 school = 0;
    bool positive = false;
    bool HasAttribute(SpellAttr2 attribute) const { return attribute == SPELL_ATTR2_AUTO_REPEAT && autoRepeat; }
    uint32 GetSchoolMask() const { return school; }
    bool IsPositive() const { return positive; }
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
    bool absorbing = false;
    virtual ~Unit() = default;
    uint32 GetEntry() const { return entry; }
    bool HasAura(uint32 spell) const { return spell == SPELL_GHURSHA_ABSORB_MAGIC && absorbing; }
};
struct Creature : Unit
{
};
struct Player : Unit
{
    uint32 map = TOTT_MAP_ID;
    Item* ranged = nullptr;
    uint32 GetMapId() const { return map; }
    Item* GetWeaponForAttack(WeaponAttackType type) const { return type == RANGED_ATTACK ? ranged : nullptr; }
};

class Action
{
public:
    virtual ~Action() = default;
    Unit* target = nullptr;
    Unit* GetTarget() { return target; }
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
class CastSpellAction : public Action
{
public:
    std::string spell;
    std::string getSpell() { return spell; }
};

// The spell id an action's spell name stands for: here the name is the id.
#define AI_VALUE2(type, name, param) type(std::stoul(param))

// What the strategy's triggers say this tick. The fake Player has no grid search: the multipliers read what they need
// off the action and its target, and a lookup brought back would not compile here.
Creature ghursha;
Unit* forced = nullptr;
Unit* TottForcedTarget(Player*) { return forced; }

class TottForcedTargetMultiplier
{
public:
    explicit TottForcedTargetMultiplier(Player* player) : bot(player) {}
    float GetValue(Action* action);

private:
    Player* bot;
};

class TottAbsorbMagicMultiplier
{
public:
    explicit TottAbsorbMagicMultiplier(Player* player) : bot(player) {}
    float GetValue(Action* action);

private:
    Player* bot;
};

#include "TottHitSchoolMask.inc"
#include "TottForcedTargetMultiplier.inc"
#include "TottAbsorbMagicMultiplier.inc"

namespace
{
constexpr uint32 PHYSICAL = 1;
constexpr uint32 SHADOW = 32;
constexpr uint32 MELEE_SPELL = 1;
constexpr uint32 HEAL = 100;
constexpr uint32 SHOOT_WAND = 5019;
constexpr uint32 SHOOT_BOW = 3018;
constexpr uint32 RANGED_SHOT = 7000;
constexpr uint32 REPEATED_SHOT = 7001;

float At(TottAbsorbMagicMultiplier& multiplier, Unit* target, uint32 spell)
{
    CastSpellAction cast;
    cast.target = target;
    cast.spell = std::to_string(spell);
    return multiplier.GetValue(&cast);
}
}  // namespace

int main()
{
    Player bot;
    ghursha.entry = NPC_MINDBENDER_GHURSHA;
    Creature erunak;
    erunak.entry = NPC_ERUNAK_STONESPEAKER;

    // R2, R8-R11: while a rule gives the bot a target, no stock choice takes it off that target.
    TottForcedTargetMultiplier forcedTarget(&bot);
    DpsAssistAction assist;
    TankAssistAction tankAssist;
    DpsAoeAction aoe;
    CastSpellAction anyCast;
    Action other;
    check(forcedTarget.GetValue(&assist) == 1.0f && forcedTarget.GetValue(&tankAssist) == 1.0f &&
              forcedTarget.GetValue(&aoe) == 1.0f,
          "no rule's target: the usual choice runs");
    forced = &erunak;
    check(forcedTarget.GetValue(&assist) == 0.0f, "a rule's target holds dps assist");
    check(forcedTarget.GetValue(&tankAssist) == 0.0f, "and tank assist, for a tank a rule gives a target");
    check(forcedTarget.GetValue(&aoe) == 0.0f, "and the AoE choice");
    check(forcedTarget.GetValue(&anyCast) == 1.0f && forcedTarget.GetValue(&other) == 1.0f, "anything else runs");
    forced = nullptr;

    // R6: under Absorb Magic every magic school heals Ghur'sha, so a spell of any of the six waits. A wand shot hits
    // with its wand's school, as the core gives it; bows, guns and thrown weapons hit with the shot's own.
    char const* const schools[] = {"R6: a holy spell at him waits",   "R6: a fire spell at him waits",
                                   "R6: a nature spell at him waits", "R6: a frost spell at him waits",
                                   "R6: a shadow spell at him waits", "R6: an arcane spell at him waits"};
    for (uint32 bit = 1; bit <= 6; ++bit)
    {
        SpellInfo spell;
        spell.school = 1u << bit;
        spellBook[1u << bit] = spell;
    }
    SpellInfo melee;
    melee.DmgClass = SPELL_DAMAGE_CLASS_MELEE;
    melee.school = PHYSICAL;
    spellBook[MELEE_SPELL] = melee;
    SpellInfo heal;
    heal.school = 2;
    heal.positive = true;
    spellBook[HEAL] = heal;
    SpellInfo shoot;
    shoot.DmgClass = SPELL_DAMAGE_CLASS_RANGED;
    shoot.autoRepeat = true;
    shoot.school = PHYSICAL;
    spellBook[SHOOT_WAND] = shoot;
    spellBook[SHOOT_BOW] = shoot;
    // Either mark of a shot is enough: the ranged class, or the auto-repeat.
    SpellInfo rangedShot;
    rangedShot.DmgClass = SPELL_DAMAGE_CLASS_RANGED;
    rangedShot.school = PHYSICAL;
    spellBook[RANGED_SHOT] = rangedShot;
    SpellInfo repeatedShot;
    repeatedShot.autoRepeat = true;
    repeatedShot.school = PHYSICAL;
    spellBook[REPEATED_SHOT] = repeatedShot;

    TottAbsorbMagicMultiplier absorb(&bot);
    ghursha.absorbing = true;
    for (uint32 bit = 1; bit <= 6; ++bit)
        check(At(absorb, &ghursha, 1u << bit) == 0.0f, schools[bit - 1]);
    check(At(absorb, &ghursha, MELEE_SPELL) == 1.0f, "R6: a physical attack goes on");
    check(At(absorb, &ghursha, HEAL) == 1.0f, "R6: a positive spell is no hit");
    check(At(absorb, &ghursha, 999) == 1.0f, "a spell the bot does not know is left alone");
    Item wand;
    wand.proto.SubClass = ITEM_SUBCLASS_WEAPON_WAND;
    wand.proto.Damage[0].DamageType = 2;  // fire
    bot.ranged = &wand;
    check(At(absorb, &ghursha, SHOOT_WAND) == 0.0f, "R6: a fire wand waits");
    check(At(absorb, &ghursha, RANGED_SHOT) == 0.0f, "R6: a ranged shot from a fire wand waits, auto-repeat or not");
    check(At(absorb, &ghursha, REPEATED_SHOT) == 0.0f, "R6: so does an auto-repeating one of any class");
    wand.proto.Damage[0].DamageType = 0;
    check(At(absorb, &ghursha, SHOOT_WAND) == 1.0f, "R6: a physical wand goes on");
    Item bow;
    bow.proto.SubClass = ITEM_SUBCLASS_WEAPON_BOW;
    bow.proto.Damage[0].DamageType = 2;
    bot.ranged = &bow;
    check(At(absorb, &ghursha, SHOOT_BOW) == 1.0f, "R6: a bow shot is physical whatever the bow");
    bot.ranged = nullptr;
    check(At(absorb, &erunak, SHADOW) == 1.0f, "R6: a shadow spell at anyone else goes on");
    ghursha.absorbing = false;
    check(At(absorb, &ghursha, SHADOW) == 1.0f, "R6: without Absorb Magic every spell goes on");
    ghursha.absorbing = true;
    bot.map = 0;
    check(At(absorb, &ghursha, SHADOW) == 1.0f, "no hold outside Throne of the Tides");
    bot.map = TOTT_MAP_ID;

    std::cout << "tott target multipliers: ok\n";
    return 0;
}
