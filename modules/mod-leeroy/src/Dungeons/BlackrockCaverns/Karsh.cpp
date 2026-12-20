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
// Modified 2026-12: an AzerothCore port of the Cataclysm Preservation Project's boss_karsh_steelbender.cpp.
// Left out: the heroic achievement.
// Not CPP's: when his armour cools he throws Burning Metal at whoever he fights. CPP's lava spouts (88538) need a spell
// that 3.3.5a's client can't show.

#include "Boss.h"
#include "CreatureScript.h"
#include "Map.h"
#include "SpellAuraEffects.h"
#include "SpellInfo.h"
#include "SpellMgr.h"
#include "SpellScript.h"
#include "SpellScriptLoader.h"

namespace Leeroy::Brc
{
namespace
{
enum KarshTexts
{
    SAY_AGGRO = 0,
    SAY_SLAY = 1,
    SAY_SUPERHEATED_QUICKSILVER_ARMOR = 2,
    SAY_DEATH = 3,
    SAY_ANNOUNCE_SUPERHEATED_QUICKSILVER_ARMOR = 4
};

enum KarshSpells
{
    SPELL_QUICKSILVER_ARMOR = 75854,
    SPELL_QUICKSILVER_ARMOR_DAMAGE_REDUCTION = 75842,
    SPELL_SUPERHEATED_QUICKSILVER_ARMOR_PROC_AURA = 76015,
    SPELL_SUPERHEATED_QUICKSILVER_ARMOR = 75846,
    SPELL_HEAT_WAVE = 75851,
    SPELL_CLEAVE = 15284,
    SPELL_BURNING_METAL = 76002,
    SPELL_BOUND_FLAMES = 93499, // heroic
    SPELL_TRANSFORM = 93750
};

enum KarshEvents
{
    EVENT_CLEAVE = 1
};

enum KarshActions
{
    ACTION_ANNOUNCE_SUPERHEATED_QUICKSILVER_ARMOR = 0
};

// The lava in the middle of his forge, and how far from its middle it still heats his armour.
constexpr float LavaX = 237.2951f;
constexpr float LavaY = 784.7761f;
constexpr float LavaRadius = 5.0f;

struct boss_karsh_steelbender : public CavernsBossAI
{
    explicit boss_karsh_steelbender(Creature* creature) : CavernsBossAI(creature, DATA_KARSH_STEELBENDER) { }

    void Reset() override
    {
        CavernsBossAI::Reset();
        DoCastSelf(SPELL_QUICKSILVER_ARMOR, true);
        DoCastSelf(SPELL_QUICKSILVER_ARMOR_DAMAGE_REDUCTION, true);
        DoCastSelf(SPELL_SUPERHEATED_QUICKSILVER_ARMOR_PROC_AURA, true);
    }

    void JustEngagedWith(Unit* who) override
    {
        CavernsBossAI::JustEngagedWith(who);
        Talk(SAY_AGGRO);
        events.ScheduleEvent(EVENT_CLEAVE, 10s, 12s);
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

    // The instance hands him his Bound Flames.
    void JustSummoned(Creature* summon) override
    {
        summons.Summon(summon);

        if (summon->GetEntry() == NPC_BOUND_FLAMES)
        {
            summon->SetCorpseDelay(6);
            Cpp::FightAfter(summon, 2s);
        }
    }

    void DoAction(int32 action) override
    {
        if (action == ACTION_ANNOUNCE_SUPERHEATED_QUICKSILVER_ARMOR)
        {
            Talk(SAY_SUPERHEATED_QUICKSILVER_ARMOR);
            Talk(SAY_ANNOUNCE_SUPERHEATED_QUICKSILVER_ARMOR);
        }
    }

    void ExecuteEvent(uint32 eventId) override
    {
        if (eventId == EVENT_CLEAVE)
        {
            DoCastVictim(SPELL_CLEAVE);
            events.Repeat(10s, 12s);
        }
    }
};

// A spell that hits harder for each stack of the hot armour.
void CastPerStack(Unit* karsh, Unit* target, uint32 spellId, CastSpellExtraArgs args)
{
    SpellInfo const* spell = sSpellMgr->GetSpellInfo(spellId);
    int32 const stacks = int32(karsh->GetAuraCount(SPELL_SUPERHEATED_QUICKSILVER_ARMOR));
    if (!spell || !target || !stacks)
        return;

    karsh->CastSpell(target, spellId, args.AddSpellBP0(spell->Effects[EFFECT_0].CalcValue() * stacks));
}

// 75854 Quicksilver Armor: every second he stands in the lava heats his armour by one stack.
class spell_karsh_quicksilver_armor : public AuraScript
{
    PrepareAuraScript(spell_karsh_quicksilver_armor);

    bool Validate(SpellInfo const* /*spellInfo*/) override
    {
        return ValidateSpellInfo({ SPELL_SUPERHEATED_QUICKSILVER_ARMOR, SPELL_TRANSFORM });
    }

    void HandlePeriodic(AuraEffect const* /*aurEff*/)
    {
        Unit* karsh = GetTarget();
        if (karsh->GetExactDist2d(LavaX, LavaY) > LavaRadius)
            return;

        karsh->RemoveAurasDueToSpell(SPELL_QUICKSILVER_ARMOR_DAMAGE_REDUCTION);
        if (!karsh->HasAura(SPELL_TRANSFORM))
            karsh->CastSpell(karsh, SPELL_TRANSFORM, true);
        karsh->CastSpell(karsh, SPELL_SUPERHEATED_QUICKSILVER_ARMOR, true);
    }

    void Register() override
    {
        OnEffectPeriodic += AuraEffectPeriodicFn(spell_karsh_quicksilver_armor::HandlePeriodic, EFFECT_0,
            SPELL_AURA_PERIODIC_DUMMY);
    }
};

// 75846 Superheated Quicksilver Armor: each stack sends out a Heat Wave.
class spell_karsh_superheated_quicksilver_armor : public SpellScript
{
    PrepareSpellScript(spell_karsh_superheated_quicksilver_armor);

    bool Validate(SpellInfo const* /*spellInfo*/) override
    {
        return ValidateSpellInfo({ SPELL_HEAT_WAVE });
    }

    void HandleHeatWave()
    {
        if (Unit* karsh = GetHitUnit())
            CastPerStack(karsh, karsh, SPELL_HEAT_WAVE, true);
    }

    void Register() override
    {
        AfterHit += SpellHitFn(spell_karsh_superheated_quicksilver_armor::HandleHeatWave);
    }
};

class spell_karsh_superheated_quicksilver_armor_aura : public AuraScript
{
    PrepareAuraScript(spell_karsh_superheated_quicksilver_armor_aura);

    bool Validate(SpellInfo const* /*spellInfo*/) override
    {
        return ValidateSpellInfo({ SPELL_QUICKSILVER_ARMOR_DAMAGE_REDUCTION, SPELL_TRANSFORM, SPELL_BURNING_METAL });
    }

    void AfterApply(AuraEffect const* /*aurEff*/, AuraEffectHandleModes /*mode*/)
    {
        if (Creature* karsh = GetTarget()->ToCreature())
            if (karsh->IsAIEnabled)
                karsh->AI()->DoAction(ACTION_ANNOUNCE_SUPERHEATED_QUICKSILVER_ARMOR);
    }

    void AfterRemove(AuraEffect const* /*aurEff*/, AuraEffectHandleModes /*mode*/)
    {
        Unit* karsh = GetTarget();
        karsh->RemoveAurasDueToSpell(SPELL_TRANSFORM);

        // It cools when it runs out or is dispelled; not at his death, nor as he leaves the fight.
        AuraRemoveMode const how = GetTargetApplication()->GetRemoveMode();
        if (!karsh->IsAlive() || (how != AURA_REMOVE_BY_EXPIRE && how != AURA_REMOVE_BY_ENEMY_SPELL))
            return;

        karsh->CastSpell(karsh, SPELL_QUICKSILVER_ARMOR_DAMAGE_REDUCTION, true);
        if (Unit* victim = karsh->GetVictim())
            karsh->CastSpell(victim, SPELL_BURNING_METAL, true);

        if (karsh->GetMap()->IsHeroic())
            karsh->CastSpell(karsh, SPELL_BOUND_FLAMES, true);
    }

    void Register() override
    {
        AfterEffectApply += AuraEffectApplyFn(spell_karsh_superheated_quicksilver_armor_aura::AfterApply, EFFECT_1,
            SPELL_AURA_MOD_DAMAGE_PERCENT_TAKEN, AURA_EFFECT_HANDLE_REAL);
        AfterEffectRemove += AuraEffectRemoveFn(spell_karsh_superheated_quicksilver_armor_aura::AfterRemove, EFFECT_1,
            SPELL_AURA_MOD_DAMAGE_PERCENT_TAKEN, AURA_EFFECT_HANDLE_REAL);
    }
};

// 76015 Superheated Quicksilver Armor: while it is hot, his blows splash Burning Metal.
class spell_karsh_superheated_quicksilver_armor_proc : public AuraScript
{
    PrepareAuraScript(spell_karsh_superheated_quicksilver_armor_proc);

    bool Validate(SpellInfo const* /*spellInfo*/) override
    {
        return ValidateSpellInfo({ SPELL_SUPERHEATED_QUICKSILVER_ARMOR });
    }

    bool CheckProc(ProcEventInfo& /*eventInfo*/)
    {
        return GetTarget()->HasAura(SPELL_SUPERHEATED_QUICKSILVER_ARMOR);
    }

    void HandleProc(AuraEffect const* aurEff, ProcEventInfo& eventInfo)
    {
        PreventDefaultAction();
        CastPerStack(GetTarget(), eventInfo.GetProcTarget(), GetSpellInfo()->Effects[aurEff->GetEffIndex()].TriggerSpell,
            aurEff);
    }

    void Register() override
    {
        DoCheckProc += AuraCheckProcFn(spell_karsh_superheated_quicksilver_armor_proc::CheckProc);
        OnEffectProc += AuraEffectProcFn(spell_karsh_superheated_quicksilver_armor_proc::HandleProc, EFFECT_0,
            SPELL_AURA_PROC_TRIGGER_SPELL);
    }
};
}

void RegisterKarsh()
{
    RegisterBlackrockCavernsCreatureAI(boss_karsh_steelbender);
    RegisterSpellScript(spell_karsh_quicksilver_armor);
    RegisterSpellAndAuraScriptPair(spell_karsh_superheated_quicksilver_armor,
        spell_karsh_superheated_quicksilver_armor_aura);
    RegisterSpellScript(spell_karsh_superheated_quicksilver_armor_proc);
}
}
