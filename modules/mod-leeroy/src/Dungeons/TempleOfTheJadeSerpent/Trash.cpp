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
// Modified 2026-12 for leeroy from alexkulya/pandaria_5.4.8 e6b18fd2: boss_liu_flameheart.cpp and boss_lorewalker_stonestep.cpp.
// The THANKS file above is THANKS.md of alexkulya/pandaria_5.4.8 at e6b18fd2.
// Left out: the Serpent Warriors' parting line, a text our data does not have, and the combat state they took at their
// creation, which the core has no call for; the twin dragons door's state and Liu's summoning, which are the
// instance's (F-H 3), as are the courtyard's kill count and the library elites' corruption and pull to the Scroll.
// Not pandaria's: a Minion of Doubt or Lesser Sha turns only on a player within 15 yd (pandaria's test, as written,
// also sent an idle one after any unit in sight, at any range); the warriors' path keeps its first point (a spline's
// first point is where its walker stands) and nothing can hold them once they leave; a cast in progress holds the next.

#include "CreatureScript.h"
#include "GameObject.h"
#include "GameObjectAI.h"
#include "GameObjectScript.h"
#include "LeeroyTjsPolicy.h"
#include "MotionMaster.h"
#include "MoveSplineInit.h"
#include "ScriptedCreature.h"
#include "TempleOfTheJadeSerpent.h"

#include <array>

namespace Leeroy::Tjs
{
using namespace TjsPolicy;

namespace
{
enum Spells : uint32
{
    // The courtyard
    SPELL_SHADOW_OF_DOUBT = 110099,
    SPELL_SHATTERED_RESOLVE = 110125,
    SPELL_SHA_SCREECH = 122527,

    // The library
    SPELL_CLAW = 31289,
    SPELL_SERRATED_SLASH = 128051,
    SPELL_SHROUD_OF_GOLD = 88023,
    SPELL_SLOW = 31589,
    SPELL_AERIALISTS_KICK = 114805,
    SPELL_THROW_TORCH = 114803,
    SPELL_SONGBIRD_SERENADE = 114826,
    SPELL_BUBBLE_SPRAY = 114811
};

enum Events : uint32
{
    // The courtyard
    EVENT_SHADOW_OF_DOUBT = 1,
    EVENT_SHATTERED_RESOLVE,
    EVENT_SHA_SCREECH,

    // The library
    EVENT_CLAW,
    EVENT_SERRATED_SLASH,
    EVENT_SHROUD_OF_GOLD,
    EVENT_SLOW,
    EVENT_AERIALISTS_KICK,
    EVENT_THROW_TORCH,
    EVENT_SONGBIRD_SERENADE,
    EVENT_BUBBLE_SPRAY,
    EVENT_FISH_TALE_1,
    EVENT_FISH_TALE_2,
    EVENT_FISH_TALE_3
};

enum Texts : uint8
{
    SAY_FISH_0 = 0,
    SAY_FISH_1 = 1,
    SAY_FISH_2 = 2,
    SAY_FISH_3 = 3
};

// pandaria's "fix aggro through bridge": an untouched sha here leaves the players alone.
enum Areas : uint32
{
    AREA_TEMPLE = 5956,
    AREA_SCROLLKEEPERS_SANCTUM = 6118
};

constexpr float ShaPlayerReach = 15.0f;
constexpr float ShaPlayerThreat = 100.0f;
constexpr float WarriorLeaveSpeed = 7.0f;

std::array<G3D::Vector3, 2> const WarriorLeavePath =
{ {
    { 937.553f, -2536.750f, 179.821f },
    { 955.057f, -2483.663f, 180.499f }
} };

// The courtyard's fights between creatures never end: a creature that is not a pet may scratch a foe at full health,
// but no more, and never kills it; the foe only takes its threat.
void ShieldFromCreatures(Creature* creature, Unit* attacker, uint32& damage)
{
    if (!attacker || !attacker->IsCreature() || attacker->ToCreature()->IsPet())
        return;

    if (creature->GetHealth() < creature->GetMaxHealth() || creature->GetHealth() <= damage)
    {
        damage = 0;
        creature->GetThreatMgr().AddThreat(attacker, 0.0f);
    }
}

// Each foe here fights on its own timers, one cast at a time.
struct TempleFoeAI : public ScriptedAI
{
    using ScriptedAI::ScriptedAI;

    void Reset() override
    {
        events.Reset();
    }

    void UpdateAI(uint32 diff) override
    {
        if (!UpdateVictim())
            return;

        events.Update(diff);
        while (!me->HasUnitState(UNIT_STATE_CASTING))
        {
            uint32 const eventId = events.ExecuteEvent();
            if (!eventId)
                break;

            ExecuteEvent(eventId);
        }

        DoMeleeAttackIfReady();
    }

    virtual void ExecuteEvent(uint32 eventId) = 0;
};

// The Minions of Doubt and Lesser Shas take a player within 15 yd from whatever they fight.
struct CourtyardShaAI : public TempleFoeAI
{
    using TempleFoeAI::TempleFoeAI;

    void Reset() override
    {
        TempleFoeAI::Reset();
        targeted = false;
    }

    void DamageTaken(Unit* attacker, uint32& damage, DamageEffectType /*damagetype*/,
        SpellSchoolMask /*damageSchoolMask*/) override
    {
        ShieldFromCreatures(me, attacker, damage);
    }

    void MoveInLineOfSight(Unit* who) override
    {
        if (!who->IsPlayer() || !me->IsWithinDistInMap(who, ShaPlayerReach))
            return;

        Unit const* victim = me->GetVictim();
        if (me->IsInCombat() && (!victim || victim->IsPlayer()))
            return;

        uint32 const area = me->GetAreaId();
        if (!targeted && (area == AREA_SCROLLKEEPERS_SANCTUM || area == AREA_TEMPLE))
            return;

        targeted = true;
        me->GetThreatMgr().ResetAllThreat();
        me->GetThreatMgr().AddThreat(who, ShaPlayerThreat);
        AttackStart(who);
    }

    bool targeted = false;
};

// The Serpent Warriors hold the courtyard against the Sha's creatures and walk off once their fight is over.
struct npc_lie_flameheart_trash_base_ai : public ScriptedAI
{
    using ScriptedAI::ScriptedAI;

    void InitializeAI() override
    {
        me->SetReactState(REACT_AGGRESSIVE);
    }

    bool CanAIAttack(Unit const* who) const override
    {
        return who->GetEntry() != NPC_LIU_FLAMEHEART && who->GetEntry() != NPC_YU_LON;
    }

    void DamageTaken(Unit* attacker, uint32& damage, DamageEffectType /*damagetype*/,
        SpellSchoolMask /*damageSchoolMask*/) override
    {
        ShieldFromCreatures(me, attacker, damage);
    }

    // Their first evade is their last: their own, or the instance's before Liu comes. It ends their fights on both
    // sides and lets no creature start another. The core never evades a creature that someone has on its threat list,
    // so a warrior Liu or Yu'lon attacked would stay, and hold Liu in her fight after a wipe.
    // A spline's first point is where its walker stands (MoveSplineInit::Launch overwrites it), so the path starts
    // there and keeps both of pandaria's points.
    void EnterEvadeMode(EvadeReason /*why*/) override
    {
        if (!WarriorLeaves(me->IsAlive(), leaving))
            return;

        leaving = true;
        me->SetReactState(REACT_PASSIVE);
        me->SetImmuneToNPC(true);
        me->CombatStop(true);
        me->GetMotionMaster()->Clear();

        Movement::PointsArray path = { G3D::Vector3(me->GetPositionX(), me->GetPositionY(), me->GetPositionZ()) };
        path.insert(path.end(), WarriorLeavePath.begin(), WarriorLeavePath.end());
        Movement::MoveSplineInit init(me);
        init.MovebyPath(path);
        init.SetSmooth();
        init.SetVelocity(WarriorLeaveSpeed);
        me->DespawnOrUnsummon(Milliseconds(init.Launch()), Seconds(YEAR));
    }

    bool leaving = false;
};

struct npc_minion_of_doubt : public CourtyardShaAI
{
    using CourtyardShaAI::CourtyardShaAI;

    void Reset() override
    {
        CourtyardShaAI::Reset();
        playerHit = false;
    }

    // Its spells start at the first blow a player deals it.
    void DamageTaken(Unit* attacker, uint32& damage, DamageEffectType damagetype, SpellSchoolMask damageSchoolMask)
        override
    {
        CourtyardShaAI::DamageTaken(attacker, damage, damagetype, damageSchoolMask);
        if (playerHit || !attacker || !attacker->IsPlayer())
            return;

        playerHit = true;
        events.ScheduleEvent(EVENT_SHADOW_OF_DOUBT, 2500ms, 8s);
        events.ScheduleEvent(EVENT_SHATTERED_RESOLVE, 4500ms, 12s);
    }

    // pandaria's CastInterrupted: a broken cast puts both spells off.
    void OnSpellFailed(SpellInfo const* /*spell*/) override
    {
        events.RescheduleEvent(EVENT_SHADOW_OF_DOUBT, 6s, 14500ms);
        events.RescheduleEvent(EVENT_SHATTERED_RESOLVE, 4500ms, 12s);
    }

    void ExecuteEvent(uint32 eventId) override
    {
        switch (eventId)
        {
            case EVENT_SHADOW_OF_DOUBT:
                me->CastSpell(me->GetVictim(), SPELL_SHADOW_OF_DOUBT, false);
                events.ScheduleEvent(EVENT_SHADOW_OF_DOUBT, 4s, 8s);
                break;
            case EVENT_SHATTERED_RESOLVE:
                me->CastSpell(me->GetVictim(), SPELL_SHATTERED_RESOLVE, false);
                events.ScheduleEvent(EVENT_SHATTERED_RESOLVE, 4500ms, 12s);
                break;
            default:
                break;
        }
    }

    bool playerHit = false;
};

struct npc_lesser_sha : public CourtyardShaAI
{
    using CourtyardShaAI::CourtyardShaAI;

    void JustEngagedWith(Unit* /*who*/) override
    {
        events.ScheduleEvent(EVENT_SHA_SCREECH, 2s);
    }

    void ExecuteEvent(uint32 eventId) override
    {
        if (eventId != EVENT_SHA_SCREECH)
            return;

        me->CastSpell(me->GetVictim(), SPELL_SHA_SCREECH, false);
        events.ScheduleEvent(EVENT_SHA_SCREECH, 4s, 7s);
    }
};

// The door to the courtyard stays active, as pandaria kept it. Its state is the instance's DoorData, and the instance
// summons Liu (F-H 3): a summon here would give her twice.
struct go_tjs_twin_dragons_door : public GameObjectAI
{
    explicit go_tjs_twin_dragons_door(GameObject* go) : GameObjectAI(go)
    {
        go->setActive(true);
    }
};

// The library's elites: the instance corrupts them at their creation and draws them to the Scroll's death; their own
// fight is all that is left here.
struct npc_nodding_tiger : public TempleFoeAI
{
    using TempleFoeAI::TempleFoeAI;

    void JustEngagedWith(Unit* /*who*/) override
    {
        events.ScheduleEvent(EVENT_CLAW, 2s);
    }

    void ExecuteEvent(uint32 eventId) override
    {
        if (eventId != EVENT_CLAW)
            return;

        me->CastSpell(me->GetVictim(), SPELL_CLAW, false);
        events.ScheduleEvent(EVENT_CLAW, 3s);
    }
};

struct npc_golden_beetle : public TempleFoeAI
{
    using TempleFoeAI::TempleFoeAI;

    void JustEngagedWith(Unit* /*who*/) override
    {
        events.ScheduleEvent(EVENT_SERRATED_SLASH, 2s);
        events.ScheduleEvent(EVENT_SHROUD_OF_GOLD, 4s);
        events.ScheduleEvent(EVENT_SLOW, 6s);
    }

    void ExecuteEvent(uint32 eventId) override
    {
        switch (eventId)
        {
            case EVENT_SERRATED_SLASH:
                me->CastSpell(me->GetVictim(), SPELL_SERRATED_SLASH, false);
                events.ScheduleEvent(EVENT_SERRATED_SLASH, 10s);
                break;
            case EVENT_SHROUD_OF_GOLD:
                me->CastSpell(me->GetVictim(), SPELL_SHROUD_OF_GOLD, false);
                events.ScheduleEvent(EVENT_SHROUD_OF_GOLD, 5s);
                break;
            case EVENT_SLOW:
                me->CastSpell(me->GetVictim(), SPELL_SLOW, false);
                events.ScheduleEvent(EVENT_SLOW, 15s);
                break;
            default:
                break;
        }
    }
};

struct npc_talking_fish : public TempleFoeAI
{
    using TempleFoeAI::TempleFoeAI;

    void JustEngagedWith(Unit* /*who*/) override
    {
        Talk(SAY_FISH_0);
        events.ScheduleEvent(EVENT_BUBBLE_SPRAY, 2s);
        events.ScheduleEvent(EVENT_FISH_TALE_1, 3s);
    }

    void ExecuteEvent(uint32 eventId) override
    {
        switch (eventId)
        {
            case EVENT_BUBBLE_SPRAY:
                me->CastSpell(me->GetVictim(), SPELL_BUBBLE_SPRAY, false);
                events.ScheduleEvent(EVENT_BUBBLE_SPRAY, 10s);
                break;
            case EVENT_FISH_TALE_1:
                Talk(SAY_FISH_1);
                events.ScheduleEvent(EVENT_FISH_TALE_2, 3500ms);
                break;
            case EVENT_FISH_TALE_2:
                Talk(SAY_FISH_2);
                events.ScheduleEvent(EVENT_FISH_TALE_3, 3s);
                break;
            case EVENT_FISH_TALE_3:
                Talk(SAY_FISH_3);
                break;
            default:
                break;
        }
    }
};

// Jiang 59547 and Xiang 65317.
struct npc_jiang_xiang : public TempleFoeAI
{
    using TempleFoeAI::TempleFoeAI;

    void JustEngagedWith(Unit* /*who*/) override
    {
        events.ScheduleEvent(EVENT_AERIALISTS_KICK, 2s);
        events.ScheduleEvent(EVENT_THROW_TORCH, 4s);
    }

    void ExecuteEvent(uint32 eventId) override
    {
        switch (eventId)
        {
            case EVENT_AERIALISTS_KICK:
                me->CastSpell(me->GetVictim(), SPELL_AERIALISTS_KICK, false);
                events.ScheduleEvent(EVENT_AERIALISTS_KICK, 10s);
                break;
            case EVENT_THROW_TORCH:
                me->CastSpell(me->GetVictim(), SPELL_THROW_TORCH, false);
                events.ScheduleEvent(EVENT_THROW_TORCH, 5s);
                break;
            default:
                break;
        }
    }
};

struct npc_songbird_queen : public TempleFoeAI
{
    using TempleFoeAI::TempleFoeAI;

    void JustEngagedWith(Unit* /*who*/) override
    {
        events.ScheduleEvent(EVENT_SONGBIRD_SERENADE, 2s);
    }

    void ExecuteEvent(uint32 eventId) override
    {
        if (eventId != EVENT_SONGBIRD_SERENADE)
            return;

        me->CastSpell(me->GetVictim(), SPELL_SONGBIRD_SERENADE, false);
        events.ScheduleEvent(EVENT_SONGBIRD_SERENADE, 10s);
    }
};
}

void RegisterTrash()
{
    RegisterJadeSerpentCreatureAI(npc_lie_flameheart_trash_base_ai);
    RegisterJadeSerpentCreatureAI(npc_minion_of_doubt);
    RegisterJadeSerpentCreatureAI(npc_lesser_sha);
    RegisterGameObjectAI(go_tjs_twin_dragons_door);
    RegisterJadeSerpentCreatureAI(npc_nodding_tiger);
    RegisterJadeSerpentCreatureAI(npc_golden_beetle);
    RegisterJadeSerpentCreatureAI(npc_talking_fish);
    RegisterJadeSerpentCreatureAI(npc_jiang_xiang);
    RegisterJadeSerpentCreatureAI(npc_songbird_queen);
}
}
