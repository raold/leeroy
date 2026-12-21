// This file is part of leeroy, released under the GNU GPL v2. See LICENSE.
#ifndef MOD_DOJO_NAXX_HALL_H
#define MOD_DOJO_NAXX_HALL_H

#include "Creature.h"
#include "Event.h"
#include "InstanceScript.h"
#include "Map.h"
#include "Player.h"
#include "PlayerbotAI.h"
#include "Playerbots.h"
#include "RandomPlayerbotMgr.h"
#include "DojoPoisonGeometry.h"
#include "Guild/HazardJob.h"
#include "Guild/OfflineRaidJob.h"
#include "Ai/Dungeon/DungeonClear/Util/DcRun.h"
#include <array>
#include <algorithm>
#include <cmath>

// offline-acceptance --target naxx-poison-hall (offline hazards, phase 1). Included only by the isolated training
// acceptance translation unit. Setup prepares what a live clear has done when it crosses the Living Poison hall for
// Grobbulus, as poison-acceptance does (DojoPoison.cpp): every encounter before him DONE, never earned kills;
// Patchwerk's creature and the trash of his room (pulled into his fight) killed; the corridor's trash dead. The raid is
// set down where that gate's `cross` case starts, between the first two lane heads, and handed back. After Ready no
// movement, combat, healing or skip is supplied: dungeon-clear's next boss is Grobbulus, beyond the lanes. Measured
// from Ready: Living Poison hits on members (Hit), deaths (in the hall: Dojo::Poison::InCorridor), whether each
// member inside the hall is hazard-aware (every SampleMs) and Grobbulus' engagement. After the job's teardown: how many
// members still carry non-combat avoid aoe.
struct DojoNaxxHall
{
    std::string state = "none";
    bool patchwerkDead = false, engaged = false, teardownChecked = false;
    uint32 elapsed = 0, sampleClock = 0, engageMs = 0, setupMask = 0, instanceId = 0;
    uint32 corridorCleared = 0, roomTrashKilled = 0;
    uint32 hits = 0, setupHits = 0, deaths = 0, hallDeaths = 0, insideSamples = 0, awareSamples = 0;
    uint32 teardownAvoidAoe = 0;
    std::array<uint32, 10> hitSlots{};
    std::array<bool, 10> alive{};
    std::array<bool, 10> held{};
    std::array<std::array<std::array<bool, 3>, 2>, 10> strategies{};
    // Boss-state slots: Patchwerk, the Arachnid and Plague Quarters, Razuvious and Gothik; Grobbulus is slot 1.
    static constexpr std::array<uint32, 9> Prepared{0, 3, 4, 5, 6, 7, 8, 10, 11};
    static constexpr uint32 GrobbulusSlot = 1;
    // In DBC order: Anub'Rekhan..Razuvious, Gothik and Patchwerk (bit 9), as poison-acceptance sets them.
    static constexpr uint32 PreparedMask = 0x2ff;
    // poison-acceptance's `cross` start (DojoPoison.cpp CrossX): between the first two lane heads, 8+ yards from both.
    static constexpr float SetupX = 3141.f, SetupY = -3121.f, SetupZ = 293.4f;
    static constexpr float PatchwerkX = 3256.36f, PatchwerkY = -3230.33f;  // his spawn (world creature 128135)
    // The core's own rule (instance_naxxramas.cpp, _patchwerkRoomTrash): these four anywhere, and Bile Retchers and
    // Sludge Belchers north of y -3258, stand in Patchwerk's room and join his fight.
    static constexpr std::array<uint32, 4> RoomTrash{16017, 16020, 16021, 16022};
    static constexpr std::array<uint32, 2> RoomTrashNorth{16018, 16029};
    static constexpr float PatchwerkRoomMinY = -3258.f;
    static constexpr uint32 SampleMs = 500;

    static constexpr uint32 PreparedSlots()
    {
        uint32 slots = 0;
        for (uint32 i : Prepared) slots |= 1u << i;
        return slots;
    }

    // A Living Poison hit on member `index` (0-9): measured once Ready, setup's own counted apart.
    void Hit(std::size_t index)
    {
        if (index >= hitSlots.size() || state == "none") return;
        if (state != "ready") { ++setupHits; return; }
        ++hits;
        ++hitSlots[index];
    }

    bool KillPatchwerk(Map* map)
    {
        map->LoadGrid(PatchwerkX, PatchwerkY);
        bool seen = false, living = false;
        for (auto const& [spawnId, creature] : map->GetCreatureBySpawnIdStore())
            if (creature && creature->GetEntry() == Dojo::Poison::Patchwerk)
            {
                seen = true;
                if (creature->IsAlive()) Unit::Kill(creature, creature, false); // setup, never credit
                living = living || creature->IsAlive();
            }
        return seen && !living;
    }

    // Patchwerk's room trash and the corridor's: what a live clear has fought through when it crosses the hall.
    bool ClearTrash(Map* map)
    {
        using namespace Dojo::Poison;
        for (float x = CorridorMinX + 5.f; x <= CorridorMaxX; x += 40.f)
            for (float y = CorridorMinY + 10.f; y <= CorridorMaxY; y += 40.f) map->LoadGrid(x, y);
        for (auto const& [spawnId, creature] : map->GetCreatureBySpawnIdStore())
        {
            if (!creature || !creature->IsAlive() || creature->IsPet() || creature->IsTotem() || creature->IsTrigger())
                continue;
            uint32 const entry = creature->GetEntry();
            bool const room = std::find(RoomTrash.begin(), RoomTrash.end(), entry) != RoomTrash.end()
                || (std::find(RoomTrashNorth.begin(), RoomTrashNorth.end(), entry) != RoomTrashNorth.end()
                    && creature->GetPositionY() > PatchwerkRoomMinY);
            bool const corridor = !creature->HasUnitFlag(UNIT_FLAG_NOT_SELECTABLE) && creature->IsHostileToPlayers()
                && KillableAsTrash(entry, creature->IsDungeonBoss(), creature->GetPositionX(), creature->GetPositionY());
            if (!room && !corridor) continue;
            Unit::Kill(creature, creature, false); // setup, never credit
            if (creature->IsAlive()) return false;
            ++(room ? roomTrashKilled : corridorCleared);
        }
        return true;
    }

    bool Release(std::array<Player*, 10> const& actors)
    {
        for (std::size_t i = 0; i < actors.size(); ++i)
            if (held[i])
            {
                bool restored = true;
                if (actors[i])
                    for (std::size_t s = 0; s < 2; ++s)
                    {
                        auto* ai = GET_PLAYERBOT_AI(actors[i]);
                        auto const engine = s ? BOT_STATE_NON_COMBAT : BOT_STATE_COMBAT;
                        std::array<char const*, 3> const names{"stay", "passive", "follow"};
                        for (std::size_t f = 0; f < names.size(); ++f)
                        {
                            bool const want = strategies[i][s][f];
                            ai->ChangeStrategy(std::string(want ? "+" : "-") + names[f], engine);
                            restored = restored && ai->HasStrategy(names[f], engine) == want;
                        }
                    }
                held[i] = !restored;
            }
        return std::none_of(held.begin(), held.end(), [](bool value) { return value; });
    }

    // After the job's own teardown (inactive and cleaned up), once: who still carries non-combat avoid aoe.
    void Settle(std::array<Player*, 10> const& actors, nlohmann::json const& native)
    {
        if (state == "none") return;
        Release(actors);
        if (teardownChecked || native.value("active", true) || !native.value("cleanup", false)) return;
        teardownChecked = true;
        for (auto* p : actors)
        {
            if (!p) { teardownChecked = false; continue; }
            if (GET_PLAYERBOT_AI(p)->HasStrategy("avoid aoe", BOT_STATE_NON_COMBAT)) ++teardownAvoidAoe;
        }
        if (!teardownChecked) teardownAvoidAoe = 0;
    }

    void Measure(std::array<Player*, 10> const& actors, InstanceScript* instance, std::string& error, uint32 diff)
    {
        for (uint32 i : Prepared)
            if (instance->GetBossState(i) != DONE) { error = "naxx_hall_prerequisite_reactivated"; return; }
        if (!engaged && instance->GetBossState(GrobbulusSlot) == IN_PROGRESS) { engaged = true; engageMs = elapsed; }
        for (std::size_t i = 0; i < actors.size(); ++i)
        {
            auto* p = actors[i];
            if (!p || p->GetMapId() != 533 || p->GetInstanceId() != instanceId) continue;
            if (alive[i] && !p->IsAlive())
            {
                ++deaths;
                if (Dojo::Poison::InCorridor(p->GetPositionX(), p->GetPositionY())) ++hallDeaths;
            }
            alive[i] = p->IsAlive();
        }
        sampleClock += diff;
        if (sampleClock < SampleMs) return;
        sampleClock = 0;
        for (auto* p : actors)
            if (p && p->IsAlive() && p->GetMapId() == 533 && p->GetInstanceId() == instanceId
                && Dojo::Poison::InCorridor(p->GetPositionX(), p->GetPositionY()))
            {
                ++insideSamples;
                if (Leeroy::Guild::DojoHazardAware(p)) ++awareSamples;
            }
    }

    void Tick(std::array<Player*, 10> const& actors, nlohmann::json const& native,
        std::string const& token, std::string& error, uint32 diff)
    {
        if (state == "none" || !error.empty()) return;
        if (!native.value("active", false)) { Settle(actors, native); return; }
        if (native.value("stage", "") != "running") return;
        elapsed += diff;
        auto* leader = actors[0];
        auto* instance = leader ? leader->GetInstanceScript() : nullptr;
        if (!leader || leader->GetMapId() != 533 || !instance || instance->GetEncounterCount() != 15) return;
        if (state == "ready") { Measure(actors, instance, error, diff); return; }
        if (elapsed > 10000) { error = "naxx_hall_setup_timeout"; Release(actors); return; }
        auto* ai = GET_PLAYERBOT_AI(leader);
        for (auto* p : actors)
            if (!p || !p->IsAlive() || p->IsBeingTeleported() || p->GetMap() != leader->GetMap()
                || !Leeroy::Guild::OfflineRaidOwns(p->GetGUID().GetCounter())
                || !sRandomPlayerbotMgr.IsPinned(p->GetGUID().GetCounter())) return;
        for (auto* p : actors)
            if (p->IsInCombat()) { error = "naxx_hall_setup_in_combat"; Release(actors); return; }
        auto* driver = ai->GetMaster();
        if (!driver) { error = "naxx_hall_driver_missing"; Release(actors); return; }
        if (state == "pending")
        {
            if (native.value("stage_ms", 0u) > 2000 || instance->GetCompletedEncounterMask())
            { error = "naxx_hall_not_fresh"; return; }
            for (uint32 i = 0; i < 15; ++i)
                if (instance->GetBossState(i) != NOT_STARTED) { error = "naxx_hall_already_started"; return; }
            ai->DoSpecificAction("dc off", Event("dc", "", driver), true);
            if (DcRun::Of(ai).enabled) { error = "naxx_hall_driver_not_stopped"; return; }
            for (std::size_t i = 0; i < actors.size(); ++i)
            {
                auto* memberAI = GET_PLAYERBOT_AI(actors[i]);
                for (std::size_t s = 0; s < 2; ++s)
                {
                    auto const engine = s ? BOT_STATE_NON_COMBAT : BOT_STATE_COMBAT;
                    std::array<char const*, 3> const names{"stay", "passive", "follow"};
                    for (std::size_t f = 0; f < names.size(); ++f)
                        strategies[i][s][f] = memberAI->HasStrategy(names[f], engine);
                    memberAI->ChangeStrategy("+stay,+passive,-follow", engine);
                }
                held[i] = true;
                actors[i]->StopMoving();
            }
            auto* map = leader->GetMap();
            patchwerkDead = KillPatchwerk(map);
            if (!patchwerkDead) { error = "naxx_hall_patchwerk_not_killed"; Release(actors); return; }
            if (!ClearTrash(map)) { error = "naxx_hall_trash_survived"; Release(actors); return; }
            for (uint32 i : Prepared) instance->SetBossState(i, DONE);
            setupMask = PreparedMask;
            instance->SetCompletedEncountersMask(setupMask, false);
            if (!Leeroy::Guild::DojoPrimeNaxxStates(token, PreparedSlots()))
            { error = "naxx_hall_prerequisites_refused"; Release(actors); return; }
            instanceId = leader->GetInstanceId();
            map->LoadGrid(SetupX, SetupY);
            for (std::size_t i = 0; i < actors.size(); ++i)
                actors[i]->NearTeleportTo(SetupX + float(i % 3) * 2.5f, SetupY - float(i / 3) * 2.5f, SetupZ, 4.7f);
            state = "arriving"; elapsed = 0;
        }
        else if (elapsed >= 1000)
        {
            for (auto* p : actors)
                if (std::abs(p->GetPositionZ() - SetupZ) > 5.f
                    || std::hypot(p->GetPositionX() - SetupX, p->GetPositionY() - SetupY) > 15.f) return;
            if (!Release(actors)) { error = "naxx_hall_strategies_not_restored"; return; }
            ai->DoSpecificAction("dc on", Event("dc", "", driver), true);
            if (!DcRun::Of(ai).enabled) { error = "naxx_hall_driver_not_resumed"; return; }
            alive.fill(true);
            state = "ready"; elapsed = 0; sampleClock = 0;
        }
    }

    nlohmann::json Snapshot() const
    {
        return {{"state", state}, {"instance", instanceId}, {"measured_ms", elapsed},
            {"setup_bosses", Prepared}, {"setup_completed_mask", setupMask}, {"setup_location", "poison_cross_start"},
            {"patchwerk_dead", patchwerkDead}, {"corridor_cleared", corridorCleared},
            {"room_trash_killed", roomTrashKilled},
            {"strategies_restored", std::none_of(held.begin(), held.end(), [](bool value) { return value; })},
            {"hits", hits}, {"setup_hits", setupHits}, {"hit_slots", hitSlots}, {"deaths", deaths},
            {"hall_deaths", hallDeaths}, {"inside_samples", insideSamples}, {"aware_samples", awareSamples},
            {"engaged", engaged}, {"engage_ms", engageMs},
            {"teardown_checked", teardownChecked}, {"teardown_avoid_aoe", teardownAvoidAoe}};
    }
};
#endif
