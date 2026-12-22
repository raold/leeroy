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
// Modified 2026-12 for leeroy from alexkulya/pandaria_5.4.8 e6b18fd2: boss_liu_flameheart.cpp.
// The THANKS file above is THANKS.md of alexkulya/pandaria_5.4.8 at e6b18fd2.
// Left out: the courtyard's trash and the twin dragons door (Trash.cpp); Liu's writes of her own state and the door's,
// which BossAI and the instance's DoorData make (F-H); her line at the breath, a text group our data does not have.
// Not pandaria's: the breath kills Liu itself, for the policy's killer, where pandaria had her cast Quiet Suicide;
// Yu'lon's lethal hit, or her death by any other way, is the beaten blow, which takes the fight's auras off the
// players, stops Liu's waves and then puts out the Jade Fire (C6, M1); two guards on Liu finish a breath that never
// kills (I16) or never comes (N-M7); Yu'lon comes by a triggered cast and outlives Liu to fly off, and Liu's evade
// sends her away; no blow of the players' kills Liu once Yu'lon is due; Liu keeps the Sha's hold through a wipe; the
// flight paths keep their first point; with nobody alive to take her kill it waits for someone, checked each second,
// a guard then saying so rather than start a second wait (M2), and once Yu'lon is beaten nothing evades Liu (F-M).

#include "Boss.h"
#include "CreatureScript.h"
#include "InstanceScript.h"
#include "LeeroyTjsPolicy.h"
#include "Map.h"
#include "MotionMaster.h"
#include "MoveSplineInit.h"
#include "ObjectAccessor.h"
#include "Player.h"
#include "ScriptedCreature.h"
#include "SpellScript.h"
#include "SpellScriptLoader.h"
#include "TempleOfTheJadeSerpent.h"

#include <array>
#include <list>
#include <string>
#include <utility>

namespace Leeroy::Tjs
{
using namespace TjsPolicy;

namespace
{
enum Spells : uint32
{
    // Liu Flameheart
    SPELL_DUST_VISUAL = 110518,
    SPELL_SERPENT_STRIKE = 106823,
    SPELL_SERPENT_KICK = 106856,
    SPELL_JADE_SERPENT_STRIKE = 106841,
    SPELL_JADE_SERPENT_KICK = 106864,
    SPELL_SUMMON_JADE_SERPENT = 106895,
    SPELL_JADE_SOUL = 106909,

    // The dragon waves
    SPELL_SERPENT_WAVE_VISUAL = 106939,
    SPELL_SERPENT_WAVE_PERIODIC = 106959,
    SPELL_JADE_SERPENT_WAVE_VISUAL = 107002,
    SPELL_JADE_FIRE_SUMMON = 107103,

    // Yu'lon
    SPELL_JADE_FIRE = 107045,
    SPELL_JADE_FIRE_MISSILE = 107098,
    SPELL_CLEANSING_BREATH = 132387
};

enum Texts : uint8
{
    // Liu Flameheart
    SAY_AGGRO = 0,
    SAY_DEATH = 1,
    SAY_JADE = 2,
    SAY_YU_LON = 3,
    SAY_KILL = 4,
    SAY_INTRO = 5,

    // Yu'lon
    SAY_YU_LON_LEAVE = 0
};

enum Events : uint32
{
    // Liu Flameheart
    EVENT_SERPENT_STRIKE = 1,
    EVENT_SERPENT_KICK,
    EVENT_SERPENT_WAVE,
    EVENT_JADE_SERPENT_STRIKE,
    EVENT_JADE_SERPENT_KICK,
    EVENT_JADE_SERPENT_WAVE,
    EVENT_SUMMON_YU_LON,
    EVENT_JADE_SOUL,

    // Yu'lon
    EVENT_JADE_FIRE,
    EVENT_BREATH,
    EVENT_LEAVE,

    // The dragon waves
    EVENT_LAUNCH,
    EVENT_WAVE_FIRE
};

enum Actions : int32
{
    ACTION_SERPENT_WAVE = 0,
    ACTION_JADE_WAVE = 1,
    ACTION_LIU_BEATEN = 2   // Liu: Yu'lon is beaten, and only the breath ends the fight now
};

enum LiuData : uint32
{
    LIU_KILL_WAITING = 0    // Liu: her kill is due and waits for a living player to take it
};

enum Phases : uint8
{
    PHASE_SERPENT = 1,
    PHASE_JADE,
    PHASE_YU_LON
};

enum Misc : uint32
{
    NPC_DRAGON_WAVE = 56789,
    DISPLAY_INVISIBLE = 11686
};

// Four waves leave Liu at once, 7.5 yd out on her diagonals, and run 100 yd ahead at 11.5 yd/s.
constexpr float WaveAngle = static_cast<float>(M_PI) / 4.0f;
constexpr float WaveStart = 7.5f;
constexpr float WaveTravel = 100.0f;
constexpr float WaveSpeed = 11.5f;

// Jade Serpent Strike throws back whoever stands within 10 yd of Liu.
constexpr float StrikeReach = 10.0f;
constexpr float StrikeKnockback = 10.0f;

// Yu'lon, beaten, flies at 9 yd/s to the point 15 yd before Liu to breathe on her, then leaves at 15 yd/s. Her Jade
// Fire goes out within 100 yd of her.
constexpr float BreathReach = 15.0f;
constexpr float YuLonSpeed = 9.0f;
constexpr float YuLonLeaveSpeed = 15.0f;
constexpr float JadeFireSweep = 100.0f;

std::array<G3D::Vector3, 3> const YuLonLeavePath =
{ {
    { 938.1285f, -2542.773f, 226.7539f },
    { 965.3004f, -2489.177f, 256.0829f },
    { 978.6389f, -2419.773f, 299.6773f }
} };

// I16 and N-M7: Liu falls only to the breath. If she still stands `delay` after the breath's cast ("no_kill") or after
// Yu'lon's lethal hit ("no_breath"), she is killed as the breath kills. The guard is Liu's own event: she never
// despawns, and her reset at a wipe cancels it.
// F-M: the kill goes to the policy's killer, who becomes the loot recipient if there was none. With nobody alive to
// take it, it waits for someone, checked each second on Liu's own events.
void GiveLiuTheKill(Creature* liu)
{
    if (!liu->IsAlive())
        return;

    Player* killer = Killer(liu);
    if (!killer)
    {
        if (liu->IsAIEnabled)
            liu->AI()->SetData(LIU_KILL_WAITING, 1);
        liu->m_Events.AddEventAtOffset([liu] { GiveLiuTheKill(liu); }, 1s);
        return;
    }

    if (!liu->GetLootRecipient())
        liu->SetLootRecipient(killer);
    Unit::Kill(killer, liu);
}

// M3: the reason is the guard's own copy, whatever its caller passed. M2: a kill already waiting for a living player
// keeps its own retries; the guard only says so.
void GuardTheBreath(Creature* liu, Milliseconds delay, std::string reason)
{
    liu->m_Events.AddEventAtOffset([liu, reason = std::move(reason)]
    {
        if (!liu->IsAlive())
            return;

        if (liu->IsAIEnabled && liu->AI()->GetData(LIU_KILL_WAITING))
        {
            Note(liu->GetInstanceScript(), DATA_LIU, "breath_retry", "no_killer");
            return;
        }

        Note(liu->GetInstanceScript(), DATA_LIU, "breath_retry", reason);
        GiveLiuTheKill(liu);
    }, delay);
}

struct boss_liu_flameheart : public JadeBossAI
{
    explicit boss_liu_flameheart(Creature* creature) : JadeBossAI(creature, DATA_LIU) { }

    void InitializeAI() override
    {
        me->setActive(true);
        Talk(SAY_INTRO);
        if (!me->isDead())
            Reset();
        me->CastSpell(me, SPELL_DUST_VISUAL, false);
    }

    void Reset() override
    {
        _Reset();
        beaten = false;
        killWaiting = false;
        phase = PHASE_SERPENT;
        SetInvincibility(false);
        me->SetReactState(REACT_AGGRESSIVE);

        // pandaria put the Sha's hold on her once, at her summoning, and her evade took it off for good.
        if (instance->GetBossState(DATA_LIU) != DONE)
            me->CastSpell(me, SPELL_POSSESSED_BY_SHA, false);
    }

    void JustEngagedWith(Unit* who) override
    {
        JadeBossAI::JustEngagedWith(who);
        Talk(SAY_AGGRO);
        events.ScheduleEvent(EVENT_SERPENT_STRIKE, 5s);
        events.ScheduleEvent(EVENT_SERPENT_KICK, 5s);
    }

    void KilledUnit(Unit* victim) override
    {
        if (victim->IsPlayer())
            Talk(SAY_KILL);
    }

    void JustDied(Unit* killer) override
    {
        Talk(SAY_DEATH);
        JadeBossAI::JustDied(killer);
    }

    // Yu'lon flies off after the breath has killed Liu, so she is not one of Liu's summons, which Liu's death
    // despawns. Liu's evade sends her away instead.
    void JustSummoned(Creature* summon) override
    {
        if (summon->GetEntry() != NPC_YU_LON)
            summons.Summon(summon);
    }

    void DoAction(int32 action) override
    {
        if (action != ACTION_LIU_BEATEN)
            return;

        // A wave still crossing the room would lay Jade Fire after Yu'lon's sweep.
        beaten = true;
        summons.DespawnEntry(NPC_DRAGON_WAVE);
    }

    uint32 GetData(uint32 type) const override
    {
        return (type == LIU_KILL_WAITING && killWaiting) ? 1 : 0;
    }

    void SetData(uint32 type, uint32 value) override
    {
        if (type == LIU_KILL_WAITING)
            killWaiting = value != 0;
    }

    // A wipe. Once Yu'lon is beaten nothing resets Liu: her death still has to come and give the kill (F-M).
    void EnterEvadeMode(EvadeReason why) override
    {
        if (beaten)
            return;

        me->ClearUnitState(UNIT_STATE_ROOT);
        me->RemoveUnitFlag(UNIT_FLAG_NOT_SELECTABLE | UNIT_FLAG_NON_ATTACKABLE);

        Creature* yuLon = ObjectAccessor::GetCreature(*me, instance->GetGuidData(DATA_YU_LON_GUID));
        if (yuLon && me->IsAlive())
            yuLon->DespawnOrUnsummon();

        JadeBossAI::EnterEvadeMode(why);
    }

    void DamageTaken(Unit* attacker, uint32& damage, DamageEffectType damagetype, SpellSchoolMask damageSchoolMask)
        override
    {
        if (phase == PHASE_SERPENT && me->HealthBelowPctDamaged(70, damage))
        {
            phase = PHASE_JADE;
            Talk(SAY_JADE);
            me->CastSpell(me, SPELL_JADE_ESSENCE, false);
            events.Reset();
            events.ScheduleEvent(EVENT_JADE_SERPENT_STRIKE, 5s);
            events.ScheduleEvent(EVENT_JADE_SERPENT_KICK, 10s);
        }

        if (phase == PHASE_JADE && me->HealthBelowPctDamaged(30, damage))
        {
            phase = PHASE_YU_LON;
            Talk(SAY_YU_LON);
            events.Reset();
            events.ScheduleEvent(EVENT_SUMMON_YU_LON, 500ms);
            instance->SendEncounterUnit(ENCOUNTER_FRAME_DISENGAGE, me);

            // Only the breath ends her now: the players' blows leave her one point short until Yu'lon has come.
            SetInvincibility(true);
        }

        JadeBossAI::DamageTaken(attacker, damage, damagetype, damageSchoolMask);
    }

    void ExecuteEvent(uint32 eventId) override
    {
        switch (eventId)
        {
            case EVENT_SERPENT_STRIKE:
                me->CastSpell(me->GetVictim(), SPELL_SERPENT_STRIKE, false);
                events.ScheduleEvent(EVENT_SERPENT_STRIKE, 10s);
                events.ScheduleEvent(EVENT_SERPENT_WAVE, 4s);
                break;
            case EVENT_SERPENT_KICK:
                me->CastSpell(me->GetVictim(), SPELL_SERPENT_KICK, false);
                events.ScheduleEvent(EVENT_SERPENT_KICK, 10s);
                break;
            case EVENT_SERPENT_WAVE:
                SendWaves(ACTION_SERPENT_WAVE);
                break;
            case EVENT_JADE_SERPENT_STRIKE:
                me->CastSpell(static_cast<Unit*>(nullptr), SPELL_JADE_SERPENT_STRIKE, false);
                for (Player* member : Members(me->GetMap()))
                    if (member->IsAlive() && me->IsWithinDistInMap(member, StrikeReach))
                        member->KnockbackFrom(me->GetPositionX(), me->GetPositionY(), StrikeKnockback,
                            StrikeKnockback);
                events.ScheduleEvent(EVENT_JADE_SERPENT_STRIKE, 10s);
                events.ScheduleEvent(EVENT_JADE_SERPENT_WAVE, 4s);
                break;
            case EVENT_JADE_SERPENT_KICK:
                me->CastSpell(me->GetVictim(), SPELL_JADE_SERPENT_KICK, false);
                events.ScheduleEvent(EVENT_JADE_SERPENT_KICK, 10s);
                break;
            case EVENT_JADE_SERPENT_WAVE:
                SendWaves(ACTION_JADE_WAVE);
                break;
            case EVENT_SUMMON_YU_LON:
                // Triggered: a silence or a cast in progress must not keep Yu'lon away, or Liu would stay rooted and
                // out of reach.
                me->CastSpell(me, SPELL_SUMMON_JADE_SERPENT, true);
                me->CastSpell(me, SPELL_JADE_SOUL, false);
                me->SetUnitFlag(UNIT_FLAG_NOT_SELECTABLE | UNIT_FLAG_NON_ATTACKABLE);
                me->SetReactState(REACT_PASSIVE);
                me->AddUnitState(UNIT_STATE_ROOT);
                events.ScheduleEvent(EVENT_JADE_SOUL, 3s);
                break;
            case EVENT_JADE_SOUL:
                me->CastSpell(me, SPELL_JADE_SOUL, false);
                events.ScheduleEvent(EVENT_JADE_SOUL, 2500ms);
                break;
            default:
                break;
        }
    }

    // pandaria's jade waves counted on from 4 to 7, which comes to the same four diagonals.
    void SendWaves(int32 action)
    {
        for (uint8 i = 0; i < 4; ++i)
        {
            float x = 0.0f;
            float y = 0.0f;
            float const angle = Position::NormalizeOrientation(WaveAngle + i * static_cast<float>(M_PI) / 2.0f);
            me->GetNearPoint2D(x, y, WaveStart, angle);
            if (Creature* wave = me->SummonCreature(NPC_DRAGON_WAVE, x, y, me->GetPositionZ(), me->GetAngle(x, y)))
                wave->AI()->DoAction(action);
        }
    }

    uint8 phase = PHASE_SERPENT;
    bool beaten = false;
    bool killWaiting = false;
};

struct boss_yu_lon_tjs : public ScriptedAI
{
    explicit boss_yu_lon_tjs(Creature* creature) : ScriptedAI(creature), instance(creature->GetInstanceScript()) { }

    void InitializeAI() override
    {
        me->SetHealth(me->CountPctFromMaxHealth(30));
        me->SetReactState(REACT_AGGRESSIVE);
        events.ScheduleEvent(EVENT_JADE_FIRE, 100ms);
        instance->SendEncounterUnit(ENCOUNTER_FRAME_ENGAGE, me);
    }

    void DamageTaken(Unit* /*attacker*/, uint32& damage, DamageEffectType /*damagetype*/,
        SpellSchoolMask /*damageSchoolMask*/) override
    {
        if (damage < me->GetHealth())
            return;

        damage = 0;
        if (!beaten)
            Beaten();
    }

    // M1: a kill outside DamageTaken (a game master's .die runs Unit::Kill) is the beaten blow too.
    void JustDied(Unit* /*killer*/) override
    {
        if (!beaten)
            Beaten();
    }

    void UpdateAI(uint32 diff) override
    {
        events.Update(diff);
        while (uint32 const eventId = events.ExecuteEvent())
        {
            switch (eventId)
            {
                case EVENT_JADE_FIRE:
                    me->CastSpell(SelectTarget(SelectTargetMethod::Random, 0), SPELL_JADE_FIRE, false);
                    events.ScheduleEvent(EVENT_JADE_FIRE, 4s, 6s);
                    break;
                case EVENT_BREATH:
                    Breathe();
                    break;
                case EVENT_LEAVE:
                    Leave();
                    break;
                default:
                    break;
            }
        }

        // pandaria never asked for her victim, so she kept her first. Beaten, she fights no more.
        if (!beaten && UpdateVictim())
            DoMeleeAttackIfReady();
    }

    // C6: the lethal hit is the fight's beaten blow. Yu'lon stops fighting, the fight's auras come off the players and
    // its Jade Fire goes out; then she flies to the point 15 yd before Liu to breathe on her.
    void Beaten()
    {
        beaten = true;
        instance->SendEncounterUnit(ENCOUNTER_FRAME_DISENGAGE, me);
        me->SetReactState(REACT_PASSIVE);
        me->CombatStop(true);
        me->GetThreatMgr().ClearAllThreat();
        me->SetUnitFlag(UNIT_FLAG_NON_ATTACKABLE);
        events.Reset();

        Note(instance, DATA_LIU, "beaten");
        for (uint32 aura : PlayerAuras(BossLiu))
            instance->DoRemoveAurasDueToSpellOnPlayers(aura);

        // Liu stops her waves first, or one still crossing the room lays new fire after the sweep.
        Creature* liu = ObjectAccessor::GetCreature(*me, instance->GetGuidData(DATA_LIU));
        if (liu && liu->IsAIEnabled)
            liu->AI()->DoAction(ACTION_LIU_BEATEN);

        std::list<Creature*> fires;
        me->GetCreatureListWithEntryInGrid(fires, NPC_JADE_FIRE, JadeFireSweep);
        for (Creature* fire : fires)
            fire->DespawnOrUnsummon();

        if (!liu)
        {
            events.ScheduleEvent(EVENT_LEAVE, 2s);
            return;
        }

        // M1: dead, she can't fly to breathe, so Liu's guard gives the kill a second later.
        if (!me->IsAlive())
        {
            GuardTheBreath(liu, 1s, "no_breath");
            return;
        }

        GuardTheBreath(liu, 25s, "no_breath");

        // Her chase would cut the flight short.
        me->GetMotionMaster()->Clear();
        auto const [x, y] = Ahead(liu->GetPositionX(), liu->GetPositionY(), liu->GetOrientation(), BreathReach);
        Movement::MoveSplineInit init(me);
        init.MoveTo(x, y, liu->GetPositionZ());
        init.SetVelocity(YuLonSpeed);
        init.SetFly();
        events.ScheduleEvent(EVENT_BREATH, Milliseconds(init.Launch()));
    }

    void Breathe()
    {
        Creature* liu = ObjectAccessor::GetCreature(*me, instance->GetGuidData(DATA_LIU));
        if (liu)
        {
            me->SetFacingToObject(liu);
            liu->RemoveUnitFlag(UNIT_FLAG_NOT_SELECTABLE);
        }

        me->CastSpell(static_cast<Unit*>(nullptr), SPELL_CLEANSING_BREATH, false);
        if (liu)
            GuardTheBreath(liu, 10s, "no_kill");

        events.ScheduleEvent(EVENT_LEAVE, 2s);
    }

    // A spline's first point is where its mover stands (MoveSplineInit::Launch overwrites it), so the path starts there
    // and keeps all three of pandaria's points.
    void Leave()
    {
        Talk(SAY_YU_LON_LEAVE);
        me->SetFaction(FACTION_FRIENDLY);

        Movement::PointsArray path = { G3D::Vector3(me->GetPositionX(), me->GetPositionY(), me->GetPositionZ()) };
        path.insert(path.end(), YuLonLeavePath.begin(), YuLonLeavePath.end());
        Movement::MoveSplineInit init(me);
        init.MovebyPath(path);
        init.SetSmooth();
        init.SetFly();
        init.SetVelocity(YuLonLeaveSpeed);
        me->DespawnOrUnsummon(Milliseconds(init.Launch()));
    }

    InstanceScript* const instance;
    bool beaten = false;
};

// Dragon Wave 56789: Liu's waves, a serpent's or, from 70%, a jade one that leaves Jade Fire behind it.
struct npc_wave_trigger_liu_flameheart : public ScriptedAI
{
    explicit npc_wave_trigger_liu_flameheart(Creature* creature) : ScriptedAI(creature) { }

    void DoAction(int32 action) override
    {
        uint32 visual = SPELL_SERPENT_WAVE_VISUAL;
        uint32 periodic = SPELL_SERPENT_WAVE_PERIODIC;
        if (action == ACTION_JADE_WAVE)
        {
            visual = SPELL_JADE_SERPENT_WAVE_VISUAL;
            periodic = SPELL_JADE_FIRE_PERIODIC;
            events.ScheduleEvent(EVENT_WAVE_FIRE, 2s);
        }

        me->SetReactState(REACT_PASSIVE);
        me->SetDisplayId(DISPLAY_INVISIBLE);
        me->CastSpell(me, visual, false);
        me->CastSpell(me, periodic, false);
        events.ScheduleEvent(EVENT_LAUNCH, 1500ms);
    }

    void UpdateAI(uint32 diff) override
    {
        events.Update(diff);
        while (uint32 const eventId = events.ExecuteEvent())
        {
            switch (eventId)
            {
                case EVENT_LAUNCH:
                {
                    auto const [x, y] = Ahead(me->GetPositionX(), me->GetPositionY(), me->GetOrientation(),
                        WaveTravel);
                    Movement::MoveSplineInit init(me);
                    init.MoveTo(x, y, me->GetPositionZ());
                    init.SetVelocity(WaveSpeed);
                    me->DespawnOrUnsummon(Milliseconds(init.Launch()));
                    break;
                }
                case EVENT_WAVE_FIRE:
                    me->CastSpell(me, SPELL_JADE_FIRE_SUMMON, false);
                    events.ScheduleEvent(EVENT_WAVE_FIRE, 1s);
                    break;
                default:
                    break;
            }
        }
    }
};

// Jade Fire 107045: every foe it reaches gets a Jade Fire Missile from Yu'lon. Triggered, so that a missile cast from
// inside the hit does not cut Jade Fire's own cast short for the foes after it.
class spell_yu_lon_tjs_jade_fire : public SpellScript
{
    PrepareSpellScript(spell_yu_lon_tjs_jade_fire);

    void HandleDummy(SpellEffIndex /*effIndex*/)
    {
        Unit* caster = GetCaster();
        Unit* target = GetHitUnit();
        if (caster && target)
            caster->CastSpell(target, SPELL_JADE_FIRE_MISSILE, true);
    }

    void Register() override
    {
        OnEffectHitTarget += SpellEffectFn(spell_yu_lon_tjs_jade_fire::HandleDummy, EFFECT_0, SPELL_EFFECT_DUMMY);
    }
};

// Cleansing Breath 132387: the breath frees Liu by killing her, for the policy's killer. Its condition picks Liu; the
// entry is checked again, since a nearby-entry target with no condition could be any creature.
class spell_liu_flameheart_cleansing_breath : public SpellScript
{
    PrepareSpellScript(spell_liu_flameheart_cleansing_breath);

    void HandleDummy(SpellEffIndex effIndex)
    {
        PreventHitDefaultEffect(effIndex);

        Creature* liu = GetHitCreature();
        if (!liu || liu->GetEntry() != NPC_LIU_FLAMEHEART || !liu->IsAlive())
            return;

        GiveLiuTheKill(liu);
    }

    void Register() override
    {
        OnEffectHitTarget += SpellEffectFn(spell_liu_flameheart_cleansing_breath::HandleDummy, EFFECT_0,
            SPELL_EFFECT_DUMMY);
    }
};
}

void RegisterLiu()
{
    RegisterJadeSerpentCreatureAI(boss_liu_flameheart);
    RegisterJadeSerpentCreatureAI(boss_yu_lon_tjs);
    RegisterJadeSerpentCreatureAI(npc_wave_trigger_liu_flameheart);
    RegisterSpellScript(spell_yu_lon_tjs_jade_fire);
    RegisterSpellScript(spell_liu_flameheart_cleansing_breath);
}
}
