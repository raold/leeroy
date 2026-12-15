// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#pragma once

// Pure rules of the Living Poison hall gate (DojoPoison.cpp): which creatures the setup may kill, and whether a slime
// walking to its end point reaches a spot while a cast is under way. No game types, so the dojo tests pin them.

#include <algorithm>
#include <cmath>
#include <cstdint>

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

// `dungeonBoss` is the core's own flag; the entries are named as well so that a creature template that lacks it
// can never be killed as trash.
inline bool KillableAsTrash(std::uint32_t entry, bool dungeonBoss, float x, float y)
{
    if (dungeonBoss || entry == Patchwerk || entry == Grobbulus || entry == Gluth || entry == LivingPoison)
        return false;
    return InCorridor(x, y);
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
}
