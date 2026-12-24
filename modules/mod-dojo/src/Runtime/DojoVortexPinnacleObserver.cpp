// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#include "DojoVortexPinnacleObserver.h"

#if DOJO_TRAINING_BUILD
#if defined(DOJO_OFFLINE_ACCEPTANCE) && DOJO_OFFLINE_ACCEPTANCE
// The Vortex Pinnacle gate's observer: every map 657 instance gets the lines the judge
// (dojo/leeroy_dojo/realm/vortex_pinnacle.py) reads, as the Stonecore's does for map 725 (DojoStonecoreObserver.cpp).
// Its first player entering opens its run; its last player leaving closes it with the mech line. Every 200 ms it reads
// where the members stand, the Air Currents, the gales' phases, the living summons, each boss's trash and health; the
// hooks below feed the boss states, teleports, casts, auras, hits, deaths, credits and kill XP.
// It reads the world and changes nothing in it (task9-prereg.md, sections 2, 8 and 9).
#include "DojoVortexPinnacleRun.h"
#include "VortexPinnacle.h"
#include "AllCreatureScript.h"
#include "AllMapScript.h"
#include "AllSpellScript.h"
#include "Creature.h"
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
#include "SpellAuras.h"
#include "SpellInfo.h"
#include "UnitScript.h"
#include "World.h"

#include <algorithm>
#include <array>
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
using Dojo::VortexPinnacle::Boss;
using Dojo::VortexPinnacle::BossCount;
using Dojo::VortexPinnacle::CreatureDeath;
using Dojo::VortexPinnacle::Hit;
using Dojo::VortexPinnacle::MemberSample;
using Dojo::VortexPinnacle::Place;
using Dojo::VortexPinnacle::Role;
using Dojo::VortexPinnacle::Run;
using Dojo::VortexPinnacle::Teleport;
using Dojo::VortexPinnacle::TrashSpawn;
namespace V = Dojo::VortexPinnacle;
namespace L = Leeroy::VortexPinnacle;

static_assert(L::MapId == 657);
static_assert(uint32(L::ENCOUNTER_COUNT) == V::BossCount);
static_assert(uint32(L::BOSS_GRAND_VIZIER_ERTAN) == V::ErtanEntry && uint32(L::BOSS_ALTAIRUS) == V::AltairusEntry);
static_assert(uint32(L::BOSS_ASAAD) == V::AsaadEntry && uint32(L::NPC_ERTANS_VORTEX) == V::ErtansVortex);
static_assert(uint32(L::NPC_INVISIBLE_STALKER) == V::InvisibleStalker && uint32(L::NPC_AIR_CURRENT) == V::AirCurrent);
static_assert(uint32(L::NPC_STORM_TARGET) == V::StormTarget);
static_assert(uint32(L::NPC_UNSTABLE_GROUNDING_FIELD) == V::UnstableField);
static_assert(uint32(L::NPC_GROUNDING_FIELD_ASAAD) == V::GroundingField);
static_assert(uint32(L::NPC_SKYFALL_STAR) == V::SkyfallStar && L::AirCurrentSpawns.size() == V::CurrentCount);
static_assert(uint8(L::Island::Entrance) == uint8(V::Island::A) && uint8(L::Island::Altairus) == uint8(V::Island::B));
static_assert(uint8(L::Island::Asaad) == uint8(V::Island::C));

constexpr uint32 SampleMs = 200;
constexpr float SpotWithin = 1.0f;    // a teleport this close to a named point goes to it
constexpr float FloorWithin = 10.0f;  // void_ms_max: no floor within this many yards below

// What the samples and hooks keep of an instance, from its creation to its unloading.
struct Tracked
{
    std::set<ObjectGuid> summons;          // the bosses' TempSummons
    std::set<uint32> trashSeen;            // the trash spawns that have been in the world alive
    ObjectGuid breathTarget;               // the last 88322's
    V::World last;                         // the last sample and states, for an unloading's close
    std::array<uint8_t, BossCount> states{};
    uint32 sinceSample = 0;
};

// Map threads and the world thread both reach the runs.
std::recursive_mutex observer;
std::map<uint32, Run> runs;         // the open runs, by instance
std::map<uint32, Tracked> tracked;  // by instance

uint64 Now() { return uint64(GameTime::GetGameTimeMS().count()); }

bool Vp(Map const* map) { return map && map->GetId() == L::MapId && map->GetInstanceId() != 0; }

Run* RunOf(Map const* map)
{
    if (!Vp(map))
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

// A party unit: a player, or a unit a player owns or charms.
bool Party(Unit* unit) { return unit && unit->GetCharmerOrOwnerPlayerOrPlayerItself(); }

std::optional<V::Island> Ours(std::optional<L::Island> island)
{
    return island ? std::optional<V::Island>(V::Island(uint8(*island))) : std::nullopt;
}

// The boss whose trash group a creature's spawn belongs to.
std::optional<Boss> TrashOf(Creature const* creature)
{
    uint32 const spawnId = creature->GetSpawnId();
    SpawnData const* data = spawnId ? sObjectMgr->GetSpawnData(SPAWN_TYPE_CREATURE, spawnId) : nullptr;
    for (uint32 boss = 0; data && boss < BossCount; ++boss)
        if (data->spawnGroupId == L::TrashGroups[boss])
            return Boss(boss);
    return std::nullopt;
}

bool BossSummon(uint32 entry)
{
    return entry == V::ErtansVortex || entry == V::InvisibleStalker || entry == V::StormTarget ||
           entry == V::UnstableField || entry == V::GroundingField || entry == V::SkyfallStar;
}

// A creature of this spawn id in the world, a living one first.
Creature* BySpawn(Map* map, uint32 spawnId)
{
    Creature* found = nullptr;
    auto const range = map->GetCreatureBySpawnIdStore().equal_range(spawnId);
    for (auto it = range.first; it != range.second; ++it)
        if (it->second && it->second->IsInWorld() && (!found || it->second->IsAlive()))
            found = it->second;
    return found;
}

MemberSample SampleOf(Map* map, Player* player)
{
    float const x = player->GetPositionX(), y = player->GetPositionY(), z = player->GetPositionZ();
    float const ground = map->GetHeight(player->GetPhaseMask(), x, y, z, true);
    MemberSample sample;
    sample.guid = player->GetGUID().GetCounter();
    sample.alive = player->IsAlive();
    if (sample.alive && z - ground < L::GroundedWithin)
        sample.ground = Ours(L::IslandOfGround(x, y));
    sample.floor = ground > L::InvalidHeight && z - ground <= FloorWithin;
    sample.teleporting = player->IsBeingTeleported();
    sample.at = { x, y, z };
    return sample;
}

// Each trash spawn that has been alive in this instance or has a respawn saved. One in a grid nobody has loaded yet is
// neither, and is not dead.
std::vector<TrashSpawn> TrashIn(Map* map, Tracked& t)
{
    std::vector<TrashSpawn> trash;
    time_t const now = GameTime::GetGameTime().count();
    for (uint32 boss = 0; boss < BossCount; ++boss)
    {
        auto const [first, last] = sObjectMgr->GetSpawnDataForGroup(L::TrashGroups[boss]);
        for (auto it = first; it != last; ++it)
        {
            SpawnData const* data = it->second;
            if (data->type != SPAWN_TYPE_CREATURE)
                continue;
            uint32 const guid = data->spawnId;
            Creature* creature = BySpawn(map, guid);
            time_t const respawn = map->GetCreatureRespawnTime(guid);
            bool const alive = creature && creature->IsAlive();
            if (alive)
                t.trashSeen.insert(guid);
            if (!alive && !creature && !respawn && !t.trashSeen.count(guid))
                continue;
            TrashSpawn spawn;
            spawn.group = Boss(boss);
            spawn.guid = guid;
            spawn.dead = !alive;
            if (respawn)
                spawn.dueInS = respawn > now ? uint64(respawn - now) : 0;
            trash.push_back(spawn);
        }
    }
    return trash;
}

V::World WorldOf(Map* map, Tracked& t)
{
    V::World world;
    InstanceScript* script = ScriptOf(map);
    map->DoForAllPlayers([&](Player* player) {
        if (!player->IsGameMaster() && player->IsInWorld())
            world.members.push_back(SampleOf(map, player));
    });
    for (uint32 spawnId : L::AirCurrentSpawns)
        if (Creature* current = BySpawn(map, spawnId))
            world.currents.push_back({ current->GetGUID().GetRawValue(), current->HasAura(V::CallTheWind) });
    for (uint32 spawnId : L::HowlingGaleSpawns)
        if (Creature* gale = script ? BySpawn(map, spawnId) : nullptr)
            world.gales.push_back({ gale->GetGUID().GetRawValue(),
                                    script->GetData(spawnId) == uint32(L::GalePhase::Quiet) });
    for (auto it = t.summons.begin(); it != t.summons.end();)
    {
        Creature* summon = map->GetCreature(*it);
        if (!summon)
        {
            it = t.summons.erase(it);
            continue;
        }
        if (summon->IsAlive())
            world.summons.push_back(summon->GetEntry());
        ++it;
    }
    world.trash = TrashIn(map, t);
    for (uint32 boss = 0; script && boss < BossCount; ++boss)
        if (Creature* creature = script->GetCreature(boss))
            world.bossHp[boss] = creature->GetHealthPct();
    return world;
}

void OpenRun(Map* map)
{
    uint32 const instance = map->GetInstanceId();
    if (runs.count(instance))
        return;
    Run& run = runs.emplace(instance, Run(instance, Now())).first->second;
    Tracked& t = tracked[instance];
    t.sinceSample = 0;
    t.last = WorldOf(map, t);
    t.states = States(ScriptOf(map));
    Write({ run.Opened() });
    Write(run.BossStates(t.states, t.last, Now()));  // the baseline
}

// The run, if it was still open. The last player leaving reads the instance a last time; a map unloading has no
// instance script to read any more and closes with what its last sample read.
bool Close(uint32 instance, Map* leftBy = nullptr)
{
    auto const it = runs.find(instance);
    if (it == runs.end())
        return false;
    Tracked& t = tracked[instance];
    if (leftBy)
    {
        t.states = States(ScriptOf(leftBy));
        t.last = WorldOf(leftBy, t);
    }
    std::vector<std::string> const lines = it->second.Close(t.states, t.last, Now());
    runs.erase(it);
    Write(lines);
    return true;
}

class VpMaps : public AllMapScript
{
public:
    VpMaps() : AllMapScript("DojoVortexPinnacleMaps", {ALLMAPHOOK_ON_DESTROY_MAP, ALLMAPHOOK_ON_MAP_UPDATE,
        ALLMAPHOOK_ON_PLAYER_ENTER_ALL, ALLMAPHOOK_ON_PLAYER_LEAVE_ALL}) { }
    void OnPlayerEnterAll(Map* map, Player* player) override
    {
        if (!Vp(map) || player->IsGameMaster())
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        OpenRun(map);
        if (Run* run = RunOf(map))
            run->Entered(player->GetGUID().GetRawValue(), player->GetLevel(), player->IsAlive());
    }
    void OnPlayerLeaveAll(Map* map, Player* player) override
    {
        if (!Vp(map))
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
        if (!Vp(map))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        uint32 const instance = map->GetInstanceId();
        if (Close(instance))
            LOG_WARN("module.dojo", "Vortex Pinnacle instance {} unloaded with its run still open; closed it then",
                     instance);
        tracked.erase(instance);
    }
    void OnMapUpdate(Map* map, uint32 diff) override
    {
        if (!Vp(map))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        Run* run = RunOf(map);
        if (!run)
            return;
        Tracked& t = tracked[map->GetInstanceId()];
        t.sinceSample += diff;
        if (t.sinceSample < SampleMs)
            return;
        t.sinceSample -= SampleMs;  // a sample waits for a whole world pass: the excess carries
        t.last = WorldOf(map, t);
        t.states = States(ScriptOf(map));
        Write(run->Sample(t.last, Now()));
    }
};

// The boss states with the new one put in, before the instance sets it: its trash as the boss's death found it.
class VpStates : public GlobalScript
{
public:
    VpStates() : GlobalScript("DojoVortexPinnacleStates", {GLOBALHOOK_ON_BEFORE_SET_BOSS_STATE,
        GLOBALHOOK_ON_AFTER_UPDATE_ENCOUNTER_STATE}) { }
    void OnBeforeSetBossState(uint32 id, EncounterState newState, EncounterState /*oldState*/, Map* map) override
    {
        if (!Vp(map) || id >= BossCount)
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        Run* run = RunOf(map);
        if (!run)
            return;
        std::array<uint8_t, BossCount> states = States(ScriptOf(map));
        states[id] = uint8(newState);
        Write(run->BossStates(states, WorldOf(map, tracked[map->GetInstanceId()]), Now()));
    }
    // A boss's credit, only when the instance's completed bit for it is new, with the members in the instance.
    void OnAfterUpdateEncounterState(Map* map, EncounterCreditType /*type*/, uint32 creditEntry, Unit* /*source*/,
        Difficulty /*difficulty_fixed*/, std::list<DungeonEncounter const*> const* /*encounters*/,
        uint32 /*dungeonCompleted*/, bool updated) override
    {
        if (!updated || !Vp(map))
            return;
        uint32 members = 0;
        map->DoForAllPlayers([&](Player* player) { members += player->IsGameMaster() ? 0 : 1; });
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(map))
            run->Credited(creditEntry, members);
    }
};

class VpUnits : public UnitScript
{
public:
    VpUnits() : UnitScript("DojoVortexPinnacleUnits", true, {UNITHOOK_ON_DAMAGE, UNITHOOK_MODIFY_SPELL_DAMAGE_TAKEN,
        UNITHOOK_MODIFY_PERIODIC_DAMAGE_AURAS_TICK, UNITHOOK_ON_AURA_APPLY, UNITHOOK_ON_UNIT_DEATH}) { }
    // The damage dealt, after armor and absorb: a tank's loss, and the party's hits on a gale.
    void OnDamage(Unit* attacker, Unit* victim, uint32& damage) override
    {
        if (!damage || !victim || !Vp(victim->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        Run* run = RunOf(victim->FindMap());
        if (!run)
            return;
        if (Player* player = victim->ToPlayer())
        {
            if (PlayerbotAI::IsTank(player))
                run->TankLoss(damage, victim->GetMaxHealth());
        }
        else if (victim->GetEntry() == uint32(L::NPC_HOWLING_GALE) && Party(attacker))
            run->GaleHit(victim->GetGUID().GetRawValue(), Now());
    }
    // A named spell's hit on a member, as it landed: Spell::DoAllEffectOnTarget reaches it only for a hit that landed
    // and was not immune, before armor and absorb.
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
    void OnAuraApply(Unit* unit, Aura* aura) override
    {
        if (!unit || !aura || !Vp(unit->FindMap()))
            return;
        uint32 const spell = aura->GetId();
        if (spell != V::SafeArea && spell != V::EdgeAura && spell != V::CallTheWind)
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        Run* run = RunOf(unit->FindMap());
        if (!run)
            return;
        if (unit->IsPlayer() && spell == V::SafeArea)
            run->SafeAreaOn(unit->GetGUID().GetCounter(), Now());
        else if (!unit->IsPlayer())
            run->AuraApplied(spell, unit->GetEntry());
    }
    // The death hook comes last in Unit::Kill: the loot is filled and the kill's XP given.
    void OnUnitDeath(Unit* unit, Unit* /*killer*/) override
    {
        Creature* creature = unit ? unit->ToCreature() : nullptr;
        if (!creature || !Vp(creature->FindMap()))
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
        death.summon = creature->IsSummon();
        std::lock_guard<std::recursive_mutex> guard(observer);
        Run* run = RunOf(creature->FindMap());
        if (!run)
            return;
        if (TrashOf(creature))
            run->TrashDied(creature->GetSpawnId(), Now());
        WriteIf(run->Died(death));
    }

private:
    static void Struck(Unit* target, Unit* attacker, uint32 spell, uint32 damage)
    {
        Player* player = target->ToPlayer();
        if (!player || !Vp(player->FindMap()))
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
        bool const aimed = tracked[player->FindMap()->GetInstanceId()].breathTarget == player->GetGUID();
        WriteIf(run->MemberHit(hit, aimed, damage, player->GetMaxHealth(), Now()));
    }
};

// The casts begun and gone off, and the members' Storm's Edge with Ertan's aura as it is then.
class VpSpells : public AllSpellScript
{
public:
    VpSpells() : AllSpellScript("DojoVortexPinnacleSpells", {ALLSPELLHOOK_ON_PREPARE, ALLSPELLHOOK_ON_CAST}) { }
    void OnSpellPrepare(Spell* /*spell*/, Unit* caster, SpellInfo const* spellInfo) override
    {
        if (!caster || !spellInfo || caster->IsPlayer() || !Vp(caster->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(caster->FindMap()))
            run->CastStarted(spellInfo->Id);
    }
    void OnSpellCast(Spell* spell, Unit* caster, SpellInfo const* spellInfo, bool /*skipCheck*/) override
    {
        if (!caster || !spellInfo || !Vp(caster->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        Run* run = RunOf(caster->FindMap());
        if (!run)
            return;
        if (caster->IsPlayer())
        {
            if (spellInfo->Id != V::EdgeStrike)
                return;
            InstanceScript* script = ScriptOf(caster->FindMap());
            Creature* ertan = script ? script->GetCreature(L::DATA_GRAND_VIZIER_ERTAN) : nullptr;
            run->EdgeCast(ertan && ertan->HasAura(V::EdgeAura));
            return;
        }
        if (spellInfo->Id == V::Breath)
            tracked[caster->FindMap()->GetInstanceId()].breathTarget =
                spell ? spell->m_targets.GetUnitTargetGUID() : ObjectGuid::Empty;
        run->CastDone(spellInfo->Id);
    }
};

// The bosses' summons, and a dead boss's trash added to the world again.
class VpCreatures : public AllCreatureScript
{
public:
    VpCreatures() : AllCreatureScript("DojoVortexPinnacleCreatures") { }
    void OnCreatureAddWorld(Creature* creature) override
    {
        if (!creature || !Vp(creature->GetMap()))
            return;
        std::optional<Boss> const group = creature->IsSummon() ? std::nullopt : TrashOf(creature);
        bool const summon = creature->IsSummon() && BossSummon(creature->GetEntry());
        if (!group && !summon)
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        Run* run = RunOf(creature->GetMap());
        if (summon)
        {
            tracked[creature->GetMap()->GetInstanceId()].summons.insert(creature->GetGUID());
            if (run)
                run->Summoned(creature->GetEntry());
        }
        else if (run)
            WriteIf(run->Added(*group, creature->GetSpawnId(), Now()));
    }
};

// The teleports inside the map (C1, C2, C10), and G10's kill rates, XP and members' deaths as the other observers read
// them. It never stops a teleport and never writes a rate.
class VpPlayers : public PlayerScript
{
public:
    VpPlayers() : PlayerScript("DojoVortexPinnaclePlayers", {PLAYERHOOK_ON_BEFORE_TELEPORT,
        PLAYERHOOK_ON_REWARD_KILL_REWARDER, PLAYERHOOK_ON_GIVE_EXP, PLAYERHOOK_ON_PLAYER_JUST_DIED,
        PLAYERHOOK_ON_PLAYER_RESURRECT}) { }
    bool OnPlayerBeforeTeleport(Player* player, uint32 mapid, float x, float y, float z, float /*orientation*/,
        uint32 /*options*/, Unit* /*target*/) override
    {
        if (!player || mapid != L::MapId || !Vp(player->FindMap()) || player->IsGameMaster())
            return true;
        Teleport port;
        port.guid = player->GetGUID().GetCounter();
        port.box = Ours(L::IslandOfCatchBox(player->GetPositionX(), player->GetPositionY(), player->GetPositionZ()));
        port.spot = SpotAt(x, y, z);
        port.to = Ours(L::IslandOfGround(x, y));
        port.dest = { x, y, z };
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(player->FindMap()))
            WriteIf(run->Port(port, Now()));
        return true;
    }
    void OnPlayerJustDied(Player* player) override
    {
        if (!player)
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        for (auto& open : runs)
            open.second.MemberDown(player->GetGUID().GetRawValue());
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
        if (!player || !Vp(player->FindMap()))
            return;
        float const read = rate;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(player->FindMap()))
            run->KillRate(player->GetGUID().GetRawValue(), read);
    }
    void OnPlayerGiveXP(Player* player, uint32& amount, Unit* victim, uint8 xpSource) override
    {
        if (xpSource != XPSOURCE_KILL || !amount || !player || !Vp(player->FindMap()) || !player->IsAlive() ||
            player->HasPlayerFlag(PLAYER_FLAGS_NO_XP_GAIN) ||
            player->GetLevel() >= sWorld->getIntConfig(CONFIG_MAX_PLAYER_LEVEL))
            return;
        if (victim && victim->IsCreature() && !victim->ToCreature()->hasLootRecipient())
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(player->FindMap()))
            run->XpGained(player->GetGUID().GetRawValue(), amount);
    }

private:
    // The named point within a yard: where an early arrival is sent, and each island's catch spot.
    static Place SpotAt(float x, float y, float z)
    {
        Position const dest(x, y, z);
        auto const at = [&dest](L::Point const& point)
        { return dest.GetExactDist(point.x, point.y, point.z) <= SpotWithin; };
        std::optional<L::Point> const arrival = L::RelocateOnEnter(L::Island::Altairus, L::BossStates{});
        if (arrival && at(*arrival))
            return Place::Arrival;
        if (at(L::CatchSpot(L::Island::Entrance)))
            return Place::CatchA;
        if (at(L::CatchSpot(L::Island::Altairus)))
            return Place::LandingB;
        return at(L::CatchSpot(L::Island::Asaad)) ? Place::LandingC : Place::Other;
    }
};
}  // namespace

void AddSC_dojo_vortex_pinnacle()
{
    new VpMaps();
    new VpStates();
    new VpUnits();
    new VpSpells();
    new VpCreatures();
    new VpPlayers();
}
#else
void AddSC_dojo_vortex_pinnacle() { }
#endif
#else
void AddSC_dojo_vortex_pinnacle() { }
#endif
