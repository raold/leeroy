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
// Modified 2026-12: an AzerothCore port of the Cataclysm Preservation Project's boss_corborus.cpp.
// Left out: the heroic Crystal Shards and their barrage aura, Twilight Documents (a quest object), and Millhouse's
// knockdown emote, which 3.3.5 does not have.
// Not CPP's: Corborus is the instance's summon, so when he wins he goes for good and only the instance brings him back
// (decision 10); his fight sets the boss state when it starts.

#include "Boss.h"
#include "Containers.h"
#include "CreatureScript.h"
#include "InstanceScript.h"
#include "MotionMaster.h"
#include "ScriptedCreature.h"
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
    // Corborus Intro
    SPELL_RING_WYRM_CHARGE = 81237,
    SPELL_DOOR_BREAK = 81232,

    // Corborus
    SPELL_DAMPENING_WAVE = 82415,
    SPELL_CRYSTAL_BARRAGE_TARGETING = 81634,
    SPELL_CRYSTAL_BARRAGE = 86881,
    SPELL_CLEAR_ALL_DEBUFFS = 34098,
    SPELL_SUBMERGE = 81629,
    SPELL_TRASHING_CHARGE_TELEPORT = 81839,
    SPELL_SUMMON_TRASHING_CHARGE = 81816,
    SPELL_TRASHING_CHARGE_VISUAL = 81801,
    SPELL_TRASHING_CHARGE_EFFECT = 81828,
    SPELL_EMERGE = 81948,

    // Rock Borer
    SPELL_ROCK_BORER_EMERGE = 82185,
    SPELL_ROCK_BORE = 80028
};

enum Events
{
    // Corborus Intro
    EVENT_CORBORUS_CHARGE = 1,
    EVENT_CORBORUS_KNOCKBACK,
    EVENT_CORBORUS_FACE_PLAYERS,

    // Corborus boss
    EVENT_DAMPENING_WAVE,
    EVENT_CRYSTAL_BARRAGE,
    EVENT_SUBMERGE,
    EVENT_TELEPORT,
    EVENT_TRASHING_CHARGE,
    EVENT_EMERGE,
    EVENT_ATTACK,

    // Rock Borer
    EVENT_EMERGED,
    EVENT_ROCK_BORE
};

constexpr float CorborusFacing = 3.176499f;
}

struct boss_corborus : public StonecoreBossAI
{
    explicit boss_corborus(Creature* creature) : StonecoreBossAI(creature, DATA_CORBORUS) { }

    void Reset() override
    {
        StonecoreBossAI::Reset();
        _countTrashingCharge = 0;

        if (instance->GetData(DATA_EVENT_PROGRESS) < static_cast<uint32>(EventIndex::CorborusIntro))
        {
            me->SetUnitFlag(UNIT_FLAG_NOT_SELECTABLE);
            me->SetImmuneToPC(true);
        }
    }

    void JustEngagedWith(Unit* who) override
    {
        StonecoreBossAI::JustEngagedWith(who);
        events.ScheduleEvent(EVENT_DAMPENING_WAVE, 10s);
        events.ScheduleEvent(EVENT_CRYSTAL_BARRAGE, 15s);
        events.ScheduleEvent(EVENT_SUBMERGE, 36s);
    }

    void EnterEvadeMode(EvadeReason why) override
    {
        StonecoreBossAI::EnterEvadeMode(why);
        instance->SetBossState(DATA_CORBORUS, FAIL);
        me->DespawnOrUnsummon();
    }

    void DoAction(int32 action) override
    {
        switch (action)
        {
            case ACTION_CORBORUS_INTRO: // Executes Corborus intro event
                if (Creature* millhouse = instance->GetCreature(DATA_MILLHOUSE_MANASTORM))
                {
                    millhouse->InterruptNonMeleeSpells(true);
                    millhouse->RemoveAllAuras();
                }

                events.ScheduleEvent(EVENT_CORBORUS_CHARGE, 1s);
                break;
            default:
                break;
        }
    }

    void JustSummoned(Creature* summon) override
    {
        summons.Summon(summon);

        if (summon->GetEntry() == NPC_TRASHING_CHARGE)
            summon->CastSpell(summon, SPELL_TRASHING_CHARGE_EFFECT);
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
                case EVENT_CORBORUS_CHARGE:
                    // Face Millhouse and other mobs
                    instance->SetData(DATA_MILLHOUSE_EVENT_FACE, 0);

                    // Open rock gate and cast visual from nearby worldtrigger
                    instance->SetData(DATA_HANDLE_CORBORUS_ROCKDOOR, 0);
                    if (Creature* worldtrigger = me->FindNearestCreature(NPC_WORLDTRIGGER, 60.0f))
                        worldtrigger->CastSpell(worldtrigger, SPELL_DOOR_BREAK, true);

                    // Make Corborus charge
                    DoCast(me, SPELL_RING_WYRM_CHARGE, true);

                    events.ScheduleEvent(EVENT_CORBORUS_KNOCKBACK, 1s);
                    break;
                case EVENT_CORBORUS_KNOCKBACK:
                    // Knockback Millhouse and other mobs
                    instance->SetData(DATA_MILLHOUSE_EVENT_KNOCKBACK, 0);
                    events.ScheduleEvent(EVENT_CORBORUS_FACE_PLAYERS, 2s);
                    break;
                case EVENT_CORBORUS_FACE_PLAYERS:
                    me->SetFacingTo(CorborusFacing);
                    me->SetHomePosition(CorborusRespawnPos);  // not his tunnel: by it others tell whose room this is
                    me->RemoveUnitFlag(UNIT_FLAG_NOT_SELECTABLE);
                    me->SetImmuneToPC(false);

                    // Despawn Millhouse and all trash
                    instance->SetData(DATA_MILLHOUSE_EVENT_DESPAWN, 0);
                    break;
                case EVENT_DAMPENING_WAVE:
                    DoCastAOE(SPELL_DAMPENING_WAVE);
                    events.Repeat(15s);
                    break;
                case EVENT_CRYSTAL_BARRAGE:
                    DoCastAOE(SPELL_CRYSTAL_BARRAGE_TARGETING, true);
                    events.Repeat(10s);
                    break;
                case EVENT_SUBMERGE:
                    events.RescheduleEvent(EVENT_DAMPENING_WAVE, 35s);
                    events.RescheduleEvent(EVENT_CRYSTAL_BARRAGE, 30s);
                    events.Repeat(100s);

                    me->SetReactState(REACT_PASSIVE);
                    me->SetUnitFlag(UNIT_FLAG_NOT_SELECTABLE);
                    DoCast(me, SPELL_CLEAR_ALL_DEBUFFS);
                    me->AttackStop();

                    DoCast(me, SPELL_SUBMERGE);

                    _countTrashingCharge = 0;
                    events.ScheduleEvent(EVENT_TELEPORT, 500ms);
                    break;
                case EVENT_TELEPORT:
                    if (Unit* target = SelectTarget(SelectTargetMethod::Random, 0, 100.0f, true))
                        DoCast(target, SPELL_TRASHING_CHARGE_TELEPORT);
                    ++_countTrashingCharge;

                    if (_countTrashingCharge <= 4)
                        events.ScheduleEvent(EVENT_TRASHING_CHARGE, 1s);
                    else
                        events.ScheduleEvent(EVENT_EMERGE, 2500ms);
                    break;
                case EVENT_TRASHING_CHARGE:
                    DoCast(me, SPELL_SUMMON_TRASHING_CHARGE);
                    DoCast(me, SPELL_TRASHING_CHARGE_VISUAL);
                    events.ScheduleEvent(EVENT_TELEPORT, 5s);
                    break;
                case EVENT_EMERGE:
                    me->RemoveAllAuras();
                    me->RemoveUnitFlag(UNIT_FLAG_NOT_SELECTABLE);
                    DoCast(me, SPELL_EMERGE);
                    events.ScheduleEvent(EVENT_ATTACK, 2500ms);
                    break;
                case EVENT_ATTACK:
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
    uint32 _countTrashingCharge = 0;
};

struct npc_rock_borer : public ScriptedAI
{
    explicit npc_rock_borer(Creature* creature) : ScriptedAI(creature), _instance(creature->GetInstanceScript())
    {
        me->SetDisableGravity(true);
        me->SetReactState(REACT_PASSIVE);
    }

    void IsSummonedBy(WorldObject* /*summoner*/) override
    {
        if (_instance)
            if (Creature* corborus = _instance->GetCreature(DATA_CORBORUS); corborus && corborus->IsAIEnabled)
                corborus->AI()->JustSummoned(me);

        _events.ScheduleEvent(EVENT_EMERGED, 1200ms);
        _events.ScheduleEvent(EVENT_ROCK_BORE, 17s);
        DoZoneInCombat();
        DoCast(me, SPELL_ROCK_BORER_EMERGE);
    }

    void UpdateAI(uint32 diff) override
    {
        if (!UpdateVictim() && me->GetReactState() != REACT_PASSIVE)
            return;

        _events.Update(diff);

        if (me->HasUnitState(UNIT_STATE_CASTING))
            return;

        while (uint32 eventId = _events.ExecuteEvent())
        {
            switch (eventId)
            {
                case EVENT_EMERGED:
                    me->RemoveAurasDueToSpell(SPELL_ROCK_BORER_EMERGE);
                    me->SetReactState(REACT_AGGRESSIVE);
                    break;
                case EVENT_ROCK_BORE:
                    DoCastVictim(SPELL_ROCK_BORE);
                    _events.Repeat(17s); // CPP: need sniffs for this timer
                    break;
                default:
                    break;
            }
        }

        DoMeleeAttackIfReady();
    }

private:
    EventMap _events;
    InstanceScript* _instance;
};

class spell_corborus_crystal_barrage_targeting : public SpellScript
{
    PrepareSpellScript(spell_corborus_crystal_barrage_targeting);

    bool Validate(SpellInfo const* /*spellInfo*/) override
    {
        return ValidateSpellInfo({ SPELL_CRYSTAL_BARRAGE });
    }

    void FilterTargets(std::list<WorldObject*>& targets)
    {
        if (targets.empty())
            return;

        Acore::Containers::RandomResize(targets, 1);
    }

    void HandleEffect(SpellEffIndex /*effIndex*/)
    {
        if (Unit* caster = GetCaster())
        {
            caster->StopMoving();
            caster->CastSpell(GetHitUnit(), SPELL_CRYSTAL_BARRAGE);
        }
    }

    void Register() override
    {
        OnObjectAreaTargetSelect += SpellObjectAreaTargetSelectFn(
            spell_corborus_crystal_barrage_targeting::FilterTargets, EFFECT_0, TARGET_UNIT_SRC_AREA_ENEMY);
        OnEffectHitTarget += SpellEffectFn(spell_corborus_crystal_barrage_targeting::HandleEffect, EFFECT_0,
            SPELL_EFFECT_SCRIPT_EFFECT);
    }
};

void RegisterCorborus()
{
    RegisterStonecoreCreatureAI(boss_corborus);
    RegisterStonecoreCreatureAI(npc_rock_borer);
    RegisterSpellScript(spell_corborus_crystal_barrage_targeting);
}
}
