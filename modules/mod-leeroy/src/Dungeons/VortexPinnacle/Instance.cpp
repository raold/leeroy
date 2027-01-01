/*
* This file is part of the TrinityCore Project. See AUTHORS file for Copyright information
*
* This program is free software; you can redistribute it and/or modify it
* under the terms of the GNU General Public License as published by the
* Free Software Foundation; either version 2 of the License, or (at your
* option) any later version.
*
* This program is distributed in the hope that it will be useful, but WITHOUT
* ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or
* FITNESS FOR A PARTICULAR PURPOSE. See the GNU General Public License for
* more details.
*
* You should have received a copy of the GNU General Public License along
* with this program. If not, see <http://www.gnu.org/licenses/>.
*/

// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
// Modified 2026-12: an AzerothCore port of the Cataclysm Preservation Project's instance_vortex_pinnacle.cpp.
// Left out: the slipstream vehicles (decision 1: area triggers 30004-30008 instead), the Zephyrs, the golden orbs and
// their count in the save, the prisms' beams and Grounding Field casts (finding 7: CPP's prism script never loads), and
// the gale's SetDisplayFromModel (our row has one model).
// Not CPP's: each boss's trash is its own spawn group that stops at the boss's death (decision 5); the fall catch is a
// poll of every member, bots included, that lands them on the island they fell from once its leg is open (decision
// 3); a member who comes in on an island before its leg goes to the arrival; the Air Currents stay after Altairus and
// lose their auras; the gales' phases are published by spawn id; each fight logs a line.

#include "Boss.h"
#include "AreaBoundary.h"
#include "Creature.h"
#include "GameTime.h"
#include "InstanceMapScript.h"
#include "LeeroyBrcPolicy.h"
#include "Log.h"
#include "Map.h"
#include "MoveSpline.h"
#include "ObjectMgr.h"
#include "Player.h"

#include <array>
#include <cmath>
#include <limits>
#include <string_view>
#include <unordered_map>

namespace Leeroy::VortexPinnacle
{
namespace
{
static_assert(uint32(Encounter::NotStarted) == uint32(NOT_STARTED)
    && uint32(Encounter::InProgress) == uint32(IN_PROGRESS)
    && uint32(Encounter::Fail) == uint32(FAIL) && uint32(Encounter::Done) == uint32(DONE)
    && uint32(Encounter::Special) == uint32(SPECIAL) && uint32(Encounter::ToBeDecided) == uint32(TO_BE_DECIDED));

constexpr std::array<std::string_view, ENCOUNTER_COUNT> BossNames = { "ertan", "altairus", "asaad" };
constexpr Milliseconds PollEvery = 500ms;

ObjectData const creatureData[] =
{
    { BOSS_GRAND_VIZIER_ERTAN, DATA_GRAND_VIZIER_ERTAN },
    { BOSS_ALTAIRUS, DATA_ALTAIRUS },
    { BOSS_ASAAD, DATA_ASAAD },
    { 0, 0 }
};

BossBoundaryData const boundaries =
{
    { DATA_GRAND_VIZIER_ERTAN, new CircleBoundary(Position(-719.430f, 4.329f), 60.0f) },
    { DATA_ALTAIRUS, new CircleBoundary(Position(-1215.796f, 64.425f), 50.0f) },
    { DATA_ASAAD, new CircleBoundary(Position(-622.729f, 503.509f), 45.0f) }
};

// The two prisms over the way to Asaad: a top and three corners each, scenery with no script (finding 7).
std::array<Position, 8> const PrismSpots = { {
    { -1008.997f, 474.3663f, 708.1033f, 0.0f },
    { -990.934f, 466.7552f, 700.0436f, 0.0f },
    { -1021.677f, 461.6684f, 700.1023f, 0.0f },
    { -1016.434f, 492.8455f, 700.0325f, 0.0f },
    { -829.7674f, 477.9531f, 708.1063f, 4.328416f },
    { -851.3368f, 469.3629f, 700.0286f, 4.328416f },
    { -820.2327f, 468.5017f, 700.1062f, 4.328416f },
    { -821.4792f, 500.3004f, 700.0289f, 4.328416f },
} };

Brc::State StateOf(EncounterState state)
{
    switch (state)
    {
        case IN_PROGRESS:
            return Brc::State::InProgress;
        case DONE:
            return Brc::State::Done;
        case TO_BE_DECIDED:
            return Brc::State::Loading;
        default:
            return Brc::State::NotStarted;
    }
}

uint32 NowMs()
{
    return uint32(GameTime::GetGameTimeMS().count());
}

// The boss whose trash group the DB spawn belongs to; ENCOUNTER_COUNT for any other creature and every summon.
uint32 TrashBossOf(Creature const* creature)
{
    ObjectGuid::LowType const spawnId = creature->GetSpawnId();
    SpawnData const* data = spawnId ? sObjectMgr->GetSpawnData(SPAWN_TYPE_CREATURE, spawnId) : nullptr;
    if (!data)
        return ENCOUNTER_COUNT;

    for (uint32 boss = 0; boss < ENCOUNTER_COUNT; ++boss)
        if (data->spawnGroupId == TrashGroup(boss))
            return boss;

    return ENCOUNTER_COUNT;
}
}

struct instance_vortex_pinnacle : public VortexPinnacleInstance
{
    explicit instance_vortex_pinnacle(Map* map) : VortexPinnacleInstance(map)
    {
        SetHeaders(SaveHeader);
        SetBossNumber(ENCOUNTER_COUNT);
        LoadObjectData(creatureData, nullptr);
        LoadBossBoundaries(boundaries);
        scheduler.Schedule(PollEvery, [this](TaskContext poll)
        {
            Poll();
            poll.Repeat();
        });
    }

    // Every instance starts here, a saved one before its Load; respawn times stand.
    void Initialize() override
    {
        for (uint32 boss = 0; boss < ENCOUNTER_COUNT; ++boss)
            instance->SpawnGroupSpawn(TrashGroup(boss));
    }

    // Nothing of the groups is in the world yet: this only keeps a dead boss's trash from spawning.
    // A save the policy refuses never reaches the core, which would misread it; the core loads every other one.
    void Load(char const* data) override
    {
        if (!data || !ParseSave(data))
        {
            LOG_INFO("module.leeroy", "vp_save refused code={}", data ? "malformed" : "null");
            OUT_LOAD_INST_DATA_FAIL;
            return;
        }

        InstanceScript::Load(data);
        for (uint32 boss = 0; boss < ENCOUNTER_COUNT; ++boss)
            if (!TrashGroupSpawns(Encounter(GetBossState(boss))))
                instance->SpawnGroupDespawn(TrashGroup(boss));
    }

    // The prisms once per instance life; a member arriving on an island before its leg is moved at the next poll,
    // once the map has them.
    void OnPlayerEnter(Player* player) override
    {
        InstanceScript::OnPlayerEnter(player);
        _members[player->GetGUID()].pendingEnter = true;
        if (_prismsSummoned)
            return;

        _prismsSummoned = true;
        for (Position const& spot : PrismSpots)
            instance->SummonCreature(NPC_GROUNDING_FIELD, spot);
    }

    void OnPlayerLeave(Player* player) override
    {
        InstanceScript::OnPlayerLeave(player);
        _members.erase(player->GetGUID());
    }

    void OnUnitDeath(Unit* unit) override
    {
        if (unit->IsPlayer())
        {
            for (uint32 boss = 0; boss < ENCOUNTER_COUNT; ++boss)
                if (GetBossState(boss) == IN_PROGRESS)
                    ++_pulls[boss].deaths;
            return;
        }

        // Trash that dies after its boss stays dead: the core saves its respawn from this delay next.
        if (Creature* creature = unit->ToCreature())
        {
            uint32 const boss = TrashBossOf(creature);
            if (boss < ENCOUNTER_COUNT && !TrashGroupSpawns(Encounter(GetBossState(boss))))
                creature->SetRespawnDelay(YEAR);
        }
    }

    bool SetBossState(uint32 type, EncounterState state) override
    {
        EncounterState const before = GetBossState(type);
        if (!InstanceScript::SetBossState(type, state))
            return false;

        // A fight that ends, however it ends, takes its boss's player auras off everyone (CPP's DoRemoveAurasDue...).
        if (before == IN_PROGRESS)
            for (uint32 aura : PlayerAuras(type))
                DoRemoveAurasDueToSpellOnPlayers(aura);

        Record(type, Brc::EncounterEvent(StateOf(before), StateOf(state)));
        if (state == DONE && before != DONE)
            EndRespawns(TrashGroup(type));

        // Any end of his fight calms the Air Currents: AC's BossAI evades to NOT_STARTED, never TrinityCore's FAIL.
        if (type == DATA_ALTAIRUS && before == IN_PROGRESS)
            for (uint32 spawnId : AirCurrentSpawns)
            {
                auto const bounds = instance->GetCreatureBySpawnIdStore().equal_range(spawnId);
                for (auto it = bounds.first; it != bounds.second; ++it)
                    if (it->second->IsAlive())
                        it->second->RemoveAllAuras();
            }

        return true;
    }

    // A gale's phase, by its spawn id (Strong until its aura publishes one).
    uint32 GetData(uint32 type) const override
    {
        auto const found = _galePhases.find(type);
        return uint32(found == _galePhases.end() ? GalePhase::Strong : found->second);
    }

    void SetData(uint32 type, uint32 data) override
    {
        for (uint32 gale : HowlingGaleSpawns)
            if (type == gale && data <= uint32(GalePhase::Strong))
                _galePhases[type] = GalePhase(data);
    }

    void Catch(Player* player, std::optional<Island> box) override
    {
        Member& member = _members[player->GetGUID()];
        if (!box && !member.lastGrounded)
            LOG_INFO("module.leeroy", "vp_catch_noisland guid={}", player->GetGUID().GetCounter());

        Island const caught = CatchIsland(box, member.lastGrounded);
        BossStates const states = StatesOf(*this);
        Point const spot = CatchLanding(caught, states);
        player->NearTeleportTo(spot.x, spot.y, spot.z, spot.o);
        member.caughtMs = NowMs();
        LOG_INFO("module.leeroy", "vp_catch island={} via={} guid={}", uint32(LandingIsland(caught, states)),
            box ? "box" : "hang", player->GetGUID().GetCounter());
    }

    uint32 MsSinceCaught(ObjectGuid player) const override
    {
        auto const found = _members.find(player);
        if (found == _members.end() || !found->second.caughtMs)
            return std::numeric_limits<uint32>::max();

        return NowMs() - *found->second.caughtMs;
    }

private:
    struct Pull
    {
        uint32 startedMs = 0;
        uint32 deaths = 0;
    };

    // What the poll keeps of each member: where it last saw them move, the island they last stood on, the last catch.
    struct Member
    {
        bool seen = false;
        bool pendingEnter = false;
        float x = 0.0f;
        float y = 0.0f;
        float z = 0.0f;
        uint32 stillSinceMs = 0;
        std::optional<Island> lastGrounded;
        std::optional<uint32> caughtMs;
    };

    // Every 500 ms: each member, bots included and GMs excepted, inside a catch box or hanging over the void is
    // caught; one standing on a floor is noted on its island; one who came in on an island before its leg is moved.
    void Poll()
    {
        uint32 const now = NowMs();
        for (auto const& ref : instance->GetPlayers())
        {
            Player* player = ref.GetSource();
            if (!player || !player->IsInWorld() || player->IsGameMaster() || player->IsBeingTeleported())
                continue;

            Member& member = _members[player->GetGUID()];
            float const x = player->GetPositionX();
            float const y = player->GetPositionY();
            float const z = player->GetPositionZ();
            if (!member.seen || std::fabs(x - member.x) > StillWithin || std::fabs(y - member.y) > StillWithin
                || std::fabs(z - member.z) > StillWithin)
            {
                member = Member{ true, member.pendingEnter, x, y, z, now, member.lastGrounded, member.caughtMs };
            }

            if (member.pendingEnter)
            {
                member.pendingEnter = false;
                if (std::optional<Point> const arrival = RelocateOnEnter(IslandOfGround(x, y), StatesOf(*this)))
                {
                    LOG_INFO("module.leeroy", "vp_relocate island={} guid={}",
                        uint32(*IslandOfGround(x, y)), player->GetGUID().GetCounter());
                    player->NearTeleportTo(arrival->x, arrival->y, arrival->z, arrival->o);
                    continue;
                }
            }

            // A corpse that has not been released stays where it lies.
            if (!player->IsAlive() && !player->HasPlayerFlag(PLAYER_FLAGS_GHOST))
                continue;

            float const groundZ = instance->GetHeight(player->GetPhaseMask(), x, y, z, true);
            if (player->IsAlive() && z - groundZ < GroundedWithin)
                if (std::optional<Island> const island = IslandOfGround(x, y))
                    member.lastGrounded = island;

            if (std::optional<Island> const box = IslandOfCatchBox(x, y, z))
            {
                Catch(player, box);
                continue;
            }

            HangRead read;
            read.z = z;
            read.groundZ = groundZ;
            read.stillMs = now - member.stillSinceMs;
            read.flying = player->IsFlying();
            read.teleporting = player->IsBeingTeleported();
            read.alive = player->IsAlive();
            read.splineActive = !player->movespline->Finalized();
            read.gm = player->IsGameMaster();
            if (HangingOverTheVoid(read))
                Catch(player, std::nullopt);
        }
    }

    // A dead boss's trash stays dead, as ToT's sentry wing: the living stay, the dead get a year's respawn.
    void EndRespawns(uint32 group)
    {
        time_t const later = GameTime::GetGameTime().count() + YEAR;
        auto const [first, last] = sObjectMgr->GetSpawnDataForGroup(group);
        for (auto it = first; it != last; ++it)
        {
            SpawnData const* data = it->second;
            if (data->type != SPAWN_TYPE_CREATURE)
                continue;

            if (instance->GetCreatureRespawnTime(data->spawnId))
            {
                time_t respawn = later;
                instance->SaveCreatureRespawnTime(data->spawnId, respawn);
            }

            auto const bounds = instance->GetCreatureBySpawnIdStore().equal_range(data->spawnId);
            for (auto creature = bounds.first; creature != bounds.second; ++creature)
                if (!creature->second->IsAlive())
                {
                    creature->second->SetRespawnDelay(YEAR);
                    creature->second->SetRespawnTime(YEAR);
                }
        }
    }

    // One line for each pull, wipe and kill, for the fights' tuning: ids, counts and times only.
    void Record(uint32 boss, std::string_view event)
    {
        if (event.empty() || boss >= ENCOUNTER_COUNT)
            return;

        Pull& pull = _pulls[boss];
        uint32 const now = NowMs();
        if (event == "engage")
            pull = Pull{ now, 0 };

        uint32 const alive = instance->GetPlayersCountExceptGMs(true);
        uint32 const ms = pull.startedMs ? now - pull.startedMs : 0;
        LOG_INFO("module.leeroy", "{}", EncounterLine(BossNames[boss], event, ms, alive, pull.deaths));
        if (event != "engage")
            pull = Pull{};
    }

    std::unordered_map<ObjectGuid, Member> _members;
    std::unordered_map<uint32, GalePhase> _galePhases;
    std::array<Pull, ENCOUNTER_COUNT> _pulls{};
    bool _prismsSummoned = false;
};

void RegisterInstance()
{
    RegisterInstanceScript(instance_vortex_pinnacle, MapId);
}
}

void AddSC_leeroy_vortex_pinnacle()
{
    Leeroy::VortexPinnacle::RegisterInstance();
    Leeroy::VortexPinnacle::RegisterTrash();
    Leeroy::VortexPinnacle::RegisterErtan();
    Leeroy::VortexPinnacle::RegisterAltairus();
    Leeroy::VortexPinnacle::RegisterAsaad();
}
