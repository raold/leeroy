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
// Modified 2026-12: an AzerothCore port of the Cataclysm Preservation Project's boss_corla_herald_of_twilight.cpp.
// Left out: the heroic achievement and Aura of Acceleration (heroic only), and the warning on someone about to
// evolve, a visual kit 3.3.5a doesn't have.
// Not CPP's: who stands in a beam (Leeroy::Brc::BeamTarget). CPP uses a cone 15 degrees wide behind the zealot, which is
// half a yard across where people stand.

#include "Boss.h"
#include "CreatureScript.h"
#include "GameEventMgr.h"
#include "LeeroyBrcPolicy.h"
#include "Map.h"
#include "ObjectAccessor.h"
#include "Player.h"
#include "SpellAuraEffects.h"
#include "SpellInfo.h"
#include "SpellScript.h"
#include "SpellScriptLoader.h"

#include <vector>

namespace Leeroy::Brc
{
namespace
{
enum CorlaTexts
{
    SAY_AGGRO = 0,
    SAY_SLAY = 1,
    SAY_EVOLUTION_COMPLETE = 2,
    YELL_DEATH = 3,
    SAY_ANNOUNCE_ZEALOT_EVOLVED = 4
};

enum CorlaSpells
{
    SPELL_EVOLUTION = 75610,
    SPELL_DRAIN_ESSENCE = 75645,
    SPELL_DARK_COMMAND = 75823,
    SPELL_TWILIGHT_EVOLUTION = 75732,
    SPELL_WEAR_CHRISTMAS_HAT_RED_SELF_DND = 61400,

    // Twilight Zealot
    SPELL_KNEELING_SUPPLICATION = 75608,
    SPELL_NETHER_BEAM_PERIODIC = 75706,
    SPELL_NETHER_BEAM_VISUAL = 75677,
    SPELL_EVOLUTION_STACKS = 75697,

    // Evolved Twilight Zealot
    SPELL_GRIEVOUS_WHIRL = 76524,
    SPELL_SHADOW_STRIKE = 82362,
    SPELL_INVISIBILITY_AND_STEALTH_DETECTION = 18950,
    SPELL_FORCE_BLAST = 76522,
    SPELL_GRAVITY_STRIKE = 76561,

    // The stalker her essence comes from
    SPELL_NETHER_DRAGON_ESSENCE_VISUAL_1 = 75650,
    SPELL_NETHER_DRAGON_ESSENCE_VISUAL_2 = 75653,
    SPELL_NETHER_DRAGON_ESSENCE_VISUAL_3 = 75654
};

enum CorlaEvents
{
    EVENT_DRAIN_ESSENCE = 1,
    EVENT_EVOLUTION,
    EVENT_DARK_COMMAND,

    EVENT_GRIEVOUS_WHIRL,
    EVENT_SHADOW_STRIKE,
    EVENT_INVISIBILITY_AND_STEALTH_DETECTION,
    EVENT_GRAVITY_STRIKE,
    EVENT_FORCE_BLAST
};

enum CorlaPhases
{
    PHASE_OUT_OF_COMBAT = 1,
    PHASE_IN_COMBAT = 2
};

enum ZealotActions
{
    ACTION_START_EVOLUTION = 0,
    ACTION_EVOLVE
};

constexpr uint16 GAME_EVENT_WINTER_VEIL = 2;

// The middle zealot kneels on heroic only.
Position const TwilightZealotPositions[] =
{
    { 585.0278f, 982.8993f, 155.4369f, 1.500983f },
    { 561.9618f, 983.0191f, 155.4369f, 1.553343f },
    { 573.4844f, 978.5851f, 155.4369f, 1.570796f }
};

struct boss_corla_herald_of_twilight : public Cpp::Appearing<CavernsBossAI>
{
    explicit boss_corla_herald_of_twilight(Creature* creature) : Appearing(creature, DATA_CORLA_HERALD_OF_TWILIGHT) { }

    void OnAppear() override
    {
        events.SetPhase(PHASE_OUT_OF_COMBAT);
        events.ScheduleEvent(EVENT_DRAIN_ESSENCE, 1ms, 0, PHASE_OUT_OF_COMBAT);

        for (uint8 i = 0; i < (IsHeroic() ? 3 : 2); ++i)
            DoSummon(NPC_TWILIGHT_ZEALOT, TwilightZealotPositions[i], 0, TEMPSUMMON_MANUAL_DESPAWN);

        if (sGameEventMgr->IsActiveEvent(GAME_EVENT_WINTER_VEIL))
            DoCastSelf(SPELL_WEAR_CHRISTMAS_HAT_RED_SELF_DND);
    }

    void JustEngagedWith(Unit* who) override
    {
        CavernsBossAI::JustEngagedWith(who);
        Talk(SAY_AGGRO);
        me->InterruptNonMeleeSpells(false);

        events.SetPhase(PHASE_IN_COMBAT);
        events.ScheduleEvent(EVENT_DARK_COMMAND, 24s, 0, PHASE_IN_COMBAT);

        for (ObjectGuid const& guid : summons)
            if (Creature* zealot = ObjectAccessor::GetCreature(*me, guid))
                if (zealot->IsAIEnabled)
                    zealot->AI()->DoAction(ACTION_START_EVOLUTION);
    }

    void KilledUnit(Unit* who) override
    {
        if (who->IsPlayer())
            Talk(SAY_SLAY);
    }

    void JustDied(Unit* killer) override
    {
        CavernsBossAI::JustDied(killer);
        Talk(YELL_DEATH);
    }

    void OnSpellCast(SpellInfo const* spell) override
    {
        CavernsBossAI::OnSpellCast(spell);
        DarkCommandIsOver(spell);
    }

    void OnSpellFailed(SpellInfo const* spell) override
    {
        CavernsBossAI::OnSpellFailed(spell);
        DarkCommandIsOver(spell);
    }

    void UpdateAI(uint32 diff) override
    {
        bool const fighting = !events.IsInPhase(PHASE_OUT_OF_COMBAT);
        if (!UpdateVictim() && fighting)
            return;

        events.Update(diff);

        if (fighting && me->HasUnitState(UNIT_STATE_CASTING))
            return;

        while (uint32 const eventId = events.ExecuteEvent())
        {
            switch (eventId)
            {
                case EVENT_DRAIN_ESSENCE:
                    DoCastSelf(SPELL_DRAIN_ESSENCE);
                    events.Repeat(19s);
                    events.ScheduleEvent(EVENT_EVOLUTION, 17s, 0, PHASE_OUT_OF_COMBAT);
                    break;
                case EVENT_EVOLUTION:
                    me->InterruptNonMeleeSpells(false);
                    DoCastSelf(SPELL_EVOLUTION);
                    break;
                case EVENT_DARK_COMMAND:
                    if (Unit* target = SelectTarget(SelectTargetMethod::Random, 0, NonTankTargetSelector(me)))
                    {
                        Cpp::MakeInterruptible(me, true);
                        DoCast(target, SPELL_DARK_COMMAND);
                    }
                    events.Repeat(23s, 28s);
                    break;
                default:
                    break;
            }
        }

        if (fighting)
            DoMeleeAttackIfReady();
    }

private:
    void DarkCommandIsOver(SpellInfo const* spell)
    {
        if (spell->Id == SPELL_DARK_COMMAND)
            Cpp::MakeInterruptible(me, false);
    }
};

struct npc_corla_twilight_zealot : public ScriptedAI
{
    explicit npc_corla_twilight_zealot(Creature* creature) : ScriptedAI(creature)
    {
        me->SetReactState(REACT_PASSIVE);
    }

    void EnterEvadeMode(EvadeReason /*why*/) override { }

    void JustEngagedWith(Unit* /*who*/) override
    {
        if (InstanceScript* instance = me->GetInstanceScript())
            if (Creature* corla = instance->GetCreature(DATA_CORLA_HERALD_OF_TWILIGHT))
                if (!corla->IsInCombat() && corla->IsAIEnabled)
                    corla->AI()->DoZoneInCombat();
    }

    void IsSummonedBy(WorldObject* /*summoner*/) override
    {
        DoCastSelf(SPELL_KNEELING_SUPPLICATION);
    }

    void DoAction(int32 action) override
    {
        switch (action)
        {
            case ACTION_START_EVOLUTION:
                DoCastSelf(SPELL_NETHER_BEAM_PERIODIC);
                break;
            case ACTION_EVOLVE:
                me->RemoveAllAuras();
                me->UpdateEntry(NPC_EVOLVED_TWILIGHT_ZEALOT);
                me->SetReactState(REACT_AGGRESSIVE);
                DoZoneInCombat();
                events.ScheduleEvent(EVENT_GRIEVOUS_WHIRL, 1ms);
                events.ScheduleEvent(EVENT_SHADOW_STRIKE, 50ms);
                events.ScheduleEvent(EVENT_INVISIBILITY_AND_STEALTH_DETECTION, 2s);
                events.ScheduleEvent(EVENT_FORCE_BLAST, 2s);
                events.ScheduleEvent(EVENT_GRAVITY_STRIKE, 3s);
                break;
            default:
                break;
        }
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
                case EVENT_GRIEVOUS_WHIRL:
                    DoCastAOE(SPELL_GRIEVOUS_WHIRL);
                    events.Repeat(16s, 19s);
                    break;
                case EVENT_SHADOW_STRIKE:
                    DoCastVictim(SPELL_SHADOW_STRIKE);
                    events.Repeat(14s, 17s);
                    break;
                case EVENT_INVISIBILITY_AND_STEALTH_DETECTION:
                    DoCastAOE(SPELL_INVISIBILITY_AND_STEALTH_DETECTION, true);
                    break;
                case EVENT_FORCE_BLAST:
                    if (Unit* target = SelectTarget(SelectTargetMethod::Random, 0, 100.0f, true))
                        DoCast(target, SPELL_FORCE_BLAST);
                    events.Repeat(14s, 17s);
                    break;
                case EVENT_GRAVITY_STRIKE:
                    DoCastVictim(SPELL_GRAVITY_STRIKE);
                    events.Repeat(10s, 11s);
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

// 75649 Nether Dragon Essence
class spell_corla_nether_dragon_essence : public AuraScript
{
    PrepareAuraScript(spell_corla_nether_dragon_essence);

    bool Validate(SpellInfo const* /*spellInfo*/) override
    {
        return ValidateSpellInfo({ SPELL_NETHER_DRAGON_ESSENCE_VISUAL_1, SPELL_NETHER_DRAGON_ESSENCE_VISUAL_2,
            SPELL_NETHER_DRAGON_ESSENCE_VISUAL_3 });
    }

    void HandleTriggerSpell(AuraEffect const* /*aurEff*/)
    {
        PreventDefaultAction();

        if (Unit* caster = GetCaster())
            caster->CastSpell(caster, RAND(SPELL_NETHER_DRAGON_ESSENCE_VISUAL_1, SPELL_NETHER_DRAGON_ESSENCE_VISUAL_2,
                SPELL_NETHER_DRAGON_ESSENCE_VISUAL_3), true);
    }

    void Register() override
    {
        OnEffectPeriodic += AuraEffectPeriodicFn(spell_corla_nether_dragon_essence::HandleTriggerSpell, EFFECT_0,
            SPELL_AURA_PERIODIC_TRIGGER_SPELL);
    }
};

// 75650, 75653, 75654 Nether Dragon Essence
class spell_corla_nether_dragon_essence_visual : public SpellScript
{
    PrepareSpellScript(spell_corla_nether_dragon_essence_visual);

    void ModDestHeight(SpellDestination& dest)
    {
        Position offset = { frand(-35.0f, 35.0f), frand(-25.0f, 25.0f), 0.0f, 0.0f };

        switch (GetSpellInfo()->Id)
        {
            case SPELL_NETHER_DRAGON_ESSENCE_VISUAL_1:
                offset.m_positionZ = 25.0f;
                break;
            case SPELL_NETHER_DRAGON_ESSENCE_VISUAL_2:
                offset.m_positionZ = 17.0f;
                break;
            case SPELL_NETHER_DRAGON_ESSENCE_VISUAL_3:
                offset.m_positionZ = 33.0f;
                break;
            default:
                break;
        }

        dest.RelocateOffset(offset);
    }

    void Register() override
    {
        OnDestinationTargetSelect += SpellDestinationTargetSelectFn(
            spell_corla_nether_dragon_essence_visual::ModDestHeight, EFFECT_0, TARGET_DEST_CASTER_RANDOM);
    }
};

// 75676 Nether Beam: the zealot casts it every 0.4 seconds. Whoever stands in the beam evolves in the zealot's place.
class spell_corla_nether_beam : public SpellScript
{
    PrepareSpellScript(spell_corla_nether_beam);

    bool Validate(SpellInfo const* /*spellInfo*/) override
    {
        return ValidateSpellInfo({ SPELL_NETHER_BEAM_VISUAL, SPELL_EVOLUTION_STACKS });
    }

    void FilterTargets(std::list<WorldObject*>& targets)
    {
        targets.clear();

        Unit* zealot = GetCaster();
        Player* player = PlayerInBeam(zealot);
        if (player)
            targets.push_back(player);
        else
            Feed(zealot);
    }

    void HandleScriptEffect(SpellEffIndex /*effIndex*/)
    {
        Feed(GetHitUnit());
    }

    void Register() override
    {
        OnObjectAreaTargetSelect += SpellObjectAreaTargetSelectFn(spell_corla_nether_beam::FilterTargets, EFFECT_0,
            TARGET_UNIT_CONE_ENTRY);
        OnEffectHitTarget += SpellEffectFn(spell_corla_nether_beam::HandleScriptEffect, EFFECT_0,
            SPELL_EFFECT_SCRIPT_EFFECT);
    }

private:
    Player* PlayerInBeam(Unit* zealot)
    {
        Creature* source = zealot->FindNearestCreature(NPC_INVISIBLE_STALKER, 100.0f);
        if (!source)
            return nullptr;

        float const reach = GetSpellInfo()->Effects[EFFECT_0].CalcRadius(zealot);
        std::vector<Player*> players;
        std::vector<Point> places;
        zealot->GetMap()->DoForAllPlayers([&](Player* player)
        {
            if (!player->IsAlive() || player->IsGameMaster() || player->GetExactDist(zealot) > reach)
                return;
            players.push_back(player);
            places.push_back({ player->GetPositionX(), player->GetPositionY() });
        });

        auto const found = BeamTarget({ source->GetPositionX(), source->GetPositionY() },
            { zealot->GetPositionX(), zealot->GetPositionY() }, places);
        return found ? players[*found] : nullptr;
    }

    static void Feed(Unit* target)
    {
        target->CastSpell(target, SPELL_NETHER_BEAM_VISUAL, true);
        target->CastSpell(target, SPELL_EVOLUTION_STACKS, true);
    }
};

// 75697 Evolution: at a hundred stacks a zealot becomes a drakonid, and a player is Corla's until she dies.
class spell_corla_evolution : public SpellScript
{
    PrepareSpellScript(spell_corla_evolution);

    bool Validate(SpellInfo const* /*spellInfo*/) override
    {
        return ValidateSpellInfo({ SPELL_TWILIGHT_EVOLUTION });
    }

    void HandleEvolve()
    {
        Unit* target = GetHitUnit();
        if (!target || target->GetAuraCount(GetSpellInfo()->Id) < GetSpellInfo()->StackAmount)
            return;

        InstanceScript* instance = target->GetInstanceScript();
        Creature* corla = instance ? instance->GetCreature(DATA_CORLA_HERALD_OF_TWILIGHT) : nullptr;
        if (!corla || !corla->IsAIEnabled)
            return;

        target->RemoveAurasDueToSpell(GetSpellInfo()->Id);
        corla->AI()->Talk(SAY_EVOLUTION_COMPLETE);

        if (Creature* zealot = target->ToCreature())
        {
            if (!zealot->IsAIEnabled)
                return;
            corla->AI()->Talk(SAY_ANNOUNCE_ZEALOT_EVOLVED);
            zealot->AI()->DoAction(ACTION_EVOLVE);
        }
        else if (target->IsPlayer())
            corla->CastSpell(target, SPELL_TWILIGHT_EVOLUTION, true);
    }

    void Register() override
    {
        AfterHit += SpellHitFn(spell_corla_evolution::HandleEvolve);
    }
};

// 76524 Grievous Whirl: the wound closes once its target is healed to full.
class spell_corla_grievous_whirl : public AuraScript
{
    PrepareAuraScript(spell_corla_grievous_whirl);

    void HandleProc(AuraEffect const* /*aurEff*/, ProcEventInfo& /*eventInfo*/)
    {
        if (GetTarget()->IsFullHealth())
            Remove();
    }

    void Register() override
    {
        OnEffectProc += AuraEffectProcFn(spell_corla_grievous_whirl::HandleProc, EFFECT_1, SPELL_AURA_PERIODIC_DAMAGE);
    }
};
}

void RegisterCorla()
{
    RegisterBlackrockCavernsCreatureAI(boss_corla_herald_of_twilight);
    RegisterBlackrockCavernsCreatureAI(npc_corla_twilight_zealot);
    RegisterSpellScript(spell_corla_nether_dragon_essence);
    RegisterSpellScript(spell_corla_nether_dragon_essence_visual);
    RegisterSpellScript(spell_corla_nether_beam);
    RegisterSpellScript(spell_corla_evolution);
    RegisterSpellScript(spell_corla_grievous_whirl);
}
}
