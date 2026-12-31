/*
* This file is part of the Pandaria 5.4.8 Project. See THANKS file for Copyright information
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
// Modified 2026-12 for leeroy from alexkulya/pandaria_5.4.8 e6b18fd2: temple_of_the_jade_serpent.h.
// The THANKS file above is THANKS.md of alexkulya/pandaria_5.4.8 at e6b18fd2.

#ifndef MOD_LEEROY_TEMPLE_OF_THE_JADE_SERPENT_H
#define MOD_LEEROY_TEMPLE_OF_THE_JADE_SERPENT_H

#include "CreatureAIImpl.h"
#include "Define.h"
#include "LeeroyTjsPolicy.h"
#include "Position.h"

namespace Leeroy::Tjs
{
inline constexpr char const* ScriptName = "instance_temple_of_the_jade_serpent";
inline constexpr uint32 MapId = 960;

// The bosses. Their progress is their boss state alone (BossAI's own for Mari, Liu and the Sha; the instance's for
// Lorewalker, who never fights).
enum BossId : uint32
{
    DATA_WISE_MARI = 0,
    DATA_LOREWALKER = 1,
    DATA_LIU = 2,
    DATA_SHA_OF_DOUBT = 3,

    ENCOUNTER_COUNT
};

static_assert(DATA_WISE_MARI == TjsPolicy::BossMari && DATA_LOREWALKER == TjsPolicy::BossLorewalker &&
    DATA_LIU == TjsPolicy::BossLiu && DATA_SHA_OF_DOUBT == TjsPolicy::BossSha);

// SetData and GetData: the story's events and the observer's counters, never a copy of a boss state.
enum DataId : uint32
{
    // mod-dojo's forcing of Lorewalker's story (TjsPolicy::ForcedVariant); 0 everywhere else.
    DATA_LOREWALKER_FORCED_VARIANT = ENCOUNTER_COUNT,
    // Lorewalker's story, as pandaria raised it: SetData(DATA_SUN, DONE) when the suns rise, SetData(DATA_ZAO, DONE)
    // at Zao's death, SetData(DATA_TRIAL, DONE) at each trial foe's death, SetData(DATA_SUN_STATE, 1) at each
    // Haunting Sha's death, SetData(DATA_LOREWALKER_WIPE, 0) at a wipe. GetData(DATA_TRIAL) is the foes dead so far.
    DATA_SUN,
    DATA_ZAO,
    DATA_TRIAL,
    DATA_SUN_STATE,
    DATA_LOREWALKER_WIPE,
    // Mari's counters for the observer, each zeroed at her pull: SetData adds its value, GetData reads the count.
    DATA_WASH_TICKS,
    DATA_WATERS_TICKS,
    DATA_HYDRO_VOLLEYS,
    // The current Hydrolance volley (TjsPolicy::HydroPhase): SetData sets it, GetData reads it.
    DATA_HYDRO_PHASE,
    // GetData: the courtyard kills so far (the saved count).
    DATA_COURTYARD_KILLS,
    // GetData: the story Lorewalker told last, in TjsPolicy::ForcedVariant's numbers (0 before his first).
    DATA_LOREWALKER_VARIANT,
    // GetGuidData only: the summons, which ObjectData must never hold.
    DATA_ZAO_GUID,
    DATA_YU_LON_GUID,
    // GetData: the Scroll's returns logged so far (tjs_scroll_back), and the last one's path in TjsPolicy::ScrollBack's
    // numbers (0 before the first). Last, so no number another module copies moves.
    DATA_SCROLL_BACKS,
    DATA_SCROLL_BACK_PATH
};

enum CreatureId : uint32
{
    // Bosses
    NPC_WISE_MARI = 56448,
    NPC_LOREWALKER_STONESTEP = 56843,
    NPC_LIU_FLAMEHEART = 56732,
    NPC_SHA_OF_DOUBT = 56439,

    // Wise Mari
    NPC_FOUNTAIN_TRIGGER = 56586,
    NPC_HYDROLANCE_TRIGGER = 56542,
    NPC_CORRUPT_LIVING_WATER = 56511,
    NPC_CORRUPT_DROPLET = 62358,
    NPC_WISE_STALKER = 65393,

    // Lorewalker Stonestep. Strife and Peril follow our templates' names (pandaria swapped the two ids).
    NPC_SCROLL = 57080,
    NPC_ZAO_SUN = 56915,
    NPC_ZAO_SUN_TRIGGER = 56861,
    NPC_ZAO_SUNSEEKER = 58826,
    NPC_HAUNTING_SHA = 58856,
    NPC_HAUNTING_SHA_2 = 58865,
    NPC_HAUNTING_SHA_3 = 59555,
    NPC_OSONG = 56872,
    NPC_STRIFE = 59051,
    NPC_PERIL = 59726,
    NPC_SWIRLING_SUNFIRE = 58815, // no template here (Task 4): its code finds none
    NPC_WISE_DRAGON = 59149,
    NPC_WELL = 56882,
    NPC_STRIF = 56871,
    NPC_HEROINE = 56873,
    NPC_MOON = 56874,
    NPC_GOLDEN_BEETLE = 59545,
    NPC_CRYBABY_HOZEN = 59552,
    NPC_THE_NODDING_TIGER = 59544,
    NPC_THE_SONGBIRD_QUEEN = 59553,
    NPC_TALKING_FISH = 59546,
    NPC_JIANG = 59547,
    NPC_XIANG = 65317,

    // Liu Flameheart
    NPC_MINION_OF_DOUBT = 57109,
    NPC_LESSER_SHA = 58319,
    NPC_SERPENT_WARRIOR = 62171,
    NPC_YU_LON = 56762,
    NPC_JADE_FIRE = 56893,

    // Sha of Doubt
    NPC_FIGMENT_OF_DOUBT = 56792
};

enum GameObjectId : uint32
{
    GO_DOOR_WISE_MARI = 213545,
    GO_DOOR_SCROLLKEEPERS_EXIT = 213549,
    GO_DOOR_FOUNTAIN_EXIT = 213550,
    GO_DOOR_SHA_OF_DOUBT = 213548,
    GO_DOOR_TWIN_DRAGONS = 213544
};

enum InstanceSpell : uint32
{
    SPELL_SHA_CORRUPTION = 107034,
    SPELL_SHA_CORRUPTION_2 = 120000,
    SPELL_ROOT_SELF = 106822,
    SPELL_LOREWALKER_ALACRITY = 122714,
    SPELL_MEDITATION = 122715,
    SPELL_DRAW_SHA = 111393,
    SPELL_DRAW_SHA_2 = 111431,
    SPELL_EXTRACT_SHA = 111768,
    SPELL_JUGGLER_JIANG = 114745,
    SPELL_SINGING_SONGBIRD = 114789,
    SPELL_HAUNTING_GAZE = 114650,
    SPELL_JUGGLER_XIANG = 114718,
    SPELL_WATER_BUBBLE = 114549,
    SPELL_POSSESSED_BY_SHA = 110164,
    SPELL_JADE_ESSENCE = 106797,
    SPELL_TRANSFORM_VISUAL = 74620,
    SPELL_FIGMENT_OF_DOUBT = 106935,
    SPELL_COPY_WEAPON = 41054,
    SPELL_COPY_WEAPON_2 = 41055,
    SPELL_SUNFIRE_EXPLOSION = 111737,
    SPELL_BLUSTERING_VORTEX = 67422,
    SPELL_JADE_FIRE_PERIODIC = 107108
};

// The instance's calls into the Lorewalker file's creatures (pandaria's numbers).
enum ActionId : int32
{
    ACTION_LOREWALKER_SUNS = 0,  // Lorewalker: the suns' story begins
    ACTION_LOREWALKER_TRIAL = 1, // Lorewalker: the trial's story begins
    ACTION_LOREWALKER_DONE = 2,  // Lorewalker: both stories are over
    ACTION_SUN_FIGHT = 0,        // a sun: the fight begins
    ACTION_HAUNTING_SHA_FLY = 0, // a respawned Haunting Sha: fly to Zao
    ACTION_ZAO_COMBAT = 2,       // Zao: the last Haunting Sha is dead, he turns on the group
    ACTION_ZAO_CORRUPTED = 3     // Zao: the instance has corrupted him (I14), he shoots players now
};

// Where the Minions of Doubt come out once Liu is beaten: the instance at her death, the Sha after a restart.
Position const ShaSummonPosition[3] =
{
    { 900.559f, -2620.396f, 185.125f, 1.195f },
    { 917.999f, -2626.064f, 185.125f, 1.274f },
    { 909.022f, -2623.146f, 185.125f, 1.451f }
};

template <class AI, class T>
inline AI* GetJadeSerpentAI(T* obj)
{
    return GetInstanceAI<AI>(obj, ScriptName);
}

#define RegisterJadeSerpentCreatureAI(ai_name) RegisterCreatureAIWithFactory(ai_name, GetJadeSerpentAI)

void RegisterInstance();
void RegisterTrash();
void RegisterWiseMari();
void RegisterLorewalker();
void RegisterLiu();
void RegisterShaOfDoubt();
}

#endif
