// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#include "DojoFellWatch.h"
#if DOJO_TRAINING_BUILD
#if defined(DOJO_OFFLINE_ACCEPTANCE) && DOJO_OFFLINE_ACCEPTANCE
// The world side of Lib/DojoFell.h, which says what a fall is.
//   Falls    once a second every member in a five-man dungeon is read, and a dojo_fell line written for each fall. It
//            only reads: no member is moved, raised, stopped or told anything.
//   killat   puts one named bot down at a spot and, once it stands there, kills it without an attacker. It works only
//            on a playerbot nobody plays, in a five-man dungeon, once per command, and leaves the self-res it has.
#include "DojoFell.h"
#include "DojoStonecoreRun.h"
#include "Chat.h"
#include "CommandScript.h"
#include "DetourExtended.h"
#include "DetourNavMeshQuery.h"
#include "Engine.h"
#include "GridDefines.h"
#include "Log.h"
#include "Map.h"
#include "MapCollisionData.h"
#include "MapMgr.h"
#include "ObjectAccessor.h"
#include "Player.h"
#include "PlayerbotAI.h"
#include "Playerbots.h"
#include "Timer.h"
#include "WorldScript.h"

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

// The navmesh's closest point to a player, none without a mesh around it. Detour's axes are y, z, x.
std::optional<Spot> Nearest(Map* map, Player const* player)
{
    dtNavMeshQuery const* query = map->GetMapCollisionData().GetMMapData().GetNavMeshQuery();
    if (!query)
        return std::nullopt;
    float const at[3] = { player->GetPositionY(), player->GetPositionZ(), player->GetPositionX() };
    float const extents[3] = { FloorSideYd, FloorHeightYd, FloorSideYd };
    dtQueryFilterExt filter;
    dtPolyRef poly = 0;
    float found[3] = {};
    if (dtStatusFailed(query->findNearestPoly(at, extents, &filter, &poly, found)) || !poly)
        return std::nullopt;
    return Spot{ found[2], found[0], found[1] };
}

struct Falls
{
    std::map<std::pair<uint32, uint64>, Watch> watches;  // by instance and member
    uint32 sinceRead = 0;

    void Update(uint32 diff)
    {
        sinceRead += diff;
        if (sinceRead < SampleMs)
            return;
        sinceRead = 0;
        uint64 const now = getMSTime();
        std::map<std::pair<uint32, uint64>, Watch> seen;  // whoever left is forgotten with its instance
        sMapMgr->DoForAllMaps([&](Map* map) {
            if (!map->IsNonRaidDungeon() || !map->HavePlayers())
                return;
            map->DoForAllPlayers([&](Player* player) {
                if (player->IsGameMaster())
                    return;
                Sample sample;
                sample.ms = now;
                sample.at = SpotOf(player);
                sample.alive = player->IsAlive();
                sample.carried = player->IsFlying() || player->IsInWater() || player->GetTransport() ||
                                 player->GetVehicle() || player->IsBeingTeleported();
                sample.onFloor = !sample.carried && OnFloor(sample.at, Nearest(map, player));
                if (PlayerbotAI* ai = GET_PLAYERBOT_AI(player))
                    if (ai->GetCurrentEngine())
                        sample.move = Dojo::Stonecore::LastExecuted(ai->GetCurrentEngine()->GetLastAction());
                std::pair<uint32, uint64> const key{ map->GetInstanceId(), player->GetGUID().GetRawValue() };
                auto const old = watches.find(key);
                Watch& watch = seen[key] = old != watches.end() ? old->second : Watch();
                if (std::optional<Fall> const fall = watch.See(sample))
                    LOG_INFO("module.dojo", "{}",
                             Format(map->GetInstanceId(), map->GetId(), player->GetGUID().GetCounter(), *fall));
            });
        });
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
    Position spot;
    uint32 sinceMs = 0;
    bool active = false;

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
                End("failed", "gone");
                return;
            case KillStep::Late:
                End("failed", "not_put_down");
                return;
            case KillStep::Strike:
                break;
        }
        Position const at = player->GetPosition();
        Unit::Kill(nullptr, player);
        LOG_INFO("module.dojo", "dojo_killat instance={} map={} player={} x={:.2f} y={:.2f} z={:.2f} dead={} spirit={} "
                 "self_res={}", instance, player->GetMapId(), guid.GetCounter(), at.GetPositionX(), at.GetPositionY(),
                 at.GetPositionZ(), player->IsAlive() ? 0 : 1, player->HasSpiritOfRedemptionAura() ? 1 : 0,
                 player->GetUInt32Value(PLAYER_SELF_RES_SPELL));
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
    static bool Start(ChatHandler* h, std::string name, float x, float y, float z)
    {
        Player* player = ObjectAccessor::FindPlayerByName(name, true);
        PlayerbotAI* ai = player ? GET_PLAYERBOT_AI(player) : nullptr;
        KillCheck check;
        check.busy = killAt.active;
        check.spotValid = Acore::IsValidMapCoord(x, y, z);
        check.online = player != nullptr;
        check.bot = ai && ai->GetMaster() != player;
        check.dungeon = player && player->GetMap()->IsNonRaidDungeon();
        check.alive = player && player->IsAlive();
        std::string const refusal = Refusal(check);
        if (!refusal.empty())
        {
            h->PSendSysMessage("dojo killat: {}", refusal);
            return true;
        }
        killAt = KillAt();
        killAt.guid = player->GetGUID();
        killAt.instance = player->GetInstanceId();
        killAt.spot.Relocate(x, y, z);
        killAt.state = "placing";
        killAt.active = true;
        player->NearTeleportTo(x, y, z, player->GetOrientation());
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
