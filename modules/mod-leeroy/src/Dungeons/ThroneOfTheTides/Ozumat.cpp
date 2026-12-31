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
// Modified 2026-12: an AzerothCore port of the Cataclysm Preservation Project's boss_ozumat.cpp.
// Left out: Ozumat's vehicle and its swim away, Neptulon's grab, the Behemoth's ride and shrink, and the completion
// achievement spell, which have no data here.
// Not CPP's: Ozumat holds still at O1 (LeeroyTottPolicy), within the floor's reach and untouchable until the waters
// are cleansed; Shadow Blast is a jump; Neptulon's gossip is written here; Ozumat's kill pays no XP, as the
// dungeon's XP is tuned on the three bosses who die; Neptulon leaves for good once Ozumat is beaten.

#include "Boss.h"
#include "CreatureScript.h"
#include "GameObject.h"
#include "LeeroyTottPolicy.h"
#include "Map.h"
#include "MotionMaster.h"
#include "MoveSpline.h"
#include "ObjectAccessor.h"
#include "Player.h"
#include "ScriptedCreature.h"
#include "ScriptedGossip.h"
#include "SpellAuraEffects.h"
#include "SpellInfo.h"
#include "SpellScript.h"
#include "SpellScriptLoader.h"
#include "ThroneOfTheTides.h"

#include <algorithm>
#include <cmath>
#include <list>

namespace Leeroy::Tott
{
namespace
{
enum Texts : uint8
{
    // Neptulon
    SAY_INTRO_1 = 0,
    SAY_INTRO_2 = 1,
    SAY_PURIFY_WATERS_1 = 2,
    SAY_PURIFY_WATERS_2 = 3,
    SAY_OZUMAT_RETURNED = 4,
    SAY_STUNNED = 5,
    SAY_WATERS_CLEANSED_1 = 6,
    SAY_WATERS_CLEANSED_2 = 7,
    SAY_ANNOUNCE_OZUMAT_VULNERABLE = 8
};

enum Spells : uint32
{
    // Neptulon
    SPELL_PURIFY = 76952,
    SPELL_PURE_WATER = 84037,
    SPELL_TIDAL_SURGE_1 = 76133,
    SPELL_TIDAL_SURGE_2 = 76155,
    SPELL_CLEAR_TIDAL_SURGE = 83909,

    // Ozumat
    SPELL_OZUMAT_GLOBE_IMPACT_PERIODIC = 83126,
    SPELL_BLIGHT_OF_OZUMAT = 83585,
    SPELL_BLIGHT_OF_OZUMAT_CHANNEL = 83672,
    SPELL_SUMMON_BLIGHT_OF_OZUMAT = 83606,
    SPELL_SUMMON_CHEST_VISUAL = 84074,

    // What the Blights of Ozumat leave on players
    SPELL_BLIGHT_PUDDLE_1 = 83561,
    SPELL_BLIGHT_PUDDLE_2 = 83608,

    // Phase 1 adds
    SPELL_CHARGE_TO_WINDOW = 83240,

    // Vicious Mindlasher
    SPELL_SHADOW_BOLT = 83914,
    SPELL_BRAIN_SPIKE = 83915,
    SPELL_VEIL_OF_SHADOW = 83926,

    // Unyielding Behemoth
    SPELL_SHADOW_BLAST = 83929,
    SPELL_SHADOW_BLAST_VISUAL = 83977,
    SPELL_SHADOW_BLAST_MISSILE = 83931,
    SPELL_BLIGHT_SPRAY = 83985,

    // Faceless Sapper
    SPELL_ENTANGLING_GRASP = 83463,

    // World Trigger (Friendly + Invis Man)
    SPELL_SUMMON_MURLOC_ADD_PERIODIC = 83357,
    SPELL_SUMMON_CASTER_ADD_PERIODIC = 83440,
    SPELL_SUMMON_KITE_ADD_PERIODIC = 83649,
    SPELL_SUMMON_LT_ADD_EFFECT = 83436
};

enum Events : uint32
{
    // Neptulon
    EVENT_TALK_INTRO = 1,
    EVENT_PURIFY,
    EVENT_APPLY_CASTER_PERIODIC,
    EVENT_CAST_LT_EFFECT,
    EVENT_TALK_PURIFY_2,
    EVENT_SUMMON_OZUMAT,
    EVENT_TALK_OZUMAT_RETURNED,
    EVENT_SUMMON_FACELESS_SAPPERS,
    EVENT_TALK_STUNNED,
    EVENT_APPLY_KITE_PERIODIC,
    EVENT_TIDAL_SURGE_1,
    EVENT_TIDAL_SURGE_2,
    EVENT_MAKE_OZUMAT_ATTACKABLE,
    EVENT_PURE_WATER,
    EVENT_RENEW_TIDAL_SURGE,
    EVENT_ENTER_PHASE_TWO,

    // Ozumat
    EVENT_GLOBE_IMPACT,
    EVENT_BLIGHT_OF_OZUMAT,
    EVENT_COMPLETE_ENCOUNTER,

    // Vicious Mindlasher
    EVENT_BRAIN_SPIKE,
    EVENT_VEIL_OF_SHADOW,
    EVENT_SHADOW_BOLT,

    // Unyielding Behemoth
    EVENT_BLIGHT_SPRAY,
    EVENT_SHADOW_BLAST,
    EVENT_SHADOW_BLAST_VISUAL,
    EVENT_FINISH_SHADOW_BLAST
};

enum Actions : int32
{
    // ACTION_CORAL_GARDEN_ENTERED = 1, in ThroneOfTheTides.h
    ACTION_COMPLETE_ENCOUNTER = 2,
    ACTION_START_ENCOUNTER = 3
};

enum Misc : uint32
{
    NPC_UNYIELDING_BEHEMOTH_LEAP_VEHICLE = 44949,
    GOSSIP_ACTION_START = GOSSIP_ACTION_INFO_DEF + 1
};

constexpr uint8 FacelessSappers = 3;
constexpr float PurifyMinZ = 265.42f;

Position const OzumatCombatTriggerPos = { -153.333f, 982.807f, 229.5483f, 2.792527f };
Position const WorldTriggerFriendlyPos = { -147.439f, 981.911f, 230.3853f, 0.0f };
Position const AddSpawnerPosLeft = { -65.9722f, 1031.8f, 257.2863f };
Position const WindowChargePos1 = { -95.2135f, 1014.13f, 253.908f };
Position const WindowChargePos2 = { -127.332f, 930.429f, 253.371f };
Position const GroundJumpPos1 = { -122.5607f, 1001.56f, 230.2997f };
Position const GroundJumpPos2 = { -137.7711f, 952.5314f, 231.0441f };
Position const NeptulonsCachePos = { -157.986f, 982.238f, 229.131f, 2.984498f };
float const NeptulonsCacheRot[4] = { 0.0f, 0.0f, 0.9969168f, 0.07846643f };

Position const OzumatAddSpawnerPositions[] =
{
    { -103.066f, 910.313f, 263.1674f, 2.164208f },
    { -65.9722f, 1031.8f,  257.2863f, 3.926991f }
};

Position const FacelessSapperPositions[FacelessSappers] =
{
    { -168.227f, 963.314f, 306.8248f, 0.4886922f },
    { -125.307f, 1004.49f, 306.9727f, 3.892084f },
    { -166.064f, 1005.38f, 307.5078f, 5.393067f }
};

// O1, facing the floor where Neptulon stands.
Position OzumatPosition()
{
    return { OzumatO1.x, OzumatO1.y, OzumatO1.z,
        std::atan2(NeptulonFloor.y - OzumatO1.y, NeptulonFloor.x - OzumatO1.x) };
}

// Phase 1 adds come through the windows, land, and go for Neptulon; the casters and the Behemoth for the group.
void AttackNeptulon(Creature* add)
{
    InstanceScript* instance = add->GetInstanceScript();
    Creature* neptulon = instance ? instance->GetCreature(DATA_NEPTULON) : nullptr;
    if (!neptulon || !add->IsAIEnabled)
        return;

    add->SetReactState(REACT_AGGRESSIVE);
    switch (add->GetEntry())
    {
        case NPC_UNYIELDING_BEHEMOTH:
        case NPC_VICIOUS_MINDLASHER:
        case NPC_BLIGHT_BEAST:
            add->AI()->DoZoneInCombat();
            break;
        default:
            add->AI()->AttackStart(neptulon);
            break;
    }
}

// Ozumat never fights in reach of melee nor dies: he holds at O1, untouchable until the waters are cleansed, and the
// blow that would kill him ends the encounter.
// He keeps TDB's CREATURE_FLAG_EXTRA_CANNOT_ENTER_COMBAT, as in CPP: never in combat, while his spells and the players'
// damage need none.
struct boss_ozumat : public BossAI
{
    explicit boss_ozumat(Creature* creature) : BossAI(creature, DATA_OZUMAT) { }

    // Not BossAI's: he arrives mid-encounter, and its reset would set the encounter back.
    void Reset() override
    {
        events.Reset();
        _beaten = false;
        me->SetReactState(REACT_PASSIVE);
        me->SetDisableGravity(true);
        me->SetControlled(true, UNIT_STATE_ROOT);
        HoldReach();
        events.ScheduleEvent(EVENT_GLOBE_IMPACT, 2s + 500ms);
        events.ScheduleEvent(EVENT_BLIGHT_OF_OZUMAT, 3s + 500ms);
    }

    // The encounter is Neptulon's to end.
    void EnterEvadeMode(EvadeReason /*why*/) override { }

    void DamageTaken(Unit* /*attacker*/, uint32& damage, DamageEffectType /*type*/, SpellSchoolMask /*school*/) override
    {
        if (!OzumatBeaten(me->GetHealth(), damage))
            return;

        damage = CappedDamage(me->GetHealth(), 1, damage);
        if (_beaten)
            return;

        _beaten = true;
        me->InterruptNonMeleeSpells(false);
        // The players go free with this blow, not at DONE three seconds on.
        for (uint32 aura : PlayerAuras(DATA_OZUMAT))
            instance->DoRemoveAurasDueToSpellOnPlayers(aura);

        if (Creature* neptulon = instance->GetCreature(DATA_NEPTULON))
            if (neptulon->IsAIEnabled)
                neptulon->AI()->DoAction(ACTION_COMPLETE_ENCOUNTER);

        if (GameObject* cache = me->SummonGameObject(GO_NEPTULONS_CACHE_NORMAL, NeptulonsCachePos.GetPositionX(),
            NeptulonsCachePos.GetPositionY(), NeptulonsCachePos.GetPositionZ(), NeptulonsCachePos.GetOrientation(),
            NeptulonsCacheRot[0], NeptulonsCacheRot[1], NeptulonsCacheRot[2], NeptulonsCacheRot[3], WEEK, true,
            GO_SUMMON_TIMED_DESPAWN))
            cache->RemoveGameObjectFlag(GO_FLAG_NOT_SELECTABLE);

        events.Reset();
        events.ScheduleEvent(EVENT_COMPLETE_ENCOUNTER, 3s);
    }

    void UpdateAI(uint32 diff) override
    {
        HoldReach();
        events.Update(diff);

        while (uint32 eventId = events.ExecuteEvent())
        {
            switch (eventId)
            {
                case EVENT_GLOBE_IMPACT:
                    DoCastSelf(SPELL_OZUMAT_GLOBE_IMPACT_PERIODIC);
                    break;
                case EVENT_BLIGHT_OF_OZUMAT:
                    DoCastSelf(SPELL_BLIGHT_OF_OZUMAT);
                    break;
                case EVENT_COMPLETE_ENCOUNTER:
                    Complete();
                    break;
                default:
                    break;
            }
        }
    }

private:
    // A scale change resets the reach; O1 needs it.
    void HoldReach()
    {
        if (std::fabs(me->GetCombatReach() - OzumatReach) > 0.01f)
            me->SetFloatValue(UNIT_FIELD_COMBATREACH, OzumatReach);
    }

    void Complete()
    {
        DoCastAOE(SPELL_SUMMON_CHEST_VISUAL, true);
        DoCastAOE(SPELL_CLEAR_TIDAL_SURGE, true);
        instance->SetBossState(DATA_OZUMAT, DONE);
        instance->instance->UpdateEncounterState(ENCOUNTER_CREDIT_KILL_CREATURE, BOSS_OZUMAT, me);
        if (IsHeroic())
            if (InstanceMap* map = instance->instance->ToInstanceMap())
                map->PermBindAllPlayers();

        if (Creature* neptulon = instance->GetCreature(DATA_NEPTULON))
        {
            instance->SendEncounterUnit(ENCOUNTER_FRAME_DISENGAGE, neptulon);
            neptulon->DespawnOrUnsummon(0ms, Seconds(YEAR));
        }

        me->DespawnOrUnsummon();
    }

    bool _beaten = false;
};

struct npc_ozumat_neptulonAI : public ScriptedAI
{
    explicit npc_ozumat_neptulonAI(Creature* creature) : ScriptedAI(creature),
        _instance(creature->GetInstanceScript()), _summons(creature) { }

    void AttackStart(Unit* /*who*/) override { }

    void Reset() override
    {
        // TDB's template keeps him out of combat: Ozumat's adds must be able to fight him.
        me->SetIsCombatDisallowed(false);
        _events.Reset();
        _deadSappers = 0;
        _friendlyTrigger.Clear();
        if (!_instance || _instance->GetBossState(DATA_OZUMAT) == DONE)
            return;

        _instance->SetBossState(DATA_OZUMAT, NOT_STARTED);
        me->SetNpcFlag(UNIT_NPC_FLAG_GOSSIP);
    }

    // Only the instance ends his fight: when every player is dead.
    void EnterEvadeMode(EvadeReason why) override
    {
        if (why != EVADE_REASON_OTHER)
            return;

        _EnterEvadeMode();
        Fail();
    }

    void JustDied(Unit* /*killer*/) override
    {
        Fail();
    }

    void DoAction(int32 action) override
    {
        switch (action)
        {
            case ACTION_CORAL_GARDEN_ENTERED:
                Talk(SAY_INTRO_1);
                _events.ScheduleEvent(EVENT_TALK_INTRO, 7s);
                break;
            case ACTION_START_ENCOUNTER:
                Start();
                break;
            case ACTION_COMPLETE_ENCOUNTER:
                for (ObjectGuid const& guid : _summons)
                    if (Creature* summon = ObjectAccessor::GetCreature(*me, guid))
                        if (summon->GetEntry() != BOSS_OZUMAT)
                            summon->DespawnOrUnsummon();

                _events.Reset();
                break;
            default:
                break;
        }
    }

    void SummonedCreatureDies(Creature* summon, Unit* /*killer*/) override
    {
        if (summon->GetEntry() != NPC_FACELESS_SAPPER || ++_deadSappers != FacelessSappers)
            return;

        if (Creature* trigger = ObjectAccessor::GetCreature(*me, _friendlyTrigger))
            trigger->RemoveAllAuras();

        if (Creature* ozumat = _instance->GetCreature(DATA_OZUMAT))
            ozumat->RemoveAurasDueToSpell(SPELL_BLIGHT_OF_OZUMAT);

        _summons.DespawnEntry(NPC_OZUMAT_ADD_SPAWNER);
        _events.ScheduleEvent(EVENT_TIDAL_SURGE_1, 2s + 500ms);
    }

    void SpellHit(Unit* /*caster*/, SpellInfo const* spell) override
    {
        if (spell->Id != SPELL_ENTANGLING_GRASP)
            return;

        me->RemoveAurasDueToSpell(SPELL_PURIFY);
        _events.RescheduleEvent(EVENT_TALK_STUNNED, 3s);
    }

    void JustSummoned(Creature* summon) override
    {
        _summons.Summon(summon);

        switch (summon->GetEntry())
        {
            case NPC_DEEP_MURLOC_INVADER:
            case NPC_VICIOUS_MINDLASHER:
            case NPC_UNYIELDING_BEHEMOTH:
            case NPC_BLIGHT_BEAST:
                summon->SetReactState(REACT_PASSIVE);
                summon->SetDisableGravity(true);
                summon->SetCorpseDelay(4);
                summon->m_Events.AddEventAtOffset([summon]() { summon->CastSpell(summon, SPELL_CHARGE_TO_WINDOW); },
                    summon->GetEntry() == NPC_BLIGHT_BEAST ? 2s + 400ms : 2s);
                break;
            case NPC_FACELESS_SAPPER:
                summon->SetReactState(REACT_PASSIVE);
                // Never in combat, so the core would give them a third of their health every two seconds.
                summon->SetRegeneratingHealth(false);
                summon->SetCorpseDelay(4);
                if (summon->IsAIEnabled)
                    summon->AI()->DoZoneInCombat();
                summon->GetMotionMaster()->MoveFall();
                summon->m_Events.AddEventAtOffset([summon]() { summon->CastSpell(summon, SPELL_ENTANGLING_GRASP); }, 3s);
                break;
            case NPC_OZUMAT_COMBAT_TRIGGER:
                summon->SetReactState(REACT_PASSIVE);
                if (summon->IsAIEnabled)
                    summon->AI()->DoZoneInCombat();
                break;
            case BOSS_OZUMAT:
                // Not immune to players: his blights must still reach them.
                summon->SetUnitFlag(UNIT_FLAG_NOT_SELECTABLE);
                // As the sappers: never in combat.
                summon->SetRegeneratingHealth(false);
                break;
            default:
                break;
        }
    }

    void UpdateAI(uint32 diff) override
    {
        _events.Update(diff);

        while (uint32 eventId = _events.ExecuteEvent())
        {
            switch (eventId)
            {
                case EVENT_TALK_INTRO:
                    Talk(SAY_INTRO_2);
                    break;
                case EVENT_PURIFY:
                    Talk(SAY_PURIFY_WATERS_1);
                    DoCastSelf(SPELL_PURIFY);
                    _events.ScheduleEvent(EVENT_TALK_PURIFY_2, 46s);
                    break;
                case EVENT_APPLY_CASTER_PERIODIC:
                    TriggerCasts(SPELL_SUMMON_CASTER_ADD_PERIODIC);
                    break;
                case EVENT_CAST_LT_EFFECT:
                    TriggerCasts(SPELL_SUMMON_LT_ADD_EFFECT);
                    break;
                case EVENT_TALK_PURIFY_2:
                    Talk(SAY_PURIFY_WATERS_2);
                    break;
                case EVENT_SUMMON_OZUMAT:
                    DoSummon(BOSS_OZUMAT, OzumatPosition());
                    break;
                case EVENT_TALK_OZUMAT_RETURNED:
                    Talk(SAY_OZUMAT_RETURNED);
                    break;
                case EVENT_SUMMON_FACELESS_SAPPERS:
                    for (Position const& pos : FacelessSapperPositions)
                        DoSummon(NPC_FACELESS_SAPPER, pos);
                    break;
                case EVENT_TALK_STUNNED:
                    Talk(SAY_STUNNED);
                    break;
                case EVENT_APPLY_KITE_PERIODIC:
                    TriggerCasts(SPELL_SUMMON_KITE_ADD_PERIODIC);
                    break;
                case EVENT_TIDAL_SURGE_1:
                    if (Creature* ozumat = _instance->GetCreature(DATA_OZUMAT))
                    {
                        ozumat->CastSpell(ozumat, SPELL_SUMMON_BLIGHT_OF_OZUMAT);
                        ozumat->CastSpell(ozumat, SPELL_BLIGHT_OF_OZUMAT_CHANNEL);
                    }

                    Talk(SAY_WATERS_CLEANSED_1);
                    DoCastAOE(SPELL_TIDAL_SURGE_1);
                    _events.ScheduleEvent(EVENT_TIDAL_SURGE_2, 3s + 200ms);
                    break;
                case EVENT_TIDAL_SURGE_2:
                    _instance->DoCastSpellOnPlayers(SPELL_TIDAL_SURGE_2);
                    _events.ScheduleEvent(EVENT_RENEW_TIDAL_SURGE, 500ms);
                    _events.ScheduleEvent(EVENT_MAKE_OZUMAT_ATTACKABLE, 5s + 500ms);
                    break;
                case EVENT_MAKE_OZUMAT_ATTACKABLE:
                    if (Creature* ozumat = _instance->GetCreature(DATA_OZUMAT))
                        ozumat->RemoveUnitFlag(UNIT_FLAG_NOT_SELECTABLE);

                    Talk(SAY_WATERS_CLEANSED_2);
                    Talk(SAY_ANNOUNCE_OZUMAT_VULNERABLE);
                    DoCastAOE(SPELL_PURE_WATER);
                    _events.ScheduleEvent(EVENT_PURE_WATER, 2s + 500ms);
                    break;
                case EVENT_PURE_WATER:
                    DoCastAOE(SPELL_PURE_WATER);
                    _events.Repeat(2s + 500ms);
                    break;
                case EVENT_RENEW_TIDAL_SURGE:
                    RenewTidalSurge();
                    _events.Repeat(500ms);
                    break;
                case EVENT_ENTER_PHASE_TWO:
                    _events.ScheduleEvent(EVENT_SUMMON_OZUMAT, 3s);
                    _events.ScheduleEvent(EVENT_TALK_OZUMAT_RETURNED, 200ms);
                    _events.ScheduleEvent(EVENT_SUMMON_FACELESS_SAPPERS, 4s + 500ms);
                    _events.ScheduleEvent(EVENT_APPLY_KITE_PERIODIC, 9s);
                    break;
                default:
                    break;
            }
        }
    }

private:
    void Start()
    {
        if (!_instance)
            return;

        EncounterState const state = _instance->GetBossState(DATA_OZUMAT);
        if (state == IN_PROGRESS || state == DONE)
            return;

        me->RemoveNpcFlag(UNIT_NPC_FLAG_GOSSIP);
        me->SetFacingTo(0.1396263f);
        _instance->SendEncounterUnit(ENCOUNTER_FRAME_ENGAGE, me, 1);
        _instance->SetBossState(DATA_OZUMAT, IN_PROGRESS);

        DoSummon(NPC_OZUMAT_COMBAT_TRIGGER, OzumatCombatTriggerPos);
        for (Position const& pos : OzumatAddSpawnerPositions)
            DoSummon(NPC_OZUMAT_ADD_SPAWNER, pos);

        if (Creature* trigger = DoSummon(NPC_WORLD_TRIGGER_FRIENDLY, WorldTriggerFriendlyPos))
        {
            _friendlyTrigger = trigger->GetGUID();
            trigger->CastSpell(trigger, SPELL_SUMMON_MURLOC_ADD_PERIODIC);
        }

        _events.CancelEvent(EVENT_TALK_INTRO);
        _events.ScheduleEvent(EVENT_PURIFY, 1s);
        _events.ScheduleEvent(EVENT_CAST_LT_EFFECT, 20s, 22s);
        _events.ScheduleEvent(EVENT_APPLY_CASTER_PERIODIC, 5s);
        _events.ScheduleEvent(EVENT_ENTER_PHASE_TWO, 1min + 36s);
    }

    // For a member raised since he cast it: a death takes the surge off.
    void RenewTidalSurge()
    {
        me->GetMap()->DoForAllPlayers([](Player* player)
        {
            if (!player->IsAlive() || player->HasAura(SPELL_TIDAL_SURGE_2))
                return;

            player->CastSpell(player, SPELL_TIDAL_SURGE_2, true);
            if (player->HasAura(SPELL_TIDAL_SURGE_2))
                LOG_INFO("module.leeroy", "tott_surge_renewed player={}", player->GetGUID().GetCounter());
        });
    }

    // Neptulon or the whole group dead: everything goes, and he is back with his gossip 30 seconds later.
    void Fail()
    {
        _summons.DespawnAll();
        _events.Reset();
        _instance->SendEncounterUnit(ENCOUNTER_FRAME_DISENGAGE, me);
        _instance->SetBossState(DATA_OZUMAT, FAIL);
        DoCastAOE(SPELL_CLEAR_TIDAL_SURGE);
        me->DespawnOrUnsummon(0ms, 30s);
    }

    void TriggerCasts(uint32 spell)
    {
        if (Creature* trigger = ObjectAccessor::GetCreature(*me, _friendlyTrigger))
            trigger->CastSpell(trigger, spell);
    }

    InstanceScript* _instance;
    SummonList _summons;
    EventMap _events;
    ObjectGuid _friendlyTrigger;
    uint8 _deadSappers = 0;
};

// Neptulon's gossip, written here: one option starts the encounter.
class npc_ozumat_neptulon : public CreatureScript
{
public:
    npc_ozumat_neptulon() : CreatureScript("npc_ozumat_neptulon") { }

    bool OnGossipHello(Player* player, Creature* creature) override
    {
        if (!creature->HasNpcFlag(UNIT_NPC_FLAG_GOSSIP))
            return true;

        AddGossipItemFor(player, GOSSIP_ICON_CHAT, "We are ready. Cleanse the waters, Neptulon.", GOSSIP_SENDER_MAIN,
            GOSSIP_ACTION_START);
        SendGossipMenuFor(player, DEFAULT_GOSSIP_MESSAGE, creature->GetGUID());
        return true;
    }

    bool OnGossipSelect(Player* player, Creature* creature, uint32 /*sender*/, uint32 action) override
    {
        CloseGossipMenuFor(player);
        if (action == GOSSIP_ACTION_START && creature->IsAIEnabled)
            creature->AI()->DoAction(ACTION_START_ENCOUNTER);

        return true;
    }

    CreatureAI* GetAI(Creature* creature) const override
    {
        return GetThroneOfTheTidesAI<npc_ozumat_neptulonAI>(creature);
    }
};

struct npc_ozumat_vicious_mindlasher : public ScriptedAI
{
    using ScriptedAI::ScriptedAI;

    void Reset() override
    {
        _events.Reset();
    }

    void AttackStart(Unit* who) override
    {
        if (who)
            AttackStartCaster(who, 20.0f);
    }

    void JustEngagedWith(Unit* /*who*/) override
    {
        _events.ScheduleEvent(EVENT_BRAIN_SPIKE, 44s, 45s);
        _events.ScheduleEvent(EVENT_VEIL_OF_SHADOW, 8s, 9s);
        _events.ScheduleEvent(EVENT_SHADOW_BOLT, 1ms);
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
                case EVENT_BRAIN_SPIKE:
                    DoCastAOE(SPELL_BRAIN_SPIKE);
                    break;
                case EVENT_VEIL_OF_SHADOW:
                    if (Unit* target = SelectTarget(SelectTargetMethod::Random, 0, 50.0f, true))
                        DoCast(target, SPELL_VEIL_OF_SHADOW);
                    break;
                case EVENT_SHADOW_BOLT:
                    if (Unit* target = me->GetVictim())
                        DoCast(target, SPELL_SHADOW_BOLT);
                    _events.Repeat(2s + 500ms);
                    break;
                default:
                    break;
            }

            if (me->HasUnitState(UNIT_STATE_CASTING))
                return;
        }
    }

private:
    EventMap _events;
};

// Shadow Blast: the Behemoth leaps up where its spell puts the leap point, and comes down five seconds later on
// Shadow Blast's missile.
struct npc_ozumat_unyielding_behemoth : public ScriptedAI
{
    using ScriptedAI::ScriptedAI;

    void Reset() override
    {
        _events.Reset();
    }

    void JustEngagedWith(Unit* /*who*/) override
    {
        _events.ScheduleEvent(EVENT_SHADOW_BLAST, 10s);
    }

    void JustSummoned(Creature* summon) override
    {
        if (summon->GetEntry() != NPC_UNYIELDING_BEHEMOTH_LEAP_VEHICLE)
            return;

        me->AttackStop();
        me->SetReactState(REACT_PASSIVE);
        me->SetDisableGravity(true);
        me->GetMotionMaster()->MoveJump(summon->GetPosition(), 10.0f, 10.0f);
        _events.ScheduleEvent(EVENT_SHADOW_BLAST_VISUAL, 1s + 200ms);
        _events.ScheduleEvent(EVENT_FINISH_SHADOW_BLAST, 6s);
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
                case EVENT_BLIGHT_SPRAY:
                    DoCastVictim(SPELL_BLIGHT_SPRAY);
                    break;
                case EVENT_SHADOW_BLAST:
                    DoCastAOE(SPELL_SHADOW_BLAST);
                    break;
                case EVENT_SHADOW_BLAST_VISUAL:
                    DoCastAOE(SPELL_SHADOW_BLAST_VISUAL);
                    break;
                case EVENT_FINISH_SHADOW_BLAST:
                    me->SetDisableGravity(false);
                    me->SetReactState(REACT_AGGRESSIVE);
                    if (Unit* victim = me->GetVictim())
                        AttackStart(victim);

                    _events.ScheduleEvent(EVENT_BLIGHT_SPRAY, 100ms);
                    break;
                default:
                    break;
            }
        }

        DoMeleeAttackIfReady();
    }

private:
    EventMap _events;
};

class spell_ozumat_charge_to_window : public SpellScript
{
    PrepareSpellScript(spell_ozumat_charge_to_window);

    void SetDest(SpellDestination& dest)
    {
        if (Unit* caster = GetCaster())
            dest.Relocate(caster->GetDistance(AddSpawnerPosLeft) < 1.0f ? WindowChargePos1 : WindowChargePos2);
    }

    void Register() override
    {
        OnDestinationTargetSelect += SpellDestinationTargetSelectFn(spell_ozumat_charge_to_window::SetDest, EFFECT_0,
            TARGET_DEST_NEARBY_ENTRY);
    }
};

class spell_ozumat_jump_to_ground : public SpellScript
{
    PrepareSpellScript(spell_ozumat_jump_to_ground);

    void SetDest(SpellDestination& dest)
    {
        if (Unit* caster = GetCaster())
            dest.Relocate(caster->GetDistance(WindowChargePos1) < 1.0f ? GroundJumpPos1 : GroundJumpPos2);
    }

    void DisableHover()
    {
        if (Unit* caster = GetCaster())
            caster->SetDisableGravity(false);
    }

    void AttackAfterLanding()
    {
        Creature* creature = GetCaster() ? GetCaster()->ToCreature() : nullptr;
        if (!creature)
            return;

        if (int32 const travel = creature->movespline->Duration())
            creature->m_Events.AddEventAtOffset([creature]() { AttackNeptulon(creature); }, Milliseconds(travel + 500));
    }

    void Register() override
    {
        OnDestinationTargetSelect += SpellDestinationTargetSelectFn(spell_ozumat_jump_to_ground::SetDest, EFFECT_0,
            TARGET_DEST_NEARBY_ENTRY);
        BeforeCast += SpellCastFn(spell_ozumat_jump_to_ground::DisableHover);
        AfterCast += SpellCastFn(spell_ozumat_jump_to_ground::AttackAfterLanding);
    }
};

class spell_ozumat_shadow_blast : public SpellScript
{
    PrepareSpellScript(spell_ozumat_shadow_blast);

    void SetDest(SpellDestination& dest)
    {
        dest.RelocateOffset({ 0.0f, 0.0f, 5.0f, 0.0f });
    }

    void Register() override
    {
        OnDestinationTargetSelect += SpellDestinationTargetSelectFn(spell_ozumat_shadow_blast::SetDest, EFFECT_0,
            TARGET_DEST_CASTER);
    }
};

class spell_ozumat_shadow_blast_aura : public AuraScript
{
    PrepareAuraScript(spell_ozumat_shadow_blast_aura);

    bool Validate(SpellInfo const* /*spellInfo*/) override
    {
        return ValidateSpellInfo({ SPELL_SHADOW_BLAST_MISSILE });
    }

    void AfterRemove(AuraEffect const* /*aurEff*/, AuraEffectHandleModes /*mode*/)
    {
        if (Unit* target = GetTarget())
            target->CastSpell(target, SPELL_SHADOW_BLAST_MISSILE);
    }

    void Register() override
    {
        AfterEffectRemove += AuraEffectRemoveFn(spell_ozumat_shadow_blast_aura::AfterRemove, EFFECT_1, SPELL_AURA_DUMMY,
            AURA_EFFECT_HANDLE_REAL);
    }
};

// Shadow Blast comes down where the Behemoth stands, on the floor.
class spell_ozumat_shadow_blast_missile : public SpellScript
{
    PrepareSpellScript(spell_ozumat_shadow_blast_missile);

    void SetDest(SpellDestination& dest)
    {
        Unit* caster = GetCaster();
        if (!caster)
            return;

        Position pos = caster->GetPosition();
        pos.m_positionZ = caster->GetFloorZ();
        dest.Relocate(pos);
    }

    void Register() override
    {
        OnDestinationTargetSelect += SpellDestinationTargetSelectFn(spell_ozumat_shadow_blast_missile::SetDest,
            EFFECT_0, TARGET_DEST_CASTER);
        OnDestinationTargetSelect += SpellDestinationTargetSelectFn(spell_ozumat_shadow_blast_missile::SetDest,
            EFFECT_1, TARGET_DEST_CASTER);
    }
};

// Blight of Ozumat: each pulse casts the spell its value names on whoever it hits.
class spell_ozumat_blight_of_ozumat : public SpellScript
{
    PrepareSpellScript(spell_ozumat_blight_of_ozumat);

    void HandleHit(SpellEffIndex /*effIndex*/)
    {
        if (Unit* caster = GetCaster())
            if (Unit* target = GetHitUnit())
                caster->CastSpell(target, uint32(GetEffectValue()), true);
    }

    void Register() override
    {
        OnEffectHitTarget += SpellEffectFn(spell_ozumat_blight_of_ozumat::HandleHit, EFFECT_0,
            SPELL_EFFECT_SCRIPT_EFFECT);
    }
};

// 83561 - Blight of Ozumat, each pulse of a phase 2 Blight: where several overlap, one of them marks a member.
class spell_ozumat_blight_puddle : public SpellScript
{
    PrepareSpellScript(spell_ozumat_blight_puddle);

    BlightPulse PulseOn(Unit* target)
    {
        Aura const* mark = target->GetAura(SPELL_BLIGHT_PUDDLE_1);
        return BlightPulseOn(mark != nullptr, mark && mark->GetCasterGUID() == GetCaster()->GetGUID(),
            mark ? uint32(mark->GetMaxDuration() - mark->GetDuration()) : 0);
    }

    void FilterTargets(std::list<WorldObject*>& targets)
    {
        targets.remove_if([this](WorldObject* object)
        {
            Unit* target = object->ToUnit();
            return target && PulseOn(target) == BlightPulse::LeavesOut;
        });
    }

    void Remember(SpellMissInfo /*missInfo*/)
    {
        _stacks = 0;
        if (Unit* target = GetHitUnit(); target && PulseOn(target) == BlightPulse::TakesOver)
        {
            Aura const* mark = target->GetAura(SPELL_BLIGHT_PUDDLE_1);
            _stacks = mark->GetStackAmount();
            _timer = mark->GetEffect(EFFECT_0)->GetPeriodicTimer();
        }
    }

    // The core has just put this Blight's new mark, of one stack, in place of the other's.
    void Carry()
    {
        if (Aura* mark = _stacks ? GetHitAura() : nullptr)
        {
            mark->ModStackAmount(_stacks);
            mark->GetEffect(EFFECT_0)->SetPeriodicTimer(_timer);
        }
    }

    void Register() override
    {
        OnObjectAreaTargetSelect += SpellObjectAreaTargetSelectFn(spell_ozumat_blight_puddle::FilterTargets, EFFECT_0,
            TARGET_UNIT_SRC_AREA_ENEMY);
        BeforeHit += BeforeSpellHitFn(spell_ozumat_blight_puddle::Remember);
        AfterHit += SpellHitFn(spell_ozumat_blight_puddle::Carry);
    }

    int32 _stacks = 0;
    int32 _timer = 0;
};

// Purify cleanses only up on the ledge where the adds come in.
class spell_ozumat_purify : public SpellScript
{
    PrepareSpellScript(spell_ozumat_purify);

    void FilterTargets(std::list<WorldObject*>& targets)
    {
        targets.remove_if([](WorldObject* object) { return object->GetPositionZ() < PurifyMinZ; });
    }

    void Register() override
    {
        OnObjectAreaTargetSelect += SpellObjectAreaTargetSelectFn(spell_ozumat_purify::FilterTargets, EFFECT_0,
            TARGET_UNIT_SRC_AREA_ENTRY);
    }
};
}

void RegisterOzumat()
{
    RegisterThroneOfTheTidesCreatureAI(boss_ozumat);
    new npc_ozumat_neptulon();
    RegisterThroneOfTheTidesCreatureAI(npc_ozumat_vicious_mindlasher);
    RegisterThroneOfTheTidesCreatureAI(npc_ozumat_unyielding_behemoth);
    RegisterSpellScript(spell_ozumat_charge_to_window);
    RegisterSpellScript(spell_ozumat_jump_to_ground);
    RegisterSpellAndAuraScriptPair(spell_ozumat_shadow_blast, spell_ozumat_shadow_blast_aura);
    RegisterSpellScript(spell_ozumat_shadow_blast_missile);
    RegisterSpellScript(spell_ozumat_blight_of_ozumat);
    RegisterSpellScript(spell_ozumat_blight_puddle);
    RegisterSpellScript(spell_ozumat_purify);
}
}
