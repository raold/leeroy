// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
// Red C: a stub that breaks the absence rules of TestSbBosses.cpp on purpose, so each is seen to fail on its own rule.
// The tests read it as text; #if 0 keeps it out of the build. Green C replaces it.

#if 0
struct boss_ook_ook : public BossAI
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
        me->SummonCreature(NPC_LEFTOVER, *me);
        me->ToTempSummon()->UnSummon();
    }

    void Jump()
    {
        me->SetHomePosition(*me);
        me->CastSpell(me, 106808);
        DoCast(SPELL_ELEVENTH);
        me->SetCombatReach(9.0f);
    }

    static constexpr uint32 SPELL_ELEVENTH = 999999;
};
#endif
