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
// Modified 2026-12: an AzerothCore port of the Cataclysm Preservation Project's throne_of_the_tides.cpp.
// Left out: the Ozumat vehicle at the defense system, the camera and the falling rocks, which have no data here.
// The area triggers hand each step to the instance, which decides whether the event may move (LeeroyTottPolicy).

#include "AreaTriggerScript.h"
#include "Containers.h"
#include "CreatureScript.h"
#include "GameObject.h"
#include "GameObjectAI.h"
#include "GameObjectScript.h"
#include "InstanceScript.h"
#include "LeeroyTottPolicy.h"
#include "MotionMaster.h"
#include "ObjectAccessor.h"
#include "Player.h"
#include "Random.h"
#include "ScriptedCreature.h"
#include "SpellInfo.h"
#include "SpellScript.h"
#include "SpellScriptLoader.h"
#include "ThroneOfTheTides.h"

#include <array>
#include <list>

namespace Leeroy::Tott
{
namespace
{
enum GauntletNazjar : uint32
{
    SAY_CALL_INVADERS = 0,
    SAY_RETREAT = 1,

    SPELL_MURLOC_LEASH_VISUAL_RIGHT = 74563,
    SPELL_MURLOC_LEASH_VISUAL_LEFT = 74568,
    SPELL_TRIGGER_MURLOC = 74889,
    SPELL_TRIGGER_MURLOC_END = 76890,

    EVENT_SUMMON_MURLOC_GROUP_LEFT = 1,
    EVENT_SUMMON_MURLOC_GROUP_RIGHT,
    EVENT_TRIGGER_MURLOC,
    EVENT_ESCAPE
};

enum Misc : uint32
{
    SPELL_SHOCK_DEFENSE_DEST = 86618,
    SPELL_TENTACLE_KNOCKBACK = 84566
};

constexpr uint8 GauntletInvaders = 6;
constexpr uint8 MurlocsPerSide = 5;

Position const DeepMurlocDrudgePositions[] =
{
    // Left side
    { -25.83854f, 796.2708f, 805.673f,  3.124139f },
    { -25.75174f, 799.0087f, 805.7594f, 3.141593f },
    { -29.20486f, 799.5851f, 803.6364f, 3.141593f },
    { -30.29688f, 794.8941f, 803.2464f, 3.106686f },
    { -32.35243f, 798.1597f, 801.7277f, 3.124139f },

    // Right side
    { -29.51736f, 810.2552f, 803.2809f, 3.193953f },
    { -25.79167f, 809.467f,  805.1479f, 3.176499f },
    { -27.95139f, 805.7361f, 804.0556f, 3.159046f },
    { -31.125f,   807.9219f, 802.3655f, 3.176499f },
    { -34.05556f, 810.4774f, 801.454f,  3.193953f }
};

std::array<G3D::Vector3, 7> const NazjarEscapePath =
{ {
    { -3.8368f,  802.2631f, 808.4081f },
    { 17.6632f,  802.5131f, 806.6581f },
    { 30.1632f,  791.0131f, 806.6581f },
    { 50.6632f,  780.7631f, 806.6581f },
    { 70.6632f,  792.5131f, 806.6581f },
    { 88.6632f,  804.0131f, 806.9081f },
    { 108.5174f, 802.9653f, 808.2791f }
} };

uint32 EventProgress(Player const* player)
{
    InstanceScript const* instance = player->GetInstanceScript();
    return instance ? instance->GetData(DATA_CURRENT_EVENT_PROGRESS) : 0;
}

void AdvanceEvent(Player* player, Progress to)
{
    if (InstanceScript* instance = player->GetInstanceScript())
        instance->SetData(DATA_CURRENT_EVENT_PROGRESS, static_cast<uint32>(to));
}

// Lady Naz'jar at the gauntlet: she holds two leashes of murlocs, lets one side loose every 11 seconds, and swims off
// once the six invaders from the windows are dead.
struct npc_tott_lady_nazjar : public ScriptedAI
{
    explicit npc_tott_lady_nazjar(Creature* creature) : ScriptedAI(creature), _instance(creature->GetInstanceScript()) { }

    void Reset() override
    {
        _killedInvaders = 0;
        me->SetReactState(REACT_PASSIVE);
        Talk(SAY_CALL_INVADERS);
        SummonMurlocs(true);
        SummonMurlocs(false);
        _events.Reset();
        _events.ScheduleEvent(EVENT_TRIGGER_MURLOC, 37s + 500ms);
    }

    void SummonedCreatureDies(Creature* summon, Unit* /*killer*/) override
    {
        if (summon->GetEntry() != NPC_NAZJAR_INVADER_2 && summon->GetEntry() != NPC_NAZJAR_SPIRITMENDER_2)
            return;

        if (++_killedInvaders != GauntletInvaders)
            return;

        Talk(SAY_RETREAT);
        DoCastAOE(SPELL_TRIGGER_MURLOC_END);
        if (_instance)
            if (GameObject* door = _instance->GetGameObject(DATA_ABYSSAL_MAW_DOOR_1))
                door->SetGoState(GO_STATE_ACTIVE);

        _events.Reset();
        _events.ScheduleEvent(EVENT_ESCAPE, 5s + 300ms);
    }

    void SpellHitTarget(Unit* target, SpellInfo const* spell) override
    {
        if (spell->Id == SPELL_TRIGGER_MURLOC)
        {
            bool const left = _leftMurlocs.count(target->GetGUID()) != 0;
            for (ObjectGuid const& guid : left ? _leftMurlocs : _rightMurlocs)
                if (Creature* murloc = ObjectAccessor::GetCreature(*me, guid))
                    LetLoose(murloc);

            (left ? _leftMurlocs : _rightMurlocs).clear();
            _events.ScheduleEvent(left ? EVENT_SUMMON_MURLOC_GROUP_LEFT : EVENT_SUMMON_MURLOC_GROUP_RIGHT, 13s);
        }
        else if (spell->Id == SPELL_TRIGGER_MURLOC_END)
        {
            if (Creature* murloc = target->ToCreature())
                LetLoose(murloc);
        }
    }

    void JustSummoned(Creature* summon) override
    {
        if (summon->GetEntry() == NPC_DEEP_MURLOC_DRUDGE)
            summon->SetNoCallAssistance(true);
    }

    void UpdateAI(uint32 diff) override
    {
        _events.Update(diff);

        while (uint32 eventId = _events.ExecuteEvent())
        {
            switch (eventId)
            {
                case EVENT_TRIGGER_MURLOC:
                    DoCastAOE(SPELL_TRIGGER_MURLOC, true);
                    _events.Repeat(11s);
                    break;
                case EVENT_SUMMON_MURLOC_GROUP_LEFT:
                    SummonMurlocs(true);
                    break;
                case EVENT_SUMMON_MURLOC_GROUP_RIGHT:
                    SummonMurlocs(false);
                    break;
                case EVENT_ESCAPE:
                {
                    Movement::PointsArray path(NazjarEscapePath.begin(), NazjarEscapePath.end());
                    me->GetMotionMaster()->MoveSplinePath(&path);
                    me->DespawnOrUnsummon(12s + 600ms);
                    break;
                }
                default:
                    break;
            }
        }
    }

private:
    void SummonMurlocs(bool left)
    {
        uint8 const first = left ? 0 : MurlocsPerSide;
        for (uint8 i = first; i < first + MurlocsPerSide; ++i)
        {
            if (Creature* murloc = DoSummon(NPC_DEEP_MURLOC_DRUDGE, DeepMurlocDrudgePositions[i]))
            {
                (left ? _leftMurlocs : _rightMurlocs).insert(murloc->GetGUID());
                murloc->CastSpell(me, left ? SPELL_MURLOC_LEASH_VISUAL_LEFT : SPELL_MURLOC_LEASH_VISUAL_RIGHT);
            }
        }
    }

    static void LetLoose(Creature* murloc)
    {
        if (!murloc->IsAIEnabled)
            return;

        murloc->InterruptNonMeleeSpells(false);
        murloc->AI()->DoZoneInCombat();
    }

    InstanceScript* _instance;
    EventMap _events;
    GuidSet _leftMurlocs;
    GuidSet _rightMurlocs;
    uint8 _killedInvaders = 0;
};

// Lets loose murlocs that are not fighting yet: one for Trigger Murloc, all of them at the end.
class spell_tott_trigger_murloc : public SpellScript
{
    PrepareSpellScript(spell_tott_trigger_murloc);

    void FilterTargets(std::list<WorldObject*>& targets)
    {
        targets.remove_if([](WorldObject* object)
        {
            Unit const* unit = object->ToUnit();
            return !unit || unit->IsInCombat();
        });

        if (targets.empty() || GetSpellInfo()->Id == SPELL_TRIGGER_MURLOC_END)
            return;

        Acore::Containers::RandomResize(targets, GetSpellInfo()->Effects[EFFECT_0].CalcValue());
    }

    void Register() override
    {
        OnObjectAreaTargetSelect += SpellObjectAreaTargetSelectFn(spell_tott_trigger_murloc::FilterTargets, EFFECT_0,
            TARGET_UNIT_SRC_AREA_ENTRY);
    }
};

class at_tott_first_invader_event : public AreaTriggerScript
{
public:
    at_tott_first_invader_event() : AreaTriggerScript("at_tott_first_invader_event") { }

    bool OnTrigger(Player* player, AreaTrigger const* /*trigger*/) override
    {
        AdvanceEvent(player, Progress::FirstInvaders);
        return true;
    }
};

// The console that opens the way to Ulthok: usable once Lady Naz'jar is dead (the instance keeps it unselectable
// until then, and refuses the step without her).
struct go_tott_defense_system : public GameObjectAI
{
    explicit go_tott_defense_system(GameObject* go) : GameObjectAI(go) { }

    bool GossipHello(Player* /*player*/, bool /*reportUse*/) override
    {
        if (InstanceScript* instance = me->GetInstanceScript())
        {
            me->SendCustomAnim(0);
            instance->SetData(DATA_CURRENT_EVENT_PROGRESS, static_cast<uint32>(Progress::DefenseSystem));
        }

        return false;
    }
};

class spell_tott_shock_defense_script : public SpellScript
{
    PrepareSpellScript(spell_tott_shock_defense_script);

    bool Validate(SpellInfo const* /*spellInfo*/) override
    {
        return ValidateSpellInfo({ SPELL_SHOCK_DEFENSE_DEST });
    }

    void HandleScriptEffect(SpellEffIndex /*effIndex*/)
    {
        if (Unit* caster = GetCaster())
            if (Unit* target = GetHitUnit())
                caster->CastSpell(target, SPELL_SHOCK_DEFENSE_DEST, true);
    }

    void Register() override
    {
        OnEffectHitTarget += SpellEffectFn(spell_tott_shock_defense_script::HandleScriptEffect, EFFECT_0,
            SPELL_EFFECT_SCRIPT_EFFECT);
    }
};

// Ulthok lands: the impact ends his falling visual (the effect's value names the aura).
class spell_tott_ulthok_intro_visual_impact : public SpellScript
{
    PrepareSpellScript(spell_tott_ulthok_intro_visual_impact);

    void HandleScriptEffect(SpellEffIndex /*effIndex*/)
    {
        if (Unit* caster = GetCaster())
            caster->RemoveAurasDueToSpell(uint32(GetEffectValue()));
    }

    void Register() override
    {
        OnEffectHitTarget += SpellEffectFn(spell_tott_ulthok_intro_visual_impact::HandleScriptEffect, EFFECT_0,
            SPELL_EFFECT_SCRIPT_EFFECT);
    }
};

// The defense system's sparks land anywhere within 80 yards of their trigger.
class spell_tott_shock_defense : public SpellScript
{
    PrepareSpellScript(spell_tott_shock_defense);

    void SetDest(SpellDestination& dest)
    {
        Unit* caster = GetCaster();
        if (!caster)
            return;

        dest.Relocate({ caster->GetPositionX() + frand(-80.0f, 80.0f), caster->GetPositionY() + frand(-80.0f, 80.0f),
            caster->GetPositionZ() + frand(-80.0f, 80.0f), 0.0f });
    }

    void Register() override
    {
        OnDestinationTargetSelect += SpellDestinationTargetSelectFn(spell_tott_shock_defense::SetDest, EFFECT_0,
            TARGET_DEST_CASTER_RANDOM);
    }
};

// Until the defense system runs, the leviathan's tentacles throw back anyone who comes near.
class at_tott_tentacle_knockback : public AreaTriggerScript
{
public:
    at_tott_tentacle_knockback() : AreaTriggerScript("at_tott_tentacle_knockback") { }

    bool OnTrigger(Player* player, AreaTrigger const* /*trigger*/) override
    {
        if (ProgressOf(EventProgress(player)) < Progress::DefenseSystem)
            if (Creature* trigger = player->FindNearestCreature(NPC_WORLD_TRIGGER_NOT_IMMUNE_PC, 100.0f, true))
                trigger->CastSpell(player, SPELL_TENTACLE_KNOCKBACK, true);

        return true;
    }
};

class at_tott_lady_nazjar_gauntlet : public AreaTriggerScript
{
public:
    at_tott_lady_nazjar_gauntlet() : AreaTriggerScript("at_tott_lady_nazjar_gauntlet") { }

    bool OnTrigger(Player* player, AreaTrigger const* /*trigger*/) override
    {
        AdvanceEvent(player, Progress::Gauntlet);
        return true;
    }
};

class at_tott_commander_ulthok_summon : public AreaTriggerScript
{
public:
    at_tott_commander_ulthok_summon() : AreaTriggerScript("at_tott_commander_ulthok_summon") { }

    bool OnTrigger(Player* player, AreaTrigger const* /*trigger*/) override
    {
        AdvanceEvent(player, Progress::UlthokArrived);
        return true;
    }
};

class at_tott_neptulon_intro : public AreaTriggerScript
{
public:
    at_tott_neptulon_intro() : AreaTriggerScript("at_tott_neptulon_intro") { }

    bool OnTrigger(Player* player, AreaTrigger const* /*trigger*/) override
    {
        AdvanceEvent(player, Progress::NeptulonIntro);
        return true;
    }
};
}

void RegisterTrash()
{
    RegisterThroneOfTheTidesCreatureAI(npc_tott_lady_nazjar);
    RegisterSpellScript(spell_tott_trigger_murloc);
    RegisterGameObjectAI(go_tott_defense_system);
    RegisterSpellScript(spell_tott_shock_defense_script);
    RegisterSpellScript(spell_tott_ulthok_intro_visual_impact);
    RegisterSpellScript(spell_tott_shock_defense);
    new at_tott_first_invader_event();
    new at_tott_tentacle_knockback();
    new at_tott_lady_nazjar_gauntlet();
    new at_tott_commander_ulthok_summon();
    new at_tott_neptulon_intro();
}
}
