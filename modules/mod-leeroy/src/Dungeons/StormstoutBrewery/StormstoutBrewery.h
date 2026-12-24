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
// Modified 2026-12 for leeroy from alexkulya/pandaria_5.4.8 e6b18fd2: stormstout_brewery.h.
// The THANKS file above is THANKS.md of alexkulya/pandaria_5.4.8 at e6b18fd2.
// Left out: the ids of what is not ported (the challenge mode, the Banana Bar, Nibbler, the Clingers, the Sudsy and
// Yeasty brews). Not pandaria's: the spawn ids, the rooms' shapes, and the lookups.

#ifndef MOD_LEEROY_STORMSTOUT_BREWERY_H
#define MOD_LEEROY_STORMSTOUT_BREWERY_H

#include "AreaBoundary.h"
#include "Creature.h"
#include "CreatureAIImpl.h"
#include "Define.h"
#include "InstanceScript.h"
#include "LeeroySbPolicy.h"
#include "Map.h"
#include "Position.h"

#include <array>
#include <atomic>

namespace Leeroy::Sb
{
inline constexpr char const* ScriptName = "instance_stormstout_brewery";
inline constexpr uint32 MapId = 961;

// The policy numbers a boss's state as the core does.
static_assert(static_cast<uint8>(Encounter::NotStarted) == static_cast<uint8>(NOT_STARTED) &&
    static_cast<uint8>(Encounter::InProgress) == static_cast<uint8>(IN_PROGRESS) &&
    static_cast<uint8>(Encounter::Fail) == static_cast<uint8>(FAIL) &&
    static_cast<uint8>(Encounter::Done) == static_cast<uint8>(DONE) &&
    static_cast<uint8>(Encounter::Special) == static_cast<uint8>(SPECIAL) &&
    static_cast<uint8>(Encounter::ToBeDecided) == static_cast<uint8>(TO_BE_DECIDED));

enum CreatureId : uint32
{
    NPC_HOZEN_PARTY_ANIMAL = 59684,
    NPC_HOZEN_PARTY_ANIMAL_2 = 57097,
    NPC_HOZEN_PARTY_ANIMAL_3 = 56927,
    NPC_DRUNKEN_HOZEN_BRAWLER = 56862,
    NPC_INFLAMED_HOZEN_BRAWLER = 56924,
    NPC_SODDEN_HOZEN_BRAWLER = 59605,
    NPC_HOZEN_BOUNCER = 56849,
    NPC_HOZEN_HOLLERER = 56783,
    NPC_PURPOSE_BUNNY_FLYING = 54020,
    NPC_PURPOSE_BUNNY_GROUND = 59394,
    NPC_BARREL = 56682,
    NPC_BARREL_TOSS_BUNNY = 45979,
    NPC_CARROT_BREATH_STALKER = 59018,
    NPC_EXPLOSIVE_HOPPER = 56718,
    NPC_HAMMER_BOPPER = 59426,
    NPC_YAN_ZHU = 59479,
    NPC_BLOATED_STALKER = 59482,
    NPC_FIZZY_BUBBLE = 59799,
    NPC_BUBBLE_SHIELD = 65522
};

// Two closed doors of the lower floor have no row yet: Task 3's navcheck says whether the route passes them.
enum GameObjectId : uint32
{
    GO_INVIS_DOOR = 211126,
    GO_OOK_DOOR = 211127,
    GO_OOK_EXIT_DOOR = 211132,
    GO_HOPTAL_ENTRANCE = 211133,
    GO_YANJU_ENTRANCE = 211136,
    GO_SHAKING_KEG = 211138
};

enum SpellId : uint32
{
    // The hozen party
    SPELL_GOING_BANANAS = 106651,
    SPELL_HABANERO_INFUSED = 106787,
    SPELL_BLAZING_SPARK_AREA = 107135,

    // The brews: Yan-Zhu's and the alementals'
    SPELL_BLOAT = 106546,
    SPELL_BLACKOUT_BREW = 106851,
    SPELL_BLACKOUT_DRUNK = 106857,
    SPELL_BUBBLE_SHIELD = 128708,

    // The scenery
    SPELL_GUSHING_BREW = 114379,
    SPELL_CARROT_DOOR = 116005,
    SPELL_SMALL_SPAWN = 128242,
    SPELL_MEDIUM_SPAWN = 128243,
    SPELL_LARGE_SPAWN = 128244
};

// The DB spawns the scripts look up, by the block's guid rule. test_sb_scripts_match_cpp.py checks them against the
// rule and the built rows.
enum SpawnId : uint32
{
    SPAWN_OOK_OOK = 5406020,
    SPAWN_AUNTIE = 5406043,
    SPAWN_CHEN = 5406044,
    SPAWN_UNCLE_GAO = 5406070,
    SPAWN_HOPTALLUS = 5406081,
    SPAWN_CHEN_YANZHU = 5406102,
    SPAWN_CARROT_BUNNY = 5406104,
    SPAWN_YAN_ZHU = 5406273
};

inline constexpr std::array<uint32, 5> HollererSpawns = { 5406023, 5406024, 5406270, 5406271, 5406272 };

inline constexpr std::array<uint32, 41> PartyAnimalSpawns = {
    5406000, 5406001, 5406002, 5406003, 5406004, 5406005, 5406006, 5406007, 5406008, 5406009,
    5406010, 5406011, 5406012, 5406013, 5406014, 5406015, 5406016, 5406017, 5406018, 5406019,
    5406025, 5406026, 5406027, 5406028, 5406029, 5406030, 5406031, 5406039, 5406052, 5406053,
    5406054, 5406055, 5406056, 5406057, 5406058, 5406059, 5406060, 5406061, 5406062, 5406063,
    5406064
};

// What the instance and its creatures tell each other.
enum ActionId : int32
{
    ACTION_OOK_JUMP = 1,         // Ook-Ook: the fortieth hozen is dead, down from the balcony
    ACTION_HOPTALLUS_INTRO,      // Hoptallus: out of the keg
    ACTION_YAN_ZHU_APPEAR,       // Yan-Zhu: the third wave is dead
    ACTION_PACK_CALLED,          // a party animal: called by its pack's puller, so it calls nobody itself
    ACTION_ANIMAL_LEAVE,         // a party animal: the gate is open, walk off
    ACTION_GAO_WAVE_1,           // Uncle Gao: his line for each wave, in order
    ACTION_GAO_WAVE_2,
    ACTION_GAO_WAVE_3,
    ACTION_GAO_BOSS,             // Uncle Gao: his line for Yan-Zhu
    ACTION_GAO_OUTRO,            // Uncle Gao: Yan-Zhu is dead
    ACTION_GAO_CHEN_ARRIVED,     // Uncle Gao: Chen stands beside Yan-Zhu
    ACTION_CHEN_ENTER,           // Chen: run in to Yan-Zhu
    ACTION_CHEN_LEAVE            // Chen: walk to his last place
};

// What a creature's GetData tells the hit lines about its spells.
enum CreatureDataId : uint32
{
    DATA_BLAST = 1,       // a barrel: its blast's number
    DATA_BLOAT,           // a bloated stalker: its Bloat's number,
    DATA_BLOAT_HOST,      // who carries it,
    DATA_BLOAT_STALKER    // and which of the two it is
};

// The number of a cast, a blast or a Bloat, for the log lines alone.
inline uint32 NextCast()
{
    static std::atomic<uint32> casts{ 0 };
    return ++casts;
}

// Where Yan-Zhu stands.
Position const YanZhuSpot = { -703.44f, 1162.43f, 166.22f, 0.24f };

// The living creature of a DB spawn, or none. No script keeps such a creature's GUID: each respawn has a new one.
inline Creature* BySpawn(Map* map, uint32 spawnId)
{
    auto const bounds = map->GetCreatureBySpawnIdStore().equal_range(spawnId);
    for (auto it = bounds.first; it != bounds.second; ++it)
        if (it->second->IsAlive())
            return it->second;

    return nullptr;
}

// A boss's state for the policy; not started without an instance.
inline Encounter BossEncounter(InstanceScript const* instance, uint32 boss)
{
    return instance ? static_cast<Encounter>(instance->GetBossState(boss)) : Encounter::NotStarted;
}

// A region of the policy as the core's boundaries: its shape in 2D and its height, which a boss's list holds together.
inline AreaBoundary const* RoomShape(Region const& region)
{
    if (region.shape == Shape::Cylinder)
        return new CircleBoundary(Position(region.x0, region.y0), region.x1);

    return new RectangleBoundary(region.x0, region.x1, region.y0, region.y1);
}

inline AreaBoundary const* RoomHeight(Region const& region)
{
    return new ZRangeBoundary(region.minZ, region.maxZ);
}

template <class AI, class T>
inline AI* GetBreweryAI(T* obj)
{
    return GetInstanceAI<AI>(obj, ScriptName);
}

#define RegisterBreweryCreatureAI(ai_name) RegisterCreatureAIWithFactory(ai_name, GetBreweryAI)

void RegisterInstance();
void RegisterTrash();
void RegisterOokOok();
void RegisterHoptallus();
void RegisterYanZhu();
}

#endif
