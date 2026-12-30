// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#include "DojoBrcFollow.h"
#if DOJO_TRAINING_BUILD
#if defined(DOJO_OFFLINE_ACCEPTANCE) && DOJO_OFFLINE_ACCEPTANCE
// Karsh's follower check (.superpowers brc-diagnosis-session-design.md section 6; diagnostic only, no gate): does a
// member left above the landing walk down it after the tank? On the one party in map 645, the first one found (the
// Lib's FollowParty keeps its instance): when it leaves, the check ends (party_gone), and no later party is touched.
//   waiting   until the tank stands past the landing (its x below the command's past x: the way to Karsh goes west);
//   placing   one living damage dealer, the lowest guid, set down at the command's spot, once; a bot answers a near
//             teleport on its own next update, so the clock starts only when it stands there;
//   watching  once a second a dojo_brc_follow line, until the Lib's FollowWatch has its result.
// `dojo brcfollow stop` ends it at any point; the runner calls it as the check's run ends.
#include "DojoBrc.h"
#include "Chat.h"
#include "CommandScript.h"
#include "Log.h"
#include "Map.h"
#include "MapMgr.h"
#include "ObjectAccessor.h"
#include "Player.h"
#include "PlayerbotAI.h"
#include "Playerbots.h"
#include "WorldScript.h"

#include <algorithm>
#include <optional>
#include <string>
#include <utility>
#include <vector>

namespace
{
using namespace Acore::ChatCommands;
using namespace Dojo::Brc;

constexpr uint32 WaitMs = 1800000;    // for the tank to come past the landing: a later start's own time limit
constexpr uint32 PlaceMs = 10000;     // for the member to stand at the spot
constexpr uint32 ReadMs = 1000;
constexpr float SetDownYards = 5.0f;  // this near the spot, it stands there

// Every instance of map 645 with players in it, as they stand.
std::vector<FollowInstance> Parties()
{
    std::vector<FollowInstance> parties;
    sMapMgr->DoForAllMapsWithMapId(Id::Map, [&](Map* map) {
        if (!map->GetInstanceId() || !map->HavePlayers())
            return;
        FollowInstance& party = parties.emplace_back();
        party.instance = map->GetInstanceId();
        map->DoForAllPlayers([&](Player* player) {
            Role const role = PlayerbotAI::IsTank(player)   ? Role::Tank
                              : PlayerbotAI::IsHeal(player) ? Role::Healer
                                                            : Role::Dps;
            party.players.push_back(FollowPlayer{ player->GetGUID().GetRawValue(), role,
                                                  GET_PLAYERBOT_AI(player) != nullptr,
                                                  player->IsAlive() && !player->IsBeingTeleported() });
        });
    });
    return parties;
}

struct Follow
{
    char const* state = "idle";
    char const* failure = "";
    Position spot;
    float pastX = 0.0f;
    FollowParty party;
    ObjectGuid tank;
    ObjectGuid member;
    Position last;
    uint32 phaseMs = 0;
    uint32 sinceRead = 0;
    bool active = false;
    bool placed = false;
    bool walking = false;
    FollowWatch watch;

    void End(char const* why)
    {
        active = false;
        state = *why ? "failed" : "done";
        failure = why;
        LOG_INFO("module.dojo", "dojo brcfollow: {}{}{}", state, *why ? " " : "", failure);
    }

    Player* Here(ObjectGuid guid) const
    {
        Player* player = ObjectAccessor::FindPlayer(guid);
        return player && player->GetMapId() == Id::Map && player->GetInstanceId() == party.Instance() ? player
                                                                                                      : nullptr;
    }

    void Update(uint32 diff)
    {
        if (!active)
            return;
        phaseMs += diff;
        if (!walking && !party.See(Parties())) { End("party_gone"); return; }
        if (!placed)
        {
            if (phaseMs >= WaitMs) { End("tank_not_past"); return; }
            if (!party.Pair())
                return;
            tank = ObjectGuid(party.Pair()->first);
            member = ObjectGuid(party.Pair()->second);
            Player* leader = Here(tank);
            Player* mover = Here(member);
            if (!leader || !mover || leader->GetPositionX() >= pastX)
                return;
            mover->NearTeleportTo(spot.GetPositionX(), spot.GetPositionY(), spot.GetPositionZ(),
                                  mover->GetOrientation());
            placed = true;
            phaseMs = 0;
            state = "placing";
            return;
        }
        Player* leader = Here(tank);
        Player* mover = Here(member);
        if (!walking)
        {
            if (mover && !mover->IsBeingTeleported() && mover->GetExactDist(spot) <= SetDownYards)
            {
                walking = true;
                phaseMs = sinceRead = 0;
                last = mover->GetPosition();
                state = "watching";
            }
            else if (phaseMs >= PlaceMs)
                End("not_set_down");
            return;
        }
        sinceRead += diff;
        if (sinceRead < ReadMs)
            return;
        sinceRead = 0;
        FollowNow now{};
        now.ms = phaseMs;
        now.alive = leader && mover && leader->IsAlive() && mover->IsAlive();
        now.yards = leader && mover ? double(mover->GetExactDist(leader)) : -1.0;  // one of them gone: written invalid
        now.moved = mover ? double(mover->GetExactDist(last)) : 0.0;
        now.past = mover && mover->GetPositionX() < pastX;
        if (mover)
            last = mover->GetPosition();
        FollowResult const result = watch.See(now);
        LOG_INFO("module.dojo", "{}", FormatFollow(party.Instance(), now, result));
        if (result != FollowResult::Walking)
            End("");
    }
};
Follow follow;

class Commands : public CommandScript
{
public:
    Commands() : CommandScript("DojoBrcFollowCommands") { }
    ChatCommandTable GetCommands() const override
    {
        static ChatCommandTable commands{ { "start", Start, SEC_CONSOLE, Console::Yes },
            { "stop", Stop, SEC_CONSOLE, Console::Yes }, { "status", Status, SEC_CONSOLE, Console::Yes } };
        static ChatCommandTable dojo{ { "brcfollow", commands } };
        return { { "dojo", dojo } };
    }
    static bool Start(ChatHandler* h, float x, float y, float z, float pastX)
    {
        if (follow.active)
        {
            h->SendSysMessage("dojo brcfollow: busy");
            return true;
        }
        follow = Follow();
        follow.spot.Relocate(x, y, z);
        follow.pastX = pastX;
        follow.state = "waiting";
        follow.active = true;
        h->SendSysMessage("dojo brcfollow: started");
        return true;
    }
    static bool Stop(ChatHandler* h)
    {
        if (follow.active)
            follow.End("stopped");
        h->SendSysMessage("dojo brcfollow: stopped");
        return true;
    }
    static bool Status(ChatHandler* h)
    {
        h->PSendSysMessage("dojo brcfollow: state={} failure={}", follow.state,
                           *follow.failure ? follow.failure : "none");
        return true;
    }
};

class Ticks : public WorldScript
{
public:
    Ticks() : WorldScript("DojoBrcFollowTicks", { WORLDHOOK_ON_UPDATE }) { }
    void OnUpdate(uint32 diff) override { follow.Update(diff); }
};
}  // namespace

void AddSC_dojo_brc_follow()
{
    new Commands();
    new Ticks();
}
#else
void AddSC_dojo_brc_follow() { }
#endif
#else
void AddSC_dojo_brc_follow() { }
#endif
