// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#ifndef MOD_LEEROY_CPP_COMPAT_H
#define MOD_LEEROY_CPP_COMPAT_H

#include "Creature.h"
#include "CreatureAI.h"

// What the Cataclysm Preservation Project's core has and ours does not, for scripts ported from it.
namespace Leeroy::Cpp
{
// CPP's JustAppeared(): once when the creature is first in the world and once after each respawn. Our core calls
// InitializeAI() for the first (the only one for a summon) and JustRespawned() for the others.
template <class Base>
struct Appearing : public Base
{
    using Base::Base;

    void InitializeAI() override
    {
        Base::InitializeAI();
        if (this->me->IsAlive())
            OnAppear();
    }

    void JustRespawned() override
    {
        Base::JustRespawned();
        OnAppear();
    }

    virtual void OnAppear() = 0;
};
}

#endif
