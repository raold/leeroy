// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
// Red C: a stub that breaks the absence rules of TestSbBosses.cpp on purpose, so each is seen to fail on its own rule.
// The tests read it as text; #if 0 keeps it out of the build. Green C replaces it.

#if 0
struct boss_yanzhu : public BossAI
{
    void Reset() override
    {
        events.Reset();
    }

    void EnterEvadeMode(EvadeReason why) override
    {
        BossAI::EnterEvadeMode(why);
        me->DespawnOrUnsummon();
    }

    void JustDied(Unit* killer) override
    {
        me->ToTempSummon()->UnSummon();
    }

    void JustEngagedWith(Unit* who) override
    {
        me->SetHomePosition(*me);
        if (SavedHozenSlain(*instance) >= 40)
            DoCast(SPELL_YEASTY_BREW);
        me->SummonCreature(NPC_FIZZY_BUBBLE, *me, TEMPSUMMON_TIMED_DESPAWN, 12000);
    }
};

struct npc_fizzy_bubble : public ScriptedAI
{
    void Reset() override
    {
        me->DespawnOrUnsummon(12s);
    }
};

class spell_bloat_aura : public AuraScript
{
    void Apply()
    {
        GetTarget()->SummonCreature(NPC_BLOATED_STALKER, *GetTarget());
    }
};
#endif
