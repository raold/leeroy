// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#include "DojoTottStimulus.h"
#if DOJO_TRAINING_BUILD
#if defined(DOJO_OFFLINE_ACCEPTANCE) && DOJO_OFFLINE_ACCEPTANCE
// The Throne of the Tides gate's stimuli (tot-dojo-gate S1-S4 and S6), each run by the human fixture, Dojomaster, in a
// normal instance of map 643, driven from the world thread one tick at a time:
//   wipe           S1: Neptulon's gossip taken as a client takes it, his phase 2, the fixture killed (the wipe), his
//                  gossip back, taken again, and phase 2 again.
//   quickkill      S3: one boss killed two seconds into its pull (Ghur'sha's: Erunak let go; Ozumat's: his phase 3,
//                  killed by his beaten blow), with each of its PlayerAuras on the fixture at the kill, the fixture
//                  then out of every live hazard, and the four bosses' auras he still has one second later. Ozumat's
//                  also proves that he and his sappers don't heal themselves: a sapper's health is halved and read
//                  3 s later, before the sappers die, and so is his, before his kill, which comes that second later.
//   elevator       S6: four playerbots grouped under the fixture 30 yd behind it, the up trigger taken as a client
//                  takes it, and each member's way up watched.
//   restart-prep   S2: Naz'jar killed and the defense system used as a client uses it, then the fixture logged out
//                  inside, saved in that instance with Ulthok not yet summoned.
//   restart        S2: after the worldserver restarted, the fixture back in that instance, Ulthok's summon trigger
//                  taken as a client takes it, then a pull.
//   sentries-prep  S4: the four Tainted Sentries killed, the corruptions' 65 s, then the fixture logged out inside.
//   sentries       S4: after the restart, back in that instance: door 4 and the living corruptions.
// Each ends in one dojo_tott_stim line (the preps in none). A stimulus that cannot set its case up ends in a failure
// and no line, so the judge calls it no data. Every stimulus but the preps then sends the fixture home to map 0 and
// unbinds it from map 643, so the next one enters a fresh instance.
#include "DojoFixtureWatch.h"
#include "DojoHuman.h"
#include "DojoRaid.h"
#include "DojoRuntime.h"
#include "DojoStonecoreRun.h"
#include "DojoTott.h"
#include "DojoTottStim.h"
#include "LeeroyTottPolicy.h"
#include "ThroneOfTheTides.h"
#include "AccountMgr.h"
#include "CellImpl.h"
#include "CharacterCache.h"
#include "Chat.h"
#include "CommandScript.h"
#include "Creature.h"
#include "DynamicObject.h"
#include "Engine.h"
#include "GameObject.h"
#include "GossipDef.h"
#include "GridNotifiers.h"
#include "GridNotifiersImpl.h"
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
#include "ScriptedGossip.h"
#include "SpellAuras.h"
#include "SpellInfo.h"
#include "SpellMgr.h"
#include "TemporarySummon.h"
#include "TypeContainerVisitor.h"
#include "WorldPacket.h"
#include "WorldScript.h"
#include "WorldSession.h"
#include <nlohmann/json.hpp>
#include <algorithm>
#include <array>
#include <atomic>
#include <limits>
#include <list>
#include <mutex>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

namespace
{
using nlohmann::json;
using namespace Acore::ChatCommands;
namespace S = Dojo::TottStim;
namespace L = Leeroy::Tott;
using Dojo::Tott::Boss;

constexpr char const* FixtureName = "Dojomaster";
constexpr uint32 FixtureLevel = 80;
constexpr uint32 TrialMs = 360000;       // the whole stimulus, cleanup aside: S1 reaches Ozumat's phase 2 twice
constexpr uint32 EnterMs = 30000;        // the far teleport into map 643
constexpr uint32 SettleMs = 3000;        // at a spot, before a reading
constexpr uint32 ForceAfterMs = 3000;    // a pull nobody answered by proximity is forced
constexpr uint32 EngageWaitMs = 10000;   // the boss in its fight after the pull
constexpr uint32 PhaseTwoMs = S::PhaseTwoWaitMs;  // Neptulon's phase 2 comes 96 s after his start, Ozumat 3 s and the
                                                  // sappers 4.5 s into it
constexpr uint32 PhaseThreeMs = 30000;   // Ozumat attackable about 11 s after the third sapper died
constexpr uint32 WipeMs = 5000;          // his encounter failed after the fixture's death (checked 100 ms on)
constexpr uint32 UlthokReadyMs = 20000;  // his intro: summoned, home, a roar, ready about 8 s after the summon
constexpr uint32 CorruptionsMs = 65000;  // every corruption's first life ends within 60 s, its despawn 3 s later
constexpr uint32 PartyMs = 30000;        // S6's four logged in, and later teleported in
constexpr uint32 LeaderUpMs = 5000;      // the fixture upstairs after the trigger's handler
constexpr uint32 HomeMs = 30000;         // the far teleport home
constexpr uint32 ReloginMs = 30000;      // the fixture logged in again, for S6's mgr check
constexpr float NearYards = 4.0f;
constexpr float GossipYards = 2.0f;      // inside INTERACTION_DISTANCE with both reaches
constexpr float UseYards = 1.5f;         // inside a gameobject's interaction distance
constexpr float BehindYards = 30.0f;
using S::ScanYards;  // the search about the fixture, which also bounds S3's exit pools
constexpr float Pi = 3.14159265f;
constexpr uint32 MindFogSummon = 76234;  // Ghur'sha's Mind Fog: its duration is the fog's
constexpr uint32 MindFogAura = 76230;    // the fog's enemy area aura on itself, one of his PlayerAuras
constexpr uint32 ElevatorUp = 30000;     // R13's up trigger (patches/mod-playerbots/TOTT.md, patch 0094)
// The portal's areatrigger_teleport row. The elevator's 30000 and 30001 also lead into map 643, so the first row the
// world finds into the map may be an elevator stop.
constexpr uint32 EntranceTrigger = 6201;
constexpr uint32 OzumatBlight = 83585;   // Ozumat.cpp's SPELL_BLIGHT_OF_OZUMAT, on him 3.5 s after his summon
// Ozumat's Blights (44801 from his Blight's pulses, 44834 from phase 3's start) and the pulse their auras cast every
// 0.5 s on whoever is within its radius (83525's 83561, 83607's 83608).
constexpr std::array<std::pair<uint32, uint32>, 2> Blights = { { { L::NPC_BLIGHT_OF_OZUMAT, 83561 },
                                                                  { L::NPC_BLIGHT_OF_OZUMAT_2, 83608 } } };
constexpr uint32 NeptulonStart = GOSSIP_ACTION_INFO_DEF + 1;  // Ozumat.cpp's GOSSIP_ACTION_START
static_assert(NOT_STARTED == 0 && IN_PROGRESS == 1 && FAIL == 2 && DONE == 3 && SPECIAL == 4 && TO_BE_DECIDED == 5,
    "S::EncounterStateName names the core's EncounterState in its order");
constexpr char const* UlthokSummonScript = "at_tott_commander_ulthok_summon";
constexpr std::array<char const*, 4> PartyNames = { "Dojotank", "Dojoheala", "Dojodpsa", "Dojodpsb" };
Position const HomePoint(-8833.0f, 626.0f, 94.0f, 0.f);  // map 0: where the fixture's preparation leaves him

uint32 BossIndex(Boss boss) { return uint32(boss); }

using SpawnRef = std::pair<ObjectGuid::LowType, CreatureData const*>;
struct SpawnTable
{
    std::vector<SpawnRef> nazjar, erunak, neptulon, sentries, corruptions;
    std::vector<GameObjectData const*> door4, defense;
};

// Map 643's spawns the stimuli use, read once: the world database's spawns do not change while the world runs.
// Ulthok and Ozumat are summoned, and Ghur'sha rides Erunak.
SpawnTable const& Table()
{
    static SpawnTable const table = [] {
        SpawnTable t;
        for (auto const& [spawnId, data] : sObjectMgr->GetAllCreatureData())
        {
            if (data.mapid != L::MapId)
                continue;
            if (data.id == L::BOSS_LADY_NAZJAR)
                t.nazjar.emplace_back(spawnId, &data);
            else if (data.id == L::NPC_ERUNAK_STONESPEAKER)
                t.erunak.emplace_back(spawnId, &data);
            else if (data.id == L::NPC_NEPTULON)
                t.neptulon.emplace_back(spawnId, &data);
            else if (data.id == L::NPC_TAINTED_SENTRY)
                t.sentries.emplace_back(spawnId, &data);
            else if (data.id == L::NPC_UNSTABLE_CORRUPTION)
                t.corruptions.emplace_back(spawnId, &data);
        }
        for (auto const& [spawnId, data] : sObjectMgr->GetAllGOData())
        {
            if (data.mapid != L::MapId)
                continue;
            if (data.id == L::GO_DOODAD_ABYSSAL_MAW_DOOR_4)
                t.door4.push_back(&data);
            else if (data.id == L::GO_THRONE_OF_THE_TIDES_DEFENSE_SYSTEM)
                t.defense.push_back(&data);
        }
        return t;
    }();
    return table;
}

// Why the world cannot hold the stimuli: map 643's instance script, its entrance, and the spawns they use.
std::string DataRefusal()
{
    InstanceTemplate const* instance = sObjectMgr->GetInstanceTemplate(L::MapId);
    if (!instance || !instance->ScriptId || sObjectMgr->GetScriptName(instance->ScriptId) != L::ScriptName ||
        !ScriptRegistry<InstanceMapScript>::GetScriptById(instance->ScriptId))
        return "tott_script_unresolved";
    AreaTriggerTeleport const* entrance = sObjectMgr->GetAreaTriggerTeleport(EntranceTrigger);
    if (!entrance || entrance->target_mapId != L::MapId)
        return "tott_entrance_missing";
    SpawnTable const& t = Table();
    if (t.nazjar.size() != 1 || t.erunak.size() != 1 || t.neptulon.size() != 1 || t.sentries.size() != 4 ||
        t.corruptions.empty())
        return "tott_spawns_missing";
    if (t.door4.size() != 1 || t.defense.size() != 1)
        return "tott_objects_missing";
    return {};
}

// Ulthok's summon trigger, by its script's name: the trigger's id is the conversion's.
uint32 UlthokTrigger()
{
    for (auto const& [trigger, script] : sObjectMgr->GetAllAreaTriggerScriptData())
        if (sObjectMgr->GetScriptName(script) == UlthokSummonScript)
            if (AreaTrigger const* at = sObjectMgr->GetAreaTrigger(trigger); at && at->map == L::MapId)
                return trigger;
    return 0;
}

// S3's proof for one unit: its health halved, then read S::RegenReadMs later.
struct Regen
{
    ObjectGuid unit;
    uint32 maxHealth = 0, half = 0, halvedAt = 0;
    bool done = false;
};

// The creature of a spawn in this instance: the object stays when it dies or despawns with a respawn time.
Creature* Spawned(Map* map, ObjectGuid::LowType spawnId)
{
    auto const range = map->GetCreatureBySpawnIdStore().equal_range(spawnId);
    return range.first == range.second ? nullptr : range.first->second;
}

// A spawn's creature, its grid loaded first if it is not there yet.
Creature* Loaded(Map* map, SpawnRef const& spawn)
{
    if (Creature* c = Spawned(map, spawn.first))
        return c;
    map->LoadGrid(spawn.second->posX, spawn.second->posY);
    return Spawned(map, spawn.first);
}

InstanceScript* ScriptOf(Map* map)
{
    InstanceMap* instance = map ? map->ToInstanceMap() : nullptr;
    return instance ? instance->GetInstanceScript() : nullptr;
}

// An object the instance registers (ObjectData), its grid loaded first.
GameObject* LoadedObject(Map* map, GameObjectData const* data, uint32 type)
{
    map->LoadGrid(data->posX, data->posY);
    InstanceScript* script = ScriptOf(map);
    return script ? script->GetGameObject(type) : nullptr;
}

Creature* ByData(Map* map, uint32 type)
{
    InstanceScript* script = ScriptOf(map);
    return script ? script->GetCreature(type) : nullptr;
}

Creature* Neptulon(Map* map) { return Loaded(map, Table().neptulon.front()); }

bool OzumatAlive(Map* map)
{
    Creature* ozumat = ByData(map, L::DATA_OZUMAT);
    return ozumat && ozumat->IsInWorld() && ozumat->IsAlive();
}

// Door 4's wing: the sentries, the corruptions and the door, whose grids nothing else loads from where the fixture
// stands.
void LoadWing(Map* map)
{
    for (SpawnRef const& s : Table().sentries)
        map->LoadGrid(s.second->posX, s.second->posY);
    for (SpawnRef const& c : Table().corruptions)
        map->LoadGrid(c.second->posX, c.second->posY);
    map->LoadGrid(Table().door4.front()->posX, Table().door4.front()->posY);
}

uint32 LivingCorruptions(Map* map)
{
    uint32 alive = 0;
    for (SpawnRef const& spawn : Table().corruptions)
        if (Creature* c = Spawned(map, spawn.first); c && c->IsInWorld() && c->IsAlive())
            ++alive;
    return alive;
}

// A boss in its fight. Erunak's engage already sets Ghur'sha's encounter in progress, so his own counts only once he
// is selectable and engaged.
bool InFight(Creature* boss, Map* map, Boss which)
{
    if (!boss || !boss->IsAlive() || boss->IsInEvadeMode())
        return false;
    if (which == Boss::Ghursha)
        return boss->IsEngaged() && !boss->HasUnitFlag(UNIT_FLAG_NOT_SELECTABLE);
    InstanceScript* script = ScriptOf(map);
    return boss->IsEngaged() || (script && script->GetBossState(BossIndex(which)) == IN_PROGRESS);
}

// The four bosses' PlayerAuras together: the quick kill counts all of them, stricter than the killed boss's own.
std::vector<uint32_t> AllPlayerAuras()
{
    std::vector<uint32_t> all;
    for (uint32 boss = 0; boss < Dojo::Tott::BossCount; ++boss)
        for (uint32 spell : L::PlayerAuras(boss))
            if (std::find(all.begin(), all.end(), spell) == all.end())
                all.push_back(spell);
    return all;
}

// Spots on rings about `from` that `from` can see, on ground, and with `walk` reaches along the navmesh in a
// near-straight line (DojoBrcStimulus.cpp's).
std::vector<S::Candidate> Candidates(Unit* from, std::initializer_list<float> radii, bool walk = true)
{
    std::vector<S::Candidate> out;
    Map* map = from->GetMap();
    for (float radius : radii)
        for (S::Spot spot : S::Ring({ from->GetPositionX(), from->GetPositionY(), from->GetPositionZ() }, radius, 16))
        {
            float const z = map->GetHeight(from->GetPhaseMask(), spot.x, spot.y, spot.z + 5.0f, true, 15.0f);
            S::Candidate c{ { spot.x, spot.y, z }, false };
            if (z > INVALID_HEIGHT + 1.0f && from->IsWithinLOS(spot.x, spot.y, z + 2.0f))
            {
                if (!walk)
                    c.reachable = true;
                else
                {
                    PathGenerator path(from);
                    c.reachable = path.CalculatePath(spot.x, spot.y, z, false) &&
                        path.GetPathType() == PATHFIND_NORMAL && path.getPathLength() <= radius * 1.5f;
                }
            }
            out.push_back(c);
        }
    return out;
}

// The map's pools of a persistent area aura a creature cast (DojoBrcStimulus.cpp's), as ExitSpot reads them.
struct PoolWorker
{
    std::vector<S::Pool> pools;

    void Visit(std::unordered_map<ObjectGuid, DynamicObject*>& objects)
    {
        for (auto const& [guid, pool] : objects)
        {
            if (!pool->IsInWorld() || !pool->GetCasterGUID().IsCreatureOrVehicle())
                continue;
            SpellInfo const* info = sSpellMgr->GetSpellInfo(pool->GetSpellId());
            if (info && info->HasEffect(SPELL_EFFECT_PERSISTENT_AREA_AURA))
                pools.push_back({ { pool->GetPositionX(), pool->GetPositionY(), pool->GetPositionZ() },
                                  pool->GetRadius() });
        }
    }

    template<class T>
    void Visit(std::unordered_map<ObjectGuid, T*>&) { }
};

// The largest radius among a spell's effects, an area pulse's reach: none when the spell is missing or has no radius.
std::optional<float> PulseRadius(uint32 spell)
{
    std::vector<float> radii;
    if (SpellInfo const* info = sSpellMgr->GetSpellInfo(spell))
        for (SpellEffectInfo const& effect : info->GetEffects())
            radii.push_back(effect.CalcRadius());
    return S::PulseReach(radii);
}

// Each living Blight of Ozumat within ScanYards of the fixture, with its pulse.
std::vector<std::pair<Creature*, uint32>> LivingBlights(Player* player)
{
    std::vector<std::pair<Creature*, uint32>> living;
    for (auto const& [entry, pulse] : Blights)
    {
        std::list<Creature*> found;
        player->GetCreatureListWithEntryInGrid(found, entry, ScanYards);
        for (Creature* blight : found)
            if (blight->IsInWorld() && blight->IsAlive())
                living.emplace_back(blight, pulse);
    }
    return living;
}

// Every live hazard about the fixture: the map's pools, each living Mind Fog as a pool of its aura's radius, and each
// living Blight of Ozumat as one of its pulse's, if the spell gives one (83608's covers the room: S::ExitPools).
std::vector<S::Pool> Hazards(Player* player)
{
    PoolWorker worker;
    TypeContainerVisitor<PoolWorker, MapStoredObjectTypesContainer> visitor(worker);
    visitor.Visit(player->GetMap()->GetObjectsStore());
    float radius = 0.0f;
    if (SpellInfo const* info = sSpellMgr->GetSpellInfo(MindFogAura))
        for (SpellEffectInfo const& effect : info->GetEffects())
            if (effect.Effect == SPELL_EFFECT_APPLY_AREA_AURA_ENEMY)
                radius = std::max(radius, effect.CalcRadius());
    std::list<Creature*> fogs;
    player->GetCreatureListWithEntryInGrid(fogs, L::NPC_MIND_FOG, ScanYards);
    for (Creature* fog : fogs)
        if (fog->IsAlive())
            worker.pools.push_back({ { fog->GetPositionX(), fog->GetPositionY(), fog->GetPositionZ() }, radius });
    for (auto const& [blight, pulse] : LivingBlights(player))
        if (std::optional<float> const radius = PulseRadius(pulse))
            worker.pools.push_back({ { blight->GetPositionX(), blight->GetPositionY(), blight->GetPositionZ() },
                                     *radius });
    return worker.pools;
}

S::Candidate Here(Player* player)
{
    return { { player->GetPositionX(), player->GetPositionY(), player->GetPositionZ() }, true };
}

// A client's packet as WorldSession::Update's receive loop handles it (WorldSession.cpp:515-609 at core 020e207d), on
// the fixture's socketless session, whose queue that loop reads only while a socket is set: its STATUS_LOGGEDIN
// branch for a player in the world, CanPacketReceive (where playerbots relays it to a master's bots), then the opcode's
// handler, in the world thread, as the loop runs a thread-unsafe one, with its catch of a read past the packet's end
// (627-666: the packet is skipped). The loop's AntiDOS evaluation is skipped (the receipt's antidos_skipped), and so
// are its timer metric and LogUnprocessedTail (the receipt keeps the unread bytes). RECEIVE_LOOP in tott_stim.py pins
// that loop, so a step the core adds there refuses the run.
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

// S6's watch of where each teleport went, from the hook that runs before every teleport, in whichever map thread
// moves the player. Armed only while S6 watches; the world thread drains it between map updates.
struct Teleport
{
    ObjectGuid guid;
    uint32 map = 0;
    float x = 0.0f, y = 0.0f, z = 0.0f;
};
std::atomic<bool> watching{ false };
std::mutex teleportsLock;
std::vector<Teleport> teleports;
constexpr std::size_t TeleportsKept = 1000;

class TeleportWatch : public PlayerScript
{
public:
    TeleportWatch() : PlayerScript("DojoTottTeleports", { PLAYERHOOK_ON_BEFORE_TELEPORT }) { }

    bool OnPlayerBeforeTeleport(Player* player, uint32 mapid, float x, float y, float z, float /*orientation*/,
        uint32 /*options*/, Unit* /*target*/) override
    {
        if (!watching.load(std::memory_order_acquire))
            return true;
        std::lock_guard<std::mutex> guard(teleportsLock);
        if (teleports.size() < TeleportsKept)
            teleports.push_back({ player->GetGUID(), mapid, x, y, z });
        return true;
    }
};

std::vector<Teleport> TakeTeleports()
{
    std::vector<Teleport> taken;
    std::lock_guard<std::mutex> guard(teleportsLock);
    taken.swap(teleports);
    return taken;
}

struct Trial
{
    S::Start start;
    std::string state = "idle", failure;
    std::vector<std::string> lines, notes;
    json facts = json::object();
    uint32 elapsed = 0, phaseMs = 0, instance = 0;
    bool active = false, cleanup = false, entered = false;
    // S1: the fixture's death is behind him, and Ozumat was still alive as the second attempt started
    bool wiped = false, leftOver = false;
    uint64 wipedMs = 0;
    std::optional<uint64> gossipBackMs;
    // S1 and S3's Ozumat: Neptulon's settle, counted from the tick he was loaded or seen back, and his start
    uint32 settleFrom = 0, settleTicks = 0, startedMs = 0;
    // S3's Ghur'sha: the blow at Erunak's floor, and the ticks waited for the release since
    bool blowLanded = false;
    uint32 releaseTicks = 0;
    // S2 and S3
    S::QuickKill clock;
    bool forced = false, summoned = false;
    uint32 ulthokTrigger = 0;
    std::optional<uint64> sappersUpMs;
    Regen sapperRegen, ozumatRegen;
    // S6
    std::vector<ObjectGuid> party;
    ObjectGuid partyGroup;
    bool mgrAdded = false, partyRefused = false;
    S::ElevatorWatch elevator{ std::vector<uint64_t>{} };
    S::Point top{};

    Player* Human() const { return Dojo::HumanFixture(start.token); }
    Player* Member(std::size_t i) const
    {
        Player* p = i < party.size() ? ObjectAccessor::FindConnectedPlayer(party[i]) : nullptr;
        return p && p->IsInWorld() && GET_PLAYERBOT_AI(p) ? p : nullptr;
    }
    // The first tick of a phase, once.
    bool First()
    {
        if (entered)
            return false;
        entered = true;
        return true;
    }
    void Phase(std::string const& next) { state = next; phaseMs = 0; entered = false; }
    void Fail(std::string_view why) { failure = std::string(why); Phase("cleanup"); }
    void Note(std::string const& note)
    {
        if (std::find(notes.begin(), notes.end(), note) == notes.end())
            notes.push_back(note);
    }
    void Line(std::string const& line)
    {
        lines.push_back(line);
        LOG_INFO("module.dojo", "{}", line);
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
        ObjectGuid const owner = sCharacterCache->GetCharacterGuidByName(FixtureName);
        if (!owner)
            return "fixture_missing";
        S::Kind const kind = parsed.start->kind;
        if (kind == S::Kind::Restart || kind == S::Kind::Sentries)
        {
            InstancePlayerBind const* bind = sInstanceSaveMgr->PlayerGetBoundInstance(owner, L::MapId,
                DUNGEON_DIFFICULTY_NORMAL);
            if (!bind || !bind->save || bind->save->GetInstanceId() != parsed.start->instance)
                return "fixture_not_bound_there";
        }
        uint32 trigger = 0;
        if (kind == S::Kind::Restart && !(trigger = UlthokTrigger()))
            return "ulthok_trigger_missing";
        std::vector<ObjectGuid> members;
        if (kind == S::Kind::Elevator)
        {
            AreaTrigger const* up = sObjectMgr->GetAreaTrigger(ElevatorUp);
            AreaTriggerTeleport const* to = sObjectMgr->GetAreaTriggerTeleport(ElevatorUp);
            if (!up || up->map != L::MapId || !to || to->target_mapId != L::MapId)
                return "elevator_trigger_missing";
            // The fixture's PlayerbotMgr logs in with him (PlayerbotMgr::OnPlayerLogin): above SelfBotLevel 2 it makes
            // him a bot (`self`), and with BotAutologin it logs his account's characters in.
            if (sPlayerbotAIConfig.SelfBotLevel > 2 || sPlayerbotAIConfig.BotAutologin)
                return "fixture_playerbot_mgr_unsafe";
            // A far-followed bot lands FollowDistance from the leader, who stands on the trigger's target: within
            // TargetYards it would read as the trigger's own teleport.
            if (sPlayerbotAIConfig.FollowDistance <= S::TargetYards)
                return "follow_distance_within_target";
            uint32 const account = AccountMgr::GetId("RNDBOTDOJO");
            for (char const* name : PartyNames)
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
        start = *parsed.start;
        failure.clear(); lines.clear(); notes.clear();
        facts = json::object();
        elapsed = instance = 0;
        cleanup = wiped = leftOver = forced = summoned = mgrAdded = false;
        sapperRegen = ozumatRegen = Regen();
        wipedMs = 0;
        gossipBackMs.reset();
        clock = S::QuickKill();
        sappersUpMs.reset();
        ulthokTrigger = trigger;
        party = members;
        partyGroup.Clear();
        std::vector<uint64_t> raw;
        for (ObjectGuid guid : party)
            raw.push_back(guid.GetRawValue());
        elevator = S::ElevatorWatch(raw);
        partyRefused = false;
        for (ObjectGuid guid : party)
            partyRefused = !Dojo::LoginRaidFixture(guid) || partyRefused;
        active = true;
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
        if (state == "relogin") { Relogin(); return; }
        if (elapsed > TrialMs) { Fail("tott_deadline"); return; }
        if (state == "login") { Login(); return; }
        Player* player = Human();
        if (!player) { Fail("tott_body_changed"); return; }
        if (player->IsBeingTeleported())
            return;
        if (state == "enter") { Enter(player); return; }
        Map* map = player->GetMap();
        if (map->GetId() != L::MapId || map->GetInstanceId() != instance) { Fail("tott_left_instance"); return; }
        if (state == "neptulon") Gossip(player, map);
        else if (state == "phase2") PhaseTwo(player, map);
        else if (state == "wipe") Wipe(player, map);
        else if (state == "gossip_back") GossipBack(player, map);
        else if (state == "sappers") Sappers(player, map);
        else if (state == "phase3") PhaseThree(player, map);
        else if (state == "ulthok_prep") UlthokPrep(player, map);
        else if (state == "ulthok_trigger") UlthokTriggerTaken(player, map);
        else if (state == "ulthok_wait") UlthokWait(player, map);
        else if (state == "erunak") Erunak(player, map);
        else if (state == "let_go") LetGo(player, map);
        else if (state == "beside") Beside(player, map);
        else if (state == "engage") Engage(player, map);
        else if (state == "kill") Kill(player, map);
        else if (state == "sample") Sample(player, map);
        else if (state == "defense") Defense(player, map);
        else if (state == "defense_wait") DefenseTaken(map);
        else if (state == "sentries_kill") SentriesKill(player, map);
        else if (state == "corruptions") Corruptions(player, map);
        else if (state == "door") Door(player, map);
        else if (state == "mgr") Mgr(player);
        else if (state == "party") Party(player);
        else if (state == "behind") Behind(player);
        else if (state == "party_in") PartyIn(player);
        else if (state == "fire") Fire(player);
        else if (state == "watch") Watch(player);
        else if (state == "prep_done") PrepDone(player);
    }

    bool PartyReady() const
    {
        for (std::size_t i = 0; i < party.size(); ++i)
            if (Player* p = Member(i); !p || p->IsBeingTeleported())
                return false;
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
        { Fail("unclean_tott_fixture"); return; }
        for (std::size_t i = 0; i < party.size(); ++i)
            if (Player* p = Member(i); p->GetGroup() || p->GetLevel() != FixtureLevel || !p->IsAlive())
            { Fail("unclean_party"); return; }
        Dojo::WatchFixture(player->GetGUID());
        Map* map = player->GetMap();
        if (start.kind == S::Kind::Restart || start.kind == S::Kind::Sentries)
        {
            // Back where the prep left him, or the case is not a restart.
            if (map->GetId() != L::MapId || map->GetInstanceId() != start.instance)
            { Fail("restart_instance_changed"); return; }
            instance = start.instance;
            facts["instance"] = instance;
            if (!Instanced(map))
                return;
            Phase(start.kind == S::Kind::Restart ? "ulthok_trigger" : "door");
            return;
        }
        if (map->GetId() == L::MapId) { Fail("unclean_tott_fixture"); return; }
        if (sInstanceSaveMgr->PlayerGetBoundInstance(player->GetGUID(), L::MapId, DUNGEON_DIFFICULTY_NORMAL))
        {
            sInstanceSaveMgr->PlayerUnbindInstance(player->GetGUID(), L::MapId, DUNGEON_DIFFICULTY_NORMAL, true,
                player);
            Note("unbound_old_instance");
        }
        // The world's own way in: the portal's area trigger.
        AreaTriggerTeleport const* entrance = sObjectMgr->GetAreaTriggerTeleport(EntranceTrigger);
        if (!entrance || entrance->target_mapId != L::MapId) { Fail("tott_entrance_missing"); return; }
        if (!player->TeleportTo(L::MapId, entrance->target_X, entrance->target_Y, entrance->target_Z,
            entrance->target_Orientation))
        { Fail("entry_refused"); return; }
        Phase("enter");
    }

    // The instance runs mod-leeroy's script; a map without it would make every reading meaningless.
    bool Instanced(Map* map)
    {
        InstanceMap* instanceMap = map->ToInstanceMap();
        if (!instanceMap || !instanceMap->GetInstanceScript() || instanceMap->GetScriptName() != L::ScriptName)
        {
            Fail("tott_script_missing");
            return false;
        }
        return true;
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
        instance = map->GetInstanceId();
        facts["instance"] = instance;
        if (!Instanced(map))
            return;
        switch (start.kind)
        {
            case S::Kind::Wipe:
                Phase("neptulon");
                break;
            case S::Kind::QuickKill:
                switch (start.boss)
                {
                    case Boss::Nazjar: Phase("beside"); break;
                    case Boss::Ulthok: Phase("ulthok_prep"); break;
                    case Boss::Ghursha: Phase("erunak"); break;
                    case Boss::Ozumat: Phase("neptulon"); break;
                }
                break;
            case S::Kind::Elevator:
                Phase("mgr");
                break;
            case S::Kind::RestartPrep:
                Phase("defense");
                break;
            case S::Kind::SentriesPrep:
                Phase("sentries_kill");
                break;
            case S::Kind::Restart:
            case S::Kind::Sentries:
                Fail("restart_entered");  // the second halves never teleport in
                break;
        }
    }

    // One client packet through Replay, its outcome in the receipt: the refusal, if any, and the bytes its handler
    // left unread. A refusal fails the stimulus.
    bool Send(Player* player, WorldPacket& packet, std::string const& what)
    {
        std::string const why = Replay(player, packet);
        Note("antidos_skipped");
        facts["replays"].push_back(json{ { "packet", what }, { "refusal", why },
            { "unread", packet.size() - std::min(packet.size(), packet.rpos()) } });
        if (!why.empty())
        {
            Fail(why);
            return false;
        }
        return true;
    }

    // Ozumat's phases keep the fixture and Neptulon whole: the murlocs and sappers fight Neptulon, and either death
    // would end the attempt the stimulus reads.
    void KeepWhole(Player* player, Map* map)
    {
        player->SetFullHealth();
        if (Creature* neptulon = Neptulon(map); neptulon && neptulon->IsAlive())
            neptulon->SetFullHealth();
    }

    // S1's line, from whichever tick settles the second attempt.
    void WipeLine(bool phase2)
    {
        Line(Dojo::Tott::FormatWipeStim(S::GossipBackMs(wipedMs, gossipBackMs, elapsed), phase2, leftOver));
        Phase("cleanup");
    }

    // Neptulon's attempt did not start or did not last. Before S1's wipe, and in S3, nothing is tested yet: a setup
    // fault. After it, a second attempt that works is what S1 tests, so its failing line is written.
    void Undone(std::string_view why)
    {
        if (start.kind != S::Kind::Wipe || !wiped)
        {
            Fail(why);
            return;
        }
        facts["second_attempt"] = why;
        WipeLine(false);
    }

    // From Neptulon's start to the stimulus's own wipe or kill his encounter stays IN_PROGRESS while the fixture
    // lives. Out of it, the start was undone: named at once with the state it fell to (S::StartHeldFailure).
    bool StartHeld(Player* player, Map* map)
    {
        InstanceScript* script = ScriptOf(map);
        uint32 const encounter =
            script ? uint32(script->GetBossState(L::DATA_OZUMAT)) : std::numeric_limits<uint32>::max();
        std::string_view const why = S::StartHeldFailure(encounter == IN_PROGRESS, player->IsAlive());
        if (why.empty())
            return true;
        facts["ozumat_state_after_start"] = S::EncounterStateName(encounter);
        facts["start_undone_phase"] = state;
        facts["start_undone_ms"] = elapsed - startedMs;  // from his start, whichever phase saw it undone
        Undone(why);
        return false;
    }

    // S1 and S3's Ozumat: beside Neptulon, then his gossip as a client opens and picks it, once he has settled: his
    // first Update after his load (Loaded) or his return runs his Reset, which would set a start before it back
    // (S::GossipSettled, from the tick he was loaded or seen back). The phase ends at once if he is not alive.
    void Gossip(Player* player, Map* map)
    {
        Creature* neptulon = Neptulon(map);
        if (!neptulon || !neptulon->IsAlive()) { Undone("neptulon_missing"); return; }
        if (First())
        {
            float x, y, z;
            neptulon->GetNearPoint(player, x, y, z, player->GetCombatReach(), GossipYards, neptulon->GetOrientation());
            player->NearTeleportTo(x, y, z, neptulon->GetAngle(x, y) + Pi);
            settleFrom = phaseMs;
            settleTicks = 0;
            return;
        }
        ++settleTicks;
        if (!S::GossipSettled(phaseMs - settleFrom, settleTicks))
            return;
        std::string const tag = wiped ? "gossip_again" : "gossip";
        facts[tag + "_settled_ms"] = phaseMs;
        WorldPacket hello(CMSG_GOSSIP_HELLO, 8);
        hello << neptulon->GetGUID();
        if (!Send(player, hello, tag + "_hello"))
            return;
        GossipMenu const& menu = player->PlayerTalkClass->GetGossipMenu();
        std::optional<uint32> option;
        for (auto const& [id, item] : menu.GetMenuItems())
            if (item.Sender == GOSSIP_SENDER_MAIN && item.OptionType == NeptulonStart)
                option = id;
        facts[tag + "_menu_items"] = menu.GetMenuItemCount();
        if (!option) { Undone("neptulon_no_gossip"); return; }
        leftOver = wiped && OzumatAlive(map);  // nobody has started the new attempt: he is the wiped one's
        WorldPacket select(CMSG_GOSSIP_SELECT_OPTION, 16);
        select << neptulon->GetGUID() << menu.GetMenuId() << *option;
        if (!Send(player, select, tag + "_select"))
            return;
        InstanceScript* script = ScriptOf(map);
        bool const started = script && script->GetBossState(L::DATA_OZUMAT) == IN_PROGRESS;
        facts[tag + "_started"] = started;
        if (!started) { Undone("neptulon_not_started"); return; }
        startedMs = elapsed;
        Phase(start.kind == S::Kind::Wipe ? "phase2" : "sappers");
    }

    // S1: phase 2 is Ozumat summoned. The first attempt's ends in the wipe; the second's is the reading.
    void PhaseTwo(Player* player, Map* map)
    {
        KeepWhole(player, map);
        if (!StartHeld(player, map))
            return;
        bool const alive = OzumatAlive(map);
        if (wiped)
        {
            S::PhaseTwo const again = S::PhaseTwoAgain(alive, phaseMs, leftOver);
            if (again == S::PhaseTwo::Wait)
                return;
            facts["phase2_again_ms"] = phaseMs;
            WipeLine(again == S::PhaseTwo::Reached);
            return;
        }
        if (!alive && phaseMs < PhaseTwoMs)
            return;
        if (std::string_view why = S::WipeFailure(alive); !why.empty()) { Fail(why); return; }
        facts["phase2_ms"] = phaseMs;
        Creature* ozumat = ByData(map, L::DATA_OZUMAT);
        Unit::Kill(ozumat, player);  // the wipe: the instance fails the attempt with nobody alive
        wipedMs = elapsed;           // S1's clock starts at his death, not at the FAIL it causes
        Phase("wipe");
    }

    // The attempt failed, or not in its time: S1 goes on either way, and a Neptulon who never offers his gossip again
    // reads the whole wait.
    void Wipe(Player* player, Map* map)
    {
        InstanceScript* script = ScriptOf(map);
        bool const failed = script && script->GetBossState(L::DATA_OZUMAT) == FAIL;
        if (!failed && phaseMs < WipeMs)
            return;
        wiped = true;
        facts["wipe_failed"] = failed;
        facts["wipe_fail_ms"] = phaseMs;
        if (!player->IsAlive())
        {
            player->ResurrectPlayer(1.0f);
            player->SpawnCorpseBones();
        }
        Phase("gossip_back");
    }

    // S1: Neptulon back with his gossip, or the whole wait read (long, a fail).
    void GossipBack(Player* player, Map* map)
    {
        player->SetFullHealth();
        Creature* neptulon = Neptulon(map);
        if (neptulon && neptulon->IsInWorld() && neptulon->IsAlive() && neptulon->HasNpcFlag(UNIT_NPC_FLAG_GOSSIP))
        {
            gossipBackMs = elapsed;
            Phase("neptulon");
            return;
        }
        if (S::GossipWaitOver(wipedMs, elapsed))
            WipeLine(false);
    }

    // S3: the unit's health halved, no more done to it, and read S::RegenReadMs later; its line is written there and
    // then. True once it is.
    bool ReadRegen(Regen& regen, Creature* unit, Dojo::Tott::RegenUnit which)
    {
        if (regen.done)
            return true;
        if (!regen.unit)
        {
            regen.unit = unit->GetGUID();
            regen.maxHealth = unit->GetMaxHealth();
            regen.half = regen.maxHealth / 2;
            regen.halvedAt = elapsed;
            unit->SetHealth(regen.half);
            return false;
        }
        uint32 const ms = elapsed - regen.halvedAt;
        if (ms < S::RegenReadMs)
            return false;
        regen.done = true;
        Line(Dojo::Tott::FormatRegen(which, regen.maxHealth, regen.half, unit->GetHealth(), ms));
        return true;
    }

    // S3's Ozumat: his three sappers, killed once all are summoned, he carries his Blight (S::SappersDue) and one of
    // them has shown that it doesn't heal itself.
    void Sappers(Player* player, Map* map)
    {
        KeepWhole(player, map);
        if (!StartHeld(player, map))
            return;
        Creature* neptulon = Neptulon(map);
        std::list<Creature*> found;
        if (neptulon)
            neptulon->GetCreatureListWithEntryInGrid(found, L::NPC_FACELESS_SAPPER, ScanYards);
        std::vector<Creature*> sappers;
        for (Creature* c : found)
            if (c->IsAlive())
                sappers.push_back(c);
        auto const halved = std::find_if(sappers.begin(), sappers.end(),
                                         [this](Creature* c) { return c->GetGUID() == sapperRegen.unit; });
        if (sapperRegen.unit && !sapperRegen.done && halved == sappers.end()) { Fail("regen_unit_lost"); return; }
        if (sappers.size() < 3)
        {
            if (phaseMs >= PhaseTwoMs)
                Fail("sappers_missing");
            return;
        }
        if (!sappersUpMs)
            sappersUpMs = elapsed;
        Creature* ozumat = ByData(map, L::DATA_OZUMAT);
        bool const blight = ozumat && ozumat->HasAura(OzumatBlight);
        bool const read = ReadRegen(sapperRegen, halved == sappers.end() ? sappers.front() : *halved,
                                    Dojo::Tott::RegenUnit::Sapper);
        S::SappersCall const call = S::SappersDue(blight, elapsed - *sappersUpMs);
        if (call == S::SappersCall::Wait || !read)
            return;
        facts["sappers_due_by"] = S::SappersCallName(call);
        facts["sappers_wait_ms"] = elapsed - *sappersUpMs;
        for (Creature* sapper : sappers)
            Unit::Kill(player, sapper);
        facts["sappers_killed"] = sappers.size();
        Phase("phase3");
    }

    // S3's Ozumat: his pull is the first sight of phase 3, him selectable.
    void PhaseThree(Player* player, Map* map)
    {
        KeepWhole(player, map);
        if (!StartHeld(player, map))
            return;
        Creature* ozumat = ByData(map, L::DATA_OZUMAT);
        if (!ozumat || !ozumat->IsAlive() || ozumat->HasUnitFlag(UNIT_FLAG_NOT_SELECTABLE))
        {
            if (phaseMs >= PhaseThreeMs)
                Fail("phase3_not_reached");
            return;
        }
        facts["phase3_ms"] = phaseMs;
        clock.Engaged(elapsed);
        Phase("kill");
    }

    // S3's Ulthok: Naz'jar dead, then the defense system's and Ulthok's progress, as their own scripts set it.
    void UlthokPrep(Player* player, Map* map)
    {
        Creature* nazjar = Loaded(map, Table().nazjar.front());
        InstanceScript* script = ScriptOf(map);
        if (!nazjar || !script) { Fail("nazjar_missing"); return; }
        if (nazjar->IsAlive())
            Unit::Kill(player, nazjar);
        script->SetData(L::DATA_CURRENT_EVENT_PROGRESS, uint32(L::Progress::DefenseSystem));
        script->SetData(L::DATA_CURRENT_EVENT_PROGRESS, uint32(L::Progress::UlthokArrived));
        facts["progress_after_prep"] = script->GetData(L::DATA_CURRENT_EVENT_PROGRESS);
        Phase("ulthok_wait");
    }

    // S2's restart: inside Ulthok's summon trigger, then the trigger as a client takes it.
    void UlthokTriggerTaken(Player* player, Map* map)
    {
        AreaTrigger const* at = sObjectMgr->GetAreaTrigger(ulthokTrigger);
        InstanceScript* script = ScriptOf(map);
        if (!at || !script) { Fail("ulthok_trigger_missing"); return; }
        if (First())
        {
            player->NearTeleportTo(at->x, at->y, at->z, player->GetOrientation());
            return;
        }
        facts["progress_before_trigger"] = script->GetData(L::DATA_CURRENT_EVENT_PROGRESS);
        bool const inTrigger = player->IsInAreaTriggerRadius(at);
        facts["in_trigger"] = inTrigger;
        // Outside its box the handler drops the packet unread (MiscHandler.cpp:754-759): a setup fault, no reading.
        if (std::string_view why = S::UlthokTriggerFailure(inTrigger); !why.empty()) { Fail(why); return; }
        WorldPacket packet(CMSG_AREATRIGGER, 4);
        packet << uint32(at->entry);
        if (!Send(player, packet, "areatrigger_ulthok"))
            return;
        facts["progress_after_trigger"] = script->GetData(L::DATA_CURRENT_EVENT_PROGRESS);
        Phase("ulthok_wait");
    }

    // The fixture dead before the pull is read, which reads like a boss who answers nobody: S2's fight has begun if
    // Ulthok or one of his did it; by any other hand it is the stimulus's own fault, with no reading. Asked before the
    // boss is looked for, since one that killed him may have left.
    bool FixtureLost(Player* player)
    {
        if (player->IsAlive())
            return false;
        S::FixtureDeath const death = Dojo::FixtureDeathAt(elapsed);
        facts["fixture_died"] = json{ { "by", death.by }, { "summoner", death.summoner }, { "spell", death.spell },
            { "at_ms", death.atMs }, { "phase", state } };
        if (start.kind == S::Kind::Restart && S::FightBegan(death))
        {
            summoned = true;  // he may have killed it in the tick he first showed
            Line(Dojo::Tott::FormatRestartStim(summoned, true, forced));
            Phase("cleanup");
        }
        else
            Fail(S::FixtureDied(death));
        return true;
    }

    // Ulthok summoned, then ready once his intro lets players at him. His summon trigger lies on a sentinel's path, so
    // the fixture is healed while it waits.
    void UlthokWait(Player* player, Map* map)
    {
        if (FixtureLost(player))
            return;
        player->SetFullHealth();
        Creature* ulthok = ByData(map, L::DATA_COMMANDER_ULTHOK);
        summoned = summoned || (ulthok && ulthok->IsAlive());
        bool const ready = ulthok && ulthok->IsAlive() && !ulthok->IsImmuneToPC() && !ulthok->IsInEvadeMode();
        if (!ready && phaseMs < UlthokReadyMs)
            return;
        facts["ulthok_summoned"] = summoned;
        facts["ulthok_ready_ms"] = phaseMs;
        if (ready) { Phase("beside"); return; }
        if (start.kind == S::Kind::Restart)
        {
            Line(Dojo::Tott::FormatRestartStim(summoned, false, false));
            Phase("cleanup");
            return;
        }
        Fail("ulthok_not_ready");
    }

    // The boss to pull is gone. S2 tests that Ulthok is there after the restart, so that is its failing line; S3 has
    // nothing to kill, a setup fault.
    void NoBoss()
    {
        if (start.kind != S::Kind::Restart)
        {
            Fail("boss_missing");
            return;
        }
        facts["boss_gone_in"] = state;
        Line(Dojo::Tott::FormatRestartStim(summoned, false, forced));
        Phase("cleanup");
    }

    // The boss a pull is for: S3's, or S2's Ulthok.
    Creature* Target(Map* map) const
    {
        Boss const which = start.kind == S::Kind::Restart ? Boss::Ulthok : start.boss;
        switch (which)
        {
            case Boss::Nazjar: return Loaded(map, Table().nazjar.front());
            case Boss::Ulthok: return ByData(map, L::DATA_COMMANDER_ULTHOK);
            case Boss::Ghursha: return ByData(map, L::DATA_MINDBENDER_GHURSHA);
            case Boss::Ozumat: return ByData(map, L::DATA_OZUMAT);
        }
        return nullptr;
    }
    Boss Which() const { return start.kind == S::Kind::Restart ? Boss::Ulthok : start.boss; }

    void Beside(Player* player, Map* map)
    {
        if (FixtureLost(player))
            return;
        Creature* boss = Target(map);
        if (!boss || !boss->IsAlive()) { NoBoss(); return; }
        float x, y, z;
        boss->GetNearPoint(player, x, y, z, player->GetCombatReach(), NearYards, boss->GetOrientation());
        player->NearTeleportTo(x, y, z, boss->GetAngle(x, y) + Pi);
        forced = false;
        Phase("engage");
    }

    // A pull by standing beside the boss; one nobody answered is forced after ForceAfterMs.
    void Engage(Player* player, Map* map)
    {
        if (FixtureLost(player))
            return;
        Creature* boss = Target(map);
        if (!boss || !boss->IsAlive()) { NoBoss(); return; }
        player->SetFullHealth();
        bool const engaged = InFight(boss, map, Which());
        if (!engaged && phaseMs < EngageWaitMs)
        {
            if (!forced && phaseMs >= ForceAfterMs)
            {
                forced = true;
                facts["forced_pull"] = true;
                if (boss->IsAIEnabled)
                    boss->AI()->AttackStart(player);
            }
            return;
        }
        if (start.kind == S::Kind::Restart)
        {
            facts["pull_ms"] = phaseMs;
            Line(Dojo::Tott::FormatRestartStim(summoned, engaged, forced));
            Phase("cleanup");
            return;
        }
        if (!engaged) { Fail("quickkill_no_pull"); return; }
        clock.Engaged(elapsed);
        Phase("kill");
    }

    // S3's Ghur'sha: Erunak pulled, then struck to the floor his hold keeps, which lets Ghur'sha go.
    void Erunak(Player* player, Map* map)
    {
        Creature* erunak = Loaded(map, Table().erunak.front());
        if (!erunak || !erunak->IsAlive()) { Fail("erunak_missing"); return; }
        if (First())
        {
            float x, y, z;
            erunak->GetNearPoint(player, x, y, z, player->GetCombatReach(), NearYards, erunak->GetOrientation());
            player->NearTeleportTo(x, y, z, erunak->GetAngle(x, y) + Pi);
            forced = false;
            blowLanded = false;
            return;
        }
        player->SetFullHealth();
        if (!erunak->IsEngaged())
        {
            if (!forced && phaseMs >= ForceAfterMs)
            {
                forced = true;
                facts["forced_erunak_pull"] = true;
                if (erunak->IsAIEnabled)
                    erunak->AI()->AttackStart(player);
            }
            if (phaseMs >= EngageWaitMs)
                Fail("erunak_no_pull");
            return;
        }
        Unit::DealDamage(player, erunak, erunak->GetHealth());
        facts["erunak_pct_after_blow"] = uint32(erunak->GetHealthPct());
        blowLanded = erunak->IsAlive() && L::ErunakReleased(erunak->GetHealth(), erunak->GetMaxHealth());
        facts["erunak_blow_landed"] = blowLanded;
        Phase("let_go");
    }

    // Ghur'sha let go and in his fight: his pull. His Mind Fog lands as in his fight: a fog he summons where the
    // fixture stands casts 76230 on itself, an enemy area aura its owner never carries, and takes the fixture in at
    // the fog's next update, well before the kill. Still no release once both its time and its ticks have passed: the
    // tick names what it shows (ReleaseFailure). A dead fixture fails at once.
    void LetGo(Player* player, Map* map)
    {
        if (!player->IsAlive()) { Fail("fixture_died"); return; }
        if (First())
            releaseTicks = 0;
        ++releaseTicks;
        player->SetFullHealth();
        Creature* ghursha = ByData(map, L::DATA_MINDBENDER_GHURSHA);
        if (!InFight(ghursha, map, Boss::Ghursha))
        {
            if (!S::ReleaseGivenUp(phaseMs, releaseTicks))
                return;
            Creature* erunak = Spawned(map, Table().erunak.front().first);
            S::ReleaseMoment moment;
            moment.ghurshaPresent = ghursha != nullptr;
            moment.ghurshaUnselectable = ghursha && ghursha->HasUnitFlag(UNIT_FLAG_NOT_SELECTABLE);
            moment.erunakAlive = erunak && erunak->IsAlive();
            moment.erunakEvading = erunak && erunak->IsInEvadeMode();
            moment.blowLanded = blowLanded;
            Fail(S::ReleaseFailure(moment));
            return;
        }
        facts["release_ms"] = phaseMs;
        clock.Engaged(elapsed);
        SpellInfo const* fog = sSpellMgr->GetSpellInfo(MindFogSummon);
        TempSummon* summon = fog ? ghursha->SummonCreature(L::NPC_MIND_FOG, player->GetPosition(),
            TEMPSUMMON_TIMED_DESPAWN, uint32(std::max(fog->GetDuration(), 1))) : nullptr;
        facts["mind_fog_summoned"] = summon != nullptr;
        if (!summon) { Fail("mind_fog_missing"); return; }
        Phase("kill");
    }

    // The kill, in a tick that first puts each of the boss's PlayerAuras on the fixture, cast by the boss (the Mind
    // Fog's is its fog's), so none can break, run out or move him before it, and the boss gets no update in between:
    // Ghur'sha's Enslave charms him, and a charmed fixture is no enemy of his. Ozumat's kill is his beaten blow (his
    // script holds him at 1 health and credits the kill). No line unless the boss is still in its fight and every aura
    // is on him.
    void Kill(Player* player, Map* map)
    {
        Creature* boss = Target(map);
        if (!player->IsAlive()) { Fail("fixture_died"); return; }
        if (start.boss == Boss::Ozumat)
        {
            KeepWhole(player, map);
            if (!StartHeld(player, map))  // to his beaten blow: its Complete sets DONE 3 s later, in the sample
                return;
        }
        S::KillMoment moment;
        moment.bossInFight = InFight(boss, map, start.boss);
        if (!moment.bossInFight) { Fail(S::KillFailure(moment)); return; }
        player->SetFullHealth();
        if (start.boss == Boss::Ozumat && !ReadRegen(ozumatRegen, boss, Dojo::Tott::RegenUnit::Ozumat))
            return;
        if (!clock.KillDue(elapsed))
            return;
        std::vector<uint32> const& spells = L::PlayerAuras(BossIndex(start.boss));
        for (uint32 spell : spells)
            if (spell != MindFogAura)
                boss->AddAura(spell, player);
        json auras = json::array();
        for (uint32 spell : spells)
        {
            bool const landed = player->HasAura(spell);
            if (!landed)
                moment.missing.push_back(spell);
            auras.push_back(json{ { "spell", spell }, { "landed", landed } });
        }
        moment.charmed = player->IsCharmed();
        facts["auras"] = auras;
        facts["charmed"] = moment.charmed;
        if (std::string_view why = S::KillFailure(moment); !why.empty()) { Fail(why); return; }
        if (start.boss == Boss::Ozumat)
        {
            facts["blights_at_kill"] = LivingBlights(player).size();
            json missing = json::array();
            for (auto const& blight : Blights)
                if (!PulseRadius(blight.second))
                    missing.push_back(blight.second);
            facts["blight_pulses_missing"] = missing;
            Unit::DealDamage(player, boss, boss->GetHealth());
            bool const beaten = boss->IsAlive() && boss->GetHealth() == 1;
            facts["ozumat_beaten"] = beaten;
            // The blow's ACTION_COMPLETE_ENCOUNTER unsummons Neptulon's summons, his Blights among them, which leave
            // the world and their auras in that call (Map::AddObjectToRemoveList runs CleanupsBeforeDelete).
            facts["blights_after_blow"] = LivingBlights(player).size();
            if (!beaten) { Fail("ozumat_not_beaten"); return; }
        }
        else
            Unit::Kill(player, boss);
        if (!LeaveHazards(player)) { Fail("no_pool_exit"); return; }
        clock.Killed(elapsed);
        if (!clock.InTime()) { Fail("quick_kill_late"); return; }
        Phase("sample");
    }

    // Right after the kill the fixture stands in no live hazard it can leave, so the count reads what the kill left and
    // not what a hazard puts back: his own spot when it is clear of them all, else the first exit on rings about him.
    // A pulse that covers the room is no exit pool (S::ExitPools): the count reads its aura on him.
    bool LeaveHazards(Player* player)
    {
        std::vector<S::Pool> const hazards = Hazards(player);
        std::vector<S::Pool> const pools = S::ExitPools(hazards);
        std::vector<S::Candidate> candidates{ Here(player) };
        std::optional<std::size_t> chosen = S::ExitSpot(candidates, pools);
        if (!chosen)
        {
            std::array<float, 3> const rings = S::ExitRings(pools);
            for (S::Candidate const& c : Candidates(player, { rings[0], rings[1], rings[2] }, false))
                candidates.push_back(c);
            chosen = S::ExitSpot(candidates, pools);
        }
        facts["hazards_at_kill"] = hazards.size();
        facts["exit_pools_at_kill"] = pools.size();
        facts["left_hazard"] = chosen.value_or(0) > 0;
        if (!chosen)
            return false;
        if (*chosen > 0)
        {
            S::Spot const& at = candidates[*chosen].at;
            player->NearTeleportTo(at.x, at.y, at.z, player->GetOrientation());
        }
        return true;
    }

    void Sample(Player* player, Map* map)
    {
        if (!clock.SampleDue(elapsed))
            return;
        std::vector<S::Pool> const hazards = Hazards(player);
        facts["hazard_alive_at_count"] = !hazards.empty();
        facts["blights_at_count"] = LivingBlights(player).size();
        facts["in_hazard_at_count"] = !S::ExitSpot({ Here(player) }, hazards).has_value();
        std::vector<std::vector<uint32_t>> players;
        map->DoForAllPlayers([&](Player* p) {
            std::vector<uint32_t> held;
            for (auto const& [spell, application] : p->GetAppliedAuras())
                held.push_back(spell);
            players.push_back(std::move(held));
        });
        if (InstanceScript* script = ScriptOf(map))
            facts["boss_state_after"] = uint32(script->GetBossState(BossIndex(start.boss)));
        Line(Dojo::Tott::FormatQuickKillStim(start.boss, uint32(clock.KillMs().value_or(0)),
            S::AurasLeft(players, AllPlayerAuras())));
        Phase("cleanup");
    }

    // S2's prep: Naz'jar dead (which frees the defense system), then the system opened as a client opens it: lock 81 makes
    // the core drop a bare CMSG_GAMEOBJ_USE (CanBeUsedDirectlyBy), so the client casts the lock's open spell at it, and
    // HandleCastSpellOpcode lets that exact spell through (GetSpellForLock). DojoTottStim.h's OpenLockCast.
    void Defense(Player* player, Map* map)
    {
        InstanceScript* script = ScriptOf(map);
        if (!script) { Fail("tott_script_missing"); return; }
        if (First())
        {
            GameObject* panel = LoadedObject(map, Table().defense.front(), L::DATA_THRONE_OF_THE_TIDES_DEFENSE_SYSTEM);
            Creature* nazjar = Loaded(map, Table().nazjar.front());
            if (!panel || !nazjar) { Fail("defense_setup_missing"); return; }
            if (nazjar->IsAlive())
                Unit::Kill(player, nazjar);
            facts["nazjar_done"] = script->GetBossState(L::DATA_LADY_NAZJAR) == DONE;
            facts["defense_selectable"] = !panel->HasGameObjectFlag(GO_FLAG_NOT_SELECTABLE);
            float x, y, z;
            panel->GetNearPoint(player, x, y, z, player->GetCombatReach(), UseYards, panel->GetOrientation());
            player->NearTeleportTo(x, y, z, panel->GetAngle(x, y) + Pi);
            return;
        }
        GameObject* panel = script->GetGameObject(L::DATA_THRONE_OF_THE_TIDES_DEFENSE_SYSTEM);
        if (!panel) { Fail("defense_missing"); return; }
        facts["progress_before_use"] = script->GetData(L::DATA_CURRENT_EVENT_PROGRESS);
        SpellInfo const* open = panel->GetSpellForLock(player);
        facts["open_spell"] = open ? open->Id : 0;
        if (!open) { Fail("defense_open_spell_unknown"); return; }
        std::vector<uint8_t> const body = S::OpenLockCast(1, open->Id, panel->GetGUID().GetRawValue());
        WorldPacket cast(CMSG_CAST_SPELL, body.size());
        cast.append(body.data(), body.size());
        if (!Send(player, cast, "cast_open_defense"))
            return;
        Phase("defense_wait");
    }

    // The open spell may be queued behind another or land a tick later: the progress gets DefenseWaitMs to read it.
    void DefenseTaken(Map* map)
    {
        static_assert(uint32(L::Progress::DefenseSystem) == Dojo::Tott::Id::DefenseSystemUsed,
            "the observer's and the stimulus's defense progress are mod-leeroy's");
        InstanceScript* script = ScriptOf(map);
        if (!script) { Fail("tott_script_missing"); return; }
        uint32 const progress = script->GetData(L::DATA_CURRENT_EVENT_PROGRESS);
        S::DefenseWait const step = S::DefenseWaitState(progress, phaseMs);
        if (step == S::DefenseWait::Wait)
            return;
        facts["progress_after_use"] = progress;
        facts["defense_wait_ms"] = phaseMs;
        if (step == S::DefenseWait::NotUsed) { Fail("defense_not_used"); return; }
        Phase("prep_done");
    }

    // S4's prep: the four sentries killed, which opens door 4 and ends the wing's respawns; then the fixture by the
    // door, where the corruptions' clocks run.
    void SentriesKill(Player* player, Map* map)
    {
        LoadWing(map);
        uint32 killed = 0;
        for (SpawnRef const& spawn : Table().sentries)
            if (Creature* sentry = Spawned(map, spawn.first); sentry && sentry->IsAlive())
            {
                Unit::Kill(player, sentry);
                ++killed;
            }
        GameObject* door = LoadedObject(map, Table().door4.front(), L::DATA_ABYSSAL_MAW_DOOR_4);
        bool const open = door && door->GetGoState() == GO_STATE_ACTIVE;
        facts["sentries_killed"] = killed;
        facts["door4_open_at_prep"] = open;
        facts["corruptions_alive_at_open"] = LivingCorruptions(map);
        if (killed != Table().sentries.size()) { Fail("sentries_missing"); return; }
        if (!open)  // what S4 tests: its failing line now, since the prep's failure keeps the restart from it
        {
            Line(Dojo::Tott::FormatSentriesStim(false, LivingCorruptions(map)));
            Fail("door4_not_opened");
            return;
        }
        float x, y, z;
        door->GetNearPoint(player, x, y, z, player->GetCombatReach(), NearYards, door->GetOrientation());
        player->NearTeleportTo(x, y, z, player->GetOrientation());
        Phase("corruptions");
    }

    // The corruptions run out their clocks (one despawn each, saved a year out): then the logout.
    void Corruptions(Player* player, Map* map)
    {
        if (!player->IsAlive()) { Fail("fixture_died"); return; }
        player->SetFullHealth();
        if (phaseMs < CorruptionsMs)
            return;
        facts["corruptions_alive_at_logout"] = LivingCorruptions(map);
        Phase("prep_done");
    }

    // S4: after the restart, door 4 and the living corruptions, read from beside the door once the wing is loaded.
    void Door(Player* player, Map* map)
    {
        GameObject* door = LoadedObject(map, Table().door4.front(), L::DATA_ABYSSAL_MAW_DOOR_4);
        if (First())
        {
            LoadWing(map);
            if (!door) { Fail("door4_missing"); return; }
            float x, y, z;
            door->GetNearPoint(player, x, y, z, player->GetCombatReach(), NearYards, door->GetOrientation());
            player->NearTeleportTo(x, y, z, player->GetOrientation());
            return;
        }
        if (phaseMs < SettleMs)
            return;
        bool const open = door && door->GetGoState() == GO_STATE_ACTIVE;
        Line(Dojo::Tott::FormatSentriesStim(open, LivingCorruptions(map)));
        Phase("cleanup");
    }

    // S6 only: the PlayerbotMgr a socketed login gets. Playerbots gives one only to a session with a socket
    // (Playerbots.cpp:159, OnPlayerLogin), so on the socketless fixture CanPacketReceive's relay would reach nobody;
    // with it, the relay's second loop reaches the random bots whose master he is. Playerbots' destruct hook deletes it
    // at his logout, which the re-login after the cleanup proves (fixture_playerbot_mgr_gone).
    void Mgr(Player* player)
    {
        PlayerbotsMgr::instance().AddPlayerbotData(player, false);
        mgrAdded = true;
        Note("fixture_playerbot_mgr_added");
        if (!GET_PLAYERBOT_MGR(player) || GET_PLAYERBOT_AI(player)) { Fail("fixture_playerbot_mgr_failed"); return; }
        Phase("party");
    }

    // The four grouped under him, with him as their master (RandomPlayerbotMgr's way for a real player), then him in
    // the up trigger's box.
    void Party(Player* player)
    {
        AreaTrigger const* up = sObjectMgr->GetAreaTrigger(ElevatorUp);
        if (!up) { Fail("elevator_trigger_missing"); return; }
        auto* group = new Group();
        if (!group->Create(player)) { delete group; Fail("party_group_creation"); return; }
        sGroupMgr->AddGroup(group);
        partyGroup = group->GetGUID();
        for (std::size_t i = 0; i < party.size(); ++i)
        {
            Player* bot = Member(i);
            if (!bot || !group->AddMember(bot)) { Fail("party_group_join"); return; }
            PlayerbotAI* ai = GET_PLAYERBOT_AI(bot);
            ai->SetMaster(player);
            ai->ResetStrategies();
        }
        facts["party_grouped"] = party.size();
        player->NearTeleportTo(up->x, up->y, up->z, player->GetOrientation());
        Phase("behind");
    }

    // A spot 30 yd from the box that the fixture reaches, and the four teleported to it now they are grouped: the
    // leader's bind takes them into his instance.
    void Behind(Player* player)
    {
        AreaTrigger const* up = sObjectMgr->GetAreaTrigger(ElevatorUp);
        facts["fixture_in_box"] = player->IsInAreaTriggerRadius(up);
        std::optional<S::Spot> spot;
        for (S::Candidate const& c : Candidates(player, { BehindYards }))
            if (c.reachable)
            {
                spot = c.at;
                break;
            }
        if (!spot) { Fail("no_party_spot"); return; }
        for (std::size_t i = 0; i < party.size(); ++i)
        {
            Player* bot = Member(i);
            if (!bot || !bot->TeleportTo(L::MapId, spot->x, spot->y, spot->z, bot->GetAngle(player)))
            { Fail("party_entry_refused"); return; }
        }
        Phase("party_in");
    }

    void PartyIn(Player* /*player*/)
    {
        bool in = true;
        for (std::size_t i = 0; i < party.size(); ++i)
        {
            Player* bot = Member(i);
            if (!bot || bot->IsBeingTeleported() || bot->GetMapId() != L::MapId)
            {
                in = false;
                continue;
            }
            if (bot->GetInstanceId() != instance) { Fail("party_instance_split"); return; }
        }
        if (in) { Phase("fire"); return; }
        if (phaseMs >= PartyMs)
            Fail("party_entry_timeout");
    }

    // What a member is doing: one that eats or drinks sits, and its AI waits as long as that takes, 10 s at least
    // (UseItemAction.cpp, UseItem). For the report only.
    json Doing(Player* bot)
    {
        PlayerbotAI* ai = GET_PLAYERBOT_AI(bot);
        Engine* engine = ai ? ai->GetCurrentEngine() : nullptr;
        json row{ { "guid", bot->GetGUID().GetCounter() }, { "health_pct", bot->GetHealthPct() },
            { "sitting", bot->IsSitState() } };
        row["mana_pct"] = bot->GetMaxPower(POWER_MANA) ? json(bot->GetPowerPct(POWER_MANA)) : json(nullptr);
        row["long_wait"] = ai ? json(!ai->IsActive()) : json(nullptr);
        row["last_action"] = engine ? json(Dojo::Stonecore::LastExecuted(engine->GetLastAction())) : json(nullptr);
        return row;
    }

    // The up trigger as a client takes it, at once, with each member's distance, box and doing recorded first.
    void Fire(Player* player)
    {
        AreaTrigger const* up = sObjectMgr->GetAreaTrigger(ElevatorUp);
        AreaTriggerTeleport const* to = sObjectMgr->GetAreaTriggerTeleport(ElevatorUp);
        if (!up || !to) { Fail("elevator_trigger_missing"); return; }
        top = { to->target_X, to->target_Y, to->target_Z };
        json at = json::array();
        for (std::size_t i = 0; i < party.size(); ++i)
            if (Player* bot = Member(i))
            {
                json row = Doing(bot);
                row["yards"] = bot->GetDistance(player);
                row["in_box"] = bot->IsInAreaTriggerRadius(up);
                at.push_back(row);
            }
        facts["party_at_trigger"] = at;
        bool const inBox = player->IsInAreaTriggerRadius(up);
        facts["fixture_in_box_at_trigger"] = inBox;
        if (std::string_view why = S::ElevatorFailure(elevator.Members(), inBox); !why.empty()) { Fail(why); return; }
        TakeTeleports();
        watching.store(true, std::memory_order_release);
        WorldPacket packet(CMSG_AREATRIGGER, 4);
        packet << uint32(ElevatorUp);
        if (!Send(player, packet, "areatrigger_elevator_up"))
            return;
        facts["fixture_teleported"] = player->IsBeingTeleported();
        Phase("watch");
    }

    // Each member's last teleport before it is up, seen outside the box after the leader went up, and its arrival. A
    // leader the trigger left below is a reading too: the elevator does not work, and nobody is up.
    void Watch(Player* player)
    {
        AreaTrigger const* up = sObjectMgr->GetAreaTrigger(ElevatorUp);
        S::Point const leader{ player->GetPositionX(), player->GetPositionY(), player->GetPositionZ() };
        for (Teleport const& t : TakeTeleports())
            if (t.map == L::MapId && std::find(party.begin(), party.end(), t.guid) != party.end())
                elevator.Teleported(t.guid.GetRawValue(), S::Point{ t.x, t.y, t.z }, top, leader);
        bool const fixtureUp = S::Upstairs(player->GetPositionZ(), top.z);
        bool const leaderLeft = !fixtureUp && phaseMs >= LeaderUpMs;
        if (fixtureUp && !facts.contains("party_leader_up"))
        {
            json doing = json::array();
            for (std::size_t i = 0; i < party.size(); ++i)
                if (Player* bot = Member(i))
                    doing.push_back(Doing(bot));
            facts["party_leader_up"] = doing;
        }
        if (fixtureUp)
            elevator.LeaderUp(elapsed);
        for (std::size_t i = 0; i < party.size(); ++i)
        {
            Player* bot = Member(i);
            if (!bot || bot->IsBeingTeleported() || bot->GetMapId() != L::MapId)
                continue;
            uint64 const guid = party[i].GetRawValue();
            if (S::Upstairs(bot->GetPositionZ(), top.z))
                elevator.Upstairs(guid, elapsed);
            else if (fixtureUp && !bot->IsInAreaTriggerRadius(up))
                elevator.Outside(guid);
        }
        if (!leaderLeft && (!fixtureUp || !elevator.Done(elapsed)))
            return;
        facts["leader_left_below"] = leaderLeft;
        watching.store(false, std::memory_order_release);
        json members = json::array();
        for (S::ElevatorWatch::Fact const& fact : elevator.Facts())
        {
            json row{ { "guid", ObjectGuid(fact.member).GetCounter() }, { "mover", S::MoverName(fact.mover) },
                { "outside", fact.outside } };
            row["to"] = fact.to ? json(S::DestinationName(*fact.to)) : json(nullptr);
            row["after_ms"] = fact.afterMs ? json(*fact.afterMs) : json(nullptr);
            row["to_target_yd"] = fact.targetYards ? json(*fact.targetYards) : json(nullptr);
            row["to_leader_yd"] = fact.leaderYards ? json(*fact.leaderYards) : json(nullptr);
            members.push_back(row);
        }
        facts["members"] = members;
        Line(Dojo::Tott::FormatElevatorStim(elevator.Members(), elevator.Reached(), elevator.SlowestMs()));
        Phase("cleanup");
    }

    // The preps end with him saved where he stands, alive and out of combat, bound to this instance.
    void PrepDone(Player* player)
    {
        if (!player->IsAlive()) { Fail("prep_unclean"); return; }
        if (player->IsInCombat())
        {
            player->CombatStop(true);
            Note("combat_stopped_at_logout");
        }
        if (!Dojo::EndHumanFixture(start.token))
        {
            failure = "human_cleanup_failed";
            active = false;
            Phase("cleanup_failed");
            return;
        }
        cleanup = true;
        active = false;
        Phase("done");
    }

    // S6's party first, masterless, ungrouped and sent home before the fixture leaves (Logout logs them out); then the
    // fixture.
    void Cleanup()
    {
        watching.store(false, std::memory_order_release);
        Dojo::WatchFixture(ObjectGuid::Empty);
        Player* player = Human();
        for (std::size_t i = 0; i < party.size(); ++i)
            if (Player* bot = Member(i))
            {
                GET_PLAYERBOT_AI(bot)->SetMaster(nullptr);
                if (bot->GetGroup() && bot->GetGroup()->GetGUID() == partyGroup)
                    bot->GetGroup()->Disband();
                if (bot->GetMapId() == L::MapId && !bot->IsBeingTeleported())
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
        player->RemoveCharmAuras();
        for (uint32 spell : AllPlayerAuras())
            player->RemoveAurasDueToSpell(spell);
        if (!player->IsAlive())
        {
            player->ResurrectPlayer(1.0f);
            player->SpawnCorpseBones();
        }
        player->CombatStop(true);
        player->SetFullHealth();
        if (player->GetMapId() == L::MapId && !player->IsBeingTeleported())
            player->TeleportTo(0, HomePoint.GetPositionX(), HomePoint.GetPositionY(), HomePoint.GetPositionZ(), 0.f);
        Phase("home");
    }

    // Home on map 0, then unbound from map 643 so the next stimulus enters a fresh instance.
    void Home()
    {
        Player* player = Human();
        bool const home = player && !player->IsBeingTeleported() && player->GetMapId() == 0;
        if (!home && player && phaseMs < HomeMs)
            return;
        if (player && !home)  // left in map 643 and bound there: the next stimulus would fail for it
            failure += failure.empty() ? "home_unfinished" : "; home_unfinished";
        if (player && home &&
            sInstanceSaveMgr->PlayerGetBoundInstance(player->GetGUID(), L::MapId, DUNGEON_DIFFICULTY_NORMAL))
            sInstanceSaveMgr->PlayerUnbindInstance(player->GetGUID(), L::MapId, DUNGEON_DIFFICULTY_NORMAL, true,
                player);
        Release();
    }

    void Release()
    {
        cleanup = Dojo::EndHumanFixture(start.token);
        if (!cleanup)
            failure += failure.empty() ? "human_cleanup_failed" : "; human_cleanup_failed";
        if (!party.empty())
        {
            Phase("logout");
            return;
        }
        Finish({});
    }

    // S6: each tick, whoever of the four is online goes home to map 0, is unbound from map 643 there and logged out
    // (DojoPoison's way), a login still in flight at an abort included: done once the party's login window has passed
    // with nobody online (S::PartyLogoutState). Then, if the fixture had his mgr, him logged in again to prove it went
    // with his logout.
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
            switch (S::PartyStepOf(bot->IsInWorld(), bot->IsBeingTeleported(), bot->GetMapId() == 0, bound))
            {
                case S::PartyStep::Skip:
                    break;
                case S::PartyStep::Home:
                    bot->TeleportTo(0, HomePoint.GetPositionX(), HomePoint.GetPositionY(), HomePoint.GetPositionZ(),
                                    0.f);
                    break;
                case S::PartyStep::UnbindAndLogout:
                    sInstanceSaveMgr->PlayerUnbindInstance(guid, L::MapId, DUNGEON_DIFFICULTY_NORMAL, true, bot);
                    [[fallthrough]];
                case S::PartyStep::Logout:
                    Dojo::LogoutRaidFixture(guid);
                    break;
            }
        }
        switch (S::PartyLogoutState(online, elapsed, phaseMs))
        {
            case S::PartyLogout::Wait:
                return;
            case S::PartyLogout::Failed:
                Finish("party_cleanup_failed");
                return;
            case S::PartyLogout::Done:
                break;
        }
        if (!mgrAdded || !cleanup) { Finish({}); return; }
        if (std::string why = Dojo::BeginHumanFixture(start.token); !why.empty()) { Finish(why); return; }
        Phase("relogin");
    }

    void Relogin()
    {
        Player* player = Human();
        if (!player)
        {
            std::string const why = Dojo::HumanFixtureError(start.token);
            if (why.empty() && phaseMs < ReloginMs)
                return;
            Dojo::EndHumanFixture(start.token);
            Finish(why.empty() ? "relogin_timeout" : why);
            return;
        }
        bool const gone = GET_PLAYERBOT_MGR(player) == nullptr;
        facts["fixture_playerbot_mgr_gone"] = gone;
        bool const ended = Dojo::EndHumanFixture(start.token);
        Finish(!gone ? "fixture_playerbot_mgr_left" : ended ? "" : "human_cleanup_failed");
    }

    void Finish(std::string_view why)
    {
        if (!why.empty())
        {
            failure += failure.empty() ? std::string(why) : "; " + std::string(why);
            cleanup = false;
        }
        active = false;
        Phase(cleanup ? "done" : "cleanup_failed");
    }

    bool CleaningUp() const
    {
        return state == "cleanup" || state == "home" || state == "logout" || state == "relogin";
    }

    json Status() const
    {
        return { { "kind", "dojo-tott" }, { "format", 1 }, { "stimulus", S::KindName(start.kind) },
            { "token", start.token }, { "state", state }, { "failure", failure }, { "notes", notes },
            { "lines", lines }, { "facts", facts }, { "elapsed_ms", elapsed }, { "cleanup", cleanup } };
    }
};
Trial trial;

class Commands : public CommandScript
{
public:
    Commands() : CommandScript("DojoTottCommands") { }
    ChatCommandTable GetCommands() const override
    {
        static ChatCommandTable commands{ { "start", Start, SEC_CONSOLE, Console::Yes },
            { "status", Status, SEC_CONSOLE, Console::Yes }, { "abort", Abort, SEC_CONSOLE, Console::Yes } };
        static ChatCommandTable dojo{ { "tott", commands } };
        return { { "dojo", dojo } };
    }
    static bool Start(ChatHandler* h, Tail args)
    {
        h->SendSysMessage("dojo tott: " + trial.Start(std::string(args)));
        return true;
    }
    static bool Status(ChatHandler* h)
    {
        h->SendSysMessage("dojo-tott " + trial.Status().dump());
        return true;
    }
    static bool Abort(ChatHandler* h)
    {
        if (trial.active && !trial.CleaningUp())
            trial.Fail("aborted");
        h->SendSysMessage("dojo tott: cleanup requested");
        return true;
    }
};

class Ticks : public WorldScript
{
public:
    Ticks() : WorldScript("DojoTottStimulusTicks", { WORLDHOOK_ON_UPDATE }) { }
    void OnUpdate(uint32 diff) override { trial.Update(diff); }
};
}  // namespace

void AddSC_dojo_tott_stimulus()
{
    new Commands();
    new Ticks();
    new TeleportWatch();
}
#else
void AddSC_dojo_tott_stimulus() { }
#endif
#else
void AddSC_dojo_tott_stimulus() { }
#endif
