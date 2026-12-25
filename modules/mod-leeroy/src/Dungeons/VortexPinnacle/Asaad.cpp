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
// Modified 2026-12: an AzerothCore port of the Cataclysm Preservation Project's boss_asaad.cpp.
// Left out: the heroic Static Cling, the encounter frame and the achievement's game event (map 657 has only its normal
// mode here).
// Not CPP's: the Unstable Grounding Field names no previous Storm Target before its first corner, and walks no corner
// past its third.

#include "Boss.h"
#include "../CppCompat.h"
#include "AreaBoundary.h"
#include "Containers.h"
#include "CreatureScript.h"
#include "InstanceScript.h"
#include "MotionMaster.h"
#include "ObjectAccessor.h"
#include "PassiveAI.h"
#include "ScriptedCreature.h"
#include "SpellAuraEffects.h"
#include "SpellInfo.h"
#include "SpellScript.h"
#include "SpellScriptLoader.h"
#include "TemporarySummon.h"

#include <array>
#include <cstddef>

namespace Leeroy::VortexPinnacle
{
namespace
{
enum Spells : uint32
{
    // Asaad
    SPELL_SOTS_TARGETING = 86632,
    SPELL_SUMMON_SKYFALL_STAR = 96260,
    SPELL_CHAIN_LIGHTNING = 87622,
    SPELL_UNSTABLE_GROUNDING_FIELD = 86911,
    SPELL_SUPREMACY_OF_THE_STORM_TELEPORT = 87328,
    SPELL_SUPREMACY_OF_THE_STORM = 86930,

    // Skyfall Star
    SPELL_ARCANE_BARRAGE = 87845,

    // Storm Target
    SPELL_SOTS_SUMMON = 86658,

    // Unstable Grounding Field
    SPELL_SOTS_TRIGGER = 86926,
    SPELL_STORM_RUNE_BEAM_AA = 86981,
    SPELL_STORM_RUNE_BEAM_A = 86921,
    SPELL_STORM_RUNE_BEAM_B = 86923,
    SPELL_STORM_RUNE_BEAM_C = 86925,
    SPELL_SUPREMACY_OF_THE_STORM_SUMMON = 87518,

    // Grounding Field
    SPELL_GROUNDING_FIELD = 87514,
    SPELL_GROUNDING_FIELD_VISUAL_BEAMS = 87517
};

enum Texts
{
    SAY_AGGRO = 0,
    SAY_ANNOUNCE_UNSTABLE_GROUNDING_FIELD = 1,
    SAY_SUPREMACY_OF_THE_STORM = 2,
    SAY_DEATH = 3
};

enum Events
{
    EVENT_SUPREMACY_OF_THE_STORM = 1,
    EVENT_FALL_DOWN,
    EVENT_SUMMON_SKYFALL_STAR,
    EVENT_CHAIN_LIGHTNING,

    // Unstable Grounding Field
    EVENT_MOVE_TO_NEXT_CORNER,
    EVENT_LINK_STORM_TARGETS,
    EVENT_FINISH_TRIANGLE
};

enum MovePoints
{
    POINT_TRIANGLE_1 = 0,
    POINT_TRIANGLE_2 = 1,
    POINT_TRIANGLE_3 = 2
};

enum Data : int32
{
    DATA_RANDOM_STORM_TARGET = 0,
    DATA_PREVIOUS_STORM_TARGET = 0,
    DATA_STORM_TARGET_1 = 0,
    DATA_STORM_TARGET_2 = 1,
    DATA_STORM_TARGET_3 = 2
};

constexpr float TRIANGLE_Z = 646.7143f;
constexpr float TRIANGLE_TOP_Z = 654.7143f;

constexpr std::size_t MaxStormTargetTrios = 13;
constexpr std::size_t MaxStormTargetTrianglePoints = 3;

std::array<Position, 39> const StormTargetSummonPositions =
{
    Position(-633.771f, 490.976f, TRIANGLE_Z, 3.141593f),
    Position(-625.688f, 501.934f, TRIANGLE_Z, 3.141593f),
    Position(-620.226f, 490.892f, TRIANGLE_Z, 3.141593f),

    Position(-649.906f, 494.905f, TRIANGLE_Z, 3.141593f),
    Position(-643.214f, 503.953f, TRIANGLE_Z, 3.141593f),
    Position(-640.542f, 487.474f, TRIANGLE_Z, 3.141593f),

    Position(-637.839f, 516.186f, TRIANGLE_Z, 1.099557f),
    Position(-634.068f, 507.51f,  TRIANGLE_Z, 1.099557f),
    Position(-650.894f, 509.323f, TRIANGLE_Z, 1.099557f),

    Position(-637.01f,  530.09f,  TRIANGLE_Z, 1.099557f),
    Position(-632.167f, 521.153f, TRIANGLE_Z, 1.099557f),
    Position(-646.939f, 519.566f, TRIANGLE_Z, 1.099557f),

    Position(-628.512f, 516.988f, TRIANGLE_Z, 1.099557f),
    Position(-622.184f, 507.908f, TRIANGLE_Z, 1.099557f),
    Position(-633.148f, 499.762f, TRIANGLE_Z, 1.099557f),

    Position(-615.528f, 515.944f, TRIANGLE_Z, 1.099557f),
    Position(-609.41f,  504.675f, TRIANGLE_Z, 1.099557f),
    Position(-618.748f, 501.946f, TRIANGLE_Z, 1.099557f),

    Position(-600.986f, 522.576f, TRIANGLE_Z, 1.099557f),
    Position(-594.96f,  507.582f, TRIANGLE_Z, 1.099557f),
    Position(-605.094f, 509.141f, TRIANGLE_Z, 1.099557f),

    Position(-617.269f, 521.168f, TRIANGLE_Z, 0.0f),
    Position(-606.75f,  530.002f, TRIANGLE_Z, 0.0f),
    Position(-608.832f, 515.175f, TRIANGLE_Z, 0.0f),

    Position(-627.957f, 529.927f, TRIANGLE_Z, 0.0f),
    Position(-616.997f, 530.564f, TRIANGLE_Z, 0.0f),
    Position(-621.91f,  517.644f, TRIANGLE_Z, 0.0f),

    Position(-604.839f, 485.186f, TRIANGLE_Z, 3.141593f),
    Position(-616.885f, 496.186f, TRIANGLE_Z, 3.141593f),
    Position(-606.833f, 500.078f, TRIANGLE_Z, 3.141593f),

    Position(-600.387f, 482.604f, TRIANGLE_Z, 3.141593f),
    Position(-602.899f, 497.245f, TRIANGLE_Z, 3.141593f),
    Position(-592.599f, 500.392f, TRIANGLE_Z, 3.141593f),

    Position(-622.946f, 483.113f, TRIANGLE_Z, 3.141593f),
    Position(-613.104f, 488.776f, TRIANGLE_Z, 3.141593f),
    Position(-606.915f, 477.097f, TRIANGLE_Z, 3.141593f),

    Position(-640.717f, 480.623f, TRIANGLE_Z, 3.141593f),
    Position(-627.049f, 486.917f, TRIANGLE_Z, 3.141593f),
    Position(-623.059f, 476.104f, TRIANGLE_Z, 3.141593f)
};

std::array<uint32, MaxStormTargetTrianglePoints> const StormRuneBeamSpellsGroundingField =
{
    SPELL_STORM_RUNE_BEAM_AA,
    SPELL_STORM_RUNE_BEAM_B,
    SPELL_STORM_RUNE_BEAM_C
};

std::array<uint32, MaxStormTargetTrianglePoints> const StormRuneBeamSpellsStormTarget =
{
    SPELL_STORM_RUNE_BEAM_A,
    SPELL_STORM_RUNE_BEAM_B,
    SPELL_STORM_RUNE_BEAM_C
};

// The triangle of the trio Asaad chose, by its Storm Targets; a corner whose target is gone stays at 0, 0, 0, as CPP's.
TriangleBoundary StormTriangle(Creature* asaad)
{
    std::array<Position, MaxStormTargetTrianglePoints> corners;
    for (std::size_t i = 0; i < corners.size(); ++i)
        if (Creature* stormTarget = ObjectAccessor::GetCreature(*asaad,
            asaad->AI()->GetGUID(DATA_STORM_TARGET_1 + int32(i))))
            corners[i] = stormTarget->GetPosition();

    return TriangleBoundary(corners[0], corners[1], corners[2]);
}
}

struct boss_asaad : public VortexPinnacleBossAI
{
    explicit boss_asaad(Creature* creature) : VortexPinnacleBossAI(creature, DATA_ASAAD) { }

    void JustEngagedWith(Unit* who) override
    {
        VortexPinnacleBossAI::JustEngagedWith(who);
        Talk(SAY_AGGRO);

        for (std::size_t i = 0; i < StormTargetSummonPositions.size(); ++i)
            if (Creature* stormTarget = DoSummon(NPC_STORM_TARGET, StormTargetSummonPositions[i]))
                _stormTargetData[i / MaxStormTargetTrianglePoints][i % MaxStormTargetTrianglePoints] =
                    stormTarget->GetGUID();

        events.ScheduleEvent(EVENT_SUMMON_SKYFALL_STAR, 10s);
        events.ScheduleEvent(EVENT_CHAIN_LIGHTNING, 14s);
        events.ScheduleEvent(EVENT_SUPREMACY_OF_THE_STORM, 18s);
    }

    void JustDied(Unit* killer) override
    {
        Talk(SAY_DEATH);
        FallDown();
        VortexPinnacleBossAI::JustDied(killer);
    }

    void EnterEvadeMode(EvadeReason why) override
    {
        VortexPinnacleBossAI::EnterEvadeMode(why);
        Cpp::DespawnAtEvade(me);
    }

    void JustSummoned(Creature* summon) override
    {
        summons.Summon(summon);

        switch (summon->GetEntry())
        {
            case NPC_UNSTABLE_GROUNDING_FIELD:
                me->AttackStop();
                me->SetReactState(REACT_PASSIVE);
                Talk(SAY_ANNOUNCE_UNSTABLE_GROUNDING_FIELD, summon);
                Talk(SAY_SUPREMACY_OF_THE_STORM, summon);
                DoCast(summon, SPELL_UNSTABLE_GROUNDING_FIELD);
                break;
            case NPC_GROUNDING_FIELD_ASAAD:
                me->InterruptNonMeleeSpells(true);
                DoCastAOE(SPELL_SUPREMACY_OF_THE_STORM_TELEPORT);
                DoCastSelf(SPELL_SUPREMACY_OF_THE_STORM);
                me->SetDisableGravity(true);
                me->SetHover(true);

                events.ScheduleEvent(EVENT_SUMMON_SKYFALL_STAR, 12s);
                events.ScheduleEvent(EVENT_FALL_DOWN, 7s);
                events.ScheduleEvent(EVENT_CHAIN_LIGHTNING, 25s);
                events.ScheduleEvent(EVENT_SUPREMACY_OF_THE_STORM, 33s);
                break;
            case NPC_SKYFALL_STAR:
                summon->CastSpell(static_cast<Unit*>(nullptr), SPELL_ARCANE_BARRAGE, false);
                break;
            default:
                break;
        }
    }

    void SetGUID(ObjectGuid const& guid, int32 type) override
    {
        if (type != DATA_RANDOM_STORM_TARGET)
            return;

        for (std::size_t i = 0; i < _stormTargetData.size(); ++i)
            for (std::size_t j = 0; j < _stormTargetData[i].size(); ++j)
                if (_stormTargetData[i][j] == guid)
                {
                    _selectedStormTargetTrio = i;
                    _stormTargetTrioIndex = j;
                }
    }

    ObjectGuid GetGUID(int32 type) const override
    {
        switch (type)
        {
            case DATA_STORM_TARGET_1:
            case DATA_STORM_TARGET_2:
            case DATA_STORM_TARGET_3:
                return _stormTargetData[_selectedStormTargetTrio]
                    [(_stormTargetTrioIndex + std::size_t(type)) % MaxStormTargetTrianglePoints];
            default:
                return ObjectGuid::Empty;
        }
    }

    void UpdateAI(uint32 diff) override
    {
        if (!UpdateVictim())
            return;

        events.Update(diff);

        if (me->HasUnitState(UNIT_STATE_CASTING))
            return;

        while (uint32 eventId = events.ExecuteEvent())
        {
            switch (eventId)
            {
                case EVENT_SUPREMACY_OF_THE_STORM:
                    events.Reset();
                    me->CastCustomSpell(SPELL_SOTS_TARGETING, SPELLVALUE_MAX_TARGETS, 1, nullptr, false);
                    break;
                case EVENT_FALL_DOWN:
                    FallDown();
                    summons.DespawnEntry(NPC_GROUNDING_FIELD_ASAAD);
                    break;
                case EVENT_SUMMON_SKYFALL_STAR:
                    DoCastSelf(SPELL_SUMMON_SKYFALL_STAR);
                    events.Repeat(12s);
                    break;
                case EVENT_CHAIN_LIGHTNING:
                    if (Unit* target = SelectTarget(SelectTargetMethod::Random, 0, 30.0f, true))
                        DoCast(target, SPELL_CHAIN_LIGHTNING);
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
    std::array<std::array<ObjectGuid, MaxStormTargetTrianglePoints>, MaxStormTargetTrios> _stormTargetData;
    std::size_t _selectedStormTargetTrio = 0;
    std::size_t _stormTargetTrioIndex = 0;

    void FallDown()
    {
        if (!me->IsGravityDisabled())
            return;

        me->SetDisableGravity(false);
        me->SetHover(false);
        me->SetReactState(REACT_AGGRESSIVE);
    }
};

// The Unstable Grounding Field walks the chosen trio's corners with its rune beams, each Storm Target beaming to the
// one before, then calls the Grounding Field down over the triangle's middle and leaves.
struct npc_asaad_unstable_grounding_field : public Cpp::Appearing<NullCreatureAI>
{
    explicit npc_asaad_unstable_grounding_field(Creature* creature) : Cpp::Appearing<NullCreatureAI>(creature) { }

    void OnAppear() override
    {
        DoCastAOE(SPELL_SOTS_TRIGGER);

        InstanceScript* instance = me->GetInstanceScript();
        Creature* asaad = instance ? instance->GetCreature(DATA_ASAAD) : nullptr;
        if (!asaad || !asaad->IsAIEnabled)
            return;

        for (std::size_t i = 0; i < MaxStormTargetTrianglePoints; ++i)
            _stormTargetGUIDs[i] = asaad->AI()->GetGUID(DATA_STORM_TARGET_1 + int32(i));

        _events.ScheduleEvent(EVENT_MOVE_TO_NEXT_CORNER, 400ms);
    }

    void MovementInform(uint32 motionType, uint32 pointId) override
    {
        if (motionType != POINT_MOTION_TYPE)
            return;

        switch (pointId)
        {
            case POINT_TRIANGLE_1:
            case POINT_TRIANGLE_2:
                _events.ScheduleEvent(EVENT_LINK_STORM_TARGETS, 800ms);
                _events.ScheduleEvent(EVENT_MOVE_TO_NEXT_CORNER, 2s);
                break;
            case POINT_TRIANGLE_3:
                _events.ScheduleEvent(EVENT_LINK_STORM_TARGETS, 800ms);
                _events.ScheduleEvent(EVENT_FINISH_TRIANGLE, 400ms);
                break;
            default:
                break;
        }
    }

    ObjectGuid GetGUID(int32 type) const override
    {
        if (type == DATA_PREVIOUS_STORM_TARGET && _stormTargetIndex > 0)
            return _stormTargetGUIDs[_stormTargetIndex - 1];

        return ObjectGuid::Empty;
    }

    void JustSummoned(Creature* summon) override
    {
        if (summon->GetEntry() != NPC_GROUNDING_FIELD_ASAAD)
            return;

        InstanceScript* instance = me->GetInstanceScript();
        if (Creature* asaad = instance ? instance->GetCreature(DATA_ASAAD) : nullptr)
            if (asaad->IsAIEnabled)
                asaad->AI()->JustSummoned(summon);

        summon->CastSpell(summon, SPELL_GROUNDING_FIELD, false);
        summon->CastSpell(summon, SPELL_GROUNDING_FIELD_VISUAL_BEAMS, false);
    }

    void UpdateAI(uint32 diff) override
    {
        _events.Update(diff);

        while (uint32 eventId = _events.ExecuteEvent())
        {
            switch (eventId)
            {
                case EVENT_MOVE_TO_NEXT_CORNER:
                    if (_stormTargetIndex >= MaxStormTargetTrianglePoints)
                        break;

                    me->InterruptNonMeleeSpells(true);
                    DoCast(StormRuneBeamSpellsGroundingField[_stormTargetIndex]);
                    if (Creature* stormTarget = ObjectAccessor::GetCreature(*me,
                        _stormTargetGUIDs[(_stormTargetIndex + 1) % MaxStormTargetTrianglePoints]))
                    {
                        _stormTargetPositions[_stormTargetIndex] = stormTarget->GetPosition();
                        // The rune beams have no attribute that lets their caster move while channelling.
                        me->ClearUnitState(UNIT_STATE_CASTING);
                        me->GetMotionMaster()->MovePoint(POINT_TRIANGLE_1 + uint32(_stormTargetIndex),
                            _stormTargetPositions[_stormTargetIndex], FORCED_MOVEMENT_NONE, 5.0f);
                    }
                    ++_stormTargetIndex;
                    break;
                case EVENT_LINK_STORM_TARGETS:
                    if (_stormTargetIndex == 0)
                        break;

                    if (Creature* stormTarget = ObjectAccessor::GetCreature(*me,
                        _stormTargetGUIDs[_stormTargetIndex % MaxStormTargetTrianglePoints]))
                        stormTarget->CastSpell(stormTarget, StormRuneBeamSpellsStormTarget[_stormTargetIndex - 1],
                            false);
                    break;
                case EVENT_FINISH_TRIANGLE:
                {
                    float const centerX = (_stormTargetPositions[0].GetPositionX()
                        + _stormTargetPositions[1].GetPositionX() + _stormTargetPositions[2].GetPositionX()) / 3.0f;
                    float const centerY = (_stormTargetPositions[0].GetPositionY()
                        + _stormTargetPositions[1].GetPositionY() + _stormTargetPositions[2].GetPositionY()) / 3.0f;
                    me->CastSpell(centerX, centerY, TRIANGLE_TOP_Z, SPELL_SUPREMACY_OF_THE_STORM_SUMMON, false);
                    me->DespawnOrUnsummon(1s);
                    break;
                }
                default:
                    break;
            }
        }
    }

private:
    EventMap _events;
    std::array<ObjectGuid, MaxStormTargetTrianglePoints> _stormTargetGUIDs;
    std::array<Position, MaxStormTargetTrianglePoints> _stormTargetPositions;
    std::size_t _stormTargetIndex = 0;
};

// 86632 - SOTS Targeting: a Storm Target more than 20 yd from Asaad is chosen, and it calls the Unstable Grounding
// Field.
class spell_asaad_sots_targeting : public SpellScript
{
    PrepareSpellScript(spell_asaad_sots_targeting);

    bool Load() override
    {
        return GetCaster()->IsCreature();
    }

    bool Validate(SpellInfo const* /*spellInfo*/) override
    {
        return ValidateSpellInfo({ SPELL_SOTS_SUMMON });
    }

    void FilterTargets(std::list<WorldObject*>& targets)
    {
        // The Unstable Grounding Field is summoned well away from him.
        targets.remove_if([this](WorldObject const* target)
        {
            return GetCaster()->GetExactDist2d(target) <= 20.0f;
        });
    }

    void HandleDummyEffect(SpellEffIndex /*effIndex*/)
    {
        Creature* caster = GetCaster() ? GetCaster()->ToCreature() : nullptr;
        Unit* target = GetHitUnit();
        if (!caster || !caster->IsAIEnabled || !target)
            return;

        caster->AI()->SetGUID(target->GetGUID(), DATA_RANDOM_STORM_TARGET);
        target->CastSpell(static_cast<Unit*>(nullptr), SPELL_SOTS_SUMMON, false);
    }

    void Register() override
    {
        OnObjectAreaTargetSelect += SpellObjectAreaTargetSelectFn(spell_asaad_sots_targeting::FilterTargets, EFFECT_0,
            TARGET_UNIT_DEST_AREA_ENTRY);
        OnEffectHitTarget += SpellEffectFn(spell_asaad_sots_targeting::HandleDummyEffect, EFFECT_0,
            SPELL_EFFECT_DUMMY);
    }
};

// 86926 - SOTS Trigger: the field, cast at Asaad, hands itself to him as his summon.
class spell_asaad_sots_trigger : public SpellScript
{
    PrepareSpellScript(spell_asaad_sots_trigger);

    bool Validate(SpellInfo const* /*spellInfo*/) override
    {
        return ValidateSpellInfo({ SPELL_UNSTABLE_GROUNDING_FIELD });
    }

    void HandleScriptEffect(SpellEffIndex /*effIndex*/)
    {
        Unit* caster = GetCaster();
        if (!caster || !caster->IsCreature())
            return;

        if (Creature* creature = GetHitCreature())
            if (creature->IsAIEnabled)
                creature->AI()->JustSummoned(caster->ToCreature());
    }

    void Register() override
    {
        OnEffectHitTarget += SpellEffectFn(spell_asaad_sots_trigger::HandleScriptEffect, EFFECT_0,
            SPELL_EFFECT_SCRIPT_EFFECT);
    }
};

// Storm Rune Beam, as a Storm Target casts it: at the Storm Target the field it stands under left before.
class spell_asaad_storm_rune_beam : public SpellScript
{
    PrepareSpellScript(spell_asaad_storm_rune_beam);

    bool Load() override
    {
        return GetCaster()->IsCreature() && GetCaster()->GetEntry() != NPC_UNSTABLE_GROUNDING_FIELD;
    }

    void SetTarget(WorldObject*& target)
    {
        if (Creature* groundingField = GetCaster()->FindNearestCreature(NPC_UNSTABLE_GROUNDING_FIELD, 5.0f))
            if (groundingField->IsAIEnabled)
                target = ObjectAccessor::GetCreature(*GetCaster(),
                    groundingField->AI()->GetGUID(DATA_PREVIOUS_STORM_TARGET));
    }

    void Register() override
    {
        OnObjectTargetSelect += SpellObjectTargetSelectFn(spell_asaad_storm_rune_beam::SetTarget, EFFECT_0,
            TARGET_UNIT_NEARBY_ENTRY);
    }
};

// 87517 - Grounding Field Visual Beams: one beam at each corner of the chosen trio.
class spell_asaad_grounding_field_visual_beams : public SpellScript
{
    PrepareSpellScript(spell_asaad_grounding_field_visual_beams);

    bool Load() override
    {
        return GetCaster()->GetInstanceScript() != nullptr;
    }

    void SetCorner(WorldObject*& target, int32 corner)
    {
        Creature* asaad = GetCaster()->GetInstanceScript()->GetCreature(DATA_ASAAD);
        if (asaad && asaad->IsAIEnabled)
            target = ObjectAccessor::GetCreature(*GetCaster(), asaad->AI()->GetGUID(corner));
    }

    void SetTarget1(WorldObject*& target)
    {
        SetCorner(target, DATA_STORM_TARGET_1);
    }

    void SetTarget2(WorldObject*& target)
    {
        SetCorner(target, DATA_STORM_TARGET_2);
    }

    void SetTarget3(WorldObject*& target)
    {
        SetCorner(target, DATA_STORM_TARGET_3);
    }

    void Register() override
    {
        OnObjectTargetSelect += SpellObjectTargetSelectFn(spell_asaad_grounding_field_visual_beams::SetTarget1,
            EFFECT_0, TARGET_UNIT_NEARBY_ENTRY);
        OnObjectTargetSelect += SpellObjectTargetSelectFn(spell_asaad_grounding_field_visual_beams::SetTarget2,
            EFFECT_1, TARGET_UNIT_NEARBY_ENTRY);
        OnObjectTargetSelect += SpellObjectTargetSelectFn(spell_asaad_grounding_field_visual_beams::SetTarget3,
            EFFECT_2, TARGET_UNIT_NEARBY_ENTRY);
    }
};

// The beams' end stops the field's cast.
class spell_asaad_grounding_field_visual_beams_aura : public AuraScript
{
    PrepareAuraScript(spell_asaad_grounding_field_visual_beams_aura);

    void AfterRemove(AuraEffect const* /*aurEff*/, AuraEffectHandleModes /*mode*/)
    {
        GetTarget()->InterruptNonMeleeSpells(true);
    }

    void Register() override
    {
        AfterEffectRemove += AuraEffectRemoveFn(spell_asaad_grounding_field_visual_beams_aura::AfterRemove, EFFECT_0,
            SPELL_AURA_DUMMY, AURA_EFFECT_HANDLE_REAL);
        AfterEffectRemove += AuraEffectRemoveFn(spell_asaad_grounding_field_visual_beams_aura::AfterRemove, EFFECT_1,
            SPELL_AURA_DUMMY, AURA_EFFECT_HANDLE_REAL);
        AfterEffectRemove += AuraEffectRemoveFn(spell_asaad_grounding_field_visual_beams_aura::AfterRemove, EFFECT_2,
            SPELL_AURA_DUMMY, AURA_EFFECT_HANDLE_REAL);
    }
};

// Grounding Field: only those inside the chosen trio's triangle.
class spell_asaad_grounding_field : public SpellScript
{
    PrepareSpellScript(spell_asaad_grounding_field);

    bool Load() override
    {
        return GetCaster()->GetInstanceScript() != nullptr;
    }

    void FilterTargets(std::list<WorldObject*>& targets)
    {
        if (targets.empty())
            return;

        Creature* asaad = GetCaster()->GetInstanceScript()->GetCreature(DATA_ASAAD);
        if (!asaad || !asaad->IsAIEnabled)
            return;

        TriangleBoundary const boundary = StormTriangle(asaad);
        targets.remove_if([&boundary](WorldObject const* target)
        {
            return !boundary.IsWithinBoundary(target);
        });
    }

    void Register() override
    {
        OnObjectAreaTargetSelect += SpellObjectAreaTargetSelectFn(spell_asaad_grounding_field::FilterTargets, EFFECT_0,
            TARGET_UNIT_SRC_AREA_ENEMY);
    }
};

// 86715 - Supremacy of the Storm: the visual on five of its targets.
class spell_asaad_supremacy_of_the_storm_visual : public SpellScript
{
    PrepareSpellScript(spell_asaad_supremacy_of_the_storm_visual);

    void FilterTargets(std::list<WorldObject*>& targets)
    {
        if (targets.empty())
            return;

        Acore::Containers::RandomResize(targets, 5);
    }

    void Register() override
    {
        OnObjectAreaTargetSelect += SpellObjectAreaTargetSelectFn(
            spell_asaad_supremacy_of_the_storm_visual::FilterTargets, EFFECT_0, TARGET_UNIT_SRC_AREA_ENTRY);
    }
};

// 87553 - Supremacy of the Storm: everyone outside the chosen trio's triangle. The field's aura comes later than the
// damage, so the triangle decides, as in CPP.
class spell_asaad_supremacy_of_the_storm_damage : public SpellScript
{
    PrepareSpellScript(spell_asaad_supremacy_of_the_storm_damage);

    bool Load() override
    {
        return GetCaster()->IsCreature();
    }

    void FilterTargets(std::list<WorldObject*>& targets)
    {
        if (targets.empty())
            return;

        Creature* caster = GetCaster()->ToCreature();
        if (!caster->IsAIEnabled)
            return;

        TriangleBoundary const boundary = StormTriangle(caster);
        targets.remove_if([&boundary](WorldObject const* target)
        {
            return boundary.IsWithinBoundary(target);
        });
    }

    void Register() override
    {
        OnObjectAreaTargetSelect += SpellObjectAreaTargetSelectFn(
            spell_asaad_supremacy_of_the_storm_damage::FilterTargets, EFFECT_0, TARGET_UNIT_SRC_AREA_ENEMY);
    }
};

void RegisterAsaad()
{
    RegisterVortexPinnacleCreatureAI(boss_asaad);
    RegisterVortexPinnacleCreatureAI(npc_asaad_unstable_grounding_field);
    RegisterSpellScript(spell_asaad_sots_targeting);
    RegisterSpellScript(spell_asaad_sots_trigger);
    RegisterSpellScript(spell_asaad_storm_rune_beam);
    RegisterSpellAndAuraScriptPair(spell_asaad_grounding_field_visual_beams,
        spell_asaad_grounding_field_visual_beams_aura);
    RegisterSpellScript(spell_asaad_grounding_field);
    RegisterSpellScript(spell_asaad_supremacy_of_the_storm_visual);
    RegisterSpellScript(spell_asaad_supremacy_of_the_storm_damage);
}
}
