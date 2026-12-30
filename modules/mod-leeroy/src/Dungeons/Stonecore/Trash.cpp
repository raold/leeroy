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
// Modified 2026-12: an AzerothCore port of the Cataclysm Preservation Project's stonecore.cpp.
// Left out: Twilight Documents (a quest object), Anchor Here (Millhouse sets his home himself), and Millhouse's
// knockdown emote, which 3.3.5 does not have.
// Not CPP's: the teleporter pair (Q5), area triggers 30002 and 30003 on the two teleporters' spots, which answer only
// once Slabhide is dead; and the intro triggers ask the instance, which keeps Slabhide's waiting for Corborus's.

#include "Stonecore.h"
#include "AreaTriggerScript.h"
#include "CreatureScript.h"
#include "InstanceScript.h"
#include "LeeroyStonecorePolicy.h"
#include "MotionMaster.h"
#include "Player.h"
#include "ScriptedCreature.h"
#include "SpellScript.h"
#include "SpellScriptLoader.h"

#include <cmath>
#include <list>
#include <optional>

namespace Leeroy::Stonecore
{
namespace
{
enum MillhouseTexts
{
    SAY_MILLHOUSE_EVENT_1 = 0,
    SAY_MILLHOUSE_EVENT_2 = 1
};

enum MillhouseSpells : uint32
{
    SPELL_SHADOW_BOLT = 81439,
    SPELL_FROSTBOLT_VOLLEY = 81440,
    SPELL_SHADOWFURY = 81441,
    SPELL_FEAR = 81442,
    SPELL_CLEAR_ALL_DEBUFFS = 34098,
    SPELL_BLUR = 81216,
    SPELL_TIGULE_AND_FORORS_SPECIAL_BLEND = 81220,
    SPELL_IMPENDING_DOOM = 86838,
    SPELL_IMPENDING_DOOM_CHANNEL = 86830
};

enum MillhouseEvents
{
    EVENT_FROSTBOLT_VOLLEY = 1,
    EVENT_SHADOWFURY,
    EVENT_FEAR,
    EVENT_SHADOW_BOLT,
    EVENT_CAST_IMPENDING_DOOM,
    EVENT_INTERRUPT_IMPENDING_DOOM,
    EVENT_RUN_AWAY
};

enum MillhouseMovementPoints
{
    POINT_NONE,

    POINT_MILLHOUSE_GROUP_2,
    POINT_MILLHOUSE_GROUP_3,
    POINT_MILLHOUSE_GROUP_4
};

constexpr uint32 ForceOfEarthDisplay = 26693;

// Millhouse trash groups
Position const MillhousePointGroup2 = { 977.3045f, 895.2347f, 306.3298f };
Position const MillhousePointGroup3 = { 1049.823f, 871.4349f, 295.006f };
Position const MillhousePointGroup4 = { 1149.04f, 884.431f, 284.9406f };
}

// 43391 - Millhouse Manastorm
struct npc_sc_millhouse_manastorm : public ScriptedAI
{
    explicit npc_sc_millhouse_manastorm(Creature* creature) : ScriptedAI(creature) { }

    void JustEngagedWith(Unit* /*who*/) override
    {
        events.Reset();
        _doom.Reset();
        events.ScheduleEvent(EVENT_SHADOWFURY, 3s);
        events.ScheduleEvent(EVENT_FROSTBOLT_VOLLEY, 5s);
        events.ScheduleEvent(EVENT_FEAR, 8s);
        events.ScheduleEvent(EVENT_SHADOW_BOLT, 1ms);
    }

    void AttackStart(Unit* who) override
    {
        if (me->HasAura(SPELL_TIGULE_AND_FORORS_SPECIAL_BLEND))
            return;

        ScriptedAI::AttackStart(who);
    }

    void EnterEvadeMode(EvadeReason why) override
    {
        _EnterEvadeMode(why);
        me->GetMotionMaster()->MoveTargetedHome();

        if (_fleeCounter != 3)
            DoCast(me, SPELL_TIGULE_AND_FORORS_SPECIAL_BLEND);
    }

    void DamageTaken(Unit* /*attacker*/, uint32& damage, DamageEffectType /*damagetype*/,
        SpellSchoolMask /*damageSchoolMask*/) override
    {
        if (damage >= me->GetHealth())
            damage = me->GetHealth() - 1;

        if (me->HealthBelowPctDamaged(50, damage))
        {
            if (_fleeCounter > 3 || me->HasAura(SPELL_BLUR))
                return;

            events.Reset();
            _doom.Reset();
            me->InterruptNonMeleeSpells(true);
            me->AttackStop();
            me->SetReactState(REACT_PASSIVE);
            DoCast(me, SPELL_CLEAR_ALL_DEBUFFS);
            DoCast(me, SPELL_BLUR);

            if (_fleeCounter != 2)
                Talk(SAY_MILLHOUSE_EVENT_1);

            events.ScheduleEvent(EVENT_RUN_AWAY, 2s);
            ++_fleeCounter;
        }
    }

    void MovementInform(uint32 type, uint32 pointId) override
    {
        if (type != POINT_MOTION_TYPE)
            return;

        if (pointId < POINT_MILLHOUSE_GROUP_2 || pointId > POINT_MILLHOUSE_GROUP_4)
            return;

        switch (pointId)
        {
            case POINT_MILLHOUSE_GROUP_2:
                me->SetReactState(REACT_AGGRESSIVE);
                if (Creature* worldtrigger = me->FindNearestCreature(NPC_WORLDTRIGGER, 200.0f))
                    me->SetFacingToObject(worldtrigger);
                me->SetHomePosition(me->GetPosition());
                break;
            case POINT_MILLHOUSE_GROUP_3:
                me->SetReactState(REACT_AGGRESSIVE);
                me->SetOrientation(5.931499f);
                me->SetHomePosition(me->GetPosition());
                break;
            case POINT_MILLHOUSE_GROUP_4:
                me->SetOrientation(3.455752f);
                me->SetHomePosition(me->GetPosition());
                Talk(SAY_MILLHOUSE_EVENT_2);
                events.ScheduleEvent(EVENT_CAST_IMPENDING_DOOM, 1s);
                break;
            default:
                break;
        }

        EnterEvadeMode(EVADE_REASON_NO_HOSTILES);
    }

    void UpdateAI(uint32 diff) override
    {
        // Do not update events if Millhouse is aggressive and has no combat.
        if (!UpdateVictim() && me->GetReactState() == REACT_AGGRESSIVE)
            return;

        events.Update(diff);

        // Not CPP's: his Doom is broken off during its cast, so that event has a map of its own. CPP lets it past the
        // look at the cast by the aura's id (86838, instant), while the cast in progress is 86830.
        _doom.Update(diff);
        if (_doom.ExecuteEvent() == EVENT_INTERRUPT_IMPENDING_DOOM)
        {
            me->InterruptNonMeleeSpells(true);
            me->RemoveAllAuras();
            events.ScheduleEvent(EVENT_CAST_IMPENDING_DOOM, 3s);
        }

        if (me->HasUnitState(UNIT_STATE_CASTING))
            return;

        while (uint32 eventId = events.ExecuteEvent())
        {
            switch (eventId)
            {
                case EVENT_FROSTBOLT_VOLLEY:
                    DoCastAOE(SPELL_FROSTBOLT_VOLLEY);
                    events.ScheduleEvent(EVENT_FROSTBOLT_VOLLEY, 7s);
                    break;
                case EVENT_SHADOWFURY:
                    if (Unit* target = SelectTarget(SelectTargetMethod::Random, 0, 0.0f, true))
                        DoCast(target, SPELL_SHADOWFURY);
                    events.ScheduleEvent(EVENT_SHADOWFURY, 7s);
                    break;
                case EVENT_FEAR:
                    if (Unit* target = SelectTarget(SelectTargetMethod::Random, 0, 0.0f, true))
                        DoCast(target, SPELL_FEAR);
                    events.ScheduleEvent(EVENT_FEAR, 18s);
                    break;
                case EVENT_SHADOW_BOLT:
                    DoCastVictim(SPELL_SHADOW_BOLT);
                    events.Repeat(2s);
                    break;
                case EVENT_CAST_IMPENDING_DOOM:
                    DoCast(me, SPELL_IMPENDING_DOOM);
                    DoCast(me, SPELL_IMPENDING_DOOM_CHANNEL);
                    _doom.ScheduleEvent(EVENT_INTERRUPT_IMPENDING_DOOM, 15s, 20s);
                    break;
                case EVENT_RUN_AWAY:
                    if (_fleeCounter == 1)
                        me->GetMotionMaster()->MovePoint(POINT_MILLHOUSE_GROUP_2, MillhousePointGroup2);
                    else if (_fleeCounter == 2)
                        me->GetMotionMaster()->MovePoint(POINT_MILLHOUSE_GROUP_3, MillhousePointGroup3);
                    else if (_fleeCounter == 3)
                        me->GetMotionMaster()->MovePoint(POINT_MILLHOUSE_GROUP_4, MillhousePointGroup4);
                    break;
                default:
                    break;
            }

            if (me->HasUnitState(UNIT_STATE_CASTING))
                return;
        }
    }

private:
    EventMap events;
    EventMap _doom;
    uint8 _fleeCounter = 0;
};

// 81459 - Force of Earth
class spell_force_of_earth : public SpellScript
{
    PrepareSpellScript(spell_force_of_earth);

    // CPP: can be moved to SAI part, need sniffs to see what this dummy does (note: npc 43552)
    void DummyEffect(SpellEffIndex /*effIndex*/)
    {
        GetCaster()->SetDisplayId(ForceOfEarthDisplay);
    }

    void Register() override
    {
        OnEffectLaunch += SpellEffectFn(spell_force_of_earth::DummyEffect, EFFECT_0, SPELL_EFFECT_DUMMY);
    }
};

// 81008 - Quake: whoever is in the air when it lands is not hit.
class spell_sc_quake : public SpellScript
{
    PrepareSpellScript(spell_sc_quake);

    void FilterTargets(std::list<WorldObject*>& targets)
    {
        targets.remove_if([](WorldObject* object)
        {
            Unit* target = object->ToUnit();
            return target && (target->HasUnitMovementFlag(MOVEMENTFLAG_FALLING)
                || target->HasUnitMovementFlag(MOVEMENTFLAG_FALLING_FAR)
                || target->HasUnitMovementFlag(MOVEMENTFLAG_PITCH_UP));
        });
    }

    void Register() override
    {
        OnObjectAreaTargetSelect += SpellObjectAreaTargetSelectFn(spell_sc_quake::FilterTargets, EFFECT_0,
            TARGET_UNIT_SRC_AREA_ENEMY);
    }
};

// 81235 - Ring Wyrm Knockback: 100 yd behind the caster.
class spell_sc_ring_wyrm_knockback : public SpellScript
{
    PrepareSpellScript(spell_sc_ring_wyrm_knockback);

    void SetDest(SpellDestination& dest)
    {
        Unit* caster = GetCaster();
        float const angle = caster->GetOrientation();
        float const x = caster->GetPositionX() + std::cos(angle + float(M_PI)) * 100.0f;
        float const y = caster->GetPositionY() + std::sin(angle + float(M_PI)) * 100.0f;
        dest.Relocate({ x, y, caster->GetPositionZ(), 0.0f });
    }

    void Register() override
    {
        OnDestinationTargetSelect += SpellDestinationTargetSelectFn(spell_sc_ring_wyrm_knockback::SetDest, EFFECT_0,
            TARGET_DEST_CASTER_RANDOM);
    }
};

class at_sc_corborus_intro : public AreaTriggerScript
{
public:
    at_sc_corborus_intro() : AreaTriggerScript("at_sc_corborus_intro") { }

    bool OnTrigger(Player* player, AreaTrigger const* /*trigger*/) override
    {
        if (InstanceScript* instance = player->GetInstanceScript())
            if (instance->GetData(DATA_EVENT_PROGRESS) < static_cast<uint32>(EventIndex::CorborusIntro))
                instance->SetData(DATA_EVENT_PROGRESS, static_cast<uint32>(EventIndex::CorborusIntro));
        return true;
    }
};

class at_sc_slabhide_intro : public AreaTriggerScript
{
public:
    at_sc_slabhide_intro() : AreaTriggerScript("at_sc_slabhide_intro") { }

    bool OnTrigger(Player* player, AreaTrigger const* /*trigger*/) override
    {
        if (InstanceScript* instance = player->GetInstanceScript())
            if (instance->GetData(DATA_EVENT_PROGRESS) < static_cast<uint32>(EventIndex::SlabhideIntro))
                instance->SetData(DATA_EVENT_PROGRESS, static_cast<uint32>(EventIndex::SlabhideIntro));
        return true;
    }
};

// Q5: the two teleporters, as area triggers on their spots.
class at_sc_teleporter : public AreaTriggerScript
{
public:
    at_sc_teleporter() : AreaTriggerScript("at_sc_teleporter") { }

    bool OnTrigger(Player* player, AreaTrigger const* trigger) override
    {
        InstanceScript* instance = player->GetInstanceScript();
        if (!instance)
            return false;

        std::optional<Point> const arrival = TeleporterArrival(trigger->entry,
            instance->GetBossState(DATA_SLABHIDE) == DONE);
        if (!arrival)
            return false;

        player->NearTeleportTo(arrival->x, arrival->y, arrival->z, arrival->o);
        return true;
    }
};

void RegisterTrash()
{
    RegisterStonecoreCreatureAI(npc_sc_millhouse_manastorm);
    RegisterSpellScript(spell_force_of_earth);
    RegisterSpellScript(spell_sc_quake);
    RegisterSpellScript(spell_sc_ring_wyrm_knockback);
    new at_sc_corborus_intro();
    new at_sc_slabhide_intro();
    new at_sc_teleporter();
}
}
