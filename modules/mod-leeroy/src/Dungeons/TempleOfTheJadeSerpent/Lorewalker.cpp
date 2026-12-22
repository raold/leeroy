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
// Modified 2026-12 for leeroy from alexkulya/pandaria_5.4.8 e6b18fd2: boss_lorewalker_stonestep.cpp.
// The THANKS file above is THANKS.md of alexkulya/pandaria_5.4.8 at e6b18fd2.
// Left out: the library elites (Trash.cpp), the challenge credit, the Restore Jade Purity quest credit (31355 is not
// in our data) and the trial's valor points (no currencies here). Not pandaria's: the instance holds Lorewalker's
// boss state, starts and ends his story and wipes it; a wipe sends him home for the next Scroll; the instance
// corrupts Zao (I14) and the Haunting Shas only fly to him for the show; only players and pets hurt Strife and Peril;
// the first of them to die drops nothing (F-B); Intensity's proc gate starts open (M15), and its stacks are counted
// after the hit's own stack lands, so the tenth stack, not the eleventh, becomes Ultimate Power.

#include "TempleOfTheJadeSerpent.h"
#include "Boss.h"
#include "Creature.h"
#include "CreatureScript.h"
#include "InstanceScript.h"
#include "LeeroyTjsPolicy.h"
#include "MotionMaster.h"
#include "ObjectAccessor.h"
#include "Player.h"
#include "ScriptedCreature.h"
#include "SpellAuraEffects.h"
#include "SpellAuras.h"
#include "SpellInfo.h"
#include "SpellScript.h"
#include "SpellScriptLoader.h"

#include <list>

namespace Leeroy::Tjs
{
using namespace TjsPolicy;

namespace
{
enum LorewalkerEvents : uint32
{
    EVENT_INTRO_0 = 1,
    EVENT_INTRO_1,
    EVENT_INTRO_2,
    EVENT_INTRO_3,
    EVENT_SUN_0,
    EVENT_SUN_1,
    EVENT_SUN_2,
    EVENT_SUN_3,
    EVENT_SUN_4,
    EVENT_STRIFE_0,
    EVENT_STRIFE_1,
    EVENT_STRIFE_2,
    EVENT_STRIFE_3,
    EVENT_STRIFE_4,
    EVENT_CHECK_WIPE
};

enum LorewalkerTexts : uint8
{
    SAY_INTRO_0 = 0,
    SAY_INTRO_1 = 1,
    SAY_INTRO_2 = 2,
    SAY_INTRO_3 = 3,
    SAY_ZAO_APPEARS_0 = 4,
    SAY_ZAO_APPEARS_1 = 5,
    SAY_ZAO_APPEARS_2 = 6,
    SAY_ZAO_APPEARS_4 = 7,
    SAY_STRIFE_0 = 9,
    SAY_STRIFE_1 = 10,
    SAY_STRIFE_2 = 11,
    SAY_STRIFE_3 = 12,
    SAY_STRIFE_4 = 13
};

enum OtherEvents : uint32
{
    EVENT_SUNFIRE_RAYS = 1,
    EVENT_ZAO_ENTER_COMBAT_1,
    EVENT_ZAO_ENTERS_COMBAT,
    EVENT_ZAO_ATTACK,
    EVENT_HAUNTING_GAZE,
    EVENT_AGONY
};

enum ZaoTexts : uint8
{
    SAY_ZAO_INTRO = 0,
    SAY_ZAO_AGGRO = 1
};

// The calls between this file's creatures, beside the instance's in TempleOfTheJadeSerpent.h.
enum LocalActions : int32
{
    ACTION_ZAO_TALK = 1,         // Zao: Lorewalker has told of him, he speaks and shoots the suns
    ACTION_TRIAL_FOE_FIGHT = 1   // Strife or Peril: the other one is hurt, both take up Intensity
};

enum LorewalkerSpells : uint32
{
    SPELL_SUNFIRE_RAYS = 107223,
    SPELL_SUN = 107349,
    SPELL_GROW_LOW = 104921,
    SPELL_SHOOT_SUN = 112084,
    SPELL_HELLFIRE_ARROW = 113017,
    SPELL_SHA_GAZE = 114646,
    SPELL_AGONY = 114571,
    SPELL_SHA_CORRUPTION_TRIAL = 115086,
    SPELL_INTENSITY = 113316,
    SPELL_INTENSITY_STACK = 113315,
    SPELL_ULTIMATE_POWER = 113309,
    SPELL_DISSIPATION = 113379,
    SPELL_SCROLL_FLOOR = 107350,
    SPELL_JADE_ENERGY_2 = 111452,
    SPELL_SHA_BURNING = 111588,
    SPELL_SHA_EXPLOSION = 111579,
    SPELL_DEATH = 98391
};

// Where Lorewalker walks to tell either story, and where he faces when he gets there.
Position const StoryPath[2] =
{
    { 838.033f, -2480.518f, 176.744f },
    { 834.643f, -2490.361f, 179.897f }
};

constexpr float StoryFacing = 1.239f;
constexpr float SunFacing = 1.239f;
Position const OsongSummonPosition = { 842.752f, -2468.911f, 174.959f };
constexpr float TrialFoeSearch = 60.0f;
constexpr float TrialPartnerSearch = 50.0f;
constexpr float SunSearch = 100.0f;
constexpr float ShaVanishReach = 5.0f;
constexpr uint32 PointZao = 1;
constexpr uint8 IntensityToUltimatePower = 10;
}

// Lorewalker Stonestep never fights: he tells the story the Scroll's death picks (the instance's choice), then
// meditates and watches for a wipe. The encounter's state is the instance's.
struct boss_lorewalker_stonestep : public ScriptedAI
{
    explicit boss_lorewalker_stonestep(Creature* creature) : ScriptedAI(creature),
        instance(creature->GetInstanceScript()) { }

    void InitializeAI() override
    {
        if (instance->GetBossState(DATA_LOREWALKER) == DONE)
        {
            introDone = true;
            me->SetReactState(REACT_PASSIVE);
            DoCastSelf(SPELL_MEDITATION);
            return;
        }

        ScriptedAI::InitializeAI();
    }

    // At creation, and from the instance at a wipe: the story stops, and he goes home to wait for the next Scroll.
    // The intro plays once.
    void Reset() override
    {
        events.Reset();
        me->SetReactState(REACT_PASSIVE);
        if (me->GetExactDist2d(me->GetHomePosition()) > 1.0f)
            me->GetMotionMaster()->MoveTargetedHome();
        else
            DoCastSelf(SPELL_ROOT_SELF, true);
    }

    void JustReachedHome() override
    {
        if (instance->GetBossState(DATA_LOREWALKER) != DONE)
            DoCastSelf(SPELL_ROOT_SELF, true);
    }

    void DoAction(int32 action) override
    {
        switch (action)
        {
            case ACTION_LOREWALKER_SUNS:
                events.ScheduleEvent(EVENT_SUN_0, 500ms);
                break;
            case ACTION_LOREWALKER_TRIAL:
                events.ScheduleEvent(EVENT_STRIFE_0, 500ms);
                break;
            case ACTION_LOREWALKER_DONE:
                events.Reset();
                break;
            default:
                break;
        }
    }

    void MoveInLineOfSight(Unit* who) override
    {
        if (introDone || !who->IsPlayer())
            return;

        introDone = true;
        events.ScheduleEvent(EVENT_INTRO_0, 500ms);
    }

    void UpdateAI(uint32 diff) override
    {
        events.Update(diff);

        while (uint32 eventId = events.ExecuteEvent())
        {
            switch (eventId)
            {
                case EVENT_CHECK_WIPE:
                    if (IsWipe(me->GetMap()))
                    {
                        // The instance takes back both stories and calls Reset, which ends this check.
                        instance->SetData(DATA_LOREWALKER_WIPE, 0);
                        return;
                    }
                    events.Repeat(1s);
                    break;
                case EVENT_INTRO_0:
                    Talk(SAY_INTRO_0);
                    events.ScheduleEvent(EVENT_INTRO_1, 8019ms);
                    break;
                case EVENT_INTRO_1:
                    Talk(SAY_INTRO_1);
                    events.ScheduleEvent(EVENT_INTRO_2, 16162ms);
                    break;
                case EVENT_INTRO_2:
                    Talk(SAY_INTRO_2);
                    events.ScheduleEvent(EVENT_INTRO_3, 9578ms);
                    break;
                case EVENT_INTRO_3:
                    Talk(SAY_INTRO_3);
                    break;
                case EVENT_SUN_0:
                    me->RemoveAurasDueToSpell(SPELL_ROOT_SELF);
                    Talk(SAY_ZAO_APPEARS_0);
                    events.ScheduleEvent(EVENT_SUN_1, 9641ms);
                    break;
                case EVENT_SUN_1:
                    Talk(SAY_ZAO_APPEARS_1);
                    me->GetMotionMaster()->MovePoint(0, StoryPath[0]);
                    events.ScheduleEvent(EVENT_SUN_2, 12220ms);
                    break;
                case EVENT_SUN_2:
                    Talk(SAY_ZAO_APPEARS_2);
                    me->GetMotionMaster()->MovePoint(0, StoryPath[1]);
                    events.ScheduleEvent(EVENT_SUN_3, 8280ms);
                    break;
                case EVENT_SUN_3:
                    me->SetFacingTo(StoryFacing);
                    instance->SetData(DATA_SUN, DONE);
                    if (Creature* zao = ObjectAccessor::GetCreature(*me, instance->GetGuidData(DATA_ZAO_GUID)))
                        if (zao->IsAIEnabled)
                            zao->AI()->DoAction(ACTION_ZAO_TALK);
                    events.ScheduleEvent(EVENT_SUN_4, 4214ms);
                    break;
                case EVENT_SUN_4:
                    DoCastSelf(SPELL_MEDITATION);
                    Talk(SAY_ZAO_APPEARS_4);
                    events.ScheduleEvent(EVENT_CHECK_WIPE, 1s);
                    break;
                case EVENT_STRIFE_0:
                    me->RemoveAurasDueToSpell(SPELL_ROOT_SELF);
                    Talk(SAY_STRIFE_0);
                    events.ScheduleEvent(EVENT_STRIFE_1, 8790ms);
                    break;
                case EVENT_STRIFE_1:
                    Talk(SAY_STRIFE_1);
                    me->GetMotionMaster()->MovePoint(0, StoryPath[0]);
                    events.ScheduleEvent(EVENT_STRIFE_2, 10780ms);
                    break;
                case EVENT_STRIFE_2:
                    Talk(SAY_STRIFE_2);
                    me->GetMotionMaster()->MovePoint(0, StoryPath[1]);
                    events.ScheduleEvent(EVENT_STRIFE_3, 9790ms);
                    break;
                case EVENT_STRIFE_3:
                    Talk(SAY_STRIFE_3);
                    me->SetFacingTo(StoryFacing);
                    events.ScheduleEvent(EVENT_STRIFE_4, 6480ms);
                    WakeTrialFoes();
                    break;
                case EVENT_STRIFE_4:
                    DoCastSelf(SPELL_MEDITATION);
                    Talk(SAY_STRIFE_4);
                    events.ScheduleEvent(EVENT_CHECK_WIPE, 1s);
                    break;
                default:
                    break;
            }
        }
    }

private:
    // The trial's foes turn on the group; Osong comes out to keep Peril busy.
    void WakeTrialFoes()
    {
        if (Creature* peril = me->FindNearestCreature(NPC_PERIL, TrialFoeSearch))
        {
            WakeTrialFoe(peril);
            if (Creature* osong = me->SummonCreature(NPC_OSONG, OsongSummonPosition))
                if (osong->IsAIEnabled)
                    osong->AI()->AttackStart(peril);
        }

        if (Creature* strife = me->FindNearestCreature(NPC_STRIFE, TrialFoeSearch))
            WakeTrialFoe(strife);
    }

    void WakeTrialFoe(Creature* foe)
    {
        foe->SetReactState(REACT_AGGRESSIVE);
        foe->RemoveUnitFlag(UNIT_FLAG_IMMUNE_TO_PC | UNIT_FLAG_NON_ATTACKABLE);
        instance->SendEncounterUnit(ENCOUNTER_FRAME_ENGAGE, foe);
    }

    InstanceScript* instance;
    bool introDone = false;
};

// One of Zao's five suns: rooted in the air, unselectable until the instance raises them, then it burns the group.
struct npc_sun : public ScriptedAI
{
    explicit npc_sun(Creature* creature) : ScriptedAI(creature) { }

    void InitializeAI() override
    {
        DoCastSelf(SPELL_SUN);
        DoCastSelf(SPELL_GROW_LOW);
        me->AddUnitState(UNIT_STATE_ROOT);
        me->SetDisableGravity(true);
        me->SetOrientation(SunFacing);
    }

    void DoAction(int32 action) override
    {
        if (action != ACTION_SUN_FIGHT)
            return;

        me->RemoveUnitFlag(UNIT_FLAG_NOT_SELECTABLE);
        events.ScheduleEvent(EVENT_SUNFIRE_RAYS, 2s);
    }

    void UpdateAI(uint32 diff) override
    {
        events.Update(diff);

        if (events.ExecuteEvent() == EVENT_SUNFIRE_RAYS)
        {
            if (Unit* target = SelectTarget(SelectTargetMethod::Random, 0))
                me->CastSpell(target, SPELL_SUNFIRE_RAYS, true);

            events.ScheduleEvent(EVENT_SUNFIRE_RAYS, 2s, 5s);
        }
    }
};

// Zao Sunseeker shoots his suns until the last Haunting Sha falls; then the instance corrupts him and he shoots the
// group instead.
struct npc_zao : public ScriptedAI
{
    explicit npc_zao(Creature* creature) : ScriptedAI(creature), instance(creature->GetInstanceScript()), summons(me)
    { }

    void InitializeAI() override
    {
        isCorrupted = false;
        me->AddUnitState(UNIT_STATE_ROOT);
    }

    void JustSummoned(Creature* summon) override
    {
        summons.Summon(summon);
    }

    void EnterEvadeMode(EvadeReason why) override
    {
        ScriptedAI::EnterEvadeMode(why);
        summons.DespawnAll();
    }

    void JustDied(Unit* /*killer*/) override
    {
        instance->SetData(DATA_ZAO, DONE);
        instance->SendEncounterUnit(ENCOUNTER_FRAME_DISENGAGE, me);
        summons.DespawnAll();
    }

    void DoAction(int32 action) override
    {
        switch (action)
        {
            case ACTION_ZAO_TALK:
                Talk(SAY_ZAO_INTRO);
                events.ScheduleEvent(EVENT_ZAO_ATTACK, 1s);
                break;
            case ACTION_ZAO_COMBAT:
                events.Reset();
                events.ScheduleEvent(EVENT_ZAO_ENTER_COMBAT_1, 1s);
                break;
            case ACTION_ZAO_CORRUPTED:
                isCorrupted = true;
                break;
            default:
                break;
        }
    }

    void UpdateAI(uint32 diff) override
    {
        events.Update(diff);

        if (me->HasUnitState(UNIT_STATE_CASTING))
            return;

        while (uint32 eventId = events.ExecuteEvent())
        {
            switch (eventId)
            {
                case EVENT_ZAO_ENTER_COMBAT_1:
                    events.ScheduleEvent(EVENT_ZAO_ENTERS_COMBAT, 5500ms);
                    break;
                case EVENT_ZAO_ENTERS_COMBAT:
                    Talk(SAY_ZAO_AGGRO);
                    events.ScheduleEvent(EVENT_ZAO_ATTACK, 5s);
                    break;
                case EVENT_ZAO_ATTACK:
                    if (isCorrupted)
                    {
                        if (Unit* target = SelectTarget(SelectTargetMethod::Random, 0))
                            me->CastSpell(target, SPELL_HELLFIRE_ARROW, true);
                    }
                    else
                    {
                        std::list<Creature*> suns;
                        me->GetCreatureListWithEntryInGrid(suns, NPC_ZAO_SUN, SunSearch);
                        for (Creature* sun : suns)
                            DoCast(sun, SPELL_SHOOT_SUN);
                    }
                    events.ScheduleEvent(EVENT_ZAO_ATTACK, 3s);
                    break;
                default:
                    break;
            }
        }

        DoMeleeAttackIfReady();
    }

private:
    InstanceScript* instance;
    SummonList summons;
    bool isCorrupted = false;
};

// The sha a fallen sun lets out. It fights the group; once all five are dead the instance brings them back to fly to
// Zao, and each is gone within 5 yd of him: only the show, since the instance corrupts him itself (I14).
struct npc_haunting_sha : public ScriptedAI
{
    explicit npc_haunting_sha(Creature* creature) : ScriptedAI(creature), instance(creature->GetInstanceScript()) { }

    void IsSummonedBy(WorldObject* /*summoner*/) override
    {
        if (Creature* zao = Zao())
            if (zao->IsAIEnabled)
                zao->AI()->JustSummoned(me);
    }

    void Reset() override
    {
        events.Reset();
        flying = false;
        vanished = false;
    }

    void JustEngagedWith(Unit* /*who*/) override
    {
        events.ScheduleEvent(EVENT_HAUNTING_GAZE, 1s);
    }

    void DoAction(int32 action) override
    {
        if (action != ACTION_HAUNTING_SHA_FLY)
            return;

        Creature* zao = Zao();
        if (!zao)
        {
            Vanish();
            return;
        }

        flying = true;
        events.Reset();
        me->SetReactState(REACT_PASSIVE);
        me->SetDisableGravity(true);
        me->GetMotionMaster()->MovePoint(PointZao, zao->GetPosition(), FORCED_MOVEMENT_NONE, 0.0f, false);
    }

    void MovementInform(uint32 type, uint32 id) override
    {
        if (flying && type == POINT_MOTION_TYPE && id == PointZao)
            Vanish();
    }

    void JustDied(Unit* /*killer*/) override
    {
        if (!flying)
            instance->SetData(DATA_SUN_STATE, 1);
    }

    void UpdateAI(uint32 diff) override
    {
        if (flying)
        {
            Creature* zao = Zao();
            if (!zao || me->GetExactDist(zao) <= ShaVanishReach)
                Vanish();
            return;
        }

        if (!me->GetVictim())
            DoZoneInCombat();

        if (!UpdateVictim())
            return;

        events.Update(diff);

        if (me->HasUnitState(UNIT_STATE_CASTING))
            return;

        if (events.ExecuteEvent() == EVENT_HAUNTING_GAZE)
        {
            DoCastVictim(SPELL_SHA_GAZE);
            events.ScheduleEvent(EVENT_HAUNTING_GAZE, 2s);
        }

        DoMeleeAttackIfReady();
    }

private:
    Creature* Zao() const
    {
        return ObjectAccessor::GetCreature(*me, instance->GetGuidData(DATA_ZAO_GUID));
    }

    void Vanish()
    {
        if (vanished)
            return;

        vanished = true;
        me->DespawnOrUnsummon();
    }

    InstanceScript* instance;
    bool flying = false;
    bool vanished = false;
};

// Strife and Peril, the trial's two foes. Only players and their pets hurt them (Osong only keeps Peril busy); the
// first hurt starts Intensity on both. The first to die drops nothing: the second, whose death ends the story, holds
// Lorewalker's loot (F-B, I11).
struct npc_strife_peril : public ScriptedAI
{
    explicit npc_strife_peril(Creature* creature) : ScriptedAI(creature), instance(creature->GetInstanceScript()) { }

    void Reset() override
    {
        events.Reset();
        fighting = false;
        me->SetFaction(FACTION_MONSTER);
        DoCastSelf(SPELL_SHA_CORRUPTION_TRIAL);
    }

    void DamageTaken(Unit* attacker, uint32& damage, DamageEffectType /*damagetype*/,
        SpellSchoolMask /*damageSchoolMask*/) override
    {
        if (!attacker || !(attacker->IsPlayer() || attacker->IsPet()))
        {
            damage = 0;
            return;
        }

        if (fighting)
            return;

        TakeUpIntensity();
        if (Creature* partner = me->FindNearestCreature(me->GetEntry() == NPC_STRIFE ? NPC_PERIL : NPC_STRIFE,
            TrialPartnerSearch))
            if (partner->IsAIEnabled)
                partner->AI()->DoAction(ACTION_TRIAL_FOE_FIGHT);
    }

    void DoAction(int32 action) override
    {
        if (action == ACTION_TRIAL_FOE_FIGHT)
            TakeUpIntensity();
    }

    void JustEngagedWith(Unit* /*who*/) override
    {
        events.ScheduleEvent(EVENT_AGONY, 1s);
    }

    void JustDied(Unit* /*killer*/) override
    {
        me->RemoveAurasDueToSpell(SPELL_INTENSITY);
        instance->SendEncounterUnit(ENCOUNTER_FRAME_DISENGAGE, me);
        instance->SetData(DATA_TRIAL, DONE);

        // The core filled the loot and made the corpse lootable before this; the first foe's is emptied, not just
        // locked, so nothing that reads a corpse's loot finds a second set.
        if (instance->GetBossState(DATA_LOREWALKER) != DONE)
        {
            me->SetLootRecipient(nullptr);
            me->loot.clear();
        }
    }

    void UpdateAI(uint32 diff) override
    {
        if (!UpdateVictim())
            return;

        events.Update(diff);

        if (me->HasUnitState(UNIT_STATE_CASTING))
            return;

        if (events.ExecuteEvent() == EVENT_AGONY)
        {
            DoCastVictim(SPELL_AGONY);
            events.ScheduleEvent(EVENT_AGONY, 2s);
        }

        DoMeleeAttackIfReady();
    }

private:
    void TakeUpIntensity()
    {
        if (fighting || me->HasAura(SPELL_INTENSITY))
            return;

        fighting = true;
        DoCastSelf(SPELL_INTENSITY);
    }

    InstanceScript* instance;
    bool fighting = false;
};

// The Corrupted Scroll on the library floor: its death starts Lorewalker's story (the instance's OnUnitDeath).
struct npc_corrupted_scroll : public ScriptedAI
{
    explicit npc_corrupted_scroll(Creature* creature) : ScriptedAI(creature) { }

    void Reset() override
    {
        me->SetReactState(REACT_PASSIVE);
        me->SetRegeneratingHealth(false);
        DoCastSelf(SPELL_SCROLL_FLOOR);
        DoCastSelf(SPELL_JADE_ENERGY_2);
        DoCastSelf(SPELL_GROW_LOW);
    }

    void JustDied(Unit* /*killer*/) override
    {
        me->RemoveAllAuras();
        me->CastSpell(me, SPELL_SHA_BURNING, false);
        me->CastSpell(me, SPELL_SHA_EXPLOSION, false);
        me->CastSpell(me, SPELL_DEATH, false);
    }
};

// Intensity 113316 on Strife and Peril: a player's blow adds a stack of 113315, at most one between two of its
// 2 s ticks; a tick with no blow takes one back, or with none left brings Dissipation. The tenth stack becomes
// Ultimate Power.
class spell_tjs_intensity : public AuraScript
{
    PrepareAuraScript(spell_tjs_intensity);

    bool Validate(SpellInfo const* /*spellInfo*/) override
    {
        return ValidateSpellInfo({ SPELL_INTENSITY_STACK, SPELL_ULTIMATE_POWER, SPELL_DISSIPATION });
    }

    bool Load() override
    {
        if (Aura* stacks = GetUnitOwner()->GetAura(SPELL_INTENSITY_STACK))
            intensityStack = stacks->GetStackAmount();
        return true;
    }

    bool CheckProc(ProcEventInfo& eventInfo)
    {
        if (!canProc)
            return false;

        Unit* hit = eventInfo.GetActionTarget();
        if (hit && hit->HasAura(SPELL_ULTIMATE_POWER))
            return false;

        Unit* attacker = eventInfo.GetActor();
        return attacker && attacker->IsPlayer();
    }

    // AfterEffectProc: the core casts the proc's Intensity stack between OnEffectProc and AfterEffectProc.
    void HandleProc(AuraEffect const* /*aurEff*/, ProcEventInfo& /*eventInfo*/)
    {
        Unit* owner = GetUnitOwner();
        if (Aura* stacks = owner->GetAura(SPELL_INTENSITY_STACK))
        {
            intensityStack = stacks->GetStackAmount();
            if (intensityStack == IntensityToUltimatePower)
            {
                owner->RemoveAurasDueToSpell(SPELL_INTENSITY_STACK);
                owner->CastSpell(owner, SPELL_ULTIMATE_POWER, false);
            }
        }

        owner->RemoveAurasDueToSpell(SPELL_DISSIPATION);
        canProc = false;
    }

    void HandlePeriodic(AuraEffect const* /*aurEff*/)
    {
        PreventDefaultAction();

        if (canProc)
        {
            Unit* owner = GetUnitOwner();
            if (Aura* stacks = owner->GetAura(SPELL_INTENSITY_STACK))
            {
                if (intensityStack <= prevIntensityStack)
                {
                    stacks->ModStackAmount(-1);
                    if (intensityStack)
                        --intensityStack;
                    if (prevIntensityStack)
                        --prevIntensityStack;
                }
                else
                    prevIntensityStack = stacks->GetStackAmount();
            }
            else if (!owner->HasAura(SPELL_ULTIMATE_POWER))
                owner->CastSpell(owner, SPELL_DISSIPATION, false);
        }

        canProc = true;
    }

    void HandleRemove(AuraEffect const* /*aurEff*/, AuraEffectHandleModes /*mode*/)
    {
        Unit* owner = GetUnitOwner();
        owner->RemoveAurasDueToSpell(SPELL_INTENSITY_STACK);
        owner->RemoveAurasDueToSpell(SPELL_DISSIPATION);
        owner->RemoveAurasDueToSpell(SPELL_ULTIMATE_POWER);
    }

    void Register() override
    {
        DoCheckProc += AuraCheckProcFn(spell_tjs_intensity::CheckProc);
        AfterEffectProc += AuraEffectProcFn(spell_tjs_intensity::HandleProc, EFFECT_0, SPELL_AURA_PROC_TRIGGER_SPELL);
        OnEffectPeriodic += AuraEffectPeriodicFn(spell_tjs_intensity::HandlePeriodic, EFFECT_1,
            SPELL_AURA_PERIODIC_DUMMY);
        AfterEffectRemove += AuraEffectRemoveFn(spell_tjs_intensity::HandleRemove, EFFECT_1,
            SPELL_AURA_PERIODIC_DUMMY, AURA_EFFECT_HANDLE_REAL);
    }

    bool canProc = true;
    uint8 intensityStack = 0;
    uint8 prevIntensityStack = 0;
};

void RegisterLorewalker()
{
    RegisterJadeSerpentCreatureAI(boss_lorewalker_stonestep);
    RegisterJadeSerpentCreatureAI(npc_sun);
    RegisterJadeSerpentCreatureAI(npc_zao);
    RegisterJadeSerpentCreatureAI(npc_haunting_sha);
    RegisterJadeSerpentCreatureAI(npc_strife_peril);
    RegisterJadeSerpentCreatureAI(npc_corrupted_scroll);
    RegisterSpellScript(spell_tjs_intensity);
}
}
