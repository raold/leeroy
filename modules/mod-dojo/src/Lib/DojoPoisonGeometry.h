// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#pragma once

// Pure rules of the Living Poison hall gate (DojoPoison.cpp): which creatures the setup may kill, and whether a slime
// walking to its end point reaches a spot while a cast is under way. No game types, so the dojo tests pin them.

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <span>
#include <string>

namespace Dojo::Poison
{
// The corridor of the Construct Quarter between the hall's north wall and the south end the party starts from: the
// trash a live clear has fought through when it reaches the lanes. Patchwerk's room (south of y -3258), Grobbulus
// (3227,-3378) and Gluth (3293,-3142) lie outside it, and no boss is ever inside the rule.
inline constexpr float CorridorMinX = 3085.f, CorridorMaxX = 3225.f;
inline constexpr float CorridorMinY = -3330.f, CorridorMaxY = -3080.f;
inline constexpr std::uint32_t Patchwerk = 16028, Grobbulus = 15931, Gluth = 15932, LivingPoison = 16027;

inline bool InCorridor(float x, float y)
{
    return x >= CorridorMinX && x <= CorridorMaxX && y >= CorridorMinY && y <= CorridorMaxY;
}

// Trash wherever it stands (the lead route's clear, InLeadBand): never a boss, and never a slime, which the cases are
// about. `dungeonBoss` is the core's own flag; the entries are named as well so that a creature template that lacks it
// can never be killed as trash.
inline bool KillableOnRoute(std::uint32_t entry, bool dungeonBoss)
{
    if (dungeonBoss || entry == Patchwerk || entry == Grobbulus || entry == Gluth || entry == LivingPoison)
        return false;
    return true;
}

// The corridor's trash: the route's rule, within the corridor's bounds.
inline bool KillableAsTrash(std::uint32_t entry, bool dungeonBoss, float x, float y)
{
    return KillableOnRoute(entry, dungeonBoss) && InCorridor(x, y);
}

struct SlimeThreat
{
    bool reaches = false;
    float yards = 1000.f;           // the closest the slime's remaining walk comes to the spot
    std::uint32_t arrivalMs = 0;    // when it is there, at its walking speed
};

// The crossing case's completion window: every member must reach the lanes' end no later than this after the leader
// does (a 20 s food-cheat drink, the walk and a margin). `crossedAtMs` < 0: it never did. poison.py mirrors it.
inline constexpr std::uint32_t CrossWindowMs = 45000;
inline bool FinishedInWindow(std::int32_t crossedAtMs, std::uint32_t leaderMs, std::uint32_t windowMs = CrossWindowMs)
{
    return crossedAtMs >= 0 && std::uint64_t(std::uint32_t(crossedAtMs)) <= std::uint64_t(leaderMs) + windowMs;
}

// A slime at (sx,sy) walking straight to (dx,dy) at `speed` yards a second, against a spot (px,py) a cast of
// `castMs` is aimed at or standing on. It threatens the spot when its remaining walk passes within `blast` yards of
// it before the cast ends (plus `graceMs`). A slime that is not walking threatens only a spot within `blast`.
inline SlimeThreat Threat(float px, float py, float sx, float sy, float dx, float dy, float speed,
    std::uint32_t castMs, float blast, std::uint32_t graceMs)
{
    SlimeThreat out;
    float const vx = dx - sx, vy = dy - sy;
    float const length = std::hypot(vx, vy);
    float along = 0.f;
    if (length > 0.01f)
    {
        along = ((px - sx) * vx + (py - sy) * vy) / length;  // yards along the walk of the closest point
        along = std::clamp(along, 0.f, length);
    }
    float const cx = length > 0.01f ? sx + vx / length * along : sx;
    float const cy = length > 0.01f ? sy + vy / length * along : sy;
    out.yards = std::hypot(px - cx, py - cy);
    out.arrivalMs = speed > 0.f ? std::uint32_t(along / speed * 1000.f) : 0u;
    out.reaches = out.yards <= blast && out.arrivalMs <= castMs + graceMs;
    return out;
}

// The `clouds` case (DojoPoison.cpp): Grobbulus's poison cloud (npc 16363, the real one with its own script) is set
// under every member of a party fighting a training dummy, round after round. The cloud starts its poison aura
// (28158, Poison 28241 on everything within its growing reach) a second after it appears, and nothing but the
// member's own movement ends the exposure: a static ground zone with no landing deadline, the hazard exit's urgent
// path. Pure accounting of one exposure (one cloud under one member), one world tick at a time.
inline constexpr std::uint32_t Cloud = 16363, CloudAura = 28158, CloudPoison = 28241, TrainingDummy = 31146;
struct CloudExposure
{
    bool started = false;        // the cloud's poison was seen on
    bool startedInside = false;  // and the member stood inside it then: the exposure the case is for
    bool left = false;           // the member was outside its reach with the poison on, at least once
    bool inside = false;         // inside at the last tick (for entries)
    bool ended = false;          // closed (CloudClose)
    bool movingAtStart = false;  // the member was already moving out when the poison began (no reaction to time)
    bool moved = false;          // it has moved out since the poison began (MovesOut)
    std::uint32_t insideMs = 0;  // time inside the reach while the poison was on, re-entries included
    std::uint32_t leaveMs = 0;   // from the poison's start to the first moment outside it (the exit)
    std::uint32_t moveMs = 0;    // from the poison's start to its first move out (the reaction, as his dodge is timed)
    std::uint32_t entries = 0;   // walks back in after the poison began (an outside tick, then an inside one)
};
// One tick of `diffMs`: `poisonOn` the cloud carries its aura, `inside` the member stands within its reach (alive),
// `moved` it moves out of the cloud now (MovesOut), `moving` it is moving out now (MovingOut, read on the poison's
// first tick only). True on the tick it first leaves.
inline bool CloudSample(CloudExposure& e, bool poisonOn, bool inside, bool moved, bool moving, std::uint32_t diffMs)
{
    if (e.ended || !poisonOn)
        return false;
    bool first = false;
    if (!e.started)
    {
        e.started = true;
        e.startedInside = inside;
        e.inside = inside;
        e.movingAtStart = moving;
        first = true;
    }
    if (!e.moved)
    {
        if (moved)
            e.moved = true;
        else
            e.moveMs += diffMs;
    }
    if (first && !inside)
    {
        e.left = true; // it was already out when the poison began: no answer (Clear)
        return true;
    }
    if (inside)
    {
        if (!first && !e.inside)
            ++e.entries;
        e.inside = true;
        e.insideMs += diffMs;
        if (!e.left)
            e.leaveMs += diffMs;
        return false;
    }
    e.inside = false;
    if (e.left)
        return false;
    e.left = true;
    return true;
}
// Why an exposure closes: its cloud expired (CloudLifeMs) or the case ended, the cloud went early (raid AoE can kill
// it: it is selectable to spells), or its member died.
enum class CloudClose : std::uint8_t
{
    Expired,
    CloudGone,
    MemberDied,
};
// How an exposure ends, for its member's counts. Of those begun inside: Answered, it stepped out while the poison was
// on (an answer, its leaveMs); Stayed, it never did and the cloud expired (the case's failure); Lost, the cloud went
// early with the member inside (no verdict either way); Died, the member died inside. Clear: the member was already
// out when the poison began (no answer to give). Unstarted: the poison never began.
enum class CloudOutcome : std::uint8_t
{
    Answered,
    Stayed,
    Lost,
    Died,
    Clear,
    Unstarted,
};
// A member moves out of a cloud once it stands this much farther from the cloud's centre than when the poison began.
inline constexpr float MoveYards = 0.5f;
// The reaction the urgent delay holds is the move out of the cloud, so only a movement directed out counts: a movement
// spline begun since the poison began (`newSpline`) whose destination lies outside the cloud's current reach
// (`destDist` > `reach`, both from the cloud's centre), or a displacement that leaves the member more than MoveYards
// farther from the centre (`nowDist`) than it stood when the poison began (`startDist`). A melee chase or a caster's
// step that stays inside, or closes in, is not one.
inline bool MovesOut(float startDist, float nowDist, bool newSpline, float destDist, float reach)
{
    return (newSpline && destDist > reach) || nowDist - startDist > MoveYards;
}
// Already moving out when the poison began: an unfinished spline whose destination lies outside the reach.
inline bool MovingOut(bool splineActive, float destDist, float reach)
{
    return splineActive && destDist > reach;
}
// How an exposure's reaction counts, for one begun inside that did not close Lost: Moving, the member was already
// moving out when the poison began (no reaction to time); Moved, it moved out (its moveMs); Still, it never did.
enum class CloudMove : std::uint8_t
{
    Moving,
    Moved,
    Still,
};
inline CloudMove CloudMoveOf(CloudExposure const& e)
{
    if (e.movingAtStart)
        return CloudMove::Moving;
    return e.moved ? CloudMove::Moved : CloudMove::Still;
}
// The exposures the judge reads, time inside included: begun with the member inside, and not lost to a cloud gone
// early. (A Clear exposure's member may walk in later; that time is not one of them.)
inline bool CloudJudged(CloudExposure const& e, CloudOutcome outcome)
{
    return e.startedInside && outcome != CloudOutcome::Lost && outcome != CloudOutcome::Unstarted;
}
inline CloudOutcome CloudEnd(CloudExposure& e, CloudClose why)
{
    e.ended = true;
    if (!e.started)
        return CloudOutcome::Unstarted;
    if (!e.startedInside)
        return CloudOutcome::Clear;
    if (e.left)
        return CloudOutcome::Answered;
    if (why == CloudClose::MemberDied)
        return CloudOutcome::Died;
    return why == CloudClose::CloudGone ? CloudOutcome::Lost : CloudOutcome::Stayed;
}

// The `follow` case (DojoPoison.cpp): mod-leeroy's humanizer holds a follow start from rest (H2's normal class) only
// through playerbots' own follow under the owner, and never while a walking hazard is within the hazard job's scan, so
// the owner's party walks away from the lanes. The core's lane table (instance_naxxramas.cpp): each slime walks from
// its head on the hall's north wall to its end and is gone there.
struct WalkPoint
{
    float x, y, z;
};
inline constexpr std::array<WalkPoint, 3> LaneHeads{{{3128.6f, -3118.8f, 0.f}, {3154.3f, -3125.7f, 0.f},
    {3175.4f, -3134.9f, 0.f}}};
inline constexpr std::array<WalkPoint, 3> LaneEnds{{{3130.3f, -3156.5f, 0.f}, {3144.8f, -3158.4f, 0.f},
    {3158.8f, -3164.2f, 0.f}}};
// The walk: the owner (the fixture's player, moved by the server as his client moves him) walks a leg, stops, and
// walks the next, along the clear's own way through Patchwerk's room (the cross runs walked it; its floor is level at
// z 294.06), out to the last point and back: 8 legs of about 15 yards.
inline constexpr std::array<WalkPoint, 5> WalkPoints{{{3240.f, -3222.f, 294.07f}, {3254.f, -3226.7f, 294.07f},
    {3268.f, -3231.4f, 294.07f}, {3282.f, -3236.1f, 294.07f}, {3296.f, -3240.8f, 294.07f}}};
inline constexpr std::uint32_t WalkLegs = 8;
// Every walk point lies at least this far from each lane: the hazard job's scan (70 yards round him) plus the depth of
// the arrow formation behind him (about 10 yards) and a margin, so no slime ever enters a member's snapshot.
inline constexpr float WalkClearYards = 85.f;
// Leg `leg` (from 0) walks to this point: 1, 2, 3, 4, 3, 2, 1, 0, and on round again.
inline constexpr std::size_t WalkTarget(std::uint32_t leg)
{
    std::size_t const last = WalkPoints.size() - 1;
    std::size_t const step = leg % (2 * last) + 1;
    return step <= last ? step : 2 * last - step;
}
// The nearest a point comes to a lane's walk (head to end), in the plane.
inline float LaneYards(float x, float y, WalkPoint head, WalkPoint end)
{
    float const vx = end.x - head.x, vy = end.y - head.y;
    float const length2 = vx * vx + vy * vy;
    float t = length2 > 0.f ? ((x - head.x) * vx + (y - head.y) * vy) / length2 : 0.f;
    t = std::clamp(t, 0.f, 1.f);
    return std::hypot(x - (head.x + vx * t), y - (head.y + vy * t));
}
// A lane's walk, head to end, in yards.
inline float LaneLength(std::size_t lane)
{
    return std::hypot(LaneEnds[lane].x - LaneHeads[lane].x, LaneEnds[lane].y - LaneHeads[lane].y);
}
// Where a point lies by lane `lane`'s walk: yards down it from its head (before the head or past the end as they fall)
// and yards off its line, on either side.
struct LaneSpot
{
    float along = 0.f, off = 0.f;
};
inline LaneSpot LaneAt(float x, float y, std::size_t lane)
{
    WalkPoint const& head = LaneHeads[lane];
    float const length = LaneLength(lane);
    float const ux = (LaneEnds[lane].x - head.x) / length, uy = (LaneEnds[lane].y - head.y) / length;
    float const dx = x - head.x, dy = y - head.y;
    return {dx * ux + dy * uy, std::fabs(dx * uy - dy * ux)};
}
// A slime walks the lane it stands on: within SlimeLaneOffYards of its line, from its head to its end (that much
// beyond either too). -1: on none.
inline constexpr float SlimeLaneOffYards = 3.f;
inline int SlimeLane(float x, float y)
{
    for (std::size_t lane = 0; lane < LaneHeads.size(); ++lane)
    {
        LaneSpot const spot = LaneAt(x, y, lane);
        if (spot.off <= SlimeLaneOffYards && spot.along >= -SlimeLaneOffYards
            && spot.along <= LaneLength(lane) + SlimeLaneOffYards)
            return int(lane);
    }
    return -1;
}

// The `lead-cross` case (DojoPoison.cpp): the owner leads his addN party (stock follow under him, no clear) while his
// party stands against the hall's ledge, as live on 2026-12-19, when the hazard filter held it there while the slimes
// walked. East of the lanes' ends a trench of liquid runs the length of the hall, level with the floor. South of about x
// 3166 the navmesh does not join it to the floor in a straight line: every raycast from the floor across it comes back
// PATHFIND_INCOMPLETE, while a walk to the floor beyond it goes round through the trench's south end (about 120 yards
// for 26 to 28 in a straight line; the dojo's own tiles, read by a raycast as the core's, 2026-12-20). Live, the spot
// pickers (Map::CheckCollisionAndGetValidCoords) clamped the bots onto that ledge, and from there every leg toward him
// is cut at once. So each member starts on the floor west of the trench (LedgeStarts, one row 1.5 yards apart) and is
// set down where the core's own clamp from there toward him stops; the clamps lie 9.5 to 18 yards from lane 1's walk,
// so its slimes engage the filter's moving leg (20 yards). He stands across the trench (LedgeOwner) LeadStandMs, then
// walks to his stop on the hall's floor, beyond the hazard job's 70-yard scan of every lane.
inline constexpr std::array<WalkPoint, 9> LedgeStarts{{{3112.0f, -3150.f, 294.06f}, {3113.5f, -3150.f, 294.06f},
    {3115.0f, -3150.f, 294.06f}, {3116.5f, -3150.f, 294.06f}, {3118.0f, -3150.f, 294.06f},
    {3119.5f, -3150.f, 294.06f}, {3121.0f, -3150.f, 294.06f}, {3122.5f, -3150.f, 294.06f},
    {3124.0f, -3150.f, 294.06f}}};
inline constexpr WalkPoint LedgeOwner{3116.f, -3188.f, 294.06f};
inline constexpr WalkPoint LedgeStop{3050.f, -3136.f, 294.24f};
inline constexpr std::uint32_t LeadStandMs = 10000;
// The lead's route, cleared of trash at set-down (2026-12-22): 05b95829's 0/3 was a fight with the Construct quarter's
// trash the lead crossed west of the corridor the setup clears (ClearCorridor). His walk is the core's own path round
// the trench's south end, up to 45 yards off the straight line, so the band is LeadRouteClearYards round both his own
// path (as PathGenerator gives it at set-down) and the segment LedgeOwner->LedgeStop, and LeadStopClearYards round his
// stop, where his party spreads up to 17 yards in its formation and trash sees 20. A creature is in it by where it
// stands, where it spawned or any waypoint of its path (AnyInLeadBand over those places).
inline constexpr float LeadRouteClearYards = 25.f, LeadStopClearYards = 40.f;
struct PlanePoint
{
    float x = 0.f, y = 0.f;
};
inline constexpr PlanePoint Plane(WalkPoint p) { return {p.x, p.y}; }
// The distance in the plane from `p` to the segment a-b (to a, if they are one point).
inline float SegmentYards(PlanePoint p, PlanePoint a, PlanePoint b)
{
    float const dx = b.x - a.x, dy = b.y - a.y;
    float const length2 = dx * dx + dy * dy;
    float const t = length2 > 0.f ? std::clamp(((p.x - a.x) * dx + (p.y - a.y) * dy) / length2, 0.f, 1.f) : 0.f;
    return std::hypot(p.x - (a.x + t * dx), p.y - (a.y + t * dy));
}
inline bool InLeadBand(PlanePoint p, std::span<PlanePoint const> path)
{
    if (std::hypot(p.x - LedgeStop.x, p.y - LedgeStop.y) <= LeadStopClearYards
        || SegmentYards(p, Plane(LedgeOwner), Plane(LedgeStop)) <= LeadRouteClearYards)
        return true;
    if (path.size() == 1)
        return SegmentYards(p, path[0], path[0]) <= LeadRouteClearYards;
    for (std::size_t i = 1; i < path.size(); ++i)
        if (SegmentYards(p, path[i - 1], path[i]) <= LeadRouteClearYards)
            return true;
    return false;
}
inline bool AnyInLeadBand(std::span<PlanePoint const> places, std::span<PlanePoint const> path)
{
    return std::any_of(places.begin(), places.end(), [path](PlanePoint p) { return InLeadBand(p, path); });
}
// A clamp the case keeps: within the moving leg's reach of a lane's walk (kHazardMovingNearYards, 20), so the filter
// answers follow there, and at least 7 yards off every walk, so no slime blows up on a member as it stands.
inline constexpr float LedgeLaneReachYards = 20.f, LedgeLaneClearYards = 7.f;
inline bool LedgeClampOk(float x, float y)
{
    bool reached = false;
    for (std::size_t lane = 0; lane < LaneHeads.size(); ++lane)
    {
        float const yards = LaneYards(x, y, LaneHeads[lane], LaneEnds[lane]);
        if (yards < LedgeLaneClearYards)
            return false;
        reached = reached || yards < LedgeLaneReachYards;
    }
    return reached;
}
// The lead is set down with the lanes running, as live's party stood there. A fresh instance's spawner sends its first
// slime down each lane 5 s after it loads, one every 5 s after, and each walks 2.5 yards a second to its lane's end (15
// s for lane 1), so a lead begun at once met none near the clamps (2026-12-20: the nearest 21 to 25 yards from every
// member, and the moving leg never engaged). The fixture waits for a slime walking lane 1 between LedgeSlimeFromYards
// and LedgeSlimeToYards from its head, where it lies within the moving leg's 20 yards of at least 7 of the 9 clamps and
// comes within them of all 9 (the ones farthest from lane 1's end come in last), with the next slime 12.5 yards behind.
inline constexpr float LedgeSlimeFromYards = 30.f, LedgeSlimeToYards = 33.f;
inline bool LedgeSlimeDue(float x, float y)
{
    LaneSpot const spot = LaneAt(x, y, 0);
    return spot.off <= SlimeLaneOffYards && spot.along >= LedgeSlimeFromYards && spot.along <= LedgeSlimeToYards;
}
// The hazard leg's first candidate lies this far toward the goal (kHazardMovingLegYards). A member whose straight
// raycast that far toward its own follow spot is cut short stands against the ledge, where the filter held it before
// 2026-12-19.
inline constexpr float LedgeProbeYards = 4.f;
// The pass: no member is held more than LeadHoldLimitMs in a row, and every member comes within LeadNearYards of him
// within LeadNearWithinMs of his stop.
inline constexpr std::uint32_t LeadHoldLimitMs = 3000, LeadNearWithinMs = 15000;
inline constexpr float LeadNearYards = 10.f;
// A living member's tick is held when it does not move while stock follow's own test wants it to (its formation spot
// beyond the stop: FollowAway) and nothing keeps it busy (a cast, a channel, a drink).
inline constexpr bool LeadHeld(bool moving, bool away, std::uint8_t busy)
{
    return !moving && away && busy == 0;
}
// A member's holds: the one under way and the longest, each from its first held tick (that tick's interval counts).
struct LeadHold
{
    std::uint32_t runMs = 0, maxMs = 0;
};
// One tick. True when it begins a hold (where the member stands then is the caller's to keep).
inline bool LeadSample(LeadHold& hold, bool held, std::uint32_t diffMs)
{
    if (!held)
    {
        hold.runMs = 0;
        return false;
    }
    bool const began = hold.runMs == 0;
    hold.runMs += diffMs;
    hold.maxMs = std::max(hold.maxMs, hold.runMs);
    return began;
}
// After his stop: the first time a member stands within LeadNearYards of him, in ms after the stop (-1: not yet).
inline void LeadNear(std::int32_t& nearMs, std::uint32_t sinceStopMs, float yards)
{
    if (nearMs < 0 && yards <= LeadNearYards)
        nearMs = std::int32_t(sinceStopMs);
}

// What keeps a member from following at a moment, as bits: seated (stock playerbots' drink and eat sit it down),
// drinking (a drink's regeneration aura, which ends when it stands), casting a cast-time spell, channelling. Any of
// them makes a start busy: the AI runs no action while a cast is being prepared, follow is not useful in a channel, and
// a seated drinker's `drink` outranks follow.
inline constexpr std::uint8_t BusySeated = 1, BusyDrinking = 2, BusyCasting = 4, BusyChannelling = 8;
inline std::uint8_t FollowBusy(bool seated, bool drinking, bool casting, bool channelling)
{
    return std::uint8_t((seated ? BusySeated : 0) | (drinking ? BusyDrinking : 0) | (casting ? BusyCasting : 0)
        | (channelling ? BusyChannelling : 0));
}
// A cast or channel that began after the member fell behind and before its first move: its spell and when it began
// (ms from his set-out). A leg keeps the first FollowCastsKept and counts them all.
struct FollowCast
{
    std::uint32_t spell = 0;
    std::uint32_t atMs = 0;
};
inline constexpr std::size_t FollowCastsKept = 4;
// What one world tick sees of a member through a leg: whether it moves (FollowMoves), stock follow's own test (its
// formation spot lies farther than the formation's stop distance, `bot->GetDistance(spot) > GetMaxDistance()`, the test
// the humanizer's FollowWaits mirrors), what keeps it busy (FollowBusy) and the cast or channel under way (0: none).
struct FollowTick
{
    bool moved = false;
    bool away = false;
    std::uint8_t busy = 0;
    std::uint32_t spell = 0;
};
// One member through one leg: whether it stood at rest when the owner set out (only a start from rest is the follow
// delay's; one still walking in from the last leg is not timed), the time from his first step to its first move (or to
// the leg's close), and its own fall-behind: the last tick stock follow's test turned true at or before its first move
// (-1: none, or none since its spot came back inside), which a start is timed from. The humanizer's gate arms when that
// test turns true and resets when it turns false (the spot came back), so on the turnaround leg, where his reversed
// arrow sweeps a spot back through its member, the start is the last fall-behind's. Also what kept it busy: at its
// fall-behind (`busyFall`), and over its hold (`busyHold`: every kind seen on the ticks from its fall-behind up to, not
// including, the tick that sees its first move, or to the leg's close if it never moved; `busyLastMs` the last such
// busy tick, -1 none), since moving clears a seat and no cast-time spell is cast while moving, so the move's own tick
// reads free; the casts begun in that hold (a later fall-behind starts all of it afresh); and whether it was carried
// over from the last leg (`carried`: at rest but already beyond the stop when he set out, its gate armed in that leg,
// until its spot comes back inside).
struct FollowLeg
{
    bool open = false;
    bool atRest = false;
    bool moved = false;
    std::uint32_t moveMs = 0;
    bool away = false;
    bool carried = false;
    std::int32_t fallMs = -1;
    std::uint8_t busyFall = 0;
    std::uint8_t busyHold = 0;
    std::int32_t busyLastMs = -1;
    std::uint32_t spell = 0;  // the cast under way at the last tick, to see one begin
    std::array<FollowCast, FollowCastsKept> casts{};
    std::uint32_t castCount = 0;
};
// How a leg ends for its member: Moving, it was still walking when the leg began (no start to time); Moved, it moved
// (its moveMs); Still, it never moved before the next leg, its spot beyond the stop at the close; Arrived, it never
// moved and its spot was inside the stop at the close (it came back, or never left: nothing to follow, not timed);
// Lost, it died during the leg.
enum class FollowMove : std::uint8_t
{
    Moving,
    Moved,
    Still,
    Arrived,
    Lost,
};
// At rest: no movement spline running, or one that goes nowhere (a facing turn, such as the humanizer's own: its end
// within MoveYards of where the member stands).
inline bool FollowAtRest(bool splineActive, float destYards)
{
    return !splineActive || destYards <= MoveYards;
}
// It moves: a spline begun since the leg began that ends more than MoveYards from where the member stood then (a
// facing turn is not one), or a displacement of more than MoveYards from there.
inline bool FollowMoves(bool newSpline, float destYards, float displacedYards)
{
    return (newSpline && destYards > MoveYards) || displacedYards > MoveYards;
}
// The leg begins on his set-out tick: at rest or not, and what that tick sees of the member (a member already beyond
// the stop then falls behind at 0, its hold begins there, and, at rest, it is carried over).
inline FollowLeg FollowBegin(bool atRest, bool away = false, std::uint8_t busy = 0, std::uint32_t spell = 0)
{
    FollowLeg leg;
    leg.open = true;
    leg.atRest = atRest;
    leg.away = away;
    leg.carried = atRest && away;
    leg.fallMs = away ? 0 : -1;
    leg.busyFall = away ? busy : std::uint8_t(0);
    leg.busyHold = away ? busy : std::uint8_t(0);
    leg.busyLastMs = away && busy ? 0 : -1;
    leg.spell = spell;
    return leg;
}
// One world tick of `diffMs` after the tick the leg began: the time runs to the first tick that sees the move, so a
// start is resolved to one world tick, on the late side. The tick's follow test is read before its move, so a member
// seen to fall behind and move on one tick starts 0 ms after its fall-behind. A spot that comes back inside the stop
// resets the humanizer's gate, so it ends the hold: no fall-behind stands (a move seen before the next one is not a
// follow start: unanchored), its busy state and casts go, and a carry over from the last leg ends. Only a tick that
// does not see the move can end it: the move's own tick reads the world after the move.
inline void FollowSample(FollowLeg& leg, FollowTick const& tick, std::uint32_t diffMs)
{
    if (!leg.open || !leg.atRest || leg.moved)
        return;
    leg.moveMs += diffMs;
    if (tick.away && !leg.away)
    {
        leg.fallMs = std::int32_t(leg.moveMs);
        leg.busyFall = tick.busy;
        leg.busyHold = 0;
        leg.busyLastMs = -1;
        leg.casts = {};
        leg.castCount = 0;
    }
    if (!tick.away && !tick.moved)
    {
        if (leg.away)
        {
            leg.fallMs = -1;
            leg.busyFall = 0;
            leg.busyHold = 0;
            leg.busyLastMs = -1;
            leg.casts = {};
            leg.castCount = 0;
        }
        leg.carried = false;
    }
    leg.away = tick.away;
    if (tick.spell && tick.spell != leg.spell && leg.fallMs >= 0)
    {
        if (leg.castCount < FollowCastsKept)
            leg.casts[leg.castCount] = FollowCast{tick.spell, leg.moveMs};
        ++leg.castCount;
    }
    leg.spell = tick.spell;
    leg.moved = tick.moved;
    if (!tick.moved && leg.fallMs >= 0 && tick.busy)
    {
        leg.busyHold = std::uint8_t(leg.busyHold | tick.busy);
        leg.busyLastMs = std::int32_t(leg.moveMs);
    }
}
// A start's time from its own fall-behind: its first move (or, never moved, the leg's close) less its fall-behind;
// -1 when no fall-behind stands (it never fell behind, or its spot came back inside since).
inline std::int32_t FollowOwnMs(FollowLeg const& leg)
{
    return leg.fallMs >= 0 ? std::int32_t(leg.moveMs) - leg.fallMs : -1;
}
inline FollowMove FollowEnd(FollowLeg& leg, bool died)
{
    leg.open = false;
    if (died)
        return FollowMove::Lost;
    if (!leg.atRest)
        return FollowMove::Moving;
    if (leg.moved)
        return FollowMove::Moved;
    return leg.away ? FollowMove::Still : FollowMove::Arrived;
}

// The observation's `last_action`: the tail of playerbots' rolling action buffer (Engine::LogAction appends
// `|entry`, so the newest entries are at its end), in whole entries; a newest entry longer than `keep` gives its end.
inline std::string LastActionTail(std::string const& buffer, std::size_t keep)
{
    if (buffer.size() <= keep)
        return buffer;
    std::string tail = buffer.substr(buffer.size() - keep);
    std::size_t const entry = tail.find('|');
    return entry == std::string::npos ? tail : tail.substr(entry);
}
}
