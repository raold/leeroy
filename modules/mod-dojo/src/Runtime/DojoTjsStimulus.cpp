// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#include "DojoTjsStimulus.h"
#if DOJO_TRAINING_BUILD
#if defined(DOJO_OFFLINE_ACCEPTANCE) && DOJO_OFFLINE_ACCEPTANCE
// The Temple of the Jade Serpent gate's stimuli (task 10, S1-S7), each run by the human fixture, Dojomaster, in a
// normal instance of map 960 with mod-leeroy off, driven from the world thread one tick at a time:
//   wipe             S1: Liu's phase 3 by her own thresholds, the fixture killed (the wipe), Liu back home with every
//                    summon of her fight gone, then a new attempt to her phase 2.
//   quickkill        S3: one boss killed within 5 s of its moment (Mari's Bubble Burst, Zao's corruption, Yu'lon's
//                    summon, the Sha's Bounds of Reality), with each of its PlayerAuras on the fixture at the kill
//                    (Mari's Sha Residue from a pool he stands in), the fixture then out of every live hazard, and the
//                    auras it holds one second later.
//   lorewalker-wipe  S4: the story played to its case's state, the fixture killed, the reset read, then the same
//                    story again to its DONE; scroll-decay waits the Scroll's corpse out first and reads its return.
//   s7               S7: (a) the fixture's own blows on Strife to Ultimate Power; (b) a figment left to release its
//                    doubt.
//   restart-prep     S2: Mari and Lorewalker done, 9 courtyard kills, then the fixture logged out inside.
//   restart          S2: after the worldserver restarted, back in that instance: the saved count, the doors, the
//                    other 8 kills and Liu.
//   figments         S5: four playerbots grouped under the fixture in the Sha's room before the pull, all five in it
//                    with its door shut after it, one killed 55 s after his first Bounds, the second Bounds'
//                    figments, and Touch of Nothingness's holders.
//   entrance         S6: niche 7's trigger at level 85 with four playerbots 30 yd of path behind, taken as a client
//                    takes it; the exit back; then the trigger at level 79.
// Each ends in one dojo_tjs_stim line (the prep in none). A stimulus that cannot set its case up ends in a failure
// and no line, so the judge calls it no data. Every stimulus but the prep then sends the fixture home to map 0 and
// unbinds it from map 960, so the next one enters a fresh instance. The fixture plays with its GM mode off: IsWipe
// counts every player but game masters.
#include "DojoHuman.h"
#include "DojoRaid.h"
#include "DojoRuntime.h"
#include "DojoTjs.h"
#include "DojoTjsStim.h"
#include "LeeroyTjsPolicy.h"
#include "TempleOfTheJadeSerpent.h"
#include "AccountMgr.h"
#include "AllSpellScript.h"
#include "CellImpl.h"
#include "CharacterCache.h"
#include "Chat.h"
#include "CommandScript.h"
#include "Creature.h"
#include "DynamicObject.h"
#include "GameObject.h"
#include "GridNotifiers.h"
#include "GridNotifiersImpl.h"
#include "Group.h"
#include "GroupMgr.h"
#include "InstanceMapScript.h"
#include "InstanceSaveMgr.h"
#include "InstanceScript.h"
#include "Language.h"
#include "Log.h"
#include "Map.h"
#include "MoveSpline.h"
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
#include "ServerScript.h"
#include "Spell.h"
#include "SpellAuras.h"
#include "SpellInfo.h"
#include "SpellMgr.h"
#include "StringFormat.h"
#include "TemporarySummon.h"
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
#include <list>
#include <mutex>
#include <optional>
#include <set>
#include <string>
#include <string_view>
#include <vector>

namespace
{
using nlohmann::json;
using namespace Acore::ChatCommands;
namespace S = Dojo::TjsStim;
namespace T = Dojo::Tjs;
namespace L = Leeroy::Tjs;
namespace P = Leeroy::TjsPolicy;
using T::Boss;
using T::LorewalkerCase;

constexpr char const* FixtureName = "Dojomaster";
constexpr uint32 FixtureLevel = 80;
constexpr uint32 EntranceLevel = 85;     // S6: the temple's own level
constexpr uint32 RefusedLevel = 79;      // S6: below the map's minimum
constexpr uint32 TrialMs = 360000;       // the whole stimulus, cleanup aside
constexpr uint32 DecayTrialMs = 540000;  // scroll-decay: the corpse's 310 s, then its case, inside the runner's 600 s
constexpr uint32 EnterMs = 30000;        // a far teleport, into map 960 or back to Dalaran
constexpr uint32 SettleMs = 3000;        // at a spot, before a reading
constexpr uint32 ForceAfterMs = 3000;    // a pull nobody answered by proximity is forced
constexpr uint32 EngageWaitMs = 10000;   // the boss in its fight after the pull
// Mari's Bottom volley's triggers: the overlay's 56542 rows on map 960, which tjs_stim.py's prepare step counts.
constexpr uint32 StandTriggers = 10;
constexpr uint32 SummonWaitMs = 10000;   // Liu after the 17th kill, Yu'lon 0.5 s after her 30%
constexpr uint32 LiuDoneMs = 40000;      // Yu'lon beaten: her flight, the breath, and the guard's 25 s at worst
constexpr uint32 FreeShaMs = 10000;      // the Sha attackable and Liu's Minions of Doubt dead
constexpr uint32 MariMs = 150000;        // four waters (about 70 s), then Bubble Burst 4-6 s after the fourth
constexpr uint32 KneelDoneMs = 20000;    // her DONE about 10 s after the kneel
constexpr uint32 StoryStartMs = 3000;    // the story IN_PROGRESS at the Scroll's death
constexpr uint32 StoryMs = 60000;        // either story reaches its fight about 30 s after the Scroll's death
constexpr uint32 SunsMs = 120000;        // the suns raised, five suns and their Shas dead, Zao corrupted
constexpr uint32 ArmedMs = 1500;         // Lorewalker's wipe check runs each second once he meditates
constexpr uint32 BoundsWaitMs = 20000;   // the Sha's first Bounds of Reality 8-12 s after his pull
constexpr uint32 SecondBoundsMs = 75000; // the second 60 s after the first, cast delays aside
constexpr uint32 FigmentsReadMs = 1000;  // the second Bounds' figments, summoned with it
constexpr uint32 UltimateCapMs = 120000; // S7 (a): the first Ultimate Power read to its end, at most
constexpr uint32 ReturnsHoldMs = 6000;    // S4: the returns read again once the reset held, past one 5 s respawn pass
constexpr uint32 SwingMs = 1000;         // S7 (a) and strife6: one swing a second
constexpr uint32 PartyMs = 30000;        // the four logged in, and later teleported
constexpr uint32 HomeMs = 30000;         // the far teleport home
constexpr uint32 ReloginMs = 30000;      // the fixture logged in again, for S6's mgr check
constexpr float NearYards = 4.0f;
constexpr float BehindYards = 30.0f;
constexpr float TempleSearch = 150.0f;   // the searches about a boss or Lorewalker, as wide as ToT's scan
constexpr float NoExit = 9999.0f;        // S6: an exit that never brought the fixture back
constexpr float Pi = 3.14159265f;
// The temple's spells and creatures the stimuli read whose ids its scripts keep to themselves.
constexpr uint32 BubbleBurst = 106612;        // WiseMari.cpp
constexpr uint32 ShaResidue = 106653;         // the pool a water leaves where a blow kills it
constexpr uint32 MariDroplet = 56658;         // NPC_CORRUPT_DROPLET_SPLIT, three from each such water
constexpr uint32 MariWaters = 4;
constexpr uint32 IntensityStack = 113315;     // Lorewalker.cpp
constexpr uint32 IntensityProc = 113316;      // Intensity itself, whose proc adds the stacks
constexpr uint32 UltimatePower = 113309;
constexpr uint32 BoundsOfReality = 117665;    // ShaOfDoubt.cpp
constexpr uint32 ReleaseDoubt = 106112;
constexpr uint32 TouchOfNothingness = 106113;
constexpr uint32 Nothingness = 106228;        // Touch's pulse on its holder's allies
constexpr uint32 WitherWill = 106736;
constexpr uint32 DragonWave = 56789;          // Liu.cpp's NPC_DRAGON_WAVE
constexpr std::array<char const*, 4> PartyNames = { "Dojotank", "Dojoheala", "Dojodpsa", "Dojodpsb" };
Position const HomePoint(-8833.0f, 626.0f, 94.0f, 0.f);  // map 0: where the fixture's preparation leaves him

uint32 BossIndex(Boss boss) { return uint32(boss); }

using SpawnRef = std::pair<ObjectGuid::LowType, CreatureData const*>;
using ObjectRef = std::pair<ObjectGuid::LowType, GameObjectData const*>;
struct SpawnTable
{
    std::vector<SpawnRef> mari, lorewalker, scroll, sha, courtyard;
    std::vector<ObjectRef> twin, scrollkeepers, fountain, shaDoor;
};

// Map 960's spawns the stimuli use, read once: the world database's spawns do not change while the world runs. Liu,
// Yu'lon, Zao, the suns and the trial's foes are summoned.
SpawnTable const& Table()
{
    static SpawnTable const table = [] {
        SpawnTable t;
        for (auto const& [spawnId, data] : sObjectMgr->GetAllCreatureData())
        {
            if (data.mapid != L::MapId)
                continue;
            if (data.id == L::NPC_WISE_MARI)
                t.mari.emplace_back(spawnId, &data);
            else if (data.id == L::NPC_LOREWALKER_STONESTEP)
                t.lorewalker.emplace_back(spawnId, &data);
            else if (data.id == L::NPC_SCROLL)
                t.scroll.emplace_back(spawnId, &data);
            else if (data.id == L::NPC_SHA_OF_DOUBT)
                t.sha.emplace_back(spawnId, &data);
            else if (data.id == L::NPC_MINION_OF_DOUBT || data.id == L::NPC_LESSER_SHA)
                t.courtyard.emplace_back(spawnId, &data);
        }
        for (auto const& [spawnId, data] : sObjectMgr->GetAllGOData())
        {
            if (data.mapid != L::MapId)
                continue;
            if (data.id == L::GO_DOOR_TWIN_DRAGONS)
                t.twin.emplace_back(spawnId, &data);
            else if (data.id == L::GO_DOOR_SCROLLKEEPERS_EXIT)
                t.scrollkeepers.emplace_back(spawnId, &data);
            else if (data.id == L::GO_DOOR_FOUNTAIN_EXIT)
                t.fountain.emplace_back(spawnId, &data);
            else if (data.id == L::GO_DOOR_SHA_OF_DOUBT)
                t.shaDoor.emplace_back(spawnId, &data);
        }
        return t;
    }();
    return table;
}

// Why the world cannot hold the stimuli: map 960's instance script and the spawns they use.
std::string DataRefusal()
{
    InstanceTemplate const* instance = sObjectMgr->GetInstanceTemplate(L::MapId);
    if (!instance || !instance->ScriptId || sObjectMgr->GetScriptName(instance->ScriptId) != L::ScriptName ||
        !ScriptRegistry<InstanceMapScript>::GetScriptById(instance->ScriptId))
        return "tjs_script_unresolved";
    SpawnTable const& t = Table();
    if (t.mari.size() != 1 || t.lorewalker.size() != 1 || t.scroll.size() != 1 || t.sha.size() != 1 ||
        t.courtyard.size() < S::CourtyardKills)
        return "tjs_spawns_missing";
    if (t.twin.size() != 1 || t.scrollkeepers.size() != 1 || t.fountain.size() != 1 || t.shaDoor.size() != 1)
        return "tjs_objects_missing";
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

// A summon the instance keeps by its guid (Liu, Yu'lon, Zao).
Creature* ByGuid(Map* map, uint32 type)
{
    InstanceScript* script = ScriptOf(map);
    return script ? map->GetCreature(script->GetGuidData(type)) : nullptr;
}

std::vector<Creature*> LivingList(WorldObject* about, uint32 entry, float range = TempleSearch)
{
    std::list<Creature*> found;
    about->GetCreatureListWithEntryInGrid(found, entry, range);
    std::vector<Creature*> living;
    for (Creature* c : found)
        if (c->IsInWorld() && c->IsAlive())
            living.push_back(c);
    return living;
}

uint32 Living(WorldObject* about, uint32 entry, float range = TempleSearch)
{
    return uint32(LivingList(about, entry, range).size());
}

// Spots on rings about `from` that `from` can see, on ground.
std::vector<S::Candidate> Candidates(Unit* from, std::vector<float> const& radii)
{
    std::vector<S::Candidate> out;
    Map* map = from->GetMap();
    for (float radius : radii)
        for (S::Spot spot : S::Ring({ from->GetPositionX(), from->GetPositionY(), from->GetPositionZ() }, radius, 16))
        {
            float const z = map->GetHeight(from->GetPhaseMask(), spot.x, spot.y, spot.z + 5.0f, true, 15.0f);
            S::Candidate c{ { spot.x, spot.y, z }, false };
            c.reachable = z > INVALID_HEIGHT + 1.0f && from->IsWithinLOS(spot.x, spot.y, z + 2.0f);
            out.push_back(c);
        }
    return out;
}

// The map's pools of a persistent area aura a creature cast (DojoBrcStimulus.cpp's), as ExitSpot reads them; of one
// spell only when `only` names it.
struct PoolWorker
{
    std::vector<S::Pool> pools;
    uint32 only = 0;

    void Visit(std::unordered_map<ObjectGuid, DynamicObject*>& objects)
    {
        for (auto const& [guid, pool] : objects)
        {
            if (!pool->IsInWorld() || !pool->GetCasterGUID().IsCreatureOrVehicle() ||
                (only && pool->GetSpellId() != only))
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

// The widest effect radius of a spell, 0 when it is missing or has none.
float PulseRadius(uint32 spell)
{
    float radius = 0.0f;
    if (SpellInfo const* info = sSpellMgr->GetSpellInfo(spell))
        for (SpellEffectInfo const& effect : info->GetEffects())
            radius = std::max(radius, effect.CalcRadius());
    return radius;
}

// Every live hazard about the fixture: the map's pools, and each living Jade Fire as a pool of its periodic's radius.
std::vector<S::Pool> Hazards(Player* player)
{
    PoolWorker worker;
    TypeContainerVisitor<PoolWorker, MapStoredObjectTypesContainer> visitor(worker);
    visitor.Visit(player->GetMap()->GetObjectsStore());
    float const radius = PulseRadius(L::SPELL_JADE_FIRE_PERIODIC);
    if (radius > 0.0f)
        for (Creature* fire : LivingList(player, L::NPC_JADE_FIRE, S::ScanYards))
            worker.pools.push_back({ { fire->GetPositionX(), fire->GetPositionY(), fire->GetPositionZ() }, radius });
    return worker.pools;
}

std::vector<S::Pool> ResiduePools(Player* player)
{
    PoolWorker worker;
    worker.only = ShaResidue;
    TypeContainerVisitor<PoolWorker, MapStoredObjectTypesContainer> visitor(worker);
    visitor.Visit(player->GetMap()->GetObjectsStore());
    return worker.pools;
}

// An aura only a pool gives (effect 27): AddAura finds no effect of it to put on a player.
bool OnlyFromPool(uint32 spell)
{
    SpellInfo const* info = sSpellMgr->GetSpellInfo(spell);
    return info && info->HasEffect(SPELL_EFFECT_PERSISTENT_AREA_AURA);
}

S::Candidate Here(Player* player)
{
    return { { player->GetPositionX(), player->GetPositionY(), player->GetPositionZ() }, true };
}

S::Point PointOf(WorldObject const* object)
{
    return { object->GetPositionX(), object->GetPositionY(), object->GetPositionZ() };
}

// Whether a point is in an area trigger, as Player::IsInAreaTriggerRadius reads a player: its radius, else its box.
bool InTrigger(AreaTrigger const* trigger, S::Point p)
{
    Position const at(p.x, p.y, p.z);
    if (trigger->radius > 0.0f)
        return at.GetExactDist(trigger->x, trigger->y, trigger->z) <= trigger->radius;
    return at.IsWithinBox(Position(trigger->x, trigger->y, trigger->z, trigger->orientation), trigger->length / 2,
        trigger->width / 2, trigger->height / 2);
}

// A client's packet as WorldSession::Update's receive loop handles it (WorldSession.cpp:515-609 at core 020e207d), on
// the fixture's socketless session, whose queue that loop reads only while a socket is set: its STATUS_LOGGEDIN
// branch for a player in the world, CanPacketReceive (where playerbots relays it to a master's bots), then the opcode's
// handler, in the world thread, as the loop runs a thread-unsafe one, with its catch of a read past the packet's end
// (627-666: the packet is skipped). The loop's AntiDOS evaluation is skipped (the receipt's antidos_skipped), and so
// are its timer metric and LogUnprocessedTail (the receipt keeps the unread bytes). RECEIVE_LOOP in tjs_stim.py pins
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
    TeleportWatch() : PlayerScript("DojoTjsTeleports", { PLAYERHOOK_ON_BEFORE_TELEPORT }) { }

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

// The moments a tick could miss, from the hooks that see them, in whichever map thread they fire: a cast's start
// (Bubble Burst) or its going off (Ultimate Power), an aura's application or new stack (Intensity, Ultimate Power,
// Bounds of Reality, Touch of Nothingness), Release Doubt's heal on the Sha, Nothingness's hit on a member, the death
// of one of Mari's waters, and Bounds of Reality running out or the Sha's evade. Each is kept only for the stimulus's
// own instance while it listens; the world thread drains them between map updates and stamps each with its own clock,
// so their times are one tick's resolution.
enum class Seen : uint8
{
    Prepare,
    Cast,
    AuraApply,
    SpellDamage,
    Heal,
    Death,
    Blow,        // the Sha's swing, or the start of his Wither Will
    AuraExpire,  // Bounds of Reality, by itself: neither his script nor his evade took it off
    Evade        // the Sha's
};
struct Heard
{
    Seen seen = Seen::Prepare;
    uint32 spell = 0;
    ObjectGuid unit;   // the caster, the aura's holder, the damaged member, the healed or evading Sha, the dead water
    ObjectGuid other;  // the healer, the killer, or whom the Sha strikes
    uint32 value = 0;  // a stack count, or the members holding Touch of Nothingness
};
std::atomic<bool> listening{ false };
std::atomic<uint32> listenInstance{ 0 };
std::mutex eventsLock;
std::vector<Heard> events;
constexpr std::size_t EventsKept = 2000;

bool InTemple(Unit const* unit)
{
    return unit && unit->IsInWorld() && unit->GetMapId() == L::MapId &&
        unit->GetInstanceId() == listenInstance.load(std::memory_order_acquire);
}

void Record(Heard const& e)
{
    std::lock_guard<std::mutex> guard(eventsLock);
    if (events.size() < EventsKept)
        events.push_back(e);
}

std::vector<Heard> TakeEvents()
{
    std::vector<Heard> taken;
    std::lock_guard<std::mutex> guard(eventsLock);
    taken.swap(events);
    return taken;
}

// The members holding Touch of Nothingness, counted in the map's own thread.
uint32 TouchHolders(Map* map)
{
    uint32 holders = 0;
    map->DoForAllPlayers([&holders](Player* p) {
        if (p->IsAlive() && p->HasAura(TouchOfNothingness))
            ++holders;
    });
    return holders;
}

uint32 LivingPlayers(Map* map)
{
    uint32 living = 0;
    map->DoForAllPlayers([&living](Player* p) {
        if (p->IsAlive() && !p->IsGameMaster())
            ++living;
    });
    return living;
}

class SpellHooks : public AllSpellScript
{
public:
    SpellHooks() : AllSpellScript("DojoTjsSpells", { ALLSPELLHOOK_ON_PREPARE, ALLSPELLHOOK_ON_CAST }) { }

    void OnSpellPrepare(Spell* spell, Unit* caster, SpellInfo const* info) override
    {
        if (!listening.load(std::memory_order_acquire) || !info ||
            (info->Id != BubbleBurst && info->Id != BoundsOfReality && info->Id != WitherWill) || !InTemple(caster))
            return;
        if (info->Id == WitherWill)
        {
            Unit* target = spell->m_targets.GetUnitTarget();
            Record({ Seen::Blow, info->Id, caster->GetGUID(), target ? target->GetGUID() : ObjectGuid::Empty, 0 });
            return;
        }
        Record({ Seen::Prepare, info->Id, caster->GetGUID(), ObjectGuid::Empty,
                 info->Id == BoundsOfReality ? LivingPlayers(caster->GetMap()) : 0u });
    }

    // Ultimate Power going off, with the caster's Intensity stacks at that moment.
    void OnSpellCast(Spell* /*spell*/, Unit* caster, SpellInfo const* info, bool /*skipCheck*/) override
    {
        if (!listening.load(std::memory_order_acquire) || !info || info->Id != UltimatePower || !InTemple(caster))
            return;
        Aura const* stacks = caster->GetAura(IntensityStack);
        Record({ Seen::Cast, info->Id, caster->GetGUID(), ObjectGuid::Empty,
                 stacks ? uint32(stacks->GetStackAmount()) : 0u });
    }
};

class UnitHooks : public UnitScript
{
public:
    UnitHooks() : UnitScript("DojoTjsUnits", true, { UNITHOOK_ON_AURA_APPLY, UNITHOOK_MODIFY_HEAL_RECEIVED,
                                                      UNITHOOK_MODIFY_SPELL_DAMAGE_TAKEN, UNITHOOK_ON_UNIT_DEATH,
                                                      UNITHOOK_MODIFY_MELEE_DAMAGE, UNITHOOK_ON_AURA_REMOVE,
                                                      UNITHOOK_ON_UNIT_ENTER_EVADE_MODE }) { }

    // A new aura or a new stack of one (Unit::_TryStackingOrRefreshingExistingAura calls this hook too).
    void OnAuraApply(Unit* unit, Aura* aura) override
    {
        if (!listening.load(std::memory_order_acquire) || !aura)
            return;
        uint32 const spell = aura->GetId();
        if (spell != IntensityStack && spell != BoundsOfReality && spell != TouchOfNothingness &&
            spell != UltimatePower)
            return;
        if (!InTemple(unit))
            return;
        uint32 const value = spell == TouchOfNothingness ? TouchHolders(unit->GetMap()) : aura->GetStackAmount();
        Record({ Seen::AuraApply, spell, unit->GetGUID(), ObjectGuid::Empty, value });
    }

    void OnAuraRemove(Unit* unit, AuraApplication* application, AuraRemoveMode mode) override
    {
        if (!listening.load(std::memory_order_acquire) || mode != AURA_REMOVE_BY_EXPIRE || !application ||
            !application->GetBase() || application->GetBase()->GetId() != BoundsOfReality || !InTemple(unit))
            return;
        Record({ Seen::AuraExpire, BoundsOfReality, unit->GetGUID(), ObjectGuid::Empty, 0 });
    }

    void OnUnitEnterEvadeMode(Unit* unit, uint8 /*evadeReason*/) override
    {
        if (!listening.load(std::memory_order_acquire) || !unit || unit->GetEntry() != L::NPC_SHA_OF_DOUBT ||
            !InTemple(unit))
            return;
        Record({ Seen::Evade, 0, unit->GetGUID(), ObjectGuid::Empty, 0 });
    }

    // The two calls name the healer and the healed in opposite orders (Unit::HealBySpell, AuraEffect's periodic heal):
    // the Sha is whichever of them he is.
    void ModifyHealReceived(Unit* target, Unit* healer, uint32& /*heal*/, SpellInfo const* info) override
    {
        if (!listening.load(std::memory_order_acquire) || !info || info->Id != ReleaseDoubt)
            return;
        bool const targetIsSha = target && target->GetEntry() == L::NPC_SHA_OF_DOUBT;
        Unit* sha = targetIsSha ? target : (healer && healer->GetEntry() == L::NPC_SHA_OF_DOUBT ? healer : nullptr);
        Unit* from = targetIsSha ? healer : target;
        if (!sha || !InTemple(sha))
            return;
        Record({ Seen::Heal, info->Id, sha->GetGUID(), from ? from->GetGUID() : ObjectGuid::Empty, 0 });
    }

    // Nothingness hitting a member: a pulse of Touch of Nothingness, with the holders at that moment.
    void ModifySpellDamageTaken(Unit* target, Unit* /*attacker*/, int32& /*damage*/, SpellInfo const* info) override
    {
        if (!listening.load(std::memory_order_acquire) || !info || info->Id != Nothingness || !target ||
            !target->IsPlayer() || !InTemple(target))
            return;
        Record({ Seen::SpellDamage, info->Id, target->GetGUID(), ObjectGuid::Empty, TouchHolders(target->GetMap()) });
    }

    // The Sha's swing at a member, whether or not it lands.
    void ModifyMeleeDamage(Unit* target, Unit* attacker, uint32& /*damage*/) override
    {
        if (!listening.load(std::memory_order_acquire) || !attacker || !target ||
            attacker->GetEntry() != L::NPC_SHA_OF_DOUBT || !target->IsPlayer() || !InTemple(attacker))
            return;
        Record({ Seen::Blow, 0, attacker->GetGUID(), target->GetGUID(), 0 });
    }

    void OnUnitDeath(Unit* unit, Unit* killer) override
    {
        if (!listening.load(std::memory_order_acquire) || !unit || unit->GetEntry() != L::NPC_CORRUPT_LIVING_WATER ||
            !InTemple(unit))
            return;
        Record({ Seen::Death, 0, unit->GetGUID(), killer ? killer->GetGUID() : ObjectGuid::Empty, 0 });
    }
};

// S6's level message: the trigger's refusal to the fixture's socketless session, which OnPacketSent sees before
// WorldSession::SendPacket drops it for want of a socket. Armed only for that one attempt.
std::atomic<WorldSession*> messageSession{ nullptr };
std::mutex messagesLock;
std::vector<std::string> messages;
constexpr std::size_t MessagesKept = 20;

class Packets : public ServerScript
{
public:
    Packets() : ServerScript("DojoTjsPackets", { SERVERHOOK_ON_PACKET_SENT }) { }

    void OnPacketSent(WorldSession* session, WorldPacket const& packet) override
    {
        if (packet.GetOpcode() != SMSG_AREA_TRIGGER_MESSAGE || !session ||
            session != messageSession.load(std::memory_order_acquire))
            return;
        WorldPacket copy(packet);
        copy.rpos(0);
        try
        {
            uint32 length = 0;
            std::string text;
            copy >> length >> text;
            std::lock_guard<std::mutex> guard(messagesLock);
            if (messages.size() < MessagesKept)
                messages.push_back(text);
        }
        catch (ByteBufferException const&) { }
    }
};

std::vector<std::string> TakeMessages()
{
    std::vector<std::string> taken;
    std::lock_guard<std::mutex> guard(messagesLock);
    taken.swap(messages);
    return taken;
}

struct Trial
{
    S::Start start;
    std::string state = "idle", failure;
    std::vector<std::string> lines, notes;
    json facts = json::object();
    uint32 elapsed = 0, phaseMs = 0, instance = 0;
    bool active = false, cleanup = false, entered = false, forced = false;
    std::optional<S::Point> sentTo;  // a placement sent and not yet read (Arrival)
    uint64 sentMs = 0;
    std::vector<Heard> fresh;  // this tick's events
    // S1
    bool wiped = false;
    uint64 wipedMs = 0;
    std::optional<uint64> backMs;
    uint32 summonsLeft = 0;
    // S2
    uint32 killsSaved = 0;
    bool twinOpen = false, exitsOpen = false;
    uint64 lastKillMs = 0;
    std::optional<uint64> summonedMs;
    // S3
    S::QuickKill clock;
    bool mariPulled = false;
    std::optional<S::Stand> standSent;  // Mari's stand, sent; its facts wait for its arrival
    uint32 standTriggers = 0;
    uint32 watersDead = 0;
    bool poolSent = false;  // the fixture sent into a Sha Residue pool
    // S4 and S7 (a)
    T::LorewalkerWipe wipe;
    bool storyAgain = false, scrollKilled = false, lootAtDeath = false, scrollLooted = false;
    uint64 scrollDiedMs = 0, storyKilledMs = 0, lastSwingMs = 0, lastRiseMs = 0, pullMs = 0;
    std::optional<uint64> armedMs, stack10Ms, castMs, foesGoneMs, settledMs;
    uint32 sunsKilled = 0, foeDeaths = 0, scrollBacksBefore = 0, maxStack = 0, casts = 0, intensityAfter = 0;
    ObjectGuid strifeGuid;
    uint32 placements = 0;
    S::IntensityWatch intensity;
    std::optional<bool> intensityOn;
    bool ultimateAura = false;
    // S5 and S7 (b)
    std::optional<uint64> firstBoundsMs, secondBoundsMs, killedMs, healMs, figmentDeadMs;
    uint32 heals = 0;
    bool partyLost = false;
    ObjectGuid killedGuid, figmentGuid;
    S::BoundsFigments figments;
    S::BoundsEnd boundsEnd;
    S::TouchCount touch;
    // S5 and S6
    std::vector<ObjectGuid> party;
    ObjectGuid partyGroup;
    bool mgrAdded = false, partyRefused = false;
    // S6
    S::ElevatorWatch arrivals{ std::vector<uint64_t>{} };
    S::Point arrivalPoint{}, refuseFrom{};
    bool arrived = false, refuseSent = false;
    float arrivalDist = 0.0f, exitDist = NoExit;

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
    uint32 Deadline() const
    {
        bool const slow = start.kind == S::Kind::LorewalkerWipe && start.lorewalkerCase == LorewalkerCase::ScrollDecay;
        return slow ? DecayTrialMs : TrialMs;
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
        S::Kind const kind = parsed.start->kind;
        // The way in is the entrance's own trigger; S6 takes it and its exit as a client does.
        AreaTriggerTeleport const* in = sObjectMgr->GetAreaTriggerTeleport(S::EntranceTrigger);
        AreaTrigger const* niche = sObjectMgr->GetAreaTrigger(S::EntranceTrigger);
        if (!in || in->target_mapId != L::MapId || !niche)
            return "trigger_missing";
        if (kind == S::Kind::Entrance)
        {
            AreaTrigger const* way = sObjectMgr->GetAreaTrigger(S::ExitTrigger);
            AreaTriggerTeleport const* out = sObjectMgr->GetAreaTriggerTeleport(S::ExitTrigger);
            if (!way || way->map != L::MapId || !out || out->target_mapId != niche->map)
                return "trigger_missing";
            // S6's level message goes out as an area-trigger message in print mode 1 only (PlayerStorage.cpp's
            // dungeon access check); another mode would read the refusal as none.
            if (sWorld->getIntConfig(CONFIG_DUNGEON_ACCESS_REQUIREMENTS_PRINT_MODE) != 1)
                return "print_mode_not_1";
        }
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
        if (kind == S::Kind::Figments || kind == S::Kind::Entrance)
        {
            if (kind == S::Kind::Entrance)
            {
                // The fixture's PlayerbotMgr logs in with him (PlayerbotMgr::OnPlayerLogin): above SelfBotLevel 2 it
                // makes him a bot (`self`), and with BotAutologin it logs his account's characters in.
                if (sPlayerbotAIConfig.SelfBotLevel > 2 || sPlayerbotAIConfig.BotAutologin)
                    return "fixture_playerbot_mgr_unsafe";
                // A far-followed bot lands FollowDistance from the leader, who stands on the trigger's target: within
                // TargetYards it would read as the trigger's own teleport.
                if (sPlayerbotAIConfig.FollowDistance <= Dojo::TottStim::TargetYards)
                    return "follow_distance_within_target";
            }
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
        cleanup = wiped = mgrAdded = false;
        wipedMs = lastKillMs = 0;
        backMs.reset(); summonedMs.reset();
        summonsLeft = killsSaved = 0;
        twinOpen = exitsOpen = false;
        clock = S::QuickKill();
        mariPulled = false;
        standSent.reset();
        standTriggers = 0;
        watersDead = 0;
        poolSent = false;
        sentTo.reset();
        sentMs = 0;
        placements = 0;
        wipe = T::LorewalkerWipe();
        wipe.lorewalkerCase = start.lorewalkerCase;
        storyAgain = scrollKilled = lootAtDeath = scrollLooted = false;
        scrollDiedMs = storyKilledMs = lastSwingMs = lastRiseMs = pullMs = 0;
        armedMs.reset(); stack10Ms.reset(); castMs.reset(); foesGoneMs.reset(); settledMs.reset();
        sunsKilled = foeDeaths = scrollBacksBefore = maxStack = casts = intensityAfter = 0;
        strifeGuid.Clear();
        intensity = {}; intensityOn.reset();
        ultimateAura = false;
        firstBoundsMs.reset(); secondBoundsMs.reset(); killedMs.reset(); healMs.reset(); figmentDeadMs.reset();
        heals = 0;
        partyLost = false;
        killedGuid.Clear(); figmentGuid.Clear();
        figments = S::BoundsFigments();
        boundsEnd = S::BoundsEnd();
        touch = S::TouchCount();
        arrived = refuseSent = false;
        arrivalDist = 0.0f;
        exitDist = NoExit;
        party = members;
        partyGroup.Clear();
        std::vector<uint64_t> raw;
        for (ObjectGuid guid : party)
            raw.push_back(guid.GetRawValue());
        arrivals = S::ElevatorWatch(raw);
        partyRefused = false;
        for (ObjectGuid guid : party)
            partyRefused = !Dojo::LoginRaidFixture(guid) || partyRefused;
        TakeEvents();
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
        fresh = TakeEvents();
        if (state == "cleanup") { Cleanup(); return; }
        if (state == "home") { Home(); return; }
        if (state == "logout") { Logout(); return; }
        if (state == "relogin") { Relogin(); return; }
        if (elapsed > Deadline()) { Fail("tjs_deadline"); return; }
        if (state == "login") { Login(); return; }
        Player* player = Human();
        if (!player) { Fail("tjs_body_changed"); return; }
        if (player->IsBeingTeleported())
        {
            // A placement whose teleport is still not done past its wait never came (#716 review r1 M5); no new one can
            // go while it is pending, so it ends the stimulus by its name.
            if (sentTo && S::ArrivalOf(*sentTo, S::Point{ player->GetPositionX(), player->GetPositionY(),
                    player->GetPositionZ() }, sentMs, elapsed) == S::Arrival::NotReached)
                Fail(NotReached());
            return;
        }
        if (state == "enter") { Enter(player); return; }
        Map* map = player->GetMap();
        // S6 starts in Dalaran and ends there; the rest never leave their instance.
        if (start.kind != S::Kind::Entrance && (map->GetId() != L::MapId || map->GetInstanceId() != instance))
        { Fail("tjs_left_instance"); return; }
        if (state == "courtyard") Courtyard(player, map);
        else if (state == "liu_wait") LiuWait(player, map);
        else if (state == "liu_pull") LiuPull(player, map);
        else if (state == "liu_phase3") LiuPhase3(player, map);
        else if (state == "wipe") Wipe(player, map);
        else if (state == "liu_back") LiuBack(player, map);
        else if (state == "liu_phase2") LiuPhase2(player, map);
        else if (state == "liu_beaten") LiuBeaten(player, map);
        else if (state == "free_sha") FreeSha(player, map);
        else if (state == "sha_room") ShaRoom(player, map);
        else if (state == "sha_pull") ShaPull(player, map);
        else if (state == "room_check") RoomCheck(player, map);
        else if (state == "bounds") Bounds(player, map);
        else if (state == "doubt") Doubt(player, map);
        else if (state == "figments") Figments(player, map);
        else if (state == "mari") Mari(player, map);
        else if (state == "kneel") Kneel(player, map);
        else if (state == "story") Story(player, map);
        else if (state == "suns") Suns(player, map);
        else if (state == "foes") Foes(player, map);
        else if (state == "strife") Swing(player, map);
        else if (state == "lore_armed") LoreArmed(player, map);
        else if (state == "reset") Reset(player, map);
        else if (state == "decay") Decay(player, map);
        else if (state == "kill") Kill(player, map);
        else if (state == "sample") Sample(player, map);
        else if (state == "doors") Doors(player, map);
        else if (state == "niche_in") NicheIn(player);
        else if (state == "mgr") Mgr(player);
        else if (state == "party") Form(player);
        else if (state == "behind") Behind(player);
        else if (state == "party_in") PartyIn(player);
        else if (state == "fire") Fire(player);
        else if (state == "watch") Watch(player);
        else if (state == "exit") Exit(player);
        else if (state == "exit_back") ExitBack(player);
        else if (state == "refuse") Refused79(player);
        else if (state == "prep_done") PrepDone(player);
    }

    // Which placement never came: the stand, the kill's pool, the Sha's room, else the trial's melee.
    std::string_view NotReached() const
    {
        if (standSent)
            return "stand_not_reached";
        if (state == "kill")
            return "residue_pool_not_reached";
        return state == "sha_room" ? "sha_room_not_reached" : "melee_not_reached";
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
        { Fail("unclean_tjs_fixture"); return; }
        for (std::size_t i = 0; i < party.size(); ++i)
            if (Player* p = Member(i); p->GetGroup() || p->GetLevel() != FixtureLevel || !p->IsAlive())
            { Fail("unclean_party"); return; }
        if (player->IsGameMaster())
            Note("gm_mode_turned_off");
        player->SetGameMaster(false);
        facts["weapon_skill"] = player->GetBaseWeaponSkillValue(BASE_ATTACK);
        facts["weapon_skill_max"] = player->GetMaxSkillValueForLevel();
        Map* map = player->GetMap();
        if (start.kind == S::Kind::Restart)
        {
            // Back where the prep left him, or the instance was lost.
            if (map->GetId() != L::MapId || map->GetInstanceId() != start.instance) { Fail("instance_lost"); return; }
            instance = start.instance;
            facts["instance"] = instance;
            if (!Instanced(map))
                return;
            Listen();
            Phase("doors");
            return;
        }
        if (map->GetId() == L::MapId) { Fail("unclean_tjs_fixture"); return; }
        if (sInstanceSaveMgr->PlayerGetBoundInstance(player->GetGUID(), L::MapId, DUNGEON_DIFFICULTY_NORMAL))
        {
            sInstanceSaveMgr->PlayerUnbindInstance(player->GetGUID(), L::MapId, DUNGEON_DIFFICULTY_NORMAL, true,
                player);
            Note("unbound_old_instance");
        }
        if (start.kind == S::Kind::Entrance)
        {
            // S6 stands in niche 7's trigger at the temple's own level and takes it there.
            AreaTrigger const* niche = sObjectMgr->GetAreaTrigger(S::EntranceTrigger);
            if (!niche) { Fail("trigger_missing"); return; }
            player->GiveLevel(uint8(EntranceLevel));
            if (!player->TeleportTo(niche->map, niche->x, niche->y, niche->z, player->GetOrientation()))
            { Fail("niche_refused"); return; }
            Phase("niche_in");
            return;
        }
        // The world's own way in: the entrance's area trigger.
        AreaTriggerTeleport const* entrance = sObjectMgr->GetAreaTriggerTeleport(S::EntranceTrigger);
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
            Fail("tjs_script_missing");
            return false;
        }
        return true;
    }

    void Listen()
    {
        TakeEvents();
        listenInstance.store(instance, std::memory_order_release);
        listening.store(true, std::memory_order_release);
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
        Listen();
        switch (start.kind)
        {
            case S::Kind::Wipe:
                Phase("courtyard");
                break;
            case S::Kind::QuickKill:
                switch (start.boss)
                {
                    case Boss::Mari: Phase("mari"); break;
                    case Boss::Lorewalker: Phase("story"); break;
                    case Boss::Liu: Phase("courtyard"); break;
                    case Boss::Sha: Phase("courtyard"); break;
                }
                break;
            case S::Kind::LorewalkerWipe:
                Phase("story");
                break;
            case S::Kind::S7:
                Phase(start.part == S::S7Part::A ? "story" : "courtyard");
                break;
            case S::Kind::RestartPrep:
                Phase("mari");
                break;
            case S::Kind::Figments:
                Phase("courtyard");
                break;
            case S::Kind::Restart:
            case S::Kind::Entrance:
                Fail("tjs_entered");  // the restart never teleports in, and S6 takes the trigger itself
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

    void Beside(Player* player, Unit* target)
    {
        float x, y, z;
        target->GetNearPoint(player, x, y, z, player->GetCombatReach(), NearYards, target->GetOrientation());
        player->NearTeleportTo(x, y, z, target->GetAngle(x, y) + Pi);
    }

    // stim-fix A: Mari's fixture on the Lib's stand (DojoTjsStim.h), the most room from every Hydrolance volley in her
    // room, her Bottom volley's triggers found as her script finds them, their grids loaded first and every one of them
    // there (#716 review r1 M4). Too few triggers or none clear fails before any move, a refused teleport at once; the
    // stand's facts wait for its arrival (StandArrived, #716 review r1 M5).
    void Stand(Player* player, Creature* mari)
    {
        mari->GetMap()->LoadGridsInRange(*mari, S::BottomReach);
        std::list<Creature*> found;
        mari->GetCreatureListWithEntryInGrid(found, L::NPC_HYDROLANCE_TRIGGER, S::BottomReach);
        S::Volleys v;
        v.mari = S::Point{ mari->GetPositionX(), mari->GetPositionY(), mari->GetPositionZ() };
        v.reach = P::MariReach;
        v.facings = { P::HydroFacing(uint32(P::HydroPhase::Bottom)), P::HydroFacing(uint32(P::HydroPhase::Left)),
                      P::HydroFacing(uint32(P::HydroPhase::Right)) };
        v.sideSpots.assign(S::SideSpots.begin(), S::SideSpots.end());
        for (Creature* trigger : found)
            v.triggers.push_back(S::Point{ trigger->GetPositionX(), trigger->GetPositionY(), trigger->GetPositionZ() });
        uint32 const triggers = uint32(v.triggers.size());
        if (triggers < StandTriggers)
        {
            facts["stand_triggers"] = triggers;
            Fail("stand_triggers_short");
            return;
        }
        std::optional<S::Stand> const stand =
            S::MariStand(v, mari->GetOrientation(), [this, mari](S::Point flat) { return Landing(mari, flat); });
        if (!stand)
        {
            facts["stand_triggers"] = triggers;
            Fail("no_clear_stand");
            return;
        }
        if (!Place(player, stand->at, mari->GetAngle(stand->at.x, stand->at.y) + Pi))
        {
            Fail("stand_teleport_refused");
            return;
        }
        standSent = stand;
        standTriggers = triggers;
    }

    // Mari's stand reached: its facts, only now. stand_z is the landing's floor and stand_dz its height over her,
    // diagnostic only (a fountain under the winner would show there).
    void StandArrived(Creature* mari)
    {
        facts["stand_triggers"] = standTriggers;
        facts["stand_offset"] = standSent->offsetDegrees;
        facts["stand_distance"] = standSent->distance;
        facts["stand_clear"] = standSent->clear;
        facts["stand_z"] = standSent->at.z;
        facts["stand_dz"] = standSent->at.z - mari->GetPositionZ();
        standSent.reset();
    }

    // A player's Unit::NearTeleportTo (Unit.cpp:15841-15845 in 020e207d, every flag at its default; tjs_stim.py pins
    // the span) with its answer kept: TeleportTo's, whether the teleport was accepted (#716 review r1 M5).
    static bool NearTo(Player* player, float x, float y, float z, float orientation)
    {
        player->DisableSpline();
        return player->TeleportTo(player->GetMapId(), x, y, z, orientation,
            TELE_TO_NOT_LEAVE_COMBAT | TELE_TO_NOT_LEAVE_TRANSPORT | TELE_TO_NOT_UNSUMMON_PET);
    }

    // A placement sent, to be read by Arrival; false when its teleport was refused.
    bool Place(Player* player, S::Point at, float orientation)
    {
        if (!NearTo(player, at.x, at.y, at.z, orientation))
            return false;
        sentTo = at;
        sentMs = elapsed;
        return true;
    }

    // The placement sent last, read from a later tick: a near teleport is done when it is acknowledged (DojoHuman's
    // ticks). Arrived (or none pending), still Waiting, or NotReached by ArriveWaitMs.
    S::Arrival Arrival(Player* player)
    {
        if (!sentTo)
            return S::Arrival::Arrived;
        S::Arrival const arrival = S::ArrivalOf(*sentTo,
            S::Point{ player->GetPositionX(), player->GetPositionY(), player->GetPositionZ() }, sentMs, elapsed);
        if (arrival != S::Arrival::Waiting)
            sentTo.reset();
        return arrival;
    }

    // A stand candidate's landing: the floor under it, searched from 5 yd above her, in her line of sight; else none.
    std::optional<S::Point> Landing(Creature* mari, S::Point flat)
    {
        float const z = mari->GetMap()->GetHeight(mari->GetPhaseMask(), flat.x, flat.y, flat.z + 5.0f, true, 15.0f);
        if (z <= INVALID_HEIGHT + 1.0f || !mari->IsWithinLOS(flat.x, flat.y, z + 2.0f))
            return std::nullopt;
        return S::Point{ flat.x, flat.y, z };
    }

    // stim-fix B: the fixture inside the core's melee range of a foe that cannot move, from the next angle round it at
    // each placement (DojoTjsStim.h's MeleeNear and MeleeAngle), both combat reaches read live (#716 review r1 M7). A
    // refused teleport fails at once; one sent is read by Swing once it arrives.
    void Melee(Player* player, Unit* foe)
    {
        float x, y, z;
        foe->GetNearPoint(player, x, y, z, 0.0f, S::MeleeNear(player->GetCombatReach(), foe->GetCombatReach()),
            S::MeleeAngle(foe->GetOrientation(), placements++));
        if (!Place(player, S::Point{ x, y, z }, foe->GetAngle(x, y) + Pi))
            Fail("melee_teleport_refused");
    }

    // Standing beside the boss pulls it; one nobody answered is forced after ForceAfterMs (at once with `now`).
    bool Pulled(Player* player, Creature* boss, uint32 bossId, bool now = false)
    {
        InstanceScript* script = ScriptOf(boss->GetMap());
        bool const engaged = boss->IsEngaged() || (script && script->GetBossState(bossId) == IN_PROGRESS);
        if (!engaged && !forced && (now || phaseMs >= ForceAfterMs))
        {
            forced = true;
            facts["forced_pull"] = true;
            if (boss->IsAIEnabled)
                boss->AI()->AttackStart(player);
        }
        return engaged;
    }

    // S1, S2 and S3's Liu, and the way to the Sha: the courtyard's creatures killed one a tick until the instance's
    // saved count reads the case's (9 for the prep, else the 17 that bring Liu). The restart's 8 after its saved 9.
    void Courtyard(Player* player, Map* map)
    {
        InstanceScript* script = ScriptOf(map);
        if (!script) { Fail("tjs_script_missing"); return; }
        player->SetFullHealth();
        uint32 const target = start.kind == S::Kind::RestartPrep ? S::CourtyardPrepKills : S::CourtyardKills;
        uint32 const kills = script->GetData(L::DATA_COURTYARD_KILLS);
        if (kills < target)
        {
            for (SpawnRef const& spawn : Table().courtyard)
                if (Creature* c = Loaded(map, spawn); c && c->IsAlive())
                {
                    Unit::Kill(player, c);
                    if (script->GetData(L::DATA_COURTYARD_KILLS) >= target)
                        lastKillMs = elapsed;
                    return;
                }
            facts["courtyard_kills"] = kills;
            // The restart found a count other than nine and cannot reach the 17th kill: S2's reading failing (G8 S2,
            // and Liu never came for C2), so the line goes out with Liu's whole wait (#706 review r2 N1).
            if (start.kind == S::Kind::Restart && S::CountLost(killsSaved))
            {
                Note("courtyard_short");
                Line(T::FormatRestartStim(killsSaved, twinOpen, exitsOpen, uint32(S::LiuWaitMs)));
                Phase("cleanup");
                return;
            }
            Fail("courtyard_short");
            return;
        }
        facts["courtyard_kills"] = kills;
        if (start.kind == S::Kind::RestartPrep)
        {
            if (std::string_view why = S::PrepFailure(kills); !why.empty()) { Fail(why); return; }
            Phase("prep_done");
            return;
        }
        Phase("liu_wait");
    }

    // Liu summoned by the 17th kill. The restart's reading: her summon within 10 s of it, or the whole wait (long).
    void LiuWait(Player* player, Map* map)
    {
        player->SetFullHealth();
        Creature* liu = ByGuid(map, L::DATA_LIU);
        if (liu && liu->IsAlive() && !summonedMs)
            summonedMs = elapsed;
        if (start.kind == S::Kind::Restart)
        {
            if (!summonedMs && elapsed - lastKillMs < S::LiuWaitMs)
                return;
            Line(T::FormatRestartStim(killsSaved, twinOpen, exitsOpen, S::LiuMs(lastKillMs, summonedMs, elapsed)));
            Phase("cleanup");
            return;
        }
        if (!summonedMs)
        {
            if (phaseMs >= SummonWaitMs)
                Fail("liu_not_summoned");
            return;
        }
        Phase("liu_pull");
    }

    // S1's Liu lost. Before the reading that is no data, a named failure; after it, it is the new attempt failing, so
    // the wipe line goes out with phase2_again=0 and the code as a note (#706 review r1 I4).
    void LiuLost(std::string_view why)
    {
        if (!wiped)
        {
            Fail(why);
            return;
        }
        Note(std::string(why));
        Line(T::FormatWipeStim(true, summonsLeft, S::LiuBackMs(wipedMs, backMs, elapsed), false));
        Phase("cleanup");
    }

    void LiuPull(Player* player, Map* map)
    {
        Creature* liu = ByGuid(map, L::DATA_LIU);
        if (!liu || !liu->IsAlive()) { LiuLost("liu_missing"); return; }
        if (First()) { Beside(player, liu); return; }
        player->SetFullHealth();
        if (!Pulled(player, liu, L::DATA_LIU))
        {
            if (phaseMs >= EngageWaitMs)
                LiuLost("liu_no_pull");
            return;
        }
        facts[wiped ? "pull_again_ms" : "pull_ms"] = phaseMs;
        Phase(wiped ? "liu_phase2" : "liu_phase3");
    }

    // Her phase 3 by her own thresholds: her health just above 30% and one blow, which takes her through 70% and 30%
    // in her DamageTaken; Yu'lon comes 0.5 s later.
    void LiuPhase3(Player* player, Map* map)
    {
        Creature* liu = ByGuid(map, L::DATA_LIU);
        if (!liu || !liu->IsAlive()) { Fail("liu_missing"); return; }
        player->SetFullHealth();
        if (First())
        {
            liu->SetHealth(liu->CountPctFromMaxHealth(30) + 1);
            Unit::DealDamage(player, liu, 2);
            return;
        }
        Creature* yulon = ByGuid(map, L::DATA_YU_LON_GUID);
        if (!yulon || !yulon->IsAlive())
        {
            if (phaseMs < SummonWaitMs)
                return;
            if (start.kind == S::Kind::Wipe)
                Fail(S::WipeFailure(false));
            else if (start.kind == S::Kind::QuickKill)
                Fail(S::MomentFailure(Boss::Liu));
            else
                Fail("yulon_not_summoned");
            return;
        }
        facts["phase3_ms"] = phaseMs;
        std::string const next(S::AfterLiuPhase3(start.kind, start.boss));
        if (next == "kill")
            clock.Engaged(elapsed);
        Phase(next);
    }

    // What S1's reset must clear away, and her own state, read whole each time (A23: both of her flags).
    uint32 LiuSummons(Creature* liu)
    {
        return liu ? Living(liu, L::NPC_YU_LON) + Living(liu, L::NPC_JADE_FIRE) + Living(liu, DragonWave) : 0;
    }

    S::LiuHome LiuAt(Creature* liu, Map* map)
    {
        S::LiuHome at;
        if (!liu)
            return at;
        InstanceScript* script = ScriptOf(map);
        at.alive = liu->IsAlive();
        at.evading = liu->IsInEvadeMode();
        at.notSelectable = liu->HasUnitFlag(UNIT_FLAG_NOT_SELECTABLE);
        at.nonAttackable = liu->HasUnitFlag(UNIT_FLAG_NON_ATTACKABLE);
        at.homeYards = liu->GetExactDist(liu->GetHomePosition());
        at.notStarted = script && script->GetBossState(L::DATA_LIU) == NOT_STARTED;
        return at;
    }

    // S1's 90 s are over without her back, in her fight or out of it: the reading, the whole wait long.
    void NeverBack(Map* map, uint32 summons, bool home)
    {
        LiuFacts(map);
        facts["liu_home_at_end"] = home;
        Line(T::FormatWipeStim(true, summons, S::LiuBackMs(wipedMs, std::nullopt, elapsed), false));
        Phase("cleanup");
    }

    // S1: the fixture killed in her phase 3, the same death IsWipe reads; her fight ends with nobody alive. One that
    // never does is waited for as long as her return is.
    void Wipe(Player* player, Map* map)
    {
        Creature* liu = ByGuid(map, L::DATA_LIU);
        if (First())
        {
            Unit::Kill(liu ? static_cast<Unit*>(liu) : static_cast<Unit*>(player), player);
            wipedMs = elapsed;  // S1's clock starts at the death, not at the evade it causes
            return;
        }
        InstanceScript* script = ScriptOf(map);
        bool const out = script && script->GetBossState(L::DATA_LIU) != IN_PROGRESS;
        if (!out)
        {
            if (S::LiuBackWaitOver(wipedMs, elapsed))
                NeverBack(map, LiuSummons(liu), false);
            return;
        }
        wiped = true;
        facts["wipe_out_ms"] = phaseMs;
        Phase("liu_back");
    }

    // S1's reading, up to 90 s: Yu'lon, the Jade Fire and the waves gone, and Liu home, attackable and NOT_STARTED.
    // The fixture, dead by her side, is moved away before it stands up, so its return pulls nothing.
    void LiuBack(Player* player, Map* map)
    {
        Creature* liu = ByGuid(map, L::DATA_LIU);
        AreaTriggerTeleport const* entrance = sObjectMgr->GetAreaTriggerTeleport(S::EntranceTrigger);
        if (First())
        {
            if (entrance)
                player->NearTeleportTo(entrance->target_X, entrance->target_Y, entrance->target_Z,
                    entrance->target_Orientation);
            return;
        }
        if (!player->IsAlive())
        {
            player->ResurrectPlayer(1.0f);
            player->SpawnCorpseBones();
        }
        player->SetFullHealth();
        uint32 const summons = LiuSummons(liu);
        bool const home = S::LiuIsBack(LiuAt(liu, map));
        if (home && summons == 0)
        {
            backMs = elapsed;
            summonsLeft = summons;
            facts["back_ms"] = S::LiuBackMs(wipedMs, backMs, elapsed);
            Phase("liu_pull");
            return;
        }
        if (S::LiuBackWaitOver(wipedMs, elapsed))
            NeverBack(map, summons, home);
    }

    // S1's new attempt: her health just above 70% and one blow; phase 2 is her Jade Essence.
    void LiuPhase2(Player* player, Map* map)
    {
        Creature* liu = ByGuid(map, L::DATA_LIU);
        if (!liu || !liu->IsAlive()) { LiuLost("liu_missing"); return; }
        player->SetFullHealth();
        if (First())
        {
            liu->SetHealth(liu->CountPctFromMaxHealth(70) + 1);
            Unit::DealDamage(player, liu, 2);
            return;
        }
        bool const phase2 = liu->HasAura(L::SPELL_JADE_ESSENCE);
        if (!phase2 && phaseMs < SettleMs)
            return;
        facts["phase2_ms"] = phaseMs;
        Line(T::FormatWipeStim(true, summonsLeft, S::LiuBackMs(wipedMs, backMs, elapsed), phase2));
        Phase("cleanup");
    }

    // The way to the Sha: Yu'lon's lethal hit, her beaten blow, then Liu killed by the breath (her DONE).
    void LiuBeaten(Player* player, Map* map)
    {
        player->SetFullHealth();
        if (First())
        {
            Creature* yulon = ByGuid(map, L::DATA_YU_LON_GUID);
            if (!yulon || !yulon->IsAlive()) { Fail("yulon_missing"); return; }
            Unit::DealDamage(player, yulon, yulon->GetHealth());
            return;
        }
        InstanceScript* script = ScriptOf(map);
        if (script && script->GetBossState(L::DATA_LIU) == DONE)
        {
            facts["liu_done_ms"] = phaseMs;
            Phase("free_sha");
            return;
        }
        if (phaseMs >= LiuDoneMs)
        {
            LiuFacts(map);
            Fail("liu_not_done");
        }
    }

    // stim-fix D: what holds Liu in a fight that never ends, for the next run to name: her boss state, combat,
    // engagement, evade, react state and root, each combat reference by the other unit's entry (0 for a player), her
    // threat list's size, and Yu'lon's combat. Ids and counts only.
    void LiuFacts(Map* map)
    {
        json state = json::object();
        InstanceScript* script = ScriptOf(map);
        state["boss_state"] = script ? int(script->GetBossState(L::DATA_LIU)) : -1;
        auto const refs = [](Unit* unit)
        {
            json out = json::array();
            for (auto const& pve : unit->GetCombatManager().GetPvECombatRefs())
                if (Unit* other = pve.second->GetOther(unit))
                    out.push_back(other->IsPlayer() ? 0u : other->GetEntry());
            for (auto const& pvp : unit->GetCombatManager().GetPvPCombatRefs())
                if (Unit* other = pvp.second->GetOther(unit))
                    out.push_back(other->IsPlayer() ? 0u : other->GetEntry());
            return out;
        };
        if (Creature* liu = ByGuid(map, L::DATA_LIU))
        {
            state["alive"] = liu->IsAlive();
            state["in_combat"] = liu->IsInCombat();
            state["engaged"] = liu->IsEngaged();
            state["evading"] = liu->IsInEvadeMode();
            state["react"] = int(liu->GetReactState());
            state["rooted"] = liu->HasUnitState(UNIT_STATE_ROOT);
            state["combat_refs"] = refs(liu);
            state["threat"] = uint32(liu->GetThreatMgr().GetThreatListSize());
        }
        if (Creature* yulon = ByGuid(map, L::DATA_YU_LON_GUID))
            state["yulon"] = { { "alive", yulon->IsAlive() }, { "in_combat", yulon->IsInCombat() },
                               { "combat_refs", refs(yulon) } };
        facts["liu_state"] = state;
    }

    // Liu's death frees the Sha and sends her Minions of Doubt toward his door: they die before any pull.
    void FreeSha(Player* player, Map* map)
    {
        player->SetFullHealth();
        Creature* sha = Loaded(map, Table().sha.front());
        if (!sha || !sha->IsAlive()) { Fail("sha_missing"); return; }
        for (Creature* minion : LivingList(sha, L::NPC_MINION_OF_DOUBT))
            Unit::Kill(player, minion);
        bool const free = !sha->HasUnitFlag(UNIT_FLAG_NON_ATTACKABLE) && !sha->HasUnitFlag(UNIT_FLAG_NOT_SELECTABLE);
        if (!free || phaseMs < SettleMs)
        {
            if (phaseMs >= FreeShaMs)
                Fail("sha_not_freed");
            return;
        }
        Phase(start.kind == S::Kind::Figments ? "sha_room" : "sha_pull");
    }

    // S5: the fixture into the Sha's room, out of his aggro, so the party joins it there: his door shuts at the pull,
    // and a member left outside draws him past his leash (A25).
    void ShaRoom(Player* player, Map* map)
    {
        player->SetFullHealth();
        if (First())
        {
            Creature* sha = Loaded(map, Table().sha.front());
            if (!sha || !sha->IsAlive()) { Fail("sha_missing"); return; }
            if (!Place(player, S::ShaRoomSpot, sha->GetAngle(S::ShaRoomSpot.x, S::ShaRoomSpot.y) + Pi))
                Fail("sha_room_teleport_refused");
            return;
        }
        S::Arrival const arrival = Arrival(player);
        if (arrival == S::Arrival::Waiting)
            return;
        if (arrival == S::Arrival::NotReached) { Fail("sha_room_not_reached"); return; }
        Phase("party");
    }

    void ShaPull(Player* player, Map* map)
    {
        Creature* sha = Loaded(map, Table().sha.front());
        if (!sha || !sha->IsAlive()) { Fail("sha_missing"); return; }
        if (First()) { Beside(player, sha); return; }
        KeepWhole(player);
        if (!Pulled(player, sha, L::DATA_SHA_OF_DOUBT))
        {
            if (phaseMs >= EngageWaitMs)
                Fail("sha_no_pull");
            return;
        }
        facts["sha_pull_ms"] = phaseMs;
        Phase(start.kind == S::Kind::Figments ? "room_check" : "bounds");
    }

    // S5 starts only with all five in his room and its door shut behind them (PM 2026-12-24), at once when they are and
    // within SettleMs of the pull, well before his first Bounds; else it names who is outside. The touches of those
    // seconds count.
    void RoomCheck(Player* player, Map* map)
    {
        KeepWhole(player);
        ReadTouches();
        Creature* sha = Loaded(map, Table().sha.front());
        if (!sha || !sha->IsAlive()) { Fail("sha_missing"); return; }
        ObjectRef const& ref = Table().shaDoor.front();
        S::Point const door{ ref.second->posX, ref.second->posY, ref.second->posZ };
        Position const& at = sha->GetHomePosition();
        S::Point const home{ at.GetPositionX(), at.GetPositionY(), at.GetPositionZ() };
        json outside = json::array();
        if (!S::InsideRoom(PointOf(player), door, home))
            outside.push_back(player->GetGUID().GetCounter());
        for (std::size_t i = 0; i < party.size(); ++i)
            if (Player* bot = Member(i); !bot || bot->GetMap() != map || !S::InsideRoom(PointOf(bot), door, home))
                outside.push_back(party[i].GetCounter());
        GameObject* object = Door(map, ref);
        std::string_view const why = S::RoomFailure(uint32(outside.size()), object && !Open(object));
        if (!why.empty() && phaseMs < SettleMs)
            return;
        facts["outside_room"] = outside;
        facts["sha_past_leash"] = sha->GetExactDist(sha->GetHomePosition()) > S::ShaLeashYards;
        if (!why.empty()) { Fail(why); return; }
        facts["room_ms"] = phaseMs;
        Phase("figments");
    }

    void ReadTouches()
    {
        for (Heard const& e : fresh)
        {
            if (e.seen == Seen::AuraApply && e.spell == TouchOfNothingness)
                touch.Application(e.value);
            else if (e.seen == Seen::SpellDamage && e.spell == Nothingness)
                touch.Sample(e.value);
        }
    }

    // The fixture, and in S5 each living member, whole each tick: the readings are about who holds what, never about
    // a death the Sha's damage could cause.
    void KeepWhole(Player* player)
    {
        player->SetFullHealth();
        for (std::size_t i = 0; i < party.size(); ++i)
            if (Player* bot = Member(i); bot && bot->IsAlive() && bot->GetGUID() != killedGuid)
                bot->SetFullHealth();
        if (!party.empty())
            Note("party_kept_whole");
    }

    bool BoundsSeen(Creature* sha)
    {
        bool seen = false;
        for (Heard const& e : fresh)
            if (e.seen == Seen::AuraApply && e.spell == BoundsOfReality && e.unit == sha->GetGUID())
                seen = true;
        return seen;
    }

    // S3's Sha and S7 (b): his first Bounds of Reality.
    void Bounds(Player* player, Map* map)
    {
        KeepWhole(player);
        Creature* sha = Loaded(map, Table().sha.front());
        if (!sha || !sha->IsAlive()) { Fail("sha_missing"); return; }
        if (!BoundsSeen(sha) && !sha->HasAura(BoundsOfReality))
        {
            if (phaseMs < BoundsWaitMs)
                return;
            if (start.kind == S::Kind::QuickKill)
                Fail(S::MomentFailure(Boss::Sha));
            else
                Fail(S::S7Failure(S::S7Part::B, false, false));
            return;
        }
        firstBoundsMs = elapsed;
        facts["bounds_ms"] = phaseMs;
        if (start.kind == S::Kind::QuickKill)
        {
            clock.Engaged(elapsed);
            Phase("kill");
            return;
        }
        Phase("doubt");
    }

    // S7 (b): the fixture never touches its figment; Release Doubt's heals on the Sha are counted to 45 s after the
    // Bounds, and its figment's death after the first.
    void Doubt(Player* player, Map* map)
    {
        if (!player->IsAlive()) { Fail("fixture_died"); return; }
        KeepWhole(player);
        player->AttackStop();
        Creature* sha = Loaded(map, Table().sha.front());
        if (!figmentGuid && sha)
            for (Creature* figment : LivingList(sha, L::NPC_FIGMENT_OF_DOUBT))
                if (TempSummon* summon = figment->ToTempSummon();
                    summon && summon->GetSummonerGUID() == player->GetGUID())
                    figmentGuid = figment->GetGUID();
        if (!figmentGuid)
        {
            if (phaseMs >= SettleMs)
                Fail(S::S7Failure(S::S7Part::B, true, true));
            return;
        }
        for (Heard const& e : fresh)
            if (e.seen == Seen::Heal && e.spell == ReleaseDoubt)
            {
                ++heals;
                if (!healMs)
                {
                    healMs = elapsed;
                    facts["heal_from_figment"] = e.other == figmentGuid;
                }
            }
        if (healMs && !figmentDeadMs)
        {
            Creature* figment = map->GetCreature(figmentGuid);
            if (!figment || !figment->IsAlive())
                figmentDeadMs = elapsed - *healMs;
        }
        if (elapsed - *firstBoundsMs < S::ReleaseWatchMs)
            return;
        facts["figment_died"] = figmentDeadMs.has_value();
        uint32 const deadMs = figmentDeadMs ? uint32(*figmentDeadMs) : healMs ? uint32(elapsed - *healMs) : 0;
        Line(T::FormatS7bStim(heals, deadMs));
        Phase("cleanup");
    }

    bool IsMember(ObjectGuid guid, Player* player) const
    {
        return guid == player->GetGUID() || std::find(party.begin(), party.end(), guid) != party.end();
    }

    std::vector<Creature*> PartyFigments(Player* player, Creature* sha)
    {
        std::vector<Creature*> own;
        for (Creature* figment : LivingList(sha, L::NPC_FIGMENT_OF_DOUBT))
            if (TempSummon* summon = figment->ToTempSummon(); summon && IsMember(summon->GetSummonerGUID(), player))
                own.push_back(figment);
        return own;
    }

    // S5's first Bounds (A30): its figments, kept from the party's blows, die but for one; it has to hold; the last one
    // dies, and he has to come back and fight a member. His script ends it within that kill, so his return is read
    // right after it: a tick later, a slow tick would count against him. What is read against him is written before a
    // death ends S5. Figments killed by another hand leave nothing to read of this Bounds, and S5 goes on to the second.
    void FirstBounds(Player* player, Creature* sha)
    {
        std::vector<Creature*> const own = PartyFigments(player, sha);
        for (Creature* figment : own)
            figment->SetFullHealth();
        S::BoundsSeen seen;
        seen.auraUp = sha->HasAura(BoundsOfReality);
        seen.figmentsAlive = uint32(own.size());
        seen.figmentsMade = figments.Made();
        seen.lost = !player->IsAlive();
        for (std::size_t i = 0; i < party.size(); ++i)
        {
            Player* bot = Member(i);
            seen.lost |= !bot || !bot->IsAlive();
        }
        for (Heard const& e : fresh)
        {
            if (e.unit != sha->GetGUID())
                continue;
            seen.evaded |= e.seen == Seen::Evade;
            seen.expired |= e.seen == Seen::AuraExpire && e.spell == BoundsOfReality;
            seen.fought |= e.seen == Seen::Blow && IsMember(e.other, player);
        }
        switch (boundsEnd.Next(elapsed, seen))
        {
            case S::BoundsEnd::Step::KillAllButOne:
                for (std::size_t i = 1; i < own.size(); ++i)
                    Unit::Kill(player, own[i]);
                break;
            case S::BoundsEnd::Step::KillLast:
            {
                for (Creature* figment : own)
                    Unit::Kill(player, figment);
                S::BoundsSeen after;
                after.auraUp = sha->HasAura(BoundsOfReality);
                after.figmentsMade = figments.Made();
                boundsEnd.Next(elapsed, after);
                break;
            }
            case S::BoundsEnd::Step::None:
                break;
        }
        if (boundsEnd.Settled())
            Line(T::FormatBoundsStim(figments.Living(), figments.Made(), boundsEnd.Held(), boundsEnd.BackMs(),
                boundsEnd.FightsMs(), S::ReasonName(boundsEnd.Reason())));
        else if (!player->IsAlive())
            Fail("fixture_died");
        else if (seen.lost)
            Fail("party_lost");
        else if (boundsEnd.Gone())
            facts["first_bounds"] = "figments_gone";
    }

    // S5: the party at the Sha. 55 s after his first Bounds one bot is killed; at the second, the living members and
    // the figments made for it; Touch of Nothingness's holders at each application and each pulse, from the hooks.
    void Figments(Player* player, Map* map)
    {
        KeepWhole(player);
        Creature* sha = Loaded(map, Table().sha.front());
        if (!sha || !sha->IsAlive()) { Fail("sha_missing"); return; }
        // The bots fight him: kept whole, he lives to his second Bounds (as Strife does in S7 (a)).
        sha->SetFullHealth();
        Note("sha_kept_whole");
        ReadTouches();
        if (!secondBoundsMs)
            for (Heard const& e : fresh)
            {
                if (e.spell != BoundsOfReality || e.unit != sha->GetGUID())
                    continue;
                if (e.seen == Seen::Prepare)
                    figments.Cast(e.value);
                else if (e.seen == Seen::AuraApply)
                    figments.Up();
            }
        if (figments.Count() && !firstBoundsMs)
            firstBoundsMs = elapsed;
        else if (figments.Count() > 1 && !secondBoundsMs)
        {
            secondBoundsMs = elapsed;
            partyLost = !player->IsAlive();
            for (std::size_t i = 0; i < party.size(); ++i)
            {
                Player* bot = Member(i);
                if ((!bot || !bot->IsAlive()) && party[i] != killedGuid)
                    partyLost = true;
            }
        }
        for (Creature* figment : PartyFigments(player, sha))
            figments.Figment(figment->GetGUID().GetRawValue());
        if (firstBoundsMs && !boundsEnd.Settled() && !boundsEnd.Gone())
        {
            FirstBounds(player, sha);
            if (!failure.empty())
                return;
        }
        if (!firstBoundsMs)
        {
            if (phaseMs >= BoundsWaitMs)
                Fail(S::MomentFailure(Boss::Sha));
            return;
        }
        if (!killedMs && !secondBoundsMs && elapsed - *firstBoundsMs >= S::KillAfterFirstBoundsMs)
            if (Player* bot = Member(party.size() - 1); bot && bot->IsAlive())
            {
                killedGuid = bot->GetGUID();
                Unit::Kill(sha, bot);
                killedMs = elapsed;
            }
        if (!secondBoundsMs)
        {
            if (elapsed - *firstBoundsMs >= SecondBoundsMs)
                Fail(S::FigmentsFailure(false, killedMs.has_value(), false));
            return;
        }
        if (elapsed - *secondBoundsMs < FigmentsReadMs)
            return;
        bool const inTime = killedMs && *killedMs < *secondBoundsMs;
        facts["touch_applications"] = touch.Applications();
        if (std::string_view why = S::FigmentsFailure(true, inTime, partyLost); !why.empty()) { Fail(why); return; }
        Line(T::FormatFigmentsStim(figments.Living(), figments.Made(), uint32(*secondBoundsMs - *killedMs),
            touch.Applications(), touch.HoldersMax()));
        Phase("cleanup");
    }

    // The three droplets a split water leaves; the dungeon's own stay.
    void KillDroplets(Player* player, Creature* mari)
    {
        for (Creature* droplet : LivingList(mari, MariDroplet))
            if (TempSummon* summon = droplet->ToTempSummon();
                summon && summon->GetSummonerGUID().GetEntry() == L::NPC_CORRUPT_LIVING_WATER)
                Unit::Kill(player, droplet);
    }

    // S3's and the prep's Mari: her pull, each water killed as it rises, until Bubble Burst's cast starts, seen from
    // the spell hook. S3's fourth water dies by a blow, once it has landed: only a blow splits it (its DamageTaken,
    // which Unit::Kill skips) and leaves the Sha Residue pool her kill needs (A26).
    void Mari(Player* player, Map* map)
    {
        Creature* mari = Loaded(map, Table().mari.front());
        if (!mari || !mari->IsAlive()) { Fail("mari_missing"); return; }
        if (First()) { Stand(player, mari); return; }
        if (standSent)
        {
            S::Arrival const arrival = Arrival(player);
            if (arrival == S::Arrival::Waiting)
                return;
            if (arrival == S::Arrival::NotReached)
            {
                Fail("stand_not_reached");
                return;
            }
            StandArrived(mari);
        }
        // A dead fixture once her pull was seen is fixture_died, before anything else (#716 review r1 M3).
        if (mariPulled && !player->IsAlive())
        {
            Fail(S::MariLoss(true, false));
            return;
        }
        player->SetFullHealth();
        if (!Pulled(player, mari, L::DATA_WISE_MARI, true))  // she waits passive in her pool
        {
            // Once her pull was seen, losing it is the fixture's death or her wipe, named at once (stim-fix A).
            if (mariPulled || phaseMs >= EngageWaitMs)
                Fail(S::MariLoss(mariPulled, player->IsAlive()));
            return;
        }
        mariPulled = true;
        for (Heard const& e : fresh)
            if (e.seen == Seen::Death)
            {
                ++watersDead;
                facts["water_killers"].push_back(json{ { "entry", e.other.GetEntry() },
                    { "guid", e.other.GetCounter() } });
            }
        facts["waters_killed"] = watersDead;
        for (Creature* water : LivingList(mari, L::NPC_CORRUPT_LIVING_WATER))
        {
            if (start.kind == S::Kind::QuickKill && watersDead == MariWaters - 1)
            {
                if (water->movespline->Finalized())
                    Unit::DealDamage(player, water, water->GetHealth());
            }
            else
                Unit::Kill(player, water);
        }
        KillDroplets(player, mari);
        bool burst = false;
        for (Heard const& e : fresh)
            if (e.seen == Seen::Prepare && e.spell == BubbleBurst && e.unit == mari->GetGUID())
                burst = true;
        if (!burst)
        {
            if (phaseMs >= MariMs)
                Fail(start.kind == S::Kind::QuickKill ? S::MomentFailure(Boss::Mari) : "mari_not_done");
            return;
        }
        facts["burst_ms"] = phaseMs;
        if (start.kind == S::Kind::QuickKill)
        {
            clock.Engaged(elapsed);
            Phase("kill");
            return;
        }
        Phase("kneel");
    }

    // The prep's Mari: the blow that kneels her, then her DONE, which her script gives about 10 s later.
    void Kneel(Player* player, Map* map)
    {
        player->SetFullHealth();
        Creature* mari = Loaded(map, Table().mari.front());
        if (First())
        {
            if (!mari || !mari->IsAlive()) { Fail("mari_missing"); return; }
            Unit::DealDamage(player, mari, mari->GetHealth());
            return;
        }
        InstanceScript* script = ScriptOf(map);
        if (script && script->GetBossState(L::DATA_WISE_MARI) == DONE)
        {
            facts["mari_done_ms"] = phaseMs;
            Phase("story");
            return;
        }
        if (phaseMs >= KneelDoneMs)
            Fail("mari_not_done");
    }

    // The story the case needs: the suns for S3, the prep, suns2 and scroll-decay, else the trial.
    P::ForcedVariant Forced() const
    {
        if (start.kind == S::Kind::S7)
            return P::ForcedVariant::Trial;
        if (start.kind == S::Kind::LorewalkerWipe &&
            (start.lorewalkerCase == LorewalkerCase::Strife6 || start.lorewalkerCase == LorewalkerCase::PerilDead))
            return P::ForcedVariant::Trial;
        return P::ForcedVariant::Suns;
    }

    bool Decaying() const
    {
        return start.kind == S::Kind::LorewalkerWipe && start.lorewalkerCase == LorewalkerCase::ScrollDecay;
    }

    Creature* Lorewalker(Map* map) { return Loaded(map, Table().lorewalker.front()); }

    // Lorewalker's story: the forced variant set before the Scroll's death, the Scroll killed (never looted), and the
    // story IN_PROGRESS with the variant read back. S4's second pull reads the next suns pull's triggers, and
    // scroll-decay's reads the story starting again within 2 s.
    void Story(Player* player, Map* map)
    {
        InstanceScript* script = ScriptOf(map);
        Creature* scroll = Loaded(map, Table().scroll.front());
        player->SetFullHealth();
        if (First())
        {
            if (!script || !scroll || !scroll->IsAlive())
            {
                if (storyAgain)
                    StoryAgainMissing();
                else
                    Fail("scroll_missing");
                return;
            }
            script->SetData(L::DATA_LOREWALKER_FORCED_VARIANT, uint32(Forced()));
            Beside(player, scroll);
            scrollKilled = false;
            return;
        }
        if (!scrollKilled)
        {
            if (!scroll || !scroll->IsAlive()) { Fail("scroll_missing"); return; }
            Unit::Kill(player, scroll);
            scrollKilled = true;
            storyKilledMs = elapsed;
            if (!storyAgain)
            {
                scrollDiedMs = elapsed;
                lootAtDeath = !scroll->loot.empty() || scroll->loot.gold > 0;
                facts["scroll_loot_at_death"] = lootAtDeath;
            }
            return;
        }
        bool const started = script->GetBossState(L::DATA_LOREWALKER) == IN_PROGRESS;
        uint32 const told = script->GetData(L::DATA_LOREWALKER_VARIANT);
        if (!started || told != uint32(Forced()))
        {
            uint64 const since = elapsed - storyKilledMs;
            if (storyAgain && Decaying() && since > S::StoryAgainMs)
            {
                wipe.storyAgain = false;
                Line(T::FormatLorewalkerWipeStim(wipe));
                Phase("cleanup");
            }
            else if (since >= StoryStartMs)
            {
                if (storyAgain)
                    StoryDone(false);
                else if (start.kind == S::Kind::LorewalkerWipe)
                    Fail(S::LorewalkerFailure(false, false, false));
                else if (start.kind == S::Kind::S7)
                    Fail(S::S7Failure(S::S7Part::A, false, false));
                else
                    Fail("story_not_started");
            }
            return;
        }
        facts[storyAgain ? "variant_again" : "variant"] = told;
        wipe.trial = told == uint32(P::ForcedVariant::Trial);
        if (storyAgain && Decaying())
        {
            wipe.storyAgain = true;
            Line(T::FormatLorewalkerWipeStim(wipe));
            Phase("cleanup");
            return;
        }
        Creature* lorewalker = Lorewalker(map);
        if (storyAgain && !wipe.trial && lorewalker)
            wipe.sunsNext = Living(lorewalker, L::NPC_ZAO_SUN_TRIGGER);
        Phase(wipe.trial ? "foes" : "suns");
    }

    void StoryAgainMissing()
    {
        if (Decaying())
        {
            wipe.storyAgain = false;
            Line(T::FormatLorewalkerWipeStim(wipe));
            Phase("cleanup");
            return;
        }
        StoryDone(false);
    }

    // The story played to its DONE (or not): S4's line, or the prep's way on to the courtyard.
    void StoryDone(bool done)
    {
        if (start.kind == S::Kind::RestartPrep)
        {
            if (!done) { Fail("lorewalker_not_done"); return; }
            Phase("courtyard");
            return;
        }
        wipe.nextDone = done;
        Line(T::FormatLorewalkerWipeStim(wipe));
        Phase("cleanup");
    }

    bool LorewalkerDone(Map* map)
    {
        InstanceScript* script = ScriptOf(map);
        return script && script->GetBossState(L::DATA_LOREWALKER) == DONE;
    }

    // The suns' story: each sun killed once it can be fought, then each Haunting Sha it lets out, until Zao turns
    // (120000). S3 kills him within 5 s of that; the rest kill him at once for the DONE. suns2's first pull kills two
    // suns and goes to the wipe.
    void Suns(Player* player, Map* map)
    {
        player->SetFullHealth();
        Creature* lorewalker = Lorewalker(map);
        if (!lorewalker) { Fail("lorewalker_missing"); return; }
        if (LorewalkerDone(map)) { StoryDone(true); return; }
        // scroll-decay waits out the corpse in the suns' story, whose rooted suns burn only a foe already on their
        // threat list; the fixture stays by the corpse, so its cell keeps updating and the corpse decays.
        if (Decaying() && !storyAgain) { Phase("decay"); return; }
        bool const twoOnly = start.kind == S::Kind::LorewalkerWipe && !storyAgain;
        for (Creature* sun : LivingList(lorewalker, L::NPC_ZAO_SUN))
        {
            if (sun->HasUnitFlag(UNIT_FLAG_NOT_SELECTABLE) || (twoOnly && sunsKilled >= S::SunsKilled))
                continue;
            Unit::Kill(player, sun);
            ++sunsKilled;
        }
        if (twoOnly)
        {
            if (sunsKilled >= S::SunsKilled)
            {
                facts["suns_killed"] = sunsKilled;
                Phase("lore_armed");
            }
            else if (phaseMs >= StoryMs)
                Fail(S::LorewalkerFailure(true, false, false));
            return;
        }
        for (Creature* sha : LivingList(lorewalker, L::NPC_HAUNTING_SHA))
            if (!sha->HasUnitFlag(UNIT_FLAG_NOT_SELECTABLE))
                Unit::Kill(player, sha);
        Creature* zao = ByGuid(map, L::DATA_ZAO_GUID);
        if (zao && zao->IsAlive() && zao->HasAura(L::SPELL_SHA_CORRUPTION_2))
        {
            facts["zao_corrupted_ms"] = phaseMs;
            if (start.kind == S::Kind::QuickKill)
            {
                clock.Engaged(elapsed);
                Phase("kill");
                return;
            }
            Unit::Kill(player, zao);  // his death is the story's beaten blow
            StoryDone(LorewalkerDone(map));
            return;
        }
        if (phaseMs < SunsMs)
            return;
        if (start.kind == S::Kind::QuickKill)
            Fail(S::MomentFailure(Boss::Lorewalker));
        else
            StoryDone(false);
    }

    // The trial's story: Strife and Peril woken (aggressive) by Lorewalker's telling. strife6 and S7 (a) go to the
    // swings, peril-dead kills Peril; a second pull kills Strife, then Peril, and notes at which death DONE came.
    void Foes(Player* player, Map* map)
    {
        player->SetFullHealth();
        Creature* lorewalker = Lorewalker(map);
        if (!lorewalker) { Fail("lorewalker_missing"); return; }
        std::vector<Creature*> strifes = LivingList(lorewalker, L::NPC_STRIFE);
        std::vector<Creature*> perils = LivingList(lorewalker, L::NPC_PERIL);
        Creature* strife = strifes.empty() ? nullptr : strifes.front();
        Creature* peril = perils.empty() ? nullptr : perils.front();
        bool const woken = (strife && strife->HasReactState(REACT_AGGRESSIVE)) ||
            (peril && peril->HasReactState(REACT_AGGRESSIVE));
        if (storyAgain)
        {
            if (!woken && !foeDeaths)
            {
                if (phaseMs >= StoryMs)
                    StoryDone(false);
                return;
            }
            Creature* next = foeDeaths == 0 ? strife : peril;
            if (!next) { StoryDone(LorewalkerDone(map)); return; }
            Unit::Kill(player, next);
            ++foeDeaths;
            if (LorewalkerDone(map))
            {
                wipe.doneAtDeath = foeDeaths;
                StoryDone(true);
            }
            else if (foeDeaths >= 2)
                StoryDone(false);
            return;
        }
        if (!woken || !strife || !peril)
        {
            if (phaseMs < StoryMs)
                return;
            if (start.kind == S::Kind::S7)
                Fail(S::S7Failure(S::S7Part::A, false, false));
            else
                Fail(S::LorewalkerFailure(true, false, false));
            return;
        }
        strifeGuid = strife->GetGUID();
        facts["woken_ms"] = phaseMs;
        if (start.kind == S::Kind::S7 || start.lorewalkerCase == LorewalkerCase::Strife6)
        {
            Phase("strife");
            return;
        }
        Unit::Kill(player, peril);  // peril-dead
        facts["peril_dead"] = true;
        Phase("lore_armed");
    }

    static bool InFight(Creature const* foe)
    {
        return foe->IsAlive() && foe->IsEngaged() && !foe->IsInEvadeMode();
    }

    // Whether Intensity has ever been on Strife, by its own aura or a stack, and whether he is still in his fight.
    void WatchIntensity(Creature const* strife)
    {
        intensity.Sample(maxStack > 0 || strife->HasAura(IntensityProc) || strife->HasAura(IntensityStack),
            InFight(strife));
    }

    void WriteS7a(uint32 stack10, uint32 ultimate, uint32 after)
    {
        Line(T::FormatS7aStim(stack10, ultimate, after, casts, ultimateAura, intensityOn, intensity.blows,
            intensity.SinceFirstMs(elapsed)));
        Phase("cleanup");
    }

    // strife6 and S7 (a): the fixture's own melee on Strife, one swing a second (AttackerStateUpdate), so Intensity's
    // proc sees a player's blow. Strife is kept whole: no swing may end the trial. The stacks and Ultimate Power come
    // from the hooks, since the tenth stack becomes Ultimate Power within the proc that adds it.
    void Swing(Player* player, Map* map)
    {
        Creature* strife = map->GetCreature(strifeGuid);
        if (!strife || !strife->IsAlive()) { Fail("strife_missing"); return; }
        player->SetFullHealth();
        strife->SetFullHealth();
        if (First())
        {
            pullMs = lastRiseMs = elapsed;
            placements = 0;
            Melee(player, strife);
            return;
        }
        // Whether Intensity itself is on him, so a stall names its cause (PM 2026-12-24). Before a blow of this update
        // could pull him back into a fight he left.
        WatchIntensity(strife);
        if (!intensityOn && S::IntensityDue(intensity.firstMs, elapsed))
        {
            intensityOn = strife->HasAura(IntensityProc);
            facts["intensity_on"] = *intensityOn;
        }
        if (sentTo)
        {
            S::Arrival const arrival = Arrival(player);
            if (arrival == S::Arrival::Waiting)
                return;
            if (arrival == S::Arrival::NotReached)  // it costs its placement (#716 review r1 M5)
            {
                if (std::string_view const why = S::MeleeFailure(placements, false); !why.empty())
                {
                    Fail(why);
                    return;
                }
                Melee(player, strife);
                return;
            }
            // In place: StacksStalled counts from here while no stack has risen, never through the wait.
            if (maxStack == 0)
                lastRiseMs = elapsed;
        }
        if (!player->IsWithinMeleeRange(strife))
        {
            if (std::string_view const why = S::MeleeFailure(placements, true); !why.empty())
            {
                Fail(why);
                return;
            }
            Melee(player, strife);
            return;
        }
        if (elapsed - lastSwingMs >= SwingMs)
        {
            player->SetFacingToObject(strife);
            uint32 const before = strife->GetHealth();
            player->AttackerStateUpdate(strife);
            intensity.Blow(strife->GetHealth() < before, InFight(strife), elapsed);
            lastSwingMs = elapsed;
            facts["swings"] = facts.value("swings", 0u) + 1;
        }
        Aura const* held = strife->GetAura(IntensityStack);
        uint32 const now = held ? held->GetStackAmount() : 0;
        for (Heard const& e : fresh)
        {
            if (e.unit != strifeGuid)
                continue;
            if (e.seen == Seen::AuraApply && e.spell == IntensityStack)
            {
                if (e.value > maxStack)
                {
                    maxStack = e.value;
                    lastRiseMs = elapsed;
                }
                if (e.value >= S::IntensityCap && !stack10Ms)
                    stack10Ms = elapsed;
            }
            else if (e.seen == Seen::AuraApply && e.spell == UltimatePower)
                ultimateAura = true;
            else if (e.seen == Seen::Cast && e.spell == UltimatePower)
            {
                ++casts;
                if (!castMs)
                {
                    castMs = elapsed;
                    intensityAfter = e.value;
                }
            }
        }
        if (now > maxStack)
        {
            maxStack = now;
            lastRiseMs = elapsed;
        }
        facts["max_stack"] = maxStack;
        if (start.kind == S::Kind::LorewalkerWipe)
        {
            if (maxStack >= S::StrifeStacks) { Phase("lore_armed"); return; }
            if (S::StacksStalled(lastRiseMs, elapsed))
                Fail(S::LorewalkerFailure(true, false, false));
            return;
        }
        if (!stack10Ms)
        {
            // A cast short of the 10th stack is the script failing, not a reading lost (#706 review r2 N3): the 10th
            // stack read long and the cast past every bar.
            if (casts > 0)
            {
                WriteS7a(uint32(elapsed - pullMs), S::UltimateShortMs, intensityAfter);
                return;
            }
            // So is Intensity that never came to a foe hit in his fight; any other stall reads nothing.
            if (S::StacksStalled(lastRiseMs, elapsed))
            {
                WatchIntensity(strife);
                if (std::string_view const why = intensity.StallFailure(); !why.empty())
                {
                    Fail(why);
                    return;
                }
                WriteS7a(uint32(elapsed - pullMs), S::UltimateShortMs, intensityAfter);
            }
            return;
        }
        if (!castMs)
        {
            if (elapsed - *stack10Ms < S::UltimateWaitMs)
                return;
            WriteS7a(uint32(*stack10Ms - pullMs), S::UltimateMs(*stack10Ms, std::nullopt, elapsed), now);
            return;
        }
        // The casts while the first one's aura holds, to its end (#706 review r1 M7); the swings go on over that time.
        // Only a reading that can still pass waits (r2 N2): a recast or a stack left is written at once, and one cast
        // whose aura is still on at the cap is a reading cut short, no data.
        if (casts == 1 && intensityAfter == 0 && strife->HasAura(UltimatePower))
        {
            if (elapsed - *castMs >= UltimateCapMs)
                Fail("ultimate_held");
            return;
        }
        WriteS7a(uint32(*stack10Ms - pullMs), S::UltimateMs(*stack10Ms, castMs, elapsed), intensityAfter);
    }

    // The registered cases' wipe: Lorewalker's check runs each second once he meditates; then the fixture is killed.
    void LoreArmed(Player* player, Map* map)
    {
        player->SetFullHealth();
        Creature* lorewalker = Lorewalker(map);
        InstanceScript* script = ScriptOf(map);
        if (!lorewalker || !script) { Fail("lorewalker_missing"); return; }
        if (!armedMs)
        {
            if (lorewalker->HasAura(L::SPELL_MEDITATION))
                armedMs = elapsed;
            else if (phaseMs >= StoryMs)
                Fail(S::LorewalkerFailure(true, false, false));
            return;
        }
        if (elapsed - *armedMs < ArmedMs)
            return;
        if (script->GetBossState(L::DATA_LOREWALKER) != IN_PROGRESS)
        {
            Fail(S::LorewalkerFailure(true, false, false));
            return;
        }
        scrollBacksBefore = script->GetData(L::DATA_SCROLL_BACKS);
        Unit::Kill(player, player);
        wipedMs = elapsed;
        Phase("reset");
    }

    // S4's reading, up to 30 s after the wipe: the Scroll alive again and every foe, sun, trigger, Zao and Haunting Sha
    // gone, each timed from the wipe on its own clock (#706 review r1 I1), and the Scroll's returns the instance logged
    // since the wipe, with the last one's path, read once more ReturnsHoldMs after the reset held (M5), so a second
    // return is seen. Then the fixture stands up for the same story again.
    void Reset(Player* player, Map* map)
    {
        InstanceScript* script = ScriptOf(map);
        Creature* lorewalker = Lorewalker(map);
        if (!script || !lorewalker) { Fail("lorewalker_missing"); return; }
        Creature* scroll = Spawned(map, Table().scroll.front().first);
        if (scroll && scroll->IsAlive() && !backMs)
            backMs = elapsed;
        uint32 foes = 0;
        for (uint32 entry : { uint32(L::NPC_ZAO_SUN), uint32(L::NPC_ZAO_SUN_TRIGGER), uint32(L::NPC_ZAO_SUNSEEKER),
                              uint32(L::NPC_STRIFE), uint32(L::NPC_PERIL), uint32(L::NPC_HAUNTING_SHA) })
            foes += Living(lorewalker, entry);
        if (foes == 0 && !foesGoneMs)
            foesGoneMs = elapsed;
        uint32 const backs = script->GetData(L::DATA_SCROLL_BACKS) - scrollBacksBefore;
        if (backMs && foes == 0 && backs >= 1 && !settledMs)
            settledMs = elapsed;
        bool const held = settledMs && elapsed - *settledMs >= ReturnsHoldMs;
        if (!held && elapsed - wipedMs < S::ResetWaitMs)
            return;
        wipe.scrollBackMs = S::ResetReadMs(wipedMs, backMs, elapsed);
        wipe.foesGoneMs = S::ResetReadMs(wipedMs, foesGoneMs, elapsed);
        wipe.scrollBacks = backs;
        wipe.foesLeft = foes;
        switch (script->GetData(L::DATA_SCROLL_BACK_PATH))
        {
            case uint32(P::ScrollBack::Object): wipe.scrollPath = T::ScrollPath::Object; break;
            case uint32(P::ScrollBack::SpawnId): wipe.scrollPath = T::ScrollPath::SpawnId; break;
            default: wipe.scrollPath = T::ScrollPath::None; break;
        }
        facts["lorewalker_state_after_wipe"] = uint32(script->GetBossState(L::DATA_LOREWALKER));
        if (!player->IsAlive())
        {
            player->ResurrectPlayer(1.0f);
            player->SpawnCorpseBones();
        }
        player->SetFullHealth();
        storyAgain = true;
        backMs.reset(); foesGoneMs.reset(); settledMs.reset();
        Phase("story");
    }

    // scroll-decay: the fixture waits beside the Scroll's corpse, alive and never looting it, until more than 5 min
    // 10 s after its death. The corpse's object must be gone by then (dynamic respawn's decay), so the return has to
    // take the spawn id's path; one still there ends the case with no line. Then the wipe.
    void Decay(Player* player, Map* map)
    {
        player->SetFullHealth();
        InstanceScript* script = ScriptOf(map);
        if (!script) { Fail("tjs_script_missing"); return; }
        Creature* scroll = Spawned(map, Table().scroll.front().first);
        if (scroll)
            scrollLooted = lootAtDeath && scroll->loot.isLooted();
        if (!S::DecayWaitOver(scrollDiedMs, elapsed))
            return;
        facts["scroll_object_at_wipe"] = scroll != nullptr;
        if (scroll) { Fail(S::LorewalkerFailure(true, true, true)); return; }
        if (script->GetBossState(L::DATA_LOREWALKER) != IN_PROGRESS)
        {
            Fail(S::LorewalkerFailure(true, false, false));
            return;
        }
        wipe.scrollDeadS = S::DeadSeconds(elapsed - scrollDiedMs);
        wipe.scrollLooted = scrollLooted;
        scrollBacksBefore = script->GetData(L::DATA_SCROLL_BACKS);
        Unit::Kill(player, player);
        wipedMs = elapsed;
        Phase("reset");
    }

    // S3's target: the creature whose death or beaten blow ends the moment's fight.
    Creature* KillTarget(Map* map)
    {
        switch (start.boss)
        {
            case Boss::Mari: return Loaded(map, Table().mari.front());
            case Boss::Lorewalker: return ByGuid(map, L::DATA_ZAO_GUID);
            case Boss::Liu: return ByGuid(map, L::DATA_YU_LON_GUID);
            case Boss::Sha: return Loaded(map, Table().sha.front());
        }
        return nullptr;
    }

    // Who casts the boss's PlayerAuras on the fixture: the boss (Lorewalker has none).
    Creature* AuraCaster(Map* map)
    {
        switch (start.boss)
        {
            case Boss::Mari: return Loaded(map, Table().mari.front());
            case Boss::Lorewalker: return nullptr;
            case Boss::Liu: return ByGuid(map, L::DATA_LIU);
            case Boss::Sha: return Loaded(map, Table().sha.front());
        }
        return nullptr;
    }

    // Mari's Sha Residue comes only from a pool, so before her kill the fixture steps into the nearest one a water left
    // and stands there until its aura is on it (A26). No pool, or no aura, in G9's 5 s is no data, named.
    bool InPool(Player* player)
    {
        if (start.boss != Boss::Mari)
            return true;
        if (!poolSent)
        {
            std::vector<S::Pool> const pools = ResiduePools(player);
            std::optional<std::size_t> const nearest = S::NearestPool(PointOf(player), pools);
            if (nearest)
            {
                S::Spot const& at = pools[*nearest].at;
                facts["pool_yards"] = player->GetExactDist(at.x, at.y, at.z);
                if (!Place(player, S::Point{ at.x, at.y, at.z }, player->GetOrientation()))
                    Fail("residue_pool_teleport_refused");
                poolSent = true;
                return false;
            }
        }
        S::Arrival const arrival = Arrival(player);
        if (arrival == S::Arrival::NotReached)
        {
            Fail("residue_pool_not_reached");
            return false;
        }
        bool const on = poolSent && arrival == S::Arrival::Arrived && player->HasAura(ShaResidue);
        if (std::string_view const why = S::PoolFailure(poolSent, on, phaseMs); !why.empty())
            Fail(why);
        return on;
    }

    // The kill, in a tick that first puts each of the boss's PlayerAuras on the fixture, cast by the boss, so the boss
    // gets no update in between; one only a pool gives is on it already. Mari's blow kneels her and Yu'lon's lethal
    // hit is her beaten blow; Zao and the Sha die. A kill past the 5 s window is still written, with its kill_ms (G9
    // reads nothing from it).
    void Kill(Player* player, Map* map)
    {
        Creature* target = KillTarget(map);
        if (!player->IsAlive()) { Fail("fixture_died"); return; }
        player->SetFullHealth();
        Dojo::Dungeon::KillMoment moment;
        // Alive and not evading; Yu'lon need not have the lone fixture on her threat list.
        moment.bossInFight = target && target->IsAlive() && !target->IsInEvadeMode();
        if (!moment.bossInFight) { Fail(Dojo::Dungeon::KillFailure(moment)); return; }
        if (!InPool(player) || !clock.KillDue(elapsed))
            return;
        // S3's Sha dies while his Bounds of Reality holds, the design's moment (#706 review r1 M6).
        if (start.boss == Boss::Sha && !target->HasAura(BoundsOfReality)) { Fail("bounds_gone"); return; }
        Creature* caster = AuraCaster(map);
        std::vector<uint32> const& spells = P::PlayerAuras(BossIndex(start.boss));
        for (uint32 spell : spells)
            if (caster && !OnlyFromPool(spell))
                caster->AddAura(spell, player);
        json auras = json::array();
        for (uint32 spell : spells)
        {
            bool const landed = player->HasAura(spell);
            if (!landed)
                moment.missing.push_back(spell);
            auras.push_back(json{ { "spell", spell }, { "landed", landed } });
        }
        facts["auras"] = auras;
        if (std::string_view why = Dojo::Dungeon::KillFailure(moment); !why.empty()) { Fail(why); return; }
        if (start.boss == Boss::Mari)
        {
            std::vector<S::Pool> const pools = ResiduePools(player);
            if (std::optional<std::size_t> const nearest = S::NearestPool(PointOf(player), pools))
                facts["pool_yards_at_kill"] =
                    player->GetExactDist(pools[*nearest].at.x, pools[*nearest].at.y, pools[*nearest].at.z);
        }
        if (start.boss == Boss::Mari || start.boss == Boss::Liu)
            Unit::DealDamage(player, target, target->GetHealth());
        else
            Unit::Kill(player, target);
        clock.Killed(elapsed);
        facts["kill_in_time"] = clock.InTime();
        if (!LeaveHazards(player)) { Fail("no_pool_exit"); return; }
        Phase("sample");
    }

    // Right after the kill the fixture stands in no live hazard it can leave, so the count reads what the kill left and
    // not what a hazard puts back: his own spot when it is clear of them all, else the first exit on rings about him.
    bool LeaveHazards(Player* player)
    {
        std::vector<S::Pool> const hazards = Hazards(player);
        std::vector<S::Pool> const pools = S::ExitPools(hazards);
        std::vector<S::Candidate> candidates{ Here(player) };
        std::optional<std::size_t> chosen = S::ExitSpot(candidates, pools);
        if (!chosen)
        {
            std::array<float, 3> const rings = S::ExitRings(pools);
            for (S::Candidate const& c : Candidates(player, { rings[0], rings[1], rings[2] }))
                candidates.push_back(c);
            chosen = S::ExitSpot(candidates, pools);
        }
        facts["hazards_at_kill"] = hazards.size();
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

    // One second after the kill: every aura the fixture holds but its passives, each with its caster's entry (0 for a
    // player). The judge reads the boss's PlayerAuras and any aura a temple creature cast, the DONE buffs aside.
    void Sample(Player* player, Map* map)
    {
        if (!clock.SampleDue(elapsed))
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
            facts["boss_state_after"] = uint32(script->GetBossState(BossIndex(start.boss)));
        Line(T::FormatQuickKillStim(start.boss, uint32(clock.KillMs().value_or(0)), held, casters));
        Phase("cleanup");
    }

    // S2's restart, at the first sample: the saved count and the three doors Mari's and Lorewalker's DONE open.
    void Doors(Player* player, Map* map)
    {
        InstanceScript* script = ScriptOf(map);
        if (!script) { Fail("tjs_script_missing"); return; }
        player->SetFullHealth();
        killsSaved = script->GetData(L::DATA_COURTYARD_KILLS);
        twinOpen = Open(Door(map, Table().twin.front()));
        exitsOpen = Open(Door(map, Table().scrollkeepers.front())) && Open(Door(map, Table().fountain.front()));
        facts["kills_saved"] = killsSaved;
        facts["prep_kills"] = S::CourtyardPrepKills;
        Phase("courtyard");
    }

    // S6: in Dalaran, then the PlayerbotMgr a socketed login gets.
    void NicheIn(Player* player)
    {
        AreaTrigger const* niche = sObjectMgr->GetAreaTrigger(S::EntranceTrigger);
        if (!niche) { Fail("trigger_missing"); return; }
        if (player->GetMapId() != niche->map)
        {
            if (phaseMs >= EnterMs)
                Fail("niche_timeout");
            return;
        }
        Phase("mgr");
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

    // S5 and S6: the four grouped under him, with him as their master (RandomPlayerbotMgr's way for a real player);
    // S6's fixture then stands in niche 7's trigger.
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
        if (start.kind == S::Kind::Entrance)
            if (AreaTrigger const* niche = sObjectMgr->GetAreaTrigger(S::EntranceTrigger))
                player->NearTeleportTo(niche->x, niche->y, niche->z, player->GetOrientation());
        Phase("behind");
    }

    // S6: the spot 30 yd of navmesh path from the fixture in the portal toward Dalaran's landing, the way the party
    // comes, or that path's end when it is shorter (A26). Only a real path counts, never PathGenerator's shortcut.
    std::optional<S::PathSpot> PartySpot(Player* player)
    {
        PathGenerator path(player);
        if (!path.CalculatePath(S::DalaranLanding.x, S::DalaranLanding.y, S::DalaranLanding.z, false) ||
            path.GetPathType() != PATHFIND_NORMAL)
            return std::nullopt;
        std::vector<S::Point> points;
        for (G3D::Vector3 const& p : path.GetPath())
            points.push_back(S::Point{ p.x, p.y, p.z });
        return S::AlongPath(points, BehindYards);
    }

    // The four teleported to the fixture's side (S5, in the Sha's room) or 30 yd of path behind it, outside the portal
    // (S6). In S5 the leader's bind takes them into his instance.
    void Behind(Player* player)
    {
        S::Point spot = PointOf(player);
        if (start.kind == S::Kind::Entrance)
        {
            AreaTrigger const* niche = sObjectMgr->GetAreaTrigger(S::EntranceTrigger);
            if (!niche) { Fail("trigger_missing"); return; }
            facts["fixture_in_box"] = player->IsInAreaTriggerRadius(niche);
            std::optional<S::PathSpot> const behind = PartySpot(player);
            if (!behind || InTrigger(niche, behind->at)) { Fail("no_party_spot"); return; }
            facts["party_path_yards"] = behind->walked;
            facts["party_straight_yards"] = behind->straight;
            spot = behind->at;
        }
        for (std::size_t i = 0; i < party.size(); ++i)
        {
            Player* bot = Member(i);
            if (!bot || !bot->TeleportTo(player->GetMapId(), spot.x, spot.y, spot.z, bot->GetAngle(player)))
            { Fail("party_entry_refused"); return; }
        }
        Phase("party_in");
    }

    // Everyone beside the fixture. In S5, inside its instance with the temple's strategy on (receipt mop_tjs_on).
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
            if (start.kind == S::Kind::Figments && bot->GetInstanceId() != instance)
            { Fail("party_instance_split"); return; }
        }
        if (!in)
        {
            if (phaseMs >= PartyMs)
                Fail("party_entry_timeout");
            return;
        }
        if (start.kind == S::Kind::Entrance) { Phase("fire"); return; }
        bool on = true;
        for (std::size_t i = 0; i < party.size(); ++i)
        {
            PlayerbotAI* ai = GET_PLAYERBOT_AI(Member(i));
            ai->ApplyInstanceStrategies(L::MapId, false);
            on = ai->HasStrategy("mop-tjs", BOT_STATE_COMBAT) && on;
        }
        facts["mop_tjs_on"] = on;
        Phase("sha_pull");
    }

    // S6: niche 7's trigger as a client takes it, at once, with each member's distance and box recorded first.
    void Fire(Player* player)
    {
        AreaTrigger const* niche = sObjectMgr->GetAreaTrigger(S::EntranceTrigger);
        if (!niche) { Fail("trigger_missing"); return; }
        uint32 members = 0;
        json at = json::array();
        for (std::size_t i = 0; i < party.size(); ++i)
            if (Player* bot = Member(i))
            {
                ++members;
                at.push_back(json{ { "guid", party[i].GetCounter() }, { "yards", bot->GetDistance(player) },
                    { "in_box", bot->IsInAreaTriggerRadius(niche) } });
            }
        facts["party_at_trigger"] = at;
        facts["fixture_in_box_at_trigger"] = player->IsInAreaTriggerRadius(niche);
        TakeTeleports();
        watching.store(true, std::memory_order_release);
        WorldPacket packet(CMSG_AREATRIGGER, 4);
        packet << uint32(S::EntranceTrigger);
        if (!Send(player, packet, "areatrigger_entrance"))
            return;
        bool const teleported = player->IsBeingTeleported();
        facts["fixture_teleported"] = teleported;
        if (std::string_view why = S::EntranceFailure(true, members); !why.empty()) { Fail(why); return; }
        if (!teleported)
        {
            NeverArrived();
            return;
        }
        Phase("watch");
    }

    // S6: a portal that never brought the fixture into the temple is the reading failing (G11), never no data.
    void NeverArrived()
    {
        watching.store(false, std::memory_order_release);
        facts["arrived"] = false;
        Line(T::FormatEntranceStim(false, 0.0f, 0, 0, NoExit, false));
        Phase("cleanup");
    }

    // S6: the fixture's landing in the temple, then each member's arrival in its instance and its last teleport there,
    // watched for 45 s after the fixture's.
    void Watch(Player* player)
    {
        S::Point const target = S::EntranceArrival;
        bool const landed = player->GetMapId() == L::MapId;
        if (!landed)
        {
            if (phaseMs >= EnterMs)
                NeverArrived();
            return;
        }
        if (!arrived)
        {
            arrived = true;
            instance = player->GetInstanceId();
            facts["instance"] = instance;
            arrivalPoint = PointOf(player);
            arrivalDist = S::Yards(arrivalPoint, target);
            arrivals.LeaderUp(elapsed);
        }
        for (Teleport const& t : TakeTeleports())
            if (t.map == L::MapId && std::find(party.begin(), party.end(), t.guid) != party.end())
                arrivals.Teleported(t.guid.GetRawValue(), S::Point{ t.x, t.y, t.z }, target, arrivalPoint);
        AreaTrigger const* niche = sObjectMgr->GetAreaTrigger(S::EntranceTrigger);
        for (std::size_t i = 0; i < party.size(); ++i)
        {
            Player* bot = Member(i);
            if (!bot || bot->IsBeingTeleported())
                continue;
            uint64 const guid = party[i].GetRawValue();
            if (bot->GetMapId() == L::MapId && bot->GetInstanceId() == instance)
                arrivals.Upstairs(guid, elapsed);
            else if (niche && bot->GetMapId() == niche->map && !bot->IsInAreaTriggerRadius(niche))
                arrivals.Outside(guid);
        }
        if (!arrivals.Done(elapsed))
            return;
        watching.store(false, std::memory_order_release);
        json members = json::array();
        for (S::ElevatorWatch::Fact const& fact : arrivals.Facts())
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
        bool on = true;
        for (std::size_t i = 0; i < party.size(); ++i)
            if (Player* bot = Member(i); bot && bot->GetMapId() == L::MapId)
                on = GET_PLAYERBOT_AI(bot)->HasStrategy("mop-tjs", BOT_STATE_COMBAT) && on;
        facts["mop_tjs_on"] = on;
        Phase("exit");
    }

    // S6: the fixture walks into the temple's exit, taken as a client takes it.
    void Exit(Player* player)
    {
        AreaTrigger const* way = sObjectMgr->GetAreaTrigger(S::ExitTrigger);
        if (!way || !sObjectMgr->GetAreaTriggerTeleport(S::ExitTrigger)) { Fail("trigger_missing"); return; }
        if (First())
        {
            player->NearTeleportTo(way->x, way->y, way->z, player->GetOrientation());
            return;
        }
        facts["fixture_in_exit_box"] = player->IsInAreaTriggerRadius(way);
        WorldPacket packet(CMSG_AREATRIGGER, 4);
        packet << uint32(S::ExitTrigger);
        if (!Send(player, packet, "areatrigger_exit"))
            return;
        Phase("exit_back");
    }

    // S6: back in Dalaran, at niche 7's land point.
    void ExitBack(Player* player)
    {
        AreaTrigger const* niche = sObjectMgr->GetAreaTrigger(S::EntranceTrigger);
        if (!niche) { Fail("trigger_missing"); return; }
        if (player->GetMapId() != niche->map)
        {
            if (phaseMs < EnterMs)
                return;
            facts["exit_back"] = false;
            Line(T::FormatEntranceStim(arrived, arrivalDist, arrivals.Reached(), arrivals.SlowestMs(), NoExit, false));
            Phase("cleanup");
            return;
        }
        exitDist = S::Yards(PointOf(player), S::NicheLand);
        facts["exit_back"] = true;
        Phase("refuse");
    }

    // S6: the fixture at level 79 in the trigger. Refused is the level message on its session (from the packet hook)
    // and the fixture still within 1 yd of where it stood.
    void Refused79(Player* player)
    {
        AreaTrigger const* niche = sObjectMgr->GetAreaTrigger(S::EntranceTrigger);
        if (!niche) { Fail("trigger_missing"); return; }
        if (First())
        {
            player->GiveLevel(uint8(RefusedLevel));
            player->NearTeleportTo(niche->x, niche->y, niche->z, player->GetOrientation());
            return;
        }
        if (!refuseSent)
        {
            refuseFrom = PointOf(player);
            facts["fixture_in_box_at_79"] = player->IsInAreaTriggerRadius(niche);
            TakeMessages();
            messageSession.store(player->GetSession(), std::memory_order_release);
            WorldPacket packet(CMSG_AREATRIGGER, 4);
            packet << uint32(S::EntranceTrigger);
            refuseSent = true;
            if (!Send(player, packet, "areatrigger_entrance_79"))
                return;
            return;
        }
        if (phaseMs < SettleMs)
            return;
        messageSession.store(nullptr, std::memory_order_release);
        DungeonProgressionRequirements const* need =
            sObjectMgr->GetAccessRequirement(L::MapId, DUNGEON_DIFFICULTY_NORMAL);
        uint32 const levelMin = need ? need->levelMin : 0;
        std::string const want = Acore::StringFormat(player->GetSession()->GetAcoreString(LANG_LEVEL_MINREQUIRED),
            levelMin);
        std::vector<std::string> const seen = TakeMessages();
        bool const message = std::find(seen.begin(), seen.end(), want) != seen.end();
        bool const stayed = player->GetMapId() == niche->map && S::StayedPut(refuseFrom, PointOf(player));
        facts["level_min"] = levelMin;
        facts["level_messages"] = seen.size();
        facts["level_message"] = message;
        facts["stayed_79"] = stayed;
        Line(T::FormatEntranceStim(arrived, arrivalDist, arrivals.Reached(), arrivals.SlowestMs(), exitDist,
            message && stayed));
        Phase("cleanup");
    }

    // The prep ends with him saved where he stands, alive and out of combat, bound to this instance.
    void PrepDone(Player* player)
    {
        listening.store(false, std::memory_order_release);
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

    // The party first, masterless, ungrouped and sent home before the fixture leaves (Logout logs them out); then the
    // fixture, at its own level again.
    void Cleanup()
    {
        watching.store(false, std::memory_order_release);
        listening.store(false, std::memory_order_release);
        messageSession.store(nullptr, std::memory_order_release);
        Player* player = Human();
        for (std::size_t i = 0; i < party.size(); ++i)
            if (Player* bot = Member(i))
            {
                GET_PLAYERBOT_AI(bot)->SetMaster(nullptr);
                if (bot->GetGroup() && bot->GetGroup()->GetGUID() == partyGroup)
                    bot->GetGroup()->Disband();
                // S5 kills one member and the fight may kill another; the next stimulus logs the same four in, and a
                // dead one would be refused (#706 review r1 I3).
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
        for (uint32 boss = 0; boss < T::BossCount; ++boss)
            for (uint32 spell : P::PlayerAuras(boss))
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

    // Home on map 0, then unbound from map 960 so the next stimulus enters a fresh instance.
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

    // S5 and S6: each tick, whoever of the four is online goes home to map 0, is unbound from map 960 there and logged
    // out (DojoPoison's way), a login still in flight at an abort included: done once the party's login window has
    // passed with nobody online (S::PartyLogoutState). Then, if the fixture had his mgr, him logged in again to prove
    // it went with his logout.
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
        return { { "kind", "dojo-tjs" }, { "format", 1 }, { "stimulus", S::KindName(start.kind) },
            { "token", start.token }, { "state", state }, { "failure", failure }, { "notes", notes },
            { "lines", lines }, { "facts", facts }, { "elapsed_ms", elapsed }, { "cleanup", cleanup } };
    }
};
Trial trial;

class Commands : public CommandScript
{
public:
    Commands() : CommandScript("DojoTjsCommands") { }
    ChatCommandTable GetCommands() const override
    {
        static ChatCommandTable commands{ { "start", Start, SEC_CONSOLE, Console::Yes },
            { "status", Status, SEC_CONSOLE, Console::Yes }, { "abort", Abort, SEC_CONSOLE, Console::Yes } };
        static ChatCommandTable dojo{ { "tjs", commands } };
        return { { "dojo", dojo } };
    }
    static bool Start(ChatHandler* h, Tail args)
    {
        h->SendSysMessage("dojo tjs: " + trial.Start(std::string(args)));
        return true;
    }
    static bool Status(ChatHandler* h)
    {
        h->SendSysMessage("dojo-tjs " + trial.Status().dump());
        return true;
    }
    static bool Abort(ChatHandler* h)
    {
        if (trial.active && !trial.CleaningUp())
            trial.Fail("aborted");
        h->SendSysMessage("dojo tjs: cleanup requested");
        return true;
    }
};

class Ticks : public WorldScript
{
public:
    Ticks() : WorldScript("DojoTjsStimulusTicks", { WORLDHOOK_ON_UPDATE }) { }
    void OnUpdate(uint32 diff) override { trial.Update(diff); }
};
}  // namespace

bool DojoTjsStimulusActive()
{
    return trial.active;
}

void AddSC_dojo_tjs_stimulus()
{
    new Commands();
    new Ticks();
    new TeleportWatch();
    new SpellHooks();
    new UnitHooks();
    new Packets();
}
#else
void AddSC_dojo_tjs_stimulus() { }
#endif
#else
void AddSC_dojo_tjs_stimulus() { }
#endif
