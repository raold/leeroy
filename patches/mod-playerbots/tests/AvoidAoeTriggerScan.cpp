// Game boundaries only. AvoidAoeAction::AvoidUnitWithDamageAura comes from the applied module.
#include <cmath>
#include <cstdint>
#include <ctime>
#include <initializer_list>
#include <iostream>
#include <list>
#include <map>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

using uint32 = std::uint32_t;

void check(bool pass, char const* what)
{
    if (!pass)
        throw std::runtime_error(std::string("avoid aoe trigger scan regression: ") + what);
}

uint32 getMSTime() { return 100000; }

constexpr int MAX_SPELL_EFFECTS = 3;
constexpr int LOCALE_enUS = 0;
constexpr uint32 LANG_UNIVERSAL = 0;
constexpr uint32 UNIT_FLAG_NOT_SELECTABLE = 0x02000000;
constexpr uint32 SPELL_EFFECT_SCHOOL_DAMAGE = 2;
constexpr uint32 SPELL_EFFECT_APPLY_AURA = 6;
enum AuraType
{
    SPELL_AURA_PERIODIC_TRIGGER_SPELL = 23,
    SPELL_AURA_PERIODIC_TRIGGER_SPELL_WITH_VALUE = 227
};

struct SpellEffectInfo
{
    uint32 Effect = 0;
    uint32 TriggerSpell = 0;
    float radius = 0.0f;
    float CalcRadius() const { return radius; }
};
struct SpellInfo
{
    uint32 Id = 0;
    SpellEffectInfo Effects[MAX_SPELL_EFFECTS];
    char const* SpellName[1] = {"hazard"};
};
struct SpellMgr
{
    std::map<uint32, SpellInfo> spells;
    SpellInfo const* GetSpellInfo(uint32 id) const
    {
        auto const found = spells.find(id);
        return found == spells.end() ? nullptr : &found->second;
    }
};
SpellMgr spellStore;
SpellMgr* const sSpellMgr = &spellStore;

struct PlayerbotAIConfig
{
    std::set<uint32> AoeAvoidSpellWhitelist;
    float MaxAoeAvoidRadius = 15.0f;
    bool TellWhenAvoidAoe = false;
};
PlayerbotAIConfig sPlayerbotAIConfig;

struct Position
{
    float x = 0.0f, y = 0.0f;
};
struct AuraEffect
{
    SpellInfo const* spell = nullptr;
    unsigned index = 0;
    SpellInfo const* GetSpellInfo() const { return spell; }
    unsigned GetEffIndex() const { return index; }
};
using ObjectGuid = int;
using GuidVector = std::vector<ObjectGuid>;
struct Unit
{
    using AuraEffectList = std::list<AuraEffect*>;
    Position at;
    bool selectable = false;
    AuraEffectList periodicTrigger;
    AuraEffectList periodicTriggerWithValue;
    bool IsInWorld() const { return true; }
    bool HasUnitFlag(uint32 flag) const { return flag == UNIT_FLAG_NOT_SELECTABLE && !selectable; }
    AuraEffectList const& GetAuraEffectsByType(AuraType type) const
    {
        return type == SPELL_AURA_PERIODIC_TRIGGER_SPELL ? periodicTrigger : periodicTriggerWithValue;
    }
    Position GetPosition() const { return at; }
};
struct Player
{
    Position at;
    int says = 0;
    float GetDistance(Unit const* unit) const { return std::hypot(at.x - unit->at.x, at.y - unit->at.y); }
    void Say(std::string const&, uint32) { ++says; }
};
struct PlayerbotAI
{
    std::map<ObjectGuid, Unit*> units;
    Unit* GetUnit(ObjectGuid guid)
    {
        auto const found = units.find(guid);
        return found == units.end() ? nullptr : found->second;
    }
};
#define AI_VALUE(type, name) this->possibleTriggers

class AvoidAoeAction
{
public:
    bool AvoidUnitWithDamageAura();
    // MovementAction::FleePosition: refused while the last flee's 1 s interval runs, else moves away from pos.
    bool FleePosition(Position pos, float radius)
    {
        fleesFrom.push_back(pos);
        fleeRadius = radius;
        return !refuseFlee;
    }
    Player* bot = nullptr;
    PlayerbotAI* botAI = nullptr;
    GuidVector possibleTriggers; // the cached "possible triggers" value
    std::vector<Position> fleesFrom;
    float fleeRadius = 0.0f;
    bool refuseFlee = false;
    time_t lastTellTimer = 0;
    int lastMoveTimer = 0;
};
#include "AvoidUnitWithDamageAura.inc"

namespace
{
constexpr uint32 SPELL_FIRE_AURA = 1000;     // the trigger NPC's periodic aura
constexpr uint32 SPELL_FIRE_DAMAGE = 1001;   // what it triggers: school damage, 8 yd
constexpr uint32 SPELL_WREATH_AURA = 2000;   // a whitelisted hazard (Flame Wreath: never run from it)
constexpr uint32 SPELL_WREATH_DAMAGE = 29946;
constexpr uint32 SPELL_WIDE_AURA = 3000;     // a hazard wider than MaxAoeAvoidRadius
constexpr uint32 SPELL_WIDE_DAMAGE = 3001;

void AddDamageSpell(uint32 auraId, uint32 damageId, float radius)
{
    SpellInfo aura;
    aura.Id = auraId;
    aura.Effects[0].Effect = SPELL_EFFECT_APPLY_AURA;
    aura.Effects[0].TriggerSpell = damageId;
    spellStore.spells[auraId] = aura;
    SpellInfo damage;
    damage.Id = damageId;
    damage.Effects[0].Effect = SPELL_EFFECT_SCHOOL_DAMAGE;
    damage.Effects[0].radius = radius;
    spellStore.spells[damageId] = damage;
}

struct Scene
{
    Player bot;
    PlayerbotAI ai;
    AvoidAoeAction action;
    std::list<Unit> units;
    std::list<AuraEffect> effects;
    Scene()
    {
        action.bot = &bot;
        action.botAI = &ai;
    }
    // A unit standing at (x, y) whose periodic aura triggers auraId's spell; selectable if a boss or an add.
    void Add(float x, float y, uint32 auraId, bool selectable = false)
    {
        units.push_back({});
        Unit& unit = units.back();
        unit.at = {x, y};
        unit.selectable = selectable;
        if (auraId)
        {
            effects.push_back({spellStore.GetSpellInfo(auraId), 0});
            unit.periodicTrigger.push_back(&effects.back());
        }
        ObjectGuid const guid = static_cast<ObjectGuid>(units.size());
        ai.units[guid] = &unit;
        action.possibleTriggers.push_back(guid);
    }
};

bool FledFrom(Scene const& scene, float x, float y)
{
    return scene.action.fleesFrom.size() == 1 && scene.action.fleesFrom.front().x == x &&
           scene.action.fleesFrom.front().y == y;
}
}

int main()
{
    AddDamageSpell(SPELL_FIRE_AURA, SPELL_FIRE_DAMAGE, 8.0f);
    AddDamageSpell(SPELL_WREATH_AURA, SPELL_WREATH_DAMAGE, 8.0f);
    AddDamageSpell(SPELL_WIDE_AURA, SPELL_WIDE_DAMAGE, 30.0f);
    sPlayerbotAIConfig.AoeAvoidSpellWhitelist = {SPELL_WREATH_DAMAGE};

    {
        // The cached trigger list still holds a unit that has since turned selectable (a boss, an add). The bot
        // stands in fire beside it: it still moves out of the fire.
        Scene scene;
        scene.Add(2.0f, 0.0f, SPELL_FIRE_AURA, true);
        scene.Add(3.0f, 0.0f, SPELL_FIRE_AURA);
        check(scene.action.AvoidUnitWithDamageAura(), "fire beside a selectable unit: the dodge reports success");
        check(FledFrom(scene, 3.0f, 0.0f), "fire beside a selectable unit: flees from the fire");
        check(scene.action.fleeRadius == 8.0f, "flees with the triggered spell's radius");
    }
    {
        // A whitelisted hazard (one to stand still in) comes first in the list: the fire after it still counts.
        Scene scene;
        scene.Add(1.0f, 0.0f, SPELL_WREATH_AURA);
        scene.Add(-4.0f, 0.0f, SPELL_FIRE_AURA);
        check(scene.action.AvoidUnitWithDamageAura(), "fire after a whitelisted hazard: the dodge reports success");
        check(FledFrom(scene, -4.0f, 0.0f), "fire after a whitelisted hazard: flees from the fire, never the wreath");
    }
    {
        // Two fires: one flee is enough for the tick, and it is reported, so no other action runs over it.
        Scene scene;
        scene.Add(1.0f, 0.0f, SPELL_FIRE_AURA);
        scene.Add(0.0f, 2.0f, SPELL_FIRE_AURA);
        check(scene.action.AvoidUnitWithDamageAura(), "two fires: the dodge reports success");
        check(FledFrom(scene, 1.0f, 0.0f), "two fires: one flee, from the first");
    }
    {
        // A refused flee (the last flee's interval still runs) is no dodge: the scan goes on and reports none.
        Scene scene;
        scene.Add(1.0f, 0.0f, SPELL_FIRE_AURA);
        scene.Add(0.0f, 2.0f, SPELL_FIRE_AURA);
        scene.action.refuseFlee = true;
        check(!scene.action.AvoidUnitWithDamageAura(), "refused flees: no dodge reported");
        check(scene.action.fleesFrom.size() == 2, "refused flees: every fire is tried");
    }
    {
        // Out of every radius, only too-wide or whitelisted hazards, or only selectable units: nothing to dodge.
        Scene scene;
        scene.Add(20.0f, 0.0f, SPELL_FIRE_AURA);
        scene.Add(1.0f, 0.0f, SPELL_WIDE_AURA);
        scene.Add(1.0f, 1.0f, SPELL_WREATH_AURA);
        scene.Add(0.5f, 0.0f, SPELL_FIRE_AURA, true);
        scene.Add(0.0f, 0.5f, 0);
        check(!scene.action.AvoidUnitWithDamageAura(), "nothing to dodge: no dodge reported");
        check(scene.action.fleesFrom.empty(), "nothing to dodge: no flee");
    }
    std::cout << "avoid aoe trigger scan production-method regressions passed\n";
}
