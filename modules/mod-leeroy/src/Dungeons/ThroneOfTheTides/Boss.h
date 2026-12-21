// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#ifndef MOD_LEEROY_TOTT_BOSS_H
#define MOD_LEEROY_TOTT_BOSS_H

#include "ThroneOfTheTides.h"
#include "Containers.h"
#include "../CppCompat.h"
#include "InstanceScript.h"
#include "LeeroyTottPolicy.h"
#include "Map.h"
#include "Player.h"
#include "ScriptedCreature.h"

#include <cstddef>
#include <vector>

namespace Leeroy::Tott
{
// What the bosses do the same way: the health frame, and leaving for 30 seconds when they win.
struct TidesBossAI : public BossAI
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

// A player for a boss's mechanic, chosen by the policy (SqueezeCandidates, EnslaveCandidates) from the instance's
// players: the boss's victim is the tank, and engaged means on the boss's threat list.
inline Player* PickPlayer(Creature* boss, std::vector<std::size_t> (*candidatesOf)(std::vector<Member> const&))
{
    std::vector<Player*> players;
    std::vector<Member> members;
    Unit const* tank = boss->GetVictim();
    boss->GetMap()->DoForAllPlayers([&](Player* player)
    {
        if (player->IsGameMaster())
            return;

        players.push_back(player);
        members.push_back({ .tank = player == tank, .alive = player->IsAlive(), .charmed = player->IsCharmed(),
            .engaged = boss->GetThreatMgr().IsThreatenedBy(player, true) });
    });

    std::vector<std::size_t> const candidates = candidatesOf(members);
    return candidates.empty() ? nullptr : players[Acore::Containers::SelectRandomContainerElement(candidates)];
}
}

#endif
