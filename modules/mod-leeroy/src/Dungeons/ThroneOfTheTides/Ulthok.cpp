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
// Modified 2026-12: an AzerothCore port of the Cataclysm Preservation Project's boss_commander_ulthok.cpp.
// Left out: his whispered lines and their voice spells, and Squeeze's vehicle ride, which have no data here.
// Not CPP's: Squeeze picks through LeeroyTottPolicy (never the tank, the dead or the charmed), and a beaten Ulthok
// comes back by the core's evade respawn rather than the instance's.

#include "Boss.h"
#include "CreatureScript.h"
#include "LeeroyTottPolicy.h"
#include "Player.h"
#include "ScriptedCreature.h"
#include "SpellAuraEffects.h"
#include "SpellInfo.h"
#include "SpellScript.h"
#include "SpellScriptLoader.h"
#include "ThroneOfTheTides.h"

namespace Leeroy::Tott
{
namespace
{
enum Texts : uint8
{
    SAY_AGGRO = 0,
    SAY_SLAY = 2,
    SAY_DEATH = 4
};

enum Spells : uint32
{
    SPELL_SQUEEZE = 76026,
    SPELL_ENRAGE = 76100,
    SPELL_CURSE_OF_FATIGUE = 76094,
    SPELL_DARK_FISSURE = 76047
};

enum Events : uint32
{
    EVENT_ROAR_EMOTE = 1,
    EVENT_READY_ULTHOK,
    EVENT_SQUEEZE,
    EVENT_ENRAGE,
    EVENT_CURSE_OF_FATIGUE,
    EVENT_DARK_FISSURE
};

// CPP counts its intro as phase 0, which an event map treats as every phase.
enum Phases : uint8
{
    PHASE_INTRO = 1,
    PHASE_COMBAT = 2
};

struct boss_commander_ulthok : public TidesBossAI
{
    explicit boss_commander_ulthok(Creature* creature) : TidesBossAI(creature, DATA_COMMANDER_ULTHOK) { }

    void Reset() override
    {
        _Reset();
        events.SetPhase(PHASE_INTRO);
    }

    void JustEngagedWith(Unit* who) override
    {
        TidesBossAI::JustEngagedWith(who);
        Talk(SAY_AGGRO);
        events.SetPhase(PHASE_COMBAT);
        events.ScheduleEvent(EVENT_SQUEEZE, 13s + 200ms, 0, PHASE_COMBAT);
        events.ScheduleEvent(EVENT_ENRAGE, 32s, 33s, 0, PHASE_COMBAT);
        events.ScheduleEvent(EVENT_CURSE_OF_FATIGUE, 13s, 0, PHASE_COMBAT);
        events.ScheduleEvent(EVENT_DARK_FISSURE, 7s, 0, PHASE_COMBAT);
    }

    // The intro ends here: he lands in the coral garden, roars, and is ready to fight.
    void JustReachedHome() override
    {
        TidesBossAI::JustReachedHome();
        events.ScheduleEvent(EVENT_ROAR_EMOTE, 1s, 0, PHASE_INTRO);
    }

    void KilledUnit(Unit* who) override
    {
        if (who->IsPlayer())
            Talk(SAY_SLAY);
    }

    void JustDied(Unit* killer) override
    {
        TidesBossAI::JustDied(killer);
        Talk(SAY_DEATH);
    }

    void UpdateAI(uint32 diff) override
    {
        if (!events.IsInPhase(PHASE_INTRO) && !UpdateVictim())
            return;

        events.Update(diff);

        if (me->HasUnitState(UNIT_STATE_CASTING))
            return;

        while (uint32 eventId = events.ExecuteEvent())
        {
            switch (eventId)
            {
                case EVENT_ROAR_EMOTE:
                    me->HandleEmoteCommand(EMOTE_ONESHOT_ROAR);
                    events.ScheduleEvent(EVENT_READY_ULTHOK, 4s, 0, PHASE_INTRO);
                    break;
                case EVENT_READY_ULTHOK:
                    me->SetEmoteState(EMOTE_STATE_READY_UNARMED);
                    me->RemoveUnitFlag(UNIT_FLAG_IMMUNE_TO_PC);
                    break;
                case EVENT_SQUEEZE:
                    if (Player* target = PickPlayer(me, SqueezeCandidates))
                        DoCast(target, SPELL_SQUEEZE);
                    events.Repeat(20s);
                    break;
                case EVENT_ENRAGE:
                    DoCastSelf(SPELL_ENRAGE);
                    events.Repeat(32s, 33s);
                    break;
                case EVENT_CURSE_OF_FATIGUE:
                    if (Unit* target = SelectTarget(SelectTargetMethod::Random, 0, 50.0f, true))
                        DoCast(target, SPELL_CURSE_OF_FATIGUE);
                    events.Repeat(18s, 23s);
                    break;
                case EVENT_DARK_FISSURE:
                    DoCastSelf(SPELL_DARK_FISSURE);
                    events.Repeat(20s, 23s);
                    break;
                default:
                    break;
            }

            if (me->HasUnitState(UNIT_STATE_CASTING))
                return;
        }

        if (events.IsInPhase(PHASE_COMBAT))
            DoMeleeAttackIfReady();
    }
};

// The fissure's pulse reaches as far as the fissure has grown.
class spell_ulthok_dark_fissure : public AuraScript
{
    PrepareAuraScript(spell_ulthok_dark_fissure);

    void HandlePeriodic(AuraEffect const* aurEff)
    {
        PreventDefaultAction();
        if (Unit* target = GetTarget())
            target->CastCustomSpell(aurEff->GetSpellInfo()->Effects[EFFECT_0].TriggerSpell, SPELLVALUE_RADIUS_MOD,
                int32(target->GetObjectScale() * 300), nullptr, true, nullptr, aurEff, target->GetGUID());
    }

    void Register() override
    {
        OnEffectPeriodic += AuraEffectPeriodicFn(spell_ulthok_dark_fissure::HandlePeriodic, EFFECT_0,
            SPELL_AURA_PERIODIC_TRIGGER_SPELL);
    }
};
}

void RegisterUlthok()
{
    RegisterThroneOfTheTidesCreatureAI(boss_commander_ulthok);
    RegisterSpellScript(spell_ulthok_dark_fissure);
}
}
