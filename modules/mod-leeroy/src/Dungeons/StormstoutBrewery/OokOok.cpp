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
// Modified 2026-12 for leeroy from alexkulya/pandaria_5.4.8 e6b18fd2: boss_ook_ook.cpp.
// The THANKS file above is THANKS.md of alexkulya/pandaria_5.4.8 at e6b18fd2.
// Left out: riding a barrel (decision 7), and Going Bananas's emote, which has no row in creature_text.
// Not pandaria's: his home is his DB spawn, the courtyard below his balcony, and the save says where he appears
// (decision 4); the fortieth hozen's death takes nobody out of combat; the first Ground Pound comes in the 8 to 14 s
// pandaria names, where a slip in its C++ always gives 14, and its hold lasts as long as its cast and its aura, not a
// timed 5 s; his barrels leave with his fight, and one roll keeps its heading; each barrel's burst is numbered for the
// log.

#include "Boss.h"
#include "../CppCompat.h"
#include "CreatureScript.h"
#include "InstanceScript.h"
#include "LeeroySbPolicy.h"
#include "Log.h"
#include "MotionMaster.h"
#include "Player.h"
#include "ScriptedCreature.h"
#include "SpellAuraEffects.h"
#include "SpellInfo.h"
#include "SpellScript.h"
#include "SpellScriptLoader.h"
#include "StormstoutBrewery.h"

#include <cmath>
#include <list>

namespace Leeroy::Sb
{
namespace
{
enum OokSpells : uint32
{
    SPELL_ROLLING_BARREL = 106647,
    SPELL_HOZEN_BLAST = 106769,
    SPELL_GROUND_POUND = 106807,
    SPELL_BREW_BLAST = 107016
};

enum OokEvents : uint32
{
    EVENT_GOING_BANANAS = 1,
    EVENT_GROUND_POUND,

    // A barrel
    EVENT_ROLL,
    EVENT_ARM
};

enum OokTexts : uint8
{
    SAY_JUMP = 0,
    SAY_AGGRO = 1,
    SAY_SPELL = 2,
    SAY_DEATH = 4
};

constexpr uint32 PointCourtyard = 1;
constexpr float BarrelReach = 150.0f;

Position const Balcony = { -751.381f, 1336.92f, 162.634f, 1.7768f };

// A Ground Pound, from the start of its cast to its last pulse: he stands, faces one way and takes no swings.
void HoldPound(Creature* boss, bool held)
{
    HoldFacing(boss, held);
    boss->SetReactState(held ? REACT_PASSIVE : REACT_AGGRESSIVE);
}
}

struct boss_ook_ook : public Cpp::Appearing<SbBossAI>
{
    explicit boss_ook_ook(Creature* creature) : Appearing(creature, DATA_OOK_OOK) { }

    void OnAppear() override
    {
        me->setActive(true);
        bool const waits = OokOnAppear(SavedHozenSlain(*instance)) == OokPlace::Balcony;
        HoldFight(me, waits);
        if (waits)
            me->NearTeleportTo(Balcony.GetPositionX(), Balcony.GetPositionY(), Balcony.GetPositionZ(),
                Balcony.GetOrientation());
    }

    // The fortieth hozen is dead.
    void DoAction(int32 action) override
    {
        if (action != ACTION_OOK_JUMP || !me->IsImmuneToPC())
            return;

        Talk(SAY_JUMP);
        me->GetMotionMaster()->MoveJump(me->GetHomePosition(), 25.0f, 25.0f, PointCourtyard);
    }

    // Up there and in the air he is outside his room, so nobody can pull him before he lands.
    void MovementInform(uint32 type, uint32 id) override
    {
        if (type == EFFECT_MOTION_TYPE && id == PointCourtyard)
            HoldFight(me, false);
    }

    void JustEngagedWith(Unit* who) override
    {
        SbBossAI::JustEngagedWith(who);
        Talk(SAY_AGGRO);
        events.ScheduleEvent(EVENT_GOING_BANANAS, 2s);
        events.ScheduleEvent(EVENT_GROUND_POUND, 8s, 14s);
    }

    void EnterEvadeMode(EvadeReason why) override
    {
        SweepBarrels();
        SbBossAI::EnterEvadeMode(why);
    }

    void JustDied(Unit* /*killer*/) override
    {
        Talk(SAY_DEATH);
        SweepBarrels();
        _JustDied();
    }

    void ExecuteEvent(uint32 eventId) override
    {
        switch (eventId)
        {
            case EVENT_GOING_BANANAS:
                if (BananasDue(me->GetHealthPct(), me->GetAuraCount(SPELL_GOING_BANANAS)))
                {
                    DoCastSelf(SPELL_GOING_BANANAS);
                    Talk(SAY_SPELL);
                }
                events.Repeat(2s);
                break;
            case EVENT_GROUND_POUND:
                // Held first: a root stops a turn that has only begun.
                HoldPound(me, true);
                if (Unit* victim = me->GetVictim())
                    me->SetFacingTo(me->GetAngle(victim));
                if (DoCastSelf(SPELL_GROUND_POUND) != SPELL_CAST_OK)
                {
                    HoldPound(me, false);
                    events.Repeat(1s, 2s);
                    break;
                }
                Talk(SAY_SPELL);
                events.Repeat(10s, 14s);
                break;
            default:
                break;
        }
    }

    // A pound broken off in its cast never brings the aura that would let him go.
    void OnSpellFailed(SpellInfo const* spell) override
    {
        SbBossAI::OnSpellFailed(spell);
        if (spell->Id == SPELL_GROUND_POUND)
            HoldPound(me, false);
    }

private:
    // The hollerers' barrels, which are none of his summons.
    void SweepBarrels()
    {
        std::list<Creature*> barrels;
        me->GetCreatureListWithEntryInGrid(barrels, NPC_BARREL, BarrelReach);
        for (Creature* barrel : barrels)
            barrel->DespawnOrUnsummon();
    }
};

namespace
{
// A Rolling Barrel: straight on until it meets a member, Ook-Ook or a bunny at the wall, once it has rolled for 2 s.
struct npc_barrel : public ScriptedAI
{
    using ScriptedAI::ScriptedAI;

    // Hostile, so its blast reaches players, but nothing to fight.
    void InitializeAI() override
    {
        ScriptedAI::InitializeAI();
        me->SetReactState(REACT_PASSIVE);
        me->SetUnitFlag(UNIT_FLAG_NON_ATTACKABLE | UNIT_FLAG_NOT_SELECTABLE);
    }

    void IsSummonedBy(WorldObject* /*summoner*/) override
    {
        me->AddAura(SPELL_ROLLING_BARREL, me);
        me->SetSpeed(MOVE_WALK, 0.85f);
        me->SetSpeed(MOVE_RUN, 0.85f);
        heading = me->GetOrientation();
        events.ScheduleEvent(EVENT_ROLL, 1ms);
        events.ScheduleEvent(EVENT_ARM, 2s);
    }

    uint32 GetData(uint32 type) const override
    {
        return type == DATA_BLAST ? blast : 0;
    }

    void UpdateAI(uint32 diff) override
    {
        // One still in the air as the fight ended goes before it can burst.
        if (!HazardsLive(BossEncounter(me->GetInstanceScript(), DATA_OOK_OOK)))
        {
            me->DespawnOrUnsummon();
            return;
        }

        events.Update(diff);
        while (uint32 const eventId = events.ExecuteEvent())
        {
            if (eventId == EVENT_ARM)
                armed = true;
            else if (eventId == EVENT_ROLL)
            {
                me->GetMotionMaster()->MovePoint(0, me->GetPositionX() + 5.0f * std::cos(heading),
                    me->GetPositionY() + 5.0f * std::sin(heading), me->GetPositionZ());
                events.ScheduleEvent(EVENT_ROLL, 300ms);
            }
        }

        if (armed && Meets())
            Burst();
    }

private:
    bool Meets() const
    {
        if (me->SelectNearestPlayer(1.0f) || me->FindNearestCreature(NPC_BARREL_TOSS_BUNNY, 3.3f))
            return true;

        Creature const* ook = BySpawn(me->GetMap(), SPAWN_OOK_OOK);
        return ook && me->GetDistance(ook) < 3.0f;
    }

    // Both blasts of a burst carry its number, so a member caught by the two counts once.
    void Burst()
    {
        blast = NextCast();
        LOG_INFO("module.leeroy", "sb_barrel_blast cast={}", blast);
        DoCastSelf(SPELL_HOZEN_BLAST, true);
        DoCastSelf(SPELL_BREW_BLAST, true);
        me->KillSelf();
        me->DespawnOrUnsummon(1s);
    }

    float heading = 0.0f;
    uint32 blast = 0;
    bool armed = false;
};

// 106807: its three pulses, which the spell casts. He has been held since the cast began, and is let go as it ends.
class spell_ground_pound : public AuraScript
{
    PrepareAuraScript(spell_ground_pound);

    void Hold(AuraEffect const* /*aurEff*/, AuraEffectHandleModes /*mode*/)
    {
        if (Creature* boss = GetTarget()->ToCreature())
            HoldPound(boss, true);
    }

    void Release(AuraEffect const* /*aurEff*/, AuraEffectHandleModes /*mode*/)
    {
        if (Creature* boss = GetTarget()->ToCreature())
            HoldPound(boss, false);
    }

    void Register() override
    {
        AfterEffectApply += AuraEffectApplyFn(spell_ground_pound::Hold, EFFECT_0,
            SPELL_AURA_PERIODIC_TRIGGER_SPELL, AURA_EFFECT_HANDLE_REAL);
        AfterEffectRemove += AuraEffectRemoveFn(spell_ground_pound::Release, EFFECT_0,
            SPELL_AURA_PERIODIC_TRIGGER_SPELL, AURA_EFFECT_HANDLE_REAL);
    }
};
}

void RegisterOokOok()
{
    RegisterBreweryCreatureAI(boss_ook_ook);
    RegisterBreweryCreatureAI(npc_barrel);
    RegisterSpellScript(spell_ground_pound);
}
}
