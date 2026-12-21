// Patch 0094: TottStopsMagic comes from the applied module. The bot, its spells in progress, its pet and the units
// they aim at are game boundaries.
#include <cstdint>
#include <initializer_list>
#include <iostream>
#include <stdexcept>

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
    Unit* victim = nullptr;
    bool attackStopped = false;
    bool castsStopped = false;
    virtual ~Unit() = default;
    uint32 GetEntry() const { return entry; }
    bool HasAura(uint32 spell) const { return spell == SPELL_GHURSHA_ABSORB_MAGIC && absorbing; }
    Unit* GetVictim() const { return victim; }
    void AttackStop()
    {
        attackStopped = true;
        victim = nullptr;
    }
    void InterruptNonMeleeSpells(bool /*withDelayed*/) { castsStopped = true; }
};
struct Pet : Unit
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
    uint32 school = 0;  // as the core sets it: a wand shot carries its wand's school
    uint32 GetSpellSchoolMask() const { return school; }
};

struct Player : Unit
{
    uint32 map = TOTT_MAP_ID;
    Spell* current[CURRENT_MAX_SPELL] = {};
    bool interrupted[CURRENT_MAX_SPELL] = {};
    Pet* pet = nullptr;
    uint32 GetMapId() const { return map; }
    Spell* GetCurrentSpell(CurrentSpellTypes slot) const { return current[slot]; }
    void InterruptSpell(CurrentSpellTypes slot)
    {
        interrupted[slot] = true;
        current[slot] = nullptr;
    }
    Pet* GetPet() const { return pet; }
};

#include "TottStopsMagic.inc"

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

    // A pet's casts are its own: while Absorb Magic lasts it stops attacking him and drops what it is casting.
    Pet imp;
    bot.pet = &imp;
    imp.victim = &erunak;
    check(!TottStopsMagic(&bot, true) && !imp.attackStopped && !imp.castsStopped, "R6: a pet on anyone else goes on");
    imp.victim = &ghursha;
    check(TottStopsMagic(&bot, false) && !imp.attackStopped, "R6: a pet on him is found, and asking stops nothing");
    check(TottStopsMagic(&bot, true) && imp.attackStopped && imp.castsStopped,
          "R6: the pet stops attacking him and casting");

    std::cout << "tott stops magic: ok\n";
    return 0;
}
