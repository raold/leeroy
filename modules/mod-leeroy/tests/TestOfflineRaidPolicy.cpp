// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "LeeroyOfflineRaidPolicy.h"
#include "LeeroyGuildCommands.h"
#include "LeeroyRealmCleanup.h"
#include "TestHarness.h"

#include <fstream>
#include <iterator>
#include <limits>

using namespace Leeroy::Guild;

LEEROY_TEST(OfflineRaid_NoProgressRunsWithoutHeartbeatsAndWaitsForSafeState)
{
    OfflineProgressClock clock;
    clock.Tick(1800000);
    CHECK(!clock.Expired(1800000, false)); // setup is not a started encounter baseline
    clock.Progress();
    clock.Tick(1799999);
    CHECK(!clock.Expired(1800000, false));
    clock.Tick(1);
    CHECK(clock.Expired(1800000, false));
    CHECK(!clock.Expired(1800000, true));
    CHECK(!clock.Expired(1800000, std::nullopt));
    CHECK(!clock.Expired(0, false)); // omitted by an older mind
    clock.Progress(); // new engagement, completion or wipe
    CHECK_EQ(clock.idleMs, 0u);
    CHECK(!clock.Expired(1800000, false));
    clock.Tick(std::numeric_limits<std::uint32_t>::max());
    clock.Tick(1);
    CHECK_EQ(clock.idleMs, std::numeric_limits<std::uint32_t>::max());
    CHECK(clock.Expired(360 * 60000, false));
}

LEEROY_TEST(OfflineRaid_ReservesAddHeadroomWithoutIncreasingRaidCapacity)
{
    auto ready = [](auto) { return std::string{}; };
    CHECK_EQ(AdmitOfflineReserves(10, 8, 8, {101, 102}, ready).accepted.size(), 2u);
    CHECK_EQ(AdmitOfflineReserves(25, 20, 20, {101, 102}, ready).accepted.size(), 2u);
    auto one = AdmitOfflineReserves(10, 8, 9, {101, 102}, ready);
    CHECK(one.accepted == std::vector<std::uint32_t>{101});
    CHECK_EQ(one.skipped.size(), 1u);
    CHECK_EQ(one.skipped.front().first, 102u);
    CHECK_EQ(one.skipped.front().second, "reserve_unused");
    CHECK_EQ(AdmitOfflineReserves(10, 8, 8, {101}, ready).accepted.size(), 1u);
    CHECK_EQ(AdmitOfflineReserves(10, 10, 9, {101, 102}, ready).accepted.size(), 1u);
    CHECK(AdmitOfflineReserves(10, 8, 8, {}, ready).accepted.empty());
}

LEEROY_TEST(OfflineRaid_ReserveRefusalUsesTheNextCandidateAndPreservesEvidence)
{
    auto admitted = AdmitOfflineReserves(10, 8, 8, {101, 102}, [](auto guid)
        { return guid == 101 ? std::string{"busy:realm_owner"} : std::string{}; });
    CHECK(admitted.accepted == std::vector<std::uint32_t>{102});
    CHECK_EQ(admitted.skipped.front().first, 101u);
    CHECK_EQ(admitted.skipped.front().second, "busy:realm_owner");
    auto full = AdmitOfflineReserves(10, 8, 10, {101, 102}, [](auto)
        { CHECK(false); return std::string{}; });
    CHECK(full.accepted.empty());
    CHECK_EQ(full.skipped.size(), 2u);
    CHECK_EQ(full.skipped.back().second, "reserve_unused");
}

LEEROY_TEST(OfflineRaid_HeadroomDoesNotLowerTheRunningMinimum)
{
    OfflineRaidLimits limits{6, 3, 180 * 60000, 8, 8};
    OfflineRaidState state{0, false, true, 10, 0, 0, 0, 12, true, 0, 0, 0};
    state.membersPresent = 9; // one member lost after starting with two reserves
    state.shortMs = OfflineShortRosterStopMs;
    CHECK(Decide(state, limits).verdict == Verdict::Continue);
    state.membersPresent = 8;
    CHECK(Decide(state, limits).verdict == Verdict::Continue);
    state.membersPresent = 7;
    CHECK_EQ(Decide(state, limits).reason, "too_few");
    state.membersPresent = 10;
    state.leaderPresent = false;
    CHECK_EQ(Decide(state, limits).reason, "leader_lost");
}

LEEROY_TEST(OfflineRaid_StopRequiresConnectedMindAndOwnedLiveJob)
{
    CHECK(OfflineStopError(true, true, false, false, false, false).empty());
    CHECK_EQ(OfflineStopError(false, true, false, false, false, false), "mind_disconnected");
    CHECK_EQ(OfflineStopError(true, false, false, false, false, false), "unknown_raid");
    CHECK_EQ(OfflineStopError(true, false, true, false, false, false), "raid_finished");
    CHECK_EQ(OfflineStopError(true, true, false, false, false, true), "boss_engaged");
    CHECK_EQ(OfflineStopError(true, true, false, false, false, std::nullopt), "encounters_unavailable");
}

LEEROY_TEST(OfflineRaid_StopIsIdempotentDuringOwnedTeardown)
{
    CHECK(OfflineStopError(true, true, false, true, true, std::nullopt).empty());
    CHECK_EQ(OfflineStopError(true, true, false, true, false, false), "raid_finishing");
    CHECK_EQ(OfflineStopError(true, false, true, true, true, false), "raid_finished");
}

LEEROY_TEST(OfflineRaid_ProgressIsEngageKillOrWipeNotLoadedGridOrSameState)
{
    CHECK(BossProgress(0, 1)); CHECK(BossProgress(1, 3)); CHECK(BossProgress(1, 2));
    CHECK(BossProgress(1, 0)); CHECK(!BossProgress(5, 0)); CHECK(!BossProgress(1, 1));
    CHECK(!BossProgress(0, 0)); CHECK(!BossProgress(3, 3));
}

LEEROY_TEST(OfflineRaid_StopTargetIsBoundedAndTyped)
{
    std::string error;
    CHECK_EQ(*ParseOfflineRaidStop({{"raid_id", "raid1"}}, error), "raid1");
    CHECK(error.empty());
    for (auto value : {nlohmann::json(nullptr), nlohmann::json(true), nlohmann::json(3),
        nlohmann::json(""), nlohmann::json(std::string(129, 'a')), nlohmann::json("bad\nid")})
    {
        CHECK(!ParseOfflineRaidStop({{"raid_id", value}}, error));
        CHECK_EQ(error, "bad field: raid_id");
    }
    CHECK(!ParseOfflineRaidStop(nlohmann::json::object(), error));
    CHECK(ParseOfflineRaidStop({{"raid_id", std::string(128, 'a')}}, error).has_value());
}

LEEROY_TEST(OfflineRaid_ProgressFieldsAreAdditiveAndPreserveZeroAndFalse)
{
    JobEvent e;
    CHECK(!MakeJobEvent(e).contains("boss_engaged"));
    e.membersInInstance = 0; e.lastProgressTs = 123; e.bossEngaged = false;
    auto j = MakeJobEvent(e);
    CHECK_EQ(j.at("members_in_instance"), 0);
    CHECK_EQ(j.at("last_progress_ts"), 123);
    CHECK_EQ(j.at("boss_engaged"), false);
    CHECK(!j.contains("dc_state"));
    e.dcState = "door";
    CHECK_EQ(MakeJobEvent(e).at("dc_state"), "door");
}

namespace
{
OfflineRaidLimits const limits{6, 3, 180 * 60000, 8, 8};
OfflineRaidState Base() { return {0, false, true, 10, 0, 0, 0, 12, true, 0, 0, 0}; }
}

LEEROY_TEST(OfflineRaid_HumanOnlineBeatsEverything)
{
    auto state = Base();
    state.humanOnline = true;
    state.elapsedMs = 1000000000;
    state.wipes = 99;
    state.leaderPresent = false;
    CHECK(Decide(state, limits).verdict == Verdict::Done);
    CHECK_EQ(Decide(state, limits).reason, "human_login");
}

LEEROY_TEST(OfflineRaid_Order)
{
    auto state = Base();
    state.elapsedMs = limits.timeoutMs - 1;
    CHECK(Decide(state, limits).verdict == Verdict::Continue);
    state.elapsedMs = limits.timeoutMs;
    CHECK_EQ(Decide(state, limits).reason, "timeout");
    state = Base();
    state.leaderPresent = false;
    state.membersPresent = 7;
    state.shortMs = OfflineShortRosterStopMs;
    CHECK_EQ(Decide(state, limits).reason, "leader_lost");
    state.leaderPresent = true;
    state.wipes = 6;
    state.maxWipesOnOneBoss = 3;
    CHECK_EQ(Decide(state, limits).reason, "too_few");
    state.membersPresent = 8;
    CHECK_EQ(Decide(state, limits).reason, "boss_wipe_cap");
    state.maxWipesOnOneBoss = 2;
    CHECK_EQ(Decide(state, limits).reason, "wipe_cap");
    state.wipes = 5;
    state.bossesDone = 12;
    CHECK_EQ(Decide(state, limits).reason, "cleared");
}

LEEROY_TEST(OfflineRaid_EmptyOrInconsistentBossRosterNeverClaimsCleared)
{
    auto state = Base();
    state.bossesTotal = 0;
    CHECK(Decide(state, limits).verdict == Verdict::Continue);
    state.bossesDone = 1;
    CHECK(Decide(state, limits).verdict == Verdict::Continue);
    state.bossesTotal = 1;
    state.bossesDone = 2;
    CHECK(Decide(state, limits).verdict == Verdict::Continue);
}

LEEROY_TEST(OfflineRaid_DcStopped)
{
    auto state = Base();
    state.dcEnabled = false;
    state.dcOffMs = 29999;
    CHECK(Decide(state, limits).verdict == Verdict::Continue);
    state.dcOffMs = 30000;
    CHECK(Decide(state, limits).verdict == Verdict::Restart);
    CHECK_EQ(Decide(state, limits).reason, "dc_stopped");
    state.restarts = 8;
    CHECK(Decide(state, limits).verdict == Verdict::Done);
    CHECK_EQ(Decide(state, limits).reason, "dc_stalled");
    state.dcEnabled = true;
    CHECK(Decide(state, limits).verdict == Verdict::Continue);
}

LEEROY_TEST(OfflineRaid_ClearedWinsOverRestartButNeverOverWipeCap)
{
    auto state = Base();
    state.bossesDone = state.bossesTotal;
    state.dcEnabled = false;
    state.dcOffMs = 30000;
    state.restarts = 8;
    CHECK_EQ(Decide(state, limits).reason, "cleared");
    state.wipes = 6;
    CHECK_EQ(Decide(state, limits).reason, "wipe_cap");
}

LEEROY_TEST(OfflineRaid_IsWipe)
{
    CHECK(IsWipe(1, 0));
    CHECK(IsWipe(1, 2));
    CHECK(!IsWipe(1, 3));
    CHECK(!IsWipe(0, 0));
    CHECK(!IsWipe(3, 0));
    CHECK(!IsWipe(2, 0));
    CHECK(!IsWipe(1, 1));
    CHECK(!IsWipe(5, 2));
}

LEEROY_TEST(OfflineRaid_FreshCopyAcceptsBossesWhoseGridsHaveNotLoaded)
{
    // NOT_STARTED 0, IN_PROGRESS 1, FAIL 2, DONE 3, SPECIAL 4, TO_BE_DECIDED 5. A new ICC copy entered at
    // the door reads Marrowgar as 0 and every later boss as 5 until its grid loads.
    CHECK(FreshEncounters({0, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5}, 0));
    CHECK(FreshEncounters({5, 5, 5, 5, 5}, 0));
    CHECK(FreshEncounters({0, 0, 0}, 0));
    CHECK(!FreshEncounters({0, 3, 5}, 0));
    CHECK(!FreshEncounters({5, 5, 3}, 0));
    CHECK(!FreshEncounters({0, 5, 5}, 1u << 2));  // A saved copy's credit counts even before its boss loads.
    CHECK(!FreshEncounters({}, 0));
}

LEEROY_TEST(OfflineRaid_TimersSaturateInsteadOfExtendingTheRunAfterOverflow)
{
    auto const maximum = std::numeric_limits<std::uint32_t>::max();
    CHECK_EQ(AdvanceElapsed(100, 20), 120u);
    CHECK_EQ(AdvanceElapsed(maximum - 5, 5), maximum);
    CHECK_EQ(AdvanceElapsed(maximum - 5, 6), maximum);
    CHECK_EQ(AdvanceElapsed(maximum, maximum), maximum);
    auto state = Base();
    state.elapsedMs = AdvanceElapsed(maximum - 5, 6);
    CHECK_EQ(Decide(state, limits).reason, "timeout");
}

LEEROY_TEST(OfflineRaid_RuntimeDisableAndDriverLossStopSetupAndRestarts)
{
    CHECK(OfflineRaidStopReason(false, true, true, true, 10, 100).empty());
    CHECK_EQ(OfflineRaidStopReason(false, false, true, true, 10, 100), "module_disabled");
    CHECK_EQ(OfflineRaidStopReason(false, true, false, true, 10, 100), "keep_cast_off");
    CHECK_EQ(OfflineRaidStopReason(false, true, true, false, 10, 100), "driver_lost");
    CHECK_EQ(OfflineRaidStopReason(false, false, false, false, 100, 100), "timeout");
    CHECK_EQ(OfflineRaidStopReason(true, false, false, false, 100, 100), "human_login");
    CHECK_EQ(OfflineRaidStopReason(false, true, true, true, 10, 100, false), "instance_strategies_off");
    CHECK_EQ(OfflineRaidStopReason(true, true, true, true, 10, 100, false), "human_login");
}

LEEROY_TEST(OfflineRaid_StrayRecallWaitsForGraceAndSafeOwnership)
{
    OfflineRecall recall;
    CHECK(recall.Observe(false, true, 29999) == RecallAction::Wait);
    CHECK(recall.Observe(false, false, 1) == RecallAction::Wait);
    CHECK_EQ(recall.attempts, 0u);
    // Unsafe means no mutation: combat, unknown encounters, foreign body/group,
    // PvP, transfers, dead bodies or an unproven destination all use this path.
    CHECK(recall.Observe(false, false, 60000) == RecallAction::Wait);
    CHECK(recall.Observe(false, true, 0) == RecallAction::Summon);
    CHECK_EQ(recall.attempts, 1u);
}

LEEROY_TEST(OfflineRaid_StrayRecallRequiresObservedArrivalAndBoundsRetries)
{
    OfflineRecall recall;
    CHECK(recall.Observe(false, true, 30000) == RecallAction::Summon);
    recall.pending = true; // TeleportTo accepted, but it has not arrived.
    CHECK(recall.Observe(false, true, 59999) == RecallAction::Wait);
    CHECK(recall.Observe(false, true, 1) == RecallAction::Summon);
    CHECK_EQ(recall.attempts, 2u);
    CHECK(recall.Observe(true, false, 0) == RecallAction::Arrived);
    CHECK(recall.Observe(true, false, 0) == RecallAction::Wait);
    CHECK_EQ(recall.absentMs, 0u);
    CHECK_EQ(recall.attempts, 2u); // Returning does not grant another unlimited budget.
    CHECK(recall.Observe(false, true, 30000) == RecallAction::Wait);
    CHECK(recall.Observe(false, true, 30000) == RecallAction::Summon);
    CHECK_EQ(recall.attempts, 3u);
    CHECK(recall.Observe(false, true, std::numeric_limits<std::uint32_t>::max()) == RecallAction::Wait);
}

LEEROY_TEST(OfflineRaid_RefusedRecallCostsAnAttemptAndNeverReportsArrival)
{
    OfflineRecall recall;
    for (unsigned i = 0; i < OfflineRecallAttempts; ++i)
    {
        CHECK(recall.Observe(false, true, OfflineRecallRetryMs) == RecallAction::Summon);
        recall.pending = false; // A refused TeleportTo is not a completed recovery.
    }
    CHECK(recall.Observe(true, true, 1) == RecallAction::Wait);
    CHECK(recall.Observe(false, true, OfflineRecallRetryMs) == RecallAction::Wait);
}

LEEROY_TEST(OfflineRaid_RecallDoesNotWeakenMinimumRosterOrLeaderStops)
{
    auto state = Base();
    state.membersPresent = 9;
    CHECK(Decide(state, limits).verdict == Verdict::Continue);
    state.membersPresent = 10; // An observed arrival restores roster strength.
    CHECK(Decide(state, limits).verdict == Verdict::Continue);
    state.membersPresent = 7;
    state.shortMs = OfflineShortRosterStopMs;
    CHECK_EQ(Decide(state, limits).reason, "too_few");
    state.membersPresent = 10;
    state.leaderPresent = false;
    CHECK_EQ(Decide(state, limits).reason, "leader_lost");
}

LEEROY_TEST(OfflineRaid_AShortRosterOrAMissingLeaderStopsOnlyOnceItHasLasted)
{
    // One tick's reading is not a lost raid: 2026-11-14 and 11-16 each stopped too_few in the very second
    // dungeon-clear teleported members to the tank.
    auto state = Base();
    state.membersPresent = 7;
    state.shortMs = OfflineShortRosterStopMs - 1;
    CHECK(Decide(state, limits).verdict == Verdict::Continue);
    state.shortMs = OfflineShortRosterStopMs;
    CHECK(Decide(state, limits).verdict == Verdict::Done);
    CHECK_EQ(Decide(state, limits).reason, "too_few");
    state = Base();
    state.leaderPresent = false;
    state.shortMs = OfflineShortRosterStopMs - 1;
    CHECK(Decide(state, limits).verdict == Verdict::Continue);
    state.shortMs = OfflineShortRosterStopMs;
    CHECK_EQ(Decide(state, limits).reason, "leader_lost");
    state.shortMs = std::numeric_limits<std::uint32_t>::max();
    CHECK_EQ(Decide(state, limits).reason, "leader_lost");
}

LEEROY_TEST(OfflineRaid_AShortRosterWaitsWithoutRestartingOrClaimingAClear)
{
    // An unreadable leader reads as dungeon-clear off; within the hold that is neither a restart nor a clear.
    auto state = Base();
    state.leaderPresent = false;
    state.shortMs = 1;
    state.dcEnabled = false;
    state.dcOffMs = 30000;
    CHECK(Decide(state, limits).verdict == Verdict::Continue);
    state.bossesDone = state.bossesTotal;
    CHECK(Decide(state, limits).verdict == Verdict::Continue);
    state.wipes = 6;
    CHECK(Decide(state, limits).verdict == Verdict::Continue);
    state.elapsedMs = limits.timeoutMs; // The timeout and his login never wait.
    CHECK_EQ(Decide(state, limits).reason, "timeout");
    state.humanOnline = true;
    CHECK_EQ(Decide(state, limits).reason, "human_login");
}

namespace
{
RunBody InsideBody()
{
    RunBody body;
    body.inJobGroup = body.inWorld = body.sameMap = body.sameCopy = true;
    return body;
}
}

LEEROY_TEST(OfflineRaid_ANearTeleportWithinTheCopyKeepsAMemberInside)
{
    auto body = InsideBody();
    CHECK(InsideRunInstance(body));
    body.teleportNear = true; // Stranded recovery, the raid-wipe regroup, the ToC floor drop, the Ulduar pass.
    CHECK(InsideRunInstance(body));
    body.worldport = true;    // A far teleport leaves the copy until it arrives.
    CHECK(!InsideRunInstance(body));
    body.teleportNear = false;
    CHECK(!InsideRunInstance(body));
}

LEEROY_TEST(OfflineRaid_InsideNeedsTheJobsGroupTheWorldTheMapAndTheCopy)
{
    for (bool RunBody::*field : {&RunBody::inJobGroup, &RunBody::inWorld, &RunBody::sameMap, &RunBody::sameCopy})
    {
        auto body = InsideBody();
        body.*field = false;
        CHECK(!InsideRunInstance(body));
        body.teleportNear = true;
        CHECK(!InsideRunInstance(body));
    }
}

LEEROY_TEST(OfflineRaid_AWholeRaidLyingDeadOutOfEveryFightRegroupsAfterTheHold)
{
    // 2026-11-15, ICC 10: all nine died at Lady Deathwhisper within 13 s; dungeon-clear stayed on with nobody
    // alive to run its rez recovery, and the raid lay dead for 30 minutes.
    FullWipeHold hold;
    CHECK(!hold.Observe(9, 9, true, false, OfflineFullWipeMs - 1));
    CHECK(hold.Observe(9, 9, true, false, 1));
    CHECK(hold.Observe(9, 9, true, false, 1000)); // Until dungeon-clear is off.
    CHECK(!hold.Observe(9, 9, false, false, 1000));
    CHECK_EQ(hold.heldMs, 0u);
    FullWipeHold saturated;
    CHECK(saturated.Observe(1, 1, true, false, std::numeric_limits<std::uint32_t>::max()));
    CHECK(saturated.Observe(1, 1, true, false, std::numeric_limits<std::uint32_t>::max()));
}

LEEROY_TEST(OfflineRaid_TheFullWipeClockRestartsWhileAnyoneLivesFightsOrDungeonClearIsOff)
{
    struct Reset { std::uint32_t inside, dead; bool dc; std::optional<bool> engaged; };
    for (auto const& reset : {Reset{9, 8, true, false}, Reset{9, 9, true, true}, Reset{9, 9, true, std::nullopt},
        Reset{9, 9, false, false}, Reset{0, 0, true, false}})
    {
        FullWipeHold hold;
        CHECK(!hold.Observe(9, 9, true, false, OfflineFullWipeMs - 1));
        CHECK(!hold.Observe(reset.inside, reset.dead, reset.dc, reset.engaged, 1000));
        CHECK_EQ(hold.heldMs, 0u);
        CHECK(!hold.Observe(9, 9, true, false, OfflineFullWipeMs - 1));
        CHECK(hold.Observe(9, 9, true, false, 1));
    }
}

namespace
{
RecallQuiet QuietRaid()
{
    RecallQuiet quiet;
    quiet.encounterKnown = quiet.driver = quiet.leaderAi = quiet.leaderMasterIsDriver = quiet.leaderAlive = true;
    return quiet;
}
RecallBody SafeBody()
{
    RecallBody body;
    body.inWorld = body.alive = body.difficultyMatches = body.destinationMatches = true;
    return body;
}
bool Recallable(RecallQuiet const& quiet, RecallBody const& body, RecallPvp const& pvp = {}, bool owned = true)
{
    return RecallSafe(quiet, owned, body, [&pvp] { return pvp; });
}
}

LEEROY_TEST(OfflineRaid_RecallSafeAdmitsOnlyAQuietOwnedFreeBody)
{
    CHECK(Recallable(QuietRaid(), SafeBody()));
    CHECK(!Recallable(QuietRaid(), SafeBody(), {}, false)); // A body this job does not hold is never moved.
    OfflineRecall recall;
    CHECK(recall.Observe(false, Recallable(QuietRaid(), SafeBody()), OfflineRecallGraceMs) == RecallAction::Summon);
}

// Each quiet-raid condition on its own must refuse: removing any one from the policy fails here.
LEEROY_TEST(OfflineRaid_RecallWaitsForEveryQuietRaidCondition)
{
    using Q = RecallQuiet;
    for (auto required : {&Q::encounterKnown, &Q::driver, &Q::leaderAi, &Q::leaderMasterIsDriver, &Q::leaderAlive})
    {
        auto quiet = QuietRaid();
        quiet.*required = false;
        CHECK(!Recallable(quiet, SafeBody()));
    }
    for (auto blocking : {&Q::bossEngaged, &Q::realmGroup, &Q::leaderGhost, &Q::leaderCombat, &Q::leaderTransport,
        &Q::leaderVehicle, &Q::memberCombat})
    {
        auto quiet = QuietRaid();
        quiet.*blocking = true;
        CHECK(!Recallable(quiet, SafeBody()));
    }
}

// Combat, transfer, bind and dungeon checks on the stray itself, one at a time.
LEEROY_TEST(OfflineRaid_RecallWaitsForEveryBodyCondition)
{
    using B = RecallBody;
    for (auto required : {&B::inWorld, &B::alive, &B::difficultyMatches, &B::destinationMatches})
    {
        auto body = SafeBody();
        body.*required = false;
        CHECK(!Recallable(QuietRaid(), body));
    }
    for (auto blocking : {&B::teleporting, &B::ghost, &B::combat, &B::flight, &B::transport, &B::vehicle,
        &B::pendingBind, &B::inDungeon})
    {
        auto body = SafeBody();
        body.*blocking = true;
        CHECK(!Recallable(QuietRaid(), body));
    }
}

LEEROY_TEST(OfflineRaid_RecallWaitsForEveryPvpAndWintergraspExposure)
{
    for (auto busy : {&RecallPvp::duel, &RecallPvp::battleground, &RecallPvp::battlegroundQueue,
        &RecallPvp::arenaObserved})
    {
        RecallPvp pvp;
        pvp.*busy = true;
        CHECK(RecallPvpBusy(pvp));
        CHECK(!Recallable(QuietRaid(), SafeBody(), pvp));
    }
    using Facts = Leeroy::Realm::WintergraspMemberFacts;
    for (auto member : {&Facts::foreignHistory, &Facts::inZone, &Facts::inBattlefieldGroup,
        &Facts::queued, &Facts::invited, &Facts::inWar})
    {
        RecallPvp pvp;
        pvp.wintergrasp.*member = true;
        CHECK(RecallPvpBusy(pvp));
        CHECK(!Recallable(QuietRaid(), SafeBody(), pvp));
        OfflineRecall recall;
        CHECK(recall.Observe(false, Recallable(QuietRaid(), SafeBody(), pvp), 30000) == RecallAction::Wait);
        CHECK_EQ(recall.attempts, 0u);
    }
}

// The battlefield and arena-observer lookups run last: never for a body in a dungeon,
// not owned, unsafe, or while the raid is not quiet.
LEEROY_TEST(OfflineRaid_RecallReadsPvpOnlyAfterCheaperChecksPass)
{
    int reads = 0;
    auto reader = [&reads] { ++reads; return RecallPvp{}; };
    auto dungeon = SafeBody();
    dungeon.inDungeon = true;
    CHECK(!RecallSafe(QuietRaid(), true, dungeon, reader));
    CHECK(!RecallSafe(QuietRaid(), false, SafeBody(), reader));
    auto loud = QuietRaid();
    loud.memberCombat = true;
    CHECK(!RecallSafe(loud, true, SafeBody(), reader));
    auto fighting = SafeBody();
    fighting.combat = true;
    CHECK(!RecallSafe(QuietRaid(), true, fighting, reader));
    CHECK_EQ(reads, 0);
    CHECK(RecallSafe(QuietRaid(), true, SafeBody(), reader));
    CHECK_EQ(reads, 1);
}

namespace
{
MasterFacts HeldMasterless()
{
    MasterFacts facts;
    facts.driver = facts.assigned = facts.sameBody = facts.inJobGroup = facts.masterEmpty = true;
    return facts;
}
}

// 2026-11-07: 3112 and 251 were in the raid group with an empty master (stock
// ResetAiAction), so teardown retained restore_ownership for both and never ended.
LEEROY_TEST(OfflineRaid_MasterlessHeldMemberGetsTheDriverBack)
{
    CHECK(ReassertDriverMaster(HeldMasterless()));
}

LEEROY_TEST(OfflineRaid_MasterRepairNeverSeizesABodyThisJobDoesNotHold)
{
    using M = MasterFacts;
    for (auto required : {&M::driver, &M::assigned, &M::sameBody, &M::inJobGroup, &M::masterEmpty})
    {
        auto facts = HeldMasterless();
        facts.*required = false; // masterEmpty false: a foreign, non-empty master stays someone else's.
        CHECK(!ReassertDriverMaster(facts));
    }
    for (auto blocking : {&M::released, &M::foreignLease, &M::masterIsDriver})
    {
        auto facts = HeldMasterless();
        facts.*blocking = true; // A released master is teardown's own act; never undo it.
        CHECK(!ReassertDriverMaster(facts));
    }
}

LEEROY_TEST(OfflineRaid_RestartDropsAnAbsentStrayAfterGraceWhenEnoughRemain)
{
    CHECK(DecideRestartRoster(OfflineRestartAbsentMs, 1, 9, true, 8) == RestartRoster::DropAbsent);
    CHECK(DecideRestartRoster(OfflineRestartAbsentMs, 2, 8, true, 8) == RestartRoster::DropAbsent);
    CHECK(DecideRestartRoster(OfflineRestartAbsentMs - 1, 1, 9, true, 8) == RestartRoster::Wait);
    CHECK(DecideRestartRoster(OfflineRestartAbsentMs, 0, 10, true, 8) == RestartRoster::Wait);
}

LEEROY_TEST(OfflineRaid_RestartKeepsTooFewAndLeaderRules)
{
    CHECK(DecideRestartRoster(OfflineRestartAbsentMs, 3, 7, true, 8) == RestartRoster::TooFew);
    // The leader is never dropped: its own absence waits for the restart timeout.
    CHECK(DecideRestartRoster(OfflineRestartAbsentMs, 1, 9, false, 8) == RestartRoster::Wait);
    CHECK(DecideRestartRoster(OfflineRestartAbsentMs * 10, 1, 9, false, 8) == RestartRoster::Wait);
}

LEEROY_TEST(OfflineRaid_LostJournalFreeMemberStopsBlockingAfterCleanupFails)
{
    CHECK(AbandonLostMember(false, true, false, OfflineCleanupFailMs));
    CHECK(!AbandonLostMember(false, true, false, OfflineCleanupFailMs - 1));
    CHECK(!AbandonLostMember(false, false, false, OfflineCleanupFailMs)); // Still ours: clean it up.
    CHECK(!AbandonLostMember(false, true, true, OfflineCleanupFailMs * 100)); // Its journal needs its own restore.
    CHECK(!AbandonLostMember(true, true, false, OfflineCleanupFailMs * 100)); // Benchmarks keep strict recovery.
}

LEEROY_TEST(OfflineRaid_StuckSlotReleasesTenMinutesAfterFailureWhenNothingIsHeld)
{
    CHECK(DecideSlotRelease(false, true, OfflineSlotReleaseMs, 0) == SlotRelease::Release);
    CHECK(DecideSlotRelease(false, true, OfflineSlotReleaseMs - 1, 0) == SlotRelease::Wait);
    CHECK(DecideSlotRelease(false, false, OfflineSlotReleaseMs * 10, 0) == SlotRelease::Keep); // No failure report yet.
}

LEEROY_TEST(OfflineRaid_StuckSlotStaysWhileAMemberIsProvablyHeld)
{
    CHECK(DecideSlotRelease(false, true, OfflineSlotReleaseMs, 1) == SlotRelease::Keep);
    CHECK(DecideSlotRelease(false, true, std::numeric_limits<std::uint32_t>::max(), 3) == SlotRelease::Keep);
    CHECK(DecideSlotRelease(true, true, OfflineSlotReleaseMs * 10, 0) == SlotRelease::Keep); // Never a benchmark.
}

// Live 2026-12-20 15:45:56: heroic 87ab1cfe logged cleanup_held held=5 after_ms=600045 and kept its slot for 15 h,
// its teardown waiting on guid 363, which had wandered off its origin while held and never came back by itself.
LEEROY_TEST(OfflineRaid_FailedHeroicReturnsAWanderedBodyOnceTheSlotWouldRelease)
{
    HeldBody const wandered{};
    CHECK(ReturnHeldBody(true, true, 600045, wandered));
    CHECK(ReturnHeldBody(true, true, OfflineSlotReleaseMs, wandered));
    CHECK(DecideSlotRelease(false, true, 600045, 0) == SlotRelease::Release); // Once its teardown finishes.
}

LEEROY_TEST(OfflineRaid_FailedHeroicLeavesItsBodiesUntilTheSameTenMinutes)
{
    HeldBody const wandered{};
    CHECK(!ReturnHeldBody(true, true, OfflineSlotReleaseMs - 1, wandered));
    CHECK(!ReturnHeldBody(true, false, OfflineSlotReleaseMs * 10, wandered)); // No cleanup_failed yet.
}

LEEROY_TEST(OfflineRaid_HeldBodyReturnNeverMovesAPlacedJournaledOrOwnedBody)
{
    HeldBody body{};
    body.placed = true; // In the copy or at its origin: the teardown already accepts it where it is.
    CHECK(!ReturnHeldBody(true, true, OfflineSlotReleaseMs * 10, body));
    body = {};
    body.trainingJournal = true; // Only a restore in place may clear it.
    CHECK(!ReturnHeldBody(true, true, OfflineSlotReleaseMs * 10, body));
    body = {};
    body.otherOwner = true;
    CHECK(!ReturnHeldBody(true, true, OfflineSlotReleaseMs * 10, body));
    body = {};
    body.teleporting = true; // Between maps: try again on a later tick.
    CHECK(!ReturnHeldBody(true, true, OfflineSlotReleaseMs * 10, body));
    body = {};
    CHECK(ReturnHeldBody(true, true, OfflineSlotReleaseMs * 10, body));
}

LEEROY_TEST(OfflineRaid_OnlyMemberHeroicsReturnHeldBodies)
{
    // Ordinary offline raids and benchmarks keep cleanup_held as it is.
    CHECK(!ReturnHeldBody(false, true, OfflineSlotReleaseMs * 10, HeldBody{}));
}

LEEROY_TEST(OfflineRaid_HeldBodyReturnSkipsABodyBusyWithSomeone)
{
    // A fight, a duel or other PvP, a trade or invite, a pending bind or a queue: not now, the next tick again.
    for (auto busy : {&StrayObservation::combat, &StrayObservation::pvp, &StrayObservation::dealing,
             &StrayObservation::pendingBind, &StrayObservation::queued})
    {
        StrayObservation seen;
        seen.*busy = true;
        auto const body = StrayReturnFacts(seen);
        CHECK(body.busy);
        CHECK(!ReturnHeldBody(true, true, OfflineSlotReleaseMs * 10, body));
    }
    CHECK(!StrayReturnFacts(StrayObservation{}).busy);
}

LEEROY_TEST(OfflineRaid_HeldBodyReturnStopsAfterTwentyReturns)
{
    HeldBody body{};
    body.returns = StrayReturnLimit - 1;
    CHECK(ReturnHeldBody(true, true, OfflineSlotReleaseMs * 10, body));
    CHECK(!StrayReturnsExhausted(true, true, OfflineSlotReleaseMs * 10, body));
    body.returns = StrayReturnLimit;
    CHECK(!ReturnHeldBody(true, true, OfflineSlotReleaseMs * 10, body));
    CHECK(StrayReturnsExhausted(true, true, OfflineSlotReleaseMs * 10, body)); // Logged once, then cleanup_held.
    CHECK_EQ(StrayReturnLimit, 20u);
    // Exhausted only for a body the rule would otherwise return.
    body.placed = true;
    CHECK(!StrayReturnsExhausted(true, true, OfflineSlotReleaseMs * 10, body));
    body = {};
    body.returns = StrayReturnLimit;
    body.busy = true;
    CHECK(!StrayReturnsExhausted(true, true, OfflineSlotReleaseMs * 10, body));
    body.busy = false;
    CHECK(!StrayReturnsExhausted(true, true, OfflineSlotReleaseMs - 1, body));
    CHECK(!StrayReturnsExhausted(false, true, OfflineSlotReleaseMs * 10, body));
}

LEEROY_TEST(OfflineRaid_StrayReturnFactsReduceWhatTheGameSees)
{
    StrayObservation seen;
    seen.returns = 7;
    auto body = StrayReturnFacts(seen);
    CHECK(!body.placed && !body.trainingJournal && !body.otherOwner && !body.teleporting && !body.busy);
    CHECK_EQ(body.returns, 7u);
    for (auto place : {&StrayObservation::inCopy, &StrayObservation::atOrigin})
    {
        StrayObservation placed;
        placed.*place = true;
        CHECK(StrayReturnFacts(placed).placed);
    }
    for (auto journal : {&StrayObservation::journal, &StrayObservation::runTouched})
    {
        StrayObservation journaled;
        journaled.*journal = true; // A run that touched the roster's settings counts as a journal on every body.
        CHECK(StrayReturnFacts(journaled).trainingJournal);
    }
    for (auto owner : {&StrayObservation::realmOwner, &StrayObservation::dummyTrial, &StrayObservation::trainingDc})
    {
        StrayObservation owned;
        owned.*owner = true;
        CHECK(StrayReturnFacts(owned).otherOwner);
    }
    StrayObservation moving;
    moving.teleporting = true;
    CHECK(StrayReturnFacts(moving).teleporting);
}

LEEROY_TEST(OfflineRaid_FailedHeroicKeepsItsSlotWhileAHandbackIsPending)
{
    // Past its disband, a handback still unfinished or unpersisted keeps the slot, for at most ten more minutes.
    CHECK(HoldSlotForHandbacks(true, true, true, 0));
    CHECK(HoldSlotForHandbacks(true, true, true, OfflineSlotReleaseMs - 1));
    CHECK(!HoldSlotForHandbacks(true, true, true, OfflineSlotReleaseMs));
    CHECK(!HoldSlotForHandbacks(true, true, false, 0)); // Every handback persisted.
    CHECK(!HoldSlotForHandbacks(true, false, true, 0)); // Never disbanded: recovery owns the rest, as today.
    CHECK(!HoldSlotForHandbacks(false, true, true, 0)); // Ordinary offline raids and benchmarks keep their rule.
}

LEEROY_TEST(OfflineRaid_HeroicLeaderBackAtItsOriginStillClearsItsTrainingRun)
{
    // JobTrainingClearProved(memberDungeon, releasing, masterIsDriver, inCopy, atOriginInGroup)
    CHECK(JobTrainingClearProved(true, false, true, true, false));
    CHECK(JobTrainingClearProved(true, false, true, false, true));  // Its teardown returned it there.
    CHECK(!JobTrainingClearProved(true, false, false, false, true)); // Someone else's bot by now.
    CHECK(!JobTrainingClearProved(true, false, true, false, false)); // Anywhere else.
    CHECK(!JobTrainingClearProved(false, false, true, false, true)); // Raids and benchmarks: in the copy only.
    CHECK(JobTrainingClearProved(false, false, true, true, false));
    // A member heroic giving its slot back ends its own registration: no training handle was ever admitted to it.
    CHECK(JobTrainingClearProved(true, true, false, false, false));
    CHECK(!JobTrainingClearProved(false, true, false, false, false));
}

LEEROY_TEST(OfflineRaid_HeroicTrainingCleanupFencesOnlyItsOwnFive)
{
    CHECK(CleanupFencesBody(true, true, true));
    CHECK(!CleanupFencesBody(true, true, false)); // Live 2026-12-20: every cast body was fenced for 15 h.
    CHECK(CleanupFencesBody(true, false, false)); // Offline raids and benchmarks: every body, as today.
    CHECK(CleanupFencesBody(true, false, true));
    CHECK(!CleanupFencesBody(false, true, true));
    CHECK(!CleanupFencesBody(false, false, false));
}

// Live 87ab1cfe: a body still walking at grouping was more than 5 yd from its origin 1.5 s later, and the entry
// check refused it. A member heroic holds its grouped, unsent bodies where they stand.
LEEROY_TEST(OfflineRaid_HeroicHoldsItsGroupedBodiesUntilSent)
{
    // DecideEntryHold(memberDungeon, settingUp, sent, fighting, alive, teleporting, riding, held)
    CHECK(DecideEntryHold(true, true, false, false, true, false, false, false) == EntryHold::Hold);
    CHECK(DecideEntryHold(true, true, false, false, true, false, false, true) == EntryHold::Hold); // Renewed every tick.
    // PM: a held body that enters a fight is let go at once, not frozen in it.
    CHECK(DecideEntryHold(true, true, false, true, true, false, false, true) == EntryHold::Release);
    CHECK(DecideEntryHold(true, true, false, false, false, false, false, true) == EntryHold::Release); // Dead.
    CHECK(DecideEntryHold(true, true, false, false, true, true, false, true) == EntryHold::Release);  // On its way.
    CHECK(DecideEntryHold(true, true, true, false, true, false, false, true) == EntryHold::Release);  // Sent.
    // A stop or a teardown (no longer setting up) lifts every hold: a failed setup leaves no AI delayed.
    CHECK(DecideEntryHold(true, false, false, false, true, false, false, true) == EntryHold::Release);
    // Nothing to undo for a body never held, and no hold outside setup.
    CHECK(DecideEntryHold(true, true, false, true, true, false, false, false) == EntryHold::None);
    CHECK(DecideEntryHold(true, false, false, false, true, false, false, false) == EntryHold::None);
    // Offline raids and benchmarks walk their own entry: never held.
    CHECK(DecideEntryHold(false, true, false, false, true, false, false, false) == EntryHold::None);
}

// Review r1 I1: Grouping records every body's origin on its first tick, then waits on seven receipt checkpoints (each
// an async commit and readback) before its last loop assigns the masters. A body walking at the start had nothing
// holding it all that time. It is held from the tick its origin is recorded: untouched and in no group is the job's.
LEEROY_TEST(OfflineRaid_HeroicHoldsABodyFromItsOriginRecording)
{
    // EntryHoldOwns(controlled, inJobGroup, touched, grouped)
    CHECK(EntryHoldOwns(true, false, false, false)); // Origin just recorded: untouched, in no group.
    CHECK(EntryHoldOwns(true, true, true, true));    // Added to the job's group.
    CHECK(!EntryHoldOwns(true, false, false, true)); // In someone else's group before ours took it.
    CHECK(!EntryHoldOwns(true, false, true, false)); // Touched, then out of the job's group again.
    CHECK(!EntryHoldOwns(true, false, true, true));
    CHECK(!EntryHoldOwns(false, false, false, false)); // The job no longer controls it.
    CHECK(!EntryHoldOwns(false, true, true, true));
    // So a body still walking when its origin is recorded is held, and stopped, on that very tick.
    bool const ours = EntryHoldOwns(true, false, false, false);
    CHECK(DecideEntryHold(true, ours, false, false, true, false, false, false) == EntryHold::Hold);
    CHECK(EntryHoldStops(false, true));
}

// Review r1 M1: a receipt wait can let the AI start a move between renewals; renewing only the AI delay left its spline
// carrying the "held" body away.
LEEROY_TEST(OfflineRaid_EachRenewalStopsAMovingHeldBody)
{
    // EntryHoldStops(held, moving)
    CHECK(EntryHoldStops(false, false)); // The first hold always stops it.
    CHECK(EntryHoldStops(false, true));
    CHECK(EntryHoldStops(true, true));   // A renewal finds it moving: stopped again.
    CHECK(!EntryHoldStops(true, false)); // A renewal finds it standing: the AI delay alone.
}

// Review r1 M3: clearing the MotionMaster of a body in a taxi flight ends the flight in mid-air. A riding body is
// never held, and a held one that rides is let go; the stage's own entry checks refuse it.
LEEROY_TEST(OfflineRaid_HoldNeverTouchesARidingBody)
{
    CHECK(DecideEntryHold(true, true, false, false, true, false, true, false) == EntryHold::None);
    CHECK(DecideEntryHold(true, true, false, false, true, false, true, true) == EntryHold::Release);
}

// Review r1 M2: the job's own per-member removal (not the exact disband) left a body groupless with groupReleased
// unset, so O1 counted it lost and abandoned it after 60 s while the job was still returning it.
LEEROY_TEST(OfflineRaid_JobsOwnRemovalIsNotALostBody)
{
    // HandbackBodyLost(controlled, grouped, inJobGroup, groupReleased, masterReleased, removedByJob, foreignMaster)
    CHECK(!HandbackBodyLost(true, true, true, false, false, false, false));  // In the job's group.
    CHECK(!HandbackBodyLost(true, false, false, true, false, false, false)); // The job's exact disband.
    CHECK(!HandbackBodyLost(true, false, false, false, true, false, false)); // The job's own removal: master released.
    CHECK(HandbackBodyLost(true, false, false, false, false, false, false));  // The core's dissolve: a wanderer, lost.
    CHECK(HandbackBodyLost(true, true, false, false, true, true, false));     // In another group.
    CHECK(HandbackBodyLost(false, true, true, false, false, false, false));   // The job no longer controls it.
    CHECK(HandbackBodyLost(false, false, false, false, true, true, false));   // ...whoever left it groupless.
    CHECK(HandbackBodyLost(true, true, true, false, false, false, true));     // Another master.
}

// Review r2 N3: a setup that failed mid-Grouping leaves bodies whose master was never assigned. The teardown removes
// each from the group itself, but no master is released for it, so the body looked dissolved out from under the job.
LEEROY_TEST(OfflineRaid_JobsOwnRemovalWithNoMasterIsNotALostBody)
{
    CHECK(!HandbackBodyLost(true, false, false, false, false, true, false));
    CHECK(HandbackBodyLost(true, false, false, false, false, false, false)); // Not removed by the job: still lost.
}

// Review r1 M5: a body's lost clock is a stage time; when a new stage restarts that clock, its grace restarts from the
// new clock instead of underflowing.
LEEROY_TEST(OfflineRaid_LostClockRestartsWithItsStage)
{
    std::optional<std::uint32_t> since;
    CHECK_EQ(LostFor(true, 50000, since), 0u);
    CHECK_EQ(LostFor(true, 59000, since), 9000u);
    CHECK_EQ(LostFor(true, 1000, since), 0u); // The stage clock restarted.
    CHECK(since.has_value() && *since == 1000u);
    CHECK_EQ(LostFor(true, 1000 + OfflineCleanupFailMs, since), OfflineCleanupFailMs);
}

// Review O2: abandonment counted the teardown's stage clock, so a body first lost a minute into the teardown was
// abandoned on that same tick. Each body now gets its own 60 s.
LEEROY_TEST(OfflineRaid_LostBodyIsAbandonedOnItsOwnClock)
{
    std::optional<std::uint32_t> since;
    CHECK_EQ(LostFor(false, 120000, since), 0u);
    CHECK(!since.has_value());
    CHECK_EQ(LostFor(true, 120000, since), 0u); // First lost two minutes into the teardown.
    CHECK(!AbandonLostMember(false, true, false, LostFor(true, 120000, since)));
    CHECK_EQ(LostFor(true, 120000 + OfflineCleanupFailMs - 1, since), OfflineCleanupFailMs - 1);
    CHECK(!AbandonLostMember(false, true, false, LostFor(true, 120000 + OfflineCleanupFailMs - 1, since)));
    CHECK(AbandonLostMember(false, true, false, LostFor(true, 120000 + OfflineCleanupFailMs, since)));
    // Held again: forgotten, so a later loss starts its own grace.
    CHECK_EQ(LostFor(false, 200000, since), 0u);
    CHECK(!since.has_value());
    CHECK_EQ(LostFor(true, 300000, since), 0u);
    CHECK_EQ(LostFor(true, 300500, since), 500u);
}

// Review N4: a logout revokes the job's cleanup receipt, and a releasing heroic still logged training_run_cleared=false.
LEEROY_TEST(OfflineRaid_ReleasingHeroicClearsPastALogoutRevokedReceipt)
{
    // TrainingReceiptAccepted(exists, revoked, ownToken, memberDungeon, releasing)
    CHECK(TrainingReceiptAccepted(true, false, true, false, false));
    CHECK(TrainingReceiptAccepted(true, false, true, true, false));
    CHECK(TrainingReceiptAccepted(true, true, true, true, true));    // N4: no handle was admitted to a heroic.
    CHECK(!TrainingReceiptAccepted(true, true, true, true, false));  // A heroic still running: the logout ends it.
    CHECK(!TrainingReceiptAccepted(true, true, true, false, true));  // Raids and benchmarks keep the strict rule.
    CHECK(!TrainingReceiptAccepted(true, true, false, true, true));  // Never another job's token.
    CHECK(!TrainingReceiptAccepted(true, false, false, true, true));
    CHECK(!TrainingReceiptAccepted(false, false, true, true, true)); // No receipt at all.
}

namespace
{
std::string ReadSource(char const* file)
{
    std::ifstream in(std::string(LEEROY_SOURCE "/") + file);
    return {std::istreambuf_iterator<char>(in), {}};
}

std::string FunctionText(std::string const& text, char const* head)
{
    auto const at = text.find(head);
    if (at == std::string::npos) return {};
    auto end = text.find("\n}", at); // The closing brace in column one, with either line ending.
    while (end != std::string::npos && end + 2 < text.size() && text[end + 2] != '\n' && text[end + 2] != '\r')
        end = text.find("\n}", end + 1);
    return text.substr(at, end == std::string::npos ? std::string::npos : end - at);
}

std::string Squash(std::string const& text)
{
    std::string out;
    for (char c : text)
    {
        bool const space = c == ' ' || c == '\n' || c == '\r' || c == '\t';
        if (space && (out.empty() || out.back() == ' ')) continue;
        out.push_back(space ? ' ' : c);
    }
    return out;
}
}

// The wiring the policies above rely on. Each line here was a live bug or a review finding on #679.
LEEROY_TEST(OfflineRaid_StuckHeroicWiringStaysInPlace)
{
    auto const add = ReadSource("Guild/GuildAdd.cpp");
    CHECK(!add.empty());
    std::size_t lookups = 0;
    for (auto at = add.find("MemberDungeonFor("); at != std::string::npos; at = add.find("MemberDungeonFor(", at + 1))
    {
        ++lookups;
        CHECK(at >= 9 && add.compare(at - 9, 9, "Stoppable") == 0); // A tearing-down heroic is no add handoff.
    }
    CHECK_EQ(lookups, 2u);

    auto const job = ReadSource("Guild/OfflineRaidJob.cpp");
    auto const project = FunctionText(job, "bool CanProjectDungeonBody(");
    auto const first = project.substr(0, project.find(';'));
    CHECK(first.find("StoppableMemberDungeonFor(guid) != start") != std::string::npos);

    auto const stray = FunctionText(job, "void ReturnStrayHeld(Job& job");
    auto const loop = stray.find("for (Member& member");
    CHECK(loop != std::string::npos);
    auto const guard = stray.find("if (!Driver(job) || !OwnsGroup(job, FindGroup(job), false)) return;");
    CHECK(guard != std::string::npos && guard < loop);
    auto const facts = stray.find("StrayReturnFacts(");
    auto const decide = stray.find("ReturnHeldBody(");
    CHECK(facts != std::string::npos && facts < decide);
    auto const checkpoint = stray.find("Checkpoint(job, \"return_member\", member.guid)");
    auto const teleport = stray.find("TeleportTo(");
    CHECK(checkpoint != std::string::npos && teleport != std::string::npos && checkpoint < teleport);

    auto const tick = FunctionText(job, "void TickOfflineRaid(");
    auto const release = tick.find("ReleaseStuckSlot(job)");
    CHECK(release != std::string::npos);
    auto const clear = tick.find("ClearTrainingRun(", release);
    auto const reset = tick.find("active.reset()", release);
    CHECK(clear != std::string::npos && reset != std::string::npos && clear < reset); // While the job can prove it.

    for (char const* fence : {"Realm/RealmPorts.h", "Guild/PlayStyle.cpp"})
    {
        auto const text = ReadSource(fence);
        CHECK(text.find("OfflineTrainingCleanupFences(guid)") != std::string::npos);
        CHECK(text.find("OfflineTrainingCleanupPending()") == std::string::npos);
    }
}

// Review r2 (N3): each wiring line below could be reverted with every policy test still green.
LEEROY_TEST(OfflineRaid_HeroicClearProofIsWiredWithItsOriginAndRelease)
{
    auto const clear = FunctionText(ReadSource("Guild/OfflineRaidJob.cpp"), "bool OfflineRaidCanClearTraining(");
    CHECK(clear.find("bool const atOriginInGroup = member != job.members.end() && AtOrigin(*member, player)"
        " && InJobGroup(job, player);") != std::string::npos);
    auto const call = clear.find("JobTrainingClearProved(Dungeon(job), job.releasing,");
    CHECK(call != std::string::npos);
    CHECK(clear.find("Driver(job) && ai && Identity(ai->GetMaster()) == job.driverBody.player, Present(job, player),"
        " atOriginInGroup);", call) != std::string::npos);
}

LEEROY_TEST(OfflineRaid_HandbackSlotHoldIsWiredFromTheDisband)
{
    auto const job = ReadSource("Guild/OfflineRaidJob.cpp");
    auto const teardown = FunctionText(job, "bool Teardown(Job& job)");
    auto const released = teardown.find("job.groupReleased = true;");
    CHECK(released != std::string::npos);
    auto const stamp = teardown.find("job.disbandedAt = job.stageElapsed;", released);
    CHECK(stamp != std::string::npos && stamp - released < 80); // Stamped at the disband itself.
    auto const release = FunctionText(job, "bool ReleaseStuckSlot(Job& job)");
    auto const pending = release.find("member.changed && !member.abandoned");
    CHECK(pending != std::string::npos);
    CHECK(release.find("!DungeonHandbackRecorded(job.receipt.data, job.receipt.id, member.guid)", pending)
        != std::string::npos);
    auto const hold = release.find(
        "HoldSlotForHandbacks(true, job.groupReleased, pending, job.stageElapsed - job.disbandedAt)");
    auto const slot = release.find("next[\"slot\"] = false;");
    CHECK(hold != std::string::npos && slot != std::string::npos && hold < slot);
}

// The wiring of the follow-up to #679: each piece could be reverted with every policy test above still green.
LEEROY_TEST(OfflineRaid_HeroicFollowUpWiringStaysInPlace)
{
    auto const job = ReadSource("Guild/OfflineRaidJob.cpp");

    // Root cause: grouped, unsent bodies are stopped and held, and every hold is lifted when setup ends.
    auto const hold = FunctionText(job, "void KeepEntryHolds(Job& job)");
    // Review r2 N2: a stalled receipt write keeps the tick from reaching Grouping's or Teleporting's own SetupMs bound;
    // the holds end at that bound anyway, not at the job's timeout.
    CHECK(Squash(hold).find("bool const settingUp = (job.stage == Stage::Grouping || job.stage == Stage::Teleporting) "
        "&& job.stageElapsed < SetupMs;")
        != std::string::npos);
    auto const decide = hold.find("DecideEntryHold(");
    CHECK(decide != std::string::npos);
    auto const stop = hold.find("player->StopMoving();", decide);
    auto const clear = hold.find("player->GetMotionMaster()->Clear();", decide);
    auto const delay = hold.find("ai->SetNextCheckDelay(EntryHoldMs);", decide);
    CHECK(stop != std::string::npos && clear != std::string::npos && delay != std::string::npos);
    CHECK(hold.find("ai->SetNextCheckDelay(0);", decide) != std::string::npos);
    // Review r1 I1, M3, M5: held from the origin's tick, never while riding, with the decision's arguments in order.
    auto const holdText = Squash(hold);
    CHECK(holdText.find("bool const ours = ai && EntryHoldOwns(Controlled(job, player), InJobGroup(job, player), "
        "member.changed, player->GetGroup() != nullptr);") != std::string::npos);
    CHECK(holdText.find("bool const riding = ours && (player->IsInFlight() || player->GetTransport() || "
        "player->GetVehicle());") != std::string::npos);
    CHECK(holdText.find("DecideEntryHold(true, settingUp && ours, member.moved, ours && player->IsInCombat(), "
        "ours && player->IsAlive(), ours && player->IsBeingTeleported(), riding, member.entryHeld)")
        != std::string::npos);
    // Review r1 M1: every renewal that finds the body moving stops it again.
    auto const stops = holdText.find("if (EntryHoldStops(member.entryHeld, player->isMoving()))");
    CHECK(stops != std::string::npos && stops < holdText.find("player->StopMoving();"));
    auto const tick = FunctionText(job, "void TickOfflineRaid(");
    CHECK(tick.find("case Stage::Grouping: Grouping(job); KeepEntryHolds(job); break;") != std::string::npos);
    CHECK(tick.find("case Stage::Teleporting: Teleporting(job); KeepEntryHolds(job); break;") != std::string::npos);
    // Review r1 M1, M4: renewed, or released once setup has ended, on the job's own tick before a receipt wait.
    auto const await = tick.find("auto const ready = AwaitDungeonPersistence(job);");
    auto const renew = tick.find("KeepEntryHolds(job);", await);
    auto const wait = tick.find("if (!ready) return;", await);
    CHECK(await != std::string::npos && renew != std::string::npos && wait != std::string::npos && renew < wait);
    // Review r1 M4: Stop can run in a bot's logout on its map thread, so it never touches the bodies.
    auto const stopping = FunctionText(job, "void Stop(Job& job");
    CHECK(stopping.find("Enter(job, Stage::TearingDown);") != std::string::npos);
    CHECK(stopping.find("KeepEntryHolds") == std::string::npos);

    // O2: every abandonment counts the body's own lost clock, never the stage clock.
    auto const teardown = FunctionText(job, "bool Teardown(Job& job)");
    std::size_t abandons = 0;
    for (auto at = teardown.find("AbandonLostMember("); at != std::string::npos;
         at = teardown.find("AbandonLostMember(", at + 1))
    {
        ++abandons;
        auto const call = teardown.substr(at, teardown.find(';', at) - at);
        CHECK(call.find("job.stageElapsed") == std::string::npos);
        CHECK(call.find("lostFor") != std::string::npos);
    }
    CHECK_EQ(abandons, 1u); // The restore block's; O1's is HandbackLost's, below.
    CHECK(teardown.find("LostFor(lost, job.stageElapsed, member.lostSince)") != std::string::npos);

    // O1: in the handback loop a lost dungeon body is abandoned before it can be held as handback_unproved forever.
    auto const loop = teardown.find("for (Member& member : job.members)", teardown.find("group->Disband();"));
    CHECK(loop != std::string::npos);
    auto const lost = teardown.find("if (Dungeon(job) && HandbackLost(job, member, player))", loop);
    auto const unproved = teardown.find("\"handback_unproved\"", loop);
    auto const changed = teardown.find("\"ownership_changed\"", loop);
    CHECK(lost != std::string::npos && unproved != std::string::npos && changed != std::string::npos);
    CHECK(lost < changed && lost < unproved);
    // Review r1 M2, M5: O1's lost check, whole, and its own grace.
    auto const handback = Squash(FunctionText(job, "bool HandbackLost(Job& job"));
    // Review r2 N1: a body that lost its AI is not foreign but lost through Controlled; its master is never read.
    CHECK(handback.find("PlayerbotAI* ai = GET_PLAYERBOT_AI(player); bool const foreign = ai && member.masterAssigned "
        "&& !member.masterReleased && Identity(ai->GetMaster()) != job.driverBody.player;") != std::string::npos);
    CHECK(handback.find("GET_PLAYERBOT_AI(player)->") == std::string::npos);
    CHECK(handback.find("bool const lost = HandbackBodyLost(Controlled(job, player), now != nullptr, "
        "now && now->GetGUID() == job.group, job.groupReleased, member.masterReleased, member.removedByJob, foreign);")
        != std::string::npos);
    // Review r2 N3: the teardown's own removal marks the body.
    CHECK(Squash(teardown).find("player->RemoveFromGroup(); member.removedByJob = true;") != std::string::npos);
    CHECK(handback.find("auto const lostFor = LostFor(lost, job.stageElapsed, member.lostSince);") != std::string::npos);
    CHECK(handback.find("AbandonLostMember(false, lost, Training::HasTrainingJournal(member.guid), lostFor)")
        != std::string::npos);
    CHECK(handback.find("reason=handback_lost") != std::string::npos);

    // N4: the clear proof's receipt check lets a releasing heroic past a revoked receipt.
    auto const proof = FunctionText(job, "bool OfflineRaidCanClearTraining(");
    CHECK(proof.find("TrainingReceiptAccepted(receipt != nullptr, receipt && receipt->revoked,") != std::string::npos);
    CHECK(proof.find("receipt && receipt->token == token, Dungeon(job), job.releasing)") != std::string::npos);
    CHECK(proof.find("!receipt->revoked") == std::string::npos);
}

LEEROY_TEST(OfflineRaid_ReleasingHeroicMarksItselfBeforeItsClear)
{
    auto const tick = FunctionText(ReadSource("Guild/OfflineRaidJob.cpp"), "void TickOfflineRaid(");
    auto const release = tick.find("ReleaseStuckSlot(job)");
    CHECK(release != std::string::npos);
    auto const mark = tick.find("job.releasing = true;", release);
    auto const clear = tick.find("ClearTrainingRun(", release);
    CHECK(mark != std::string::npos && clear != std::string::npos && mark < clear);
}

LEEROY_TEST(OfflineRaid_StrayReturnCountFeedsItsCap)
{
    auto const stray = FunctionText(ReadSource("Guild/OfflineRaidJob.cpp"), "void ReturnStrayHeld(Job& job");
    auto const feed = stray.find("seen.returns = member.strayReturns;");
    auto const facts = stray.find("StrayReturnFacts(seen)");
    CHECK(feed != std::string::npos && facts != std::string::npos && feed < facts);
    auto const teleport = stray.find("TeleportTo(");
    auto const count = stray.find("++member.strayReturns;");
    CHECK(teleport != std::string::npos && count != std::string::npos && teleport < count);
}

// Review r2 (N1): a slot held for pending handbacks says so, once.
LEEROY_TEST(OfflineRaid_HandbackSlotHoldIsLoggedOnce)
{
    auto const release = FunctionText(ReadSource("Guild/OfflineRaidJob.cpp"), "bool ReleaseStuckSlot(Job& job)");
    auto const hold = release.find("HoldSlotForHandbacks(");
    auto const once = release.find("if (!job.handbackHoldNoted)", hold);
    auto const line = release.find("cleanup_slot_waits_handbacks guid={} pending={}", hold);
    CHECK(hold != std::string::npos && once != std::string::npos && line != std::string::npos && once < line);
    CHECK(release.find("job.handbackHoldNoted = true;", once) != std::string::npos);
}

// Review r2 (N2): the death-loop line names what a pending training cleanup actually skips.
LEEROY_TEST(OfflineRaid_DeathLoopSaysWhatATrainingCleanupSkips)
{
    CHECK_EQ(std::string(TrainingCleanupSkipScope(false, true)), "heroic_roster"); // Only a heroic's five.
    CHECK_EQ(std::string(TrainingCleanupSkipScope(true, true)), "all"); // The training controller's own cleanup.
    CHECK_EQ(std::string(TrainingCleanupSkipScope(false, false)), "all"); // An offline raid's or a benchmark's.
    CHECK_EQ(std::string(TrainingCleanupSkipScope(true, false)), "all");
    auto const loop = ReadSource("Guild/DeathLoopJob.cpp");
    CHECK(loop.find("cast_death_loop_skipped reason=training_cleanup scope={}") != std::string::npos);
    CHECK(loop.find("TrainingCleanupSkipScope(Training::TrainingCleanupPending(), OfflineTrainingCleanupRosterOnly())")
        != std::string::npos);
}

LEEROY_TEST(OfflineRaid_EmptyDcRosterIsRefusedByNameNotByTimeout)
{
    CHECK_EQ(DcRosterRefusal(0), "dc_no_bosses");
    CHECK_EQ(DcRosterRefusal(0), std::string(OfflineNoDcBosses));
    CHECK(DcRosterRefusal(1).empty());
    CHECK(DcRosterRefusal(12).empty());
}

LEEROY_TEST(OfflineRaid_DcPhaseNamesWhatDungeonClearIsDoing)
{
    CHECK(ReadDcPhase(false, true, true, true) == DcPhase::Unknown);
    CHECK(ReadDcPhase(true, false, true, true) == DcPhase::Off);
    CHECK(ReadDcPhase(true, true, false, true) == DcPhase::On);
    CHECK(ReadDcPhase(true, true, true, false) == DcPhase::Paused);
    CHECK(ReadDcPhase(true, true, true, true) == DcPhase::Door);
    CHECK_EQ(std::string(DcPhaseCode(DcPhase::Unknown)), "unknown");
    CHECK_EQ(std::string(DcPhaseCode(DcPhase::Off)), "off");
    CHECK_EQ(std::string(DcPhaseCode(DcPhase::On)), "on");
    CHECK_EQ(std::string(DcPhaseCode(DcPhase::Paused)), "paused");
    CHECK_EQ(std::string(DcPhaseCode(DcPhase::Door)), "door");
    CHECK_EQ(std::string(DcPhaseCode(DcPhase::Stalled)), "stalled");
}

LEEROY_TEST(OfflineRaid_ARouteStallIsItsOwnPhaseBelowEveryPause)
{
    // 2026-11-23, Naxx 10: "Can't path to Gothik the Harvester" read as on for 24 minutes.
    CHECK(ReadDcPhase(true, true, false, false, true) == DcPhase::Stalled);
    CHECK(ReadDcPhase(true, true, false, false, false) == DcPhase::On);
    CHECK(ReadDcPhase(true, true, true, false, true) == DcPhase::Paused);  // A pause names the hold.
    CHECK(ReadDcPhase(true, true, true, true, true) == DcPhase::Door);
    CHECK(ReadDcPhase(true, false, false, false, true) == DcPhase::Off);   // A stopped run restarts instead.
    CHECK(ReadDcPhase(false, true, false, false, true) == DcPhase::Unknown);
}

LEEROY_TEST(OfflineRaid_RouteStallOutOfEveryFightStopsTheRunAsUnreachable)
{
    DcHold stall;
    CHECK(stall.Observe(DcPhase::Stalled, false, OfflineDcHoldStopMs - 1).empty());
    CHECK_EQ(stall.Observe(DcPhase::Stalled, false, 1), "dc_unreachable");
    CHECK_EQ(std::string(OfflineDcUnreachable), "dc_unreachable");
    // An engaged boss resets the clock; an unreadable encounter neither counts nor resets it.
    DcHold fight;
    CHECK(fight.Observe(DcPhase::Stalled, false, OfflineDcHoldStopMs - 1).empty());
    CHECK(fight.Observe(DcPhase::Stalled, true, 1000).empty());
    CHECK_EQ(fight.heldMs, 0u);
    DcHold unread;
    CHECK(unread.Observe(DcPhase::Stalled, false, OfflineDcHoldStopMs - 1).empty());
    CHECK(unread.Observe(DcPhase::Stalled, std::nullopt, 60000).empty());
    CHECK_EQ(unread.heldMs, OfflineDcHoldStopMs - 1);
    // Dungeon-clear moving again clears its stall reason, but the time held before the same boss stays.
    DcHold moved;
    CHECK(moved.Observe(DcPhase::Stalled, false, OfflineDcHoldStopMs - 1).empty());
    CHECK(moved.Observe(DcPhase::On, false, 1000).empty());
    CHECK_EQ(moved.heldMs, OfflineDcHoldStopMs - 1);
    CHECK_EQ(moved.Observe(DcPhase::Stalled, false, 1), "dc_unreachable");
}

LEEROY_TEST(OfflineRaid_DoorHoldOutOfEveryFightStopsTheRunByName)
{
    DcHold door;
    CHECK(door.Observe(DcPhase::Door, false, OfflineDcHoldStopMs - 1).empty());
    CHECK_EQ(door.Observe(DcPhase::Door, false, 1), "dc_door_blocked");
    CHECK_EQ(door.Observe(DcPhase::Door, false, 1000), "dc_door_blocked"); // Stays named until the stop lands.
    DcHold other;
    CHECK(other.Observe(DcPhase::Paused, false, OfflineDcHoldStopMs - 1).empty());
    CHECK_EQ(other.Observe(DcPhase::Paused, false, 1), "dc_paused");
    DcHold saturated;
    auto const maximum = std::numeric_limits<std::uint32_t>::max();
    CHECK_EQ(saturated.Observe(DcPhase::Door, false, maximum), "dc_door_blocked");
    CHECK_EQ(saturated.Observe(DcPhase::Door, false, maximum), "dc_door_blocked");
    CHECK_EQ(saturated.heldMs, maximum);
}

LEEROY_TEST(OfflineRaid_HoldClockRestartsOnlyAtRealProgressAFightOrANewTarget)
{
    constexpr std::uint32_t gluth = 15932, thaddius = 15928;
    // An engaged boss, a new progress mark (a boss engaged, killed or wiped) or a new target restart it.
    struct Reset { DcPhase phase; std::optional<bool> engaged; std::uint32_t target; std::int64_t mark; };
    for (auto const& reset : {Reset{DcPhase::Door, true, gluth, 1}, Reset{DcPhase::Paused, true, gluth, 1},
        Reset{DcPhase::On, false, 0, 2}, Reset{DcPhase::Door, false, gluth, 2},
        Reset{DcPhase::Stalled, false, thaddius, 1}})
    {
        DcHold hold;
        CHECK(hold.Observe(DcPhase::Door, false, OfflineDcHoldStopMs - 1, gluth, 1).empty());
        CHECK(hold.Observe(reset.phase, reset.engaged, 1000, reset.target, reset.mark).empty());
        CHECK(hold.heldMs <= 1000u);
        CHECK(hold.Observe(DcPhase::Door, false, OfflineDcHoldStopMs - 1 - hold.heldMs, 0, reset.mark).empty());
        CHECK_EQ(hold.Observe(DcPhase::Door, false, 1, 0, reset.mark), "dc_door_blocked");
    }
    // Any other phase, an unread target (0) or an unreadable encounter for the same target keeps it.
    struct Keep { DcPhase phase; std::optional<bool> engaged; std::uint32_t target; };
    for (auto const& keep : {Keep{DcPhase::On, false, 0}, Keep{DcPhase::Off, false, 0},
        Keep{DcPhase::Unknown, false, 0}, Keep{DcPhase::Door, std::nullopt, gluth}, Keep{DcPhase::On, false, gluth}})
    {
        DcHold hold;
        CHECK(hold.Observe(DcPhase::Door, false, OfflineDcHoldStopMs - 1, gluth, 1).empty());
        CHECK(hold.Observe(keep.phase, keep.engaged, 60000, keep.target, 1).empty());
        CHECK_EQ(hold.heldMs, OfflineDcHoldStopMs - 1);
        CHECK_EQ(hold.Observe(DcPhase::Door, false, 1, 0, 1), "dc_door_blocked");
    }
}

namespace
{
// One second of a run at a time, as the job's Running ticks feed the hold: the phase, a boss engaged or not, the
// target (read only while held, as the glue does) and the progress mark (the last boss engage, kill or wipe).
struct HoldReplay
{
    DcHold hold;
    std::int64_t mark = 1;
    std::uint32_t seconds = 0;
    std::string stop;
    void Progress() { ++mark; }
    void Run(DcPhase phase, std::uint32_t target, std::uint32_t forSeconds, bool engaged = false)
    {
        for (std::uint32_t i = 0; i < forSeconds && stop.empty(); ++i, ++seconds)
        {
            bool const holding = phase == DcPhase::Door || phase == DcPhase::Paused || phase == DcPhase::Stalled;
            stop = hold.Observe(phase, engaged, 1000, holding ? target : 0, mark);
        }
    }
};
}

LEEROY_TEST(OfflineRaid_HoldReplaysRaid34StalledBeforeGluthThenHeldAtHisDoor)
{
    // 2026-11-27, Naxx 10: Grobbulus killed 02:32:49, stalled before Gluth 02:50:26 ("the route dead-ends short of
    // it"), the reason cleared 02:54:26, then held at his door until native's dc_door_blocked at 02:59:35. The reset
    // on leaving the stall cost 4 minutes: counted together, the 5 held minutes end at 02:55:35.
    constexpr std::uint32_t gluth = 15932;
    HoldReplay run;
    run.Run(DcPhase::On, gluth, 17 * 60 + 37);         // 02:32:49 -> 02:50:26, en route and fighting trash
    run.Run(DcPhase::Stalled, gluth, 240);             // 02:50:26 -> 02:54:26
    run.Run(DcPhase::On, gluth, 9);                    // 02:54:26 -> 02:54:35
    std::uint32_t const doorFrom = run.seconds;
    run.Run(DcPhase::Door, gluth, 300);                // 02:54:35 -> 02:59:35
    CHECK_EQ(run.stop, "dc_door_blocked");
    CHECK_EQ(run.seconds - doorFrom, 60u);             // 02:55:35, four minutes before the old stop
}

LEEROY_TEST(OfflineRaid_HoldReplaysRaid42WithoutAFalseStopAtItsPostKillBlips)
{
    // 2026-11-30, Naxx 10 (raid 42), from Server.log dc_phase lines and the mind's boss and dc_status events.
    // Maexxna died 01:32:28 and dungeon-clear read stalled for that one tick; Noth was engaged 01:43:51. Noth died
    // 01:45:37, stalled 0 s at 01:45:38; Heigan engaged 01:51:35. Then 7 more bosses; Grobbulus died 02:39:10, and
    // Gluth (unreachable) was the target from then on: on, en route and fighting trash, until "Stuck off the route
    // to Gluth" 03:00:10-03:00:33, then on ("Stuck; replanning the route") until native no_progress at 03:09:10.
    constexpr std::uint32_t maexxna = 15952, noth = 15954, heigan = 15936, gluth = 15932;
    HoldReplay run;
    run.Run(DcPhase::On, maexxna, 60, true);           // the Maexxna fight
    run.Progress();                                    // 01:32:28 killed
    run.Run(DcPhase::Stalled, maexxna, 1);             // the post-kill blip
    run.Run(DcPhase::On, noth, 11 * 60 + 22);          // 01:32:29 -> 01:43:51, an 11-minute walk: no stop
    run.Progress();                                    // Noth engaged
    run.Run(DcPhase::On, noth, 106, true);
    run.Progress();                                    // 01:45:37 killed
    run.Run(DcPhase::Stalled, noth, 1);
    run.Run(DcPhase::On, heigan, 5 * 60 + 57);         // 01:45:38 -> 01:51:35
    run.Progress();                                    // Heigan engaged
    CHECK(run.stop.empty());
    run.Progress();                                    // ... Grobbulus killed 02:39:10
    run.Run(DcPhase::On, gluth, 21 * 60);              // 02:39:10 -> 03:00:10
    run.Run(DcPhase::Stalled, gluth, 23);              // 03:00:10 -> 03:00:33
    run.Run(DcPhase::On, gluth, 8 * 60 + 37);          // 03:00:33 -> 03:09:10
    // Only 23 s of that half hour were held: the hold never had 5 minutes to count, so the native no_progress
    // stop (30 minutes after the last kill) stays what ends a run that wanders "on" before an unreachable boss.
    CHECK(run.stop.empty());
    CHECK_EQ(run.hold.heldMs, 23000u);
}

LEEROY_TEST(OfflineRaid_HoldReplaysRaid32StallThatRecoveredAndKilledIgnis)
{
    // 2026-11-26, Ulduar 10: "Can't path to Ignis: no navigable route" 00:03:20-00:04:13, then trash, then Ignis
    // engaged 00:08:36 and killed. Counting wall time from the first stall would have stopped it at 00:08:20.
    constexpr std::uint32_t ignis = 33118;
    HoldReplay run;
    run.Run(DcPhase::Stalled, ignis, 53);
    run.Run(DcPhase::On, ignis, 4 * 60 + 23);
    CHECK(run.stop.empty());
    run.Progress();
    run.Run(DcPhase::On, ignis, 193, true);
    CHECK(run.stop.empty());
    CHECK_EQ(run.hold.heldMs, 0u);
}

LEEROY_TEST(OfflineRaid_AStallFlappingBeforeOneBossEndsAfterFiveHeldMinutes)
{
    constexpr std::uint32_t gluth = 15932;
    HoldReplay run;
    for (int flap = 0; flap < 20 && run.stop.empty(); ++flap)
    {
        run.Run(DcPhase::Stalled, gluth, 40);
        run.Run(DcPhase::On, gluth, 20);
    }
    CHECK_EQ(run.stop, "dc_unreachable");
    CHECK_EQ(run.seconds, 7u * 60 + 20);               // 7 flaps of 40 s held and 20 s on, then 20 s of the 8th
}

LEEROY_TEST(OfflineRaid_EveryUnavailableBodyIsNamedInTheStartsOrder)
{
    // The start's own order: the Realm, its group's Realm owner, a dummy trial, his come_to_me stay, not the cast's,
    // in or bound for a dungeon, then the body's state.
    OfflineBodyFacts all{7, true, true, true, true, true, true, "dead"};
    CHECK_EQ(OfflineBodyCode(all), "busy:realm_owner");
    all.realmOwner = false;
    CHECK_EQ(OfflineBodyCode(all), "busy:realm_group");
    all.realmGroup = false;
    CHECK_EQ(OfflineBodyCode(all), "busy");
    all.dummyTrial = false;
    CHECK_EQ(OfflineBodyCode(all), "busy:string");
    all.stringStay = false;
    CHECK_EQ(OfflineBodyCode(all), "not_cast");
    all.notCast = false;
    CHECK_EQ(OfflineBodyCode(all), "in_instance");
    all.inInstance = false;
    CHECK_EQ(OfflineBodyCode(all), "dead");
    all.unusable.clear();
    CHECK(OfflineBodyCode(all).empty());
    // 2026-11-29: six of his ICC group refused one a quarter hour; now one refusal names them all, with the rest.
    std::vector<OfflineBodyFacts> roster;
    for (std::uint32_t guid : {3112u, 1349u, 2534u, 363u, 251u, 1305u})
        roster.push_back({guid, false, false, false, false, false, true, "in_instance"});
    roster.push_back({2367, false, false, false, false, false, false, ""});
    roster.push_back({1101, false, false, false, false, false, false, "in_combat"});
    roster.push_back({1146, false, false, false, false, false, false, "dead"});
    roster.push_back({3112, false, false, false, false, false, true, "in_instance"});  // listed twice: once
    auto const listed = OfflineUnavailable(roster);
    std::vector<std::pair<std::uint32_t, std::string>> const expected = {{3112, "in_instance"}, {1349, "in_instance"},
        {2534, "in_instance"}, {363, "in_instance"}, {251, "in_instance"}, {1305, "in_instance"},
        {1101, "in_combat"}, {1146, "dead"}};
    CHECK(listed == expected);
}

LEEROY_TEST(OfflineRaid_NaxxGothikHorsemenSapphironAndKelThuzadAreOutOfDungeonClearsReach)
{
    CHECK(DcUnreachableBosses(533) == std::vector<std::uint32_t>({11, 12, 13, 14}));
    CHECK(DcUnreachableBosses(631).empty());
    CHECK(DcUnreachableBosses(649).empty());     // Trial of the Crusader: every stage, then Anub'arak.
}

LEEROY_TEST(OfflineRaid_NaxxEndsAfterTheConstructQuarterWithGothikPassed)
{
    // Instance indices: Patchwerk 0, Grobbulus 1, Gluth 2, Noth 3, Heigan 4, Loatheb 5, Anub'Rekhan 6, Faerlina 7,
    // Maexxna 8, Thaddius 9, Razuvious 10, Gothik 11, the Four Horsemen 12, Sapphiron 13, Kel'Thuzad 14.
    std::vector<std::uint8_t> naxx(15, 0);
    for (std::uint32_t boss : {3u, 4u, 5u, 6u, 7u, 8u, 10u})  // 2026-11-23: the seven kills before Gothik.
        naxx[boss] = 3;
    CHECK(!ClearedReachable(naxx, DcUnreachableBosses(533)));   // The Construct Quarter is left.
    for (std::uint32_t boss : {0u, 1u, 2u, 9u})
        naxx[boss] = 3;
    CHECK(ClearedReachable(naxx, DcUnreachableBosses(533)));
    naxx[11] = 1;                                               // Gothik engaged after all: fight it out.
    CHECK(!ClearedReachable(naxx, DcUnreachableBosses(533)));
    naxx[11] = 3;
    CHECK(ClearedReachable(naxx, DcUnreachableBosses(533)));    // The Horsemen behind his gates stay out of reach.
}

LEEROY_TEST(OfflineRaid_GothikIsPassedOnlyWhileDungeonClearDrivesOutOfEveryFight)
{
    CHECK(OfflineDcPassEntries(533) == std::vector<std::uint32_t>({16060}));
    CHECK(OfflineDcPassEntries(631).empty());    // Every other map reads no dungeon-clear target at all.
    CHECK(OfflineDcPassEntries(603).empty());
    OfflineDcPassFacts gothik;
    gothik.mapId = 533;
    gothik.targetEntry = 16060;
    gothik.enabled = true;
    gothik.bossEngaged = false;
    CHECK(OfflineDcPassDue(gothik));
    auto with = [&](auto change) { auto facts = gothik; change(facts); return OfflineDcPassDue(facts); };
    CHECK(!with([](auto& f) { f.targetEntry = 16061; }));    // Razuvious, and every other boss.
    CHECK(!with([](auto& f) { f.targetEntry = 0; }));        // No target read.
    CHECK(!with([](auto& f) { f.mapId = 631; }));
    CHECK(!with([](auto& f) { f.enabled = false; }));
    CHECK(!with([](auto& f) { f.paused = true; }));
    CHECK(!with([](auto& f) { f.leaderCombat = true; }));
    CHECK(!with([](auto& f) { f.bossEngaged = true; }));
    CHECK(!with([](auto& f) { f.bossEngaged.reset(); }));    // Unreadable encounter state.
    CHECK(with([](auto& f) { f.passes = OfflineDcPassLimit - 1; }));
    CHECK(!with([](auto& f) { f.passes = OfflineDcPassLimit; }));
}

LEEROY_TEST(OfflineRaid_UlduarEndsWhenTheBossesPastTheLeviathanAreDone)
{
    // Ulduar's 14 slots: the Leviathan is passed, never fought, and dungeon-clear's roster reaches Ignis (1),
    // Razorscale (2), XT-002 (3), Kologarn (5) and Auriaya (6) only.
    CHECK(DcUnreachableBosses(603) == std::vector<std::uint32_t>({0, 4, 7, 8, 9, 10, 11, 12, 13}));
    std::vector<std::uint8_t> ulduar(14, 0);
    CHECK(!ClearedReachable(ulduar, DcUnreachableBosses(603)));
    for (std::uint32_t boss : {1u, 2u, 3u, 5u})
        ulduar[boss] = 3;
    CHECK(!ClearedReachable(ulduar, DcUnreachableBosses(603)));   // Auriaya is left.
    ulduar[6] = 3;
    CHECK(ClearedReachable(ulduar, DcUnreachableBosses(603)));    // The Leviathan (0) untouched, never a kill.
    ulduar[4] = 1;
    CHECK(!ClearedReachable(ulduar, DcUnreachableBosses(603)));   // The Assembly pulled on the way: fight it out.
    ulduar[4] = 3;
    CHECK(ClearedReachable(ulduar, DcUnreachableBosses(603)));
}

LEEROY_TEST(OfflineRaid_DungeonClearRaidFeaturesNameWhatTheBuildCanRun)
{
    CHECK(DcRaidFeatures(false, false).empty());
    CHECK(DcRaidFeatures(true, false) == std::vector<std::string>({"dc_toc"}));
    CHECK(DcRaidFeatures(false, true) == std::vector<std::string>({"dc_ulduar"}));
    CHECK(DcRaidFeatures(true, true) == std::vector<std::string>({"dc_toc", "dc_ulduar"}));
}

LEEROY_TEST(OfflineRaid_EveryReachableBossDoneEndsTheRunAsClearedReachable)
{
    // NOT_STARTED 0, IN_PROGRESS 1, FAIL 2, DONE 3, TO_BE_DECIDED 5. Naxxramas has 15 bosses.
    std::vector<std::uint8_t> naxx(15, 3);
    naxx[13] = 0; naxx[14] = 5;
    CHECK(ClearedReachable(naxx, {13, 14}));
    naxx[13] = 3;
    CHECK(ClearedReachable(naxx, {13, 14}));    // Sapphiron somehow down, Kel'Thuzad still out of reach.
    naxx[14] = 3;
    CHECK(!ClearedReachable(naxx, {13, 14}));   // All fifteen: Decide's own "cleared".
    naxx[14] = 0; naxx[12] = 1;
    CHECK(!ClearedReachable(naxx, {13, 14}));   // The Four Horsemen are still being fought.
    naxx[12] = 2;
    CHECK(!ClearedReachable(naxx, {13, 14}));
    naxx[12] = 3;
    CHECK(ClearedReachable(naxx, {13, 14}));
    CHECK(!ClearedReachable(naxx, {}));          // A map with no table never claims it.
    CHECK(!ClearedReachable({}, {13, 14}));
    CHECK(!ClearedReachable(std::vector<std::uint8_t>(13, 3), {13, 14})); // Index outside the roster.
}

LEEROY_TEST(OfflineRaid_AnOutOfReachBossInProgressIsNeverClearedReachable)
{
    std::vector<std::uint8_t> naxx(15, 3);
    naxx[13] = 1; naxx[14] = 0;                  // Sapphiron engaged: the way to him was open after all.
    CHECK(!ClearedReachable(naxx, {13, 14}));
    naxx[13] = 3; naxx[14] = 1;                  // Kel'Thuzad engaged.
    CHECK(!ClearedReachable(naxx, {13, 14}));
    naxx[14] = 2;                                // A failed attempt on him: the run goes on under the wipe caps.
    CHECK(!ClearedReachable(naxx, {13, 14}));
    naxx[14] = 4;
    CHECK(!ClearedReachable(naxx, {13, 14}));
    naxx[14] = 5;                                // Never loaded: still out of reach.
    CHECK(ClearedReachable(naxx, {13, 14}));
    naxx[14] = 0;
    CHECK(ClearedReachable(naxx, {13, 14}));
}

LEEROY_TEST(OfflineDriverInspectNeverInitiatesLoginAndPreparationPreservesReadiness)
{
    enum class Readiness { Ready, PendingLogin, Unavailable };
    bool online = false;
    unsigned preparations = 0;
    auto get = [&] { return online; };
    auto ensure = [&] { ++preparations; return Readiness::PendingLogin; };
    CHECK(OfflineDriverReadiness(true, get, ensure) == Readiness::PendingLogin);
    CHECK(preparations == 0);
    CHECK(OfflineDriverReadiness(false, get, ensure) == Readiness::PendingLogin);
    CHECK(preparations == 1);
    online = true;
    CHECK(OfflineDriverReadiness(true, get, ensure) == Readiness::Ready);
    CHECK(preparations == 1);
    CHECK(OfflineDriverReadiness(false, get, [] { return Readiness::Unavailable; }) == Readiness::Unavailable);
}

LEEROY_TEST(OfflineDriverChecksAnExistingConfiguredBodyBeforeLogin)
{
    CHECK_EQ(OfflineDriverConflict(1, 1, false, {3,4}), "driver_unavailable:driver_not_separate");
    CHECK_EQ(OfflineDriverConflict(2, 1, true, {3,4}), "driver_unavailable:driver_not_separate");
    CHECK_EQ(OfflineDriverConflict(4, 1, false, {3,4}), "driver_unavailable:driver_is_member");
    CHECK(OfflineDriverConflict(5, 1, false, {3,4}).empty());
}

LEEROY_TEST(OfflineRaid_GunshipProgressionPassNeedsSeparateEarnedCredit)
{
    CHECK(!EarnedRaidKill(631, 2, 3, 0));
    CHECK(!EarnedRaidKill(631, 2, 3, 1u << 3));
    CHECK(EarnedRaidKill(631, 2, 3, 1u << 2));
    CHECK(!EarnedRaidKill(631, 2, 1, 1u << 2));
    CHECK(EarnedRaidKill(631, 3, 3, 0));
    CHECK(EarnedRaidKill(603, 2, 3, 0));
}

LEEROY_TEST(OfflineRaid_IccCompletesAfterElevenKillsAndOneGunshipPass)
{
    auto state = Base();
    std::vector<std::uint8_t> slots(12, 3);
    slots.back() = 1; // Final boss still engaged; the gunship pass is already DONE.
    state.bossesDone = CompletedRaidSlots(slots);
    CHECK(Decide(state, limits).verdict == Verdict::Continue);
    slots.back() = 3;
    state.bossesDone = CompletedRaidSlots(slots);
    CHECK_EQ(Decide(state, limits).reason, "cleared");
    std::uint32_t earned = 0;
    std::uint32_t const mask = ((1u << 12) - 1) & ~(1u << 2);
    for (std::uint32_t boss = 0; boss < slots.size(); ++boss)
        earned += EarnedRaidKill(631, boss, slots[boss], mask) ? 1 : 0;
    CHECK_EQ(earned, 11u);
    CHECK_EQ(state.bossesDone, 12u);
}
