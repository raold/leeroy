// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#include "DojoBrcStimulus.h"
#if DOJO_TRAINING_BUILD
#if defined(DOJO_OFFLINE_ACCEPTANCE) && DOJO_OFFLINE_ACCEPTANCE
// The Blackrock Caverns gate's stimuli (brc-dojo-gate S1-S4), each run by the human fixture, Dojomaster, alone in a
// normal instance of map 645, driven from the world thread one tick at a time:
//   wipe          S1: Obsidius' seven wardens killed, a pull, the fixture killed, Obsidius gone and back, a pull.
//   restart-prep  S2: the wardens killed, then the fixture logged out inside, saved in that instance.
//   restart       S2: after the worldserver restarted, the fixture back in that instance, then a pull.
//   quickkill     S3: one boss killed two seconds into its pull, with each of its PlayerAuras on the fixture at the
//                 kill, the fixture then out of every creature's persistent area aura pool, and the boss's auras the
//                 fixture still has one second later.
//   puppy         S4: Lucky, one of Beauty's puppies, pulled alone from a spot no other hostile would see, a wipe, Lucky
//                 home again, a second pull, and whether Beauty joined.
// Each ends in one dojo_brc_stim line (restart-prep in none). A stimulus that cannot set its case up ends in a failure
// and no line, so the judge calls it no data (the calls are DojoBrcStim's PullFailure, ReturnFailure, KillFailure,
// HomeFailure and PuppyPullFailure). Once its test has begun, what it tests going wrong writes the failing line beside
// the failure (FailTested, by DojoBrcStim's FailureWritesLine): the gate fails, rather than reading nothing. Every
// stimulus but restart-prep then sends the fixture home to map 0 and unbinds it from map 645, so the next one enters a
// fresh instance (the dojo raises AccountInstancesPerHour for this).
#include "DojoBrc.h"
#include "DojoBrcStim.h"
#include "DojoFixtureWatch.h"
#include "DojoHuman.h"
#include "DojoRuntime.h"
#include "BlackrockCaverns.h"
#include "LeeroyBrcPolicy.h"
#include "CellImpl.h"
#include "CharacterCache.h"
#include "Chat.h"
#include "CommandScript.h"
#include "Creature.h"
#include "DynamicObject.h"
#include "GridNotifiers.h"
#include "GridNotifiersImpl.h"
#include "InstanceMapScript.h"
#include "InstanceSaveMgr.h"
#include "InstanceScript.h"
#include "Log.h"
#include "Map.h"
#include "ObjectAccessor.h"
#include "ObjectMgr.h"
#include "PathGenerator.h"
#include "Player.h"
#include "ScriptMgr.h"
#include "SpellAuras.h"
#include "SpellInfo.h"
#include "SpellMgr.h"
#include "TypeContainerVisitor.h"
#include "WorldScript.h"
#include <nlohmann/json.hpp>
#include <algorithm>
#include <array>
#include <list>
#include <set>
#include <string>
#include <string_view>
#include <vector>

namespace
{
using nlohmann::json;
using namespace Acore::ChatCommands;
namespace S = Dojo::BrcStim;
namespace L = Leeroy::Brc;
using Dojo::Brc::Boss;

constexpr char const* FixtureName = "Dojomaster";
constexpr uint32 FixtureLevel = 80;
constexpr uint32 TrialMs = 180000;      // the whole stimulus, cleanup aside
constexpr uint32 EnterMs = 30000;       // the far teleport into map 645
constexpr uint32 SettleMs = 3000;       // at the staging spot: his grid active, FreeIfUnlocked's second gone
constexpr uint32 ReturnMs = 45000;      // DespawnOnEvade's 30 s and the respawn
constexpr uint32 AppearMs = 2000;       // after he is back: OnAppear's FreeIfUnlocked comes a second later
constexpr uint32 AnswerMs = 3000;       // a puppy answering a pull
constexpr uint32 PuppyHomeMs = 20000;   // Lucky back at his post after the wipe
constexpr uint32 QuietMs = 2000;        // at the pull spot before a pull
constexpr uint32 WatchMs = 10000;       // after the second pull
constexpr uint32 HomeMs = 30000;        // the far teleport home
constexpr float WardenYards = 60.0f;    // Obsidius' own warden scan
constexpr float StageYards = 35.0f;
constexpr float WatchYards = 80.0f;
constexpr float NearYards = 4.0f;
constexpr float StepYards = 2.5f;       // the step nearer: 1.5 yd, since the server announces a move from 1 yd on
constexpr float MeleeYards = 0.5f;      // past both reaches: inside melee range (both reaches + 4/3)
constexpr float Pi = 3.14159265f;
constexpr uint32 LavaDrool = 76628;     // Beauty's puppies' pool: a persistent area aura, which AddAura cannot place
constexpr std::array<uint32, 3> DroolCasters = { L::NPC_LUCKY, L::NPC_SPOT, L::NPC_BUSTER };
Position const HomePoint(-8833.0f, 626.0f, 94.0f, 0.f);       // map 0: where the fixture's preparation leaves him

constexpr std::array<uint32, Dojo::Brc::BossCount> BossEntries = { L::BOSS_ROMOGG_BONECRUSHER,
    L::BOSS_CORLA_HERALD_OF_TWILIGHT, L::BOSS_KARSH_STEELBENDER, L::BOSS_BEAUTY, L::BOSS_ASCENDANT_LORD_OBSIDIUS };

uint32 BossIndex(Boss boss) { return uint32(boss); }

using SpawnRef = std::pair<ObjectGuid::LowType, CreatureData const*>;
struct SpawnTable
{
    std::array<std::vector<SpawnRef>, Dojo::Brc::BossCount> bosses;
    std::vector<SpawnRef> wardens;  // spawned within Obsidius' scan of his spawn point
};

// Map 645's boss and warden spawns, read once: the world database's spawns do not change while the world runs.
SpawnTable const& Table()
{
    static SpawnTable const table = [] {
        SpawnTable t;
        std::vector<SpawnRef> wardens;
        for (auto const& [spawnId, data] : sObjectMgr->GetAllCreatureData())
        {
            if (data.mapid != L::MapId)
                continue;
            for (std::size_t i = 0; i < BossEntries.size(); ++i)
                if (data.id == BossEntries[i])
                    t.bosses[i].emplace_back(spawnId, &data);
            if (data.id == L::NPC_TWILIGHT_ELEMENT_WARDEN)
                wardens.emplace_back(spawnId, &data);
        }
        if (t.bosses[BossIndex(Boss::Obsidius)].size() == 1)
        {
            CreatureData const& o = *t.bosses[BossIndex(Boss::Obsidius)].front().second;
            for (SpawnRef const& w : wardens)
            {
                float const dx = w.second->posX - o.posX, dy = w.second->posY - o.posY, dz = w.second->posZ - o.posZ;
                if (dx * dx + dy * dy + dz * dz <= WardenYards * WardenYards)
                    t.wardens.push_back(w);
            }
        }
        return t;
    }();
    return table;
}

// Why the world cannot hold the stimuli: map 645's instance script, the five bosses and Obsidius' wardens.
std::string DataRefusal()
{
    InstanceTemplate const* instance = sObjectMgr->GetInstanceTemplate(L::MapId);
    if (!instance || !instance->ScriptId || sObjectMgr->GetScriptName(instance->ScriptId) != L::ScriptName ||
        !ScriptRegistry<InstanceMapScript>::GetScriptById(instance->ScriptId))
        return "brc_script_unresolved";
    if (!sObjectMgr->GetMapEntranceTrigger(L::MapId))
        return "brc_entrance_missing";
    for (auto const& spawns : Table().bosses)
        if (spawns.size() != 1)
            return "brc_spawns_missing";
    if (Table().wardens.empty())
        return "brc_wardens_missing";
    return {};
}

// The creature of a spawn in this instance: the object stays when he dies or despawns at evade.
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

Creature* BossCreature(Map* map, Boss which) { return Loaded(map, Table().bosses[BossIndex(which)].front()); }

InstanceScript* ScriptOf(Map* map)
{
    InstanceMap* instance = map ? map->ToInstanceMap() : nullptr;
    return instance ? instance->GetInstanceScript() : nullptr;
}

bool Engaged(Creature* boss, Map* map, Boss which)
{
    InstanceScript* script = ScriptOf(map);
    return boss && boss->IsAlive() &&
        (boss->IsEngaged() || (script && script->GetBossState(BossIndex(which)) == IN_PROGRESS));
}

// The wardens' grids, which Obsidius' own scan and the watchers' visits see only once loaded: one warden stands
// across a grid line from him.
void LoadWardens(Map* map)
{
    for (SpawnRef const& warden : Table().wardens)
        map->LoadGrid(warden.second->posX, warden.second->posY);
}

unsigned LivingWardens(Creature* obsidius)
{
    std::list<Creature*> wardens;
    obsidius->GetCreatureListWithEntryInGrid(wardens, L::NPC_TWILIGHT_ELEMENT_WARDEN, WardenYards);
    return unsigned(std::count_if(wardens.begin(), wardens.end(), [](Creature const* w) { return w->IsAlive(); }));
}

// Living creatures about a centre that are hostile to the fixture, each with its aggro range against him.
std::vector<S::Watcher> Watchers(WorldObject* centre, Player* player, std::set<ObjectGuid> const& skip)
{
    std::list<Creature*> around;
    Acore::AnyUnitInObjectRangeCheck check(centre, WatchYards);
    Acore::CreatureListSearcher<Acore::AnyUnitInObjectRangeCheck> searcher(centre, around, check);
    Cell::VisitObjects(centre, searcher, WatchYards);
    std::vector<S::Watcher> out;
    for (Creature* c : around)
        if (c->IsAlive() && !skip.count(c->GetGUID()) && c->IsHostileTo(player))
            out.push_back({ { c->GetPositionX(), c->GetPositionY(), c->GetPositionZ() }, c->GetAggroRange(player),
                            c->GetGUID().GetCounter() });
    return out;
}

// Spots on rings about `from` that `from` can see, on ground, and with `walk` reaches along the navmesh in a
// near-straight line.
std::vector<S::Candidate> Candidates(Unit* from, std::vector<float> const& radii, bool walk = true)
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

// The map's pools of a persistent area aura a creature cast (Beauty's puppies' Lava Drool, or any boss's or summon's),
// as ExitSpot reads them.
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

std::vector<S::Pool> Pools(Map* map)
{
    PoolWorker worker;
    TypeContainerVisitor<PoolWorker, MapStoredObjectTypesContainer> visitor(worker);
    visitor.Visit(map->GetObjectsStore());
    return worker.pools;
}

S::Candidate Here(Player* player)
{
    return { { player->GetPositionX(), player->GetPositionY(), player->GetPositionZ() }, true };
}

struct Trial
{
    S::Start start;
    std::string state = "idle", failure;
    std::vector<std::string> lines, notes;
    json facts = json::object();
    uint32 elapsed = 0, phaseMs = 0, instance = 0;
    bool active = false, cleanup = false, entered = false;
    // S1 and S2
    S::Spot stage{};
    std::string afterRevive;
    bool wiped = false, gone = false, back = false, forced = false, attackable = false;
    bool locked = false;                     // read so after the wipe or the restart: G8 has failed
    bool stepped = false;                    // an unanswered pull's one step nearer, or the press's
    bool pressing = false, pressed = false;  // the press: the fixture inside his melee range, then its swing
    bool counted = false;                    // ...counted for this pull
    uint32 forcedPulls = 0;                  // the pulls that needed it
    uint32 backMs = 0;
    // S3
    S::QuickKill clock;
    // S4
    S::PuppyWatch watch;
    S::Spot spot{};
    ObjectGuid lucky;
    uint32 pull = 0;
    std::vector<S::Watcher> watchers;  // the spot was chosen against these

    Player* Human() const { return Dojo::HumanFixture(start.token); }
    // The first tick of a phase, once.
    bool First()
    {
        if (entered)
            return false;
        entered = true;
        return true;
    }
    void Phase(std::string const& next) { state = next; phaseMs = 0; entered = false; }
    void Note(std::string const& note) { notes.push_back(note); }
    void Line(std::string const& line)
    {
        lines.push_back(line);
        LOG_INFO("module.dojo", "{}", line);
    }
    // Every ending but the reading itself. `tested`: a failure in a step that runs what the stimulus tests, with the
    // failing line when that is what went wrong. A wipe's test begins once the first pull was wiped, the puppy's
    // likewise (his first pull answered and wiped in one tick), a restart's as the fixture is back. Beauty in writes
    // S4's line whatever ended it, so she is looked for first; so does Obsidius read as locked for S1 and S2.
    void Fail(std::string_view why, bool tested = false)
    {
        LookForBeauty();
        bool const puppy = start.kind == S::Kind::Puppy;
        bool const restart = start.kind == S::Kind::Restart;
        bool const begun = S::TestBegun(start.kind, wiped, watch.Pulls());
        if (S::EndingWritesLine(start.kind, tested && begun, !watch.BeautyOut(), locked, why))
            Line(puppy ? Dojo::Brc::FormatPuppyStim(watch.BeautyOut(), watch.Pulls())
                       : Dojo::Brc::FormatWipeStim(restart, false, false, forcedPulls));
        failure = std::string(why);
        Phase("cleanup");
    }
    void FailTested(std::string_view why)
    {
        Fail(why, true);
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
        if (parsed.start->kind == S::Kind::Restart)
        {
            InstancePlayerBind const* bind = sInstanceSaveMgr->PlayerGetBoundInstance(owner, L::MapId,
                DUNGEON_DIFFICULTY_NORMAL);
            if (!bind || !bind->save || bind->save->GetInstanceId() != parsed.start->instance)
                return "fixture_not_bound_there";
        }
        if (std::string why = Dojo::BeginHumanFixture(parsed.start->token); !why.empty())
            return why;
        start = *parsed.start;
        failure.clear(); lines.clear(); notes.clear();
        facts = json::object();
        elapsed = instance = backMs = pull = forcedPulls = 0;
        cleanup = wiped = gone = back = forced = attackable = locked = stepped = pressing = pressed = false;
        clock = S::QuickKill();
        watch = S::PuppyWatch();
        lucky.Clear();
        watchers.clear();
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
        if (elapsed > TrialMs) { Fail("brc_deadline"); return; }
        if (state == "login") { Login(); return; }
        Player* player = Human();
        if (!player) { Fail("brc_body_changed"); return; }
        if (player->IsBeingTeleported())
            return;
        if (state == "enter") { Enter(player); return; }
        Map* map = player->GetMap();
        if (map->GetId() != L::MapId || map->GetInstanceId() != instance) { Fail("brc_left_instance"); return; }
        if (state == "unlock") Unlock(player, map);
        else if (state == "stage") Stage(player, map);
        else if (state == "staged") Staged(player, map);
        else if (state == "pull") Pull(player, map);
        else if (state == "return") Return(player, map);
        else if (state == "revive") Raise(player);
        else if (state == "beside") Beside(player, map);
        else if (state == "engage") Engage(player, map);
        else if (state == "kill") Kill(player, map);
        else if (state == "sample") Sample(player, map);
        else if (state == "spot") Spot(player, map);
        else if (state == "quiet") Quiet(player, map);
        else if (state == "pull_puppy") PullPuppy(player, map);
        else if (state == "puppy_home") PuppyHome(player, map);
        else if (state == "puppy_watch") PuppyWatch(player, map);
        else if (state == "prep_done") PrepDone(player);
    }

    void Login()
    {
        if (std::string why = Dojo::HumanFixtureError(start.token); !why.empty()) { Fail(why); return; }
        Player* player = Human();
        if (!player || player->IsBeingTeleported())
            return;
        if (player->GetGroup() || player->GetLevel() != FixtureLevel || !player->IsAlive())
        { Fail("unclean_brc_fixture"); return; }
        Dojo::WatchFixture(player->GetGUID());
        Map* map = player->GetMap();
        if (start.kind == S::Kind::Restart)
        {
            // Back where restart-prep left him, or the case is not a restart.
            if (map->GetId() != L::MapId || map->GetInstanceId() != start.instance)
            { Fail("restart_instance_changed"); return; }
            instance = start.instance;
            facts["instance"] = instance;
            if (!Instanced(map))
                return;
            Phase("stage");
            return;
        }
        if (map->GetId() == L::MapId) { Fail("unclean_brc_fixture"); return; }
        if (sInstanceSaveMgr->PlayerGetBoundInstance(player->GetGUID(), L::MapId, DUNGEON_DIFFICULTY_NORMAL))
        {
            sInstanceSaveMgr->PlayerUnbindInstance(player->GetGUID(), L::MapId, DUNGEON_DIFFICULTY_NORMAL, true, player);
            Note("unbound_old_instance");
        }
        // The world's own way in: map 645's entrance area trigger.
        AreaTriggerTeleport const* entrance = sObjectMgr->GetMapEntranceTrigger(L::MapId);
        if (!entrance) { Fail("brc_entrance_missing"); return; }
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
            Fail("brc_script_missing");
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
            case S::Kind::RestartPrep:
                Phase("unlock");
                break;
            case S::Kind::QuickKill:
                Phase(start.boss == Boss::Obsidius ? "unlock" : "beside");
                break;
            case S::Kind::Puppy:
                Phase("spot");
                break;
            case S::Kind::Restart:
                Fail("restart_entered");  // restart never teleports in
                break;
        }
    }

    // Obsidius' seven wardens killed, his grid and theirs loaded first: each warden's death row sets data #0 on his
    // spawn, which frees him once his own scan finds none alive.
    void Unlock(Player* /*player*/, Map* map)
    {
        auto const& wardens = Table().wardens;
        Creature* obsidius = BossCreature(map, Boss::Obsidius);
        LoadWardens(map);
        if (!obsidius || !obsidius->IsAlive()) { Fail("obsidius_missing"); return; }
        facts["wardens_spawned"] = wardens.size();
        facts["wardens_alive_before"] = LivingWardens(obsidius);
        uint32 killed = 0;
        for (auto const& warden : wardens)
            if (Creature* w = Spawned(map, warden.first); w && w->IsAlive())
            {
                Unit::Kill(w, w);
                ++killed;
            }
        facts["wardens_killed"] = killed;
        facts["wardens_alive_after"] = LivingWardens(obsidius);
        facts["obsidius_free_after_unlock"] = !obsidius->IsImmuneToPC();
        if (InstanceScript* script = ScriptOf(map))
            facts["raz_area"] = script->GetData(L::DATA_RAZ_LAST_AREA_INDEX);
        if (start.kind == S::Kind::RestartPrep) Phase("prep_done");
        else if (start.kind == S::Kind::Wipe) Phase("stage");
        else Phase("beside");
    }

    // A spot 35-40 yd from Obsidius that he reaches and no hostile sees, where his grid is active but he is not pulled.
    void Stage(Player* player, Map* map)
    {
        Creature* obsidius = BossCreature(map, Boss::Obsidius);
        LoadWardens(map);  // after a restart nothing has loaded them yet
        if (!obsidius) { FailTested("obsidius_missing"); return; }
        std::vector<S::Candidate> const candidates = Candidates(obsidius, { StageYards, StageYards + 5.0f });
        std::optional<std::size_t> const chosen = S::PullSpot(candidates, Watchers(obsidius, player, {}));
        if (!chosen)
        {
            uint32 const wardens = LivingWardens(obsidius);
            facts["wardens_alive"] = wardens;
            locked = S::NoSpotReadsLocked(start.kind, wardens, obsidius->IsAlive());
            Fail("no_stage_spot");
            return;
        }
        stage = candidates[*chosen].at;
        player->NearTeleportTo(stage.x, stage.y, stage.z, player->GetAngle(obsidius));
        Phase("staged");
    }

    // Who killed the fixture, for the facts and the failure.
    Dojo::Dungeon::FixtureDeath Death()
    {
        Dojo::Dungeon::FixtureDeath const death = Dojo::FixtureDeathAt(elapsed);
        facts["fixture_died"] = json{ { "by", death.by }, { "summoner", death.summoner }, { "spell", death.spell },
            { "at_ms", death.atMs }, { "phase", state } };
        return death;
    }

    // The wipe: the fixture killed by him, so he wins the fight and leaves.
    void Wiped()
    {
        wiped = true;
        gone = back = false;
        Phase("return");
    }

    // A fixture that waits for its pull is healed at each look. A dead one would read as a boss or a puppy that answers
    // nobody, so its killer says what is read (S::ReadDeath), before anything is asked of the boss, who may have left.
    bool FixtureLost(Player* player, Map* map)
    {
        if (player->IsAlive())
        {
            player->SetFullHealth();
            return false;
        }
        Dojo::Dungeon::FixtureDeath const death = Death();
        bool const puppy = start.kind == S::Kind::Puppy;
        bool const restart = start.kind == S::Kind::Restart;
        bool const tested = S::TestBegun(start.kind, wiped, pull);
        bool open = false;  // Obsidius, as he is now and as this round read him
        if (puppy)
            LookForBeauty();
        else
        {
            Creature* obsidius = BossCreature(map, Boss::Obsidius);
            bool const now = !obsidius || (obsidius->IsAlive() && !obsidius->IsImmuneToPC());
            open = S::AttackableAtDeath(state != "staged", attackable, now);
        }
        switch (S::ReadDeath(start.kind, tested, open, !watch.BeautyOut(), death))
        {
            case S::DeathReads::Nothing:
                Fail(Dojo::Dungeon::FixtureDied(death));
                break;
            case S::DeathReads::Fought:
                if (!tested) { Wiped(); break; }
                // From the staging spot he came himself, and one who is locked attacks no player.
                Line(Dojo::Brc::FormatWipeStim(restart, state == "staged" || attackable, true, forcedPulls));
                Phase("cleanup");
                break;
            case S::DeathReads::Locked:
                Line(Dojo::Brc::FormatWipeStim(restart, false, false, forcedPulls));
                Phase("cleanup");
                break;
            // By her own kill she was in, though she may have left since.
            case S::DeathReads::BeautyCame:
                watch.SawBeauty(true);
                Fail(Dojo::Dungeon::FixtureDied(death));
                break;
            case S::DeathReads::Answered:
                watch.Pulled(true);
                facts["pull" + std::to_string(watch.Pulls()) + "_answered"] = true;
                Phase(watch.Pulls() == 1 ? "puppy_home" : "puppy_watch");
                break;
        }
        return true;
    }

    // His readings from the staging spot, before the pull: the wardens his own scan finds, whether he is free and
    // whether the fixture may attack him.
    void Staged(Player* player, Map* map)
    {
        if (FixtureLost(player, map))
            return;
        if (phaseMs < SettleMs)
            return;
        Creature* obsidius = BossCreature(map, Boss::Obsidius);
        if (!obsidius) { FailTested("obsidius_missing"); return; }
        std::string const when = wiped ? "_after_wipe" : "";
        facts["wardens_alive" + when] = LivingWardens(obsidius);
        facts["obsidius_free" + when] = obsidius->IsAlive() && !obsidius->IsImmuneToPC();
        if (InstanceScript* script = ScriptOf(map))
            facts["raz_area" + when] = script->GetData(L::DATA_RAZ_LAST_AREA_INDEX);
        attackable = obsidius->IsAlive() && player->IsValidAttackTarget(obsidius);
        facts["attackable" + when] = attackable;
        locked = S::TestBegun(start.kind, wiped, pull) && !attackable;
        Phase("pull");
    }

    // The fixture beside a boss, so many yards past both reaches and facing him.
    void StandBy(Player* player, Creature* boss, float yards)
    {
        float x, y, z;
        boss->GetNearPoint(player, x, y, z, player->GetCombatReach(), yards, boss->GetOrientation());
        player->NearTeleportTo(x, y, z, boss->GetAngle(x, y) + Pi);
    }

    // A pull by walking up to him. One he does not answer gets one step nearer, since the server tells him of a fixture
    // that stands still only once, and is then pressed: the fixture steps inside his melee range, faces him and swings.
    // It reads as forced only once a swing put them in combat or he engaged after it; `_answer` says what he answered.
    void Pull(Player* player, Map* map)
    {
        if (FixtureLost(player, map))
            return;
        Creature* obsidius = BossCreature(map, Boss::Obsidius);
        if (!obsidius) { FailTested("obsidius_missing"); return; }
        if (First())
        {
            stepped = pressing = pressed = counted = false;
            StandBy(player, obsidius, NearYards);
            return;
        }
        bool const engaged = Engaged(obsidius, map, Boss::Obsidius);
        std::string const which = wiped ? "second_pull" : "first_pull";
        if (pressed && !counted && (engaged || player->IsInCombatWith(obsidius)))
        {
            counted = true;
            ++forcedPulls;
            facts[which + "_forced"] = true;
        }
        if (!engaged && phaseMs < S::EngageWaitMs)
        {
            switch (S::NextPullMove(phaseMs, stepped, pressing))
            {
                case S::PullMove::Wait:
                    break;
                case S::PullMove::Step:
                    stepped = true;
                    StandBy(player, obsidius, StepYards);
                    break;
                case S::PullMove::Press:  // no swing reaches him from the pull spot: in first, facing him
                    stepped = pressing = true;
                    StandBy(player, obsidius, MeleeYards);
                    break;
                case S::PullMove::Swing:
                    if (pressed)
                        break;
                    player->SetFacingToObject(obsidius);
                    pressed = player->Attack(obsidius, true);
                    break;
            }
            return;
        }
        facts[which + "_engaged"] = engaged;
        facts[which + "_ms"] = phaseMs;
        facts[which + "_answer"] = std::string(S::PullAnswer(engaged, stepped, pressed));
        player->AttackStop();
        if (std::string_view why = S::PullFailure(start.kind, wiped, engaged); !why.empty())
        { FailTested(why); return; }
        if (start.kind == S::Kind::Wipe && !wiped)
        {
            Unit::Kill(obsidius, player);
            Wiped();
            return;
        }
        Line(Dojo::Brc::FormatWipeStim(start.kind == S::Kind::Restart, attackable, engaged, forcedPulls));
        Phase("cleanup");
    }

    // He despawns at evade and stands at his post again 30 s later; then the fixture comes back to the staging spot. A
    // reset that did not complete ends the stimulus: the second pull would read the first fight.
    void Return(Player* player, Map* map)
    {
        Creature* obsidius = BossCreature(map, Boss::Obsidius);
        bool const alive = obsidius && obsidius->IsAlive() && obsidius->IsInWorld();
        if (!alive)
            gone = true;
        if (gone && alive && !back)
        {
            back = true;
            backMs = phaseMs;
        }
        bool const settled = back && alive && phaseMs >= backMs + AppearMs;
        bool const inFight = alive && (obsidius->IsInEvadeMode() || Engaged(obsidius, map, Boss::Obsidius));
        std::string_view const why = S::ReturnFailure(gone, settled, inFight);
        if (!why.empty() && phaseMs < ReturnMs)
            return;
        facts["obsidius_gone"] = gone;
        facts["obsidius_back"] = back;
        if (!why.empty()) { FailTested(why); return; }
        Revive(player, stage, player->GetAngle(obsidius), "staged");
    }

    // The body moved first, then raised there, so nothing beside where it fell sees him come up.
    void Revive(Player* player, S::Spot at, float facing, char const* next)
    {
        player->NearTeleportTo(at.x, at.y, at.z, facing);
        afterRevive = next;
        Phase("revive");
    }

    void Raise(Player* player)
    {
        if (!player->IsAlive())
        {
            player->ResurrectPlayer(1.0f);
            player->SpawnCorpseBones();
        }
        Dojo::WatchFixture(player->GetGUID());  // the wipe's own kill is not the next death's
        Phase(afterRevive);
    }

    // S3: beside the boss.
    void Beside(Player* player, Map* map)
    {
        Creature* boss = BossCreature(map, start.boss);
        if (!boss || !boss->IsAlive()) { Fail("boss_missing"); return; }
        StandBy(player, boss, NearYards);
        forced = false;
        Phase("engage");
    }

    void Engage(Player* player, Map* map)
    {
        Creature* boss = BossCreature(map, start.boss);
        if (!player->IsAlive()) { Fail(Dojo::Dungeon::FixtureDied(Death())); return; }
        if (!boss || !boss->IsAlive()) { Fail("boss_missing"); return; }
        player->SetFullHealth();
        if (!Engaged(boss, map, start.boss))
        {
            if (!forced && phaseMs >= S::ForceAfterMs)
            {
                forced = true;
                facts["forced_pull"] = true;
                if (boss->IsAIEnabled)
                    boss->AI()->AttackStart(player);
            }
            if (phaseMs >= S::EngageWaitMs)
                Fail("quickkill_no_pull");
            return;
        }
        clock.Engaged(elapsed);
        std::vector<uint32> const& auras = L::PlayerAuras(BossIndex(start.boss));
        if (std::find(auras.begin(), auras.end(), LavaDrool) != auras.end() && !Drool(player, boss))
        { Fail("drool_caster_missing"); return; }
        Phase("kill");
    }

    // Lava Drool lands as in her fight: a puppy of hers casts it, standing behind the fixture and facing him, so its
    // pool (2 yd ahead of the caster, 5 yd across) takes him in at the next map update, well before the kill.
    bool Drool(Player* player, Creature* beauty)
    {
        std::list<Creature*> puppies;
        for (uint32 entry : DroolCasters)
            beauty->GetCreatureListWithEntryInGrid(puppies, entry, 40.0f);
        auto const found = std::find_if(puppies.begin(), puppies.end(), [](Creature* c) { return c->IsAlive(); });
        if (found == puppies.end())
            return false;
        Creature* puppy = *found;
        float x, y, z;
        player->GetNearPoint(puppy, x, y, z, puppy->GetCombatReach(), MeleeYards, player->GetOrientation() + Pi);
        puppy->NearTeleportTo(x, y, z, Position::NormalizeOrientation(player->GetAngle(x, y) + Pi));
        facts["drool_caster"] = puppy->GetEntry();
        facts["drool_cast_ok"] = puppy->CastSpell(puppy, LavaDrool, true) == SPELL_CAST_OK;
        return true;
    }

    // The kill, in a tick that first puts each of the boss's PlayerAuras on the fixture, cast by the boss, so none can
    // break, run out or move him before it, and the boss gets no update in between: Corla's 75732 charms him, and a
    // charmed fixture is no enemy of hers, so on her next update she would leave her fight. Lava Drool is the puppy's,
    // cast at the engage. No line unless the boss is still in its fight and every aura is on him.
    void Kill(Player* player, Map* map)
    {
        Creature* boss = BossCreature(map, start.boss);
        if (!player->IsAlive()) { Fail(Dojo::Dungeon::FixtureDied(Death())); return; }
        S::KillMoment moment;
        moment.bossInFight = boss && !boss->IsInEvadeMode() && Engaged(boss, map, start.boss);
        if (!moment.bossInFight) { Fail(S::KillFailure(moment)); return; }
        player->SetFullHealth();
        if (!clock.KillDue(elapsed))
            return;
        std::vector<uint32> const& spells = L::PlayerAuras(BossIndex(start.boss));
        for (uint32 spell : spells)
            if (spell != LavaDrool)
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
        Unit::Kill(player, boss);
        if (!LeavePools(player, map)) { Fail("no_pool_exit"); return; }
        clock.Killed(elapsed);
        if (!clock.InTime()) { Fail("quick_kill_late"); return; }
        Phase("sample");
    }

    // Right after the kill the fixture stands in no creature's pool, so the count reads what the kill left and not
    // what a live hazard puts back: his own spot when it is clear of every pool, else the first exit on rings about
    // him. Found, he is near-teleported in the kill's tick; none, no reading.
    bool LeavePools(Player* player, Map* map)
    {
        std::vector<S::Pool> const pools = Pools(map);
        std::vector<S::Candidate> candidates{ Here(player) };
        std::optional<std::size_t> chosen = S::ExitSpot(candidates, pools);
        if (!chosen)
        {
            float reach = 0.0f;
            for (S::Pool const& pool : pools)
                reach = std::max(reach, pool.radius);
            reach += S::PoolMargin;
            for (S::Candidate const& c : Candidates(player, { reach + 2.0f, reach + 8.0f, reach + 14.0f }, false))
                candidates.push_back(c);
            chosen = S::ExitSpot(candidates, pools);
        }
        facts["pools_at_kill"] = pools.size();
        facts["left_pool"] = chosen.value_or(0) > 0;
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
        std::vector<S::Pool> const pools = Pools(map);
        facts["pool_alive_at_count"] = !pools.empty();
        facts["in_pool_at_count"] = !S::ExitSpot({ Here(player) }, pools).has_value();
        std::vector<std::vector<uint32_t>> players;
        map->DoForAllPlayers([&](Player* p) {
            std::vector<uint32_t> held;
            for (auto const& [spell, application] : p->GetAppliedAuras())
                held.push_back(spell);
            players.push_back(std::move(held));
        });
        std::vector<uint32_t> const& auras = L::PlayerAuras(BossIndex(start.boss));
        if (InstanceScript* script = ScriptOf(map))
            facts["boss_state_after"] = uint32(script->GetBossState(BossIndex(start.boss)));
        Line(Dojo::Brc::FormatQuickKillStim(start.boss, S::AurasLeft(players, auras)));
        Phase("cleanup");
    }

    // S4: Lucky and a spot to pull him to.
    Creature* Lucky(Map* map) const { return lucky ? map->GetCreature(lucky) : nullptr; }

    bool BeautyIn(Map* map)
    {
        Creature* beauty = BossCreature(map, Boss::Beauty);
        return beauty && (beauty->IsInCombat() || Engaged(beauty, map, Boss::Beauty));
    }

    // From the first pull on, for as long as the fixture is in the stimulus's own instance.
    void LookForBeauty()
    {
        Player* player = Human();
        if (start.kind != S::Kind::Puppy || pull == 0 || !player || !player->IsInWorld())
            return;
        Map* map = player->GetMap();
        if (map->GetId() == L::MapId && map->GetInstanceId() == instance)
            watch.SawBeauty(BeautyIn(map));
    }

    void Spot(Player* player, Map* map)
    {
        Creature* beauty = BossCreature(map, Boss::Beauty);
        if (!beauty || !beauty->IsAlive()) { Fail("beauty_missing"); return; }
        if (First())  // the watchers' reach crosses a grid line from her
            for (S::Spot const& probe : S::GridProbes({ beauty->GetPositionX(), beauty->GetPositionY(),
                                                        beauty->GetPositionZ() }, S::PuppyPreloadYards))
                map->LoadGrid(probe.x, probe.y);
        std::list<Creature*> puppies;
        beauty->GetCreatureListWithEntryInGrid(puppies, L::NPC_LUCKY, 40.0f);
        auto const found = std::find_if(puppies.begin(), puppies.end(), [](Creature* c) { return c->IsAlive(); });
        if (found == puppies.end())
        {
            if (S::LuckyLate(phaseMs))  // she summons them when she appears
                Fail("lucky_missing");
            return;
        }
        Creature* puppy = *found;
        lucky = puppy->GetGUID();
        facts["lucky_wait_ms"] = phaseMs;
        std::vector<S::Candidate> const candidates =
            Candidates(puppy, std::vector<float>(S::PuppyRings.begin(), S::PuppyRings.end()));
        watchers = Watchers(puppy, player, {});  // Lucky too: he wanders, and the spot must be quiet until his pull
        std::optional<std::size_t> const chosen = S::PullSpot(candidates, watchers);
        if (!chosen) { Fail("no_pull_spot"); return; }
        spot = candidates[*chosen].at;
        facts["spot_from_lucky"] = puppy->GetDistance(spot.x, spot.y, spot.z);
        facts["spot_from_beauty"] = beauty->GetDistance(spot.x, spot.y, spot.z);
        player->NearTeleportTo(spot.x, spot.y, spot.z, player->GetAngle(puppy));
        Phase("quiet");
    }

    // pull_spot_not_quiet's account: every creature engaged with the fixture, and whether the spot counted it.
    void RecordEngaged(Player* player)
    {
        CombatManager const& combat = player->GetCombatManager();
        std::vector<S::Engager> engaged;
        for (auto const& entry : combat.GetPvECombatRefs())
            if (Unit* other = entry.second->GetOther(player))
                if (Creature* c = other->ToCreature())
                    engaged.push_back({ c->GetEntry(), c->GetGUID().GetCounter(), player->GetExactDist(c),
                                        c->GetAggroRange(player), c->IsWithinLOSInMap(player) });
        facts["engaged"] = S::EngagedFacts(std::move(engaged), watchers);
        facts["engaged_refs"] = combat.GetPvECombatRefs().size() + combat.GetPvPCombatRefs().size();
    }

    void Quiet(Player* player, Map* map)
    {
        if (FixtureLost(player, map))
            return;
        if (pull == 0 && player->IsInCombat()) { RecordEngaged(player); Fail("pull_spot_not_quiet"); return; }
        if (pull > 0)
            watch.SawBeauty(BeautyIn(map));
        if (phaseMs >= QuietMs)
            Phase("pull_puppy");
    }

    void PullPuppy(Player* player, Map* map)
    {
        if (FixtureLost(player, map))
            return;
        Creature* puppy = Lucky(map);
        if (!puppy || !puppy->IsAlive()) { FailTested("lucky_missing"); return; }
        if (First())
        {
            ++pull;
            if (puppy->IsAIEnabled && !puppy->IsEngaged())
                puppy->AI()->AttackStart(player);
        }
        watch.SawBeauty(BeautyIn(map));
        bool const answered = puppy->IsEngaged();
        if (!answered && phaseMs < AnswerMs)
            return;
        facts["pull" + std::to_string(pull) + "_answered"] = answered;
        if (std::string_view why = S::PuppyPullFailure(pull, answered); !why.empty()) { FailTested(why); return; }
        watch.Pulled(answered);
        if (pull == 1)
        {
            Unit::Kill(puppy, player);  // the wipe
            Phase("puppy_home");
        }
        else
            Phase("puppy_watch");
    }

    void PuppyHome(Player* player, Map* map)
    {
        Creature* puppy = Lucky(map);
        if (!puppy || !puppy->IsAlive()) { FailTested("lucky_missing"); return; }
        watch.SawBeauty(BeautyIn(map));
        std::string_view const why = S::HomeFailure(puppy->IsEngaged(), puppy->IsInEvadeMode());
        if ((!why.empty() || phaseMs < AppearMs) && phaseMs < PuppyHomeMs)
            return;
        if (!why.empty()) { FailTested(why); return; }  // the second pull would count the first fight still going
        Revive(player, spot, player->GetAngle(puppy), "quiet");
    }

    // Beauty may still join, but only against a living fixture: he is healed at each look, and one found dead ends the
    // watch with no reading, or with the failing line if she was in. By her own kill she was, though she may have left.
    void PuppyWatch(Player* player, Map* map)
    {
        watch.SawBeauty(BeautyIn(map));
        if (!player->IsAlive())
        {
            Dojo::Dungeon::FixtureDeath const death = Death();
            if (death.by == S::BeautyEntry)
                watch.SawBeauty(true);
            Fail(Dojo::Dungeon::FixtureDied(death));
            return;
        }
        player->SetFullHealth();
        if (phaseMs < WatchMs)
            return;
        Line(Dojo::Brc::FormatPuppyStim(watch.BeautyOut(), watch.Pulls()));
        Phase("cleanup");
    }

    // S2's first half ends with him saved where he stands, bound to this instance, its wardens dead.
    void PrepDone(Player* player)
    {
        if (!player->IsAlive() || player->IsInCombat()) { Fail("prep_unclean"); return; }
        Dojo::WatchFixture(ObjectGuid::Empty);
        if (!Dojo::EndHumanFixture(start.token)) { failure = "human_cleanup_failed"; active = false; Phase("cleanup_failed"); return; }
        cleanup = true;
        active = false;
        Phase("done");
    }

    void Cleanup()
    {
        Dojo::WatchFixture(ObjectGuid::Empty);
        Player* player = Human();
        if (!player)
        {
            Release();
            return;
        }
        player->AttackStop();
        player->RemoveCharmAuras();
        for (uint32 boss = 0; boss < Dojo::Brc::BossCount; ++boss)
            for (uint32 spell : L::PlayerAuras(boss))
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

    // Home on map 0, then unbound from map 645 so the next stimulus enters a fresh instance.
    void Home()
    {
        Player* player = Human();
        bool const home = player && !player->IsBeingTeleported() && player->GetMapId() == 0;
        if (!home && player && phaseMs < HomeMs)
            return;
        if (player && !home)  // left in map 645 and bound there: the next stimulus would fail for it
            failure += failure.empty() ? "home_unfinished" : "; home_unfinished";
        if (player && home &&
            sInstanceSaveMgr->PlayerGetBoundInstance(player->GetGUID(), L::MapId, DUNGEON_DIFFICULTY_NORMAL))
            sInstanceSaveMgr->PlayerUnbindInstance(player->GetGUID(), L::MapId, DUNGEON_DIFFICULTY_NORMAL, true, player);
        Release();
    }

    void Release()
    {
        cleanup = Dojo::EndHumanFixture(start.token);
        if (!cleanup)
            failure += failure.empty() ? "human_cleanup_failed" : "; human_cleanup_failed";
        active = false;
        Phase(cleanup ? "done" : "cleanup_failed");
    }

    json Status() const
    {
        return { { "kind", "dojo-brc" }, { "format", 1 }, { "stimulus", S::KindName(start.kind) },
            { "token", start.token }, { "state", state }, { "failure", failure }, { "notes", notes },
            { "lines", lines }, { "facts", facts }, { "elapsed_ms", elapsed }, { "cleanup", cleanup } };
    }
};
Trial trial;

class Commands : public CommandScript
{
public:
    Commands() : CommandScript("DojoBrcCommands") { }
    ChatCommandTable GetCommands() const override
    {
        static ChatCommandTable commands{ { "start", Start, SEC_CONSOLE, Console::Yes },
            { "status", Status, SEC_CONSOLE, Console::Yes }, { "abort", Abort, SEC_CONSOLE, Console::Yes } };
        static ChatCommandTable dojo{ { "brc", commands } };
        return { { "dojo", dojo } };
    }
    static bool Start(ChatHandler* h, Tail args)
    {
        h->SendSysMessage("dojo brc: " + trial.Start(std::string(args)));
        return true;
    }
    static bool Status(ChatHandler* h)
    {
        h->SendSysMessage("dojo-brc " + trial.Status().dump());
        return true;
    }
    static bool Abort(ChatHandler* h)
    {
        if (trial.active && trial.state != "cleanup" && trial.state != "home")
            trial.Fail("aborted");
        h->SendSysMessage("dojo brc: cleanup requested");
        return true;
    }
};

class Ticks : public WorldScript
{
public:
    Ticks() : WorldScript("DojoBrcTicks", { WORLDHOOK_ON_UPDATE }) { }
    void OnUpdate(uint32 diff) override { trial.Update(diff); }
};
}  // namespace

void AddSC_dojo_brc_stimulus()
{
    new Commands();
    new Ticks();
}
#else
void AddSC_dojo_brc_stimulus() { }
#endif
#else
void AddSC_dojo_brc_stimulus() { }
#endif
