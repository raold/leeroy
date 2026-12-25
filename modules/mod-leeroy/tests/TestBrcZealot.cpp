// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

// Corla's evolved zealot loses no cast to his own Shadow Strike. His script (CMakeLists.txt extracts it from Corla.cpp)
// runs against a creature and an event map that keep the core's rules: a cast is refused while another is in progress,
// and an event that has come out is gone until it is scheduled again.

#include "TestHarness.h"

#include <chrono>
#include <cstddef>
#include <cstdint>
#include <map>
#include <vector>

using namespace std::chrono_literals;

namespace
{
using uint32 = std::uint32_t;
using int32 = std::int32_t;
using Milliseconds = std::chrono::milliseconds;

constexpr uint32 NPC_EVOLVED_TWILIGHT_ZEALOT = 39987;
constexpr uint32 DATA_CORLA_HERALD_OF_TWILIGHT = 1;

enum ReactStates { REACT_PASSIVE, REACT_AGGRESSIVE };
enum UnitState { UNIT_STATE_CASTING };
enum EvadeReason { EVADE_REASON_OTHER };
enum class SelectTargetMethod { Random };

// Every random time is its shortest, or every one its longest.
class EventMap
{
public:
    explicit EventMap(bool longest) : _longest(longest) { }

    void ScheduleEvent(uint32 eventId, Milliseconds time) { _events.emplace(_time + time, eventId); }
    void Repeat(Milliseconds least, Milliseconds most) { ScheduleEvent(_last, _longest ? most : least); }
    void Update(uint32 diff) { _time += Milliseconds(diff); }
    uint32 ExecuteEvent()
    {
        auto const next = _events.begin();
        if (next == _events.end() || next->first > _time)
            return 0;
        _last = next->second;
        _events.erase(next);
        return _last;
    }

private:
    bool _longest;
    Milliseconds _time = 0ms;
    uint32 _last = 0;
    std::multimap<Milliseconds, uint32> _events;
};

struct WorldObject { };
struct Unit : WorldObject { };
struct InstanceScript;
struct ScriptedAI;

struct Cast
{
    uint32 spell;
    uint32 at;
};

struct Creature : Unit
{
    ScriptedAI* AI() { return nullptr; }
    InstanceScript* GetInstanceScript() { return nullptr; }
    bool IsInCombat() const { return true; }
    bool HasUnitState(UnitState) const { return now < castEnds; }
    void SetReactState(ReactStates) { }
    void RemoveAllAuras() { }
    void UpdateEntry(uint32) { }

    bool IsAIEnabled = true;
    bool longest = false;
    uint32 now = 0;
    uint32 castEnds = 0;
    std::vector<Cast> begun;
    std::vector<Cast> refused;
};

struct InstanceScript
{
    Creature* GetCreature(uint32) { return nullptr; }
};

uint32 CastTime(uint32 spell);

struct ScriptedAI
{
    explicit ScriptedAI(Creature* creature) : me(creature), events(creature->longest) { }
    virtual ~ScriptedAI() = default;
    virtual void EnterEvadeMode(EvadeReason) { }
    virtual void JustEngagedWith(Unit*) { }
    virtual void IsSummonedBy(WorldObject*) { }
    virtual void DoAction(int32) { }
    virtual void UpdateAI(uint32) { }

    bool UpdateVictim() { return true; }
    void DoZoneInCombat() { }
    void DoMeleeAttackIfReady() { }
    Unit* SelectTarget(SelectTargetMethod, uint32, float, bool) { return &victim; }

    void DoCast(Unit*, uint32 spell, bool triggered = false)
    {
        if (!triggered && me->HasUnitState(UNIT_STATE_CASTING))
        {
            me->refused.push_back({ spell, me->now });
            return;
        }
        me->begun.push_back({ spell, me->now });
        if (!triggered)
            me->castEnds = me->now + CastTime(spell);
    }
    void DoCastSelf(uint32 spell, bool triggered = false) { DoCast(me, spell, triggered); }
    void DoCastVictim(uint32 spell, bool triggered = false) { DoCast(&victim, spell, triggered); }
    void DoCastAOE(uint32 spell, bool triggered = false) { DoCast(nullptr, spell, triggered); }

    Creature* me;
    EventMap events;
    Unit victim;
};

#include "CorlaNames.inc"
#include "CorlaZealot.inc"

constexpr uint32 ShadowStrikeMs = 3000;

// Shadow Strike is his only spell with a cast time (spell_dbc of 82362, 76522, 76524 and 76561).
uint32 CastTime(uint32 spell)
{
    return spell == SPELL_SHADOW_STRIKE ? ShadowStrikeMs : 0;
}

// A minute from the moment he evolves, in updates of `tick` ms.
Creature Evolved(bool longest, uint32 tick)
{
    Creature zealot;
    zealot.longest = longest;
    npc_corla_twilight_zealot ai(&zealot);
    ai.DoAction(ACTION_EVOLVE);
    while (zealot.now < 60000)
    {
        zealot.now += tick;
        ai.UpdateAI(tick);
    }
    return zealot;
}

std::vector<uint32> TimesOf(std::vector<Cast> const& casts, uint32 spell)
{
    std::vector<uint32> times;
    for (Cast const& cast : casts)
        if (cast.spell == spell)
            times.push_back(cast.at);
    return times;
}
}

// Force Blast is due 2 s and Gravity Strike 3 s after he evolves, both during his first Shadow Strike.
LEEROY_TEST(BrcZealot_WhatFallsDueDuringShadowStrikeComesAfterIt)
{
    for (bool const longest : { false, true })
        for (uint32 const tick : { 50u, 100u, 250u })
        {
            Creature const zealot = Evolved(longest, tick);
            std::vector<uint32> const strikes = TimesOf(zealot.begun, SPELL_SHADOW_STRIKE);
            CHECK(!strikes.empty() && strikes.front() < 2000);
            uint32 const over = strikes.empty() ? 0 : strikes.front() + ShadowStrikeMs;
            for (uint32 const spell : { uint32(SPELL_FORCE_BLAST), uint32(SPELL_GRAVITY_STRIKE) })
            {
                std::vector<uint32> const times = TimesOf(zealot.begun, spell);
                CHECK_EQ(times.empty() ? 0u : times.front(), over);
            }
        }
}

LEEROY_TEST(BrcZealot_NoCastIsRefusedInAMinute)
{
    for (bool const longest : { false, true })
        for (uint32 const tick : { 50u, 100u, 250u })
        {
            Creature const zealot = Evolved(longest, tick);
            CHECK_EQ(zealot.refused.size(), std::size_t(0));
            for (uint32 const spell : { uint32(SPELL_GRIEVOUS_WHIRL), uint32(SPELL_SHADOW_STRIKE),
                uint32(SPELL_FORCE_BLAST), uint32(SPELL_GRAVITY_STRIKE) })
                CHECK(TimesOf(zealot.begun, spell).size() >= 3);
        }
}
