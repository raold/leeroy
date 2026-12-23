/*
 * This file is part of the TrinityCore Project. See AUTHORS file for Copyright information
 *
 * This program is free software; you can redistribute it and/or modify it
 * under the terms of the GNU General Public License as published by the
 * Free Software Foundation; either version 2 of the License, or (at your
 * option) any later version.
 *
 * This program is distributed in the hope that it will be useful, but WITHOUT
 * ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or
 * FITNESS FOR A PARTICULAR PURPOSE. See the GNU General Public License for
 * more details.
 *
 * You should have received a copy of the GNU General Public License along
 * with this program. If not, see <http://www.gnu.org/licenses/>.
 */

// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
// Modified 2026-12: an AzerothCore port of the Cataclysm Preservation Project's boss_ozruk.cpp.
// Left out: the heroic Paralyze and Rupture (map 725 has only its normal mode here).
// Not CPP's: the Bouncer Spikes stand round Ozruk instead of riding him, since his vehicle is not in 3.3.5: one for
// each of its eight seats, 3 yd off and following him.

#include "Boss.h"
#include "../CppCompat.h"
#include "CreatureScript.h"
#include "InstanceScript.h"
#include "LeeroyStonecorePolicy.h"
#include "MotionMaster.h"
#include "ScriptedCreature.h"
#include "SpellScript.h"
#include "SpellScriptLoader.h"
#include "TemporarySummon.h"

#include <array>

namespace Leeroy::Stonecore
{
namespace
{
enum Spells : uint32
{
    // Ozruk
    SPELL_ELEMENTIUM_BULWARK = 78939,
    SPELL_GROUND_SLAM = 78903,
    SPELL_ELEMENTIUM_SPIKE_SHIELD = 78835,
    SPELL_ELEMENTIUM_SPIKE_SHIELD_DAMAGE = 78859,
    SPELL_SHATTER = 78807,
    SPELL_ENRAGE = 80467
};

enum Texts
{
    SAY_AGGRO = 0,
    SAY_ELEMENTIUM_BULWARK = 1,
    SAY_ELEMENTIUM_SPIKE_SHIELD = 2,
    SAY_ENRAGE = 3,
    SAY_DEATH = 4
};

enum Events
{
    EVENT_ELEMENTIUM_BULWARK = 1,
    EVENT_GROUND_SLAM,
    EVENT_ELEMENTIUM_SPIKE_SHIELD,
    EVENT_SHATTER,
    EVENT_ENRAGE
};

constexpr uint32 BouncerSpikeLifeMs = 10000;
}

struct boss_ozruk : public StonecoreBossAI
{
    explicit boss_ozruk(Creature* creature) : StonecoreBossAI(creature, DATA_OZRUK) { }

    void Reset() override
    {
        StonecoreBossAI::Reset();
        _enraged = false;
    }

    void JustEngagedWith(Unit* who) override
    {
        StonecoreBossAI::JustEngagedWith(who);
        Talk(SAY_AGGRO, who);

        events.ScheduleEvent(EVENT_ELEMENTIUM_BULWARK, 5s);
        events.ScheduleEvent(EVENT_GROUND_SLAM, 10s);
        events.ScheduleEvent(EVENT_ELEMENTIUM_SPIKE_SHIELD, 13s);
    }

    void EnterEvadeMode(EvadeReason why) override
    {
        StonecoreBossAI::EnterEvadeMode(why);
        Cpp::DespawnAtEvade(me);
    }

    void JustDied(Unit* killer) override
    {
        StonecoreBossAI::JustDied(killer);
        Talk(SAY_DEATH, killer);
    }

    // CPP's: the spikes stand by him, they do not join the fight.
    void JustSummoned(Creature* summon) override
    {
        summons.Summon(summon);
    }

    void DamageTaken(Unit* attacker, uint32& damage, DamageEffectType damagetype,
        SpellSchoolMask damageSchoolMask) override
    {
        StonecoreBossAI::DamageTaken(attacker, damage, damagetype, damageSchoolMask);
        if (me->HealthBelowPctDamaged(25, damage) && !_enraged)
        {
            events.ScheduleEvent(EVENT_ENRAGE, 1ms);
            _enraged = true;
        }
    }

    void UpdateAI(uint32 diff) override
    {
        if (!UpdateVictim())
            return;

        events.Update(diff);

        if (me->HasUnitState(UNIT_STATE_CASTING))
            return;

        while (uint32 eventId = events.ExecuteEvent())
        {
            switch (eventId)
            {
                case EVENT_ELEMENTIUM_BULWARK:
                    DoCastSelf(SPELL_ELEMENTIUM_BULWARK);
                    Talk(SAY_ELEMENTIUM_BULWARK);
                    break;
                case EVENT_GROUND_SLAM:
                    DoCastSelf(SPELL_GROUND_SLAM);
                    break;
                case EVENT_ELEMENTIUM_SPIKE_SHIELD:
                    DoCastSelf(SPELL_ELEMENTIUM_SPIKE_SHIELD);
                    Talk(SAY_ELEMENTIUM_SPIKE_SHIELD);
                    events.ScheduleEvent(EVENT_SHATTER, 10s);
                    break;
                case EVENT_SHATTER:
                    summons.DespawnEntry(NPC_BOUNCER_SPIKE);
                    me->SetReactState(REACT_AGGRESSIVE);
                    DoCastSelf(SPELL_SHATTER);
                    events.ScheduleEvent(EVENT_ELEMENTIUM_BULWARK, 4s, 6s);
                    events.ScheduleEvent(EVENT_GROUND_SLAM, 7s, 9s);
                    events.ScheduleEvent(EVENT_ELEMENTIUM_SPIKE_SHIELD, 10s, 12s);
                    break;
                case EVENT_ENRAGE:
                    DoCastSelf(SPELL_ENRAGE);
                    Talk(SAY_ENRAGE);
                    break;
                default:
                    break;
            }

            if (me->HasUnitState(UNIT_STATE_CASTING))
                return;
        }

        DoMeleeAttackIfReady();
    }

private:
    bool _enraged = false;
};

// 78835 - Elementium Spike Shield: the spikes round him, one at each of the policy's angles.
class spell_ozruk_elementium_spike_shield : public SpellScript
{
    PrepareSpellScript(spell_ozruk_elementium_spike_shield);

    void HandleBouncerSpikes()
    {
        Unit* caster = GetCaster();
        if (!caster)
            return;

        for (float angle : BouncerSpikeAngles())
        {
            Creature* spike = caster->SummonCreature(NPC_BOUNCER_SPIKE, caster->GetPosition(), TEMPSUMMON_TIMED_DESPAWN,
                BouncerSpikeLifeMs);
            if (!spike)
                continue;

            spike->SetReactState(REACT_PASSIVE);
            spike->GetMotionMaster()->MoveFollow(caster, BouncerSpikeDistance, angle);
        }
    }

    void Register() override
    {
        OnCast += SpellCastFn(spell_ozruk_elementium_spike_shield::HandleBouncerSpikes);
    }
};

void RegisterOzruk()
{
    RegisterStonecoreCreatureAI(boss_ozruk);
    RegisterSpellScript(spell_ozruk_elementium_spike_shield);
}
}
