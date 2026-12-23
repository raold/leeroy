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
// Modified 2026-12: an AzerothCore port of the Cataclysm Preservation Project's stonecore.h.
// The two Millhouse formation ids are our rows' (the stonecore-creatures guid block); the teleporter creatures are not
// in our rows (Q5: an area-trigger pair instead).

#ifndef MOD_LEEROY_STONECORE_H
#define MOD_LEEROY_STONECORE_H

#include "CreatureAIImpl.h"
#include "Define.h"
#include "LeeroyStonecorePolicy.h"
#include "Position.h"

namespace Leeroy::Stonecore
{
inline constexpr char const* ScriptName = "instance_stonecore";
inline constexpr uint32 MapId = 725;

enum BossId : uint32
{
    DATA_CORBORUS = 0,
    DATA_SLABHIDE = 1,
    DATA_OZRUK = 2,
    DATA_HIGH_PRIESTESS_AZIL = 3,

    ENCOUNTER_COUNT
};

enum DataId : uint32
{
    DATA_MILLHOUSE_MANASTORM = ENCOUNTER_COUNT,
    DATA_MILLHOUSE_EVENT_FACE,
    DATA_HANDLE_CORBORUS_ROCKDOOR,
    DATA_MILLHOUSE_EVENT_KNOCKBACK,
    DATA_MILLHOUSE_EVENT_DESPAWN,
    DATA_SLABHIDE_ROCK_WALL,
    DATA_EVENT_PROGRESS
};

enum CreatureId : uint32
{
    // Bosses
    BOSS_CORBORUS = 43438,
    BOSS_SLABHIDE = 43214,
    BOSS_OZRUK = 42188,
    BOSS_HIGH_PRIESTESS_AZIL = 42333,

    // Corborus
    NPC_WORLDTRIGGER = 22515,
    NPC_MILLHOUSE_MANASTORM = MillhouseEntry,
    NPC_TRASHING_CHARGE = 43743,

    // Slabhide
    NPC_LAVA_FISSURE = 43242,
    NPC_STALACTITE_TRIGGER_GROUND = 43357,
    NPC_STALACTITE_TRIGGER = 43159,

    // Ozruk
    NPC_BOUNCER_SPIKE = 42189,

    // High Priestess Azil
    NPC_DEVOUT_FOLLOWER = 42428,
    NPC_SEISMIC_SHARD = 42355
};

enum GameObjectId : uint32
{
    GAMEOBJECT_CORBORUS_ROCKDOOR = 207343,
    GAMEOBJECT_SLABHIDE_ROCK_WALL = 204381,
    GO_STALACTITE = 204337
};

enum Misc : uint32
{
    ACTION_CORBORUS_INTRO = 1,
    ACTION_SLABHIDE_INTRO = 2,

    SPELL_RING_WYRM_KNOCKBACK = 81235,

    // Creature formation ids: the leaders' spawn ids in our rows (CPP's 340418 and 340492)
    CREATURE_FORMATION_MILLHOUSE_EVENT_TRASH = 5403002,
    CREATURE_FORMATION_MILLHOUSE_EVENT_LAST_GROUP = 5403075
};

static_assert(CREATURE_FORMATION_MILLHOUSE_EVENT_TRASH == MillhouseTrashFormation);
static_assert(CREATURE_FORMATION_MILLHOUSE_EVENT_LAST_GROUP == MillhouseLastGroupFormation);

Position const CorborusRespawnPos = { 1154.55f, 878.843f, 284.963f, 3.176499f };
Position const CorborusSpawnPos = { 1150.34f, 947.063f, 283.89f, 4.69494f };
Position const SlabhideRespawnPos = { 1292.352f, 1226.478f, 247.6368f, 3.630285f };
Position const SlabhideSpawnPos = { 1191.1f, 1154.01f, 270.759f, 4.69494f };

template <class AI, class T>
inline AI* GetStonecoreAI(T* obj)
{
    return GetInstanceAI<AI>(obj, ScriptName);
}

#define RegisterStonecoreCreatureAI(ai_name) RegisterCreatureAIWithFactory(ai_name, GetStonecoreAI)

void RegisterInstance();
void RegisterTrash();
void RegisterCorborus();
void RegisterSlabhide();
void RegisterOzruk();
void RegisterAzil();
}

#endif
