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
// Modified 2026-12: an AzerothCore port of the Cataclysm Preservation Project's boss_grand_vizier_ertan.cpp.
// Left out: the heroic Summon Tempest and the encounter frame (map 657 has only its normal mode here).

#include "Boss.h"
#include "../CppCompat.h"
#include "CreatureScript.h"
#include "InstanceScript.h"
#include "MotionMaster.h"
#include "PassiveAI.h"
#include "ScriptedCreature.h"
#include "SpellInfo.h"
#include "SpellScript.h"
#include "SpellScriptLoader.h"
#include "TemporarySummon.h"

namespace Leeroy::VortexPinnacle
{
namespace
{
enum Spells : uint32
{
    // Grand Vizier Ertan
    SPELL_STORMS_EDGE_PERIODIC = 86295,
    SPELL_LIGHTNING_BOLT = 86331,
    SPELL_STORMS_EDGE_VISUAL = 86329,
    SPELL_STORMS_EDGE_PERIODIC_2 = 86310,
    SPELL_STORMS_EDGE_TRIGGERED_1 = 86284,
    SPELL_STORMS_EDGE_SCRIPT = 86299
};

enum Texts
{
    SAY_AGGRO = 0,
    SAY_ANNOUNCE_STORMS_EDGE = 1
};

enum Events
{
    // Grand Vizier Ertan
    EVENT_STORMS_EDGE = 1,
    EVENT_STORMS_EDGE_AURA,
    EVENT_END_STORMS_EDGE,
    EVENT_LIGHTNING_BOLT,

    // Ertan's Vortex
    EVENT_MOVE_POINT
};

enum Actions
{
    ACTION_STORMS_EDGE = 1
};

enum Points
{
    POINT_NONE = 0,
    POINT_ROTATE = 1
};

constexpr uint8 MaxVortexPoints = 8;

Position const ErtansVortexPoints[MaxVortexPoints] =
{
    { -744.889f,  3.98611f, 635.6728f }, // South
    { -737.552f,  21.592f,  635.6728f }, // South-West
    { -719.802f,  28.8351f, 635.6728f }, // West
    { -702.144f,  21.9878f, 635.6728f }, // North-West
    { -694.911f,  4.16493f, 635.6728f }, // North
    { -702.212f, -13.6806f, 635.6728f }, // North-East
    { -719.934f, -20.9497f, 635.6728f }, // East
    { -737.649f, -13.5347f, 635.6728f }  // South-East
};

Position const ErtansVortexMiddlePoints[MaxVortexPoints] =
{
    { -724.3819f,  2.915083f,   635.6728f }, // South
    { -724.0161f,  6.648534f,   635.6728f }, // South-West
    { -721.1381f,  9.082433f,   635.6728f }, // West
    { -716.7177f,  8.423817f,   635.6728f }, // North-West
    { -714.6548f,  5.146466f,   635.6728f }, // North
    { -715.2417f,  1.857746f,   635.6728f }, // North-East
    { -718.2345f, -0.4830246f,  635.6728f }, // East
    { -721.9816f, -0.05864143f, 635.6728f }  // South-East
};
}

struct boss_grand_vizier_ertan : public VortexPinnacleBossAI
{
    explicit boss_grand_vizier_ertan(Creature* creature) : VortexPinnacleBossAI(creature, DATA_GRAND_VIZIER_ERTAN) { }

    void JustEngagedWith(Unit* who) override
    {
        VortexPinnacleBossAI::JustEngagedWith(who);
        // Storm's Edge is cast triggered, unlike CPP's: a kicked Lightning Bolt locks his school, and the core would
        // refuse it.
        DoCastSelf(SPELL_STORMS_EDGE_PERIODIC, true);
        Talk(SAY_AGGRO);

        for (uint8 i = 0; i < MaxVortexPoints; ++i)
            if (Creature* vortex = DoSummon(NPC_ERTANS_VORTEX, ErtansVortexPoints[i], 0, TEMPSUMMON_MANUAL_DESPAWN))
                vortex->GetMotionMaster()->MovePoint(POINT_ROTATE + i,
                    ErtansVortexPoints[i + 1 < MaxVortexPoints ? i + 1 : 0]);

        events.ScheduleEvent(EVENT_STORMS_EDGE, 24s);
        events.ScheduleEvent(EVENT_LIGHTNING_BOLT, 1ms);
    }

    void EnterEvadeMode(EvadeReason why) override
    {
        VortexPinnacleBossAI::EnterEvadeMode(why);
        Cpp::DespawnAtEvade(me);
    }

    void JustDied(Unit* killer) override
    {
        VortexPinnacleBossAI::JustDied(killer);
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
                case EVENT_STORMS_EDGE:
                {
                    Talk(SAY_ANNOUNCE_STORMS_EDGE);
                    DoCastSelf(SPELL_STORMS_EDGE_VISUAL);
                    EntryCheckPredicate pred(NPC_ERTANS_VORTEX);
                    summons.DoAction(ACTION_STORMS_EDGE, pred, MaxVortexPoints);
                    events.ScheduleEvent(EVENT_STORMS_EDGE_AURA, 3s);
                    events.Repeat(31s);
                    break;
                }
                case EVENT_STORMS_EDGE_AURA:
                    me->RemoveAurasDueToSpell(SPELL_STORMS_EDGE_PERIODIC);
                    DoCastSelf(SPELL_STORMS_EDGE_PERIODIC_2, true);
                    events.ScheduleEvent(EVENT_END_STORMS_EDGE, 6s);
                    break;
                case EVENT_END_STORMS_EDGE:
                    me->RemoveAurasDueToSpell(SPELL_STORMS_EDGE_PERIODIC_2);
                    DoCastSelf(SPELL_STORMS_EDGE_PERIODIC, true);
                    break;
                case EVENT_LIGHTNING_BOLT:
                    DoCastVictim(SPELL_LIGHTNING_BOLT);
                    events.Repeat(2s + 400ms);
                    break;
                default:
                    break;
            }

            if (me->HasUnitState(UNIT_STATE_CASTING))
                return;
        }
    }
};

// The eight vortices circle the ring point by point; at Storm's Edge each closes to its middle point for 9 s, then
// takes up the circle again from where it left it.
struct npc_ertan_ertans_vortex : public NullCreatureAI
{
    explicit npc_ertan_ertans_vortex(Creature* creature) : NullCreatureAI(creature) { }

    void DoAction(int32 action) override
    {
        if (action != ACTION_STORMS_EDGE)
            return;

        me->GetMotionMaster()->MovePoint(POINT_NONE, ErtansVortexMiddlePoints[_nextPointId]);
        _events.ScheduleEvent(EVENT_MOVE_POINT, 9s);
    }

    void MovementInform(uint32 movementType, uint32 pointId) override
    {
        if (movementType != POINT_MOTION_TYPE || pointId == POINT_NONE)
            return;

        _nextPointId = pointId < MaxVortexPoints ? pointId : 0;
        _events.ScheduleEvent(EVENT_MOVE_POINT, 1ms);
    }

    void UpdateAI(uint32 diff) override
    {
        _events.Update(diff);

        while (uint32 eventId = _events.ExecuteEvent())
            if (eventId == EVENT_MOVE_POINT)
                me->GetMotionMaster()->MovePoint(_nextPointId + 1, ErtansVortexPoints[_nextPointId]);
    }

private:
    EventMap _events;
    uint32 _nextPointId = 0;
};

// 86284, 86311 - Storm's Edge: each member hit casts 86299 on themselves; 86284 only for a member farther out than its
// value.
class spell_ertan_storms_edge : public SpellScript
{
    PrepareSpellScript(spell_ertan_storms_edge);

    bool Validate(SpellInfo const* /*spellInfo*/) override
    {
        return ValidateSpellInfo({ SPELL_STORMS_EDGE_TRIGGERED_1, SPELL_STORMS_EDGE_SCRIPT });
    }

    void HandleScriptEffect(SpellEffIndex /*effIndex*/)
    {
        Unit* target = GetHitUnit();
        Unit* caster = GetCaster();
        if (!caster || !target)
            return;

        if (GetSpellInfo()->Id == SPELL_STORMS_EDGE_TRIGGERED_1)
        {
            if (caster->GetExactDist2d(target) > GetEffectValue())
                target->CastSpell(target, SPELL_STORMS_EDGE_SCRIPT, true);
        }
        else
            target->CastSpell(target, SPELL_STORMS_EDGE_SCRIPT, true);
    }

    void Register() override
    {
        OnEffectHitTarget += SpellEffectFn(spell_ertan_storms_edge::HandleScriptEffect, EFFECT_0,
            SPELL_EFFECT_SCRIPT_EFFECT);
    }
};

// 86299 - Storm's Edge: the member hit casts this at its nearest vortex, which casts the damage back at the member.
class spell_ertan_storms_edge_script : public SpellScript
{
    PrepareSpellScript(spell_ertan_storms_edge_script);

    void HandleScript(SpellEffIndex /*effIndex*/)
    {
        if (Unit* caster = GetCaster())
            GetHitUnit()->CastSpell(caster, uint32(GetEffectValue()), true);
    }

    void Register() override
    {
        OnEffectHitTarget += SpellEffectFn(spell_ertan_storms_edge_script::HandleScript, EFFECT_0,
            SPELL_EFFECT_SCRIPT_EFFECT);
    }
};

void RegisterErtan()
{
    RegisterVortexPinnacleCreatureAI(boss_grand_vizier_ertan);
    RegisterVortexPinnacleCreatureAI(npc_ertan_ertans_vortex);
    RegisterSpellScript(spell_ertan_storms_edge);
    RegisterSpellScript(spell_ertan_storms_edge_script);
}
}
