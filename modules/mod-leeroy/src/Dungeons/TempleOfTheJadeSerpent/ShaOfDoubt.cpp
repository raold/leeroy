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
// Modified 2026-12 for leeroy from alexkulya/pandaria_5.4.8 e6b18fd2: boss_sha_of_doubt.cpp.
// The THANKS file above is THANKS.md of alexkulya/pandaria_5.4.8 at e6b18fd2.
// Left out: the Ghost of Lin Da-Gu, Seed of Doubt, and the noodles and Dash of Spice spells and areatriggers, which
// have no rows here; the door events, since every door is the instance's DoorData (F-H); the Sha's writes of his own
// state, BossAI's work.
// Not pandaria's: Touch of Nothingness goes on one member through AddAura (F-J); the figments come from a triggered
// cast, one for each living member (M15), and take their role from their member's spec; a figment holds its member
// in place of Draw Doubt's fixate and kills itself once it releases its doubt (I4); the end of Bounds of Reality is
// logged with its cause (I3), and a figment counts only for the Bounds that made it (M4); the fight's auras come off
// the players at the Sha's death and evade (C6).

#include "Boss.h"
#include "CreatureScript.h"
#include "InstanceScript.h"
#include "LeeroyTjsPolicy.h"
#include "Map.h"
#include "MoveSplineInit.h"
#include "ObjectAccessor.h"
#include "Player.h"
#include "ScriptedCreature.h"
#include "SpellAuras.h"
#include "SpellInfo.h"
#include "SpellScript.h"
#include "SpellScriptLoader.h"
#include "TempleOfTheJadeSerpent.h"
#include "TemporarySummon.h"

#include <algorithm>
#include <list>
#include <vector>

namespace Leeroy::Tjs
{
using namespace TjsPolicy;

namespace
{
enum Spells : uint32
{
    // The Sha of Doubt
    SPELL_WITHER_WILL = 106736,
    SPELL_TOUCH_OF_NOTHINGNESS = 106113,
    SPELL_BOUNDS_OF_REALITY = 117665,
    SPELL_FIGMENT_OF_DOUBT_2 = 106936,
    SPELL_INVISIBILITY_DETECTION = 126839,

    // The Figments of Doubt
    SPELL_SHADOWFORM = 41408,
    SPELL_GROW = 104921,
    SPELL_DROWNED_STATE = 117509,
    SPELL_DRAW_DOUBT = 106290,
    SPELL_GATHERING_DOUBT = 117570,
    SPELL_GATHERING_DOUBT_2 = 117571,
    SPELL_RELEASE_DOUBT = 106112
};

enum ShaEvents : uint32
{
    EVENT_WITHER_WILL = 1,
    EVENT_TOUCH_OF_NOTHINGNESS = 2,
    EVENT_BOUNDS_OF_REALITY = 3
};

enum FigmentEvents : uint32
{
    EVENT_GATHERING_DOUBT = 1,
    // A figment's role spells: this plus the spell's place in its role's list.
    EVENT_FIGMENT_SPELL = 10
};

// M4: a figment asks the Sha for the number of the Bounds that made it, and tells him its death with that number.
enum ShaData : uint32
{
    BOUNDS_GENERATION = 0,
    FIGMENT_DIED = 1
};

enum Texts : uint8
{
    TALK_AGGRO = 0,
    TALK_DEATH = 1,
    TALK_FIGMENT = 2,
    TALK_RESET = 3,
    TALK_SLAY = 4
};

// pandaria's EnterEvadeIfOutOfCombatArea distance.
constexpr float EvadeRange = 53.0f;
// How far the Sha looks for figments to send away.
constexpr float FigmentReach = 100.0f;
// A figment releases its doubt at this many stacks of Gathering Doubt.
constexpr uint8 ReleaseAt = 30;
// The Minions of Doubt walk this far out of the Sha's room, after a restart past Liu (as the instance's at her death).
constexpr float MinionWalk = 18.0f;
constexpr float MinionSpeed = 9.0f;
constexpr uint8 RestartMinions = 2;

enum class FigmentRole : uint8
{
    None,
    Damage,
    Healer,
    Tank
};

struct FigmentSpell
{
    uint32 spell;
    bool atVictim;
    Milliseconds first;
    Milliseconds firstMax;
    Milliseconds every;
};

// pandaria's figment spells, all stock 3.3.5 ones, by its member's role: Phantom Strike 9806 and Stun 23454 for a
// healer; Fury 15494, Blade Song 38282 and Glimpse of Madness 26108 for a damage dealer; 34199, Sanctuary 69207 and
// Stun for a tank; Siphon Essence 40291 for every figment. pandaria also declares Untamed Fury 23719 but never
// schedules it, so no role has it here either.
std::vector<FigmentSpell> const& FigmentSpells(FigmentRole role)
{
    static std::vector<FigmentSpell> const none = {
        { 40291, false, 8s, 8s, 8s }
    };
    static std::vector<FigmentSpell> const damage = {
        { 40291, false, 8s, 8s, 8s },
        { 15494, false, 5s, 5s, 5s },
        { 38282, false, 13s, 13s, 13s },
        { 26108, true, 8s, 8s, 8s }
    };
    static std::vector<FigmentSpell> const healer = {
        { 40291, false, 8s, 8s, 8s },
        { 9806, true, 20s, 20s, 20s },
        { 23454, true, 7s, 7s, 7s }
    };
    static std::vector<FigmentSpell> const tank = {
        { 40291, false, 8s, 8s, 8s },
        { 34199, false, 10s, 10s, 10s },
        { 69207, false, 8s, 12s, 10s },
        { 23454, true, 7s, 7s, 7s }
    };

    switch (role)
    {
        case FigmentRole::Damage:
            return damage;
        case FigmentRole::Healer:
            return healer;
        case FigmentRole::Tank:
            return tank;
        default:
            return none;
    }
}

// A figment's role is its member's: pandaria asked the group role of the member's spec.
FigmentRole RoleOf(Player* member)
{
    if (member->HasTankSpec())
        return FigmentRole::Tank;
    if (member->HasHealSpec())
        return FigmentRole::Healer;
    return FigmentRole::Damage;
}

// pandaria's two Minions of Doubt for a Sha that comes into the world past Liu (a restart), walking out of his room
// as the instance's do at her death. The map's summons, not his: BossAI would send his own away at his next Reset.
void ReleaseMinions(Creature* sha)
{
    for (uint8 i = 0; i < RestartMinions; ++i)
    {
        Creature* minion = sha->GetMap()->SummonCreature(NPC_MINION_OF_DOUBT, ShaSummonPosition[i]);
        if (!minion)
            continue;

        auto const [x, y] = Ahead(minion->GetPositionX(), minion->GetPositionY(), minion->GetOrientation(),
            MinionWalk);
        Movement::MoveSplineInit init(minion);
        init.MoveTo(x, y, minion->GetPositionZ());
        init.SetVelocity(MinionSpeed);
        init.Launch();
    }
}

struct boss_sha_of_doubt : public JadeBossAI
{
    explicit boss_sha_of_doubt(Creature* creature) : JadeBossAI(creature, DATA_SHA_OF_DOUBT) { }

    void InitializeAI() override
    {
        JadeBossAI::InitializeAI();
        if (!me->IsAlive())
            return;

        // Before Liu's death he can't be touched, until the instance frees him then. Past it (a restart), the Minions
        // come out a second after he does, once his grid is up.
        if (instance->GetBossState(DATA_LIU) == DONE)
        {
            Creature* sha = me;
            me->m_Events.AddEventAtOffset([sha]() { ReleaseMinions(sha); }, 1s);
        }
        else
            me->SetUnitFlag(UNIT_FLAG_NON_ATTACKABLE | UNIT_FLAG_NOT_SELECTABLE);
    }

    void Reset() override
    {
        _Reset();
        wave.Clear();
        // In Reset rather than at creation only, so an evade, which takes every aura off him, keeps it.
        me->CastSpell(me, SPELL_INVISIBILITY_DETECTION, true);
        Talk(TALK_RESET);
        me->SetReactState(REACT_DEFENSIVE);
    }

    void JustEngagedWith(Unit* who) override
    {
        JadeBossAI::JustEngagedWith(who);
        if (me->IsInEvadeMode())
            return;

        Talk(TALK_AGGRO);
        events.ScheduleEvent(EVENT_WITHER_WILL, 5s);
        events.ScheduleEvent(EVENT_TOUCH_OF_NOTHINGNESS, 1s);
        events.ScheduleEvent(EVENT_BOUNDS_OF_REALITY, 8s, 12s);
    }

    uint32 GetData(uint32 type) const override
    {
        return type == BOUNDS_GENERATION ? wave.Generation() : 0;
    }

    // A figment died: once every figment of this Bounds of Reality is dead, the Sha comes back into reality. One left
    // from an earlier Bounds counts for nothing (M4).
    void SetData(uint32 type, uint32 generation) override
    {
        if (type == FIGMENT_DIED && wave.FigmentDied(generation))
            EndBounds();
    }

    // Bounds of Reality is channeled: the core casts it in his next update, after CastSpell has returned.
    void SpellHit(Unit* caster, SpellInfo const* spellInfo) override
    {
        JadeBossAI::SpellHit(caster, spellInfo);
        if (spellInfo->Id != SPELL_BOUNDS_OF_REALITY || !me->HasAura(SPELL_BOUNDS_OF_REALITY))
            return;

        if (wave.AuraUp())
            EndBounds();
    }

    // I3: Bounds that ran its 30 s out, with figments still alive.
    void OnAuraRemove(AuraApplication* aurApp, AuraRemoveMode mode) override
    {
        if (aurApp->GetBase()->GetId() != SPELL_BOUNDS_OF_REALITY)
            return;

        if (wave.AuraGone() && mode == AURA_REMOVE_BY_EXPIRE)
            Note(instance, DATA_SHA_OF_DOUBT, "bounds_end", "expiry");
    }

    void KilledUnit(Unit* victim) override
    {
        if (victim->IsPlayer())
            Talk(TALK_SLAY);
    }

    // The beaten blow.
    void JustDied(Unit* killer) override
    {
        Note(instance, DATA_SHA_OF_DOUBT, "beaten");
        Cleanup();
        Talk(TALK_DEATH);
        JadeBossAI::JustDied(killer);
    }

    void EnterEvadeMode(EvadeReason why) override
    {
        Cleanup();
        JadeBossAI::EnterEvadeMode(why);
    }

    void UpdateAI(uint32 diff) override
    {
        if (!UpdateVictim())
            return;

        if (me->GetExactDist(me->GetHomePosition()) > EvadeRange)
        {
            EnterEvadeMode(EVADE_REASON_BOUNDARY);
            return;
        }

        events.Update(diff);
        if (me->HasUnitState(UNIT_STATE_CASTING))
            return;

        while (uint32 eventId = events.ExecuteEvent())
        {
            ExecuteEvent(eventId);
            // Two events can come due in one update, and the others ask for the Bounds' aura, not up before his next.
            if (me->HasUnitState(UNIT_STATE_CASTING))
                return;
        }

        if (!me->HasAura(SPELL_BOUNDS_OF_REALITY))
            DoMeleeAttackIfReady();
    }

    void ExecuteEvent(uint32 eventId) override
    {
        switch (eventId)
        {
            case EVENT_WITHER_WILL:
                if (!me->HasAura(SPELL_BOUNDS_OF_REALITY))
                {
                    if (Unit* target = SelectTarget(SelectTargetMethod::Random))
                    {
                        me->CastSpell(target, SPELL_WITHER_WILL, false);
                        me->CastSpell(target, SPELL_WITHER_WILL, false);
                    }
                }
                events.ScheduleEvent(EVENT_WITHER_WILL, 4s, 7s);
                break;
            case EVENT_TOUCH_OF_NOTHINGNESS:
                // F-J: on the one member through AddAura, never a cast. Its converted effect 0 is an area entry
                // target (22/7, 100 yd) with no conditions row, so a cast would put it on every unit in range
                // (Spell.cpp:9577-9587), and each holder would pulse Nothingness on its own allies
                // (SpellInfo.cpp:1083-1123). AddAura skips the cast's hit, miss and resist rolls, its reflection and
                // the cast visual; it still checks immunity (Unit::AddAura asks IsImmunedToSpell).
                if (!me->HasAura(SPELL_BOUNDS_OF_REALITY))
                    if (Unit* target = SelectTarget(SelectTargetMethod::Random, 0, 0.0f, true))
                        me->AddAura(SPELL_TOUCH_OF_NOTHINGNESS, target);
                events.ScheduleEvent(EVENT_TOUCH_OF_NOTHINGNESS, 30s);
                break;
            case EVENT_BOUNDS_OF_REALITY:
                BoundsOfReality();
                events.ScheduleEvent(EVENT_BOUNDS_OF_REALITY, 60s);
                break;
            default:
                break;
        }
    }

private:
    // The Sha phases out of reality, and each living member's doubt takes form (M15: triggered, so a stunned or
    // casting member still makes one, and the figments can end Bounds).
    void BoundsOfReality()
    {
        Talk(TALK_FIGMENT);

        std::vector<Player*> const members = Members(me->GetMap());
        std::vector<bool> alive;
        for (Player* member : members)
            alive.push_back(member->IsAlive());
        wave.Begin(FigmentCount(alive));
        me->CastSpell(me, SPELL_BOUNDS_OF_REALITY, true);

        for (Player* member : members)
            if (member->IsAlive())
                member->CastSpell(member, SPELL_FIGMENT_OF_DOUBT_2, true);
    }

    void EndBounds()
    {
        Note(instance, DATA_SHA_OF_DOUBT, "bounds_end", "figments");
        me->RemoveAurasDueToSpell(SPELL_BOUNDS_OF_REALITY);
    }

    // C6: at the Sha's death or evade, the figments go, Bounds ends unlogged, and nobody keeps the fight's auras.
    void Cleanup()
    {
        wave.Clear();

        std::list<Creature*> figments;
        me->GetCreatureListWithEntryInGrid(figments, NPC_FIGMENT_OF_DOUBT, FigmentReach);
        std::vector<ObjectGuid> casters = { me->GetGUID() };
        for (Creature* figment : figments)
            casters.push_back(figment->GetGUID());

        me->RemoveAurasDueToSpell(SPELL_BOUNDS_OF_REALITY);
        for (uint32 aura : PlayerAuras(BossSha))
            instance->DoRemoveAurasDueToSpellOnPlayers(aura);
        instance->DoRemoveAurasDueToSpellOnPlayers(SPELL_WITHER_WILL);

        // G9 also counts any aura whose caster is the Sha or a figment, and a figment's stun or strike on a member
        // outlives the figment that cast it: only single-target auras leave with their caster.
        for (Player* member : Members(me->GetMap()))
            member->RemoveAppliedAuras([&casters](AuraApplication const* aurApp)
            {
                return std::find(casters.begin(), casters.end(), aurApp->GetBase()->GetCasterGUID()) != casters.end();
            });

        for (Creature* figment : figments)
            figment->DespawnOrUnsummon();
    }

    // M4: never made anew, so no figment of an earlier pull's Bounds shares a number with this one's.
    BoundsWave wave;
};

// A member's doubt: it takes the member's looks (the instance gives them), holds the member as its only target, and
// once its doubt is gathered, releases it on the group and dies.
struct npc_figment_of_doubt : public ScriptedAI
{
    explicit npc_figment_of_doubt(Creature* creature) : ScriptedAI(creature), instance(creature->GetInstanceScript())
    {
    }

    void IsSummonedBy(WorldObject* summoner) override
    {
        me->CastSpell(me, SPELL_SHADOWFORM, true);
        me->CastSpell(me, SPELL_GROW, true);

        Creature* sha = instance ? ObjectAccessor::GetCreature(*me, instance->GetGuidData(DATA_SHA_OF_DOUBT)) : nullptr;
        if (sha && sha->IsAIEnabled)
            bounds = sha->AI()->GetData(BOUNDS_GENERATION);

        Player* member = summoner ? summoner->ToPlayer() : nullptr;
        if (!member)
            return;

        memberGUID = member->GetGUID();
        role = RoleOf(member);
        // Draw Doubt marks the member; its fixate is a dummy aura here, so the figment holds the member itself.
        me->CastSpell(member, SPELL_DRAW_DOUBT, true);
        AttackStart(member);
    }

    void JustEngagedWith(Unit* /*who*/) override
    {
        me->CastSpell(me, SPELL_GATHERING_DOUBT, true);
        events.ScheduleEvent(EVENT_GATHERING_DOUBT, 1s);

        std::vector<FigmentSpell> const& spells = FigmentSpells(role);
        for (uint32 i = 0; i < spells.size(); ++i)
            events.ScheduleEvent(EVENT_FIGMENT_SPELL + i, spells[i].first, spells[i].firstMax);
    }

    void JustDied(Unit* /*killer*/) override
    {
        me->CastSpell(me, SPELL_DROWNED_STATE, true);
        me->RemoveAurasDueToSpell(SPELL_GATHERING_DOUBT);
        me->DespawnOrUnsummon(5s);

        if (Player* member = ObjectAccessor::GetPlayer(*me, memberGUID))
            member->RemoveAurasDueToSpell(SPELL_DRAW_DOUBT, me->GetGUID());

        if (!instance || released)
            return;

        if (Creature* sha = ObjectAccessor::GetCreature(*me, instance->GetGuidData(DATA_SHA_OF_DOUBT)))
            if (sha->IsAIEnabled)
                sha->AI()->SetData(FIGMENT_DIED, bounds);
    }

    void UpdateAI(uint32 diff) override
    {
        // The member while alive here, whoever hits the figment; then whoever it hates most.
        Player* member = ObjectAccessor::GetPlayer(*me, memberGUID);
        if (member && member->IsAlive())
        {
            if (me->GetVictim() != member)
                AttackStart(member);
        }
        else if (!UpdateVictim())
            return;

        events.Update(diff);
        if (me->HasUnitState(UNIT_STATE_CASTING))
            return;

        while (uint32 eventId = events.ExecuteEvent())
        {
            if (eventId == EVENT_GATHERING_DOUBT)
            {
                if (ReleaseDoubt())
                    return;
                continue;
            }

            std::vector<FigmentSpell> const& spells = FigmentSpells(role);
            uint32 const index = eventId - EVENT_FIGMENT_SPELL;
            if (eventId < EVENT_FIGMENT_SPELL || index >= spells.size())
                continue;

            FigmentSpell const& spell = spells[index];
            if (!spell.atVictim)
                me->CastSpell(me, spell.spell, false);
            else if (Unit* victim = me->GetVictim())
                me->CastSpell(victim, spell.spell, false);
            events.ScheduleEvent(eventId, spell.every);
        }

        DoMeleeAttackIfReady();
    }

private:
    // I4: at 30 stacks the figment releases its doubt (damage to the members, a heal to the Sha) and kills itself:
    // pandaria's suicide spell is not in our data, so released figments would live on and keep fixating.
    bool ReleaseDoubt()
    {
        Aura const* doubt = me->GetAura(SPELL_GATHERING_DOUBT_2);
        if (!doubt || doubt->GetStackAmount() < ReleaseAt)
        {
            events.ScheduleEvent(EVENT_GATHERING_DOUBT, 1s);
            return false;
        }

        me->RemoveAurasDueToSpell(SPELL_GATHERING_DOUBT);
        released = true;
        me->CastSpell(me, SPELL_RELEASE_DOUBT, true);
        me->KillSelf();
        return true;
    }

    InstanceScript* const instance;
    ObjectGuid memberGUID;
    FigmentRole role = FigmentRole::None;
    // M4: the number of the Bounds that made it.
    uint32 bounds = 0;
    // It released its doubt and kills itself: that ends no Bounds, which run out in the same second.
    bool released = false;
};

// Release Doubt: its damage only on players, its heal only on the Sha. Both effects are area targets with no
// conditions here, so without these filters the damage would hit the figment's own allies and the heal every unit.
class spell_sod_release_doubt : public SpellScript
{
    PrepareSpellScript(spell_sod_release_doubt);

    void FilterPlayers(std::list<WorldObject*>& targets)
    {
        targets.remove_if([](WorldObject* object) { return !object->IsPlayer(); });
    }

    void FilterSha(std::list<WorldObject*>& targets)
    {
        targets.remove_if([](WorldObject* object)
        {
            Creature* creature = object->ToCreature();
            return !creature || creature->GetEntry() != NPC_SHA_OF_DOUBT;
        });
    }

    void Register() override
    {
        OnObjectAreaTargetSelect += SpellObjectAreaTargetSelectFn(spell_sod_release_doubt::FilterPlayers, EFFECT_0,
            TARGET_UNIT_SRC_AREA_ENEMY);
        OnObjectAreaTargetSelect += SpellObjectAreaTargetSelectFn(spell_sod_release_doubt::FilterSha, EFFECT_1,
            TARGET_UNIT_SRC_AREA_ENTRY);
    }
};
}

void RegisterShaOfDoubt()
{
    RegisterJadeSerpentCreatureAI(boss_sha_of_doubt);
    RegisterJadeSerpentCreatureAI(npc_figment_of_doubt);
    RegisterSpellScript(spell_sod_release_doubt);
}
}
