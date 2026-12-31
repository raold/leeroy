// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#ifndef MOD_LEEROY_VORTEX_PINNACLE_BOSS_H
#define MOD_LEEROY_VORTEX_PINNACLE_BOSS_H

#include "VortexPinnacle.h"
#include "../CppCompat.h"
#include "CreatureAIImpl.h"
#include "InstanceScript.h"
#include "ScriptedCreature.h"

#include <optional>

class Player;

namespace Leeroy::VortexPinnacle
{
template <class AI, class T>
inline AI* GetVortexPinnacleAI(T* obj)
{
    return GetInstanceAI<AI>(obj, ScriptName);
}

#define RegisterVortexPinnacleCreatureAI(ai_name) RegisterCreatureAIWithFactory(ai_name, GetVortexPinnacleAI)

// What the trash and boss scripts ask of the instance beyond the core's data: the fall catch and its stamp.
class VortexPinnacleInstance : public InstanceScript
{
public:
    using InstanceScript::InstanceScript;

    // Catches a falling member: box is the catch box's island, nothing for a hang. The member lands at
    // CatchLanding(CatchIsland(box, the island they last stood on), the bosses' states).
    virtual void Catch(Player* player, std::optional<Island> box) = 0;
    // The time since the instance last caught the member; the maximum for never.
    virtual uint32 MsSinceCaught(ObjectGuid player) const = 0;
};

inline VortexPinnacleInstance* InstanceOf(WorldObject const* object)
{
    return dynamic_cast<VortexPinnacleInstance*>(object->GetInstanceScript());
}

// Which bosses are dead, as every rule about legs and catches asks.
inline BossStates StatesOf(InstanceScript const& instance)
{
    return { instance.GetBossState(DATA_GRAND_VIZIER_ERTAN) == DONE, instance.GetBossState(DATA_ALTAIRUS) == DONE,
        instance.GetBossState(DATA_ASAAD) == DONE };
}

// What the three bosses do the same way: their summons gone when they win. CPP's SendEncounterUnit calls are left out
// (plan, Task 5), and each boss leaves after a win by Cpp::DespawnAtEvade itself.
struct VortexPinnacleBossAI : public BossAI
{
    using BossAI::BossAI;

    void EnterEvadeMode(EvadeReason why) override
    {
        // First: the state's change takes the player auras off, and a summon still standing could put its own back.
        summons.DespawnAll();
        BossAI::EnterEvadeMode(why);
    }
};

void RegisterAltairus();
void RegisterAsaad();
void RegisterErtan();
void RegisterInstance();
void RegisterTrash();
}

#endif
