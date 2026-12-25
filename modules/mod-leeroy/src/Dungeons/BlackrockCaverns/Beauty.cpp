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
// Modified 2026-12: an AzerothCore port of the Cataclysm Preservation Project's boss_beauty.cpp.
// Left out: her two sounds, which 3.3.5a doesn't have.

#include "Boss.h"
#include "CreatureScript.h"
#include "MotionMaster.h"
#include "ObjectAccessor.h"
#include "SpellAuraEffects.h"
#include "SpellInfo.h"
#include "SpellScript.h"
#include "SpellScriptLoader.h"

namespace Leeroy::Brc
{
namespace
{
enum BeautySpells
{
    SPELL_TERRIFYING_ROAR = 76028,
    SPELL_BERSERKER_CHARGE = 76030,
    SPELL_MAGMA_SPIT = 76031,
    SPELL_FLAMEBREAK = 76032,

    // Lucky, Spot and Buster
    SPELL_LAVA_DROOL = 76628,
    SPELL_LITTLE_BIG_FLAME_BREATH = 76665,

    // The player she spat at
    SPELL_MAGMA_SPIT_MISSILE_1 = 76058,
    SPELL_MAGMA_SPIT_MISSILE_2 = 76072,
    SPELL_MAGMA_SPIT_MISSILE_3 = 76074,
    SPELL_MAGMA_SPIT_MISSILE_4 = 76076,
    SPELL_MAGMA_BLAST = 76070  // what each missile triggers where it lands (the spell data's); named for the dojo
};

enum BeautyEvents
{
    EVENT_TERRIFYING_ROAR = 1,
    EVENT_BERSERKER_CHARGE,
    EVENT_MAGMA_SPIT,
    EVENT_FLAMEBREAK,

    EVENT_LAVA_DROOL,
    EVENT_LITTLE_BIG_FLAME_BREATH
};

Position const LuckyPos = { 116.337f, 567.625f, 76.4501f, 3.49996f };
Position const SpotPos = { 124.778f, 577.594f, 76.425f, 6.00992f };
Position const BusterPos = { 116.316f, 592.533f, 76.2866f, 4.00554f };
Position const RuntyPos = { 84.4645f, 612.958f, 76.8778f, 0.0431063f };

struct boss_beauty : public Cpp::Appearing<CavernsBossAI>
{
    explicit boss_beauty(Creature* creature) : Appearing(creature, DATA_BEAUTY) { }

    // CPP calls her puppies at each reset. Our core resets a boss on evading too, just before she leaves.
    void OnAppear() override
    {
        CallPuppy(NPC_LUCKY, LuckyPos);
        CallPuppy(NPC_SPOT, SpotPos);
        if (!IsHeroic())
            CallPuppy(NPC_BUSTER, BusterPos);
        DoSummon(NPC_RUNTY, RuntyPos);
    }

    void JustEngagedWith(Unit* who) override
    {
        CavernsBossAI::JustEngagedWith(who);
        events.ScheduleEvent(EVENT_BERSERKER_CHARGE, 15s);
        events.ScheduleEvent(EVENT_FLAMEBREAK, 21s);
        events.ScheduleEvent(EVENT_TERRIFYING_ROAR, 36s);
        events.ScheduleEvent(EVENT_MAGMA_SPIT, 10s);

        for (ObjectGuid const& guid : summons)
            if (Creature* puppy = ObjectAccessor::GetCreature(*me, guid))
                if (puppy->GetEntry() != NPC_RUNTY && !puppy->IsInCombat() && puppy->IsAIEnabled)
                    puppy->AI()->DoZoneInCombat();
    }

    void ExecuteEvent(uint32 eventId) override
    {
        switch (eventId)
        {
            case EVENT_MAGMA_SPIT:
                if (Unit* target = SelectTarget(SelectTargetMethod::Random, 0, 100.0f, true, true, -SPELL_MAGMA_SPIT))
                    DoCast(target, SPELL_MAGMA_SPIT);
                events.Repeat(7s, 9s);
                break;
            case EVENT_BERSERKER_CHARGE:
                if (Unit* target = SelectTarget(SelectTargetMethod::MaxDistance, 0, 100.0f, true))
                    DoCast(target, SPELL_BERSERKER_CHARGE);
                events.Repeat(15s, 21s);
                break;
            case EVENT_FLAMEBREAK:
                DoCastAOE(SPELL_FLAMEBREAK);
                events.Repeat(15s, 21s);
                break;
            case EVENT_TERRIFYING_ROAR:
                DoCastAOE(SPELL_TERRIFYING_ROAR);
                events.Repeat(31s, 33s);
                break;
            default:
                break;
        }
    }

private:
    void CallPuppy(uint32 entry, Position const& pos)
    {
        if (Creature* puppy = DoSummon(entry, pos))
            puppy->GetMotionMaster()->MoveRandom(5.0f);
    }
};

// Lucky, Spot and Buster. On normal they can be pulled one by one, without her.
struct npc_beauty_puppy : public ScriptedAI
{
    using ScriptedAI::ScriptedAI;

    // CPP keeps a puppy from calling for help (SetNoCallAssistance in its constructor); here its template's
    // CREATURE_FLAG_EXTRA_DONT_CALL_ASSISTANCE does, as the core clears the other whenever a fight or a target ends.
    // As a summon in an instance it never calls periodically either (Creature::CanPeriodicallyCallForAssistance).
    void Reset() override
    {
        events.Reset();
    }

    void JustEngagedWith(Unit* /*who*/) override
    {
        if (IsHeroic())
            if (InstanceScript* instance = me->GetInstanceScript())
                if (Creature* beauty = instance->GetCreature(DATA_BEAUTY))
                    if (beauty->IsAIEnabled)
                        beauty->AI()->DoZoneInCombat();

        events.ScheduleEvent(EVENT_LAVA_DROOL, 5500ms, 6500ms);
        events.ScheduleEvent(EVENT_LITTLE_BIG_FLAME_BREATH, 7s, 9s);
    }

    void UpdateAI(uint32 diff) override
    {
        if (!UpdateVictim())
            return;

        events.Update(diff);
        if (me->HasUnitState(UNIT_STATE_CASTING))
            return;

        while (uint32 const eventId = events.ExecuteEvent())
        {
            switch (eventId)
            {
                case EVENT_LAVA_DROOL:
                    DoCastSelf(SPELL_LAVA_DROOL);
                    events.Repeat(12s, 13s);
                    break;
                case EVENT_LITTLE_BIG_FLAME_BREATH:
                    DoCastVictim(SPELL_LITTLE_BIG_FLAME_BREATH);
                    events.Repeat(11s, 12s);
                    break;
                default:
                    break;
            }

            if (me->HasUnitState(UNIT_STATE_CASTING))
                return;
        }

        DoMeleeAttackIfReady();
    }
};

// 76031 Magma Spit: as it ends, magma flies off its target to four sides and burns whoever of their party it lands by.
class spell_beauty_magma_spit : public AuraScript
{
    PrepareAuraScript(spell_beauty_magma_spit);

    bool Validate(SpellInfo const* /*spellInfo*/) override
    {
        return ValidateSpellInfo({ SPELL_MAGMA_SPIT_MISSILE_1, SPELL_MAGMA_SPIT_MISSILE_2, SPELL_MAGMA_SPIT_MISSILE_3,
            SPELL_MAGMA_SPIT_MISSILE_4 });
    }

    void AfterRemove(AuraEffect const* /*aurEff*/, AuraEffectHandleModes /*mode*/)
    {
        // Taken off by the instance, because the fight is over: nobody burns for that.
        if (GetTargetApplication()->GetRemoveMode() == AURA_REMOVE_BY_DEFAULT)
            return;

        Unit* target = GetTarget();
        for (uint32 missile : { SPELL_MAGMA_SPIT_MISSILE_1, SPELL_MAGMA_SPIT_MISSILE_2, SPELL_MAGMA_SPIT_MISSILE_3,
                 SPELL_MAGMA_SPIT_MISSILE_4 })
            target->CastSpell(target, missile, true);
    }

    void Register() override
    {
        AfterEffectRemove += AuraEffectRemoveFn(spell_beauty_magma_spit::AfterRemove, EFFECT_1,
            SPELL_AURA_PERIODIC_DAMAGE, AURA_EFFECT_HANDLE_REAL);
    }
};
}

void RegisterBeauty()
{
    RegisterBlackrockCavernsCreatureAI(boss_beauty);
    RegisterBlackrockCavernsCreatureAI(npc_beauty_puppy);
    RegisterSpellScript(spell_beauty_magma_spit);
}
}
