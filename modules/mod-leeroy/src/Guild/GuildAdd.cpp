// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "GuildAdd.h"
#include "GuildPorts.h"
#include "Strings.h"
#include "OfflineRaidJob.h"
#include "MemberDungeonJob.h"
#include "MemberDungeonReceipts.h"
#include "RaidAssembly.h"
#include "Realm/RealmModule.h"
#include "Realm/RealmPorts.h"
#include "Realm/DayPlans.h"
#include "LeeroyConfigSwitch.h"
#include "LeeroyGuildAddPolicy.h"
#include "LeeroyMemberDungeon.h"
#include "LeeroyDayPlan.h"

#include "AiFactory.h"
#include "Chat.h"
#include "ChatCommand.h"
#include "DBCStores.h"
#include "Group.h"
#include "InstanceSaveMgr.h"
#include "LFGMgr.h"
#include "Log.h"
#include "Map.h"
#include "MapMgr.h"
#include "PlayerbotAI.h"
#include "Playerbots.h"
#include "ScriptMgr.h"

#include <cmath>
#include <map>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace Leeroy::Guild
{
namespace
{
// World thread. The group his last add command filled, and the size he asked for: when he takes that group into an
// instance, the mind is told, so a raid built this way can count like a called one.
ObjectGuid builtGroup;
uint32 builtSize = 0;
// Whether a fill of that group followed the posted roster: its guild_group events say so, built and entered.
bool builtFollowed = false;
// World thread. The posted raid lineup (guild_add_roster), in memory only: a worldserver start clears it and the mind
// sends it again on hello. Followed only while Leeroy.GuildAdd.FollowRoster is on.
GuildAddRoster postedRoster;
bool followRoster = true;

struct PendingAdd
{
    uint32 size;
    std::int64_t deadline;
    Realm::BodyIdentity human;
    std::uint64_t humanGeneration, epoch, bridgeSerial;
    Difficulty difficulty;
    std::set<ObjectGuid> group;
    GuildAddRoster roster;
    std::vector<uint32> picks;
    std::map<uint32, std::pair<Realm::BodyIdentity, std::uint64_t>> bodies;
    std::set<std::string> permits;
    std::string dungeon;
    std::vector<uint32> dungeonMembers;
};
std::optional<PendingAdd> pendingAdd;

std::set<ObjectGuid> GroupMembers(Player* human)
{
    std::set<ObjectGuid> members;
    if (Group* group = human->GetGroup())
        for (auto const& slot : group->GetMemberSlots()) members.insert(slot.guid);
    return members;
}

GuildAddRole RoleOf(Player* player)
{
    if (PlayerbotAI::IsTank(player, true))
        return GuildAddRole::Tank;
    if (PlayerbotAI::IsHeal(player, true))
        return GuildAddRole::Healer;
    return GuildAddRole::Damage;
}

// The talent tree with most points, and the average item level in whole levels, as the pick weighs them.
std::int8_t TabOf(Player* player)
{
    return static_cast<std::int8_t>(AiFactory::GetPlayerSpecTab(player));
}

std::uint32_t GearOf(Player* player)
{
    return static_cast<std::uint32_t>(std::lround(player->GetAverageItemLevel()));
}

char const* RoleName(GuildAddRole role)
{
    switch (role)
    {
        case GuildAddRole::Tank: return "tank";
        case GuildAddRole::Healer: return "healer";
        default: return "damage";
    }
}

// Why he cannot take guild members into his group right now; empty when he can.
std::string HumanRefusal(Player* human)
{
    Map* map = human->GetMap();
    if (!map || human->IsBeingTeleported() || human->IsInFlight())
        return "You cannot add guild members while travelling";
    if (human->InBattleground() || human->InArena() || map->IsBattlegroundOrArena())
        return "You cannot add guild members in a battleground or arena";
    if (human->GetTransport() || human->GetVehicle())
        return "You cannot add guild members while on a transport or vehicle";
    if (!human->IsAlive())
        return "You cannot add guild members while dead";
    if (human->IsInCombat())
        return "You cannot add guild members in combat";
    if (Group* group = human->GetGroup())
    {
        if (group->isLFGGroup() || group->isBGGroup() || group->isBFGroup())
            return "You cannot add guild members to a Dungeon Finder or battleground group";
        if (!group->IsLeader(human->GetGUID()))
            return "Only your group's leader can add guild members";
        if (GroupHasRealmOwner(group))
            return "The Realm is using someone in your group: try again in a moment";
        for (auto const& slot : group->GetMemberSlots())
            if (OfflineRaidOwns(slot.guid.GetCounter()))
                return "An offline raid owns someone in your group";
    }
    return {};
}

// The instance copy he stands in, for the size fences: none outside an instance.
GuildAddPlace PlaceOf(Map* map)
{
    InstanceMap* instance = map ? map->ToInstanceMap() : nullptr;
    return instance ? GuildAddPlace{instance->GetMaxPlayers(), instance->IsRaid()} : GuildAddPlace{};
}

// A character's permanent saves, each with its copy's player cap as InstanceMap::GetMaxPlayers reckons it.
std::vector<GuildAddSave> SavesOf(ObjectGuid guid)
{
    std::vector<GuildAddSave> saves;
    for (uint8 difficulty = 0; difficulty < MAX_DIFFICULTY; ++difficulty)
        for (auto const& [mapId, bind] : sInstanceSaveMgr->PlayerGetBoundInstances(guid, Difficulty(difficulty)))
        {
            if (!bind.perm || !bind.save)
                continue;
            MapDifficulty const* data = GetMapDifficultyData(mapId, Difficulty(difficulty));
            MapEntry const* entry = sMapStore.LookupEntry(mapId);
            uint32 const players = data && data->maxPlayers ? data->maxPlayers : entry ? entry->maxPlayers : 0;
            saves.push_back({mapId, difficulty, bind.save->GetInstanceId(), players});
        }
    return saves;
}

// hisGroup: a member of the group he leads, whom only the add command's other fences can keep out.
// outside: his own saves while he stands outside any instance, measured against an add of size.
GuildAddBody BodyOf(uint32 guid, Player* bot, Player* human, uint32 guildId, bool hisGroup = false,
    std::vector<GuildAddSave> const* outside = nullptr, uint32 size = 0)
{
    GuildAddBody body;
    if (!bot)
        return body;
    body.online = true;
    body.cast = IsCast(guid) && bot->GetGuildId() == guildId;
    if (!hisGroup)
    {
        // Realm leases first, then training, offline raids, pending bot jobs and a body that is not a usable bot.
        body.fence = Realm::RealmModule::Instance().MutationReason(guid);
        body.grouped = bot->GetGroup() || bot->GetOriginalGroup() || bot->GetGroupInvite();
    }
    else
    {
        // The same fences without the one that holds his own group's members away from the Realm.
        body.fence = Realm::RealmOwns(guid) ? "busy:realm_owner" : Realm::NativeOwnershipReason(guid);
        if (body.fence.empty() && (!GET_PLAYERBOT_AI(bot) || IsSelfBot(bot) || !Realm::IsOnRandomBotAccount(guid)))
            body.fence = "not_bot";
        body.grouped = bot->GetGroup() != human->GetGroup();
    }
    body.otherTeam = bot->GetTeamId(true) != human->GetTeamId(true);
    body.dead = !bot->IsAlive();
    body.inCombat = bot->IsInCombat();
    Map* map = bot->FindMap();
    body.inBattleground = bot->InBattleground() || bot->InArena() || (map && map->IsBattlegroundOrArena());
    // A raid browser listing is no commitment: joining a group drops it.
    lfg::LfgState const lfg = sLFGMgr->GetState(bot->GetGUID());
    body.queued = bot->InBattlegroundQueue() || (lfg != lfg::LFG_STATE_NONE && lfg != lfg::LFG_STATE_RAIDBROWSER);
    body.teleporting = bot->IsBeingTeleported();
    body.inFlight = bot->IsInFlight();
    body.elsewhere = !map || bot->HasPendingBind() || (map->Instanceable() && map != human->GetMap());
    Map* his = human->GetMap();
    if (his->IsDungeon())
        if (InstancePlayerBind const* bind = sInstanceSaveMgr->PlayerGetBoundInstance(bot->GetGUID(), his->GetId(),
                his->GetDifficulty()))
            body.locked = bind->perm && bind->save && bind->save->GetInstanceId() != his->GetInstanceId();
    if (!his->IsDungeon() && outside && !outside->empty())
        body.locked = GuildAddSavedElsewhere(*outside, SavesOf(bot->GetGUID()), size);
    return body;
}

// The raid night's summon, with him as the destination: beside him, in his copy of an instance only.
bool Bring(Player* bot, Player* human, std::size_t index, std::size_t count)
{
    Map* map = human->GetMap();
    if (bot->GetMap() == map && bot->IsWithinDistInMap(human, 40.0f))
        return true;
    if (map->Instanceable() && !GuildAddMayEnter(bot, human))
        return false;
    constexpr float pi = 3.14159265358979323846f;
    float const angle = pi * (0.5f + static_cast<float>(index) / static_cast<float>(count ? count : 1));
    float x, y, z;
    human->GetClosePoint(x, y, z, bot->GetObjectSize(), 3.0f, angle);
    return bot->TeleportTo(map->GetId(), x, y, z, human->GetOrientation());
}

// He took the group he built onto an instance map: what a called raid's formation grants (dungeon-clear's entry,
// which only writes what a member lacks) and its summon does (his copy only), for the guild members of that group
// who are not in his copy yet, under the add command's fences.
void BringIn(Player* human, Group* group)
{
    if (!human->IsAlive() || GroupHasRealmOwner(group))
        return;
    Map* map = human->GetMap();
    uint32 const guildId = LeeroyModule::Instance().GuildId();
    std::vector<Player*> arrivals;
    for (auto const& slot : group->GetMemberSlots())
    {
        uint32 const guid = slot.guid.GetCounter();
        Player* bot = guid == HumanGuid() ? nullptr : FindOnline(guid);
        if (!bot || bot->GetMap() == map || !GuildAddSkipReason(BodyOf(guid, bot, human, guildId, true)).empty())
            continue;
        GrantRaidEntry(bot, map->GetId(), map->GetDifficulty());
        arrivals.push_back(bot);
    }
    for (std::size_t i = 0; i < arrivals.size(); ++i)
        Bring(arrivals[i], human, i, arrivals.size());
}

void PublishGuildGroup(std::string reason, Player* human, Group* group,
    std::vector<std::pair<std::uint32_t, std::string>> added)
{
    GuildGroupEvent event;
    event.reason = std::move(reason);
    event.size = builtSize;
    event.leaderGuid = human->GetGUID().GetCounter();
    event.raid = group->isRaidGroup();
    event.map = human->GetMapId();
    event.instanceId = human->GetInstanceId();
    event.difficulty = static_cast<std::uint8_t>(human->GetMap()->GetDifficulty());
    event.added = std::move(added);
    event.rosterFollowed = builtFollowed;
    for (auto const& slot : group->GetMemberSlots())
        if (uint32 const guid = slot.guid.GetCounter(); guid != event.leaderGuid && IsCast(guid))
            event.members.push_back(guid);
    LeeroyModule::Instance().Publish(EncodeEvent(NowUnixMs(), MakeGuildGroupEvent(event)), false);
}

void PreviewDungeonBody(GuildAddBody& body, std::string const& dungeon, uint32 guid)
{
    if (body.fence == "busy:training_owner") ProjectDungeonAddBody(body,CanProjectDungeonBody(dungeon,guid));
}

void PreviewDayBody(GuildAddBody& body, std::string const& token, Player* bot)
{
    auto guid = bot->GetGUID().GetCounter();
    body.fence = Realm::DayPreviewFence(token, guid);
    if (Realm::DayMoving(token, bot))
    {
        body.teleporting = false;
        if (!bot->FindMap() && !bot->HasPendingBind() && !bot->GetInstanceId()) body.elsewhere = false;
    }
    if (Realm::DayDueling(token, Realm::RealmModule::Instance().Holder(guid), bot)) body.inCombat = false;
}

std::vector<std::string> Fill(Player* human, uint32 size, PendingAdd const* resume = nullptr, bool ownerAsk = false)
{
    std::string why = HumanRefusal(human);
    // A size his copy cannot hold: refused before his group changes, since the core would turn the rest away.
    if (why.empty())
        why = GuildAddSizeRefusal(size, PlaceOf(human->GetMap()));
    if (!why.empty())
    {
        LOG_INFO("module.leeroy", "mod-leeroy: add{} from the guild refused: {}", size, why);
        return {why};
    }

    Group* group = human->GetGroup();
    std::vector<GuildAddMember> connected;
    uint32 members = 1;
    if (group)
    {
        members = group->GetMembersCount();
        for (auto const& slot : group->GetMemberSlots())
            if (Player* member = ObjectAccessor::FindConnectedPlayer(slot.guid))
                connected.push_back({RoleOf(member), member->getClass(), TabOf(member)});
    }
    else
        connected.push_back({RoleOf(human), human->getClass(), TabOf(human)});

    uint32 const guildId = LeeroyModule::Instance().GuildId();
    // Outside an instance, his saves say where a group of this size is headed: inside, his copy says it.
    std::vector<GuildAddSave> const outside = human->GetMap()->IsDungeon() ? std::vector<GuildAddSave>{}
        : SavesOf(human->GetGUID());
    std::vector<GuildAddCandidate> candidates;
    std::map<std::string, std::uint32_t> unavailable;
    std::map<uint32, std::string> dayMembers;
    std::map<uint32, std::string> dungeonMembers;
    for (uint32 guid : CastMembers())
    {
        if (guid == HumanGuid())
            continue;
        Player* bot = FindOnline(guid);
        auto token = ownerAsk && Realm::Config().dayPlans ? Realm::DayForMember(guid) : std::string{};
        bool const owned = !token.empty() && Realm::DayOwnsMember(token, guid);
        if (!bot && (owned || (ownerAsk && !StoppableMemberDungeonFor(guid).empty())))
            bot = ObjectAccessor::FindConnectedPlayer(Realm::PlayerGuid(guid));
        auto body = BodyOf(guid, bot, human, guildId, false, &outside, size);
        if (owned && bot)
        {
            PreviewDayBody(body, token, bot);
            dayMembers.emplace(guid, std::move(token));
        }
        if (ownerAsk)
        {
            auto dungeon = StoppableMemberDungeonFor(guid);
            if (!dungeon.empty() && !HisFight(human) && !Realm::HasPreparedOwner(guid))
            {
                PreviewDungeonBody(body,dungeon,guid);
                dungeonMembers.emplace(guid, std::move(dungeon));
            }
            if (Realm::HasPreparedOwner(guid)) body.fence = "owner_waiting";
        }
        if (auto reason = GuildAddSkipReason(body); !reason.empty())
        {
            ++unavailable[reason];
            continue;
        }
        candidates.push_back({guid, RoleOf(bot), bot->getClass(), TabOf(bot), GearOf(bot)});
    }

    auto const roster = GuildAddRosterInForce(followRoster, postedRoster, NowUnixMs());
    if (!roster.preferred.empty() || !roster.bench.empty())
        LOG_INFO("module.leeroy", "mod-leeroy: add{} from the guild follows the posted roster ({} members, {} bench)",
            size, roster.preferred.size(), roster.bench.size());
    auto const plan = PlanGuildAdd(size, members, connected, std::move(candidates), roster);
    if (resume || !dayMembers.empty() || !dungeonMembers.empty())
    {
        std::vector<uint32> picks;
        std::set<std::string> tokens;
        std::vector<uint32> overlap;
        std::string dungeon;
        for (auto const& pick : plan.picks)
        {
            picks.push_back(pick.guid);
            if (dayMembers.contains(pick.guid)) tokens.insert(dayMembers.at(pick.guid));
            if (dungeonMembers.contains(pick.guid))
            {
                dungeon = dungeonMembers.at(pick.guid);
                overlap.push_back(pick.guid);
            }
        }
        if (resume && picks != resume->picks)
            return {"The guild lineup changed before the day activity released"};
        if (!tokens.empty() || !dungeon.empty())
        {
            auto identity = Realm::Identity(HumanGuid());
            if (!identity) return {"Your session changed before the day activity released"};
            auto& realm = Realm::RealmModule::Instance();
            PendingAdd request{size, NowUnixMs() + 30000, *identity, realm.BodyGeneration(HumanGuid()),
                realm.Epoch(), LeeroyModule::Instance().Bridge().ConnectionSerial(),
                human->GetMap()->GetDifficulty(), GroupMembers(human), roster, picks, {}, tokens, dungeon, overlap};
            for (auto guid : picks)
            {
                auto current = Realm::Identity(guid, true);
                if (!current || !current->player) return {"A guild member became unavailable"};
                request.bodies.emplace(guid, std::pair{*current, realm.BodyGeneration(guid)});
            }
            ReplaceDayAddWaiter(pendingAdd, plan, std::optional{std::move(request)});
            Realm::CancelPreparedDungeon(picks);
            for (auto const& token : tokens) Realm::RevokeDay(token, "guild_add");
            if (!dungeon.empty()) StopMemberDungeon(dungeon,true);
            return {"Waiting for the selected guild members to finish their day activity"};
        }
    }
    GuildAddCounts added{};
    GuildAddBuffs covered = plan.covered;
    std::uint32_t notBrought = 0;
    std::vector<std::pair<std::uint32_t, std::string>> joined;
    if (!plan.full && !plan.picks.empty())
    {
        bool const created = !group;
        Map* map = human->GetMap();
        std::vector<Player*> arrivals;
        for (auto const& pick : plan.picks)
        {
            // Every fence again at the mutation boundary: each join runs group hooks.
            Player* bot = FindOnline(pick.guid);
            if (!bot || !GuildAddSkipReason(BodyOf(pick.guid, bot, human, guildId, false, &outside, size)).empty())
                continue;
            // His group only once someone can join it, and a raid only once a party is full.
            if (!group && !(group = LeaderGroup(human)))
                break;
            if (GroupHasRealmOwner(group))
                break;
            if (ownerAsk) Realm::CancelPreparedDungeon({pick.guid});
            if (!group->isRaidGroup() && group->GetMembersCount() >= MAXGROUPSIZE)
                group->ConvertToRaid();
            if (group->IsFull() || !group->AddMember(bot))
                continue;
            RaidHabits(bot, human);
            if (map->IsDungeon())
                GrantRaidEntry(bot, map->GetId(), map->GetDifficulty());
            ++added[static_cast<std::size_t>(pick.role)];
            covered |= pick.buffs;
            joined.emplace_back(pick.guid, RoleName(pick.role));
            arrivals.push_back(bot);
        }
        for (std::size_t i = 0; i < arrivals.size(); ++i)
            if (!Bring(arrivals[i], human, i, arrivals.size()))
                ++notBrought;
        // Nobody joined the group made for them: never leave him in a group of one.
        if (created && group && arrivals.empty())
        {
            group->Disband();
            group = nullptr;
        }
    }

    if (!joined.empty())
    {
        if (ownerAsk)
            ReplaceDayAddWaiter(pendingAdd, plan, std::optional<PendingAdd>{});
        std::vector<std::uint32_t> guids;
        for (auto const& [guid, role] : joined)
            guids.push_back(guid);
        // A top-up of the same group keeps what an earlier fill of it followed.
        builtFollowed = (builtGroup == group->GetGUID() && builtFollowed) || GuildAddRosterFollowed(roster, guids);
        builtGroup = group->GetGUID();
        builtSize = size;
        PublishGuildGroup("built", human, group, joined);
    }
    LOG_INFO("module.leeroy", "mod-leeroy: add{} from the guild: {} tanks, {} healers, {} damage joined, {} not brought",
        size, added[0], added[1], added[2], notBrought);
    auto messages = GuildAddMessages(plan, added, notBrought, unavailable);
    if (auto missing = GuildAddMissingLine(plan, added, covered); !missing.empty())
        messages.push_back(std::move(missing));
    return messages;
}

// He took the group he built into an instance, and some of its guild members are saved to another copy of it: the
// core turns them away at the door. They leave his group and the add command fills their places from the guild,
// into his copy only. A body the Realm, training or an offline raid owns is theirs to move and stays.
void SwapSavedElsewhere(Player* human, Group* group)
{
    uint32 const guildId = LeeroyModule::Instance().GuildId();
    std::vector<ObjectGuid> out;
    std::vector<std::string> names;
    for (auto const& slot : group->GetMemberSlots())
    {
        uint32 const guid = slot.guid.GetCounter();
        Player* bot = guid == HumanGuid() ? nullptr : FindOnline(guid);
        if (!bot || bot->GetMap() == human->GetMap())
            continue;
        GuildAddBody const body = BodyOf(guid, bot, human, guildId, true);
        if (body.cast && body.fence.empty() && body.locked)
        {
            out.push_back(slot.guid);
            names.push_back(bot->GetName());
        }
    }
    if (out.empty())
        return;
    ChatHandler handler(human->GetSession());
    handler.PSendSysMessage("{}", GuildAddSwapLine(names));
    // The last removal can disband his group, which deletes it: read it afresh each time.
    for (ObjectGuid const& guid : out)
        if (Group* now = human->GetGroup())
            now->RemoveMember(guid);
    LOG_INFO("module.leeroy", "mod-leeroy: add{} entry took {} members saved to another copy out of his group",
        builtSize, out.size());
    if (!GuildAddSizeRefusal(builtSize, PlaceOf(human->GetMap())).empty())
        return;
    for (auto const& message : Fill(human, builtSize))
        handler.PSendSysMessage("{}", message);
}

LeeroyCommandResult HandleGuildAddRoster(nlohmann::json const& message)
{
    std::string error;
    auto roster = ParseGuildAddRoster(message, error);
    if (!roster)
        return {false, std::move(error)};
    if (auto why = GuildAddRosterRefusal(*roster, NowUnixMs()); !why.empty())
        return {false, std::move(why)};
    postedRoster = std::move(*roster);
    LOG_INFO("module.leeroy", "mod-leeroy: guild_add_roster held ({} members, {} bench)", postedRoster.preferred.size(),
        postedRoster.bench.size());
    return {true, {}};
}

class GuildAddCommandScript : public AllCommandScript
{
public:
    GuildAddCommandScript() : AllCommandScript("LeeroyGuildAddCommandScript", {ALLCOMMANDHOOK_ON_TRY_EXECUTE_COMMAND}) { }

    bool OnTryExecuteCommand(ChatHandler& handler, std::string_view command) override
    {
        Player* invoker = handler.IsConsole() ? nullptr : handler.GetPlayer();
        LeeroyModule& module = LeeroyModule::Instance();
        GuildAddGate gate;
        gate.console = handler.IsConsole();
        gate.enabled = module.Enabled();
        gate.invoker = invoker ? invoker->GetGUID().GetCounter() : 0;
        gate.human = module.HumanGuid();
        gate.guild = module.GuildId();
        if (!gate.console && gate.invoker && gate.invoker == gate.human)
            gate.cast = module.Cast().Guids().size();
        if (!GuildAddIntercepts(gate))
            return true;
        // The core's own resolution of what he typed: its abbreviations, case rules and permissions.
        uint32 const size = ParseGuildAddCommand(Acore::ChatCommands::GetAutoCompletionsFor(handler, command));
        if (!size)
            return true;
        StringWaiver const waiver;   // his own ask: a member he pulled to him is his to add
        for (auto const& message : Fill(invoker, size, nullptr, true))
            handler.PSendSysMessage("{}", message);
        return false; // Never playerbots' addclass bots for him.
    }
};

class GuildAddPlayerScript : public PlayerScript
{
public:
    GuildAddPlayerScript() : PlayerScript("LeeroyGuildAddPlayerScript", {PLAYERHOOK_ON_MAP_CHANGED}) { }

    void OnPlayerMapChanged(Player* player) override
    {
        if (!player || builtGroup.IsEmpty() || !GuildEnabled() || player->GetGUID().GetCounter() != HumanGuid())
            return;
        StringWaiver const waiver;   // his own group, his own ask
        Group* group = player->GetGroup();
        Map* map = player->GetMap();
        if (group && group->GetGUID() == builtGroup && group->IsLeader(player->GetGUID()) && map && map->IsDungeon())
        {
            // A group bigger than this copy is not brought in: the core would send all but the first few home.
            if (auto why = GuildAddEntryRefusal(group->GetMembersCount(), PlaceOf(map)); !why.empty())
                ChatHandler(player->GetSession()).PSendSysMessage("{}", why);
            else
            {
                BringIn(player, group);
                SwapSavedElsewhere(player, group);
            }
            // The swap may have disbanded his group, or the fill made him a new one.
            if (Group* now = player->GetGroup(); now && now->GetGUID() == builtGroup)
                PublishGuildGroup("entered", player, now, {});
        }
    }
};
}

bool GuildAddAwaiting(std::uint32_t guid)
{
    return pendingAdd && pendingAdd->bodies.contains(guid);
}

void TickGuildAddHandoff()
{
    if (!pendingAdd) return;
    auto const& request = *pendingAdd;
    auto& realm = Realm::RealmModule::Instance();
    auto identity = Realm::Identity(HumanGuid());
    if (!identity || !identity->player || !SameLife(*identity, request.human))
    {
        pendingAdd.reset();
        return;
    }
    Player* human = identity->player;
    std::string error;
    auto roster = GuildAddRosterInForce(followRoster, postedRoster, NowUnixMs());
    auto& bridge = LeeroyModule::Instance().Bridge();
    // A disconnected mind is unnecessary for this native player request. A replacement serial expires it.
    if (!GuildEnabled() || (!request.permits.empty() && !Realm::Config().dayPlans) || NowUnixMs() >= request.deadline ||
        (!request.dungeon.empty() && HisFight(human)) || bridge.ConnectionSerial() != request.bridgeSerial || realm.Epoch() != request.epoch || *identity != request.human
        || realm.BodyGeneration(HumanGuid()) != request.humanGeneration || GroupMembers(human) != request.group
        || !human->GetMap() || human->GetMap()->GetDifficulty() != request.difficulty
        || roster.preferred != request.roster.preferred || roster.bench != request.roster.bench
        || roster.untilMs != request.roster.untilMs || !HumanRefusal(human).empty())
        error = "Your guild add request changed before the day activity released";
    for (auto const& [guid, saved] : request.bodies)
    {
        auto current = Realm::Identity(guid, true);
        if (!current || !SameLife(*current, saved.first) || realm.BodyGeneration(guid) != saved.second)
            error = "A selected guild member changed before the day activity released";
    }
    if (error.empty() && !request.dungeon.empty() && !DungeonReturned(request.dungeon,request.dungeonMembers)) return;
    if (error.empty() && !request.permits.empty())
    {
        auto progress = Realm::DayGuildAddProgress(request.permits, request.deadline);
        if (progress == Realm::DayHandoff::Unresolved)
            error = "Could not confirm release of the day activity";
        else if (progress == Realm::DayHandoff::Waiting)
            return;
    }
    auto saved = std::move(*pendingAdd);
    pendingAdd.reset(); // Consume before calling group hooks.
    ChatHandler handler(human->GetSession());
    if (!error.empty())
        handler.PSendSysMessage("{}", error);
    else
    {
        StringWaiver const waiver;
        for (auto const& message : Fill(human, saved.size, &saved))
            handler.PSendSysMessage("{}", message);
    }
}

std::string GuildAddJoinRefusal(Player* human, Player* bot, std::string const& dayToken, std::string const& dungeon)
{
    if (!human || !bot || !human->GetMap())
        return "offline";
    if (Group* group = human->GetGroup())
    {
        if (GroupHasRealmOwner(group))
            return "busy:realm_owner";
        for (auto const& slot : group->GetMemberSlots())
            if (OfflineRaidOwns(slot.guid.GetCounter()))
                return "busy:training_owner";
    }
    constexpr uint32 kParty = 5;
    std::vector<GuildAddSave> const outside = human->GetMap()->IsDungeon() ? std::vector<GuildAddSave>{}
        : SavesOf(human->GetGUID());
    auto guid = bot->GetGUID().GetCounter();
    auto body = BodyOf(guid, bot, human, LeeroyModule::Instance().GuildId(), false, &outside, kParty);
    if (!dayToken.empty() && Realm::DayOwnsMember(dayToken, guid))
        PreviewDayBody(body, dayToken, bot);
    if (!dungeon.empty()) PreviewDungeonBody(body,dungeon,guid);
    return GuildAddSkipReason(body);
}

bool GuildAddBring(Player* bot, Player* human) { return Bring(bot, human, 0, 1); }

bool GuildAddMayEnter(Player* bot, Player* human)
{
    Map const* map = human->GetMap();
    return sInstanceSaveMgr->PlayerGetDestinationInstanceId(bot, map->GetId(), map->GetDifficulty())
            == map->GetInstanceId()
        && sMapMgr->PlayerCannotEnter(map->GetId(), bot, false) == Map::CAN_ENTER;
}

void RegisterGuildAddRosterHandler() { RegisterCommand(std::string(kGuildAddRosterType), HandleGuildAddRoster); }

void ReloadGuildAdd() { followRoster = FeatureOn("Leeroy.GuildAdd.FollowRoster", true); }

void AddGuildAddScripts()
{
    new GuildAddCommandScript();
    new GuildAddPlayerScript();
}
}
