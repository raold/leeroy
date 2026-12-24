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
// Modified 2026-12 for leeroy from alexkulya/pandaria_5.4.8 e6b18fd2: instance_temple_of_the_jade_serpent.cpp.
// The THANKS file above is THANKS.md of alexkulya/pandaria_5.4.8 at e6b18fd2.
// Left out: the challenge mode and its scenario. Not pandaria's: every door is DoorData (F-H), the save is the core's
// with the courtyard count and Liu's summoning (F-H), Liu comes back after a restart, Lorewalker's story is his boss
// state, a wipe clears both of its stories (I12), the instance corrupts Zao (I14), and Lorewalker's credit comes from
// the map with him as its source (F-C), and the Scroll comes back after a restart before the story (F-K) and after a
// wipe, by its spawn id once its corpse has decayed (C1).

#include "TempleOfTheJadeSerpent.h"
#include "Boss.h"
#include "Creature.h"
#include "GameObject.h"
#include "GameTime.h"
#include "InstanceMapScript.h"
#include "InstanceScript.h"
#include "Item.h"
#include "LeeroyBrcPolicy.h"
#include "LeeroyTjsPolicy.h"
#include "Log.h"
#include "Map.h"
#include "MoveSplineInit.h"
#include "Player.h"
#include "TemporarySummon.h"

#include <array>
#include <set>
#include <string_view>
#include <utility>
#include <vector>

namespace Leeroy::Tjs
{
using namespace TjsPolicy;

namespace
{
// F-H: the core ANDs a door's rows. Mari's door shuts while she fights; the two exits open once Mari and Lorewalker are
// done; the twin dragons door opens with them and shuts while Liu fights; the Sha's door opens once Liu is done and
// shuts while he fights.
DoorData const doorData[] =
{
    { GO_DOOR_WISE_MARI,          DATA_WISE_MARI,    DOOR_TYPE_ROOM    },
    { GO_DOOR_SCROLLKEEPERS_EXIT, DATA_WISE_MARI,    DOOR_TYPE_PASSAGE },
    { GO_DOOR_SCROLLKEEPERS_EXIT, DATA_LOREWALKER,   DOOR_TYPE_PASSAGE },
    { GO_DOOR_FOUNTAIN_EXIT,      DATA_WISE_MARI,    DOOR_TYPE_PASSAGE },
    { GO_DOOR_FOUNTAIN_EXIT,      DATA_LOREWALKER,   DOOR_TYPE_PASSAGE },
    { GO_DOOR_TWIN_DRAGONS,       DATA_WISE_MARI,    DOOR_TYPE_PASSAGE },
    { GO_DOOR_TWIN_DRAGONS,       DATA_LOREWALKER,   DOOR_TYPE_PASSAGE },
    { GO_DOOR_TWIN_DRAGONS,       DATA_LIU,          DOOR_TYPE_ROOM    },
    { GO_DOOR_SHA_OF_DOUBT,       DATA_LIU,          DOOR_TYPE_PASSAGE },
    { GO_DOOR_SHA_OF_DOUBT,       DATA_SHA_OF_DOUBT, DOOR_TYPE_ROOM    },
    { 0,                          0,                 DOOR_TYPE_ROOM    }
};

constexpr std::array<std::string_view, ENCOUNTER_COUNT> BossNames = { "mari", "lorewalker", "liu", "sha" };

// pandaria summoned Liu 5 yd above her floor (185.070); she stands on it here, at its collision height 180.069.
Position const LiuSpawnPosition = { 929.787f, -2561.016f, 180.07f, 1.181f };

Position const SunsSummonPosition[5] =
{
    { 830.067f, -2466.660f, 179.240f, 0.0f },
    { 836.632f, -2467.159f, 178.139f, 0.0f },
    { 839.659f, -2469.159f, 182.496f, 0.0f },
    { 845.263f, -2469.179f, 178.209f, 0.0f },
    { 850.361f, -2474.320f, 178.196f, 0.0f }
};

Position const TriggerSunsSummonPosition[5] =
{
    { 830.067f, -2466.660f, 176.320f, 0.0f },
    { 836.632f, -2467.159f, 176.320f, 0.0f },
    { 839.659f, -2469.159f, 176.320f, 0.0f },
    { 845.263f, -2469.179f, 176.320f, 0.0f },
    { 850.361f, -2474.320f, 176.320f, 0.0f }
};

Position const ZaoSummonPosition = { 846.877f, -2449.110f, 175.044f, 4.450f };

// The trial's two foes, each where pandaria puts its entry (its names for the two are swapped).
std::pair<uint32, Position> const TrialSummons[2] =
{
    { NPC_PERIL,  { 847.530f, -2469.184f, 174.960f, 1.525f } },
    { NPC_STRIFE, { 836.906f, -2465.859f, 174.960f, 1.014f } }
};

constexpr float MinionWalk = 18.0f;
constexpr float MinionSpeed = 9.0f;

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
}

struct instance_temple_of_the_jade_serpent : public JadeInstance
{
    using InstanceScript::SetPersistentDataCount; // for DeclareSave

    explicit instance_temple_of_the_jade_serpent(Map* map) : JadeInstance(map)
    {
        SetHeaders(SaveHeader);
        SetBossNumber(ENCOUNTER_COUNT);
        DeclareSave(*this);
        LoadDoorData(doorData);
    }

    void Load(char const* data) override
    {
        InstanceScript::Load(data);

        // F-H 3: Liu is a summon, which a restart loses. Summoned at the first update, once the map is fully up.
        if (ResummonLiu(SavedLiuSummoned(*this), GetBossState(DATA_LIU) == DONE))
            scheduler.Schedule(1s, [this](TaskContext)
            {
                SummonLiu();
            });
    }

    void OnCreatureCreate(Creature* creature) override
    {
        InstanceScript::OnCreatureCreate(creature);

        switch (creature->GetEntry())
        {
            case NPC_WISE_MARI:
                wiseMariGUID = creature->GetGUID();
                break;
            case NPC_YU_LON:
                yuLonGUID = creature->GetGUID();
                break;
            case NPC_STRIFE:
                strifeGUID = creature->GetGUID();
                break;
            case NPC_PERIL:
                perilGUID = creature->GetGUID();
                break;
            case NPC_HAUNTING_SHA:
                shaSummoned.push_back(creature->GetGUID());
                break;
            case NPC_ZAO_SUN_TRIGGER:
                creature->SetFaction(FACTION_MONSTER);
                creature->SetDisplayId(11686);
                creature->SetReactState(REACT_PASSIVE);
                sunTriggers.push_back(creature->GetGUID());
                break;
            case NPC_ZAO_SUN:
                // pandaria also wrote NOT_SELECTABLE into the npc flags here, which meant nothing (N-M3).
                suns.push_back(creature->GetGUID());
                break;
            case NPC_ZAO_SUNSEEKER:
                zaoGUID = creature->GetGUID();
                break;
            case NPC_OSONG:
                osongGUID = creature->GetGUID();
                creature->CastSpell(creature, SPELL_SHA_CORRUPTION, false);
                break;
            case NPC_LOREWALKER_STONESTEP:
                lorewalkerGUID = creature->GetGUID();
                // F-L: BossAI settles a boss's state at its spawn; he has none, and the core swallows the first
                // change of a state still TO_BE_DECIDED (a fresh instance), which would lose the story's start.
                if (GetBossState(DATA_LOREWALKER) == TO_BE_DECIDED)
                    SetBossState(DATA_LOREWALKER, NOT_STARTED);
                creature->CastSpell(creature, SPELL_ROOT_SELF, true);
                break;
            case NPC_SCROLL:
                scrollGUID = creature->GetGUID();
                scrollSpawnId = creature->GetSpawnId();
                scrollBackPending = false;
                // F-K: only its death starts the story, and a restart brings it back dead with its 2 h respawn.
                if (ScrollComesBack(creature->isDead(), GetBossState(DATA_LOREWALKER)))
                    scheduler.Schedule(1s, [this](TaskContext)
                    {
                        Creature* scroll = instance->GetCreature(scrollGUID);
                        if (ScrollComesBack(!scroll || scroll->isDead(), GetBossState(DATA_LOREWALKER)))
                            BringBackScroll(scroll);
                    });
                break;
            case NPC_WISE_DRAGON:
            case NPC_WELL:
            case NPC_STRIF:
            case NPC_HEROINE:
            case NPC_MOON:
            case NPC_GOLDEN_BEETLE:
            case NPC_CRYBABY_HOZEN:
            case NPC_THE_NODDING_TIGER:
                Corrupt(creature, SPELL_SHA_CORRUPTION, 0);
                break;
            case NPC_HAUNTING_SHA_3:
                Corrupt(creature, SPELL_SHA_CORRUPTION, SPELL_HAUNTING_GAZE);
                break;
            case NPC_THE_SONGBIRD_QUEEN:
                Corrupt(creature, SPELL_SHA_CORRUPTION, SPELL_SINGING_SONGBIRD);
                break;
            case NPC_TALKING_FISH:
                Corrupt(creature, SPELL_SHA_CORRUPTION, SPELL_WATER_BUBBLE);
                break;
            case NPC_JIANG:
                Corrupt(creature, SPELL_SHA_CORRUPTION_2, SPELL_JUGGLER_JIANG);
                break;
            case NPC_XIANG:
                Corrupt(creature, SPELL_SHA_CORRUPTION_2, SPELL_JUGGLER_XIANG);
                break;
            case NPC_SWIRLING_SUNFIRE:
                creature->SetDisplayId(11686);
                creature->SetReactState(REACT_PASSIVE);
                sunfires.push_back(creature->GetGUID());
                break;
            case NPC_JADE_FIRE:
                creature->SetFaction(FACTION_MONSTER);
                creature->SetDisplayId(11686);
                creature->SetReactState(REACT_PASSIVE);
                creature->CastSpell(creature, SPELL_JADE_FIRE_PERIODIC, true);
                creature->DespawnOrUnsummon(5s);
                break;
            case NPC_LIU_FLAMEHEART:
                liuGUID = creature->GetGUID();
                break;
            case NPC_SERPENT_WARRIOR:
                warriors.push_back(creature->GetGUID());
                // Back after a restart or its respawn, while Liu may be there: out of her reach at once, then off.
                if (SavedLiuSummoned(*this))
                {
                    creature->SetImmuneToNPC(true);
                    scheduler.Schedule(1s, [this](TaskContext)
                    {
                        SendWarriorsOff();
                    });
                }
                break;
            case NPC_SHA_OF_DOUBT:
                shaGUID = creature->GetGUID();
                break;
            case NPC_FIGMENT_OF_DOUBT:
                MirrorFigment(creature);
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
                    ++pulls[boss].deaths;
            return;
        }

        if (!unit->ToCreature())
            return;

        switch (unit->GetEntry())
        {
            case NPC_ZAO_SUN:
                // Extract Sha may be cast while dead; it summons the sun's Haunting Sha where the sun fell.
                unit->CastSpell(unit->GetPositionX(), unit->GetPositionY(), unit->GetPositionZ(), SPELL_EXTRACT_SHA,
                    true);
                break;
            case NPC_SCROLL:
                BeginLorewalker(unit);
                break;
            case NPC_MINION_OF_DOUBT:
            case NPC_LESSER_SHA:
                if (!SavedLiuSummoned(*this))
                {
                    uint32 const kills = SavedCourtyardKills(*this) + 1;
                    SaveCourtyardKills(*this, kills);
                    if (LiuDue(kills))
                    {
                        SaveLiuSummoned(*this);
                        SummonLiu();
                    }
                }
                break;
            default:
                break;
        }
    }

    bool SetBossState(uint32 type, EncounterState state) override
    {
        Brc::State const from = StateOf(GetBossState(type));
        if (!InstanceScript::SetBossState(type, state))
            return false;

        Record(type, Brc::EncounterEvent(from, StateOf(state)));

        // A boss can win or be beaten with a mechanic in flight: nobody keeps its auras afterwards. The bosses strip
        // them at their beaten blow already; this also covers a wipe.
        if (from == Brc::State::InProgress)
            for (uint32 aura : PlayerAuras(type))
                DoRemoveAurasDueToSpellOnPlayers(aura);

        switch (type)
        {
            case DATA_WISE_MARI:
                if (state == IN_PROGRESS)
                {
                    washTicks = 0;
                    watersTicks = 0;
                    hydroVolleys = 0;
                    hydroPhase = static_cast<uint32>(HydroPhase::Bottom);
                }
                break;
            case DATA_LOREWALKER:
                if (state == DONE)
                {
                    if (Creature* osong = instance->GetCreature(osongGUID))
                        osong->DespawnOrUnsummon(1500ms);

                    DoCastSpellOnPlayers(SPELL_LOREWALKER_ALACRITY);

                    // F-C: he never dies, so this is the encounter's only credit; without a source the core logs it
                    // but never marks the encounter done.
                    if (Creature* lorewalker = instance->GetCreature(lorewalkerGUID))
                    {
                        lorewalker->SetReactState(REACT_PASSIVE);
                        if (lorewalker->IsAIEnabled)
                            lorewalker->AI()->DoAction(ACTION_LOREWALKER_DONE);
                        instance->UpdateEncounterState(ENCOUNTER_CREDIT_KILL_CREATURE, NPC_LOREWALKER_STONESTEP,
                            lorewalker);
                    }
                    else
                        LOG_ERROR("module.leeroy", "tjs_credit_lost boss=lorewalker entry={}",
                            static_cast<uint32>(NPC_LOREWALKER_STONESTEP));
                }
                break;
            case DATA_LIU:
                if (state == DONE)
                    LiuDone();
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
            case DATA_LOREWALKER_FORCED_VARIANT:
                forcedVariant = data;
                break;
            case DATA_SUN:
                if (data == DONE)
                    RaiseSuns();
                break;
            case DATA_SUN_STATE:
                if (GetBossState(DATA_LOREWALKER) == IN_PROGRESS)
                    ShaDefeated();
                break;
            case DATA_ZAO:
                if (data == DONE)
                    LorewalkerBeaten();
                break;
            case DATA_TRIAL:
                if (data == DONE && GetBossState(DATA_LOREWALKER) == IN_PROGRESS && ++trialDefeated == 2)
                    LorewalkerBeaten();
                break;
            case DATA_LOREWALKER_WIPE:
                if (GetBossState(DATA_LOREWALKER) == IN_PROGRESS)
                    ResetLorewalker();
                break;
            case DATA_WASH_TICKS:
                washTicks += data;
                break;
            case DATA_WATERS_TICKS:
                watersTicks += data;
                break;
            case DATA_HYDRO_VOLLEYS:
                hydroVolleys += data;
                break;
            case DATA_HYDRO_PHASE:
                hydroPhase = data;
                break;
            default:
                break;
        }
    }

    uint32 GetData(uint32 type) const override
    {
        switch (type)
        {
            case DATA_LOREWALKER_FORCED_VARIANT:
                return forcedVariant;
            case DATA_LOREWALKER_VARIANT:
                return toldVariant;
            case DATA_TRIAL:
                return trialDefeated;
            case DATA_SUN_STATE:
                return sunsDefeated;
            case DATA_WASH_TICKS:
                return washTicks;
            case DATA_WATERS_TICKS:
                return watersTicks;
            case DATA_HYDRO_VOLLEYS:
                return hydroVolleys;
            case DATA_HYDRO_PHASE:
                return hydroPhase;
            case DATA_COURTYARD_KILLS:
                return SavedCourtyardKills(*this);
            case DATA_SCROLL_BACKS:
                return scrollBacks;
            case DATA_SCROLL_BACK_PATH:
                return static_cast<uint32>(scrollBackPath);
            default:
                return 0;
        }
    }

    ObjectGuid GetGuidData(uint32 type) const override
    {
        switch (type)
        {
            case DATA_WISE_MARI:
                return wiseMariGUID;
            case DATA_LOREWALKER:
                return lorewalkerGUID;
            case DATA_LIU:
                return liuGUID;
            case DATA_SHA_OF_DOUBT:
                return shaGUID;
            case DATA_ZAO_GUID:
                return zaoGUID;
            case DATA_YU_LON_GUID:
                return yuLonGUID;
            default:
                return ObjectGuid::Empty;
        }
    }

    // One line for a pull, a wipe, a kill and the fights' own moments, for their tuning: ids, counts and times only.
    void Note(uint32 boss, std::string_view event, std::string_view reason) override
    {
        if (event.empty() || boss >= ENCOUNTER_COUNT)
            return;

        Pull const& pull = pulls[boss];
        uint32 const now = uint32(GameTime::GetGameTimeMS().count());
        uint32 const ms = pull.startedMs ? now - pull.startedMs : 0;
        LOG_INFO("module.leeroy", "{}", TjsPolicy::EncounterLine(BossNames[boss], event, ms,
            instance->GetPlayersCountExceptGMs(true), pull.deaths, reason));
    }

    void Engaged(uint32 boss, Unit const* who) override
    {
        if (boss >= ENCOUNTER_COUNT || !who)
            return;

        LOG_INFO("module.leeroy", "{}", TjsPolicy::EngagedLine(BossNames[boss], who->IsPlayer(),
            who->GetCharmerOrOwnerPlayerOrPlayerItself() != nullptr, who->GetEntry()));
    }

private:
    struct Pull
    {
        uint32 startedMs = 0;
        uint32 deaths = 0;
    };

    void Record(uint32 boss, std::string_view event)
    {
        if (event.empty() || boss >= ENCOUNTER_COUNT)
            return;

        if (event == "engage")
            pulls[boss] = Pull{ uint32(GameTime::GetGameTimeMS().count()), 0 };

        Note(boss, event, {});
        if (event != "engage")
            pulls[boss] = Pull{};
    }

    void SummonLiu()
    {
        if (instance->GetCreature(liuGUID))
            return;

        // Before her: they would hold each other in a fight that no wipe ends.
        SendWarriorsOff();
        instance->SummonCreature(NPC_LIU_FLAMEHEART, LiuSpawnPosition);
    }

    // Each warrior's own evade, which it takes once and only alive.
    void SendWarriorsOff()
    {
        for (ObjectGuid const& guid : warriors)
            if (Creature* warrior = instance->GetCreature(guid))
                if (warrior->IsAIEnabled)
                    warrior->AI()->EnterEvadeMode();
    }

    void Corrupt(Creature* creature, uint32 corruption, uint32 show)
    {
        creature->CastSpell(creature, corruption, false);
        if (show)
            creature->CastSpell(creature, show, false);
        corruptedCreatures.push_back(creature->GetGUID());
        if (ObjectGuid::LowType const spawnId = creature->GetSpawnId())
            corruptedSpawns.insert(spawnId);
    }

    // A figment wears its member's looks and weapons.
    void MirrorFigment(Creature* figment)
    {
        TempSummon* summon = figment->ToTempSummon();
        Unit* summoner = summon ? summon->GetSummonerUnit() : nullptr;
        if (!summoner)
            return;

        figment->CastSpell(figment, SPELL_FIGMENT_OF_DOUBT, false);
        figment->SetDisplayId(summoner->GetDisplayId());
        figment->SetUnitFlag2(UNIT_FLAG2_MIRROR_IMAGE);
        summoner->CastSpell(figment, SPELL_COPY_WEAPON, false);
        summoner->CastSpell(figment, SPELL_COPY_WEAPON_2, false);

        uint8 const slots[3] = { EQUIPMENT_SLOT_MAINHAND, EQUIPMENT_SLOT_OFFHAND, EQUIPMENT_SLOT_RANGED };
        for (uint8 i = 0; i < 3; ++i)
        {
            if (Player* player = summoner->ToPlayer())
            {
                if (Item* item = player->GetItemByPos(INVENTORY_SLOT_BAG_0, slots[i]))
                    figment->SetVirtualItem(i, item->GetEntry());
            }
            else
                figment->SetVirtualItem(i, summoner->GetUInt32Value(UNIT_VIRTUAL_ITEM_SLOT_ID + i));
        }
    }

    // C1: the Scroll comes back whether or not its dead object still exists. In compatibility mode its corpse stays an
    // object and Respawn() is the only way back. Under dynamic respawn (this realm: Respawn.ForceCompatibilityMode = 0,
    // TJS's spawns in the default group) the corpse's decay, about 150 s after the death, destroys the object, and the
    // map brings the spawn back by its id within 5 s; its creation then sets scrollGUID again. A living one stays.
    void BringBackScroll(Creature* scroll)
    {
        if (!scroll)
        {
            if (scrollSpawnId)
            {
                instance->ForceCreatureRespawn(scrollSpawnId);
                LogScrollBack(TjsPolicy::ScrollBack::SpawnId);
            }
        }
        else if (scroll->isDead())
        {
            scroll->Respawn();
            LogScrollBack(TjsPolicy::ScrollBack::Object);
        }
    }

    // N2: each return is logged once. One by the spawn id stays pending until the Scroll's creation, so a second reset
    // before the map brings it back respawns it again but logs nothing more.
    void LogScrollBack(TjsPolicy::ScrollBack path)
    {
        if (scrollBackPending)
            return;
        scrollBackPending = path == TjsPolicy::ScrollBack::SpawnId;
        ++scrollBacks;
        scrollBackPath = path;
        LOG_INFO("module.leeroy", "{}", TjsPolicy::ScrollBackLine(path));
    }

    // The Scroll's death: Lorewalker tells one of his two stories, and the library's corrupted creatures give up their
    // sha to it.
    void BeginLorewalker(Unit* scroll)
    {
        if (GetBossState(DATA_LOREWALKER) != NOT_STARTED)
            return;

        Variant const variant = PickVariant(urand(0, 1), forcedVariant);
        toldVariant = ToldVariant(variant);
        SetBossState(DATA_LOREWALKER, IN_PROGRESS);

        if (Creature* lorewalker = instance->GetCreature(lorewalkerGUID))
            if (lorewalker->IsAIEnabled)
                lorewalker->AI()->DoAction(variant == Variant::Suns ? ACTION_LOREWALKER_SUNS : ACTION_LOREWALKER_TRIAL);

        // For good: their spawn rows would bring them back after 2 h, three Haunting Shas among them. The bots kill
        // them before the Scroll, so most are dead by now, some without a corpse.
        KeepAway(*instance, corruptedSpawns, GameTime::GetGameTime().count(), YEAR);

        for (ObjectGuid const& guid : corruptedCreatures)
        {
            if (Creature* creature = instance->GetCreature(guid))
            {
                // pandaria's AddAura: Draw Sha's area target has no conditions, so a cast would reach every unit near.
                creature->AddAura(SPELL_DRAW_SHA, creature);
                creature->CastSpell(scroll, SPELL_DRAW_SHA_2, false);
                creature->DespawnOrUnsummon(2s, Seconds(YEAR));
            }
        }
        corruptedCreatures.clear();

        if (variant == Variant::Suns)
        {
            for (Position const& at : SunsSummonPosition)
                instance->SummonCreature(NPC_ZAO_SUN, at);
            for (Position const& at : TriggerSunsSummonPosition)
                instance->SummonCreature(NPC_ZAO_SUN_TRIGGER, at);
            instance->SummonCreature(NPC_ZAO_SUNSEEKER, ZaoSummonPosition);

            for (ObjectGuid const& guid : sunfires)
                if (Creature* creature = instance->GetCreature(guid))
                    creature->CastSpell(creature, SPELL_BLUSTERING_VORTEX, false);
        }
        else
        {
            for (auto const& [entry, at] : TrialSummons)
                if (Creature* foe = instance->SummonCreature(entry, at))
                    foe->SetReactState(REACT_PASSIVE);
        }
    }

    // Lorewalker has told the suns' story: they rise and can be fought.
    void RaiseSuns()
    {
        sunsDefeated = 0;

        for (ObjectGuid const& guid : suns)
        {
            if (Creature* sun = instance->GetCreature(guid))
            {
                SendEncounterUnit(ENCOUNTER_FRAME_ENGAGE, sun);
                if (sun->IsAIEnabled)
                    sun->AI()->DoAction(ACTION_SUN_FIGHT);
            }
        }

        for (ObjectGuid const& guid : sunTriggers)
            if (Creature* trigger = instance->GetCreature(guid))
                trigger->CastSpell(trigger, SPELL_SUNFIRE_EXPLOSION, false);
    }

    // A Haunting Sha is dead. At the fifth, Zao turns: the instance corrupts him (I14), and the Shas come back to fly
    // to him, for the show.
    void ShaDefeated()
    {
        ++sunsDefeated;
        if (!ZaoCorruptsAt(sunsDefeated))
            return;

        CorruptZao();

        for (ObjectGuid const& guid : suns)
            if (Creature* sun = instance->GetCreature(guid))
                SendEncounterUnit(ENCOUNTER_FRAME_DISENGAGE, sun);

        for (ObjectGuid const& guid : shaSummoned)
        {
            if (Creature* sha = instance->GetCreature(guid))
            {
                sha->Respawn(true);
                sha->SetUnitFlag(UNIT_FLAG_NOT_SELECTABLE);
                if (sha->IsAIEnabled)
                    sha->AI()->DoAction(ACTION_HAUNTING_SHA_FLY);
            }
        }

        for (ObjectGuid const& guid : sunfires)
            if (Creature* creature = instance->GetCreature(guid))
                creature->RemoveAurasDueToSpell(SPELL_BLUSTERING_VORTEX);
    }

    // I14: pandaria corrupted Zao when a Haunting Sha's blow landed, which a NOT_SELECTABLE Zao never takes here.
    void CorruptZao()
    {
        Creature* zao = instance->GetCreature(zaoGUID);
        if (!zao || !zao->IsAlive())
            return;

        zao->SetFaction(FACTION_MONSTER);
        zao->RemoveUnitFlag(UNIT_FLAG_NOT_SELECTABLE);
        zao->CastSpell(zao, SPELL_SHA_CORRUPTION_2, false);
        SendEncounterUnit(ENCOUNTER_FRAME_ENGAGE, zao);
        if (zao->IsAIEnabled)
        {
            zao->AI()->DoAction(ACTION_ZAO_CORRUPTED);
            zao->AI()->DoAction(ACTION_ZAO_COMBAT);
        }
    }

    // Zao's death or the second trial foe's: the beaten blow, then the encounter is done.
    void LorewalkerBeaten()
    {
        if (GetBossState(DATA_LOREWALKER) != IN_PROGRESS)
            return;

        Note(DATA_LOREWALKER, "beaten", {});
        SetBossState(DATA_LOREWALKER, DONE);
    }

    // A wipe in either story takes back everything both put out, and both counts start again (I12).
    void ResetLorewalker()
    {
        if (Creature* lorewalker = instance->GetCreature(lorewalkerGUID))
        {
            lorewalker->RemoveAurasDueToSpell(SPELL_MEDITATION);
            if (lorewalker->IsAIEnabled)
                lorewalker->AI()->Reset();
        }

        for (ObjectGuid* guid : { &perilGUID, &strifeGUID, &zaoGUID })
        {
            if (Creature* creature = instance->GetCreature(*guid))
            {
                SendEncounterUnit(ENCOUNTER_FRAME_DISENGAGE, creature);
                creature->DespawnOrUnsummon();
            }
            guid->Clear();
        }

        if (Creature* osong = instance->GetCreature(osongGUID))
            osong->DespawnOrUnsummon(1500ms);

        BringBackScroll(instance->GetCreature(scrollGUID));

        for (ObjectGuid const& guid : suns)
        {
            if (Creature* sun = instance->GetCreature(guid))
            {
                SendEncounterUnit(ENCOUNTER_FRAME_DISENGAGE, sun);
                sun->DespawnOrUnsummon();
            }
        }
        suns.clear();

        for (ObjectGuid const& guid : sunTriggers)
            if (Creature* trigger = instance->GetCreature(guid))
                trigger->DespawnOrUnsummon();
        sunTriggers.clear();

        for (ObjectGuid const& guid : shaSummoned)
            if (Creature* sha = instance->GetCreature(guid))
                sha->DespawnOrUnsummon();
        shaSummoned.clear();

        for (ObjectGuid const& guid : sunfires)
            if (Creature* creature = instance->GetCreature(guid))
                creature->RemoveAurasDueToSpell(SPELL_BLUSTERING_VORTEX);

        trialDefeated = 0;
        sunsDefeated = 0;
        SetBossState(DATA_LOREWALKER, NOT_STARTED);
    }

    // Liu is beaten: she is herself again, the Minions of Doubt come out toward the Sha's door, and the Sha can be
    // fought. The door is DoorData. pandaria also freed a scroll (221413) and removed 213183 at the Sha's death; both
    // are dropped from our data.
    void LiuDone()
    {
        if (Creature* liu = instance->GetCreature(liuGUID))
        {
            liu->RemoveAurasDueToSpell(SPELL_JADE_ESSENCE);
            liu->CastSpell(liu, SPELL_TRANSFORM_VISUAL, false);
            liu->RemoveAurasDueToSpell(SPELL_POSSESSED_BY_SHA);
            liu->RemoveUnitFlag(UNIT_FLAG_NOT_SELECTABLE);
        }

        for (Position const& at : ShaSummonPosition)
        {
            if (Creature* minion = instance->SummonCreature(NPC_MINION_OF_DOUBT, at))
            {
                auto const [x, y] = Ahead(minion->GetPositionX(), minion->GetPositionY(), minion->GetOrientation(),
                    MinionWalk);
                Movement::MoveSplineInit init(minion);
                init.MoveTo(x, y, minion->GetPositionZ());
                init.SetVelocity(MinionSpeed);
                init.Launch();
            }
        }

        if (Creature* sha = instance->GetCreature(shaGUID))
            sha->RemoveUnitFlag(UNIT_FLAG_NON_ATTACKABLE | UNIT_FLAG_NOT_SELECTABLE);
    }

    ObjectGuid wiseMariGUID;
    ObjectGuid lorewalkerGUID;
    ObjectGuid zaoGUID;
    ObjectGuid osongGUID;
    ObjectGuid scrollGUID;
    ObjectGuid::LowType scrollSpawnId = 0;
    // N2: the Scroll's returns logged, the last one's path, and a spawn-id return the map has not brought back yet.
    uint32 scrollBacks = 0;
    TjsPolicy::ScrollBack scrollBackPath = TjsPolicy::ScrollBack::None;
    bool scrollBackPending = false;
    ObjectGuid perilGUID;
    ObjectGuid strifeGUID;
    ObjectGuid liuGUID;
    ObjectGuid yuLonGUID;
    ObjectGuid shaGUID;
    std::vector<ObjectGuid> corruptedCreatures;
    std::set<ObjectGuid::LowType> corruptedSpawns; // the same creatures' spawn ids: a decayed corpse leaves no object
    std::vector<ObjectGuid> sunfires;
    std::vector<ObjectGuid> suns;
    std::vector<ObjectGuid> sunTriggers;
    std::vector<ObjectGuid> shaSummoned;
    std::vector<ObjectGuid> warriors;
    uint32 forcedVariant = 0;
    // M6: the story told last (TjsPolicy::ToldVariant), kept through a wipe; 0 before the first.
    uint32 toldVariant = 0;
    uint32 sunsDefeated = 0;
    uint32 trialDefeated = 0;
    uint32 washTicks = 0;
    uint32 watersTicks = 0;
    uint32 hydroVolleys = 0;
    uint32 hydroPhase = static_cast<uint32>(HydroPhase::Bottom);
    std::array<Pull, ENCOUNTER_COUNT> pulls{};
};

void RegisterInstance()
{
    RegisterInstanceScript(instance_temple_of_the_jade_serpent, MapId);
}
}

void AddSC_leeroy_temple_of_the_jade_serpent()
{
    Leeroy::Tjs::RegisterInstance();
    Leeroy::Tjs::RegisterTrash();
    Leeroy::Tjs::RegisterWiseMari();
    Leeroy::Tjs::RegisterLorewalker();
    Leeroy::Tjs::RegisterLiu();
    Leeroy::Tjs::RegisterShaOfDoubt();
}
