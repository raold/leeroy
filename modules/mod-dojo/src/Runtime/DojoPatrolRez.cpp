// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#include "DojoPatrolRez.h"
#if DOJO_TRAINING_BUILD
#if defined(DOJO_OFFLINE_ACCEPTANCE) && DOJO_OFFLINE_ACCEPTANCE
// The world side of Lib/DojoPatrol.h, which says what a case is and in which order it goes. It works only on the five
// bots of the one run in the Blackrock Caverns instance the command names, once per command. It pauses that run and
// lets it go on, takes the packs on the entrance's side away, sets the five down once, and has `dojo killat` kill one
// of them. From then on it only reads. `dojo patrolrez stop` ends it at any point, and lets a paused run go on.
#include "DojoBrc.h"
#include "DojoFellWatch.h"
#include "DojoPatrol.h"
#include "Chat.h"
#include "CommandScript.h"
#include "Creature.h"
#include "Group.h"
#include "Log.h"
#include "Map.h"
#include "MapMgr.h"
#include "ObjectAccessor.h"
#include "Player.h"
#include "PlayerbotAI.h"
#include "Playerbots.h"
#include "Timer.h"
#include "WaypointMgr.h"
#include "WorldScript.h"
#include "Ai/Dungeon/DungeonClear/Util/DcRun.h"

#include <algorithm>
#include <chrono>
#include <optional>
#include <string>
#include <vector>

namespace
{
using namespace Acore::ChatCommands;
using namespace Dojo::Patrol;

constexpr uint32 ReadMs = 200;
constexpr uint32 LineMs = 1000;
constexpr std::size_t PartySize = 5;
constexpr float GatheredYd = 8.0f;     // this near WaitAt, a member is still 24 yd and more from his round
constexpr Seconds PacksAway = 24h;     // taken away for the rest of the run

Spot SpotOf(WorldObject const* object)
{
    return { object->GetPositionX(), object->GetPositionY(), object->GetPositionZ() };
}

uint64 UnixMs()
{
    using namespace std::chrono;
    return static_cast<uint64>(duration_cast<milliseconds>(system_clock::now().time_since_epoch()).count());
}

float Yards(Player const* player, Spot const& spot)
{
    return player->GetExactDist(spot.x, spot.y, spot.z);
}

struct PatrolRez
{
    std::optional<Drive> drive;
    Setup const* setup = nullptr;
    uint32 instance = 0;
    std::vector<ObjectGuid> party;  // empty until all five are there
    ObjectGuid member;              // the one who is to die
    std::vector<Node> round;
    std::vector<uint32> nodeIds;
    uint32 sinceRead = 0;
    uint32 sinceLine = 0;
    uint32 startedMs = 0;
    uint32 watchedMs = 0;
    std::string step = "idle";

    bool Active() const { return drive && step != "done" && step != "failed"; }

    Map* Here() const { return sMapMgr->FindMap(Dojo::Brc::Id::Map, instance); }

    Player* Find(ObjectGuid guid) const
    {
        Player* player = ObjectAccessor::FindPlayer(guid);
        return player && player->GetMapId() == Dojo::Brc::Id::Map && player->GetInstanceId() == instance ? player
                                                                                                          : nullptr;
    }

    Player* Tank() const
    {
        for (ObjectGuid const guid : party)
            if (Player* player = Find(guid); player && PlayerbotAI::IsTank(player))
                return player;
        return nullptr;
    }

    static Creature* Boss(Map* map)
    {
        for (auto const& [spawnId, creature] : map->GetCreatureBySpawnIdStore())
            if (creature && creature->GetEntry() == Dojo::Brc::Id::Romogg)
                return creature;
        return nullptr;
    }

    std::vector<Creature*> LivingPacks(Map* map) const
    {
        std::vector<Creature*> packs;
        for (auto const& [spawnId, creature] : map->GetCreatureBySpawnIdStore())
            if (CreatureData const* data = creature && creature->IsAlive() ? creature->GetCreatureData() : nullptr)
                if (IsPack(round, creature->GetEntry(), { data->posX, data->posY, data->posZ }))
                    packs.push_back(creature);
        return packs;
    }

    // Every bot in the instance, once they are five of one group.
    void FindParty(Map* map)
    {
        std::vector<ObjectGuid> found;
        Group const* group = nullptr;
        bool one = true;
        map->DoForAllPlayers([&](Player* player) {
            if (player->IsGameMaster())
                return;
            one = one && GET_PLAYERBOT_AI(player) && player->GetGroup() && (!group || group == player->GetGroup());
            group = player->GetGroup();
            found.push_back(player->GetGUID());
            if (setup->shaman ? player->getClass() == CLASS_SHAMAN : PlayerbotAI::IsTank(player))
                member = player->GetGUID();
        });
        if (one && found.size() == PartySize)
            party = std::move(found);
    }

    void ReadRound(Map* map)
    {
        map->LoadGrid(WaitAt.x, WaitAt.y);  // a party at the entrance hasn't loaded his room
        Creature* boss = Boss(map);
        WaypointPath const* path = boss ? sWaypointMgr->GetPath(boss->GetWaypointPath()) : nullptr;
        if (!path)
            return;
        for (WaypointNode const& node : path->Nodes)
        {
            round.push_back({ { node.X, node.Y, node.Z }, node.Delay });
            nodeIds.push_back(node.Id);
        }
    }

    // How long until he is near the case's spot; none while he isn't on his round.
    std::optional<double> Away(Creature const* boss) const
    {
        auto const [node, path] = boss->GetCurrentWaypointInfo();
        auto const at = std::find(nodeIds.begin(), nodeIds.end(), node);
        if (at == nodeIds.end() || path != boss->GetWaypointPath())
            return std::nullopt;
        return SecondsAway(round, SpotOf(boss), std::size_t(at - nodeIds.begin()), boss->GetSpeed(MOVE_WALK),
                           setup->spot, DiscYd);
    }

    Now Read(Map* map, Creature const* boss)
    {
        Now now;
        now.ms = GetMSTimeDiffToNow(startedMs);
        now.party = now.allAlive = now.gathered = party.size() == PartySize;
        for (ObjectGuid const guid : party)
        {
            Player* player = Find(guid);
            now.anybody = now.anybody || player;
            now.party = now.party && player;
            now.allAlive = now.allAlive && player && player->IsAlive();
            now.anyFighting = now.anyFighting || (player && player->IsInCombat());
            now.gathered = now.gathered && player && !player->IsBeingTeleported() &&
                           Yards(player, WaitAt) <= GatheredYd;
        }
        now.bossAlive = boss && boss->IsAlive();
        now.bossFighting = boss && boss->IsInCombat();
        if (now.bossAlive)
            now.away = Away(boss);
        now.roomClear = !round.empty() && LivingPacks(map).empty();
        Player* one = Find(member);
        now.member = one && one->IsAlive();
        now.killed = one && !one->IsAlive() && Yards(one, setup->spot) <= Dojo::Fell::PutDownYd;
        if (Player* tank = Tank())
        {
            DcRunState const& run = DcRun::Of(GET_PLAYERBOT_AI(tank));
            now.runOn = run.enabled && !run.paused;
        }
        return now;
    }

    // `dc pause` with an intent, so that it never turns a run the wrong way round. True: the run is as wanted.
    bool Pause(bool on) const
    {
        Player* tank = Tank();
        PlayerbotAI* ai = tank ? GET_PLAYERBOT_AI(tank) : nullptr;
        if (!ai || !ai->GetMaster() || !DcRun::Of(ai).enabled)
            return false;
        ai->DoSpecificAction("dc pause", Event("dc", on ? "pause" : "resume", ai->GetMaster()), true);
        return DcRun::Of(ai).paused == on;
    }

    void Gather(Map* map)
    {
        if (!Pause(true))
        {
            drive->Fail("not_paused");
            return;
        }
        for (Creature* creature : LivingPacks(map))
            creature->DespawnOrUnsummon(0ms, PacksAway);
        for (ObjectGuid const guid : party)
            if (Player* player = Find(guid))
                player->NearTeleportTo(WaitAt.x, WaitAt.y, WaitAt.z, player->GetOrientation());
    }

    void Strike()
    {
        if (!Pause(false))
        {
            drive->Fail("not_resumed");
            return;
        }
        Player* one = Find(member);
        std::string const refusal =
            one ? Dojo::Fell::StartKillAt(instance, one->GetName(), setup->spot.x, setup->spot.y, setup->spot.z)
                : "no player";
        if (refusal.empty())
            return;
        LOG_INFO("module.dojo", "dojo patrolrez: killat refused: {}", refusal);
        drive->Fail("killat_refused");
    }

    void Lines(Creature const* boss)
    {
        for (ObjectGuid const guid : party)
        {
            Player* player = Find(guid);
            if (!player)
                continue;
            MemberNow now;
            now.player = guid.GetCounter();
            now.alive = player->IsAlive();
            now.spirit = player->HasSpiritOfRedemptionAura();
            now.fighting = player->IsInCombat();
            now.hpPct = player->GetHealthPct();
            if (uint32 const mana = player->GetMaxPower(POWER_MANA))
                now.manaPct = 100.0f * float(player->GetPower(POWER_MANA)) / float(mana);
            now.at = SpotOf(player);
            now.pathYd = PathYd(round, now.at);
            LOG_INFO("module.dojo", "{}", FormatMember(instance, setup->name, watchedMs, now));
        }
        if (boss)
        {
            Unit const* const victim = boss->GetVictim();
            LOG_INFO("module.dojo", "{}",
                     FormatBoss(instance, setup->name, watchedMs, boss->IsAlive(), SpotOf(boss),
                                boss->GetCurrentWaypointInfo().first, victim ? victim->GetGUID().GetCounter() : 0,
                                victim && victim->IsPlayer()));
        }
    }

    // A line whenever the case has gone a step on.
    void Step()
    {
        if (step == drive->State())
            return;
        step = drive->State();
        LOG_INFO("module.dojo", "{}",
                 FormatStep(instance, setup->name, GetMSTimeDiffToNow(startedMs), UnixMs(), drive->State(),
                            drive->Why()));
        if (step == "watching")
            sinceLine = LineMs;  // the first lines at once
        if (step == "failed")
            Pause(false);
    }

    void Update(uint32 diff)
    {
        if (!Active())
            return;
        sinceRead += diff;
        if (step == "watching")
        {
            sinceLine += diff;
            watchedMs += diff;
        }
        if (sinceRead < ReadMs)
            return;
        sinceRead = 0;
        Map* map = Here();
        if (!map)
        {
            drive->Fail("no_instance");
            Step();
            return;
        }
        if (party.empty())
            FindParty(map);
        if (round.empty())
            ReadRound(map);
        Creature const* boss = Boss(map);
        switch (drive->See(Read(map, boss)))
        {
            case Order::Gather:
                Gather(map);
                break;
            case Order::Strike:
                Strike();
                break;
            case Order::None:
            case Order::End:
                break;
        }
        Step();
        if (step == "watching" && sinceLine >= LineMs)
        {
            sinceLine = 0;
            Lines(boss);
        }
    }
};
PatrolRez patrol;

class Commands : public CommandScript
{
public:
    Commands() : CommandScript("DojoPatrolRezCommands") { }
    ChatCommandTable GetCommands() const override
    {
        static ChatCommandTable commands{ { "start", Start, SEC_CONSOLE, Console::Yes },
            { "stop", Stop, SEC_CONSOLE, Console::Yes }, { "status", Status, SEC_CONSOLE, Console::Yes } };
        static ChatCommandTable dojo{ { "patrolrez", commands } };
        return { { "dojo", dojo } };
    }
    static bool Start(ChatHandler* h, uint32 instance, std::string name)
    {
        Setup const* setup = Find(name);
        char const* refusal = patrol.Active()                                               ? "busy"
                              : !setup                                                      ? "no such case"
                              : !instance || !sMapMgr->FindMap(Dojo::Brc::Id::Map, instance) ? "no such instance"
                                                                                            : "";
        if (*refusal)
        {
            h->PSendSysMessage("dojo patrolrez: {}", refusal);
            return true;
        }
        patrol = PatrolRez();
        patrol.setup = setup;
        patrol.drive.emplace(*setup);
        patrol.instance = instance;
        patrol.startedMs = getMSTime();
        patrol.Step();
        h->SendSysMessage("dojo patrolrez: started");
        return true;
    }
    static bool Stop(ChatHandler* h)
    {
        if (patrol.Active())
        {
            patrol.drive->Fail("stopped");
            patrol.Step();
        }
        h->SendSysMessage("dojo patrolrez: stopped");
        return true;
    }
    static bool Status(ChatHandler* h)
    {
        h->PSendSysMessage("dojo patrolrez: state={} failure={}", patrol.step,
                           patrol.drive && *patrol.drive->Why() ? patrol.drive->Why() : "none");
        return true;
    }
};

class Ticks : public WorldScript
{
public:
    Ticks() : WorldScript("DojoPatrolRezTicks", { WORLDHOOK_ON_UPDATE }) { }
    void OnUpdate(uint32 diff) override { patrol.Update(diff); }
};
}  // namespace

void AddSC_dojo_patrol_rez()
{
    new Commands();
    new Ticks();
}
#else
void AddSC_dojo_patrol_rez() { }
#endif
#else
void AddSC_dojo_patrol_rez() { }
#endif
