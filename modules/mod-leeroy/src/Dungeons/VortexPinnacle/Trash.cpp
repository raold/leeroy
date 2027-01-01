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
// Modified 2026-12: an AzerothCore port of the Cataclysm Preservation Project's vortex_pinnacle.cpp.
// Left out: the slipstream creatures, their landing zone and spell (decision 1: area triggers 30004-30008 that act
// once their boss is dead), the catch-fall vehicle and its spell (decision 3: the instance teleports), and the
// Grounding Field creature and spell (plan line 854, finding 7: CPP's prism script never loads, so nothing casts
// 87725 or 87726).
// Not CPP's: the Howling Gale's counter is the policy's GaleTick and GaleHit, which also ignore a hit within 10 s of
// the last one, and each gale publishes its phase as the instance's data under its spawn id; at_vp_slipstream.

#include "Boss.h"
#include "AreaTriggerScript.h"
#include "Containers.h"
#include "CreatureScript.h"
#include "GameTime.h"
#include "Log.h"
#include "MotionMaster.h"
#include "PassiveAI.h"
#include "Player.h"
#include "Random.h"
#include "ScriptedCreature.h"
#include "SpellAuraEffects.h"
#include "SpellInfo.h"
#include "SpellScript.h"
#include "SpellScriptLoader.h"

#include <list>
#include <optional>

namespace Leeroy::VortexPinnacle
{
namespace
{
enum VPTrashTexts
{
    SAY_FEIGN_DEATH = 0
};

enum VPTrashSpells
{
    // Lurking Tempest
    SPELL_LIGHTNING_BOLT                = 89105,
    SPELL_LURK                          = 85467,
    SPELL_LURK_SEARCH_PERIODIC          = 85294,
    SPELL_LURK_SEARCH_FACING_PLAYERS    = 85291,
    SPELL_LURK_SEARCH_DEATH_CHECK       = 86493,
    SPELL_LURK_SEARCH_SELECT_TARGET     = 86456,
    SPELL_LURK_RESSURECT                = 85281,
    SPELL_FEIGN_DEATH                   = 85267,

    // Young Storm Dragon
    SPELL_HEALING_WELL                  = 88201,
    SPELL_CHILLING_BLAST                = 88194,

    // Howling Gale
    SPELL_HOWLING_GALE_VISUAL_STRONG    = 85086,
    SPELL_HOWLING_GALE_KNOCKBACK_STRONG = 85159,
    SPELL_HOWLING_GALE_VISUAL_WEAK      = 85137,
    SPELL_HOWLING_GALE_KNOCKBACK_WEAK   = 85085,

    // Skyfall npc
    SPELL_SKYFALL_VISUAL                = 85719,
    SPELL_SKYFALL                       = 87850,

    // Skyfall Star npc
    SPELL_ARCANE_BARRAGE                = 87845
};

enum VPTrashEvents
{
    EVENT_NONE,

    // Young Storm Dragon
    EVENT_TAKEOFF,
    EVENT_ATTACK,
    EVENT_HEALING_WELL,
    EVENT_CHILLING_BLAST,

    // Skyfall Star
    EVENT_FLY_RANDOM
};

enum VPTrashPoints
{
    POINT_NONE,
    POINT_RANDOM
};

// CPP's UNIT_FLAG_PREVENT_EMOTES_FROM_CHAT_TEXT, 0x40: a Lurking Tempest feigning death.
constexpr UnitFlags UNIT_FLAG_FEIGNING = UNIT_FLAG_UNK_6;

// 45704 - Lurking Tempest
struct npc_lurking_tempest : public Cpp::Appearing<NullCreatureAI>
{
    explicit npc_lurking_tempest(Creature* creature) : Cpp::Appearing<NullCreatureAI>(creature)
    {
        me->SetRegeneratingHealth(false);
    }

    void OnAppear() override
    {
        DoCastSelf(SPELL_LURK);
        DoCastSelf(SPELL_LURK_SEARCH_PERIODIC);
    }

    void SpellHit(Unit* /*caster*/, SpellInfo const* spellInfo) override
    {
        if (spellInfo->Id == SPELL_FEIGN_DEATH)
            Talk(SAY_FEIGN_DEATH);
    }
};

// 45572 - Howling Gale
struct npc_vp_howling_gale : public NullCreatureAI
{
    explicit npc_vp_howling_gale(Creature* creature) : NullCreatureAI(creature) { }

    void JustEnteredCombat(Unit* /*who*/) override
    {
        me->GetThreatMgr().ClearAllThreat();
        me->CombatStop(false);
    }
};

// 45919 - Young Storm Dragon
struct npc_vp_young_storm_dragon : public ScriptedAI
{
    explicit npc_vp_young_storm_dragon(Creature* creature) : ScriptedAI(creature) { }

    void Reset() override
    {
        me->SetReactState(REACT_AGGRESSIVE);
        _events.Reset();
    }

    void EnterEvadeMode(EvadeReason why) override
    {
        me->SetHover(false);
        ScriptedAI::EnterEvadeMode(why);
    }

    void JustEngagedWith(Unit* /*target*/) override
    {
        me->AttackStop();
        me->SetReactState(REACT_PASSIVE);
        _events.ScheduleEvent(EVENT_HEALING_WELL, 1ms);
        _events.ScheduleEvent(EVENT_TAKEOFF, 2s + 800ms);
    }

    void UpdateAI(uint32 diff) override
    {
        if (!UpdateVictim())
            return;

        _events.Update(diff);

        if (me->HasUnitState(UNIT_STATE_CASTING))
            return;

        while (uint32 eventId = _events.ExecuteEvent())
        {
            switch (eventId)
            {
                case EVENT_TAKEOFF:
                    me->SetHover(true);
                    _events.ScheduleEvent(EVENT_ATTACK, 3s);
                    break;
                case EVENT_ATTACK:
                    me->SetReactState(REACT_AGGRESSIVE);
                    _events.RescheduleEvent(EVENT_CHILLING_BLAST, 14s);
                    _events.RescheduleEvent(EVENT_HEALING_WELL, 15s);
                    break;
                case EVENT_CHILLING_BLAST:
                    DoCastVictim(SPELL_CHILLING_BLAST);
                    _events.Repeat(14s);
                    break;
                case EVENT_HEALING_WELL:
                    DoCast(me, SPELL_HEALING_WELL);
                    _events.Repeat(15s);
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
    EventMap _events;
};

// 45981 - Skyfall
struct npc_skyfall : public ScriptedAI
{
    explicit npc_skyfall(Creature* creature) : ScriptedAI(creature) { }

    void Reset() override
    {
        me->SetReactState(REACT_AGGRESSIVE);
        DoCastSelf(SPELL_SKYFALL_VISUAL);
    }

    void JustEngagedWith(Unit* /*target*/) override
    {
        me->SetReactState(REACT_PASSIVE);
        DoCastSelf(SPELL_SKYFALL);
    }

    void DoAction(int32 action) override
    {
        if (action == ACTION_SKYFALL_STAR_DEAD)
        {
            _deadStarsCounter++;
            if (_deadStarsCounter == 8)
                me->DespawnOrUnsummon();
        }
    }

    void UpdateAI(uint32 /*diff*/) override
    {
    }

private:
    uint8 _deadStarsCounter = 0;
};

// 45932 - Skyfall Star
struct npc_skyfall_star : public CreatureAI
{
    explicit npc_skyfall_star(Creature* creature) : CreatureAI(creature) { }

    void Reset() override
    {
        me->SetReactState(REACT_AGGRESSIVE);
        _events.Reset();
    }

    void JustEngagedWith(Unit* /*target*/) override
    {
        me->SetReactState(REACT_PASSIVE);
        DoCast(me, SPELL_ARCANE_BARRAGE);
        _events.ScheduleEvent(EVENT_FLY_RANDOM, 1ms);
    }

    void JustDied(Unit* /*killer*/) override
    {
        if (Creature* skyfall = me->FindNearestCreature(NPC_SKYFALL, 100.0f, true))
            if (skyfall->IsAIEnabled)
                skyfall->AI()->DoAction(ACTION_SKYFALL_STAR_DEAD);
        me->DespawnOrUnsummon();
    }

    void MovementInform(uint32 movementType, uint32 pointId) override
    {
        if (movementType == POINT_MOTION_TYPE || pointId == POINT_RANDOM)
            _events.ScheduleEvent(EVENT_FLY_RANDOM, 1s);
    }

    void UpdateAI(uint32 diff) override
    {
        if (!UpdateVictim())
            return;

        _events.Update(diff);

        uint32 const eventId = _events.ExecuteEvent();
        if (eventId != EVENT_FLY_RANDOM)
            return;

        // Fly to random near position.
        Position pos = me->GetRandomNearPosition(10.0f);
        pos.m_positionZ += frand(4.0f, 6.0f);
        me->GetMotionMaster()->MovePoint(POINT_RANDOM, pos);
    }

private:
    EventMap _events;
};

// 85294 - Lurk Search
class spell_vp_lurk_search_periodic : public AuraScript
{
    PrepareAuraScript(spell_vp_lurk_search_periodic);

    bool Validate(SpellInfo const* /*spellInfo*/) override
    {
        return ValidateSpellInfo(
            {
                SPELL_LURK_SEARCH_FACING_PLAYERS,
                SPELL_LURK_SEARCH_SELECT_TARGET,
                SPELL_LURK_SEARCH_DEATH_CHECK
            });
    }

    void HandlePeriodic(AuraEffect const* /*aurEff*/)
    {
        Unit* target = GetTarget();
        if (!target->HasUnitFlag(UNIT_FLAG_FEIGNING))
        {
            target->CastSpell(target, SPELL_LURK_SEARCH_FACING_PLAYERS, true);
            target->CastSpell(target, SPELL_LURK_SEARCH_SELECT_TARGET, true);
        }
        else
            target->CastSpell(target, SPELL_LURK_SEARCH_DEATH_CHECK, true);

        target->GetThreatMgr().ClearAllThreat();
        target->ClearInCombat();
    }

    void Register() override
    {
        OnEffectPeriodic += AuraEffectPeriodicFn(spell_vp_lurk_search_periodic::HandlePeriodic, EFFECT_0,
            SPELL_AURA_PERIODIC_DUMMY);
    }
};

// 85291, 86493, 86456 - Lurk Search
class spell_vp_lurk_search : public SpellScript
{
    PrepareSpellScript(spell_vp_lurk_search);

    bool Validate(SpellInfo const* /*spellInfo*/) override
    {
        return ValidateSpellInfo(
            {
                SPELL_LURK_SEARCH_FACING_PLAYERS,
                SPELL_LURK_SEARCH_DEATH_CHECK,
                SPELL_LURK_SEARCH_SELECT_TARGET,
                SPELL_LURK_RESSURECT
            });
    }

    void FilterTargets(std::list<WorldObject*>& targets)
    {
        if (targets.empty())
            return;

        Unit* caster = GetCaster();

        switch (GetSpellInfo()->Id)
        {
            case SPELL_LURK_SEARCH_FACING_PLAYERS:
                targets.remove_if([caster](WorldObject const* target)
                {
                    return !target->HasInArc(float(M_PI), caster);
                });

                if (!caster->HasUnitFlag(UNIT_FLAG_FEIGNING) && !targets.empty())
                    caster->CastSpell(caster, SPELL_FEIGN_DEATH);
                break;
            case SPELL_LURK_SEARCH_DEATH_CHECK:
                targets.remove_if([caster](WorldObject const* target)
                {
                    return !target->HasInArc(float(M_PI), caster);
                });

                if (caster->HasUnitFlag(UNIT_FLAG_FEIGNING) && targets.empty()
                    && !caster->HasAura(SPELL_LURK_RESSURECT, caster->GetGUID()))
                    caster->CastSpell(caster, SPELL_LURK_RESSURECT);
                break;
            case SPELL_LURK_SEARCH_SELECT_TARGET:
                targets.remove_if([caster](WorldObject const* target)
                {
                    return target->HasInArc(float(M_PI), caster);
                });

                if (targets.size() > 1)
                    Acore::Containers::RandomResize(targets, 1);
                break;
            default:
                break;
        }
    }

    void HandleLightningBolt(SpellEffIndex /*effIndex*/)
    {
        if (GetSpellInfo()->Id != SPELL_LURK_SEARCH_SELECT_TARGET)
            return;

        Unit* caster = GetCaster();
        if (!caster || caster->HasUnitState(UNIT_STATE_CASTING))
            return;

        caster->CastSpell(GetHitUnit(), SPELL_LIGHTNING_BOLT);
    }

    void Register() override
    {
        OnObjectAreaTargetSelect += SpellObjectAreaTargetSelectFn(spell_vp_lurk_search::FilterTargets, EFFECT_0,
            TARGET_UNIT_SRC_AREA_ENEMY);
        OnEffectHitTarget += SpellEffectFn(spell_vp_lurk_search::HandleLightningBolt, EFFECT_0, SPELL_EFFECT_DUMMY);
    }
};

// 85267 - Feign Death
class spell_vp_feign_death : public SpellScript
{
    PrepareSpellScript(spell_vp_feign_death);

    bool Validate(SpellInfo const* /*spellInfo*/) override
    {
        return ValidateSpellInfo({ SPELL_LURK });
    }

    void HandleScriptEffect(SpellEffIndex /*effIndex*/)
    {
        GetHitUnit()->RemoveAurasDueToSpell(SPELL_LURK);
    }

    void Register() override
    {
        OnEffectHitTarget += SpellEffectFn(spell_vp_feign_death::HandleScriptEffect, EFFECT_2,
            SPELL_EFFECT_SCRIPT_EFFECT);
    }
};

class spell_vp_feign_death_aura : public AuraScript
{
    PrepareAuraScript(spell_vp_feign_death_aura);

    void AfterApply(AuraEffect const* /*aurEff*/, AuraEffectHandleModes /*mode*/)
    {
        GetTarget()->SetUnitFlag(UNIT_FLAG_FEIGNING);
    }

    void AfterRemove(AuraEffect const* /*aurEff*/, AuraEffectHandleModes /*mode*/)
    {
        GetTarget()->RemoveUnitFlag(UNIT_FLAG_FEIGNING);
    }

    void Register() override
    {
        AfterEffectApply += AuraEffectApplyFn(spell_vp_feign_death_aura::AfterApply, EFFECT_0, SPELL_AURA_MOD_STUN,
            AURA_EFFECT_HANDLE_REAL);
        AfterEffectRemove += AuraEffectRemoveFn(spell_vp_feign_death_aura::AfterRemove, EFFECT_0, SPELL_AURA_MOD_STUN,
            AURA_EFFECT_HANDLE_REAL);
    }
};

// 85281 - Lurk Ressurect
class spell_vp_lurk_ressurect : public AuraScript
{
    PrepareAuraScript(spell_vp_lurk_ressurect);

    bool Validate(SpellInfo const* /*spellInfo*/) override
    {
        return ValidateSpellInfo({ SPELL_LURK });
    }

    void AfterRemove(AuraEffect const* aurEff, AuraEffectHandleModes /*mode*/)
    {
        Unit* target = GetTarget();
        target->RemoveAurasDueToSpell(aurEff->GetAmount());
        target->CastSpell(target, SPELL_LURK);
    }

    void Register() override
    {
        AfterEffectRemove += AuraEffectRemoveFn(spell_vp_lurk_ressurect::AfterRemove, EFFECT_0, SPELL_AURA_DUMMY,
            AURA_EFFECT_HANDLE_REAL);
    }
};

// 85084 - Howling Gale: the counter is the policy's (GaleTick, GaleHit), and each tick publishes the phase it acts in.
class spell_vp_howling_gale : public AuraScript
{
    PrepareAuraScript(spell_vp_howling_gale);

    bool Validate(SpellInfo const* /*spellInfo*/) override
    {
        return ValidateSpellInfo(
            {
                SPELL_HOWLING_GALE_VISUAL_STRONG,
                SPELL_HOWLING_GALE_KNOCKBACK_STRONG,
                SPELL_HOWLING_GALE_VISUAL_WEAK,
                SPELL_HOWLING_GALE_KNOCKBACK_WEAK
            });
    }

    void HandleProc(AuraEffect const* /*aurEff*/, ProcEventInfo& /*eventInfo*/)
    {
        GaleHit(_counter, uint32(GameTime::GetGameTimeMS().count()));
        if (_counter.quietTicks > 0)
            Publish(GalePhase::Quiet);
    }

    void HandlePeriodic(AuraEffect const* /*aurEff*/)
    {
        PreventDefaultAction();
        Unit* caster = GetTarget();
        GalePhase const phase = GaleTick(_counter);
        Publish(phase);
        switch (phase)
        {
            case GalePhase::Quiet:
                break;
            case GalePhase::Weak:
                caster->CastSpell(caster, SPELL_HOWLING_GALE_VISUAL_WEAK);
                caster->CastSpell(caster, SPELL_HOWLING_GALE_KNOCKBACK_WEAK);
                break;
            case GalePhase::Strong:
                caster->CastSpell(caster, SPELL_HOWLING_GALE_VISUAL_STRONG);
                caster->CastSpell(caster, SPELL_HOWLING_GALE_KNOCKBACK_STRONG);
                break;
        }
    }

    // For dungeon-clear and playerbots: the gale's phase, under its spawn id.
    void Publish(GalePhase phase)
    {
        Creature* gale = GetTarget()->ToCreature();
        InstanceScript* instance = GetTarget()->GetInstanceScript();
        if (gale && instance && gale->GetSpawnId())
            instance->SetData(gale->GetSpawnId(), uint32(phase));
    }

    void Register() override
    {
        OnEffectProc += AuraEffectProcFn(spell_vp_howling_gale::HandleProc, EFFECT_0,
            SPELL_AURA_PERIODIC_TRIGGER_SPELL);
        OnEffectPeriodic += AuraEffectPeriodicFn(spell_vp_howling_gale::HandlePeriodic, EFFECT_0,
            SPELL_AURA_PERIODIC_TRIGGER_SPELL);
    }

private:
    GaleCounter _counter;
};

// 85159, 85085 - Howling Gale
class spell_vp_howling_gale_knockback : public AuraScript
{
    PrepareAuraScript(spell_vp_howling_gale_knockback);

    void AfterApply(AuraEffect const* /*aurEff*/, AuraEffectHandleModes /*mode*/)
    {
        GetTarget()->ModifyAuraState(AURA_STATE_UNKNOWN22, true);
    }

    void AfterRemove(AuraEffect const* /*aurEff*/, AuraEffectHandleModes /*mode*/)
    {
        GetTarget()->ModifyAuraState(AURA_STATE_UNKNOWN22, false);
    }

    void Register() override
    {
        OnEffectApply += AuraEffectApplyFn(spell_vp_howling_gale_knockback::AfterApply, EFFECT_1, SPELL_AURA_DUMMY,
            AURA_EFFECT_HANDLE_REAL);
        AfterEffectRemove += AuraEffectRemoveFn(spell_vp_howling_gale_knockback::AfterRemove, EFFECT_1,
            SPELL_AURA_DUMMY, AURA_EFFECT_HANDLE_REAL);
    }
};

// 87850 - Skyfall
class spell_skyfall : public SpellScript
{
    PrepareSpellScript(spell_skyfall);

    void HandleDummy(SpellEffIndex /*effIndex*/)
    {
        Unit* caster = GetCaster();
        if (!caster || !caster->GetVictim())
            return;

        if (Creature* creature = GetHitCreature())
            creature->EngageWithTarget(caster->GetVictim());
    }

    void Register() override
    {
        OnEffectHitTarget += SpellEffectFn(spell_skyfall::HandleDummy, EFFECT_0, SPELL_EFFECT_DUMMY);
    }
};

// 88201 - Healing Well
class spell_vp_healing_well : public SpellScript
{
    PrepareSpellScript(spell_vp_healing_well);

    void SetDest(SpellDestination& dest)
    {
        float const offset = GetCaster()->GetFloorZ() - GetCaster()->GetPositionZ();
        dest.RelocateOffset({ 0.0f, 0.0f, offset, 0.0f });
    }

    void Register() override
    {
        OnDestinationTargetSelect += SpellDestinationTargetSelectFn(spell_vp_healing_well::SetDest, EFFECT_0,
            TARGET_DEST_CASTER);
    }
};

// 6477, 6651, 6652, 6660, 6661, 6663, 6667: the fall catch under each island, for a client's player (the instance's
// poll catches bots and anyone the client misses). The instance lands them on the box's island once its leg is open.
class at_vp_catch_fall : public AreaTriggerScript
{
public:
    at_vp_catch_fall() : AreaTriggerScript("at_vp_catch_fall") { }

    bool OnTrigger(Player* player, AreaTrigger const* trigger) override
    {
        if (player->IsBeingTeleported())
            return true;

        if (VortexPinnacleInstance* instance = InstanceOf(player))
            instance->Catch(player, IslandOfCatchTrigger(trigger->entry));
        return true;
    }
};

// 30004-30008: the slipstreams. Before its boss is dead the trigger is consumed and nobody moves; afterwards the core's
// areatrigger_teleport row acts, for bots and clients alike (decision 2).
class at_vp_slipstream : public AreaTriggerScript
{
public:
    at_vp_slipstream() : AreaTriggerScript("at_vp_slipstream") { }

    bool OnTrigger(Player* player, AreaTrigger const* trigger) override
    {
        InstanceScript* instance = player->GetInstanceScript();
        bool const live = instance && SlipstreamArrival(trigger->entry, StatesOf(*instance));
        LOG_INFO("module.leeroy", "vp_slipstream trigger={} guid={} verdict={}", trigger->entry,
            player->GetGUID().GetCounter(), live ? "live" : "blocked");
        return !live;
    }
};
}

void RegisterTrash()
{
    RegisterVortexPinnacleCreatureAI(npc_lurking_tempest);
    RegisterVortexPinnacleCreatureAI(npc_vp_howling_gale);
    RegisterVortexPinnacleCreatureAI(npc_vp_young_storm_dragon);
    RegisterVortexPinnacleCreatureAI(npc_skyfall);
    RegisterVortexPinnacleCreatureAI(npc_skyfall_star);
    RegisterSpellScript(spell_vp_lurk_search_periodic);
    RegisterSpellScript(spell_vp_lurk_search);
    RegisterSpellAndAuraScriptPair(spell_vp_feign_death, spell_vp_feign_death_aura);
    RegisterSpellScript(spell_vp_lurk_ressurect);
    RegisterSpellScript(spell_vp_howling_gale);
    RegisterSpellScript(spell_vp_howling_gale_knockback);
    RegisterSpellScript(spell_skyfall);
    RegisterSpellScript(spell_vp_healing_well);
    new at_vp_catch_fall();
    new at_vp_slipstream();
}
}
