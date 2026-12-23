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
// Modified 2026-12: an AzerothCore port of the Cataclysm Preservation Project's instance_stonecore.cpp.
// Left out: the teleporter creatures, which are not in our rows (Q5's trigger pair is in Trash.cpp), and the last
// group's ready stance, which 3.3.5 has no anim kit for.
// Not CPP's: Slabhide's intro waits for Corborus's (finding 4); the event index is saved through the policy; Corborus
// and Slabhide are summoned only while none is in the world; Millhouse and his two formations are found by entry,
// formation and spawn id, and despawned for a week, again whenever one is created after the intro (decision 10); each
// fight logs a line, and its player auras come off as it ends.

#include "Stonecore.h"
#include "Creature.h"
#include "CreatureGroups.h"
#include "GameObject.h"
#include "GameTime.h"
#include "InstanceMapScript.h"
#include "InstanceScript.h"
#include "LeeroyBrcPolicy.h"
#include "LeeroyStonecorePolicy.h"
#include "Log.h"
#include "Map.h"
#include "Player.h"

#include <array>
#include <string_view>
#include <unordered_map>

namespace Leeroy::Stonecore
{
namespace
{
constexpr char const* SaveHeader = "SC";
constexpr std::array<std::string_view, ENCOUNTER_COUNT> BossNames = { "corborus", "slabhide", "ozruk", "azil" };
constexpr float MillhouseEventFacing = 1.570796f;

ObjectData const creatureData[] =
{
    { NPC_MILLHOUSE_MANASTORM, DATA_MILLHOUSE_MANASTORM },
    { BOSS_CORBORUS, DATA_CORBORUS },
    { BOSS_SLABHIDE, DATA_SLABHIDE },
    { BOSS_OZRUK, DATA_OZRUK },
    { BOSS_HIGH_PRIESTESS_AZIL, DATA_HIGH_PRIESTESS_AZIL },
    { 0, 0 }
};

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

// The formation a DB spawn belongs to, by the formation table rather than the creature's group, which the core may
// not have joined yet when the instance hears of it; 0 for none and for every summon.
uint32 FormationOf(Creature const* creature)
{
    ObjectGuid::LowType const spawnId = creature->GetSpawnId();
    if (!spawnId)
        return 0;

    auto const& groups = sFormationMgr->CreatureGroupMap;
    auto const found = groups.find(spawnId);
    return found == groups.end() ? 0 : found->second.leaderGUID;
}
}

struct instance_stonecore : public InstanceScript
{
    using InstanceScript::SetPersistentDataCount; // for DeclareSave

    explicit instance_stonecore(Map* map) : InstanceScript(map)
    {
        SetHeaders(SaveHeader);
        SetBossNumber(ENCOUNTER_COUNT);
        DeclareSave(*this);
        LoadObjectData(creatureData, nullptr);
    }

    // CPP's setup, once per instance life: Corborus and Slabhide where the event left them. A restart forgets the
    // 30-second respawn of a lost fight; this brings the boss back instead.
    void OnPlayerEnter(Player* player) override
    {
        InstanceScript::OnPlayerEnter(player);
        if (_initialSetupDone)
            return;

        _initialSetupDone = true;
        SummonIfAbsent(DATA_CORBORUS);
        SummonIfAbsent(DATA_SLABHIDE);
    }

    void OnGameObjectCreate(GameObject* go) override
    {
        InstanceScript::OnGameObjectCreate(go);

        switch (go->GetEntry())
        {
            case GAMEOBJECT_CORBORUS_ROCKDOOR:
                _corborusRockDoor = go->GetGUID();
                if (Index() >= EventIndex::CorborusIntro)
                    go->SetGoState(GO_STATE_ACTIVE);
                break;
            case GAMEOBJECT_SLABHIDE_ROCK_WALL:
                _slabhideRockWalls[go->GetSpawnId()] = go->GetGUID();
                break;
            default:
                break;
        }
    }

    void OnCreatureCreate(Creature* creature) override
    {
        InstanceScript::OnCreatureCreate(creature);

        switch (creature->GetEntry())
        {
            case BOSS_CORBORUS:
            case BOSS_SLABHIDE:
                creature->setActive(true);
                break;
            default:
                break;
        }

        uint32 const formation = FormationOf(creature);
        if (!IsEventMember(creature->GetEntry(), formation))
            return;

        // Removing a creature inside OnCreatureCreate is unsafe, so it goes after a moment; until then it neither
        // fights nor can be picked.
        if (EventMemberStaysDown(Index()))
        {
            creature->SetReactState(REACT_PASSIVE);
            creature->SetImmuneToAll(true);
            creature->SetUnitFlag(UNIT_FLAG_NOT_SELECTABLE);
            creature->DespawnOrUnsummon(EventDespawnDelay, EventDespawnRespawn);
            return;
        }

        if (formation == CREATURE_FORMATION_MILLHOUSE_EVENT_LAST_GROUP)
            creature->SetReactState(REACT_PASSIVE);
    }

    void OnUnitDeath(Unit* unit) override
    {
        if (!unit->IsPlayer())
            return;

        for (uint32 boss = 0; boss < ENCOUNTER_COUNT; ++boss)
            if (GetBossState(boss) == IN_PROGRESS)
                ++_pulls[boss].deaths;
    }

    uint32 GetData(uint32 type) const override
    {
        switch (type)
        {
            case DATA_EVENT_PROGRESS:
                return static_cast<uint32>(Index());
            default:
                return 0;
        }
    }

    bool SetBossState(uint32 type, EncounterState state) override
    {
        Brc::State const from = StateOf(GetBossState(type));
        if (!InstanceScript::SetBossState(type, state))
            return false;

        Record(type, Brc::EncounterEvent(from, StateOf(state)));

        // A boss can die or win with a mechanic in flight: nobody stays gripped, cursed or bleeding afterwards.
        if (from == Brc::State::InProgress)
            for (uint32 aura : PlayerAuras(type))
                DoRemoveAurasDueToSpellOnPlayers(aura);

        switch (type)
        {
            case DATA_CORBORUS:
                if (state == FAIL)
                    ScheduleRespawn(DATA_CORBORUS);
                break;
            case DATA_SLABHIDE:
                // Open rock walls (Slabhide's AI closes them, because it must be delayed)
                if (state != IN_PROGRESS)
                    SetData(DATA_SLABHIDE_ROCK_WALL, 1);
                if (state == FAIL)
                    ScheduleRespawn(DATA_SLABHIDE);
                break;
            default:
                break;
        }

        return true;
    }

    void SetData(uint32 type, uint32 data) override
    {
        switch (type)
        {
            case DATA_HANDLE_CORBORUS_ROCKDOOR:
                HandleGameObject(_corborusRockDoor, true);
                break;
            case DATA_MILLHOUSE_EVENT_FACE:
                MillhouseEventFace();
                break;
            case DATA_MILLHOUSE_EVENT_KNOCKBACK:
                MillhouseEventKnockback();
                break;
            case DATA_MILLHOUSE_EVENT_DESPAWN:
                MillhouseEventDespawn();
                break;
            case DATA_SLABHIDE_ROCK_WALL:
                for (auto const& [spawnId, guid] : _slabhideRockWalls)
                    HandleGameObject(guid, data != 0);
                break;
            case DATA_EVENT_PROGRESS:
                AdvanceTo(EventIndexOf(data));
                break;
            default:
                break;
        }
    }

private:
    struct Pull
    {
        uint32 startedMs = 0;
        uint32 deaths = 0;
    };

    EventIndex Index() const
    {
        return SavedEventIndex(*this);
    }

    void AdvanceTo(EventIndex to)
    {
        switch (to)
        {
            case EventIndex::CorborusIntro:
                if (!CorborusIntroAllowed(Index()))
                    return;
                if (Creature* corborus = GetCreature(DATA_CORBORUS); corborus && corborus->IsAIEnabled)
                    corborus->AI()->DoAction(ACTION_CORBORUS_INTRO);
                else
                    MillhouseEventDespawn();
                break;
            case EventIndex::SlabhideIntro:
                if (!SlabhideIntroAllowed(Index(), GetBossState(DATA_CORBORUS) == DONE))
                    return;
                if (Creature* slabhide = GetCreature(DATA_SLABHIDE); slabhide && slabhide->IsAIEnabled)
                    slabhide->AI()->DoAction(ACTION_SLABHIDE_INTRO);
                break;
            default:
                return;
        }

        SaveEventIndex(*this, to);
        SaveToDB();
    }

    void SummonIfAbsent(uint32 boss)
    {
        if (!SummonBoss(GetBossState(boss) == DONE, GetCreature(boss) != nullptr))
            return;

        if (boss == DATA_CORBORUS)
            instance->SummonCreature(BOSS_CORBORUS, BossSpot(Index(), EventIndex::CorborusIntro) == Spot::Respawn
                ? CorborusRespawnPos : CorborusSpawnPos);
        else
            instance->SummonCreature(BOSS_SLABHIDE, BossSpot(Index(), EventIndex::SlabhideIntro) == Spot::Respawn
                ? SlabhideRespawnPos : SlabhideSpawnPos);
    }

    void ScheduleRespawn(uint32 boss)
    {
        scheduler.Schedule(FailRespawn, [this, boss](TaskContext) { SummonIfAbsent(boss); });
    }

    // Millhouse and the members of the event's formations now in the world, wherever they stand.
    template <class Action>
    void ForEachEventMember(bool lastGroupOnly, Action&& action)
    {
        for (auto const& [spawnId, creature] : instance->GetCreatureBySpawnIdStore())
        {
            if (!creature->IsInWorld())
                continue;

            uint32 const formation = FormationOf(creature);
            if (!IsEventMember(creature->GetEntry(), formation))
                continue;

            bool const millhouse = creature->GetEntry() == NPC_MILLHOUSE_MANASTORM;
            if (lastGroupOnly && !millhouse && formation != CREATURE_FORMATION_MILLHOUSE_EVENT_LAST_GROUP)
                continue;

            action(creature);
        }
    }

    // Face Millhouse and the last group to Corborus
    void MillhouseEventFace()
    {
        ForEachEventMember(true, [](Creature* creature) { creature->SetFacingTo(MillhouseEventFacing); });
    }

    // Knock back Millhouse and the last group
    void MillhouseEventKnockback()
    {
        ForEachEventMember(true, [](Creature* creature)
        {
            if (creature->IsAlive())
                creature->CastSpell(creature, SPELL_RING_WYRM_KNOCKBACK, true);
        });
    }

    // Despawn Millhouse and both formations, for longer than any instance lives
    void MillhouseEventDespawn()
    {
        ForEachEventMember(false, [](Creature* creature)
        {
            creature->DespawnOrUnsummon(EventDespawnDelay, EventDespawnRespawn);
        });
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

        uint32 const alive = instance->GetPlayersCountExceptGMs(true);
        uint32 const ms = pull.startedMs ? now - pull.startedMs : 0;
        LOG_INFO("module.leeroy", "{}", EncounterLine(BossNames[boss], event, ms, alive, pull.deaths));
        if (event != "engage")
            pull = Pull{};
    }

    ObjectGuid _corborusRockDoor;
    std::unordered_map<ObjectGuid::LowType, ObjectGuid> _slabhideRockWalls;
    std::array<Pull, ENCOUNTER_COUNT> _pulls{};
    bool _initialSetupDone = false;
};

void RegisterInstance()
{
    RegisterInstanceScript(instance_stonecore, MapId);
}
}

void AddSC_leeroy_stonecore()
{
    Leeroy::Stonecore::RegisterInstance();
    Leeroy::Stonecore::RegisterTrash();
    Leeroy::Stonecore::RegisterCorborus();
    Leeroy::Stonecore::RegisterSlabhide();
    Leeroy::Stonecore::RegisterOzruk();
    Leeroy::Stonecore::RegisterAzil();
}
