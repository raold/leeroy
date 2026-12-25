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
// Modified 2026-12: an AzerothCore port of the Cataclysm Preservation Project's instance_throne_of_the_tides.cpp.
// Left out: the camera, the teleporters and the Ozumat vehicles, which have no data here; the falling rocks, whose
// object is not in our data; the floor adds' paths, which have no rows.
// Not CPP's: the event index and the dead sentries are saved, door 4 stays open and the wing empty after a restart, and
// Ulthok comes back home after a restart past his arrival. A summoned boss that wins comes back by the core's own
// evade respawn, at his home spot, 30 seconds later.

#include "ThroneOfTheTides.h"
#include "Creature.h"
#include "GameObject.h"
#include "GameTime.h"
#include "InstanceMapScript.h"
#include "InstanceScript.h"
#include "LeeroyBrcPolicy.h"
#include "LeeroyTottPolicy.h"
#include "Log.h"
#include "Map.h"
#include "MotionMaster.h"
#include "MoveSpline.h"
#include "ObjectMgr.h"
#include "Player.h"
#include "TemporarySummon.h"

#include <array>
#include <string_view>
#include <unordered_set>
#include <vector>

namespace Leeroy::Tott
{
namespace
{
constexpr char const* SaveHeader = "TOTT";

enum Spells : uint32
{
    SPELL_WATER_JUMP_THROUGH_WINDOW_VISUAL = 74048,
    SPELL_GEYSER_DUMMY = 91347,
    SPELL_GEYSER_DUMMY_KNOCKBACK = 91349,
    SPELL_SHOCK_DEFENSE = 85170,
    SPELL_SHOCK_DEFENSE_OZUMAT = 86635,
    SPELL_ULTHOK_INTRO_VISUAL_CEILING_IMPACT = 76021,
    SPELL_ULTHOK_INTRO_JUMP = 82960,
    SPELL_ULTHOK_INTRO_VISUAL_STATE = 76017
};

enum Sounds : uint32
{
    SOUND_ULTHOK_INTRO = 18546
};

enum Groups : uint32
{
    GROUP_DEFENSE = 1
};

ObjectData const creatureData[] =
{
    { BOSS_LADY_NAZJAR,        DATA_LADY_NAZJAR          },
    { BOSS_COMMANDER_ULTHOK,   DATA_COMMANDER_ULTHOK     },
    { BOSS_MINDBENDER_GHURSHA, DATA_MINDBENDER_GHURSHA   },
    { BOSS_OZUMAT,             DATA_OZUMAT               },
    { NPC_LADY_NAZJAR,         DATA_LADY_NAZJAR_GAUNTLET },
    { NPC_NEPTULON,            DATA_NEPTULON             },
    { NPC_ERUNAK_STONESPEAKER, DATA_ERUNAK_STONESPEAKER  },
    { 0,                       0                         }
};

ObjectData const gameobjectData[] =
{
    { GO_DOODAD_ABYSSAL_MAW_DOOR_1,           DATA_ABYSSAL_MAW_DOOR_1                 },
    { GO_DOODAD_ABYSSAL_MAW_DOOR_2,           DATA_ABYSSAL_MAW_DOOR_2                 },
    { GO_DOODAD_ABYSSAL_MAW_DOOR_4,           DATA_ABYSSAL_MAW_DOOR_4                 },
    { GO_THRONE_OF_THE_TIDES_DEFENSE_SYSTEM,  DATA_THRONE_OF_THE_TIDES_DEFENSE_SYSTEM },
    { GO_DOODAD_INVISIBLE_DOOR_1,             DATA_INVISIBLE_DOOR_1                   },
    { GO_DOODAD_INVISIBLE_DOOR_2,             DATA_INVISIBLE_DOOR_2                   },
    { GO_DOODAD_ABYSSAL_LEVIATHAN_TENTACLE_1, DATA_LEVIATHAN_TENTACLE_1               },
    { GO_DOODAD_ABYSSAL_LEVIATHAN_TENTACLE_2, DATA_LEVIATHAN_TENTACLE_2               },
    { GO_DOODAD_ABYSSAL_CORAL_CHUNK_CEILING,  DATA_ABYSSAL_CORAL_CHUNK                },
    { 0,                                      0                                       }
};

DoorData const doorData[] =
{
    { GO_DOODAD_ABYSSAL_MAW_DOOR_1, DATA_COMMANDER_ULTHOK, DOOR_TYPE_ROOM },
    { GO_DOODAD_ABYSSAL_MAW_DOOR_2, DATA_COMMANDER_ULTHOK, DOOR_TYPE_ROOM },
    { GO_DOODAD_ABYSSAL_MAW_DOOR_4, DATA_OZUMAT,           DOOR_TYPE_ROOM },
    { 0,                            0,                     DOOR_TYPE_ROOM }
};

constexpr std::array<std::string_view, ENCOUNTER_COUNT> BossNames = { "nazjar", "ulthok", "ghursha", "ozumat" };

Position const ShockDefenseDummyPos = { -188.321f, 805.252f, 384.9963f };
Position const UlthokIntroDummyPos = { 51.1059f, 802.1563f, 846.4826f };
Position const LadyNazjarGauntletPos = { -20.19097f, 802.0608f, 807.5371f, 3.141593f };
Position const CommanderUlthokIntroPos = { 51.9911f, 802.6801f, 888.0374f, 6.198466f };
Position const CommanderUlthokRespawnPos = { 51.5573f, 802.717f, 805.7309f, 6.230825f };

Position const FirstInvaderPositions[] =
{
    { -409.0035f, 839.2552f, 262.0498f, 5.119945f }, // Naz'jar Spiritmender
    { -396.9653f, 779.9288f, 265.7069f, 1.55391f  }, // Naz'jar Spiritmender
    { -421.6042f, 839.7882f, 263.3889f, 4.842506f }, // Naz'jar Invader
    { -411.3646f, 778.8055f, 262.9503f, 1.528872f }  // Naz'jar Invader
};

Position const FirstInvaderInitialMovePositions[] =
{
    { -400.842f, 820.351f, 263.69f  },
    { -396.74f,  793.269f, 260.422f },
    { -418.925f, 819.314f, 261.505f },
    { -410.885f, 790.238f, 261.178f }
};

Position const FirstInvaderJumpPositions[] =
{
    { -410.087f, 807.931f, 248.335f, 3.106686f },
    { -409.13f,  802.774f, 248.357f, 3.106686f },
    { -414.969f, 810.604f, 248.433f, 3.106686f },
    { -413.5f,   798.38f,  248.561f, 3.106686f }
};

Position const LadyNazjarInvaderPositions[] =
{
    { -103.3125f, 775.8559f, 810.9689f, 1.448623f },
    { -70.23785f, 774.9618f, 810.3751f, 1.712018f },
    { -72.86459f, 831.441f,  809.7106f, 4.86808f  },
    { -135.0625f, 772.4739f, 810.089f,  1.448623f },
    { -135.5764f, 831.9948f, 808.1715f, 4.39823f  },
    { -103.8837f, 832.8108f, 808.739f,  4.572762f }
};

Position const LadyNazjarInvaderInitialMovePositions[] =
{
    { -102.865f, 782.165f, 806.063f },
    { -71.2622f, 782.167f, 804.698f },
    { -71.4601f, 822.493f, 806.099f },
    { -134.22f,  785.163f, 809.356f },
    { -133.75f,  822.464f, 806.963f },
    { -102.62f,  822.491f, 806.619f }
};

Position const LadyNazjarInvaderJumpPositions[] =
{
    { -101.747f, 798.698f, 796.926f, 3.159046f },
    { -68.9392f, 798.405f, 796.894f, 3.298672f },
    { -68.0035f, 805.835f, 796.846f, 3.211406f },
    { -136.613f, 799.226f, 796.844f, 3.176499f },
    { -135.474f, 806.198f, 796.912f, 3.176499f },
    { -101.955f, 806.373f, 796.964f, 3.071779f }
};

Position const GilgoblinHunterPositions[] =
{
    { -296.0759f, 668.8297f, 280.8867f, 2.188809f },
    { -295.146f,  662.971f,  281.3593f, 2.202956f },
    { -291.068f,  665.408f,  281.9814f, 2.15424f  },
    { -296.477f,  661.01f,   281.4153f, 2.23188f  },
    { -297.7917f, 671.1694f, 280.5178f, 2.186387f },
    { -296.523f,  665.198f,  281.0583f, 2.25458f  }
};

Position const GilgoblinAquamagePositions[] =
{
    { -288.911f, 667.142f, 282.2543f, 2.14487f  },
    { -297.938f, 659.363f, 281.7794f, 2.262644f }
};

Position const FacelessWatcherPosition = { -292.3462f, 664.1631f, 281.7034f, 2.1634f };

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

// CPP's invaders: they swim to a window, jump through it, and fight once they land.
void JumpThroughWindow(Creature* invader, Position const& movePos, Position const& jumpPos)
{
    invader->SetUnitFlag(UNIT_FLAG_IMMUNE_TO_PC);
    invader->SetDisableGravity(true);
    invader->SetReactState(REACT_PASSIVE);
    invader->GetMotionMaster()->MovePoint(0, movePos, FORCED_MOVEMENT_NONE, 0.0f, false);
    int32 const swim = invader->movespline->Duration() + 200;
    invader->m_Events.AddEventAtOffset([invader, jumpPos]()
    {
        invader->CastSpell(invader, SPELL_WATER_JUMP_THROUGH_WINDOW_VISUAL, true);
        invader->GetMotionMaster()->MoveJump(jumpPos, 16.0f, 10.0f);
        invader->SetHomePosition(jumpPos);
        int32 const flight = invader->movespline->Duration();
        invader->m_Events.AddEventAtOffset([invader, jumpPos]()
        {
            invader->RemoveAurasDueToSpell(SPELL_WATER_JUMP_THROUGH_WINDOW_VISUAL);
            invader->SetDisableGravity(false);
            invader->SetFacingTo(jumpPos.GetOrientation());
            invader->RemoveUnitFlag(UNIT_FLAG_IMMUNE_TO_PC);
            invader->SetEmoteState(EMOTE_STATE_READY2HL);
            invader->SetReactState(REACT_AGGRESSIVE);
        }, Milliseconds(std::max(flight, 1)));
    }, Milliseconds(swim));
}
}

struct instance_throne_of_the_tides : public InstanceScript
{
    using InstanceScript::SetPersistentDataCount; // for DeclareSave

    explicit instance_throne_of_the_tides(Map* map) : InstanceScript(map)
    {
        SetHeaders(SaveHeader);
        SetBossNumber(ENCOUNTER_COUNT);
        DeclareSave(*this);
        LoadObjectData(creatureData, gameobjectData);
        LoadDoorData(doorData);
    }

    // Every instance starts here, a saved one before its Load. Respawn times stand, so a sentry killed before a restart
    // stays dead and the saved count stays true.
    void Initialize() override
    {
        instance->SpawnGroupSpawn(SpawnGroupOzumatWing);
    }

    void Load(char const* data) override
    {
        InstanceScript::Load(data);

        // Nothing of the group is in the world yet: this only keeps it from spawning.
        if (!CurrentLayout().wingSpawned)
            instance->SpawnGroupDespawn(SpawnGroupOzumatWing);

        // Summoned at the first update, once the map is fully up.
        if (CurrentLayout().ulthokAtHome)
            scheduler.Schedule(1s, [this](TaskContext)
            {
                if (!GetCreature(DATA_COMMANDER_ULTHOK) && GetBossState(DATA_COMMANDER_ULTHOK) != DONE)
                    instance->SummonCreature(BOSS_COMMANDER_ULTHOK, CommanderUlthokRespawnPos);
            });
    }

    // Enslave's strength is a savable aura: nobody takes it or the charm out of the map, nor brings them back in,
    // except the player Ghur'sha holds right now.
    void OnPlayerEnter(Player* player) override
    {
        InstanceScript::OnPlayerEnter(player);
        ObjectGuid held;
        if (Creature* ghursha = GetCreature(DATA_MINDBENDER_GHURSHA))
            if (ghursha->IsAIEnabled)
                held = ghursha->AI()->GetGUID(DATA_GHURSHA_ENSLAVED);

        if (player->GetGUID() != held)
            for (uint32 aura : EnslaveAuras())
                player->RemoveAurasDueToSpell(aura);
    }

    void OnPlayerLeave(Player* player) override
    {
        InstanceScript::OnPlayerLeave(player);
        for (uint32 aura : EnslaveAuras())
            player->RemoveAurasDueToSpell(aura);
    }

    bool SetBossState(uint32 type, EncounterState state) override
    {
        Brc::State const from = StateOf(GetBossState(type));
        if (!InstanceScript::SetBossState(type, state))
            return false;

        Record(type, Brc::EncounterEvent(from, StateOf(state)));

        // A boss can die or win with a mechanic in flight: nobody stays held, charmed or burning afterwards.
        if (from == Brc::State::InProgress)
            for (uint32 aura : PlayerAuras(type))
                DoRemoveAurasDueToSpellOnPlayers(aura);

        switch (type)
        {
            case DATA_LADY_NAZJAR:
                if (state == DONE)
                    if (GameObject* defenseSystem = GetGameObject(DATA_THRONE_OF_THE_TIDES_DEFENSE_SYSTEM))
                        defenseSystem->RemoveGameObjectFlag(GO_FLAG_NOT_SELECTABLE);
                break;
            default:
                break;
        }

        return true;
    }

    void OnCreatureCreate(Creature* creature) override
    {
        InstanceScript::OnCreatureCreate(creature);

        switch (creature->GetEntry())
        {
            case BOSS_OZUMAT:
            case NPC_LADY_NAZJAR:
            case NPC_OZUMAT_ADD_SPAWNER:
                creature->setActive(true);
                creature->SetVisibilityDistanceOverride(VisibilityDistanceType::Gigantic);
                break;
            case NPC_WORLD_TRIGGER_INFINITE_AOI:
                creature->setActive(true);
                creature->SetVisibilityDistanceOverride(VisibilityDistanceType::Gigantic);
                if (creature->GetExactDist2dSq(ShockDefenseDummyPos) < 1.0f)
                    _shockDefenseDummy = creature->GetGUID();
                else if (creature->GetExactDist2dSq(UlthokIntroDummyPos) < 1.0f)
                    _ulthokIntroDummy = creature->GetGUID();
                else
                    _infiniteAoiDummies.push_back(creature->GetGUID());
                break;
            case NPC_GEYSER_DUMMY:
                _geysers.push_back(creature->GetGUID());
                break;
            case NPC_DEEP_MURLOC_INVADER:
            case NPC_VICIOUS_MINDLASHER:
            case NPC_UNYIELDING_BEHEMOTH:
            case NPC_BLIGHT_BEAST:
            case NPC_BLIGHT_OF_OZUMAT:
            case NPC_BLIGHT_OF_OZUMAT_2:
                if (Creature* neptulon = GetCreature(DATA_NEPTULON))
                    if (neptulon->IsAIEnabled)
                        neptulon->AI()->JustSummoned(creature);
                break;
            case NPC_UNSTABLE_CORRUPTION:
                StartCorruptionClock(creature);
                break;
            default:
                break;
        }
    }

    void OnGameObjectCreate(GameObject* go) override
    {
        InstanceScript::OnGameObjectCreate(go);

        // Door 1 is a room door, which the core opens on creation, as CPP's does.
        Layout const layout = CurrentLayout();
        switch (go->GetEntry())
        {
            case GO_DOODAD_ABYSSAL_MAW_DOOR_4:
                if (!layout.doorFourOpen)
                    go->SetGoState(GO_STATE_READY);
                break;
            case GO_THRONE_OF_THE_TIDES_DEFENSE_SYSTEM:
                // Its template here has no flags: it waits for Naz'jar either way.
                if (layout.defenseUsable)
                    go->RemoveGameObjectFlag(GO_FLAG_NOT_SELECTABLE);
                else
                    go->SetGameObjectFlag(GO_FLAG_NOT_SELECTABLE);
                break;
            case GO_DOODAD_INVISIBLE_DOOR_1:
            case GO_DOODAD_INVISIBLE_DOOR_2:
                if (layout.corridorOpen)
                    go->SetGoState(GO_STATE_ACTIVE);
                break;
            case GO_DOODAD_ABYSSAL_LEVIATHAN_TENTACLE_1:
            case GO_DOODAD_ABYSSAL_LEVIATHAN_TENTACLE_2:
                go->SetVisibilityDistanceOverride(VisibilityDistanceType::Gigantic);
                // For good: after the 2 h of its spawn row the core would show it again and tell nobody.
                if (layout.corridorOpen)
                    go->DespawnOrUnsummon(0ms, Seconds(YEAR));
                break;
            case GO_DOODAD_ABYSSAL_CORAL_CHUNK_CEILING:
                if (layout.coralBroken)
                    go->DespawnOrUnsummon(0ms, Seconds(YEAR));
                break;
            default:
                break;
        }
    }

    uint32 GetData(uint32 type) const override
    {
        return type == DATA_CURRENT_EVENT_PROGRESS ? static_cast<uint32>(SavedProgress(*this)) : 0;
    }

    void SetData(uint32 type, uint32 data) override
    {
        switch (type)
        {
            case DATA_CURRENT_EVENT_PROGRESS:
                AdvanceTo(ProgressOf(data));
                break;
            case DATA_LADY_NAZJAR_GEYSERS:
                for (ObjectGuid const& guid : _geysers)
                {
                    Creature* geyser = instance->GetCreature(guid);
                    if (!geyser)
                        continue;

                    if (data == IN_PROGRESS)
                    {
                        geyser->CastSpell(geyser, SPELL_GEYSER_DUMMY);
                        geyser->m_Events.AddEventAtOffset([geyser]()
                        {
                            geyser->RemoveAurasDueToSpell(SPELL_GEYSER_DUMMY);
                            geyser->CastSpell(geyser, SPELL_GEYSER_DUMMY_KNOCKBACK);
                        }, 6s);
                    }
                    else
                    {
                        geyser->RemoveAllAuras();
                        geyser->m_Events.KillAllEvents(true);
                    }
                }
                break;
            default:
                break;
        }
    }

    void OnUnitDeath(Unit* unit) override
    {
        if (unit->IsPlayer())
        {
            for (uint32 boss = 0; boss < ENCOUNTER_COUNT; ++boss)
                if (GetBossState(boss) == IN_PROGRESS)
                    ++_pulls[boss].deaths;

            if (GetBossState(DATA_OZUMAT) == IN_PROGRESS)
                scheduler.Schedule(100ms, [this](TaskContext) { CheckOzumatFailed(); });
            return;
        }

        Creature* creature = unit->ToCreature();
        if (!creature)
            return;

        switch (creature->GetEntry())
        {
            case NPC_NAZJAR_INVADER_2:
            case NPC_NAZJAR_SPIRITMENDER_2:
                if (Creature* nazjar = GetCreature(DATA_LADY_NAZJAR_GAUNTLET))
                    if (nazjar->IsAIEnabled)
                        nazjar->AI()->SummonedCreatureDies(creature, nullptr);
                break;
            case NPC_TAINTED_SENTRY:
                SentryKilled();
                break;
            case NPC_UNSTABLE_CORRUPTION:
                if (creature->GetSpawnId())
                    creature->DespawnOrUnsummon(3s, CurrentLayout().doorFourOpen ? Seconds(YEAR) : 0s);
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

    Progress CurrentProgress() const
    {
        return SavedProgress(*this);
    }

    Layout CurrentLayout() const
    {
        return Restart(CurrentProgress(), GetBossState(DATA_LADY_NAZJAR) == DONE,
            GetBossState(DATA_COMMANDER_ULTHOK) == DONE, GetBossState(DATA_OZUMAT) == DONE,
            SavedSentriesDead(*this));
    }

    void AdvanceTo(Progress to)
    {
        Progress const from = CurrentProgress();
        if (!ProgressMayMove(from, to))
            return;

        if (to == Progress::DefenseSystem && GetBossState(DATA_LADY_NAZJAR) != DONE)
            return;

        if (to == Progress::UlthokArrived && !CanSummonUlthok(GetBossState(DATA_LADY_NAZJAR) == DONE, from))
            return;

        SaveProgress(*this, to);
        LOG_INFO("module.leeroy", "tott_progress from={} to={}", static_cast<uint32>(from), static_cast<uint32>(to));

        switch (to)
        {
            case Progress::FirstInvaders:
                for (uint8 i = 0; i < 4; ++i)
                    if (Creature* invader = instance->SummonCreature(i < 2 ? NPC_NAZJAR_SPIRITMENDER_1 : NPC_NAZJAR_INVADER_1,
                        FirstInvaderPositions[i]))
                        JumpThroughWindow(invader, FirstInvaderInitialMovePositions[i], FirstInvaderJumpPositions[i]);
                break;
            case Progress::Gauntlet:
                instance->SummonCreature(NPC_LADY_NAZJAR, LadyNazjarGauntletPos);
                for (uint8 i = 0; i < 6; ++i)
                    if (Creature* invader = instance->SummonCreature(i < 3 ? NPC_NAZJAR_SPIRITMENDER_2 : NPC_NAZJAR_INVADER_2,
                        LadyNazjarInvaderPositions[i]))
                        JumpThroughWindow(invader, LadyNazjarInvaderInitialMovePositions[i], LadyNazjarInvaderJumpPositions[i]);
                break;
            case Progress::DefenseSystem:
                ActivateDefenseSystem();
                break;
            case Progress::UlthokArrived:
                BringUlthok();
                break;
            case Progress::NeptulonIntro:
                if (Creature* neptulon = GetCreature(DATA_NEPTULON))
                    if (neptulon->IsAIEnabled)
                        neptulon->AI()->DoAction(ACTION_CORAL_GARDEN_ENTERED);
                break;
            default:
                break;
        }
    }

    void ActivateDefenseSystem()
    {
        if (Creature* dummy = instance->GetCreature(_shockDefenseDummy))
            dummy->CastSpell(dummy, SPELL_SHOCK_DEFENSE_OZUMAT, true);

        if (GameObject* defenseSystem = GetGameObject(DATA_THRONE_OF_THE_TIDES_DEFENSE_SYSTEM))
            defenseSystem->SetGameObjectFlag(GO_FLAG_NOT_SELECTABLE);

        for (ObjectGuid const& guid : _infiniteAoiDummies)
            if (Creature* trigger = instance->GetCreature(guid))
                trigger->CastSpell(trigger, SPELL_SHOCK_DEFENSE, true);

        for (uint32 door : { DATA_INVISIBLE_DOOR_1, DATA_INVISIBLE_DOOR_2, DATA_ABYSSAL_MAW_DOOR_2 })
            if (GameObject* go = GetGameObject(door))
                go->SetGoState(GO_STATE_ACTIVE);

        if (GameObject* tentacle = GetGameObject(DATA_LEVIATHAN_TENTACLE_1))
            tentacle->DespawnOrUnsummon(20s, Seconds(YEAR));

        if (GameObject* tentacle = GetGameObject(DATA_LEVIATHAN_TENTACLE_2))
            tentacle->DespawnOrUnsummon(15s, Seconds(YEAR));

        scheduler.Schedule(17s, GROUP_DEFENSE, [this](TaskContext) { SummonGhurshaFloorAdds(); });
    }

    void BringUlthok()
    {
        if (Creature* ulthok = instance->SummonCreature(BOSS_COMMANDER_ULTHOK, CommanderUlthokIntroPos))
        {
            ulthok->SetUnitFlag(UNIT_FLAG_IMMUNE_TO_PC);
            ulthok->PlayDirectSound(SOUND_ULTHOK_INTRO);
            ulthok->CastSpell(ulthok, SPELL_ULTHOK_INTRO_VISUAL_STATE);
            ulthok->CastSpell(ulthok, SPELL_ULTHOK_INTRO_JUMP);
        }

        if (Creature* dummy = instance->GetCreature(_ulthokIntroDummy))
            dummy->CastSpell(dummy, SPELL_ULTHOK_INTRO_VISUAL_CEILING_IMPACT);

        scheduler.Schedule(2s, [this](TaskContext)
        {
            if (GameObject* coral = GetGameObject(DATA_ABYSSAL_CORAL_CHUNK))
            {
                coral->SendCustomAnim(0);
                coral->DespawnOrUnsummon(800ms, Seconds(YEAR));
            }

            if (Creature* ulthok = GetCreature(DATA_COMMANDER_ULTHOK))
            {
                ulthok->SetHomePosition(CommanderUlthokRespawnPos);
                ulthok->GetMotionMaster()->MoveTargetedHome();
            }
        });
    }

    void SummonGhurshaFloorAdds()
    {
        for (Position const& pos : GilgoblinHunterPositions)
            if (Creature* hunter = instance->SummonCreature(NPC_GILGOBLIN_HUNTER, pos))
                hunter->m_Events.AddEventAtOffset([hunter]() { hunter->SetEmoteState(EMOTE_STATE_HOLD_THROWN); }, 5s);

        for (Position const& pos : GilgoblinAquamagePositions)
            if (Creature* aquamage = instance->SummonCreature(NPC_GILGOBLIN_AQUAMAGE, pos))
                aquamage->m_Events.AddEventAtOffset([aquamage]() { aquamage->SetEmoteState(EMOTE_STATE_READY2HL); }, 5s);

        instance->SummonCreature(NPC_FACELESS_WATCHER, FacelessWatcherPosition);
    }

    // CPP gives each Unstable Corruption a clock: its first life ends at a random second within a minute, so the wave
    // does not come back all at once, and each life after that ends a minute in.
    void StartCorruptionClock(Creature* corruption)
    {
        ObjectGuid::LowType const spawnId = corruption->GetSpawnId();
        if (!spawnId)
            return;

        Seconds const life = _seenCorruptions.insert(spawnId).second ? Seconds(urand(1, 60)) : 60s;
        corruption->m_Events.AddEventAtOffset([corruption]()
        {
            if (corruption->IsAlive())
                corruption->KillSelf();
        }, life);
    }

    // The fourth sentry opens door 4 and ends the wing's respawns, as CPP's SetSpawnGroupInactive does: the living stay,
    // the dead stay dead.
    void SentryKilled()
    {
        uint32 const before = SavedSentriesDead(*this);
        uint32 const after = SentryDied(before);
        SaveSentriesDead(*this, after);
        LOG_INFO("module.leeroy", "tott_sentry dead={}", after);
        if (DoorFourOpen(before) || !DoorFourOpen(after))
            return;

        if (GameObject* door = GetGameObject(DATA_ABYSSAL_MAW_DOOR_4))
            door->SetGoState(GO_STATE_ACTIVE);

        time_t const later = GameTime::GetGameTime().count() + YEAR;
        auto const [first, last] = sObjectMgr->GetSpawnDataForGroup(SpawnGroupOzumatWing);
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

    void CheckOzumatFailed()
    {
        if (GetBossState(DATA_OZUMAT) != IN_PROGRESS)
            return;

        Creature* neptulon = GetCreature(DATA_NEPTULON);
        if (!OzumatFails(neptulon && neptulon->IsAlive(), instance->GetPlayersCountExceptGMs(true)))
            return;

        if (neptulon && neptulon->IsAIEnabled)
            neptulon->AI()->EnterEvadeMode(CreatureAI::EVADE_REASON_OTHER);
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

    ObjectGuid _shockDefenseDummy;
    ObjectGuid _ulthokIntroDummy;
    std::vector<ObjectGuid> _geysers;
    std::vector<ObjectGuid> _infiniteAoiDummies;
    std::unordered_set<ObjectGuid::LowType> _seenCorruptions;
    std::array<Pull, ENCOUNTER_COUNT> _pulls{};
};

void RegisterInstance()
{
    RegisterInstanceScript(instance_throne_of_the_tides, MapId);
}
}

void AddSC_leeroy_throne_of_the_tides()
{
    Leeroy::Tott::RegisterInstance();
    Leeroy::Tott::RegisterTrash();
    Leeroy::Tott::RegisterNazjar();
    Leeroy::Tott::RegisterUlthok();
    Leeroy::Tott::RegisterErunakGhursha();
    Leeroy::Tott::RegisterOzumat();
}
