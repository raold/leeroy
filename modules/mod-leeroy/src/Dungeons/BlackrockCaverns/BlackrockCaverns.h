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
// Modified 2026-12: an AzerothCore port of the Cataclysm Preservation Project's blackrock_caverns.h.

#ifndef MOD_LEEROY_BLACKROCK_CAVERNS_H
#define MOD_LEEROY_BLACKROCK_CAVERNS_H

#include "CreatureAIImpl.h"
#include "Define.h"

namespace Leeroy::Brc
{
inline constexpr char const* ScriptName = "instance_blackrock_caverns";
inline constexpr uint32 MapId = 645;

// The bosses' numbers are their bits in dungeonencounter_dbc and instance_encounters.
enum BossId : uint32
{
    DATA_ROMOGG_BONECRUSHER = 0,
    DATA_CORLA_HERALD_OF_TWILIGHT = 1,
    DATA_KARSH_STEELBENDER = 2,
    DATA_BEAUTY = 3,
    DATA_ASCENDANT_LORD_OBSIDIUS = 4,
    ENCOUNTER_COUNT = 5
};

enum DataId : uint32
{
    DATA_RAZ_THE_CRAZED = 5,
    // Read: where Raz is (RazAreaId). Written: where he should be; the instance decides whether he goes there.
    DATA_RAZ_LAST_AREA_INDEX = 6
};

enum RazAreaId : uint32
{
    RAZ_AREA_INDEX_ROMOGG = 0,
    RAZ_AREA_INDEX_CORLA = 1,
    RAZ_AREA_INDEX_OBSIDIUS = 2
};

enum ActionId : int32
{
    ACTION_BREAK_OUT_OF_PRISON = 0
};

enum CreatureId : uint32
{
    BOSS_ROMOGG_BONECRUSHER = 39665,
    BOSS_CORLA_HERALD_OF_TWILIGHT = 39679,
    BOSS_KARSH_STEELBENDER = 39698,
    BOSS_BEAUTY = 39700,
    BOSS_ASCENDANT_LORD_OBSIDIUS = 39705,

    NPC_RAZ_THE_CRAZED = 39670,
    NPC_FIRE_CYCLONE = 40164,
    NPC_TWILIGHT_ZEALOT = 50284,
    NPC_EVOLVED_TWILIGHT_ZEALOT = 39987,
    NPC_LUCKY = 40008,
    NPC_SPOT = 40011,
    NPC_BUSTER = 40013,
    NPC_RUNTY = 40015,
    NPC_TWILIGHT_ELEMENT_WARDEN = 40017,
    NPC_SHADOW_OF_OBSIDIUS = 40817,
    NPC_INVISIBLE_STALKER = 39842,
    NPC_QUAKE = 40401,
    NPC_ANGERED_EARTH = 50376,  // heroic
    NPC_BOUND_FLAMES = 50417    // heroic
};

template <class AI, class T>
inline AI* GetBlackrockCavernsAI(T* obj)
{
    return GetInstanceAI<AI>(obj, ScriptName);
}

#define RegisterBlackrockCavernsCreatureAI(ai_name) RegisterCreatureAIWithFactory(ai_name, GetBlackrockCavernsAI)

void RegisterInstance();
void RegisterTrash();
void RegisterRomogg();
void RegisterCorla();
void RegisterKarsh();
void RegisterBeauty();
void RegisterObsidius();
}

#endif
