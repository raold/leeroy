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
// Modified 2026-12 for leeroy from alexkulya/pandaria_5.4.8 e6b18fd2: boss_yanzhu_the_uncasked.cpp.
// The THANKS file above is THANKS.md of alexkulya/pandaria_5.4.8 at e6b18fd2.
// Left out: the brews he never draws here and their creatures, riding a Fizzy Bubble, and the seats that held his
// shields and Bloat's sprays (decision 7).
// Not pandaria's: he stands unseen in his row until Gao's third wave is down (decision 4), and then waits to be pulled;
// his shields hang at + 3 yd, in melee reach; Bloat's two sprays are creatures that stand on their host; the bubbles
// shelter whoever is under them, and go with his channel, not after 12 s; the first shields come in the 6 to 14 s
// pandaria names, where a slip in its C++ always gives 6; Blackout Brew reads the ground a member covered as well as
// their movement flags; a brew ends with its caster's fight, so none lands or counts once they are dead or gone home.
// Each Bloat, spray and Blackout Drunk is numbered for the log.

#include "Boss.h"
#include "../CppCompat.h"
#include "CreatureScript.h"
#include "InstanceScript.h"
#include "LeeroySbPolicy.h"
#include "Log.h"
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
#include "TemporarySummon.h"

#include <list>
#include <vector>

namespace Leeroy::Sb
{
namespace
{
enum YanZhuSpells : uint32
{
    SPELL_BLOAT_SPRAY = 106549,
    SPELL_YAN_BUBBLE_SHIELD = 106563,
    SPELL_FIZZY_BUBBLE = 114458,
    SPELL_YAN_BREW_BOLT = 114548,
    SPELL_CARBONATION = 115003
};

enum YanZhuEvents : uint32
{
    EVENT_BUBBLE_SHIELD = 1,
    EVENT_BLOAT,
    EVENT_CARBONATION,
    EVENT_BLACKOUT
};

constexpr float ShieldRise = 3.0f;
constexpr float BloatReach = 50.0f;
constexpr float BubbleSpread = 20.0f;
constexpr float BrewReach = 100.0f;
}

struct boss_yanzhu : public Cpp::Appearing<SbBossAI>
{
    explicit boss_yanzhu(Creature* creature) : Appearing(creature, DATA_YAN_ZHU) { }

    void OnAppear() override
    {
        me->SetCombatMovement(false);
        Show(YanZhuOnAppear(SavedGaoWaves(*instance), BossEncounter(instance, DATA_YAN_ZHU)) != YanZhuState::Inert);
    }

    void DoAction(int32 action) override
    {
        if (action == ACTION_YAN_ZHU_APPEAR)
            Show(true);
    }

    void JustEngagedWith(Unit* who) override
    {
        SbBossAI::JustEngagedWith(who);
        events.ScheduleEvent(EVENT_BUBBLE_SHIELD, 6s, 14s);
        events.ScheduleEvent(EVENT_BLOAT, 8s);
        events.ScheduleEvent(EVENT_BLACKOUT, 8s);
        events.ScheduleEvent(EVENT_CARBONATION, 9s, 17s);
    }

    // pandaria's clock stands still while he casts. The room watch keeps its own. He never moves: a victim out of his
    // reach gets a bolt at each swing.
    void UpdateAI(uint32 diff) override
    {
        if (me->HasUnitState(UNIT_STATE_CASTING))
            events.DelayEvents(Milliseconds(diff));
        SbBossAI::UpdateAI(diff);

        Unit* victim = me->GetVictim();
        if (victim && !me->IsWithinMeleeRange(victim))
            DoSpellAttackIfReady(SPELL_YAN_BREW_BOLT);
    }

    void ExecuteEvent(uint32 eventId) override
    {
        switch (eventId)
        {
            case EVENT_BUBBLE_SHIELD:
                if (me->HasAura(SPELL_YAN_BUBBLE_SHIELD))
                {
                    events.Repeat(10s);
                    break;
                }
                for (uint8 shield = 0; shield < kBubbleShields; ++shield)
                {
                    Spot const spot = ShieldSpot(SpotOf(me), shield);
                    if (me->SummonCreature(NPC_BUBBLE_SHIELD, spot.x, spot.y, me->GetPositionZ() + ShieldRise, 0.0f,
                        TEMPSUMMON_CORPSE_DESPAWN))
                        me->AddAura(SPELL_YAN_BUBBLE_SHIELD, me);
                }
                events.Repeat(30s);
                break;
            case EVENT_BLOAT:
                if (Unit* target = SelectTarget(SelectTargetMethod::Random, 0, BloatReach, true))
                {
                    DoCast(target, SPELL_BLOAT);
                    events.Repeat(10s, 18s);
                }
                else
                    events.Repeat(1s);
                break;
            case EVENT_CARBONATION:
                summons.DespawnEntry(NPC_FIZZY_BUBBLE);
                if (DoCastSelf(SPELL_CARBONATION) != SPELL_CAST_OK)
                {
                    events.Repeat(1s, 2s);
                    break;
                }
                for (uint8 bubble = 0; bubble < kFizzyBubbles; ++bubble)
                {
                    Position spot = me->GetRandomNearPosition(BubbleSpread);
                    if (!bubble)
                    {
                        Unit* victim = me->GetVictim();
                        Spot const melee = MeleeBubble(SpotOf(me), SpotOf(victim ? victim : me));
                        spot.Relocate(melee.x, melee.y, me->GetPositionZ());
                    }
                    spot.m_positionZ += frand(1.5f, 3.0f);
                    me->SummonCreature(NPC_FIZZY_BUBBLE, spot, TEMPSUMMON_MANUAL_DESPAWN);
                }
                events.Repeat(35s, 48s);
                break;
            case EVENT_BLACKOUT:
                DoCastSelf(SPELL_BLACKOUT_BREW);
                events.Repeat(8s);
                break;
            default:
                break;
        }
    }

    // The bubbles leave with the channel, and with one broken off in its cast.
    void OnAuraRemove(AuraApplication* aurApp, AuraRemoveMode /*mode*/) override
    {
        if (aurApp->GetBase()->GetId() == SPELL_CARBONATION)
            summons.DespawnEntry(NPC_FIZZY_BUBBLE);
    }

    void OnSpellFailed(SpellInfo const* spell) override
    {
        SbBossAI::OnSpellFailed(spell);
        if (spell->Id == SPELL_CARBONATION)
            summons.DespawnEntry(NPC_FIZZY_BUBBLE);
    }

private:
    void Show(bool shown)
    {
        HoldFight(me, !shown);
        me->SetVisible(shown);
        if (shown)
            me->RemoveUnitFlag(UNIT_FLAG_NOT_SELECTABLE);
        else
            me->SetUnitFlag(UNIT_FLAG_NOT_SELECTABLE);
    }
};

namespace
{
// 65522, Yan-Zhu's and the Bubbling Alementals': it bursts rather than dies, and takes one of their stacks with it.
struct npc_bubble_shield : public ScriptedAI
{
    using ScriptedAI::ScriptedAI;

    void InitializeAI() override
    {
        ScriptedAI::InitializeAI();
        me->SetCombatMovement(false);
    }

    void DamageTaken(Unit* /*attacker*/, uint32& damage, DamageEffectType /*damagetype*/,
        SpellSchoolMask /*damageSchoolMask*/) override
    {
        if (damage < me->GetHealth())
            return;

        // It stays in the world until the tick is over, so another hit may still find it.
        damage = 0;
        if (popped)
            return;

        popped = true;
        if (TempSummon* summon = me->ToTempSummon())
            if (Unit* shielded = summon->GetSummonerUnit())
                shielded->RemoveAuraFromStack(shielded->GetEntry() == NPC_YAN_ZHU ? uint32(SPELL_YAN_BUBBLE_SHIELD)
                    : uint32(SPELL_BUBBLE_SHIELD));
        me->DespawnOrUnsummon();
    }

    bool popped = false;
};

// 59799: whoever stands under it is spared Carbonation's silence.
struct npc_fizzy_bubble : public ScriptedAI
{
    using ScriptedAI::ScriptedAI;

    void InitializeAI() override
    {
        ScriptedAI::InitializeAI();
        me->SetReactState(REACT_PASSIVE);
        me->SetCanFly(true);
        me->SetDisableGravity(true);
        me->AddAura(SPELL_FIZZY_BUBBLE, me);
    }
};

// 59482: one of a Bloat's two sprays. It stands on its host, one facing as they do and one away, while they carry its
// summoner's Bloat.
struct npc_bloated_stalker : public ScriptedAI
{
    using ScriptedAI::ScriptedAI;

    void InitializeAI() override
    {
        ScriptedAI::InitializeAI();
        me->SetReactState(REACT_PASSIVE);
        me->SetUnitFlag(UNIT_FLAG_NON_ATTACKABLE | UNIT_FLAG_NOT_SELECTABLE);
    }

    void SetGUID(ObjectGuid const& guid, int32 /*id*/) override
    {
        host = guid;
    }

    ObjectGuid GetGUID(int32 /*id*/) const override
    {
        return host;
    }

    void SetData(uint32 type, uint32 value) override
    {
        if (type == DATA_BLAST)
            spray = value;
        else if (type == DATA_BLOAT)
            bloat = value;
        else if (type == DATA_BLOAT_STALKER)
            stalker = uint8(value);
    }

    uint32 GetData(uint32 type) const override
    {
        switch (type)
        {
            case DATA_BLAST:
                return spray;
            case DATA_BLOAT:
                return bloat;
            case DATA_BLOAT_HOST:
                return host.GetCounter();
            case DATA_BLOAT_STALKER:
                return stalker;
            default:
                return 0;
        }
    }

    void UpdateAI(uint32 /*diff*/) override
    {
        Unit* carrier = ObjectAccessor::GetUnit(*me, host);
        TempSummon const* summon = me->ToTempSummon();
        if (!SprayStays(carrier, SPELL_BLOAT, summon ? summon->GetSummonerGUID() : ObjectGuid::Empty))
        {
            me->DespawnOrUnsummon();
            return;
        }

        me->UpdatePosition(carrier->GetPositionX(), carrier->GetPositionY(), carrier->GetPositionZ(),
            StalkerFacing(carrier->GetOrientation(), stalker));
    }

private:
    ObjectGuid host;
    uint32 spray = 0;
    uint32 bloat = 0;
    uint8 stalker = 0;
};

// 106546, Yan-Zhu's and the Bloated Alementals': the caster summons the sprays, so they leave with the caster's fight.
// One that lands after that fight brings none.
class spell_bloat_aura : public AuraScript
{
    PrepareAuraScript(spell_bloat_aura);

    void Swell(AuraEffect const* /*aurEff*/, AuraEffectHandleModes /*mode*/)
    {
        Unit* host = GetTarget();
        Unit* caster = GetCaster();
        if (!BrewHolds(caster))
        {
            Remove();
            return;
        }

        uint32 const bloat = NextCast();
        for (uint8 stalker = 0; stalker < kBloatStalkers; ++stalker)
        {
            Creature* spray = caster->SummonCreature(NPC_BLOATED_STALKER, host->GetPositionX(), host->GetPositionY(),
                host->GetPositionZ(), StalkerFacing(host->GetOrientation(), stalker));
            if (!spray || !spray->IsAIEnabled)
                continue;

            spray->AI()->SetGUID(host->GetGUID());
            spray->AI()->SetData(DATA_BLOAT, bloat);
            spray->AI()->SetData(DATA_BLOAT_STALKER, stalker);
            spray->CastSpell(spray, SPELL_BLOAT_SPRAY, true);
        }
    }

    void Register() override
    {
        AfterEffectApply += AuraEffectApplyFn(spell_bloat_aura::Swell, EFFECT_0, SPELL_AURA_MOD_SCALE,
            AURA_EFFECT_HANDLE_REAL);
    }
};

// 106560: a spray hits whoever is in front of it but its host. Its number is its hits' too.
class spell_sb_gushing_brew : public SpellScript
{
    PrepareSpellScript(spell_sb_gushing_brew);

    void Spray()
    {
        Creature* spray = GetCaster()->ToCreature();
        if (!spray || !spray->IsAIEnabled)
            return;

        // The stalker turns with its host without a movement of its own, so the clients hear of it here.
        spray->SendMovementFlagUpdate();
        CreatureAI* ai = spray->AI();
        uint32 const cast = NextCast();
        ai->SetData(DATA_BLAST, cast);
        LOG_INFO("module.leeroy", "sb_spray cast={} bloat={} host={} stalker={}", cast, ai->GetData(DATA_BLOAT),
            ai->GetData(DATA_BLOAT_HOST), ai->GetData(DATA_BLOAT_STALKER));
    }

    void SpareHost(std::list<WorldObject*>& targets)
    {
        Creature* spray = GetCaster()->ToCreature();
        if (!spray || !spray->IsAIEnabled)
            return;

        ObjectGuid const host = spray->AI()->GetGUID();
        targets.remove_if([host](WorldObject const* target) { return target->GetGUID() == host; });
    }

    void Register() override
    {
        BeforeCast += SpellCastFn(spell_sb_gushing_brew::Spray);
        OnObjectAreaTargetSelect += SpellObjectAreaTargetSelectFn(spell_sb_gushing_brew::SpareHost, EFFECT_ALL,
            TARGET_UNIT_CONE_ENEMY_104);
    }
};

// 114386, each second of 115003: whoever is under a living bubble is passed by.
class spell_carbonation : public SpellScript
{
    PrepareSpellScript(spell_carbonation);

    void SpareSheltered(std::list<WorldObject*>& targets)
    {
        std::list<Creature*> creatures;
        GetCaster()->GetCreatureListWithEntryInGrid(creatures, NPC_FIZZY_BUBBLE, BrewReach);
        std::vector<Spot> bubbles;
        for (Creature const* bubble : creatures)
            if (bubble->IsAlive())
                bubbles.push_back(SpotOf(bubble));

        targets.remove_if([&bubbles](WorldObject const* target) { return Sheltered(SpotOf(target), bubbles); });
    }

    void Register() override
    {
        OnObjectAreaTargetSelect += SpellObjectAreaTargetSelectFn(spell_carbonation::SpareSheltered, EFFECT_ALL,
            TARGET_UNIT_SRC_AREA_ENEMY);
    }
};

// 114548: a bolt that lands after his fight leaves no mark.
class spell_sb_brew_bolt : public AuraScript
{
    PrepareAuraScript(spell_sb_brew_bolt);

    void Mark(AuraEffect const* /*aurEff*/, AuraEffectHandleModes /*mode*/)
    {
        if (!BrewHolds(GetCaster()))
            Remove();
    }

    void Register() override
    {
        AfterEffectApply += AuraEffectApplyFn(spell_sb_brew_bolt::Mark, EFFECT_1,
            SPELL_AURA_MOD_DAMAGE_PERCENT_TAKEN, AURA_EFFECT_HANDLE_REAL);
    }
};

// 106851, Yan-Zhu's and the Stout Alementals': a stack for each second stood still, one off for each second moved, and
// nothing more once the caster's fight is over.
class spell_blackout_brew : public AuraScript
{
    PrepareAuraScript(spell_blackout_brew);

    void Remember(AuraEffect const* /*aurEff*/, AuraEffectHandleModes /*mode*/)
    {
        last = GetTarget()->GetPosition();
    }

    void Tick(AuraEffect const* /*aurEff*/)
    {
        Unit* member = GetTarget();
        Unit* caster = GetCaster();
        if (!BrewHolds(caster))
        {
            Remove();
            return;
        }

        bool const moving = BlackoutMoving(member->isMoving(), member->IsFalling(), member->GetExactDist2d(last));
        last = member->GetPosition();

        auto const [stacks, drunk] = BlackoutNext(GetStackAmount(), moving);
        if (stacks)
        {
            SetStackAmount(uint8(stacks));
            return;
        }

        // It is put on them and never cast, so no hit is seen: this is its line.
        if (drunk && caster->AddAura(SPELL_BLACKOUT_DRUNK, member))
            LOG_INFO("module.leeroy", "sb_hit spell={} target={} cast={}", uint32(SPELL_BLACKOUT_DRUNK),
                member->GetGUID().GetCounter(), NextCast());
        Remove();
    }

    void Register() override
    {
        AfterEffectApply += AuraEffectApplyFn(spell_blackout_brew::Remember, EFFECT_1, SPELL_AURA_PERIODIC_DUMMY,
            AURA_EFFECT_HANDLE_REAL);
        OnEffectPeriodic += AuraEffectPeriodicFn(spell_blackout_brew::Tick, EFFECT_1, SPELL_AURA_PERIODIC_DUMMY);
    }

    Position last;
};
}

void RegisterYanZhu()
{
    RegisterBreweryCreatureAI(boss_yanzhu);
    RegisterBreweryCreatureAI(npc_bubble_shield);
    RegisterBreweryCreatureAI(npc_fizzy_bubble);
    RegisterBreweryCreatureAI(npc_bloated_stalker);
    RegisterSpellScript(spell_bloat_aura);
    RegisterSpellScript(spell_sb_gushing_brew);
    RegisterSpellScript(spell_carbonation);
    RegisterSpellScript(spell_sb_brew_bolt);
    RegisterSpellScript(spell_blackout_brew);
}
}
