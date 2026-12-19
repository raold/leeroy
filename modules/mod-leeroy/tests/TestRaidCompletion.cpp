// This file is part of leeroy, released under the GNU GPL v2. See LICENSE.
#include "TestHarness.h"
#include <array>
#include <cstdint>
#include <vector>

namespace RaidCompletionTest
{
using uint32 = std::uint32_t;
enum EncounterState { NOT_STARTED, IN_PROGRESS, FAIL, DONE, SPECIAL, TO_BE_DECIDED };
struct InstanceScript
{
    std::array<EncounterState, 14> bosses{};
    uint32 mask = 0, persisted = 0, writes = 0;
    EncounterState GetBossState(uint32 id) const { return bosses.at(id); }
    uint32 GetCompletedEncounterMask() const { return mask; }
    void SetCompletedEncountersMask(uint32 next, bool save)
    {
        // Match the core's separate encounter-mask persistence path. An
        // in-memory change alone must not make the persistence assertion pass.
        if (mask == next) return;
        mask = next;
        if (save) { persisted = next; ++writes; }
    }
};
struct InstanceMap;
struct Map
{
    uint32 id = 603;
    bool dungeon = true;
    InstanceMap* instance = nullptr;
    uint32 GetId() const { return id; }
    uint32 GetInstanceId() const { return 17; }
    bool IsDungeon() const { return dungeon; }
    InstanceMap* ToInstanceMap() const { return dungeon ? instance : nullptr; }
};
struct InstanceMap : Map
{
    InstanceScript* script = nullptr;
    InstanceScript* GetInstanceScript() const { return script; }
};
constexpr std::uint16_t ALLMAPHOOK_ON_MAP_UPDATE = 6;
struct AllMapScript
{
    AllMapScript(char const*, std::vector<std::uint16_t> hooks)
    { CHECK(hooks == std::vector<std::uint16_t>{ALLMAPHOOK_ON_MAP_UPDATE}); }
    virtual ~AllMapScript() = default;
    virtual void OnMapUpdate(Map*, uint32) { }
};
#define LOG_INFO(...) do {} while (false)
#include "RaidCompletion.inc"
#undef LOG_INFO

struct Rig
{
    InstanceScript script;
    InstanceMap map;
    Leeroy::RaidCompletion::CompletionScript hook;
    Rig() { map.instance = &map; map.script = &script; }
    void Tick() { hook.OnMapUpdate(&map, 50); }
};
}

LEEROY_TEST(RaidCompletion_MimironDonePersistsOnlyMissingCredit)
{
    using namespace RaidCompletionTest;
    Rig rig;
    rig.script.mask = rig.script.persisted = 15359u; // observed cleared Ulduar save, missing only Mimiron
    rig.script.bosses[10] = DONE;
    rig.Tick();
    CHECK_EQ(rig.script.mask, 16383u);
    CHECK_EQ(rig.script.persisted, 16383u);
    CHECK_EQ(rig.script.writes, 1u);
    rig.Tick();
    CHECK_EQ(rig.script.writes, 1u); // idempotent, including a core that already awards credit
}

LEEROY_TEST(RaidCompletion_NeverCreditsAnUnfinishedOrRejectedEncounter)
{
    using namespace RaidCompletionTest;
    for (auto state : {NOT_STARTED, IN_PROGRESS, FAIL, SPECIAL, TO_BE_DECIDED})
    {
        Rig rig;
        rig.script.bosses[10] = state;
        rig.Tick();
        CHECK_EQ(rig.script.mask, 0u);
        CHECK_EQ(rig.script.persisted, 0u);
        CHECK_EQ(rig.script.writes, 0u);
    }
}

LEEROY_TEST(RaidCompletion_OnlyUlduarWithItsActualInstanceScript)
{
    using namespace RaidCompletionTest;
    Rig rig;
    rig.script.bosses[10] = DONE;
    for (uint32 id : {0u, 631u, 649u, 724u}) { rig.map.id = id; rig.Tick(); }
    rig.map.id = 603;
    rig.map.dungeon = false;
    rig.Tick();
    rig.map.dungeon = true;
    rig.map.script = nullptr;
    rig.Tick();
    rig.map.instance = nullptr;
    rig.Tick();
    rig.hook.OnMapUpdate(nullptr, 50);
    CHECK_EQ(rig.script.writes, 0u);
}
