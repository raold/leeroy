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
// Modified 2026-12: an AzerothCore port of the Cataclysm Preservation Project's vortex_pinnacle.h.
// Left out: the slipstream vehicles, the Zephyrs, the golden orbs and their achievement (decisions 1-3). Ours: the
// trash spawn groups, the gales' and Air Currents' spawn ids (the vortex-pinnacle-creatures guid block) and the
// islands' hulls. It names no game type, so the pure policy reads it too; the game-only helpers are in Boss.h.

#ifndef MOD_LEEROY_VORTEX_PINNACLE_H
#define MOD_LEEROY_VORTEX_PINNACLE_H

#include "LeeroyVortexPinnaclePolicy.h"

#include <array>
#include <cstdint>

namespace Leeroy::VortexPinnacle
{
inline constexpr char const* ScriptName = "instance_vortex_pinnacle";
inline constexpr std::uint32_t MapId = 657;

enum BossId : std::uint32_t
{
    DATA_GRAND_VIZIER_ERTAN = 0,
    DATA_ALTAIRUS = 1,
    DATA_ASAAD = 2,

    ENCOUNTER_COUNT
};

static_assert(ENCOUNTER_COUNT == BossCount);

enum CreatureId : std::uint32_t
{
    // Bosses
    BOSS_GRAND_VIZIER_ERTAN = 43878,
    BOSS_ALTAIRUS = 43873,
    BOSS_ASAAD = 43875,

    // Grand Vizier Ertan
    NPC_ERTANS_VORTEX = 46007,

    // Altairus
    NPC_INVISIBLE_STALKER = 42844,
    NPC_AIR_CURRENT = 47305,

    // Instance events
    NPC_HOWLING_GALE = 45572,
    NPC_SKYFALL = 45981,

    // Asaad
    NPC_STORM_TARGET = 46387,
    NPC_UNSTABLE_GROUNDING_FIELD = 46492,
    NPC_GROUNDING_FIELD_ASAAD = 47000,
    NPC_SKYFALL_STAR = 52019,

    // The prisms' corners: scenery here (finding 7)
    NPC_GROUNDING_FIELD = 47085
};

enum Action : std::int32_t
{
    ACTION_SKYFALL_STAR_DEAD = 2
};

// Each boss's trash: TDB's spawn groups 403-405 as our rows write them (MANUAL_SPAWN), by boss index.
inline constexpr std::array<std::uint32_t, ENCOUNTER_COUNT> TrashGroups = { 65701, 65702, 65703 };

// The four Air Currents on Altairus's platform (TDB 368246-368249).
inline constexpr std::array<std::uint32_t, 4> AirCurrentSpawns = { 5404057, 5404058, 5404059, 5404060 };
// The two Howling Gales (TDB 368244, 368245): their phases are the instance's data, keyed by these ids.
inline constexpr std::array<std::uint32_t, 2> HowlingGaleSpawns = { 5404055, 5404056 };

// The islands' xy hulls, counter-clockwise, from Task 2's navcheck run on the converted 657 navmesh (finding 2). Empty
// until that run (slot g): an empty hull holds no point.
inline constexpr std::array<IslandHull, 0> HullEntrance = {};
inline constexpr std::array<IslandHull, 0> HullAltairus = {};
inline constexpr std::array<IslandHull, 0> HullAsaad = {};
}

#endif
