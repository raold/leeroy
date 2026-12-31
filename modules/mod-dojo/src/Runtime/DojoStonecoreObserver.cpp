// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#include "DojoStonecoreObserver.h"

#if DOJO_TRAINING_BUILD
#if defined(DOJO_OFFLINE_ACCEPTANCE) && DOJO_OFFLINE_ACCEPTANCE
// The Stonecore gate's observer: every map 725 instance gets the lines the judge (dojo/leeroy_dojo/realm/stonecore.py)
// reads, as the TJS observer does for map 960 (DojoTjsObserver.cpp). Its first player entering opens its run; its last
// player leaving closes it with the mech line. Every 200 ms it samples what the instance shows (the intro progress,
// the intro bosses becoming attackable, C1's 14 in the world, each member's hazards, the summons alive, Azil's
// landing); the hooks below feed the boss states, the intro triggers, the casts, hits, deaths, wall changes, credits
// and kill XP.
// It reads the world and changes nothing in it. Its readings are task9-prereg.md section 8, items 9 and 10.
#include "DojoStonecoreRun.h"
#include "Stonecore.h"
#include "ALEScript.h"
#include "AllCreatureScript.h"
#include "AllGameObjectScript.h"
#include "AllMapScript.h"
#include "AllSpellScript.h"
#include "Creature.h"
#include "CreatureGroups.h"
#include "Engine.h"
#include "GameObject.h"
#include "GameTime.h"
#include "GlobalScript.h"
#include "InstanceScript.h"
#include "Log.h"
#include "Map.h"
#include "ObjectMgr.h"
#include "Player.h"
#include "PlayerScript.h"
#include "PlayerbotAI.h"
#include "Playerbots.h"
#include "Spell.h"
#include "SpellHistory.h"
#include "SpellInfo.h"
#include "SpellMgr.h"
#include "UnitScript.h"
#include "World.h"

#include <algorithm>
#include <array>
#include <cmath>
#include <list>
#include <map>
#include <mutex>
#include <optional>
#include <set>
#include <string>
#include <vector>

namespace
{
// Using-declarations, not the namespace: a Lib name then hides a core global of the same name instead of clashing.
using Dojo::Dungeon::OthersRemain;
using Dojo::Dungeon::Present;
using Dojo::Stonecore::BossCount;
using Dojo::Stonecore::CreatureDeath;
using Dojo::Stonecore::Hazard;
using Dojo::Stonecore::Hit;
using Dojo::Stonecore::InHazard;
using Dojo::Stonecore::Intro;
using Dojo::Stonecore::MemberSample;
using Dojo::Stonecore::Role;
using Dojo::Stonecore::Run;
namespace S = Dojo::Stonecore;
namespace L = Leeroy::Stonecore;

static_assert(L::MapId == 725);
static_assert(uint32(L::BOSS_CORBORUS) == S::CorborusEntry && uint32(L::BOSS_SLABHIDE) == S::SlabhideEntry);
static_assert(uint32(L::BOSS_OZRUK) == S::OzrukEntry && uint32(L::BOSS_HIGH_PRIESTESS_AZIL) == S::AzilEntry);
static_assert(uint32(L::NPC_TRASHING_CHARGE) == S::ChargeStalker && uint32(L::NPC_LAVA_FISSURE) == S::LavaFissure);
static_assert(uint32(L::NPC_STALACTITE_TRIGGER) == S::StalactiteTrigger);
static_assert(uint32(L::NPC_DEVOUT_FOLLOWER) == S::DevoutFollower && uint32(L::NPC_SEISMIC_SHARD) == S::SeismicShard);
static_assert(uint32(L::ENCOUNTER_COUNT) == S::BossCount);

// Each hazard's spell, the one whose radius it takes (plus 1 yd), and the radius when SpellInfo has none.
constexpr uint32 ChargeSpell = 81828, FissureSpell = 80800, ShadeSpell = 80647;
constexpr float ChargeFallback = 40.0f, FissureFallback = 5.0f, ShadeFallback = 4.0f, WellFallback = 10.0f;
constexpr float ShardFallback = 5.0f, SlamFallback = 4.0f;
constexpr float Margin = 1.0f;
constexpr float ChargeArc = float(M_PI) / 6.0f;    // 30 degrees, 15 either side of the stalker's facing
constexpr float DeadbandArc = float(M_PI) / 3.0f;  // 30 degrees either side of Ozruk's facing
constexpr float SlamAheadMin = 4.0f;
constexpr float MovedYd = 0.5f;
constexpr uint32 GripSpell = 79351;

// The summons the run's C5 counts, as Run::Summons names them.
constexpr std::array<uint32, 8> CountedSummons = { S::RockBorer, S::ChargeStalker, S::LavaFissure,
                                                   S::StalactiteTrigger, 43357, S::DevoutFollower, S::GravityWell,
                                                   S::SeismicShard };
// The spells a hit is read for (the judge's HIT_SPELLS).
constexpr std::array<uint32, 8> HitSpells = { 81828, 80800, 80807, 78807, S::GroundSlam, S::ShardDamage, S::WellDamage,
                                              79358 };

// What the samples read that no instance data names, by instance from its creation to its unloading.
struct Tracked
{
    std::set<ObjectGuid> hazards;              // the stalkers, fissures, stalactite triggers, wells and shards
    std::set<ObjectGuid> summons;              // the TempSummons C5 counts
    std::map<ObjectGuid, Position> shardDst;   // each shard's missile destination, from its cast
    std::optional<ObjectGuid> slamCaster;      // Ozruk while Ground Slam is cast
    uint64 slamId = 0;                         // each Ground Slam cast's own id
    bool azilFlying = false;
    std::map<uint64, Position> lastPos;        // each member's position at the last sample
    std::map<uint64, std::string> lastMove;    // each member's last action at a sample it moved in
    std::array<uint8_t, BossCount> states{};   // the last states and present set read, for an unloading's close
    std::set<uint32> present;
    uint32 sinceSample = 0;
};

// Map threads and the world thread both reach the runs.
std::recursive_mutex observer;
std::map<uint32, Run> runs;         // the open runs, by instance
std::map<uint32, Tracked> tracked;  // by instance

uint64 Now() { return uint64(GameTime::GetGameTimeMS().count()); }

bool Sc(Map const* map) { return map && map->GetId() == L::MapId && map->GetInstanceId() != 0; }

Run* RunOf(Map const* map)
{
    if (!Sc(map))
        return nullptr;
    auto const it = runs.find(map->GetInstanceId());
    return it == runs.end() ? nullptr : &it->second;
}

void Write(std::vector<std::string> const& lines)
{
    for (std::string const& line : lines)
        LOG_INFO("module.dojo", "{}", line);
}

// Not a Write overload: a braced line would then convert to either.
void WriteIf(std::optional<std::string> const& line)
{
    if (line)
        LOG_INFO("module.dojo", "{}", *line);
}

InstanceScript* ScriptOf(Map* map)
{
    InstanceMap* instanceMap = map ? map->ToInstanceMap() : nullptr;
    return instanceMap ? instanceMap->GetInstanceScript() : nullptr;
}

Role RoleOf(Player* player)
{
    return PlayerbotAI::IsTank(player) ? Role::Tank : PlayerbotAI::IsHeal(player) ? Role::Healer : Role::Dps;
}

std::array<uint8_t, BossCount> States(InstanceScript* script)
{
    std::array<uint8_t, BossCount> states{};
    for (uint32 i = 0; i < BossCount; ++i)
        states[i] = uint8(script ? script->GetBossState(i) : TO_BE_DECIDED);
    return states;
}

uint32 Members(Map* map)
{
    uint32 members = 0;
    map->DoForAllPlayers([&](Player* player) {
        if (!player->IsGameMaster())
            ++members;
    });
    return members;
}

// The players alive in the instance, by guid, at Azil's evade: the run tells who of them has not died since her engage.
std::vector<uint64_t> Living(Map* map)
{
    std::vector<uint64_t> living;
    map->DoForAllPlayers([&](Player* player) {
        if (!player->IsGameMaster() && player->IsInWorld() && player->IsAlive())
            living.push_back(player->GetGUID().GetRawValue());
    });
    return living;
}

// A party unit: a player, or a unit a player owns or charms.
bool Party(Unit* unit) { return unit && unit->GetCharmerOrOwnerPlayerOrPlayerItself(); }

bool HitSpell(uint32 spell) { return std::find(HitSpells.begin(), HitSpells.end(), spell) != HitSpells.end(); }

bool Counted(uint32 entry)
{
    return std::find(CountedSummons.begin(), CountedSummons.end(), entry) != CountedSummons.end();
}

bool HazardEntry(uint32 entry)
{
    return entry == S::ChargeStalker || entry == S::LavaFissure || entry == S::StalactiteTrigger ||
           entry == S::GravityWell || entry == S::SeismicShard;
}

// A spell's largest effect radius from SpellInfo, without the margin.
float RadiusOf(uint32 spell, float fallback)
{
    float radius = 0.0f;
    if (SpellInfo const* info = sSpellMgr->GetSpellInfo(spell))
        for (SpellEffectInfo const& effect : info->GetEffects())
            if (effect.HasRadius())
                radius = std::max(radius, effect.CalcRadius());
    return radius > 0.0f ? radius : fallback;
}

bool InPack(Creature const* creature)
{
    CreatureGroup const* formation = creature->GetFormation();
    return creature->GetEntry() == S::DevoutFollower && formation && formation->GetId() == S::FollowerFormation;
}

// The hazards a member stands in (item 10).
std::vector<InHazard> HazardsOf(Map* map, Tracked& t, Player* player)
{
    std::vector<InHazard> inside;
    for (auto it = t.hazards.begin(); it != t.hazards.end();)
    {
        Creature* source = map->GetCreature(*it);
        if (!source)
        {
            t.shardDst.erase(*it);
            it = t.hazards.erase(it);
            continue;
        }
        uint64 const id = it->GetRawValue();
        switch (source->GetEntry())
        {
            case S::ChargeStalker:
                if (player->GetExactDist(source) <= RadiusOf(ChargeSpell, ChargeFallback) + Margin &&
                    source->HasInArc(ChargeArc, player))
                    inside.push_back(InHazard{ Hazard::Charge, id });
                break;
            case S::LavaFissure:
                if (player->GetExactDist(source) <= RadiusOf(FissureSpell, FissureFallback) + Margin)
                    inside.push_back(InHazard{ Hazard::Fissure, id });
                break;
            case S::StalactiteTrigger:
                if (player->GetExactDist2d(source) <= RadiusOf(ShadeSpell, ShadeFallback) + Margin)
                    inside.push_back(InHazard{ Hazard::Shade, id });
                break;
            case S::GravityWell:
                if (player->GetExactDist(source) <=
                    RadiusOf(S::WellDamage, WellFallback) * source->GetObjectScale() + Margin)
                    inside.push_back(InHazard{ Hazard::Well, id });
                break;
            case S::SeismicShard:
                if (auto const dst = t.shardDst.find(*it); dst != t.shardDst.end() &&
                    player->GetExactDist(&dst->second) <= RadiusOf(S::ShardDamage, ShardFallback) + Margin)
                    inside.push_back(InHazard{ Hazard::Shard, id });
                break;
            default:
                break;
        }
        ++it;
    }
    if (Creature* ozruk = t.slamCaster ? map->GetCreature(*t.slamCaster) : nullptr)
    {
        float const ahead = std::max(SlamAheadMin, ozruk->GetCombatReach());
        Position const point(ozruk->GetPositionX() + ahead * std::cos(ozruk->GetOrientation()),
                             ozruk->GetPositionY() + ahead * std::sin(ozruk->GetOrientation()), ozruk->GetPositionZ());
        if (player->GetExactDist(&point) <= RadiusOf(S::GroundSlam, SlamFallback) + Margin)
            inside.push_back(InHazard{ Hazard::Slam, t.slamId });
    }
    return inside;
}

// C1's 14 with a creature in the world, by spawn id.
std::set<uint32> PresentOf(Map* map)
{
    std::set<uint32> present;
    auto const& store = map->GetCreatureBySpawnIdStore();
    for (S::Member const& member : S::GoneMembers)
    {
        auto const range = store.equal_range(member.guid);
        for (auto it = range.first; it != range.second; ++it)
            if (it->second && it->second->GetEntry() == member.entry && it->second->IsInWorld())
                present.insert(member.guid);
    }
    return present;
}

// The entries of C5's summons alive in the map.
std::vector<uint32> AliveIn(Map* map, Tracked& t)
{
    std::vector<uint32> alive;
    for (auto it = t.summons.begin(); it != t.summons.end();)
    {
        Creature* summon = map->GetCreature(*it);
        if (!summon)
        {
            it = t.summons.erase(it);
            continue;
        }
        if (summon->IsAlive())
            alive.push_back(summon->GetEntry());
        ++it;
    }
    return alive;
}

bool Attackable(Creature const* boss)
{
    return boss && boss->IsAlive() && !boss->HasUnitFlag(UNIT_FLAG_NOT_SELECTABLE) && !boss->IsImmuneToPC();
}

void SampleNow(Map* map, Run& run, Tracked& t)
{
    InstanceScript* script = ScriptOf(map);
    uint64 const now = Now();
    if (script)
    {
        uint32 const progress = script->GetData(L::DATA_EVENT_PROGRESS);
        Write(run.Progress(progress, now));
        if (Attackable(script->GetCreature(L::DATA_CORBORUS)))
            WriteIf(run.Attackable(Intro::Corborus, progress, now));
        if (Attackable(script->GetCreature(L::DATA_SLABHIDE)))
            WriteIf(run.Attackable(Intro::Slabhide, progress, now));
        // Azil's Earth Fury landing: the first sample where her gravity is back after it was off.
        if (Creature* azil = script->GetCreature(L::DATA_HIGH_PRIESTESS_AZIL))
        {
            bool const flying = azil->HasUnitMovementFlag(MOVEMENTFLAG_DISABLE_GRAVITY);
            if (t.azilFlying && !flying)
                run.AzilLanded(now);
            t.azilFlying = flying;
        }
        t.states = States(script);
    }
    Creature* ozruk = script ? script->GetCreature(L::DATA_OZRUK) : nullptr;
    std::vector<MemberSample> members;
    map->DoForAllPlayers([&](Player* player) {
        if (player->IsGameMaster())
            return;
        uint64 const guid = player->GetGUID().GetRawValue();
        std::optional<uint32> const number = run.Number(guid);
        if (!number)
            return;
        MemberSample sample;
        sample.number = *number;
        sample.role = RoleOf(player);
        sample.inside = HazardsOf(map, t, player);
        auto const last = t.lastPos.find(guid);
        PlayerbotAI* ai = GET_PLAYERBOT_AI(player);
        if ((last == t.lastPos.end() || player->GetExactDist(&last->second) > MovedYd) && ai && ai->GetCurrentEngine())
            t.lastMove[guid] = S::LastExecuted(ai->GetCurrentEngine()->GetLastAction());
        t.lastPos[guid] = player->GetPosition();
        sample.move = t.lastMove[guid];
        sample.deadband = player->IsAlive() && PlayerbotAI::IsMelee(player) && sample.inside.empty() && ozruk &&
                          !player->IsWithinMeleeRange(ozruk) && ozruk->HasInArc(DeadbandArc, player);
        members.push_back(sample);
    });
    t.present = PresentOf(map);
    Write(run.Sample(t.present, members, now));
    run.Summons(AliveIn(map, t), now);
}

void OpenRun(Map* map)
{
    uint32 const instance = map->GetInstanceId();
    if (runs.count(instance))
        return;
    Run& run = runs.emplace(instance, Run(instance, Now())).first->second;
    tracked[instance].sinceSample = 0;
    Write({ run.Opened() });
    InstanceScript* script = ScriptOf(map);
    Write(run.BossStates(States(script), Now()));  // the baseline
    if (script)
        Write(run.Progress(script->GetData(L::DATA_EVENT_PROGRESS), Now()));
}

// The run, if it was still open. The last player leaving reads the instance a last time; a map unloading has no
// instance script to read any more and closes with what its last sample read.
bool Close(uint32 instance, Map* leftBy = nullptr)
{
    auto const it = runs.find(instance);
    if (it == runs.end())
        return false;
    Tracked& t = tracked[instance];
    std::vector<std::string> const lines =
        leftBy ? it->second.Close(States(ScriptOf(leftBy)), PresentOf(leftBy), AliveIn(leftBy, t), Now())
               : it->second.Close(t.states, t.present, std::nullopt, Now());
    runs.erase(it);
    Write(lines);
    return true;
}

class ScMaps : public AllMapScript
{
public:
    ScMaps() : AllMapScript("DojoStonecoreMaps", {ALLMAPHOOK_ON_DESTROY_MAP, ALLMAPHOOK_ON_MAP_UPDATE,
        ALLMAPHOOK_ON_PLAYER_ENTER_ALL, ALLMAPHOOK_ON_PLAYER_LEAVE_ALL}) { }
    void OnPlayerEnterAll(Map* map, Player* player) override
    {
        if (!Sc(map) || player->IsGameMaster())
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        OpenRun(map);
        if (Run* run = RunOf(map))
            run->Entered(player->GetGUID().GetRawValue(), player->GetLevel(), player->IsAlive());
    }
    void OnPlayerLeaveAll(Map* map, Player* player) override
    {
        if (!Sc(map))
            return;
        // The list still holds every player whose far teleport is not yet acknowledged; out of the world, they have
        // left (dungeon-clear sends its five home in one loop).
        std::vector<Present> present;
        map->DoForAllPlayers([&](Player* listed) {
            present.push_back(Present{ listed->GetGUID().GetRawValue(), listed->IsInWorld() });
        });
        if (OthersRemain(present, player->GetGUID().GetRawValue()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        Close(map->GetInstanceId(), map);
    }
    void OnDestroyMap(Map* map) override
    {
        if (!Sc(map))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        uint32 const instance = map->GetInstanceId();
        if (Close(instance))
            LOG_WARN("module.dojo", "Stonecore instance {} unloaded with its run still open; closed it then", instance);
        tracked.erase(instance);
    }
    void OnMapUpdate(Map* map, uint32 diff) override
    {
        if (!Sc(map))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        Run* run = RunOf(map);
        if (!run)
            return;
        Tracked& t = tracked[map->GetInstanceId()];
        t.sinceSample += diff;
        if (t.sinceSample < S::SampleMs)
            return;
        t.sinceSample -= uint32(S::SampleMs);  // a sample waits for a whole world pass: the excess carries (r1 M-3)
        SampleNow(map, *run, t);
    }
};

// The boss states with the new one put in, before the instance sets it (doors and the wall follow it).
class ScStates : public GlobalScript
{
public:
    ScStates() : GlobalScript("DojoStonecoreStates", {GLOBALHOOK_ON_BEFORE_SET_BOSS_STATE,
        GLOBALHOOK_ON_AFTER_UPDATE_ENCOUNTER_STATE}) { }
    void OnBeforeSetBossState(uint32 id, EncounterState newState, EncounterState /*oldState*/, Map* map) override
    {
        if (!Sc(map) || id >= BossCount)
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        Run* run = RunOf(map);
        if (!run)
            return;
        std::array<uint8_t, BossCount> states = States(ScriptOf(map));
        states[id] = uint8(newState);
        Write(run->BossStates(states, Now()));
    }
    // C8: a boss's credit, only when the instance's completed bit for it is new, with the members in the instance.
    void OnAfterUpdateEncounterState(Map* map, EncounterCreditType /*type*/, uint32 creditEntry, Unit* /*source*/,
        Difficulty /*difficulty_fixed*/, std::list<DungeonEncounter const*> const* /*encounters*/,
        uint32 /*dungeonCompleted*/, bool updated) override
    {
        if (!updated || !Sc(map))
            return;
        uint32 const members = Members(map);
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(map))
            run->Credited(creditEntry, members);
    }
};

// The intros' sent step: the core asks every ALE script about each area trigger before the trigger's own script, so
// this sees each one (dungeon-clear's forged ones too) with the progress before its script runs. It never handles one.
class ScIntros : public ALEScript
{
public:
    ScIntros() : ALEScript("DojoStonecoreIntros") { }
    bool CanAreaTrigger(Player* player, AreaTrigger const* trigger) override
    {
        if (!player || !trigger || (trigger->entry != S::CorborusIntroTrigger &&
            trigger->entry != S::SlabhideIntroTrigger) || !Sc(player->FindMap()))
            return false;
        InstanceScript* script = ScriptOf(player->FindMap());
        uint32 const progress = script ? script->GetData(L::DATA_EVENT_PROGRESS) : 0;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(player->FindMap()))
            Write({ run->IntroSent(trigger->entry == S::CorborusIntroTrigger ? Intro::Corborus : Intro::Slabhide,
                                   progress, Now()) });
        return false;
    }
};

class ScUnits : public UnitScript
{
public:
    ScUnits() : UnitScript("DojoStonecoreUnits", true, {UNITHOOK_ON_DAMAGE, UNITHOOK_MODIFY_SPELL_DAMAGE_TAKEN,
        UNITHOOK_MODIFY_PERIODIC_DAMAGE_AURAS_TICK, UNITHOOK_ON_UNIT_ENTER_EVADE_MODE, UNITHOOK_ON_UNIT_ENTER_COMBAT,
        UNITHOOK_ON_UNIT_DEATH}) { }
    // The damage dealt, after armor and absorb: a tank's loss, and the party's damage to a creature (M1, Azil before
    // her engage).
    void OnDamage(Unit* attacker, Unit* victim, uint32& damage) override
    {
        if (!damage || !victim || !Sc(victim->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        Run* run = RunOf(victim->FindMap());
        if (!run)
            return;
        if (Player* player = victim->ToPlayer())
        {
            if (PlayerbotAI::IsTank(player))
                run->TankLoss(damage, victim->GetMaxHealth());
            return;
        }
        if (Creature* creature = victim->ToCreature(); creature && Party(attacker))
            WriteIf(run->PartyDamage(creature->GetEntry(), creature->GetSpawnId(), Now()));
    }
    // A member's white swing on Azil (azil_p3_melee_hits counts those after her landing). The core calls every unit
    // script's DealDamage; it has no hook flag.
    uint32 DealDamage(Unit* attacker, Unit* victim, uint32 damage, DamageEffectType damagetype) override
    {
        if (!damage || damagetype != DIRECT_DAMAGE || !attacker || !attacker->IsPlayer() || !victim ||
            victim->GetEntry() != S::AzilEntry || victim->IsPlayer() || !Sc(victim->FindMap()))
            return damage;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(victim->FindMap()))
            run->MeleeOnAzil(Now());
        return damage;
    }
    // A HIT_SPELLS hit on a member, as it landed: Spell::DoAllEffectOnTarget reaches it only for a hit that landed and
    // was not immune, before armor and absorb.
    void ModifySpellDamageTaken(Unit* target, Unit* attacker, int32& damage, SpellInfo const* spellInfo) override
    {
        if (target && spellInfo)
            Struck(target, attacker, spellInfo->Id, damage > 0 ? uint32(damage) : 0);
    }
    void ModifyPeriodicDamageAurasTick(Unit* target, Unit* attacker, uint32& damage,
        SpellInfo const* spellInfo) override
    {
        if (target && spellInfo)
            Struck(target, attacker, spellInfo->Id, damage);
    }
    void OnUnitEnterEvadeMode(Unit* unit, uint8 /*evadeReason*/) override
    {
        if (!unit || unit->GetEntry() != S::AzilEntry || unit->IsPlayer() || !Sc(unit->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(unit->FindMap()))
            run->AzilEvaded(Living(unit->FindMap()), Now());
    }
    // The core calls it for a creature entering combat: the pack's Devout Followers.
    void OnUnitEnterCombat(Unit* unit, Unit* /*victim*/) override
    {
        Creature* creature = unit ? unit->ToCreature() : nullptr;
        if (!creature || !InPack(creature) || !Sc(creature->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(creature->FindMap()))
            run->FollowerEngaged(creature->GetGUID().GetRawValue(), Now());
    }
    // The death hook comes last in Unit::Kill: the loot is filled and the kill's XP given.
    void OnUnitDeath(Unit* unit, Unit* killer) override
    {
        Creature* creature = unit ? unit->ToCreature() : nullptr;
        if (!creature || !Sc(creature->FindMap()))
            return;
        CreatureDeath death;
        death.entry = creature->GetEntry();
        death.recipient = creature->hasLootRecipient();
        death.xp = !(creature->GetCreatureTemplate()->flags_extra & CREATURE_FLAG_EXTRA_NO_XP);
        death.elite = creature->isElite();
        for (LootItem const& item : creature->loot.items)
            death.items.push_back(item.itemid);
        for (LootItem const& item : creature->loot.quest_items)
            death.items.push_back(item.itemid);
        death.copper = creature->loot.gold;
        death.summon = creature->IsSummon();  // out of C8's gold population (r1 I-6)
        std::lock_guard<std::recursive_mutex> guard(observer);
        Run* run = RunOf(creature->FindMap());
        if (!run)
            return;
        uint64 const now = Now();
        if (InPack(creature))
            run->FollowerDied(creature->GetGUID().GetRawValue(), now);
        if (Party(killer))
            run->PartyKill(creature->GetEntry(), creature->GetSpawnId());
        WriteIf(run->Died(death));
    }

private:
    static void Struck(Unit* target, Unit* attacker, uint32 spell, uint32 damage)
    {
        Player* player = target->ToPlayer();
        if (!player || !HitSpell(spell) || !Sc(player->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        Run* run = RunOf(player->FindMap());
        std::optional<uint32> const number = run ? run->Number(player->GetGUID().GetRawValue()) : std::nullopt;
        if (!number)
            return;
        Hit hit;
        hit.spell = spell;
        hit.victim = *number;
        hit.role = RoleOf(player);
        hit.src = attacker && !attacker->IsPlayer() ? attacker->GetEntry() : 0;
        uint64 well = 0;
        if (spell == S::WellDamage && attacker)
        {
            well = attacker->GetGUID().GetRawValue();
            hit.dist = player->GetExactDist(attacker);
        }
        WriteIf(run->MemberHit(hit, well, damage, player->GetMaxHealth(), Now()));
    }
};

// The casts: begun, gone off, and cut off by a kick (the school lock the interrupt sets before it cancels the cast).
// Ground Slam's cast is also its hazard's time, and each shard's missile its hazard's place.
class ScSpells : public AllSpellScript
{
public:
    ScSpells() : AllSpellScript("DojoStonecoreSpells", {ALLSPELLHOOK_ON_PREPARE, ALLSPELLHOOK_ON_CAST,
        ALLSPELLHOOK_ON_CAST_CANCEL}) { }
    void OnSpellPrepare(Spell* /*spell*/, Unit* caster, SpellInfo const* spellInfo) override
    {
        if (!caster || !spellInfo || caster->IsPlayer() || !Sc(caster->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (caster->GetEntry() == S::OzrukEntry && spellInfo->Id == S::GroundSlam)
        {
            Tracked& t = tracked[caster->FindMap()->GetInstanceId()];
            t.slamCaster = caster->GetGUID();
            ++t.slamId;
        }
        if (Run* run = RunOf(caster->FindMap()))
            run->CastStarted(caster->GetEntry(), spellInfo->Id, Now());
    }
    void OnSpellCast(Spell* spell, Unit* caster, SpellInfo const* spellInfo, bool /*skipCheck*/) override
    {
        if (!caster || !spellInfo || caster->IsPlayer() || !Sc(caster->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        Tracked& t = tracked[caster->FindMap()->GetInstanceId()];
        if (caster->GetEntry() == S::OzrukEntry && spellInfo->Id == S::GroundSlam)
            t.slamCaster.reset();
        if (caster->GetEntry() == S::SeismicShard && spellInfo->Id == S::ShardMissile)
        {
            WorldLocation const* dst = spell && spell->m_targets.HasDst() ? spell->m_targets.GetDstPos() : nullptr;
            t.shardDst[caster->GetGUID()] = dst ? Position(*dst) : caster->GetPosition();
        }
        if (Run* run = RunOf(caster->FindMap()))
            run->CastDone(caster->GetEntry(), spellInfo->Id, Now());
    }
    void OnSpellCastCancel(Spell* /*spell*/, Unit* caster, SpellInfo const* spellInfo, bool /*bySelf*/) override
    {
        if (!caster || !spellInfo || caster->IsPlayer() || !Sc(caster->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (caster->GetEntry() == S::OzrukEntry && spellInfo->Id == S::GroundSlam)
            tracked[caster->FindMap()->GetInstanceId()].slamCaster.reset();
        if (spellInfo->Id != GripSpell || !caster->GetSpellHistory()->IsSchoolLocked(spellInfo->GetSchoolMask()))
            return;
        if (Run* run = RunOf(caster->FindMap()))
            run->CastInterrupted(caster->GetEntry(), spellInfo->Id, Now());
    }
};

// The creatures the samples read (hazards and C5's summons), and C1's 14 leaving the world (the gone lines).
class ScCreatures : public AllCreatureScript
{
public:
    ScCreatures() : AllCreatureScript("DojoStonecoreCreatures") { }
    void OnCreatureAddWorld(Creature* creature) override
    {
        if (!creature || !Sc(creature->GetMap()))
            return;
        uint32 const entry = creature->GetEntry();
        bool const hazard = HazardEntry(entry);
        bool const summon = creature->IsSummon() && Counted(entry);
        if (!hazard && !summon)
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        Tracked& t = tracked[creature->GetMap()->GetInstanceId()];
        if (hazard)
            t.hazards.insert(creature->GetGUID());
        if (summon)
        {
            t.summons.insert(creature->GetGUID());
            if (Run* run = RunOf(creature->GetMap()))
                run->SummonSeen(entry, Now());
        }
    }
    void OnCreatureRemoveWorld(Creature* creature) override
    {
        if (!creature || !Sc(creature->GetMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        auto const t = tracked.find(creature->GetMap()->GetInstanceId());
        if (t != tracked.end())
        {
            t->second.hazards.erase(creature->GetGUID());
            t->second.summons.erase(creature->GetGUID());
            t->second.shardDst.erase(creature->GetGUID());
        }
        if (Run* run = RunOf(creature->GetMap()))
            WriteIf(run->Removed(creature->GetEntry(), creature->GetSpawnId(), Now()));
    }
};

// Slabhide's rock walls: closed is any state but open.
class ScWalls : public AllGameObjectScript
{
public:
    ScWalls() : AllGameObjectScript("DojoStonecoreWalls") { }
    void OnGameObjectStateChanged(GameObject* go, uint32 state) override
    {
        if (!go || go->GetEntry() != S::WallEntry || !Sc(go->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(go->FindMap()))
            WriteIf(run->WallChanged(go->GetEntry(), go->GetSpawnId(), state != GO_STATE_ACTIVE, Now()));
    }
};

// G10: each kill's rate and XP, as the TJS observer reads them (DojoTjsObserver.cpp's TjsXp), and the members' deaths
// and resurrections on any map. It reads the rate and never writes it.
class ScXp : public PlayerScript
{
public:
    ScXp() : PlayerScript("DojoStonecoreXp", {PLAYERHOOK_ON_REWARD_KILL_REWARDER, PLAYERHOOK_ON_GIVE_EXP,
        PLAYERHOOK_ON_PLAYER_JUST_DIED, PLAYERHOOK_ON_PLAYER_RESURRECT}) { }
    void OnPlayerJustDied(Player* player) override
    {
        if (!player)
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        uint64 const now = Now();
        for (auto& open : runs)
            open.second.MemberDown(player->GetGUID().GetRawValue(), now);
    }
    void OnPlayerResurrect(Player* player, float /*restorePercent*/, bool& /*applySickness*/) override
    {
        if (!player)
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        for (auto& open : runs)
            open.second.MemberUp(player->GetGUID().GetRawValue());
    }
    void OnPlayerRewardKillRewarder(Player* player, KillRewarder* /*rewarder*/, bool /*isDungeon*/,
        float& rate) override
    {
        if (!player || !Sc(player->FindMap()))
            return;
        float const read = rate;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(player->FindMap()))
            run->KillRate(player->GetGUID().GetRawValue(), read);
    }
    void OnPlayerGiveXP(Player* player, uint32& amount, Unit* victim, uint8 xpSource) override
    {
        if (xpSource != XPSOURCE_KILL || !amount || !player || !Sc(player->FindMap()) || !player->IsAlive() ||
            player->HasPlayerFlag(PLAYER_FLAGS_NO_XP_GAIN) ||
            player->GetLevel() >= sWorld->getIntConfig(CONFIG_MAX_PLAYER_LEVEL))
            return;
        if (victim && victim->IsCreature() && !victim->ToCreature()->hasLootRecipient())
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(player->FindMap()))
            run->XpGained(player->GetGUID().GetRawValue(), amount);
    }
};
}  // namespace

std::optional<uint32_t> Dojo::Stonecore::AzilEvadesSoFar(uint32_t instance)
{
    std::lock_guard<std::recursive_mutex> guard(observer);
    auto const it = runs.find(instance);
    if (it == runs.end())
        return std::nullopt;
    return it->second.AzilEvades();
}

void AddSC_dojo_stonecore()
{
    new ScMaps();
    new ScStates();
    new ScIntros();
    new ScUnits();
    new ScSpells();
    new ScCreatures();
    new ScWalls();
    new ScXp();
}
#else
void AddSC_dojo_stonecore() { }
#endif
#else
void AddSC_dojo_stonecore() { }
#endif
