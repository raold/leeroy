// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#include "DojoVortexPinnacleStimulus.h"
#if DOJO_TRAINING_BUILD
#if defined(DOJO_OFFLINE_ACCEPTANCE) && DOJO_OFFLINE_ACCEPTANCE
// The Vortex Pinnacle gate's stimuli (Task 9, task9-stim-design.md and the PM's rulings of 2026-12-24), each run by the
// human fixture, Dojomaster, in a normal instance of map 657 under mod-leeroy's instance script, driven from the world
// thread one tick at a time along its plan (DojoVortexPinnacleStim.h's PlanOf):
//   quickkill     S4: one boss killed on the first tick the fixture holds the boss's whole aura list, and what is left
//                 of the list one second later.
//   wipe          S1-S3: the fixture killed in the pull, then the watch: the boss back, his copies alive; then a kill.
//   restart-prep  S5: one of the boss's trash killed before him and one after him, the fixture logged out inside.
//   restart       S5: after the worldserver restarted, who was moved and which trash stands, then the leg's trigger.
//   box           S10: the fixture in each island's catch box with the box's trigger sent, then a playerbot without.
//   gale          S8: a playerbot at up to five spots in the Howling Gales' reach.
//   followers     S7: 30004 sent with four playerbots behind the fixture, while Ertan lives and after his death.
// Each reading ends in its dojo_vp_stim line and each plan step in one dojo_vp_step line (R11), timeout when it gave
// up. A fault before a stimulus's setup is over is its own: the step's line and a named failure, so no data. After it
// every way out writes the reading's line, na for what never happened (Lost). A mark at a stimulus's start and one at
// its end bound its span of the server's log for the runner (Mark). Every stimulus but the prep sends the fixture home
// to map 0 and unbinds it from map 657, so the next one enters a fresh instance. The fixture plays with its GM mode
// off: the instance's poll leaves game masters alone.
#include "DojoDungeon.h"
#include "DojoHuman.h"
#include "DojoRaid.h"
#include "DojoRuntime.h"
#include "DojoTottStim.h"
#include "DojoVortexPinnacle.h"
#include "DojoVortexPinnacleRun.h"
#include "DojoVortexPinnacleStim.h"
#include "VortexPinnacle/Boss.h"
#include "ALEScript.h"
#include "AccountMgr.h"
#include "AllCreatureScript.h"
#include "AllSpellScript.h"
#include "AreaTriggerScript.h"
#include "CharacterCache.h"
#include "Chat.h"
#include "CommandScript.h"
#include "Creature.h"
#include "GameTime.h"
#include "GlobalScript.h"
#include "Group.h"
#include "GroupMgr.h"
#include "InstanceMapScript.h"
#include "InstanceSaveMgr.h"
#include "InstanceScript.h"
#include "Log.h"
#include "Map.h"
#include "ObjectAccessor.h"
#include "ObjectMgr.h"
#include "Opcodes.h"
#include "PathGenerator.h"
#include "Player.h"
#include "PlayerScript.h"
#include "PlayerbotAI.h"
#include "PlayerbotAIConfig.h"
#include "PlayerbotMgr.h"
#include "Playerbots.h"
#include "ScriptMgr.h"
#include "Spell.h"
#include "SpellInfo.h"
#include "SpellMgr.h"
#include "TypeContainerVisitor.h"
#include "UnitScript.h"
#include "World.h"
#include "WorldPacket.h"
#include "WorldScript.h"
#include "WorldSession.h"
#include <nlohmann/json.hpp>
#include <algorithm>
#include <array>
#include <atomic>
#include <cmath>
#include <mutex>
#include <optional>
#include <set>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace
{
using nlohmann::json;
using namespace Acore::ChatCommands;
namespace S = Dojo::VortexPinnacleStim;
namespace V = Dojo::VortexPinnacle;
namespace T = Dojo::TottStim;
namespace L = Leeroy::VortexPinnacle;
using V::Boss;

static_assert(uint32(Boss::Ertan) == L::DATA_GRAND_VIZIER_ERTAN && uint32(Boss::Altairus) == L::DATA_ALTAIRUS &&
              uint32(Boss::Asaad) == L::DATA_ASAAD && uint32(L::ENCOUNTER_COUNT) == V::BossCount);
static_assert(uint8(L::Island::Entrance) == uint8(V::Island::A) && uint8(L::Island::Altairus) == uint8(V::Island::B) &&
              uint8(L::Island::Asaad) == uint8(V::Island::C));
static_assert(uint8(L::GalePhase::Quiet) == uint8(V::Phase::Quiet) && uint8(L::GalePhase::Weak) ==
              uint8(V::Phase::Weak) && uint8(L::GalePhase::Strong) == uint8(V::Phase::Strong));
static_assert(S::TrashStar == 45932 && S::TrashSkyfall == uint32(L::NPC_SKYFALL));

constexpr char const* FixtureName = "Dojomaster";
constexpr uint32 FixtureLevel = 80;
constexpr uint32 EntranceTrigger = 6612;      // the portal room's niche, into map 657
constexpr uint32 LegToAltairus = 30004;       // the slipstream Ertan's death opens
constexpr uint32 LegToAsaad = 30005;          // the slipstream Altairus's death opens
constexpr uint32 SupremacyChannel = 86930;    // Asaad's channel while his Supremacy of the Storm strikes
constexpr uint32 EnterMs = 30000;             // the far teleport into map 657
constexpr uint32 HomeMs = 30000;              // the far teleport home
constexpr uint32 PartyMs = 30000;             // the playerbots logged in, and later teleported
constexpr uint64 ArriveWaitMs = 5000;         // a placement's near teleport acknowledged (DojoHuman's ticks)
constexpr uint64 AttackableWaitMs = 10000;    // a settled boss still not attackable, past its settle
constexpr uint64 ForceAfterMs = 3000;         // a pull nobody answered by proximity is forced
constexpr uint64 EngageWaitMs = 10000;        // the boss in his fight after the pull
constexpr uint64 AurasAfterMs = 1000;         // S4: from the kill to auras_left
constexpr uint64 VortexHopMs = 2000;          // S4: Ertan's fixture put on another of his vortices
constexpr uint64 LateReadMs = 5000;           // S5: from the late death to whether it is due back
constexpr uint32 CarryMax = 500;              // the longest word the runner hands on (stim.py's CARRY_MAX)
constexpr uint64 ReadAfterMs = 5000;          // S5: from the entry to the reading
constexpr uint64 LandWaitMs = 10000;          // S5: from the leg's trigger to the landing
constexpr uint64 BoxWaitMs = 10000;           // S10: a placement's catch, past the judge's 5 s
constexpr uint64 GaleWaitMs = 20000;          // S8: a gale that stays quiet
constexpr uint64 SpotWaitMs = 15000;          // S8: a spot's gust, and its catch, past the judge's 10 s
constexpr uint64 BlockedWatchMs = 10000;      // S7: the watch after the first trigger
constexpr uint64 GatherWaitMs = 15000;        // S7: the four back at the slipstream after Ertan's death
constexpr uint64 FollowWaitMs = 60000;        // S7: all four on B, past the judge's 30 s
constexpr float NearYards = 4.0f;
constexpr float FieldYards = 60.0f;           // from Asaad to his Grounding Field, and from Ertan to a vortex
constexpr float FieldClearYards = 16;         // S3: from the field's middle, outside the chosen trio's triangle
constexpr float FloorYards = 10.0f;           // no floor within this many below: over the void, as the observer reads
constexpr float SpotYards = 1.0f;             // a teleport this close to a point goes to it
constexpr float BehindYards = 30.0f;          // S7: the four this far along the way to the slipstream
constexpr float GatherYards = 30.0f;          // S7: each of the four this close to the fixture
constexpr float Pi = 3.14159265f;
constexpr std::array<Boss, V::BossCount> Bosses = { Boss::Ertan, Boss::Altairus, Boss::Asaad };
constexpr std::array<uint32, 3> CatchTriggers = { 6477, 6652, 6663 };  // S10's boxes, one under each island
constexpr std::array<char const*, 4> FollowerNames = { "Dojotank", "Dojoheala", "Dojodpsa", "Dojodpsb" };
constexpr char const* MemberName = "Dojodpsa";  // S8's and S10's
Position const HomePoint(-8833.0f, 626.0f, 94.0f, 0.f);  // map 0: where the fixture's preparation leaves him

using SpawnRef = std::pair<ObjectGuid::LowType, CreatureData const*>;

uint32 LegTrigger(Boss point) { return point == Boss::Ertan ? LegToAltairus : LegToAsaad; }

uint32 BossEntry(Boss boss)
{
    switch (boss)
    {
        case Boss::Ertan: return L::BOSS_GRAND_VIZIER_ERTAN;
        case Boss::Altairus: return L::BOSS_ALTAIRUS;
        case Boss::Asaad: return L::BOSS_ASAAD;
    }
    return 0;
}

// The three bosses' rows, read once: the world database's spawns do not change while the world runs.
std::array<std::vector<SpawnRef>, V::BossCount> const& BossRows()
{
    static std::array<std::vector<SpawnRef>, V::BossCount> const rows = [] {
        std::array<std::vector<SpawnRef>, V::BossCount> found;
        for (auto const& [spawnId, data] : sObjectMgr->GetAllCreatureData())
            for (Boss boss : Bosses)
                if (data.mapid == L::MapId && data.id == BossEntry(boss))
                    found[std::size_t(boss)].emplace_back(spawnId, &data);
        return found;
    }();
    return rows;
}

// Why the world cannot hold the stimuli: map 657's instance script, the rows they use, the islands' hulls (empty until
// the navmesh run) and the triggers they take, each catch box's with a script of its own.
std::string DataRefusal()
{
    InstanceTemplate const* instance = sObjectMgr->GetInstanceTemplate(L::MapId);
    if (!instance || !instance->ScriptId || sObjectMgr->GetScriptName(instance->ScriptId) != L::ScriptName ||
        !ScriptRegistry<InstanceMapScript>::GetScriptById(instance->ScriptId))
        return "vp_script_unresolved";
    for (std::vector<SpawnRef> const& rows : BossRows())
        if (rows.size() != 1)
            return "vp_spawns_missing";
    for (uint32 group : L::TrashGroups)
        if (auto const [first, last] = sObjectMgr->GetSpawnDataForGroup(group); first == last)
            return "vp_spawns_missing";
    for (uint32 spawnId : L::HowlingGaleSpawns)
        if (CreatureData const* row = sObjectMgr->GetCreatureData(spawnId);
            !row || row->mapid != L::MapId || row->id != L::NPC_HOWLING_GALE)
            return "vp_spawns_missing";
    if (L::HullEntrance.empty() || L::HullAltairus.empty() || L::HullAsaad.empty())
        return "vp_hulls_missing";
    for (uint32 id : CatchTriggers)
        if (AreaTrigger const* at = sObjectMgr->GetAreaTrigger(id); !at || at->map != L::MapId ||
            !L::IslandOfCatchTrigger(id) ||
            !ScriptRegistry<AreaTriggerScript>::GetScriptById(sObjectMgr->GetAreaTriggerScriptId(id)))
            return "trigger_missing";
    for (uint32 id : { LegToAltairus, LegToAsaad })
        if (AreaTrigger const* at = sObjectMgr->GetAreaTrigger(id); !at || at->map != L::MapId ||
            !sObjectMgr->GetAreaTriggerTeleport(id))
            return "trigger_missing";
    AreaTriggerTeleport const* in = sObjectMgr->GetAreaTriggerTeleport(EntranceTrigger);
    if (!in || in->target_mapId != L::MapId)
        return "trigger_missing";
    return {};
}

uint64 Now() { return uint64(GameTime::GetGameTimeMS().count()); }

InstanceScript* ScriptOf(Map* map)
{
    InstanceMap* instance = map ? map->ToInstanceMap() : nullptr;
    return instance ? instance->GetInstanceScript() : nullptr;
}

// A creature of this spawn id in the world, a living one first: a dead one's object stays until its corpse decays.
Creature* BySpawn(Map* map, ObjectGuid::LowType spawnId)
{
    Creature* found = nullptr;
    auto const range = map->GetCreatureBySpawnIdStore().equal_range(spawnId);
    for (auto it = range.first; it != range.second; ++it)
        if (it->second && it->second->IsInWorld() && (!found || it->second->IsAlive()))
            found = it->second;
    return found;
}

// The boss in this instance, his grid loaded first.
Creature* BossOf(Map* map, Boss boss)
{
    SpawnRef const& row = BossRows()[std::size_t(boss)].front();
    map->LoadGrid(row.second->posX, row.second->posY);
    return BySpawn(map, row.first);
}

// Where a boss stands and comes back to: his row.
Position Spot(Boss boss)
{
    CreatureData const* row = BossRows()[std::size_t(boss)].front().second;
    return Position(row->posX, row->posY, row->posZ, row->orientation);
}

bool Attackable(Creature* c)
{
    return c && c->IsAlive() && !c->HasUnitFlag(UNIT_FLAG_NOT_SELECTABLE) && !c->IsImmuneToPC() &&
        !c->IsInEvadeMode();
}

bool InFight(Creature* c) { return c && c->IsAlive() && !c->IsInEvadeMode(); }

// A boss's trash group in this instance, every grid of its rows loaded first: one with no creature left is dead.
std::vector<S::GroupCreature> GroupOf(Map* map, Boss boss)
{
    std::vector<S::GroupCreature> group;
    auto const [first, last] = sObjectMgr->GetSpawnDataForGroup(L::TrashGroups[std::size_t(boss)]);
    for (auto it = first; it != last; ++it)
    {
        SpawnData const* data = it->second;
        if (data->type != SPAWN_TYPE_CREATURE)
            continue;
        map->LoadGrid(data->posX, data->posY);
        CreatureData const* row = sObjectMgr->GetCreatureData(data->spawnId);
        Creature* creature = BySpawn(map, data->spawnId);
        group.push_back({ uint32(data->spawnId), row ? row->id : 0, creature && creature->IsAlive() });
    }
    return group;
}

// The observer's rule (DojoVortexPinnacleRun.h): a dead creature is due back when it stands again, has no respawn
// saved, or has one nearer than a day.
bool DueBack(Map* map, uint32 spawnId)
{
    if (Creature* creature = BySpawn(map, spawnId); creature && creature->IsAlive())
        return true;
    time_t const respawn = map->GetCreatureRespawnTime(spawnId);
    return !respawn || respawn < GameTime::GetGameTime().count() + time_t(V::RespawnDueS);
}

// The living creatures of an entry in the map, wherever their grid, from its object store; `skip` leaves one out.
struct CopyWorker
{
    uint32 entry = 0;
    ObjectGuid skip;
    uint32 count = 0;

    void Visit(std::unordered_map<ObjectGuid, Creature*>& creatures)
    {
        for (auto const& [guid, c] : creatures)
            if (guid != skip && c->IsInWorld() && c->IsAlive() && c->GetEntry() == entry)
                ++count;
    }

    template<class Other>
    void Visit(std::unordered_map<ObjectGuid, Other*>&) { }
};

uint32 Copies(Map* map, uint32 entry, ObjectGuid skip = ObjectGuid::Empty)
{
    CopyWorker worker;
    worker.entry = entry;
    worker.skip = skip;
    TypeContainerVisitor<CopyWorker, MapStoredObjectTypesContainer> visitor(worker);
    visitor.Visit(map->GetObjectsStore());
    return worker.count;
}

std::optional<V::Island> Ours(std::optional<L::Island> island)
{
    return island ? std::optional<V::Island>(V::Island(uint8(*island))) : std::nullopt;
}

// The island whose hull a member stands in, whatever its height.
std::optional<V::Island> IslandOf(Player* player)
{
    return Ours(L::IslandOfGround(player->GetPositionX(), player->GetPositionY()));
}

// The island a member stands on, as the instance's poll and the observer read it: alive, its floor right below.
std::optional<V::Island> On(Map* map, Player* player)
{
    if (!player->IsInWorld() || player->GetMap() != map || !player->IsAlive() || player->IsBeingTeleported())
        return std::nullopt;
    float const z = player->GetPositionZ();
    float const ground = map->GetHeight(player->GetPhaseMask(), player->GetPositionX(), player->GetPositionY(), z,
        true);
    return z - ground < L::GroundedWithin ? IslandOf(player) : std::nullopt;
}

bool OverVoid(Map* map, Player* player)
{
    float const z = player->GetPositionZ();
    float const ground = map->GetHeight(player->GetPhaseMask(), player->GetPositionX(), player->GetPositionY(), z,
        true);
    return ground <= L::InvalidHeight || z - ground > FloorYards;
}

// The floor at a point, from a little above it; the height itself where there is none.
float FloorAt(Player* player, float x, float y, float z)
{
    Map* map = player->GetMap();
    map->LoadGrid(x, y);
    float const floor = map->GetHeight(player->GetPhaseMask(), x, y, z + 5.0f, true, 30.0f);
    return floor > L::InvalidHeight ? floor : z;
}

float DistTo(Player* player, L::Point const& point) { return player->GetExactDist(point.x, point.y, point.z); }

// A place in a trigger's box, read as Player::IsInAreaTriggerRadius reads a player's.
bool InBox(AreaTrigger const* at, Position const& place)
{
    if (at->radius > 0.0f)
        return place.GetExactDist(at->x, at->y, at->z) <= at->radius;
    return place.IsWithinBox(Position(at->x, at->y, at->z, at->orientation), at->length / 2, at->width / 2,
        at->height / 2);
}

// A client's packet as WorldSession::Update's receive loop handles it (WorldSession.cpp:515-609 at core 020e207d), on
// the fixture's socketless session, whose queue that loop reads only while a socket is set: its STATUS_LOGGEDIN
// branch for a player in the world, CanPacketReceive (where playerbots relays it to a master's bots), then the opcode's
// handler, in the world thread, as the loop runs a thread-unsafe one, with its catch of a read past the packet's end
// (627-666: the packet is skipped). The loop's AntiDOS evaluation is skipped (the receipt's antidos_skipped), and so
// are its timer metric and LogUnprocessedTail (the receipt keeps the unread bytes). RECEIVE_LOOP in
// vortex_pinnacle_stim.py's core pins holds that loop, so a step the core adds there refuses the run.
std::string Replay(Player* player, WorldPacket& packet)
{
    ClientOpcodeHandler const* handler = opcodeTable[static_cast<OpcodeClient>(packet.GetOpcode())];
    if (!handler || handler->Status != STATUS_LOGGEDIN)
        return "replay_not_loggedin_opcode";
    if (!player->IsInWorld())
        return "replay_not_in_world";
    WorldSession* session = player->GetSession();
    if (!sScriptMgr->CanPacketReceive(session, packet))
        return "replay_refused";
    try
    {
        handler->Call(session, packet);
    }
    catch (ByteBufferException const&)
    {
        return "replay_read_past_end";
    }
    return {};
}

// What the hooks below keep of the stimulus's instance (seenIn, 0 for none), for its ticks: map threads write it and
// the world thread takes it.
struct Port
{
    uint32 guid = 0;
    uint64 ms = 0;
    Position from, to;
};
struct Called
{
    uint32 guid = 0;
    uint32 trigger = 0;
    bool scripted = false;  // the trigger has an AreaTriggerScript, which the core runs next
};
struct Gust
{
    uint32 guid = 0;
    uint64 ms = 0;
    V::Phase phase = V::Phase::Strong;
};
std::atomic<uint32> seenIn{ 0 };
std::mutex seen;
std::vector<Port> ports;
std::vector<Called> called;
std::vector<Gust> gusts;
std::atomic<bool> ours{ false };  // the stimulus's own teleport is running
std::atomic<uint32> supremacyHits{ 0 };
// When each boss's fight began, by the instance's own state; 0 while he isn't in one. The fixture stands beside him
// through the settle, so a fight can begin before the engage phase first looks.
std::array<std::atomic<uint64>, V::BossCount> foughtFrom{};
// R10's watch, armed by a wipe from the fixture's death to the watch's end: the boss's entry, and at each of its
// add-to-world the most copies already alive.
std::atomic<uint32> watchEntry{ 0 };
std::atomic<uint32> aliveBeforeMax{ 0 };
std::atomic<uint32> summonsSeen{ 0 };

template<class Seen>
std::vector<Seen> Taken(std::vector<Seen>& list)
{
    std::lock_guard<std::mutex> guard(seen);
    return std::exchange(list, {});
}

bool InStimulus(Map const* map, uint32 instance)
{
    return instance && map && map->GetId() == L::MapId && map->GetInstanceId() == instance;
}

// R10: the copies of the watched boss alive in the instance as a new one enters the world, in the map's own thread, the
// most of them kept.
class Summons : public AllCreatureScript
{
public:
    Summons() : AllCreatureScript("DojoVpStimulusSummons") { }
    void OnCreatureAddWorld(Creature* creature) override
    {
        uint32 const entry = watchEntry.load(std::memory_order_acquire);
        if (!creature || !entry || creature->GetEntry() != entry || !creature->IsAlive())
            return;
        Map* map = creature->GetMap();
        if (!InStimulus(map, seenIn.load(std::memory_order_acquire)))
            return;
        uint32 const before = Copies(map, entry, creature->GetGUID());
        summonsSeen.fetch_add(1, std::memory_order_acq_rel);
        uint32 most = aliveBeforeMax.load(std::memory_order_acquire);
        while (before > most && !aliveBeforeMax.compare_exchange_weak(most, before, std::memory_order_acq_rel))
        {
        }
    }
};

// S5, S7 and S10: a member's teleport inside the instance, but for the stimulus's own.
class Ports : public PlayerScript
{
public:
    Ports() : PlayerScript("DojoVpStimulusPorts", { PLAYERHOOK_ON_BEFORE_TELEPORT }) { }
    bool OnPlayerBeforeTeleport(Player* player, uint32 mapid, float x, float y, float z, float orientation,
        uint32 /*options*/, Unit* /*target*/) override
    {
        if (!player || mapid != L::MapId || ours.load(std::memory_order_acquire) ||
            !InStimulus(player->FindMap(), seenIn.load(std::memory_order_acquire)))
            return true;
        std::lock_guard<std::mutex> guard(seen);
        ports.push_back({ player->GetGUID().GetCounter(), Now(), player->GetPosition(),
            Position(x, y, z, orientation) });
        return true;
    }
};

// S10: a trigger the core let through to its script: the player in its box, right before the script runs.
class Triggers : public ALEScript
{
public:
    Triggers() : ALEScript("DojoVpStimulusTriggers") { }
    bool CanAreaTrigger(Player* player, AreaTrigger const* trigger) override
    {
        if (!player || !trigger || !InStimulus(player->FindMap(), seenIn.load(std::memory_order_acquire)))
            return false;
        bool const scripted = ScriptRegistry<AreaTriggerScript>::GetScriptById(
            sObjectMgr->GetAreaTriggerScriptId(trigger->entry)) != nullptr;
        std::lock_guard<std::mutex> guard(seen);
        called.push_back({ player->GetGUID().GetCounter(), trigger->entry, scripted });
        return false;
    }
};

// S8: whom a Howling Gale's gust threw, from the cast's own targets, with the gale's phase then.
class Gusts : public AllSpellScript
{
public:
    Gusts() : AllSpellScript("DojoVpStimulusGusts", { ALLSPELLHOOK_ON_CAST }) { }
    void OnSpellCast(Spell* spell, Unit* caster, SpellInfo const* spellInfo, bool /*skipCheck*/) override
    {
        if (!spell || !caster || !spellInfo || (spellInfo->Id != V::GaleStrong && spellInfo->Id != V::GaleWeak))
            return;
        Map* map = caster->FindMap();
        if (!InStimulus(map, seenIn.load(std::memory_order_acquire)))
            return;
        Creature* gale = caster->ToCreature();
        InstanceScript* script = ScriptOf(map);
        V::Phase const phase = gale && script ? V::Phase(uint8(script->GetData(gale->GetSpawnId())))
            : V::Phase::Strong;
        std::lock_guard<std::mutex> guard(seen);
        for (TargetInfo const& target : *spell->GetUniqueTargetInfo())
            if (target.missCondition == SPELL_MISS_NONE && target.targetGUID.IsPlayer())
                gusts.push_back({ target.targetGUID.GetCounter(), Now(), phase });
    }
};

// S3: the Supremacy of the Storm's hits on players, as they land.
class Strikes : public UnitScript
{
public:
    Strikes() : UnitScript("DojoVpStimulusStrikes", true, { UNITHOOK_MODIFY_SPELL_DAMAGE_TAKEN }) { }
    void ModifySpellDamageTaken(Unit* target, Unit* /*attacker*/, int32& /*damage*/,
        SpellInfo const* spellInfo) override
    {
        if (target && target->IsPlayer() && spellInfo && spellInfo->Id == V::Supremacy &&
            InStimulus(target->FindMap(), seenIn.load(std::memory_order_acquire)))
            supremacyHits.fetch_add(1, std::memory_order_acq_rel);
    }
};

// S1-S4: a boss's fight as the instance has it, from its first moment, for kill_ms, into_ms and the Supremacy's hits.
// The core calls this before it looks whether the state changes at all.
class Fights : public GlobalScript
{
public:
    Fights() : GlobalScript("DojoVpStimulusFights", { GLOBALHOOK_ON_BEFORE_SET_BOSS_STATE }) { }
    void OnBeforeSetBossState(uint32 id, EncounterState newState, EncounterState oldState, Map* map) override
    {
        if (id >= V::BossCount || newState == oldState || !InStimulus(map, seenIn.load(std::memory_order_acquire)))
            return;
        if (newState == IN_PROGRESS)
            supremacyHits.store(0, std::memory_order_release);
        foughtFrom[id].store(newState == IN_PROGRESS ? Now() : 0, std::memory_order_release);
    }
};

void Disarm()
{
    watchEntry.store(0, std::memory_order_release);
}

struct GaleSpot
{
    uint32 gale = 0;  // the gale's spawn id
    Position at;
};

struct Trial
{
    S::Start start;
    std::vector<S::PlanStep> plan;
    std::size_t index = 0;  // the plan's step under way
    std::string state = "idle", failure;
    std::vector<std::string> lines, notes;
    json facts = json::object();
    uint32 elapsed = 0, phaseMs = 0, instance = 0;
    bool active = false, cleanup = false, entered = false;
    bool stepWritten = false;  // the step under way has its line: one a step (R11)
    S::PhaseClock clock;       // the phase's settle or give-up, begun on its first tick
    uint64 sentMs = 0;
    bool placing = false;  // a near teleport sent and not yet acknowledged
    // The step's pull
    bool pulled = false, forced = false, forcedPull = false;
    ObjectGuid fieldGuid;  // the Grounding Field the fixture was last placed for
    // S1-S3
    S::ReturnWatch watch;
    bool wiped = false, inSupremacy = false, forcedReturn = false;
    uint32 intoMs = 0, strikes = 0;
    std::optional<V::WipeBy> wipeBy;  // none until somebody made the wipe
    uint64 wipedMs = 0;
    // S4
    V::QuickKillStim quick;
    uint64 killedMs = 0, hoppedMs = 0;
    // S5
    S::Carry carry;
    uint32 lateGuid = 0;
    V::RestartStim restart;
    // S5, S7 and S10: the step's trigger is out
    bool sent = false;
    // S8 and S10: the row under way
    bool placed = false;
    uint64 placedMs = 0, waitFrom = 0;
    std::optional<uint32> caughtMs;
    std::optional<uint64> voidFrom, polledMs, hitMs;
    V::BoxStim boxRow;
    V::GaleStim galeRow;
    std::vector<GaleSpot> spots;
    std::size_t spotAt = 0;
    // S7
    std::optional<S::FollowWatch> follow;
    std::set<uint32> boxBots;
    // The playerbots of S7, S8 and S10
    std::vector<ObjectGuid> party;
    ObjectGuid partyGroup;
    bool partyRefused = false;

    Player* Human() const { return Dojo::HumanFixture(start.token); }
    Player* Member(std::size_t i) const
    {
        Player* p = i < party.size() ? ObjectAccessor::FindConnectedPlayer(party[i]) : nullptr;
        return p && p->IsInWorld() && GET_PLAYERBOT_AI(p) ? p : nullptr;
    }
    static bool Down(Player* player) { return !player->IsAlive(); }
    S::PlanStep Current() const { return index < plan.size() ? plan[index] : S::PlanStep{}; }
    // The current boss's fight: 0 while the instance has him in none.
    uint64 FoughtFrom() const { return foughtFrom[std::size_t(Current().boss)].load(std::memory_order_acquire); }
    uint64 FightMs() const { return Now() - FoughtFrom(); }
    bool Fighting(Creature* boss) const { return FoughtFrom() && InFight(boss); }
    // The first tick of a phase, once.
    bool First()
    {
        if (entered)
            return false;
        entered = true;
        return true;
    }
    void Phase(std::string const& next) { state = next; phaseMs = 0; entered = false; forced = false; }
    void Fail(std::string_view why) { failure = std::string(why); Phase("cleanup"); }
    void Note(std::string const& note)
    {
        if (std::find(notes.begin(), notes.end(), note) == notes.end())
            notes.push_back(note);
    }
    // A step's fact, a wipe's second pull kept apart.
    void Fact(std::string const& key, json value)
    {
        facts[S::StepWord(Current())][(wiped ? "again_" : "") + key] = std::move(value);
    }
    void Line(std::string const& line)
    {
        lines.push_back(line);
        LOG_INFO("module.dojo", "{}", line);
    }
    // The runner reads a stimulus's lines, the instance's own among them, from the server's log between its two marks.
    void Mark(char const* at) const
    {
        LOG_INFO("module.dojo", "dojo_stim_mark token={} at={}", start.token, at);
    }
    // The only end of a stimulus: its second mark first, so that no status says it ended before the log does.
    void End(std::string const& next)
    {
        active = false;
        Mark("end");
        Phase(next);
    }
    // R11: the plan's step under way, done or given up.
    void Step(bool ok)
    {
        stepWritten = true;
        Line(V::FormatStep(S::KindName(start.kind), S::StepWord(Current()), ok));
    }

    std::string Start(std::string const& args)
    {
        if (active || state == "cleanup_failed")
            return "fixture_busy";
        S::Parsed parsed = S::ParseStart(args);
        if (!parsed.start)
            return parsed.refusal;
        if (Dojo::State().plan.state != Dojo::RuntimeState::Armed || Dojo::State().manifest)
            return "fixture_not_armed";
        if (std::string why = DataRefusal(); !why.empty())
            return why;
        if (!sCharacterCache->GetCharacterGuidByName(FixtureName))
            return "fixture_missing";
        S::Kind const kind = parsed.start->kind;
        std::vector<char const*> names;
        if (kind == S::Kind::Followers)
            names.assign(FollowerNames.begin(), FollowerNames.end());
        else if (kind == S::Kind::Box || kind == S::Kind::Gale)
            names.push_back(MemberName);
        std::vector<ObjectGuid> members;
        if (!names.empty())
        {
            // The fixture's PlayerbotMgr logs in with him (PlayerbotMgr::OnPlayerLogin): above SelfBotLevel 2 it makes
            // him a bot (`self`), and with BotAutologin it logs his account's characters in.
            if (sPlayerbotAIConfig.SelfBotLevel > 2 || sPlayerbotAIConfig.BotAutologin)
                return "fixture_playerbot_mgr_unsafe";
            uint32 const account = AccountMgr::GetId("RNDBOTDOJO");
            for (char const* name : names)
            {
                ObjectGuid const guid = sCharacterCache->GetCharacterGuidByName(name);
                if (!account || !guid || sCharacterCache->GetCharacterAccountIdByGuid(guid) != account)
                    return "fixture_account_mismatch";
                if (Player* p = ObjectAccessor::FindConnectedPlayer(guid); p && p->GetGroup())
                    return "fixture_group_busy";
                members.push_back(guid);
            }
        }
        if (std::string why = Dojo::BeginHumanFixture(parsed.start->token); !why.empty())
            return why;
        *this = Trial();
        start = *parsed.start;
        plan = S::PlanOf(start);
        carry = start.carry;
        party = members;
        Disarm();
        seenIn.store(0, std::memory_order_release);
        supremacyHits.store(0, std::memory_order_release);
        aliveBeforeMax.store(0, std::memory_order_release);
        summonsSeen.store(0, std::memory_order_release);
        for (std::atomic<uint64>& from : foughtFrom)
            from.store(0, std::memory_order_release);
        active = true;
        Mark("start");
        for (ObjectGuid guid : party)
            partyRefused = !Dojo::LoginRaidFixture(guid) || partyRefused;
        Phase("login");
        return "started";
    }

    void Update(uint32 diff)
    {
        if (!active)
            return;
        elapsed += diff;
        phaseMs += diff;
        if (state == "cleanup") { Cleanup(); return; }
        if (state == "home") { Home(); return; }
        if (state == "logout") { Logout(); return; }
        if (elapsed > S::TrialMs) { Lost("vp_deadline"); return; }
        if (state == "login") { Login(); return; }
        Player* player = Human();
        if (!player) { Lost("vp_body_changed"); return; }
        Map* map = player->GetMap();
        if (follow)
            Followers(player, map);
        if (player->IsBeingTeleported())
        {
            // A placement whose near teleport is still not acknowledged past its wait never came.
            if (placing && elapsed - sentMs > ArriveWaitMs)
                Lost("placement_not_acked");
            return;
        }
        placing = false;
        if (state == "enter") { Enter(player); return; }
        if (map->GetId() != L::MapId || map->GetInstanceId() != instance) { Lost("vp_left_instance"); return; }
        if (state == "settle") Settle(player, map);
        else if (state == "engage") Engage(player, map);
        else if (state == "blow") Blow(player, map);
        else if (state == "kill") Kill(player, map);
        else if (state == "sample") Sample(player, map);
        else if (state == "hold") Hold(player, map);
        else if (state == "back") Back(player, map);
        else if (state == "trash") Trash(player, map);
        else if (state == "late_read") LateRead(player, map);
        else if (state == "leave") Leave(player, map);
        else if (state == "read") Read(player, map);
        else if (state == "leg") Leg(player, map);
        else if (state == "mgr") Mgr(player);
        else if (state == "form") Form(player);
        else if (state == "behind") Behind(player);
        else if (state == "party_in") PartyIn(player);
        else if (state == "box") Box(player, map);
        else if (state == "spots") Spots(player, map);
        else if (state == "blocked") Blocked(player, map);
        else if (state == "follow") Follow(player, map);
    }

    bool PartyReady() const
    {
        for (std::size_t i = 0; i < party.size(); ++i)
            if (Player* p = Member(i); !p || p->IsBeingTeleported())
                return false;
        return true;
    }

    // From here on the hooks keep what they see in this instance.
    void Watch(Map* map)
    {
        instance = map->GetInstanceId();
        facts["instance"] = instance;
        Taken(ports);
        Taken(called);
        Taken(gusts);
        seenIn.store(instance, std::memory_order_release);
    }

    // The instance runs mod-leeroy's script; a map without it would make every reading meaningless.
    bool Instanced(Map* map)
    {
        InstanceMap* instanceMap = map->ToInstanceMap();
        if (!instanceMap || !instanceMap->GetInstanceScript() || instanceMap->GetScriptName() != L::ScriptName)
        {
            Fail("vp_script_missing");
            return false;
        }
        return true;
    }

    void Login()
    {
        if (std::string why = Dojo::HumanFixtureError(start.token); !why.empty()) { Fail(why); return; }
        if (partyRefused) { Fail("party_login_refused"); return; }
        Player* player = Human();
        if (!player || player->IsBeingTeleported())
            return;
        if (!PartyReady())
        {
            if (phaseMs >= PartyMs)
                Fail("party_login_timeout");
            return;
        }
        if (player->GetGroup() || player->GetLevel() != FixtureLevel || !player->IsAlive())
        { Fail("unclean_vp_fixture"); return; }
        if (GET_PLAYERBOT_MGR(player)) { Fail("fixture_playerbot_mgr_left"); return; }  // an S7 before this one
        for (std::size_t i = 0; i < party.size(); ++i)
            if (Player* p = Member(i); p->GetGroup() || p->GetLevel() != FixtureLevel || !p->IsAlive())
            { Fail("unclean_party"); return; }
        if (player->IsGameMaster())
            Note("gm_mode_turned_off");
        player->SetGameMaster(false);
        Map* map = player->GetMap();
        if (start.kind == S::Kind::Restart && map->GetId() == L::MapId)
        {
            // Where he woke, read on the tick he is in the world: the instance's next poll may move him.
            Watch(map);
            if (instance != start.instance)
                Note("woke_in_another_instance");
            if (!Instanced(map))
                return;
            restart.misplaced = L::RelocateOnEnter(L::IslandOfGround(player->GetPositionX(), player->GetPositionY()),
                L::StatesOf(*ScriptOf(map))) ? 1 : 0;
            Begin();
            return;
        }
        if (start.kind == S::Kind::Restart)
            Note("woke_outside");  // his instance is gone: in by the portal, and the dead that stand again are counted
        else if (map->GetId() == L::MapId) { Fail("unclean_vp_fixture"); return; }
        else if (sInstanceSaveMgr->PlayerGetBoundInstance(player->GetGUID(), L::MapId, DUNGEON_DIFFICULTY_NORMAL))
        {
            sInstanceSaveMgr->PlayerUnbindInstance(player->GetGUID(), L::MapId, DUNGEON_DIFFICULTY_NORMAL, true,
                player);
            Note("unbound_old_instance");
        }
        // The world's own way in: the portal room's area trigger.
        AreaTriggerTeleport const* entrance = sObjectMgr->GetAreaTriggerTeleport(EntranceTrigger);
        if (!entrance || entrance->target_mapId != L::MapId) { Fail("trigger_missing"); return; }
        if (!player->TeleportTo(L::MapId, entrance->target_X, entrance->target_Y, entrance->target_Z,
            entrance->target_Orientation))
        { Fail("entry_refused"); return; }
        Phase("enter");
    }

    void Enter(Player* player)
    {
        Map* map = player->GetMap();
        if (map->GetId() != L::MapId)
        {
            if (phaseMs >= EnterMs)
                Fail("entry_timeout");
            return;
        }
        if (!Instanced(map))
            return;
        Watch(map);
        Begin();
    }

    // The plan's step under way, from its first phase; past the last one the stimulus is over.
    void Begin()
    {
        if (index >= plan.size())
        {
            Phase("cleanup");
            return;
        }
        stepWritten = pulled = forcedPull = sent = placed = false;
        switch (Current().step)
        {
            case S::Step::Clear:
            case S::Step::QuickKill:
            case S::Step::Wipe: Phase("settle"); break;
            case S::Step::Trash:
            case S::Step::Late: Phase("trash"); break;
            case S::Step::Logout: Phase("leave"); break;
            case S::Step::Read: Phase("read"); break;
            case S::Step::Leg: Phase("leg"); break;
            case S::Step::Party:
                if (start.kind == S::Kind::Followers)
                    Phase("mgr");
                else
                    Phase("form");
                break;
            case S::Step::Client:
            case S::Step::Poll: Phase("box"); break;
            case S::Step::Spots: Phase("spots"); break;
            case S::Step::Blocked: Phase("blocked"); break;
            case S::Step::Follow: Phase("follow"); break;
        }
    }

    void StepDone()
    {
        Step(true);
        ++index;
        Begin();
    }

    // A reading given up, its line written: the step's timeout, and the plan goes on.
    void StepOver()
    {
        Step(false);
        ++index;
        Begin();
    }

    // Whether a stimulus that ends here owes its reading's line (rule B): its setup is over. S1-S3's from the engage,
    // whatever ends it, the fixture's death included; the others' never for a dead fixture, which is their own fault,
    // but for a dead playerbot (member_died): a fall nobody caught is what S8 and S10 look for. A boss who fights while
    // his instance doesn't know is at fault himself; one who doesn't fight at all may be the fixture's fault.
    bool Owed(std::string_view why) const
    {
        S::Step const step = Current().step;
        if (step == S::Step::Wipe)
            return pulled || why == "boss_fights_unseen";
        if (why == "fixture_died")
            return false;
        if (start.kind == S::Kind::Restart)
            return instance != 0;
        if (start.kind == S::Kind::Followers)
            return follow.has_value();
        return placed;
    }

    // The line of whatever reading is under way, with what it has: na for what never happened.
    void OwedLine()
    {
        switch (start.kind)
        {
            case S::Kind::Wipe:
                WipeLine(false);
                break;
            case S::Kind::Restart:
                RestartLine();
                break;
            case S::Kind::Followers:
                FollowersLine();
                break;
            case S::Kind::Box:
                BoxLine();
                break;
            case S::Kind::Gale:
                GaleLine();
                break;
            default:
                break;
        }
    }

    // What ends a step before its reading is done: the step's timeout, then the reading's line where one is owed, or
    // the stimulus's named failure and no line, which the judge calls no data.
    void Lost(std::string_view why)
    {
        if (!stepWritten)
            Step(false);
        if (!Owed(why))
        {
            Fail(why);
            return;
        }
        Note(std::string(why));
        OwedLine();
        Phase("cleanup");
    }

    // A player's near teleport as Unit makes it (Unit.cpp:15841-15845 in 020e207d, every flag at its default; the core
    // pin NEAR_TELEPORT holds the span) with its answer kept: whether the teleport was accepted. The Ports hook leaves
    // it out: the stimulus's own placements are nobody's port.
    static bool NearTo(Player* player, float x, float y, float z, float orientation)
    {
        player->DisableSpline();
        ours.store(true, std::memory_order_release);
        bool const accepted = player->TeleportTo(player->GetMapId(), x, y, z, orientation,
            TELE_TO_NOT_LEAVE_COMBAT | TELE_TO_NOT_LEAVE_TRANSPORT | TELE_TO_NOT_UNSUMMON_PET);
        ours.store(false, std::memory_order_release);
        return accepted;
    }

    // The fixture's placement: refused is lost at once; one accepted is waited for by Update while it is pending.
    bool Place(Player* player, float x, float y, float z, float orientation, std::string_view why)
    {
        if (!NearTo(player, x, y, z, orientation))
        {
            Lost(why);
            return false;
        }
        placing = true;
        sentMs = elapsed;
        return true;
    }

    void Beside(Player* player, Unit* target)
    {
        float x, y, z;
        target->GetNearPoint(player, x, y, z, player->GetCombatReach(), NearYards, target->GetOrientation());
        Place(player, x, y, z, target->GetAngle(x, y) + Pi, "beside_refused");
    }

    // Into a slipstream's box: its centre, on the floor under it.
    void Into(Player* player, uint32 id)
    {
        AreaTrigger const* at = sObjectMgr->GetAreaTrigger(id);
        if (!at) { Lost("trigger_missing"); return; }
        Place(player, at->x, at->y, FloorAt(player, at->x, at->y, at->z), player->GetOrientation(), "box_refused");
    }

    // An area trigger as a client sends it, through Replay, its outcome in the receipt: the refusal, if any, and the
    // bytes its handler left unread.
    bool Send(Player* player, uint32 id, std::string const& what)
    {
        WorldPacket packet(CMSG_AREATRIGGER, 4);
        packet << uint32(id);
        std::string const why = Replay(player, packet);
        Note("antidos_skipped");
        facts["replays"].push_back(json{ { "packet", what }, { "trigger", id }, { "refusal", why },
            { "unread", packet.size() - std::min(packet.size(), packet.rpos()) } });
        if (!why.empty())
        {
            Lost(why);
            return false;
        }
        return true;
    }

    // The core drops a trigger from outside its box before any script runs (MiscHandler.cpp:754-759 in 020e207d), so
    // out of it nothing would be tested: the stimulus's own fault.
    bool SendTrigger(Player* player, uint32 id, std::string const& what)
    {
        AreaTrigger const* at = sObjectMgr->GetAreaTrigger(id);
        bool const inBox = at && player->IsInAreaTriggerRadius(at);
        facts[what + "_in_box"] = inBox;
        if (!inBox)
        {
            Lost("fixture_not_at_trigger");
            return false;
        }
        return Send(player, id, what);
    }

    // Beside the step's boss, then his settle, on time and world ticks both, from the tick the fixture was put beside
    // him, which loads his grid or follows his return: his first Update after either runs his Reset, which would undo a
    // start before it.
    void Settle(Player* player, Map* map)
    {
        if (Down(player)) { Lost("fixture_died"); return; }
        player->SetFullHealth();
        Creature* boss = BossOf(map, Current().boss);
        if (!boss || !boss->IsAlive()) { Lost("boss_missing"); return; }
        if (First())
        {
            Beside(player, boss);
            clock.Begin(elapsed);
            return;
        }
        clock.Tick(elapsed);
        if (!clock.Settled())
            return;
        if (!Attackable(boss))
        {
            if (clock.GivenUp(Dojo::StonecoreStim::SettleMs + AttackableWaitMs))
                Lost("boss_not_attackable");
            return;
        }
        Fact("settled_ms", clock.Ms());
        Phase("engage");
    }

    // Standing beside the boss pulls him; one nobody answered is forced after ForceAfterMs.
    bool Pulled(Player* player, Creature* boss)
    {
        bool const engaged = FoughtFrom() != 0;
        if (!engaged && !forced && clock.Ms() >= ForceAfterMs)
        {
            forced = true;
            (wiped ? forcedReturn : forcedPull) = true;
            Fact("forced_pull", true);
            if (boss->IsAIEnabled)
                boss->AI()->AttackStart(player);
        }
        return engaged;
    }

    // The pull, given up after EngageWaitMs on time and ticks both; then the step's own fight.
    void Engage(Player* player, Map* map)
    {
        if (Down(player)) { Lost("fixture_died"); return; }
        player->SetFullHealth();
        Creature* boss = BossOf(map, Current().boss);
        if (!boss || !boss->IsAlive()) { Lost("boss_missing"); return; }
        if (First())
            clock.Begin(elapsed);
        else
            clock.Tick(elapsed);
        if (!Pulled(player, boss))
        {
            if (clock.GivenUp(EngageWaitMs))
                Lost(boss->IsEngaged() ? "boss_fights_unseen" : "boss_no_engage");
            return;
        }
        pulled = true;
        fieldGuid.Clear();
        Fact("engaged_ms", clock.Ms());
        if (Current().step == S::Step::QuickKill)
            Phase("kill");
        else if (Current().step == S::Step::Wipe && !wiped)
            Phase("hold");
        else
            Phase("blow");
    }

    // A clear's kill, and a wipe's kill once its boss came back: the boss in his fight, then the stimulus's blow.
    void Blow(Player* player, Map* map)
    {
        if (Down(player)) { Lost("fixture_died"); return; }
        player->SetFullHealth();
        Creature* boss = BossOf(map, Current().boss);
        if (!Fighting(boss)) { Lost("boss_left_before_blow"); return; }
        Unit::Kill(player, boss);
        InstanceScript* script = ScriptOf(map);
        bool const done = script && script->GetBossState(uint32(Current().boss)) == DONE;
        Fact("done", done);
        if (Current().step == S::Step::Wipe)
            WipeLine(done);
        else if (!done)
        {
            Lost("boss_not_done");
            return;
        }
        StepDone();
    }

    // S4: the fixture where the boss's auras reach it (Ertan's on one of his vortices, Asaad's under his Grounding
    // Field, Altairus's beside him), then the blow on the first tick the library calls due.
    void Kill(Player* player, Map* map)
    {
        if (Down(player)) { Lost("fixture_died"); return; }
        player->SetFullHealth();
        Creature* boss = BossOf(map, Current().boss);
        if (!Fighting(boss)) { Lost("boss_left_before_blow"); return; }
        std::vector<uint32> held;
        for (uint32 spell : S::ListedAuras(Current().boss))
            if (player->HasAura(spell))
                held.push_back(spell);
        uint64 const into = FightMs();
        if (!S::QuickKillDue(Current().boss, held, into))
        {
            if (Current().boss == Boss::Asaad)
                UnderTheField(player, map);
            else if (Current().boss == Boss::Ertan)
                OntoVortex(player, boss);
            return;
        }
        quick = V::QuickKillStim{};
        quick.boss = Current().boss;
        quick.killMs = uint32(into);
        quick.forced = forcedPull;
        quick.held = held;
        Unit::Kill(player, boss);
        killedMs = elapsed;
        InstanceScript* script = ScriptOf(map);
        Fact("done", script && script->GetBossState(uint32(Current().boss)) == DONE);
        Phase("sample");
    }

    // S4, one second after the kill: what is left of the boss's list. A dead fixture holds none of it for a reason of
    // its own.
    void Sample(Player* player, Map* /*map*/)
    {
        if (Down(player)) { Lost("fixture_died"); return; }
        player->SetFullHealth();
        if (elapsed - killedMs < AurasAfterMs)
            return;
        for (uint32 spell : S::ListedAuras(Current().boss))
            if (player->HasAura(spell))
                quick.aurasLeft.push_back(spell);
        Line(V::FormatQuickKillStim(quick));
        StepDone();
    }

    void OntoVortex(Player* player, Creature* boss)
    {
        if (elapsed - hoppedMs < VortexHopMs)
            return;
        Creature* vortex = boss->FindNearestCreature(L::NPC_ERTANS_VORTEX, FieldYards);
        if (!vortex)
            return;
        hoppedMs = elapsed;
        float const x = vortex->GetPositionX(), y = vortex->GetPositionY();
        Place(player, x, y, FloorAt(player, x, y, Spot(Boss::Ertan).GetPositionZ()), player->GetOrientation(),
            "vortex_refused");
    }

    // S4: under each Grounding Field as it stands, where its slow is.
    void UnderTheField(Player* player, Map* map)
    {
        Creature* boss = BossOf(map, Boss::Asaad);
        Creature* field = boss ? boss->FindNearestCreature(L::NPC_GROUNDING_FIELD_ASAAD, FieldYards) : nullptr;
        if (!field || field->GetGUID() == fieldGuid)
            return;
        fieldGuid = field->GetGUID();
        float const x = field->GetPositionX(), y = field->GetPositionY();
        Place(player, x, y, FloorAt(player, x, y, Spot(Boss::Asaad).GetPositionZ()), player->GetOrientation(),
            "field_refused");
    }

    // S3: out of each Grounding Field's triangle, which shields from the Supremacy: FieldClearYards from its middle
    // toward the platform's, so that he stays on the platform.
    void OutOfTheField(Player* player, Map* map)
    {
        Creature* boss = BossOf(map, Boss::Asaad);
        Creature* field = boss ? boss->FindNearestCreature(L::NPC_GROUNDING_FIELD_ASAAD, FieldYards) : nullptr;
        if (!field || field->GetGUID() == fieldGuid)
            return;
        fieldGuid = field->GetGUID();
        Position const middle = Spot(Boss::Asaad);
        float dx = middle.GetPositionX() - field->GetPositionX(), dy = middle.GetPositionY() - field->GetPositionY();
        float const way = std::hypot(dx, dy);
        dx = way < 1.0f ? 1.0f : dx / way;
        dy = way < 1.0f ? 0.0f : dy / way;
        float const x = field->GetPositionX() + dx * FieldClearYards, y = field->GetPositionY() + dy * FieldClearYards;
        Place(player, x, y, FloorAt(player, x, y, middle.GetPositionZ()), player->GetOrientation(), "field_refused");
    }

    // S1-S3: the fixture whole until the library calls the wipe due, then killed by the boss. A boss who was faster has
    // made the wipe himself, with the time it took him. R10's watch is armed before the boss can come back.
    void Hold(Player* player, Map* map)
    {
        Creature* boss = BossOf(map, Current().boss);
        bool const asaad = Current().boss == Boss::Asaad;
        bool const fell = Down(player);
        strikes = supremacyHits.load(std::memory_order_acquire);
        if (!fell)
        {
            if (!Fighting(boss)) { Lost("boss_left_before_wipe"); return; }
            intoMs = uint32(FightMs());
            player->SetFullHealth();
            inSupremacy = asaad && boss->FindCurrentSpellBySpellId(SupremacyChannel) != nullptr;
            if (asaad)
                OutOfTheField(player, map);
            if (state != "hold" || placing)
                return;
            if (!S::WipeDue(Current().boss, intoMs, inSupremacy, strikes))
                return;
        }
        aliveBeforeMax.store(0, std::memory_order_release);
        summonsSeen.store(0, std::memory_order_release);
        watchEntry.store(BossEntry(Current().boss), std::memory_order_release);
        if (!fell)
            Unit::Kill(boss, player);
        wipeBy = fell ? V::WipeBy::Boss : V::WipeBy::Blow;
        wipedMs = elapsed;
        wiped = true;
        Phase("back");
    }

    // A wipe's fixture, dead by the boss, moved out of his reach to the entrance before it stands up, so that its
    // return pulls nothing.
    void Away(Player* player)
    {
        AreaTriggerTeleport const* entrance = sObjectMgr->GetAreaTriggerTeleport(EntranceTrigger);
        if (!entrance) { Lost("trigger_missing"); return; }
        Place(player, entrance->target_X, entrance->target_Y, entrance->target_Z, entrance->target_Orientation,
            "away_refused");
    }

    void StandUp(Player* player)
    {
        if (!player->IsAlive())
        {
            player->ResurrectPlayer(1.0f);
            player->SpawnCorpseBones();
        }
        player->SetFullHealth();
    }

    // S1-S3's watch, BackWatchMs from the wipe: his living copies on every tick, and his return. Then his kill, from a
    // settle beside him; one who never came back ends there, his line written.
    void Back(Player* player, Map* map)
    {
        if (First())
        {
            Away(player);
            return;
        }
        StandUp(player);
        uint64 const since = elapsed - wipedMs;
        Creature* boss = BossOf(map, Current().boss);
        std::optional<float> dist;
        if (boss && boss->IsAlive())
            dist = boss->GetExactDist(Spot(Current().boss));
        watch.Sample(Copies(map, BossEntry(Current().boss)), dist, Attackable(boss), since);
        if (since < S::BackWatchMs)
            return;
        watch.Added(aliveBeforeMax.load(std::memory_order_acquire));
        Disarm();
        facts["summons_seen"] = summonsSeen.load(std::memory_order_acquire);
        Phase("settle");
    }

    void WipeLine(bool killed)
    {
        Disarm();
        V::WipeStim w;
        w.boss = Current().boss;
        w.by = wipeBy;
        w.intoMs = intoMs;
        w.inSupremacy = inSupremacy;
        w.supremacyHits = strikes;
        watch.ReadInto(w);
        w.summonsSeen = summonsSeen.load(std::memory_order_acquire);
        w.forced = forcedReturn;
        w.killed = killed;
        Line(V::FormatWipeStim(w));
    }

    // S5's prep: one of the boss's group killed, before him (Trash) or after him (Late), its whole group loaded and
    // settled first. The late one's respawn is read LateReadMs later.
    void Trash(Player* player, Map* map)
    {
        if (Down(player)) { Lost("fixture_died"); return; }
        player->SetFullHealth();
        std::vector<S::GroupCreature> const group = GroupOf(map, Current().boss);
        if (First())
        {
            clock.Begin(elapsed);
            return;
        }
        clock.Tick(elapsed);
        if (!clock.Settled())
            return;
        std::optional<uint32> const pick = S::TrashPick(group);
        Creature* creature = pick ? BySpawn(map, *pick) : nullptr;
        if (!creature) { Lost("trash_missing"); return; }
        Unit::Kill(player, creature);
        Fact("spawn", *pick);
        if (creature->IsAlive()) { Lost("trash_survived"); return; }
        if (Current().step == S::Step::Late)
        {
            lateGuid = *pick;
            killedMs = elapsed;
            ++carry.lateDead;
            Phase("late_read");
            return;
        }
        StepDone();
    }

    void LateRead(Player* player, Map* map)
    {
        if (Down(player)) { Lost("fixture_died"); return; }
        player->SetFullHealth();
        if (elapsed - killedMs < LateReadMs)
            return;
        if (DueBack(map, lateGuid))
            ++carry.lateDue;
        StepDone();
    }

    // S5's prep at its end: the fixture logged out inside, after Ertan on C, whose leg is shut, so that the restart
    // finds one member misplaced; after Altairus on B. What the restart has to know goes with the runner.
    void Leave(Player* player, Map* map)
    {
        if (Down(player)) { Lost("fixture_died"); return; }
        L::Island const out = Current().boss == Boss::Ertan ? L::Island::Asaad : L::Island::Altairus;
        if (First())
        {
            L::Point const spot = L::CatchSpot(out);
            Place(player, spot.x, spot.y, spot.z, spot.o, "leave_refused");
            return;
        }
        if (IslandOf(player) != Ours(out)) { Lost("logout_off_its_island"); return; }
        if (player->IsInCombat())
        {
            player->CombatStop(true);
            Note("combat_stopped_at_logout");
        }
        player->SetFullHealth();
        carry.point = Current().boss;
        for (S::GroupCreature const& creature : GroupOf(map, Current().boss))
            if (creature.alive)
                ++carry.alive;
            else
                carry.dead.push_back(creature.guid);
        std::string const word = S::FormatCarry(carry);
        if (word.size() > CarryMax) { Lost("carry_too_long"); return; }
        facts["carry"] = word;
        Step(true);
        seenIn.store(0, std::memory_order_release);
        cleanup = Dojo::EndHumanFixture(start.token);
        if (!cleanup)
            failure = "human_cleanup_failed";
        End(cleanup ? "done" : "cleanup_failed");
    }

    // S5 after the restart, ReadAfterMs from the entry: whether the instance moved the fixture to the arrival, where he
    // stands then, and which of the group's dead stand again.
    void Read(Player* player, Map* map)
    {
        if (First())
            clock.Begin(elapsed);
        else
            clock.Tick(elapsed);
        if (Down(player)) { Lost("fixture_died"); return; }
        player->SetFullHealth();
        // The arrival, as the instance's own rule names it: C with no boss dead.
        L::Point const arrival = *L::RelocateOnEnter(L::Island::Asaad, L::BossStates{});
        for (Port const& port : Taken(ports))
            if (port.guid == player->GetGUID().GetCounter() &&
                port.to.GetExactDist(arrival.x, arrival.y, arrival.z) <= SpotYards)
                restart.relocated = 1;
        if (!clock.GivenUp(ReadAfterMs))
            return;
        if (restart.misplaced && restart.relocated)
            restart.relocatedDist = DistTo(player, arrival);
        restart.trashUp = S::TrashUp(carry.dead, GroupOf(map, carry.point));
        StepDone();
    }

    // S5: the leg its boss's death opened, its trigger as a client sends it, then the landing.
    void Leg(Player* player, Map* /*map*/)
    {
        if (Down(player)) { Lost("fixture_died"); return; }
        player->SetFullHealth();
        if (First())
        {
            Into(player, LegTrigger(carry.point));
            return;
        }
        if (!sent)
        {
            Taken(ports);
            if (!SendTrigger(player, LegTrigger(carry.point), "leg"))
                return;
            sent = true;
            clock.Begin(elapsed);
            return;
        }
        clock.Tick(elapsed);
        std::vector<Port> const seenPorts = Taken(ports);
        bool const ported = std::any_of(seenPorts.begin(), seenPorts.end(), [player](Port const& port)
            { return port.guid == player->GetGUID().GetCounter(); });
        if (!ported)
        {
            if (clock.GivenUp(LandWaitMs))
                Lost("leg_not_taken");
            return;
        }
        restart.landed = IslandOf(player);
        L::BossStates const open{ true, true, true };
        restart.dist = DistTo(player, *L::SlipstreamArrival(LegTrigger(carry.point), open));
        RestartLine();
        StepDone();
    }

    void RestartLine()
    {
        restart.point = carry.point;
        restart.trigger = LegTrigger(carry.point);
        restart.trashDead = uint32(carry.dead.size());
        restart.trashAlive = carry.alive;
        restart.lateDead = carry.lateDead;
        restart.lateDue = carry.lateDue;
        Line(V::FormatRestartStim(restart));
    }

    // S7: the PlayerbotMgr a socketed login gets. Playerbots gives one only to a session with a socket
    // (Playerbots.cpp's OnPlayerLogin), so on the socketless fixture CanPacketReceive's relay would reach nobody; with
    // it, the relay reaches the bots whose master he is. Playerbots' destruct hook deletes it at his logout, which the
    // next stimulus's login checks (fixture_playerbot_mgr_left).
    void Mgr(Player* player)
    {
        PlayerbotsMgr::instance().AddPlayerbotData(player, false);
        Note("fixture_playerbot_mgr_added");
        if (!GET_PLAYERBOT_MGR(player) || GET_PLAYERBOT_AI(player)) { Lost("fixture_playerbot_mgr_failed"); return; }
        Phase("form");
    }

    // The playerbots grouped under him, with him as their master: playerbots makes a group's human leader that anyway
    // (PlayerbotAI::UpdateAIGroupMaster). S7's follow him, and he then stands in 30004's box. S8's and S10's one is
    // held where the stimulus puts it (Hold still: Held), and without his PlayerbotMgr no packet of his reaches it.
    void Form(Player* player)
    {
        auto* group = new Group();
        if (!group->Create(player)) { delete group; Lost("party_group_creation"); return; }
        sGroupMgr->AddGroup(group);
        partyGroup = group->GetGUID();
        for (std::size_t i = 0; i < party.size(); ++i)
        {
            Player* bot = Member(i);
            if (!bot || !group->AddMember(bot)) { Lost("party_group_join"); return; }
            PlayerbotAI* ai = GET_PLAYERBOT_AI(bot);
            ai->SetMaster(player);
            ai->ResetStrategies();
        }
        if (start.kind == S::Kind::Followers)
        {
            Into(player, LegTrigger(Boss::Ertan));
            if (state == "form")
                Phase("behind");
            return;
        }
        // The arrival, on A: no leg to it can be shut.
        AreaTriggerTeleport const* entrance = sObjectMgr->GetAreaTriggerTeleport(EntranceTrigger);
        Player* bot = Member(0);
        if (!entrance || !bot || !bot->TeleportTo(L::MapId, entrance->target_X, entrance->target_Y,
            entrance->target_Z, entrance->target_Orientation))
        { Lost("party_entry_refused"); return; }
        Phase("party_in");
    }

    // S7's start: the spot BehindYards of navmesh path from the fixture in 30004's box toward Ertan's place, the way
    // the party comes, outside the box. Only a real navmesh path counts, never PathGenerator's straight line or
    // shortcut.
    static std::optional<Position> BehindSpot(Player* player)
    {
        AreaTrigger const* box = sObjectMgr->GetAreaTrigger(LegToAltairus);
        Position const ertan = Spot(Boss::Ertan);
        PathGenerator path(player);
        if (!box || !path.CalculatePath(ertan.GetPositionX(), ertan.GetPositionY(), ertan.GetPositionZ(), false) ||
            path.GetPathType() != PATHFIND_NORMAL)
            return std::nullopt;
        Movement::PointsArray const& points = path.GetPath();
        float walked = 0.0f;
        for (std::size_t i = 1; i < points.size(); ++i)
        {
            float const leg = (points[i] - points[i - 1]).length();
            if (leg <= 0.0f || walked + leg < BehindYards)
            {
                walked += leg;
                continue;
            }
            G3D::Vector3 const spot = points[i - 1] + (points[i] - points[i - 1]) * ((BehindYards - walked) / leg);
            Position const at(spot.x, spot.y, spot.z, player->GetAngle(spot.x, spot.y) + Pi);
            return InBox(box, at) ? std::nullopt : std::optional<Position>(at);
        }
        return std::nullopt;
    }

    // S7: the four put on the way in, facing him; the leader's bind takes them into his instance.
    void Behind(Player* player)
    {
        std::optional<Position> const at = BehindSpot(player);
        if (!at) { Lost("party_behind_unreachable"); return; }
        facts["party_behind_straight_yd"] = player->GetExactDist(*at);
        for (std::size_t i = 0; i < party.size(); ++i)
        {
            Player* bot = Member(i);
            if (!bot || !bot->TeleportTo(L::MapId, at->GetPositionX(), at->GetPositionY(), at->GetPositionZ(),
                at->GetOrientation()))
            { Lost("party_entry_refused"); return; }
        }
        Phase("party_in");
    }

    void PartyIn(Player* player)
    {
        if (Down(player)) { Lost("fixture_died"); return; }
        player->SetFullHealth();
        bool in = true;
        for (std::size_t i = 0; i < party.size(); ++i)
        {
            Player* bot = Member(i);
            if (!bot || bot->IsBeingTeleported() || bot->GetMapId() != L::MapId)
            {
                in = false;
                continue;
            }
            if (bot->GetInstanceId() != instance) { Lost("party_instance_split"); return; }
            bot->SetFullHealth();
        }
        if (!in)
        {
            if (phaseMs >= PartyMs)
                Lost("party_entry_timeout");
            return;
        }
        if (start.kind != S::Kind::Followers)
            Held(Member(0));
        StepDone();
    }

    // S8's and S10's playerbot stands where it is put and fights nobody. Set once it is in the instance, whose own
    // strategies playerbots applies on the way in.
    void Held(Player* bot)
    {
        PlayerbotAI* ai = GET_PLAYERBOT_AI(bot);
        for (BotState engine : { BOT_STATE_COMBAT, BOT_STATE_NON_COMBAT })
            ai->ChangeStrategy("+stay,+passive,-follow", engine);
        bot->StopMoving();
        facts["held"] = ai->HasStrategy("stay", BOT_STATE_NON_COMBAT) &&
            ai->HasStrategy("passive", BOT_STATE_NON_COMBAT) && !ai->HasStrategy("follow", BOT_STATE_NON_COMBAT);
    }

    // S10, one placement a step: a member at the box's centre, over the void. The fixture then sends the box's trigger
    // as a client does, before the map's next update, so its row says whether that call alone caught it. A playerbot
    // sends nothing and waits for the instance's poll, placed right after one, so that it is seen over the void. The
    // row is written at the landing after the catch, or at BoxWaitMs with no catch.
    void Box(Player* player, Map* map)
    {
        bool const client = Current().step == S::Step::Client;
        Player* who = client ? player : Member(0);
        AreaTrigger const* at = sObjectMgr->GetAreaTrigger(Current().trigger);
        std::optional<L::Island> const under = L::IslandOfCatchTrigger(Current().trigger);
        L::VortexPinnacleInstance* vp = L::InstanceOf(player);
        if (!who) { Lost("party_member_gone"); return; }
        if (!at || !under || !vp) { Lost("trigger_missing"); return; }
        if (Down(player)) { Lost("fixture_died"); return; }
        if (Down(who)) { Lost("member_died"); return; }
        player->SetFullHealth();
        who->SetFullHealth();
        if (First())
            waitFrom = Now();
        uint32 const guid = who->GetGUID().GetCounter();
        L::BossStates const states = L::StatesOf(*vp);
        V::BoxStim& row = boxRow;
        if (!placed)
        {
            if (!S::PlaceNow(client ? std::nullopt : polledMs, Now(), Now() - waitFrom))
                return;
            Taken(ports);
            Taken(called);
            if (!NearTo(who, at->x, at->y, at->z, who->GetOrientation())) { Lost("box_refused"); return; }
            placedMs = Now();
            placing = client;  // Update waits for the fixture alone, no longer than ArriveWaitMs
            sentMs = elapsed;
            placed = true;
            caughtMs.reset();
            voidFrom.reset();
            row = V::BoxStim{};
            row.trigger = at->entry;
            row.client = client;
            row.guid = guid;
            row.live = L::LandingIsland(*under, states) == *under;
            return;
        }
        if (!caughtMs && !who->IsBeingTeleported() && who->IsInAreaTriggerRadius(at))
        {
            row.inBox = true;
            if (client && !sent)
            {
                sent = true;
                if (!Send(player, at->entry, "box"))
                    return;
                row.inCall = S::CaughtMs(placedMs, Now(), vp->MsSinceCaught(who->GetGUID())).has_value();
            }
        }
        // The poll can be faster than this tick: a playerbot caught out of the box was in it.
        for (Port const& port : Taken(ports))
            row.inBox = row.inBox || (!client && port.guid == guid && InBox(at, port.from));
        for (Called const& call : Taken(called))
            row.handled = row.handled || (call.guid == guid && call.trigger == at->entry && call.scripted);
        if (!caughtMs)
        {
            caughtMs = S::CaughtMs(placedMs, Now(), vp->MsSinceCaught(who->GetGUID()));
            if (caughtMs && !client)
                polledMs = placedMs + *caughtMs;
        }
        if (!caughtMs && !who->IsBeingTeleported() && !voidFrom && OverVoid(map, who))
            voidFrom = Now();
        uint64 const until = caughtMs ? placedMs + *caughtMs : Now();
        row.voidMs = voidFrom && until > *voidFrom ? uint32(until - *voidFrom) : 0;
        row.caughtMs = caughtMs;
        bool const givenUp = Now() - placedMs >= BoxWaitMs;
        if ((!caughtMs || who->IsBeingTeleported()) && !givenUp)
            return;
        if (!caughtMs || who->IsBeingTeleported())
        {
            BoxLine();
            StepOver();
            return;
        }
        row.island = IslandOf(who);
        row.dist = DistTo(who, L::CatchLanding(*under, states));
        BoxLine();
        StepDone();
    }

    void BoxLine()
    {
        placed = false;
        Line(V::FormatBoxStim(boxRow));
    }

    // S8: the held playerbot at each picked spot by the two gales, the fixture waiting at L1. A spot is taken only
    // while its gale blows. Its row is written at the landing after the catch, or when SpotWaitMs has passed since the
    // placement with nobody thrown over the void, or since the throw with no catch.
    void Spots(Player* player, Map* map)
    {
        Player* bot = Member(0);
        L::VortexPinnacleInstance* vp = L::InstanceOf(player);
        if (!bot) { Lost("party_member_gone"); return; }
        if (!vp) { Lost("vp_script_missing"); return; }
        if (Down(player)) { Lost("fixture_died"); return; }
        if (Down(bot)) { Lost("member_died"); return; }
        player->SetFullHealth();
        bot->SetFullHealth();
        if (First())
        {
            spots.clear();
            spotAt = 0;
            std::vector<S::Spot> hull;
            for (L::IslandHull const& corner : L::HullAltairus)
                hull.push_back({ corner.x, corner.y });
            std::array<std::vector<S::Spot>, L::HowlingGaleSpawns.size()> picked;
            float const reach = GaleReach();
            for (std::size_t g = 0; g < picked.size(); ++g)
                if (CreatureData const* gale = sObjectMgr->GetCreatureData(L::HowlingGaleSpawns[g]))
                    picked[g] = S::GaleSpots({ gale->posX, gale->posY }, reach, hull);
            // Each gale's best first, then each one's second: five in all.
            for (std::size_t rank = 0; rank < S::GaleSpotsMax; ++rank)
                for (std::size_t g = 0; g < picked.size(); ++g)
                    if (rank < picked[g].size() && spots.size() < S::GaleSpotsMax)
                    {
                        float const x = picked[g][rank].x, y = picked[g][rank].y;
                        float const z = sObjectMgr->GetCreatureData(L::HowlingGaleSpawns[g])->posZ;
                        spots.push_back({ L::HowlingGaleSpawns[g], Position(x, y, FloorAt(player, x, y, z)) });
                    }
            facts["gale_reach_yd"] = reach;
            facts["gale_spots"] = spots.size();
            if (spots.empty()) { Lost("gale_spots_missing"); return; }
            waitFrom = Now();
            L::Point const landing = L::CatchSpot(L::Island::Altairus);
            Place(player, landing.x, landing.y, landing.z, landing.o, "landing_refused");
            return;
        }
        if (spotAt >= spots.size())
        {
            StepDone();
            return;
        }
        GaleSpot const& spot = spots[spotAt];
        uint32 const guid = bot->GetGUID().GetCounter();
        V::GaleStim& row = galeRow;
        if (!placed)
        {
            L::GalePhase const phase = L::GalePhase(uint8(vp->GetData(spot.gale)));
            if (phase == L::GalePhase::Quiet)
            {
                if (Now() - waitFrom >= GaleWaitMs)
                    Lost("gale_stays_quiet");
                return;
            }
            Taken(gusts);
            if (!NearTo(bot, spot.at.GetPositionX(), spot.at.GetPositionY(), spot.at.GetPositionZ(),
                bot->GetOrientation()))
            { Lost("spot_refused"); return; }
            placedMs = Now();
            placed = true;
            hitMs.reset();
            caughtMs.reset();
            row = V::GaleStim{};
            row.spot = uint32(spotAt) + 1;
            row.phase = V::Phase(uint8(phase));
            return;
        }
        // The gust that threw it: the last one before it is over the void.
        for (Gust const& gust : Taken(gusts))
            if (gust.guid == guid && gust.ms >= placedMs && !row.overVoid)
            {
                row.hit = true;
                row.phase = gust.phase;
                hitMs = gust.ms;
            }
        if (hitMs && !caughtMs)
            caughtMs = S::CaughtMs(*hitMs, Now(), vp->MsSinceCaught(bot->GetGUID()));
        if (hitMs && !caughtMs && !bot->IsBeingTeleported() && OverVoid(map, bot))
            row.overVoid = true;
        row.caughtMs = caughtMs;
        if (caughtMs && !bot->IsBeingTeleported())
        {
            row.island = IslandOf(bot);
            row.dist = DistTo(bot, L::CatchLanding(L::Island::Altairus, L::StatesOf(*vp)));
        }
        else if (Now() - (row.overVoid ? *hitMs : placedMs) < SpotWaitMs)
            return;
        GaleLine();
        ++spotAt;
        waitFrom = Now();
    }

    // How far a gust reaches: the largest radius among 85159's effects.
    static float GaleReach()
    {
        float reach = 0.0f;
        if (SpellInfo const* gust = sSpellMgr->GetSpellInfo(V::GaleStrong))
            for (SpellEffectInfo const& effect : gust->GetEffects())
                if (effect.IsEffect())
                    reach = std::max(reach, effect.CalcRadius());
        return reach;
    }

    void GaleLine()
    {
        placed = false;
        Line(V::FormatGaleStim(galeRow));
    }

    // S7: 30004 as a client takes it while Ertan lives, relayed to the four behind him, then the watch.
    void Blocked(Player* player, Map* /*map*/)
    {
        if (Down(player)) { Lost("fixture_died"); return; }
        player->SetFullHealth();
        if (First())
        {
            Taken(ports);
            boxBots.clear();
            if (!SendTrigger(player, LegTrigger(Boss::Ertan), "blocked"))
                return;
            std::vector<uint32> bots;
            for (ObjectGuid guid : party)
                bots.push_back(guid.GetCounter());
            follow.emplace(player->GetGUID().GetCounter(), bots);
            clock.Begin(elapsed);
            return;
        }
        clock.Tick(elapsed);
        if (clock.GivenUp(BlockedWatchMs))
            StepDone();
    }

    // S7, every tick from the first trigger on, while the fixture is between two places too: who ported, where everyone
    // stands, and which of the four stood in 30004's box while Ertan lived.
    void Followers(Player* player, Map* map)
    {
        for (Port const& port : Taken(ports))
            follow->Ported(port.guid);
        InstanceScript* script = ScriptOf(map);
        bool const shut = script && !L::StatesOf(*script).ertanDone;
        AreaTrigger const* box = sObjectMgr->GetAreaTrigger(LegToAltairus);
        std::vector<S::MemberAt> members{ { player->GetGUID().GetCounter(), On(map, player) } };
        for (std::size_t i = 0; i < party.size(); ++i)
        {
            Player* bot = Member(i);
            if (!bot || bot->GetMap() != map)
                continue;
            if (bot->IsAlive())
                bot->SetFullHealth();
            members.push_back({ party[i].GetCounter(), On(map, bot) });
            if (shut && box && bot->IsInAreaTriggerRadius(box))
                boxBots.insert(party[i].GetCounter());
        }
        follow->Sample(members, Now());
    }

    bool Gathered(Player* player) const
    {
        for (std::size_t i = 0; i < party.size(); ++i)
            if (Player* bot = Member(i); !bot || !bot->IsWithinDistInMap(player, GatherYards))
                return false;
        return true;
    }

    // S7 with Ertan dead: the fixture back in the box, the four back with him as a leader waits for them, the trigger
    // again, then their way to B.
    void Follow(Player* player, Map* /*map*/)
    {
        if (Down(player)) { Lost("fixture_died"); return; }
        player->SetFullHealth();
        if (First())
        {
            clock.Begin(elapsed);
            Into(player, LegTrigger(Boss::Ertan));
            return;
        }
        clock.Tick(elapsed);
        if (!sent)
        {
            bool const gathered = Gathered(player);
            if (!gathered && !clock.GivenUp(GatherWaitMs))
                return;
            facts["gathered"] = gathered;
            if (!SendTrigger(player, LegTrigger(Boss::Ertan), "follow"))
                return;
            follow->Opened(Now());
            sent = true;
            clock.Begin(elapsed);
            return;
        }
        bool const all = follow->AllOver();
        if (!all && !clock.GivenUp(FollowWaitMs))
            return;
        FollowersLine();
        if (all)
            StepDone();
        else
            StepOver();
    }

    void FollowersLine()
    {
        Line(V::FormatFollowersStim(follow->Line(uint32(boxBots.size()))));
    }

    // The party first, masterless, ungrouped and sent home before the fixture leaves (Logout logs them out); then the
    // fixture, whole again.
    void Cleanup()
    {
        Disarm();
        seenIn.store(0, std::memory_order_release);
        follow.reset();
        Player* player = Human();
        for (std::size_t i = 0; i < party.size(); ++i)
            if (Player* bot = Member(i))
            {
                PlayerbotAI* ai = GET_PLAYERBOT_AI(bot);
                ai->SetMaster(nullptr);
                ai->ResetStrategies();  // S8's and S10's hold, too
                if (bot->GetGroup() && bot->GetGroup()->GetGUID() == partyGroup)
                    bot->GetGroup()->Disband();
                if (!bot->IsAlive())
                {
                    bot->ResurrectPlayer(1.0f);
                    bot->SpawnCorpseBones();
                }
                bot->CombatStop(true);
                bot->SetFullHealth();
                if (bot->GetMapId() != 0 && !bot->IsBeingTeleported())
                    bot->TeleportTo(0, HomePoint.GetPositionX(), HomePoint.GetPositionY(), HomePoint.GetPositionZ(),
                        0.f);
            }
        if (player && player->GetGroup() && player->GetGroup()->GetGUID() == partyGroup)
            player->GetGroup()->Disband();
        if (!player)
        {
            Release();
            return;
        }
        player->AttackStop();
        for (Boss boss : Bosses)
            for (uint32 spell : S::ListedAuras(boss))
                player->RemoveAurasDueToSpell(spell);
        if (!player->IsAlive())
        {
            player->ResurrectPlayer(1.0f);
            player->SpawnCorpseBones();
        }
        player->CombatStop(true);
        if (player->GetLevel() != FixtureLevel)
            player->GiveLevel(uint8(FixtureLevel));
        player->SetFullHealth();
        if (player->GetMapId() != 0 && !player->IsBeingTeleported())
            player->TeleportTo(0, HomePoint.GetPositionX(), HomePoint.GetPositionY(), HomePoint.GetPositionZ(), 0.f);
        Phase("home");
    }

    void AlsoFailed(std::string_view why)
    {
        failure += (failure.empty() ? "" : "; ") + std::string(why);
    }

    // Home on map 0, then unbound from map 657 so the next stimulus enters a fresh instance.
    void Home()
    {
        Player* player = Human();
        bool const home = player && !player->IsBeingTeleported() && player->GetMapId() == 0;
        if (!home && player && phaseMs < HomeMs)
            return;
        if (player && !home)  // left away from home and maybe bound: the next stimulus would fail for it
            AlsoFailed("home_unfinished");
        if (home && sInstanceSaveMgr->PlayerGetBoundInstance(player->GetGUID(), L::MapId, DUNGEON_DIFFICULTY_NORMAL))
            sInstanceSaveMgr->PlayerUnbindInstance(player->GetGUID(), L::MapId, DUNGEON_DIFFICULTY_NORMAL, true,
                player);
        Release();
    }

    void Release()
    {
        cleanup = Dojo::EndHumanFixture(start.token);
        if (!cleanup)
            AlsoFailed("human_cleanup_failed");
        if (!party.empty())
        {
            Phase("logout");
            return;
        }
        End(cleanup ? "done" : "cleanup_failed");
    }

    // Each tick, whoever of the party is online goes home to map 0, is unbound from map 657 there and logged out, a
    // login still in flight at an abort included: done once the party's login window has passed with nobody online
    // (T::PartyLogoutState).
    void Logout()
    {
        bool online = false;
        for (ObjectGuid guid : party)
        {
            Player* bot = ObjectAccessor::FindConnectedPlayer(guid);
            if (!bot)
                continue;
            online = true;
            bool const bound =
                sInstanceSaveMgr->PlayerGetBoundInstance(guid, L::MapId, DUNGEON_DIFFICULTY_NORMAL) != nullptr;
            switch (T::PartyStepOf(bot->IsInWorld(), bot->IsBeingTeleported(), bot->GetMapId() == 0, bound))
            {
                case T::PartyStep::Skip:
                    break;
                case T::PartyStep::Home:
                    bot->TeleportTo(0, HomePoint.GetPositionX(), HomePoint.GetPositionY(), HomePoint.GetPositionZ(),
                        0.f);
                    break;
                case T::PartyStep::UnbindAndLogout:
                    sInstanceSaveMgr->PlayerUnbindInstance(guid, L::MapId, DUNGEON_DIFFICULTY_NORMAL, true, bot);
                    [[fallthrough]];
                case T::PartyStep::Logout:
                    Dojo::LogoutRaidFixture(guid);
                    break;
            }
        }
        switch (T::PartyLogoutState(online, elapsed, phaseMs))
        {
            case T::PartyLogout::Wait:
                return;
            case T::PartyLogout::Failed:
                AlsoFailed("party_cleanup_failed");
                cleanup = false;
                break;
            case T::PartyLogout::Done:
                break;
        }
        End(cleanup ? "done" : "cleanup_failed");
    }

    bool CleaningUp() const { return state == "cleanup" || state == "home" || state == "logout"; }

    std::string Abort()
    {
        if (active && !CleaningUp())
            Fail("aborted");
        return "cleanup requested";
    }

    json Status() const
    {
        return { { "kind", "dojo-vp" }, { "format", 1 }, { "stimulus", S::KindName(start.kind) },
            { "token", start.token }, { "state", state }, { "failure", failure }, { "notes", notes },
            { "lines", lines }, { "facts", facts }, { "elapsed_ms", elapsed }, { "cleanup", cleanup } };
    }
};
Trial trial;

class Commands : public CommandScript
{
public:
    Commands() : CommandScript("DojoVpCommands") { }
    ChatCommandTable GetCommands() const override
    {
        static ChatCommandTable commands{ { "start", HandleStart, SEC_CONSOLE, Console::Yes },
            { "status", HandleStatus, SEC_CONSOLE, Console::Yes },
            { "abort", HandleAbort, SEC_CONSOLE, Console::Yes } };
        static ChatCommandTable dojo{ { "vp", commands } };
        return { { "dojo", dojo } };
    }
    static bool HandleStart(ChatHandler* h, Tail args)
    {
        h->SendSysMessage("dojo vp: " + trial.Start(std::string(args)));
        return true;
    }
    static bool HandleStatus(ChatHandler* h)
    {
        h->SendSysMessage("dojo-vp " + trial.Status().dump());
        return true;
    }
    static bool HandleAbort(ChatHandler* h)
    {
        h->SendSysMessage("dojo vp: " + trial.Abort());
        return true;
    }
};

class Ticks : public WorldScript
{
public:
    Ticks() : WorldScript("DojoVpStimulusTicks", { WORLDHOOK_ON_UPDATE }) { }
    void OnUpdate(uint32 diff) override { trial.Update(diff); }
};
}  // namespace

void AddSC_dojo_vp_stimulus()
{
    new Summons();
    new Ports();
    new Triggers();
    new Gusts();
    new Strikes();
    new Fights();
    new Commands();
    new Ticks();
}
#else
void AddSC_dojo_vp_stimulus() { }
#endif
#else
void AddSC_dojo_vp_stimulus() { }
#endif
