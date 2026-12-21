// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "OfflineRaidJob.h"
#include "DcRouteStall.h"
#include "MemberDungeonJob.h"
#include "MemberDungeonReceipts.h"
#include "LeeroyMemberDungeon.h"
#include "GuildAdd.h"
#include "Realm/DayPlans.h"
#include "Realm/RealmPorts.h"
#include "Strings.h"
#include "BotCommands.h"
#include "PlayStyle.h"
#include "GuildPorts.h"
#include "LeeroyOfflineRaidPolicy.h"
#include "LeeroyLeftoverGroupPolicy.h"
#include "LeeroyRaidRecovery.h"
#include "LeeroyBenchmarkLoot.h"
#include "LeeroyIntegrations.h"
#include "LeeroyPinSet.h"
#include "LeeroyTrainingProtocol.h"
#include "TrainingCommands.h"
#include "TrainingRivals.h"
#include "TrainingTap.h"
#include "TrainingBenchmarkLoot.h"
#include "Realm/RealmOwnership.h"
#include "Realm/RealmPvp.h"
#include "LeeroyRealmCleanup.h"

#if !defined(LEEROY_HAS_DUNGEON_CLEAR)
#error "LEEROY_HAS_DUNGEON_CLEAR comes from mod-leeroy.cmake; re-run cmake"
#endif

#if LEEROY_HAS_DUNGEON_CLEAR
#include "AiObjectContext.h"
#include "Battlefield.h"
#include "CharacterCache.h"
#include "Config.h"
#include "BattlefieldMgr.h"
#include "DBCStores.h"
#include "Corpse.h"
#include "Event.h"
#include "Formations.h"
#include "Group.h"
#include "GroupMgr.h"
#include "InstanceSaveMgr.h"
#include "InstanceScript.h"
#include "Log.h"
#include "Map.h"
#include "MapMgr.h"
#include "LFGMgr.h"
#include "ScriptMgr.h"
#include "ObjectMgr.h"
#include "PlayerbotAI.h"
#include "Playerbots.h"
#include "RandomPlayerbotMgr.h"
#include "WorldSession.h"

#include "Ai/Dungeon/DungeonClear/Action/DcActionShared.h"
#include "Ai/Dungeon/DungeonClear/Data/DungeonBossInfo.h"
#include "Ai/Dungeon/DungeonClear/Settings/DcSettings.h"
#include "Ai/Dungeon/DungeonClear/Util/DcLeaderSignal.h"
#include "Ai/Dungeon/DungeonClear/Util/DcRun.h"
#include "Ai/Dungeon/DungeonClear/Value/DungeonBossesValue.h"
#include "DcStrategyGate.h"
#include "TestRun/DcTestDriver.h"
#include "TestRun/DcTestRunManager.h"
#include "Util/DcDungeonAccess.h"
#include "Util/DcPlayerbotsConfig.h"

#include <algorithm>
#include <cmath>
#include <memory>
#include <map>
#include <limits>
#include <set>
#include <vector>
#endif

#include <string>
#include <utility>
#include <random>
#include <sstream>
#include <iomanip>

namespace Leeroy::Guild
{
namespace
{
LeeroyCommandResult Fail(std::string reason) { return {false, std::move(reason)}; }

Training::CleanupReceipts& CleanupProofs()
{
    static Training::CleanupReceipts receipts([]
    {
        try
        {
            std::random_device random;
            std::ostringstream nonce;
            for (unsigned i = 0; i != 4; ++i)
                nonce << std::hex << std::setw(8) << std::setfill('0') << static_cast<std::uint32_t>(random());
            return nonce.str();
        }
        catch (...) { return std::string{}; } // No weak time/connection fallback permits training admission.
    }());
    return receipts;
}

#if LEEROY_HAS_DUNGEON_CLEAR
constexpr uint32 GroupingMs = 10000;
constexpr uint32 SetupMs = 60000;
constexpr uint32 RestartSettleMs = 20000;
constexpr uint32 CleanupMs = 60000;

enum class Stage { Grouping, Teleporting, Starting, Running, Restarting, TearingDown };

char const* Name(Stage stage)
{
    switch (stage)
    {
        case Stage::Grouping: return "grouping";
        case Stage::Teleporting: return "teleporting";
        case Stage::Starting: return "starting";
        case Stage::Running: return "running";
        case Stage::Restarting: return "restarting";
        case Stage::TearingDown: return "tearing_down";
    }
    return "unknown";
}

struct Member
{
    uint32 guid;
    WorldLocation origin;
    Difficulty originalDifficulty;
    bool originalLeaderFlag = false;
    Difficulty originalDungeonDifficulty = DUNGEON_DIFFICULTY_NORMAL;
    bool changed = false;
    bool masterAssigned = false;
    bool masterReleased = false, journalRestored = false;
    RaidFinalReset finalReset{};
    bool moved = false;
    bool heroicEntryPending = false;
    bool restartIssued = false;
    bool restartDropped = false;
    bool returnIssued = false;
    bool finished = false;
    bool handbackProved = false;
    bool cleanupNoted = false;
    bool abandoned = false;
    uint32 returnRetryAt = 0;
    uint32 masterRepairs = 0;
    uint32 strayReturns = 0;
    bool strayExhausted = false;
    bool entryHeld = false;              // its AI is held where it stands until it is sent (KeepEntryHolds)
    bool removedByJob = false;           // the teardown took it out of the group itself (HandbackLost)
    std::optional<uint32> lostSince{};   // the stage time it first failed the ownership proof (LostFor)
    OfflineRecall recall{};
};

struct Job
{
    OfflineRaidCmd command;
    RaidJobMode mode = RaidJobMode::Offline;
    std::vector<uint32> bosses;
    std::map<uint32, RaidBodyLease> bodies;
    RaidBodyLease driverBody;
    RaidCleanupTerminal terminal;
    OfflineRaidLimits limits{};
    JobEvent event;
    AreaTriggerTeleport entrance;
    Difficulty difficulty = RAID_DIFFICULTY_10MAN_NORMAL;
    ObjectGuid group, driver;
    uint32 human = 0;
    uint32 guild = 0;
    uint8 team = 0;
    uint64 trainingToken = 0;
    uint64 rewardToken = 0;
    bool pinsInstalled = false, registered = false;
    bool rewardBound = false, groupReleased = false;
    std::vector<Member> members;
    std::vector<uint8> previousBossStates;
#if defined(DOJO_OFFLINE_ACCEPTANCE) && DOJO_OFFLINE_ACCEPTANCE
    std::vector<uint8> dojoPreparedBossStates;
#endif
    std::vector<uint32> bossWipes;
    uint32 dcPasses = 0, dcPassCheckMs = 0;
    uint32 elapsed = 0, stageElapsed = 0, dcOff = 0, restarts = 0;
    uint32 shortMs = 0, shortEvents = 0;
    FullWipeHold fullWipe{};
    uint32 progressElapsed = 0;
    std::int64_t lastProgressTs = 0;
    OfflineProgressClock noProgress;
    DcPhase dcPhase = DcPhase::Unknown;
    DcHold dcHold{};
    uint32 dcPhaseChanges = 0;
    bool dcRosterChecked = false;
    Stage stage = Stage::Grouping;
    bool announced = false, prepared = false, leaderSent = false, followersSent = false;
    bool dcIssued = false, cleanupFailed = false;
    bool failedReported = false, heldNoted = false;
    uint32 failedAt = 0;
    DungeonReceipt receipt;
    uint64 admissionSerial = 0;
    bool admissionPending = false;
    bool groupCheckpointed = false;
    std::size_t nextGroupMember = 1;
    std::optional<JobEvent> pendingTerminal;
    DungeonReturnProof dungeonReturn;
    bool waitOverrideInstalled = false, previousWaitOverride = false, previousWaitValue = false;
    bool trainingSealed = false, trainingRestored = false, trainingTouched = false, proofPublished = false;
    bool releasing = false; // A member heroic giving its slot back: it may end its own training registration.
    uint32 disbandedAt = 0; // stageElapsed when the teardown disbanded its group.
    bool handbackHoldNoted = false;
    std::string terminalReason, terminalState = "done";
};

// World-thread only. Store identifiers and value snapshots; every Player/Group is resolved anew on each tick.
std::unique_ptr<Job> active;
std::string lastFinishedOffline;
#if defined(DOJO_OFFLINE_ACCEPTANCE) && DOJO_OFFLINE_ACCEPTANCE
nlohmann::json dojoLastTerminal;
#endif
uint64 nextRewardToken = 1; // Independent of the later instance-bound training-run token.

ObjectGuid Guid(uint32 low) { return ObjectGuid::Create<HighGuid::Player>(low); }
template<class T> std::uintptr_t Identity(T* object) { return reinterpret_cast<std::uintptr_t>(object); }
RaidBodyLease Lease(Player* player)
{
    return {Identity(player), Identity(GET_PLAYERBOT_AI(player)), Identity(player->GetSession())};
}
bool SameBody(RaidBodyLease const& body, Player* player)
{
    return player && body.Matches(Identity(player), Identity(GET_PLAYERBOT_AI(player)), Identity(player->GetSession()));
}

bool HumanConnected(uint32 low)
{
    Player* player = low ? ObjectAccessor::FindConnectedPlayer(Guid(low)) : nullptr;
    return player && player->GetSession(); // A worldport is still an online human.
}

std::vector<uint32> Requested(OfflineRaidCmd const& cmd)
{
    std::vector<uint32> out{cmd.leaderGuid};
    out.insert(out.end(), cmd.members.begin(), cmd.members.end());
    return out;
}

bool Contains(Job const& job, uint32 low)
{
    return std::any_of(job.members.begin(), job.members.end(), [low](Member const& member)
    {
        return member.guid == low;
    });
}

bool Benchmark(Job const& job) { return job.mode == RaidJobMode::Benchmark; }
bool Dungeon(Job const& job) { return job.mode == RaidJobMode::MemberDungeon; }

bool Controlled(Job const& job, Player* player)
{
    if (!player || !GET_PLAYERBOT_AI(player) || IsSelfBot(player)
        || player->GetGUID().GetCounter() == job.human || player->GetGUID().GetCounter() == HumanGuid()
        || DcTestRunManager::Instance().IsReserved(player->GetGUID())) return false;
    auto body = job.bodies.find(player->GetGUID().GetCounter());
    if (body == job.bodies.end() || !SameBody(body->second, player)
        || !player->GetSession() || player->GetSession()->IsLoggingOut()) return false;
    auto guid = player->GetGUID().GetCounter();
    if (Dungeon(job) && (!Realm::IsOnRandomBotAccount(guid) || player->GetGuildId() != job.guild)) return false;
    return Benchmark(job) ? Training::RivalIdentity(player) && player->GetLevel() >= 80
        && player->GetTeamId() == job.team : IsCast(guid);
}

Group* FindGroup(Job const& job)
{
    return job.group ? sGroupMgr->GetGroupByGUID(job.group.GetCounter()) : nullptr;
}

bool OwnsGroup(Job const& job, Group const* group, bool complete = true)
{
    if (!group || group->GetGUID() != job.group || group->isRaidGroup() == Dungeon(job)
        || group->isLFGGroup() || group->isBGGroup() || group->isBFGroup())
        return false;
    if ((Benchmark(job) || Dungeon(job)) && complete && group->GetMembersCount() != job.members.size()) return false;
    for (auto const& slot : group->GetMemberSlots())
    {
        if ((!Benchmark(job) && !IsCast(slot.guid.GetCounter())) || !Contains(job, slot.guid.GetCounter())
            || DcTestRunManager::Instance().IsReserved(slot.guid))
            return false;
        auto const member = std::find_if(job.members.begin(), job.members.end(), [&slot](Member const& candidate)
        {
            return candidate.guid == slot.guid.GetCounter();
        });
        if (Benchmark(job) && !Controlled(job, FindOnline(slot.guid.GetCounter()))) return false;
        if (Player* player = FindOnline(slot.guid.GetCounter()); player && member->masterAssigned)
        {
            PlayerbotAI* ai = GET_PLAYERBOT_AI(player);
            if (!Controlled(job, player) || !ai || IsSelfBot(player)
                || (ai->GetMaster() && Identity(ai->GetMaster()) != job.driverBody.player)
                || (Benchmark(job) && (!ai->GetMaster() || Training::DummyTrialOwns(member->guid))))
                return false;
        }
    }
    return true;
}

bool Controlled(Player* player)
{
    return player && IsCast(player->GetGUID().GetCounter()) && GET_PLAYERBOT_AI(player) && !IsSelfBot(player)
        && !DcTestRunManager::Instance().IsReserved(player->GetGUID());
}

bool InJobGroup(Job const& job, Player* player)
{
    return Controlled(job, player) && player->GetGroup() && player->GetGroup()->GetGUID() == job.group;
}

RunBody ReadRunBody(Job const& job, Player* player, bool inJobGroup)
{
    RunBody body;
    body.inJobGroup = inJobGroup;
    if (!player) return body;
    body.inWorld = player->IsInWorld();
    body.teleportNear = player->IsBeingTeleportedNear();
    body.worldport = player->IsBeingTeleportedFar();
    body.sameMap = player->GetMapId() == job.command.mapId;
    body.sameCopy = player->GetInstanceId() == job.event.instanceId;
    return body;
}

// No teleport of any kind pending: ownership proofs, setup gates and body changes use this.
bool Present(Job const& job, Player* player)
{
    return InJobGroup(job, player) && player->IsInWorld() && !player->IsBeingTeleported()
        && player->GetMapId() == job.command.mapId && player->GetInstanceId() == job.event.instanceId;
}

// What the running raid's roster, leader and recall rules count: a member moving within the copy (a near
// teleport) is still inside it (InsideRunInstance).
bool Inside(Job const& job, Player* player)
{
    return InsideRunInstance(ReadRunBody(job, player, InJobGroup(job, player)));
}

// In a dungeon, or teleporting into one.
bool BodyInInstance(uint32 low)
{
    Player* player = ObjectAccessor::FindConnectedPlayer(Guid(low));
    if (!player) return false;
    MapEntry const* destination = player->IsBeingTeleported()
        ? sMapStore.LookupEntry(player->GetTeleportDest().GetMapId()) : nullptr;
    return (player->IsInWorld() && player->GetMap()->IsDungeon()) || (destination && destination->IsDungeon());
}

std::string InstanceConflict(OfflineRaidCmd const& cmd)
{
    for (uint32 low : Requested(cmd))
        if (BodyInInstance(low))
            return "in_instance:" + std::to_string(low);
    return {};
}

std::string Unusable(Player* player, std::string const& dayToken = {})
{
    if (!player)
        return "offline";
    if (!Controlled(player))
        return "not_available";
    if (player->InBattleground() || player->InBattlegroundQueue())
        return "in_bg";
    if (player->isDead() || player->HasPlayerFlag(PLAYER_FLAGS_GHOST))
        return "dead";
    if (player->IsInFlight() || player->GetTransport() || player->GetVehicle())
        return "in_flight";
    if (player->GetGroup() && (player->GetGroup()->isLFGGroup() || player->GetGroup()->isBGGroup()
        || player->GetGroup()->isBFGroup()))
        return "in_lfg";
    bool dayMoving = !dayToken.empty() && Realm::DayMoving(dayToken, player);
    if ((player->IsBeingTeleported() && !dayMoving) || player->HasPendingBind())
        return "teleporting";
    auto map = player->FindMap();
    if ((!map && !dayMoving) || (map && map->IsDungeon()))
        return "in_instance";
    if (player->IsInCombat() && (dayToken.empty() || !Realm::DayDueling(dayToken,
        Realm::RealmModule::Instance().Holder(player->GetGUID().GetCounter()), player)))
        return "in_combat";
    return {};
}

// Every requested body an offline start or setup cannot use now, with its code (OfflineBodyCode), in request
// order. A refusal for one body carries them all, so the mind replans without every one of them at once.
std::vector<std::pair<uint32, std::string>> UnavailableRoster(OfflineRaidCmd const& cmd,
    Realm::DayOwnerCheck const* check)
{
    std::vector<OfflineBodyFacts> bodies;
    for (uint32 low : Requested(cmd))
    {
        auto token = check ? check->Token(low) : std::string{};
        Player* player = FindOnline(low);
        if (!player && !token.empty()) player = ObjectAccessor::FindConnectedPlayer(Realm::PlayerGuid(low));
        OfflineBodyFacts body;
        body.guid = low;
        body.realmOwner = Realm::RealmOwns(low) && token.empty();
        body.realmGroup = player && GroupHasRealmOwner(player->GetGroup());
        body.dummyTrial = Training::DummyTrialOwns(low);
        body.stringStay = StringStayHeld(low);
        body.notCast = low == HumanGuid() || !IsCast(low);
        body.inInstance = BodyInInstance(low);
        if (!body.notCast) body.unusable = Unusable(player, token);
        bodies.push_back(std::move(body));
    }
    return OfflineUnavailable(bodies);
}

// An offline start refused for a roster body: the ack lists every unavailable roster member too.
LeeroyCommandResult RefuseRoster(std::string reason, RaidJobMode mode, OfflineRaidCmd const& cmd,
    Realm::DayOwnerCheck const* check)
{
    LeeroyCommandResult result{false, std::move(reason)};
    if (mode == RaidJobMode::Offline) result.unavailable = UnavailableRoster(cmd, check);
    return result;
}

// A setup failure for one body, before any was examined: the failed job's skipped members are every unavailable
// roster member, as a start refusal's list is.
void ReportUnavailable(Job& job)
{
    if (job.mode == RaidJobMode::Offline && job.event.skipped.empty() && job.members.empty())
        job.event.skipped = UnavailableRoster(job.command, nullptr);
}

RecallPvp ReadRecallPvp(Player* player);
bool AtOrigin(Member const& member, Player* player);

// Reserves never preempt another activity or its group. Their original bodies are
// captured at admission and checked again immediately before group creation.
std::string ReserveRefusal(uint32 guid, Player* player, uint32 team)
{
    if (guid == HumanGuid() || !IsCast(guid)) return "not_cast";
    if (Realm::RealmOwns(guid) || !Realm::DayForMember(guid).empty()
        || Realm::HasPreparedOwner(guid) || GuildAddAwaiting(guid)
        || (player && GroupHasRealmOwner(player->GetGroup()))) return "busy:realm_owner";
    if (Training::DummyTrialOwns(guid) || Training::TrainingDcOwns(guid)
        || Training::TrainingCleanupPending() || Training::HasTrainingJournal(guid)
        || HasPendingBotCommands({guid}) || DungeonRecoveryConflicts({guid}, false)) return "busy:owner";
    if (StringStayHeld(guid)) return "busy:string";
    if (auto reason = Unusable(player); !reason.empty()) return reason;
    if (player->GetGroup()) return "in_group";
    if (player->GetTeamId() != team || player->GetLevel() < 80 || player->GetOriginalGroup()
        || player->GetGroupInvite() || player->GetTradeData()) return "not_available";
    if (RecallPvpBusy(ReadRecallPvp(player))) return "in_pvp";
    return {};
}

std::string DungeonBodyRefusal(Player* bot, uint32 low, uint32 team, Realm::DayOwnerCheck const* check)
{
    auto token = check ? check->Token(low) : std::string{};
    if (GuildAddAwaiting(low) || Realm::HasPreparedOwner(low)) return "owner_waiting";
    if (Realm::RealmOwns(low) && token.empty()) return "busy:realm_owner";
    if (Training::TrainingDcOwns(low) || Training::TrainingCleanupPending() ||
        Training::HasTrainingJournal(low) || Training::DummyTrialOwns(low) || HasPendingBotCommands({low}))
        return "busy:training_owner";
    if (!Realm::DayForMember(low).empty() && token.empty()) return "busy:day";
    if (auto reason = Unusable(bot, token); !reason.empty()) return reason;
    if (!bot->GetSession() || bot->GetSession()->IsLoggingOut() || bot->IsGameMaster() || bot->GetLevel() != 80 ||
        bot->GetTeamId() != team || bot->GetGuildId() != LeeroyModule::Instance().GuildId() ||
        bot->GetGroup() || bot->GetOriginalGroup() || bot->GetGroupInvite() || GET_PLAYERBOT_AI(bot)->GetMaster() ||
        bot->GetTradeData() || !sRandomPlayerbotMgr.IsPinned(low) || !Realm::IsOnRandomBotAccount(low)) return "not_available";
    auto pvp = ReadRecallPvp(bot);
    if (pvp.duel && !token.empty() && Realm::DayDueling(token, Realm::RealmModule::Instance().Holder(low), bot))
        pvp.duel = false;
    auto lfg = sLFGMgr->GetState(bot->GetGUID());
    if (RecallPvpBusy(pvp) || (lfg != lfg::LFG_STATE_NONE && lfg != lfg::LFG_STATE_RAIDBROWSER)) return "in_pvp_or_lfg";
    if (!Training::RivalBindingsSafe(bot, MemberDungeonMap)) return "foreign_bind";
    auto const* entry = sMapStore.LookupEntry(MemberDungeonMap);
    auto const* difficulty = GetMapDifficultyData(MemberDungeonMap, DUNGEON_DIFFICULTY_HEROIC);
    auto const* instance = sObjectMgr->GetInstanceTemplate(MemberDungeonMap);
    if (!entry || !difficulty || !instance || !bot->CheckInstanceCount(0) ||
        !sScriptMgr->OnPlayerCanEnterMap(bot, entry, instance, difficulty, false) ||
        !bot->Satisfy(sObjectMgr->GetAccessRequirement(MemberDungeonMap, DUNGEON_DIFFICULTY_HEROIC), MemberDungeonMap) ||
        sInstanceSaveMgr->PlayerGetDestinationInstanceId(bot, MemberDungeonMap, DUNGEON_DIFFICULTY_HEROIC))
        return "entry_refused";
    return {};
}

std::string CheckDungeonParty(OfflineRaidCmd const& cmd, uint32 team, Realm::DayOwnerCheck const* check)
{
    std::vector<DungeonCandidate> party;
    for (auto low : Requested(cmd))
    {
        auto* bot = FindOnline(low);
        if (!bot && check && !check->Token(low).empty()) bot = ObjectAccessor::FindConnectedPlayer(Guid(low));
        auto refusal = DungeonBodyRefusal(bot, low, team, check);
        if (!refusal.empty()) return refusal + ":" + std::to_string(low);
        auto role = PlayerbotAI::IsTank(bot, true) ? GuildAddRole::Tank :
            PlayerbotAI::IsHeal(bot, true) ? GuildAddRole::Healer : GuildAddRole::Damage;
        party.push_back({low, role, {}});
    }
    return MemberDungeonAdmission(cmd.mapId, cmd.leaderGuid, party, false, false);
}

void Enter(Job& job, Stage stage)
{
    job.stage = stage;
    job.stageElapsed = 0;
    job.announced = false;
    if (stage == Stage::Running)
    {
        // The end-of-tick heartbeat publishes before the first Running tick reads dungeon-clear:
        // a restart must not report its pre-restart phase (usually off) or carry its hold.
        job.dcPhase = DcPhase::Unknown;
        job.dcHold = {};
        job.shortMs = 0;
        job.fullWipe = {};
    }
}

// Live 87ab1cfe: a body still walking at grouping was more than 5 yd from its origin 1.5 s later, and its entry was
// refused. A member heroic holds its unsent bodies where they stand from the tick their origins are recorded, stops
// again any it finds moving, and lets a body go the moment it fights, dies, rides or is on its way, and every body on
// the job's first tick after setup ends, so no AI is ever left delayed.
void KeepEntryHolds(Job& job)
{
    if (!Dungeon(job)) return;
    // Review r2 N2: a stalled receipt write keeps the tick from reaching the stage's own SetupMs check; the holds end
    // at that bound anyway.
    bool const settingUp = (job.stage == Stage::Grouping || job.stage == Stage::Teleporting)
        && job.stageElapsed < SetupMs;
    for (Member& member : job.members)
    {
        Player* player = FindOnline(member.guid);
        PlayerbotAI* ai = player ? GET_PLAYERBOT_AI(player) : nullptr;
        // Review r1 I1: from the tick Grouping records its origin, untouched and groupless as admission took it.
        bool const ours = ai && EntryHoldOwns(Controlled(job, player), InJobGroup(job, player), member.changed,
            player->GetGroup() != nullptr);
        bool const riding = ours && (player->IsInFlight() || player->GetTransport() || player->GetVehicle());
        switch (DecideEntryHold(true, settingUp && ours, member.moved, ours && player->IsInCombat(),
            ours && player->IsAlive(), ours && player->IsBeingTeleported(), riding, member.entryHeld))
        {
            case EntryHold::Hold:
                if (EntryHoldStops(member.entryHeld, player->isMoving()))
                {
                    player->StopMoving();
                    player->GetMotionMaster()->Clear();
                }
                ai->SetNextCheckDelay(EntryHoldMs);
                member.entryHeld = true;
                break;
            case EntryHold::Release:
                if (ai) ai->SetNextCheckDelay(0);
                member.entryHeld = false;
                break;
            case EntryHold::None:
                break;
        }
    }
}

void Stop(Job& job, std::string reason, bool failed = false)
{
    if (job.stage == Stage::TearingDown)
        return;
    job.terminalReason = std::move(reason);
    job.terminalState = failed ? "failed" : "done";
    LOG_INFO("module.leeroy", "leeroy: raid {} stopping: {} elapsed_ms={} instance={}",
        job.event.id, job.terminalReason, job.elapsed, job.event.instanceId);
    if (job.rewardToken) Training::BenchmarkRewards().Returning(job.rewardToken);
    job.trainingSealed = true;
    CleanupProofs().Seal(job.event.trainingRun);
    Enter(job, Stage::TearingDown);
}

bool AwaitDungeonPersistence(Job& job)
{
    auto const persistence = PollDungeonReceipt(job.receipt);
    if (persistence == DungeonPersistence::Pending) return false;
    if (persistence == DungeonPersistence::Failed)
    {
        if (!job.receipt.revision)
        {
            // No body operation was admitted before the first persisted row.
            LeeroyModule::Instance().Bridge().Reply(job.admissionSerial,
                EncodeAck(NowUnixMs(),job.event.id,false,"dungeon_receipt_unavailable"));
            active.reset();
            return false;
        }
        Stop(job,"receipt_unavailable",true);
        return false;
    }
    if (job.admissionPending)
    {
        job.admissionPending = false;
        if (!LeeroyModule::Instance().Bridge().Reply(job.admissionSerial,
            EncodeAck(NowUnixMs(),job.event.id,true,{})))
            Stop(job,"link_changed",true); // Durable receipt, untouched bodies; reconcile by exact ID.
    }
    return true;
}

bool Checkpoint(Job& job, std::string const& effect, uint32 actor = 0)
{
    if (!Dungeon(job)) return true;
    // The first mutation is group creation. A rejected partial roster never writes a partial undo manifest.
    if (effect != "create_group" && DungeonBeforeMutation(job.receipt.data)) return true;
    auto data = job.receipt.data;
    data["stage"] = Name(job.stage);
    data["effect"] = effect;
    data["actor"] = actor;
    data["group"] = job.group.GetCounter();
    data["driver"] = job.driver.GetCounter();
    data["instance"] = job.event.instanceId;
    data["kills"] = job.event.kills;
    data["wipes"] = job.event.wipes;
    data["bodies"] = nlohmann::json::array();
    for (auto const& m : job.members)
        data["bodies"].push_back({{"guid",m.guid},{"map",m.origin.GetMapId()},{"x",m.origin.GetPositionX()},
            {"y",m.origin.GetPositionY()},{"z",m.origin.GetPositionZ()},{"o",m.origin.GetOrientation()},
            {"raid",m.originalDifficulty},{"dungeon",m.originalDungeonDifficulty},{"leader",m.originalLeaderFlag},
            {"changed",m.changed},{"moved",m.moved},{"returned",m.handbackProved},{"abandoned",m.abandoned}});
    if (effect == "disband") AuthorizeDungeonReturn(data);
    if (SaveDungeonReceipt(job.receipt, data)) return true;
    if (!DungeonReceiptPending(job.receipt.id)) Stop(job, "receipt_unavailable", true);
    return false;
}

void SetupFailure(Job& job, std::string reason)
{
    Stop(job, "setup:" + std::string(Name(job.stage)) + ":" + reason, true);
}

std::optional<bool> BossEngaged(Job const& job)
{
    auto* map = job.event.instanceId ? sMapMgr->FindMap(job.command.mapId, job.event.instanceId) : nullptr;
    auto* instanceMap = map ? map->ToInstanceMap() : nullptr;
    auto* instance = instanceMap ? instanceMap->GetInstanceScript() : nullptr;
    if (!instance || !instance->GetEncounterCount() || instance->GetEncounterCount() > 1024)
        return std::nullopt;
    for (uint32 i = 0; i < instance->GetEncounterCount(); ++i)
        if (instance->GetBossState(i) == IN_PROGRESS) return true;
    return false;
}

void Progress(Job& job)
{
    if (job.terminal.Reported()) return;
    job.event.state = "progress";
    job.event.stage = Name(job.stage);
    job.event.reason = job.stage == Stage::TearingDown ? job.terminalReason : std::string{};
    if (!Benchmark(job) && job.stage == Stage::Running)
    {
        uint32 inside = 0;
        for (auto const& member : job.members)
            if (InsideRunInstance(ReadRunBody(job, FindOnline(member.guid), true))) ++inside;
        job.event.membersInInstance = inside;
        job.event.lastProgressTs = job.lastProgressTs;
        job.event.bossEngaged = BossEngaged(job);
        job.event.dcState = DcPhaseCode(job.dcPhase);
    }
    else
    {
        job.event.membersInInstance.reset();
        job.event.lastProgressTs.reset();
        job.event.bossEngaged.reset();
        job.event.dcState.reset();
    }
    if (Dungeon(job) && !Checkpoint(job, "observe")) return;
    PublishJob(job.event);
    job.announced = true;
    job.progressElapsed = 0;
}

Player* Driver(Job const& job)
{
    Player* driver = DcTestDriver::Get();
    return driver && driver->GetGUID() == job.driver
        && SameBody(job.driverBody, driver) && !driver->GetSession()->IsLoggingOut() ? driver : nullptr;
}

void RaidStrategies(Job const& job, Player* player, PlayerbotAI* ai)
{
    ai->ChangeStrategy("-follow", BOT_STATE_NON_COMBAT);
    ai->ChangeStrategy("-follow", BOT_STATE_COMBAT);
    if (!PlayerbotAI::IsTank(player, true) && !PlayerbotAI::IsHeal(player, true))
    {
        ai->ChangeStrategy("+wait for attack", BOT_STATE_COMBAT);
        ai->GetAiObjectContext()->GetValue<uint8>("wait for attack time")->Set(4);
    }
    // Benchmark corpses are never opened by the ordinary noncombat loot strategy.
    if (Benchmark(job)) ai->ChangeStrategy("-loot", BOT_STATE_NON_COMBAT);
}

void ApplyRaidHabits(Job const& job, Player* player, Player* driver)
{
    PlayStyle::Restore(player);
    PlayerbotAI* ai = GET_PLAYERBOT_AI(player);
    ai->SetMaster(driver);
    ai->ResetStrategies();
    Training::JournalReset(player->GetGUID().GetCounter());
    auto* formation = static_cast<FormationValue*>(ai->GetAiObjectContext()->GetValue<Formation*>("formation"));
    if (formation)
        formation->Load("arrow");
    RaidStrategies(job, player, ai);
    PlayStyle::Forget(player->GetGUID().GetCounter());
}

// Every tick, every stage: playerbots' stock ResetAiAction (an empty group list,
// which removing a member from its old group at Grouping sends, or a leader change)
// clears a master outside the bot's group, and the driver never joins the raid.
// A masterless member is unprotected from an arena captain's gather and fails the
// teardown ownership proof, so put the driver back while this job still holds the
// body (as DcTestRunJob::ReassertMaster does), and the raid habits the reset dropped.
void ReassertMasters(Job& job)
{
    Player* driver = Driver(job);
    for (Member& member : job.members)
    {
        Player* player = FindOnline(member.guid);
        PlayerbotAI* ai = player ? GET_PLAYERBOT_AI(player) : nullptr;
        MasterFacts facts;
        facts.driver = driver != nullptr;
        facts.assigned = member.masterAssigned;
        facts.released = member.masterReleased || member.finished;
        facts.sameBody = ai && Controlled(job, player);
        facts.inJobGroup = facts.sameBody && player->GetGroup() && player->GetGroup()->GetGUID() == job.group;
        facts.masterIsDriver = ai && Identity(ai->GetMaster()) == job.driverBody.player;
        facts.masterEmpty = ai && !ai->GetMaster();
        facts.foreignLease = Realm::RealmOwns(member.guid) || Training::DummyTrialOwns(member.guid);
        if (Dungeon(job) && player && !Present(job,player) && (!AtOrigin(member,player) || player->IsInCombat())) continue;
        if (!ReassertDriverMaster(facts)) continue;
        ai->SetMaster(driver);
        RaidStrategies(job, player, ai);
        if (DC_PB_CONFIG(AutoAvoidAoe, autoAvoidAoe) && !ai->HasStrategy("avoid aoe", BOT_STATE_COMBAT))
            ai->ChangeStrategy("+avoid aoe", BOT_STATE_COMBAT); // Stock adds it only with a client master.
        if (player->IsInWorld()) DcStrategyGate::Reconcile(player);
        if (++member.masterRepairs == 1 || member.masterRepairs % 50 == 0)
            LOG_INFO("module.leeroy", "leeroy: raid {} master_reasserted guid={} stage={} repairs={}",
                job.event.id, member.guid, Name(job.stage), member.masterRepairs);
    }
}

void DesignateRaidTank(Group* group, ObjectGuid leader)
{
    if (!group || !group->isRaidGroup()) return;
    for (auto const& slot : group->GetMemberSlots())
        if (slot.guid == leader && (slot.flags & MEMBER_FLAG_MAINTANK)) return;
    // This core clears the unique MT flag even when SetGroupMemberFlag is
    // called with apply=false. Assign it once, never in a per-member loop.
    group->SetGroupMemberFlag(leader, true, MEMBER_FLAG_MAINTANK);
}

void Grouping(Job& job)
{
    if (job.stageElapsed >= GroupingMs)
    {
        SetupFailure(job, "timeout");
        return;
    }
    if (auto const conflict = InstanceConflict(job.command); !conflict.empty())
    {
        ReportUnavailable(job);
        SetupFailure(job, conflict);
        return;
    }
    Player* driver = Driver(job);
    Player* leader = FindOnline(job.command.leaderGuid);
    if (!driver || !leader || !PlayerbotAI::IsTank(leader, true))
    {
        SetupFailure(job, "leader_not_tank");
        return;
    }

    if (Dungeon(job) && !job.group)
        if (auto why = CheckDungeonParty(job.command, job.team, nullptr); !why.empty())
        {
            SetupFailure(job, why);
            return;
        }
    // Removing a requested bot from its old group can promote or disband
    // other members. Check every source group before changing any body.
    for (auto low : Requested(job.command))
    {
        auto* player = FindOnline(low);
        if (Realm::RealmOwns(low) || (player && GroupHasRealmOwner(player->GetGroup())))
        {
            ReportUnavailable(job);
            SetupFailure(job, "busy:realm_owner:" + std::to_string(low));
            return;
        }
    }

    if (Benchmark(job))
    {
        if (!Pins().Owned(kPinOwnerBenchmark).empty())
        {
            SetupFailure(job, "pin_owner_busy");
            return;
        }
        auto requested = Requested(job.command);
        LeeroySetExtraPins(kPinOwnerBenchmark, {requested.begin(), requested.end()}, kPinMute);
        job.pinsInstalled = true;
        LeeroyApplyPins();
        // SetPinnedBots returns the WHOLE accepted union, not this owner's incremental count.
        if (!std::all_of(requested.begin(), requested.end(), [](uint32 guid)
            { return sRandomPlayerbotMgr.IsPinned(guid); }))
        {
            SetupFailure(job, "pin_refused");
            return;
        }
    }

    // Complete the usable-roster preflight before removing anyone from an existing group.
    if (!Dungeon(job) || job.members.empty())
    {
        for (uint32 low : Requested(job.command))
        {
            Player* player = FindOnline(low);
            if (Training::DummyTrialOwns(low) || (Benchmark(job)
                && (!Controlled(job, player) || !Training::RivalAvailable(player, 80, true)
                    || !Training::RivalBindingsSafe(player, job.command.mapId)
                    || player->GetTeamId() != job.team)))
            {
                SetupFailure(job, "not_available:" + std::to_string(low));
                return;
            }
            if (auto const reason = Benchmark(job) ? std::string{} : Unusable(player); !reason.empty())
            {
                job.event.skipped.emplace_back(low, reason);
                continue;
            }
            if (!Controlled(job, player))
            {
                job.event.skipped.emplace_back(low, "session_changed");
                continue;
            }
            job.members.push_back({low, WorldLocation(player->GetMapId(), player->GetPosition()),
                                   player->GetRaidDifficulty()});
            job.members.back().originalLeaderFlag = player->HasPlayerFlag(PLAYER_FLAGS_GROUP_LEADER);
            job.members.back().originalDungeonDifficulty = player->GetDungeonDifficulty();
        }
    }
    if (job.mode == RaidJobMode::Offline)
    {
        auto reserves = AdmitOfflineReserves(job.command.size, job.command.minMembers, job.members.size(),
            job.command.reserves, [&](uint32 low)
            {
                auto* player = FindOnline(low);
                if (auto reason = ReserveRefusal(low, player, job.team); !reason.empty()) return reason;
                return Controlled(job, player) ? std::string{} : std::string{"session_changed"};
            });
        for (auto const& [guid, reason] : reserves.skipped) job.event.skipped.emplace_back(guid, reason);
        for (auto low : reserves.accepted)
        {
            auto* player = FindOnline(low); // World thread: no await or map tick since the proof above.
            job.members.push_back({low, WorldLocation(player->GetMapId(), player->GetPosition()),
                                   player->GetRaidDifficulty()});
            job.members.back().originalLeaderFlag = player->HasPlayerFlag(PLAYER_FLAGS_GROUP_LEADER);
            job.members.back().originalDungeonDifficulty = player->GetDungeonDifficulty();
            job.command.members.push_back(low); // Ordinary ownership, return and cleanup now own this body.
        }
        if (!reserves.accepted.empty())
            LOG_INFO("module.leeroy", "leeroy: raid {} reserves={} members={} minimum={}", job.event.id,
                reserves.accepted.size(), job.members.size(), job.command.minMembers);
    }
    if (!Contains(job, job.command.leaderGuid) || !Contains(job, job.command.lootMasterGuid)
        || job.members.size() < job.command.minMembers)
    {
        SetupFailure(job, "too_few");
        return;
    }
    if (!Dungeon(job))
        for (auto const& member : job.members)
            job.event.guids.push_back(member.guid);

    if (Realm::RealmOwns(job.command.leaderGuid) || GroupHasRealmOwner(leader->GetGroup()))
    {
        SetupFailure(job, "busy:realm_owner");
        return;
    }
    Group* group = FindGroup(job);
    if (!job.group)
    {
        if (!Checkpoint(job, "create_group", job.command.leaderGuid)) return;
        job.members.front().changed = true;
        if (leader->GetGroup())
            leader->RemoveFromGroup();
        auto created = std::make_unique<Group>();
        if (!created->Create(leader))
        {
            SetupFailure(job, "create_failed");
            return;
        }
        group = created.release();
        sGroupMgr->AddGroup(group);
        job.group = group->GetGUID();
    }
    else if (!OwnsGroup(job,group,false) || group->GetLeaderGUID()!=Guid(job.command.leaderGuid) ||
        group->GetMembersCount()!=job.nextGroupMember ||
        std::any_of(job.members.begin(),job.members.end(),[&](Member const& member)
            { return member.changed && !CanProjectDungeonBody(job.event.id,member.guid); }))
    {
        SetupFailure(job,"group_changed");
        return;
    }
    if (!job.groupCheckpointed)
    {
        if (!Checkpoint(job, "group_created")) return;
        job.groupCheckpointed = true;
    }
    if (Dungeon(job)) group->SetDungeonDifficulty(job.difficulty);
    else group->ConvertToRaid();
    for (std::size_t index = job.nextGroupMember; index < job.members.size(); ++index)
    {
        Member& member = job.members[index];
        Player* player = FindOnline(member.guid);
        if (!player || Realm::RealmOwns(member.guid) || GroupHasRealmOwner(player->GetGroup()))
        {
            SetupFailure(job, "busy:realm_owner:" + std::to_string(member.guid));
            return;
        }
        if (Dungeon(job))
        {
            auto why = DungeonBodyRefusal(player, member.guid, job.team, nullptr);
            if (!why.empty()) { SetupFailure(job, why); return; }
        }
        if (!Checkpoint(job, "add_group", member.guid)) return;
        member.changed = true;
        if (player->GetGroup())
            player->RemoveFromGroup();
        if (!group->AddMember(player))
        {
            SetupFailure(job, "add_failed:" + std::to_string(member.guid));
            return;
        }
        job.nextGroupMember = index + 1;
    }
    if (!Checkpoint(job, "group_formed")) return;
    if (!Dungeon(job))
    {
        group->SetRaidDifficulty(job.difficulty);
        group->SetLootMethod(MASTER_LOOT);
        group->SetLootThreshold(Benchmark(job) ? ITEM_QUALITY_POOR : ITEM_QUALITY_EPIC);
        group->SetMasterLooterGuid(Guid(job.command.lootMasterGuid));
    }
    uint32 subgroup = 0;
    for (Member& member : job.members)
    {
        ObjectGuid const guid = Guid(member.guid);
        if (!Dungeon(job))
        {
            group->ChangeMembersGroup(guid, static_cast<uint8>(subgroup++ % MAX_RAID_SUBGROUPS));
            bool const assistant = std::find(job.command.assistants.begin(), job.command.assistants.end(), member.guid)
                != job.command.assistants.end();
            group->SetGroupMemberFlag(guid, assistant, MEMBER_FLAG_ASSISTANT);
        }
        ApplyRaidHabits(job, FindOnline(member.guid), driver);
        member.masterAssigned = true;
    }
    DesignateRaidTank(group, Guid(job.command.leaderGuid));
    group->SendUpdate();
    if (Benchmark(job))
    {
        if (nextRewardToken == std::numeric_limits<uint64>::max())
        {
            SetupFailure(job, "loot_guard_exhausted");
            return;
        }
        Training::BenchmarkLootScope scope;
        scope.token = nextRewardToken++;
        scope.group = job.group.GetRawValue();
        scope.groupLow = job.group.GetCounter();
        scope.map = job.command.mapId;
        scope.bodies = job.bodies;
        auto token = scope.token;
        if (!Training::BenchmarkRewards().Install(std::move(scope)))
        {
            SetupFailure(job, "loot_guard_unavailable");
            return;
        }
        job.rewardToken = token; // Pending before the first worldport: no destructive action until Bind.
    }
    Enter(job, Stage::Teleporting);
}

void Teleporting(Job& job)
{
    if (job.stageElapsed >= SetupMs)
    {
        SetupFailure(job, "timeout");
        return;
    }
    Group* group = FindGroup(job);
    if (!OwnsGroup(job, group) || group->GetLeaderGUID() != Guid(job.command.leaderGuid))
    {
        SetupFailure(job, "group_changed");
        return;
    }
    if (!job.prepared)
    {
        for (Member const& member : job.members)
        {
            Player* player = FindOnline(member.guid);
            if (!InJobGroup(job, player) || player->IsBeingTeleported())
                return;
            if ((Benchmark(job) || Dungeon(job)) && !Training::RivalBindingsSafe(player, job.command.mapId))
            {
                SetupFailure(job, "foreign_bind:" + std::to_string(member.guid));
                return;
            }
            if (player->GetMap()->IsDungeon())
            {
                SetupFailure(job, "in_instance:" + std::to_string(member.guid));
                return;
            }
            if (!player->CheckInstanceCount(0))
            {
                SetupFailure(job, "instance_limit:" + std::to_string(member.guid));
                return;
            }
        }
        for (Member const& member : job.members)
        {
            Player* player = FindOnline(member.guid);
            if (Dungeon(job)) continue;
            sInstanceSaveMgr->PlayerCreateBoundInstancesMaps(player->GetGUID());
            if (!Benchmark(job))
                for (uint8 difficulty = 0; difficulty < 4; ++difficulty)
                    sInstanceSaveMgr->PlayerUnbindInstance(player->GetGUID(), job.command.mapId,
                        Difficulty(difficulty), true, player);
            DcDungeonAccess::GrantEntry(player, job.command.mapId, job.difficulty);
        }
        job.prepared = true;
    }
    auto const& entrance = job.entrance;
    if (!job.leaderSent)
    {
        Player* leader = FindOnline(job.command.leaderGuid);
        if (!InJobGroup(job, leader) || leader->IsBeingTeleported())
            return;
        if ((Benchmark(job) || Dungeon(job)) && !Training::RivalBindingsSafe(leader, job.command.mapId))
        {
            SetupFailure(job, "foreign_bind:" + std::to_string(job.command.leaderGuid));
            return;
        }
        if (Dungeon(job) && (!DungeonEntrySource(AtOrigin(job.members.front(),leader),leader->IsInCombat(),
            CanProjectDungeonBody(job.event.id,job.command.leaderGuid) && GET_PLAYERBOT_AI(leader)->GetMaster()==Driver(job)) ||
            leader->GetDungeonDifficulty() != job.difficulty ||
            sMapMgr->PlayerCannotEnter(job.command.mapId, leader, false) != Map::CAN_ENTER ||
            sInstanceSaveMgr->PlayerGetDestinationInstanceId(leader, job.command.mapId, job.difficulty)))
        { SetupFailure(job, "entry_refused"); return; }
        if (!Checkpoint(job, "enter_leader", job.command.leaderGuid)) return;
        if (leader->TeleportTo(entrance.target_mapId, entrance.target_X, entrance.target_Y,
            entrance.target_Z, entrance.target_Orientation))
        {
            job.leaderSent = true;
            job.members.front().moved = true;
            job.members.front().heroicEntryPending = Dungeon(job);
        }
        return;
    }
    Player* leader = FindOnline(job.command.leaderGuid);
    if (!InJobGroup(job, leader) || leader->IsBeingTeleported() || leader->GetMapId() != job.command.mapId
        || !leader->GetInstanceId())
        return;
    if (!job.event.instanceId)
        job.event.instanceId = leader->GetInstanceId();
    if (leader->GetInstanceId() != job.event.instanceId || leader->GetMap()->GetDifficulty() != job.difficulty)
    {
        SetupFailure(job, "instance_changed");
        return;
    }
    if (Dungeon(job))
    {
        auto* script = leader->GetInstanceScript();
        if (!script || script->GetEncounterCount() != 4 || script->GetCompletedEncounterMask())
        { SetupFailure(job, "instance_used"); return; }
        auto* human = FindOnline(job.human);
        if (human && human->GetMapId() == job.command.mapId && human->GetInstanceId() == job.event.instanceId)
        { SetupFailure(job, "owner_instance"); return; }
    }
    if (!job.trainingToken && job.event.trainingRun.empty())
    {
        job.trainingToken = Training::MarkJobRun(job.command.leaderGuid);
        if (!job.trainingToken)
        {
            SetupFailure(job, "training_run_unavailable");
            return;
        }
        std::vector<uint32> members;
        for (auto const& member : job.members) members.push_back(member.guid);
        job.event.trainingRun = CleanupProofs().Register(job.event.id, job.trainingToken,
            job.command.leaderGuid, {job.command.mapId, job.event.instanceId, job.guild, job.human, job.group.GetRawValue()},
            std::move(members));
        if (job.event.trainingRun.empty())
        {
            SetupFailure(job, "training_receipt_unavailable");
            return;
        }
        Progress(job); // The first published handle is already bound to the exact native instance/token.
    }
    if (Benchmark(job) && !job.registered)
    {
        auto* instance = leader->GetInstanceScript();
        if (!instance || !instance->GetEncounterCount() || std::any_of(job.bosses.begin(), job.bosses.end(),
            [instance](uint32 boss) { return boss >= instance->GetEncounterCount(); }))
        {
            SetupFailure(job, "bad_bosses");
            return;
        }
        try
        {
            Training::TrainingTap::Instance().RegisterInstance(job.command.mapId, job.event.instanceId, job.bosses);
            job.registered = true;
        }
        catch (...)
        {
            SetupFailure(job, "telemetry_unavailable");
            return;
        }
    }
    if (Benchmark(job) && !job.rewardBound)
    {
        if (!Training::BenchmarkRewards().Bind(job.rewardToken, job.event.instanceId))
        {
            SetupFailure(job, "loot_guard_unavailable");
            return;
        }
        job.rewardBound = true;
    }
    // The leader's completed worldport establishes its bind before any follower resolves a destination copy.
    if (!job.followersSent)
    {
        bool allSent = true;
        for (std::size_t index = 1; index < job.members.size(); ++index)
        {
            Member& member = job.members[index];
            if (member.moved)
                continue;
            Player* player = FindOnline(member.guid);
            if (!InJobGroup(job, player) || player->IsBeingTeleported())
            {
                allSent = false;
                continue;
            }
            if (player->GetMap()->IsDungeon())
            {
                SetupFailure(job, "in_instance:" + std::to_string(member.guid));
                return;
            }
            if ((Benchmark(job) || Dungeon(job)) && !Training::RivalBindingsSafe(player, job.command.mapId,
                job.event.instanceId, job.difficulty))
            {
                SetupFailure(job, "foreign_bind:" + std::to_string(member.guid));
                return;
            }
            if (Dungeon(job) && (!DungeonEntrySource(AtOrigin(member,player),player->IsInCombat(),
                CanProjectDungeonBody(job.event.id,member.guid) && GET_PLAYERBOT_AI(player)->GetMaster()==Driver(job)) ||
                player->GetDungeonDifficulty() != job.difficulty ||
                sInstanceSaveMgr->PlayerGetDestinationInstanceId(player, job.command.mapId, job.difficulty) != job.event.instanceId ||
                sMapMgr->PlayerCannotEnter(job.command.mapId, player, false) != Map::CAN_ENTER))
            { SetupFailure(job, "entry_refused"); return; }
            if (!Checkpoint(job, "enter_follower", member.guid)) return;
            member.moved = player->TeleportTo(entrance.target_mapId, entrance.target_X, entrance.target_Y,
                entrance.target_Z, entrance.target_Orientation);
            member.heroicEntryPending = Dungeon(job) && member.moved;
            allSent = allSent && member.moved;
        }
        job.followersSent = allSent;
    }
    if (job.followersSent && std::all_of(job.members.begin(), job.members.end(), [&job](Member const& member)
        { return Present(job, FindOnline(member.guid)); }))
        Enter(job, Stage::Starting);
}

bool ReadBosses(Job& job, Player* leader, bool baseline)
{
    InstanceScript* instance = leader ? leader->GetInstanceScript() : nullptr;
    if (!instance || !instance->GetEncounterCount() || instance->GetEncounterCount() > 1024)
        return false;
    uint32 const count = instance->GetEncounterCount();
    if (baseline)
    {
        job.lastProgressTs = NowUnixMs();
        job.noProgress.Progress();
        job.previousBossStates.clear();
        job.bossWipes.assign(count, 0);
        for (uint32 index = 0; index < count; ++index)
            job.previousBossStates.push_back(static_cast<uint8>(instance->GetBossState(index)));
        if (!FreshEncounters(job.previousBossStates, instance->GetCompletedEncounterMask()))
        {
            job.previousBossStates.clear();
            return false;
        }
    }
    else if (count != job.previousBossStates.size())
        return false;
    job.event.kills = 0;
    for (uint32 index = 0; index < count; ++index)
    {
        uint8 const current = static_cast<uint8>(instance->GetBossState(index));
        if (BossProgress(job.previousBossStates[index], current))
        {
            job.lastProgressTs = NowUnixMs();
            job.noProgress.Progress();
        }
        if (IsWipe(job.previousBossStates[index], current))
        {
            ++job.bossWipes[index];
            ++job.event.wipes;
        }
        job.previousBossStates[index] = current;
#if defined(DOJO_OFFLINE_ACCEPTANCE) && DOJO_OFFLINE_ACCEPTANCE
        // Prepared frontier prerequisites are fixture setup, never earned kills.
        if (index < job.dojoPreparedBossStates.size() && job.dojoPreparedBossStates[index] == DONE)
            continue;
#endif
        if (EarnedRaidKill(leader->GetMapId(), index, current, instance->GetCompletedEncounterMask()))
            ++job.event.kills;
    }
    return true;
}

bool Enable(Job& job, Player* leader)
{
    Player* driver = Driver(job);
    if (!driver || !Present(job, leader) || !OwnsGroup(job, FindGroup(job))
        || leader->GetGroup()->GetLeaderGUID() != leader->GetGUID()
        || DcLeaderSignal::FindLeaderTank(leader) != leader)
        return false;
    for (Member const& member : job.members)
        if (Player* player = FindOnline(member.guid); Present(job, player))
            DcStrategyGate::Reconcile(player);
    PlayerbotAI* ai = GET_PLAYERBOT_AI(leader);
    if (!job.waitOverrideInstalled)
    {
        job.previousWaitOverride = DcSettings::HasOverride(leader->GetGUID(), "WaitAtBoss");
        job.previousWaitValue = DcSettings::GetBool(leader->GetGUID(), "WaitAtBoss");
        if (!DcSettings::SetOverride(leader->GetGUID(), "WaitAtBoss", 0.0))
        {
            SetupFailure(job, "wait_override_failed");
            return false;
        }
        job.waitOverrideInstalled = true;
    }
    job.dcIssued = true;
    ai->DoSpecificAction("dc on", Event("dc", "", driver), true);
    return DcRun::Of(ai).enabled;
}

void Starting(Job& job)
{
    if (job.stageElapsed >= SetupMs)
    {
        SetupFailure(job, "timeout");
        return;
    }
    Player* leader = FindOnline(job.command.leaderGuid);
    if (!Present(job, leader))
        return;
    if (!OwnsGroup(job, FindGroup(job)) || leader->GetGroup()->GetLeaderGUID() != leader->GetGUID())
    {
        SetupFailure(job, "group_changed");
        return;
    }
    if (job.previousBossStates.empty() && !ReadBosses(job, leader, true))
    {
        SetupFailure(job, "no_fresh_encounters");
        return;
    }
    if (!job.dcRosterChecked)
    {
        // `dc on` refuses a map whose roster is empty on every try (2026-11-11, Trial of the Crusader:
        // setup:starting:timeout after 60 s of "No bosses found for this map").
        if (auto const refusal = DcRosterRefusal(DungeonBossesValue::AllWings(leader).size()); !refusal.empty())
        {
            SetupFailure(job, refusal);
            return;
        }
        job.dcRosterChecked = true;
    }
    if (Enable(job, leader))
        Enter(job, Stage::Running);
}

RecallPvp ReadRecallPvp(Player* player)
{
    RecallPvp pvp;
    auto& wg = pvp.wintergrasp;
    wg.foreignHistory = Realm::RealmPvpForeignWintergraspHistory(player->GetGUID().GetCounter(),
        Identity(player->GetSession()));
    wg.inZone = player->GetZoneId() == 4197;
    wg.inBattlefieldGroup = player->GetGroup() && player->GetGroup()->isBFGroup();
    if (auto* field = sBattlefieldMgr->GetBattlefieldByBattleId(BATTLEFIELD_BATTLEID_WG))
        for (auto team : {TEAM_ALLIANCE, TEAM_HORDE})
        {
            wg.queued = wg.queued || field->GetPlayersQueueSet(team).contains(player->GetGUID());
            wg.invited = wg.invited || field->GetInvitedPlayersMap(team).contains(player->GetGUID());
            wg.inWar = wg.inWar || field->GetPlayersInWarSet(team).contains(player->GetGUID());
        }
    pvp.duel = player->duel != nullptr;
    pvp.battleground = player->InBattleground();
    pvp.battlegroundQueue = player->InBattlegroundQueue();
    pvp.arenaObserved = Realm::RealmPvpArenaObserverOwns(player->GetGUID().GetCounter(), Identity(player->GetSession()));
    return pvp;
}

void RecallStrays(Job& job, Player* leader, uint32 diff)
{
    if (Benchmark(job) || !leader) return;
    PlayerbotAI* leaderAi = GET_PLAYERBOT_AI(leader);
    auto const engaged = BossEngaged(job);
    RecallQuiet quiet;
    quiet.encounterKnown = engaged.has_value();
    quiet.bossEngaged = engaged.value_or(true);
    quiet.driver = Driver(job) != nullptr;
    quiet.realmGroup = GroupHasRealmOwner(FindGroup(job));
    quiet.leaderAi = leaderAi != nullptr;
    quiet.leaderMasterIsDriver = leaderAi && Identity(leaderAi->GetMaster()) == job.driverBody.player;
    quiet.leaderAlive = leader->IsAlive();
    quiet.leaderGhost = leader->HasPlayerFlag(PLAYER_FLAGS_GHOST);
    quiet.leaderCombat = leader->IsInCombat();
    quiet.leaderTransport = leader->GetTransport() != nullptr;
    quiet.leaderVehicle = leader->GetVehicle() != nullptr;
    for (auto const& member : job.members)
        if (auto* player = FindOnline(member.guid); InJobGroup(job, player) && player->IsInCombat())
            quiet.memberCombat = true;
    bool const quietOk = RecallQuietOk(quiet);
    for (auto& member : job.members)
    {
        if (member.guid == job.command.leaderGuid) continue;
        auto* player = FindOnline(member.guid);
        PlayerbotAI* ai = InJobGroup(job, player) ? GET_PLAYERBOT_AI(player) : nullptr;
        bool const owned = ai && member.masterAssigned && !member.masterReleased
            && Identity(ai->GetMaster()) == job.driverBody.player
            && !Realm::RealmOwns(member.guid) && !Training::DummyTrialOwns(member.guid);
        bool const inside = owned && Present(job, player);
        // Never seize a PvP body, resurrect, reset bindings, cross another dungeon,
        // or move a replaced session. The normal inside summon uses this same
        // destination-bind proof before TeleportTo; arrival is checked separately.
        bool safe = false;
        if (quietOk && owned && !inside)
        {
            RecallBody body;
            body.inWorld = player->IsInWorld();
            body.teleporting = player->IsBeingTeleported();
            body.alive = player->IsAlive();
            body.ghost = player->HasPlayerFlag(PLAYER_FLAGS_GHOST);
            body.combat = player->IsInCombat();
            body.flight = player->IsInFlight();
            body.transport = player->GetTransport() != nullptr;
            body.vehicle = player->GetVehicle() != nullptr;
            body.pendingBind = player->HasPendingBind();
            body.inDungeon = body.inWorld && player->GetMap()->IsDungeon();
            if (body.inWorld && !body.inDungeon)
            {
                body.difficultyMatches = player->GetDifficulty(!Dungeon(job)) == job.difficulty;
                body.destinationMatches = sInstanceSaveMgr->PlayerGetDestinationInstanceId(player,
                    job.command.mapId, job.difficulty) == job.event.instanceId;
            }
            safe = RecallSafe(quiet, owned, body, [player] { return ReadRecallPvp(player); });
            if (safe && Dungeon(job)) safe = AtOrigin(member,player) &&
                sMapMgr->PlayerCannotEnter(job.command.mapId,player,false) == Map::CAN_ENTER;
        }
        auto const action = member.recall.Observe(inside, safe, diff);
        if (action == RecallAction::Arrived)
        {
            LOG_INFO("module.leeroy", "leeroy: raid {} stray_returned guid={} attempts={}",
                job.event.id, member.guid, member.recall.attempts);
            Progress(job); // Presence changes are visible, but do not reset the boss-progress watchdog.
        }
        else if (action == RecallAction::Summon)
        {
            auto const& point = job.entrance;
            member.recall.pending = player->TeleportTo(point.target_mapId, point.target_X,
                point.target_Y, point.target_Z, point.target_Orientation);
            member.heroicEntryPending = Dungeon(job) && member.recall.pending;
            LOG_INFO("module.leeroy", "leeroy: raid {} stray_recall guid={} attempt={} sent={}",
                job.event.id, member.guid, member.recall.attempts, member.recall.pending);
        }
    }
}

// Dungeon-clear's next boss (creature entry, as its roster keys them), 0 when it has none.
uint32 DcTargetEntry(Player* leader)
{
    PlayerbotAI* ai = leader ? GET_PLAYERBOT_AI(leader) : nullptr;
    auto* value = ai ? ai->GetAiObjectContext()->GetValue<std::optional<DungeonBossInfo>>(DcKey::NextDungeonBoss)
                     : nullptr;
    std::optional<DungeonBossInfo> const target = value ? value->Get() : std::nullopt;
    return target ? target->entry : 0;
}

// Type `dc skip` for a boss dungeon-clear cannot reach (OfflineDcPassDue), as its own stall message asks a
// player to. Read once a second: dungeon-clear recomputes its target every two.
void PassUnreachableTarget(Job& job, Player* leader, bool enabled, bool paused, std::optional<bool> engaged,
    uint32 diff)
{
    job.dcPassCheckMs = AdvanceElapsed(job.dcPassCheckMs, diff);
    Player* driver = Driver(job);
    if (job.dcPassCheckMs < 1000 || !driver || job.dcPasses >= OfflineDcPassLimit
        || OfflineDcPassEntries(job.command.mapId).empty()) return;
    job.dcPassCheckMs = 0;
    PlayerbotAI* ai = GET_PLAYERBOT_AI(leader);
    auto* value = ai->GetAiObjectContext()->GetValue<std::optional<DungeonBossInfo>>(DcKey::NextDungeonBoss);
    std::optional<DungeonBossInfo> const target = value ? value->Get() : std::nullopt;
    OfflineDcPassFacts facts;
    facts.mapId = job.command.mapId;
    facts.targetEntry = target ? target->entry : 0;
    facts.passes = job.dcPasses;
    facts.enabled = enabled;
    facts.paused = paused;
    facts.leaderCombat = leader->IsInCombat();
    facts.bossEngaged = engaged;
    if (!OfflineDcPassDue(facts)) return;
    ++job.dcPasses;
    ai->DoSpecificAction("dc skip", Event("dc", "", driver), true);
    LOG_INFO("module.leeroy", "leeroy: raid {} dc_passed entry={} passes={} kills={} enabled={}",
        job.event.id, facts.targetEntry, job.dcPasses, job.event.kills, DcRun::Of(ai).enabled);
}

void Running(Job& job, uint32 diff)
{
    Player* leader = FindOnline(job.command.leaderGuid);
    bool const leaderPresent = Inside(job, leader) && OwnsGroup(job, FindGroup(job))
        && leader->GetGroup()->GetLeaderGUID() == leader->GetGUID();
    if (leaderPresent && !ReadBosses(job, leader, false))
    {
        Stop(job, "encounters_changed", true);
        return;
    }
    if (Benchmark(job) && leaderPresent && Training::FrontierReached(job.previousBossStates, job.bosses))
    {
        Stop(job, "frontier");
        return; // TickOfflineRaid immediately enters teardown in this same post-map world tick.
    }
    uint32 present = 0, deadInside = 0;
    for (Member const& member : job.members)
        if (Player* player = FindOnline(member.guid); Inside(job, player))
        {
            ++present;
            if (!player->IsAlive()) ++deadInside;
        }
    bool waitingForReturn = false;
    if (Dungeon(job) && leaderPresent && present < job.members.size())
    {
        for (auto const& m : job.members)
        {
            auto* player = FindOnline(m.guid);
            if (Inside(job, player)) continue;
            if (!InJobGroup(job,player) || !AtOrigin(m,player) ||
                m.recall.absentMs >= OfflineRecallGraceMs + OfflineRecallAttempts * OfflineRecallRetryMs)
            { Stop(job, "member_lost", true); return; }
        }
        waitingForReturn = true;
    }
    bool const enabled = leaderPresent && DcRun::Of(GET_PLAYERBOT_AI(leader)).enabled;
    job.dcOff = enabled ? 0 : AdvanceElapsed(job.dcOff, diff);
    std::string held;
    std::optional<bool> engaged;
    if (!Benchmark(job))
    {
        DcRunState const* run = leaderPresent ? &DcRun::Of(GET_PLAYERBOT_AI(leader)) : nullptr;
        DcPhase const phase = ReadDcPhase(run != nullptr, enabled, run && run->paused,
            run && !run->pausedDoor.IsEmpty(), run && enabled && !run->paused && DcRouteStalled(leader));
        if (phase != job.dcPhase)
        {
            if (++job.dcPhaseChanges <= 20 || job.dcPhaseChanges % 50 == 0)
                LOG_INFO("module.leeroy", "leeroy: raid {} dc_phase={} from={} changes={} kills={}",
                    job.event.id, DcPhaseCode(phase), DcPhaseCode(job.dcPhase), job.dcPhaseChanges, job.event.kills);
            job.dcPhase = phase;
        }
        engaged = BossEngaged(job);
        // The hold counts for one target until real progress (lastProgressTs: a boss engaged, killed or wiped).
        // The target is read only while held: that is when the time counts.
        bool const holding = phase == DcPhase::Door || phase == DcPhase::Paused || phase == DcPhase::Stalled;
        held = job.dcHold.Observe(phase, engaged, diff, holding ? DcTargetEntry(leader) : 0, job.lastProgressTs);
        // Nobody inside is alive to run dungeon-clear's rez recovery or wipe regroup: switch it off, and the
        // dc_stopped restart below revives the raid at the entrance.
        if (job.fullWipe.Observe(leaderPresent ? present : 0, deadInside, enabled, engaged, diff))
        {
            LOG_INFO("module.leeroy", "leeroy: raid {} full_wipe dead={} inside={} restarts={} kills={}",
                job.event.id, deadInside, present, job.restarts, job.event.kills);
            DcActionShared::DisableDungeonClear(GET_PLAYERBOT_AI(leader),
                "Everyone is down: regrouping at the entrance.");
            job.fullWipe = {};
        }
    }
    auto limits = job.limits;
    if (waitingForReturn) limits.minMembers = present;
    bool const shortNow = !leaderPresent || present < limits.minMembers;
    if (shortNow && !job.shortMs && (++job.shortEvents <= 20 || job.shortEvents % 50 == 0))
        LOG_INFO("module.leeroy", "leeroy: raid {} short leader_present={} present={} min={} members={}",
            job.event.id, leaderPresent, present, limits.minMembers, job.members.size());
    job.shortMs = shortNow ? std::max<uint32>(AdvanceElapsed(job.shortMs, diff), 1) : 0;
    uint32 const mostWipes = job.bossWipes.empty() ? 0 : *std::max_element(job.bossWipes.begin(), job.bossWipes.end());
    OfflineRaidState const state{job.elapsed, !Dungeon(job) && HumanConnected(job.human), leaderPresent, present, job.event.wipes,
        mostWipes, CompletedRaidSlots(job.previousBossStates), static_cast<uint32>(job.previousBossStates.size()),
        enabled, job.dcOff, job.restarts, job.shortMs};
    Decision const decision = Decide(state, limits);
    if (waitingForReturn && (decision.verdict == Verdict::Restart || decision.reason == "cleared"))
        RecallStrays(job,leader,diff);
    else if (decision.verdict == Verdict::Done)
        Stop(job, decision.reason);
    else if (decision.verdict == Verdict::Restart)
    {
        ++job.restarts;
        for (Member& member : job.members)
            member.restartIssued = member.restartDropped = false;
        Enter(job, Stage::Restarting);
    }
    else if (auto const unreachable = Benchmark(job) ? std::vector<uint32>{} : DcUnreachableBosses(job.command.mapId);
        ClearedReachable(job.previousBossStates, unreachable))
    {
        std::string left;
        for (uint32 boss : unreachable)
            if (job.previousBossStates[boss] != DONE)
                left += (left.empty() ? "" : ",") + std::to_string(boss);
        LOG_INFO("module.leeroy", "leeroy: raid {} cleared_reachable kills={} out_of_reach={}",
            job.event.id, job.event.kills, left);
        Stop(job, OfflineClearedReachable);
    }
    else if (!held.empty())
        Stop(job, held); // Only after every existing stop/restart rule chose to go on.
    else if (job.mode == RaidJobMode::Offline && !waitingForReturn
        && job.noProgress.Expired(job.command.stallTimeoutMin * 60000, engaged))
    {
        LOG_INFO("module.leeroy", "leeroy: raid {} no_progress idle_ms={} limit_ms={} kills={} wipes={}",
            job.event.id, job.noProgress.idleMs, job.command.stallTimeoutMin * 60000, job.event.kills, job.event.wipes);
        Stop(job, "stalled");
    }
    else
    {
        if (!Benchmark(job) && leaderPresent)
        {
            DcRunState const& run = DcRun::Of(GET_PLAYERBOT_AI(leader));
            PassUnreachableTarget(job, leader, enabled, run.paused, engaged, diff);
        }
        RecallStrays(job, leader, diff); // Existing stop/restart priorities always win.
    }
}

void Revive(Player* player)
{
    player->CombatStop(true);
    if (!player->IsAlive() || player->HasPlayerFlag(PLAYER_FLAGS_GHOST))
    {
        player->RemoveAurasDueToSpell(27827); // Spirit of Redemption must not kill the freshly resurrected character.
        player->ResurrectPlayer(1.0f, false);
        player->SpawnCorpseBones();
    }
}

void Restarting(Job& job)
{
    if (job.stageElapsed >= SetupMs)
    {
        SetupFailure(job, "timeout");
        return;
    }
    if (!OwnsGroup(job, FindGroup(job)))
    {
        Stop(job, "group_changed", true);
        return;
    }
    bool allReady = true;
    uint32 absent = 0, present = 0;
    for (Member& member : job.members)
    {
        if (member.restartDropped) continue;
        Player* player = FindOnline(member.guid);
        if (!Present(job, player))
        {
            allReady = false;
            ++absent;
            continue;
        }
        ++present;
        if (!member.restartIssued)
        {
            Revive(player);
            auto const& point = job.entrance;
            member.restartIssued = player->TeleportTo(point.target_mapId, point.target_X, point.target_Y,
                point.target_Z, point.target_Orientation);
            allReady = false;
        }
    }
    Player* leader = FindOnline(job.command.leaderGuid);
    bool const leaderPresent = Present(job, leader);
    if (leaderPresent && !ReadBosses(job, leader, false))
    {
        Stop(job, "encounters_changed", true);
        return;
    }
    // A stray must not end the run here: after the grace the restart goes on without
    // it while the members present meet the minimum. It stays in the roster for
    // cleanup and a later recall; only this restart's gate stops waiting for it.
    switch (DecideRestartRoster(job.stageElapsed, absent, present, leaderPresent, job.limits.minMembers))
    {
        case RestartRoster::TooFew:
            Stop(job, "too_few");
            return;
        case RestartRoster::DropAbsent:
            for (Member& member : job.members)
                if (!member.restartDropped && !Present(job, FindOnline(member.guid)))
                {
                    member.restartDropped = true;
                    LOG_INFO("module.leeroy", "leeroy: raid {} restart_dropped guid={} present={} min={}",
                        job.event.id, member.guid, present, job.limits.minMembers);
                }
            return; // The next tick checks readiness without them.
        case RestartRoster::Wait:
            break;
    }
    // Encounter strategies can swap the MT during combat (Razorscale does).
    // Once the owned roster is regrouped, restore the job's designated driver;
    // otherwise DC elects the off-tank and Enable waits until setup times out.
    if (allReady && leaderPresent && job.stageElapsed >= RestartSettleMs)
        DesignateRaidTank(FindGroup(job), leader->GetGUID());
    if (allReady && job.stageElapsed >= RestartSettleMs && Enable(job, leader))
    {
        job.dcOff = 0;
        Enter(job, Stage::Running);
    }
}

bool AtOrigin(Member const& member, Player* player)
{
    return player && player->IsInWorld() && !player->IsBeingTeleported()
        && !player->GetInstanceId()
        && player->GetMapId() == member.origin.GetMapId()
        && player->GetDistance2d(member.origin.GetPositionX(), member.origin.GetPositionY()) <= 5.0f
        && std::abs(player->GetPositionZ() - member.origin.GetPositionZ()) <= 5.0f;
}

bool BenchmarkRecoveryLocation(Job const& job, Member const& member, Player* player)
{
    if (!player) return false;
    if (AtOrigin(member, player)) return true;
    if (member.moved && job.event.instanceId && player->GetMapId() == job.command.mapId
        && player->GetInstanceId() == job.event.instanceId) return true;
    // A ghost may be at a graveyard outside the instance. Require its actual corpse to belong to this pull,
    // not merely a dead flag on a body that somebody moved elsewhere.
    if ((!player->IsAlive() || player->HasPlayerFlag(PLAYER_FLAGS_GHOST)) && player->GetGroup()
        && player->GetGroup()->GetGUID() == job.group && GET_PLAYERBOT_AI(player)
        && Identity(GET_PLAYERBOT_AI(player)->GetMaster()) == job.driverBody.player)
        if (auto* corpse = player->GetCorpse(); corpse && corpse->GetOwnerGUID() == player->GetGUID()
            && corpse->GetMapId() == job.command.mapId && corpse->GetInstanceId() == job.event.instanceId
            && job.event.instanceId) return true;
    return false;
}

void CleanupFailure(Job& job, Member& member, std::string reason, bool retain = false)
{
    job.cleanupFailed = true;
    member.finished = !Dungeon(job) && !Benchmark(job) && job.event.trainingRun.empty() && !retain;
    if (!member.cleanupNoted)
    {
        job.event.skipped.emplace_back(member.guid, "cleanup:" + reason);
        member.cleanupNoted = true;
        LOG_WARN("module.leeroy", "leeroy: raid {} retains cleanup for guid {}: {}",
            job.event.id, member.guid, reason);
    }
}

void DisableOwnedRun(Job& job)
{
    if (!job.dcIssued)
        return;
    Player* leader = FindOnline(job.command.leaderGuid);
    if (!Present(job, leader) || !OwnsGroup(job, FindGroup(job)))
        return;
    PlayerbotAI* ai = GET_PLAYERBOT_AI(leader);
    if (Player* driver = Driver(job))
        ai->DoSpecificAction("dc off", Event("dc", "", driver), true);
    // dc off deliberately ignores a dead/non-elected tank. The harness uses this owned-run teardown directly.
    if (DcRun::Of(ai).enabled)
        DcActionShared::DisableDungeonClear(ai, "Offline raid ended.");
    job.dcIssued = false;
}

bool RestoreWaitOverride(Job& job)
{
    if (!job.waitOverrideInstalled) return true;
    ObjectGuid const owner = Guid(job.command.leaderGuid);
    // Restore only this job's installed value; preserve a detectable later replacement or removal.
    if (DcSettings::HasOverride(owner, "WaitAtBoss") && !DcSettings::GetBool(owner, "WaitAtBoss"))
    {
        if (job.previousWaitOverride)
        {
            if (!DcSettings::SetOverride(owner, "WaitAtBoss", job.previousWaitValue ? 1.0 : 0.0)
                || !DcSettings::HasOverride(owner, "WaitAtBoss")
                || DcSettings::GetBool(owner, "WaitAtBoss") != job.previousWaitValue) return false;
        }
        else
        {
            DcSettings::ResetOverride(owner, "WaitAtBoss");
            if (DcSettings::HasOverride(owner, "WaitAtBoss")) return false;
        }
    }
    job.waitOverrideInstalled = false;
    return true;
}

// Review O1: a heroic that failed before its leader entered skipped the restore block, the only other place a lost
// body is abandoned. A body that wandered off its origin, then lost our group (the core dissolves it as the others
// leave) or its master, was held as handback_unproved forever. Abandon it after its own grace unless it carries a
// journal: once its group is gone, recovery frees it (#679's rule for abandoned bodies). Our own disband, or our own
// removal of the body, leaves it groupless without losing it.
bool HandbackLost(Job& job, Member& member, Player* player)
{
    Group* now = player->GetGroup();
    // Review r2 N1: a body that lost its AI is lost through Controlled; its master is never read.
    PlayerbotAI* ai = GET_PLAYERBOT_AI(player);
    bool const foreign = ai && member.masterAssigned && !member.masterReleased
        && Identity(ai->GetMaster()) != job.driverBody.player;
    bool const lost = HandbackBodyLost(Controlled(job, player), now != nullptr, now && now->GetGUID() == job.group,
        job.groupReleased, member.masterReleased, member.removedByJob, foreign);
    auto const lostFor = LostFor(lost, job.stageElapsed, member.lostSince);
    if (!AbandonLostMember(false, lost, Training::HasTrainingJournal(member.guid), lostFor)) return false;
    CleanupFailure(job, member, "handback_lost", true);
    member.finished = member.abandoned = true;
    LOG_WARN("module.leeroy", "leeroy: raid {} cleanup_abandoned guid={} reason=handback_lost", job.event.id,
        member.guid);
    return true;
}

bool Teardown(Job& job)
{
    job.trainingSealed = true;
    CleanupProofs().Seal(job.event.trainingRun);
    if (!CancelTrainingBotJobs(job.event.trainingRun)) return false;
    // Original controller identity is required before the first undo, not merely
    // when clearing its DC token after other members have already been mutated.
    if (!job.trainingRestored && !Driver(job)) return false;
    // Cancellation can arrive between the leader's teleport request and its acknowledgement. Bind the cleanup
    // to the returned leader's actual instance only while the group we created still owns that participant.
    if (!job.event.instanceId && job.leaderSent)
        if (Player* leader = FindOnline(job.command.leaderGuid); InJobGroup(job, leader)
            && !leader->IsBeingTeleported() && leader->GetMapId() == job.command.mapId)
            job.event.instanceId = leader->GetInstanceId();
    DisableOwnedRun(job);
    if (job.registered)
    {
        Training::TrainingTap::Instance().UnregisterInstance(job.command.mapId, job.event.instanceId);
        job.registered = false;
    }
    bool pendingTransfer = false;
    for (Member const& member : job.members)
        if (Player* player = ObjectAccessor::FindConnectedPlayer(Guid(member.guid));
            member.changed && !member.abandoned && player) // An abandoned body's travel is not ours.
            pendingTransfer = pendingTransfer || player->IsBeingTeleported();

    if (!job.trainingRestored && (Benchmark(job) || !job.event.trainingRun.empty() || job.trainingToken))
    {
        // Restore BEFORE disband/releasing the master. A groupless random bot clears its master on the next
        // AI update, which would destroy the proof needed for a failed journal's safe retry.
        bool pendingRestore = job.group && !job.groupReleased && !OwnsGroup(job, FindGroup(job), false);
        for (Member& member : job.members)
        {
            if (pendingTransfer) { pendingRestore = true; break; }
            if (Benchmark(job) && member.changed && !member.finished)
                if (auto* player = FindOnline(member.guid); Controlled(job, player)
                    && !Training::RivalBindingsSafe(player, job.command.mapId, job.event.instanceId, job.difficulty))
                {
                    CleanupFailure(job, member, "foreign_bind", true);
                    pendingRestore = true;
                    continue;
                }
            if (!member.masterAssigned || member.finished || (member.masterReleased && member.journalRestored)) continue;
            auto* player = FindOnline(member.guid);
            bool const lost = !Controlled(job, player) || !player->GetGroup()
                || player->GetGroup()->GetGUID() != job.group
                || Identity(GET_PLAYERBOT_AI(player)->GetMaster()) != job.driverBody.player;
            auto const lostFor = LostFor(lost, job.stageElapsed, member.lostSince); // Review O2: its own grace.
            if (lost)
            {
                CleanupFailure(job, member, "restore_ownership", true);
                if (AbandonLostMember(Benchmark(job), true, Training::HasTrainingJournal(member.guid), lostFor))
                {
                    // Not ours to restore and nothing journaled on it: never touch it again,
                    // and let the members this job still holds finish their cleanup.
                    member.finished = member.abandoned = true;
                    LOG_WARN("module.leeroy", "leeroy: raid {} cleanup_abandoned guid={} reason=restore_ownership",
                        job.event.id, member.guid);
                    continue;
                }
                pendingRestore = true;
                continue;
            }
            bool const untouchedAtOrigin = !job.trainingTouched && AtOrigin(member, player)
                && !Training::HasTrainingJournal(member.guid);
            if (Benchmark(job) ? !BenchmarkRecoveryLocation(job, member, player) : !Present(job, player) && !untouchedAtOrigin)
            {
                CleanupFailure(job, member, "location_changed", true);
                pendingRestore = true;
                continue;
            }
            if (member.journalRestored) continue;
            if (Dungeon(job) && AtOrigin(member,player) && player->IsInCombat()) { pendingRestore = true; continue; }
            player->CombatStop(true);
            if (player->IsBeingTeleported()) { pendingRestore = true; continue; }
            if (Training::RestoreJournaled(player, "*")) member.journalRestored = true;
            else
            {
                CleanupFailure(job, member, "journal_restore", true);
                pendingRestore = true;
            }
        }
        if (pendingRestore || pendingTransfer)
        {
            // A retained journal must not leave an otherwise owned bot fighting the frontier. Return it while
            // keeping its group/controller receipt; do not restore or teleport a replacement session.
            for (Member& member : job.members)
            {
                auto* player = FindOnline(member.guid);
                if (!Benchmark(job) || !member.changed || !Controlled(job, player) || player->IsBeingTeleported()
                    || !player->GetGroup() || player->GetGroup()->GetGUID() != job.group
                    || Identity(GET_PLAYERBOT_AI(player)->GetMaster()) != job.driverBody.player
                    || !BenchmarkRecoveryLocation(job, member, player)) continue;
                player->CombatStop(true);
                if (!member.moved || AtOrigin(member, player) || !job.event.instanceId
                    || player->GetMapId() != job.command.mapId || player->GetInstanceId() != job.event.instanceId)
                    continue;
                Revive(player);
                if (RaidReturnReady(true, member.returnIssued, job.stageElapsed, member.returnRetryAt))
                {
                    member.returnIssued = player->TeleportTo(member.origin);
                    member.returnRetryAt = AdvanceElapsed(job.stageElapsed, 5000);
                }
            }
            return false;
        }
        // Restore the exact run while the leader still has our group/controller/location proof. Once released,
        // a correctly returned leader may wander while another member is still returning.
        if (job.trainingToken)
        {
            if (!Training::ClearTrainingRun(job.command.leaderGuid, job.trainingToken)) return false;
            job.trainingToken = 0;
        }
        if (!RestoreWaitOverride(job)) return false;
        if (!job.event.trainingRun.empty())
        {
            if (!CleanupProofs().Restored(job.event.trainingRun, true)) return false;
        }
        job.trainingRestored = true;
    }

    Group* group = FindGroup(job);
    if (!pendingTransfer && OwnsGroup(job, group, !Benchmark(job) && !Dungeon(job)))
    {
        if (Dungeon(job))
        {
            bool const exact = group->GetMembersCount() == job.members.size() &&
                group->GetLeaderGUID() == Guid(job.command.leaderGuid) &&
                std::all_of(job.members.begin(),job.members.end(),[&](Member const& m) {
                    auto* p = FindOnline(m.guid);
                    if (!Controlled(job,p) || p->GetGroup()!=group || p->IsBeingTeleported() ||
                        (!AtOrigin(m,p) && !Present(job,p)) || Realm::RealmOwns(m.guid) ||
                        Training::TrainingDcOwns(m.guid) || Training::DummyTrialOwns(m.guid)) return false;
                    auto* master = GET_PLAYERBOT_AI(p)->GetMaster();
                    return !master || master == Driver(job);
                });
            if (!exact) group = nullptr; // Individually return only independently proved bodies below.
            else if (!Checkpoint(job,"disband")) return false;
        }
        if (group)
        {
            group->Disband(); // Disband deletes the Group; no pointer to it is used below.
            job.groupReleased = true;
            job.disbandedAt = job.stageElapsed;
        }
    }

    for (Member& member : job.members)
    {
        if (member.finished)
            continue;
        if (!member.changed)
        {
            member.finished = true;
            continue;
        }
        Player* connected = ObjectAccessor::FindConnectedPlayer(Guid(member.guid));
        if (connected && connected->IsBeingTeleported())
        {
            if (job.stageElapsed >= CleanupMs)
                CleanupFailure(job, member, "teleport_timeout");
            continue;
        }
        Player* player = FindOnline(member.guid);
        if (!player)
        {
            if (job.stageElapsed >= CleanupMs)
                CleanupFailure(job, member, "offline");
            continue;
        }
        if (Dungeon(job) && HandbackLost(job, member, player))
            continue;
        if (!Controlled(job, player) || (player->GetGroup() && player->GetGroup()->GetGUID() != job.group))
        {
            CleanupFailure(job, member, "ownership_changed");
            continue;
        }
        PlayerbotAI* ai = GET_PLAYERBOT_AI(player);
        if (Dungeon(job) && (Realm::RealmOwns(member.guid) || Training::DummyTrialOwns(member.guid) ||
            Training::TrainingDcOwns(member.guid,job.command.leaderGuid,job.trainingToken) ||
            (AtOrigin(member,player) && player->IsInCombat()) || (ai->GetMaster() && ai->GetMaster()!=Driver(job)) ||
            !BenchmarkRecoveryLocation(job,member,player)))
        {
            CleanupFailure(job,member,"handback_unproved",true);
            continue;
        }
        if (member.masterAssigned && ((ai->GetMaster() && Identity(ai->GetMaster()) != job.driverBody.player)
            || (!member.masterReleased && !ai->GetMaster())))
        {
            CleanupFailure(job, member, "master_changed");
            continue;
        }
        bool const inInstance = job.event.instanceId && player->GetMapId() == job.command.mapId
            && player->GetInstanceId() == job.event.instanceId;
        bool const recoveringGhost = (!player->IsAlive() || player->HasPlayerFlag(PLAYER_FLAGS_GHOST))
            && ((player->GetGroup() && player->GetGroup()->GetGUID() == job.group)
                || (member.masterAssigned && Identity(ai->GetMaster()) == job.driverBody.player));
        if ((Benchmark(job) && !BenchmarkRecoveryLocation(job, member, player))
            || (!Benchmark(job) && member.moved && !member.returnIssued && !AtOrigin(member, player)
                && !inInstance && !recoveringGhost))
        {
            CleanupFailure(job, member, "location_changed");
            continue;
        }
        if (player->GetGroup())
        {
            // An outsider joined our group: remove only this job's members, re-resolving after each removal.
            player->RemoveFromGroup();
            member.removedByJob = true;
            if (player->GetGroup())
            {
                if (job.stageElapsed >= CleanupMs)
                    CleanupFailure(job, member, "group_not_released");
                continue;
            }
        }
        if (member.guid == job.command.leaderGuid && job.dcIssued && DcRun::Of(ai).enabled
            && Identity(ai->GetMaster()) == job.driverBody.player)
        {
            // After leaving a now-mixed group this can only affect the original leader's own run state.
            DcActionShared::DisableDungeonClear(ai, "Offline raid ended.");
            job.dcIssued = false;
        }
        if (Identity(ai->GetMaster()) == job.driverBody.player)
        {
            if (!member.journalRestored && !Training::RestoreJournaled(player, "*"))
            {
                CleanupFailure(job, member, "journal_restore", true);
                continue;
            }
            member.journalRestored = true;
            ai->SetMaster(nullptr);
            member.masterReleased = true;
        }
        if (member.masterReleased)
        {
            bool const reset = member.finalReset.TryRun([&]
            {
                ai->ResetStrategies(); // Ungrouped, masterless stock strategies, independent of release receipt.
                if (Benchmark(job)) ai->Reset(false); // Controlled already rejected IsLoggingOut.
                Training::JournalReset(member.guid);
            });
            if (!reset)
            {
                CleanupFailure(job, member, "stock_reset", true);
                continue; // The disbanded group's other members must still release their masters this pass.
            }
        }
        Revive(player);
        if (!member.moved || AtOrigin(member, player))
        {
            player->SetRaidDifficulty(member.originalDifficulty);
            if (Dungeon(job)) player->SetDungeonDifficulty(member.originalDungeonDifficulty);
            if ((Benchmark(job) || Dungeon(job)) && member.guid == job.command.leaderGuid)
            {
                // Group::Create sets this flag; the installed Group::Disband does not undo it.
                if (member.originalLeaderFlag) player->SetPlayerFlag(PLAYER_FLAGS_GROUP_LEADER);
                else player->RemovePlayerFlag(PLAYER_FLAGS_GROUP_LEADER);
            }
            if (Dungeon(job))
            {
                member.handbackProved = ObserveDungeonHandback(job.receipt,*player);
                if (!member.handbackProved) { CleanupFailure(job,member,"handback_unproved",true); continue; }
            }
            member.finished = true;
            continue;
        }
        if (job.stageElapsed >= CleanupMs && !Benchmark(job) && job.event.trainingRun.empty())
        {
            CleanupFailure(job, member, "return_timeout");
            continue;
        }
        if (RaidReturnReady(Benchmark(job) || !job.event.trainingRun.empty(), member.returnIssued,
            job.stageElapsed, member.returnRetryAt))
        {
            if (!Checkpoint(job, "return_member", member.guid)) return false;
            member.returnIssued = player->TeleportTo(member.origin);
            member.returnRetryAt = AdvanceElapsed(job.stageElapsed, 5000);
        }
    }
    if (!std::all_of(job.members.begin(), job.members.end(), [](Member const& member) { return member.finished; }))
        return false;

    // Keep the exact registration until its saved per-key values have actually been restored.
    if (job.trainingToken)
    {
        if (!Training::ClearTrainingRun(job.command.leaderGuid, job.trainingToken)) return false;
        job.trainingToken = 0;
    }
    if (!RestoreWaitOverride(job)) return false;
    if (job.pinsInstalled)
    {
        auto requested = Requested(job.command);
        auto expected = std::unordered_set<uint32>(requested.begin(), requested.end());
        if (Pins().Owned(kPinOwnerBenchmark) != expected) return false; // Never erase a replacement owner's set.
        LeeroySetExtraPins(kPinOwnerBenchmark, {});
        LeeroyApplyPins();
        job.pinsInstalled = false;
    }
    if (job.rewardToken)
    {
        Training::BenchmarkRewards().Revoke(job.rewardToken);
        job.rewardToken = 0;
    }
    return true;
}

bool RunTeardown(Job& job)
{
    if (job.rewardToken && Training::BenchmarkRewards().Contaminated(job.rewardToken))
    {
        job.terminalState = "failed";
        job.terminalReason = "reward_scope_unproven";
    }
    bool complete = false;
    try
    {
        if (Dungeon(job))
            complete = job.dungeonReturn.Observe(std::chrono::steady_clock::now(),
                [&](char const* effect) { return Checkpoint(job,effect); },
                [&] {
                    if (DungeonBeforeMutation(job.receipt.data)) return true;
                    if (Teardown(job) && std::all_of(job.members.begin(),job.members.end(),[](auto const& m) {
                        return DungeonHandback(m.changed,m.handbackProved,m.abandoned);
                    })) return true;
                    // Capture newly returned or abandoned individuals without toggling the persisted effect.
                    auto const effect = job.receipt.data.value("effect",std::string{"return_roster"});
                    Checkpoint(job,effect,job.receipt.data.value("actor",0u));
                    return false;
                },
                [&] { return DungeonReturnsPersisted(job.receipt); });
        else complete = Teardown(job);
    }
    catch (...)
    {
        job.cleanupFailed = true; // Keep every incomplete receipt and the original cleanup deadline.
        LOG_ERROR("module.leeroy", "leeroy: raid {} cleanup exception; recovery retained", job.event.id);
    }
    if (complete && !job.event.trainingRun.empty() && !job.proofPublished)
    {
        try
        {
            if (!CleanupProofs().Complete(job.event.trainingRun,
                    CancelTrainingBotJobs(job.event.trainingRun), true)) return false;
            auto* proof = CleanupProofs().Find(job.event.trainingRun);
            LeeroyModule::Instance().Publish(EncodeEvent(NowUnixMs(),
                Training::MakeTrainingCleanup(job.event.id, job.event.trainingRun, proof)), false);
            job.proofPublished = true;
        }
        catch (...) { return false; } // The queryable completed receipt survives a publication retry.
    }
    // A failed receipt is not a release: ordinary offline raids need the same
    // bounded report as benchmarks while incomplete recovery still owns active.
    bool const reportedBefore = job.terminal.Reported();
    auto report = job.terminal.Observe(complete, job.stageElapsed);
    if (complete && reportedBefore && (job.failedReported ||
        (Dungeon(job) && DungeonFailureAge(job.receipt.data,NowUnixMs()).has_value())))
        LOG_INFO("module.leeroy", "leeroy: raid {} cleanup completed after cleanup_failed elapsed_ms={}",
            job.event.id, job.stageElapsed);
    if (report == RaidCleanupReport::Failed && !Dungeon(job))
    {
        job.failedReported = true;
        job.failedAt = job.stageElapsed;
    }
    if (report != RaidCleanupReport::None)
    {
        auto event = job.event;
        bool const failed = report == RaidCleanupReport::Failed || job.cleanupFailed;
        event.state = failed ? "failed" : job.terminalState;
        event.stage.clear();
        event.reason = failed ? "cleanup_failed:" + job.terminalReason : job.terminalReason;
#if defined(DOJO_OFFLINE_ACCEPTANCE) && DOJO_OFFLINE_ACCEPTANCE
        dojoLastTerminal = {{"event", MakeJobEvent(event)}, {"cleanup", complete}, {"active", !complete},
            {"map", job.command.mapId}, {"boss_states", job.previousBossStates}};
#endif
        LOG_INFO("module.leeroy", "leeroy: {} {} {}: {} ({} kills, {} wipes); recovery retained={}",
            event.kind, event.id, event.state, event.reason, event.kills, event.wipes, !complete);
        if (Dungeon(job)) job.pendingTerminal = std::move(event);
        else PublishJob(event);
    }
    if (Dungeon(job))
    {
        auto const now = NowUnixMs();
        auto data = DungeonTerminalUpdate(job.receipt.data,
            job.pendingTerminal ? MakeJobEvent(*job.pendingTerminal) : nlohmann::json{},complete,now);
        if (!SaveDungeonReceipt(job.receipt,data,now)) return false;
        if (job.pendingTerminal || (reportedBefore && complete))
        {
            PublishDungeonReceipt(job.event.id);
            job.pendingTerminal.reset();
        }
    }
    return complete; // A failed terminal never releases a still-owned recovery reservation.
}

// A member this job still provably holds: connected, same body, in its group, its driver as master.
Player* HeldPlayer(Job const& job, Member const& member)
{
    if (member.finished || !member.masterAssigned || member.masterReleased) return nullptr;
    Player* player = ObjectAccessor::FindConnectedPlayer(Guid(member.guid));
    PlayerbotAI* ai = Controlled(job, player) ? GET_PLAYERBOT_AI(player) : nullptr;
    return ai && player->GetGroup() && player->GetGroup()->GetGUID() == job.group
        && Identity(ai->GetMaster()) == job.driverBody.player ? player : nullptr;
}

uint32 HeldMembers(Job const& job)
{
    return uint32(std::count_if(job.members.begin(), job.members.end(),
        [&job](Member const& member) { return HeldPlayer(job, member) != nullptr; }));
}

// A member heroic whose cleanup failed waits for every body it holds to be in its copy or back at its origin. One
// that wandered off while held never comes back by itself (live 2026-12-20: 15 h), so once the slot rule's ten
// minutes have run the job returns it to the origin it recorded, as its teardown returns the bodies it sent in
// (ReturnHeldBody). Group, masters and journals stay as they are, so the teardown then finishes on its own proofs:
// the disband checkpoint that authorizes recovery, each handback, the settled receipt and the slot.
void ReturnStrayHeld(Job& job, bool reported, uint32 since)
{
    // The job moves a body only while it still holds it: its driver and its own group, however incomplete.
    if (!Driver(job) || !OwnsGroup(job, FindGroup(job), false)) return;
    for (Member& member : job.members)
    {
        Player* player = HeldPlayer(job, member);
        if (!player) continue;
        StrayObservation seen;
        seen.inCopy = Present(job, player);
        seen.atOrigin = AtOrigin(member, player);
        seen.journal = Training::HasTrainingJournal(member.guid);
        seen.runTouched = job.trainingTouched;
        seen.realmOwner = Realm::RealmOwns(member.guid);
        seen.dummyTrial = Training::DummyTrialOwns(member.guid);
        seen.trainingDc = Training::TrainingDcOwns(member.guid, job.command.leaderGuid, job.trainingToken);
        seen.teleporting = player->IsBeingTeleported();
        seen.combat = player->IsInCombat();
        seen.pvp = RecallPvpBusy(ReadRecallPvp(player));
        seen.dealing = player->GetTradeData() || player->GetGroupInvite();
        seen.pendingBind = player->HasPendingBind();
        auto const queue = sLFGMgr->GetState(player->GetGUID());
        seen.queued = queue != lfg::LFG_STATE_NONE && queue != lfg::LFG_STATE_RAIDBROWSER;
        seen.returns = member.strayReturns;
        auto const body = StrayReturnFacts(seen);
        // Skipped bodies keep their retry clock: a busy one is tried again on the next tick.
        if (!ReturnHeldBody(Dungeon(job), reported, since, body))
        {
            if (!member.strayExhausted && StrayReturnsExhausted(Dungeon(job), reported, since, body))
            {
                member.strayExhausted = true; // From here cleanup_held, as for any other held body.
                LOG_WARN("module.leeroy", "leeroy: raid {} cleanup_return_exhausted guid={} returns={} after_ms={}",
                    job.event.id, member.guid, member.strayReturns, since);
            }
            continue;
        }
        if (!RaidReturnReady(true, member.returnIssued, job.stageElapsed, member.returnRetryAt)) continue;
        if (!Checkpoint(job, "return_member", member.guid)) return;
        Revive(player);
        member.returnIssued = player->TeleportTo(member.origin);
        // Not the teardown's 5 s: a body that keeps wandering must not cost a receipt write every few seconds.
        member.returnRetryAt = AdvanceElapsed(job.stageElapsed, 30000);
        ++member.strayReturns; // At most StrayReturnLimit lines per body.
        LOG_WARN("module.leeroy", "leeroy: raid {} cleanup_return guid={} issued={} returns={} after_ms={}",
            job.event.id, member.guid, member.returnIssued, member.strayReturns, since);
    }
}

// Ten minutes after cleanup_failed, an ordinary offline raid gives its native slot
// back unless the job still provably holds a member (same body, its group, its
// driver as master). Training journals and the cleanup receipt are left as they are,
// so their own fences and get_training_cleanup still show what was not restored.
bool ReleaseStuckSlot(Job& job)
{
    bool reported = job.failedReported;
    uint32 since = reported ? job.stageElapsed - job.failedAt : 0;
    if (Dungeon(job))
    {
        auto age = DungeonFailureAge(job.receipt.data,NowUnixMs());
        if (!age) return false;
        reported = true;
        since = uint32(std::min<std::uint64_t>(*age,UINT32_MAX));
        ReturnStrayHeld(job, reported, since);
    }
    uint32 const held = HeldMembers(job);
    auto const decision = DecideSlotRelease(Benchmark(job), reported, since, held);
    if (decision == SlotRelease::Keep && reported && !Benchmark(job) && !job.heldNoted)
    {
        job.heldNoted = true;
        LOG_WARN("module.leeroy", "leeroy: raid {} cleanup_held held={} after_ms={}; the slot stays owned",
            job.event.id, held, since);
    }
    if (decision != SlotRelease::Release) return false;
    if (Dungeon(job))
    {
        std::string waiting;
        uint32 waitingCount = 0;
        for (auto const& member : job.members)
            if (member.changed && !member.abandoned
                && !DungeonHandbackRecorded(job.receipt.data, job.receipt.id, member.guid))
            {
                waiting += (waiting.empty() ? "" : ",") + std::to_string(member.guid);
                ++waitingCount;
            }
        bool const pending = waitingCount != 0;
        if (HoldSlotForHandbacks(true, job.groupReleased, pending, job.stageElapsed - job.disbandedAt))
        {
            if (!job.handbackHoldNoted)
            {
                job.handbackHoldNoted = true;
                LOG_WARN("module.leeroy", "leeroy: raid {} cleanup_slot_waits_handbacks guid={} pending={} after_ms={}",
                    job.event.id, waiting, waitingCount, job.stageElapsed - job.disbandedAt);
            }
            return false;
        }
        auto next = job.receipt.data;
        next["slot"] = false;
        if (!SaveDungeonReceipt(job.receipt, next)) return false;
        PublishDungeonReceipt(job.event.id);
    }
    std::string unfinished;
    for (auto const& member : job.members)
        if (!member.finished)
            unfinished += (unfinished.empty() ? "" : ",") + std::to_string(member.guid);
    bool const waitRestored = RestoreWaitOverride(job);
    LOG_WARN("module.leeroy", "leeroy: raid {} cleanup_released after_ms={} unfinished={} wait_override_restored={}"
        " training_run={} (journals and the cleanup receipt are retained)", job.event.id, since,
        unfinished.empty() ? "-" : unfinished, waitRestored, job.event.trainingRun.empty() ? "-" : job.event.trainingRun);
    return true;
}
#endif
}

LeeroyCommandResult HandleStartOfflineRaid(nlohmann::json const& message)
{
    std::string error;
    auto const cmd = ParseOfflineRaid(message, error);
    if (!cmd)
        return Fail(error);
    auto manifest = cmd->members;
    manifest.push_back(cmd->leaderGuid);
    Realm::DayOwnerCheck check(message, std::move(manifest), "offline_raid");
    if (!check.error.empty()) return Fail(check.error);
    return StartRaidJob(message.at("id").get<std::string>(), *cmd, RaidJobMode::Offline, {}, &check);
}

LeeroyCommandResult HandleStopOfflineRaid(nlohmann::json const& message)
{
    std::string error;
    auto target = ParseOfflineRaidStop(message, error);
    if (!target) return Fail(error);
#if !LEEROY_HAS_DUNGEON_CLEAR
    return Fail("dungeon_clear_unavailable");
#else
    bool const owned = active && active->mode == RaidJobMode::Offline && active->event.id == *target;
    error = OfflineStopError(LeeroyModule::Instance().Bridge().Connected(), owned,
        !owned && *target == lastFinishedOffline, owned && active->stage == Stage::TearingDown,
        owned && active->terminalReason == "stopped", owned ? BossEngaged(*active) : std::nullopt);
    if (!error.empty()) return Fail(error);
    Stop(*active, "stopped");
    return {true, {}};
#endif
}

std::optional<LeeroyCommandResult> MemberDungeonStartReplay([[maybe_unused]] std::string const& id,
    [[maybe_unused]] OfflineRaidCmd const& command)
{
#if LEEROY_HAS_DUNGEON_CLEAR
    if (active && Dungeon(*active) && active->event.id == id)
    {
        if (active->guild != LeeroyModule::Instance().GuildId() || active->human != HumanGuid() ||
            active->command.mapId != command.mapId || active->command.leaderGuid != command.leaderGuid ||
            active->command.members != command.members) return Fail("dungeon_start_conflict");
        // Do not consume the prepared owner token again or send a contradictory
        // refusal for the same original while its durable acknowledgement waits.
        return LeeroyCommandResult{true,{},active->admissionPending};
    }
#endif
    return std::nullopt;
}

LeeroyCommandResult StartRaidJob([[maybe_unused]] std::string const& id,
    [[maybe_unused]] OfflineRaidCmd const& command, [[maybe_unused]] RaidJobMode mode,
    [[maybe_unused]] std::vector<uint32> const& bosses, [[maybe_unused]] Realm::DayOwnerCheck const* check)
{
#if !LEEROY_HAS_DUNGEON_CLEAR
    return Fail("driver_unavailable:no_dungeon_clear");
#else
    auto const* cmd = &command;
    bool const benchmark = mode == RaidJobMode::Benchmark;
    bool const dungeon = mode == RaidJobMode::MemberDungeon;
    if ((benchmark || dungeon) && !cmd->reserves.empty()) return Fail("bad field: reserves");
    if (!GuildEnabled())
        return Fail("disabled");
    if ((benchmark || dungeon) && (!HumanGuid() || !LeeroyModule::Instance().GuildId())) return Fail("identity_unavailable");
    if (dungeon && !MemberDungeonEnabled()) return Fail("off");
    if (DungeonRecoveryConflicts(Requested(*cmd), true)) return Fail("dungeon_recovery_pending");
    if (!KeepCast())
        return Fail("keep_cast_off");
    if (!DC_PB_CONFIG(ApplyInstanceStrategies, applyInstanceStrategies))
        return Fail("driver_unavailable:instance_strategies_off");
    if (active)
        return Fail("busy");
    if (HasPendingBotCommands(Requested(*cmd))) return Fail("training_commands_pending");
    for (auto guid : Requested(*cmd))
        if (Training::HasTrainingJournal(guid)) return Fail("training_journal_pending");
    if (benchmark && !Training::TrainingAllowed()) return Fail("training_off");
    if (benchmark && !Training::BenchmarkLootHooksReady()) return Fail("loot_guard_unavailable");
    if (benchmark && (bosses.empty() || bosses.size() > 20)) return Fail("bad field: bosses");
    if (benchmark && !Pins().Owned(kPinOwnerBenchmark).empty()) return Fail("pin_owner_busy");
    if (HumanConnected(HumanGuid()))
        return Fail("human_online");
    // A refusal naming one roster body also lists every unavailable roster member (RefuseRoster).
    auto const refuse = [&](std::string reason) { return RefuseRoster(std::move(reason), mode, *cmd, check); };
    for (uint32 low : Requested(*cmd))
    {
        if (Realm::RealmOwns(low) && (!check || check->Token(low).empty()))
            return refuse("busy:realm_owner:" + std::to_string(low));
        if (auto* player = FindOnline(low); player && GroupHasRealmOwner(player->GetGroup()))
            return refuse("busy:realm_group:" + std::to_string(low));
        if (Training::DummyTrialOwns(low)) return refuse("busy:" + std::to_string(low));
        // His come_to_me's stay, at most 10 minutes: busy:string:<guid>, which the mind retries rather than
        // leaving her out of the day's plans.
        if (StringStayHeld(low)) return refuse("busy:string:" + std::to_string(low));
        if (benchmark)
        {
            if (IsCast(low)) return Fail("cast:" + std::to_string(low));
            if (!Training::RivalAvailable(FindOnline(low), 80)) return Fail("not_rival:" + std::to_string(low));
            if (!Training::RivalBindingsSafe(FindOnline(low), cmd->mapId)) return Fail("foreign_bind:" + std::to_string(low));
        }
        else if (low == HumanGuid() || !IsCast(low)) return refuse("not_cast:" + std::to_string(low));
    }
    if (auto const conflict = InstanceConflict(*cmd); !conflict.empty())
        return refuse(conflict);
    Player* leader = FindOnline(cmd->leaderGuid);
    auto dayToken = check ? check->Token(cmd->leaderGuid) : std::string{};
    if (!leader && !dayToken.empty()) leader = ObjectAccessor::FindConnectedPlayer(Realm::PlayerGuid(cmd->leaderGuid));
    if (!leader || (!benchmark && !Controlled(leader)) || !PlayerbotAI::IsTank(leader, true))
        return Fail("leader_not_tank");
    if (auto const reason = benchmark ? std::string{} : Unusable(leader, dayToken); !reason.empty())
        return refuse("leader_unavailable:" + reason);
    if (benchmark)
        for (uint32 low : Requested(*cmd))
            if (FindOnline(low)->GetTeamId() != leader->GetTeamId()) return Fail("faction:" + std::to_string(low));
    MapEntry const* map = sMapStore.LookupEntry(cmd->mapId);
    Difficulty const difficulty = dungeon ? DUNGEON_DIFFICULTY_HEROIC : Difficulty(RaidDifficulty(cmd->size, cmd->heroic));
    if (!map || (dungeon ? !map->IsNonRaidDungeon() || map->Expansion() != 2 : !map->IsRaid()))
        return Fail("bad field: map_id");
    if (!GetMapDifficultyData(cmd->mapId, difficulty))
        return Fail("no_difficulty");
    AreaTriggerTeleport const* entrance = sObjectMgr->GetMapEntranceTrigger(cmd->mapId);
    if (!entrance || entrance->target_mapId != cmd->mapId || !MapMgr::IsValidMapCoord(entrance->target_mapId,
        entrance->target_X, entrance->target_Y, entrance->target_Z, entrance->target_Orientation))
        return Fail("no_entrance");

    std::string why;
    bool const preview = check && check->Checking();
    bool const prepareDriver = preview && check->PreparingDriver();
    if (dungeon)
        if (auto refusal = CheckDungeonParty(*cmd, leader->GetTeamId(), check); !refusal.empty()) return Fail(refusal);
    if (preview)
    {
        // The pinned driver API exposes its Player only once initialized. Reject a configured
        // owner/cast character by its cached identity before asking Ensure to log anyone in.
        auto name = sConfigMgr->GetOption<std::string>("DungeonClear.TestRun.DriverCharacter", "Dcdriver", false);
        if (name.empty()) return Fail("driver_unavailable");
        auto configured = sCharacterCache->GetCharacterGuidByName(name);
        if (configured)
            if (auto conflict = OfflineDriverConflict(configured.GetCounter(), HumanGuid(), IsCast(configured.GetCounter()),
                                                      Requested(*cmd)); !conflict.empty())
                return Fail(conflict);
    }
    if (prepareDriver && !check->DriverPreparationCurrent()) return Fail("day_owner_expired");
    bool const inspectOnly = (preview || dungeon) && !prepareDriver;
    auto const readiness = OfflineDriverReadiness(inspectOnly, DcTestDriver::Get, [&] { return DcTestDriver::Ensure(&why); });
    if (readiness == DcTestDriver::Readiness::PendingLogin)
        return inspectOnly && preview ? check->Accept(true) : Fail("driver_pending");
    if (readiness == DcTestDriver::Readiness::Unavailable)
        return Fail(prepareDriver ? "driver_unavailable" : "driver_unavailable:" + why);
    Player* driver = DcTestDriver::Get();
    auto driverGuid = driver ? driver->GetGUID().GetCounter() : 0;
    if (auto conflict = OfflineDriverConflict(driverGuid, HumanGuid(), driver && IsCast(driverGuid), Requested(*cmd));
        !conflict.empty())
        return Fail(conflict);

    if (prepareDriver) return {true, {}}; // Only the dedicated driver is ready. A fresh check admits the raid.
    if (preview && check->InspectingDungeon()) return {true, {}};
    if (preview) return check->Accept();
    auto job = std::make_unique<Job>();
    job->command = *cmd;
    job->mode = mode;
    job->bosses = bosses;
    job->entrance = *entrance;
    job->difficulty = difficulty;
    job->human = HumanGuid();
    job->guild = LeeroyModule::Instance().GuildId();
    job->team = static_cast<uint8>(leader->GetTeamId());
    job->driver = driver->GetGUID();
    job->driverBody = Lease(driver);
    for (uint32 low : Requested(*cmd))
        if (auto* player = FindOnline(low)) job->bodies.emplace(low, Lease(player));
    for (auto low : cmd->reserves)
        if (auto* player = FindOnline(low); ReserveRefusal(low, player, job->team).empty())
            job->bodies.emplace(low, Lease(player));
    job->limits = {cmd->maxWipes, cmd->maxWipesPerBoss, cmd->timeoutMin * 60000, cmd->minMembers, 8};
    job->event.id = id;
    job->event.kind = dungeon ? "member_dungeon" : benchmark ? "benchmark" : "offline_raid";
    if (dungeon) job->event.guids = Requested(*cmd);
    if (dungeon && !BeginDungeonReceipt(job->receipt, id, job->guild, job->human, cmd->leaderGuid, Requested(*cmd)))
        return Fail("dungeon_receipt_unavailable");
    job->admissionPending = dungeon;
    job->admissionSerial = dungeon ? LeeroyCommandSerial() : 0;
    active = std::move(job);
    // No stage side effect or progress event precedes this ack. Driver-pending retries remain caller-owned.
    return {true, {}, dungeon}; // The heroic ack follows its initial durable readback.
#endif
}

void TickOfflineRaid([[maybe_unused]] uint32 diffMs)
{
#if LEEROY_HAS_DUNGEON_CLEAR
    if (!active)
        return;
    Job& job = *active;
    if (Dungeon(job))
        for (auto& member : job.members)
            if (member.heroicEntryPending)
            {
                auto* player = ObjectAccessor::FindConnectedPlayer(Guid(member.guid));
                if (!player || !player->IsBeingTeleported()) member.heroicEntryPending = false;
            }
    job.elapsed = AdvanceElapsed(job.elapsed, diffMs);
    job.stageElapsed = AdvanceElapsed(job.stageElapsed, diffMs);
    job.progressElapsed = AdvanceElapsed(job.progressElapsed, diffMs);
    job.noProgress.Tick(diffMs);
    if (!Dungeon(job)) ReassertMasters(job);
    if (job.stage != Stage::TearingDown)
    {
        auto reason = OfflineRaidStopReason(!Dungeon(job) && (HumanConnected(job.human) || HumanConnected(HumanGuid())),
            GuildEnabled(), KeepCast(), Driver(job) != nullptr, job.elapsed, job.limits.timeoutMs,
            DC_PB_CONFIG(ApplyInstanceStrategies, applyInstanceStrategies));
        if (reason.empty() && job.human != HumanGuid())
            reason = "human_changed";
        if (reason.empty() && Dungeon(job) && !MemberDungeonEnabled()) reason = "disabled";
        if (reason.empty() && (Benchmark(job) || Dungeon(job)) && job.guild != LeeroyModule::Instance().GuildId())
            reason = "guild_changed";
        if (reason.empty() && Benchmark(job) && !Training::TrainingAllowed()) reason = "training_off";
        if (job.rewardToken && Training::BenchmarkRewards().Contaminated(job.rewardToken))
            reason = "reward_scope_unproven";
        if (reason.empty() && Benchmark(job) && job.pinsInstalled)
        {
            auto requested = Requested(job.command);
            if (Pins().Owned(kPinOwnerBenchmark) != std::unordered_set<uint32>(requested.begin(), requested.end()))
                reason = "pin_owner_changed";
            for (uint32 guid : Requested(job.command))
                if (!sRandomPlayerbotMgr.IsPinned(guid)) { reason = "pin_lost"; break; }
        }
        if (reason.empty() && Benchmark(job) && job.event.instanceId && job.stage != Stage::Running)
            if (auto* leader = FindOnline(job.command.leaderGuid); Present(job, leader))
                if (auto* instance = leader->GetInstanceScript(); instance && instance->GetEncounterCount() <= 1024)
                {
                    std::vector<uint8> states;
                    for (uint32 boss = 0; boss < instance->GetEncounterCount(); ++boss)
                        states.push_back(static_cast<uint8>(instance->GetBossState(boss)));
                    if (Training::FrontierReached(states, job.bosses)) reason = "frontier";
                }
        if (!reason.empty())
            Stop(job, reason, reason == "instance_strategies_off" || reason == "reward_scope_unproven");
    }
    if (Dungeon(job))
    {
        auto const ready = AwaitDungeonPersistence(job);
        if (!active) return; // Failed initial admission destroyed job; no body operation was admitted.
        // Stopping an independently owned DC run is a safety action, not a new
        // group/return mutation. Database availability must never keep it fighting.
        if (job.stage == Stage::TearingDown) DisableOwnedRun(job);
        // Review r1 M1, M4: renewed through a receipt wait, and released here once a stop (possibly from a bot's
        // logout on its map thread) has ended setup.
        KeepEntryHolds(job);
        if (!ready) return;
        ReassertMasters(job); // Group changes and handbacks still require persisted proof.
    }
    if (!job.announced) Progress(job);
    bool const alreadyTearingDown = job.stage == Stage::TearingDown;
    switch (job.stage)
    {
        case Stage::Grouping: Grouping(job); KeepEntryHolds(job); break;
        case Stage::Teleporting: Teleporting(job); KeepEntryHolds(job); break;
        case Stage::Starting: Starting(job); break;
        case Stage::Running: Running(job, diffMs); break;
        case Stage::Restarting: Restarting(job); break;
        case Stage::TearingDown:
            if (RunTeardown(job))
            {
                if (job.mode == RaidJobMode::Offline) lastFinishedOffline = job.event.id;
                active.reset();
            }
            else if (ReleaseStuckSlot(job))
            {
                auto const leader = job.command.leaderGuid;
                auto const token = job.trainingToken;
                auto const id = job.event.id;
                bool const dungeon = Dungeon(job);
                bool cleared = false;
                if (dungeon && token)
                {
                    // A member heroic's receipt keeps its five fenced after the job is gone, so only the job's own
                    // proof can end its leader's registration (live: training_run_cleared=false). No training
                    // handle is admitted to a heroic: this restores at most the leader's DC run it adopted at start,
                    // as an ordinary raid's release does.
                    job.releasing = true;
                    cleared = Training::ClearTrainingRun(leader, token);
                }
                if (!dungeon) lastFinishedOffline = id;
                active.reset(); // job is gone from here on.
                // An ordinary raid's leader, released, restores its own per-leader settings.
                if (token && !dungeon) cleared = Training::ClearTrainingRun(leader, token);
                if (token)
                    LOG_INFO("module.leeroy", "leeroy: raid {} cleanup_released training_run_cleared={}", id, cleared);
            }
            break;
    }
    // A frontier is observed AFTER this map update. Stop/return now, without permitting another planned map tick.
    // Never access job after Teardown has released active in the switch above.
    if (!alreadyTearingDown && active && active->stage == Stage::TearingDown && Benchmark(*active))
        if (RunTeardown(*active)) active.reset();
    if (active && !Benchmark(*active) && active->stage == Stage::Running
        && (!active->announced || active->progressElapsed >= 60000)) Progress(*active);
#endif
}

std::string MemberDungeonFor([[maybe_unused]] uint32 guid)
{
#if LEEROY_HAS_DUNGEON_CLEAR
    if (active && Dungeon(*active) && MemberDungeonPreempts(true,{guid},active->event.guids))
        return active->event.id;
#endif
    return {};
}

// Not once it is tearing down: Stop is a no-op there, so the add or string that stopped it would wait for a return
// that never comes (live 2026-12-21, every add25 for 15 h). Its members keep their own fences instead.
std::string StoppableMemberDungeonFor([[maybe_unused]] uint32 guid)
{
#if LEEROY_HAS_DUNGEON_CLEAR
    if (active && active->stage != Stage::TearingDown) return MemberDungeonFor(guid);
#endif
    return {};
}

// Whether an offline job's pending training cleanup fences this body (CleanupFencesBody): a member heroic's fences
// its own roster only, any other job's every body.
bool OfflineTrainingCleanupFences([[maybe_unused]] uint32 guid)
{
#if LEEROY_HAS_DUNGEON_CLEAR
    if (!active) return false;
    bool const pending = active->trainingSealed && !active->trainingRestored && !active->event.trainingRun.empty();
    auto const& roster = active->event.guids;
    return CleanupFencesBody(pending, Dungeon(*active), std::find(roster.begin(), roster.end(), guid) != roster.end());
#else
    return false;
#endif
}

// Whether the pending offline training cleanup is a member heroic's, which fences only its five.
bool OfflineTrainingCleanupRosterOnly()
{
#if LEEROY_HAS_DUNGEON_CLEAR
    return active && Dungeon(*active) && active->trainingSealed && !active->trainingRestored
        && !active->event.trainingRun.empty();
#else
    return false;
#endif
}

#if defined(DOJO_OFFLINE_ACCEPTANCE) && DOJO_OFFLINE_ACCEPTANCE
nlohmann::json DojoOfflineSnapshot()
{
    if (!active) return dojoLastTerminal.is_object() ? dojoLastTerminal : nlohmann::json{{"active", false}};
    auto const& job = *active;
    nlohmann::json bodies = nlohmann::json::array();
    for (auto const& member : job.members)
    {
        auto* p = FindOnline(member.guid);
        bodies.push_back({{"guid", member.guid}, {"present", Present(job, p)},
            {"alive", p && p->IsAlive()}, {"teleport", p && p->IsBeingTeleported()},
            {"restart_issued", member.restartIssued}, {"restart_dropped", member.restartDropped},
            {"map", p ? p->GetMapId() : 0}, {"instance", p ? p->GetInstanceId() : 0}});
    }
    auto* leader = FindOnline(job.command.leaderGuid);
    auto* elected = leader ? DcLeaderSignal::FindLeaderTank(leader) : nullptr;
    nlohmann::json observation = {{"active", true}, {"event", MakeJobEvent(job.event)}, {"stage", Name(job.stage)},
        {"map", job.command.mapId}, {"boss_states", job.previousBossStates},
        {"stage_ms", job.stageElapsed}, {"elapsed_ms", job.elapsed}, {"restarts", job.restarts},
        {"driver", Driver(job) != nullptr}, {"leader", job.command.leaderGuid},
        {"elected", elected ? elected->GetGUID().GetCounter() : 0}, {"bodies", bodies},
        {"cleanup", false}};
#if __has_include("DcRouteStall.h")
    observation["route_passes"] = job.dcPasses;
#endif
    return observation;
}

bool DojoConfigureNaxxPass([[maybe_unused]] std::string const& id, [[maybe_unused]] bool suppress)
{
#if __has_include("DcRouteStall.h")
    if (!active || active->event.id != id || active->command.mapId != 533 || active->elapsed
        || active->mode != RaidJobMode::Offline) return false;
    // Exhaust the existing bound only for the explicitly named negative control.
    // No production flag, fake stall, altered hold time, or skip command is added.
    active->dcPasses = suppress ? OfflineDcPassLimit : 0;
    return true;
#else
    return false; // The baseline lacks #476; never claim to test its pass path.
#endif
}

bool DojoPrimeNaxxStates(std::string const& id)
{
    if (!active || active->event.id != id || active->command.mapId != 533
        || active->stage != Stage::Running || active->stageElapsed > 10000) return false;
    auto* leader = FindOnline(active->command.leaderGuid);
    auto* instance = leader ? leader->GetInstanceScript() : nullptr;
    if (!instance || instance->GetEncounterCount() != 15) return false;
    std::vector<uint8> states;
    for (uint32 i = 0; i < 15; ++i)
    {
        bool const prepared = (i >= 3 && i <= 8) || i == 10;
        auto const state = instance->GetBossState(i);
        if (state != (prepared ? DONE : NOT_STARTED)) return false;
        states.push_back(static_cast<uint8>(state));
    }
    active->previousBossStates = states;
    active->dojoPreparedBossStates = states;
    return true;
}

bool DojoPrimeTocStates(std::string const& id)
{
    if (!active || active->event.id != id || active->command.mapId != 649
        || active->stage != Stage::Running || active->stageElapsed > 10000) return false;
    auto* leader = FindOnline(active->command.leaderGuid);
    auto* instance = leader ? leader->GetInstanceScript() : nullptr;
    if (!instance || instance->GetEncounterCount() != 5) return false;
    std::vector<uint8> states;
    for (uint32 i = 0; i < 5; ++i)
    {
        auto const state = instance->GetBossState(i);
        if (state != (i < 4 ? DONE : NOT_STARTED)) return false;
        states.push_back(static_cast<uint8>(state));
    }
    active->previousBossStates = states;
    active->dojoPreparedBossStates = states;
    return true;
}

// The ICC Saurfang intro fixture: Marrowgar, Deathwhisper and the Gunship are
// prepared DONE, never earned kills; every later encounter is still untouched.
bool DojoPrimeIccStates(std::string const& id)
{
    if (!active || active->event.id != id || active->command.mapId != 631
        || active->stage != Stage::Running || active->stageElapsed > 10000) return false;
    auto* leader = FindOnline(active->command.leaderGuid);
    auto* instance = leader ? leader->GetInstanceScript() : nullptr;
    if (!instance || instance->GetEncounterCount() < 4) return false;
    std::vector<uint8> states;
    for (uint32 i = 0; i < instance->GetEncounterCount(); ++i)
    {
        auto const state = instance->GetBossState(i);
        if (i < 3 ? state != DONE : (state == DONE || state == IN_PROGRESS)) return false;
        states.push_back(static_cast<uint8>(state));
    }
    active->previousBossStates = states;
    active->dojoPreparedBossStates = states;
    return true;
}

bool DojoStopOffline(std::string const& id)
{
    if (!active || active->event.id != id) return false;
    Stop(*active, "dojo_stop");
    return true;
}
#endif

bool CanProjectDungeonBody([[maybe_unused]] std::string const& start, [[maybe_unused]] uint32 guid)
{
#if LEEROY_HAS_DUNGEON_CLEAR
    if (start.empty() || StoppableMemberDungeonFor(guid) != start) return false;
    auto& job = *active;
    auto* player = ObjectAccessor::FindConnectedPlayer(Guid(guid));
    if (!Controlled(job, player) || player->GetOriginalGroup() ||
        player->GetGroupInvite() || player->GetTradeData() || Realm::RealmOwns(guid) ||
        Training::DummyTrialOwns(guid) || HasPendingBotCommands({guid}) || Training::HasTrainingJournal(guid) ||
        Training::TrainingDcOwns(guid,job.command.leaderGuid,job.trainingToken) ||
        Training::TrainingCleanupPending() || StringStayHeld(guid) ||
        player->HasPendingBind() || player->IsInFlight() || player->GetTransport() || player->GetVehicle() ||
        RecallPvpBusy(ReadRecallPvp(player))) return false;
    auto queue = sLFGMgr->GetState(player->GetGUID());
    if (queue != lfg::LFG_STATE_NONE && queue != lfg::LFG_STATE_RAIDBROWSER) return false;
    auto* master = GET_PLAYERBOT_AI(player)->GetMaster();
    if (master && (master != Driver(job) || !master->GetSession())) return false;
    auto it = std::find_if(job.members.begin(), job.members.end(), [guid](auto const& m){ return m.guid == guid; });
    if (it == job.members.end() || !it->changed)
        return !player->GetGroup() && !master && !player->IsBeingTeleported() && player->IsInWorld() &&
            !player->GetMap()->IsDungeon() && !player->IsInCombat() && player->IsAlive();
    if (it->abandoned || !OwnsGroup(job, player->GetGroup(),false)) return false;
    if (player->IsBeingTeleported())
    {
        auto const& dest = player->GetTeleportDest();
        auto const& entry = job.entrance;
        return it->heroicEntryPending && dest.GetMapId() == entry.target_mapId &&
            std::abs(dest.GetPositionX()-entry.target_X) < 0.1f && std::abs(dest.GetPositionY()-entry.target_Y) < 0.1f &&
            std::abs(dest.GetPositionZ()-entry.target_Z) < 0.1f;
    }
    // Only the job's own fight or wipe is projected away. An outside fight/takeover remains independent.
    return Present(job, player) || (AtOrigin(*it,player) && !player->IsInCombat() && player->IsAlive());
#else
    return false;
#endif
}

LeeroyCommandResult StopMemberDungeon([[maybe_unused]] std::string const& start, [[maybe_unused]] bool ownerRequest)
{
#if LEEROY_HAS_DUNGEON_CLEAR
    if (active && Dungeon(*active) && active->event.id == start)
    {
        Stop(*active, ownerRequest ? "preempted" : "stopped");
        return {true, {}};
    }
#endif
    return {false,"unknown_dungeon"};
}

bool OfflineRaidOwns(uint32 guid)
{
    if (DungeonRecoveryConflicts({guid}, false)) return true;
#if LEEROY_HAS_DUNGEON_CLEAR
    return active && (active->command.leaderGuid == guid
        || std::find(active->command.members.begin(), active->command.members.end(), guid) != active->command.members.end()
        || (active->stage == Stage::Grouping && active->bodies.contains(guid)
            && std::find(active->command.reserves.begin(), active->command.reserves.end(), guid)
                != active->command.reserves.end()));
#else
    return false;
#endif
}

OfflineFighters OfflineRaidFighters()
{
    OfflineFighters out;
#if LEEROY_HAS_DUNGEON_CLEAR
    if (!active || active->mode != RaidJobMode::Offline || active->stage != Stage::Running || !active->event.instanceId)
        return out;
    out.leader = active->command.leaderGuid;
    out.map = active->command.mapId;
    out.instance = active->event.instanceId;
    for (Member const& member : active->members)
    {
        if (member.finished || member.abandoned)
            continue;
        Player* player = FindOnline(member.guid);
        if (InJobGroup(*active, player) && player->GetMapId() == active->command.mapId
            && player->GetInstanceId() == active->event.instanceId)
            out.guids.push_back(member.guid);
    }
#endif
    return out;
}

std::string AdmitTrainingRun(std::string const& handle, std::vector<std::uint32_t> const& guids, uint32 leader)
{
#if LEEROY_HAS_DUNGEON_CLEAR
    if (active && Dungeon(*active) && !handle.empty()) return "training_run_ownership";
    if (handle.empty())
        return std::any_of(guids.begin(), guids.end(), OfflineRaidOwns) ? "training_run_required" : "";
    if (!active || active->event.trainingRun != handle || active->trainingSealed
        || active->stage != Stage::Running || (leader && leader != active->command.leaderGuid)
        || !CleanupProofs().Admits(handle, guids)) return "training_run_closed";
    auto& job = *active;
    auto* receipt = CleanupProofs().Find(handle);
    if (!receipt || !job.trainingToken || receipt->token != job.trainingToken || !Driver(job)
        || job.guild != LeeroyModule::Instance().GuildId() || job.human != HumanGuid()
        || receipt->scope != Training::RunScope{job.command.mapId, job.event.instanceId, job.guild, job.human,
                                               job.group.GetRawValue()}) return "training_run_ownership";
    auto* group = FindGroup(job);
    if (!OwnsGroup(job, group) || group->GetMembersCount() != job.members.size()
        || group->GetLeaderGUID() != Guid(job.command.leaderGuid))
        return "training_run_ownership";
    auto targets = guids;
    if (leader) // DC settings/control affect the whole original roster, not just the leader.
    {
        targets.clear();
        for (auto const& member : job.members) targets.push_back(member.guid);
    }
    for (auto guid : targets)
    {
        auto* player = FindOnline(guid);
        auto member = std::find_if(job.members.begin(), job.members.end(), [&](auto const& m) { return m.guid == guid; });
        if (member == job.members.end() || !member->masterAssigned || member->masterReleased || member->finished
            || !Present(job, player) || Identity(GET_PLAYERBOT_AI(player)->GetMaster()) != job.driverBody.player)
            return "training_run_ownership";
    }
    job.trainingTouched = true;
    return {};
#else
    (void)guids; (void)leader;
    return handle.empty() ? "" : "training_run_closed";
#endif
}

LeeroyCommandResult HandleGetTrainingCleanup(nlohmann::json const& message)
{
    std::string error;
    auto command = Training::ParseGetTrainingCleanup(message, error);
    if (!command) return Fail(std::move(error));
    LeeroyModule::Instance().Publish(EncodeEvent(NowUnixMs(), Training::MakeTrainingCleanup(
        message.at("id").get<std::string>(), command->trainingRun, CleanupProofs().Find(command->trainingRun))), false);
    return {true, {}}; // Cleanup evidence is available even when training/guild admission is disabled.
}

bool OfflineRaidCanClearTraining([[maybe_unused]] uint32 leader, [[maybe_unused]] uint64 token)
{
#if LEEROY_HAS_DUNGEON_CLEAR
    if (!active || active->command.leaderGuid != leader || !token || active->trainingToken != token) return false;
    auto& job = *active;
    if (Benchmark(job)) return BenchmarkCanClearRun(leader, token);
    auto* player = FindOnline(leader);
    auto* receipt = CleanupProofs().Find(job.event.trainingRun);
    if (!(job.event.trainingRun.empty() || TrainingReceiptAccepted(receipt != nullptr, receipt && receipt->revoked,
            receipt && receipt->token == token, Dungeon(job), job.releasing))
        || job.guild != LeeroyModule::Instance().GuildId() || job.human != HumanGuid()) return false;
    PlayerbotAI* ai = player ? GET_PLAYERBOT_AI(player) : nullptr;
    auto member = std::find_if(job.members.begin(), job.members.end(),
        [leader](Member const& candidate) { return candidate.guid == leader; });
    bool const atOriginInGroup = member != job.members.end() && AtOrigin(*member, player) && InJobGroup(job, player);
    return JobTrainingClearProved(Dungeon(job), job.releasing,
        Driver(job) && ai && Identity(ai->GetMaster()) == job.driverBody.player, Present(job, player), atOriginInGroup);
#else
    return false;
#endif
}

bool RestoreOfflineTraining()
{
#if LEEROY_HAS_DUNGEON_CLEAR
    try
    {
    if (!active || Benchmark(*active) || active->event.trainingRun.empty()) return true;
    auto& job = *active;
    job.trainingSealed = true;
    CleanupProofs().Seal(job.event.trainingRun);
    if (!CancelTrainingBotJobs(job.event.trainingRun)) return false;
    if (job.trainingRestored) return true;
    auto* proof = CleanupProofs().Find(job.event.trainingRun);
    if (!proof || proof->revoked || !Driver(job)
        || job.guild != LeeroyModule::Instance().GuildId() || job.human != HumanGuid()) return false;
    for (auto& member : job.members)
    {
        if (!member.masterAssigned || member.journalRestored) continue;
        auto* player = FindOnline(member.guid);
        bool const untouchedAtOrigin = Controlled(job, player) && !job.trainingTouched && AtOrigin(member, player)
            && !Training::HasTrainingJournal(member.guid) && InJobGroup(job, player);
        if ((!Present(job, player) && !untouchedAtOrigin)
            || Identity(GET_PLAYERBOT_AI(player)->GetMaster()) != job.driverBody.player)
            return false;
        if (!Training::RestoreJournaled(player, "*")) return false;
        member.journalRestored = true;
    }
    if (job.trainingToken)
    {
        if (!Training::ClearTrainingRun(job.command.leaderGuid, job.trainingToken)) return false;
        job.trainingToken = 0;
    }
    if (!RestoreWaitOverride(job) || !CleanupProofs().Restored(job.event.trainingRun, true)) return false;
    job.trainingRestored = true; // Ordinary DC continues with its defaults; this handle never reopens.
    }
    catch (...) { return false; } // A failed world callback retains the sealed recovery reservation.
#endif
    return true;
}

bool OfflineTrainingCleanupPending()
{
#if LEEROY_HAS_DUNGEON_CLEAR
    return active && active->trainingSealed && !active->trainingRestored && !active->event.trainingRun.empty();
#else
    return false;
#endif
}

bool BenchmarkRunning()
{
#if LEEROY_HAS_DUNGEON_CLEAR
    return active && Benchmark(*active);
#else
    return false;
#endif
}

bool BenchmarkOwnsRun([[maybe_unused]] uint32 leader)
{
#if LEEROY_HAS_DUNGEON_CLEAR
    if (!active || !Benchmark(*active) || active->command.leaderGuid != leader || !active->event.instanceId
        || active->stage == Stage::TearingDown
        || active->human != HumanGuid() || active->guild != LeeroyModule::Instance().GuildId()
        || !Driver(*active) || !OwnsGroup(*active, FindGroup(*active))) return false;
    auto* player = FindOnline(leader);
    if (!Present(*active, player) || player->GetGroup()->GetLeaderGUID() != Guid(leader)) return false;
    for (auto const& member : active->members)
    {
        auto* bot = FindOnline(member.guid);
        if (!InJobGroup(*active, bot) || !GET_PLAYERBOT_AI(bot)->GetMaster()
            || Identity(GET_PLAYERBOT_AI(bot)->GetMaster()) != active->driverBody.player
            || Training::DummyTrialOwns(member.guid)) return false;
    }
    return true;
#else
    return false;
#endif
}

bool BenchmarkCanClearRun([[maybe_unused]] uint32 leader, [[maybe_unused]] uint64 token)
{
#if LEEROY_HAS_DUNGEON_CLEAR
    if (!active || !Benchmark(*active) || active->command.leaderGuid != leader
        || !token || active->trainingToken != token) return false;
    auto member = std::find_if(active->members.begin(), active->members.end(),
        [leader](Member const& candidate) { return candidate.guid == leader; });
    auto* player = FindOnline(leader);
    if (member == active->members.end() || !Controlled(*active, player)
        || !BenchmarkRecoveryLocation(*active, *member, player)
        || (player->GetGroup() && player->GetGroup()->GetGUID() != active->group)) return false;
    auto master = Identity(GET_PLAYERBOT_AI(player)->GetMaster());
    return member->masterReleased ? master == 0 : master == active->driverBody.player;
#else
    return false;
#endif
}

void EndBenchmark([[maybe_unused]] std::string const& reason)
{
#if LEEROY_HAS_DUNGEON_CLEAR
    if (!active || !Benchmark(*active)) return;
    Stop(*active, reason);
    // May be called by the training-off hook after the guild ticker already ran this frame.
    if (RunTeardown(*active)) active.reset();
#endif
}

void BenchmarkPlayerLogout([[maybe_unused]] uint32 guid)
{
#if LEEROY_HAS_DUNGEON_CLEAR
    if (!active) return;
    bool owned = false;
    if (auto body = active->bodies.find(guid); body != active->bodies.end())
    {
        body->second.Revoke();
        owned = true;
    }
    if (guid == active->driver.GetCounter()) { active->driverBody.Revoke(); owned = true; }
    if (owned)
    {
        CleanupProofs().Revoke(active->event.trainingRun);
        active->trainingSealed = true;
        if (active->rewardToken) Training::BenchmarkRewards().Revoke(active->rewardToken);
        Stop(*active, "participant_logout", true);
    }
    // The lifecycle hook only revokes ownership. The next world tick performs bounded cleanup.
#endif
}

void BenchmarkPlayerLogin([[maybe_unused]] uint32 guid)
{
#if LEEROY_HAS_DUNGEON_CLEAR
    if (active && Benchmark(*active) && (guid == active->human || guid == HumanGuid()))
        Stop(*active, "human_online"); // Latch even if the human logs out before the next world update.
#endif
}

void SweepLeftoverGroups()
{
#if LEEROY_HAS_DUNGEON_CLEAR
    if (active || !GuildEnabled() || !KeepCast())
        return;
    std::set<ObjectGuid> visited;
    for (uint32 low : CastMembers())
    {
        Player* player = FindOnline(low);
        Group* group = player ? player->GetGroup() : nullptr;
        if (!group || !group->isRaidGroup() || group->isLFGGroup() || group->isBGGroup() || group->isBFGroup()
            || !visited.insert(group->GetGUID()).second || !IsCast(group->GetLeaderGUID().GetCounter()))
            continue;
        std::vector<LeftoverMember> members;
        for (auto const& slot : group->GetMemberSlots())
        {
            LeftoverMember state;
            state.human = slot.guid.GetCounter() == HumanGuid();
            state.cast = IsCast(slot.guid.GetCounter());
            state.reserved = DcTestRunManager::Instance().IsReserved(slot.guid);
            if (Player* member = FindOnline(slot.guid.GetCounter()))
            {
                if (PlayerbotAI* ai = GET_PLAYERBOT_AI(member); ai && DcRun::Of(ai).enabled)
                    state.driven = true; // An actively driven raid is not a leftover group from a server restart.
                state.inCombat = member->IsInCombat();
                { InstanceScript* script = member->IsInWorld() ? member->GetInstanceScript() : nullptr;
                  state.inEncounter = script && script->IsEncounterInProgress(); }
            }
            members.push_back(state);
        }
        LeftoverVerdict const verdict = DecideLeftoverGroup(members);
        if (verdict == LeftoverVerdict::KeepNotOwned)
            continue;
        if (verdict != LeftoverVerdict::Disband)
        {
            // The sweep runs once a minute, so this logs once per group per minute.
            LOG_INFO("module.leeroy", "leeroy: leftover_cast_raid_kept guid={} reason={}",
                group->GetLeaderGUID().GetCounter(), LeftoverVerdictCode(verdict));
            continue;
        }
        ObjectGuid const leader = group->GetLeaderGUID();
        group->Disband();
        LOG_INFO("module.leeroy", "leeroy: disbanded leftover cast raid led by guid {}", leader.GetCounter());
    }
#endif
}

void RegisterOfflineRaidHandler()
{
    Realm::RegisterDayOwnerCheck("start_offline_raid", HandleStartOfflineRaid);
    RegisterCommand("day_prepare_offline_driver", [](nlohmann::json const& message) -> LeeroyCommandResult {
        if (!message.contains("day_driver_ticket") || !message.contains("day_check") || message.contains("day_prepared"))
            return Fail("day_owner_scope");
        return HandleStartOfflineRaid(message);
    });
    RegisterCommand("start_offline_raid", HandleStartOfflineRaid);
    RegisterCommand("offline_raid_stop", HandleStopOfflineRaid);
}
}
