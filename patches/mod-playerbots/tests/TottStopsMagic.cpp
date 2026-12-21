// Patch 0094: TottStopsMagic, the minion hold under Absorb Magic, and the trigger and action that run them come from
// the applied module. The bot, its spells in progress, its pets and guardians, its attackers, the units they stand for
// and the fork's minion hold are game boundaries.
#include <cstdint>
#include <initializer_list>
#include <iostream>
#include <stdexcept>
#include <vector>

#include "TOTTRules.h"

using uint32 = std::uint32_t;

namespace
{
void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "tott stops magic regression: " << what << "\n";
    throw std::runtime_error(what);
}
}  // namespace

enum CurrentSpellTypes
{
    CURRENT_MELEE_SPELL = 0,
    CURRENT_GENERIC_SPELL = 1,
    CURRENT_CHANNELED_SPELL = 2,
    CURRENT_AUTOREPEAT_SPELL = 3,
    CURRENT_MAX_SPELL = 4
};

struct Unit
{
    uint32 entry = 0;
    bool absorbing = false;
    virtual ~Unit() = default;
    uint32 GetEntry() const { return entry; }
    bool HasAura(uint32 spell) const { return spell == SPELL_GHURSHA_ABSORB_MAGIC && absorbing; }
};

struct SpellCastTargets
{
    Unit* unit = nullptr;
    Unit* GetUnitTarget() const { return unit; }
};
struct Spell
{
    SpellCastTargets m_targets;
    uint32 school = 0;  // as the core sets it: a wand shot carries its wand's school
    uint32 GetSpellSchoolMask() const { return school; }
};

// A creature's guid carries its entry; the unit is what the map finds for it.
struct ObjectGuid
{
    uint32 entry = 0;
    Unit* unit = nullptr;
    uint32 GetEntry() const { return entry; }
};
using GuidVector = std::vector<ObjectGuid>;

struct Player : Unit
{
    uint32 map = TOTT_MAP_ID;
    Spell* current[CURRENT_MAX_SPELL] = {};
    bool interrupted[CURRENT_MAX_SPELL] = {};
    bool withDelayed = false;
    GuidVector attackers;
    bool minion = false;  // a pet or guardian with pet controls
    bool passive = false;
    uint32 GetMapId() const { return map; }
    Spell* GetCurrentSpell(CurrentSpellTypes slot) const { return current[slot]; }
    void InterruptSpell(CurrentSpellTypes slot, bool delayedToo = true)
    {
        interrupted[slot] = true;
        withDelayed = delayedToo;
        current[slot] = nullptr;
    }
};

int lookups = 0;
namespace ObjectAccessor
{
Unit* GetUnit(Unit const& /*on*/, ObjectGuid const& guid)
{
    ++lookups;
    return guid.unit;
}
}  // namespace ObjectAccessor

// The fork's hold, for the one minion the fake bot can have: passive while held, its own stance back after.
namespace EncounterHelpers
{
struct SavedMinionStance
{
    bool passive;
};
bool HasControllableMinion(Player* bot) { return bot->minion; }
bool IsMinionStanceWrongForHold(Player* bot, bool isHeld) { return bot->minion && bot->passive != isHeld; }
bool SetMinionStancesForHold(Player* bot, bool isHeld, std::vector<SavedMinionStance>& savedStances)
{
    if (!isHeld)
    {
        bool const restored = bot->minion && !savedStances.empty();
        if (restored)
            bot->passive = savedStances.front().passive;
        savedStances.clear();
        return restored;
    }
    if (!bot->minion || bot->passive)
        return false;
    savedStances.push_back({bot->passive});
    bot->passive = true;
    return true;
}
}  // namespace EncounterHelpers

#define AI_VALUE_REF(type, name) (bot->attackers)
struct Event
{
};
class TottAbsorbMagicTrigger
{
public:
    explicit TottAbsorbMagicTrigger(Player* player) : bot(player) {}
    bool IsActive();

private:
    Player* bot;
};
class TottStopMagicAction
{
public:
    explicit TottStopMagicAction(Player* player) : bot(player) {}
    bool Execute(Event event);
    bool isUseful();

private:
    Player* bot;
    std::vector<EncounterHelpers::SavedMinionStance> _heldMinions;
};

#include "TottAbsorbing.inc"
#include "TottStopsMagic.inc"
#include "TottHoldsMinions.inc"
#include "TottAbsorbMagicTrigger.inc"
#include "TottStopMagicExecute.inc"
#include "TottStopMagicUseful.inc"

namespace
{
constexpr uint32 PHYSICAL = 1;
constexpr uint32 FIRE = 4;
constexpr uint32 SHADOW = 32;

Spell At(Unit* target, uint32 school)
{
    Spell spell;
    spell.m_targets.unit = target;
    spell.school = school;
    return spell;
}
}  // namespace

int main()
{
    Player bot;
    Unit ghursha;
    ghursha.entry = NPC_MINDBENDER_GHURSHA;
    ghursha.absorbing = true;
    Unit erunak;
    erunak.entry = NPC_ERUNAK_STONESPEAKER;

    // R6: Absorb Magic comes up while magic is already on its way: a cast in flight, a channel ticking, a wand
    // auto-repeating. Each lands as a heal, so the bot ends it.
    check(!TottStopsMagic(&bot, false), "nothing under way, nothing to stop");
    Spell bolt = At(&ghursha, SHADOW);
    bot.current[CURRENT_GENERIC_SPELL] = &bolt;
    check(TottStopsMagic(&bot, false), "R6: a shadow bolt being cast at him is found");
    check(bot.current[CURRENT_GENERIC_SPELL] == &bolt, "R6: asking does not stop it");
    check(TottStopsMagic(&bot, true) && bot.interrupted[CURRENT_GENERIC_SPELL], "R6: a cast in flight is stopped");
    check(bot.withDelayed, "R6: a bolt already on its way while still the bot's current spell is dropped too");
    check(!TottStopsMagic(&bot, false), "R6: once stopped, nothing is left");

    Spell flay = At(&ghursha, SHADOW);
    bot.current[CURRENT_CHANNELED_SPELL] = &flay;
    check(TottStopsMagic(&bot, true) && bot.interrupted[CURRENT_CHANNELED_SPELL], "R6: a channel at him is stopped");
    Spell wand = At(&ghursha, FIRE);
    bot.current[CURRENT_AUTOREPEAT_SPELL] = &wand;
    check(TottStopsMagic(&bot, true) && bot.interrupted[CURRENT_AUTOREPEAT_SPELL],
          "R6: a fire wand already auto-repeating at him is stopped");

    bot.interrupted[CURRENT_AUTOREPEAT_SPELL] = false;
    Spell bow = At(&ghursha, PHYSICAL);
    bot.current[CURRENT_AUTOREPEAT_SPELL] = &bow;
    check(!TottStopsMagic(&bot, true) && !bot.interrupted[CURRENT_AUTOREPEAT_SPELL], "R6: a bow keeps shooting");
    bot.current[CURRENT_AUTOREPEAT_SPELL] = nullptr;
    Spell strike = At(&ghursha, PHYSICAL);
    bot.current[CURRENT_GENERIC_SPELL] = &strike;
    check(!TottStopsMagic(&bot, false), "R6: a physical cast at him goes on");
    Spell elsewhere = At(&erunak, SHADOW);
    bot.current[CURRENT_GENERIC_SPELL] = &elsewhere;
    check(!TottStopsMagic(&bot, false), "R6: magic at anyone else goes on");
    Spell plain = At(&ghursha, SHADOW);
    bot.current[CURRENT_GENERIC_SPELL] = &plain;
    ghursha.absorbing = false;
    check(!TottStopsMagic(&bot, false), "R6: without Absorb Magic his magic goes on");
    ghursha.absorbing = true;
    bot.map = 0;
    check(!TottStopsMagic(&bot, false), "nothing is stopped outside Throne of the Tides");
    bot.map = TOTT_MAP_ID;
    bot.current[CURRENT_GENERIC_SPELL] = nullptr;

    // m2: while Absorb Magic is on Ghur'sha, the bot's pets and guardians hold. He is read off the bot's attackers,
    // and only his own guid is looked up.
    bot.attackers = {ObjectGuid{NPC_ERUNAK_STONESPEAKER, &erunak}, ObjectGuid{NPC_MINDBENDER_GHURSHA, &ghursha}};
    lookups = 0;
    check(TottHoldsMinions(&bot, bot.attackers), "m2: Absorb Magic on Ghur'sha among the attackers: minions hold");
    check(lookups == 1, "m2: only his guid is looked up");
    ghursha.absorbing = false;
    check(!TottHoldsMinions(&bot, bot.attackers), "m2: without Absorb Magic they fight");
    ghursha.absorbing = true;
    check(!TottHoldsMinions(&bot, {ObjectGuid{NPC_ERUNAK_STONESPEAKER, &erunak}}), "m2: nor while he is no attacker");
    bot.map = 0;
    check(!TottHoldsMinions(&bot, bot.attackers), "m2: no hold outside Throne of the Tides");
    bot.map = TOTT_MAP_ID;

    // m2: the trigger and the action hold a pet for the window and give its stance back after; a pet its owner left
    // passive stays as it is.
    TottAbsorbMagicTrigger trigger(&bot);
    TottStopMagicAction action(&bot);
    bot.minion = true;
    ghursha.absorbing = false;
    check(!trigger.IsActive() && !action.isUseful(), "m2: no Absorb Magic, a pet in its own stance: nothing to do");
    ghursha.absorbing = true;
    check(trigger.IsActive() && action.isUseful(), "m2: Absorb Magic comes up: the pet is to hold");
    check(action.Execute(Event()) && bot.passive, "m2: the pet holds, passive");
    check(!trigger.IsActive(), "m2: held, nothing more to do");
    ghursha.absorbing = false;
    check(trigger.IsActive() && action.isUseful(), "m2: Absorb Magic ends: the pet's stance is to come back");
    check(action.Execute(Event()) && !bot.passive, "m2: the pet gets its own stance back");
    check(!trigger.IsActive() && !action.isUseful(), "m2: the hold is over");
    bot.passive = true;
    check(!action.isUseful(), "m2: a pet its owner left passive is not the hold's to change");
    check(!action.Execute(Event()) && bot.passive, "m2: it stays passive");
    bot.passive = false;
    bot.minion = false;
    ghursha.absorbing = true;
    Spell late = At(&ghursha, SHADOW);
    bot.current[CURRENT_GENERIC_SPELL] = &late;
    check(trigger.IsActive() && action.isUseful(), "R6: magic under way at him sets it off, with no pet");
    check(action.Execute(Event()) && !bot.current[CURRENT_GENERIC_SPELL], "R6: and the action stops it");

    std::cout << "tott stops magic: ok\n";
    return 0;
}
