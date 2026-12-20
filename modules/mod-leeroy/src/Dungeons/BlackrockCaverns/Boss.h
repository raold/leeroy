// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#ifndef MOD_LEEROY_BRC_BOSS_H
#define MOD_LEEROY_BRC_BOSS_H

#include "BlackrockCaverns.h"
#include "../CppCompat.h"
#include "InstanceScript.h"
#include "ScriptedCreature.h"

namespace Leeroy::Brc
{
// What all five bosses do the same way: the health frame, and leaving for 30 seconds when they win.
struct CavernsBossAI : public BossAI
{
    using BossAI::BossAI;

    void JustEngagedWith(Unit* who) override
    {
        BossAI::JustEngagedWith(who);
        instance->SendEncounterUnit(ENCOUNTER_FRAME_ENGAGE, me);
    }

    void JustDied(Unit* killer) override
    {
        BossAI::JustDied(killer);
        instance->SendEncounterUnit(ENCOUNTER_FRAME_DISENGAGE, me);
    }

    void EnterEvadeMode(EvadeReason why) override
    {
        BossAI::EnterEvadeMode(why);
        summons.DespawnAll();
        instance->SendEncounterUnit(ENCOUNTER_FRAME_DISENGAGE, me);
        Cpp::DespawnAtEvade(me);
    }
};
}

#endif
