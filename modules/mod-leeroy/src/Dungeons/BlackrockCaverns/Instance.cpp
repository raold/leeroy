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
// Modified 2026-12: an AzerothCore port of the Cataclysm Preservation Project's instance_blackrock_caverns.cpp.

#include "BlackrockCaverns.h"
#include "Creature.h"
#include "GameTime.h"
#include "InstanceMapScript.h"
#include "InstanceScript.h"
#include "LeeroyBrcPolicy.h"
#include "Log.h"
#include "Map.h"
#include "Player.h"
#include "TemporarySummon.h"

#include <array>
#include <string_view>

namespace Leeroy::Brc
{
namespace
{
constexpr char const* SaveHeader = "BRC";
constexpr uint32 PERSISTENT_RAZ_AREA = 0;
constexpr uint32 PERSISTENT_COUNT = 1;

ObjectData const creatureData[] =
{
    { BOSS_ROMOGG_BONECRUSHER,       DATA_ROMOGG_BONECRUSHER       },
    { BOSS_CORLA_HERALD_OF_TWILIGHT, DATA_CORLA_HERALD_OF_TWILIGHT },
    { BOSS_KARSH_STEELBENDER,        DATA_KARSH_STEELBENDER        },
    { BOSS_BEAUTY,                   DATA_BEAUTY                   },
    { BOSS_ASCENDANT_LORD_OBSIDIUS,  DATA_ASCENDANT_LORD_OBSIDIUS  },
    { NPC_RAZ_THE_CRAZED,            DATA_RAZ_THE_CRAZED           },
    { 0,                             0                             }
};

constexpr std::array<std::string_view, ENCOUNTER_COUNT> BossNames = { "romogg", "corla", "karsh", "beauty", "obsidius" };

// By RazAreaId.
Position const RazSummonPositions[] =
{
    { 249.2639f, 949.1614f, 191.7866f, 3.141593f },
    { 406.1927f, 906.0121f, 163.4926f, 4.310963f },
    { 308.9653f, 635.8195f, 64.79769f, 4.555309f }
};

State StateOf(EncounterState state)
{
    switch (state)
    {
        case IN_PROGRESS:
            return State::InProgress;
        case DONE:
            return State::Done;
        case TO_BE_DECIDED:
            return State::Loading;
        default:
            return State::NotStarted;
    }
}
}

struct instance_blackrock_caverns : public InstanceScript
{
    explicit instance_blackrock_caverns(Map* map) : InstanceScript(map)
    {
        SetHeaders(SaveHeader);
        SetBossNumber(ENCOUNTER_COUNT);
        SetPersistentDataCount(PERSISTENT_COUNT);
        LoadObjectData(creatureData, nullptr);
    }

    void OnCreatureCreate(Creature* creature) override
    {
        InstanceScript::OnCreatureCreate(creature);

        // Summoned by the players or stalkers the boss hit, but the boss's to clean up.
        switch (creature->GetEntry())
        {
            case NPC_QUAKE:
            case NPC_ANGERED_EARTH:
                HandToBoss(DATA_ROMOGG_BONECRUSHER, creature);
                break;
            case NPC_BOUND_FLAMES:
                HandToBoss(DATA_KARSH_STEELBENDER, creature);
                break;
            default:
                break;
        }
    }

    void OnUnitDeath(Unit* unit) override
    {
        if (!unit->IsPlayer())
            return;

        for (uint32 boss = 0; boss < ENCOUNTER_COUNT; ++boss)
            if (GetBossState(boss) == IN_PROGRESS)
                ++_pulls[boss].deaths;
    }

    bool SetBossState(uint32 boss, EncounterState state) override
    {
        State const from = StateOf(GetBossState(boss));
        if (!InstanceScript::SetBossState(boss, state))
            return false;

        Record(boss, EncounterEvent(from, StateOf(state)));

        // A boss can die or win with a mechanic in flight: nobody stays held, changed or burning afterwards.
        if (from == State::InProgress)
            for (uint32 aura : PlayerAuras(boss))
                DoRemoveAurasDueToSpellOnPlayers(aura);

        if (boss == DATA_ROMOGG_BONECRUSHER && state == DONE && GetData(DATA_RAZ_LAST_AREA_INDEX) == RAZ_AREA_INDEX_ROMOGG)
            if (Creature* raz = GetCreature(DATA_RAZ_THE_CRAZED))
                if (raz->IsAIEnabled)
                    raz->AI()->DoAction(ACTION_BREAK_OUT_OF_PRISON);

        return true;
    }

    uint32 GetData(uint32 type) const override
    {
        return type == DATA_RAZ_LAST_AREA_INDEX ? RazArea(GetPersistentData(PERSISTENT_RAZ_AREA)) : 0;
    }

    void SetData(uint32 type, uint32 data) override
    {
        if (type != DATA_RAZ_LAST_AREA_INDEX)
            return;

        uint32 const area = GetData(DATA_RAZ_LAST_AREA_INDEX);

        // Rom'ogg asks for the caged Raz at every reset, and our core resets a boss at each spawn and each wipe.
        if (data == RAZ_AREA_INDEX_ROMOGG)
        {
            if (area == RAZ_AREA_INDEX_ROMOGG && !GetCreature(DATA_RAZ_THE_CRAZED))
                instance->SummonCreature(NPC_RAZ_THE_CRAZED, RazSummonPositions[area]);
            return;
        }

        uint32 const boss = data == RAZ_AREA_INDEX_CORLA ? DATA_CORLA_HERALD_OF_TWILIGHT : DATA_KARSH_STEELBENDER;
        if (!RazMayMove(area, data, GetBossState(boss) == DONE))
            return;

        if (Creature* raz = GetCreature(DATA_RAZ_THE_CRAZED))
            raz->DespawnOrUnsummon();

        StorePersistentData(PERSISTENT_RAZ_AREA, data);
        instance->SummonCreature(NPC_RAZ_THE_CRAZED, RazSummonPositions[data]);
    }

private:
    struct Pull
    {
        uint32 startedMs = 0;
        uint32 deaths = 0;
    };

    void HandToBoss(uint32 boss, Creature* summon)
    {
        if (Creature* owner = GetCreature(boss))
            if (owner->IsAIEnabled)
                owner->AI()->JustSummoned(summon);
    }

    // One line for each pull, wipe and kill, for the fights' tuning: ids, counts and times only.
    void Record(uint32 boss, std::string_view event)
    {
        if (event.empty() || boss >= ENCOUNTER_COUNT)
            return;

        Pull& pull = _pulls[boss];
        uint32 const now = uint32(GameTime::GetGameTimeMS().count());
        if (event == "engage")
            pull = Pull{ now, 0 };

        uint32 alive = 0;
        instance->DoForAllPlayers([&alive](Player* player)
        {
            if (player->IsAlive() && !player->IsGameMaster())
                ++alive;
        });

        // A boss set done by a command was never pulled.
        uint32 const ms = pull.startedMs ? now - pull.startedMs : 0;
        LOG_INFO("module.leeroy", "{}", EncounterLine(BossNames[boss], event, ms, alive, pull.deaths));
        if (event != "engage")
            pull = Pull{};
    }

    std::array<Pull, ENCOUNTER_COUNT> _pulls{};
};

void RegisterInstance()
{
    RegisterInstanceScript(instance_blackrock_caverns, MapId);
}
}

void AddSC_leeroy_blackrock_caverns()
{
    Leeroy::Brc::RegisterInstance();
    Leeroy::Brc::RegisterTrash();
    Leeroy::Brc::RegisterRomogg();
    Leeroy::Brc::RegisterCorla();
    Leeroy::Brc::RegisterKarsh();
    Leeroy::Brc::RegisterBeauty();
    Leeroy::Brc::RegisterObsidius();
}
