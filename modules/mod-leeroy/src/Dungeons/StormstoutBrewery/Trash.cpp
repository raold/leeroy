// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
// Red B2: a stub that breaks the absence rules of TestSbScripts.cpp and TestSbLicence.cpp on purpose, so each is seen
// to fail on its own rule. The tests read it as text; #if 0 keeps it out of the build. Green B replaces it.

#if 0
struct npc_hozen_party_animal : public ScriptedAI
{
    void DoAction(int32 action) override
    {
        me->SetImmuneToPC(true, true);
    }
};

void MacroNames()
{
    int near, far, small, IN, OUT, OPTIONAL, ERROR, DELETE, interface;
    LoadString(min(1, 2), std::max(1, 2));
}

void RegisterTrash()
{
    RegisterCreatureAI(npc_not_in_the_rows);
}
#endif
