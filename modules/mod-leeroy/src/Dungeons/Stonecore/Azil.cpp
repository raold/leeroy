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
// Modified 2026-12: an AzerothCore port of the Cataclysm Preservation Project's boss_high_priestess_azil.cpp.
// Left out: the Winter Veil hat, and her vehicles, which are not in 3.3.5 (decision 4).
// Not CPP's: Force Grip stuns its victim where they stand for as long as she channels it, squeezing every 1.2 s, and
// she is interruptible only then; while she channels it her other events wait. The Seismic Shards rise 25 yd where
// they are summoned and hover there; each launch sends the next one at the target's spot. Earth Fury lands her on the
// floor beside the dais rather than on it.

#include "Boss.h"
#include "../CppCompat.h"
#include "CreatureScript.h"
#include "InstanceScript.h"
#include "LeeroyStonecorePolicy.h"
#include "Map.h"
#include "MotionMaster.h"
#include "ObjectAccessor.h"
#include "PassiveAI.h"
#include "Player.h"
#include "Random.h"
#include "ScriptedCreature.h"
#include "Spell.h"
#include "SpellAuras.h"
#include "SpellInfo.h"
#include "SpellScript.h"
#include "SpellScriptLoader.h"

#include <cmath>
#include <list>
#include <optional>
#include <vector>

namespace Leeroy::Stonecore
{
namespace
{
enum Spells : uint32
{
    SPELL_ENERGY_SHIELD = 82858,
    SPELL_CURSE_OF_BLOOD = 79345,
    SPELL_FORCE_GRIP = 79351,
    SPELL_FORCE_GRIP_STUN = 79354,
    SPELL_FORCE_GRIP_DAMAGE = 79358,
    SPELL_SUMMON_GRAVITY_WELL = 79340,
    SPELL_EARTH_FURY_ENERGY_SHIELD = 79050,
    SPELL_GRAVITY_WELL_VISUAL = 79245,
    SPELL_GRAVITY_WELL_AURA_DAMAGE = 79244,
    SPELL_GRAVITY_WELL_AURA_PULL = 79333,
    SPELL_GRAVITY_WELL_DAMAGE = 79249,
    SPELL_GRAVITY_WELL_PULL = 79332,
    SPELL_EARTH_FURY_CASTING_VISUAL = 79002,
    SPELL_SEISMIC_SHARD_SUMMON_1 = 86860,
    SPELL_SEISMIC_SHARD_SUMMON_2 = 86858,
    SPELL_SEISMIC_SHARD_SUMMON_3 = 86856,
    SPELL_SEISMIC_SHARD_VISUAL = 79009,
    SPELL_SEISMIC_SHARD_TARGETING = 80511,
    SPELL_SEISMIC_SHARD_MISSLE = 79014,
    SPELL_SUMMON_WAVE_SOUTH = 79200,
    SPELL_SUMMON_WAVE_WEST = 79196,
    SPELL_SUMMON_ADD_SOUTH = 79193,
    SPELL_SUMMON_ADD_WEST = 79199,
    SPELL_GRAVITY_WELL_SHRINK = 92475
};

enum Texts
{
    SAY_AGGRO = 0,
    SAY_PHASE_TWO = 1,
    SAY_DEATH = 2
};

enum Events
{
    EVENT_INTRO_MOVE = 1,
    EVENT_CURSE_OF_BLOOD,
    EVENT_FORCE_GRIP,
    EVENT_FORCE_GRIP_SQUEEZE,
    EVENT_SUMMON_GRAVITY_WELL,
    EVENT_ENERGY_SHIELD,
    EVENT_EARTH_FURY,
    EVENT_SUMMON_FOLLOWERS,
    EVENT_GRAVITY_WELL_AURA_DAMAGE,
    EVENT_GRAVITY_WELL_AURA_PULL,
    EVENT_EARTH_FURY_FLY_UP,
    EVENT_EARTH_FURY_FLY_ABOVE_PLATFORM,
    EVENT_EARTH_FURY_PREPARE_SHARD,
    EVENT_EARTH_FURY_LAUNCH_SHARD,
    EVENT_EARTH_FURY_FLY_DOWN
};

enum Phases
{
    PHASE_ONE = 1,
    PHASE_TWO = 2
};

enum Points
{
    POINT_NONE,
    POINT_INTRO_MOVE,
    POINT_FLY_UP,
    POINT_ABOVE_PLATFORM,
    POINT_PLATFORM,
    POINT_GROUND
};

Position const GroundPos = { 1331.82f, 980.314f, 207.542f };
Position const AbovePlatformPos = { 1336.21f, 960.813f, 215.0f };

// CPP lands her at GetStaticHeight under AbovePlatformPos, which is the dais top, where melee cannot reach her. Her
// template ignores pathfinding (flags_extra 0x20000000), so her own chase runs in straight lines whatever the navmesh
// says; the landing is chosen for the players, who walk the navmesh. This is the floor point nearest AbovePlatformPos
// (2.48 yd from it) on the converted navmesh's main component; the dry run's navcheck reached it from Ozruk (335.6 yd)
// and her home from it (15.1 yd).
Position const EarthFuryLandPos = { 1333.87f, 960.0f, 211.76f };

constexpr float PlatformFacing = 5.218534f;
constexpr float IntroJumpSpeedZ = 1.918408f;
constexpr Milliseconds ShardLingers = 5s;
}

struct boss_high_priestess_azil : public StonecoreBossAI
{
    explicit boss_high_priestess_azil(Creature* creature) : StonecoreBossAI(creature, DATA_HIGH_PRIESTESS_AZIL) { }

    void Reset() override
    {
        StonecoreBossAI::Reset();
        _seismicShardCount = 0;
        _shards.clear();
        _grip.Reset();
        _gripVictim.Clear();
        me->SetCanFly(false);
        me->SetDisableGravity(false);
        me->SetReactState(REACT_PASSIVE);
        Cpp::MakeInterruptible(me, false);
    }

    void JustEngagedWith(Unit* who) override
    {
        StonecoreBossAI::JustEngagedWith(who);
        DoCast(me, SPELL_ENERGY_SHIELD);
        Talk(SAY_AGGRO);
        SchedulePhaseOne();
    }

    void JustDied(Unit* killer) override
    {
        StonecoreBossAI::JustDied(killer);
        Talk(SAY_DEATH);
    }

    void EnterEvadeMode(EvadeReason why) override
    {
        StonecoreBossAI::EnterEvadeMode(why);
        Cpp::DespawnAtEvade(me);
    }

    // The followers zone in themselves; the wells and shards stay where they are.
    void JustSummoned(Creature* summon) override
    {
        summons.Summon(summon);
        if (summon->GetEntry() == NPC_SEISMIC_SHARD)
            _shards.push_back(summon->GetGUID());
    }

    void OnSpellCast(SpellInfo const* spell) override
    {
        StonecoreBossAI::OnSpellCast(spell);
        if (spell->Id == SPELL_FORCE_GRIP)
            _grip.ScheduleEvent(EVENT_FORCE_GRIP_SQUEEZE, ForceGripSqueezeEvery);
    }

    void OnSpellFailed(SpellInfo const* spell) override
    {
        StonecoreBossAI::OnSpellFailed(spell);
        if (spell->Id == SPELL_FORCE_GRIP)
            ReleaseGrip();
    }

    void OnChannelFinished(SpellInfo const* spell) override
    {
        StonecoreBossAI::OnChannelFinished(spell);
        if (spell->Id == SPELL_FORCE_GRIP)
            ReleaseGrip();
    }

    void MovementInform(uint32 type, uint32 id) override
    {
        if (type != POINT_MOTION_TYPE && type != EFFECT_MOTION_TYPE)
            return;

        switch (id)
        {
            case POINT_INTRO_MOVE:
                me->RemoveAurasDueToSpell(SPELL_ENERGY_SHIELD);
                me->SetReactState(REACT_AGGRESSIVE);
                DoStartMovement(me->GetVictim());
                break;
            case POINT_FLY_UP:
                me->SetCanFly(true);
                me->SetDisableGravity(true);
                events.ScheduleEvent(EVENT_EARTH_FURY_FLY_ABOVE_PLATFORM, 1s, 0, PHASE_TWO);
                break;
            case POINT_ABOVE_PLATFORM:
                me->SetFacingTo(PlatformFacing);
                DoCastSelf(SPELL_EARTH_FURY_CASTING_VISUAL);
                DoCastSelf(SPELL_SEISMIC_SHARD_SUMMON_1);
                DoCastSelf(SPELL_SEISMIC_SHARD_SUMMON_2);
                DoCastSelf(SPELL_SEISMIC_SHARD_SUMMON_3);
                events.ScheduleEvent(EVENT_EARTH_FURY_PREPARE_SHARD, 6700ms, 0, PHASE_TWO);
                break;
            case POINT_GROUND:
                me->SetCanFly(false);
                me->SetDisableGravity(false);
                me->SetReactState(REACT_AGGRESSIVE);
                DoStartMovement(me->GetVictim());
                SchedulePhaseOne();
                break;
            default:
                break;
        }
    }

    void UpdateAI(uint32 diff) override
    {
        if (!UpdateVictim())
            return;

        // A cast bar that fails at its end and a lost target end the grip with no AI hook: let the victim go.
        if (ForceGripLost(!_gripVictim.IsEmpty(), GripLive()))
            ReleaseGrip();

        _grip.Update(diff);
        if (_grip.ExecuteEvent() == EVENT_FORCE_GRIP_SQUEEZE)
            Squeeze();

        events.Update(diff);

        if (me->HasUnitState(UNIT_STATE_CASTING))
            return;

        while (uint32 eventId = events.ExecuteEvent())
        {
            switch (eventId)
            {
                case EVENT_INTRO_MOVE:
                    me->GetMotionMaster()->MoveJump(GroundPos, me->GetSpeed(MOVE_FLIGHT), IntroJumpSpeedZ,
                        POINT_INTRO_MOVE);
                    break;
                case EVENT_CURSE_OF_BLOOD:
                    if (Unit* target = SelectTarget(SelectTargetMethod::Random, 0, 100.0f, true))
                        DoCast(target, SPELL_CURSE_OF_BLOOD);
                    events.Repeat(13s, 15s);
                    break;
                case EVENT_FORCE_GRIP:
                    if (Unit* victim = me->GetVictim())
                    {
                        Cpp::MakeInterruptible(me, true);
                        _gripVictim = victim->GetGUID();
                        // A cast that fails at once neither starts nor ends a channel.
                        if (DoCast(victim, SPELL_FORCE_GRIP) != SPELL_CAST_OK)
                            ReleaseGrip();
                    }
                    events.Repeat(13s, 15s);
                    break;
                case EVENT_SUMMON_GRAVITY_WELL:
                    if (Unit* target = SelectTarget(SelectTargetMethod::Random, 0, 100.0f, true))
                        DoCast(target, SPELL_SUMMON_GRAVITY_WELL);
                    events.Repeat(13s, 15s);
                    break;
                case EVENT_ENERGY_SHIELD:
                    events.SetPhase(PHASE_TWO);
                    DoCastSelf(SPELL_EARTH_FURY_ENERGY_SHIELD);
                    events.ScheduleEvent(EVENT_EARTH_FURY, 1ms, 0, PHASE_TWO);
                    events.ScheduleEvent(EVENT_SUMMON_FOLLOWERS, 3800ms, 0, PHASE_TWO);
                    break;
                case EVENT_EARTH_FURY:
                    _seismicShardCount = 0;
                    _shards.clear();
                    me->SetReactState(REACT_PASSIVE);
                    me->AttackStop();
                    events.ScheduleEvent(EVENT_EARTH_FURY_FLY_UP, 1600ms, 0, PHASE_TWO);
                    break;
                case EVENT_EARTH_FURY_FLY_UP:
                    Talk(SAY_PHASE_TWO);
                    me->GetMotionMaster()->MoveTakeoff(POINT_FLY_UP, me->GetPositionX(), me->GetPositionY(),
                        me->GetPositionZ() + 5.0f);
                    break;
                case EVENT_EARTH_FURY_FLY_ABOVE_PLATFORM:
                    me->GetMotionMaster()->MovePoint(POINT_ABOVE_PLATFORM, AbovePlatformPos, FORCED_MOVEMENT_NONE,
                        0.0f, false);
                    break;
                case EVENT_EARTH_FURY_PREPARE_SHARD:
                    // CPP's prepare spell is not in our spells; its wait stays.
                    events.ScheduleEvent(EVENT_EARTH_FURY_LAUNCH_SHARD, 1800ms, 0, PHASE_TWO);
                    break;
                case EVENT_EARTH_FURY_LAUNCH_SHARD:
                    if (Unit* target = SelectTarget(SelectTargetMethod::Random, 0, 100.0f, true))
                    {
                        me->SetFacingToObject(target);
                        DoCast(target, SPELL_SEISMIC_SHARD_TARGETING);
                        LaunchShard(target->GetPosition());
                        ++_seismicShardCount;
                    }
                    events.ScheduleEvent(_seismicShardCount < SeismicShardCount ? EVENT_EARTH_FURY_PREPARE_SHARD
                        : EVENT_EARTH_FURY_FLY_DOWN, 4800ms, 0, PHASE_TWO);
                    break;
                case EVENT_EARTH_FURY_FLY_DOWN:
                    me->RemoveAurasDueToSpell(SPELL_EARTH_FURY_CASTING_VISUAL);
                    me->RemoveAurasDueToSpell(SPELL_EARTH_FURY_ENERGY_SHIELD);
                    me->GetMotionMaster()->MovePoint(POINT_GROUND, EarthFuryLandPos, FORCED_MOVEMENT_NONE, 0.0f,
                        false);
                    break;
                case EVENT_SUMMON_FOLLOWERS:
                    if (Creature* worldtrigger = me->FindNearestCreature(NPC_WORLDTRIGGER, 150.0f))
                    {
                        if (events.IsInPhase(PHASE_ONE))
                            SummonWave(worldtrigger, SPELL_SUMMON_WAVE_SOUTH, 3);
                        else
                        {
                            SummonWave(worldtrigger, SPELL_SUMMON_WAVE_SOUTH, 10);
                            SummonWave(worldtrigger, SPELL_SUMMON_WAVE_WEST, 10);
                            events.Repeat(10s, 13s);
                        }
                    }
                    break;
                default:
                    break;
            }

            if (me->HasUnitState(UNIT_STATE_CASTING))
                return;
        }

        DoMeleeAttackIfReady();
    }

private:
    void SchedulePhaseOne()
    {
        events.SetPhase(PHASE_ONE);
        events.ScheduleEvent(EVENT_INTRO_MOVE, 2s, 0, PHASE_ONE);
        events.ScheduleEvent(EVENT_CURSE_OF_BLOOD, 6s, 0, PHASE_ONE);
        events.ScheduleEvent(EVENT_FORCE_GRIP, 8s, 10s, 0, PHASE_ONE);
        events.ScheduleEvent(EVENT_SUMMON_GRAVITY_WELL, 16s, 0, PHASE_ONE);
        events.ScheduleEvent(EVENT_ENERGY_SHIELD, 35s, 36s, 0, PHASE_ONE);
        events.ScheduleEvent(EVENT_SUMMON_FOLLOWERS, 22500ms, 0, PHASE_ONE);
    }

    static void SummonWave(Creature* worldtrigger, uint32 wave, int32 count)
    {
        worldtrigger->CastCustomSpell(worldtrigger, wave, &count, nullptr, nullptr, false);
    }

    // Her grip spell, from its cast bar through its channel, until it has finished.
    bool GripLive() const
    {
        Spell* grip = me->FindCurrentSpellBySpellId(SPELL_FORCE_GRIP);
        return grip && grip->getState() != SPELL_STATE_FINISHED;
    }

    // One squeeze while she channels the grip at a living victim; otherwise the victim goes free.
    void Squeeze()
    {
        Unit* victim = ObjectAccessor::GetUnit(*me, _gripVictim);
        if (ForceGripTick(GripLive(), victim && victim->IsAlive()) == GripStep::Release)
        {
            ReleaseGrip();
            return;
        }

        DoCast(victim, SPELL_FORCE_GRIP_DAMAGE, true);
        _grip.ScheduleEvent(EVENT_FORCE_GRIP_SQUEEZE, ForceGripSqueezeEvery);
    }

    void ReleaseGrip()
    {
        _grip.Reset();
        if (Unit* victim = ObjectAccessor::GetUnit(*me, _gripVictim))
            victim->RemoveAurasDueToSpell(SPELL_FORCE_GRIP_STUN, me->GetGUID());
        _gripVictim.Clear();
        Cpp::MakeInterruptible(me, false);
    }

    // The next shard that rose flies at the spot the targeting marked, and goes once its missile has landed.
    void LaunchShard(Position const& spot)
    {
        std::optional<std::size_t> const next = NextShard(_seismicShardCount, _shards.size());
        if (!next)
            return;

        if (Creature* shard = ObjectAccessor::GetCreature(*me, _shards[*next]))
        {
            shard->CastSpell(spot.GetPositionX(), spot.GetPositionY(), spot.GetPositionZ(), SPELL_SEISMIC_SHARD_MISSLE,
                true);
            shard->DespawnOrUnsummon(ShardLingers);
        }
    }

    EventMap _grip;
    ObjectGuid _gripVictim;
    std::vector<ObjectGuid> _shards;
    std::size_t _seismicShardCount = 0;
};

struct npc_azil_devout_follower : public ScriptedAI
{
    explicit npc_azil_devout_follower(Creature* creature) : ScriptedAI(creature),
        _instance(creature->GetInstanceScript()) { }

    void IsSummonedBy(WorldObject* /*summoner*/) override
    {
        if (_instance)
            if (Creature* azil = _instance->GetCreature(DATA_HIGH_PRIESTESS_AZIL); azil && azil->IsAIEnabled)
                azil->AI()->JustSummoned(me);

        DoZoneInCombat();
    }

private:
    InstanceScript* _instance;
};

struct npc_azil_gravity_well : public Cpp::Appearing<NullCreatureAI>
{
    using Cpp::Appearing<NullCreatureAI>::Appearing;

    void OnAppear() override
    {
        DoCast(me, SPELL_GRAVITY_WELL_VISUAL);
        _events.ScheduleEvent(EVENT_GRAVITY_WELL_AURA_DAMAGE, 3200ms);
        _events.ScheduleEvent(EVENT_GRAVITY_WELL_AURA_PULL, 4500ms);
        if (!me->GetMap()->IsHeroic())
            me->DespawnOrUnsummon(20s);
    }

    void KilledUnit(Unit* victim) override
    {
        if (victim->GetEntry() != NPC_DEVOUT_FOLLOWER)
            return;

        if (Aura const* aura = me->GetAura(SPELL_GRAVITY_WELL_SHRINK))
        {
            if (aura->GetStackAmount() == aura->GetSpellInfo()->StackAmount)
            {
                me->DespawnOrUnsummon(1s);
                return;
            }
        }

        DoCastSelf(SPELL_GRAVITY_WELL_SHRINK);
    }

    void UpdateAI(uint32 diff) override
    {
        _events.Update(diff);

        while (uint32 eventId = _events.ExecuteEvent())
        {
            switch (eventId)
            {
                case EVENT_GRAVITY_WELL_AURA_DAMAGE:
                    me->RemoveAurasDueToSpell(SPELL_GRAVITY_WELL_VISUAL);
                    DoCast(me, SPELL_GRAVITY_WELL_AURA_DAMAGE);
                    break;
                case EVENT_GRAVITY_WELL_AURA_PULL:
                    DoCast(me, SPELL_GRAVITY_WELL_AURA_PULL);
                    break;
                default:
                    break;
            }
        }
    }

private:
    EventMap _events;
};

// The shards rise where they are summoned and hover there until Azil launches them.
struct npc_azil_seismic_shard : public NullCreatureAI
{
    using NullCreatureAI::NullCreatureAI;

    void IsSummonedBy(WorldObject* /*summoner*/) override
    {
        me->SetDisableGravity(true);
        DoCast(me, SPELL_SEISMIC_SHARD_VISUAL);
        me->GetMotionMaster()->MoveTakeoff(0, me->GetPositionX(), me->GetPositionY(),
            me->GetPositionZ() + SeismicShardRise);
    }
};

// 79200 - Summon Follower
class spell_azil_summon_wave_south : public SpellScript
{
    PrepareSpellScript(spell_azil_summon_wave_south);

    bool Validate(SpellInfo const* /*spellInfo*/) override
    {
        return ValidateSpellInfo({ SPELL_SUMMON_ADD_SOUTH });
    }

    void HandleScript(SpellEffIndex /*effIndex*/)
    {
        Unit* caster = GetCaster();
        for (int32 i = 0; i < GetEffectValue(); ++i)
            caster->CastSpell(caster, SPELL_SUMMON_ADD_SOUTH, true);
    }

    void Register() override
    {
        OnEffectHitTarget += SpellEffectFn(spell_azil_summon_wave_south::HandleScript, EFFECT_0,
            SPELL_EFFECT_SCRIPT_EFFECT);
    }
};

// 79196 - Summon Follower
class spell_azil_summon_wave_west : public SpellScript
{
    PrepareSpellScript(spell_azil_summon_wave_west);

    bool Validate(SpellInfo const* /*spellInfo*/) override
    {
        return ValidateSpellInfo({ SPELL_SUMMON_ADD_WEST });
    }

    void HandleScript(SpellEffIndex /*effIndex*/)
    {
        Unit* caster = GetCaster();
        for (int32 i = 0; i < GetEffectValue(); ++i)
            caster->CastSpell(caster, SPELL_SUMMON_ADD_WEST, true);
    }

    void Register() override
    {
        OnEffectHitTarget += SpellEffectFn(spell_azil_summon_wave_west::HandleScript, EFFECT_0,
            SPELL_EFFECT_SCRIPT_EFFECT);
    }
};

// 79193, 79199 - Summon Follower: anywhere within the spell's radius of its spot.
class spell_azil_summon_follower : public SpellScript
{
    PrepareSpellScript(spell_azil_summon_follower);

    void SetDestPosition(SpellEffIndex /*effIndex*/)
    {
        Unit* caster = GetCaster();
        WorldLocation const* spot = GetExplTargetDest();
        WorldLocation* dest = GetHitDest();
        if (!caster || !spot || !dest)
            return;

        float const angle = frand(0.0f, float(M_PI * 2));
        float const dist = frand(0.0f, GetSpellInfo()->Effects[EFFECT_0].CalcRadius());
        float const x = spot->GetPositionX() + dist * std::cos(angle);
        float const y = spot->GetPositionY() + dist * std::sin(angle);
        float const z = caster->GetMapHeight(x, y, spot->GetPositionZ() + 5.0f);
        dest->Relocate(x, y, z);
    }

    void Register() override
    {
        OnEffectLaunch += SpellEffectFn(spell_azil_summon_follower::SetDestPosition, EFFECT_0, SPELL_EFFECT_SUMMON);
    }
};

// Valid targets are players, pets and Devout Followers
class PlayerPetOrDevoutFollowerCheck
{
public:
    bool operator()(WorldObject* object) const
    {
        if (Creature* creature = object->ToCreature())
            return !creature->IsPet() && object->GetEntry() != NPC_DEVOUT_FOLLOWER;
        return !object->ToPlayer();
    }
};

// 79251 - Gravity Well
class spell_azil_gravity_well_damage_nearby : public SpellScript
{
    PrepareSpellScript(spell_azil_gravity_well_damage_nearby);

    void SetRadiusMod()
    {
        GetSpell()->SetSpellValue(SPELLVALUE_RADIUS_MOD, int32(GetCaster()->GetObjectScale() * 10000 * 2 / 3));
    }

    void FilterTargets(std::list<WorldObject*>& unitList)
    {
        unitList.remove_if(PlayerPetOrDevoutFollowerCheck());
    }

    void HandleScript(SpellEffIndex /*effIndex*/)
    {
        GetCaster()->CastSpell(GetHitUnit(), SPELL_GRAVITY_WELL_DAMAGE, true);
    }

    void Register() override
    {
        BeforeCast += SpellCastFn(spell_azil_gravity_well_damage_nearby::SetRadiusMod);
        OnObjectAreaTargetSelect += SpellObjectAreaTargetSelectFn(spell_azil_gravity_well_damage_nearby::FilterTargets,
            EFFECT_0, TARGET_UNIT_SRC_AREA_ENEMY);
        OnEffectHitTarget += SpellEffectFn(spell_azil_gravity_well_damage_nearby::HandleScript, EFFECT_0,
            SPELL_EFFECT_SCRIPT_EFFECT);
    }
};

// 79249 - Gravity Well
class spell_azil_gravity_well_damage : public SpellScript
{
    PrepareSpellScript(spell_azil_gravity_well_damage);

    void CalculateDamage(SpellEffIndex /*effIndex*/)
    {
        Unit* target = GetHitUnit();
        if (!target)
            return;

        float const distance = GetCaster()->GetDistance2d(target);

        // CPP: need more research on this formula, damage values from sniffs: 189264, 190318, 190478, 196134, 197672,
        // 199735
        if (target->GetEntry() == NPC_DEVOUT_FOLLOWER)
            SetHitDamage(int32(200000 - (1000 * distance)));
        else
            SetHitDamage(int32(4000 - (200 * distance)));
    }

    void Register() override
    {
        OnEffectHitTarget += SpellEffectFn(spell_azil_gravity_well_damage::CalculateDamage, EFFECT_0,
            SPELL_EFFECT_SCHOOL_DAMAGE);
    }
};

// 79332 - Gravity Well
class spell_azil_gravity_well_pull : public SpellScript
{
    PrepareSpellScript(spell_azil_gravity_well_pull);

    void SetRadiusMod()
    {
        GetSpell()->SetSpellValue(SPELLVALUE_RADIUS_MOD, int32(GetCaster()->GetObjectScale() * 10000 * 2 / 3));
    }

    void Register() override
    {
        BeforeCast += SpellCastFn(spell_azil_gravity_well_pull::SetRadiusMod);
    }
};

// 79351 - Force Grip: her stun on the victim, for the channel.
class spell_azil_force_grip : public SpellScript
{
    PrepareSpellScript(spell_azil_force_grip);

    bool Validate(SpellInfo const* /*spellInfo*/) override
    {
        return ValidateSpellInfo({ SPELL_FORCE_GRIP_STUN });
    }

    void HandleScript(SpellEffIndex /*effIndex*/)
    {
        if (Unit* caster = GetCaster())
            if (Unit* victim = GetHitUnit())
                caster->CastSpell(victim, SPELL_FORCE_GRIP_STUN, true);
    }

    void Register() override
    {
        OnEffectHitTarget += SpellEffectFn(spell_azil_force_grip::HandleScript, EFFECT_0, SPELL_EFFECT_SCRIPT_EFFECT);
    }
};

void RegisterAzil()
{
    RegisterStonecoreCreatureAI(boss_high_priestess_azil);
    RegisterStonecoreCreatureAI(npc_azil_devout_follower);
    RegisterStonecoreCreatureAI(npc_azil_gravity_well);
    RegisterStonecoreCreatureAI(npc_azil_seismic_shard);
    RegisterSpellScript(spell_azil_summon_wave_south);
    RegisterSpellScript(spell_azil_summon_wave_west);
    RegisterSpellScript(spell_azil_summon_follower);
    RegisterSpellScript(spell_azil_gravity_well_damage_nearby);
    RegisterSpellScript(spell_azil_gravity_well_damage);
    RegisterSpellScript(spell_azil_gravity_well_pull);
    RegisterSpellScript(spell_azil_force_grip);
}
}
