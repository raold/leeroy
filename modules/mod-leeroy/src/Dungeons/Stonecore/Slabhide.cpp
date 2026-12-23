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
// Modified 2026-12: an AzerothCore port of the Cataclysm Preservation Project's boss_slabhide.cpp.
// Left out: the heroic Crystal Storm (map 725 has only its normal mode here).
// Not CPP's: Slabhide is the instance's summon, so when it wins it goes for good and only the instance brings it back
// (decision 10); it flies in or stands at its landing spot by the same rule the instance places it with; its air-phase
// health floor is the policy's.

#include "Boss.h"
#include "../CppCompat.h"
#include "CreatureScript.h"
#include "GameObject.h"
#include "InstanceScript.h"
#include "LeeroyStonecorePolicy.h"
#include "Map.h"
#include "MotionMaster.h"
#include "PassiveAI.h"
#include "ScriptedCreature.h"
#include "Spell.h"
#include "SpellInfo.h"
#include "SpellScript.h"
#include "SpellScriptLoader.h"

#include <list>

namespace Leeroy::Stonecore
{
namespace
{
enum Spells : uint32
{
    // Slabhide
    SPELL_LAVA_FISSURE = 80803,
    SPELL_SAND_BLAST = 80807,
    SPELL_STALACTITE_SUMMON = 80656,
    SPELL_COOLDOWN_5S = 95323,

    // Lava Fissure
    SPELL_LAVA_FISSURE_CRACK = 80798,
    SPELL_LAVA_FISSURE_ERUPTION = 80800,

    // Stalactite Trigger
    SPELL_STALACTITE_SUMMON_TRIGGER = 81028,
    SPELL_STALACTITE_SHADE = 80654,
    SPELL_STALACTITE_MISSILE = 80643
};

enum Events
{
    // Slabhide
    EVENT_LAND_INTRO = 1,
    EVENT_HANDLE_ROCK_WALLS,
    EVENT_LAVA_FISSURE,
    EVENT_SAND_BLAST,
    EVENT_AIR_PHASE,
    EVENT_LAND,
    EVENT_ATTACK,

    // Lava Fissure
    EVENT_LAVA_FISSURE_ERUPTION,

    // Stalactite Trigger - Boss
    EVENT_STALACTITE_MISSLE
};

enum MovementPoints
{
    POINT_SLABHIDE_INTRO = 1,
    POINT_SLABHIDE_INTRO_LAND,

    POINT_SLABHIDE_MIDDLE,
    POINT_SLABHIDE_IN_AIR,
    POINT_SLABHIDE_LAND
};

Position const SlabhideIntroPos = { 1292.27f, 1226.16f, 265.573f };
Position const SlabhideIntroLandPos = { 1292.352f, 1226.478f, 247.6368f, 3.630285f };

Position const SlabhideMiddlePos = { 1280.73f, 1212.31f, 247.3837f };
Position const SlabhideInAirPos = { 1280.73f, 1212.31f, 257.3837f };
}

struct boss_slabhide : public StonecoreBossAI
{
    explicit boss_slabhide(Creature* creature) : StonecoreBossAI(creature, DATA_SLABHIDE) { }

    void InitializeAI() override
    {
        StonecoreBossAI::InitializeAI();

        EventIndex const index = EventIndexOf(instance->GetData(DATA_EVENT_PROGRESS));
        if (BossSpot(index, EventIndex::SlabhideIntro) == Spot::Respawn)
        {
            me->SetDisableGravity(false);
            me->SetHover(false);
        }
        else
        {
            me->SetUnitFlag(UNIT_FLAG_NOT_SELECTABLE);
            me->SetDisableGravity(true);
            me->SetHover(true);
            me->SetReactState(REACT_PASSIVE);
        }
    }

    // Let her health fall to 1 but not die during the air phase.
    void DamageTaken(Unit* attacker, uint32& damage, DamageEffectType damagetype,
        SpellSchoolMask damageSchoolMask) override
    {
        damage = AirborneDamage(_isFlying, me->GetHealth(), damage);
        StonecoreBossAI::DamageTaken(attacker, damage, damagetype, damageSchoolMask);
    }

    void JustEngagedWith(Unit* who) override
    {
        StonecoreBossAI::JustEngagedWith(who);
        events.ScheduleEvent(EVENT_HANDLE_ROCK_WALLS, 4s);
        events.ScheduleEvent(EVENT_LAVA_FISSURE, 6s, 8s);
        events.ScheduleEvent(EVENT_SAND_BLAST, 8s, 10s);
        events.ScheduleEvent(EVENT_AIR_PHASE, 10s);
    }

    void EnterEvadeMode(EvadeReason why) override
    {
        StonecoreBossAI::EnterEvadeMode(why);
        instance->SetBossState(DATA_SLABHIDE, FAIL);
        DespawnAll();
        me->DespawnOrUnsummon();
    }

    void JustDied(Unit* killer) override
    {
        StonecoreBossAI::JustDied(killer);
        DespawnAll();
    }

    void DoAction(int32 action) override
    {
        switch (action)
        {
            case ACTION_SLABHIDE_INTRO:
                me->setActive(true);
                me->GetMotionMaster()->MovePoint(POINT_SLABHIDE_INTRO, SlabhideIntroPos, FORCED_MOVEMENT_NONE, 0.0f,
                    false);
                break;
            default:
                break;
        }
    }

    void MovementInform(uint32 type, uint32 id) override
    {
        if (type != POINT_MOTION_TYPE && type != EFFECT_MOTION_TYPE)
            return;

        switch (id)
        {
            case POINT_SLABHIDE_INTRO:
                me->SetFacingTo(SlabhideIntroLandPos.GetOrientation());
                events.ScheduleEvent(EVENT_LAND_INTRO, 200ms);
                break;
            case POINT_SLABHIDE_INTRO_LAND:
                me->setActive(false);
                me->SetDisableGravity(false);
                me->SetHover(false);
                me->SetHomePosition(SlabhideIntroLandPos);
                me->HandleEmoteCommand(EMOTE_ONESHOT_ROAR);
                me->RemoveUnitFlag(UNIT_FLAG_NOT_SELECTABLE);
                me->SetReactState(REACT_AGGRESSIVE);
                break;
            case POINT_SLABHIDE_MIDDLE:
                _isFlying = true;
                me->GetMotionMaster()->MoveTakeoff(POINT_SLABHIDE_IN_AIR, SlabhideInAirPos);
                break;
            case POINT_SLABHIDE_IN_AIR:
                me->SetDisableGravity(true);
                me->SetHover(true);
                DoCastSelf(SPELL_STALACTITE_SUMMON);
                events.ScheduleEvent(EVENT_LAND, 8s);
                break;
            case POINT_SLABHIDE_LAND:
                _isFlying = false;
                me->SetDisableGravity(false);
                me->SetHover(false);
                DoCastSelf(SPELL_COOLDOWN_5S);
                events.ScheduleEvent(EVENT_ATTACK, 1200ms);
                break;
            default:
                break;
        }
    }

    void UpdateAI(uint32 diff) override
    {
        // CPP's intro phase is 0, which every phase test passes: the events run out of combat too, for the intro.
        UpdateVictim();

        events.Update(diff);

        if (me->HasUnitState(UNIT_STATE_CASTING))
            return;

        while (uint32 eventId = events.ExecuteEvent())
        {
            switch (eventId)
            {
                case EVENT_LAND_INTRO:
                    me->GetMotionMaster()->MoveLand(POINT_SLABHIDE_INTRO_LAND, SlabhideIntroLandPos);
                    break;
                case EVENT_HANDLE_ROCK_WALLS:
                    instance->SetData(DATA_SLABHIDE_ROCK_WALL, 0);
                    break;
                case EVENT_LAVA_FISSURE:
                    if (Unit* target = SelectTarget(SelectTargetMethod::Random, 0, 100.0f, true))
                        DoCast(target, SPELL_LAVA_FISSURE);
                    events.Repeat(6s, 8s);
                    break;
                case EVENT_SAND_BLAST:
                    DoCast(me, SPELL_SAND_BLAST);
                    events.Repeat(8s, 11s);
                    break;
                case EVENT_AIR_PHASE:
                    events.Reset();
                    me->SetReactState(REACT_PASSIVE);
                    me->AttackStop();
                    me->GetMotionMaster()->MovePoint(POINT_SLABHIDE_MIDDLE, SlabhideMiddlePos);
                    events.ScheduleEvent(EVENT_AIR_PHASE, 60s);
                    break;
                case EVENT_LAND:
                    me->GetMotionMaster()->MoveLand(POINT_SLABHIDE_LAND, SlabhideMiddlePos);
                    break;
                case EVENT_ATTACK:
                    events.ScheduleEvent(EVENT_LAVA_FISSURE, 6s, 8s);
                    events.ScheduleEvent(EVENT_SAND_BLAST, 8s, 10s);
                    me->SetReactState(REACT_AGGRESSIVE);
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
    void DespawnAll()
    {
        // Despawn stalactite triggers npcs
        std::list<Creature*> stalactiteTriggers;
        me->GetCreatureListWithEntryInGrid(stalactiteTriggers, NPC_STALACTITE_TRIGGER, 200.0f);
        for (Creature* creature : stalactiteTriggers)
            creature->DespawnOrUnsummon();

        // Despawn stalactite objects
        std::list<GameObject*> stalactites;
        me->GetGameObjectListWithEntryInGrid(stalactites, GO_STALACTITE, 200.0f);
        for (GameObject* go : stalactites)
            go->Delete();
    }

    bool _isFlying = false;
};

struct npc_slabhide_lava_fissure : public Cpp::Appearing<NullCreatureAI>
{
    using Cpp::Appearing<NullCreatureAI>::Appearing;

    void OnAppear() override
    {
        DoCast(me, SPELL_LAVA_FISSURE_CRACK);
        bool const isHeroic = me->GetMap()->IsHeroic();
        _events.ScheduleEvent(EVENT_LAVA_FISSURE_ERUPTION, isHeroic ? 3s : 5s);
        me->DespawnOrUnsummon(isHeroic ? 33s : 15s);
    }

    void UpdateAI(uint32 diff) override
    {
        _events.Update(diff);

        while (uint32 eventId = _events.ExecuteEvent())
        {
            switch (eventId)
            {
                case EVENT_LAVA_FISSURE_ERUPTION:
                    me->RemoveAurasDueToSpell(SPELL_LAVA_FISSURE_CRACK);
                    DoCast(me, SPELL_LAVA_FISSURE_ERUPTION);
                    break;
                default:
                    break;
            }
        }
    }

private:
    EventMap _events;
};

struct npc_slabhide_stalactite_trigger : public NullCreatureAI
{
    using NullCreatureAI::NullCreatureAI;

    void IsSummonedBy(WorldObject* /*summoner*/) override
    {
        DoCast(me, SPELL_STALACTITE_SHADE, true);
        _events.ScheduleEvent(EVENT_STALACTITE_MISSLE, 1300ms);
    }

    void UpdateAI(uint32 diff) override
    {
        _events.Update(diff);

        while (uint32 eventId = _events.ExecuteEvent())
        {
            switch (eventId)
            {
                case EVENT_STALACTITE_MISSLE:
                    DoCastSelf(SPELL_STALACTITE_MISSILE);
                    me->DespawnOrUnsummon(11s);
                    break;
                default:
                    break;
            }
        }
    }

private:
    EventMap _events;
};

// 81035 - Stalactite
class spell_slabhide_stalactite : public SpellScript
{
    PrepareSpellScript(spell_slabhide_stalactite);

    bool Validate(SpellInfo const* /*spellInfo*/) override
    {
        return ValidateSpellInfo({ SPELL_STALACTITE_SUMMON_TRIGGER });
    }

    void SummonStalactiteTrigger()
    {
        if (Unit* caster = GetCaster())
            caster->CastSpell(caster, SPELL_STALACTITE_SUMMON_TRIGGER, true);
    }

    void Register() override
    {
        OnHit += SpellHitFn(spell_slabhide_stalactite::SummonStalactiteTrigger);
    }
};

// 80650, 81028 - Stalactite: the trigger 55 yd up.
class spell_slabhide_stalactite_summon : public SpellScript
{
    PrepareSpellScript(spell_slabhide_stalactite_summon);

    void SetDest(SpellDestination& dest)
    {
        dest.RelocateOffset({ 0.0f, 0.0f, 55.0f, 0.0f });
    }

    void Register() override
    {
        OnDestinationTargetSelect += SpellDestinationTargetSelectFn(spell_slabhide_stalactite_summon::SetDest, EFFECT_0,
            TARGET_DEST_CASTER_RANDOM);
    }
};

// 80643, 80647, 80654 - Stalactite: the shade, missile and rock on the floor below the trigger.
class spell_slabhide_stalactite_dest_relocation : public SpellScript
{
    PrepareSpellScript(spell_slabhide_stalactite_dest_relocation);

    void SetDest(SpellDestination& dest)
    {
        Unit* caster = GetCaster();
        if (!caster)
            return;

        float const x = dest._position.GetPositionX();
        float const y = dest._position.GetPositionY();
        float const z = dest._position.GetPositionZ();
        float const ground = caster->GetMap()->GetHeight(caster->GetPhaseMask(), x, y, z - 40.0f);
        if (ground > INVALID_HEIGHT)
            dest.RelocateOffset({ 0.0f, 0.0f, ground - z, 0.0f });
    }

    void Register() override
    {
        OnDestinationTargetSelect += SpellDestinationTargetSelectFn(
            spell_slabhide_stalactite_dest_relocation::SetDest, EFFECT_0, TARGET_DEST_CASTER);
    }
};

void RegisterSlabhide()
{
    RegisterStonecoreCreatureAI(boss_slabhide);
    RegisterStonecoreCreatureAI(npc_slabhide_lava_fissure);
    RegisterStonecoreCreatureAI(npc_slabhide_stalactite_trigger);
    RegisterSpellScript(spell_slabhide_stalactite);
    RegisterSpellScript(spell_slabhide_stalactite_summon);
    RegisterSpellScript(spell_slabhide_stalactite_dest_relocation);
}
}
