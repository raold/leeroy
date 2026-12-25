// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

// Erunak Stonespeaker and Mindbender Ghur'sha, written here from the encounter's spells and texts: the project we port
// the dungeon from has no script for them.
//
// Erunak fights first, held by Ghur'sha; at half health he is let go, turns friendly and leaves the fight, and
// Ghur'sha comes down to fight in his place. A wipe sends both back to the start, 30 seconds later.

#include "Boss.h"
#include "CreatureScript.h"
#include "LeeroyTottPolicy.h"
#include "Log.h"
#include "ObjectAccessor.h"
#include "Player.h"
#include "PlayerScript.h"
#include "ScriptedCreature.h"
#include "SpellAuraEffects.h"
#include "SpellInfo.h"
#include "SpellMgr.h"
#include "TemporarySummon.h"
#include "ThroneOfTheTides.h"

namespace Leeroy::Tott
{
namespace
{
enum ErunakTexts : uint8
{
    SAY_ERUNAK_RELEASED = 0,
    SAY_ERUNAK_THANKS = 1
};

enum GhurshaTexts : uint8
{
    SAY_GHURSHA_ENGAGE = 0,
    SAY_GHURSHA_ENSLAVE = 1,
    SAY_GHURSHA_DEATH = 2
};

enum Spells : uint32
{
    // Erunak Stonespeaker
    SPELL_ERUNAK_HELD = 76616,
    SPELL_EMBERSTRIKE = 76165,
    SPELL_LAVA_BOLT = 76171,
    SPELL_MAGMA_SPLASH = 76170,
    SPELL_EARTH_SHARDS = 84945,

    // Mindbender Ghur'sha
    SPELL_ENSLAVE = 76207,
    SPELL_ENSLAVE_BUFF = 76213,
    SPELL_ABSORB_MAGIC = 76307,
    SPELL_ABSORB_MAGIC_HEAL = 76308,
    SPELL_MIND_FOG = 76234,
    SPELL_MIND_FOG_AURA = 76230,
    SPELL_UNRELENTING_AGONY = 76339
};

enum Events : uint32
{
    EVENT_EMBERSTRIKE = 1,
    EVENT_LAVA_BOLT,
    EVENT_MAGMA_SPLASH,
    EVENT_EARTH_SHARDS,
    EVENT_ENSLAVE,
    EVENT_ABSORB_MAGIC,
    EVENT_MIND_FOG,
    EVENT_UNRELENTING_AGONY,
    EVENT_UNRELENTING_AGONY_END
};

enum Actions : int32
{
    ACTION_RELEASE = 1,
    ACTION_GHURSHA_DEAD
};

// Earth Shards: a line of stalkers toward a player, a shard's width (the spell's radius) apart, erupting together.
constexpr uint8 EarthShardCount = 5;
constexpr float EarthShardSpacing = 5.0f;

// Unrelenting Agony pulses until it ends or Ghur'sha is interrupted; its aura alone would run for ten seconds.
constexpr Milliseconds AgonyLasts = 6s;

struct npc_tott_erunak_stonespeaker : public ScriptedAI
{
    explicit npc_tott_erunak_stonespeaker(Creature* creature) : ScriptedAI(creature),
        _instance(creature->GetInstanceScript()) { }

    void Reset() override
    {
        _events.Reset();
        _releasePending = false;
        _released = false;
        me->SetNoCallAssistance(true);
        if (_instance && _instance->GetBossState(DATA_MINDBENDER_GHURSHA) == DONE)
        {
            BeFree();
            return;
        }

        me->RestoreFaction();
        me->SetReactState(REACT_AGGRESSIVE);
    }

    void JustEngagedWith(Unit* /*who*/) override
    {
        if (!_instance)
            return;

        _instance->SetBossState(DATA_MINDBENDER_GHURSHA, IN_PROGRESS);
        _instance->SendEncounterUnit(ENCOUNTER_FRAME_ENGAGE, me);
        _events.ScheduleEvent(EVENT_EMBERSTRIKE, 11s, 14s);
        _events.ScheduleEvent(EVENT_LAVA_BOLT, 6s, 9s);
        _events.ScheduleEvent(EVENT_MAGMA_SPLASH, 15s);
        _events.ScheduleEvent(EVENT_EARTH_SHARDS, 20s);
    }

    // Ghur'sha's hold keeps him alive: he stops at half health, and is let go at his next update.
    void DamageTaken(Unit* /*attacker*/, uint32& damage, DamageEffectType /*type*/, SpellSchoolMask /*school*/) override
    {
        if (_released)
        {
            damage = 0;
            return;
        }

        damage = CappedDamage(me->GetHealth(), ErunakFloor(me->GetMaxHealth()), damage);
        if (ErunakReleased(me->GetHealth() - damage, me->GetMaxHealth()))
            _releasePending = true;
    }

    void DoAction(int32 action) override
    {
        if (action != ACTION_GHURSHA_DEAD)
            return;

        Talk(SAY_ERUNAK_THANKS);
        BeFree();
    }

    // Once let go he is out of the fight: a wipe after that is Ghur'sha's to handle.
    void EnterEvadeMode(EvadeReason why) override
    {
        if (_released)
            return;

        ScriptedAI::EnterEvadeMode(why);
        if (_instance)
        {
            _instance->SetBossState(DATA_MINDBENDER_GHURSHA, NOT_STARTED);
            _instance->SendEncounterUnit(ENCOUNTER_FRAME_DISENGAGE, me);
        }

        Cpp::DespawnAtEvade(me);
    }

    void UpdateAI(uint32 diff) override
    {
        if (_released)
            return;

        if (_releasePending)
        {
            Release();
            return;
        }

        if (!UpdateVictim())
            return;

        _events.Update(diff);

        if (me->HasUnitState(UNIT_STATE_CASTING))
            return;

        while (uint32 eventId = _events.ExecuteEvent())
        {
            switch (eventId)
            {
                case EVENT_EMBERSTRIKE:
                    DoCastVictim(SPELL_EMBERSTRIKE);
                    _events.Repeat(11s, 14s);
                    break;
                case EVENT_LAVA_BOLT:
                {
                    Unit* target = SelectTarget(SelectTargetMethod::Random, 0, -8.0f, true);
                    if (!target)
                        target = SelectTarget(SelectTargetMethod::Random, 0, 50.0f, true);
                    if (target)
                        DoCast(target, SPELL_LAVA_BOLT);
                    _events.Repeat(6s, 9s);
                    break;
                }
                case EVENT_MAGMA_SPLASH:
                    DoCastAOE(SPELL_MAGMA_SPLASH);
                    _events.Repeat(15s);
                    break;
                case EVENT_EARTH_SHARDS:
                    if (Unit* target = SelectTarget(SelectTargetMethod::Random, 0, 50.0f, true))
                        EarthShards(target);
                    _events.Repeat(20s);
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
    void EarthShards(Unit* target)
    {
        float const angle = me->GetRelativeAngle(target);
        for (uint8 i = 1; i <= EarthShardCount; ++i)
        {
            Position const pos = me->GetNearPosition(EarthShardSpacing * i, angle);
            // A stalker immune to players could pick none of them as a target (Unit::_IsValidAttackTarget).
            Creature* shard = me->SummonCreature(NPC_WORLD_TRIGGER_NOT_IMMUNE_PC, pos, TEMPSUMMON_TIMED_DESPAWN,
                4 * IN_MILLISECONDS);
            if (!shard)
                continue;

            shard->SetFaction(me->GetFaction());
            shard->m_Events.AddEventAtOffset([shard]() { shard->CastSpell(shard, SPELL_EARTH_SHARDS, true); }, 2s);
        }
    }

    void Release()
    {
        _releasePending = false;
        me->InterruptNonMeleeSpells(true);
        Talk(SAY_ERUNAK_RELEASED);
        BeFree();
        if (!_instance)
            return;

        _instance->SendEncounterUnit(ENCOUNTER_FRAME_DISENGAGE, me);
        if (Creature* ghursha = _instance->GetCreature(DATA_MINDBENDER_GHURSHA))
            if (ghursha->IsAIEnabled)
                ghursha->AI()->DoAction(ACTION_RELEASE);
    }

    // Friendly and out of the fight, for good once Ghur'sha is dead.
    void BeFree()
    {
        _released = true;
        _events.Reset();
        me->RemoveAurasDueToSpell(SPELL_ERUNAK_HELD);
        me->SetFaction(FACTION_FRIENDLY);
        me->SetReactState(REACT_PASSIVE);
        me->AttackStop();
        me->CombatStop(true);
        me->GetThreatMgr().ClearAllThreat();
        if (IsEngaged())
            EngagementOver();
    }

    InstanceScript* _instance;
    EventMap _events;
    bool _releasePending = false;
    bool _released = false;
};

struct boss_mindbender_ghursha : public TidesBossAI
{
    explicit boss_mindbender_ghursha(Creature* creature) : TidesBossAI(creature, DATA_MINDBENDER_GHURSHA) { }

    // He waits out of reach, passive, until Erunak is let go.
    void Reset() override
    {
        _Reset();
        _released = false;
        _agonyRunning = false;
        _enslaved.Clear();
        _enslavedMs = 0;
        me->SetReactState(REACT_PASSIVE);
        me->RemoveAurasDueToSpell(SPELL_UNRELENTING_AGONY);
    }

    void DoAction(int32 action) override
    {
        if (action != ACTION_RELEASE || _released)
            return;

        _released = true;
        me->RemoveUnitFlag(UNIT_FLAG_NOT_SELECTABLE | UNIT_FLAG_IMMUNE_TO_PC);
        me->SetReactState(REACT_AGGRESSIVE);
        Talk(SAY_GHURSHA_ENGAGE);
        events.ScheduleEvent(EVENT_ENSLAVE, 10s);
        events.ScheduleEvent(EVENT_ABSORB_MAGIC, 20s, 25s);
        events.ScheduleEvent(EVENT_MIND_FOG, 15s, 18s);
        events.ScheduleEvent(EVENT_UNRELENTING_AGONY, 25s);
        // TDB's template keeps him out of combat (CREATURE_FLAG_EXTRA_CANNOT_ENTER_COMBAT), as the hidden phase wants;
        // a respawn brings that back.
        me->SetIsCombatDisallowed(false);
        DoZoneInCombat();
    }

    ObjectGuid GetGUID(int32 type) const override
    {
        return type == DATA_GHURSHA_ENSLAVED ? _enslaved : ObjectGuid::Empty;
    }

    void EnterEvadeMode(EvadeReason why) override
    {
        FreeEnslaved(EnslaveEnd::Reset);
        if (Creature* erunak = instance->GetCreature(DATA_ERUNAK_STONESPEAKER))
            Cpp::DespawnAtEvade(erunak);

        TidesBossAI::EnterEvadeMode(why);
    }

    void JustDied(Unit* killer) override
    {
        FreeEnslaved(EnslaveEnd::GhurshaDead);
        TidesBossAI::JustDied(killer);
        Talk(SAY_GHURSHA_DEATH);
        if (Creature* erunak = instance->GetCreature(DATA_ERUNAK_STONESPEAKER))
            if (erunak->IsAIEnabled)
                erunak->AI()->DoAction(ACTION_GHURSHA_DEAD);
    }

    void JustSummoned(Creature* summon) override
    {
        summons.Summon(summon);
        if (summon->GetEntry() == NPC_MIND_FOG)
            summon->CastSpell(summon, SPELL_MIND_FOG_AURA, true);
    }

    // Absorb Magic's aura absorbs nothing itself: an amount below zero keeps it up whatever hits him, and DamageTaken
    // turns the magic into healing.
    void SpellHit(Unit* /*caster*/, SpellInfo const* spell) override
    {
        if (spell->Id == SPELL_ABSORB_MAGIC)
        {
            if (AuraEffect* absorb = me->GetAuraEffect(SPELL_ABSORB_MAGIC, EFFECT_0))
                absorb->ChangeAmount(-1);
            return;
        }

        if (_agonyRunning && spell->HasEffect(SPELL_EFFECT_INTERRUPT_CAST))
        {
            LOG_INFO("module.leeroy", "tott_agony_interrupted spell={}", spell->Id);
            EndAgony();
        }
    }

    void DamageTaken(Unit* /*attacker*/, uint32& damage, DamageEffectType /*type*/, SpellSchoolMask school) override
    {
        if (!me->HasAura(SPELL_ABSORB_MAGIC))
            return;

        uint32 const heal = AbsorbMagicHeal(damage, uint32(school));
        if (!heal)
            return;

        damage -= heal;
        me->CastCustomSpell(SPELL_ABSORB_MAGIC_HEAL, SPELLVALUE_BASE_POINT0, int32(heal), me, true);
    }

    void UpdateAI(uint32 diff) override
    {
        // Unrelenting Agony runs only when he casts it, whatever aura his template row gives him.
        if (!_agonyRunning && me->HasAura(SPELL_UNRELENTING_AGONY))
            me->RemoveAurasDueToSpell(SPELL_UNRELENTING_AGONY);

        if (!_released)
            return;

        // Ahead of UpdateVictim: the charm ends on time even in an update without a victim.
        WatchEnslaved(diff);
        if (!UpdateVictim())
            return;

        events.Update(diff);

        if (me->HasUnitState(UNIT_STATE_CASTING))
            return;

        while (uint32 eventId = events.ExecuteEvent())
        {
            switch (eventId)
            {
                case EVENT_ENSLAVE:
                    if (!_enslaved)
                        if (Player* target = PickPlayer(me, EnslaveCandidates))
                            Enslave(target);
                    events.Repeat(30s);
                    break;
                case EVENT_ABSORB_MAGIC:
                    DoCastSelf(SPELL_ABSORB_MAGIC);
                    events.Repeat(20s, 25s);
                    break;
                case EVENT_MIND_FOG:
                    if (Unit* target = SelectTarget(SelectTargetMethod::Random, 0, 100.0f, true))
                        me->SummonCreature(NPC_MIND_FOG, target->GetPosition(), TEMPSUMMON_TIMED_DESPAWN,
                            uint32(sSpellMgr->AssertSpellInfo(SPELL_MIND_FOG)->GetDuration()));
                    events.Repeat(15s, 18s);
                    break;
                case EVENT_UNRELENTING_AGONY:
                    _agonyRunning = true;
                    DoCastSelf(SPELL_UNRELENTING_AGONY, true);
                    events.ScheduleEvent(EVENT_UNRELENTING_AGONY_END, AgonyLasts);
                    events.Repeat(25s);
                    break;
                case EVENT_UNRELENTING_AGONY_END:
                    EndAgony();
                    break;
                default:
                    break;
            }
        }

        DoMeleeAttackIfReady();
    }

private:
    void Enslave(Player* target)
    {
        Talk(SAY_GHURSHA_ENSLAVE);
        float const healthPct = target->GetHealthPct();
        DoCast(target, SPELL_ENSLAVE, true);
        target->CastSpell(target, SPELL_ENSLAVE_BUFF, true);
        _enslaved = target->GetGUID();
        _enslavedMs = 0;
        LOG_INFO("module.leeroy", "{}", EnslaveLine(target->GetGUID().GetCounter(), healthPct));
    }

    Held HeldMember() const
    {
        Player* player = ObjectAccessor::GetPlayer(*me, _enslaved);
        if (!player)
            return { .here = false };

        // A priest who dies into Spirit of Redemption is still alive to the core.
        return { .alive = player->IsAlive() && !player->HasSpiritOfRedemptionAura(),
            .charmed = player->HasAura(SPELL_ENSLAVE), .healthPct = player->GetHealthPct() };
    }

    // An enslaved player goes free after twenty seconds or at half health (EnslaveEnds), and at once if the charm is
    // gone some other way.
    void WatchEnslaved(uint32 diff)
    {
        if (!_enslaved)
            return;

        _enslavedMs += diff;
        EnslaveEnd const why = EnslaveEndOf(_enslavedMs, HeldMember());
        if (why != EnslaveEnd::None)
            FreeEnslaved(why);
    }

    void FreeEnslaved(EnslaveEnd why)
    {
        if (!_enslaved)
            return;

        Held const member = HeldMember();
        if (Player* player = ObjectAccessor::GetPlayer(*me, _enslaved))
        {
            player->RemoveAurasDueToSpell(SPELL_ENSLAVE);
            player->RemoveAurasDueToSpell(SPELL_ENSLAVE_BUFF);
        }

        LOG_INFO("module.leeroy", "{}", EnslaveEndLine(_enslaved.GetCounter(), _enslavedMs, member, why));
        _enslaved.Clear();
        _enslavedMs = 0;
    }

    void EndAgony()
    {
        _agonyRunning = false;
        events.CancelEvent(EVENT_UNRELENTING_AGONY_END);
        me->RemoveAurasDueToSpell(SPELL_UNRELENTING_AGONY);
    }

    ObjectGuid _enslaved;
    uint32 _enslavedMs = 0;
    bool _released = false;
    bool _agonyRunning = false;
};

// A logout saves Enslave's strength with the player: whoever logs in outside the dungeon loses it and the charm. In
// the dungeon the instance's OnPlayerEnter decides, by who Ghur'sha holds.
class TottEnslaveLoginScript : public PlayerScript
{
public:
    TottEnslaveLoginScript() : PlayerScript("LeeroyTottEnslaveLogin", { PLAYERHOOK_ON_LOGIN }) { }

    void OnPlayerLogin(Player* player) override
    {
        if (!EnslaveLeftTheFight(player->GetMapId()))
            return;

        for (uint32 aura : EnslaveAuras())
            player->RemoveAurasDueToSpell(aura);
    }
};
}

void RegisterErunakGhursha()
{
    RegisterThroneOfTheTidesCreatureAI(npc_tott_erunak_stonespeaker);
    RegisterThroneOfTheTidesCreatureAI(boss_mindbender_ghursha);
    new TottEnslaveLoginScript();
}
}
