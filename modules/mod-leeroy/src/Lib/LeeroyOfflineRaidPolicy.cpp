// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "LeeroyOfflineRaidPolicy.h"

#include <algorithm>
#include <limits>

namespace Leeroy::Guild
{
std::string OfflineStopError(bool connected, bool owned, bool finished, bool tearingDown,
    bool stopped, std::optional<bool> bossEngaged)
{
    if (!connected) return "mind_disconnected";
    if (finished) return "raid_finished";
    if (!owned) return "unknown_raid";
    if (tearingDown) return stopped ? "" : "raid_finishing";
    if (!bossEngaged.has_value()) return "encounters_unavailable";
    if (*bossEngaged) return "boss_engaged";
    return {};
}

std::string DcRosterRefusal(std::size_t bosses)
{
    return bosses ? std::string{} : std::string(OfflineNoDcBosses);
}

DcPhase ReadDcPhase(bool leaderPresent, bool enabled, bool paused, bool pausedAtDoor, bool routeStalled)
{
    if (!leaderPresent) return DcPhase::Unknown;
    if (!enabled) return DcPhase::Off;
    if (paused) return pausedAtDoor ? DcPhase::Door : DcPhase::Paused;
    return routeStalled ? DcPhase::Stalled : DcPhase::On;
}

char const* DcPhaseCode(DcPhase phase)
{
    switch (phase)
    {
        case DcPhase::Off: return "off";
        case DcPhase::On: return "on";
        case DcPhase::Paused: return "paused";
        case DcPhase::Door: return "door";
        case DcPhase::Stalled: return "stalled";
        case DcPhase::Unknown: break;
    }
    return "unknown";
}

std::string DcHold::Observe(DcPhase phase, std::optional<bool> bossEngaged, std::uint32_t diffMs,
    std::uint32_t targetEntry, std::int64_t progressMark)
{
    if (progressMark != progress || bossEngaged == true || (targetEntry && target && targetEntry != target))
        heldMs = 0;
    progress = progressMark;
    if (targetEntry) target = targetEntry;
    bool const held = (phase == DcPhase::Door || phase == DcPhase::Paused || phase == DcPhase::Stalled)
        && bossEngaged == false;
    if (!held) return {};
    heldMs = AdvanceElapsed(heldMs, diffMs);
    if (heldMs < OfflineDcHoldStopMs) return {};
    if (phase == DcPhase::Door) return "dc_door_blocked";
    return phase == DcPhase::Stalled ? OfflineDcUnreachable : "dc_paused";
}

std::string OfflineBodyCode(OfflineBodyFacts const& facts)
{
    if (facts.realmOwner) return "busy:realm_owner";
    if (facts.realmGroup) return "busy:realm_group";
    if (facts.dummyTrial) return "busy";
    if (facts.stringStay) return "busy:string";
    if (facts.notCast) return "not_cast";
    if (facts.inInstance) return "in_instance";
    return facts.unusable;
}

std::vector<std::pair<std::uint32_t, std::string>> OfflineUnavailable(std::vector<OfflineBodyFacts> const& bodies)
{
    std::vector<std::pair<std::uint32_t, std::string>> out;
    for (auto const& body : bodies)
    {
        if (std::any_of(out.begin(), out.end(), [&](auto const& seen) { return seen.first == body.guid; }))
            continue; // A guid requested twice is listed once.
        if (auto code = OfflineBodyCode(body); !code.empty()) out.emplace_back(body.guid, std::move(code));
    }
    return out;
}

std::vector<std::uint32_t> DcUnreachableBosses(std::uint32_t mapId)
{
    if (mapId == 533) return {11, 12, 13, 14};
    if (mapId == 603) return {0, 4, 7, 8, 9, 10, 11, 12, 13};
    return {};
}

std::vector<std::uint32_t> OfflineDcPassEntries(std::uint32_t mapId)
{
    if (mapId == 533) return {16060}; // Gothik the Harvester.
    return {};
}

bool OfflineDcPassDue(OfflineDcPassFacts const& facts)
{
    auto const entries = OfflineDcPassEntries(facts.mapId);
    bool const listed = facts.targetEntry && std::find(entries.begin(), entries.end(), facts.targetEntry) != entries.end();
    return listed && facts.enabled && !facts.paused && !facts.leaderCombat && facts.bossEngaged == false
        && facts.passes < OfflineDcPassLimit;
}

std::vector<std::string> DcRaidFeatures(bool trialOfTheCrusader, bool ulduar)
{
    std::vector<std::string> out;
    if (trialOfTheCrusader) out.emplace_back(OfflineDcTocFeature);
    if (ulduar) out.emplace_back(OfflineDcUlduarFeature);
    return out;
}

bool ClearedReachable(std::vector<std::uint8_t> const& bossStates, std::vector<std::uint32_t> const& unreachable)
{
    if (bossStates.empty() || unreachable.empty()) return false;
    bool outOfReachLeft = false;
    for (std::uint32_t boss : unreachable)
    {
        if (boss >= bossStates.size()) return false;
        std::uint8_t const state = bossStates[boss];
        if (state == 1 || state == 2 || state == 4) return false; // Engaged, failed or mid-event: reached after all.
        outOfReachLeft = outOfReachLeft || state != 3;
    }
    for (std::size_t index = 0; index < bossStates.size(); ++index)
        if (bossStates[index] != 3
            && std::find(unreachable.begin(), unreachable.end(), static_cast<std::uint32_t>(index)) == unreachable.end())
            return false;
    return outOfReachLeft;
}

bool BossProgress(std::uint8_t before, std::uint8_t after)
{
    return before != after && (after == 1 || after == 3 || IsWipe(before, after));
}

void OfflineProgressClock::Tick(std::uint32_t diffMs)
{
    if (started) idleMs = AdvanceElapsed(idleMs, diffMs);
}

RecallAction OfflineRecall::Observe(bool inside, bool safe, std::uint32_t diffMs)
{
    sinceAttemptMs = AdvanceElapsed(sinceAttemptMs, diffMs);
    if (inside)
    {
        absentMs = 0;
        bool const arrived = pending;
        pending = false;
        return arrived ? RecallAction::Arrived : RecallAction::Wait;
    }
    absentMs = AdvanceElapsed(absentMs, diffMs);
    if (!safe || absentMs < OfflineRecallGraceMs || attempts >= OfflineRecallAttempts
        || (attempts && sinceAttemptMs < OfflineRecallRetryMs)) return RecallAction::Wait;
    ++attempts; // A refused teleport costs an attempt too.
    sinceAttemptMs = 0;
    return RecallAction::Summon;
}

bool RecallQuietOk(RecallQuiet const& q)
{
    return q.encounterKnown && !q.bossEngaged && q.driver && !q.realmGroup && q.leaderAi && q.leaderMasterIsDriver
        && q.leaderAlive && !q.leaderGhost && !q.leaderCombat && !q.leaderTransport && !q.leaderVehicle
        && !q.memberCombat;
}

bool RecallBodySafe(RecallBody const& b)
{
    return b.inWorld && !b.teleporting && b.alive && !b.ghost && !b.combat && !b.flight && !b.transport
        && !b.vehicle && !b.pendingBind && !b.inDungeon && b.difficultyMatches && b.destinationMatches;
}

bool RecallPvpBusy(RecallPvp const& p)
{
    return p.duel || p.battleground || p.battlegroundQueue || p.arenaObserved
        || !Realm::WintergraspPrivateReason(p.wintergrasp).empty();
}

bool ReassertDriverMaster(MasterFacts const& f)
{
    return f.driver && f.assigned && !f.released && f.sameBody && f.inJobGroup && !f.foreignLease
        && !f.masterIsDriver && f.masterEmpty;
}

RestartRoster DecideRestartRoster(std::uint32_t stageElapsedMs, std::uint32_t absent, std::uint32_t present,
    bool leaderPresent, std::uint32_t minMembers)
{
    if (!absent || stageElapsedMs < OfflineRestartAbsentMs || !leaderPresent) return RestartRoster::Wait;
    return present >= minMembers ? RestartRoster::DropAbsent : RestartRoster::TooFew;
}

bool AbandonLostMember(bool benchmark, bool lost, bool trainingJournal, std::uint32_t stageElapsedMs)
{
    return !benchmark && lost && !trainingJournal && stageElapsedMs >= OfflineCleanupFailMs;
}

std::uint32_t LostFor(bool lost, std::uint32_t stageElapsedMs, std::optional<std::uint32_t>& lostSince)
{
    if (!lost)
    {
        lostSince.reset();
        return 0;
    }
    if (!lostSince || *lostSince > stageElapsedMs) lostSince = stageElapsedMs;
    return stageElapsedMs - *lostSince;
}

EntryHold DecideEntryHold(bool memberDungeon, bool settingUp, bool sent, bool fighting, bool alive, bool teleporting,
    bool riding, bool held)
{
    if (memberDungeon && settingUp && !sent && !fighting && alive && !teleporting && !riding) return EntryHold::Hold;
    return held ? EntryHold::Release : EntryHold::None;
}

bool EntryHoldOwns(bool controlled, bool inJobGroup, bool touched, bool grouped)
{
    return controlled && (inJobGroup || (!touched && !grouped));
}

bool EntryHoldStops(bool held, bool moving)
{
    return !held || moving;
}

bool HandbackBodyLost(bool controlled, bool grouped, bool inJobGroup, bool groupReleased, bool masterReleased,
    bool removedByJob, bool foreignMaster)
{
    return !controlled || (grouped ? !inJobGroup : !(groupReleased || masterReleased || removedByJob)) || foreignMaster;
}

SlotRelease DecideSlotRelease(bool benchmark, bool failedReported, std::uint32_t sinceReportMs,
    std::uint32_t heldMembers)
{
    if (benchmark || !failedReported) return SlotRelease::Keep;
    if (sinceReportMs < OfflineSlotReleaseMs) return SlotRelease::Wait;
    return heldMembers ? SlotRelease::Keep : SlotRelease::Release;
}

bool ReturnHeldBody(bool memberDungeon, bool failedReported, std::uint32_t sinceReportMs, HeldBody const& body)
{
    return memberDungeon && !body.placed && !body.trainingJournal && !body.otherOwner && !body.teleporting
        && !body.busy && body.returns < StrayReturnLimit
        && DecideSlotRelease(false, failedReported, sinceReportMs, 0) == SlotRelease::Release;
}

bool StrayReturnsExhausted(bool memberDungeon, bool failedReported, std::uint32_t sinceReportMs, HeldBody const& body)
{
    HeldBody fresh = body;
    fresh.returns = 0;
    return body.returns >= StrayReturnLimit && ReturnHeldBody(memberDungeon, failedReported, sinceReportMs, fresh);
}

HeldBody StrayReturnFacts(StrayObservation const& seen)
{
    HeldBody body;
    body.placed = seen.inCopy || seen.atOrigin;
    body.trainingJournal = seen.journal || seen.runTouched;
    body.otherOwner = seen.realmOwner || seen.dummyTrial || seen.trainingDc;
    body.teleporting = seen.teleporting;
    // CanProjectDungeonBody's gates for a body someone else is dealing with.
    body.busy = seen.combat || seen.pvp || seen.dealing || seen.pendingBind || seen.queued;
    body.returns = seen.returns;
    return body;
}

bool HoldSlotForHandbacks(bool memberDungeon, bool disbanded, bool handbackPending, std::uint32_t sinceDisbandMs)
{
    return memberDungeon && disbanded && handbackPending && sinceDisbandMs < OfflineSlotReleaseMs;
}

bool JobTrainingClearProved(bool memberDungeon, bool releasing, bool masterIsDriver, bool inCopy, bool atOriginInGroup)
{
    if (memberDungeon && releasing) return true;
    // As BenchmarkCanClearRun accepts its recovery location: a heroic's teardown returns its leader to its origin.
    return masterIsDriver && (inCopy || (memberDungeon && atOriginInGroup));
}

bool TrainingReceiptAccepted(bool exists, bool revoked, bool ownToken, bool memberDungeon, bool releasing)
{
    return exists && ownToken && (!revoked || (memberDungeon && releasing));
}

bool CleanupFencesBody(bool pending, bool memberDungeon, bool inRoster)
{
    return pending && (!memberDungeon || inRoster);
}

char const* TrainingCleanupSkipScope(bool controllerPending, bool rosterOnly)
{
    return !controllerPending && rosterOnly ? "heroic_roster" : "all";
}

Decision Decide(OfflineRaidState const& state, OfflineRaidLimits const& limits)
{
    if (state.humanOnline)
        return {Verdict::Done, "human_login"};
    if (state.elapsedMs >= limits.timeoutMs)
        return {Verdict::Done, "timeout"};
    if (!state.leaderPresent || state.membersPresent < limits.minMembers)
    {
        if (state.shortMs < OfflineShortRosterStopMs)
            return {Verdict::Continue, {}};
        return {Verdict::Done, state.leaderPresent ? "too_few" : "leader_lost"};
    }
    if (state.maxWipesOnOneBoss >= limits.maxWipesPerBoss)
        return {Verdict::Done, "boss_wipe_cap"};
    if (state.wipes >= limits.maxWipes)
        return {Verdict::Done, "wipe_cap"};
    if (state.bossesTotal && state.bossesDone == state.bossesTotal)
        return {Verdict::Done, "cleared"};
    if (!state.dcEnabled && state.dcOffMs >= 30000)
        return state.restarts >= limits.maxRestarts ? Decision{Verdict::Done, "dc_stalled"}
                                                    : Decision{Verdict::Restart, "dc_stopped"};
    return {Verdict::Continue, {}};
}

bool InsideRunInstance(RunBody const& body)
{
    // teleportNear is deliberately not read: a near teleport stays on the map and in the copy.
    return body.inJobGroup && body.inWorld && !body.worldport && body.sameMap && body.sameCopy;
}

bool FullWipeHold::Observe(std::uint32_t inside, std::uint32_t deadInside, bool dcEnabled,
    std::optional<bool> bossEngaged, std::uint32_t diffMs)
{
    bool const wiped = inside && deadInside >= inside && dcEnabled && bossEngaged == false;
    heldMs = wiped ? AdvanceElapsed(heldMs, diffMs) : 0;
    return wiped && heldMs >= OfflineFullWipeMs;
}

bool IsWipe(std::uint8_t oldState, std::uint8_t newState)
{
    return oldState == 1 && (newState == 0 || newState == 2);
}

bool FreshEncounters(std::vector<std::uint8_t> const& bossStates, std::uint32_t completedEncounterMask)
{
    return !bossStates.empty() && completedEncounterMask == 0
        && std::none_of(bossStates.begin(), bossStates.end(), [](std::uint8_t state) { return state == 3; });
}

std::uint32_t AdvanceElapsed(std::uint32_t elapsed, std::uint32_t diff)
{
    auto const maximum = std::numeric_limits<std::uint32_t>::max();
    return diff > maximum - elapsed ? maximum : elapsed + diff;
}

std::string OfflineRaidStopReason(bool humanOnline, bool moduleEnabled, bool keepCast,
    bool driverPresent, std::uint32_t elapsedMs, std::uint32_t timeoutMs, bool instanceStrategies)
{
    if (humanOnline)
        return "human_login";
    if (elapsedMs >= timeoutMs)
        return "timeout";
    if (!moduleEnabled)
        return "module_disabled";
    if (!keepCast)
        return "keep_cast_off";
    if (!driverPresent)
        return "driver_lost";
    if (!instanceStrategies)
        return "instance_strategies_off";
    return {};
}
}
