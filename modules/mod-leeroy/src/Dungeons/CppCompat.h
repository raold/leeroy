// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#ifndef MOD_LEEROY_CPP_COMPAT_H
#define MOD_LEEROY_CPP_COMPAT_H

#include "Creature.h"
#include "CreatureAI.h"
#include "Duration.h"
#include "LeeroyCppAppear.h"
#include "ScriptedCreature.h"

// What the Cataclysm Preservation Project's core has and ours does not, for scripts ported from it.
namespace Leeroy::Cpp
{
// CPP's JustAppeared(): once when the creature is first in the world and once after each respawn
// (Leeroy::Cpp::AppearsAt).
template <class Base>
struct Appearing : public Base
{
    using Base::Base;

    void InitializeAI() override
    {
        Base::InitializeAI();
        if (this->me->IsAlive() && AppearsAt(AiHook::InitializeAI, this->me->IsSummon()))
            OnAppear();
    }

    void JustRespawned() override
    {
        Base::JustRespawned();
        if (AppearsAt(AiHook::JustRespawned, this->me->IsSummon()))
            OnAppear();
    }

    virtual void OnAppear() = 0;
};

// CPP's _DespawnAtEvade(): a boss that wins is gone at once and stands at their post again 30 seconds later.
inline void DespawnAtEvade(Creature* creature)
{
    if (creature->IsAlive())
        creature->DespawnOnEvade(30s);
}

// CPP's MakeInterruptable().
inline void MakeInterruptible(Creature* creature, bool interruptible)
{
    creature->ApplySpellImmune(0, IMMUNITY_MECHANIC, MECHANIC_INTERRUPT, !interruptible);
}

// CPP's AttackStartEvent: a creature that rises before it fights.
inline void FightAfter(Creature* creature, Milliseconds delay)
{
    creature->SetReactState(REACT_PASSIVE);
    creature->m_Events.AddEventAtOffset([creature]()
    {
        creature->SetReactState(REACT_AGGRESSIVE);
        if (creature->IsAIEnabled)
            creature->AI()->DoZoneInCombat();
    }, delay);
}
}

#endif
