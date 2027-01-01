// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#include "DojoFellWatch.h"
#if DOJO_TRAINING_BUILD
#if defined(DOJO_OFFLINE_ACCEPTANCE) && DOJO_OFFLINE_ACCEPTANCE
// The world side of Lib/DojoFell.h, which says what a fall is.
//   Falls    once a second every member in a five-man dungeon is read, and a dojo_fell or dojo_under line written for
//            each fall. Whoever left its instance gets a dojo_fell_watch line at the next reading: how well it was
//            watched. A member on a floor below its leader gets a dojo_lower line when the navmesh knows no whole way
//            up. It only reads: no member is moved, raised, stopped or told anything.
//   killat   puts one named bot down at a spot and, once it stands there, kills it without an attacker. It works only
//            on a playerbot nobody plays, of the party in the five-man instance the command names, once per command,
//            and leaves the self-res and the gear it has.
#include "DojoFell.h"
#include "DojoStonecoreRun.h"
#include "Chat.h"
#include "CommandScript.h"
#include "DetourExtended.h"
#include "DetourNavMeshQuery.h"
#include "Engine.h"
#include "GridDefines.h"
#include "Group.h"
#include "Log.h"
#include "Map.h"
#include "MapCollisionData.h"
#include "MapDefines.h"
#include "MapMgr.h"
#include "ObjectAccessor.h"
#include "PathGenerator.h"
#include "Player.h"
#include "PlayerbotAI.h"
#include "Playerbots.h"
#include "Timer.h"
#include "WorldScript.h"

#include <chrono>
#include <map>
#include <optional>
#include <string>
#include <utility>

namespace
{
using namespace Acore::ChatCommands;
using namespace Dojo::Fell;

Spot SpotOf(Player const* player)
{
    return { player->GetPositionX(), player->GetPositionY(), player->GetPositionZ() };
}

uint64 UnixMs()
{
    using namespace std::chrono;
    return static_cast<uint64>(duration_cast<milliseconds>(system_clock::now().time_since_epoch()).count());
}

bool Carried(Player const* player)
{
    return player->IsFlying() || player->IsInWater() || player->GetTransport() || player->GetVehicle() ||
           player->IsBeingTeleported();
}

// The height of the ground the map data shows about a player, looked for from a yard over it; none when it shows none.
std::optional<float> Ground(Map* map, Player const* player)
{
    Spot const at = SpotOf(player);
    float const z = map->GetHeight(player->GetPhaseMask(), at.x, at.y, at.z + 1.0f, true);
    return z > INVALID_HEIGHT ? std::optional<float>(z) : std::nullopt;
}

// The navmesh's closest point to a player, none without a mesh around it. Slime and magma are no floor: a sheet of
// slime lies 25 yd under Rom'ogg's room, and whoever sinks past it isn't standing. Water is one: at the Throne of the
// Tides' entrance the navmesh has nothing else.
std::optional<Spot> Nearest(Map* map, Player const* player)
{
    dtNavMeshQuery const* query = map->GetMapCollisionData().GetMMapData().GetNavMeshQuery();
    if (!query)
        return std::nullopt;
    DetourPoint const at = ToDetour(SpotOf(player));
    float const extents[3] = { FloorSideYd, FloorHeightYd, FloorSideYd };
    dtQueryFilterExt filter;
    filter.setIncludeFlags(NAV_GROUND | NAV_GROUND_STEEP | NAV_WATER);
    dtPolyRef poly = 0;
    DetourPoint found{};
    if (dtStatusFailed(query->findNearestPoly(at.data(), extents, &filter, &poly, found.data())) || !poly)
        return std::nullopt;
    return FromDetour(found);
}

// Where a member's leader is; none for the leader itself, and none for one above who stands on no floor.
std::optional<Spot> LeaderOf(Map* map, Player const* player)
{
    Group const* group = player->GetGroup();
    Player const* leader = group ? ObjectAccessor::FindPlayer(group->GetLeaderGUID()) : nullptr;
    if (!leader || leader == player || leader->FindMap() != map || !leader->IsAlive() || Carried(leader))
        return std::nullopt;
    Spot const at = SpotOf(leader);
    if (at.z - player->GetPositionZ() > LowerYd && !OnFloor(at, Nearest(map, leader)))
        return std::nullopt;
    return at;
}

// The type of the path from a member to its leader when the navmesh knows no whole way, else 0. Far from the mesh at
// either end, the path says nothing about the way.
uint32 NoWayUp(Player const* player, Spot const& leader)
{
    PathGenerator way(player);
    way.CalculatePath(leader.x, leader.y, leader.z, false);
    uint32 const type = way.GetPathType();
    return (type & PATHFIND_INCOMPLETE) && !(type & PATHFIND_FARFROMPOLY) ? type : 0;
}

struct Member
{
    Watch watch;
    LowerWatch lower;
    uint32 map = 0;
    uint64 player = 0;
};

struct Falls
{
    std::map<std::pair<uint32, uint64>, Member> watches;  // by instance and member
    uint32 sinceRead = 0;

    void Update(uint32 diff)
    {
        sinceRead += diff;
        if (sinceRead < SampleMs)
            return;
        sinceRead = 0;
        uint64 const now = getMSTime();
        uint64 const unixNow = UnixMs();
        std::map<std::pair<uint32, uint64>, Member> seen;  // whoever left is forgotten, once its coverage is written
        sMapMgr->DoForAllMaps([&](Map* map) {
            if (!map->IsNonRaidDungeon() || !map->HavePlayers())
                return;
            map->DoForAllPlayers([&](Player* player) {
                if (player->IsGameMaster())
                    return;
                Sample sample;
                sample.ms = now;
                sample.unixMs = unixNow;
                sample.at = SpotOf(player);
                sample.alive = player->IsAlive();
                sample.carried = Carried(player);
                sample.onFloor = !sample.carried && OnFloor(sample.at, Nearest(map, player));
                if (PlayerbotAI* ai = GET_PLAYERBOT_AI(player))
                    if (ai->GetCurrentEngine())
                        sample.move = Dojo::Stonecore::LastExecuted(ai->GetCurrentEngine()->GetLastAction());
                sample.leader = LeaderOf(map, player);
                std::pair<uint32, uint64> const key{ map->GetInstanceId(), player->GetGUID().GetRawValue() };
                auto const old = watches.find(key);
                uint64 const guid = player->GetGUID().GetCounter();
                Member& member = seen[key] = old != watches.end() ? old->second : Member{ {}, {}, map->GetId(), guid };
                Found const found = member.watch.See(sample);
                if (found.under)
                    LOG_INFO("module.dojo", "{}",
                             FormatUnder(map->GetInstanceId(), map->GetId(), guid, *found.under, Ground(map, player)));
                if (found.fell)
                    LOG_INFO("module.dojo", "{}", Format(map->GetInstanceId(), map->GetId(), guid, *found.fell));
                if (std::optional<Lower> const low = member.lower.See(sample))
                    if (uint32 const path = NoWayUp(player, low->leader))
                        LOG_INFO("module.dojo", "{}",
                                 FormatLower(map->GetInstanceId(), map->GetId(), guid, *low, path));
            });
        });
        for (auto const& [key, old] : watches)
            if (!seen.contains(key))
                LOG_INFO("module.dojo", "{}", FormatWatch(key.first, old.map, old.player, old.watch.Seen()));
        watches = std::move(seen);
    }
};
Falls falls;

struct KillAt
{
    char const* state = "idle";
    char const* failure = "";
    ObjectGuid guid;
    uint32 instance = 0;
    uint32 map = 0;
    Position spot;
    uint32 sinceMs = 0;
    bool active = false;

    void Say(char const* step, Spot const& at, std::string const& more = "")
    {
        LOG_INFO("module.dojo", "{}{}", FormatKill(instance, map, guid.GetCounter(), step, at), more);
    }

    void Fail(char const* why)
    {
        Say("failed", { spot.GetPositionX(), spot.GetPositionY(), spot.GetPositionZ() },
            std::string(" why=") + why);
        End("failed", why);
    }

    void End(char const* how, char const* why)
    {
        active = false;
        state = how;
        failure = why;
        LOG_INFO("module.dojo", "dojo killat: {}{}{}", state, *why ? " " : "", failure);
    }

    void Update(uint32 diff)
    {
        if (!active)
            return;
        sinceMs += diff;
        Player* player = ObjectAccessor::FindPlayer(guid);
        bool const here = player && player->IsInWorld() && player->GetInstanceId() == instance && player->IsAlive();
        switch (NextStep(here, here && player->IsBeingTeleported(), here ? player->GetExactDist(spot) : 0.0f, sinceMs))
        {
            case KillStep::Wait:
                return;
            case KillStep::Gone:
                Fail("gone");
                return;
            case KillStep::Late:
                Fail("not_put_down");
                return;
            case KillStep::Strike:
                break;
        }
        Spot const at = SpotOf(player);
        Say("strike", at);
        Unit::Kill(nullptr, player, false);
        Say("struck", at, std::string(" dead=") + (player->IsAlive() ? "0" : "1") + " spirit=" +
            (player->HasSpiritOfRedemptionAura() ? "1" : "0") + " self_res=" +
            std::to_string(player->GetUInt32Value(PLAYER_SELF_RES_SPELL)));
        End("done", "");
    }
};
KillAt killAt;

class Commands : public CommandScript
{
public:
    Commands() : CommandScript("DojoFellCommands") { }
    ChatCommandTable GetCommands() const override
    {
        static ChatCommandTable commands{ { "start", Start, SEC_CONSOLE, Console::Yes },
            { "status", Status, SEC_CONSOLE, Console::Yes } };
        static ChatCommandTable dojo{ { "killat", commands } };
        return { { "dojo", dojo } };
    }
    static bool Start(ChatHandler* h, uint32 instance, std::string name, float x, float y, float z)
    {
        std::string const refusal = StartKillAt(instance, name, x, y, z);
        if (!refusal.empty())
        {
            h->PSendSysMessage("dojo killat: {}", refusal);
            return true;
        }
        h->SendSysMessage("dojo killat: started");
        return true;
    }
    static bool Status(ChatHandler* h)
    {
        h->PSendSysMessage("dojo killat: state={} failure={}", killAt.state,
                           *killAt.failure ? killAt.failure : "none");
        return true;
    }
};

class Ticks : public WorldScript
{
public:
    Ticks() : WorldScript("DojoFellTicks", { WORLDHOOK_ON_UPDATE }) { }
    void OnUpdate(uint32 diff) override
    {
        falls.Update(diff);
        killAt.Update(diff);
    }
};
}  // namespace

std::string Dojo::Fell::StartKillAt(uint32_t instance, std::string const& name, float x, float y, float z)
{
    Player* player = ObjectAccessor::FindPlayerByName(name, true);
    PlayerbotAI* ai = player ? GET_PLAYERBOT_AI(player) : nullptr;
    KillCheck check;
    check.busy = killAt.active;
    check.spotValid = Acore::IsValidMapCoord(x, y, z);
    check.online = player != nullptr;
    check.bot = ai && ai->GetMaster() != player;
    check.dungeon = player && player->GetMap()->IsNonRaidDungeon();
    check.named = player && player->GetInstanceId() == instance;
    check.party = player && player->GetGroup();
    check.alive = player && player->IsAlive();
    std::string const refusal = Refusal(check);
    if (!refusal.empty())
        return refusal;
    killAt = KillAt();
    killAt.guid = player->GetGUID();
    killAt.instance = instance;
    killAt.map = player->GetMapId();
    killAt.spot.Relocate(x, y, z);
    killAt.state = "placing";
    killAt.active = true;
    killAt.Say("placing", { x, y, z });
    player->NearTeleportTo(x, y, z, player->GetOrientation());
    return "";
}

void AddSC_dojo_fell()
{
    new Commands();
    new Ticks();
}
#else
void AddSC_dojo_fell() { }
#endif
#else
void AddSC_dojo_fell() { }
#endif
