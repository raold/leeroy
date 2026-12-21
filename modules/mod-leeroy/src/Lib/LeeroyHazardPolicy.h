// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#ifndef MOD_LEEROY_HAZARD_POLICY_H
#define MOD_LEEROY_HAZARD_POLICY_H

#include <array>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <map>
#include <optional>
#include <string_view>
#include <vector>

namespace Leeroy::Guild
{
// Ground hazards the owner's group keeps out of: the three kinds stock playerbots' avoid aoe knows (a hostile
// area aura's dynamic object, a damaging trap, an unselectable trigger npc with a periodic damage aura), each up
// to Playerbots.MaxAoeAvoidRadius, plus the measured larger ones a player steps out of (LargeHazardRule) and the
// measured adds whose own aura burns round them (HeldAuraHazard), which a tank holds in their fire, and the measured
// npcs that go off when a player comes near (ProximityHazardRule), which nobody holds.

// No hazard counts above this: a bigger one covers the room, and nobody steps out of it.
inline constexpr float kHazardLargeCapYards = 35.0f;
// A hazard more than this far above or below a spot lies on another floor.
inline constexpr float kHazardHeightYards = 8.0f;
// A follow spot, an exit or a detour keeps this clear of a hazard's edge, beyond the bot's own reach.
inline constexpr float kHazardMarginYards = 1.5f;
// The farthest a follow spot or an exit moves: out of the middle of the largest hazard.
inline constexpr float kHazardMaxShiftYards = 40.0f;
inline constexpr float kHazardRingStepYards = 2.0f;
inline constexpr int kHazardRingDirections = 16;
// An exit from which the follow spot is in plain view beats a nearer one unless that saves more than this.
inline constexpr float kHazardSideSlackYards = 4.0f;
// A detour waypoint sits this far beyond the clearance, at most this far round the hazard per step.
inline constexpr float kHazardDetourOutsetYards = 1.0f;
inline constexpr float kHazardDetourMaxDegrees = 90.0f;
inline constexpr float kHazardDetourStepDegrees = 5.0f;
// A waypoint nearer the bot than this is no progress (follow would not even start): skip it.
inline constexpr float kHazardDetourMinStepYards = 2.5f;
// How far a detour waypoint must lie, and how near the bot gets before the next: beyond the distance at which
// follow stops walking, which playerbots measures from the bot's edge (its reach) past FollowDistance.
float HazardDetourStep(float followDistance, float reach);
// Stepped out of the same hazard this many times within the window: another mover wants the bot through it.
inline constexpr std::uint32_t kHazardExitsPerWindow = 3;
inline constexpr std::uint64_t kHazardExitWindowMs = 20000;
inline constexpr std::uint64_t kHazardYieldMs = 20000;

enum class LargeHazardRadius : std::uint8_t
{
    Spell,       // the damage effect's radius
    CasterReach, // the trigger npc's combat reach, which its script grows and hits within
};

// The allow-list of larger escapable hazards by damage spell id (a trigger npc's triggered spell), with where
// their radius comes from; nullopt for every other spell.
std::optional<LargeHazardRadius> LargeHazardRule(std::uint32_t spellId);

// The ids a hazard is known by: the damage spell itself, its first (10-man or normal) difficulty version, and
// for a trigger npc the spell the first difficulty version of its aura triggers; 0 where there is none. The
// allow-list matches any of them, so 25-man and heroic versions follow their 10-man entry.
using HazardSpellIds = std::array<std::uint32_t, 3>;
std::optional<LargeHazardRadius> LargeHazardRule(HazardSpellIds const& ids);

// The radius a hazard is kept out of; 0 when it is not avoided: on the stock whitelist, no radius, or a radius
// above the stock cap that is not an allow-listed hazard within kHazardLargeCapYards.
float HazardAvoidRadius(HazardSpellIds const& ids, float spellRadius, float casterReach, float stockCap,
    bool whitelisted);
// A trigger npc's zone: as stock, its own reach counts on top of the spell's radius, unless that radius is the
// reach already (CasterReach).
float HazardTriggerZoneRadius(HazardSpellIds const& ids, float spellRadius, float unitReach, float stockCap,
    bool whitelisted);

// Adds whose own periodic aura burns everyone near them (a selectable, attackable unit, so stock's trigger npc case
// never sees it): the allow-list by damage spell id, matched as LargeHazardRule matches. A tank holds such an add
// and stands in its fire; everyone else keeps out (HazardZone::held).
bool HeldAuraHazard(HazardSpellIds const& ids);
// An allow-listed add's zone: the damage spell's radius (up to kHazardLargeCapYards) plus the add's own reach; 0 for
// any other spell, one on the stock whitelist, or no radius.
float HazardHeldAuraRadius(HazardSpellIds const& ids, float spellRadius, float unitReach, bool whitelisted);

// Npcs that go off when a player comes near (a slime that explodes, a mine, a cloud that wakes an add, a trap):
// the allow-list by creature entry. Nobody holds one, so tanks keep out too, and the moving ones are scanned where
// they are each pass.
struct ProximityHazardRule
{
    std::uint32_t entry = 0;
    float trigger = 0;       // how near sets it off, centre to centre
    bool edges = false;      // its check counts its own reach on top (SelectNearbyTarget), not centre to centre
    std::uint32_t blast = 0; // the spell it then casts, whose radius counts when larger; 0: the trigger alone
    bool walks = false;      // it walks a path and stands at its end until it despawns (HazardHaltedZone)
    std::uint32_t burst = 0; // the spell it casts when set off, where its zone leaves that out (`blast` 0): a body
                             // that cannot move for a while (a rez cast) keeps out of its radius too
};
std::optional<ProximityHazardRule> ProximityHazardFor(std::uint32_t entry);
// Its zone: the trigger distance (plus its own reach for an `edges` check), or the blast's radius when larger, up
// to kHazardLargeCapYards; 0 for a rule with nothing to measure.
float HazardProximityRadius(ProximityHazardRule const& rule, float blastRadius, float unitReach);
// What a body that cannot move keeps out of round such an npc, beyond its own reach (HazardBlastComes): whoever sets
// the npc off near it catches it, so the radius of the spell it casts when set off (`burstRadius`, its `burst`'s),
// and never less than its zone plus kHazardMarginYards, as the step aside keeps; 0 when neither has a radius.
float HazardBurstRadius(ProximityHazardRule const& rule, float burstRadius, float blastRadius, float unitReach);

struct HazardPoint
{
    float x = 0, y = 0, z = 0;
};

struct HazardZone
{
    float x = 0, y = 0, z = 0, radius = 0;
    std::uint64_t id = 0;    // the object's guid, so a zone is known again from pass to pass
    std::uint32_t phase = 0; // the object's phase mask: a body in no shared phase never meets it (0: every phase)
    bool held = false;       // an add's own aura (HeldAuraHazard): tanks hold the add in it
    bool moving = false;     // it walks, and is led along its path (HazardLeadZone)
    // moving: where it is, its own radius before the lead, its velocity (yards a second) and how long it keeps it
    float px = 0, py = 0, core = 0, vx = 0, vy = 0, until = 0;
    bool operator==(HazardZone const&) const = default;
};

// A moving hazard is kept out of where it will be this soon as well as where it is: the zone becomes the circle
// round both (its centre half that way ahead, its radius half that much larger), toward `next`, the point its
// path makes for, at `speed` yards a second, never past that point. Unchanged when it stands still.
inline constexpr float kHazardLeadSeconds = 1.0f;
HazardZone HazardLeadZone(HazardZone zone, std::optional<HazardPoint> next, float speed);
// A mover that walked to its path's end and stands there (a slime at its lane's end, until it despawns) is still
// judged as one: never yielded to another mover, no spot near it one to wait on, and waited for rather than given up
// on as a pocket. Its velocity is nought, its own radius unchanged.
HazardZone HazardHaltedZone(HazardZone zone);
// A walk meets a moving npc as both move: the bot at kHazardWalkSpeed from start to end, then standing
// kHazardStandAfter at the end (until its next leg), the npc on its way from a pass up to kHazardScanAge old. The
// walk crosses its zone when the two come within the npc's own radius plus the bot's reach at any moment; passing
// behind it is clear, stepping into its way is not.
inline constexpr float kHazardWalkSpeed = 7.0f;
// A bot waiting for the way to clear must be able to stand where it waits this long: no moving npc comes within
// its own radius plus the bot's reach plus kHazardMarginYards (HazardStandClear). Else it steps aside, at most
// kHazardAsideYards, to the nearest spot where it may.
inline constexpr float kHazardStandSeconds = 2.0f;
inline constexpr float kHazardAsideYards = 10.0f;
inline constexpr float kHazardStandAfter = 1.0f;
inline constexpr float kHazardScanAge = 0.5f;

// Whether a zone concerns a body in these phases: a zone in another phase never does (Halion's two realms), nor an
// add's own aura a tank (it holds the add there).
bool HazardApplies(HazardZone const& zone, std::uint32_t phaseMask, bool tank);
// The zones that concern one body, in order.
std::vector<HazardZone> HazardZonesFor(std::vector<HazardZone> const& zones, std::uint32_t phaseMask, bool tank);
// What an answer worked out from one body's share of the zones is memoised against: the snapshot's zones version
// with the phases and the tank reading that chose the share, so a body that changes realm or role asks again.
std::uint64_t HazardSelectionKey(std::uint64_t zonesVersion, std::uint32_t phaseMask, bool tank);

// Within the zone's radius plus the bot's reach, on the zone's floor.
bool InHazard(HazardPoint p, HazardZone const& zone, float reach);
std::optional<std::size_t> HazardAt(HazardPoint p, std::vector<HazardZone> const& zones, float reach);
// kHazardMarginYards clear of every zone's edge (beyond the reach).
bool HazardClear(HazardPoint p, std::vector<HazardZone> const& zones, float reach);
// HazardClear, and no moving npc comes that near within kHazardStandSeconds: a spot to wait on.
bool HazardStandClear(HazardPoint p, std::vector<HazardZone> const& zones, float reach);
// The straight walk from a to b enters no zone (no point within radius plus reach).
bool HazardSegmentClear(HazardPoint a, HazardPoint b, std::vector<HazardZone> const& zones, float reach);

// Spots near p that are HazardClear, nearest p first and, between equals, nearest `toward`; at most `limit`,
// none farther than kHazardMaxShiftYards. Empty when p is already clear or nothing near is.
std::vector<HazardPoint> HazardSafeSpots(HazardPoint p, HazardPoint toward, std::vector<HazardZone> const& zones,
    float reach, std::size_t limit);

// Exits for a bot standing in a zone. With a follow goal, an exit from which the goal is in plain view (on his
// side) beats a nearer one unless the nearer saves more than kHazardSideSlackYards; ties go toward `toward`.
std::vector<HazardPoint> HazardExitSpots(HazardPoint at, std::optional<HazardPoint> goal, HazardPoint toward,
    std::vector<HazardZone> const& zones, float reach, std::size_t limit);

// Where to walk first when the straight line from a bot outside every zone to its clear goal crosses one: a
// waypoint round the first zone in the way, the shorter way round first, then the other way. Each is outside
// every zone, reached by a clear straight line, at least `minStep` from the bot (no stalling on its own spot)
// and as far round as kHazardDetourMaxDegrees allows. Empty when the line is clear, the bot stands in a zone
// (stepping out comes first), or neither way round makes progress: then it walks straight, as stock.
std::vector<HazardPoint> HazardDetour(HazardPoint from, HazardPoint goal, std::vector<HazardZone> const& zones,
    float reach, float minStep = kHazardDetourMinStepYards);

// Detours toward one follow goal (it counts as the same until it moves kHazardDetourGoalMoveYards). A new
// waypoint that does not bring the bot kHazardDetourGainYards nearer the goal than its best is an idle leg; past
// kHazardDetourIdleLegs it gives up and walks straight, as stock (a pocket between hazards has no way round, and
// greedy steps would circle in it).
inline constexpr float kHazardDetourGoalMoveYards = 3.0f;
inline constexpr float kHazardDetourGainYards = 1.0f;
inline constexpr std::uint32_t kHazardDetourIdleLegs = 6;
struct HazardDetourTrack
{
    HazardPoint goal;
    float best = 0;
    std::uint32_t idleLegs = 0;
    bool started = false;
    bool givenUp = false;
};
// Called before taking a new waypoint; false once detours toward this goal stopped making progress.
bool HazardDetourAllowed(HazardDetourTrack& track, HazardPoint at, HazardPoint goal);

// Follow commits a bot to the leg it sets out on (playerbots plans again only once that leg's walk time, up to
// MaxWaitForMove, has passed), so near a moving hazard a long leg is walked blind into a slime's path. While a
// moving zone lies within kHazardMovingNearYards of the bot, follow walks legs of at most kHazardMovingLegYards
// (about half a second at run speed) and so plans again from each fresh pass, and where a moving npc shuts the
// way it waits for it to pass, where it may stand (HazardStandClear) or a step aside.
inline constexpr float kHazardMovingNearYards = 20.0f;
inline constexpr float kHazardMovingLegYards = 4.0f;
// The first zone across the straight walk from `from` to `goal` moves: it passes, so no pocket is given up on
// (HazardDetourAllowed is for zones that stay) and with no way round the bot waits.
bool HazardFirstCrossingMoves(HazardPoint from, HazardPoint goal, std::vector<HazardZone> const& zones, float reach);
// Where follow walks next near moving zones: a leg toward `waypoint` (a detour) or else `goal`, cut to
// kHazardMovingLegYards but never shorter than `minLeg` (HazardDetourStep: a nearer spot would stop follow), when
// the walk is clear; else the bot's own spot to wait, if HazardStandClear, or the nearest such spot to step aside
// to. nullopt when no moving zone is near, when the bot stands in a zone (the exit's job), when a zone that stays
// shuts the way (follow as before), or when no spot to wait on is in reach. With a reachability filter, candidates
// must pass it. A hold is for a moving npc, never for the navmesh: where only the filter refused a spot the walk
// reaches clear and the bot may stand where it is, nullopt (follow walks the core's own path, guarded each tick by
// the exit, HazardMovingThreat along the path under way); with `yieldRefused` false (in combat, where follow's long
// path would keep the exit's escape waiting up to 5 s) it holds its spot instead. A bot in a moving npc's way with no
// reachable step aside holds its spot instead of an unchecked follow goal. `reason`, when given, says why it held or
// gave the walk back (HazardLegReason).
// Why HazardMovingLeg answered the bot's own spot (a hold) or nullopt for the navmesh: Shut, a moving npc shuts the
// straight walk before any spot to stand on (a hold); Refused, only the reachability filter refused a spot the walk
// reaches clear (nullopt, or a hold with `yieldRefused` false); RefusedShut, as Refused, and a moving npc shuts the
// straight walk farther on (a mixed yield: only the exit's guard carries the core's path past it); Threat, a moving
// npc comes onto the bot's spot and no reachable step aside was found (a hold: the exit's guard moves it). None:
// anything else.
enum class HazardLegReason : std::uint8_t
{
    None,
    Shut,
    Refused,
    RefusedShut,
    Threat,
};
std::optional<HazardPoint> HazardMovingLeg(HazardPoint at, HazardPoint goal, std::optional<HazardPoint> waypoint,
    std::vector<HazardZone> const& zones, float reach, float minLeg,
    std::function<bool(HazardPoint const&)> const& reachable = {}, HazardLegReason* reason = nullptr,
    bool yieldRefused = true);
// How long a member has held its own spot (a HazardMovingLeg hold), for the routes line: held answers are one hold
// while they come no more than kHazardHoldGapMs apart (follow asks a few times a second; a member its AI kept busy
// longer starts a fresh one). The caller drops the clock on an answer that does not hold.
inline constexpr std::uint64_t kHazardHoldGapMs = 2000;
struct HazardHoldClock
{
    bool started = false;
    std::uint64_t startMs = 0, lastMs = 0;
};
// A held answer at `now`: how long the member has held so far.
std::uint64_t HazardHoldFor(HazardHoldClock& clock, std::uint64_t now);
// The straight rays from one spot that the navmesh cut short (the core's raycast path came back
// PATHFIND_INCOMPLETE: it met a wall or a ledge before the point). Every farther point along such a ray meets the
// same boundary, so it is refused without a path check of its own and the per-answer budget reaches the step-aside
// spots (2026-12-19: from a bot against a ledge, all six checks went to one ray toward him).
struct HazardCutRay
{
    float ux = 0, uy = 0, yards = 0; // its direction from the spot, and how far out the refused point lay
};
// The path check from `from` to `to` came back cut short (nothing for a `to` on `from` itself).
void HazardNoteCutRay(std::vector<HazardCutRay>& cut, HazardPoint from, HazardPoint to);
// `to` lies on a ray from `from` that was cut short, at least as far out as the point refused on it.
bool HazardOnCutRay(std::vector<HazardCutRay> const& cut, HazardPoint from, HazardPoint to);

// The exit also guards a bot from moving npcs whoever moves it: in a dungeon-clear run follow never asks the follow
// spot (dungeon-clear holds, rests, rezzes and glides his group itself), and a bot parked in a slime's lane met each
// slime there. A moving npc will come onto the bot's spot (HazardStandClear's test: its own radius plus the bot's
// reach plus kHazardMarginYards within kHazardStandSeconds), and the walk the bot is on (another mover's, along
// `path`) does not reach a spot to wait on, within kHazardMovingNearYards of path, before it meets anything. `path` is
// the rest of the walk under way, point by point (the end of the segment under way first), never the straight line
// to its final end: the core's path bends (round a ledge, say), and that line can leave clear while the bot walks on
// into a slime; nor only the segment under way: the core lays a point every 4 yards or so, and a walk across a lane
// runs on past it to its spot to wait on. Each piece is judged with the npcs where they will be when the bot starts
// it, at kHazardWalkSpeed. Empty when the bot is not walking.
bool HazardMovingThreat(HazardPoint at, std::vector<HazardPoint> const& path, std::vector<HazardZone> const& zones,
    float reach);
// A spot to leave such a threat, or a moving npc's zone, for: one to wait on (HazardStandClear) that no moving npc
// comes near (its radius, the reach and kHazardMarginYards) for the rest of its walk, so the bot leaves the lane and
// not just the next two seconds of it; walked to without crossing a zone that stays and the bot is not in already,
// and never nearer a moving npc than its radius plus the bot's reach, or than it is now when it is that near
// already, nor within its radius, as both move. With `kept` (an escape under way, so a fresh pass does not plan the
// bot onto another spot mid-walk; or none found that way): the walk need only keep out of the npc's radius, or
// never come nearer than it is now.
bool HazardEscapeClear(HazardPoint at, HazardPoint spot, std::vector<HazardZone> const& zones, float reach,
    bool kept = false);
// The step-aside search (HazardMovingLeg's): such spots in rings round the bot out to kHazardAsideYards, nearest
// ring first and in it nearest `toward`; at most `limit`. `kept`: none passed the strict test and these pass the
// `kept` one (a bot already that near a slime), which a caller re-checking a landed spot must use too. With
// `keptTier`, the `kept` ones straight away (walls clipped every strict one).
struct HazardEscapes
{
    std::vector<HazardPoint> spots;
    bool kept = false;
};
HazardEscapes HazardEscapeSpots(HazardPoint at, HazardPoint toward, std::vector<HazardZone> const& zones, float reach,
    std::size_t limit, bool keptTier = false);

// A bot cannot move while it casts (playerbots waits a cast out before any action), so the guard cannot reach it.
// A moving npc comes within its radius, the reach and kHazardMarginYards of p within `seconds`: a cast that ends
// later than the npc's arrival less kHazardEscapeAfterCast (the escape it then needs) is not begun there, and one in
// progress is interrupted.
inline constexpr float kHazardEscapeAfterCast = 1.0f;
bool HazardMovingComes(HazardPoint p, std::vector<HazardZone> const& zones, float reach, float seconds);
// An npc on the proximity list that walks, as a scan sees it at the moment of asking (not a pass's snapshot, up to
// half a second old, which misses one that spawned since): where it is, its velocity and how long it keeps it (then
// it stands there: a slime at its lane's end), and what it catches when set off (HazardBurstRadius).
struct HazardBlaster
{
    HazardPoint at;
    float vx = 0, vy = 0, until = 0;
    float burst = 0;
    bool lane = false; // it walks a lane: straight to a known end, where it stands (its rule `walks`: Living Poison)
};
// A rez is not begun where such an npc comes within its burst plus the caster's reach of the caster, on its floor,
// within `seconds` (the cast and kHazardEscapeAfterCast): the caster stands still all that time, and anyone setting
// the npc off near it catches it, so the trigger distance the step aside keeps (HazardMovingComes) is not enough.
bool HazardBlastComes(HazardPoint at, std::vector<HazardBlaster> const& npcs, float reach, float seconds);
// Where such a body should stand is judged on the lanes those npcs walk, not on where they are now: each lane walker
// the scan sees (`lane`; one that circles, as Yogg-Saron's Ominous Clouds, marks none: its path curves away from any
// line, and the blast check alone judges it) marks its lane, the line through where it is and where it walks to,
// carried kHazardLaneBackYards back toward where it came from (the next one spawns there: a Living Poison lane's head
// is at most 38 yards from its end), as wide as its burst plus the body's reach. One standing still marks a circle
// round itself. A spot out of every band stays clear of every npc on those lanes, the ones that spawn after the scan
// too.
inline constexpr float kHazardLaneBackYards = 40.0f;
struct HazardLaneBand
{
    HazardPoint from, to;
    float radius = 0;
};
std::vector<HazardLaneBand> HazardLaneBands(std::vector<HazardBlaster> const& npcs, float reach);
// Out of every band on its floor.
bool HazardOutOfBands(HazardPoint spot, std::vector<HazardLaneBand> const& bands);
// Whether group rez refuses to begin a rez where the caster stands (`at`), on one scan's walkers: a blast comes within
// the cast and the escape (HazardBlastComes, every walker there now), or it stands in a lane walker's band (a slime
// that spawns after the scan, on a stretch of its lane now empty behind the caster, would pass it within its blast).
// Every cast spot (HazardRezSpots) is out of the bands, so a rezzer refused for a band always has somewhere to go.
bool HazardRezStartRefused(HazardPoint at, std::vector<HazardBlaster> const& npcs, float reach, float seconds);
// What one scan of such npcs holds for a spot, for group rez's and follow's scan lines (counts only): every npc it
// kept, those walking (a velocity and time left on it), the lane walkers among those, and the two halves of
// HazardRezStartRefused's answer there (`blast`: HazardBlastComes; `band`: in a lane walker's band).
struct HazardScanCounts
{
    std::uint32_t blasters = 0, walkers = 0, laneWalkers = 0;
    bool blast = false, band = false;
};
HazardScanCounts HazardCountScan(HazardPoint at, std::vector<HazardBlaster> const& npcs, float reach, float seconds);
// When follow's scan line (HazardJob.cpp, map 533) samples: at most one line every kHazardSampleLineMs, taken the first
// time a slime is around the member. `Log` when its snapshot holds a moving zone; otherwise `Scan`, a fresh blaster scan
// at most once every kHazardSampleScanMs, logged only if it finds one; `Wait` else. `lineMs`/`scanMs`: the last line's
// and the last scan's time, 0 for never.
inline constexpr std::uint64_t kHazardSampleLineMs = 60000, kHazardSampleScanMs = 2000;
enum class HazardSampleStep { Wait, Scan, Log };
HazardSampleStep HazardSampleNext(std::uint64_t now, std::uint64_t lineMs, std::uint64_t scanMs, std::uint32_t movingZones);
// Where a rezzer so refused walks to cast from instead of the body: spots on a kHazardRezGridYards grid round the
// body, within `range` of it (the rez spell's range less a margin) and out of every band, the nearest the rezzer in
// each of kHazardRezSectors sectors round the body (so the job's navmesh and sight checks try every side, not one
// wall's length of the same exit), those nearest the rezzer first (ties nearest the body); at most `limit`; none when
// there is no such spot. The job keeps the first the navmesh reaches that sees the body.
inline constexpr float kHazardRezGridYards = 0.5f;
inline constexpr int kHazardRezSectors = 8;
std::vector<HazardPoint> HazardRezSpots(HazardPoint rezzer, HazardPoint body, float range,
    std::vector<HazardLaneBand> const& bands, std::size_t limit);
// The spot a rezzer already walks to stays its cast spot while it is still within `range` of the body and out of
// every band on the fresh scan (the job adds the body's line of sight); only then is a new one searched for.
bool HazardRezSpotHolds(HazardPoint spot, HazardPoint body, float range, std::vector<HazardLaneBand> const& bands);
// Whether to interrupt a member's cast for a moving npc.
// - Preparing: a cast-time spell (playerbots waits it out before any action, so the exit cannot even ask): when a
//   moving npc reaches the spot before `castLeft` seconds plus kHazardEscapeAfterCast, unless the exit found no way
//   out from here (it would only loop; HazardExitStateForCast).
// - Channel: a channel holds the bot where it stands (Unit::IsMovementPreventedByCasting), its AI still turning: only
//   when the exit would move it now, a moving npc coming within the guard's kHazardStandSeconds and the exit having a
//   spot for it, so a long channel (a cooldown, or mana paid up front) is not cut seconds early.
// - MovableChannel: one with the action-allowed attribute moves as it channels: never.
enum class HazardCast : std::uint8_t
{
    Preparing,
    Channel,
    MovableChannel,
};
enum class HazardExitState : std::uint8_t
{
    Unknown, // the exit has not answered from here
    Moves,   // it has a spot for the bot from here
    None,    // it found no way out from here
};
bool HazardInterruptCast(HazardPoint at, std::vector<HazardZone> const& zones, float reach, HazardCast cast,
    float castLeft, HazardExitState exit);
// The exit's last answer for a bot, as a pass reads it between the bot's own updates (InterruptDoomedCasts,
// WakeHeldMembers): where it was asked, whether it had a spot, and when (steady clock, ms).
struct HazardExitAnswer
{
    HazardPoint asked;
    bool moved = false;
    std::uint64_t askedMs = 0;
};
// Moves or None when the answer was asked within half a yard of `at`, else Unknown. A None ("no way out") counts only
// for kHazardNoWayOutMs (the guard's kHazardStandSeconds) after it was asked: a held bot asks the exit nothing, so an
// older one would stand for its whole hold while later slimes, on other ways, may leave it one.
inline constexpr std::uint64_t kHazardNoWayOutMs = 2000;
HazardExitState HazardExitStateAt(std::optional<HazardExitAnswer> const& answer, HazardPoint at, std::uint64_t now);
// The same answer for a cast-time spell in progress (InterruptDoomedCasts' Preparing path). A casting bot asks the exit
// nothing until its cast ends, so a None that was fresh when the cast began (asked no more than kHazardNoWayOutMs
// before it, or since) stands for the whole cast: lapsing mid-cast, it would let each such cast be interrupted and
// begun again, every 2 s, for nothing. The cast began `castMs - castLeftMs` ago (its cast time less what is left;
// pushback puts the start that much later).
HazardExitState HazardExitStateForCast(std::optional<HazardExitAnswer> const& answer, HazardPoint at, std::uint64_t now,
    std::int32_t castMs, std::int32_t castLeftMs);
// A bot whose AI an action holds (playerbots' food cheat sits it down to eat and drink for up to 20 s, SetActionDuration;
// dungeon-clear's Smart Rest sits a whole party down) never asks the exit until the hold ends. Whether to wake it: the
// exit would move it now (HazardMovingThreat over every zone that concerns it, moving or not, as the exit reads them;
// `path` the walk it is on, if any), unless the exit found no way out from here (it would only sit down again).
bool HazardWakeHeld(HazardPoint at, std::vector<HazardPoint> const& path, std::vector<HazardZone> const& zones,
    float reach, HazardExitState exit);
// What held a member's AI when a pass ended that hold (the wake, or a cast interrupt), read before the reset. Between
// two of its updates a free bot's AI waits too (playerbots' react delay, 0.1 s plus a stagger of up to 0.2 s per bot),
// so the wake ends a hold on nearly every threatened member; bringing that forward is harmless, but only a real hold
// the pass ended counts (wake_members=):
// - seated, unless its master sits too: playerbots sits a bot beside a seated master each update, with no hold;
// - casting a spell with a cast time, only when the pass also requested its interrupt: a woken caster's next update
//   just waits the cast out, so ending its hold frees it only with the interrupt (a channel never holds the AI);
// - or held at least playerbots' MaxWaitForMove (5 s; PlayerbotAIBase::IsActive false), the only hold length it shows.
struct HazardWakeFacts
{
    bool seated = false;       // sitting: the food cheat's sit or a real meal
    bool masterSeated = false; // its master sits
    std::int32_t castMs = 0;   // the cast time of a spell it is casting (0: none, or an instant waiting on its update)
    bool interrupted = false;  // this pass requested that cast's interrupt (InterruptDoomedCasts)
    bool longHold = false;     // held at least MaxWaitForMove
};
bool HazardWakeCounts(HazardWakeFacts const& facts);

// One bot's recent exits, counted per hazard, so an exit never loops with another mover (follow, dungeon-clear's
// route) that walks it back into the same hazards, overlapping ones included.
struct HazardExitCount
{
    std::uint32_t exits = 0;
    std::uint64_t since = 0;
    std::uint64_t yieldUntil = 0;
};
struct HazardExitGuard
{
    std::map<std::uint64_t, HazardExitCount> zones;
    std::vector<std::uint64_t> standing; // the zones the bot stood in at its last answer (none once it stood clear)
};
// Every zone the bot stands in is yielded: its own movers take it through.
bool HazardExitYielded(HazardExitGuard const& guard, std::vector<std::uint64_t> const& zones, std::uint64_t now);
enum class HazardEntry : std::uint8_t
{
    Exit,        // step out
    Yielded,     // every zone it stands in is yielded already
    YieldStarts, // this entry was the kHazardExitsPerWindow-th into the last zone not yet yielded
};
// Notes a fresh entry into the zones the bot stands in, each counted on its own; a zone's
// kHazardExitsPerWindow-th entry in the window yields it for kHazardYieldMs.
HazardEntry NoteHazardEntry(HazardExitGuard& guard, std::vector<std::uint64_t> const& zones, std::uint64_t now);
// The exit's answer for a bot standing in `inside` now (the caller clears guard.standing once it stands in none):
// an entry counts for each zone it did not stand in at its last answer, so an exit planned again inside the same
// zones counts nothing, and a bot walked from one overlapping zone into the other counts each. A zone that moves
// walked onto the bot (no mover walked the bot back into it): never counted, never yielded, and Exit whenever the
// bot stands in one. Otherwise Yielded / YieldStarts once every zone it stands in is yielded, as NoteHazardEntry.
HazardEntry NoteHazardZoneEntry(HazardExitGuard& guard, std::vector<HazardZone> const& inside, std::uint64_t now);
// What the exit does with that answer. A moving npc coming onto the bot's spot (`movingThreat`, HazardMovingThreat)
// before the bot stands in its zone is no entry into a yielded zone: the yield is to another mover that walks the bot
// back into the zones that stay, not to the npc. So with a threat, a Yielded or YieldStarts answer still plans the
// escape from the npc, though not an exit from the yielded zones; their entries were counted all the same, and the
// yield holds for the answers after. Otherwise Exit steps out (escaping first), and Yielded or YieldStarts yields.
enum class HazardExitPlan : std::uint8_t
{
    Exit,       // step out of what it stands in, escaping a moving npc first
    EscapeOnly, // yielded, but a moving npc comes: escape from it only
    Yield,      // yielded: leave the bot to its movers
};
HazardExitPlan HazardExitPlanFor(HazardEntry entry, bool movingThreat);

// A body the tick looks at: one of the owner's group, one of the running offline raid's fighters, or one whose
// non-combat avoid aoe it added.
struct HazardMemberFacts
{
    bool enabled = false;        // Leeroy.Hazards.Enable and the module on
    bool cast = false;           // a cast member, never the owner
    bool bot = false;            // a playerbot, not a self-bot
    bool ownerGroup = false;     // in the owner's group (no battleground or battlefield group)
    bool ownerMaster = false;    // the owner is its master
    bool fenced = false;         // a Realm lease, offline raid, training or pending bot command holds it
    bool offlineFighter = false; // one of the running offline raid's fighters (its group, inside its instance)
    bool driverMaster = false;   // that raid's driver is its master
};

// What the tick knows of the strategy on that body.
struct HazardHold
{
    bool journaled = false; // the tick added non-combat avoid aoe to this body
    bool present = false;   // non-combat avoid aoe is there now
    bool sameLife = true;   // the journaled body, AI and session are the ones online
};

enum class HazardStep : std::uint8_t
{
    None,   // leave it as it is
    Add,    // add non-combat avoid aoe and journal it
    Remove, // remove the one the tick added and forget it
    Forget, // a reset or a new life dropped it already: forget it
};

// His group's path: the tick may add (and later remove) its non-combat avoid aoe.
bool HazardEligible(HazardMemberFacts const& facts);
// Its follow spots and exits use the zones: eligible and not fenced, or an offline raid's fighter under its driver
// (whose strategies stay its job's: the offline job adds non-combat avoid aoe itself, and its teardown resets it).
bool HazardAware(HazardMemberFacts const& facts);
// Map threads: a bot whose master is one the last pass served (the owner, or the running offline raid's driver; 0 is
// none) may be aware, so ask the snapshot; every other bot is turned away at once.
bool HazardAwareMaster(std::uint32_t master, std::uint32_t owner, std::uint32_t driver);
// A fenced body is left to its owner; a strategy the tick did not add is never removed.
HazardStep DecideHazardStrategy(HazardMemberFacts const& facts, HazardHold const& hold);
// Why an addition was removed, for the log: off, not_cast, not_bot, not_in_group or master.
std::string_view HazardOffReason(HazardMemberFacts const& facts);
}
#endif
