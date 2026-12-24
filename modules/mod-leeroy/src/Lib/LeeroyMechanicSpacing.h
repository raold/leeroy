// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#ifndef MOD_LEEROY_MECHANIC_SPACING_H
#define MOD_LEEROY_MECHANIC_SPACING_H

#include "LeeroyHazardPolicy.h"
#include "LeeroyMechanicPolicy.h"

#include <cstddef>
#include <cstdint>
#include <optional>
#include <vector>

// Two additions to the mechanic responder, from the Death and Decay micro-sim (X1, X2b):
// - Encounter spacing (Leeroy.Mechanics.Spacing): while a listed boss is in combat and no mechanic binds them, the
//   responder's healers and ranged keep a boss's random-target ground effect's reach from every other member, so one
//   landing catches one body. A crowded bot steps away from the members inside that distance, a few yards an answer.
//   Melee and tanks stay on the boss, and stock's own positioning always comes first.
// - Stop casts (Leeroy.Mechanics.StopCasts): a bound member standing inside a live area it must leave stops its cast
//   (or a channel that holds it still) to walk out, when it can move, has somewhere to go and the cast would outlast
//   the walk: playerbots runs no action while a cast is being prepared.
// Pure decisions and geometry; Guild/MechanicJob.cpp applies them.
namespace Leeroy::Guild
{
// A listed fight: its map, its boss's creature entry (the normal entry: every difficulty spawns under it), the
// distance its healers and ranged keep from every other member, and stock's own regroup once the boss is low: at or
// under `regroupAtPct` health stock walks its ranged and healers back within 18 yards of `regroup`, so spacing keeps
// them within `regroupYards` of it and never pushes them past that ring.
struct SpacingEncounter
{
    std::uint32_t map = 0;
    std::uint32_t boss = 0;
    float yards = 0;
    HazardPoint regroup;
    float regroupYards = 0;
    float regroupAtPct = 0;
};
// Lady Deathwhisper: Death and Decay lands on a random member, 8 yards plus the target's 1.5-yard reach. Phase two:
// playerbots' ICC_LDW_TANK_POSTION and its 18-yard regroup (IccAddsLadyDeathwhisperAction), less half a yard.
inline constexpr SpacingEncounter kSpacingEncounters[] = {
    {631, 36855, 9.5f, {-593.7436f, 2211.298f, 49.476673f}, 17.5f, 95.0f},
};
// The listed fight on a map, if any.
std::optional<SpacingEncounter> SpacingEncounterOn(std::uint32_t map);
// The boss is low enough for stock's regroup (playerbots tests !HealthAbovePct, so the line itself counts).
bool SpacingRegroups(SpacingEncounter const& encounter, float bossHealthPct);

// The farthest one answer moves a bot, the least, and how far past the spacing a step clears every member (so a bot
// that got there is not asked again at once). The reach was 3 yards until #606's churn fix; 6 is deliberate (PM ruling,
// round 3): at 3 the phase-two replay's 90th percentile stayed over the dojo's keep line (12.8 steps per bot a minute,
// against 10.1 at 6), and the dojo's A/B judges what the longer step costs in both phases.
inline constexpr float kSpacingStepYards = 6.0f;
inline constexpr float kSpacingMinStepYards = 0.5f;
inline constexpr float kSpacingSlackYards = 0.5f;
// The spots a step weighs (SpacingSteps): kSpacingStepDirections directions, straight away from the crowd first and
// then turned either way in equal parts, each at the length that clears the nearest straight away and at every
// kSpacingStepRungYards up to kSpacingStepYards. A spot that clears no member gains at least kSpacingStepGainYards on
// where the bot stands, and clearances that close count as one. At most kSpacingStepOffers are offered, best first.
inline constexpr int kSpacingStepDirections = 16;
inline constexpr float kSpacingStepRungYards = 1.5f;
inline constexpr float kSpacingStepGainYards = 0.5f;
inline constexpr std::size_t kSpacingStepOffers = 8;
// A bot takes a new step at most this often; its own AI cadence may make it rarer (0.1-0.3 s under the owner, 0.5-0.7 s
// in an offline raid).
inline constexpr std::uint32_t kSpacingIntervalMs = 250;
// A chosen step is walked to until the bot is this near it, for at most its walk window (SpacingWalkWindowMs: at
// least kSpacingWalkMs), and only while the bot's last move still goes there (within kSpacingSameSpotYards): a move
// anyone else made ends it.
inline constexpr float kSpacingArriveYards = 0.5f;
inline constexpr std::uint64_t kSpacingWalkMs = 2000;
inline constexpr float kSpacingSameSpotYards = 0.5f;
// A step's walk window: kSpacingWalkMs, or half again the walk at the bot's run speed (yards a second) when that is
// longer, so a slowed bot is not given up on mid-walk, but never past twice kSpacingStockYieldMs; kSpacingWalkMs
// without a speed.
std::uint64_t SpacingWalkWindowMs(float length, float speed);
// Ranges a step never leaves: playerbots' own stand-offs (SpellDistance 28.5, HealDistance 38.5) less half a yard, so
// stock never walks the bot back. A ranged member stays within this of the boss and of its own target, a healer
// within this of every tank (of the boss when there is none).
inline constexpr float kSpacingRangedYards = 28.0f;
inline constexpr float kSpacingHealerYards = 38.0f;

// Who spaces: healers and ranged.
bool SpacingRole(std::uint8_t role);

// What an engaged listed encounter gets. `observe`: its run and phase lines (mechanic_spacing on/regroup/off), logged
// whenever the responder is on, so both arms of an A/B split at their own boss timing. `space`: the spacing itself
// (its lock-free keys, the owner's tanking read, the hazard scan), only with Leeroy.Mechanics.Spacing on.
struct SpacingEngagement
{
    bool observe = false;
    bool space = false;
};
SpacingEngagement SpacingEngagementFor(bool responderOn, bool bossEngaged, bool spacingOn);
// Whom the churn rate counts (`bots=`): a healer or ranged responder, alive and in the fight.
bool SpacingCountsBot(std::uint8_t role, bool alive, bool combat);

// What decides whether one body spaces now.
struct SpacingFacts
{
    bool on = false;      // Leeroy.Mechanics.Spacing, with the responder on
    bool engaged = false; // its instance's listed boss is alive and in combat
    std::uint8_t role = 0;
    bool combat = false;  // the body is in combat
    bool bound = false;   // a mechanic in force binds it: it is answering that, not idle
    bool yielded = false; // the raid lead's order or a move stock made owns it for now
    bool hazard = false;  // it stands in a known ground hazard: the hazard exit comes first
    bool chased = false;  // a hostile unit's victim: stock's add evasion moves it
    bool casting = false; // preparing a cast or channelling: a step would end it, so it waits until it is idle
};
bool SpacingApplies(SpacingFacts const& facts);

// Never fight stock: a move the responder did not issue, made less than this ago at normal, combat or forced
// priority (stock's Deathwhisper regroup, its add evasion, a shade's kite, its ranged spacing), owns the bot; spacing
// waits. Idle and wander moves do not count.
inline constexpr std::uint32_t kSpacingStockYieldMs = 3000;
// playerbots' MovementPriority, in its order.
enum class SpacingMove : std::uint8_t
{
    Idle,
    Wander,
    Normal,
    Combat,
    Forced,
};
bool SpacingYieldsToStock(SpacingMove lastMove, bool lastMoveOurs, std::uint32_t sinceMs);

// Whether to keep walking to a chosen step: still walking, not there yet, chosen less than its walk window ago, still
// clear of the known hazards, and, once its move was sent, the bot's last move still goes there (before that, the
// trigger's question and the action's ask again within one update, and the step must be the same both times).
bool SpacingKeepsWalking(HazardPoint spot, HazardPoint at, HazardPoint lastDestination, bool walking, bool sent,
    std::uint64_t ageMs, bool clear, std::uint64_t windowMs = kSpacingWalkMs);
// Whether another bot's chosen step counts as a body: one it is walking to, chosen less than its walk window ago.
bool SpacingStepCounts(bool walking, std::uint64_t ageMs, std::uint64_t windowMs = kSpacingWalkMs);
// A sent step cut short by a move of someone else's (stock's regroup, its add evasion): still walking, younger than
// its walk window, not reached, and the bot's last move goes elsewhere. The churn the stock yields leave: step, stock
// move, yield, a new step (mechanic_spacing ... cut=).
bool SpacingStepCut(HazardPoint spot, HazardPoint at, HazardPoint lastDestination, bool walking, bool sent,
    std::uint64_t ageMs, std::uint64_t windowMs = kSpacingWalkMs);
// The churn rate the logs carry: steps per spacing bot (healer or ranged responder) per minute; 0 without either.
float SpacingStepsPerBotMinute(std::uint32_t steps, std::uint32_t bots, std::uint64_t ms);

// A range a step keeps: within `yards` of `at`, or no farther than the bot already stands.
struct SpacingLeash
{
    HazardPoint at;
    float yards = 0;
};
bool SpacingKeepsLeashes(HazardPoint from, HazardPoint to, std::vector<SpacingLeash> const& leashes);

// What a bot's ranges are made of.
struct SpacingLeashFacts
{
    std::uint8_t role = 0;
    HazardPoint boss;
    float bossHealthPct = 100;
    std::optional<HazardPoint> target;    // a ranged member's own target
    std::vector<HazardPoint> tanks;       // every living tank responder in the instance
    std::optional<HazardPoint> ownerTank; // the owner, in the instance, alive and tanking
};
// A ranged member: the boss and its own target (kSpacingRangedYards). A healer: every tank, the owner included when
// he tanks, else the boss (kSpacingHealerYards). Both, once the boss is low: stock's regroup spot (regroupYards).
std::vector<SpacingLeash> SpacingLeashes(SpacingEncounter const& encounter, SpacingLeashFacts const& facts);

// The nearest other member on the bot's floor (kHazardHeightYards) stands nearer than `yards`.
bool SpacingCrowded(HazardPoint at, std::vector<HazardPoint> const& others, float yards);

// The hold: a bot that got spaced (it reached its step, or no member stands inside the spacing) holds that spot.
// While it still stands on it (within kSpacingHoldSpotYards) only a member inside kSpacingHoldYards, Death and Decay's
// own 8 yards, moves it again; members shifting about the spacing's line round it do not. Moved off it (stock's
// regroup, a mechanic exit), it spaces at the full distance until it holds again. A step still clears the nearest to
// the full distance. Without it, two thirds of phase two's steps in the dojo's Deathwhisper A/B (1216d) were a bot
// stepping again within 2 s of its own last step, two thirds against another spacing bot, often 8 to 9.5 yards away.
inline constexpr float kSpacingHoldYards = 8.0f;
inline constexpr float kSpacingHoldSpotYards = 1.0f;
// From the spot it holds, a step that clears no one must get past kSpacingHoldYards or gain this much on the bot's
// nearest; else it keeps the spot. A step that leaves a member inside 8 yards ends nothing for Death and Decay, and run
// 7 of the 1216f A/B (10.1 steps a bot a minute in phase two) took them one after another, bots pinched against each
// other on the regroup ring's edge: 26 of its 59 sampled steps landed inside 8 (11-13 in the other three runs).
inline constexpr float kSpacingHoldGainYards = 1.5f;
// The distance a bot spaces at now: kSpacingHoldYards while it stands on the spot it holds, else `yards`.
float SpacingTriggerYards(float yards, std::optional<HazardPoint> held, HazardPoint at);
// A sent step the bot got to (within kSpacingArriveYards of it) inside its walk window: it holds the step's spot.
bool SpacingStepReached(HazardPoint spot, HazardPoint at, bool walking, bool sent, std::uint64_t ageMs,
    std::uint64_t windowMs = kSpacingWalkMs);
// Whether a step's spot holds once reached, after the navmesh check landed it at `landed`: where the step was weighed
// (within kSpacingSameSpotYards), or clipped short but still clearing every member by `yards` plus kSpacingSlackYards.
// A landing clipped short of that is walked to but holds nothing.
bool SpacingLandingHolds(HazardPoint step, HazardPoint landed, std::vector<HazardPoint> const& others, float yards);
// What a bot holds after an answer that took no step: the spot it holds while it still stands on it, else where it
// stands once `clear` (no member inside the full distance), else nothing.
std::optional<HazardPoint> SpacingHoldAfter(std::optional<HazardPoint> held, HazardPoint at, bool clear);
// A hold belongs to the run it was taken in: its instance and the run's start (mechanic_spacing on). One stamped by
// another run or instance is no hold, so neither a run's end racing a bot's answer nor a bot that changed instances
// carries a hold into the next pull.
struct SpacingHoldStamp
{
    std::uint32_t map = 0;
    std::uint32_t instance = 0;
    std::uint64_t run = 0; // 0: no run engaged
    bool operator==(SpacingHoldStamp const&) const = default;
};
struct SpacingHeld
{
    HazardPoint spot;
    SpacingHoldStamp stamp;
};
// The spot a stored hold gives in the run `now`: its own while the stamps match and a run is engaged, else none.
std::optional<HazardPoint> SpacingHoldIn(SpacingHeld const& stored, SpacingHoldStamp now);
// Whether the end of the run at `map`/`instance` erases this hold: it was taken there, wherever its bot is now.
bool SpacingHoldEndsWith(SpacingHoldStamp const& stamp, std::uint32_t map, std::uint32_t instance);

// Steps for a crowded bot, best first, among the spots that keep every leash and stand clear of the known ground
// hazards (see kSpacingStepDirections): the shortest that clears every member by `yards` plus kSpacingSlackYards, least
// turned first; when none does, the ones that clear most (within kSpacingStepGainYards of the best, and clear of
// kSpacingHoldYards too when the best is), least turned and then shortest, and only if they gain
// kSpacingStepGainYards on where the bot stands, else none: a bot hemmed in stays. While the bot stands on the spot it
// holds (`held`), those must also get past kSpacingHoldYards or gain kSpacingHoldGainYards.
// "Away" weighs every member within `yards` by how far inside it stands; `fallback` (radians) is the way out when the
// others stand on the bot. Empty when it is not crowded. At the regroup ring's edge the old step, turned along the
// leash, gained a median 0.15 yards of clearance a yard walked and often left a member inside (the 1216d A/B).
std::vector<HazardPoint> SpacingSteps(HazardPoint at, std::vector<HazardPoint> const& others, float yards,
    std::vector<SpacingLeash> const& leashes, std::vector<HazardZone> const& hazards, float reach, float fallback,
    std::optional<HazardPoint> held = std::nullopt);

// A mechanic's area exists once the boss's cast completes: its start plus its cast time (an instant at once).
bool MechanicAreaLive(std::uint64_t nowMs, std::uint64_t startMs, std::uint32_t castMs);

// The area one bound body must leave, as the mechanic move resolves it for that body: a `nearest` area round the
// anchor nearest the body (MechanicNearestAnchor over the instance's scanned anchors; none within reach: no area, as
// the move does nothing then), every other area as the cast gives it (MechanicLeaveArea). Stop casts asks this per
// body, so a bot in one black hole is judged by its own hole.
std::optional<MechanicShape> MechanicLeaveAreaFor(MechanicRule const& rule, MechanicCast cast, HazardPoint casterNow,
    std::vector<MechanicAnchor> const& anchors, HazardPoint body);

// What decides whether to stop a bound member's cast.
struct StopCastFacts
{
    bool on = false;               // Leeroy.Mechanics.StopCasts, with the responder on
    MechanicKind kind = MechanicKind::AvoidGround;
    bool inside = false;           // it stands in the area to leave
    bool casting = false;          // a cast being prepared, or a channel that holds it still
    bool live = false;             // the area exists now (MechanicAreaLive)
    bool canMove = false;          // not rooted, charmed, cycloned or otherwise held (playerbots' CanMove)
    bool exitFound = false;        // the mechanic move's own search found a reachable spot out
    std::uint32_t remainingMs = 0; // what is left of the cast or channel
    std::uint32_t walkMs = 0;      // the walk to that spot at the bot's run speed
};
// Stop it only for an area to leave (avoid_ground) that is live, a bot inside that can move and has a spot to go to,
// and a cast that would still be running when the bot could have walked out: one that ends sooner is finished.
bool MechanicStopsCast(StopCastFacts const& facts);
}

#endif
