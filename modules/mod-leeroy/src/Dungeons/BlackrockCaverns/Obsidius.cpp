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
// Modified 2026-12: an AzerothCore port of the Cataclysm Preservation Project's boss_ascendant_lord_obsidius.cpp.
// Left out: the heroic achievement, with Crepuscular Veil's script and world state, and the spark on a shadow that
// turns to someone else, a visual kit 3.3.5a doesn't have.
// Not CPP's: when he can be fought (Leeroy::Brc::ObsidiusLocked). CPP counts the wardens that die and forgets them at
// each reset, so a wipe or a restart locked him for good.

#include "Boss.h"
#include "CreatureScript.h"
#include "LeeroyBrcPolicy.h"
#include "ObjectAccessor.h"
#include "SpellAuraEffects.h"
#include "SpellInfo.h"
#include "SpellMgr.h"
#include "SpellScript.h"
#include "SpellScriptLoader.h"
#include "ThreatManager.h"

#include <algorithm>
#include <list>

namespace Leeroy::Brc
{
namespace
{
enum ObsidiusTexts
{
    SAY_AGGRO = 0,
    SAY_SLAY = 1,
    SAY_TRANSFORMATION = 2,
    SAY_DEATH = 3,
    SAY_ANNOUNCE_TRANSFORMATION = 4
};

enum ObsidiusSpells
{
    SPELL_STOP_HEART = 82393,
    SPELL_STONE_BLOW = 76185,
    SPELL_TWILIGHT_CORRUPTION = 76188,
    SPELL_THUNDERCLAP = 76186, // heroic
    SPELL_TRANSFORMATION = 76196,
    SPELL_CREPUSCULAR_VEIL = 76189, // a shadow's hits stack it on players (76190); the instance takes it off them

    // He and his shadows stand stunned in it until his wardens are dead.
    SPELL_SHADOWY_CORRUPTION = 75054
};

enum ObsidiusEvents
{
    EVENT_STONE_BLOW = 1,
    EVENT_TWILIGHT_CORRUPTION,
    EVENT_THUNDERCLAP
};

enum ObsidiusData
{
    DATA_DEAD_ELEMENT_WARDEN = 0 // set by each warden's SmartAI as it dies
};

constexpr float WardenRadius = 60.0f;

// The third shadow stands on heroic only.
Position const ShadowPositions[] =
{
    { 331.6267f, 563.5573f, 66.08982f, 3.141593f },
    { 332.2361f, 544.75f, 66.08982f, 3.141593f },
    { 324.6545f, 554.1979f, 66.10867f, 3.141593f }
};

struct boss_ascendant_lord_obsidius : public Cpp::Appearing<CavernsBossAI>
{
    explicit boss_ascendant_lord_obsidius(Creature* creature) : Appearing(creature, DATA_ASCENDANT_LORD_OBSIDIUS) { }

    void Reset() override
    {
        CavernsBossAI::Reset();
        _transformations = 0;
    }

    // CPP summons his shadows at each reset. Our core resets a boss on evading too, just before he leaves.
    void OnAppear() override
    {
        for (uint8 i = 0; i < (IsHeroic() ? 3 : 2); ++i)
            DoSummon(NPC_SHADOW_OF_OBSIDIUS, ShadowPositions[i], 0, TEMPSUMMON_MANUAL_DESPAWN);

        // A moment later, because his wardens may load after him. The event outlives no creature, but it may
        // outlive this AI.
        me->m_Events.AddEventAtOffset([obsidius = me]()
        {
            if (auto* ai = dynamic_cast<boss_ascendant_lord_obsidius*>(obsidius->AI()))
                ai->FreeIfUnlocked();
        }, 1s);
    }

    void FreeIfUnlocked()
    {
        if (!ObsidiusLocked(LivingWardens(), instance->GetData(DATA_RAZ_LAST_AREA_INDEX)))
            Free();
    }

    void SetData(uint32 type, uint32 /*data*/) override
    {
        // Raz kills the wardens when he comes, so here only their number counts: Obsidius wakes for the last of them.
        if (type != DATA_DEAD_ELEMENT_WARDEN || me->IsEngaged() || ObsidiusLocked(LivingWardens(), RAZ_AREA_INDEX_ROMOGG))
            return;

        Free();
        DoCastAOE(SPELL_STOP_HEART);
    }

    void JustEngagedWith(Unit* who) override
    {
        CavernsBossAI::JustEngagedWith(who);
        Talk(SAY_AGGRO);
        events.ScheduleEvent(EVENT_STONE_BLOW, 8s);
        events.ScheduleEvent(EVENT_TWILIGHT_CORRUPTION, 12s);
        if (IsHeroic())
            events.ScheduleEvent(EVENT_THUNDERCLAP, 15600ms);

        ForEachShadow([](Creature* shadow)
        {
            if (shadow->IsAIEnabled)
                shadow->AI()->DoZoneInCombat();
        });
    }

    void KilledUnit(Unit* who) override
    {
        if (who->IsPlayer())
            Talk(SAY_SLAY);
    }

    void JustDied(Unit* killer) override
    {
        CavernsBossAI::JustDied(killer);
        Talk(SAY_DEATH);
    }

    void DamageTaken(Unit* attacker, uint32& damage, DamageEffectType type, SpellSchoolMask school) override
    {
        CavernsBossAI::DamageTaken(attacker, damage, type, school);
        if (damage >= me->GetHealth())
            return;

        if ((_transformations == 0 && me->HealthBelowPctDamaged(69, damage))
            || (_transformations == 1 && me->HealthBelowPctDamaged(34, damage)))
        {
            ++_transformations;
            Talk(SAY_TRANSFORMATION);
            Talk(SAY_ANNOUNCE_TRANSFORMATION);
            DoCastAOE(SPELL_TRANSFORMATION, true);
        }
    }

    void ExecuteEvent(uint32 eventId) override
    {
        switch (eventId)
        {
            case EVENT_STONE_BLOW:
                DoCastVictim(SPELL_STONE_BLOW);
                events.Repeat(12s);
                break;
            case EVENT_TWILIGHT_CORRUPTION:
                if (Unit* target = SelectTarget(SelectTargetMethod::Random, 0, 100.0f, true, true,
                        -SPELL_TWILIGHT_CORRUPTION))
                    DoCast(target, SPELL_TWILIGHT_CORRUPTION);
                events.Repeat(12s);
                break;
            case EVENT_THUNDERCLAP:
                DoCastAOE(SPELL_THUNDERCLAP);
                events.Repeat(23s);
                break;
            default:
                break;
        }
    }

private:
    unsigned LivingWardens() const
    {
        std::list<Creature*> wardens;
        me->GetCreatureListWithEntryInGrid(wardens, NPC_TWILIGHT_ELEMENT_WARDEN, WardenRadius);
        return unsigned(std::count_if(wardens.begin(), wardens.end(),
            [](Creature const* warden) { return warden->IsAlive(); }));
    }

    template <class Fn>
    void ForEachShadow(Fn&& fn)
    {
        for (ObjectGuid const& guid : summons)
            if (Creature* shadow = ObjectAccessor::GetCreature(*me, guid))
                fn(shadow);
    }

    void Free()
    {
        auto const wake = [](Creature* creature)
        {
            creature->SetImmuneToAll(false);
            creature->RemoveAurasDueToSpell(SPELL_SHADOWY_CORRUPTION);
        };
        wake(me);
        ForEachShadow(wake);
    }

    uint8 _transformations = 0;
};

// 76167 Twitchy: a shadow turns on whoever hit it last.
class spell_obsidius_twitchy : public AuraScript
{
    PrepareAuraScript(spell_obsidius_twitchy);

    void HandleProc(AuraEffect const* /*aurEff*/, ProcEventInfo& eventInfo)
    {
        PreventDefaultAction();

        DamageInfo const* damage = eventInfo.GetDamageInfo();
        Unit* attacker = damage ? damage->GetAttacker() : nullptr;
        if (!attacker)
            return;

        ThreatManager& threat = GetTarget()->GetThreatMgr();
        threat.ResetAllThreat();
        threat.AddThreat(attacker, 100000000.0f);
    }

    void Register() override
    {
        OnEffectProc += AuraEffectProcFn(spell_obsidius_twitchy::HandleProc, EFFECT_0, SPELL_AURA_DUMMY);
    }
};

// 76196 Transformation: the base points of its three effects are the spells it casts on each shadow.
class spell_obsidius_transformation : public SpellScript
{
    PrepareSpellScript(spell_obsidius_transformation);

    void HandleEffect(SpellEffIndex /*effIndex*/)
    {
        Unit* caster = GetCaster();
        if (!caster)
            return;

        for (uint8 i = 0; i < MAX_SPELL_EFFECTS; ++i)
            if (SpellInfo const* spell = sSpellMgr->GetSpellInfo(GetSpellInfo()->Effects[i].BasePoints))
                caster->CastSpell(GetHitUnit(), spell->Id, true);
    }

    void Register() override
    {
        OnEffectHitTarget += SpellEffectFn(spell_obsidius_transformation::HandleEffect, EFFECT_0, SPELL_EFFECT_DUMMY);
    }
};

// 76242 Transformation: as it runs out, he and the shadow change places.
class spell_obsidius_transformation_not_selectable : public AuraScript
{
    PrepareAuraScript(spell_obsidius_transformation_not_selectable);

    void AfterRemove(AuraEffect const* /*aurEff*/, AuraEffectHandleModes /*mode*/)
    {
        // It also goes when the shadows do, at his death or when he leaves.
        if (GetTargetApplication()->GetRemoveMode() != AURA_REMOVE_BY_EXPIRE)
            return;

        Unit* obsidius = GetCaster();
        Unit* shadow = GetTarget();
        if (!obsidius || obsidius == shadow)
            return;

        Position const his = obsidius->GetPosition();
        Position const its = shadow->GetPosition();
        Place(obsidius, its);
        Place(shadow, his);
    }

    void Register() override
    {
        AfterEffectRemove += AuraEffectRemoveFn(spell_obsidius_transformation_not_selectable::AfterRemove, EFFECT_0,
            SPELL_AURA_MOD_UNATTACKABLE, AURA_EFFECT_HANDLE_REAL);
    }

private:
    static void Place(Unit* unit, Position const& pos)
    {
        unit->NearTeleportTo(pos.GetPositionX(), pos.GetPositionY(), pos.GetPositionZ(), pos.GetOrientation());
    }
};

// 76200 Transformation
class spell_obsidius_transformation_scale : public AuraScript
{
    PrepareAuraScript(spell_obsidius_transformation_scale);

    void HandlePeriodic(AuraEffect const* aurEff)
    {
        if (SpellInfo const* spell = sSpellMgr->GetSpellInfo(GetSpellInfo()->Effects[aurEff->GetEffIndex()].BasePoints))
            GetTarget()->CastSpell(GetTarget(), spell->Id, true);

        Remove();
    }

    void Register() override
    {
        OnEffectPeriodic += AuraEffectPeriodicFn(spell_obsidius_transformation_scale::HandlePeriodic, EFFECT_2,
            SPELL_AURA_PERIODIC_DUMMY);
    }
};

// 76164 Shadow of Obsidius: nothing hurts a shadow.
class spell_obsidius_shadow_of_obsidius : public AuraScript
{
    PrepareAuraScript(spell_obsidius_shadow_of_obsidius);

    void CalculateAmount(AuraEffect const* /*aurEff*/, int32& amount, bool& /*canBeRecalculated*/)
    {
        amount = -1;
    }

    void Absorb(AuraEffect* /*aurEff*/, DamageInfo& dmgInfo, uint32& absorbAmount)
    {
        absorbAmount = dmgInfo.GetDamage();
    }

    void Register() override
    {
        DoEffectCalcAmount += AuraEffectCalcAmountFn(spell_obsidius_shadow_of_obsidius::CalculateAmount, EFFECT_0,
            SPELL_AURA_SCHOOL_ABSORB);
        OnEffectAbsorb += AuraEffectAbsorbFn(spell_obsidius_shadow_of_obsidius::Absorb, EFFECT_0);
    }
};
}

void RegisterObsidius()
{
    RegisterBlackrockCavernsCreatureAI(boss_ascendant_lord_obsidius);
    RegisterSpellScript(spell_obsidius_twitchy);
    RegisterSpellScript(spell_obsidius_transformation);
    RegisterSpellScript(spell_obsidius_transformation_not_selectable);
    RegisterSpellScript(spell_obsidius_transformation_scale);
    RegisterSpellScript(spell_obsidius_shadow_of_obsidius);
}
}
