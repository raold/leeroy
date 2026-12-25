// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#include "DojoStonecoreStimulus.h"
#if DOJO_TRAINING_BUILD
#if defined(DOJO_OFFLINE_ACCEPTANCE) && DOJO_OFFLINE_ACCEPTANCE
// The Stonecore gate's stimuli (Task 9: S1-S4 and S6-S9, task9-stim-design.md and the PM's rulings of 2026-12-23), each
// run by the human fixture, Dojomaster, in a normal instance of map 725 under mod-leeroy's instance script, driven from
// the world thread one tick at a time along its plan (DojoStonecoreStim.h's PlanOf):
//   quickkill     S3: one boss killed two seconds into its pull, each of its PlayerAuras on the fixture at the kill,
//                 and the auras the fixture holds one second later.
//   wipe          S1 (Corborus) and S2 (Slabhide): the fixture killed by the boss WipeAfterMs into the pull, then the
//                 watch: the boss back, the copies alive at each summon (R10) and each second, S2's walls; then a kill.
//   azil-wipe     S8: the fixture killed by Azil 20 s into her phase 2, her followers gone, her back as a row; a kill.
//   azil-evade    S9: the fixture moved to the entrance EvadeAfterMs into Azil's pull and, after EntranceMs there with
//                 her still in her fight, taken out of combat: her evade as the observer counts it, her back as a row;
//                 no kill.
//   softlock      S7: into 6070's box before Corborus's intro, its trigger, the hold, then the clear in order.
//   restart-prep  S4: the event played to its point, then the fixture logged out inside.
//   restart       S4: after the worldserver restarted, back in that instance, read once settled.
//   teleport      S6: Slabhide dead, three playerbots grouped under the fixture at the entrance's teleporter, 30002 as
//                 a client takes it, and the four in her room.
// Each reading ends in one dojo_sc_stim line and each plan step in one dojo_sc_step line (R11), timeout when it gave
// up. A stimulus that cannot set its case up ends in a failure and no line, so the judge calls it no data; once its
// reading was taken, what goes wrong after is its own result (Lost). Every stimulus but the prep then sends the fixture
// home to map 0 and unbinds it from map 725, so the next one enters a fresh instance. The fixture plays with its GM
// mode off: IsWipe counts every player but game masters.
#include "DojoDungeon.h"
#include "DojoHuman.h"
#include "DojoRaid.h"
#include "DojoRuntime.h"
#include "DojoStonecore.h"
#include "DojoStonecoreObserver.h"
#include "DojoStonecoreStim.h"
#include "DojoTottStim.h"
#include "LeeroyStonecorePolicy.h"
#include "Stonecore.h"
#include "AccountMgr.h"
#include "AllCreatureScript.h"
#include "CharacterCache.h"
#include "Chat.h"
#include "CommandScript.h"
#include "Creature.h"
#include "GameObject.h"
#include "Group.h"
#include "GroupMgr.h"
#include "InstanceMapScript.h"
#include "InstanceSaveMgr.h"
#include "InstanceScript.h"
#include "Log.h"
#include "Map.h"
#include "MotionMaster.h"
#include "ObjectAccessor.h"
#include "ObjectMgr.h"
#include "Opcodes.h"
#include "PathGenerator.h"
#include "Player.h"
#include "PlayerbotAI.h"
#include "PlayerbotAIConfig.h"
#include "PlayerbotMgr.h"
#include "Playerbots.h"
#include "ScriptMgr.h"
#include "SpellAuras.h"
#include "TypeContainerVisitor.h"
#include "World.h"
#include "WorldPacket.h"
#include "WorldScript.h"
#include "WorldSession.h"
#include <nlohmann/json.hpp>
#include <algorithm>
#include <array>
#include <atomic>
#include <cmath>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

namespace
{
using nlohmann::json;
using namespace Acore::ChatCommands;
namespace S = Dojo::StonecoreStim;
namespace C = Dojo::Stonecore;
namespace D = Dojo::Dungeon;
namespace T = Dojo::TottStim;
namespace L = Leeroy::Stonecore;
using C::Boss;

constexpr char const* FixtureName = "Dojomaster";
constexpr uint32 FixtureLevel = 80;           // Stonecore's entry level (dungeons.json's access 204)
constexpr uint32 EntranceTrigger = 6196;      // the portal room's niche 2, into map 725 (dungeons.json)
constexpr uint32 CorborusTrigger = 6076;      // at_sc_corborus_intro
constexpr uint32 SlabhideTrigger = 6070;      // at_sc_slabhide_intro
constexpr uint32 TeleporterTrigger = 30002;   // at_sc_teleporter on the entrance's teleporter, to Slabhide's room (Q5)
constexpr uint32 EnterMs = 30000;             // the far teleport into map 725
constexpr uint64 IntroWaitMs = 20000;         // Corborus's charge, knockback and turn: about 5 s
constexpr uint64 LandingWaitMs = 40000;       // Slabhide's flight to her spot and her landing
constexpr uint64 AttackableWaitMs = 10000;    // a settled boss still not attackable, past its settle
constexpr uint64 ForceAfterMs = 3000;         // a pull nobody answered by proximity is forced
constexpr uint64 EngageWaitMs = 10000;        // the boss in its fight after the pull
constexpr uint64 WipeAfterMs = 5000;          // S1 and S2: the fixture dies this long into the pull (recorded)
constexpr uint64 EvadeAfterMs = 5000;         // S9: he goes this long into the pull, before her curse at 6 s
constexpr uint64 EntranceMs = 500;            // S9: he stands at the entrance this long, still in her fight
constexpr uint64 WallsClosedMs = 6000;        // S2: C3's bar, both walls shut within 6 s of her engage (r2 N-3)
constexpr uint64 Phase2WaitMs = 60000;        // Azil's phase 2 begins 35-36 s into her fight (SchedulePhaseOne)
constexpr uint64 ReadWaitMs = 20000;          // S4: the boss the instance summons at the fixture's entry
constexpr uint64 ArriveWaitMs = 5000;         // a placement's near teleport acknowledged (DojoHuman's ticks)
constexpr uint64 SampleEveryMs = 1000;        // S1 and S2: alive_max's samples
constexpr uint32 PartyMs = 30000;             // the three logged in, and later teleported
constexpr uint64 LeaderUpMs = 5000;           // S6: the fixture in her room after the trigger's handler
constexpr uint32 HomeMs = 30000;              // the far teleport home
constexpr uint32 ReloginMs = 30000;           // the fixture logged in again, for S6's mgr check
constexpr float NearYards = 4.0f;
constexpr float RoomYards = 30.0f;            // S6: in Slabhide's room, about the teleporter's arrival
constexpr float SlabMoveYards = 1.0f;         // S7: Slabhide off the spot the instance summoned her at
constexpr float MillhouseX = 902.0f;          // M5: Millhouse's first spot (task9-prereg.md section 4)
constexpr float MillhouseY = 981.0f;
constexpr float MillhouseZ = 316.893f;        // S6's way in: his spawn 5403001's floor (the staged rows)
constexpr float MillhouseYards = 20.0f;
constexpr float BehindYards = 30.0f;          // S6: the three this far along the way in (stonecore-plan.md:334-335)
constexpr float Pi = 3.14159265f;
// Azil's shields, which Azil.cpp keeps to itself: her intro's, and Earth Fury's (her phase 2).
constexpr uint32 AzilEnergyShield = 82858;
constexpr uint32 AzilFuryShield = 79050;
constexpr uint32 AzilFuryVisual = 79002;      // Earth Fury's casting visual, on her above the platform
constexpr std::array<char const*, 3> PartyNames = { "Dojotank", "Dojoheala", "Dojodpsa" };
Position const HomePoint(-8833.0f, 626.0f, 94.0f, 0.f);  // map 0: where the fixture's preparation leaves him
Position const TeleporterArrival(1310.539f, 1230.38f, 247.286f, 4.311f);  // LeeroyStonecorePolicy's for 30002

using SpawnRef = std::pair<ObjectGuid::LowType, CreatureData const*>;
using ObjectRef = std::pair<ObjectGuid::LowType, GameObjectData const*>;

struct SpawnTable
{
    std::vector<SpawnRef> ozruk, azil;
    std::vector<ObjectRef> door, walls;
};

// Map 725's spawns the stimuli use, read once: the world database's spawns do not change while the world runs.
// Corborus and Slabhide are the instance's summons.
SpawnTable const& Table()
{
    static SpawnTable const table = [] {
        SpawnTable t;
        for (auto const& [spawnId, data] : sObjectMgr->GetAllCreatureData())
        {
            if (data.mapid != L::MapId)
                continue;
            if (data.id == L::BOSS_OZRUK)
                t.ozruk.emplace_back(spawnId, &data);
            else if (data.id == L::BOSS_HIGH_PRIESTESS_AZIL)
                t.azil.emplace_back(spawnId, &data);
        }
        for (auto const& [spawnId, data] : sObjectMgr->GetAllGOData())
        {
            if (data.mapid != L::MapId)
                continue;
            if (data.id == L::GAMEOBJECT_CORBORUS_ROCKDOOR)
                t.door.emplace_back(spawnId, &data);
            else if (data.id == L::GAMEOBJECT_SLABHIDE_ROCK_WALL)
                t.walls.emplace_back(spawnId, &data);
        }
        return t;
    }();
    return table;
}

// Why the world cannot hold the stimuli: map 725's instance script, the rows they use and the triggers they take.
std::string DataRefusal()
{
    InstanceTemplate const* instance = sObjectMgr->GetInstanceTemplate(L::MapId);
    if (!instance || !instance->ScriptId || sObjectMgr->GetScriptName(instance->ScriptId) != L::ScriptName ||
        !ScriptRegistry<InstanceMapScript>::GetScriptById(instance->ScriptId))
        return "sc_script_unresolved";
    SpawnTable const& t = Table();
    if (t.ozruk.size() != 1 || t.azil.size() != 1)
        return "sc_spawns_missing";
    if (t.door.size() != 1 || t.walls.size() != 2)
        return "sc_objects_missing";
    for (uint32 id : { CorborusTrigger, SlabhideTrigger, TeleporterTrigger })
        if (AreaTrigger const* at = sObjectMgr->GetAreaTrigger(id); !at || at->map != L::MapId)
            return "trigger_missing";
    AreaTriggerTeleport const* in = sObjectMgr->GetAreaTriggerTeleport(EntranceTrigger);
    if (!in || in->target_mapId != L::MapId)
        return "trigger_missing";
    return {};
}

// The creature of a spawn in this instance: the object stays when it dies, until its corpse decays.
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

GameObject* Door(Map* map, ObjectRef const& door)
{
    map->LoadGrid(door.second->posX, door.second->posY);
    auto const range = map->GetGameObjectBySpawnIdStore().equal_range(door.first);
    return range.first == range.second ? nullptr : range.first->second;
}

bool Open(GameObject* door) { return door && door->GetGoState() == GO_STATE_ACTIVE; }

InstanceScript* ScriptOf(Map* map)
{
    InstanceMap* instance = map ? map->ToInstanceMap() : nullptr;
    return instance ? instance->GetInstanceScript() : nullptr;
}

uint32 BossData(Boss boss) { return uint32(boss); }  // DATA_CORBORUS 0 to DATA_HIGH_PRIESTESS_AZIL 3
static_assert(uint32(Boss::Corborus) == L::DATA_CORBORUS && uint32(Boss::Slabhide) == L::DATA_SLABHIDE &&
              uint32(Boss::Ozruk) == L::DATA_OZRUK && uint32(Boss::Azil) == L::DATA_HIGH_PRIESTESS_AZIL);

uint32 BossEntry(Boss boss)
{
    switch (boss)
    {
        case Boss::Corborus: return L::BOSS_CORBORUS;
        case Boss::Slabhide: return L::BOSS_SLABHIDE;
        case Boss::Ozruk: return L::BOSS_OZRUK;
        case Boss::Azil: return L::BOSS_HIGH_PRIESTESS_AZIL;
    }
    return 0;
}

// The boss in this instance: Corborus and Slabhide as the instance keeps them (its summons), Ozruk and Azil by their
// rows, their grids loaded first.
Creature* BossOf(Map* map, Boss boss)
{
    switch (boss)
    {
        case Boss::Ozruk: return Loaded(map, Table().ozruk.front());
        case Boss::Azil: return Loaded(map, Table().azil.front());
        default: break;
    }
    InstanceScript* script = ScriptOf(map);
    return script ? script->GetCreature(BossData(boss)) : nullptr;
}

// Where a boss comes back: Corborus and Slabhide at the spot their intro leaves them (the instance summons them there
// once it ran), Ozruk and Azil at their rows.
Position Spot(Boss boss)
{
    switch (boss)
    {
        case Boss::Corborus: return L::CorborusRespawnPos;
        case Boss::Slabhide: return L::SlabhideRespawnPos;
        case Boss::Ozruk:
        {
            CreatureData const* data = Table().ozruk.front().second;
            return Position(data->posX, data->posY, data->posZ, data->orientation);
        }
        case Boss::Azil:
        {
            CreatureData const* data = Table().azil.front().second;
            return Position(data->posX, data->posY, data->posZ, data->orientation);
        }
    }
    return Position();
}

bool Attackable(Creature* c)
{
    return c && c->IsAlive() && !c->HasUnitFlag(UNIT_FLAG_NOT_SELECTABLE) && !c->IsImmuneToPC() &&
        !c->IsInEvadeMode();
}

// The living creatures of an entry in the map, wherever their grid, from its object store (DojoTjsStimulus.cpp's
// PoolWorker's way); `summonsOnly` keeps the temporary summons, `skip` leaves one out.
struct CopyWorker
{
    uint32 entry = 0;
    bool summonsOnly = false;
    ObjectGuid skip;
    uint32 count = 0;

    void Visit(std::unordered_map<ObjectGuid, Creature*>& creatures)
    {
        for (auto const& [guid, c] : creatures)
            if (guid != skip && c->IsInWorld() && c->IsAlive() && c->GetEntry() == entry &&
                (!summonsOnly || c->IsSummon()))
                ++count;
    }

    template<class Other>
    void Visit(std::unordered_map<ObjectGuid, Other*>&) { }
};

uint32 Copies(Map* map, uint32 entry, bool summonsOnly = false, ObjectGuid skip = ObjectGuid::Empty)
{
    CopyWorker worker;
    worker.entry = entry;
    worker.summonsOnly = summonsOnly;
    worker.skip = skip;
    TypeContainerVisitor<CopyWorker, MapStoredObjectTypesContainer> visitor(worker);
    visitor.Visit(map->GetObjectsStore());
    return worker.count;
}

// A client's packet as WorldSession::Update's receive loop handles it (WorldSession.cpp:515-609 at core 020e207d), on
// the fixture's socketless session, whose queue that loop reads only while a socket is set: its STATUS_LOGGEDIN
// branch for a player in the world, CanPacketReceive (where playerbots relays it to a master's bots), then the opcode's
// handler, in the world thread, as the loop runs a thread-unsafe one, with its catch of a read past the packet's end
// (627-666: the packet is skipped). The loop's AntiDOS evaluation is skipped (the receipt's antidos_skipped), and so
// are its timer metric and LogUnprocessedTail (the receipt keeps the unread bytes). RECEIVE_LOOP in stonecore_stim.py
// pins that loop, so a step the core adds there refuses the run.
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

// R10's watch, armed by a wipe from the fixture's death to its line: the boss it watches (Corborus or Slabhide), its
// instance, and at each of that boss's add-to-world the most copies already alive.
std::atomic<uint32> watchEntry{ 0 };
std::atomic<uint32> watchInstance{ 0 };
std::atomic<uint32> aliveBeforeMax{ 0 };
std::atomic<uint32> summonsSeen{ 0 };

// R10: the copies of the watched boss alive in its instance as a new one enters the world, in the map's own thread
// (Creature::AddToWorld, after the instance's OnCreatureCreate), the most of them kept.
class Summons : public AllCreatureScript
{
public:
    Summons() : AllCreatureScript("DojoScStimulusSummons") { }
    void OnCreatureAddWorld(Creature* creature) override
    {
        uint32 const entry = watchEntry.load(std::memory_order_acquire);
        if (!creature || !entry || creature->GetEntry() != entry || !creature->IsAlive())
            return;
        Map* map = creature->GetMap();
        if (!map || map->GetId() != L::MapId || map->GetInstanceId() != watchInstance.load(std::memory_order_acquire))
            return;
        uint32 const before = Copies(map, entry, false, creature->GetGUID());
        summonsSeen.fetch_add(1, std::memory_order_acq_rel);
        uint32 most = aliveBeforeMax.load(std::memory_order_acquire);
        while (before > most && !aliveBeforeMax.compare_exchange_weak(most, before, std::memory_order_acq_rel))
        {
        }
    }
};

void Disarm()
{
    watchEntry.store(0, std::memory_order_release);
}

struct Trial
{
    S::Start start;
    std::vector<S::PlanStep> plan;
    std::size_t at = 0;  // the plan's step under way
    std::string state = "idle", failure;
    std::vector<std::string> lines, notes;
    json facts = json::object();
    uint32 elapsed = 0, phaseMs = 0, instance = 0;
    bool active = false, cleanup = false, entered = false, forced = false;
    bool stepForced = false;  // a pull of the step under way was forced, in any of its phases (the audit's rule G)
    bool stepWritten = false;  // the step under way has its line: one a step (R11)
    S::PhaseClock clock;  // the phase's settle or give-up, begun on its first tick
    uint64 sentMs = 0, engagedMs = 0;
    bool placing = false;  // a near teleport sent and not yet acknowledged
    bool introSent = false, introInBox = false;  // an intro's trigger replayed, the fixture in its box on that tick
    ObjectGuid bossGuid;
    // S3
    D::QuickKill kill;
    // S1, S2 and S8; S9 shares the return
    bool wiped = false, goneSeen = false, backAttackable = false, backFull = false;
    uint64 wipedMs = 0, leftMs = 0, lastSampleMs = 0;
    std::optional<uint64> backMs, wallsOpenMs, followersGoneMs, furyMs;
    std::optional<uint32> wipeEvades;  // S8's azil_evades at the end of the watch after its wipe
    float backDist = 0.0f;
    uint32 aliveMax = 0, intoP2Ms = 0, followersAtWipe = 0;
    bool wallsClosedAtWipe = false, furyBegan = false;
    S::FixtureWatch fixture;  // S8
    // S7
    S::SoftlockWatch softlock;
    bool holdDone = false, boxInBox = false;
    // S6
    std::vector<ObjectGuid> party;
    ObjectGuid partyGroup;
    bool mgrAdded = false, partyRefused = false, fireInBox = false;
    std::optional<T::ElevatorWatch> arrivals;
    float behindPathYd = 0.0f, behindStraightYd = 0.0f;

    Player* Human() const { return Dojo::HumanFixture(start.token); }
    Player* Member(std::size_t i) const
    {
        Player* p = i < party.size() ? ObjectAccessor::FindConnectedPlayer(party[i]) : nullptr;
        return p && p->IsInWorld() && GET_PLAYERBOT_AI(p) ? p : nullptr;
    }
    S::PlanStep Current() const { return at < plan.size() ? plan[at] : S::PlanStep{}; }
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
    void Line(std::string const& line)
    {
        lines.push_back(line);
        LOG_INFO("module.dojo", "{}", line);
    }
    // R11: the plan's step under way, done or given up.
    void Step(bool ok)
    {
        stepWritten = true;
        Line(C::FormatStep(S::KindName(start.kind), S::StepWord(Current()), ok, stepForced));
    }
    // A fact's key, kept apart for a wipe's second attempt.
    std::string Tag(std::string const& key) const { return (wiped ? "again_" : "") + key; }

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
        S::Kind const kind = parsed.start->kind;
        ObjectGuid const owner = sCharacterCache->GetCharacterGuidByName(FixtureName);
        if (!owner)
            return "fixture_missing";
        if (kind == S::Kind::Restart)
        {
            InstancePlayerBind const* bind = sInstanceSaveMgr->PlayerGetBoundInstance(owner, L::MapId,
                DUNGEON_DIFFICULTY_NORMAL);
            if (!bind || !bind->save || bind->save->GetInstanceId() != parsed.start->instance)
                return "fixture_not_bound_there";
        }
        std::vector<ObjectGuid> members;
        if (kind == S::Kind::Teleport)
        {
            // The fixture's PlayerbotMgr logs in with him (PlayerbotMgr::OnPlayerLogin): above SelfBotLevel 2 it makes
            // him a bot (`self`), and with BotAutologin it logs his account's characters in.
            if (sPlayerbotAIConfig.SelfBotLevel > 2 || sPlayerbotAIConfig.BotAutologin)
                return "fixture_playerbot_mgr_unsafe";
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
        plan = S::PlanOf(start);
        at = 0;
        failure.clear(); lines.clear(); notes.clear();
        facts = json::object();
        elapsed = instance = 0;
        cleanup = placing = introSent = introInBox = false;
        sentMs = engagedMs = 0;
        bossGuid.Clear();
        clock = S::PhaseClock();
        kill = D::QuickKill();
        wiped = goneSeen = backAttackable = backFull = false;
        wipedMs = leftMs = lastSampleMs = 0;
        backMs.reset(); wallsOpenMs.reset(); followersGoneMs.reset(); furyMs.reset();
        wipeEvades.reset();
        backDist = 0.0f;
        aliveMax = intoP2Ms = followersAtWipe = 0;
        wallsClosedAtWipe = furyBegan = false;
        fixture = S::FixtureWatch();
        softlock = S::SoftlockWatch();
        holdDone = boxInBox = false;
        Disarm();
        party = members;
        partyGroup.Clear();
        mgrAdded = partyRefused = fireInBox = false;
        arrivals.reset();
        behindPathYd = behindStraightYd = 0.0f;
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
        if (elapsed > S::DeadlineMs(start.kind)) { Fail("sc_deadline"); return; }
        if (state == "login") { Login(); return; }
        Player* player = Human();
        if (!player) { Fail("sc_body_changed"); return; }
        if (player->IsBeingTeleported())
        {
            // A placement whose near teleport is still not acknowledged past its wait never came.
            if (placing && elapsed - sentMs > ArriveWaitMs)
                Fail("placement_not_acked");
            return;
        }
        placing = false;
        if (state == "enter") { Enter(player); return; }
        Map* map = player->GetMap();
        if (map->GetId() != L::MapId || map->GetInstanceId() != instance) { Fail("sc_left_instance"); return; }
        if (start.kind == S::Kind::Softlock && at < plan.size())
            SampleSoftlock(map);
        if (state == "corborus_intro") CorborusIntro(player, map);
        else if (state == "slabhide_intro") SlabhideIntro(player, map);
        else if (state == "settle") Settle(player, map);
        else if (state == "engage") Engage(player, map);
        else if (state == "kill") Kill(player, map);
        else if (state == "sample") Sample(player, map);
        else if (state == "blow") Blow(player, map);
        else if (state == "wipe_hold") WipeHold(player, map);
        else if (state == "wipe_back") WipeBack(player, map);
        else if (state == "phase2") Phase2(player, map);
        else if (state == "into_p2") IntoPhase2(player, map);
        else if (state == "azil_back") AzilBack(player, map);
        else if (state == "evade_hold") EvadeHold(player, map);
        else if (state == "leave") Leave(player, map);
        else if (state == "entrance") Entrance(player, map);
        else if (state == "evade_back") EvadeBack(player, map);
        else if (state == "box") Box(player);
        else if (state == "hold") Hold(player);
        else if (state == "prep_done") PrepDone(player, map);
        else if (state == "read") Read(player, map);
        else if (state == "mgr") Mgr(player);
        else if (state == "party") Form(player);
        else if (state == "behind") Behind(player);
        else if (state == "party_in") PartyIn(player);
        else if (state == "fire") Fire(player);
        else if (state == "watch") Watch(player, map);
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
        { Fail("unclean_sc_fixture"); return; }
        for (std::size_t i = 0; i < party.size(); ++i)
            if (Player* p = Member(i); p->GetGroup() || p->GetLevel() != FixtureLevel || !p->IsAlive())
            { Fail("unclean_party"); return; }
        if (player->IsGameMaster())
            Note("gm_mode_turned_off");
        player->SetGameMaster(false);
        Map* map = player->GetMap();
        if (start.kind == S::Kind::Restart)
        {
            // Back where the prep left him, or the instance was lost.
            if (map->GetId() != L::MapId || map->GetInstanceId() != start.instance) { Fail("instance_lost"); return; }
            instance = start.instance;
            facts["instance"] = instance;
            if (Instanced(map))
                Begin();
            return;
        }
        if (map->GetId() == L::MapId) { Fail("unclean_sc_fixture"); return; }
        if (sInstanceSaveMgr->PlayerGetBoundInstance(player->GetGUID(), L::MapId, DUNGEON_DIFFICULTY_NORMAL))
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

    // The instance runs mod-leeroy's script; a map without it would make every reading meaningless.
    bool Instanced(Map* map)
    {
        InstanceMap* instanceMap = map->ToInstanceMap();
        if (!instanceMap || !instanceMap->GetInstanceScript() || instanceMap->GetScriptName() != L::ScriptName)
        {
            Fail("sc_script_missing");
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
        if (Instanced(map))
            Begin();
    }

    // The plan's step under way, from its first phase.
    void Begin()
    {
        if (at >= plan.size())
        {
            Finished();
            return;
        }
        stepForced = false;
        stepWritten = false;
        switch (Current().step)
        {
            case S::Step::CorborusIntro: Phase("corborus_intro"); break;
            case S::Step::SlabhideIntro: Phase("slabhide_intro"); break;
            case S::Step::Clear:
            case S::Step::QuickKill:
            case S::Step::Wipe:
            case S::Step::AzilWipe:
            case S::Step::AzilEvade: Phase("settle"); break;
            case S::Step::Box: Phase("box"); break;
            case S::Step::Prep: Phase("prep_done"); break;
            case S::Step::Read: Phase("read"); break;
            case S::Step::Party: Phase("mgr"); break;
            case S::Step::Fire: Phase("fire"); break;
        }
    }

    void StepDone()
    {
        Step(true);
        ++at;
        Begin();
    }

    // The plan walked to its end: S7's reading; every other stimulus wrote its line in its last step.
    void Finished()
    {
        if (start.kind == S::Kind::Softlock)
            Line(C::FormatSoftlockStim(boxInBox, softlock.SlabMovedBefore(), softlock.ProgressMax(), Cleared(),
                softlock.OrderOk()));
        Phase("cleanup");
    }

    bool Cleared()
    {
        Player* player = Human();
        InstanceScript* script = player ? ScriptOf(player->GetMap()) : nullptr;
        if (!script)
            return false;
        for (uint32 boss = 0; boss < uint32(L::ENCOUNTER_COUNT); ++boss)
            if (script->GetBossState(boss) != DONE)
                return false;
        return true;
    }

    // Once the stimulus's reading was taken, what goes wrong after is its own result, never no data: after a wipe's
    // watch, its step given up (unless the caller did) and its line with no kill; after S7's hold, its line with no
    // clear when an intro or a landing gave up (the softlock C2b reads); S6's teleporter that never moved the fixture
    // from its box, the arrivals as they stand (nobody in her room: C7's FAIL). Anything else, or anything before the
    // reading, stays a named failure.
    void Lost(std::string_view why)
    {
        bool const wipeRead = wiped && (Current().step == S::Step::Wipe || Current().step == S::Step::AzilWipe);
        bool const softlockRead = start.kind == S::Kind::Softlock && holdDone &&
            (why == "corborus_intro_not_moved" || why == "intro_not_moved" || why == "slabhide_not_landed" ||
             why == "slabhide_not_attackable");
        bool const teleportRead = why == "teleport_not_taken" && arrivals.has_value();
        if (!wipeRead && !softlockRead && !teleportRead)
        {
            Fail(why);
            return;
        }
        Note(std::string(why));
        if (wipeRead)
        {
            if (!stepWritten)
                Step(false);
            WipeLine(false);
        }
        else if (teleportRead)
            TeleportLine();
        else
            Line(C::FormatSoftlockStim(boxInBox, softlock.SlabMovedBefore(), softlock.ProgressMax(), false,
                softlock.OrderOk()));
        Phase("cleanup");
    }

    // S8: the fixture's health as this tick left him, before the phase refills it.
    void Health(Player* player)
    {
        if (Current().step == S::Step::AzilWipe)
            fixture.Sample(player->IsAlive() ? player->GetHealth() : 0, player->GetMaxHealth());
    }

    // The fixture dead in a phase S8 and S9 share. Before S8's own wipe, and anywhere in S9, that is the stimulus's own
    // fault: its line says so, with the whole watch for what it never saw, and the stimulus still fails.
    void Died(std::string_view why)
    {
        if (Current().step == S::Step::AzilWipe && !wiped)
        {
            intoP2Ms = furyMs ? uint32(elapsed - *furyMs) : 0;
            WipeLine(false);
        }
        if (Current().step == S::Step::AzilEvade)
            EvadeLine(false);
        Fail(why);
    }

    // A player's Unit::NearTeleportTo (Unit.cpp:15841-15845 in 020e207d, every flag at its default; stonecore_stim.py
    // pins the span as NEAR_TELEPORT) with its answer kept: TeleportTo's, whether the teleport was accepted.
    static bool NearTo(Player* player, float x, float y, float z, float orientation)
    {
        player->DisableSpline();
        return player->TeleportTo(player->GetMapId(), x, y, z, orientation,
            TELE_TO_NOT_LEAVE_COMBAT | TELE_TO_NOT_LEAVE_TRANSPORT | TELE_TO_NOT_UNSUMMON_PET);
    }

    // A placement: refused fails at once; one accepted is waited for by Update while its teleport is pending.
    bool Place(Player* player, float x, float y, float z, float orientation, std::string_view why)
    {
        if (!NearTo(player, x, y, z, orientation))
        {
            Fail(why);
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

    // Into an area trigger's box: its centre, on the floor under it when there is one.
    bool Into(Player* player, uint32 id)
    {
        AreaTrigger const* at = sObjectMgr->GetAreaTrigger(id);
        if (!at) { Fail("trigger_missing"); return false; }
        Map* map = player->GetMap();
        map->LoadGrid(at->x, at->y);
        float z = map->GetHeight(player->GetPhaseMask(), at->x, at->y, at->z + 5.0f, true, 30.0f);
        if (z <= INVALID_HEIGHT + 1.0f)
            z = at->z;
        return Place(player, at->x, at->y, z, player->GetOrientation(), "box_refused");
    }

    // One client packet through Replay, its outcome in the receipt: the refusal, if any, and the bytes its handler left
    // unread. A refusal fails the stimulus.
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

    // An area trigger as a client sends it, the fixture in its box on this tick. The core drops a trigger from outside
    // its box before any script runs (MiscHandler.cpp:754-759 in 020e207d), so out of it nothing would be tested: a
    // placement fault, fixture_not_at_trigger, no line (r1 C-1 and I-1).
    bool SendTrigger(Player* player, uint32 id, std::string const& what)
    {
        AreaTrigger const* at = sObjectMgr->GetAreaTrigger(id);
        bool const inBox = at && player->IsInAreaTriggerRadius(at);
        facts[what + "_in_box"] = inBox;
        if (!inBox)
        {
            Fail("fixture_not_at_trigger");
            return false;
        }
        WorldPacket packet(CMSG_AREATRIGGER, 4);
        packet << uint32(id);
        return Send(player, packet, what);
    }

    // S7, each tick in the instance: the event's progress and whether Slabhide moved from where she was summoned.
    void SampleSoftlock(Map* map)
    {
        InstanceScript* script = ScriptOf(map);
        Creature* slabhide = script ? script->GetCreature(L::DATA_SLABHIDE) : nullptr;
        bool const moved = slabhide && (slabhide->GetExactDist(L::SlabhideSpawnPos) > SlabMoveYards ||
            slabhide->GetMotionMaster()->GetCurrentMovementGeneratorType() == POINT_MOTION_TYPE);
        softlock.Sample(script ? script->GetData(L::DATA_EVENT_PROGRESS) : 0, moved, elapsed);
    }

    // Corborus's intro as a client starts it: the fixture in 6076's box, its trigger replayed, then Corborus attackable
    // (his charge, knockback and turn). Given up on time and ticks both, named on its cause.
    void CorborusIntro(Player* player, Map* map)
    {
        if (std::string_view why = S::FixtureFailure(player->IsAlive()); !why.empty()) { Fail(why); return; }
        player->SetFullHealth();
        InstanceScript* script = ScriptOf(map);
        Creature* corborus = script ? script->GetCreature(L::DATA_CORBORUS) : nullptr;
        uint32 const progress = script ? script->GetData(L::DATA_EVENT_PROGRESS) : 0;
        if (First())
        {
            introSent = introInBox = false;
            if (Into(player, CorborusTrigger))
                clock.Begin(elapsed);
            return;
        }
        clock.Tick(elapsed);
        if (!introSent)
        {
            if (!SendTrigger(player, CorborusTrigger, "corborus_intro"))
                return;
            introSent = true;
            introInBox = true;
            softlock.CorborusIntroSent(elapsed);
            return;
        }
        if (progress >= 1 && Attackable(corborus))
        {
            facts["corborus_attackable_ms"] = clock.Ms();
            StepDone();
            return;
        }
        if (!clock.GivenUp(IntroWaitMs))
            return;
        S::IntroMoment moment;
        moment.sent = introSent;
        moment.inBox = introInBox;
        moment.corborusPresent = corborus && corborus->IsAlive();
        moment.corborusAi = corborus && corborus->IsAIEnabled;
        moment.progress = progress;
        Step(false);
        Lost(S::IntroFailure(moment));
    }

    // Slabhide's intro as a client starts it, Corborus dead: the fixture in 6070's box, its trigger replayed, then her
    // flight to her spot and her landing. Given up on time and ticks both, named on its cause.
    void SlabhideIntro(Player* player, Map* map)
    {
        if (std::string_view why = S::FixtureFailure(player->IsAlive()); !why.empty()) { Fail(why); return; }
        player->SetFullHealth();
        InstanceScript* script = ScriptOf(map);
        Creature* slabhide = script ? script->GetCreature(L::DATA_SLABHIDE) : nullptr;
        uint32 const progress = script ? script->GetData(L::DATA_EVENT_PROGRESS) : 0;
        if (First())
        {
            introSent = introInBox = false;
            if (Into(player, SlabhideTrigger))
                clock.Begin(elapsed);
            return;
        }
        clock.Tick(elapsed);
        if (!introSent)
        {
            if (!SendTrigger(player, SlabhideTrigger, "slabhide_intro"))
                return;
            introSent = true;
            introInBox = true;
            return;
        }
        if (progress >= 2 && Attackable(slabhide) && !slabhide->IsFlying())
        {
            facts["slabhide_landed_ms"] = clock.Ms();
            StepDone();
            return;
        }
        if (!clock.GivenUp(LandingWaitMs))
            return;
        S::LandingMoment moment;
        moment.alive = slabhide && slabhide->IsAlive();
        moment.unselectable = slabhide && slabhide->HasUnitFlag(UNIT_FLAG_NOT_SELECTABLE);
        moment.progress = progress;
        Step(false);
        Lost(S::LandingFailure(moment));
    }

    // Beside the step's boss, then its settle: SettleMs and SettleTicks world ticks from the tick the fixture was put
    // beside it, which loads its grid or follows its return; its first Update after either runs its Reset (a summon's
    // is skipped, the SUMMON_SKIP pin), which would undo a start before it. Each attempt has its own clock.
    void Settle(Player* player, Map* map)
    {
        Health(player);
        if (std::string_view why = S::FixtureFailure(player->IsAlive()); !why.empty()) { Died(why); return; }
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
            if (!clock.GivenUp(S::SettleMs + AttackableWaitMs))
                return;
            Step(false);
            Lost("boss_not_attackable");
            return;
        }
        facts[Tag("settled_ms")] = clock.Ms();
        bossGuid = boss->GetGUID();
        Phase("engage");
    }

    // Standing beside the boss pulls it; one nobody answered is forced after ForceAfterMs.
    bool Pulled(Player* player, Creature* boss)
    {
        InstanceScript* script = ScriptOf(boss->GetMap());
        bool const engaged = boss->IsEngaged() ||
            (script && script->GetBossState(BossData(Current().boss)) == IN_PROGRESS);
        if (!engaged && !forced && clock.Ms() >= ForceAfterMs)
        {
            forced = true;
            stepForced = true;
            facts[Tag("forced_pull")] = true;
            if (boss->IsAIEnabled)
                boss->AI()->AttackStart(player);
        }
        return engaged;
    }

    // The pull, given up after EngageWaitMs on time and ticks both; then the step's own fight.
    void Engage(Player* player, Map* map)
    {
        Health(player);
        if (std::string_view why = S::FixtureFailure(player->IsAlive()); !why.empty()) { Died(why); return; }
        player->SetFullHealth();
        Creature* boss = BossOf(map, Current().boss);
        if (!boss || !boss->IsAlive()) { Lost("boss_missing"); return; }
        if (First())
            clock.Begin(elapsed);
        else
            clock.Tick(elapsed);
        if (!Pulled(player, boss))
        {
            if (!clock.GivenUp(EngageWaitMs))
                return;
            Step(false);
            Lost("boss_no_engage");
            return;
        }
        engagedMs = elapsed;
        facts[Tag("engaged_ms")] = clock.Ms();
        switch (Current().step)
        {
            case S::Step::QuickKill:
                kill = D::QuickKill();
                kill.Engaged(elapsed);
                Phase("kill");
                break;
            case S::Step::Wipe:
                Phase(wiped ? "blow" : "wipe_hold");
                break;
            case S::Step::AzilWipe:
                Phase(wiped ? "blow" : "phase2");
                break;
            case S::Step::AzilEvade:
                Phase("evade_hold");
                break;
            default:
                Phase("blow");
                break;
        }
    }

    // Azil, from the stimulus's engage to its own wipe or kill: her start held, or named on the cause the tick shows
    // (S::AzilStartFailure), with the phase and the time since the engage that saw it undone. Undone after S8's wipe,
    // the reading stands (Lost). Other bosses pass.
    bool AzilHeld(Player* player, Map* map)
    {
        if (Current().boss != Boss::Azil)
            return true;
        Creature* azil = BossOf(map, Boss::Azil);
        InstanceScript* script = ScriptOf(map);
        S::AzilMoment moment;
        moment.fixtureAlive = player->IsAlive();
        moment.alive = azil && azil->IsAlive();
        moment.engaged = azil && azil->IsEngaged();
        moment.inProgress = script && script->GetBossState(L::DATA_HIGH_PRIESTESS_AZIL) == IN_PROGRESS;
        moment.passive = azil && azil->HasReactState(REACT_PASSIVE);
        moment.flying = azil && azil->IsFlying();
        moment.shield = azil && azil->HasAura(AzilEnergyShield);
        moment.furyShield = azil && azil->HasAura(AzilFuryShield);
        moment.casting = azil && azil->HasUnitState(UNIT_STATE_CASTING);
        // Her evade despawns her in the same call (EnterEvadeMode, Reset, DespawnOnEvade, DespawnOrUnsummon): the next
        // tick finds her off the map or dead with no corpse, never a kill's corpse (r1 M-1).
        moment.vanished = !azil || !azil->IsInWorld() || azil->getDeathState() == DeathState::Dead;
        std::string_view const why = S::AzilStartFailure(moment);
        if (why.empty())
            return true;
        facts["azil_after_start"] = json{ { "engaged", moment.engaged }, { "in_progress", moment.inProgress },
            { "passive", moment.passive }, { "flying", moment.flying }, { "shield", moment.shield },
            { "fury_shield", moment.furyShield }, { "casting", moment.casting }, { "vanished", moment.vanished } };
        facts["start_undone_phase"] = state;
        facts["start_undone_ms"] = elapsed - engagedMs;
        Lost(why);
        return false;
    }

    // S3: QuickKillAfterMs into the pull, each of the boss's PlayerAuras put on the fixture by the boss, then its blow.
    void Kill(Player* player, Map* map)
    {
        if (std::string_view why = S::FixtureFailure(player->IsAlive()); !why.empty()) { Fail(why); return; }
        if (!AzilHeld(player, map))
            return;
        player->SetFullHealth();
        Creature* boss = BossOf(map, Current().boss);
        D::KillMoment moment;
        moment.bossInFight = boss && boss->IsAlive() && !boss->IsInEvadeMode();
        if (!moment.bossInFight) { Fail(D::KillFailure(moment)); return; }
        if (!kill.KillDue(elapsed))
            return;
        std::vector<uint32> const& spells = L::PlayerAuras(BossData(Current().boss));
        for (uint32 spell : spells)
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
        if (std::string_view why = D::KillFailure(moment); !why.empty()) { Fail(why); return; }
        Unit::Kill(player, boss);
        kill.Killed(elapsed);
        facts["kill_in_time"] = kill.InTime();
        Phase("sample");
    }

    // S3, one second after the kill: every aura the fixture holds but its passives, each with its caster's entry (0 for
    // a player). The judge reads the boss's PlayerAuras and any aura a Stonecore creature cast.
    void Sample(Player* player, Map* map)
    {
        if (!kill.SampleDue(elapsed))
            return;
        std::vector<uint32_t> held, casters;
        uint32 passives = 0;
        for (auto const& [spell, application] : player->GetAppliedAuras())
        {
            Aura const* aura = application->GetBase();
            if (aura->IsPassive())
            {
                ++passives;
                continue;
            }
            held.push_back(spell);
            casters.push_back(aura->GetCasterGUID().GetEntry());
        }
        facts["passives_skipped"] = passives;
        if (InstanceScript* script = ScriptOf(map))
            facts["boss_state_after"] = uint32(script->GetBossState(BossData(Current().boss)));
        Line(C::FormatQuickKillStim(Current().boss, uint32(kill.KillMs().value_or(0)), held, casters));
        StepDone();
    }

    // A clear's kill, and a wipe's kill once its boss came back: the boss in its fight, then the stimulus's blow.
    void Blow(Player* player, Map* map)
    {
        if (std::string_view why = S::FixtureFailure(player->IsAlive()); !why.empty()) { Fail(why); return; }
        if (!AzilHeld(player, map))
            return;
        player->SetFullHealth();
        Creature* boss = BossOf(map, Current().boss);
        if (!boss || !boss->IsAlive() || boss->IsInEvadeMode()) { Lost("boss_left_before_blow"); return; }
        Unit::Kill(player, boss);
        InstanceScript* script = ScriptOf(map);
        bool const done = script && script->GetBossState(BossData(Current().boss)) == DONE;
        facts[Tag("done")] = done;
        if (Current().step == S::Step::Wipe || Current().step == S::Step::AzilWipe)
            WipeLine(done);
        else if (!done)
        {
            Fail("boss_not_done");
            return;
        }
        StepDone();
    }

    // S1 and S2: the fixture whole for WipeAfterMs into the pull, then killed by the boss: the wipe. R10's watch is
    // armed first, so it covers every summon after the death.
    void WipeHold(Player* player, Map* map)
    {
        if (std::string_view why = S::FixtureFailure(player->IsAlive()); !why.empty()) { Fail(why); return; }
        Creature* boss = BossOf(map, Current().boss);
        if (!boss || !boss->IsAlive() || boss->IsInEvadeMode()) { Fail("boss_left_before_wipe"); return; }
        player->SetFullHealth();
        if (First())
        {
            clock.Begin(elapsed);
            return;
        }
        clock.Tick(elapsed);
        if (!clock.GivenUp(WipeAfterMs))
            return;
        // S2: her walls shut from an AI event 4 s into her pull, on her map's own passes. The wipe waits for both, up
        // to C3's bar from her engage, so harness timing never reads them open (r2 N-3); still open past it is G8's
        // FAIL.
        if (Current().boss == Boss::Slabhide && !WallsClosed(map) && elapsed - engagedMs < WallsClosedMs)
            return;
        aliveBeforeMax.store(0, std::memory_order_release);
        summonsSeen.store(0, std::memory_order_release);
        watchInstance.store(instance, std::memory_order_release);
        watchEntry.store(boss->GetEntry(), std::memory_order_release);
        facts["wipe_after_engage_ms"] = elapsed - engagedMs;
        wallsClosedAtWipe = WallsClosed(map);  // S2's floor: her pull's walls shut, on the wipe's tick (r1 I-4)
        Unit::Kill(boss, player);
        wipedMs = elapsed;
        wiped = true;
        Phase("wipe_back");
    }

    // A wipe's fixture, dead by the boss, moved out of its reach to the entrance before it stands up, so its return
    // pulls nothing. S9's goes there alive.
    void Away(Player* player)
    {
        AreaTriggerTeleport const* entrance = sObjectMgr->GetAreaTriggerTeleport(EntranceTrigger);
        if (!entrance) { Fail("trigger_missing"); return; }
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

    // The boss's return after a wipe or S9's evade: once no living copy was seen (the old one gone, despawned or dead),
    // the first living copy is back, read at that tick: its time since, its distance from its spot, whether it is
    // attackable and unhurt.
    void Back(Map* map, uint64 since)
    {
        if (backMs)
            return;
        Creature* boss = BossOf(map, Current().boss);
        if (!boss || !boss->IsInWorld() || !boss->IsAlive())
        {
            goneSeen = true;
            return;
        }
        if (!goneSeen)
            return;
        backMs = since;
        backDist = boss->GetExactDist(Spot(Current().boss));
        backAttackable = Attackable(boss);
        backFull = boss->IsFullHealth();
        facts["back_new_guid"] = boss->GetGUID() != bossGuid;
    }

    // S2's two walls both shut (GO_STATE_READY), as her pull leaves them.
    bool WallsClosed(Map* map)
    {
        for (ObjectRef const& wall : Table().walls)
            if (GameObject* door = Door(map, wall); !door || door->GetGoState() != GO_STATE_READY)
                return false;
        return true;
    }

    bool WallsOpen(Map* map)
    {
        for (ObjectRef const& wall : Table().walls)
            if (!Open(Door(map, wall)))
                return false;
        return true;
    }

    // S1 and S2's watch, BackWatchMs from the wipe: the boss's copies alive at each 1 s sample, its return (Back), and
    // S2's two walls both open, each read in the world thread a tick after the map moved them. Then its kill, from a
    // settle beside it.
    void WipeBack(Player* player, Map* map)
    {
        if (First())
        {
            Away(player);
            return;
        }
        StandUp(player);
        uint64 const since = elapsed - wipedMs;
        if (elapsed - lastSampleMs >= SampleEveryMs)
        {
            lastSampleMs = elapsed;
            aliveMax = std::max(aliveMax, Copies(map, BossEntry(Current().boss)));
        }
        Back(map, since);
        if (Current().boss == Boss::Slabhide && !wallsOpenMs && WallsOpen(map))
            wallsOpenMs = since;
        if (since < S::BackWatchMs)
            return;
        Disarm();
        facts["summons_seen"] = summonsSeen.load(std::memory_order_acquire);
        if (!backMs)
        {
            Note("boss_never_back");
            Step(false);
            WipeLine(false);
            Phase("cleanup");
            return;
        }
        Phase("settle");
    }

    // S8: Azil's phase 2, from the tick Earth Fury's shield is first seen on her (never before it began). Given up on
    // time and ticks both, named on its cause.
    void Phase2(Player* player, Map* map)
    {
        Health(player);
        if (std::string_view why = S::FixtureFailure(player->IsAlive()); !why.empty()) { Died(why); return; }
        if (!AzilHeld(player, map))
            return;
        player->SetFullHealth();
        if (First())
        {
            clock.Begin(elapsed);
            furyBegan = false;
        }
        else
            clock.Tick(elapsed);
        Creature* azil = BossOf(map, Boss::Azil);
        // Whether Earth Fury began, read on every tick (r1 M-2): its shield, its casting visual or her flight.
        furyBegan = furyBegan || (azil && (azil->HasAura(AzilFuryShield) || azil->HasAura(AzilFuryVisual) ||
            azil->IsFlying()));
        if (azil && azil->IsAlive() && azil->HasAura(AzilFuryShield))
        {
            furyMs = elapsed;
            facts["phase2_after_engage_ms"] = elapsed - engagedMs;
            Phase("into_p2");
            return;
        }
        if (!clock.GivenUp(Phase2WaitMs))
            return;
        InstanceScript* script = ScriptOf(map);
        S::Phase2Moment moment;
        moment.alive = azil && azil->IsAlive();
        moment.engaged = azil && azil->IsEngaged();
        moment.inProgress = script && script->GetBossState(L::DATA_HIGH_PRIESTESS_AZIL) == IN_PROGRESS;
        moment.furyBegan = furyBegan;
        Step(false);
        Fail(S::Phase2Failure(moment));
    }

    // S8: IntoPhase2Ms into her phase 2 the fixture is killed by her: the wipe, its time into phase 2 recorded.
    void IntoPhase2(Player* player, Map* map)
    {
        Health(player);
        if (std::string_view why = S::FixtureFailure(player->IsAlive()); !why.empty()) { Died(why); return; }
        if (!AzilHeld(player, map))
            return;
        player->SetFullHealth();
        Creature* azil = BossOf(map, Boss::Azil);
        if (!azil || !azil->IsAlive() || !furyMs) { Fail("azil_left_before_wipe"); return; }
        if (elapsed - *furyMs < S::IntoPhase2Ms)
            return;
        intoP2Ms = uint32(elapsed - *furyMs);
        followersAtWipe = Copies(map, L::NPC_DEVOUT_FOLLOWER, true);  // her waves on the wipe's tick (r1 I-5)
        Unit::Kill(azil, player);
        fixture.Wiped();
        wipedMs = elapsed;
        wiped = true;
        Phase("azil_back");
    }

    // S8's watch, BackWatchMs from the wipe: her summoned followers until none lives, and her return as a row after her
    // despawn (Back). Then her kill, from a settle beside her.
    void AzilBack(Player* player, Map* map)
    {
        if (First())
        {
            Away(player);
            return;
        }
        StandUp(player);
        uint64 const since = elapsed - wipedMs;
        if (!followersGoneMs && Copies(map, L::NPC_DEVOUT_FOLLOWER, true) == 0)
            followersGoneMs = since;
        Back(map, since);
        if (since < S::BackWatchMs)
            return;
        wipeEvades = C::AzilEvadesSoFar(instance);
        if (!backMs)
        {
            Note("azil_never_back");
            Step(false);
            WipeLine(false);
            Phase("cleanup");
            return;
        }
        Phase("settle");
    }

    // S9: EvadeAfterMs into her pull he goes. Leaving takes three phases, so that the move can't be what resets her.
    void EvadeHold(Player* player, Map* map)
    {
        if (std::string_view why = S::FixtureFailure(player->IsAlive()); !why.empty()) { Died(why); return; }
        if (!AzilHeld(player, map))
            return;
        player->SetFullHealth();
        if (First())
        {
            clock.Begin(elapsed);
            return;
        }
        clock.Tick(elapsed);
        if (clock.GivenUp(EvadeAfterMs))
            Phase("leave");
    }

    // S9: to the entrance by a near teleport, which keeps his combat (a dungeon's creature keeps its target at any
    // distance).
    void Leave(Player* player, Map* map)
    {
        if (std::string_view why = S::FixtureFailure(player->IsAlive()); !why.empty()) { Died(why); return; }
        if (!AzilHeld(player, map))
            return;
        player->SetFullHealth();
        if (First())
        {
            Away(player);
            return;
        }
        Phase("entrance");
    }

    // S9: arrived, he stands there EntranceMs and SettleTicks world ticks, and she must be in her fight on each: she is
    // updated with him there, so a move that reset her shows now. Ticks alone would not do: the core gives a dungeon's
    // creatures one tick in three at most, and waits for its map interval before it begins the three again.
    // Then his combat ends: that takes him off her threat list and touches nothing else of hers, and her next update
    // finds nobody to fight, as when a last player gets away alive. Her auras go first: one that did damage could take
    // him back into her fight.
    void Entrance(Player* player, Map* map)
    {
        if (std::string_view why = S::FixtureFailure(player->IsAlive()); !why.empty()) { Died(why); return; }
        if (!AzilHeld(player, map))
            return;
        player->SetFullHealth();
        if (First())
        {
            clock.Begin(elapsed);
            return;
        }
        clock.Tick(elapsed);
        if (!clock.GivenUp(EntranceMs))
            return;
        for (uint32 spell : L::PlayerAuras(BossData(Boss::Azil)))
            player->RemoveAurasDueToSpell(spell);
        facts["left_after_engage_ms"] = elapsed - engagedMs;
        player->CombatStop(true);
        leftMs = elapsed;
        Phase("evade_back");
    }

    // S9's watch, BackWatchMs from his leaving: her despawn, then her return as a row (Back). She is left there.
    void EvadeBack(Player* player, Map* map)
    {
        if (std::string_view why = S::FixtureFailure(player->IsAlive()); !why.empty()) { Died(why); return; }
        player->SetFullHealth();
        uint64 const since = elapsed - leftMs;
        Back(map, since);
        if (since < S::BackWatchMs)
            return;
        if (!backMs)
        {
            Note("azil_never_back");
            Step(false);
            EvadeLine(true);
            Phase("cleanup");
            return;
        }
        EvadeLine(true);
        StepDone();
    }

    // S9's line; a return never seen reads the whole watch.
    void EvadeLine(bool fixtureAlive)
    {
        C::AzilEvadeStim e;
        e.evades = C::AzilEvadesSoFar(instance);
        e.fixtureAlive = fixtureAlive;
        e.backMs = backMs ? uint32(*backMs) : uint32(S::BackWatchMs);
        e.backDist = backDist;
        e.attackable = backAttackable;
        e.backFull = backFull;
        Line(C::FormatAzilEvadeStim(e));
    }

    // The wipes' line, with what the watch read (a reading it never saw reads the whole watch: long, never short).
    void WipeLine(bool killed)
    {
        Disarm();
        uint32 const watch = uint32(S::BackWatchMs);
        if (Current().step == S::Step::AzilWipe)
        {
            C::AzilWipeStim w;
            w.intoP2Ms = intoP2Ms;
            w.followersAtWipe = followersAtWipe;
            w.followersGoneMs = followersGoneMs ? uint32(*followersGoneMs) : watch;
            w.backMs = backMs ? uint32(*backMs) : watch;
            w.backDist = backDist;
            w.attackable = backAttackable;
            w.killed = killed;
            w.fixtureMaxHp = fixture.MaxHp();
            w.fixtureMinHp = fixture.MinHp();
            w.fixtureDied = fixture.Died();
            w.evades = wipeEvades;
            Line(C::FormatAzilWipeStim(w));
            return;
        }
        C::WipeStim w;
        w.boss = Current().boss;
        w.backMs = backMs ? uint32(*backMs) : watch;
        w.backDist = backDist;
        w.killed = killed;
        w.summonAliveBeforeMax = aliveBeforeMax.load(std::memory_order_acquire);
        w.aliveMax = aliveMax;
        w.wallsOpenMs = wallsOpenMs ? uint32(*wallsOpenMs) : watch;
        w.wallsClosedAtWipe = wallsClosedAtWipe;
        Line(C::FormatWipeStim(w));
    }

    // S7: into 6070's box before Corborus's intro, and its trigger as a client sends it; the hold follows.
    void Box(Player* player)
    {
        if (std::string_view why = S::FixtureFailure(player->IsAlive()); !why.empty()) { Fail(why); return; }
        player->SetFullHealth();
        if (First())
        {
            Into(player, SlabhideTrigger);
            return;
        }
        if (!SendTrigger(player, SlabhideTrigger, "box"))
            return;
        boxInBox = true;  // the softlock line's proof: the hold tests the guard (r1 C-1)
        Phase("hold");
    }

    // S7's hold, HoldMs on time and ticks both, while the samples (SampleSoftlock) read the progress and Slabhide.
    void Hold(Player* player)
    {
        if (std::string_view why = S::FixtureFailure(player->IsAlive()); !why.empty()) { Fail(why); return; }
        player->SetFullHealth();
        if (First())
        {
            clock.Begin(elapsed);
            return;
        }
        clock.Tick(elapsed);
        if (!clock.GivenUp(S::HoldMs))
            return;
        facts["hold_progress_max"] = softlock.ProgressMax();
        facts["hold_slab_moved"] = softlock.SlabMovedBefore();
        holdDone = true;
        StepDone();
    }

    // S4's prep: at its point, the fixture logged out inside, saved there with his bind, in the intro's box the restart
    // reads its point from (Corborus's knockback can throw him out of 6076's, so he is put back first).
    void PrepDone(Player* player, Map* map)
    {
        if (!player->IsAlive()) { Fail("prep_unclean"); return; }
        uint32 const box = start.point == C::Intro::Corborus ? CorborusTrigger : SlabhideTrigger;
        if (First())
        {
            Into(player, box);
            return;
        }
        AreaTrigger const* at = sObjectMgr->GetAreaTrigger(box);
        if (!at || !player->IsInAreaTriggerRadius(at)) { Fail("prep_not_in_box"); return; }
        if (player->IsInCombat())
        {
            player->CombatStop(true);
            Note("combat_stopped_at_logout");
        }
        if (InstanceScript* script = ScriptOf(map))
            facts["prep_progress"] = script->GetData(L::DATA_EVENT_PROGRESS);
        Step(true);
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

    // S4's reading after the restart, once settled from the fixture's entry (the instance summons the boss as he
    // enters): the point from the intro box his prep left him in, the boss's distance from its respawn spot, whether it
    // is attackable, rock door 207343, and at the first restart M5's watch: his own navmesh path to Corborus (not dc's
    // route, which the sets' clears read) and whether it passes within 20 yd of Millhouse's first spot.
    void Read(Player* player, Map* map)
    {
        if (std::string_view why = S::FixtureFailure(player->IsAlive()); !why.empty()) { Fail(why); return; }
        player->SetFullHealth();
        if (First())
        {
            clock.Begin(elapsed);
            return;
        }
        clock.Tick(elapsed);
        if (!clock.Settled())
            return;
        AreaTrigger const* corborusBox = sObjectMgr->GetAreaTrigger(CorborusTrigger);
        AreaTrigger const* slabhideBox = sObjectMgr->GetAreaTrigger(SlabhideTrigger);
        std::optional<C::Intro> point;
        if (corborusBox && player->IsInAreaTriggerRadius(corborusBox))
            point = C::Intro::Corborus;
        else if (slabhideBox && player->IsInAreaTriggerRadius(slabhideBox))
            point = C::Intro::Slabhide;
        if (!point) { Fail("restart_point_unknown"); return; }
        Boss const boss = *point == C::Intro::Corborus ? Boss::Corborus : Boss::Slabhide;
        Creature* c = BossOf(map, boss);
        if (!c || !c->IsAlive())
        {
            if (!clock.GivenUp(ReadWaitMs))
                return;
            // What S4 tests went wrong, so its line is written, past G11's bar (the audit's rule B).
            Step(false);
            Note("boss_not_back");
            Line(C::FormatRestartStim(S::NotBack(*point, Open(Door(map, Table().door.front())))));
            Phase("cleanup");
            return;
        }
        C::RestartStim r;
        r.point = *point;
        r.bossDist = c->GetExactDist(Spot(boss));
        r.attackable = Attackable(c);
        r.doorOpen = Open(Door(map, Table().door.front()));
        if (*point == C::Intro::Corborus)
        {
            PathGenerator path(player);
            if (path.CalculatePath(c->GetPositionX(), c->GetPositionY(), c->GetPositionZ(), false) &&
                path.GetPathType() == PATHFIND_NORMAL)
            {
                r.plannedPathYd = path.getPathLength();
                for (G3D::Vector3 const& p : path.GetPath())
                    r.nearMillhouse =
                        r.nearMillhouse || std::hypot(p.x - MillhouseX, p.y - MillhouseY) <= MillhouseYards;
            }
        }
        if (InstanceScript* script = ScriptOf(map))
            facts["progress"] = script->GetData(L::DATA_EVENT_PROGRESS);
        Line(C::FormatRestartStim(r));
        StepDone();
    }

    // S6: the PlayerbotMgr a socketed login gets. Playerbots gives one only to a session with a socket
    // (Playerbots.cpp's OnPlayerLogin), so on the socketless fixture CanPacketReceive's relay would reach nobody; with
    // it, the relay reaches the bots whose master he is. Playerbots' destruct hook deletes it at his logout, which the
    // re-login after the cleanup proves (fixture_playerbot_mgr_gone).
    void Mgr(Player* player)
    {
        PlayerbotsMgr::instance().AddPlayerbotData(player, false);
        mgrAdded = true;
        Note("fixture_playerbot_mgr_added");
        if (!GET_PLAYERBOT_MGR(player) || GET_PLAYERBOT_AI(player)) { Fail("fixture_playerbot_mgr_failed"); return; }
        Phase("party");
    }

    // S6: the three grouped under him, with him as their master (RandomPlayerbotMgr's way for a real player); he then
    // stands on the entrance's teleporter.
    void Form(Player* player)
    {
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
        if (Into(player, TeleporterTrigger))
            Phase("behind");
    }

    // S6's start (r2 N-1, superseding r1 I-7's approach: 6196's arrival is 13.6 yd from 30002, too near for any
    // spot BehindYards back): the spot BehindYards of navmesh path from the fixture on the teleporter toward
    // Millhouse's first spot, the way into the dungeon, outside 30002's box, read as IsInAreaTriggerRadius reads a
    // player (its radius, else Position::IsWithinBox). Only a real navmesh path counts (r2 N-2, as Read's M5): never
    // PathGenerator's straight line or shortcut. With its path length and straight distance from him.
    struct BehindAt
    {
        G3D::Vector3 spot;
        float pathYd = 0.0f;
        float straightYd = 0.0f;
    };
    static std::optional<BehindAt> BehindSpot(Player* player)
    {
        AreaTrigger const* box = sObjectMgr->GetAreaTrigger(TeleporterTrigger);
        if (!box)
            return std::nullopt;
        PathGenerator path(player);
        if (!path.CalculatePath(MillhouseX, MillhouseY, MillhouseZ, false) || path.GetPathType() != PATHFIND_NORMAL)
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
            Position const at(spot.x, spot.y, spot.z);
            bool const inBox = box->radius > 0.0f ? at.GetExactDist(box->x, box->y, box->z) <= box->radius
                : at.IsWithinBox(Position(box->x, box->y, box->z, box->orientation), box->length / 2, box->width / 2,
                    box->height / 2);
            if (inBox)
                return std::nullopt;
            return BehindAt{ spot, BehindYards, player->GetExactDist(spot.x, spot.y, spot.z) };
        }
        return std::nullopt;
    }

    // S6: the three put on the way in from the fixture, facing him (BehindSpot); the leader's bind takes them into his
    // instance, and they must come along as his party. No such spot: party_behind_unreachable.
    void Behind(Player* player)
    {
        std::optional<BehindAt> const at = BehindSpot(player);
        if (!at) { Fail("party_behind_unreachable"); return; }
        behindPathYd = at->pathYd;
        behindStraightYd = at->straightYd;
        facts["party_behind_path_yd"] = behindPathYd;
        facts["party_behind_straight_yd"] = behindStraightYd;
        G3D::Vector3 const& spot = at->spot;
        for (std::size_t i = 0; i < party.size(); ++i)
        {
            Player* bot = Member(i);
            if (!bot || !bot->TeleportTo(player->GetMapId(), spot.x, spot.y, spot.z, player->GetAngle(spot.x, spot.y) +
                Pi))
            { Fail("party_entry_refused"); return; }
        }
        Phase("party_in");
    }

    void PartyIn(Player* player)
    {
        bool in = true;
        for (std::size_t i = 0; i < party.size(); ++i)
        {
            Player* bot = Member(i);
            if (!bot || bot->IsBeingTeleported() || bot->GetMapId() != player->GetMapId())
            {
                in = false;
                continue;
            }
            if (bot->GetInstanceId() != instance) { Fail("party_instance_split"); return; }
        }
        if (!in)
        {
            if (phaseMs >= PartyMs)
                Fail("party_entry_timeout");
            return;
        }
        StepDone();
    }

    // S6: 30002 as a client takes it, with each member's distance and box recorded first; the watch counts the fixture
    // and the three. A teleporter that refused leaves him outside her room, which the watch reads.
    void Fire(Player* player)
    {
        AreaTrigger const* teleporter = sObjectMgr->GetAreaTrigger(TeleporterTrigger);
        json at = json::array();
        std::vector<uint64_t> raw{ player->GetGUID().GetRawValue() };
        for (std::size_t i = 0; i < party.size(); ++i)
        {
            raw.push_back(party[i].GetRawValue());
            if (Player* bot = Member(i))
                at.push_back(json{ { "guid", party[i].GetCounter() }, { "yards", bot->GetDistance(player) },
                    { "in_box", teleporter && bot->IsInAreaTriggerRadius(teleporter) } });
        }
        facts["party_at_trigger"] = at;
        arrivals.emplace(raw);
        fireInBox = teleporter && player->IsInAreaTriggerRadius(teleporter);
        if (!SendTrigger(player, TeleporterTrigger, "teleporter"))
            return;
        facts["fixture_teleported"] = player->IsBeingTeleported();
        Phase("watch");
    }

    // S6's watch: each member's first sight in Slabhide's room, about the teleporter's arrival, from the fixture's own
    // (ElevatorWatch, which counts him as one of the four). Done when all four are there or ElevatorWatchMs after his
    // arrival. A fixture not there LeaderUpMs after the trigger, on time and ticks both, is named on whether he stood
    // in its box as it fired (S::TeleportFailure): the teleporter's fault is read, the harness's is no data.
    void Watch(Player* player, Map* map)
    {
        if (First())
            clock.Begin(elapsed);
        else
            clock.Tick(elapsed);
        auto const inRoom = [this, map](Player* p) {
            return p && p->IsInWorld() && !p->IsBeingTeleported() && p->GetMap() == map &&
                p->GetInstanceId() == instance && p->GetExactDist(TeleporterArrival) <= RoomYards;
        };
        if (inRoom(player))
        {
            arrivals->LeaderUp(elapsed);
            arrivals->Upstairs(player->GetGUID().GetRawValue(), elapsed);
        }
        else if (arrivals->Reached() == 0 && clock.GivenUp(LeaderUpMs))
        {
            Step(false);
            Lost(S::TeleportFailure(fireInBox));
            return;
        }
        for (std::size_t i = 0; i < party.size(); ++i)
            if (Player* bot = Member(i); inRoom(bot))
                arrivals->Upstairs(party[i].GetRawValue(), elapsed);
        if (!arrivals->Done(elapsed))
            return;
        json rows = json::array();
        for (T::ElevatorWatch::Fact const& f : arrivals->Facts())
            rows.push_back(json{ { "guid", ObjectGuid(f.member).GetCounter() },
                { "after_ms", f.afterMs ? json(*f.afterMs) : json(nullptr) } });
        facts["arrivals"] = rows;
        TeleportLine();
        StepDone();
    }

    // S6's line: the arrivals, and the three's start: its navmesh path length and straight distance from him (r2 N-1,
    // report-only).
    void TeleportLine()
    {
        Line(C::FormatTeleportStim(arrivals->Members(), arrivals->Reached(), arrivals->SlowestMs(), behindPathYd,
            behindStraightYd));
    }

    // The party first, masterless, ungrouped and sent home before the fixture leaves (Logout logs them out); then the
    // fixture, at its own level again.
    void Cleanup()
    {
        Disarm();
        Player* player = Human();
        for (std::size_t i = 0; i < party.size(); ++i)
            if (Player* bot = Member(i))
            {
                GET_PLAYERBOT_AI(bot)->SetMaster(nullptr);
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
        player->RemoveCharmAuras();
        for (uint32 boss = 0; boss < uint32(L::ENCOUNTER_COUNT); ++boss)
            for (uint32 spell : L::PlayerAuras(boss))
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

    // Home on map 0, then unbound from map 725 so the next stimulus enters a fresh instance.
    void Home()
    {
        Player* player = Human();
        bool const home = player && !player->IsBeingTeleported() && player->GetMapId() == 0;
        if (!home && player && phaseMs < HomeMs)
            return;
        if (player && !home)  // left away from home and maybe bound: the next stimulus would fail for it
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

    // S6: each tick, whoever of the three is online goes home to map 0, is unbound from map 725 there and logged out
    // (DojoPoison's way), a login still in flight at an abort included: done once the party's login window has passed
    // with nobody online (T::PartyLogoutState). Then, if the fixture had his mgr, him logged in again to prove it went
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
                Finish("party_cleanup_failed");
                return;
            case T::PartyLogout::Done:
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

    std::string Abort()
    {
        if (active && !CleaningUp())
            Fail("aborted");
        return "cleanup requested";
    }

    json Status() const
    {
        return { { "kind", "dojo-sc" }, { "format", 1 }, { "stimulus", S::KindName(start.kind) },
            { "token", start.token }, { "state", state }, { "failure", failure }, { "notes", notes },
            { "lines", lines }, { "facts", facts }, { "elapsed_ms", elapsed }, { "cleanup", cleanup } };
    }
};
Trial trial;

class Commands : public CommandScript
{
public:
    Commands() : CommandScript("DojoScCommands") { }
    ChatCommandTable GetCommands() const override
    {
        static ChatCommandTable commands{ { "start", Start, SEC_CONSOLE, Console::Yes },
            { "status", Status, SEC_CONSOLE, Console::Yes }, { "abort", Abort, SEC_CONSOLE, Console::Yes } };
        static ChatCommandTable dojo{ { "sc", commands } };
        return { { "dojo", dojo } };
    }
    static bool Start(ChatHandler* h, Tail args)
    {
        h->SendSysMessage("dojo sc: " + trial.Start(std::string(args)));
        return true;
    }
    static bool Status(ChatHandler* h)
    {
        h->SendSysMessage("dojo-sc " + trial.Status().dump());
        return true;
    }
    static bool Abort(ChatHandler* h)
    {
        h->SendSysMessage("dojo sc: " + trial.Abort());
        return true;
    }
};

class Ticks : public WorldScript
{
public:
    Ticks() : WorldScript("DojoScStimulusTicks", { WORLDHOOK_ON_UPDATE }) { }
    void OnUpdate(uint32 diff) override { trial.Update(diff); }
};
}  // namespace

void AddSC_dojo_sc_stimulus()
{
    new Commands();
    new Ticks();
    new Summons();
}
#else
void AddSC_dojo_sc_stimulus() { }
#endif
#else
void AddSC_dojo_sc_stimulus() { }
#endif
