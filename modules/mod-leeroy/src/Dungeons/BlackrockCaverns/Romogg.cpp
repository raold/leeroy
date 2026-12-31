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
// Modified 2026-12: an AzerothCore port of the Cataclysm Preservation Project's boss_romogg_bonecrusher.cpp.
// Left out: the heroic achievement.

#include "Boss.h"
#include "CreatureScript.h"
#include "LeeroyBrcPolicy.h"
#include "Map.h"
#include "PassiveAI.h"
#include "SpellInfo.h"
#include "SpellScript.h"
#include "SpellScriptLoader.h"

#include <cmath>

namespace Leeroy::Brc
{
namespace
{
enum RomoggTexts
{
    SAY_AGGRO = 0,
    SAY_SLAY = 1,
    SAY_CHAINS_OF_WOE = 2,
    SAY_DEATH = 3,
    SAY_EMOTE_CALL_FOR_HELP = 4,
    SAY_ANNOUNCE_SKULLCRACKER = 5
};

enum RomoggSpells
{
    SPELL_CALL_FOR_HELP = 82137,
    SPELL_CHAINS_OF_WOE = 75539,
    SPELL_QUAKE = 75272,
    SPELL_THE_SKULLCRACKER = 75543,
    SPELL_WOUNDING_STRIKE = 75571,

    SPELL_CHAINS_OF_WOE_TELEPORT = 75437,
    SPELL_CHAINS_OF_WOE_CHANNELED = 75441, // on the chain itself; each second it roots the players in reach:
    SPELL_CHAINS_OF_WOE_ROOT = 82192       // what the instance takes off them when the fight ends
};

enum RomoggEvents
{
    EVENT_CHAINS_OF_WOE = 1,
    EVENT_QUAKE,
    EVENT_SKULLCRACKER,
    EVENT_WOUNDING_STRIKE
};

struct boss_romogg_bonecrusher : public CavernsBossAI
{
    explicit boss_romogg_bonecrusher(Creature* creature) : CavernsBossAI(creature, DATA_ROMOGG_BONECRUSHER) { }

    void Reset() override
    {
        CavernsBossAI::Reset();
        me->SetReactState(REACT_AGGRESSIVE); // a wipe can come while he waits for his chains
        instance->SetData(DATA_RAZ_LAST_AREA_INDEX, RAZ_AREA_INDEX_ROMOGG);
    }

    void JustEngagedWith(Unit* who) override
    {
        CavernsBossAI::JustEngagedWith(who);
        Talk(SAY_AGGRO);
        Talk(SAY_EMOTE_CALL_FOR_HELP);
        DoCastSelf(SPELL_CALL_FOR_HELP);

        events.ScheduleEvent(EVENT_CHAINS_OF_WOE, 30s);
        events.ScheduleEvent(EVENT_WOUNDING_STRIKE, 16s);
        events.ScheduleEvent(EVENT_QUAKE, 24s);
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

    // The instance also hands him what his Quake raises, which the players it hits summon.
    void JustSummoned(Creature* summon) override
    {
        summons.Summon(summon);

        if (summon->GetEntry() == NPC_ANGERED_EARTH)
        {
            summon->SetCorpseDelay(5);
            Cpp::FightAfter(summon, 500ms);
        }
    }

    void ExecuteEvent(uint32 eventId) override
    {
        switch (eventId)
        {
            case EVENT_CHAINS_OF_WOE:
                Talk(SAY_CHAINS_OF_WOE);
                me->AttackStop();
                me->SetReactState(REACT_PASSIVE);
                DoCastSelf(SPELL_CHAINS_OF_WOE);
                events.ScheduleEvent(EVENT_SKULLCRACKER, 3s);
                events.Repeat(35s);
                break;
            case EVENT_SKULLCRACKER:
                Talk(SAY_ANNOUNCE_SKULLCRACKER);
                DoCastSelf(SPELL_THE_SKULLCRACKER);
                me->SetReactState(REACT_AGGRESSIVE);
                break;
            case EVENT_QUAKE:
                DoCastSelf(SPELL_QUAKE);
                events.Repeat(24s);
                break;
            case EVENT_WOUNDING_STRIKE:
                DoCastVictim(SPELL_WOUNDING_STRIKE);
                events.Repeat(13s, 14s);
                break;
            default:
                break;
        }
    }
};

// Pulls everyone to it and holds them there for the Skullcracker, until it is killed.
struct npc_romogg_chains_of_woe : public NullCreatureAI
{
    using NullCreatureAI::NullCreatureAI;

    void IsSummonedBy(WorldObject* /*summoner*/) override
    {
        DoCastSelf(SPELL_CHAINS_OF_WOE_TELEPORT);
        DoCastSelf(SPELL_CHAINS_OF_WOE_CHANNELED);
    }
};

// 75272 Quake: each player it hits raises a tremor at their feet.
class spell_romogg_quake : public SpellScript
{
    PrepareSpellScript(spell_romogg_quake);

    void HandleScriptEffect(SpellEffIndex effIndex)
    {
        GetHitUnit()->CastSpell(GetHitUnit(), GetSpellInfo()->Effects[effIndex].BasePoints, true);
    }

    void Register() override
    {
        OnEffectHitTarget += SpellEffectFn(spell_romogg_quake::HandleScriptEffect, EFFECT_1, SPELL_EFFECT_SCRIPT_EFFECT);
    }
};

// 75539 Chains of Woe
class spell_romogg_chains_of_woe : public SpellScript
{
    PrepareSpellScript(spell_romogg_chains_of_woe);

    void SetDest(SpellDestination& dest)
    {
        dest.RelocateOffset({ 0.0f, 0.0f, 1.6f, 0.0f });
    }

    void Register() override
    {
        OnDestinationTargetSelect += SpellDestinationTargetSelectFn(spell_romogg_chains_of_woe::SetDest, EFFECT_0,
            TARGET_DEST_CASTER_FRONT);
    }
};

// 75437 Chains of Woe
class spell_romogg_chains_of_woe_teleport : public SpellScript
{
    PrepareSpellScript(spell_romogg_chains_of_woe_teleport);

    void HandleScriptEffect(SpellEffIndex effIndex)
    {
        if (Unit* caster = GetCaster())
            GetHitUnit()->CastSpell(caster, GetSpellInfo()->Effects[effIndex].BasePoints, true);
    }

    void Register() override
    {
        OnEffectHitTarget += SpellEffectFn(spell_romogg_chains_of_woe_teleport::HandleScriptEffect, EFFECT_0,
            SPELL_EFFECT_SCRIPT_EFFECT);
    }
};

// 75464 Chains of Woe: the player lands three yards nearer to where they came from, on the floor Rom'ogg stands on
// (ChainLanding). Their own height says nothing about it: they may have been under it.
class spell_romogg_chains_of_woe_teleport_dest : public SpellScript
{
    PrepareSpellScript(spell_romogg_chains_of_woe_teleport_dest);

    void SetDest(SpellDestination& dest)
    {
        constexpr float Nearer = 3.0f;

        Unit* player = GetCaster();
        Unit* romogg = GetExplTargetUnit();
        if (!romogg)
            return;
        Position pos = dest._position;
        float const angle = pos.GetAngle(player);
        pos.m_positionX += std::cos(angle) * Nearer;
        pos.m_positionY += std::sin(angle) * Nearer;

        float const floor = player->GetMap()->GetHeight(player->GetPhaseMask(), pos.m_positionX, pos.m_positionY,
            romogg->GetPositionZ() + 5.0f);
        Spot const landing = ChainLanding({ romogg->GetPositionX(), romogg->GetPositionY(), romogg->GetPositionZ() },
            { pos.m_positionX, pos.m_positionY }, floor);
        pos.Relocate(landing.x, landing.y, landing.z);
        dest.Relocate(pos);
    }

    void Register() override
    {
        OnDestinationTargetSelect += SpellDestinationTargetSelectFn(spell_romogg_chains_of_woe_teleport_dest::SetDest,
            EFFECT_0, TARGET_DEST_TARGET_RADIUS);
    }
};

// 82189 Chains of Woe
class spell_romogg_chains_of_woe_root : public SpellScript
{
    PrepareSpellScript(spell_romogg_chains_of_woe_root);

    void HandleScriptEffect(SpellEffIndex effIndex)
    {
        GetHitUnit()->CastSpell(GetHitUnit(), GetSpellInfo()->Effects[effIndex].BasePoints, true);
    }

    void Register() override
    {
        OnEffectHitTarget += SpellEffectFn(spell_romogg_chains_of_woe_root::HandleScriptEffect, EFFECT_0,
            SPELL_EFFECT_SCRIPT_EFFECT);
    }
};

// 82137 Call For Help
class spell_romogg_call_for_help : public SpellScript
{
    PrepareSpellScript(spell_romogg_call_for_help);

    void HandleScriptEffect(SpellEffIndex /*effIndex*/)
    {
        if (Creature* creature = GetHitCreature())
            if (creature->IsAIEnabled)
                creature->AI()->DoZoneInCombat();
    }

    void Register() override
    {
        OnEffectHitTarget += SpellEffectFn(spell_romogg_call_for_help::HandleScriptEffect, EFFECT_0,
            SPELL_EFFECT_SCRIPT_EFFECT);
    }
};
}

void RegisterRomogg()
{
    RegisterBlackrockCavernsCreatureAI(boss_romogg_bonecrusher);
    RegisterBlackrockCavernsCreatureAI(npc_romogg_chains_of_woe);
    RegisterSpellScript(spell_romogg_quake);
    RegisterSpellScript(spell_romogg_chains_of_woe);
    RegisterSpellScript(spell_romogg_chains_of_woe_teleport);
    RegisterSpellScript(spell_romogg_chains_of_woe_teleport_dest);
    RegisterSpellScript(spell_romogg_chains_of_woe_root);
    RegisterSpellScript(spell_romogg_call_for_help);
}
}
