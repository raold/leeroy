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
// Modified 2026-12: an AzerothCore port of the Cataclysm Preservation Project's throne_of_the_tides.h.

#ifndef MOD_LEEROY_THRONE_OF_THE_TIDES_H
#define MOD_LEEROY_THRONE_OF_THE_TIDES_H

#include "CreatureAIImpl.h"
#include "Define.h"

namespace Leeroy::Tott
{
inline constexpr char const* ScriptName = "instance_throne_of_the_tides";
inline constexpr uint32 MapId = 643;

enum BossId : uint32
{
    DATA_LADY_NAZJAR = 0,
    DATA_COMMANDER_ULTHOK = 1,
    DATA_MINDBENDER_GHURSHA = 2,
    DATA_OZUMAT = 3,

    ENCOUNTER_COUNT
};

enum DataId : uint32
{
    DATA_CURRENT_EVENT_PROGRESS = ENCOUNTER_COUNT,
    DATA_LADY_NAZJAR_GAUNTLET,
    DATA_ABYSSAL_MAW_DOOR_1,
    DATA_ABYSSAL_MAW_DOOR_2,
    DATA_ABYSSAL_MAW_DOOR_4,
    DATA_THRONE_OF_THE_TIDES_DEFENSE_SYSTEM,
    DATA_INVISIBLE_DOOR_1,
    DATA_INVISIBLE_DOOR_2,
    DATA_LEVIATHAN_TENTACLE_1,
    DATA_LEVIATHAN_TENTACLE_2,
    DATA_ABYSSAL_CORAL_CHUNK,
    DATA_NEPTULON,
    DATA_LADY_NAZJAR_GEYSERS,
    DATA_ERUNAK_STONESPEAKER,
    DATA_GHURSHA_ENSLAVED // the player Ghur'sha holds, from his AI's GetGUID
};

enum CreatureId : uint32
{
    // Bosses
    BOSS_LADY_NAZJAR = 40586,
    BOSS_COMMANDER_ULTHOK = 40765,
    BOSS_MINDBENDER_GHURSHA = 40788,
    BOSS_OZUMAT = 44566,

    // Lady Naz'jar
    NPC_GEYSER = 40597,
    NPC_NAZJAR_HONOR_GUARD = 40633,
    NPC_NAZJAR_TEMPEST_WITCH = 44404,

    // Erunak and Ghur'sha
    NPC_ERUNAK_STONESPEAKER = 40825,
    NPC_MIND_FOG = 40861,

    // Ozumat
    NPC_NEPTULON = 40792,
    NPC_OZUMAT_COMBAT_TRIGGER = 44864,
    NPC_WORLD_TRIGGER_FRIENDLY = 18721,
    NPC_DEEP_MURLOC_INVADER = 44658,
    NPC_VICIOUS_MINDLASHER = 44715,
    NPC_UNYIELDING_BEHEMOTH = 44648,
    NPC_OZUMAT_ADD_SPAWNER = 44656,
    NPC_FACELESS_SAPPER = 44752,
    NPC_BLIGHT_BEAST = 44841,
    NPC_BLIGHT_OF_OZUMAT = 44801,
    NPC_BLIGHT_OF_OZUMAT_2 = 44834,

    // Events
    NPC_WORLD_TRIGGER_INFINITE_AOI = 36171,
    NPC_NAZJAR_SPIRITMENDER_1 = 41096,
    NPC_NAZJAR_SPIRITMENDER_2 = 41139,
    NPC_NAZJAR_INVADER_1 = 39616,
    NPC_NAZJAR_INVADER_2 = 40584,
    NPC_WORLD_TRIGGER_NOT_IMMUNE_PC = 21252,
    NPC_WORLD_TRIGGER = 22515,
    NPC_LADY_NAZJAR = 39959,
    NPC_DEEP_MURLOC_DRUDGE = 39960,

    // Generic
    NPC_GEYSER_DUMMY = 48983,
    NPC_GILGOBLIN_HUNTER = 40935,
    NPC_FACELESS_WATCHER = 40936,
    NPC_GILGOBLIN_AQUAMAGE = 40943,
    NPC_TAINTED_SENTRY = 40925,
    NPC_UNSTABLE_CORRUPTION = 40923
};

enum GameObjectId : uint32
{
    GO_DOODAD_ABYSSAL_MAW_DOOR_1 = 204338,
    GO_DOODAD_ABYSSAL_MAW_DOOR_2 = 204339,
    GO_DOODAD_ABYSSAL_MAW_DOOR_4 = 204341,
    GO_THRONE_OF_THE_TIDES_DEFENSE_SYSTEM = 203199,
    GO_DOODAD_INVISIBLE_DOOR_1 = 207997,
    GO_DOODAD_INVISIBLE_DOOR_2 = 207998,
    GO_DOODAD_ABYSSAL_LEVIATHAN_TENTACLE_1 = 208302,
    GO_DOODAD_ABYSSAL_LEVIATHAN_TENTACLE_2 = 208301,
    GO_DOODAD_ABYSSAL_CORAL_CHUNK_CEILING = 205542,
    GO_NEPTULONS_CACHE_NORMAL = 205216
};

enum ActionId : int32
{
    ACTION_CORAL_GARDEN_ENTERED = 1
};

// CPP's spawn group 455: the Unstable Corruptions and the Tainted Sentries before Neptulon's door.
inline constexpr uint32 SpawnGroupOzumatWing = 64301;

template <class AI, class T>
inline AI* GetThroneOfTheTidesAI(T* obj)
{
    return GetInstanceAI<AI>(obj, ScriptName);
}

#define RegisterThroneOfTheTidesCreatureAI(ai_name) RegisterCreatureAIWithFactory(ai_name, GetThroneOfTheTidesAI)

void RegisterInstance();
void RegisterTrash();
void RegisterNazjar();
void RegisterUlthok();
void RegisterErunakGhursha();
void RegisterOzumat();
}

#endif
