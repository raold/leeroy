// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
// Red C: a stub that breaks the absence rules of TestSbBosses.cpp on purpose, so each is seen to fail on its own rule.
// The tests read it as text; #if 0 keeps it out of the build. Green C replaces it.

#if 0
struct boss_hoptallus : public BossAI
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

    void Jump()
    {
        me->SetHomePosition(*me);
        me->CastSpell(me, 112956);
        me->m_CombatDistance = 9.0f;
    }
};
#endif
