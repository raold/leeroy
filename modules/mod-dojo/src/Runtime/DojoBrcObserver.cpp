// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#include "DojoBrcObserver.h"

#if DOJO_TRAINING_BUILD
#if defined(DOJO_OFFLINE_ACCEPTANCE) && DOJO_OFFLINE_ACCEPTANCE
// The Blackrock Caverns gate's observer (plan D2): every map 645 instance gets the lines the judge
// (dojo/leeroy_dojo/realm/brc.py) and the runner (realm/brc_runs.py) read. Its first player entering opens its run with
// its pool lines (the pools roll in the map's constructor); its last player leaving closes it with the mech line, and a
// party back in it afterwards opens a second span, which the runner calls no data. Each player entering is also noted
// with its level, and the kill XP each is given counted, for S5's xp line at close. It reads the world and changes
// nothing in it. Round 0 (2026-12-22) adds Rom'ogg's diagnostic lines: Call for Help's hits and the allies already
// fighting as it began, each chain from its channel to its end with its damage by role, each Skullcracker begun, each
// player its blow hits and each blow as it lands, and the bots' chain and Skullcracker plans; the judge reads none of
// them. Round 1 (2026-12-23) adds to each chain line how its channel ended, each role's first damage to it, a reading
// 2 s after it came up, the healers' heal breaks, the rooted melee players' spells at it from beyond melee reach and
// the held boosts cast while it was up (playerbots' patch 0098: its ChainBurstNames).
// Round 3 (2026-12-24) adds each pull's end line, the fight as it stands while it lasts, the trash that joins it, what
// cut a chain's channel, and Corla's posts. A run whose first member arrives at one of dungeon-clear's later starts for
// this map is staged: the bosses before it are done and gone, and Raz is where he stands by then (KeepStage, the one
// place here that writes to the instance). A party from the entrance is never staged, and nothing in its instance is
// touched.
// The chain window (2026-12-25) adds what the living members do each half second while one of Rom'ogg's chains is up or
// The Skullcracker comes, and what damage went into him by source while each chain was up.
#include "DojoBrc.h"
#include "Ai/Dungeon/BRC/BRCPlanHook.h"
#include "Ai/Dungeon/BRC/BRCRules.h"
#include "Ai/Dungeon/DungeonClear/DcPullContext.h"
#include "Ai/Dungeon/DungeonClear/Util/DcRun.h"
#include "AiObjectContext.h"
#include "AllMapScript.h"
#include "AllSpellScript.h"
#include "CellImpl.h"
#include "Creature.h"
#include "GameTime.h"
#include "GridNotifiers.h"
#include "GridNotifiersImpl.h"
#include "InstanceScript.h"
#include "Item.h"
#include "Log.h"
#include "Map.h"
#include "MotionMaster.h"
#include "ObjectAccessor.h"
#include "ObjectMgr.h"
#include "Player.h"
#include "PlayerScript.h"
#include "PlayerbotAI.h"
#include "Playerbots.h"
#include "PoolMgr.h"
#include "Spell.h"
#include "SpellAuraEffects.h"
#include "SpellAuras.h"
#include "SpellHistory.h"
#include "SpellInfo.h"
#include "SpellMgr.h"
#include "TemporarySummon.h"
#include "TestRun/DcTestDungeonRegistry.h"
#include "UnitScript.h"
#include "World.h"

#include <algorithm>
#include <cctype>
#include <list>
#include <map>
#include <mutex>
#include <optional>
#include <set>
#include <string>
#include <tuple>
#include <vector>

namespace
{
using namespace Dojo::Brc;

constexpr uint32 TickMs = 1000;
constexpr float RazNearYards = 15.0f;
constexpr float SearchYards = 100.0f;
constexpr float ZealotYards = 60.0f;    // a member in a beam from its zealot, as playerbots looks for them
constexpr Seconds StagedRespawn = 24h;  // a boss a stage has taken away stays away

static_assert(uint8(BrcPlanHook::Kind::Beam) == PlanBeam && uint8(BrcPlanHook::Kind::Karsh) == PlanKarsh &&
                  uint8(BrcPlanHook::Kind::Chain) == PlanChain && uint8(BrcPlanHook::Kind::Skull) == PlanSkull,
              "the Lib's plan kinds are playerbots' BrcPlanHook::Kind");

// Map threads, the world thread and playerbots' plan hook all reach the runs.
std::recursive_mutex observer;
std::map<uint32, Run> runs;          // the open runs, by instance
std::map<uint32, uint32> sinceTick;  // each open instance's time since its last tick

uint64 Now() { return uint64(GameTime::GetGameTimeMS().count()); }

bool Brc(Map const* map) { return map && map->GetId() == Id::Map && map->GetInstanceId() != 0; }

Run* RunOf(Map const* map)
{
    if (!Brc(map))
        return nullptr;
    auto const it = runs.find(map->GetInstanceId());
    return it == runs.end() ? nullptr : &it->second;
}

Who WhoOf(Unit const* unit) { return Who{ unit->GetGUID().GetRawValue(), unit->IsPlayer() ? 0u : unit->GetEntry() }; }

void Write(std::vector<std::string> const& lines)
{
    for (std::string const& line : lines)
        LOG_INFO("module.dojo", "{}", line);
}

// The pools with a creature spawn on map 645; the spawn data is loaded once and never changes.
std::set<uint32> const& BrcPools()
{
    static std::set<uint32> const pools = [] {
        std::set<uint32> out;
        for (auto const& [spawnId, data] : sObjectMgr->GetAllCreatureData())
            if (data.mapid == Id::Map && data.poolId)
                out.insert(data.poolId);
        return out;
    }();
    return pools;
}

// The Skullcracker and the blow it triggers.
std::set<uint32> const& SkullSpells()
{
    static std::set<uint32> const spells = [] {
        std::set<uint32> out{ Id::Skullcracker };
        if (SpellInfo const* info = sSpellMgr->GetSpellInfo(Id::Skullcracker))
            for (SpellEffectInfo const& effect : info->Effects)
                if (effect.TriggerSpell)
                    out.insert(effect.TriggerSpell);
        return out;
    }();
    return spells;
}

// The largest radius among a spell's effects.
float Reach(SpellInfo const* info)
{
    float most = 0.0f;
    if (info)
        for (SpellEffectInfo const& effect : info->Effects)
            most = std::max(most, effect.CalcRadius());
    return most;
}

// The Skullcracker blow's reach.
float SkullReach()
{
    static float const reach = [] {
        float most = 0.0f;
        for (uint32 id : SkullSpells())
            most = std::max(most, Reach(sSpellMgr->GetSpellInfo(id)));
        return most;
    }();
    return reach;
}

// Rooted as playerbots' BRC strategy reads it.
bool Rooted(Player const* player)
{
    return player->HasUnitState(UNIT_STATE_ROOT) || player->HasAuraType(SPELL_AURA_MOD_ROOT);
}

// A player's role as playerbots reads it.
Role RoleOf(Player* player)
{
    return PlayerbotAI::IsTank(player) ? Role::Tank : PlayerbotAI::IsHeal(player) ? Role::Healer : Role::Dps;
}

// Round 1: a melee player (playerbots' IsRanged false), rooted, beyond melee reach of a chain.
bool RootedMeleeFar(Player* player, Unit const* chain)
{
    return Rooted(player) && !PlayerbotAI::IsRanged(player) && !player->IsWithinMeleeRange(chain);
}

// Round 1: a held boost, cast rather than triggered: a spell named as one of playerbots' ChainBurstNames (their boost
// actions are named after the spells they cast), or a trinket's ("use trinket").
bool HeldBurst(Spell const* spell, SpellInfo const* spellInfo)
{
    if (!spell || spell->IsTriggered())
        return false;
    ItemTemplate const* proto = spell->m_CastItem ? spell->m_CastItem->GetTemplate() : nullptr;
    if (proto && proto->InventoryType == INVTYPE_TRINKET)
        return true;
    char const* const name = spellInfo->SpellName[LOCALE_enUS];
    if (!name)
        return false;
    std::string lower(name);
    std::transform(lower.begin(), lower.end(), lower.begin(), [](unsigned char c) { return char(std::tolower(c)); });
    return BrcRules::HeldForChain(lower);
}

// Round 1: how a chain's channel ended. The core's interrupt (Spell::cancel) removes a channel's aura by cancel; the
// channel running out lets it expire.
ChannelCause CauseOf(AuraRemoveMode mode)
{
    return mode == AURA_REMOVE_BY_EXPIRE   ? ChannelCause::Expired
           : mode == AURA_REMOVE_BY_CANCEL ? ChannelCause::Interrupted
                                           : ChannelCause::Other;
}

// The damage dealers alive on the map.
uint32 DpsAlive(Map* map)
{
    uint32 alive = 0;
    map->DoForAllPlayers([&](Player* player) {
        if (player->IsAlive() && RoleOf(player) == Role::Dps)
            ++alive;
    });
    return alive;
}

// Round 2: the members alive besides one who just died (the core may not have marked it dead yet).
uint32 OthersAlive(Map* map, Unit* dead)
{
    uint32 alive = 0;
    map->DoForAllPlayers([&](Player* player) {
        if (player != dead && player->IsAlive())
            ++alive;
    });
    return alive;
}

// Round 2: what the killing-blow line files a hit or a killer under: none for no attacker at all (a DoT outliving its
// caster), env for the victim itself (lava, a fall, its own spell's backlash), 0 for a player (a charmed member
// included), else the creature's entry or its owner's.
uint32 FiledOf(Unit* unit, Unit* victim)
{
    if (!unit)
        return FiledNobody;
    if (unit == victim)
        return FiledEnvironment;
    if (unit->IsPlayer())
        return 0;
    std::optional<uint32_t> owner;
    if (Unit* by = unit->GetCharmerOrOwner())
        owner = by->IsPlayer() ? 0u : by->GetEntry();
    return FiledUnder(unit->GetEntry(), owner);
}

Spot SpotOf(Unit const* unit) { return { unit->GetPositionX(), unit->GetPositionY(), unit->GetPositionZ() }; }

// Round 3: which of the five a creature is.
std::optional<Boss> BossOf(InstanceScript* script, Unit const* unit)
{
    if (script)
        for (uint32 i = 0; i < BossCount; ++i)
            if (script->GetCreature(i) == unit)
                return Boss(i);
    return std::nullopt;
}

// Round 3: a mob of the dungeon's own, neither a boss nor anything summoned.
Creature* TrashOf(InstanceScript* script, Unit* unit)
{
    Creature* mob = unit ? unit->ToCreature() : nullptr;
    return mob && mob->GetSpawnId() && !BossOf(script, mob) ? mob : nullptr;
}

// Round 3: the living trash in a fight with the party or its pets.
std::map<uint64_t, uint32> TrashFighting(Map* map, InstanceScript* script)
{
    std::map<uint64_t, uint32> fighting;
    auto const meets = [&](Unit* one) {
        for (auto const& entry : one->GetCombatManager().GetPvECombatRefs())
            if (Creature* mob = TrashOf(script, entry.second->GetOther(one)); mob && mob->IsAlive())
                fighting.emplace(mob->GetGUID().GetRawValue(), mob->GetEntry());
    };
    map->DoForAllPlayers([&](Player* player) {
        meets(player);
        for (Unit* pet : player->m_Controlled)
            if (pet && pet->IsInWorld())
                meets(pet);
    });
    return fighting;
}

// Round 3: what a member is on, its victim or else its selection.
std::pair<On, uint32_t> TargetOf(Player* player, Creature const* boss)
{
    Unit* target = player->GetVictim();
    if (!target)
        target = ObjectAccessor::GetUnit(*player, player->GetTarget());
    if (!target)
        return ReadTarget(std::nullopt);
    return ReadTarget(TargetNow{ target->GetCharmerOrOwnerPlayerOrPlayerItself() != nullptr, target == boss,
                                 target->GetEntry() });
}

// Corla's zealots, kneeling or evolved: only those she summoned, for map 645 has evolved ones of its own on patrol.
std::vector<ZealotSeen> ZealotsOf(Creature* corla)
{
    std::vector<ZealotSeen> zealots;
    for (uint32 entry : { Id::Zealot, Id::EvolvedZealot })
    {
        std::list<Creature*> found;
        corla->GetCreatureListWithEntryInGrid(found, entry, SearchYards);
        for (Creature* zealot : found)
        {
            TempSummon const* summon = zealot->ToTempSummon();
            if (!summon || summon->GetSummonerGUID() != corla->GetGUID())
                continue;
            zealots.push_back(ZealotSeen{ zealot->GetGUID().GetRawValue(), entry,
                                          zealot->IsAlive() ? double(zealot->GetHealthPct()) : 0.0, SpotOf(zealot),
                                          zealot->GetAuraCount(Id::Evolution) });
        }
    }
    return zealots;
}

// Whom Karsh attacks: his tank walks him into the lava only while it is the tank.
std::optional<VictimNow> VictimOf(Creature* karsh)
{
    Unit* victim = karsh->GetVictim();
    if (!victim)
        return std::nullopt;
    return victim->IsPlayer() ? VictimNow{ victim->GetGUID().GetRawValue() }
                              : VictimNow{ std::nullopt, victim->GetEntry() };
}

// Beauty's puppies, alive, as she is engaged. She summons them, and the map has none of its own.
std::vector<PupNow> PupsOf(Unit* beauty)
{
    std::vector<PupNow> pups;
    for (uint32 entry : Id::Pups)
    {
        std::list<Creature*> found;
        beauty->GetCreatureListWithEntryInGrid(found, entry, SearchYards);
        for (Creature* pup : found)
            if (pup->IsAlive())
                pups.push_back(PupNow{ pup->GetGUID().GetRawValue(), pup->IsInCombat() });
    }
    return pups;
}

// Round 3: a boss's pull as it stands. It only reads.
PullNow PullOf(Map* map, InstanceScript* script, Boss which)
{
    Creature* boss = script ? script->GetCreature(uint32(which)) : nullptr;
    std::optional<BossNow> seen;
    if (boss)
        seen = BossNow{ boss->GetHealthPct(), boss->IsAlive(), boss->IsInCombat(), boss->IsInEvadeMode(),
                        boss->FindCurrentSpellBySpellId(Id::Skullcracker) != nullptr,
                        script->GetBossState(uint32(which)) == DONE };
    PullNow now = ReadBoss(seen);
    for (auto const& mob : TrashFighting(map, script))
        now.trash.push_back(mob.second);
    if (boss && which == Boss::Corla)
        now.zealots = ZealotsOf(boss);
    if (boss && which == Boss::Karsh)
        now.victim = VictimOf(boss);
    map->DoForAllPlayers([&](Player* player) {
        MemberNow member{};
        member.guid = player->GetGUID().GetRawValue();
        member.role = RoleOf(player);
        member.alive = player->IsAlive();
        member.healthPct = player->GetHealthPct();
        if (player->GetMaxPower(POWER_MANA) > 0)
            member.manaPct = player->GetPowerPct(POWER_MANA);
        member.yards = boss ? double(player->GetExactDist(boss)) : -1.0;  // none to measure from: written invalid
        member.z = player->GetPositionZ();
        member.rooted = Rooted(player);
        std::tie(member.on, member.target) = TargetOf(player, boss);
        member.at = SpotOf(player);
        now.members.push_back(member);
    });
    return now;
}

// Round 3: a member at one of Corla's posts, each zealot's source the stalker nearest it, as playerbots finds it.
bool HoldsPost(Player* member)
{
    std::list<Creature*> found;
    member->GetCreatureListWithEntryInGrid(found, Id::Zealot, ZealotYards);
    std::vector<ZealotNow> zealots;
    for (Creature* zealot : found)
    {
        Creature* source = zealot->FindNearestCreature(Id::BeamSource, SearchYards);
        zealots.push_back(ZealotNow{ zealot->IsAlive(), SpotOf(zealot),
                                     source ? std::optional<Spot>(SpotOf(source)) : std::nullopt });
    }
    return ReadPost(RoleOf(member), SpotOf(member), zealots);
}

// Round 3: what cut a chain's channel short, read as its aura goes: a stun's own aura is on it before the stun stops
// its cast, and an interrupt locks the cast's school out before it cancels the cast.
std::pair<CutBy, uint32> CutOf(Unit* chain, ChannelCause cause)
{
    Unit::AuraEffectList const& stuns = chain->GetAuraEffectsByType(SPELL_AURA_MOD_STUN);
    SpellInfo const* channel = sSpellMgr->GetSpellInfo(Id::ChainsChannel);
    return ReadCut(cause, stuns.empty() ? std::nullopt : std::optional<uint32_t>(stuns.front()->GetId()),
                   channel && chain->GetSpellHistory()->IsSchoolLocked(channel->GetSchoolMask()));
}

// Round 3: dungeon-clear's later starts on this map, as its own rows have them.
std::vector<StageStart> const& StageStarts()
{
    static std::vector<StageStart> const starts = [] {
        std::vector<StageStart> out;
        for (DcTestDungeonRegistry::Row const& row : DcTestDungeonRegistry::All())
            if (row.mapId == Id::Map && DcTestDungeonRegistry::IsScenario(row))
                out.push_back(StageStart{ row.token, Spot{ row.x, row.y, row.z } });
        return out;
    }();
    return starts;
}

// The allies in Call for Help's reach already fighting as it begins: its hits put every one of them in combat before
// the cast hook runs.
std::vector<uint64_t> FightingAllies(Unit* caster, SpellInfo const* spellInfo)
{
    float const reach = Reach(spellInfo);
    std::list<Unit*> allies;
    Acore::AnyFriendlyUnitInObjectRangeCheck check(caster, caster, reach);
    Acore::UnitListSearcher<Acore::AnyFriendlyUnitInObjectRangeCheck> searcher(caster, allies, check);
    Cell::VisitObjects(caster, searcher, reach);
    std::vector<uint64_t> fighting;
    for (Unit* ally : allies)
        if (ally != caster && !ally->IsPlayer() && ally->IsInCombat())
            fighting.push_back(ally->GetGUID().GetRawValue());
    return fighting;
}

std::vector<std::string> PoolLines(Map* map)
{
    std::vector<std::string> lines;
    SpawnedPoolData const& spawns = map->GetPoolData();
    for (uint32 pool : BrcPools())
    {
        PoolTemplateData const* poolTemplate = sPoolMgr->GetPoolTemplate(pool);
        PoolLine line{ map->GetInstanceId(), pool, spawns.GetSpawnedObjects(pool),
                       poolTemplate ? poolTemplate->MaxLimit : 0, {} };
        if (PoolGroup<Creature> const* group = sPoolMgr->GetPoolCreatureGroup(pool))
            for (std::vector<PoolObject> const* members : { &group->GetExplicitlyChanced(), &group->GetEqualChanced() })
                for (PoolObject const& member : *members)
                    if (spawns.IsSpawnedObject<Creature>(member.guid))
                        if (CreatureData const* data = sObjectMgr->GetCreatureData(member.guid))
                            line.entries.push_back(data->id);
        lines.push_back(FormatPool(line));
    }
    return lines;
}

// The five encounter states and Raz's area, as the instance has them now.
std::array<uint8_t, BossCount> States(InstanceScript* script)
{
    std::array<uint8_t, BossCount> states{};
    for (uint32 i = 0; i < BossCount; ++i)
        states[i] = uint8(script ? script->GetBossState(i) : TO_BE_DECIDED);  // with no script, no pull ever starts
    return states;
}

InstanceScript* ScriptOf(Map* map)
{
    InstanceMap* instanceMap = map->ToInstanceMap();
    return instanceMap ? instanceMap->GetInstanceScript() : nullptr;
}

void Open(Map* map)
{
    uint32 const instance = map->GetInstanceId();
    if (runs.count(instance))
        return;
    std::vector<std::string> const lines = PoolLines(map);
    runs.emplace(instance, Run(instance)).first->second.Baseline(States(ScriptOf(map)));
    // The bots' plans name no instance: from here on neither run's can be told apart.
    if (runs.size() > 1)
        for (auto& open : runs)
            open.second.PlansShared();
    sinceTick[instance] = 0;
    BrcPlanHook::Plans().Clear();
    Write(lines);
}

// The run, if it was still open. The last player leaving reads the bosses a last time (a kill in the second before is
// a kill); a map unloading has no instance script to read any more.
bool Close(uint32 instance, Map* leftBy = nullptr)
{
    auto const it = runs.find(instance);
    if (it == runs.end())
        return false;
    InstanceScript* script = leftBy ? ScriptOf(leftBy) : nullptr;
    std::vector<std::string> const lines =
        leftBy ? it->second.Close(States(script), script ? script->GetData(Id::RazArea) : 0, Now())
               : it->second.Close(Now());
    runs.erase(it);
    sinceTick.erase(instance);
    Write(lines);
    return true;
}

// Rom'ogg's chains alive about him.
void SeeChains(Run& run, Unit* romogg, uint64 now)
{
    std::list<Creature*> chains;
    romogg->GetCreatureListWithEntryInGrid(chains, Id::Chain, SearchYards);
    std::optional<uint32> dpsAlive;  // a chain its aura missed comes with the damage dealers alive as the scan saw it
    for (Creature* chain : chains)
        if (chain->IsAlive())
        {
            if (!dpsAlive)
                dpsAlive = DpsAlive(romogg->GetMap());
            run.ChainUp(chain->GetGUID().GetRawValue(), now, *dpsAlive);
        }
}

// Round 1: each chain up ChainSnapMs, at the first scan after, as the living players stand about it then.
void SnapChains(Run& run, Map* map, uint64 now)
{
    for (uint64_t id : run.ChainsToSnap(now))
    {
        Creature* chain = map->GetCreature(ObjectGuid(id));
        if (!chain || !chain->IsAlive())
            continue;
        uint32 onChain = 0;
        uint32 meleeFar = 0;
        uint32 noLos = 0;
        map->DoForAllPlayers([&](Player* player) {
            if (!player->IsAlive())
                return;
            if (player->GetTarget() == chain->GetGUID() || player->GetVictim() == chain)
                ++onChain;
            if (RootedMeleeFar(player, chain))
                ++meleeFar;
            if (!player->IsWithinLOSInMap(chain))
                ++noLos;
        });
        run.ChainSnapped(id, onChain, meleeFar, noLos);
    }
}

// The chain window: what a member's cast went at. No unit is a spot on the ground, or nothing.
CastOn CastTarget(Player const* player, Unit const* target)
{
    if (!target)
        return ReadCast(std::nullopt, false);
    return ReadCast(TargetNow{ target->GetCharmerOrOwnerPlayerOrPlayerItself() != nullptr,
                               !target->IsPlayer() && target->GetEntry() == Id::Romogg, target->GetEntry() },
                    target == player);
}

// The chain window: the spell a member is casting or channelling right now, 0 for none. Its last one gone off doesn't
// tell of a heal it dies in the middle of.
uint32 CastingOf(Player const* player)
{
    std::optional<SlotNow> cast;
    std::optional<SlotNow> channel;
    if (Spell const* spell = player->GetCurrentSpell(CURRENT_GENERIC_SPELL))
        cast = SlotNow{ spell->GetSpellInfo()->Id, spell->getState() == SPELL_STATE_PREPARING };
    if (Spell const* spell = player->GetCurrentSpell(CURRENT_CHANNELED_SPELL))
        channel = SlotNow{ spell->GetSpellInfo()->Id, spell->getState() != SPELL_STATE_FINISHED };
    return ReadCasting(cast, channel);
}

// Round 1: a player's cast gone off: a rooted melee player's spell at a chain from beyond melee reach (an auto-repeat
// shot is triggered, and counts), and a held boost. The chain window: its last that was no trigger of another.
void PlayerCast(Spell* spell, Player* player, SpellInfo const* spellInfo)
{
    if (!spell)
        return;
    Unit* target = spell->m_targets.GetUnitTarget();
    bool const shot =
        target && !target->IsPlayer() && target->GetEntry() == Id::Chain && RootedMeleeFar(player, target);
    bool const burst = HeldBurst(spell, spellInfo);
    bool const own = !spell->IsTriggered();
    if (!shot && !burst && !own)
        return;
    std::lock_guard<std::recursive_mutex> guard(observer);
    Run* run = RunOf(player->FindMap());
    if (!run)
        return;
    if (shot)
        run->ChainShot(target->GetGUID().GetRawValue(), player->GetGUID().GetRawValue());
    if (burst)
        run->BurstCast(player->GetGUID().GetRawValue());
    if (own)
        run->MemberCast(player->GetGUID().GetRawValue(), spellInfo->Id, CastTarget(player, target), Now());
}

// Rom'ogg's chains while he fights, and every evolved zealot near Corla with who summoned it: only her own count (a
// backstop: the aura hook sees each evolution as it happens).
void Look(Run& run, InstanceScript* script, uint64 now)
{
    if (Creature* romogg = script->GetCreature(uint32(Boss::Romogg)); romogg && romogg->IsInCombat())
        SeeChains(run, romogg, now);
    if (Creature* corla = script->GetCreature(uint32(Boss::Corla)))
    {
        std::list<Creature*> zealots;
        corla->GetCreatureListWithEntryInGrid(zealots, Id::EvolvedZealot, SearchYards);
        for (Creature* zealot : zealots)
        {
            TempSummon const* summon = zealot->ToTempSummon();
            run.Evolved(zealot->GetGUID().GetRawValue(), summon ? summon->GetSummonerGUID().GetRawValue() : 0,
                        corla->GetGUID().GetRawValue());
        }
    }
    // Round 2: each of Obsidius' shadows' victims while he fights, in guid order.
    if (Creature* obsidius = script->GetCreature(uint32(Boss::Obsidius)); obsidius && obsidius->IsInCombat())
    {
        std::list<Creature*> found;
        obsidius->GetCreatureListWithEntryInGrid(found, Id::Shadow, SearchYards);
        std::vector<Creature*> shadows(found.begin(), found.end());
        std::sort(shadows.begin(), shadows.end(),
                  [](Creature* a, Creature* b) { return a->GetGUID().GetRawValue() < b->GetGUID().GetRawValue(); });
        std::vector<std::optional<Role>> victims;
        for (Creature* shadow : shadows)
        {
            if (!shadow->IsAlive())
                continue;
            Player* victim = shadow->GetVictim() ? shadow->GetVictim()->ToPlayer() : nullptr;
            victims.push_back(victim ? std::optional<Role>(RoleOf(victim)) : std::nullopt);
        }
        run.ShadowVictims(victims, now);
    }
}

// Round 2: a hit worked out on one of Obsidius' shadows by a member or its pet, with damage, sets off Twitchy at most.
// Before the shadows' absorb (76164 takes all of it, so OnDamage sees none) and, for melee, before the roll.
void SeeShadowHit(Unit* target, Unit* attacker, uint32 damage)
{
    if (!damage || !target || !attacker || target->IsPlayer() || target->GetEntry() != Id::Shadow ||
        !Brc(target->FindMap()))
        return;
    Player* member = attacker->GetCharmerOrOwnerPlayerOrPlayerItself();
    if (!member)
        return;
    std::lock_guard<std::recursive_mutex> guard(observer);
    if (Run* run = RunOf(target->FindMap()))
        run->ShadowStruck(attacker->GetGUID().GetRawValue(), target->GetGUID().GetRawValue(), RoleOf(member), Now());
}

// Round 3: a staged run's instance as a party that came the whole way would have left it, set again each second, since
// a boss in a grid not loaded yet comes up with it. The states come first: a boss's own reset (BossAI::_Reset) undoes a
// done one, and this puts it back within the second, before the tick reads the states.
void KeepStage(Run& run, InstanceScript* script)
{
    if (!run.StageOf())
        return;
    if (!script)
        return;
    Stage const& stage = *run.StageOf();
    for (uint32 i = 0; i < uint32(stage.focus); ++i)
        if (script->GetBossState(i) != DONE)
            script->SetBossState(i, DONE);
    if (script->GetData(Id::RazArea) < stage.razArea)
        script->SetData(Id::RazArea, stage.razArea);
    for (uint32 i = 0; i < uint32(stage.focus); ++i)
        if (Creature* boss = script->GetCreature(i); boss && boss->IsAlive() && boss->IsInWorld())
        {
            if (boss->IsAIEnabled)
                boss->AI()->SummonedCreatureDespawnAll();
            boss->DespawnOrUnsummon(0ms, StagedRespawn);
        }
}

// Round 3: each open pull as it stands, once a second: before the tick that may end it, and after it those it opened.
void SeeFights(Run& run, Map* map, InstanceScript* script, std::array<bool, BossCount>& seen, uint64 now)
{
    for (uint32 i = 0; i < BossCount; ++i)
    {
        if (seen[i] || !run.Fighting(Boss(i)))
            continue;
        seen[i] = true;
        Write(run.See(Boss(i), PullOf(map, script, Boss(i)), now));
    }
}

// The chain window: the living members as they stand, whenever the run says a reading is due. dungeon-clear's tank is
// the member that leads its run; the camp is the one it set last, for the trash before him.
void SeeWindow(Map* map)
{
    Run* run = RunOf(map);
    uint64 const now = Now();
    if (!run || !run->WindowDue(now))
        return;
    InstanceScript* script = ScriptOf(map);
    Creature* romogg = script ? script->GetCreature(uint32(Boss::Romogg)) : nullptr;
    WindowNow seen;
    map->DoForAllPlayers([&](Player* player) {
        if (!player->IsAlive())
            return;
        double const yards = romogg ? double(player->GetExactDist(romogg)) : -1.0;  // none: written invalid
        seen.members.push_back(WindowMember{ player->GetGUID().GetRawValue(), RoleOf(player), yards, SpotOf(player),
                                             Rooted(player), player->isMoving(),
                                             uint32(player->GetMotionMaster()->GetCurrentMovementGeneratorType()),
                                             CastingOf(player), std::nullopt });
        PlayerbotAI* ai = GET_PLAYERBOT_AI(player);
        if (!ai || !DcRun::Of(ai).enabled)
            return;
        DcPullContext const& pull = ai->GetAiObjectContext()->GetValue<DcPullContext&>(DcKey::PullContext)->Get();
        if (pull.HasCamp())
            seen.campYards = player->GetExactDist(pull.camp);
    });
    Write(run->Window(std::move(seen), now));
}

void Tick(Map* map, uint32 diff)
{
    Run* run = RunOf(map);
    if (!run)
        return;
    uint32& since = sinceTick[map->GetInstanceId()];
    since += diff;
    if (since < TickMs)
        return;
    since = 0;
    InstanceScript* script = ScriptOf(map);
    KeepStage(*run, script);
    std::array<uint8_t, BossCount> const states = States(script);
    uint32 const razArea = script ? script->GetData(Id::RazArea) : 0;
    Creature* raz = script ? script->GetCreature(Id::RazData) : nullptr;
    bool stallAnywhere = false;
    bool besideRaz = false;
    bool stallBesideRaz = false;
    map->DoForAllPlayers([&](Player* player) {
        PlayerbotAI* ai = GET_PLAYERBOT_AI(player);
        if (!ai || !DcRun::Of(ai).enabled)
            return;
        bool const stalled = !ai->GetAiObjectContext()->GetValue<std::string&>(DcKey::StallReason)->Get().empty();
        stallAnywhere = stallAnywhere || stalled;
        if (!raz || !raz->IsAlive() || player->GetExactDist(raz) > RazNearYards)
            return;
        besideRaz = true;
        stallBesideRaz = stallBesideRaz || stalled;
    });
    uint64 const now = Now();
    if (script)
        Look(*run, script, now);
    SnapChains(*run, map, now);
    std::set<uint64_t> standing;
    for (auto const& mob : TrashFighting(map, script))
        standing.insert(mob.first);
    run->TrashStanding(standing);
    std::array<bool, BossCount> seen{};
    SeeFights(*run, map, script, seen, now);
    if (stallAnywhere)
        run->Stalled();
    if (besideRaz)
        run->BesideRaz();
    Write(run->Tick(states, razArea, stallBesideRaz, now));
    SeeFights(*run, map, script, seen, now);
}

Plan PlanOf(BrcRules::MovePlan plan)
{
    switch (plan)
    {
        case BrcRules::MovePlan::Stay:
            return Plan::Stay;
        case BrcRules::MovePlan::Go:
            return Plan::Go;
        case BrcRules::MovePlan::NoPath:
            return Plan::NoPath;
        case BrcRules::MovePlan::Unsearched:
            return Plan::Unsearched;
        default:
            return Plan::Stuck;
    }
}

// dungeon-clear's test runs come one at a time; with no run open, or two, a plan is nobody's.
// Round 1: a chain plan comes with its bot's role, for the healers' heal breaks.
void OnPlan(uint64_t bot, BrcPlanHook::Kind kind, BrcRules::MovePlan from, BrcRules::MovePlan to)
{
    Role role = Role::Dps;
    if (kind == BrcPlanHook::Kind::Chain)
        if (Player* player = ObjectAccessor::FindPlayer(ObjectGuid(bot)))
            role = RoleOf(player);
    std::lock_guard<std::recursive_mutex> guard(observer);
    if (runs.size() == 1)
        runs.begin()->second.PlanChanged(bot, uint8(kind), PlanOf(from), PlanOf(to), Now(), role);
}

class BrcMaps : public AllMapScript
{
public:
    BrcMaps() : AllMapScript("DojoBrcMaps", {ALLMAPHOOK_ON_DESTROY_MAP, ALLMAPHOOK_ON_MAP_UPDATE,
        ALLMAPHOOK_ON_PLAYER_ENTER_ALL, ALLMAPHOOK_ON_PLAYER_LEAVE_ALL}) { }
    // An instance nobody enters (made, then the player sent home) opens no span.
    void OnPlayerEnterAll(Map* map, Player* player) override
    {
        if (!Brc(map))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        Open(map);
        if (Run* run = RunOf(map))
        {
            Write(run->Arrived(StageStarts(), SpotOf(player)));
            run->Entered(player->GetGUID().GetRawValue(), player->GetLevel(),
                         sObjectMgr->GetXPForLevel(player->GetLevel()), sWorld->getIntConfig(CONFIG_MAX_PLAYER_LEVEL));
        }
    }
    void OnPlayerLeaveAll(Map* map, Player* player) override
    {
        if (!Brc(map))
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
        if (!Brc(map))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        uint32 const instance = map->GetInstanceId();
        if (Close(instance))
            LOG_WARN("module.dojo", "Blackrock Caverns instance {} unloaded with its run still open; closed it then",
                     instance);
    }
    void OnMapUpdate(Map* map, uint32 diff) override
    {
        if (!Brc(map))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        SeeWindow(map);
        Tick(map, diff);
    }
};

class BrcUnits : public UnitScript
{
public:
    BrcUnits() : UnitScript("DojoBrcUnits", true, {UNITHOOK_ON_DAMAGE, UNITHOOK_MODIFY_SPELL_DAMAGE_TAKEN,
        UNITHOOK_ON_AURA_APPLY, UNITHOOK_ON_AURA_REMOVE, UNITHOOK_ON_UNIT_DEATH, UNITHOOK_MODIFY_MELEE_DAMAGE,
        UNITHOOK_MODIFY_PERIODIC_DAMAGE_AURAS_TICK, UNITHOOK_ON_HEAL, UNITHOOK_ON_UNIT_ENTER_COMBAT}) { }
    // Round 2: the kind of hit an attacker is landing on a member (or on Rom'ogg, for the chain window), before its
    // damage (OnDamage) lands, in the same game-time ms; a miss or a fully absorbed hit lands nothing, and its tag is
    // never taken.
    static void PreHit(Unit* target, Unit* attacker, BlowKind kind, uint32 spell)
    {
        if (!target || (!target->IsPlayer() && target->GetEntry() != Id::Romogg) || !Brc(target->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(target->FindMap()))
            run->PreHit(target->GetGUID().GetRawValue(), attacker ? attacker->GetGUID().GetRawValue() : 0, kind, spell,
                        Now());
    }
    // Round 2: a later boss's spell worked out on a member, for its counters.
    static void LaterHit(Unit* target, Unit* attacker, SpellInfo const* spellInfo, uint32 damage)
    {
        Player* member = target ? target->ToPlayer() : nullptr;
        if (!member || !spellInfo || !CountsLaterSpell(spellInfo->Id) || !Brc(member->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(member->FindMap()))
            run->LaterSpellHit(spellInfo->Id, attacker ? attacker->GetGUID().GetRawValue() : 0, RoleOf(member),
                               member->GetGUID().GetRawValue(), damage);
    }
    void ModifyMeleeDamage(Unit* target, Unit* attacker, uint32& damage) override
    {
        if (damage)
            PreHit(target, attacker, BlowKind::Melee, 0);
        SeeShadowHit(target, attacker, damage);  // once per damage part: the Lib counts one per ms
    }
    void ModifyPeriodicDamageAurasTick(Unit* target, Unit* attacker, uint32& damage, SpellInfo const* spellInfo) override
    {
        if (damage && spellInfo)
            PreHit(target, attacker, BlowKind::Dot, spellInfo->Id);
        LaterHit(target, attacker, spellInfo, damage);
        SeeShadowHit(target, attacker, damage);
    }
    // A heal landed on a member. The core runs ModifyPeriodicDamageAurasTick for a heal tick as well, and DealHeal
    // calls this on every heal path, healer then receiver, after ModifyHealth and whatever it gave (a full overheal's
    // gain is 0), so that tick's tag goes first; then the health it gave counts.
    void OnHeal(Unit* healer, Unit* receiver, uint32& gain) override
    {
        if (!receiver || !receiver->IsPlayer() || !Brc(receiver->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(receiver->FindMap()))
        {
            run->HealLanded(receiver->GetGUID().GetRawValue(), healer ? healer->GetGUID().GetRawValue() : 0);
            if (gain)
                run->Healed(receiver->GetGUID().GetRawValue(), gain, Now());
        }
    }
    // Round 3: a creature engaging, once a fight. A boss's own engage, to the ms; else a puppy or a trash mob joining.
    void OnUnitEnterCombat(Unit* unit, Unit* /*victim*/) override
    {
        if (!unit || unit->IsPlayer() || !Brc(unit->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        Run* run = RunOf(unit->FindMap());
        if (!run)
            return;
        InstanceScript* script = ScriptOf(unit->GetMap());
        if (std::optional<Boss> const boss = BossOf(script, unit))
        {
            run->BossFights(*boss, Now());
            if (*boss == Boss::Beauty)  // the core comes here after her own script has called them into the fight
                run->PupsAtEngage(PupsOf(unit), Now());
        }
        else if (IsPup(unit->GetEntry()))
            run->PupFights(unit->GetGUID().GetRawValue());
        else if (Creature* mob = TrashOf(script, unit))
            run->TrashFights(mob->GetGUID().GetRawValue(), mob->GetSpawnId(), mob->GetEntry(), Now());
    }
    void OnDamage(Unit* attacker, Unit* victim, uint32& damage) override
    {
        if (!damage || !victim || !Brc(victim->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        Run* run = RunOf(victim->FindMap());
        if (!run)
            return;
        if (!victim->IsPlayer())
        {
            Player* player = attacker ? attacker->GetCharmerOrOwnerPlayerOrPlayerItself() : nullptr;
            if (!player)
                return;
            // Round 0: a chain's damage as it lands, a pet's its owner's.
            if (victim->GetEntry() == Id::Chain)
                run->ChainDamaged(victim->GetGUID().GetRawValue(), player->GetGUID().GetRawValue(), RoleOf(player),
                                  damage, Now(), attacker != player);
            else if (victim->GetEntry() == Id::Romogg)  // a pet's, a guardian's and a totem's with its own entry
                run->Spilled(victim->GetGUID().GetRawValue(), attacker->GetGUID().GetRawValue(),
                             player->GetGUID().GetRawValue(), RoleOf(player),
                             attacker != player ? attacker->GetEntry() : 0, damage, Now());
            else if (victim->GetEntry() == Id::Runty)
                run->RuntyHit();
            else if (Creature* mob = TrashOf(ScriptOf(victim->GetMap()), victim))  // round 3: what may have started it
                run->TrashHit(mob->GetGUID().GetRawValue(), Now());
            return;
        }
        run->Damaged(victim->GetGUID().GetRawValue(), attacker ? attacker->GetGUID().GetRawValue() : 0,
                     FiledOf(attacker, victim), damage, victim->GetHealth(), Now());
        if (PlayerbotAI::IsTank(victim->ToPlayer()))
            run->TankDamage(damage, victim->GetHealth(), victim->GetMaxHealth());
    }
    void ModifySpellDamageTaken(Unit* target, Unit* attacker, int32& damage, SpellInfo const* spellInfo) override
    {
        if (damage > 0 && spellInfo)
            PreHit(target, attacker, BlowKind::Spell, spellInfo->Id);
        LaterHit(target, attacker, spellInfo, damage > 0 ? uint32(damage) : 0);
        SeeShadowHit(target, attacker, damage > 0 ? uint32(damage) : 0);
        if (damage <= 0 || !target || !target->IsPlayer() || !spellInfo || !Brc(target->FindMap()) ||
            !SkullSpells().count(spellInfo->Id))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(target->FindMap()))
        {
            // Before armour, block, resilience and absorbs: OnDamage has the damage that lands, the landed line its
            // kills. Yards 3D, centre to centre, as the blow's area check.
            Player* player = target->ToPlayer();
            double const yards = attacker ? double(target->GetExactDist(attacker)) : -1.0;  // none: written invalid
            Write(run->SkullHit(player->GetGUID().GetRawValue(), RoleOf(player), yards, Rooted(player), uint32(damage),
                                target->GetHealth(), target->GetMaxHealth(), Now()));
        }
    }
    void OnAuraApply(Unit* unit, Aura* aura) override
    {
        if (!unit || !aura || !Brc(unit->FindMap()))
            return;
        std::vector<int32> amounts;
        for (uint8 i = 0; i < MAX_SPELL_EFFECTS; ++i)
            if (AuraEffect const* effect = aura->GetEffect(i))
                amounts.push_back(effect->GetAmount());
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(unit->FindMap()))
        {
            // Round 0: a chain is up at its channel, applied as it is summoned.
            if (!unit->IsPlayer() && unit->GetEntry() == Id::Chain && aura->GetId() == Id::ChainsChannel)
                run->ChainUp(unit->GetGUID().GetRawValue(), Now(), DpsAlive(unit->GetMap()), true);
            Player* member = unit->ToPlayer();
            bool const atPost = member && aura->GetId() == Id::Evolution && HoldsPost(member);
            Write(run->AuraApplied(WhoOf(unit), aura->GetId(), aura->GetStackAmount(), amounts, Now(),
                                   aura->GetSpellInfo()->StackAmount, atPost, SpotOf(unit)));
            if (member && CountsMemberAura(aura->GetId()))  // round 2: the later bosses' auras on members
                run->MemberAura(aura->GetId(), RoleOf(member), aura->GetStackAmount());
        }
    }
    void OnAuraRemove(Unit* unit, AuraApplication* application, AuraRemoveMode mode) override
    {
        if (!unit || !application || !application->GetBase() || !Brc(unit->FindMap()))
            return;
        Aura const* aura = application->GetBase();
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(unit->FindMap()))
        {
            if (!unit->IsPlayer() && unit->GetEntry() == Id::Chain && aura->GetId() == Id::ChainsChannel)
            {
                // a death's end comes first
                std::pair<CutBy, uint32> const cut = CutOf(unit, CauseOf(mode));
                run->ChainChannelEnded(unit->GetGUID().GetRawValue(), Now(), CauseOf(mode), cut.first, cut.second);
            }
            // Round 2: a player's root ending, and how far from Rom'ogg it stands then (3D, as the blow's yards).
            if (unit->IsPlayer() && aura->GetSpellInfo()->HasAura(SPELL_AURA_MOD_ROOT))
            {
                InstanceScript* script = unit->GetInstanceScript();
                Creature* romogg = script ? script->GetCreature(uint32(Boss::Romogg)) : nullptr;
                run->RootDropped(unit->GetGUID().GetRawValue(), romogg ? double(unit->GetExactDist(romogg)) : -1.0,
                                 Now(), mode == AURA_REMOVE_BY_DEATH);
            }
            run->AuraRemoved(WhoOf(unit), aura->GetId(), aura->GetStackAmount(), mode == AURA_REMOVE_BY_EXPIRE, Now());
        }
    }
    void OnUnitDeath(Unit* unit, Unit* killer) override
    {
        if (!unit || !Brc(unit->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(unit->FindMap()))
        {
            if (!unit->IsPlayer() && unit->GetEntry() == Id::Romogg)
                SeeChains(*run, unit, Now());  // a chain raised in his last second
            if (Player* player = unit->ToPlayer())  // round 2: its killing-blow line, before the death is counted
                Write(run->MemberDied(player->GetGUID().GetRawValue(), RoleOf(player),
                                      killer ? std::optional<uint32_t>(FiledOf(killer, unit)) : std::nullopt,
                                      OthersAlive(unit->GetMap(), unit), Now()));
            if (Creature* mob = TrashOf(ScriptOf(unit->GetMap()), unit))
                run->TrashDied(mob->GetGUID().GetRawValue(), Now());
            if (IsPup(unit->GetEntry()))
                run->PupDied(Now());
            run->Died(WhoOf(unit), Now());
        }
    }
};

class BrcSpells : public AllSpellScript
{
public:
    BrcSpells() : AllSpellScript("DojoBrcSpells", {ALLSPELLHOOK_ON_CAST, ALLSPELLHOOK_ON_CAST_CANCEL,
        ALLSPELLHOOK_ON_PREPARE}) { }
    void OnSpellCast(Spell* spell, Unit* caster, SpellInfo const* spellInfo, bool /*skipCheck*/) override
    {
        if (!caster || !spellInfo || !Brc(caster->FindMap()))
            return;
        if (Player* player = caster->ToPlayer())
        {
            PlayerCast(spell, player, spellInfo);
            return;
        }
        std::lock_guard<std::recursive_mutex> guard(observer);
        Run* run = RunOf(caster->FindMap());
        if (!run)
            return;
        run->Cast(caster->GetEntry(), spellInfo->Id, Now());
        // Call for Help has gone off: the allies it hit (its targets are chosen before this hook, its hits done).
        if (spell && caster->GetEntry() == Id::Romogg && spellInfo->Id == Id::CallForHelp)
        {
            std::vector<uint64_t> hit;
            for (TargetInfo const& target : *spell->GetUniqueTargetInfo())
                if (target.missCondition == SPELL_MISS_NONE && target.targetGUID != caster->GetGUID() &&
                    !target.targetGUID.IsPlayer())
                    hit.push_back(target.targetGUID.GetRawValue());
            run->CallForHelpHit(hit);
        }
        // The Skullcracker has gone off: its blow (cast at its launch) is done, its hits and their deaths in.
        if (caster->GetEntry() == Id::Romogg && spellInfo->Id == Id::Skullcracker)
        {
            std::vector<LandedPlayer> players;
            caster->GetMap()->DoForAllPlayers([&](Player* player) {
                players.push_back(LandedPlayer{ player->GetGUID().GetRawValue(), player->IsAlive(),
                                                double(player->GetExactDist(caster)), Rooted(player) });
            });
            Write(run->SkullcrackerLanded(players, SkullReach(), Now()));
            Write(run->See(Boss::Romogg, PullOf(caster->GetMap(), ScriptOf(caster->GetMap()), Boss::Romogg), Now(),
                           At::Blow));
        }
        // Beauty's roar has gone off. It is instant, so its fears are on, or were resisted.
        if (spellInfo->Id == Id::TerrifyingRoar)
        {
            std::vector<RoarMember> members;
            caster->GetMap()->DoForAllPlayers([&](Player* player) {
                members.push_back(RoarMember{ RoleOf(player), player->IsAlive(),
                                              player->HasAura(Id::TerrifyingRoar) });
            });
            Write(run->Roared(members, Now()));
        }
    }
    // Round 0: Call for Help and the Skullcracker as Rom'ogg begins them; and Dark Command as Corla does, since one
    // that is kicked never goes off.
    void OnSpellPrepare(Spell* /*spell*/, Unit* caster, SpellInfo const* spellInfo) override
    {
        if (!caster || !spellInfo || caster->IsPlayer())
            return;
        bool const corlas = caster->GetEntry() == Id::Corla && spellInfo->Id == Id::DarkCommand;
        bool const romoggs = caster->GetEntry() == Id::Romogg &&
                             (spellInfo->Id == Id::CallForHelp || spellInfo->Id == Id::Skullcracker);
        if ((!corlas && !romoggs) || !Brc(caster->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        Run* run = RunOf(caster->FindMap());
        if (!run)
            return;
        if (corlas)
        {
            run->DarkCommandBegins();
            return;
        }
        if (spellInfo->Id == Id::CallForHelp)
        {
            run->CallForHelpBegins(FightingAllies(caster, spellInfo), Now());
            return;
        }
        uint32 chainsUp = 0;
        std::list<Creature*> chains;
        caster->GetCreatureListWithEntryInGrid(chains, Id::Chain, SearchYards);
        for (Creature* chain : chains)
            if (chain->IsAlive())
                ++chainsUp;
        uint32 alive = 0;
        uint32 inReach = 0;
        uint32 rooted = 0;
        uint32 inDanger = 0;
        float const reach = SkullReach();
        caster->GetMap()->DoForAllPlayers([&](Player* player) {
            if (!player->IsAlive())
                return;
            ++alive;
            if (player->GetExactDist2d(caster) < BotDangerYards)  // the bots' zone, 2D as playerbots reads it
                ++inDanger;
            if (player->GetExactDist(caster) > reach)  // the blow's, 3D as the core's area check
                return;
            ++inReach;
            if (Rooted(player))
                ++rooted;
        });
        Write(run->SkullcrackerBegins(chainsUp, alive, inReach, rooted, inDanger, Now()));
        Write(run->See(Boss::Romogg, PullOf(caster->GetMap(), ScriptOf(caster->GetMap()), Boss::Romogg), Now(),
                       At::Cast));
    }
    // Dark Command (shadow) cut short by a kick: an interrupt locks the cast's school out before it cancels the cast
    // (Spell::EffectInterruptCast), so the lockout tells a kick from an evade, a death or Corla's other ends.
    void OnSpellCastCancel(Spell* /*spell*/, Unit* caster, SpellInfo const* spellInfo, bool /*bySelf*/) override
    {
        if (!caster || !spellInfo || caster->IsPlayer() || caster->GetEntry() != Id::Corla ||
            spellInfo->Id != Id::DarkCommand || !Brc(caster->FindMap()) ||
            !caster->GetSpellHistory()->IsSchoolLocked(SPELL_SCHOOL_MASK_SHADOW))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(caster->FindMap()))
            run->Interrupted(caster->GetEntry(), spellInfo->Id);
    }
};

// S5: the kill XP each player in a run is given. The hook comes just before Player::GiveXP, which still drops the XP of
// a dead player, one who gains none, a kill nobody tagged and a player at the cap; those are left out here too.
class BrcXp : public PlayerScript
{
public:
    BrcXp() : PlayerScript("DojoBrcXp", {PLAYERHOOK_ON_GIVE_EXP, PLAYERHOOK_ON_REWARD_KILL_REWARDER}) { }
    // The group's rate for this kill, just before its XP: G10's share of five needs it. Read, never written.
    void OnPlayerRewardKillRewarder(Player* player, KillRewarder* /*rewarder*/, bool /*isDungeon*/,
        float& rate) override
    {
        if (!player || !Brc(player->FindMap()))
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(player->FindMap()))
            run->KillRate(player->GetGUID().GetRawValue(), rate);
    }
    void OnPlayerGiveXP(Player* player, uint32& amount, Unit* victim, uint8 xpSource) override
    {
        if (xpSource != XPSOURCE_KILL || !amount || !player || !Brc(player->FindMap()) || !player->IsAlive() ||
            player->HasPlayerFlag(PLAYER_FLAGS_NO_XP_GAIN) ||
            player->GetLevel() >= sWorld->getIntConfig(CONFIG_MAX_PLAYER_LEVEL))
            return;
        if (victim && victim->IsCreature() && !victim->ToCreature()->hasLootRecipient())
            return;
        std::lock_guard<std::recursive_mutex> guard(observer);
        if (Run* run = RunOf(player->FindMap()))
        {
            // Rule D: this kill paid the party; whoever is dead at it, or on its way out of the world, got none of it.
            if (victim)
            {
                std::set<uint64_t> alive;
                player->GetMap()->DoForAllPlayers([&](Player* member) {
                    if (member->IsInWorld() && member->IsAlive())
                        alive.insert(member->GetGUID().GetRawValue());
                });
                run->PaidKill(victim->GetGUID().GetRawValue(), alive);
            }
            run->XpGained(player->GetGUID().GetRawValue(), amount);
        }
    }
};
}  // namespace

void AddSC_dojo_brc()
{
    new BrcMaps();
    new BrcUnits();
    new BrcSpells();
    new BrcXp();
    BrcPlanHook::Plans().SetObserver(&OnPlan);
}
#else
void AddSC_dojo_brc() { }
#endif
#else
void AddSC_dojo_brc() { }
#endif
