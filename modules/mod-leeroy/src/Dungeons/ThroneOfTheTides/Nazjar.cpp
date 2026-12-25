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
// Modified 2026-12: an AzerothCore port of the Cataclysm Preservation Project's boss_lady_nazjar.cpp.
// Left out: the heroic waterspouts and the Old Faithful achievement, whose spells have no data here.
// Not CPP's: she holds still at the centre while her shield is up (its 3.3.5 aura roots nothing), and the
// shield count starts over after a wipe.

#include "Boss.h"
#include "CreatureScript.h"
#include "LeeroyTottPolicy.h"
#include "MotionMaster.h"
#include "MoveSpline.h"
#include "Player.h"
#include "ScriptedCreature.h"
#include "SpellInfo.h"
#include "ThroneOfTheTides.h"

#include <algorithm>

namespace Leeroy::Tott
{
namespace
{
enum Texts : uint8
{
    SAY_AGGRO = 0,
    SAY_SLAY = 1,
    SAY_SUMMON_ADDS = 2,
    SAY_DEATH = 3
};

enum Spells : uint32
{
    // Lady Naz'jar
    SPELL_SUMMON_GEYSER = 75722,
    SPELL_FUNGAL_SPORES = 76001,
    SPELL_FUNGAL_SPORES_AURA = 80564,
    SPELL_SHOCK_BLAST = 76008,
    SPELL_WATERSPOUT_SHIELD = 75683,

    // Geyser
    SPELL_GEYSER_VISUAL = 75699,
    SPELL_GEYSER_ERUPTION = 75700,

    // Naz'jar's adds
    SPELL_WATER_JUMP_THROUGH_WINDOW_VISUAL = 74048,
    SPELL_WATER_WINDOW_BREAK_VISUAL = 75808,

    // Naz'jar Honor Guard
    SPELL_ARC_SLASH = 75907,
    SPELL_ENRAGE = 75998,

    // Naz'jar Tempest Witch
    SPELL_CHAIN_LIGHTNING = 75813,
    SPELL_LIGHTNING_SURGE = 75992
};

enum Events : uint32
{
    EVENT_SUMMON_GEYSER = 1,
    EVENT_FUNGAL_SPORES,
    EVENT_SHOCK_BLAST,
    EVENT_REENGAGE,
    EVENT_ARC_SLASH,
    EVENT_CHAIN_LIGHTNING,
    EVENT_LIGHTNING_SURGE
};

constexpr uint8 ShieldAdds = 3;

Position const LadyNazjarCenterPosition = { 191.5f, 802.7f, 807.6f, 4.414708f };

Position const LadyNazjarAddPositions[ShieldAdds] =
{
    { 249.9375f, 802.25f,   828.8116f, 3.147335f },
    { 191.1979f, 745.6007f, 830.6442f, 1.532863f },
    { 191.8733f, 859.5452f, 831.4933f, 4.705678f }
};

Position const LadyNazjarAddJumpPositions[ShieldAdds] =
{
    { 208.7847f, 802.2274f, 808.3681f },
    { 191.4826f, 784.6146f, 808.3681f },
    { 191.8229f, 820.0486f, 808.3681f }
};

struct boss_lady_nazjar : public TidesBossAI
{
    explicit boss_lady_nazjar(Creature* creature) : TidesBossAI(creature, DATA_LADY_NAZJAR) { }

    void Reset() override
    {
        _Reset();
        me->SetReactState(REACT_AGGRESSIVE);
        Cpp::MakeInterruptible(me, false);
        _shieldsDone = 0;
        _killedAdds = 0;
        _inTransition = false;
    }

    void JustEngagedWith(Unit* who) override
    {
        TidesBossAI::JustEngagedWith(who);
        Talk(SAY_AGGRO);
        HandleDoor(false);
        ScheduleFight();
    }

    void KilledUnit(Unit* who) override
    {
        if (who->IsPlayer())
            Talk(SAY_SLAY);
    }

    void EnterEvadeMode(EvadeReason why) override
    {
        HandleDoor(true);
        instance->SetData(DATA_LADY_NAZJAR_GEYSERS, NOT_STARTED);
        TidesBossAI::EnterEvadeMode(why);
    }

    void JustDied(Unit* killer) override
    {
        TidesBossAI::JustDied(killer);
        Talk(SAY_DEATH);
        HandleDoor(false);
        instance->SetData(DATA_LADY_NAZJAR_GEYSERS, NOT_STARTED);
    }

    // Her adds join the fight themselves, once they have landed.
    void JustSummoned(Creature* summon) override
    {
        summons.Summon(summon);
        if (summon->GetEntry() != NPC_GEYSER)
            return;

        summon->CastSpell(summon, SPELL_GEYSER_VISUAL);
        summon->m_Events.AddEventAtOffset([summon]()
        {
            summon->RemoveAllAuras();
            summon->CastSpell(summon, SPELL_GEYSER_ERUPTION);
        }, 6s);
    }

    void SummonedCreatureDies(Creature* summon, Unit* /*killer*/) override
    {
        if (summon->GetEntry() != NPC_NAZJAR_HONOR_GUARD && summon->GetEntry() != NPC_NAZJAR_TEMPEST_WITCH)
            return;

        if (++_killedAdds == ShieldAdds && me->HasAura(SPELL_WATERSPOUT_SHIELD))
        {
            me->RemoveAurasDueToSpell(SPELL_WATERSPOUT_SHIELD);
            events.RescheduleEvent(EVENT_REENGAGE, 1ms);
        }
    }

    void OnSpellCast(SpellInfo const* spell) override
    {
        TidesBossAI::OnSpellCast(spell);
        ShockBlastIsOver(spell);
    }

    void OnSpellFailed(SpellInfo const* spell) override
    {
        TidesBossAI::OnSpellFailed(spell);
        ShockBlastIsOver(spell);
    }

    void DamageTaken(Unit* /*attacker*/, uint32& damage, DamageEffectType /*type*/, SpellSchoolMask /*school*/) override
    {
        if (!NazjarMayDie(_shieldsDone, _inTransition))
            damage = CappedDamage(me->GetHealth(), 1, damage);

        uint32 const shieldAt = NazjarShieldAt(_shieldsDone);
        if (shieldAt && me->HealthBelowPctDamaged(shieldAt, damage))
            RaiseShield();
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
                case EVENT_SUMMON_GEYSER:
                    if (Unit* target = SelectTarget(SelectTargetMethod::Random, 0, 50.0f, true))
                        DoCast(target, SPELL_SUMMON_GEYSER);
                    events.Repeat(11s, 16s);
                    break;
                case EVENT_FUNGAL_SPORES:
                    if (Unit* target = SelectTarget(SelectTargetMethod::Random, 0, 50.0f, true))
                        DoCast(target, SPELL_FUNGAL_SPORES);
                    events.Repeat(13s, 19s);
                    break;
                case EVENT_SHOCK_BLAST:
                    Cpp::MakeInterruptible(me, true);
                    DoCastVictim(SPELL_SHOCK_BLAST);
                    events.Repeat(15s, 16s);
                    break;
                case EVENT_REENGAGE:
                    _inTransition = false;
                    me->SetReactState(REACT_AGGRESSIVE);
                    instance->SetData(DATA_LADY_NAZJAR_GEYSERS, NOT_STARTED);
                    ScheduleFight();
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
    void ScheduleFight()
    {
        events.ScheduleEvent(EVENT_SUMMON_GEYSER, 11s, 16s);
        events.ScheduleEvent(EVENT_FUNGAL_SPORES, 13s, 19s);
        events.ScheduleEvent(EVENT_SHOCK_BLAST, 13s, 16s);
    }

    // At 60% and 30%: she goes to the centre behind her shield, the geysers erupt, and three adds come through the
    // windows. The shield drops when the adds are dead, or after a minute.
    void RaiseShield()
    {
        _inTransition = true;
        ++_shieldsDone;
        _killedAdds = 0;
        events.Reset();
        me->InterruptNonMeleeSpells(true);
        me->SetReactState(REACT_PASSIVE);
        me->AttackStop();
        me->GetMotionMaster()->Clear();
        me->GetMotionMaster()->MoveIdle();
        me->NearTeleportTo(LadyNazjarCenterPosition.GetPositionX(), LadyNazjarCenterPosition.GetPositionY(),
            LadyNazjarCenterPosition.GetPositionZ(), LadyNazjarCenterPosition.GetOrientation());
        instance->SetData(DATA_LADY_NAZJAR_GEYSERS, IN_PROGRESS);
        Talk(SAY_SUMMON_ADDS);
        DoCastSelf(SPELL_WATERSPOUT_SHIELD);
        events.ScheduleEvent(EVENT_REENGAGE, 1min + 1s + 500ms);

        for (uint8 i = 0; i < ShieldAdds; ++i)
        {
            Creature* add = DoSummon(i == 0 ? NPC_NAZJAR_HONOR_GUARD : NPC_NAZJAR_TEMPEST_WITCH,
                LadyNazjarAddPositions[i], 4 * IN_MILLISECONDS);
            if (!add)
                continue;

            add->SetReactState(REACT_PASSIVE);
            add->SetDisableGravity(true);
            add->CastSpell(add, SPELL_WATER_WINDOW_BREAK_VISUAL);
            add->GetMotionMaster()->MoveJump(LadyNazjarAddJumpPositions[i], 16.0f, 11.0f);
            add->m_Events.AddEventAtOffset([add]()
            {
                add->RemoveAurasDueToSpell(SPELL_WATER_JUMP_THROUGH_WINDOW_VISUAL);
                add->SetDisableGravity(false);
                Cpp::FightAfter(add, 1s);
            }, Milliseconds(std::max<int32>(add->movespline->Duration(), 1)));
        }
    }

    void ShockBlastIsOver(SpellInfo const* spell)
    {
        if (spell->Id == SPELL_SHOCK_BLAST)
            Cpp::MakeInterruptible(me, false);
    }

    void HandleDoor(bool open)
    {
        if (GameObject* door = instance->GetGameObject(DATA_ABYSSAL_MAW_DOOR_2))
            door->SetGoState(open ? GO_STATE_ACTIVE : GO_STATE_READY);
    }

    uint32 _shieldsDone = 0;
    uint8 _killedAdds = 0;
    bool _inTransition = false;
};

struct npc_nazjar_nazjar_honor_guard : public ScriptedAI
{
    using ScriptedAI::ScriptedAI;

    void Reset() override
    {
        _events.Reset();
        _enraged = false;
    }

    void JustEngagedWith(Unit* /*who*/) override
    {
        _events.ScheduleEvent(EVENT_ARC_SLASH, 5s, 6s);
    }

    void DamageTaken(Unit* /*attacker*/, uint32& damage, DamageEffectType /*type*/, SpellSchoolMask /*school*/) override
    {
        if (!_enraged && me->HealthBelowPctDamaged(35, damage))
        {
            DoCastSelf(SPELL_ENRAGE);
            _enraged = true;
        }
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
            if (eventId == EVENT_ARC_SLASH)
            {
                DoCastAOE(SPELL_ARC_SLASH);
                _events.Repeat(5s, 6s);
            }
        }

        DoMeleeAttackIfReady();
    }

private:
    EventMap _events;
    bool _enraged = false;
};

struct npc_nazjar_nazjar_tempest_witch : public ScriptedAI
{
    using ScriptedAI::ScriptedAI;

    void Reset() override
    {
        _events.Reset();
    }

    void AttackStart(Unit* who) override
    {
        AttackStartCaster(who, 15.0f);
    }

    void JustEngagedWith(Unit* /*who*/) override
    {
        Cpp::MakeInterruptible(me, false);
        _events.ScheduleEvent(EVENT_CHAIN_LIGHTNING, 1s, 2s);
        _events.ScheduleEvent(EVENT_LIGHTNING_SURGE, 14s, 16s);
    }

    void OnSpellCast(SpellInfo const* spell) override
    {
        ChainLightningIsOver(spell);
    }

    void OnSpellFailed(SpellInfo const* spell) override
    {
        ChainLightningIsOver(spell);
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
                case EVENT_CHAIN_LIGHTNING:
                    if (Unit* target = SelectTarget(SelectTargetMethod::Random, 0, 50.0f, true))
                    {
                        Cpp::MakeInterruptible(me, true);
                        DoCast(target, SPELL_CHAIN_LIGHTNING);
                    }
                    _events.Repeat(2s + 500ms);
                    break;
                case EVENT_LIGHTNING_SURGE:
                    if (Unit* target = SelectTarget(SelectTargetMethod::Random, 0, 50.0f, true))
                        DoCast(target, SPELL_LIGHTNING_SURGE);
                    _events.Repeat(14s, 16s);
                    break;
                default:
                    break;
            }

            if (me->HasUnitState(UNIT_STATE_CASTING))
                return;
        }
    }

private:
    void ChainLightningIsOver(SpellInfo const* spell)
    {
        if (spell->Id == SPELL_CHAIN_LIGHTNING)
            Cpp::MakeInterruptible(me, false);
    }

    EventMap _events;
};
}

void RegisterNazjar()
{
    RegisterThroneOfTheTidesCreatureAI(boss_lady_nazjar);
    RegisterThroneOfTheTidesCreatureAI(npc_nazjar_nazjar_honor_guard);
    RegisterThroneOfTheTidesCreatureAI(npc_nazjar_nazjar_tempest_witch);
}
}
