// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#ifndef MOD_LEEROY_TJS_BOSS_H
#define MOD_LEEROY_TJS_BOSS_H

#include "TempleOfTheJadeSerpent.h"
#include "InstanceScript.h"
#include "LeeroyTjsPolicy.h"
#include "Map.h"
#include "Player.h"
#include "ScriptedCreature.h"

#include <cstdint>
#include <string_view>
#include <vector>

namespace Leeroy::Tjs
{
// The instance as its scripts see it: besides the core's InstanceScript, the encounter log.
struct JadeInstance : public InstanceScript
{
    using InstanceScript::InstanceScript;

    // Logs "tjs_encounter boss=<boss> event=<event> ms= alive= deaths=[ reason=]" with the pull's clock and counts.
    virtual void Note(uint32 boss, std::string_view event, std::string_view reason) = 0;

    // Logs who a boss's fight started with (TjsPolicy::EngagedLine).
    virtual void Engaged(uint32 boss, Unit const* who) = 0;
};

// Every creature with a TJS AI is on our instance (GetJadeSerpentAI gives no AI elsewhere), so its instance is ours.
inline void Note(InstanceScript* instance, uint32 boss, std::string_view event, std::string_view reason = {})
{
    if (instance)
        static_cast<JadeInstance*>(instance)->Note(boss, event, reason);
}

// The players on the map who are not game masters.
inline std::vector<Player*> Members(Map* map)
{
    std::vector<Player*> members;
    map->DoForAllPlayers([&members](Player* player)
    {
        if (!player->IsGameMaster())
            members.push_back(player);
    });
    return members;
}

// pandaria's IsWipe(): nobody left alive but game masters.
inline bool IsWipe(Map* map)
{
    return TjsPolicy::IsWipe(map->GetPlayersCountExceptGMs(true));
}

// A scripted kill's killer (TjsPolicy::Killer): the loot recipient while alive here, else the first living member,
// else nobody, when there is no kill to give.
inline Player* Killer(Creature* victim)
{
    std::vector<Player*> living;
    std::vector<std::uint64_t> guids;
    for (Player* player : Members(victim->GetMap()))
    {
        if (player->IsAlive())
        {
            living.push_back(player);
            guids.push_back(player->GetGUID().GetRawValue());
        }
    }

    Player const* recipient = victim->GetLootRecipient();
    std::uint64_t const killer = TjsPolicy::Killer(recipient ? recipient->GetGUID().GetRawValue() : 0, guids);
    for (Player* player : living)
        if (player->GetGUID().GetRawValue() == killer)
            return player;
    return nullptr;
}

// What the bosses do the same way: the health frame, and the log of who their fight started with. They evade in
// place, never despawning: Liu is a summon, and a despawn would leave nothing to fight after a wipe (S1).
struct JadeBossAI : public BossAI
{
    JadeBossAI(Creature* creature, uint32 bossId) : BossAI(creature, bossId), boss(bossId) { }

    void JustEngagedWith(Unit* who) override
    {
        BossAI::JustEngagedWith(who);
        static_cast<JadeInstance*>(instance)->Engaged(boss, who);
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

private:
    uint32 const boss; // the core's own copy is private
};
}

#endif
