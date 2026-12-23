// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#ifndef MOD_LEEROY_STONECORE_BOSS_H
#define MOD_LEEROY_STONECORE_BOSS_H

#include "Stonecore.h"
#include "../CppCompat.h"
#include "InstanceScript.h"
#include "ScriptedCreature.h"

namespace Leeroy::Stonecore
{
// What the four bosses do the same way: the health frame, and their summons gone when they win. How each leaves after
// a win is its own: Ozruk and Azil stand in the rows and come back 30 seconds later, Corborus and Slabhide are the
// instance's summons and only the instance brings them back (decision 10).
struct StonecoreBossAI : public BossAI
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
    }
};
}

#endif
