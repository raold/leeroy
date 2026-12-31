/*
* This file is part of the Pandaria 5.4.8 Project. See THANKS file for Copyright information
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
// Modified 2026-12 for leeroy from alexkulya/pandaria_5.4.8 e6b18fd2: boss_wise_mari.cpp.
// The THANKS file above is THANKS.md of alexkulya/pandaria_5.4.8 at e6b18fd2.
// Left out: the heroic and challenge branches, Quiet Suicide 115372 (not in the layer), the unused Wash Away 106329
// and cosmetic 115575, pandaria's unused fountain table, and setActive at load (BossAI sets it at the pull).
// Not pandaria's: her DONE comes with her death, which gives the policy's killer the kill, retried each second while
// nobody is alive to take it; she kneels at 1 health and never evades once she kneels; the kneel despawns her waters,
// corpses too, and the living droplets they split into, then strips the policy's player auras (N-M5, N3-M7, C6); her
// reach is kept (I15); the pools are Finding 11's bands; Wash Away's proc hooks target 54 (I2) and spares anyone out
// of the pool; the observer's counts (C7, N-C1); Call Water waits out the volley on the scheduler (N-C1, N3-M2); the
// pulse reads the volley's facing (N3-I1); a visual that fails or is cut re-arms the volley (N3-M1), and none re-arms
// after Bubble Burst; the pulse's damage is triggered, so its ticks can't cut Bubble Burst, and one that is lost all
// the same is cast again; the waters jump into the pool (Task 4); a water dies of its own lethal blow; the fallback
// stalker stands at Mari's height.

#include "TempleOfTheJadeSerpent.h"
#include "Boss.h"
#include "CreatureScript.h"
#include "InstanceScript.h"
#include "LeeroyTjsPolicy.h"
#include "Map.h"
#include "MotionMaster.h"
#include "ObjectAccessor.h"
#include "PassiveAI.h"
#include "Player.h"
#include "ScriptedCreature.h"
#include "SpellAuraEffects.h"
#include "SpellInfo.h"
#include "SpellScript.h"
#include "SpellScriptLoader.h"
#include "TemporarySummon.h"

#include <array>
#include <cstddef>
#include <list>

namespace Leeroy::Tjs
{
using namespace TjsPolicy;

namespace
{
enum MariSpell : uint32
{
    SPELL_WATER_BUBBLE_WISE = 106062,
    SPELL_CALL_WATER = 106526,
    SPELL_CORRUPTED_FOUNTAIN = 106518,
    SPELL_HYDROLANCE_PRECAST = 115220,
    SPELL_HYDROLANCE_DMG_BOTTOM = 106267,
    SPELL_HYDROLANCE_VISUAL = 106055,
    SPELL_HYDROLANCE_DMG = 106105,
    SPELL_HYDROLANCE_PULSE = 106098,
    SPELL_HYDROLANCE_PULSE_DAMAGE = 106104,
    SPELL_WASH_AWAY = 106331,
    SPELL_RELEASED_FROM_SHA = 106770,
    SPELL_CLEANSING_WATERS = 106771,
    SPELL_CLAIMING_WATERS = 115622,
    SPELL_BLESSING_OF_WATERSPEAKER = 121483,
    SPELL_KNEEL = 115368,
    SPELL_BUBBLE_BURST = 106612,
    SPELL_PURIFIED_WATER = 118714,
    SPELL_DRY = 128437,
    SPELL_SUMMON_CORRUPT_DROPLET = 106762,
    SPELL_SHA_RESIDUE = 106653,
    SPELL_CORRUPTED_WATERS = 115165
};

// The droplets Mari's waters split into (106762, then 106233). The header's NPC_CORRUPT_DROPLET is pandaria's 62358,
// which nothing summons here.
enum MariCreature : uint32
{
    NPC_CORRUPT_DROPLET_SPLIT = 56658
};

enum MariText : uint8
{
    TALK_BOSS_EMOTE_AGGRO = 0,
    TALK_AGGRO = 1,
    TALK_CALL_WATER = 2,
    TALK_PHASE_SWITCH = 3,
    TALK_PHASE_SWITCH_EMOTE = 4,
    TALK_DEATH_1 = 5,
    TALK_KILL_PLAYER = 8
};

enum WaterText : uint8
{
    TALK_RISE = 0
};

enum MariEvent : uint32
{
    EVENT_CALL_WATER = 1,
    EVENT_HYDROLANCE = 2,
    EVENT_HYDROLANCE_START = 3,
    EVENT_SWITCH_PHASE_TWO = 4,
    EVENT_DONE = 5,
    EVENT_TALK_DEATH = 6,
    EVENT_SUMMON_TRIGGERS = 7,
    EVENT_BUBBLE_BURST = 8,
    EVENT_KILL = 9
};

enum MariAction : int32
{
    ACTION_LIVING_WATER_DEAD = 0,
    ACTION_HYDROLANCE = 1,
    ACTION_WASH_AWAY = 2
};

enum StalkerAction : int32
{
    ACTION_STALKER_START = 1,
    ACTION_STALKER_STOP = 2
};

constexpr float Pi = 3.14159265f;
// How far her look-ups reach, pandaria's 100 yd: the room and its doorway.
constexpr float RoomRange = 100.0f;
constexpr std::size_t FountainCount = 4;

Position const FountainTriggerSummonPosition[FountainCount] =
{
    { 1059.94f, -2581.65f, 176.14f, 0.0f },
    { 1023.31f, -2569.7f, 176.034f, 0.0f },
    { 1022.74f, -2544.29f, 173.776f, 0.0f },
    { 1075.23f, -2561.33f, 173.876f, 0.0f }
};

Position const RoomCenter = { 1046.941f, -2560.606f, 174.9552f, 4.33f };

Position const HydrolanceLeft[5] =
{
    { 1061.411f, -2570.721f, 174.2403f },
    { 1058.921f, -2573.487f, 174.2403f },
    { 1055.910f, -2575.674f, 174.2403f },
    { 1052.511f, -2577.188f, 174.2403f },
    { 1048.871f, -2577.961f, 174.2403f }
};

Position const HydrolanceRight[5] =
{
    { 1035.333f, -2573.693f, 174.2403f },
    { 1032.795f, -2570.971f, 174.2403f },
    { 1030.878f, -2567.781f, 174.2403f },
    { 1029.667f, -2564.263f, 174.2403f },
    { 1029.213f, -2560.569f, 174.2403f }
};

// A droplet one of Mari's waters split into; the dungeon's own 56658s and the courtyard waters' droplets stay.
bool FromMarisWater(Creature const* droplet)
{
    TempSummon const* summon = droplet->ToTempSummon();
    return summon && summon->GetSummonerGUID().GetEntry() == NPC_CORRUPT_LIVING_WATER;
}
}

struct boss_wise_mari : public JadeBossAI
{
    explicit boss_wise_mari(Creature* creature) : JadeBossAI(creature, DATA_WISE_MARI) { }

    void Reset() override
    {
        _Reset();
        cosmeticEvents.Reset();
        beaten = false;
        washing = false;
        hydroVolley = false;
        fountainCount = 0;
        fountainTriggers.fill(ObjectGuid::Empty);
        cosmeticEvents.ScheduleEvent(EVENT_SUMMON_TRIGGERS, 500ms);
        me->RemoveAurasDueToSpell(SPELL_WATER_BUBBLE_WISE);
        me->RemoveUnitFlag(UNIT_FLAG_NON_ATTACKABLE | UNIT_FLAG_IMMUNE_TO_PC | UNIT_FLAG_IMMUNE_TO_NPC);
        me->SetReactState(REACT_PASSIVE);
        KeepReach();
    }

    // I15: the core sets both from the model at every display or scale change, and melee would stand in Corrupted
    // Waters.
    void KeepReach()
    {
        me->SetFloatValue(UNIT_FIELD_BOUNDINGRADIUS, MariReach);
        me->SetFloatValue(UNIT_FIELD_COMBATREACH, MariReach);
    }

    void JustEngagedWith(Unit* who) override
    {
        me->CastSpell(me, SPELL_DRY, false);
        me->AttackStop();
        me->StopMoving();
        me->SetFacingTo(me->GetOrientation());
        JadeBossAI::JustEngagedWith(who);
        Talk(TALK_AGGRO);
        Talk(TALK_BOSS_EMOTE_AGGRO);
        me->CastSpell(me, SPELL_WATER_BUBBLE_WISE, true);
        events.ScheduleEvent(EVENT_CALL_WATER, 8s);
        events.ScheduleEvent(EVENT_HYDROLANCE_START, 10s);

        Creature* stalker = me->FindNearestCreature(NPC_WISE_STALKER, RoomRange);
        if (!stalker)
            stalker = me->SummonCreature(NPC_WISE_STALKER, me->GetPosition());
        if (stalker && stalker->IsAIEnabled)
            stalker->AI()->DoAction(ACTION_STALKER_START);
    }

    void KilledUnit(Unit* victim) override
    {
        if (victim->IsPlayer())
            Talk(TALK_KILL_PLAYER);
    }

    void DamageTaken(Unit* /*attacker*/, uint32& damage, DamageEffectType /*type*/, SpellSchoolMask /*school*/) override
    {
        if (damage < me->GetHealth())
            return;

        // No blow kills her: at 1 health she kneels, and the script gives her death.
        damage = me->GetHealth() > 1 ? me->GetHealth() - 1 : 0;
        if (!beaten)
            BeatenBlow();
    }

    // A wipe. Once she kneels nothing resets her: her death still has to come and give the kill.
    void EnterEvadeMode(EvadeReason why) override
    {
        if (beaten)
            return;

        std::list<Creature*> droplets;
        me->GetCreatureListWithEntryInGrid(droplets, NPC_CORRUPT_DROPLET_SPLIT, RoomRange);
        for (Creature* droplet : droplets)
            if (droplet->IsAlive() && FromMarisWater(droplet))
                droplet->DespawnOrUnsummon();

        CommandStalker(ACTION_STALKER_STOP);
        JadeBossAI::EnterEvadeMode(why);
    }

    void DoAction(int32 action) override
    {
        if (beaten || !me->IsEngaged())
            return;

        switch (action)
        {
            case ACTION_LIVING_WATER_DEAD:
                if (++fountainCount == FountainCount)
                    cosmeticEvents.ScheduleEvent(EVENT_BUBBLE_BURST, 4s, 6s);
                else
                    events.ScheduleEvent(EVENT_CALL_WATER, 12s, 16s);
                break;
            case ACTION_HYDROLANCE:
                // A pulse that outlives Bubble Burst starts no volley in the second phase.
                if (washing)
                    break;
                events.ScheduleEvent(EVENT_HYDROLANCE, 250ms);
                events.ScheduleEvent(EVENT_HYDROLANCE_START, 8s, 12s);
                break;
            case ACTION_WASH_AWAY:
                washing = true;
                hydroVolley = false;
                events.Reset();
                events.ScheduleEvent(EVENT_SWITCH_PHASE_TWO, 500ms);
                break;
            default:
                break;
        }
    }

    // N3-M1: Call Water no longer cuts the visual, but anything that does costs one volley, never the chain.
    void OnSpellFailed(SpellInfo const* spellInfo) override
    {
        JadeBossAI::OnSpellFailed(spellInfo);
        if (spellInfo->Id == SPELL_BUBBLE_BURST)
        {
            RearmBurst();
            return;
        }

        if (spellInfo->Id != SPELL_HYDROLANCE_VISUAL)
            return;

        hydroVolley = false;
        if (me->IsEngaged() && !beaten && !washing)
        {
            events.RescheduleEvent(EVENT_HYDROLANCE_START, 8s, 12s);
            Note(instance, DATA_WISE_MARI, "hydro_rearm");
        }
    }

    void UpdateAI(uint32 diff) override
    {
        cosmeticEvents.Update(diff);
        while (uint32 const eventId = cosmeticEvents.ExecuteEvent())
            ExecuteCosmeticEvent(eventId);

        if (beaten)
            return;

        scheduler.Update(diff);
        events.Update(diff);

        if (!UpdateVictim())
            return;

        if (!me->GetTarget().IsEmpty())
            me->SetTarget();

        if (me->HasUnitState(UNIT_STATE_CASTING))
            return;

        while (uint32 const eventId = events.ExecuteEvent())
        {
            switch (eventId)
            {
                case EVENT_CALL_WATER:
                    Talk(TALK_CALL_WATER);
                    if (fountainCount < FountainCount)
                        CallWater(fountainTriggers[fountainCount]);
                    break;
                case EVENT_HYDROLANCE_START:
                    hydroVolley = true;
                    StartHydrolance();
                    break;
                case EVENT_HYDROLANCE:
                {
                    uint32 const phase = instance->GetData(DATA_HYDRO_PHASE);
                    HydrolanceDamage(phase);
                    hydroVolley = false;
                    instance->SetData(DATA_HYDRO_PHASE, static_cast<uint32>(NextHydroPhase(phase)));
                    break;
                }
                case EVENT_SWITCH_PHASE_TWO:
                    Talk(TALK_PHASE_SWITCH);
                    Talk(TALK_PHASE_SWITCH_EMOTE);
                    me->RemoveAurasDueToSpell(SPELL_WATER_BUBBLE_WISE);
                    me->CastSpell(me, SPELL_WASH_AWAY, true);
                    break;
                default:
                    break;
            }
        }
    }

private:
    void ExecuteCosmeticEvent(uint32 eventId)
    {
        switch (eventId)
        {
            case EVENT_SUMMON_TRIGGERS:
                for (std::size_t i = 0; i < FountainCount; ++i)
                    if (Creature* trigger = me->SummonCreature(NPC_FOUNTAIN_TRIGGER, FountainTriggerSummonPosition[i]))
                        fountainTriggers[i] = trigger->GetGUID();
                break;
            case EVENT_BUBBLE_BURST:
                if (me->CastSpell(me, SPELL_BUBBLE_BURST, false) != SPELL_CAST_OK)
                    RearmBurst();
                break;
            case EVENT_TALK_DEATH:
                Talk(TALK_DEATH_1);
                cosmeticEvents.ScheduleEvent(EVENT_DONE, 9s);
                break;
            case EVENT_DONE:
                instance->DoCastSpellOnPlayers(SPELL_BLESSING_OF_WATERSPEAKER);
                for (Player* player : Members(me->GetMap()))
                    player->AddAura(SPELL_PURIFIED_WATER, player);
                GiveTheKill();
                break;
            case EVENT_KILL:
                GiveTheKill();
                break;
            default:
                break;
        }
    }

    // An evade cuts the cast while she still counts as engaged: nothing is cast again then. A burst the core refuses at
    // the very end of its cast calls no hook, so it doesn't come again either; the dojo's C5 fails that pull.
    void RearmBurst()
    {
        if (!me->IsInEvadeMode() && BurstAgain(me->IsAlive(), me->IsEngaged(), beaten, washing))
        {
            Note(instance, DATA_WISE_MARI, "burst_rearm");
            cosmeticEvents.RescheduleEvent(EVENT_BUBBLE_BURST, 1s);
        }
    }

    // N-C1 and N3-M2: the water waits out the whole Hydrolance volley, whose visual its 2 s cast would cut short.
    void CallWater(ObjectGuid triggerGuid)
    {
        scheduler.Schedule(4500ms, [this, triggerGuid](TaskContext context)
        {
            Creature* trigger = ObjectAccessor::GetCreature(*me, triggerGuid);
            if (!trigger || !me->IsEngaged())
                return;

            if (hydroVolley)
            {
                context.Repeat(250ms);
                return;
            }

            me->CastSpell(trigger, SPELL_CALL_WATER, false);
            trigger->AddAura(SPELL_CORRUPTED_FOUNTAIN, trigger);
        });
    }

    void StartHydrolance()
    {
        uint32 const phase = instance->GetData(DATA_HYDRO_PHASE);
        switch (static_cast<HydroPhase>(phase))
        {
            case HydroPhase::Left:
                for (Position const& point : HydrolanceLeft)
                    me->CastSpell(point.GetPositionX(), point.GetPositionY(), point.GetPositionZ(),
                        SPELL_HYDROLANCE_PRECAST, true);
                break;
            case HydroPhase::Right:
                for (Position const& point : HydrolanceRight)
                    me->CastSpell(point.GetPositionX(), point.GetPositionY(), point.GetPositionZ(),
                        SPELL_HYDROLANCE_PRECAST, true);
                break;
            default:
            {
                std::list<Creature*> triggers;
                me->GetCreatureListWithEntryInGrid(triggers, NPC_HYDROLANCE_TRIGGER, 50.0f);
                for (Creature* trigger : triggers)
                    trigger->CastSpell(trigger, SPELL_HYDROLANCE_PRECAST, true);
                break;
            }
        }

        // A visual that never starts is never cut either: it re-arms here, or Call Water would wait for good.
        if (me->CastSpell(me, SPELL_HYDROLANCE_VISUAL, false) != SPELL_CAST_OK)
        {
            hydroVolley = false;
            events.RescheduleEvent(EVENT_HYDROLANCE_START, 8s, 12s);
            Note(instance, DATA_WISE_MARI, "hydro_rearm");
            return;
        }

        me->SetFacingTo(HydroFacing(phase));
    }

    void HydrolanceDamage(uint32 phase)
    {
        switch (static_cast<HydroPhase>(phase))
        {
            case HydroPhase::Left:
                for (Position const& point : HydrolanceLeft)
                    me->CastSpell(point.GetPositionX(), point.GetPositionY(), point.GetPositionZ(),
                        SPELL_HYDROLANCE_DMG, true);
                break;
            case HydroPhase::Right:
                for (Position const& point : HydrolanceRight)
                    me->CastSpell(point.GetPositionX(), point.GetPositionY(), point.GetPositionZ(),
                        SPELL_HYDROLANCE_DMG, true);
                break;
            default:
            {
                std::list<Creature*> triggers;
                me->GetCreatureListWithEntryInGrid(triggers, NPC_HYDROLANCE_TRIGGER, 50.0f);
                for (Creature* trigger : triggers)
                    trigger->CastSpell(trigger->GetPositionX(), trigger->GetPositionY(), trigger->GetPositionZ(),
                        SPELL_HYDROLANCE_DMG_BOTTOM, true);
                break;
            }
        }
    }

    void CommandStalker(int32 action)
    {
        if (Creature* stalker = me->FindNearestCreature(NPC_WISE_STALKER, RoomRange))
            if (stalker->IsAIEnabled)
                stalker->AI()->DoAction(action);
    }

    void BeatenBlow()
    {
        beaten = true;
        hydroVolley = false;
        me->CastStop();
        events.Reset();
        scheduler.CancelAll();
        cosmeticEvents.CancelEvent(EVENT_BUBBLE_BURST);
        me->RemoveAurasDueToSpell(SPELL_WASH_AWAY);
        me->SetUnitFlag(UNIT_FLAG_NON_ATTACKABLE | UNIT_FLAG_IMMUNE_TO_PC | UNIT_FLAG_IMMUNE_TO_NPC);
        me->SetFacingTo(me->GetAngle(1049.362f, -2552.748f));
        me->CastSpell(me, SPELL_KNEEL, false);
        me->CastSpell(me, SPELL_RELEASED_FROM_SHA, false);
        me->CastSpell(me, SPELL_CLEANSING_WATERS, false);
        me->CastSpell(me, SPELL_CLAIMING_WATERS, false);
        cosmeticEvents.ScheduleEvent(EVENT_TALK_DEATH, 1s);
        Kneel();
    }

    // The beaten blow's clean-up (N-M5, N3-M7, C6). The waters own the Sha Residue pools, which would put the aura
    // back after the strip: they go, corpses too. Only the living droplets go; their corpses keep their loot.
    void Kneel()
    {
        std::list<Creature*> waters;
        me->GetCreatureListWithEntryInGrid(waters, NPC_CORRUPT_LIVING_WATER, RoomRange);
        for (Creature* water : waters)
            water->DespawnOrUnsummon();

        std::list<Creature*> droplets;
        me->GetCreatureListWithEntryInGrid(droplets, NPC_CORRUPT_DROPLET_SPLIT, RoomRange);
        for (Creature* droplet : droplets)
            if (droplet->IsAlive() && FromMarisWater(droplet))
                droplet->DespawnOrUnsummon();

        CommandStalker(ACTION_STALKER_STOP);
        for (uint32 aura : PlayerAuras(BossMari))
            instance->DoRemoveAurasDueToSpellOnPlayers(aura);

        Note(instance, DATA_WISE_MARI, "beaten");
    }

    // Quiet Suicide is not in the layer: the policy's killer takes the kill, and while nobody is alive to take it, it
    // waits.
    void GiveTheKill()
    {
        Player* killer = Killer(me);
        if (!killer)
        {
            cosmeticEvents.ScheduleEvent(EVENT_KILL, 1s);
            return;
        }

        if (!me->GetLootRecipient())
            me->SetLootRecipient(killer);
        Unit::Kill(killer, me);
    }

    EventMap cosmeticEvents;
    std::array<ObjectGuid, FountainCount> fountainTriggers;
    std::size_t fountainCount = 0;
    bool beaten = false;
    bool washing = false;
    bool hydroVolley = false;
};

struct npc_corrupt_living_water : public ScriptedAI
{
    explicit npc_corrupt_living_water(Creature* creature)
        : ScriptedAI(creature), instance(creature->GetInstanceScript()) { }

    // Task 4: from the fountain it rises out of, the water jumps to the fountain's foot in the pool.
    void IsSummonedBy(WorldObject* /*summoner*/) override
    {
        if (me->GetEntry() != NPC_CORRUPT_LIVING_WATER)
            return;

        Talk(TALK_RISE);
        auto const foot = WaterFoot(me->GetPositionX(), me->GetPositionY());
        me->GetMotionMaster()->MoveJump(foot.x, foot.y, foot.z, 10.0f, 8.0f);
    }

    void JustSummoned(Creature* summon) override
    {
        summon->SetInCombatWithZone();
        if (Player* player = me->SelectNearestPlayer(RoomRange))
            if (summon->IsAIEnabled)
                summon->AI()->AttackStart(player);
    }

    void DamageTaken(Unit* /*attacker*/, uint32& damage, DamageEffectType /*type*/, SpellSchoolMask /*school*/) override
    {
        if (damage < me->GetHealth() || split)
            return;

        split = true;
        for (uint8 i = 0; i < 3; ++i)
            me->CastSpell(me, SPELL_SUMMON_CORRUPT_DROPLET, true);
        me->CastSpell(me, SPELL_SHA_RESIDUE, true);
    }

    void JustDied(Unit* /*killer*/) override
    {
        if (me->GetEntry() != NPC_CORRUPT_LIVING_WATER || !instance)
            return;

        if (Creature* mari = ObjectAccessor::GetCreature(*me, instance->GetGuidData(DATA_WISE_MARI)))
            if (mari->IsAIEnabled)
                mari->AI()->DoAction(ACTION_LIVING_WATER_DEAD);
    }

    InstanceScript* const instance;
    bool split = false;
};

// Carries the pool's aura from the middle of the room. The core's AI for triggers keeps it there and out of combat; the
// aura's damage finds its targets by area and needs neither.
struct npc_wise_stalker : public NullCreatureAI
{
    using NullCreatureAI::NullCreatureAI;

    void DoAction(int32 action) override
    {
        switch (action)
        {
            case ACTION_STALKER_START:
                me->CastSpell(me, SPELL_CORRUPTED_WATERS, false);
                break;
            case ACTION_STALKER_STOP:
                me->RemoveAurasDueToSpell(SPELL_CORRUPTED_WATERS);
                break;
            default:
                break;
        }
    }
};

// N3-I1: each tick lands further along the volley's own line, whatever turns Mari meanwhile.
class spell_wise_hydrolance_pulse : public AuraScript
{
    PrepareAuraScript(spell_wise_hydrolance_pulse);

    void HandlePeriodic(AuraEffect const* /*aurEff*/)
    {
        PreventDefaultAction();
        Unit* caster = GetCaster();
        if (!caster)
            return;

        InstanceScript* instance = caster->GetInstanceScript();
        float const facing = HydroFacing(instance ? instance->GetData(DATA_HYDRO_PHASE) : 0);
        float x = 0.0f;
        float y = 0.0f;
        caster->GetNearPoint2D(x, y, ticks * 2.0f, facing);
        caster->CastSpell(x, y, caster->GetPositionZ(), SPELL_HYDROLANCE_PULSE_DAMAGE, true);
        ++ticks;
    }

    void HandleRemove(AuraEffect const* /*aurEff*/, AuraEffectHandleModes /*mode*/)
    {
        if (Creature* mari = GetTarget()->ToCreature())
            if (mari->IsAIEnabled)
                mari->AI()->DoAction(ACTION_HYDROLANCE);
    }

    void Register() override
    {
        OnEffectPeriodic += AuraEffectPeriodicFn(spell_wise_hydrolance_pulse::HandlePeriodic, EFFECT_0,
            SPELL_AURA_PERIODIC_DUMMY);
        OnEffectRemove += AuraEffectRemoveFn(spell_wise_hydrolance_pulse::HandleRemove, EFFECT_0,
            SPELL_AURA_PERIODIC_DUMMY, AURA_EFFECT_HANDLE_REAL);
    }

    uint32 ticks = 0;
};

// The visual's end starts the pulse, and the volley is counted (N-C1).
class spell_wise_hydrolance : public SpellScript
{
    PrepareSpellScript(spell_wise_hydrolance);

    void HandleAfterCast()
    {
        Unit* caster = GetCaster();
        if (!caster)
            return;

        caster->CastSpell(caster, SPELL_HYDROLANCE_PULSE, false);
        if (InstanceScript* instance = caster->GetInstanceScript())
            instance->SetData(DATA_HYDRO_VOLLEYS, 1);

        // Without the pulse its removal never comes: the volley goes on without it.
        if (!caster->HasAura(SPELL_HYDROLANCE_PULSE))
            if (Creature* mari = caster->ToCreature())
                if (mari->IsAIEnabled)
                    mari->AI()->DoAction(ACTION_HYDROLANCE);
    }

    void Register() override
    {
        AfterCast += SpellCastFn(spell_wise_hydrolance::HandleAfterCast);
    }
};

class spell_wise_bubble_brust : public SpellScript
{
    PrepareSpellScript(spell_wise_bubble_brust);

    void HandleAfterCast()
    {
        Creature* mari = GetCaster() ? GetCaster()->ToCreature() : nullptr;
        if (mari && mari->IsAIEnabled)
            mari->AI()->DoAction(ACTION_WASH_AWAY);
    }

    void Register() override
    {
        AfterCast += SpellCastFn(spell_wise_bubble_brust::HandleAfterCast);
    }
};

// Corrupted Waters reaches only the players in the pools: Finding 11's bands, pandaria's reach and arc. A tick is
// counted once, on EFFECT_0 (C7, N-I1).
class spell_tjs_corrupted_waters_damage : public SpellScript
{
    PrepareSpellScript(spell_tjs_corrupted_waters_damage);

    void CountAndFilter(std::list<WorldObject*>& targets)
    {
        Unit* caster = GetCaster();
        if (InstanceScript* instance = caster ? caster->GetInstanceScript() : nullptr)
            instance->SetData(DATA_WATERS_TICKS, 1);

        Filter(targets);
    }

    void Filter(std::list<WorldObject*>& targets)
    {
        targets.remove_if([](WorldObject* target)
        {
            Player const* player = target->ToPlayer();
            if (!player)
                return true;

            float const z = player->GetPositionZ();
            float const distance = player->GetDistance(RoomCenter);
            return !InWadingPool(z, distance, RoomCenter.HasInArc(Pi, player)) && !InLowerPool(z, distance);
        });
    }

    void Register() override
    {
        OnObjectAreaTargetSelect += SpellObjectAreaTargetSelectFn(spell_tjs_corrupted_waters_damage::CountAndFilter,
            EFFECT_0, TARGET_UNIT_SRC_AREA_ENTRY);
        OnObjectAreaTargetSelect += SpellObjectAreaTargetSelectFn(spell_tjs_corrupted_waters_damage::Filter,
            EFFECT_1, TARGET_UNIT_SRC_AREA_ENTRY);
    }
};

class spell_tjs_sha_residue : public AuraScript
{
    PrepareAuraScript(spell_tjs_sha_residue);

    void HandleCalcPeriodic(AuraEffect const* /*aurEff*/, bool& /*isPeriodic*/, int32& amplitude)
    {
        amplitude = 1000;
    }

    void Register() override
    {
        DoEffectCalcPeriodic += AuraEffectCalcPeriodicFn(spell_tjs_sha_residue::HandleCalcPeriodic, EFFECT_0,
            SPELL_AURA_PERIODIC_DAMAGE);
    }
};

// Wash Away 106331: the beam turns pi/40 a tick.
class spell_wash_away_tjs : public AuraScript
{
    PrepareAuraScript(spell_wash_away_tjs);

    void HandleTurn(AuraEffect const* /*aurEff*/)
    {
        Unit* mari = GetTarget();
        mari->SetFacingTo(Position::NormalizeOrientation(mari->GetOrientation() + Pi / 40.0f));
    }

    void Register() override
    {
        OnEffectPeriodic += AuraEffectPeriodicFn(spell_wash_away_tjs::HandleTurn, EFFECT_0,
            SPELL_AURA_PERIODIC_TRIGGER_SPELL);
    }
};

// Wash Away 106334 spares anyone out of the pool. Its knockback is filtered too, or it would throw the walkway into
// the pool (I2, N-I1); a tick is counted once, on EFFECT_0 (C7).
class spell_tjs_wash_away_proc : public SpellScript
{
    PrepareSpellScript(spell_tjs_wash_away_proc);

    void CountAndFilter(std::list<WorldObject*>& targets)
    {
        Unit* caster = GetCaster();
        if (InstanceScript* instance = caster ? caster->GetInstanceScript() : nullptr)
            instance->SetData(DATA_WASH_TICKS, 1);

        Filter(targets);
    }

    void Filter(std::list<WorldObject*>& targets)
    {
        targets.remove_if([](WorldObject* target) { return OutOfPool(target->GetPositionZ()); });
    }

    void Register() override
    {
        OnObjectAreaTargetSelect += SpellObjectAreaTargetSelectFn(spell_tjs_wash_away_proc::CountAndFilter, EFFECT_0,
            TARGET_UNIT_CONE_ENEMY_54);
        OnObjectAreaTargetSelect += SpellObjectAreaTargetSelectFn(spell_tjs_wash_away_proc::Filter, EFFECT_1,
            TARGET_UNIT_CONE_ENEMY_54);
    }
};

void RegisterWiseMari()
{
    RegisterJadeSerpentCreatureAI(boss_wise_mari);
    RegisterJadeSerpentCreatureAI(npc_corrupt_living_water);
    RegisterJadeSerpentCreatureAI(npc_wise_stalker);
    RegisterSpellScript(spell_wise_hydrolance_pulse);
    RegisterSpellScript(spell_wise_hydrolance);
    RegisterSpellScript(spell_wise_bubble_brust);
    RegisterSpellScript(spell_tjs_corrupted_waters_damage);
    RegisterSpellScript(spell_tjs_sha_residue);
    RegisterSpellScript(spell_wash_away_tjs);
    RegisterSpellScript(spell_tjs_wash_away_proc);
}
}
