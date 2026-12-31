// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

// A dead boss's trash stays dead, whenever it dies and however it leaves. The instance's own OnUnitDeath, SetBossState
// and EndRespawns (extracted by CMakeLists.txt) run against a creature and a map that keep the core's order:
// Creature::setDeathState, ForcedDespawn and RemoveCorpse with dynamic respawns, where a creature's object goes with
// its corpse, and the events queued on it with the object.

#include "../src/Dungeons/VortexPinnacle/VortexPinnacle.h"
#include "LeeroyBrcPolicy.h"
#include "TestHarness.h"

#include <algorithm>
#include <array>
#include <chrono>
#include <cstdint>
#include <ctime>
#include <functional>
#include <iterator>
#include <map>
#include <memory>
#include <optional>
#include <string>
#include <string_view>
#include <unordered_map>
#include <utility>
#include <vector>

using namespace std::chrono_literals;

namespace
{
using uint32 = std::uint32_t;
using Milliseconds = std::chrono::milliseconds;
using Seconds = std::chrono::seconds;

constexpr int DAY = 86400;
constexpr int YEAR = DAY * 365;
constexpr time_t RowRespawn = 7200;
constexpr time_t CorpseDecay = 60;

time_t now = 0;
struct GameTime
{
    static Seconds GetGameTime() { return Seconds(now); }
};

enum EncounterState { NOT_STARTED, IN_PROGRESS, FAIL, DONE, SPECIAL, TO_BE_DECIDED };
enum SpawnObjectType { SPAWN_TYPE_CREATURE, SPAWN_TYPE_GAMEOBJECT };
struct ObjectGuid
{
    using LowType = uint32;
};
struct SpawnData
{
    SpawnObjectType type = SPAWN_TYPE_CREATURE;
    uint32 spawnId = 0;
    uint32 spawnGroupId = 0;
};
using SpawnGroups = std::multimap<uint32, SpawnData const*>;

struct ObjectMgr
{
    std::map<uint32, SpawnData> rows;
    SpawnGroups groups;

    void Add(uint32 spawnId, uint32 group)
    {
        rows[spawnId] = { SPAWN_TYPE_CREATURE, spawnId, group };
        groups.emplace(group, &rows[spawnId]);
    }
    SpawnData const* GetSpawnData(SpawnObjectType, uint32 spawnId) const
    {
        auto const row = rows.find(spawnId);
        return row == rows.end() ? nullptr : &row->second;
    }
    std::pair<SpawnGroups::const_iterator, SpawnGroups::const_iterator> GetSpawnDataForGroup(uint32 group) const
    {
        return groups.equal_range(group);
    }
};
ObjectMgr objects;
ObjectMgr* const sObjectMgr = &objects;

struct Creature;
struct Unit
{
    virtual ~Unit() = default;
    bool IsPlayer() const { return false; }
    Creature* ToCreature();
};

struct Map
{
    std::unordered_map<uint32, time_t> respawns;
    std::unordered_multimap<uint32, Creature*> store;

    time_t GetCreatureRespawnTime(uint32 spawnId) const
    {
        auto const found = respawns.find(spawnId);
        return found == respawns.end() ? 0 : found->second;
    }
    void SaveCreatureRespawnTime(uint32 spawnId, time_t& respawn) { respawns[spawnId] = respawn; }
    std::unordered_multimap<uint32, Creature*>& GetCreatureBySpawnIdStore() { return store; }
};

struct InstanceScript
{
    virtual ~InstanceScript() = default;
    virtual void OnUnitDeath(Unit*) { }
    virtual bool SetBossState(uint32 type, EncounterState state)
    {
        if (states[type] == state)
            return false;
        states[type] = state;
        return true;
    }
    EncounterState GetBossState(uint32 type) const { return states[type]; }
    void DoRemoveAurasDueToSpellOnPlayers(uint32) { }

    Map* instance = nullptr;
    std::array<EncounterState, 3> states{};
};

struct Creature : Unit
{
    Creature(Map& map, InstanceScript& zone, uint32 spawnId) : map(map), zone(zone), spawnId(spawnId) { }

    uint32 GetSpawnId() const { return spawnId; }
    bool IsAlive() const { return alive; }
    void RemoveAllAuras() { }
    void SetRespawnDelay(uint32 delay) { respawnDelay = delay; }
    void SetRespawnTime(uint32 respawn) { respawnTime = respawn ? now + respawn : 0; }

    void SetJustDied()
    {
        alive = false;
        zone.OnUnitDeath(this);
        corpseRemoveTime = now + CorpseDecay;
        respawnTime = now + respawnDelay + CorpseDecay;
        map.SaveCreatureRespawnTime(spawnId, respawnTime);
    }
    void Killed()
    {
        SetJustDied();
        if (justDied)
            justDied();
    }
    void DespawnOrUnsummon(Milliseconds after = 0ms, Seconds forced = 0s)
    {
        if (after > 0ms)
        {
            despawn = std::make_pair(now + std::chrono::duration_cast<Seconds>(after).count(), forced);
            return;
        }
        if (forced > 0s)
            respawnDelay = forced.count();
        bool const wasAlive = alive;
        if (wasAlive)
            SetJustDied();
        if (forced > 0s || wasAlive)
            respawnTime = now + respawnDelay;
        RemoveCorpse();
    }
    void RemoveCorpse()
    {
        respawnTime = std::max(now + respawnDelay, respawnTime);
        map.SaveCreatureRespawnTime(spawnId, respawnTime);
        gone = true;
    }
    void Update()
    {
        if (!gone && despawn && now >= despawn->first)
        {
            Seconds const forced = despawn->second;
            despawn.reset();
            DespawnOrUnsummon(0ms, forced);
        }
        if (!gone && !alive && now >= corpseRemoveTime)
            RemoveCorpse();
    }

    Map& map;
    InstanceScript& zone;
    uint32 spawnId;
    bool alive = true;
    bool gone = false;  // on the map's remove list
    time_t respawnDelay = RowRespawn;
    time_t respawnTime = 0;
    time_t corpseRemoveTime = 0;
    std::optional<std::pair<time_t, Seconds>> despawn;
    std::function<void()> justDied;
};

Creature* Unit::ToCreature() { return static_cast<Creature*>(this); }
}

namespace Leeroy::VortexPinnacle
{
namespace
{
#include "VortexPinnacleStateOf.inc"
#include "VortexPinnacleTrashBossOf.inc"

struct TrashInstance : InstanceScript
{
#include "VortexPinnacleDeaths.inc"
#include "VortexPinnacleEndRespawns.inc"
    void Record(uint32, std::string_view) { }

    struct Pull
    {
        uint32 deaths = 0;
    };
    std::array<Pull, ENCOUNTER_COUNT> _pulls{};
};

constexpr uint32 BossSpawn = 1, TrashSpawn = 2;

enum class Leaves { Corpse, AtOnce, Alive };  // Alive: the Skyfall, which despawns without dying first
enum class Dies { Before, JustBefore, JustAfter, After };

// How long the trash creature stays away, once every corpse is gone. bossDies: without it Asaad lives on.
time_t AwayFor(Leaves leaves, Dies dies, bool bossDies = true)
{
    now = 1000000;
    objects = ObjectMgr();
    objects.Add(BossSpawn, 0);
    objects.Add(TrashSpawn, TrashGroup(DATA_ASAAD));
    Map map;
    TrashInstance zone;
    zone.instance = &map;
    zone.SetBossState(DATA_ASAAD, IN_PROGRESS);
    std::vector<std::unique_ptr<Creature>> creatures;
    for (uint32 const spawn : { BossSpawn, TrashSpawn })
    {
        creatures.push_back(std::make_unique<Creature>(map, zone, spawn));
        map.store.emplace(spawn, creatures.back().get());
    }
    Creature& asaad = *creatures[0];
    Creature& trash = *creatures[1];
    asaad.justDied = [&zone] { zone.SetBossState(DATA_ASAAD, DONE); };
    if (leaves == Leaves::AtOnce)
        trash.justDied = [&trash] { trash.DespawnOrUnsummon(); };

    auto const pass = [&](int seconds)
    {
        for (int i = 0; i < seconds; ++i)
        {
            for (auto it = map.store.begin(); it != map.store.end();)
                it = it->second->gone ? map.store.erase(it) : std::next(it);
            ++now;
            for (auto const& [spawn, creature] : map.store)
                creature->Update();
        }
    };
    time_t died = 0;
    auto const trashDies = [&]
    {
        died = now;
        leaves == Leaves::Alive ? trash.DespawnOrUnsummon() : trash.Killed();
    };
    auto const bossDone = [&]
    {
        if (bossDies)
            asaad.Killed();
    };

    if (dies == Dies::Before || dies == Dies::JustBefore)
        trashDies();
    if (dies == Dies::Before)
        pass(30);
    bossDone();
    if (dies == Dies::After)
        pass(30);
    if (dies == Dies::JustAfter || dies == Dies::After)
        trashDies();
    pass(600);
    return map.GetCreatureRespawnTime(TrashSpawn) - died;
}
}
}

using namespace Leeroy::VortexPinnacle;

LEEROY_TEST(VortexPinnacleTrash_ADeadBosssTrashStaysDeadInEveryOrder)
{
    std::pair<Leaves, char const*> const ways[] = { { Leaves::Corpse, "leaves a corpse" },
                                                    { Leaves::AtOnce, "at once" }, { Leaves::Alive, "alive" } };
    std::pair<Dies, char const*> const orders[] = { { Dies::Before, "30 s before him" },
                                                    { Dies::JustBefore, "just before him" },
                                                    { Dies::JustAfter, "just after him" },
                                                    { Dies::After, "30 s after him" } };
    std::string back;
    for (auto const& [leaves, way] : ways)
        for (auto const& [dies, order] : orders)
            if (AwayFor(leaves, dies) < YEAR)
                back += std::string(way) + ", " + order + "; ";
    CHECK_EQ(back, std::string());
}

LEEROY_TEST(VortexPinnacleTrash_ALivingBosssTrashComesBackAsItsRowSays)
{
    CHECK_EQ(AwayFor(Leaves::Corpse, Dies::Before, false), RowRespawn + CorpseDecay);
    CHECK_EQ(AwayFor(Leaves::AtOnce, Dies::Before, false), RowRespawn + CorpseDecay);
    CHECK_EQ(AwayFor(Leaves::Alive, Dies::Before, false), RowRespawn);
}
