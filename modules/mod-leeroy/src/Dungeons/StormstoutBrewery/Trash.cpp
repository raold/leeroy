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
// Modified 2026-12 for leeroy from alexkulya/pandaria_5.4.8 e6b18fd2: stormstout_brewery.cpp, the hollerers of boss_ook_ook.cpp, and Uncle Gao and the alementals of boss_yanzhu_the_uncasked.cpp.
// The THANKS file above is THANKS.md of alexkulya/pandaria_5.4.8 at e6b18fd2.
// Left out: the bouncers' Doorguard (the door does it), the brew's click, the wheat and dark brew finales, and Gao's
// waves, which are the instance's.
// Not pandaria's: no pack zone-pulls (decision 9), its creatures turn on whoever struck the first; the hollerers toss
// only in Ook-Ook's fight (decision 7); the party animals leave as scenery (decision 8); each dancer and trickster
// takes a brawler who has no illusion yet, and a brawler keeps the illusion through an evade; a Bubbling Alemental out
// of its target's sight closes in; a brew that is shot goes off once, and a spent brew stays gone (there it comes back
// after its respawn time).

#include "../CppCompat.h"
#include "Containers.h"
#include "CreatureScript.h"
#include "InstanceScript.h"
#include "LeeroySbPolicy.h"
#include "Log.h"
#include "MotionMaster.h"
#include "ObjectAccessor.h"
#include "Player.h"
#include "Random.h"
#include "ScriptedCreature.h"
#include "SpellAuraEffects.h"
#include "SpellAuras.h"
#include "SpellInfo.h"
#include "SpellScript.h"
#include "SpellScriptLoader.h"
#include "StormstoutBrewery.h"

#include <array>
#include <cmath>
#include <cstddef>
#include <list>

namespace Leeroy::Sb
{
namespace
{
enum TrashSpells : uint32
{
    // The dancers, the tricksters and the hollerers
    SPELL_SPLASH = 107030,
    SPELL_AQUATIC_ILLUSION = 107044,
    SPELL_BLAZING_SPARK = 107071,
    SPELL_FIERY_ILLUSION = 107175,
    SPELL_BARREL_TOSS = 106847,

    // The alementals
    SPELL_FIZZY_BOLT = 115650,
    SPELL_BREW_BOLT = 115652,
    SPELL_BUBBLING_BOLT = 116155,
    SPELL_FIZZY_CARBONATION = 116162,
    SPELL_CARBONATE_POOL = 116168
};

enum TrashEvents : uint32
{
    EVENT_FIREWORK = 1,
    EVENT_MOVE,
    EVENT_BIND,
    EVENT_BLAZING_SPARK,
    EVENT_BARREL_TOSS,
    EVENT_TALK,
    EVENT_BREW_BOLT,
    EVENT_CARBONATION,
    EVENT_BLOAT,
    EVENT_BLACKOUT,
    EVENT_BUBBLE_SHIELD,
    EVENT_FIZZ,

    // Uncle Gao and Chen
    EVENT_BREW,
    EVENT_NEXT_POT,
    EVENT_IN_PLACE,
    EVENT_GAO_KNEELS,
    EVENT_GAO_STANDS,
    EVENT_CHEN_CARE,
    EVENT_GAO_ANSWERS,
    EVENT_CHEN_COST,
    EVENT_GAO_RATS,
    EVENT_CHEN_VIRMEN,
    EVENT_CHEN_LEAVES,
    EVENT_GAO_LEAVES,
    EVENT_CHEN_FIRE,
    EVENT_GAO_LAST
};

enum TrashTexts : uint8
{
    SAY_ILLUSIONIST_DEATH = 0,

    // Uncle Gao: 0-2 are the waves'
    SAY_GAO_BOSS = 3,
    SAY_GAO_BOSS_DEATH = 4,
    SAY_GAO_OUTRO_1 = 5,
    SAY_GAO_OUTRO_2 = 6,
    SAY_GAO_OUTRO_3 = 7,
    SAY_GAO_OUTRO_4 = 8,
    SAY_GAO_OUTRO_5 = 9,
    SAY_GAO_OUTRO_6 = 10,

    // Chen, in the outro
    SAY_CHEN_CARE = 0,
    SAY_CHEN_COST = 1,
    SAY_CHEN_VIRMEN = 2,
    SAY_CHEN_FIRE = 3
};

constexpr std::array<uint32, 6> Hats = { 115762, 118916, 106655, 127852, 127853, 127854 };
constexpr std::array<uint32, 7> Fireworks = { 124556, 126169, 128313, 128314, 128316, 128317, 128318 };
constexpr std::array<uint32, 4> PartyEmotes = { EMOTE_ONESHOT_TALK, EMOTE_ONESHOT_CHEER, EMOTE_ONESHOT_EAT,
    EMOTE_ONESHOT_LAUGH };

constexpr float PartyPackReach = 15.0f;
constexpr float BrawlerPackReach = 60.0f;
constexpr float AlementalPackReach = 10.0f;
constexpr float BoltReach = 50.0f;
constexpr float BloatReach = 99.0f;

// The way out of the party, and down.
std::array<Position, 7> const PartyWay =
{ {
    { -766.20f, 1390.80f, 146.7f, 1.80f },
    { -775.55f, 1422.47f, 139.5f, 3.40f },
    { -801.81f, 1415.04f, 139.7f, 3.38f },
    { -814.90f, 1411.70f, 134.6f, 3.38f },
    { -811.60f, 1399.90f, 132.3f, 4.98f },
    { -804.40f, 1383.60f, 126.7f, 5.90f },
    { -783.20f, 1383.40f, 126.7f, 4.90f }
} };

// The Bubbling Alementals' round of the lower floor.
std::array<Position, 4> const AlementalWay =
{ {
    { -701.38f, 1176.61f, 139.64f, 6.21f },
    { -689.12f, 1161.46f, 139.64f, 5.39f },
    { -706.69f, 1152.15f, 139.64f, 2.49f },
    { -712.64f, 1169.57f, 139.64f, 1.77f }
} };

// Gao's second pot, then his way to his last place; Chen's way in, and his last place.
Position const GaoPot = { -676.96f, 1193.96f, 166.79f, 1.82f };
std::array<Position, 3> const GaoWay =
{ {
    { -703.3f, 1187.5f, 166.7f, 0.0f   },
    { -707.4f, 1189.8f, 166.7f, 0.0f   },
    { -709.6f, 1185.0f, 166.7f, 4.905f }
} };
Position const ChenEntry = { -673.7f, 1155.7f, 166.7f, 0.0f };
Position const ChenPlace = { -708.1f, 1180.2f, 166.7f, 1.832f };

enum Points : uint32
{
    POINT_POT = 101,
    POINT_YAN_ZHU,
    POINT_ENTRY,
    POINT_PLACE
};

// pandaria stands Gao and Chen 1.5 yd off Yan-Zhu's reach (10 yd, and their own 1.5), on their own side of him.
Position BesideYanZhu(Creature const* walker)
{
    constexpr float standOff = 13.0f;
    float const angle = std::atan2(walker->GetPositionY() - YanZhuSpot.GetPositionY(),
        walker->GetPositionX() - YanZhuSpot.GetPositionX());
    return Position(YanZhuSpot.GetPositionX() + standOff * std::cos(angle),
        YanZhuSpot.GetPositionY() + standOff * std::sin(angle), YanZhuSpot.GetPositionZ());
}

// The free creatures of the puller's entry within `reach` turn on whoever it fights.
void CallPack(Creature* puller, Unit* who, float reach)
{
    std::list<Creature*> pack;
    puller->GetCreatureListWithEntryInGrid(pack, puller->GetEntry(), reach);
    for (Creature* other : pack)
        if (other != puller && other->IsAlive() && !other->IsEngaged() && !other->IsInEvadeMode() &&
            other->IsAIEnabled)
        {
            other->AI()->DoAction(ACTION_PACK_CALLED);
            other->AI()->AttackStart(who);
        }
}

struct IntroLine
{
    uint32 speaker;
    uint8 text;
    Milliseconds after;
};

// What Auntie Stormstout's ghost and Chen say at the door, each line that long after the one before.
std::array<IntroLine, 13> const IntroLines =
{ {
    { SPAWN_AUNTIE, 0, 5000ms  },
    { SPAWN_CHEN,   0, 8000ms  },
    { SPAWN_AUNTIE, 1, 6000ms  },
    { SPAWN_CHEN,   1, 6000ms  },
    { SPAWN_AUNTIE, 2, 4500ms  },
    { SPAWN_CHEN,   2, 7400ms  },
    { SPAWN_AUNTIE, 3, 7000ms  },
    { SPAWN_CHEN,   3, 7000ms  },
    { SPAWN_AUNTIE, 4, 6500ms  },
    { SPAWN_CHEN,   4, 13000ms },
    { SPAWN_AUNTIE, 5, 5000ms  },
    { SPAWN_CHEN,   5, 4000ms  },
    { SPAWN_CHEN,   6, 7000ms  }
} };

// Each says the line they are asked for (DoAction, from 0) once its time is up, and asks for the next.
struct IntroTalkerAI : public ScriptedAI
{
    using ScriptedAI::ScriptedAI;

    void DoAction(int32 action) override
    {
        if (action < 0 || std::size_t(action) >= IntroLines.size())
            return;

        line = std::size_t(action);
        events.RescheduleEvent(EVENT_TALK, IntroLines[line].after);
    }

    void UpdateAI(uint32 diff) override
    {
        events.Update(diff);
        if (events.ExecuteEvent() != EVENT_TALK)
            return;

        Talk(IntroLines[line].text);
        std::size_t const next = line + 1;
        if (next < IntroLines.size())
            if (Creature* speaker = BySpawn(me->GetMap(), IntroLines[next].speaker))
                speaker->AI()->DoAction(int32(next));
    }

    std::size_t line = 0;
};

struct npc_auntie_stormstout : public IntroTalkerAI
{
    using IntroTalkerAI::IntroTalkerAI;
};

struct npc_chen_stormstout : public IntroTalkerAI
{
    using IntroTalkerAI::IntroTalkerAI;
};

// A dancer or a trickster hangs over a brawler and lends them its illusion. Any damage ends it, and its end takes half
// the brawler's health and sets them on whoever did it.
struct IllusionistAI : public ScriptedAI
{
    IllusionistAI(Creature* creature, uint32 brawlerEntry, float reach, uint32 illusion, SpellSchoolMask school)
        : ScriptedAI(creature), brawlerEntry(brawlerEntry), reach(reach), illusion(illusion), school(school) { }

    // A moment after it stands, once its brawler does too.
    void InitializeAI() override
    {
        ScriptedAI::InitializeAI();
        me->SetDisableGravity(true);
        me->SetReactState(REACT_PASSIVE);
        events.ScheduleEvent(EVENT_BIND, 400ms, 800ms);
    }

    void DamageTaken(Unit* /*attacker*/, uint32& damage, DamageEffectType /*damagetype*/,
        SpellSchoolMask /*damageSchoolMask*/) override
    {
        if (damage)
            damage = me->GetHealth();
    }

    void JustDied(Unit* killer) override
    {
        Creature* brawler = ObjectAccessor::GetCreature(*me, brawlerGUID);
        if (!brawler || !brawler->IsAlive())
            return;

        Talk(SAY_ILLUSIONIST_DEATH);
        // Out of the combat system: the dead one is nobody's foe.
        Unit::DealDamage(me, brawler, brawler->GetMaxHealth() / 2, nullptr, DIRECT_DAMAGE, school, nullptr, false,
            false, nullptr, true);
        if (killer && brawler->IsAlive() && !brawler->IsEngaged() && brawler->IsAIEnabled)
            brawler->AI()->AttackStart(killer);
    }

    void UpdateAI(uint32 diff) override
    {
        events.Update(diff);
        while (uint32 const eventId = events.ExecuteEvent())
        {
            if (eventId == EVENT_BIND)
                Bind();
            else
                OnTimer(eventId);
        }

        UpdateVictim();
    }

    virtual void OnTimer(uint32 /*eventId*/) { }

    void Bind()
    {
        std::list<Creature*> brawlers;
        me->GetCreatureListWithEntryInGrid(brawlers, brawlerEntry, reach);
        Creature* nearest = nullptr;
        for (Creature* brawler : brawlers)
            if (brawler->IsAlive() && !brawler->HasAura(illusion) &&
                (!nearest || me->GetDistance(brawler) < me->GetDistance(nearest)))
                nearest = brawler;

        if (!nearest)
            return;

        DoCast(nearest, illusion, true);
        brawlerGUID = nearest->GetGUID();
    }

    uint32 const brawlerEntry;
    float const reach;
    uint32 const illusion;
    SpellSchoolMask const school;
    ObjectGuid brawlerGUID;
};

struct npc_aqua_dancer : public IllusionistAI
{
    explicit npc_aqua_dancer(Creature* creature) : IllusionistAI(creature, NPC_SODDEN_HOZEN_BRAWLER, 30.0f,
        SPELL_AQUATIC_ILLUSION, SPELL_SCHOOL_MASK_FROST) { }

    void JustDied(Unit* killer) override
    {
        DoCastSelf(SPELL_SPLASH, true);
        IllusionistAI::JustDied(killer);
    }
};

struct npc_fiery_trickster : public IllusionistAI
{
    explicit npc_fiery_trickster(Creature* creature) : IllusionistAI(creature, NPC_INFLAMED_HOZEN_BRAWLER, 39.0f,
        SPELL_FIERY_ILLUSION, SPELL_SCHOOL_MASK_FIRE) { }

    void InitializeAI() override
    {
        IllusionistAI::InitializeAI();
        events.ScheduleEvent(EVENT_BLAZING_SPARK, 4s, 9s);
    }

    void OnTimer(uint32 eventId) override
    {
        if (eventId != EVENT_BLAZING_SPARK)
            return;

        DoCastSelf(SPELL_BLAZING_SPARK, true);
        events.ScheduleEvent(EVENT_BLAZING_SPARK, 6s, 11s);
    }
};

// 59605 and 56924, the dancers' and the tricksters' brawlers.
struct npc_controlled_hozen : public ScriptedAI
{
    using ScriptedAI::ScriptedAI;

    void JustEngagedWith(Unit* who) override
    {
        CallPack(me, who, BrawlerPackReach);
    }

    // The core's evade strips every aura.
    void EnterEvadeMode(EvadeReason why) override
    {
        uint32 illusion = 0;
        for (uint32 spell : { uint32(SPELL_AQUATIC_ILLUSION), uint32(SPELL_FIERY_ILLUSION) })
            if (me->HasAura(spell))
                illusion = spell;

        ScriptedAI::EnterEvadeMode(why);
        KeepIllusion(*me, illusion);
    }
};

struct npc_hozen_party_animal : public ScriptedAI
{
    using ScriptedAI::ScriptedAI;

    void Reset() override
    {
        if (leaving)
            return;

        called = false;
        events.Reset();
        events.ScheduleEvent(EVENT_FIREWORK, 2s, 28s);
        DoCastSelf(Acore::Containers::SelectRandomContainerElement(Hats));
    }

    void JustEngagedWith(Unit* who) override
    {
        events.CancelEvent(EVENT_FIREWORK);
        if (!called)
            CallPack(me, who, PartyPackReach);
    }

    // Decision 8: at the gate the ones still alive are scenery before they take a step. SetImmuneToPC ends their fights
    // with players, and nothing brings them back.
    void DoAction(int32 action) override
    {
        if (action == ACTION_PACK_CALLED)
            called = true;
        if (action != ACTION_ANIMAL_LEAVE || leaving)
            return;

        leaving = true;
        me->SetImmuneToPC(true);
        me->SetUnitFlag(UNIT_FLAG_NOT_SELECTABLE);
        me->SetReactState(REACT_PASSIVE);
        me->CombatStop(true);
        EngagementOver();
        me->ClearUnitState(UNIT_STATE_EVADE);
        me->HandleEmoteCommand(Acore::Containers::SelectRandomContainerElement(PartyEmotes));

        point = me->GetDistance(PartyWay[0]) > me->GetDistance(PartyWay[1]) ? 1 : 0;
        me->GetMotionMaster()->Clear(false);
        events.Reset();
        events.ScheduleEvent(EVENT_MOVE, 100ms);
        events.ScheduleEvent(EVENT_FIREWORK, 2s, 28s);
    }

    void EnterEvadeMode(EvadeReason why) override
    {
        if (!leaving)
            ScriptedAI::EnterEvadeMode(why);
    }

    void MovementInform(uint32 type, uint32 id) override
    {
        if (type != POINT_MOTION_TYPE || !leaving)
            return;

        point = id + 1;
        if (point < PartyWay.size())
            events.ScheduleEvent(EVENT_MOVE, 100ms);
        else
            me->DespawnOrUnsummon(0ms, Seconds(YEAR));
    }

    void UpdateAI(uint32 diff) override
    {
        events.Update(diff);
        while (uint32 const eventId = events.ExecuteEvent())
        {
            if (eventId == EVENT_MOVE)
                me->GetMotionMaster()->MovePoint(point, PartyWay[point]);
            else if (eventId == EVENT_FIREWORK)
            {
                DoCastSelf(Acore::Containers::SelectRandomContainerElement(Fireworks));
                events.ScheduleEvent(EVENT_FIREWORK, 2s, 28s);
            }
        }

        if (!leaving && UpdateVictim())
            DoMeleeAttackIfReady();
    }

    uint32 point = 0;
    bool called = false;
    bool leaving = false;
};

// Decision 7: the barrels roll only in Ook-Ook's fight, faster with each of his Going Bananas.
struct npc_hozen_hollerer : public ScriptedAI
{
    using ScriptedAI::ScriptedAI;

    void InitializeAI() override
    {
        ScriptedAI::InitializeAI();
        me->SetUnitFlag(UNIT_FLAG_NOT_SELECTABLE);
        events.ScheduleEvent(EVENT_BARREL_TOSS, 1s);
    }

    void UpdateAI(uint32 diff) override
    {
        events.Update(diff);
        if (events.ExecuteEvent() != EVENT_BARREL_TOSS)
            return;

        if (!HazardsLive(BossEncounter(me->GetInstanceScript(), DATA_OOK_OOK)))
        {
            tossing = false;
            events.ScheduleEvent(EVENT_BARREL_TOSS, 1s);
            return;
        }

        // pandaria's five are out of step by the time the fight starts, having tossed since they stood.
        if (!tossing)
        {
            tossing = true;
            events.ScheduleEvent(EVENT_BARREL_TOSS, 1s, 14s);
            return;
        }

        float const ahead = frand(5.0f, 10.0f);
        me->CastSpell(me->GetPositionX() + ahead * std::cos(me->GetOrientation()),
            me->GetPositionY() + ahead * std::sin(me->GetOrientation()), CourtyardZ, SPELL_BARREL_TOSS, false);

        Creature const* ook = BySpawn(me->GetMap(), SPAWN_OOK_OOK);
        switch (ook ? ook->GetAuraCount(SPELL_GOING_BANANAS) : 0)
        {
            case 0:
                events.ScheduleEvent(EVENT_BARREL_TOSS, 10s, 14s);
                break;
            case 1:
                events.ScheduleEvent(EVENT_BARREL_TOSS, 8s, 12s);
                break;
            case 2:
                events.ScheduleEvent(EVENT_BARREL_TOSS, 6s, 10s);
                break;
            default:
                events.ScheduleEvent(EVENT_BARREL_TOSS, 4s, 7s);
                break;
        }
    }

    static constexpr float CourtyardZ = 146.79f;
    bool tossing = false;
};

// The two at Ook-Ook's exit: once he is beaten they walk off and talk, the first his lines 0 and 2, the other 1 and 3.
struct npc_hozen_bouncer : public ScriptedAI
{
    using ScriptedAI::ScriptedAI;

    void InitializeAI() override
    {
        ScriptedAI::InitializeAI();
        me->SetReactState(REACT_PASSIVE);
        me->SetImmuneToPC(true);
    }

    void DoAction(int32 action) override
    {
        text = uint8(action);
        me->SetWalk(true);
        me->GetMotionMaster()->MovePoint(0, me->GetNearPosition(18.0f, 0.0f));
    }

    void MovementInform(uint32 type, uint32 /*id*/) override
    {
        if (type != POINT_MOTION_TYPE)
            return;

        me->SetFacingTo(1.83f);
        events.ScheduleEvent(EVENT_TALK, 4s * (text + 1));
    }

    void UpdateAI(uint32 diff) override
    {
        events.Update(diff);
        if (events.ExecuteEvent() != EVENT_TALK)
            return;

        Talk(text);
        if (text < 2)
            events.ScheduleEvent(EVENT_TALK, 5s);
        text += 2;
    }

    uint8 text = 0;
};

// Q8's form (a): any hit sets off its own aura 106787, which casts Spicy Explosion on the hozen round it.
struct npc_habanero_brew : public ScriptedAI
{
    using ScriptedAI::ScriptedAI;

    void InitializeAI() override
    {
        ScriptedAI::InitializeAI();
        me->SetReactState(REACT_PASSIVE);
        if (!me->HasAura(SPELL_HABANERO_INFUSED))
            me->AddAura(SPELL_HABANERO_INFUSED, me);
    }

    void JustDied(Unit* /*killer*/) override
    {
        me->DespawnOrUnsummon(1s, Seconds(YEAR));
    }

    void UpdateAI(uint32 /*diff*/) override { }
};

// The alementals, Gao's and the lower floor's: one cast at a time, and what one summons leaves with it.
struct AlementalAI : public ScriptedAI
{
    using ScriptedAI::ScriptedAI;

    void Reset() override
    {
        events.Reset();
        summons.DespawnAll();
    }

    void JustEngagedWith(Unit* who) override
    {
        Fight();
        CallPack(me, who, AlementalPackReach);
    }

    void JustSummoned(Creature* summon) override
    {
        summons.Summon(summon);
    }

    void SummonedCreatureDespawn(Creature* summon) override
    {
        summons.Despawn(summon);
    }

    void JustDied(Unit* /*killer*/) override
    {
        summons.DespawnAll();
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

            OnTimer(eventId);
        }

        Strike();
    }

    void CastRandom(uint32 spell, float reach)
    {
        if (Unit* target = SelectTarget(SelectTargetMethod::Random, 0, reach, true))
            DoCast(target, spell);
    }

    virtual void Fight() = 0;
    virtual void OnTimer(uint32 eventId) = 0;
    virtual void Strike()
    {
        DoMeleeAttackIfReady();
    }

    SummonList summons{ me };
};

struct npc_fizzy_alemental : public AlementalAI
{
    using AlementalAI::AlementalAI;

    void Fight() override
    {
        events.ScheduleEvent(EVENT_CARBONATION, 5s, 15s);
        events.ScheduleEvent(EVENT_BREW_BOLT, 4s, 11s);
    }

    void OnTimer(uint32 eventId) override
    {
        if (eventId == EVENT_CARBONATION)
        {
            CastRandom(SPELL_FIZZY_CARBONATION, BoltReach);
            events.ScheduleEvent(EVENT_CARBONATION, 1600ms, 10s);
        }
        else if (eventId == EVENT_BREW_BOLT)
        {
            CastRandom(SPELL_FIZZY_BOLT, BoltReach);
            events.ScheduleEvent(EVENT_BREW_BOLT, 6s, 14s);
        }
    }
};

struct npc_bloated_alemental : public AlementalAI
{
    using AlementalAI::AlementalAI;

    void Fight() override
    {
        events.ScheduleEvent(EVENT_BLOAT, 5s, 15s);
        events.ScheduleEvent(EVENT_BREW_BOLT, 4s, 11s);
    }

    void OnTimer(uint32 eventId) override
    {
        if (eventId == EVENT_BLOAT)
        {
            CastRandom(SPELL_BLOAT, BloatReach);
            events.ScheduleEvent(EVENT_BLOAT, 8s, 16s);
        }
        else if (eventId == EVENT_BREW_BOLT)
        {
            CastRandom(SPELL_BREW_BOLT, BoltReach);
            events.ScheduleEvent(EVENT_BREW_BOLT, 6s, 14s);
        }
    }
};

struct npc_stout_alemental : public AlementalAI
{
    using AlementalAI::AlementalAI;

    void Fight() override
    {
        events.ScheduleEvent(EVENT_BLACKOUT, 8s);
        events.ScheduleEvent(EVENT_BREW_BOLT, 4s, 11s);
    }

    void OnTimer(uint32 eventId) override
    {
        if (eventId == EVENT_BLACKOUT)
        {
            DoCastVictim(SPELL_BLACKOUT_BREW);
            events.ScheduleEvent(EVENT_BLACKOUT, 6s, 10s);
        }
        else if (eventId == EVENT_BREW_BOLT)
        {
            CastRandom(SPELL_BREW_BOLT, BoltReach);
            events.ScheduleEvent(EVENT_BREW_BOLT, 6s, 14s);
        }
    }
};

// It stands and throws its bolt at each swing, and closes in only on a target it can't throw at. The four of the lower
// floor walk a round until they fight; Gao's stand where they rise.
struct npc_bubbling_alemental : public AlementalAI
{
    using AlementalAI::AlementalAI;

    void InitializeAI() override
    {
        AlementalAI::InitializeAI();
        if (!me->IsSummon())
            walk.ScheduleEvent(EVENT_MOVE, 1500ms);
    }

    void Reset() override
    {
        AlementalAI::Reset();
        chasing = false;
        me->SetCombatMovement(false);
    }

    void JustEngagedWith(Unit* who) override
    {
        walk.Reset();
        me->GetMotionMaster()->Clear();
        AlementalAI::JustEngagedWith(who);
    }

    void JustReachedHome() override
    {
        if (!me->IsSummon())
            walk.RescheduleEvent(EVENT_MOVE, 1500ms);
    }

    void MovementInform(uint32 type, uint32 id) override
    {
        if (type != POINT_MOTION_TYPE || me->IsEngaged())
            return;

        point = (id + 1) % AlementalWay.size();
        walk.RescheduleEvent(EVENT_MOVE, 100ms, 200ms);
    }

    void UpdateAI(uint32 diff) override
    {
        walk.Update(diff);
        if (walk.ExecuteEvent() == EVENT_MOVE)
        {
            Position const& spot = AlementalWay[point];
            me->GetMotionMaster()->MovePoint(point, Position(spot.GetPositionX() + frand(-2.0f, 2.0f),
                spot.GetPositionY() + frand(-1.0f, 4.0f), spot.GetPositionZ()));
        }

        AlementalAI::UpdateAI(diff);
    }

    void Fight() override
    {
        events.ScheduleEvent(EVENT_BUBBLE_SHIELD, 5s);
    }

    // Two shields at a time, over it but in a melee member's reach; each one's end takes a stack of the aura.
    void OnTimer(uint32 eventId) override
    {
        if (eventId != EVENT_BUBBLE_SHIELD)
            return;

        for (uint32 shields = me->GetAuraCount(SPELL_BUBBLE_SHIELD); shields < 2; ++shields)
            if (me->SummonCreature(NPC_BUBBLE_SHIELD, me->GetPositionX() + frand(-1.5f, 1.5f),
                me->GetPositionY() + frand(-0.8f, 0.8f), me->GetPositionZ() + 3.0f, me->GetOrientation(),
                TEMPSUMMON_CORPSE_DESPAWN))
                me->AddAura(SPELL_BUBBLE_SHIELD, me);

        events.ScheduleEvent(EVENT_BUBBLE_SHIELD, 12s);
    }

    void Strike() override
    {
        Unit* victim = me->GetVictim();
        if (!victim)
            return;

        bool const throws = me->IsWithinLOSInMap(victim) && DoSpellAttackIfReady(SPELL_BUBBLING_BOLT);
        if (throws == chasing)
        {
            chasing = !throws;
            me->SetCombatMovement(chasing);
            if (chasing)
                me->GetMotionMaster()->MoveChase(victim);
            else
            {
                me->GetMotionMaster()->Clear();
                me->StopMoving();
            }
        }

        if (!throws)
            DoMeleeAttackIfReady();
    }

    EventMap walk;
    uint32 point = 0;
    bool chasing = false;
};

// 56746, where a Fizzy Alemental's Carbonation lands: it fizzes for 8 s.
struct npc_carbonate_trigger : public ScriptedAI
{
    using ScriptedAI::ScriptedAI;

    void InitializeAI() override
    {
        ScriptedAI::InitializeAI();
        me->SetReactState(REACT_PASSIVE);
        events.ScheduleEvent(EVENT_FIZZ, 100ms);
        me->DespawnOrUnsummon(8200ms);
    }

    void UpdateAI(uint32 diff) override
    {
        events.Update(diff);
        if (events.ExecuteEvent() == EVENT_FIZZ)
            DoCastSelf(SPELL_CARBONATE_POOL);
    }
};

// Gao only talks and walks: the waves are the instance's. He leads the outro, and Chen follows.
struct npc_uncle_gao : public ScriptedAI
{
    using ScriptedAI::ScriptedAI;

    void InitializeAI() override
    {
        ScriptedAI::InitializeAI();
        if (BossEncounter(me->GetInstanceScript(), DATA_YAN_ZHU) == Encounter::Done)
            events.ScheduleEvent(EVENT_IN_PLACE, 1s);
    }

    void DoAction(int32 action) override
    {
        switch (action)
        {
            case ACTION_GAO_WAVE_1:
                events.ScheduleEvent(EVENT_NEXT_POT, 20s);
                [[fallthrough]];
            case ACTION_GAO_WAVE_2:
            case ACTION_GAO_WAVE_3:
                Brew(uint8(action - ACTION_GAO_WAVE_1));
                break;
            case ACTION_GAO_BOSS:
                Brew(SAY_GAO_BOSS);
                break;
            case ACTION_GAO_OUTRO:
                events.Reset();
                me->ClearEmoteState();
                me->SetWalk(false);
                me->GetMotionMaster()->MovePoint(POINT_YAN_ZHU, BesideYanZhu(me));
                Talk(SAY_GAO_BOSS_DEATH);
                break;
            case ACTION_GAO_CHEN_ARRIVED:
                events.ScheduleEvent(EVENT_CHEN_CARE, 2400ms);
                events.ScheduleEvent(EVENT_GAO_ANSWERS, 8400ms);
                events.ScheduleEvent(EVENT_CHEN_COST, 18400ms);
                events.ScheduleEvent(EVENT_GAO_RATS, 23700ms);
                events.ScheduleEvent(EVENT_CHEN_VIRMEN, 26200ms);
                events.ScheduleEvent(EVENT_CHEN_LEAVES, 30200ms);
                events.ScheduleEvent(EVENT_GAO_LEAVES, 30300ms);
                break;
            default:
                break;
        }
    }

    void MovementInform(uint32 type, uint32 id) override
    {
        if (type != POINT_MOTION_TYPE)
            return;

        if (id == POINT_POT)
        {
            me->SetFacingTo(GaoPot.GetOrientation());
            events.ScheduleEvent(EVENT_BREW, 2s);
        }
        else if (id == POINT_YAN_ZHU)
        {
            me->SetStandState(UNIT_STAND_STATE_KNEEL);
            events.ScheduleEvent(EVENT_GAO_KNEELS, 3300ms);
            events.ScheduleEvent(EVENT_GAO_STANDS, 12200ms);
        }
        else if (id + 1 < GaoWay.size())
        {
            point = id + 1;
            events.ScheduleEvent(EVENT_MOVE, 100ms);
        }
        else
        {
            me->SetFacingTo(GaoWay.back().GetOrientation());
            events.ScheduleEvent(EVENT_CHEN_FIRE, 3400ms);
            events.ScheduleEvent(EVENT_GAO_LAST, 7200ms);
        }
    }

    void UpdateAI(uint32 diff) override
    {
        events.Update(diff);
        while (uint32 const eventId = events.ExecuteEvent())
            OnTimer(eventId);
    }

    void OnTimer(uint32 eventId)
    {
        switch (eventId)
        {
            case EVENT_IN_PLACE:
                me->NearTeleportTo(GaoWay.back().GetPositionX(), GaoWay.back().GetPositionY(),
                    GaoWay.back().GetPositionZ(), GaoWay.back().GetOrientation());
                break;
            case EVENT_BREW:
                me->SetEmoteState(EMOTE_STATE_USE_STANDING);
                break;
            case EVENT_NEXT_POT:
                me->ClearEmoteState();
                me->GetMotionMaster()->MovePoint(POINT_POT, GaoPot);
                break;
            case EVENT_GAO_KNEELS:
                Talk(SAY_GAO_OUTRO_1);
                break;
            case EVENT_GAO_STANDS:
                Talk(SAY_GAO_OUTRO_2);
                me->SetStandState(UNIT_STAND_STATE_STAND);
                TellChen(ACTION_CHEN_ENTER);
                break;
            case EVENT_CHEN_CARE:
                ChenSays(SAY_CHEN_CARE);
                break;
            case EVENT_GAO_ANSWERS:
                Talk(SAY_GAO_OUTRO_3);
                break;
            case EVENT_CHEN_COST:
                ChenSays(SAY_CHEN_COST);
                break;
            case EVENT_GAO_RATS:
                Talk(SAY_GAO_OUTRO_4);
                break;
            case EVENT_CHEN_VIRMEN:
                ChenSays(SAY_CHEN_VIRMEN);
                break;
            case EVENT_CHEN_LEAVES:
                TellChen(ACTION_CHEN_LEAVE);
                break;
            case EVENT_GAO_LEAVES:
                Talk(SAY_GAO_OUTRO_5);
                me->SetWalk(true);
                point = 0;
                events.ScheduleEvent(EVENT_MOVE, 100ms);
                break;
            case EVENT_MOVE:
                me->GetMotionMaster()->MovePoint(point, GaoWay[point]);
                break;
            case EVENT_CHEN_FIRE:
                ChenSays(SAY_CHEN_FIRE);
                break;
            case EVENT_GAO_LAST:
                Talk(SAY_GAO_OUTRO_6);
                break;
            default:
                break;
        }
    }

    // A line, then back to his brewing.
    void Brew(uint8 text)
    {
        Talk(text);
        events.ScheduleEvent(EVENT_BREW, 2100ms);
    }

    void TellChen(int32 action)
    {
        if (Creature* chen = BySpawn(me->GetMap(), SPAWN_CHEN_YANZHU))
            chen->AI()->DoAction(action);
    }

    void ChenSays(uint8 text)
    {
        if (Creature* chen = BySpawn(me->GetMap(), SPAWN_CHEN_YANZHU))
            chen->AI()->Talk(text);
    }

    uint32 point = 0;
};

// Chen 64361, unseen until Yan-Zhu is dead.
struct npc_chen_yanzhu : public ScriptedAI
{
    using ScriptedAI::ScriptedAI;

    void InitializeAI() override
    {
        ScriptedAI::InitializeAI();
        if (BossEncounter(me->GetInstanceScript(), DATA_YAN_ZHU) == Encounter::Done)
        {
            events.ScheduleEvent(EVENT_IN_PLACE, 1s);
            return;
        }

        me->SetVisible(false);
        me->RemoveNpcFlag(UNIT_NPC_FLAG_QUESTGIVER);
    }

    void DoAction(int32 action) override
    {
        if (action == ACTION_CHEN_ENTER)
        {
            me->SetVisible(true);
            me->SetNpcFlag(UNIT_NPC_FLAG_QUESTGIVER);
            me->SetWalk(false);
            me->GetMotionMaster()->MovePoint(POINT_ENTRY, ChenEntry);
        }
        else if (action == ACTION_CHEN_LEAVE)
        {
            me->SetWalk(true);
            me->GetMotionMaster()->MovePoint(POINT_PLACE, ChenPlace);
        }
    }

    void MovementInform(uint32 type, uint32 id) override
    {
        if (type != POINT_MOTION_TYPE)
            return;

        if (id == POINT_ENTRY)
            events.ScheduleEvent(EVENT_MOVE, 100ms);
        else if (id == POINT_YAN_ZHU)
        {
            if (Creature* gao = BySpawn(me->GetMap(), SPAWN_UNCLE_GAO))
                gao->AI()->DoAction(ACTION_GAO_CHEN_ARRIVED);
        }
        else if (id == POINT_PLACE)
            me->SetFacingTo(ChenPlace.GetOrientation());
    }

    void UpdateAI(uint32 diff) override
    {
        events.Update(diff);
        while (uint32 const eventId = events.ExecuteEvent())
        {
            if (eventId == EVENT_IN_PLACE)
                me->NearTeleportTo(ChenPlace.GetPositionX(), ChenPlace.GetPositionY(), ChenPlace.GetPositionZ(),
                    ChenPlace.GetOrientation());
            else if (eventId == EVENT_MOVE)
                me->GetMotionMaster()->MovePoint(POINT_YAN_ZHU, BesideYanZhu(me));
        }
    }
};

// 107205: a brew that has gone off is spent. Its targets are the data's: the hozen, by `conditions`.
class spell_spicy_explosion : public SpellScript
{
    PrepareSpellScript(spell_spicy_explosion);

    void Spend()
    {
        if (Creature* brew = GetCaster()->ToCreature())
        {
            brew->RemoveAurasDueToSpell(SPELL_HABANERO_INFUSED);
            brew->DespawnOrUnsummon(1s, Seconds(YEAR));
        }
    }

    void Register() override
    {
        AfterCast += SpellCastFn(spell_spicy_explosion::Spend);
    }
};

// A line for each member a fight's spell lands on, with the cast's number. A barrel's two blasts carry its burst's
// number and a spray's hits the spray's, and a spray's name its Bloat, who carries it and which of the two sprayed.
class spell_sb_hit : public SpellScript
{
    PrepareSpellScript(spell_sb_hit);

    void Landed()
    {
        Player const* member = GetHitPlayer();
        if (!member)
            return;

        Creature* caster = GetCaster()->ToCreature();
        CreatureAI const* ai = caster && caster->IsAIEnabled ? caster->AI() : nullptr;
        if (!cast && ai)
            cast = ai->GetData(DATA_BLAST);
        if (!cast)
            cast = NextCast();

        if (uint32 const bloat = ai ? ai->GetData(DATA_BLOAT) : 0)
            LOG_INFO("module.leeroy", "sb_hit spell={} target={} cast={} bloat={} host={} stalker={}",
                GetSpellInfo()->Id, member->GetGUID().GetCounter(), cast, bloat, ai->GetData(DATA_BLOAT_HOST),
                ai->GetData(DATA_BLOAT_STALKER));
        else
            LOG_INFO("module.leeroy", "sb_hit spell={} target={} cast={}", GetSpellInfo()->Id,
                member->GetGUID().GetCounter(), cast);
    }

    void Register() override
    {
        AfterHit += SpellHitFn(spell_sb_hit::Landed);
    }

    uint32 cast = 0;
};

// 107135, a Fiery Trickster's patch on the ground: a line each time it lands on a member, with the patch's number.
class spell_sb_blazing_spark : public AuraScript
{
    PrepareAuraScript(spell_sb_blazing_spark);

    bool Load() override
    {
        patch = NextCast();
        return true;
    }

    void Landed(AuraEffect const* /*aurEff*/, AuraEffectHandleModes /*mode*/)
    {
        if (Player const* member = GetTarget()->ToPlayer())
            LOG_INFO("module.leeroy", "sb_hit spell={} target={} cast={}", uint32(SPELL_BLAZING_SPARK_AREA),
                member->GetGUID().GetCounter(), patch);
    }

    void Register() override
    {
        AfterEffectApply += AuraEffectApplyFn(spell_sb_blazing_spark::Landed, EFFECT_FIRST_FOUND, SPELL_AURA_ANY,
            AURA_EFFECT_HANDLE_REAL);
    }

    uint32 patch = 0;
};
}

void RegisterTrash()
{
    RegisterBreweryCreatureAI(npc_auntie_stormstout);
    RegisterBreweryCreatureAI(npc_chen_stormstout);
    RegisterBreweryCreatureAI(npc_aqua_dancer);
    RegisterBreweryCreatureAI(npc_fiery_trickster);
    RegisterBreweryCreatureAI(npc_controlled_hozen);
    RegisterBreweryCreatureAI(npc_hozen_party_animal);
    RegisterBreweryCreatureAI(npc_hozen_hollerer);
    RegisterBreweryCreatureAI(npc_hozen_bouncer);
    RegisterBreweryCreatureAI(npc_habanero_brew);
    RegisterBreweryCreatureAI(npc_fizzy_alemental);
    RegisterBreweryCreatureAI(npc_bloated_alemental);
    RegisterBreweryCreatureAI(npc_stout_alemental);
    RegisterBreweryCreatureAI(npc_bubbling_alemental);
    RegisterBreweryCreatureAI(npc_carbonate_trigger);
    RegisterBreweryCreatureAI(npc_uncle_gao);
    RegisterBreweryCreatureAI(npc_chen_yanzhu);
    RegisterSpellScript(spell_spicy_explosion);
    RegisterSpellScript(spell_sb_hit);
    RegisterSpellScript(spell_sb_blazing_spark);
}
}
