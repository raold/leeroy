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
// Modified 2026-12 for leeroy from alexkulya/pandaria_5.4.8 e6b18fd2: instance_stormstout_brewery.cpp, and Uncle Gao's waves of boss_yanzhu_the_uncasked.cpp.
// The THANKS file above is THANKS.md of alexkulya/pandaria_5.4.8 at e6b18fd2.
// Left out: the challenge mode, the Banana Bar, and the hopper stream before Hoptallus's fight (decisions 7 and 8).
// Not pandaria's: every door is DoorData, the Barrel Door among them (decision 6); the save is the core's with the hozen
// count, the waves and the keg's intro; the scripted starts wait for the living (decision 10); the waves are the
// instance's, so Gao's reset loses nothing; Yan-Zhu is a DB spawn the third wave's end calls (decision 5).

#include "StormstoutBrewery.h"
#include "AreaBoundary.h"
#include "Boss.h"
#include "Creature.h"
#include "InstanceMapScript.h"
#include "InstanceScript.h"
#include "LeeroyBrcPolicy.h"
#include "LeeroySbPolicy.h"
#include "Log.h"
#include "Map.h"
#include "Player.h"
#include "Random.h"
#include "TemporarySummon.h"

#include <array>
#include <cstddef>
#include <span>
#include <string_view>
#include <vector>

namespace Leeroy::Sb
{
namespace
{
// Decision 6: Ook-Ook's exit and the Barrel Door open once he is beaten, the Carrot Door once Hoptallus is; Hoptallus's
// and Yan-Zhu's entrances shut while they fight.
DoorData const doorData[] =
{
    { GO_OOK_EXIT_DOOR,   DATA_OOK_OOK,   DOOR_TYPE_PASSAGE },
    { GO_OOK_DOOR,        DATA_OOK_OOK,   DOOR_TYPE_PASSAGE },
    { GO_HOPTAL_ENTRANCE, DATA_HOPTALLUS, DOOR_TYPE_ROOM    },
    { GO_INVIS_DOOR,      DATA_HOPTALLUS, DOOR_TYPE_PASSAGE },
    { GO_YANJU_ENTRANCE,  DATA_YAN_ZHU,   DOOR_TYPE_ROOM    },
    { 0,                  0,              DOOR_TYPE_ROOM    }
};

// Decision 9: a boss's boundaries hold together, so each room is its shape and its height.
BossBoundaryData const boundaries =
{
    { DATA_OOK_OOK,   RoomShape(kOokBoundary)        },
    { DATA_OOK_OOK,   RoomHeight(kOokBoundary)       },
    { DATA_HOPTALLUS, RoomShape(kHoptallusBoundary)  },
    { DATA_HOPTALLUS, RoomHeight(kHoptallusBoundary) },
    { DATA_YAN_ZHU,   RoomShape(kYanZhuBoundary)     },
    { DATA_YAN_ZHU,   RoomHeight(kYanZhuBoundary)    }
};

constexpr std::array<std::string_view, ENCOUNTER_COUNT> BossNames = { "ook-ook", "hoptallus", "yan-zhu" };

// Uncle Gao's three waves: the polls from his line to the brews, where they rise, and how.
constexpr std::array<uint8, kGaoWaves> WaveComesS = { 9, 12, 9 };
constexpr std::array<uint32, kGaoWaves> WaveVisuals = { SPELL_MEDIUM_SPAWN, SPELL_SMALL_SPAWN, SPELL_LARGE_SPAWN };
constexpr uint8 YanZhuComesS = 5;

Position const FirstWaveSpots[] =
{
    { -700.52f, 1167.84f, 166.22f, 0.25f },
    { -698.25f, 1159.97f, 166.22f, 0.25f },
    { -708.61f, 1165.69f, 166.22f, 0.25f },
    { -706.43f, 1157.70f, 166.22f, 0.25f }
};

Position const SecondWaveSpots[] =
{
    { -709.23f, 1152.57f, 166.22f, 0.17f },
    { -711.52f, 1160.55f, 166.22f, 0.17f },
    { -713.58f, 1168.67f, 166.22f, 0.17f },
    { -701.03f, 1154.85f, 166.22f, 0.17f },
    { -703.38f, 1162.76f, 166.22f, 0.17f },
    { -705.75f, 1170.97f, 166.22f, 0.17f },
    { -693.20f, 1157.04f, 166.22f, 0.17f },
    { -695.33f, 1165.07f, 166.22f, 0.17f },
    { -697.44f, 1173.05f, 166.22f, 0.17f }
};

Position const ThirdWaveSpots[] =
{
    { -702.09f, 1158.76f, 166.22f, 0.24f },
    { -704.20f, 1166.94f, 166.22f, 0.24f }
};

std::array<std::span<Position const>, kGaoWaves> const WaveSpots = { FirstWaveSpots, SecondWaveSpots, ThirdWaveSpots };

// A pull's clock and the members it has lost.
struct Pull
{
    uint32 startedMs = 0;
    uint32 deaths = 0;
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

// Gone for good, as far as the instance lasts. A second later, so a creature being created or a kill in progress is
// over first.
void Retire(Creature* creature)
{
    creature->DespawnOrUnsummon(1s, Seconds(YEAR));
}

void Tell(Creature* creature, int32 action)
{
    if (creature && creature->IsAIEnabled)
        creature->AI()->DoAction(action);
}
}

struct instance_stormstout_brewery : public InstanceScript
{
    using InstanceScript::SetPersistentDataCount; // for DeclareSave

    explicit instance_stormstout_brewery(Map* map) : InstanceScript(map)
    {
        SetHeaders(SaveHeader);
        SetBossNumber(ENCOUNTER_COUNT);
        LoadBossBoundaries(boundaries);
        DeclareSave(*this);
        LoadDoorData(doorData);

        scheduler.Schedule(1s, [this](TaskContext context)
        {
            PollStarts();
            context.Repeat(1s);
        });
    }

    // A save the core would misread loads nothing.
    void Load(char const* data) override
    {
        if (!data || !ParseSave(data))
        {
            LOG_ERROR("module.leeroy", "sb_save refused code={}", data ? "unreadable" : "empty");
            OUT_LOAD_INST_DATA_FAIL;
            return;
        }

        InstanceScript::Load(data);
        LOG_INFO("module.leeroy", "sb_restored slain={} waves={} intro={}", GetData(DATA_HOZEN_SLAIN),
            GetData(DATA_GAO_WAVES), GetData(DATA_HOPTALLUS_INTRO));
    }

    // dungeon-clear's hooks and the dojo wait on these.
    uint32 GetData(uint32 type) const override
    {
        return SavedData(*this, type);
    }

    // Auntie Stormstout and Chen talk once, as the first member comes in before Ook-Ook's fight.
    void OnPlayerEnter(Player* player) override
    {
        InstanceScript::OnPlayerEnter(player);
        if (introTold)
            return;

        introTold = true;
        scheduler.Schedule(1s, [this](TaskContext)
        {
            EncounterState const ook = GetBossState(DATA_OOK_OOK);
            if (ook != IN_PROGRESS && ook != DONE)
                Tell(BySpawn(instance, SPAWN_AUNTIE), 0);
        });
    }

    void OnCreatureCreate(Creature* creature) override
    {
        InstanceScript::OnCreatureCreate(creature);
        if (!creature->IsAlive())
            return;

        if (creature->GetSpawnId() == SPAWN_CARROT_BUNNY && CarrotDoorOpen(BossEncounter(this, DATA_HOPTALLUS)))
            creature->RemoveAurasDueToSpell(SPELL_CARROT_DOOR);

        switch (creature->GetEntry())
        {
            case NPC_HOZEN_PARTY_ANIMAL:
            case NPC_HOZEN_PARTY_ANIMAL_2:
            case NPC_HOZEN_PARTY_ANIMAL_3:
                // They have walked off already.
                if (HozenGateOpen(SavedHozenSlain(*this)))
                    Retire(creature);
                break;
            case NPC_HOZEN_HOLLERER:
                if (GetBossState(DATA_OOK_OOK) == DONE)
                    Retire(creature);
                break;
            case NPC_DRUNKEN_HOZEN_BRAWLER:
                // The core asks players for half the health a creature had at its last reset before it pays out, so
                // that is taken again from the tenth.
                creature->SetRegeneratingHealth(false);
                creature->SetHealth(creature->GetMaxHealth() / 10);
                creature->ResetPlayerDamageReq();
                break;
            case NPC_PURPOSE_BUNNY_GROUND:
                creature->m_Events.AddEventAtOffset([creature]()
                {
                    if (Creature* flying = creature->FindNearestCreature(NPC_PURPOSE_BUNNY_FLYING, 30.0f))
                        creature->CastSpell(flying, SPELL_GUSHING_BREW, true);
                }, 1500ms);
                break;
            default:
                break;
        }
    }

    // Decision 8: the hozen counted here open the gate at the fortieth. The core calls this for a despawn as well as a
    // kill, and the party animals walk off once it is open, so the count stops there.
    void OnUnitDeath(Unit* unit) override
    {
        if (unit->IsPlayer())
        {
            for (uint32 boss = 0; boss < ENCOUNTER_COUNT; ++boss)
                if (GetBossState(boss) == IN_PROGRESS)
                    ++pulls[boss].deaths;
            return;
        }

        uint32 const before = SavedHozenSlain(*this);
        if (HozenGateOpen(before) || !IsCountedHozen(unit->GetEntry()))
            return;

        uint32 const slain = before + 1;
        SaveHozenSlain(*this, slain);
        LOG_INFO("module.leeroy", "sb_hozen slain={} at={}", slain, NowMs());
        if (HozenGateOpen(slain))
            scheduler.Schedule(1s, [this](TaskContext)
            {
                OpenGate();
            });
    }

    bool SetBossState(uint32 type, EncounterState state) override
    {
        EncounterState const before = GetBossState(type);
        if (!InstanceScript::SetBossState(type, state))
            return false;

        Record(type, Brc::EncounterEvent(StateOf(before), StateOf(state)));

        // At a kill, an evade and a wipe alike.
        if (before == IN_PROGRESS)
            for (uint32 aura : PlayerAuras(type))
                DoRemoveAurasDueToSpellOnPlayers(aura);

        // A load sets the states before any creature stands; OnCreatureCreate and the creatures' own scripts read them.
        if (state == DONE && before != TO_BE_DECIDED)
            BossBeaten(type);

        return true;
    }

private:
    // Decision 8: no boss state changes here. After a restart Ook-Ook reads the count as he appears.
    void OpenGate()
    {
        LOG_INFO("module.leeroy", "sb_hozen_gate slain={} at={}", SavedHozenSlain(*this), NowMs());
        Tell(BySpawn(instance, SPAWN_OOK_OOK), ACTION_OOK_JUMP);
        for (uint32 spawn : PartyAnimalSpawns)
            Tell(BySpawn(instance, spawn), ACTION_ANIMAL_LEAVE);
    }

    void BossBeaten(uint32 boss)
    {
        switch (boss)
        {
            case DATA_OOK_OOK:
            {
                for (uint32 spawn : HollererSpawns)
                    if (Creature* hollerer = BySpawn(instance, spawn))
                        Retire(hollerer);

                // The two bouncers leave the exit, each with lines of his own.
                int32 bouncer = 0;
                for (auto const& [spawn, creature] : instance->GetCreatureBySpawnIdStore())
                    if (creature->GetEntry() == NPC_HOZEN_BOUNCER && creature->IsAlive())
                        Tell(creature, bouncer++);
                break;
            }
            case DATA_HOPTALLUS:
                if (Creature* bunny = BySpawn(instance, SPAWN_CARROT_BUNNY))
                    bunny->RemoveAurasDueToSpell(SPELL_CARROT_DOOR);
                break;
            case DATA_YAN_ZHU:
                Tell(BySpawn(instance, SPAWN_UNCLE_GAO), ACTION_GAO_OUTRO);
                break;
            default:
                break;
        }
    }

    // Decision 10, once a second: the keg's and Gao's starts.
    void PollStarts()
    {
        std::vector<Who> players;
        instance->DoForAllPlayers([&players](Player* player)
        {
            players.push_back(ReadWho(player));
        });

        allAliveS = AllAliveNext(allAliveS, AnyDown(players));
        PollKeg(players);
        PollWaves(players);
    }

    void PollKeg(std::span<Who const> players)
    {
        if (SavedHoptallusIntro(*this) || !StartFires(kKegRegion, players, allAliveS))
            return;

        Creature* hoptallus = BySpawn(instance, SPAWN_HOPTALLUS);
        if (!hoptallus)
            return;

        SaveHoptallusIntro(*this);
        LOG_INFO("module.leeroy", "sb_hoptallus_intro at={}", NowMs());
        Tell(hoptallus, ACTION_HOPTALLUS_INTRO);
    }

    void PollWaves(std::span<Who const> players)
    {
        if (comesInS)
            --comesInS;

        uint8 const wavesDone = SavedGaoWaves(*this);
        if (wavesDone >= kGaoWaves)
        {
            if (yanZhuComing && !comesInS)
                BringYanZhu();
            return;
        }

        uint8 alive = 0;
        for (ObjectGuid const& guid : adds)
            if (Creature* add = instance->GetCreature(guid))
                if (add->IsAlive())
                    ++alive;

        if (!adds.empty() && !alive)
        {
            WaveBeaten(wavesDone);
            return;
        }

        switch (GaoNext(wavesDone, alive, StartFires(kGaoRegion, players, allAliveS)))
        {
            case GaoStep::FightSurvivors:
                for (ObjectGuid const& guid : adds)
                    if (Creature* add = instance->GetCreature(guid))
                        if (add->IsAlive() && !add->IsEngaged() && !add->IsInEvadeMode())
                            EngageRoom(add, kGaoRegion);
                break;
            case GaoStep::Summon:
                BringWave(wavesDone);
                break;
            default:
                break;
        }
    }

    // Gao's line first, and the wave some polls later. It is asked for again then, so a death in between holds it back.
    void BringWave(uint8 number)
    {
        if (announced != number + 1)
        {
            announced = number + 1;
            comesInS = WaveComesS[number];
            LogWave(number, "start");
            Tell(BySpawn(instance, SPAWN_UNCLE_GAO), ACTION_GAO_WAVE_1 + number);
            return;
        }

        if (comesInS)
            return;

        Wave const wave = GaoWave(number);
        std::span<Position const> const spots = WaveSpots[number];
        for (std::size_t i = 0; i < wave.count && i < spots.size(); ++i)
            if (TempSummon* add = instance->SummonCreature(wave.entry, spots[i], nullptr, urand(14000, 24000)))
            {
                add->SetTempSummonType(TEMPSUMMON_CORPSE_TIMED_DESPAWN);
                add->CastSpell(add, WaveVisuals[number], true);
                adds.push_back(add->GetGUID());
                EngageRoom(add, kGaoRegion);
            }

        LogWave(number, "summon");
    }

    void WaveBeaten(uint8 number)
    {
        adds.clear();
        SaveGaoWaves(*this, number + 1);
        LogWave(number, "done");
        if (number + 1 < kGaoWaves)
            return;

        yanZhuComing = true;
        comesInS = YanZhuComesS;
    }

    // After a restart he reads the waves as he appears.
    void BringYanZhu()
    {
        yanZhuComing = false;
        Tell(BySpawn(instance, SPAWN_UNCLE_GAO), ACTION_GAO_BOSS);
        Creature* yanZhu = BySpawn(instance, SPAWN_YAN_ZHU);
        if (!yanZhu)
            return;

        Tell(yanZhu, ACTION_YAN_ZHU_APPEAR);
        for (uint32 visual : WaveVisuals)
            yanZhu->CastSpell(yanZhu, visual, true);
    }

    void LogWave(uint8 number, std::string_view event)
    {
        LOG_INFO("module.leeroy", "sb_wave wave={} event={} at={}", number + 1, event, NowMs());
    }

    // One line for each pull, wipe and kill: ids, counts and times only.
    void Record(uint32 boss, std::string_view event)
    {
        if (event.empty() || boss >= ENCOUNTER_COUNT)
            return;

        Pull& pull = pulls[boss];
        uint32 const now = NowMs();
        if (event == "engage")
            pull = Pull{ now, 0 };

        LOG_INFO("module.leeroy", "sb_encounter boss={} event={} ms={} alive={} deaths={} at={}", BossNames[boss],
            event, pull.startedMs ? now - pull.startedMs : 0, instance->GetPlayersCountExceptGMs(true), pull.deaths,
            now);
        if (event != "engage")
            pull = Pull{};
    }

    std::array<Pull, ENCOUNTER_COUNT> pulls{};
    std::vector<ObjectGuid> adds;  // the wave on the terrace; summons, which a restart loses with this list
    uint32 allAliveS = 0;
    uint8 announced = 0;           // the wave Gao has announced, from 1
    uint8 comesInS = 0;            // the polls until what he announced comes
    bool yanZhuComing = false;
    bool introTold = false;
};

void RegisterInstance()
{
    RegisterInstanceScript(instance_stormstout_brewery, MapId);
}
}

void AddSC_leeroy_stormstout_brewery()
{
    Leeroy::Sb::RegisterInstance();
    Leeroy::Sb::RegisterTrash();
    Leeroy::Sb::RegisterOokOok();
    Leeroy::Sb::RegisterHoptallus();
    Leeroy::Sb::RegisterYanZhu();
}
