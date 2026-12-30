// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The Throne of the Tides stimuli's pure parts (tot-dojo-gate S1-S4 and S6): what `dojo tott start` accepts, the quick
// kill's clock (shared with Blackrock Caverns, DojoDungeon.h), Neptulon's gossip clock after S1's wipe and S6's watch
// of the party up the elevator. Training builds drive them from the world (src/Runtime/DojoTottStimulus.cpp); their
// lines are DojoTott.h's Format*Stim, and S5's XP comes from the observer's run.

#ifndef MOD_DOJO_TOTT_STIM_H
#define MOD_DOJO_TOTT_STIM_H

#include "DojoDungeon.h"
#include "DojoTott.h"

#include <array>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

namespace Dojo::TottStim
{
enum class Kind : uint8_t
{
    Wipe,          // S1: a forced wipe in Ozumat's phase 2, then a new attempt
    QuickKill,     // S3: one boss killed two seconds into its pull (Ozumat: into phase 3)
    Elevator,      // S6: the fixture takes the up trigger with four playerbots 30 yd behind
    RestartPrep,   // S2's first half: the defense system used, Ulthok not yet summoned, the fixture logged out inside
    Restart,       // S2's second half, after the worldserver restarted: back in that instance, then Ulthok
    SentriesPrep,  // S4's first half: the four sentries dead, the fixture logged out inside
    Sentries       // S4's second half, after the restart: back in that instance, door 4 and the corruptions read
};
char const* KindName(Kind kind);  // wipe, quickkill, elevator, restart-prep, restart, sentries-prep, sentries

struct Start
{
    Kind kind = Kind::Wipe;
    std::string token;
    Tott::Boss boss = Tott::Boss::Nazjar;  // quickkill's
    uint32_t instance = 0;                 // restart's and sentries': the map 643 instance its prep left the fixture in
};

// `dojo tott start <name> <token> [<boss>|<instance>]`: quickkill takes a boss, restart and sentries an instance id
// (1 or more), the rest nothing more. A refusal is one of unknown_stimulus, invalid_token, invalid_arguments,
// unknown_boss, invalid_instance.
struct Parsed
{
    std::optional<Start> start;
    std::string refusal;
};
Parsed ParseStart(std::string_view args);

// S3, shared with Blackrock Caverns: Ozumat's pull is the first sight of his phase 3.
using Dungeon::AurasLeft;
using Dungeon::QuickKill;
using Dungeon::QuickKillAfterMs;
using Dungeon::QuickKillLimitMs;
using Dungeon::QuickSampleMs;
// S3's kill checks and hazard exit, shared with Blackrock Caverns: a living Mind Fog is a pool of 76230's radius.
using Dungeon::Candidate;
using Dungeon::ExitSpot;
using Dungeon::KillFailure;
using Dungeon::KillMoment;
using Dungeon::Pool;
using Dungeon::PoolMargin;
using Dungeon::Ring;
using Dungeon::Spot;
// S3's exit leaves the hazards it can. A pool at least ScanYards wide, the runtime's search about the fixture (44834's
// 83608 covers the room), has no spot outside it: the exit leaves it out, so it still finds one clear of the rest, and
// the count reads that pulse's aura on whoever it still reaches. The rings it tries lie 2, 8 and 14 yd past the widest
// exit pool's radius plus the margin.
inline constexpr float ScanYards = 150.0f;
std::vector<Pool> ExitPools(std::vector<Pool> const& hazards);
std::array<float, 3> ExitRings(std::vector<Pool> const& pools);
// A Blight's pool is its pulse spell's widest effect radius. With none (no such spell, or no radius) it is no pool,
// never one of 0 yd, and the receipt names the spell.
std::optional<float> PulseReach(std::vector<float> const& radii);
// S3's Ozumat: his three sappers die once he carries his Blight (83585), the order of a real fight, so the third
// one's death takes it off him (Neptulon's script) before its first pulse, which would drop a Blight on the fixture
// after the kill; else BlightWaitMs after all three were up, if it never came. He casts it 3.5 s after his summon,
// 2 s after theirs. The receipt says which it was.
inline constexpr uint64_t BlightWaitMs = 5000;
enum class SappersCall : uint8_t
{
    Wait,
    Blight,
    Fallback
};
char const* SappersCallName(SappersCall call);  // wait, blight, fallback
SappersCall SappersDue(bool ozumatBlight, uint64_t sinceAllUpMs);
// How long after a sapper's, then Ozumat's, health is halved it is read again (FormatRegen): past the two seconds
// between two heals of a creature out of combat, and early enough for Ozumat's kill to come in time.
inline constexpr uint64_t RegenReadMs = 3000;
static_assert(RegenReadMs + QuickSampleMs < QuickKillLimitMs, "Ozumat is read before his quick kill is late");

// S1: from the wipe to Neptulon offering his gossip again. The wait runs past G8's 60 s, so a gossip that never comes
// reads the whole wait (long, a fail), never under the bar.
inline constexpr uint64_t GossipWaitMs = 90000;
uint32_t GossipBackMs(uint64_t wipedMs, std::optional<uint64_t> backMs, uint64_t nowMs);
bool GossipWaitOver(uint64_t wipedMs, uint64_t nowMs);
// S1's case: the first attempt reached phase 2, or there is nothing to wipe (phase2_not_reached). What follows the
// fixture's death is the reading itself: a wipe the instance never fails waits GossipWaitMs out and reads long.
std::string_view WipeFailure(bool phase2Reached);
// The new attempt's phase 2: Ozumat first seen alive no sooner than PhaseTwoMinMs after its start (his phase 2 comes at
// 96 s). One left over from the wiped attempt, one seen sooner and one never seen within PhaseTwoWaitMs are missed.
inline constexpr uint64_t PhaseTwoMinMs = 96000;
inline constexpr uint64_t PhaseTwoWaitMs = 110000;
enum class PhaseTwo : uint8_t
{
    Wait,
    Reached,
    Missed
};
PhaseTwo PhaseTwoAgain(bool ozumatAlive, uint64_t sinceStartMs, bool leftOver);
// A creature a stimulus loads (Map::LoadGrid) runs its JustRespawned, hence its Reset, at its first Update: in the
// first full pass of its dungeon map after the load, near a player or not (WorldObject::AddToWorld lists it for the
// next pass). A dungeon map gets a full pass only in MapMgr::Update's step 2, every third world tick. Neptulon's Reset
// sets his encounter back to NOT_STARTED, so his gossip (S1's two, S3's) waits, from the tick he was loaded or seen
// back, both GossipSettleMs and GossipSettleTicks world ticks: time alone is no pass when the world stalls.
inline constexpr uint64_t GossipSettleMs = 2000;
inline constexpr uint32_t GossipSettleTicks = 3;
bool GossipSettled(uint64_t sinceLoadMs, uint32_t ticksSinceLoad);
// From his start to the stimulus's own wipe or kill: his encounter out of IN_PROGRESS while the fixture lives
// (neptulon_reset_after_start), named at once with the state it fell to, never a phase 2 waited for. A setup fault,
// except in S1's second attempt, where it is the reading: the line is written with no phase 2.
std::string_view StartHeldFailure(bool inProgress, bool fixtureAlive);
// The core's EncounterState (InstanceScript.h) by name: not_started, in_progress, fail, done, special,
// to_be_decided; unknown past them.
char const* EncounterStateName(uint32_t state);
// S3's Ghur'sha: his release comes at Erunak's next full pass after the blow (11-22 ms in 5/5 runs). It is given up
// only once both ReleaseWaitMs and ReleaseWaitTicks world ticks have passed since: a stalled world is no pass.
inline constexpr uint64_t ReleaseWaitMs = 5000;
inline constexpr uint32_t ReleaseWaitTicks = GossipSettleTicks;
bool ReleaseGivenUp(uint64_t sinceBlowMs, uint32_t ticksSinceBlow);
// The tick the release is given up in. erunak_release_lost (his late first Reset cleared the release his blow set)
// only when the tick shows that: Ghur'sha there and still unselectable (his release never ran), Erunak alive and not
// evading, and the blow at his floor. Anything else is ghursha_not_released.
struct ReleaseMoment
{
    bool ghurshaPresent = false;
    bool ghurshaUnselectable = false;
    bool erunakAlive = false;
    bool erunakEvading = false;
    bool blowLanded = false;
};
std::string_view ReleaseFailure(ReleaseMoment const& moment);
// S2's case: the fixture inside Ulthok's summon trigger. Outside its box the handler drops the packet unread
// (ulthok_trigger_not_entered: a setup fault, no reading).
std::string_view UlthokTriggerFailure(bool inTrigger);
// The fixture dead before a pull was read: who killed him, by creature entry (0 for none), who had summoned that one (0
// for nobody), the spell that struck him last (0 for a swing) and when, in ms of the stimulus. S2 reads a death by
// Ulthok, or by one he summoned, as a fight begun. Any other is the stimulus's own fault, with no reading (PM,
// 2026-12-30): without this it read as an Ulthok who answers nobody.
struct FixtureDeath
{
    uint32_t by = 0;
    uint32_t summoner = 0;
    uint32_t spell = 0;
    uint64_t atMs = 0;
};
bool FightBegan(FixtureDeath const& death);
std::string FixtureDied(FixtureDeath const& death);  // fixture_died by=<entry> spell=<id> at_ms=<ms>
// S2's prep opens the defense system as a 3.3.5 client does. Its template carries lock 81 (Quick Open), and the core's
// use handler drops a bare CMSG_GAMEOBJ_USE on a locked object (CanBeUsedDirectlyBy), so a client casts the lock's open
// spell at it. The runtime asks the object which (GameObject::GetSpellForLock: 6247 Opening) and replays this
// CMSG_CAST_SPELL body: the cast count, the spell, no cast flags, the target mask and the object's packed guid.
inline constexpr uint32_t TargetGameObject = 0x800;  // TARGET_FLAG_GAMEOBJECT
std::vector<uint8_t> OpenLockCast(uint8_t castCount, uint32_t spell, uint64_t gameObjectGuid);
// Then the event progress must read the system used (and Ulthok not yet summoned) within DefenseWaitMs of the cast,
// which may be queued behind another or land a tick later; past it, the use did not take (defense_not_used).
inline constexpr uint64_t DefenseWaitMs = 5000;
enum class DefenseWait : uint8_t
{
    Wait,
    Used,
    NotUsed
};
DefenseWait DefenseWaitState(uint32_t progress, uint64_t sinceCastMs);

// S6: where a member's teleport landed. The trigger's own target (within TargetYards), else within LeaderYards of the
// leader (far-follow), else elsewhere. The target wins, so a leader still standing on it cannot make it a far-follow.
inline constexpr float TargetYards = 1.0f;
inline constexpr float LeaderYards = 10.0f;
struct Point
{
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;
};
enum class Destination : uint8_t
{
    Trigger,
    Leader,
    Other
};
char const* DestinationName(Destination to);  // trigger, leader, other
Destination DestinationOf(Point to, Point triggerTarget, Point leader);
float Yards(Point a, Point b);  // in three dimensions, as DestinationOf measures

// How a member came up: far-follow (to the leader), trigger-walk (to the trigger's target, seen outside its box after
// the leader went up: R13 or playerbots' own trigger follow walked it there), trigger-teleport (to the trigger's
// target, never seen outside the box), other (up with no teleport seen, or one elsewhere) or none (never up).
enum class Mover : uint8_t
{
    None,
    FarFollow,
    TriggerWalk,
    TriggerTeleport,
    Other
};
char const* MoverName(Mover mover);  // none, far-follow, trigger-walk, trigger-teleport, other

// S6: a member is up once it stands no more than R13's floor gap below the trigger's target (patch 0094's FLOOR_GAP,
// which test_tott_ids pins): further below, the strategy still sends it up.
inline constexpr float FloorGapYards = 60.0f;
bool Upstairs(float z, float topZ);

// S6's watch, from the leader's arrival upstairs: each member's first arrival, the destination of its last teleport
// before it, and whether it was seen outside the trigger box. It runs past G11's 30 s, so a late arrival reads long.
inline constexpr uint64_t ElevatorWatchMs = 45000;
class ElevatorWatch
{
public:
    explicit ElevatorWatch(std::vector<uint64_t> guids);
    void LeaderUp(uint64_t nowMs);                   // the first call counts
    void Outside(uint64_t member);                   // seen outside the trigger's box
    void Teleported(uint64_t member, Destination to);  // before the leader's arrival too
    // The same from where it landed, by DestinationOf, keeping its yards to the target and the leader for the receipt.
    void Teleported(uint64_t member, Point to, Point triggerTarget, Point leader);
    void Upstairs(uint64_t member, uint64_t nowMs);  // seen upstairs; its first sight is its arrival
    bool Done(uint64_t nowMs) const;                 // every member up, or ElevatorWatchMs after the leader
    uint32_t Members() const;
    uint32_t Reached() const;
    uint32_t SlowestMs() const;  // the latest arrival after the leader's, among those up

    struct Fact
    {
        uint64_t member = 0;
        Mover mover = Mover::None;
        std::optional<Destination> to;  // its last teleport's, before it was up
        std::optional<float> targetYards;  // that teleport's landing from the trigger's target, when measured
        std::optional<float> leaderYards;  // and from the leader
        bool outside = false;
        std::optional<uint32_t> afterMs;  // its arrival after the leader's
    };
    std::vector<Fact> Facts() const;  // in the members' order

private:
    struct Member
    {
        uint64_t guid = 0;
        std::optional<Destination> to;
        std::optional<float> targetYards, leaderYards;
        bool outside = false;
        std::optional<uint64_t> up;
    };
    Member* Find(uint64_t member);
    std::vector<Member> members;
    std::optional<uint64_t> leaderUp;
};
// S6's case: a party to watch and the fixture inside the up trigger's box, outside which the handler drops the packet
// unread (no_party, elevator_trigger_not_entered). A leader the trigger then leaves below is the reading: nobody up.
std::string_view ElevatorFailure(uint32_t members, bool inTrigger);

// S6's cleanup logs out whichever member is online, each tick. A login queued at the start (LoginRaidFixture) can land
// up to PartyLoginMs later, so it is done once that window has passed with nobody online, and failed when someone is
// still online PartyLogoutMs after the later of its own start and the window's end.
inline constexpr uint64_t PartyLoginMs = 30000;
inline constexpr uint64_t PartyLogoutMs = 30000;
enum class PartyLogout : uint8_t
{
    Wait,
    Done,
    Failed
};
PartyLogout PartyLogoutState(bool anyOnline, uint64_t sinceLoginMs, uint64_t sinceLogoutMs);
// What that cleanup does with one member online this tick: nothing while it is out of the world or teleporting, else
// home to map 0 first, and there unbind it from map 643 if it is bound, and log it out.
enum class PartyStep : uint8_t
{
    Skip,
    Home,
    UnbindAndLogout,
    Logout
};
PartyStep PartyStepOf(bool inWorld, bool teleporting, bool home, bool bound);
}  // namespace Dojo::TottStim

#endif
