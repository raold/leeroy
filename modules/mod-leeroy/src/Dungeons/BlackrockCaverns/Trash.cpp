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
// Modified 2026-12: an AzerothCore port of the Cataclysm Preservation Project's blackrock_caverns.cpp.
// Left out: the quest area triggers, the shortcut portals and the phase update (spell 89457).

#include "AreaTriggerScript.h"
#include "BlackrockCaverns.h"
#include "CreatureScript.h"
#include "../CppCompat.h"
#include "InstanceScript.h"
#include "LeeroyBrcPolicy.h"
#include "Map.h"
#include "MoveSpline.h"
#include "Player.h"
#include "ScriptedCreature.h"
#include "ScriptedEscortAI.h"
#include "SpellAuraEffects.h"
#include "SpellInfo.h"
#include "SpellScript.h"
#include "SpellScriptLoader.h"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <list>

namespace Leeroy::Brc
{
namespace
{
// One timer list for both states, emptied at each change: Idle() fills it out of combat, Fight() in combat.
struct TrashAI : public ScriptedAI
{
    using ScriptedAI::ScriptedAI;

    void Reset() override
    {
        events.Reset();
        Idle();
    }

    void JustEngagedWith(Unit* /*who*/) override
    {
        // The 4.3.4 channels end on entering combat. 3.3.5a has no such interrupt flag, and a channelling creature
        // neither moves nor swings.
        me->InterruptNonMeleeSpells(false);
        events.Reset();
        Fight();
    }

    void UpdateAI(uint32 diff) override
    {
        bool const fighting = UpdateVictim();
        if (!fighting && (me->IsEngaged() || me->IsInEvadeMode()))
            return;

        events.Update(diff);
        if (me->HasUnitState(UNIT_STATE_CASTING))
            return;

        while (uint32 const eventId = events.ExecuteEvent())
        {
            OnTimer(eventId);
            if (me->HasUnitState(UNIT_STATE_CASTING))
                return;
        }

        if (fighting)
            DoMeleeAttackIfReady();
    }

protected:
    virtual void Idle() { }
    virtual void Fight() = 0;
    virtual void OnTimer(uint32 eventId) = 0;

    // A spell with a minimum range: at anyone in its band, or again shortly when nobody is.
    void ThrowAt(uint32 spellId, float minRange, float maxRange, Milliseconds least, Milliseconds most)
    {
        if (Unit* target = SelectTarget(SelectTargetMethod::Random, 0, RangeSelector(me, maxRange, true, true, minRange)))
        {
            DoCast(target, spellId);
            events.Repeat(least, most);
        }
        else
            events.Repeat(3s);
    }
};

/*##### Fire Cyclone #####*/

enum FireCyclone
{
    SPELL_FIRE_CYCLONE_AURA = 74851,

    EVENT_FIRE_CYCLONE_AURA = 1
};

struct npc_fire_cyclone : public ScriptedAI
{
    using ScriptedAI::ScriptedAI;

    void Reset() override
    {
        events.Reset();
        events.ScheduleEvent(EVENT_FIRE_CYCLONE_AURA, 100ms);
    }

    void UpdateAI(uint32 diff) override
    {
        events.Update(diff);
        if (events.ExecuteEvent() == EVENT_FIRE_CYCLONE_AURA)
        {
            if (!me->HasAura(SPELL_FIRE_CYCLONE_AURA))
                DoCastSelf(SPELL_FIRE_CYCLONE_AURA, true);
            events.ScheduleEvent(EVENT_FIRE_CYCLONE_AURA, 4s);
        }
    }
};

/*##### Twilight Flame Caller #####*/

enum TwilightFlameCaller
{
    SPELL_FIRE_CHANNELING_1 = 74911,
    SPELL_FIRE_CHANNELING_2 = 74912,
    SPELL_BLAST_WAVE = 76473,
    SPELL_CALL_FLAMES = 76325,

    EVENT_CHANNEL = 1,
    EVENT_BLAST_WAVE,
    EVENT_CALL_FLAMES
};

// The two callers at the entrance hall's pits, each with three cyclones; the others patrol.
struct FlameCallerPost
{
    float x;
    float y;
    uint32 channel;
    Position cyclones[3];
};

FlameCallerPost const FlameCallerPosts[] =
{
    { 172.762f, 1086.17f, SPELL_FIRE_CHANNELING_1,
        { { 162.5990f, 1085.321f, 201.1190f, 0.0f }, { 170.5469f, 1063.403f, 201.1409f, 0.0f }, { 191.2326f, 1100.160f, 201.1071f, 0.0f } } },
    { 247.519f, 1081.44f, SPELL_FIRE_CHANNELING_2,
        { { 228.0816f, 1106.000f, 201.1292f, 0.0f }, { 252.8351f, 1095.127f, 201.1436f, 0.0f }, { 253.6476f, 1070.226f, 201.1344f, 0.0f } } }
};

struct npc_twilight_flame_caller : public TrashAI
{
    explicit npc_twilight_flame_caller(Creature* creature) : TrashAI(creature), _summons(creature) { }

    void Idle() override
    {
        // Where it spawned, not where it stands: it also resets where it evades.
        float x, y, z;
        me->GetRespawnPosition(x, y, z);
        _post = nullptr;
        for (FlameCallerPost const& post : FlameCallerPosts)
            if (std::abs(post.x - x) < 1.0f && std::abs(post.y - y) < 1.0f)
                _post = &post;

        // A caller whose grid unloaded alone left its cyclones at the post. Those go first, then its own.
        if (_post)
        {
            std::list<Creature*> cyclones;
            me->GetCreatureListWithEntryInGrid(cyclones, NPC_FIRE_CYCLONE, 100.0f);
            for (Creature* cyclone : cyclones)
                if (std::find(_summons.begin(), _summons.end(), cyclone->GetGUID()) == _summons.end() &&
                    CycloneOfPost({ cyclone->GetPositionX(), cyclone->GetPositionY() }, { _post->x, _post->y }))
                    cyclone->DespawnOrUnsummon();
        }
        _summons.DespawnAll();

        if (!_post)
            return;

        for (Position const& cyclone : _post->cyclones)
            me->SummonCreature(NPC_FIRE_CYCLONE, cyclone, TEMPSUMMON_CORPSE_DESPAWN);
        events.ScheduleEvent(EVENT_CHANNEL, 100ms);
    }

    void Fight() override
    {
        events.ScheduleEvent(EVENT_BLAST_WAVE, 8s, 10s);
        events.ScheduleEvent(EVENT_CALL_FLAMES, 10s, 14s);
    }

    void JustSummoned(Creature* summon) override
    {
        _summons.Summon(summon);
    }

    void SummonedCreatureDespawn(Creature* summon) override
    {
        _summons.Despawn(summon);
    }

    void JustDied(Unit* /*killer*/) override
    {
        _summons.DespawnAll();
    }

    void OnTimer(uint32 eventId) override
    {
        switch (eventId)
        {
            case EVENT_CHANNEL:
                if (_post)
                    DoCastSelf(_post->channel);
                events.Repeat(12s);
                break;
            case EVENT_BLAST_WAVE:
                DoCastSelf(SPELL_BLAST_WAVE);
                events.Repeat(16s, 20s);
                break;
            case EVENT_CALL_FLAMES:
                DoCastSelf(SPELL_CALL_FLAMES);
                events.Repeat(12s, 15s);
                break;
            default:
                break;
        }
    }

private:
    FlameCallerPost const* _post = nullptr;
    SummonList _summons;
};

/*##### Twilight Torturer and Twilight Sadist #####*/

enum Tormentors
{
    SPELL_INFLICT_PAIN = 75590,         // on a prisoner, for show
    SPELL_RED_HOT_POKER = 76478,
    SPELL_SHACKLES = 76484,
    SPELL_WILD_BEATDOWN = 76487,

    SPELL_INFLICT_PAIN_PLAYER = 76497,
    SPELL_HEART_SEEKER_BLADE = 76502,   // 5 to 15 yards
    SPELL_SHORT_THROW = 76572,          // 5 to 10 yards
    SPELL_SINISTER_STRIKE = 76500,

    EVENT_INFLICT_PAIN = 1,
    EVENT_RED_HOT_POKER,
    EVENT_SHACKLES,
    EVENT_WILD_BEATDOWN,
    EVENT_INFLICT_PAIN_PLAYER,
    EVENT_HEART_SEEKER_BLADE,
    EVENT_SHORT_THROW,
    EVENT_SINISTER_STRIKE
};

// Both torment the prisoners beside them until somebody interrupts; the patrols have none beside them.
struct TormentorAI : public TrashAI
{
    using TrashAI::TrashAI;

    void Idle() override
    {
        if (!me->GetWaypointPath())
            events.ScheduleEvent(EVENT_INFLICT_PAIN, 6s, 18s);
    }

    void OnTimer(uint32 eventId) override
    {
        if (eventId == EVENT_INFLICT_PAIN)
        {
            DoCastSelf(SPELL_INFLICT_PAIN);
            events.Repeat(25s, 32s);
        }
    }
};

struct npc_twilight_torturer : public TormentorAI
{
    using TormentorAI::TormentorAI;

    void Fight() override
    {
        events.ScheduleEvent(EVENT_RED_HOT_POKER, 9s);
        events.ScheduleEvent(EVENT_SHACKLES, 13s);
        events.ScheduleEvent(EVENT_WILD_BEATDOWN, 17s);
    }

    void OnTimer(uint32 eventId) override
    {
        switch (eventId)
        {
            case EVENT_RED_HOT_POKER:
                DoCastVictim(SPELL_RED_HOT_POKER);
                events.Repeat(16s, 20s);
                break;
            case EVENT_SHACKLES:
                // A stun that damage breaks: wasted on the one it is hitting.
                if (Unit* target = SelectTarget(SelectTargetMethod::Random, 0, 40.0f, true, false))
                    DoCast(target, SPELL_SHACKLES);
                events.Repeat(12s, 15s);
                break;
            case EVENT_WILD_BEATDOWN:
                DoCastSelf(SPELL_WILD_BEATDOWN);
                events.Repeat(12s, 15s);
                break;
            default:
                TormentorAI::OnTimer(eventId);
                break;
        }
    }
};

// CPP schedules the Sadist's own spells but handles the Torturer's events, so none of them is ever cast there.
struct npc_twilight_sadist : public TormentorAI
{
    using TormentorAI::TormentorAI;

    void Fight() override
    {
        events.ScheduleEvent(EVENT_INFLICT_PAIN_PLAYER, 9s);
        events.ScheduleEvent(EVENT_HEART_SEEKER_BLADE, 13s);
        events.ScheduleEvent(EVENT_SHORT_THROW, 17s);
        events.ScheduleEvent(EVENT_SINISTER_STRIKE, 17s);
    }

    void OnTimer(uint32 eventId) override
    {
        switch (eventId)
        {
            case EVENT_INFLICT_PAIN_PLAYER:
                DoCastVictim(SPELL_INFLICT_PAIN_PLAYER);
                events.Repeat(25s, 32s);
                break;
            case EVENT_HEART_SEEKER_BLADE:
                ThrowAt(SPELL_HEART_SEEKER_BLADE, 5.0f, 15.0f, 16s, 20s);
                break;
            case EVENT_SHORT_THROW:
                ThrowAt(SPELL_SHORT_THROW, 5.0f, 10.0f, 12s, 15s);
                break;
            case EVENT_SINISTER_STRIKE:
                DoCastVictim(SPELL_SINISTER_STRIKE);
                events.Repeat(12s, 15s);
                break;
            default:
                TormentorAI::OnTimer(eventId);
                break;
        }
    }
};

/*##### Mad Prisoner and Crazed Mage #####*/

enum MadPrisoner
{
    SPELL_HEAD_CRACK = 77568,
    SPELL_INFECTED_WOUND = 76512,
    SPELL_ENRAGE = 8599,

    EVENT_HEAD_CRACK = 1,
    EVENT_INFECTED_WOUND,
    EVENT_ENRAGE
};

struct npc_mad_prisoner : public TrashAI
{
    using TrashAI::TrashAI;

    void Fight() override
    {
        events.ScheduleEvent(EVENT_HEAD_CRACK, 9s);
        events.ScheduleEvent(EVENT_INFECTED_WOUND, 13s);
        events.ScheduleEvent(EVENT_ENRAGE, 17s);
    }

    void OnTimer(uint32 eventId) override
    {
        switch (eventId)
        {
            case EVENT_HEAD_CRACK:
                DoCastVictim(SPELL_HEAD_CRACK);
                events.Repeat(16s, 20s);
                break;
            case EVENT_INFECTED_WOUND:
                DoCastVictim(SPELL_INFECTED_WOUND);
                events.Repeat(12s, 15s);
                break;
            case EVENT_ENRAGE:
                DoCastSelf(SPELL_ENRAGE);
                events.Repeat(12s, 15s);
                break;
            default:
                break;
        }
    }
};

// The same spells in CPP; no source names the mage's own.
struct npc_crazed_mage : public npc_mad_prisoner
{
    using npc_mad_prisoner::npc_mad_prisoner;
};

/*##### Raz the Crazed #####*/

enum RazTheCrazed
{
    SAY_SMASH = 0,
    SAY_TIRED = 1,

    SPELL_AGGRO_NEARBY_TARGETS = 80189,
    SPELL_HIGH_SECURITY_SHADOW_PRISON = 79725,
    SPELL_LEAP_FROM_CAGE = 79720,
    SPELL_LEAP_FROM_BRIDGE = 80273,
    SPELL_LEAP_FROM_LEDGE = 80300,
    SPELL_LEAP_OVER_BORER_PACKS = 80305,
    SPELL_LEAP_AT_OBSIDIUS = 80320,
    SPELL_FURIOUS_SWIPE = 80206,
    SPELL_FURIOUS_RAGE = 80218,
    SPELL_STOP_HEART = 82393,           // Obsidius ends him with it

    EVENT_SAY_SMASH = 1,
    EVENT_START_ESCORT_PATH,
    EVENT_FACE_TO_THE_SIDE,
    EVENT_LEAP_FROM_BRIDGE,
    EVENT_LEAP_FROM_LEDGE,
    EVENT_LEAP_OVER_BORER_PACKS,
    EVENT_RESUME_ESCORT,
    EVENT_LEAP_AT_OBSIDIUS,
    EVENT_KILL_RAZ
};

Position const RazPathRomogg[] =
{
    { 208.311f,  946.102f,  191.0072f },
    { 216.6545f, 913.2952f, 190.9795f },
    { 230.5486f, 910.7917f, 191.057f  },
    { 242.2326f, 905.5382f, 190.97f   },
    { 255.8333f, 910.5886f, 191.0629f },
    { 268.3038f, 918.5191f, 190.9722f },
    { 288.9861f, 949.3038f, 190.8299f },
    { 314.5087f, 949.7239f, 191.1788f },
    { 345.4254f, 948.5174f, 190.9669f },
    { 375.7309f, 949.0417f, 192.2794f },
    { 398.0313f, 945.6302f, 193.3367f },
    { 470.9601f, 905.092f,  165.8345f }
};
constexpr uint32 RazBridgeWaypoint = 10;

Position const RazPathCorla[] =
{
    { 283.8698f, 817.0018f, 99.45939f },
    { 273.4479f, 816.1007f, 95.95034f }
};
constexpr uint32 RazBorerWaypoint = 1;

struct npc_raz_the_crazed : public Cpp::Appearing<npc_escortAI>
{
    explicit npc_raz_the_crazed(Creature* creature) : Appearing(creature), _instance(creature->GetInstanceScript()) { }

    void OnAppear() override
    {
        me->SetWalk(false);
        SetDespawnAtEnd(false);

        switch (_instance->GetData(DATA_RAZ_LAST_AREA_INDEX))
        {
            case RAZ_AREA_INDEX_ROMOGG:
                me->SetDisableGravity(true);
                me->SetHover(true);
                BuildPath(RazPathRomogg);
                DoCastSelf(SPELL_HIGH_SECURITY_SHADOW_PRISON, true);
                break;
            case RAZ_AREA_INDEX_CORLA:
                BuildPath(RazPathCorla);
                events.ScheduleEvent(EVENT_LEAP_FROM_LEDGE, 2s);
                break;
            case RAZ_AREA_INDEX_OBSIDIUS:
                events.ScheduleEvent(EVENT_LEAP_AT_OBSIDIUS, 2s);
                break;
            default:
                break;
        }

        DoCastSelf(SPELL_AGGRO_NEARBY_TARGETS, true);
    }

    void DoAction(int32 action) override
    {
        if (action != ACTION_BREAK_OUT_OF_PRISON)
            return;

        me->RemoveAurasDueToSpell(SPELL_HIGH_SECURITY_SHADOW_PRISON);
        me->SetDisableGravity(false);
        me->SetHover(false);
        DoCastSelf(SPELL_LEAP_FROM_CAGE);
        events.ScheduleEvent(EVENT_START_ESCORT_PATH, 4s);
        events.ScheduleEvent(EVENT_SAY_SMASH, 4s);
    }

    void JustEngagedWith(Unit* /*who*/) override
    {
        me->SetHomePosition(me->GetPosition());
    }

    void EnterEvadeMode(EvadeReason why) override
    {
        npc_escortAI::EnterEvadeMode(why);
        DoCastSelf(SPELL_AGGRO_NEARBY_TARGETS, true);
    }

    void JustDied(Unit* /*killer*/) override
    {
        Talk(SAY_TIRED);
        me->DespawnOrUnsummon(9s);
    }

    void SpellHit(Unit* /*caster*/, SpellInfo const* spell) override
    {
        if (spell->Id == SPELL_STOP_HEART)
            events.ScheduleEvent(EVENT_KILL_RAZ, 4s);
    }

    using npc_escortAI::WaypointReached;
    void WaypointReached(uint32 pointId) override
    {
        uint32 const area = _instance->GetData(DATA_RAZ_LAST_AREA_INDEX);
        if (area == RAZ_AREA_INDEX_ROMOGG && pointId == RazBridgeWaypoint)
        {
            SetEscortPaused(true);
            events.ScheduleEvent(EVENT_FACE_TO_THE_SIDE, 1s);
            me->DespawnOrUnsummon(12s);
        }
        else if (area == RAZ_AREA_INDEX_CORLA && pointId == RazBorerWaypoint)
            events.ScheduleEvent(EVENT_LEAP_OVER_BORER_PACKS, 1s);
    }

    void UpdateEscortAI(uint32 diff) override
    {
        bool const fighting = UpdateVictim();

        events.Update(diff);
        if (me->HasUnitState(UNIT_STATE_CASTING))
            return;

        while (uint32 const eventId = events.ExecuteEvent())
        {
            OnTimer(eventId);
            if (me->HasUnitState(UNIT_STATE_CASTING))
                return;
        }

        if (fighting)
            DoMeleeAttackIfReady();
    }

private:
    template <std::size_t N>
    void BuildPath(Position const (&path)[N])
    {
        for (std::size_t i = 0; i < N; ++i)
            AddWaypoint(uint32(i), path[i].GetPositionX(), path[i].GetPositionY(), path[i].GetPositionZ());
    }

    void OnTimer(uint32 eventId)
    {
        switch (eventId)
        {
            case EVENT_SAY_SMASH:
                Talk(SAY_SMASH);
                break;
            case EVENT_START_ESCORT_PATH:
                if (me->IsEngaged())
                {
                    events.Repeat(1s);
                    break;
                }
                me->SetHomePosition(me->GetPosition());
                Start();
                break;
            case EVENT_FACE_TO_THE_SIDE:
                if (me->IsEngaged())
                {
                    events.Repeat(1s);
                    break;
                }
                me->SetFacingTo(5.061455f);
                events.ScheduleEvent(EVENT_LEAP_FROM_BRIDGE, 1s);
                break;
            case EVENT_LEAP_FROM_BRIDGE:
                if (me->IsEngaged())
                {
                    events.Repeat(1s);
                    break;
                }
                DoCastSelf(SPELL_LEAP_FROM_BRIDGE);
                events.ScheduleEvent(EVENT_RESUME_ESCORT, 500ms);
                break;
            case EVENT_RESUME_ESCORT:
                // Our escort starts no path while the jump still runs, and then never starts one.
                if (me->movespline->Finalized())
                    SetEscortPaused(false);
                else
                    events.Repeat(500ms);
                break;
            case EVENT_LEAP_FROM_LEDGE:
                DoCastSelf(SPELL_LEAP_FROM_LEDGE);
                events.ScheduleEvent(EVENT_SAY_SMASH, 1s);
                events.ScheduleEvent(EVENT_START_ESCORT_PATH, 2s);
                break;
            case EVENT_LEAP_OVER_BORER_PACKS:
                DoCastSelf(SPELL_LEAP_OVER_BORER_PACKS);
                me->DespawnOrUnsummon(2s);
                break;
            case EVENT_LEAP_AT_OBSIDIUS:
                Talk(SAY_SMASH);
                DoCastSelf(SPELL_LEAP_AT_OBSIDIUS);
                break;
            case EVENT_KILL_RAZ:
                me->KillSelf();
                break;
            default:
                break;
        }
    }

    InstanceScript* const _instance;
};

// 80340: Raz turns to the nearest of his enemies and swipes.
class spell_brc_furious_swipe_dummy : public SpellScript
{
    PrepareSpellScript(spell_brc_furious_swipe_dummy);

    bool Validate(SpellInfo const* /*spellInfo*/) override
    {
        return ValidateSpellInfo({ SPELL_FURIOUS_SWIPE });
    }

    void HandleDummy(SpellEffIndex /*effIndex*/)
    {
        Unit* caster = GetCaster();
        Unit* target = GetHitUnit();
        if (!caster || !target)
            return;

        caster->SetFacingToObject(target);
        caster->SetOrientation(caster->GetAngle(target)); // the swipe's cone is cut now, not when he has turned
        caster->CastSpell(static_cast<Unit*>(nullptr), SPELL_FURIOUS_SWIPE);
        if (caster->GetMap()->IsHeroic())
            caster->CastSpell(static_cast<Unit*>(nullptr), SPELL_FURIOUS_SWIPE);
    }

    void Register() override
    {
        OnEffectHitTarget += SpellEffectFn(spell_brc_furious_swipe_dummy::HandleDummy, EFFECT_0, SPELL_EFFECT_DUMMY);
    }
};

// 80206: each enemy it hits adds to his rage.
class spell_brc_furious_swipe : public SpellScript
{
    PrepareSpellScript(spell_brc_furious_swipe);

    bool Validate(SpellInfo const* /*spellInfo*/) override
    {
        return ValidateSpellInfo({ SPELL_FURIOUS_RAGE });
    }

    void HandleScriptEffect(SpellEffIndex /*effIndex*/)
    {
        if (Unit* caster = GetCaster())
            caster->CastSpell(caster, SPELL_FURIOUS_RAGE, true);
    }

    void Register() override
    {
        OnEffectHitTarget += SpellEffectFn(spell_brc_furious_swipe::HandleScriptEffect, EFFECT_1, SPELL_EFFECT_SCRIPT_EFFECT);
    }
};

// 80196: the creatures around Raz turn on him.
class spell_brc_aggro_nearby_targets : public AuraScript
{
    PrepareAuraScript(spell_brc_aggro_nearby_targets);

    void HandleAggro(AuraEffect const* /*aurEff*/, AuraEffectHandleModes /*mode*/)
    {
        if (!GetTarget()->IsEngaged())
            if (Unit* caster = GetCaster())
                GetTarget()->EngageWithTarget(caster);
    }

    void Register() override
    {
        AfterEffectApply += AuraEffectApplyFn(spell_brc_aggro_nearby_targets::HandleAggro, EFFECT_0, SPELL_AURA_MOD_FACTION, AURA_EFFECT_HANDLE_REAL_OR_REAPPLY_MASK);
    }
};

// Past Corla and above Obsidius: Raz comes by again if the boss there is dead.
class RazAreaTrigger : public AreaTriggerScript
{
public:
    RazAreaTrigger(char const* name, uint32 area) : AreaTriggerScript(name), _area(area) { }

    bool OnTrigger(Player* player, AreaTrigger const* /*trigger*/) override
    {
        if (InstanceScript* instance = player->GetInstanceScript())
            instance->SetData(DATA_RAZ_LAST_AREA_INDEX, _area);
        return true;
    }

private:
    uint32 const _area;
};
}

void RegisterTrash()
{
    RegisterBlackrockCavernsCreatureAI(npc_fire_cyclone);
    RegisterBlackrockCavernsCreatureAI(npc_twilight_flame_caller);
    RegisterBlackrockCavernsCreatureAI(npc_twilight_torturer);
    RegisterBlackrockCavernsCreatureAI(npc_twilight_sadist);
    RegisterBlackrockCavernsCreatureAI(npc_mad_prisoner);
    RegisterBlackrockCavernsCreatureAI(npc_crazed_mage);
    RegisterBlackrockCavernsCreatureAI(npc_raz_the_crazed);
    RegisterSpellScript(spell_brc_furious_swipe_dummy);
    RegisterSpellScript(spell_brc_furious_swipe);
    RegisterSpellScript(spell_brc_aggro_nearby_targets);
    new RazAreaTrigger("at_raz_corla_event", RAZ_AREA_INDEX_CORLA);
    new RazAreaTrigger("at_raz_obsidius_event", RAZ_AREA_INDEX_OBSIDIUS);
}
}
