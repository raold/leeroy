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
// Modified 2026-12 for leeroy from alexkulya/pandaria_5.4.8 e6b18fd2: boss_hoptallus.cpp.
// The THANKS file above is THANKS.md of alexkulya/pandaria_5.4.8 at e6b18fd2.
// Left out: Nibbler, the Bopper's hammer and its smash, the Clingers, the hopper stream before the fight (decision 7),
// and his lines, which have no rows in creature_text.
// Not pandaria's: his home is his DB spawn, the landing, and the save says where he appears (decision 4); the instance
// starts his intro (decision 10); C++ summons the Tracking Carrot, which circles him rather than the point it rose at;
// his adds are in the fight from their summon (decision 9), so one still up on the keg after 5 s goes though it fights.

#include "Boss.h"
#include "../CppCompat.h"
#include "CreatureScript.h"
#include "GameObject.h"
#include "InstanceScript.h"
#include "LeeroySbPolicy.h"
#include "Log.h"
#include "MotionMaster.h"
#include "Random.h"
#include "ScriptedCreature.h"
#include "SpellAuraEffects.h"
#include "SpellAuras.h"
#include "SpellInfo.h"
#include "SpellScript.h"
#include "SpellScriptLoader.h"
#include "StormstoutBrewery.h"

#include <array>
#include <cstddef>

namespace Leeroy::Sb
{
namespace
{
enum HoptallusSpells : uint32
{
    // Out of the keg
    SPELL_INTRO_SOUND = 106790,
    SPELL_KEG_SCENE = 114366,
    SPELL_EARTHQUAKE = 114928,

    SPELL_CARROT_BREATH = 112944,
    SPELL_FURLWIND = 112992,
    SPELL_SCREECH = 114367,

    // His adds
    SPELL_HOPPER_LOOK = 114284,
    SPELL_FUSE_BLINK = 114287,
    SPELL_LIT_FUSE = 114290,
    SPELL_EXPLOSIVE_BREW = 114291,
    SPELL_BOPPER_LOOK = 114530
};

enum HoptallusEvents : uint32
{
    EVENT_FURLWIND = 1,
    EVENT_CARROT_BREATH,
    EVENT_SCREECH,
    EVENT_HOPLINGS,
    EVENT_HOPPERS,

    // The carrot, and the adds
    EVENT_STEP,
    EVENT_STILL_UP,
    EVENT_EXPLODE
};

constexpr uint32 PointLanding = 1;
constexpr float CarrotZ = 162.784f;
constexpr float KegLedgeZ = 164.0f;

Position const Keg = { -725.09f, 1251.36f, 164.79f, 0.2586f };

// The five hoplings of a Screech, each with its place on the keg.
constexpr std::array<uint32, 5> Hoplings = { 59461, 56631, 59459, 59458, 59460 };
std::array<Position, 5> const HoplingSpots =
{ {
    { -719.31f, 1248.27f, 166.8f, 0.24f },
    { -719.95f, 1250.89f, 166.8f, 0.24f },
    { -720.66f, 1253.79f, 166.8f, 0.24f },
    { -721.25f, 1256.18f, 166.8f, 0.24f },
    { -721.94f, 1259.02f, 166.8f, 0.24f }
} };

// Its four hoppers', each explosive or a Bopper by chance.
std::array<Position, 4> const HopperSpots =
{ {
    { -726.70f, 1257.90f, 166.8f, 0.24f },
    { -720.86f, 1253.44f, 166.8f, 0.24f },
    { -726.86f, 1247.41f, 166.8f, 0.25f },
    { -719.38f, 1255.37f, 166.8f, 0.25f }
} };
}

struct boss_hoptallus : public Cpp::Appearing<SbBossAI>
{
    explicit boss_hoptallus(Creature* creature) : Appearing(creature, DATA_HOPTALLUS) { }

    void OnAppear() override
    {
        bool const waits = HoptallusOnAppear(SavedHoptallusIntro(*instance),
            BossEncounter(instance, DATA_HOPTALLUS)) == HoptallusPlace::Keg;
        HoldFight(me, waits);
        if (waits)
            me->NearTeleportTo(Keg.GetPositionX(), Keg.GetPositionY(), Keg.GetPositionZ(), Keg.GetOrientation());
    }

    // Out of the keg, and 8 s later into the fight with whoever is in his hall.
    void DoAction(int32 action) override
    {
        if (action != ACTION_HOPTALLUS_INTRO || !me->IsImmuneToPC())
            return;

        if (GameObject* keg = me->FindNearestGameObject(GO_SHAKING_KEG, 50.0f))
            keg->UseDoorOrButton();
        for (uint32 spell : { uint32(SPELL_KEG_SCENE), uint32(SPELL_INTRO_SOUND), uint32(SPELL_EARTHQUAKE) })
            DoCastSelf(spell, true);
        me->GetMotionMaster()->MoveJump(me->GetHomePosition(), 10.0f, 10.0f, PointLanding);
        me->m_Events.AddEventAtOffset([boss = me]()
        {
            HoldFight(boss, false);
            EngageRoom(boss, kHoptallusBoundary);
        }, 8s);
    }

    void MovementInform(uint32 type, uint32 id) override
    {
        if (type == EFFECT_MOTION_TYPE && id == PointLanding)
            me->HandleEmoteCommand(EMOTE_ONESHOT_ROAR);
    }

    void JustEngagedWith(Unit* who) override
    {
        SbBossAI::JustEngagedWith(who);
        events.ScheduleEvent(EVENT_SCREECH, 30s);
        events.ScheduleEvent(EVENT_FURLWIND, 10s, 16s);
        events.ScheduleEvent(EVENT_CARROT_BREATH, 15s, 30s);
    }

    // pandaria's clock stands still while he casts, breathes or spins. The room watch keeps its own.
    void UpdateAI(uint32 diff) override
    {
        bool const spins = me->HasAura(SPELL_FURLWIND);
        if (spins || me->HasAura(SPELL_CARROT_BREATH) || me->HasUnitState(UNIT_STATE_CASTING))
            events.DelayEvents(Milliseconds(diff));
        SetAutoAttackAllowed(!spins);
        SbBossAI::UpdateAI(diff);
    }

    void ExecuteEvent(uint32 eventId) override
    {
        switch (eventId)
        {
            case EVENT_FURLWIND:
                DoCastSelf(SPELL_FURLWIND);
                events.Repeat(40s, 50s);
                break;
            case EVENT_CARROT_BREATH:
            {
                summons.DespawnEntry(NPC_CARROT_BREATH_STALKER);
                Spot const spot = CarrotSpot(SpotOf(me), 0, false);
                if (Creature* carrot = me->SummonCreature(NPC_CARROT_BREATH_STALKER, spot.x, spot.y, CarrotZ))
                {
                    me->SetOrientation(me->GetAngle(carrot));
                    if (DoCast(carrot, SPELL_CARROT_BREATH) != SPELL_CAST_OK)
                    {
                        carrot->DespawnOrUnsummon();
                        events.Repeat(1s, 2s);
                        break;
                    }
                }
                events.Repeat(25s, 27s);
                break;
            }
            case EVENT_SCREECH:
                DoCastSelf(SPELL_SCREECH);
                events.ScheduleEvent(EVENT_HOPLINGS, 2s);
                events.ScheduleEvent(EVENT_HOPPERS, 4s);
                events.ScheduleEvent(EVENT_SCREECH, 30s);
                break;
            case EVENT_HOPLINGS:
                for (std::size_t i = 0; i < Hoplings.size(); ++i)
                    if (Creature* add = me->SummonCreature(Hoplings[i], HoplingSpots[i],
                        TEMPSUMMON_CORPSE_TIMED_DESPAWN, urand(2000, 5000)))
                        add->GetMotionMaster()->MoveJump(me->GetRandomNearPosition(10.0f), 15.0f, 15.0f);
                break;
            case EVENT_HOPPERS:
                for (Position const& spot : HopperSpots)
                    if (Creature* add = me->SummonCreature(urand(0, 1) ? NPC_EXPLOSIVE_HOPPER : NPC_HAMMER_BOPPER,
                        spot, TEMPSUMMON_CORPSE_TIMED_DESPAWN, urand(4000, 8000)))
                        add->GetMotionMaster()->MoveJump(me->GetRandomNearPosition(10.0f), 10.0f, 10.0f);
                break;
            default:
                break;
        }
    }

    // The carrot leaves with the breath, and with one broken off in its cast.
    void OnAuraRemove(AuraApplication* aurApp, AuraRemoveMode /*mode*/) override
    {
        if (aurApp->GetBase()->GetId() == SPELL_CARROT_BREATH)
            summons.DespawnEntry(NPC_CARROT_BREATH_STALKER);
    }

    void OnSpellFailed(SpellInfo const* spell) override
    {
        SbBossAI::OnSpellFailed(spell);
        if (spell->Id == SPELL_CARROT_BREATH)
            summons.DespawnEntry(NPC_CARROT_BREATH_STALKER);
    }
};

namespace
{
// The Tracking Carrot: round him, and he turns with it.
struct npc_carrot_breath_stalker : public ScriptedAI
{
    using ScriptedAI::ScriptedAI;

    void InitializeAI() override
    {
        ScriptedAI::InitializeAI();
        me->SetReactState(REACT_PASSIVE);
        me->SetCanFly(true);
        me->SetDisableGravity(true);
        clockwise = urand(0, 1);
        events.ScheduleEvent(EVENT_STEP, 1500ms);
    }

    void MovementInform(uint32 type, uint32 /*id*/) override
    {
        if (type == POINT_MOTION_TYPE)
            events.ScheduleEvent(EVENT_STEP, 100ms);
    }

    void UpdateAI(uint32 diff) override
    {
        events.Update(diff);
        if (events.ExecuteEvent() != EVENT_STEP)
            return;

        Creature* boss = BySpawn(me->GetMap(), SPAWN_HOPTALLUS);
        if (!boss)
            return;

        Spot const spot = CarrotSpot(SpotOf(boss), ++step, clockwise);
        me->GetMotionMaster()->MovePoint(0, spot.x, spot.y, CarrotZ, FORCED_MOVEMENT_NONE, 0.0f, 0.0f, false);
        boss->SetFacingTo(boss->GetAngle(me));
    }

    uint32 step = 0;
    bool clockwise = false;
};

// A Screech's adds: off the keg into the hall, and gone once they have nobody left to fight.
struct ScreechAddAI : public ScriptedAI
{
    using ScriptedAI::ScriptedAI;

    void InitializeAI() override
    {
        ScriptedAI::InitializeAI();
        me->AddAura(SPELL_HOPPER_LOOK, me);
        events.ScheduleEvent(EVENT_STILL_UP, 5s);
    }

    void EnterEvadeMode(EvadeReason /*why*/) override
    {
        me->DespawnOrUnsummon();
    }

    void UpdateAI(uint32 diff) override
    {
        events.Update(diff);
        while (uint32 const eventId = events.ExecuteEvent())
        {
            if (eventId != EVENT_STILL_UP)
                OnTimer(eventId);
            else if (me->GetPositionZ() > KegLedgeZ)
                me->DespawnOrUnsummon();
        }

        if (UpdateVictim())
            DoMeleeAttackIfReady();
    }

    virtual void OnTimer(uint32 /*eventId*/) { }
};

struct npc_sb_hopling : public ScreechAddAI
{
    using ScreechAddAI::ScreechAddAI;
};

struct npc_hammer_bopper : public ScreechAddAI
{
    using ScreechAddAI::ScreechAddAI;

    void InitializeAI() override
    {
        ScreechAddAI::InitializeAI();
        me->AddAura(SPELL_BOPPER_LOOK, me);
    }
};

struct npc_explosive_hopper : public ScreechAddAI
{
    using ScreechAddAI::ScreechAddAI;

    void JustEngagedWith(Unit* /*who*/) override
    {
        events.ScheduleEvent(EVENT_EXPLODE, 3s, 5s);
    }

    // The fuse is lit, and it keeps after its victim until the 5 s cast ends in the blast that kills it too.
    void OnTimer(uint32 eventId) override
    {
        if (eventId != EVENT_EXPLODE)
            return;

        LOG_INFO("module.leeroy", "sb_hopper_lit cast={}", NextCast());
        DoCastSelf(SPELL_LIT_FUSE, true);
        DoCastSelf(SPELL_FUSE_BLINK, true);
        DoCastSelf(SPELL_EXPLOSIVE_BREW);
        me->ClearUnitState(UNIT_STATE_CASTING);
    }
};

// 112944 on him: he stands and turns only with the carrot, and turns on his foes again as it ends.
class spell_carrot_breath : public AuraScript
{
    PrepareAuraScript(spell_carrot_breath);

    void Breathe(AuraEffect const* /*aurEff*/, AuraEffectHandleModes /*mode*/)
    {
        if (Creature* boss = GetTarget()->ToCreature())
        {
            HoldFacing(boss, true);
            boss->SetReactState(REACT_PASSIVE);
        }
    }

    void Stop(AuraEffect const* /*aurEff*/, AuraEffectHandleModes /*mode*/)
    {
        if (Creature* boss = GetTarget()->ToCreature())
        {
            HoldFacing(boss, false);
            boss->SetReactState(REACT_AGGRESSIVE);
        }
    }

    void Register() override
    {
        AfterEffectApply += AuraEffectApplyFn(spell_carrot_breath::Breathe, EFFECT_1,
            SPELL_AURA_PERIODIC_TRIGGER_SPELL, AURA_EFFECT_HANDLE_REAL);
        AfterEffectRemove += AuraEffectRemoveFn(spell_carrot_breath::Stop, EFFECT_1,
            SPELL_AURA_PERIODIC_TRIGGER_SPELL, AURA_EFFECT_HANDLE_REAL);
    }
};

// 112992: he spins as he chases, so the channel must not hold him.
class spell_furlwind : public AuraScript
{
    PrepareAuraScript(spell_furlwind);

    void Spin(AuraEffect const* /*aurEff*/, AuraEffectHandleModes /*mode*/)
    {
        GetTarget()->ClearUnitState(UNIT_STATE_CASTING);
    }

    void Register() override
    {
        AfterEffectApply += AuraEffectApplyFn(spell_furlwind::Spin, EFFECT_0, SPELL_AURA_PERIODIC_TRIGGER_SPELL,
            AURA_EFFECT_HANDLE_REAL);
    }
};
}

void RegisterHoptallus()
{
    RegisterBreweryCreatureAI(boss_hoptallus);
    RegisterBreweryCreatureAI(npc_carrot_breath_stalker);
    RegisterBreweryCreatureAI(npc_sb_hopling);
    RegisterBreweryCreatureAI(npc_hammer_bopper);
    RegisterBreweryCreatureAI(npc_explosive_hopper);
    RegisterSpellScript(spell_carrot_breath);
    RegisterSpellScript(spell_furlwind);
}
}
