// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#ifndef MOD_LEEROY_OFFLINE_RAID_POLICY_H
#define MOD_LEEROY_OFFLINE_RAID_POLICY_H

#include "LeeroyRealmCleanup.h"

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <string>
#include <utility>
#include <vector>

namespace Leeroy::Guild
{
// Checking an overlapping day permit may inspect the driver. Only a separately authorized
// preparation or the ordinary start may initiate its bounded provisioning/login.
template <class Get, class Ensure>
auto OfflineDriverReadiness(bool inspectOnly, Get get, Ensure ensure)
{
    using Readiness = decltype(ensure());
    if (inspectOnly) return get() ? Readiness::Ready : Readiness::PendingLogin;
    return ensure();
}

inline std::string OfflineDriverConflict(std::uint32_t driver, std::uint32_t human, bool cast,
                                         std::vector<std::uint32_t> const& members)
{
    if (!driver || driver == human || cast) return "driver_unavailable:driver_not_separate";
    if (std::find(members.begin(), members.end(), driver) != members.end()) return "driver_unavailable:driver_is_member";
    return {};
}

struct OfflineRaidLimits
{
    std::uint32_t maxWipes, maxWipesPerBoss, timeoutMs, minMembers, maxRestarts;
};

// A reserve replaces a setup loss only until the raid has its requested headroom.
// The running minimum stays unchanged; the raid never exceeds its real capacity.
inline std::size_t OfflineReserveTarget(std::size_t capacity, std::size_t minimum, std::size_t reserves)
{
    return std::min(capacity, std::min(capacity, minimum) + std::min<std::size_t>(reserves, 2));
}

struct OfflineReserveAdmission
{
    std::vector<std::uint32_t> accepted;
    std::vector<std::pair<std::uint32_t, std::string>> skipped;
};

template <class Refusal>
OfflineReserveAdmission AdmitOfflineReserves(std::size_t capacity, std::size_t minimum,
    std::size_t present, std::vector<std::uint32_t> const& reserves, Refusal refusal)
{
    OfflineReserveAdmission out;
    auto target = OfflineReserveTarget(capacity, minimum, reserves.size());
    for (auto guid : reserves)
    {
        auto reason = present + out.accepted.size() < target ? refusal(guid) : std::string{"reserve_unused"};
        if (reason.empty()) out.accepted.push_back(guid);
        else out.skipped.emplace_back(guid, std::move(reason));
    }
    return out;
}

struct OfflineRaidState
{
    std::uint32_t elapsedMs;
    bool humanOnline, leaderPresent;
    std::uint32_t membersPresent, wipes, maxWipesOnOneBoss, bossesDone, bossesTotal;
    bool dcEnabled;
    std::uint32_t dcOffMs, restarts;
    std::uint32_t shortMs; // How long the leader has been out or the roster under the minimum, without a break.
};

enum class Verdict { Continue, Restart, Done };
struct Decision { Verdict verdict; std::string reason; };

// leader_lost and too_few end a run only once the leader has been out, or the roster under the minimum, for
// this long without a break: one tick's reading is not a lost raid. Until then the run waits (no restart and
// no clear), so a body that is back by then never stops it.
inline constexpr std::uint32_t OfflineShortRosterStopMs = 10000;
Decision Decide(OfflineRaidState const& state, OfflineRaidLimits const& limits);

// Uses world elapsed time, not a wall clock or the mind's heartbeat. Progress
// means the same native engagement/completion/wipe transition sent to the mind.
struct OfflineProgressClock
{
    std::uint32_t idleMs = 0;
    bool started = false;
    void Progress() { started = true; idleMs = 0; }
    void Tick(std::uint32_t diffMs);
    bool Expired(std::uint32_t limitMs, std::optional<bool> bossEngaged) const
    {
        return started && limitMs && idleMs >= limitMs && bossEngaged.has_value() && !*bossEngaged;
    }
};

// A member is inside the run's copy while its body is there: in the job's group, in the world, on the run's
// map and copy. A near teleport moves it within that copy and keeps it inside: dungeon-clear's stranded
// recovery (2026-11-14, Naxx 10: three members in one tick; 2026-11-16, ICC 25: sixteen), its raid-wipe
// regroup at the entrance, the Trial of the Crusader floor drop and the Ulduar Leviathan pass all move
// members, the tank included, that way, and each such tick used to stop the run too_few or leader_lost.
// Only a worldport (a far teleport) takes a member out until it arrives.
struct RunBody
{
    bool inJobGroup = false, inWorld = false, teleportNear = false, worldport = false;
    bool sameMap = false, sameCopy = false;
};
bool InsideRunInstance(RunBody const& body);

// Everyone inside is dead and no boss is engaged: nobody is left to run dungeon-clear's own rez recovery or
// raid-wipe regroup (2026-11-15, ICC 10: all nine died at Lady Deathwhisper, dungeon-clear stayed on, and the
// raid lay there until the mind's 30-minute stall watchdog stopped it). After this hold the job switches
// dungeon-clear off, and its dc_stopped restart revives everyone at the entrance.
inline constexpr std::uint32_t OfflineFullWipeMs = 30000;
struct FullWipeHold
{
    std::uint32_t heldMs = 0;
    bool Observe(std::uint32_t inside, std::uint32_t deadInside, bool dcEnabled, std::optional<bool> bossEngaged,
        std::uint32_t diffMs);
};
bool IsWipe(std::uint8_t oldState, std::uint8_t newState);
std::uint32_t AdvanceElapsed(std::uint32_t elapsed, std::uint32_t diff);

// A new copy keeps each boss at TO_BE_DECIDED (5) until that boss's own script loads with its grid, so
// unloaded bosses are fresh. Only a recorded kill (DONE, 3) or a completed-encounter credit marks a used copy.
bool FreshEncounters(std::vector<std::uint8_t> const& bossStates, std::uint32_t completedEncounterMask);

// Dungeon-clear finds a raid's bosses by their static spawns. A map with none (Trial of the Crusader:
// its herald's event summons every boss) has an empty roster, and `dc on` refuses it with "No bosses
// found for this map" on every try, so setup names it at once instead of waiting out its timer.
inline constexpr char const* OfflineNoDcBosses = "dc_no_bosses";
std::string DcRosterRefusal(std::size_t bosses);

// Dungeon-clear's leader run as the offline job reads it on a Running tick. Door is its auto-pause in
// front of a door it cannot open. Paused is any other hold: dungeon-clear's null-door fallback (a
// blocked path with no door object) or, once the Training Ground acts (`[training] act` and 28 days
// of pulls), its boss hold: the training listener sets WaitAtBoss on every offline run's tank and
// releases each hold, native resuming it after 20 s. Nobody types `dc pause` in an offline raid.
// Stalled is an unpaused run whose leader carries a stall reason that is not a door's: dungeon-clear
// gave up on its route ("Can't path to <boss>", "Stuck near <boss>", ...) and waits for a `dc skip`.
// It used to read as on: 2026-11-23, Naxx 10 sat 24 minutes before Gothik with dc_state=on until the
// mind's 30-minute watchdog stopped it.
enum class DcPhase { Unknown, Off, On, Paused, Door, Stalled };
DcPhase ReadDcPhase(bool leaderPresent, bool enabled, bool paused, bool pausedAtDoor, bool routeStalled = false);
char const* DcPhaseCode(DcPhase phase); // The heartbeat's dc_state: unknown, off, on, paused, door, stalled.

// A hold out of every boss fight ends the run after this long, naming it (dc_door_blocked, dc_paused
// or dc_unreachable). Nothing in an offline raid opens such a door: on 2026-11-13 Ulduar's Flame Leviathan
// gate, which only the siege-vehicle event opens, held a 25-man run until the mind's 30-minute
// watchdog stopped it. A training boss hold resumes within 20 s, so only a stuck one stops as
// dc_paused. The clock counts held time (a door, a pause or a route stall, every boss disengaged) for
// one dungeon-clear target until the run makes real progress: dungeon-clear clears a route stall
// itself whenever it moves again, so a stall that comes and goes before the same boss still ends after
// 5 held minutes (2026-11-27, Naxx 10: 4 minutes stalled before Gluth, 9 s on, then held at his door,
// and the reset cost the run 4 more minutes). Real progress (a boss engaged, killed or wiped: the job's
// progress mark moves), an engaged boss or a new target resets it; time in any other phase is not
// counted, nor lost. targetEntry 0 is a target not read this tick and changes nothing.
inline constexpr std::uint32_t OfflineDcHoldStopMs = 300000;
inline constexpr char const* OfflineDcUnreachable = "dc_unreachable";
struct DcHold
{
    std::uint32_t heldMs = 0;
    std::uint32_t target = 0;   // dungeon-clear's next boss (creature entry) the held time belongs to
    std::int64_t progress = 0;  // the run's progress mark the held time was counted after
    std::string Observe(DcPhase phase, std::optional<bool> bossEngaged, std::uint32_t diffMs,
        std::uint32_t targetEntry = 0, std::int64_t progressMark = 0);
};

// Instance-script boss indices dungeon-clear cannot reach on a map. Naxxramas (533): Gothik the
// Harvester (11) waits on his balcony (2642, -3387, z 285.5, 18 yards above his room's floor), passive
// until struck, and the navmesh has no route up to him (2026-11-23: "UNREACHABLE: no navigable route");
// the Four Horsemen (12) are a spell-credit encounter its roster never lists, behind the two gates that
// only Gothik's death opens; Sapphiron (13) and Kel'Thuzad (14) are reached only by the hub's teleporter
// after the four wings, and dungeon-clear does not use teleporters (its route stalls there with the run
// still enabled). Ulduar (603), with the Leviathan pass (patches/mod-dungeon-clear): Flame Leviathan (0)
// is passed, never fought; the Assembly of Iron (4), Hodir (7), Thorim (8), Freya (9) and Algalon (13)
// are spell-credit encounters its roster never lists; Mimiron (10) is on the far side of the tram,
// Vezax (11) behind the Keepers' gate and Yogg-Saron (12) below him. What it clears is Ignis,
// Razorscale, XT-002, Kologarn and Auriaya.
std::vector<std::uint32_t> DcUnreachableBosses(std::uint32_t mapId);

// An unreachable boss dungeon-clear's roster still lists blocks every boss after it in its order: it heads
// there, stalls, and waits for a `dc skip` nobody types. The offline job types it for these (creature
// entry, as the roster keys them): Naxxramas' Gothik (16060), the Military Quarter's middle boss, so the
// run goes on to the Construct Quarter (Patchwerk, Grobbulus, Gluth, Thaddius) and ends cleared_reachable.
// Only for a run dungeon-clear is driving out of every fight (no boss engaged, leader out of combat), at
// most OfflineDcPassLimit times a job: each `dc on` (a restart) forgets the skips.
inline constexpr std::uint32_t OfflineDcPassLimit = 16;
std::vector<std::uint32_t> OfflineDcPassEntries(std::uint32_t mapId);
struct OfflineDcPassFacts
{
    std::uint32_t mapId = 0, targetEntry = 0, passes = 0;
    bool enabled = false, paused = false, leaderCombat = false;
    std::optional<bool> bossEngaged;
};
bool OfflineDcPassDue(OfflineDcPassFacts const& facts);

// The hello features (dc_toc, dc_ulduar) for the raids the dungeon-clear this build carries can run for an
// offline raid beyond its baseline: Trial of the Crusader, whose bosses its baseline roster cannot find (all are
// summons), and Ulduar, whose Flame Leviathan gate it cannot pass. The mind plans neither without its feature.
inline constexpr char const* OfflineDcTocFeature = "dc_toc";
inline constexpr char const* OfflineDcUlduarFeature = "dc_ulduar";
std::vector<std::string> DcRaidFeatures(bool trialOfTheCrusader, bool ulduar);
// Every boss dungeon-clear can reach is done and some boss it cannot reach is not: the run ends as
// cleared_reachable instead of idling until the stall watchdog or the timeout. Empty states, an
// empty table, an out-of-range index or an "unreachable" boss that is in progress, failed or in a
// special phase (a manual `dc skip` or a teleporter used after all opened the way) never claim it.
bool ClearedReachable(std::vector<std::uint8_t> const& bossStates, std::vector<std::uint32_t> const& unreachable);
inline constexpr char const* OfflineClearedReachable = "cleared_reachable";

// One requested body at an offline raid start, as the start reads it. OfflineBodyCode names it by the first
// fact that applies, in the order the start checks them (the Realm owns it, its group has a Realm owner, a
// dummy trial owns it, his come_to_me stay holds it, it is not the cast's, it is in or bound for a dungeon),
// then the body's own state (Unusable: offline, not_available, in_bg, dead, in_flight, in_lfg, teleporting,
// in_instance, in_combat); empty: usable. A start refused for one body lists every requested body with a code
// (OfflineUnavailable), so the mind leaves them all out of its next plan at once: on 2026-11-29 six members
// still inside his ICC copy were refused one a quarter hour, and the first pull came 92 minutes late.
struct OfflineBodyFacts
{
    std::uint32_t guid = 0;
    bool realmOwner = false, realmGroup = false, dummyTrial = false, stringStay = false, notCast = false;
    bool inInstance = false;
    std::string unusable;
};
std::string OfflineBodyCode(OfflineBodyFacts const& facts);
std::vector<std::pair<std::uint32_t, std::string>> OfflineUnavailable(std::vector<OfflineBodyFacts> const& bodies);

// Empty error admits. Repeated stops during our teardown are no-ops; a finished or foreign job is refused.
std::string OfflineStopError(bool connected, bool owned, bool finished, bool tearingDown,
    bool stopped, std::optional<bool> bossEngaged);
bool BossProgress(std::uint8_t before, std::uint8_t after);

// A running offline raid may recall an unchanged, still-owned follower. These are
// per-member, per-run bounds; arriving never replenishes the attempt budget.
enum class RecallAction { Wait, Summon, Arrived };
struct OfflineRecall
{
    std::uint32_t absentMs = 0, sinceAttemptMs = 0, attempts = 0;
    bool pending = false;
    RecallAction Observe(bool inside, bool safe, std::uint32_t diffMs);
};
inline constexpr std::uint32_t OfflineRecallGraceMs = 30000;
inline constexpr std::uint32_t OfflineRecallRetryMs = 60000;
inline constexpr std::uint32_t OfflineRecallAttempts = 3;

// Recall is only sent while the raid is quiet: a known, unengaged encounter, the
// job's driver, no Realm owner in the group, and a leader and group out of combat.
struct RecallQuiet
{
    bool encounterKnown = false, bossEngaged = false, driver = false, realmGroup = false;
    bool leaderAi = false, leaderMasterIsDriver = false, leaderAlive = false, leaderGhost = false;
    bool leaderCombat = false, leaderTransport = false, leaderVehicle = false, memberCombat = false;
};
bool RecallQuietOk(RecallQuiet const& quiet);

// One absent follower's body. The adapter fills it only for an owned body that is
// not already inside; inDungeon short-circuits before any destination lookup.
struct RecallBody
{
    bool inWorld = false, teleporting = false, alive = false, ghost = false, combat = false;
    bool flight = false, transport = false, vehicle = false, pendingBind = false, inDungeon = false;
    bool difficultyMatches = false, destinationMatches = false;
};
bool RecallBodySafe(RecallBody const& body);

struct RecallPvp
{
    bool duel = false, battleground = false, battlegroundQueue = false, arenaObserved = false;
    Realm::WintergraspMemberFacts wintergrasp{};
};
bool RecallPvpBusy(RecallPvp const& pvp);

// The PvP facts need the battlefield manager and the arena observer, so they are
// read last and only for a body every cheaper check already admits.
template<class ReadPvp>
bool RecallSafe(RecallQuiet const& quiet, bool owned, RecallBody const& body, ReadPvp&& readPvp)
{
    return RecallQuietOk(quiet) && owned && RecallBodySafe(body) && !RecallPvpBusy(readPvp());
}

// The driver is a separate self-mastered bot outside the raid group. Stock playerbots
// (ResetAiAction on an empty group list or a leader change) clears a master that is
// not in the bot's group, and FindNewMaster finds no master in an all-bot raid, so a
// member can be left masterless: then it thinks on the slow path, is no longer
// protected from an arena captain's gather, and teardown cannot prove it is ours.
// Restore the driver only for a body this job still holds whose master is empty; a
// non-empty foreign master is someone else's control and stays an ownership change.
struct MasterFacts
{
    bool driver = false, assigned = false, released = false, sameBody = false, inJobGroup = false;
    bool masterIsDriver = false, masterEmpty = false, foreignLease = false;
};
bool ReassertDriverMaster(MasterFacts const& facts);

// A restart needs every remaining roster member back at the entrance. After this
// grace an absent member is dropped from the restart gate when the members present
// still meet the minimum (Decide's too_few rule); otherwise the run stops too_few.
// The leader is never dropped: its absence fails the restart at its own timeout.
inline constexpr std::uint32_t OfflineRestartAbsentMs = 30000;
enum class RestartRoster { Wait, DropAbsent, TooFew };
RestartRoster DecideRestartRoster(std::uint32_t stageElapsedMs, std::uint32_t absent, std::uint32_t present,
    bool leaderPresent, std::uint32_t minMembers);

// Teardown: once cleanup has failed (60 s), a member this job no longer holds (other
// group, other master, other body) stops blocking the members it does hold, unless it
// carries a training journal that only a restore on that body can clear. Benchmarks
// keep their stricter recovery and never abandon a participant.
inline constexpr std::uint32_t OfflineCleanupFailMs = 60000;
bool AbandonLostMember(bool benchmark, bool lost, bool trainingJournal, std::uint32_t stageElapsedMs);
// How long one body has failed the ownership proof, on its own clock (review O2): counted from the stage time it was
// first found lost, and forgotten once it is held again.
std::uint32_t LostFor(bool lost, std::uint32_t stageElapsedMs, std::optional<std::uint32_t>& lostSince);

// A member heroic holds each body where it stands, with the AI's own check delay, from the tick Grouping records its
// origin until it is sent (live 87ab1cfe: a body still walking at grouping was more than 5 yd from its origin 1.5 s
// later, and its entry was refused). A body in a fight, dead, being teleported or riding (a taxi flight, a transport
// or a vehicle, whose MotionMaster must not be cleared) is let go at once, and so is every held body once the job is
// no longer setting up: a stop or a teardown never leaves an AI delayed past the job's next tick.
inline constexpr std::uint32_t EntryHoldMs = 1000;
enum class EntryHold { None, Hold, Release };
EntryHold DecideEntryHold(bool memberDungeon, bool settingUp, bool sent, bool fighting, bool alive, bool teleporting,
    bool riding, bool held);
// Review r1 I1: which bodies a heroic's setup holds. Its origin is recorded on Grouping's first tick, so a body is held
// from then: one the job controls that is in the job's group, or that the job has not touched yet and is in no group
// (admission took it groupless and masterless).
bool EntryHoldOwns(bool controlled, bool inJobGroup, bool touched, bool grouped);
// Review r1 M1: a hold stops the body when it first holds it, and again whenever it is moving: renewing only the AI's
// delay would let a spline it started carry it on.
bool EntryHoldStops(bool held, bool moving);
// Review O1, r1 M2 and r2 N3: a heroic's body has lost the job in its handback when the job no longer controls it, when
// it is in another group, when it is groupless though neither the job's disband nor the job's own removal (the job
// took it out of the group, or released its master) put it there, or when its master was assigned and is now someone
// other than the job's driver.
bool HandbackBodyLost(bool controlled, bool grouped, bool inJobGroup, bool groupReleased, bool masterReleased,
    bool removedByJob, bool foreignMaster);

// After cleanup_failed was reported, an ordinary offline raid keeps its native slot
// for this long, then releases it unless a member is still provably held (connected,
// same body, in the job's group under the job's driver). Benchmarks never release.
inline constexpr std::uint32_t OfflineSlotReleaseMs = 600000;
enum class SlotRelease { Keep, Wait, Release };
SlotRelease DecideSlotRelease(bool benchmark, bool failedReported, std::uint32_t sinceReportMs,
    std::uint32_t heldMembers);

// A member heroic's teardown waits until every body it holds is in its copy or back at its origin. A held body that
// wandered off by itself (live 2026-12-20: guid 363 within 1.5 s of grouping, three more within hours) never comes
// back on its own: the job holds it, so nothing else moves it, and DecideSlotRelease keeps the slot because it is held
// (15 h, and every cast body fenced busy:training_cleanup meanwhile). So once that rule's ten minutes have run, the
// job returns such a body to the origin it recorded, as its teardown returns the bodies it sent in, and the teardown
// then finishes on its own proofs (disband checkpoint, handback, settled receipt). Never a body with a training
// journal (left as it is), another owner as well, or one between maps. Ordinary offline raids and benchmarks keep
// the rule above. A body busy with someone (a fight, a duel or other PvP, a trade or invite, a pending bind, a queue) is
// skipped for that tick, and a body that keeps leaving is returned at most StrayReturnLimit times.
struct HeldBody
{
    bool placed = false; // In the job's copy or at its recorded origin.
    bool trainingJournal = false;
    bool otherOwner = false;
    bool teleporting = false;
    bool busy = false;
    std::uint32_t returns = 0;
};
inline constexpr std::uint32_t StrayReturnLimit = 20;
bool ReturnHeldBody(bool memberDungeon, bool failedReported, std::uint32_t sinceReportMs, HeldBody const& body);
// The body ReturnHeldBody would return but for its StrayReturnLimit: log cleanup_return_exhausted once.
bool StrayReturnsExhausted(bool memberDungeon, bool failedReported, std::uint32_t sinceReportMs, HeldBody const& body);

// What the game sees of one held body, before it is reduced to the facts above.
struct StrayObservation
{
    bool inCopy = false, atOrigin = false;
    bool journal = false, runTouched = false; // A run that touched the roster's settings is restored only in place.
    bool realmOwner = false, dummyTrial = false, trainingDc = false;
    bool teleporting = false;
    bool combat = false, pvp = false, dealing = false, pendingBind = false, queued = false;
    std::uint32_t returns = 0;
};
HeldBody StrayReturnFacts(StrayObservation const& seen);

// Past its disband a member heroic still has to hand each body back and persist that. Releasing its slot meanwhile
// hands the rest to recovery, which accepts a body only where it stands, so one that walked off would fence the
// roster for good. Keep the slot while a handback is pending, for at most OfflineSlotReleaseMs after the disband.
bool HoldSlotForHandbacks(bool memberDungeon, bool disbanded, bool handbackPending, std::uint32_t sinceDisbandMs);

// Whether a job may end its leader's training-run registration. The leader must be its body under the driver, in
// the copy. A member heroic's leader may also be back at its recorded origin in the job's group (its teardown
// returns it there), and a member heroic that is giving its slot back may end its own registration outright: no
// training handle is ever admitted to one, so ending it restores at most the leader's DC run it adopted at start
// (live: training_run_cleared=false).
bool JobTrainingClearProved(bool memberDungeon, bool releasing, bool masterIsDriver, bool inCopy, bool atOriginInGroup);
// Whether the job's training receipt still lets it end that registration: the receipt exists, carries the job's token
// and was not revoked. A member heroic giving its slot back may also use one a logout revoked (review N4): no training
// handle is ever admitted to a heroic, so the token protects nothing there.
bool TrainingReceiptAccepted(bool exists, bool revoked, bool ownToken, bool memberDungeon, bool releasing);

// Whether an offline job's pending training cleanup fences a body. A member heroic's fence is its own roster: no
// other body carries its training state (live 2026-12-20: every cast body fenced busy:training_cleanup for 15 h).
bool CleanupFencesBody(bool pending, bool memberDungeon, bool inRoster);
// What a pending training cleanup keeps the death-loop rescue from: a member heroic's five only, or every body.
char const* TrainingCleanupSkipScope(bool controllerPending, bool rosterOnly);

// Configuration may release the cast pins while a job is running. These checks also apply during setup/restarts,
// before the running-only policy can meaningfully count members or inspect encounter state.
std::string OfflineRaidStopReason(bool humanOnline, bool moduleEnabled, bool keepCast,
    bool driverPresent, std::uint32_t elapsedMs, std::uint32_t timeoutMs, bool instanceStrategies = true);
// Progression determines whether the raid is finished. It can include a DC
// pass, whereas the reported kills below include only earned encounters.
inline std::uint32_t CompletedRaidSlots(std::vector<std::uint8_t> const& states)
{
    return static_cast<std::uint32_t>(std::count(states.begin(), states.end(), 3));
}

// Gunship's DC pass sets the progression slot, never its encounter-credit bit.
inline bool EarnedRaidKill(std::uint32_t map, std::uint32_t boss, std::uint8_t state,
    std::uint32_t completedMask)
{
    return state == 3 && (map != 631 || boss != 2 || (completedMask & (1u << 2)) != 0);
}

}

#endif
