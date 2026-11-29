// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "AllMapScript.h"
#include "InstanceScript.h"
#include "Log.h"
#include "Map.h"

namespace Leeroy::RaidCompletion
{
// ulduar.h explicitly aligns its boss slots with DungeonEncounter.dbc. Both
// Mimiron encounter rows (754/768) credit entry 33432 at index 10. That vehicle
// despawns alive: boss_mimiron awards the achievement and sets DONE, but never
// reaches KillRewarder/Map::UpdateEncounterState. SaveToDB saves boss states,
// not completedEncounters, which the save's lock, the offline raids' earned
// kills and dungeon-clear's boss routing all read.
constexpr uint32 UlduarMap = 603;
constexpr uint32 MimironSlot = 10;
constexpr uint32 MimironMask = 1u << MimironSlot;

void Reconcile(Map* map)
{
    if (!map || map->GetId() != UlduarMap || !map->IsDungeon())
        return;
    InstanceMap* instance = map->ToInstanceMap();
    InstanceScript* script = instance ? instance->GetInstanceScript() : nullptr;
    if (!script || script->GetBossState(MimironSlot) != DONE)
        return;
    uint32 const mask = script->GetCompletedEncounterMask();
    if (mask & MimironMask)
        return;

    // Read the actual accepted state on a map tick, never the pre-SetBossState
    // hook (which can still be refused). Also repairs a loaded DONE save. Do
    // not replay kill/achievement/loot events when reconciling either case.
    script->SetCompletedEncountersMask(mask | MimironMask, true);
    LOG_INFO("module.leeroy", "raid_completion_reconciled map={} instance={} boss={} mask={}",
        map->GetId(), map->GetInstanceId(), MimironSlot, script->GetCompletedEncounterMask());
}

class CompletionScript final : public AllMapScript
{
public:
    CompletionScript() : AllMapScript("leeroy_raid_completion", {ALLMAPHOOK_ON_MAP_UPDATE}) { }
    void OnMapUpdate(Map* map, uint32) override { Reconcile(map); }
};
}

void AddSC_leeroy_raid_completion()
{
    new Leeroy::RaidCompletion::CompletionScript();
}
