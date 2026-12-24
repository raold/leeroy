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
// Modified 2026-12: an AzerothCore port of the Cataclysm Preservation Project's boss_altairus.cpp.
// Left out: the heroic Twisters and the encounter frame (map 657 has only its normal mode here).
// Not CPP's: Lightning Blast only for a member who walked out of Safe Area (LightningBlastOnRemoval, decision 14); the
// Upwind/Downwind facings compared on the circle (Downwind, Q6), and Downwind handed out once after each cast, so a
// cast with every member downwind still reaches them; Upwind and Downwind leave every player in the instance's
// SetBossState.

#include "Boss.h"
#include "../CppCompat.h"
#include "Containers.h"
#include "CreatureScript.h"
#include "InstanceScript.h"
#include "ObjectAccessor.h"
#include "Player.h"
#include "ScriptedCreature.h"
#include "SpellAuraEffects.h"
#include "SpellAuras.h"
#include "SpellInfo.h"
#include "SpellScript.h"
#include "SpellScriptLoader.h"
#include "TemporarySummon.h"

#include <vector>

namespace Leeroy::VortexPinnacle
{
namespace
{
enum Spells : uint32
{
    // Altairus
    SPELL_CALL_THE_WIND = 88276,
    SPELL_CHILLING_BREATH = 88322,
    SPELL_LIGHTNING_BLAST = 88357,

    // Invisible Stalker
    SPELL_SAFE_AREA = 88350,
    SPELL_CALL_THE_WIND_CHANNEL = 88772,

    // Air Current
    SPELL_CALL_THE_WIND_AURA = 88244,
    SPELL_UPWIND_OF_ALTAIRUS = 88282,
    SPELL_DOWNWIND_OF_ALTAIRUS = 88286
};

enum Texts
{
    SAY_ANNOUNCE_CALL_THE_WIND = 0,
    SAY_ANNOUNCE_LIGHTNING_BLAST = 1
};

enum Events
{
    EVENT_CALL_THE_WIND = 1,
    EVENT_CHILLING_BREATH
};

enum Data
{
    DATA_AIR_CURRENT = 1
};

Position const InvisibleStalkerPos = { -1216.12f, 64.026f, 734.2573f };
}

struct boss_altairus : public VortexPinnacleBossAI
{
    explicit boss_altairus(Creature* creature) : VortexPinnacleBossAI(creature, DATA_ALTAIRUS) { }

    void JustEngagedWith(Unit* who) override
    {
        VortexPinnacleBossAI::JustEngagedWith(who);
        events.ScheduleEvent(EVENT_CALL_THE_WIND, 6s);
        events.ScheduleEvent(EVENT_CHILLING_BREATH, 10s, 14s);

        if (Creature* stalker = DoSummon(NPC_INVISIBLE_STALKER, InvisibleStalkerPos))
        {
            stalker->CastSpell(stalker, SPELL_SAFE_AREA, false);
            _invisibleStalkerGUID = stalker->GetGUID();
        }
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

    // Call the Wind picked a new Air Current: the old one calms, and the stalker turns to the new one and channels at
    // it.
    void SetGUID(ObjectGuid const& guid, int32 data) override
    {
        if (data != DATA_AIR_CURRENT)
            return;

        if (Creature* oldAirCurrent = ObjectAccessor::GetCreature(*me, _airCurrentGUID))
            oldAirCurrent->RemoveAllAuras();

        _airCurrentGUID = guid;

        if (Creature* stalker = ObjectAccessor::GetCreature(*me, _invisibleStalkerGUID))
        {
            stalker->m_Events.AddEventAtOffset([stalker, guid]()
            {
                if (Creature* airCurrent = ObjectAccessor::GetCreature(*stalker, guid))
                {
                    stalker->SetFacingToObject(airCurrent);
                    stalker->m_Events.AddEventAtOffset([stalker]()
                    {
                        stalker->CastSpell(stalker, SPELL_CALL_THE_WIND_CHANNEL, false);
                    }, 1s + 200ms);
                }
            }, 400ms);
        }
    }

    ObjectGuid GetGUID(int32 data) const override
    {
        return data == DATA_AIR_CURRENT ? _airCurrentGUID : ObjectGuid::Empty;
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
                case EVENT_CALL_THE_WIND:
                    DoCastAOE(SPELL_CALL_THE_WIND);
                    Talk(SAY_ANNOUNCE_CALL_THE_WIND);
                    events.Repeat(20s, 24s);
                    break;
                case EVENT_CHILLING_BREATH:
                    if (Unit* target = SelectTarget(SelectTargetMethod::Random, 0))
                        DoCast(target, SPELL_CHILLING_BREATH);
                    events.Repeat(10s, 14s);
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
    ObjectGuid _invisibleStalkerGUID;
    ObjectGuid _airCurrentGUID;
};

// 88276 - Call the Wind: one Air Current not already blowing starts to.
class spell_altairus_call_the_wind : public SpellScript
{
    PrepareSpellScript(spell_altairus_call_the_wind);

    bool Validate(SpellInfo const* /*spellInfo*/) override
    {
        return ValidateSpellInfo({ SPELL_CALL_THE_WIND_AURA });
    }

    void FilterTargets(std::list<WorldObject*>& targets)
    {
        if (targets.empty())
            return;

        targets.remove_if([](WorldObject const* target)
        {
            Unit const* unit = target->ToUnit();
            return !unit || unit->HasAura(SPELL_CALL_THE_WIND_AURA);
        });
        Acore::Containers::RandomResize(targets, 1);
    }

    void HandleDummy(SpellEffIndex /*effIndex*/)
    {
        Unit* target = GetHitUnit();
        if (!target)
            return;

        target->CastSpell(target, SPELL_CALL_THE_WIND_AURA, false);
        if (Creature* caster = GetCaster() ? GetCaster()->ToCreature() : nullptr)
            if (caster->IsAIEnabled)
                caster->AI()->SetGUID(target->GetGUID(), DATA_AIR_CURRENT);
    }

    void Register() override
    {
        OnObjectAreaTargetSelect += SpellObjectAreaTargetSelectFn(spell_altairus_call_the_wind::FilterTargets, EFFECT_0,
            TARGET_UNIT_SRC_AREA_ENTRY);
        OnEffectHitTarget += SpellEffectFn(spell_altairus_call_the_wind::HandleDummy, EFFECT_0, SPELL_EFFECT_DUMMY);
    }
};

// 88282 - Upwind of Altairus, cast by the blowing Air Current: a member facing with the wind is downwind instead.
class spell_altairus_upwind_of_altairus : public SpellScript
{
    PrepareSpellScript(spell_altairus_upwind_of_altairus);

    bool Validate(SpellInfo const* /*spellInfo*/) override
    {
        return ValidateSpellInfo({ SPELL_DOWNWIND_OF_ALTAIRUS, SPELL_UPWIND_OF_ALTAIRUS });
    }

    void FilterTargets(std::list<WorldObject*>& targets)
    {
        Unit* caster = GetCaster();
        if (!caster)
            return;

        targets.remove_if([&](WorldObject const* target)
        {
            if (!Downwind(caster->GetOrientation(), target->GetOrientation()))
                return false;

            _downwindTargetGUIDs.push_back(target->GetGUID());
            return true;
        });
    }

    void HandleDownwind()
    {
        Unit* caster = GetCaster();
        if (!caster)
            return;

        for (ObjectGuid const& guid : _downwindTargetGUIDs)
            if (Unit* target = ObjectAccessor::GetUnit(*caster, guid))
            {
                target->RemoveAurasDueToSpell(SPELL_UPWIND_OF_ALTAIRUS);
                target->CastSpell(target, SPELL_DOWNWIND_OF_ALTAIRUS, true);
            }
    }

    void Register() override
    {
        OnObjectAreaTargetSelect += SpellObjectAreaTargetSelectFn(spell_altairus_upwind_of_altairus::FilterTargets,
            EFFECT_0, TARGET_UNIT_SRC_AREA_ENTRY);
        AfterCast += SpellCastFn(spell_altairus_upwind_of_altairus::HandleDownwind);
    }

    std::vector<ObjectGuid> _downwindTargetGUIDs;
};

class spell_altairus_upwind_of_altairus_aura : public AuraScript
{
    PrepareAuraScript(spell_altairus_upwind_of_altairus_aura);

    void ClearDownwindOfAltairus(AuraEffect const* /*aurEff*/, AuraEffectHandleModes /*mode*/)
    {
        GetTarget()->RemoveAurasDueToSpell(SPELL_DOWNWIND_OF_ALTAIRUS);
    }

    void Register() override
    {
        AfterEffectApply += AuraEffectApplyFn(spell_altairus_upwind_of_altairus_aura::ClearDownwindOfAltairus, EFFECT_0,
            SPELL_AURA_MELEE_SLOW, AURA_EFFECT_HANDLE_REAL);
    }
};

// 88772 - Call the Wind: the stalker channels at the Air Current Altairus picked.
class spell_altairus_call_the_wind_channel : public SpellScript
{
    PrepareSpellScript(spell_altairus_call_the_wind_channel);

    void SetTarget(WorldObject*& target)
    {
        if (InstanceScript* instance = GetCaster()->GetInstanceScript())
            if (Creature* altairus = instance->GetCreature(DATA_ALTAIRUS))
                if (altairus->IsAIEnabled)
                    if (Creature* airCurrent = ObjectAccessor::GetCreature(*GetCaster(),
                            altairus->AI()->GetGUID(DATA_AIR_CURRENT)))
                        target = airCurrent;
    }

    void Register() override
    {
        OnObjectTargetSelect += SpellObjectTargetSelectFn(spell_altairus_call_the_wind_channel::SetTarget, EFFECT_0,
            TARGET_UNIT_NEARBY_ENTRY);
    }
};

// 88322 - Chilling Breath: the breath itself is the effect's value.
class spell_altairus_chilling_breath : public SpellScript
{
    PrepareSpellScript(spell_altairus_chilling_breath);

    void HandleScript(SpellEffIndex /*effIndex*/)
    {
        if (Unit* target = GetHitUnit())
            GetCaster()->CastSpell(target, uint32(GetEffectValue()), false);
    }

    void Register() override
    {
        OnEffectHitTarget += SpellEffectFn(spell_altairus_chilling_breath::HandleScript, EFFECT_0,
            SPELL_EFFECT_SCRIPT_EFFECT);
    }
};

// 88350 - Safe Area, the stalker's aura on whoever stands near it: walking out of it earns Lightning Blast, and nothing
// else that ends it does (decision 14).
class spell_altairus_safe_area : public AuraScript
{
    PrepareAuraScript(spell_altairus_safe_area);

    bool Validate(SpellInfo const* /*spellInfo*/) override
    {
        return ValidateSpellInfo({ SPELL_LIGHTNING_BLAST });
    }

    void HandleLightningBlast(AuraEffect const* aurEff, AuraEffectHandleModes /*mode*/)
    {
        Unit* target = GetTarget();
        VortexPinnacleInstance* instance = InstanceOf(target);
        Creature* altairus = instance ? instance->GetCreature(DATA_ALTAIRUS) : nullptr;
        if (!altairus)
            return;

        Unit* stalker = GetCaster();
        float const radius = GetSpellInfo()->Effects[aurEff->GetEffIndex()].CalcRadius(stalker);
        BlastRead read;
        // The enemy aura's own measure (GridNotifiers.h:1132): from the stalker, its size out, the member's counted.
        read.targetWithinSafeArea = stalker && stalker->IsWithinDistInMap(target, radius, true, false, true);
        read.removeModeDefault = GetTargetApplication()->GetRemoveMode() == AURA_REMOVE_BY_DEFAULT;
        read.altairusInCombat = altairus->IsAlive() && altairus->IsInCombat();
        read.altairusEvading = altairus->IsInEvadeMode();
        read.stalkerAlive = stalker && stalker->IsAlive();
        read.targetAlive = target->IsAlive();
        Player const* player = target->ToPlayer();
        read.targetTeleporting = player && player->IsBeingTeleported();
        read.msSinceCaught = instance->MsSinceCaught(target->GetGUID());
        if (!LightningBlastOnRemoval(read))
            return;

        altairus->AI()->Talk(SAY_ANNOUNCE_LIGHTNING_BLAST, target);
        altairus->CastSpell(target, SPELL_LIGHTNING_BLAST, true);
    }

    void Register() override
    {
        AfterEffectRemove += AuraEffectRemoveFn(spell_altairus_safe_area::HandleLightningBlast, EFFECT_0,
            SPELL_AURA_DUMMY, AURA_EFFECT_HANDLE_REAL);
    }
};

void RegisterAltairus()
{
    RegisterVortexPinnacleCreatureAI(boss_altairus);
    RegisterSpellScript(spell_altairus_call_the_wind);
    RegisterSpellAndAuraScriptPair(spell_altairus_upwind_of_altairus, spell_altairus_upwind_of_altairus_aura);
    RegisterSpellScript(spell_altairus_call_the_wind_channel);
    RegisterSpellScript(spell_altairus_chilling_breath);
    RegisterSpellScript(spell_altairus_safe_area);
}
}
